"""La détection radar, vérifiée d'abord sur une mer inventée dont on connaît la réponse."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
import shapely

from panoptes import config, cotes, radar_associer, radar_trier
from panoptes import radar_detecter as det
from panoptes.radar_geometrie import PIXEL_M, PriseDeVue

VUE = PriseDeVue(
    debut_s=60_000,
    fin_s=60_025,
    derniere_ligne=16_000,
    colonnes=np.array([0, 26_000]),
    distances_m=np.array([800_000.0, 960_000.0]),
    incidences=np.array([30.0, 46.0]),
    hauteur_mer_m=37,
    bandes=((9_000, 1717.0), (18_000, 1452.0), (26_000, 1686.0)),
)


def fausse_mer(graine: int, taille: int = 400) -> np.ndarray:
    """Le grain d'une vraie image radar : la moyenne de 4 mesures bruitées."""
    hasard = np.random.default_rng(graine)
    return 40 * np.sqrt(hasard.gamma(4, 1 / 4, (taille, taille)))


def chercher(navires=(), mer=None, seuil=det.SEUIL):
    """Pose des navires (ligne, colonne, hauteur, largeur, éclat) sur deux images, puis cherche."""
    images = {"vv": fausse_mer(1), "vh": fausse_mer(2)}
    for ligne, colonne, hauteur, largeur, eclat in navires:
        for image in images.values():
            image[ligne : ligne + hauteur, colonne : colonne + largeur] = 40 * eclat
    mer = np.ones((400, 400), bool) if mer is None else mer
    return det.regrouper(det.combiner({n: det.ecart_a_la_mer(i, mer) for n, i in images.items()}), seuil)


# --- Le CFAR ---


def test_une_mer_vide_ne_donne_aucune_fausse_alerte():
    assert chercher() == []


def test_un_navire_est_trouve_au_bon_endroit():
    (navire,) = chercher([(200, 150, 10, 3, 6)])
    assert navire["ligne"] == pytest.approx(204.5, abs=1)
    assert navire["colonne"] == pytest.approx(151, abs=1)
    assert 90 <= navire["longueur_m"] <= 130


def test_un_gros_navire_ne_cache_pas_son_petit_voisin():
    trouves = chercher([(180, 150, 40, 8, 60), (195, 190, 6, 3, 6)])
    assert len(trouves) == 2


def test_la_terre_n_est_pas_fouillee():
    mer = np.ones((400, 400), bool)
    mer[:, 200:] = False
    assert chercher([(200, 300, 10, 3, 60)], mer) == []


def test_un_grain_isole_n_est_pas_un_navire():
    assert chercher([(200, 150, 1, 1, 8)], seuil=5) == []


def test_contraste():
    image = fausse_mer(3, 121)
    assert det.contraste(image) < 5
    image[58:63, 59:62] = 400
    assert det.contraste(image) > 10
    assert np.isnan(det.contraste(np.zeros((121, 121))))  # bord noir : on ne sait pas


# --- La géométrie ---


def test_un_navire_qui_s_eloigne_du_satellite_est_dessine_plus_bas():
    assert VUE.decalage_lignes(13_000, 0) == 0
    decalage = VUE.decalage_lignes(13_000, 10) * PIXEL_M
    assert decalage == pytest.approx(-880_000 / 7_590 * 10 * np.sin(np.radians(38)))
    assert VUE.decalage_lignes(13_000, -10) == -VUE.decalage_lignes(13_000, 10)


def test_la_hauteur_de_la_mer_rapproche_l_image_du_satellite():
    pres, loin = VUE.decalage_colonnes([0, 26_000]) * PIXEL_M
    assert pres == pytest.approx(-37 / np.tan(np.radians(30)))
    assert pres < loin < 0


def test_un_fantome_apparait_a_quelques_kilometres():
    assert 4_000 < VUE.distance_fantome(13_000) * PIXEL_M < 6_000


def test_l_heure_de_chaque_ligne():
    assert VUE.heure(0) == 60_000
    assert VUE.heure(16_000) == 60_025


# --- Le tri ---


def trier(images=None, structure=False, voies=np.empty((0, 5)), avant=(), **champs):
    if images is None:
        images = {"vv": fausse_mer(4, 1400), "vh": fausse_mer(5, 1400)}
        for image in images.values():
            image[698:703, 698:703] = 400
    point = {"ligne": 700, "colonne": 700, "longueur_m": 60, "ecart": 30, **champs}
    return radar_trier.raison_d_ecarter(point, structure, voies, images, VUE, list(avant))


def test_un_point_net_et_isole_est_garde():
    assert trier() is None


def test_les_raisons_d_ecarter_un_point():
    deja_la = fausse_mer(6, 121)
    deja_la[58:63, 58:63] = 400
    assert trier(structure=True) == "structure"
    assert trier(avant=[deja_la]) == "deja_la"
    assert trier(avant=[fausse_mer(6, 121)]) is None
    assert trier(longueur_m=500) is None  # un navire très brillant bave sur l'image
    assert trier(longueur_m=300, ecart=15) == "forme"
    assert trier(ecart=8) == "faible"


def test_un_camion_sur_un_pont_n_est_pas_un_navire():
    pont = np.array([[0, 0, 0, 2_000, 130]], float)  # tout droit vers la droite de l'image
    decalage = float(VUE.decalage_lignes(700, 80 / 3.6))  # un camion à 80 km/h
    vitesses = radar_trier.vitesses_possibles
    assert vitesses(decalage, 700, pont, VUE) == pytest.approx([80])
    assert vitesses(-decalage, 700, pont, VUE) == pytest.approx([80])  # dans l'autre sens
    assert len(vitesses(2 * decalage, 700, pont, VUE)) == 0  # 160 km/h : trop vite pour une route
    assert len(vitesses(decalage, 2_500, pont, VUE)) == 0  # pas de pont sur cette colonne
    penche = np.array([[0, 0, 2_000, 2_000, 130]], float)  # à 45°, seule une partie de la vitesse compte
    assert vitesses(700 + decalage, 700, penche, VUE) == pytest.approx([80 * np.sqrt(2)])
    assert trier(voies=pont + [700 - decalage, 0, 700 - decalage, 0, 0]) == "vehicule"


def test_un_fantome_a_besoin_d_un_objet_tres_brillant_a_la_bonne_distance():
    images = {"vv": fausse_mer(4, 1400), "vh": fausse_mer(5, 1400)}
    images["vv"][698:703, 698:703] = 200
    distance = VUE.distance_fantome(700)
    images["vv"][700 + distance, 700] = 6_000
    assert trier(images) == "fantome"
    images["vv"][700 + distance, 700] = 40
    images["vv"][700 + distance - 60, 700] = 6_000  # brillant, mais pas à la bonne distance
    assert not radar_trier.est_un_fantome(images, 700, 700, distance)


def test_un_reflet_est_sur_la_ligne_ou_la_colonne_d_un_objet_enorme():
    images = {"vv": np.full((400, 400), 40.0)}
    images["vv"][200, 200] = 200
    images["vv"][200, 300] = 5_000
    assert radar_trier.est_un_reflet(images, 200, 200)
    images["vv"][200, 300] = 40
    images["vv"][280, 300] = 5_000  # en diagonale : aucun reflet possible
    assert not radar_trier.est_un_reflet(images, 200, 200)


def test_chaque_raison_est_expliquee():
    raisons = {"structure", "vehicule", "reflet", "fantome", "deja_la", "forme", "faible", "ais_incertain", "ais_fige", "avec_ais", "non_identifie"}
    assert set(radar_trier.RAISONS) == raisons


# --- L'association ---


def test_jamais_deux_points_pour_un_navire():
    points = np.array([[0.0, 0.0], [0.0, 3.0]])
    navires = np.array([[0.0, 1.0]])
    assert radar_associer.associer(points, navires, np.array([150])) == {0: 0}


def test_le_meilleur_ensemble_et_pas_le_plus_proche_d_abord():
    # Le point 1 est le plus proche des deux navires, mais le point 0 n'en a qu'un à portée.
    points = np.array([[0.0, 0.0], [0.0, 12.0]])
    navires = np.array([[0.0, 10.0], [0.0, 20.0]])
    assert radar_associer.associer(points, navires, np.array([150, 150])) == {0: 0, 1: 1}


def test_trop_loin_n_est_pas_associe():
    assert radar_associer.associer(np.array([[0.0, 0.0]]), np.array([[0.0, 16.0]]), np.array([150])) == {}
    assert radar_associer.associer(np.empty((0, 2)), np.array([[0.0, 16.0]]), np.array([150])) == {}


def test_les_navires_rates_sont_comptes_par_taille():
    navires = [{"longueur_m": n} for n in (20, 25, 100, None)]
    bilan = radar_associer.rates_par_taille(navires, vus={0, 2})
    assert bilan["moins de 30 m"] == {"navires": 2, "rates": 1}
    assert bilan["60 m et plus"] == {"navires": 1, "rates": 0}
    assert bilan["taille inconnue"] == {"navires": 1, "rates": 1}


def test_le_tri_est_juge_sur_les_navires_confirmes():
    navires = [{"longueur_m": n} for n in (20, 100, 200)]
    raisons = ["fantome", None, "forme"]  # le premier point brillant n'est relié à aucun navire
    juge = radar_associer.juger_le_tri(raisons, couples={1: 2, 2: 1}, visibles=navires)
    assert (juge["navires"], juge["gardes"], juge["raisons"]) == (2, 1, {"forme": 1})
    assert juge["par_taille"]["60 m et plus"] == {"navires": 2, "rates": 1}


def test_un_navire_dans_le_bord_noir_n_est_pas_un_rate():
    image = np.zeros((10, 10))
    image[5, 5] = 40
    navires = [
        {"lon_radar": 1, "lat_radar": 1, "ligne_radar": ligne, "colonne_radar": 5} for ligne in (5, 0)
    ]
    assert radar_associer.navires_visibles(navires, image, shapely.box(0, 0, 2, 2)) == navires[:1]


@pytest.mark.parametrize(
    "point, montre",
    [
        ({"statut": "non_identifie"}, True),
        ({"statut": "faible"}, False),
        ({"statut": "avec_ais", "navire": {"type": "cargo", "longueur_m": 90}}, True),
        ({"statut": "avec_ais", "navire": {"type": "plaisance", "longueur_m": 40}}, False),
        ({"statut": "avec_ais", "navire": {"type": "peche", "longueur_m": 12}}, False),
        ({"statut": "avec_ais", "navire": {"type": "autre", "longueur_m": None}}, False),
    ],
)
def test_ni_plaisance_ni_petit_bateau_sur_la_carte(point, montre):
    assert radar_associer.a_montrer(point) is montre


# --- Contrôle sur les vraies données ---

REGLAGE, VERIFICATION_1, VERIFICATION_2 = "2026-11-24/danemark", "2026-11-24/skagerrak", "2026-11-20/baltique"
VERIFICATION_3 = "2026-11-29/kattegat_nord"


@pytest.fixture(scope="module", params=[REGLAGE, VERIFICATION_1, VERIFICATION_2, VERIFICATION_3])
def vrai(request):
    dossier = config.DONNEES / "propre" / "radar" / request.param
    if not (dossier / "mesures.json").exists():
        pytest.skip("image radar non traitée")
    lire = lambda nom: json.loads((dossier / nom).read_text("utf-8"))
    return SimpleNamespace(
        zone=dossier.name, dossier=dossier,
        mesures=lire("mesures.json"), navires=lire("navires.geojson")["features"],
        points=lire("tri.json"), cases=lire("fiabilite_ais.json"),
    )


def test_pres_d_un_navire_fige():
    fige = {"ligne_radar": 0, "colonne_radar": 0, "longueur_m": 100, "incertitude_m": 600}
    points = [{"ligne": 0, "colonne": 79}, {"ligne": 0, "colonne": 81}]  # la limite : 600 + 150 + 50 m, donc 80 pixels
    assert radar_associer.pres_d_un_navire_fige(points, [fige]).tolist() == [True, False]
    assert radar_associer.pres_d_un_navire_fige(points, []).tolist() == [False, False]


@pytest.mark.parametrize("vrai", [REGLAGE], indirect=True)
def test_reel_l_image_de_reglage(vrai):
    ais = vrai.mesures["ais"]
    assert ais["navires_visibles"] >= 90
    assert ais["rates"] / ais["navires_visibles"] <= 0.05
    assert ais["par_taille"]["60 m et plus"]["rates"] == 0
    assert ais["ecart_median_m"] < 50
    assert ais["couples_dus_au_hasard"] <= 3


@pytest.mark.parametrize("vrai", [VERIFICATION_1, VERIFICATION_2, VERIFICATION_3], indirect=True)
def test_reel_les_images_de_verification_repondent_aux_attentes(vrai):
    """Les attentes ont été écrites dans le fichier de zone avant le premier essai."""
    attendu, ais, gfw = config.lire_fichier_zone(vrai.zone)["attendu"], vrai.mesures["ais"], vrai.mesures["gfw"]
    grands = ais["par_taille"]["60 m et plus"]
    assert ais["rates"] / ais["navires_visibles"] <= attendu["part_ratee_max"]
    assert grands["rates"] / grands["navires"] <= attendu["part_ratee_grands_max"]
    assert gfw["retrouvees"] / gfw["detections"] >= attendu["part_gfw_retrouvee_min"]
    assert ais["ecart_median_m"] <= attendu["ecart_median_max_m"]


@pytest.mark.parametrize("vrai", [VERIFICATION_2, VERIFICATION_3], indirect=True)
def test_reel_peu_de_points_inexpliques(vrai):
    attendu = config.lire_fichier_zone(vrai.zone)["attendu"]
    pour_10000_km2 = vrai.mesures["statuts"].get("non_identifie", 0) / vrai.mesures["mer_regardee_km2"] * 10_000
    assert pour_10000_km2 <= attendu["non_identifies_pour_10000_km2_max"]


def test_reel_la_vitesse_annoncee_confirme_les_positions_repetees(vrai):
    """Sur une journée entière : la règle ne doit pas prendre des navires arrêtés pour des navires en route."""
    attendu, r = config.lire_fichier_zone("kattegat_nord")["attendu"], vrai.mesures["ais"]["repetitions"]
    assert r["confirmees_par_la_vitesse"] / r["longues"] >= attendu["part_repetitions_confirmees_min"]
    assert r["annoncees_a_l_arret"] / r["longues"] <= attendu["part_repetitions_a_l_arret_max"]


@pytest.mark.parametrize("vrai", [VERIFICATION_2], indirect=True)
def test_reel_les_deux_cargos_a_l_ais_faux_sont_expliques(vrai):
    """Trouvés à la main le 23 décembre 2026 : ils étaient « non identifiés » alors que leur AIS se trompait."""
    def statut(lat, lon):
        return min(vrai.points, key=lambda p: abs(p["lat"] - lat) + abs(p["lon"] - lon))["statut"]

    assert statut(55.5526, 14.9675) == "ais_fige"  # 245 m, même position pendant 21 minutes
    assert statut(55.1680, 13.8846) == "avec_ais"  # 179 m, une seule position répétée


def test_reel_le_tri_garde_les_grands_navires(vrai):
    grands = vrai.mesures["sans_leur_ais"]["par_taille"]["60 m et plus"]
    assert grands["rates"] / grands["navires"] <= 0.15


def test_reel_la_regle_des_vehicules_cache_peu_de_vrais_navires(vrai):
    assert vrai.mesures["navires_ais_dans_une_zone_de_vehicules"] <= 5


def test_reel_global_fishing_watch_voit_la_meme_chose(vrai):
    gfw = vrai.mesures["gfw"]
    assert gfw["retrouvees"] / gfw["detections"] >= 0.95
    # Un seul cas, dans le Kattegat : leur programme compte deux détections, à 189 m l'une de l'autre, là où
    # je vois un seul cargo de 229 m.
    assert gfw["ratees_avec_ais"] <= 1


def test_reel_chaque_point_a_un_seul_statut(vrai):
    assert sum(vrai.mesures["statuts"].values()) == vrai.mesures["points_brillants"] == len(vrai.points)


def test_reel_un_seuil_plus_haut_rate_plus_de_navires(vrai):
    essais = vrai.mesures["seuils"]
    assert [e["navires_rates"] for e in essais] == sorted(e["navires_rates"] for e in essais)
    assert [e["points_sans_ais"] for e in essais] == sorted((e["points_sans_ais"] for e in essais), reverse=True)


def test_reel_aucun_non_identifie_sans_ais_fiable_ni_pres_des_cotes(vrai):
    cases = {tuple(c["case"]): c["fiable"] for c in vrai.cases}
    mer = cotes.mer(vrai.zone).buffer(0.002)  # 200 m de tolérance : le point est déplacé après la recherche
    for o in vrai.navires:
        if not o["properties"]["ais"]:
            lon, lat = o["geometry"]["coordinates"]
            assert radar_associer.case_fiable(lon, lat, cases)
            assert mer.contains(shapely.Point(lon, lat))


def test_reel_aucune_identite_dans_les_fichiers_prepares(vrai):
    assert {cle for o in vrai.navires for cle in o["properties"]} == {
        "ais", "type", "longueur_m", "contraste", "gfw", "minute"
    }
    assert {cle for p in vrai.points for cle in p.get("navire", {})} == {"type", "longueur_m", "vitesse_noeuds"}
    for chemin in vrai.dossier.iterdir():
        assert "mmsi" not in chemin.read_text("utf-8").lower(), chemin.name
