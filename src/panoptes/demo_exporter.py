"""La démo du site : un navire connu dont on a caché l'AIS, la réponse du moteur, puis la vraie réponse.

    python -m panoptes.demo_exporter

C'est un vrai test de la vérification, refait à l'identique : si une seule des bonnes réponses change, le
programme s'arrête. Le moteur n'est pas modifié. Écrit demo.json et demo_radar.jpg dans data/web/.
"""

import json
import warnings
from datetime import date

import numpy as np
import rasterio
from rasterio.errors import NotGeoreferencedWarning
from rasterio.windows import Window

from panoptes import config, traces
from panoptes.enquete_comparer import Reglages
from panoptes.enquete_lancer import A_MONTRER, animation, conclure, decrire_les_candidats
from panoptes.enquete_scene import SANS_AIS, comparer
from panoptes.enquete_simuler import PARTICULES, etats_a, vers_degres
from panoptes.enquete_valider import AILLEURS, LIMITE_LIGNE_DROITE_KM, essayer, reponses
from panoptes.radar_geometrie import PIXEL_M
from panoptes.radar_telecharger import dossier_brut

AVANT_MIN = 60  # le trajet montré avant la coupure
PAS_TRAJET_MIN = 5
MARGE_KM = 6
COTE_MAX = 1000  # l'image du site, en pixels
TYPES_PERMIS = ("cargo",)  # un navire de commerce : jamais un petit bateau, ni quelqu'un que l'on reconnaîtrait


def refaire_les_essais(images: list[str], image: str, heures: int):
    """Refait la vérification dans le même ordre, donc avec le même hasard, et garde l'essai demandé."""
    hasard, justes, garde = np.random.default_rng(2026), 0, None
    for nom in images:
        jour, zone = nom.split(":")
        for scene, essai, groupes in essayer(date.fromisoformat(jour), [zone], hasard):
            h = int(essai.recherche.heures[0])
            justes += sum(r["juste"] for r in reponses(scene, essai, Reglages(), LIMITE_LIGNE_DROITE_KM[h], groupes))
            if nom == image and h == heures:
                garde = scene, essai, groupes
    return garde, justes


def reponse_du_moteur(scene, essai, groupes, navire: int) -> dict:
    """La réponse à ce test, avec les mêmes points que dans la vérification."""
    k = int(np.flatnonzero(essai.navires == navire)[0])
    caches = np.flatnonzero(groupes == groupes[k])
    inconnus = [i for i, p in enumerate(scene.points) if p["statut"] in SANS_AIS]
    numeros = inconnus + sorted(int(v) for v in essai.verites[caches] if v != AILLEURS)
    points = [scene.points[i] for i in numeros]
    r, rang = essai.recherche.choisir(caches), int(np.flatnonzero(caches == k)[0])
    p = comparer(r, points, Reglages())[rang]
    candidats = decrire_les_candidats(r, rang, points, p, Reglages())
    vrai = points[numeros.index(int(essai.verites[k]))]
    place = (round(vrai["lon"], 4), round(vrai["lat"], 4))
    return {
        "reponse": conclure(p),
        "candidats": [{c: d[c] for c in ("nom", "lon", "lat", "p")} for d in candidats],
        "vrai": next((d["nom"] for d in candidats if (d["lon"], d["lat"]) == place), None),
        "pas": animation(r.pas, rang, r.heures[rang] * 3600),
        "points": points,
        "montres": [points[i] for i in np.argsort(-p[:-1]) if p[i] >= A_MONTRER],
        "arrivees": np.column_stack([r.lignes[rang], r.colonnes[rang]]),
    }


def vrai_trajet(t: traces.Traces, navire: int, debut_s: float, fin_s: float) -> list[list[float]]:
    """Où était vraiment le navire, toutes les 5 minutes. Arrondi à 100 m environ."""
    instants = np.append(np.arange(debut_s, fin_s, PAS_TRAJET_MIN * 60), fin_s)
    etats, _ = etats_a(t, navire, instants)
    lat, lon = vers_degres(etats.x, etats.y)
    return np.round(np.column_stack([lon, lat]), 3).tolist()


def cadrer(geo, montres: list[dict], arrivees: np.ndarray) -> Window:
    """Le morceau d'image qui contient les points possibles et l'arrivée de 9 bateaux imaginaires sur 10."""
    lieux = np.array([[p["ligne"], p["colonne"]] for p in montres])
    haut = np.minimum(lieux.min(axis=0), np.percentile(arrivees, 5, axis=0)) - MARGE_KM * 1000 / PIXEL_M
    bas = np.maximum(lieux.max(axis=0), np.percentile(arrivees, 95, axis=0)) + MARGE_KM * 1000 / PIXEL_M
    l0, c0 = np.clip(haut, 0, [geo.lignes, geo.colonnes]).astype(int)
    l1, c1 = np.clip(bas, 0, [geo.lignes, geo.colonnes]).astype(int)
    return Window(c0, l0, c1 - c0, l1 - l0)


def reduire(image: np.ndarray, facteur: int) -> np.ndarray:
    """Garde le pixel le plus brillant de chaque carré : en faisant la moyenne, les navires disparaîtraient."""
    l, c = (n // facteur * facteur for n in image.shape)
    return image[:l, :c].reshape(l // facteur, facteur, c // facteur, facteur).max(axis=(1, 3))


def eclaircir(image: np.ndarray) -> np.ndarray:
    """De l'éclat mesuré au gris de l'écran. La mer reste sombre, un navire devient blanc."""
    mer = np.median(image[image > 0])
    db = 20 * np.log10(np.maximum(image, 1) / mer)
    return np.clip((db + 6) / 26 * 255, 0, 255).astype("uint8")


def ecrire_l_image(scene, cadre: Window, destination) -> list[list[float]]:
    """Écrit le morceau d'image et rend la place de ses quatre coins sur la Terre."""
    facteur = max(1, int(np.ceil(max(cadre.width, cadre.height) / COTE_MAX)))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with rasterio.open(dossier_brut(scene.jour, scene.zone) / "vv.tif") as source:
            petite = eclaircir(reduire(source.read(1, window=cadre), facteur))
        profil = {"driver": "JPEG", "height": petite.shape[0], "width": petite.shape[1], "count": 1, "dtype": "uint8", "quality": 70}
        with rasterio.open(destination, "w", **profil) as sortie:
            sortie.write(petite, 1)
    destination.with_suffix(".jpg.aux.xml").unlink(missing_ok=True)
    l0, c0 = cadre.row_off, cadre.col_off
    l1, c1 = l0 + petite.shape[0] * facteur, c0 + petite.shape[1] * facteur
    lon, lat = scene.geo.vers_terre([l0, l0, l1, l1], [c0, c1, c1, c0])
    return np.round(np.column_stack([lon, lat]), 4).tolist()


def dans_le_cadre(points: list[dict], cadre: Window) -> list[list[float]]:
    return [
        [round(p["lon"], 4), round(p["lat"], 4)]
        for p in points
        if 0 <= p["ligne"] - cadre.row_off < cadre.height and 0 <= p["colonne"] - cadre.col_off < cadre.width
    ]


def exporter() -> dict:
    test = config.lire_reglage("demo")["test"]
    bilan = json.loads((config.DONNEES / "propre" / "enquetes" / "essais.json").read_text("utf-8"))
    (scene, essai, groupes), justes = refaire_les_essais(bilan["images"], test["image"], test["heures"])
    attendus = sum(d["moteur"]["justes"] for d in bilan["par_duree"].values())
    if justes != attendus:
        raise SystemExit(f"{justes} bonnes réponses au lieu de {attendus} : ce n'est plus la même vérification.")

    t = traces.lire(scene.jour)
    type_navire = str(t.types[test["navire"]])
    if type_navire not in TYPES_PERMIS:
        raise SystemExit(f"La démo ne montre qu'un navire de commerce, pas « {type_navire} ».")
    r = reponse_du_moteur(scene, essai, groupes, test["navire"])
    if r["vrai"] is None:
        raise SystemExit("La vraie réponse n'est pas parmi les points montrés : choisis un autre test.")
    coupure = scene.instant - test["heures"] * 3600
    cadre = cadrer(scene.geo, r["montres"], r["arrivees"])
    web = config.DONNEES / "web"
    demo = {
        "jour": scene.jour.isoformat(),
        "lieu": test["lieu"],
        "type": type_navire,
        "longueur_m": int(round(float(t.longueurs[test["navire"]]), -1)),
        "heures": test["heures"],
        "imagines": PARTICULES,
        "minute_image": int(scene.instant // 60),
        "avant": vrai_trajet(t, test["navire"], coupure - AVANT_MIN * 60, coupure),
        "apres": vrai_trajet(t, test["navire"], coupure, scene.instant),
        **{c: r[c] for c in ("reponse", "candidats", "vrai", "pas")},
        "points": dans_le_cadre(r["points"], cadre),
        "radar": ecrire_l_image(scene, cadre, web / "demo_radar.jpg"),
        "essais": bilan["designe_un_point"],
    }
    (web / "demo.json").write_text(json.dumps(demo, ensure_ascii=False), "utf-8")
    return demo


if __name__ == "__main__":
    d = exporter()
    print(f"{d['type']} de {d['longueur_m']:.0f} m : {d['reponse']}, vraie réponse {d['vrai']}")
    print(" ".join(f"{c['nom']} {c['p']:.0%}" for c in d["candidats"]), "|", len(d["points"]), "points dans l'image")
