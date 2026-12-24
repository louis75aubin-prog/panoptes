"""Lance une enquête pour chaque navire dont le signal était vraiment interrompu à l'heure de l'image.

    python -m panoptes.enquete_lancer 2026-11-24 danemark skagerrak

« Interrompu » n'est pas « suspect » : le plus souvent, le navire est trop loin des antennes.
"""

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np

from panoptes import config, traces
from panoptes.enquete_comparer import Reglages, longueur_attendue
from panoptes.enquete_scene import PRESENCE_MIN, SANS_AIS, VITESSE_MIN_NOEUDS, Recherche, Scene, chercher, comparer
from panoptes.enquete_simuler import PAS_S, Etats, Exemples, etats_a, etirement, lire_exemples, lire_terre
from panoptes.enquete_simuler import ouvrir_les_passages, vers_degres, vers_km
from panoptes.enquete_valider import SUR
from panoptes.radar_geometrie import PIXEL_M

DERNIERS_MESSAGES_S = 900  # les deux derniers messages doivent être assez proches pour donner une vitesse
SILENCE_MIN_S, SILENCE_MAX_S = 600, 6 * 3600  # au-delà de 6 h, le navire peut être n'importe où
A_MONTRER = 0.01  # un point à moins de 1 % rejoint « autres points »
CANDIDATS_MAX = 5
PRES_KM = 5
GFW_PRES_KM = 0.6
ANIMES = 150  # bateaux imaginaires dessinés sur la carte, sur les 500 calculés


def silencieux(t: traces.Traces, instant: float) -> tuple[np.ndarray, Etats, np.ndarray, list[int | None]]:
    """Les navires en route au dernier message : lesquels, dans quel état, depuis quand, et leur retour éventuel."""
    navires, departs, silences, retours = [], [], [], []
    for n in range(len(t.types)):
        s = t.seconde[t.lignes(n)]
        avant = int(np.searchsorted(s, instant, side="right")) - 1
        if avant < 1 or not SILENCE_MIN_S <= instant - s[avant] <= SILENCE_MAX_S:
            continue
        # L'état juste avant la coupure : on ne regarde jamais les messages d'après.
        e, fiable = etats_a(traces_jusqu_a(t, n, avant), 0, [s[avant]], DERNIERS_MESSAGES_S)
        if not fiable[0] or np.hypot(e.vx[0], e.vy[0]) < VITESSE_MIN_NOEUDS * 1.852:
            continue
        navires.append(n)
        departs.append((e.x[0], e.y[0], e.vx[0], e.vy[0]))
        silences.append(instant - s[avant])
        retours.append(int(s[avant + 1]) if avant + 1 < len(s) else None)
    return np.array(navires, int), Etats(*np.array(departs, float).reshape(-1, 4).T), np.array(silences, float), retours


def traces_jusqu_a(t: traces.Traces, navire: int, derniere: int) -> traces.Traces:
    """Un seul navire, dont on oublie tous les messages après la coupure."""
    debut = int(t.debuts[navire])
    lignes = slice(debut, debut + derniere + 1)
    colonnes = {n: getattr(t, n)[lignes] for n in ("seconde", "lat", "lon", "noeuds", "route")}
    return traces.Traces(
        **colonnes, debuts=np.array([0, derniere + 1]), types=t.types[[navire]], longueurs=t.longueurs[[navire]]
    )


def vraie_longueur(est, nord, y) -> float:
    """Une distance ou une vitesse du plan, corrigée de l'étirement est-ouest, pour l'afficher."""
    return float(np.hypot(est / etirement(y), nord))


def conclure(probabilites: np.ndarray) -> str:
    """Trois réponses possibles : un point, aucun point, ou « je ne sais pas »."""
    if probabilites.max() < SUR:
        return "ne_sait_pas"
    return "aucun" if probabilites.argmax() == len(probabilites) - 1 else "point"


def decrire_les_candidats(r: Recherche, k: int, points: list[dict], p: np.ndarray, reglages: Reglages) -> list[dict]:
    ordre = [int(i) for i in np.argsort(-p[:-1]) if p[i] >= A_MONTRER][:CANDIDATS_MAX]
    candidats = []
    for rang, i in enumerate(ordre):
        d = points[i]
        ecarts = np.hypot(r.lignes[k] - d["ligne"], r.colonnes[k] - d["colonne"]) * PIXEL_M / 1000
        x, y = vers_km(d["lat"], d["lon"])
        candidats.append(
            {
                "nom": "ABCDE"[rang],
                "lon": round(d["lon"], 4),
                "lat": round(d["lat"], 4),
                "p": round(float(p[i]), 3),
                "trajet_km": round(vraie_longueur(x - r.departs.x[k], y - r.departs.y[k], y)),
                "bateaux_proches": round(float((ecarts < PRES_KM).mean()), 3),
                "longueur_radar_m": round(d["longueur_m"]),
                "longueur_attendue_m": round(longueur_attendue(r.longueurs[k], reglages)),
                "gfw": d["gfw"],
                "ais_mal_capte": d["statut"] == "ais_incertain",
            }
        )
    return candidats


def ajouter_l_avis_de_gfw(enquetes: list[dict], detections: list[dict]) -> None:
    """Global Fishing Watch a d'autres antennes AIS. Son avis est une preuve à part : le moteur ne s'en sert pas."""
    if not detections:
        return
    lon, lat = np.array([d["geometry"]["coordinates"] for d in detections], float).T
    minutes = np.array([d["properties"]["minute"] for d in detections])
    x0, y0 = vers_km(lat, lon)
    for e in enquetes:
        for c in e["candidats"]:
            x, y = vers_km(c["lat"], c["lon"])
            ecart = np.where(np.abs(minutes - e["minute_image"]) <= 2, np.hypot(x0 - x, y0 - y), np.inf)
            i = int(ecart.argmin())
            if ecart[i] <= GFW_PRES_KM:
                p = detections[i]["properties"]
                c["avis_gfw"] = {"ais": p["ais"], "type": p["type"], "longueur_m": p["longueur_m"]}


def lire_gfw(jour: date) -> list[dict]:
    chemins = (config.DONNEES / "propre" / "navires" / jour.isoformat()).glob("*/detections.geojson")
    return [d for c in chemins for d in json.loads(c.read_text("utf-8"))["features"]]


def enqueter(scene: Scene, t: traces.Traces, exemples: Exemples, terre: np.ndarray, reglages: Reglages) -> list[dict]:
    navires, departs, silences, retours = silencieux(t, scene.instant)
    r = chercher(scene, departs, silences / 3600, t.longueurs[navires], exemples, terre, np.random.default_rng(24))
    points = [p for p in scene.points if p["statut"] in SANS_AIS]
    garder = np.flatnonzero(r.presence >= PRESENCE_MIN)
    r = r.choisir(garder)
    probabilites = comparer(r, points, reglages)
    enquetes = []
    for k, i in enumerate(garder):
        lat, lon = vers_degres(r.departs.x[k], r.departs.y[k])
        p = probabilites[k]
        enquetes.append(
            {
                "id": f"{scene.zone}-{k + 1}",
                "zone": scene.zone,
                "lat": round(float(lat), 4),
                "lon": round(float(lon), 4),
                "type": str(t.types[navires[i]]),
                "longueur_m": round(float(t.longueurs[navires[i]])),
                "noeuds": round(vraie_longueur(r.departs.vx[k], r.departs.vy[k], r.departs.y[k]) / 1.852, 1),
                "minute_image": int(scene.instant // 60),
                "silence_min": round(silences[i] / 60),
                "retour_min": None if retours[i] is None else round((retours[i] - scene.instant) / 60),
                "sous_l_image": round(float(r.presence[k]), 3),
                "reponse": conclure(p),
                "p_aucun": round(float(p[-1]), 3),
                "candidats": decrire_les_candidats(r, k, points, p, reglages),
                "pas": animation(r.pas, k, silences[i]),
            }
        )
    return enquetes


def animation(pas: list[Etats], k: int, silence_s: float) -> list[list[list[float]]]:
    """Quelques bateaux imaginaires, toutes les 10 minutes, puis au moment exact de l'image."""
    entiers = int(silence_s // PAS_S)
    reste = silence_s / PAS_S - entiers
    images = [(e.x[k, :ANIMES], e.y[k, :ANIMES]) for e in pas[: entiers + 1]]
    if reste > 0.01:
        a, b = pas[entiers], pas[entiers + 1]
        images.append(tuple((getattr(a, n) + reste * (getattr(b, n) - getattr(a, n)))[k, :ANIMES] for n in ("x", "y")))
    degres = [vers_degres(x, y) for x, y in images]
    return [np.round(np.column_stack([lon, lat]), 3).tolist() for lat, lon in degres]


def dossier(jour: date) -> Path:
    return config.DONNEES / "propre" / "enquetes" / jour.isoformat()


def executer(jour: date, zones: list[str]) -> list[dict]:
    t = traces.lire(jour)
    exemples = lire_exemples(jour)
    terre = ouvrir_les_passages(lire_terre(), exemples)
    sortie = dossier(jour)
    sortie.mkdir(parents=True, exist_ok=True)
    toutes = []
    for zone in zones:
        toutes += enqueter(Scene.lire(jour, zone), t, exemples, terre, Reglages())
    ajouter_l_avis_de_gfw(toutes, lire_gfw(jour))
    (sortie / "enquetes.json").write_text(json.dumps(toutes, ensure_ascii=False), "utf-8")
    return toutes


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Cherche les navires dont le signal s'est interrompu")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("zones", nargs="+")
    options = lecteur.parse_args()
    for e in executer(options.jour, options.zones):
        meilleurs = " ".join(f"{c['nom']} {c['p']:.0%}" for c in e["candidats"])
        print(f"{e['id']:<14}{e['type']} {e['longueur_m']} m, muet {e['silence_min']} min : {e['reponse']} | {meilleurs} | aucun {e['p_aucun']:.0%}")
