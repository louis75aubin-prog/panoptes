"""Prépare la lecture jour par jour de la vue « Bateaux » : un petit fichier par jour, dans data/web/jours/.

    python -m panoptes.navires_jours 2026-11-13 2026-11-24

Ce sont les détections de Global Fishing Watch, nettoyées par navires_nettoyer. Le dernier jour est celui de la carte :
ses fichiers existent déjà (navires.geojson et gris_mer.geojson), on ne les recopie pas.

On compte des détections, pas des bateaux : un navire vu trois jours de suite compte trois fois.
"""

import argparse
import json
import shutil
from datetime import date, timedelta
from pathlib import Path

import shapely
from shapely.geometry import shape

from panoptes import config, navires_nettoyer
from panoptes.carte_exporter import ecrire, mer_non_regardee, objet

ZONE = "europe_moyen_orient"
JOURS_MAX = 31


def lister_les_jours(premier: date, dernier: date) -> list[date]:
    if not 1 <= (dernier - premier).days < JOURS_MAX:
        raise SystemExit(f"Il faut entre 2 et {JOURS_MAX} jours, dans l'ordre.")
    return [premier + timedelta(n) for n in range((dernier - premier).days + 1)]


def lire_objets(chemin: Path) -> list[dict]:
    return json.loads(chemin.read_text("utf-8"))["features"]


def lire_un_jour(jour: date) -> tuple[Path, dict, list]:
    """Le dossier du jour, sa fiche et ce que le satellite a regardé. Nettoie le jour s'il ne l'est pas encore."""
    dossier = config.DONNEES / "propre" / "navires" / jour.isoformat() / ZONE
    if not (dossier / "source.json").exists():
        navires_nettoyer.nettoyer(jour, ZONE)
    fiche = json.loads((dossier / "source.json").read_text("utf-8"))
    return dossier, fiche, [shape(o["geometry"]) for o in lire_objets(dossier / "passages.geojson")]


def ecrire_le_gris(terre, passages: list, zone: config.Zone, destination: Path | None) -> float:
    """La mer que ces passages n'ont pas regardée : dessinée si on donne un fichier, et sa part de la mer."""
    gris, part = mer_non_regardee(terre, passages, zone)
    if destination:
        ecrire([objet(shapely.set_precision(gris.simplify(0.02), 0.01))], destination)
    return round(part, 3)


def exporter(premier: date, dernier: date) -> Path:
    jours = lister_les_jours(premier, dernier)
    web = config.DONNEES / "web"
    carte = json.loads((web / "journee.json").read_text("utf-8"))["jour"]
    if dernier.isoformat() != carte:
        raise SystemExit(f"Le dernier jour doit être celui de la carte, le {carte} : c'est le jour des enquêtes.")
    zone = config.lire_zone(ZONE)
    terre = shapely.union_all([shapely.make_valid(shape(o["geometry"])) for o in lire_objets(web / "fond" / "terre.geojson")])

    sortie = web / "jours"
    shutil.rmtree(sortie, ignore_errors=True)  # pour ne pas garder un jour d'une ancienne période
    sortie.mkdir()
    resume, deja_regarde = [], []
    for jour in jours:
        dossier, fiche, passages = lire_un_jour(jour)
        gris = depuis = None
        if jour != dernier:
            shutil.copyfile(dossier / "detections.geojson", sortie / f"{jour}.geojson")
            gris = sortie / f"{jour}_gris.geojson"
        if jour != premier:
            depuis = sortie / f"{jour}_gris_depuis.geojson"
        # Le gris de la lecture recule chaque jour : il ne reste que la mer jamais regardée depuis le premier jour.
        deja_regarde = [shapely.union_all([*deja_regarde, *passages])]
        resume.append(
            {
                "jour": jour.isoformat(),
                "avec_ais": fiche["avec_ais_associe"],
                "sans_ais": fiche["sans_ais_associe"],
                "part_non_regardee": ecrire_le_gris(terre, passages, zone, gris),
                "part_jamais_regardee": ecrire_le_gris(terre, deja_regarde, zone, depuis),
            }
        )
        r = resume[-1]
        print(f"{jour} : {r['avec_ais'] + r['sans_ais']:,} détections, {r['part_jamais_regardee']:.0%} de la mer encore jamais regardée")
    (sortie / "resume.json").write_text(json.dumps(resume), "utf-8")
    return sortie


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Prépare la lecture jour par jour des détections de bateaux")
    lecteur.add_argument("premier", type=date.fromisoformat)
    lecteur.add_argument("dernier", type=date.fromisoformat)
    options = lecteur.parse_args()
    print("Terminé :", exporter(options.premier, options.dernier))
