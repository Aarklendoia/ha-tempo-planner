# Tempo Planner

Une intégration Home Assistant qui planifie les consommations de la nuit pour
l'option **Tempo** d'EDF : quand charger la batterie domestique sur le réseau,
quand charger la voiture, quand faire tourner le lave-vaisselle. Elle déleste
aussi les appareils de votre choix les jours rouges, et montre ce que coûte
l'énergie de la maison, couleur par couleur.

> **Le plan se contente d'observer.** Il est exposé en capteurs et ne pilote
> rien : comparez-le pendant une ou deux semaines avec ce que vous auriez fait,
> puis servez-vous des capteurs dans vos automatisations. **Le délestage, le
> départ différé du lave-vaisselle et la charge de la batterie, eux, agissent**,
> mais seulement sur les appareils que vous leur confiez.

*[English summary below](#english).*

## Démarrage rapide

Trois paliers : chacun marche sans le suivant, et rien ne pilote vos appareils
tant que vous ne le demandez pas.

### 1. Installer, sans rien régler

<!-- ha-marketplace:exclude-start -->
Depuis Home Assistant 2026.11 : *Paramètres → Marketplace*, cherchez **Tempo
Planner** (ou *Ajouter depuis un lien* →
`https://github.com/Aarklendoia/ha-tempo-planner` tant qu'il n'est pas dans le
catalogue). Avant 2026.11 : HACS → ⋮ → *Dépôts personnalisés* → la même
adresse, catégorie *Intégration*, puis redémarrez Home Assistant.
<!-- ha-marketplace:exclude-end -->

Ajoutez l'intégration (*Paramètres → Appareils et services → Ajouter une
intégration → Tempo Planner*) et **laissez les couleurs vides** : elles sont lues
chez RTE, sans compte ni autre intégration.

Vous avez déjà : la couleur du jour, de demain et d'après-demain (rouge deux
jours à l'avance grâce aux [signaux PP](#signaux-pp)), les jours rouges et
blancs restants, le prochain jour rouge, et le panneau **Tempo Planner** avec
son calendrier. Si le tableau de bord Énergie de Home Assistant connaît votre
consommation réseau, l'onglet *Énergie* la compte par couleur, en kWh et en €.
Les [annonces](#annonces) de la couleur de demain se règlent dès maintenant.

### 2. Donner vos entités : un plan précis, qui observe

À la première ouverture du panneau, un **assistant de configuration** vous
guide : couleurs Tempo, contrat, équipements à délester (à partir de modèles :
chauffage, eau chaude, prise, autre), batterie, délestage, chauffage, puis un
résumé. Il pré-remplit ce qu'il reconnaît dans vos intégrations (Jour Tempo,
RTE Tempo, Tarif EDF, Teleinfo, la batterie du tableau de bord Énergie, la
météo, Forecast.Solar…), à vérifier. Chaque étape s'enregistre comme la carte
correspondante des réglages, refuse les choix incohérents de la même façon, et
peut être passée. La reprise anticipée et la préchauffe y démarrent en
observation. L'onglet *Réglages* le relance à tout moment.

Dans l'onglet *Réglages* du panneau, indiquez ce que vous avez, tout est
facultatif : niveaux de la batterie et de la voiture, prévision solaire,
compteur d'énergie de la maison, tarifs, prévision météo. Le planificateur en
tire [le plan de chaque nuit](#ce-quelle-planifie), exposé en
[capteurs](#capteurs) : il **observe seulement**. Avec la météo, le calendrier
montre aussi les [couleurs probables](#couleurs-probables) des six prochains
jours.

Laissez-le tourner une ou deux semaines : la carte *Fiabilité du plan* de
l'onglet *Maintenant* dit s'il a bien prévu les couleurs, la consommation et ce
qu'ont fait la batterie et la voiture.

### 3. Le laisser agir, et les comptes facultatifs

Chaque action se confie appareil par appareil :

- le [délestage](#délestage) des jours rouges ou au-delà d'une puissance
  (onglet *Appareils*) ;
- la charge de la batterie sur le réseau et le départ différé du lave-vaisselle
  (voir [Ce qu'elle planifie](#ce-quelle-planifie)).

Deux comptes gratuits, si vous le voulez, apportent :

- [data.rte-france.com](#couleurs-probables) : la prévision de consommation de
  RTE, pour des couleurs probables plus justes ;
- [Conso API](#énergie) : les index de votre Linky chez Enedis, pour comparer
  l'énergie comptée avec celle facturée.

Ce qui ne va pas (une entité disparue, un appareil qui ne suit pas, RTE qui ne
répond plus) s'affiche dans [Réparations](#alertes-dans-réparations).

## Le panneau

Le panneau **Tempo Planner** de la barre latérale montre où en est la maison et
ce que coûte son énergie. Tous les utilisateurs le voient ; ceux qui ne sont pas
administrateurs n'ont que les onglets *Maintenant*, *Énergie* et *Usages*, en
lecture seule : ni réglages, ni appareils, ni annonces. Il suit le thème et la langue de Home
Assistant (français, anglais). *Captures sur des données d'exemple.*

![L'onglet Maintenant : la puissance des dernières 24 heures avec les heures creuses grisées, le calendrier des couleurs, l'énergie du jour, la batterie, la voiture et les jours restants](https://raw.githubusercontent.com/Aarklendoia/ha-tempo-planner/main/docs/images/now.png)

**Maintenant** :
- la puissance tirée du réseau sur les 6 ou 24 dernières heures, face aux seuils
  souple et dur, avec les heures creuses grisées et un bandeau de la couleur de
  chaque jour Tempo ; ce qu'ont fourni la batterie et les panneaux solaires, et
  la charge de la batterie ;
- les couleurs du jour, du lendemain et du surlendemain (rouge quand RTE le
  signale jour de pointe, voir *Signaux PP* ; sinon, avec une prévision météo,
  sa couleur probable, voir *Couleurs probables*), la période tarifaire en
  cours, et un **calendrier** des couleurs passées, mois par mois, avec le
  nombre de jours rouges, blancs et bleus, et les couleurs probables des
  prochains jours, en pointillés ; un clic sur un jour l'ouvre dans l'onglet
  Énergie ;
- l'énergie du jour en heures creuses et pleines, en kWh et en €, et ce qui a
  été économisé, d'aujourd'hui ou d'un jour passé ; au choix en **jour Tempo**
  (de la fin des heures creuses à la même heure le lendemain) ou en **jour
  civil** (de minuit à minuit, comme le compte Enedis : ses premières heures
  sont les heures creuses du jour Tempo de la veille, à sa couleur) ;
- la batterie domestique, la voiture, le départ prévu du lave-vaisselle et les
  jours rouges et blancs restants de l'année Tempo (comptés sur les couleurs de
  RTE, ou ceux de RTE Tempo ou de Jour Tempo quand la couleur du jour en vient) ;
- la **fiabilité du plan** : la part des couleurs bien prévues la veille (par
  couleur, avec les jours mal prévus à déplier), les heures pleines du dernier
  jour face à leur prévision, et la batterie et la voiture la nuit dernière face
  au plan ; chaque ligne seulement quand elle s'applique (voir
  *Couleurs probables* et *Ce qu'elle planifie*) ;
- ce qui est délesté en ce moment.

![L'onglet Énergie un jour bleu : la voiture et la batterie qui chargent à partir de 22 h, hachurées sur les barres des heures creuses](https://raw.githubusercontent.com/Aarklendoia/ha-tempo-planner/main/docs/images/energy-day.png)

**Énergie** : les six tarifs Tempo, celui en cours mis en avant, et l'énergie
d'un jour, d'une semaine, d'un mois ou d'une année Tempo, parcourus avec
précédent / suivant. Pour chaque couleur et période : les kWh et les €, ce qui a
chargé la voiture et la batterie (hachuré), et les économies du solaire, de la
batterie, du délestage (estimées) et de l'énergie revendue. Les barres montrent
les heures, les jours ou les mois de la période ; un clic sur l'une l'ouvre.
Voir [Énergie](#énergie).

![L'onglet Énergie sur un mois : une barre par jour, empilée par couleur et période, avec la voiture, la batterie, le solaire et le délestage](https://raw.githubusercontent.com/Aarklendoia/ha-tempo-planner/main/docs/images/energy-month.png)

**Appareils** : la puissance en direct face aux seuils, l'ordre de délestage et
les appareils à délester ; voir [Délestage](#délestage).

**Annonces** : la couleur de demain par notification et à la voix ; voir
[Annonces](#annonces).

**Réglages** : tout ce dont le planificateur a besoin, une carte par sujet :
- *Tempo* : les couleurs, la période tarifaire du Linky, les heures creuses, les tarifs ;
- *Maison et puissance* : les compteurs, la puissance pour les charges de la
  nuit, les seuils de délestage ;
- *Batterie domestique*, *Voiture*, *Solaire* ;
- *Lave-vaisselle* : la durée du programme, le seuil solaire et le départ
  différé.

Enregistrer une carte recharge l'intégration en quelques secondes, sans fermer
le panneau. Le bouton *Configurer* de l'intégration ouvre le panneau.

## Ce qu'elle planifie

Un jour Tempo va de 6 h à 6 h, et ses heures creuses (22 h – 6 h) sont à la fin.
Chaque soir, le planificateur regarde la couleur du prochain jour Tempo et la
prévision solaire :

- **Batterie domestique** : charger en heures creuses ce que la maison
  consommera en heures pleines, moins ce que donnera le soleil, mais seulement
  si c'est rentable. La nuit est facturée au tarif heures creuses *du jour* et
  remplace les heures pleines *du lendemain* : le gain par kWh est le prix des
  heures pleines de demain moins celui des heures creuses du jour divisé par
  le rendement de la batterie. La batterie charge quand ce gain dépasse un seuil
  réglé sur ce que coûte un cycle en usure (3 c/kWh par défaut). Avec les
  tarifs par défaut : avant chaque jour rouge et les nuits bleu → blanc
  (environ 4 c) ; ni blanc → blanc (environ 2 c), ni avant un jour bleu.
  Quand, même pleine, la batterie ne couvre pas les heures pleines de demain,
  le capteur *Heures pleines au-delà de la batterie* dit combien il manque et ce
  que cela coûte ; les annonces de la veille le rappellent les jours blancs et
  rouges.
  La charge **finit avec les heures creuses** : chargée en début de nuit, la
  batterie rendrait son énergie à la maison avant les heures pleines, avec ses
  pertes et son usure. Quand la puissance de charge se règle, la charge est
  étalée sur le reste de la nuit, à la puissance qui atteint juste l'objectif à
  6 h (au plus la puissance de charge sur le réseau), recalculée à mesure que la
  batterie charge ; pendant la charge, un écart de moins de 0,2 kW avec la
  puissance déjà réglée n'est pas renvoyé à la batterie ; sinon, elle se fait à pleine puissance, le plus tard
  possible.
  Celle-ci peut agir : dans la carte *Batterie domestique*, indiquez **la charge
  sur le réseau à piloter**, toute entité qui s'allume et s'éteint (`switch`,
  `input_boolean`…), et, si elle se règle, **sa puissance** (un `number` en W ou
  kW). La charge est activée dans le créneau, à sa puissance, et coupée à sa fin
  ou dès que la batterie atteint son objectif (pas de nouveau cette nuit-là). Le
  planificateur en a la main : allumée à la main en dehors du créneau, elle est
  recoupée. Une commande que l'appareil ne suit pas est renvoyée chaque minute ;
  au bout de quatre essais, une alerte le dit dans Réparations.
  L'intégration désactivée ou supprimée, la charge est coupée.
  Avec une **PowerOcean EcoFlow** et l'intégration
  [powerocean](https://github.com/niltrip/powerocean) (connexion étendue MQTT) :
  créez dans l'application une plage de charge sur les heures creuses
  (22 h – 6 h), passez en mode autonome (le mode IA refuse les plages), puis
  choisissez *Plage de charge 1* et *Puissance de la plage de charge 1*.
  Désactivez les automatisations qui pilotaient déjà la plage. Pour une autre
  batterie, un `input_boolean` suivi par votre propre automatisation fait
  l'affaire.
- **Voiture** : charger jusqu'à l'objectif. Par défaut, la voiture démarre dès
  l'ouverture des heures creuses, comme une voiture qui suit son propre
  programme ; si ce programme démarre plus tard dans la nuit (23 h, par
  exemple), indiquez son heure de départ dans les réglages. Pour une borne que
  le planificateur pilotera, la charge peut plutôt finir juste avant leur fin. Débranchée, pas de créneau.
- **Objectif de charge conseillé** : une nuit bleue, l'objectif habituel ; une
  nuit blanche ou rouge, juste de quoi garder une réserve jusqu'à la prochaine
  nuit bleue (demain soir si demain est bleu, sinon dimanche soir, toujours
  bleu), d'après l'énergie quotidienne de la voiture apprise par les bilans.
  Avant un voyage (un événement d'un calendrier dont le titre contient
  « Voyage », réglable) : 100 % la veille, ou dès ce soir si ce soir est bleu et
  pas demain soir. Le planificateur conseille seulement : une automatisation
  peut recopier l'objectif dans la voiture ou vous prévenir. L'objectif habituel
  est celui des réglages, pas celui de la voiture, pour que la copie ne
  revienne pas en boucle.
- **Recharge solaire de la voiture** : d'après la prévision solaire heure par
  heure (la plateforme énergie de Forecast.Solar, Solcast…), la consommation
  horaire de la maison et la batterie, servie en premier, le planificateur
  repère les heures de demain où l'énergie *revendue* couvre assez de la
  puissance de la voiture pour battre la charge de la nuit suivante :
  `(1 − s) × heures pleines + s × revente < heures creuses`. Le reste vient du
  réseau ou de la batterie, tous deux comptés au prix des heures pleines ;
  l'onduleur hybride plafonne solaire et batterie ensemble. Environ un quart
  de la puissance de la voiture les jours bleus et blancs, hors d'atteinte les
  jours rouges.
- **Lave-vaisselle** : un jour bleu avec assez de soleil prévu, autour du pic
  solaire ; sinon la nuit, en heures creuses.
  Celui-ci peut agir : dans l'onglet *Réglages*, carte *Lave-vaisselle*,
  indiquez l'entité qui passe à « on » quand il est préparé (son alimentation,
  par exemple) et son départ différé (un `number` en s, min ou h, comme chez
  Home Connect). Mis en route hors heures creuses, son départ différé est réglé
  sur l'heure prévue, 3 s plus tard pour passer après l'application du
  fabricant ; en heures creuses, il démarre tout de suite.

Chaque jour, il compare aussi la veille à ce qui s'est réellement passé : la
consommation en heures pleines mesurée par le compteur de la maison, et la
charge ou non de la batterie pendant la nuit (d'après l'historique de son
niveau). Faites-le tourner un moment à côté du mode IA d'EcoFlow : s'ils sont
d'accord nuit après nuit, le planificateur peut se voir confier davantage.

Il estime aussi la pointe de puissance de la nuit et signale un plan qui
dépasse la puissance que vous autorisez.

## Capteurs

| Capteur | Valeur |
| --- | --- |
| Demain | couleur du prochain jour Tempo ; attributs : la fenêtre de la nuit, les raisons du plan et leur explication dans votre langue |
| Consommation en heures pleines | ce que la maison devrait consommer pendant les heures pleines de demain, kWh ; attributs : `source` (`history` ou `setting`), le nombre de jours (`days`) derrière et leur couleur (`color` : `blue`/`white`/`red`, ou `all`) |
| Objectif de la batterie domestique | niveau de charge à atteindre, % |
| Charge de la batterie sur le réseau | énergie à prendre au réseau, kWh ; attributs : le prix des heures creuses de la nuit, celui des heures pleines de demain et le gain par kWh |
| Heures pleines au-delà de la batterie | ce que les heures pleines de demain demandent au-delà d'une batterie pleine (au-dessus de sa réserve), kWh ; attributs : son coût (`cost`) au prix des heures pleines (`peak_price`). Quand il n'est pas nul, les annonces de la veille le disent les jours blancs et rouges |
| Début / Fin de charge de la batterie | le créneau de la batterie |
| Énergie à charger dans la voiture | énergie à prendre au réseau, kWh |
| Début / Fin de charge de la voiture | le créneau de la voiture |
| Départ / Fin du lave-vaisselle | le créneau du lave-vaisselle (`mode` : `night` ou `solar`) |
| Objectif de charge conseillé | jusqu'où charger la voiture ce soir, % ; attributs : `advice`, son explication (`explanation`), le prochain voyage (`trip`) et l'énergie quotidienne de la voiture (`daily_energy`) |
| Brancher la voiture ce soir (binaire) | actif quand le conseil de ce soir vaut une charge (au moins la charge minimale de la voiture) et que la voiture n'est pas déjà branchée |
| Recharge solaire de la voiture demain | énergie que la voiture peut prendre au surplus de demain, kWh ; attributs : fenêtre `start` et `end`, énergie revendue sans la voiture (`sold_energy`), part minimale de la puissance de la voiture que le surplus doit couvrir (`min_share`), % |
| Consommation en heures pleines de la veille | mesurée sur le dernier jour Tempo écoulé, kWh ; attributs : `day`, `color`, la prévision (`forecast`) figée au début de sa nuit, l'écart (`error` : prévision − mesure), l'écart moyen absolu (`mean_abs_error`) sur les 14 derniers jours examinés |
| Batterie la nuit dernière | le plan face à la batterie pendant la dernière nuit, examinée peu après la fin des heures creuses (attribut `day` : le jour Tempo qui la suit) : `agreed_charge`, `agreed_idle`, `planner_only`, `battery_only` ou `charge_spent` (une hausse de 5 points ou plus compte comme une charge ; `charge_spent` : la charge prévue a été faite, mais la batterie finit la nuit à moins de 5 points de son niveau de départ) ; attributs : les niveaux au début, au plus haut et à la fin, et le taux d'accord (`agreement`) sur les 14 dernières nuits |
| Charge de la voiture la nuit dernière | énergie prise au réseau par la voiture pendant la dernière nuit, examinée peu après la fin des heures creuses, kWh (d'après son niveau et sa capacité) ; attributs : début et fin réels (`start`, `end`, d'après l'entité de charge de la voiture), niveaux, début, fin et énergie prévus, et le décalage du début (`start_offset`) en minutes |
| Couleurs bien prévues | part des 30 derniers jours Tempo dont la couleur était bien prévue la veille, % (voir *Couleurs probables*), inconnue avant 7 jours examinés ; attributs : jours examinés (`days`), bien prévus (`right`), par couleur réelle (`blue`, `white`, `red` : `days` et `right`), les jours laissés de côté parce qu'ils ne pouvaient être que bleus (`only_blue`) et les jours mal prévus (`misses` : `day`, `forecast`, `color`) |
| Pointe de la nuit | somme des charges planifiées à leur plus haut, kW |
| Couleur Tempo du jour / de demain | quand les couleurs sont lues chez RTE : `blue`/`white`/`red`, inconnue tant que RTE ne l'a pas donnée ; attribut `date`, le jour Tempo de la couleur |
| Jours rouges / blancs restants | quand les couleurs sont lues chez RTE : ce qu'il reste dans l'année Tempo, demain compris dès que sa couleur est connue |
| Prochain jour rouge | date du prochain jour rouge connu, aujourd'hui compris : par sa couleur Tempo, ou deux jours à l'avance par les signaux PP de RTE ; attributs : `source` (`tempo` ou `pp`) et les signaux PP reçus (`pp_signals`) |
| Couleur probable J+1 à J+6 | la couleur probable du jour Tempo, un capteur par écart (voir *Couleurs probables*) : `blue`/`white`/`red`, `unknown` au-delà de la prévision ; J+1 passe à la couleur publiée dès que RTE la donne. Attributs : `day`, `source` (`rte`, `weather`, `pp` ou `rte_published`), la valeur lue (`value` : consommation nette en GW, ou température moyenne en °C moins l'écart local) et les seuils blanc et rouge du jour (`white_threshold`, `red_threshold`, vides quand la couleur n'est pas possible ce jour-là). Enregistrés par l'historique, ils disent après coup ce qui était attendu tant de jours à l'avance |

## Délestage

Les appareils ajoutés sont délestés les jours de leurs couleurs (rouge par
défaut, blanc aussi si vous voulez), en heures pleines ou toute la journée
Tempo. Il faut l'entité de la couleur du jour. Chaque appareil a un
comportement :

- **Coupé** : éteint (`light`, `switch`, `fan`, `input_boolean`, `climate`,
  `water_heater`, `humidifier`, `media_player`), puis rallumé ensuite s'il
  l'était. Rallumé par quelqu'un pendant le délestage, il est recoupé, avec une
  notification : coupez son interrupteur de délestage pour le garder allumé.
- **Mode réduit** : une option, un preset ou un mode est imposé (`select`,
  `input_select`, preset de `climate`, `water_heater`), le précédent remis
  ensuite.
- **Alerte seulement** : pour ce qui ne se pilote pas, comme une voiture. Un
  capteur d'état ou de puissance dit quand il fonctionne (un nombre au-dessus de
  50 W, ou `on`, ou les états que vous donnez) ; une notification part quand il
  se met en route pendant le délestage.

**Réserve basse** (facultatif) : un capteur et un seuil, par exemple le niveau
d'un ballon d'eau chaude. Dès que le capteur est au seuil ou en dessous,
l'appareil n'est plus délesté par sa couleur, et ne l'est plus jusqu'à la fin
de ce délestage, même si le capteur remonte entre-temps : le ballon chauffe une
fois au lieu de s'arrêter à chaque palier. Un capteur indisponible ne rend rien.
Exemple : une pompe à chaleur d'eau chaude en mode `Off` les heures pleines
rouges, sauf si son ballon tombe à 25 %.

**Reprise anticipée sur batterie** (facultatif, pour un délestage en heures
pleines) : le soir d'un délestage, l'appareil revient avant 22 h dès que la
batterie peut le couvrir jusqu'aux heures creuses. Chaque minute, à partir de 17
h (réglable), Tempo Planner compare ce que la batterie peut encore donner
au-dessus de sa réserve avec ce que demandent, jusqu'à la fin des heures
pleines, le fond de la maison (sa consommation actuelle, moins les appareils
déjà repris) et l'appareil (la puissance *une fois relancé*, par exemple 2,2 kW
pour une pompe à chaleur qui remonte de 19 à 21 °C), plus une marge (1 kWh).
Couvert pendant 10 min, l'appareil est relancé, s'il passe aussi par l'onduleur.
Il est délesté à nouveau si la batterie ne le couvre plus (marge consommée) ou
si la maison tire du réseau au-delà de 0,5 kW, pendant 5 min ; il ne revient
alors plus de la soirée. Ce soutirage se lit sur la *puissance du réseau pour le
graphique et la reprise anticipée* si elle est donnée : la puissance apparente
du Linky reste à plusieurs centaines de VA même quand la batterie couvre la
maison. Les appareils reviennent un par un, le plus prioritaire d'abord. Il faut
le niveau de la batterie (carte *Batterie*) et la *puissance de la maison*
(délestage en puissance). Par défaut, la reprise **observe** seulement :
l'onglet *Maintenant* (*Ce que la maison a appris*) dit à quelle heure elle
aurait relancé chaque appareil ; cochez *Piloter les appareils* une fois rassuré.

**Apprentissage de la maison et préchauffe** (facultatif, carte *Chauffage* de
l'onglet *Réglages*) : chaque nuit, Tempo Planner relit la veille dans les
statistiques à 5 minutes de l'enregistreur (gardées dix jours ; la première
nuit, il relit tous ces jours). Il lui faut les capteurs de température des
pièces (leur moyenne), la température extérieure, le chauffage parmi les
appareils avec son capteur de puissance, et la *puissance de la maison*. Il en
tire, sans modèle des murs, des moyennes glissantes des dernières mesures :

- à quelle vitesse la maison refroidit, chauffage à l'arrêt deux heures au
  moins, pour chaque degré d'écart avec l'extérieur (la première demi-heure et
  les moments où elle se réchauffe seule, au soleil, sont écartés) ;
- à quelle vitesse elle remonte quand le chauffage relance (+1 °C au moins en
  90 min), ce que le chauffage tire alors (selon la température extérieure) et
  les kWh par °C gagné ;
- la consommation de fond du soir, heure par heure, de 17 h à 22 h (la maison
  moins les appareils qui ont un capteur).

Les mesures atypiques (un soir de fête, un après-midi de soleil) sont écartées,
et une valeur ne sert qu'à partir de 5 mesures. La **reprise anticipée** s'en
sert alors à la place de la puissance déclarée du chauffage et de la
consommation du moment (qui grimpe quand on cuisine). La **préchauffe** monte,
la nuit d'avant un jour où le chauffage est délesté, les thermostats choisis à
la consigne qui garde la maison au-dessus de son plancher (19 °C) jusqu'à 22 h,
sans dépasser la consigne la plus haute (22 °C) ; elle démarre juste assez tôt
pour l'atteindre à 6 h, jamais avant l'heure réglée (après la chauffe du
ballon, par exemple), et remet les consignes à 6 h (sauf celles changées à la
main entre-temps). Inutile un jour doux, elle ne démarre pas. Elle aussi
**observe** d'abord : cochez *Piloter les thermostats* une fois rassuré. Pour
que ses relances servent à l'apprentissage, montez les thermostats de toutes
les pièces suivies.

La carte *Ce que la maison a appris* de l'onglet *Maintenant* montre ces valeurs
avec leur nombre de mesures, la préchauffe de la nuit et la reprise anticipée ;
les réglages restent dans l'onglet *Réglages*.

Dès que l'apprentissage suffit (5 mesures de refroidissement et de relance pour
la préchauffe ; 5 soirs, et la puissance du chauffage s'il revient en avance,
pour la reprise anticipée), Tempo Planner **propose de passer au pilotage**
celle qui observe encore : une fois, en journée (9 h-21 h), aux destinataires
des notifications. Sur un téléphone (`notify.mobile_app_…`), la notification
porte les boutons *Activer* et *Non merci* ; ailleurs, elle renvoie au panneau,
où un bandeau de l'onglet *Maintenant* offre les mêmes boutons. *Non merci* ne
la propose plus.

**Plannings par couleur** (facultatif, pas pour les alertes) : une entité
`schedule` par couleur. Un jour de cette couleur, l'appareil est allumé (ou mis
dans son mode normal, comme `Confort`) quand le planning s'active, et éteint (ou
réduit) quand il se désactive ; le planning du jour s'applique aussi au
changement de jour Tempo, à 6 h. Entre ces changements, une modification à la
main est respectée. Une couleur sans planning laisse l'appareil tranquille ; le
délestage passe toujours avant, et quand il finit, le planning dit ce que fait
l'appareil ensuite. L'interrupteur de l'appareil coupe aussi ses plannings.

**Redémarrage, désactivation, suppression** : après un redémarrage de Home
Assistant ou un rechargement de l'intégration, un appareil délesté le reste et
est repris là où il en était. Quand l'intégration est désactivée ou supprimée,
plus rien ne le reprendrait : chaque appareil délesté est rendu tel qu'il était
avant le délestage.

**Délestage en puissance** (facultatif) : d'après un capteur de la puissance
tirée du réseau, deux seuils gardent la maison sous son abonnement. Le Linky
coupe quand sa puissance **apparente** (en VA) dépasse l'abonnement (en kVA) :
avec un module TIC, sa *puissance apparente*
(`sensor.teleinfo_…_puissance_apparente` de l'intégration Teleinfo) est la
mesure la plus proche de ce qui fait disjoncter, et les seuils se lisent alors
en kVA. Une pince, en W, convient aussi ; elle mesure la puissance active, un
peu en dessous de l'apparente. Le compteur en mode historique ne voit pas
l'énergie revendue : sa courbe ne passe jamais sous zéro. *Puissance du réseau
pour le graphique et la reprise anticipée* garde alors une pince, qui la montre,
sans changer ce que lit le délestage en puissance. Au-dessus du **seuil souple**
(à ne pas dépasser si possible ; il peut changer selon la couleur et la période,
par exemple 3 kW en heures pleines rouges), les appareils sont délestés un par
un par priorité, après une temporisation (2 min par défaut), un mode réduit
étant une étape à lui seul ; les appareils marqués *seuil dur seulement* (la
charge d'une voiture) sont laissés tranquilles. Au-dessus du **seuil dur**
(celui de l'abonnement), autant qu'il faut sont délestés en quelques secondes,
d'après leur capteur de puissance ou leur puissance déclarée. Ils reviennent un
par un, le dernier d'abord, quand la puissance plus la leur reste un moment sous
le seuil souple, avec une marge (5 min par défaut). Les appareils en alerte
seulement ne peuvent pas être délestés en puissance ; un appareil délesté en
puissance quand commence un jour rouge passe au délestage tarifaire. Entités :
*Délestage en puissance* (interrupteur), *Marge de puissance* (kW avant le seuil
souple) et *Niveau de délestage* (`none`, `soft`, `hard`).

Un appareil délesté peut consommer encore, en mode éco par exemple : le panneau
et la carte disent s'il *consomme* (au-dessus de son seuil de marche, 50 W par
défaut) ou non, d'après son capteur de puissance. Si plusieurs appareils ont le
même capteur (le chauffage et l'eau chaude d'une pompe à chaleur), ils le disent
aussi : ce compteur ne sait pas lequel des deux tire. Sa puissance n'est alors
comptée qu'une fois dans les calculs et le graphique, et au-dessus du seuil dur
Tempo Planner en déleste un, puis mesure de nouveau avant de continuer. Un *appoint électrique*
mesuré à part (`backup_entity`) est signalé dès qu'il chauffe pendant un
délestage.

Le bouton *Carte Énergie* du panneau ramène au tableau de bord où la [carte
Tempo Planner](https://github.com/Aarklendoia/ha-tempo-planner-card) a été
affichée en dernier dans ce navigateur ; la carte a le bouton inverse.

L'onglet *Appareils* du panneau montre la puissance face aux seuils et l'ordre
de délestage (monter / descendre), et permet d'ajouter, modifier, supprimer et
activer ou non le délestage de chaque appareil ; les seuils se règlent dans
l'onglet *Réglages*. L'onglet *Maintenant* trace les 6 ou 24 dernières heures :
la puissance tirée du réseau, les seuils, la puissance de chaque appareil
empilée, la puissance évitée par le délestage (hachurée, au-dessus de la courbe
du réseau) et une ligne par appareil avec ses périodes de délestage. Avec un
capteur de *puissance de la maison* dans la carte *Maison et puissance*, le
graphique trace aussi ce que consomme la maison : l'écart avec le réseau, c'est
ce que fournissent la batterie et les panneaux solaires ou, quand le réseau
donne plus, la charge de la batterie.

Les autres appareils du tableau Énergie de Home Assistant qui ont un capteur de
puissance sont tracés en pointillés, sous le graphique : de quoi repérer ce qui
consomme sans être délesté. Ceux qui ont tiré au moins 0,3 kW sur la période
sont affichés d'emblée ; un clic sur leur nom les affiche ou les masque (le
choix est gardé par le navigateur), et le bouton ➕ ouvre le formulaire d'un
nouvel appareil, avec son nom et son capteur de puissance : il reste à choisir
ce qui le coupe.

À 6 h, la couleur actuelle de RTE Tempo a quelques secondes de retard : la
couleur annoncée la veille sert jusqu'à ce qu'elle suive. Jour Tempo passe au
jour suivant à 6 h depuis sa version 1.0.3 ; avant, il y passait dès minuit, et
de minuit à 6 h sa couleur d'aujourd'hui était déjà celle du jour Tempo à venir.
Dans les deux cas, son attribut `date` dit de quel jour est la couleur : le
planificateur s'y fie, et une couleur du jour à venir compte comme la couleur de
demain, la nuit gardant la couleur de son jour.

Le délestage en cours est conservé au redémarrage.

| Entité | Valeur |
| --- | --- |
| Délester *appareil* (interrupteur) | si l'appareil peut être délesté |
| *Appareil* délesté (binaire) | actif pendant le délestage ; pour un appareil en alerte seulement, actif quand il fonctionne alors qu'il ne devrait pas ; attributs : `reason` (`tariff` ou `power`), `until`, `behaviour`, `appliance_entity`, `power_entity`, `power_shared` (les autres appareils du même capteur), `backup_entity`, `running_above` |
| Appareils délestés | combien d'appareils sont délestés (sans ceux en alerte seulement, juste surveillés) ; attribut : la liste |

## Énergie

L'onglet *Énergie* totalise chaque couleur et période. L'énergie est celle
soutirée au réseau selon le tableau de bord Énergie de Home Assistant, ce qui
est facturé ; à défaut, le compteur d'énergie de la maison des réglages. Chaque
heure compte dans la couleur de son jour Tempo et dans sa période, aux prix
actuels. L'année Tempo commence le 1er septembre.

Les onglets *Énergie* et *Usages* comptent, comme la carte de l'énergie du
jour, en **jour Tempo** ou en **jour civil**, au choix dans leur barre de
navigation ; le choix vaut pour les trois et le navigateur le garde. En jour
civil, de minuit à minuit, les chiffres se comparent directement à ceux
d'Enedis ou de l'application EDF : la fin de la nuit, de minuit à la fin des
heures creuses, compte dans les heures creuses de la couleur de la veille, et le
graphique d'un jour va de 00:00 à 24:00.

Avec le solaire et une batterie dans le tableau de bord Énergie, les barres et
les totaux ajoutent ce qu'ils ont fourni et ce qu'ils ont fait économiser :

- le **solaire** consommé directement : l'achat évité, au prix de l'heure ;
- la **batterie** : l'achat évité quand elle rend de l'énergie, moins ce qu'a
  coûté sa charge sur le réseau (le prix du réseau à cette heure-là, rendement
  compris) ; une charge solaire n'a rien coûté ;
- l'**énergie revendue**, au prix de revente ;
- la **vente perdue**, à part et en petit : le solaire consommé plutôt que
  revendu, directement ou par la batterie, au prix de revente. Rien n'a été
  payé ; c'est ce que ce solaire aurait rapporté s'il avait été vendu.
- le **délestage**, estimé : ce que chaque appareil consommait l'heure avant le
  délestage (sa puissance réglée sans capteur), moins ce qu'il consommait encore
  pendant, au prix de chaque heure délestée. Un appareil qui rattrape ensuite
  consomme quand même cette énergie. Le délesteur garde pour cela un journal de
  ses délestages (400 jours), complété avant lui par l'historique de Home
  Assistant.

Les barres et le bilan distinguent ce qui a chargé la voiture (le compteur
d'énergie de la borne des réglages) et la batterie, hachurés sur la couleur de
la tranche.

**Ce qui a été payé** : les appareils et les usages sont comptés à ce qui a été
payé. Chaque heure, l'énergie d'un appareil vient du réseau, de la batterie et
du solaire dans les mêmes proportions que celle de la maison. Si à 18 h la
maison a pris 10 % au réseau, 80 % à la batterie et 10 % au solaire, un four de
1 kWh compte 0,1 kWh au tarif de l'heure, 0,8 kWh au prix qu'a coûté la charge
de la batterie sur le réseau, et 0,1 kWh de solaire pour rien. La vente perdue
(ces 0,1 kWh de solaire, plus la part de la batterie chargée au solaire, au prix
de revente) est indiquée à part.

**Ce qui a consommé** : la carte *Énergie du jour* et l'onglet *Énergie*, sur
une journée, listent les appareils du tableau de bord Énergie, du plus coûteux
au moins coûteux, avec leur énergie (réseau, batterie et solaire), ce qu'elle a
coûté et leur part de tout ce que la maison a consommé, batterie et solaire
compris. Un appareil inclus
dans un autre (*inclus dans*, dans le tableau de bord Énergie) s'affiche sous
lui, sans être compté deux fois ; *Non identifié* est ce que la maison a
consommé en plus de ses appareils mesurés. Les flèches de la carte *Énergie du
jour* remontent aux jours précédents ; *Détail* ouvre l'onglet *Énergie* sur le
jour affiché.

**Répartition des usages** : l'onglet *Usages*, sur un jour, une semaine ou un
mois, montre en anneau ce que chaque famille d'usages a consommé (cuisine,
chauffage et eau chaude, linge, loisirs, bureau et réseau, véhicule, autres), plus
*Non identifié*. Du centre vers le bord : la famille, ses heures creuses en
clair, ses heures pleines en foncé, chacune aux couleurs des jours Tempo. Plus un
sous-anneau est épais, plus sa part est grande. L'énergie de la batterie et du
solaire y a leurs couleurs à elles, celles de l'onglet *Énergie*, et le détail
donne la part de chaque source et la vente perdue. Le tout se lit en kWh ou en
euros, à ce qui a été payé. Survoler une part donne son détail ; cliquer dessus la
remplace par la répartition entre ses appareils (au doigt : un appui pour le
détail, un second pour l'ouvrir). L'œil de la légende écarte une famille, le
chauffage en hiver par exemple, et les parts sont recalculées sans elle. Les
familles sont proposées d'après le nom des appareils et se corrigent dans
l'onglet *Réglages*, carte *Familles d'usages*. Un appareil inclus dans un autre
est compté avec lui.

**Comparer avec la facture** : avec des *compteurs facturés* (onglet
*Réglages*), la carte *Énergie du jour* et l'onglet *Énergie* mettent côte à côte,
en heures creuses et en heures pleines, l'énergie calculée et celle des
compteurs facturés, et l'écart en kWh et en € (calculé moins facturé). Les deux
sont valorisés aux mêmes prix : l'écart ne montre que la différence de comptage.
Trois sources au choix :

- **sans matériel ni autre intégration**, un *jeton Conso API* : Tempo Planner
  lit lui-même chez Enedis les six registres Tempo du Linky (ce qu'EDF facture),
  par [Conso API](https://conso.boris.sh), une fois par jour. Donnez votre
  consentement sur le site de Conso API, puis collez le jeton qu'il donne dans la
  carte *Compteurs facturés*. Enedis relève les index à minuit et les donne le
  lendemain matin : l'énergie d'un jour est connue deux jours plus tard. Tempo
  Planner respecte les règles de Conso API : une requête par jour, à une heure
  tirée au hasard entre 8 h et 10 h, une seule nouvelle tentative en début
  d'après-midi si Enedis ne répond pas, jamais de relance au redémarrage. Les
  registres sont importés comme statistiques (`tempo_planner:linky_red_peak`…),
  utilisables aussi dans le tableau de bord Énergie. Enedis ne donne que des
  jours civils : les heures creuses d'un jour sont réparties entre la nuit qui le
  commence et la soirée qui le finit d'après la couleur des deux jours Tempo
  (exact en jours civils, à peu près en jours Tempo quand deux jours de même
  couleur se suivent). Un jeton refusé est signalé dans *Réparations* ;
- **sans matériel**, avec une autre intégration, la consommation qu'importe une source Enedis (ha-linky,
  MyElectricalData…), avec un jour de retard : un seul compteur, réparti selon
  les heures creuses réglées dans Tempo Planner, ou un compteur heures creuses et
  un compteur heures pleines s'ils arrivent séparés. Une statistique importée
  (`linky:…` par exemple) convient. Chaque heure prend la couleur de son jour
  Tempo. Seules les données horaires se comparent bien : un jour importé en une
  seule valeur journalière tombe sur sa première heure ;
- **avec un module TIC** sur la sortie client du Linky (ZLinky, PiTInfo…), ses
  six registres Tempo, chacun dans sa couleur et sa période : ce qu'EDF facture,
  en direct.

Les compteurs choisis passent avant le jeton Conso API, à partir de leur premier
jour complet ; les jours d'avant, et celui où ils commencent, sont comparés avec
Conso API. Une fois ces jours lus, le jeton peut être effacé : ils restent
comparés, avec les registres déjà importés.

Si le tableau de bord Énergie lit lui-même le Linky, l'énergie calculée et
l'énergie facturée viennent du même compteur et l'écart est toujours nul.
Indiquez alors un autre compteur du soutirage, une pince par exemple, dans
**Votre propre compteur réseau** (carte *Maison et puissance*) : l'onglet
*Énergie* le compte à la place de l'achat du tableau de bord.

Un jour que les compteurs facturés ne couvrent pas encore n'a pas de comparaison.

## Annonces

L'onglet *Annonces* annonce la couleur de demain, une fois par jour et par
couleur, avec les appareils délestés ce jour-là et, la veille d'un jour rouge,
un rappel de brancher la voiture si sa charge est sous un seuil (80 % par
défaut) :

- par **notification**, vers un ou plusieurs services `notify.*`, dès que la
  couleur de demain est connue (blanc et rouge par défaut) ;
- à la **voix**, avec `tts.speak` sur les enceintes choisies à l'heure choisie
  (19 h par défaut), seulement si quelqu'un est à la maison (`zone.home`), sauf
  avis contraire ; avec un volume, les enceintes y sont réglées pour l'annonce
  puis remises comme avant dès qu'elles ont fini (une minute au plus).

Avec les notifications et le rouge choisis, un jour rouge est aussi notifié dès
que RTE le signale jour de pointe, deux jours avant (« 🔴 Jour rouge mercredi »),
une seule fois. L'annonce de demain ajoute « Après-demain : jour rouge » quand
c'est le cas, même si la couleur de demain n'est pas de celles annoncées.

Le **bilan de fin de journée** est notifié aux mêmes destinataires à la fin des
heures pleines (22 h), pour les couleurs choisies (blanc et rouge par défaut),
une fois par jour : l'énergie tirée du réseau en heures pleines et son coût, ce
qu'ont économisé le solaire, la batterie et le délestage, et les trois appareils
qui ont le plus consommé en heures pleines (« 🔴 Jour rouge : 10,38 € en heures
pleines »). Redémarré pendant la nuit, Home Assistant l'envoie s'il manque.

*Essayer* annonce demain tout de suite (un jour rouge s'il n'est pas encore
connu) avec les réglages enregistrés ; pour le bilan, celui de la journée en
cours.

## Configuration

L'installation (voir [Démarrage rapide](#démarrage-rapide)) ne demande que les
couleurs Tempo ; tout le reste se règle dans
l'onglet *Réglages* du panneau (et *Reconfigurer* change les couleurs si le
panneau ne s'ouvre pas).

Laissées vides, les couleurs sont lues chez RTE par le planificateur lui-même,
sans autre intégration ni compte : il demande au site de RTE la couleur du jour
et celle de demain toutes les 15 minutes jusqu'à ce que celle de demain soit
connue, et une fois par jour toutes les couleurs de la saison, dont il compte
les jours restants. Il crée alors ses propres capteurs (voir *Capteurs*) et
garde les dernières couleurs reçues quand RTE ne répond pas. Ces adresses sont
celles du site de RTE et ne sont pas documentées : rien ne garantit qu'elles
restent, et RTE peut les changer sans prévenir. Quand RTE ne répond plus depuis
une heure, une alerte le dit dans Réparations ; si cela dure, choisissez les
entités d'une autre intégration.

Sinon, la couleur de demain peut venir de n'importe quel capteur qui vaut `Bleu`/`Blanc`/`Rouge` ou `blue`/`white`/`red` (la casse
n'importe pas), comme la prochaine couleur de l'intégration
[RTE Tempo](https://github.com/hekmon/rtetempo) ou la couleur de demain de
[Jour Tempo](https://github.com/jourtempo/ha-jourtempo)
(`sensor.jourtempo_couleur_demain`). Sans la couleur du jour (la couleur
actuelle de RTE Tempo, ou `sensor.jourtempo_couleur_aujourdhui`), la nuit est
comptée comme blanche et le délestage ne fonctionne pas. Quand la couleur du
jour vient de l'une de ces deux intégrations, les jours rouges et blancs
restants sont les siens.

RTE Tempo interroge RTE directement : la couleur de demain y arrive dès le début
de matinée. Jour Tempo relaie le site jourtempo.fr, qui relève RTE quelques fois
par jour : la couleur de demain n'y arrive qu'en fin de matinée (avant 13 h,
selon le site). Pour décider tôt, préférez RTE Tempo.

### Période tarifaire du Linky

Avec un module TIC sur le Linky, choisissez sa **période tarifaire en cours**
(carte *Tempo* de l'onglet *Réglages*) : celle de l'intégration Teleinfo
(`peak_blue_day`, `off_peak_red_day`…) ou le code du compteur (`HPJB`, `HCJR`…).
La couleur du jour est alors celle que le compteur facture ; celle de RTE ou de
l'entité choisie prend le relais quand le compteur n'est pas lu, ou tant qu'il
n'a pas basculé à 6 h. Le compteur ne remplace ni la couleur de demain, ni les
heures creuses réglées dans Tempo Planner.

### Signaux PP

Depuis le 1er novembre 2026, les jours rouges Tempo sont les jours de pointe
(PP) du mécanisme de capacité de RTE. RTE les signale l'avant-veille vers midi
(la veille à 19 h au plus tard), alors que la couleur Tempo n'arrive que la
veille. Le planificateur lit ces signaux sur l'API publique de RTE
(`services-rte.com/api/public/signalsPp`, sans compte), toutes les 30 minutes
jusqu'à connaître le surlendemain, quelle que soit la source des couleurs :

- un jour PP est rouge tant que sa couleur Tempo n'est pas publiée : pour le
  plan de la nuit, le délestage et les annonces ;
- un jour signalé sans PP n'est que « pas rouge » : sa couleur reste inconnue
  jusqu'à la couleur Tempo (le panneau l'affiche *Pas rouge*) ;
- la couleur Tempo, une fois connue, l'emporte toujours.

### Couleurs probables

Avec une **prévision météo** (une entité `weather` qui donne une prévision
quotidienne), le panneau estime la couleur des six prochains jours dont RTE n'a
pas encore donné la couleur : *Blanc probable*, et en pointillés dans le
calendrier. Ce n'est qu'une estimation, affichée à part : le plan de la nuit,
le délestage et les annonces n'en tiennent pas compte.

RTE choisit la couleur d'après la consommation de la France, qui suit la
température : plus il fait froid, plus le blanc, puis le rouge, sont probables.
Le seuil de chaque couleur monte au fil de la saison et avec les jours qui
restent à placer, comme dans la méthode de RTE, et les règles du calendrier
s'appliquent (pas de rouge le week-end, les jours fériés ni hors de novembre à
mars ; le dimanche toujours bleu). Un signal PP l'emporte : rouge s'il est
signalé, pas rouge sinon. Chaque jour estimé use un jour de sa couleur pour les
suivants.

Les seuils ont été calés sur les saisons 2022-2023 à 2025-2026, d'après la
température moyenne de dix grandes villes : sur une saison laissée de côté,
environ **quatre jours d'hiver sur cinq** tombent juste quand la température est
connue (trois sur cinq en annonçant toujours bleu). Une prévision à plusieurs
jours se trompe davantage. L'**écart de température local** corrige la
prévision d'un lieu plus chaud ou plus froid que la moyenne de la France en
hiver : environ +1 °C dans l'Ouest, -1 °C dans le Nord-Est, -2 °C en montagne.

**Avec la prévision de consommation de RTE** (facultatif), l'estimation part de
ce que RTE regarde vraiment : la **consommation nette** de la France, la
consommation moins la production éolienne et solaire. RTE prévoit la
consommation jusqu'à neuf jours, mais l'éolien seulement pour le lendemain, dont
la couleur est déjà connue : la production éolienne est donc estimée d'après le
vent moyen prévu dans les dix mêmes grandes villes, lu sur
[Open-Meteo](https://open-meteo.com) (gratuit, sans clé ; seules les
coordonnées de ces villes sont envoyées). Calée de la même façon sur les
chiffres d'éCO2mix, elle tombe juste environ **83 % des jours d'hiver** au lieu
de 78 % pour la température, sur les mêmes saisons laissées de côté. Le gain
vient de l'éolien (un jour froid et venteux reste souvent bleu), et l'écart de
température local ne sert plus pour ces jours-là.

Il faut un compte gratuit sur [data.rte-france.com](https://data.rte-france.com) :
créez une application, abonnez-la à l'API **Consumption**, puis copiez son
**ID client** et son **ID secret** dans la carte Tempo des réglages. Le secret n'est jamais réaffiché ; laissé vide, celui
enregistré est gardé. Le planificateur interroge RTE une fois par heure ; si RTE
refuse les identifiants ou ne répond pas, il le dit une fois dans le journal et
garde la météo. Un refus le dit aussi tout de suite dans Réparations, une panne
au bout d'une heure. L'infobulle d'une couleur probable dit d'où elle vient.

Le planificateur **retient** les couleurs probables de chaque jour, une entrée
par changement de couleur ou de source, pendant 30 jours : dans le calendrier,
l'infobulle d'un jour les donne après sa couleur, par exemple *lundi 21
décembre : Rouge — prévu blanc dès le 16/12, rouge dès le 20/12*. De quoi juger
après coup la fiabilité de la prévision.

Le capteur **Couleurs bien prévues** le fait chez vous, sur vos propres jours :
la part des 30 derniers jours Tempo dont la couleur était bien prévue la veille.
La prévision comparée est la dernière du modèle (consommation de RTE ou météo)
avant 6 h la veille, avant que RTE ne publie la couleur ; un signal PP ou la
couleur publiée, c'est RTE qui le dit, pas une prévision. Un jour qui ne
pouvait être que bleu n'est pas compté : un dimanche, ou un jour sans rouge
possible (hors novembre – mars, le week-end, un jour férié) quand il ne reste
plus de jours blancs dans l'année Tempo. Prévu bleu, il serait juste par les
seules règles du calendrier. Un samedi d'avril compte donc tant qu'il reste des
jours blancs, un dimanche de juillet jamais. Le capteur reste inconnu tant
qu'il n'y a pas 7 jours examinés.

Les autres entités sont facultatives : la prévision solaire de demain et
l'heure de son pic (Forecast.Solar, Solcast…), les niveaux de charge de la
batterie et de la voiture, le branchement et la charge de la voiture, son
objectif de charge, le compteur d'énergie de la maison, celui de la borne, et
les six tarifs Tempo en €/kWh (sans eux, des tarifs par défaut servent).

Avec un **compteur d'énergie de la maison** (un capteur d'énergie de ce que
consomme la maison, avec statistiques à long terme ; pas le soutirage réseau,
qui retranche déjà le solaire et la batterie), la consommation en heures pleines
est apprise de l'historique : la moyenne des 14 derniers jours (réglable) **de
la couleur de demain** dont les heures pleines sont toutes enregistrées, lue une
fois par jour. Tant que moins de 3 jours de cette couleur sont connus, ce sont
les jours les plus récents, toutes couleurs confondues. La couleur de chaque
jour vient de l'entité de la couleur du jour : le planificateur la retient de
jour en jour, et reprend les premiers jours dans l'historique de Home Assistant.
Sans compteur, ou tant qu'aucun jour complet n'est enregistré, le réglage
s'applique.

Quand le compteur de la maison mesure tout le tableau électrique, la borne de la
voiture en fait partie. Indiquez le **compteur d'énergie de la borne** (avec
statistiques à long terme) : sa consommation est retirée de l'historique de la
maison, heure par heure, et une charge au soleil en heures pleines ne compte
plus comme consommation de la maison.

### Alertes dans Réparations

Le planificateur garde des entités et des services de notification dans ses
réglages, et pilote des appareils. Quand l'un d'eux lui manque, il le dit dans
**Paramètres → Réparations** au lieu de s'arrêter en silence :

- une entité ou un service de notification d'un réglage qui n'existe plus (une
  intégration l'a recréé sous un autre identifiant, par exemple) : dans les
  réglages, un appareil délesté actif ou les annonces actives. La vérification
  attend la fin du démarrage de Home Assistant, puis suit les entités supprimées
  ou renommées, les services qui vont et viennent, et chaque enregistrement ;
- un appareil qui n'a pas pu être délesté ou rendu, une annonce ou une
  notification qui n'est pas partie, un départ différé du lave-vaisselle qui n'a
  pas pu être réglé, une charge de la batterie que l'appareil ne suit pas (ou
  dont la puissance est dans une unité inconnue) ;
- des réglages enregistrés illisibles, ignorés (un appareil, le délestage en
  puissance, les annonces) ;
- une source de RTE qui ne répond plus depuis une heure : les couleurs Tempo
  (quand le planificateur les lit lui-même), les signaux PP, les prévisions de
  consommation ; ou les identifiants de data.rte-france.com refusés, dit tout de
  suite. Elle disparaît à la prochaine réponse de RTE.
- la couleur de demain toujours inconnue pendant les heures creuses : ni RTE (ou
  l'entité choisie) ni un signal PP ne l'ont donnée, et la nuit est planifiée
  comme avant un jour blanc. L'alerte se lève au début des heures creuses (ou au
  démarrage, la nuit) et disparaît dès que la couleur arrive, ou à la fin des
  heures creuses.

Chaque alerte disparaît d'elle-même dès que le problème est réglé : le réglage
désigne de nouveau une entité qui existe, l'appel suivant passe, ou le réglage
est enregistré de nouveau. Un appareil illisible n'est plus enregistré : son
alerte reste jusqu'à ce qu'il soit ajouté de nouveau, ou qu'elle soit ignorée.

## Stabilité des entités

Les identifiants des entités (`sensor.tempo_planner_…`) ne changent pas d'une
version à l'autre : vos automatisations, tableaux de bord et historiques les
gardent. Renommer une entité dans Home Assistant reste possible et survit aux
mises à jour. Une entité ne disparaît que pour une raison que vous avez donnée :
un appareil retiré du délestage emporte ses deux entités, et choisir l'entité de
couleur d'une autre intégration retire les capteurs de couleur lus chez RTE.
Une version qui devrait malgré tout changer ou retirer une entité le dirait en
tête de son journal des modifications, comme changement incompatible.

## Pour aller plus loin

- [Commandes WebSocket](docs/websocket.md) : ce que le panneau demande à
  l'intégration, utilisable ailleurs ;
- [Développement et versions](docs/development.md) : tests, publication des
  versions.

---

## English

**Quick start**: install it (below), add the integration and leave the colours
empty: they are read from RTE without any account, and the panel shows them
with the days left and a calendar. Then give the *Settings* tab what you have
(battery and car levels, solar forecast, house meter, prices, weather), or let
the setup wizard that opens with the panel the first time walk you through it,
filled in with what it recognises in your integrations: the plan
is exposed as sensors and only observes, and the *Plan reliability* card of the
*Now* tab tells after a week or two how right it was. Only then hand it
appliances to shed, the battery's grid charge or the dishwasher's delayed start.
Entity ids do not change between versions.

**Tempo Planner** is a Home Assistant integration for the French EDF **Tempo**
tariff (blue, white and red days, off-peak hours 22:00–06:00). Each evening it
plans the night: when to charge the home battery from the grid (only when the
saving beats the battery's wear), how far to charge the car (with a recommended
target that accounts for trips), how much the car can take from tomorrow's
solar surplus, and when the dishwasher should run, whose delayed start it can
set. It sheds the appliances you choose on red days or above power thresholds
(a hot water heat pump can be handed back for the day once its tank runs low),
announces tomorrow's colour by notification and voice, and totals the energy and
its cost by colour and period, with what solar, the battery and the shedding
saved. Devices and uses are counted at what was paid: each hour, a device's
energy comes from the grid, the battery and solar as the house's did; the grid at
the hour's price, the battery at what its grid charge cost, solar for nothing,
and the sale that solar gave up is shown apart.

The plan is exposed as sensors and controls nothing; only the load shedding,
the dishwasher's delayed start and the battery's grid charge act, on the
appliances you give them. The battery's charge ends with the off-peak hours, so
that it is not given back to the house during the night. Give the *Home battery*
card a grid charge to drive (anything that turns on and off, such as an EcoFlow
PowerOcean charging window from the [powerocean](https://github.com/niltrip/powerocean)
integration, in self-powered mode, or an `input_boolean` your own automation
follows) and, optionally, its power (a number in W or kW): the charge is then
switched on in the night's slot, spread at just the power that reaches the target
at 06:00, and off at the target.

Install it from the Marketplace (*Settings → Marketplace*, Home Assistant
2026.11 or later; *Add from link* with
`https://github.com/Aarklendoia/ha-tempo-planner` until it is in the catalog) or,
before 2026.11, from HACS as a custom repository (category *Integration*), then
add the integration: setting up asks only for the Tempo colours (for
example from the [RTE Tempo](https://github.com/hekmon/rtetempo) or
[Jour Tempo](https://github.com/jourtempo/ha-jourtempo) integration; when
today's colour comes from one of them, its red and white days left are used
too). Left empty, the colours are read from RTE by the planner itself, without
any other integration or account: it then has its own colour and days left
sensors. These are the endpoints RTE's website reads, not documented ones.
With a TIC module on the Linky, its current tariff period (the Teleinfo
integration's, or the meter's own `HPJB`, `HCJR`…) can give today's colour as
billed, the announced one taking over when the meter is not read.
RTE Tempo gets tomorrow's colour early in the morning; Jour Tempo
only by late morning. Jour Tempo moves to the next day at 06:00 since its
1.0.3, and at midnight before: its `date` attribute tells which day a colour is
for, and the planner uses it, so both work.
Since November 2026 the red days are RTE's peak (PP) days, which RTE signals two
days ahead: the planner reads these signals too, treats a PP day as red until
its Tempo colour is out, shows the day after tomorrow, notifies a red day as soon
as it is signalled and has a *Next red day* sensor.
With a weather entity, the panel also shows the probable colour of the next six
days RTE has not given yet, from the daily temperature forecast, the days left
and the calendar rules (fitted on four past seasons: about four winter days in
five right when the temperature is known). It is only shown: the plan does not
use it. With the client ID and secret of a free data.rte-france.com application
subscribed to the Consumption API, it uses RTE's consumption forecast instead,
less the wind production expected from the mean wind forecast of ten large
cities (Open-Meteo, no key): about 83 % right against 78 %.
The *Probable colour D+1* to *D+6* sensors record these colours, with their
source, the value read and the day's thresholds; the planner keeps each day's
forecasts for 30 days, one entry per change, and the calendar's tooltip of a day
lists them after its colour, to check the forecast afterwards. The *Colours
forecast right* sensor (also in the panel's *Plan reliability* card, with the
last peak hours and the battery and car last night against the plan) gives the share of the last 30 Tempo days whose colour
the model forecast right the day before, before RTE published it; a day that
could only be blue (a Sunday, or no red nor white day left for it) is left out.
When an entity or a notify service of its settings disappears, or an appliance,
an announcement, the dishwasher's delayed start or the battery's grid charge fails, or tomorrow's colour is
still unknown in the off-peak hours, it says so in *Settings → Repairs*; the
issue goes once it is fixed.
The power chart also draws, dashed, the Energy dashboard's other devices that
have a power sensor, to spot what draws power without being shed; one click
starts a new appliance from it. The energy of the day, today or a past one, counted as a Tempo day or as a
calendar day (midnight to midnight, as Enedis counts it; the same choice holds in the
Energy and Uses tabs, to compare with Enedis' figures), is broken down by device, and
an optional end-of-day notification sums up what the peak hours cost and what
used the most.
In the *Uses* tab, over a day, a week or a month, a ring shows what each family
of uses took (kitchen, heating, leisure…), in kWh or euros: from the centre, the
family, its off-peak hours (light) and its peak hours (dark), in the colours of
the Tempo days; the thicker, the more used. Hover a slice for its detail, click
it for its devices, leave a family out with the eye. The families are guessed from the
devices' names and corrected in the *Settings* tab.
With *billed meters* (the Linky's six Tempo registers read from Enedis once a
day with a [Conso API](https://conso.boris.sh) token, the consumption an Enedis
import gives, split by the off-peak hours, or the six registers read by a TIC
module), the energy card and tab
show the computed and the billed energy side by side, and the difference. The
meters set count from their first whole day, the Conso API token gives the days
before; once they are read, the token can be removed and they stay compared. When the Energy dashboard itself reads the Linky, set a grid meter of
your own, or the Linky is compared with itself.
Everything else is set in the **Tempo Planner** panel in the sidebar, *Settings*
tab. Every user sees the panel; users who are not admins get the *Now*, *Energy*
and *Uses* tabs only, read-only. The panel, the entities and their explanations are in
English as well as French.

## Licence

MIT
