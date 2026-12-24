"""Les 7 passages : un cadre, trois phrases, une source, et un compte qui dit quand le satellite n'est pas passé."""

import json
import re
import shutil
import subprocess
from datetime import date

import pytest
import shapely
from shapely.geometry import Point, box, mapping

from panoptes import config, detroits, navires_jours

WEB = config.RACINE / "web"
CARTE = (WEB / "js" / "carte.js").read_text("utf-8")
PRETS = config.DONNEES / "web" / "detroits.json"
avec_node = pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
avec_donnees = pytest.mark.skipif(not PRETS.exists(), reason="passages pas encore comptés")

JOURS = ["2026-11-22", "2026-11-23", "2026-11-24"]
ESSAI = {
    "id": "essai",
    "nom": "Détroit d'essai",
    "court": "Essai",
    "limites": [0, 50, 2, 52],
    "phrases": ["Un.", "Deux.", "Trois."],
    "source": {"nom": "NASA", "url": "https://science.nasa.gov/"},
    "comptes": [
        {"avec_ais": 1, "sans_ais": 0, "part_regardee": 0.5, "part_regardee_depuis": 0.5},
        {"avec_ais": 30, "sans_ais": 9, "part_regardee": 0.6, "part_regardee_depuis": 0.9},
        {"avec_ais": 0, "sans_ais": 0, "part_regardee": 0.0, "part_regardee_depuis": 0.9},
    ],
}


def node(script: str):
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    return json.loads(re.sub("[\u00a0\u202f]", " ", sortie.stdout))


def fiche(premier: str, dernier: str, detroit=ESSAI, jours=JOURS) -> list:
    return node(f"""
        import {{ texteDuDetroit }} from "./web/js/detroits.js";
        console.log(JSON.stringify(texteDuDetroit({json.dumps(detroit)}, {json.dumps(jours)}, "{premier}", "{dernier}")));
    """)


# --- Les textes ---


def test_sept_passages_trois_phrases_et_une_source_chacun():
    lus = detroits.lire_les_detroits()
    assert [d["court"] for d in lus] == ["Gibraltar", "Pas de Calais", "Détroits danois", "Bosphore", "Suez", "Bab-el-Mandeb", "Ormuz"]
    zone = config.lire_zone(navires_jours.ZONE)
    for d in lus:
        ouest, sud, est, nord = d["limites"]
        assert zone.lon_min <= ouest < est <= zone.lon_max and zone.lat_min <= sud < nord <= zone.lat_max, d["nom"]
        assert all(p.endswith(".") and len(p) < 140 for p in d["phrases"]) and d["source"]["nom"], d["nom"]


def test_les_phrases_n_accusent_personne():
    texte = json.dumps(detroits.lire_les_detroits(), ensure_ascii=False)
    assert not re.search(r"illégal|suspect|espion|coupable|attaqu|Iran|Houthi|Russie|fantôme", texte)


def test_un_chiffre_qui_peut_changer_est_date():
    for d in detroits.lire_les_detroits():
        for phrase in d["phrases"]:
            if "%" in phrase or "quart" in phrase:
                assert "2026" in phrase, phrase


def test_il_faut_trois_phrases_et_une_source(tmp_path, monkeypatch):
    (tmp_path / "zones").mkdir()
    (tmp_path / "zones" / "detroits.toml").write_text('[[detroits]]\nnom = "X"\nphrases = ["Une."]\nsource = { nom = "a", url = "https://a.fr" }\n')
    monkeypatch.setattr(config, "RACINE", tmp_path)
    with pytest.raises(ValueError, match="trois phrases"):
        detroits.lire_les_detroits()


# --- Les comptes ---


def test_on_ne_compte_que_dans_le_cadre():
    zone = config.Zone("essai", lat_min=50, lat_max=52, lon_min=0, lon_max=2)
    points = [
        {"geometry": mapping(Point(lon, lat)), "properties": {"ais": ais}}
        for lon, lat, ais in [(1, 51, True), (0, 50, False), (2, 51, True), (1, 52, True), (3, 51, False)]
    ]
    assert detroits.compter(points, zone) == {"avec_ais": 1, "sans_ais": 1}  # un point au bord est dans un seul cadre


def test_la_part_regardee_ne_compte_que_la_mer():
    zone = config.Zone("essai", lat_min=50, lat_max=52, lon_min=0, lon_max=2)
    terre = box(-1, 49, 1, 53)  # la moitié gauche du cadre
    assert detroits.part_regardee(terre, [], zone) == 0
    assert detroits.part_regardee(terre, [box(0.9, 49, 3, 53)], zone) == 1
    assert detroits.part_regardee(terre, [box(0.9, 49, 1.5, 53)], zone) == pytest.approx(0.5, abs=0.011)  # sans la marge du gris de la carte
    assert detroits.part_regardee(terre, [box(0.9, 49, 1.01, 53)], zone) == 0  # une bande de côte n'est pas un passage
    assert detroits.part_regardee(terre, [box(-1, 49, 0.5, 53)], zone) == 0  # il n'a vu que la terre


# --- La fiche ---


@avec_node
def test_la_fiche_donne_le_compte_les_phrases_et_la_source():
    titre, lignes, suite, phrase, faits, source = fiche("2026-11-23", "2026-11-23")
    assert (titre, phrase, source) == ("Détroit d'essai", "Un. Deux. Trois.", ESSAI["source"])
    assert faits == [["23 novembre", "39 détections"], ["Sans signal", "9"], ["Mer regardée", "60 %"]]
    assert lignes[0] == ["Satellite passé", "2 jours sur 3 : les 22 et 23"]
    assert "ne veut pas dire pas de navire" in suite


@avec_node
def test_plusieurs_jours_s_ajoutent():
    assert fiche("2026-11-22", "2026-11-24")[4] == [["Du 22 au 24 novembre", "40 détections"], ["Sans signal", "9"], ["Mer regardée", "90 %"]]
    assert fiche("2026-11-22", "2026-11-22")[4][0] == ["22 novembre", "1 détection"]


@avec_node
def test_sans_passage_la_fiche_le_dit_et_n_ecrit_pas_zero():
    texte = fiche("2026-11-24", "2026-11-24")
    assert texte[4] == [["24 novembre", "Satellite pas passé"], ["Il est passé", "les 22 et 23"]]
    assert "0 détection" not in json.dumps(texte, ensure_ascii=False)
    un_bout = {**ESSAI, "comptes": [*ESSAI["comptes"][:2], {**ESSAI["comptes"][2], "part_regardee": 0.03}]}
    # Il a regardé un peu et n'a rien vu : là, zéro est vrai, et le pourcentage dit combien il vaut.
    assert fiche("2026-11-24", "2026-11-24", un_bout)[4] == [["24 novembre", "0 détection"], ["Sans signal", "0"], ["Mer regardée", "3 %"]]


@avec_node
def test_un_seul_jour_de_passage_se_dit_au_singulier():
    un_jour = {**ESSAI, "comptes": [ESSAI["comptes"][0], ESSAI["comptes"][2], ESSAI["comptes"][2]]}
    texte = fiche("2026-11-24", "2026-11-24", un_jour)
    assert texte[4][1] == ["Il est passé", "le 22"] and texte[1][0][1] == "1 jour sur 3 : le 22"


@avec_node
def test_le_cadre_dessine_est_celui_du_compte():
    cadre, rond = node(f"""
        import {{ dessins }} from "./web/js/detroits.js";
        console.log(JSON.stringify(Object.values(dessins([{json.dumps(ESSAI)}])).map((c) => c.features[0].geometry.coordinates)));
    """)
    assert shapely.Polygon(cadre).bounds == tuple(ESSAI["limites"]) and rond == [1, 51]


def test_les_passages_sont_dans_la_vue_bateaux_seulement():
    vues = re.search(r"const VUES = \{(.+?)\n\};", CARTE, re.S)[1]
    assert [ligne.split(":")[0].strip() for ligne in vues.splitlines() if '"detroits"' in ligne] == ["bateaux"]


# --- Les vrais fichiers ---


@avec_donnees
def test_reel_le_fichier_suit_les_textes():
    prets = json.loads(PRETS.read_text("utf-8"))
    for ecrit, pret in zip(detroits.lire_les_detroits(), prets["detroits"], strict=True):
        assert {c: pret[c] for c in ecrit} == ecrit, "relance panoptes.detroits"
        assert len(pret["comptes"]) == len(prets["jours"])


@avec_donnees
def test_reel_les_comptes_sont_ceux_des_points_de_la_carte():
    """Recompté ici autrement, avec les fichiers que la page dessine."""
    prets = json.loads(PRETS.read_text("utf-8"))
    for n, jour in enumerate(prets["jours"]):
        fichier = PRETS.parent / ("navires.geojson" if n == len(prets["jours"]) - 1 else f"jours/{jour}.geojson")
        points = json.loads(fichier.read_text("utf-8"))["features"]
        for d in prets["detroits"]:
            cadre = box(*d["limites"])
            coins = [shapely.Point(p["geometry"]["coordinates"]) for p in points]
            dedans = [p["properties"]["ais"] for p, coin in zip(points, coins, strict=True) if cadre.contains(coin)]
            bord = sum(cadre.touches(coin) for coin in coins)  # posé pile sur le bord : compté ou non selon le côté
            compte = d["comptes"][n]
            assert 0 <= compte["avec_ais"] + compte["sans_ais"] - len(dedans) <= bord, (d["nom"], jour)
            assert 0 <= compte["sans_ais"] - dedans.count(False) <= bord, (d["nom"], jour)


@avec_donnees
def test_reel_le_satellite_n_a_pas_vu_bab_el_mandeb_le_jour_des_enquetes():
    prets = json.loads(PRETS.read_text("utf-8"))
    bab = next(d for d in prets["detroits"] if d["id"] == "bab-el-mandeb")
    assert date.fromisoformat(prets["jours"][-1]) == date(2026, 11, 24)
    assert not any(bab["comptes"][-1][c] for c in ("avec_ais", "sans_ais", "part_regardee"))
    for d in prets["detroits"]:
        assert all(c["part_regardee"] > 0 for c in d["comptes"] if c["avec_ais"] + c["sans_ais"]), d["nom"]  # pas de point sans passage
        depuis = [c["part_regardee_depuis"] for c in d["comptes"]]
        assert depuis == sorted(depuis)
