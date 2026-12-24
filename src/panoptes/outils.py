"""Petites fonctions utilisées par plusieurs scripts."""

import json
import urllib.parse
import urllib.request
from pathlib import Path

TAILLE_MAX = 200_000_000  # un fichier de carte plus gros que 200 Mo serait anormal
QUI = {"User-Agent": "cable-map/0.1 (python)"}
MORCEAU = 1_000_000


def telecharger_json(adresse: str, destination: Path, formulaire: dict | None = None) -> None:
    donnees = urllib.parse.urlencode(formulaire).encode() if formulaire else None
    demande = urllib.request.Request(adresse, donnees, QUI)
    with urllib.request.urlopen(demande, timeout=150) as reponse:
        contenu = reponse.read(TAILLE_MAX + 1)
    if len(contenu) > TAILLE_MAX:
        raise OSError(f"{destination.name} est anormalement gros.")
    resultat = json.loads(contenu)  # échoue si le serveur a renvoyé une page d'erreur
    if not (resultat.get("features") or resultat.get("elements")):
        raise OSError(f"{destination.name} est vide : {resultat.get('remark', 'aucun objet reçu')}")
    if "remark" in resultat:  # Overpass signale ainsi une réponse coupée en route
        raise OSError(f"{destination.name} est incomplet : {resultat['remark']}")
    provisoire = destination.with_suffix(".part")
    provisoire.write_bytes(contenu)
    provisoire.rename(destination)
    print(f"  {destination.name:28}{len(contenu) / 1e6:7.1f} Mo")


def lire_json(adresse: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(adresse, headers=QUI), timeout=60) as reponse:
        return json.load(reponse)


def taille_distante(adresse: str) -> int:
    """Demande au serveur la taille d'un fichier, sans le télécharger."""
    demande = urllib.request.Request(adresse, headers=QUI, method="HEAD")
    with urllib.request.urlopen(demande, timeout=60) as reponse:
        return int(reponse.headers["Content-Length"])


def telecharger_gros(adresse: str, destination: Path, taille: int) -> None:
    """Écrit le fichier petit bout par petit bout, pour ne pas remplir la mémoire."""
    provisoire = destination.with_suffix(destination.suffix + ".part")
    demande = urllib.request.Request(adresse, headers=QUI)
    with urllib.request.urlopen(demande, timeout=60) as reponse, provisoire.open("wb") as fichier:
        while morceau := reponse.read(MORCEAU):
            fichier.write(morceau)
    if provisoire.stat().st_size != taille:
        raise OSError(f"{destination.name} est incomplet : relance le téléchargement.")
    provisoire.rename(destination)
    print(f"  {destination.name:28}{taille / 1e6:7.1f} Mo", flush=True)
