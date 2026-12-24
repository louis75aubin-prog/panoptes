// L'image satellite sous la carte : la même Terre que dans Orbitarium. Préparée par panoptes.satellite, de jour et de nuit.
// Elle cache le dessin des continents. Si elle manque, ce dessin reste visible et la carte marche quand même.

// lumiere : du plus sombre au plus clair. couleurs : en dessous de 0, l'image est moins vive.
const FONDS = {
  jour: { image: "satellite", annee: 2004, lumiere: [0.04, 0.66], couleurs: -0.2 }, // les forêts ne sont pas noires, et les noms ressortent sur le désert
  // De nuit, les villes brillent un peu moins que les bateaux. De près elles remplissent l'écran : elles s'adoucissent encore.
  // Leur or est pâli : sinon une ville ressemble à un point orange « sans signal ».
  nuit: { image: "nuit", annee: 2016, lumiere: [0, ["interpolate", ["linear"], ["zoom"], 4, 0.85, 8, 0.5]], couleurs: -0.6 },
};
// La nuit par défaut, comme dans Orbitarium. Pour revoir le jour : ajouter « ?fond=jour » à l'adresse.
const FOND = FONDS[new URLSearchParams(location.search).get("fond")] ?? FONDS.nuit;
export const ANNEE = FOND.annee;
const ADRESSE = new URL(`donnees/fond/${FOND.image}/`, document.baseURI);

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
      "raster-brightness-min": FOND.lumiere[0],
      "raster-brightness-max": FOND.lumiere[1],
      "raster-saturation": FOND.couleurs,
      "raster-fade-duration": niveau.de === 0 ? 0 : 300, // le premier doit être prêt quand on arrive d'Orbitarium
    },
  }));
