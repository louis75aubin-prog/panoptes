"""Prépare les fichiers que le navigateur affiche, dans data/web/.

    python -m panoptes.carte_exporter 2026-11-24
"""

import argparse
import json
import shutil
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import shapely
import shapely.affinity
from scipy.spatial import cKDTree
from shapely.geometry import mapping, shape

from panoptes import config, fusion_rapport, gps_juger, gps_origine
from panoptes.fusion_habitudes import sur_la_sphere
from panoptes.fusion_score import lire_regles
from panoptes.outils import telecharger_json

MINUTES = 1440
ZONE_GPS = "europe_moyen_orient"
DOUTE_GPS = 0.01  # sous cette chance, une case sans alerte n'est plus dite calme

# Zones grises : une case où l'on a reçu un avion pendant moins de 10 minutes
# dans toute la journée. On ne peut alors rien dire de ce qui s'y passe.
CASE_DEGRES = 1
SIGNAL_MIN_MINUTES = 10
BANDE_COTIERE_DEGRES = 0.05  # environ 5 km

# Codes des fichiers d'avions : 4 nombres de 16 bits par point (8 octets)
ALTITUDE_DECALAGE = 1000  # pour que les altitudes un peu négatives restent positives
ALTITUDE_SOL = 65534
ALTITUDE_INCONNUE = 65535
VITESSE_INCONNUE = 4095
METHODE_MLAT = 1 << 15
METHODE_AUTRE = 1 << 14
CODAGE = {  # recopié dans journee.json, pour que le navigateur sache relire les points
    "altitude_decalage": ALTITUDE_DECALAGE,
    "altitude_sol": ALTITUDE_SOL,
    "altitude_inconnue": ALTITUDE_INCONNUE,
    "vitesse_inconnue": VITESSE_INCONNUE,
    "methode_mlat": METHODE_MLAT,
    "methode_autre": METHODE_AUTRE,
}

# Tranches d'altitude du filtre, en mètres
ALTITUDE_BASSE = 3000
ALTITUDE_HAUTE = 9000

NATURAL_EARTH = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/{}.geojson"
FONDS = {
    "terre": "ne_50m_land",
    "lacs": "ne_50m_lakes",
    "frontieres": "ne_50m_admin_0_boundary_lines_land",
    "pays": "ne_50m_admin_0_countries",
    "mers": "ne_50m_geography_marine_polys",
}


# --- Avions ---


def coder_avions(t: dict, zone: config.Zone) -> np.ndarray:
    """Range chaque point dans 8 octets : longitude, latitude, altitude, vitesse."""
    points = np.empty((len(t["lat"]), 4), "<u2")
    # 65 535 niveaux sur toute la zone : une précision d'environ 150 m
    points[:, 0] = np.rint((t["lon"] - zone.lon_min) / (zone.lon_max - zone.lon_min) * 65535)
    points[:, 1] = np.rint((t["lat"] - zone.lat_min) / (zone.lat_max - zone.lat_min) * 65535)

    altitude = np.where(np.isnan(t["altitude_m"]), 0, t["altitude_m"])
    altitude = np.clip(np.rint(altitude) + ALTITUDE_DECALAGE, 0, ALTITUDE_SOL - 1)
    altitude[np.isnan(t["altitude_m"])] = ALTITUDE_INCONNUE
    altitude[t["au_sol"]] = ALTITUDE_SOL
    points[:, 2] = altitude

    vitesse = np.where(np.isnan(t["vitesse_kmh"]), VITESSE_INCONNUE, np.rint(t["vitesse_kmh"]))
    drapeaux = np.select([t["methode"] == "mlat", t["methode"] == "autre"], [METHODE_MLAT, METHODE_AUTRE], 0)
    points[:, 3] = vitesse.astype(np.int64) + drapeaux
    return points


def exporter_avions(t: dict, zone: config.Zone, dossier: Path) -> None:
    """Écrit un fichier par heure, les points rangés minute par minute."""
    ordre = np.argsort(t["minute"], kind="stable")
    minutes = t["minute"][ordre]
    points = coder_avions(t, zone)[ordre]
    dossier.mkdir(parents=True, exist_ok=True)
    for heure in range(24):
        debut, fin = np.searchsorted(minutes, [heure * 60, (heure + 1) * 60])
        (dossier / f"{heure:02d}.bin").write_bytes(points[debut:fin].tobytes())


def compter_par_tranche(t: dict) -> dict[str, list[int]]:
    """Le nombre d'avions de chaque minute, pour chaque choix du filtre d'altitude."""
    altitude, vole = t["altitude_m"], ~t["au_sol"]
    tranches = {
        "toutes": np.full(len(altitude), True),
        "sol": ~vole,
        "basse": vole & (altitude < ALTITUDE_BASSE),
        "moyenne": vole & (altitude >= ALTITUDE_BASSE) & (altitude < ALTITUDE_HAUTE),
        "haute": vole & (altitude >= ALTITUDE_HAUTE),
        "inconnue": vole & np.isnan(altitude),
    }
    return {nom: np.bincount(t["minute"][choix], minlength=MINUTES).tolist() for nom, choix in tranches.items()}


def minutes_de_signal(lat, lon, minute, zone: config.Zone) -> np.ndarray:
    """Pour chaque case, combien de minutes différentes ont reçu au moins un avion ?"""
    lignes = int(np.ceil((zone.lat_max - zone.lat_min) / CASE_DEGRES))
    colonnes = int(np.ceil((zone.lon_max - zone.lon_min) / CASE_DEGRES))
    y = np.clip((lat - zone.lat_min) // CASE_DEGRES, 0, lignes - 1).astype(np.int64)
    x = np.clip((lon - zone.lon_min) // CASE_DEGRES, 0, colonnes - 1).astype(np.int64)
    uniques = np.unique((y * colonnes + x) * MINUTES + minute)
    return np.bincount(uniques // MINUTES, minlength=lignes * colonnes).reshape(lignes, colonnes)


def zones_grises(signal: np.ndarray, zone: config.Zone):
    cases = [
        shapely.box(
            zone.lon_min + x * CASE_DEGRES,
            zone.lat_min + y * CASE_DEGRES,
            min(zone.lon_min + (x + 1) * CASE_DEGRES, zone.lon_max),
            min(zone.lat_min + (y + 1) * CASE_DEGRES, zone.lat_max),
        )
        for y, x in np.argwhere(signal < SIGNAL_MIN_MINUTES)
    ]
    return shapely.union_all(cases)


# --- Fond de carte ---

FORMES_GEOJSON = {"Point", "LineString", "MultiLineString", "Polygon", "MultiPolygon"}


def objet(geometrie, **proprietes) -> dict:
    if geometrie.geom_type not in FORMES_GEOJSON:
        raise ValueError(f"{geometrie.geom_type} n'existe pas en GeoJSON")
    return {"type": "Feature", "properties": proprietes, "geometry": mapping(geometrie)}


def ecrire(objets: list[dict], destination: Path) -> None:
    contenu = {"type": "FeatureCollection", "features": objets}
    destination.write_text(json.dumps(contenu, ensure_ascii=False, separators=(",", ":")), "utf-8")


def exporter_fond(zone: config.Zone, dossier: Path) -> None:
    brut = config.DONNEES / "brut" / "fond"
    brut.mkdir(parents=True, exist_ok=True)
    dossier.mkdir(parents=True, exist_ok=True)
    lus = {}
    for nom, fichier in FONDS.items():
        chemin = brut / f"{nom}.json"
        if not chemin.exists():
            telecharger_json(NATURAL_EARTH.format(fichier), chemin)
        lus[nom] = json.loads(chemin.read_text("utf-8"))["features"]

    def leger(o):
        return shapely.set_precision(shape(o["geometry"]).simplify(0.02), 0.01)

    ecrire([objet(leger(o)) for o in lus["terre"]], dossier / "terre.geojson")
    ecrire([objet(leger(o)) for o in lus["lacs"] if o["properties"]["scalerank"] <= 3], dossier / "lacs.geojson")
    ecrire(
        [
            objet(leger(o), contestee=not o["properties"]["FEATURECLA"].startswith("International"))
            for o in lus["frontieres"]
        ],
        dossier / "frontieres.geojson",
    )

    cadre = shapely.box(zone.lon_min, zone.lat_min, zone.lon_max, zone.lat_max)
    noms = []
    for o in lus["pays"]:
        p = o["properties"]
        lieu = shapely.Point(p["LABEL_X"], p["LABEL_Y"])
        if cadre.contains(lieu):
            noms.append(objet(lieu, nom=p["NAME_FR"], genre="pays", rang=p["LABELRANK"]))
    for o in lus["mers"]:
        p = o["properties"]
        visible = shape(o["geometry"]).intersection(cadre)
        if p["name_fr"] and not visible.is_empty:
            nom = p["name_fr"][0].upper() + p["name_fr"][1:]
            noms.append(objet(visible.representative_point(), nom=nom, genre="mer", rang=p["scalerank"]))
    ecrire(noms, dossier / "noms.geojson")

    # Le bord de la zone, avec un point par degré pour suivre l'arrondi du globe
    ecrire([objet(cadre.boundary.segmentize(1))], dossier / "zone.geojson")


# --- Navires ---


def surface(geometrie) -> float:
    """Une surface proportionnelle à la vraie : les degrés rétrécissent vers le nord."""
    egale = shapely.transform(geometrie, lambda p: np.column_stack([np.radians(p[:, 0]), np.sin(np.radians(p[:, 1]))]))
    return shapely.area(egale)


def mer_non_regardee(terre, passages: list, zone: config.Zone) -> tuple:
    """La mer que le satellite n'a pas regardée ce jour-là, et sa part de la mer de la zone."""
    mer = shapely.box(zone.lon_min, zone.lat_min, zone.lon_max, zone.lat_max).difference(terre)
    # GFW ne regarde pas à moins de 1 km des côtes : on ne dessine pas cette fine bande.
    reste = mer.difference(shapely.union_all(passages).buffer(BANDE_COTIERE_DEGRES))
    reste = reste.buffer(-BANDE_COTIERE_DEGRES).buffer(BANDE_COTIERE_DEGRES).intersection(mer)
    morceaux = [f for f in shapely.get_parts(reste) if f.geom_type == "Polygon"]
    return shapely.multipolygons(morceaux), surface(reste) / surface(mer)


def exporter_navires(jour: date, zone_nom: str, zone: config.Zone, sortie: Path) -> tuple[dict | None, dict]:
    """Les navires sont facultatifs : leurs fichiers se téléchargent à la main chez GFW."""
    noms = ("navires", "passages", "gris_mer")
    propre = config.DONNEES / "propre" / "navires" / jour.isoformat() / zone_nom
    if not (propre / "source.json").exists():
        for nom in noms:  # pour ne pas montrer les navires d'un autre jour
            (sortie / f"{nom}.geojson").unlink(missing_ok=True)
        print("Pas de navires pour ce jour : lance panoptes.navires_nettoyer pour les ajouter.")
        return None, {}

    fiche = json.loads((propre / "source.json").read_text("utf-8"))
    shutil.copyfile(propre / "detections.geojson", sortie / "navires.geojson")
    passages = [shape(o["geometry"]) for o in json.loads((propre / "passages.geojson").read_text("utf-8"))["features"]]
    fond = json.loads((sortie / "fond" / "terre.geojson").read_text("utf-8"))["features"]
    terre = shapely.union_all([shapely.make_valid(shape(o["geometry"])) for o in fond])

    ecrire([objet(shapely.union_all(passages))], sortie / "passages.geojson")
    gris, part = mer_non_regardee(terre, passages, zone)
    ecrire([objet(shapely.set_precision(gris.simplify(0.02), 0.01))], sortie / "gris_mer.geojson")
    resume = {
        "avec_ais": fiche["avec_ais_associe"],
        "sans_ais": fiche["sans_ais_associe"],
        "part_non_regardee": round(part, 3),
    }
    return resume, {"navires": fiche}


# --- Détections de Panoptès ---


def lire_bilan(dossier: Path) -> dict:
    """Les mesures d'une image radar : combien de navires ratés, combien de points inexpliqués."""
    zone = config.lire_fichier_zone(dossier.name)
    limites = [round(x, 3) for x in shape(json.loads((dossier / "bord.json").read_text("utf-8"))).bounds]
    mesures = json.loads((dossier / "mesures.json").read_text("utf-8"))
    return {"zone": zone["nom"], "role": zone["role"], "jour": dossier.parent.name, "limites": limites, **mesures}


def bilans_des_autres_jours(jour: date) -> list[dict]:
    """La carte montre un seul jour, mais les vérifications faites sur d'autres jours comptent aussi."""
    chemins = sorted((config.DONNEES / "propre" / "radar").glob("*/*/mesures.json"))
    return [lire_bilan(c.parent) for c in chemins if c.parent.parent.name != jour.isoformat()]


def ajouter_l_avis_de_gfw(jour: date, navires: list[dict]) -> None:
    """GFW reçoit aussi l'AIS par satellite : il connaît parfois un navire que l'AIS danois n'entend pas."""
    chemin = config.DONNEES / "propre" / "navires" / jour.isoformat() / ZONE_GPS / "detections.geojson"
    if not chemin.exists() or not navires:
        return
    leurs = json.loads(chemin.read_text("utf-8"))["features"]
    pres_km = config.lire_reglage("fusion")["croisement"]["meme_navire_km"]
    lieux = [sur_la_sphere(*zip(*(o["geometry"]["coordinates"] for o in liste))) for liste in (leurs, navires)]
    ecarts, proches = cKDTree(lieux[0]).query(lieux[1])
    for o, ecart, k in zip(navires, ecarts, proches):
        autre, moi = leurs[k]["properties"], o["properties"]
        if ecart <= pres_km and abs(autre["minute"] - moi["minute"]) <= 5:
            moi["gfw_ais"] = autre["ais"]


def exporter_panoptes(jour: date, sortie: Path) -> tuple[list[dict] | None, dict]:
    """Nos propres détections, dans un fichier à part : on ne les mélange jamais à celles de GFW."""
    zones = sorted((config.DONNEES / "propre" / "radar" / jour.isoformat()).glob("*/navires.geojson"))
    navires, bords, bilans, fiches = [], [], [], {}
    for chemin in zones:
        dossier = chemin.parent
        navires += json.loads(chemin.read_text("utf-8"))["features"]
        bords.append(objet(shape(json.loads((dossier / "bord.json").read_text("utf-8")))))
        bilans.append(lire_bilan(dossier))
        fiche = json.loads((dossier / "source.json").read_text("utf-8"))
        nom = f"Mes détections : image radar, {bilans[-1]['zone']}"
        fiches |= {f"radar_{dossier.name}": {"nom": nom, **fiche["radar"]}, "ais": fiche["ais"], "reperes": fiche["reperes"]}
    ajouter_l_avis_de_gfw(jour, navires)
    ecrire(navires, sortie / "panoptes.geojson")
    ecrire(bords, sortie / "panoptes_bord.geojson")
    return bilans or None, fiches


def exporter_enquetes(jour: date, sortie: Path) -> dict | None:
    """Une liste pour la carte, et un fichier par enquête : les trajets animés sont lourds."""
    dossier = config.DONNEES / "propre" / "enquetes"
    cible = sortie / "enquetes"
    if cible.exists():
        shutil.rmtree(cible)  # pour ne pas montrer les enquêtes d'un autre jour
    chemin = dossier / jour.isoformat() / "enquetes.json"
    if not chemin.exists():
        return None
    cible.mkdir()
    liste = json.loads(chemin.read_text("utf-8"))
    for enquete in liste:
        (cible / f"{enquete['id']}.json").write_text(json.dumps(enquete.pop("pas")), "utf-8")
    essais = dossier / "essais.json"
    return {"liste": liste, "essais": json.loads(essais.read_text("utf-8")) if essais.exists() else None}


def avec_fourchette(part: dict) -> dict:
    """Un petit nombre d'essais trompe facilement : la vraie part est entre « bas » et « haut » 95 fois sur 100."""
    bas, haut = gps_juger.fourchette(part["reponses"], part["justes"])
    return {**part, "bas": round(float(bas), 3), "haut": round(float(haut), 3)}


def comparer_aux_attentes(total: dict, essais: dict) -> list[dict]:
    """Ce que j'attendais du moteur (reglages/enquete.toml, écrit avant), et ce qu'il a fait."""
    attendu = config.lire_reglage("enquete")["attendu"]
    part = lambda p: p["justes"] / p["reponses"] if p["reponses"] else None
    a_80 = next(t for t in essais["tranches"] if t["de"] == 0.7)
    moteur, droite = part(total["moteur"]), part(total["ligne_droite"])
    lignes = [
        ("juste", moteur, attendu["part_juste_min"], None),
        ("avance", moteur - droite, attendu["avance_sur_la_ligne_droite_min"], None),
        ("a_80", part(a_80), attendu["juste_quand_il_dit_80_min"], attendu["juste_quand_il_dit_80_max"]),
        ("designe", part(essais["designe_un_point"]), attendu["juste_quand_il_designe_un_point_min"], None),
    ]
    return [
        {"nom": nom, "mesure": mesure and round(mesure, 3), "min": bas, "max": haut, "tenue": mesure is not None and bas <= mesure <= (haut or 1)}
        for nom, mesure, bas, haut in lignes
    ]


def cote_a_cote(essais: dict, doute: dict) -> dict:
    """Les nombres d'un lieu, rangés pour être posés à côté de ceux d'un autre."""
    durees = essais["par_duree"]
    total = {m: {n: sum(d[m][n] for d in durees.values()) for n in ("justes", "reponses")} for m in ("moteur", "ligne_droite")}
    # Dans le total, le même navire compte jusqu'à trois fois : sa fourchette vient d'amerique_doute.py, qui en tient compte.
    fourchettes = {m: {n: doute[m][n] for n in ("bas", "haut")} for m in total}
    return {
        "essais": essais["essais"],
        "images": len(essais["images"]),
        "navires": essais["navires_differents"],
        "durees": {
            nom: {m: avec_fourchette(d[m]) for m in ("moteur", "ligne_droite", "moteur_si_present", "ligne_droite_si_present")}
            for nom, d in durees.items()
        },
        "total": {m: {**p, **fourchettes[m]} for m, p in total.items()},
        "avance": doute["avance"],
        "candidats": doute["candidats"],
        "confiance": doute["confiance"],
        "radar": doute["radar"],
        "attentes": comparer_aux_attentes(total, essais),
        "tranches": [{**t, **avec_fourchette({n: t[n] for n in ("justes", "reponses")})} for t in essais["tranches"]],
        **{n: avec_fourchette(essais[n]) for n in ("sur_a_80", "designe_un_point", "dit_aucun")},
        "bon_point_retire": essais["bon_point_retire"],
    }


def exporter_ailleurs(sortie: Path) -> tuple[dict | None, dict]:
    """Le test du moteur 1 loin du Danemark (amerique.py), un autre jour : dans des fichiers à part, pour ne rien mélanger.

    Les points sans AIS sont seulement comptés. L'AIS américain publié retire des navires militaires et de police : les
    dire « non identifiés » serait faux.
    """
    essais = [config.DONNEES / d / "enquetes" / "essais.json" for d in ("propre", "amerique/propre")]
    dossiers = sorted((config.DONNEES / "amerique" / "propre" / "radar").glob("*/*/mesures.json"))
    doute = config.DONNEES / "amerique" / "propre" / "enquetes" / "doute.json"
    if not dossiers or not all(e.exists() for e in (*essais, doute)):
        for nom in ("ailleurs", "ailleurs_bord"):
            (sortie / f"{nom}.geojson").unlink(missing_ok=True)
        return None, {}
    dossier = dossiers[-1].parent
    bilan = lire_bilan(dossier)
    bilan["raisons"]["non_identifie"] = "sans AIS dans ce fichier"
    navires = json.loads((dossier / "navires.geojson").read_text("utf-8"))["features"]
    confirmes = [o for o in navires if o["properties"]["ais"]]
    for o in confirmes:
        o["properties"] = {n: o["properties"][n] for n in ("type", "longueur_m", "minute")}
    ecrire(confirmes, sortie / "ailleurs.geojson")
    bord = shapely.Polygon(shape(json.loads((dossier / "bord.json").read_text("utf-8"))))
    ouest, _, est, nord = bord.bounds
    ecrire([objet(bord), objet(shapely.Point((ouest + est) / 2, nord), nom=f"Test à {bilan['zone']}")], sortie / "ailleurs_bord.geojson")
    fiche = json.loads((dossier / "source.json").read_text("utf-8"))
    titre = f"Test à {bilan['zone']}"
    fiches = {
        "ailleurs_radar": {"nom": f"{titre} : image radar", **fiche["radar"]},
        "ailleurs_ais": {"nom": f"{titre} : signaux AIS", **fiche["ais"]},
        "ailleurs_reperes": {"nom": f"{titre} : côtes, ponts et routes", **fiche["reperes"]},
    }
    doutes = json.loads(doute.read_text("utf-8"))
    lieux = {nom: cote_a_cote(json.loads(e.read_text("utf-8")), doutes[nom]) for nom, e in zip(("danemark", "ailleurs"), essais)}
    return {"bilan": bilan, **lieux}, fiches


def exporter_positions(jour: date) -> dict | None:
    """Les navires annoncés mais pas vus ce jour-là, le total de toutes les images, et les essais du moteur."""
    dossier = config.DONNEES / "propre" / "positions"
    chemin = dossier / jour.isoformat() / "positions.json"
    if not chemin.exists():
        return None
    jours = [json.loads(c.read_text("utf-8")) for c in sorted(dossier.glob("*/positions.json"))]
    essais = dossier / "essais.json"
    return json.loads(chemin.read_text("utf-8")) | {
        "toutes_les_images": {
            "images": sum(j["images"] for j in jours),
            "annonces": sum(j["annonces"] for j in jours),
            "absents": sum(j["reponses"].get("absent", 0) for j in jours),
        },
        "essais": json.loads(essais.read_text("utf-8")) if essais.exists() else None,
    }


# --- Brouillage GPS ---


def lire_les_lieux() -> list[tuple]:
    """Les pays et les mers : nom, forme, est-ce une mer, taille."""
    brut = config.DONNEES / "brut" / "fond"
    lieux = []
    for fichier, cle in (("pays", "NAME_FR"), ("mers", "name_fr")):
        for o in json.loads((brut / f"{fichier}.json").read_text("utf-8"))["features"]:
            if nom := o["properties"][cle]:
                forme = shapely.make_valid(shape(o["geometry"]))
                lieux.append((nom[0].upper() + nom[1:], forme, fichier == "mers", forme.area))
    return lieux


def nommer_les_lieux(points: list[tuple[float, float]]) -> list[str]:
    """Le pays ou la mer de chaque point (lat, lon). C'est là que l'avion vole, pas là qu'est le brouilleur."""
    lieux, noms = lire_les_lieux(), []
    for lat, lon in points:
        ici = shapely.Point(lon, lat)
        # Le plus proche ; à égalité un pays avant une mer, et le golfe avant la mer qui le contient.
        noms.append(min(lieux, key=lambda x: (x[1].distance(ici), x[2], x[3]))[0])
    return noms


def lieux_couverts(zone, lieux: list[tuple]) -> list[str]:
    """Tous les pays et les mers de la zone, du plus grand morceau au plus petit : n'en citer que deux ou trois tromperait."""
    parts = [(forme.intersection(zone).area / zone.area, nom) for nom, forme, *_ in lieux if forme.intersects(zone)]
    return [nom for part, nom in sorted(parts, reverse=True) if part >= 0.01]


def exporter_origines(jour: date, zone: config.Zone, sortie: Path) -> dict | None:
    """Les zones d'où vient probablement le brouillage. Aucun centre n'est donné : ce serait un faux point précis."""
    dossier = config.DONNEES / "propre" / "gps"
    chemin = dossier / jour.isoformat() / "origines.json"
    if not chemin.exists():
        (sortie / "gps_origines.geojson").unlink(missing_ok=True)
        return None
    bilan, tous_les_lieux = json.loads(chemin.read_text("utf-8")), lire_les_lieux()
    pas, objets, foyers = bilan["pas_degres"], [], []
    for f in bilan["foyers"]:
        if not f["solide"]:
            continue
        carres = [shapely.box(x * pas, y * pas, (x + 1) * pas, (y + 1) * pas) for y, x in f["cases"]]
        forme = shapely.affinity.translate(shapely.union_all(carres), zone.lon_min, zone.lat_min)
        forme = forme.buffer(pas).buffer(-1.5 * pas).buffer(pas / 2)  # arrondit les angles des cases
        ouest, sud, est, nord = forme.bounds
        objets.append(objet(forme, numero=len(foyers)))
        foyers.append(
            {
                "lieux": lieux_couverts(forme, tous_les_lieux),
                "limites": [ouest, sud, est, nord],
                "largeur_km": round(2 * f["rayon_km"], -1),
                **{cle: f[cle] for cle in ("pertes", "heures", "retrouve", "part_sans_avions")},
            }
        )
    ecrire(objets, sortie / "gps_origines.geojson")
    verification = dossier / config.lire_reglage("gps_origine")["jours"]["verification"] / "essais_origines.json"
    return {
        "foyers": foyers,
        "fragiles": len(bilan["foyers"]) - len(foyers),
        "controles": bilan["controles"],
        "heures_par_perte_normale": round(1 / gps_origine.PERTES_NORMALES),
        "essais": json.loads(verification.read_text("utf-8")) if verification.exists() else None,
    }


def marquer_les_doutes(bilan: dict) -> list[str]:
    """La grille, avec « ~ » là où des avions sont touchés, sans que ce soit assez net pour une alerte."""
    grille = np.array([list(ligne) for ligne in bilan["grille"]])
    chance = gps_juger.par_hasard(np.array(bilan["temoins"]), np.array(bilan["touches"]))
    grille[(grille == ".") & (chance < DOUTE_GPS)] = "~"
    return ["".join(ligne) for ligne in grille]


def exporter_gps(jour: date, zone: config.Zone, sortie: Path) -> tuple[dict | None, dict]:
    """Les cases où le GPS des avions est probablement brouillé, et celles où l'on ne peut pas juger."""
    dossier = config.DONNEES / "propre" / "gps"
    chemin = dossier / jour.isoformat() / "brouillage.json"
    if not chemin.exists():
        for nom in ("gps_brouillage", "gps_gris", "gps_origines"):  # pour ne pas montrer le brouillage d'un autre jour
            (sortie / f"{nom}.geojson").unlink(missing_ok=True)
        return None, {}
    bilan = json.loads(chemin.read_text("utf-8"))
    pas = bilan["case_degres"]

    def carre(lat: float, lon: float):
        return shapely.box(lon, lat, min(lon + pas, zone.lon_max), min(lat + pas, zone.lat_max))

    cases, objets, par_lieu = {}, [], defaultdict(list)
    noms = nommer_les_lieux([(c["lat"] + pas / 2, c["lon"] + pas / 2) for c in bilan["cases"]])
    for nom, c in zip(noms, bilan["cases"]):
        y, x = round((c["lat"] - zone.lat_min) / pas), round((c["lon"] - zone.lon_min) / pas)
        cases[f"{y}-{x}"] = {"lieu": nom} | {cle: c[cle] for cle in ("part_min", "part_max", "heures")}
        objets.append(objet(carre(c["lat"], c["lon"]), part=round(c["touches"] / c["temoins"], 3)))
        par_lieu[nom].append(c)
    inconnues = [
        carre(zone.lat_min + y * pas, zone.lon_min + x * pas)
        for y, ligne in enumerate(bilan["grille"])
        for x, lettre in enumerate(ligne)
        if lettre == "?"
    ]
    ecrire(objets, sortie / "gps_brouillage.geojson")
    ecrire([objet(shapely.union_all(inconnues))], sortie / "gps_gris.geojson")

    lieux = []
    for nom, siennes in sorted(par_lieu.items(), key=lambda x: (-len(x[1]), x[0])):
        forte = max(siennes, key=lambda c: c["part_min"])  # la case la plus sûre, pas celle de 3 avions sur 3
        lats, lons = [c["lat"] for c in siennes], [c["lon"] for c in siennes]
        lieux.append(
            {
                "nom": nom,
                "cases": len(siennes),
                "limites": [min(lons), min(lats), max(lons) + pas, max(lats) + pas],
                "exemple": [forte["lon"] + pas / 2, forte["lat"] + pas / 2],
            }
        )
    cadre = surface(shapely.box(zone.lon_min, zone.lat_min, zone.lon_max, zone.lat_max))
    probables = [shape(o["geometry"]) for o in objets]
    verification = dossier / config.lire_reglage("gps")["jours"]["verification"] / "essais.json"
    fiche = json.loads((chemin.parent / f"{ZONE_GPS}.source.json").read_text("utf-8"))
    return {
        "coin": [zone.lon_min, zone.lat_min],
        **{cle: bilan[cle] for cle in ("case_degres", "avions", "part_des_traces", "fond", "temoins", "touches")},
        "grille": marquer_les_doutes(bilan),
        "part_probable": round(surface(shapely.union_all(probables)) / cadre, 3) if probables else 0,
        "part_trop_peu": round(sum(map(surface, inconnues)) / cadre, 3),
        "cases": cases,
        "lieux": lieux,
        "origines": exporter_origines(jour, zone, sortie),
        "essais": json.loads(verification.read_text("utf-8")) if verification.exists() else None,
    }, {"gps": {"nom": "Qualité du GPS des avions", **fiche}}


# --- Le match de l'IA ---


def exporter_ia() -> dict | None:
    """Le résultat de l'examen xView3. Une répétition n'est jamais montrée sur le site."""
    chemin = config.DONNEES / "propre" / "ia" / "xview3" / "match.json"
    if not chemin.exists():
        return None
    match = json.loads(chemin.read_text("utf-8"))
    return {
        **{cle: match["examen"][cle] for cle in ("morceaux", "images", "mer_km2")},
        **{cle: match[cle] for cle in ("gain", "gain_entre", "verdict")},
        "joueurs": [match["examen"]["joueurs"][nom] for nom in ("ia", "cfar")],
    }


# --- Les dossiers ---


def exporter_fusion(jour: date, sources: dict) -> dict | None:
    """La mesure du hasard, pour la page des sources. Les dossiers eux-mêmes restent sur l'ordinateur, dans dossiers.txt."""
    propre = config.DONNEES / "propre" / "fusion"
    chemin = propre / jour.isoformat() / "dossiers.json"
    if not chemin.exists():
        return None
    bilan = json.loads(chemin.read_text("utf-8"))
    essais = propre / "essais_verification.json"
    essais = json.loads(essais.read_text("utf-8")) if essais.exists() else None
    regles = lire_regles()
    lieux = nommer_les_lieux([(d["navires"][0]["lat"], d["navires"][0]["lon"]) for d in bilan["dossiers"]])
    rapports = [fusion_rapport.rediger(d, lieu, regles, bilan["croisement_du_mois"]) for d, lieu in zip(bilan["dossiers"], lieux)]
    hasard = essais["mesures"][f"score_{regles.seuil:g}"]["part_due_au_hasard"] if essais else None
    chemin.with_suffix(".txt").write_text(fusion_rapport.en_texte(rapports, bilan, hasard, sources), "utf-8")
    return {
        "croisement_du_mois": bilan["croisement_du_mois"],
        "ecartes": fusion_rapport.ecartes(bilan["croisement_du_mois"]),
        "essais": essais,
    }


# --- Assemblage ---


def lire_avions(jour: date, zone_nom: str) -> tuple[dict, dict]:
    chemin = config.DONNEES / "propre" / "avions" / jour.isoformat() / f"{zone_nom}_leger.parquet"
    if not chemin.exists():
        raise SystemExit(f"{chemin.name} n'existe pas : lance d'abord panoptes.avions_nettoyer.")
    tableau = pq.read_table(chemin)
    t = {n: tableau[n].to_numpy() for n in ("lat", "lon", "altitude_m", "vitesse_kmh", "au_sol")}
    t["methode"] = tableau["methode"].cast("string").to_numpy()
    t["minute"] = tableau["temps"].cast("int64").to_numpy() // 60_000 % MINUTES
    return t, json.loads(chemin.with_suffix(".source.json").read_text("utf-8"))


def exporter(jour: date, zone_nom: str) -> Path:
    zone = config.lire_zone(zone_nom)
    sortie = config.DONNEES / "web"
    sortie.mkdir(parents=True, exist_ok=True)

    avions, fiche_avions = lire_avions(jour, zone_nom)
    exporter_avions(avions, zone, sortie / "avions")
    comptes = compter_par_tranche(avions)
    signal = minutes_de_signal(avions["lat"], avions["lon"], avions["minute"], zone)
    gris = zones_grises(signal, zone)
    ecrire([objet(gris)], sortie / "gris_ciel.geojson")
    cadre = shapely.box(zone.lon_min, zone.lat_min, zone.lon_max, zone.lat_max)

    cables = config.DONNEES / "propre" / "cables" / f"{zone_nom}_leger"
    fiches_cables = {}
    for nom in ("emodnet", "openstreetmap", "eaux_masquees"):
        shutil.copyfile(cables / f"{nom}.geojson", sortie / f"cables_{nom}.geojson")
        fiches_cables[nom] = json.loads((cables / f"{nom}.source.json").read_text("utf-8"))

    exporter_fond(zone, sortie / "fond")
    navires, fiche_navires = exporter_navires(jour, zone_nom, zone, sortie)
    panoptes, fiches_panoptes = exporter_panoptes(jour, sortie)
    gps, fiche_gps = exporter_gps(jour, zone, sortie)

    ailleurs, fiches_ailleurs = exporter_ailleurs(sortie)

    sources = {"avions": fiche_avions, **fiche_gps, **fiche_navires, **fiches_panoptes, **fiches_cables, **fiches_ailleurs}

    journee = {
        "jour": jour.isoformat(),
        "zone": {"nom": zone.nom, "limites": [zone.lon_min, zone.lat_min, zone.lon_max, zone.lat_max]},
        "avions_par_minute": comptes,
        "altitudes": {"basse": ALTITUDE_BASSE, "haute": ALTITUDE_HAUTE},
        "codage": CODAGE,
        "gris": {
            "case_degres": CASE_DEGRES,
            "signal_min_minutes": SIGNAL_MIN_MINUTES,
            "part_de_la_zone": round(surface(gris) / surface(cadre), 3),
        },
        "gps": gps,
        "navires": navires,
        "panoptes": panoptes,
        "enquetes": exporter_enquetes(jour, sortie),
        "ailleurs": ailleurs,
        "positions": exporter_positions(jour),
        "ia": exporter_ia(),
        "panoptes_autres_jours": bilans_des_autres_jours(jour),
        "fusion": exporter_fusion(jour, sources),
        "sources": sources,
    }
    # Écrit en dernier : si ce fichier existe, tous les autres sont prêts.
    (sortie / "journee.json").write_text(json.dumps(journee, ensure_ascii=False), "utf-8")
    print(f"{sum(comptes["toutes"]):,} points, {journee['gris']['part_de_la_zone']:.0%} de la zone en gris")
    return sortie


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Prépare les fichiers de la carte")
    lecteur.add_argument("jour", type=date.fromisoformat)
    lecteur.add_argument("--zone", default="europe_moyen_orient")
    options = lecteur.parse_args()
    print("Terminé :", exporter(options.jour, options.zone))
