"""L'image satellite sous la carte : les bonnes tuiles, à la bonne place, et aucune qui manque."""

import json
import re
from itertools import pairwise

import numpy as np
import pytest

from panoptes import config, satellite

NIVEAUX = satellite.lire_les_niveaux()
DOSSIER = config.DONNEES / "web" / "fond" / "satellite"


def test_la_place_sur_la_carte_du_web():
    assert satellite.place(0, 0) == pytest.approx((0.5, 0.5))
    assert satellite.place(-180, 85.0511287798) == pytest.approx((0, 0), abs=1e-9)
    # Paris, au niveau 6 : la tuile que montrent toutes les cartes du web.
    assert [int(p * 64) for p in satellite.place(2.35, 48.86)] == [32, 22]


def test_toutes_les_tuiles_d_un_cadre():
    assert satellite.tuiles(satellite.MONDE, 0) == [(0, 0, 0)]
    assert len(satellite.tuiles(satellite.MONDE, 3)) == 64
    # À cheval sur le méridien de Greenwich et l'équateur : quatre tuiles se touchent là.
    assert satellite.tuiles([-1, -1, 1, 1], 1) == [(1, 0, 0), (1, 0, 1), (1, 1, 0), (1, 1, 1)]
    assert satellite.tuiles([0, 0, 90, 60], 1) == [(1, 1, 0)]  # un bord posé pile entre deux tuiles n'en ajoute pas


def test_quatre_tuiles_de_la_nasa_en_font_une():
    quatre = [np.full((3, satellite.COTE, satellite.COTE), valeur, "uint8") for valeur in (10, 80, 150, 220)]
    image = satellite.assembler(quatre)
    assert image.shape == (3, 512, 512)
    assert [image[0, y, x] for y, x in ((0, 0), (0, 511), (511, 0), (511, 511))] == [10, 80, 150, 220]


def test_les_bonnes_tuiles_sont_demandees(tmp_path, monkeypatch):
    demandes = []

    def demander(z, x, y):
        demandes.append((z, x, y))
        return bytes([len(demandes)])

    monkeypatch.setattr(satellite, "demander", demander)
    monkeypatch.setattr(satellite, "decoder", lambda contenu: np.full((3, 256, 256), contenu[0], "uint8"))
    monkeypatch.setattr(satellite, "encoder", lambda pixels: pixels[0, ::511, ::511].tobytes())
    satellite.preparer((2, 1, 3), tmp_path)
    assert demandes == [(3, 2, 6), (3, 3, 6), (3, 2, 7), (3, 3, 7)]
    assert (tmp_path / "2" / "1" / "3.webp").read_bytes() == bytes([1, 2, 3, 4])
    satellite.preparer((2, 1, 3), tmp_path)
    assert len(demandes) == 4  # déjà là : pas redemandée


@pytest.mark.filterwarnings("ignore::rasterio.errors.NotGeoreferencedWarning")
def test_une_reponse_abimee_est_refusee():
    petite = satellite.encoder(np.zeros((3, 512, 512), "uint8"))
    with pytest.raises(OSError, match="inattendue"):
        satellite.decoder(petite)  # 512 pixels au lieu de 256


def test_les_niveaux_se_suivent_et_couvrent_mes_images():
    monde, europe, danemark, californie, los_angeles = NIVEAUX
    for suite in ((monde, europe, danemark), (monde, californie, los_angeles)):
        assert all(proche["de"] == large["a"] + 1 for large, proche in pairwise(suite))
    # À Los Angeles il faut une marge : un téléphone, plus haut que large, montre bien plus que l'image radar.
    for nom, niveau, marge in [(nom, danemark, 0) for nom in satellite.ZONES_RADAR] + [("los_angeles", los_angeles, 3)]:
        zone = config.lire_zone(nom)
        ouest, sud, est, nord = niveau["limites"]
        assert ouest <= zone.lon_min - marge and est >= zone.lon_max + marge, nom
        assert sud <= zone.lat_min - marge and nord >= zone.lat_max + marge, nom


def test_l_image_est_creditee_et_cache_le_dessin_des_continents():
    module = (config.RACINE / "web" / "js" / "satellite.js").read_text("utf-8")
    assert "NASA Earth Observatory" in module  # la seule condition de la NASA
    couches = (config.RACINE / "web" / "js" / "carte.js").read_text("utf-8").split("layers: [", 1)[1]
    places = [couches.index(quoi) for quoi in ('id: "terre"', 'id: "cote"', "...couchesDuSatellite(", 'id: contestee', 'id: "gris"', 'id: "zone"')]
    assert places == sorted(places)


def test_les_credits_ne_cachent_plus_la_carte():
    carte = (config.RACINE / "web" / "js" / "carte.js").read_text("utf-8")
    assert "replierLesCredits();" in carte
    assert 'add("maplibregl-compact-show")' not in carte  # rien ne les ouvre à la place de la personne
    page = (config.RACINE / "web" / "index.html").read_text("utf-8")
    tout = page.split('data-pour="tout"', 1)[1].split("<details>", 1)[0]
    assert re.search(r'href="https://www\.openstreetmap\.org/copyright"[^>]*>OpenStreetMap<', tout)  # sa licence veut un nom visible


def test_sur_telephone_la_poignee_du_panneau_ne_prend_pas_les_appuis_du_bouton_des_credits():
    style = (config.RACINE / "web" / "style.css").read_text("utf-8")
    poignee = int(re.search(r"\.poignee::after \{[^}]*inset: -(\d+)px 0 0", style)[1])
    bouton = int(re.search(r"\.maplibregl-ctrl-bottom-right \.maplibregl-ctrl-attrib \{\s*margin-bottom: (\d+)px", style)[1])
    debord = int(re.search(r"\.maplibregl-ctrl-attrib-button::before \{[^}]*inset: -\d+px -\d+px -(\d+)px", style)[1])
    assert bouton - debord >= poignee


# --- Contrôle sur les vraies images ---


@pytest.mark.skipif(not (DOSSIER / "niveaux.json").exists(), reason="image satellite non préparée")
def test_reel_aucune_tuile_ne_manque():
    assert json.loads((DOSSIER / "niveaux.json").read_text("utf-8")) == NIVEAUX
    presentes = {tuple(int(p) for p in f.relative_to(DOSSIER).with_suffix("").parts) for f in DOSSIER.rglob("*.webp")}
    assert presentes == set(satellite.toutes_les_tuiles(NIVEAUX))
    assert sum(f.stat().st_size for f in DOSSIER.rglob("*.webp")) < 15e6
