"""Mesure les erreurs de la carte du brouillage. Personne ne publie la vraie réponse, donc trois essais :

1. La région calme : l'Europe de l'Ouest, où aucun brouillage durable n'est connu. Toute alerte y est
   comptée comme fausse.
2. Les deux moitiés : on sépare les avions en deux groupes au hasard. Si la première moitié dit
   « brouillage probable », la seconde, qui n'a aucun avion en commun, doit le voir aussi.
3. Les brouillages fabriqués : dans la région calme, on abîme exprès les notes d'une partie des avions,
   dans un cercle. La règle les trouve-t-elle ?

    python -m panoptes.gps_valider 2026-12-10
"""

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np

from panoptes import config, gps_juger
from panoptes.gps_juger import PAS_DE_SIGNE, PROBABLE, TROP_PEU, Grille, Notes, analyser
from panoptes.gps_telecharger import dossier_gps

REGION_CALME = config.Zone("Europe de l'Ouest", lat_min=37, lat_max=57, lon_min=-10, lon_max=6)
PARTAGES = 10
RAYON_KM = 150
FABRIQUES = [(part, heures) for part in (0.1, 0.25, 0.5) for heures in (24, 3)]
ESSAIS = 40
TEMOINS_POUR_CONFIRMER = 10
CONFIRME = 0.05


def methode_simple(notes: Notes, zone: config.Zone) -> np.ndarray:
    """Plus de 2 % d'avions touchés, moins un par prudence, sans écarter les pannes qui durent."""
    grille = Grille(zone)
    temoins, touches = gps_juger.compter(notes, grille.case(notes.lat, notes.lon), grille.forme[0] * grille.forme[1])
    return ((touches - 1) / np.maximum(temoins, 1) > 0.02).reshape(grille.forme)


def essayer_la_region_calme(notes: Notes) -> dict:
    cartes = analyser(notes, REGION_CALME)
    jugees = cartes["reponse"] != TROP_PEU
    propres = notes.garder(gps_juger.temoigne(notes))
    temoins, touches = gps_juger.compter(propres, Grille(REGION_CALME).case(propres.lat, propres.lon), cartes["temoins"].size)
    return {
        "cases_jugees": int(jugees.sum()),
        "fausses_alertes": int((cartes["reponse"] == PROBABLE).sum()),
        "fausses_alertes_methode_simple": int((methode_simple(notes, REGION_CALME) & jugees).sum()),
        "part_touchee_sans_brouillage": round(float(touches.sum() / temoins.sum()), 4),
    }


def partager(notes: Notes, hasard) -> tuple[Notes, Notes]:
    pile = hasard.random(notes.avion.max() + 1) < 0.5
    return notes.garder(pile[notes.avion]), notes.garder(~pile[notes.avion])


def essayer_les_moities(notes: Notes, zone: config.Zone, hasard) -> dict:
    """Combien d'alertes d'une moitié l'autre confirme-t-elle ? Et combien en voit-elle là où la première n'a rien vu ?"""
    total = {"alertes": 0, "confirmees": 0, "calmes": 0, "calmes_contredites": 0}
    for _ in range(PARTAGES):
        a, b = (analyser(moitie, zone) for moitie in partager(notes, hasard))
        utile = b["temoins"] >= TEMOINS_POUR_CONFIRMER
        vu = gps_juger.par_hasard(b["temoins"], b["touches"]) <= CONFIRME
        alerte, calme = (a["reponse"] == PROBABLE) & utile, (a["reponse"] == PAS_DE_SIGNE) & utile
        total["alertes"] += int(alerte.sum())
        total["confirmees"] += int((alerte & vu).sum())
        total["calmes"] += int(calme.sum())
        total["calmes_contredites"] += int((calme & vu).sum())
    return total


def distance_km(lat, lon, lat0: float, lon0: float) -> np.ndarray:
    """Assez juste sur quelques centaines de kilomètres : on aplatit la Terre autour du centre."""
    return 111.2 * np.hypot(lat - lat0, (lon - lon0) * np.cos(np.radians(lat0)))


def brouiller(notes: Notes, lat0: float, lon0: float, part: float, debut_h: float, heures: float, hasard) -> Notes:
    """Une copie des notes où une partie des avions perd le GPS dans un cercle."""
    dedans = distance_km(notes.lat, notes.lon, lat0, lon0) <= RAYON_KM
    dedans &= (notes.temps_s >= debut_h * 3600) & (notes.temps_s < (debut_h + heures) * 3600)
    sensibles = hasard.random(notes.avion.max() + 1) < part
    return Notes(notes.avion, notes.temps_s, notes.lat, notes.lon, notes.mauvais | (dedans & sensibles[notes.avion]))


def essayer_des_brouillages(notes: Notes, hasard) -> list[dict]:
    """Seules comptent les cases dont le centre est dans le cercle et qui avaient assez de témoins."""
    grille = Grille(REGION_CALME)
    y, x = np.indices(grille.forme)
    lat, lon = REGION_CALME.lat_min + y + 0.5, REGION_CALME.lon_min + x + 0.5
    jugees = analyser(notes, REGION_CALME)["reponse"] == PAS_DE_SIGNE
    centres = np.argwhere(jugees)
    resultats = []
    for part, heures in FABRIQUES:
        bilan = {"part_des_avions": part, "heures": heures, "essais": ESSAIS, "trouves": 0}
        bilan |= {"cases": 0, "cases_probables": 0, "cases_dites_calmes": 0, "alertes_loin_du_cercle": 0}
        for _ in range(ESSAIS):
            lat0, lon0 = (lambda c: (lat[tuple(c)], lon[tuple(c)]))(hasard.choice(centres))
            debut = hasard.uniform(6, 18) if heures < 24 else 0  # la nuit, il y a trop peu d'avions
            reponse = analyser(brouiller(notes, lat0, lon0, part, debut, heures, hasard), REGION_CALME)["reponse"]
            loin = distance_km(lat, lon, lat0, lon0)
            cercle = (loin <= RAYON_KM) & jugees
            bilan["trouves"] += int((reponse[cercle] == PROBABLE).any())
            bilan["cases"] += int(cercle.sum())
            bilan["cases_probables"] += int((reponse[cercle] == PROBABLE).sum())
            bilan["cases_dites_calmes"] += int((reponse[cercle] == PAS_DE_SIGNE).sum())
            bilan["alertes_loin_du_cercle"] += int((reponse[loin > RAYON_KM + 120] == PROBABLE).sum())
        resultats.append(bilan)
    return resultats


def executer(jour: date, zone_nom: str, graine: int = 0) -> Path:
    zone, hasard = config.lire_zone(zone_nom), np.random.default_rng(graine)
    notes = gps_juger.lire_notes(jour, zone_nom)
    c = REGION_CALME
    pres = (notes.lat >= c.lat_min) & (notes.lat <= c.lat_max) & (notes.lon >= c.lon_min) & (notes.lon <= c.lon_max)
    de_l_ouest = notes.garder(np.isin(notes.avion, np.unique(notes.avion[pres])))
    essais = {
        "jour": jour.isoformat(),
        "region_calme": essayer_la_region_calme(de_l_ouest),
        "moities": essayer_les_moities(notes, zone, hasard),
        "fabriques": essayer_des_brouillages(de_l_ouest, hasard),
    }
    sortie = dossier_gps(jour) / "essais.json"
    sortie.write_text(json.dumps(essais, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps(essais, ensure_ascii=False, indent=1))
    return sortie


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Mesure les erreurs de la carte du brouillage GPS")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("--zone", default="europe_moyen_orient")
    options = lecteur.parse_args()
    print("Terminé :", executer(options.jour, options.zone))
