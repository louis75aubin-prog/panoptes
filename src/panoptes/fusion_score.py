"""Donne un score à chaque navire sans AIS : à quel point est-il rare, comparé aux navires ordinaires du coin ?

Chaque indice compte des navires réels, les autres jours du mois, à moins de 100 km :
  1. sans AIS : quelle part des navires de cette taille n'a pas d'AIS ici ?
  2. câble    : quelle part des navires avec AIS passe aussi près d'un câble ?
  3. voisin   : quelle part des navires a un autre navire sans AIS aussi près ?

Une part de 1 sur 8 vaut 3 points, comme 3 fois « pile » de suite. Les points s'additionnent.
Un score élevé veut dire « rare », jamais « coupable ».
"""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from panoptes import config
from panoptes.fusion_habitudes import Cables, Navires, objets_fixes, paires, sur_la_sphere, voisin_sans_ais

INDICES = ("sans_ais", "cable", "voisin")


@dataclass(frozen=True)
class Regles:
    voisinage_km: float
    tailles_m: tuple[float, ...]
    cable_km: float
    cable_precision_km: float
    cable_segment_max_km: float
    voisin_min_km: float
    voisin_km: float
    fixe_km: float
    ordinaires_min: int
    seuil: float
    melange_degres: float


def lire_regles() -> Regles:
    lues = config.lire_reglage("fusion")["regles"]
    return Regles(**lues | {"tailles_m": tuple(lues["tailles_m"])})


@dataclass(frozen=True)
class Mois:
    """Le mois sans les objets fixes, et ce qu'on a mesuré pour chaque navire."""

    navires: Navires
    lieux: np.ndarray
    cable_km: np.ndarray
    cable: np.ndarray
    couples: np.ndarray
    ecarts: np.ndarray
    fixes: Navires  # mis de côté, mais jamais oubliés


def ranger(n: Navires, cables: Cables, r: Regles) -> Mois:
    fixes = objets_fixes(n, sur_la_sphere(n.lon, n.lat), r.fixe_km)
    gardes = n.choisir(~fixes)
    lieux = sur_la_sphere(gardes.lon, gardes.lat)
    cable_km, cable = cables.le_plus_proche(lieux)
    couples, ecarts = paires(gardes, lieux, r.voisin_min_km, r.voisin_km)
    return Mois(gardes, lieux, cable_km, cable, couples, ecarts, n.choisir(fixes))


@dataclass(frozen=True)
class Ordinaires:
    """Ce qu'on voit d'habitude autour de chaque navire. Une ligne par navire à juger."""

    meme_taille: np.ndarray  # navires de cette taille, à moins de 100 km, les autres jours
    dont_sans_ais: np.ndarray
    avec_ais: np.ndarray  # navires avec AIS, toutes tailles
    dont_pres_du_cable: np.ndarray
    tous: np.ndarray
    distances_voisin: list[np.ndarray]  # triées


def part(combien, total):
    """On ajoute un navire de chaque sorte : sur peu de navires, rien ne paraît alors impossible."""
    return (combien + 1) / (total + 2)


def regarder_autour(m: Mois, jour: int, lieux: np.ndarray, longueurs: np.ndarray, cable_km: np.ndarray, r: Regles) -> Ordinaires:
    """Compare des navires d'un jour à ceux de tous les autres jours, jamais au jour lui-même."""
    autres = np.flatnonzero(m.navires.jour != jour)
    sans, classe = m.navires.sans_ais[autres], np.digitize(m.navires.longueur_m[autres], r.tailles_m)
    cable = np.maximum(m.cable_km[autres], r.cable_precision_km)
    voisin = voisin_sans_ais(m.couples, m.ecarts, m.navires.sans_ais)[0][autres].astype(np.float32)
    comptes, distances = np.zeros((len(lieux), 5), int), []
    proches = cKDTree(m.lieux[autres]).query_ball_point(lieux, r.voisinage_km, workers=-1) if len(autres) else [[]] * len(lieux)
    for i, (ici, ma_classe) in enumerate(zip(proches, np.digitize(longueurs, r.tailles_m))):
        ici = np.asarray(ici, int)
        pareils, declares = ici[classe[ici] == ma_classe], ici[~sans[ici]]
        aussi_pres = cable[declares] <= max(cable_km[i], r.cable_precision_km)
        comptes[i] = len(pareils), sans[pareils].sum(), len(declares), aussi_pres.sum(), len(ici)
        d = voisin[ici]
        distances.append(np.sort(d[np.isfinite(d)]))
    return Ordinaires(*comptes.T, distances_voisin=distances)


def noter(o: Ordinaires, cable_km: np.ndarray, voisin_km: np.ndarray, r: Regles) -> tuple[np.ndarray, np.ndarray]:
    """Les points de chaque indice (une colonne par indice), et si l'on a assez de navires pour juger."""
    parts = np.ones((len(cable_km), len(INDICES)))
    parts[:, 0] = part(o.dont_sans_ais, o.meme_taille)
    pres = cable_km <= r.cable_km
    parts[pres, 1] = part(o.dont_pres_du_cable, o.avec_ais)[pres]
    for i in np.flatnonzero(voisin_km <= r.voisin_km):
        parts[i, 2] = part(np.searchsorted(o.distances_voisin[i], np.float32(voisin_km[i]), "right"), o.tous[i])
    return -np.log2(parts), o.meme_taille >= r.ordinaires_min


def dossiers(points: np.ndarray, jugeable: np.ndarray, sans_ais: np.ndarray, seuil: float) -> np.ndarray:
    """Un dossier relie au moins deux choses : un navire sans AIS, et un câble ou un autre navire sans AIS."""
    return sans_ais & jugeable & (points[:, 1:].max(axis=1, initial=0) > 0) & (points.sum(axis=1) >= seuil)
