"""La carte du brouillage GPS. Les avions et les archives fabriqués ici ne servent qu'à tester."""

import gzip
import json
import shutil
import subprocess
from datetime import date

import numpy as np
import pyarrow.parquet as pq
import pytest
from test_avions import FausseArchive

from panoptes import carte_exporter, config, gps_juger, gps_valider
from panoptes import gps_telecharger as tel
from panoptes.gps_juger import PAS_DE_SIGNE, PROBABLE, TROP_PEU, Notes, analyser, juger, temoigne

ZONE = config.Zone("test", lat_min=50, lat_max=60, lon_min=0, lon_max=20)
MINUIT = 1_000_000.0


def trace(points, drapeaux=0) -> bytes:
    """Une trace comme celles d'adsb.lol : (secondes, lat, lon, altitude, notes)."""
    lignes = [[s, lat, lon, alt, None, None, 0, None, notes] for s, lat, lon, alt, notes in points]
    fiche = {"icao": "abc123", "r": "F-TEST", "t": "A320", "dbFlags": drapeaux, "timestamp": MINUIT + 60, "trace": lignes}
    return gzip.compress(json.dumps(fiche).encode())


BON = {"type": "adsb_icao", "version": 2, "nic": 8, "nac_p": 9, "flight": "TEST123"}
DEDANS = trace([(0, 55.5, 10.5, 35000, BON), (5, 55.6, 10.5, 35000, None), (9, 70.0, 10.5, 35000, {"type": "mlat", "nic": 0, "version": 2})])
DEHORS = trace([(0, 20.0, 10.5, 35000, BON)])
TRACES = [(f"./traces/{i % 7:02x}/trace_full_{i:06x}.json", trace([(i, 55, 5, 30000, BON)])) for i in range(40)]
POSITIONS = [(f"./heatmap/{i:02d}.bin.ttf", b"p" * 900) for i in range(3)]


# --- Lire l'archive ---


def test_une_trace_garde_les_notes_et_rien_d_autre():
    points = tel.lire_trace(DEDANS, MINUIT, ZONE)
    assert points.shape == (2, len(tel.COLONNES))  # le point sans note est ignoré, celui hors zone est gardé
    assert points[0].tolist() == [60, 55.5, 10.5, 8, 9, 2, 0, 0]
    assert points[1, 3:].tolist() == [0, tel.PAS_DE_NOTE, 2, 0, 1]


def test_un_avion_hors_zone_ou_qui_veut_etre_discret_est_ecarte():
    assert tel.lire_trace(DEHORS, MINUIT, ZONE) is None
    for drapeau in (4, 8):
        assert tel.lire_trace(trace([(0, 55, 5, 30000, BON)], drapeau), MINUIT, ZONE) is None


@pytest.mark.parametrize("lecture", [700, 5000, 16_000_000])
@pytest.mark.parametrize("coupe", [0.1, 0.37, 0.5, 0.93])
def test_deux_parts_lisent_chaque_trace_une_seule_fois(monkeypatch, lecture, coupe):
    monkeypatch.setattr(tel, "LECTURE", lecture)
    archive = FausseArchive(TRACES)
    milieu = int(archive.taille * coupe) // tel.BLOC * tel.BLOC
    lues = [*tel.fichiers_de_traces(archive, 0, milieu), *tel.fichiers_de_traces(archive, milieu, archive.taille)]
    assert lues == [contenu for _, contenu in TRACES]


@pytest.mark.parametrize("ordre", [POSITIONS + TRACES, TRACES + POSITIONS])
def test_les_traces_sont_trouvees_avant_ou_apres_les_positions(monkeypatch, ordre):
    archive = FausseArchive(ordre)
    monkeypatch.setattr(tel, "lister_positions", lambda a: gps_positions(a))
    debut, fin = tel.region_des_traces(archive)
    assert list(tel.fichiers_de_traces(archive, debut, fin)) == [contenu for _, contenu in TRACES]


def gps_positions(archive):
    from panoptes.avions_telecharger import lister_positions

    return lister_positions(archive, sonde=16 * tel.BLOC)


def test_le_tableau_n_a_aucun_identifiant():
    points = tel.lire_trace(DEDANS, MINUIT, ZONE)
    tableau = tel.en_tableau([points, points[:1], points], np.random.default_rng(0))
    assert set(tableau.column_names) == {"avion", *tel.COLONNES}
    assert tableau["avion"].to_pylist() == sorted(tableau["avion"].to_pylist())
    assert sorted(np.bincount(tableau["avion"].to_numpy()).tolist()) == [1, 2, 2]


# --- La règle ---


def test_les_seuils_de_la_regle():
    nic, nac_p = np.array([7, 6, 8, 8, -1, 0, -1]), np.array([8, 8, 7, -1, 8, -1, -1])
    assert gps_juger.est_mauvais(nic, nac_p).tolist() == [False, True, True, False, False, True, False]


def vol(avion: int, mauvais: list[bool], pas_s=60, lat=55.5, lon=5.5) -> Notes:
    n = len(mauvais)
    return Notes(np.full(n, avion), np.arange(n) * pas_s, np.full(n, lat), np.full(n, lon), np.array(mauvais))


def ensemble(vols: list[Notes]) -> Notes:
    return Notes(*(np.concatenate([getattr(v, nom) for v in vols]) for nom in Notes.__dataclass_fields__))


def test_une_panne_qui_dure_ne_temoigne_plus():
    """Bon, puis en panne pendant 2 heures : seules les 30 premières minutes comptent."""
    notes = vol(0, [False] + [True] * 120)
    assert temoigne(notes).tolist() == [True] * 31 + [False] * 90


def test_un_gps_qui_remarche_temoigne_aussi():
    assert temoigne(vol(0, [True] * 120 + [False])).tolist() == [False] * 90 + [True] * 31


def test_un_avion_toujours_mauvais_ne_temoigne_jamais():
    notes = ensemble([vol(0, [False] * 5), vol(1, [True] * 5), vol(2, [False] * 5)])
    assert temoigne(notes).tolist() == [True] * 5 + [False] * 5 + [True] * 5


def test_un_avion_compte_une_seule_fois_par_case():
    notes = ensemble([vol(0, [False, True, True]), vol(1, [False] * 9), vol(1, [False], lat=56.5)])
    temoins, touches = gps_juger.compter(notes, gps_juger.Grille(ZONE).case(notes.lat, notes.lon), 200)
    assert temoins[5 * 20 + 5] == 2 and touches[5 * 20 + 5] == 1
    assert temoins[6 * 20 + 5] == 1 and temoins.sum() == 3


def test_hors_de_la_zone_pas_de_case():
    assert gps_juger.Grille(ZONE).case(np.array([49.9, 60.0, 50.0]), np.array([5.0, 5.0, 19.99])).tolist() == [-1, -1, 19]


@pytest.mark.parametrize(
    ("temoins", "touches", "attendu"),
    [(200, 100, PROBABLE), (9, 3, PROBABLE), (10, 3, TROP_PEU), (2, 2, TROP_PEU), (200, 4, PAS_DE_SIGNE), (30, 0, PAS_DE_SIGNE), (5, 0, TROP_PEU), (0, 0, TROP_PEU)],
)
def test_la_reponse_d_une_case(temoins, touches, attendu):
    assert juger(np.array([temoins]), np.array([touches]))[0] == attendu


def test_le_hasard_seul_ne_donne_presque_jamais_d_alerte():
    hasard = np.random.default_rng(0)
    temoins = hasard.integers(1, 300, 100_000)
    alertes = (juger(temoins, hasard.binomial(temoins, gps_juger.FOND)) == PROBABLE).mean()
    assert alertes <= 2 * gps_juger.HASARD_MAX


def test_la_fourchette_contient_la_vraie_part():
    hasard = np.random.default_rng(0)
    bas, haut = gps_juger.fourchette(np.full(20_000, 40), hasard.binomial(40, 0.3, 20_000))
    assert ((bas <= 0.3) & (haut >= 0.3)).mean() > 0.92


def test_un_brouillage_apparait_dans_la_bonne_case():
    calmes = [vol(i, [False] * 5, lat=52.5, lon=15.5) for i in range(40)]
    touches = [vol(i, [False, True, True, False], lat=57.5, lon=3.5) for i in range(40, 60)]
    cartes = analyser(ensemble(calmes + touches), ZONE)
    assert np.argwhere(cartes["reponse"] == PROBABLE).tolist() == [[7, 3]]
    assert np.argwhere(cartes["reponse"] == PAS_DE_SIGNE).tolist() == [[2, 15]]


def test_par_heure_ne_regarde_que_la_case():
    notes = ensemble([vol(0, [False, True], pas_s=3600), vol(1, [True, True], lat=56.5)])
    heures = gps_juger.par_heure(notes, ZONE, (5, 5))
    assert heures["temoins"][:3] == [1, 1, 0] and heures["touches"][:3] == [0, 1, 0]


# --- Les essais ---


def test_un_brouillage_fabrique_reste_dans_son_cercle_et_son_heure():
    notes = ensemble([vol(0, [False] * 6, pas_s=3600), vol(1, [False] * 6, pas_s=3600, lat=58.5)])
    faux = gps_valider.brouiller(notes, 55.5, 5.5, part=1, debut_h=2, heures=3, hasard=np.random.default_rng(0))
    assert faux.mauvais.tolist() == [False, False, True, True, True, False] + [False] * 6
    assert not notes.mauvais.any()  # les vraies notes ne changent pas


def test_les_deux_moities_n_ont_aucun_avion_en_commun():
    a, b = gps_valider.partager(ensemble([vol(i, [False] * 3) for i in range(50)]), np.random.default_rng(0))
    assert not set(a.avion) & set(b.avion) and len(set(a.avion) | set(b.avion)) == 50


REGLAGES = config.lire_reglage("gps")
ESSAIS = config.DONNEES / "propre" / "gps" / REGLAGES["jours"]["verification"] / "essais.json"


@pytest.mark.skipif(not ESSAIS.exists(), reason="essais pas encore lancés")
def test_les_essais_respectent_les_attentes_ecrites_avant():
    essais, attendu = json.loads(ESSAIS.read_text("utf-8")), REGLAGES["attendu"]
    calme, moities = essais["region_calme"], essais["moities"]
    assert essais["jour"] != REGLAGES["jours"]["reglage"]
    assert calme["fausses_alertes"] / calme["cases_jugees"] <= attendu["fausses_alertes_region_calme_max"]
    assert moities["confirmees"] / moities["alertes"] >= attendu["alertes_confirmees_min"]
    assert moities["calmes_contredites"] / moities["calmes"] <= attendu["calmes_contredites_max"]
    (jour_entier,) = [f for f in essais["fabriques"] if f["part_des_avions"] == 0.25 and f["heures"] == 24]
    assert jour_entier["trouves"] / jour_entier["essais"] >= attendu["brouillages_du_jour_trouves_min"]
    assert sum(f["alertes_loin_du_cercle"] for f in essais["fabriques"]) == 0


# --- Les vraies données et la page ---

JOUR = date(2026, 11, 24)
RELEVE = config.DONNEES / "propre" / "gps" / JOUR.isoformat()


@pytest.mark.skipif(not (RELEVE / "brouillage.json").exists(), reason="relevé pas encore fait")
def test_les_vraies_donnees_sont_anonymes_et_coherentes(tmp_path):
    colonnes = pq.read_schema(RELEVE / "europe_moyen_orient.parquet").names
    assert set(colonnes) == {"avion", *tel.COLONNES}
    zone = config.lire_zone("europe_moyen_orient")
    gps, _ = carte_exporter.exporter_gps(JOUR, zone, tmp_path)
    carres = json.loads((tmp_path / "gps_brouillage.geojson").read_text("utf-8"))["features"]
    assert len(carres) == len(gps["cases"]) == "".join(gps["grille"]).count("x") == sum(x["cases"] for x in gps["lieux"])
    for cle, case in gps["cases"].items():
        y, x = map(int, cle.split("-"))
        assert gps["grille"][y][x] == "x"
        assert case["part_min"] <= gps["touches"][y][x] / gps["temoins"][y][x] <= case["part_max"]
        assert max(case["heures"]["temoins"]) <= gps["temoins"][y][x] <= sum(case["heures"]["temoins"])


def test_une_case_presque_rouge_n_est_pas_dite_calme():
    bilan = {"grille": ["..x?"], "temoins": [[74, 200, 50, 4]], "touches": [[5, 2, 40, 1]]}
    assert carte_exporter.marquer_les_doutes(bilan) == ["~.x?"]


def test_un_jour_sans_releve_efface_l_ancien(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    (tmp_path / "gps_gris.geojson").write_text("{}")
    assert carte_exporter.exporter_gps(JOUR, ZONE, tmp_path) == (None, {})
    assert not (tmp_path / "gps_gris.geojson").exists()


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_les_textes_de_la_page():
    script = """
    import { caseIci, resumer, texteDeLaCase } from "./web/js/brouillage.js";
    const heures = { temoins: [], touches: [] };
    const gps = { coin: [0, 50], case_degres: 1, fond: 0.01, grille: ["x.", "?~"], temoins: [[224, 90], [4, 74]], touches: [[120, 0], [2, 5]],
      cases: { "0-0": { lieu: "Turquie", part_min: 0.47, part_max: 0.6, heures } }, lieux: [{ nom: "Turquie" }], part_probable: 0.04, part_trop_peu: 0.8 };
    const dire = (lat, lon) => texteDeLaCase(caseIci(gps, lat, lon), gps.fond);
    console.log(JSON.stringify([dire(50.5, 0.5), dire(50.5, 1.5), dire(51.5, 0.5), dire(51.5, 1.5), caseIci(gps, 49, 0.5), caseIci(gps, 50.5, 2.5),
      resumer(gps), resumer({ ...gps, lieux: [] })]));
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    rouge, calme, inconnue, doute, sud, est, bilan, rien = json.loads(sortie.stdout.replace("\u00a0", " "))
    assert rouge[0] == "Brouillage GPS probable" and "pas forcément ici que se trouve le brouilleur" in rouge[2]
    assert dict(rouge[1]) == {"Avions témoins": "224", "GPS perdu ou dégradé": "120, soit 54 %", "Sans brouillage": "2 au plus", "Part réelle": "Entre 47 et 60 %"}
    assert calme[0] == "Pas de signe de brouillage" and "peut m'échapper" in calme[2]
    assert inconnue[0].startswith("Trop peu d'avions") and "Je ne sais pas" in inconnue[2]
    assert doute[0] == "Un doute, pas une alerte" and "pas assez net" in doute[2]
    assert sud is None and est is None
    assert "4 % de la zone" in bilan and "Turquie" in bilan and "80 % de la zone, il y a trop peu d'avions" in bilan
    assert rien.startswith("Aucun signe de brouillage ce jour-là.")
