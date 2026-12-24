"""Où le GPS des avions est-il probablement brouillé ?

La carte est découpée en cases d'un degré. Dans chaque case :

1. Les témoins : les avions en vol dont le GPS marche, ou marchait il y a moins de 30 minutes,
   ou remarche moins de 30 minutes après. Un avion en panne depuis des heures ne dit rien de
   l'endroit où il passe : il a pu être brouillé très loin de là.
2. Les touchés : les témoins qui annoncent au moins une mauvaise note dans la case.
3. Le hasard : même sans brouillage, environ 3 avions sur 1 000 ont un trou de GPS. On compte
   10 sur 1 000 par prudence, puis on calcule la chance d'avoir autant de touchés par hasard.

Ce n'est pas une preuve : le brouillage est l'explication la plus probable, pas la seule.

    python -m panoptes.gps_juger 2026-11-24
"""

import argparse
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from scipy import ndimage, stats

from panoptes import config
from panoptes.gps_telecharger import PAS_DE_NOTE, dossier_gps

# Les seuils de la règle américaine 14 CFR 91.227 : position sûre à 0,2 mille marin près
# (NIC 7 ou plus) et précise à 0,05 mille marin près (NACp 8 ou plus).
NIC_MIN = 7
NAC_P_MIN = 8

CASE_DEGRES = 1
PANNE_RECENTE_S = 30 * 60
FOND = 0.01  # part des avions touchés sans brouillage, comptée large
HASARD_MAX = 1e-4  # avec 3 000 cases, moins d'une fausse alerte attendue par jour
TOUCHES_MIN = 3
PART_CACHEE_MAX = 0.15  # « pas de signe » seulement si 15 % d'avions touchés se seraient vus

PROBABLE, PAS_DE_SIGNE, TROP_PEU = "probable", "pas_de_signe", "trop_peu"


@dataclass
class Notes:
    """Les notes de tous les avions en vol, rangées par avion puis par heure."""

    avion: np.ndarray
    temps_s: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    mauvais: np.ndarray

    def garder(self, choix) -> "Notes":
        return Notes(*(getattr(self, nom)[choix] for nom in self.__dataclass_fields__))


def est_mauvais(nic, nac_p) -> np.ndarray:
    """Une note absente ne compte pas : on ne juge que ce que l'avion a annoncé."""
    return ((nic != PAS_DE_NOTE) & (nic < NIC_MIN)) | ((nac_p != PAS_DE_NOTE) & (nac_p < NAC_P_MIN))


def lire_notes(jour: date, zone_nom: str) -> Notes:
    chemin = dossier_gps(jour) / f"{zone_nom}.parquet"
    if not chemin.exists():
        raise SystemExit(f"{chemin} n'existe pas : lance d'abord panoptes.gps_telecharger.")
    tableau = pq.read_table(chemin)
    t = {nom: tableau[nom].to_numpy() for nom in tableau.column_names}
    # Les plus vieux appareils (version 0) n'annoncent pas ces notes : adsb.lol les devine, on les écarte.
    # Une position « mlat » est calculée par les antennes, car l'avion n'en envoie plus : son NIC vaut 0.
    utile = (t["version"] >= 1) & ~t["au_sol"] & ((t["nic"] != PAS_DE_NOTE) | (t["nac_p"] != PAS_DE_NOTE))
    notes = Notes(t["avion"].astype(np.int64), t["temps_s"], t["lat"], t["lon"], est_mauvais(t["nic"], t["nac_p"]))
    notes = notes.garder(utile)
    return notes.garder(np.lexsort((notes.temps_s, notes.avion)))


def depuis_le_bon(avion, temps_s, mauvais) -> np.ndarray:
    """Secondes depuis la dernière bonne note du même avion ; infini s'il n'y en a pas eu."""
    rang = np.arange(len(avion))
    dernier = np.maximum.accumulate(np.where(mauvais, -1, rang)) if len(rang) else rang
    connu = (dernier >= 0) & (avion[dernier] == avion)
    return np.where(connu, np.abs(temps_s - temps_s[dernier]), np.inf)


def temoigne(notes: Notes) -> np.ndarray:
    """Vrai si l'avion peut témoigner : son GPS marche, ou marchait il y a peu, ou remarche bientôt."""
    avant = depuis_le_bon(notes.avion, notes.temps_s, notes.mauvais)
    apres = depuis_le_bon(notes.avion[::-1], notes.temps_s[::-1], notes.mauvais[::-1])[::-1]
    return np.minimum(avant, apres) <= PANNE_RECENTE_S


@dataclass(frozen=True)
class Grille:
    zone: config.Zone

    @property
    def forme(self) -> tuple[int, int]:
        z = self.zone
        return int(np.ceil((z.lat_max - z.lat_min) / CASE_DEGRES)), int(np.ceil((z.lon_max - z.lon_min) / CASE_DEGRES))

    def case(self, lat, lon) -> np.ndarray:
        """Le numéro de la case, ou -1 hors de la zone."""
        y = np.floor((lat - self.zone.lat_min) / CASE_DEGRES).astype(np.int64)
        x = np.floor((lon - self.zone.lon_min) / CASE_DEGRES).astype(np.int64)
        lignes, colonnes = self.forme
        return np.where((y >= 0) & (y < lignes) & (x >= 0) & (x < colonnes), y * colonnes + x, -1)


def compter(notes: Notes, case: np.ndarray, nombre: int) -> tuple[np.ndarray, np.ndarray]:
    """Pour chaque case, combien d'avions témoins et combien de touchés. Un avion compte une seule fois."""
    choix = case >= 0
    cle = notes.avion[choix] * nombre + case[choix]
    temoins = np.bincount(np.unique(cle) % nombre, minlength=nombre)
    touches = np.bincount(np.unique(cle[notes.mauvais[choix]]) % nombre, minlength=nombre)
    return temoins, touches


def par_hasard(temoins, touches) -> np.ndarray:
    """La chance d'avoir au moins autant de touchés sans aucun brouillage (loi binomiale)."""
    return stats.binom.sf(np.asarray(touches) - 1, temoins, FOND)


def fourchette(temoins, touches) -> tuple[np.ndarray, np.ndarray]:
    """La vraie part d'avions touchés est dans cette fourchette 95 fois sur 100 (Wilson)."""
    n, k, z = np.maximum(temoins, 1), np.asarray(touches), 1.96
    centre = (k + z * z / 2) / (n + z * z)
    marge = z / (n + z * z) * np.sqrt(k * (n - k) / n + z * z / 4)
    return np.clip(centre - marge, 0, 1), np.clip(centre + marge, 0, 1)


def juger(temoins, touches) -> np.ndarray:
    """La réponse de chaque case."""
    probable = (touches >= TOUCHES_MIN) & (par_hasard(temoins, touches) <= HASARD_MAX)
    calme = fourchette(temoins, touches)[1] <= PART_CACHEE_MAX
    return np.select([probable, calme], [PROBABLE, PAS_DE_SIGNE], TROP_PEU)


def regrouper(probable: np.ndarray) -> np.ndarray:
    """Donne le même numéro aux cases probables qui se touchent, même par un coin. 0 = pas probable."""
    return ndimage.label(probable, np.ones((3, 3)))[0]


def analyser(notes: Notes, zone: config.Zone) -> dict[str, np.ndarray]:
    """Le jugement de toutes les cases, sous forme de grilles."""
    grille = Grille(zone)
    notes = notes.garder(temoigne(notes))
    nombre = grille.forme[0] * grille.forme[1]
    temoins, touches = compter(notes, grille.case(notes.lat, notes.lon), nombre)
    tableaux = {"temoins": temoins, "touches": touches, "reponse": juger(temoins, touches)}
    return {nom: valeurs.reshape(grille.forme) for nom, valeurs in tableaux.items()}


def par_heure(notes: Notes, zone: config.Zone, case: tuple[int, int]) -> dict[str, list[int]]:
    """Témoins et touchés, heure par heure, dans une case."""
    y, x = case
    ici = notes.garder(Grille(zone).case(notes.lat, notes.lon) == y * Grille(zone).forme[1] + x)
    heures = np.clip(ici.temps_s // 3600, 0, 23).astype(np.int64)
    temoins, touches = compter(ici, heures, 24)
    return {"temoins": temoins.tolist(), "touches": touches.tolist()}


def executer(jour: date, zone_nom: str) -> Path:
    zone = config.lire_zone(zone_nom)
    notes = lire_notes(jour, zone_nom)
    cartes = analyser(notes, zone)
    reponse, temoins, touches = cartes["reponse"], cartes["temoins"], cartes["touches"]
    bas, haut = fourchette(temoins, touches)
    groupes = regrouper(reponse == PROBABLE)
    temoins_seuls = notes.garder(temoigne(notes))

    cases = [
        {
            "lat": zone.lat_min + y * CASE_DEGRES,
            "lon": zone.lon_min + x * CASE_DEGRES,
            "groupe": int(groupes[y, x]),
            "temoins": int(temoins[y, x]),
            "touches": int(touches[y, x]),
            "part_min": round(float(bas[y, x]), 3),
            "part_max": round(float(haut[y, x]), 3),
            "heures": par_heure(temoins_seuls, zone, (y, x)),
        }
        for y, x in np.argwhere(reponse == PROBABLE).tolist()
    ]
    lignes = ["".join({PROBABLE: "x", PAS_DE_SIGNE: ".", TROP_PEU: "?"}[r] for r in ligne) for ligne in reponse]
    fiche = json.loads((dossier_gps(jour) / f"{zone_nom}.source.json").read_text("utf-8"))
    bilan = {
        "jour": jour.isoformat(),
        "case_degres": CASE_DEGRES,
        "avions": fiche["avions_dans_la_zone"],
        "part_des_traces": fiche["part_des_traces"],
        "reponses": {r: int((reponse == r).sum()) for r in (PROBABLE, PAS_DE_SIGNE, TROP_PEU)},
        "fond": FOND,
        "grille": lignes,  # une lettre par case, du sud au nord
        "temoins": temoins.tolist(),
        "touches": touches.tolist(),
        "cases": cases,
    }
    sortie = dossier_gps(jour) / "brouillage.json"
    sortie.write_text(json.dumps(bilan, ensure_ascii=False), "utf-8")
    print(jour, bilan["reponses"], "en", groupes.max(), "groupes")
    return sortie


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Juge où le GPS des avions est probablement brouillé")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("--zone", default="europe_moyen_orient")
    options = lecteur.parse_args()
    print("Terminé :", executer(options.jour, options.zone))
