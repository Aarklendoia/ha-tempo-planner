# Commandes WebSocket

*[Retour au README](../README.md)*

Le panneau s'appuie sur des commandes WebSocket (administrateurs), utilisables
aussi ailleurs :

- `tempo_planner/subscribe` : un instantané tout de suite, puis à chaque
  changement (il continue après un rechargement de l'intégration) ;
- `tempo_planner/settings/get`, et `tempo_planner/settings/save` avec
  `settings` (les clés à changer) : les réglages de l'intégration, leur
  formulaire et leurs valeurs ; enregistrer recharge l'intégration ;
- `tempo_planner/appliances/list`, `tempo_planner/appliances/save` avec un
  `appliance` (`name`, `entity_id`, `behaviour` : `off`/`reduced`/`alert`,
  `reduced_option`, `running_entity`, `running_above`, `running_states`,
  `colors`, `hours` : `peak`/`day`, `notify` comme `notify.mobile_app_phone`,
  `priority`, `power_entity`, `power_kw`, `backup_entity`, `enabled` ; avec son `id` pour le
  modifier) et `tempo_planner/appliances/delete` avec un `appliance_id` ;
- `tempo_planner/power/save` avec `power` : le délestage en puissance, et la reprise anticipée sur batterie (`early_*`) ;
- `tempo_planner/dishwasher/save` avec `dishwasher` (`enabled`,
  `trigger_entity`, `delay_entity`) : le départ différé du lave-vaisselle ;
- `tempo_planner/heating/save` avec `heating` (`enabled`, `indoor_entities`,
  `outdoor_entity`, `appliance_id`, `floor_c`, `preheat_enabled`,
  `preheat_act`, `preheat_entities`, `preheat_max_c`, `preheat_not_before`) :
  l'apprentissage de la maison et la préchauffe ; l'instantané donne sous
  `heating` ces réglages, le modèle appris (`model`), la préchauffe de la
  nuit (`preheat_status`) et ce qui peut passer au pilotage (`suggestions` :
  `preheat`, `early`) ;
- `tempo_planner/heating/suggestion` avec `suggestion` (`preheat` ou `early`)
  et `accept` : passe au pilotage ce qui était proposé, ou ne le propose plus ;
- `tempo_planner/setup/get` : l'assistant de configuration, s'il reste à
  faire (`pending`, aussi dans l'instantané sous `setup_pending`), s'il a été
  terminé ou mis de côté (`done`), les réglages encore à leur valeur par défaut
  (`unset`) et ce que les intégrations suggèrent (`suggestions`, par clé des
  réglages, plus `power_entity`, `house_entity` et `outdoor_entity`), et
  `tempo_planner/setup/finish` : il ne s'ouvre plus de lui-même ;
- `tempo_planner/announcements/save` avec `announcements` (`notify_enabled`,
  `notify_colors`, `notify_targets`, `voice_enabled`, `voice_colors`,
  `voice_time`, `tts_entity`, `media_players`, `voice_only_home`,
  `voice_volume`, `car_reminder_pct`, `summary_enabled`, `summary_colors`), et
  `tempo_planner/announcements/test` avec un `channel` (`notify`, `voice` ou
  `summary`) ;
- `tempo_planner/power/history` : la puissance des dernières heures, pour le
  graphique, avec celle des autres appareils du tableau Énergie (`devices`) ;
- `tempo_planner/energy/history` avec `first`, `last`, `hourly`, `devices` et
  `calendar` : l'énergie par jour Tempo ou civil (et par heure, et par appareil
  du tableau de bord Énergie), et celle des compteurs facturés
  (`billed_offpeak_kwh`…) pour les jours qu'ils couvrent.

L'instantané de `tempo_planner/subscribe` contient aussi `reliability` : les
examens que montre la carte *Fiabilité du plan* (couleurs bien prévues, heures
pleines, batterie et voiture la nuit dernière), chaque partie seulement quand
elle s'applique.
