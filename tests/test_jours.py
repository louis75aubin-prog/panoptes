"""La lecture jour par jour : 12 jours de détections, un fichier par jour, et un gris qui recule."""

import json
import re
import shutil
import subprocess
from datetime import date

import pytest
from shapely.geometry import box, mapping

from panoptes import config, navires_jours

WEB = config.RACINE / "web"
ACCUEIL = (WEB / "index.html").read_text("utf-8")
JOURS = config.DONNEES / "web" / "jours"
avec_node = pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
avec_jours = pytest.mark.skipif(not JOURS.exists(), reason="jours pas encore préparés")

TROIS = [
    {"jour": "2026-11-28", "avec_ais": 10, "sans_ais": 5, "part_non_regardee": 0.7, "part_jamais_regardee": 0.7},
    {"jour": "2026-11-29", "avec_ais": 20, "sans_ais": 6, "part_non_regardee": 0.8, "part_jamais_regardee": 0.5},
    {"jour": "2026-12-02", "avec_ais": 30, "sans_ais": 7, "part_non_regardee": 0.75, "part_jamais_regardee": 0.3},
]


def node(script: str):
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    return json.loads(re.sub("[\u00a0\u202f]", " ", sortie.stdout))


def collection(*formes) -> str:
    return json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": mapping(f)} for f in formes]})


# --- Préparer les fichiers ---


@pytest.fixture
def donnees(tmp_path, monkeypatch):
    """Une mer de 4° sur 4° sans terre à côté, regardée à gauche le premier jour et à droite le second."""
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    monkeypatch.setattr(config, "lire_zone", lambda _: config.Zone("essai", lat_min=50, lat_max=54, lon_min=0, lon_max=4))
    (tmp_path / "web" / "fond").mkdir(parents=True)
    (tmp_path / "web" / "fond" / "terre.geojson").write_text(collection(box(0, 50, 0.5, 54)))
    (tmp_path / "web" / "journee.json").write_text(json.dumps({"jour": "2026-11-24"}))
    for jour, vu in (("2026-11-23", box(0, 50, 2, 54)), ("2026-11-24", box(2, 50, 4, 54))):
        dossier = tmp_path / "propre" / "navires" / jour / navires_jours.ZONE
        dossier.mkdir(parents=True)
        (dossier / "detections.geojson").write_text(collection(box(1, 51, 1.1, 51.1)))
        (dossier / "passages.geojson").write_text(collection(vu))
        (dossier / "source.json").write_text(json.dumps({"avec_ais_associe": 3, "sans_ais_associe": 2}))
    return tmp_path / "web" / "jours"


def test_un_fichier_par_jour_et_un_gris_qui_recule(donnees):
    navires_jours.exporter(date(2026, 11, 23), date(2026, 11, 24))
    # Le premier jour, le gris seul et le gris cumulé sont le même. Le dernier jour est déjà sur la carte.
    assert {f.name for f in donnees.iterdir()} == {"2026-11-23.geojson", "2026-11-23_gris.geojson", "2026-11-24_gris_depuis.geojson", "resume.json"}
    premier, dernier = json.loads((donnees / "resume.json").read_text())
    assert premier["part_non_regardee"] == premier["part_jamais_regardee"] == pytest.approx(0.57, abs=0.05)
    assert dernier["part_non_regardee"] > 0.3 and dernier["part_jamais_regardee"] == 0  # à deux jours, toute la mer a été regardée
    assert (dernier["avec_ais"], dernier["sans_ais"]) == (3, 2)


def test_un_ancien_jour_ne_reste_pas(donnees):
    donnees.mkdir()
    (donnees / "2026-01-01.geojson").write_text("vieux")
    navires_jours.exporter(date(2026, 11, 23), date(2026, 11, 24))
    assert not (donnees / "2026-01-01.geojson").exists()


def test_le_dernier_jour_est_celui_des_enquetes(donnees):
    with pytest.raises(SystemExit, match="jour des enquêtes"):
        navires_jours.exporter(date(2026, 11, 22), date(2026, 11, 23))
    assert not donnees.exists()  # rien n'est effacé ni écrit si la période est mauvaise


@pytest.mark.parametrize("premier, dernier", [("2026-11-24", "2026-11-13"), ("2026-11-24", "2026-11-24"), ("2026-10-01", "2026-11-24")])
def test_une_periode_impossible_est_refusee(premier, dernier):
    with pytest.raises(SystemExit, match="Il faut entre"):
        navires_jours.lister_les_jours(date.fromisoformat(premier), date.fromisoformat(dernier))


# --- La page ---


@avec_node
def test_un_jour_seul_ou_plusieurs_ne_disent_pas_la_meme_chose():
    seul, cumul = node(f"""
        import {{ bilan }} from "./web/js/jours.js";
        console.log(JSON.stringify([bilan({json.dumps(TROIS)}, 1, 1), bilan({json.dumps(TROIS)}, 0, 2)]));
    """)
    assert (seul["avec_ais"], seul["sans_ais"], seul["part_non_regardee"]) == (20, 6, 0.8)
    assert (cumul["avec_ais"], cumul["sans_ais"], cumul["part_non_regardee"]) == (60, 18, 0.3)  # le gris du cumul, pas celui du jour


@avec_node
def test_la_phrase_dit_detections_et_la_bonne_periode():
    phrases = node("""
        import { periode, resumer } from "./web/js/bateaux.js";
        const n = { avec_ais: 50073, sans_ais: 25502 };
        console.log(JSON.stringify([resumer(n, "2026-11-13", "2026-11-24"), periode("2026-11-24"), periode("2026-11-13", "2026-11-24"), periode("2026-11-28", "2026-12-02")]));
    """)
    assert phrases[0] == "75 575 détections du 13 au 24 novembre. 25 502 ne sont reliées à aucun signal."
    assert phrases[1:] == ["le 24 novembre", "du 13 au 24 novembre", "du 28 novembre au 2 décembre"]
    assert "un même navire peut être vu plusieurs fois" in ACCUEIL
    assert not re.search(r"bateaux vus|Tous les bateaux", ACCUEIL)


@avec_node
def test_un_point_garde_son_jour():
    assert node("""
        import { jourDuPoint } from "./web/js/jours.js";
        import { couches } from "./web/js/bateaux.js";
        console.log(JSON.stringify(["2026-11-13", ""].map((jour) => jourDuPoint(couches((c) => c, jour)[0].source, "2026-11-24"))));
    """) == ["2026-11-13", "2026-11-24"]


def test_les_deux_couleurs_ont_la_meme_taille_quand_les_jours_s_ajoutent():
    """Sinon l'orange, plus gros, couvre la mer alors qu'il ne compte que pour un tiers."""
    jours = (WEB / "js" / "jours.js").read_text("utf-8")
    assert "(plusieurs ? PLUSIEURS_JOURS : [bleu, orange][rang])[reglage]" in jours


# --- Les vrais fichiers ---


@avec_jours
def test_reel_douze_jours_et_les_comptes_sont_justes():
    resume = json.loads((JOURS / "resume.json").read_text("utf-8"))
    assert [r["jour"] for r in resume] == [f"2026-11-{n}" for n in range(13, 25)]
    for r in resume[:-1]:
        points = json.loads((JOURS / f"{r['jour']}.geojson").read_text("utf-8"))["features"]
        ais = [p["properties"]["ais"] for p in points]
        assert (sum(ais), len(ais) - sum(ais)) == (r["avec_ais"], r["sans_ais"]), r["jour"]
        assert set(points[0]["properties"]) == {"ais", "type", "longueur_m", "minute"}  # aucune identité
    jamais = [r["part_jamais_regardee"] for r in resume]
    assert jamais == sorted(jamais, reverse=True) and all(r["part_jamais_regardee"] <= r["part_non_regardee"] for r in resume)


@avec_jours
def test_reel_le_dernier_jour_est_exactement_celui_de_la_carte():
    carte = json.loads((JOURS.parent / "journee.json").read_text("utf-8"))
    dernier = json.loads((JOURS / "resume.json").read_text("utf-8"))[-1]
    assert dernier["jour"] == carte["jour"]
    assert {c: dernier[c] for c in carte["navires"]} == carte["navires"]
