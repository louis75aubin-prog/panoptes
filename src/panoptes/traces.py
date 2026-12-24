"""Résume une journée d'AIS : une seule position par navire et par minute, sans identité.

Le moteur de ré-identification doit suivre chaque navire pendant des heures. Le numéro officiel
(MMSI) sert seulement ici, en mémoire. Il est remplacé par un numéro tiré au hasard, différent
chaque jour : on ne peut donc pas reconnaître un navire d'une journée à l'autre. La plaisance et les bateaux
de moins de 15 m ne sont pas gardés du tout : on ne suit pas des particuliers.

    python -m panoptes.traces 2026-11-24
"""

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as calcul

from panoptes import config
from panoptes.ais_nettoyer import PLAISANCE, TYPES, lire_messages, secondes, vraies_positions
from panoptes.radar_telecharger import fichier_ais

ZONE = config.Zone("eaux danoises", lat_min=53.0, lat_max=59.5, lon_min=3.0, lon_max=17.5)
# Un petit nombre par type prend 48 fois moins de mémoire que le mot entier.
NOMS_TYPES = ("inconnu", "autre", "plaisance", "cargo", "passagers", "peche")
LONGUEUR_MIN_M = 15
VEILLE_MIN = 480  # on garde aussi les 8 dernières heures de la veille, pour les images du matin


@dataclass(frozen=True)
class Traces:
    """Une ligne par position : seconde, latitude, longitude, vitesse et route.

    seconde compte depuis minuit : elle est négative la veille. Les lignes du navire n vont de
    debuts[n] à debuts[n + 1]. types et longueurs ont une ligne par navire.
    """

    seconde: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    noeuds: np.ndarray
    route: np.ndarray
    debuts: np.ndarray
    types: np.ndarray
    longueurs: np.ndarray

    def lignes(self, navire: int) -> slice:
        return slice(int(self.debuts[navire]), int(self.debuts[navire + 1]))

    @property
    def navire(self) -> np.ndarray:
        return np.repeat(np.arange(len(self.types)), np.diff(self.debuts))


def chemin(jour: date) -> Path:
    return config.DONNEES / "propre" / "traces" / f"{jour.isoformat()}.npz"


def numeros_des_types(textes: pa.ChunkedArray) -> np.ndarray:
    """« Fishing » devient 5, le numéro de « peche » dans NOMS_TYPES."""
    mots = textes.fill_null("").combine_chunks().dictionary_encode()
    noms = [
        "inconnu" if m in ("", "Undefined") else "plaisance" if m in PLAISANCE else TYPES.get(m, "autre")
        for m in mots.dictionary.to_pylist()
    ]
    return np.array([NOMS_TYPES.index(n) for n in noms], np.uint8)[mots.indices.to_numpy()]


def type_le_plus_frequent(numeros: np.ndarray) -> str:
    combien = np.bincount(numeros, minlength=len(NOMS_TYPES))
    combien[0] = 0  # « inconnu » ne compte que s'il n'y a rien d'autre
    return NOMS_TYPES[int(combien.argmax())]


def resumer_bloc(bloc: pa.Table, jour: date, minute_min: int) -> dict[str, np.ndarray] | None:
    """Le premier message de chaque navire pour chaque minute du bloc."""
    horodatage = bloc["# Timestamp"]
    du_jour = calcul.starts_with(horodatage, f"{jour:%d/%m/%Y}")
    bloc = bloc.filter(du_jour)
    if not bloc.num_rows:
        return None
    seconde = secondes(bloc["# Timestamp"].to_numpy().astype("S19")).astype(np.int32)
    minute = seconde // 60
    mmsi = bloc["MMSI"].to_numpy()
    _, premiers = np.unique(mmsi * 10_000 + minute, return_index=True)
    premiers = premiers[minute[premiers] >= minute_min]
    colonnes = {"lat": "Latitude", "lon": "Longitude", "noeuds": "SOG", "route": "COG", "longueur": "Length"}
    resume = {n: bloc[c].to_numpy()[premiers].astype(np.float32) for n, c in colonnes.items()}
    resume |= {"mmsi": mmsi[premiers], "seconde": seconde[premiers]}
    resume["type"] = numeros_des_types(bloc["Ship type"])[premiers]
    return resume


def lire_jour(jour: date, minute_min: int = 0) -> list[dict[str, np.ndarray]]:
    resumes = (resumer_bloc(b, jour, minute_min) for b in lire_messages(fichier_ais(jour), ZONE))
    return [r for r in resumes if r is not None]


def sans_les_particuliers(t: Traces) -> Traces:
    """Retire la plaisance, les petits bateaux et ceux dont la longueur est inconnue."""
    garder = (t.types != "plaisance") & (t.longueurs >= LONGUEUR_MIN_M)
    lignes = garder[t.navire]
    return Traces(
        **{n: getattr(t, n)[lignes] for n in ("seconde", "lat", "lon", "noeuds", "route")},
        debuts=np.r_[0, np.cumsum(np.diff(t.debuts)[garder])],
        types=t.types[garder],
        longueurs=t.longueurs[garder],
    )


def ranger(morceaux: list[dict[str, np.ndarray]], hasard: np.random.Generator) -> Traces:
    """Trie par navire et par minute, retire les positions répétées, et remplace les numéros officiels."""
    t = {n: np.concatenate([m[n] for m in morceaux]) for n in morceaux[0]}
    officiels, navire = np.unique(t.pop("mmsi"), return_inverse=True)
    navire = hasard.permutation(len(officiels))[navire.ravel()]
    ordre = np.lexsort((t["seconde"], navire))
    navire, t = navire[ordre], {n: v[ordre] for n, v in t.items()}
    neuf = np.r_[True, (np.diff(navire) != 0) | (np.diff(t["seconde"] // 60) != 0)]
    navire, t = navire[neuf], {n: v[neuf] for n, v in t.items()}

    bornes = np.searchsorted(navire, np.arange(len(officiels) + 1))
    types, longueurs, garder = [], [], np.ones(len(navire), bool)
    for a, b in zip(bornes[:-1], bornes[1:]):
        types.append(type_le_plus_frequent(t["type"][a:b]))
        connues = t["longueur"][a:b][t["longueur"][a:b] > 0]
        longueurs.append(np.median(connues) if len(connues) else np.nan)
        garder[a:b] = vraies_positions(t["seconde"][a:b], t["lat"][a:b].astype(float), t["lon"][a:b].astype(float))
    return Traces(
        **{n: t[n][garder] for n in ("seconde", "lat", "lon", "noeuds", "route")},
        debuts=np.searchsorted(navire[garder], np.arange(len(officiels) + 1)),
        types=np.array(types),
        longueurs=np.array(longueurs, np.float32),
    )


def construire(jour: date) -> Traces:
    morceaux = lire_jour(jour)
    veille = jour - timedelta(days=1)
    if fichier_ais(veille).exists():
        for m in lire_jour(veille, 1440 - VEILLE_MIN):
            morceaux.append(m | {"seconde": m["seconde"] - 86_400})
    return ranger(morceaux, np.random.default_rng())


def lire(jour: date) -> Traces:
    """Les traces du jour. Calculées une fois, puis gardées."""
    garde = chemin(jour)
    if not garde.exists():
        traces = sans_les_particuliers(construire(jour))
        garde.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(garde, **vars(traces))
    with np.load(garde) as f:
        return Traces(**{n: f[n] for n in f.files})


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Résume une journée d'AIS, sans identité")
    lecteur.add_argument("jour", type=date.fromisoformat)
    t = lire(lecteur.parse_args().jour)
    print(f"{len(t.types)} navires, {len(t.seconde)} positions, de {t.seconde.min() / 3600:.1f} h à {t.seconde.max() / 3600:.1f} h")
