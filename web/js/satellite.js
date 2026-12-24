// L'image satellite sous la carte : la même Terre que dans Orbitarium. Préparée par panoptes.satellite.
// Elle cache le dessin des continents. Si elle manque, ce dessin reste visible et la carte marche quand même.

const ADRESSE = new URL("donnees/fond/satellite/", document.baseURI);
const LUMIERE = [0.04, 0.66]; // du plus sombre au plus clair : les forêts ne sont pas noires, et les noms ressortent sur le désert
const COULEURS = -0.2; // et un peu moins vive, comme dans Orbitarium

/** Les morceaux de Terre préparés, du plus large au plus proche. Aucun si l'image n'est pas là. */
export async function lireLeSatellite() {
  try {
    const reponse = await fetch(`${ADRESSE}niveaux.json`);
    return reponse.ok ? await reponse.json() : [];
  } catch {
    return [];
  }
}

const nomDe = (niveau) => `satellite-${niveau.nom}`;

export const sources = (niveaux) =>
  Object.fromEntries(
    niveaux.map((niveau) => [
      nomDe(niveau),
      {
        type: "raster",
        tiles: [`${ADRESSE}{z}/{x}/{y}.webp`],
        tileSize: 256, // les images font 512 pixels : deux fois plus fines, pour l'écran d'un téléphone
        bounds: niveau.limites,
        minzoom: niveau.de,
        maxzoom: niveau.a,
        attribution: "Terre : NASA Earth Observatory",
      },
    ]),
  );

export const couches = (niveaux) =>
  niveaux.map((niveau) => ({
    id: nomDe(niveau),
    type: "raster",
    source: nomDe(niveau),
    paint: {
      "raster-brightness-min": LUMIERE[0],
      "raster-brightness-max": LUMIERE[1],
      "raster-saturation": COULEURS,
      "raster-fade-duration": niveau.de === 0 ? 0 : 300, // le premier doit être prêt quand on arrive d'Orbitarium
    },
  }));
