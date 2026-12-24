// Remplit les tableaux de la page « Sources et limites ».

const NOMS = {
  avions: "Avions",
  navires: "Navires vus par radar",
  ais: "Mes détections : signaux AIS",
  reperes: "Mes détections : côtes, éoliennes, ponts et routes",
  emodnet: "Câbles",
  openstreetmap: "Câbles",
  eaux_masquees: "Limites des eaux masquées",
};
const NATURAL_EARTH = {
  source: "Natural Earth",
  adresse: "https://www.naturalearthdata.com/",
  licence: "Domaine public",
  modifications: "tracés simplifiés",
};
const WIKIDATA = { source: "Wikidata", adresse: "https://www.wikidata.org/", licence: "CC0 1.0, domaine public", modifications: "aucune" };
const GCAT = {
  source: "GCAT, Jonathan McDowell",
  adresse: "https://planet4589.org/space/gcat/",
  licence: "CC BY 4.0",
  modifications: "tirs et satellites comptés par Orbitarium, mon autre site ; bases de la zone seulement",
};
const NASA = {
  source: "NASA Earth Observatory, Black Marble (2016)",
  adresse: "https://science.nasa.gov/earth/earth-observatory/",
  licence: "Utilisation libre, source citée",
  modifications: "assemblée en images plus grandes, couleurs pâlies ; servie à l'origine par GIBS, le service d'images de la NASA",
};

function ligne(cellules) {
  const tr = document.createElement("tr");
  for (const contenu of cellules) {
    const td = document.createElement("td");
    td.append(contenu);
    tr.append(td);
  }
  return tr;
}

function lien(texte, adresse) {
  const a = document.createElement("a");
  a.textContent = texte;
  a.href = adresse;
  a.rel = "noopener";
  return a;
}

function licence(texte) {
  const [nom, adresse] = texte.split(" - ");
  return adresse ? lien(nom, adresse) : nom;
}

/** Les erreurs de ma détection, telles que panoptes.radar_associer les a comptées. */
function montrerBilan(b) {
  const nombre = (n) => n.toLocaleString("fr-FR");
  const { ais, gfw } = b;
  const bloc = document.getElementById("modele-bilan").content.cloneNode(true);
  const partie = (nom) => bloc.querySelector(`[data-partie="${nom}"]`);
  const jour = new Date(`${b.jour}T12:00:00Z`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
  partie("zone").textContent = `${b.zone}, ${jour}`;
  partie("role").textContent = b.role;
  const vus = `${nombre(b.mer_regardee_km2)} km² de mer regardés. ${ais.vus} navires vus sur les ${ais.navires_visibles} que l'AIS annonçait`;
  if (gfw) {
    const aussi = gfw.non_identifies_vus_aussi_par_gfw;
    partie("resume").textContent =
      `${vus}, et ${gfw.retrouvees} des ${gfw.detections} détections de Global Fishing Watch retrouvées sur la même image. Il reste ` +
      `${b.montres.non_identifies} points non identifiés, dont ${aussi} ${aussi > 1 ? "vus" : "vu"} aussi par Global Fishing Watch : ` +
      "au pire, ce sont tous de fausses alertes.";
  } else {
    partie("resume").textContent =
      `${vus}. Il reste ${nombre(b.statuts.non_identifie ?? 0)} points sans AIS dans ce fichier : navires retirés du fichier public, petits ` +
      "bateaux ou fausses alertes. Je n'ai pas comparé avec Global Fishing Watch, car je n'ai pas son fichier de ce mois-là.";
  }
  const figes = ais.positions_figees;
  if (figes) {
    partie("resume").textContent += figes === 1
      ? " Un navire de plus n'est pas compté : son AIS répétait une vieille position."
      : ` ${figes} navires de plus ne sont pas comptés : leur AIS répétait une vieille position.`;
  }
  partie("tailles").append(
    ...Object.entries(ais.par_taille)
      .filter(([, t]) => t.navires)
      .map(([nom, t]) => {
        const tri = b.sans_leur_ais.par_taille[nom];
        return ligne([nom, nombre(t.navires), nombre(t.rates), `${nombre(tri.rates)} sur ${nombre(tri.navires)}`]);
      }),
  );
  partie("points").append(...Object.entries(b.statuts).map(([statut, n]) => ligne([b.raisons[statut], nombre(n)])));
  document.getElementById("bilan").hidden = false;
  document.getElementById("bilan").append(bloc);
}

/** Les essais du moteur de ré-identification : des navires connus, dont on a caché l'AIS exprès. */
function montrerEssais(e) {
  const sur = ({ justes, reponses }) => `${justes} sur ${reponses}`;
  document.getElementById("essais-resume").textContent =
    `${e.essais} essais, avec ${e.navires_differents} navires différents, sur deux images qui n'ont pas servi au réglage.`;
  document.getElementById("essais-durees").append(
    ...Object.entries(e.par_duree).map(([duree, d]) =>
      ligne([duree, sur(d.moteur), sur(d.ligne_droite), sur(d.moteur_si_present), sur(d.ligne_droite_si_present)]),
    ),
  );
  const pourcent = (p) => `${Math.round(p * 100)} %`;
  document.getElementById("essais-tranches").append(
    ...e.tranches
      .filter((t) => t.reponses)
      .map((t) => ligne([`${pourcent(t.de)} à ${pourcent(t.a)}`, pourcent(t.annonce), pourcent(t.justes / t.reponses), String(t.reponses)])),
  );
  document.getElementById("essais").hidden = false;
}

/** Le même moteur, dans deux endroits du monde, côte à côte. */
function montrerLeTestAilleurs({ bilan, danemark, ailleurs }) {
  const $ = (id) => document.getElementById(id);
  const pourcent = (p) => `${Math.round(100 * p)}`;
  const case_ = (d) =>
    d.reponses ? `${d.justes}\u00a0sur\u00a0${d.reponses} : ${pourcent(d.justes / d.reponses)}\u00a0% (${pourcent(d.bas)} à ${pourcent(d.haut)})` : "Aucun essai";
  const METHODES = {
    moteur: "Moteur",
    ligne_droite: "Ligne droite",
    moteur_si_present: "Moteur, navires présents sur l'image",
    ligne_droite_si_present: "Ligne droite, navires présents",
  };
  const lieux = [danemark, ailleurs];
  const jour = new Date(`${bilan.jour}T12:00:00Z`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  for (const e of document.querySelectorAll("[data-lieu]")) e.textContent = bilan.zone;
  const essais = (l) => `${l.essais} essais avec ${l.navires} navires, sur ${l.images} image${l.images > 1 ? "s" : ""}`;
  $("essais-ailleurs-resume").textContent = `Danemark : ${essais(danemark)}. ${bilan.zone} : ${essais(ailleurs)}, le ${jour}.`;
  $("essais-ailleurs-durees").append(
    ...[...Object.keys(danemark.durees), "total"].flatMap((duree) =>
      Object.entries(METHODES)
        .filter(([m]) => duree !== "total" || danemark.total[m])
        .map(([m, nom], i) => ligne([i ? "" : duree === "total" ? "Ensemble" : duree, nom, ...lieux.map((l) => case_((l.durees[duree] ?? l.total)[m]))])),
    ),
  );
  $("essais-ailleurs-tranches").append(
    ...danemark.tranches.map((t, i) => ligne([`${pourcent(t.de)} à ${pourcent(t.a)}\u00a0%`, ...lieux.map((l) => case_(l.tranches[i]))])),
    ligne(["Désigne un point, sûr à 80\u00a0% ou plus", ...lieux.map((l) => case_(l.designe_un_point))]),
  );
  const enPoints = (p) => (100 * p).toLocaleString("fr-FR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const ATTENTES = {
    juste: "Bonnes réponses",
    avance: "Avance sur la ligne droite, en points",
    a_80: "Il avait raison, quand il annonce 70 à 90\u00a0%",
    designe: "Il avait raison, quand il désigne un point",
  };
  $("essais-ailleurs-attentes").append(
    ...danemark.attentes.map((a, i) => {
      const unite = a.nom === "avance" ? "" : "\u00a0%";
      const valeur = a.nom === "avance" ? enPoints : pourcent; // 14,8 n'est pas 15
      const mesure = (x) => `${valeur(x.mesure)}${unite}, ${x.tenue ? "réussi" : "raté"}`;
      const but = a.max ? `${pourcent(a.min)} à ${pourcent(a.max)}${unite}` : `Au moins ${pourcent(a.min)}${unite}`;
      return ligne([ATTENTES[a.nom], but, mesure(a), mesure(ailleurs.attentes[i])]);
    }),
  );
  const { bas, haut } = ailleurs.avance;
  $("essais-ailleurs-avance").textContent =
    `À ${bilan.zone}, l'avance sur la ligne droite est de ${enPoints(ailleurs.avance.part)} points, mais avec ${ailleurs.essais} essais ` +
    `elle peut aller de ${pourcent(bas).replace("-", "−")} à ${pourcent(haut)}. ` +
    (bas > 0 ? "Elle est donc réelle, mais mal mesurée." : "Je ne peux donc pas dire que c'est prouvé.");
  const { plaisance, autres } = ailleurs.radar;
  $("essais-ailleurs-raisons").append(
    ...[
      `Plus de points sans AIS se ressemblent : le moteur doit choisir entre ${ailleurs.candidats} points en général, contre ${danemark.candidats} au Danemark. ` +
        `Il s'en rend compte : il annonce ${pourcent(ailleurs.confiance)}\u00a0% de confiance en moyenne, contre ${pourcent(danemark.confiance)}\u00a0%.`,
      `Le radar rate plus de navires : ${plaisance.rates} bateaux de plaisance sur ${plaisance.navires}, et ${autres.rates} autres navires sur ${autres.navires}. ` +
        `Au Danemark, il n'y avait aucune plaisance sur ces images, et ${danemark.radar.autres.rates} navires ratés sur ${danemark.radar.autres.navires}.`,
      "L'AIS américain ne dit pas où est l'antenne sur le navire. Sur un grand cargo, le point radar peut être à plus de 100\u00a0m de la position annoncée.",
      "Le fichier public ne contient pas certains navires militaires et de police. Un point sans AIS n'y est donc pas « non identifié » : je les compte, sans les montrer.",
    ].map((texte) => Object.assign(document.createElement("li"), { textContent: texte })),
  );
  $("essais-ailleurs").hidden = false;
}

/** Les essais du moteur des positions : de vrais navires, puis les mêmes avec une position ou une horloge fausse. */
function montrerEssaisDesPositions({ essais, toutes_les_images: total }) {
  const nombre = (n) => n.toLocaleString("fr-FR");
  const absents = total.absents === 0 ? "aucun navire absent" : `${total.absents} absents`;
  document.getElementById("essais-positions-resume").textContent =
    `Sur mes ${total.images} images, ${nombre(total.annonces)} positions vérifiées et ${absents}. Pour savoir si le moteur ` +
    "sait trouver une fausse position, j'en ai fabriqué, sur deux images qui n'ont pas servi au réglage.";
  const genres = {
    vrai: ["Vrais navires, tels quels", "Aucun"],
    fausse_position: ["Position faussée de plus de 5 km", "Tous"],
    fausse_horloge: ["Horloge déréglée de 1 à 5 minutes", "Aucun"],
  };
  document.getElementById("essais-positions-genres").append(
    ...Object.entries(genres).map(([genre, [nom, but]]) => {
      const e = essais[genre];
      return ligne([nom, nombre(e.essais), nombre(e.moteur_dit_absent), nombre(e.simple_dit_absent), but]);
    }),
  );
  document.getElementById("essais-positions-tailles").append(
    ...essais.fausses_positions_par_taille.map((t) =>
      ligne([t.a_m >= 1000 ? `${t.de_m} m et plus` : `${t.de_m} à ${t.a_m} m`, nombre(t.essais), nombre(t.trouvees)]),
    ),
  );
  document.getElementById("essais-positions").hidden = false;
}

/** Les essais du brouillage : une région calme, deux moitiés d'avions, et des brouillages fabriqués. */
function montrerEssaisDuGps({ essais, avions, part_des_traces: part }) {
  const nombre = (n) => n.toLocaleString("fr-FR");
  const { region_calme: calme, moities, fabriques } = essais;
  const jour = new Date(`${essais.jour}T12:00:00Z`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", timeZone: "UTC" });
  document.getElementById("essais-gps-resume").textContent =
    `La carte utilise ${nombre(avions)} avions, environ ${Math.round(part * 10)} sur 10, tirés au hasard. La règle a été vérifiée ` +
    `sur le ${jour}, un jour qui n'a pas servi au réglage. En Europe de l'Ouest, que je suppose calme : ` +
    `${nombre(calme.fausses_alertes)} fausse alerte sur ${nombre(calme.cases_jugees)} cases, contre ` +
    `${nombre(calme.fausses_alertes_methode_simple)} si l'on compte aussi les avions en panne depuis longtemps. En séparant les ` +
    `avions en deux moitiés, ${Math.round((100 * moities.confirmees) / moities.alertes)} % des alertes de l'une sont confirmées par l'autre.`;
  document.getElementById("essais-gps-fabriques").append(
    ...fabriques.map((f) =>
      ligne([
        `1 sur ${Math.round(1 / f.part_des_avions)}`,
        f.heures === 24 ? "Toute la journée" : `${f.heures} heures`,
        nombre(f.essais),
        nombre(f.trouves),
        `${nombre(f.cases_probables)} sur ${nombre(f.cases)}`,
      ]),
    ),
  );
  document.getElementById("essais-gps").hidden = false;
}

function montrerEssaisDesOrigines({ essais }) {
  const { total, cas, sans_brouilleur: rien } = essais;
  const sur = (a, b) => `${a.toLocaleString("fr-FR")}\u00a0sur\u00a0${b.toLocaleString("fr-FR")}`;
  const jour = new Date(`${essais.jour}T12:00:00Z`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", timeZone: "UTC" });
  document.getElementById("essais-origines-resume").textContent =
    `Mesuré avec les avions du ${jour}, un jour qui n'a pas servi au réglage : ${sur(total.justes_80, total.zones)} zones sont ` +
    `justes, contre ${sur(total.simple_justes, total.simple_zones)} pour la méthode simple. J'ai retrouvé ` +
    `${sur(total.retrouves, total.brouilleurs)} faux brouilleurs. Sans aucun brouilleur, ${rien.essais} essais ont donné ` +
    `${rien.zones_fausses} zone.`;
  document.getElementById("essais-origines-cas").append(
    ...cas.map((c) =>
      ligne([
        String(c.brouilleurs / c.essais),
        c.un_cote_sans_donnees ? "Oui" : "Non",
        sur(c.justes_80, c.zones),
        sur(c.retrouves, c.brouilleurs),
        sur(c.simple_justes, c.simple_zones),
      ]),
    ),
  );
  document.getElementById("essais-origines").hidden = false;
}

/** Le match de l'IA contre le CFAR, sur des images annotées par d'autres. */
function montrerMatchDeLIa({ joueurs, images, morceaux, mer_km2: mer, gain, gain_entre: [bas, haut], verdict }) {
  const nombre = (n, chiffres = 0) =>
    n.toLocaleString("fr-FR", { minimumFractionDigits: chiffres, maximumFractionDigits: chiffres });
  const fin = {
    ia: "L'IA est donc meilleure sur cet examen.",
    cfar: "Mon détecteur classique est donc meilleur sur cet examen.",
    egalite: "Aucun des deux n'est donc nettement meilleur.",
  };
  document.getElementById("essais-ia-resume").textContent =
    `L'examen porte sur ${images} images de la mer du Nord : ${morceaux} morceaux, ${nombre(mer)} km² de mer. L'écart entre les ` +
    `deux notes est de ${nombre(gain, 2)}. Avec d'autres images tirées au sort, il irait de ${nombre(bas, 2)} à ` +
    `${nombre(haut, 2)}. ${fin[verdict]}`;
  document.getElementById("essais-ia-joueurs").append(
    ...joueurs.map((j, i) =>
      ligne([
        ["Réseau de neurones (IA)", "Détecteur classique (CFAR)"][i],
        `${nombre(j.trouves)}\u00a0sur\u00a0${nombre(j.trouves + j.rates)}`,
        nombre(j.fausses),
        nombre(j.note, 2),
      ]),
    ),
  );
  document.getElementById("essais-ia").hidden = false;
}

const MESURES_DES_DOSSIERS = {
  score_8: "Navires en dossier (score 8 ou plus)",
  cable: "Avec le câble seul",
  voisin: "Avec le voisin seul",
  regle_simple: "Règle simple : tout ce qui est proche",
};

function montrerEssaisDesDossiers({ essais, croisement_du_mois: croisement, ecartes }) {
  const nombre = (n) => Math.round(n).toLocaleString("fr-FR");
  document.getElementById("essais-fusion-mesures").append(
    ...Object.entries(MESURES_DES_DOSSIERS).map(([cle, nom]) => {
      const { dossiers, au_hasard: hasard, part_due_au_hasard: part } = essais.mesures[cle];
      return ligne([nom, nombre(dossiers), nombre(hasard), `${Math.round(part * 100)}\u00a0%`]);
    }),
  );
  const { essais: caches, trouves } = essais.navires_caches;
  const cable = essais.mesures.cable;
  document.getElementById("essais-fusion-resume").textContent =
    `Mesuré une seule fois, sur ${essais.jours.length} jours gardés à part pour ça. Il y a un peu plus de navires en dossier que le hasard n'en ` +
    `donne, mais je ne peux pas dire lesquels. Pour les câbles seuls, ${cable.tirages_aussi_hauts} mélanges sur ${essais.tirages} en ` +
    `donnent autant : je n'ai donc pas montré de lien entre les navires sans AIS et les câbles. J'ai aussi fait comme si des navires ` +
    `connus, à moins de 1 km d'un câble, avaient coupé leur AIS : ${nombre(trouves)} sur ${nombre(caches)} auraient eu un dossier.`;
  document.getElementById("essais-fusion-croisement").textContent =
    `Global Fishing Watch peut se tromper aussi. Sur mes ${croisement.images} images radar, j'ai écarté ${ecartes} de ses ` +
    `${croisement.gfw_sans_ais} navires sans AIS : l'AIS danois en connaissait ${croisement.mon_verdict_avec_ais}, et mon tri voyait ` +
    `autre chose qu'un navire pour les autres. À l'inverse, il connaît l'AIS de ${croisement.avec_ais_chez_gfw} de mes ` +
    `${croisement.mes_non_identifies} « non identifiés ».`;
  document.getElementById("essais-fusion").hidden = false;
}

const reponse = await fetch("donnees/journee.json");
if (reponse.ok) {
  const journee = await reponse.json();

  const sources = [
    ...Object.entries(journee.sources).map(([cle, fiche]) => [NOMS[cle] ?? fiche.nom ?? cle, fiche]),
    ["Image satellite de la Terre", NASA],
    ["Terres, frontières et noms", NATURAL_EARTH],
    ["Position des ports", WIKIDATA],
    ["Bases de lancement", GCAT],
  ];
  document.getElementById("sources").append(
    ...sources.map(([nom, f]) =>
      ligne([nom, lien(f.source, f.adresse), licence(f.licence), f.modifications]),
    ),
  );

  [...(journee.panoptes ?? []), ...journee.panoptes_autres_jours, ...(journee.ailleurs ? [journee.ailleurs.bilan] : [])].forEach(montrerBilan);

  if (journee.enquetes?.essais) montrerEssais(journee.enquetes.essais);
  if (journee.ailleurs) montrerLeTestAilleurs(journee.ailleurs);
  if (journee.gps?.essais) montrerEssaisDuGps(journee.gps);
  if (journee.gps?.origines?.essais) montrerEssaisDesOrigines(journee.gps.origines);
  if (journee.positions?.essais) montrerEssaisDesPositions(journee.positions);
  if (journee.ia) montrerMatchDeLIa(journee.ia);
  if (journee.fusion?.essais) montrerEssaisDesDossiers(journee.fusion);

  const c = journee.avions_par_minute;
  const moyenne = (liste, h) =>
    Math.round(liste.slice(h * 60, (h + 1) * 60).reduce((a, b) => a + b, 0) / 60).toLocaleString("fr-FR");
  document.getElementById("heures").append(
    ...Array.from({ length: 24 }, (_, h) =>
      ligne([`${h} h`, ...[c.toutes, c.sol, c.basse, c.moyenne, c.haute].map((liste) => moyenne(liste, h))]),
    ),
  );
} else {
  document.getElementById("sources").append(ligne(["Lance panoptes.carte_exporter, puis recharge la page.", "", "", ""]));
}
