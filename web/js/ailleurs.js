// Le test du moteur loin du Danemark : une autre zone, un autre jour, les mêmes réglages.

import { TYPES_NAVIRES } from "./enquete.js";
import { heure, nombre } from "./frise.js";

export const COUCHES = ["ailleurs-fond", "ailleurs-bord", "ailleurs-nom", "ailleurs-navires"];

/** Le cadre de l'image et son nom. Les navires s'ajoutent dans carte.js, dessinés comme mes autres détections. */
export function couches(couleur, police) {
  const trait = { "line-color": couleur("panoptes"), "line-width": 1.2, "line-opacity": 0.8 };
  return [
    { id: "ailleurs-fond", type: "fill", source: "ailleurs_bord", paint: { "fill-color": couleur("panoptes"), "fill-opacity": 0.07 } },
    { id: "ailleurs-bord", type: "line", source: "ailleurs_bord", paint: trait },
    {
      id: "ailleurs-nom",
      type: "symbol",
      source: "ailleurs_bord",
      filter: ["has", "nom"],
      layout: { "text-field": ["get", "nom"], "text-font": police, "text-size": 13, "text-anchor": "bottom", "text-offset": [0, -0.4], "text-max-width": 20 },
      paint: { "text-color": couleur("panoptes"), "text-halo-color": couleur("mer"), "text-halo-width": 1.5 },
    },
  ];
}

export const jourEnLettres = (jour) =>
  new Date(`${jour}T12:00:00Z`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

export const pourcent = ({ justes, reponses }) => `${Math.round((100 * justes) / reponses)} %`;

/** La fiche du test : les deux lieux côte à côte, même si le résultat est mauvais. */
export function texteDuTest({ bilan, danemark, ailleurs }) {
  const { bas, haut } = ailleurs.total.moteur;
  return [
    `Test à ${bilan.zone}`,
    [
      ["Jour de l'image", `${jourEnLettres(bilan.jour)}, ${heure(bilan.minute)} UTC`],
      ["Navires cachés", `${ailleurs.essais} essais`],
      ["Au Danemark", `${danemark.essais} essais`],
      ["Marge d'erreur ici", `${Math.round(100 * bas)} à ${Math.round(100 * haut)} %`],
    ],
    `Les points verts sont confirmés par l'AIS. Je ne montre ni la plaisance, ni les ${nombre(bilan.montres.non_identifies)} points sans AIS : ` +
      "le fichier américain ne contient pas certains navires militaires et de police.",
    `Même moteur, mêmes réglages : ${pourcent(ailleurs.total.moteur)} de bonnes réponses ici, ${pourcent(danemark.total.moteur)} au Danemark.`,
  ];
}

export function texteDuNavire(p, jour) {
  return [
    "Navire confirmé par l'AIS",
    [
      ["Vu au radar le", `${jourEnLettres(jour)}, ${heure(p.minute)} UTC`],
      ["Longueur (AIS)", `${nombre(p.longueur_m)} m`],
      ["Type", TYPES_NAVIRES[p.type]],
      ["Détecté par", "Panoptès"],
    ],
    "Panoptès ne garde pas l'identité des navires.",
    "Mon radar l'a vu, et son signal AIS le confirme.",
  ];
}

/** Les bonnes réponses des deux lieux, pour chaque durée. */
export function tableauDuTest({ bilan, danemark, ailleurs }) {
  const element = (nom, contenu) => {
    const e = document.createElement(nom);
    e.append(...[contenu].flat());
    return e;
  };
  const ligne = (genre, cellules) => element("tr", cellules.map((c) => element(genre, c)));
  const lieux = [danemark, ailleurs];
  const lignes = Object.keys(danemark.durees).flatMap((duree) => [
    ligne("td", [`${duree}, moteur`, ...lieux.map((l) => pourcent(l.durees[duree].moteur))]),
    ligne("td", ["en ligne droite", ...lieux.map((l) => pourcent(l.durees[duree].ligne_droite))]),
  ]);
  const tableau = element("table", [
    element("caption", "Bonnes réponses, selon la durée sans AIS"),
    element("thead", ligne("th", ["", "Danemark", bilan.zone])),
    element("tbody", lignes),
  ]);
  tableau.className = "nombres cote-a-cote";
  return tableau;
}
