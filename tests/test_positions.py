"""Le moteur des positions : quels navires annoncés par l'AIS le radar ne voit-il pas ?"""

import json
import shutil
import subprocess
import tomllib
from datetime import date

import numpy as np
import pytest

from panoptes import ais_nettoyer, carte_exporter, config, positions_juger, positions_valider
from panoptes.positions_juger import REPONSES, SURPRISE_MAX, Echos, Points, juger
from panoptes.positions_relever import HORLOGES_S, a_juger
from panoptes.radar_detecter import SEUIL

HASARD = np.random.default_rng(0)
LONGUEURS = np.exp(HASARD.uniform(np.log(15), np.log(300), 400))
MERS = HASARD.uniform(50, 130, 400)
# Une loi inventée pour le test : l'écho double quand la longueur double, et baisse quand la mer brille.
ECHOS = Echos.apprendre(LONGUEURS, MERS, 50 * LONGUEURS / MERS * np.exp(HASARD.normal(0, 0.4, 400)))


def navire(**autres) -> dict:
    """Un cargo de 100 m qui descend dans l'image de 30 pixels par minute, sans aucun écho à l'endroit annoncé."""
    trajet = [[1000 + s / 2, 1000.0] for s in HORLOGES_S]
    base = {"type": "cargo", "longueur_m": 100, "vitesse_noeuds": 10, "ligne": 1000.0, "colonne": 1000.0}
    return base | {"message_s": 5, "trajet": trajet, "point": None, "echo": 3.0, "mer": 80.0} | autres


def point(ligne, colonne=1000.0, statut="non_identifie", longueur_m=300, **autres) -> dict:
    return {"ligne": ligne, "colonne": colonne, "longueur_m": longueur_m, "statut": statut} | autres


def reponse(n: dict, points: list[dict], pris=()) -> dict:
    return juger(n, Points.de(points, set(pris)), ECHOS)


LOIN = point(9000.0)


def test_l_echo_attendu_suit_la_taille_et_la_mer():
    assert ECHOS.taille == pytest.approx(1, abs=0.1)
    assert ECHOS.mer == pytest.approx(-1, abs=0.2)
    assert ECHOS.attendu(200, 80) == pytest.approx(2 * ECHOS.attendu(100, 80), rel=0.1)


def test_le_radar_rate_plus_souvent_les_petits_et_par_mer_forte():
    assert ECHOS.part_ratee(16, 80) > 5 * ECHOS.part_ratee(150, 80)
    assert ECHOS.part_ratee(16, 200) > ECHOS.part_ratee(16, 60)


def test_le_moteur_ne_promet_jamais_l_impossible():
    """Avec 80 exemples, même sans un seul raté, on ne peut pas dire mieux que 1 sur 81."""
    assert ECHOS.part_ratee(300, 50) == pytest.approx(1 / 81)


def test_un_grand_navire_sans_echo_est_absent():
    avis = reponse(navire(), [LOIN])
    assert avis["reponse"] == "absent"
    assert avis["part_ratee"] <= SURPRISE_MAX


def test_un_petit_bateau_sans_echo_ne_prouve_rien():
    assert reponse(navire(longueur_m=15, mer=200.0), [LOIN])["reponse"] == "trop_petit"


def test_un_point_a_l_endroit_annonce_suffit():
    assert reponse(navire(), [point(1010.0)])["reponse"] == "vu"


def test_entre_deux_messages_eloignes_la_place_est_floue():
    """À 350 m, trop loin d'habitude. Mais après 4 minutes sans message, la position est floue de 240 m."""
    assert reponse(navire(), [point(1000.0, 1035.0)])["reponse"] != "vu"
    assert reponse(navire(message_s=240), [point(1000.0, 1035.0)])["reponse"] == "vu"


def test_le_point_d_un_voisin_cache_le_navire():
    assert reponse(navire(), [point(1010.0)], pris=[0])["reponse"] == "cache_par_un_voisin"
    assert reponse(navire(echo=SEUIL), [LOIN])["reponse"] == "cache_par_un_voisin"


def test_une_horloge_fausse_n_est_pas_une_absence():
    """Le point est là où le navire sera dans 3 minutes."""
    avis = reponse(navire(), [LOIN, point(1090.0)])
    assert avis["reponse"] == "autre_heure"
    assert avis["point"] == 1
    assert avis["ecart_s"] == pytest.approx(180, abs=2)


def test_un_point_ecarte_par_le_tri_fait_douter():
    assert reponse(navire(), [point(1090.0, statut="structure")])["reponse"] == "point_douteux"


def test_un_point_bien_trop_petit_n_est_pas_ce_navire():
    assert reponse(navire(), [point(1090.0, longueur_m=20)])["reponse"] == "absent"


def test_un_point_hors_du_trajet_ne_compte_pas():
    assert reponse(navire(), [point(1090.0, 1200.0)])["reponse"] == "absent"


def test_sans_assez_de_mer_on_ne_juge_pas():
    assert reponse(navire(echo=None, mer=None), [LOIN])["reponse"] == "pas_mesure"


def test_un_point_libere_reprend_l_avis_du_tri():
    confirme = point(1090.0, statut="avec_ais", sans_son_ais="non_identifie")
    assert reponse(navire(), [confirme])["reponse"] == "autre_heure"


def test_toutes_les_reponses_sont_expliquees():
    assert set(positions_juger.A_MONTRER) < set(REPONSES)


@pytest.mark.parametrize(("type_", "longueur", "attendu"), [("cargo", 90, True), ("plaisance", 40, False), ("peche", 14, False), ("peche", None, False)])
def test_les_particuliers_et_les_petits_ne_sont_pas_suivis(type_, longueur, attendu):
    assert a_juger({"type": type_, "longueur_m": longueur}) is attendu


# --- Les essais ---


class MerPartout:
    """Une image toute en mer, sans aucun écho."""

    fichiers = {"vv": type("Forme", (), {"height": 5000, "width": 5000})}

    def contient(self, ligne, colonne):
        return 0 <= ligne < 5000 and 0 <= colonne < 5000

    def mesurer(self, ligne, colonne, rayon_m):
        return 3.0, 80.0


def test_une_fausse_position_est_loin_et_garde_la_forme_du_trajet():
    faux = positions_valider.deplacer(navire(), MerPartout(), np.random.default_rng(1))
    assert np.hypot(faux["ligne"] - 1000, faux["colonne"] - 1000) * 10 >= 5000
    milieu = HORLOGES_S.index(0)
    assert faux["trajet"][milieu] == pytest.approx([faux["ligne"], faux["colonne"]])
    assert faux["trajet"][milieu + 3][0] - faux["ligne"] == pytest.approx(90)


@pytest.mark.parametrize("ecart", positions_valider.HORLOGES_FAUSSES_S)
def test_le_moteur_retrouve_l_erreur_d_horloge(ecart):
    """Horloge en avance de 3 minutes : le vrai point est là où le navire était 3 minutes plus tôt."""
    faux = positions_valider.fausser_l_horloge(navire(), ecart, MerPartout())
    assert len(faux["trajet"]) == len(HORLOGES_S)
    avis = reponse(faux, [point(1000.0)])
    if abs(ecart) > 60:  # à 1 minute près, le point est encore à moins de 200 m : il est simplement « vu »
        assert avis["reponse"] == "autre_heure"
        assert avis["ecart_s"] == pytest.approx(-ecart, abs=45)


def test_la_methode_simple_accuse_tout_navire_sans_point():
    libres = Points.de([point(1010.0)], set())
    assert not positions_valider.methode_simple(navire(), libres)
    assert positions_valider.methode_simple(navire(ligne=3000.0), libres)


ESSAIS = config.DONNEES / "propre" / "positions" / "essais.json"


@pytest.mark.skipif(not ESSAIS.exists(), reason="essais pas encore lancés")
def test_les_essais_respectent_les_attentes_ecrites_avant():
    essais = json.loads(ESSAIS.read_text("utf-8"))
    attendu = tomllib.loads((config.RACINE / "reglages" / "positions.toml").read_text("utf-8"))["attendu"]

    def part(genre):
        return essais[genre]["moteur_dit_absent"] / essais[genre]["essais"]

    assert set(essais["par_image"]) == {"2026-11-20:baltique", "2026-11-29:kattegat_nord"}  # jamais l'image de réglage
    assert part("vrai") <= attendu["vrais_navires_accuses_max"]
    assert part("fausse_position") >= attendu["fausses_positions_trouvees_min"]
    assert part("fausse_horloge") <= attendu["horloges_fausses_accusees_max"]
    grands = [t for t in essais["fausses_positions_par_taille"] if t["de_m"] >= 30]
    trouvees = sum(t["trouvees"] for t in grands) / sum(t["essais"] for t in grands)
    assert trouvees >= attendu["fausses_positions_trouvees_30_m_min"]


# --- Les vraies données et la page ---

JOUR = config.DONNEES / "propre" / "positions" / "2026-11-24" / "positions.json"


@pytest.mark.skipif(not JOUR.exists(), reason="relevé pas encore fait")
def test_les_vraies_positions_sont_coherentes_et_sans_numero():
    export = carte_exporter.exporter_positions(date(2026, 11, 24))
    assert sum(export["reponses"].values()) == export["annonces"]
    assert len(export["navires"]) == sum(export["reponses"].get(r, 0) for r in positions_juger.A_MONTRER)
    for n in export["navires"]:
        assert n["type"] != "plaisance" and n["longueur_m"] >= 15
        assert n["echo"] < n["seuil"]
    for chemin in ESSAIS.parent.rglob("*.json"):
        texte = chemin.read_text("utf-8").lower()
        assert not any(mot in texte for mot in ("mmsi", "callsign", "destination", "illégal", "suspect"))


def test_un_jour_sans_releve_ne_montre_rien(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    assert carte_exporter.exporter_positions(date(2026, 11, 24)) is None


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_les_textes_de_la_page():
    script = """
    import { resumer, texteNonVu } from "./web/js/positions.js";
    const p = { type: "peche", longueur_m: 17, noeuds: 7.7, echo: 4.98, seuil: 7, echo_attendu: 15.4, gfw: "ne_voit_rien", part_ratee: 0.074 };
    console.log(JSON.stringify([
      resumer({ annonces: 290, reponses: { vu: 282, cache_par_un_voisin: 5, trop_petit: 3 } }),
      resumer({ annonces: 2, reponses: { vu: 1, absent: 1 } }),
      texteNonVu({ ...p, reponse: "trop_petit" }, 290),
      texteNonVu({ ...p, reponse: "absent", part_ratee: 0.012 }, 290),
      texteNonVu({ ...p, reponse: "autre_heure", ecart_s: -180 }, 290),
      texteNonVu({ ...p, reponse: "point_douteux" }, 290),
    ]));
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    normal, un_absent, petit, absent, horloge, douteux = json.loads(sortie.stdout.replace("\\u00a0", " ").replace("\u00a0", " "))
    assert "J'en confirme 282." in normal and "5 cachés par l'écho d'un voisin, 3 trop petits pour conclure" in normal
    assert normal.endswith("Aucun navire que le radar aurait dû voir ne manque.")
    assert un_absent.endswith("1 manque alors que le radar aurait dû le voir.")
    assert "environ 7 bateaux comme celui-ci sur 100" in petit[2] and "je ne conclus rien" in petit[2]
    assert absent[0] == "Annoncé, absent du radar" and "moins de 2 navires" in absent[2] and "ne prouve pas" in absent[2]
    assert "180 secondes plus tôt" in horloge[2]
    assert "Je ne conclus rien" in douteux[2]


def test_l_horloge_decalee_deplace_le_navire():
    """Le trajet se lit avec la vraie fonction de l'AIS : 60 s plus tard, le navire a avancé."""
    temps = np.arange(0, 1200, 10)
    lat = 56 + temps * 1e-5
    ici = ais_nettoyer.position(temps, lat, np.full(len(temps), 11.0), 600)
    apres = ais_nettoyer.position(temps, lat, np.full(len(temps), 11.0), 660)
    assert apres[0] - ici[0] == pytest.approx(60e-5)
