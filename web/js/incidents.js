// Les câbles abîmés en mer Baltique depuis 2023. Les textes et les sources sont dans donnees/incidents.json.
// Rien à voir avec les bateaux de la carte : ils datent de novembre 2026, et je les cache tant qu'une fiche d'incident est ouverte.

const SOURCE = "incidents";
const SOURCE_DU_LIEU = "incident_lieu";
export const COUCHE = "incidents";
export const COUCHES = ["incident-lieu", "incident-bord", "incidents-noms", COUCHE];
const ZOOM_DES_NOMS = 2.6; // comme les passages : sur le globe entier, les noms se marcheraient dessus
const VIDE = { type: "FeatureCollection", features: [] };

/** Quatre incidents sont dans le même golfe : de loin, la carte les rassemble en un seul rond avec leur nombre. */
export const sources = () => ({
  [SOURCE]: { type: "geojson", data: VIDE, cluster: true, clusterRadius: 26, clusterMaxZoom: 7 },
  [SOURCE_DU_LIEU]: { type: "geojson", data: VIDE },
});

export function couches(couleur) {
  return [
    { id: COUCHES[0], type: "fill", source: SOURCE_DU_LIEU, paint: { "fill-color": couleur("avion"), "fill-opacity": 0.14 } },
    {
      id: COUCHES[1],
      type: "line",
      source: SOURCE_DU_LIEU,
      paint: { "line-color": couleur("avion"), "line-width": 1.5, "line-dasharray": [3, 3] }, // en pointillés : le lieu est approximatif
    },
    { id: COUCHE, type: "symbol", source: SOURCE, layout: { "icon-image": "incident", "icon-allow-overlap": true } },
  ];
}

/**
 * Les dates, à part : carte.js les dessine sous les bateaux.
 * MapLibre place d'abord la couche du dessus : tous les ronds sont posés, puis les dates les évitent.
 */
export const noms = (couleur, police) => ({
  id: COUCHES[2],
  type: "symbol",
  source: SOURCE,
  layout: {
    "text-field": ["step", ["zoom"], "", ZOOM_DES_NOMS, ["case", ["has", "point_count"], ["concat", ["to-string", ["get", "point_count"]], " incidents\nde câbles"], ["get", "court"]]],
    "text-font": police,
    "text-size": 12,
    "text-variable-anchor": ["right", "left", "top", "bottom", "top-left", "top-right", "bottom-left", "bottom-right"],
    "text-radial-offset": 1.5, // assez loin de son propre rond pour pouvoir passer dessous ou dessus
    "text-justify": "auto",
  },
  paint: { "text-color": couleur("avion"), "text-halo-color": couleur("mer"), "text-halo-width": 1.5 },
});

/** Un rond sombre et un câble coupé en son milieu. */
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
    dessin.moveTo(cote * 13, 0);
    dessin.lineTo(cote * 4, 0);
    dessin.moveTo(cote * 4 - 2, 6); // les deux bouts de la coupure penchent du même côté
    dessin.lineTo(cote * 4 + 2, -6);
    dessin.stroke();
  }
  return dessin.getImageData(0, 0, taille, taille);
}

/** Le tour d'un cercle de « km » autour d'un point. Un degré de longitude rétrécit vers le nord. */
export function cercle([lon, lat], km) {
  const [enLon, enLat] = [km / (111.32 * Math.cos((lat * Math.PI) / 180)), km / 111.32];
  return Array.from({ length: 65 }, (_, n) => {
    const angle = ((n % 64) * 2 * Math.PI) / 64; // le dernier point est exactement le premier
    return [lon + enLon * Math.cos(angle), lat + enLat * Math.sin(angle)];
  });
}

/** Le cadre qui contient tous ces points : [ouest, sud, est, nord]. */
export function limites(points) {
  const [lons, lats] = [0, 1].map((n) => points.map((point) => point[n]));
  return [Math.min(...lons), Math.min(...lats), Math.max(...lons), Math.max(...lats)];
}

export const poser = (carte, incidents) =>
  carte.getSource(SOURCE).setData({
    type: "FeatureCollection",
    features: incidents.map(({ id, court, centre }) => ({ type: "Feature", properties: { id, court }, geometry: { type: "Point", coordinates: centre } })),
  });

/** Dessine le cercle de l'incident ouvert, ou l'efface. */
export const entourerLeLieu = (carte, incident) =>
  carte
    .getSource(SOURCE_DU_LIEU)
    .setData(incident ? { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [cercle(incident.centre, incident.rayon_km)] } } : VIDE);

/** Les incidents sous le doigt : un seul, ou tous ceux qu'un rond rassemble. */
export async function rassembles(carte, { properties }, incidents) {
  const ids = properties.cluster
    ? (await carte.getSource(SOURCE).getClusterLeaves(properties.cluster_id, incidents.length, 0)).map((point) => point.properties.id)
    : [properties.id];
  return incidents.filter(({ id }) => ids.includes(id));
}

export function texteDeLIncident(incident, verifie) {
  const jour = new Date(`${verifie}T12:00:00Z`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
  return [
    incident.nom,
    [["Sources relues le", jour]],
    `${incident.indice} Le cercle est mon estimation, assez large : la position exacte n'est pas publiée.`,
    `${incident.fait} ${incident.enquete} Les bateaux sont cachés : aucun n'est lié à cet incident.`,
    [
      ["Date", incident.quand],
      ["Lieu approximatif", incident.lieu],
      ["Enquête", incident.etat],
    ],
    incident.sources,
  ];
}

/** Le menu du panneau, pour y aller sans viser un rond. */
export function remplirLeMenu(incidents) {
  const menu = document.querySelector("select[name=incident]");
  menu.append(...incidents.map(({ id, court, nom }) => new Option(`${court} : ${nom}`, id)));
  menu.closest(".rang").hidden = !incidents.length;
  return menu;
}

/** Les incidents, ou rien si le fichier manque : la carte s'ouvre sans eux. */
export async function lireLesIncidents() {
  try {
    const reponse = await fetch("donnees/incidents.json");
    if (reponse.ok) return await reponse.json();
  } catch {
    // pas de connexion
  }
  return { verifie: "", incidents: [] };
}
