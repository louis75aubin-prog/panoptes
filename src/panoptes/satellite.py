"""Prépare l'image de la Terre sous la carte : celle de la NASA, de jour ou de nuit, la même que dans Orbitarium.

    python -m panoptes.satellite jour        « Blue Marble », 2004, dans data/web/fond/satellite/
    python -m panoptes.satellite nuit        « Black Marble », 2016, avec les lumières des villes, dans data/web/fond/nuit/

L'image est coupée en petits carrés, les tuiles : le navigateur ne charge que celles qu'on regarde. Chaque niveau est deux
fois plus net que le précédent. Elles sont copiées avec le site : la carte marche alors sans connexion, et les visiteurs ne
contactent jamais la NASA. Une tuile déjà copiée n'est pas redemandée.

Ces images sont sans nuages, et bien plus vieilles que les détections. Elles servent de décor : on n'y repère aucun navire.
"""

import argparse
import json
import math
import time
import urllib.error
import urllib.request
import warnings
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np
import rasterio
from rasterio.errors import NotGeoreferencedWarning
from rasterio.io import MemoryFile

from panoptes import config
from panoptes.outils import QUI

NASA = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/{image}/GoogleMapsCompatible_Level8/{{z}}/{{y}}/{{x}}.{format}"
FONDS = {  # pour chaque fond : son dossier dans data/web/fond/, et où la NASA range ses tuiles
    "jour": ("satellite", NASA.format(image="BlueMarble_ShadedRelief_Bathymetry/default", format="jpeg")),
    "nuit": ("nuit", NASA.format(image="VIIRS_Black_Marble/default/2016-01-01", format="png")),
}
# La teinte de la nuit d'Orbitarium : des lumières plus chaudes, et une mer bleu nuit au lieu de noire (rouge, vert, bleu).
CHALEUR = np.array([1, 0.86, 0.62]) * 1.1
BLEU_NUIT = np.array([0.012, 0.02, 0.04]) * 255
COTE = 256  # la largeur d'une tuile de la NASA, en pixels ; les miennes en regroupent quatre, pour quatre fois moins de demandes
QUALITE = 80
ESSAIS = 4
ZONES_RADAR = ("danemark", "skagerrak", "kattegat_nord", "baltique")  # là où l'on s'approche le plus
MONDE = [-180, -85, 180, 85]
AUTOUR = (10, 8)  # degrés gardés autour de Los Angeles : sinon, sur un téléphone, on voyait le bord flou de l'image
TOUT_PRES = (3, 4)


def elargir(zone, marge: tuple[float, float]) -> list[float]:
    lon, lat = marge
    return [zone.lon_min - lon, zone.lat_min - lat, zone.lon_max + lon, zone.lat_max + lat]


def lire_les_niveaux() -> list[dict]:
    """Du plus large au plus proche : plus on s'approche, plus le morceau de Terre est petit. Sinon il faudrait 16 000 tuiles."""
    europe, los_angeles = config.lire_zone("europe_moyen_orient"), config.lire_zone("los_angeles")
    radar = [config.lire_zone(nom) for nom in ZONES_RADAR]
    limites_radar = [min(z.lon_min for z in radar), min(z.lat_min for z in radar), max(z.lon_max for z in radar), max(z.lat_max for z in radar)]
    return [
        {"nom": "monde", "limites": MONDE, "de": 0, "a": 3},
        {"nom": "europe", "limites": elargir(europe, (0, 0)), "de": 4, "a": 6},
        {"nom": "danemark", "limites": limites_radar, "de": 7, "a": 7},
        {"nom": "californie", "limites": elargir(los_angeles, AUTOUR), "de": 4, "a": 6},
        {"nom": "los_angeles", "limites": elargir(los_angeles, TOUT_PRES), "de": 7, "a": 7},
    ]


def place(lon: float, lat: float) -> tuple[float, float]:
    """La place d'un point sur la carte carrée du web (Mercator), de 0 à 1, depuis le coin en haut à gauche."""
    return (lon + 180) / 360, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2


def tuiles(limites: list[float], z: int) -> list[tuple[int, int, int]]:
    """Toutes les tuiles qui touchent ces limites : le même calcul que MapLibre, pour qu'il n'en demande jamais une absente."""
    ouest, sud, est, nord = limites
    (gauche, haut), (droite, bas) = place(ouest, nord), place(est, sud)
    n = 2**z
    colonnes = range(max(0, math.floor(gauche * n)), min(n, math.ceil(droite * n)))
    lignes = range(max(0, math.floor(haut * n)), min(n, math.ceil(bas * n)))
    return [(z, x, y) for x, y in product(colonnes, lignes)]


def toutes_les_tuiles(niveaux: list[dict]) -> list[tuple[int, int, int]]:
    return sorted({t for niveau in niveaux for z in range(niveau["de"], niveau["a"] + 1) for t in tuiles(niveau["limites"], z)})


def demander(adresse: str, z: int, x: int, y: int) -> bytes:
    for essai in range(ESSAIS):
        try:
            with urllib.request.urlopen(urllib.request.Request(adresse.format(z=z, x=x, y=y), headers=QUI), timeout=60) as reponse:
                return reponse.read()
        except (urllib.error.URLError, TimeoutError):
            if essai == ESSAIS - 1:
                raise
            time.sleep(2**essai)
    raise AssertionError("jamais atteint")


def decoder(contenu: bytes) -> np.ndarray:
    with MemoryFile(contenu) as fichier, fichier.open() as image:
        pixels = image.read()[:3]  # la quatrième couche, s'il y en a une, dit seulement que l'image n'est pas transparente
    if pixels.shape != (3, COTE, COTE):
        raise OSError(f"Tuile inattendue : {pixels.shape}")
    return pixels


def assembler(quatre: list[np.ndarray]) -> np.ndarray:
    """Haut gauche, haut droite, bas gauche, bas droite."""
    haut_gauche, haut_droite, bas_gauche, bas_droite = quatre
    return np.concatenate([np.concatenate([haut_gauche, haut_droite], 2), np.concatenate([bas_gauche, bas_droite], 2)], 1)


def teinter(pixels: np.ndarray) -> np.ndarray:
    return np.clip(pixels * CHALEUR[:, None, None] + BLEU_NUIT[:, None, None], 0, 255).astype("uint8")


def encoder(pixels: np.ndarray) -> bytes:
    profil = {"driver": "WEBP", "width": 2 * COTE, "height": 2 * COTE, "count": 3, "dtype": "uint8", "QUALITY": QUALITE}
    with MemoryFile() as fichier:
        with fichier.open(**profil) as image:
            image.write(pixels)
        return fichier.read()


def preparer(tuile: tuple[int, int, int], dossier: Path, fond: str) -> int:
    """Copie une tuile, faite avec les quatre du niveau suivant. Renvoie son poids."""
    z, x, y = tuile
    destination = dossier / str(z) / str(x) / f"{y}.webp"
    if not destination.exists():
        quatre = [decoder(demander(FONDS[fond][1], z + 1, 2 * x + dx, 2 * y + dy)) for dy, dx in product((0, 1), (0, 1))]
        image = teinter(assembler(quatre)) if fond == "nuit" else assembler(quatre)
        destination.parent.mkdir(parents=True, exist_ok=True)
        provisoire = destination.with_suffix(".part")
        provisoire.write_bytes(encoder(image))
        provisoire.rename(destination)
    return destination.stat().st_size


def main(fond: str) -> None:
    warnings.filterwarnings("ignore", category=NotGeoreferencedWarning)  # une image de décor n'a pas de coordonnées
    dossier = config.DONNEES / "web" / "fond" / FONDS[fond][0]
    niveaux = lire_les_niveaux()
    voulues = toutes_les_tuiles(niveaux)
    with rasterio.Env(), ThreadPoolExecutor(8) as equipe:
        poids = list(equipe.map(lambda t: preparer(t, dossier, fond), voulues))
    # Écrit en dernier : si ce fichier existe, toutes les tuiles sont là.
    (dossier / "niveaux.json").write_text(json.dumps(niveaux), "utf-8")
    print(f"{len(voulues)} tuiles, {sum(poids) / 1e6:.1f} Mo")


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Copie l'image de la Terre qui sert de fond à la carte")
    lecteur.add_argument("fond", choices=FONDS)
    main(lecteur.parse_args().fond)
