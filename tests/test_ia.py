"""Le match IA contre CFAR : l'arbitre est vérifié avant les joueurs."""

import hashlib
import json

import numpy as np
import pytest
import shapely

# torch et pyshp sont facultatifs : sans eux, on saute ce fichier. À vérifier avant d'importer les modules de l'IA.
torch = pytest.importorskip("torch")
pytest.importorskip("shapefile")
from panoptes import carte_exporter, config, ia_comparer, ia_danemark  # noqa: E402
from panoptes import ia_entrainer, ia_modele, ia_morceaux, ia_xview3  # noqa: E402
from panoptes.ia_morceaux import COTE, FIXE, INCERTAIN, NAVIRE  # noqa: E402

REGLES = config.lire_reglage("ia")


def objets(*liste):
    """(ligne, colonne, genre) ou (ligne, colonne, genre, longueur)"""
    colonnes = list(zip(*[(*o, 0)[:4] for o in liste])) or [[], [], [], []]
    return ia_morceaux.faire_objets(*colonnes)


def points(*liste):
    return np.array(liste, float).reshape(-1, 3)


def arbitrer(p, o, seuil=0.5):
    return ia_comparer.arbitrer(p, o, seuil, tolerance_m=200, bord=64)


def fausse_mer(graine=0, eclat=40):
    """Le grain d'une vraie image radar, en deux polarisations."""
    hasard = np.random.default_rng(graine)
    return np.stack([eclat * np.sqrt(hasard.gamma(4, 1 / 4, (COTE, COTE))) for _ in range(2)]).astype(np.uint16)


def morceau(places, graine=0, origine="a"):
    image = fausse_mer(graine)
    for ligne, colonne in places:
        image[:, ligne - 2 : ligne + 3, colonne - 4 : colonne + 5] = 400
    return ia_morceaux.Morceau(
        image, np.ones((COTE, COTE), bool), objets(*[(i, j, NAVIRE, 90) for i, j in places]), origine, np.zeros((0, 2))
    )


# --- L'arbitre ---


def test_un_navire_trouve_un_rate_et_une_fausse_alerte():
    r = arbitrer(points((500, 505, 0.9), (800, 800, 0.9)), objets((500, 500, NAVIRE), (300, 300, NAVIRE)))
    assert (r["trouves"], r["rates"], r["fausses"], r["fixes"]) == (1, 1, 1, 0)


def test_un_point_a_plus_de_200_m_ne_trouve_pas_le_navire():
    assert arbitrer(points((500, 519, 0.9)), objets((500, 500, NAVIRE)))["trouves"] == 1
    assert arbitrer(points((500, 521, 0.9)), objets((500, 500, NAVIRE)))["trouves"] == 0


def test_deux_points_sur_un_navire_donnent_une_fausse_alerte():
    r = arbitrer(points((500, 495, 0.9), (500, 505, 0.9)), objets((500, 500, NAVIRE)))
    assert (r["trouves"], r["fausses"]) == (1, 1)


def test_un_objet_incertain_ne_recompense_ni_ne_punit():
    r = arbitrer(points((500, 505, 0.9)), objets((500, 500, INCERTAIN)))
    assert (r["trouves"], r["rates"], r["fausses"], r["fixes"]) == (0, 0, 0, 0)


def test_une_eolienne_est_comptee_a_part():
    r = arbitrer(points((500, 505, 0.9)), objets((500, 500, FIXE)))
    assert (r["fausses"], r["fixes"]) == (0, 1)


def test_le_tour_du_morceau_n_est_pas_note():
    r = arbitrer(points((20, 500, 0.9), (70, 500, 0.9)), objets((20, 500, NAVIRE), (55, 500, NAVIRE)))
    assert (r["trouves"], r["rates"], r["fausses"]) == (0, 0, 0)


def test_un_navire_juste_a_l_interieur_du_bord_peut_etre_trouve_par_un_point_du_bord():
    r = arbitrer(points((60, 500, 0.9)), objets((66, 500, NAVIRE)))
    assert (r["trouves"], r["rates"], r["fausses"]) == (1, 0, 0)


def test_un_point_sous_le_seuil_ne_compte_pas():
    assert arbitrer(points((500, 500, 0.4)), objets((500, 500, NAVIRE)))["rates"] == 1


def test_aucun_point_et_aucun_objet():
    assert arbitrer(points(), objets())["fausses"] == 0
    assert arbitrer(points(), objets((500, 500, NAVIRE)))["rates"] == 1


def test_la_note_punit_les_deux_erreurs():
    assert ia_comparer.note(10, 0, 0) == 1
    assert ia_comparer.note(0, 10, 0) == 0
    assert ia_comparer.note(10, 10, 0) == ia_comparer.note(10, 0, 10) == pytest.approx(2 / 3)


def test_le_seuil_choisi_est_celui_de_la_meilleure_note():
    jeux = [points((500, 500, 0.8), (800, 800, 0.3))]
    seuil, bilan = ia_comparer.choisir_le_seuil(jeux, [objets((500, 500, NAVIRE))], np.array([0.1, 0.5, 0.9]), REGLES["match"])
    assert (seuil, bilan["note"]) == (0.5, 1)


def test_le_verdict_demande_une_avance_grande_et_solide():
    attendu = REGLES["attendu"]
    assert ia_comparer.verdict(0.10, 0.99, attendu) == "ia"
    assert ia_comparer.verdict(0.10, 0.80, attendu) == "egalite"  # peut-être de la chance
    assert ia_comparer.verdict(0.01, 0.99, attendu) == "egalite"  # sûr, mais trop petit pour compter
    assert ia_comparer.verdict(-0.10, 0.01, attendu) == "cfar"


def test_deux_joueurs_identiques_sont_a_egalite():
    comptes = [arbitrer(points((500, 500, 0.9)), objets((500, 500, NAVIRE)))] * 9
    assert (ia_comparer.tirer_au_sort(comptes, comptes, list("abcdefghi"), 1) == 0).all()


# --- Les morceaux ---


def test_les_positions_repartent_du_coin():
    ici = ia_morceaux.recentrer(objets((1100, 2100, NAVIRE), (10, 10, NAVIRE)), (1024, 2048))
    assert ici[["ligne", "colonne"]].tolist() == [(76, 52)]


def test_moitie_avec_navire_moitie_sans():
    coins = [(i * COTE, 0) for i in range(10)]
    tous = objets(*[(i * COTE + 500, 500, NAVIRE) for i in range(5)])
    choisis = ia_morceaux.tirer(coins, tous, 4, 64, np.random.default_rng(0))
    assert sum(c[0] < 5 * COTE for c in choisis) == 2 and len(set(choisis)) == 4


def test_un_morceau_a_terre_est_refuse():
    mer = shapely.box(COTE, 0, 2 * COTE, COTE)
    assert ia_morceaux.coins_en_mer(COTE, 2 * COTE, COTE, mer, 0.5) == [(0, COTE)]


def test_un_morceau_range_est_relu_a_l_identique(tmp_path):
    m = morceau([(500, 500)])
    m.mer[:, :300] = False
    ia_morceaux.ecrire(tmp_path / "m.npz", m)
    relu = ia_morceaux.lire(tmp_path / "m.npz")
    assert (relu.image == m.image).all() and (relu.objets == m.objets).all() and relu.origine == "a"
    assert (relu.mer == (m.mer & (m.image > 0).all(0))).all()


# --- Le réseau ---


def test_une_mer_plus_agitee_donne_la_meme_entree():
    mer = np.ones((COTE, COTE), bool)
    calme, agitee = (ia_modele.preparer(fausse_mer(3, e), mer) for e in (100, 400))
    assert abs(calme.mean() - agitee.mean()) < 0.05


def test_la_terre_est_effacee():
    mer = np.zeros((COTE, COTE), bool)
    assert not ia_modele.preparer(fausse_mer(), mer).any()


def test_la_cible_est_une_tache_au_bon_endroit():
    o = objets((40, 60, NAVIRE), (100, 100, INCERTAIN), (20, 20, FIXE))
    cible, compte = ia_modele.dessiner_cible(o, 128, o["genre"] == INCERTAIN)
    assert cible[20, 30] == 1 and np.unravel_index(cible.argmax(), cible.shape) == (20, 30)
    assert compte[50, 50] == 0 and compte[20, 30] == 1
    assert cible[10, 10] < 0.01 and compte[10, 10] == 1  # une éolienne : le réseau doit répondre « non »


def test_la_carte_donne_un_point_par_sommet():
    carte = np.zeros((64, 64), np.float32)
    carte[20, 30], carte[20, 32], carte[50, 10] = 0.9, 0.5, 0.7
    assert ia_modele.lire_la_carte(carte)[:, :2].tolist() == [[40.5, 60.5], [100.5, 20.5]]


def test_l_erreur_baisse_quand_la_carte_est_juste():
    o = objets((40, 60, NAVIRE))
    cible, compte = (torch.from_numpy(t)[None] for t in ia_modele.dessiner_cible(o, 128, np.array([False])))
    juste = torch.where(cible > 0.5, 6.0, -6.0)
    assert ia_modele.erreur(juste, cible, compte) < ia_modele.erreur(torch.full_like(cible, -6.0), cible, compte)


def test_le_rangement_sur_256_niveaux_ne_perd_presque_rien():
    valeurs = np.linspace(-3, 8, 1000, dtype=np.float32)
    assert abs(ia_entrainer.depuis_octets(ia_entrainer.en_octets(valeurs)) - valeurs).max() < 0.025


def test_les_pieges_ne_sont_jamais_des_navires():
    m = morceau([(500, 500)])
    m.image[:, 200:204, 200:204] = 500  # une chose brillante, qui n'est pas un navire
    pieges = ia_entrainer.trouver_les_pieges(ia_modele.preparer(m.image, m.mer), m.objets)
    assert (np.hypot(*(pieges - [500, 500]).T) > 20).all()
    assert (np.hypot(*(pieges - [201, 201]).T) < 5).any()


def test_le_reseau_apprend_sur_une_mer_inventee(tmp_path):
    """Le vrai test : après un court entraînement, il trouve des navires qu'il n'a jamais vus."""
    hasard = np.random.default_rng(5)
    for k in range(4):
        ia_morceaux.ecrire(tmp_path / f"{k}.npz", morceau(hasard.integers(100, 900, (6, 2)).tolist(), k))
    exemples = ia_entrainer.Exemples(sorted(tmp_path.glob("*.npz")), graine=1)
    reseau, courbe = ia_entrainer.entrainer(exemples, filtres=4, pas=150, graine=1, dire=lambda *a, **k: None)
    assert courbe[-1] < courbe[0] / 5
    neuf = morceau([(300, 300), (300, 700), (700, 300)], graine=99)
    r = arbitrer(ia_modele.chercher(reseau, neuf.image, neuf.mer), neuf.objets, seuil=0.3)
    assert (r["trouves"], r["fausses"]) == (3, 0)


def test_le_cfar_du_match_est_celui_de_la_v3():
    neuf = morceau([(300, 300), (300, 700)], graine=7)
    r = arbitrer(ia_comparer.chercher_cfar(neuf), neuf.objets, seuil=7)
    assert (r["trouves"], r["fausses"]) == (2, 0)


# --- xView3 ---

ENTETE = "partition,scene_id,GRD_product_identifier,detect_lon,detect_lat,detect_scene_row,detect_scene_column,vessel_length_m,is_vessel,is_fishing,confidence"
PRODUIT = "S1B_IW_GRDH_1SDV_20200803T075721_20200803T075746_022756_02B2FF_5A5A"


def test_les_etiquettes_xview3(tmp_path):
    chemin = tmp_path / "GRD_train.csv"
    chemin.write_text(
        f"{ENTETE}\ntrain,x,{PRODUIT},5,55,10,20,85.5,True,False,HIGH\ntrain,x,{PRODUIT},5,55,30,40,,False,,MEDIUM\n"
        f"train,x,{PRODUIT},5,55,50,60,,,,HIGH\ntrain,x,{PRODUIT},5,55,70,80,30,True,,LOW\n"
    )
    lues = ia_xview3.lire_etiquettes(chemin)
    assert list(lues) == [PRODUIT[:-5]]  # le nom que connaît Planetary Computer
    ((o, lieux),) = lues.values()
    assert lieux.tolist() == [[5, 55]] * 4
    assert o["genre"].tolist() == [NAVIRE, FIXE, INCERTAIN, INCERTAIN]
    assert o["longueur_m"].tolist() == [85.5, 0, 0, 30]


class FausseGeometrie:
    """Une image de 1 000 lignes, le nord en haut : 0,001 degré par pixel."""

    lignes = 1000

    def vers_image(self, lon, lat):
        return (56 - lat) * 1000, (lon - 5) * 1000


def test_les_lignes_xview3_sont_comptees_de_bas_en_haut():
    lieux = np.array([[5.2, 55.9], [5.3, 55.4]])  # lignes 100 et 600 en partant du haut
    droits = ia_xview3.redresser(objets((899, 200, NAVIRE), (399, 300, NAVIRE)), lieux, FausseGeometrie())
    assert droits["ligne"].tolist() == [100, 600]


def test_des_etiquettes_deja_droites_sont_refusees():
    lieux = np.array([[5.2, 55.9], [5.3, 55.4]])
    with pytest.raises(SystemExit, match="latitude"):
        ia_xview3.redresser(objets((100, 200, NAVIRE), (600, 300, NAVIRE)), lieux, FausseGeometrie())


def test_sans_etiquettes_le_message_dit_quoi_faire(tmp_path):
    with pytest.raises(SystemExit, match="Inscris-toi"):
        ia_xview3.lire_etiquettes(tmp_path / "GRD_train.csv")


def test_un_mauvais_fichier_est_refuse(tmp_path):
    (tmp_path / "GRD_train.csv").write_text("a,b\n1,2\n")
    with pytest.raises(SystemExit, match="colonnes"):
        ia_xview3.lire_etiquettes(tmp_path / "GRD_train.csv")


def test_l_entrainement_reste_loin_de_l_examen():
    gardes = ia_xview3.loin_de(np.array([[5.0, 58.0], [5.0, 58.3]]), np.array([[5.0, 58.05]]), 15_000)
    assert gardes.tolist() == [False, True]


def test_la_mer_au_large_evite_les_cotes():
    terres = shapely.STRtree([shapely.box(4.0, 57.0, 5.0, 59.0)])
    mer = ia_xview3.mer_au_large([4.5, 57.5, 6.0, 58.5], terres, 1000)
    assert not mer.contains(shapely.Point(4.8, 58)) and not mer.contains(shapely.Point(5.01, 58))
    assert mer.contains(shapely.Point(5.03, 58))


def test_les_trois_lieux_xview3_sont_separes():
    a, b = REGLES["xview3"]["reglage"]["lieu"], REGLES["xview3"]["examen"]["lieu"]
    assert a["lat_max"] < b["lat_min"]


def test_l_extrait_xview3_reste_sous_2_go():
    parts = [REGLES["xview3"][p] for p in ia_morceaux.PARTS]
    total = sum(p["images"] * p["morceaux_par_image"] for p in parts) * ia_xview3.OCTETS_PAR_MORCEAU
    assert total < config.TELECHARGEMENT_MAX_SANS_ACCORD


# --- Mes images ---


def test_la_bonne_reponse_vient_de_l_ais():
    def point(ligne, statut):
        return {"ligne": ligne, "colonne": 500.0, "statut": statut}

    navire = {"ligne_radar": 505.0, "colonne_radar": 500.0, "longueur_m": 90}
    rate = {"ligne_radar": 2000.0, "colonne_radar": 500.0, "longueur_m": None}
    p = [point(500.0, "avec_ais"), point(700.0, "structure"), point(900.0, "non_identifie"), point(1100.0, "faible")]
    o = ia_danemark.bonne_reponse(p, [navire, rate], [])
    assert o["ligne"].tolist() == [500, 2000, 700, 900] and o["genre"].tolist() == [NAVIRE, NAVIRE, FIXE, INCERTAIN]


def test_aucune_image_n_est_dans_deux_parts():
    images = [tuple(i) for part in ia_morceaux.PARTS for i in REGLES["danemark"][part]]
    assert len(images) == len(set(images)) == 4


# --- Le vrai résultat de la répétition ---


@pytest.fixture(scope="module", params=["danemark", "xview3"])
def match(request):
    chemin = config.DONNEES / "propre" / "ia" / request.param / "match.json"
    if not chemin.exists():
        pytest.skip(f"le match {request.param} n'a pas encore été joué")
    return json.loads(chemin.read_text("utf-8"))


def test_reel_tous_les_joueurs_ont_les_memes_navires(match):
    navires = {j["trouves"] + j["rates"] for j in match["examen"]["joueurs"].values()}
    assert len(navires) == 1


def test_reel_le_verdict_suit_les_regles(match):
    joueurs = match["examen"]["joueurs"]
    assert match["gain"] == pytest.approx(joueurs["ia"]["note"] - joueurs["cfar"]["note"], abs=0.002)
    assert match["verdict"] == ia_comparer.verdict(match["gain"], match["tirages_ia_devant"], REGLES["attendu"])


def test_reel_les_fausses_alertes_de_la_v3_ne_sont_pas_inventees(match):
    v3 = match["examen"]["joueurs"].get("v3")
    assert v3 is None if match["jeu"] == "xview3" else v3["fausses"] is None and v3["note"] is None


def test_reel_les_regles_n_ont_pas_change_depuis_le_match(match):
    regles = (config.RACINE / "reglages" / "ia.toml").read_bytes()
    assert match["empreintes"]["regles"] == hashlib.sha256(regles).hexdigest()[:16]


def test_reel_le_reseau_est_celui_de_l_examen(match):
    reseau = ia_entrainer.chemin_du_reseau(match["jeu"]).read_bytes()
    assert match["empreintes"]["reseau"] == hashlib.sha256(reseau).hexdigest()[:16]


def test_reel_aucune_image_xview3_n_est_dans_deux_parts():
    vues = [{c.name.rsplit("_", 2)[0] for c in ia_morceaux.dossier("xview3", p).glob("*.npz")} for p in ia_morceaux.PARTS]
    if not all(vues):
        pytest.skip("les morceaux xView3 ne sont pas préparés")
    assert len(set.union(*vues)) == sum(map(len, vues))


def test_l_examen_xview3_ne_se_passe_pas_deux_fois(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    (tmp_path / "propre" / "ia" / "xview3").mkdir(parents=True)
    (tmp_path / "propre" / "ia" / "xview3" / "match.json").write_text("{}")
    with pytest.raises(SystemExit, match="déjà été passé"):
        ia_comparer.executer("xview3")


def test_le_site_ne_montre_pas_la_repetition(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    (tmp_path / "propre" / "ia" / "danemark").mkdir(parents=True)
    (tmp_path / "propre" / "ia" / "danemark" / "match.json").write_text("{}")
    assert carte_exporter.exporter_ia() is None


def test_reel_aucune_identite_dans_les_morceaux():
    chemins = list(ia_morceaux.dossier("danemark", "examen").glob("*.npz"))
    if not chemins:
        pytest.skip("les morceaux ne sont pas préparés")
    with np.load(chemins[0]) as f:
        assert set(f.files) == {"image", "mer", "objets", "origine", "v3"}
        assert f["objets"].dtype.names == ("ligne", "colonne", "genre", "longueur_m")
