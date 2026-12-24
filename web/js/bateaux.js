// Les bateaux vus par les satellites radar, une journée entière : les points, la phrase du haut et la fiche d'un bateau.
// Les détections viennent de Global Fishing Watch. Les miennes, en vert, sont dessinées dans carte.js.

import { TYPES_NAVIRES } from "./enquete.js";
import { heure, nombre } from "./frise.js";

export const COUCHES = ["navires-ais", "navires-sans"]; // dans cet ordre : l'orange passe par-dessus le bleu

const selonZoom = (...paires) => ["interpolate", ["linear"], ["zoom"], ...paires];

/** Bleu : un signal AIS est associé. Orange, plus gros et cerclé de sombre : aucun. */
export function couches(couleur) {
  const points = (id, avecAis, nomCouleur, rayon, bord) => ({
    id,
    type: "circle",
    source: "navires",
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

/** La phrase du haut. Les nombres viennent du fichier de la journée, jamais d'ici. */
export function resumer(navires, jour) {
  if (!navires) return "Pas de bateaux vus depuis l'espace ce jour-là.";
  const quand = new Date(`${jour}T12:00:00Z`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", timeZone: "UTC" });
  const { avec_ais: avec, sans_ais: sans } = navires;
  return `${nombre(avec + sans)} bateaux vus depuis l'espace le ${quand}. ${nombre(sans)} ne sont reliés à aucun signal.`;
}

export function texteDuBateau(p) {
  return [
    p.ais ? "Bateau relié à un signal" : "Bateau sans signal associé",
    [
      ["Longueur", "Estimée sur l'image radar"],
      ["Détecté par", "Global Fishing Watch"],
    ],
    p.ais
      ? "Panoptès ne garde pas l'identité des navires."
      : "Le signal AIS est obligatoire pour les grands navires de commerce, pas pour les petits bateaux ni les navires militaires. " +
        "Il peut aussi être mal reçu, ou relié au mauvais bateau.",
    p.ais
      ? "Son signal AIS, la position qu'il envoie par radio, correspond à ce que le satellite a vu."
      : "« Sans signal » ne veut pas dire suspect : un petit bateau n'est pas obligé d'émettre, et un signal peut être manqué.",
    [
      ["Type", TYPES_NAVIRES[p.type]],
      ["Longueur", `${nombre(p.longueur_m)} m`],
      ["Heure", `${heure(p.minute)} UTC`],
    ],
  ];
}
