// Lit les fichiers d'avions préparés par panoptes.carte_exporter.
// Un avion = 4 nombres : longitude, latitude, altitude, vitesse (avec la méthode).

const NOMBRES_PAR_AVION = 4;

/** Transforme les avions n° `debut` à `fin` en objets que la carte sait dessiner. */
export function decoder(points, debut, fin, { codage, zone, altitudes }) {
  const [ouest, sud, est, nord] = zone.limites;
  const features = [];
  for (let n = debut; n < fin; n++) {
    const [x, y, a, v] = points.subarray(n * NOMBRES_PAR_AVION, (n + 1) * NOMBRES_PAR_AVION);

    let altitude = null;
    let tranche = "inconnue";
    if (a === codage.altitude_sol) {
      tranche = "sol";
    } else if (a !== codage.altitude_inconnue) {
      altitude = a - codage.altitude_decalage;
      tranche = altitude < altitudes.basse ? "basse" : altitude < altitudes.haute ? "moyenne" : "haute";
    }

    // Les 12 premiers bits sont la vitesse, les 2 derniers disent la méthode.
    const vitesse = v & codage.vitesse_inconnue;
    const methode = v & codage.methode_mlat ? "mlat" : v & codage.methode_autre ? "autre" : "adsb";

    features.push({
      type: "Feature",
      properties: {
        tranche,
        altitude,
        vitesse: vitesse === codage.vitesse_inconnue ? null : vitesse,
        methode,
      },
      geometry: {
        type: "Point",
        coordinates: [ouest + (x / 65535) * (est - ouest), sud + (y / 65535) * (nord - sud)],
      },
    });
  }
  return { type: "FeatureCollection", features };
}

/** Prépare une fonction qui donne les avions de n'importe quelle minute de la journée. */
export function chargeur(journee) {
  const comptes = journee.avions_par_minute.toutes;
  const heures = new Map(); // chaque heure n'est téléchargée qu'une fois

  function chargerHeure(heure) {
    if (!heures.has(heure)) {
      const nom = String(heure).padStart(2, "0");
      const promesse = fetch(`donnees/avions/${nom}.bin`).then(async (reponse) => {
        if (!reponse.ok) throw new Error(`Le fichier des avions de ${nom} h est introuvable.`);
        return new Uint16Array(await reponse.arrayBuffer());
      });
      promesse.catch(() => heures.delete(heure)); // pour pouvoir réessayer
      heures.set(heure, promesse);
    }
    return heures.get(heure);
  }

  return async function avionsDeLaMinute(minute) {
    const heure = Math.floor(minute / 60);
    const points = await chargerHeure(heure);
    if (heure < 23 && minute % 60 > 40) chargerHeure(heure + 1).catch(() => {}); // prend de l'avance

    // Les points sont rangés par minute : on saute ceux des minutes d'avant.
    let debut = 0;
    for (let m = heure * 60; m < minute; m++) debut += comptes[m];
    return decoder(points, debut, debut + comptes[minute], journee);
  };
}
