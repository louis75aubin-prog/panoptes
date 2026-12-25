// La démo du lancement : un vrai test du moteur, raconté en 30 secondes.
// Un navire connu, son signal caché, les trajets possibles, l'image radar, la réponse du moteur, puis la vraie.

import { lier, positions, pourcent } from "./enquete.js";

const VIDE = { type: "FeatureCollection", features: [] };
const SOURCES = ["demo-trajet", "demo-navire", "demo-points"];
const COUCHES = ["demo-radar", "demo-trajet", "demo-points", "demo-navire"];
const VOL_MS = 3000; // le voyage de la caméra jusqu'au navire
const PAUSE_MAX_MS = 1000;
const LARGE = [1.7, 0.9]; // au début, on voit ces degrés autour du navire : assez pour reconnaître les côtes
export const ZOOM_MAX = 10; // l'image radar est nette : on peut s'en approcher

const point = (coordinates, properties = {}) => ({ type: "Feature", properties, geometry: { type: "Point", coordinates } });
const ligne = (coordinates) => ({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates } });
const collection = (features) => ({ type: "FeatureCollection", features });
const borner = (x) => Math.min(Math.max(x, 0), 1);

/** Ce que raconte chaque étape, et pendant combien de temps. En tout : 30 secondes. */
export function etapes(d) {
  const jour = new Date(`${d.jour}T12:00:00Z`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  const reponse = d.candidats[0];
  const juste = d.reponse === "point" && reponse.nom === d.vrai;
  return [
    { ms: 7000, phrase: `${d.lieu}, un vrai ${d.type} de ${d.longueur_m} m envoie sa position.` },
    { ms: 4000, phrase: `Pour ce test, je cache son signal pendant ${d.heures} heures.` },
    { ms: 6500, phrase: `Le moteur imagine ${d.imagines} trajets possibles, sans connaître la suite.` },
    { ms: 4500, phrase: `Puis un satellite radar passe : ${d.points.length} points ne disent pas qui ils sont.` },
    {
      ms: 4000,
      phrase: {
        point: `Réponse du moteur : c'est le point ${reponse.nom}, à ${pourcent(reponse.p)}.`,
        aucun: "Réponse du moteur : aucun de ces points.",
        ne_sait_pas: "Réponse du moteur : je ne sais pas.",
      }[d.reponse],
    },
    {
      ms: 4000,
      phrase: `Vraie réponse, en blanc : c'était ${juste ? "bien " : ""}le point ${d.vrai}.`,
      detail:
        `Test du ${jour}, choisi parce qu'il est clair. En tout, au Danemark, quand le moteur désigne un point ` +
        `en étant sûr à 80 % ou plus, il a raison ${d.essais.justes} fois sur ${d.essais.reponses}.`,
    },
  ];
}

/** Le début d'un trajet, jusqu'à cette part de sa durée. Entre deux positions, on avance en ligne droite. */
export function debut(trajet, part) {
  const ou = borner(part) * (trajet.length - 1);
  const k = Math.min(Math.floor(ou), trajet.length - 2);
  const [a, b] = [trajet[k], trajet[k + 1]];
  return [...trajet.slice(0, k + 1), a.map((v, i) => v + (ou - k) * (b[i] - v))];
}

/** Le rectangle qui contient tous ces lieux. */
export function autour(lieux) {
  const [lons, lats] = [lieux.map((l) => l[0]), lieux.map((l) => l[1])];
  return [Math.min(...lons), Math.min(...lats), Math.max(...lons), Math.max(...lats)];
}

function ajouterLesCouches(carte, couleur, d) {
  carte.addSource("demo-radar", { type: "image", url: "donnees/demo_radar.jpg", coordinates: d.radar });
  const mention = `Contains modified Copernicus Sentinel data ${d.jour.slice(0, 4)} | AIS : autorité maritime danoise`;
  for (const nom of SOURCES) carte.addSource(nom, { type: "geojson", data: VIDE, attribution: mention });
  const dessous = "bateaux"; // les trajets imaginés passent au-dessus de l'image
  carte.addLayer(
    { id: "demo-radar", type: "raster", source: "demo-radar", paint: { "raster-opacity": 0, "raster-fade-duration": 0 } },
    dessous,
  );
  carte.addLayer({
    id: "demo-trajet",
    type: "line",
    source: "demo-trajet",
    layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": couleur("avion"), "line-width": 3 },
  });
  carte.addLayer({
    id: "demo-points",
    type: "circle",
    source: "demo-points",
    paint: { "circle-color": "transparent", "circle-radius": 12, "circle-stroke-color": couleur("gris"), "circle-stroke-width": 1.5 },
  });
  carte.addLayer({
    id: "demo-navire",
    type: "circle",
    source: "demo-navire",
    paint: { "circle-color": couleur("avion"), "circle-radius": 6, "circle-stroke-color": couleur("mer"), "circle-stroke-width": 2 },
  });
}

export function creerDemo(carte, d, { couleur, cadrer, place, quandFinie }) {
  const $ = (id) => document.getElementById(id);
  const carton = $("demo");
  const sansMouvement = matchMedia("(prefers-reduced-motion: reduce)");
  const recit = etapes(d);
  const silence = d.heures * 60;
  const poser = (source, objets) => carte.getSource(source)?.setData(collection(objets));
  const coupure = d.avant.at(-1);
  const lieux = d.candidats.map((c) => [c.lon, c.lat]);
  const autres = d.points.filter((p) => !lieux.some((l) => l[0] === p[0] && l[1] === p[1]));
  const cadrerLesPoints = () => cadrer(autour([...d.points, ...lieux]), { duration: 1500, maxZoom: ZOOM_MAX });
  let enCours = 0; // change à chaque départ et à chaque arrêt, pour arrêter la lecture précédente

  // Chaque étape a une barre qui se remplit, comme dans une story.
  const barres = recit.map(() => document.createElement("i"));
  $("demo-etapes").replaceChildren(...barres);

  /** Ce qu'on voit au début de chaque étape. */
  const entrer = [
    () => cadrer(autour([-1, 1].map((cote) => coupure.map((v, i) => v + cote * LARGE[i]))), { duration: VOL_MS }),
    () => {
      poser("demo-navire", []);
      poser("signaux", [point(coupure, { ouvert: true })]);
    },
    () => cadrer(autour([coupure, ...d.pas.at(-1)]), { duration: 1500 }),
    () => {
      cadrerLesPoints();
      poser("demo-points", d.points.map((c) => point(c)));
    },
    () => {
      poser("demo-points", autres.map((c) => point(c)));
      poser("candidats", d.candidats.map((c, i) => point(lieux[i], { nom: `${c.nom} ${pourcent(c.p)}` })));
    },
    cadrerLesPoints, // le carton est plus haut à la fin : on garde tous les points visibles
  ];

  /** Ce qui bouge pendant l'étape. part va de 0 à 1. */
  const animer = [
    (part) => {
      const trajet = debut(d.avant, (part * recit[0].ms - VOL_MS * 0.6) / (recit[0].ms - VOL_MS * 0.6));
      poser("demo-trajet", [ligne(trajet)]);
      poser("demo-navire", [point(trajet.at(-1))]);
    },
    () => {},
    (part) => poser("bateaux", positions(d.pas, silence, borner(part * 1.1) * silence).map((c) => point(c))),
    (part) => carte.setPaintProperty("demo-radar", "raster-opacity", borner(part * 4)),
    () => {},
    (part) => {
      const trajet = debut(d.apres, part * 1.6);
      poser("demo-trajet", [ligne([...d.avant, ...trajet])]);
      poser("demo-navire", [point(trajet.at(-1))]);
    },
  ];

  function montrerEtape(k) {
    const { phrase, detail = "" } = recit[k];
    $("demo-phrase").textContent = lier(phrase);
    $("demo-detail").textContent = lier(detail);
    $("demo-detail").hidden = !detail;
    const derniere = k === recit.length - 1;
    $("demo-passer").hidden = derniere;
    $("demo-finir").hidden = !derniere;
    place(innerHeight - carton.getBoundingClientRect().top); // le carton cache le bas de la carte
    entrer[k]();
  }

  /** Efface tout. Répond « vrai » si la démo était à l'écran. */
  function arreter() {
    const visible = !carton.hidden;
    enCours += 1;
    carton.hidden = true;
    for (const id of COUCHES) if (carte.getLayer(id)) carte.removeLayer(id);
    for (const id of ["demo-radar", ...SOURCES]) if (carte.getSource(id)) carte.removeSource(id);
    for (const id of ["bateaux", "candidats", "signaux"]) poser(id, []);
    return visible;
  }

  function jouer() {
    arreter();
    const moi = enCours;
    ajouterLesCouches(carte, couleur, d);
    carton.hidden = false;
    barres.forEach((b) => b.style.setProperty("--part", 0));
    let [k, ecoule, derniere] = [0, 0, null];
    montrerEtape(0);
    const image = (maintenant) => {
      if (moi !== enCours) return;
      // Page cachée puis rouverte : la démo reprend où elle en était. Téléphone lent : elle dure quand même 30 secondes.
      ecoule += Math.min(maintenant - (derniere ?? maintenant), PAUSE_MAX_MS);
      derniere = maintenant;
      const part = borner(ecoule / recit[k].ms);
      barres[k].style.setProperty("--part", part);
      animer[k](sansMouvement.matches ? 1 : part);
      if (part === 1) {
        if (k === recit.length - 1) return;
        k += 1;
        ecoule = 0;
        montrerEtape(k);
      }
      requestAnimationFrame(image);
    };
    requestAnimationFrame(image);
  }

  $("demo-passer").addEventListener("click", quandFinie);
  $("demo-finir").addEventListener("click", quandFinie);
  return { jouer, arreter };
}
