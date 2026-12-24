"""Relie l'image radar au monde réel : où, à quelle heure, et avec quel décalage.

Chaque ligne de l'image est prise à un instant différent. Et le radar place mal ce qui
bouge : il croit que tout est immobile. Un navire qui s'éloigne ou s'approche du satellite
apparaît donc à côté de sa vraie position, parfois de plusieurs centaines de mètres.

Deuxième piège : l'image est calée sur l'altitude zéro du GPS. La vraie mer n'est pas à
cette altitude (au Danemark, elle est 37 m plus haut), ce qui décale tout vers le satellite.
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import GCPTransformer

PIXEL_M = 10  # un pixel de l'image fait 10 m sur 10 m
LUMIERE_M_S = 299_792_458
SATELLITE_M_S = 7_590  # vitesse de Sentinel-1 sur son orbite
ONDE_M = LUMIERE_M_S / 5.405e9  # longueur d'onde du radar : 5,5 cm


@dataclass(frozen=True)
class Geometrie:
    """Passe d'un pixel (ligne, colonne) à une longitude et une latitude, et inversement."""

    transformeur: GCPTransformer
    lignes: int
    colonnes: int

    def vers_terre(self, lignes, colonnes) -> tuple[np.ndarray, np.ndarray]:
        lon, lat = self.transformeur.xy(np.asarray(lignes, float), np.asarray(colonnes, float), offset="ul")
        return np.asarray(lon), np.asarray(lat)

    def vers_image(self, lon, lat) -> tuple[np.ndarray, np.ndarray]:
        lignes, colonnes = self.transformeur.rowcol(
            np.asarray(lon, float), np.asarray(lat, float), op=lambda valeurs: valeurs
        )
        return np.asarray(lignes, float), np.asarray(colonnes, float)


def lire_geometrie(chemin: Path) -> Geometrie:
    with rasterio.open(chemin) as image:
        points, _ = image.gcps
        return Geometrie(GCPTransformer(points, tps=True), image.height, image.width)


@dataclass(frozen=True)
class PriseDeVue:
    """L'heure de chaque ligne, et la position du satellite par rapport à chaque colonne."""

    debut_s: float  # secondes depuis minuit
    fin_s: float
    derniere_ligne: int
    colonnes: np.ndarray
    distances_m: np.ndarray  # du satellite à la mer
    incidences: np.ndarray  # angle entre le rayon radar et la verticale, en degrés
    hauteur_mer_m: float  # hauteur de la mer au-dessus de l'altitude zéro du GPS
    bandes: tuple  # (dernière colonne, impulsions par seconde) des 3 bandes de l'image

    def heure(self, ligne):
        return self.debut_s + np.asarray(ligne) / self.derniere_ligne * (self.fin_s - self.debut_s)

    def decalage_lignes(self, colonne, vitesse_m_s):
        """De combien de lignes l'image d'un navire est-elle décalée ?

        vitesse_m_s : vitesse du navire vers la droite de l'image, donc en s'éloignant du
        satellite. Plus il s'éloigne vite, plus son image recule (effet Doppler).
        """
        distance = np.interp(colonne, self.colonnes, self.distances_m)
        incidence = np.radians(np.interp(colonne, self.colonnes, self.incidences))
        return -distance / SATELLITE_M_S * vitesse_m_s * np.sin(incidence) / PIXEL_M

    def decalage_colonnes(self, colonne):
        """De combien de colonnes toute l'image est-elle décalée, à cause de la hauteur de la mer ?"""
        incidence = np.radians(np.interp(colonne, self.colonnes, self.incidences))
        return -self.hauteur_mer_m / np.tan(incidence) / PIXEL_M

    def distance_fantome(self, colonne: float) -> int:
        """À combien de lignes d'un objet très brillant apparaît son écho fantôme ?

        Le radar envoie ses impulsions une par une. Entre deux impulsions il ne voit rien,
        et recopie donc les objets très brillants un peu plus loin, toujours à la même distance.
        """
        impulsions = next((n for derniere, n in self.bandes if colonne <= derniere), self.bandes[-1][1])
        distance = float(np.interp(colonne, self.colonnes, self.distances_m))
        return round(impulsions * ONDE_M * distance / (2 * SATELLITE_M_S) / PIXEL_M)


def secondes_du_jour(texte: str) -> float:
    heure = datetime.fromisoformat(texte)
    return heure.hour * 3600 + heure.minute * 60 + heure.second + heure.microsecond / 1e6


def lire_prise_de_vue(chemin: Path, hauteur_mer_m: float) -> PriseDeVue:
    racine = ET.parse(chemin).getroot()
    points = racine.findall(".//geolocationGridPoint")
    impulsions = {b.findtext("swath"): float(b.findtext("prf")) for b in racine.findall(".//downlinkInformation")}
    bandes = [
        (max(int(x.findtext("lastRangeSample")) for x in b.findall(".//swathBounds")), impulsions[b.findtext("swath")])
        for b in racine.findall(".//swathMerge")
    ]
    heures = [secondes_du_jour(p.findtext("azimuthTime")) for p in points]
    lignes = [int(p.findtext("line")) for p in points]
    milieu = sorted(set(lignes))[len(set(lignes)) // 2]
    rang = [p for p, ligne in zip(points, lignes) if ligne == milieu]
    return PriseDeVue(
        debut_s=min(heures),
        fin_s=max(heures),
        derniere_ligne=max(lignes),
        colonnes=np.array([int(p.findtext("pixel")) for p in rang]),
        distances_m=np.array([float(p.findtext("slantRangeTime")) for p in rang]) * LUMIERE_M_S / 2,
        incidences=np.array([float(p.findtext("incidenceAngle")) for p in rang]),
        hauteur_mer_m=hauteur_mer_m,
        bandes=tuple(sorted(bandes)),
    )
