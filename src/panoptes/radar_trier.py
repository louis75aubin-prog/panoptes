"""Écarte les points brillants qui ne sont pas des navires.

Beaucoup de choses brillent au radar : éoliennes, balises, rochers, et des défauts de
l'image elle-même. Un point sans AIS n'est gardé que s'il passe toutes ces vérifications.
"""

import json

import numpy as np
import shapely

from panoptes import config
from panoptes.cotes import METRES_PAR_DEGRE, en_metres
from panoptes.radar_detecter import contraste
from panoptes.radar_geometrie import PriseDeVue
from panoptes.radar_telecharger import RAYON_CARRE

# Plus un objet est haut, plus le radar le dessine loin de son pied, du côté du satellite.
# Les pylônes du pont du Grand Belt (254 m de haut) apparaissent à 400 m de leur base.
MARGES_M = {"eoliennes": 500, "ponts_routes": 500, "ponts_rails": 500, "balises": 200, "ouvrages": 200}
# Un camion sur un pont ou au bord de la mer est dessiné dans l'eau, plus loin (effet Doppler).
VITESSES_MAX_KMH = {"ponts_routes": 130, "ponts_rails": 200, "routes": 130, "rails": 200}
DISTANCE_VOIE_M = 5_000  # un train à 200 km/h est décalé de 4 km au plus
FANTOME_RAPPORT = 12  # un fantôme est au moins 12 fois plus faible que l'objet recopié
REFLET_RAPPORT = 10
REFLET_PIXELS = 150
LONGUEUR_MAX_PALE_M = 200  # une tache longue et pâle est un courant ou une vague
PALE = 20.0
SEUIL_SUR = 10.0  # 95 % des navires confirmés par l'AIS dépassent 15
CONTRASTE_MIN = 4.0  # un vrai navire se voit dans les deux polarisations
DEJA_LA = 5.0

RAISONS = {
    "avec_ais": "navire confirmé par l'AIS",
    "non_identifie": "non identifié",
    "ais_incertain": "sans AIS, mais là où l'AIS est mal capté",
    "ais_fige": "sans AIS, mais près d'un navire dont l'AIS répète une vieille position",
    "structure": "près d'une éolienne, d'une balise, d'un pont ou d'une jetée",
    "vehicule": "camion ou train d'une voie proche, dessiné dans l'eau par l'effet Doppler",
    "reflet": "reflet en croix d'un objet très brillant",
    "fantome": "écho fantôme d'un objet très brillant",
    "deja_la": "déjà au même endroit 12 ou 24 jours plus tôt",
    "forme": "longue tache pâle, comme un courant ou une vague",
    "faible": "trop pâle, ou visible dans une seule polarisation",
}


def lire_formes(zone_nom: str, nom: str) -> list:
    """Les points et les lignes d'un fichier d'OpenStreetMap."""
    formes = []
    chemin = config.DONNEES / "brut" / "cotes" / zone_nom / f"{nom}.json"
    for element in json.loads(chemin.read_text("utf-8"))["elements"]:
        if "lon" in element:
            formes.append(shapely.Point(element["lon"], element["lat"]))
        for morceau in [element, *element.get("members", [])]:
            points = [(p["lon"], p["lat"]) for p in morceau.get("geometry") or [] if p]
            if len(points) > 1:
                formes.append(shapely.LineString(points))
    return formes


def lire_structures(zone_nom: str) -> dict[str, list]:
    """Tout ce qui est fixe en mer dans OpenStreetMap, rangé par sorte."""
    return {nom: lire_formes(zone_nom, nom) for nom in MARGES_M}


def pres_d_une_structure(d: list[dict], structures: dict[str, list], lat_milieu: float) -> np.ndarray:
    """Pour chaque point brillant : est-il dans la marge d'une structure connue ?"""
    points = en_metres(shapely.points([x["lon"] for x in d], [x["lat"] for x in d]), lat_milieu)
    demi = np.array([x["longueur_m"] / 2 for x in d])
    pres = np.zeros(len(d), bool)
    for nom, formes in structures.items():
        if formes and len(d):
            arbre = shapely.STRtree([en_metres(f, lat_milieu) for f in formes])
            pres |= arbre.query_nearest(points, return_distance=True, all_matches=False)[1] < MARGES_M[nom] + demi
    return pres


def lire_voies(zone_nom: str, mer, geo) -> np.ndarray:
    """Les routes et les rails proches de la mer, coupés en petits segments droits.

    Une ligne par segment : ligne et colonne de chaque bout dans l'image, puis vitesse possible.
    """
    proche = mer.buffer(DISTANCE_VOIE_M / METRES_PAR_DEGRE)
    shapely.prepare(proche)
    segments = [np.empty((0, 5))]
    for nom, vitesse in VITESSES_MAX_KMH.items():
        for forme in lire_formes(zone_nom, nom):
            if forme.geom_type == "LineString" and proche.intersects(forme):
                lon, lat = shapely.get_coordinates(forme).T
                bouts = np.column_stack(geo.vers_image(lon, lat))
                segments.append(np.column_stack([bouts[:-1], bouts[1:], np.full(len(bouts) - 1, vitesse)]))
    return np.concatenate(segments)


def vitesses_possibles(ligne: float, colonne: float, voies: np.ndarray, vue: PriseDeVue) -> np.ndarray:
    """À quelle vitesse (km/h) un véhicule devrait-il rouler pour être dessiné ici ?

    L'effet Doppler déplace l'image d'une ligne à l'autre, jamais d'une colonne à l'autre. On prend
    donc les points des voies situés sur la même colonne. Seules les vitesses possibles sont renvoyées.
    """
    bas, haut = np.minimum(voies[:, 1], voies[:, 3]), np.maximum(voies[:, 1], voies[:, 3])
    ligne_a, colonne_a, ligne_b, colonne_b, vitesse_max = voies[(bas <= colonne) & (colonne < haut)].T
    part = (colonne - colonne_a) / (colonne_b - colonne_a)
    sur_la_voie = ligne_a + part * (ligne_b - ligne_a)
    # Seule compte la part de la vitesse qui éloigne du satellite, donc dans le sens des colonnes.
    eloignement = abs(colonne_b - colonne_a) / np.hypot(ligne_b - ligne_a, colonne_b - colonne_a)
    vitesses = abs(ligne - sur_la_voie) / abs(vue.decalage_lignes(colonne, eloignement / 3.6))
    return np.sort(vitesses[vitesses <= vitesse_max])


def maximum(image: np.ndarray, ligne: int, colonne: int, demi_lignes: int, demi_colonnes: int) -> float:
    morceau = image[
        max(ligne - demi_lignes, 0) : max(ligne + demi_lignes + 1, 0),
        max(colonne - demi_colonnes, 0) : max(colonne + demi_colonnes + 1, 0),
    ]
    return float(morceau.max()) if morceau.size else 0.0


def est_un_fantome(images: dict, ligne: int, colonne: int, distance: int) -> bool:
    """Y a-t-il un objet beaucoup plus brillant, juste à la distance des fantômes ?"""
    return any(
        maximum(image, ligne + sens * distance, colonne, 12, 6)
        > FANTOME_RAPPORT * max(maximum(image, ligne, colonne, 6, 4), 1)
        for image in images.values()
        for sens in (-1, 1)
    )


def est_un_reflet(images: dict, ligne: int, colonne: int) -> bool:
    """Un objet énorme dessine une croix : des reflets sur sa ligne et sur sa colonne."""
    return any(
        max(maximum(image, ligne, colonne, REFLET_PIXELS, 3), maximum(image, ligne, colonne, 3, REFLET_PIXELS))
        > REFLET_RAPPORT * max(maximum(image, ligne, colonne, 6, 4), 1)
        for image in images.values()
    )


def carre(image: np.ndarray, ligne: int, colonne: int) -> np.ndarray:
    """Un carré de 1,2 km autour d'un point, complété par des zéros au bord de l'image."""
    sortie = np.zeros((2 * RAYON_CARRE + 1, 2 * RAYON_CARRE + 1), image.dtype)
    haut, gauche = ligne - RAYON_CARRE, colonne - RAYON_CARRE
    morceau = image[max(haut, 0) : max(ligne + RAYON_CARRE + 1, 0), max(gauche, 0) : max(colonne + RAYON_CARRE + 1, 0)]
    y, x = max(-haut, 0), max(-gauche, 0)
    sortie[y : y + morceau.shape[0], x : x + morceau.shape[1]] = morceau
    return sortie


def raison_d_ecarter(d: dict, structure: bool, voies: np.ndarray, images: dict, vue: PriseDeVue, avant: list) -> str | None:
    """La première raison de ne pas garder ce point, ou None s'il ressemble à un navire.

    voies : les routes et les rails de lire_voies.
    avant : le même carré de mer sur les images plus anciennes.
    """
    ligne, colonne = round(d["ligne"]), round(d["colonne"])
    if structure:
        return "structure"
    if len(vitesses_possibles(d["ligne"], d["colonne"], voies, vue)):
        return "vehicule"
    if est_un_reflet(images, ligne, colonne):
        return "reflet"
    if est_un_fantome(images, ligne, colonne, vue.distance_fantome(colonne)):
        return "fantome"
    if any(contraste(c) > DEJA_LA for c in avant):
        return "deja_la"
    # Un navire très brillant bave et paraît 2 à 3 fois trop long : sa longueur ne prouve donc rien.
    if d["ecart"] <= PALE and d["longueur_m"] > LONGUEUR_MAX_PALE_M:
        return "forme"
    if d["ecart"] < SEUIL_SUR or min(contraste(carre(image, ligne, colonne)) for image in images.values()) < CONTRASTE_MIN:
        return "faible"
    return None

