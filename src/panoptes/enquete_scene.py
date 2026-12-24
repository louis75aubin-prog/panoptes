"""Prépare une enquête : l'image radar, ses points brillants, et les navires à chercher.

Une « recherche » contient tout ce que le moteur a le droit de savoir : la dernière position de chaque
navire silencieux, et l'image. Jamais ce que le navire a fait après.
"""

import json
from dataclasses import dataclass, replace
from datetime import date

import numpy as np
import shapely

from panoptes import config, cotes, traces
from panoptes.enquete_comparer import Reglages, dans_l_image, densite, partager, poids_de_la_taille
from panoptes.enquete_simuler import Etats, Exemples, simuler, vers_degres
from panoptes.radar_geometrie import Geometrie, PriseDeVue, lire_geometrie, lire_prise_de_vue
from panoptes.radar_telecharger import dossier_brut

VITESSE_MIN_NOEUDS = 3  # à l'ancre ou au port, un navire silencieux n'a rien d'étonnant
# Les points brillants à qui il manque un AIS. Les signaux se coupent surtout là où l'AIS est mal capté : un
# point « ais_incertain » n'est donc pas montré comme « non identifié », mais il peut être le navire cherché.
SANS_AIS = ("non_identifie", "ais_incertain")
PRESENCE_MIN = 0.05  # on n'enquête que si le navire avait au moins 5 % de chances d'être sous l'image


@dataclass(frozen=True)
class Scene:
    jour: date
    zone: str
    geo: Geometrie
    vue: PriseDeVue
    mer: object
    points: list[dict]
    instant: float  # le milieu de l'image, en secondes depuis minuit

    @staticmethod
    def lire(jour: date, zone_nom: str) -> "Scene":
        brut = dossier_brut(jour, zone_nom)
        vue = lire_prise_de_vue(brut / "geometrie.xml", config.lire_fichier_zone(zone_nom)["radar"]["hauteur_mer_m"])
        propre = config.DONNEES / "propre" / "radar" / jour.isoformat() / zone_nom
        mer = cotes.mer(zone_nom)
        shapely.prepare(mer)
        points = json.loads((propre / "tri.json").read_text("utf-8"))
        return Scene(jour, zone_nom, lire_geometrie(brut / "vv.tif"), vue, mer, points, (vue.debut_s + vue.fin_s) / 2)

    def regarde(self, lat, lon, lignes, colonnes) -> np.ndarray:
        """Le radar regardait-il cet endroit ? Dans l'image, et en mer à plus de 200 m des côtes."""
        cadre = (lignes >= 0) & (lignes < self.geo.lignes) & (colonnes >= 0) & (colonnes < self.geo.colonnes)
        vu = np.zeros(lat.shape, bool)
        vu[cadre] = shapely.contains_xy(self.mer, lon[cadre], lat[cadre])
        return vu


@dataclass(frozen=True)
class Recherche:
    """Pour chaque navire silencieux : son départ, et où ses bateaux imaginaires seraient dessinés dans l'image."""

    departs: Etats
    heures: np.ndarray
    longueurs: np.ndarray
    lignes: np.ndarray
    colonnes: np.ndarray
    departs_l: np.ndarray
    departs_c: np.ndarray
    presence: np.ndarray  # part des bateaux imaginaires que le radar aurait pu voir
    pas: list[Etats]

    def choisir(self, lesquels) -> "Recherche":
        champs = {n: getattr(self, n)[lesquels] for n in vars(self) if n not in ("departs", "pas")}
        return replace(self, departs=self.departs.choisir(lesquels), pas=[p.choisir(lesquels) for p in self.pas], **champs)


def chercher(scene: Scene, departs: Etats, heures, longueurs, exemples: Exemples, terre, hasard) -> Recherche:
    fin, pas = simuler(departs, np.asarray(heures) * 3600, exemples, terre, hasard)
    lat, lon = vers_degres(fin.x, fin.y)
    lignes, colonnes = dans_l_image(fin, lat, lon, scene.geo, scene.vue)
    lat0, lon0 = vers_degres(departs.x, departs.y)
    departs_l, departs_c = scene.geo.vers_image(lon0, lat0)
    presence = scene.regarde(lat, lon, lignes, colonnes).mean(axis=1)
    return Recherche(
        departs, np.asarray(heures, float), np.asarray(longueurs, float), lignes, colonnes, departs_l, departs_c, presence, pas
    )


def comparer(r: Recherche, points: list[dict], reglages: Reglages) -> np.ndarray:
    """Une ligne par navire, une colonne par point, et « aucun » à la fin. Chaque ligne fait 100 %."""
    points_l, points_c = (np.array([p[n] for p in points], float) for n in ("ligne", "colonne"))
    tailles = np.array([p["longueur_m"] for p in points], float)
    poids = np.zeros((len(r.heures), len(points)))
    for i, heures in enumerate(r.heures):
        proche = densite(r.lignes[i], r.colonnes[i], points_l, points_c, r.departs_l[i], r.departs_c[i], heures, reglages)
        poids[i] = proche * poids_de_la_taille(tailles, r.longueurs[i], reglages)
    poids *= reglages.vus / reglages.inconnus_par_km2
    return partager(poids, 1 - reglages.vus * r.presence)
