"""Compte les détections aux 7 passages (6 détroits et le canal de Suez), jour par jour : data/web/detroits.json.

    python -m panoptes.detroits        après panoptes.navires_jours

Les textes, les sources et les cadres sont dans zones/detroits.toml. Ici, on ne fait que compter.

Un nombre seul tromperait : le satellite ne regarde qu'une partie de la mer. Chaque compte est donc donné avec la part de
la mer du cadre qui a été regardée. Si elle est nulle, la page dit que le satellite n'est pas passé, et n'affiche pas zéro.
"""

import argparse
import json
import tomllib
from datetime import date
from pathlib import Path

import shapely
from shapely.geometry import shape

from panoptes import config
from panoptes.carte_exporter import surface
from panoptes.navires_jours import lire_objets, lire_un_jour

MARGE_DEGRES = 0.5  # on garde un peu de côte autour du cadre avant de découper
COTE_DEGRES = 0.02  # environ 2 km : ces données s'arrêtent à 1 km des côtes, et mon trait de côte est simplifié


def lire_les_detroits() -> list[dict]:
    detroits = tomllib.loads((config.RACINE / "zones" / "detroits.toml").read_text("utf-8"))["detroits"]
    for d in detroits:
        if len(d["phrases"]) != 3 or not d["source"]["url"].startswith("https://"):
            raise ValueError(f"Il faut trois phrases et une source pour « {d['nom']} »")
    return detroits


def part_regardee(terre, passages: list, zone: config.Zone) -> float:
    """La part de la mer du cadre que le satellite a regardée, de 0 à 1. Le bord des côtes ne compte pas : personne ne le voit.

    Le gris de la carte se dessine avec une marge de 5 km pour rester lisible. Dans un petit cadre, elle fausserait la mesure.
    """
    mer = shapely.box(zone.lon_min, zone.lat_min, zone.lon_max, zone.lat_max).difference(terre.buffer(COTE_DEGRES))
    return round(surface(mer.intersection(shapely.union_all(passages))) / surface(mer), 2) if passages else 0.0


def compter(points: list[dict], zone: config.Zone) -> dict:
    """Les détections dans le cadre, avec et sans signal associé."""
    dedans = []
    for point in points:
        lon, lat = point["geometry"]["coordinates"]
        if zone.lon_min <= lon < zone.lon_max and zone.lat_min <= lat < zone.lat_max:
            dedans.append(point["properties"]["ais"])
    return {"avec_ais": sum(dedans), "sans_ais": len(dedans) - sum(dedans)}


def exporter() -> Path:
    web = config.DONNEES / "web"
    jours = [r["jour"] for r in json.loads((web / "jours" / "resume.json").read_text("utf-8"))]
    terre = shapely.union_all([shapely.make_valid(shape(o["geometry"])) for o in lire_objets(web / "fond" / "terre.geojson")])
    detroits = lire_les_detroits()
    for d in detroits:
        ouest, sud, est, nord = d["limites"]
        d["zone"] = config.Zone(d["nom"], lat_min=sud, lat_max=nord, lon_min=ouest, lon_max=est)
        d["autour"] = shapely.box(ouest, sud, est, nord).buffer(MARGE_DEGRES)
        d["terre"] = terre.intersection(d["autour"])
        d["vus"], d["comptes"] = [], []

    for jour in jours:
        dossier, _, passages = lire_un_jour(date.fromisoformat(jour))
        points = lire_objets(dossier / "detections.geojson")
        for d in detroits:
            vus = [shapely.make_valid(p).intersection(d["autour"]) for p in passages if p.intersects(d["autour"])]
            d["vus"] += vus
            d["comptes"].append(
                {
                    **compter(points, d["zone"]),
                    "part_regardee": part_regardee(d["terre"], vus, d["zone"]),
                    "part_regardee_depuis": part_regardee(d["terre"], d["vus"], d["zone"]),  # depuis le premier jour, pour la lecture
                }
            )

    garder = ("id", "nom", "court", "limites", "phrases", "source", "comptes")
    sortie = web / "detroits.json"
    sortie.write_text(json.dumps({"jours": jours, "detroits": [{c: d[c] for c in garder} for d in detroits]}, ensure_ascii=False), "utf-8")
    for d in detroits:
        ligne = " ".join(f"{c['avec_ais'] + c['sans_ais']:>4}" if c["part_regardee"] else "   -" for c in d["comptes"])
        print(f"{d['court']:<16}{ligne}   regardé en tout : {d['comptes'][-1]['part_regardee_depuis']:.0%}")
    return sortie


if __name__ == "__main__":
    argparse.ArgumentParser(description="Compte les détections aux 7 passages, jour par jour").parse_args()
    print("Terminé :", exporter())
