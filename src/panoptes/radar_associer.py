"""Relie chaque point brillant à un navire de l'AIS, puis compte honnêtement les erreurs.

    python -m panoptes.radar_associer 2026-11-24

Trois questions :
1. Quels navires de l'AIS le radar a-t-il ratés ?
2. Quels points brillants ne correspondent à aucun AIS, et pourquoi ?
3. Global Fishing Watch voit-il la même chose sur la même image ?
"""

import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path

import numpy as np
import pyarrow.compute as calcul
import pyarrow.csv as pc
import rasterio
import shapely
from scipy.optimize import linear_sum_assignment
from shapely.geometry import mapping

from panoptes import ais_nettoyer, config, cotes, navires_nettoyer, radar_trier
from panoptes.radar_detecter import SEUIL
from panoptes.radar_geometrie import PIXEL_M, lire_geometrie, lire_prise_de_vue
from panoptes.radar_telecharger import POLARISATIONS, dossier_brut, fichier_ais, lire_image, telecharger_carres

ECART_MAX_M = 150  # plus la moitié du navire : le radar vise parfois l'avant ou l'arrière
GFW_MAX_M = 200
LONGUEUR_MIN_M = 15  # on ne montre ni les petits bateaux, ni la plaisance : ce sont des particuliers
TAILLES = ((0, 30, "moins de 30 m"), (30, 60, "30 à 60 m"), (60, 1000, "60 m et plus"))


def associer(points: np.ndarray, navires: np.ndarray, limites_m: np.ndarray) -> dict[int, int]:
    """Forme les meilleurs couples (point brillant, navire) : jamais deux points pour un navire.

    points et navires : positions dans l'image, en pixels. On cherche l'ensemble de couples
    dont la distance totale est la plus petite.
    """
    if not len(points) or not len(navires):
        return {}
    ecarts = np.hypot(*(points[:, None] - navires[None]).transpose(2, 0, 1)) * PIXEL_M
    impossible = 1e6
    couts = np.where(ecarts <= limites_m, ecarts, impossible)
    lignes, colonnes = linear_sum_assignment(couts)
    return {int(i): int(j) for i, j in zip(lignes, colonnes) if couts[i, j] < impossible}


def limites(navires: list[dict]) -> np.ndarray:
    return np.array([ECART_MAX_M + (n["longueur_m"] or 0) / 2 for n in navires])


def pixels(objets: list[dict], ligne: str = "ligne", colonne: str = "colonne") -> np.ndarray:
    return np.array([(o[ligne], o[colonne]) for o in objets], float).reshape(-1, 2)


def navires_visibles(navires: list[dict], image: np.ndarray, mer) -> list[dict]:
    """Les navires que le radar aurait dû voir : dans l'image, au large, et pas dans le bord noir."""
    shapely.prepare(mer)
    return [
        n
        for n in navires
        if mer.contains(shapely.Point(n["lon_radar"], n["lat_radar"]))
        and image[round(n["ligne_radar"]), min(round(n["colonne_radar"]), image.shape[1] - 1)] > 0
    ]


def pres_d_un_navire_fige(points: list[dict], figes: list[dict]) -> np.ndarray:
    """Quels points peuvent être un navire dont l'AIS est figé ? On ne sait pas lequel, donc on ne conclut pas."""
    ecarts = pixels(points)[:, None] - pixels(figes, "ligne_radar", "colonne_radar")[None]
    rayons = limites(figes) + [n["incertitude_m"] for n in figes]
    return (np.hypot(ecarts[..., 0], ecarts[..., 1]) * PIXEL_M <= rayons).any(axis=1)


def case_fiable(lon: float, lat: float, cases: dict) -> bool:
    return cases.get((round(np.floor(lat / ais_nettoyer.CASE_LAT)), round(np.floor(lon / ais_nettoyer.CASE_LON))), False)


def rates_par_taille(navires: list[dict], vus: set[int]) -> dict:
    """Combien de navires de l'AIS sont ratés, pour chaque taille ?"""
    bilan = {}
    for bas, haut, nom in TAILLES:
        groupe = [i for i, n in enumerate(navires) if n["longueur_m"] and bas <= n["longueur_m"] < haut]
        bilan[nom] = {"navires": len(groupe), "rates": sum(i not in vus for i in groupe)}
    groupe = [i for i, n in enumerate(navires) if not n["longueur_m"]]
    bilan["taille inconnue"] = {"navires": len(groupe), "rates": sum(i not in vus for i in groupe)}
    return bilan


def juger_le_tri(raisons: list[str | None], couples: dict[int, int], visibles: list[dict]) -> dict:
    """Si les navires confirmés n'avaient pas eu d'AIS, le tri les aurait-il gardés ?

    C'est la seule façon de savoir combien de vrais navires sans AIS le tri jette par erreur.
    """
    gardes = {rang for rang, i in enumerate(couples) if raisons[i] is None}
    return {
        "navires": len(couples),
        "gardes": len(gardes),
        "raisons": dict(Counter(raisons[i] for i in couples if raisons[i]).most_common()),
        "par_taille": rates_par_taille([visibles[j] for j in couples.values()], gardes),
    }


def detections_gfw(jour: date, image: str) -> list[tuple[float, float, bool]]:
    """Les détections de Global Fishing Watch sur la même image : longitude, latitude, AIS."""
    dossier = config.DONNEES / "brut" / "navires"
    chemin = navires_nettoyer.choisir_fichier(navires_nettoyer.DETECTIONS, jour, dossier)
    colonnes = ["scene_id", "lon", "lat", "presence_score", "matched_category"]
    lecteur = pc.open_csv(chemin, convert_options=pc.ConvertOptions(include_columns=colonnes))
    trouvees = []
    for bloc in lecteur:
        choix = calcul.and_(
            calcul.starts_with(bloc["scene_id"], image),
            calcul.greater_equal(bloc["presence_score"], navires_nettoyer.PRESENCE_MIN),
        )
        for o in bloc.filter(choix).to_pylist():
            trouvees.append((o["lon"], o["lat"], o["matched_category"] != navires_nettoyer.SANS_AIS))
    return trouvees


def executer(jour: date, zone_nom: str) -> dict:
    zone = config.lire_zone(zone_nom)
    brut = dossier_brut(jour, zone_nom)
    propre = config.DONNEES / "propre" / "radar" / jour.isoformat() / zone_nom
    vue = lire_prise_de_vue(brut / "geometrie.xml", config.lire_fichier_zone(zone_nom)["radar"]["hauteur_mer_m"])
    geo = lire_geometrie(brut / "vv.tif")
    images = {}
    for p in POLARISATIONS:
        with rasterio.open(brut / f"{p}.tif") as fichier:
            images[p] = fichier.read(1)
    trouves = json.loads((propre / "detections.json").read_text("utf-8"))

    messages = ais_nettoyer.charger(fichier_ais(jour), zone, jour)
    navires = ais_nettoyer.navires_a_l_heure_de_l_image(messages, geo, vue)
    fiabilite = ais_nettoyer.carte_de_fiabilite(messages)
    repetitions = ais_nettoyer.juger_les_repetitions(messages)
    del messages  # les numéros des navires disparaissent ici
    cases = {(c["case"][0], c["case"][1]): c["fiable"] for c in fiabilite}

    # 1. Relier les points brillants à l'AIS
    points = trouves["detections"]
    mer = cotes.mer(zone_nom)
    dans_l_image = navires_visibles(navires, images["vv"], mer)
    visibles = [n for n in dans_l_image if not n["incertitude_m"]]
    figes = [n for n in dans_l_image if n["incertitude_m"]]  # ni vus ni ratés : leur position est trop floue
    couples = associer(pixels(points), pixels(visibles, "ligne_radar", "colonne_radar"), limites(visibles))
    ecarts = [
        float(np.hypot(points[i]["ligne"] - visibles[j]["ligne_radar"], points[i]["colonne"] - visibles[j]["colonne_radar"]))
        * PIXEL_M
        for i, j in couples.items()
    ]
    # Témoin : on déplace tous les navires de 2 km. Les couples formés sont alors dus au hasard.
    decales = pixels(visibles, "ligne_radar", "colonne_radar") + [200, 0]
    hasard = len(associer(pixels(points), decales, limites(visibles)))

    # 2. Trier. Pour un navire confirmé, la raison ne l'écarte pas : elle sert à mesurer le tri.
    lon_image, lat_image = geo.vers_terre([d["ligne"] for d in points], [d["colonne"] for d in points])
    avant = [
        telecharger_carres(nom, lon_image, lat_image, brut / f"avant_{nom[17:25]}.npz")
        for nom in lire_image(jour, zone_nom)["avant"]
    ]
    voies = radar_trier.lire_voies(zone_nom, mer, geo)
    pres = radar_trier.pres_d_une_structure(
        points, radar_trier.lire_structures(zone_nom), (zone.lat_min + zone.lat_max) / 2
    )
    raisons = [
        radar_trier.raison_d_ecarter(d, bool(pres[i]), voies, images, vue, [a[i] for a in avant])
        for i, d in enumerate(points)
    ]
    pres_d_un_fige = pres_d_un_navire_fige(points, figes)
    for i, d in enumerate(points):
        if i in couples:
            d["statut"] = "avec_ais"
            d["navire"] = {n: visibles[couples[i]][n] for n in ("type", "longueur_m", "vitesse_noeuds")}
            d["sans_son_ais"] = raisons[i] or "non_identifie"  # sert aux essais du moteur de ré-identification
        elif raisons[i] is None and not case_fiable(d["lon"], d["lat"], cases):
            d["statut"] = "ais_incertain"
        elif raisons[i] is None and pres_d_un_fige[i]:
            d["statut"] = "ais_fige"
        else:
            d["statut"] = raisons[i] or "non_identifie"

    # 3. Comparer avec Global Fishing Watch
    gfw = detections_gfw(jour, lire_image(jour, zone_nom)["nom"])
    dans_la_mer = [g for g in gfw if mer.contains(shapely.Point(g[:2]))]
    lignes, colonnes = geo.vers_image([g[0] for g in dans_la_mer], [g[1] for g in dans_la_mer])
    pixels_gfw = np.column_stack([lignes, colonnes])
    communs = associer(pixels(points), pixels_gfw, np.full(len(dans_la_mer), GFW_MAX_M))
    for i, d in enumerate(points):
        d["gfw"] = i in communs
        d["minute"] = int(vue.heure(d["ligne"]) // 60)
    vus_gfw = set(communs.values())

    statuts = Counter(d["statut"] for d in points)
    mesures = {
        "seuil": SEUIL,
        "minute": int(vue.debut_s // 60),
        "mer_regardee_km2": trouves["mer_regardee_km2"],
        "points_brillants": len(points),
        "statuts": dict(statuts.most_common()),
        "raisons": radar_trier.RAISONS,
        "ais": {
            "navires_visibles": len(visibles),
            "vus": len(couples),
            "rates": len(visibles) - len(couples),
            "par_taille": rates_par_taille(visibles, set(couples.values())),
            "ecart_median_m": round(float(np.median(ecarts)), 1),
            "couples_dus_au_hasard": hasard,
            "positions_figees": len(figes),
            "repetitions": repetitions,
        },
        "sans_leur_ais": juger_le_tri(raisons, couples, visibles),
        # Le prix de la règle des véhicules : combien de vrais navires passaient dans leurs zones ?
        "navires_ais_dans_une_zone_de_vehicules": sum(
            len(radar_trier.vitesses_possibles(points[i]["ligne"], points[i]["colonne"], voies, vue)) > 0 for i in couples
        ),
        "seuils": essayer_les_seuils(points, visibles),
        "gfw": {
            "detections": len(dans_la_mer),
            "retrouvees": len(vus_gfw),
            "statuts_chez_nous": dict(Counter(points[i]["statut"] for i in communs).most_common()),
            "ratees_avec_ais": sum(g[2] for k, g in enumerate(dans_la_mer) if k not in vus_gfw),
            "non_identifies_vus_aussi_par_gfw": sum(d["statut"] == "non_identifie" and d["gfw"] for d in points),
        },
    }
    coins = geo.vers_terre([0, 0, geo.lignes, geo.lignes, 0], [0, geo.colonnes, geo.colonnes, 0, 0])
    ecrire(points, fiabilite, mesures, shapely.linestrings(*coins), brut, propre)
    return mesures


def essayer_les_seuils(points: list[dict], visibles: list[dict]) -> list[dict]:
    """Un seuil plus haut donne moins de fausses alertes, mais rate plus de navires."""
    cibles = pixels(visibles, "ligne_radar", "colonne_radar")
    essais = []
    for seuil in (7, 8, 10, 15, 20):
        gardes = [d for d in points if d["ecart"] > seuil]
        vus = len(associer(pixels(gardes), cibles, limites(visibles)))
        essais.append({"seuil": seuil, "navires_rates": len(visibles) - vus, "points_sans_ais": len(gardes) - vus})
    return essais


def a_montrer(d: dict) -> bool:
    """Ni la plaisance, ni les petits bateaux : on ne suit pas des particuliers."""
    if d["statut"] == "non_identifie":
        return True
    navire = d.get("navire")
    return bool(navire) and navire["type"] != "plaisance" and (navire["longueur_m"] or 0) >= LONGUEUR_MIN_M


def ecrire(points: list[dict], fiabilite: list[dict], mesures: dict, bord, brut: Path, propre: Path) -> None:
    """Écrit ce qui sert à la carte. Aucun numéro ni nom de navire n'arrive jusqu'ici."""
    objets = []
    for d in filter(a_montrer, points):
        navire = d.get("navire", {})
        proprietes = {
            "ais": d["statut"] == "avec_ais",
            "type": navire.get("type", "inconnu"),
            "longueur_m": navire.get("longueur_m"),
            "contraste": round(d["ecart"], 1),
            "gfw": d["gfw"],
            "minute": d["minute"],
        }
        lieu = {"type": "Point", "coordinates": [round(d["lon"], 4), round(d["lat"], 4)]}
        objets.append({"type": "Feature", "properties": proprietes, "geometry": lieu})
    mesures["montres"] = {
        "avec_ais": sum(o["properties"]["ais"] for o in objets),
        "non_identifies": sum(not o["properties"]["ais"] for o in objets),
    }
    propre.mkdir(parents=True, exist_ok=True)
    (propre / "bord.json").write_text(json.dumps(mapping(bord)), "utf-8")
    (propre / "navires.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": objets}), "utf-8")
    (propre / "fiabilite_ais.json").write_text(json.dumps(fiabilite), "utf-8")
    (propre / "mesures.json").write_text(json.dumps(mesures, indent=2, ensure_ascii=False), "utf-8")
    (propre / "tri.json").write_text(json.dumps(points), "utf-8")
    fiche = json.loads((brut / "source.json").read_text("utf-8"))
    fiche["radar"]["modifications"] = f"navires détectés par Panoptès. {fiche['radar']['mention']}"
    fiche["ais"]["modifications"] = "positions calculées à l'heure de l'image, identité des navires supprimée"
    fiche["reperes"] = {
        "source": "© les contributeurs d'OpenStreetMap",
        "adresse": "https://www.openstreetmap.org/copyright",
        "licence": "ODbL 1.0 - https://opendatacommons.org/licenses/odbl/1-0/",
        "modifications": "servent seulement au tri, non affichés",
    }
    (propre / "source.json").write_text(json.dumps(fiche, indent=2, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Relie les détections radar à l'AIS et mesure les erreurs")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("--zone", default="danemark")
    options = lecteur.parse_args()
    print(json.dumps(executer(options.jour, options.zone), indent=2, ensure_ascii=False))
