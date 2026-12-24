"""Télécharge les tracés de câbles sous-marins et les fonds de carte utiles au tri.

    python -m panoptes.cables_telecharger
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from panoptes import config
from panoptes.outils import TAILLE_MAX, telecharger_json

# Couches d'EMODnet et type de câble annoncé par la source
COUCHES_EMODNET = {
    "bshcontiscables": "telecom",  # Allemagne
    "cicacables": "telecom",  # Espagne (sud)
    "maltacables": "telecom",  # Malte
    "shomcables": "telecom",  # France, cartes marines
    "sigcables": "telecom",  # France, câbles nommés
    "ukfibrecables": "telecom",  # Royaume-Uni, plateformes en mer
    "pcablesbshcontis": "electrique",  # Allemagne
    "pcablesnve": "electrique",  # Norvège
    "pcablesshom": "electrique",  # France
}

EMODNET = (
    "https://ows.emodnet-humanactivities.eu/wfs?service=WFS&version=2.0.0&request=GetFeature"
    "&typeNames=emodnet:{couche}&outputFormat=application/json&srsName=EPSG:4326"
)
MARINE_REGIONS = (
    "https://geo.vliz.be/geoserver/MarineRegions/wfs?service=WFS&version=2.0.0&request=GetFeature"
    "&typeNames=MarineRegions:eez&cql_filter=mrgid={mrgid}&outputFormat=application/json"
)
TERRE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_land.geojson"
OVERPASS = "https://overpass-api.de/api/interpreter"

# Dans OpenStreetMap, un câble sous-marin peut être étiqueté de plusieurs façons.
REQUETE_OSM = """
[out:json][timeout:120][bbox:{z.lat_min},{z.lon_min},{z.lat_max},{z.lon_max}];
(
  way["seamark:type"="cable_submarine"];
  way["man_made"="submarine_cable"];
  way["communication"="line"]["submarine"="yes"];
  way["communication"="line"]["location"~"underwater|undersea"];
  way["telecom"="cable"]["submarine"="yes"];
  way["telecom:medium"]["location"~"underwater|undersea"];
  way["power"="cable"]["submarine"="yes"];
  way["power"="cable"]["location"~"underwater|undersea"];
);
out tags geom;
"""

SOURCES = {
    "emodnet": {
        "source": "EMODnet Human Activities, données assemblées par Cogea Srl",
        "adresse": "https://emodnet.ec.europa.eu/en/human-activities",
        "licence": "CC BY 4.0 - https://creativecommons.org/licenses/by/4.0/",
    },
    "openstreetmap": {
        "source": "© les contributeurs d'OpenStreetMap",
        "adresse": "https://www.openstreetmap.org/copyright",
        "licence": "ODbL 1.0 - https://opendatacommons.org/licenses/odbl/1-0/",
    },
    "eaux_masquees": {
        "source": "Flanders Marine Institute, marineregions.org",
        "adresse": "https://www.marineregions.org/",
        "licence": "CC BY 4.0 - https://creativecommons.org/licenses/by/4.0/",
    },
    "terre": {
        "source": "Natural Earth",
        "adresse": "https://www.naturalearthdata.com/",
        "licence": "Domaine public",
    },
}


def dossier_brut() -> Path:
    return config.DONNEES / "brut" / "cables"


def telecharger(zone_nom: str, reglage: dict) -> Path:
    zone = config.lire_zone(zone_nom)
    config.verifier_place(TAILLE_MAX, accord=False)
    dossier = dossier_brut()
    dossier.mkdir(parents=True, exist_ok=True)

    travaux = [
        (EMODNET.format(couche=couche), dossier / f"emodnet_{couche}.json")
        for couche in COUCHES_EMODNET
    ]
    for eaux in config.lire_fichier_zone(zone_nom).get("eaux_masquees", []):
        mrgid = eaux["mrgid"]
        travaux.append((MARINE_REGIONS.format(mrgid=mrgid), dossier / f"eaux_{mrgid}.json"))
    travaux.append((TERRE, dossier / "terre.json"))
    travaux.append((OVERPASS, dossier / "openstreetmap.json", {"data": REQUETE_OSM.format(z=zone)}))

    with ThreadPoolExecutor(reglage["telechargements_en_parallele"]) as equipe:
        list(equipe.map(lambda t: telecharger_json(*t), travaux))
    fiche = {"zone": zone.nom, "telecharge_le": date.today().isoformat(), "sources": SOURCES}
    (dossier / "source.json").write_text(json.dumps(fiche, indent=2, ensure_ascii=False), "utf-8")
    return dossier


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Télécharge les câbles sous-marins")
    lecteur.add_argument("--zone", default="europe_moyen_orient")
    lecteur.add_argument("--reglage", default="leger", choices=["leger", "complet"])
    options = lecteur.parse_args()
    print("Terminé :", telecharger(options.zone, config.lire_reglage(options.reglage)))
