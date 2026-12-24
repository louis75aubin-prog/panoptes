// Relie Orbitarium et Panoptès : le sélecteur « Espace | Mer », et le passage d'un globe à l'autre.
// Ce fichier est le même dans les dépôts orbitarium et panoptes. Change les deux à la fois : un test le vérifie.
//
// Au départ, le globe zoome sur l'Europe et sa dernière image est mise de côté. La page suivante affiche cette image
// avant tout le reste, s'ouvre dessous au même cadrage, puis l'efface. Ce n'est pas un module : un module attendrait
// que toute la page soit lue, et on verrait un écran vide avant l'image.
(() => {
  const SITES = { espace: { nom: "Espace", adresse: "../orbitarium/" }, mer: { nom: "Mer", adresse: "../panoptes/" } };
  const ici = document.currentScript.dataset.ici;
  const autre = ici === "mer" ? "espace" : "mer";
  const CLE = "passage";
  const ZOOM_MS = 260;
  const FONDU_MS = 160; // le même temps que dans passage.css
  const TROP_LONG_MS = 900; // si le globe ne répond pas, on part quand même
  const PERIME_MS = 15000; // une image plus vieille vient d'un passage abandonné
  const REPREPARER_MS = 8 * 60000; // l'autre site garde ce qu'il a préparé pendant 9 minutes
  const reduit = matchMedia("(prefers-reduced-motion: reduce)");
  const attendre = (ms) => new Promise((suite) => setTimeout(suite, ms));

  /** Le cadrage de l'Europe, commun aux deux sites : un lieu, sa place à l'écran, et le rayon de la Terre en pixels. */
  function cadre(largeur = innerWidth, hauteur = innerHeight) {
    const couche = hauteur <= 480;
    const grand = largeur >= 900 && !couche;
    const gauche = grand ? 336 : 0;
    const large = couche ? largeur / 2 : largeur - gauche;
    const haut = grand || couche ? hauteur : hauteur - Math.min(188, hauteur * 0.4);
    return { lat: 52, lon: 13, x: gauche + large / 2, y: haut / 2, rayon: Math.min(large / 0.62, haut / 0.75) };
  }

  // --- Le sélecteur ---
  const barre = document.createElement("nav");
  barre.className = "passage";
  barre.setAttribute("aria-label", "Espace ou mer");
  for (const [cle, { nom, adresse }] of Object.entries(SITES)) {
    const lien = document.createElement("a");
    lien.href = cle === ici ? "./" : adresse;
    lien.textContent = nom;
    lien.dataset.passage = cle;
    barre.append(lien);
  }
  function marquer(site) {
    barre.dataset.ici = site;
    for (const lien of barre.children) {
      if (lien.dataset.passage === site) lien.setAttribute("aria-current", "page");
      else lien.removeAttribute("aria-current");
    }
  }
  marquer(ici);
  document.body.append(barre);
  const bande = document.createElement("div"); // la couleur de la bande de l'heure sur iPhone : voir passage.css
  bande.className = "passage-heure";
  document.body.append(bande);

  const avis = document.createElement("p");
  avis.className = "passage-avis";
  avis.setAttribute("role", "status");
  avis.hidden = true;
  document.body.append(avis);

  // --- L'arrivée ---
  let recu = null;
  try {
    recu = JSON.parse(sessionStorage.getItem(CLE));
    sessionStorage.removeItem(CLE); // une page rechargée s'ouvre normalement
  } catch {
    // navigation privée : pas d'image, le lien marche quand même
  }
  if (recu?.vers !== ici || Date.now() - recu.quand > PERIME_MS) recu = null;

  let voile = null;
  let fini;
  const fin = new Promise((suite) => (fini = suite));
  if (recu?.image) {
    voile = document.createElement("div");
    voile.className = "passage-image";
    const image = new Image();
    image.alt = "";
    image.decoding = "sync"; // prête dès la première image de la page
    image.src = recu.image;
    for (const [cote, px] of Object.entries(recu.place)) image.style[cote] = `${px}px`;
    voile.append(image);
    document.body.append(voile);
    setTimeout(montrer, 8000); // quoi qu'il arrive, l'image finit par s'en aller
  } else {
    fini();
  }

  /** Le globe est dessiné au bon endroit : l'image peut s'effacer. */
  function montrer() {
    if (voile && !voile.classList.contains("efface")) {
      voile.classList.add("efface");
      setTimeout(() => {
        voile.remove();
        api.duree = Date.now() - recu.quand; // du toucher à la fin du fondu, pour les essais
        fini();
      }, FONDU_MS);
    }
    return fin;
  }

  // --- Le départ ---
  let globe = null; // ce que le site sait faire : viser(cadre, ms), photo() et revenir()
  let enRoute = false;

  /** Une copie réduite du globe. À appeler juste après son dessin : la carte graphique efface ensuite l'original. */
  function photographier() {
    const source = globe.photo();
    const { left, top, width, height } = source.getBoundingClientRect();
    const finesse = Math.min(1.5, devicePixelRatio || 1);
    const copie = document.createElement("canvas");
    copie.width = Math.round(width * finesse);
    copie.height = Math.round(height * finesse);
    copie.getContext("2d").drawImage(source, 0, 0, copie.width, copie.height);
    return { image: copie.toDataURL("image/jpeg", 0.82), place: { left, top, width, height } };
  }

  async function aller(vers, ancre = "") {
    if (enRoute) return;
    enRoute = true;
    const quand = Date.now();
    const adresse = new URL(SITES[vers].adresse, location.href);
    if (!(await enMemoire(adresse)) && !(await joignable(adresse))) return prevenir(vers);
    marquer(vers);
    document.documentElement.classList.add("passage-part"); // chaque site efface ses panneaux dans son style.css
    if (globe) {
      try {
        const zoom = reduit.matches ? attendre(0) : globe.viser(cadre(), ZOOM_MS);
        await Promise.race([zoom, attendre(TROP_LONG_MS)]);
        sessionStorage.setItem(CLE, JSON.stringify({ vers, quand, sansZoom: reduit.matches, ...photographier() }));
      } catch (erreur) {
        console.error(erreur); // sans image, on change de site quand même
      }
    }
    adresse.hash = ancre;
    location.assign(adresse);
  }
  const enMemoire = async (adresse) => Boolean(await globalThis.caches?.match(adresse.href).catch(() => null));
  /** Un iPhone peut se croire connecté alors que rien ne passe. On demande donc la page : si elle vient, elle est déjà lue. */
  const joignable = (adresse) => Promise.race([fetch(adresse).then(() => true, () => false), attendre(TROP_LONG_MS).then(() => navigator.onLine)]);

  let cacherAvis = null;
  function prevenir(vers) {
    enRoute = false;
    avis.textContent = `Pas de connexion. Ouvre « ${SITES[vers].nom} » une fois avec Internet, il marchera ensuite sans.`;
    avis.hidden = false;
    clearTimeout(cacherAvis);
    cacherAvis = setTimeout(() => (avis.hidden = true), 5000);
  }

  // Tous les liens marqués « data-passage » passent par ici : le sélecteur, et ceux des fiches.
  document.addEventListener("click", (e) => {
    const lien = e.target.closest?.("a[data-passage]");
    if (!lien || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return; // ouvrir dans un autre onglet reste possible
    e.preventDefault();
    if (lien.dataset.passage !== ici) aller(lien.dataset.passage, lien.hash);
  });
  // Bouton « retour » du navigateur : la page revient telle qu'on l'a quittée, zoomée et sans panneaux.
  addEventListener("pageshow", (e) => {
    if (!e.persisted) return;
    enRoute = false;
    marquer(ici);
    document.documentElement.classList.remove("passage-part");
    globe?.revenir();
  });

  // --- Garder les deux sites en mémoire, pour qu'ils s'ouvrent vite et même sans connexion ---
  async function preparer() {
    if (document.visibilityState !== "visible" || navigator.connection?.saveData) return;
    for (const [cle, { adresse }] of Object.entries(SITES)) {
      try {
        const inscription = await navigator.serviceWorker.register(`${adresse}sw.js`, { scope: adresse });
        // Le site affiché se met à jour tout seul en servant ses pages. L'autre doit être prévenu.
        if (cle === autre) (inscription.active ?? inscription.waiting ?? inscription.installing)?.postMessage("preparer");
      } catch {
        // l'autre site n'est pas là, par exemple quand on essaie celui-ci tout seul sur son ordinateur
      }
    }
  }

  /** Le site est affiché : il dit ce qu'il sait faire, et l'autre commence à se préparer. */
  function brancher(savoirFaire) {
    globe = savoirFaire;
    if (!("serviceWorker" in navigator)) return;
    setTimeout(preparer, 1500);
    setInterval(preparer, REPREPARER_MS);
    document.addEventListener("visibilitychange", preparer); // on revient sur l'appli après l'avoir quittée longtemps
  }

  const api = { cadre, montrer, fin, brancher, aller, arrivee: recu, duree: null };
  globalThis.passage = api;
})();
