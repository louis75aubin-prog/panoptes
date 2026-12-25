"""L'écran d'accueil : la démo, les trois choix, le panneau qui glisse et les fiches."""

import json
import re
import shutil
import subprocess

import numpy as np
import pytest

from panoptes import config, demo_exporter, serveur

ACCUEIL = (config.RACINE / "web" / "index.html").read_text("utf-8")
CARTE = (config.RACINE / "web" / "js" / "carte.js").read_text("utf-8")
BATEAUX = (config.RACINE / "web" / "js" / "bateaux.js").read_text("utf-8")
DEMO = config.DONNEES / "web" / "demo.json"
NAVIRES = config.DONNEES / "web" / "navires.geojson"
avec_node = pytest.mark.skipif(shutil.which("node") is None, reason="node absent")


def node(script: str):
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    return json.loads(sortie.stdout.replace("\u00a0", " "))


# --- La page ---


def test_trois_choix_seulement_et_les_bateaux_par_defaut():
    choix = re.findall(r'<input type="radio" name="vue" value="(\w+)"( checked)? /><span>([^<]+)', ACCUEIL)
    assert choix == [("bateaux", " checked", "Bateaux"), ("gps", "", "GPS brouillé"), ("tout", "", "Tout voir")]
    assert re.findall(r'class="vue" data-pour="(\w+)"', ACCUEIL) == ["bateaux", "enquetes", "image", "gps", "tout"]
    assert 'id="voir-enquetes"' in ACCUEIL and 'id="voir-bateaux"' in ACCUEIL  # les enquêtes s'ouvrent par un bouton, avec un retour


def test_les_cadres_verts_ne_sont_que_dans_les_enquetes():
    vues = re.search(r"const VUES = \{(.+?)\n\};", CARTE, re.S)[1]
    assert re.findall(r'(\w+): \[[^]]*"cadres"', vues) == ["enquetes"]
    assert 'montrer("panoptes-bord", choix.has("cadres"));' in CARTE


def test_les_anciens_liens_marchent_toujours():
    """#disparus a été publié : l'adresse doit ouvrir les bateaux, pas une page vide."""
    assert 'ANCIENS_NOMS = { disparus: "bateaux" }' in CARTE and "ANCIENS_NOMS[lu] ?? lu" in CARTE
    assert "disparus" not in ACCUEIL + (config.RACINE / "web" / "sources.html").read_text("utf-8")


@avec_node
def test_la_phrase_du_haut_lit_ses_nombres_dans_les_donnees():
    phrase, vide = node("""
        import { resumer } from "./web/js/bateaux.js";
        console.log(JSON.stringify([resumer({ avec_ais: 30, sans_ais: 12 }, "2026-12-02"), resumer(null, "2026-12-02")]));
    """)
    assert phrase == "42 détections depuis l'espace le 2 décembre. 12 ne sont reliées à aucun signal."
    assert vide.startswith("Pas de détections")
    assert not re.search(r"7.?109|2.?209|75.?575|\b15 enquêtes|\b12 jours", ACCUEIL + CARTE + BATEAUX)  # aucun nombre du jour écrit à la main


@avec_node
def test_l_orange_est_plus_visible_que_le_bleu():
    bleu, orange = node("""
        import { couches } from "./web/js/bateaux.js";
        console.log(JSON.stringify(couches((nom) => nom)));
    """)
    assert (bleu["paint"]["circle-color"], orange["paint"]["circle-color"]) == ("navire", "sans-ais")
    assert (bleu["filter"][2], orange["filter"][2]) == (True, False)  # la liste va du dessous vers le dessus : l'orange est devant
    tailles = [c["paint"]["circle-radius"][3:] for c in (bleu, orange)]
    assert tailles[0][::2] == tailles[1][::2] and all(o > b for b, o in zip(tailles[0][1::2], tailles[1][1::2]))


@pytest.mark.skipif(not NAVIRES.exists(), reason="navires pas encore exportés")
def test_reel_la_phrase_compte_les_points_de_la_carte():
    ais = [f["properties"]["ais"] for f in json.loads(NAVIRES.read_text("utf-8"))["features"]]
    compte = json.loads((NAVIRES.parent / "journee.json").read_text("utf-8"))["navires"]
    assert (compte["avec_ais"], compte["sans_ais"]) == (sum(ais), len(ais) - sum(ais))


def test_plus_de_dossiers_sur_la_carte_mais_la_mesure_reste():
    scripts = "".join(f.read_text("utf-8") for f in (config.RACINE / "web" / "js").glob("*.js") if f.name != "sources.js")
    assert "dossier" not in (ACCUEIL + scripts).lower()
    assert "essais-fusion" in (config.RACINE / "web" / "sources.html").read_text("utf-8")


@pytest.mark.parametrize("page", ["index.html", "sources.html"])
def test_les_pages_portent_les_memes_regles_que_le_serveur(page):
    """GitHub Pages n'envoie pas ces règles : la page doit les contenir."""
    contenu = re.search(r'http-equiv="Content-Security-Policy"\s+content="([^"]+)"', (config.RACINE / "web" / page).read_text("utf-8"))
    assert contenu[1] == serveur.REGLES


def test_aucune_adresse_ne_commence_par_une_barre():
    """Le site en ligne est dans un sous-dossier : une adresse comme « /js/carte.js » y serait fausse."""
    for f in (config.RACINE / "web").glob("**/*"):
        if f.suffix in (".html", ".js", ".css") and "vendor" not in f.parts:
            assert not re.search(r"""(?:href|src|url)\s*[=(:]\s*["'`]?/(?!/)""", f.read_text("utf-8")), f.name


# --- La démo ---

RECIT = {
    "jour": "2026-11-29", "lieu": "Au large", "type": "cargo", "longueur_m": 120, "heures": 3, "imagines": 500, "points": [[0, 0]] * 4,
    "reponse": "point", "vrai": "A", "candidats": [{"nom": "A", "p": 0.955}, {"nom": "B", "p": 0.03}], "essais": {"justes": 219, "reponses": 226},
}


@avec_node
def test_la_demo_dure_30_secondes_et_dit_que_c_est_un_test():
    recit = node(f'import {{ etapes }} from "./web/js/demo.js"; console.log(JSON.stringify(etapes({json.dumps(RECIT)})))')
    assert sum(e["ms"] for e in recit) == 30_000
    phrases = [e["phrase"] for e in recit]
    assert "Pour ce test, je cache son signal pendant 3 heures." in phrases
    assert "Réponse du moteur : c'est le point A, à plus de 90 %." in phrases and "c'était bien le point A" in phrases[-1]
    assert all(p.count(". ") == 0 for p in phrases)  # une phrase par étape
    assert "choisi parce qu'il est clair" in recit[-1]["detail"]
    # Le score ne vaut que dans ces conditions : elles doivent être dites avec lui.
    assert "au Danemark, quand le moteur désigne un point en étant sûr à 80 % ou plus, il a raison 219 fois sur 226" in recit[-1]["detail"]
    assert "Test : je connais la réponse" in ACCUEIL and ">Passer<" in ACCUEIL


@avec_node
def test_la_demo_n_embellit_pas_une_erreur():
    cas = [{**RECIT, "vrai": "B"}, {**RECIT, "reponse": "ne_sait_pas"}, {**RECIT, "reponse": "aucun"}]
    a, b, c = node(f'import {{ etapes }} from "./web/js/demo.js"; console.log(JSON.stringify({json.dumps(cas)}.map(etapes)))')
    assert "c'était le point B" in a[-1]["phrase"] and "bien" not in a[-1]["phrase"]
    assert "je ne sais pas" in b[-2]["phrase"] and "bien" not in b[-1]["phrase"]
    assert "aucun de ces points" in c[-2]["phrase"] and "bien" not in c[-1]["phrase"]


@avec_node
def test_le_trajet_avance_et_le_cadre_contient_tout():
    trajets, cadre = node("""
        import { autour, debut } from "./web/js/demo.js";
        const t = [[0, 0], [2, 0], [2, 4]];
        console.log(JSON.stringify([[-1, 0, 0.25, 0.75, 1, 9].map((part) => debut(t, part).at(-1)), autour([[3, 1], [-1, 5]])]));
    """)
    assert trajets == [[0, 0], [0, 0], [1, 0], [2, 2], [2, 4], [2, 4]] and cadre == [-1, 1, 3, 5]


def test_l_image_reduite_garde_les_navires():
    mer = np.full((10, 11), 100, "uint16")
    mer[3, 7] = 5000
    petite = demo_exporter.reduire(mer, 5)
    assert petite.shape == (2, 2) and petite[0, 1] == 5000
    gris = demo_exporter.eclaircir(petite)
    assert gris[0, 1] == 255 and gris[1, 0] < 70


def test_les_points_hors_du_cadre_sont_retires():
    cadre = demo_exporter.Window(10, 20, 5, 5)  # colonne, ligne, largeur, hauteur
    point = {"lon": 1.23456, "lat": 2.0}
    points = [{**point, "ligne": 20, "colonne": 10}, {**point, "ligne": 25, "colonne": 10}, {**point, "ligne": 22, "colonne": 9}]
    assert demo_exporter.dans_le_cadre(points, cadre) == [[1.2346, 2.0]]


@pytest.mark.parametrize("justes, type_navire, message", [(554, "cargo", "ce n'est plus la même"), (555, "plaisance", "navire de commerce")])
def test_la_demo_s_arrete_si_quelque_chose_cloche(monkeypatch, tmp_path, justes, type_navire, message):
    dossier = tmp_path / "propre" / "enquetes"
    dossier.mkdir(parents=True)
    (dossier / "essais.json").write_text(json.dumps({"images": [], "par_duree": {"1": {"moteur": {"justes": 555}}}}), "utf-8")
    monkeypatch.setattr(config, "DONNEES", tmp_path)
    scene = type("Scene", (), {"jour": None})
    monkeypatch.setattr(demo_exporter, "refaire_les_essais", lambda *_: ((scene, None, None), justes))
    navires = type("Traces", (), {"types": np.full(2000, type_navire, object)})
    monkeypatch.setattr(demo_exporter.traces, "lire", lambda _: navires)
    with pytest.raises(SystemExit, match=message):
        demo_exporter.exporter()
    assert not (tmp_path / "web").exists()


@pytest.mark.skipif(not DEMO.exists(), reason="démo pas encore exportée")
def test_reel_la_demo_tient_ensemble():
    d = json.loads(DEMO.read_text("utf-8"))
    assert d["type"] in demo_exporter.TYPES_PERMIS and d["longueur_m"] % 10 == 0
    assert d["avant"][-1] == d["apres"][0]  # le trajet reprend là où le signal est coupé
    vrai = next(c for c in d["candidats"] if c["nom"] == d["vrai"])
    fin = np.array(d["apres"][-1]) - [vrai["lon"], vrai["lat"]]
    assert np.hypot(fin[0] * np.cos(np.radians(vrai["lat"])), fin[1]) * 111.2 < 1  # le vrai navire est bien sur « son » point
    lons, lats = np.array(d["radar"]).T
    assert all(lons.min() < c["lon"] < lons.max() and lats.min() < c["lat"] < lats.max() for c in d["candidats"])
    assert len(d["pas"][0]) == 150 and d["imagines"] == 500


# --- Le panneau et les fiches ---


@avec_node
def test_le_panneau_va_au_niveau_le_plus_proche_du_geste():
    niveaux = node("""
        import { niveauVise } from "./web/js/feuille.js";
        const h = { bas: 188, milieu: 422, haut: 772 };
        console.log(JSON.stringify([[200, 0], [400, 0], [700, 0], [250, 1], [250, 3], [600, -3]].map(([ou, v]) => niveauVise(h, ou, v))));
    """)
    assert niveaux == ["bas", "milieu", "haut", "milieu", "haut", "bas"]  # un geste rapide va plus loin que le doigt


@avec_node
def test_chaque_fiche_a_une_seule_phrase_et_n_accuse_personne():
    fiches = node("""
        import { texteAvion, texteCable, textePanoptes, texteSansDonnees } from "./web/js/fiche.js";
        import { texteDuBateau } from "./web/js/bateaux.js";
        const n = { minute: 600, longueur_m: 91, type: "cargo" };
        console.log(JSON.stringify([
          texteAvion({ methode: "adsb", vitesse: 800, altitude: 10000, tranche: "haute" }), texteAvion({ methode: "mlat", tranche: "sol" }),
          texteDuBateau({ ...n, ais: true }, "2026-11-16"), texteDuBateau({ ...n, ais: false, type: "inconnu" }, "2026-11-16"),
          textePanoptes({ ...n, ais: true }), textePanoptes({ minute: 600 }), textePanoptes({ minute: 600, gfw_ais: true }),
          texteCable({ type: "telecom", etat: "inconnu", longueur_km: 12.4 }, "emodnet"), texteSansDonnees(true, false, 10), texteSansDonnees(false, false, 10),
        ]));
    """)
    assert fiches.pop() is None
    for titre, lignes, suite, phrase, *_ in fiches:
        assert titre and phrase.endswith(".") and phrase.count(". ") == 0 and "undefined" not in json.dumps([titre, lignes, suite, phrase])
        texte = json.dumps([titre, suite, phrase], ensure_ascii=False).lower().replace("ne veut pas dire suspect", "")
        assert not re.search("illégal|suspect|espion", texte)
    assert fiches[1][3] == "Au sol." and fiches[5][0] == "Non identifié"
    assert "« Sans signal » ne veut pas dire suspect" in fiches[3][3] and "suspect" not in fiches[2][3]
    assert fiches[2][4] == [["Type", "Cargo"], ["Longueur", "91 m"], ["16 novembre", "10 h 00 UTC"]] and fiches[3][4][0] == ["Type", "Inconnu"]
    assert "ne veut pas dire qu'il ne se passe rien" in fiches[-1][3]
