import zipfile
from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest
from test_radar import VUE

from panoptes import ais_nettoyer as ais
from panoptes import config
from panoptes.cotes import METRES_PAR_DEGRE

JOUR = date(2026, 11, 24)
ZONE = config.Zone("test", lat_min=54, lat_max=57, lon_min=10, lon_max=15)

# Messages inventés, avec les vraies colonnes du fichier danois. Le nom et l'indicatif ne sont jamais lus.
ENTETE = "# Timestamp,Type of mobile,MMSI,Latitude,Longitude,SOG,COG,Heading,Name,Ship type,Width,Length,A,B,C,D"
LIGNES = [
    "24/11/2026 00:01:00,Class A,222,55.2,12.0,10,90,90,NOM SECRET,Cargo,20,100,80,20,10,10",
    "24/11/2026 00:00:00,Class A,222,55.1,12.0,10,90,90,NOM SECRET,Undefined,20,100,80,20,10,10",
    "24/11/2026 00:00:00,Class A,222,55.1,12.0,10,90,90,NOM SECRET,Undefined,20,100,80,20,10,10",
    "24/11/2026 00:00:30,Class B,111,56.0,11.0,,,,,Sailing,,,,,,",
    "24/11/2026 00:00:30,Base Station,333,56.0,11.0,,,,,,,,,,,",
    "24/11/2026 00:00:30,Class A,444,10.0,11.0,,,,,,,,,,,",
    "25/11/2026 00:00:00,Class A,222,55.3,12.0,10,90,90,NOM SECRET,Cargo,20,100,80,20,10,10",
]


@pytest.fixture
def archive(tmp_path):
    chemin = tmp_path / "ais.zip"
    with zipfile.ZipFile(chemin, "w") as z:
        z.writestr("jour.csv", "\n".join([ENTETE, *LIGNES]) + "\n")
    return chemin


def test_seulement_les_navires_du_jour_et_de_la_zone(archive):
    t = ais.charger(archive, ZONE, JOUR)
    assert t["MMSI"].tolist() == [111, 222, 222]  # trié, sans doublon, sans station à terre
    assert t["temps"].tolist() == [30, 0, 60]
    assert "Name" not in t


def test_l_heure_en_secondes():
    assert ais.secondes(np.array([b"24/11/2026 16:52:33"])).tolist() == [16 * 3600 + 52 * 60 + 33]


def test_position_entre_deux_messages():
    temps, lat, lon = np.array([0, 100]), np.array([55.0, 55.1]), np.array([12.0, 12.2])
    assert ais.position(temps, lat, lon, 50) == pytest.approx((55.05, 12.1))


@pytest.mark.parametrize("temps, instant", [([0, 1000], 100), ([0, 1000], 900), ([0, 100], 101), ([50, 100], 0)])
def test_on_ne_devine_pas_une_position(temps, instant):
    assert ais.position(np.array(temps), np.zeros(2), np.zeros(2), instant) is None


def test_vitesse_mesuree_sur_les_positions():
    temps = np.arange(0, 601, 10)
    lat = 55 + temps * 5 / METRES_PAR_DEGRE  # 5 m/s vers le nord
    est, nord = ais.vitesse(temps, lat, np.full(len(temps), 12.0), 300)
    assert (est, nord) == pytest.approx((0, 5))


def un_trajet(vitesses_nd, pas=10):
    """Un navire qui va vers le nord : une vitesse par message, en nœuds."""
    temps = np.arange(len(vitesses_nd)) * pas
    metres = np.r_[0, np.cumsum(vitesses_nd[:-1])] * pas * ais.NOEUD_M_S
    return temps, 55 + metres / METRES_PAR_DEGRE, np.full(len(temps), 12.0)


def test_une_position_repetee_en_route_est_ecartee():
    temps, lat, lon = un_trajet([10] * 30)
    lat[10:15] = lat[10]  # l'AIS répète 4 fois la même position, puis rattrape son retard
    vraies = ais.vraies_positions(temps, lat, lon)
    assert np.flatnonzero(~vraies).tolist() == [11, 12, 13, 14]
    assert ais.duree_figee(temps, vraies, 125) == 50
    assert ais.duree_figee(temps, vraies, 55) == 0
    assert ais.vitesse(temps[vraies], lat[vraies], lon[vraies], 125)[1] == pytest.approx(10 * ais.NOEUD_M_S)


@pytest.mark.parametrize("vitesses", [[0] * 30, [10] * 10 + [0] * 20, [10] * 10 + [0] * 10 + [5] * 10])
def test_un_navire_arrete_garde_ses_messages(vitesses):
    """À l'ancre toute la journée, à l'arrivée, ou pendant une escale : la position répétée est la bonne."""
    assert ais.vraies_positions(*un_trajet(vitesses, pas=60)).all()


def test_la_vitesse_annoncee_juge_la_regle():
    temps, lat, lon = un_trajet([10] * 30)
    lat[10:15] = lat[10]
    t = {"MMSI": np.ones(30), "temps": temps, "Latitude": lat, "Longitude": lon, "SOG": np.full(30, 10.5)}
    assert ais.juger_les_repetitions(t) == {"longues": 1, "confirmees_par_la_vitesse": 1, "annoncees_a_l_arret": 0}
    t["SOG"][10:15] = 0  # le navire dit qu'il était arrêté : la règle s'est trompée
    assert ais.juger_les_repetitions(t) == {"longues": 1, "confirmees_par_la_vitesse": 0, "annoncees_a_l_arret": 1}


def test_le_milieu_du_navire_et_pas_son_antenne():
    lat, lon = ais.centre_du_navire(55.0, 12.0, 0, 100, 0, 10, 10)  # antenne à l'arrière, cap au nord
    assert (lat - 55) * METRES_PAR_DEGRE == pytest.approx(50)
    assert lon == pytest.approx(12)
    lat, lon = ais.centre_du_navire(55.0, 12.0, 90, 100, 0, 10, 10)  # cap à l'est
    assert lat == pytest.approx(55)
    assert (lon - 12) * METRES_PAR_DEGRE * np.cos(np.radians(55)) == pytest.approx(50)
    assert ais.centre_du_navire(55.0, 12.0, 511, 100, 0, 10, 10) == (55.0, 12.0)  # 511 = cap inconnu


def test_type_de_navire():
    assert ais.type_de_navire(np.array(["Undefined", "", "Tanker"])) == "cargo"
    assert ais.type_de_navire(np.array(["Sailing"])) == "plaisance"
    assert ais.type_de_navire(np.array(["Undefined"])) == "inconnu"


def test_une_longueur_nulle_est_inconnue():
    assert ais.sans_trou(0) is None
    assert ais.sans_trou(float("nan")) is None
    assert ais.sans_trou(99.6) == 100


# --- Où le radar devrait voir un navire ---

# Une image toute simple : la colonne avance vers l'est, la ligne vers le nord, 10 m par pixel.
PAR_LON = METRES_PAR_DEGRE * np.cos(np.radians(55)) / 10
GEO = SimpleNamespace(
    lignes=16_001,
    colonnes=26_000,
    vers_image=lambda lon, lat: ((np.asarray(lat) - 55) * METRES_PAR_DEGRE / 10, (np.asarray(lon) - 12) * PAR_LON),
    vers_terre=lambda l, c: (np.asarray(c) / PAR_LON + 12, np.asarray(l) * 10 / METRES_PAR_DEGRE + 55),
)


def un_navire(vitesse_est: float) -> dict:
    temps = np.arange(59_000, 61_000, 10)
    vide = np.full(len(temps), np.nan)
    return {
        "MMSI": np.full(len(temps), 123456789),
        "temps": temps,
        "Latitude": np.full(len(temps), 55.1),
        "Longitude": 13 + (temps - 60_010) * vitesse_est / 10 / PAR_LON,
        "Ship type": np.full(len(temps), "Cargo"),
        **{n: vide for n in ("Heading", "A", "B", "C", "D", "Length", "Width")},
    }


def test_le_radar_decale_un_navire_qui_s_eloigne():
    (arrete,) = ais.navires_a_l_heure_de_l_image(un_navire(0), GEO, VUE)
    (parti,) = ais.navires_a_l_heure_de_l_image(un_navire(10), GEO, VUE)
    assert arrete["decalage_m"] == 0
    assert parti["ligne_radar"] < arrete["ligne_radar"] - 40  # plus de 400 m
    assert parti["vitesse_noeuds"] == pytest.approx(19.4, abs=0.1)
    assert "123456789" not in str(parti)


def test_c_est_la_place_dans_l_image_qui_compte_au_bord():
    """L'effet Doppler fait sortir du cadre un navire qui y était, et entrer un navire qui n'y était pas."""
    t = un_navire(10)  # son image recule de plus de 400 m, donc de 40 lignes
    t["Latitude"][:] = 55 + 200 / METRES_PAR_DEGRE  # 20 lignes après le début de l'image
    assert ais.navires_a_l_heure_de_l_image(t, GEO, VUE) == []
    t["Latitude"][:] = 55 + (GEO.lignes + 20) * 10 / METRES_PAR_DEGRE  # 20 lignes après la fin
    assert len(ais.navires_a_l_heure_de_l_image(t, GEO, VUE)) == 1


def test_un_navire_a_l_ais_fige_a_une_position_incertaine():
    t = un_navire(5)
    juste = t["Longitude"].copy()
    (avant,) = ais.navires_a_l_heure_de_l_image(t, GEO, VUE)
    assert avant["incertitude_m"] == 0
    debut = int(np.searchsorted(t["temps"], (VUE.debut_s + VUE.fin_s) / 2)) - 30
    t["Longitude"][debut : debut + 60] = juste[debut]  # figé pendant 10 minutes autour de l'image
    (fige,) = ais.navires_a_l_heure_de_l_image(t, GEO, VUE)
    assert fige["incertitude_m"] == 600  # 60 m par minute
    assert fige["lon"] == pytest.approx(avant["lon"], abs=1e-3)  # et non la vieille position, 1,5 km plus loin
    assert fige["vitesse_noeuds"] == pytest.approx(avant["vitesse_noeuds"], abs=0.1)


def test_une_vitesse_impossible_est_ecartee():
    assert ais.navires_a_l_heure_de_l_image(un_navire(100), GEO, VUE) == []


# --- Là où l'AIS est fiable ---


def test_carte_de_fiabilite():
    def navire(numero, lat, pas):
        temps = np.arange(0, 7201, pas)
        plein = np.ones(len(temps))
        return {"MMSI": numero * plein, "temps": temps, "Latitude": lat * plein, "Longitude": 12.1 * plein, "SOG": 10 * plein}

    groupes = [navire(1, 55.05, 60), navire(2, 55.55, 600)]
    t = {n: np.concatenate([g[n] for g in groupes]) for n in groupes[0]}
    suivi, perdu = ais.carte_de_fiabilite(t)
    assert suivi["fiable"] and suivi["part_suivie"] == 1
    assert not perdu["fiable"] and perdu["part_suivie"] == 0
