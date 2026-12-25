// Dessine le globe et relie les trois choix, le panneau, la frise et la démo.

import { AttributionControl, Map as Carte, NavigationControl } from "../vendor/maplibre-gl/maplibre-gl.mjs";
import { COUCHES as COUCHES_AILLEURS, couches as couchesDAilleurs, tableauDuTest, texteDuNavire, texteDuTest } from "./ailleurs.js";
import { chargeur } from "./avions.js";
import {
  COUCHE as COUCHE_BASES,
  couches as couchesDesBases,
  lienDeLaBase,
  lireLesBases,
  pictogramme as pictogrammeDeBase,
  poser as poserLesBases,
  remplirLeMenu as remplirLeMenuDesBases,
  texteDeLaBase,
} from "./bases.js";
import { COUCHE_PLACE, couches as couchesDesBateaux, IMAGE_PLACE, periode, place as placeDesBateaux, resumer as resumerLesBateaux, texteDuBateau } from "./bateaux.js";
import { barresParHeure, caseIci, couches as couchesDuBrouillage, remplirLeMenu, resumer as resumerGps, texteDeLaCase } from "./brouillage.js";
import { autour, creerDemo, ZOOM_MAX } from "./demo.js";
import {
  couches as couchesDesDetroits,
  COUCHES as COUCHES_DETROITS,
  dessins as dessinsDesDetroits,
  lireLesDetroits,
  noms as nomsDesDetroits,
  pictogramme,
  remplirLeMenu as remplirLeMenuDesDetroits,
  SOURCES as SOURCES_DETROITS,
  texteDuDetroit,
} from "./detroits.js";
import { couches as couchesDesEnquetes, creerEnquetes, lier, losange, SOURCES as SOURCES_ENQUETES } from "./enquete.js";
import { creerFeuille } from "./feuille.js";
import { creerFiche, SOURCES_CABLES, texteAvion, texteCable, textePanoptes, texteSansDonnees, TYPES_CABLES } from "./fiche.js";
import { creerFrise, heure } from "./frise.js";
import {
  cercle,
  COUCHE as COUCHE_INCIDENTS,
  COUCHES as COUCHES_INCIDENTS,
  couches as couchesDesIncidents,
  entourerLeLieu,
  limites as limitesDes,
  lireLesIncidents,
  noms as nomsDesIncidents,
  pictogramme as pictogrammeDIncident,
  poser as poserLesIncidents,
  rassembles,
  remplirLeMenu as remplirLeMenuDesIncidents,
  sources as sourcesDesIncidents,
  texteDeLIncident,
} from "./incidents.js";
import { COUCHE_GRIS, creerJours, jourDuPoint, SOURCE_GRIS } from "./jours.js";
import { couches as couchesDesOrigines, resumer as resumerOrigines, texteDeLaZone } from "./origine.js";
import { COUCHE as COUCHE_NON_VUS, creerNonVus, croix, resumer as resumerPositions, SOURCES as SOURCES_NON_VUS, texteNonVu } from "./positions.js";
import {
  couches as couchesDesPorts,
  COUCHES as COUCHES_PORTS,
  entourerLePort,
  lireLesPorts,
  poser as poserLesPorts,
  remplirLeMenu as remplirLeMenuDesPorts,
  SOURCES as SOURCES_PORTS,
  texteDuPort,
} from "./ports.js";
import { allumer as allumerLesRoutes, COUCHE as COUCHE_ROUTES, couches as couchesDesRoutes, resumer as resumerLesRoutes } from "./routes.js";
import { ANNEE as ANNEE_DE_LA_TERRE, couches as couchesDuSatellite, lireLeSatellite, sources as sourcesDuSatellite } from "./satellite.js";

// Les couleurs sont écrites une seule fois, dans style.css.
const couleur = (nom) => getComputedStyle(document.documentElement).getPropertyValue(`--${nom}`).trim();
// La carte écrit ses noms avec la police du système, comme le reste de la page.
const POLICE = ["-apple-system", "BlinkMacSystemFont", "Helvetica Neue", "Arial"];
const VIDE = { type: "FeatureCollection", features: [] };

const VIDE_GEOJSON = { type: "geojson", data: VIDE };

const COUCHES_PANOPTES = ["panoptes-ais", "panoptes-sans"];
const COUCHES_CABLES = Object.keys(SOURCES_CABLES).flatMap((source) =>
  Object.keys(TYPES_CABLES).map((type) => ({ id: `cable-${type}-${source}`, source, type })),
);

// Les trois choix de l'accueil. Chacun n'affiche que ses couches ; « Tout voir » suit les interrupteurs.
const VUES = {
  demo: ["signaux"], // la démo ajoute et retire elle-même le reste
  bateaux: ["navires_ais", "navires_sans", "gris_mer", "detroits", "incidents", "ports", "bases"], // et les routes, si on les allume
  enquetes: ["signaux", "cadres", "ailleurs"], // on y vient par le bouton posé sur la carte : les cadres verts n'apparaissent que là
  image: ["panoptes_ais", "panoptes_sans"], // ce que SENTINEL-1D a repéré : on y vient par sa fiche dans Orbitarium
  gps: ["brouillage", "gps_gris", "origines"],
  tout: null,
};
// Ce que montrent les vues simples se charge en premier. Les câbles et le reste, plus lourds, attendent leur tour.
const DABORD = ["navires", "gris_mer", "panoptes", "panoptes_bord", "noms", "frontieres", "zone", "gps_brouillage", "gps_gris", "gps_origines"];
const ANCIENS_NOMS = { disparus: "bateaux" }; // les liens déjà partagés doivent toujours s'ouvrir
const DEMO_VUE = "panoptes-demo-vue"; // la démo se lance à la première visite seulement
const ZONE_PAR_DEFAUT = { center: [20, 44], zoom: 2.4 };
const SANS_MARGE = { top: 0, left: 0, right: 0, bottom: 0 };
const TERRE_MAX_MS = 2500; // l'image satellite met trop de temps : on montre la carte sans l'attendre
const SOUS_LES_BOUTONS = { top: 56, left: 24, right: 60, bottom: 24 }; // un lieu cadré ne va ni sous « Espace | Mer », ni sous le zoom
const DOIGT_PX = 8; // autour d'un rond, pour ne pas devoir viser juste
const LIEUX = ["ailleurs", "detroit", "incident", "port", "base"]; // leur fiche s'ouvre de près : la fermer ramène à l'Europe
const ZOOM_DE_LA_CARTE = 9; // au-delà, le trait de côte simplifié serait faux

// --- Style de la carte ---

/** Des rayures grises. Celles du ciel et de la mer penchent en sens contraire. */
function hachures(sens) {
  const taille = 16;
  const toile = document.createElement("canvas");
  toile.width = toile.height = taille;
  const dessin = toile.getContext("2d");
  dessin.strokeStyle = couleur("gris");
  dessin.lineWidth = 1.5;
  if (sens === "mer") dessin.transform(-1, 0, 0, 1, taille, 0);
  for (const decalage of [-taille, 0, taille]) {
    dessin.moveTo(decalage, taille);
    dessin.lineTo(decalage + taille, 0);
  }
  dessin.stroke();
  return dessin.getImageData(0, 0, taille, taille);
}

const geojson = (fichier, attribution) => ({ type: "geojson", data: `donnees/${fichier}.geojson`, attribution });
const selonZoom = (...paires) => ["interpolate", ["linear"], ["zoom"], ...paires];

/** Plein : un signal AIS a été associé. Anneau vide : aucun. */
function points(id, source, nomCouleur, avecAis) {
  return {
    id,
    type: "circle",
    source,
    ...(source !== "ailleurs" && { filter: ["==", ["get", "ais"], avecAis] }),
    paint: {
      "circle-color": avecAis ? couleur(nomCouleur) : "transparent",
      "circle-radius": selonZoom(1.5, 1.1, 3, 1.7, 5, 3, 8, 5),
      "circle-stroke-color": avecAis ? couleur("mer") : couleur(nomCouleur),
      "circle-stroke-width": avecAis ? selonZoom(4, 0, 5, 1) : selonZoom(2, 0.8, 5, 1.6),
      "circle-pitch-alignment": "map",
    },
  };
}

function styleDeLaCarte(avecNavires, avecPanoptes, avecGps, avecOrigines, avecAilleurs, annee, satellite) {
  const nomsDe = (genre, rangMax, peinture, disposition) => ({
    id: `noms-${genre}`,
    type: "symbol",
    source: "noms",
    // Les petits pays n'ont leur nom que lorsqu'on s'approche.
    filter: ["all", ["==", ["get", "genre"], genre], ["<=", ["get", "rang"], rangMax]],
    layout: {
      "text-field": ["get", "nom"],
      "text-font": POLICE,
      "text-max-width": 7,
      // Le nom peut monter ou descendre d'une ligne pour laisser la place à un bateau. Plus loin, il désignerait un autre endroit.
      "text-variable-anchor-offset": ["center", [0, 0], "top", [0, 0.2], "bottom", [0, -0.2]],
      ...disposition,
    },
    paint: { "text-halo-width": 1.5, ...peinture },
  });

  return {
    version: 8,
    projection: { type: "globe" },
    sky: {
      "sky-color": couleur("espace"),
      "horizon-color": couleur("mer-claire"),
      "atmosphere-blend": selonZoom(0, 0.7, 5, 0.4, 7, 0),
    },
    sources: {
      ...sourcesDuSatellite(satellite),
      terre: geojson("fond/terre", "Natural Earth"),
      lacs: geojson("fond/lacs"),
      frontieres: geojson("fond/frontieres"),
      noms: geojson("fond/noms"),
      zone: geojson("fond/zone"),
      gris: geojson("gris_ciel"),
      gps_brouillage: avecGps ? geojson("gps_brouillage") : VIDE_GEOJSON,
      gps_gris: avecGps ? geojson("gps_gris") : VIDE_GEOJSON,
      gps_origines: avecOrigines ? geojson("gps_origines") : VIDE_GEOJSON,
      masquees: geojson("cables_eaux_masquees", "Marine Regions"),
      emodnet: geojson("cables_emodnet", "EMODnet / Cogea (CC BY 4.0)"),
      openstreetmap: geojson("cables_openstreetmap", "© contributeurs OpenStreetMap (ODbL)"),
      navires: avecNavires ? geojson("navires", "Navires : Global Fishing Watch (CC BY-NC 4.0)") : VIDE_GEOJSON,
      passages: avecNavires ? geojson("passages") : VIDE_GEOJSON,
      gris_mer: avecNavires ? geojson("gris_mer") : VIDE_GEOJSON,
      [SOURCE_GRIS]: VIDE_GEOJSON, // rempli par jours.js quand on lit d'autres jours
      panoptes: avecPanoptes
        ? geojson("panoptes", `Contains modified Copernicus Sentinel data ${annee} | AIS : autorité maritime danoise`)
        : VIDE_GEOJSON,
      panoptes_bord: avecPanoptes ? geojson("panoptes_bord") : VIDE_GEOJSON,
      ailleurs: avecAilleurs ? geojson("ailleurs", `Contains modified Copernicus Sentinel data ${annee} | AIS américain : NOAA, Marine Cadastre`) : VIDE_GEOJSON,
      ailleurs_bord: avecAilleurs ? geojson("ailleurs_bord") : VIDE_GEOJSON,
      avions: { type: "geojson", data: VIDE, attribution: "Avions : adsb.lol (ODbL)" },
      ...SOURCES_ENQUETES,
      ...SOURCES_NON_VUS,
      ...Object.fromEntries([...SOURCES_DETROITS, ...SOURCES_PORTS, COUCHE_BASES, COUCHE_ROUTES].map((nom) => [nom, VIDE_GEOJSON])), // remplies quand leurs fichiers sont lus
      ...sourcesDesIncidents(),
      choisi: VIDE_GEOJSON,
    },
    layers: [
      { id: "mer", type: "background", paint: { "background-color": couleur("mer") } },
      { id: "terre", type: "fill", source: "terre", paint: { "fill-color": couleur("terre") } },
      { id: "lacs", type: "fill", source: "lacs", paint: { "fill-color": couleur("mer") } },
      {
        id: "cote",
        type: "line",
        source: "terre",
        paint: { "line-color": couleur("cote"), "line-width": 0.8 },
      },
      ...couchesDuSatellite(satellite),
      ...[false, true].map((contestee) => ({
        id: contestee ? "frontieres-contestees" : "frontieres",
        type: "line",
        source: "frontieres",
        filter: ["==", ["get", "contestee"], contestee],
        paint: {
          "line-color": couleur("cote"),
          "line-width": 0.7,
          ...(contestee && { "line-dasharray": [3, 3] }),
        },
      })),
      ...couchesDuBrouillage(couleur),
      { id: "gris", type: "fill", source: "gris", paint: { "fill-color": couleur("gris"), "fill-opacity": 0.2 } },
      { id: "gris-rayures", type: "fill", source: "gris", paint: { "fill-pattern": "hachures-ciel", "fill-opacity": 0.4 } },
      ...[["gris-mer", "gris_mer"], [COUCHE_GRIS, SOURCE_GRIS]].map(([id, source]) => ({
        id,
        type: "fill",
        source,
        paint: { "fill-pattern": "hachures-mer", "fill-opacity": 0.4 },
      })),
      {
        id: "passages",
        type: "line",
        source: "passages",
        paint: { "line-color": couleur("navire"), "line-width": 1, "line-opacity": 0.5 },
      },
      ...couchesDesRoutes(couleur),
      {
        id: "masquees",
        type: "fill",
        source: "masquees",
        paint: { "fill-color": couleur("gris"), "fill-opacity": 0.55 },
      },
      ...COUCHES_CABLES.map(({ id, source, type }) => ({
        id,
        type: "line",
        source,
        // Cachée au départ : sans les filtres, chaque couche dessinerait tous les câbles.
        layout: { "line-join": "round", visibility: "none" },
        paint: {
          "line-color": couleur(type),
          "line-width": selonZoom(2, 1, 6, 2),
          "line-opacity": ["match", ["get", "etat"], "hors_service", 0.45, 0.95],
          ...(type === "inconnu" && { "line-dasharray": [3, 2] }),
        },
      })),
      ...couchesDesOrigines(couleur),
      { id: "zone", type: "line", source: "zone", paint: { "line-color": couleur("gris"), "line-width": 1 } },
      // Tous les noms de lieux sont sous les bateaux : ils ne peuvent pas en cacher un. Le dernier choisit sa place en premier.
      nomsDe(
        "mer",
        selonZoomPas(1, 3, 3, 5, 9),
        { "text-color": couleur("mer-nom"), "text-halo-color": couleur("mer") },
        { "text-size": 11 },
      ),
      nomsDe(
        "pays",
        selonZoomPas(3, 3, 4, 5, 9),
        { "text-color": couleur("terre-nom"), "text-halo-color": couleur("terre") },
        { "text-size": selonZoom(2, 10, 6, 14) },
      ),
      ...couchesDesBases(couleur, POLICE),
      ...couchesDesPorts(couleur, POLICE),
      nomsDesIncidents(couleur, POLICE),
      nomsDesDetroits(couleur, POLICE),
      placeDesBateaux(),
      ...couchesDesBateaux(couleur),
      {
        id: "panoptes-bord",
        type: "line",
        source: "panoptes_bord",
        paint: { "line-color": couleur("panoptes"), "line-width": 1.2, "line-opacity": 0.8 },
      },
      ...COUCHES_PANOPTES.map((id) => points(id, "panoptes", "panoptes", id === "panoptes-ais")),
      ...couchesDAilleurs(couleur, POLICE),
      points("ailleurs-navires", "ailleurs", "panoptes", true),
      {
        id: "avions",
        type: "circle",
        source: "avions",
        paint: {
          "circle-color": couleur("avion"),
          "circle-radius": selonZoom(1.5, 1.1, 3, 1.7, 5, 3, 8, 5),
          "circle-stroke-color": couleur("mer"),
          "circle-stroke-width": selonZoom(4, 0, 5, 1),
          "circle-pitch-alignment": "map",
        },
      },
      COUCHE_NON_VUS,
      {
        id: "choisi",
        type: "circle",
        source: "choisi",
        paint: { "circle-color": "transparent", "circle-radius": 11, "circle-stroke-color": couleur("avion"), "circle-stroke-width": 2 },
      },
      ...couchesDesEnquetes(couleur, POLICE),
      ...couchesDesIncidents(couleur),
      ...couchesDesDetroits(couleur),
    ],
  };
}

/** Une valeur qui change par paliers quand on zoome : départ, puis zoom, valeur, zoom, valeur... */
function selonZoomPas(depart, ...paires) {
  return ["step", ["zoom"], depart, ...paires];
}

// --- Ce qu'il y a sous le doigt ---

const autourDe = ({ x, y }, marge) => [
  [x - marge, y - marge],
  [x + marge, y + marge],
];

function ecart(carte, pixel, { geometry }) {
  const { x, y } = carte.project(geometry.coordinates);
  return Math.hypot(x - pixel.x, y - pixel.y);
}

/** Des points très serrés : on garde le plus proche du doigt, pas celui dessiné en dernier. */
const lePlusProche = (carte, pixel, objets) => objets.reduce((a, b) => (!a || ecart(carte, pixel, b) < ecart(carte, pixel, a) ? b : a), null);

/** Le port ou la base sous le doigt : son point, ou son nom. Un bateau plus proche passe avant. */
function lieuTouche(carte, pixel, jours) {
  const chercher = (couches) => lePlusProche(carte, pixel, carte.queryRenderedFeatures(autourDe(pixel, DOIGT_PX), { layers: couches }));
  const [point, bateau] = [chercher([COUCHES_PORTS[1], COUCHE_BASES]), chercher(jours.couches())];
  if (point) return !bateau || ecart(carte, pixel, point) <= ecart(carte, pixel, bateau) ? point : null;
  return bateau ? null : carte.queryRenderedFeatures(pixel, { layers: [COUCHES_PORTS[2]] })[0];
}

/** Le texte de la fiche et la place de l'anneau, du plus précis au plus vague. Rien si l'endroit est vide. */
function trouverIci(carte, pixel, journee, montre, jours) {
  // Les points et les lignes sont fins : on cherche un peu autour. Plus loin quand il n'y a que des bateaux à toucher.
  const zone = autourDe(pixel, montre("avions") ? 6 : 14);
  const chercher = (ou, couches) => carte.queryRenderedFeatures(ou, { layers: couches })[0]; // ignore les couches cachées
  const lieu = carte.unproject(pixel);
  const ici = { lieu: [lieu.lng, lieu.lat] };
  const surLePoint = (objet, genre) => ({ genre, lieu: objet.geometry.coordinates });

  const avion = chercher(zone, ["avions"]);
  if (avion) return [texteAvion(avion.properties), surLePoint(avion, "avion")];
  const notre = chercher(zone, COUCHES_PANOPTES);
  if (notre) return [textePanoptes(notre.properties), surLePoint(notre)];
  const loin = chercher(zone, ["ailleurs-navires"]);
  if (loin) return [texteDuNavire(loin.properties, journee.ailleurs.bilan.jour), surLePoint(loin, "navire-ailleurs")];
  if (chercher(pixel, ["ailleurs-fond"])) return ficheDuTest(journee.ailleurs);
  const navire = lePlusProche(carte, pixel, carte.queryRenderedFeatures(zone, { layers: jours.couches() }));
  if (navire) {
    const jour = jourDuPoint(navire.source, journee.jour);
    return [texteDuBateau(navire.properties, jour), { ...surLePoint(navire, "bateau"), jour }];
  }
  const cable = chercher(zone, COUCHES_CABLES.map((c) => c.id));
  if (cable) return [texteCable(cable.properties, cable.source), ici];
  const masquee = chercher(pixel, ["masquees"]);
  if (masquee) return [[masquee.properties.nom, [], "", `${masquee.properties.raison}.`], ici];

  const caseGps = montre("brouillage") || montre("gps_gris") ? caseIci(journee.gps, lieu.lat, lieu.lng) : null;
  const origine = chercher(pixel, ["origines-fond"]);
  // Pas d'anneau sur une zone : elle ne désigne aucun endroit précis.
  if (origine) return [texteDeLaZone(journee.gps.origines.foyers[origine.properties.numero], journee.gps.origines, caseGps), {}];
  const fiche = caseGps && ficheDuGps(journee.gps, caseGps, ici.lieu);
  if (fiche && caseGps.reponse === "probable" && montre("brouillage")) return fiche;
  const vide = texteSansDonnees(
    Boolean(chercher(pixel, ["gris"])),
    Boolean(chercher(pixel, ["gris-mer", COUCHE_GRIS])),
    journee.gris.signal_min_minutes,
    montre("avions") ? undefined : jours.periode(),
  );
  return vide ? [vide, ici] : fiche;
}

const ficheDuTest = (test) => [texteDuTest(test), { genre: "ailleurs", figure: tableauDuTest(test) }];

function ficheDuGps(gps, uneCase, lieu) {
  return [texteDeLaCase(uneCase, gps.fond), { lieu, figure: uneCase.heures ? barresParHeure(uneCase.heures) : null }];
}

// --- Couches ---

/** Affiche les couches choisies, et elles seules. choix répond à .has(nom), comme un formulaire. */
function appliquer(carte, choix, tranche) {
  const montrer = (id, visible) => carte.setLayoutProperty(id, "visibility", visible ? "visible" : "none");

  montrer("avions", choix.has("avions"));
  montrer("gris", choix.has("gris"));
  montrer("gris-rayures", choix.has("gris"));
  montrer("brouillage", choix.has("brouillage"));
  montrer("gps-gris", choix.has("gps_gris"));
  montrer("origines-fond", choix.has("origines"));
  montrer("origines-bord", choix.has("origines"));
  montrer("navires-ais", choix.has("navires_ais"));
  montrer("navires-sans", choix.has("navires_sans"));
  montrer(COUCHE_PLACE, choix.has("navires_ais") || choix.has("navires_sans"));
  const tout = document.body.dataset.vue === "tout";
  montrer("passages", tout && (choix.has("navires_ais") || choix.has("navires_sans")));
  montrer("gris-mer", choix.has("gris_mer"));
  montrer("panoptes-ais", choix.has("panoptes_ais"));
  montrer("panoptes-sans", choix.has("panoptes_sans"));
  montrer("panoptes-bord", choix.has("cadres"));
  // Los Angeles : ses navires restent dans « Tout voir », son cadre n'est qu'avec les enquêtes.
  for (const id of COUCHES_AILLEURS) {
    const cadre = id === "ailleurs-fond" || id === "ailleurs-bord";
    montrer(id, choix.has("ailleurs") || (tout && !cadre && choix.has("panoptes_ais")));
  }
  for (const id of COUCHES_DETROITS) montrer(id, choix.has("detroits"));
  for (const id of COUCHES_INCIDENTS) montrer(id, choix.has("incidents"));
  for (const id of COUCHES_PORTS) montrer(id, choix.has("ports"));
  montrer(COUCHE_BASES, choix.has("bases"));
  montrer(COUCHE_ROUTES, choix.has("routes"));
  montrer("signaux", choix.has("signaux"));
  montrer("non-vus", choix.has("non_vus"));
  carte.setFilter("avions", tranche === "toutes" ? null : ["==", ["get", "tranche"], tranche]);

  const regles = [];
  if (!choix.has("hors_service")) regles.push(["!=", ["get", "etat"], "hors_service"]);
  if (!choix.has("doublons")) regles.push(["!=", ["get", "doublon_probable"], true]);
  for (const { id, type } of COUCHES_CABLES) {
    montrer(id, choix.has(type));
    carte.setFilter(id, ["all", ["==", ["get", "type"], type], ...regles]);
  }
  montrer("masquees", Object.keys(TYPES_CABLES).some((type) => choix.has(type)));
}

// --- Démarrage ---

/** Mes messages sont écrits pour être lus, ceux du navigateur (« Load failed ») non. */
const enClair = (erreur, sinon) => (erreur.constructor === Error ? erreur.message : sinon);

function prevenir(message) {
  const zone = document.getElementById("message");
  zone.textContent = message;
  zone.hidden = !message;
}

const ecrire = (id, texte) => (document.getElementById(id).textContent = lier(texte));

/** La date à côté du titre : « 24 novembre 2026 », ou « du 13 au 24 novembre 2026 » pendant la lecture. */
const ecrireLeJour = (premier, dernier) => ecrire("jour", periode(premier, dernier, { year: "numeric" }).replace(/^le /, ""));

/** Les phrases du panneau, et ce qu'il faut cacher quand une donnée manque ce jour-là. */
function remplirLePanneau(journee) {
  const { gps, navires, panoptes, enquetes, positions, ailleurs } = journee;
  ecrire("phrase-bateaux", resumerLesBateaux(navires, journee.jour)); // jours.js la réécrit quand on montre d'autres jours
  ecrireLeJour(journee.jour);

  const combien = enquetes?.liste.length ?? 0;
  const silencieux = combien > 1 ? `${combien} navires n'émettaient plus` : "Un navire n'émettait plus";
  ecrire("voir-enquetes-nom", combien > 1 ? `${combien} enquêtes` : "Une enquête");
  ecrire("phrase-enquetes", combien ? `${silencieux} quand le satellite est passé : où sont-ils ?` : "Aucune enquête ce jour-là.");
  const essais = enquetes?.essais?.designe_un_point;
  if (essais) {
    ecrire(
      "essais-enquetes",
      "Testé au Danemark sur des navires connus : quand je désigne un point en étant sûr à 80 % ou plus, " +
        `j'ai raison ${essais.justes} fois sur ${essais.reponses}.`,
    );
  }

  ecrire("phrase-gps", gps ? "En rouge, trop d'avions perdent leur GPS pour que ce soit un hasard." : "Pas de mesure du GPS ce jour-là.");
  if (gps) ecrire("bilan-gps", resumerGps(gps));
  if (gps?.origines) ecrire("bilan-origines", resumerOrigines(gps.origines));
  if (positions) ecrire("bilan-positions", resumerPositions(positions));
  for (const bloc of document.querySelectorAll(".annee-terre")) bloc.textContent = ANNEE_DE_LA_TERRE;
  for (const bloc of document.querySelectorAll(".part-mer")) {
    if (navires) bloc.textContent = lier(`${Math.round(navires.part_non_regardee * 100)} % de la mer`);
  }
  ecrire("part-gris", `${Math.round(journee.gris.part_de_la_zone * 100)} % de la zone`);

  if (panoptes) {
    const total = (nom) => panoptes.reduce((somme, image) => somme + image.montres[nom], 0).toLocaleString("fr-FR");
    ecrire("phrase-image", `${panoptes.length} images radar prises par le satellite SENTINEL\u20111D ce jour-là, et les navires que j'y ai repérés.`);
    ecrire("image-confirmes", total("avec_ais"));
    ecrire("image-inconnus", total("non_identifies"));
  }

  const present = { gps, origines: gps?.origines?.foyers.length, navires, panoptes, enquetes, positions, ailleurs };
  for (const bloc of document.querySelectorAll("[data-si]")) bloc.hidden = !present[bloc.dataset.si];
}

async function lireLaDemo() {
  try {
    const reponse = await fetch("donnees/demo.json");
    return reponse.ok ? await reponse.json() : null;
  } catch {
    return null; // la démo est un plus : sans elle, la carte s'ouvre directement
  }
}

/** Les jours de la lecture. S'ils manquent, ou s'ils finissent un autre jour que la carte, il ne reste que celui de la carte. */
async function lireLesJours({ jour, navires }) {
  if (!navires) return [];
  try {
    const reponse = await fetch("donnees/jours/resume.json");
    const jours = reponse.ok ? await reponse.json() : [];
    if (jours.at(-1)?.jour === jour) return jours;
  } catch {
    // pas de connexion : la carte s'ouvre sur son jour
  }
  return [{ jour, ...navires }];
}

/** L'adresse retient le choix : « #gps » ouvre le GPS, et une page rechargée ne rejoue pas la démo. */
const vueDeLAdresse = () => {
  const lu = location.hash.slice(1);
  const nom = ANCIENS_NOMS[lu] ?? lu;
  return nom !== "demo" && nom in VUES ? nom : null;
};

const demoDejaVue = () => {
  try {
    return Boolean(localStorage.getItem(DEMO_VUE));
  } catch {
    return false; // navigation privée
  }
};
const retenirLaDemo = () => {
  try {
    localStorage.setItem(DEMO_VUE, "oui");
  } catch {
    // navigation privée : elle se relancera, tant pis
  }
};

/** Le cadrage commun aux deux sites (passage.js), écrit comme MapLibre le demande. */
function versLeCadre(carte, { lat, lon, x, y, rayon }) {
  const { left, top, width, height } = carte.getContainer().getBoundingClientRect();
  const [aDroite, enBas] = [2 * (x - left) - width, 2 * (y - top) - height];
  return {
    center: [lon, lat],
    zoom: Math.log2((rayon * 2 * Math.PI * Math.cos((lat * Math.PI) / 180)) / 512), // au zoom 0, le tour de la Terre fait 512 pixels
    padding: { left: Math.max(0, aDroite), right: Math.max(0, -aDroite), top: Math.max(0, enBas), bottom: Math.max(0, -enBas) },
  };
}

/**
 * Lit dans la page un fichier que MapLibre lirait sinon dans son « worker », le programme qui travaille à côté de la page.
 * Sur iPhone, un worker va droit au réseau sans passer par la mémoire du site (sw.js) : sans connexion, la carte restait vide.
 */
async function lireLaCouche(adresse) {
  const reponse = await fetch(adresse);
  if (!reponse.ok) throw new Error(`Il manque un fichier de la carte : ${adresse}`);
  return reponse.json();
}

/** Vide les couches du style et rend de quoi les remplir : les continents, déjà lus, se dessinent ainsi d'abord. */
function laTerreDAbord(style, continents) {
  const aRemplir = [];
  for (const [nom, source] of Object.entries(style.sources)) {
    if (typeof source.data !== "string") continue;
    if (!continents[nom]) aRemplir.push([nom, source.data]);
    source.data = continents[nom] ?? VIDE;
  }
  return async (carte) => {
    const remplir = ([nom, adresse]) =>
      lireLaCouche(adresse).then(
        (donnees) => carte.getSource(nom).setData(donnees),
        (erreur) => console.error(erreur), // il manque une couche, le reste de la carte marche
      );
    await Promise.all(aRemplir.filter(([nom]) => DABORD.includes(nom)).map(remplir));
    await Promise.all(aRemplir.filter(([nom]) => !DABORD.includes(nom)).map(remplir));
  };
}

/** Dès que les continents sont dessinés, avec leur image satellite si elle arrive à temps. */
function quandLaTerreEstDessinee(carte) {
  const debut = Date.now();
  const prete = (nom) => carte.getSource(nom) && carte.isSourceLoaded(nom);
  return new Promise((suite) => {
    carte.on("render", regarder);
    const minuteur = setInterval(regarder, 250); // une image absente ne redessine rien : on regarde aussi l'heure
    function regarder() {
      if (!prete("terre")) return;
      const image = carte.getSource("satellite-monde");
      if (image && !prete("satellite-monde") && Date.now() - debut < TERRE_MAX_MS) return;
      carte.off("render", regarder);
      clearInterval(minuteur);
      suite();
    }
  });
}

/** Sur un petit écran, les crédits attendent derrière le bouton « i » : MapLibre les ouvre tout seul, et ils cachaient la carte. */
function replierLesCredits() {
  const credits = document.querySelector(".maplibregl-ctrl-attrib");
  let petit = false;
  const replier = () => {
    const avant = petit;
    petit = credits.classList.contains("maplibregl-compact");
    if (petit && !avant) credits.classList.remove("maplibregl-compact-show"); // ensuite, c'est la personne qui les ouvre
  };
  replier();
  new MutationObserver(replier).observe(credits, { attributeFilter: ["class"] });
}

/** Tout est affiché : sw.js peut garder la Terre entière, pour la prochaine fois et sans connexion. */
async function garderLaTerre() {
  const inscription = await navigator.serviceWorker?.ready; // attend que la mémoire du site soit prête
  inscription?.active?.postMessage("terre");
}

async function demarrer() {
  const { passage } = globalThis;
  const arrive = passage.arrivee && !passage.arrivee.sansZoom; // on vient d'Orbitarium : même cadrage que lui
  // En venant d'Orbitarium, on arrive sur les bateaux. La démo attend une vraie première visite, ou qu'on la demande.
  const directe = vueDeLAdresse() ?? (passage.arrivee || demoDejaVue() ? "bateaux" : null);
  if (directe) document.body.dataset.vue = directe;
  const fonds = Promise.all(["terre", "lacs"].map((nom) => lireLaCouche(`donnees/fond/${nom}.geojson`)));
  const image = lireLeSatellite();
  fonds.catch(() => {}); // l'erreur est traitée plus bas : si la journée manque aussi, c'est elle qu'il faut dire
  const [reponse, recit] = await Promise.all([fetch("donnees/journee.json"), lireLaDemo()]);
  if (!reponse.ok) {
    throw new Error("Les données ne sont pas prêtes. Lance panoptes.carte_exporter, puis recharge la page.");
  }
  const journee = await reponse.json();
  remplirLePanneau(journee);
  const lesJours = lireLesJours(journee); // attendus plus bas, quand la carte est là
  const lesDetroits = lireLesDetroits(journee.jour);
  const lesIncidents = lireLesIncidents();
  const lesPorts = lireLesPorts(journee.jour);
  const lesBases = lireLesBases();

  const style = styleDeLaCarte(Boolean(journee.navires), Boolean(journee.panoptes), Boolean(journee.gps), Boolean(journee.gps?.origines), Boolean(journee.ailleurs), journee.jour.slice(0, 4), await image);
  const [terre, lacs] = await fonds;
  const remplirLeReste = laTerreDAbord(style, { terre, lacs });
  const carte = new Carte({
    container: "carte",
    style,
    ...ZONE_PAR_DEFAUT,
    minZoom: 1,
    maxZoom: ZOOM_DE_LA_CARTE,
    attributionControl: false,
    maxPitch: 0,
    dragRotate: false,
    locale: { "NavigationControl.ZoomIn": "Zoomer", "NavigationControl.ZoomOut": "Dézoomer" },
  });
  carte.setVerticalFieldOfView(35); // le même angle de vue qu'Orbitarium : les deux globes se superposent
  carte.jumpTo(versLeCadre(carte, passage.cadre())); // l'Europe entière, comme Orbitarium quand on en vient
  quandLaTerreEstDessinee(carte)
    .then(passage.montrer)
    .then(() => remplirLeReste(carte)) // après le fondu, pour ne pas le faire saccader
    .then(() => carte.once("idle", garderLaTerre));
  carte.touchZoomRotate.disableRotation();
  carte.addControl(new NavigationControl({ showCompass: false }), "top-right");
  carte.addControl(new AttributionControl(), "bottom-right");
  replierLesCredits();
  carte.on("error", (e) => console.error(e.error ?? e));
  carte.setMissingStyleImageResolver((id) => {
    const [nom, sens] = id.split("-");
    if (nom === "hachures") carte.addImage(id, hachures(sens), { pixelRatio: 2 });
    if (nom === "croix") carte.addImage(id, croix(couleur, sens), { pixelRatio: 2 });
    if (nom === "losange") carte.addImage(id, losange(couleur), { pixelRatio: 2 });
    if (nom === "detroit") carte.addImage(id, pictogramme(couleur), { pixelRatio: 2 });
    if (nom === "incident") carte.addImage(id, pictogrammeDIncident(couleur), { pixelRatio: 2 });
    if (nom === "place") carte.addImage(id, IMAGE_PLACE);
    if (nom === "base") carte.addImage(id, pictogrammeDeBase(couleur), { pixelRatio: 2 });
  });

  // --- Cadrer la carte dans la place que le panneau laisse libre ---
  const vue = () => document.body.dataset.vue;
  let cadre = null; // refait le dernier cadrage, tant que la personne n'a pas bougé la carte elle-même
  let place = 0; // la hauteur prise par le panneau, ou par le carton de la démo
  const POSEES = { tout: "frise", bateaux: "jours" }; // ce qui est posé sur la carte, juste au-dessus du panneau
  const enBas = () => {
    const barre = place && document.getElementById(POSEES[vue()]);
    return place + (barre ? barre.offsetHeight + 8 : 0);
  };
  const cadrer = (limites, options = {}) => {
    cadre = (reglages) => cadrer(limites, { ...options, ...reglages });
    const { clientWidth: largeur, clientHeight: hauteur } = carte.getContainer();
    const bottom = enBas();
    // Le centre de la carte devient celui de la partie visible. Le même lieu y reste : rien ne saute à l'écran.
    const avant = carte.getPadding();
    if (avant.bottom !== bottom || avant.top || avant.left || avant.right)
      carte.jumpTo({ center: carte.unproject([largeur / 2, (hauteur - bottom) / 2]), padding: { ...SANS_MARGE, bottom } });
    const marge = Math.min(48, largeur / 10);
    carte.fitBounds(limites, { padding: { top: marge, left: marge, right: marge + 16, bottom: marge }, maxZoom: 8.5, ...options });
  };
  const cadrerLeGlobe = (reglages) => {
    cadre = cadrerLeGlobe;
    const zoom = carte.getContainer().clientWidth < 500 ? 1.7 : ZONE_PAR_DEFAUT.zoom;
    carte.flyTo({ ...ZONE_PAR_DEFAUT, zoom, padding: { ...SANS_MARGE, bottom: enBas() }, ...reglages });
  };
  /** L'Europe entière, dans la place que le panneau laisse : exactement là où l'on arrive depuis Orbitarium. */
  const cadrerLEurope = (reglages) => {
    cadre = cadrerLEurope;
    const europe = passage.cadre();
    const libre = innerHeight - place;
    if (place) Object.assign(europe, { y: libre / 2, rayon: Math.min(europe.rayon, libre / 0.75) });
    carte.flyTo({ ...versLeCadre(carte, europe), ...reglages });
  };
  carte.on("movestart", (e) => {
    if (e.originalEvent) cadre = null;
  });
  const feuille = creerFeuille((nouvelle) => {
    place = nouvelle;
    cadre?.({ duration: 300 });
  });

  // --- La frise des avions ---
  const avionsDeLaMinute = chargeur(journee);
  let demandee = null;
  const frise = creerFrise(journee, async (minute) => {
    demandee = minute;
    if (fiche.genre() === "avion") fiche.fermer(); // les avions bougent : l'anneau ne serait plus à la bonne place
    try {
      const avions = await avionsDeLaMinute(minute);
      // Si le curseur a encore bougé pendant le chargement, cette réponse ne sert plus.
      if (demandee === minute) carte.getSource("avions")?.setData(avions);
      prevenir("");
    } catch (erreur) {
      prevenir(enClair(erreur, "Les avions n'ont pas pu être chargés. Vérifie ta connexion."));
    }
  });
  const fiche = creerFiche(
    feuille,
    (lieu) => carte.getSource("choisi").setData(lieu ? { type: "Feature", properties: {}, geometry: { type: "Point", coordinates: lieu } } : VIDE),
    (genre) => {
      if (genre === "navire-ailleurs") fiche.ouvrir(...ficheDuTest(journee.ailleurs)); // d'un navire à la fiche du test
      if (genre === "bateau" && detroit) montrerLeDetroit(); // d'un bateau à la fiche de son détroit
      if (genre === "detroit") detroit = null;
      if (LIEUX.includes(genre)) cadrerLaVue(vue());
    },
    (genre, avant) => {
      if (avant === "port") entourerLePort(carte, null);
      if (![genre, avant].includes("incident")) return;
      if (genre !== "incident") entourerLeLieu(carte, null);
      document.body.toggleAttribute("data-incident", genre === "incident"); // le style range la barre des jours
      dessiner(); // aucun bateau à côté d'un incident : ils n'ont rien à voir
    },
  );
  await carte.once("load");
  document.getElementById("chargement").hidden = true;

  // --- Les détroits et le canal ---
  const { detroits, jours: joursDesDetroits } = await lesDetroits;
  for (const [nom, donnees] of Object.entries(dessinsDesDetroits(detroits))) carte.getSource(nom).setData(donnees);
  let detroit = null; // celui dont la fiche est ouverte, ou celui du bateau qu'on y a touché
  const texteIci = () => {
    const montres = jours.bilan();
    return texteDuDetroit(detroit, joursDesDetroits, montres.premier, montres.dernier);
  };
  const montrerLeDetroit = () => fiche.ouvrir(texteIci(), { genre: "detroit" });
  function ouvrirUnDetroit(id) {
    detroit = detroits.find((d) => d.id === id);
    montrerLeDetroit();
    cadrer(detroit.limites, { maxZoom: 8, padding: SOUS_LES_BOUTONS });
  }
  const dansLeDetroit = ([lon, lat]) => {
    const [ouest, sud, est, nord] = detroit.limites;
    return ouest <= lon && lon <= est && sud <= lat && lat <= nord;
  };

  // --- Les câbles abîmés ---
  const { incidents, verifie } = await lesIncidents;
  poserLesIncidents(carte, incidents);
  function ouvrirUnIncident(id) {
    const incident = incidents.find((i) => i.id === id);
    jours.arreter();
    detroit = null;
    fiche.ouvrir(texteDeLIncident(incident, verifie), { genre: "incident" });
    entourerLeLieu(carte, incident);
    cadrer(limitesDes(cercle(incident.centre, incident.rayon_km)), { maxZoom: 7, padding: SOUS_LES_BOUTONS });
  }
  async function toucherUnIncident(touche) {
    const ici = await rassembles(carte, touche, incidents);
    if (ici.length === 1) ouvrirUnIncident(ici[0].id);
    else cadrer(limitesDes(ici.map((i) => i.centre)), { maxZoom: 8, padding: { ...SOUS_LES_BOUTONS, left: 100, right: 100 } }); // plus près, le rond se sépare ; sur les côtés, la place d'une date
  }

  // --- Les ports et les bases de lancement ---
  const { ports, ...compteDesPorts } = await lesPorts;
  const { bases, pris } = await lesBases;
  poserLesPorts(carte, ports);
  poserLesBases(carte, bases);
  function ouvrirUnPort(id) {
    const port = ports.find((p) => p.id === id);
    const km = compteDesPorts.rayon_km;
    detroit = null;
    fiche.ouvrir(texteDuPort(port, compteDesPorts), { genre: "port" });
    entourerLePort(carte, port, km);
    cadrer(limitesDes(cercle(port.lieu, km)), { maxZoom: 8, padding: SOUS_LES_BOUTONS });
  }
  function ouvrirUneBase(id) {
    const base = bases.find((b) => b.id === id);
    detroit = null;
    fiche.ouvrir(texteDeLaBase(base, pris), { genre: "base", lieu: base.lieu, lien: lienDeLaBase(base) });
    cadrer(limitesDes(cercle(base.lieu, 500)), { maxZoom: 5, padding: SOUS_LES_BOUTONS });
  }

  // --- Les jours des bateaux ---
  let jourTouche = null; // le jour du point dont la fiche est ouverte
  const jours = creerJours(carte, await lesJours, {
    couleur,
    lire: lireLaCouche,
    prevenir,
    quandCaChange(bilan) {
      if (fiche.genre() === "bateau" && (jourTouche < bilan.premier || jourTouche > bilan.dernier)) {
        fiche.fermer(); // son point n'est plus là
        if (detroit) montrerLeDetroit();
      } else if (fiche.genre() === "detroit") fiche.ecrire(texteIci()); // le compte suit la lecture
      ecrire("phrase-bateaux", resumerLesBateaux(bilan, bilan.premier, bilan.dernier));
      ecrire("gris-bateaux", `${Math.round(bilan.part_non_regardee * 100)} % de la mer ${periode(bilan.premier, bilan.dernier)}`);
      if (vue() === "bateaux") ecrireLeJour(bilan.premier, bilan.dernier);
    },
  });

  // --- Les trois choix ---
  const formulaire = document.getElementById("filtres");
  const unIncident = () => fiche.genre() === "incident";
  const routes = document.querySelectorAll("input[name=routes]"); // deux interrupteurs pour la même couche : « Bateaux » et « Tout voir »
  const choix = () => {
    if (unIncident()) return new Set(["incidents"]);
    if (!VUES[vue()]) return new FormData(formulaire);
    return new Set([...VUES[vue()], ...(vue() === "bateaux" && routes[0].checked ? ["routes"] : [])]);
  };
  const montre = (nom) => choix().has(nom);
  const dessiner = () => {
    appliquer(carte, choix(), formulaire.elements.tranche.value);
    jours.appliquer(vue() === "bateaux" && !unIncident()); // les autres vues restent au jour de la carte, celui des enquêtes
  };
  const enquetes = creerEnquetes(carte, journee.enquetes?.liste ?? [], journee.enquetes?.essais?.designe_un_point, {
    feuille,
    cadrer,
    quandOnOuvre: (minute) => vue() === "tout" && frise.allerA(minute), // les avions affichés sont ceux du même instant
  });
  const lieuxGps = journee.gps?.lieux ?? [];
  const zonesGps = journee.gps?.origines?.foyers ?? [];
  const coins = (listes) => listes.flatMap(([ouest, sud, est, nord]) => [[ouest, sud], [est, nord]]);
  const LIMITES = {
    enquetes: coins((journee.panoptes ?? []).map((p) => p.limites)),
    image: coins((journee.panoptes ?? []).map((p) => p.limites)),
    gps: coins([...lieuxGps, ...zonesGps].map((l) => l.limites)),
    tout: [],
  };
  const fermerTout = () => {
    detroit = null;
    fiche.fermer();
    enquetes.fermer();
  };

  function choisirLaVue(nom, { surPlace = false } = {}) {
    if (nom === "image" && !journee.panoptes?.length) nom = "bateaux";
    if (nom === "enquetes" && !journee.enquetes?.liste.length) nom = "bateaux";
    if (demo?.arreter()) feuille.actualiser(); // la place du bas revient au panneau
    fermerTout();
    jours.arreter();
    document.body.dataset.vue = nom;
    const montres = nom === "bateaux" && jours.bilan();
    ecrireLeJour(montres ? montres.premier : journee.jour, montres ? montres.dernier : journee.jour);
    history.replaceState(null, "", `#${nom}`);
    const groupe = nom === "enquetes" ? "bateaux" : nom; // les enquêtes sont un gros plan sur les bateaux
    for (const choisi of document.querySelectorAll("input[name=vue]")) choisi.checked = choisi.value === groupe;
    dessiner();
    enquetes.montrerLesSignaux();
    carte.setMaxZoom(ZOOM_DE_LA_CARTE);
    carte.resize(); // la frise et le panneau changent la taille de la carte
    if (nom === "tout" && demandee === null) frise.demarrer(); // les avions pèsent lourd : seulement si on les regarde
    if (nom === "image") feuille.poser("milieu"); // le lien vers le satellite doit se voir sans rien toucher
    if (surPlace) cadre = cadrerLEurope;
    else cadrerLaVue(nom);
  }
  function cadrerLaVue(nom) {
    if (nom === "bateaux") cadrerLEurope();
    else if (LIMITES[nom]?.length) cadrer(autour(LIMITES[nom]));
    else cadrerLeGlobe();
  }
  document.getElementById("choix").addEventListener("change", (e) => choisirLaVue(e.target.value));
  // « Bateaux » est déjà coché pendant les enquêtes : l'appuyer ne change rien pour le formulaire, mais on veut revenir.
  document.getElementById("choix").addEventListener("click", (e) => {
    if (e.target.value === "bateaux" && vue() === "enquetes") choisirLaVue("bateaux");
  });
  document.getElementById("voir-enquetes").addEventListener("click", () => choisirLaVue("enquetes"));
  document.getElementById("voir-bateaux").addEventListener("click", () => choisirLaVue("bateaux"));
  addEventListener("hashchange", () => vueDeLAdresse() && choisirLaVue(vueDeLAdresse()));

  // --- La démo ---
  const demo =
    recit &&
    creerDemo(carte, recit, {
      couleur,
      cadrer,
      place: (hauteur) => {
        place = hauteur;
        document.body.style.setProperty("--haut", `${hauteur}px`);
      },
      quandFinie: () => finirLaDemo(),
    });
  const jouerLaDemo = () => {
    fermerTout();
    jours.arreter();
    document.body.dataset.vue = "demo";
    dessiner();
    carte.setMaxZoom(ZOOM_MAX);
    carte.resize();
    demo.jouer();
  };
  function finirLaDemo() {
    choisirLaVue("bateaux");
    document.querySelector("input[name=vue]:checked").focus({ preventScroll: true });
  }
  const voirLaDemo = document.getElementById("voir-demo");
  voirLaDemo.hidden = !demo;
  voirLaDemo.addEventListener("click", jouerLaDemo);

  // --- Les menus : trouver un lieu ou un navire sans souris ---
  const nonVus = journee.positions?.navires ?? [];
  const menus = { non_vu: creerNonVus(carte, nonVus), lieu_gps: remplirLeMenu(lieuxGps, zonesGps), detroit: remplirLeMenuDesDetroits(detroits), incident: remplirLeMenuDesIncidents(incidents), port: remplirLeMenuDesPorts(ports), base: remplirLeMenuDesBases(bases) };
  const allumer = (nom) => {
    formulaire.elements[nom].checked = true;
    dessiner();
  };
  const ouvrirUneEnquete = (id) => {
    fiche.fermer();
    enquetes.ouvrir(id).catch((erreur) => prevenir(enClair(erreur, "Ce navire n'a pas pu être chargé. Vérifie ta connexion.")));
  };
  function montrerUnNonVu(id) {
    const navire = nonVus.find((n) => n.id === id);
    frise.allerA(navire.minute_image); // l'heure du satellite, comme pour les enquêtes
    enquetes.fermer();
    fiche.ouvrir(texteNonVu(navire, journee.positions.annonces), { lieu: [navire.lon, navire.lat] });
  }
  const ouvrirParLeMenu = {
    enquete: ouvrirUneEnquete,
    detroit: ouvrirUnDetroit,
    incident: ouvrirUnIncident,
    port: ouvrirUnPort,
    base: ouvrirUneBase,
    lieu_gps(choisi) {
      const [genre, numero] = choisi.split("-");
      if (genre === "origine") {
        fiche.ouvrir(texteDeLaZone(zonesGps[numero], journee.gps.origines));
        cadrer(zonesGps[numero].limites, { maxZoom: 6 });
      } else {
        const { limites, exemple } = lieuxGps[numero];
        fiche.ouvrir(...ficheDuGps(journee.gps, caseIci(journee.gps, exemple[1], exemple[0]), exemple));
        cadrer(limites, { maxZoom: 5.5 });
      }
    },
    non_vu(id) {
      allumer("non_vus");
      montrerUnNonVu(id);
      const { lon, lat } = nonVus.find((n) => n.id === id);
      cadrer([lon - 0.3, lat - 0.2, lon + 0.3, lat + 0.2], { maxZoom: 8 });
    },
  };
  document.getElementById("accueil").addEventListener("change", (e) => {
    const ouvrir = ouvrirParLeMenu[e.target.name];
    if (!ouvrir || !e.target.value) return;
    ouvrir(e.target.value);
    if (menus[e.target.name]) e.target.value = ""; // le menu sert à y aller, il ne retient rien
  });
  let bilanDesRoutes = null; // rempli quand leur fichier est lu, à la première demande
  async function basculerLesRoutes({ target: { checked: oui } }) {
    for (const bouton of routes) bouton.checked = oui;
    dessiner();
    if (!oui || bilanDesRoutes) return;
    try {
      bilanDesRoutes = await allumerLesRoutes(carte);
      for (const texte of document.querySelectorAll(".bilan-routes")) texte.textContent = lier(resumerLesRoutes(bilanDesRoutes));
      prevenir("");
    } catch (erreur) {
      for (const bouton of routes) bouton.checked = false;
      prevenir(enClair(erreur, "Les routes des cargos n'ont pas pu être chargées. Vérifie ta connexion."));
    }
  }
  for (const bouton of routes) bouton.addEventListener("change", basculerLesRoutes);
  formulaire.addEventListener("change", (e) => {
    if (e.target.name === "tranche") frise.changerDeTranche(e.target.value);
    if (e.target.name !== "non_vu") dessiner();
  });
  for (const { zone, minute, limites } of journee.panoptes ?? []) {
    const bouton = document.createElement("button");
    bouton.type = "button";
    bouton.className = "rang";
    bouton.textContent = `Voir : ${zone}, ${heure(minute)}`;
    bouton.addEventListener("click", () => {
      frise.allerA(minute); // l'heure du satellite : les avions affichés sont ceux du même instant
      feuille.poser("bas");
      cadrer(limites);
    });
    document.getElementById("voir-zones").lastElementChild.before(bouton); // le test, un autre jour, reste en dernier
  }

  // --- Le test loin du Danemark ---
  for (const bouton of document.querySelectorAll(".voir-ailleurs")) {
    bouton.addEventListener("click", () => {
      enquetes.fermer();
      fiche.ouvrir(...ficheDuTest(journee.ailleurs));
      cadrer(journee.ailleurs.bilan.limites);
    });
  }

  // --- Toucher la carte ---
  carte.on("click", (e) => {
    if (vue() === "demo") return;
    const chercher = (couche) => carte.queryRenderedFeatures(e.point, { layers: [couche] })[0]?.properties.id;
    const [signal, nonVu] = [chercher("signaux"), chercher("non-vus")];
    if (signal) return ouvrirUneEnquete(signal);
    if (nonVu) return montrerUnNonVu(nonVu);
    const touche = carte.queryRenderedFeatures(autourDe(e.point, DOIGT_PX), { layers: ["detroits", COUCHE_INCIDENTS] })[0];
    if (touche?.layer.id === COUCHE_INCIDENTS) return toucherUnIncident(touche);
    if (touche) return ouvrirUnDetroit(touche.properties.id);
    const lieu = lieuTouche(carte, e.point, jours);
    if (lieu) return (lieu.source === COUCHE_BASES ? ouvrirUneBase : ouvrirUnPort)(lieu.properties.id);
    const ici = trouverIci(carte, e.point, journee, montre, jours);
    if (!ici) return !LIEUX.includes(fiche.genre()) && fiche.quitter(); // une enquête ouverte reste ouverte
    enquetes.fermer();
    if (detroit && !(ici[1].genre === "bateau" && dansLeDetroit(ici[1].lieu))) detroit = null;
    jourTouche = ici[1].jour;
    fiche.ouvrir(...ici);
  });
  carte.on("mousemove", (e) => {
    const survol = carte.queryRenderedFeatures(e.point, {
      layers: ["signaux", "non-vus", "detroits", COUCHE_INCIDENTS, ...COUCHES_PORTS.slice(1), COUCHE_BASES, "avions", "ailleurs-navires", ...COUCHES_PANOPTES, ...jours.couches(), ...COUCHES_CABLES.map((c) => c.id)],
    });
    carte.getCanvas().style.cursor = survol.length && vue() !== "demo" ? "pointer" : "";
  });
  addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (vue() === "demo") return finirLaDemo();
    fiche.quitter();
    enquetes.fermer();
  });

  // --- Le passage vers Orbitarium ---
  passage.brancher({
    viser(ou, duration) {
      demo?.arreter();
      jours.arreter();
      cadre = null;
      carte.stop();
      return new Promise((suite) => {
        carte.once("moveend", suite);
        carte.easeTo({ ...versLeCadre(carte, ou), duration, easing: (t) => 1 - (1 - t) ** 3, essential: true });
      });
    },
    photo: () => carte.redraw().getCanvas(),
    revenir: () => choisirLaVue(vue() === "demo" ? "bateaux" : vue()),
  });

  await passage.fin; // l'image d'Orbitarium s'efface d'abord, la carte bouge ensuite
  if (demo && !directe) {
    retenirLaDemo(); // dès le début : si on part avant la fin, elle ne recommence pas toute seule
    jouerLaDemo();
  } else choisirLaVue(directe ?? "bateaux", { surPlace: arrive && !vueDeLAdresse() });
}

demarrer().catch((erreur) => {
  console.error(erreur);
  globalThis.passage.montrer(); // ne pas laisser l'image d'Orbitarium cacher le message
  document.getElementById("chargement").hidden = true;
  if (document.body.dataset.vue === "demo") document.body.dataset.vue = "bateaux"; // ne pas laisser un écran vide
  prevenir(enClair(erreur, "La carte ne s'est pas affichée. Recharge la page."));
});
