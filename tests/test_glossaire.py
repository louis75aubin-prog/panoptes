"""Le glossaire doit rester vrai : chaque terme est complet, et le code qu'il cite existe."""

import re

import pytest

from panoptes.config import RACINE

DOSSIERS = ["", "src/panoptes", "web", "web/js", "tests", "zones", "reglages"]
FICHIER = re.compile(r"\.?[\w-]*\.(?:py|js|toml|html|css|gitignore)|\.gitignore")

texte = (RACINE / "GLOSSAIRE.md").read_text("utf-8")
TERMES = {bloc.split("\n", 1)[0]: bloc.split("\n## ")[0] for bloc in texte.split("\n### ")[1:]}


def trouver(nom: str):
    return next((RACINE / d / nom for d in DOSSIERS if (RACINE / d / nom).is_file()), None)


@pytest.mark.parametrize("terme", TERMES)
def test_chaque_terme_est_complet_et_son_code_existe(terme):
    lignes = TERMES[terme].strip().split("\n")
    assert len(lignes) == 5, "il faut : le nom, une phrase, Où, Piège, Réponse"
    _, explication, ou, piege, reponse = lignes
    assert explication.endswith(".")
    assert ou.startswith("- **Où :** ")
    assert piege.startswith("- **Piège :** ") and piege.endswith("?")
    assert reponse.startswith("- **Réponse :** ")

    contenu = None
    for cite in re.findall(r"`([^`]+)`", ou):
        if FICHIER.fullmatch(cite):
            chemin = trouver(cite)
            assert chemin, f"{cite} n'existe pas"
            contenu = chemin.read_text("utf-8")
        else:
            assert contenu and re.search(rf"(?<!\w){re.escape(cite)}(?!\w)", contenu), f"{cite} est introuvable"
