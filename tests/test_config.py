from datetime import date, datetime, timezone

import pytest

from panoptes import config


def test_la_zone_se_lit():
    zone = config.lire_zone("europe_moyen_orient")
    assert (zone.lat_min, zone.lat_max, zone.lon_min, zone.lon_max) == (10, 72, -25, 65)


def test_une_zone_a_l_envers_est_refusee():
    with pytest.raises(ValueError):
        config.Zone("test", lat_min=60, lat_max=50, lon_min=0, lon_max=10)


@pytest.mark.parametrize("nom", ["leger", "complet"])
def test_les_reglages_se_lisent(nom):
    reglage = config.lire_reglage(nom)
    assert reglage["avions_pas_secondes"] > 0
    assert reglage["telechargements_en_parallele"] > 0


def test_decalage_de_24_heures():
    jour = date(2026, 12, 10)  # finit le 11 à minuit, donc autorisé le 12 à minuit
    with pytest.raises(ValueError):
        config.verifier_jour_passe(jour, datetime(2026, 12, 11, 23, 59, tzinfo=timezone.utc))
    config.verifier_jour_passe(jour, datetime(2026, 12, 12, 0, 0, tzinfo=timezone.utc))


def test_plus_de_2_go_demande_un_accord():
    with pytest.raises(SystemExit):
        config.verifier_place(2_000_000_001, accord=False)
