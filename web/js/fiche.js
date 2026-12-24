// La fiche d'un point : un titre, une phrase, et le détail derrière « En savoir plus ».
// Un texte de fiche est toujours une liste : [titre, lignes du tableau, suite, phrase, faits à montrer tout de suite, une source ou plusieurs].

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
export function texteSansDonnees(ciel, mer, minutes, quand = "ce jour-là") {
  if (!ciel && !mer) return null;
  return [
    ciel && mer ? "Ciel et mer sans données" : ciel ? "Ciel sans données" : "Mer non regardée",
    [
      ...(ciel ? [["Ciel", `Avions captés pendant moins de ${minutes} minutes dans la journée`]] : []),
      ...(mer ? [["Mer", `Aucun passage du radar utilisé par Global Fishing Watch ${quand}`]] : []),
    ],
    "",
    "Impossible de conclure : ça ne veut pas dire qu'il ne se passe rien.",
  ];
}

/** Affiche les fiches dans le panneau. Tout est écrit en texte simple : les noms viennent d'autres sites. */
export function creerFiche(feuille, entourer, ensuite, quandLeGenreChange = () => {}) {
  const $ = (id) => document.getElementById(id);
  const definir = ([nom, valeur]) => [
    Object.assign(document.createElement("dt"), { textContent: nom }),
    Object.assign(document.createElement("dd"), { textContent: lier(valeur) }),
  ];
  let ouverte = null; // ce que montre la fiche : « avion », « point »...

  function changer(genre) {
    const avant = ouverte;
    ouverte = genre;
    if (avant !== genre) quandLeGenreChange(genre, avant);
  }

  function fermer() {
    if (!ouverte) return;
    changer(null);
    entourer(null);
    feuille.montrer("accueil");
  }

  /** La personne ferme elle-même la fiche : la carte peut alors revenir d'où elle vient. */
  function quitter() {
    const genre = ouverte;
    fermer();
    if (genre) ensuite(genre);
  }

  /** Écrit le texte sans rien bouger : une fiche ouverte peut ainsi suivre la lecture jour par jour. */
  function ecrire([titre, lignes, suite, phrase, faits = [], source = null]) {
    $("fiche-titre").textContent = lier(titre);
    $("fiche-phrase").textContent = lier(phrase);
    $("fiche-faits").replaceChildren(
      ...faits.map((fait) => {
        const bloc = document.createElement("div");
        bloc.append(...definir(fait));
        return bloc;
      }),
    );
    $("fiche-faits").hidden = !faits.length;
    $("fiche-lignes").replaceChildren(...lignes.flatMap(definir));
    $("fiche-suite").textContent = lier(suite);
    const liens = [source ?? []].flat().map(({ nom, url }) => Object.assign(document.createElement("a"), { textContent: lier(nom), href: url, target: "_blank", rel: "noopener" }));
    $("fiche-source").hidden = !liens.length;
    $("fiche-source").replaceChildren(liens.length > 1 ? "Sources : " : "Source : ", ...liens.flatMap((lien, n) => (n ? [", ", lien] : [lien])));
  }

  function ouvrir(texte, { genre = "point", lieu = null, figure = null, lien = null } = {}) {
    changer(genre);
    ecrire(texte);
    $("fiche-lien").parentElement.hidden = !lien;
    if (lien) {
      $("fiche-lien").href = lien.adresse;
      $("fiche-lien").firstChild.textContent = lien.nom;
    }
    $("fiche-figure").replaceChildren(...(figure ? [figure] : []));
    $("fiche-details").open = false;
    entourer(lieu);
    feuille.montrer("fiche");
  }

  $("fiche-fermer").addEventListener("click", quitter);
  return { ouvrir, ecrire, fermer, quitter, genre: () => ouverte };
}
