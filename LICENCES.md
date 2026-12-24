# Licences

Un fichier de données n'est publié que s'il est dans ce tableau : `site_preparer.py` le lit et refuse les autres.

Le site est gratuit, sans publicité et **non commercial** : Global Fishing Watch et xView3 l'exigent.

## Données du site

| Fichiers | Vient de | Licence | Ce que j'ai changé |
|---|---|---|---|
| `avions/*.bin` | [adsb.lol](https://github.com/adsblol/globe_history_2026) | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) | une position par minute, sans aucun numéro d'avion |
| `gps_*.geojson`, `gris_ciel.geojson` | [adsb.lol](https://github.com/adsblol/globe_history_2026) | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) | bilans par case, calculés par Panoptès |
| `navires.geojson`, `passages.geojson`, `gris_mer.geojson` | [Global Fishing Watch](https://globalfishingwatch.org) | [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) | découpé à la zone et au jour |
| `jours/*.geojson`, `jours/resume.json` | [Global Fishing Watch](https://globalfishingwatch.org) | [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) | découpé à la zone, un fichier par jour, du 13 au 24 novembre 2026 ; gris calculé par Panoptès |
| `detroits.json` | [Global Fishing Watch](https://globalfishingwatch.org) pour les comptes ; un fait par lieu lu chez la NASA, l'Agence spatiale européenne, l'ONU et les garde-côtes britanniques | [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) pour les comptes | comptes calculés par Panoptès ; phrases écrites par Panoptès, aucun texte recopié, avec l'adresse de chaque page |
| `ports.json` | [Global Fishing Watch](https://globalfishingwatch.org) pour les comptes ; positions de [Wikidata](https://www.wikidata.org/) ; un fait par port lu chez Eurostat, la Banque mondiale, l'ONU, l'Agence spatiale européenne, des ministères, des ports et des journaux | [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) pour les comptes, [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) pour les positions | comptes calculés par Panoptès ; phrases écrites par Panoptès, aucun texte recopié, avec l'adresse de chaque page |
| `bases.json` | [Orbitarium](https://louis75aubin-prog.github.io/orbitarium/), fait avec le [catalogue GCAT](https://planet4589.org/space/gcat/) de Jonathan McDowell | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | bases de la zone seulement ; tirs et satellites comptés par Orbitarium |
| `routes.geojson` | [Global Fishing Watch](https://globalfishingwatch.org) | [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) | routes calculées par Panoptès avec les cargos détectés du 13 au 24 novembre 2026 ; aucune position de navire |
| `incidents.json` | tribunaux, police, parquet et gouvernements de Finlande et de Suède, opérateur Cinia, ERR, Yle, SVT, LRT, Reuters, The Baltic Times, The Moscow Times : l'adresse de chaque page est dans le fichier | aucun texte recopié | phrases écrites par Panoptès ; lieux estimés par Panoptès, jamais une position publiée |
| `panoptes.geojson`, `panoptes_bord.geojson` | Copernicus Sentinel-1, AIS de l'[autorité maritime danoise](https://www.dma.dk/safety-at-sea/navigational-information/ais-data/ais-data-management-policy), comparés à [Global Fishing Watch](https://globalfishingwatch.org) | [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) | navires détectés par Panoptès, sans nom ni numéro |
| `enquetes/*.json` | Copernicus Sentinel-1, AIS de l'[autorité maritime danoise](https://www.dma.dk/safety-at-sea/navigational-information/ais-data/ais-data-management-policy) | données ouvertes, sans licence nommée | trajets imaginés par Panoptès, sans nom ni numéro |
| `ailleurs.geojson`, `ailleurs_bord.geojson` | Copernicus Sentinel-1, AIS de la [NOAA, Marine Cadastre](https://hub.marinecadastre.gov/pages/vesseltraffic) | AIS américain : [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/), domaine public ; images Sentinel-1 en accès libre | navires confirmés par Panoptès près de Los Angeles, sans nom ni numéro ; aucun message AIS |
| `demo.json`, `demo_radar.jpg` | Copernicus Sentinel-1, AIS de l'[autorité maritime danoise](https://www.dma.dk/safety-at-sea/navigational-information/ais-data/ais-data-management-policy) | données ouvertes, sans licence nommée | un morceau d'image et un trajet de cargo, sans nom ni numéro |
| `cables_emodnet.geojson` | [EMODnet](https://emodnet.ec.europa.eu/en/human-activities), assemblé par Cogea Srl | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | découpé, simplifié à 500 m, eaux néerlandaises retirées |
| `cables_openstreetmap.geojson` | [© les contributeurs d'OpenStreetMap](https://www.openstreetmap.org/copyright) | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) | découpé, simplifié à 500 m, eaux néerlandaises retirées |
| `cables_eaux_masquees.geojson` | [Marine Regions](https://www.marineregions.org/), Flanders Marine Institute | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | contour simplifié à 1 km |
| `fond/*.geojson` | [Natural Earth](https://www.naturalearthdata.com/) | domaine public | simplifié, noms en français |
| `fond/satellite/*` | [NASA Earth Observatory](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/), image « Blue Marble: Next Generation » de 2004, servie par [GIBS](https://nasa-gibs.github.io/gibs-api-docs/) | [utilisation libre, source citée](https://www.nasa.gov/nasa-brand-center/images-and-media/) | tuiles regroupées par quatre et recompressées |
| `fond/nuit/*` | [NASA Earth Observatory](https://science.nasa.gov/earth/earth-observatory/), image « Black Marble » de 2016, servie par [GIBS](https://nasa-gibs.github.io/gibs-api-docs/) | [utilisation libre, source citée](https://www.nasa.gov/nasa-brand-center/images-and-media/) | tuiles regroupées par quatre, recompressées et un peu teintées |
| `journee.json` | toutes les sources de ce tableau, et [xView3-SAR](https://iuu.xview.us/) pour les résultats de l'IA | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) pour l'IA, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) pour le GPS | nombres et textes calculés par Panoptès ; aucune étiquette de xView3 |

- **ODbL** : le site contient des informations d'adsb.lol et d'OpenStreetMap, disponibles ici sous l'Open Database License.
  Une base faite avec ces fichiers doit garder la même licence.
- **Sentinel-1** : « Contains modified Copernicus Sentinel data 2026 ». Images copiées depuis Microsoft Planetary Computer.
- **AIS danois** : ces données ne doivent jamais servir à identifier des personnes. Les bateaux de
  plaisance et ceux de moins de 15 m sont retirés.
- **AIS américain** : « NOAA Office for Coastal Management, Marine Cadastre ». Les garde-côtes demandent de ne pas republier les
  messages : le site ne contient que des résultats calculés. Les côtes, ponts et routes qui servent au tri viennent d'OpenStreetMap.
- **Dates et adresses exactes** : la page « Sources et limites » du site.

## Dans le dépôt

| Fichiers | Vient de | Licence |
|---|---|---|
| `web/vendor/maplibre-gl/` | [MapLibre GL JS](https://maplibre.org/) | BSD-3-Clause, texte dans `web/vendor/maplibre-gl/LICENSE.txt` |
| tout le reste | Panoptès | pas encore choisie : par défaut, tous droits réservés |
