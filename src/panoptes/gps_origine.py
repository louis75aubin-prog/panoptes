"""D'où vient le brouillage ? Une zone large, jamais un point.

1. On note où les avions PERDENT leur GPS, et combien d'heures ils volent avec un GPS qui marche.
   Hors brouillage, un avion le perd très rarement.
2. On pose un brouilleur imaginaire à chaque endroit de la carte, avec chaque portée possible. Il ne
   gêne que les avions assez proches, et assez hauts pour qu'il ne soit pas caché par la Terre.
3. On regarde s'il explique les pertes : beaucoup à l'intérieur de sa portée, presque aucune dehors.
4. On ajoute des brouilleurs un par un, tant que cela explique nettement mieux les pertes.
5. Les endroits qui expliquent le mieux forment la zone. Là où aucun avion ne vole, rien n'exclut le
   brouilleur : la zone s'agrandit d'elle-même.

    python -m panoptes.gps_origine 2026-11-24
"""

import argparse
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from scipy import ndimage, sparse
from scipy.special import gammaln, logsumexp

from panoptes import config, gps_juger
from panoptes.gps_altitude import fichier_des_altitudes
from panoptes.gps_telecharger import PAS_DE_NOTE, dossier_gps

PAS = 0.5  # degrés
TROU_MAX_S = 300  # au-delà, on ne sait pas ce qui s'est passé entre deux notes
CLIGNOTE_S = 180  # un GPS qui revient moins de 3 minutes est toujours en panne
ETAGES_M = np.array([1000, 3000, 6000, 9000])  # limites entre les étages d'altitude
ALTITUDES_M = np.array([500, 2000, 4500, 7500, 10800])  # une altitude typique par étage
ANTENNE_M = 30
PORTEES_KM = np.array([75, 100, 150, 200, 250, 300, 350, 400, 450])


@dataclass
class Vols:
    """Les notes de tous les avions en vol, rangées par avion puis par heure."""

    avion: np.ndarray
    temps_s: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    altitude_m: np.ndarray
    mauvais: np.ndarray

    def garder(self, choix) -> "Vols":
        return Vols(*(getattr(self, nom)[choix] for nom in self.__dataclass_fields__))


def lire_vols(jour: date, zone_nom: str) -> Vols:
    chemin = fichier_des_altitudes(jour, zone_nom)
    if not chemin.exists():
        raise SystemExit(f"{chemin} n'existe pas : lance d'abord panoptes.gps_altitude.")
    tableau = pq.read_table(dossier_gps(jour) / f"{zone_nom}.parquet")
    t = {nom: tableau[nom].to_numpy() for nom in tableau.column_names}
    altitude = pq.read_table(chemin)["altitude_m"].to_numpy(zero_copy_only=False)
    utile = (t["version"] >= 1) & ~t["au_sol"] & ((t["nic"] != PAS_DE_NOTE) | (t["nac_p"] != PAS_DE_NOTE))
    vols = Vols(t["avion"].astype(np.int64), t["temps_s"], t["lat"], t["lon"], altitude, gps_juger.est_mauvais(t["nic"], t["nac_p"]))
    vols = vols.garder(utile)
    return vols.garder(np.lexsort((vols.temps_s, vols.avion)))


def sans_clignotement(vols: Vols) -> np.ndarray:
    """Les notes mauvaises, en bouchant les retours trop courts pour être de vrais retours."""
    avant = gps_juger.depuis_le_bon(vols.avion, vols.temps_s, ~vols.mauvais)  # secondes depuis la dernière mauvaise
    apres = gps_juger.depuis_le_bon(vols.avion[::-1], vols.temps_s[::-1], ~vols.mauvais[::-1])[::-1]
    return vols.mauvais | (avant + apres <= CLIGNOTE_S)


def horizon_km(altitude_m, antenne_m=ANTENNE_M):
    """Jusqu'où un avion et une antenne se voient, avec la courbure de la Terre et de l'air."""
    return 4.12 * (np.sqrt(altitude_m) + np.sqrt(antenne_m))


@dataclass(frozen=True)
class Carte:
    """Une grille de cases d'un demi-degré, pour les avions comme pour les brouilleurs possibles."""

    zone: config.Zone

    @property
    def forme(self) -> tuple[int, int]:
        z = self.zone
        return int(np.ceil((z.lat_max - z.lat_min) / PAS)), int(np.ceil((z.lon_max - z.lon_min) / PAS))

    def centres(self) -> tuple[np.ndarray, np.ndarray]:
        y, x = np.indices(self.forme)
        return self.zone.lat_min + (y + 0.5) * PAS, self.zone.lon_min + (x + 0.5) * PAS

    def case(self, lat, lon) -> np.ndarray:
        y = np.floor((lat - self.zone.lat_min) / PAS).astype(np.int64)
        x = np.floor((lon - self.zone.lon_min) / PAS).astype(np.int64)
        lignes, colonnes = self.forme
        return np.where((y >= 0) & (y < lignes) & (x >= 0) & (x < colonnes), y * colonnes + x, -1)


def relever(vols: Vols, carte: Carte) -> tuple[np.ndarray, np.ndarray]:
    """Pour chaque case et chaque étage : le nombre de pertes, et les heures de vol avec un bon GPS."""
    mauvais = sans_clignotement(vols)
    duree = np.diff(vols.temps_s)
    suite = (np.diff(vols.avion) == 0) & (duree <= TROU_MAX_S) & ~mauvais[:-1] & np.isfinite(vols.altitude_m[:-1])
    case = carte.case((vols.lat[:-1] + vols.lat[1:]) / 2, (vols.lon[:-1] + vols.lon[1:]) / 2)
    suite &= case >= 0
    etage = np.digitize(vols.altitude_m[:-1][suite], ETAGES_M)
    nombre = carte.forme[0] * carte.forme[1] * len(ALTITUDES_M)
    cle = case[suite] * len(ALTITUDES_M) + etage
    pertes = np.bincount(cle, mauvais[1:][suite], nombre)
    heures = np.bincount(cle, duree[suite] / 3600, nombre)
    return pertes, heures


# --- La recherche ---

PERTES_NORMALES = 0.02  # par heure de vol, hors brouillage : mesuré 0,012 en Europe de l'Ouest
PRUDENCE = 4.0  # les pertes arrivent par paquets (même avion, même minute) : on en compte une sur quatre
# On essaie environ 200 000 combinaisons d'endroits et de portées (exp(12)) : le hasard a donc 200 000 chances de
# réussir. Un brouilleur doit expliquer les pertes 3 millions de fois mieux (exp(15)) pour être ajouté.
GAIN_MIN = 15.0
BROUILLEURS_MAX = 25
TOURS = 3
FLOU_CASES = 1.4  # environ 80 km : la zone n'est jamais plus précise que cela


class Portees:
    """Pour chaque brouilleur possible et chaque portée, les cases et les étages qu'il atteindrait."""

    def __init__(self, carte: Carte, possibles: np.ndarray):
        lat, lon = (c.ravel() for c in carte.centres())
        self.carte, self.possibles = carte, possibles
        horizons = horizon_km(ALTITUDES_M)
        lignes, colonnes = [], []
        nombre = len(PORTEES_KM)
        for i, p in enumerate(possibles):
            loin = distance_km(lat, lon, lat[p], lon[p])
            pres = np.flatnonzero(loin <= PORTEES_KM[-1])
            anneau = np.searchsorted(PORTEES_KM, loin[pres])
            for etage, limite in enumerate(horizons):
                vu = loin[pres] <= limite
                lignes.append(i * nombre + anneau[vu])
                colonnes.append(pres[vu] * len(ALTITUDES_M) + etage)
        lignes, colonnes = np.concatenate(lignes), np.concatenate(colonnes)
        taille = (len(possibles) * nombre, len(lat) * len(ALTITUDES_M))
        self.matrice = sparse.csr_matrix((np.ones(len(lignes), np.float32), (lignes, colonnes)), taille)

    def dedans(self, valeurs: np.ndarray) -> np.ndarray:
        """La somme des valeurs à portée, pour chaque brouilleur possible (ligne) et chaque portée (colonne)."""
        return np.cumsum((self.matrice @ valeurs.astype(np.float32)).reshape(len(self.possibles), -1), axis=1, dtype=np.float64)

    def atteint(self, brouilleur: int, portee: int) -> np.ndarray:
        """Vrai pour chaque case et étage que ce brouilleur atteint avec cette portée."""
        debut = brouilleur * len(PORTEES_KM)
        touche = np.zeros(self.matrice.shape[1], bool)
        touche[self.matrice[debut : debut + portee + 1].indices] = True
        return touche


def distance_km(lat, lon, lat0, lon0) -> np.ndarray:
    a, b = np.radians(lat), np.radians(lat0)
    h = np.sin((a - b) / 2) ** 2 + np.cos(a) * np.cos(b) * np.sin(np.radians(lon - lon0) / 2) ** 2
    return 12742 * np.arcsin(np.sqrt(h))


def surface_km2(lat) -> np.ndarray:
    """La surface d'une case : elle rétrécit vers le nord."""
    return (PAS * 111.2) ** 2 * np.cos(np.radians(lat))


def gain(pertes, heures) -> np.ndarray:
    """Combien de fois un brouilleur explique mieux ces pertes que le hasard (en logarithme).

    Avec brouilleur, on ne connaît pas le rythme des pertes : on fait la moyenne de tous les rythmes, autour
    d'une perte par heure. Sans brouilleur, le rythme est celui d'une région calme.
    """
    k, t = pertes / PRUDENCE, heures / PRUDENCE
    avec = gammaln(1 + k) - (1 + k) * np.log(1 + t)
    sans = k * np.log(PERTES_NORMALES) - PERTES_NORMALES * t
    return avec - sans


def chercher(pertes: np.ndarray, heures: np.ndarray, portees: Portees) -> list[dict]:
    """Les brouilleurs qui expliquent les pertes, chacun avec la probabilité de chaque endroit."""
    trouves: list[tuple[int, int]] = []

    def essayer(autres: list[tuple[int, int]]) -> np.ndarray:
        libre = np.ones(len(pertes), bool)
        for b, r in autres:
            libre &= ~portees.atteint(b, r)
        return gain(portees.dedans(pertes * libre), portees.dedans(heures * libre))

    while len(trouves) < BROUILLEURS_MAX:
        gains = essayer(trouves)
        if gains.max() < GAIN_MIN:
            break
        trouves.append(np.unravel_index(gains.argmax(), gains.shape))
    for _ in range(TOURS):
        for i in range(len(trouves) - 1, -1, -1):
            gains = essayer(trouves[:i] + trouves[i + 1 :])
            if gains.max() < GAIN_MIN:
                trouves.pop(i)
            else:
                trouves[i] = np.unravel_index(gains.argmax(), gains.shape)
    reponse = []
    for i in range(len(trouves)):
        gains = essayer(trouves[:i] + trouves[i + 1 :])
        endroits = logsumexp(gains, axis=1)
        reponse.append({"gain": float(gains.max()), "meilleur": trouves[i], "probabilite": flouter(endroits, portees)})
    return reponse


def flouter(endroits: np.ndarray, portees: Portees) -> np.ndarray:
    """Une probabilité par case de la carte, volontairement floue."""
    grille = np.zeros(portees.carte.forme)
    grille.ravel()[portees.possibles] = np.exp(endroits - logsumexp(endroits))
    grille = ndimage.gaussian_filter(grille, FLOU_CASES, mode="constant")
    return grille / grille.sum()


def zone_a(probabilite: np.ndarray, part: float) -> np.ndarray:
    """Les cases les plus probables, jusqu'à atteindre cette part (0,8 = 80 %)."""
    ordre = np.argsort(-probabilite, axis=None)
    assez = np.searchsorted(np.cumsum(probabilite.ravel()[ordre]), part) + 1
    zone = np.zeros(probabilite.size, bool)
    zone[ordre[:assez]] = True
    return zone.reshape(probabilite.shape)


# --- Les vrais avions ---

PART_DE_LA_ZONE = 0.8
MOITIES = 10  # chaque partage au hasard donne deux moitiés, donc 20 contrôles
SOLIDE_MIN = 0.8  # une zone retrouvée moins souvent change trop avec les avions choisis : on ne la montre pas
RAYON_MAX_KM = 300  # au-delà, la zone est trop vague pour dire quelque chose


def analyser(vols: Vols, portees: Portees) -> list[dict]:
    return chercher(*relever(vols, portees.carte), portees)


def compter_les_retours(zones: list[np.ndarray], vols: Vols, portees: Portees, hasard) -> list[int]:
    """Combien de fois chaque zone est retrouvée avec seulement la moitié des avions."""
    retours = np.zeros(len(zones), int)
    for _ in range(MOITIES):
        pile = hasard.random(vols.avion.max() + 1) < 0.5
        for moitie in (pile, ~pile):
            autres = [zone_a(f["probabilite"], PART_DE_LA_ZONE) for f in analyser(vols.garder(moitie[vols.avion]), portees)]
            retours += [any((z & a).any() for a in autres if rayon_km(a, portees.carte) <= RAYON_MAX_KM) for z in zones]
    return retours.tolist()


def rayon_km(zone: np.ndarray, carte: Carte) -> float:
    """Le rayon du cercle qui a la même surface que la zone."""
    return float(np.sqrt(surface_km2(carte.centres()[0])[zone].sum() / np.pi))


def executer(jour: date, zone_nom: str, graine: int = 0) -> Path:
    carte = Carte(config.lire_zone(zone_nom))
    vols = lire_vols(jour, zone_nom)
    portees = Portees(carte, np.arange(carte.forme[0] * carte.forme[1]))
    pertes, heures = relever(vols, carte)
    foyers = sorted(chercher(pertes, heures, portees), key=lambda f: -f["gain"])
    zones = [zone_a(f["probabilite"], PART_DE_LA_ZONE) for f in foyers]
    retours = compter_les_retours(zones, vols, portees, np.random.default_rng(graine))
    survol = heures.reshape(*carte.forme, -1).sum(2)
    bilan = {"jour": jour.isoformat(), "pas_degres": PAS, "part": PART_DE_LA_ZONE, "controles": 2 * MOITIES, "foyers": []}
    for foyer, zone, retour in zip(foyers, zones, retours):
        atteint = portees.atteint(*foyer["meilleur"])
        bilan["foyers"].append(
            {
                "cases": np.argwhere(zone).tolist(),  # ligne depuis le sud, colonne depuis l'ouest
                "rayon_km": round(rayon_km(zone, carte)),
                "gain": round(foyer["gain"], 1),
                "pertes": int(pertes[atteint].sum()),
                "heures": round(float(heures[atteint].sum()), 1),
                "retrouve": retour,
                "solide": bool(retour >= SOLIDE_MIN * 2 * MOITIES and rayon_km(zone, carte) <= RAYON_MAX_KM),
                "part_sans_avions": round(float((survol[zone] < 0.5).mean()), 2),
            }
        )
    sortie = dossier_gps(jour) / "origines.json"
    sortie.write_text(json.dumps(bilan, ensure_ascii=False), "utf-8")
    for f in bilan["foyers"]:
        y, x = np.mean(f["cases"], axis=0)
        print(f"{carte.zone.lat_min + (y + 0.5) * PAS:.0f}N {carte.zone.lon_min + (x + 0.5) * PAS:.0f}E", {c: v for c, v in f.items() if c != "cases"})
    return sortie


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Estime les zones d'où vient probablement le brouillage GPS")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("--zone", default="europe_moyen_orient")
    options = lecteur.parse_args()
    print("Terminé :", executer(options.jour, options.zone))
