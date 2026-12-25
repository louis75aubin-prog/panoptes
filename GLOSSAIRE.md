# Glossaire de Panoptès

Chaque terme technique utilisé dans le projet, avec quatre choses : une explication en une phrase,
l'endroit où il sert dans le code, la question piège qu'un ingénieur pourrait poser, et la réponse.

Ce fichier est mis à jour à chaque étape. `tests/test_glossaire.py` vérifie que chaque fichier et chaque nom
cités après « Où » existent encore. Les chiffres sont ceux de la journée du 24 novembre 2026.

**Sommaire :** [Avions](#avions) · [Brouillage GPS](#brouillage-gps) · [Origine du brouillage](#origine-du-brouillage) · [Télécharger](#télécharger) · [Ranger les données](#ranger-les-données) ·
[Cartes et géométrie](#cartes-et-géométrie) · [Câbles](#câbles) · [Navires](#navires) ·
[Ma détection radar](#ma-détection-radar) · [Intelligence artificielle](#intelligence-artificielle) · [Enquêtes](#enquêtes) ·
[Positions vérifiées](#positions-vérifiées) · [Dossiers](#dossiers) · [Écran d'accueil](#écran-daccueil) · [Page web](#page-web) · [Mise en ligne](#mise-en-ligne) · [Méthode et licences](#méthode-et-licences)

## Avions

### ADS-B
Un avion annonce lui-même sa position par radio, et n'importe quelle antenne proche peut l'entendre.
- **Où :** `avions_nettoyer.py` (`ADSB`, `en_tableau`)
- **Piège :** Si un avion n'est pas sur ta carte, c'est qu'il n'était pas là ?
- **Réponse :** Non. Il a pu voler loin de toute antenne, couper son émetteur ou ne pas en avoir. La carte montre les avions captés, pas tous les avions.

### MLAT (multilatération)
On calcule la position d'un avion en comparant l'heure d'arrivée de son signal sur plusieurs antennes.
- **Où :** `avions_nettoyer.py` (`MLAT`), `avions.js` (`methode_mlat`)
- **Piège :** Pourquoi garder la méthode de chaque position ?
- **Réponse :** L'ADS-B vient du GPS de l'avion, donc un GPS brouillé la fausse. Le MLAT ne dépend pas de ce GPS. Comparer les deux pourra servir pour la V2.

### Position captée
Un point à un instant donné : latitude, longitude, altitude, vitesse et méthode.
- **Où :** `avions_nettoyer.py` (`lire_positions`, `alleger`)
- **Piège :** Tu as 2,9 millions de points. Ça fait 2,9 millions d'avions ?
- **Réponse :** Non. On garde un point par avion et par minute, donc un vol de deux heures donne environ 120 points. À midi, il y avait 3 153 avions captés.

### Identifiant OACI
C'est le numéro de 24 bits propre à chaque avion, un peu comme une plaque d'immatriculation.
- **Où :** `avions_nettoyer.py` (`alleger` s'en sert, `en_tableau` ne le copie pas)
- **Piège :** Tes données sont donc parfaitement anonymes ?
- **Réponse :** Non, pas parfaitement. L'identifiant est supprimé, mais une trajectoire reste visible et la source publique contient toujours le numéro. On réduit le risque, on ne le met pas à zéro.

### UTC
C'est l'heure de référence mondiale, la même partout, sans heure d'été.
- **Où :** `avions_nettoyer.py` (`en_tableau`), `frise.js` (`heureDeParis`)
- **Piège :** Pourquoi ne pas tout enregistrer en heure de Paris ?
- **Réponse :** La zone couvre plusieurs fuseaux, et l'heure de Paris saute deux fois par an. On enregistre en UTC et on convertit seulement à l'affichage.

### Nœud et pied
Ce sont les unités de l'aviation : 1 nœud = 1,852 km/h et 1 pied = 0,3048 m.
- **Où :** `avions_nettoyer.py` (`en_tableau`)
- **Piège :** Ton altitude est-elle la hauteur au-dessus du sol ?
- **Réponse :** Non. C'est une altitude annoncée par l'avion, pas la distance jusqu'au sol. Au-dessus d'une montagne, l'avion est donc plus près du sol que le chiffre ne le laisse croire.

## Brouillage GPS

La V2 : où les avions perdent leur GPS. Réglée sur le 24 novembre 2026, vérifiée sur le 10 décembre.

### Brouillage
Un émetteur couvre le signal du GPS, très faible, et les appareils autour ne savent plus où ils sont.
- **Où :** `gps_juger.py` (`juger`)
- **Piège :** Tu as trouvé des brouilleurs ?
- **Réponse :** Non. J'ai trouvé des endroits où trop d'avions perdent leur GPS pour que ce soit un hasard. Le brouillage est l'explication la plus probable, mais je ne vois ni l'appareil ni celui qui l'utilise.

### Leurrage
Un faux signal GPS fait croire à l'avion qu'il est ailleurs.
- **Où :** `gps_juger.py` (`est_mauvais`)
- **Piège :** Ta carte le montre-t-elle ?
- **Réponse :** Non. L'avion trompé croit que son GPS marche très bien, donc ses notes restent bonnes. C'est une vraie limite.

### NIC
La note de confiance de l'avion dans sa position : 7 veut dire « juste à 0,2 mille marin près, soit 370 m ».
- **Où :** `gps_juger.py` (`NIC_MIN`)
- **Piège :** Pourquoi le seuil de 7 ?
- **Réponse :** Je ne l'ai pas choisi : c'est le minimum exigé des avions par la règle américaine 14 CFR 91.227.

### NACp
La note de précision de la position : 8 veut dire « à 0,05 mille marin près, soit 93 m ».
- **Où :** `gps_juger.py` (`NAC_P_MIN`)
- **Piège :** Quelle différence avec le NIC ?
- **Réponse :** NACp dit la précision habituelle. NIC dit la limite que l'erreur ne dépasse presque jamais. Un brouillage fait souvent tomber les deux.

### Trace
Le fichier d'un avion pour une journée, avec ses points et ses notes.
- **Où :** `gps_telecharger.py` (`lire_trace`)
- **Piège :** Tu peux donc suivre un avion ?
- **Réponse :** Le fichier d'origine le permet, le mien non. Je remplace le numéro par un numéro au hasard, je ne garde ni immatriculation ni type, et j'écarte les avions qui demandent à ne pas être suivis.

### Échantillon
Une partie tirée au hasard, assez grande pour représenter le tout.
- **Où :** `gps_telecharger.py` (`fichiers_de_traces`, `lire_part`)
- **Piège :** Tu lis seulement 4 avions sur 10 : es-tu sûr qu'ils sont pris au hasard ?
- **Réponse :** Les fichiers sont rangés par les deux derniers chiffres du numéro de l'avion, qui ne disent rien de l'endroit où il vole. Et deux moitiés tirées au hasard donnent presque la même carte.

### Témoin
Un avion qui peut dire si le GPS marche à un endroit, parce que le sien marchait peu avant ou peu après.
- **Où :** `gps_juger.py` (`temoigne`, `PANNE_RECENTE_S`)
- **Piège :** Pourquoi écarter un avion en panne depuis une heure ?
- **Réponse :** Il a pu être brouillé très loin. Au-dessus de l'Allemagne, 98 % des mauvaises notes venaient de tels avions. Les compter aurait donné 15 fausses alertes au lieu de 0 dans la région calme.

### Loi binomiale
Le calcul des chances d'avoir au moins tant de « oui » sur tant d'essais.
- **Où :** `gps_juger.py` (`par_hasard`, `FOND`)
- **Piège :** 3 avions touchés sur 10, est-ce suffisant ?
- **Réponse :** Non, de justesse. Si 1 avion sur 100 est touché sans brouillage, en avoir 3 sur 10 arrive environ une fois sur 8 800, et je demande moins d'une fois sur 10 000. 3 sur 9 suffit. 3 sur 300 est tout à fait normal.

### Fourchette de confiance
L'intervalle où se trouve la vraie valeur 95 fois sur 100.
- **Où :** `gps_juger.py` (`fourchette`)
- **Piège :** 12 avions sur 14, c'est 86 % ?
- **Réponse :** C'est 86 % de mes avions. Avec seulement 14, la vraie part est entre 60 et 96 %. Plus il y a d'avions, plus la fourchette est étroite.

### Région calme
Un endroit où l'on pense qu'il n'y a pas de brouillage, pour compter les fausses alertes.
- **Où :** `gps_valider.py` (`REGION_CALME`)
- **Piège :** Comment sais-tu qu'elle est calme ?
- **Réponse :** Je ne le sais pas avec certitude, c'est une hypothèse écrite dans le code. S'il y avait eu un vrai brouillage, je l'aurais compté comme une erreur : ma mesure est donc plutôt sévère.

### Horizon radio
La distance au-delà de laquelle la courbure de la Terre cache un émetteur.
- **Où :** `brouillage.js` (`direLaCase`), `gps_origine.py` (`horizon_km`)
- **Piège :** Pourquoi 400 km ?
- **Réponse :** Un avion à 10 km d'altitude « voit » le sol jusqu'à environ 410 km. Un brouilleur peut donc le gêner depuis un autre pays. C'est pour cela que je donne une zone large, jamais un point.

## Origine du brouillage

### Zone d'origine
La région où se trouve probablement le brouilleur.
- **Où :** `gps_origine.py` (`chercher`, `zone_a`), `origine.js` (`texteDeLaZone`)
- **Piège :** Pourquoi ne pas mettre un point au milieu ?
- **Réponse :** Le milieu n'est pas plus sûr que le reste. Un point ferait croire à une précision que je n'ai pas : mes zones font plus de 200 km de large.

### Perte de GPS
Le moment où le GPS d'un avion passe de bon à mauvais.
- **Où :** `gps_origine.py` (`relever`)
- **Piège :** Pourquoi compter les pertes, et pas les avions en panne ?
- **Réponse :** Un avion en panne peut avoir été touché très loin de là. L'endroit où le GPS lâche est bien plus près du brouilleur que l'endroit où l'avion est encore en panne une heure après.

### GPS qui clignote
Un GPS qui marche quelques secondes, puis retombe en panne.
- **Où :** `gps_origine.py` (`sans_clignotement`, `CLIGNOTE_S`)
- **Piège :** Qu'est-ce que ça change ?
- **Réponse :** Sans cette règle, un seul avion brouillé compterait pour dix pertes. Un retour de moins de 3 minutes n'est donc pas un vrai retour.

### Étage d'altitude
Une tranche de hauteur, comme « entre 6 000 et 9 000 m ».
- **Où :** `gps_origine.py` (`ETAGES_M`, `ALTITUDES_M`), `gps_altitude.py` (`associer`)
- **Piège :** D'où vient l'altitude, si les notes GPS ne l'ont pas ?
- **Réponse :** Des positions du même jour, déjà téléchargées. Je relie chaque note à la position la plus proche, à moins de 4 km. En général, elle vient du baromètre de l'avion, qui marche même quand le GPS est brouillé.

### Brouilleur imaginaire
Un brouilleur inventé par le calcul, pour voir s'il expliquerait les pertes.
- **Où :** `gps_origine.py` (`Portees`)
- **Piège :** Tu les places comment ?
- **Réponse :** Partout : un par case d'un demi-degré, avec neuf portées. Je n'écris jamais d'avance un endroit connu, sinon je trouverais ce que je cherche.

### Gain
Combien de fois un brouilleur explique mieux les pertes que le hasard, en logarithme.
- **Où :** `gps_origine.py` (`gain`, `GAIN_MIN`)
- **Piège :** Pourquoi un logarithme ?
- **Réponse :** Les nombres sont énormes. Un gain de 15 veut dire 3 millions de fois mieux, et un gain de 30 veut dire 3 millions de fois 3 millions.

### Essayer beaucoup d'endroits
Plus on fait d'essais, plus le hasard finit par en réussir un.
- **Où :** `gps_origine.py` (`GAIN_MIN`)
- **Piège :** 3 millions de fois mieux que le hasard, ce n'est pas exagéré ?
- **Réponse :** Non. J'essaie environ 200 000 combinaisons d'endroits et de portées, donc le hasard a 200 000 chances. Il faut diviser : il reste environ 16 fois mieux.

### Pertes par paquets
Plusieurs pertes qui ont la même cause, et ne sont donc pas des preuves séparées.
- **Où :** `gps_origine.py` (`PRUDENCE`)
- **Piège :** Pourquoi diviser le nombre de pertes par 4 ?
- **Réponse :** Quand un brouilleur s'allume, dix avions tombent en panne à la même minute. C'est un seul événement. Sans cette prudence, les zones étaient trop petites et trop souvent fausses. Le 4 a été choisi sur le jour de réglage.

### Zone à 80 %
La plus petite zone qui contient 80 % de la probabilité.
- **Où :** `gps_origine.py` (`zone_a`, `PART_DE_LA_ZONE`)
- **Piège :** Donc elle est juste 80 fois sur 100 ?
- **Réponse :** C'est le but, et il faut le vérifier. Avec de faux brouilleurs, elle est juste 89 fois sur 100 : je suis un peu trop prudent. Avec les vrais, je ne peux pas le mesurer : je n'ai pas de liste sûre de leurs positions.

### Flou volontaire
On étale la probabilité sur les cases voisines, pour ne pas être trop sûr de soi.
- **Où :** `gps_origine.py` (`flouter`, `FLOU_CASES`)
- **Piège :** Tu rends ton résultat moins bon exprès ?
- **Réponse :** Oui. Mon brouilleur imaginaire est un cercle parfait, un vrai ne l'est pas. Sans flou, le calcul serait précis mais faux. Le flou fait environ 80 km.

### Contrôle par moitiés
Refaire le calcul avec la moitié des avions, tirés au hasard, pour voir si la réponse tient.
- **Où :** `gps_origine.py` (`compter_les_retours`, `SOLIDE_MIN`)
- **Piège :** Une zone retrouvée 20 fois sur 20 est donc vraie ?
- **Réponse :** Non, elle est stable. Si ma méthode se trompe, elle se trompe 20 fois. Mais une zone retrouvée 5 fois sur 20 dépend trop de quelques avions : je ne la montre pas.

### Faux brouilleur
Un brouilleur inventé dont je connais la place, pour noter le moteur.
- **Où :** `gps_origine_valider.py` (`fabriquer`, `a_portee`)
- **Piège :** C'est toi qui fabriques le problème et la solution : c'est de la triche ?
- **Réponse :** C'est le risque. Le faux brouilleur est donc plus compliqué que ce que le moteur imagine : relief, avions résistants, pannes qui durent, côté sans données. Mais il reste plus simple qu'un vrai.

### Méthode simple
Le calcul facile auquel je me compare : un cercle au milieu des cases rouges.
- **Où :** `gps_origine_valider.py` (`methode_simple`)
- **Piège :** Ton moteur est-il toujours meilleur ?
- **Réponse :** Non. Avec un seul brouilleur et des avions partout, le cercle fait aussi bien. Il se trompe quand un côté n'a pas d'avions : le milieu des cases rouges se décale alors du côté où l'on voit.

## Télécharger

### Requête Range
On demande au serveur seulement un morceau d'un fichier, au lieu du fichier entier.
- **Où :** `avions_telecharger.py` (`lire_morceau`)
- **Piège :** Et si le serveur ignore ta demande et envoie tout ?
- **Réponse :** Il répond alors avec le code 200 au lieu de 206. Le programme vérifie ce code et s'arrête. Grâce à Range, on prend environ 0,8 Go au lieu de 3,5 Go.

### Archive tar
Plusieurs fichiers mis bout à bout dans un seul, chacun précédé d'une étiquette de 512 octets.
- **Où :** `avions_telecharger.py` (`lire_etiquette`, `parcourir`)
- **Piège :** Pourquoi ne pas lire directement la liste des fichiers ?
- **Réponse :** Un tar n'a pas de sommaire. Il faut sauter d'étiquette en étiquette.

### Dichotomie
On cherche en coupant la zone de recherche en deux à chaque essai.
- **Où :** `avions_telecharger.py` (`lister_positions`, `derniere_trace`)
- **Piège :** À quelle condition la dichotomie marche-t-elle ?
- **Réponse :** Il faut que tout soit rangé : ici, les traces d'abord, puis les positions. Si elles étaient mélangées, la recherche pourrait se tromper.

### Somme de contrôle
C'est un petit nombre calculé à partir du contenu, qui change si le fichier est abîmé.
- **Où :** `avions_telecharger.py` (`telecharger_un`, avec `gzip`)
- **Piège :** Est-ce que ça prouve que les données sont vraies ?
- **Réponse :** Non. Ça prouve seulement que le fichier n'a pas été abîmé en route. Une donnée fausse au départ reste fausse.

### Fichier provisoire
On écrit d'abord dans un fichier `.part`, et on lui donne son vrai nom seulement à la fin.
- **Où :** `avions_telecharger.py` (`provisoire`), `outils.py` (`telecharger_json`)
- **Piège :** Que se passe-t-il si le Mac s'éteint pendant le téléchargement ?
- **Réponse :** Il reste un `.part`, jamais un fichier incomplet qui aurait l'air bon. On relance, et seuls les fichiers manquants sont repris.

### Image en carreaux
Une grande image rangée en petits carrés, ce qui permet de ne télécharger que ceux dont on a besoin.
- **Où :** `amerique.py` (`carreaux_utiles`, `taille_des_carreaux`, `copier_les_carreaux`)
- **Piège :** Et si tu avais jeté un carreau utile ?
- **Réponse :** Je garde tout ce qui est à moins de 7 km de la mer. Le reste vaut 0, ce que mon programme lit comme « pas de mesure ». J'ai pris 426 Mo au lieu de 1 062.

### Téléchargement en parallèle
On télécharge plusieurs fichiers en même temps, parce qu'on passe surtout son temps à attendre le réseau.
- **Où :** `avions_telecharger.py` (`ThreadPoolExecutor`), `leger.toml` (`telechargements_en_parallele`)
- **Piège :** Pourquoi 3 à la fois et pas 48 ?
- **Réponse :** Pour ne pas surcharger un service gratuit, et parce que chaque fichier passe en mémoire : le MacBook n'a que 8 Go.

### API, WFS et Overpass
Une API est une adresse faite pour les programmes ; WFS et Overpass sont deux façons d'y demander des objets de carte.
- **Où :** `cables_telecharger.py` (`EMODNET`, `OVERPASS`, `REQUETE_OSM`)
- **Piège :** Que fais-tu si le serveur renvoie une page d'erreur ou une réponse coupée ?
- **Réponse :** `telecharger_json` refuse ce qui n'est pas du JSON, ce qui est vide, et ce qu'Overpass signale comme incomplet.

## Ranger les données

### Parquet
Un format de tableau compressé et rangé par colonnes, plus petit et plus rapide à relire qu'un CSV.
- **Où :** `avions_nettoyer.py` (`ParquetWriter`), `carte_exporter.py` (`lire_avions`)
- **Piège :** Pourquoi le navigateur ne lit-il pas directement le Parquet ?
- **Réponse :** Il lui faudrait une bibliothèque de plus. On lui prépare des fichiers binaires tout simples, un par heure.

### NumPy et calcul par tableau
On applique une opération à des millions de nombres d'un coup, au lieu d'une boucle Python.
- **Où :** `avions_nettoyer.py` (`garder_zone`, `lire_positions`)
- **Piège :** Pourquoi est-ce plus rapide qu'une boucle ?
- **Réponse :** La boucle existe toujours, mais dans du code compilé, sur des nombres rangés côte à côte en mémoire.

### Dépassement de capacité
Un nombre trop grand pour sa case mémoire repart dans les négatifs.
- **Où :** `avions_nettoyer.py` (`en_tableau`, avec `float64`)
- **Piège :** Où risquais-tu ce bug ?
- **Réponse :** L'altitude est sur 16 bits, au maximum 32 767. Or 1 400 × 25 = 35 000. On passe donc en nombres à virgule avant de multiplier.

### Codage sur 16 bits
Chaque avion est écrit avec 4 petits nombres entiers, soit 8 octets en tout.
- **Où :** `carte_exporter.py` (`coder_avions`), `avions.js` (`decoder`)
- **Piège :** Qu'est-ce que tu perds en arrondissant ?
- **Réponse :** Un peu de précision : les positions tombent sur une grille d'environ 150 m au plus. C'est invisible à l'échelle du globe.

### Drapeau binaire
Un seul bit d'un nombre sert d'interrupteur pour dire oui ou non.
- **Où :** `carte_exporter.py` (`METHODE_MLAT`, `METHODE_AUTRE`), `avions.js` (`methode_autre`)
- **Piège :** La vitesse et la méthode partagent le même nombre. Elles ne se mélangent pas ?
- **Réponse :** Non. La vitesse prend les 12 premiers bits, donc 4 095 au maximum, et on a déjà écarté tout ce qui dépasse 2 500 km/h. Les drapeaux sont plus haut.

### Lecture par morceaux
On traite un gros fichier petit bout par petit bout, sans jamais le charger en entier.
- **Où :** `navires_nettoyer.py` (`lire_jour`, `BLOC_OCTETS`), `avions_nettoyer.py` (`nettoyer`)
- **Piège :** Pourquoi ne pas tout charger, c'est plus simple ?
- **Réponse :** Le fichier des passages du satellite pèse environ 750 Mo et prendrait bien plus de place une fois en mémoire. Avec 8 Go, le Mac ralentirait.

### TOML
Un fichier de réglages facile à lire pour un humain.
- **Où :** `config.py` (`lire_zone`, `lire_reglage`), `europe_moyen_orient.toml` (`limites`)
- **Piège :** Comment ajoutes-tu une zone ?
- **Réponse :** On copie le fichier de zone et on change les valeurs. Pas besoin de toucher au code.

### Fiche de source
Un petit fichier posé à côté des données, qui dit d'où elles viennent, leur licence et ce qu'on a modifié.
- **Où :** `avions_telecharger.py` (`fiche`), `cables_nettoyer.py` (`ecrire`), `sources.js` (`sources`)
- **Piège :** Comment prouves-tu d'où vient un point de ta carte ?
- **Réponse :** La fiche suit la donnée du téléchargement jusqu'à la page « Sources et limites », avec l'adresse et la date.

## Cartes et géométrie

### GeoJSON
Un format texte pour décrire des points, des lignes et des surfaces sur une carte.
- **Où :** `carte_exporter.py` (`objet`, `ecrire`, `FORMES_GEOJSON`)
- **Piège :** Dans quel ordre écris-tu les coordonnées ?
- **Réponse :** Longitude puis latitude, l'inverse de ce qu'on dit à l'oral. Se tromper envoie les points au mauvais endroit.

### WGS 84 (EPSG:4326)
Le système de latitude et de longitude utilisé par le GPS.
- **Où :** `cables_telecharger.py` (`EPSG`)
- **Piège :** Un degré de longitude, ça fait combien de kilomètres ?
- **Réponse :** Ça dépend de l'endroit : environ 111 km à l'équateur, la moitié à 60° de latitude, et zéro au pôle.

### Formule de haversine
Elle donne la distance entre deux points en suivant la surface d'une sphère.
- **Où :** `cables_nettoyer.py` (`distance_km`, `longueur_km`)
- **Piège :** La Terre n'est pas une sphère parfaite. Ton calcul est faux ?
- **Réponse :** Il est approché : l'erreur reste sous environ 0,5 %. C'est peu à côté des tracés eux-mêmes, qui sont simplifiés et parfois coupés.

### Simplification de tracé
On retire les points d'une ligne qui ne changent presque pas sa forme.
- **Où :** `cables_nettoyer.py` (`PRECISION_DEGRES`, `simplify`), `carte_exporter.py` (`exporter_fond`)
- **Piège :** Peut-on se servir de ta carte pour éviter un câble en jetant l'ancre ?
- **Réponse :** Surtout pas. Les tracés sont simplifiés à environ 500 m, et la couche est incomplète.

### Index spatial (STRtree)
Un rangement des formes par zones, pour trouver la plus proche sans les comparer toutes.
- **Où :** `cables_nettoyer.py` (`est_un_doublon`, `marquer_doublons`)
- **Piège :** Il cherche le plus proche en degrés ou en kilomètres ?
- **Réponse :** En degrés, ce qui n'est pas toujours le vrai plus proche. On recalcule ensuite la distance en kilomètres, mais on peut rater quelques doublons dans le nord.

### Surface vraie
On corrige les degrés, qui rétrécissent vers le nord, avant de comparer des surfaces.
- **Où :** `carte_exporter.py` (`surface`)
- **Piège :** Pourquoi ne pas simplement compter les cases grises ?
- **Réponse :** Une case du nord est plus petite qu'une case du sud. En comptant les cases, on trouve 66 % de gris ; en vraie surface, c'est 68 %.

### Zone grise
Une case de 1° où des avions ont été captés pendant moins de 10 minutes dans toute la journée.
- **Où :** `carte_exporter.py` (`minutes_de_signal`, `zones_grises`, `SIGNAL_MIN_MINUTES`)
- **Piège :** Pourquoi 10 minutes ? C'est un seuil scientifique ?
- **Réponse :** Non, c'est un choix, écrit sur la carte et facile à changer. Gris veut dire « je ne sais pas », jamais « il n'y a rien ».

### Globe et projection
Une projection dessine une Terre ronde sur un écran plat ; ici, la carte garde l'apparence d'un globe.
- **Où :** `carte.js` (`projection`, `styleDeLaCarte`)
- **Piège :** Pourquoi pas une carte plate classique ?
- **Réponse :** La projection plate la plus courante sur le web, Mercator, agrandit beaucoup le nord. Le globe évite de croire que la Norvège est géante.

### Image satellite de fond (Blue Marble et Black Marble)
Une image de la Terre faite par la NASA avec des photos de satellite, sans nuages, posée sous mes points : de jour (2004) ou de nuit (2016).
- **Où :** `satellite.py` (`FONDS`, `teinter`, `lire_les_niveaux`), `satellite.js` (`FONDS`, `couches`)
- **Piège :** On voit donc tes bateaux sur l'image satellite ?
- **Réponse :** Non. Un pixel fait environ 500 m et l'image a au moins dix ans : c'est un décor. De nuit, les lumières dorées sont des villes. Les navires viennent d'une autre image, celle du radar Sentinel-1.

### Tuile
Un petit carré d'une grande image, pour ne charger que le morceau de Terre qu'on regarde.
- **Où :** `satellite.py` (`place`, `tuiles`, `assembler`), `satellite.js` (`tileSize`, `bounds`)
- **Piège :** Pourquoi ne pas préparer toute la Terre au plus net ?
- **Réponse :** À chaque niveau de zoom, il y a quatre fois plus de tuiles. Je garde le niveau le plus net pour mes zones seulement : 581 images au lieu de plus de 16 000.

### Crédits d'une carte
Le nom de ceux qui ont fait les données, qu'il faut laisser visible ou facile à trouver.
- **Où :** `carte.js` (`replierLesCredits`), `sources.js` (`NASA`)
- **Piège :** Tu as enlevé la boîte des crédits sur iPhone. Tu respectes encore les licences ?
- **Réponse :** Oui. Elle ne s'ouvre plus toute seule, mais le bouton « i » la montre, et les sources sont écrites dans « Tout voir » et dans « Sources et limites ».

## Câbles

### Câble télécom et câble électrique
Le premier transporte des données par la lumière, le second transporte du courant.
- **Où :** `cables_nettoyer.py` (`classer_emodnet`, `classer_osm`)
- **Piège :** Que fais-tu quand la source ne dit pas le type ?
- **Réponse :** On écrit « type inconnu ». On ne devine pas.

### Doublon probable
Un câble qui longe à moins de 2 km un câble déjà connu, sur au moins 70 % de ses points.
- **Où :** `cables_nettoyer.py` (`DISTANCE_DOUBLON_KM`, `PART_DOUBLON`, `repartir_points`)
- **Piège :** Deux vrais câbles voisins peuvent-ils être pris pour un seul ?
- **Réponse :** Oui. C'est pour ça qu'on écrit « probable », qu'on les cache sans les supprimer, et qu'une case permet de les afficher.

### Eaux masquées
Une zone où l'on n'affiche aucun câble, par choix, avec la raison écrite sur la carte.
- **Où :** `europe_moyen_orient.toml` (`eaux_masquees`), `cables_nettoyer.py` (`decouper`)
- **Piège :** Pourquoi cacher des câbles qu'une autre source publique montre encore ?
- **Réponse :** Les autorités néerlandaises ont retiré ces tracés pour protéger les câbles. Les remontrer irait contre cette protection. Le trou est signalé, pas caché.

## Navires

Le 24 novembre 2026, Global Fishing Watch a détecté 7 109 navires dans la zone, dont 2 209 sans AIS associé.
Le satellite n'a pas regardé 75 % de la mer ce jour-là.

### Radar SAR et Sentinel-1
Un satellite envoie des ondes radio et écoute leur écho, ce qui marche la nuit et à travers les nuages.
- **Où :** `navires_nettoyer.py` (`DETECTIONS`)
- **Piège :** Ton satellite voit donc tous les bateaux ?
- **Réponse :** Non. Il ne passe pas partout chaque jour, rate la plupart des bateaux de moins de 15 m, et une mer agitée peut les cacher.

### AIS
Un navire annonce sa position par radio, comme l'ADS-B pour les avions.
- **Où :** `navires_nettoyer.py` (`classer`, `SANS_AIS`)
- **Piège :** Un navire sans AIS est-il en faute ?
- **Réponse :** On ne peut pas le dire. Beaucoup de petits bateaux n'y sont pas obligés, le signal peut ne pas être reçu, et l'association peut se tromper. On n'écrit jamais « illégal ».

### Association AIS
On cherche si un signal AIS correspond au point vu par le radar, au même endroit et au même moment.
- **Où :** `navires_nettoyer.py` (`classer`, `garder_detections`)
- **Piège :** Qui a fait cette association, toi ?
- **Réponse :** Pour les points bleus, c'est Global Fishing Watch. Pour les points verts, c'est moi, dans `radar_associer.py`, et seulement là où l'AIS est fiable.

### Navire sans AIS associé
Le radar a vu un point, mais aucun signal AIS n'y correspond avec assez de certitude.
- **Où :** `navires_nettoyer.py` (`sans_ais`, `SANS_AIS`), `carte.js` (`navires-sans`)
- **Piège :** 31 % des navires détectés n'ont pas d'AIS associé. Donc un navire sur trois se cache ?
- **Réponse :** Non. Ils sont surtout petits : 25 m de long en médiane, contre 102 m pour les autres. Beaucoup n'ont pas l'obligation d'émettre, et certains points peuvent être de fausses détections.

### Score de présence
Un nombre entre 0 et 1 qui dit à quel point le modèle pense que le point est un navire.
- **Où :** `navires_nettoyer.py` (`PRESENCE_MIN`)
- **Piège :** Avec un seuil de 0,7, tu as donc 30 % d'erreurs ?
- **Réponse :** Non. Un score n'est pas forcément une vraie probabilité. Pour connaître le taux d'erreur, il faut comparer à des navires déjà connus.

### Empreinte du satellite
Le contour de ce que le satellite a vraiment regardé ce jour-là.
- **Où :** `navires_nettoyer.py` (`garder_passages`), `carte_exporter.py` (`mer_non_regardee`)
- **Piège :** Pourquoi ne pas montrer seulement les navires ?
- **Réponse :** Sans l'empreinte, on confond « aucun navire » et « personne n'a regardé ».

### WKT
Une façon d'écrire une forme en texte, par exemple `POLYGON ((0 0, 1 0, 1 1, 0 0))`.
- **Où :** `navires_nettoyer.py` (`from_wkt`, `COLONNES_PASSAGES`)
- **Piège :** Que fais-tu d'un contour mal dessiné, qui se croise lui-même ?
- **Réponse :** `make_valid` le répare avant tout calcul. Sinon les surfaces seraient fausses.

### MarineCadastre (AIS américain)
Le site public de la NOAA, qui publie l'AIS reçu par les garde-côtes américains, un fichier par jour pour tout le pays.
- **Où :** `amerique.py` (`AIS`, `COLONNES_AMERICAINES`, `comme_au_danemark`)
- **Piège :** Un point radar sans AIS dans ce fichier est donc « non identifié » ?
- **Réponse :** Non. Les garde-côtes en retirent certains navires militaires et de police, et San Diego a une grande base navale. Je compte ces points, mais je ne les montre pas.

### MMSI
Le numéro à neuf chiffres qui identifie l'émetteur AIS d'un navire.
- **Où :** `navires_nettoyer.py` (`COLONNES_DETECTIONS`, qui ne le contient pas)
- **Piège :** Comment es-tu sûr qu'il ne fuit pas dans ta carte ?
- **Réponse :** Pour Global Fishing Watch, la colonne n'est pas lue. Pour l'AIS danois, le numéro sert seulement en mémoire, à relier les messages d'un même navire, et il n'est jamais écrit. Des tests vérifient les deux.

## Ma détection radar

Une image du 24 novembre 2026 à 16 h 52 UTC, sur les détroits danois : 19 467 km² de mer, 797 points brillants.
L'AIS annonçait 98 navires et j'en ai vu 96. Il reste 6 points non identifiés.

### Image GRD
Une image radar déjà mise à plat, où chaque pixel de 10 m donne la force de l'écho reçu.
- **Où :** `radar_telecharger.py` (`telecharger`, `POLARISATIONS`)
- **Piège :** Un pixel fait 10 m, donc tu vois un bateau de 10 m ?
- **Réponse :** Pas forcément. Le radar sépare mal deux objets à moins de 20 m l'un de l'autre, et un petit bateau en bois ou en plastique renvoie peu d'écho.

### Polarisation VV et VH
Le radar envoie une onde verticale et écoute son retour vertical (VV) et horizontal (VH), ce qui donne deux images.
- **Où :** `radar_detecter.py` (`combiner`)
- **Piège :** Pourquoi ne pas garder seulement la plus belle des deux ?
- **Réponse :** Un vrai navire brille dans les deux, alors que le grain de la mer est différent dans chacune. Les additionner fait ressortir le navire.

### CFAR
Une méthode qui compare chaque pixel à la mer qui l'entoure, au lieu d'utiliser la même limite partout.
- **Où :** `radar_detecter.py` (`ecart_a_la_mer`, `RAYON_MER`, `RAYON_GARDE`)
- **Piège :** Pourquoi laisses-tu un trou de 200 m autour du pixel ?
- **Réponse :** Sinon un long navire serait compté dans sa propre mer. Elle paraîtrait plus brillante, et le navire passerait inaperçu.

### Grain de l'image (chatoiement)
Des points clairs et sombres au hasard, présents sur toute image radar même quand la mer est vide.
- **Où :** `test_radar.py` (`fausse_mer`)
- **Piège :** Il suffirait de flouter l'image pour l'enlever ?
- **Réponse :** Le grain baisserait, mais les petits navires s'effaceraient aussi. Je compare plutôt chaque pixel à la mer autour.

### Seuil de détection
La limite à partir de laquelle un pixel est assez brillant pour être retenu.
- **Où :** `radar_detecter.py` (`SEUIL`), `radar_associer.py` (`essayer_les_seuils`)
- **Piège :** Pourquoi 7, et pas 20 pour avoir moins de fausses alertes ?
- **Réponse :** À 20, il reste 210 points sans AIS au lieu de 701, mais je rate 9 navires au lieu de 2. Je préfère garder un seuil bas, puis trier les points avec des règles que je peux expliquer.

### Points de contrôle (GCP)
Des pixels dont on connaît la longitude et la latitude, qui servent à placer tous les autres.
- **Où :** `radar_geometrie.py` (`lire_geometrie`, `GCPTransformer`)
- **Piège :** Comment sais-tu que ta carte n'est pas décalée ?
- **Réponse :** J'ai mesuré l'écart avec les navires de l'AIS : 24,5 m en médiane, soit 2 ou 3 pixels.

### Effet Doppler
Le mouvement d'un objet change un peu la fréquence de l'écho, et le radar le dessine alors à côté de sa vraie place.
- **Où :** `radar_geometrie.py` (`decalage_lignes`)
- **Piège :** De combien, au maximum, pour tes navires ?
- **Réponse :** 958 m. Avec la correction, 78 navires en mouvement sur 82 sont à moins de 150 m du point radar. Sans elle, il n'y en a que 37.

### Camions sur l'eau
Un camion qui roule sur un pont est dessiné dans la mer, à un ou deux kilomètres, à cause de l'effet Doppler.
- **Où :** `radar_trier.py` (`vitesses_possibles`, `lire_voies`)
- **Piège :** Comment prouves-tu que ce sont des camions, et pas des navires ?
- **Réponse :** Ces zones couvrent 2 % de la mer mais contiennent 18 % des points sans AIS, et 34 de ces 58 points donnent une vitesse entre 60 et 100 km/h, celle des camions. Je ne peux pas le prouver pour chaque point, donc un vrai navire peut être écarté par erreur.

### Géoïde (hauteur de la mer)
La vraie surface de la mer n'est pas à l'altitude zéro du GPS : au Danemark, elle est environ 37 m plus haut.
- **Où :** `danemark.toml` (`hauteur_mer_m`), `radar_geometrie.py` (`decalage_colonnes`)
- **Piège :** 37 m de hauteur, qu'est-ce que ça change sur une carte vue de dessus ?
- **Réponse :** Le radar regarde de côté. Une mer plus haute renvoie l'écho plus tôt, et toute l'image glisse de 38 à 64 m vers le satellite.

### Écho fantôme (ambiguïté)
Une copie très pâle d'un objet très brillant, dessinée à environ 5 km de lui.
- **Où :** `radar_trier.py` (`est_un_fantome`), `radar_geometrie.py` (`distance_fantome`)
- **Piège :** Tu pourrais jeter un vrai navire qui se trouve là par hasard ?
- **Réponse :** Oui. Sur environ 90 points écartés ainsi pendant l'essai, 25 seraient tombés là par hasard. Par contre, aucun navire confirmé par l'AIS n'était touché.

### Reflet en croix (lobes secondaires)
Un objet énorme, comme un pont ou un grand navire, dessine autour de lui une croix de points brillants.
- **Où :** `radar_trier.py` (`est_un_reflet`, `REFLET_PIXELS`)
- **Piège :** Pourquoi une croix et pas un rond ?
- **Réponse :** L'image est calculée dans deux directions, celle du satellite et celle de son regard. Les défauts suivent ces deux directions.

### Comparaison avec le passé
On regarde le même endroit 12 et 24 jours plus tôt, car un navire s'en va alors qu'un rocher reste.
- **Où :** `radar_trier.py` (`raison_d_ecarter`, `DEJA_LA`), `radar_telecharger.py` (`telecharger_carres`)
- **Piège :** Et un navire resté ancré trois semaines ?
- **Réponse :** S'il n'a pas d'AIS, il est écarté à tort. C'est une limite connue de cette règle.

### Trait de côte
La ligne entre la terre et la mer, qui évite de chercher des navires dans une ville.
- **Où :** `cotes.py` (`separer`, `DISTANCE_COTE_M`)
- **Piège :** Pourquoi ignorer les 200 premiers mètres de mer ?
- **Réponse :** Les quais, les jetées et les bateaux amarrés y brillent partout. Je préfère ne rien dire là où je me tromperais souvent.

### Interpolation
On calcule la position d'un navire entre deux messages, en supposant qu'il avance tout droit à vitesse constante.
- **Où :** `ais_nettoyer.py` (`position`, `ECART_MAX_S`)
- **Piège :** Et si le dernier message date d'une heure ?
- **Réponse :** Au-delà de 10 minutes sans message, je refuse de deviner. Le navire n'est pas compté.

### AIS fiable
Une case de mer où les navires qui avancent sont bien suivis, sans longs trous dans leurs messages.
- **Où :** `ais_nettoyer.py` (`carte_de_fiabilite`, `PART_SUIVIE_MIN`)
- **Piège :** Pourquoi cette vérification avant de dire « non identifié » ?
- **Réponse :** « Aucun AIS » peut seulement vouloir dire « mal écouté ». Sur 324 cases, 232 sont fiables, et je ne montre aucun « non identifié » ailleurs.

### Association hongroise
Une méthode qui forme tous les couples point-navire en même temps, avec la plus petite distance totale.
- **Où :** `radar_associer.py` (`associer`, `linear_sum_assignment`)
- **Piège :** Pourquoi ne pas prendre simplement le navire le plus proche de chaque point ?
- **Réponse :** Deux points pourraient alors choisir le même navire. Ici, un navire ne sert qu'une seule fois.

### Témoin
Une expérience où l'on sait que la réponse est fausse, pour mesurer ce que donne le hasard.
- **Où :** `radar_associer.py` (`hasard`, `decales`)
- **Piège :** Tes 96 couples pourraient-ils être des coïncidences ?
- **Réponse :** J'ai déplacé tous les navires de 2 km et recommencé : un seul couple s'est formé. Le hasard n'explique donc presque rien.

### Navire raté et fausse alerte
Un navire présent que le radar n'a pas vu, et un point signalé alors qu'il n'y a pas de navire.
- **Où :** `radar_associer.py` (`rates_par_taille`)
- **Piège :** Tu rates 2 % des navires, donc ton programme voit 98 % des bateaux ?
- **Réponse :** Non. C'est 2 ratés sur 98 navires **qui ont un AIS**, et ils sont souvent grands. Sur la dernière image neuve, c'est 4 sur 114. Pour les petits bateaux sans AIS, personne n'a la réponse, donc je ne peux pas mesurer.

### Non identifié
Un point brillant que ni l'AIS, ni un objet connu, ni un défaut de l'image n'explique.
- **Où :** `radar_trier.py` (`RAISONS`), `radar_associer.py` (`a_montrer`)
- **Piège :** Un gros point brillant sans AIS, c'est donc un navire qui se cache ?
- **Réponse :** Rien ne le prouve. En Baltique, j'ai étudié à la main les 4 points les plus brillants : deux cargos dont l'AIS donnait une mauvaise position, et deux objets derrière un remorqueur. Dans le Kattegat, le plus brillant était un cargo au bord de l'image. Aucun ne se cachait.

### Surapprentissage
Des règles si bien réglées sur un exemple qu'elles marchent mal sur les autres.
- **Où :** `radar_trier.py` (`SEUIL_SUR`, `CONTRASTE_MIN`)
- **Piège :** Tu as réglé tes règles sur l'image qui te sert à les noter ?
- **Réponse :** Oui, pour la première image. C'est pourquoi je les ai essayées sur une deuxième sans rien changer. Chaque image neuve m'a montré un défaut. Je le corrige, puis je vérifie sur une autre image neuve : j'en suis à la quatrième.

### Image de vérification
Une image que l'on n'a jamais utilisée pour régler le programme, et qui sert seulement à le noter.
- **Où :** `baltique.toml` et `kattegat_nord.toml` (`attendu`), `test_radar.py` (`VERIFICATION_3`)
- **Piège :** Qui me dit que tu n'as pas choisi tes objectifs après avoir vu les résultats ?
- **Réponse :** Ils sont écrits dans le fichier de la zone avec leur date, et je les ai notés avant de télécharger l'image. Mais rien ne le prouve à quelqu'un d'autre : pour ça, il aurait fallu les publier avant, par exemple dans Git.

### Juger le tri sur des navires connus
On fait comme si les navires confirmés n'avaient pas d'AIS, et on regarde si le tri les aurait gardés.
- **Où :** `radar_associer.py` (`juger_le_tri`)
- **Piège :** Ton radar voit 95 % des navires, donc tu trouverais 95 % des navires sans AIS ?
- **Réponse :** Non, car le tri peut en jeter après coup. Cette mesure m'a montré qu'il jetait 58 grands navires sur 109. Après correction, c'est 3 sur 109, et 4 sur 80 sur une image neuve.

### Étalement d'un point brillant
Un objet très brillant bave sur l'image radar, donc il y paraît plus grand qu'il n'est.
- **Où :** `radar_detecter.py` (`mesurer_forme`), `radar_trier.py` (`PALE`, `LONGUEUR_MAX_PALE_M`)
- **Piège :** Tu peux donc donner la taille d'un navire à partir du radar ?
- **Réponse :** Pas avec cette méthode. Pour les navires de 60 m et plus, la longueur mesurée est 2 à 3 fois trop grande en médiane. La longueur affichée sur la carte vient de l'AIS, jamais du radar.

### Position AIS figée
Un navire continue d'émettre, mais il répète la même position alors qu'il avance.
- **Où :** `ais_nettoyer.py` (`vraies_positions`, `duree_figee`), `radar_associer.py` (`pres_d_un_navire_fige`)
- **Piège :** Un cargo de 245 m à la position figée, c'est la preuve d'un brouillage GPS ?
- **Réponse :** Non. Les navires proches avaient une position normale au même moment, donc une panne de son appareil est au moins aussi probable. Je sais seulement que sa position était fausse : sa route prolongée tombe à 164 m du point radar.

### Position répétée ou navire arrêté
À l'ancre, répéter la même position est normal ; en route, cela veut dire que la position est vieille.
- **Où :** `ais_nettoyer.py` (`vraies_positions`, `AVANCE_NOEUDS`, `juger_les_repetitions`)
- **Piège :** Comment ton programme fait-il la différence, sans regarder le radar ?
- **Réponse :** Il regarde si le navire avançait avant et après. Puis je contrôle avec une autre donnée, la vitesse que le navire annonce : sur une journée jamais utilisée, elle confirme 88 % des longues répétitions. Dans 9 % des cas, le navire se dit arrêté, donc la règle se trompe sans doute.

### Incertitude de position
La distance dont je peux me tromper sur la place d'un navire quand il me manque ses vraies positions.
- **Où :** `ais_nettoyer.py` (`ERREUR_M_PAR_MINUTE`, `FIGE_MIN_S`)
- **Piège :** D'où sortent tes 60 mètres par minute, tu les as inventés ?
- **Réponse :** Non, je les ai mesurés. J'ai caché de vraies positions sur environ 20 000 trajets, puis comparé ma ligne droite à la réalité : pour un trou de 10 à 20 minutes, l'erreur reste sous cette limite environ 19 fois sur 20.

### Effet de bord
Une erreur qui n'arrive qu'à la limite de l'image, là où il manque une partie des informations.
- **Où :** `ais_nettoyer.py` (`navires_a_l_heure_de_l_image`), `test_ais.py` (`test_c_est_la_place_dans_l_image_qui_compte_au_bord`)
- **Piège :** Comment un navire hors de l'image peut-il apparaître dedans ?
- **Réponse :** L'effet Doppler décale l'image d'un navire qui bouge, parfois de plusieurs centaines de mètres. Un cargo de 134 m était ainsi « non identifié » à tort. Je teste maintenant sa place dans l'image, pas sa place réelle.

### Remorquage
Un remorqueur tire une barge ou un autre objet au bout d'un câble de plusieurs centaines de mètres.
- **Où :** `radar_trier.py` (`RAISONS`) : cette explication n'y est pas encore
- **Piège :** Comment sais-tu que l'objet est tiré et ne suit pas simplement le remorqueur ?
- **Réponse :** Je n'en suis pas certain. Il est à 350 m, dans l'axe exact de sa route, et l'AIS déclare le navire comme remorqueur. C'est l'explication la plus simple, mais une seule image ne montre pas le câble.

## Intelligence artificielle

### Réseau de neurones
C'est un calcul avec des centaines de milliers de réglages, trouvés en regardant des exemples et non écrits par moi.
- **Où :** `ia_modele.py` (`Reseau`, `bloc`)
- **Piège :** Ton réseau « comprend »-il ce qu'est un navire ?
- **Réponse :** Non. Il a appris quelles formes brillantes ont reçu l'étiquette « navire ». Devant une mer très différente de ses exemples, il peut se tromper avec une note très haute.

### U-Net
C'est un réseau en forme de U : il réduit l'image pour voir large, puis il remonte pour placer le navire précisément.
- **Où :** `ia_modele.py` (`niveau4`, `remonte2`, `forward`)
- **Piège :** Pourquoi ne pas garder l'image en grand du début à la fin ?
- **Réponse :** Un filtre ne voit que 3 pixels sur 3. Après trois réductions, le même filtre couvre une zone 8 fois plus large, pour presque le même calcul. La remontée récupère les détails perdus.

### Entraînement
Le réseau regarde 32 petits carrés d'image, compare sa réponse à la bonne, corrige un peu ses réglages, puis recommence des milliers de fois.
- **Où :** `ia_entrainer.py` (`entrainer`, `Exemples`)
- **Piège :** Plus on entraîne, meilleur c'est ?
- **Réponse :** Non. À force, le réseau peut apprendre ses exemples par cœur et rater les nouveaux. C'est le surapprentissage. Seul un examen sur des images jamais vues permet de le savoir.

### Étiquette
C'est la bonne réponse donnée avec un exemple : ici un navire, là une éolienne.
- **Où :** `ia_xview3.py` (`lire_etiquettes`, `genre`), `ia_danemark.py` (`bonne_reponse`)
- **Piège :** Tes étiquettes sont-elles toujours vraies ?
- **Réponse :** Non. Sur mes images, elles viennent de l'AIS : un petit bateau sans AIS n'a pas d'étiquette, donc le trouver compte comme une fausse alerte. Les cas douteux sont marqués « incertain » et ne comptent pas.

### xView3-SAR
C'est une collection publique d'environ 1 000 images radar où les navires et les plateformes sont déjà étiquetés.
- **Où :** `ia_xview3.py` (`COLONNES`, `executer`), `ia.toml` (`xview3`)
- **Piège :** Comment l'utiliser sur un MacBook, alors que les images pèsent plus de 1 000 Go ?
- **Réponse :** Je ne prends que les étiquettes. Les images sont des images Sentinel-1 ordinaires : je lis à distance 746 morceaux de 10 km, soit environ 1,4 Go.

### Contrôle des étiquettes
Avant d'entraîner, je vérifie que chaque étiquette tombe sur un point brillant, et pas dans l'eau à côté.
- **Où :** `ia_xview3.py` (`decalage_des_etiquettes`, `redresser`)
- **Piège :** Est-ce que ça a vraiment servi ?
- **Réponse :** Oui. Les lignes de ces fichiers sont comptées de bas en haut. Au premier essai, l'éclat était le même sur les étiquettes et à côté : le programme s'est arrêté. Une fois les lignes retournées, l'éclat est de 9,8 contre 1,5.

### Exemple piège
C'est un point très brillant qui n'est pas un navire, montré exprès au réseau.
- **Où :** `ia_entrainer.py` (`trouver_les_pieges`, `PART_PIEGES`)
- **Piège :** Pourquoi ne pas tirer tous les exemples au hasard ?
- **Réponse :** La mer est presque toujours vide. Au hasard, le réseau verrait surtout de l'eau facile et n'apprendrait pas à refuser une éolienne ou un reflet.

### Focal loss
C'est la formule qui mesure l'erreur du réseau, en donnant peu de poids aux points faciles.
- **Où :** `ia_modele.py` (`erreur`)
- **Piège :** Que ferait le réseau avec une formule ordinaire ?
- **Réponse :** Il y a des milliers de points de mer pour un navire. Répondre « jamais de navire » serait juste presque partout, et le réseau pourrait s'arrêter là.

### Note F1
C'est une note entre 0 et 1, qui baisse quand on rate des navires et aussi quand on donne de fausses alertes.
- **Où :** `ia_comparer.py` (`note`, `choisir_le_seuil`)
- **Piège :** Pourquoi ne pas donner simplement le pourcentage de bonnes réponses ?
- **Réponse :** Presque toute l'image est de la mer vide : un détecteur qui ne trouve rien aurait plus de 99 % de bonnes réponses. La note F1 ne compte pas la mer vide.

### Entraînement, réglage, examen
Les images sont séparées en trois groupes : un pour apprendre, un pour choisir le seuil, un pour noter une seule fois.
- **Où :** `ia.toml` (`reglage`, `examen`), `ia_morceaux.py` (`PARTS`)
- **Piège :** Pourquoi un groupe rien que pour le seuil ?
- **Réponse :** Choisir le seuil sur l'examen, c'est choisir la réponse après avoir vu la correction. Le CFAR a le même droit : son seuil est réglé sur les mêmes images que celui de l'IA.

### Comparaison juste
Les deux détecteurs ont les mêmes images, le même arbitre et le même droit de régler leur seuil.
- **Où :** `ia_comparer.py` (`regler`, `arbitrer`, `verdict`)
- **Piège :** L'IA a 0,853 et le CFAR 0,732 : elle bat donc ta V3 ?
- **Réponse :** Je ne peux pas le dire. Elle bat le CFAR seul, en mer du Nord. Ma V3 ajoute un tri qui retire des fausses alertes, et ce tri n'a pas pu jouer sur ces images.

### Fuite de données
C'est quand une information de l'examen se glisse dans l'entraînement, ce qui rend la note trop belle.
- **Où :** `ia_xview3.py` (`loin_de`), `ia.toml` (`ecart_examen_m`)
- **Piège :** Deux images de dates différentes, ce sont bien deux exemples séparés ?
- **Réponse :** Pas si elles montrent le même endroit : les éoliennes n'ont pas bougé. Le milieu d'un morceau d'entraînement xView3 est toujours à plus de 15 km du milieu d'un morceau d'examen ou de réglage, donc ils ne se touchent jamais.

### Tirage au sort répété (bootstrap)
On retire l'examen au sort 1 000 fois parmi ses morceaux, pour voir si le gagnant reste le même.
- **Où :** `ia_comparer.py` (`tirer_au_sort`, `TIRAGES`)
- **Piège :** Pourquoi tirer des images entières avec xView3, et pas des morceaux ?
- **Réponse :** Les morceaux d'une même image ont la même mer et le même vent. Les compter comme des preuves séparées donnerait une fausse impression de certitude.

### Puce graphique (MPS)
C'est la partie du Mac qui fait beaucoup de petits calculs en même temps, et PyTorch s'en sert pour entraîner le réseau.
- **Où :** `ia_modele.py` (`appareil`)
- **Piège :** Auras-tu exactement le même réseau sur le Mac mini ?
- **Réponse :** Pas au dernier chiffre près. L'ordre des calculs change les arrondis, même avec le même tirage au sort. C'est pour ça que je garde l'empreinte du réseau à côté de son résultat.

### Licence CC BY-NC-SA
On peut utiliser les données sans but commercial, en citant les auteurs, et en partageant ce qu'on en tire sous la même licence.
- **Où :** `ia_xview3.py` (`BRUT`, `JEU`)
- **Piège :** Pourrais-tu vendre un réseau entraîné sur xView3 ?
- **Réponse :** Je ne le ferais pas. Les étiquettes interdisent l'usage commercial, et le réseau en est tiré. Je garde donc tout non commercial, et je cite les auteurs.

## Enquêtes

Le moteur de ré-identification, réglé sur le 24 novembre 2026, vérifié sur le 20 et le 29 : 702 essais, 341 navires.

### Ré-identification
Retrouver, parmi les points d'une image radar, un navire dont le signal AIS s'est interrompu.
- **Où :** `enquete_lancer.py` (`enqueter`, `conclure`)
- **Piège :** Donc tu identifies le navire ?
- **Réponse :** Non, je ne connais ni son nom ni son numéro. Je dis seulement : « ce point est probablement le même navire que celui qui émettait il y a 2 h 33 ». C'est une probabilité, pas une preuve.

### Signal interrompu
Un navire en route dont on ne reçoit plus l'AIS depuis au moins 10 minutes.
- **Où :** `enquete_lancer.py` (`silencieux`, `SILENCE_MIN_S`)
- **Piège :** Un navire qui coupe son AIS cache quelque chose, non ?
- **Réponse :** Presque jamais. Le plus souvent, il est trop loin des antennes. J'écris donc « interrompu », jamais « coupé » ni « suspect ».

### Trace
La suite des positions d'un navire dans la journée, une par minute.
- **Où :** `traces.py` (`Traces`, `sans_les_particuliers`)
- **Piège :** Tu gardes donc l'historique de chaque bateau ?
- **Réponse :** Seulement des navires de travail de 15 m ou plus, sans nom ni numéro. Chacun reçoit un numéro au hasard, différent chaque jour : on ne peut pas relier deux journées.

### Filtre particulaire
Une méthode qui imagine des centaines de trajets possibles et ne garde que ceux qui restent plausibles.
- **Où :** `enquete_simuler.py` (`simuler`, `avancer`)
- **Piège :** Pourquoi 500 trajets plutôt qu'un seul, le plus probable ?
- **Réponse :** Un seul trajet ne dit pas à quel point je suis sûr. Avec 500, si le nuage est serré, je suis sûr. S'il est étalé, je ne le suis pas.

### Particule (bateau imaginaire)
Un des 500 trajets possibles d'un même navire.
- **Où :** `enquete_simuler.py` (`PARTICULES`), `enquete.js` (`positions`)
- **Piège :** Ces points jaunes, ce sont des bateaux détectés ?
- **Réponse :** Non, aucun n'a été observé. Chacun copie, toutes les 10 minutes, ce qu'un vrai navire a fait au même endroit, au même cap et à la même vitesse, un autre jour.

### Plus proches voisins
Pour deviner la suite, chercher dans le passé les situations les plus ressemblantes.
- **Où :** `enquete_simuler.py` (`ressemblance`, `VOISINS`)
- **Piège :** Et si le navire se copie lui-même ?
- **Réponse :** C'est interdit : les exemples ne viennent jamais du jour de l'enquête, ni de la veille, ni du lendemain. Un test le vérifie.

### Rééchantillonnage
Remplacer un bateau imaginaire impossible par la copie d'un bateau encore possible.
- **Où :** `enquete_simuler.py` (`remplacer_les_echoues`)
- **Piège :** Pourquoi ne pas simplement l'effacer ?
- **Réponse :** Il en resterait de moins en moins, et le nuage deviendrait trop pauvre. En copiant un survivant, j'en garde toujours 500.

### Densité (flou)
Transformer un nuage de points en une surface douce, qui dit où il y en a beaucoup.
- **Où :** `enquete_comparer.py` (`densite`, `flou_km`)
- **Piège :** Pourquoi flouter tes propres résultats ?
- **Réponse :** Aucun bateau imaginaire ne tombe pile sur le vrai. Chacun compte donc pour une petite tache, plus large quand le silence dure. La largeur a été réglée sur le 24 novembre.

### Part de surprise
La petite place laissée à un trajet qu'aucun exemple n'avait prévu.
- **Où :** `enquete_comparer.py` (`surprise`, `vitesse_surprise_kmh`)
- **Piège :** Si tes exemples sont bons, pourquoi en as-tu besoin ?
- **Réponse :** Parce qu'un navire peut faire demi-tour ou ralentir sans prévenir. Sans elle, le moteur dirait « impossible » à une chose seulement rare, et il serait trop sûr de lui.

### Probabilité et « aucun d'eux »
Un nombre entre 0 et 100 % donné à chaque point, et aussi à l'idée que le navire n'est aucun de ces points.
- **Où :** `enquete_scene.py` (`comparer`), `enquete_comparer.py` (`partager`)
- **Piège :** Pourquoi ne pas choisir simplement le point le plus proche ?
- **Réponse :** Parce que le navire est souvent sorti de l'image. Sans « aucun d'eux », j'accuserais toujours quelqu'un. Quand je retire le vrai point, le moteur en accuse un autre 6 fois sur 213.

### Partage entre navires
Quand deux navires veulent le même point, régler toutes les probabilités ensemble, car un point est un seul navire.
- **Où :** `enquete_comparer.py` (`partager`)
- **Piège :** Comment fais-tu sans essayer toutes les combinaisons ?
- **Réponse :** Navires et points échangent des messages : « je te veux à 70 % », « un autre me veut déjà ». Après quelques tours, les nombres ne bougent plus. Les ingénieurs appellent ça la propagation de croyance.

### Méthode de référence
Une méthode très simple, ici la ligne droite, qui sert à savoir si la méthode compliquée vaut la peine.
- **Où :** `enquete_comparer.py` (`ligne_droite`), `enquete_valider.py` (`LIMITE_LIGNE_DROITE_KM`)
- **Piège :** As-tu choisi une référence facile à battre ?
- **Réponse :** Non, je lui ai donné ses meilleurs réglages, cherchés sur la même journée que ceux du moteur. Résultat : 438 bonnes réponses sur 702 pour elle, 555 pour le moteur.

### Validation par masquage
Cacher exprès une information connue, demander au programme de la deviner, puis comparer.
- **Où :** `enquete_valider.py` (`preparer`, `DUREES_H`)
- **Piège :** Tes navires cachés ressemblent-ils à de vrais disparus ?
- **Réponse :** Pas tout à fait, et c'est ma plus grande limite. Ils sont près des antennes, et aucun n'essaie de se cacher. Sur de vrais cas, le moteur est sans doute moins bon.

### Calibration
Vérifier que les probabilités disent vrai : parmi les réponses « à 80 % », environ 8 sur 10 doivent être justes.
- **Où :** `enquete_valider.py` (`mesurer`, `TRANCHES`)
- **Piège :** Un programme peut-il être bien calibré et inutile ?
- **Réponse :** Oui, s'il répond toujours « 50 % ». Il faut donc regarder les deux. Ici, il a raison 555 fois sur 702, et quand il annonce 80 % en moyenne, il a raison 99 fois sur 124.

### Plafond de certitude
Le plus grand pourcentage que la page accepte d'afficher : au-delà, elle écrit seulement « plus de 90 % ».
- **Où :** `enquete.js` (`PLAFOND`, `pourcent`)
- **Piège :** Au-dessus de 99 %, ton moteur a eu raison 184 fois sur 184. Pourquoi ne pas écrire « plus de 99 % » ?
- **Réponse :** 184 essais sans erreur ne prouvent pas 99 % : la vraie réussite pourrait être de 98 %. Et pour « aucun de mes points », les essais ne garantissent que 90 %. J'affiche ce que je peux prouver.

### Test hors du domaine
Essayer un programme dans un endroit qui ne ressemble pas à celui où il a été réglé, sans rien changer.
- **Où :** `amerique.py` (`s_installer`, `tester`), `los_angeles.toml` (`attendu`)
- **Piège :** Pourquoi ne pas l'avoir réglé un peu pour Los Angeles ?
- **Réponse :** Parce que je veux savoir s'il marche ailleurs, pas s'il peut apprendre Los Angeles. Seuls changent le cadre de la carte et la lecture du fichier AIS. Un test vérifie que les réglages sont ceux d'origine.

### Marge d'erreur (rééchantillonnage)
Refaire le calcul des milliers de fois avec des navires tirés au sort, pour voir de combien le résultat bouge.
- **Où :** `amerique_doute.py` (`doute`, `TIRAGES`)
- **Piège :** Pourquoi tirer des navires au sort, et pas des essais ?
- **Réponse :** Le même navire sert jusqu'à trois fois : à 1, 3 et 6 heures. Ces essais se ressemblent. Les tirer séparément me ferait croire que j'ai plus de preuves que je n'en ai.

### Journée de réglage et journée de vérification
On règle le programme sur une journée, puis on le juge sur d'autres, jamais utilisées pour le régler.
- **Où :** `enquete_comparer.py` (`Reglages`), `enquete.toml` (`attendu`, `premier_passage`)
- **Piège :** As-tu regardé les images de vérification une seule fois ?
- **Réponse :** Non, deux fois, et je le dis. Entre les deux, j'ai corrigé un oubli découvert sur le 24 novembre, sans rien régler sur les images de vérification. Les deux passages donnent 555 sur 702.

## Positions vérifiées

Le moteur 2 cherche les navires annoncés mais absents du radar. Réglé sur le 24 novembre 2026, vérifié sur le 20 et le 29.

### Position vérifiée
Une position annoncée par l'AIS que l'on compare à l'image radar prise à la même minute.
- **Où :** `positions_relever.py` (`relever`), `positions_juger.py` (`juger`)
- **Piège :** Un navire absent du radar triche donc ?
- **Réponse :** Je ne peux pas le dire. Sa position peut être fausse, son GPS brouillé, ou son message mal rempli. J'écris « absent du radar », c'est-à-dire ce que je vois, et jamais une accusation.

### Écho attendu
La force de l'écho qu'un navire devrait avoir, d'après sa taille et l'état de la mer.
- **Où :** `positions_juger.py` (`Echos`, `attendu`)
- **Piège :** Pourquoi l'état de la mer change-t-il l'écho ?
- **Réponse :** Le vent fait des vagues, et les vagues brillent au radar. Je mesure de combien le navire dépasse la mer : plus la mer brille, moins il dépasse.

### Régression linéaire
Trouver la droite qui passe au plus près d'un nuage de mesures.
- **Où :** `positions_juger.py` (`apprendre`)
- **Piège :** Pourquoi des logarithmes ?
- **Réponse :** Parce qu'un navire deux fois plus long a un écho multiplié, pas augmenté d'une quantité fixe. Avec les logarithmes, multiplier devient ajouter, et une droite suffit.

### Part ratée
Sur 100 navires comme celui-ci, combien le radar en rate.
- **Où :** `positions_juger.py` (`part_ratee`, `VOISINS`, `SURPRISE_MAX`)
- **Piège :** Tes 80 grands navires ont tous été vus : pourquoi ne pas dire 0 % ?
- **Réponse :** Parce que 80 exemples ne prouvent pas que ça n'arrive jamais. J'ajoute toujours un raté imaginaire : au mieux, je dis 1 sur 81. Je n'écris « absent » que sous 2 sur 100.

### Erreur d'horloge
Un décalage entre l'heure du message AIS et l'heure vraie, qui place le navire au mauvais endroit de son trajet.
- **Où :** `positions_relever.py` (`HORLOGES_S`, `trajet`), `positions_juger.py` (`chercher_a_une_autre_heure`)
- **Piège :** Avec 10 minutes de marge, tu trouveras toujours un point pour l'excuser ?
- **Réponse :** Non. J'ai compté sur le 24 novembre : un trajet de 20 minutes croise un point sans AIS par hasard environ 1 fois sur 100. Et le point doit avoir une taille possible.

### Caché par un voisin
L'écho d'un autre navire couvre l'endroit annoncé, donc on ne peut pas voir s'il y en a un deuxième.
- **Où :** `positions_juger.py` (`REPONSES`)
- **Piège :** Un tricheur pourrait donc se cacher contre un gros navire ?
- **Réponse :** Oui, et c'est une vraie limite. Le moteur répondrait « caché par un voisin », sans l'accuser ni le confirmer.

### Fausse accusation et fausse position ratée
Les deux erreurs possibles : dire « absent » d'un navire honnête, ou ne pas voir qu'une position est fausse.
- **Où :** `positions_valider.py` (`resumer`)
- **Piège :** Laquelle préfères-tu éviter ?
- **Réponse :** La fausse accusation. Dans le doute, le moteur ne conclut pas. Le prix : entre 15 et 20 m, il ne trouve que 2 fausses positions sur 50.

### Cas fabriqué
Une donnée vraie que l'on fausse exprès, pour savoir si le programme s'en aperçoit.
- **Où :** `positions_valider.py` (`deplacer`, `fausser_l_horloge`)
- **Piège :** Tu n'as trouvé aucun absent : comment sais-tu que ton moteur marche ?
- **Réponse :** C'est justement pour cela que je fabrique des cas. J'ai déplacé de vrais navires de plus de 5 km : il en a trouvé 976 sur 1 040, sans accuser un seul des 208 navires laissés tels quels.

## Dossiers

### Fusion
Rapprocher plusieurs sources pour voir ce qu'aucune ne montre seule.
- **Où :** `fusion_dossiers.py` (`ouvrir`, `croiser`)
- **Piège :** Deux sources qui disent la même chose, est-ce deux preuves ?
- **Réponse :** Pas toujours. Global Fishing Watch et moi regardons souvent la même image radar : si elle trompe l'un, elle peut tromper l'autre. Je ne donne donc aucun point pour ça.

### Dossier
Un groupe de navires proches, sans AIS associé, avec un score et la liste de ses preuves.
- **Où :** `fusion_score.py` (`dossiers`), `fusion_dossiers.py` (`groupes`)
- **Piège :** Pourquoi réunir deux navires voisins dans un seul dossier ?
- **Réponse :** Parce que c'est un seul lien. Si A est près de B, alors B est près de A : deux dossiers compteraient la même chose deux fois.

### Score de rareté
Un nombre qui dit à quel point une situation est rare : chaque point la rend deux fois plus rare.
- **Où :** `fusion_score.py` (`noter`, `part`)
- **Piège :** Un score de 15 prouve-t-il que le navire cachait quelque chose ?
- **Réponse :** Non. Il dit « rare ici », pas « coupable ». Mon score le plus haut est au large de l'Égypte, pas loin du canal de Suez : beaucoup de navires y passent ou y attendent.

### Logarithme en base 2
Le nombre de fois « pile » de suite qui est aussi rare que ce qu'on observe : 1 chance sur 8 donne 3.
- **Où :** `fusion_score.py` (`noter`)
- **Piège :** Pourquoi additionner les points, au lieu de multiplier les chances ?
- **Réponse :** C'est pareil : le logarithme change les multiplications en additions. Mais on peut suivre l'addition de tête, et voir quel indice pèse le plus.

### Indices indépendants
Deux indices sont indépendants quand l'un n'aide pas à deviner l'autre.
- **Où :** `fusion_score.py` (`dossiers`), `fusion_valider.py` (`melanger`)
- **Piège :** Tes indices sont-ils vraiment indépendants ?
- **Réponse :** Pas tout à fait. Par hasard, un score de 8 arrive à 1 navire sur 172, au lieu de 1 sur 256. C'est pour ça que je mesure le hasard, au lieu de croire la formule.

### Ajouter un de chaque sorte (règle de Laplace)
On fait comme si on avait vu un navire de plus de chaque sorte, pour ne jamais dire « impossible ».
- **Où :** `fusion_score.py` (`part`)
- **Piège :** Aucun navire sur 10 n'a de voisin sans AIS. La chance est-elle de zéro ?
- **Réponse :** Non, on en a juste vu trop peu. La règle donne 1 sur 12, et pas zéro, qui donnerait un score infini.

### Navires ordinaires
Les navires vus au même endroit les autres jours, qui disent ce qui est normal ici.
- **Où :** `fusion_score.py` (`regarder_autour`, `ordinaires_min`), `fusion_habitudes.py` (`lire`)
- **Piège :** Pourquoi ne pas compter aussi les navires du jour même ?
- **Réponse :** Parce qu'un événement ne doit pas servir à dire s'il est normal. Si 20 navires coupaient leur AIS ce jour-là, ils se rendraient ordinaires les uns les autres.

### Mélange au hasard (test de permutation)
On redistribue les étiquettes au hasard pour voir combien de liens apparaissent sans aucune vraie raison.
- **Où :** `fusion_valider.py` (`melanger`, `groupes_de_melange`, `TIRAGES`)
- **Piège :** Pourquoi ne mélanger qu'entre navires de même taille et de la même case ?
- **Réponse :** Parce que les petits bateaux et certaines mers ont plus de « sans AIS ». Sans ça, je prendrais une différence de taille ou de lieu pour un vrai lien.

### Part due au hasard
Sur 100 navires en dossier, combien le hasard seul en donnerait.
- **Où :** `fusion_valider.py` (`resumer`)
- **Piège :** Avec 86 % de hasard, à quoi sert ton outil ?
- **Réponse :** À trier : il passe de 1 974 navires sans AIS à 34 dossiers à regarder, avec leurs preuves. Et à ne pas se tromper : sans cette mesure, j'aurais cru avoir trouvé 34 affaires.

### Regarder beaucoup de navires
Quand on examine des milliers de navires, des choses très rares arrivent forcément.
- **Où :** `fusion_valider.py` (`essayer_un_jour`)
- **Piège :** Une chance sur 256, n'est-ce pas déjà une preuve ?
- **Réponse :** Non. Avec presque 7 000 navires dans la journée, une chose qui arrive 1 fois sur 256 arrive environ 27 fois.

### Navire caché
Un navire connu, près d'un câble, dont on fait comme si l'AIS s'était tu, pour voir si l'outil le remarquerait.
- **Où :** `fusion_valider.py` (`caches_trouves`)
- **Piège :** Tu en rates plus de la moitié. Est-ce un échec ?
- **Réponse :** C'est le prix du seuil. Là où beaucoup de navires sans AIS passent près d'un câble, un de plus n'a rien de rare. Baisser le seuil en trouverait plus, mais avec encore plus de hasard.

### Objet fixe
Un point sans AIS revu à moins de 200 m un autre jour : une plateforme, une bouée, ou un navire à l'ancre.
- **Où :** `fusion_habitudes.py` (`objets_fixes`)
- **Piège :** Ne risques-tu pas d'écarter un vrai navire ?
- **Réponse :** Si, un navire qui reste plusieurs jours à l'ancre. Je compte ce que j'écarte : 234 points le 24 novembre.

### Corde et arc
Une corde relie deux points tout droit à travers la Terre, alors qu'un arc suit la surface.
- **Où :** `fusion_habitudes.py` (`sur_la_sphere`, `Cables`)
- **Piège :** Tu mesures les distances en ligne droite. N'est-ce pas faux ?
- **Réponse :** À 100 km, l'erreur est d'environ 1 m. Mais au milieu d'un trait de 2 286 km, la corde passe 100 km sous la surface : mes tests ont trouvé cette erreur, et je coupe maintenant les câbles en morceaux de 300 m.

## Écran d'accueil

### Démo rejouée à l'identique
La démo refait toute la vérification avec les mêmes tirages au hasard, pour retrouver exactement le même test.
- **Où :** `demo_exporter.py` (`refaire_les_essais`, `exporter`)
- **Piège :** Ta démo est-elle un montage fait pour être joli ?
- **Réponse :** Non. Le programme refait les 702 tests avec la même graine (2026) et s'arrête s'il ne retrouve pas 555 bonnes réponses. La réponse affichée est celle de ce test.

### Exemple choisi
Montrer un cas parce qu'il est clair, ce qui trompe si on ne le dit pas.
- **Où :** `demo.toml` (`navire`), `demo.js` (`etapes`)
- **Piège :** Tu as montré un cas où ton moteur a raison : c'est de la triche ?
- **Réponse :** Ce le serait si je le cachais. La démo dit que l'exemple est choisi, et donne le vrai score juste à côté : 219 bonnes réponses sur 226, au Danemark, quand le moteur désigne un point en étant sûr à 80 % ou plus.

### Réduire une image par le maximum
Pour rétrécir l'image radar, je garde le pixel le plus brillant de chaque petit carré.
- **Où :** `demo_exporter.py` (`reduire`, `eclaircir`)
- **Piège :** Pourquoi ne pas faire la moyenne, comme d'habitude ?
- **Réponse :** Un navire ne couvre que quelques pixels : la moyenne le mélangerait à la mer et il disparaîtrait. L'image sert à voir, le moteur utilise toujours l'originale.

### Détection
Un point brillant que l'ordinateur prend pour un navire, sur une image radar.
- **Où :** `navires_jours.py`, `bateaux.js` (`resumer`)
- **Piège :** 75 575 détections en 12 jours, ça fait 75 575 bateaux ?
- **Réponse :** Non. Un navire vu trois jours compte trois fois. Comme je ne lis jamais l'identité des navires, je ne peux pas dire combien de bateaux différents il y a.

### Cumul
Chaque jour s'ajoute aux précédents au lieu de les remplacer.
- **Où :** `jours.js` (`bilan`, `jouer`), `navires_jours.py` (`exporter`)
- **Piège :** Le gris recule pendant la lecture : le satellite voit de mieux en mieux ?
- **Réponse :** Non. Il regarde environ un quart de la mer chaque jour, mais pas toujours au même endroit. Le gris du cumul est la mer jamais regardée depuis le 13 novembre : il en reste 31 % à la fin.

### Chargement à la demande
La page ne télécharge un fichier que lorsqu'elle en a besoin.
- **Où :** `jours.js` (`charger`)
- **Piège :** Pourquoi ne pas tout charger au début, pour ne plus attendre ensuite ?
- **Réponse :** La plupart des gens ne liront pas les 12 jours : la carte s'ouvrirait plus lentement pour rien. Pendant la lecture, le jour suivant se charge pendant qu'on regarde celui d'avant.

### Détroit
Un bras de mer étroit entre deux terres, qui relie deux mers. Suez, lui, est un canal : il a été creusé.
- **Où :** `detroits.toml`, `detroits.js`
- **Piège :** Tu as compté 93 détections au Pas de Calais, alors que plus de 400 navires y passent chaque jour. Tu en as raté 300 ?
- **Réponse :** Non. Une image montre un seul instant, comme une photo. Les 400 passent tout au long de la journée.

### Cadre de comptage
Le rectangle dans lequel je compte les détections d'un passage.
- **Où :** `detroits.toml` (`limites`), `detroits.py` (`compter`)
- **Piège :** Si tu agrandis le cadre, le nombre monte. Alors il ne veut rien dire ?
- **Réponse :** Il ne sert pas à comparer deux passages, mais le même passage un autre jour. Le cadre est dessiné sur la carte pour que chacun voie où je compte. Je l'ai choisi sur la forme de la côte, pas sur le résultat.

### « Pas passé » n'est pas zéro
Zéro veut dire « j'ai regardé et je n'ai rien vu » ; sans passage du satellite, je n'ai pas regardé.
- **Où :** `detroits.js` (`pasVu`), `detroits.py` (`part_regardee`)
- **Piège :** Le 24 novembre, combien de détections à Bab-el-Mandeb ?
- **Réponse :** Je ne sais pas : le satellite n'y est pas passé. Écrire zéro ferait croire que le détroit était vide. La fiche donne donc les jours où il est passé.

### Distance à vol d'oiseau (haversine)
La distance la plus courte entre deux points sur une boule, en suivant sa surface.
- **Où :** `ports.py` (`distances_km`, `RAYON_KM`)
- **Piège :** Pourquoi ne pas utiliser Pythagore avec les latitudes et les longitudes ?
- **Réponse :** Un degré de longitude fait 111 km à l'équateur mais 56 km à Saint-Pétersbourg. Avec Pythagore, mon cercle de 50 km serait une ellipse, et plus fausse au nord.

### Port presque vide
Un grand port où ces données ne montrent presque rien, parce qu'elles s'arrêtent à 1 km des côtes.
- **Où :** `ports.toml`, `ports.js` (`PEU`, `texteDuPort`), `ports.py` (`part_mer`)
- **Piège :** Zéro détection à Saint-Pétersbourg en 12 jours : le port est fermé ?
- **Réponse :** Non. Le satellite est passé 6 jours, mais les navires à quai ou dans un chenal étroit ne sont pas dans ces données. La fiche le dit à côté du nombre.

### Base de lancement
L'endroit d'où partent des fusées qui mettent des satellites en orbite.
- **Où :** `bases.py` (`exporter`, `garder`), `bases.js` (`lienDeLaBase`)
- **Piège :** Tu as recompté toi-même les tirs de Plessetsk ?
- **Réponse :** Pas ici. Orbitarium les compte avec le catalogue GCAT de Jonathan McDowell, et Panoptès lit son résultat. Deux calculs du même nombre finiraient par ne plus être d'accord.

### Fréquentation par passage
Le nombre de cargos vus dans une case, divisé par le nombre de fois où le satellite l'a regardée.
- **Où :** `routes.py` (`frequentation`, `fois_regardee`)
- **Piège :** Pourquoi ne pas simplement compter les cargos de chaque case ?
- **Réponse :** Le satellite regarde certaines bandes de mer bien plus souvent. Sans diviser, je dessinerais ses passages au lieu des routes. Un test vérifie ce cas.

### Flou gaussien
Chaque point devient une petite tache douce, plus forte au centre, et les taches voisines s'additionnent.
- **Où :** `routes.py` (`adoucir`, `FLOU_KM`)
- **Piège :** Flouter, ce n'est pas perdre de la précision ?
- **Réponse :** Si, et c'est voulu : deux cargos d'une même route ne passent pas au même mètre. Une route est donc connue à une dizaine de kilomètres près, et c'est pour ça que la traînée s'élargit quand on zoome.

### Crête
La ligne qui suit le sommet d'une bosse allongée, comme en haut d'une chaîne de montagnes.
- **Où :** `routes.py` (`cretes`, `SURE`, `VISIBLE`)
- **Piège :** Pourquoi ne pas garder toutes les cases où il y a beaucoup de cargos ?
- **Réponse :** Ça donnerait de grosses taches près des ports et rien au large. Une crête se voit même si elle est basse, du moment qu'il y a moins de monde de chaque côté.

### Amincissement
Réduire un trait épais à une seule case de large, sans le couper.
- **Où :** `routes.py` (`amincir`, `suivre`)
- **Piège :** Pourquoi ne pas prendre simplement la case du milieu ?
- **Réponse :** Dans un virage ou un croisement, le milieu n'est pas évident. La méthode de Zhang et Suen (1984) enlève les bords petit à petit, tant que le trait reste d'un seul morceau.

### Essai sur d'autres jours
Calculer avec une partie des jours, puis vérifier avec ceux qu'on a laissés de côté.
- **Où :** `routes.py` (`verifier`, `loin_de_tout`)
- **Piège :** 39 % seulement des cargos sont près d'une route : tes routes sont donc mauvaises ?
- **Réponse :** Il faut comparer au hasard, qui donne 5 %. Beaucoup de cargos vont vers de petits ports, hors des grandes routes. Mais j'ai choisi mes réglages en regardant ce score : il est un peu flatteur.

### Place réservée
Une image invisible posée sur chaque bateau, pour que les noms de lieux s'en écartent.
- **Où :** `bateaux.js` (`place`, `COUCHE_PLACE`), `jours.js` (`COUCHE_PLACE`), `carte.js` (`placeDesBateaux`)
- **Piège :** Et quand 12 jours sont affichés ensemble ?
- **Réponse :** La mer est si pleine que presque aucun nom ne trouverait de place, et le calcul serait lourd. Les noms restent alors dessinés sous les points : ils peuvent être cachés par un bateau, jamais l'inverse.

### Incident de câble
Un câble posé au fond de la mer, abîmé ou coupé, dont on a parlé publiquement.
- **Où :** `incidents.toml`, `incidents.py`, `incidents.js`
- **Piège :** Ta carte montre des bateaux et des câbles coupés. Lequel a fait le coup ?
- **Réponse :** Aucun lien possible : mes détections datent de novembre 2026, le dernier incident de janvier 2026. C'est pour ça que les bateaux disparaissent quand une fiche d'incident s'ouvre.

### Lieu approximatif
Un cercle large dessiné autour de l'endroit le plus probable, quand la position exacte n'est pas publiée.
- **Où :** `incidents.toml` (`centre`, `rayon_km`, `indice`), `incidents.js` (`cercle`)
- **Piège :** Un simple point serait plus propre. Pourquoi un cercle ?
- **Réponse :** Un point ferait croire que je connais l'endroit exact. Le cercle montre que je ne le connais pas, et la fiche dit de quels mots je suis parti.

### Sources croisées
Vérifier la même information chez au moins deux éditeurs différents avant de l'écrire.
- **Où :** `incidents.py` (`lire_les_incidents`)
- **Piège :** Deux articles de presse qui recopient la même agence, ça fait deux sources ?
- **Réponse :** Pas vraiment, et mon programme ne le voit pas : il vérifie seulement que les deux sites sont différents. C'est à moi de lire, et je préfère un tribunal, un ministère ou l'opérateur du câble.

### Jugement non définitif
Une décision de justice qui peut encore changer, parce qu'un autre tribunal peut la revoir.
- **Où :** `incidents.toml` (`etat`, `enquete`)
- **Piège :** Un tribunal a condamné deux marins. Pourquoi ne pas écrire simplement qu'ils sont coupables ?
- **Réponse :** Parce que ce n'est pas fini : ils nient et la décision peut être annulée. J'écris ce que le tribunal a décidé, à quelle date, et que ce n'est pas définitif.

### Regroupement
Quand des ronds sont trop serrés à l'écran, la carte n'en dessine qu'un seul, avec leur nombre.
- **Où :** `incidents.js` (`sources`, `rassembles`)
- **Piège :** Le rond dit « 3 incidents de câbles ». Les trois ont eu lieu au même endroit ?
- **Réponse :** Non, ils sont seulement proches à cette échelle. En touchant le rond, la carte s'approche et les sépare.

### Bateau « sans signal associé »
Un bateau vu par le radar du satellite, mais qu'aucun message AIS reçu ne permet d'identifier.
- **Où :** `bateaux.js` (`resumer`, `texteDuBateau`), `carte.js` (`appliquer`)
- **Piège :** Tes 2 209 points orange sont donc des bateaux qui se cachent ?
- **Réponse :** Non. Un petit bateau ou un navire militaire n'a pas à émettre, et un signal peut être mal reçu ou relié au mauvais bateau. L'orange montre où il manque une information, pas où il y a une faute.

### Ordre de dessin
Les couches se dessinent l'une après l'autre, et la dernière recouvre les autres.
- **Où :** `bateaux.js` (`COUCHES`, `couches`, `PLUSIEURS_JOURS`)
- **Piège :** Ta carte a l'air pleine d'orange : l'orange est-il majoritaire ?
- **Réponse :** Non, il y a 4 900 bleus pour 2 209 oranges. L'orange est plus gros et dessiné par-dessus pour se voir, donc il cache des bleus. La phrase du haut donne les vrais nombres. Quand plusieurs jours sont affichés, les deux couleurs ont la même taille.

### Le plus proche du doigt
Quand plusieurs points sont sous le doigt, la page mesure la distance à chacun et garde la plus petite.
- **Où :** `carte.js` (`lePlusProche`, `trouverIci`)
- **Piège :** Pourquoi ne pas prendre simplement le point touché ?
- **Réponse :** Un doigt couvre plusieurs bateaux, et la carte rend d'abord celui dessiné en dernier, donc toujours un orange. Avec la distance, un bleu peut gagner aussi.

### Panneau qui glisse
Sur téléphone, le panneau s'arrête à trois hauteurs et va vers la plus proche de là où le geste allait finir.
- **Où :** `feuille.js` (`niveauVise`, `ELAN_MS`)
- **Piège :** Pourquoi regarder la vitesse du doigt, et pas seulement sa position ?
- **Réponse :** Un petit geste rapide veut dire « ouvre en grand ». Avec la position seule, il faudrait traîner le panneau jusqu'en haut.

### Événements de pointeur
Le navigateur annonce de la même façon un doigt, une souris ou un stylet.
- **Où :** `feuille.js` (`setPointerCapture`, `pointermove`)
- **Piège :** Pourquoi écouter les mouvements sur toute la page, et pas seulement sur la poignée ?
- **Réponse :** Une souris rapide sort de la poignée avant que le panneau la suive. J'ai eu ce défaut : le panneau ne bougeait pas du tout.

### Fragment d'adresse
La fin de l'adresse, après le #, retient ce que l'on regarde sans recharger la page.
- **Où :** `carte.js` (`vueDeLAdresse`, `ANCIENS_NOMS`, `replaceState`)
- **Piège :** Tu as renommé une vue : que deviennent les liens déjà partagés ?
- **Réponse :** Ils marchent encore. La page garde une petite table des anciens noms : #disparus ouvre maintenant les bateaux.

### Mémoire du navigateur (localStorage)
Un petit carnet que la page garde sur ton appareil, et qui n'est jamais envoyé.
- **Où :** `carte.js` (`demoDejaVue`, `retenirLaDemo`)
- **Piège :** C'est un cookie ?
- **Réponse :** Non. Un cookie part au serveur à chaque visite, ce carnet reste sur l'appareil. Il ne contient qu'un mot : la démo a été vue.

## Page web

### Serveur local (127.0.0.1)
Un petit programme qui donne la page au navigateur, visible seulement depuis cet ordinateur.
- **Où :** `serveur.py` (`ouvrir`)
- **Piège :** Quelqu'un sur le même Wi-Fi peut-il ouvrir ta carte ?
- **Réponse :** Non. L'adresse 127.0.0.1 désigne la machine elle-même. Avec 0.0.0.0, ce serait possible.

### Traversée de dossiers
Une attaque où l'on met `../` dans l'adresse pour lire des fichiers interdits.
- **Où :** `serveur.py` (`translate_path`)
- **Piège :** Et si on écrit `%2e%2e` à la place des points ?
- **Réponse :** L'adresse est décodée avant la vérification, puis on contrôle que le fichier est bien dans un dossier autorisé. Les tests essaient les deux écritures.

### CSP (règles de sécurité de la page)
Une liste donnée au navigateur, qui dit d'où la page a le droit de charger quelque chose.
- **Où :** `serveur.py` (`REGLES`, `end_headers`), `index.html` (`Content-Security-Policy`)
- **Piège :** À quoi ça sert, puisque c'est ta propre page ?
- **Réponse :** C'est une deuxième barrière : si un texte piégé passait, le navigateur refuserait de contacter un autre site. GitHub Pages n'envoie pas ces règles, alors chaque page les contient aussi.

### Injection de code (XSS)
Un texte venu d'ailleurs qui s'exécute comme du code dans la page.
- **Où :** `carte.js` (`fiche`, avec `textContent`)
- **Piège :** D'où viendrait un texte dangereux dans une carte ?
- **Réponse :** Des noms de câbles : tout le monde peut modifier OpenStreetMap. On les affiche comme du texte, jamais comme du HTML.

### MapLibre et WebGL
MapLibre est la bibliothèque qui dessine le globe, et WebGL lui permet d'utiliser la carte graphique.
- **Où :** `carte.js` (`Carte`, `styleDeLaCarte`)
- **Piège :** Pourquoi copier la bibliothèque au lieu de la charger depuis Internet ?
- **Réponse :** La carte marche sans connexion, la version ne change pas toute seule, et aucun autre site ne sait qu'on l'ouvre.

### Service worker
Un petit programme que le navigateur garde, et qui répond à la place du réseau avec les fichiers mis en mémoire.
- **Où :** `sw.js` (`preparer`, `repondre`), `carte.js` (`lireLaCouche`)
- **Piège :** Il suffit de garder les fichiers pour que la carte marche sans connexion ?
- **Réponse :** Non, j'ai eu ce défaut. Sur iPhone, MapLibre lit ses fichiers à côté de la page, sans passer par cette mémoire. Maintenant la page les lit elle-même et les lui donne.

### Passage d'un site à l'autre
La dernière image du globe reste affichée pendant que l'autre site s'ouvre dessous au même cadrage, puis elle s'efface.
- **Où :** `passage.js` (`photographier`, `cadre`), `carte.js` (`versLeCadre`)
- **Piège :** Comment deux globes dessinés par deux programmes différents peuvent-ils se superposer ?
- **Réponse :** Ils partagent un lieu, un rayon de la Terre en pixels et le même angle de vue, 35 degrés. Chacun en déduit sa caméra.

### Empreinte d'un fichier (SHA-256)
Un nombre calculé à partir de tout le contenu : si une seule lettre change, il change complètement.
- **Où :** `test_passage.py` (`COMMUNS`)
- **Piège :** Pourquoi ne pas mettre les deux fichiers communs dans un seul endroit ?
- **Réponse :** Les deux dépôts restent indépendants : chacun marche seul. L'empreinte écrite dans les tests des deux côtés rappelle de recopier.

### Règles de design Apple (HIG)
C'est le guide d'Apple pour faire des interfaces claires, où le contenu passe avant la décoration.
- **Où :** `style.css` (`bouton-rond`, `liste`), `index.html` (`rang`)
- **Piège :** Tu as copié la police et les icônes d'Apple dans ton projet ?
- **Réponse :** Non, leur licence limite leur usage. La page demande la police déjà installée sur l'ordinateur, et les icônes sont des dessins simples faits pour Panoptès.

### Variable CSS (jeton de design)
Une couleur ou une taille a un nom et n'est écrite qu'une fois, puis réutilisée partout.
- **Où :** `style.css` (`--system-blue`, `--space-4`), `carte.js` (`couleur`)
- **Piège :** Quel est l'intérêt, au lieu d'écrire la couleur directement ?
- **Réponse :** Une seule ligne à changer pour toute la page, et la légende ne peut pas avoir une autre couleur que la carte, puisque les deux lisent la même variable.

### Mode clair et mode sombre
La page prend les couleurs claires ou sombres choisies dans les réglages de l'ordinateur.
- **Où :** `style.css` (`prefers-color-scheme`, `color-scheme`)
- **Piège :** Pourquoi le globe reste-t-il sombre en mode clair ?
- **Réponse :** C'est un choix : les points et les câbles ressortent mieux sur du sombre. Chaque image de la légende a donc aussi un fond sombre, pour montrer exactement ce qu'on voit sur la carte.

### Contraste (WCAG AA)
C'est l'écart de luminosité entre un texte et son fond, qui doit être d'au moins 4,5 pour 1.
- **Où :** `style.css` (`--label-secondary`, `--lien`)
- **Piège :** Tu as suivi les couleurs d'Apple à la lettre ?
- **Réponse :** Non, pas pour deux couleurs du mode clair. Le gris et le bleu d'Apple descendent sous 4,5 sur fond blanc, donc je les ai foncés. Quand deux règles se contredisent, j'ai gardé la lisibilité.

### Zone à toucher
C'est la surface qui réagit au doigt ou à la souris, d'au moins 44 pixels de côté chez Apple.
- **Où :** `style.css` (`--doigt`)
- **Piège :** L'interrupteur ne fait que 24 pixels de haut, donc il est trop petit ?
- **Réponse :** Non. Toute la ligne réagit, pas seulement l'interrupteur, et elle fait 44 pixels de haut.

### Chargement asynchrone
La page continue de répondre pendant qu'un fichier arrive.
- **Où :** `avions.js` (`chargeur`), `carte.js` (`demandee`)
- **Piège :** Si je bouge vite le curseur, une vieille réponse peut-elle remplacer la nouvelle ?
- **Réponse :** Non. On retient la dernière minute demandée, et une réponse qui ne correspond plus est ignorée.

### Mémoire cache
On garde un résultat déjà obtenu pour ne pas le redemander.
- **Où :** `avions.js` (`heures`, `chargerHeure`)
- **Piège :** Quel est le danger d'un cache ?
- **Réponse :** Servir une vieille version. Le site de Global Fishing Watch semble justement nous l'avoir fait, avec un lien déjà périmé. Notre serveur demande au navigateur de toujours revérifier.

## Mise en ligne

### Site statique (GitHub Pages)
Un site fait seulement de fichiers, sans programme qui tourne derrière.
- **Où :** `site_preparer.py` (`assembler`)
- **Piège :** Où sont tes calculs, si aucun programme ne tourne en ligne ?
- **Réponse :** Ils sont faits avant, sur mon ordinateur. Le site ne montre que des résultats déjà prêts, ce qui le rend gratuit et difficile à pirater.

### Release GitHub
Un fichier joint au projet sur GitHub, mais rangé en dehors de Git.
- **Où :** `site_preparer.py` (`empaqueter`)
- **Piège :** Pourquoi ne pas mettre les données directement dans le dépôt ?
- **Réponse :** Git garde toutes les versions pour toujours : 22 Mo de plus à chaque mise à jour. Une release se remplace ou s'efface vraiment.

### Historique Git
Git garde chaque ancienne version de chaque fichier, même effacé.
- **Où :** `site_preparer.py` (`verifier_le_depot`, `rev-list`)
- **Piège :** Tu as mis une clé par erreur, puis tu l'as effacée : c'est réglé ?
- **Réponse :** Non, elle reste lisible dans l'historique. Il faut désactiver la clé tout de suite. Mon programme fouille aussi les anciennes versions, avant chaque publication.

### Liste de ce qui est permis
On écrit ce qui a le droit de passer, et tout le reste est refusé.
- **Où :** `site_preparer.py` (`lire_les_licences`, `permis_dans_le_depot`)
- **Piège :** Pourquoi ne pas plutôt lister ce qui est interdit ?
- **Réponse :** On oublie toujours quelque chose dans une liste d'interdits. Ici, un nouveau fichier est refusé tant que je n'ai pas écrit sa licence dans LICENCES.md.

## Méthode et licences

### Test automatique
Un petit programme qui vérifie qu'un autre programme donne le bon résultat.
- **Où :** `test_avions.py`, `test_carte.py` (`test_le_navigateur_relit_ce_que_python_ecrit`)
- **Piège :** Tous tes tests passent. Ton programme n'a donc aucun bug ?
- **Réponse :** Non. Les tests ne trouvent que ce qu'on a pensé à vérifier. Par exemple, aucun n'avait vu que la part de gris comptait des cases et non des surfaces.

### Données de test et vraies données
Les premières sont inventées pour vérifier un cas précis, les secondes viennent de la source.
- **Où :** `test_navires.py` (`LIGNES`, `test_tous_les_types_du_vrai_fichier_sont_connus`)
- **Piège :** Tes tests passaient avant d'avoir le vrai fichier. Il a donc marché du premier coup ?
- **Réponse :** Non, il a montré deux défauts : un type de navire écrit autrement, et un arrêt quand un morceau du fichier ne contenait pas le jour voulu. Chacun a maintenant son test.

### Reproductibilité
Une autre personne qui suit les mêmes étapes doit obtenir la même carte.
- **Où :** `navires_nettoyer.py` (`choisir_fichier`)
- **Piège :** Pourquoi le 24 novembre, et pas une date plus récente ?
- **Réponse :** Le fichier d'un mois terminé garde son nom, alors que celui du mois en cours est remplacé chaque jour. Ce jour-là, le satellite est aussi passé deux fois sur le Danemark, ce qui servira pour la V3.

### Environnement virtuel
Un dossier qui contient les bibliothèques Python de ce projet, sans toucher aux autres.
- **Où :** `pyproject.toml` (`dependencies`)
- **Piège :** Pourquoi ne pas le mettre dans Git ?
- **Réponse :** Il est lourd et propre à chaque machine. On donne la liste des bibliothèques, et chacun le recrée.

### Git et .gitignore
Git garde l'historique du code, et `.gitignore` liste ce qu'il ne doit jamais enregistrer.
- **Où :** `.gitignore` (`data`, `.env`)
- **Piège :** Si une clé secrète a été enregistrée par erreur, suffit-il de la supprimer ?
- **Réponse :** Non. Elle reste dans l'historique. Il faut la désactiver et en créer une nouvelle.

### Décalage de 24 heures
On refuse une journée qui n'est pas terminée depuis au moins 24 heures.
- **Où :** `config.py` (`verifier_jour_passe`, `DECALAGE_MINIMUM`)
- **Piège :** Pourquoi te priver du direct ?
- **Réponse :** Pour que la carte ne serve pas à suivre quelqu'un ou une opération en cours.

### Licence ODbL
On peut utiliser et modifier la base, à condition de citer la source et de partager la base modifiée sous la même licence.
- **Où :** `avions_telecharger.py` (`licence`), `cables_telecharger.py` (`SOURCES`)
- **Piège :** Pourquoi ne pas fusionner tous les câbles dans un seul fichier ?
- **Réponse :** EMODnet et OpenStreetMap n'ont pas la même licence. Un fichier par source permet de respecter chacune.

### Licences CC BY et CC BY-NC
CC BY demande de citer l'auteur ; CC BY-NC interdit en plus l'usage commercial.
- **Où :** `cables_telecharger.py` (`SOURCES`), `navires_nettoyer.py` (`licence`)
- **Piège :** Pourrais-tu vendre Panoptès ?
- **Réponse :** Pas avec les navires de Global Fishing Watch, qui sont en CC BY-NC. Il faudrait leur accord, ou retirer cette couche.

### Conditions de Copernicus et de l'AIS danois
Les images Sentinel-1 sont libres si on cite Copernicus, et l'AIS danois est libre si on n'identifie personne.
- **Où :** `radar_telecharger.py` (`licence`, `mention`)
- **Piège :** Le fichier AIS contient des noms de bateaux. As-tu le droit de les afficher ?
- **Réponse :** L'autorité danoise interdit de combiner ses données d'une façon qui identifie des personnes. Je n'écris donc ni nom ni numéro, et je cache la plaisance et les bateaux de moins de 15 m.
