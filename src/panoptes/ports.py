"""Compte les détections à moins de 50 km d'une vingtaine de grands ports : data/web/ports.json.

    python -m panoptes.ports        après panoptes.navires_jours

Les textes, les sources et les places sont dans zones/ports.toml. Ici, on ne fait que compter.

Ces données s'arrêtent à 1 km des côtes : les bateaux à quai, dans le port, n'y sont pas. Un port posé sur un fleuve, comme
Hambourg, n'a presque pas de mer autour de lui. La fiche donne donc aussi la part du cercle qui est de la mer, et le nombre
de jours où le satellite en a regardé au moins un morceau.
"""

import argparse
import json
import math
import tomllib
from datetime import date
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import shape

from panoptes import config
from panoptes.carte_exporter import surface
from panoptes.navires_jours import lire_objets, lire_un_jour

RAYON_KM = 50
RAYON_TERRE_KM = 6371.0
COTES = ("nord", "est", "sud", "ouest")


def lire_les_ports() -> list[dict]:
    ports = tomllib.loads((config.RACINE / "zones" / "ports.toml").read_text("utf-8"))["ports"]
    for p in ports:
        if p["phrase"].count(". ") or not p["phrase"].endswith(".") or not p["source"]["url"].startswith("https://"):
            raise ValueError(f"Il faut une seule phrase et une source pour « {p['nom']} »")
        if p["cote"] not in COTES or p["rang"] not in (1, 2):
            raise ValueError(f"Côté ou rang inconnu pour « {p['nom']} »")
    return ports


def distances_km(lieu: tuple[float, float], lons: np.ndarray, lats: np.ndarray) -> np.ndarray:
    """La distance à vol d'oiseau, sur une Terre ronde (formule de haversine)."""
    lon, lat = np.radians(lieu)
    lons, lats = np.radians(lons), np.radians(lats)
    a = np.sin((lats - lat) / 2) ** 2 + math.cos(lat) * np.cos(lats) * np.sin((lons - lon) / 2) ** 2
    return 2 * RAYON_TERRE_KM * np.arcsin(np.sqrt(a))


def cercle(lieu: tuple[float, float], km: float) -> shapely.Polygon:
    """Le même cercle que celui dessiné sur la carte (incidents.js)."""
    lon, lat = lieu
    haut = km / 111.32
    angles = np.linspace(0, 2 * math.pi, 65)
    return shapely.Polygon(np.column_stack([lon + haut / math.cos(math.radians(lat)) * np.cos(angles), lat + haut * np.sin(angles)]))


def compter(points: list[dict], lieu: tuple[float, float]) -> dict:
    """Les détections à moins de 50 km, avec et sans signal associé."""
    if not points:
        return {"avec_ais": 0, "sans_ais": 0}
    lons, lats = np.array([p["geometry"]["coordinates"] for p in points]).T
    pres = distances_km(lieu, lons, lats) < RAYON_KM
    ais = np.array([p["properties"]["ais"] for p in points])
    return {"avec_ais": int((pres & ais).sum()), "sans_ais": int((pres & ~ais).sum())}


def exporter() -> Path:
    web = config.DONNEES / "web"
    jours = [r["jour"] for r in json.loads((web / "jours" / "resume.json").read_text("utf-8"))]
    terre = shapely.union_all([shapely.make_valid(shape(o["geometry"])) for o in lire_objets(web / "fond" / "terre.geojson")])
    ports = lire_les_ports()
    for p in ports:
        rond = cercle(p["lieu"], RAYON_KM)
        p["mer"] = rond.difference(terre)
        p["part_mer"] = round(surface(p["mer"]) / surface(rond), 2)
        p["avec_ais"] = p["sans_ais"] = p["jours_vus"] = 0

    for jour in jours:
        dossier, _, passages = lire_un_jour(date.fromisoformat(jour))
        points = lire_objets(dossier / "detections.geojson")
        for p in ports:
            compte = compter(points, p["lieu"])
            p["avec_ais"] += compte["avec_ais"]
            p["sans_ais"] += compte["sans_ais"]
            p["jours_vus"] += any(shapely.make_valid(forme).intersects(p["mer"]) for forme in passages)

    garder = ("id", "nom", "pays", "lieu", "cote", "rang", "phrase", "source", "part_mer", "avec_ais", "sans_ais", "jours_vus")
    bilan = {"premier": jours[0], "dernier": jours[-1], "jours": len(jours), "rayon_km": RAYON_KM}
    sortie = web / "ports.json"
    sortie.write_text(json.dumps({**bilan, "ports": [{c: p[c] for c in garder} for p in ports]}, ensure_ascii=False), "utf-8")
    for p in ports:
        print(f"{p['nom']:<20}{p['avec_ais'] + p['sans_ais']:>6} détections, vu {p['jours_vus']:>2} jours sur {len(jours)}, {p['part_mer']:>4.0%} de mer")
    return sortie


if __name__ == "__main__":
    argparse.ArgumentParser(description="Compte les détections autour des grands ports").parse_args()
    print("Terminé :", exporter())
