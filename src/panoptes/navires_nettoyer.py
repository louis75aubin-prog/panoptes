"""Prépare les navires vus par radar, à partir des fichiers de Global Fishing Watch (GFW).

Ce sont les détections de GFW, pas celles de Panoptès. On garde un seul jour, dans la
zone, et on ne lit jamais la colonne « mmsi » : l'identité des navires n'entre pas ici.

    python -m panoptes.navires_nettoyer 2026-11-24

Les deux fichiers se téléchargent à la main, avec un compte gratuit, puis se rangent
dans data/brut/navires/ sans changer leur nom :
https://globalfishingwatch.org/data-download/datasets/public-sar-vessel-detections:v20231026
"""

import argparse
import json
import re
from collections import Counter
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pyarrow.csv as pc
import shapely
from shapely.geometry import mapping

from panoptes import config

DETECTIONS = r"sar_vessel_detections_pipev\d+"
PASSAGES = r"sar_detections_footprints"
COLONNES_DETECTIONS = ["timestamp", "lat", "lon", "presence_score", "length_m", "matched_category"]
COLONNES_PASSAGES = ["date", "start_time", "footprint_wkt"]

PRESENCE_MIN = 0.7  # GFW a déjà retiré les détections moins sûres que ça
PRECISION_DEGRES = 0.01  # environ 1 km : assez pour un globe
BLOC_OCTETS = 32_000_000  # le fichier est lu par morceaux, pour économiser la mémoire

# Les types de GFW, traduits. Un mot absent d'ici arrête le programme : on ne devine pas.
SANS_AIS = "unmatched"
TYPES = {
    "fishing": "peche",
    "cargo": "cargo",
    "passenger": "passagers",
    "carrier": "transport_poisson",
    "bunker": "ravitailleur",
    "support": "soutien",
    "seismic": "recherche_sismique",
    "seismic_vessel": "recherche_sismique",  # le mot employé dans les vrais fichiers de 2026
    "gear": "materiel_peche",
    "other": "autre",
    "other_non_fishing": "autre",
    "insufficient_data": "inconnu",
    "inactive": "inconnu",
    "discrepancy": "inconnu",
    "noisy_vessel": "inconnu",
    "unknown": "inconnu",
}


def choisir_fichier(motif: str, jour: date, dossier: Path) -> Path:
    """Le fichier du mois entier, sinon celui du mois en cours s'il va assez loin."""
    candidats = []
    for chemin in dossier.glob("*.csv"):
        trouve = re.fullmatch(motif + r"_(\d{6})(\d{2})?\.csv", chemin.name)
        if trouve and trouve[1] == f"{jour:%Y%m}" and int(trouve[2] or 31) >= jour.day:
            candidats.append((int(trouve[2] or 99), chemin.name, chemin))
    if not candidats:
        raise SystemExit(f"Aucun fichier « {motif}_{jour:%Y%m} » dans {dossier}. Télécharge-le chez GFW.")
    return max(candidats)[-1]


def lire_jour(chemin: Path, colonnes: list[str], jour: date) -> Iterator[dict]:
    """Donne une à une les lignes du jour demandé. La première colonne est la date."""
    lecteur = pc.open_csv(
        chemin,
        read_options=pc.ReadOptions(block_size=BLOC_OCTETS),
        convert_options=pc.ConvertOptions(
            include_columns=colonnes, column_types={nom: "string" for nom in colonnes}
        ),
    )
    debut = jour.isoformat()
    for bloc in lecteur:
        dates = bloc.column(0).to_pylist()
        if voulues := [n for n, d in enumerate(dates) if d and d.startswith(debut)]:
            yield from bloc.take(voulues).to_pylist()


def minute_du_jour(instant: str) -> int:
    """« 2026-11-24 05:42:11 UTC » donne 342."""
    heure, minute = re.match(r"\d{4}-\d\d-\d\d[ T](\d\d):(\d\d)", instant).groups()
    return int(heure) * 60 + int(minute)


def classer(categorie: str) -> dict:
    """Un signal AIS a-t-il été relié au navire, et de quel type est-il ?"""
    if categorie == SANS_AIS:
        return {"ais": False, "type": "inconnu"}
    return {"ais": True, "type": TYPES[categorie.strip().lower().replace(" ", "_").replace("-", "_")]}


def garder_detections(lignes: Iterator[dict], zone: config.Zone) -> tuple[list[dict], Counter]:
    objets, comptes = [], Counter()
    for ligne in lignes:
        comptes["monde"] += 1
        lat, lon = float(ligne["lat"]), float(ligne["lon"])
        if not (zone.lat_min <= lat <= zone.lat_max and zone.lon_min <= lon <= zone.lon_max):
            continue
        if float(ligne["presence_score"]) < PRESENCE_MIN:
            comptes["trop_incertaines"] += 1
            continue
        proprietes = classer(ligne["matched_category"]) | {
            "longueur_m": round(float(ligne["length_m"])),
            "minute": minute_du_jour(ligne["timestamp"]),
        }
        comptes["avec_ais" if proprietes["ais"] else "sans_ais"] += 1
        # 3 décimales = environ 100 m, plus fin que la taille d'un pixel du globe
        point = {"type": "Point", "coordinates": [round(lon, 3), round(lat, 3)]}
        objets.append({"type": "Feature", "properties": proprietes, "geometry": point})
    return objets, comptes


def garder_passages(lignes: Iterator[dict], zone: config.Zone) -> list[dict]:
    """Les morceaux de mer que le satellite a regardés ce jour-là, avec l'heure."""
    cadre = shapely.box(zone.lon_min, zone.lat_min, zone.lon_max, zone.lat_max)
    objets = []
    for ligne in lignes:
        forme = shapely.make_valid(shapely.from_wkt(ligne["footprint_wkt"]))
        if not forme.intersects(cadre):
            continue
        forme = shapely.set_precision(forme.intersection(cadre).simplify(PRECISION_DEGRES), PRECISION_DEGRES)
        surfaces = [f for f in shapely.get_parts(forme) if f.geom_type == "Polygon"]
        if surfaces:
            objets.append(
                {
                    "type": "Feature",
                    "properties": {"minute": minute_du_jour(ligne["start_time"])},
                    "geometry": mapping(shapely.multipolygons(surfaces)),
                }
            )
    return objets


def nettoyer(jour: date, zone_nom: str) -> Path:
    config.verifier_jour_passe(jour)
    zone = config.lire_zone(zone_nom)
    brut = config.DONNEES / "brut" / "navires"
    fichier_detections = choisir_fichier(DETECTIONS, jour, brut)
    fichier_passages = choisir_fichier(PASSAGES, jour, brut)

    navires, comptes = garder_detections(lire_jour(fichier_detections, COLONNES_DETECTIONS, jour), zone)
    passages = garder_passages(lire_jour(fichier_passages, COLONNES_PASSAGES, jour), zone)
    if not comptes["monde"] or not passages:
        raise SystemExit(f"Ces fichiers ne contiennent rien pour le {jour} : ils s'arrêtent peut-être avant.")

    sortie = config.DONNEES / "propre" / "navires" / jour.isoformat() / zone_nom
    sortie.mkdir(parents=True, exist_ok=True)
    for nom, objets in (("detections", navires), ("passages", passages)):
        contenu = {"type": "FeatureCollection", "features": objets}
        (sortie / f"{nom}.geojson").write_text(json.dumps(contenu, separators=(",", ":")), "utf-8")
    fiche = {
        "source": "Global Fishing Watch",
        "adresse": "https://globalfishingwatch.org/data-download/datasets/public-sar-vessel-detections:v20231026",
        "licence": "CC BY-NC 4.0 - https://creativecommons.org/licenses/by-nc/4.0/",
        "fichiers": [fichier_detections.name, fichier_passages.name],
        "recupere_le": date.fromtimestamp(fichier_detections.stat().st_mtime).isoformat(),
        "jour": jour.isoformat(),
        "zone": zone.nom,
        "detections_monde": comptes["monde"],
        "detections_zone": len(navires),
        "avec_ais_associe": comptes["avec_ais"],
        "sans_ais_associe": comptes["sans_ais"],
        "passages": len(passages),
        "modifications": "découpé au jour et à la zone, numéros des navires (MMSI) non lus, contours simplifiés",
    }
    (sortie / "source.json").write_text(json.dumps(fiche, indent=2, ensure_ascii=False), "utf-8")
    print(f"Monde {comptes['monde']:,} -> zone {len(navires):,}, dont {comptes['sans_ais']:,} sans AIS associé")
    return sortie


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Prépare les navires vus par radar, pour la carte")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("--zone", default="europe_moyen_orient")
    options = lecteur.parse_args()
    print("Terminé :", nettoyer(options.jour, options.zone))
