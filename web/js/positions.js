// Les navires annoncés par leur AIS, mais que le radar ne voit pas.

import { lier, TYPES_NAVIRES } from "./enquete.js";
import { nombre } from "./frise.js";

const TITRES = {
  absent: "Annoncé, absent du radar",
  autre_heure: "Annoncé, vu à une autre heure",
  point_douteux: "Annoncé, pas vu au radar",
  trop_petit: "Annoncé, pas vu au radar",
};
const GROUPES = {
  absent: "Absents du radar",
  autre_heure: "Vus à une autre heure",
  point_douteux: "Point douteux tout près",
  trop_petit: "Trop petits pour conclure",
};
const GFW = { ne_voit_rien: "Ne voit rien non plus", voit_un_navire: "Voit un navire ici", pas_d_image: "Pas d'image à cette heure" };

/** Le bilan de la journée, en phrases. */
export function resumer({ annonces, reponses }) {
  const r = (nom) => reponses[nom] ?? 0;
  const compter = (nom, un, plusieurs) => r(nom) && `${nombre(r(nom))} ${r(nom) === 1 ? un : plusieurs}`;
  const autres = [
    compter("cache_par_un_voisin", "caché par l'écho d'un voisin", "cachés par l'écho d'un voisin"),
    compter("trop_petit", "trop petit pour conclure", "trop petits pour conclure"),
    compter("autre_heure", "vu à une autre heure", "vus à une autre heure"),
    compter("point_douteux", "avec un point douteux tout près", "avec un point douteux tout près"),
    compter("pas_mesure", "trop près d'une côte", "trop près d'une côte"),
  ].filter(Boolean);
  return [
    `Sous mes images radar, des navires de 15 m ou plus annonçaient ${nombre(annonces)} positions. J'en confirme ${nombre(r("vu"))}.`,
    ...(autres.length ? [`Parmi les autres : ${autres.join(", ")}.`] : []),
    r("absent")
      ? `${compter("absent", "manque", "manquent")} alors que le radar aurait dû ${r("absent") === 1 ? "le" : "les"} voir.`
      : "Aucun navire que le radar aurait dû voir ne manque.",
  ].join(" ");
}

function explication(p, annonces) {
  const rates = Math.max(1, Math.round(p.part_ratee * 100));
  if (p.reponse === "absent") {
    return (
      `Le radar rate moins de ${rates + 1} navires comme celui-ci sur 100. Position fausse, GPS brouillé ou erreur dans le ` +
      "message : je ne sais pas laquelle, et ça ne prouve pas une triche."
    );
  }
  if (p.reponse === "autre_heure") {
    const sens = p.ecart_s > 0 ? "plus tard" : "plus tôt";
    return `Un point lui ressemble sur son trajet, là où il devait être ${nombre(Math.abs(p.ecart_s))} secondes ${sens}. Son horloge se trompe peut-être.`;
  }
  if (p.reponse === "point_douteux") {
    return "Un point brillant se trouve sur son trajet, mais près d'une éolienne, d'une balise ou d'un reflet. Je ne conclus rien.";
  }
  return (
    `Le radar rate environ ${rates} bateaux comme celui-ci sur 100. Sur ${nombre(annonces)} positions vérifiées, en rater quelques-unes ` +
    "est normal : je ne conclus rien."
  );
}

const PHRASES = {
  absent: "Le radar aurait dû voir ce navire, mais il n'y a rien à cet endroit.",
  autre_heure: "Un point lui ressemble sur son trajet, mais pas à la bonne heure.",
  point_douteux: "Un point brillant est tout près, mais je ne conclus rien.",
  trop_petit: "Le radar peut rater un bateau de cette taille : je ne conclus rien.",
};

/** Ce que dit la fiche : un titre, des lignes, une explication et la phrase du haut. */
export function texteNonVu(p, annonces) {
  const lignes = [
    ["Type", TYPES_NAVIRES[p.type]],
    ["Longueur (AIS)", `${nombre(p.longueur_m)} m`],
    ["Vitesse", `${nombre(p.noeuds)} nœuds`],
    ["Écho le plus fort ici", `${nombre(p.echo)} (seuil : ${nombre(p.seuil)})`],
    ["Écho attendu", `Environ ${nombre(Math.round(p.echo_attendu))}`],
    ["Global Fishing Watch", GFW[p.gfw]],
  ];
  return [TITRES[p.reponse], lignes.map(([nom, valeur]) => [nom, lier(valeur)]), lier(explication(p, annonces)), lier(PHRASES[p.reponse])];
}

export const SOURCES = { "non-vus": { type: "geojson", data: { type: "FeatureCollection", features: [] } } };

/** Une croix : quelque chose devrait être là. Jaune si le radar aurait dû le voir, grise si je ne conclus pas. */
export const COUCHE = {
  id: "non-vus",
  type: "symbol",
  source: "non-vus",
  layout: {
    "icon-image": ["case", ["==", ["get", "reponse"], "absent"], "croix-signal", "croix-gris"],
    "icon-allow-overlap": true,
  },
};

export function croix(couleur, nom) {
  const taille = 32;
  const toile = document.createElement("canvas");
  toile.width = toile.height = taille;
  const dessin = toile.getContext("2d");
  dessin.lineCap = "round";
  for (const [trait, epaisseur] of [[couleur("mer"), 9], [couleur(nom), 4.5]]) {
    dessin.strokeStyle = trait;
    dessin.lineWidth = epaisseur;
    dessin.beginPath();
    dessin.moveTo(8, 8);
    dessin.lineTo(24, 24);
    dessin.moveTo(24, 8);
    dessin.lineTo(8, 24);
    dessin.stroke();
  }
  return dessin.getImageData(0, 0, taille, taille);
}

/** Pose les croix et remplit le menu, qui permet de les trouver sans souris. */
export function creerNonVus(carte, navires) {
  carte.getSource("non-vus").setData({
    type: "FeatureCollection",
    features: navires.map((p) => ({
      type: "Feature",
      properties: { id: p.id, reponse: p.reponse },
      geometry: { type: "Point", coordinates: [p.lon, p.lat] },
    })),
  });
  const menu = document.querySelector("select[name=non_vu]");
  for (const [reponse, titre] of Object.entries(GROUPES)) {
    const ici = navires.filter((p) => p.reponse === reponse);
    if (!ici.length) continue;
    const groupe = document.createElement("optgroup");
    groupe.label = titre;
    groupe.append(...ici.map((p) => new Option(`${TYPES_NAVIRES[p.type]}, ${nombre(p.longueur_m)} m`, p.id)));
    menu.append(groupe);
  }
  menu.closest(".rang").hidden = !navires.length;
  return menu;
}
