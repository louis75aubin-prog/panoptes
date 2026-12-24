"""Prépare la répétition du match avec mes 4 images danoises.

La bonne réponse vient de l'AIS : chaque navire qui annonçait sa position au moment de l'image.
Elle n'est pas parfaite. Un petit bateau sans AIS compte comme une fausse alerte, pour les deux
détecteurs. Les points que ma V3 n'a pas su expliquer ne comptent ni pour, ni contre.

    python -m panoptes.ia_danemark
"""

import json
import time
from datetime import date

import numpy as np
import rasterio
import shapely
from rasterio.windows import Window

from panoptes import ais_nettoyer, config, cotes, ia_morceaux, radar_associer
from panoptes.ia_morceaux import COTE, FIXE, INCERTAIN, NAVIRE
from panoptes.radar_geometrie import lire_geometrie, lire_prise_de_vue
from panoptes.radar_telecharger import POLARISATIONS, dossier_brut, fichier_ais

JEU = "danemark"
FIXES = ("structure", "deja_la")
SANS_REPONSE = ("non_identifie", "ais_incertain", "ais_fige")


class PixelsLusUnParUn:
    """Se lit comme l'image entière, image[ligne, colonne], sans la charger : elle pèse 0,9 Go en mémoire."""

    def __init__(self, chemin):
        self.fichier = rasterio.open(chemin)
        self.shape = self.fichier.shape

    def __getitem__(self, place: tuple) -> int:
        ligne, colonne = place
        return int(self.fichier.read(1, window=Window(colonne, ligne, 1, 1))[0, 0])


def bonne_reponse(points: list[dict], visibles: list[dict], figes: list[dict]) -> np.ndarray:
    """Réunit les navires de l'AIS, les objets fixes et les cas douteux de l'image entière."""
    couples = radar_associer.associer(
        radar_associer.pixels(points),
        radar_associer.pixels(visibles, "ligne_radar", "colonne_radar"),
        radar_associer.limites(visibles),
    )
    vus = {j: i for i, j in couples.items()}
    lignes = []
    for j, n in enumerate(visibles):
        # Navire vu : sa place est celle du point brillant. Navire raté : celle calculée avec l'AIS.
        lieu = (points[vus[j]]["ligne"], points[vus[j]]["colonne"]) if j in vus else (n["ligne_radar"], n["colonne_radar"])
        lignes.append((*lieu, NAVIRE, n["longueur_m"] or 0))
    lignes += [(n["ligne_radar"], n["colonne_radar"], INCERTAIN, 0) for n in figes]
    for i, p in enumerate(points):
        if i not in couples and p["statut"] in FIXES + SANS_REPONSE:
            lignes.append((p["ligne"], p["colonne"], FIXE if p["statut"] in FIXES else INCERTAIN, 0))
    return np.array(lignes, ia_morceaux.OBJET)


def gardes_par_la_v3(points: list[dict]) -> np.ndarray:
    """Les points que ma V3 complète (CFAR puis tri) prend pour des navires, sans s'aider de l'AIS."""
    gardes = [p for p in points if p.get("sans_son_ais", p["statut"]) in SANS_REPONSE]
    return radar_associer.pixels(gardes)


def preparer(jour: date, zone_nom: str, part: str, regles: dict) -> str:
    brut = dossier_brut(jour, zone_nom)
    propre = config.DONNEES / "propre" / "radar" / jour.isoformat() / zone_nom
    vue = lire_prise_de_vue(brut / "geometrie.xml", config.lire_fichier_zone(zone_nom)["radar"]["hauteur_mer_m"])
    geo = lire_geometrie(brut / "vv.tif")
    points = json.loads((propre / "tri.json").read_text("utf-8"))
    messages = ais_nettoyer.charger(fichier_ais(jour), config.lire_zone(zone_nom), jour)
    navires = ais_nettoyer.navires_a_l_heure_de_l_image(messages, geo, vue)
    del messages  # les numéros des navires disparaissent ici
    mer = cotes.mer(zone_nom)
    dans_l_image = radar_associer.navires_visibles(navires, PixelsLusUnParUn(brut / "vv.tif"), mer)
    visibles = [n for n in dans_l_image if not n["incertitude_m"]]
    objets = bonne_reponse(points, visibles, [n for n in dans_l_image if n["incertitude_m"]])
    v3 = gardes_par_la_v3(points)

    def en_pixels(p):
        lignes, colonnes = geo.vers_image(p[:, 0], p[:, 1])
        return np.column_stack([colonnes, lignes])

    mer_pixels = shapely.make_valid(shapely.transform(mer, en_pixels))
    bord = regles["match"]["bord_pixels"]
    coins = ia_morceaux.coins_en_mer(geo.lignes, geo.colonnes, COTE - 2 * bord, mer_pixels, regles["match"]["part_mer_min"])
    hasard = np.random.default_rng([regles["match"]["graine"], jour.toordinal(), len(zone_nom)])
    choisis = ia_morceaux.tirer(coins, objets, regles[JEU]["morceaux_par_image"], bord, hasard)
    images = [rasterio.open(brut / f"{p}.tif") for p in POLARISATIONS]
    for coin in choisis:
        fenetre = Window(coin[1], coin[0], COTE, COTE)
        ici = (v3 >= coin).all(1) & (v3 < np.add(coin, COTE)).all(1)
        morceau = ia_morceaux.Morceau(
            image=np.stack([i.read(1, window=fenetre) for i in images]),
            mer=ia_morceaux.dessiner_la_mer(mer_pixels, coin),
            objets=ia_morceaux.recentrer(objets, coin),
            origine=f"{jour} {zone_nom}",
            v3=v3[ici] - coin,
        )
        ia_morceaux.ecrire(ia_morceaux.dossier(JEU, part) / f"{jour}_{zone_nom}_{coin[0]}_{coin[1]}.npz", morceau)
    return f"{part:13}{jour} {zone_nom:14}{len(choisis):4} morceaux sur {len(coins)}, {len(visibles)} navires dans l'image"


if __name__ == "__main__":
    regles = config.lire_reglage("ia")
    for part in ia_morceaux.PARTS:  # une image après l'autre : le MacBook n'a que 8 Go de mémoire
        for jour, zone in regles[JEU][part]:
            debut = time.monotonic()
            print(preparer(date.fromisoformat(jour), zone, part, regles), f"({time.monotonic() - debut:.0f} s)", flush=True)
