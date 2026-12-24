"""Les petits fichiers fabriqués ici servent seulement à tester le code.
Ils ne sont jamais enregistrés dans data/ ni affichés sur la carte."""

import gzip
import io
import struct
import tarfile
from datetime import date

import numpy as np
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

from panoptes import avions_nettoyer as net
from panoptes import avions_telecharger as tel
from panoptes import config

MINUIT = 1_796_860_800_000  # 10 décembre 2026, 00:00:00 UTC, en millisecondes
ZONE = config.Zone("test", lat_min=50, lat_max=60, lon_min=0, lon_max=20)


def ligne(hex_, lat, lon, alt=1400, vit=4500, genre=0):
    return struct.pack("<Iiihh", hex_ | genre << 27, round(lat * 1e6), round(lon * 1e6), alt, vit)


def marqueur(temps):
    return struct.pack("<IiIhh", net.MARQUEUR, temps >> 32, temps & 0xFFFFFFFF, 10_000, 0)


def info(hex_):
    return struct.pack("<Ii8s", hex_, net.LIGNE_INFO | 1234, b"TEST123 ")


@pytest.fixture
def fichier():
    sommaire = struct.pack("<Iiihh", 2, 0, 0, 0, 0) * 2
    return b"".join(
        [
            sommaire,
            marqueur(MINUIT),
            info(0xABC),
            ligne(0xABC, 55.5, 10.25),
            ligne(0xDEF, 40.0, 10.0),  # hors zone
            marqueur(MINUIT + 10_000),
            ligne(0xABC, 55.6, 10.35, alt=net.AU_SOL, vit=net.VITESSE_INCONNUE, genre=5),
            marqueur(MINUIT + 60_000),
            ligne(0xABC, 55.7, 10.45, alt=net.ALTITUDE_INCONNUE),
        ]
    )


def test_lecture_ignore_sommaire_et_indicatifs(fichier):
    lignes, temps = net.lire_positions(fichier)
    assert len(lignes) == 4
    assert temps.tolist() == [MINUIT, MINUIT, MINUIT + 10_000, MINUIT + 60_000]


def test_mauvais_format_refuse():
    with pytest.raises(ValueError):
        net.lire_positions(bytes(160))


def test_decoupage_de_la_zone(fichier):
    lignes, _ = net.garder_zone(*net.lire_positions(fichier), ZONE)
    assert len(lignes) == 3


def test_un_point_par_minute(fichier):
    lignes, temps = net.alleger(*net.garder_zone(*net.lire_positions(fichier), ZONE), 60)
    assert temps.tolist() == [MINUIT, MINUIT + 60_000]


def test_zone_vide_ne_plante_pas(fichier):
    vide = config.Zone("vide", lat_min=0, lat_max=1, lon_min=0, lon_max=1)
    assert len(net.alleger(*net.garder_zone(*net.lire_positions(fichier), vide), 60)[0]) == 0


def test_unites_et_valeurs_inconnues(fichier):
    lignes, temps = net.garder_zone(*net.lire_positions(fichier), ZONE)
    t = net.en_tableau(lignes, temps).to_pydict()
    assert t["altitude_m"] == [pytest.approx(10668), None, None]  # 1400 x 25 pieds = 10 668 m
    assert t["vitesse_kmh"] == [pytest.approx(833.4), None, pytest.approx(833.4)]  # 450 noeuds
    assert t["au_sol"] == [False, True, False]
    assert t["methode"] == ["adsb", "mlat", "adsb"]


@pytest.mark.parametrize("vit", [-31_000, 32_000])  # négative, puis 5 926 km/h
def test_vitesse_impossible_devient_inconnue(vit):
    lignes, temps = net.lire_positions(marqueur(MINUIT) + ligne(0xABC, 55, 10, vit=vit))
    assert net.en_tableau(lignes, temps)["vitesse_kmh"].to_pylist() == [None]


def test_aucun_identifiant_dans_le_resultat(fichier):
    colonnes = set(net.en_tableau(*net.lire_positions(fichier)).column_names)
    assert colonnes == {"temps", "lat", "lon", "altitude_m", "au_sol", "vitesse_kmh", "methode"}


class FausseArchive:
    """Une petite archive en mémoire, pour tester la recherche sans Internet."""

    def __init__(self, fichiers):
        tampon = io.BytesIO()
        with tarfile.open(fileobj=tampon, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for nom, contenu in fichiers:
                fiche = tarfile.TarInfo(nom)
                fiche.size = len(contenu)
                tar.addfile(fiche, io.BytesIO(contenu))
        self.octets = tampon.getvalue()
        self.taille = len(self.octets)

    def lire(self, debut, taille):
        return self.octets[debut : debut + taille]


POSITIONS = [(f"./heatmap/{i:02d}.bin.ttf", bytes([i]) * 3000) for i in (47, 3, 12)]
TRACES = [(f"./traces/ab/trace_full_{i:06x}.json", b"x" * (i % 7 * 300)) for i in range(500)]
AUTRES = [("./acas/acas.csv.gz", b"y" * 700), ("./README.txt", b"z" * 40)]


@pytest.mark.parametrize(
    "contenu",
    [POSITIONS + TRACES, TRACES + POSITIONS, AUTRES + TRACES + POSITIONS, TRACES + AUTRES + POSITIONS],
    ids=["positions-debut", "positions-fin", "autres-avant", "autres-entre"],
)
def test_positions_trouvees_quel_que_soit_l_ordre(contenu):
    archive = FausseArchive(contenu)
    trouves = tel.lister_positions(archive, sonde=16 * tel.BLOC)
    assert [numero for numero, _, _ in trouves] == ["03", "12", "47"]
    for numero, position, taille in trouves:
        assert archive.lire(position, taille) == bytes([int(numero)]) * 3000


def test_archive_sans_positions_donne_une_erreur():
    with pytest.raises(SystemExit):
        tel.lister_positions(FausseArchive(TRACES), sonde=16 * tel.BLOC)


def test_lecture_a_cheval_sur_deux_parties(monkeypatch):
    parties = {"a": b"01234", "b": b"56789"}
    monkeypatch.setattr(tel, "lire_morceau", lambda adresse, d, t: parties[adresse][d : d + t])
    archive = tel.Archive([("a", 5), ("b", 5)])
    assert archive.lire(3, 4) == b"3456"
    assert archive.lire(6, 2) == b"67"
    assert archive.lire(0, 10) == b"0123456789"


# --- Contrôles sur les vraies données (ignorés si elles ne sont pas téléchargées) ---

JOUR = date(2026, 12, 10)
BRUT = tel.dossier_brut(JOUR)
PROPRE = config.DONNEES / "propre" / "avions" / JOUR.isoformat() / "europe_moyen_orient_leger.parquet"
avec_donnees = pytest.mark.skipif(not PROPRE.exists(), reason="données non téléchargées")


@avec_donnees
def test_reel_deux_methodes_donnent_le_meme_compte():
    """Recompte une demi-heure avec une boucle toute simple, sans NumPy."""
    zone = config.lire_zone("europe_moyen_orient")
    contenu = gzip.decompress((BRUT / "24.bin.gz").read_bytes())
    vus, temps = set(), None
    for hex_, lat, lon, _, _ in struct.iter_unpack("<IiIhh", contenu):
        if hex_ == net.MARQUEUR:
            temps = (lat << 32) + lon
            continue
        lon = lon - 2**32 if lon >= 2**31 else lon
        if temps is None or lat >= 2**30:
            continue
        if zone.lat_min <= lat / 1e6 <= zone.lat_max and zone.lon_min <= lon / 1e6 <= zone.lon_max:
            vus.add((hex_ & 0x1FFFFFF, temps // 60_000))
    lignes, t = net.garder_zone(*net.lire_positions(contenu), zone)
    assert len(net.alleger(lignes, t, 60)[0]) == len(vus) > 0


@avec_donnees
def test_reel_tout_est_dans_la_zone_et_le_bon_jour():
    t = pq.read_table(PROPRE)
    zone = config.lire_zone("europe_moyen_orient")
    lat, lon = pc.min_max(t["lat"]).as_py(), pc.min_max(t["lon"]).as_py()
    assert zone.lat_min <= lat["min"] and lat["max"] <= zone.lat_max
    assert zone.lon_min <= lon["min"] and lon["max"] <= zone.lon_max
    temps = np.asarray(t["temps"].cast("int64"))
    assert MINUIT <= temps.min() and temps.max() < MINUIT + 86_400_000
    assert len(np.unique(temps // 1_800_000)) == 48  # les 48 demi-heures sont là


@avec_donnees
def test_reel_les_valeurs_sont_plausibles():
    t = pq.read_table(PROPRE)
    altitude = t["altitude_m"].drop_null().to_numpy()
    assert altitude.min() > -500  # la mer Morte est à -430 m
    assert 8_000 < np.median(altitude) < 12_000  # altitude normale des avions de ligne
    vitesse = t["vitesse_kmh"].drop_null().to_numpy()
    assert 0 <= vitesse.min() and vitesse.max() <= net.VITESSE_MAX_KMH
    assert 600 < np.median(vitesse) < 950
