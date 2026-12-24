"""Moteur 2 : chaque navire annoncé par l'AIS est-il vraiment visible sur l'image radar ?

    python -m panoptes.positions_juger 2026-11-24 danemark skagerrak

Un navire non vu n'est pas forcément absent. Il peut être trop petit pour l'état de la mer, caché par l'écho d'un
voisin, ou avoir une horloge fausse. Le moteur ne dit « absent » que si ces explications tombent.
« Absent du radar » décrit ce que je vois. Cela ne dit ni pourquoi, ni que quelqu'un a triché.
"""

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from datetime import date

import numpy as np

from panoptes import config
from panoptes.enquete_comparer import Reglages, longueur_attendue
from panoptes.enquete_lancer import GFW_PRES_KM, lire_gfw
from panoptes.enquete_scene import SANS_AIS
from panoptes.enquete_simuler import vers_km
from panoptes.positions_relever import HORLOGES_S, chemin_du_releve, lire_points, lire_releve
from panoptes.radar_associer import ECART_MAX_M
from panoptes.radar_detecter import SEUIL
from panoptes.radar_geometrie import PIXEL_M

JOUR_DE_REGLAGE, ZONES_DE_REGLAGE = date(2026, 11, 24), ("danemark", "skagerrak")
VOISINS = 80  # navires de taille proche à qui on compare
SURPRISE_MAX = 0.02  # « absent » seulement si le radar rate moins de 2 navires comme celui-ci sur 100
DERIVE_M_PAR_S = 1  # entre deux messages éloignés, la position devient floue : 60 m par minute
ECARTS_DE_TAILLE = 3  # un point très différent de la taille attendue n'est pas ce navire
A_MONTRER = ("absent", "autre_heure", "point_douteux", "trop_petit")
REPONSES = {
    "vu": "un point brillant à l'endroit annoncé",
    "cache_par_un_voisin": "l'écho d'un autre navire couvre l'endroit annoncé",
    "autre_heure": "un point lui ressemble sur son trajet, quelques minutes plus tôt ou plus tard",
    "trop_petit": "rien, mais le radar rate souvent un navire de cette taille avec cette mer",
    "point_douteux": "rien, mais un point écarté par le tri se trouve sur son trajet",
    "pas_mesure": "trop près d'une côte pour mesurer la mer",
    "absent": "rien, alors que le radar aurait dû le voir",
}


# --- L'écho attendu ---


@dataclass(frozen=True)
class Echos:
    """Appris sur les navires du 24 novembre : quel écho attendre d'après la taille et l'état de la mer ?"""

    base: float
    taille: float
    mer: float
    tailles: np.ndarray  # logarithme de la longueur de chaque navire appris
    ecarts: np.ndarray  # son écho mesuré, comparé à l'écho attendu

    @staticmethod
    def apprendre(longueurs, mers, echos) -> "Echos":
        """La droite qui passe au plus près des échos mesurés, en logarithmes."""
        tailles, y = np.log(longueurs), np.log(np.maximum(echos, 1))
        colonnes = np.column_stack([np.ones(len(y)), tailles, np.log(mers)])
        (base, taille, mer), *_ = np.linalg.lstsq(colonnes, y, rcond=None)
        return Echos(float(base), float(taille), float(mer), tailles, y - colonnes @ [base, taille, mer])

    def attendu(self, longueur_m: float, mer: float) -> float:
        return float(np.exp(self.base + self.taille * np.log(longueur_m) + self.mer * np.log(mer)))

    def part_ratee(self, longueur_m: float, mer: float) -> float:
        """Sur 100 navires comme celui-ci, combien le radar en rate-t-il ?

        On prend les 80 navires de taille la plus proche. Combien passeraient sous le seuil avec cette mer-là ?
        Le « + 1 » évite de dire « jamais » : avec 80 exemples, on ne peut pas promettre mieux que 1 sur 81.
        """
        proches = np.argsort(np.abs(self.tailles - np.log(longueur_m)), kind="stable")[:VOISINS]
        rates = np.log(self.attendu(longueur_m, mer)) + self.ecarts[proches] < np.log(SEUIL)
        return float((rates.sum() + 1) / (len(proches) + 1))


def echo_mesure(navire: dict, points: list[dict]) -> float | None:
    """L'écho du navire lui-même. None si l'écho trouvé là est celui d'un voisin."""
    if navire["point"] is not None:
        return points[navire["point"]]["ecart"]
    return navire["echo"] if navire["echo"] is not None and navire["echo"] < SEUIL else None


def apprendre_les_echos() -> Echos:
    exemples = []
    for zone in ZONES_DE_REGLAGE:
        points = lire_points(JOUR_DE_REGLAGE, zone)
        for n in lire_releve(JOUR_DE_REGLAGE, zone)["navires"]:
            echo = echo_mesure(n, points)
            if echo is not None and n["mer"]:
                exemples.append((n["longueur_m"], n["mer"], echo))
    return Echos.apprendre(*np.array(exemples, float).T)


# --- Le jugement ---


@dataclass(frozen=True)
class Points:
    """Les points brillants de l'image, et ceux qui appartiennent déjà à un autre navire."""

    lignes: np.ndarray
    colonnes: np.ndarray
    longueurs: np.ndarray
    libres: np.ndarray
    sans_ais: np.ndarray  # libres, et le tri pense que c'est un navire

    @staticmethod
    def de(points: list[dict], pris: set[int]) -> "Points":
        lignes, colonnes, longueurs = (np.array([p[n] for p in points], float) for n in ("ligne", "colonne", "longueur_m"))
        libres = np.array([i not in pris for i in range(len(points))], bool)
        # Un point qui avait un AIS, puis libéré pour un essai, reprend l'avis du tri sans son AIS.
        avis = [p.get("sans_son_ais", p["statut"]) for p in points]
        return Points(lignes, colonnes, longueurs, libres, libres & np.isin(avis, SANS_AIS))


def rayon_m(navire: dict) -> float:
    return ECART_MAX_M + navire["longueur_m"] / 2


def chercher_a_une_autre_heure(navire: dict, points: Points, lesquels: np.ndarray) -> tuple[int, int] | None:
    """Le navire était-il bien là, mais un peu plus tôt ou plus tard ? Renvoie (point, secondes d'écart).

    lesquels : les points à regarder, vrai ou faux pour chacun.
    """
    connus = [i for i, place in enumerate(navire["trajet"]) if place]
    if len(connus) < 2:
        return None
    heures = np.arange(HORLOGES_S[connus[0]], HORLOGES_S[connus[-1]] + 1, 2)
    places = np.array([navire["trajet"][i] for i in connus], float)
    lignes, colonnes = (np.interp(heures, np.array(HORLOGES_S)[connus], places[:, k]) for k in (0, 1))
    reglages = Reglages()
    rapport = np.log(np.maximum(points.longueurs, 1) / longueur_attendue(navire["longueur_m"], reglages))
    meilleur = None
    for i in np.flatnonzero(lesquels & (np.abs(rapport) <= ECARTS_DE_TAILLE * reglages.ecart_longueur)):
        distances = np.hypot(lignes - points.lignes[i], colonnes - points.colonnes[i]) * PIXEL_M
        if distances.min() <= rayon_m(navire):
            ecart = int(heures[distances.argmin()])
            if meilleur is None or abs(ecart) < abs(meilleur[1]):
                meilleur = int(i), ecart
    return meilleur


def juger(navire: dict, points: Points, echos: Echos) -> dict:
    """Vu, absent, ou l'une des raisons de ne pas conclure : voir REPONSES."""
    distances = np.hypot(points.lignes - navire["ligne"], points.colonnes - navire["colonne"]) * PIXEL_M
    if (points.libres & (distances <= rayon_m(navire) + DERIVE_M_PAR_S * navire["message_s"])).any():
        return {"reponse": "vu"}
    if navire["echo"] is None:
        return {"reponse": "pas_mesure"}
    if (distances <= rayon_m(navire)).any() or navire["echo"] >= SEUIL:
        return {"reponse": "cache_par_un_voisin"}
    p = echos.part_ratee(navire["longueur_m"], navire["mer"])
    mesures = {"part_ratee": round(p, 3), "echo_attendu": round(echos.attendu(navire["longueur_m"], navire["mer"]), 1)}
    trouve = chercher_a_une_autre_heure(navire, points, points.sans_ais)
    if trouve:
        return {"reponse": "autre_heure", "point": trouve[0], "ecart_s": trouve[1], **mesures}
    if p > SURPRISE_MAX:
        return {"reponse": "trop_petit", **mesures}
    # Près d'une éolienne, le tri écarte aussi de vrais navires : un point écarté sur son trajet suffit pour douter.
    if chercher_a_une_autre_heure(navire, points, points.libres):
        return {"reponse": "point_douteux", **mesures}
    return {"reponse": "absent", **mesures}


def juger_le_releve(releve: dict, points: list[dict], echos: Echos) -> list[dict]:
    pris = set(releve["points_avec_ais"])
    return [juger(n, Points.de(points, pris - {n["point"]}), echos) for n in releve["navires"]]


# --- Pour la carte ---


def avis_de_gfw(lat: float, lon: float, minute: int, detections: list[dict]) -> str:
    """Global Fishing Watch voit-il quelque chose là ? Le moteur ne s'en sert pas : c'est une preuve à part."""
    passage = [d for d in detections if abs(d["properties"]["minute"] - minute) <= 2]
    if not passage:
        return "pas_d_image"
    x0, y0 = vers_km(*(np.array([d["geometry"]["coordinates"][k] for d in passage]) for k in (1, 0)))
    x, y = vers_km(lat, lon)
    return "voit_un_navire" if np.hypot(x0 - x, y0 - y).min() <= GFW_PRES_KM else "ne_voit_rien"


def executer(jour: date, zones: list[str]) -> dict:
    echos, detections = apprendre_les_echos(), lire_gfw(jour)
    bilan, a_montrer, attendus = Counter(), [], 0.0
    for zone in zones:
        releve, points = lire_releve(jour, zone), lire_points(jour, zone)
        for n, avis in zip(releve["navires"], juger_le_releve(releve, points, echos)):
            bilan[avis["reponse"]] += 1
            p = echos.part_ratee(n["longueur_m"], n["mer"]) if n["mer"] else 1
            attendus += p if p <= SURPRISE_MAX else 0
            if avis["reponse"] not in A_MONTRER:
                continue
            fiche = {k: n[k] for k in ("type", "longueur_m", "message_s", "echo")}
            fiche |= {"noeuds": n["vitesse_noeuds"], "lat": round(n["lat"], 4), "lon": round(n["lon"], 4)}
            fiche |= {"id": f"{zone}-{len(a_montrer) + 1}", "zone": zone, "minute_image": releve["minute"], "seuil": SEUIL}
            if "point" in avis:
                point = points[avis.pop("point")]
                fiche["point_radar"] = [round(point["lon"], 4), round(point["lat"], 4)]
            a_montrer.append(fiche | avis | {"gfw": avis_de_gfw(n["lat"], n["lon"], releve["minute"], detections)})
    return {
        "images": len(zones),
        "annonces": sum(bilan.values()),
        "reponses": dict(bilan.most_common()),
        # Combien de navires le moteur accuserait-il par simple malchance ?
        "absents_attendus_par_hasard_au_plus": round(attendus, 1),
        "navires": a_montrer,
    }


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Compare chaque navire annoncé à l'image radar")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("zones", nargs="+")
    options = lecteur.parse_args()
    resultat = executer(options.jour, options.zones)
    sortie = chemin_du_releve(options.jour, "").with_name("positions.json")
    sortie.write_text(json.dumps(resultat, ensure_ascii=False), "utf-8")
    print({k: v for k, v in resultat.items() if k != "navires"})
    for f in resultat["navires"]:
        print({k: v for k, v in f.items() if k not in ("lat", "lon", "zone", "seuil", "minute_image")})
