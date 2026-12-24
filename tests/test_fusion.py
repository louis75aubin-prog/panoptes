"""Vérifie le score, les liens et le mélange au hasard sur une petite mer inventée, dont on connaît la réponse."""

import json
from dataclasses import replace

import numpy as np
import pytest
import shapely

from panoptes import config, fusion_rapport, fusion_valider
from panoptes.fusion_dossiers import croiser, groupes, verdicts
from panoptes.fusion_habitudes import Cables, Navires, objets_fixes, paires, sur_la_sphere, voisin_sans_ais
from panoptes.fusion_score import dossiers, lire_regles, noter, ranger, regarder_autour

R = lire_regles()
KM = 1 / 111.195  # un kilomètre en degrés de latitude


def flotte(*lignes) -> Navires:
    """Une ligne : jour, minute, est (km), nord (km), longueur, sans AIS. La mer est à l'équateur."""
    jour, minute, est, nord, longueur, sans = map(np.array, zip(*lignes))
    return Navires(jour.astype(np.int8), minute.astype(np.int16), est * KM, nord * KM, longueur.astype(np.float32),
                   sans.astype(bool), np.array(["image"] * len(jour), object))


def cable(nord_km: float, etat: str = "en_service") -> dict:
    trace = {"type": "LineString", "coordinates": [[-1, nord_km * KM], [1, nord_km * KM]]}
    return {"type": "Feature", "properties": {"nom": "essai", "etat": etat}, "geometry": trace}


def ordinaires(jours=range(2, 12), par_jour=20, sans_sur=10) -> list:
    """Des navires de 80 m tous les 4 km, 1 sur 10 sans AIS, à 20 km au nord du câble."""
    return [(j, 300, 4.0 * k + 0.35 * j, 20.0, 80, k % sans_sur == 0) for j in jours for k in range(par_jour)]


# --- Les distances ---


def test_un_degre_fait_111_km_partout():
    for lat in (0, 45, 60):
        a, b = sur_la_sphere([10, 10], [lat, lat + 1])
        assert np.linalg.norm(a - b) == pytest.approx(111.19, abs=0.05)


def test_la_distance_au_cable_est_celle_du_trace_pas_des_bouts():
    ecart, numero = Cables([cable(0), cable(50)]).le_plus_proche(sur_la_sphere([0.0], [3 * KM]))
    assert ecart[0] == pytest.approx(3, abs=0.01) and numero[0] == 0


@pytest.mark.parametrize("etat", ["prevu", "hors_service"])
def test_un_cable_qui_ne_sert_pas_ne_compte_pas(etat):
    ecart, _ = Cables([cable(0, etat), cable(50)]).le_plus_proche(sur_la_sphere([0.0], [0.0]))
    assert ecart[0] == pytest.approx(50, abs=0.1)


def test_un_trait_droit_trop_long_n_est_pas_une_position():
    cables = Cables([cable(0), cable(50)], segment_max_km=100)
    ecart, numero = cables.le_plus_proche(sur_la_sphere([0.0], [0.0]))
    assert cables.segments_ecartes == 2 and np.isinf(ecart[0]) and numero[0] == -1


# --- Les voisins ---


def test_le_voisin_est_le_plus_proche_sans_ais():
    n = flotte((1, 300, 0, 0, 80, 1), (1, 300, 1, 0, 80, 0), (1, 300, 1.5, 0, 80, 1), (1, 300, 0, 1.8, 80, 1))
    proche, qui = voisin_sans_ais(*paires(n, sur_la_sphere(n.lon, n.lat), 0.3, 2), n.sans_ais)
    assert qui[0] == 2 and proche[0] == pytest.approx(1.5, abs=0.01)
    assert qui[1] == 2  # un navire avec AIS peut avoir un voisin sans AIS


@pytest.mark.parametrize("autre", [(2, 300, 1, 0, 80, 1), (1, 340, 1, 0, 80, 1), (1, 300, 0.1, 0, 80, 1), (1, 300, 9, 0, 80, 1)])
def test_ni_un_autre_jour_ni_une_autre_heure_ni_un_doublon_ni_trop_loin(autre):
    n = flotte((1, 300, 0, 0, 80, 1), autre)
    assert len(paires(n, sur_la_sphere(n.lon, n.lat), 0.3, 2)[0]) == 0


def test_un_objet_fixe_revient_au_meme_endroit():
    n = flotte((1, 300, 0, 0, 80, 1), (7, 300, 0.05, 0, 80, 1), (1, 300, 9, 0, 80, 1), (1, 300, 9.05, 0, 80, 1), (8, 300, 9, 0, 80, 0))
    assert objets_fixes(n, sur_la_sphere(n.lon, n.lat), 0.2).tolist() == [True, True, False, False, False]


# --- Le score ---


def juger(*du_jour, regles=R):
    m = ranger(flotte(*du_jour, *ordinaires()), Cables([cable(0)]), regles)
    ici = np.flatnonzero(m.navires.jour == 1)
    n = m.navires.choisir(ici)
    o = regarder_autour(m, 1, m.lieux[ici], n.longueur_m, m.cable_km[ici], regles)
    voisin = voisin_sans_ais(m.couples, m.ecarts, m.navires.sans_ais)[0][ici]
    points, jugeable = noter(o, m.cable_km[ici], voisin, regles)
    return points, jugeable, dossiers(points, jugeable, n.sans_ais, regles.seuil)


def test_les_points_se_recalculent_a_la_main():
    points, jugeable, retenu = juger((1, 300, 30, 0.2, 80, 1))
    # 200 navires ordinaires, dont 20 sans AIS et 180 avec AIS. Aucun des 180 n'est près du câble.
    assert points[0] == pytest.approx([-np.log2(21 / 202), -np.log2(1 / 182), 0])
    assert jugeable[0] and retenu[0]


def test_loin_de_tout_il_n_y_a_pas_de_dossier():
    points, _, retenu = juger((1, 300, 30, 10, 80, 1))
    assert points[0, 1:].tolist() == [0, 0] and not retenu[0]


def test_un_navire_avec_ais_n_a_jamais_de_dossier():
    assert not juger((1, 300, 30, 0.2, 80, 0))[2][0]


def test_sans_assez_de_navires_autour_on_ne_juge_pas():
    points, jugeable, retenu = juger((1, 300, 30, 0.2, 20, 1))  # aucun autre bateau de 20 m
    assert not jugeable[0] and not retenu[0]


def test_deux_navires_sans_ais_cote_a_cote_font_deux_dossiers():
    points, _, _ = juger((1, 300, 30, 10, 80, 1), (1, 300, 31, 10, 80, 1))
    assert (points[:, 2] > 6).all()


def test_le_jour_juge_ne_se_compare_jamais_a_lui_meme():
    seul = juger((1, 300, 30, 0.2, 80, 1))[0][0]
    foule = juger((1, 300, 30, 0.2, 80, 1), *[(1, 900, 40 + k, 0.2, 80, 0) for k in range(20)])[0][0]
    assert foule == pytest.approx(seul)


def test_pres_du_cable_sous_la_precision_des_traces_tout_se_vaut():
    assert juger((1, 300, 30, 0.05, 80, 1))[0][0] == pytest.approx(juger((1, 300, 30, 0.45, 80, 1))[0][0])


# --- Le mélange au hasard ---


def test_le_melange_garde_le_nombre_de_sans_ais_de_chaque_groupe():
    hasard = np.random.default_rng(0)
    groupes, sans = hasard.integers(0, 12, 500), hasard.random(500) < 0.3
    melange = fusion_valider.melanger(sans, groupes, hasard)
    assert (np.bincount(groupes, melange) == np.bincount(groupes, sans)).all()
    assert (melange != sans).any()


def mer_melangee(avec_lien: bool) -> Navires:
    """120 navires par jour. Avec un lien, les navires sans AIS choisissent le câble ; sinon, il n'y a que le hasard."""
    hasard, lignes = np.random.default_rng(4), []
    for jour in range(1, 16):
        for _ in range(120):
            sans = hasard.random() < 0.2
            pres = hasard.random() < (0.3 if avec_lien and sans else 0.02)
            lignes.append((jour, 300, hasard.uniform(0, 90), hasard.uniform(0.01, 1) if pres else hasard.uniform(10, 90), 80, sans))
    return flotte(*lignes)


@pytest.mark.parametrize("avec_lien", [False, True])
def test_la_mesure_distingue_un_vrai_lien_du_hasard(avec_lien):
    regles = replace(R, seuil=6)
    m = ranger(mer_melangee(avec_lien), Cables([cable(0)]), regles)
    bilan = fusion_valider.resumer([fusion_valider.essayer_un_jour(m, j, regles, 40) for j in range(1, 16)], regles)
    lien = bilan["mesures"]["cable"]
    assert bilan["part_melangeable"] == 1
    if avec_lien:
        assert lien["part_due_au_hasard"] < 0.4 and lien["tirages_aussi_hauts"] == 0
    else:
        assert lien["tirages_aussi_hauts"] >= 2


def test_la_verification_ne_se_fait_qu_une_fois(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    (tmp_path / "propre" / "fusion").mkdir(parents=True)
    (tmp_path / "propre" / "fusion" / "essais_verification.json").write_text("{}")
    with pytest.raises(SystemExit, match="qu'une fois"):
        fusion_valider.valider("verification")


def test_les_jours_de_reglage_et_de_verification_ne_se_melangent_pas():
    jours = config.lire_reglage("fusion")["jours"]
    assert not set(jours["reglage"]) & set(jours["verification"])
    assert 24 not in jours["reglage"] + jours["verification"]  # le jour de la carte


# --- Croiser avec mes images ---


def image(*points, minute=300) -> list[dict]:
    """Mon image couvre 100 km autour de l'origine. Un point : est (km), nord (km), verdict."""
    cadre = shapely.box(-1, -1, 1, 1)
    lus = [{"lon": x * KM, "lat": y * KM, "statut": s, "minute": minute, "longueur_m": 80} for x, y, s in points]
    return [{"zone": "essai", "cadre": cadre, "minute": minute, "points": lus}]


def test_un_navire_reconnu_par_l_ais_danois_n_est_plus_sans_ais():
    n, bilan = croiser(flotte((1, 300, 0, 0, 80, 1)), image((0.1, 0, "avec_ais")), 0.6)
    assert not n.sans_ais[0] and bilan["mon_verdict_avec_ais"] == 1


@pytest.mark.parametrize("verdict", fusion_rapport.PAS_UN_NAVIRE)
def test_ce_qui_n_est_pas_un_navire_est_retire(verdict):
    assert len(croiser(flotte((1, 300, 0, 0, 80, 1)), image((0.1, 0, verdict)), 0.6)[0]) == 0


@pytest.mark.parametrize("verdict", ["faible", "ais_incertain", "non_identifie"])
def test_un_doute_ne_retire_personne(verdict):
    n, _ = croiser(flotte((1, 300, 0, 0, 80, 1)), image((0.1, 0, verdict)), 0.6)
    assert n.sans_ais.tolist() == [True]


def test_une_autre_heure_ou_un_autre_lieu_ne_prouve_rien():
    n = flotte((1, 300, 0, 0, 80, 1), (1, 900, 0, 0, 80, 1), (1, 300, 500, 0, 80, 1))
    assert verdicts(n, image((5, 0, "avec_ais")), 0.6) == [("essai", "rien"), None, None]


def test_mon_non_identifie_n_est_ajoute_que_si_gfw_ne_voit_rien():
    points = image((0, 0, "non_identifie"), (10, 0, "non_identifie"), (20, 0, "non_identifie"))
    n, bilan = croiser(flotte((1, 300, 0, 0, 80, 1), (1, 300, 10, 0, 80, 0)), points, 0.6)
    assert len(n) == 3 and str(n.image[2]).startswith("panoptes")
    assert [bilan[c] for c in ("aussi_sans_ais_chez_gfw", "avec_ais_chez_gfw", "pas_vus_par_gfw")] == [1, 1, 1]


def test_des_voisins_forment_un_seul_dossier():
    qui = np.array([1, 0, 1, 4, 3, -1])
    ensembles = groupes(np.array([0, 2, 3, 5]), qui, np.array([1, 1, 1, 1, 1, 0], bool))
    assert sorted(map(sorted, ensembles)) == [[0, 1, 2], [3, 4], [5]]


# --- Le rapport ---


def navire(**champs) -> dict:
    return {
        "nom": "A", "lon": 1.0, "lat": 2.0, "minute": 300, "longueur_m": 80, "vu_par": "gfw", "mon_verdict": None, "ma_zone": None,
        "score": 8.0, "points": {"sans_ais": 3.0, "cable": 5.0, "voisin": 0.0}, "sans_ais": {"dont": 20, "sur": 200},
        "eaux_masquees": False, "gps": {"etat": "calme"}, "enquetes": [],
        "cable": {"nom": None, "type": "telecom", "etat": "inconnu", "source": "emodnet", "km": 0.2, "dont": 0, "sur": 1180, "trace": []},
    } | champs


def rapport(*navires) -> dict:
    return fusion_rapport.rediger({"id": "dossier-1", "score": 8.0, "navires": list(navires)}, "Mer d'essai", R, {})


def test_chaque_preuve_donne_ses_nombres_et_sa_source():
    preuve_ais, preuve_cable = rapport(navire())["preuves"]
    assert "20 navires de sa taille (60 à 100\u00a0m) sur 200 sont" in preuve_ais["texte"] and preuve_ais["sources"] == ["navires"]
    assert "moins de 500\u00a0m" in preuve_cable["texte"]  # jamais plus précis que le tracé
    assert "aucun des 1\u00a0180 navires avec AIS ne passe" in preuve_cable["texte"] and preuve_cable["sources"] == ["emodnet", "navires"]


def test_le_brouillage_est_une_explication_pas_une_preuve():
    r = rapport(navire(gps={"etat": "brouille", "part_min": 0.3, "part_max": 0.665, "temoins": 3, "touches": 1}))
    assert any("30 à 66" in p for p in r["explications"])
    assert not any("GPS" in p["texte"] for p in r["preuves"])


def test_mon_point_ne_compte_pas_comme_une_deuxieme_preuve():
    r = rapport(navire(mon_verdict="non_identifie", ma_zone="essai"))
    assert "pas une deuxième preuve" in r["vu_par_moi"][0] and len(r["preuves"]) == 2


def test_le_rapport_en_texte_cite_toutes_ses_sources():
    fiches = {c: {"source": c.upper(), "adresse": f"https://{c}", "licence": "libre"} for c in ("navires", "emodnet")}
    texte = fusion_rapport.en_texte([rapport(navire())], {"jour": "2026-11-24", "navires": 9, "sans_ais": 3}, 0.86, fiches)
    assert "[1] NAVIRES" in texte and "[2] EMODNET" in texte and "en donnerait 86" in texte


# --- Les vrais fichiers, s'ils sont là ---

JOURNEE = config.DONNEES / "web" / "journee.json"


@pytest.mark.skipif(not JOURNEE.exists(), reason="carte pas encore exportée")
def test_reel_les_dossiers_se_recalculent_et_ne_nomment_personne():
    journee = json.loads(JOURNEE.read_text("utf-8"))
    chemin = config.DONNEES / "propre" / "fusion" / journee["jour"] / "dossiers.json"
    if not chemin.exists():
        pytest.skip("pas de dossiers ce jour-là")
    bilan = json.loads(chemin.read_text("utf-8"))
    for brut in bilan["dossiers"]:
        d = fusion_rapport.rediger(brut, "Mer d'essai", R, bilan["croisement_du_mois"])
        assert d["score"] >= bilan["seuil"] and len(d["preuves"]) >= 2  # au moins deux choses reliées
        assert sum(p["points"] for p in d["preuves"]) == pytest.approx(d["score"], abs=0.16)
        assert all(s in journee["sources"] for p in d["preuves"] for s in p["sources"])
        assert d["inconnues"]
        assert set(d["navires"][0]) == {"nom", "lon", "lat", "longueur_m", "score"}
    mots = chemin.with_suffix(".txt").read_text("utf-8").lower()
    assert not [m for m in ("illégal", "suspect", "mmsi", "sabotage", "espion") if m in mots]


@pytest.mark.skipif(not JOURNEE.exists(), reason="carte pas encore exportée")
def test_reel_la_carte_garde_la_mesure_mais_pas_les_dossiers():
    fusion = json.loads(JOURNEE.read_text("utf-8"))["fusion"]
    assert fusion is None or set(fusion) == {"croisement_du_mois", "ecartes", "essais"}
    assert not JOURNEE.with_name("dossiers.txt").exists()


@pytest.mark.skipif(not (config.DONNEES / "propre" / "fusion" / "essais_verification.json").exists(), reason="pas encore vérifié")
def test_reel_la_verification_tient_ce_que_j_attendais():
    bilan = json.loads((config.DONNEES / "propre" / "fusion" / "essais_verification.json").read_text("utf-8"))
    attendu, mesure = config.lire_reglage("fusion")["attendu"], bilan["mesures"]["score_8"]
    assert attendu["part_due_au_hasard_min"] <= mesure["part_due_au_hasard"] <= attendu["part_due_au_hasard_max"]
    assert mesure["tirages_aussi_hauts"] <= attendu["tirages_aussi_hauts_max"] * bilan["tirages"]
    assert bilan["navires_caches"]["trouves"] >= attendu["navires_caches_trouves_min"] * bilan["navires_caches"]["essais"]
