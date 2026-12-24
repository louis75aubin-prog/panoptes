"""Panoptès et Orbitarium forment une seule appli : sélecteur, passage, icône, mémoire, et les images de SENTINEL-1D."""

import hashlib
import json
import re
import shutil
import subprocess
import tomllib
from fnmatch import fnmatchcase

import pytest

from panoptes import config, satellite, site_preparer

WEB = config.RACINE / "web"
JOURNEE = config.DONNEES / "web" / "journee.json"
# Le même calcul est dans les tests d'Orbitarium : si tu changes un fichier, recopie-le là-bas et change les deux nombres.
COMMUNS = {"passage.css": "75081b8115260fdf", "js/passage.js": "f06c0dd8c97c1884"}


def lire(nom: str) -> str:
    return (WEB / nom).read_text("utf-8")


@pytest.mark.parametrize("nom", COMMUNS)
def test_les_fichiers_communs_sont_les_memes_dans_les_deux_depots(nom):
    assert hashlib.sha256((WEB / nom).read_bytes()).hexdigest()[:16] == COMMUNS[nom], "à recopier dans l'autre dépôt"


def test_le_passage_s_affiche_avant_tout_le_reste():
    corps = lire("index.html").split("<body", 1)[1]
    assert corps.index('<script src="js/passage.js" data-ici="mer"></script>') < corps.index("<main")
    assert '<link rel="stylesheet" href="passage.css" />' in lire("index.html")


@pytest.mark.parametrize("page", ["index.html", "sources.html"])
def test_la_meme_icone_qu_orbitarium_sur_l_ecran_d_accueil(page):
    contenu = lire(page)
    assert '<link rel="manifest" href="../orbitarium/manifest.webmanifest" />' in contenu
    assert '<meta name="apple-mobile-web-app-title" content="Orbitarium" />' in contenu
    assert "viewport-fit=cover" in contenu  # sinon la page s'arrête à l'encoche
    assert "black-translucent" not in contenu  # iOS 27 floute alors le haut de la page, quoi qu'on fasse


def test_la_memoire_connait_tous_les_fichiers_du_site():
    listes = {nom: set(re.findall(r'"([^"]+)"', re.search(rf"const {nom} = \[(.*?)\]", lire("sw.js"), re.S)[1])) for nom in ("PAGES", "DONNEES")}
    for nom in listes["PAGES"] - {"./"}:
        assert (WEB / nom).is_file(), nom
    assert {f"js/{f.name}" for f in (WEB / "js").glob("*.js")} <= listes["PAGES"]
    permis = site_preparer.lire_les_licences()
    assert all(any(fnmatchcase(nom, m) for m in permis) for nom in listes["DONNEES"])


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
@pytest.mark.parametrize("message", ["preparer", "terre"])  # le premier vient d'Orbitarium, le second de la carte
def test_la_carte_s_ouvre_sans_connexion(message):
    """Fait tourner sw.js avec une fausse mémoire : on prépare, on coupe le réseau, puis on demande les fichiers comme la page."""
    script = """
      import { readFileSync } from "node:fs";
      const ICI = "http://essai/panoptes/", ecoute = {}, garde = new Map();
      const cle = (r) => new URL(r.url ?? r, ICI).href;
      const memoire = { match: async (r) => garde.get(cle(r))?.clone(), put: async (r, reponse) => void garde.set(cle(r), reponse) };
      globalThis.caches = { open: async () => memoire, keys: async () => [] };
      globalThis.self = { addEventListener: (nom, f) => (ecoute[nom] = f), skipWaiting() {}, clients: { claim() {} }, registration: { scope: ICI } };
      let reseau = true, enCours = 0, ensemble = 0;
      globalThis.fetch = async (r) => {
        if (!reseau) throw new Error("pas de réseau");
        if (cle(r).endsWith(".webp")) ensemble = Math.max(ensemble, ++enCours);
        await new Promise((suite) => setTimeout(suite, 1));
        if (cle(r).endsWith(".webp")) enCours--;
        return new Response(cle(r));
      };
      (0, eval)(readFileSync("web/sw.js", "utf-8"));
      let attente; const waitUntil = (p) => (attente = p);
      const images = () => [...garde.keys()].filter((nom) => nom.endsWith(".webp"));
      ecoute.install({ waitUntil }); await attente;
      const avant = images(), pret = garde.has(ICI + "prepare-le");
      ecoute.message({ data: MESSAGE, waitUntil }); await attente;
      const terre = images();
      const demander = (nom, mode = "cors") => new Promise((suite) => {
        ecoute.fetch({ request: { method: "GET", mode, url: ICI + nom }, respondWith: (p) => suite(p.then((r) => r.text(), () => "rien")) });
      });
      const detail = await demander("donnees/fond/satellite/6/33/19.webp"); // on s'approche une fois avec Internet
      reseau = false;
      const sorties = {};
      for (const vieille of [false, true]) {
        if (vieille) garde.set(ICI + "prepare-le", new Response("0"));
        sorties[vieille] = [await demander("vendor/maplibre-gl/maplibre-gl-worker.mjs?v=6.23.1"), await demander("donnees/fond/terre.geojson"),
          await demander("", "navigate"), await demander("inconnue", "navigate"), await demander("inconnu.js"),
          await demander("donnees/fond/satellite/3/4/2.webp"), (await demander("donnees/fond/satellite/6/33/19.webp")) === detail];
      }
      console.log(JSON.stringify({ ...sorties, terre, avant, pret, ensemble }));
    """.replace("MESSAGE", json.dumps(message))
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, cwd=config.RACINE)
    ici = "http://essai/panoptes/"
    attendu = [f"{ici}vendor/maplibre-gl/maplibre-gl-worker.mjs", f"{ici}donnees/fond/terre.geojson", ici, ici, "rien", f"{ici}donnees/fond/satellite/3/4/2.webp", True]
    resultat = json.loads(sortie.stdout)
    terre = {f"{ici}donnees/fond/satellite/{z}/{x}/{y}.webp" for z, x, y in satellite.toutes_les_tuiles(satellite.lire_les_niveaux()[:1])}
    assert set(resultat.pop("terre")) == terre  # la Terre entière est gardée d'avance
    # Mais après les pages et doucement : la première version faisait attendre l'ouverture de la carte.
    assert (resultat.pop("avant"), resultat.pop("pret"), resultat.pop("ensemble")) == ([], True, 4)
    assert resultat == {"false": attendu, "true": attendu}  # mémoire fraîche, puis vieille


def test_le_lien_vers_le_satellite():
    vue = lire("index.html").split('data-pour="image"', 1)[1].split("</section>", 1)[0]
    assert re.search(r'href="\.\./orbitarium/#sat=66315" data-passage="espace">\s*Voir ce satellite en direct', vue)
    assert "Non identifiés" in vue and "ça ne veut pas dire qu'il ne se passe rien" in vue


@pytest.mark.skipif(not JOURNEE.exists(), reason="journée pas encore exportée")
def test_les_images_montrees_viennent_toutes_de_sentinel_1d():
    """La vue « image » nomme le satellite : ce serait faux avec l'image d'un autre."""
    journee = json.loads(JOURNEE.read_text("utf-8"))
    zones = [tomllib.loads(f.read_text("utf-8")) for f in (config.RACINE / "zones").glob("*.toml")]
    jour = journee["jour"].replace("-", "")
    images = [nom for nom in re.findall(r"S1[A-D]_IW_GRDH_\w+", json.dumps(zones, default=str)) if f"_{jour}T" in nom]
    assert len(images) == len(journee["panoptes"]) > 0
    assert all(nom.startswith("S1D_") for nom in images)
