"""La mise en ligne : ce qui n'a rien à faire sur Internet doit être refusé."""

import json
import subprocess

import pytest

from panoptes import config, site_preparer as s


@pytest.fixture
def site(tmp_path):
    dossier = tmp_path / "site"
    (dossier / "donnees" / "avions").mkdir(parents=True)
    (dossier / "index.html").write_text("<h1>Panoptès</h1>", "utf-8")
    (dossier / "donnees" / "avions" / "00.bin").write_bytes(b"\xff\x00")
    (dossier / "donnees" / "navires.geojson").write_text('{"features": []}', "utf-8")
    return dossier


def test_un_site_propre_passe(site):
    assert s.verifier_le_site(site) == []


@pytest.mark.parametrize("nom", ["donnees/ais_brut.csv", "donnees/avions/traces.json", "donnees/notes.geojson", "cle.pem", ".env"])
def test_un_fichier_sans_licence_ou_inconnu_est_refuse(site, nom):
    (site / nom).write_text("{}", "utf-8")
    assert [p for p in s.verifier_le_site(site) if p.startswith(nom)]


@pytest.mark.parametrize("texte, quoi", [
    ("ecris a jean.dupont@exemple.fr", "adresse mail"),
    ("/Users/jean/code", "dossier de l'ordinateur"),
    ("-----BEGIN RSA PRIVATE KEY-----", "clé privée"),
    ("ghp_" + "a1" * 18, "jeton"),
    ("https://x.fr/f.tif?sig=AbCd1234EfGh", "lien signé"),
    ('API_KEY = "abcdefgh12345678"', "mot de passe"),
])
def test_chaque_secret_est_vu(site, texte, quoi):
    (site / "index.html").write_text(texte, "utf-8")
    assert any(quoi in p for p in s.verifier_le_site(site))


def test_les_vraies_cles_du_env_sont_cherchees(site, tmp_path, monkeypatch):
    (tmp_path / "LICENCES.md").write_text((config.RACINE / "LICENCES.md").read_text("utf-8"), "utf-8")
    (tmp_path / ".env").write_text("# note\nCLE=zorglub42\nVIDE=\n", "utf-8")
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (site / "index.html").write_text("bonjour zorglub42", "utf-8")
    assert any("fichier .env" in p for p in s.verifier_le_site(site))


def test_le_numero_d_un_navire_est_refuse_meme_bien_cache(site):
    (site / "donnees" / "navires.geojson").write_text(json.dumps({"features": [{"properties": [{"MMSI": 1}]}]}), "utf-8")
    assert any("MMSI" in p for p in s.verifier_le_site(site))


@pytest.mark.parametrize("nom, permis", [
    ("src/panoptes/config.py", True), (".gitignore", True), (".env.example", True), (".github/workflows/publier.yml", True),
    (".env", False), ("data/web/journee.json", False), ("notes.csv", False), ("image.tif", False), ("poids.pt", False),
])
def test_ce_qui_peut_aller_dans_le_depot(nom, permis):
    assert s.permis_dans_le_depot(nom) is permis


def test_l_historique_aussi_est_fouille(tmp_path, monkeypatch):
    """Un fichier effacé reste dans l'historique de Git : il faut le retrouver."""
    monkeypatch.setattr(config, "RACINE", tmp_path)
    qui = ["-c", "user.name=Essai", "-c", "user.email=essai@exemple.fr", "-c", "commit.gpgsign=false"]
    s.git("init", "-q")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "brut.csv").write_text("1", "utf-8")
    s.git("add", "-A")
    s.git(*qui, "commit", "-qm", "un")
    (tmp_path / "data" / "brut.csv").unlink()
    s.git("add", "-A")
    s.git(*qui, "commit", "-qm", "deux")
    problemes = s.verifier_le_depot()
    assert any("data/brut.csv" in p for p in problemes) and any("adresse mail privée" in p for p in problemes)
    assert not any("exemple" in p for p in problemes)  # le rapport ne répète pas l'adresse


def test_le_vrai_depot_est_propre():
    try:
        assert s.verifier_le_depot() == []
    except (FileNotFoundError, subprocess.CalledProcessError):
        pytest.skip("pas de dépôt Git ici")


@pytest.mark.skipif(not (config.DONNEES / "web" / "journee.json").exists(), reason="carte pas encore exportée")
def test_reel_le_site_se_prepare_et_le_zip_redonne_le_meme(tmp_path):
    donnees = config.DONNEES / "web"
    site = s.assembler(donnees, tmp_path)
    assert s.verifier_le_site(site) == []
    noms = {f.relative_to(site / "donnees").as_posix() for f in (site / "donnees").rglob("*") if f.is_file()}
    with s.zipfile.ZipFile(s.empaqueter(donnees, tmp_path)) as z:
        assert set(z.namelist()) == {"LICENCES.md"} | {f"donnees/{n}" for n in noms}
    # Et dans l'autre sens : une licence sans fichier serait un oubli.
    assert all(any(s.fnmatchcase(n, motif) for n in noms) for motif in s.lire_les_licences())
