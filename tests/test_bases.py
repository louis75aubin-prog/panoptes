"""Les bases de lancement : celles d'Orbitarium qui sont dans la zone, et un bouton qui mène à leurs satellites."""

import json
import re
import shutil
import subprocess

import pytest

from panoptes import bases, config, navires_jours

PRETS = config.DONNEES / "web" / "bases.json"
avec_node = pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
avec_donnees = pytest.mark.skipif(not PRETS.exists(), reason="bases pas encore reprises")

D_ORBITARIUM = {
    "id": "essai", "nom": "Base d'essai", "pays": "Suède", "lat": 67.88891, "lon": 21.10421, "tirs": 12, "rates": 2,
    "satellites": 30, "en_orbite": 7, "premier": 0, "dernier": 365 * 20, "autre": "pas gardé",
}  # fmt: skip


def node(script: str):
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    return json.loads(re.sub("[\u00a0\u202f]", " ", sortie.stdout))


def fiche(**change) -> dict:
    base = json.dumps(bases.garder(D_ORBITARIUM | change))
    return node(f"""
        import {{ lienDeLaBase, texteDeLaBase }} from "./web/js/bases.js";
        console.log(JSON.stringify({{ texte: texteDeLaBase({base}, "24 décembre 2026"), lien: lienDeLaBase({base}) }}));
    """)


def test_on_ne_garde_que_l_utile():
    garde = bases.garder(D_ORBITARIUM)
    assert garde["lieu"] == [21.104, 67.889] and (garde["de"], garde["a"]) == (1957, 1977)
    assert "autre" not in garde and garde["en_mer"] is False


def test_seules_les_bases_de_la_zone_sont_reprises(tmp_path, monkeypatch):
    en_ligne = [D_ORBITARIUM, D_ORBITARIUM | {"id": "kourou", "lat": 5.2, "lon": -52.8}]
    monkeypatch.setattr(bases, "lire_json", lambda adresse: {"maj_gcat": "24 décembre 2026 à 03:40"} if adresse.endswith("meta.json") else en_ligne)
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    (tmp_path / "web").mkdir()
    ecrit = json.loads(bases.exporter().read_text("utf-8"))
    assert [b["id"] for b in ecrit["bases"]] == ["essai"] and ecrit["pris"] == "24 décembre 2026"
    en_ligne.pop(0)
    with pytest.raises(SystemExit, match="Aucune base"):
        bases.exporter()


@avec_node
def test_la_fiche_et_son_bouton():
    lue = fiche()
    titre, _, suite, phrase, faits, source = lue["texte"]
    assert titre == "Base d'essai" and faits == [["Pays", "Suède"], ["Satellites encore en orbite", "7"]]
    assert phrase == "Base de lancement. 12 tirs vers l'espace, de 1957 à 1977, dont 2 ratés."
    assert "pas de lien avec les bateaux" in suite and "McDowell" in source["nom"]  # l'auteur du catalogue est cité
    assert lue["lien"] == {"nom": "Voir ses satellites", "adresse": "../orbitarium/#base=essai"}


@avec_node
def test_le_bouton_ne_promet_pas_des_satellites_qui_n_existent_plus():
    seule = fiche(tirs=1, rates=1, en_orbite=0, mer=True)
    assert seule["lien"]["nom"] == "Voir ses tirs"
    assert seule["texte"][3] == "Base de lancement. Un seul tir vers l'espace depuis la mer, en 1957, et il a raté."


def test_le_bouton_prend_le_passage_vers_orbitarium():
    page = (config.RACINE / "web" / "index.html").read_text("utf-8")
    assert re.search(r'<a id="fiche-lien"[^>]*data-passage="espace"', page)


@avec_donnees
def test_reel_les_bases_sont_dans_la_zone():
    prets = json.loads(PRETS.read_text("utf-8"))
    zone = config.lire_zone(navires_jours.ZONE)
    assert len(prets["bases"]) == 12 and prets["pris"]
    for b in prets["bases"]:
        lon, lat = b["lieu"]
        assert zone.lon_min <= lon <= zone.lon_max and zone.lat_min <= lat <= zone.lat_max, b["nom"]
        assert 0 <= b["rates"] <= b["tirs"] and 0 <= b["en_orbite"] <= b["satellites"] and b["de"] <= b["a"], b["nom"]
