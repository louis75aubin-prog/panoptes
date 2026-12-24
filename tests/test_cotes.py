import numpy as np
import pytest
import shapely

from panoptes import cotes

CADRE = shapely.box(0, 0, 10, 10)
ILE = np.array([(4, 4), (6, 4), (6, 6), (4, 6), (4, 4)], float)  # la terre est à gauche du trait


def test_une_ile_est_retiree_de_la_mer():
    eau = cotes.separer([ILE], CADRE)
    assert eau.area == pytest.approx(96)
    assert not eau.contains(shapely.Point(5, 5))


def test_le_sens_du_trait_decide_ou_est_l_eau():
    assert cotes.separer([ILE[::-1]], CADRE).area == pytest.approx(4)


def test_une_cote_qui_sort_du_cadre():
    cote = np.array([(3, -5), (3, 15)], float)  # vers le nord : terre à l'ouest, mer à l'est
    eau = cotes.separer([cote], CADRE)
    assert eau.area == pytest.approx(70)
    assert eau.contains(shapely.Point(8, 5))


def test_metres_et_degres_aller_retour():
    point = shapely.Point(12, 55)
    retour = cotes.en_degres(cotes.en_metres(point, 55), 55)
    assert retour.distance(point) < 1e-9
    un_degre = cotes.en_metres(shapely.Point(1, 0), 60)
    assert un_degre.x == pytest.approx(cotes.METRES_PAR_DEGRE / 2)
