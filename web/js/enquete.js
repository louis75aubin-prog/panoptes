// Les enquêtes : où est passé un navire dont le signal AIS s'est interrompu ?

import { heure, nombre } from "./frise.js";

const PAS_MINUTES = 10; // un état des bateaux imaginaires toutes les 10 minutes
const DUREE_LECTURE_MS = 6000;
const VIDE = { type: "FeatureCollection", features: [] };

const TYPES = { peche: "Navire de pêche", cargo: "Cargo", passagers: "Navire à passagers", autre: "Navire", inconnu: "Navire" };
export const TYPES_NAVIRES = {
  peche: "Pêche",
  cargo: "Cargo",
  passagers: "Passagers",
  transport_poisson: "Transport de poisson",
  ravitailleur: "Ravitailleur",
  soutien: "Navire de soutien",
  recherche_sismique: "Recherche sismique",
  materiel_peche: "Matériel de pêche",
  autre: "Autre",
  inconnu: "Inconnu",
};
const GROUPES = { point: "Un point désigné", ne_sait_pas: "Je ne sais pas", aucun: "Aucun de mes points" };

/**
 * Au-delà, la page dit seulement « plus de 90 % ». Au Danemark, quand le moteur annonce 90 % ou plus, il a raison
 * 353 fois sur 362. Trop peu d'essais pour promettre davantage : voir « Le plafond » dans le README.
 */
export const PLAFOND = 0.9;

/** Jamais « 0 % » ni « 100 % » : le moteur n'est jamais certain. */
export function pourcent(p) {
  if (p < 0.01) return "moins de 1 %";
  const arrondi = Math.round(p * 100);
  return arrondi > PLAFOND * 100 ? `plus de ${PLAFOND * 100} %` : `${arrondi} %`;
}

/** Des espaces insécables, pour ne pas couper « 5 h 56 » ou « 40 km » en fin de ligne. */
export const lier = (texte) =>
  texte
    .replace(/ ([:?!%])/g, "\u00a0$1")
    .replace(/(\d) (?=(h|min|km|m|nœuds)(?![a-zà-ÿ]))/g, "$1\u00a0")
    .replace(/(\d\u00a0h) (?=\d\d)/g, "$1\u00a0");

export function duree(minutes) {
  const h = Math.floor(minutes / 60);
  const m = Math.round(minutes % 60);
  if (!h) return `${m} min`;
  return m ? `${h} h ${String(m).padStart(2, "0")}` : `${h} h`;
}

/** La conclusion en une phrase. Sous 80 %, le moteur ne désigne personne. */
export function conclusion(e) {
  if (e.reponse === "point") return `C'est probablement le point ${e.candidats[0].nom}.`;
  if (e.reponse === "aucun") return "Ce n'est probablement aucun de mes points sans AIS.";
  return "Je ne sais pas.";
}

/** Où sont les bateaux imaginaires après ce nombre de minutes ? Entre deux états, on avance en ligne droite. */
export function positions(pas, silence, minutes) {
  const instants = pas.map((_, k) => Math.min(k * PAS_MINUTES, silence));
  const suivant = Math.max(1, instants.findIndex((t) => t >= minutes));
  const [a, b] = [pas[suivant - 1], pas[suivant] ?? pas.at(-1)];
  const part = (minutes - instants[suivant - 1]) / Math.max(instants[suivant] - instants[suivant - 1], 1e-9) || 0;
  return a.map(([lon, lat], i) => [lon + part * (b[i][0] - lon), lat + part * (b[i][1] - lat)]);
}

const collection = (features) => ({ type: "FeatureCollection", features });
const point = (coordinates, properties = {}) => ({ type: "Feature", properties, geometry: { type: "Point", coordinates } });

export const SOURCES = {
  signaux: { type: "geojson", data: VIDE },
  bateaux: { type: "geojson", data: VIDE },
  candidats: { type: "geojson", data: VIDE },
};

/** Le losange marque le dernier message reçu. Les petits points sont les bateaux imaginaires. */
export function couches(couleur, police) {
  return [
    {
      id: "bateaux",
      type: "circle",
      source: "bateaux",
      paint: { "circle-color": couleur("signal"), "circle-radius": 2.5, "circle-opacity": 0.55, "circle-pitch-alignment": "map" },
    },
    {
      id: "candidats",
      type: "circle",
      source: "candidats",
      paint: {
        "circle-color": "transparent",
        "circle-radius": 12,
        "circle-stroke-color": couleur("signal"),
        "circle-stroke-width": 2,
      },
    },
    {
      id: "candidats-noms",
      type: "symbol",
      source: "candidats",
      layout: {
        "text-field": ["get", "nom"],
        "text-font": police,
        "text-size": 15,
        "text-offset": [1.3, 0],
        "text-anchor": "left",
        "text-allow-overlap": true,
      },
      paint: { "text-color": couleur("signal"), "text-halo-color": couleur("mer"), "text-halo-width": 2 },
    },
    {
      id: "signaux",
      type: "symbol",
      source: "signaux",
      layout: { "icon-image": "losange", "icon-allow-overlap": true, "icon-size": ["case", ["get", "ouvert"], 1.4, 1] },
    },
  ];
}

export function losange(couleur) {
  const taille = 32;
  const toile = document.createElement("canvas");
  toile.width = toile.height = taille;
  const dessin = toile.getContext("2d");
  dessin.translate(taille / 2, taille / 2);
  dessin.rotate(Math.PI / 4);
  dessin.fillStyle = couleur("signal");
  dessin.strokeStyle = couleur("mer");
  dessin.lineWidth = 3;
  dessin.fillRect(-8, -8, 16, 16);
  dessin.strokeRect(-8, -8, 16, 16);
  return dessin.getImageData(0, 0, taille, taille);
}

function ligneDeCandidat([titre, p]) {
  const rang = document.createElement("li");
  const nom = document.createElement("strong");
  const part = document.createElement("span");
  const barre = document.createElement("span");
  nom.textContent = titre;
  part.textContent = pourcent(p);
  barre.className = "barre";
  barre.style.setProperty("--part", p);
  rang.append(nom, part, barre);
  return rang;
}

function preuveDeCandidat([titre, , detail]) {
  const phrase = document.createElement("p");
  const nom = document.createElement("b");
  nom.textContent = `${titre}. `;
  phrase.append(nom, lier(detail));
  return phrase;
}

/** Combien de bateaux imaginaires arrivent près de ce point ? */
export function soutien(part) {
  const n = Math.round(part * 100);
  if (n === 0) return "Presque aucun bateau imaginaire n'arrive à moins de 5 km : ce serait un trajet inattendu.";
  return n === 1
    ? "1 bateau imaginaire sur 100 arrive à moins de 5 km."
    : `${n} bateaux imaginaires sur 100 arrivent à moins de 5 km.`;
}

function preuves(c) {
  const phrases = [
    `${nombre(c.trajet_km)} km plus loin.`,
    soutien(c.bateaux_proches),
    `${nombre(c.longueur_radar_m)} m au radar, pour environ ${nombre(c.longueur_attendue_m)} m attendus.`,
  ];
  if (c.ais_mal_capte) phrases.push("AIS mal capté ici.");
  if (c.avis_gfw?.ais) {
    const { type, longueur_m } = c.avis_gfw;
    phrases.push(`Selon Global Fishing Watch : ${TYPES_NAVIRES[type].toLowerCase()}, ${nombre(longueur_m)} m.`);
  }
  if (c.avis_gfw && !c.avis_gfw.ais) phrases.push("Selon Global Fishing Watch : navire sans AIS associé.");
  return phrases.join(" ");
}

/** Ce qu'il faut savoir pour bien lire les preuves, dit une seule fois. */
function precisions(candidats) {
  const phrases = ["Le radar exagère les longueurs, d'où la longueur attendue."];
  if (candidats.some((c) => c.ais_mal_capte)) {
    phrases.push("Là où l'AIS est mal capté, un point peut être un navire ordinaire que les antennes n'ont pas entendu.");
  }
  if (candidats.some((c) => c.avis_gfw)) phrases.push("Le moteur ne se sert pas de l'avis de Global Fishing Watch.");
  return candidats.length ? phrases.join(" ") : "";
}

export function creerEnquetes(carte, enquetes, essais, { feuille, cadrer, quandOnOuvre }) {
  const $ = (id) => document.getElementById(id);
  const curseur = $("enquete-curseur");
  const bouton = $("enquete-lecture");
  const sansMouvement = matchMedia("(prefers-reduced-motion: reduce)");
  let ouverte = null;
  let pas = null;
  let lecture = 0; // change à chaque nouvelle lecture, pour arrêter la précédente

  // Le menu permet d'ouvrir une enquête sans souris, et quand les losanges se chevauchent.
  const menu = document.querySelector("select[name=enquete]");
  for (const [reponse, titre] of Object.entries(GROUPES)) {
    const groupe = document.createElement("optgroup");
    groupe.label = titre;
    const ici = enquetes.filter((e) => e.reponse === reponse);
    groupe.append(...ici.map((e) => new Option(`${TYPES_NAVIRES[e.type]}, ${nombre(e.longueur_m)} m`, e.id)));
    if (ici.length) menu.append(groupe);
  }

  function montrerLesSignaux() {
    menu.value = ouverte?.id ?? "";
    const signaux = enquetes.map((e) => point([e.lon, e.lat], { id: e.id, ouvert: e.id === ouverte?.id }));
    carte.getSource("signaux").setData(collection(signaux));
  }

  function dessiner(minutes) {
    const e = ouverte;
    curseur.value = minutes;
    const instant = e.minute_image - e.silence_min + Math.round(minutes);
    const texte = heure((instant + 1440) % 1440);
    $("enquete-heure").textContent = `${texte} UTC`;
    curseur.setAttribute("aria-valuetext", `${texte} UTC`);
    carte.getSource("bateaux").setData(collection(positions(pas, e.silence_min, minutes).map((c) => point(c))));
  }

  function changerEtat(enLecture) {
    bouton.classList.toggle("en-lecture", enLecture);
    bouton.setAttribute("aria-label", enLecture ? "Pause" : "Revoir les trajets possibles");
    bouton.title = bouton.getAttribute("aria-label");
  }

  function arreter() {
    lecture += 1;
    changerEtat(false);
  }

  function lire() {
    const moi = (lecture += 1);
    const total = ouverte.silence_min;
    const depart = Number(curseur.value) >= total ? 0 : Number(curseur.value);
    if (sansMouvement.matches) return dessiner(total);
    changerEtat(true);
    let debut = null;
    const image = (maintenant) => {
      if (moi !== lecture) return;
      debut ??= maintenant;
      const minutes = Math.min(depart + ((maintenant - debut) / DUREE_LECTURE_MS) * total, total);
      dessiner(minutes);
      if (minutes < total) requestAnimationFrame(image);
      else arreter();
    };
    requestAnimationFrame(image);
  }

  function ecrire(e) {
    const avant = heure((e.minute_image - e.silence_min + 1440) % 1440);
    const ecrireDans = (id, texte) => ($(id).textContent = lier(texte));
    ecrireDans("enquete-navire", `${TYPES[e.type]} de ${nombre(e.longueur_m)} m, à ${nombre(e.noeuds)} nœuds.`);
    ecrireDans(
      "enquete-silence",
      `Dernier message à ${avant} UTC, ${duree(e.silence_min)} avant l'image radar de ${heure(e.minute_image)}.`,
    );
    $("enquete-reponse").textContent = conclusion(e);
    const autres = 1 - e.p_aucun - e.candidats.reduce((somme, c) => somme + c.p, 0);
    const reponses = [
      ...e.candidats.map((c) => [`Point ${c.nom}`, c.p, preuves(c)]),
      ["Aucun de mes points", e.p_aucun, `${Math.round(e.sous_l_image * 100)} bateaux imaginaires sur 100 arrivent là où le radar regardait.`],
      ...(autres >= 0.01 ? [["Autres points", autres, "Moins de 1 % chacun."]] : []),
    ];
    $("enquete-candidats").replaceChildren(...reponses.map(ligneDeCandidat));
    $("enquete-preuves").replaceChildren(...reponses.map(preuveDeCandidat));
    ecrireDans("enquete-precisions", precisions(e.candidats));
    ecrireDans(
      "enquete-retour",
      e.retour_min == null
        ? "Son signal n'est pas revenu ce jour-là."
        : `Son signal est revenu ${duree(e.retour_min)} après l'image. Le moteur n'a pas utilisé cette information.`,
    );
    ecrireDans(
      "enquete-essais",
      essais
        ? `Dans mes essais au Danemark, quand le moteur désignait un point à 80 % ou plus, il avait raison ${essais.justes} fois sur ${essais.reponses}.`
        : "",
    );
  }

  async function ouvrir(id) {
    const e = enquetes.find((x) => x.id === id);
    arreter();
    const reponse = await fetch(`donnees/enquetes/${id}.json`);
    if (!reponse.ok) throw new Error("Cette enquête est introuvable. Relance panoptes.carte_exporter.");
    pas = await reponse.json();
    ouverte = e;
    quandOnOuvre(e.minute_image);
    ecrire(e);
    curseur.max = e.silence_min;
    montrerLesSignaux();
    carte.getSource("candidats").setData(collection(e.candidats.map((c) => point([c.lon, c.lat], { nom: c.nom }))));
    $("enquete").querySelector("details").open = false;
    feuille.montrer("enquete", "milieu");
    const lieux = [[e.lon, e.lat], ...pas.at(-1), ...e.candidats.map((c) => [c.lon, c.lat])];
    const [lons, lats] = [lieux.map((l) => l[0]), lieux.map((l) => l[1])];
    cadrer([Math.min(...lons), Math.min(...lats), Math.max(...lons), Math.max(...lats)]);
    curseur.value = 0;
    lire();
  }

  function fermer() {
    if (!ouverte) return;
    arreter();
    ouverte = null;
    feuille.montrer("accueil");
    montrerLesSignaux();
    for (const nom of ["bateaux", "candidats"]) carte.getSource(nom).setData(VIDE);
  }

  bouton.addEventListener("click", () => (bouton.classList.contains("en-lecture") ? arreter() : lire()));
  curseur.addEventListener("input", () => {
    arreter();
    dessiner(Number(curseur.value));
  });
  $("enquete-fermer").addEventListener("click", fermer);
  return { ouvrir, fermer, montrerLesSignaux };
}
