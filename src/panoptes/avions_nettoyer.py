"""Transforme les fichiers bruts d'adsb.lol en un petit tableau pour la carte.

On garde seulement la zone, un point par avion et par pas de temps, et on
SUPPRIME l'identifiant et l'indicatif des avions : la carte montre du trafic,
elle ne suit personne.

    python -m panoptes.avions_nettoyer 2026-11-24
"""

import argparse
import gzip
import json
from datetime import date
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from panoptes import config
from panoptes.avions_telecharger import dossier_brut

# Une ligne du fichier = 16 octets (format décrit dans readsb, globe_index.h)
LIGNE = np.dtype([("hex", "<u4"), ("lat", "<i4"), ("lon", "<i4"), ("alt", "<i2"), ("vit", "<i2")])
MARQUEUR = 0x0E7F7C9D  # annonce une nouvelle tranche de 10 secondes
LIGNE_INFO = 1 << 30  # latitude impossible : la ligne contient un indicatif, pas une position
AU_SOL = -123
ALTITUDE_INCONNUE = -124
VITESSE_INCONNUE = -1  # toute vitesse négative est traitée comme inconnue
VITESSE_MAX_KMH = 2500  # au-dessus, c'est une erreur de transmission

# Comment la position a été obtenue
ADSB = [0, 1, 8]  # envoyée par l'avion lui-même
MLAT = [5]  # calculée par plusieurs antennes au sol


def lire_positions(contenu: bytes) -> tuple[np.ndarray, np.ndarray]:
    """Renvoie les lignes de position et leur heure (millisecondes depuis 1970)."""
    lignes = np.frombuffer(contenu, LIGNE)
    est_marqueur = lignes["hex"] == MARQUEUR
    if not est_marqueur.any():
        raise ValueError("Ce fichier n'a pas le format attendu.")

    marqueurs = lignes[est_marqueur]
    # L'heure est coupée en deux moitiés de 32 bits, rangées dans lat et lon.
    haut = marqueurs["lat"].astype(np.int64) << 32
    bas = marqueurs["lon"].astype(np.uint32).astype(np.int64)
    heures = haut | bas

    # Chaque ligne appartient au dernier marqueur rencontré. Avant le premier
    # marqueur (numéro -1) se trouve le sommaire du fichier, qu'on ignore.
    numero = np.cumsum(est_marqueur) - 1
    garder = ~est_marqueur & (numero >= 0) & (lignes["lat"] < LIGNE_INFO)
    return lignes[garder], heures[numero[garder]]


def garder_zone(lignes, temps, zone: config.Zone):
    lat, lon = lignes["lat"] / 1e6, lignes["lon"] / 1e6
    dedans = (
        (lat >= zone.lat_min) & (lat <= zone.lat_max) & (lon >= zone.lon_min) & (lon <= zone.lon_max)
    )
    return lignes[dedans], temps[dedans]


def alleger(lignes, temps, pas_secondes: int):
    """Garde la première position de chaque avion dans chaque pas de temps."""
    avion = (lignes["hex"] & 0x1FFFFFF).astype(np.int64)
    pas = temps // (pas_secondes * 1000)
    cle = pas << 25 | avion  # un numéro unique par couple (pas de temps, avion)
    _, premiers = np.unique(cle, return_index=True)
    premiers.sort()  # remet dans l'ordre du temps
    return lignes[premiers], temps[premiers]


def en_tableau(lignes, temps) -> pa.Table:
    """Convertit en unités lisibles. L'identifiant de l'avion n'est PAS copié."""
    # On passe en nombres à virgule AVANT de multiplier : ces valeurs tiennent sur
    # 16 bits (32 767 au maximum) et 1 400 x 25 déborderait en devenant négatif.
    alt = lignes["alt"].astype(np.float64)
    vitesse = lignes["vit"].astype(np.float64) / 10 * 1.852  # dixièmes de noeud -> km/h
    genre = (lignes["hex"] >> 27) & 0x1F
    methode = np.where(np.isin(genre, ADSB), "adsb", np.where(np.isin(genre, MLAT), "mlat", "autre"))
    return pa.table(
        {
            "temps": pa.array(temps, pa.timestamp("ms", "UTC")),
            "lat": pa.array(lignes["lat"] / 1e6, pa.float32()),
            "lon": pa.array(lignes["lon"] / 1e6, pa.float32()),
            "altitude_m": pa.array(  # l'altitude est comptée par paquets de 25 pieds
                alt * 25 * 0.3048, pa.float32(), mask=(alt == AU_SOL) | (alt == ALTITUDE_INCONNUE)
            ),
            "au_sol": pa.array(alt == AU_SOL),
            "vitesse_kmh": pa.array(vitesse, pa.float32(), mask=(vitesse < 0) | (vitesse > VITESSE_MAX_KMH)),
            "methode": pa.array(methode).cast(pa.dictionary(pa.int8(), pa.string())),
        }
    )


def nettoyer(jour: date, zone_nom: str, reglage_nom: str) -> Path:
    zone = config.lire_zone(zone_nom)
    pas = config.lire_reglage(reglage_nom)["avions_pas_secondes"]
    source = dossier_brut(jour)
    fichiers = sorted(source.glob("*.bin.gz"))
    if not fichiers:
        raise SystemExit(f"Aucun fichier dans {source}. Télécharge d'abord la journée.")

    dossier = config.DONNEES / "propre" / "avions" / jour.isoformat()
    dossier.mkdir(parents=True, exist_ok=True)
    sortie = dossier / f"{zone_nom}_{reglage_nom}.parquet"
    provisoire = sortie.with_suffix(".part")

    lues = dans_zone = gardees = vitesses_impossibles = 0
    ecrivain = None
    for fichier in fichiers:  # une demi-heure à la fois, pour économiser la mémoire
        lignes, temps = lire_positions(gzip.decompress(fichier.read_bytes()))
        lues += len(lignes)
        lignes, temps = garder_zone(lignes, temps, zone)
        dans_zone += len(lignes)
        lignes, temps = alleger(lignes, temps, pas)
        gardees += len(lignes)
        tableau = en_tableau(lignes, temps)
        connues = np.count_nonzero(lignes["vit"] != VITESSE_INCONNUE)
        vitesses_impossibles += connues - (len(tableau) - tableau["vitesse_kmh"].null_count)
        ecrivain = ecrivain or pq.ParquetWriter(provisoire, tableau.schema, compression="zstd")
        ecrivain.write_table(tableau)
    ecrivain.close()
    provisoire.rename(sortie)

    fiche = json.loads((source / "source.json").read_text("utf-8")) | {
        "zone": zone.nom,
        "pas_secondes": pas,
        "demi_heures": len(fichiers),
        "positions_monde": lues,
        "positions_zone": dans_zone,
        "positions_gardees": gardees,
        "vitesses_impossibles_mises_a_inconnu": int(vitesses_impossibles),
        "modifications": "découpé à la zone, allégé dans le temps, identifiants supprimés",
    }
    sortie.with_suffix(".source.json").write_text(json.dumps(fiche, indent=2, ensure_ascii=False), "utf-8")
    print(f"Monde {lues:,} -> zone {dans_zone:,} -> gardées {gardees:,}")
    return sortie


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Prépare une journée d'avions pour la carte")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("--zone", default="europe_moyen_orient")
    lecteur.add_argument("--reglage", default="leger", choices=["leger", "complet"])
    options = lecteur.parse_args()
    print("Terminé :", nettoyer(options.jour, options.zone, options.reglage))
