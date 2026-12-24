"""Le moteur retrouve-t-il des navires dont on connaît la réponse ?

    python -m panoptes.enquete_valider 2026-11-20:baltique 2026-11-29:kattegat_nord

On coupe l'AIS d'un navire sur trois, 1, 3 ou 6 heures avant l'image. Le moteur doit retrouver chacun
parmi les points brillants, ou dire « aucun ». On recommence avec les deux autres tiers : chaque
navire est donc caché exactement une fois par durée. Puis on compare à la méthode en ligne droite.
"""

import argparse
import json
from dataclasses import dataclass, replace
from datetime import date

import numpy as np

from panoptes import config, traces
from panoptes.ais_nettoyer import ECART_MAX_S
from panoptes.enquete_comparer import Reglages, dans_l_image, ligne_droite
from panoptes.enquete_scene import PRESENCE_MIN, SANS_AIS, VITESSE_MIN_NOEUDS, Recherche, Scene, chercher, comparer
from panoptes.enquete_simuler import (
    TROU_MAX_S,
    Etats,
    etats_a,
    lire_exemples,
    lire_terre,
    ouvrir_les_passages,
    vers_degres,
)
from panoptes.radar_associer import associer, limites, pixels

DUREES_H = (1, 3, 6)
TIERS = 3
SUR = 0.8  # le moteur ne répond qu'à partir de 80 %
# Au-delà, la méthode simple répond « aucun ». Réglé au mieux pour elle, sur la même journée que le moteur.
LIMITE_LIGNE_DROITE_KM = {1: 8, 3: 12, 6: 10}
AILLEURS = -1  # la bonne réponse est « aucun » : navire hors de l'image, raté par le radar, ou jeté par le tri


@dataclass(frozen=True)
class Essai:
    """Tous les navires qu'on peut cacher à une durée donnée, et le vrai point brillant de chacun."""

    recherche: Recherche
    navires: np.ndarray
    verites: np.ndarray  # numéro du point brillant, ou AILLEURS
    oublies: int  # navires bien présents, mais que le moteur n'aurait pas cherchés ici (moins de 5 % de chances)


def un_etat(t: traces.Traces, navires, instant: float, trou_max: float, apres_s: float) -> tuple[Etats, np.ndarray]:
    etats, fiables = zip(*(etats_a(t, n, [instant], trou_max, apres_s) for n in navires))
    coller = {n: np.concatenate([getattr(e, n) for e in etats]) for n in ("x", "y", "vx", "vy")}
    return Etats(**coller), np.concatenate(fiables)


def points_des_navires(scene: Scene, t: traces.Traces) -> tuple[dict[int, int], np.ndarray]:
    """Avec l'AIS complet : quel point brillant est quel navire ? Et de quels navires connaît-on la position ?"""
    tous = np.arange(len(t.types))
    etats, connus = un_etat(t, tous, scene.instant, ECART_MAX_S, 60)
    lat, lon = vers_degres(etats.x, etats.y)
    n = np.flatnonzero(connus)
    lignes, colonnes = dans_l_image(etats.choisir(n), lat[n], lon[n], scene.geo, scene.vue)
    vus = scene.regarde(lat[n], lon[n], lignes, colonnes)
    fiches = [{"longueur_m": float(l)} for l in t.longueurs[n[vus]]]
    couples = associer(pixels(scene.points), np.column_stack([lignes[vus], colonnes[vus]]), limites(fiches))
    return {int(n[vus][j]): i for i, j in couples.items()}, connus


def preparer(scene: Scene, t: traces.Traces, heures: float, exemples, terre, hasard) -> Essai:
    couples, connus = points_des_navires(scene, t)
    navires = np.flatnonzero(connus)
    departs, fiables = un_etat(t, navires, scene.instant - heures * 3600, TROU_MAX_S, 0)
    en_route = fiables & (np.hypot(departs.vx, departs.vy) >= VITESSE_MIN_NOEUDS * 1.852)
    navires, departs = navires[en_route], departs.choisir(en_route)
    lat, lon = vers_degres(departs.x, departs.y)
    r = chercher(scene, departs, np.full(len(navires), heures), t.longueurs[navires], exemples, terre, hasard)
    garder = r.presence >= PRESENCE_MIN
    gardables = {i for i, p in enumerate(scene.points) if p.get("sans_son_ais") == "non_identifie"}
    verites = np.array([couples[n] if couples.get(n) in gardables else AILLEURS for n in navires], int)
    return Essai(r.choisir(garder), navires[garder], verites[garder], int((verites[~garder] != AILLEURS).sum()))


def reponses(scene: Scene, essai: Essai, reglages: Reglages, limite_km: float, groupes: np.ndarray) -> list[dict]:
    """Une réponse par navire caché, pour le moteur et pour la ligne droite."""
    inconnus = [i for i, p in enumerate(scene.points) if p["statut"] in SANS_AIS]
    resultats = []
    for g in range(TIERS):
        caches = np.flatnonzero(groupes == g)
        if not len(caches):
            continue
        candidats = inconnus + sorted(int(v) for v in essai.verites[caches] if v != AILLEURS)
        points = [scene.points[i] for i in candidats]
        r = essai.recherche.choisir(caches)
        probabilites = comparer(r, points, reglages)
        points_l, points_c = pixels(points).T
        suite_lat, suite_lon = vers_degres(r.departs.x + r.departs.vx / 10, r.departs.y + r.departs.vy / 10)
        suite_l, suite_c = scene.geo.vers_image(suite_lon, suite_lat)
        for rang, k in enumerate(caches):
            verite = len(candidats) if essai.verites[k] == AILLEURS else candidats.index(essai.verites[k])
            v_l, v_c = (suite_l[rang] - r.departs_l[rang]) * 10, (suite_c[rang] - r.departs_c[rang]) * 10
            droite = ligne_droite(r.departs_l[rang], r.departs_c[rang], v_l, v_c, r.heures[rang], points_l, points_c, limite_km)
            resultats.append(
                {
                    "navire": int(essai.navires[k]),
                    "rang": int(k),
                    "heures": float(r.heures[rang]),
                    "presente": essai.verites[k] != AILLEURS,
                    "p_verite": float(probabilites[rang, verite]),
                    "p_reponse": float(probabilites[rang].max()),
                    "juste": int(probabilites[rang].argmax()) == verite,
                    "repond_aucun": int(probabilites[rang].argmax()) == len(candidats),
                    "droite_juste": (droite if droite >= 0 else len(candidats)) == verite,
                    "candidats": len(candidats),
                }
            )
    return resultats


# --- Mesurer ---

TRANCHES = (0, 0.5, 0.7, 0.9, 1.0001)  # la troisième contient les réponses « à 80 % »


def part(justes: int, total: int) -> dict:
    return {"justes": int(justes), "reponses": int(total)}


def mesurer(resultats: list[dict]) -> dict:
    """Le bilan : bonnes réponses, face à la ligne droite, et justesse des pourcentages."""
    r = {n: np.array([x[n] for x in resultats]) for n in resultats[0]}
    par_duree = {}
    for h in np.unique(r["heures"]):
        ici, presents = r["heures"] == h, (r["heures"] == h) & r["presente"]
        par_duree[f"{h:g} h"] = {
            "navires": int(ici.sum()),
            "presents": int(presents.sum()),
            "moteur": part(r["juste"][ici].sum(), ici.sum()),
            "ligne_droite": part(r["droite_juste"][ici].sum(), ici.sum()),
            "moteur_si_present": part(r["juste"][presents].sum(), presents.sum()),
            "ligne_droite_si_present": part(r["droite_juste"][presents].sum(), presents.sum()),
            "moteur_a_80": part((r["juste"] & (r["p_reponse"] >= SUR))[ici].sum(), (ici & (r["p_reponse"] >= SUR)).sum()),
        }
    tranches = []
    for bas, haut in zip(TRANCHES[:-1], TRANCHES[1:]):
        ici = (r["p_reponse"] >= bas) & (r["p_reponse"] < haut)
        annonce = round(float(r["p_reponse"][ici].mean()), 3) if ici.any() else None
        tranches.append({"de": bas, "a": min(haut, 1), "annonce": annonce, **part(r["juste"][ici].sum(), ici.sum())})
    sur, point = r["p_reponse"] >= SUR, ~r["repond_aucun"]
    return {
        "essais": len(resultats),
        "par_duree": par_duree,
        "tranches": tranches,
        "sur_a_80": part(r["juste"][sur].sum(), sur.sum()),
        "designe_un_point": part(r["juste"][sur & point].sum(), (sur & point).sum()),
        "dit_aucun": part(r["juste"][sur & ~point].sum(), (sur & ~point).sum()),
    }


def essayer(jour: date, zones: list[str], hasard: np.random.Generator) -> list[tuple[Scene, Essai, np.ndarray]]:
    """Prépare tous les essais d'une journée : c'est la partie longue. Les groupes sont tirés au sort."""
    t = traces.lire(jour)
    exemples = lire_exemples(jour)
    terre = ouvrir_les_passages(lire_terre(), exemples)
    prets = []
    for zone in zones:
        scene = Scene.lire(jour, zone)
        for h in DUREES_H:
            essai = preparer(scene, t, h, exemples, terre, hasard)
            prets.append((scene, essai, hasard.permutation(len(essai.navires)) % TIERS))
    return prets


def retirer_le_bon_point(scene: Scene, essai: Essai, reglages: Reglages, groupes: np.ndarray, hasard) -> list[dict]:
    """Un navire sur deux perd son vrai point : le moteur en accuse-t-il un autre à la place ?"""
    retires = (essai.verites != AILLEURS) & (hasard.random(len(essai.verites)) < 0.5)
    sans = replace(essai, verites=np.where(retires, AILLEURS, essai.verites))
    return [x for x in reponses(scene, sans, reglages, 0, groupes) if retires[x["rang"]]]


def executer(jours_et_zones: list[tuple[date, str]], reglages: Reglages) -> dict:
    hasard = np.random.default_rng(2026)
    resultats, pieges, differents, reguliers, oublies = [], [], set(), [], 0
    for jour, zone in jours_et_zones:
        types = traces.lire(jour).types
        for scene, essai, groupes in essayer(jour, [zone], hasard):
            limite = LIMITE_LIGNE_DROITE_KM[int(essai.recherche.heures[0])]
            nouveaux = reponses(scene, essai, reglages, limite, groupes)
            resultats += nouveaux
            reguliers += [types[x["navire"]] == "passagers" for x in nouveaux]
            differents |= {(zone, x["navire"]) for x in nouveaux}
            pieges += retirer_le_bon_point(scene, essai, reglages, groupes, np.random.default_rng(len(pieges)))
            oublies += essai.oublies
    trompes = sum(x["p_reponse"] >= SUR and not x["repond_aucun"] for x in pieges)
    return {
        "navires_differents": len(differents),
        "presents_non_cherches": oublies,
        **mesurer(resultats),
        "bon_point_retire": {"accuse_un_autre_point": trompes, "essais": len(pieges)},
        "sans_les_navires_a_passagers": mesurer([x for x, r in zip(resultats, reguliers) if not r]),
    }


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Cache des navires connus et mesure si le moteur les retrouve")
    lecteur.add_argument("images", nargs="+", help="jour:zone, par exemple 2026-11-29:kattegat_nord")
    options = lecteur.parse_args()
    images = [(date.fromisoformat(j), z) for j, z in (i.split(":") for i in options.images)]
    bilan = executer(images, Reglages())
    sortie = config.DONNEES / "propre" / "enquetes" / "essais.json"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(json.dumps({"images": options.images, **bilan}, indent=2, ensure_ascii=False), "utf-8")
    print(json.dumps(bilan, indent=2, ensure_ascii=False))
