// Garde la carte en mémoire : elle s'ouvre vite, et même sans connexion. Les avions, trop lourds, ont toujours besoin du réseau.
// Orbitarium peut demander à ce fichier de préparer Panoptès avant qu'on y passe.

const MEMOIRE = "panoptes-2";
const PAGES = [
  "./", "sources.html", "style.css", "passage.css", "icone.svg",
  "js/ailleurs.js", "js/avions.js", "js/bases.js", "js/bateaux.js", "js/brouillage.js", "js/carte.js", "js/demo.js", "js/detroits.js", "js/enquete.js", "js/feuille.js", "js/fiche.js", "js/frise.js", "js/incidents.js", "js/jours.js",
  "js/origine.js", "js/passage.js", "js/ports.js", "js/positions.js", "js/routes.js", "js/satellite.js", "js/sources.js",
  "vendor/maplibre-gl/maplibre-gl.css", "vendor/maplibre-gl/maplibre-gl.mjs", "vendor/maplibre-gl/maplibre-gl-worker.mjs",
];
// Un jour sans navires ou sans GPS n'a pas tous ces fichiers : ceux qui manquent sont sautés.
const DONNEES = [
  "journee.json", "demo.json", "demo_radar.jpg", "fond/terre.geojson", "fond/lacs.geojson", "fond/frontieres.geojson", "fond/noms.geojson",
  "fond/zone.geojson", "fond/nuit/niveaux.json", "gris_ciel.geojson", "gris_mer.geojson", "gps_brouillage.geojson", "gps_gris.geojson", "gps_origines.geojson",
  "cables_eaux_masquees.geojson", "cables_emodnet.geojson", "cables_openstreetmap.geojson", "navires.geojson", "passages.geojson", "jours/resume.json", "detroits.json", "incidents.json", "ports.json", "bases.json", "routes.geojson",
  "panoptes.geojson", "panoptes_bord.geojson", "ailleurs.geojson", "ailleurs_bord.geojson",
].map((nom) => `donnees/${nom}`);
// L'image satellite : la Terre entière d'avance (moins de 1 Mo), et les détails quand on s'approche. Elle date de 2016 et ne change
// jamais : ce qui est gardé n'est plus redemandé. Pour la remplacer un jour, change le nom de MEMOIRE.
const TERRE = [0, 1, 2, 3].flatMap((z) =>
  Array.from({ length: 4 ** z }, (_, i) => `donnees/fond/nuit/${z}/${i % 2 ** z}/${Math.floor(i / 2 ** z)}.webp`),
);
const FRAIS_MS = 9 * 60000; // GitHub Pages dit lui-même de garder ses fichiers 10 minutes
const DATE = "prepare-le";

const dater = (memoire) => memoire.put(DATE, new Response(String(Date.now())));
async function estFrais(memoire) {
  const date = await memoire.match(DATE);
  return Boolean(date) && Date.now() - Number(await date.text()) < FRAIS_MS;
}

/** La Terre passe après les pages, quatre morceaux à la fois : un décor ne doit pas faire attendre la carte. */
async function garderLaTerre() {
  const memoire = await caches.open(MEMOIRE);
  const reste = TERRE.values();
  const suivre = async () => {
    for (const nom of reste) {
      if (await memoire.match(nom)) continue;
      const reponse = await fetch(nom);
      if (reponse.ok) await memoire.put(nom, reponse);
    }
  };
  await Promise.all([suivre(), suivre(), suivre(), suivre()]);
}

async function preparer() {
  const memoire = await caches.open(MEMOIRE);
  if (await estFrais(memoire)) return;
  const lire = async (nom) => [nom, await fetch(nom, { cache: "no-cache" })];
  const [pages, donnees] = await Promise.all([PAGES, DONNEES].map((noms) => Promise.all(noms.map(lire))));
  // Tout ou rien pour les pages : des fichiers de deux versions différentes ne marcheraient pas ensemble.
  const manque = pages.find(([, reponse]) => !reponse.ok);
  if (manque) throw new Error(`${manque[0]} : ${manque[1].status}`);
  await Promise.all([...pages, ...donnees].filter(([, reponse]) => reponse.ok).map(([nom, reponse]) => memoire.put(nom, reponse)));
  await dater(memoire);
}

self.addEventListener("install", (e) => e.waitUntil(preparer().then(() => self.skipWaiting())));
self.addEventListener("activate", (e) =>
  e.waitUntil(
    caches
      .keys()
      .then((noms) => Promise.all(noms.filter((nom) => nom.startsWith("panoptes-") && nom !== MEMOIRE).map((nom) => caches.delete(nom))))
      .then(() => self.clients.claim()),
  ),
);
self.addEventListener("message", (e) => {
  // « preparer » vient d'Orbitarium, « terre » de la carte une fois affichée. S'il manque un morceau, on réessaiera.
  if (e.data === "preparer") e.waitUntil(preparer().then(garderLaTerre).catch(() => {}));
  if (e.data === "terre") e.waitUntil(garderLaTerre().catch(() => {}));
});

/** Ce qui vient d'être vérifié sort de la mémoire. Sinon le réseau d'abord, et la mémoire s'il ne répond pas. */
async function repondre(requete) {
  const memoire = await caches.open(MEMOIRE);
  const nom = requete.url.split(/[?#]/)[0]; // MapLibre ajoute « ?v=… » à l'adresse de son fichier de calcul : on ne garde que le nom
  const garde = () => memoire.match(nom);
  if (nom.endsWith(".webp") || (await estFrais(memoire))) {
    const reponse = await garde();
    if (reponse) return reponse;
  }
  try {
    const reponse = await fetch(requete);
    if (reponse.ok) await memoire.put(nom, reponse.clone());
    return reponse;
  } catch (erreur) {
    const reponse = (await garde()) ?? (requete.mode === "navigate" ? await memoire.match("./") : null);
    if (reponse) return reponse;
    throw erreur;
  }
}

self.addEventListener("fetch", (e) => {
  const { method, url } = e.request;
  // Seulement les fichiers de Panoptès : Orbitarium, à la même adresse, a son propre cache.
  if (method !== "GET" || !url.startsWith(self.registration.scope) || url.includes("/donnees/avions/")) return;
  e.respondWith(repondre(e.request));
});
