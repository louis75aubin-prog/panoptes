"""Télécharge les positions d'avions d'une journée depuis adsb.lol.

L'archive d'une journée pèse environ 3,5 Go, mais les positions tiennent dans
48 fichiers (un par demi-heure, moins de 1 Go en tout). On demande donc au
serveur seulement ces morceaux : c'est ce qu'on appelle une requête « Range ».

    python -m panoptes.avions_telecharger 2026-11-24
"""

import argparse
import gzip
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from panoptes import config

NOM_ATTENDU = re.compile(r"^\./heatmap/(\d\d)\.bin\.ttf$")
NOMBRE_DE_DEMI_HEURES = 48
BLOC = 512  # une archive .tar est découpée en blocs de 512 octets
SONDE = 4096 * BLOC  # environ 2 Mo


def dossier_brut(jour: date) -> Path:
    return config.DONNEES / "brut" / "avions" / jour.isoformat()


def lire_morceau(adresse: str, debut: int, taille: int) -> bytes:
    demande = urllib.request.Request(
        adresse, headers={"Range": f"bytes={debut}-{debut + taille - 1}"}
    )
    with urllib.request.urlopen(demande, timeout=60) as reponse:
        if reponse.status != 206:  # 206 = « voici seulement le morceau demandé »
            raise OSError("Le serveur n'accepte pas les téléchargements par morceaux.")
        contenu = reponse.read()
    if len(contenu) != taille:
        raise OSError(f"Morceau incomplet : {len(contenu)} octets au lieu de {taille}.")
    return contenu


class Archive:
    """L'archive est coupée en plusieurs parties : on la lit comme si elle était entière."""

    def __init__(self, parties: list[tuple[str, int]]):
        self.parties = parties
        self.taille = sum(taille for _, taille in parties)

    def lire(self, debut: int, taille: int) -> bytes:
        contenu = b""
        for adresse, taille_partie in self.parties:
            if taille > 0 and debut < taille_partie:
                ici = min(taille, taille_partie - debut)
                contenu += lire_morceau(adresse, debut, ici)
                debut, taille = debut + ici, taille - ici
            debut -= taille_partie
        return contenu


def ouvrir_archive(jour: date) -> tuple[Archive, str]:
    nom = f"v{jour:%Y.%m.%d}-planes-readsb-prod-0"
    depot = f"adsblol/globe_history_{jour.year}"
    with urllib.request.urlopen(
        f"https://api.github.com/repos/{depot}/releases/tags/{nom}", timeout=30
    ) as reponse:
        fichiers = sorted(json.load(reponse)["assets"], key=lambda f: f["name"])
    parties = []
    for fichier in fichiers:
        # GitHub redirige vers un autre serveur : on garde l'adresse finale.
        demande = urllib.request.Request(
            fichier["browser_download_url"], headers={"Range": "bytes=0-0"}
        )
        with urllib.request.urlopen(demande, timeout=30) as reponse:
            parties.append((reponse.geturl(), fichier["size"]))
    return Archive(parties), f"https://github.com/{depot}/releases/tag/{nom}"


def lire_etiquette(bloc: bytes) -> tuple[str, int]:
    """Chaque fichier d'un .tar est précédé d'une étiquette : son nom et sa taille."""
    nom = bloc[:100].split(b"\0")[0].decode("utf-8", "replace")
    return nom, int(bloc[124:136].strip(b"\0 ") or b"0", 8)


def parcourir(archive, position: int) -> list[tuple[str, int, int]]:
    """Saute d'étiquette en étiquette et note les fichiers de positions."""
    trouves = []
    while position < archive.taille:
        nom, taille = lire_etiquette(archive.lire(position, BLOC))
        if correspond := NOM_ATTENDU.match(nom):
            trouves.append((correspond[1], position + BLOC, taille))
        elif trouves or not nom or nom.startswith("./traces"):
            break  # dossier terminé, fin de l'archive, ou début des traces
        position += BLOC + (taille + BLOC - 1) // BLOC * BLOC
    return trouves


def derniere_trace(archive, debut: int, sonde: int) -> int | None:
    """Position de la dernière étiquette de trace dans un petit morceau, ou None."""
    morceau = archive.lire(debut, min(sonde, archive.taille - debut))
    for i in range(len(morceau) // BLOC - 1, -1, -1):
        bloc = morceau[i * BLOC : (i + 1) * BLOC]
        if bloc[257:262] == b"ustar" and bloc.startswith(b"./traces/"):
            return debut + i * BLOC
    return None


def lister_positions(archive, sonde: int = SONDE) -> list[tuple[str, int, int]]:
    """Renvoie (demi-heure, position, taille) pour chaque fichier de positions.

    L'ordre des dossiers change selon les jours. Si les positions ne sont pas au
    début, elles sont après les traces : on cherche alors la fin des traces par
    dichotomie, en coupant la zone de recherche en deux à chaque essai.
    """
    trouves = parcourir(archive, 0)
    if not trouves:
        gauche, droite = 0, archive.taille
        while droite - gauche > sonde:
            milieu = (gauche + droite) // 2 // BLOC * BLOC
            if derniere_trace(archive, milieu, sonde) is None:
                droite = milieu  # plus de traces ici : la fin est à gauche
            else:
                gauche = milieu  # encore des traces : la fin est à droite
        derniere = derniere_trace(archive, gauche, sonde)
        if derniere is not None:
            _, taille = lire_etiquette(archive.lire(derniere, BLOC))
            trouves = parcourir(archive, derniere + BLOC + (taille + BLOC - 1) // BLOC * BLOC)
    if not trouves:
        raise SystemExit("Aucun fichier de positions trouvé dans cette archive.")
    return sorted(trouves)


def telecharger_un(archive, position: int, taille: int, destination: Path) -> None:
    contenu = archive.lire(position, taille)
    gzip.decompress(contenu)  # échoue si le fichier est abîmé (somme de contrôle)
    provisoire = destination.with_suffix(".part")
    provisoire.write_bytes(contenu)
    provisoire.rename(destination)


def telecharger(jour: date, reglage: dict, accord: bool = False) -> Path:
    config.verifier_jour_passe(jour)
    archive, page = ouvrir_archive(jour)
    fichiers = lister_positions(archive)

    dossier = dossier_brut(jour)
    a_faire = []
    for numero, position, taille in fichiers:
        destination = dossier / f"{numero}.bin.gz"
        if not (destination.exists() and destination.stat().st_size == taille):
            a_faire.append((position, taille, destination))

    total = sum(taille for _, taille, _ in a_faire)
    config.verifier_place(total, accord)
    dossier.mkdir(parents=True, exist_ok=True)
    print(f"{len(a_faire)} fichiers à télécharger, {total / 1e6:.0f} Mo")
    with ThreadPoolExecutor(reglage["telechargements_en_parallele"]) as equipe:
        list(equipe.map(lambda f: telecharger_un(archive, *f), a_faire))

    presentes = {numero for numero, _, _ in fichiers}
    manquantes = [f"{i:02d}" for i in range(NOMBRE_DE_DEMI_HEURES) if f"{i:02d}" not in presentes]
    if manquantes:
        print("Attention, demi-heures absentes de l'archive :", ", ".join(manquantes))
    fiche = {
        "source": "adsb.lol",
        "adresse": page,
        "licence": "ODbL 1.0 - https://opendatacommons.org/licenses/odbl/1-0/",
        "jour": jour.isoformat(),
        "telecharge_le": date.today().isoformat(),
        "demi_heures_manquantes": manquantes,
    }
    (dossier / "source.json").write_text(json.dumps(fiche, indent=2, ensure_ascii=False), "utf-8")
    return dossier


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Télécharge une journée d'avions (adsb.lol)")
    lecteur.add_argument("jour", type=date.fromisoformat, help="par exemple 2026-11-24")
    lecteur.add_argument("--reglage", default="leger", choices=["leger", "complet"])
    lecteur.add_argument("--accord", action="store_true", help="autorise plus de 2 Go")
    options = lecteur.parse_args()
    print("Terminé :", telecharger(options.jour, config.lire_reglage(options.reglage), options.accord))
