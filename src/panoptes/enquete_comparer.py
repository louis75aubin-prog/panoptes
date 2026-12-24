"""Quel point brillant est le navire dont le signal s'est interrompu ? Une probabilité pour chacun, et pour « aucun ».

Trois indices pour chaque couple (navire, point) :
1. la position : les bateaux imaginaires sont-ils nombreux à cet endroit, à l'heure de l'image ?
2. la taille : la tache du radar a-t-elle la bonne longueur ?
3. la concurrence : un autre navire silencieux irait-il mieux à ce point ? Un point ne sert qu'une fois.
"""

from dataclasses import dataclass

import numpy as np

from panoptes.cotes import METRES_PAR_DEGRE
from panoptes.enquete_simuler import Etats, etirement
from panoptes.radar_geometrie import PIXEL_M

TOURS = 200  # la négociation entre navires se stabilise bien avant


@dataclass(frozen=True)
class Reglages:
    """Appris sur la journée du 24 novembre 2026, jamais sur les images qui servent à vérifier."""

    flou_km: float = 0.8  # chaque bateau imaginaire compte pour une petite tache, pas pour un point
    flou_km_par_heure: float = 0.4
    surprise: float = 0.1  # part laissée à l'imprévu : le navire a fait autre chose que tous les exemples
    vitesse_surprise_kmh: float = 25.0
    vus: float = 0.8  # part des navires présents que le radar voit et que le tri garde
    inconnus_par_km2: float = 8.6 / 10_000  # points brillants qui ne viennent d'aucun navire silencieux connu
    longueur_base: float = 3.01  # au radar, un navire paraît long de exp(3,01) x longueur^0,59 : 135 m pour 25 m
    longueur_puissance: float = 0.59
    ecart_longueur: float = 0.40
    longueur_inconnus: float = 4.59  # logarithme de la longueur au radar d'un point quelconque
    ecart_longueur_inconnus: float = 0.71


def cloche(ecart, largeur) -> np.ndarray:
    """La courbe en cloche : maximale quand l'écart est nul."""
    return np.exp(-0.5 * (ecart / largeur) ** 2) / (largeur * np.sqrt(2 * np.pi))


def dans_l_image(fin: Etats, lat, lon, geo, vue) -> tuple[np.ndarray, np.ndarray]:
    """Ligne et colonne où le radar dessinerait chaque bateau imaginaire, décalage Doppler compris."""
    forme = fin.x.shape
    lignes, colonnes = (v.reshape(forme) for v in geo.vers_image(lon.ravel(), lat.ravel()))
    # Vitesse vers la droite de l'image : on regarde où serait le bateau une seconde plus tard.
    v_nord = fin.vy / 3.6
    v_est = fin.vx / 3.6 / etirement(fin.y)
    lon_apres = lon + v_est / (METRES_PAR_DEGRE * np.cos(np.radians(lat)))
    lat_apres = lat + v_nord / METRES_PAR_DEGRE
    _, colonnes_apres = geo.vers_image(lon_apres.ravel(), lat_apres.ravel())
    vers_la_droite = (colonnes_apres.reshape(forme) - colonnes) * PIXEL_M
    return lignes + vue.decalage_lignes(colonnes, vers_la_droite), colonnes + vue.decalage_colonnes(colonnes)


def densite(nuage_l, nuage_c, points_l, points_c, depart_l, depart_c, heures: float, r: Reglages) -> np.ndarray:
    """Pour chaque point brillant : la part du nuage par km² à cet endroit. Tout est en pixels de l'image."""
    km = PIXEL_M / 1000
    flou = r.flou_km + r.flou_km_par_heure * heures
    d2 = ((points_l[:, None] - nuage_l[None]) ** 2 + (points_c[:, None] - nuage_c[None]) ** 2) * km**2
    nuage = np.exp(-d2 / (2 * flou**2)).mean(axis=1) / (2 * np.pi * flou**2)
    large = r.vitesse_surprise_kmh * heures / 2 + flou
    loin2 = ((points_l - depart_l) ** 2 + (points_c - depart_c) ** 2) * km**2
    imprevu = np.exp(-loin2 / (2 * large**2)) / (2 * np.pi * large**2)
    return (1 - r.surprise) * nuage + r.surprise * imprevu


def longueur_attendue(longueur_ais: float, r: Reglages) -> float:
    """La longueur que le radar donne d'habitude à un navire de cette taille, en mètres. Il exagère toujours."""
    return float(np.exp(r.longueur_base) * longueur_ais**r.longueur_puissance)


def poids_de_la_taille(longueur_radar: np.ndarray, longueur_ais: float, r: Reglages) -> np.ndarray:
    """Au-dessus de 1 : cette longueur va mieux à ce navire qu'à un point pris au hasard."""
    mesure = np.log(np.maximum(longueur_radar, 1))
    du_navire = cloche(mesure - np.log(longueur_attendue(longueur_ais, r)), r.ecart_longueur)
    quelconque = cloche(mesure - r.longueur_inconnus, r.ecart_longueur_inconnus)
    return np.clip(du_navire / quelconque, 0.02, 50)  # la taille seule ne doit jamais décider


def partager(poids: np.ndarray, poids_aucun: np.ndarray) -> np.ndarray:
    """Transforme les poids en probabilités, sachant qu'un point ne peut servir qu'à un seul navire.

    poids : une ligne par navire, une colonne par point. Renvoie une colonne de plus à la fin : « aucun ».
    C'est une négociation. Chaque navire dit à chaque point à quel point il le veut. Si un autre navire
    veut davantage ce point, il devient moins disponible pour lui, et on recommence jusqu'à l'accord.
    """
    libre = np.ones_like(poids)
    for _ in range(TOURS):
        offres = poids * libre
        demande = poids / (poids_aucun[:, None] + offres.sum(axis=1, keepdims=True) - offres)
        nouveau = 1 / (1 + demande.sum(axis=0, keepdims=True) - demande)
        if np.allclose(nouveau, libre, atol=1e-6):
            break
        libre = nouveau
    tout = np.column_stack([poids * libre, poids_aucun])
    return tout / tout.sum(axis=1, keepdims=True)


def ligne_droite(depart_l, depart_c, v_l, v_c, heures, points_l, points_c, limite_km: float) -> int:
    """La méthode simple : prolonger en ligne droite et prendre le point le plus proche. -1 veut dire « aucun »."""
    if not len(points_l):
        return -1
    ecarts = np.hypot(points_l - depart_l - v_l * heures, points_c - depart_c - v_c * heures) * PIXEL_M / 1000
    return int(ecarts.argmin()) if ecarts.min() <= limite_km else -1
