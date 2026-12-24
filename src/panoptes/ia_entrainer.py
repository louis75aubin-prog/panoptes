"""Entraîne le réseau de neurones sur les morceaux d'entraînement, et eux seuls.

    python -m panoptes.ia_entrainer --jeu danemark
    python -m panoptes.ia_entrainer --jeu xview3
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch

from panoptes import config, ia_modele, ia_morceaux
from panoptes.ia_morceaux import COTE, INCERTAIN, NAVIRE

CARRE = 128  # le réseau apprend sur des carrés de 1,3 km
LOT = 32  # il regarde 32 carrés avant chaque correction
PART_NAVIRES, PART_PIEGES = 0.45, 0.25  # le reste est pris au hasard en mer
PIEGES_PAR_MORCEAU = 20
VISIBLE_MIN = 1.5  # presque 3 fois plus brillant que la mer
VITESSE = 2e-3  # la taille des corrections


def chemin_du_reseau(jeu: str) -> Path:
    return config.DONNEES / "propre" / "ia" / jeu / "reseau.pt"


def en_octets(propre: np.ndarray) -> np.ndarray:
    """L'éclat va de -3 à 8 : on le range sur 256 niveaux, pour tenir dans 8 Go de mémoire."""
    return np.rint((propre + 3) * 255 / 11).astype(np.uint8)


def depuis_octets(octets: np.ndarray) -> np.ndarray:
    return octets.astype(np.float32) * 11 / 255 - 3


def eclat_autour(propre: np.ndarray, ligne: float, colonne: float, rayon: int = 15) -> float:
    i, j = int(ligne), int(colonne)
    return float(propre.mean(0)[max(i - rayon, 0) : i + rayon + 1, max(j - rayon, 0) : j + rayon + 1].max())


def trouver_les_pieges(propre: np.ndarray, objets: np.ndarray) -> np.ndarray:
    """Les points les plus brillants qui ne sont pas des navires : ce sont eux, les exemples utiles."""
    pave = 32
    n = COTE // pave
    paves = propre.mean(0).reshape(n, pave, n, pave).transpose(0, 2, 1, 3).reshape(n * n, -1)
    meilleurs = np.argsort(paves.max(1))[::-1][: 2 * PIEGES_PAR_MORCEAU]
    dedans = paves[meilleurs].argmax(1)
    places = np.column_stack([meilleurs // n * pave + dedans // pave, meilleurs % n * pave + dedans % pave])
    connus = objets[objets["genre"] != ia_morceaux.FIXE]
    if len(connus):
        ecarts = np.hypot(places[:, None, 0] - connus["ligne"], places[:, None, 1] - connus["colonne"])
        places = places[ecarts.min(1) > 20]
    return places[:PIEGES_PAR_MORCEAU]


class Exemples:
    """Tous les morceaux d'entraînement en mémoire, et le tirage au sort des carrés à montrer."""

    def __init__(self, chemins: list[Path], graine: int):
        self.hasard = np.random.default_rng(graine)
        self.images = np.zeros((len(chemins), 2, COTE, COTE), np.uint8)
        self.objets, self.ignores, navires, pieges = [], [], [], []
        for k, chemin in enumerate(chemins):
            m = ia_morceaux.lire(chemin)
            propre = ia_modele.preparer(m.image, m.mer)
            self.images[k] = en_octets(propre)
            # Un navire de l'AIS invisible sur l'image n'apprend rien : on l'ignore ici. À l'examen, il compte.
            vu = np.array([eclat_autour(propre, o["ligne"], o["colonne"]) >= VISIBLE_MIN for o in m.objets], bool)
            ignore = (m.objets["genre"] == INCERTAIN) | ((m.objets["genre"] == NAVIRE) & ~vu)
            self.objets.append(m.objets)
            self.ignores.append(ignore)
            navires += [(k, o["ligne"], o["colonne"]) for o in m.objets[(m.objets["genre"] == NAVIRE) & ~ignore]]
            pieges += [(k, *place) for place in trouver_les_pieges(propre, m.objets)]
        self.navires, self.pieges = np.array(navires, float), np.array(pieges, float)

    def tirer_un_carre(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        de = self.hasard.random()
        if de < PART_NAVIRES + PART_PIEGES:
            liste = self.navires if de < PART_NAVIRES else self.pieges
            k, *lieu = liste[self.hasard.integers(len(liste))]
            coin = np.array(lieu) - self.hasard.integers(16, CARRE - 16, 2)  # jamais toujours au milieu
        else:
            k, coin = self.hasard.integers(len(self.images)), self.hasard.integers(0, COTE - CARRE, 2)
        k, (i, j) = int(k), np.clip(coin, 0, COTE - CARRE).astype(int)
        objets = self.objets[k].copy()
        objets["ligne"] -= i
        objets["colonne"] -= j
        proches = (np.minimum(objets["ligne"], objets["colonne"]) > -CARRE) & (
            np.maximum(objets["ligne"], objets["colonne"]) < 2 * CARRE
        )
        cible, compte = ia_modele.dessiner_cible(objets[proches], CARRE, self.ignores[k][proches])
        image = self.images[k, :, i : i + CARRE, j : j + CARRE]
        # Retourner l'image crée de nouveaux exemples : un navire reste un navire.
        for axe in (0, 1):
            if self.hasard.random() < 0.5:
                image, cible, compte = np.flip(image, axe + 1), np.flip(cible, axe), np.flip(compte, axe)
        return image, cible, compte

    def tirer_un_lot(self, taille: int = LOT) -> tuple[torch.Tensor, ...]:
        images, cibles, comptes = zip(*(self.tirer_un_carre() for _ in range(taille)))
        return (
            torch.from_numpy(depuis_octets(np.stack(images))),
            torch.from_numpy(np.stack(cibles)),
            torch.from_numpy(np.stack(comptes)),
        )


def entrainer(exemples: Exemples, filtres: int, pas: int, graine: int, dire=print) -> tuple[ia_modele.Reseau, list]:
    torch.manual_seed(graine)
    ou = ia_modele.appareil()
    reseau = ia_modele.Reseau(filtres).to(ou).train()
    correcteur = torch.optim.AdamW(reseau.parameters(), lr=VITESSE, weight_decay=1e-2)
    # D'abord de petits pas, puis des grands, puis de plus en plus petits pour finir proprement.
    rythme = torch.optim.lr_scheduler.OneCycleLR(correcteur, max_lr=VITESSE, total_steps=pas)
    courbe, somme, debut = [], torch.zeros((), device=ou), time.monotonic()
    for n in range(1, pas + 1):
        images, cibles, comptes = (t.to(ou) for t in exemples.tirer_un_lot())
        perte = ia_modele.erreur(reseau(images), cibles, comptes)
        correcteur.zero_grad(set_to_none=True)
        perte.backward()
        torch.nn.utils.clip_grad_norm_(reseau.parameters(), 5.0)
        correcteur.step()
        rythme.step()
        somme += perte.detach()
        if n % max(pas // 10, 1) == 0:
            courbe.append(round(float(somme) / max(pas // 10, 1), 3))
            somme.zero_()
            dire(f"  {n:5}/{pas}  erreur {courbe[-1]:6.3f}  {time.monotonic() - debut:4.0f} s", flush=True)
    return reseau.eval(), courbe


def executer(jeu: str, reglage_nom: str) -> Path:
    reglage, regles = config.lire_reglage(reglage_nom), config.lire_reglage("ia")
    graine = regles["match"]["graine"]
    exemples = Exemples(ia_morceaux.lister(jeu, "entrainement"), graine)
    print(f"{len(exemples.images)} morceaux, {len(exemples.navires)} navires visibles, {len(exemples.pieges)} pièges")
    reseau, courbe = entrainer(exemples, reglage["ia_filtres"], reglage["ia_pas"], graine)
    chemin = chemin_du_reseau(jeu)
    torch.save(reseau.state_dict(), chemin)
    fiche = {
        "jeu": jeu,
        "filtres": reglage["ia_filtres"],
        "nombres_appris": sum(p.numel() for p in reseau.parameters()),
        "pas": reglage["ia_pas"],
        "morceaux": len(exemples.images),
        "navires": len(exemples.navires),
        "erreur": courbe,
    }
    chemin.with_suffix(".json").write_text(json.dumps(fiche, indent=2, ensure_ascii=False), "utf-8")
    return chemin


def charger(jeu: str) -> ia_modele.Reseau:
    chemin = chemin_du_reseau(jeu)
    fiche = json.loads(chemin.with_suffix(".json").read_text("utf-8"))
    reseau = ia_modele.Reseau(fiche["filtres"])
    reseau.load_state_dict(torch.load(chemin, map_location="cpu", weights_only=True))
    return reseau.to(ia_modele.appareil()).eval()


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Entraîne le réseau de neurones qui cherche les navires")
    lecteur.add_argument("--jeu", required=True, choices=["danemark", "xview3"])
    lecteur.add_argument("--reglage", default="leger", choices=["leger", "complet"])
    options = lecteur.parse_args()
    print("Terminé :", executer(options.jeu, options.reglage))
