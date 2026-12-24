"""Télécharge ce qu'il faut pour détecter des navires : une image radar et l'AIS du même jour.

L'image vient du satellite Sentinel-1 (programme européen Copernicus). Microsoft Planetary
Computer en garde une copie gratuite, sans compte : il suffit de demander un laissez-passer
d'une heure. L'AIS vient de l'autorité maritime danoise.

    python -m panoptes.radar_telecharger 2026-11-24
"""

import argparse
import json
import threading
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window

from panoptes import config
from panoptes.cables_telecharger import OVERPASS
from panoptes.outils import lire_json, taille_distante, telecharger_gros, telecharger_json
from panoptes.radar_geometrie import lire_geometrie

PLANETARY = "https://planetarycomputer.microsoft.com/api"
AIS = "https://s3.eu-central-1.amazonaws.com/aisdata.ais.dk/aisdk-{}.zip"
POLARISATIONS = ("vv", "vh")

# OpenStreetMap : le trait de côte, et tout ce qui peut briller au radar comme un navire.
# Plusieurs petites demandes : une seule grosse fait tomber le serveur.
CADRE_OSM = "[out:json][timeout:120][bbox:{z.lat_min},{z.lon_min},{z.lat_max},{z.lon_max}];"
DEMANDES_OSM = {
    "cotes": 'way["natural"="coastline"];out geom;',
    "eoliennes": 'node["power"="generator"]["generator:source"="wind"];out tags geom;',
    "balises": 'node["seamark:type"~"^(beacon_|light_|buoy_|platform|pile|landmark)"];out tags geom;',
    "ouvrages": 'nwr["man_made"~"^(offshore_platform|lighthouse|bridge|breakwater|pier|groyne)$"];out tags geom;',
    "ponts_routes": 'way["bridge"]["highway"~"^(motorway|trunk|primary|secondary|tertiary)$"];out tags geom;',
    "ponts_rails": 'way["bridge"]["railway"="rail"];out tags geom;',
    "routes": 'way["highway"~"^(motorway|trunk)$"];out geom;',
    "rails": 'way["railway"="rail"][!"service"];out geom;',
}
ESSAIS = 4

CARREAU = 1024
RAYON_CARRE = 60  # un carré de 121 pixels, donc 1,2 km de côté


def dossier_brut(jour: date, zone_nom: str) -> Path:
    return config.DONNEES / "brut" / "radar" / jour.isoformat() / zone_nom


def fichier_ais(jour: date) -> Path:
    """L'AIS d'une journée couvre toutes les eaux danoises : un seul fichier sert à plusieurs zones."""
    return config.DONNEES / "brut" / "ais" / f"aisdk-{jour.isoformat()}.zip"


def lire_image(jour: date, zone_nom: str) -> dict:
    for image in config.lire_fichier_zone(zone_nom).get("images", []):
        if image["jour"] == jour:
            return image
    raise SystemExit(f"Aucune image radar prévue le {jour} dans zones/{zone_nom}.toml.")


def telecharger_cotes(zone_nom: str) -> None:
    dossier = config.DONNEES / "brut" / "cotes" / zone_nom
    dossier.mkdir(parents=True, exist_ok=True)
    cadre = CADRE_OSM.format(z=config.lire_zone(zone_nom))

    def demander(nom: str) -> None:
        for essai in range(1, ESSAIS + 1):
            try:
                return telecharger_json(OVERPASS, dossier / f"{nom}.json", {"data": cadre + DEMANDES_OSM[nom]})
            except urllib.error.HTTPError as erreur:  # serveur gratuit, souvent surchargé
                if erreur.code < 429 or essai == ESSAIS:
                    raise
                time.sleep(10 * essai)

    manquants = [nom for nom in DEMANDES_OSM if not (dossier / f"{nom}.json").exists()]
    with ThreadPoolExecutor(2) as equipe:  # le serveur n'accepte que deux demandes à la fois
        list(equipe.map(demander, manquants))


def telecharger_carres(nom: str, lon: np.ndarray, lat: np.ndarray, destination: Path) -> np.ndarray:
    """Lit à distance un petit carré autour de chaque point, sans télécharger toute l'image.

    L'image est rangée en carreaux de 1024 pixels : chaque carreau utile est lu une seule fois.
    """
    if destination.exists():
        garde = np.load(destination)
        if np.array_equal(garde["lon"], lon) and np.array_equal(garde["lat"], lat):
            return garde["carres"]
    fiche = lire_json(f"{PLANETARY}/stac/v1/collections/sentinel-1-grd/items/{nom}")
    laissez_passer = lire_json(f"{PLANETARY}/sas/v1/token/sentinel-1-grd")["token"]
    adresse = f"/vsicurl/{fiche['assets']['vv']['href']}?{laissez_passer}"
    reseau = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": 3, "GDAL_HTTP_TIMEOUT": 60}
    with rasterio.Env(**reseau):
        geo = lire_geometrie(adresse)
    lignes, colonnes = (np.rint(x).astype(int) for x in geo.vers_image(lon, lat))
    voisins = [(dy, dx) for dy in (-RAYON_CARRE, RAYON_CARRE) for dx in (-RAYON_CARRE, RAYON_CARRE)]
    carreaux = sorted(
        {
            (y // CARREAU, x // CARREAU)
            for dy, dx in voisins
            for y, x in zip(lignes + dy, colonnes + dx)
            if 0 <= y < geo.lignes and 0 <= x < geo.colonnes
        }
    )
    carres = np.zeros((len(lon), 2 * RAYON_CARRE + 1, 2 * RAYON_CARRE + 1), np.uint16)
    fil = threading.local()

    def lire(carreau: tuple) -> None:
        with rasterio.Env(**reseau):
            if not hasattr(fil, "image"):
                fil.image = rasterio.open(adresse)
            haut, gauche = carreau[0] * CARREAU, carreau[1] * CARREAU
            morceau = fil.image.read(1, window=Window(gauche, haut, CARREAU, CARREAU))
        for carre, ligne, colonne in zip(carres, lignes - RAYON_CARRE - haut, colonnes - RAYON_CARRE - gauche):
            h, b = max(ligne, 0), min(ligne + carre.shape[0], morceau.shape[0])
            g, d = max(colonne, 0), min(colonne + carre.shape[1], morceau.shape[1])
            if h < b and g < d:
                carre[h - ligne : b - ligne, g - colonne : d - colonne] = morceau[h:b, g:d]

    print(f"  {nom[17:25]} : {len(carreaux)} carreaux à lire", flush=True)
    with ThreadPoolExecutor(6) as equipe:
        list(equipe.map(lire, carreaux))
    np.savez_compressed(destination, carres=carres, lon=lon, lat=lat)
    return carres


def telecharger(jour: date, zone_nom: str, accord: bool = False) -> Path:
    config.verifier_jour_passe(jour)
    nom = lire_image(jour, zone_nom)["nom"]
    fiche_image = lire_json(f"{PLANETARY}/stac/v1/collections/sentinel-1-grd/items/{nom}")
    laissez_passer = lire_json(f"{PLANETARY}/sas/v1/token/sentinel-1-grd")["token"]

    dossier = dossier_brut(jour, zone_nom)
    adresses = {
        dossier / f"{p}.tif": f"{fiche_image['assets'][p]['href']}?{laissez_passer}" for p in POLARISATIONS
    }
    image = fiche_image["assets"]["vv"]["href"].rsplit("/measurement", 1)[0]
    adresses[dossier / "geometrie.xml"] = f"{image}/annotation/iw-vv.xml?{laissez_passer}"
    adresses[fichier_ais(jour)] = AIS.format(jour.isoformat())
    a_faire = []
    for destination, adresse in adresses.items():
        taille = taille_distante(adresse)
        if not (destination.exists() and destination.stat().st_size == taille):
            a_faire.append((adresse, destination, taille))

    total = sum(taille for _, _, taille in a_faire)
    config.verifier_place(total, accord)
    print(f"{len(a_faire)} fichiers à télécharger, {total / 1e6:.0f} Mo", flush=True)
    for chemin in adresses:
        chemin.parent.mkdir(parents=True, exist_ok=True)
    for adresse, destination, taille in a_faire:
        telecharger_gros(adresse, destination, taille)
    telecharger_cotes(zone_nom)

    fiche = {
        "jour": jour.isoformat(),
        "telecharge_le": date.today().isoformat(),
        "radar": {
            "source": "Copernicus Sentinel-1, copie de Microsoft Planetary Computer",
            "adresse": f"{PLANETARY}/stac/v1/collections/sentinel-1-grd/items/{nom}",
            "licence": "Données Copernicus Sentinel, accès libre - "
            "https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice",
            "mention": f"Contains modified Copernicus Sentinel data {jour.year}",
            "image": nom,
            "debut": fiche_image["properties"]["start_datetime"],
            "fin": fiche_image["properties"]["end_datetime"],
            "orbite": fiche_image["properties"]["sat:orbit_state"],
        },
        "ais": {
            "source": "Autorité maritime danoise",
            "adresse": "http://aisdata.ais.dk/",
            "licence": "Données ouvertes, sans licence nommée - "
            "https://www.dma.dk/safety-at-sea/navigational-information/ais-data/ais-data-management-policy",
            "condition": "ne jamais les combiner d'une façon qui permettrait d'identifier des personnes",
        },
    }
    (dossier / "source.json").write_text(json.dumps(fiche, indent=2, ensure_ascii=False), "utf-8")
    return dossier


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Télécharge une image radar et l'AIS du même jour")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("--zone", default="danemark")
    lecteur.add_argument("--accord", action="store_true", help="autorise plus de 2 Go")
    options = lecteur.parse_args()
    print("Terminé :", telecharger(options.jour, options.zone, options.accord))
