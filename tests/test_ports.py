"""Les grands ports : une phrase, une source, et un compte à moins de 50 km qu'on ne prend pas pour un nombre de bateaux."""

import json
import re
import shutil
import subprocess

import numpy as np
import pytest
from shapely.geometry import Point, mapping

from panoptes import config, navires_jours, ports

WEB = config.RACINE / "web"
PRETS = config.DONNEES / "web" / "ports.json"
avec_node = pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
avec_donnees = pytest.mark.skipif(not PRETS.exists(), reason="ports pas encore comptés")

ESSAI = {
    "id": "essai", "nom": "Port d'essai", "pays": "France", "lieu": [1, 50], "cote": "est", "rang": 1, "phrase": "Un grand port.",
    "source": {"nom": "ONU", "url": "https://unctad.org/"}, "part_mer": 0.514, "avec_ais": 1200, "sans_ais": 34, "jours_vus": 4,
}  # fmt: skip
BILAN = {"premier": "2026-11-13", "dernier": "2026-11-24", "jours": 12, "rayon_km": 50}


def node(script: str):
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    return json.loads(re.sub("[\u00a0\u202f]", " ", sortie.stdout))


def fiche(**change) -> list:
    return node(f"""
        import {{ texteDuPort }} from "./web/js/ports.js";
        console.log(JSON.stringify(texteDuPort({json.dumps(ESSAI | change)}, {json.dumps(BILAN)})));
    """)


# --- Les textes ---


def test_une_vingtaine_de_ports_une_phrase_et_une_source_chacun():
    lus = ports.lire_les_ports()
    assert 20 <= len(lus) <= 25 and len({p["id"] for p in lus}) == len(lus)
    zone = config.lire_zone(navires_jours.ZONE)
    for p in lus:
        lon, lat = p["lieu"]
        assert zone.lon_min < lon < zone.lon_max and zone.lat_min < lat < zone.lat_max, p["nom"]
        assert p["pays"] and p["source"]["nom"] and len(p["phrase"]) < 160, p["nom"]


def test_un_chiffre_qui_peut_changer_est_date():
    for p in ports.lire_les_ports():
        if re.search(r"\d+ (millions|%)|[Pp]remier|plus grand|ième", p["phrase"]):
            assert re.search(r"(19|20)\d\d|réputation", p["phrase"]), p["phrase"]


def test_les_phrases_n_accusent_personne():
    texte = json.dumps(ports.lire_les_ports(), ensure_ascii=False)
    assert not re.search(r"illégal|suspect|espion|coupable|attaqu|fantôme|contreband|clandestin", texte)


def test_un_port_mal_ecrit_est_refuse(tmp_path, monkeypatch):
    (tmp_path / "zones").mkdir()
    ligne = '[[ports]]\nnom = "X"\ncote = "{}"\nrang = 1\nphrase = "{}"\nsource = {{ nom = "a", url = "https://a.fr" }}\n'
    monkeypatch.setattr(config, "RACINE", tmp_path)
    for cote, phrase, message in [("est", "Une. Deux.", "seule phrase"), ("gauche", "Une.", "Côté")]:
        (tmp_path / "zones" / "ports.toml").write_text(ligne.format(cote, phrase), "utf-8")
        with pytest.raises(ValueError, match=message):
            ports.lire_les_ports()


# --- Les comptes ---


def test_la_distance_est_la_vraie():
    paris, lons, lats = (2.3522, 48.8566), np.array([-0.1276, 2.3522]), np.array([51.5072, 48.8566])
    assert ports.distances_km(paris, lons, lats) == pytest.approx([343.6, 0], abs=1)  # Paris–Londres


def test_on_compte_jusqu_a_50_km():
    un_km = 1 / 111.195  # en degrés de latitude
    points = [{"geometry": mapping(Point(1, 50 + km * un_km)), "properties": {"ais": ais}} for km, ais in [(1, True), (49.9, False), (50.1, True), (-49.9, True)]]
    assert ports.compter(points, (1, 50)) == {"avec_ais": 2, "sans_ais": 1}
    assert ports.compter([], (1, 50)) == {"avec_ais": 0, "sans_ais": 0}


@avec_node
def test_le_cercle_dessine_est_celui_du_compte():
    dessin = np.array(node('import { cercle } from "./web/js/incidents.js"; console.log(JSON.stringify(cercle([30, 60], 50)));'))
    for bords in (dessin, np.array(ports.cercle((30, 60), 50).exterior.coords)):
        assert ports.distances_km((30, 60), *bords.T) == pytest.approx(np.full(len(bords), 50), abs=0.6)


# --- La fiche ---


@avec_node
def test_la_fiche_donne_le_pays_la_phrase_et_le_compte():
    titre, lignes, suite, phrase, faits, source = fiche()
    assert (titre, source) == ("Port d'essai", ESSAI["source"])
    assert faits == [["Pays", "France"], ["À moins de 50 km en 12 jours", "1 234 détections"]]
    assert phrase == "Un grand port. Tout près des côtes, beaucoup de bateaux ne sont pas comptés."
    assert ["Sans signal", "34"] in lignes and ["Satellite passé", "4 jours sur 12"] in lignes and ["Mer dans le cercle", "51 %"] in lignes
    assert "plusieurs fois" in suite and "Ne compare pas deux ports" in suite
    assert not re.search(r"\d bateaux", json.dumps([phrase, faits, lignes, suite], ensure_ascii=False))  # des détections, pas des bateaux


@avec_node
def test_un_petit_nombre_est_explique():
    assert "ne veut pas dire qu'il n'y en a pas" in fiche(avec_ais=0, sans_ais=0)[3]
    assert fiche(avec_ais=1, sans_ais=0)[4][1][1] == "1 détection"


# --- Les vrais fichiers ---


@avec_donnees
def test_reel_le_fichier_suit_les_textes():
    prets = json.loads(PRETS.read_text("utf-8"))
    for ecrit, pret in zip(ports.lire_les_ports(), prets["ports"], strict=True):
        assert {c: pret[c] for c in ecrit} == ecrit, "relance panoptes.ports"


@avec_donnees
def test_reel_les_comptes_sont_ceux_des_points_de_la_carte():
    """Recompté autrement : avec les fichiers que la page dessine, et la distance entre deux points d'une boule (produit scalaire)."""
    prets = json.loads(PRETS.read_text("utf-8"))
    jours = [r["jour"] for r in json.loads((PRETS.parent / "jours" / "resume.json").read_text("utf-8"))]
    assert (prets["premier"], prets["dernier"], prets["jours"]) == (jours[0], jours[-1], len(jours))

    def boule(lieux):
        lon, lat = np.radians(np.asarray(lieux, dtype=float)).T
        return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], -1)

    points = []
    for jour in jours:
        fichier = PRETS.parent / ("navires.geojson" if jour == jours[-1] else f"jours/{jour}.geojson")
        points += json.loads(fichier.read_text("utf-8"))["features"]
    ais = np.array([p["properties"]["ais"] for p in points])
    km = 6371 * np.arccos(np.clip(boule([p["geometry"]["coordinates"] for p in points]) @ boule([p["lieu"] for p in prets["ports"]]).T, -1, 1))
    for n, p in enumerate(prets["ports"]):
        bord = int((np.abs(km[:, n] - 50) < 0.05).sum())  # les fichiers de la page sont arrondis à quelques mètres
        assert abs(int((km[ais, n] < 50).sum()) - p["avec_ais"]) <= bord, p["nom"]
        assert abs(int((km[~ais, n] < 50).sum()) - p["sans_ais"]) <= bord, p["nom"]
        assert p["jours_vus"] > 0 or p["avec_ais"] + p["sans_ais"] == 0, p["nom"]
