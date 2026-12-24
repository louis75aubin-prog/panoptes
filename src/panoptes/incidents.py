"""Prépare les câbles abîmés en mer Baltique pour la carte : data/web/incidents.json.

    python -m panoptes.incidents

Tout est écrit à la main dans zones/incidents.toml. Ici, on vérifie seulement que chaque incident a de quoi être montré :
une date, un lieu approximatif, l'état de l'enquête, et deux sources d'éditeurs différents.

Ce programme ne lit aucun bateau : les incidents et les détections de la carte n'ont rien à voir.
"""

import argparse
import json
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from panoptes import config

TEXTES = ("id", "nom", "quand", "court", "lieu", "indice", "fait", "etat", "enquete")


def lire_les_incidents() -> dict:
    """La liste, du plus ancien au plus récent, et le jour où les sources ont été relues."""
    lus = tomllib.loads((config.RACINE / "zones" / "incidents.toml").read_text("utf-8"))
    for i in lus["incidents"]:
        nom = i.get("nom", "sans nom")
        if vides := [champ for champ in TEXTES if not i.get(champ)]:
            raise ValueError(f"Il manque {', '.join(vides)} pour « {nom} »")
        adresses = [urlsplit(source["url"]) for source in i["sources"]]
        if len({adresse.netloc for adresse in adresses}) < 2 or any(adresse.scheme != "https" for adresse in adresses):
            raise ValueError(f"Il faut deux sources d'éditeurs différents, en https, pour « {nom} »")
        i["jour"] = i["jour"].isoformat()
    lus["incidents"].sort(key=lambda i: i["jour"])
    return {"verifie": lus["verifie"].isoformat(), "incidents": lus["incidents"]}


def exporter() -> Path:
    prets = lire_les_incidents()
    sortie = config.DONNEES / "web" / "incidents.json"
    sortie.write_text(json.dumps(prets, ensure_ascii=False), "utf-8")
    for i in prets["incidents"]:
        print(f"{i['quand']:<28}{i['nom']:<46}{i['etat']:<22}{len(i['sources'])} sources")
    return sortie


if __name__ == "__main__":
    argparse.ArgumentParser(description="Prépare les câbles abîmés en mer Baltique pour la carte").parse_args()
    print("Terminé :", exporter())
