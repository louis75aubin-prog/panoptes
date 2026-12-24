"""Cherche les navires dans une image radar avec un CFAR : c'est la détection de Panoptès.

L'idée : la mer est grise et granuleuse, un navire en métal brille. Pour chaque pixel, on
regarde la mer autour de lui et on garde le pixel seulement s'il est beaucoup plus brillant
qu'elle. Le seuil suit donc l'état de la mer, au lieu d'être le même partout.

    python -m panoptes.radar_detecter 2026-11-24
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import rasterio
import shapely
from rasterio.features import rasterize
from rasterio.transform import Affine
from rasterio.windows import Window
from scipy import ndimage

from panoptes import config, cotes
from panoptes.radar_geometrie import PIXEL_M, Geometrie, PriseDeVue, lire_geometrie, lire_prise_de_vue
from panoptes.radar_telecharger import POLARISATIONS, dossier_brut

# Autour de chaque pixel : un grand carré de mer, moins un petit carré de garde au milieu.
# Sans la garde, un long navire serait compté dans sa propre mer et relèverait le seuil.
RAYON_MER = 50  # 500 m
RAYON_GARDE = 20  # 200 m
PART_MER_MIN = 0.2  # trop près d'une côte, il ne reste pas assez de mer pour comparer

SEUIL = 7.0  # combien d'écarts-types au-dessus de la mer
SEUIL_BORD = 3.5  # une fois le navire trouvé, on suit ses bords avec un seuil plus bas
SEUIL_CENSURE = 4.0  # ces pixels trop brillants ne comptent pas dans la mer
PIXELS_MIN = 3
MARGE = RAYON_MER + 60  # les blocs se recouvrent, pour ne couper aucun navire en deux


# --- Le CFAR ---


def somme_carree(valeurs: np.ndarray, rayon: int) -> np.ndarray:
    """Pour chaque pixel, la somme des valeurs dans un carré centré sur lui."""
    cote = 2 * rayon + 1
    return ndimage.uniform_filter(valeurs, cote, mode="constant") * cote**2


def ecart_a_la_mer(amplitude: np.ndarray, mer: np.ndarray) -> np.ndarray:
    """De combien d'écarts-types chaque pixel dépasse-t-il la mer qui l'entoure ?

    Le calcul est fait deux fois. Au second tour, les pixels très brillants du premier
    sont retirés de la mer, pour qu'un navire ne cache pas son voisin.
    """
    amplitude = amplitude.astype(np.float64)
    propre = mer
    minimum = PART_MER_MIN * ((2 * RAYON_MER + 1) ** 2 - (2 * RAYON_GARDE + 1) ** 2)
    for _ in range(2):
        mesures = []
        for valeurs in (propre.astype(np.float64), amplitude * propre, amplitude**2 * propre):
            mesures.append(somme_carree(valeurs, RAYON_MER) - somme_carree(valeurs, RAYON_GARDE))
        nombre, somme, carres = mesures
        assez = nombre > minimum
        nombre = np.where(assez, nombre, 1)
        moyenne = somme / nombre
        ecart_type = np.sqrt(np.maximum(carres / nombre - moyenne**2, 1e-6))
        ecart = np.where(assez & mer, (amplitude - moyenne) / ecart_type, 0)
        propre = mer & (ecart < SEUIL_CENSURE)
    return ecart.astype(np.float32)


def combiner(ecarts: dict[str, np.ndarray]) -> np.ndarray:
    """Un vrai navire brille dans les deux polarisations ; le grain de la mer, rarement."""
    return sum(ecarts.values()) / np.sqrt(len(ecarts))


# --- Des pixels aux navires ---


def mesurer_forme(lignes: np.ndarray, colonnes: np.ndarray) -> tuple[float, float, float]:
    """Longueur et largeur en mètres, et direction en degrés dans l'image (0 = le long des lignes)."""
    points = np.column_stack([lignes, colonnes]).astype(float)
    points -= points.mean(0)
    _, vecteurs = np.linalg.eigh(np.cov(points.T) + np.eye(2) * 1e-9)
    etendues = np.ptp(points @ vecteurs, axis=0) + 1
    axe = vecteurs[:, 1]
    return etendues[1] * PIXEL_M, etendues[0] * PIXEL_M, float(np.degrees(np.arctan2(axe[1], axe[0])) % 180)


def regrouper(ecart: np.ndarray, seuil: float = SEUIL) -> list[dict]:
    """Réunit les pixels brillants qui se touchent : un groupe = un navire possible."""
    fort = ecart > seuil
    if not fort.any():
        return []
    bords = ecart > SEUIL_BORD
    # À 20 m près, deux morceaux brillants sont le même navire (l'avant et l'arrière).
    voisins = ndimage.binary_dilation(bords, iterations=1)
    numeros, nombre = ndimage.label(voisins, structure=np.ones((3, 3)))
    gardes = np.unique(numeros[fort])
    boites = ndimage.find_objects(numeros)
    groupes = []
    for numero in gardes:
        boite = boites[numero - 1]
        dedans = (numeros[boite] == numero) & bords[boite]
        lignes, colonnes = np.nonzero(dedans)
        if len(lignes) < PIXELS_MIN:
            continue
        poids = ecart[boite][dedans].astype(float)
        longueur, largeur, direction = mesurer_forme(lignes, colonnes)
        groupes.append(
            {
                "ligne": float(np.average(lignes, weights=poids)) + boite[0].start,
                "colonne": float(np.average(colonnes, weights=poids)) + boite[1].start,
                "ecart": float(poids.max()),
                "energie": float(poids.sum()),
                "pixels": len(lignes),
                "longueur_m": longueur,
                "largeur_m": largeur,
                "direction": direction,
            }
        )
    return groupes


def contraste(carre: np.ndarray, rayon: int = 5) -> float:
    """De combien le milieu d'un petit carré d'image dépasse-t-il la mer autour ?"""
    milieu = carre.shape[0] // 2
    y, x = np.mgrid[: carre.shape[0], : carre.shape[1]]
    loin = np.maximum(abs(y - milieu), abs(x - milieu))
    mer = carre[(loin > 15) & (loin <= 40) & (carre > 0)].astype(float)
    if len(mer) < 500:
        return float("nan")  # bord de l'image : on ne sait pas
    for _ in range(3):  # on retire les objets brillants voisins, qui ne sont pas de la mer
        mer = mer[mer < mer.mean() + 4 * mer.std()]
    return float((carre[loin <= rayon].max() - mer.mean()) / mer.std())


# --- L'image entière, bloc par bloc ---


def chercher_dans_un_bloc(chemins: dict[str, Path], mer_pixels, geo: Geometrie, bloc: tuple, seuil: float):
    """Renvoie les navires dont le centre est dans ce bloc, et la surface de mer regardée."""
    ligne, colonne, cote = bloc
    haut, gauche = max(ligne - MARGE, 0), max(colonne - MARGE, 0)
    bas, droite = min(ligne + cote + MARGE, geo.lignes), min(colonne + cote + MARGE, geo.colonnes)
    cadre = shapely.box(gauche, haut, droite, bas)
    visible = mer_pixels.intersection(cadre)
    if visible.is_empty:
        return [], 0
    mer = rasterize([visible], (bas - haut, droite - gauche), transform=Affine.translation(gauche, haut)) == 1

    ecarts = {}
    for nom, chemin in chemins.items():
        with rasterio.open(chemin) as image:
            amplitude = image.read(1, window=Window(gauche, haut, droite - gauche, bas - haut))
        mer &= amplitude > 0  # 0 = bord noir de l'image, sans mesure
        ecarts[nom] = amplitude
    ecarts = {nom: ecart_a_la_mer(amplitude, mer) for nom, amplitude in ecarts.items()}

    trouves = []
    for g in regrouper(combiner(ecarts), seuil):
        g["ligne"] += haut
        g["colonne"] += gauche
        if ligne <= g["ligne"] < ligne + cote and colonne <= g["colonne"] < colonne + cote:
            trouves.append(g)
    coeur = mer[ligne - haut : ligne - haut + cote, colonne - gauche : colonne - gauche + cote]
    return trouves, int(coeur.sum())


def detecter(chemins: dict[str, Path], vue: PriseDeVue, mer, reglage: dict, seuil: float = SEUIL) -> tuple[list[dict], float]:
    """Toutes les détections de l'image, et la surface de mer regardée en km²."""
    geo = lire_geometrie(next(iter(chemins.values())))

    def en_pixels(points):
        lignes, colonnes = geo.vers_image(points[:, 0], points[:, 1])
        return np.column_stack([colonnes, lignes])

    mer_pixels = shapely.make_valid(shapely.transform(mer, en_pixels))
    shapely.prepare(mer_pixels)
    cote = reglage["radar_bloc_pixels"]
    blocs = [(i, j, cote) for i in range(0, geo.lignes, cote) for j in range(0, geo.colonnes, cote)]
    with ThreadPoolExecutor(reglage["radar_blocs_en_parallele"]) as equipe:
        resultats = list(equipe.map(lambda b: chercher_dans_un_bloc(chemins, mer_pixels, geo, b, seuil), blocs))

    trouves = [g for groupe, _ in resultats for g in groupe]
    if trouves:
        lignes, colonnes = (np.array([g[n] for g in trouves]) for n in ("ligne", "colonne"))
        lon, lat = geo.vers_terre(lignes, colonnes - vue.decalage_colonnes(colonnes))
        for g, x, y in zip(trouves, lon, lat):
            g["lon"], g["lat"] = float(x), float(y)
    return trouves, sum(pixels for _, pixels in resultats) * PIXEL_M**2 / 1e6


def executer(jour: date, zone_nom: str, reglage_nom: str) -> Path:
    brut = dossier_brut(jour, zone_nom)
    chemins = {p: brut / f"{p}.tif" for p in POLARISATIONS}
    hauteur = config.lire_fichier_zone(zone_nom)["radar"]["hauteur_mer_m"]
    vue = lire_prise_de_vue(brut / "geometrie.xml", hauteur)
    trouves, surface = detecter(chemins, vue, cotes.mer(zone_nom), config.lire_reglage(reglage_nom))
    sortie = config.DONNEES / "propre" / "radar" / jour.isoformat() / zone_nom
    sortie.mkdir(parents=True, exist_ok=True)
    contenu = {"mer_regardee_km2": round(surface), "seuil": SEUIL, "detections": trouves}
    (sortie / "detections.json").write_text(json.dumps(contenu), "utf-8")
    print(f"{len(trouves):,} points brillants sur {surface:,.0f} km² de mer")
    return sortie


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Cherche les navires dans une image radar (CFAR)")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("--zone", default="danemark")
    lecteur.add_argument("--reglage", default="leger", choices=["leger", "complet"])
    options = lecteur.parse_args()
    print("Terminé :", executer(options.jour, options.zone, options.reglage))
