"""Prépare le site pour GitHub Pages, et refuse de continuer s'il contient une clé, une donnée brute ou un fichier sans licence.

python -m panoptes.site_preparer                 fabrique le site et donnees.zip dans data/publication/, sans rien envoyer
python -m panoptes.site_preparer --zip x.zip     la même chose, avec des données déjà préparées (sur GitHub)
python -m panoptes.site_preparer --depot         vérifie les fichiers du dépôt et tout son historique
"""

import argparse
import json
import re
import shutil
import subprocess
import zipfile
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from panoptes import config

PUBLICATION = config.DONNEES / "publication"
PAGES = (".html", ".css", ".js", ".mjs", ".svg", ".txt")
DEPOT = (*PAGES, ".py", ".md", ".toml", ".yml", ".example", ".gitignore")
LOURD = 25_000_000  # GitHub refuse les fichiers de plus de 100 Mo, et un téléphone n'en veut pas de 25
LOURD_DEPOT = 2_000_000

SECRETS = {
    "une adresse mail": re.compile(r"(?<![\w.+-])(?!noreply@)[\w.+-]+@(?!users\.noreply\.github\.com)[\w-]+\.(?:com|fr|org|net|io|eu)\b"),
    "un dossier de l'ordinateur": re.compile(r"/(?:Users|home)/\w+"),
    "une clé privée": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY"),
    "un jeton": re.compile(r"\b(?:gh[pousr]_\w{20,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}|eyJ[\w-]{15,}\.[\w-]{15,})"),
    "un lien signé": re.compile(r"[?&](?:sig|signature|x-amz-signature|x-goog-signature|token|api_?key)=[\w%+/-]{8,}", re.I),
    "un mot de passe": re.compile(r"\b(?:api_?key|token|secret|password|mot_de_passe)\b[\"']?\s*[:=]\s*[\"'][^\"'\s]{12,}[\"']", re.I),
}
IDENTITES = {"mmsi", "imo", "callsign", "indicatif", "hex", "icao", "icao24", "immatriculation", "registration", "shipname", "nom_navire", "destination"}


def lire_les_licences() -> list[str]:
    """Les fichiers de données permis : ceux du premier tableau de LICENCES.md."""
    donnees = (config.RACINE / "LICENCES.md").read_text("utf-8").split("## Dans le dépôt")[0]
    cases = [ligne.split("|")[1] for ligne in donnees.splitlines() if ligne.startswith("| `")]
    return [motif for case in cases for motif in re.findall(r"`([^`]+)`", case)]


def valeurs_du_env() -> list[str]:
    """Mes vraies clés, s'il y en a : elles ne doivent apparaître nulle part."""
    env = config.RACINE / ".env"
    lignes = env.read_text("utf-8").splitlines() if env.exists() else []
    valeurs = [ligne.split("=", 1)[1].strip().strip("\"'") for ligne in lignes if "=" in ligne and not ligne.startswith("#")]
    return [v for v in valeurs if len(v) >= 6]


def secrets(texte: str, cles: list[str]) -> list[str]:
    trouves = [nom for nom, motif in SECRETS.items() if motif.search(texte)]
    return trouves + (["une clé du fichier .env"] if any(c in texte for c in cles) else [])


def identites(objet) -> set[str]:
    """Les champs qui diraient quel navire ou quel avion c'est."""
    if isinstance(objet, dict):
        return {c for c in objet if c.lower() in IDENTITES}.union(*map(identites, objet.values()))
    if isinstance(objet, list):
        return set().union(*map(identites, objet))
    return set()


def verifier_le_site(site: Path) -> list[str]:
    """La liste de ce qui empêche de publier."""
    permis, cles, problemes = lire_les_licences(), valeurs_du_env(), []
    for chemin in sorted(f for f in site.rglob("*") if f.is_file()):
        nom = chemin.relative_to(site).as_posix()
        donnee = nom.removeprefix("donnees/")
        if donnee != nom and not any(fnmatchcase(donnee, m) for m in permis):
            problemes.append(f"{nom} : pas de licence dans LICENCES.md")
        elif donnee == nom and chemin.suffix not in PAGES:
            problemes.append(f"{nom} : ce n'est pas un fichier de page")
        if chemin.stat().st_size > LOURD:
            problemes.append(f"{nom} : trop lourd")
        if chemin.suffix in (".bin", ".jpg", ".webp"):
            continue
        texte = chemin.read_text("utf-8")
        problemes += [f"{nom} : contient {quoi}" for quoi in secrets(texte, cles)]
        if chemin.suffix in (".json", ".geojson"):
            problemes += [f"{nom} : contient le champ « {champ} »" for champ in sorted(identites(json.loads(texte)))]
    return problemes


def git(*ordre: str) -> str:
    return subprocess.run(["git", *ordre], cwd=config.RACINE, capture_output=True, check=True).stdout.decode("utf-8", "replace")


def permis_dans_le_depot(nom: str) -> bool:
    chemin = PurePosixPath(nom)
    prive = chemin.parts[0] == "data" or chemin.name == ".env"
    return not prive and (chemin.suffix or chemin.name) in DEPOT


def verifier_le_depot() -> list[str]:
    """Les fichiers prêts à être enregistrés, puis chaque version de chaque fichier déjà enregistrée."""
    cles, problemes = valeurs_du_env(), []
    fichiers = [n for n in git("ls-files", "-co", "--exclude-standard").splitlines() if (config.RACINE / n).is_file()]
    contenus = [(n, (config.RACINE / n).read_bytes()) for n in fichiers]
    for objet in git("rev-list", "--all", "--objects").splitlines():
        sha, _, nom = objet.partition(" ")
        if nom and git("cat-file", "-t", sha).strip() == "blob":
            contenus.append((nom, git("cat-file", "blob", sha).encode()))
    for nom, contenu in contenus:
        if not permis_dans_le_depot(nom):
            problemes.append(f"{nom} : n'a rien à faire dans le dépôt")
        if len(contenu) > LOURD_DEPOT:
            problemes.append(f"{nom} : trop lourd pour du code")
        if not nom.startswith("web/vendor/") and nom != "tests/test_site.py":  # MapLibre crédite ses auteurs ; le test fabrique de fausses clés
            problemes += [f"{nom} : contient {quoi}" for quoi in secrets(contenu.decode("utf-8", "replace"), cles)]
    auteurs = set(git("log", "--all", "--format=%ae%n%ce").split())
    problemes += ["une adresse mail privée signe l'historique" for a in auteurs if not a.endswith(("@users.noreply.github.com", "noreply@github.com"))]
    return sorted(set(problemes))


def assembler(donnees: Path, sortie: Path) -> Path:
    """Les pages, plus les données dans « donnees/ » : la même disposition que serveur.py."""
    site = sortie / "site"
    shutil.rmtree(site, ignore_errors=True)
    cache = shutil.ignore_patterns(".DS_Store")
    shutil.copytree(config.RACINE / "web", site, ignore=cache)
    shutil.copytree(donnees, site / "donnees", ignore=cache)
    return site


def empaqueter(donnees: Path, sortie: Path) -> Path:
    archive = sortie / "donnees.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(config.RACINE / "LICENCES.md", "LICENCES.md")
        for fichier in sorted(f for f in donnees.rglob("*") if f.is_file() and f.name != ".DS_Store"):
            z.write(fichier, f"donnees/{fichier.relative_to(donnees).as_posix()}")
    return archive


def conclure(problemes: list[str], quoi: str) -> None:
    if problemes:
        raise SystemExit(f"{quoi} : à corriger avant de publier.\n- " + "\n- ".join(problemes))
    print(f"{quoi} : aucune clé, aucune donnée brute, rien sans licence.")


def main() -> None:
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--zip", type=Path)
    options.add_argument("--depot", action="store_true")
    o = options.parse_args()
    if o.depot:
        return conclure(verifier_le_depot(), "Dépôt")
    PUBLICATION.mkdir(parents=True, exist_ok=True)
    donnees = config.DONNEES / "web"
    if o.zip:
        shutil.rmtree(PUBLICATION / "recu", ignore_errors=True)
        with zipfile.ZipFile(o.zip) as z:
            z.extractall(PUBLICATION / "recu")
        donnees = PUBLICATION / "recu" / "donnees"
    site = assembler(donnees, PUBLICATION)
    conclure(verifier_le_site(site), "Site")
    if not o.zip:
        archive = empaqueter(donnees, PUBLICATION)
        print(f"{archive.relative_to(config.RACINE)} : {archive.stat().st_size / 1e6:.0f} Mo")
    print(f"{site.relative_to(config.RACINE)} : {sum(f.stat().st_size for f in site.rglob('*') if f.is_file()) / 1e6:.0f} Mo. Rien n'a été envoyé.")


if __name__ == "__main__":
    main()
