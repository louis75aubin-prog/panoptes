"""Mesure les erreurs de la zone d'origine, avec des brouilleurs fabriqués.

Je n'ai pas de liste sûre de la position des vrais brouilleurs. On prend donc les vrais avions d'une région calme, on
invente un brouilleur, et on calcule quels avions perdraient leur GPS. Puis on cherche le brouilleur sans
regarder où il est. Le faux brouilleur est exprès plus compliqué que ce que le moteur imagine : portée
différente selon la direction et selon l'avion, relief, pannes, avions qui disparaissent, et parfois tout un
côté sans données, comme dans la réalité.

    python -m panoptes.gps_origine_valider 2026-12-10
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np

from panoptes import config, gps_juger
from panoptes import gps_origine as go
from panoptes.gps_origine import Carte, Portees, Vols
from panoptes.gps_telecharger import dossier_gps

REGION = config.Zone("Europe de l'Ouest élargie", lat_min=34, lat_max=60, lon_min=-14, lon_max=12)
SOURCES = config.Zone("Où l'on pose les faux brouilleurs", lat_min=41, lat_max=54, lon_min=-5, lon_max=7)
MARGE_KM = 700


def preparer(vols: Vols, distance: np.ndarray, hasard) -> np.ndarray:
    """Les avions d'un essai : ceux qui passent assez près, éclaircis comme à l'est où il y en a moins."""
    proches = np.zeros(vols.avion.max() + 1, bool)
    proches[vols.avion[distance <= MARGE_KM]] = True
    proches &= hasard.random(len(proches)) < hasard.uniform(0.15, 1)
    return proches[vols.avion]


def a_portee(vols: Vols, lat0: float, lon0: float, hasard) -> tuple[np.ndarray, np.ndarray]:
    """Vrai quand l'avion est gêné par le faux brouilleur, et à quel point il est près du bord (0 à 1)."""
    distance = go.distance_km(vols.lat, vols.lon, lat0, lon0)
    direction = np.arctan2(vols.lat - lat0, (vols.lon - lon0) * np.cos(np.radians(lat0)))
    puissance = np.exp(hasard.uniform(np.log(80), np.log(800)))
    antenne = 1 + hasard.uniform(0, 0.3) * np.cos(direction - hasard.uniform(0, 2 * np.pi))
    antenne += hasard.uniform(0, 0.15) * np.cos(2 * direction - hasard.uniform(0, 2 * np.pi))
    nombre = vols.avion.max() + 1
    fragilite = np.exp(hasard.normal(0, 0.35, nombre))  # certains avions résistent mieux
    fragilite[hasard.random(nombre) < hasard.uniform(0, 0.4)] = 0  # et certains ne craignent rien
    relief = hasard.uniform(0.75, 1, 12)[((direction + np.pi) / (2 * np.pi) * 12).astype(int) % 12]
    altitude = np.nan_to_num(vols.altitude_m, nan=0.0)
    vue = go.horizon_km(np.maximum(altitude, 0), hasard.uniform(10, 50)) * relief
    limite = np.maximum(np.minimum(puissance * antenne * fragilite[vols.avion], vue), 1e-6)
    dedans = distance <= limite
    if hasard.random() < 0.5:  # allumé une partie de la journée seulement
        allume = hasard.random(24) < hasard.uniform(0.3, 0.9)
        dedans &= allume[np.clip(vols.temps_s // 3600, 0, 23).astype(int)]
    return dedans, np.minimum(distance / limite, 1)


def perdre(vols: Vols, dedans: np.ndarray, bord: np.ndarray, hasard) -> np.ndarray:
    """Les notes mauvaises : le GPS tombe peu après l'entrée, et revient plus ou moins vite après la sortie."""
    rang = np.arange(len(dedans))
    nouveau = np.r_[True, np.diff(vols.avion) != 0]
    entree = dedans & (nouveau | ~np.r_[False, dedans[:-1]])
    sortie = ~dedans & ~nouveau & np.r_[False, dedans[:-1]]
    derniere_entree = np.maximum.accumulate(np.where(entree, rang, -1))
    derniere_sortie = np.maximum.accumulate(np.where(sortie, rang, -1))
    delai = hasard.exponential(60, len(rang))
    resiste = hasard.exponential(1, len(rang))  # plus on est près du bord, plus le GPS tient longtemps
    retour = np.where(hasard.random(len(rang)) < 0.1, np.inf, hasard.exponential(240, len(rang)))
    valable = (derniere_entree >= 0) & (vols.avion[derniere_entree] == vols.avion)
    attente = vols.temps_s - vols.temps_s[derniere_entree]
    tient = delai[derniere_entree] + resiste[derniere_entree] * 900 * bord**4
    perdu_dedans = dedans & valable & (attente >= tient)
    # Dehors : l'avion est encore en panne s'il avait eu le temps de perdre son GPS et n'a pas fini d'attendre.
    sorti = ~dedans & valable & (derniere_sortie > derniere_entree)
    assez = vols.temps_s[derniere_sortie] - vols.temps_s[derniere_entree] >= delai[derniere_entree]
    encore = sorti & assez & (vols.temps_s - vols.temps_s[derniere_sortie] <= retour[derniere_sortie])
    clignote = hasard.random(len(rang)) < hasard.uniform(0, 0.15)
    return (perdu_dedans & ~clignote) | encore


def cacher_un_cote(vols: Vols, lat0: float, lon0: float, hasard) -> np.ndarray:
    """Vrai pour les points que l'on garde : tout un côté est sans données, souvent avec le brouilleur dedans."""
    angle, recul = hasard.uniform(0, 2 * np.pi), hasard.uniform(-100, 200)
    x = (vols.lon - lon0) * 111.2 * np.cos(np.radians(lat0))
    y = (vols.lat - lat0) * 111.2
    return x * np.cos(angle) + y * np.sin(angle) >= recul


def antennes(vrai: tuple[float, float], hasard) -> list[tuple[float, float]]:
    """Une fois sur trois, le brouilleur est en fait deux ou trois antennes à une centaine de kilomètres."""
    lat, lon = vrai
    autres = hasard.integers(1, 3) if hasard.random() < 1 / 3 else 0
    return [vrai] + [(lat + hasard.normal(0, 0.6), lon + hasard.normal(0, 0.9)) for _ in range(autres)]


def fabriquer(vols: Vols, hasard, combien: int, cache: bool) -> tuple[Vols, list[tuple[float, float]]]:
    s = SOURCES
    vrais = [(hasard.uniform(s.lat_min, s.lat_max), hasard.uniform(s.lon_min, s.lon_max)) for _ in range(combien)]
    pres = np.min([go.distance_km(vols.lat, vols.lon, *v) for v in vrais], axis=0)
    vols = vols.garder(preparer(vols, pres, hasard))
    faux = np.zeros(len(vols.avion), bool)
    for v in vrais:
        for lat, lon in antennes(v, hasard):
            faux |= perdre(vols, *a_portee(vols, lat, lon, hasard), hasard)
    invisible = hasard.random(vols.avion.max() + 1) < hasard.uniform(0, 0.5)  # aucune antenne ne les suit plus
    garder = ~(faux & invisible[vols.avion])
    vols = Vols(vols.avion, vols.temps_s, vols.lat, vols.lon, vols.altitude_m, vols.mauvais | faux)
    if cache:
        garder &= cacher_un_cote(vols, *vrais[0], hasard)
    return vols.garder(garder), vrais


def voisinage(carte: Carte) -> Portees:
    return Portees(carte, np.arange(carte.forme[0] * carte.forme[1]))


# --- Les essais ---

CAS = [(combien, cache) for combien in (1, 2, 4) for cache in (False, True)]
PARTS = (0.5, 0.8, 0.95)
ESSAIS = 30  # par cas
SANS_BROUILLEUR = 60
A_COMPTER = ("essais", "brouilleurs", "zones", "justes_50", "justes_80", "justes_95", "retrouves")
A_COMPTER += ("simple_zones", "simple_justes", "simple_retrouves")


def methode_simple(vols: Vols) -> list[tuple[float, float]]:
    """Le centre de chaque groupe de cases rouges de la carte du brouillage, pondéré par les avions touchés."""
    notes = gps_juger.Notes(vols.avion, vols.temps_s, vols.lat, vols.lon, vols.mauvais)
    cartes = gps_juger.analyser(notes, REGION)
    groupes = gps_juger.regrouper(cartes["reponse"] == gps_juger.PROBABLE)
    y, x = np.indices(groupes.shape)
    centres = []
    for g in range(1, groupes.max() + 1):
        poids = cartes["touches"] * (groupes == g)
        centres.append((REGION.lat_min + 0.5 + (y * poids).sum() / poids.sum(), REGION.lon_min + 0.5 + (x * poids).sum() / poids.sum()))
    return centres


def un_essai(vols: Vols, portees: Portees, combien: int, cache: bool, hasard) -> dict:
    carte = portees.carte
    essai, vrais = fabriquer(vols, hasard, combien, cache)
    foyers = go.chercher(*go.relever(essai, carte), portees)
    lat, lon = carte.centres()
    surfaces = go.surface_km2(lat)
    ou = [np.unravel_index(int(carte.case(np.array([a]), np.array([b]))[0]), carte.forme) for a, b in vrais]
    zones = [{part: go.zone_a(f["probabilite"], part) for part in PARTS} for f in foyers]
    rayons = [float(np.sqrt(surfaces[z[0.8]].sum() / np.pi)) for z in zones]
    # La méthode simple a droit à des cercles aussi grands que mes zones.
    rayon = np.mean(rayons) if rayons else 100.0
    simples = methode_simple(essai)
    proche = np.array([[go.distance_km(*v, *s) <= rayon for v in vrais] for s in simples]).reshape(len(simples), combien)
    return {
        "brouilleurs": combien,
        "zones": len(zones),
        **{f"justes_{int(part * 100)}": sum(any(z[part][c] for c in ou) for z in zones) for part in PARTS},
        "retrouves": sum(any(z[0.8][c] for z in zones) for c in ou),
        "simple_zones": len(simples),
        "simple_justes": int(proche.any(1).sum()),
        "simple_retrouves": int(proche.any(0).sum()),
        "rayons": rayons,
    }


def dans_la_region(vols: Vols) -> Vols:
    r = REGION
    return vols.garder((vols.lat >= r.lat_min) & (vols.lat < r.lat_max) & (vols.lon >= r.lon_min) & (vols.lon < r.lon_max))


def essayer(vols: Vols, combien: int, cache: bool, essais: int, graine: int) -> dict:
    portees = voisinage(Carte(REGION))
    tous = [un_essai(vols, portees, combien, cache, np.random.default_rng([graine, combien, cache, i])) for i in range(essais)]
    total = {cle: sum(e[cle] for e in tous) for cle in tous[0] if cle != "rayons"}
    rayons = [x for e in tous for x in e["rayons"]]
    return {"essais": essais, "un_cote_sans_donnees": cache, **total, "rayon_median_km": round(float(np.median(rayons))) if rayons else None}


def essayer_sans_brouilleur(vols: Vols, essais: int, graine: int) -> dict:
    """Aucun brouilleur : toute zone trouvée est fausse."""
    portees, faux = voisinage(Carte(REGION)), 0
    for i in range(essais):
        hasard = np.random.default_rng([graine, i])
        garder = hasard.random(vols.avion.max() + 1) < hasard.uniform(0.15, 1)
        faux += len(go.analyser(vols.garder(garder[vols.avion]), portees))
    return {"essais": essais, "zones_fausses": faux}


def executer(jour: date, zone_nom: str, graine: int = 2026) -> Path:
    vols = dans_la_region(go.lire_vols(jour, zone_nom))
    with ProcessPoolExecutor(max_workers=3) as equipe:  # trois calculs à la fois, pour ne pas saturer le Mac
        rien = equipe.submit(essayer_sans_brouilleur, vols, SANS_BROUILLEUR, graine)
        cas = [equipe.submit(essayer, vols, combien, cache, ESSAIS, graine) for combien, cache in CAS]
        essais = {"jour": jour.isoformat(), "sans_brouilleur": rien.result(), "cas": [c.result() for c in cas]}
    essais["total"] = {cle: sum(c[cle] for c in essais["cas"]) for cle in A_COMPTER}
    sortie = dossier_gps(jour) / "essais_origines.json"
    sortie.write_text(json.dumps(essais, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps(essais, ensure_ascii=False))
    return sortie


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Mesure les erreurs de la zone d'origine du brouillage")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("--zone", default="europe_moyen_orient")
    options = lecteur.parse_args()
    print("Terminé :", executer(options.jour, options.zone))
