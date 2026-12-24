"""Reprend d'Orbitarium les bases de lancement qui sont dans ma zone : data/web/bases.json.

    python -m panoptes.bases

Orbitarium, mon autre site, tient déjà la liste des bases et de leurs tirs, faite avec le catalogue GCAT de Jonathan McDowell.
Je ne la recalcule pas : je lis son fichier en ligne, et je garde ce qu'il faut pour une fiche courte.
"""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from panoptes import config
from panoptes.navires_jours import ZONE
from panoptes.outils import lire_json

ORBITARIUM = "https://louis75aubin-prog.github.io/orbitarium/donnees/"
PREMIER_TIR = date(1957, 10, 4)  # Spoutnik : Orbitarium compte ses jours à partir de là


def annee(jours: int) -> int:
    return (PREMIER_TIR + timedelta(days=jours)).year


def garder(base: dict) -> dict:
    return {
        **{c: base[c] for c in ("id", "nom", "pays", "tirs", "rates", "satellites", "en_orbite")},
        "lieu": [round(base["lon"], 3), round(base["lat"], 3)],
        "en_mer": bool(base.get("mer")),
        "de": annee(base["premier"]),
        "a": annee(base["dernier"]),
    }


def exporter(source: str = ORBITARIUM) -> Path:
    zone = config.lire_zone(ZONE)
    bases = [garder(b) for b in lire_json(source + "bases.json") if zone.lat_min <= b["lat"] <= zone.lat_max and zone.lon_min <= b["lon"] <= zone.lon_max]
    if not bases:
        raise SystemExit("Aucune base dans la zone : le fichier d'Orbitarium a dû changer.")
    pris = lire_json(source + "meta.json")["maj_gcat"].split(" à ")[0]
    sortie = config.DONNEES / "web" / "bases.json"
    sortie.write_text(json.dumps({"pris": pris, "bases": bases}, ensure_ascii=False), "utf-8")
    for b in bases:
        print(f"{b['nom']:<24}{b['pays']:<14}{b['tirs']:>5} tirs, {b['en_orbite']:>5} satellites en orbite")
    return sortie


if __name__ == "__main__":
    argparse.ArgumentParser(description="Reprend d'Orbitarium les bases de lancement de la zone").parse_args()
    print("Terminé :", exporter())
