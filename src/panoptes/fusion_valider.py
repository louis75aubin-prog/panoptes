"""Mesure combien de dossiers sont dus au simple hasard.

    python -m panoptes.fusion_valider reglage
    python -m panoptes.fusion_valider verification

Personne ne connaît la vraie réponse : aucune liste ne dit quels navires avaient quelque chose à cacher. On compare
donc à un monde où le lien n'existe pas. On mélange l'étiquette « sans AIS » entre les navires d'une même taille, dans
une même case de 2°, le même jour. Les lieux, les câbles et le nombre de navires sans AIS ne changent pas.
Les dossiers qui apparaissent encore sont forcément dus au hasard.
"""

import argparse
import json

import numpy as np

from panoptes import config
from panoptes.fusion_habitudes import lire, lire_cables, voisin_sans_ais
from panoptes.fusion_score import Mois, Regles, dossiers, lire_regles, noter, ranger, regarder_autour

SEUILS = (4, 6, 8, 10, 12)
TIRAGES = 200


def melanger(sans_ais: np.ndarray, groupes: np.ndarray, hasard: np.random.Generator) -> np.ndarray:
    """Redistribue les étiquettes à l'intérieur de chaque groupe : chaque groupe en garde le même nombre."""
    melange = np.empty_like(sans_ais)
    melange[np.argsort(groupes, kind="stable")] = sans_ais[np.lexsort((hasard.random(len(groupes)), groupes))]
    return melange


def groupes_de_melange(lon, lat, longueurs, r: Regles) -> np.ndarray:
    cles = np.column_stack([np.floor(lon / r.melange_degres), np.floor(lat / r.melange_degres), np.digitize(longueurs, r.tailles_m)])
    return np.unique(cles, axis=0, return_inverse=True)[1].ravel()


def essayer_un_jour(m: Mois, jour: int, r: Regles, tirages: int) -> dict:
    ici = np.flatnonzero(m.navires.jour == jour)
    n, cable_km = m.navires.choisir(ici), m.cable_km[ici]
    du_jour = np.isin(m.couples[:, 0], ici)
    couples, ecarts = np.searchsorted(ici, m.couples[du_jour]), m.ecarts[du_jour]
    o = regarder_autour(m, jour, m.lieux[ici], n.longueur_m, cable_km, r)
    groupes = groupes_de_melange(n.lon, n.lat, n.longueur_m, r)

    def compter(sans_ais) -> tuple[list[int], np.ndarray]:
        voisin_km = voisin_sans_ais(couples, ecarts, sans_ais)[0]
        points, jugeable = noter(o, cable_km, voisin_km, r)
        cable_seul, voisin_seul = points * [1, 1, 0], points * [1, 0, 1]
        ligne = [dossiers(points, jugeable, sans_ais, s).sum() for s in SEUILS]
        ligne += [dossiers(p, jugeable, sans_ais, r.seuil).sum() for p in (cable_seul, voisin_seul)]
        # La règle simple : une distance fixe, la même partout.
        ligne.append((sans_ais & jugeable & ((cable_km <= r.cable_km) | (voisin_km <= r.voisin_km))).sum())
        return ligne, points

    en_place = np.bincount(groupes, n.sans_ais) == np.bincount(groupes)  # groupes où tous sont déjà sans AIS
    vrais, points = compter(n.sans_ais)
    hasard = np.random.default_rng(jour)
    tires = [compter(melanger(n.sans_ais, groupes, hasard))[0] for _ in range(tirages)]
    # Et si un navire connu, tout près d'un câble, coupait son AIS : aurait-il un dossier ?
    pres = ~n.sans_ais & (cable_km <= r.cable_km) & (o.meme_taille >= r.ordinaires_min)
    trouves = pres & (points.sum(axis=1) >= r.seuil)
    return {
        "jour": jour,
        "navires": len(ici),
        "sans_ais": int(n.sans_ais.sum()),
        "melangeables": int((n.sans_ais & ~en_place[groupes]).sum()),
        "pas_jugeables": int((n.sans_ais & (o.meme_taille < r.ordinaires_min)).sum()),
        "vrais": [int(x) for x in vrais],
        "tires": np.array(tires, int).tolist(),
        "caches": int(pres.sum()),
        "caches_trouves": int(trouves.sum()),
    }


def resumer(jours: list[dict], r: Regles) -> dict:
    """Le total de tous les jours, comparé à chaque tirage au hasard de tous les jours."""
    vrais = np.sum([j["vrais"] for j in jours], axis=0)
    tires = np.sum([j["tires"] for j in jours], axis=0)
    noms = [f"score_{s}" for s in SEUILS] + ["cable", "voisin", "regle_simple"]
    lignes = {}
    for k, nom in enumerate(noms):
        moyenne = tires[:, k].mean()
        lignes[nom] = {
            "dossiers": int(vrais[k]),
            "au_hasard": round(float(moyenne), 1),
            "au_hasard_min_max": np.percentile(tires[:, k], [2.5, 97.5]).round().astype(int).tolist(),
            "part_due_au_hasard": round(float(min(moyenne / vrais[k], 1)), 3) if vrais[k] else None,
            "tirages_aussi_hauts": int((tires[:, k] >= vrais[k]).sum()),
        }
    return {
        "jours": [j["jour"] for j in jours],
        "seuil": r.seuil,
        "tirages": len(tires),
        "navires": sum(j["navires"] for j in jours),
        "sans_ais": sum(j["sans_ais"] for j in jours),
        "part_melangeable": round(sum(j["melangeables"] for j in jours) / sum(j["sans_ais"] for j in jours), 3),
        "pas_jugeables": sum(j["pas_jugeables"] for j in jours),
        "mesures": lignes,
        "navires_caches": {k: sum(j[c] for j in jours) for k, c in (("essais", "caches"), ("trouves", "caches_trouves"))},
    }


def valider(quels: str, tirages: int = TIRAGES) -> dict:
    reglage, r = config.lire_reglage("fusion"), lire_regles()
    sortie = config.DONNEES / "propre" / "fusion" / f"essais_{quels}.json"
    if quels == "verification" and sortie.exists():
        raise SystemExit(f"La vérification ne se fait qu'une fois : le résultat est déjà dans {sortie}.")
    m = ranger(lire(reglage["jours"]["mois"]), lire_cables(r.cable_segment_max_km), r)
    bilan = resumer([essayer_un_jour(m, j, r, tirages) for j in reglage["jours"][quels]], r)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(json.dumps(bilan, indent=1, ensure_ascii=False), "utf-8")
    return bilan


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Mesure les dossiers dus au hasard")
    lecteur.add_argument("quels", choices=("reglage", "verification"))
    print(json.dumps(valider(lecteur.parse_args().quels), indent=1, ensure_ascii=False))
