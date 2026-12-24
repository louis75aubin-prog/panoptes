"""Sépare la mer de la terre avec le trait de côte d'OpenStreetMap.

Le fond du globe est trop grossier pour chercher des navires : à cette échelle, un port
ou un îlot de travers donnerait des centaines de fausses alertes.
"""

import json
from pathlib import Path

import numpy as np
import shapely

from panoptes import config

DISTANCE_COTE_M = 200  # quais, jetées et navires amarrés : on ne cherche rien si près
METRES_PAR_DEGRE = 111_195
DECALAGE = 1e-6  # environ 10 cm, pour regarder de chaque côté du trait


def en_metres(geometrie, lat_milieu: float):
    """Un plan local en mètres : assez juste sur quelques centaines de kilomètres."""
    echelle = np.array([METRES_PAR_DEGRE * np.cos(np.radians(lat_milieu)), METRES_PAR_DEGRE])
    return shapely.transform(geometrie, lambda p: p * echelle)


def en_degres(geometrie, lat_milieu: float):
    echelle = np.array([METRES_PAR_DEGRE * np.cos(np.radians(lat_milieu)), METRES_PAR_DEGRE])
    return shapely.transform(geometrie, lambda p: p / echelle)


def separer(traits: list[np.ndarray], cadre):
    """Découpe le cadre le long des côtes, puis trouve quels morceaux sont de l'eau.

    Règle d'OpenStreetMap : en suivant le trait, la terre est à gauche et l'eau à droite.
    """
    lignes = [shapely.LineString(t).intersection(cadre) for t in traits]
    reseau = shapely.union_all([*lignes, cadre.boundary])
    morceaux = np.array(shapely.get_parts(shapely.polygonize(shapely.get_parts(reseau))))

    debuts = np.concatenate([t[:-1] for t in traits])
    fins = np.concatenate([t[1:] for t in traits])
    sens = fins - debuts
    longueurs = np.hypot(*sens.T)
    utiles = longueurs > 0
    a_droite = np.column_stack([sens[:, 1], -sens[:, 0]])[utiles] / longueurs[utiles, None]
    eau = shapely.points((debuts + fins)[utiles] / 2 + a_droite * DECALAGE)

    votes = np.zeros(len(morceaux))
    shapely.prepare(morceaux)
    arbre = shapely.STRtree(morceaux)
    for points, voix in ((eau, 1), (shapely.points((debuts + fins)[utiles] / 2 - a_droite * DECALAGE), -1)):
        numeros, candidats = arbre.query(points)  # tri rapide par rectangles
        dedans = shapely.contains(morceaux[candidats], points[numeros])  # puis le vrai test
        np.add.at(votes, candidats[dedans], voix)
    return shapely.union_all(morceaux[votes > 0])


def lire_traits(chemin: Path) -> list[np.ndarray]:
    elements = json.loads(chemin.read_text("utf-8"))["elements"]
    return [np.array([(p["lon"], p["lat"]) for p in e["geometry"]]) for e in elements if e["type"] == "way"]


def mer(zone_nom: str):
    """La mer de la zone, à plus de 200 m des côtes. Calculée une fois, puis gardée."""
    garde = config.DONNEES / "propre" / "cotes" / f"{zone_nom}.wkb"
    if garde.exists():
        return shapely.from_wkb(garde.read_bytes())
    zone = config.lire_zone(zone_nom)
    cadre = shapely.box(zone.lon_min, zone.lat_min, zone.lon_max, zone.lat_max)
    eau = separer(lire_traits(config.DONNEES / "brut" / "cotes" / zone_nom / "cotes.json"), cadre)
    milieu = (zone.lat_min + zone.lat_max) / 2
    large = en_metres(eau, milieu).simplify(5).buffer(-DISTANCE_COTE_M, quad_segs=2)
    resultat = en_degres(large, milieu)
    garde.parent.mkdir(parents=True, exist_ok=True)
    garde.write_bytes(shapely.to_wkb(resultat))
    return resultat
