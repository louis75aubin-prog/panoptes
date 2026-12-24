"""Ouvre les dossiers d'un jour : qui est relié à quoi, avec quel score, et quelles preuves ?

    python -m panoptes.fusion_dossiers 2026-11-24

Avant de noter, je croise la liste de Global Fishing Watch (GFW) avec mes propres détections, là où j'en ai.
Un navire « sans AIS » chez GFW mais reconnu par l'AIS danois n'a pas de dossier.
"""

import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path

import numpy as np
import shapely
from scipy.spatial import cKDTree
from shapely.geometry import shape

from panoptes import config
from panoptes.fusion_habitudes import Cables, Navires, lire, lire_cables, sur_la_sphere, voisin_sans_ais
from panoptes.fusion_rapport import PAS_UN_NAVIRE
from panoptes.fusion_score import Regles, dossiers, lire_regles, noter, ranger, regarder_autour

ZONE = "europe_moyen_orient"
MOI = "panoptes"
MEME_PASSAGE_MIN = 5
TRACE_KM = 5  # longueur de câble dessinée sur le plan du dossier
LETTRES = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


# --- Croiser GFW et mes détections ---


def mes_images(jour: date) -> list[dict]:
    """Mes images de ce jour : le cadre regardé, l'heure, et tous mes points avec leur verdict."""
    images = []
    for chemin in sorted((config.DONNEES / "propre" / "radar" / jour.isoformat()).glob("*/tri.json")):
        bord = shape(json.loads((chemin.parent / "bord.json").read_text("utf-8")))
        cadre = shapely.polygonize([bord]) if "Line" in bord.geom_type else bord
        points = json.loads(chemin.read_text("utf-8"))
        minute = int(np.median([p["minute"] for p in points]))
        images.append({"zone": chemin.parent.name, "cadre": cadre, "minute": minute, "points": points})
    return images


def verdicts(n: Navires, images: list[dict], pres_km: float) -> list[tuple[str, str] | None]:
    """Pour chaque navire de GFW : ma zone et mon verdict, « rien » si je n'y vois rien, None hors de mes images."""
    lus = [None] * len(n)
    lieux = sur_la_sphere(n.lon, n.lat)
    for image in images:
        dedans = shapely.contains_xy(image["cadre"], n.lon, n.lat)
        # GFW regarde aussi d'autres images du même endroit, à d'autres heures : elles ne comptent pas ici.
        dedans &= np.abs(n.minute.astype(int) - image["minute"]) <= MEME_PASSAGE_MIN
        lons, lats = zip(*((p["lon"], p["lat"]) for p in image["points"]))
        ecart, i = cKDTree(sur_la_sphere(lons, lats)).query(lieux)
        for k in np.flatnonzero(dedans):
            lus[k] = (image["zone"], image["points"][i[k]]["statut"] if ecart[k] <= pres_km else "rien")
    return lus


def croiser(n: Navires, images: list[dict], pres_km: float) -> tuple[Navires, Counter]:
    """La liste de GFW corrigée par mes images, plus mes « non identifiés » que GFW ne voit pas."""
    lus, bilan = verdicts(n, images, pres_km), Counter()
    sans, gardes = n.sans_ais.copy(), np.ones(len(n), bool)
    for k, lu in enumerate(lus):
        if lu is None or not n.sans_ais[k]:
            continue
        bilan["gfw_sans_ais"] += 1
        bilan[f"mon_verdict_{lu[1]}"] += 1
        sans[k] = lu[1] != "avec_ais"
        gardes[k] = lu[1] not in PAS_UN_NAVIRE
    corriges = Navires(n.jour, n.minute, n.lon, n.lat, n.longueur_m, sans, n.image).choisir(gardes)

    miens = [(i["zone"], p) for i in images for p in i["points"] if p["statut"] == "non_identifie"]
    if not miens:
        return corriges, bilan
    bilan["mes_non_identifies"] = len(miens)
    lieux = sur_la_sphere([p["lon"] for _, p in miens], [p["lat"] for _, p in miens])
    ecart, i = cKDTree(sur_la_sphere(n.lon, n.lat)).query(lieux) if len(n) else (np.full(len(miens), np.inf), None)
    memes = ecart <= pres_km
    bilan["aussi_sans_ais_chez_gfw"] = int(sum(n.sans_ais[i[memes]]))
    bilan["avec_ais_chez_gfw"] = int(memes.sum()) - bilan["aussi_sans_ais_chez_gfw"]
    bilan["pas_vus_par_gfw"] = int((~memes).sum())
    seuls = [x for x, m in zip(miens, memes) if not m]
    ajoutes = Navires(
        jour=np.full(len(seuls), n.jour[0] if len(n) else 1, np.int8),
        minute=np.array([p["minute"] for _, p in seuls], np.int16),
        lon=np.array([p["lon"] for _, p in seuls], float),
        lat=np.array([p["lat"] for _, p in seuls], float),
        longueur_m=np.array([p["longueur_m"] for _, p in seuls], np.float32) * rapport_des_longueurs(n, images, pres_km),
        sans_ais=np.ones(len(seuls), bool),
        image=np.array([f"{MOI}:{zone}" for zone, _ in seuls], object),
    )
    return coller(corriges, ajoutes), bilan


def coller(a: Navires, b: Navires) -> Navires:
    return Navires(*(np.concatenate([getattr(a, c), getattr(b, c)]) for c in a.__dataclass_fields__))


def rapport_des_longueurs(n: Navires, images: list[dict], pres_km: float) -> float:
    """Mon radar exagère les longueurs. Sur les navires vus par nous deux, combien GFW mesure-t-il quand je mesure 1 ?"""
    rapports = []
    for image in images:
        points = [p for p in image["points"] if p["statut"] == "avec_ais"]
        if points and len(n):
            ecart, i = cKDTree(sur_la_sphere(n.lon, n.lat)).query(sur_la_sphere([p["lon"] for p in points], [p["lat"] for p in points]))
            rapports += [n.longueur_m[k] / p["longueur_m"] for p, e, k in zip(points, ecart, i) if e <= pres_km]
    return float(np.median(rapports)) if rapports else 1.0


# --- Relier ---


def groupes(retenus: np.ndarray, qui: np.ndarray, voisin_compte: np.ndarray) -> list[list[int]]:
    """Deux navires voisins forment un seul dossier : le même lien ne doit pas être compté deux fois."""
    chef = {}

    def tete(k: int) -> int:
        while chef.setdefault(k, k) != k:
            k = chef[k]
        return k

    for k in map(int, retenus):
        tete(k)
        if voisin_compte[k]:
            chef[tete(int(qui[k]))] = tete(k)
    ensembles = {}
    for k in sorted(chef):
        ensembles.setdefault(tete(k), []).append(k)
    return list(ensembles.values())


def contexte_gps(brouillage: dict | None, zone: config.Zone, lon: float, lat: float, minute: int) -> dict:
    """Le GPS des avions au-dessus du navire. Il ne donne aucun point : c'est une explication possible, pas un indice."""
    if brouillage is None:
        return {"etat": "inconnu"}
    pas = brouillage["case_degres"]
    y, x = int((lat - zone.lat_min) // pas), int((lon - zone.lon_min) // pas)
    for c in brouillage["cases"]:
        if (round((c["lat"] - zone.lat_min) / pas), round((c["lon"] - zone.lon_min) / pas)) == (y, x):
            heure = minute // 60
            a_l_heure = {k: c["heures"][k][heure] for k in ("temoins", "touches")}
            return {"etat": "brouille", "part_min": c["part_min"], "part_max": c["part_max"], **a_l_heure}
    return {"etat": "inconnu" if brouillage["grille"][y][x] == "?" else "calme"}


def enquetes_proches(enquetes: list[dict], zones: set[str], lieu: np.ndarray, pres_km: float, sur: float) -> list[dict]:
    """Les signaux interrompus qui mènent peut-être à ce navire, avec la chance donnée par le moteur 1."""
    trouvees = []
    for e in enquetes:
        for c in e["candidats"] if e["zone"] in zones else []:
            if np.linalg.norm(sur_la_sphere([c["lon"]], [c["lat"]])[0] - lieu) <= pres_km:
                relie = e["reponse"] == "point" and c["p"] >= sur
                trouvees.append({"id": e["id"], "nom": c["nom"], "p": c["p"], "relie": bool(relie)})
    return sorted(trouvees, key=lambda t: -t["p"])


def lire_json(chemin: Path):
    return json.loads(chemin.read_text("utf-8")) if chemin.exists() else None


def croiser_le_mois(jours: list[date], n: Navires, pres_km: float) -> dict:
    """Le même croisement sur toutes mes images du mois : que valent les « sans AIS » de GFW là où je peux vérifier ?"""
    total, images = Counter(), 0
    for jour in jours:
        les_miennes = mes_images(jour)
        images += len(les_miennes)
        total += croiser(n.choisir(n.jour == jour.day), les_miennes, pres_km)[1]
    return {"images": images, **total}


def part_sous_brouillage(brouillage: dict | None, zone: config.Zone, n: Navires) -> float | None:
    if brouillage is None or not len(n):
        return None
    etats = [contexte_gps(brouillage, zone, *x)["etat"] for x in zip(n.lon, n.lat, n.minute.astype(int))]
    return round(etats.count("brouille") / len(etats), 3)


def ouvrir(jour: date, n: Navires, cables: Cables, r: Regles, croisement: dict) -> dict:
    """Tous les dossiers du jour, du plus rare au moins rare."""
    images = mes_images(jour)
    du_jour = n.jour == jour.day
    corriges, bilan = croiser(n.choisir(du_jour), images, croisement["meme_navire_km"])
    m = ranger(coller(n.choisir(~du_jour), corriges), cables, r)

    ici = np.flatnonzero(m.navires.jour == jour.day)
    navires, lieux, cable_km = m.navires.choisir(ici), m.lieux[ici], m.cable_km[ici]
    voisin_km, qui = (x[ici] for x in voisin_sans_ais(m.couples, m.ecarts, m.navires.sans_ais))
    qui = np.searchsorted(ici, qui)
    o = regarder_autour(m, jour.day, lieux, navires.longueur_m, cable_km, r)
    points, jugeable = noter(o, cable_km, voisin_km, r)
    retenus = np.flatnonzero(dossiers(points, jugeable, navires.sans_ais, r.seuil))
    lus = verdicts(navires, images, croisement["meme_navire_km"])

    zone = config.lire_zone(ZONE)
    propre = config.DONNEES / "propre"
    brouillage = lire_json(propre / "gps" / jour.isoformat() / "brouillage.json")
    enquetes = lire_json(propre / "enquetes" / jour.isoformat() / "enquetes.json") or []
    masquees = lire_json(propre / "cables" / f"{ZONE}_leger" / "eaux_masquees.geojson")
    masquees = shapely.union_all([shape(f["geometry"]) for f in masquees["features"]]) if masquees else shapely.Point()

    def decrire(k: int, nom: str, noms: dict) -> dict:
        a_moi = str(navires.image[k]).startswith(MOI)
        lon, lat, minute = float(navires.lon[k]), float(navires.lat[k]), int(navires.minute[k])
        fiche = {
            "nom": nom,
            "lon": round(lon, 4),
            "lat": round(lat, 4),
            "minute": minute,
            "longueur_m": round(float(navires.longueur_m[k])),
            "vu_par": MOI if a_moi else "gfw",
            "mon_verdict": lus[k][1] if lus[k] else None,
            "ma_zone": lus[k][0] if lus[k] else None,
            "score": round(float(points[k].sum()), 1) if jugeable[k] else None,
            "points": dict(zip(("sans_ais", "cable", "voisin"), np.abs(points[k]).round(1).tolist())),
            "sans_ais": {"dont": int(o.dont_sans_ais[k]), "sur": int(o.meme_taille[k])},
            "eaux_masquees": bool(masquees.contains(shapely.Point(lon, lat))),
            "gps": contexte_gps(brouillage, zone, lon, lat, minute),
            "enquetes": enquetes_proches(enquetes, {lus[k][0]} if lus[k] else set(), lieux[k], croisement["meme_navire_km"], croisement["candidat_min"]),
        }
        if points[k, 1] > 0:
            f = cables.fiches[m.cable[ici[k]]]
            fiche["cable"] = {c: f[c] for c in ("nom", "type", "etat", "source")} | {
                "km": round(float(cable_km[k]), 2),
                "dont": int(o.dont_pres_du_cable[k]),
                "sur": int(o.avec_ais[k]),
                "trace": cables.trace_autour(lieux[k], m.cable[ici[k]], TRACE_KM),
            }
        if points[k, 2] > 0:
            dont = int(np.searchsorted(o.distances_voisin[k], np.float32(voisin_km[k]), "right"))
            fiche["voisin"] = {"nom": noms[int(qui[k])], "km": round(float(voisin_km[k]), 2), "dont": dont, "sur": int(o.tous[k])}
        return fiche

    ouverts = []
    for groupe in groupes(retenus, qui, points[:, 2] > 0):
        groupe.sort(key=lambda k: -points[k].sum() * jugeable[k])
        noms = {k: LETTRES[i] if i < 26 else str(i + 1) for i, k in enumerate(groupe)}
        for k in groupe:  # un voisin de voisin peut rester hors du dossier
            noms.setdefault(int(qui[k]), "un autre")
        fiches = [decrire(k, noms[k], noms) for k in groupe]
        ouverts.append({"score": fiches[0]["score"], "navires": fiches})
    ouverts.sort(key=lambda d: -d["score"])
    for numero, d in enumerate(ouverts, 1):
        d["id"] = f"dossier-{numero}"
    return {
        "jour": jour.isoformat(),
        "seuil": r.seuil,
        "navires": len(ici),
        "sans_ais": int(navires.sans_ais.sum()),
        "pas_jugeables": int((navires.sans_ais & ~jugeable).sum()),
        "objets_fixes": int((m.fixes.jour == jour.day).sum()),
        "navires_en_dossier": int(len(retenus)),
        "sous_brouillage": {
            "en_dossier": part_sous_brouillage(brouillage, zone, navires.choisir(retenus)),
            "sans_ais": part_sous_brouillage(brouillage, zone, navires.choisir(navires.sans_ais)),
        },
        "croisement": dict(bilan),
        "dossiers": ouverts,
    }


def lancer(jour: date) -> Path:
    config.verifier_jour_passe(jour)
    reglage, r = config.lire_reglage("fusion"), lire_regles()
    if f"{jour:%Y-%m}" != reglage["jours"]["mois"]:
        raise SystemExit(f"Les règles sont prévues pour {reglage['jours']['mois']} : il faut le mois entier pour comparer.")
    n = lire(reglage["jours"]["mois"])
    bilan = ouvrir(jour, n, lire_cables(r.cable_segment_max_km), r, reglage["croisement"])
    dossiers_radar = sorted((config.DONNEES / "propre" / "radar").glob(f"{jour:%Y-%m}-*"))
    jours = [date.fromisoformat(d.name) for d in dossiers_radar]
    bilan["croisement_du_mois"] = croiser_le_mois(jours, n, reglage["croisement"]["meme_navire_km"])
    sortie = config.DONNEES / "propre" / "fusion" / jour.isoformat() / "dossiers.json"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(json.dumps(bilan, indent=1, ensure_ascii=False), "utf-8")
    print(f"{len(bilan['dossiers'])} dossiers, {bilan['navires_en_dossier']} navires sur {bilan['sans_ais']} sans AIS")
    return sortie


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Relie les événements proches d'un jour, avec un score expliqué")
    lecteur.add_argument("jour", type=date.fromisoformat)
    print("Terminé :", lancer(lecteur.parse_args().jour))
