"""Les câbles abîmés en Baltique : deux sources chacun, un lieu approximatif, aucun accusé, et aucun bateau à côté."""

import json
import math
import re
import shutil
import subprocess
from datetime import date

import pytest
from shapely import make_valid
from shapely.geometry import Point, shape

from panoptes import config, incidents

WEB = config.RACINE / "web"
CARTE = (WEB / "js" / "carte.js").read_text("utf-8")
PRETS = config.DONNEES / "web" / "incidents.json"
LUS = incidents.lire_les_incidents()
avec_node = pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
avec_donnees = pytest.mark.skipif(not PRETS.exists(), reason="incidents pas encore préparés")


def node(script: str):
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    return json.loads(sortie.stdout)


# --- Les textes ---


def test_dix_incidents_depuis_2023_dans_l_ordre_et_avant_mes_images():
    jours = [i["jour"] for i in LUS["incidents"]]
    assert len(jours) == 10 and jours == sorted(jours)
    assert jours[0] >= "2023-01-01" and jours[-1] < "2026-11-13", "aucun incident ne tombe pendant les jours de la carte"
    assert date.fromisoformat(LUS["verifie"]) >= date.fromisoformat(jours[-1])


def test_deux_sources_de_deux_editeurs_chacun():
    for i in LUS["incidents"]:
        sites = {source["url"].split("/")[2] for source in i["sources"]}
        assert len(sites) >= 2 and all(source["nom"] for source in i["sources"]), i["nom"]


def test_aucun_nom_de_navire_ni_de_personne_ni_accusation():
    """Seulement les textes montrés : une adresse de tribunal peut contenir le nom d'un navire."""
    for i in LUS["incidents"]:
        texte = json.dumps({cle: v for cle, v in i.items() if cle != "sources"} | {"noms": [s["nom"] for s in i["sources"]]}, ensure_ascii=False)
        assert not re.search(r"(?i)polar bear|yi peng|eagle|vezhen|fitburg|silver dania|capitaine|sabotage|coupable|illégal|espion|suspect|fantôme|attaqu", texte), i["nom"]


def test_une_condamnation_non_definitive_le_dit():
    for i in LUS["incidents"]:
        if "a condamné" in i["enquete"]:
            assert "nient" in i["enquete"] and "pas définitif" in i["enquete"] and "non définitif" in i["etat"]


def test_un_etat_d_enquete_est_date_ou_dit_que_je_n_ai_pas_trouve():
    for i in LUS["incidents"]:
        assert re.search(r"(?i)20\d\d|je n'ai pas trouvé", i["enquete"]), i["nom"]
        assert i["etat"] != "Résultat inconnu" or "pas trouvé" in i["enquete"], i["nom"]


def test_il_faut_deux_sources_differentes(tmp_path, monkeypatch):
    (tmp_path / "zones").mkdir()
    toml = (config.RACINE / "zones" / "incidents.toml").read_text("utf-8")
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "zones" / "incidents.toml").write_text(re.sub(r'url = "https://[^/"]+/', 'url = "https://exemple.fr/', toml), "utf-8")
    with pytest.raises(ValueError, match="deux sources"):
        incidents.lire_les_incidents()
    (tmp_path / "zones" / "incidents.toml").write_text(toml.replace('etat = "En justice"', 'etat = ""'), "utf-8")
    with pytest.raises(ValueError, match="Il manque etat"):
        incidents.lire_les_incidents()


# --- Les lieux ---


def test_le_lieu_est_en_baltique_et_assez_large_pour_rester_approximatif():
    for i in LUS["incidents"]:
        lon, lat = i["centre"]
        assert 16 < lon < 28 and 54 < lat < 61 and i["rayon_km"] >= 20, i["nom"]
        assert i["indice"].endswith("."), "la fiche dit d'où vient le lieu"


@pytest.mark.skipif(not (config.DONNEES / "web" / "cables_openstreetmap.geojson").exists(), reason="fond de carte absent")
def test_reel_chaque_lieu_est_en_mer_et_touche_un_cable():
    def formes(nom):
        return [make_valid(shape(o["geometry"])) for o in json.loads((config.DONNEES / "web" / nom).read_text("utf-8"))["features"]]

    terre = formes("fond/terre.geojson")
    cables = formes("cables_emodnet.geojson") + formes("cables_openstreetmap.geojson")
    for i in LUS["incidents"]:
        centre = Point(i["centre"])
        assert not any(t.contains(centre) for t in terre), i["nom"]
        km_par_degre = 111.32 * math.cos(math.radians(i["centre"][1]))  # le plus petit des deux : prudent
        assert min(c.distance(centre) for c in cables) * km_par_degre < i["rayon_km"], i["nom"]


# --- La fiche et la carte ---


@avec_node
def test_la_fiche_dit_le_lieu_approximatif_et_qu_aucun_bateau_n_est_lie():
    for i in LUS["incidents"]:
        titre, lignes, suite, phrase, faits, sources = node(f"""
            import {{ texteDeLIncident }} from "./web/js/incidents.js";
            console.log(JSON.stringify(texteDeLIncident({json.dumps(i)}, "{LUS["verifie"]}")));
        """)
        assert titre == i["nom"] and [nom for nom, _ in faits] == ["Date", "Lieu approximatif", "Enquête"]
        assert phrase.endswith("Les bateaux sont cachés : aucun n'est lié à cet incident.") and len(phrase) < 480, i["nom"]
        assert "mon estimation" in suite and lignes == [["Sources relues le", "24 décembre 2026"]] and sources == i["sources"]


@avec_node
def test_le_cercle_a_le_bon_rayon_et_se_referme():
    points = node("""
        import { cercle } from "./web/js/incidents.js";
        console.log(JSON.stringify(cercle([25, 60], 30)));
    """)
    assert points[0] == points[-1] and len(points) == 65
    for lon, lat in points:
        km = math.hypot((lon - 25) * 111.32 * math.cos(math.radians(60)), (lat - 60) * 111.32)
        assert km == pytest.approx(30, abs=0.01)


def test_pendant_un_incident_la_carte_ne_garde_que_les_incidents():
    vues = dict(re.findall(r'(\w+): \[([^\]]*)\]', CARTE.split("const VUES = {")[1].split("};")[0]))
    assert '"incidents"' in vues["bateaux"] and all('"incidents"' not in v for nom, v in vues.items() if nom != "bateaux")
    assert 'if (unIncident()) return new Set(["incidents"]);' in CARTE, "ni bateau, ni mer pas regardée, ni passage, ni port, ni route"
    assert 'jours.appliquer(vue() === "bateaux" && !unIncident())' in CARTE
    assert "[data-incident] :is(.jours, .pastille)" in (WEB / "style.css").read_text("utf-8")


def test_les_deux_programmes_ne_lisent_aucun_bateau():
    for fichier in (config.RACINE / "src" / "panoptes" / "incidents.py", WEB / "js" / "incidents.js"):
        assert not re.search(r"navires\.geojson|jours/|detroits|gfw|\bais\b", fichier.read_text("utf-8")), fichier.name


@avec_donnees
def test_reel_le_fichier_suit_les_textes():
    assert json.loads(PRETS.read_text("utf-8")) == LUS
