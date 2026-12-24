"""Relit le détail du test de Los Angeles et de celui du Danemark : quel doute sur les résultats, et pourquoi cet écart ?

    python -m panoptes.amerique_doute     environ 2 min

Ce n'est pas un nouveau test : les mêmes essais sont rejoués avec le même hasard. Si les totaux ne sont pas exactement
ceux déjà enregistrés, le programme s'arrête.
"""

import json
from datetime import date

import numpy as np
import rasterio

from panoptes import ais_nettoyer, amerique, config, cotes, enquete_valider
from panoptes.enquete_comparer import Reglages
from panoptes.radar_associer import associer, limites, navires_visibles, pixels
from panoptes.radar_geometrie import lire_geometrie, lire_prise_de_vue
from panoptes.radar_telecharger import dossier_brut, fichier_ais

TIRAGES = 5000


def rejouer(images: list[str]) -> list[dict]:
    """Les mêmes essais que enquete_valider.executer, mais un par un."""
    hasard, essais = np.random.default_rng(2026), []
    for jour, zone in (i.split(":") for i in images):
        for scene, essai, groupes in enquete_valider.essayer(date.fromisoformat(jour), [zone], hasard):
            limite = enquete_valider.LIMITE_LIGNE_DROITE_KM[int(essai.recherche.heures[0])]
            essais += [{**x, "navire": f"{zone} {x['navire']}"} for x in enquete_valider.reponses(scene, essai, Reglages(), limite, groupes)]
    return essais


def doute(essais: list[dict], tirages: int = TIRAGES) -> dict:
    """On retire des navires au sort, des milliers de fois. Les essais d'un même navire se ressemblent : ils restent ensemble."""
    moteur = np.array([x["juste"] for x in essais], float)
    droite = np.array([x["droite_juste"] for x in essais], float)
    _, numeros = np.unique([x["navire"] for x in essais], return_inverse=True)
    poids = np.random.default_rng(1).multinomial(numeros.max() + 1, np.full(numeros.max() + 1, 1 / (numeros.max() + 1)), tirages)[:, numeros]
    parts = [(poids @ r) / poids.sum(1) for r in (moteur, droite)]
    mesures = {"moteur": (moteur.mean(), parts[0]), "ligne_droite": (droite.mean(), parts[1]), "avance": ((moteur - droite).mean(), parts[0] - parts[1])}
    return {
        **{
            nom: {"part": round(float(part), 3), **dict(zip(("bas", "haut"), np.percentile(tires, [2.5, 97.5]).round(3).tolist()))}
            for nom, (part, tires) in mesures.items()
        },
        "candidats": int(np.median([x["candidats"] for x in essais])),
        "confiance": round(float(np.mean([x["p_reponse"] for x in essais])), 3),
    }


def verifier(essais: list[dict], bilan: dict) -> None:
    for methode, cle in (("moteur", "juste"), ("ligne_droite", "droite_juste")):
        attendu = sum(d[methode]["justes"] for d in bilan["par_duree"].values())
        if (sum(x[cle] for x in essais), len(essais)) != (attendu, bilan["essais"]):
            raise SystemExit(f"{bilan['images']} : je ne retrouve pas les résultats enregistrés.")


def navires_rates(jour: date, zone: str) -> dict:
    """Qui le radar a-t-il raté ? La plaisance, peu présente au Danemark en novembre, compte à part."""
    brut = dossier_brut(jour, zone)
    geo = lire_geometrie(brut / "vv.tif")
    vue = lire_prise_de_vue(brut / "geometrie.xml", config.lire_fichier_zone(zone)["radar"]["hauteur_mer_m"])
    messages = ais_nettoyer.charger(fichier_ais(jour), config.lire_zone(zone), jour)
    navires = ais_nettoyer.navires_a_l_heure_de_l_image(messages, geo, vue)
    points = json.loads((config.DONNEES / "propre" / "radar" / jour.isoformat() / zone / "detections.json").read_text("utf-8"))["detections"]
    with rasterio.open(brut / "vv.tif") as image:
        visibles = [n for n in navires_visibles(navires, image.read(1), cotes.mer(zone)) if not n["incertitude_m"]]
    vus = set(associer(pixels(points), pixels(visibles, "ligne_radar", "colonne_radar"), limites(visibles)).values())
    bilan = {}
    for nom, choix in (("plaisance", True), ("autres", False)):
        groupe = [j for j, n in enumerate(visibles) if (n["type"] == "plaisance") == choix]
        bilan[nom] = {"navires": len(groupe), "rates": sum(j not in vus for j in groupe)}
    return bilan


def executer() -> dict:
    lieux = {}
    for nom, installer in (("danemark", lambda: None), ("ailleurs", amerique.s_installer)):  # le Danemark d'abord : s_installer change de dossier
        installer()
        bilan = json.loads((config.DONNEES / "propre" / "enquetes" / "essais.json").read_text("utf-8"))
        essais = rejouer(bilan["images"])
        verifier(essais, bilan)
        rates = [navires_rates(date.fromisoformat(j), z) for j, z in (i.split(":") for i in bilan["images"])]
        somme = {g: {n: sum(r[g][n] for r in rates) for n in ("navires", "rates")} for g in ("plaisance", "autres")}
        lieux[nom] = {**doute(essais), "radar": somme}
    return lieux


if __name__ == "__main__":
    lieux = executer()
    chemin = amerique.DOSSIER / "propre" / "enquetes" / "doute.json"
    chemin.write_text(json.dumps(lieux, indent=2, ensure_ascii=False), "utf-8")
    print(json.dumps(lieux, indent=2, ensure_ascii=False))
