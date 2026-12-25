# Panoptès

Une carte de la mer, du ciel et du brouillage GPS sur l'Europe et le Moyen-Orient,
avec des données **publiques et passées** (au moins 24 h de décalage).

Au lancement, une démo de 30 secondes montre un vrai test : un navire connu dont le signal a été caché, et la réponse du
moteur. Ensuite, trois choix : **Bateaux**, **GPS brouillé** ou **Tout voir**. Les détections reliées à un signal sont
en bleu, les autres en orange. Le bouton de lecture remplit la mer jour par jour, du 13 au 24 novembre 2026, et le bouton
« 15 enquêtes » zoome sur le Danemark. Sept ronds blancs marquent des passages très empruntés, de Gibraltar à Ormuz.

Les mots techniques sont expliqués dans le [glossaire](GLOSSAIRE.md), et les licences dans [LICENCES.md](LICENCES.md).

## Installer

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pip install -e ".[dev,ia]"   # avec l'IA de la V4 (environ 0,6 Go de plus)
```

## Avions : une journée

```bash
.venv/bin/python -m panoptes.avions_telecharger 2026-11-24
.venv/bin/python -m panoptes.avions_nettoyer 2026-11-24
```

Ajoute `--reglage complet` pour garder toutes les positions (Mac mini).

## Brouillage GPS probable

Chaque avion annonce sa position, et deux notes sur son GPS : NIC, la confiance dans la position, et NACp, sa précision.
Quand beaucoup d'avions perdent leur GPS au même endroit, la case devient rouge.

1. **Les témoins.** Les avions en vol dont le GPS marche, ou marchait moins de 30 minutes avant ou après. Un avion en panne
   depuis longtemps ne compte pas : au-dessus de l'Allemagne, 98 % des mauvaises notes venaient d'avions
   en panne depuis plus d'une heure, donc sans doute touchés ailleurs.
2. **Les touchés.** Les témoins dont une note passe sous le minimum de la règle américaine 14 CFR 91.227 (NIC 7, NACp 8), ou
   qui n'envoient plus leur position : ce sont alors les antennes au sol qui la calculent (MLAT).
3. **Le hasard.** Sans brouillage, environ 3 avions sur 1 000 ont un trou de GPS. J'en compte 10 par prudence. La case est
   rouge s'il y a au moins 3 touchés et si le hasard a moins d'une chance sur 10 000 de l'expliquer.

```bash
.venv/bin/python -m panoptes.gps_telecharger 2026-11-24 --go 1.15     # environ 1 min 10, garde 31 Mo
.venv/bin/python -m panoptes.gps_juger 2026-11-24                     # environ 5 s
.venv/bin/python -m panoptes.gps_valider 2026-12-10                   # environ 12 s
```

Les notes sont dans les « traces » d'adsb.lol, environ 2,8 Go par jour. Pour rester sous 2 Go, je n'en lis qu'une partie,
ce qui revient à tirer des avions au hasard : 4 sur 10 le 24 novembre, 2 sur 10 le 10 décembre. Avec `--go 3 --accord`, on
lit tout. Aucun numéro d'avion n'est gardé, et les avions qui demandent à ne pas être suivis sont écartés.

**Le 24 novembre :** 234 cases rouges, 916 sans signe de brouillage et 4 430 où il y a trop peu d'avions pour juger. Les rouges
forment une bande de la Finlande à la Turquie, plus Moscou, le Levant, le Caucase, la Caspienne et le Golfe.

**Mesuré sur le 10 décembre**, un jour qui n'a pas servi au réglage, en un seul passage :

| Essai | Résultat | Attendu, écrit avant |
|---|---|---|
| Fausses alertes en Europe de l'Ouest, région calme | **0 sur 257 cases** (15 sans l'étape 1) | 1 % au plus |
| Alertes d'une moitié des avions confirmées par l'autre | **952 sur 1 013** | 90 % au moins |
| Cases calmes contredites par l'autre moitié | **72 sur 4 217** | 6 % au plus |
| Brouillages fabriqués trouvés : 1 avion sur 4, toute la journée | **40 sur 40** | 95 % au moins |
| Brouillages fabriqués trouvés : 1 avion sur 4, pendant 3 heures | 25 sur 40 | pas d'attente écrite |
| Brouillages fabriqués trouvés : 1 avion sur 10, pendant 3 heures | 5 sur 40 | pas d'attente écrite |

À l'œil, la carte de [gpsjam.org](https://gpsjam.org) du 24 novembre, faite avec d'autres antennes, montre les mêmes grandes régions. Je
n'utilise pas ses données : sa licence n'est pas indiquée.

Limites :

- Une case rouge montre où les avions perdent leur GPS, **pas où est le brouilleur**. À 10 km d'altitude, un avion capte
  jusqu'à environ 400 km.
- « Pas de signe » ne veut pas dire « pas de brouillage » : court et faible, il m'échappe presque toujours.
- 23 des 916 cases sans signe ont quand même plus d'avions touchés que d'habitude (moins d'une chance sur 100). Leur fiche dit
  « Un doute, pas une alerte ». C'est un changement de texte fait après la vérification : la règle, elle, n'a pas bougé.
- Le « leurrage », un faux signal qui donne une fausse position, ne fait pas baisser les notes. Je ne le vois pas.
- Un avion qui n'émet plus rien n'est pas compté. Là où aucune antenne ne calcule la position (MLAT), le nombre de
  touchés est donc sans doute trop bas.
- La région calme est mon hypothèse : je n'ai pas la preuve qu'il n'y a eu aucun brouillage en Europe de l'Ouest ce jour-là.

## Origine probable du brouillage

D'où vient le brouillage ? La réponse est une **zone large**, en jaune sur la carte, jamais un point.

1. **Les pertes.** Je note où les avions perdent leur GPS, et combien d'heures ils volent sans le perdre. Un GPS qui revient
   moins de 3 minutes est encore en panne. En Europe de l'Ouest, il y a environ une perte pour 80 heures de vol.
2. **L'altitude.** À 500 m, un avion ne capte un brouilleur au sol que jusqu'à 115 km environ, contre 450 km à 10 800 m : la
   Terre est ronde. Un avion bas qui garde son GPS n'exclut donc que les brouilleurs proches.
3. **Le brouilleur imaginaire.** J'en pose un sur chaque case d'un demi-degré, avec neuf portées possibles, de 75 à 450 km. Il
   doit expliquer les pertes 3 millions de fois mieux que le hasard, car j'essaie environ 200 000 combinaisons.
4. **La zone.** Les endroits qui expliquent le mieux les pertes, jusqu'à 80 % de la probabilité. Elle est floutée exprès sur
   environ 80 km. Là où aucun avion ne vole, rien n'exclut le brouilleur : la zone s'agrandit.
5. **Le contrôle.** Je recommence 20 fois avec la moitié des avions. Une zone retrouvée moins de 16 fois n'est pas montrée.

```bash
.venv/bin/python -m panoptes.gps_altitude 2026-11-24            # environ 9 s, aucun téléchargement
.venv/bin/python -m panoptes.gps_origine 2026-11-24             # environ 40 s
.venv/bin/python -m panoptes.gps_origine_valider 2026-12-10     # environ 30 s
```

**Le 24 novembre :** 8 zones, larges de 210 à 330 km. Elles touchent la région de Kaliningrad, le golfe de Finlande, la région de
Moscou, la Roumanie, la Moldavie et l'Ukraine, la mer Noire, l'est de la Turquie et le Caucase, le Levant, les Émirats et Oman.
3 autres pistes ne sont pas montrées, car trop fragiles. Le 10 décembre, chacune des 8 zones en recoupe une autre, dont une trop fragile pour être montrée.

**Mesuré avec de faux brouilleurs**, posés au milieu des vrais avions du 10 décembre en Europe de l'Ouest. Ce jour n'a pas servi au
réglage, et les attentes ont été écrites avant, dans `reglages/gps_origine.toml` :

| Essai | Mon moteur | Méthode simple | Attendu, écrit avant |
|---|---|---|---|
| Zones qui contiennent un faux brouilleur | **265 sur 298** (89 %) | 106 sur 223 (48 %) | 80 % au moins, et 25 points de mieux |
| Faux brouilleurs retrouvés | **278 sur 420** (66 %) | 110 sur 420 (26 %) | 60 % au moins |
| Zones trouvées quand il n'y a aucun brouilleur | **0 en 60 essais** | non mesuré | 5 % au plus |

La méthode simple met un cercle, aussi grand que mes zones, au milieu de chaque groupe de cases rouges. Avec un seul brouilleur et
des avions partout, elle fait aussi bien que moi : 28 cercles justes sur 31, contre 30 zones sur 32. L'écart vient des cas
difficiles : plusieurs brouilleurs, ou tout un côté sans avions.

Limites :

- **Les faux brouilleurs sont plus simples que les vrais.** Je n'ai pas de liste sûre de la position des vrais : je ne peux pas
  mesurer mon erreur sur eux. Elle est sans doute plus grande que 11 %.
- Une zone ne dit pas **qui** brouille. Elle couvre souvent plusieurs pays : la fiche les cite tous.
- Avec quatre brouilleurs à la fois, j'en retrouve 141 sur 240. Deux brouilleurs proches se confondent en une seule zone.
- Le calcul suppose des brouilleurs qui ne bougent pas pendant la journée. Un brouilleur sur un navire serait mal placé.
- Retrouver les mêmes zones un autre jour ne prouve pas qu'elles sont justes : une erreur de méthode reviendrait aussi.
- Comparaison extérieure : la presse cite [deux régions qui reviennent souvent en 2025](https://www.defensenews.com/global/europe/2025/07/02/researchers-home-in-on-origins-of-russias-baltic-gps-jamming/),
  celle de Kaliningrad et celle de Saint-Pétersbourg. Une de mes zones contient Kaliningrad, une autre s'arrête juste à l'ouest de
  Saint-Pétersbourg. D'autres chercheurs parlent aussi de
  [brouilleurs sur des navires](https://www.maritime-executive.com/article/polish-researchers-detect-ship-based-gps-jammers-in-baltic-sea).

## Navires vus par radar

Ce sont les détections de [Global Fishing Watch](https://globalfishingwatch.org/) (GFW), pas les nôtres.
Leurs fichiers se téléchargent à la main, avec un compte gratuit, sur la page
[Vessel detection from Sentinel-1 SAR](https://globalfishingwatch.org/data-download/datasets/public-sar-vessel-detections:v20231026) :

- `sar_vessel_detections_pipev5_…csv` : les navires ;
- `sar_detections_footprints_…csv` : les endroits regardés par le satellite.

Prends ceux d'un **mois terminé**, ici `202611` (environ 0,8 Go). Le fichier du mois en cours change de nom
chaque jour, et l'ancien disparaît : personne ne pourrait refaire la même carte.

Range-les dans `data/brut/navires/` sans changer leur nom, puis :

```bash
.venv/bin/python -m panoptes.navires_nettoyer 2026-11-24
```

Limites de cette couche :

- Le satellite ne regarde qu'une partie de la mer chaque jour. Le reste est gris.
- Il manque la plupart des bateaux de moins de 15 m et tout ce qui est à moins de 1 km des côtes.
- « Sans AIS associé » veut seulement dire qu'aucun signal n'a été relié avec assez de certitude.
- La colonne du numéro des navires (MMSI) n'est jamais lue.
- Usage **non commercial** seulement (CC BY-NC 4.0).

La carte marche aussi sans ces fichiers : la partie « Mer » est alors cachée.

### Douze jours, un par un

```bash
.venv/bin/python -m panoptes.navires_jours 2026-11-13 2026-11-24   # après carte_exporter, environ 1 min 30
```

La vue « Bateaux » s'ouvre sur le 24 novembre, le jour des enquêtes. Le bouton de lecture repart du 13 et ajoute un jour par
seconde ; toucher une barre montre ce jour-là seul. En tout, 75 575 détections, dont 25 502 sans signal associé.

- **Des détections, pas des bateaux.** Un navire vu trois jours compte trois fois. Sans l'identité des navires, que je ne lis
  jamais, je ne peux pas dire combien de bateaux différents il y a.
- **Une barre plus haute ne veut pas dire plus de bateaux.** Le satellite regarde chaque jour une autre partie de la mer.
- **Le gris recule.** 75 % de la mer n'a pas été regardée le 13 novembre. Après 12 jours, il en reste 31 % jamais regardée.
- **Chaque jour a son fichier**, environ 65 Ko une fois compressé, lu seulement quand on le montre.
- **Même taille pour les deux couleurs** quand plusieurs jours sont affichés. Avec un seul jour, l'orange est plus gros pour se
  voir ; sur 12 jours, il aurait couvert toute la mer alors qu'il ne compte que pour un tiers.

### Sept passages

```bash
.venv/bin/python -m panoptes.detroits   # après navires_jours, quelques secondes
```

Gibraltar, Pas de Calais, détroits danois, Bosphore, Suez, Bab-el-Mandeb et Ormuz ont un rond sur la vue « Bateaux ». Leur
fiche donne trois phrases, une source et le nombre de détections du jour montré ; pendant la lecture, le compte suit.

- **Tout est écrit dans [zones/detroits.toml](zones/detroits.toml)** : le cadre où je compte, les phrases et la source.
- **« Pas passé » n'est pas zéro.** Le 24 novembre, le satellite n'a pas regardé Bab-el-Mandeb : la fiche le dit, et donne les
  jours où il est passé. Sinon, le nombre est toujours suivi de la part de mer regardée.
- **Suez et le Bosphore ne sont comptés qu'à leurs entrées**, et dans les lacs du milieu pour Suez : ces données s'arrêtent à 1 km
  des côtes, et ils sont plus étroits.
- **À Ormuz, 119 des 151 détections du 24 novembre sont sans signal.** Le GPS y était sans doute brouillé ce jour-là, ce qui
  fausse les positions envoyées. C'est une explication possible, pas une preuve, et elle n'accuse personne.
- **Ne pas comparer deux passages** : les cadres n'ont pas la même taille, et le satellite n'y passe pas aussi souvent.

### Dix câbles abîmés en mer Baltique

```bash
.venv/bin/python -m panoptes.incidents   # une seconde
```

Les incidents publics depuis 2023, du 7 octobre 2023 au 2 janvier 2026. Chaque fiche donne la date, le lieu approximatif,
l'état de l'enquête et deux ou trois sources, d'au moins deux éditeurs différents.

- **Tout est écrit dans [zones/incidents.toml](zones/incidents.toml)**, sources relues le 24 décembre 2026.
- **Le lieu est mon estimation.** Les positions exactes ne sont pas publiées : je pars des mots des sources et du tracé du câble,
  puis je dessine un cercle d'au moins 20 km de rayon.
- **Personne n'est accusé** : aucun nom de personne, d'entreprise ni de navire. Une décision de justice est donnée avec sa date, et
  la fiche dit si elle n'est pas définitive.
- **Aucun bateau de la carte n'est relié.** Mes détections datent de novembre 2026, le dernier incident de janvier 2026. Quand une
  fiche s'ouvre, les bateaux, la mer pas regardée et les passages disparaissent.
- **« Résultat inconnu » veut dire que je n'ai rien trouvé**, pas que l'enquête est finie. La liste n'est peut-être pas complète.

### Vingt-deux grands ports

```bash
.venv/bin/python -m panoptes.ports   # après navires_jours, quelques secondes
```

Un petit point et un nom, sous les bateaux. La fiche donne le pays, une phrase avec sa source, et le nombre de détections à moins
de 50 km pendant les 12 jours. Tout est écrit dans [zones/ports.toml](zones/ports.toml).

- **Un petit nombre ne veut pas dire « pas de bateaux ».** Ces données s'arrêtent à 1 km des côtes : les navires à quai n'y sont
  pas. Saint-Pétersbourg donne 0 et Odessa 1. Hambourg est sur un fleuve : 1 % seulement de son cercle est de la mer.
- **Ne pas comparer deux ports** : le satellite a regardé Djeddah 2 jours, et Le Pirée 4 jours. La fiche donne ce nombre.
- **Ne pas les additionner** : Rotterdam et Anvers sont à 68 km, leurs cercles se recouvrent.

### Douze bases de lancement

```bash
.venv/bin/python -m panoptes.bases   # une seconde, lit le fichier en ligne d'Orbitarium
```

Celles d'Orbitarium qui tombent dans la zone. « Voir ses satellites » ouvre Orbitarium sur cette base. S'il n'en reste aucun en
orbite, le bouton dit « Voir ses tirs ».

### Les routes des cargos

```bash
.venv/bin/python -m panoptes.routes   # après navires_jours, 5 secondes
```

Des traînées discrètes, éteintes au départ. Elles sont calculées avec 21 153 détections de cargos : je compte les cargos par cases
de 5 km, je divise par le nombre de passages du satellite, je floute, puis je suis les crêtes.

- **Testé avec d'autres jours.** Je trace les routes avec un jour sur deux : 39 % des cargos des autres jours sont à moins de 15 km
  d'une route, contre 5 % pour des points jetés au hasard dans la mer regardée.
- **J'ai essayé plusieurs réglages en regardant cette mesure et la carte.** Elle est donc un peu flatteuse : un vrai examen
  demanderait des jours que je n'ai jamais utilisés.
- **Ce n'est pas une carte officielle.** 61 % des cargos ne sont pas près d'une route tracée, et il en manque là où peu ont été vus,
  comme en mer Rouge.

### Les noms ne cachent jamais un bateau

Tous les noms de lieux sont dessinés **sous** les bateaux. Avec un seul jour à l'écran, chaque bateau réserve aussi sa place : un nom
se décale ou attend qu'on zoome. `tests/test_carte.py` vérifie l'ordre des couches.

## Mes détections radar

C'est la partie faite par Panoptès lui-même : il cherche les navires dans une image du satellite Sentinel-1,
puis il compare avec les positions AIS du même moment. Quatre images sont traitées :

- **Détroits danois**, 24 novembre 2026, 16 h 52 UTC : l'image de réglage. Les règles ont été mises au point dessus.
- **Skagerrak**, 24 novembre 2026, 5 h 39 UTC : la première vérification. Elle a révélé un défaut du tri.
- **Baltique ouest**, 20 novembre 2026, 5 h 23 UTC : la deuxième vérification, après la correction du tri. Elle a
  révélé des positions AIS répétées.
- **Kattegat nord**, 29 novembre 2026, 17 h 01 UTC : la troisième vérification, après la règle des positions répétées.

La carte montre le 24 novembre : les deux dernières images sont mesurées, mais pas dessinées.

```bash
.venv/bin/python -m panoptes.radar_telecharger 2026-11-24 --zone danemark   # environ 1,7 Go, sans compte
.venv/bin/python -m panoptes.radar_detecter 2026-11-24 --zone danemark      # environ 1 minute
.venv/bin/python -m panoptes.radar_associer 2026-11-24 --zone danemark      # environ 2 minutes
```

Pour les autres images, change le jour et la zone : `2026-11-24 --zone skagerrak`, `2026-11-20 --zone baltique` ou
`2026-11-29 --zone kattegat_nord`.

Seule la dernière colonne de résultats vient d'une image neuve : ses chiffres ont été relevés avant toute correction.

| Mesure | Détroits danois | Skagerrak | Baltique ouest | Kattegat nord (neuve) | Attente écrite avant |
|---|---|---|---|---|---|
| Mer regardée | 19 467 km² | 30 586 km² | 21 600 km² | 24 333 km² | |
| Navires de l'AIS ratés par le radar | 2 sur 98 | 12 sur 226 | 0 sur 96 | **4 sur 114** | 10 % au plus |
| dont 60 m et plus | 0 sur 67 | 2 sur 111 | 0 sur 80 | **2 sur 102** | 3 % au plus |
| Écart de position, en médiane | 24,5 m | 25,2 m | 24,3 m | **29,3 m** | 50 m au plus |
| Détections de Global Fishing Watch retrouvées | 93 sur 94 | 194 sur 195 | 100 sur 100 | **104 sur 105** | 90 % au moins |
| Grands navires que le tri jetterait sans leur AIS | 8 sur 67 | 3 sur 109 | 3 sur 80 | **4 sur 100** | 15 % au plus |
| Points brillants | 797 | 856 | 847 | 1 001 | |
| Points non identifiés après le tri | 6 | 17 | 5 | **13** | 24 au plus |
| Répétitions AIS confirmées par la vitesse annoncée | 90 % | 95 % | 88 % | **88 %** | 80 % au moins |
| Répétitions d'un navire qui se dit arrêté | 8 % | 2 % | 9 % | **9 %** | 15 % au plus |

Les attentes sont dans les fichiers `zones/*.toml`, partie `[attendu]`.

**Premier défaut corrigé : le tri.** Un navire très brillant bave sur l'image : il y paraît 2 à 3 fois trop long.
L'ancienne règle « plus de 400 m, donc pas un navire » le jetait. Maintenant, la longueur ne compte que pour les taches
pâles. Sur le Kattegat, l'ancienne règle aurait jeté 66 grands navires sur 100, la nouvelle en jette 4.

**Deuxième défaut corrigé : les positions AIS répétées.** Environ 2 % des messages AIS répètent une vieille position
alors que le navire avance. Le programme ne garde que les vraies positions et relie la première à la suivante :

- trou de 3 minutes ou moins : la ligne droite suffit, le navire est traité normalement ;
- trou plus long, jusqu'à une heure : le navire n'est compté ni vu ni raté. Un point brillant près de lui n'est plus
  « non identifié », mais « près d'un navire dont l'AIS répète une vieille position ».

En Baltique, deux cargos sont ainsi expliqués. L'un, de 245 m, avait gardé la même position pendant 21 minutes.
**Limite de la vérification :** sur le Kattegat, aucun navire n'avait de trou long à l'heure de l'image. La règle y est
donc vérifiée par la vitesse que les navires annoncent sur toute la journée, pas par le radar.

**Troisième défaut corrigé : le bord du cadre.** Le Kattegat a montré qu'un navire juste hors de l'image peut y
apparaître, à cause de l'effet Doppler. Un cargo de 134 m était donc « non identifié » à tort. Après correction, il reste
12 points et rien d'autre ne change. Cette correction-là n'a pas encore été vérifiée sur une image neuve.

**Ce que sont les 12 points du Kattegat.** À l'œil, 8 sont sans doute des rochers ou des bancs de sable : dans le
Limfjord, près des îles Hirsholmene, devant la Suède. Un autre est coupé par le bord de l'image, à côté d'un navire qui a
un AIS. Les 3 derniers sont pâles et restent inexpliqués.

Les points brillants écartés ont tous une raison : éolienne ou pont, objet déjà là 12 ou 24 jours plus tôt, défaut de
l'image, camion sur un pont dessiné dans l'eau, point trop pâle. Le détail est dans `mesures.json`.

Limites :

- Les « non identifiés » ne sont pas tous des navires. Sur les 17 du Skagerrak, un est sur la trace d'un navire passé
  2 minutes plus tôt et un autre est collé à un gros navire : ce sont sans doute de fausses alertes.
- Près des côtes, un rocher ou un banc de sable absent d'OpenStreetMap peut passer pour un navire.
- Un objet tiré par un remorqueur, à quelques centaines de mètres derrière lui, reste « non identifié ».
- Les navires ratés sont comptés parmi ceux qui ont un AIS. Pour les petits bateaux sans AIS, personne n'a la réponse.
- Un vrai navire peut être écarté par erreur, par exemple près d'un pont ou s'il est resté ancré plusieurs semaines.
- Rien n'est cherché à moins de 200 m des côtes, et aucun « non identifié » n'est montré là où l'AIS est mal capté.
- Ni nom ni numéro de navire n'est écrit. La plaisance et les bateaux de moins de 15 m reconnus par l'AIS sont cachés.

Pour ajouter un jour, ajoute un bloc `[[images]]` dans le fichier de la zone, par exemple `zones/danemark.toml`.

## IA contre CFAR : le match

Un petit réseau de neurones (269 521 réglages appris) peut-il faire mieux que mon détecteur classique, le CFAR ? Les deux
cherchent les navires dans les mêmes morceaux d'image de 10 km, avec le même arbitre. Un navire est trouvé si un point tombe à
moins de 200 m. Les règles sont dans `reglages/ia.toml`, écrites avant le premier entraînement.

L'IA gagne seulement si les deux conditions sont vraies à l'examen : au moins 0,05 point de note en plus, et devant dans
95 tirages au sort sur 100.

**Verdict : l'IA gagne.** L'examen a été passé une seule fois, le 24 décembre 2026.

### Le vrai match, sur xView3-SAR

Les images sont annotées par d'autres : c'est la collection [xView3-SAR](https://iuu.xview.us/). L'IA apprend sur 90 images
européennes (448 morceaux, 347 navires visibles). Les deux seuils sont réglés en Adriatique. L'examen a lieu en mer du Nord :
18 images, 198 morceaux, 14 858 km² de mer, 139 navires.

| Détecteur | Navires trouvés | Ratés | Fausses alertes | Points sur des objets fixes | Note (F1) |
|---|---|---|---|---|---|
| IA | 107 | 32 | 5 | 27 | **0,853** |
| CFAR, seuil réglé sur les mêmes images que l'IA | 105 | 34 | 43 | 54 | **0,732** |
| CFAR, seuil de la V3, sans le tri | 116 | 23 | 131 | 71 | 0,601 |

L'avance est de 0,121. En tirant les images au sort 1 000 fois, elle va de 0,046 à 0,189 dans 95 cas sur 100, et l'IA est
devant à chaque fois.

**Pourquoi ?** L'IA ne trouve presque pas plus de navires : elle donne 8 fois moins de fausses alertes. Sur les 43 du CFAR, 18
sont au bord de la zone cherchée, qui s'arrête à 1 km des côtes. J'en ai regardé 12 à l'œil : ce sont souvent des taches
étalées, sans doute des rochers ou de l'écume, ou des traînées autour d'objets très brillants. Sur les 32 navires ratés par
l'IA, 20 brillent moins de 3 fois plus que la mer : ils sont presque invisibles.

Limites :

- **C'est le CFAR seul, pas ma V3 complète.** Mon tri aurait retiré une partie des 43 fausses alertes. Je ne peux pas le mesurer
  ici : il a besoin d'images plus anciennes et des cartes de chaque lieu. Le match ne prouve donc pas que l'IA bat la V3.
- **Un seul examen, en mer du Nord**, à plus d'1 km des côtes. Les 18 images montrent des lieux voisins : la vraie incertitude
  est sans doute un peu plus grande que l'intervalle donné.
- La moitié des morceaux est choisie parce qu'elle contient un navire. Le nombre de fausses alertes n'est donc pas celui d'une
  image entière.
- Une étiquette peut être fausse. Celles de l'entraînement sont en grande partie automatiques, celles de l'examen ont été relues
  par des humains.
- La carte utilise toujours la V3. Mettre l'IA à la place demanderait un autre examen, avec le tri et sur une image neuve.

**Un piège évité.** Dans ces fichiers, les lignes de l'image sont comptées de bas en haut. Au premier essai, les étiquettes
tombaient dans l'eau. Un contrôle compare l'éclat sur les étiquettes et juste à côté : il a tout arrêté avant l'entraînement.
Maintenant, chaque image est aussi vérifiée avec la latitude et la longitude.

Pour refaire la préparation et l'entraînement :

1. Crée un compte gratuit sur [iuu.xview.us](https://iuu.xview.us/signup) et lis les [conditions](https://iuu.xview.us/terms-and-conditions).
2. Télécharge les étiquettes `GRD_train.csv` et `GRD_validation.csv` (pas les images), et range-les dans `data/brut/xview3/`.
3. Lance :

```bash
.venv/bin/python -m panoptes.ia_xview3                                   # lit environ 1,4 Go d'images à distance, 5 minutes
.venv/bin/python -m panoptes.ia_entrainer --jeu xview3                   # environ 8 minutes sur un MacBook Air M1
.venv/bin/python -m panoptes.ia_comparer --jeu xview3 --sans-examen      # règle les seuils, sans regarder l'examen
```

Sans `--sans-examen`, le programme passe l'examen, mais il refuse de le passer deux fois.

### La répétition, sur mes images danoises

Avant le vrai match, tout a été essayé sur mes images. La bonne réponse vient de l'AIS. L'IA apprend sur les détroits danois et le Skagerrak, les deux seuils sont réglés en
Baltique, puis l'examen a lieu sur le Kattegat : 160 morceaux, 12 111 km² de mer, 104 navires.

```bash
.venv/bin/python -m panoptes.ia_danemark                    # découpe les 4 images, aucun téléchargement
.venv/bin/python -m panoptes.ia_entrainer --jeu danemark    # environ 11 minutes sur un MacBook Air M1
.venv/bin/python -m panoptes.ia_comparer --jeu danemark     # environ 1 min 20 s
```

| Détecteur | Navires trouvés | Ratés | Fausses alertes | Points sur des objets fixes | Note (F1) |
|---|---|---|---|---|---|
| IA | 99 | 5 | 1 | 73 | **0,971** |
| CFAR, seuil réglé sur les mêmes images que l'IA | 100 | 4 | 3 | 92 | **0,966** |
| CFAR, seuil de la V3, sans le tri | 100 | 4 | 119 | 206 | 0,619 |
| V3 complète (CFAR puis tri) | 96 | 8 | non mesurable ici | non mesurable ici | |

**Verdict : égalité.** L'avance de l'IA est de 0,005, et le hasard seul peut donner de −0,011 à +0,022.

Limites :

- **Une seule image d'examen**, et ce n'est pas une image neuve : elle avait déjà servi à vérifier la V3.
- **La bonne réponse avantage un peu le CFAR.** Les cas douteux et la place exacte des navires viennent de ses propres points.
- **Un petit bateau sans AIS compte comme une fausse alerte** pour les deux. Sur les 104 navires, 95 font 60 m ou plus : ce
  match ne dit presque rien sur les petits bateaux.
- Trois navires « ratés » par l'IA sont à moins de 35 m d'un autre navire, sans doute des remorqueurs. Le radar ne montre qu'une tache.
- La moitié des morceaux est choisie parce qu'elle contient un navire. Le nombre de fausses alertes n'est donc pas celui d'une
  image entière.
- **Corrigé après avoir vu le premier résultat :** l'arbitre comptait comme raté un navire situé juste à l'intérieur du bord, si
  le point trouvé était juste à l'extérieur. La règle a changé pour tous les détecteurs. Avant : 0,966 partout, déjà une égalité.

## Signaux interrompus : les enquêtes

Quand un navire en route cesse d'émettre, où est-il allé ? C'est la **ré-identification**. Un losange jaune sur la carte
ouvre l'enquête : les trajets possibles animés, les points candidats avec leur probabilité, et les preuves.

Comment ça marche :

1. **Imaginer.** 500 bateaux imaginaires partent du dernier message. Toutes les 10 minutes, chacun copie ce qu'un vrai
   navire a fait au même endroit, au même cap et à la même vitesse, un autre jour. Ceux qui arrivent à terre sont éliminés.
2. **Comparer.** À l'heure de l'image radar, chaque point sans AIS est jugé sur sa position et sa taille.
3. **Répondre.** Chaque point reçoit une probabilité, et « aucun d'eux » aussi. Un point ne peut servir qu'à un navire.
   Sous 80 %, la réponse est « Je ne sais pas ».

```bash
.venv/bin/python -m panoptes.traces 2026-11-24                                                    # environ 30 s par jour
.venv/bin/python -m panoptes.enquete_valider 2026-11-20:baltique 2026-11-29:kattegat_nord         # environ 25 s
.venv/bin/python -m panoptes.enquete_lancer 2026-11-24 danemark skagerrak                         # environ 5 s
```

Les exemples viennent des fichiers AIS des 19, 20, 23, 24 et 29 novembre, rangés dans `data/brut/ais/`. Ceux du jour de
l'enquête, de la veille et du lendemain ne servent jamais : le navire se copierait lui-même.

**Mesuré sur des navires connus.** J'ai caché leur AIS, puis demandé au moteur de les retrouver. Il a été réglé sur le
24 novembre et vérifié sur deux autres jours : 702 essais, avec 341 navires.

| AIS caché pendant | Bonnes réponses du moteur | En ligne droite | Navires retrouvés par le moteur | Retrouvés en ligne droite |
|---|---|---|---|---|
| 1 h | **193 sur 202** | 174 sur 202 | 148 sur 155 | 131 sur 155 |
| 3 h | **191 sur 233** | 126 sur 233 | 111 sur 145 | 56 sur 145 |
| 6 h | **171 sur 267** | 138 sur 267 | 56 sur 137 | 12 sur 137 |

« Bonnes réponses » compte aussi « aucun de ces points », quand le navire est sorti de l'image. « Retrouvés » ne compte
que les navires qui avaient bien leur point.

- **« 80 % » est-il juste 8 fois sur 10 ?** Oui : pour les réponses entre 70 et 90 %, il annonce 80 % en moyenne et il a
  raison 99 fois sur 124, soit 80 %.
- **Quand il désigne un point à 80 % ou plus**, il a raison 219 fois sur 226.
- **Le plafond : la page ne dit jamais mieux que « plus de 90 % ».** Quand le moteur annonce 90 % ou plus, il a raison 353
  fois sur 362. Au-dessus de 99 %, il a eu raison 184 fois sur 184, mais c'est trop peu pour promettre 99 % : avec 160
  navires, sa vraie réussite pourrait n'être que de 98 %. Et quand il répond « aucun de mes points », il se trompe un peu
  plus : 156 sur 161 à partir de 90 %, soit au moins 90 % en comptant chaque navire une seule fois. 90 % est le plus haut
  chiffre rond qui tient pour les deux réponses.
- **Si le vrai point est retiré de l'image**, il en accuse un autre 6 fois sur 213.
- Sans les navires à passagers, dont les trajets se répètent chaque jour, le résultat est presque le même : 502 bonnes
  réponses sur 639.

Les attentes, écrites avant, sont dans `reglages/enquete.toml`. Toutes sont respectées. Il y a eu **deux passages** sur les
images de vérification : après le premier (555 sur 702 aussi), j'ai ajouté les points situés là où l'AIS est mal capté.
Le deuxième passage est donc un peu moins « neuf ».

**Les 15 vraies enquêtes du 24 novembre :** un point désigné, 6 « Je ne sais pas » et 8 « aucun de mes points ». Le point
désigné concerne un cargo de 91 m, muet depuis 2 h 33. Global Fishing Watch, dont le moteur n'utilise pas l'avis, classe
aussi ce point comme cargo, mais lui donne 136 m.

Limites :

- Les vrais signaux se coupent surtout loin des antennes, là où les exemples sont plus rares et où beaucoup de points
  sont des navires ordinaires. Les essais, eux, se font près des antennes : le moteur y est sans doute meilleur.
- Un navire qui coupe son signal exprès peut se conduire autrement que les navires cachés pour les essais.
- Pas de satellite au bon moment, pas de réponse. Au-delà de 6 h, le navire peut être n'importe où : pas d'enquête.
- Un signal interrompu n'est pas suspect. La plaisance et les bateaux de moins de 15 m ne sont pas suivis.
- Ni nom ni numéro : chaque navire reçoit un numéro au hasard, différent chaque jour.

## Le même moteur à Los Angeles

Le moteur d'enquête a été réglé sur les eaux danoises. Marche-t-il ailleurs ? J'ai refait les mêmes essais près de
Los Angeles, le 20 septembre 2026, **sans changer un seul réglage**. Mes attentes ont été écrites avant de télécharger,
et le test a été fait une seule fois.

```bash
.venv/bin/python -m panoptes.amerique telecharger     # 1,45 Go : une image Sentinel-1 et 4 jours d'AIS
.venv/bin/python -m panoptes.amerique preparer        # environ 2 min
.venv/bin/python -m panoptes.amerique tester          # une seule fois : il refuse de recommencer
.venv/bin/python -m panoptes.amerique_doute           # environ 2 min : le doute sur les deux tests
```

**Le moteur marche moins bien là-bas, et mes quatre attentes sont ratées.**

| Mesure | Il fallait | Danemark | Los Angeles |
|---|---|---|---|
| Bonnes réponses | au moins 70 % | 79 % | **66 %**, raté |
| Avance sur la ligne droite | au moins 15 points | 16,7 | **14,8**, raté |
| Il avait raison, quand il annonce 70 à 90 % | 70 à 95 % | 80 % | **64 %**, raté |
| Il avait raison, quand il désigne un point | au moins 85 % | 97 % | **81 %**, raté |

| AIS caché pendant | Moteur, Danemark | Ligne droite, Danemark | Moteur, Los Angeles | Ligne droite, Los Angeles |
|---|---|---|---|---|
| 1 h | 193 sur 202 | 174 sur 202 | **21 sur 32** | 17 sur 32 |
| 3 h | 191 sur 233 | 126 sur 233 | **14 sur 25** | 12 sur 25 |
| 6 h | 171 sur 267 | 138 sur 267 | **23 sur 31** | 16 sur 31 |
| Ensemble | 555 sur 702 | 438 sur 702 | **58 sur 88** | 45 sur 88 |

- **Le test est petit.** 88 essais avec 54 navires, contre 702 avec 341. La vraie valeur à Los Angeles est sans doute entre
  55 et 77 %. L'avance sur la ligne droite peut aller de −1 à 29 points : elle n'est donc pas prouvée.
- **Sa faiblesse :** après 3 h, si le navire est sur l'image, il n'en retrouve que 2 sur 10. La ligne droite en retrouve 3.
- **Ce qui tient :** quand il annonce 90 % ou plus, il a raison 19 fois sur 19. Et quand je retire le vrai point, il n'en
  accuse jamais un autre à 80 % ou plus, sur 16 essais.

Pourquoi c'est sans doute plus dur (ce sont des différences mesurées, pas des causes prouvées) :

- **Plus de points à départager :** 59 en général, contre 34. Le moteur annonce d'ailleurs moins de confiance : 61 % en
  moyenne, contre 80 %.
- **Un radar moins efficace là-bas.** Mes sept attentes radar, dans `zones/los_angeles.toml`, sont ratées aussi. Il rate 58
  navires sur 128, dont 48 bateaux de plaisance sur 70. Pour les navires de 60 m et plus, il en rate 1 sur 27.
- **Des positions moins précises.** L'AIS américain ne dit pas où est l'antenne : l'écart médian est de 55 m, contre 24 et
  29 m sur les images danoises.

Limites :

- Le fichier public ne contient pas certains navires militaires et de police. Un point sans AIS n'y est donc pas « non
  identifié » : il en reste 30 après le tri, que je compte sans les montrer. La plaisance n'est pas montrée non plus.
- Une seule zone et une seule image : cela ne dit pas si le moteur marche dans le reste des États-Unis.
- Les données américaines restent à part, dans `data/amerique/`. Les résultats danois ne changent pas.

## Positions vérifiées : annoncés, mais pas vus

Un navire annonce sa position par AIS. Le radar voit-il vraiment quelque chose à cet endroit ? Une croix sur la carte
montre un navire annoncé mais pas vu : jaune si le radar aurait dû le voir, grise si je ne conclus pas.

Ne pas voir un navire ne prouve rien tout de suite. Le moteur élimine d'abord les explications ordinaires :

1. **Trop petit pour cette mer ?** L'écho attendu dépend de la taille du navire et de la brillance de la mer. Je regarde
   les 80 navires de taille la plus proche : combien passeraient sous le seuil ? Au-delà de 2 sur 100, je ne conclus pas.
2. **Caché par un voisin ?** Si l'écho d'un autre navire couvre l'endroit, je ne conclus pas.
3. **Horloge fausse ?** Je cherche un point de la bonne taille sur son trajet, 10 minutes avant et après. Un point écarté
   par le tri, par exemple près d'une éolienne, suffit pour douter.

S'il ne reste rien, le navire est « absent du radar ». Cela ne dit pas pourquoi : position fausse, GPS brouillé ou erreur
dans le message.

```bash
.venv/bin/python -m panoptes.positions_relever 2026-11-24 danemark                                # environ 25 s
.venv/bin/python -m panoptes.positions_relever 2026-11-24 skagerrak                               # environ 45 s
.venv/bin/python -m panoptes.positions_juger 2026-11-24 danemark skagerrak                        # 1 s
.venv/bin/python -m panoptes.positions_valider 2026-11-20:baltique 2026-11-29:kattegat_nord       # environ 35 s
```

L'écho attendu est appris sur les deux images du 24 novembre : leurs relevés doivent exister pour juger un autre jour.

**Sur mes 4 images : 498 positions vérifiées, aucun navire absent.** Le 24 novembre, 282 positions sur 290 sont
confirmées, 5 navires sont cachés par un voisin et 3 petits bateaux de pêche sont trop petits pour conclure.

**Mesuré sur des cas connus.** Comme je n'ai trouvé aucun absent, j'ai fabriqué des fausses positions pour savoir si le
moteur saurait en trouver. Il a été réglé sur le 24 novembre et vérifié une seule fois sur deux autres jours.

| Essai | Nombre | Le moteur dit « absent » | La méthode simple dit « absent » | Il faudrait |
|---|---|---|---|---|
| Vrais navires, tels quels | 208 | **0** | 4 | aucun |
| Position faussée de plus de 5 km | 1 040 | **976** | 1 036 | tous |
| Horloge déréglée de 1 à 5 minutes | 1 002 | **0** | 945 | aucun |

La méthode simple dit « absent » dès qu'il n'y a aucun point brillant à l'endroit annoncé. Les attentes, écrites avant,
sont dans `reglages/positions.toml`. Toutes sont respectées.

Limites :

- **Petits bateaux :** entre 15 et 20 m, le moteur ne trouve que 2 fausses positions sur 50. À partir de 30 m, 956 sur 970.
- « Aucun absent » vaut pour ces 4 images des eaux danoises et de leurs voisines, à la minute de l'image. Pas ailleurs.
- Les fausses positions sont tirées au hasard. Une position inventée contre un autre navire donnerait « caché par un
  voisin ».
- Les navires dont l'AIS se fige, ou dont la position saute à plus de 60 nœuds, ne sont pas jugés. À l'heure de ces
  images, il y avait un seul AIS figé, en Baltique, et aucune position qui saute.
- L'écho attendu vient d'une seule journée. Par une mer bien plus forte, il faudrait le réapprendre.
- La plaisance et les bateaux de moins de 15 m ne sont pas vérifiés : ce sont surtout des particuliers.

## Dossiers : relier les événements proches

Un **dossier** relie un navire sans AIS à un câble sous-marin, à moins de 1 km, ou à un autre navire sans AIS, à moins de 2 km.
Il a un score, des preuves avec leurs sources, des explications ordinaires, et la liste de ce que je ne sais pas.

```bash
.venv/bin/python -m panoptes.fusion_habitudes 2026-11       # range un mois de navires : 190 443, sans identité
.venv/bin/python -m panoptes.fusion_dossiers 2026-11-24     # ouvre les dossiers du jour, quelques secondes
.venv/bin/python -m panoptes.carte_exporter 2026-11-24      # met la mesure dans Sources, et écrit dossiers.txt
```

Les dossiers ne sont **pas sur la carte** : 86 % des navires en dossier le sont par hasard, et je ne sais pas lesquels. La page
« Sources et limites » garde cette mesure. Les dossiers rédigés restent dans `data/propre/fusion/`, sur l'ordinateur.

**Le score.** Pour chaque indice, je compte des navires réels, à moins de 100 km, les autres jours du mois :

1. pas d'AIS : quelle part des navires de cette taille est dans ce cas ici ?
2. câble : quelle part des navires avec AIS passe aussi près d'un câble ?
3. voisin : quelle part des navires a un autre navire sans AIS aussi près ?

Une part de 1 sur 8 vaut 3 points, comme 3 fois « pile » de suite. Plus précisément, k navires sur n valent
`-log2((k + 1) / (n + 2))` points : grâce au + 1, rien ne paraît impossible quand on a peu de navires. Les points
s'additionnent, et un dossier s'ouvre à 8. Des navires voisins forment un seul dossier, avec le score du plus inhabituel.

Le brouillage GPS ne donne **aucun point**. C'est une explication possible : un navire au GPS brouillé annonce une fausse
position, et son AIS n'est alors pas relié à son écho.

**Le 24 novembre 2026 :** 1 974 navires sans AIS associé, dont 59 en dossier, dans 34 dossiers.

### Combien de dossiers sont dus au hasard ?

Aucune liste ne dit quels navires avaient quelque chose à cacher. Je compare donc à un monde sans lien : je mélange les
étiquettes « sans AIS » entre des navires de même taille, dans la même case de 2° et le même jour, 200 fois. Les règles sont
dans `reglages/fusion.toml`, choisies sur les 15 premiers jours du mois. La vérification a été faite une seule fois, sur
14 autres jours (du 16 au 30, sans le 24, qui est sur la carte).

| Vérification, 14 jours | Navires en dossier | Au hasard | Part du hasard |
|---|---|---|---|
| Score 8 ou plus | 579 | 499 (de 453 à 542) | **86 %** |
| Score 12 ou plus | 69 | 34 (de 24 à 47) | 50 % |
| Avec le câble seul | 90 | 85 (de 72 à 97) | 94 % |
| Avec le voisin seul | 447 | 369 (de 326 à 406) | 83 % |
| Règle simple : tout ce qui est proche | 4 940 | 4 846 (de 4 779 à 4 936) | 98 % |

Ce que ça veut dire :

- **La plupart des dossiers sont dus au hasard.** Il y en a un peu plus que prévu, et aucun mélange n'en donne autant. Mais je
  ne peux pas dire lesquels.
- **Je n'ai pas montré de lien entre les navires sans AIS et les câbles.** 55 mélanges sur 200 donnent autant de navires près
  d'un câble que la réalité.
- Les navires sans AIS sont un peu plus souvent côte à côte que le hasard ne le veut. Ça peut être une pêche en groupe, un
  mouillage, ou un endroit mal capté.
- Le score trie mieux qu'une simple distance, qui garde 4 940 navires dont 98 % de hasard.
- Si un navire connu, à moins de 1 km d'un câble, avait coupé son AIS, il aurait eu un dossier 1 329 fois sur 3 024 (44 %).
  Les autres sont là où des navires sans AIS près d'un câble sont courants.

Tout est dans ce que j'attendais avant de vérifier : entre 75 et 95 % de hasard, et au moins 35 % des navires cachés trouvés.

### Croiser Global Fishing Watch et mes images

Là où j'ai une image et l'AIS danois, je vérifie les navires « sans AIS » de Global Fishing Watch (GFW) avant de les noter. Sur
mes 4 images de novembre, j'en écarte 26 sur 40 : l'AIS danois en connaît 7, et mon tri voit autre chose qu'un navire pour 19
(10 véhicules sur un pont, 6 échos fantômes, 3 objets déjà là). À l'inverse, GFW connaît l'AIS de 6 de mes 40 « non
identifiés » : leur fiche le dit maintenant.

Limites :

- **Aucun des 34 dossiers n'est dans mes images.** Aucun n'a donc été vérifié avec un AIS complet.
- Mon point et celui de GFW viennent souvent de la même image Sentinel-1 : ce n'est jamais compté comme deux preuves.
- Avant d'écrire les règles, j'avais déjà regardé la part de navires sans AIS par taille sur tout le mois. Les jours de
  vérification n'étaient donc pas totalement neufs, mais aucun score n'y avait été calculé.
- Mon tri peut se tromper, et 40 navires autour du Danemark ne disent pas ce que vaut GFW ailleurs.
- Additionner les points suppose que les indices sont indépendants. En vrai, un score de 8 ou plus arrive à 1 navire sur 172 par
  hasard, et pas à 1 sur 256 : « 8 fois pile » est un ordre de grandeur.
- Un objet sans AIS revu au même endroit un autre jour est mis de côté : 234 le 24 novembre. C'est souvent un objet fixe, mais un
  navire qui reste à l'ancre plusieurs jours est écarté aussi.
- La carte des câbles est incomplète, et ses tracés sont simplifiés à 500 m. Les traits droits de plus de 100 km ne comptent
  pas : ce sont des dessins, pas des positions.
- 34 % des navires en dossier sont sous une case de GPS brouillé, contre 23 % des navires sans AIS. Je n'en conclus rien : ces
  cases sont aussi des mers très fréquentées.

**Un piège évité.** Mes tests ont trouvé une erreur avant la vérification. Je reliais les bouts d'un câble par une ligne droite
qui coupait à travers la Terre : au milieu du trait le plus long, 2 286 km, le câble se retrouvait 100 km sous la surface.

## Câbles sous-marins

```bash
.venv/bin/python -m panoptes.cables_telecharger
.venv/bin/python -m panoptes.cables_nettoyer
```

Limites de cette couche :

- Elle est **incomplète**, surtout au Moyen-Orient, et certains tracés sont coupés.
- L'état d'un câble est « inconnu » quand la source ne le dit pas.
- Un câble présent dans les deux sources est marqué « doublon probable ».
- Les eaux néerlandaises sont vides exprès : les autorités ont retiré ces tracés pour
  protéger les câbles, donc on ne les affiche pas, même si une autre source les donne.
- Ne pas utiliser pour naviguer, creuser ou jeter l'ancre.

## Démo du lancement

```bash
.venv/bin/python -m panoptes.demo_exporter     # environ 30 s
```

La démo raconte un des 702 tests de la vérification : un cargo de 120 m, le 29 novembre 2026, dont j'ai caché l'AIS pendant
3 heures. `reglages/demo.toml` dit lequel.

- **C'est le vrai test.** Le programme refait toute la vérification avec le même hasard. S'il ne retrouve pas exactement
  555 bonnes réponses sur 702, il s'arrête. Le moteur n'a pas été modifié.
- **L'exemple est choisi.** Je l'ai pris parce qu'il est clair, et la démo le dit. Elle donne aussi le vrai score : au
  Danemark, quand le moteur désigne un point en étant sûr à 80 % ou plus, il a raison 219 fois sur 226.
- **Le navire n'est pas nommé.** Seuls un type (cargo), une longueur arrondie et un trajet sont publiés.

## Ouvrir la carte

```bash
.venv/bin/python -m panoptes.satellite nuit   # une seule fois : l'image de la Terre du fond, 5 Mo, environ 2 min
.venv/bin/python -m panoptes.carte_exporter 2026-11-24
.venv/bin/python -m panoptes.serveur
```

Puis ouvrir http://localhost:8471 dans le navigateur. L'adresse retient le choix : `#bateaux`, `#enquetes`, `#gps`, `#tout`,
ou `#image` pour les images du satellite SENTINEL-1D. L'ancienne adresse `#disparus` ouvre les bateaux. Sans choix, la démo se
lance à la première visite seulement ; « Voir la démo » la relance. En venant d'Orbitarium, on arrive sur les bateaux.

- `carte_exporter` prépare les fichiers du navigateur dans `data/web/` : un fichier d'avions par heure,
  les câbles, le fond de carte et les zones grises.
- `satellite` prépare le fond, la même Terre que dans Orbitarium, coupée en 581 petites images : `nuit` pour la « Black Marble » de
  la NASA (2016), avec les lumières des villes, pâlies pour ne pas ressembler aux points orange. `jour` prépare l'ancien fond, la
  « Blue Marble » de 2004 (13 Mo) : ajouter `?fond=jour` à l'adresse pour le revoir. C'est un décor : aucun navire n'y est repéré.
  Sans lui, la carte montre les continents dessinés.
- Les crédits sont repliés derrière le bouton « i », pour ne pas cacher la carte sur un téléphone. Les sources restent écrites
  dans « Tout voir » et dans « Sources et limites ».
- Une case de 1° est **grise** si des avions y ont été captés pendant moins de 10 minutes dans la journée.
  Pas de données ne veut pas dire qu'il ne se passe rien.
- La page est dans `web/` : `carte.js` dessine le globe, `satellite.js` pose l'image de la Terre, `bateaux.js` les points bleus et orange, `jours.js` la lecture jour par jour, `detroits.js` les 7 passages, `incidents.js` les câbles abîmés, `ports.js` les ports, `bases.js` les bases de lancement, `routes.js` les routes des cargos, `demo.js` raconte la démo, `feuille.js` fait glisser le panneau sur
  téléphone, `fiche.js` écrit la fiche d'un point, `frise.js` gère l'heure, `avions.js` relit les avions.
- En haut, « Espace | Mer » passe à [Orbitarium](https://github.com/louis75aubin-prog/orbitarium). Les deux sites forment une seule
  appli, avec une seule icône. `web/js/passage.js` et `web/passage.css` sont **les mêmes fichiers dans les deux dépôts** : une
  modification se recopie là-bas, et `tests/test_passage.py` échoue si on l'oublie. Pour essayer les deux ensemble, voir
  [louis75aubin-prog.github.io](https://github.com/louis75aubin-prog/louis75aubin-prog.github.io).
- `web/sw.js` garde la carte en mémoire : elle s'ouvre vite, et sans connexion après une première visite, sauf les avions.
  La page lit elle-même les fichiers de la carte, car sur iPhone MapLibre ne passerait pas par cette mémoire.
- Le globe utilise [MapLibre GL JS](https://maplibre.org/) (BSD-3-Clause), copié dans `web/vendor/`.
- Le design suit les [règles d'Apple](https://developer.apple.com/design/human-interface-guidelines) :
  police du système, mode clair ou sombre selon l'ordinateur. Tout est dans `web/style.css`.

## Mettre en ligne sur GitHub Pages

```bash
.venv/bin/python -m panoptes.site_preparer            # fabrique data/publication/site et donnees.zip, sans rien envoyer
.venv/bin/python -m panoptes.site_preparer --depot    # vérifie les fichiers du dépôt et tout son historique
```

Le code va dans Git. Les données préparées (41 Mo) n'y vont **jamais** : elles sont jointes à une « release » GitHub, et
`.github/workflows/publier.yml` assemble les deux. Le programme refuse de continuer s'il trouve :

- une clé, un jeton, un lien signé, une adresse mail ou un chemin de l'ordinateur ;
- un champ qui identifierait un navire ou un avion, comme un MMSI ;
- un fichier de données absent de [LICENCES.md](LICENCES.md).

Pour publier, une fois le dépôt GitHub créé (public, sinon Pages est payant) :

1. envoyer le code, avec l'adresse mail `noreply` de GitHub ;
2. créer la release : `gh release create donnees data/publication/donnees.zip --title "Données préparées" --notes-file LICENCES.md` ;
3. choisir « GitHub Actions » dans Settings > Pages, puis lancer « Publier » dans l'onglet Actions.

Pour changer les données plus tard : `gh release upload donnees data/publication/donnees.zip --clobber`, puis relancer « Publier ».

## Tests

```bash
.venv/bin/python -m pytest
```

## Règles

- Pas de données ne veut pas dire qu'il ne se passe rien.
- Les positions sont celles **annoncées par les avions** : un GPS brouillé peut les fausser.
- On écrit « non identifié » ou « inhabituel », jamais « illégal ».
- Aucun identifiant d'avion ou de navire n'est gardé dans les données préparées pour la carte.
- Les données et les clés ne vont jamais dans Git.

## Sources

| Source | Utilisation | Licence |
|---|---|---|
| [adsb.lol](https://github.com/adsblol/globe_history_2026) | positions des avions | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |
| [Global Fishing Watch](https://globalfishingwatch.org/data-download/) | navires vus par radar | [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) |
| [Copernicus Sentinel-1](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice), copie de Microsoft Planetary Computer | image radar | libre, avec la mention « Contains modified Copernicus Sentinel data 2026 » |
| [Autorité maritime danoise](https://www.dma.dk/safety-at-sea/navigational-information/ais-data/ais-data-management-policy) | AIS | libre, sans licence nommée ; ne jamais identifier de personnes |
| [NOAA, Marine Cadastre](https://hub.marinecadastre.gov/pages/vesseltraffic) | AIS américain, pour le test à Los Angeles | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/), domaine public |
| [EMODnet](https://emodnet.ec.europa.eu/en/human-activities), assemblé par Cogea Srl | câbles | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| [© les contributeurs d'OpenStreetMap](https://www.openstreetmap.org/copyright) | câbles, trait de côte, éoliennes, ponts, routes | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |
| [xView3-SAR](https://iuu.xview.us/), [Paolo et al., 2022](https://arxiv.org/abs/2206.00897) | étiquettes du match de l'IA | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), non commercial |
| [Marine Regions](https://www.marineregions.org/), Flanders Marine Institute | limites des eaux masquées | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| [Wikidata](https://www.wikidata.org/) | position des ports | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/), domaine public |
| [GCAT](https://planet4589.org/space/gcat/), Jonathan McDowell, repris d'Orbitarium | bases de lancement | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| [Natural Earth](https://www.naturalearthdata.com/) | terres, si l'image satellite manque | domaine public |
| [NASA Earth Observatory](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/), « Black Marble » (2016) et « Blue Marble: Next Generation » (2004), servies par GIBS | images satellite du fond | utilisation libre, source citée |

Chaque fichier de données est accompagné d'une fiche `source.json` : origine, licence, date
et modifications faites.
