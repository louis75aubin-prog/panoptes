"""Range les images radar en morceaux de 10 km, chacun avec sa bonne réponse.

L'IA et le CFAR travaillent sur les mêmes morceaux, avec la même mer et les mêmes réponses :
c'est ce qui rend la comparaison juste. Un morceau vient de xView3 ou de mes propres images.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import shapely
from rasterio.features import rasterize
from rasterio.transform import Affine

from panoptes import config

COTE = 1024  # pixels, donc 10 km : la taille des carreaux dans les fichiers Sentinel-1
INCERTAIN, NAVIRE, FIXE = 0, 1, 2  # incertain : ni récompensé, ni puni
OBJET = [("ligne", "f4"), ("colonne", "f4"), ("genre", "i1"), ("longueur_m", "f4")]
PARTS = ("entrainement", "reglage", "examen")


@dataclass(frozen=True)
class Morceau:
    image: np.ndarray  # 2 × 1024 × 1024 : VV puis VH, valeurs brutes du satellite
    mer: np.ndarray  # vrai là où l'on cherche
    objets: np.ndarray  # la bonne réponse : une ligne par objet connu
    origine: str  # l'image d'où il vient
    v3: np.ndarray  # les points gardés par ma V3 complète, quand on les connaît


def dossier(jeu: str, part: str) -> Path:
    return config.DONNEES / "propre" / "ia" / jeu / part


def faire_objets(lignes, colonnes, genres, longueurs) -> np.ndarray:
    objets = np.zeros(len(lignes), OBJET)
    objets["ligne"], objets["colonne"], objets["genre"], objets["longueur_m"] = lignes, colonnes, genres, longueurs
    return objets


def dans_le_carre(objets: np.ndarray, coin: tuple, bord: int = 0) -> np.ndarray:
    """Quels objets sont dans ce morceau, à plus de « bord » pixels de son tour ?"""
    ligne, colonne = objets["ligne"] - coin[0], objets["colonne"] - coin[1]
    return (np.minimum(ligne, colonne) >= bord) & (np.maximum(ligne, colonne) < COTE - bord)


def recentrer(objets: np.ndarray, coin: tuple) -> np.ndarray:
    """Les objets de ce morceau, avec des positions comptées depuis son coin."""
    ici = objets[dans_le_carre(objets, coin)].copy()
    ici["ligne"] -= coin[0]
    ici["colonne"] -= coin[1]
    return ici


def decouper(mer_pixels, coin: tuple):
    """La mer de ce morceau seulement."""
    ligne, colonne = coin
    return shapely.clip_by_rect(mer_pixels, colonne, ligne, colonne + COTE, ligne + COTE)


def coins_en_mer(lignes: int, colonnes: int, pas: int, mer_pixels, part_min: float) -> list[tuple]:
    """Les coins de tous les morceaux qui contiennent assez de mer."""
    coins = [(i, j) for i in range(0, lignes - COTE + 1, pas) for j in range(0, colonnes - COTE + 1, pas)]
    return [coin for coin in coins if decouper(mer_pixels, coin).area >= part_min * COTE**2]


def tirer(coins: list[tuple], objets: np.ndarray, nombre: int, bord: int, hasard: np.random.Generator) -> list[tuple]:
    """Tire au sort des morceaux : la moitié avec un navire, la moitié sans, si c'est possible."""
    navires = objets[objets["genre"] == NAVIRE]
    avec = [c for c in coins if dans_le_carre(navires, c, bord).any()]
    sans = [c for c in coins if c not in set(avec)]
    hasard.shuffle(avec)
    hasard.shuffle(sans)
    moitie = nombre // 2
    pris_avec = min(len(avec), max(nombre - moitie, nombre - len(sans)))
    return avec[:pris_avec] + sans[: nombre - pris_avec]


def dessiner_la_mer(mer_pixels, coin: tuple) -> np.ndarray:
    visible = decouper(mer_pixels, coin)
    if visible.is_empty:
        return np.zeros((COTE, COTE), bool)
    return rasterize([visible], (COTE, COTE), transform=Affine.translation(coin[1], coin[0])) == 1


def ecrire(chemin: Path, morceau: Morceau) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin.with_suffix(".part.npz")
    np.savez_compressed(
        provisoire,
        image=morceau.image,
        mer=np.packbits(morceau.mer),
        objets=morceau.objets,
        origine=morceau.origine,
        v3=morceau.v3,
    )
    provisoire.rename(chemin)


def lire(chemin: Path) -> Morceau:
    with np.load(chemin) as f:
        mer = np.unpackbits(f["mer"]).reshape(COTE, COTE).astype(bool)
        return Morceau(f["image"], mer & (f["image"] > 0).all(0), f["objets"], str(f["origine"]), f["v3"])


def lister(jeu: str, part: str) -> list[Path]:
    chemins = sorted(p for p in dossier(jeu, part).glob("*.npz") if not p.name.endswith(".part.npz"))
    if not chemins:
        raise SystemExit(f"Aucun morceau « {part} » pour « {jeu} » : prépare d'abord les données.")
    return chemins
