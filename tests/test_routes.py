"""Les routes des cargos : retrouvées quand elles existent, absentes quand il n'y en a pas, et vérifiées avec d'autres jours."""

import json
import re
import shutil
import subprocess

import numpy as np
import pytest
import shapely
from shapely.geometry import box, shape

from panoptes import config, navires_jours, routes

PRETES = config.DONNEES / "web" / "routes.geojson"
avec_node = pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
avec_donnees = pytest.mark.skipif(not PRETES.exists(), reason="routes pas encore calculées")

ZONE = config.Zone("essai", lat_min=40, lat_max=50, lon_min=0, lon_max=15)
TOUT = box(-1, 39, 16, 51)
HASARD = np.random.default_rng(7)


def sur_une_ligne(combien: int, ecart_km: float = 3) -> np.ndarray:
    """Des cargos le long d'une route qui monte de (2, 42) à (13, 48), à quelques km près."""
    t = HASARD.uniform(0, 1, combien)
    return np.column_stack([2 + 11 * t, 42 + 6 * t]) + HASARD.normal(0, ecart_km / 111, (combien, 2))


def partout(combien: int) -> np.ndarray:
    return HASARD.uniform([0, 40], [15, 50], (combien, 2))


def test_une_route_est_retrouvee():
    morceaux = routes.tracer(routes.Grille(ZONE), np.concatenate([sur_une_ligne(600), partout(100)]), [TOUT])
    trouvees = shapely.union_all([shapely.LineString(ligne) for ligne, _ in morceaux])
    vraie = shapely.LineString([(2, 42), (13, 48)])
    assert trouvees.intersection(vraie.buffer(0.1)).length > 0.8 * vraie.length  # presque toute la route
    assert trouvees.difference(vraie.buffer(0.25)).length < 0.1 * vraie.length  # et presque rien ailleurs


def test_sans_route_presque_rien_n_est_trace():
    morceaux = routes.tracer(routes.Grille(ZONE), partout(700), [TOUT])
    assert sum(routes.longueur_km(ligne)[-1] for ligne, _ in morceaux) < 1500  # une route tous les 700 km de côté, au pire


def test_je_dessine_les_routes_pas_les_passages_du_satellite():
    """Le satellite regarde dix fois plus souvent une bande. Il y voit dix fois plus de cargos, mais ce n'est pas une route."""
    grille = routes.Grille(ZONE)
    bande = box(7, 39, 9, 51)
    points = np.concatenate([partout(3000), HASARD.uniform([7, 40], [9, 50], (3600, 2))])
    densite, _ = routes.frequentation(grille, points, [TOUT] + 9 * [bande])
    dedans, dehors = densite[60:140, 150:170].mean(), densite[60:140, 60:100].mean()
    assert dedans == pytest.approx(dehors, rel=0.2)


def test_un_navire_a_l_ancre_ne_compte_qu_une_fois():
    ancre = np.array([[5.0012, 45.0012], [5.0034, 45.0021], [5.0051, 45.0043], [5.02, 45.0]])
    assert len(routes.sans_les_ancres(ancre)) == 2


def test_une_route_n_entre_pas_dans_les_terres():
    grille = routes.Grille(ZONE, [box(6, 39, 9, 51)])
    morceaux = routes.tracer(grille, sur_une_ligne(800), [TOUT])
    dans_les_terres = box(6.2, 39, 8.8, 51)
    assert morceaux and not any(shapely.LineString(ligne).intersects(dans_les_terres) for ligne, _ in morceaux)


def test_un_trait_epais_devient_fin_sans_etre_coupe():
    trait = np.zeros((40, 60), bool)
    trait[18:23, 5:55] = True
    fin = routes.amincir(trait)
    assert fin.sum(axis=0).max() == 1 and fin[:, 10:50].any(axis=0).all()


def test_suivre_un_croisement():
    traits = np.zeros((11, 11), bool)
    traits[5, :] = traits[:, 5] = True
    chemins = routes.suivre(traits)
    assert len(chemins) == 4 and {tuple(map(len, chemins))} == {(6, 6, 6, 6)}
    assert all((5, 5) in (c[0], c[-1]) for c in chemins)


def test_suivre_une_boucle():
    rond = np.zeros((7, 7), bool)
    rond[1, 1:6] = rond[5, 1:6] = rond[1:6, 1] = rond[1:6, 5] = True
    (boucle,) = routes.suivre(rond)
    assert boucle[0] == boucle[-1] and len(set(boucle)) == 16


def test_la_verification_fait_la_difference():
    grille = routes.Grille(ZONE)
    vraie = routes.verifier(grille, [sur_une_ligne(300) for _ in range(4)], [[TOUT]] * 4)
    assert vraie["dessus"] > 0.8 and vraie["hasard"] < 0.2
    fausse = routes.verifier(grille, [partout(300) for _ in range(4)], [[TOUT]] * 4)
    assert abs(fausse["dessus"] - fausse["hasard"]) < 0.06  # sans route, pas mieux que le hasard : l'essai ne se flatte pas


@avec_node
def test_le_texte_donne_l_essai_et_le_hasard():
    bilan = {"premier": "2026-11-13", "dernier": "2026-11-24", "cargos": 21153, "essai": {"dessus": 0.39, "hasard": 0.05, "pres_km": 15}}
    script = f'import {{ resumer }} from "./web/js/routes.js"; console.log(JSON.stringify(resumer({json.dumps(bilan)})));'
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    texte = re.sub("[\u00a0\u202f]", " ", json.loads(sortie.stdout))
    assert "21 153 détections de cargos, du 13 au 24 novembre" in texte and "pas une carte officielle" in texte
    assert "39 %" in texte and "5 %" in texte and "15 km" in texte


def test_les_routes_sont_eteintes_au_depart():
    page = (config.RACINE / "web" / "index.html").read_text("utf-8")
    interrupteurs = re.findall(r'<input[^>]*name="routes"[^>]*>', page)
    assert len(interrupteurs) == 2 and not any("checked" in i for i in interrupteurs)
    assert "fetch" not in (config.RACINE / "web" / "js" / "routes.js").read_text("utf-8").split("export async function allumer")[0]


@avec_donnees
def test_reel_les_routes_valent_mieux_que_le_hasard():
    lues = json.loads(PRETES.read_text("utf-8"))
    essai = lues["bilan"]["essai"]
    assert essai["dessus"] > 5 * essai["hasard"] and essai["cargos"] > 20_000
    zone = config.lire_zone(navires_jours.ZONE)
    toutes = shapely.union_all([shape(f["geometry"]) for f in lues["features"]])
    ouest, sud, est, nord = toutes.bounds
    assert zone.lon_min <= ouest and est <= zone.lon_max and zone.lat_min <= sud and nord <= zone.lat_max
    assert {f["properties"]["niveau"] for f in lues["features"]} == {1, 2, 3}


@avec_donnees
def test_reel_les_grandes_routes_connues_y_sont():
    """Quatre endroits où tout le monde sait que des cargos passent."""
    toutes = shapely.union_all([shape(f["geometry"]) for f in json.loads(PRETES.read_text("utf-8"))["features"]])
    for nom, lieu in {"Manche": (-2.5, 50.0), "Gibraltar": (-5.6, 35.95), "Algérie": (3.0, 37.2), "Baltique": (15.0, 55.1)}.items():
        assert toutes.distance(shapely.Point(lieu)) < 0.3, nom
