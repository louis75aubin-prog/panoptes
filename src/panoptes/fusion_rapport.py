"""Écrit le rapport d'un dossier en français simple. Chaque preuve porte ses points, ses nombres et sa source.

La page web et le rapport en texte affichent les mêmes phrases : elles ne sont écrites qu'ici.
"""

INSECABLE = "\u00a0"
# Ce que mon tri a reconnu comme autre chose qu'un navire. « faible » n'y est pas : pâle ne veut pas dire faux.
PAS_UN_NAVIRE = ("structure", "deja_la", "vehicule", "fantome", "reflet", "forme")
PETIT_BATEAU_M = 45
CABLES = {"telecom": "câble télécom", "electrique": "câble électrique", "inconnu": "câble de type inconnu"}
MES_VERDICTS = {
    "non_identifie": "Mon détecteur voit aussi le navire {}, sans AIS danois. C'est la même image radar : ce n'est pas une deuxième preuve.",
    "ais_incertain": "Mon détecteur voit aussi le navire {}, mais là où l'AIS danois est mal capté.",
    "faible": "Mon détecteur trouve le navire {} trop pâle pour conclure.",
    "rien": "Mon détecteur ne voit rien à la place du navire {}, sur la même image radar.",
}


def nombre(x: float, decimales: int = 0) -> str:
    """À la française : 1 381 et 9,2."""
    return f"{x:,.{decimales}f}".replace(",", INSECABLE).replace(".", ",")


def distance(km: float, precision_km: float = 0) -> str:
    if km < precision_km:
        return f"moins de {nombre(precision_km * 1000)}{INSECABLE}m"
    return f"{nombre(round(km * 100) * 10)}{INSECABLE}m" if km < 1 else f"{nombre(km, 1)}{INSECABLE}km"


def sur_tous(dont: int, sur: int, qui: str, verbe: tuple[str, str]) -> str:
    """« 28 navires de sa taille sur 664 sont », « un seul… est », « aucun… n'est »."""
    if dont == 0:
        negation = "n'" if verbe[0][0] in "aeiou" else "ne "
        return f"aucun des {nombre(sur)} navires{qui} {negation}{verbe[0]}"
    if dont == 1:
        return f"un seul navire{qui} sur {nombre(sur)} {verbe[0]}"
    return f"{nombre(dont)} navires{qui} sur {nombre(sur)} {verbe[1]}"


def classe(longueur_m: float, tailles: tuple[float, ...]) -> str:
    bas = max([t for t in tailles if t <= longueur_m], default=None)
    haut = min([t for t in tailles if t > longueur_m], default=None)
    if bas is None:
        return f"moins de {nombre(haut)}{INSECABLE}m"
    if haut is None:
        return f"{nombre(bas)}{INSECABLE}m et plus"
    return f"{nombre(bas)} à {nombre(haut)}{INSECABLE}m"


def preuves(n: dict, r) -> list[dict]:
    """Une preuve par indice qui rapporte des points. Les nombres suffisent pour refaire le calcul."""
    autour = f"à moins de {nombre(r.voisinage_km)}{INSECABLE}km, les autres jours du mois"
    s = n["sans_ais"]
    qui = "Global Fishing Watch ne lui associe aucun signal AIS" if n["vu_par"] == "gfw" else "Aucun AIS danois à cet endroit"
    liste = [
        {
            "titre": "Pas de signal AIS",
            "points": n["points"]["sans_ais"],
            "texte": f"{qui}. {autour[0].upper()}{autour[1:]}, "
            + sur_tous(s["dont"], s["sur"], f" de sa taille ({classe(n['longueur_m'], r.tailles_m)})", ("est", "sont"))
            + " dans ce cas.",
            "sources": ["navires"] if n["vu_par"] == "gfw" else [f"radar_{n['ma_zone']}", "ais", "navires"],
        }
    ]
    if c := n.get("cable"):
        nom = f"« {c['nom']} »" if c["nom"] else "sans nom dans la source"
        liste.append(
            {
                "titre": "Près d'un câble",
                "points": n["points"]["cable"],
                "texte": f"{CABLES[c['type']].capitalize()} {nom}, à {distance(c['km'], r.cable_precision_km)}. Dans le même coin, "
                + sur_tous(c["dont"], c["sur"], " avec AIS", ("passe", "passent"))
                + " aussi près d'un câble.",
                "sources": [c["source"], "navires"],
            }
        )
    if v := n.get("voisin"):
        nom = f"Le navire {v['nom']}" if len(v["nom"]) <= 2 else "Un autre navire"
        liste.append(
            {
                "titre": "Un voisin sans AIS",
                "points": n["points"]["voisin"],
                "texte": f"{nom}, lui aussi sans AIS, est à {distance(v['km'])}. Dans le même coin, "
                + sur_tous(v["dont"], v["sur"], "", ("a", "ont"))
                + f" {'un' if v['dont'] else 'de'} voisin sans AIS aussi près.",
                "sources": ["navires"],
            }
        )
    return liste


def explications(navires: list[dict]) -> list[str]:
    """Des raisons ordinaires. Aucune ne change le score."""
    phrases, gps = [], navires[0]["gps"]
    if gps["etat"] == "brouille":
        bas, haut = (round(gps[k] * 100) for k in ("part_min", "part_max"))
        phrases.append(
            f"Au-dessus d'ici, le GPS est dégradé pour {bas} à {haut}{INSECABLE}% des avions ce jour-là. Un navire au GPS brouillé "
            "annonce une fausse position : son AIS n'est alors pas relié à son écho radar."
        )
    if any("cable" in n for n in navires):
        phrases.append("Un navire qui pose, répare ou surveille un câble passe forcément tout près.")
    if len(navires) > 1:
        phrases.append("Des navires proches peuvent simplement attendre à l'ancre ou pêcher ensemble.")
    if any(n["longueur_m"] < PETIT_BATEAU_M for n in navires):
        phrases.append("Beaucoup de petits bateaux n'ont pas l'obligation d'émettre.")
    for n in navires:
        for e in n["enquetes"]:
            force = "sans doute" if e["relie"] else "peut-être"
            phrases.append(
                f"Le navire {n['nom']} est {force} un navire connu dont le signal s'était interrompu : {round(e['p'] * 100)}{INSECABLE}% "
                "selon mon enquête."
            )
    return phrases


def ecartes(croisement: dict) -> int:
    """Les « sans AIS » de GFW que mes images contredisent : un AIS danois, ou pas un navire du tout."""
    return sum(croisement.get(f"mon_verdict_{v}", 0) for v in ("avec_ais", *PAS_UN_NAVIRE))


def inconnues(navires: list[dict], croisement: dict) -> list[str]:
    phrases = ["Qui sont ces navires et ce qu'ils faisaient : une image radar est un seul instant."]
    if len(navires) == 1:
        phrases = ["Qui est ce navire et ce qu'il faisait : une image radar est un seul instant."]
    phrases.append("Si un AIS était coupé : un navire peut émettre sans être entendu, ou être mal associé.")
    verdicts = [n for n in navires if n["mon_verdict"] in MES_VERDICTS]
    if not verdicts:
        verifies = croisement.get("gfw_sans_ais", 0)
        ailleurs = f" Là où j'ai pu, j'ai écarté {ecartes(croisement)} de ses {verifies} navires sans AIS." if verifies else ""
        phrases.append(f"Si Global Fishing Watch a raison : ce lieu n'est pas dans mes images radar.{ailleurs}")
    if any(n["eaux_masquees"] for n in navires):
        phrases.append("Si un câble passe ici : dans ces eaux, les tracés sont retirés exprès.")
    elif any(n.get("cable") for n in navires):
        phrases.append(f"La vraie place du câble : son tracé public est simplifié à environ 500{INSECABLE}m.")
    else:
        phrases.append("Si un câble passe ici : aucun n'est connu à moins de 1 km, mais la carte publique est incomplète.")
    if navires[0]["gps"]["etat"] == "inconnu":
        phrases.append("Si le GPS était brouillé : trop peu d'avions sont passés ici.")
    return phrases


def rediger(dossier: dict, lieu: str, r, croisement: dict) -> dict:
    """Tout ce que la page affiche pour un dossier."""
    navires = dossier["navires"]
    premier = navires[0]
    combien = f"{len(navires)} navires sans AIS associé" if len(navires) > 1 else "Un navire sans AIS associé"
    return {
        "id": dossier["id"],
        "score": dossier["score"],
        "lieu": lieu,
        "minute": premier["minute"],
        "resume": f"{combien}. Le plus inhabituel, {premier['nom']}, mesure environ {nombre(premier['longueur_m'])}{INSECABLE}m."
        if len(navires) > 1
        else f"{combien}, d'environ {nombre(premier['longueur_m'])}{INSECABLE}m.",
        "preuves": preuves(premier, r),
        "vu_par_moi": [MES_VERDICTS[n["mon_verdict"]].format(n["nom"]) for n in navires if n["mon_verdict"] in MES_VERDICTS],
        "explications": explications(navires),
        "inconnues": inconnues(navires, croisement),
        "navires": [{c: n[c] for c in ("nom", "lon", "lat", "longueur_m", "score")} for n in navires],
        "cable": premier.get("cable", {}).get("trace"),
        "cable_type": premier.get("cable", {}).get("type"),
    }


def en_texte(rapports: list[dict], bilan: dict, hasard: float | None, sources: dict) -> str:
    """Le même rapport en texte simple, pour le lire, l'imprimer ou l'envoyer."""
    lignes = [
        f"PANOPTÈS - Dossiers du {bilan['jour']}",
        "",
        "Un score élevé veut dire « rare », jamais « coupable ».",
        f"{nombre(bilan['navires'])} navires comparés, {nombre(bilan['sans_ais'])} sans AIS associé, {len(rapports)} dossiers.",
    ]
    if hasard is not None:
        lignes.append(f"Dans ma vérification, sur 100 navires en dossier, le hasard seul en donnerait {round(hasard * 100)}.")
    citees = []
    for d in rapports:
        heure = f"{d['minute'] // 60:02d} h {d['minute'] % 60:02d}"
        lignes += ["", "-" * 60, f"{d['id'].replace('-', ' ').upper()} - {d['lieu']}, {heure} UTC - score {nombre(d['score'], 1)}", d["resume"]]
        lignes += ["", "Preuves"]
        for p in d["preuves"]:
            numeros = []
            for s in p["sources"]:
                if s not in citees:
                    citees.append(s)
                numeros.append(f"[{citees.index(s) + 1}]")
            lignes.append(f"  +{nombre(p['points'], 1)}  {p['titre']} : {p['texte']} {''.join(numeros)}")
        for titre, phrases in (("Vérifié par mon radar", d["vu_par_moi"]), ("Explications possibles", d["explications"]), ("Ce que je ne sais pas", d["inconnues"])):
            if phrases:
                lignes += ["", titre, *(f"  - {p}" for p in phrases)]
        lignes += ["", "Positions (latitude, longitude)"]
        for n in d["navires"]:
            score = "pas assez de comparaisons" if n["score"] is None else f"score {nombre(n['score'], 1)}"
            lignes.append(f"  {n['nom']} : {n['lat']:.3f}, {n['lon']:.3f}, environ {nombre(n['longueur_m'])} m, {score}")
    lignes += ["", "-" * 60, "Sources"]
    for i, s in enumerate(citees, 1):
        fiche = sources[s]
        lignes.append(f"  [{i}] {fiche['source']}, {fiche['adresse']} ({fiche['licence']})")
    return "\n".join(lignes).replace(INSECABLE, " ") + "\n"
