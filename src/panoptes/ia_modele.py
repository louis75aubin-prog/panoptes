"""Le réseau de neurones : il regarde l'image radar et dessine une carte « ici, un navire ».

Pour chaque carré de 20 m, il donne une note entre 0 et 1. Il ne connaît aucune règle : il a
seulement vu des milliers d'exemples, et corrigé ses réglages à chaque erreur.
"""

import numpy as np
import torch
from scipy import ndimage
from torch import nn
from torch.nn import functional as F

from panoptes.ia_morceaux import NAVIRE

PAS = 2  # un point de la carte de sortie couvre 2 × 2 pixels, donc 20 m
RAYON_CIBLE = 1.5  # la bonne réponse est une petite tache ronde, pas un seul point
RAYON_INCERTAIN = 10  # 200 m autour d'un objet incertain : aucune leçon à en tirer
VOISINAGE = 9  # deux sommets à moins de 80 m l'un de l'autre sont le même navire
NOTE_MIN = 0.05


def appareil() -> torch.device:
    """La puce graphique du Mac si elle existe : elle calcule beaucoup plus vite."""
    return torch.device("mps" if torch.backends.mps.is_available() else "cpu")


def preparer(image: np.ndarray, mer: np.ndarray) -> np.ndarray:
    """L'éclat compté par rapport à la mer du morceau : 0 = comme la mer, 1 = deux fois plus brillant.

    Sans cela, le réseau confondrait une mer agitée (claire partout) avec des navires.
    """
    propre = np.zeros(image.shape, np.float32)
    if mer.any():
        for k, valeurs in enumerate(image):
            logs = np.log2(np.maximum(valeurs, 1).astype(np.float32))
            propre[k] = np.where(mer, np.clip(logs - np.median(logs[mer]), -3, 8), 0)
    return propre


def bloc(entrees: int, sorties: int) -> nn.Sequential:
    """Deux couches de petits filtres de 3 × 3 pixels."""
    couches = []
    for n in (entrees, sorties):
        couches += [nn.Conv2d(n, sorties, 3, padding=1, bias=False), nn.BatchNorm2d(sorties), nn.ReLU(inplace=True)]
    return nn.Sequential(*couches)


class Reseau(nn.Module):
    """Un petit U-Net : il descend pour voir large (800 m), puis remonte pour être précis (20 m)."""

    def __init__(self, filtres: int = 12):
        super().__init__()
        f = filtres
        self.niveau1, self.niveau2 = bloc(2, f), bloc(f, 2 * f)
        self.niveau3, self.niveau4 = bloc(2 * f, 4 * f), bloc(4 * f, 8 * f)
        self.remonte3, self.remonte2 = bloc(12 * f, 4 * f), bloc(6 * f, 2 * f)
        self.sortie = nn.Conv2d(2 * f, 1, 1)
        nn.init.constant_(self.sortie.bias, -4.6)  # au départ, il répond « 1 % de chances » partout

    def forward(self, x):
        n2 = self.niveau2(F.max_pool2d(self.niveau1(x), 2))
        n3 = self.niveau3(F.max_pool2d(n2, 2))
        n4 = self.niveau4(F.max_pool2d(n3, 2))
        h3 = self.remonte3(torch.cat([n3, F.interpolate(n4, scale_factor=2.0)], 1))
        h2 = self.remonte2(torch.cat([n2, F.interpolate(h3, scale_factor=2.0)], 1))
        return self.sortie(h2)[:, 0]


def dessiner_cible(objets: np.ndarray, cote: int, ignores: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """La carte que le réseau devrait dessiner, et les endroits où sa réponse ne compte pas.

    objets : positions en pixels dans ce carré. ignores : vrai pour ceux dont on n'est pas sûr.
    """
    n = cote // PAS
    y, x = np.mgrid[:n, :n]
    cible, compte = np.zeros((n, n), np.float32), np.ones((n, n), np.float32)
    for o, ignore in zip(objets, ignores):
        i, j = int(o["ligne"] // PAS), int(o["colonne"] // PAS)
        distance2 = (y - i) ** 2 + (x - j) ** 2
        if ignore:
            compte[distance2 <= RAYON_INCERTAIN**2] = 0
        elif o["genre"] == NAVIRE:
            cible = np.maximum(cible, np.exp(-distance2 / (2 * RAYON_CIBLE**2)).astype(np.float32))
    return cible, np.where(cible > 0.1, 1, compte).astype(np.float32)


def erreur(sortie: torch.Tensor, cible: torch.Tensor, compte: torch.Tensor) -> torch.Tensor:
    """Mesure à quel point la carte est fausse (« focal loss »).

    Il y a des milliers de points de mer pour un navire. Cette formule réduit le poids des points
    faciles : sinon, répondre « jamais de navire » partout donnerait déjà une très bonne note.
    """
    note = torch.sigmoid(sortie)
    centre = cible > 0.999
    rate = -((1 - note) ** 2) * F.logsigmoid(sortie)
    fausse = -((1 - cible) ** 4) * note**2 * F.logsigmoid(-sortie)
    return (torch.where(centre, rate, fausse) * compte).sum() / centre.sum().clamp(min=1)


def lire_la_carte(notes: np.ndarray, note_min: float = NOTE_MIN) -> np.ndarray:
    """Les sommets de la carte : ligne et colonne en pixels de l'image, puis la note."""
    sommets = (notes == ndimage.maximum_filter(notes, VOISINAGE)) & (notes >= note_min)
    lignes, colonnes = np.nonzero(sommets)
    milieu = (PAS - 1) / 2
    return np.column_stack([lignes * PAS + milieu, colonnes * PAS + milieu, notes[lignes, colonnes]]).astype(float)


@torch.no_grad()
def chercher(reseau: Reseau, image: np.ndarray, mer: np.ndarray) -> np.ndarray:
    """Tous les navires possibles d'un morceau, avec leur note."""
    entree = torch.from_numpy(preparer(image, mer))[None].to(next(reseau.parameters()).device)
    notes = torch.sigmoid(reseau(entree))[0].cpu().numpy()
    return lire_la_carte(np.where(mer[::PAS, ::PAS], notes, 0))
