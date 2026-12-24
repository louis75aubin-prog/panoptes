import json
from datetime import date

import pytest

from panoptes import config
from panoptes import navires_nettoyer as nav

JOUR = date(2026, 12, 10)
ZONE = config.Zone("test", lat_min=50, lat_max=60, lon_min=0, lon_max=10)

# Lignes inventées pour les tests, avec les colonnes décrites par GFW
ENTETE = "scene_id,timestamp,lat,lon,presence_score,length_m,mmsi,matching_score,fishing_score,matched_category"
LIGNES = [
    "S1,2026-12-09 23:59:59 UTC,55.0,5.0,0.99,100,111111111,1.0,0.1,cargo",
    "S1,2026-12-10 05:42:11 UTC,55.12345,5.0,0.99,99.6,222222222,1.0,0.1,cargo",
    "S1,2026-12-10 05:42:11 UTC,55.2,5.1,0.80,31.2,333333333,0.0001,0.9,unmatched",
    "S1,2026-12-10 05:42:11 UTC,55.3,5.2,0.75,20,,,0.5,noisy_vessel",
    "S2,2026-12-10 06:00:00 UTC,10.0,5.0,0.99,50,444444444,1.0,0.1,fishing",
    "S1,2026-12-11 00:00:00 UTC,55.0,5.0,0.99,100,555555555,1.0,0.1,cargo",
]


@pytest.fixture
def detections(tmp_path):
    chemin = tmp_path / "sar_vessel_detections_pipev5_20261218.csv"
    chemin.write_text("\n".join([ENTETE, *LIGNES]) + "\n")
    return chemin


def test_seulement_le_jour_et_la_zone(detections):
    objets, comptes = nav.garder_detections(nav.lire_jour(detections, nav.COLONNES_DETECTIONS, JOUR), ZONE)
    assert comptes == {"monde": 4, "avec_ais": 2, "sans_ais": 1}
    assert [o["properties"] for o in objets] == [
        {"ais": True, "type": "cargo", "longueur_m": 100, "minute": 342},
        {"ais": False, "type": "inconnu", "longueur_m": 31, "minute": 342},
        {"ais": True, "type": "inconnu", "longueur_m": 20, "minute": 342},
    ]
    assert objets[0]["geometry"]["coordinates"] == [5.0, 55.123]


def test_un_morceau_sans_ligne_du_jour_ne_bloque_pas(detections, monkeypatch):
    monkeypatch.setattr(nav, "BLOC_OCTETS", 250)  # le fichier est alors lu en plusieurs morceaux
    assert len(list(nav.lire_jour(detections, nav.COLONNES_DETECTIONS, JOUR))) == 4
    assert list(nav.lire_jour(detections, nav.COLONNES_DETECTIONS, date(2026, 12, 25))) == []


def test_l_identite_des_navires_n_est_jamais_lue(detections):
    lignes = list(nav.lire_jour(detections, nav.COLONNES_DETECTIONS, JOUR))
    assert not any("mmsi" in ligne for ligne in lignes)
    assert "222222222" not in json.dumps(lignes)


def test_tous_les_types_du_vrai_fichier_sont_connus():
    # Relevés dans sar_vessel_detections_pipev5_202611.csv (mois entier, monde entier)
    vrais = "cargo other_non_fishing fishing passenger gear inactive carrier insufficient_data"
    vrais += " seismic_vessel bunker noisy_vessel support"
    assert all(nav.classer(mot)["ais"] for mot in vrais.split())
    assert nav.classer("unmatched") == {"ais": False, "type": "inconnu"}


def test_un_type_nouveau_arrete_le_programme():
    with pytest.raises(KeyError):
        nav.classer("submarine")


@pytest.mark.parametrize("instant", ["2026-12-10 05:42:11 UTC", "2026-12-10T05:42:11.123Z", "2026-12-10 05:42:11+00:00"])
def test_minute_du_jour(instant):
    assert nav.minute_du_jour(instant) == 342


def test_passages_decoupes_a_la_zone():
    lignes = [
        {"start_time": "2026-12-10 05:42:00", "footprint_wkt": "POLYGON ((-5 52, 2 52, 2 54, -5 54, -5 52))"},
        {"start_time": "2026-12-10 07:00:00", "footprint_wkt": "POLYGON ((20 52, 22 52, 22 54, 20 54, 20 52))"},
    ]
    passages = nav.garder_passages(lignes, ZONE)
    assert len(passages) == 1 and passages[0]["properties"] == {"minute": 342}
    from shapely.geometry import shape

    assert shape(passages[0]["geometry"]).bounds == (0, 52, 2, 54)


def test_choisir_le_bon_fichier(tmp_path):
    def creer(*noms):
        for nom in noms:
            (tmp_path / nom).touch()

    creer("sar_vessel_detections_pipev5_202611.csv", "sar_vessel_detections_pipev5_20261209.csv")
    with pytest.raises(SystemExit):  # novembre, et un mois en cours arrêté avant le 10
        nav.choisir_fichier(nav.DETECTIONS, JOUR, tmp_path)
    creer("sar_vessel_detections_pipev5_20261218.csv", "sar_detections_footprints_20261218.csv")
    assert nav.choisir_fichier(nav.DETECTIONS, JOUR, tmp_path).name == "sar_vessel_detections_pipev5_20261218.csv"
    creer("sar_vessel_detections_pipev5_202612.csv")  # le mois complet passe avant
    assert nav.choisir_fichier(nav.DETECTIONS, JOUR, tmp_path).name == "sar_vessel_detections_pipev5_202612.csv"
