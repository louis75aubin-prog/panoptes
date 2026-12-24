import json
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import numpy as np
import pytest
import shapely

from panoptes import carte_exporter as exp
from panoptes import config, serveur

ZONE = config.Zone("test", lat_min=50, lat_max=53, lon_min=0, lon_max=4)


def avions(**champs):
    base = {
        "lat": [50.0, 51.5, 53.0],
        "lon": [0.0, 2.0, 4.0],
        "altitude_m": [10668.0, np.nan, np.nan],
        "vitesse_kmh": [833.4, np.nan, 0.0],
        "au_sol": [False, False, True],
        "methode": ["adsb", "mlat", "autre"],
        "minute": [61, 0, 61],
    } | champs
    return {cle: np.array(valeur) for cle, valeur in base.items()}


def test_codage_des_avions():
    assert exp.coder_avions(avions(), ZONE).tolist() == [
        [0, 0, 11668, 833],
        [32768, 32768, exp.ALTITUDE_INCONNUE, exp.VITESSE_INCONNUE + exp.METHODE_MLAT],
        [65535, 65535, exp.ALTITUDE_SOL, 0 + exp.METHODE_AUTRE],
    ]


def test_un_fichier_par_heure(tmp_path):
    exp.exporter_avions(avions(), ZONE, tmp_path)
    tailles = [(tmp_path / f"{h:02d}.bin").stat().st_size for h in range(24)]
    assert tailles == [8, 16] + [0] * 22


def test_chaque_avion_est_dans_une_seule_tranche():
    comptes = exp.compter_par_tranche(
        avions(
            lat=[50.0] * 6, lon=[0.0] * 6, vitesse_kmh=[0.0] * 6, methode=["adsb"] * 6, minute=[0, 0, 0, 0, 0, 5],
            altitude_m=[2999.0, 3000.0, 8999.0, 9000.0, np.nan, np.nan],
            au_sol=[False, False, False, False, False, True],
        )
    )
    assert {nom: c[0] for nom, c in comptes.items()} == {
        "toutes": 5, "sol": 0, "basse": 1, "moyenne": 2, "haute": 1, "inconnue": 1,
    }
    assert comptes["sol"][5] == comptes["toutes"][5] == 1
    assert all(len(c) == 1440 for c in comptes.values())


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_le_navigateur_relit_ce_que_python_ecrit(tmp_path):
    """Python écrit les avions, JavaScript les relit : les deux doivent être d'accord."""
    (tmp_path / "points.bin").write_bytes(exp.coder_avions(avions(), ZONE).tobytes())
    (tmp_path / "codage.json").write_text(json.dumps(exp.CODAGE))
    script = f"""
        import {{ readFileSync }} from "node:fs";
        import {{ decoder }} from "{(config.RACINE / "web/js/avions.js").as_uri()}";
        const lire = (nom) => readFileSync("{tmp_path}/" + nom);
        const points = new Uint16Array(new Uint8Array(lire("points.bin")).buffer);
        const reglages = {{
            codage: JSON.parse(lire("codage.json")),
            zone: {{ limites: [0, 50, 4, 53] }},
            altitudes: {{ basse: 3000, haute: 9000 }},
        }};
        console.log(JSON.stringify(decoder(points, 0, 3, reglages)));
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    objets = json.loads(sortie.stdout)["features"]
    assert [o["properties"] for o in objets] == [
        {"tranche": "haute", "altitude": 10668, "vitesse": 833, "methode": "adsb"},
        {"tranche": "inconnue", "altitude": None, "vitesse": None, "methode": "mlat"},
        {"tranche": "sol", "altitude": None, "vitesse": 0, "methode": "autre"},
    ]
    for o, attendu in zip(objets, [(0, 50), (2, 51.5), (4, 53)]):
        assert o["geometry"]["coordinates"] == pytest.approx(attendu, abs=0.0001)


def test_une_case_compte_les_minutes_pas_les_avions():
    # 50 avions pendant la même minute = une seule minute de signal
    signal = exp.minutes_de_signal(np.full(50, 50.5), np.full(50, 0.5), np.zeros(50, int), ZONE)
    assert signal.shape == (3, 4)
    assert signal[0, 0] == 1 and signal.sum() == 1


def test_zones_grises():
    signal = np.full((3, 4), exp.SIGNAL_MIN_MINUTES)
    signal[1, 2] = exp.SIGNAL_MIN_MINUTES - 1
    assert exp.zones_grises(signal, ZONE).equals(shapely.box(2, 51, 3, 52))


def test_les_formes_sont_du_vrai_geojson():
    """« LinearRing » existe dans shapely mais pas dans GeoJSON : la carte le refuse."""
    with pytest.raises(ValueError, match="LinearRing"):
        exp.objet(shapely.box(0, 0, 1, 1).exterior)
    assert exp.objet(shapely.box(0, 0, 1, 1).boundary)["geometry"]["type"] == "LineString"


def test_mer_non_regardee():
    # Zone de 4° sur 3° : terre à gauche (1°), satellite passé sur les 2° de droite
    terre, passage = shapely.box(0, 50, 1, 53), shapely.box(2, 50, 4, 53)
    gris, part = exp.mer_non_regardee(terre, [passage], ZONE)
    assert part == pytest.approx(1 / 3, abs=0.03)
    assert gris.contains(shapely.Point(1.5, 51.5))
    assert not gris.intersects(shapely.Point(3, 51.5)) and not gris.intersects(shapely.Point(0.5, 51.5))


def test_les_surfaces_tiennent_compte_de_la_latitude():
    # À 60° de latitude, une case de 1° est environ deux fois plus petite qu'à l'équateur.
    rapport = exp.surface(shapely.box(0, 60, 1, 60.1)) / exp.surface(shapely.box(0, 0, 1, 0.1))
    assert rapport == pytest.approx(0.5, abs=0.01)


def test_sans_fichier_de_navires_la_carte_marche_quand_meme(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    (tmp_path / "navires.geojson").write_text("ceux d'un autre jour")
    assert exp.exporter_navires(date(2026, 12, 10), "test", ZONE, tmp_path) == (None, {})
    assert not (tmp_path / "navires.geojson").exists()


def test_mes_detections_restent_separees(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    jour = date(2026, 12, 10)
    assert exp.exporter_panoptes(jour, tmp_path) == (None, {})  # la carte marche sans image radar

    dossier = tmp_path / "propre" / "radar" / jour.isoformat() / "danemark"
    dossier.mkdir(parents=True)
    navire = {"type": "Feature", "properties": {"ais": True}, "geometry": {"type": "Point", "coordinates": [12, 55]}}
    contenus = {
        "navires.geojson": {"type": "FeatureCollection", "features": [navire]},
        "bord.json": {"type": "LineString", "coordinates": [[11, 54], [13, 56]]},
        "mesures.json": {"minute": 1012},
        "source.json": {"radar": {"licence": "a"}, "ais": {"licence": "b"}, "reperes": {"licence": "c"}},
    }
    for nom, contenu in contenus.items():
        (dossier / nom).write_text(json.dumps(contenu))
    (bilan,), fiches = exp.exporter_panoptes(jour, tmp_path)
    assert (bilan["zone"], bilan["jour"], bilan["limites"]) == ("Détroits danois", "2026-12-10", [11, 54, 13, 56])
    assert bilan["minute"] == 1012 and "réglage" in bilan["role"]
    assert exp.bilans_des_autres_jours(jour) == []
    assert exp.bilans_des_autres_jours(date(2026, 12, 11)) == [bilan]  # un autre jour : mesuré, mais pas dessiné
    assert set(fiches) == {"radar_danemark", "ais", "reperes"}
    assert json.loads((tmp_path / "panoptes.geojson").read_text())["features"] == [navire]


@pytest.fixture
def adresse():
    s = serveur.ouvrir(0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()


@pytest.mark.parametrize(
    "chemin",
    ["/../.env.example", "/%2e%2e/.env.example", "/donnees/../brut/cables/source.json",
     "/donnees/%2e%2e/%2e%2e/README.md", "/donnees/", "/js/", "/README.md"],
)
def test_le_serveur_ne_montre_que_la_carte(adresse, chemin):
    with pytest.raises(urllib.error.HTTPError) as erreur:
        urllib.request.urlopen(adresse + chemin)
    assert erreur.value.code == 404


def test_le_rapport_en_texte_garde_ses_accents(adresse, tmp_path, monkeypatch):
    monkeypatch.setattr(serveur, "DONNEES_WEB", tmp_path)
    (tmp_path / "essai.txt").write_text("rareté", "utf-8")
    reponse = urllib.request.urlopen(adresse + "/donnees/essai.txt")
    assert reponse.headers.get_content_charset() == "utf-8" and reponse.read().decode() == "rareté"


def test_le_serveur_accepte_beaucoup_de_demandes_a_la_fois(adresse):
    def lire(_):
        return urllib.request.urlopen(adresse + "/style.css").status

    with ThreadPoolExecutor(40) as equipe:
        assert set(equipe.map(lire, range(400))) == {200}


# --- Contrôle sur les vraies données ---


@pytest.mark.skipif(not (config.DONNEES / "web" / "journee.json").exists(), reason="carte non exportée")
def test_reel_rien_ne_se_perd_a_l_export():
    import pyarrow.parquet as pq

    journee = json.loads((config.DONNEES / "web" / "journee.json").read_text("utf-8"))
    parquet = next((config.DONNEES / "propre" / "avions" / journee["jour"]).glob("*_leger.parquet"))
    octets = sum(f.stat().st_size for f in (config.DONNEES / "web" / "avions").glob("*.bin"))
    assert octets // 8 == sum(journee["avions_par_minute"]["toutes"]) == pq.read_metadata(parquet).num_rows


# --- Les noms ne cachent jamais un bateau ---


def test_aucun_nom_n_est_dessine_par_dessus_les_bateaux():
    """MapLibre dessine les couches dans l'ordre de la liste : la dernière est au-dessus."""
    module = (config.RACINE / "web" / "js" / "carte.js").read_text("utf-8").split("layers: [", 1)[1]
    bateaux = module.index("...couchesDesBateaux(")
    noms = ["nomsDe(", '"pays",', "couchesDesBases(", "couchesDesPorts(", "nomsDesIncidents(", "nomsDesDetroits(", "placeDesBateaux("]
    places = [module.index(nom) for nom in noms]
    assert places == sorted(places) and places[-1] < bateaux
    assert module.index("...couchesDesRoutes(") < places[0]  # les traînées sont sous tout le reste


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_les_ronds_au_dessus_des_bateaux_n_ont_pas_de_nom():
    script = """
        import { couches as detroits } from "./web/js/detroits.js";
        import { couches as incidents } from "./web/js/incidents.js";
        console.log(JSON.stringify([...detroits(String), ...incidents(String)].filter((c) => c.layout?.["text-field"]).map((c) => c.id)));
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    assert json.loads(sortie.stdout) == []


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_chaque_bateau_reserve_sa_place():
    """Une image invisible sur chaque bateau : les noms, posés après elle, s'écartent. Elle ne doit jamais manquer ni se voir."""
    script = """
        import { place } from "./web/js/bateaux.js";
        console.log(JSON.stringify([place(), place("2026-11-13")]));
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    dernier, autre = json.loads(sortie.stdout)
    assert (dernier["source"], autre["source"]) == ("navires", "navires-2026-11-13")
    for couche in (dernier, autre):
        assert couche["layout"]["icon-allow-overlap"] is True and couche["paint"]["icon-opacity"] == 0
        assert "icon-ignore-placement" not in couche["layout"]  # sinon les noms ne la verraient pas
