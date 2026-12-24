// La fiche d'un point : un titre, une phrase, et le détail derrière « En savoir plus ».
// Un texte de fiche est toujours une liste : [titre, lignes du tableau, suite, phrase].

import { lier, TYPES_NAVIRES } from "./enquete.js";
import { heure, nombre } from "./frise.js";

export const TYPES_CABLES = { telecom: "Câble télécom", electrique: "Câble électrique", inconnu: "Câble de type inconnu" };
export const SOURCES_CABLES = { emodnet: "EMODnet", openstreetmap: "OpenStreetMap" };
const ETATS = { en_service: "en service", hors_service: "hors service", prevu: "prévu", inconnu: "état non précisé" };
const METHODES = {
  adsb: "Envoyée par l'avion (ADS-B)",
  mlat: "Calculée par plusieurs antennes (MLAT)",
  autre: "Autre",
};
const SANS_IDENTITE = "Panoptès ne garde pas l'identité des";

export function texteAvion(p) {
  const vitesse = p.vitesse == null ? "" : `, à ${nombre(p.vitesse)} km/h`;
  const altitude = p.altitude == null ? "Altitude inconnue" : `À ${nombre(p.altitude)} m d'altitude`;
  return ["Avion", [["Position", METHODES[p.methode]]], `${SANS_IDENTITE} avions.`, `${p.tranche === "sol" ? "Au sol" : altitude}${vitesse}.`];
}

export function texteNavire(p) {
  const vu = `Vu au radar à ${heure(p.minute)} UTC`;
  return [
    p.ais ? "Navire, AIS associé" : "Navire, sans AIS associé",
    [
      ["Longueur estimée", `${nombre(p.longueur_m)} m`],
      ...(p.ais ? [["Type", TYPES_NAVIRES[p.type]]] : []),
      ["Détecté par", "Global Fishing Watch"],
    ],
    p.ais
      ? `${SANS_IDENTITE} navires.`
      : "Beaucoup de navires n'ont pas l'obligation d'émettre leur position, et l'association peut se tromper.",
    p.ais ? `${vu}, avec un signal AIS.` : `${vu}, sans signal AIS : ça ne prouve rien.`,
  ];
}

export function textePanoptes(p) {
  return [
    p.ais ? "Navire confirmé par l'AIS" : "Non identifié",
    [
      ["Vu au radar à", `${heure(p.minute)} UTC`],
      ...(p.ais ? [["Longueur (AIS)", `${nombre(p.longueur_m)} m`], ["Type", TYPES_NAVIRES[p.type]]] : []),
      ["Détecté par", "Panoptès"],
      ["Aussi vu par Global Fishing Watch", p.gfw_ais && !p.ais ? "Oui, avec un signal AIS" : p.gfw || p.gfw_ais === false ? "Oui" : "Non"],
    ],
    p.ais
      ? `${SANS_IDENTITE} navires.`
      : p.gfw_ais
        ? "Global Fishing Watch reçoit aussi l'AIS par satellite : il connaît sans doute ce navire, que l'AIS danois n'a pas entendu ici."
        : "Aucun signal AIS à cet endroit. Beaucoup de petits bateaux n'ont pas à émettre.",
    p.ais
      ? "Mon radar l'a vu, et son signal AIS le confirme."
      : "Un point brillant sans explication : petit bateau, objet flottant ou fausse alerte.",
  ];
}

export function texteCable(p, source) {
  return [
    p.nom || TYPES_CABLES[p.type],
    [["Longueur dessinée", `${nombre(Math.round(p.longueur_km))} km`], ["Source", SOURCES_CABLES[source]]],
    p.doublon_probable ? "Doublon probable : EMODnet a sans doute déjà ce câble." : "",
    `${TYPES_CABLES[p.type]}, ${ETATS[p.etat]}.`,
  ];
}

/** Un endroit gris : dire ce qui manque, et ne rien conclure. */
export function texteSansDonnees(ciel, mer, minutes) {
  if (!ciel && !mer) return null;
  return [
    ciel && mer ? "Ciel et mer sans données" : ciel ? "Ciel sans données" : "Mer non regardée",
    [
      ...(ciel ? [["Ciel", `Avions captés pendant moins de ${minutes} minutes dans la journée`]] : []),
      ...(mer ? [["Mer", "Aucun passage du radar utilisé par Global Fishing Watch ce jour-là"]] : []),
    ],
    "",
    "Impossible de conclure : ça ne veut pas dire qu'il ne se passe rien.",
  ];
}

/** Affiche les fiches dans le panneau. Tout est écrit en texte simple : les noms viennent d'autres sites. */
export function creerFiche(feuille, entourer, ensuite) {
  const $ = (id) => document.getElementById(id);
  let ouverte = null; // ce que montre la fiche : « avion », « point »...

  function fermer() {
    if (!ouverte) return;
    ouverte = null;
    entourer(null);
    feuille.montrer("accueil");
  }

  /** La personne ferme elle-même la fiche : la carte peut alors revenir d'où elle vient. */
  function quitter() {
    const genre = ouverte;
    fermer();
    if (genre) ensuite(genre);
  }

  function ouvrir([titre, lignes, suite, phrase], { genre = "point", lieu = null, figure = null } = {}) {
    ouverte = genre;
    $("fiche-titre").textContent = lier(titre);
    $("fiche-phrase").textContent = lier(phrase);
    $("fiche-lignes").replaceChildren(
      ...lignes.flatMap(([nom, valeur]) => [
        Object.assign(document.createElement("dt"), { textContent: nom }),
        Object.assign(document.createElement("dd"), { textContent: lier(valeur) }),
      ]),
    );
    $("fiche-suite").textContent = lier(suite);
    $("fiche-figure").replaceChildren(...(figure ? [figure] : []));
    $("fiche-details").open = false;
    entourer(lieu);
    feuille.montrer("fiche");
  }

  $("fiche-fermer").addEventListener("click", quitter);
  return { ouvrir, fermer, quitter, genre: () => ouverte };
}
