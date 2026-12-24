"""Retrouve l'altitude de chaque point qui porte une note GPS, sans rien télécharger.

Les notes GPS (gps_telecharger) ont été gardées sans altitude. Les positions brutes du même jour
(avions_telecharger) l'ont, toutes les 10 secondes. On relie chaque note à la position la plus proche,
dans l'espace et dans le temps : c'est le même avion, sauf très rare croisement. Aucun identifiant
n'est lu ni gardé.

    python -m panoptes.gps_altitude 2026-11-24
"""

import argparse
import gzip
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy.spatial import cKDTree

from panoptes import config
from panoptes.avions_nettoyer import ALTITUDE_INCONNUE, AU_SOL, garder_zone, lire_positions
from panoptes.avions_telecharger import dossier_brut
from panoptes.gps_telecharger import dossier_gps

KM_PAR_SECONDE = 0.25  # un avion de ligne : 10 secondes d'écart comptent comme 2,5 km
ECART_MAX_KM = 4
PIED = 0.3048


def fichier_des_altitudes(jour: date, zone_nom: str) -> Path:
    return dossier_gps(jour) / f"{zone_nom}.altitude.parquet"


def reperes(lat, lon, temps_s) -> np.ndarray:
    """Trois distances en kilomètres : nord-sud, est-ouest, et le temps."""
    return np.column_stack([lat * 111.2, lon * 111.2 * np.cos(np.radians(lat)), temps_s * KM_PAR_SECONDE])


def associer(notes: np.ndarray, positions: np.ndarray, altitudes: np.ndarray) -> np.ndarray:
    """L'altitude de la position la plus proche de chaque note ; NaN s'il n'y en a pas d'assez proche."""
    if not len(positions) or not len(notes):
        return np.full(len(notes), np.nan)
    ecart, rang = cKDTree(positions).query(notes, distance_upper_bound=ECART_MAX_KM)
    return np.append(altitudes, np.nan)[np.where(np.isfinite(ecart), rang, len(altitudes))]


def executer(jour: date, zone_nom: str) -> Path:
    zone = config.lire_zone(zone_nom)
    minuit = datetime(jour.year, jour.month, jour.day, tzinfo=UTC).timestamp()
    tableau = pq.read_table(dossier_gps(jour) / f"{zone_nom}.parquet", columns=["temps_s", "lat", "lon", "au_sol"])
    t = {nom: tableau[nom].to_numpy() for nom in tableau.column_names}
    altitude = np.full(len(tableau), np.nan)
    for fichier in sorted(dossier_brut(jour).glob("*.bin.gz")):  # une demi-heure à la fois
        lignes, temps = garder_zone(*lire_positions(gzip.decompress(fichier.read_bytes())), zone)
        connue = (lignes["alt"] != AU_SOL) & (lignes["alt"] != ALTITUDE_INCONNUE)
        lignes, secondes = lignes[connue], temps[connue] / 1000 - minuit
        ici = np.flatnonzero((t["temps_s"] >= secondes.min() - 10) & (t["temps_s"] <= secondes.max() + 10) & ~t["au_sol"] & np.isnan(altitude))
        positions = reperes(lignes["lat"] / 1e6, lignes["lon"] / 1e6, secondes)
        altitude[ici] = associer(reperes(t["lat"][ici], t["lon"][ici], t["temps_s"][ici]), positions, lignes["alt"] * 25.0 * PIED)
    sortie = fichier_des_altitudes(jour, zone_nom)
    pq.write_table(pa.table({"altitude_m": pa.array(altitude, pa.float32(), from_pandas=True)}), sortie, compression="zstd")
    en_vol = ~t["au_sol"] & (t["lat"] >= zone.lat_min) & (t["lat"] <= zone.lat_max) & (t["lon"] >= zone.lon_min) & (t["lon"] <= zone.lon_max)
    print(jour, f"altitude retrouvée pour {np.isfinite(altitude[en_vol]).mean():.1%} des points en vol de la zone")
    return sortie


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Retrouve l'altitude des avions qui portent une note GPS")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("--zone", default="europe_moyen_orient")
    options = lecteur.parse_args()
    print("Terminé :", executer(options.jour, options.zone))
