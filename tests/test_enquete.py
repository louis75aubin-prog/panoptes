"""Le moteur de ré-identification : bateaux imaginaires, probabilités et essais."""

import json
import shutil
import subprocess
import tomllib
from datetime import date

import numpy as np
import pyarrow as pa
import pytest

from panoptes import carte_exporter, config, enquete_lancer, enquete_simuler, enquete_valider, gps_juger, traces
from panoptes.enquete_comparer import Reglages, densite, ligne_droite, longueur_attendue, partager, poids_de_la_taille
from panoptes.enquete_simuler import CASES, PAS_S, Etats, Exemples, case, etats_a, simuler, vers_degres, vers_km

HASARD = np.random.default_rng(0)
MER = np.zeros(CASES, bool)


def etats(*lignes) -> Etats:
    return Etats(*np.array(lignes, float).T)


def route_vers_l_est(kmh: float = 20.0) -> Exemples:
    """De vrais navires qui vont tous vers l'est, sur une bande de 200 km."""
    x = np.arange(500, 700, 0.5)
    debut = Etats(x, np.full(len(x), 6300.0), np.full(len(x), kmh), np.zeros(len(x)))
    fin = Etats(x + kmh * PAS_S / 3600, debut.y, debut.vx, debut.vy)
    return Exemples.creer(debut, fin)


def test_les_kilometres_et_les_degres_se_repondent():
    lat, lon = vers_degres(*vers_km(56.1, 10.9))
    assert (lat, lon) == pytest.approx((56.1, 10.9))


def test_un_bateau_imaginaire_suit_la_route_des_vrais():
    fin, pas = simuler(etats((510, 6300, 20, 0)), [3600], route_vers_l_est(), MER, HASARD, 50)
    assert fin.x == pytest.approx(530, abs=0.01)
    assert fin.y == pytest.approx(6300, abs=0.01)
    assert len(pas) == 7  # le départ, puis un état toutes les 10 minutes


def test_il_garde_sa_propre_vitesse():
    fin, _ = simuler(etats((510, 6300, 24, 0)), [3600], route_vers_l_est(20), MER, HASARD, 50)
    assert fin.x == pytest.approx(534, abs=0.1)


def test_le_dernier_pas_peut_etre_incomplet():
    fin, _ = simuler(etats((510, 6300, 20, 0)), [900], route_vers_l_est(), MER, HASARD, 10)
    assert fin.x == pytest.approx(515, abs=0.01)


def test_un_bateau_imaginaire_a_terre_est_remplace():
    avant = Etats(*(np.zeros(4) for _ in range(4)))
    x, y = vers_km(np.full(4, 56.5), np.array([5.0, 5.0, 9.0, 5.0]))
    apres = Etats(x, y, np.ones(4), np.ones(4))
    terre = MER.copy()
    terre[case(x[2:3], y[2:3])] = True
    suite = enquete_simuler.remplacer_les_echoues(avant, apres, terre, 4, HASARD)
    assert suite.x == pytest.approx(x[0])


def test_si_tous_sont_a_terre_ils_restent_ou_ils_etaient():
    x, y = vers_km(np.full(3, 56.5), np.full(3, 9.0))
    avant = Etats(x - 5, y, np.ones(3), np.ones(3))
    terre = MER.copy()
    terre[case(x, y)] = True
    suite = enquete_simuler.remplacer_les_echoues(avant, Etats(x, y, avant.vx, avant.vy), terre, 3, HASARD)
    assert suite.x == pytest.approx(x - 5)


def test_les_exemples_ne_viennent_jamais_du_jour_de_l_enquete(tmp_path, monkeypatch):
    monkeypatch.setattr(traces, "chemin", lambda jour: tmp_path / f"{jour}.npz")
    for j in (19, 20, 23, 24, 29):
        (tmp_path / f"2026-11-{j}.npz").touch()
    assert enquete_simuler.jours_d_exemple(date(2026, 11, 24)) == [date(2026, 11, j) for j in (19, 20, 29)]
    assert enquete_simuler.jours_d_exemple(date(2026, 11, 20)) == [date(2026, 11, j) for j in (23, 24, 29)]


def test_les_probabilites_font_cent_pour_cent():
    p = partager(HASARD.random((5, 8)) * 10, np.full(5, 0.3))
    assert p.shape == (5, 9)
    assert p.sum(axis=1) == pytest.approx(1)
    assert p[:, :-1].sum(axis=0).max() <= 1.001  # un point ne sert qu'une fois


def test_un_point_convoite_par_deux_navires():
    """Le premier navire n'a que ce point. Le second a aussi un autre choix : il le prend."""
    p = partager(np.array([[100.0, 0.0], [100.0, 100.0]]), np.array([0.1, 0.1]))
    assert p[0, 0] > 0.9
    assert p[1, 1] > 0.9


def test_sans_candidat_la_reponse_est_aucun():
    assert partager(np.zeros((2, 0)), np.ones(2)) == pytest.approx(np.ones((2, 1)))


def test_la_densite_totale_vaut_un():
    """En additionnant la densité partout, on doit retrouver un navire entier, ni plus ni moins."""
    axe = np.arange(-6000, 6000, 100.0)
    l, c = (g.ravel() for g in np.meshgrid(axe, axe))
    d = densite(HASARD.normal(0, 200, 300), HASARD.normal(0, 200, 300), l, c, 0.0, 0.0, 1.0, Reglages())
    assert d.sum() * 1.0 == pytest.approx(1, abs=0.02)  # une case tous les 100 pixels : 1 km²


def test_la_bonne_taille_pese_plus_lourd():
    r = Reglages()
    attendue = longueur_attendue(150, r)
    bonne, trop_petite = poids_de_la_taille(np.array([attendue, 40.0]), 150, r)
    assert bonne > 1 > trop_petite


def test_la_methode_simple_prolonge_en_ligne_droite():
    points_l, points_c = np.array([0.0, 2000.0]), np.array([1000.0, 0.0])
    assert ligne_droite(0, 0, 0, 1000, 1, points_l, points_c, 5) == 0
    assert ligne_droite(0, 0, 0, -1000, 1, points_l, points_c, 5) == -1  # rien à moins de 5 km


def traces_simples() -> traces.Traces:
    n = 61
    bloc = {
        "seconde": np.arange(n) * 60,
        "lat": np.full(n, 56.0, np.float32),
        "lon": np.linspace(10, 10.3, n).astype(np.float32),
        "noeuds": np.full(n, 10, np.float32),
        "route": np.full(n, 90, np.float32),
        "longueur": np.full(n, 120, np.float32),
        "type": np.full(n, traces.NOMS_TYPES.index("cargo"), np.uint8),
        "mmsi": np.full(n, 219000001),
    }
    return traces.ranger([bloc], np.random.default_rng(1))


def test_les_traces_ne_gardent_aucun_numero_de_navire():
    t = traces_simples()
    assert "mmsi" not in vars(t)
    assert all(219000001 not in np.asarray(v).ravel().tolist() for v in vars(t).values())
    assert t.types.tolist() == ["cargo"] and t.longueurs.tolist() == [120]


def test_les_traces_ne_gardent_pas_les_particuliers():
    t = traces.Traces(
        *(np.arange(6, dtype=float) for _ in range(5)),
        debuts=np.array([0, 2, 3, 6]),
        types=np.array(["cargo", "plaisance", "peche"]),
        longueurs=np.array([100, 40, 14.0]),
    )
    reste = traces.sans_les_particuliers(t)
    assert reste.types.tolist() == ["cargo"]
    assert reste.debuts.tolist() == [0, 2] and reste.seconde.tolist() == [0, 1]


def test_la_vitesse_vient_des_positions():
    e, fiable = etats_a(traces_simples(), 0, [1800, 99_999])
    assert fiable.tolist() == [True, False]
    assert np.hypot(e.vx[0], e.vy[0]) == pytest.approx(0.3 * 111.195 * np.cos(np.radians(56.25)), rel=0.01)


def test_les_types_deviennent_des_numeros():
    textes = pa.chunked_array([["Fishing", None, "Sailing", "Tanker", "Tug"]])
    noms = [traces.NOMS_TYPES[i] for i in traces.numeros_des_types(textes)]
    assert noms == ["peche", "inconnu", "plaisance", "cargo", "autre"]
    assert traces.type_le_plus_frequent(np.array([0, 0, 0, 5])) == "peche"


# --- Les vrais signaux interrompus ---


def test_un_signal_interrompu_est_celui_d_un_navire_en_route():
    """Trois navires se taisent 1 h avant l'image : un en route, un à l'arrêt, et un qui parle encore."""
    s = np.arange(0, 3601, 60, dtype=float)
    est = 10 + s / 3600 * 0.3  # environ 19 km/h
    colonnes = [(s, est), (s, np.full(len(s), 10.0)), (np.r_[s, 7000.0], np.r_[est, 10.6])]
    seconde, lon = (np.concatenate([c[i] for c in colonnes]) for i in (0, 1))
    debuts = np.cumsum([0] + [len(c[0]) for c in colonnes])
    n = debuts[-1]
    t = traces.Traces(seconde, np.full(n, 55.0), lon, np.zeros(n), np.zeros(n), debuts, np.array(["cargo"] * 3), np.full(3, 90.0))
    navires, departs, silences, retours = enquete_lancer.silencieux(t, 7200.0)
    assert navires.tolist() == [0]
    assert enquete_lancer.vraie_longueur(departs.vx[0], departs.vy[0], departs.y[0]) == pytest.approx(19.13, abs=0.05)
    assert silences.tolist() == [3600.0] and retours == [None]


def test_le_moteur_ne_regarde_jamais_les_messages_d_apres():
    s = np.r_[np.arange(0, 3601, 60), 9000.0]
    lon = np.r_[10 + np.arange(61) / 60 * 0.3, 12.0]
    n = len(s)
    t = traces.Traces(s, np.full(n, 55.0), lon, np.zeros(n), np.zeros(n), np.array([0, n]), np.array(["cargo"]), np.array([90.0]))
    _, avec, _, retours = enquete_lancer.silencieux(t, 7200.0)
    _, sans, _, _ = enquete_lancer.silencieux(enquete_lancer.traces_jusqu_a(t, 0, 60), 7200.0)
    assert retours == [9000]
    assert avec.x == pytest.approx(sans.x) and avec.vx == pytest.approx(sans.vx)


@pytest.mark.parametrize(
    "probabilites, reponse",
    [([0.85, 0.05, 0.10], "point"), ([0.05, 0.10, 0.85], "aucun"), ([0.70, 0.10, 0.20], "ne_sait_pas")],
)
def test_sous_80_pour_cent_le_moteur_ne_sait_pas(probabilites, reponse):
    assert enquete_lancer.conclure(np.array(probabilites)) == reponse


def test_l_avis_de_gfw_vient_de_la_meme_heure_et_du_meme_endroit():
    def detection(lon, minute):
        proprietes = {"ais": True, "type": "cargo", "longueur_m": 100, "minute": minute}
        return {"properties": proprietes, "geometry": {"coordinates": [lon, 55.0]}}

    enquete = {"minute_image": 340, "candidats": [{"lat": 55.0, "lon": 10.0}, {"lat": 55.0, "lon": 11.0}, {"lat": 55.0, "lon": 12.0}]}
    enquete_lancer.ajouter_l_avis_de_gfw([enquete], [detection(10.001, 340), detection(11.0, 1000), detection(12.1, 340)])
    assert ["avis_gfw" in c for c in enquete["candidats"]] == [True, False, False]


# --- Mesurer ---


def essai(p, juste, aucun=False, droite=False):
    return {"heures": 1.0, "presente": not aucun, "p_reponse": p, "juste": juste, "repond_aucun": aucun, "droite_juste": droite}


def test_le_bilan_compte_les_bonnes_reponses():
    m = enquete_valider.mesurer([essai(0.8, True), essai(0.8, True, droite=True), essai(0.8, False), essai(0.3, False), essai(0.95, True, aucun=True)])
    assert m["par_duree"]["1 h"]["moteur"] == {"justes": 3, "reponses": 5}
    assert m["par_duree"]["1 h"]["ligne_droite"] == {"justes": 1, "reponses": 5}
    assert m["tranches"][2] == {"de": 0.7, "a": 0.9, "annonce": 0.8, "justes": 2, "reponses": 3}
    assert m["designe_un_point"] == {"justes": 2, "reponses": 3}
    assert m["dit_aucun"] == {"justes": 1, "reponses": 1}


ESSAIS = config.DONNEES / "propre" / "enquetes" / "essais.json"


@pytest.mark.skipif(not ESSAIS.exists(), reason="essais non lancés")
def test_les_essais_respectent_les_attentes_ecrites_avant():
    m = json.loads(ESSAIS.read_text("utf-8"))
    attendu = tomllib.loads((config.RACINE / "reglages" / "enquete.toml").read_text("utf-8"))["attendu"]

    def taux(mesure):
        return mesure["justes"] / mesure["reponses"]

    moteur, droite = (sum(d[n]["justes"] for d in m["par_duree"].values()) / m["essais"] for n in ("moteur", "ligne_droite"))
    a_80 = m["tranches"][2]
    assert a_80["reponses"] >= 100, "trop peu de cas pour juger"
    assert moteur >= attendu["part_juste_min"]
    assert moteur - droite >= attendu["avance_sur_la_ligne_droite_min"]
    assert attendu["juste_quand_il_dit_80_min"] <= taux(a_80) <= attendu["juste_quand_il_dit_80_max"]
    assert taux(m["designe_un_point"]) >= attendu["juste_quand_il_designe_un_point_min"]


@pytest.mark.skipif(not ESSAIS.exists() or shutil.which("node") is None, reason="essais non lancés ou node absent")
def test_le_plafond_affiche_est_prouve_par_les_essais():
    script = f'import {{ PLAFOND }} from "{config.RACINE}/web/js/enquete.js"; console.log(PLAFOND)'
    plafond = float(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    tres_sur = json.loads(ESSAIS.read_text("utf-8"))["tranches"][-1]
    assert tres_sur["de"] == plafond
    # Même en comptant la malchance possible, le moteur a raison au moins aussi souvent que la page le dit.
    assert gps_juger.fourchette(tres_sur["reponses"], tres_sur["justes"])[0] >= plafond


# --- Export et page ---


def test_l_export_separe_les_trajets_et_ne_garde_aucun_numero(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    jour = date(2026, 11, 24)
    assert carte_exporter.exporter_enquetes(jour, tmp_path) is None
    dossier = enquete_lancer.dossier(jour)
    dossier.mkdir(parents=True)
    (dossier / "enquetes.json").write_text(json.dumps([{"id": "mer-1", "type": "cargo", "pas": [[[10, 55]]]}]), "utf-8")
    resultat = carte_exporter.exporter_enquetes(jour, tmp_path)
    assert resultat == {"liste": [{"id": "mer-1", "type": "cargo"}], "essais": None}
    assert json.loads((tmp_path / "enquetes" / "mer-1.json").read_text("utf-8")) == [[[10, 55]]]


ENQUETES = config.DONNEES / "propre" / "enquetes" / "2026-11-24" / "enquetes.json"


@pytest.mark.skipif(not ENQUETES.exists(), reason="enquêtes non lancées")
def test_les_vraies_enquetes_sont_coherentes():
    enquetes = json.loads(ENQUETES.read_text("utf-8"))
    assert enquetes
    for e in enquetes:
        assert not {"mmsi", "nom", "navire"} & set(e)
        assert e["type"] != "plaisance" and e["longueur_m"] >= traces.LONGUEUR_MIN_M
        assert 10 <= e["silence_min"] <= 360
        assert e["p_aucun"] + sum(c["p"] for c in e["candidats"]) <= 1.01
        meilleur = max([c["p"] for c in e["candidats"]], default=0)
        assert (e["reponse"] == "point") == (meilleur >= 0.8)
        # Le premier état est le dernier message reçu : tous les bateaux imaginaires y sont ensemble.
        assert np.ptp(np.array(e["pas"][0]), axis=0).max() == 0
        assert len(e["pas"]) in (e["silence_min"] // 10 + 1, e["silence_min"] // 10 + 2)


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_les_textes_et_l_animation_de_la_page():
    script = f"""
        import * as m from "{config.RACINE}/web/js/enquete.js";
        const pas = [[[0, 0]], [[1, 0]], [[2, 2]]]; // après 0, 10 et 15 minutes
        console.log(JSON.stringify([
          m.pourcent(0.997), m.pourcent(0.91), m.pourcent(0.904), m.pourcent(0.004), m.pourcent(0.8), m.duree(125), m.duree(15),
          m.conclusion({{ reponse: "ne_sait_pas" }}), m.soutien(0.01),
          ...[0, 5, 12.5, 15].map((t) => m.positions(pas, 15, t)[0]),
        ]));
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == [
        "plus de 90 %", "plus de 90 %", "90 %", "moins de 1 %", "80 %", "2 h 05", "15 min",
        "Je ne sais pas.", "1 bateau imaginaire sur 100 arrive à moins de 5 km.",
        [0, 0], [0.5, 0], [1.5, 1], [2, 2],
    ]  # fmt: skip
