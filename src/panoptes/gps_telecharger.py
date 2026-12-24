"""Relève la qualité du GPS annoncée par les avions, dans l'archive d'adsb.lol.

Chaque avion annonce sa position, et aussi deux notes sur son GPS :
- NIC : jusqu'à quel point on peut se fier à la position ;
- NACp : la précision de la position.

Ces notes sont dans les « traces » : un fichier par avion, environ 2,8 Go par jour.
On n'en lit qu'une partie. Les traces sont rangées selon les derniers chiffres du
numéro de l'avion : en lire une partie revient à tirer des avions au hasard.

Rien n'est gardé de ce qui désigne un avion : son numéro est remplacé par un numéro
tiré au hasard, et les avions qui demandent à ne pas être suivis sont écartés.

    python -m panoptes.gps_telecharger 2026-11-24 --go 1.15
"""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timezone
from itertools import repeat
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from panoptes import config
from panoptes.avions_telecharger import BLOC, lire_etiquette, lister_positions, ouvrir_archive

LECTURE = 16_000_000  # on télécharge 16 Mo à la fois
VEUT_ETRE_DISCRET = 4 | 8  # numéro anonyme (PIA) ou diffusion limitée à la demande du propriétaire (LADD)
PAS_DE_NOTE = -1

COLONNES = ("temps_s", "lat", "lon", "nic", "nac_p", "version", "au_sol", "mlat")


def dossier_gps(jour: date) -> Path:
    return config.DONNEES / "propre" / "gps" / jour.isoformat()


def region_des_traces(archive) -> tuple[int, int]:
    """Les traces sont avant ou après les fichiers de positions, selon les jours."""
    positions = sorted((position, taille) for _, position, taille in lister_positions(archive))
    debut, fin = positions[0][0] - BLOC, positions[-1][0] + sum(positions[-1][1:])
    return (0, debut) if debut > archive.taille - fin else (fin, archive.taille)


def fichiers_de_traces(archive, debut: int, fin: int):
    """Donne le contenu de chaque trace dont l'étiquette commence entre debut et fin."""
    debut = debut // BLOC * BLOC
    morceau, ici = b"", debut  # « morceau » contient l'archive à partir de « ici »
    while ici < fin:
        if len(morceau) < BLOC:
            morceau += archive.lire(ici + len(morceau), min(LECTURE, archive.taille - ici - len(morceau)))
            if len(morceau) < BLOC:
                return
        if morceau[257:262] != b"ustar":  # on est au milieu d'un fichier : on cherche l'étiquette suivante
            i = BLOC
            while i + BLOC <= len(morceau) and morceau[i + 257 : i + 262] != b"ustar":
                i += BLOC
            morceau, ici = morceau[i:], ici + i
            continue
        nom, taille = lire_etiquette(morceau[:BLOC])
        entier = BLOC + (taille + BLOC - 1) // BLOC * BLOC
        while len(morceau) < BLOC + taille:
            suite = archive.lire(ici + len(morceau), min(LECTURE, archive.taille - ici - len(morceau)))
            if not suite:
                return
            morceau += suite
        if nom.startswith("./traces/") and "trace_full" in nom:
            yield morceau[BLOC : BLOC + taille]
        morceau, ici = morceau[entier:], ici + entier


def note(valeur) -> int:
    return PAS_DE_NOTE if valeur is None else valeur


def lire_trace(contenu: bytes, minuit: float, zone: config.Zone) -> np.ndarray | None:
    """Les points d'un avion qui portent une note, ou None s'il n'est pas passé dans la zone."""
    trace = json.loads(gzip.decompress(contenu))
    if trace.get("dbFlags", 0) & VEUT_ETRE_DISCRET:
        return None
    decalage = trace["timestamp"] - minuit
    points = [
        (
            decalage + p[0],
            p[1],
            p[2],
            note(p[8].get("nic")),
            note(p[8].get("nac_p")),
            note(p[8].get("version")),
            p[3] == "ground",
            p[8].get("type") == "mlat",
        )
        for p in trace["trace"]
        if p[8]
    ]
    if not points:
        return None
    points = np.array(points, float)
    lat, lon = points[:, 1], points[:, 2]
    dedans = (lat >= zone.lat_min) & (lat <= zone.lat_max) & (lon >= zone.lon_min) & (lon <= zone.lon_max)
    # On garde aussi ses points hors de la zone : ils disent si son GPS marche ailleurs.
    return points if dedans.any() else None


def lire_part(archive, debut: int, fin: int, minuit: float, zone: config.Zone) -> tuple[int, list[np.ndarray]]:
    lues, avions = 0, []
    for contenu in fichiers_de_traces(archive, debut, fin):
        lues += 1
        points = lire_trace(contenu, minuit, zone)
        if points is not None:
            avions.append(points)
    return lues, avions


def en_tableau(avions: list[np.ndarray], hasard) -> pa.Table:
    numeros = hasard.permutation(len(avions))  # aucun lien avec le vrai numéro
    ordre = np.argsort(numeros)
    points = np.concatenate([avions[i] for i in ordre])
    colonnes = dict(zip(COLONNES, points.T))
    return pa.table(
        {
            "avion": pa.array(np.repeat(np.arange(len(avions)), [len(avions[i]) for i in ordre]), pa.int32()),
            "temps_s": pa.array(colonnes["temps_s"], pa.float32()),
            "lat": pa.array(colonnes["lat"], pa.float32()),
            "lon": pa.array(colonnes["lon"], pa.float32()),
            **{nom: pa.array(colonnes[nom].astype(np.int8)) for nom in ("nic", "nac_p", "version")},
            **{nom: pa.array(colonnes[nom] == 1) for nom in ("au_sol", "mlat")},
        }
    )


def telecharger(jour: date, octets: int, zone_nom: str, reglage: dict, accord: bool = False) -> Path:
    config.verifier_jour_passe(jour)
    zone = config.lire_zone(zone_nom)
    archive, page = ouvrir_archive(jour)
    debut, fin = region_des_traces(archive)
    octets = min(octets, fin - debut)
    config.verifier_place(octets, accord)

    equipe_de = reglage["telechargements_en_parallele"]
    bornes = np.linspace(debut, debut + octets, equipe_de + 1).astype(np.int64) // BLOC * BLOC
    minuit = datetime(jour.year, jour.month, jour.day, tzinfo=timezone.utc).timestamp()
    print(f"{octets / 1e6:.0f} Mo à lire, sur {(fin - debut) / 1e6:.0f} Mo de traces")
    with ProcessPoolExecutor(equipe_de) as equipe:
        debuts, fins = bornes[:-1].tolist(), bornes[1:].tolist()
        parts = list(equipe.map(lire_part, repeat(archive), debuts, fins, repeat(minuit), repeat(zone)))

    avions = [points for _, de_la_part in parts for points in de_la_part]
    if not avions:
        raise SystemExit("Aucun avion de la zone dans cette partie de l'archive.")
    dossier = dossier_gps(jour)
    dossier.mkdir(parents=True, exist_ok=True)
    sortie = dossier / f"{zone_nom}.parquet"
    provisoire = sortie.with_suffix(".part")
    tableau = en_tableau(avions, np.random.default_rng())
    pq.write_table(tableau, provisoire, compression="zstd")
    provisoire.rename(sortie)

    fiche = {
        "source": "adsb.lol",
        "adresse": page,
        "licence": "ODbL 1.0 - https://opendatacommons.org/licenses/odbl/1-0/",
        "jour": jour.isoformat(),
        "zone": zone.nom,
        "part_des_traces": round(octets / (fin - debut), 3),
        "avions_lus_dans_le_monde": sum(lues for lues, _ in parts),
        "avions_dans_la_zone": len(avions),
        "points": len(tableau),
        "modifications": "une partie des avions, seulement les points avec une note, identifiants supprimés",
    }
    sortie.with_suffix(".source.json").write_text(json.dumps(fiche, indent=2, ensure_ascii=False), "utf-8")
    print(f"{len(avions)} avions dans la zone, {len(tableau)} points")
    return sortie


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Relève la qualité du GPS des avions d'une journée")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("--go", type=float, default=1.15, help="combien lire, en gigaoctets")
    lecteur.add_argument("--zone", default="europe_moyen_orient")
    lecteur.add_argument("--reglage", default="leger", choices=["leger", "complet"])
    lecteur.add_argument("--accord", action="store_true", help="autorise plus de 2 Go")
    o = lecteur.parse_args()
    print("Terminé :", telecharger(o.jour, int(o.go * 1e9), o.zone, config.lire_reglage(o.reglage), o.accord))
