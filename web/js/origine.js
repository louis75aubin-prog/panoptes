// Les zones d'où vient probablement le brouillage GPS. Jamais un point : la fiche ne montre aucun centre.

import { duree, lier } from "./enquete.js";
import { nombre } from "./frise.js";

/** Combien de fois sur 100 une zone comme celles-ci contenait le faux brouilleur, dans les essais. */
export const justesse = ({ total }) => Math.round((100 * total.justes_80) / total.zones);

/** Le bilan de la journée, en phrases. */
export function resumer({ foyers, fragiles }) {
  const pistes = fragiles === 1 ? "Une autre piste change" : `${nombre(fragiles)} autres pistes changent`;
  const reste = fragiles ? ` ${pistes} trop selon les avions choisis : je ne ${fragiles === 1 ? "la" : "les"} montre pas.` : "";
  if (!foyers.length) return lier(`Aucune zone d'origine assez sûre ce jour-là.${reste}`);
  const zones = foyers.length === 1 ? "la zone" : `les ${nombre(foyers.length)} zones`;
  return lier(`En jaune, ${zones} d'où vient probablement le brouillage. C'est large exprès : je ne connais pas l'endroit exact.${reste}`);
}

/** Ce que dit la fiche d'une zone : un titre, des lignes, une explication et la phrase du haut. */
export function texteDeLaZone(zone, origines, caseSousLeClic) {
  const lignes = [
    ["La zone touche", zone.lieux.join(", ")],
    ["Largeur", `Environ ${nombre(zone.largeur_km)} km`],
    ["GPS perdus", `1 par ${duree(Math.max(1, Math.round((zone.heures / zone.pertes) * 60)))} de vol`],
    ["En région calme", `Moins d'1 par ${nombre(origines.heures_par_perte_normale)} h`],
    ["Retrouvée", `${zone.retrouve} fois sur ${origines.controles}`],
  ];
  if (zone.part_sans_avions >= 0.5) lignes.push(["Avions dedans", "Presque aucun"]);
  if (caseSousLeClic?.temoins) {
    lignes.push(["Sous ton clic", `${nombre(caseSousLeClic.touches)} avions touchés sur ${nombre(caseSousLeClic.temoins)}`]);
  }
  const mesure = origines.essais ? ` Avec de faux brouilleurs, ce genre de zone est juste ${justesse(origines.essais)} fois sur 100.` : "";
  return [
    "Origine probable",
    lignes.map(([nom, valeur]) => [nom, lier(valeur)]),
    lier(`La zone ne dit pas qui brouille.${mesure}`),
    lier("Le brouilleur serait quelque part dedans, pas forcément au milieu."),
  ];
}

export const couches = (couleur) => [
  {
    id: "origines-fond",
    type: "fill",
    source: "gps_origines",
    paint: { "fill-color": couleur("signal"), "fill-opacity": 0.16 },
  },
  {
    id: "origines-bord",
    type: "line",
    source: "gps_origines",
    layout: { "line-join": "round" },
    // En pointillés : le bord n'est pas une vraie frontière.
    paint: { "line-color": couleur("signal"), "line-width": 2, "line-dasharray": [2, 1.5] },
  },
];
