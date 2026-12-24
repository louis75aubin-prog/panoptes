// Les bases de lancement de la zone, reprises d'Orbitarium. Leur fiche renvoie vers lui, pour voir les satellites partis de là.
// Comme les ports, elles sont dessinées sous les bateaux.

import { nombre } from "./frise.js";

export const COUCHE = "bases";
const ZOOM_DES_NOMS = 3.4;

export const couches = (couleur, police) => [
  {
    id: COUCHE,
    type: "symbol",
    source: COUCHE,
    layout: {
      "icon-image": "base",
      "icon-allow-overlap": true,
      "icon-size": ["interpolate", ["linear"], ["zoom"], 1.5, 0.6, 4, 1],
      "text-field": ["step", ["zoom"], "", ZOOM_DES_NOMS, ["get", "nom"]],
      "text-font": police,
      "text-size": 11,
      "text-variable-anchor": ["left", "right", "top", "bottom"],
      "text-radial-offset": 1.4,
      "text-justify": "auto",
      "text-max-width": 9,
      "text-optional": true,
    },
    paint: { "text-color": couleur("terre-nom"), "text-halo-color": couleur("mer"), "text-halo-width": 1.3 },
  },
];

/** Une petite fusée : une pointe et deux ailerons. */
export function pictogramme(couleur) {
  const taille = 32;
  const toile = document.createElement("canvas");
  toile.width = toile.height = taille;
  const dessin = toile.getContext("2d");
  dessin.fillStyle = couleur("avion");
  dessin.strokeStyle = couleur("mer");
  dessin.lineWidth = 3;
  dessin.lineJoin = "round";
  dessin.beginPath();
  dessin.moveTo(16, 3);
  dessin.quadraticCurveTo(22, 9, 21, 17);
  dessin.lineTo(26, 27);
  dessin.lineTo(16, 23);
  dessin.lineTo(6, 27);
  dessin.lineTo(11, 17);
  dessin.quadraticCurveTo(10, 9, 16, 3);
  dessin.closePath();
  dessin.stroke();
  dessin.fill();
  return dessin.getImageData(0, 0, taille, taille);
}

export const poser = (carte, bases) =>
  carte.getSource(COUCHE).setData({
    type: "FeatureCollection",
    features: bases.map(({ id, nom, lieu }) => ({ type: "Feature", properties: { id, nom }, geometry: { type: "Point", coordinates: lieu } })),
  });

function resumer({ tirs, rates, de, a, en_mer: enMer }) {
  const ou = enMer ? " depuis la mer" : "";
  if (tirs === 1) return `Un seul tir vers l'espace${ou}, en ${de}${rates ? ", et il a raté" : ""}.`;
  const dont = rates ? `, dont ${nombre(rates)} raté${rates > 1 ? "s" : ""}` : "";
  return `${nombre(tirs)} tirs vers l'espace${ou}, de ${de} à ${a}${dont}.`;
}

export function texteDeLaBase(base, pris) {
  return [
    base.nom,
    [["Satellites lancés", nombre(base.satellites)], ["Compté le", pris]],
    "Une base n'a pas de lien avec les bateaux de la carte. Les chiffres viennent d'Orbitarium, qui les tire du catalogue GCAT de Jonathan McDowell.",
    `Base de lancement. ${resumer(base)}`,
    [
      ["Pays", base.pays],
      ["Satellites encore en orbite", nombre(base.en_orbite)],
    ],
    { nom: "GCAT, Jonathan McDowell", url: "https://planet4589.org/space/gcat/" },
  ];
}

/** Le bouton de la fiche. Une base dont plus rien ne tourne ne promet pas de satellites. */
export const lienDeLaBase = ({ id, en_orbite: enOrbite }) => ({
  nom: enOrbite ? "Voir ses satellites" : "Voir ses tirs",
  adresse: `../orbitarium/#base=${id}`,
});

export function remplirLeMenu(bases) {
  const menu = document.querySelector("select[name=base]");
  menu.append(...bases.toSorted((a, b) => a.nom.localeCompare(b.nom, "fr")).map(({ id, nom }) => new Option(nom, id)));
  menu.closest(".rang").hidden = !bases.length;
  return menu;
}

/** Les bases, ou rien si le fichier manque : la carte s'ouvre sans elles. */
export async function lireLesBases() {
  try {
    const reponse = await fetch("donnees/bases.json");
    if (reponse.ok) return await reponse.json();
  } catch {
    // pas de connexion
  }
  return { pris: "", bases: [] };
}
