// Les détections des satellites radar : les points, la phrase du haut et la fiche d'un point.
// On dit « détections » : un même navire peut être vu plusieurs fois. La lecture jour par jour est dans jours.js.
// Les détections viennent de Global Fishing Watch. Les miennes, en vert, sont dessinées dans carte.js.

import { TYPES_NAVIRES } from "./enquete.js";
import { heure, nombre } from "./frise.js";

export const COUCHES = ["navires-ais", "navires-sans"]; // dans cet ordre : l'orange passe par-dessus le bleu

const selonZoom = (...paires) => ["interpolate", ["linear"], ["zoom"], ...paires];

/**
 * Plusieurs jours à la fois : des points petits, et de la même taille pour les deux couleurs.
 * Sinon l'orange, plus gros, couvre la mer entière alors qu'il ne compte que pour un tiers des détections.
 */
export const PLUSIEURS_JOURS = { "circle-radius": selonZoom(1.5, 0.7, 3, 1.2, 5, 2.8, 8, 5.5), "circle-stroke-width": selonZoom(4, 0, 6, 1) };

/** Bleu : un signal AIS est associé. Orange, plus gros et cerclé de sombre : aucun. Sans « jour », c'est celui de la carte. */
export function couches(couleur, jour = "") {
  const suite = jour && `-${jour}`;
  const points = (nom, avecAis, nomCouleur, rayon, bord) => ({
    id: nom + suite,
    type: "circle",
    source: `navires${suite}`,
    filter: ["==", ["get", "ais"], avecAis],
    paint: {
      "circle-color": couleur(nomCouleur),
      "circle-radius": rayon,
      "circle-stroke-color": couleur("mer"),
      "circle-stroke-width": bord,
      "circle-pitch-alignment": "map",
    },
  });
  return [
    points(COUCHES[0], true, "navire", selonZoom(1.5, 1.4, 3, 2, 5, 3.4, 8, 5.5), selonZoom(4, 0, 5, 1)),
    points(COUCHES[1], false, "sans-ais", selonZoom(1.5, 1.6, 3, 2.3, 5, 4.2, 8, 7), selonZoom(2, 0.3, 5, 1.2)),
  ];
}

/**
 * La place des points, invisible. MapLibre ne sait pas qu'un rond est là quand il pose un nom : il ne voit que les images.
 * Chaque bateau reçoit donc une petite image transparente, et les noms s'écartent. Ils sont aussi dessinés dessous (carte.js).
 */
export const COUCHE_PLACE = "navires-place";
export const place = (jour = "") => {
  const suite = jour && `-${jour}`;
  return {
    id: COUCHE_PLACE + suite,
    type: "symbol",
    source: `navires${suite}`,
    layout: { "icon-image": "place", "icon-allow-overlap": true, "icon-padding": 1, "icon-size": selonZoom(1.5, 0.7, 3, 1, 5, 2, 8, 3.2) },
    paint: { "icon-opacity": 0 },
  };
};
export const IMAGE_PLACE = { width: 4, height: 4, data: new Uint8Array(4 * 4 * 4) };

const enLettres = (jour, forme) => new Date(`${jour}T12:00:00Z`).toLocaleDateString("fr-FR", { ...forme, timeZone: "UTC" });

/** « le 24 novembre », ou « du 13 au 24 novembre » si la carte montre plusieurs jours. */
export function periode(premier, dernier = premier, annee = {}) {
  const fin = enLettres(dernier, { day: "numeric", month: "long", ...annee });
  if (premier === dernier) return `le ${fin}`;
  const memeMois = premier.slice(0, 7) === dernier.slice(0, 7);
  return `du ${enLettres(premier, { day: "numeric", ...(!memeMois && { month: "long" }) })} au ${fin}`;
}

/** La phrase du haut. Les nombres viennent des fichiers de données, jamais d'ici. */
export function resumer(navires, premier, dernier = premier) {
  if (!navires) return "Pas de détections depuis l'espace ce jour-là.";
  const { avec_ais: avec, sans_ais: sans } = navires;
  const ou = premier === dernier ? " depuis l'espace" : ""; // la phrase tient toujours sur deux lignes
  return `${nombre(avec + sans)} détections${ou} ${periode(premier, dernier)}. ${nombre(sans)} ne sont reliées à aucun signal.`;
}

export function texteDuBateau(p, jour) {
  return [
    p.ais ? "Détection reliée à un signal" : "Détection sans signal associé",
    [
      ["Longueur", "Estimée sur l'image radar"],
      ["Détecté par", "Global Fishing Watch"],
    ],
    p.ais
      ? "Panoptès ne garde pas l'identité des navires : le même peut apparaître un autre jour."
      : "Le signal AIS est obligatoire pour les grands navires de commerce, pas pour les petits bateaux ni les navires militaires. " +
        "Il peut aussi être mal reçu, ou relié au mauvais bateau.",
    p.ais
      ? "Son signal AIS, la position qu'il envoie par radio, correspond à ce que le satellite a vu."
      : "« Sans signal » ne veut pas dire suspect : un petit bateau n'est pas obligé d'émettre, et un signal peut être manqué.",
    [
      ["Type", TYPES_NAVIRES[p.type]],
      ["Longueur", `${nombre(p.longueur_m)} m`],
      [enLettres(jour, { day: "numeric", month: "long" }), `${heure(p.minute)} UTC`],
    ],
  ];
}
