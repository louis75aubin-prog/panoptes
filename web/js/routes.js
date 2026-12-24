// Les routes des cargos, calculées avec les détections de tous les jours (panoptes.routes). Des traînées discrètes, éteintes au départ.

import { periode } from "./bateaux.js";
import { nombre } from "./frise.js";

export const COUCHE = "routes";

/** niveau : 1, 2 ou 3, du tiers des routes le moins fréquenté au tiers le plus fréquenté. */
export const couches = (couleur) => [
  {
    id: COUCHE,
    type: "line",
    source: COUCHE,
    layout: { "line-join": "round", visibility: "none" },
    paint: {
      "line-color": couleur("mer-nom"),
      // De près, la traînée s'élargit et pâlit : une route est connue à une dizaine de kilomètres près, pas au trait.
      "line-width": ["interpolate", ["exponential", 1.6], ["zoom"], 2, ["+", 1, ["get", "niveau"]], 5, ["+", 4, ["*", 3, ["get", "niveau"]]], 8, ["+", 30, ["*", 6, ["get", "niveau"]]]],
      "line-blur": ["interpolate", ["exponential", 1.6], ["zoom"], 2, 1.5, 5, 6, 8, 34],
      "line-opacity": ["interpolate", ["linear"], ["zoom"], 4, ["match", ["get", "niveau"], 1, 0.35, 2, 0.45, 0.6], 8, 0.3],
    },
  },
];

/** Ce que valent ces routes, dit simplement. Les nombres viennent du fichier. */
export function resumer({ premier, dernier, cargos, essai }) {
  const sur = (part) => `${Math.round(100 * part)} %`;
  return (
    `Calculées avec ${nombre(cargos)} détections de cargos, ${periode(premier, dernier)}. Ce n'est pas une carte officielle : il en manque là où peu de cargos ont été vus. ` +
    `Testé : je les trace avec un jour sur deux, et ${sur(essai.dessus)} des cargos des autres jours sont à moins de ${essai.pres_km} km d'une route. Des points jetés au hasard en mer y seraient ${sur(essai.hasard)} du temps.`
  );
}

/** Le fichier n'est lu qu'à la première demande : la plupart des visites ne l'allument pas. */
export async function allumer(carte) {
  const reponse = await fetch("donnees/routes.geojson");
  if (!reponse.ok) throw new Error("Les routes des cargos n'ont pas pu être chargées. Vérifie ta connexion.");
  const lues = await reponse.json();
  carte.getSource(COUCHE).setData(lues);
  return lues.bilan;
}
