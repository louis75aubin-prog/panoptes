"""Lit les fichiers de zone et de réglages, et contient les règles communes."""

import shutil
import tomllib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
DONNEES = RACINE / "data"

DECALAGE_MINIMUM = timedelta(hours=24)
TELECHARGEMENT_MAX_SANS_ACCORD = 2_000_000_000  # 2 Go
DONNEES_MAX = 150_000_000_000  # 150 Go


@dataclass(frozen=True)
class Zone:
    nom: str
    lat_min: float
    lat_max: float
    lon_min: float
    lon_max: float

    def __post_init__(self):
        if not (-90 <= self.lat_min < self.lat_max <= 90):
            raise ValueError(f"Latitudes impossibles dans la zone « {self.nom} »")
        if not (-180 <= self.lon_min < self.lon_max <= 180):
            raise ValueError(f"Longitudes impossibles dans la zone « {self.nom} »")


def lire_fichier_zone(nom_fichier: str) -> dict:
    return tomllib.loads((RACINE / "zones" / f"{nom_fichier}.toml").read_text("utf-8"))


def lire_zone(nom_fichier: str) -> Zone:
    contenu = lire_fichier_zone(nom_fichier)
    return Zone(nom=contenu["nom"], **contenu["limites"])


def lire_reglage(nom_fichier: str) -> dict:
    return tomllib.loads((RACINE / "reglages" / f"{nom_fichier}.toml").read_text("utf-8"))


def verifier_jour_passe(jour: date, maintenant: datetime | None = None) -> None:
    """Refuse un jour qui n'est pas terminé depuis au moins 24 h."""
    maintenant = maintenant or datetime.now(timezone.utc)
    fin_du_jour = datetime.combine(jour + timedelta(days=1), time(), timezone.utc)
    if maintenant - fin_du_jour < DECALAGE_MINIMUM:
        raise ValueError(f"{jour} est trop récent : il faut au moins 24 h de décalage.")


def verifier_place(octets: int, accord: bool) -> None:
    if octets > TELECHARGEMENT_MAX_SANS_ACCORD and not accord:
        raise SystemExit(f"{octets / 1e9:.1f} Go à télécharger : relance avec --accord si tu es d'accord.")
    DONNEES.mkdir(parents=True, exist_ok=True)
    deja = sum(f.stat().st_size for f in DONNEES.rglob("*") if f.is_file())
    if deja + octets > DONNEES_MAX:
        raise SystemExit("La limite de 150 Go serait dépassée.")
    if shutil.disk_usage(DONNEES).free < 2 * octets:
        raise SystemExit("Pas assez de place libre sur le disque.")
