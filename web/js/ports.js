// Une vingtaine de grands ports : un petit point, un nom, et une fiche. Les textes et les comptes sont dans donnees/ports.json.
// Les points et les noms sont dessinés sous les bateaux : ils ne peuvent pas en cacher un.

import { periode } from "./bateaux.js";
import { nombre } from "./frise.js";
import { cercle } from "./incidents.js";

export const COUCHES = ["ports-cercle", "ports", "ports-noms"];
export const SOURCES = ["port_cercle", "ports"];
const VIDE = { type: "FeatureCollection", features: [] };
const PEU = 15; // en dessous, le nombre surprend : la fiche explique qu'il ne veut pas dire « pas de bateaux »

// Le nom s'écrit du côté de la terre, à trois places possibles. À droite du point, c'est sa gauche (« left ») qui y est accrochée.
export const PLACES = {
  est: ["left", [0.6, 0], "bottom-left", [0.4, -0.2], "top-left", [0.4, 0.2]],
  ouest: ["right", [-0.6, 0], "bottom-right", [-0.4, -0.2], "top-right", [-0.4, 0.2]],
  nord: ["bottom", [0, -0.4], "bottom-left", [0.3, -0.3], "bottom-right", [-0.3, -0.3]],
  sud: ["top", [0, 0.4], "top-left", [0.3, 0.3], "top-right", [-0.3, 0.3]],
};

export function couches(couleur, police) {
  return [
    { id: COUCHES[0], type: "line", source: SOURCES[0], paint: { "line-color": couleur("avion"), "line-width": 1.5, "line-opacity": 0.85 } },
    {
      id: COUCHES[1],
      type: "circle",
      source: SOURCES[1],
      paint: {
        "circle-color": couleur("mer"),
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 1.5, 1.2, 3, 2.2, 6, 4],
        "circle-stroke-color": couleur("avion"),
        "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 1.5, 0.8, 5, 1.6],
        "circle-pitch-alignment": "map",
      },
    },
    {
      id: COUCHES[2],
      type: "symbol",
      source: SOURCES[1],
      layout: {
        // De loin, aucun nom. Puis les plus grands ports, et tous quand on s'approche.
        "text-field": ["step", ["zoom"], "", 2.6, ["case", ["==", ["get", "rang"], 1], ["get", "nom"], ""], 4.2, ["get", "nom"]],
        "text-font": police,
        "text-size": ["interpolate", ["linear"], ["zoom"], 3, 11, 6, 13],
        "text-variable-anchor-offset": ["match", ["get", "cote"], ...Object.entries(PLACES).flatMap(([cote, places]) => [cote, ["literal", places]]), ["literal", PLACES.est]],
        "text-justify": "auto",
        "text-max-width": 9,
        "symbol-sort-key": ["get", "rang"],
      },
      paint: { "text-color": couleur("avion"), "text-halo-color": couleur("mer"), "text-halo-width": 1.3 },
    },
  ];
}

export const poser = (carte, ports) =>
  carte.getSource(SOURCES[1]).setData({
    type: "FeatureCollection",
    features: ports.map(({ id, nom, rang, cote, lieu }) => ({ type: "Feature", properties: { id, nom, rang, cote }, geometry: { type: "Point", coordinates: lieu } })),
  });

/** Dessine le cercle où je compte, autour du port ouvert, ou l'efface. */
export const entourerLePort = (carte, port, km) =>
  carte.getSource(SOURCES[0]).setData(port ? { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: cercle(port.lieu, km) } } : VIDE);

export function texteDuPort(port, { premier, dernier, jours, rayon_km: rayon }) {
  const total = port.avec_ais + port.sans_ais;
  return [
    port.nom,
    [
      ["Sans signal", nombre(port.sans_ais)],
      ["Satellite passé", `${port.jours_vus} jour${port.jours_vus > 1 ? "s" : ""} sur ${jours}`],
      ["Mer dans le cercle", `${Math.round(100 * port.part_mer)} %`],
      ["Jours", periode(premier, dernier)],
      ["Compté par", "Global Fishing Watch"],
    ],
    `Je compte dans le cercle blanc, à moins de ${rayon} km du port, et j'additionne les ${jours} jours, même quand la carte n'en montre qu'un. À moins de 1 km des côtes, ces données n'existent pas : les bateaux à quai n'y sont donc pas. ` +
      "Un même navire peut être compté plusieurs fois. Ne compare pas deux ports : le satellite ne les regarde pas aussi souvent.",
    `${port.phrase} Tout près des côtes, beaucoup de bateaux ne sont pas comptés${total < PEU ? " : ce petit nombre ne veut pas dire qu'il n'y en a pas" : ""}.`,
    [
      ["Pays", port.pays],
      [`À moins de ${rayon} km en ${jours} jours`, `${nombre(total)} détection${total > 1 ? "s" : ""}`],
    ],
    port.source,
  ];
}

/** Le menu du panneau, pour y aller sans viser un point. */
export function remplirLeMenu(ports) {
  const menu = document.querySelector("select[name=port]");
  menu.append(...ports.toSorted((a, b) => a.nom.localeCompare(b.nom, "fr")).map(({ id, nom }) => new Option(nom, id)));
  menu.closest(".rang").hidden = !ports.length;
  return menu;
}

/** Les ports, ou rien si leurs comptes manquent ou s'arrêtent un autre jour que la carte. */
export async function lireLesPorts(jourDeLaCarte) {
  try {
    const reponse = await fetch("donnees/ports.json");
    const lus = reponse.ok ? await reponse.json() : null;
    if (lus?.dernier === jourDeLaCarte) return lus;
  } catch {
    // pas de connexion : la carte s'ouvre sans eux
  }
  return { ports: [] };
}
