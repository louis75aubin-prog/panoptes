"""La zone d'origine du brouillage. Les avions et les brouilleurs fabriqués ici ne servent qu'à tester."""

import json
import shutil
import subprocess
from datetime import date

import numpy as np
import pytest
import shapely

from panoptes import carte_exporter, config, gps_altitude
from panoptes import gps_origine as go
from panoptes import gps_origine_valider as valider
from panoptes.gps_origine import Carte, Vols

ZONE = config.Zone("test", lat_min=44, lat_max=56, lon_min=0, lon_max=18)
CARTE = Carte(ZONE)
VRAI = (50.0, 9.0)
REGLAGES = config.lire_reglage("gps_origine")
JOUR = date.fromisoformat(REGLAGES["jours"]["reglage"])
ESSAIS = config.DONNEES / "propre" / "gps" / REGLAGES["jours"]["verification"] / "essais_origines.json"


@pytest.fixture(scope="module")
def portees():
    return valider.voisinage(CARTE)


def vols_droits(nombre=250, altitude=10_800, graine=0) -> Vols:
    """Des avions qui traversent la zone en ligne droite, une note toutes les 30 secondes."""
    hasard = np.random.default_rng(graine)
    points = 240
    avion = np.repeat(np.arange(nombre), points)
    temps = np.tile(np.arange(points) * 30.0, nombre)
    cap = np.repeat(hasard.uniform(0, 2 * np.pi, nombre), points)
    km = (temps - 3600) * 0.23
    lat = np.repeat(hasard.uniform(45, 55, nombre), points) + km * np.cos(cap) / 111.2
    lon = np.repeat(hasard.uniform(1, 17, nombre), points) + km * np.sin(cap) / 71.5
    return Vols(avion, temps, lat, lon, np.full(len(avion), float(altitude)), np.zeros(len(avion), bool))


def brouiller(vols: Vols, km: float) -> Vols:
    touche = go.distance_km(vols.lat, vols.lon, *VRAI) <= km
    return Vols(vols.avion, vols.temps_s, vols.lat, vols.lon, vols.altitude_m, vols.mauvais | touche)


def un_avion(mauvais, pas=60.0, altitude=10_000.0) -> Vols:
    n = len(mauvais)
    return Vols(np.zeros(n, int), np.arange(n) * pas, np.full(n, 50.2), np.full(n, 9.2), np.full(n, altitude), np.array(mauvais, bool))


def contient(zone, lieu=VRAI) -> bool:
    return bool(zone.ravel()[CARTE.case(np.array([lieu[0]]), np.array([lieu[1]]))[0]])


# --- L'altitude ---


def test_l_altitude_vient_de_la_position_la_plus_proche():
    positions = gps_altitude.reperes(np.array([50.0, 50.0]), np.array([9.0, 9.5]), np.array([100.0, 100.0]))
    notes = gps_altitude.reperes(np.array([50.0, 50.01, 52.0, 50.0]), np.array([9.0, 9.49, 9.0, 9.0]), np.array([104.0, 100.0, 100.0, 400.0]))
    trouve = gps_altitude.associer(notes, positions, np.array([3000.0, 9000.0]))
    assert trouve[:2].tolist() == [3000, 9000]
    assert np.isnan(trouve[2:]).all()  # trop loin, ou trop tard : on ne devine pas
    assert np.isnan(gps_altitude.associer(notes, positions[:0], np.array([]))).all()


# --- Compter les pertes ---


def test_un_gps_qui_revient_un_instant_est_toujours_en_panne():
    court = un_avion([0, 0, 1, 0, 1, 0, 0, 0, 0, 0])
    assert go.sans_clignotement(court).tolist() == [False, False, True, True, True] + [False] * 5
    long = un_avion([1, 0, 0, 0, 0, 0, 1])
    assert go.sans_clignotement(long).tolist() == [True, False, False, False, False, False, True]


def test_une_panne_compte_pour_une_seule_perte():
    pertes, heures = go.relever(un_avion([0] * 60 + [1] * 30), CARTE)
    assert pertes.sum() == 1 and heures.sum() == pytest.approx(1)  # 60 minutes avec un bon GPS, puis une perte
    case, etage = divmod(int(pertes.argmax()), len(go.ALTITUDES_M))
    assert case == CARTE.case(np.array([50.2]), np.array([9.2]))[0] and etage == 4


def test_ce_qu_on_ne_sait_pas_n_est_pas_compte():
    for vols in (un_avion([0, 0, 1], pas=go.TROU_MAX_S + 1), un_avion([0, 0, 1], altitude=np.nan)):
        pertes, heures = go.relever(vols, CARTE)
        assert pertes.sum() == 0 and heures.sum() == 0


# --- Chercher le brouilleur ---


def test_un_avion_bas_voit_moins_loin():
    assert go.horizon_km(500) == pytest.approx(115, abs=2)
    assert go.horizon_km(10_800) == pytest.approx(451, abs=2)


def test_le_gain_demande_beaucoup_de_pertes():
    sans, une, beaucoup = go.gain(np.array([0, 1, 40]), np.array([100.0, 50.0, 40.0]))
    assert sans < 0 and une < go.GAIN_MIN < beaucoup


@pytest.mark.parametrize("km", [120, 250])
def test_la_zone_contient_le_brouilleur(portees, km):
    foyers = go.analyser(brouiller(vols_droits(), km), portees)
    assert len(foyers) == 1
    zone = go.zone_a(foyers[0]["probabilite"], 0.8)
    assert contient(zone)
    assert 80 < go.rayon_km(zone, CARTE) < 200  # large, mais utile


def test_sans_brouilleur_aucune_zone(portees):
    assert go.analyser(vols_droits(), portees) == []


def test_la_zone_s_agrandit_la_ou_aucun_avion_ne_vole(portees):
    vols = brouiller(vols_droits(), 200)
    a_l_ouest = vols.garder(vols.lon < VRAI[1] - 1)
    zones = [go.zone_a(go.analyser(v, portees)[0]["probabilite"], 0.8) for v in (vols, a_l_ouest)]
    assert go.rayon_km(zones[1], CARTE) > 1.1 * go.rayon_km(zones[0], CARTE)
    assert contient(zones[1])


def test_la_zone_n_est_jamais_un_point(portees):
    certain = np.full(len(portees.possibles), -1000.0)
    certain[CARTE.case(np.array([50.2]), np.array([9.2]))[0]] = 0  # un seul endroit possible
    zone = go.zone_a(go.flouter(certain, portees), 0.8)
    assert go.rayon_km(zone, CARTE) > 80


def test_la_zone_prend_les_cases_les_plus_probables():
    probabilite = np.array([[0.5, 0.05], [0.35, 0.1]])
    assert go.zone_a(probabilite, 0.8).tolist() == [[True, False], [True, False]]
    assert go.zone_a(probabilite, 0.95).sum() == 3


# --- Les faux brouilleurs et la mesure ---


def test_un_faux_brouilleur_est_cache_par_la_terre():
    bas, haut = vols_droits(altitude=300), vols_droits(altitude=10_800)
    for graine in range(8):
        dedans, bord = valider.a_portee(bas, *VRAI, np.random.default_rng(graine))
        assert go.distance_km(bas.lat, bas.lon, *VRAI)[dedans].max(initial=0) <= go.horizon_km(300, 50)
        assert (bord <= 1).all()
        assert valider.a_portee(haut, *VRAI, np.random.default_rng(graine))[0].sum() >= dedans.sum()


def test_un_faux_brouilleur_ne_repare_aucun_gps_et_reste_secret():
    vols = brouiller(vols_droits(), 60)
    avant = set(zip(vols.avion[vols.mauvais], vols.temps_s[vols.mauvais]))
    essai, vrais = valider.fabriquer(vols, np.random.default_rng(3), 2, False)
    gardes = set(zip(essai.avion[~essai.mauvais], essai.temps_s[~essai.mauvais]))
    assert len(vrais) == 2 and not avant & gardes
    assert set(Vols.__dataclass_fields__) == {"avion", "temps_s", "lat", "lon", "altitude_m", "mauvais"}  # rien ne trahit l'endroit


@pytest.mark.skipif(not ESSAIS.exists(), reason="essais pas encore lancés")
def test_les_essais_respectent_les_attentes_ecrites_avant():
    essais, attendu = json.loads(ESSAIS.read_text("utf-8")), REGLAGES["attendu"]
    total, rien = essais["total"], essais["sans_brouilleur"]
    assert essais["jour"] == REGLAGES["jours"]["verification"] != REGLAGES["jours"]["reglage"]
    justes, simples = total["justes_80"] / total["zones"], total["simple_justes"] / total["simple_zones"]
    assert justes >= attendu["zones_justes_min"]
    assert justes - simples >= attendu["avance_sur_methode_simple_min"]
    assert total["retrouves"] / total["brouilleurs"] >= attendu["brouilleurs_retrouves_min"]
    assert rien["zones_fausses"] / rien["essais"] <= attendu["zones_fausses_par_essai_max"]
    assert all(total[cle] == sum(c[cle] for c in essais["cas"]) for cle in valider.A_COMPTER)


# --- La carte ---


def test_tous_les_pays_de_la_zone_sont_cites():
    lieux = [("Grand", shapely.box(0, 0, 9, 10), False, 90), ("Petit", shapely.box(9, 0, 9.6, 10), False, 6), ("Ailleurs", shapely.box(20, 0, 21, 1), False, 1)]
    assert carte_exporter.lieux_couverts(shapely.box(0, 0, 10, 10), lieux) == ["Grand", "Petit"]


@pytest.mark.skipif(not (config.DONNEES / "propre" / "gps" / JOUR.isoformat() / "origines.json").exists(), reason="calcul pas encore fait")
def test_la_carte_ne_donne_que_des_zones_larges_et_solides(tmp_path):
    zone = config.lire_zone("europe_moyen_orient")
    origines = carte_exporter.exporter_origines(JOUR, zone, tmp_path)
    formes = json.loads((tmp_path / "gps_origines.geojson").read_text("utf-8"))["features"]
    assert len(formes) == len(origines["foyers"]) > 0
    for numero, (forme, foyer) in enumerate(zip(formes, origines["foyers"])):
        assert forme["properties"] == {"numero": numero} and "Polygon" in forme["geometry"]["type"]
        assert not {"centre", "meilleur", "lat", "lon"} & set(foyer)  # aucun point précis ne sort du moteur
        assert foyer["largeur_km"] >= 160 and foyer["retrouve"] >= go.SOLIDE_MIN * origines["controles"]
        assert foyer["lieux"]


def test_un_jour_sans_calcul_efface_les_anciennes_zones(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    for appel in (carte_exporter.exporter_origines, carte_exporter.exporter_gps):
        (tmp_path / "gps_origines.geojson").write_text("{}")
        appel(JOUR, ZONE, tmp_path)
        assert not (tmp_path / "gps_origines.geojson").exists()


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_les_textes_de_la_page():
    script = """
    import { resumer, texteDeLaZone } from "./web/js/origine.js";
    const zone = { lieux: ["Mer Baltique", "Pologne", "Russie"], largeur_km: 210, pertes: 287, heures: 218.9, retrouve: 20, part_sans_avions: 0.9 };
    const o = { foyers: [zone], fragiles: 1, controles: 20, heures_par_perte_normale: 50, essais: { total: { justes_80: 265, zones: 298 } } };
    console.log(JSON.stringify([texteDeLaZone(zone, o), texteDeLaZone({ ...zone, part_sans_avions: 0.1 }, { ...o, essais: null }, { touches: 16, temoins: 34 }),
      resumer(o), resumer({ foyers: [], fragiles: 0 }), resumer({ foyers: [zone, zone], fragiles: 3 })]));
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    fiche, survolee, une, aucune, deux = json.loads(sortie.stdout.replace("\u00a0", " "))
    assert fiche[0] == "Origine probable"
    lignes = {"La zone touche": "Mer Baltique, Pologne, Russie", "Largeur": "Environ 210 km", "GPS perdus": "1 par 46 min de vol"}
    lignes |= {"En région calme": "Moins d'1 par 50 h", "Retrouvée": "20 fois sur 20", "Avions dedans": "Presque aucun"}
    assert dict(fiche[1]) == lignes
    assert "pas forcément au milieu" in fiche[3] and "juste 89 fois sur 100" in fiche[2] and "ne dit pas qui brouille" in fiche[2]
    assert dict(survolee[1])["Sous ton clic"] == "16 avions touchés sur 34" and "Avions dedans" not in dict(survolee[1])
    assert "fois sur 100" not in survolee[2]  # sans essais, on n'invente pas de score
    assert "la zone d'où vient" in une and "Une autre piste change" in une and "je ne la montre pas" in une
    assert aucune == "Aucune zone d'origine assez sûre ce jour-là."
    assert "les 2 zones" in deux and "3 autres pistes changent" in deux
    for texte in (fiche[2], une, deux):
        assert "illégal" not in texte and "coupable" not in texte
