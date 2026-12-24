"""Où était chaque navire, d'après son AIS, au moment exact où le satellite l'a regardé ?

Le numéro des navires (MMSI) sert seulement ici, en mémoire, pour relier les messages d'un
même navire. Il n'est jamais écrit : ni lui, ni le nom, ni l'indicatif, ni la destination.
Ce fichier est utilisé par radar_associer.
"""

import zipfile
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as calcul
import pyarrow.csv as pc

from panoptes import config
from panoptes.cotes import METRES_PAR_DEGRE
from panoptes.radar_geometrie import PIXEL_M

COLONNES = {
    "# Timestamp": pa.string(),
    "Type of mobile": pa.string(),
    "MMSI": pa.int64(),
    "Latitude": pa.float64(),
    "Longitude": pa.float64(),
    "SOG": pa.float32(),
    "COG": pa.float32(),
    "Heading": pa.float32(),
    "Ship type": pa.string(),
    "Width": pa.float32(),
    "Length": pa.float32(),
    "A": pa.float32(),
    "B": pa.float32(),
    "C": pa.float32(),
    "D": pa.float32(),
}
NAVIRES = ("Class A", "Class B")
BLOC_OCTETS = 32_000_000

ECART_MAX_S = 600  # sans message pendant 10 minutes, on ne sait plus où est le navire
NOEUD_M_S = 1852 / 3600
VITESSE_MAX_NOEUDS = 60

# Certains messages répètent une vieille position alors que le navire avance.
AVANCE_NOEUDS = 1  # avec sa première position seulement, le navire allait-il au moins à cette vitesse ?
FIGE_MIN_S = 180  # en dessous, une ligne droite suffit : moins de 200 m d'erreur 99 fois sur 100
FIGE_MAX_S = 3600  # au-delà d'une heure, le navire peut être n'importe où : on ne devine pas
# Mesuré en cachant de vraies positions sur 20 000 trajets : pour un trou de 10 à 20 minutes, l'erreur reste sous
# 60 m par minute environ 19 fois sur 20.
ERREUR_M_PAR_MINUTE = 60
REPETITION_LONGUE_S = 30  # seules ces répétitions servent à juger la règle : les autres ne gênent presque pas
VITESSE_PROCHE_NOEUDS = 2
ARRET_NOEUDS = 0.5

# Là où l'AIS est fiable : quand un navire bouge, ses messages se suivent de près.
CASE_LAT, CASE_LON = 0.1, 0.2  # environ 11 km sur 12 km
SUIVI_MAX_S = 180
PERTE_MAX_S = 7200  # au-delà, le navire a pu s'en aller ou s'arrêter : on ne conclut rien
PART_SUIVIE_MIN = 0.9
TEMPS_MIN_S = 3600  # il faut au moins une heure de navigation dans la case pour juger

# Les types de navire, avec les mêmes mots que pour Global Fishing Watch
TYPES = {
    "Cargo": "cargo",
    "Tanker": "cargo",
    "Passenger": "passagers",
    "HSC": "passagers",
    "Fishing": "peche",
}
PLAISANCE = ("Pleasure", "Sailing")


def lire_messages(archive: Path, zone: config.Zone) -> Iterator[pa.Table]:
    """Les messages des navires dans la zone, morceau par morceau, sans décompresser sur le disque."""
    with zipfile.ZipFile(archive) as z, z.open(z.namelist()[0]) as flux:
        lecteur = pc.open_csv(
            flux,
            read_options=pc.ReadOptions(block_size=BLOC_OCTETS),
            convert_options=pc.ConvertOptions(include_columns=list(COLONNES), column_types=COLONNES),
        )
        for bloc in lecteur:
            lat, lon = bloc["Latitude"], bloc["Longitude"]
            garder = calcul.is_in(bloc["Type of mobile"], pa.array(NAVIRES))
            for colonne, bas, haut in ((lat, zone.lat_min, zone.lat_max), (lon, zone.lon_min, zone.lon_max)):
                garder = calcul.and_(garder, calcul.and_(calcul.greater_equal(colonne, bas), calcul.less_equal(colonne, haut)))
            reste = bloc.filter(garder)
            if reste.num_rows:
                yield pa.Table.from_batches([reste])


def secondes(horodatage: np.ndarray) -> np.ndarray:
    """« 24/11/2026 16:52:33 » donne le nombre de secondes depuis minuit."""
    lettres = np.asarray(horodatage, "S19").view("u1").reshape(-1, 19).astype(np.int64) - ord("0")
    heures, minutes, sec = (lettres[:, i] * 10 + lettres[:, i + 1] for i in (11, 14, 17))
    return heures * 3600 + minutes * 60 + sec


def charger(archive: Path, zone: config.Zone, jour: date) -> dict[str, np.ndarray]:
    """Tous les messages de la journée, triés par navire puis par heure, sans doublon."""
    morceaux = []
    for bloc in lire_messages(archive, zone):
        temps = bloc["# Timestamp"]
        bloc = bloc.filter(calcul.starts_with(temps, f"{jour:%d/%m/%Y}"))
        morceau = {n: bloc[n].to_numpy() for n in COLONNES if n not in ("# Timestamp", "Type of mobile", "Ship type")}
        morceau["temps"] = secondes(bloc["# Timestamp"].to_numpy().astype("S19"))
        morceau["Ship type"] = bloc["Ship type"].fill_null("").to_numpy().astype("U12")
        morceaux.append(morceau)
    t = {n: np.concatenate([m[n] for m in morceaux]) for n in morceaux[0]}
    ordre = np.lexsort((t["temps"], t["MMSI"]))
    t = {n: v[ordre] for n, v in t.items()}
    nouveau = np.r_[True, (np.diff(t["MMSI"]) != 0) | (np.diff(t["temps"]) != 0)]
    return {n: v[nouveau] for n, v in t.items()}


# --- La position de chaque navire à l'heure de l'image ---


def bornes_des_navires(t: dict) -> Iterator[slice]:
    """Le tableau est trié par navire : chacun occupe une tranche de lignes."""
    coupures = np.flatnonzero(np.diff(t["MMSI"])) + 1
    for debut, fin in zip(np.r_[0, coupures], np.r_[coupures, len(t["MMSI"])]):
        yield slice(int(debut), int(fin))


def mediane(valeurs: np.ndarray) -> float:
    valeurs = valeurs[np.isfinite(valeurs)]
    return float(np.median(valeurs)) if len(valeurs) else float("nan")


def sans_trou(valeur: float) -> int | None:
    """Une longueur absente ou nulle devient None, jamais un faux zéro."""
    return round(valeur) if valeur > 0 else None


def type_de_navire(textes: np.ndarray) -> str:
    """Le type arrive dans des messages à part : on prend celui qui revient le plus souvent."""
    connus = [str(x) for x in textes if x not in ("", "Undefined")]
    if not connus:
        return "inconnu"
    texte = max(set(connus), key=connus.count)
    return "plaisance" if texte in PLAISANCE else TYPES.get(texte, "autre")


def vraies_positions(temps: np.ndarray, lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    """Quels messages donnent une position neuve ? Renvoie vrai ou faux pour chaque message.

    Une même position répétée est normale à l'ancre. Mais si le navire avançait avant et après,
    seul le premier message est juste : les suivants répètent une vieille position.
    """
    debuts = np.r_[0, np.flatnonzero((np.diff(lat) != 0) | (np.diff(lon) != 0)) + 1]
    t, y, x = temps[debuts], lat[debuts], lon[debuts]
    metres = np.hypot(np.diff(y), np.diff(x) * np.cos(np.radians(y[:-1]))) * METRES_PAR_DEGRE
    avance = metres / np.diff(t) >= AVANCE_NOEUDS * NOEUD_M_S
    en_route = np.r_[False, avance] & np.r_[avance, False]  # avant et après
    vraies = ~np.repeat(en_route, np.diff(np.r_[debuts, len(temps)]))
    vraies[debuts] = True
    return vraies


def duree_figee(temps: np.ndarray, vraies: np.ndarray, instant: float) -> int:
    """Si l'AIS répète une vieille position à cet instant, combien de secondes séparent les vraies positions ?"""
    apres = int(np.searchsorted(temps[vraies], instant))
    if apres == 0 or apres == vraies.sum():
        return 0
    avant, apres = np.flatnonzero(vraies)[apres - 1 : apres + 1]
    return int(temps[apres] - temps[avant]) if apres - avant > 1 else 0


def position(temps: np.ndarray, lat: np.ndarray, lon: np.ndarray, instant: float, ecart_max: float = ECART_MAX_S):
    """Position à un instant donné, entre le message d'avant et celui d'après.

    Renvoie None si l'un des deux est trop loin, 10 minutes d'habitude : on ne devine pas.
    """
    apres = int(np.searchsorted(temps, instant))
    if apres == 0 or apres == len(temps):
        return None
    avant = apres - 1
    if instant - temps[avant] > ecart_max or temps[apres] - instant > ecart_max:
        return None
    part = (instant - temps[avant]) / (temps[apres] - temps[avant])
    return (
        float(lat[avant] + part * (lat[apres] - lat[avant])),
        float(lon[avant] + part * (lon[apres] - lon[avant])),
    )


def vitesse(temps, lat, lon, instant: float, ecart_max: float = ECART_MAX_S) -> tuple[float, float]:
    """Vitesse vers l'est et vers le nord, en m/s, mesurée sur les positions autour de l'instant."""
    for demi in (30, 90, 300):
        a, b = (position(temps, lat, lon, instant + d, ecart_max) for d in (-demi, demi))
        if a and b:
            nord = (b[0] - a[0]) * METRES_PAR_DEGRE / (2 * demi)
            est = (b[1] - a[1]) * METRES_PAR_DEGRE * np.cos(np.radians(a[0])) / (2 * demi)
            return float(est), float(nord)
    return 0.0, 0.0


def centre_du_navire(lat, lon, cap, a, b, c, d) -> tuple[float, float]:
    """L'AIS donne la position de l'antenne GPS ; le radar voit le milieu du navire.

    a, b, c, d : distances de l'antenne à l'avant, à l'arrière, à gauche et à droite.
    """
    if not all(np.isfinite([cap, a, b, c, d])) or cap > 360:
        return lat, lon
    avance, droite, cap = (a - b) / 2, (d - c) / 2, np.radians(cap)
    nord = avance * np.cos(cap) - droite * np.sin(cap)
    est = avance * np.sin(cap) + droite * np.cos(cap)
    return (
        float(lat + nord / METRES_PAR_DEGRE),
        float(lon + est / (METRES_PAR_DEGRE * np.cos(np.radians(lat)))),
    )


def navire_a_l_heure_de_l_image(t: dict, tranche: slice, geo, vue) -> dict | None:
    """Où le radar devrait voir ce navire, décalages compris. None si on ne sait pas, ou s'il est hors de l'image.

    incertitude_m vaut 0 d'habitude. Si l'AIS du navire est figé, c'est l'erreur possible sur sa position.
    """
    temps, lat, lon = t["temps"][tranche], t["Latitude"][tranche], t["Longitude"][tranche]
    instant = (vue.debut_s + vue.fin_s) / 2
    cap = t["Heading"][tranche][int(np.abs(temps - instant).argmin())]
    vraies = vraies_positions(temps, lat, lon)
    fige_s = duree_figee(temps, vraies, instant)
    temps, lat, lon = temps[vraies], lat[vraies], lon[vraies]
    fige = FIGE_MIN_S < fige_s <= FIGE_MAX_S
    ecart_max = FIGE_MAX_S if fige else ECART_MAX_S
    ici = position(temps, lat, lon, instant, ecart_max)
    if ici is None:
        return None
    ligne, _ = geo.vers_image([ici[1]], [ici[0]])
    instant = float(vue.heure(np.clip(ligne[0], 0, vue.derniere_ligne)))
    ici = position(temps, lat, lon, instant, ecart_max) or ici
    lat_c, lon_c = centre_du_navire(*ici, cap, *(mediane(t[n][tranche]) for n in "ABCD"))
    ligne, colonne = geo.vers_image([lon_c], [lat_c])

    # La vitesse vers la droite de l'image : on regarde où serait le navire 10 s plus tard.
    est, nord = vitesse(temps, lat, lon, instant, ecart_max)
    if np.hypot(est, nord) > VITESSE_MAX_NOEUDS * NOEUD_M_S:
        return None  # position fausse dans les messages
    dlat = 10 * nord / METRES_PAR_DEGRE
    dlon = 10 * est / (METRES_PAR_DEGRE * np.cos(np.radians(lat_c)))
    _, colonne_apres = geo.vers_image([lon_c + dlon], [lat_c + dlat])
    decalage = float(vue.decalage_lignes(colonne[0], (colonne_apres[0] - colonne[0]) * PIXEL_M / 10))
    ligne_radar = float(ligne[0]) + decalage
    colonne_radar = float(colonne[0] + vue.decalage_colonnes(colonne[0]))
    # Un navire juste hors du cadre peut apparaître dedans, et l'inverse : c'est la place dans l'image qui compte.
    if not (0 <= ligne_radar <= geo.lignes - 1 and 0 <= colonne_radar <= geo.colonnes - 1):
        return None
    lon_radar, lat_radar = geo.vers_terre([ligne_radar], [colonne_radar])
    return {
        "lon": round(lon_c, 5),
        "lat": round(lat_c, 5),
        "ligne_radar": ligne_radar,
        "colonne_radar": colonne_radar,
        "lon_radar": round(float(lon_radar[0]), 5),
        "lat_radar": round(float(lat_radar[0]), 5),
        "decalage_m": round(abs(decalage) * PIXEL_M),
        "vitesse_noeuds": round(float(np.hypot(est, nord)) / NOEUD_M_S, 1),
        "longueur_m": sans_trou(mediane(t["Length"][tranche])),
        "largeur_m": sans_trou(mediane(t["Width"][tranche])),
        "type": type_de_navire(t["Ship type"][tranche]),
        "dernier_message_s": round(float(np.abs(temps - instant).min())),
        "incertitude_m": round(fige_s / 60 * ERREUR_M_PAR_MINUTE) if fige else 0,
    }


def navires_a_l_heure_de_l_image(t: dict, geo, vue) -> list[dict]:
    navires = (navire_a_l_heure_de_l_image(t, tranche, geo, vue) for tranche in bornes_des_navires(t))
    return [n for n in navires if n]


def juger_les_repetitions(t: dict) -> dict:
    """La règle des positions répétées a-t-elle raison ? La vitesse annoncée par le navire le dit.

    Si la position était vraiment vieille, le navire annonçait la vitesse que je calcule sans les
    messages répétés. S'il était arrêté et que je me trompe, il annonçait une vitesse nulle.
    """
    longues = confirmees = a_l_arret = 0
    for tranche in bornes_des_navires(t):
        temps, lat, lon, sog = (t[n][tranche] for n in ("temps", "Latitude", "Longitude", "SOG"))
        reperes = np.flatnonzero(vraies_positions(temps, lat, lon))
        for k in np.flatnonzero(np.diff(reperes) > 1):  # au moins un message écarté entre les deux
            a, b = reperes[k], reperes[k + 1]
            if temps[b - 1] - temps[a] < REPETITION_LONGUE_S:
                continue
            annoncee = mediane(sog[a:b])
            if not np.isfinite(annoncee):
                continue
            metres = np.hypot(lat[b] - lat[a], (lon[b] - lon[a]) * np.cos(np.radians(lat[a]))) * METRES_PAR_DEGRE
            longues += 1
            confirmees += abs(metres / (temps[b] - temps[a]) / NOEUD_M_S - annoncee) <= VITESSE_PROCHE_NOEUDS
            a_l_arret += annoncee < ARRET_NOEUDS
    return {"longues": longues, "confirmees_par_la_vitesse": int(confirmees), "annoncees_a_l_arret": int(a_l_arret)}


# --- Là où l'AIS est fiable ---


def carte_de_fiabilite(t: dict) -> list[dict]:
    """Pour chaque case de mer : quand un navire avance, reçoit-on bien ses messages ?

    Sans cette vérification, « aucun AIS » pourrait seulement vouloir dire « mal écouté ».
    """
    meme = np.diff(t["MMSI"]) == 0
    avance = np.nan_to_num(t["SOG"][:-1], nan=0) >= 3
    ecart = np.diff(t["temps"])
    garder = meme & avance & (ecart > 0) & (ecart <= PERTE_MAX_S)
    ecart = ecart[garder]
    lat = (t["Latitude"][:-1] + t["Latitude"][1:])[garder] / 2
    lon = (t["Longitude"][:-1] + t["Longitude"][1:])[garder] / 2
    cases = np.column_stack([np.floor(lat / CASE_LAT), np.floor(lon / CASE_LON)]).astype(int)
    uniques, numero = np.unique(cases, axis=0, return_inverse=True)
    numero = numero.ravel()
    total = np.bincount(numero, ecart)
    suivi = np.bincount(numero, ecart * (ecart <= SUIVI_MAX_S))
    return [
        {
            "case": [int(i), int(j)],
            "lat": round(int(i) * CASE_LAT, 3),
            "lon": round(int(j) * CASE_LON, 3),
            "heures": round(float(tot) / 3600, 1),
            "part_suivie": round(float(s / tot), 3),
            "fiable": bool(tot >= TEMPS_MIN_S and s / tot >= PART_SUIVIE_MIN),
        }
        for (i, j), tot, s in zip(uniques, total, suivi)
    ]
