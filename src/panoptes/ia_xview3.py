"""Prépare un petit extrait de xView3-SAR : environ 750 morceaux de 10 km, au lieu de 1 000 images.

    python -m panoptes.ia_xview3

Deux choses à réunir :
- les étiquettes (où sont les navires) : deux fichiers CSV, à télécharger soi-même sur
  https://iuu.xview.us après une inscription gratuite, puis à ranger dans data/brut/xview3/ ;
- les images : ce sont des images Sentinel-1 ordinaires. Je lis seulement les carreaux utiles
  sur Microsoft Planetary Computer, sans compte.

Les étiquettes sont sous licence CC BY-NC-SA 4.0 : usage non commercial, en citant les auteurs.
"""

import argparse
import io
import json
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.csv as pc
import rasterio
import shapefile
import shapely
import shapely.geometry
from rasterio.windows import Window

from panoptes import config, ia_morceaux
from panoptes.cotes import METRES_PAR_DEGRE, en_degres, en_metres
from panoptes.ia_morceaux import COTE, FIXE, INCERTAIN, NAVIRE
from panoptes.outils import lire_json, taille_distante, telecharger_gros
from panoptes.radar_geometrie import lire_geometrie
from panoptes.radar_telecharger import PLANETARY, POLARISATIONS

JEU = "xview3"
BRUT = config.DONNEES / "brut" / "xview3"
# Le trait de côte du monde entier, simplifié : 24 Mo. Licence ODbL, © les contributeurs d'OpenStreetMap.
TERRES = "https://osmdata.openstreetmap.de/download/simplified-land-polygons-complete-3857.zip"
RAYON_TERRE_M = 6_378_137
ECART_MAX_PIXELS = 30  # entre la ligne et la colonne d'une étiquette, et sa latitude et sa longitude
OCTETS_PAR_MORCEAU = 2_600_000  # mesuré sur mes images : deux carreaux compressés
COLONNES = {
    "GRD_product_identifier": pa.string(),
    "detect_lon": pa.float64(),
    "detect_lat": pa.float64(),
    "detect_scene_row": pa.float64(),
    "detect_scene_column": pa.float64(),
    "vessel_length_m": pa.float64(),
    "is_vessel": pa.string(),
    "confidence": pa.string(),
}
RESEAU = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": 3, "GDAL_HTTP_TIMEOUT": 60}


# --- Les étiquettes ---


def nom_planetary(produit: str) -> str:
    """Le même nom d'image, sans les 4 derniers caractères, que Planetary Computer ne garde pas."""
    return "_".join(produit.strip().removesuffix(".SAFE").split("_")[:8])


def genre(navire: str, confiance: str) -> int:
    """Une étiquette peu sûre, ou sans réponse, ne doit ni récompenser ni punir."""
    if confiance.strip().upper() not in ("HIGH", "MEDIUM"):
        return INCERTAIN
    return {"true": NAVIRE, "false": FIXE}.get(navire.strip().lower(), INCERTAIN)


def lire_etiquettes(chemin: Path) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Les objets connus de chaque image, et leurs places (lon, lat)."""
    if not chemin.exists():
        raise SystemExit(
            f"Il manque {chemin.name}. Inscris-toi sur https://iuu.xview.us (gratuit), ouvre la page de "
            f"téléchargement, prends les étiquettes « SARFish » {chemin.name}, puis range le fichier dans {chemin.parent}."
        )
    with chemin.open(encoding="utf-8-sig") as fichier:
        entete = fichier.readline().strip().replace('"', "").split(",")
    absentes = set(COLONNES) - set(entete)
    if absentes:
        raise SystemExit(f"{chemin.name} n'a pas les colonnes attendues : {', '.join(sorted(absentes))}.")
    options = pc.ConvertOptions(include_columns=list(COLONNES), column_types=COLONNES, strings_can_be_null=False)
    t = {n: c.to_numpy(zero_copy_only=False) for n, c in zip(COLONNES, pc.read_csv(chemin, convert_options=options).columns)}
    noms = np.array([nom_planetary(p) for p in t["GRD_product_identifier"]])
    genres = np.array([genre(n, c) for n, c in zip(t["is_vessel"], t["confidence"])], np.int8)
    objets = ia_morceaux.faire_objets(
        t["detect_scene_row"], t["detect_scene_column"], genres, np.nan_to_num(t["vessel_length_m"].astype(float))
    )
    places = np.isfinite(objets["ligne"]) & np.isfinite(objets["colonne"])
    lieux = np.column_stack([t["detect_lon"], t["detect_lat"]]).astype(float)
    return {n: (objets[(noms == n) & places], lieux[(noms == n) & places]) for n in np.unique(noms)}


def redresser(objets: np.ndarray, lieux: np.ndarray, geo) -> np.ndarray:
    """Ces fichiers comptent les lignes de bas en haut : on les retourne, puis on vérifie avec la latitude."""
    droits = objets.copy()
    droits["ligne"] = geo.lignes - 1 - objets["ligne"]
    if len(droits):
        lignes, colonnes = geo.vers_image(lieux[:, 0], lieux[:, 1])
        ecart = np.median(np.hypot(lignes - droits["ligne"], colonnes - droits["colonne"]))
        if not ecart <= ECART_MAX_PIXELS:
            raise SystemExit(f"Les étiquettes sont à {ecart:.0f} pixels de leur latitude : je m'arrête ici.")
    return droits


# --- Quelles images, quels morceaux ---


def milieu(cadre: list[float]) -> tuple[float, float]:
    return (cadre[0] + cadre[2]) / 2, (cadre[1] + cadre[3]) / 2


def dans_le_lieu(cadre: list[float], lieu: dict) -> bool:
    lon, lat = milieu(cadre)
    return lieu["lon_min"] <= lon <= lieu["lon_max"] and lieu["lat_min"] <= lat <= lieu["lat_max"]


def fiches_des_images(noms: list[str]) -> dict[str, dict]:
    """Où est chaque image, et à quelle adresse la lire. Quelques-unes manquent chez Planetary Computer."""
    memoire = BRUT / "images.json"
    fiches = json.loads(memoire.read_text("utf-8")) if memoire.exists() else {}
    absents = [n for n in noms if n not in fiches]
    for i in range(0, len(absents), 50):
        groupe = absents[i : i + 50]
        reponse = lire_json(f"{PLANETARY}/stac/v1/search?collections=sentinel-1-grd&limit=100&ids={','.join(groupe)}")
        trouvees = {x["id"]: x for x in reponse["features"]}
        for nom in groupe:
            x = trouvees.get(nom)
            fiches[nom] = {"cadre": x["bbox"], **{p: x["assets"][p]["href"] for p in POLARISATIONS}} if x else None
        memoire.write_text(json.dumps(fiches), "utf-8")
    return {n: fiches[n] for n in noms if fiches[n]}


def lire_les_terres(region: dict) -> shapely.STRtree:
    """Les terres de la région, en degrés, rangées pour être retrouvées vite."""
    archive = BRUT / "terres.zip"
    if not archive.exists():
        telecharger_gros(TERRES, archive, taille_distante(TERRES))
    with zipfile.ZipFile(archive) as z:
        nom = next(n for n in z.namelist() if n.endswith(".shp")).removesuffix(".shp")
        fichiers = {sorte: io.BytesIO(z.read(f"{nom}.{sorte}")) for sorte in ("shp", "shx", "dbf")}
    coins = np.radians([[region["lon_min"], region["lat_min"]], [region["lon_max"], region["lat_max"]]]) * RAYON_TERRE_M
    coins[:, 1] = np.arcsinh(np.tan(coins[:, 1] / RAYON_TERRE_M)) * RAYON_TERRE_M
    formes = [shapely.geometry.shape(f) for f in shapefile.Reader(**fichiers).iterShapes(bbox=coins.ravel().tolist())]
    return shapely.STRtree(shapely.make_valid(shapely.transform(np.array(formes), mercator_vers_degres)))


def mercator_vers_degres(points: np.ndarray) -> np.ndarray:
    lon = np.degrees(points[:, 0] / RAYON_TERRE_M)
    return np.column_stack([lon, np.degrees(np.arctan(np.sinh(points[:, 1] / RAYON_TERRE_M)))])


def mer_au_large(cadre: list[float], terres: shapely.STRtree, cote_m: float):
    """La mer de ce cadre, à plus de cote_m mètres des terres."""
    marge = 2 * cote_m / METRES_PAR_DEGRE
    rectangle = shapely.box(*cadre)
    proches = terres.geometries[terres.query(rectangle.buffer(2 * marge))]
    lat = milieu(cadre)[1]
    morceaux = shapely.intersection(proches, rectangle.buffer(2 * marge))
    larges = shapely.buffer(en_metres(shapely.union_all(morceaux), lat), cote_m, quad_segs=2)
    return shapely.difference(rectangle, en_degres(larges, lat))


def loin_de(points: np.ndarray, interdits: np.ndarray, distance_m: float) -> np.ndarray:
    """Quels points (lon, lat) sont à plus de distance_m de tous les points interdits ?"""
    if not len(interdits):
        return np.ones(len(points), bool)
    dlat = (points[:, None, 1] - interdits[None, :, 1]) * METRES_PAR_DEGRE
    dlon = (points[:, None, 0] - interdits[None, :, 0]) * METRES_PAR_DEGRE * np.cos(np.radians(points[:, None, 1]))
    return (np.hypot(dlon, dlat) > distance_m).all(axis=1)


# --- Lire les morceaux à distance ---


def centres(geo, coins: list[tuple]) -> np.ndarray:
    milieux = np.array(coins, float).reshape(-1, 2) + COTE / 2
    return np.column_stack(geo.vers_terre(milieux[:, 0], milieux[:, 1]))


def preparer_une_image(nom, fiche, etiquettes, part, regles, terres, interdits) -> np.ndarray:
    """Choisit les morceaux d'une image, les lit, les range. Renvoie leurs centres (lon, lat)."""
    laissez_passer = lire_json(f"{PLANETARY}/sas/v1/token/sentinel-1-grd")["token"]
    adresses = {p: f"/vsicurl/{fiche[p]}?{laissez_passer}" for p in POLARISATIONS}
    match = regles["match"]
    with rasterio.Env(**RESEAU):
        geo = lire_geometrie(adresses["vv"])
        objets = redresser(*etiquettes, geo)
        mer = mer_au_large(fiche["cadre"], terres, regles[JEU]["cote_m"])

        def en_pixels(p):
            lignes, colonnes = geo.vers_image(p[:, 0], p[:, 1])
            return np.column_stack([colonnes, lignes])

        mer_pixels = shapely.make_valid(shapely.transform(mer, en_pixels))
        coins = ia_morceaux.coins_en_mer(geo.lignes, geo.colonnes, COTE, mer_pixels, match["part_mer_min"])
        if coins:
            gardes = loin_de(centres(geo, coins), interdits, regles[JEU]["ecart_examen_m"])
            coins = [c for c, garde in zip(coins, gardes) if garde]
        hasard = np.random.default_rng([match["graine"], *nom.encode()])
        nombre = regles[JEU][part]["morceaux_par_image"]
        choisis = ia_morceaux.tirer(coins, objets, nombre, match["bord_pixels"], hasard)
        manquants = [c for c in choisis if not chemin(part, nom, c).exists()]
        if manquants:
            images = [rasterio.open(adresses[p]) for p in POLARISATIONS]
            for coin in manquants:
                fenetre = Window(coin[1], coin[0], COTE, COTE)
                morceau = ia_morceaux.Morceau(
                    image=np.stack([i.read(1, window=fenetre) for i in images]),
                    mer=ia_morceaux.dessiner_la_mer(mer_pixels, coin),
                    objets=ia_morceaux.recentrer(objets, coin),
                    origine=nom,
                    v3=np.zeros((0, 2)),
                )
                ia_morceaux.ecrire(chemin(part, nom, coin), morceau)
    return centres(geo, choisis)


def chemin(part: str, nom: str, coin: tuple) -> Path:
    return ia_morceaux.dossier(JEU, part) / f"{nom}_{coin[0]}_{coin[1]}.npz"


def decalage_des_etiquettes(chemins: list[Path]) -> tuple[float, float]:
    """Les étiquettes tombent-elles bien sur des points brillants ? Compare avec un endroit voisin.

    Si les deux nombres se ressemblent, les étiquettes ne parlent pas de cette image.
    """
    ici, ailleurs = [], []
    for c in chemins:
        m = ia_morceaux.lire(c)
        eclat = m.image.astype(np.float32).mean(0)
        fond = np.median(eclat[m.mer]) if m.mer.any() else 1
        for o in m.objets[(m.objets["genre"] == NAVIRE) & ia_morceaux.dans_le_carre(m.objets, (0, 0), 120)]:
            i, j = int(o["ligne"]), int(o["colonne"])
            ici.append(eclat[i - 5 : i + 6, j - 5 : j + 6].max() / fond)
            ailleurs.append(eclat[i - 105 : i - 94, j - 5 : j + 6].max() / fond)
    return float(np.median(ici)), float(np.median(ailleurs))


def executer(reglage_nom: str, accord: bool = False) -> None:
    regles, reglage = config.lire_reglage("ia"), config.lire_reglage(reglage_nom)
    etiquettes = {f: lire_etiquettes(BRUT / f) for f in {regles[JEU][p]["fichier"] for p in ia_morceaux.PARTS}}
    total = sum(regles[JEU][p]["images"] * regles[JEU][p]["morceaux_par_image"] for p in ia_morceaux.PARTS)
    config.verifier_place(total * OCTETS_PAR_MORCEAU, accord)
    print(f"{total} morceaux au plus, environ {total * OCTETS_PAR_MORCEAU / 1e9:.1f} Go", flush=True)
    terres = lire_les_terres(regles[JEU]["region"])
    interdits = np.zeros((0, 2))
    # L'examen et le réglage d'abord : l'entraînement doit ensuite rester loin d'eux.
    for part in ("examen", "reglage", "entrainement"):
        choix = regles[JEU][part]
        objets = etiquettes[choix["fichier"]]
        fiches = fiches_des_images(sorted(objets))
        lieu = choix.get("lieu", regles[JEU]["region"])
        noms = [n for n, f in fiches.items() if dans_le_lieu(f["cadre"], lieu)]
        noms = sorted(np.random.default_rng(regles["match"]["graine"]).permutation(noms)[: choix["images"]].tolist())
        a_eviter = interdits if part == "entrainement" else np.zeros((0, 2))
        with ThreadPoolExecutor(reglage["telechargements_en_parallele"]) as equipe:
            lieux = list(
                equipe.map(lambda n: preparer_une_image(n, fiches[n], objets[n], part, regles, terres, a_eviter), noms)
            )
        interdits = np.concatenate([interdits, *lieux])
        chemins = ia_morceaux.lister(JEU, part)
        ici, ailleurs = decalage_des_etiquettes(chemins)
        print(f"{part:13}{len(noms):3} images, {len(chemins):4} morceaux ; éclat {ici:.1f} sur les navires, {ailleurs:.1f} à côté")
        if ici < 1.5 * ailleurs:
            raise SystemExit("Les étiquettes ne tombent pas sur les navires : je m'arrête ici.")


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Prépare un extrait de xView3-SAR")
    lecteur.add_argument("--reglage", default="leger", choices=["leger", "complet"])
    lecteur.add_argument("--accord", action="store_true", help="autorise plus de 2 Go")
    options = lecteur.parse_args()
    executer(options.reglage, options.accord)
