"""Fait jouer le match : l'IA contre le CFAR, sur les mêmes morceaux et avec les mêmes règles.

    python -m panoptes.ia_comparer --jeu danemark
    python -m panoptes.ia_comparer --jeu xview3 --sans-examen   (vérifie que tout marche)
    python -m panoptes.ia_comparer --jeu xview3                 (une seule fois)

1. Réglage : chacun choisit le seuil qui lui donne sa meilleure note, sur des morceaux à part.
2. Examen : les seuils ne bougent plus. Avec xView3, l'examen ne peut être passé qu'une fois.
"""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from panoptes import config, ia_entrainer, ia_modele, ia_morceaux
from panoptes.ia_morceaux import FIXE, INCERTAIN, NAVIRE, Morceau
from panoptes.radar_associer import TAILLES, associer
from panoptes.radar_detecter import SEUIL, combiner, ecart_a_la_mer, regrouper
from panoptes.radar_geometrie import PIXEL_M

SEUILS = {"cfar": np.arange(5, 40.5, 0.5), "ia": np.arange(0.06, 0.96, 0.02)}
TIRAGES = 1000
IMAGES_MIN = 8  # avec moins d'images, on tire au sort des morceaux plutôt que des images entières
NOMS = {
    "cfar": "CFAR, seuil réglé ici",
    "cfar_v3": "CFAR, seuil de la V3",
    "v3": "V3 complète (CFAR puis tri)",
    "ia": "IA",
}


# --- Les deux joueurs : chacun rend une liste de points (ligne, colonne, note) ---


def chercher_cfar(m: Morceau) -> np.ndarray:
    ecart = combiner({k: ecart_a_la_mer(image, m.mer) for k, image in enumerate(m.image)})
    return np.array([(g["ligne"], g["colonne"], g["ecart"]) for g in regrouper(ecart, SEUILS["cfar"][0])]).reshape(-1, 3)


def points_de_la_v3(m: Morceau) -> np.ndarray:
    return np.column_stack([m.v3, np.ones(len(m.v3))])


# --- L'arbitre ---


def pres_de(points: np.ndarray, objets: np.ndarray, tolerance_m: float) -> np.ndarray:
    if not len(points) or not len(objets):
        return np.zeros(len(points), bool)
    ecarts = np.hypot(points[:, None, 0] - objets["ligne"], points[:, None, 1] - objets["colonne"]) * PIXEL_M
    return (ecarts <= tolerance_m).any(axis=1)


def arbitrer(points: np.ndarray, objets: np.ndarray, seuil: float, tolerance_m: float, bord: int) -> dict:
    """Compte les navires trouvés, les ratés et les fausses alertes d'un morceau.

    Un seul point peut trouver un navire : le deuxième est une fausse alerte. Près d'un objet
    incertain, un point ne compte pas. Les objets fixes (éoliennes, balises) sont comptés à part,
    car ma V3 les retire ensuite avec OpenStreetMap.
    """
    points = points[points[:, 2] >= seuil]
    note = ia_morceaux.dans_le_carre(objets, (0, 0), bord)
    navires = objets[(objets["genre"] == NAVIRE) & note]
    flous = objets[(objets["genre"] == INCERTAIN) | ((objets["genre"] == NAVIRE) & ~note)]
    places = np.column_stack([navires["ligne"], navires["colonne"]]).astype(float)
    couples = associer(points[:, :2], places, np.full(len(navires), tolerance_m))
    reste = np.delete(points, list(couples), axis=0)
    # Un point du bord peut trouver un navire juste à l'intérieur, mais il n'est jamais une fausse alerte.
    dedans = ((reste[:, :2] >= bord) & (reste[:, :2] < ia_morceaux.COTE - bord)).all(axis=1)
    reste = reste[dedans & ~pres_de(reste, flous, tolerance_m)]
    fixe = pres_de(reste, objets[objets["genre"] == FIXE], tolerance_m)
    vus = np.isin(np.arange(len(navires)), list(couples.values()))
    return {
        "trouves": len(couples),
        "rates": len(navires) - len(couples),
        "fausses": int((~fixe).sum()),
        "fixes": int(fixe.sum()),
        "vus": vus,
        "longueurs": navires["longueur_m"],
    }


def note(trouves, rates, fausses):
    """La note F1 : 1 si tout est trouvé sans aucune fausse alerte, 0 si rien n'est trouvé."""
    return 2 * trouves / np.maximum(2 * trouves + rates + fausses, 1)


def additionner(comptes: list[dict]) -> dict:
    total = {n: sum(c[n] for c in comptes) for n in ("trouves", "rates", "fausses", "fixes")}
    return total | {"note": round(float(note(total["trouves"], total["rates"], total["fausses"])), 3)}


def choisir_le_seuil(jeux: list, objets: list, seuils: np.ndarray, regles: dict) -> tuple[float, dict]:
    """Le seuil qui donne la meilleure note sur les morceaux de réglage."""
    bilans = [
        additionner([arbitrer(p, o, s, regles["tolerance_m"], regles["bord_pixels"]) for p, o in zip(jeux, objets)])
        for s in seuils
    ]
    meilleur = int(np.argmax([b["note"] for b in bilans]))
    return round(float(seuils[meilleur]), 2), bilans[meilleur]


def par_taille(comptes: list[dict]) -> dict:
    vus = np.concatenate([c["vus"] for c in comptes])
    longueurs = np.concatenate([c["longueurs"] for c in comptes])
    bilan = {}
    for bas, haut, nom in TAILLES:
        groupe = (longueurs > 0) & (longueurs >= bas) & (longueurs < haut)
        bilan[nom] = {"navires": int(groupe.sum()), "rates": int((groupe & ~vus).sum())}
    return bilan


def tirer_au_sort(a: list[dict], b: list[dict], origines: list[str], graine: int) -> np.ndarray:
    """L'avance de a sur b, si l'examen avait contenu d'autres morceaux du même genre.

    On retire au sort des images entières : les morceaux d'une même image ont la même mer,
    donc ils ne sont pas des preuves indépendantes.
    """
    groupes = np.array(origines) if len(set(origines)) >= IMAGES_MIN else np.arange(len(origines))
    noms = np.unique(groupes)

    def sommes(comptes):
        tableau = np.array([(c["trouves"], c["rates"], c["fausses"]) for c in comptes], float)
        return np.stack([tableau[groupes == n].sum(0) for n in noms])

    sa, sb = sommes(a), sommes(b)
    choix = np.random.default_rng(graine).integers(0, len(noms), (TIRAGES, len(noms)))
    return note(*sa[choix].sum(1).T) - note(*sb[choix].sum(1).T)


# --- Le match ---


def lire_et_jouer(jeu: str, part: str, reseau) -> dict:
    """Fait chercher chaque joueur dans tous les morceaux d'une part."""
    bord = config.lire_reglage("ia")["match"]["bord_pixels"]
    partie = {"points": [], "objets": [], "origines": [], "mer_km2": 0.0}
    with ThreadPoolExecutor(4) as equipe:  # le CFAR est le plus lent : il avance sur 4 morceaux à la fois
        chemins = ia_morceaux.lister(jeu, part)
        for k in range(0, len(chemins), 4):
            morceaux = [ia_morceaux.lire(c) for c in chemins[k : k + 4]]
            cfar = equipe.map(chercher_cfar, morceaux)
            ia = [ia_modele.chercher(reseau, m.image, m.mer) for m in morceaux]
            for m, a, b in zip(morceaux, cfar, ia):
                partie["points"].append({"cfar": a, "ia": b, "v3": points_de_la_v3(m)})
                partie["objets"].append(m.objets)
                partie["origines"].append(m.origine)
                partie["mer_km2"] += float(m.mer[bord:-bord, bord:-bord].sum()) * PIXEL_M**2 / 1e6
    return partie


def verdict(gain: float, part_devant: float, attendu: dict) -> str:
    if gain >= attendu["gain_min"] and part_devant >= attendu["sur_100_tirages"] / 100:
        return "ia"
    if -gain >= attendu["gain_min"] and 1 - part_devant >= attendu["sur_100_tirages"] / 100:
        return "cfar"
    return "egalite"


def regler(jeu: str, reseau, m: dict) -> tuple[dict, dict]:
    """Choisit le seuil de chaque joueur sur les morceaux de réglage, sans toucher à l'examen."""
    reglage = lire_et_jouer(jeu, "reglage", reseau)
    seuils, au_reglage = {}, {}
    for nom in ("cfar", "ia"):
        points = [p[nom] for p in reglage["points"]]
        seuils[nom], au_reglage[nom] = choisir_le_seuil(points, reglage["objets"], SEUILS[nom], m)
    return seuils, au_reglage


def executer(jeu: str) -> dict:
    regles = config.lire_reglage("ia")
    sortie = config.DONNEES / "propre" / "ia" / jeu / "match.json"
    if jeu == "xview3" and sortie.exists():
        raise SystemExit("L'examen xView3 a déjà été passé. Le refaire après l'avoir vu fausserait le résultat.")
    reseau = ia_entrainer.charger(jeu)
    m = regles["match"]
    seuils, au_reglage = regler(jeu, reseau, m)

    examen = lire_et_jouer(jeu, "examen", reseau)
    joueurs = {"ia": ("ia", seuils["ia"]), "cfar": ("cfar", seuils["cfar"]), "cfar_v3": ("cfar", SEUIL)}
    if jeu == "danemark":  # le tri de la V3 a besoin des cartes et des images plus anciennes
        joueurs["v3"] = ("v3", 0)
    comptes = {
        nom: [
            arbitrer(p[liste], o, seuil, m["tolerance_m"], m["bord_pixels"])
            for p, o in zip(examen["points"], examen["objets"])
        ]
        for nom, (liste, seuil) in joueurs.items()
    }
    avances = tirer_au_sort(comptes["ia"], comptes["cfar"], examen["origines"], m["graine"])
    bilans = {nom: additionner(c) | {"nom": NOMS[nom], "par_taille": par_taille(c)} for nom, c in comptes.items()}
    if "v3" in bilans:
        # Les points que la V3 n'explique pas sont marqués « incertains » dans la bonne réponse. Ses fausses
        # alertes seraient donc toujours à zéro : on ne garde que ce qui est vraiment mesuré.
        bilans["v3"] |= {"fausses": None, "fixes": None, "note": None}
    gain = bilans["ia"]["note"] - bilans["cfar"]["note"]
    resultat = {
        "jeu": jeu,
        "seuils": seuils,
        "reglage": au_reglage,
        "examen": {
            "morceaux": len(examen["objets"]),
            "images": len(set(examen["origines"])),
            "mer_km2": round(examen["mer_km2"]),
            "joueurs": bilans,
        },
        "gain": round(gain, 3),
        "gain_entre": [round(float(x), 3) for x in np.percentile(avances, [2.5, 97.5])],
        "tirages_ia_devant": round(float((avances > 0).mean()), 3),
        "verdict": verdict(gain, float((avances > 0).mean()), regles["attendu"]),
        "empreintes": {
            "reseau": hashlib.sha256(ia_entrainer.chemin_du_reseau(jeu).read_bytes()).hexdigest()[:16],
            "regles": hashlib.sha256((config.RACINE / "reglages" / "ia.toml").read_bytes()).hexdigest()[:16],
        },
    }
    sortie.write_text(json.dumps(resultat, indent=2, ensure_ascii=False), "utf-8")
    return resultat


def raconter(r: dict) -> None:
    print(f"Examen : {r['examen']['morceaux']} morceaux, {r['examen']['mer_km2']:,} km² de mer")
    print(f"{'':30}{'trouvés':>8}{'ratés':>7}{'fausses':>9}{'fixes':>7}{'note':>7}")
    for b in r["examen"]["joueurs"].values():
        colonnes = zip(("trouves", "rates", "fausses", "fixes", "note"), (8, 7, 9, 7, 7))
        print(f"{b['nom']:30}" + "".join(f"{'?' if b[n] is None else b[n]:>{large}}" for n, large in colonnes))
    print(f"Avance de l'IA : {r['gain']:+.3f} (entre {r['gain_entre'][0]:+.3f} et {r['gain_entre'][1]:+.3f})")
    print(f"Verdict : {r['verdict']}")


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Compare l'IA et le CFAR")
    lecteur.add_argument("--jeu", required=True, choices=["danemark", "xview3"])
    lecteur.add_argument("--sans-examen", action="store_true", help="règle les seuils et s'arrête avant l'examen")
    options = lecteur.parse_args()
    if options.sans_examen:
        seuils, bilans = regler(options.jeu, ia_entrainer.charger(options.jeu), config.lire_reglage("ia")["match"])
        for nom, bilan in bilans.items():
            print(f"{NOMS[nom]:30} seuil {seuils[nom]:5}  {bilan}")
    else:
        raconter(executer(options.jeu))
