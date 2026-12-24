"""Prépare les câbles pour la carte : un fichier par source, car les licences diffèrent.

Pour chaque câble on garde son nom, son type, son état et sa longueur. On retire
les plus courts, ceux qui sont surtout à terre, et tout ce qui passe dans les
eaux masquées de la zone.

    python -m panoptes.cables_nettoyer
"""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import mapping, shape

from panoptes import config
from panoptes.cables_telecharger import COUCHES_EMODNET, dossier_brut

RAYON_TERRE_KM = 6371.0
PRECISION_DEGRES = 0.005  # environ 500 m : assez pour un globe
PART_A_TERRE_MAX = 0.5
POINTS_DE_COMPARAISON = 20
DISTANCE_DOUBLON_KM = 2.0
PART_DOUBLON = 0.7

# --- Classer : on traduit les mots de chaque source, sans rien deviner ---

ETATS_EMODNET = {
    "inUse": "en_service",
    "ACTIVE": "en_service",
    "CABLES DE TELEFONO OPERATIVOS": "en_service",
    "OutOfUse": "hors_service",
    "ABANDONED": "hors_service",
    "CABLES DE TELEFONO ABANDONADOS": "hors_service",
    "Planned": "prevu",
    "Approved": "prevu",
    "UnderConstruction": "prevu",
    "PRECOMMISSION": "prevu",
}
OSM_TELECOM = {"telephone", "fibre_optic", "fiber_optic", "optical", "telegraph"}
OSM_ELECTRIQUE = {"power", "transmission"}


def classer_emodnet(couche: str, p: dict) -> dict:
    nom = p.get("name") or p.get("name_") or p.get("navn") or p.get("pipe_name")
    etat = ETATS_EMODNET.get(p.get("status")) or ETATS_EMODNET.get(p.get("name")) or "inconnu"
    if couche in ("shomcables", "pcablesshom") and p.get("status") == "4":
        etat = "hors_service"  # code 4 des cartes marines (norme S-57) : « non utilisé »
    if (p.get("dism_year") or "").strip():
        etat = "hors_service"  # une date de démontage est indiquée
    if couche == "cicacables":
        nom = None  # ce champ décrit l'état, ce n'est pas un vrai nom
    return {"nom": nom, "type": COUCHES_EMODNET[couche], "etat": etat}


def classer_osm(t: dict) -> dict | None:
    """Renvoie None si l'objet n'est pas un câble (conduite, zone, chaîne de mouillage)."""
    categorie = t.get("seamark:cable_submarine:category", "")
    if t.get("man_made") == "pipeline" or categorie == "mooring":
        return None
    if t.get("seamark:type") in ("cable_area", "restricted_area"):
        return None

    electrique = categorie in OSM_ELECTRIQUE or "power" in t or "voltage" in t
    telecom = categorie in OSM_TELECOM or any(
        cle.endswith("communication") or cle.startswith("telecom") for cle in t
    )
    genre = {(True, False): "electrique", (False, True): "telecom"}.get((electrique, telecom), "inconnu")

    etat = "inconnu"
    if any(cle.startswith(("construction:", "proposed:")) for cle in t) or t.get("seamark:status") == "preliminary":
        etat = "prevu"
    if (
        t.get("disused") == "yes"
        or t.get("abandoned") == "yes"
        or t.get("seamark:status") == "not_in_use"
        or categorie == "disused"
        or any(cle.startswith(("disused:", "abandoned:", "removed:")) for cle in t)
    ):
        etat = "hors_service"
    return {"nom": t.get("name") or t.get("seamark:name"), "type": genre, "etat": etat}


# --- Géométrie ---


def distance_km(lon1, lat1, lon2, lat2):
    """Distance entre deux points sur une sphère (formule de haversine)."""
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * RAYON_TERRE_KM * np.arcsin(np.sqrt(a))


def morceaux(geometrie) -> list:
    """Les lignes contenues dans une géométrie, sans les points isolés ni les morceaux vides."""
    return [g for g in shapely.get_parts(geometrie) if g.geom_type == "LineString" and not g.is_empty]


def longueur_km(geometrie) -> float:
    total = 0.0
    for ligne in morceaux(geometrie):
        lon, lat = shapely.get_coordinates(ligne).T
        total += distance_km(lon[:-1], lat[:-1], lon[1:], lat[1:]).sum()
    return float(total)


def decouper(geometrie, cadre, masque):
    """Coupe le câble au bord de la zone et retire ce qui passe dans les eaux masquées."""
    coupee = geometrie.intersection(cadre)
    if masque is not None:
        coupee = coupee.difference(masque)
    return shapely.MultiLineString(morceaux(coupee))


def part_a_terre(geometrie, terre) -> float:
    return geometrie.intersection(terre).length / geometrie.length if geometrie.length else 0.0


def repartir_points(geometrie):
    """Une vingtaine de points régulièrement espacés, même si le câble est en morceaux."""
    pas = geometrie.length / POINTS_DE_COMPARAISON
    return np.concatenate(
        [shapely.line_interpolate_point(g, np.arange(0, g.length, pas)) for g in morceaux(geometrie)]
    )


def est_un_doublon(geometrie, arbre: shapely.STRtree) -> bool:
    """Le câble longe-t-il un câble déjà connu ?

    On pose 20 points dessus et on mesure la distance au câble connu le plus proche.
    """
    if not len(arbre.geometries):
        return False
    points = repartir_points(geometrie)
    voisins = arbre.geometries[arbre.nearest(points)]
    bouts = shapely.get_coordinates(shapely.shortest_line(points, voisins)).reshape(-1, 4)
    proches = distance_km(*bouts.T) <= DISTANCE_DOUBLON_KM
    return bool(proches.mean() >= PART_DOUBLON)


# --- Assemblage ---


def lire(nom: str) -> dict:
    return json.loads((dossier_brut() / f"{nom}.json").read_text("utf-8"))


def lire_emodnet():
    for couche in COUCHES_EMODNET:
        for objet in lire(f"emodnet_{couche}")["features"]:
            if objet["geometry"]:
                yield classer_emodnet(couche, objet["properties"]), shape(objet["geometry"])


def lire_osm():
    for objet in lire("openstreetmap")["elements"]:
        infos = classer_osm(objet["tags"])
        if infos and len(objet["geometry"]) >= 2:
            yield infos, shapely.LineString([(p["lon"], p["lat"]) for p in objet["geometry"]])


def trier(cables, cadre, masque, terre, longueur_min: float):
    gardes, bilan = [], Counter()
    for infos, geometrie in cables:
        bilan["lus"] += 1
        geometrie = decouper(geometrie, cadre, masque)
        longueur = longueur_km(geometrie)
        if longueur == 0:
            bilan["hors_zone_ou_masques"] += 1
        elif longueur < longueur_min:
            bilan["trop_courts"] += 1
        elif part_a_terre(geometrie, terre) > PART_A_TERRE_MAX:
            bilan["surtout_a_terre"] += 1
        else:
            bilan["gardes"] += 1
            gardes.append((infos | {"longueur_km": round(longueur, 1)}, geometrie))
    return gardes, dict(bilan)


def marquer_doublons(cables, references) -> None:
    """Compare seulement des câbles de même type ; « inconnu » se compare à tous."""
    # Certains tracés ont un point tous les quelques mètres : les simplifier rend
    # la recherche bien plus rapide, et 500 m d’écart comptent peu pour un seuil de 2 km.
    simples = [(infos["type"], g.simplify(PRECISION_DEGRES)) for infos, g in references]
    arbres = {
        genre: shapely.STRtree([g for autre, g in simples if genre in ("inconnu", autre)])
        for genre in ("telecom", "electrique", "inconnu")
    }
    for infos, geometrie in cables:
        infos["doublon_probable"] = est_un_doublon(geometrie, arbres[infos["type"]])


def ecrire(cables, destination: Path, fiche: dict) -> None:
    objets = []
    for infos, geometrie in cables:
        simple = shapely.set_precision(geometrie.simplify(PRECISION_DEGRES), 0.001)
        objets.append({"type": "Feature", "properties": infos, "geometry": mapping(simple)})
    contenu = {"type": "FeatureCollection", "features": objets}
    destination.write_text(json.dumps(contenu, ensure_ascii=False), "utf-8")
    destination.with_suffix(".source.json").write_text(
        json.dumps(fiche, indent=2, ensure_ascii=False), "utf-8"
    )


def nettoyer(zone_nom: str, reglage_nom: str) -> Path:
    zone = config.lire_zone(zone_nom)
    longueur_min = config.lire_reglage(reglage_nom)["cables_longueur_min_km"]
    cadre = shapely.box(zone.lon_min, zone.lat_min, zone.lon_max, zone.lat_max)
    terre = shapely.union_all([shape(o["geometry"]) for o in lire("terre")["features"]]).intersection(cadre)
    shapely.prepare(terre)

    eaux = []
    for description in config.lire_fichier_zone(zone_nom).get("eaux_masquees", []):
        formes = [shape(o["geometry"]) for o in lire(f"eaux_{description['mrgid']}")["features"]]
        eaux.append((description, shapely.union_all(formes)))
    masque = shapely.union_all([forme for _, forme in eaux]) if eaux else None

    emodnet, bilan_emodnet = trier(lire_emodnet(), cadre, masque, terre, longueur_min)
    osm, bilan_osm = trier(lire_osm(), cadre, masque, terre, longueur_min)
    marquer_doublons(emodnet, [])  # EMODnet sert de référence
    marquer_doublons(osm, emodnet)
    bilan_osm["doublons_probables"] = sum(i["doublon_probable"] for i, _ in osm)

    dossier = config.DONNEES / "propre" / "cables" / f"{zone_nom}_{reglage_nom}"
    dossier.mkdir(parents=True, exist_ok=True)
    fiche_brute = json.loads((dossier_brut() / "source.json").read_text("utf-8"))
    commun = {
        "zone": zone.nom,
        "telecharge_le": fiche_brute["telecharge_le"],
        "modifications": f"découpé à la zone, câbles de moins de {longueur_min} km retirés, "
        "tracés simplifiés à environ 500 m, eaux masquées retirées",
    }
    sources = fiche_brute["sources"]
    ecrire(emodnet, dossier / "emodnet.geojson", sources["emodnet"] | commun | {"bilan": bilan_emodnet})
    ecrire(osm, dossier / "openstreetmap.geojson", sources["openstreetmap"] | commun | {"bilan": bilan_osm})
    ecrire(
        [({"nom": d["nom"], "raison": d["raison"]}, f.simplify(0.01)) for d, f in eaux],
        dossier / "eaux_masquees.geojson",
        sources["eaux_masquees"]
        | {"zone": zone.nom, "modifications": "contour simplifié à environ 1 km"},
    )
    print("EMODnet       ", bilan_emodnet)
    print("OpenStreetMap ", bilan_osm)
    return dossier


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Prépare les câbles pour la carte")
    lecteur.add_argument("--zone", default="europe_moyen_orient")
    lecteur.add_argument("--reglage", default="leger", choices=["leger", "complet"])
    options = lecteur.parse_args()
    print("Terminé :", nettoyer(options.zone, options.reglage))
