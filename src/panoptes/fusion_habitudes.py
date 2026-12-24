"""Apprend ce qui est ordinaire : un mois entier de navires vus par radar, sans leur identité.

    python -m panoptes.fusion_habitudes 2026-11

Pour dire qu'un navire est inhabituel, il faut savoir ce que font les autres. Ce programme range les
détections de Global Fishing Watch (GFW) d'un mois terminé. La colonne « mmsi » n'est jamais lue.
"""

import argparse
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as calcul
import pyarrow.csv as pc
import pyarrow.parquet as pq
from scipy.spatial import cKDTree

from panoptes import config
from panoptes.navires_nettoyer import DETECTIONS, PRESENCE_MIN, SANS_AIS, choisir_fichier

RAYON_TERRE_KM = 6371.0
COLONNES = ["scene_id", "timestamp", "lat", "lon", "presence_score", "length_m", "matched_category"]
PAS_CABLE_KM = 0.3  # un câble devient une suite de points tous les 300 m
ETATS_ABSENTS = ("prevu", "hors_service")  # pas encore posé, ou qui ne sert plus
JAMAIS = np.inf


@dataclass(frozen=True)
class Navires:
    """Une ligne par navire vu par GFW. image est le nom public de l'image radar."""

    jour: np.ndarray
    minute: np.ndarray
    lon: np.ndarray
    lat: np.ndarray
    longueur_m: np.ndarray
    sans_ais: np.ndarray
    image: np.ndarray

    def __len__(self) -> int:
        return len(self.jour)

    def choisir(self, lesquels: np.ndarray) -> "Navires":
        return Navires(*(getattr(self, n)[lesquels] for n in self.__dataclass_fields__))


def chemin(mois: str) -> Path:
    return config.DONNEES / "propre" / "navires" / f"{mois}.parquet"


def preparer(mois: str, zone_nom: str = "europe_moyen_orient") -> Path:
    premier = date.fromisoformat(f"{mois}-01")
    zone = config.lire_zone(zone_nom)
    brut = choisir_fichier(DETECTIONS, premier.replace(day=28), config.DONNEES / "brut" / "navires")
    t = pc.read_csv(
        brut,
        convert_options=pc.ConvertOptions(
            include_columns=COLONNES, column_types={"scene_id": pa.string(), "timestamp": pa.string()}
        ),
    )
    dedans = calcul.and_(
        calcul.and_(calcul.greater_equal(t["lat"], zone.lat_min), calcul.less_equal(t["lat"], zone.lat_max)),
        calcul.and_(calcul.greater_equal(t["lon"], zone.lon_min), calcul.less_equal(t["lon"], zone.lon_max)),
    )
    t = t.filter(calcul.and_(dedans, calcul.greater_equal(t["presence_score"], PRESENCE_MIN)))
    instants = t["timestamp"].to_pylist()
    propre = pa.table(
        {
            "jour": pa.array([int(x[8:10]) for x in instants], pa.int8()),
            "minute": pa.array([int(x[11:13]) * 60 + int(x[14:16]) for x in instants], pa.int16()),
            "lon": calcul.round(t["lon"], 4),
            "lat": calcul.round(t["lat"], 4),
            "longueur_m": t["length_m"].cast(pa.float32()),
            "sans_ais": calcul.equal(t["matched_category"], SANS_AIS),
            "image": t["scene_id"].dictionary_encode(),
        }
    )
    sortie = chemin(mois)
    pq.write_table(propre, sortie)
    fiche = {
        "source": "Global Fishing Watch",
        "adresse": "https://globalfishingwatch.org/data-download/datasets/public-sar-vessel-detections:v20231026",
        "licence": "CC BY-NC 4.0 - https://creativecommons.org/licenses/by-nc/4.0/",
        "fichier": brut.name,
        "navires": len(propre),
        "modifications": "découpé à la zone, numéros des navires (MMSI) non lus",
    }
    sortie.with_suffix(".source.json").write_text(json.dumps(fiche, indent=2, ensure_ascii=False), "utf-8")
    return sortie


def lire(mois: str) -> Navires:
    if not chemin(mois).exists():
        raise SystemExit(f"Il manque les habitudes du mois : lance panoptes.fusion_habitudes {mois}.")
    t = pq.read_table(chemin(mois))
    colonnes = [t[n].to_numpy() for n in ("jour", "minute", "lon", "lat", "longueur_m", "sans_ais")]
    return Navires(*colonnes, image=np.array(t["image"].cast(pa.string()).to_pylist(), object))


# --- Les distances, sur la Terre ronde ---


def sur_la_sphere(lon, lat) -> np.ndarray:
    """Chaque lieu devient un point en 3 dimensions, en km : la distance se calcule alors partout pareil."""
    a, b = np.radians(np.asarray(lon, float)), np.radians(np.asarray(lat, float))
    return RAYON_TERRE_KM * np.column_stack([np.cos(b) * np.cos(a), np.cos(b) * np.sin(a), np.sin(b)])


class Cables:
    """Tous les câbles connus, découpés en points, pour trouver vite le plus proche."""

    def __init__(self, objets: list[dict], segment_max_km: float = np.inf):
        self.segments_ecartes = 0
        self.fiches, points, numeros = [], [], []
        for o in objets:
            if o["properties"]["etat"] in ETATS_ABSENTS:
                continue
            forme = o["geometry"]
            for ligne in [forme["coordinates"]] if forme["type"] == "LineString" else forme["coordinates"]:
                bouts = np.array(ligne, float)[:, :2]
                longueurs = np.linalg.norm(np.diff(sur_la_sphere(*bouts.T), axis=0), axis=1)
                for a, b, km in zip(bouts, bouts[1:], longueurs):
                    if km > segment_max_km:  # un trait droit aussi long est un dessin, pas une position
                        self.segments_ecartes += 1
                        continue
                    # On coupe en degrés, puis on passe en 3 dimensions : une corde droite couperait à travers la Terre.
                    parts = np.linspace(0, 1, max(int(np.ceil(km / PAS_CABLE_KM)), 1) + 1)
                    points.append(sur_la_sphere(*(a + (b - a) * parts[:, None]).T))
                    numeros.append(np.full(len(parts), len(self.fiches)))
            self.fiches.append(o["properties"])
        self.numeros = np.concatenate([*numeros, [-1]])  # le dernier sert quand aucun câble n'est connu
        self.arbre = cKDTree(np.concatenate([*points, np.empty((0, 3))]))

    def le_plus_proche(self, lieux: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """La distance en km, et le numéro du câble dans fiches (-1 : aucun câble connu)."""
        ecart, i = self.arbre.query(lieux, workers=-1)
        return ecart, self.numeros[i]


    def trace_autour(self, lieu: np.ndarray, numero: int, rayon_km: float) -> list[list[list[float]]]:
        """Les morceaux d'un câble autour d'un lieu, en longitudes et latitudes."""
        i = np.sort(np.asarray(self.arbre.query_ball_point(lieu, rayon_km), int))
        i = i[self.numeros[i] == numero]
        x, y, z = self.arbre.data[i].T
        degres = np.column_stack([np.degrees(np.arctan2(y, x)), np.degrees(np.arcsin(z / RAYON_TERRE_KM))]).round(4)
        return [m.tolist() for m in np.split(degres, np.flatnonzero(np.diff(i) > 1) + 1) if len(m) > 1]


def lire_cables(segment_max_km: float, zone_nom: str = "europe_moyen_orient") -> Cables:
    dossier, objets = config.DONNEES / "propre" / "cables" / f"{zone_nom}_leger", []
    for source in ("emodnet", "openstreetmap"):
        for o in json.loads((dossier / f"{source}.geojson").read_text("utf-8"))["features"]:
            objets.append(o | {"properties": o["properties"] | {"source": source}})
    return Cables(objets, segment_max_km)


def paires(n: Navires, lieux: np.ndarray, pres_km: float, loin_km: float) -> tuple[np.ndarray, np.ndarray]:
    """Tous les couples de navires proches, vus au même passage du satellite, et leur distance en km.

    Plus près que pres_km, c'est sans doute le même navire compté deux fois : on l'ignore.
    """
    couples = []
    for jour in np.unique(n.jour):
        ici = np.flatnonzero(n.jour == jour)
        couples.append(ici[cKDTree(lieux[ici]).query_pairs(loin_km, output_type="ndarray").reshape(-1, 2)])
    couples = np.concatenate(couples) if couples else np.empty((0, 2), int)
    ecarts = np.linalg.norm(lieux[couples[:, 0]] - lieux[couples[:, 1]], axis=1)
    minutes = np.abs(n.minute[couples[:, 0]].astype(int) - n.minute[couples[:, 1]])
    bons = (ecarts >= pres_km) & (minutes <= 1)
    return couples[bons], ecarts[bons]


def voisin_sans_ais(couples: np.ndarray, ecarts: np.ndarray, sans_ais: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Pour chaque navire, la distance de l'autre navire sans AIS le plus proche, et son numéro (-1 : aucun)."""
    moi, autre = np.concatenate([couples, couples[:, ::-1]]).T
    distances = np.concatenate([ecarts, ecarts])
    utiles = sans_ais[autre]
    moi, autre, distances = moi[utiles], autre[utiles], distances[utiles]
    ordre = np.argsort(-distances, kind="stable")  # le plus proche est écrit en dernier, donc c'est lui qui reste
    proche, qui = np.full(len(sans_ais), JAMAIS), np.full(len(sans_ais), -1)
    proche[moi[ordre]], qui[moi[ordre]] = distances[ordre], autre[ordre]
    return proche, qui


def objets_fixes(n: Navires, lieux: np.ndarray, rayon_km: float) -> np.ndarray:
    """Les points sans AIS revus au même endroit un autre jour : une plateforme, une bouée ou un navire à l'ancre."""
    fixes, sans = np.zeros(len(n), bool), np.flatnonzero(n.sans_ais)
    if len(sans):
        couples = sans[cKDTree(lieux[sans]).query_pairs(rayon_km, output_type="ndarray").reshape(-1, 2)]
        couples = couples[n.jour[couples[:, 0]] != n.jour[couples[:, 1]]]
        fixes[couples.ravel()] = True
    return fixes


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Range un mois de navires, pour savoir ce qui est ordinaire")
    lecteur.add_argument("mois", help="par exemple 2026-11")
    print("Terminé :", preparer(lecteur.parse_args().mois))
