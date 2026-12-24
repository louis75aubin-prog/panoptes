// La frise du bas : la courbe des avions captés et le curseur de la journée.

const MINUTES = 1440;
const DERNIERE = MINUTES - 1;
const MINUTES_PAR_SECONDE = 10; // vitesse de lecture

const deuxChiffres = (n) => String(n).padStart(2, "0");
export const heure = (minute) => `${deuxChiffres(Math.floor(minute / 60))} h ${deuxChiffres(minute % 60)}`;
export const nombre = (n) => n.toLocaleString("fr-FR");

export function creerFrise(journee, quandLaMinuteChange) {
  const $ = (id) => document.getElementById(id);
  const curseur = $("curseur");
  const bulle = $("bulle");
  const graphique = $("graphique");
  const bouton = $("lecture");
  const heureDeParis = new Intl.DateTimeFormat("fr-FR", {
    timeZone: "Europe/Paris",
    hour: "2-digit",
    minute: "2-digit",
  });

  let comptes = journee.avions_par_minute.toutes;
  let minute = Number(curseur.value);

  function dessiner() {
    // Le haut du graphique est un nombre rond, un peu au-dessus du maximum.
    const maximum = Math.max(...comptes, 1);
    const puissance = 10 ** Math.floor(Math.log10(maximum));
    const haut = [1, 2, 4, 5, 10].map((k) => k * puissance).find((k) => k >= maximum);
    const y = (n) => (100 - (n / haut) * 100).toFixed(2);
    const ligne = comptes.map((n, m) => `${m},${y(n)}`).join("L");
    $("courbe").setAttribute("d", `M${ligne}`);
    $("surface").setAttribute("d", `M0,100L${ligne}L${DERNIERE},100Z`);
    $("echelle").textContent = `${nombre(haut)} avions`;
  }

  function ecrire() {
    const instant = new Date(`${journee.jour}T00:00:00Z`);
    instant.setUTCMinutes(minute);
    $("heure").textContent = heure(minute);
    $("paris").textContent = `${heureDeParis.format(instant).replace(":", " h ")} à Paris`;
    $("compte").textContent = nombre(comptes[minute]);
    curseur.value = minute;
    curseur.setAttribute("aria-valuetext", `${heure(minute)}, ${nombre(comptes[minute])} avions captés`);
  }

  function aller(nouvelle) {
    minute = nouvelle;
    ecrire();
    return quandLaMinuteChange(minute);
  }

  // --- Lecture automatique ---
  let enLecture = false;

  function changerEtat(lecture) {
    enLecture = lecture;
    bouton.classList.toggle("en-lecture", lecture); // le style montre le bon dessin
    bouton.title = lecture ? "Pause" : "Lire la journée";
    bouton.setAttribute("aria-label", bouton.title);
  }
  const arreter = () => changerEtat(false);

  async function lire() {
    changerEtat(true);
    if (minute === DERNIERE) minute = -1; // déjà à la fin : on repart de minuit
    while (enLecture && minute < DERNIERE) {
      const pause = new Promise((suite) => setTimeout(suite, 1000 / MINUTES_PAR_SECONDE));
      await aller(minute + 1); // on attend que la carte ait suivi
      await pause;
    }
    arreter();
  }

  bouton.addEventListener("click", () => (enLecture ? arreter() : lire()));
  curseur.addEventListener("input", () => {
    arreter();
    aller(Number(curseur.value));
  });

  // --- Lecture du graphique au survol ---
  graphique.addEventListener("pointermove", (evenement) => {
    const cadre = graphique.getBoundingClientRect();
    const part = Math.min(Math.max((evenement.clientX - cadre.left) / cadre.width, 0), 1);
    const m = Math.round(part * DERNIERE);
    bulle.hidden = false;
    bulle.style.left = `${part * 100}%`;
    bulle.textContent = `${nombre(comptes[m])} avions à ${heure(m)}`;
  });
  graphique.addEventListener("pointerleave", () => (bulle.hidden = true));

  dessiner();
  ecrire();
  return {
    allerA(nouvelle) {
      arreter();
      return aller(nouvelle);
    },
    demarrer: () => aller(minute),
    changerDeTranche(tranche) {
      comptes = journee.avions_par_minute[tranche];
      dessiner();
      ecrire();
    },
  };
}
