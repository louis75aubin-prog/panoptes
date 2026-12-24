// La lecture jour par jour de la vue « Bateaux » : la mer se remplit, une journée après l'autre.
// Chaque jour a son fichier, lu seulement quand on le montre. Le dernier jour est celui de la carte : il est déjà là (carte.js).

import { COUCHE_PLACE, COUCHES, couches as couchesDesBateaux, periode, place, PLUSIEURS_JOURS } from "./bateaux.js";
import { nombre } from "./frise.js";

export const SOURCE_GRIS = "gris_jours";
export const COUCHE_GRIS = "gris-jours";
const UN_JOUR_MS = 1000;

/** Ce que montre la carte du jour n° « debut » au jour n° « fin » : les totaux, et la part de mer que personne n'a regardée. */
export function bilan(jours, debut, fin) {
  const montres = jours.slice(debut, fin + 1);
  const somme = (nom) => montres.reduce((total, jour) => total + jour[nom], 0);
  return {
    premier: jours[debut].jour,
    dernier: jours[fin].jour,
    avec_ais: somme("avec_ais"),
    sans_ais: somme("sans_ais"),
    part_non_regardee: jours[fin][debut === fin ? "part_non_regardee" : "part_jamais_regardee"],
  };
}

/** Le jour d'un point touché, lu dans le nom de sa source : « navires-2026-11-13 ». */
export const jourDuPoint = (source, jourDeLaCarte) => source.slice("navires-".length) || jourDeLaCarte;

export function creerJours(carte, jours, { couleur, lire, prevenir, quandCaChange }) {
  const cadre = document.getElementById("jours");
  const barres = document.getElementById("jours-barres");
  const bouton = document.getElementById("jours-lecture");
  const dernier = jours.length - 1;
  let [debut, fin] = [dernier, dernier]; // au départ, le jour de la carte seul
  let active = false; // la vue « Bateaux » est à l'écran
  let demande = 0; // si on touche une autre barre pendant un chargement, l'ancienne réponse ne sert plus
  let lecture = 0; // le numéro de la lecture en cours, 0 si elle est en pause
  let lectures = 0;
  const points = new Map(); // les jours déjà sur la carte
  const [bleu, orange] = couchesDesBateaux(couleur).map((couche) => couche.paint); // les tailles quand un seul jour est montré
  const couche = (nom, n) => (n === dernier ? nom : `${nom}-${jours[n].jour}`);

  /** Pose les points d'un jour sur la carte, sans les montrer. Un jour déjà lu n'est pas relu. */
  function charger(n) {
    if (n === dernier) return null;
    if (!points.has(n)) {
      const { jour } = jours[n];
      const pose = lire(`donnees/jours/${jour}.geojson`).then((data) => {
        const [bleus, oranges] = couchesDesBateaux(couleur, jour);
        carte.addSource(bleus.source, { type: "geojson", data });
        // Chaque jour se pose par-dessus le précédent, même si on les a chargés dans le désordre.
        const audessus = jours.findIndex((_, k) => k > n && carte.getLayer(couche(COUCHES[0], k)));
        for (const style of [place(jour), bleus, oranges]) carte.addLayer({ ...style, layout: { visibility: "none" } }, couche(COUCHES[0], audessus));
      });
      points.set(n, pose);
      pose.catch(() => points.delete(n)); // pas de connexion : on pourra réessayer
    }
    return points.get(n);
  }

  /** Affiche les jours choisis, et eux seuls. Hors de la vue « Bateaux », carte.js décide pour le jour de la carte. */
  function appliquer(dansLaVue = active) {
    active = dansLaVue;
    const montrer = (id, visible) => carte.getLayer(id) && carte.setLayoutProperty(id, "visibility", visible ? "visible" : "none");
    const plusieurs = active && debut < fin;
    jours.forEach((_, n) => {
      COUCHES.forEach((nom, rang) => {
        const id = couche(nom, n);
        if (!carte.getLayer(id)) return;
        for (const reglage of Object.keys(PLUSIEURS_JOURS)) carte.setPaintProperty(id, reglage, (plusieurs ? PLUSIEURS_JOURS : [bleu, orange][rang])[reglage]);
        if (active || n !== dernier) montrer(id, active && debut <= n && n <= fin);
      });
      // Un seul jour : les noms s'écartent des bateaux. Avec plusieurs, la mer en est pleine et ce serait lourd : ils restent dessous.
      if (active || n !== dernier) montrer(couche(COUCHE_PLACE, n), active && debut === n && n === fin);
    });
    const autreGris = active && !(debut === dernier && fin === dernier);
    if (autreGris) montrer("gris-mer", false);
    montrer(COUCHE_GRIS, autreGris);
  }

  function ecrire() {
    [...barres.querySelectorAll("label")].forEach((barre, n) => {
      barre.classList.toggle("montre", debut <= n && n <= fin);
      barre.firstElementChild.checked = n === fin;
    });
    quandCaChange(bilan(jours, debut, fin));
  }

  async function montrer(d, f) {
    const moi = ++demande;
    const nomDuGris = d === f ? (f === dernier ? null : "gris") : "gris_depuis";
    const gris = nomDuGris && lire(`donnees/jours/${jours[f].jour}_${nomDuGris}.geojson`);
    const [mer] = await Promise.all([gris, ...jours.slice(d, f + 1).map((_, k) => charger(d + k))]);
    if (moi !== demande) return;
    [debut, fin] = [d, f];
    if (mer) carte.getSource(SOURCE_GRIS).setData(mer);
    appliquer();
    ecrire();
    prevenir("");
  }

  const echec = () => prevenir("Ce jour n'a pas pu être chargé. Vérifie ta connexion.");

  function changerEtat(numero) {
    lecture = numero;
    bouton.classList.toggle("en-lecture", Boolean(numero)); // le style montre le bon dessin
    bouton.title = numero ? "Pause" : `Lire les ${jours.length} jours`;
    bouton.setAttribute("aria-label", bouton.title);
  }
  function arreter() {
    demande++; // un jour encore en chargement ne doit pas apparaître après la pause
    changerEtat(0);
  }

  /** Ajoute un jour après l'autre. Après une pause, on reprend où on en était ; sinon, on repart du premier jour. */
  async function jouer() {
    const moi = ++lectures;
    changerEtat(moi);
    for (let n = debut === 0 && fin < dernier ? fin + 1 : 0; n <= dernier && lecture === moi; n++) {
      const pause = new Promise((suite) => setTimeout(suite, UN_JOUR_MS));
      try {
        await montrer(0, n);
      } catch {
        echec();
        break;
      }
      if (n < dernier) charger(n + 1)?.catch(() => {}); // le suivant arrive pendant qu'on regarde celui-ci
      await pause;
    }
    if (lecture === moi) arreter();
  }

  function dessiner() {
    const total = (jour) => jour.avec_ais + jour.sans_ais;
    const haut = Math.max(...jours.map(total));
    barres.append(
      ...jours.map((jour) => {
        const barre = document.createElement("label");
        const nom = `${periode(jour.jour).slice(3)}, ${nombre(total(jour))} détections`;
        barre.title = nom;
        const choix = Object.assign(document.createElement("input"), { type: "radio", name: "jour", value: jour.jour });
        choix.setAttribute("aria-label", nom);
        const dessin = document.createElement("i");
        dessin.style.setProperty("--part", total(jour) / haut);
        dessin.style.setProperty("--sans", `${(100 * jour.sans_ais) / total(jour)}%`);
        const numero = Object.assign(document.createElement("span"), { textContent: Number(jour.jour.slice(8)) });
        barre.append(choix, dessin, numero);
        return barre;
      }),
    );
    bouton.addEventListener("click", () => (lecture ? arreter() : jouer()));
    barres.addEventListener("change", (e) => {
      arreter();
      const n = jours.findIndex((jour) => jour.jour === e.target.value);
      montrer(n, n).catch(() => {
        echec();
        ecrire(); // la barre choisie redevient celle que la carte montre
      });
    });
    arreter();
    ecrire();
  }

  cadre.hidden = jours.length < 2;
  if (!cadre.hidden) dessiner();
  return {
    appliquer,
    arreter,
    bilan: () => (jours.length ? bilan(jours, debut, fin) : null),
    periode: () => (jours.length ? periode(jours[debut].jour, jours[fin].jour) : undefined),
    couches: () => [...COUCHES, ...[...points.keys()].flatMap((n) => COUCHES.map((nom) => couche(nom, n))).filter((id) => carte.getLayer(id))],
  };
}
