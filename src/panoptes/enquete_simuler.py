"""Où peut être un navire dont le signal s'est interrompu ? On lâche des centaines de bateaux imaginaires.

C'est un filtre particulaire. Toutes les 10 minutes, chaque bateau imaginaire copie ce qu'a fait un
vrai navire passé au même endroit, dans la même direction, un autre jour. Il suit donc les vraies
routes, tourne où l'on tourne et entre dans les ports où l'on entre. Un bateau imaginaire qui touche
la terre est éliminé, et remplacé par la copie d'un autre.
"""

import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import rasterio.features
import shapely
from rasterio.transform import from_bounds
from scipy.spatial import cKDTree
from shapely.geometry import shape

from panoptes import config, cotes, traces
from panoptes.ais_nettoyer import NOEUD_M_S
from panoptes.cotes import METRES_PAR_DEGRE

PAS_S = 600
PARTICULES = 500
TROU_MAX_S = 300  # un vrai trajet n'est copié que là où ses messages se suivent

# À quel point deux situations se ressemblent-elles ? Un écart de 1 vaut : 2 km, 10 degrés, ou 30 % de vitesse.
ECART_KM = 2.0
ECART_CAP = np.radians(10)
ECART_VITESSE = 0.3
VOISINS = 10  # on tire au sort parmi les 10 situations les plus proches
RESSEMBLANCE_MAX = 4.0  # au-delà, personne n'est passé par là : le bateau imaginaire avance presque droit
GARDE_CAP = 0.5  # quand on copie un navire au cap un peu différent, on garde la moitié de l'écart

CASES = (2600, 3625)  # la carte de la terre : des cases d'environ 250 m
LAT_MILIEU = (traces.ZONE.lat_min + traces.ZONE.lat_max) / 2


def vers_km(lat, lon) -> tuple[np.ndarray, np.ndarray]:
    """Un plan commun en kilomètres : l'est et le nord."""
    return np.asarray(lon) * np.cos(np.radians(LAT_MILIEU)) * METRES_PAR_DEGRE / 1000, np.asarray(lat) * METRES_PAR_DEGRE / 1000


def vers_degres(x, y) -> tuple[np.ndarray, np.ndarray]:
    return np.asarray(y) * 1000 / METRES_PAR_DEGRE, np.asarray(x) * 1000 / METRES_PAR_DEGRE / np.cos(np.radians(LAT_MILIEU))


def etirement(y) -> np.ndarray:
    """Dans ce plan, un kilomètre vers l'est est un peu trop long ou trop court selon la latitude."""
    return np.cos(np.radians(LAT_MILIEU)) / np.cos(np.radians(np.asarray(y) * 1000 / METRES_PAR_DEGRE))


@dataclass(frozen=True)
class Etats:
    """Des positions (km) et des vitesses (km par heure) : est, puis nord."""

    x: np.ndarray
    y: np.ndarray
    vx: np.ndarray
    vy: np.ndarray

    def choisir(self, lesquels) -> "Etats":
        return Etats(self.x[lesquels], self.y[lesquels], self.vx[lesquels], self.vy[lesquels])


def etats_a(
    t: traces.Traces, navire: int, instants, trou_max: float = TROU_MAX_S, apres_s: float = 60
) -> tuple[Etats, np.ndarray]:
    """La position et la vitesse d'un navire à des instants donnés, et si l'on peut s'y fier.

    La vitesse se calcule entre une minute avant et une minute après. Au moment d'une coupure, on n'a
    pas le droit de regarder après : il faut alors apres_s=0.
    """
    lignes = t.lignes(navire)
    s = t.seconde[lignes]
    x, y = vers_km(t.lat[lignes].astype(float), t.lon[lignes].astype(float))
    instants = np.asarray(instants, float)
    if len(s) < 2:
        vide = np.full(len(instants), np.nan)
        return Etats(vide, vide, vide, vide), np.zeros(len(instants), bool)
    suivant = np.clip(np.searchsorted(s, instants, side="right"), 1, len(s) - 1)
    fiable = (s[suivant] - s[suivant - 1] <= trou_max) & (instants >= s[0]) & (instants <= s[-1])
    avant, apres = np.maximum(instants - 60, s[0]), np.minimum(instants + apres_s, s[-1])
    duree = np.maximum(apres - avant, 1) / 3600
    vx = (np.interp(apres, s, x) - np.interp(avant, s, x)) / duree
    vy = (np.interp(apres, s, y) - np.interp(avant, s, y)) / duree
    return Etats(np.interp(instants, s, x), np.interp(instants, s, y), vx, vy), fiable


def ressemblance(e: Etats) -> np.ndarray:
    """Cinq nombres par situation. Deux situations proches ont des nombres proches."""
    noeuds = np.hypot(e.vx, e.vy) / 1.852
    direction = np.minimum(noeuds, 1) / np.maximum(noeuds, 1e-9) / 1.852 / ECART_CAP  # sans importance à l'arrêt
    return np.column_stack(
        [e.x / ECART_KM, e.y / ECART_KM, e.vx * direction, e.vy * direction, np.log1p(noeuds) / ECART_VITESSE]
    )


@dataclass(frozen=True)
class Exemples:
    """De vrais trajets, coupés en morceaux de 10 minutes : l'état au début et l'état à la fin."""

    debut: Etats
    fin: Etats
    arbre: cKDTree

    @staticmethod
    def creer(debut: Etats, fin: Etats) -> "Exemples":
        return Exemples(debut, fin, cKDTree(ressemblance(debut)))


def morceaux(t: traces.Traces) -> tuple[Etats, Etats]:
    debuts, fins = [], []
    for navire in range(len(t.types)):
        s = t.seconde[t.lignes(navire)]
        if len(s) < 2:
            continue
        instants = np.arange(max(s[0], 0), s[-1] + 1, PAS_S)
        etats, fiable = etats_a(t, navire, instants)
        suite = np.flatnonzero(fiable[:-1] & fiable[1:])
        debuts.append(etats.choisir(suite))
        fins.append(etats.choisir(suite + 1))
    coller = lambda liste: Etats(*(np.concatenate([getattr(e, n) for e in liste]) for n in ("x", "y", "vx", "vy")))
    return coller(debuts), coller(fins)


def jours_d_exemple(jour: date) -> list[date]:
    """Tous les jours connus, sauf celui de l'enquête et la veille : sinon un navire se copierait lui-même."""
    connus = sorted(date.fromisoformat(f.stem) for f in traces.chemin(jour).parent.glob("*.npz"))
    return [j for j in connus if j not in (jour, jour - timedelta(days=1), jour + timedelta(days=1))]


def lire_exemples(jour: date) -> Exemples:
    paires = [morceaux(traces.lire(j)) for j in jours_d_exemple(jour)]
    coller = lambda k: Etats(*(np.concatenate([getattr(p[k], n) for p in paires]) for n in ("x", "y", "vx", "vy")))
    return Exemples.creer(coller(0), coller(1))


# --- La terre ---


def case(x, y) -> tuple[np.ndarray, np.ndarray]:
    lat, lon = vers_degres(x, y)
    z = traces.ZONE
    ligne = (z.lat_max - lat) / (z.lat_max - z.lat_min) * CASES[0]
    colonne = (lon - z.lon_min) / (z.lon_max - z.lon_min) * CASES[1]
    return np.clip(ligne, 0, CASES[0] - 1).astype(int), np.clip(colonne, 0, CASES[1] - 1).astype(int)


def dessiner_la_terre() -> np.ndarray:
    """Vrai là où il y a de la terre : OpenStreetMap près des images, Natural Earth ailleurs."""
    z = traces.ZONE
    echelle = from_bounds(z.lon_min, z.lat_min, z.lon_max, z.lat_max, CASES[1], CASES[0])
    dessiner = lambda formes: rasterio.features.rasterize(formes, CASES, transform=echelle, dtype="uint8").astype(bool)
    fond = json.loads((config.DONNEES / "brut" / "fond" / "terre.json").read_text("utf-8"))
    terre = dessiner([shape(f["geometry"]) for f in fond["features"]])
    for fichier in sorted((config.DONNEES / "propre" / "cotes").glob("*.wkb")):
        zone = config.lire_zone(fichier.stem)
        eau = shapely.from_wkb(fichier.read_bytes()).buffer(cotes.DISTANCE_COTE_M / METRES_PAR_DEGRE)
        cadre = dessiner([shapely.box(zone.lon_min, zone.lat_min, zone.lon_max, zone.lat_max)])
        terre = np.where(cadre, ~dessiner([eau]), terre)
    return terre


def lire_terre() -> np.ndarray:
    garde = config.DONNEES / "propre" / "cotes" / "terre_simulation.npy"
    if not garde.exists():
        np.save(garde, np.packbits(dessiner_la_terre()))
    return np.unpackbits(np.load(garde), count=CASES[0] * CASES[1]).reshape(CASES).astype(bool)


def ouvrir_les_passages(terre: np.ndarray, exemples: Exemples) -> np.ndarray:
    """Un vrai navire est passé dans cette case ? Alors c'est de l'eau : un port ou un canal étroit."""
    terre = terre.copy()
    terre[case(exemples.debut.x, exemples.debut.y)] = False
    return terre


# --- La simulation ---


def avancer(e: Etats, exemples: Exemples, hasard: np.random.Generator) -> Etats:
    """Fait avancer chaque bateau imaginaire de 10 minutes, en copiant un vrai navire."""
    ecarts, voisins = exemples.arbre.query(ressemblance(e), k=VOISINS, workers=-1)
    poids = np.exp(-(ecarts**2 - ecarts[:, :1] ** 2) / 2).cumsum(axis=1)
    rang = (hasard.random((len(e.x), 1)) * poids[:, -1:] > poids).sum(axis=1)
    copie = voisins[np.arange(len(e.x)), rang]
    perdu = ecarts[:, 0] > RESSEMBLANCE_MAX
    copie[perdu] = hasard.integers(len(exemples.debut.x), size=perdu.sum())
    a, b = exemples.debut.choisir(copie), exemples.fin.choisir(copie)

    # Les nombres complexes rendent les virages faciles : multiplier fait tourner et change la taille.
    v, va, vb = e.vx + 1j * e.vy, a.vx + 1j * a.vy, b.vx + 1j * b.vy
    trajet = (b.x - a.x) + 1j * (b.y - a.y)
    en_route = (abs(v) > 1.852) & (abs(va) > 1.852)
    rapport = np.where(en_route, v / np.where(en_route, va, 1), 1)
    taille = np.clip(abs(rapport), 0.5, 2)
    angle = np.angle(rapport) * np.where(perdu, 1, GARDE_CAP)
    ajuste = taille * np.exp(1j * angle)
    arret = perdu & ~en_route  # aucun exemple utile : le bateau garde sa vitesse
    trajet = np.where(arret, v * PAS_S / 3600, trajet * ajuste)
    vitesse = np.where(arret, v, vb * ajuste)
    return Etats(e.x + trajet.real, e.y + trajet.imag, vitesse.real, vitesse.imag)


def remplacer_les_echoues(avant: Etats, apres: Etats, terre: np.ndarray, par_navire: int, hasard) -> Etats:
    """Élimine les bateaux imaginaires arrivés à terre, et copie des survivants du même navire à leur place."""
    a_terre = terre[case(apres.x, apres.y)].reshape(-1, par_navire)
    source = np.arange(a_terre.size).reshape(a_terre.shape)
    for navire in np.flatnonzero(a_terre.any(axis=1)):
        survivants = source[navire][~a_terre[navire]]
        if len(survivants):
            source[navire][a_terre[navire]] = hasard.choice(survivants, a_terre[navire].sum())
    suite = apres.choisir(source.ravel())
    tous_a_terre = np.repeat(a_terre.all(axis=1), par_navire)  # personne ne survit : ils restent où ils étaient
    return Etats(*(np.where(tous_a_terre, getattr(avant, n), getattr(suite, n)) for n in ("x", "y", "vx", "vy")))


def simuler(departs: Etats, durees_s: np.ndarray, exemples: Exemples, terre: np.ndarray, hasard, particules: int = PARTICULES):
    """Les positions possibles de chaque navire à la fin de sa durée, et tous les pas pour l'animation.

    Renvoie l'état final (une ligne par navire, une colonne par bateau imaginaire) et la liste des états
    à chaque pas de 10 minutes.
    """
    e = Etats(*(np.repeat(getattr(departs, n), particules) for n in ("x", "y", "vx", "vy")))
    durees = np.repeat(np.asarray(durees_s, float), particules)
    fin = {n: getattr(e, n).copy() for n in ("x", "y", "vx", "vy")}
    pas = [e]
    for k in range(int(np.ceil(durees.max() / PAS_S))):
        suite = remplacer_les_echoues(e, avancer(e, exemples, hasard), terre, particules, hasard)
        part = np.clip(durees / PAS_S - k, 0, 1)  # le dernier pas est souvent incomplet
        for n in fin:
            en_cours = part > 0
            fin[n][en_cours] = (getattr(e, n) + part * (getattr(suite, n) - getattr(e, n)))[en_cours]
        e = suite
        pas.append(e)
    forme = (-1, particules)
    ranger = lambda etat: Etats(*(np.asarray(v).reshape(forme) for v in (etat.x, etat.y, etat.vx, etat.vy)))
    return ranger(Etats(**fin)), [ranger(p) for p in pas]
