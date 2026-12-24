"""Les câbles fabriqués ici servent seulement à tester le code."""

import json

import pytest
import shapely
from shapely.geometry import LineString, shape

from panoptes import cables_nettoyer as net
from panoptes import config

CADRE = shapely.box(0, 50, 10, 60)
RIEN = shapely.Polygon()


# --- Classement ---


@pytest.mark.parametrize(
    "couche, champs, attendu",
    [
        ("bshcontiscables", {"name_": "AC 1", "status": "OutOfUse"}, ("AC 1", "telecom", "hors_service")),
        ("cicacables", {"name": "CABLES DE TELEFONO OPERATIVOS"}, (None, "telecom", "en_service")),
        ("pcablesnve", {"navn": "Horten", "driftsatta": 2009}, ("Horten", "electrique", "inconnu")),
        ("shomcables", {"status": "4"}, (None, "telecom", "hors_service")),
        ("sigcables", {"name": "CC5", "status": "1", "dism_year": " "}, ("CC5", "telecom", "inconnu")),
        ("sigcables", {"name": "X", "status": "1", "dism_year": "31/12/1999"}, ("X", "telecom", "hors_service")),
    ],
)
def test_classement_emodnet(couche, champs, attendu):
    assert tuple(net.classer_emodnet(couche, champs).values()) == attendu


@pytest.mark.parametrize(
    "etiquettes, attendu",
    [
        ({"power": "cable"}, ("electrique", "inconnu")),
        ({"seamark:cable_submarine:category": "fibre_optic"}, ("telecom", "inconnu")),
        ({"communication": "line", "disused": "yes"}, ("telecom", "hors_service")),
        ({"disused:communication": "line"}, ("telecom", "hors_service")),
        ({"seamark:status": "preliminary"}, ("inconnu", "prevu")),
        ({"seamark:type": "cable_submarine"}, ("inconnu", "inconnu")),
        ({"power": "cable", "communication": "line"}, ("inconnu", "inconnu")),  # contradictoire
    ],
)
def test_classement_osm(etiquettes, attendu):
    infos = net.classer_osm(etiquettes)
    assert (infos["type"], infos["etat"]) == attendu


@pytest.mark.parametrize(
    "etiquettes",
    [
        {"man_made": "pipeline"},
        {"seamark:type": "cable_area"},
        {"seamark:cable_submarine:category": "mooring"},
    ],
)
def test_ce_qui_n_est_pas_un_cable_est_retire(etiquettes):
    assert net.classer_osm(etiquettes) is None


# --- Géométrie ---


def test_longueur_d_un_degre_de_latitude():
    assert net.longueur_km(LineString([(5, 50), (5, 51)])) == pytest.approx(111.2, abs=0.1)


def test_un_degre_de_longitude_est_plus_court_au_nord():
    assert net.longueur_km(LineString([(5, 60), (6, 60)])) == pytest.approx(55.6, abs=0.1)


def test_decoupe_au_bord_et_dans_les_eaux_masquees():
    cable = LineString([(-5, 55), (10, 55)])
    masque = shapely.box(4, 54, 6, 56)
    assert net.decouper(cable, CADRE, None).bounds == (0, 55, 10, 55)
    resultat = net.decouper(cable, CADRE, masque)
    assert len(resultat.geoms) == 2
    assert resultat.intersection(masque).length == 0


def test_tri_et_bilan():
    infos = {"nom": None, "type": "telecom", "etat": "inconnu"}
    cables = [
        (infos, LineString([(1, 51), (1, 52)])),  # gardé
        (infos, LineString([(1, 51), (1, 51.01)])),  # environ 1 km : trop court
        (infos, LineString([(20, 51), (20, 52)])),  # hors zone
        (infos, LineString([(8, 51), (8, 52)])),  # à terre
    ]
    gardes, bilan = net.trier(cables, CADRE, None, shapely.box(7, 50, 10, 60), longueur_min=5)
    assert len(gardes) == 1
    assert bilan == {"lus": 4, "gardes": 1, "trop_courts": 1, "hors_zone_ou_masques": 1, "surtout_a_terre": 1}


@pytest.mark.parametrize(
    "decalage_lat, type_osm, attendu",
    [
        (0.005, "telecom", True),  # environ 500 m à côté
        (0.005, "inconnu", True),
        (0.005, "electrique", False),  # deux types différents : deux câbles différents
        (0.5, "telecom", False),  # environ 55 km plus loin
    ],
)
def test_doublons(decalage_lat, type_osm, attendu):
    connu = [({"type": "telecom"}, LineString([(1, 55), (5, 55)]))]
    osm = [({"type": type_osm}, LineString([(1, 55 + decalage_lat), (5, 55 + decalage_lat)]))]
    net.marquer_doublons(osm, connu)
    assert osm[0][0]["doublon_probable"] is attendu


# --- Contrôles sur les vraies données (ignorés si elles ne sont pas téléchargées) ---

PROPRE = config.DONNEES / "propre" / "cables" / "europe_moyen_orient_leger"
avec_donnees = pytest.mark.skipif(not PROPRE.exists(), reason="données non téléchargées")


@avec_donnees
def test_reel_longueurs_comparees_a_celles_de_la_source():
    """La couche espagnole publie la longueur de chaque tracé, en mètres.

    On ne compare pas avec la couche française : elle donne la longueur du câble
    entier, alors que certains de ses tracés sont incomplets.
    """
    for objet in net.lire("emodnet_cicacables")["features"]:
        publiee = float(objet["properties"]["length"]) / 1000
        assert net.longueur_km(shape(objet["geometry"])) == pytest.approx(publiee, rel=0.01)


@avec_donnees
@pytest.mark.parametrize("nom", ["emodnet", "openstreetmap"])
def test_reel_zone_et_eaux_masquees(nom):
    zone = config.lire_zone("europe_moyen_orient")
    cadre = shapely.box(zone.lon_min, zone.lat_min, zone.lon_max, zone.lat_max)
    masque = shape(net.lire("eaux_5668")["features"][0]["geometry"])
    objets = json.loads((PROPRE / f"{nom}.geojson").read_text("utf-8"))["features"]
    formes = [shape(o["geometry"]) for o in objets]
    assert len(formes) > 100
    assert all(cadre.covers(f) for f in formes)
    # La simplification peut faire déborder un tracé de quelques centaines de mètres.
    interieur = masque.buffer(-0.01)
    assert not any(f.intersects(interieur) for f in formes)
    assert {o["properties"]["type"] for o in objets} <= {"telecom", "electrique", "inconnu"}
