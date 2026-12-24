"""Relève, pour chaque navire annoncé par l'AIS, ce que l'image radar montre à l'endroit annoncé.

    python -m panoptes.positions_relever 2026-11-24 danemark

C'est la première moitié du moteur 2 : elle mesure, sans rien conclure. positions_juger conclut.
Les particuliers et les bateaux de moins de 15 m n'entrent pas dans le relevé. Aucun numéro ni nom n'est écrit.
"""

import argparse
import json
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import numpy as np
import rasterio
import shapely
from rasterio.features import rasterize
from rasterio.transform import Affine
from rasterio.windows import Window

from panoptes import ais_nettoyer, config, cotes
from panoptes.radar_associer import LONGUEUR_MIN_M, associer, limites, navires_visibles, pixels
from panoptes.radar_detecter import combiner, ecart_a_la_mer
from panoptes.radar_geometrie import PIXEL_M, lire_geometrie, lire_prise_de_vue
from panoptes.radar_telecharger import POLARISATIONS, dossier_brut, fichier_ais

HORLOGES_S = tuple(range(-600, 601, 60))  # et si l'horloge du navire se trompait, jusqu'à 10 minutes ?
RAYON_FENETRE = 130  # pixels : assez de mer autour du navire pour la mesurer
PLACE_DU_NAVIRE = 40  # pixels : la mer se mesure plus loin que cela


@dataclass(frozen=True)
class Image:
    """L'image radar ouverte, et la mer dessinée dans les mêmes pixels."""

    fichiers: dict
    mer: object

    @staticmethod
    def ouvrir(brut: Path, zone: str) -> "Image":
        geo = lire_geometrie(brut / "vv.tif")

        def en_pixels(points):
            lignes, colonnes = geo.vers_image(points[:, 0], points[:, 1])
            return np.column_stack([colonnes, lignes])

        mer = shapely.make_valid(shapely.transform(cotes.mer(zone), en_pixels))
        shapely.prepare(mer)
        return Image({p: rasterio.open(brut / f"{p}.tif") for p in POLARISATIONS}, mer)

    def contient(self, ligne: float, colonne: float) -> bool:
        """Le radar regardait-il cet endroit ? En mer, et pas dans le bord noir de l'image."""
        l, c = int(ligne), int(colonne)
        vv = self.fichiers["vv"]
        if not (0 <= l < vv.height and 0 <= c < vv.width and shapely.contains_xy(self.mer, colonne, ligne)):
            return False
        return bool(vv.read(1, window=Window(c, l, 1, 1))[0, 0] > 0)

    def mesurer(self, ligne: float, colonne: float, rayon_m: float) -> tuple[float, float] | None:
        """L'écho le plus fort à moins de rayon_m, et la brillance de la mer autour. None sans assez de mer."""
        image = self.fichiers["vv"]
        haut, gauche = max(round(ligne) - RAYON_FENETRE, 0), max(round(colonne) - RAYON_FENETRE, 0)
        bas = min(round(ligne) + RAYON_FENETRE, image.height)
        droite = min(round(colonne) + RAYON_FENETRE, image.width)
        visible = self.mer.intersection(shapely.box(gauche, haut, droite, bas))
        if visible.is_empty:
            return None
        mer = rasterize([visible], (bas - haut, droite - gauche), transform=Affine.translation(gauche, haut)) == 1
        carres = {p: f.read(1, window=Window(gauche, haut, droite - gauche, bas - haut)) for p, f in self.fichiers.items()}
        for carre in carres.values():
            mer &= carre > 0
        y, x = np.mgrid[haut:bas, gauche:droite]
        distance = np.hypot(y - ligne, x - colonne)
        ici, loin = mer & (distance * PIXEL_M <= rayon_m), mer & (distance > PLACE_DU_NAVIRE)
        if not ici.any() or loin.sum() < 1000:
            return None
        echo = combiner({p: ecart_a_la_mer(carre, mer) for p, carre in carres.items()})
        return float(echo[ici].max()), float(np.median(carres["vv"][loin]))


def a_juger(navire: dict) -> bool:
    return navire["type"] != "plaisance" and (navire["longueur_m"] or 0) >= LONGUEUR_MIN_M


def trajet(t: dict, tranche: slice, geo, vue) -> list[list[float] | None]:
    """La place du navire dans l'image si son horloge se trompait de -10 à +10 minutes."""
    places = []
    for ecart in HORLOGES_S:
        decalee = replace(vue, debut_s=vue.debut_s + ecart, fin_s=vue.fin_s + ecart)
        n = ais_nettoyer.navire_a_l_heure_de_l_image(t, tranche, geo, decalee)
        places.append([round(n["ligne_radar"], 1), round(n["colonne_radar"], 1)] if n else None)
    return places


def relever(jour: date, zone_nom: str) -> dict:
    brut = dossier_brut(jour, zone_nom)
    vue = lire_prise_de_vue(brut / "geometrie.xml", config.lire_fichier_zone(zone_nom)["radar"]["hauteur_mer_m"])
    geo = lire_geometrie(brut / "vv.tif")
    t = ais_nettoyer.charger(fichier_ais(jour), config.lire_zone(zone_nom), jour)
    annonces = []
    for tranche in ais_nettoyer.bornes_des_navires(t):
        n = ais_nettoyer.navire_a_l_heure_de_l_image(t, tranche, geo, vue)
        if n:
            n["trajet"] = trajet(t, tranche, geo, vue) if a_juger(n) else None
            annonces.append(n)
    del t  # les numéros des navires disparaissent ici

    with rasterio.open(brut / "vv.tif") as fichier:
        dans_l_image = navires_visibles(annonces, fichier.read(1), cotes.mer(zone_nom))
    visibles = [n for n in dans_l_image if not n["incertitude_m"]]
    points = lire_points(jour, zone_nom)
    couples = associer(pixels(points), pixels(visibles, "ligne_radar", "colonne_radar"), limites(visibles))
    point_de = {navire: point for point, navire in couples.items()}

    image = Image.ouvrir(brut, zone_nom)
    navires = []
    for i, n in enumerate(visibles):
        if not a_juger(n):
            continue
        mesure = image.mesurer(n["ligne_radar"], n["colonne_radar"], limites([n])[0])
        navires.append(
            {
                **{k: n[k] for k in ("type", "longueur_m", "vitesse_noeuds", "lon", "lat")},
                "ligne": round(n["ligne_radar"], 1),
                "colonne": round(n["colonne_radar"], 1),
                "message_s": n["dernier_message_s"],
                "trajet": n["trajet"],
                "point": point_de.get(i),
                "echo": round(mesure[0], 2) if mesure else None,
                "mer": round(mesure[1], 1) if mesure else None,
            }
        )
    return {
        "jour": jour.isoformat(),
        "zone": zone_nom,
        "minute": int((vue.debut_s + vue.fin_s) / 2 // 60),
        "navires": navires,
        "points_avec_ais": sorted(couples),
        "non_juges": {
            "particuliers_ou_petits": sum(not a_juger(n) for n in visibles),
            "ais_fige": sum(a_juger(n) for n in dans_l_image if n["incertitude_m"]),
        },
    }


def lire_points(jour: date, zone_nom: str) -> list[dict]:
    chemin = config.DONNEES / "propre" / "radar" / jour.isoformat() / zone_nom / "tri.json"
    return json.loads(chemin.read_text("utf-8"))


def chemin_du_releve(jour: date, zone_nom: str) -> Path:
    return config.DONNEES / "propre" / "positions" / jour.isoformat() / f"releve_{zone_nom}.json"


def lire_releve(jour: date, zone_nom: str) -> dict:
    return json.loads(chemin_du_releve(jour, zone_nom).read_text("utf-8"))


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Relève l'écho radar à l'endroit annoncé par chaque navire")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("zone")
    options = lecteur.parse_args()
    releve = relever(options.jour, options.zone)
    sortie = chemin_du_releve(options.jour, options.zone)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(json.dumps(releve), "utf-8")
    print(f"{len(releve['navires'])} navires annoncés, dont {sum(n['point'] is None for n in releve['navires'])} sans point brillant")
