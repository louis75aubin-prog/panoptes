// Les endroits où les avions perdent leur GPS. Une case = un degré, jugée sur toute la journée.

import { lier } from "./enquete.js";
import { nombre } from "./frise.js";

/** Les paliers de couleur, en part d'avions touchés. Les mêmes que dans la légende de index.html. */
const PALIERS = [0.2, 0.5];
const OPACITES = [0.3, 0.52, 0.78];
const LETTRES = { x: "probable", "~": "doute", ".": "pas_de_signe", "?": "trop_peu" };

const pourcent = (part) => `${Math.round(part * 100)} %`;

/** Tout ce que l'on sait de la case à cet endroit, ou null hors de la zone. */
export function caseIci(gps, lat, lon) {
  const [ouest, sud] = gps.coin;
  const y = Math.floor((lat - sud) / gps.case_degres);
  const x = Math.floor((lon - ouest) / gps.case_degres);
  const lettre = gps.grille[y]?.[x];
  if (!lettre) return null;
  return { reponse: LETTRES[lettre], temoins: gps.temoins[y][x], touches: gps.touches[y][x], ...gps.cases[`${y}-${x}`] };
}

/** Le bilan de la journée, en phrases. */
export function resumer(gps) {
  const { lieux, part_probable: probable, part_trop_peu: inconnue } = gps;
  const inconnu = `Sur ${pourcent(inconnue)} de la zone, il y a trop peu d'avions pour juger.`;
  if (!lieux.length) return lier(`Aucun signe de brouillage ce jour-là. ${inconnu}`);
  const premiers = lieux.slice(0, 3).map((l) => l.nom);
  return lier(
    `En rouge, trop d'avions perdent leur GPS pour que ce soit un hasard : ${pourcent(probable)} de la zone. Les plus touchés : ` +
      `${premiers.join(", ")}. C'est le bilan de toute la journée, il ne bouge pas avec l'heure. ${inconnu}`,
  );
}

/** Ce que dit la fiche : un titre, des lignes, une explication et la phrase du haut. */
export function texteDeLaCase(c, fond) {
  const [titre, lignes, note, phrase] = direLaCase(c, fond);
  return [titre, lignes.map(([nom, valeur]) => [nom, lier(valeur)]), lier(note), lier(phrase)];
}

function direLaCase(c, fond) {
  const lignes = [
    ["Avions témoins", nombre(c.temoins)],
    ["GPS perdu ou dégradé", c.touches ? `${nombre(c.touches)}, soit ${pourcent(c.touches / c.temoins)}` : "Aucun"],
  ];
  if (c.reponse === "probable") {
    const attendus = Math.round(c.temoins * fond);
    lignes.push(["Sans brouillage", attendus ? `${nombre(attendus)} au plus` : "Moins d'un"]);
    lignes.push(["Part réelle", `Entre ${Math.round(c.part_min * 100)} et ${pourcent(c.part_max)}`]);
    return [
      "Brouillage GPS probable",
      lignes,
      "C'est ici que des avions perdent leur GPS, pas forcément ici que se trouve le brouilleur : il peut être à 400 km.",
      `${nombre(c.touches)} avions sur ${nombre(c.temoins)} ont perdu leur GPS ici : trop pour un hasard.`,
    ];
  }
  if (c.reponse === "doute") {
    return [
      "Un doute, pas une alerte",
      lignes,
      "C'est plus que d'habitude, mais pas assez net pour parler de brouillage probable.",
      "Quelques avions perdent leur GPS ici, mais trop peu pour conclure.",
    ];
  }
  if (c.reponse === "pas_de_signe") {
    return [
      "Pas de signe de brouillage",
      lignes,
      "Un brouillage court, ou qui touche peu d'avions, peut m'échapper.",
      "Rien d'inhabituel pour le GPS des avions passés ici.",
    ];
  }
  return [
    "Trop peu d'avions pour juger le GPS",
    lignes,
    "Je ne sais pas. Ça ne veut pas dire qu'il ne se passe rien.",
    "Je ne sais pas : ça ne veut pas dire qu'il ne se passe rien.",
  ];
}

/** Vingt-quatre barres : les témoins en gris, et parmi eux les touchés en rouge. */
export function barresParHeure({ temoins, touches }) {
  const SVG = "http://www.w3.org/2000/svg";
  const haut = Math.max(...temoins, 1);
  const figure = document.createElement("figure");
  figure.className = "barres";
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 240 48");
  svg.setAttribute("role", "img");
  const pire = touches.indexOf(Math.max(...touches));
  svg.setAttribute("aria-label", `Avions par heure. Le plus de touchés : ${touches[pire]} sur ${temoins[pire]}, entre ${pire} h et ${pire + 1} h UTC.`);
  temoins.forEach((n, h) => {
    const groupe = document.createElementNS(SVG, "g");
    const titre = document.createElementNS(SVG, "title");
    titre.textContent = `${h} h à ${h + 1} h UTC : ${touches[h]} touchés sur ${n} témoins`;
    groupe.append(titre);
    for (const [classe, valeur, base] of [["fond", haut, 0], ["temoins", n - touches[h], touches[h]], ["touches", touches[h], 0]]) {
      const barre = document.createElementNS(SVG, "rect");
      const hauteur = (valeur / haut) * 48;
      barre.setAttribute("class", classe);
      barre.setAttribute("x", h * 10 + 1);
      barre.setAttribute("width", 8);
      barre.setAttribute("y", 48 - hauteur - (base / haut) * 48);
      barre.setAttribute("height", hauteur);
      groupe.append(barre);
    }
    svg.append(groupe);
  });
  const axe = document.createElement("div");
  axe.setAttribute("aria-hidden", "true");
  axe.append(...["0 h", "12 h", "24 h"].map((t) => Object.assign(document.createElement("span"), { textContent: t })));
  const legende = document.createElement("figcaption");
  legende.textContent = `Avions par heure UTC, ${nombre(haut)} au plus. En rouge, ceux qui perdent leur GPS.`;
  figure.append(svg, axe, legende);
  return figure;
}

export const couches = (couleur) => [
  {
    id: "gps-gris",
    type: "fill",
    source: "gps_gris",
    paint: { "fill-color": couleur("gris"), "fill-opacity": 0.28 },
  },
  {
    id: "brouillage",
    type: "fill",
    source: "gps_brouillage",
    paint: {
      "fill-color": couleur("brouillage"),
      "fill-opacity": ["step", ["get", "part"], OPACITES[0], PALIERS[0], OPACITES[1], PALIERS[1], OPACITES[2]],
      "fill-antialias": false,
    },
  },
];

/** Remplit le menu des lieux, qui permet de les trouver sans souris. */
export function remplirLeMenu(lieux, zones) {
  const menu = document.querySelector("select[name=lieu_gps]");
  const groupe = (nom, options) => {
    const bloc = document.createElement("optgroup");
    bloc.label = nom;
    bloc.append(...options);
    if (options.length) menu.append(bloc);
  };
  groupe("Origine probable", zones.map((z, i) => new Option(z.lieux.slice(0, 2).join(", "), `origine-${i}`)));
  groupe("Cases rouges", lieux.map((l, i) => new Option(`${l.nom} (${l.cases})`, `case-${i}`)));
  menu.closest(".rang").hidden = !lieux.length && !zones.length;
  return menu;
}
