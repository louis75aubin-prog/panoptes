"""Calcule les routes des cargos à partir des jours de détections : data/web/routes.geojson.

    python -m panoptes.routes        après panoptes.navires_jours

1. Je compte les cargos dans des cases de 5 km. Un navire à l'ancre, revu au même endroit, ne compte qu'une fois.
2. Je divise par le nombre de fois où le satellite a regardé la case. Sinon, je dessinerais ses passages, pas les routes.
3. J'adoucis le résultat, comme une photo un peu floue : les cargos d'une même route forment alors une longue bosse.
4. Je suis le sommet de ces bosses, comme on suit une crête en montagne. Ces crêtes sont les routes.

Ce n'est pas une carte officielle : là où peu de cargos ont été vus, il manque des routes. Pour savoir si elles valent
quelque chose, je les calcule avec un jour sur deux, et je regarde si les cargos des autres jours sont dessus.
"""

import argparse
import json
import math
from datetime import date
from pathlib import Path

import numpy as np
import shapely
from rasterio.enums import MergeAlg
from rasterio.features import rasterize
from rasterio.transform import from_origin
from scipy import ndimage
from shapely.geometry import shape

from panoptes import config
from panoptes.navires_jours import ZONE, lire_objets, lire_un_jour

PAS = 0.05  # le côté d'une case, en degrés
KM_PAR_DEGRE = 111.2
FLOU_KM = 12  # deux cargos d'une même route ne sont pas exactement l'un derrière l'autre
ANCRE = 0.01  # en degrés, environ 1 km : revu si près un autre jour, c'est sans doute le même navire à l'ancre
# Une route commence là où elle est sûre, et se suit tant qu'elle reste visible. Netteté 0 : la mer est aussi fréquentée sur
# les côtés ; 1 : elle y est vide. Le second nombre est celui des cargos vus autour.
SURE = (0.3, 4)
VISIBLE = (0.15, 2)
SURE_MIN_KM = 60  # un trait doit être sûr sur au moins cette longueur : un petit bout pourrait être un hasard
EPINE_KM = 40  # un petit bout qui dépasse d'une route, sans mener nulle part
MORCEAU_KM = 200  # une route est coupée en morceaux, pour dire où elle est plus ou moins fréquentée
NIVEAUX = 3
PRES_KM = 15  # pour la vérification : un cargo à moins de 15 km d'une route est « dessus »
VOISINES = [(-1, 0), (0, 1), (1, 0), (0, -1), (-1, -1), (-1, 1), (1, 1), (1, -1)]  # celles qui se touchent par un côté d'abord


class Grille:
    """La zone, découpée en cases. Ligne 0 en haut, au nord."""

    def __init__(self, zone: config.Zone, terre: list | None = None):
        self.ouest, self.nord = zone.lon_min, zone.lat_max
        self.forme = (round((zone.lat_max - zone.lat_min) / PAS), round((zone.lon_max - zone.lon_min) / PAS))
        self.lats = self.nord - PAS * (np.arange(self.forme[0]) + 0.5)
        self.haut_km = PAS * KM_PAR_DEGRE
        self.large_km = self.haut_km * np.cos(np.radians(self.lats))[:, None]  # une case rétrécit vers le nord
        self.mer = self.dessiner(terre or []) == 0
        self.au_bord = ndimage.binary_dilation(self.mer, np.ones((3, 3)))  # une route peut frôler la côte, pas entrer dans les terres

    def dessiner(self, formes: list, **reglages) -> np.ndarray:
        """1 dans les cases couvertes par ces formes, 0 ailleurs."""
        formes = [f for f in formes if not f.is_empty]
        if not formes:
            return np.zeros(self.forme, "uint8")
        return rasterize(formes, self.forme, transform=from_origin(self.ouest, self.nord, PAS, PAS), **reglages)

    def fois_regardee(self, passages: list) -> np.ndarray:
        """Combien de fois le satellite a regardé chaque case : les passages s'ajoutent."""
        return self.dessiner(passages, merge_alg=MergeAlg.add).astype(float)

    def cases(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        lignes = np.floor((self.nord - points[:, 1]) / PAS).astype(int).clip(0, self.forme[0] - 1)
        colonnes = np.floor((points[:, 0] - self.ouest) / PAS).astype(int).clip(0, self.forme[1] - 1)
        return lignes, colonnes

    def lieu(self, ligne: float, colonne: float) -> tuple[float, float]:
        return self.ouest + PAS * (colonne + 0.5), self.nord - PAS * (ligne + 0.5)

    def adoucir(self, image: np.ndarray) -> np.ndarray:
        """Le même flou en kilomètres partout, alors que les cases n'ont pas toutes la même largeur."""
        floue = ndimage.gaussian_filter1d(image, FLOU_KM / self.haut_km, axis=0, mode="constant")
        for n, large in enumerate(self.large_km[:, 0]):
            floue[n] = ndimage.gaussian_filter1d(floue[n], FLOU_KM / large, mode="constant")
        return floue


def lire_les_cargos(jours: list[str]) -> tuple[list[np.ndarray], list[list]]:
    """Pour chaque jour : la position des cargos, et ce que le satellite a regardé."""
    cargos, passages = [], []
    for jour in jours:
        dossier, _, regardes = lire_un_jour(date.fromisoformat(jour))
        points = [o["geometry"]["coordinates"] for o in lire_objets(dossier / "detections.geojson") if o["properties"]["type"] == "cargo"]
        cargos.append(np.array(points, dtype=float).reshape(-1, 2))
        passages.append(regardes)
    return cargos, passages


def sans_les_ancres(points: np.ndarray) -> np.ndarray:
    """Un seul point par case de 1 km, tous jours confondus."""
    _, premiers = np.unique(np.floor(points / ANCRE).astype(int), axis=0, return_index=True)
    return points[np.sort(premiers)]


def frequentation(grille: Grille, points: np.ndarray, regardes: list) -> tuple[np.ndarray, np.ndarray]:
    """Les cargos vus à chaque passage du satellite, pour 1 000 km² de mer, et combien j'en ai vu autour de chaque case."""
    vus = np.zeros(grille.forme)
    np.add.at(vus, grille.cases(points), 1)
    surface = grille.large_km * grille.haut_km / 1000
    vus, regarde = grille.adoucir(vus), grille.adoucir(grille.fois_regardee(regardes) * surface)
    # Au centre du flou, un navire compte pour 1 : la somme ressemble alors à un nombre de navires.
    autour = vus * 2 * math.pi * FLOU_KM**2 / (grille.large_km * grille.haut_km)
    return np.divide(vus, regarde, out=np.zeros(grille.forme), where=regarde > 0.02 * surface), autour


def cretes(grille: Grille, d: np.ndarray, autour: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Les cases au sommet d'une bosse, celles qui sont sûres, et le petit décalage (en cases) jusqu'au vrai sommet.

    En travers d'une route, la fréquentation monte puis descend. Je cherche pour chaque case la direction où elle se
    courbe le plus : c'est le travers. Si le sommet tombe dans la case, elle est sur la crête (méthode de Steger, 1998).
    """
    pente_y, pente_x = np.gradient(d)
    pente_y, pente_x = pente_y / grille.haut_km, pente_x / grille.large_km
    xy, xx = np.gradient(pente_x)
    yy = np.gradient(pente_y, axis=0) / grille.haut_km
    xy, xx = xy / grille.haut_km, xx / grille.large_km
    courbure = (xx + yy) / 2 - np.hypot((xx - yy) / 2, xy)
    angle = np.arctan2(2 * xy, xx - yy) / 2 + math.pi / 2
    travers_x, travers_y = np.cos(angle), np.sin(angle)
    creuse = courbure < 0
    distance = np.divide(-(pente_x * travers_x + pente_y * travers_y), courbure, out=np.full(d.shape, np.inf), where=creuse)
    with np.errstate(invalid="ignore"):
        decalage_x, decalage_y = distance * travers_x / grille.large_km, distance * travers_y / grille.haut_km
    nettete = np.divide(-courbure * FLOU_KM**2, d, out=np.zeros(d.shape), where=d > 0)
    sommet = creuse & (np.abs(decalage_x) <= 0.7) & (np.abs(decalage_y) <= 0.7)
    visibles, sures = (sommet & (nettete >= net) & (autour >= cargos) for net, cargos in (VISIBLE, SURE))
    return visibles, sures, decalage_x, decalage_y


def amincir(image: np.ndarray) -> np.ndarray:
    """Réduit chaque trait à une seule case de large, sans le couper (Zhang et Suen, 1984)."""
    image = np.pad(image, 1).astype(np.uint8)
    while True:
        avant = image.sum()
        for etape in (0, 1):
            n, ne, e, se, s, so, o, no = (
                np.roll(image, decalage, (0, 1)) for decalage in [(1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1)]
            )
            tour = [n, ne, e, se, s, so, o, no]
            voisins = sum(tour)
            entrees = sum((a == 0) & (b == 1) for a, b in zip(tour, tour[1:] + tour[:1], strict=True))
            coin = (n * e * s == 0) & (e * s * o == 0) if etape == 0 else (n * e * o == 0) & (n * s * o == 0)
            image[(image == 1) & (voisins >= 2) & (voisins <= 6) & (entrees == 1) & coin] = 0
        if image.sum() == avant:
            return image[1:-1, 1:-1].astype(bool)


def suivre(traits: np.ndarray) -> list[list[tuple[int, int]]]:
    """Les cases d'un trait, dans l'ordre : d'un bout ou d'un croisement jusqu'au suivant."""
    cases = {(int(y), int(x)) for y, x in np.argwhere(traits)}

    def voisines(case):
        y, x = case
        cotes = [(y + dy, x + dx) for dy, dx in VOISINES[:4] if (y + dy, x + dx) in cases]
        # Un voisin en coin ne compte pas si l'on peut l'atteindre par un côté : sinon, chaque virage serait un croisement.
        coins = [(y + dy, x + dx) for dy, dx in VOISINES[4:] if (y + dy, x + dx) in cases and (y + dy, x) not in cases and (y, x + dx) not in cases]
        return cotes + coins

    autour = {case: voisines(case) for case in cases}
    noeuds = {case for case, v in autour.items() if len(v) != 2}
    chemins, faits = [], set()

    def marcher(depart, suivante):
        chemin = [depart, suivante]
        while chemin[-1] not in noeuds and chemin[-1] != depart:
            chemin.append(next(v for v in autour[chemin[-1]] if v != chemin[-2]))
        faits.update({(chemin[0], chemin[1]), (chemin[-1], chemin[-2])})
        faits.update(chemin[1:-1])
        chemins.append(chemin)

    for noeud in sorted(noeuds):
        for suivante in autour[noeud]:
            if (noeud, suivante) not in faits:
                marcher(noeud, suivante)
    for case in sorted(cases - noeuds):  # les boucles, sans bout ni croisement
        if case not in faits:
            marcher(case, autour[case][0])
            faits.add(case)
    return chemins


def longueur_km(ligne: np.ndarray) -> np.ndarray:
    """La distance depuis le début, à chaque point de la ligne."""
    milieux = np.radians((ligne[1:, 1] + ligne[:-1, 1]) / 2)
    pas = np.hypot(np.diff(ligne[:, 0]) * np.cos(milieux), np.diff(ligne[:, 1])) * KM_PAR_DEGRE
    return np.concatenate([[0], np.cumsum(pas)])


def lisser(ligne: np.ndarray) -> np.ndarray:
    """Chaque point devient la moyenne de ses voisins. Les deux bouts ne bougent pas : les croisements restent joints."""
    for _ in range(4):
        ligne = np.concatenate([ligne[:1], (ligne[:-2] + 2 * ligne[1:-1] + ligne[2:]) / 4, ligne[-1:]])
    return ligne


def tracer(grille: Grille, points: np.ndarray, regardes: list) -> list[tuple[np.ndarray, float]]:
    """Les routes, en morceaux : leurs points et leur fréquentation moyenne."""
    d, autour = frequentation(grille, sans_les_ancres(points), regardes)
    visibles, sures, decalage_x, decalage_y = cretes(grille, d, autour)
    traits = amincir(visibles & grille.au_bord)
    groupes, combien = ndimage.label(traits, np.ones((3, 3)))
    km_surs = np.bincount(groupes[traits & sures], minlength=combien + 1) * grille.haut_km
    traits &= km_surs[groupes] >= SURE_MIN_KM
    chemins = suivre(traits)

    lignes = []
    for chemin in chemins:
        y, x = np.array(chemin).T
        nature = np.array([grille.lieu(a, b) for a, b in zip(y + decalage_y[y, x].clip(-1, 1), x + decalage_x[y, x].clip(-1, 1), strict=True)])
        for bout in (0, -1):
            nature[bout] = grille.lieu(y[bout], x[bout])
        lignes.append((lisser(nature), chemin))

    departs = {}
    for _, chemin in lignes:
        for bout in (chemin[0], chemin[-1]):
            departs[bout] = departs.get(bout, 0) + 1

    morceaux = []
    for ligne, chemin in lignes:
        km = longueur_km(ligne)
        if min(departs[chemin[0]], departs[chemin[-1]]) == 1 and km[-1] < EPINE_KM:
            continue
        combien = max(1, round(km[-1] / MORCEAU_KM))
        coupes = np.searchsorted(km, np.linspace(0, km[-1], combien + 1)[1:-1])
        bornes = [0, *(int(c) for c in coupes), len(ligne) - 1]
        for a, b in zip(bornes, bornes[1:], strict=False):
            if b > a:
                y, x = np.array(chemin[a : b + 1]).T
                morceaux.append((ligne[a : b + 1], float(d[y, x].mean())))
    return morceaux


def verifier(grille: Grille, cargos: list[np.ndarray], passages: list[list]) -> dict:
    """Je trace les routes avec un jour sur deux. Les cargos des autres jours sont-ils dessus plus souvent que par hasard ?

    Le hasard, c'est la part de la mer regardée qui est à moins de 15 km d'une route : des points jetés n'importe où dans
    cette mer tomberaient dessus aussi souvent.
    """
    essais = []
    for depart in (0, 1):
        apprendre, garder = range(depart, len(cargos), 2), range(1 - depart, len(cargos), 2)
        morceaux = tracer(grille, np.concatenate([cargos[n] for n in apprendre]), [p for n in apprendre for p in passages[n]])
        pres = loin_de_tout(grille, morceaux) <= PRES_KM
        autres = sans_les_ancres(np.concatenate([cargos[n] for n in garder]))
        dessus = pres[grille.cases(autres)].mean()
        poids = grille.fois_regardee([p for n in garder for p in passages[n]]) * grille.large_km * grille.mer
        essais.append((float(dessus), float((poids * pres).sum() / poids.sum()), len(autres)))
    dessus, hasard, combien = np.mean([e[:2] for e in essais], axis=0).tolist() + [sum(e[2] for e in essais)]
    return {"dessus": round(dessus, 2), "hasard": round(hasard, 2), "cargos": combien, "pres_km": PRES_KM}


def loin_de_tout(grille: Grille, morceaux: list) -> np.ndarray:
    """La distance de chaque case à la route la plus proche, en km."""
    dessin = grille.dessiner([shapely.LineString(ligne) for ligne, _ in morceaux], all_touched=True)
    _, (y, x) = ndimage.distance_transform_edt(dessin == 0, return_indices=True, sampling=(1, 0.65))
    lignes, colonnes = np.indices(grille.forme)
    return np.hypot((y - lignes) * grille.haut_km, (x - colonnes) * grille.large_km)


def exporter() -> Path:
    web = config.DONNEES / "web"
    jours = [r["jour"] for r in json.loads((web / "jours" / "resume.json").read_text("utf-8"))]
    terre = [shapely.make_valid(shape(o["geometry"])) for o in lire_objets(web / "fond" / "terre.geojson")]
    grille = Grille(config.lire_zone(ZONE), terre)
    cargos, passages = lire_les_cargos(jours)
    morceaux = tracer(grille, np.concatenate(cargos), [p for jour in passages for p in jour])
    bornes = np.quantile([force for _, force in morceaux], np.linspace(0, 1, NIVEAUX + 1)[1:-1])
    objets = [
        {
            "type": "Feature",
            "properties": {"niveau": int(np.searchsorted(bornes, force)) + 1},
            "geometry": {"type": "LineString", "coordinates": np.round(np.array(shapely.LineString(ligne).simplify(0.015).coords), 3).tolist()},
        }
        for ligne, force in sorted(morceaux, key=lambda m: m[1])
    ]
    bilan = {"premier": jours[0], "dernier": jours[-1], "cargos": sum(map(len, cargos)), "km": round(sum(longueur_km(m)[-1] for m, _ in morceaux)), "essai": verifier(grille, cargos, passages)}
    sortie = web / "routes.geojson"
    sortie.write_text(json.dumps({"type": "FeatureCollection", "bilan": bilan, "features": objets}, separators=(",", ":")), "utf-8")
    print(f"{len(objets)} morceaux, {bilan}")
    return sortie


if __name__ == "__main__":
    argparse.ArgumentParser(description="Calcule les routes des cargos à partir des jours de détections").parse_args()
    print("Terminé :", exporter())
