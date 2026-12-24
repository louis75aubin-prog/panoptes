"""Refait les tests du moteur 1 près de Los Angeles, sans changer le moteur ni un seul réglage.

Le moteur a été écrit pour le Danemark. Seules deux choses dépendent du lieu, et elles sont ici : le cadre où l'on suit
les navires, et l'AIS américain, recopié avec les colonnes de l'AIS danois. Tout est rangé dans data/amerique/. Le
moteur ne peut donc pas copier un trajet danois, et les résultats danois ne bougent pas.

    python -m panoptes.amerique telecharger    l'image, l'AIS de quatre jours et les côtes
    python -m panoptes.amerique preparer       cherche les navires dans l'image et résume l'AIS
    python -m panoptes.amerique tester         une seule fois : refuse de recommencer
"""

import argparse
import json
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as calcul
import pyarrow.csv as pc
import rasterio
import shapely
from rasterio.windows import Window

from panoptes import config, cotes, enquete_simuler, enquete_valider, radar_associer, radar_detecter, traces
from panoptes.ais_nettoyer import BLOC_OCTETS, COLONNES
from panoptes.enquete_comparer import Reglages
from panoptes.outils import lire_json, taille_distante, telecharger_gros
from panoptes.radar_geometrie import lire_geometrie
from panoptes.radar_telecharger import CARREAU, PLANETARY, POLARISATIONS, dossier_brut, fichier_ais, lire_image, telecharger_cotes

ZONE = "los_angeles"
DOSSIER = config.DONNEES / "amerique"
AIS = "https://noaaocm.blob.core.windows.net/ais/csv2/csv{0:%Y}/ais-{0:%Y-%m-%d}.csv.zst"
RESEAU = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": 3, "GDAL_HTTP_TIMEOUT": 60}
# Loin de la mer, l'image ne sert à rien. On garde 7 km de terre : un objet brillant à terre peut avoir un écho en mer.
MARGE_PIXELS = 700

COLONNES_AMERICAINES = {
    "mmsi": pa.int64(),
    "base_date_time": pa.string(),
    "longitude": pa.float64(),
    "latitude": pa.float64(),
    "sog": pa.float32(),
    "cog": pa.float32(),
    "heading": pa.float32(),
    "vessel_type": pa.int32(),
    "length": pa.float32(),
    "width": pa.float32(),
    "transceiver": pa.string(),
}
# Le même code partout dans le monde. L'AIS danois l'écrit en toutes lettres, l'AIS américain garde le nombre.
TYPES = {30: "Fishing", 36: "Sailing", 37: "Pleasure"}
DIZAINES = {4: "HSC", 6: "Passenger", 7: "Cargo", 8: "Tanker"}


def s_installer() -> None:
    """Montre au moteur un autre dossier et un autre cadre. Rien d'autre ne change."""
    config.DONNEES = DOSSIER
    traces.ZONE = config.Zone("eaux de Los Angeles", **config.lire_fichier_zone(ZONE)["trajets"])
    enquete_simuler.LAT_MILIEU = (traces.ZONE.lat_min + traces.ZONE.lat_max) / 2


def jour_de_l_image() -> date:
    return config.lire_fichier_zone(ZONE)["images"][0]["jour"]


def jours_ais() -> list[date]:
    return [jour_de_l_image(), *config.lire_fichier_zone(ZONE)["exemples"]["jours"]]


# --- L'AIS américain, avec les colonnes de l'AIS danois ---


def fichier_national(jour: date) -> Path:
    return DOSSIER / "brut" / "ais" / f"ais-{jour.isoformat()}.csv.zst"


def nom_du_type(code: int | None) -> str:
    if not code:
        return "Undefined"
    return TYPES.get(code) or DIZAINES.get(code // 10, "Other")


def comme_au_danemark(bloc: pa.Table) -> pa.Table:
    """Les mêmes messages, avec les noms de colonnes et les mots de l'AIS danois."""
    temps = bloc["base_date_time"]
    morceau = lambda debut, fin: calcul.utf8_slice_codeunits(temps, debut, fin)
    codes = bloc["vessel_type"].combine_chunks().dictionary_encode()
    mots = pa.array([nom_du_type(c) for c in codes.dictionary.to_pylist()], pa.string())
    vide = pa.nulls(bloc.num_rows, pa.float32())
    colonnes = {
        "# Timestamp": calcul.binary_join_element_wise(morceau(8, 10), morceau(5, 7), morceau(0, 4), "/"),
        "Type of mobile": calcul.binary_join_element_wise("Class", bloc["transceiver"], " "),
        "MMSI": bloc["mmsi"],
        "Latitude": bloc["latitude"],
        "Longitude": bloc["longitude"],
        "SOG": bloc["sog"],
        "COG": bloc["cog"],
        "Heading": bloc["heading"],
        "Ship type": mots.take(codes.indices).fill_null("Undefined"),
        "Width": bloc["width"],
        "Length": bloc["length"],
        **{n: vide for n in "ABCD"},  # la place de l'antenne n'est pas publiée
    }
    colonnes["# Timestamp"] = calcul.binary_join_element_wise(colonnes["# Timestamp"], morceau(11, 19), " ")
    return pa.table({n: colonnes[n] for n in COLONNES}).cast(pa.schema(list(COLONNES.items())))


def lire_national(chemin: Path, zone: config.Zone):
    """Les messages de la zone, morceau par morceau : le fichier contient tous les États-Unis."""
    with pa.CompressedInputStream(pa.OSFile(str(chemin)), "zstd") as flux:
        lecteur = pc.open_csv(
            flux,
            read_options=pc.ReadOptions(block_size=BLOC_OCTETS),
            convert_options=pc.ConvertOptions(include_columns=list(COLONNES_AMERICAINES), column_types=COLONNES_AMERICAINES),
        )
        for bloc in lecteur:
            table = pa.Table.from_batches([bloc])
            garder = calcul.and_(
                calcul.and_(calcul.greater_equal(table["latitude"], zone.lat_min), calcul.less_equal(table["latitude"], zone.lat_max)),
                calcul.and_(calcul.greater_equal(table["longitude"], zone.lon_min), calcul.less_equal(table["longitude"], zone.lon_max)),
            )
            table = table.filter(garder)
            if table.num_rows:
                yield comme_au_danemark(table)


def convertir(jour: date) -> Path:
    """Écrit l'archive que le moteur sait lire. Le numéro du navire y reste : elle ne quitte pas l'ordinateur."""
    sortie = fichier_ais(jour)
    if sortie.exists():
        return sortie
    provisoire = sortie.with_suffix(".part")
    with zipfile.ZipFile(provisoire, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        with z.open(f"aisdk-{jour.isoformat()}.csv", "w", force_zip64=True) as flux:
            with pc.CSVWriter(flux, pa.schema(list(COLONNES.items()))) as ecrivain:
                for bloc in lire_national(fichier_national(jour), traces.ZONE):
                    ecrivain.write_table(bloc)
    provisoire.rename(sortie)
    return sortie


# --- L'image, sans l'intérieur des terres ---


def carreaux_utiles(mer, geo) -> list[tuple[int, int]]:
    """Les carreaux de l'image à moins de 7 km de la mer. Les autres ne contiennent que de la terre."""

    def en_pixels(points):
        lignes, colonnes = geo.vers_image(points[:, 0], points[:, 1])
        return np.column_stack([colonnes, lignes])

    mer_pixels = shapely.make_valid(shapely.transform(mer, en_pixels))
    shapely.prepare(mer_pixels)
    return [
        (i, j)
        for i in range(0, geo.lignes, CARREAU)
        for j in range(0, geo.colonnes, CARREAU)
        if mer_pixels.intersects(shapely.box(j - MARGE_PIXELS, i - MARGE_PIXELS, j + CARREAU + MARGE_PIXELS, i + CARREAU + MARGE_PIXELS))
    ]


def taille_des_carreaux(adresse: str, carreaux: list[tuple[int, int]]) -> int:
    with rasterio.Env(**RESEAU), rasterio.open(adresse) as image:
        tailles = [image.get_tag_item(f"BLOCK_SIZE_{j // CARREAU}_{i // CARREAU}", "TIFF", bidx=1) for i, j in carreaux]
    return sum(int(t) for t in tailles if t)


def copier_les_carreaux(adresse: str, destination: Path, carreaux: list[tuple[int, int]]) -> None:
    """Une image de la même taille, où l'intérieur des terres vaut 0 : « pas de mesure »."""
    provisoire = destination.with_suffix(".part.tif")
    fil, verrou = threading.local(), threading.Lock()
    with rasterio.Env(**RESEAU):
        with rasterio.open(adresse) as source:
            points, repere = source.gcps
            profil = {"driver": "GTiff", "height": source.height, "width": source.width, "count": 1, "dtype": source.dtypes[0]}
        profil |= {"tiled": True, "blockxsize": CARREAU, "blockysize": CARREAU, "compress": "zstd", "SPARSE_OK": True, "BIGTIFF": "YES"}
        with rasterio.open(provisoire, "w", **profil) as sortie:
            sortie.gcps = (points, repere)

            def copier(carreau: tuple[int, int]) -> None:
                with rasterio.Env(**RESEAU):
                    if not hasattr(fil, "image"):
                        fil.image = rasterio.open(adresse)
                    i, j = carreau
                    cadre = Window(j, i, min(CARREAU, fil.image.width - j), min(CARREAU, fil.image.height - i))
                    morceau = fil.image.read(1, window=cadre)
                with verrou:
                    sortie.write(morceau, 1, window=cadre)

            with ThreadPoolExecutor(6) as equipe:
                list(equipe.map(copier, carreaux))
    provisoire.rename(destination)
    print(f"  {destination.name} : {len(carreaux)} carreaux", flush=True)


# --- Les trois étapes ---


def adresses_de_l_image(nom: str) -> tuple[dict, dict[str, str]]:
    fiche = lire_json(f"{PLANETARY}/stac/v1/collections/sentinel-1-grd/items/{nom}")
    laissez_passer = lire_json(f"{PLANETARY}/sas/v1/token/sentinel-1-grd")["token"]
    adresses = {p: f"{fiche['assets'][p]['href']}?{laissez_passer}" for p in POLARISATIONS}
    racine = fiche["assets"]["vv"]["href"].rsplit("/measurement", 1)[0]
    return fiche, adresses | {"geometrie": f"{racine}/annotation/iw-vv.xml?{laissez_passer}"}


def telecharger(accord: bool = False) -> None:
    jour = jour_de_l_image()
    config.verifier_jour_passe(max(jours_ais()))
    donnees = config.DONNEES
    s_installer()
    telecharger_cotes(ZONE)  # quelques mégaoctets : il faut connaître la mer pour choisir les carreaux
    fiche, adresses = adresses_de_l_image(lire_image(jour, ZONE)["nom"])
    brut = dossier_brut(jour, ZONE)
    distantes = {p: f"/vsicurl/{adresses[p]}" for p in POLARISATIONS if not (brut / f"{p}.tif").exists()}
    with rasterio.Env(**RESEAU):
        carreaux = carreaux_utiles(cotes.mer(ZONE), lire_geometrie(f"/vsicurl/{adresses['vv']}"))
    ais = {j: AIS.format(j) for j in jours_ais() if not fichier_national(j).exists()}
    tailles = {j: taille_distante(a) for j, a in ais.items()}
    image = sum(taille_des_carreaux(a, carreaux) for a in distantes.values())
    print(f"Image : {image / 1e6:.0f} Mo ({len(carreaux)} carreaux). AIS : {sum(tailles.values()) / 1e6:.0f} Mo.", flush=True)
    config.DONNEES = donnees  # la limite de 150 Go compte tout le projet
    config.verifier_place(image + sum(tailles.values()), accord)
    s_installer()

    brut.mkdir(parents=True, exist_ok=True)
    fichier_ais(jour).parent.mkdir(parents=True, exist_ok=True)
    if not (brut / "geometrie.xml").exists():
        telecharger_gros(adresses["geometrie"], brut / "geometrie.xml", taille_distante(adresses["geometrie"]))
    for j, adresse in ais.items():
        telecharger_gros(adresse, fichier_national(j), tailles[j])
    for p, adresse in distantes.items():
        copier_les_carreaux(adresse, brut / f"{p}.tif", carreaux)
    (brut / "source.json").write_text(json.dumps(source(jour, fiche), indent=2, ensure_ascii=False), "utf-8")


def source(jour: date, fiche: dict) -> dict:
    return {
        "jour": jour.isoformat(),
        "telecharge_le": date.today().isoformat(),
        "radar": {
            "source": "Copernicus Sentinel-1, copie de Microsoft Planetary Computer",
            "adresse": f"{PLANETARY}/stac/v1/collections/sentinel-1-grd/items/{fiche['id']}",
            "licence": "Données Copernicus Sentinel, accès libre - "
            "https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice",
            "mention": f"Contains modified Copernicus Sentinel data {jour.year}",
            "image": fiche["id"],
            "debut": fiche["properties"]["start_datetime"],
            "fin": fiche["properties"]["end_datetime"],
            "orbite": fiche["properties"]["sat:orbit_state"],
        },
        "ais": {
            "source": "NOAA Office for Coastal Management, Marine Cadastre, 2026",
            "adresse": "https://hub.marinecadastre.gov/pages/vesseltraffic",
            "licence": "CC0 1.0, domaine public - https://coast.noaa.gov/data/marinecadastre/ais/faq.pdf",
            "condition": "ne jamais republier les messages eux-mêmes : seulement des résultats calculés",
        },
    }


def preparer() -> dict:
    """Le même chemin qu'au Danemark : le CFAR, le tri, puis une position par navire et par minute."""
    s_installer()
    fond = DOSSIER / "brut" / "fond" / "terre.json"
    if not fond.exists():
        fond.parent.mkdir(parents=True, exist_ok=True)
        fond.write_bytes((config.RACINE / "data" / "brut" / "fond" / "terre.json").read_bytes())
    for j in jours_ais():
        convertir(j)
        t = traces.lire(j)
        print(f"{j} : {len(t.types)} navires, {len(t.seconde):,} positions", flush=True)
    jour = jour_de_l_image()
    radar_detecter.executer(jour, ZONE, "leger")
    # Le fichier de septembre de Global Fishing Watch n'est pas ici : cette comparaison n'est pas faite.
    radar_associer.detections_gfw = lambda jour, image: []
    mesures = radar_associer.executer(jour, ZONE)
    mesures["gfw"] = None
    chemin = DOSSIER / "propre" / "radar" / jour.isoformat() / ZONE / "mesures.json"
    chemin.write_text(json.dumps(mesures, indent=2, ensure_ascii=False), "utf-8")
    return mesures


def chemin_des_essais() -> Path:
    return DOSSIER / "propre" / "enquetes" / "essais.json"


def tester() -> dict:
    """La vérification du moteur 1, telle quelle : mêmes réglages, même hasard, mêmes durées."""
    if chemin_des_essais().exists():
        raise SystemExit("Le test a déjà été fait. Le refaire jusqu'à un meilleur résultat serait tricher.")
    s_installer()
    jour = jour_de_l_image()
    bilan = {"images": [f"{jour.isoformat()}:{ZONE}"], **enquete_valider.executer([(jour, ZONE)], Reglages())}
    chemin_des_essais().parent.mkdir(parents=True, exist_ok=True)
    chemin_des_essais().write_text(json.dumps(bilan, indent=2, ensure_ascii=False), "utf-8")
    return bilan


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    lecteur.add_argument("etape", choices=["telecharger", "preparer", "tester"])
    lecteur.add_argument("--accord", action="store_true", help="autorise plus de 2 Go")
    options = lecteur.parse_args()
    if options.etape == "telecharger":
        telecharger(options.accord)
    else:
        print(json.dumps({"preparer": preparer, "tester": tester}[options.etape](), indent=2, ensure_ascii=False))
