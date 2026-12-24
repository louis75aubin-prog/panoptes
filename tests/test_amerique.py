"""Los Angeles : le moteur doit rester le même, et les données américaines ne doivent pas se mélanger aux danoises."""

import inspect
import json
import re
import shutil
import subprocess
from dataclasses import asdict
from datetime import date

import numpy as np
import pyarrow as pa
import pytest
import rasterio
import shapely
from rasterio.control import GroundControlPoint
from rasterio.crs import CRS

from panoptes import amerique, amerique_doute, carte_exporter, config, enquete_simuler, enquete_valider, traces
from panoptes.ais_nettoyer import COLONNES, charger, type_de_navire
from panoptes.enquete_comparer import Reglages
from panoptes.radar_geometrie import lire_geometrie
from panoptes.radar_telecharger import fichier_ais

ENTETE = "mmsi,base_date_time,longitude,latitude,sog,cog,heading,vessel_name,imo,call_sign,vessel_type,status,length,width,draft,cargo,transceiver"
JOUR = date(2026, 9, 20)


@pytest.fixture
def los_angeles(tmp_path, monkeypatch):
    """Le dossier américain, remplacé par un dossier vide. Tout redevient danois à la fin du test."""
    monkeypatch.setattr(amerique, "DOSSIER", tmp_path / "amerique")
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    monkeypatch.setattr(traces, "ZONE", traces.ZONE)
    monkeypatch.setattr(enquete_simuler, "LAT_MILIEU", enquete_simuler.LAT_MILIEU)
    amerique.s_installer()
    return tmp_path / "amerique"


def ecrire_l_ais(dossier, lignes):
    chemin = amerique.fichier_national(JOUR)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with pa.CompressedOutputStream(pa.OSFile(str(chemin), "wb"), "zstd") as flux:
        flux.write("\n".join([ENTETE, *lignes, ""]).encode())


def message(numero=1, heure="12:00:00", lon=-118.0, lat=33.5, sog=12.0, code="70", longueur="200", classe="A"):
    return f"{numero},2026-09-20 {heure},{lon},{lat},{sog},90.0,,NOM SECRET,IMO1,CALL,{code},0,{longueur},30,10.0,70,{classe}"


@pytest.mark.parametrize("code, mot", [
    (30, "Fishing"), (36, "Sailing"), (37, "Pleasure"), (40, "HSC"), (60, "Passenger"), (69, "Passenger"),
    (70, "Cargo"), (79, "Cargo"), (80, "Tanker"), (31, "Other"), (52, "Other"), (90, "Other"), (0, "Undefined"), (None, "Undefined"),
])
def test_les_types_americains_ont_les_mots_danois(code, mot):
    assert amerique.nom_du_type(code) == mot


def test_l_ais_americain_devient_lisible_par_le_moteur(los_angeles):
    ecrire_l_ais(los_angeles, [
        message(1, "12:00:05"), message(1, "12:01:05", lon=-117.99),
        message(2, code="37"), message(3, code="", longueur=""), message(4, classe=""), message(5, lon=-80.0),
    ])
    amerique.convertir(JOUR)
    t = charger(fichier_ais(JOUR), traces.ZONE, JOUR)
    assert t["MMSI"].tolist() == [1, 1, 2, 3]  # sans classe : écarté, comme au Danemark ; hors du cadre : écarté
    assert t["temps"][:2].tolist() == [12 * 3600 + 5, 12 * 3600 + 65]
    assert [type_de_navire(t["Ship type"][t["MMSI"] == n]) for n in (1, 2, 3)] == ["cargo", "plaisance", "inconnu"]
    assert np.isnan(t["Heading"][0]) and np.isnan(t["A"]).all() and np.isnan(t["Length"][3])


def test_ni_nom_ni_indicatif_ne_sont_recopies(los_angeles):
    ecrire_l_ais(los_angeles, [message()])
    tables = list(amerique.lire_national(amerique.fichier_national(JOUR), traces.ZONE))
    assert tables[0].column_names == list(COLONNES)
    assert "SECRET" not in str(tables[0].to_pydict())


def test_les_traces_americaines_restent_a_part(los_angeles):
    ecrire_l_ais(los_angeles, [message(1, f"12:{m:02}:00", lon=-118 + m / 300) for m in range(30)])
    amerique.convertir(JOUR)
    t = traces.lire(JOUR)
    assert len(t.types) == 1 and t.types[0] == "cargo" and len(t.seconde) == 30
    assert traces.chemin(JOUR).is_relative_to(los_angeles)
    assert enquete_simuler.jours_d_exemple(date(2026, 9, 23)) == [JOUR]


def test_seul_le_lieu_change(los_angeles):
    """Le cadre des trajets est ailleurs, mais ses cases de terre gardent la même taille à 5 % près."""
    z, (lignes, colonnes) = traces.ZONE, enquete_simuler.CASES
    assert z.lat_min == 30.2 and enquete_simuler.LAT_MILIEU == pytest.approx(33.45)
    metres = 111_195 * np.cos(np.radians(enquete_simuler.LAT_MILIEU)) * (z.lon_max - z.lon_min) / colonnes
    assert (z.lat_max - z.lat_min) / lignes == pytest.approx(6.5 / 2600) and metres == pytest.approx(247, rel=0.05)
    x, y = enquete_simuler.vers_km(33.7, -118.2)
    assert np.allclose(enquete_simuler.vers_degres(x, y), (33.7, -118.2))


def test_aucun_reglage_n_est_change():
    """Le programme américain appelle la vérification danoise avec les réglages d'origine, sans argument à lui."""
    code = inspect.getsource(amerique)
    assert "enquete_valider.executer([(jour, ZONE)], Reglages())" in code
    assert asdict(Reglages())["flou_km"] == 0.8 and asdict(Reglages())["inconnus_par_km2"] == 8.6 / 10_000
    assert enquete_valider.DUREES_H == (1, 3, 6) and enquete_valider.LIMITE_LIGNE_DROITE_KM == {1: 8, 3: 12, 6: 10}
    for nom in ("PARTICULES", "VOISINS", "SEUIL", "PRESENCE_MIN", "LIMITE_LIGNE_DROITE_KM", "default_rng"):
        assert nom not in code


def test_le_test_ne_se_fait_qu_une_fois(los_angeles):
    amerique.chemin_des_essais().parent.mkdir(parents=True)
    amerique.chemin_des_essais().write_text(json.dumps({}), "utf-8")
    with pytest.raises(SystemExit, match="déjà"):
        amerique.tester()


def test_les_attentes_sont_celles_du_danemark():
    ici, la_bas = (config.lire_fichier_zone(z)["attendu"] for z in ("los_angeles", "kattegat_nord"))
    assert ici == {n: v for n, v in la_bas.items() if n != "part_gfw_retrouvee_min"}


@pytest.fixture
def image(tmp_path):
    """Une petite image de 3 x 3 carreaux : un degré de large, la mer à gauche."""
    chemin, cote = tmp_path / "source.tif", 3 * amerique.CARREAU
    points = [GroundControlPoint(l, c, -119 + c / cote, 34 - l / cote, 0) for l in (0, cote // 2, cote) for c in (0, cote // 2, cote)]
    valeurs = np.arange(cote * cote, dtype="uint32").reshape(cote, cote) % 5000 + 1
    with rasterio.open(chemin, "w", driver="GTiff", height=cote, width=cote, count=1, dtype="uint16", tiled=True, blockxsize=1024, blockysize=1024) as f:
        f.gcps = (points, CRS.from_epsg(4326))
        f.write(valeurs.astype("uint16"), 1)
    return chemin


def test_seuls_les_carreaux_loin_de_la_mer_sont_oublies(image, tmp_path):
    geo = lire_geometrie(image)
    mer = shapely.box(-119, 33, -118.99, 34)  # une bande tout à gauche
    carreaux = amerique.carreaux_utiles(mer, geo)
    assert {j for _, j in carreaux} == {0} and len(carreaux) == 3
    assert amerique.taille_des_carreaux(str(image), carreaux) == 3 * 1024 * 1024 * 2

    copie = tmp_path / "copie.tif"
    amerique.copier_les_carreaux(str(image), copie, carreaux)
    with rasterio.open(image) as a, rasterio.open(copie) as b:
        avant, apres = a.read(1), b.read(1)
        assert [(p.x, p.y, p.row, p.col) for p in a.gcps[0]] == [(p.x, p.y, p.row, p.col) for p in b.gcps[0]]
    assert (avant[:, :1024] == apres[:, :1024]).all() and not apres[:, 1024:].any()
    assert np.allclose(lire_geometrie(copie).vers_terre([10], [20]), geo.vers_terre([10], [20]))


# --- Sur la carte ---


def un_bilan(justes: int) -> dict:
    part, rien = {"justes": justes, "reponses": 20}, {"justes": 0, "reponses": 0}
    duree = {n: part for n in ("moteur", "ligne_droite", "moteur_si_present", "ligne_droite_si_present")}
    return {
        "images": ["2026-09-20:los_angeles"], "essais": 60, "navires_differents": 20, "par_duree": {d: duree for d in ("1 h", "3 h", "6 h")},
        "tranches": [{"de": 0, "a": 0.7, "annonce": None, **rien}, {"de": 0.7, "a": 0.9, "annonce": 0.8, **part}],
        "sur_a_80": part, "designe_un_point": part, "dit_aucun": rien, "bon_point_retire": {"accuse_un_autre_point": 1, "essais": 9},
    }


@pytest.fixture
def a_exporter(tmp_path, monkeypatch):
    """Un faux test américain, avec un navire confirmé et un point sans AIS."""
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    for lieu, justes in (("propre", 18), ("amerique/propre", 9)):
        (tmp_path / lieu / "enquetes").mkdir(parents=True)
        (tmp_path / lieu / "enquetes" / "essais.json").write_text(json.dumps(un_bilan(justes)), "utf-8")
    part = {"part": 0.5, "bas": 0.3, "haut": 0.7}
    un_doute = {"moteur": part, "ligne_droite": part, "avance": part, "candidats": 40, "confiance": 0.6, "radar": {}}
    (tmp_path / "amerique/propre/enquetes/doute.json").write_text(json.dumps({"danemark": un_doute, "ailleurs": un_doute}), "utf-8")
    dossier = tmp_path / "amerique/propre/radar/2026-09-20/los_angeles"
    dossier.mkdir(parents=True)
    point = {"type": "Point", "coordinates": [-118, 33.5]}
    navires = [
        {"type": "Feature", "geometry": point, "properties": {"ais": a, "type": "cargo", "longueur_m": 200, "contraste": 9, "gfw": False, "minute": 832}}
        for a in (True, False)
    ]
    cadre = shapely.geometry.mapping(shapely.LineString([(-119, 33), (-117, 33), (-117, 34), (-119, 34), (-119, 33)]))
    mesures = {"minute": 832, "points_brillants": 2, "montres": {"avec_ais": 1, "non_identifies": 1}, "statuts": {"avec_ais": 1, "non_identifie": 1}, "raisons": {"non_identifie": "non identifié"}, "gfw": None}
    for nom, contenu in {
        "navires.geojson": {"features": navires}, "bord.json": cadre, "mesures.json": mesures,
        "source.json": {n: {"source": n} for n in ("radar", "ais", "reperes")},
    }.items():
        (dossier / nom).write_text(json.dumps(contenu), "utf-8")
    sortie = tmp_path / "web"
    sortie.mkdir()
    return sortie


def test_la_carte_ne_dit_jamais_non_identifie_a_los_angeles(a_exporter):
    """L'AIS américain publié retire des navires militaires : un point sans AIS n'y prouve rien."""
    test, fiches = carte_exporter.exporter_ailleurs(a_exporter)
    navires = json.loads((a_exporter / "ailleurs.geojson").read_text("utf-8"))["features"]
    assert [o["properties"] for o in navires] == [{"type": "cargo", "longueur_m": 200, "minute": 832}]
    assert test["bilan"]["raisons"]["non_identifie"] == "sans AIS dans ce fichier" and test["bilan"]["jour"] == "2026-09-20"
    assert set(fiches) == {"ailleurs_radar", "ailleurs_ais", "ailleurs_reperes"}  # à part des sources danoises


def test_les_deux_lieux_sont_montres_avec_leur_doute(a_exporter):
    test, _ = carte_exporter.exporter_ailleurs(a_exporter)
    ici, la_bas = test["danemark"], test["ailleurs"]
    assert (ici["total"]["moteur"]["justes"], la_bas["total"]["moteur"]["justes"]) == (54, 27)
    une = la_bas["durees"]["1 h"]["moteur"]
    assert une["bas"] < 9 / 20 < une["haut"] and la_bas["dit_aucun"]["reponses"] == 0
    assert (la_bas["total"]["moteur"]["bas"], la_bas["total"]["moteur"]["haut"]) == (0.3, 0.7)  # la fourchette qui compte par navire


def test_une_attente_ratee_est_dite_ratee(a_exporter):
    test, _ = carte_exporter.exporter_ailleurs(a_exporter)
    assert {a["nom"]: a["tenue"] for a in test["danemark"]["attentes"]} == {"juste": True, "avance": False, "a_80": True, "designe": True}
    assert not any(a["tenue"] for a in test["ailleurs"]["attentes"])


def test_le_doute_garde_ensemble_les_essais_d_un_meme_navire():
    """Dix navires vus trois fois ne valent pas trente navires : la fourchette doit rester large."""
    def essais(navires, fois):
        return [{"navire": n, "juste": n % 2 == 0, "droite_juste": False, "candidats": 5, "p_reponse": 0.5} for n in range(navires) for _ in range(fois)]

    repete, vrai = (amerique_doute.doute(essais(n, f), 2000)["moteur"] for n, f in ((10, 3), (30, 1)))
    assert repete["part"] == vrai["part"] == 0.5
    assert repete["haut"] - repete["bas"] > 1.4 * (vrai["haut"] - vrai["bas"])


def test_le_doute_refuse_un_resultat_different():
    bilan = {"images": ["x"], "essais": 1, "par_duree": {"1 h": {"moteur": {"justes": 1}, "ligne_droite": {"justes": 0}}}}
    amerique_doute.verifier([{"juste": True, "droite_juste": False}], bilan)
    with pytest.raises(SystemExit, match="ne retrouve pas"):
        amerique_doute.verifier([{"juste": False, "droite_juste": False}], bilan)


def test_sans_le_test_la_carte_marche_quand_meme(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    (tmp_path / "ailleurs.geojson").write_text("{}", "utf-8")
    assert carte_exporter.exporter_ailleurs(tmp_path) == (None, {}) and not (tmp_path / "ailleurs.geojson").exists()


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_la_fiche_dit_le_resultat_meme_mauvais(a_exporter):
    test, _ = carte_exporter.exporter_ailleurs(a_exporter)
    script = f"""
        import {{ texteDuNavire, texteDuTest }} from "./web/js/ailleurs.js";
        console.log(JSON.stringify([texteDuTest({json.dumps(test)}), texteDuNavire({{ minute: 832, longueur_m: 200, type: "cargo" }}, "2026-09-20")]));
    """
    lu = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE).stdout
    zone, navire = json.loads(lu)
    assert "45 % de bonnes réponses ici, 90 % au Danemark" in zone[3] and "20 septembre 2026" in zone[1][0][1]
    for fiche in (zone, navire):
        assert fiche[3].endswith(".") and fiche[3].count(". ") == 0 and "undefined" not in json.dumps(fiche)
        assert not re.search("non identifié|illégal|suspect", json.dumps(fiche, ensure_ascii=False).lower())


# --- Le vrai test ---

ESSAIS = amerique.DOSSIER / "propre" / "enquetes" / "essais.json"


@pytest.mark.skipif(not ESSAIS.exists(), reason="test américain pas encore fait")
def test_reel_les_resultats_danois_n_ont_pas_bouge():
    danois = json.loads((config.DONNEES / "propre" / "enquetes" / "essais.json").read_text("utf-8"))
    assert danois["images"] == ["2026-11-20:baltique", "2026-11-29:kattegat_nord"]
    assert (sum(d["moteur"]["justes"] for d in danois["par_duree"].values()), danois["essais"]) == (555, 702)
    assert json.loads(ESSAIS.read_text("utf-8"))["images"] == ["2026-09-20:los_angeles"]
