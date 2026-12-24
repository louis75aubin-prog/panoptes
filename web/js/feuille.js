// Le panneau. Sur ordinateur : une colonne fixe. Sur téléphone : il glisse depuis le bas, à trois hauteurs, comme sur Orbitarium.

const NIVEAUX = ["bas", "milieu", "haut"];
const BOUGE_PX = 6; // en dessous, c'est un toucher, pas un glissement
const ELAN_MS = 180; // un geste rapide emmène le panneau plus loin que le doigt

/** La hauteur la plus proche de là où le geste allait finir. */
export function niveauVise(hauteurs, hauteur, vitesse) {
  const vise = hauteur + vitesse * ELAN_MS;
  return NIVEAUX.reduce((a, b) => (Math.abs(hauteurs[b] - vise) < Math.abs(hauteurs[a] - vise) ? b : a));
}

export function creerFeuille(quandLaPlaceChange) {
  const panneau = document.getElementById("panneau");
  const contenu = document.getElementById("contenu");
  const poignee = document.getElementById("poignee");
  // La même limite que dans style.css.
  const glisse = matchMedia("(max-width: 899px) and (min-height: 481px)");
  let niveau = "bas";
  let place = null; // la hauteur que le panneau prend sur la carte
  let montree = "accueil";
  let avant = null; // là où était le clavier avant d'ouvrir une fiche, pour y revenir

  function hauteurs() {
    const libre = innerHeight;
    const selecteur = document.querySelector(".passage").getBoundingClientRect().bottom; // « Espace | Mer » reste toujours visible
    // Une fiche avec un bouton s'ouvre assez haut pour qu'on le voie tout de suite.
    const bouton = montree === "fiche" && contenu.querySelector("#fiche .lien:not([hidden])");
    const utile = bouton ? bouton.getBoundingClientRect().bottom - panneau.getBoundingClientRect().top + contenu.scrollTop + 16 : 188;
    return { bas: Math.min(utile, libre * 0.4), milieu: Math.round(libre * 0.5), haut: Math.max(200, libre - selecteur - 12) };
  }

  function poser(nouveau) {
    niveau = nouveau;
    panneau.classList.toggle("bas", niveau === "bas");
    document.body.dataset.panneau = niveau;
    if (glisse.matches && niveau === "bas") contenu.scrollTop = 0;
    poignee.setAttribute("aria-expanded", String(niveau !== "bas"));
    const hauteur = hauteurs()[niveau];
    document.body.style.setProperty("--haut", `${hauteur}px`);
    // Tout en haut, le panneau cache la carte : inutile de la recadrer pour si peu de place.
    const nouvelle = !glisse.matches ? 0 : niveau === "haut" ? place : hauteur;
    if (nouvelle === place) return;
    place = nouvelle;
    quandLaPlaceChange(place);
  }

  let prise = null;
  function debut(e) {
    if (!glisse.matches) return;
    // Panneau en bas, tout le contenu sert de poignée. Plus haut, il défile normalement.
    if (e.currentTarget === contenu && (niveau !== "bas" || e.target.closest("input, select"))) return;
    prise = { id: e.pointerId, y: e.clientY, hauteur: panneau.offsetHeight, quand: performance.now(), cible: e.currentTarget };
  }
  function suite(e) {
    if (e.pointerId !== prise?.id) return;
    const ecart = prise.y - e.clientY;
    if (prise.derniere == null) {
      if (Math.abs(ecart) < BOUGE_PX) return;
      prise.cible.setPointerCapture(prise.id);
      panneau.classList.add("tire");
    }
    prise.derniere = Math.max(70, Math.min(hauteurs().haut, prise.hauteur + ecart));
    document.body.style.setProperty("--haut", `${prise.derniere}px`);
  }
  function fin(e) {
    if (e.pointerId !== prise?.id) return;
    const { derniere, hauteur, quand } = prise;
    prise = null;
    panneau.classList.remove("tire");
    if (derniere == null) return;
    // Glisser n'est pas toucher : le clic qui suit le geste est ignoré.
    const ignorer = (clic) => {
      clic.stopPropagation();
      clic.preventDefault();
    };
    addEventListener("click", ignorer, true);
    setTimeout(() => removeEventListener("click", ignorer, true), 60);
    poser(niveauVise(hauteurs(), derniere, (derniere - hauteur) / (performance.now() - quand)));
  }
  for (const zone of [poignee, contenu]) zone.addEventListener("pointerdown", debut);
  // La suite s'écoute partout : une souris rapide sort de la poignée avant que le panneau la suive.
  addEventListener("pointermove", suite);
  addEventListener("pointerup", fin);
  addEventListener("pointercancel", fin);
  poignee.addEventListener("click", () => poser({ bas: "milieu", milieu: "haut", haut: "bas" }[niveau]));
  addEventListener("resize", () => poser(niveau));

  // « En savoir plus » s'ouvre : le panneau monte pour montrer le texte. L'événement ne remonte pas, d'où le « true ».
  contenu.addEventListener("toggle", (e) => e.target.open && niveau === "bas" && poser("milieu"), true);
  // Au clavier, on peut arriver sur un bouton caché sous le bord de l'écran.
  contenu.addEventListener("focusin", (e) => {
    const cache = e.target.getBoundingClientRect().bottom > innerHeight;
    if (glisse.matches && niveau === "bas" && cache && e.target.matches(":focus-visible")) poser("milieu");
  });

  /** Une seule chose à la fois dans le panneau : l'accueil, la fiche d'un point ou une enquête. */
  function montrer(id, hauteur = "bas") {
    if (montree === "accueil" && id !== "accueil") avant = document.activeElement;
    montree = id;
    for (const partie of contenu.children) partie.hidden = partie.id !== id;
    contenu.scrollTop = 0;
    poser(hauteur);
    const cible = id === "accueil" ? avant : document.querySelector(`#${id} h2`);
    cible?.focus({ preventScroll: true });
  }

  /** Après la démo, qui se servait de cette place. */
  function actualiser() {
    place = null;
    poser(niveau);
  }

  poser("bas");
  return { poser, montrer, actualiser };
}
