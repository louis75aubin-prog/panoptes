// Les 7 passages de la vue « Bateaux » : 6 détroits et le canal de Suez. Les textes et les comptes sont dans donnees/detroits.json.
// Rien à voir avec passage.js, qui fait passer d'Orbitarium à Panoptès, ni avec les passages du satellite.

import { periode } from "./bateaux.js";
import { nombre } from "./frise.js";

export const COUCHES = ["detroits-cadre", "detroits", "detroits-noms"];
export const SOURCES = ["detroits_cadres", "detroits"];
const ZOOM_DU_CADRE = 4.7; // de loin, un rond. De près, il laisse la place au cadre où je compte.

export function couches(couleur) {
  return [
    {
      id: COUCHES[0],
      type: "line",
      source: SOURCES[0],
      minzoom: ZOOM_DU_CADRE,
      paint: { "line-color": couleur("avion"), "line-width": 1.5, "line-opacity": 0.85 },
    },
    {
      id: COUCHES[1],
      type: "symbol",
      source: SOURCES[1],
      maxzoom: ZOOM_DU_CADRE,
      layout: {
        "icon-image": "detroit",
        "icon-allow-overlap": true, // les noms, eux, l'évitent
      },
    },
  ];
}

/** Les noms, à part : carte.js les dessine sous les bateaux. */
export const noms = (couleur, police) => ({
  id: COUCHES[2],
  type: "symbol",
  source: SOURCES[1],
  maxzoom: ZOOM_DU_CADRE,
  layout: {
    "text-field": ["step", ["zoom"], "", 2.6, ["get", "court"]], // sur le globe entier, les noms se marcheraient dessus
    "text-font": police,
    "text-size": 12,
    "text-variable-anchor": ["left", "right", "top", "bottom", "top-left", "top-right", "bottom-left", "bottom-right"], // huit places autour du rond, pour en trouver une sans bateau
    "text-radial-offset": 1.5, // assez loin de son propre rond pour ne pas le toucher
    "text-justify": "auto",
  },
  paint: { "text-color": couleur("avion"), "text-halo-color": couleur("mer"), "text-halo-width": 1.5 },
});

/** Un rond sombre et deux rives : le signe des cartes pour un passage étroit. */
export function pictogramme(couleur) {
  const taille = 44;
  const toile = document.createElement("canvas");
  toile.width = toile.height = taille;
  const dessin = toile.getContext("2d");
  dessin.translate(taille / 2, taille / 2);
  dessin.fillStyle = couleur("mer");
  dessin.strokeStyle = couleur("avion");
  dessin.lineWidth = 3;
  dessin.beginPath();
  dessin.arc(0, 0, 19, 0, 2 * Math.PI);
  dessin.fill();
  dessin.stroke();
  dessin.lineCap = "round";
  for (const cote of [-1, 1]) {
    dessin.beginPath();
    dessin.moveTo(cote * 9, -9);
    dessin.quadraticCurveTo(cote * -1, 0, cote * 9, 9);
    dessin.stroke();
  }
  return dessin.getImageData(0, 0, taille, taille);
}

/** Les ronds et les cadres, prêts à poser sur la carte. */
export function dessins(detroits) {
  const collection = (forme) => ({
    type: "FeatureCollection",
    features: detroits.map(({ id, court, limites }) => ({ type: "Feature", properties: { id, court }, geometry: forme(...limites) })),
  });
  return {
    [SOURCES[0]]: collection((o, s, e, n) => ({ type: "LineString", coordinates: [[o, s], [e, s], [e, n], [o, n], [o, s]] })),
    [SOURCES[1]]: collection((o, s, e, n) => ({ type: "Point", coordinates: [(o + e) / 2, (s + n) / 2] })),
  };
}

/** Ce que j'ai compté dans un cadre, un seul jour ou depuis le premier. « part » : la mer du cadre que le satellite a regardée. */
export function compter({ comptes }, jours, premier, dernier) {
  const [debut, fin] = [premier, dernier].map((jour) => jours.indexOf(jour));
  const montres = comptes.slice(debut, fin + 1);
  const somme = (nom) => montres.reduce((total, jour) => total + jour[nom], 0);
  const [avec, sans] = [somme("avec_ais"), somme("sans_ais")];
  return { total: avec + sans, sans, part: comptes[fin][debut === fin ? "part_regardee" : "part_regardee_depuis"] };
}

const pasVu = ({ total, part }) => total + part === 0;
const enListe = (mots) => new Intl.ListFormat("fr").format(mots);

export function texteDuDetroit(detroit, jours, premier, dernier) {
  const compte = compter(detroit, jours, premier, dernier);
  const passages = jours.filter((jour) => !pasVu(compter(detroit, jours, jour, jour)));
  const s = passages.length > 1 ? "s" : "";
  const numeros = `le${s} ${enListe(passages.map((jour) => String(Number(jour.slice(8)))))}`;
  const quand = periode(premier, dernier).replace(/^le /, "").replace(/^du/, "Du");
  return [
    detroit.nom,
    [
      ["Satellite passé", `${passages.length} jour${s} sur ${jours.length} : ${numeros}`],
      ["Compté par", "Global Fishing Watch"],
    ],
    "Je compte dans le cadre blanc, sauf à moins de 1 km des côtes, où ces données n'existent pas. " +
      "Un même navire peut être compté plusieurs fois, et pas de passage du satellite ne veut pas dire pas de navire.",
    detroit.phrases.join(" "),
    pasVu(compte)
      ? [
          [quand, "Satellite pas passé"],
          ["Il est passé", numeros],
        ]
      : [
          [quand, `${nombre(compte.total)} détection${compte.total > 1 ? "s" : ""}`],
          ["Sans signal", nombre(compte.sans)],
          ["Mer regardée", `${Math.round(100 * compte.part)} %`],
        ],
    detroit.source,
  ];
}

/** Le menu du panneau, pour y aller sans viser un rond. */
export function remplirLeMenu(detroits) {
  const menu = document.querySelector("select[name=detroit]");
  menu.append(...detroits.map(({ id, nom }) => new Option(nom, id)));
  menu.closest(".rang").hidden = !detroits.length;
  return menu;
}

/** Les passages, ou rien si leurs comptes manquent ou s'arrêtent un autre jour que la carte. */
export async function lireLesDetroits(jourDeLaCarte) {
  try {
    const reponse = await fetch("donnees/detroits.json");
    const lus = reponse.ok ? await reponse.json() : null;
    if (lus?.jours.at(-1) === jourDeLaCarte) return lus;
  } catch {
    // pas de connexion : la carte s'ouvre sans eux
  }
  return { jours: [], detroits: [] };
}
