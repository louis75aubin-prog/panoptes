"""Mesure les erreurs du moteur 2 : accuse-t-il des navires honnêtes, et rate-t-il de fausses positions ?

    python -m panoptes.positions_valider 2026-11-20:baltique 2026-11-29:kattegat_nord

Trois essais, sur de vraies images :
1. les vrais navires, tels quels : « absent » est alors, presque à coup sûr, une fausse accusation ;
2. les mêmes navires, dont je fausse la position exprès : le moteur doit répondre « absent » ;
3. les mêmes navires, dont je dérègle l'horloge : le moteur ne doit pas les accuser.
La méthode simple, pour comparer : « aucun point brillant à l'endroit annoncé, donc absent ».
"""

import argparse
import json
from collections import Counter
from datetime import date

import numpy as np

from panoptes import config
from panoptes.positions_juger import SURPRISE_MAX, Echos, Points, apprendre_les_echos, juger, rayon_m
from panoptes.positions_relever import HORLOGES_S, Image, lire_points, lire_releve
from panoptes.radar_geometrie import PIXEL_M
from panoptes.radar_telecharger import dossier_brut

DEPLACEMENTS = 5  # fausses positions tirées au hasard pour chaque navire
LOIN_KM = 5
HORLOGES_FAUSSES_S = (-300, -180, -60, 60, 180, 300)
EN_ROUTE_NOEUDS = 3  # une horloge fausse ne déplace pas un navire à l'ancre
TAILLES = ((15, 20), (20, 30), (30, 60), (60, 1000))


def deplacer(navire: dict, image: Image, hasard: np.random.Generator) -> dict | None:
    """Le même navire, annoncé ailleurs en mer, à plus de 5 km de sa vraie place."""
    forme = image.fichiers["vv"]
    for _ in range(200):
        ligne, colonne = hasard.uniform(0, forme.height), hasard.uniform(0, forme.width)
        if np.hypot(ligne - navire["ligne"], colonne - navire["colonne"]) * PIXEL_M < LOIN_KM * 1000:
            continue
        faux = placer(navire, ligne, colonne, image)
        if faux:
            haut, gauche = ligne - navire["ligne"], colonne - navire["colonne"]
            return faux | {"trajet": [p and [p[0] + haut, p[1] + gauche] for p in navire["trajet"]]}
    return None


def placer(navire: dict, ligne: float, colonne: float, image: Image) -> dict | None:
    """None si le radar ne regardait pas là : à terre, trop près d'une côte, ou hors de l'image."""
    if not image.contient(ligne, colonne):
        return None
    mesure = image.mesurer(ligne, colonne, rayon_m(navire))
    return mesure and navire | {"ligne": ligne, "colonne": colonne, "echo": mesure[0], "mer": mesure[1]}


def fausser_l_horloge(navire: dict, ecart_s: int, image: Image) -> dict | None:
    """Le même navire, dont l'horloge avance ou retarde de ecart_s secondes."""
    rang = ecart_s // (HORLOGES_S[1] - HORLOGES_S[0])
    place = navire["trajet"][HORLOGES_S.index(ecart_s)]
    faux = place and placer(navire, *place, image)
    vide = [None] * abs(rang)
    trajet = navire["trajet"][rang:] + vide if rang > 0 else vide + navire["trajet"][:rang]
    return faux and faux | {"trajet": trajet}


def methode_simple(navire: dict, points: Points) -> bool:
    """Aucun point libre à l'endroit annoncé : la méthode simple dit « absent »."""
    distances = np.hypot(points.lignes - navire["ligne"], points.colonnes - navire["colonne"]) * PIXEL_M
    return not (points.libres & (distances <= rayon_m(navire))).any()


def essayer(jour: date, zone: str, echos: Echos) -> list[dict]:
    releve, bruts = lire_releve(jour, zone), lire_points(jour, zone)
    image = Image.ouvrir(dossier_brut(jour, zone), zone)
    hasard = np.random.default_rng(jour.toordinal())
    pris = set(releve["points_avec_ais"])
    essais = []

    def noter(genre: str, navire: dict | None, points: Points) -> None:
        if navire:
            avis = juger(navire, points, echos)
            p = echos.part_ratee(navire["longueur_m"], navire["mer"]) if navire["mer"] else 1.0
            commun = {"image": f"{jour}:{zone}", "genre": genre, "longueur_m": navire["longueur_m"], "part_ratee": p}
            essais.append(commun | {"moteur": avis["reponse"], "simple": methode_simple(navire, points)})

    for n in releve["navires"]:
        # Dès qu'on fausse sa position, son vrai point n'a plus de propriétaire.
        points = Points.de(bruts, pris - {n["point"]})
        noter("vrai", n, points)
        for _ in range(DEPLACEMENTS):
            noter("fausse_position", deplacer(n, image, hasard), points)
        if n["vitesse_noeuds"] >= EN_ROUTE_NOEUDS and n["point"] is not None:
            for ecart in HORLOGES_FAUSSES_S:
                noter("fausse_horloge", fausser_l_horloge(n, ecart, image), points)
    return essais


def resumer(essais: list[dict]) -> dict:
    resume = {}
    for genre in ("vrai", "fausse_position", "fausse_horloge"):
        groupe = [e for e in essais if e["genre"] == genre]
        resume[genre] = {
            "essais": len(groupe),
            "moteur_dit_absent": sum(e["moteur"] == "absent" for e in groupe),
            "simple_dit_absent": sum(e["simple"] for e in groupe),
            "reponses": dict(Counter(e["moteur"] for e in groupe).most_common()),
        }
    faux = [e for e in essais if e["genre"] == "fausse_position"]
    resume["fausses_positions_par_taille"] = [
        {"de_m": bas, "a_m": haut, "essais": len(g), "trouvees": sum(e["moteur"] == "absent" for e in g)}
        for bas, haut in TAILLES
        for g in [[e for e in faux if bas <= e["longueur_m"] < haut]]
    ]
    vrais = [e["part_ratee"] for e in essais if e["genre"] == "vrai"]
    resume["fausses_accusations_prevues_au_plus"] = round(sum(p for p in vrais if p <= SURPRISE_MAX), 1)
    return resume


def executer(images: list[tuple[date, str]]) -> dict:
    echos = apprendre_les_echos()
    essais = [e for jour, zone in images for e in essayer(jour, zone, echos)]
    par_image = {f"{jour}:{zone}": resumer([e for e in essais if e["image"] == f"{jour}:{zone}"]) for jour, zone in images}
    return resumer(essais) | {"par_image": par_image}


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Mesure les erreurs du moteur 2")
    lecteur.add_argument("images", nargs="+", help="par exemple 2026-11-20:baltique")
    lecteur.add_argument("--sortie", default="essais.json")
    options = lecteur.parse_args()
    resultat = executer([(date.fromisoformat(jour), zone) for jour, zone in (i.split(":") for i in options.images)])
    chemin = config.DONNEES / "propre" / "positions" / options.sortie
    chemin.write_text(json.dumps(resultat, indent=2, ensure_ascii=False), "utf-8")
    print(json.dumps({k: v for k, v in resultat.items() if k != "par_image"}, indent=1, ensure_ascii=False))
