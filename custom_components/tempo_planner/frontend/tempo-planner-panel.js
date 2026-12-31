// Tempo Planner panel: where the house stands now, and the sheddable appliances.
//
// Plain ES module, no build step: Lit is bundled next to it (lit.js). Home
// Assistant's own elements (ha-form, ha-icon, ha-menu-button) and theme
// variables keep it in line with the rest of the interface.

import { LitElement, html, svg, css, nothing } from "./lit.js";

// The next round number (1, 1.2, 1.5, 2… times a power of ten) at or above a value.
function niceCeil(value) {
  if (value <= 0) return 1;
  const power = 10 ** Math.floor(Math.log10(value));
  for (const step of [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) {
    if (value <= step * power + 1e-9) return step * power;
  }
  return 10 * power;
}

const TEXTS = {
  en: {
    now: "Now",
    appliances: "Appliances",
    today: "Today",
    tomorrow: "Tomorrow",
    day_after: "Day after",
    not_red: "Not red",
    pp_signalled: "Peak day signalled by RTE (PP): red before its Tempo colour is published.",
    pp_not_red: "RTE signals no peak day (PP): white or blue.",
    probable: "{color} likely",
    probable_help:
      "Estimated from the weather forecast, not yet given by RTE. About four winter days in five come out right.",
    probable_help_rte:
      "Estimated from RTE's forecast of the consumption, less the wind production expected from the wind forecast; not yet given by RTE. A little more often right than from the temperature.",
    blue: "Blue",
    white: "White",
    red: "Red",
    unknown: "Unknown",
    peak_until: "Peak hours until {time}",
    offpeak_until: "Off-peak hours until {time}",
    cal_previous: "Previous month",
    cal_next: "Next month",
    cal_day: "{date}: {color}",
    cal_probable: "{date}: {color} likely, from the weather forecast",
    cal_probable_rte: "{date}: {color} likely, from RTE's consumption forecast",
    cal_forecast: "{label} — forecast {steps}",
    cal_forecast_step: "{color} from {date}",
    shed_now: "Shed now",
    draws: "drawing {power}",
    draws_not: "not drawing",
    draws_shared: "{power} on a meter shared with {names}",
    draws_backup: "electric backup: {power}",
    open_card: "Energy card",
    learnt_title: "What the house has learnt",
    learnt_moved: "What the house has learnt and tonight's preheat are in the Now tab.",
    nothing_shed: "No appliance is shed.",
    no_today_color:
      "Load shedding needs today's colour: set it in the integration's options.",
    until: "until {time}",
    reason_tariff: "tariff",
    reason_power: "power",
    add: "Add an appliance",
    edit: "Edit",
    delete: "Delete",
    save: "Save",
    cancel: "Cancel",
    confirm_delete: "Delete {name}? It is released first if it is shed.",
    no_appliance: "No appliance yet. Add the ones that may be shed on red days.",
    shed: "Shed",
    enabled: "Load shedding on",
    disabled: "Load shedding off",
    behaviour_off: "Off",
    behaviour_reduced: "Reduced mode",
    behaviour_alert: "Alert only",
    hours_peak: "peak hours",
    hours_day: "whole Tempo day",
    option_hours_peak: "Peak hours",
    option_hours_day: "Whole Tempo day",
    priority: "priority {value}",
    new_appliance: "New appliance",
    field_name: "Name",
    field_entity_id: "Appliance",
    field_behaviour: "When shed",
    field_reduced_option: "Mode forced while shed",
    field_running_entity: "Tells when it runs (state or power sensor)",
    field_running_above: "Running above (W)",
    field_running_states: "Or in these states (comma separated)",
    field_colors: "Colours",
    field_hours: "Hours",
    field_notify: "Notify with",
    field_priority: "Priority (shed first when low)",
    field_power_entity: "Its power sensor",
    field_backup_entity: "The power sensor of its electric backup (optional, e.g. a heat pump's resistance)",
    field_power_kw: "Or its power (kW)",
    field_enabled: "Load shedding on",
    field_normal_option: "Mode while a schedule is on",
    field_schedule_blue: "Schedule on blue days",
    field_schedule_white: "Schedule on white days",
    field_schedule_red: "Schedule on red days",
    schedules_title: "Schedules by colour",
    schedules_help:
      "Optional. On a day of that colour the appliance is on (or in its normal mode) while the schedule is on, off (or reduced) otherwise, at each change of the schedule. Shedding wins over schedules.",
    schedules: "schedules: {colors}",
    power: "Power",
    field_hard_only: "Hard limit only (stopping it costs, like a car's charge)",
    hard_only: "hard limit only",
    field_keep_entity: "Not shed when this sensor is low (a hot water tank)",
    field_keep_at: "Low at or under",
    keep: "not shed at {entity} ≤ {value}",
    kept: "Handed back (low)",
    field_early_return: "Early return on the battery: back before the end of the peak hours once the battery covers it",
    field_early_kw: "What it draws once back (kW; its power otherwise)",
    early_detail: "early return",
    early_back: "Back on the battery",
    early_done: "battery too low",
    power_now: "Drawn from the grid",
    power_off: "Load shedding by power is off.",
    power_no_reading: "No reading from the power sensor.",
    level_none: "Under the limits",
    level_soft: "Over the soft limit",
    level_hard: "Over the hard limit",
    soft_limit: "Soft limit {value} kW",
    hard_limit: "Hard limit {value} kW",
    power_settings: "Settings",
    settings: "Settings",
    settings_tempo: "Tempo",
    settings_prices: "Prices (entities)",
    settings_house: "House and power",
    settings_shedding: "Load shedding",
    settings_battery: "Home battery",
    settings_car: "Car",
    settings_solar: "Solar",
    settings_dishwasher: "Dishwasher",
    settings_heating: "Heating: learning and preheat",
    heating_help:
      "Each night, the day before is read from the recorder (its 5-minute statistics, kept ten days): how fast the house cools with the heating off, how fast it heats up again and what the heating draws then, what the house uses in the evening. A value is used once 5 samples back it; until then the declared ones stand.",
    field_heating_enabled: "Learn the house",
    field_heating_indoor_entities: "Room temperatures (their mean)",
    field_heating_outdoor_entity: "Outdoor temperature",
    field_heating_appliance_id: "The heating, among the appliances (its power sensor)",
    heating_no_power: "{name}: no power sensor, give it one in the Appliances tab",
    field_heating_floor_c: "Floor while shed (°C, the reduced setpoint)",
    field_heating_preheat: "Preheat the night before a shed day",
    field_heating_preheat_enabled: "Preheat the night before",
    field_heating_preheat_act: "Drive the thermostats (otherwise it only tells what it would do)",
    field_heating_preheat_entities: "Thermostats to raise",
    field_heating_preheat_max_c: "Highest setpoint (°C)",
    field_heating_preheat_not_before: "Not before (after the hot water tank's heating, say)",
    heating_none: "Nothing learnt yet: the first night reads the days the recorder kept.",
    heating_days: "{days} days read, the last one {day}.",
    heating_cooling: "Cools by {value} °C an hour (20 °C inside, 5 °C outside)",
    heating_rate: "Heats up by {value} °C an hour",
    heating_kwh_per_c: "{value} kWh per °C gained",
    heating_draw: "Draws {value} kW once relaunched",
    heating_draw_now: "{value} kW at today's temperature",
    heating_evening: "Evening base load: {value} kWh from {from} to {to}",
    heating_used: "{n} samples",
    heating_not_yet: "{n} of 5 samples: not used yet",
    preheat_status_color: "Tonight: no preheat, the next day is not shed.",
    preheat_status_mild: "Tonight: no preheat needed, the house keeps above {floor} °C until the end of the peak hours.",
    preheat_status_setpoint: "Preheat: no thermostat's setpoint can be read.",
    preheat_status_planned: "Tonight: preheat to {target} °C from {start}.",
    preheat_status_started: "Preheat to {target} °C since {start}.",
    preheat_status_would: "Observation: the preheat to {target} °C would have started at {start}.",
    preheat_status_restored: "Preheat over: the setpoints were put back at {time}.",
    suggest_preheat:
      "Learning is enough: the preheat can now set the thermostats itself the night before a shed day.",
    suggest_early: "Learning is enough: the early return can now bring the appliances back on the battery itself.",
    suggest_accept: "Turn on",
    suggest_decline: "No thanks",
    settings_billed: "Billed meters",
    settings_billed_registers: "Or the Linky's Tempo registers",
    settings_error_same_meter: "The charger's meter cannot be the house's.",
    settings_error_battery_charge_missing: "A power to drive needs the grid charge to drive.",
    settings_error_car_start_peak: "The car's start time must be within the off-peak hours.",
    settings_error_billed_incomplete:
      "Billed meters: set both the off-peak and the peak meters, or all six registers.",
    settings_error_billed_mixed:
      "Billed meters: one form only, the meter of everything, the off-peak and peak meters or the six registers.",
    settings_error_conso_token_invalid: "Conso API token: this is not a token for a meter (PRM).",
    settings_delayed: "Delayed start",
    settings_reload: "Saving reloads the integration: a few seconds.",
    wizard_open: "Setup wizard",
    wizard_title: "Setting up Tempo Planner",
    wizard_step: "Step {n} of {total}",
    wizard_quit: "Leave the wizard",
    wizard_back: "Back",
    wizard_skip: "Skip",
    wizard_next: "Next",
    wizard_start: "Start",
    wizard_later: "Later",
    wizard_finish: "Finish",
    wizard_suggested: "Found in your integrations: check it.",
    wizard_prefilled: "{count} field(s) filled in from your integrations. Check them before going on.",
    wizard_welcome: "Welcome",
    wizard_welcome_help:
      "A few steps to set the planner up for your house. Each one saves when you go on, and can be skipped: everything stays in the Settings tab, and the wizard there too.",
    wizard_welcome_skip: "Later: the wizard no longer opens by itself, the Settings tab offers it again.",
    wizard_tempo: "Tempo colours",
    wizard_tempo_help:
      "Where the day's and tomorrow's colours come from. Left empty, the planner reads them from RTE itself.",
    wizard_contract: "Contract",
    wizard_contract_help: "Your off-peak hours, the power subscribed, and the price entities if you have them.",
    wizard_appliances: "Appliances",
    wizard_appliances_help:
      "What may be shed on red days. Start from a model: the editor opens filled in, choose the entity and save. Add as many as you like.",
    wizard_battery: "Home battery",
    wizard_battery_help: "Its charge and capacity. Without a battery, skip this step.",
    wizard_shedding: "House and shedding",
    wizard_shedding_help:
      "The power drawn from the grid, so as not to go over the subscribed power, and the house's meter for its history. The early return brings shed appliances back on the battery, first only telling what it would do.",
    wizard_heating: "Heating",
    wizard_heating_help:
      "What the house learns from each night, and the preheat before a shed day. Choose the heating among the appliances of the earlier step.",
    wizard_summary: "Summary",
    wizard_summary_help:
      "The early return and the preheat start in observation: the panel tells what they would do, without doing it. Let them do it in the Settings tab once a red day has shown them right. The shedding of the appliances acts from the next day of their colours.",
    summary_colors_rte: "Read from RTE",
    summary_colors_entity: "From {name}",
    summary_contract: "Off-peak {start}–{end}, {kw} kW for the night's planned loads",
    summary_appliances: "{count} appliance(s)",
    summary_none: "None",
    summary_on: "On",
    summary_off: "Off",
    summary_observe: "Observation",
    summary_act: "Acts",
    summary_shedding: "Shedding by power",
    summary_early: "Early return",
    summary_learning: "Learning the house",
    summary_preheat: "Preheat",
    template_heating: "Heating",
    template_heating_help: "A thermostat or heat pump set to an eco or away mode.",
    template_water: "Hot water",
    template_water_help: "A water heater or its mode, stopped in the peak hours.",
    template_plug: "Plug or switch",
    template_plug_help: "Turned off, and back on afterwards.",
    template_alert: "Anything else",
    template_alert_help: "Nothing to drive: a notification when it runs while shed.",
    wizard_early_help:
      "On a red evening, once the battery holds enough for the house and a shed appliance until the end of the peak hours, with a margin, that appliance comes back on early, on the battery rather than the grid. The early return starts in observation: the panel tells each evening what it would turn back on, without doing it, until you let it drive in the Settings tab.",
    power_help:
      "Over the soft limit, appliances are shed one at a time by priority, after a delay; a reduced mode first. Over the hard limit, as many as needed, fast. They come back one at a time, the last first, once there is room for them. The meter's apparent power (VA, from a TIC module) is what its breaker compares with the subscription: with it, the limits are in kVA.",
    power_order: "Shedding order",
    power_order_help: "Shed from the top; alert-only appliances can't be shed by power.",
    up: "Up",
    down: "Down",
    unknown_power: "power unknown",
    field_power_entity_grid: "Power drawn from the grid",
    field_soft_limit_kw: "Soft limit: not above, if possible (kW)",
    field_hard_limit_kw: "Hard limit: never for long (kW)",
    field_restore_margin_kw: "Margin before bringing one back (kW)",
    field_soft_delay_s: "Delay over the soft limit (s)",
    field_hard_delay_s: "Delay over the hard limit (s)",
    field_restore_delay_s: "Delay before bringing one back (s)",
    field_power_enabled: "Load shedding by power",
    field_soft_limits: "Soft limit by colour and period",
    field_blue_peak: "Blue, peak hours (kW)",
    field_blue_offpeak: "Blue, off-peak hours (kW)",
    field_white_peak: "White, peak hours (kW)",
    field_white_offpeak: "White, off-peak hours (kW)",
    field_red_peak: "Red, peak hours (kW)",
    field_red_offpeak: "Red, off-peak hours (kW)",
    field_early: "Early return on the battery (red evenings)",
    field_early_enabled: "Early return on the battery",
    field_early_act: "Drive the appliances (otherwise it only tells what it would do)",
    field_early_from: "Not before",
    field_early_margin_kwh: "Margin kept in the battery (kWh)",
    field_early_grid_kw: "Shed again above this grid draw (kW)",
    field_early_grid_delay_s: "…or when the battery no longer covers it, for (s)",
    field_early_confirm_s: "Covered for this long before bringing one back (s)",
    early_status_surplus: "Early return: {surplus} kWh left at the end of the peak hours with {name}.",
    early_status_would: "Observation: {name} would have come back at {time}.",
    early_status_missing: "Early return: the battery level or the house power can't be read.",
    early_status_learnt: "Learnt from the evenings before: {what}.",
    early_learnt_base: "the base load until 22:00",
    early_learnt_draw: "what the heating draws",
    saved: "Saved.",
    chart_title: "Power",
    chart_hours: "{hours} h",
    chart_grid: "From the grid",
    chart_soft: "Soft limit",
    chart_hard: "Hard limit",
    chart_avoided: "Avoided by shedding",
    chart_shed: "Shed",
    chart_no_data: "No power history yet.",
    chart_house: "House",
    chart_supply: "Battery and solar",
    chart_charge: "Charging the battery",
    chart_devices: "Other devices (Energy dashboard)",
    chart_device_toggle: "Show or hide {name}",
    chart_add_shedding: "Add {name} to load shedding",
    field_chart_entity: "Grid power for the chart and the early return (optional, e.g. a clamp; otherwise the one above)",
    field_house_entity: "House power (kW, for the chart)",
    chart_summary: "Power drawn from the grid over the last {hours} hours, with the limits and the appliances.",
    help_off: "Turned off, back on afterwards if it was on. Turned back on by someone: off again, with a notification.",
    help_reduced: "A mode is forced (Eco, a preset…), the previous one restored afterwards.",
    help_alert: "Nothing is driven: a notification when it starts running while shed.",
    announcements: "Announcements",
    announcements_help:
      "Tomorrow's colour, with the appliances shed and, on the eve of a red day, the car to plug in when its charge is low. Once per day and colour.",
    announce_notify: "Notification",
    announce_notify_help: "Sent as soon as tomorrow's colour is known.",
    announce_voice: "Voice",
    announce_voice_help: "Spoken at the set time on the chosen speakers.",
    announce_car: "Car",
    announce_car_help: "On the eve of a red day, both announcements remind to plug the car in when its charge is low.",
    announce_summary: "End-of-day summary",
    announce_summary_help:
      "When the peak hours end ({time}): what they cost, what was saved and the devices that used the most. Sent to the notification targets, once per day of the colours chosen.",
    field_summary_enabled: "End-of-day summary",
    usages: "Uses",
    usage_title: "Breakdown of uses",
    usage_days: "Days",
    usage_offpeak: "off-peak",
    usage_peak: "peak",
    usage_day_blue: "Blue",
    usage_day_white: "White",
    usage_day_red: "Red",
    usage_day_unknown: "Unknown",
    usage_red_peak: "Red peak hours: {kwh} % of the energy, {eur} % of the cost.",
    usage_from_battery: "From the battery",
    usage_from_solar: "From solar",
    usage_sources: "From the grid {grid} % · battery {battery} % · solar {solar} %",
    usage_lost: "Sale given up: {eur} (not paid)",
    usage_none: "No device of the Energy dashboard used anything over this period. Add your devices there to see their uses here.",
    usage_back: "All families",
    usage_all: "Whole house",
    usage_help: "From the centre: the families, their off-peak hours (light), their peak hours (dark); the thicker, the more used. The energy drawn from the grid takes the colour of its Tempo day; what the battery and solar gave, theirs. Each hour, a device's energy is split as the house's was. Costs are what was paid: the grid at the hour's price, the battery at what its charge from the grid cost, solar for nothing. Click a family to see its devices; the eye leaves one out. Sort the devices into families in the Settings tab.",
    usage_empty: "Every family is hidden.",
    usage_share: "{pct} %",
    usage_share_family: "{pct} % of {family}, {all} % of the house",
    usage_includes: "Includes: {names}",
    usage_open: "Click to see its devices",
    usage_hide: "Leave out {name}",
    usage_show: "Count {name}",
    usage_without: "without {names}",
    usage_others: "Other devices",
    family_kitchen: "Kitchen",
    family_heating: "Heating and hot water",
    family_laundry: "Laundry",
    family_leisure: "Leisure",
    family_office: "Office and network",
    family_vehicle: "Vehicle",
    family_other: "Other",
    settings_usages: "Families of uses",
    settings_usages_help: "How the Uses tab groups the Energy dashboard's devices. Guessed from their names; a device included in another one follows it.",
    energy_devices_title: "What used it",
    energy_devices_share: "Shares of the {kwh} the house used, battery and solar included.",
    energy_devices_help: "The Energy dashboard's devices, at what was paid: each hour, their energy is split as the house's was, the grid at the hour's price, the battery at what its charge from the grid cost, solar for nothing.",
    energy_unidentified: "Unidentified",
    energy_devices_more: "Show all ({count} more)",
    energy_devices_less: "Show fewer",
    field_voice_volume: "Volume (empty: as it is)",
    announce_test: "Try it",
    announce_test_help: "Announces tomorrow now (a red day when not known yet), with the saved settings.",
    announce_sent: "Sent.",
    field_notify_enabled: "Notify tomorrow's colour",
    field_notify_colors: "Colours",
    field_notify_targets: "Notify with",
    field_voice_enabled: "Speak tomorrow's colour",
    field_voice_colors: "Colours",
    field_voice_time: "At",
    field_tts_entity: "Voice (text-to-speech)",
    field_media_players: "Speakers",
    field_voice_only_home: "Only when someone is at home",
    field_car_reminder_pct: "Under (empty: never)",
    watched_now: "Watched",
    watched: "Watched",
    running_now: "Running!",
    watched_help: "Alert when it starts",
    chart_offpeak: "Off-peak hours",
    chart_day_color: "Colour of the day",
    offpeak: "Off-peak",
    peak: "Peak",
    energy: "Energy",
    prices_title: "Tempo prices",
    price_now: "now",
    prices_default: "Default prices: no price sensor in the setup.",
    offpeak_hours: "Off-peak hours {start} → {end}",
    energy_today: "Today",
    energy_yesterday: "Yesterday",
    optional: "(optional)",
    energy_season: "Tempo year since {date}",
    energy_total: "Total",
    energy_days: "{n} d",
    energy_history: "History",
    energy_summary_title: "Summary",
    home_title: "Home",
    dishwasher_title: "Dishwasher",
    dishwasher_help:
      "When it is prepared (switched on, say), its delayed start is set to the planned time: the solar peak of a sunny blue day, or a slot in the off-peak hours. In off-peak hours, it starts at once.",
    field_dishwasher_enabled: "Start at the planned time",
    field_trigger_entity: "When this turns on (its power switch, say)",
    field_delay_entity: "Its delayed start (a number, in s, min or h)",
    dishwasher_last: "Last set on {at}: start at {start}.",
    home_battery: "Battery",
    home_battery_target: "charged to {pct} % tonight",
    home_battery_slot: "charges to {pct} %, {start}–{end} at {kw} kW",
    home_battery_driving: "charging from the grid at {kw} kW",
    home_car: "Car",
    home_plugged: "plugged in",
    home_unplugged: "not plugged in",
    home_charging: "charging",
    home_plug_tonight: "plug it in tonight",
    home_car_slot: "charge at {start}, up to {pct} %",
    home_car_no_charge: "no charge tonight",
    home_dishwasher: "Dishwasher",
    home_dishwasher_solar: "starts at {time}, on solar",
    home_dishwasher_night: "starts at {time}, off-peak",
    home_days_left: "Days left this Tempo year",
    home_days_counted: "Counted from the colours known.",
    reliability_title: "Plan reliability",
    reliability_colors: "Colours forecast right the day before",
    reliability_colors_detail: "{right}/{days} d",
    reliability_colors_waiting: "A share from {minimum} days reviewed ({days} so far).",
    reliability_only_blue: "Left out, as they could only be blue: {n}",
    reliability_misses: "Forecast wrong: {n}",
    reliability_colors_help:
      "The model's last forecast (RTE's consumption, or the weather) before 06:00 the day before, against the colour RTE gave, over the last 30 days. A Sunday, or a day with no red nor white left, is left out.",
    reliability_peak: "Peak hours, {day}",
    reliability_peak_detail: "forecast {forecast}",
    reliability_peak_mean: "mean gap {kwh} ({days} d)",
    reliability_battery: "Battery, last night",
    reliability_agreement: "{pct} % of nights as planned · nights reviewed: {nights}",
    outcome_agreed_charge: "charged, as planned",
    outcome_agreed_idle: "did not charge, as planned",
    outcome_planner_only: "planned charge not made",
    outcome_battery_only: "charged, though not planned",
    outcome_charge_spent: "charged as planned, spent before the morning",
    reliability_car: "Car, last night",
    reliability_car_planned: "{kwh} planned",
    reliability_car_none: "no charge",
    reliability_car_late: "started {min} min after the plan",
    reliability_car_early: "started {min} min before the plan",
    energy_scale_day: "Day",
    energy_scale_week: "Week",
    energy_scale_month: "Month",
    energy_scale_year: "Year",
    energy_previous: "Previous",
    energy_next: "Next",
    energy_now: "Today",
    energy_tempo_year: "Tempo year {from}–{to}",
    energy_drill: "Click a bar to see it in detail.",
    energy_per_hour: "hour",
    energy_per_day: "day",
    energy_per_month: "month",
    energy_source_grid: "Drawn from the grid, as the Energy dashboard counts it. Priced at today's prices.",
    energy_source_own_grid: "Drawn from the grid, as the grid meter of the settings counts it. Priced at today's prices.",
    energy_source_house: "House meter of the setup, priced at today's prices. Set the grid in the Energy dashboard to count what is billed.",
    energy_no_source: "No meter: set the grid in Home Assistant's Energy dashboard.",
    energy_no_data: "No energy recorded yet.",
    energy_summary: "Energy per {period}, stacked by colour and period.",
    energy_solar: "Solar",
    energy_battery: "Battery",
    energy_export: "Sold",
    energy_shed: "Shedding (estimated)",
    energy_shed_help:
      "Shedding: what the appliance drew the hour before, less what it still drew while shed, priced at each hour shed. An estimate: an appliance that catches up later still uses that energy, at the price of that time.",
    energy_now_title: "Energy of the day",
    energy_mode_tempo: "Tempo day",
    energy_mode_calendar: "Calendar day",
    energy_mode_tempo_help: "From {from} to {from} the next day, as Tempo counts it",
    energy_mode_calendar_help: "From midnight to midnight, as Enedis counts it",
    energy_detail: "Details",
    energy_savings: "Savings",
    energy_saved_total: "Total saved",
    energy_saved: "saved",
    energy_car: "Car",
    energy_charge: "Battery charge",
    energy_of_which: "of which {name}",
    energy_billed: "Billed meter",
    energy_billed_title: "Compared with the billed meters",
    energy_computed: "Computed",
    energy_gap: "Difference",
    energy_billed_days: "Over the {days} day(s) the billed meters cover.",
    energy_billed_none: "The billed meters do not cover these days yet.",
    energy_billed_help:
      "Difference: computed minus billed, both priced with the same prices, so it only shows how the energy was counted. Off-peak holds all the day's off-peak hours.",
    energy_savings_help:
      "What was paid is counted. Solar: the purchase it avoided, at the price of the hour; it cost nothing. Battery: the purchase it avoided, less what its charge from the grid cost at that hour, losses included; a charge from solar cost nothing. Sale given up: the solar used, as it was produced or through the battery, rather than sold, at the resale price; not paid, shown beside.",
    energy_lost: "Sale given up",
    energy_lost_help: "Solar used rather than sold, as it was produced or through the battery, at the resale price. Not paid: what the solar would have brought if sold.",
    error: "Error: {message}",
  },
  fr: {
    now: "Maintenant",
    appliances: "Appareils",
    today: "Aujourd'hui",
    tomorrow: "Demain",
    day_after: "Après-demain",
    not_red: "Pas rouge",
    pp_signalled: "Jour de pointe signalé par RTE (PP) : rouge avant même que sa couleur Tempo ne soit publiée.",
    pp_not_red: "RTE ne signale pas de jour de pointe (PP) : blanc ou bleu.",
    probable: "{color} probable",
    probable_help:
      "Estimé d'après la prévision météo, pas encore donné par RTE. Environ quatre jours d'hiver sur cinq tombent juste.",
    probable_help_rte:
      "Estimé d'après la prévision de consommation de RTE, moins la production éolienne attendue d'après le vent prévu ; pas encore donné par RTE. Un peu plus souvent juste que d'après la température.",
    blue: "Bleu",
    white: "Blanc",
    red: "Rouge",
    unknown: "Inconnu",
    peak_until: "Heures pleines jusqu'à {time}",
    offpeak_until: "Heures creuses jusqu'à {time}",
    cal_previous: "Mois précédent",
    cal_next: "Mois suivant",
    cal_day: "{date} : {color}",
    cal_probable: "{date} : {color} probable, d'après la prévision météo",
    cal_probable_rte: "{date} : {color} probable, d'après la prévision de consommation de RTE",
    cal_forecast: "{label} — prévu {steps}",
    cal_forecast_step: "{color} dès le {date}",
    shed_now: "Délestés en ce moment",
    draws: "consomme {power}",
    draws_not: "ne consomme pas",
    draws_shared: "{power} sur un compteur commun avec {names}",
    draws_backup: "appoint électrique : {power}",
    open_card: "Carte Énergie",
    learnt_title: "Ce que la maison a appris",
    learnt_moved: "Ce que la maison a appris et la préchauffe de la nuit sont dans l'onglet Maintenant.",
    nothing_shed: "Aucun appareil délesté.",
    no_today_color:
      "Le délestage a besoin de la couleur du jour : renseignez-la dans les options de l'intégration.",
    until: "jusqu'à {time}",
    reason_tariff: "tarif",
    reason_power: "puissance",
    add: "Ajouter un appareil",
    edit: "Modifier",
    delete: "Supprimer",
    save: "Enregistrer",
    cancel: "Annuler",
    confirm_delete: "Supprimer {name} ? S'il est délesté, il est d'abord rétabli.",
    no_appliance:
      "Aucun appareil pour l'instant. Ajoutez ceux qui peuvent être délestés les jours rouges.",
    shed: "Délesté",
    enabled: "Délestage activé",
    disabled: "Délestage désactivé",
    behaviour_off: "Coupé",
    behaviour_reduced: "Mode réduit",
    behaviour_alert: "Alerte seulement",
    hours_peak: "heures pleines",
    hours_day: "toute la journée Tempo",
    option_hours_peak: "Heures pleines",
    option_hours_day: "Toute la journée Tempo",
    priority: "priorité {value}",
    new_appliance: "Nouvel appareil",
    field_name: "Nom",
    field_entity_id: "Appareil",
    field_behaviour: "Pendant le délestage",
    field_reduced_option: "Mode imposé pendant le délestage",
    field_running_entity: "Indique quand il fonctionne (état ou puissance)",
    field_running_above: "En marche au-dessus de (W)",
    field_running_states: "Ou dans ces états (séparés par des virgules)",
    field_colors: "Couleurs",
    field_hours: "Plage",
    field_notify: "Notifier avec",
    field_priority: "Priorité (délesté en premier si basse)",
    field_power_entity: "Son capteur de puissance",
    field_backup_entity: "Le capteur de puissance de son appoint électrique (facultatif, la résistance d'une pompe à chaleur par exemple)",
    field_power_kw: "Ou sa puissance (kW)",
    field_enabled: "Délestage activé",
    field_normal_option: "Mode quand un planning est actif",
    field_schedule_blue: "Planning des jours bleus",
    field_schedule_white: "Planning des jours blancs",
    field_schedule_red: "Planning des jours rouges",
    schedules_title: "Plannings par couleur",
    schedules_help:
      "Facultatif. Un jour de cette couleur, l'appareil est allumé (ou dans son mode normal) tant que le planning est actif, éteint (ou réduit) sinon, à chaque changement du planning. Le délestage passe avant les plannings.",
    schedules: "plannings : {colors}",
    power: "Puissance",
    field_hard_only: "Seuil dur seulement (le couper coûte, comme la charge d'une voiture)",
    hard_only: "seuil dur seulement",
    field_keep_entity: "Pas de délestage quand ce capteur est bas (un ballon d'eau chaude)",
    field_keep_at: "Bas à partir de (inclus)",
    keep: "pas délesté à {entity} ≤ {value}",
    kept: "Rendu (réserve basse)",
    field_early_return: "Reprise anticipée sur batterie : relancé avant la fin des heures pleines quand la batterie le couvre",
    field_early_kw: "Ce qu'il tire une fois relancé (kW ; sa puissance sinon)",
    early_detail: "reprise anticipée",
    early_back: "Repris sur batterie",
    early_done: "batterie trop basse",
    power_now: "Tiré du réseau",
    power_off: "Le délestage en puissance est désactivé.",
    power_no_reading: "Aucune mesure du capteur de puissance.",
    level_none: "Sous les seuils",
    level_soft: "Au-dessus du seuil souple",
    level_hard: "Au-dessus du seuil dur",
    soft_limit: "Seuil souple {value} kW",
    hard_limit: "Seuil dur {value} kW",
    power_settings: "Réglages",
    settings: "Réglages",
    settings_tempo: "Tempo",
    settings_prices: "Tarifs (entités)",
    settings_house: "Maison et puissance",
    settings_shedding: "Délestage",
    settings_battery: "Batterie domestique",
    settings_car: "Voiture",
    settings_solar: "Solaire",
    settings_dishwasher: "Lave-vaisselle",
    settings_heating: "Chauffage : apprentissage et préchauffe",
    heating_help:
      "Chaque nuit, la veille est relue dans l'enregistreur (ses statistiques à 5 minutes, gardées dix jours) : à quelle vitesse la maison refroidit chauffage coupé, à quelle vitesse elle remonte et ce que tire alors le chauffage, ce que la maison consomme le soir. Une valeur sert dès que 5 mesures l'appuient ; d'ici là, les valeurs déclarées restent.",
    field_heating_enabled: "Apprendre la maison",
    field_heating_indoor_entities: "Températures des pièces (leur moyenne)",
    field_heating_outdoor_entity: "Température extérieure",
    field_heating_appliance_id: "Le chauffage, parmi les appareils (son capteur de puissance)",
    heating_no_power: "{name} : sans capteur de puissance, donnez-lui en un dans l'onglet Équipements",
    field_heating_floor_c: "Plancher pendant le délestage (°C, la consigne réduite)",
    field_heating_preheat: "Préchauffe la veille d'un jour délesté",
    field_heating_preheat_enabled: "Préchauffer la veille",
    field_heating_preheat_act: "Piloter les thermostats (sinon, elle dit seulement ce qu'elle ferait)",
    field_heating_preheat_entities: "Thermostats à monter",
    field_heating_preheat_max_c: "Consigne la plus haute (°C)",
    field_heating_preheat_not_before: "Pas avant (après la chauffe du ballon, par exemple)",
    heating_none: "Rien d'appris encore : la première nuit relit les jours que l'enregistreur a gardés.",
    heating_days: "{days} jours lus, le dernier le {day}.",
    heating_cooling: "Perd {value} °C par heure (20 °C dedans, 5 °C dehors)",
    heating_rate: "Remonte de {value} °C par heure",
    heating_kwh_per_c: "{value} kWh par °C gagné",
    heating_draw: "Tire {value} kW une fois relancé",
    heating_draw_now: "{value} kW à la température du jour",
    heating_evening: "Consommation de fond du soir : {value} kWh de {from} à {to}",
    heating_used: "{n} mesures",
    heating_not_yet: "{n} mesures sur 5 : pas encore utilisé",
    preheat_status_color: "Cette nuit : pas de préchauffe, le jour suivant n'est pas délesté.",
    preheat_status_mild: "Cette nuit : pas besoin de préchauffer, la maison reste au-dessus de {floor} °C jusqu'à la fin des heures pleines.",
    preheat_status_setpoint: "Préchauffe : aucune consigne de thermostat lisible.",
    preheat_status_planned: "Cette nuit : préchauffe à {target} °C à partir de {start}.",
    preheat_status_started: "Préchauffe à {target} °C depuis {start}.",
    preheat_status_would: "Observation : la préchauffe à {target} °C aurait démarré à {start}.",
    preheat_status_restored: "Préchauffe terminée : consignes remises à {time}.",
    suggest_preheat:
      "L'apprentissage suffit : la préchauffe peut maintenant régler les thermostats elle-même la veille d'un jour délesté.",
    suggest_early:
      "L'apprentissage suffit : la reprise anticipée peut maintenant rallumer elle-même les appareils sur la batterie.",
    suggest_accept: "Activer",
    suggest_decline: "Non merci",
    settings_billed: "Compteurs facturés",
    settings_billed_registers: "Ou les registres Tempo du Linky",
    settings_error_same_meter: "Le compteur de la borne ne peut pas être celui de la maison.",
    settings_error_battery_charge_missing: "Une puissance à piloter demande la charge sur le réseau à piloter.",
    settings_error_car_start_peak: "L'heure de départ de la voiture doit être pendant les heures creuses.",
    settings_error_billed_incomplete:
      "Compteurs facturés : renseignez les compteurs heures creuses et heures pleines, ou les six registres.",
    settings_error_billed_mixed:
      "Compteurs facturés : une seule forme, le compteur tout compris, les compteurs heures creuses et heures pleines ou les six registres.",
    settings_error_conso_token_invalid: "Jeton Conso API : ce n'est pas un jeton pour un compteur (PRM).",
    settings_delayed: "Départ différé",
    settings_reload: "Enregistrer recharge l'intégration : quelques secondes.",
    wizard_open: "Assistant de configuration",
    wizard_title: "Configurer Tempo Planner",
    wizard_step: "Étape {n} sur {total}",
    wizard_quit: "Quitter l'assistant",
    wizard_back: "Précédent",
    wizard_skip: "Passer",
    wizard_next: "Suivant",
    wizard_start: "Commencer",
    wizard_later: "Plus tard",
    wizard_finish: "Terminer",
    wizard_suggested: "Trouvé dans vos intégrations : à vérifier.",
    wizard_prefilled: "{count} champ(s) pré-rempli(s) d'après vos intégrations. Vérifiez-les avant de continuer.",
    wizard_welcome: "Bienvenue",
    wizard_welcome_help:
      "Quelques étapes pour régler le planificateur sur votre maison. Chacune s'enregistre quand vous passez à la suivante, et chacune peut être passée : tout se retrouve dans l'onglet Réglages, l'assistant aussi.",
    wizard_welcome_skip: "Plus tard : l'assistant ne s'ouvrira plus tout seul, l'onglet Réglages le propose à nouveau.",
    wizard_tempo: "Couleurs Tempo",
    wizard_tempo_help:
      "D'où viennent les couleurs du jour et du lendemain. Laissées vides, le planificateur les lit lui-même chez RTE.",
    wizard_contract: "Contrat",
    wizard_contract_help: "Vos heures creuses, la puissance souscrite, et les entités de prix si vous en avez.",
    wizard_appliances: "Équipements",
    wizard_appliances_help:
      "Ce qui peut être délesté les jours rouges. Partez d'un modèle : l'éditeur s'ouvre pré-rempli, choisissez l'entité et enregistrez. Ajoutez-en autant que vous voulez.",
    wizard_battery: "Batterie domestique",
    wizard_battery_help: "Sa charge et sa capacité. Sans batterie, passez cette étape.",
    wizard_shedding: "Maison et délestage",
    wizard_shedding_help:
      "La puissance soutirée au réseau, pour ne pas dépasser la puissance souscrite, et le compteur de la maison pour son historique. La reprise anticipée rallume les équipements délestés sur la batterie, et commence par dire seulement ce qu'elle ferait.",
    wizard_heating: "Chauffage",
    wizard_heating_help:
      "Ce que la maison apprend chaque nuit, et la préchauffe avant un jour délesté. Choisissez le chauffage parmi les équipements de l'étape précédente.",
    wizard_summary: "Résumé",
    wizard_summary_help:
      "La reprise anticipée et la préchauffe démarrent en observation : le panneau dit ce qu'elles feraient, sans le faire. Laissez-les agir dans l'onglet Réglages une fois qu'un jour rouge leur a donné raison. Le délestage des équipements agit dès le prochain jour de leurs couleurs.",
    summary_colors_rte: "Lues chez RTE",
    summary_colors_entity: "Depuis {name}",
    summary_contract: "Heures creuses {start}–{end}, {kw} kW pour les charges de la nuit",
    summary_appliances: "{count} équipement(s)",
    summary_none: "Aucune",
    summary_on: "Activé",
    summary_off: "Désactivé",
    summary_observe: "Observation",
    summary_act: "Pilote",
    summary_shedding: "Délestage en puissance",
    summary_early: "Reprise anticipée",
    summary_learning: "Apprentissage de la maison",
    summary_preheat: "Préchauffe",
    template_heating: "Chauffage",
    template_heating_help: "Un thermostat ou une pompe à chaleur mis en mode éco ou absence.",
    template_water: "Eau chaude",
    template_water_help: "Un chauffe-eau ou son mode, arrêté en heures pleines.",
    template_plug: "Prise ou interrupteur",
    template_plug_help: "Coupé, puis rallumé ensuite.",
    template_alert: "Autre chose",
    template_alert_help: "Rien à piloter : une notification s'il tourne pendant le délestage.",
    wizard_early_help:
      "Un soir rouge, quand la batterie suffit, avec une marge, pour la maison et un équipement délesté jusqu'à la fin des heures pleines, cet équipement est rallumé plus tôt, sur la batterie plutôt que sur le réseau. La reprise anticipée commence en observation : le panneau dit chaque soir ce qu'elle rallumerait, sans le faire, jusqu'à ce que vous la laissiez piloter dans l'onglet Réglages.",
    power_help:
      "Au-dessus du seuil souple, les appareils sont délestés un par un par priorité, après une temporisation ; le mode réduit d'abord. Au-dessus du seuil dur, autant qu'il faut, vite. Ils reviennent un par un, le dernier d'abord, quand il y a la place. La puissance apparente du compteur (VA, par un module TIC) est celle que son disjoncteur compare à l'abonnement : avec elle, les seuils se lisent en kVA.",
    power_order: "Ordre de délestage",
    power_order_help:
      "Délestés en commençant par le haut ; les appareils en alerte seulement ne peuvent pas l'être en puissance.",
    up: "Monter",
    down: "Descendre",
    unknown_power: "puissance inconnue",
    field_power_entity_grid: "Puissance tirée du réseau",
    field_soft_limit_kw: "Seuil souple : à ne pas dépasser si possible (kW)",
    field_hard_limit_kw: "Seuil dur : jamais longtemps (kW)",
    field_restore_margin_kw: "Marge avant de relancer un appareil (kW)",
    field_soft_delay_s: "Temporisation au-dessus du seuil souple (s)",
    field_hard_delay_s: "Temporisation au-dessus du seuil dur (s)",
    field_restore_delay_s: "Temporisation avant de relancer (s)",
    field_power_enabled: "Délestage en puissance",
    field_soft_limits: "Seuil souple par couleur et période",
    field_blue_peak: "Bleu, heures pleines (kW)",
    field_blue_offpeak: "Bleu, heures creuses (kW)",
    field_white_peak: "Blanc, heures pleines (kW)",
    field_white_offpeak: "Blanc, heures creuses (kW)",
    field_red_peak: "Rouge, heures pleines (kW)",
    field_red_offpeak: "Rouge, heures creuses (kW)",
    field_early: "Reprise anticipée sur batterie (soirs rouges)",
    field_early_enabled: "Reprise anticipée sur batterie",
    field_early_act: "Piloter les appareils (sinon, elle dit seulement ce qu'elle ferait)",
    field_early_from: "Pas avant",
    field_early_margin_kwh: "Marge gardée dans la batterie (kWh)",
    field_early_grid_kw: "Redélester au-delà de ce soutirage réseau (kW)",
    field_early_grid_delay_s: "…ou quand la batterie ne le couvre plus, pendant (s)",
    field_early_confirm_s: "Couvert pendant cette durée avant de relancer (s)",
    early_status_surplus: "Reprise anticipée : {surplus} kWh restants à la fin des heures pleines avec {name}.",
    early_status_would: "Observation : {name} aurait été relancé à {time}.",
    early_status_missing: "Reprise anticipée : niveau de la batterie ou puissance de la maison illisible.",
    early_status_learnt: "Appris des soirs précédents : {what}.",
    early_learnt_base: "la consommation de fond jusqu'à 22 h",
    early_learnt_draw: "ce que tire le chauffage",
    saved: "Enregistré.",
    chart_title: "Consommation",
    chart_hours: "{hours} h",
    chart_grid: "Tiré du réseau",
    chart_soft: "Seuil souple",
    chart_hard: "Seuil dur",
    chart_avoided: "Évité par le délestage",
    chart_shed: "Délesté",
    chart_no_data: "Pas encore d'historique de puissance.",
    chart_house: "Maison",
    chart_supply: "Batterie et photovoltaïque",
    chart_charge: "Charge de la batterie",
    chart_devices: "Autres appareils (tableau Énergie)",
    chart_device_toggle: "Afficher ou masquer {name}",
    chart_add_shedding: "Ajouter {name} au délestage",
    field_chart_entity: "Puissance du réseau pour le graphique et la reprise anticipée (facultatif, une pince par exemple ; sinon celle du dessus)",
    field_house_entity: "Puissance de la maison (kW, pour le graphique)",
    chart_summary: "Puissance tirée du réseau sur les {hours} dernières heures, avec les seuils et les appareils.",
    help_off: "Coupé, puis rallumé s'il l'était. Rallumé par quelqu'un : recoupé, avec une notification.",
    help_reduced: "Un mode est imposé (Eco, un preset…), puis le précédent est remis.",
    help_alert: "Rien n'est piloté : une notification quand il se met à fonctionner pendant le délestage.",
    announcements: "Annonces",
    announcements_help:
      "La couleur de demain, avec les appareils délestés et, la veille d'un jour rouge, la voiture à brancher si sa charge est basse. Une fois par jour et par couleur.",
    announce_notify: "Notification",
    announce_notify_help: "Envoyée dès que la couleur de demain est connue.",
    announce_voice: "Annonce vocale",
    announce_voice_help: "Prononcée à l'heure choisie sur les enceintes choisies.",
    announce_car: "Voiture",
    announce_car_help: "La veille d'un jour rouge, les deux annonces rappellent de brancher la voiture si sa charge est basse.",
    announce_summary: "Bilan de fin de journée",
    announce_summary_help:
      "À la fin des heures pleines ({time}) : ce qu'elles ont coûté, ce qui a été économisé et les appareils qui ont le plus consommé. Envoyé aux destinataires des notifications, une fois par jour des couleurs choisies.",
    field_summary_enabled: "Bilan de fin de journée",
    usages: "Usages",
    usage_title: "Répartition des usages",
    usage_days: "Jours",
    usage_offpeak: "heures creuses",
    usage_peak: "heures pleines",
    usage_day_blue: "Bleus",
    usage_day_white: "Blancs",
    usage_day_red: "Rouges",
    usage_day_unknown: "Inconnus",
    usage_red_peak: "Heures pleines rouges : {kwh} % de l'énergie, {eur} % du coût.",
    usage_from_battery: "De la batterie",
    usage_from_solar: "Du solaire",
    usage_sources: "Du réseau {grid} % · batterie {battery} % · solaire {solar} %",
    usage_lost: "Vente perdue : {eur} (non payée)",
    usage_none: "Aucun appareil du tableau de bord Énergie n'a consommé sur cette période. Ajoutez-y vos appareils pour voir leurs usages ici.",
    usage_back: "Toutes les familles",
    usage_all: "Toute la maison",
    usage_help: "Du centre vers le bord : les familles, leurs heures creuses (clair), leurs heures pleines (foncé) ; plus c'est épais, plus la part est grande. L'énergie tirée du réseau prend la couleur de son jour Tempo ; celle de la batterie et du solaire, la leur. Chaque heure, l'énergie d'un appareil est répartie comme celle de la maison. Les coûts sont ce qui a été payé : le réseau au tarif de l'heure, la batterie au prix de sa charge sur le réseau, le solaire pour rien. Cliquez sur une famille pour voir ses appareils ; l'œil en écarte une. Les appareils se rangent par famille dans l'onglet Réglages.",
    usage_empty: "Toutes les familles sont masquées.",
    usage_share: "{pct} %",
    usage_share_family: "{pct} % de {family}, {all} % de la maison",
    usage_includes: "Comprend : {names}",
    usage_open: "Cliquez pour voir ses appareils",
    usage_hide: "Écarter {name}",
    usage_show: "Compter {name}",
    usage_without: "sans {names}",
    usage_others: "Autres appareils",
    family_kitchen: "Cuisine",
    family_heating: "Chauffage et eau chaude",
    family_laundry: "Linge",
    family_leisure: "Loisirs",
    family_office: "Bureau et réseau",
    family_vehicle: "Véhicule",
    family_other: "Autres",
    settings_usages: "Familles d'usages",
    settings_usages_help: "Comment l'onglet Usages regroupe les appareils du tableau de bord Énergie. Proposé d'après leur nom ; un appareil inclus dans un autre le suit.",
    energy_devices_title: "Ce qui a consommé",
    energy_devices_share: "Parts des {kwh} consommés par la maison, batterie et solaire compris.",
    energy_devices_help: "Les appareils du tableau Énergie, à ce qui a été payé : chaque heure, leur énergie est répartie comme celle de la maison, le réseau au tarif de l'heure, la batterie au prix de sa charge sur le réseau, le solaire pour rien.",
    energy_unidentified: "Non identifié",
    energy_devices_more: "Tout afficher ({count} de plus)",
    energy_devices_less: "Afficher moins",
    field_voice_volume: "Volume (vide : tel quel)",
    announce_test: "Essayer",
    announce_test_help: "Annonce demain tout de suite (un jour rouge s'il n'est pas encore connu), avec les réglages enregistrés.",
    announce_sent: "Envoyé.",
    field_notify_enabled: "Notifier la couleur de demain",
    field_notify_colors: "Couleurs",
    field_notify_targets: "Notifier avec",
    field_voice_enabled: "Annoncer la couleur de demain",
    field_voice_colors: "Couleurs",
    field_voice_time: "À",
    field_tts_entity: "Voix (synthèse vocale)",
    field_media_players: "Enceintes",
    field_voice_only_home: "Seulement si quelqu'un est à la maison",
    field_car_reminder_pct: "Sous (vide : jamais)",
    watched_now: "Sous surveillance",
    watched: "Surveillé",
    running_now: "En marche !",
    watched_help: "Alerte à la mise en marche",
    chart_offpeak: "Heures creuses",
    chart_day_color: "Couleur du jour",
    offpeak: "Heures creuses",
    peak: "Heures pleines",
    energy: "Énergie",
    prices_title: "Tarifs Tempo",
    price_now: "en cours",
    prices_default: "Prix par défaut : aucun capteur de prix dans la configuration.",
    offpeak_hours: "Heures creuses {start} → {end}",
    energy_today: "Aujourd'hui",
    energy_yesterday: "Hier",
    optional: "(facultatif)",
    energy_season: "Année Tempo depuis le {date}",
    energy_total: "Total",
    energy_days: "{n} j",
    energy_history: "Historique",
    energy_summary_title: "Bilan",
    home_title: "Maison",
    dishwasher_title: "Lave-vaisselle",
    dishwasher_help:
      "Quand il est préparé (mis sous tension, par exemple), son départ différé est réglé sur l'heure prévue : le pic solaire d'un jour bleu ensoleillé, ou un créneau en heures creuses. En heures creuses, il démarre tout de suite.",
    field_dishwasher_enabled: "Démarrer à l'heure prévue",
    field_trigger_entity: "Quand ceci passe à « on » (son alimentation, par exemple)",
    field_delay_entity: "Son départ différé (un nombre, en s, min ou h)",
    dishwasher_last: "Dernier réglage le {at} : départ à {start}.",
    home_battery: "Batterie",
    home_battery_target: "chargée à {pct} % cette nuit",
    home_battery_slot: "charge à {pct} %, {start}–{end} à {kw} kW",
    home_battery_driving: "charge sur le réseau à {kw} kW",
    home_car: "Voiture",
    home_plugged: "branchée",
    home_unplugged: "débranchée",
    home_charging: "en charge",
    home_plug_tonight: "à brancher ce soir",
    home_car_slot: "charge à {start}, jusqu'à {pct} %",
    home_car_no_charge: "pas de charge cette nuit",
    home_dishwasher: "Lave-vaisselle",
    home_dishwasher_solar: "départ à {time}, au solaire",
    home_dishwasher_night: "départ à {time}, en heures creuses",
    home_days_left: "Jours restants de l'année Tempo",
    home_days_counted: "Compté d'après les couleurs connues.",
    reliability_title: "Fiabilité du plan",
    reliability_colors: "Couleurs bien prévues la veille",
    reliability_colors_detail: "{right}/{days} j",
    reliability_colors_waiting: "Une part dès {minimum} jours examinés (pour l'instant : {days}).",
    reliability_only_blue: "Laissés de côté, forcément bleus : {n}",
    reliability_misses: "Mal prévus : {n}",
    reliability_colors_help:
      "La dernière prévision du modèle (consommation de RTE, ou météo) avant 6 h la veille, face à la couleur donnée par RTE, sur les 30 derniers jours. Un dimanche, ou un jour sans rouge ni blanc restant, n'est pas compté.",
    reliability_peak: "Heures pleines, {day}",
    reliability_peak_detail: "prévu {forecast}",
    reliability_peak_mean: "écart moyen {kwh} ({days} j)",
    reliability_battery: "Batterie, la nuit dernière",
    reliability_agreement: "{pct} % des nuits comme prévu · nuits examinées : {nights}",
    outcome_agreed_charge: "a chargé, comme prévu",
    outcome_agreed_idle: "n'a pas chargé, comme prévu",
    outcome_planner_only: "charge prévue, pas faite",
    outcome_battery_only: "a chargé sans que ce soit prévu",
    outcome_charge_spent: "a chargé comme prévu, puis tout dépensé avant le matin",
    reliability_car: "Voiture, la nuit dernière",
    reliability_car_planned: "{kwh} prévus",
    reliability_car_none: "pas de charge",
    reliability_car_late: "début {min} min après le plan",
    reliability_car_early: "début {min} min avant le plan",
    energy_scale_day: "Jour",
    energy_scale_week: "Semaine",
    energy_scale_month: "Mois",
    energy_scale_year: "Année",
    energy_previous: "Précédent",
    energy_next: "Suivant",
    energy_now: "Aujourd'hui",
    energy_tempo_year: "Année Tempo {from}–{to}",
    energy_drill: "Cliquez sur une barre pour la voir en détail.",
    energy_per_hour: "heure",
    energy_per_day: "jour",
    energy_per_month: "mois",
    energy_source_grid: "Soutiré du réseau, comme le compte le tableau de bord Énergie. Valorisé aux prix actuels.",
    energy_source_own_grid: "Soutiré du réseau, comme le compte le compteur réseau des réglages. Valorisé aux prix actuels.",
    energy_source_house: "Compteur de la maison de la configuration, valorisé aux prix actuels. Renseignez le réseau dans le tableau de bord Énergie pour compter ce qui est facturé.",
    energy_no_source: "Aucun compteur : renseignez le réseau dans le tableau de bord Énergie de Home Assistant.",
    energy_no_data: "Pas encore de consommation enregistrée.",
    energy_summary: "Énergie par {period}, empilée par couleur et période.",
    energy_solar: "Solaire",
    energy_battery: "Batterie",
    energy_export: "Revendu",
    energy_shed: "Délestage (estimé)",
    energy_shed_help:
      "Délestage : ce que l'appareil consommait l'heure précédente, moins ce qu'il consommait encore pendant le délestage, au prix de chaque heure délestée. Une estimation : un appareil qui rattrape ensuite consomme quand même cette énergie, au prix du moment.",
    energy_now_title: "Énergie du jour",
    energy_mode_tempo: "Jour Tempo",
    energy_mode_calendar: "Jour civil",
    energy_mode_tempo_help: "De {from} à {from} le lendemain, comme le compte Tempo",
    energy_mode_calendar_help: "De minuit à minuit, comme le compte Enedis",
    energy_detail: "Détail",
    energy_savings: "Économies",
    energy_saved_total: "Total économisé",
    energy_saved: "économisé",
    energy_car: "Voiture",
    energy_charge: "Charge de la batterie",
    energy_of_which: "dont {name}",
    energy_billed: "Compteur facturé",
    energy_billed_title: "Comparaison avec les compteurs facturés",
    energy_computed: "Calculé",
    energy_gap: "Écart",
    energy_billed_days: "Sur les {days} jour(s) que couvrent les compteurs facturés.",
    energy_billed_none: "Les compteurs facturés ne couvrent pas encore ces jours.",
    energy_billed_help:
      "Écart : calculé moins facturé, tous deux aux mêmes tarifs : il ne montre que la différence de comptage. Les heures creuses comprennent toutes celles du jour.",
    energy_savings_help:
      "On compte ce qui a été payé. Solaire : l'achat évité, au prix de l'heure ; il n'a rien coûté. Batterie : l'achat évité, moins ce qu'a coûté sa charge sur le réseau à cette heure-là, pertes comprises ; une charge solaire n'a rien coûté. Vente perdue : le solaire consommé, directement ou par la batterie, plutôt que revendu, au prix de revente ; elle n'est pas payée et figure à part.",
    energy_lost: "Vente perdue",
    energy_lost_help: "Le solaire consommé plutôt que revendu, directement ou par la batterie, au prix de revente. Rien n'a été payé : c'est ce que le solaire aurait rapporté s'il avait été vendu.",
    error: "Erreur : {message}",
  },
};

const OFF_DOMAINS = [
  "light",
  "switch",
  "fan",
  "input_boolean",
  "climate",
  "water_heater",
  "humidifier",
  "media_player",
];
const REDUCED_DOMAINS = ["select", "input_select", "climate", "water_heater"];
const COLORS = ["blue", "white", "red"];
// Categorical series colours (validated for colour-blind separation), light and dark:
// the appliances take the first six, the battery the green and the violet.
const SERIES = {
  light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#ec4647"],
  dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#eb6263"],
};
const SOURCES = {
  light: { supply: "#008a17", charge: "#6a4ce2" },
  dark: { supply: "#0aac23", charge: "#9887ef" },
};
// The devices listed before "Show all", in what used the day's energy.
const DEVICES_SHOWN = 5;
const UNIDENTIFIED = "unidentified";

// A device of the Energy dashboard is shown at first when it drew this much (kW).
const DEVICE_NOTABLE_KW = 0.3;
// The families of uses, in the order of the ring: neighbours stay apart for
// colour-blind readers in this order, so it is not sorted by size.
const FAMILIES = ["kitchen", "heating", "laundry", "leisure", "office", "vehicle", "other"];
// Neither blue nor red: around them, these say the Tempo colour of the day.
const USAGE_COLORS = {
  light: ["#6a4ce2", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#b0409a"],
  dark: ["#9887ef", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#b0409a"],
};
// The scales of the Uses tab: not a year, a lot to read for a ring.
const USAGE_SCALES = ["day", "week", "month"];
const DAY_KINDS = ["blue", "white", "red", "unknown"];
// The tabs anyone reads; those that change the settings, for admins.
const READ_TABS = ["now", "energy", "usages"];
const ADMIN_TABS = ["appliances", "announcements", "settings"];
// Besides the grid, by day colour: what the battery and solar gave.
const SOURCE_KINDS = ["battery", "solar"];
const RING_KINDS = [...DAY_KINDS, ...SOURCE_KINDS];
// The rings of a slice, of 100: its family, then its off-peak and peak hours.
const RING_FAMILY = [43, 53];
const RING_HOURS = [55, 98];
// What has no name: the unidentified part, and a family's smallest devices.
const USAGE_REST = "#8c8c8c";
const USAGE_OTHERS = "others";
// Where the browser keeps the families left out of the ring.
const USAGE_KEY = "tempo_planner.usage_hidden";

function storedHidden() {
  try {
    const found = JSON.parse(localStorage.getItem(USAGE_KEY));
    return Array.isArray(found) ? found : [];
  } catch {
    return [];
  }
}

// A slice of a ring of radius 100, from and to in turns, clockwise from the top.
function ringSlice(from, to, inner, outer) {
  // A whole turn has no end apart from its start: just short of it.
  const end = Math.min(to, from + 0.9999);
  const at = (turn, r) => {
    const angle = (turn - 0.25) * 2 * Math.PI;
    return `${(r * Math.cos(angle)).toFixed(3)} ${(r * Math.sin(angle)).toFixed(3)}`;
  };
  const large = end - from > 0.5 ? 1 : 0;
  return (
    `M${at(from, outer)}A${outer} ${outer} 0 ${large} 1 ${at(end, outer)}` +
    `L${at(end, inner)}A${inner} ${inner} 0 ${large} 0 ${at(from, inner)}Z`
  );
}

// The radius between the off-peak and the peak ring: the areas follow their
// shares. A sliver stays visible when one is next to nothing.
function ringCut(offpeak) {
  const [lo, hi] = RING_HOURS;
  if (offpeak <= 0) return lo;
  if (offpeak >= 1) return hi;
  return Math.min(hi - 2, Math.max(lo + 2, Math.sqrt(lo * lo + offpeak * (hi * hi - lo * lo))));
}

// How long a chart takes to glide to its new values, and how it eases.
const GLIDE_MS = 450;
const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);

function sameValues(a, b) {
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every((k) => a[k] === b[k]);
}

// Where values gliding from `from` to `to` stand: a value missing on one side is 0.
function glideAt({ from, to, start }, now) {
  const t = easeInOut(Math.min(1, Math.max(0, (now - start) / GLIDE_MS)));
  if (t >= 1) return to;
  const at = {};
  for (const k of new Set([...Object.keys(from), ...Object.keys(to)])) {
    at[k] = (from[k] || 0) + ((to[k] || 0) - (from[k] || 0)) * t;
  }
  return at;
}

// What uses took, by tranche ("blue_offpeak"…).
function addTranches(...all) {
  const sum = {};
  for (const tranches of all) {
    for (const [key, { kwh, eur }] of Object.entries(tranches)) {
      sum[key] ??= { kwh: 0, eur: 0 };
      sum[key].kwh += kwh;
      sum[key].eur += eur;
    }
  }
  return sum;
}

// The devices shown or hidden by hand, kept in the browser.
const DEVICES_KEY = "tempo_planner.chart_devices";

// How a day is counted: "tempo" or "calendar", kept in the browser.
const DAY_MODE_KEY = "tempo_planner.day_mode";

// Where the energy card was last shown, noted by the card itself: the way back to it.
const CARD_KEY = "tempo_planner.card_path";

function storedCardPath() {
  try {
    const path = localStorage.getItem(CARD_KEY);
    // A page of this Home Assistant, nothing else.
    return path && /^\/[^/\\]/.test(path) ? path : null;
  } catch {
    return null;
  }
}

function storedDayMode() {
  try {
    return localStorage.getItem(DAY_MODE_KEY) === "calendar" ? "calendar" : "tempo";
  } catch {
    return "tempo";
  }
}

function storedDevices() {
  try {
    return JSON.parse(localStorage.getItem(DEVICES_KEY)) || {};
  } catch {
    return {};
  }
}

// The colour of each Tempo day under the power chart.
const DAY_COLORS = {
  light: { blue: "#1e88e5", white: "#b0bec5", red: "#e53935" },
  dark: { blue: "#338ced", white: "#cfd8dc", red: "#eb6263" },
};
// The energy bars: a colour per Tempo colour, lighter for its off-peak hours.
// Stacked in this order, from the bottom.
const TRANCHES = [
  "blue_offpeak",
  "blue_peak",
  "white_offpeak",
  "white_peak",
  "red_offpeak",
  "red_peak",
  "unknown_offpeak",
  "unknown_peak",
];
const TRANCHE_COLORS = {
  blue_offpeak: "#90caf9",
  blue_peak: "#1e88e5",
  white_offpeak: "#cfd8dc",
  white_peak: "#78909c",
  red_offpeak: "#f4a09e",
  red_peak: "#e53935",
  unknown_offpeak: "#d6d6d6",
  unknown_peak: "#9e9e9e",
};
// What the house got besides the grid, stacked on the energy bars.
// The shedding's share is an estimate, hatched like on the power chart.
const SAVINGS = ["solar", "battery", "shed"];
const SAVING_COLORS = {
  light: { solar: "#f2a600", battery: "#00b894", shed: "url(#shed-hatch)" },
  dark: { solar: "#d28e05", battery: "#00a888", shed: "url(#shed-hatch)" },
};
// What the grid gave the car and the battery: hatched over the tranche's colour.
const TAKERS = ["car", "charge"];
const TAKER_COLORS = { car: "#7e57c2", charge: "#00a888" };
// The power form shares some field names with the appliance form.
const POWER_LABELS = { power_entity: "field_power_entity_grid", enabled: "field_power_enabled" };
const DISHWASHER_LABELS = { enabled: "field_dishwasher_enabled" };

// The Settings tab: one card per subject. `keys` are the integration's own
// settings (saved in its config entry); `extra` adds the shedding's or the
// dishwasher's, saved apart.
const SETTINGS_CARDS = [
  {
    id: "tempo",
    icon: "mdi:calendar-star",
    keys: [
      "tomorrow_color_entity",
      "today_color_entity",
      "tariff_period_entity",
      "offpeak_start",
      "offpeak_end",
      "weather_entity",
      "forecast_offset_c",
      "rte_client_id",
      "rte_client_secret",
    ],
    group: {
      title: "settings_prices",
      keys: ["blue", "white", "red"].flatMap((c) =>
        ["offpeak", "peak"].map((p) => `price_${c}_${p}_entity`),
      ),
    },
  },
  {
    id: "house",
    icon: "mdi:home-lightning-bolt",
    keys: ["house_energy_entity", "car_energy_entity", "grid_energy_entity", "peak_load_kwh", "peak_load_days", "max_power_kw"],
    extra: "power",
  },
  {
    id: "heating",
    icon: "mdi:home-thermometer",
    keys: [],
    extra: "heating",
  },
  {
    id: "battery",
    icon: "mdi:home-battery",
    keys: [
      "battery_soc_entity",
      "battery_capacity_kwh",
      "battery_reserve_pct",
      "battery_charge_kw",
      "battery_charge_entity",
      "battery_power_entity",
      "inverter_kw",
      "battery_min_gain_ct",
    ],
  },
  {
    id: "car",
    icon: "mdi:car-electric",
    keys: [
      "car_soc_entity",
      "car_plugged_entity",
      "car_charging_entity",
      "car_target_entity",
      "car_capacity_kwh",
      "car_charge_kw",
      "car_target_pct",
      "car_min_kwh",
      "car_reserve_pct",
      "car_daily_kwh",
      "car_starts_at_offpeak",
      "car_start",
      "trip_calendar_entity",
      "trip_keyword",
    ],
  },
  {
    id: "solar",
    icon: "mdi:solar-power",
    keys: ["solar_tomorrow_entity", "solar_peak_entity", "resale_ct"],
  },
  {
    id: "billed",
    icon: "mdi:meter-electric",
    keys: ["conso_api_token", "billed_total_entity", "billed_offpeak_entity", "billed_peak_entity"],
    group: {
      title: "settings_billed_registers",
      keys: ["blue", "white", "red"].flatMap((c) =>
        ["offpeak", "peak"].map((p) => `billed_${c}_${p}_entity`),
      ),
    },
  },
  {
    id: "dishwasher",
    icon: "mdi:dishwasher",
    keys: ["dishwasher_minutes", "dishwasher_solar_kwh"],
    extra: "dishwasher",
  },
];

// The settings' names and help, by language.
const SETTING_TEXTS = {
  "en": {
    "label": {
      "tomorrow_color_entity": "Tomorrow's Tempo colour",
      "today_color_entity": "Today's Tempo colour",
      "tariff_period_entity": "Linky's current tariff period",
      "solar_tomorrow_entity": "Solar forecast for tomorrow",
      "solar_peak_entity": "Solar peak time tomorrow",
      "battery_soc_entity": "Home battery charge",
      "car_soc_entity": "Car battery charge",
      "car_plugged_entity": "Car plugged in",
      "car_charging_entity": "Car charging",
      "trip_calendar_entity": "Trip calendar",
      "car_target_entity": "Car charge target",
      "house_energy_entity": "House energy meter (kWh, for the history)",
      "car_energy_entity": "Charger energy meter (kWh)",
      "grid_energy_entity": "Grid energy meter of your own (kWh)",
      "conso_api_token": "Conso API token",
      "billed_total_entity": "Billed meter, everything",
      "billed_offpeak_entity": "Or a billed off-peak meter",
      "billed_peak_entity": "Billed peak meter",
      "billed_blue_offpeak_entity": "Register, blue off-peak",
      "billed_blue_peak_entity": "Register, blue peak",
      "billed_white_offpeak_entity": "Register, white off-peak",
      "billed_white_peak_entity": "Register, white peak",
      "billed_red_offpeak_entity": "Register, red off-peak",
      "billed_red_peak_entity": "Register, red peak",
      "price_blue_offpeak_entity": "Price, blue off-peak",
      "price_blue_peak_entity": "Price, blue peak",
      "price_white_offpeak_entity": "Price, white off-peak",
      "price_white_peak_entity": "Price, white peak",
      "price_red_offpeak_entity": "Price, red off-peak",
      "price_red_peak_entity": "Price, red peak",
      "offpeak_start": "Off-peak start",
      "offpeak_end": "Off-peak end",
      "max_power_kw": "Power for the night's planned loads",
      "peak_load_kwh": "House consumption during peak hours",
      "peak_load_days": "Days of history",
      "battery_capacity_kwh": "Home battery capacity",
      "battery_reserve_pct": "Home battery reserve",
      "battery_charge_kw": "Home battery grid charging power",
      "battery_charge_entity": "Grid charge to drive",
      "battery_power_entity": "Grid charging power to drive",
      "inverter_kw": "Inverter rated power",
      "resale_ct": "Resale price",
      "battery_min_gain_ct": "Minimum saving to charge the battery from the grid",
      "car_capacity_kwh": "Car battery capacity",
      "car_charge_kw": "Charger power",
      "car_target_pct": "Car charge target",
      "dishwasher_minutes": "Dishwasher programme length",
      "dishwasher_solar_kwh": "Solar forecast for a daytime dishwasher run",
      "car_min_kwh": "Minimum car charge",
      "car_reserve_pct": "Car reserve",
      "car_daily_kwh": "Car energy a day",
      "trip_keyword": "Trip keyword",
      "car_starts_at_offpeak": "The car follows its own charge program",
      "car_start": "Start time of the car's charge",
      "weather_entity": "Weather forecast",
      "forecast_offset_c": "Local temperature offset",
      "rte_client_id": "RTE application: client ID",
      "rte_client_secret": "RTE application: client secret"
    },
    "help": {
      "tomorrow_color_entity": "The colour of the next Tempo day (for example the RTE Tempo integration's next colour, or Jour Tempo's colour tomorrow). Leave both colours empty to have them read from RTE by the planner, without any other integration.",
      "today_color_entity": "The colour of the current Tempo day (e.g. the current colour from the RTE Tempo integration, or Jour Tempo's colour today, whose days left are then used too). The night is billed at its off-peak price; unknown counts as white. Read from RTE when tomorrow's colour is left empty.",
      "tariff_period_entity": "The tariff period in progress, read from the Linky by a TIC module (the Teleinfo integration's current tariff period, or the meter's own HPJB, HCJR…). The colour it bills today then wins over the announced one, which takes over when the meter is not read. Tomorrow's colour still comes from the setting above or RTE.",
      "solar_tomorrow_entity": "Energy expected tomorrow, in kWh.",
      "solar_peak_entity": "Time of tomorrow's highest solar power.",
      "battery_soc_entity": "State of charge of the home battery, in %.",
      "battery_charge_entity": "Optional: the planner then drives the battery. Switched on in the night's slot and off at its end or when the battery reaches its target, by anything on and off drive: an EcoFlow charging window (set up in the app over the off-peak hours, self-powered mode), or an input_boolean your own automation follows. The planner owns it: switched on by hand, it is switched off again. Empty: the plan only observes.",
      "battery_power_entity": "Optional, in W or kW: the charge is then spread over the night at the power that just reaches the target as the off-peak hours end (up to the grid charging power). Without it, the charge runs at that power, as late as possible.",
      "car_soc_entity": "State of charge of the car, in %.",
      "car_plugged_entity": "A binary sensor, or a plug status that reads \"plugged\" when connected.",
      "car_charging_entity": "A binary sensor that is on while the car charges. With the car's level, it shows in the daily review when the car actually charged.",
      "trip_calendar_entity": "Events whose title contains the trip keyword mark a long trip: the car is filled the night before.",
      "car_target_entity": "The car's own target, in %. Without it, the target in the settings is used.",
      "house_energy_entity": "An energy meter of what the house uses (kWh, with long-term statistics), not the grid import. Its history replaces the peak-hour consumption setting.",
      "car_energy_entity": "An energy meter of the car's charger (kWh, with long-term statistics). Only when the house meter above includes the charger: its hourly consumption is then taken out of the house history.",
      "grid_energy_entity": "What the Energy tab counts as drawn from the grid, instead of the Energy dashboard's import (kWh, with long-term statistics). Useful when the dashboard reads the Linky: without it, the billed meters would be compared with themselves.",
      "conso_api_token": "Without hardware: the Linky's index read from Enedis once a day, a day late, by Conso API (conso.boris.sh). Give your consent there, then paste the token it gives. It is kept in Home Assistant and only sent to Conso API. With billed meters below, it gives the days before their first reading.",
      "billed_total_entity": "What the bill counts, to compare with the energy computed here: a meter with long-term statistics, such as the consumption an Enedis import gives (ha-linky, MyElectricalData), a day late. It is split by the off-peak hours set here. Only hourly data compares well: days imported as one daily value do not.",
      "billed_peak_entity": "Instead of the meter above, when the off-peak and peak energy come apart.",
      "billed_red_peak_entity": "Without hardware, the two meters above. With a module on the Linky's customer output (TIC), its six Tempo registers instead: exact, and live.",
      "price_red_peak_entity": "Prices in EUR/kWh. Without an entity, a default Tempo price is used (blue 0.1356 / 0.1654, white 0.1536 / 0.1921, red 0.1611 / 0.73).",
      "max_power_kw": "The battery, the car and the dishwasher together: the hard threshold (the subscription) minus what the house uses at night.",
      "peak_load_kwh": "Energy the house uses between the end and the start of the off-peak hours, before solar. Used when no house consumption entity is chosen or its history is still empty.",
      "peak_load_days": "How many past days are averaged to learn the peak-hour consumption: days of tomorrow's colour when at least 3 are known, otherwise the most recent days.",
      "battery_min_gain_ct": "Per kWh given back by the battery, after its losses. Set it to what a cycle costs in wear: battery price divided by its guaranteed cycles and capacity.",
      "car_target_pct": "Used when no target entity is set.",
      "dishwasher_solar_kwh": "On a blue day with at least this much solar forecast, the dishwasher runs around the solar peak.",
      "car_min_kwh": "Below this, no charge is planned.",
      "car_reserve_pct": "Level always kept on white and red nights, for the unexpected.",
      "car_daily_kwh": "Used until the daily reviews have learnt it from the car's level.",
      "trip_keyword": "Calendar events whose title contains it are trips.",
      "car_starts_at_offpeak": "On for a car that follows its own charge program (it starts as the off-peak hours open, or at the time below). Off for a charger the planner drives: the charge then ends just before the end of the off-peak hours.",
      "car_start": "Only for a car that follows its own program: the time set in it, within the off-peak hours. Empty: as the off-peak hours open.",
      "inverter_kw": "Solar and battery reach the house through the hybrid inverter: together, they never deliver more.",
      "resale_ct": "What the grid pays for the energy sold.",
      "weather_entity": "Its daily forecast gives the probable colour of the next days, until RTE gives theirs: the colder, the likelier white, then red. Only an estimate.",
      "forecast_offset_c": "How much warmer than France's average the forecast's place is in winter: about +1 °C in the west, -1 °C in the north-east, -2 °C in the mountains. Leave 0 when unsure.",
      "rte_client_id": "Optional: RTE's forecast of the consumption, less the wind production expected from the wind forecast of ten large cities (Open-Meteo), gives better probable colours. Create a free account on data.rte-france.com, subscribe an application to the Consumption API, and copy its IDs here.",
      "rte_client_secret": "Kept once saved, and never shown again: leave empty to keep it, or type a new one. Cleared with the client ID."
    }
  },
  "fr": {
    "label": {
      "tomorrow_color_entity": "Couleur Tempo de demain",
      "today_color_entity": "Couleur Tempo du jour",
      "tariff_period_entity": "Période tarifaire en cours du Linky",
      "solar_tomorrow_entity": "Prévision solaire de demain",
      "solar_peak_entity": "Heure du pic solaire de demain",
      "battery_soc_entity": "Charge de la batterie domestique",
      "car_soc_entity": "Charge de la voiture",
      "car_plugged_entity": "Voiture branchée",
      "car_charging_entity": "Voiture en charge",
      "trip_calendar_entity": "Calendrier des voyages",
      "car_target_entity": "Objectif de charge de la voiture",
      "house_energy_entity": "Compteur d'énergie de la maison (kWh, pour l'historique)",
      "car_energy_entity": "Compteur d'énergie de la borne (kWh)",
      "grid_energy_entity": "Votre propre compteur réseau (kWh)",
      "conso_api_token": "Jeton Conso API",
      "billed_total_entity": "Compteur facturé, tout compris",
      "billed_offpeak_entity": "Ou un compteur facturé heures creuses",
      "billed_peak_entity": "Compteur facturé heures pleines",
      "billed_blue_offpeak_entity": "Registre bleu heures creuses",
      "billed_blue_peak_entity": "Registre bleu heures pleines",
      "billed_white_offpeak_entity": "Registre blanc heures creuses",
      "billed_white_peak_entity": "Registre blanc heures pleines",
      "billed_red_offpeak_entity": "Registre rouge heures creuses",
      "billed_red_peak_entity": "Registre rouge heures pleines",
      "price_blue_offpeak_entity": "Tarif bleu heures creuses",
      "price_blue_peak_entity": "Tarif bleu heures pleines",
      "price_white_offpeak_entity": "Tarif blanc heures creuses",
      "price_white_peak_entity": "Tarif blanc heures pleines",
      "price_red_offpeak_entity": "Tarif rouge heures creuses",
      "price_red_peak_entity": "Tarif rouge heures pleines",
      "offpeak_start": "Début des heures creuses",
      "offpeak_end": "Fin des heures creuses",
      "max_power_kw": "Puissance pour les charges planifiées de la nuit",
      "peak_load_kwh": "Consommation de la maison en heures pleines",
      "peak_load_days": "Jours d'historique",
      "battery_capacity_kwh": "Capacité de la batterie domestique",
      "battery_reserve_pct": "Réserve de la batterie domestique",
      "battery_charge_kw": "Puissance de charge de la batterie sur le réseau",
      "battery_charge_entity": "Charge sur le réseau à piloter",
      "battery_power_entity": "Puissance de charge sur le réseau à piloter",
      "inverter_kw": "Puissance de l'onduleur",
      "resale_ct": "Prix de revente",
      "battery_min_gain_ct": "Gain minimal pour charger la batterie sur le réseau",
      "car_capacity_kwh": "Capacité de la batterie de la voiture",
      "car_charge_kw": "Puissance de la borne",
      "car_target_pct": "Objectif de charge de la voiture",
      "dishwasher_minutes": "Durée du programme du lave-vaisselle",
      "dishwasher_solar_kwh": "Prévision solaire pour un lavage en journée",
      "car_min_kwh": "Charge minimale de la voiture",
      "car_reserve_pct": "Réserve de la voiture",
      "car_daily_kwh": "Énergie de la voiture par jour",
      "trip_keyword": "Mot-clé de voyage",
      "car_starts_at_offpeak": "La voiture suit son propre programme de charge",
      "car_start": "Heure de départ de la charge de la voiture",
      "weather_entity": "Prévision météo",
      "forecast_offset_c": "Écart de température local",
      "rte_client_id": "Application RTE : ID client",
      "rte_client_secret": "Application RTE : ID secret"
    },
    "help": {
      "tomorrow_color_entity": "La couleur du prochain jour Tempo (par exemple la prochaine couleur de l'intégration RTE Tempo, ou la couleur de demain de Jour Tempo). Laissez les deux couleurs vides pour que le planificateur les lise lui-même chez RTE, sans autre intégration.",
      "today_color_entity": "La couleur du jour Tempo en cours (par exemple la couleur actuelle de l'intégration RTE Tempo, ou la couleur d'aujourd'hui de Jour Tempo, dont les jours restants servent alors aussi). La nuit est facturée à son tarif heures creuses ; inconnue, elle compte comme blanc. Lue chez RTE quand la couleur de demain est laissée vide.",
      "tariff_period_entity": "La période tarifaire en cours, lue sur le Linky par un module TIC (« Période tarifaire en cours » de l'intégration Teleinfo, ou les codes du compteur : HPJB, HCJR…). La couleur qu'il facture aujourd'hui passe alors avant celle annoncée, qui prend le relais quand le compteur n'est pas lu. La couleur de demain vient toujours du réglage ci-dessus ou de RTE.",
      "solar_tomorrow_entity": "Énergie attendue demain, en kWh.",
      "solar_peak_entity": "Heure de la plus forte puissance solaire prévue demain.",
      "battery_soc_entity": "Niveau de charge de la batterie de la maison, en %.",
      "battery_charge_entity": "Facultatif : le planificateur pilote alors la batterie. Activée dans le créneau de la nuit, coupée à sa fin ou dès que la batterie atteint son objectif, par tout ce qui s'allume et s'éteint : une plage de charge EcoFlow (créée dans l'application sur les heures creuses, en mode autonome), ou un input_boolean que suit votre propre automatisation. Le planificateur en a la main : allumée à la main, elle est recoupée. Vide : le plan se contente d'observer.",
      "battery_power_entity": "Facultatif, en W ou kW : la charge est alors étalée sur la nuit, à la puissance qui atteint juste l'objectif à la fin des heures creuses (au plus la puissance de charge sur le réseau). Sans elle, la charge se fait à cette puissance, le plus tard possible.",
      "car_soc_entity": "Niveau de charge de la voiture, en %.",
      "car_plugged_entity": "Un capteur binaire, ou un état du branchement qui vaut « plugged » quand elle est branchée.",
      "car_charging_entity": "Un capteur binaire actif pendant la charge de la voiture. Avec le niveau de la voiture, il montre dans le bilan quotidien quand elle a réellement chargé.",
      "trip_calendar_entity": "Les événements dont le titre contient le mot-clé de voyage signalent un long trajet : la voiture est remplie la veille.",
      "car_target_entity": "L'objectif réglé dans la voiture, en %. Sans lui, celui des réglages est utilisé.",
      "house_energy_entity": "Un compteur d'énergie de ce que consomme la maison (kWh, avec statistiques à long terme), pas le soutirage réseau. Son historique remplace le réglage de consommation en heures pleines.",
      "car_energy_entity": "Un compteur d'énergie de la borne de la voiture (kWh, avec statistiques à long terme). Seulement si le compteur de la maison ci-dessus inclut la borne : sa consommation horaire est alors retirée de l'historique de la maison.",
      "grid_energy_entity": "Ce que l'onglet Énergie compte comme soutiré du réseau, à la place de l'achat du tableau de bord Énergie (kWh, avec statistiques à long terme). Utile quand le tableau de bord lit le Linky : sans lui, les compteurs facturés seraient comparés à eux-mêmes.",
      "conso_api_token": "Sans matériel : les index du Linky lus chez Enedis une fois par jour, avec un jour de retard, par Conso API (conso.boris.sh). Donnez-y votre consentement, puis collez le jeton qu'il donne. Il est gardé dans Home Assistant et n'est envoyé qu'à Conso API. Avec des compteurs facturés ci-dessous, il donne les jours d'avant leur premier relevé.",
      "billed_total_entity": "Ce que compte la facture, pour le comparer à l'énergie calculée ici : un compteur avec statistiques à long terme, comme la consommation qu'importe une source Enedis (ha-linky, MyElectricalData), avec un jour de retard. Il est réparti selon les heures creuses réglées ici. Seules les données horaires se comparent bien : pas les jours importés en une seule valeur journalière.",
      "billed_peak_entity": "À la place du compteur ci-dessus, quand l'énergie des heures creuses et des heures pleines arrive séparée.",
      "billed_red_peak_entity": "Sans matériel, les deux compteurs ci-dessus. Avec un module sur la sortie client du Linky (TIC), ses six registres Tempo à la place : exacts, et en direct.",
      "price_red_peak_entity": "Tarifs en €/kWh. Sans entité, un tarif Tempo par défaut est utilisé (bleu 0,1356 / 0,1654, blanc 0,1536 / 0,1921, rouge 0,1611 / 0,73).",
      "max_power_kw": "La batterie, la voiture et le lave-vaisselle ensemble : le seuil dur (l'abonnement) moins ce que la maison consomme la nuit.",
      "peak_load_kwh": "Énergie consommée entre la fin et le début des heures creuses, avant le solaire. Utilisée sans entité de consommation de la maison, ou tant que son historique est vide.",
      "peak_load_days": "Nombre de jours passés dont la moyenne donne la consommation en heures pleines : des jours de la couleur de demain s'il y en a au moins 3, sinon les plus récents.",
      "battery_min_gain_ct": "Par kWh restitué par la batterie, après ses pertes. À régler sur ce que coûte un cycle en usure : prix de la batterie divisé par ses cycles garantis et sa capacité.",
      "car_target_pct": "Utilisé quand aucune entité d'objectif n'est choisie.",
      "dishwasher_solar_kwh": "Un jour bleu avec au moins cette prévision solaire, le lave-vaisselle tourne autour du pic solaire.",
      "car_min_kwh": "En dessous, aucune charge n'est prévue.",
      "car_reserve_pct": "Niveau toujours gardé les nuits blanches et rouges, pour l'imprévu.",
      "car_daily_kwh": "Utilisée tant que les bilans quotidiens ne l'ont pas apprise à partir du niveau de la voiture.",
      "trip_keyword": "Les événements du calendrier dont le titre le contient sont des voyages.",
      "car_starts_at_offpeak": "Activé pour une voiture qui suit son propre programme de charge (elle démarre à l'ouverture des heures creuses, ou à l'heure indiquée dessous). Désactivé pour une borne pilotée par le planificateur : la charge finit alors juste avant la fin des heures creuses.",
      "car_start": "Seulement pour une voiture qui suit son propre programme : l'heure qui y est réglée, pendant les heures creuses. Vide : à l'ouverture des heures creuses.",
      "inverter_kw": "Le solaire et la batterie passent par l'onduleur hybride : ensemble, ils ne fournissent jamais plus.",
      "resale_ct": "Ce que le réseau paie pour l'énergie vendue.",
      "weather_entity": "Sa prévision quotidienne donne la couleur probable des prochains jours, en attendant celle de RTE : plus il fait froid, plus le blanc, puis le rouge, sont probables. Ce n'est qu'une estimation.",
      "forecast_offset_c": "De combien le lieu de la prévision est plus chaud que la moyenne de la France en hiver : environ +1 °C dans l'Ouest, -1 °C dans le Nord-Est, -2 °C en montagne. Laissez 0 dans le doute.",
      "rte_client_id": "Facultatif : la prévision de consommation de RTE, moins la production éolienne attendue d'après le vent prévu dans dix grandes villes (Open-Meteo), donne de meilleures couleurs probables. Créez un compte gratuit sur data.rte-france.com, abonnez une application à l'API Consumption, et copiez ici ses identifiants.",
      "rte_client_secret": "Gardé une fois enregistré, et jamais réaffiché : laissez vide pour le garder, ou saisissez-en un nouveau. Effacé avec l'ID client."
    }
  }
};

// The heating's settings as the backend takes them: empty fields cleared.
function cleanHeating(heating) {
  const clean = { ...heating };
  for (const key of ["outdoor_entity", "appliance_id", "preheat_not_before"]) {
    if (!clean[key]) clean[key] = null;
  }
  for (const key of ["indoor_entities", "preheat_entities"]) clean[key] = (clean[key] || []).filter(Boolean);
  return clean;
}

// Power settings as the backend takes them: empty fields cleared.
function cleanPower(power) {
  const clean = { ...power };
  for (const key of Object.keys(clean)) {
    if (clean[key] === "" || clean[key] === undefined) clean[key] = null;
  }
  clean.soft_limits = Object.fromEntries(
    Object.entries(clean.soft_limits || {}).filter(([, v]) => v !== null && v !== "" && v !== undefined),
  );
  return clean;
}

// The setup wizard: its steps, each a settings card of its own, between a
// welcome and a summary. Each step saves as its card would, or is skipped.
const PRICE_KEYS = ["blue", "white", "red"].flatMap((c) =>
  ["offpeak", "peak"].map((p) => `price_${c}_${p}_entity`),
);
const WIZARD_STEPS = [
  { id: "welcome", icon: "mdi:hand-wave", title: "wizard_welcome", help: "wizard_welcome_help" },
  {
    id: "wizard_tempo",
    icon: "mdi:calendar-star",
    title: "wizard_tempo",
    help: "wizard_tempo_help",
    keys: ["tomorrow_color_entity", "today_color_entity", "tariff_period_entity", "weather_entity"],
  },
  {
    id: "wizard_contract",
    icon: "mdi:file-sign",
    title: "wizard_contract",
    help: "wizard_contract_help",
    keys: ["offpeak_start", "offpeak_end", "max_power_kw"],
    group: { title: "settings_prices", keys: PRICE_KEYS },
  },
  { id: "wizard_appliances", icon: "mdi:power-plug", title: "wizard_appliances", help: "wizard_appliances_help", appliances: true },
  {
    id: "wizard_battery",
    icon: "mdi:home-battery",
    title: "wizard_battery",
    help: "wizard_battery_help",
    keys: [
      "battery_soc_entity",
      "battery_capacity_kwh",
      "battery_reserve_pct",
      "battery_charge_kw",
      "inverter_kw",
      "battery_charge_entity",
    ],
  },
  {
    id: "wizard_shedding",
    icon: "mdi:home-lightning-bolt",
    title: "wizard_shedding",
    help: "wizard_shedding_help",
    keys: ["house_energy_entity"],
    extra: "power",
    simple: true,
  },
  { id: "wizard_heating", icon: "mdi:home-thermometer", title: "wizard_heating", help: "wizard_heating_help", keys: [], extra: "heating" },
  { id: "summary", icon: "mdi:check-circle-outline", title: "wizard_summary", help: "wizard_summary_help" },
];
// The shedding's settings the wizard asks: the delays keep their defaults.
const WIZARD_POWER = ["enabled", "power_entity", "house_entity", "soft_limit_kw", "hard_limit_kw", "early_enabled"];
// The suggestions that go to a step's extra settings, not to the integration's.
const WIZARD_EXTRAS = { power: ["power_entity", "house_entity", "hard_limit_kw"], heating: ["outdoor_entity"] };

// The appliances the wizard offers to start from: what to do, and the modes
// it would rather force, the first one the entity offers.
const TEMPLATES = [
  {
    id: "heating",
    icon: "mdi:radiator",
    draft: { behaviour: "reduced", colors: ["red"], hours: "peak" },
    prefer: ["eco", "away", "absent", "hors_gel", "frost_protection", "off"],
  },
  {
    id: "water",
    icon: "mdi:water-boiler",
    draft: { behaviour: "reduced", colors: ["red"], hours: "peak" },
    prefer: ["off", "eco", "eco_plus", "vacation", "away"],
  },
  { id: "plug", icon: "mdi:power-socket-eu", draft: { behaviour: "off", colors: ["red"], hours: "peak" } },
  { id: "alert", icon: "mdi:bell-ring-outline", draft: { behaviour: "alert", colors: ["red"], hours: "peak" } },
];

// The first of the modes wanted that an entity offers, whatever its case.
function preferred(modes, wanted) {
  for (const want of wanted) {
    const found = modes.find((mode) => String(mode).toLowerCase() === want);
    if (found !== undefined) return found;
  }
  return null;
}

const EMPTY = {
  name: "",
  entity_id: "",
  behaviour: "off",
  reduced_option: null,
  running_entity: null,
  running_above: 50,
  running_states: "on",
  colors: ["red"],
  hours: "peak",
  notify: null,
  priority: 0,
  power_entity: null,
  power_kw: null,
  backup_entity: null,
  enabled: true,
  hard_only: false,
  keep_entity: null,
  keep_at: null,
  early_return: false,
  early_kw: null,
  schedule_blue: null,
  schedule_white: null,
  schedule_red: null,
  normal_option: null,
};

// The last chart of each range, kept while Home Assistant's page stays open:
// shown at once when the panel opens again, then refreshed.
const chartCache = new Map();
// The energy tab's data, by period, likewise.
const energyCache = new Map();

// A local date as the backend writes it.
function isoDay(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function addDays(iso, days) {
  const date = localDay(iso);
  date.setDate(date.getDate() + days);
  return isoDay(date);
}

// The first and last Tempo days of the day, week, month or Tempo year of a day.
function periodOf(scale, iso) {
  const date = localDay(iso);
  if (scale === "day") return [iso, iso];
  if (scale === "week") {
    const monday = addDays(iso, -((date.getDay() + 6) % 7));
    return [monday, addDays(monday, 6)];
  }
  if (scale === "month") {
    const first = new Date(date.getFullYear(), date.getMonth(), 1);
    const last = new Date(date.getFullYear(), date.getMonth() + 1, 0);
    return [isoDay(first), isoDay(last)];
  }
  // The Tempo year starts on 1 September.
  const year = date.getMonth() >= 8 ? date.getFullYear() : date.getFullYear() - 1;
  return [`${year}-09-01`, `${year + 1}-08-31`];
}

// The same day in the period before or after.
function shiftPeriod(scale, iso, step) {
  if (scale === "day") return addDays(iso, step);
  if (scale === "week") return addDays(iso, 7 * step);
  const date = localDay(iso);
  const months = scale === "month" ? step : 12 * step;
  return isoDay(new Date(date.getFullYear(), date.getMonth() + months, 1));
}

// An hour as a day of one period, to add it up like days.
function hourAsDay(hour) {
  const period = hour.offpeak ? "offpeak" : "peak";
  const day = { color: hour.color };
  for (const [key, value] of Object.entries(hour)) {
    if (typeof value === "number") day[`${period}_${key}`] = value;
  }
  return day;
}

// A day as the backend writes it ("2026-11-30"), at local midnight.
function localDay(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
}

// kWh and euros of each tranche over some days; the days of each colour too.
// `saved` holds solar, battery and export by period ("solar_peak"…).
function sumDays(days) {
  const zero = () => ({ kwh: 0, eur: 0 });
  const totals = Object.fromEntries(TRANCHES.map((k) => [k, zero()]));
  const saved = {};
  for (const name of [...SAVINGS, "export"]) {
    for (const period of ["offpeak", "peak"]) saved[`${name}_${period}`] = zero();
  }
  // The sale given up: solar used rather than sold, as produced and through the battery.
  const lost = { offpeak: zero(), peak: zero() };
  const count = {};
  // By tranche, and by period for all colours: what the car and the battery took.
  const uses = Object.fromEntries(TRANCHES.map((k) => [k, { car: zero(), charge: zero() }]));
  const taken = {};
  for (const name of TAKERS) {
    for (const period of ["offpeak", "peak"]) taken[`${name}_${period}`] = zero();
  }
  for (const d of days) {
    // A calendar day's early hours: the Tempo day before's off-peak ones.
    const parts = [
      ["offpeak", "offpeak", d.color],
      ["peak", "peak", d.color],
      ...(d.early_color ? [["early", "offpeak", d.early_color]] : []),
    ];
    for (const [part, period, color] of parts) {
      const t = totals[`${color}_${period}`] ?? totals[`unknown_${period}`];
      t.kwh += d[`${part}_kwh`] ?? 0;
      t.eur += d[`${part}_eur`] ?? 0;
      for (const name of [...SAVINGS, "export"]) {
        saved[`${name}_${period}`].kwh += d[`${part}_${name}_kwh`] ?? 0;
        saved[`${name}_${period}`].eur += d[`${part}_${name}_eur`] ?? 0;
      }
      for (const name of ["solar", "battery"]) {
        lost[period].eur += d[`${part}_${name}_lost_eur`] ?? 0;
      }
      const tranche = uses[`${color}_${period}`] ?? uses[`unknown_${period}`];
      for (const name of TAKERS) {
        for (const unit of ["kwh", "eur"]) {
          const v = d[`${part}_${name}_${unit}`] ?? 0;
          tranche[name][unit] += v;
          taken[`${name}_${period}`][unit] += v;
        }
      }
    }
    count[d.color] = (count[d.color] || 0) + 1;
  }
  return { totals, saved, count, uses, taken, lost };
}

// The days the billed meters cover: what was computed and what was billed,
// by period. A calendar day's early hours count in its off-peak ones.
function compareBilled(days) {
  const side = () => ({ offpeak: { kwh: 0, eur: 0 }, peak: { kwh: 0, eur: 0 } });
  const computed = side();
  const billed = side();
  const covered = days.filter((d) => d.billed_peak_kwh !== undefined);
  for (const d of covered) {
    for (const unit of ["kwh", "eur"]) {
      for (const period of ["offpeak", "peak"]) {
        computed[period][unit] += d[`${period}_${unit}`] ?? 0;
        billed[period][unit] += d[`billed_${period}_${unit}`] ?? 0;
      }
      computed.offpeak[unit] += d[`early_${unit}`] ?? 0;
    }
  }
  return { days: covered.length, computed, billed };
}

// Whether the house has a source of savings: solar, a battery, appliances to shed.
function hasSaving(e, name) {
  return !!e[{ shed: "shedding" }[name] || name];
}

// Two amounts added.
function plus(...items) {
  return {
    kwh: items.reduce((s, t) => s + t.kwh, 0),
    eur: items.reduce((s, t) => s + t.eur, 0),
  };
}

// ha-form and its selectors are loaded on demand by the frontend: opening a
// card editor pulls them in.
let formsLoaded;
function loadForms() {
  if (!formsLoaded) {
    formsLoaded = (async () => {
      if (customElements.get("ha-form") && customElements.get("ha-selector")) return;
      const helpers = await window.loadCardHelpers();
      for (const config of [
        { type: "entities", entities: [] },
        { type: "tile", entity: "sun.sun" },
      ]) {
        const card = await helpers.createCardElement(config);
        await card.constructor.getConfigElement?.();
      }
      await customElements.whenDefined("ha-form");
    })();
  }
  return formsLoaded;
}

class TempoPlannerPanel extends LitElement {
  static properties = {
    hass: { attribute: false },
    narrow: { type: Boolean },
    route: { attribute: false },
    panel: { attribute: false },
    _tab: { state: true },
    _snapshot: { state: true },
    _draft: { state: true },
    _error: { state: true },
    _formError: { state: true },
    _saving: { state: true },
    _formsReady: { state: true },
    _chart: { state: true },
    _chartHours: { state: true },
    _chartWidth: { state: true },
    _chartError: { state: true },
    _hover: { state: true },
    _devicesShown: { state: true },
    _devicesOpen: { state: true },
    _announceDraft: { state: true },
    _announceError: { state: true },
    _announceNote: { state: true },
    _energy: { state: true },
    _energyError: { state: true },
    _energyScale: { state: true },
    _energyAnchor: { state: true },
    _energyUnit: { state: true },
    _calMonth: { state: true },
    _settings: { state: true },
    _setDrafts: { state: true },
    _setErrors: { state: true },
    _setNotes: { state: true },
    _setSaving: { state: true },
    _energyWidth: { state: true },
    _energyHover: { state: true },
    // The ring of uses: the family opened, the slice pointed at, the families left out.
    _usageOpen: { state: true },
    _usageActive: { state: true },
    _usageHidden: { state: true },
    _usages: { state: true },
    _todayEnergy: { state: true },
    // The day the energy card shows; null: the day in progress.
    _todayDay: { state: true },
    // How a day is counted, on the Now card and in the Energy and Uses tabs:
    // "tempo" or "calendar".
    _dayMode: { state: true },
    // The setup wizard: the step shown (null: closed), what it read, what it suggested.
    _wizStep: { state: true },
    _wizBusy: { state: true },
    _setup: { state: true },
    _wizMarks: { state: true },
    _template: { state: true },
  };

  constructor() {
    super();
    this._tab = "now";
    this._snapshot = null;
    this._draft = null;
    this._error = null;
    this._formError = null;
    this._saving = false;
    this._formsReady = false;
    this._chartHours = 24;
    this._chart = chartCache.get(this._chartHours) ?? null;
    this._chartWidth = 0;
    this._hover = null;
    this._devicesShown = storedDevices();
    this._dayMode = storedDayMode();
    this._energy = null;
    this._energyScale = "day";
    // A day of the period shown; null: today.
    this._energyAnchor = null;
    this._energyUnit = "kwh";
    this._energyWidth = 0;
    this._energyHover = null;
    this._usageOpen = null;
    this._usageActive = null;
    this._usageHidden = storedHidden();
    this._wizStep = null;
  }

  connectedCallback() {
    super.connectedCallback();
    this._cardPath = storedCardPath();
    if (this.hass) this._subscribe();
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._unsubscribe();
    this._stopChart();
    this._stopEnergy();
    cancelAnimationFrame(this._glideFrame);
    this._glideFrame = undefined;
    clearInterval(this._todayTimer);
    this._todayTimer = undefined;
    this._resize?.disconnect();
    this._resize = undefined;
  }

  updated(changed) {
    if (changed.has("hass") && this.hass && !this._unsub) this._subscribe();
    // A house left to set up: the wizard opens by itself, once.
    if (changed.has("_snapshot") && this._snapshot?.setup_pending && this._admin && !this._wizAsked) {
      this._wizAsked = true;
      this._openWizard();
    }
    // The chart refreshes every minute while the Now tab shows it.
    const wanted = this._tab === "now" && !!this._snapshot?.power?.power_entity;
    if (wanted && !this._chartTimer) {
      // Already asked for when the panel opened.
      if (!this._chartLoading && Date.now() - (this._chartAt || 0) > 10000) this._loadChart();
      this._chartTimer = setInterval(() => this._loadChart(), 60000);
    } else if (!wanted) {
      this._stopChart();
    }
    // The energy refreshes every five minutes while a tab shows it.
    const energy = this._tab === "energy" || this._tab === "usages";
    if (energy && !this._energyTimer) {
      if (!this._energy) {
        const [first, last] = this._energyPeriod();
        this._energy = energyCache.get(this._energyKey(first, last)) ?? null;
      }
      if (!this._energyLoading && Date.now() - (this._energyAt || 0) > 60000) this._loadEnergy();
      // Only a period that includes today changes.
      this._energyTimer = setInterval(() => {
        const [first, last] = this._energyPeriod();
        const today = this._dayToday(this._dayMode);
        if (first <= today && today <= last) this._loadEnergy();
      }, 300000);
    } else if (!energy) {
      this._stopEnergy();
    }
    // Today's energy on the Now tab, every five minutes.
    if (this._tab === "now" && this._snapshot && !this._todayTimer) {
      this._loadToday();
      this._todayTimer = setInterval(() => this._loadToday(), 300000);
    } else if (this._tab !== "now" && this._todayTimer) {
      clearInterval(this._todayTimer);
      this._todayTimer = undefined;
    }
    const energyBox = this.shadowRoot.querySelector(".energy-box");
    if (energyBox && energyBox !== this._energyObserved) {
      this._energyResize ??= new ResizeObserver((entries) => {
        this._energyWidth = Math.floor(entries[0].contentRect.width);
      });
      this._energyResize.disconnect();
      this._energyResize.observe(energyBox);
      this._energyObserved = energyBox;
    }
    const box = this.shadowRoot.querySelector(".chart-box");
    if (box && box !== this._observed) {
      this._resize ??= new ResizeObserver((entries) => {
        this._chartWidth = Math.floor(entries[0].contentRect.width);
      });
      this._resize.disconnect();
      this._resize.observe(box);
      this._observed = box;
    }
  }

  async _loadToday() {
    const mode = this._dayMode;
    const day = this._todayDay || this._dayToday(mode);
    try {
      const data = await this.hass.callWS({
        type: "tempo_planner/energy/history",
        first: day,
        last: day,
        devices: true,
        calendar: mode === "calendar",
      });
      // Another day or mode asked for meanwhile: this one is no longer shown.
      if (mode === this._dayMode && day === (this._todayDay || this._dayToday(mode))) {
        this._todayEnergy = { ...data, day, mode };
      }
    } catch (err) {
      // The card stays as it was; the Energy tab tells the error.
    }
  }

  // Show the day before or after, never past today.
  _shiftToday(step) {
    const today = this._dayToday(this._dayMode);
    const day = addDays(this._todayDay || today, step);
    this._todayDay = day >= today ? null : day;
    this._loadToday();
  }

  // Count the days as Tempo does, or from midnight, everywhere; the same dates stay shown.
  _setDayMode(mode) {
    if (mode === this._dayMode) return;
    this._dayMode = mode;
    try {
      localStorage.setItem(DAY_MODE_KEY, mode);
    } catch {
      // Not kept: the choice still holds until the panel closes.
    }
    const today = this._dayToday(mode);
    if (this._todayDay && this._todayDay >= today) this._todayDay = null;
    if (this._snapshot) this._loadToday();
    if (this._tab === "energy" || this._tab === "usages") {
      const anchor = this._energyAnchor && this._energyAnchor >= today ? null : this._energyAnchor;
      this._showEnergy(this._energyScale, anchor);
    } else {
      this._energy = null;
    }
  }

  // The Tempo day / Calendar day switch.
  _renderDayMode() {
    const from = this._snapshot?.offpeak_end || "06:00";
    const modes = [
      ["tempo", this._t("energy_mode_tempo_help", { from })],
      ["calendar", this._t("energy_mode_calendar_help")],
    ];
    return html`<div class="range day-mode" role="group">
      ${modes.map(
        ([m, help]) => html`<button
          class=${this._dayMode === m ? "active" : ""}
          aria-pressed=${this._dayMode === m}
          title=${help}
          @click=${() => this._setDayMode(m)}
        >
          ${this._t(`energy_mode_${m}`)}
        </button>`,
      )}
    </div>`;
  }

  // The day in progress: the Tempo day, or the calendar day.
  _dayToday(mode) {
    return mode === "calendar" ? isoDay(new Date()) : this._tempoToday();
  }

  _dayName(day, today = this._tempoToday()) {
    if (day === today) return this._t("energy_today");
    if (day === addDays(today, -1)) return this._t("energy_yesterday");
    return this._date(day, { weekday: "long", day: "numeric", month: "long" });
  }

  _stopEnergy() {
    clearInterval(this._energyTimer);
    this._energyTimer = undefined;
  }

  // The Tempo day in progress: it starts at the end of the off-peak hours.
  _tempoToday() {
    const [h, m] = (this._snapshot?.offpeak_end || "06:00").split(":").map(Number);
    const now = new Date();
    return isoDay(new Date(now.getTime() - (h * 60 + m) * 60000));
  }

  _energyPeriod() {
    return periodOf(this._energyScale, this._energyAnchor || this._dayToday(this._dayMode));
  }

  // The cache's key of a period: Tempo days and calendar days apart.
  _energyKey(first, last) {
    return `${this._dayMode}|${first}|${last}`;
  }

  // Show another period: from the cache at once, then fresh.
  _showEnergy(scale, anchor) {
    this._energyScale = scale;
    this._energyAnchor = anchor;
    this._energyHover = null;
    this._usageActive = null;
    const [first, last] = this._energyPeriod();
    this._energy = energyCache.get(this._energyKey(first, last)) ?? this._energy;
    this._loadEnergy();
  }

  // Read for what shows them only: the Uses tab, and a day of the Energy tab.
  _wantsDevices() {
    return this._tab === "usages" || this._energyScale === "day";
  }

  async _loadEnergy() {
    const [first, last] = this._energyPeriod();
    const key = this._energyKey(first, last);
    this._energyLoading = true;
    try {
      const data = await this.hass.callWS({
        type: "tempo_planner/energy/history",
        first,
        last,
        hourly: this._energyScale === "day",
        devices: this._wantsDevices(),
        calendar: this._dayMode === "calendar",
      });
      data.key = key;
      energyCache.set(key, data);
      // The period may have changed meanwhile, or the tab, that wants the devices.
      const [nowFirst, nowLast] = this._energyPeriod();
      const enough = data.families || !this._wantsDevices();
      if (key === this._energyKey(nowFirst, nowLast) && enough) this._energy = data;
      this._energyAt = Date.now();
      this._energyError = null;
    } catch (err) {
      this._energyError = err.message || String(err);
    } finally {
      this._energyLoading = false;
    }
  }

  _stopChart() {
    clearInterval(this._chartTimer);
    this._chartTimer = undefined;
  }

  async _loadChart() {
    const hours = this._chartHours;
    this._chartLoading = true;
    try {
      const chart = await this.hass.callWS({ type: "tempo_planner/power/history", hours });
      chartCache.set(hours, chart);
      // The range may have changed meanwhile.
      if (hours === this._chartHours) this._chart = chart;
      this._chartAt = Date.now();
      this._chartError = null;
    } catch (err) {
      this._chartError = err.message || String(err);
    } finally {
      this._chartLoading = false;
    }
  }

  _subscribe() {
    if (this._unsub || !this.hass) return;
    // The history alongside the first snapshot, not after it.
    if (this._tab === "now" && !this._chartLoading) this._loadChart();
    this._unsub = this.hass.connection.subscribeMessage(
      (snapshot) => {
        this._snapshot = snapshot;
      },
      { type: "tempo_planner/subscribe" },
    );
    this._unsub.catch((err) => {
      this._error = err.message || String(err);
      this._unsub = undefined;
    });
  }

  _unsubscribe() {
    if (this._unsub) {
      this._unsub.then((unsub) => unsub()).catch(() => {});
      this._unsub = undefined;
    }
  }

  // --- Texts -----------------------------------------------------------

  _t(key, values = {}) {
    const language = (this.hass?.language || "en").split("-")[0];
    const texts = TEXTS[language] || TEXTS.en;
    let text = texts[key] ?? TEXTS.en[key] ?? key;
    for (const [name, value] of Object.entries(values)) {
      text = text.replaceAll(`{${name}}`, value);
    }
    return text;
  }

  _time(iso) {
    if (!iso) return "";
    const when = new Date(iso);
    const options = { hour: "2-digit", minute: "2-digit" };
    if (when.toDateString() !== new Date().toDateString()) options.weekday = "short";
    return when.toLocaleTimeString(this.hass?.locale?.language || this.hass?.language, options);
  }

  _entityName(entityId) {
    const state = this.hass?.states?.[entityId];
    return state?.attributes?.friendly_name || entityId;
  }

  // To the dashboard, without reloading the page.
  _openCard() {
    history.pushState(null, "", this._cardPath);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }

  // A sensor's power now, in W; null when it can't be read.
  _watts(entityId) {
    const state = entityId ? this.hass?.states?.[entityId] : undefined;
    const value = state ? parseFloat(state.state) : NaN;
    if (!Number.isFinite(value)) return null;
    const unit = (state.attributes?.unit_of_measurement || "").toLowerCase();
    return unit === "kw" || unit === "kva" ? value * 1000 : value;
  }

  _power(watts) {
    const kilo = watts >= 1000;
    const value = (kilo ? watts / 1000 : watts).toLocaleString(this.hass?.locale?.language, {
      maximumFractionDigits: kilo ? 2 : 0,
    });
    return `${value} ${kilo ? "kW" : "W"}`;
  }

  // Whether a shed appliance draws all the same: a reduced mode still heats.
  _renderDraws(a) {
    const above = a.running_above ?? 50;
    const watts = this._watts(a.power_entity);
    const backup = this._watts(a.backup_entity);
    const shared = a.status.power_shared || [];
    const lines = [];
    if (watts !== null) {
      const on = watts > above;
      const text = !on
        ? this._t("draws_not")
        : shared.length
          ? this._t("draws_shared", { power: this._power(watts), names: shared.join(", ") })
          : this._t("draws", { power: this._power(watts) });
      lines.push(html`<span class="draws ${on ? "on" : ""}">
        <ha-icon icon=${on ? "mdi:flash" : "mdi:flash-outline"}></ha-icon>${text}
      </span>`);
    }
    if (backup !== null && backup > above) {
      lines.push(html`<span class="draws backup">
        <ha-icon icon="mdi:radiator"></ha-icon>${this._t("draws_backup", { power: this._power(backup) })}
      </span>`);
    }
    return lines.length ? html`<div>${lines}</div>` : nothing;
  }

  // --- Rendering -------------------------------------------------------

  // An admin changes the settings; anyone else reads the plan, the energy and the uses.
  get _admin() {
    return !!this.hass?.user?.is_admin;
  }

  _tabs() {
    return this._admin ? [...READ_TABS, ...ADMIN_TABS] : READ_TABS;
  }

  render() {
    // A tab only an admin may open, left from an admin session: back to now.
    if (!this._tabs().includes(this._tab)) this._tab = "now";
    return html`
      <div class="toolbar">
        <ha-menu-button .hass=${this.hass} .narrow=${this.narrow}></ha-menu-button>
        <div class="title">Tempo Planner</div>
        ${this._cardPath
          ? html`<button class="to-card" @click=${this._openCard}>
              <ha-icon icon="mdi:home-lightning-bolt-outline"></ha-icon><span>${this._t("open_card")}</span>
            </button>`
          : nothing}
      </div>
      ${this._wizStep !== null
        ? nothing
        : html`<div class="tabs" role="tablist">
        ${this._tabs().map(
          (tab) => html`
            <button
              role="tab"
              aria-selected=${this._tab === tab}
              class=${this._tab === tab ? "tab active" : "tab"}
              @click=${() => this._select(tab)}
            >
              ${this._t(tab)}
            </button>
          `,
        )}
      </div>`}
      <div class="content">
        ${this._error
          ? html`<div class="banner error">${this._t("error", { message: this._error })}</div>`
          : nothing}
        ${!this._snapshot
          ? html`<div class="loading">…</div>`
          : this._wizStep !== null
          ? this._renderWizard()
          : this._tab === "now"
            ? this._renderNow()
            : this._tab === "energy"
              ? this._renderEnergy()
              : this._tab === "usages"
              ? this._renderUsagesTab()
              : this._tab === "appliances"
              ? this._renderAppliances()
              : this._tab === "settings"
                ? this._renderSettings()
                : this._renderAnnouncements()}
      </div>
    `;
  }

  _chip(color) {
    return html`<span class="chip ${color || "unknown"}">${this._t(color || "unknown")}</span>`;
  }

  // A day to come: its colour, or what RTE's PP signal tells of it, or else
  // its colour likely from the weather forecast.
  _dayChip(color, iso) {
    const pp = (this._snapshot.pp || {})[iso];
    const probable = (this._snapshot.probable || {})[iso];
    if ((!color || color === "unknown") && !pp && probable) {
      const rte = (this._snapshot.probable_sources || {})[iso] === "rte";
      const help = this._t(rte ? "probable_help_rte" : "probable_help");
      const title = pp === false ? `${this._t("pp_not_red")} ${help}` : help;
      return html`<span class="chip probable ${probable}" title=${title}
        >${this._t("probable", { color: this._t(probable) })}</span
      >`;
    }
    if ((!color || color === "unknown") && pp === false) {
      return html`<span class="chip unknown" title=${this._t("pp_not_red")}
        >${this._t("not_red")}</span
      >`;
    }
    return pp
      ? html`<span class="chip ${color || "unknown"}" title=${this._t("pp_signalled")}
          >${this._t(color || "unknown")} · PP</span
        >`
      : this._chip(color);
  }

  // The probable colours forecast for a day, after its label: "white from
  // 16/12, red from 20/12"; the colour RTE published is the label's own.
  _forecastSteps(iso, label) {
    const steps = [];
    for (const entry of (this._snapshot.probable_history || {})[iso] || []) {
      if (entry.source === "rte_published" || entry.color === "unknown") continue;
      if (steps.length && steps[steps.length - 1].color === entry.color) continue;
      steps.push(entry);
    }
    if (!steps.length) return label;
    return this._t("cal_forecast", {
      label,
      steps: steps
        .map((entry) =>
          this._t("cal_forecast_step", {
            color: this._t(entry.color).toLowerCase(),
            date: this._date(entry.at.slice(0, 10), { day: "2-digit", month: "2-digit" }),
          }),
        )
        .join(", "),
    });
  }

  // A month of Tempo days in their colours; a day opens in the Energy tab.
  _renderCalendar() {
    const s = this._snapshot;
    const today = this._tempoToday();
    const colors = { ...(s.colors || {}), [today]: s.today };
    const tomorrow = addDays(today, 1);
    if (s.tomorrow && s.tomorrow !== "unknown") colors[tomorrow] = s.tomorrow;
    const dayAfter = addDays(today, 2);
    if (s.day_after === "red") colors[dayAfter] = s.day_after;
    // The days RTE has not given yet, likely from the weather forecast; not
    // today, should the snapshot date from before the day changed.
    const probable = Object.fromEntries(
      Object.entries(s.probable || {}).filter(([iso]) => iso > today && !colors[iso]),
    );
    const month = this._calMonth || `${today.slice(0, 7)}-01`;
    const date = localDay(month);
    const days = new Date(date.getFullYear(), date.getMonth() + 1, 0).getDate();
    // Monday first: the blank cells before the 1st.
    const blanks = (date.getDay() + 6) % 7;
    const known = Object.keys(colors).sort();
    const earliest = known.length ? `${known[0].slice(0, 7)}-01` : month;
    const last = [...Object.keys(probable), dayAfter, tomorrow, today]
      .filter((iso) => colors[iso] || probable[iso] || iso === today)
      .sort()
      .pop();
    const latest = `${last.slice(0, 7)}-01`;
    const shift = (step) => {
      const next = shiftPeriod("month", month, step);
      this._calMonth = next === `${today.slice(0, 7)}-01` ? null : next;
    };
    // Weekday initials, from a known Monday.
    const weekdays = [...Array(7)].map((_, i) =>
      this._date(addDays("2024-01-01", i), { weekday: "narrow" }),
    );
    const count = { red: 0, white: 0, blue: 0 };
    const cells = [...Array(days)].map((_, i) => {
      const iso = isoDay(new Date(date.getFullYear(), date.getMonth(), i + 1));
      const color = colors[iso];
      if (color in count) count[color] += 1;
      const likely = !color && probable[iso];
      const rte = (s.probable_sources || {})[iso] === "rte";
      const label = this._forecastSteps(
        iso,
        this._t(likely ? (rte ? "cal_probable_rte" : "cal_probable") : "cal_day", {
          date: this._date(iso, { weekday: "long", day: "numeric", month: "long" }),
          color: this._t(color || likely || "unknown"),
        }),
      );
      const classes = likely
        ? `cal-day probable ${likely}`
        : `cal-day ${color || "none"}${iso === today ? " today" : ""}`;
      return iso <= today && color
        ? html`<button
            class=${classes}
            title=${label}
            aria-label=${label}
            @click=${() => {
              this._select("energy");
              this._showEnergy("day", iso === today ? null : iso);
            }}
          >
            ${i + 1}
          </button>`
        : html`<span class=${classes} title=${color || likely ? label : nothing}>${i + 1}</span>`;
    });
    return html`<div class="calendar">
      <div class="cal-head">
        <button
          class="icon-button"
          title=${this._t("cal_previous")}
          aria-label=${this._t("cal_previous")}
          ?disabled=${month <= earliest}
          @click=${() => shift(-1)}
        >
          <ha-icon icon="mdi:chevron-left"></ha-icon>
        </button>
        <span class="period-name">${this._date(month, { month: "long", year: "numeric" })}</span>
        <button
          class="icon-button"
          title=${this._t("cal_next")}
          aria-label=${this._t("cal_next")}
          ?disabled=${month >= latest}
          @click=${() => shift(1)}
        >
          <ha-icon icon="mdi:chevron-right"></ha-icon>
        </button>
      </div>
      <div class="cal-grid">
        ${weekdays.map((d) => html`<span class="cal-weekday">${d}</span>`)}
        ${[...Array(blanks)].map(() => html`<span></span>`)} ${cells}
      </div>
      <div class="cal-counts">
        ${Object.entries(count).map(
          ([color, n]) => html`<span title=${this._t(color)}
            ><i class="cal-day ${color}"></i>${n}</span
          >`,
        )}
      </div>
    </div>`;
  }

  _renderNow() {
    const s = this._snapshot;
    const shed = s.appliances.filter((a) => a.status.shed);
    const watched = s.appliances.filter((a) => a.status.watched);
    const period = s.offpeak
      ? this._t("offpeak_until", { time: s.offpeak_end })
      : this._t("peak_until", { time: s.offpeak_start });
    return html`
      ${!s.today_color_entity
        ? html`<div class="banner warning">${this._t("no_today_color")}</div>`
        : nothing}
      ${this._renderSuggestions()}
      ${s.power?.power_entity ? this._renderChartCard() : nothing}
      <div class="masonry">
      <div class="card">
        <div class="days">
          <div class="day">
            <div class="label">${this._t("today")}</div>
            ${this._chip(s.today)}
          </div>
          <div class="day">
            <div class="label">${this._t("tomorrow")}</div>
            ${this._dayChip(s.tomorrow, addDays(this._tempoToday(), 1))}
          </div>
          <div class="day">
            <div class="label">${this._t("day_after")}</div>
            ${this._dayChip(s.day_after, addDays(this._tempoToday(), 2))}
          </div>
        </div>
        <div class="period">
          <ha-icon icon=${s.offpeak ? "mdi:weather-night" : "mdi:white-balance-sunny"}></ha-icon>
          ${period}
        </div>
        ${this._renderCalendar()}
      </div>
      ${this._renderTodayEnergy()} ${this._renderHome()} ${this._renderReliability()}
      <div class="card">
        <h2>${this._t("shed_now")}</h2>
        ${shed.length === 0
          ? html`<p class="muted">${this._t("nothing_shed")}</p>`
          : html`<ul class="list">
              ${shed.map(
                (a) => html`<li>
                  <ha-icon icon="mdi:flash-off"></ha-icon>
                  <div class="grow">
                    <div class="name">${a.name}</div>
                    <div class="muted">
                      ${this._t(`behaviour_${a.behaviour}`)} ·
                      ${this._t(`reason_${a.status.reason}`)} ·
                      ${this._t("until", { time: this._time(a.status.until) })}
                    </div>
                    ${this._renderDraws(a)}
                  </div>
                </li>`,
              )}
            </ul>`}
        ${watched.length
          ? html`<h3>${this._t("watched_now")}</h3>
              <ul class="list">
                ${watched.map(
                  (a) => html`<li>
                    <ha-icon icon=${a.status.running ? "mdi:alert" : "mdi:eye-outline"}></ha-icon>
                    <div class="grow">
                      <div class="name">
                        ${a.name}
                        ${a.status.running
                          ? html`<span class="badge">${this._t("running_now")}</span>`
                          : nothing}
                      </div>
                      <div class="muted">
                        ${this._t("watched_help")} ·
                        ${this._t("until", { time: this._time(a.status.until) })}
                      </div>
                    </div>
                  </li>`,
                )}
              </ul>`
          : nothing}
      </div>
      ${this._renderLearnt()}
      </div>
    `;
  }

  // What the house has learnt, tonight's preheat and the early return: to read, for everyone.
  _renderLearnt() {
    const parts = [this._renderHeatingModel(), this._renderPreheatStatus(), this._renderEarlyStatus()];
    if (parts.every((part) => part === nothing)) return nothing;
    return html`<div class="card learnt-card">
      <h2><ha-icon icon="mdi:school-outline"></ha-icon> ${this._t("learnt_title")}</h2>
      ${parts}
    </div>`;
  }

  // The battery, the car, the dishwasher and the days left.
  _renderHome() {
    const h = this._snapshot.house;
    if (!h) return nothing;
    const level = (pct) => html`<div class="gauge small">
      <div class="fill" style="width: ${Math.max(0, Math.min(100, pct))}%"></div>
    </div>`;
    const car = [
      h.car_plugged === true ? this._t("home_plugged") : h.car_plugged === false ? this._t("home_unplugged") : null,
      h.car_charging ? this._t("home_charging") : null,
      // Plugged in: what the night holds. Nothing once the charge's time has come.
      h.car_plugged !== true || h.car_charging
        ? null
        : !h.car_start
          ? this._t("home_car_no_charge")
          : new Date(h.car_start) > new Date()
            ? this._t("home_car_slot", {
                start: this._time(h.car_start),
                pct: Math.round(h.car_target_pct),
              })
            : null,
    ].filter(Boolean);
    return html`<div class="card">
      <h2>${this._t("home_title")}</h2>
      ${h.battery_soc !== null && h.battery_soc !== undefined
        ? html`<div class="home-row">
            <ha-icon icon="mdi:home-battery"></ha-icon>
            <div class="grow">
              <div class="today-row">
                <span>${this._t("home_battery")}</span><b>${Math.round(h.battery_soc)} %</b>
              </div>
              ${level(h.battery_soc)}
              ${h.battery_control?.charging
                ? html`<div class="muted">${this._t("home_battery_driving", { kw: this._kw(h.battery_control.power_kw) })}</div>`
                : nothing}
              ${h.battery_charges
                ? html`<div class="muted">${h.battery_start
                    ? this._t("home_battery_slot", {
                        pct: h.battery_target_pct,
                        start: this._time(h.battery_start),
                        end: this._time(h.battery_end),
                        kw: this._kw(h.battery_power_kw),
                      })
                    : this._t("home_battery_target", { pct: h.battery_target_pct })}</div>`
                : nothing}
            </div>
          </div>`
        : nothing}
      ${h.car_soc !== null && h.car_soc !== undefined
        ? html`<div class="home-row">
            <ha-icon icon=${h.car_charging ? "mdi:car-electric" : "mdi:car"}></ha-icon>
            <div class="grow">
              <div class="today-row">
                <span>${this._t("home_car")}</span><b>${Math.round(h.car_soc)} %</b>
              </div>
              ${level(h.car_soc)}
              <div class="muted">
                ${car.join(" · ")}
                ${h.car_plug_tonight && h.car_plugged !== true
                  ? html`${car.length ? " · " : ""}<b class="warn">${this._t("home_plug_tonight")}</b>`
                  : nothing}
              </div>
            </div>
          </div>`
        : nothing}
      ${h.dishwasher_start
        ? html`<div class="home-row">
            <ha-icon icon="mdi:dishwasher"></ha-icon>
            <div class="grow today-row">
              <span>${this._t("home_dishwasher")}</span>
              <span>${this._t(`home_dishwasher_${h.dishwasher_mode === "solar" ? "solar" : "night"}`, {
                time: this._time(h.dishwasher_start),
              })}</span>
            </div>
          </div>`
        : nothing}
      <div class="home-row">
        <ha-icon icon="mdi:calendar-alert"></ha-icon>
        <div class="grow">
          <div>${this._t("home_days_left")}</div>
          <div class="days-left">
            <span>${this._chip("red")} <b>${h.red_left}</b> / ${h.red_quota}</span>
            <span>${this._chip("white")} <b>${h.white_left}</b> / ${h.white_quota}</span>
          </div>
          ${h.days_left_source === "count"
            ? html`<div class="muted">${this._t("home_days_counted")}</div>`
            : nothing}
        </div>
      </div>
    </div>`;
  }

  // How the plan did: the colours forecast the day before, the peak hours,
  // the battery and the car last night. Each part only when it applies.
  _renderReliability() {
    const r = this._snapshot.reliability || {};
    if (!r.colors && !r.peak && !r.battery && !r.car) return nothing;
    const c = r.colors;
    const short = (iso) => this._date(iso, { weekday: "short", day: "numeric", month: "numeric" });
    const colors = c
      ? html`<div class="home-row">
          <ha-icon icon="mdi:calendar-check"></ha-icon>
          <div class="grow">
            <div class="today-row" title=${this._t("reliability_colors_help")}>
              <span>${this._t("reliability_colors")}</span>
              <b>${c.right_pct === null ? "–" : `${c.right_pct} %`}</b>
            </div>
            ${c.right_pct === null
              ? html`<div class="muted">
                  ${this._t("reliability_colors_waiting", { days: c.days, minimum: c.minimum })}
                </div>`
              : html`<div class="muted reliability-colors">
                  <span>${this._t("reliability_colors_detail", { right: c.right, days: c.days })}</span>
                  ${COLORS.filter((k) => c.by_color[k]).map(
                    (k) => html`<span>${this._chip(k)} ${c.by_color[k].right}/${c.by_color[k].days}</span>`,
                  )}
                </div>`}
            ${c.only_blue
              ? html`<div class="muted">${this._t("reliability_only_blue", { n: c.only_blue })}</div>`
              : nothing}
            ${c.misses.length
              ? html`<details class="reliability-misses">
                  <summary>${this._t("reliability_misses", { n: c.misses.length })}</summary>
                  <ul>
                    ${c.misses.map(
                      (m) => html`<li>
                        <span>${short(m.day)}</span> ${this._chip(m.forecast)} →
                        ${this._chip(m.color)}
                      </li>`,
                    )}
                  </ul>
                </details>`
              : nothing}
          </div>
        </div>`
      : nothing;
    const p = r.peak;
    const peak = p
      ? html`<div class="home-row">
          <ha-icon icon="mdi:chart-bell-curve"></ha-icon>
          <div class="grow">
            <div class="today-row">
              <span>${this._t("reliability_peak", { day: short(p.day) })} ${this._chip(p.color)}</span>
              <b>${this._kwh(p.actual)}</b>
            </div>
            <div class="muted">
              ${p.forecast === null
                ? nothing
                : this._t("reliability_peak_detail", { forecast: this._kwh(p.forecast) })}
              ${p.mean_abs_error === null
                ? nothing
                : html`${p.forecast === null ? "" : " · "}${this._t("reliability_peak_mean", {
                    kwh: this._kwh(p.mean_abs_error),
                    days: p.days,
                  })}`}
            </div>
          </div>
        </div>`
      : nothing;
    const b = r.battery;
    const battery = b
      ? html`<div class="home-row">
          <ha-icon icon="mdi:home-battery-outline"></ha-icon>
          <div class="grow">
            <div class="today-row">
              <span>${this._t("reliability_battery")}</span>
              <span class=${b.outcome.startsWith("agreed") || b.outcome === "charge_spent" ? "" : "warn"}
                >${this._t(`outcome_${b.outcome}`)}</span
              >
            </div>
            ${b.agreement === null
              ? nothing
              : html`<div class="muted">
                  ${this._t("reliability_agreement", { pct: b.agreement, nights: b.nights })}
                </div>`}
          </div>
        </div>`
      : nothing;
    const v = r.car;
    const offset = v?.start_offset;
    const carDetail = [
      v && v.planned_kwh !== null && v.planned_kwh !== undefined
        ? this._t("reliability_car_planned", { kwh: this._kwh(v.planned_kwh) })
        : null,
      offset
        ? this._t(offset > 0 ? "reliability_car_late" : "reliability_car_early", { min: Math.abs(offset) })
        : null,
    ].filter(Boolean);
    const car = v
      ? html`<div class="home-row">
          <ha-icon icon="mdi:car-clock"></ha-icon>
          <div class="grow">
            <div class="today-row">
              <span>${this._t("reliability_car")}</span>
              <b>${v.kwh === null || v.kwh === undefined ? this._t("reliability_car_none") : this._kwh(v.kwh)}</b>
            </div>
            ${carDetail.length ? html`<div class="muted">${carDetail.join(" · ")}</div>` : nothing}
          </div>
        </div>`
      : nothing;
    return html`<div class="card">
      <h2>${this._t("reliability_title")}</h2>
      ${colors} ${peak} ${battery} ${car}
    </div>`;
  }

  // Off-peak and peak hours of the day so far, and what was saved.
  _renderTodayEnergy() {
    const e = this._todayEnergy;
    if (!e?.source) return nothing;
    const mode = this._dayMode;
    const today = this._dayToday(mode);
    const day = this._todayDay || today;
    // Shown until the day asked for comes: dimmed.
    const stale = e.day !== day || e.mode !== mode;
    const { saved, taken } = sumDays(e.days);
    const d = e.days[0] || {};
    const color =
      d.color || (e.day === today && e.mode === "tempo" && this._snapshot.today) || "unknown";
    const part = (name, c, period, label) => ({
      key: `${c}_${period}`,
      label,
      kwh: d[`${name}_kwh`] ?? 0,
      eur: d[`${name}_eur`] ?? 0,
    });
    // A calendar day in the order of its hours: the night before's end, the day, its night.
    const parts =
      e.mode === "calendar"
        ? [
            part(
              "early",
              d.early_color || "unknown",
              "offpeak",
              `${this._t("offpeak")} 00:00–${e.offpeak_end}`,
            ),
            part("peak", color, "peak", `${this._t("peak")} ${e.offpeak_end}–${e.offpeak_start}`),
            part("offpeak", color, "offpeak", `${this._t("offpeak")} ${e.offpeak_start}–24:00`),
          ]
        : [
            part("offpeak", color, "offpeak", this._t("offpeak")),
            part("peak", color, "peak", this._t("peak")),
          ];
    const total = plus(...parts);
    const names = SAVINGS.filter((n) => hasSaving(e, n));
    const savings = names
      .map((n) => ({ name: n, ...plus(saved[`${n}_offpeak`], saved[`${n}_peak`]) }))
      .filter((t) => Math.abs(t.eur) >= 0.005);
    const offpeakKwh = parts
      .filter((p) => p.key.endsWith("_offpeak"))
      .reduce((sum, p) => sum + p.kwh, 0);
    const row = (p) => html`<div class="today-row">
      <span><i class="key" style="background: ${TRANCHE_COLORS[p.key] || "transparent"}"></i>${p.label}</span>
      <span><b>${this._kwh(p.kwh)}</b> · ${this._eur(p.eur)}</span>
    </div>`;
    return html`<div class="card today-energy ${stale ? "loading" : ""}">
      <div class="chart-head">
        <h2>${this._t("energy_now_title")}</h2>
        <button
          @click=${() => {
            this._select("energy");
            this._showEnergy("day", this._todayDay);
          }}
        >
          ${this._t("energy_detail")}
        </button>
      </div>
      ${this._renderDayMode()}
      <div class="stepper today-stepper">
        <button
          class="icon-button"
          title=${this._t("energy_previous")}
          aria-label=${this._t("energy_previous")}
          @click=${() => this._shiftToday(-1)}
        >
          <ha-icon icon="mdi:chevron-left"></ha-icon>
        </button>
        <span class="period-name">${this._dayName(day, today)}</span>
        <button
          class="icon-button"
          title=${this._t("energy_next")}
          aria-label=${this._t("energy_next")}
          ?disabled=${day >= today}
          @click=${() => this._shiftToday(1)}
        >
          <ha-icon icon="mdi:chevron-right"></ha-icon>
        </button>
      </div>
      ${total.kwh > 0
        ? html`<div
            class="split"
            role="img"
            aria-label="${this._t("offpeak")} ${Math.round((offpeakKwh / total.kwh) * 100)} %"
          >
            ${parts
              .filter((p) => p.kwh > 0)
              .map(
                (p) =>
                  html`<span
                    style="width: ${(p.kwh / total.kwh) * 100}%; background: ${TRANCHE_COLORS[p.key]}"
                  ></span>`,
              )}
          </div>`
        : nothing}
      ${parts.map(row)}
      <div class="today-row total">
        <span>${this._t("energy_total")}</span>
        <span><b>${this._kwh(total.kwh)}</b> · <b>${this._eur(total.eur)}</b></span>
      </div>
      ${TAKERS.map((name) => {
        const t = plus(taken[`${name}_offpeak`], taken[`${name}_peak`]);
        return t.kwh > 0.05
          ? html`<div class="today-row muted">
              <span
                >${this._savingKey(name)}${this._t("energy_of_which", {
                  name: this._t(`energy_${name}`).toLowerCase(),
                })}</span
              >
              <span>${this._kwh(t.kwh)} · ${this._eur(t.eur)}</span>
            </div>`
          : nothing;
      })}
      ${savings.length
        ? html`<div class="today-row">
              <span>${this._t("energy_savings")}</span>
              <b class="gain">${this._eur(savings.reduce((s, t) => s + t.eur, 0))}</b>
            </div>
            <p class="muted">
              ${savings.map(
                (t, i) => html`${i ? " · " : ""}${this._t(`energy_${t.name}`)} ${this._eur(t.eur)}`,
              )}
            </p>`
        : nothing}
      ${this._renderBilled(e, e.days, false)}
      ${this._renderDeviceUses(e.days[0])}
    </div>`;
  }

  // Computed and billed side by side, by period, over the days the billed meters cover.
  _renderBilled(e, days, period) {
    if (!e.billed?.length) return nothing;
    const { days: covered, computed, billed } = compareBilled(days);
    if (!covered) return html`<p class="muted">${this._t("energy_billed_none")}</p>`;
    const signed = (value, digits, unit) =>
      `${Number(value).toLocaleString(this.hass?.language, {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
        signDisplay: "exceptZero",
        ...(unit ? {} : { style: "currency", currency: "EUR" }),
      })}${unit ? ` ${unit}` : ""}`;
    const cell = (t) => html`<td>
      <div>${this._kwh(t.kwh)}</div>
      <div class="muted">${this._eur(t.eur)}</div>
    </td>`;
    const gap = (c, b) => html`<td>
      <div>${signed(c.kwh - b.kwh, 2, "kWh")}</div>
      <div class="muted">${signed(c.eur - b.eur, 2)}</div>
    </td>`;
    const rows = [
      [this._t("offpeak"), computed.offpeak, billed.offpeak, ""],
      [this._t("peak"), computed.peak, billed.peak, ""],
      [
        this._t("energy_total"),
        plus(computed.offpeak, computed.peak),
        plus(billed.offpeak, billed.peak),
        "total",
      ],
    ];
    return html`<h3 class="billed-title">${this._t("energy_billed_title")}</h3>
      <table class="totals billed">
        <thead>
          <tr>
            <th></th>
            <th>${this._t("energy_computed")}</th>
            <th>${this._t("energy_billed")}</th>
            <th>${this._t("energy_gap")}</th>
          </tr>
        </thead>
        <tbody>
          ${rows.map(
            ([label, c, b, cls]) => html`<tr class=${cls}>
              <th>${label}</th>
              ${cell(c)} ${cell(b)} ${gap(c, b)}
            </tr>`,
          )}
        </tbody>
      </table>
      <p class="muted">
        ${period ? html`${this._t("energy_billed_days", { days: covered })} ` : nothing}${this._t(
          "energy_billed_help",
        )}
      </p>`;
  }

  // --- Uses ---------------------------------------------------------------

  // What each family used over the period, its devices within, in a fixed order.
  _usageFamilies(e) {
    const uses = new Map();
    const parts = new Map();
    for (const day of e.days) {
      for (const u of day.devices || []) {
        const into = u.parent ? parts : uses;
        const found = into.get(u.id) || { id: u.id, name: u.name, parent: u.parent, tranches: {} };
        const kind = (c) => (DAY_KINDS.includes(c) ? c : "unknown");
        const color = kind(day.color);
        // A calendar day's early hours: the night before's end, in its colour.
        const early = { kwh: u.early_kwh ?? 0, eur: u.early_eur ?? 0 };
        const sources = {};
        for (const period of ["offpeak", "peak"]) {
          for (const source of SOURCE_KINDS) {
            const kwh = u[`${period}_${source}_kwh`] ?? 0;
            if (kwh > 0) sources[`${source}_${period}`] = { kwh, eur: u[`${period}_${source}_eur`] ?? 0 };
          }
        }
        found.tranches = addTranches(
          found.tranches,
          {
            [`${color}_offpeak`]: { kwh: u.offpeak_kwh - early.kwh, eur: u.offpeak_eur - early.eur },
            [`${color}_peak`]: { kwh: u.peak_kwh, eur: u.peak_eur },
          },
          early.kwh ? { [`${kind(day.early_color || day.color)}_offpeak`]: early } : {},
          sources,
        );
        found.lost = (found.lost || 0) + (u.lost_eur ?? 0);
        into.set(u.id, found);
      }
    }
    const colors = this.hass?.themes?.darkMode ? USAGE_COLORS.dark : USAGE_COLORS.light;
    const families = FAMILIES.map((id, i) => ({
      id,
      name: this._t(`family_${id}`),
      color: colors[i],
      items: (e.families || [])
        .filter((d) => d.family === id && uses.has(d.id))
        .map((d) => ({
          ...uses.get(d.id),
          parts: [...parts.values()].filter((p) => p.parent === d.id).map((p) => p.name),
        })),
    }));
    const rest = uses.get(UNIDENTIFIED);
    if (rest) {
      families.push({
        id: UNIDENTIFIED,
        name: this._t("energy_unidentified"),
        color: USAGE_REST,
        items: [{ ...rest, parts: [] }],
      });
    }
    return families
      .filter((f) => f.items.length)
      .map((f) => ({
        ...f,
        tranches: addTranches(...f.items.map((d) => d.tranches)),
        lost: f.items.reduce((sum, d) => sum + (d.lost || 0), 0),
        opens: f.items.length > 1,
      }));
  }

  // A family's devices as slices: the largest have a colour, the others share one.
  _usageDevices(family) {
    const colors = this.hass?.themes?.darkMode ? USAGE_COLORS.dark : USAGE_COLORS.light;
    const kwh = new Map(family.items.map((d) => [d.id, this._usageSums(d.tranches).kwh]));
    const bySize = [...family.items].sort((a, b) => kwh.get(b.id) - kwh.get(a.id));
    const large = new Set(
      (bySize.length > colors.length ? bySize.slice(0, colors.length - 1) : bySize).map((d) => d.id),
    );
    const slices = family.items
      .filter((d) => large.has(d.id))
      .map((d, i) => ({ ...d, color: colors[i], opens: false }));
    const others = bySize.filter((d) => !large.has(d.id));
    if (others.length) {
      slices.push({
        id: USAGE_OTHERS,
        name: this._t("usage_others"),
        color: USAGE_REST,
        tranches: addTranches(...others.map((d) => d.tranches)),
        lost: others.reduce((sum, d) => sum + (d.lost || 0), 0),
        parts: others.map((d) => d.name),
        opens: false,
      });
    }
    return slices;
  }

  // The totals of what was used: in all, and off-peak in the unit shown.
  _usageSums(tranches) {
    const sums = { kwh: 0, eur: 0, offpeak: 0 };
    for (const [key, t] of Object.entries(tranches)) {
      sums.kwh += t.kwh;
      sums.eur += t.eur;
      if (key.endsWith("_offpeak")) sums.offpeak += t[this._energyUnit];
    }
    return { ...sums, value: sums[this._energyUnit] };
  }

  _usageValue({ kwh, eur }) {
    return this._energyUnit === "eur" ? this._eur(eur) : this._kwh(kwh);
  }

  _hideUsage(id) {
    const hidden = this._usageHidden.includes(id)
      ? this._usageHidden.filter((other) => other !== id)
      : [...this._usageHidden, id];
    this._usageHidden = hidden;
    this._usageActive = null;
    try {
      localStorage.setItem(USAGE_KEY, JSON.stringify(hidden));
    } catch {
      // Not kept: the choice still holds until the panel closes.
    }
  }

  // Open a family, or go back to them all (null). From the keyboard, the focus follows.
  async _openUsage(id, ev) {
    const from = this._usageOpen;
    this._usageOpen = id;
    this._usageActive = null;
    if (ev?.detail !== 0) return;
    await this.updateComplete;
    this.shadowRoot
      .querySelector(id ? ".usage-back" : `.usage-row[data-id="${from}"] .usage-name`)
      ?.focus();
  }

  // A finger does not hover: its first tap shows the detail, the second opens.
  _tapUsage(ev, slice) {
    ev.stopPropagation();
    if (this._usageTouch && this._usageActive !== slice.id) {
      this._usageActive = slice.id;
    } else if (slice.opens) {
      this._openUsage(slice.id);
    }
  }

  _renderUsagesTab() {
    const e = this._energy;
    const [first, last] = this._energyPeriod();
    const stale = e && e.key !== this._energyKey(first, last);
    return html`
      ${this._energyError
        ? html`<div class="banner error">${this._t("error", { message: this._energyError })}</div>`
        : nothing}
      ${this._renderEnergyNav(first, last, USAGE_SCALES, this._renderUnit())}
      ${!e?.families
        ? html`<div class="loading">…</div>`
        : html`<div class="energy-body ${stale ? "stale" : ""}">
            ${!e.source
              ? html`<div class="banner warning">${this._t("energy_no_source")}</div>`
              : this._renderUsages(e)}
          </div>`}
    `;
  }

  _renderUsages(e) {
    const families = this._usageFamilies(e);
    if (families.every((f) => f.id === UNIDENTIFIED)) {
      return html`<div class="card"><p class="muted">${this._t("usage_none")}</p></div>`;
    }
    const open = families.find((f) => f.id === this._usageOpen && f.opens);
    const rows = (open ? this._usageDevices(open) : families).map((s) => ({
      ...s,
      ...this._usageSums(s.tranches),
    }));
    const hidden = (s) => !open && this._usageHidden.includes(s.id);
    const shown = rows.filter((s) => !hidden(s));
    const all = addTranches(...shown.map((s) => s.tranches));
    const total = {
      ...this._usageSums(all),
      lost: shown.reduce((sum, s) => sum + (s.lost || 0), 0),
      tranches: all,
    };
    const pct = (value, of) => {
      const share = of > 0 ? (value / of) * 100 : 0;
      return share > 0 && share < 1 ? "< 1" : String(Math.round(share));
    };
    const slices = this._ringSlices(shown, total);
    // A gap between the slices, wider than the line between two colours.
    const gap = slices.length > 1 ? 0.004 : 0;
    const active = rows.find((s) => s.id === this._usageActive && !hidden(s));
    const point = (id) => (ev) => {
      if (ev.pointerType !== "touch") this._usageActive = id;
    };
    const left = rows.filter(hidden).map((s) => s.name);
    const name = active?.name ?? open?.name ?? this._t("usage_all");
    const now = active ?? total;
    const middle = html`<span class="muted">${name}</span><b>${this._usageValue(now)}</b>
      <span class="muted">${this._energyUnit === "eur" ? this._kwh(now.kwh) : this._eur(now.eur)}</span>
      ${open
        ? html`<span class="back"><ha-icon icon="mdi:chevron-left"></ha-icon>${this._t("usage_back")}</span>`
        : nothing}`;
    return html`<div class="card usages">
      <div class="usage-head">
        <h2>${open ? open.name : this._t("usage_title")}</h2>
        ${open
          ? html`<button class="link usage-back" @click=${(ev) => this._openUsage(null, ev)}>
              ‹ ${this._t("usage_back")}
            </button>`
          : nothing}
      </div>
      ${!open && left.length
        ? html`<p class="muted">${this._t("usage_without", { names: left.join(", ") })}</p>`
        : nothing}
      <div class="usage-body">
        <div
          class="ring"
          @pointerdown=${(ev) => (this._usageTouch = ev.pointerType === "touch")}
          @click=${() => (this._usageActive = null)}
        >
          <svg viewBox="-100 -100 200 200" aria-hidden="true">
            ${slices.map(
              (s) => svg`<g
                class="${s.opens ? "opens" : ""} ${active && active.id !== s.id ? "dim" : ""}"
                @pointerenter=${point(s.id)}
                @pointerleave=${point(null)}
                @click=${(ev) => this._tapUsage(ev, s)}
              >${this._usageArcs(s, gap)}</g>`,
            )}
          </svg>
          ${open
            ? html`<button class="ring-middle" tabindex="-1" @click=${() => this._openUsage(null)}>
                ${middle}
              </button>`
            : html`<div class="ring-middle">
                ${shown.length ? middle : html`<span class="muted">${this._t("usage_empty")}</span>`}
              </div>`}
        </div>
        ${total.value > 0
          ? this._renderUsageDetail(name, active, active?.tranches ?? all, now, total, open, pct)
          : nothing}
      </div>
      <div class="usage-rows">
        ${rows.map((s) => {
          const off = hidden(s);
          const text = html`<i class="key" style="background: ${s.color}"></i
            ><span class="usage-label">${s.name}</span>
            ${this.narrow && !off ? this._renderUsageBar(s.tranches, s.value) : nothing}
            <b class="usage-value">${off ? "–" : this._usageValue(s)}</b>`;
          return html`<div
            class="usage-row ${off ? "off" : ""} ${active?.id === s.id ? "active" : ""}"
            data-id=${s.id}
            @pointerenter=${point(s.id)}
            @pointerleave=${point(null)}
          >
            ${s.opens && !off
              ? html`<button
                  class="usage-name"
                  title=${this._t("usage_open")}
                  @focus=${() => (this._usageActive = s.id)}
                  @blur=${() => (this._usageActive = null)}
                  @click=${(ev) => this._openUsage(s.id, ev)}
                >
                  ${text}
                </button>`
              : html`<div class="usage-name">${text}</div>`}
            ${open
              ? nothing
              : html`<button
                  class="usage-eye"
                  aria-pressed=${off}
                  title=${this._t(off ? "usage_show" : "usage_hide", { name: s.name })}
                  aria-label=${this._t(off ? "usage_show" : "usage_hide", { name: s.name })}
                  @click=${() => this._hideUsage(s.id)}
                >
                  <ha-icon icon=${off ? "mdi:eye-off-outline" : "mdi:eye-outline"}></ha-icon>
                </button>`}
          </div>`;
        })}
      </div>
      <p class="muted note">${this._t("usage_help")}</p>
    </div>`;
  }

  // Numbers that glide towards `target` from where they stand, for a moment;
  // the first time, from `first`. Each frame renders the panel again.
  _glide(name, target, first = target) {
    const now = performance.now();
    const glides = (this._glides ??= {});
    const was = glides[name];
    if (!was || !sameValues(was.to, target)) {
      const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
      const from = still ? target : was ? glideAt(was, now) : first;
      glides[name] = { from, to: target, start: now };
      if (!still && !this._glideFrame) {
        const step = () => {
          const moving = Object.values(this._glides).some(
            (g) => performance.now() - g.start < GLIDE_MS,
          );
          this.requestUpdate();
          this._glideFrame = moving ? requestAnimationFrame(step) : undefined;
        };
        this._glideFrame = requestAnimationFrame(step);
      }
    }
    return glideAt(glides[name], now);
  }

  // The ring's slices, gliding: their shares and their tranches. A slice
  // that comes grows from nothing, one that goes shrinks where it stood.
  _ringSlices(shown, total) {
    const unit = this._energyUnit;
    const keys = RING_KINDS.flatMap((kind) => [`${kind}_offpeak`, `${kind}_peak`]);
    const target = {};
    const ids = [];
    const meta = (this._ringMeta ??= new Map());
    for (const s of shown) {
      if (!(s.value > 0)) continue;
      ids.push(s.id);
      meta.set(s.id, { color: s.color, opens: s.opens });
      target[s.id] = s.value / total.value;
      for (const k of keys) {
        const v = s.tranches[k]?.[unit] || 0;
        if (v > 0) target[`${s.id}|${k}`] = v / total.value;
      }
    }
    const order = [...ids];
    const before = this._ringOrder || [];
    before.forEach((id, i) => {
      if (order.includes(id)) return;
      const after = before.slice(0, i).findLast((other) => order.includes(other));
      order.splice(after === undefined ? 0 : order.indexOf(after) + 1, 0, id);
    });
    const at = this._glide("ring", target, {});
    this._ringOrder = order.filter((id) => at[id] > 0);
    let turn = 0;
    return this._ringOrder.map((id) => {
      const tranches = {};
      let offpeak = 0;
      for (const k of keys) {
        const v = at[`${id}|${k}`] || 0;
        if (v <= 0) continue;
        tranches[k] = { kwh: v, eur: v };
        if (k.endsWith("_offpeak")) offpeak += v;
      }
      const from = turn;
      turn += at[id];
      const { color, opens } = meta.get(id);
      const value = at[id];
      return { id, color, opens: opens && ids.includes(id), value, offpeak, tranches, from, to: turn };
    });
  }

  // A slice: its family's colour, then its off-peak hours and, around them,
  // its peak hours, each split by the colour of the days.
  _usageArcs(s, gap) {
    const from = s.from + Math.min(gap, (s.to - s.from) / 4) / 2;
    const span = s.to - s.from - (from - s.from) * 2;
    const cut = ringCut(s.offpeak / s.value);
    const arcs = [svg`<path d=${ringSlice(from, from + span, ...RING_FAMILY)} fill=${s.color}></path>`];
    for (const [hours, inner, outer, all] of [
      ["offpeak", RING_HOURS[0], cut, s.offpeak],
      ["peak", cut, RING_HOURS[1], s.value - s.offpeak],
    ]) {
      if (outer <= inner) continue;
      let at = from;
      for (const kind of RING_KINDS) {
        const value = s.tranches[`${kind}_${hours}`]?.[this._energyUnit] || 0;
        if (value <= 0) continue;
        const to = at + (value / all) * span;
        arcs.push(
          svg`<path d=${ringSlice(at, to, inner, outer)} fill=${this._trancheColor(`${kind}_${hours}`)}></path>`,
        );
        at = to;
      }
    }
    return arcs;
  }

  // A tranche's colour: the day's for the grid, the Energy tab's for the battery and solar.
  _trancheColor(key) {
    const [kind] = key.split("_");
    return SOURCE_KINDS.includes(kind) ? this._savingColors()[kind] : TRANCHE_COLORS[key];
  }

  // The tranches side by side: the off-peak hours, a gap, the peak hours.
  _renderUsageBar(tranches, value) {
    const part = (hours) =>
      RING_KINDS.map((kind) => `${kind}_${hours}`)
        .filter((key) => tranches[key]?.[this._energyUnit] > 0)
        .map(
          (key) => html`<span
            style="flex-grow: ${tranches[key][this._energyUnit] / value}; background: ${this._trancheColor(key)}"
          ></span>`,
        );
    const [offpeak, peak] = [part("offpeak"), part("peak")];
    return html`<span class="usage-bar" aria-hidden="true"
      >${offpeak}${offpeak.length && peak.length ? html`<i></i>` : nothing}${peak}</span
    >`;
  }

  // What is pointed at, or everything: its off-peak and peak shares, by colour of day.
  // Rows and lines are chosen from the whole view, so that pointing changes only the numbers.
  _renderUsageDetail(name, active, tranches, now, total, open, pct) {
    const has = (kind) =>
      total.tranches[`${kind}_offpeak`]?.kwh > 0 || total.tranches[`${kind}_peak`]?.kwh > 0;
    const kinds = DAY_KINDS.filter(has);
    const sources = SOURCE_KINDS.filter(has);
    const cell = (key) => {
      const t = tranches[key] || { kwh: 0, eur: 0 };
      return html`<td>
        <i class="key" style="background: ${this._trancheColor(key)}"></i>${this._usageValue(t)}
        <span class="muted">${pct(t[this._energyUnit], now.value)} %</span>
      </td>`;
    };
    const of = (kind) =>
      (tranches[`${kind}_offpeak`]?.kwh || 0) + (tranches[`${kind}_peak`]?.kwh || 0);
    const fromGrid = DAY_KINDS.reduce((sum, color) => sum + of(color), 0);
    const lost = active ? active.lost || 0 : now.lost || 0;
    const red = tranches.red_peak || { kwh: 0, eur: 0 };
    const top =
      active?.items?.length > 1
        ? active.items
            .map((d) => ({ name: d.name, ...this._usageSums(d.tranches) }))
            .sort((a, b) => b.value - a.value)
            .slice(0, 3)
        : [];
    return html`<div class="usage-detail">
      <h3>
        ${name}${active
          ? html`<span class="muted"> · ${open
              ? this._t("usage_share_family", {
                  pct: pct(now.value, total.value),
                  family: open.name,
                  all: pct(now.value, this._usageWhole()),
                })
              : this._t("usage_share", { pct: pct(now.value, total.value) })}</span>`
          : nothing}
      </h3>
      <div class="usage-hours">
        <span><b>${pct(now.offpeak, now.value)} %</b> ${this._t("usage_offpeak")}</span>
        <span><b>${pct(now.value - now.offpeak, now.value)} %</b> ${this._t("usage_peak")}</span>
      </div>
      ${this._renderUsageBar(tranches, now.value)}
      <table>
        <thead>
          <tr>
            <th>${this._t("usage_days")}</th>
            <th>${this._t("offpeak")}</th>
            <th>${this._t("peak")}</th>
          </tr>
        </thead>
        <tbody>
          ${kinds.map(
            (color) => html`<tr>
              <th>${this._t(`usage_day_${color}`)}</th>
              ${cell(`${color}_offpeak`)}${cell(`${color}_peak`)}
            </tr>`,
          )}
        </tbody>
        ${sources.length
          ? html`<tbody class="sources">
              ${sources.map(
                (source) => html`<tr>
                  <th>${this._t(`usage_from_${source}`)}</th>
                  ${cell(`${source}_offpeak`)}${cell(`${source}_peak`)}
                </tr>`,
              )}
            </tbody>`
          : nothing}
      </table>
      ${sources.length
        ? html`<p class="muted">${this._t("usage_sources", {
            grid: pct(fromGrid, now.kwh),
            battery: pct(of("battery"), now.kwh),
            solar: pct(of("solar"), now.kwh),
          })}</p>`
        : nothing}
      ${total.lost >= 0.005
        ? html`<p class="muted" title=${this._t("energy_lost_help")}>
            ${this._t("usage_lost", { eur: this._eur(lost) })}
          </p>`
        : nothing}
      ${has("red")
        ? html`<p class="muted">${this._t("usage_red_peak", {
            kwh: pct(red.kwh, now.kwh),
            eur: pct(red.eur, now.eur),
          })}</p>`
        : nothing}
      <div class="usage-more">
        ${top.length
          ? html`<p class="muted">${top.map((d) => `${d.name} ${this._usageValue(d)}`).join(" · ")}</p>`
          : nothing}
        ${active?.parts?.length
          ? html`<p class="muted">${this._t("usage_includes", { names: active.parts.join(", ") })}</p>`
          : nothing}
      </div>
    </div>`;
  }

  // The whole house, in the unit shown.
  _usageWhole() {
    return this._usageFamilies(this._energy).reduce(
      (sum, f) => sum + this._usageSums(f.tranches).value,
      0,
    );
  }

  // What each device of the Energy dashboard used on a day, the parts under their device.
  _renderDeviceUses(day) {
    const uses = day?.devices;
    if (!uses?.length) return nothing;
    const kwh = (u) =>
      u.offpeak_kwh +
      u.peak_kwh +
      ["offpeak", "peak"].reduce(
        (sum, period) =>
          sum + SOURCE_KINDS.reduce((s, source) => s + (u[`${period}_${source}_kwh`] ?? 0), 0),
        0,
      );
    const eur = (u) =>
      u.offpeak_eur + u.peak_eur + (u.offpeak_battery_eur ?? 0) + (u.peak_battery_eur ?? 0);
    const top = uses.filter((u) => !u.parent);
    const total = top.reduce((sum, u) => sum + kwh(u), 0);
    const named = top.filter((u) => u.id !== UNIDENTIFIED);
    const shown = this._devicesOpen ? named : named.slice(0, DEVICES_SHOWN);
    const hidden = named.length - shown.length;
    const rest = top.find((u) => u.id === UNIDENTIFIED);
    const share = (u) => (total > 0 ? (kwh(u) / total) * 100 : 0);
    const row = (u, part) => html`<div class="device-row ${part ? "part" : ""}">
      <span class="device-name">${u.id === UNIDENTIFIED ? this._t("energy_unidentified") : u.name}</span>
      <span class="device-bar" aria-hidden="true"><span style="width: ${share(u)}%"></span></span>
      <span class="device-value">
        <b>${this._kwh(kwh(u))}</b> · ${this._eur(eur(u))}${part ? "" : ` · ${Math.round(share(u))} %`}
      </span>
    </div>`;
    return html`<div class="devices-used">
      <h3>${this._t("energy_devices_title")}</h3>
      <p class="muted share">${this._t("energy_devices_share", { kwh: this._kwh(total) })}</p>
      ${shown.map(
        (u) => html`${row(u, false)}${uses.filter((p) => p.parent === u.id).map((p) => row(p, true))}`,
      )}
      ${rest ? row(rest, false) : nothing}
      ${named.length > DEVICES_SHOWN
        ? html`<button class="link" @click=${() => (this._devicesOpen = !this._devicesOpen)}>
            ${this._devicesOpen
              ? this._t("energy_devices_less")
              : this._t("energy_devices_more", { count: hidden })}
          </button>`
        : nothing}
      <p class="muted note">${this._t("energy_devices_help")}</p>
    </div>`;
  }

  // --- Power chart ---------------------------------------------------------

  _renderChartCard() {
    return html`
      <div class="card chart-card">
        <div class="chart-head">
          <h2>${this._t("chart_title")}</h2>
          <div class="range" role="group">
            ${[6, 24].map(
              (hours) => html`<button
                class=${this._chartHours === hours ? "active" : ""}
                aria-pressed=${this._chartHours === hours}
                @click=${() => {
                  this._chartHours = hours;
                  this._chart = chartCache.get(hours) ?? null;
                  this._loadChart();
                }}
              >
                ${this._t("chart_hours", { hours })}
              </button>`,
            )}
          </div>
        </div>
        ${this._chartError
          ? html`<div class="banner error">${this._t("error", { message: this._chartError })}</div>`
          : nothing}
        <div class="chart-box">${this._renderChart()}</div>
      </div>
    `;
  }

  _palette() {
    return this.hass?.themes?.darkMode ? SERIES.dark : SERIES.light;
  }

  // Recomputed only when the data or the theme change, not on every hass update.
  _chartModel() {
    const dark = !!this.hass?.themes?.darkMode;
    if (
      this._model &&
      this._model.c === this._chart &&
      this._modelDark === dark &&
      this._modelShown === this._devicesShown
    ) {
      return this._model;
    }
    this._modelDark = dark;
    this._modelShown = this._devicesShown;
    this._model = this._buildModel();
    return this._model;
  }

  _buildModel() {
    const c = this._chart;
    const n = c.count;
    const start = new Date(c.start).getTime();
    const step = c.step * 1000;
    const palette = this._palette();
    const appliances = c.appliances.map((a) => {
      const avoided = new Array(n).fill(0);
      for (const shed of a.shed) {
        const from = new Date(shed.start).getTime();
        const to = new Date(shed.end).getTime();
        for (let i = 0; i < n; i++) {
          const t = start + i * step;
          if (t + step > from && t < to && shed.avoided_kw) avoided[i] = shed.avoided_kw;
        }
      }
      return { ...a, color: palette[a.slot % palette.length], avoided };
    });
    const drawn = appliances.filter((a) => a.power);
    // Appliances stacked from the bottom, avoided power stacked above the grid line.
    const stack = [];
    let below = new Array(n).fill(0);
    for (const a of drawn) {
      const top = below.map((v, i) => v + (a.power[i] ?? 0));
      stack.push({ appliance: a, low: below, high: top });
      below = top;
    }
    // The Energy dashboard's other devices: lines, after the appliances' colours.
    const devices = (c.devices || []).map((d, index) => {
      const peak = Math.max(0, ...d.power.map((v) => v ?? 0));
      return {
        ...d,
        peak,
        color: palette[(c.appliances.length + index) % palette.length],
        shown: this._devicesShown[d.power_entity] ?? peak >= DEVICE_NOTABLE_KW,
      };
    });
    const lines = devices.filter((d) => d.shown);
    const house = c.house && c.house.some((v) => v !== null) ? c.house : null;
    // What shedding avoided comes on top of what was used: the house, or the grid.
    const avoided = [];
    let base = (c.grid || below).map((g, i) => Math.max(g ?? below[i], house?.[i] ?? 0));
    for (const a of appliances.filter((a) => a.avoided.some((v) => v > 0))) {
      const top = base.map((v, i) => v + a.avoided[i]);
      avoided.push({ appliance: a, low: base, high: top });
      base = top;
    }
    const peak = Math.max(
      1,
      ...base,
      ...below,
      ...(c.grid || []).map((v) => v ?? 0),
      ...c.soft.map((v) => v ?? 0),
      c.hard ?? 0,
      ...lines.map((d) => d.peak),
    );
    const sources = this.hass?.themes?.darkMode ? SOURCES.dark : SOURCES.light;
    const top = Math.max(peak, ...(house || []).map((v) => v ?? 0));
    return {
      c,
      n,
      start,
      step,
      appliances,
      stack,
      avoided,
      devices,
      lines,
      house,
      sources,
      top: niceCeil(top * 1.05),
    };
  }

  _renderChart() {
    if (!this._chart) return html`<div class="loading">…</div>`;
    const m = this._chartModel();
    const { c, n } = m;
    if (!c.grid || c.grid.every((v) => v === null)) {
      return html`<p class="muted">${this._t("chart_no_data")}</p>`;
    }
    const W = Math.max(this._chartWidth || 0, 280);
    // Taller on a large screen, where there is room.
    const H = Math.round(Math.min(Math.max(W * 0.3, 248), 440));
    const ml = 44;
    const mr = 12;
    const mt = 10;
    // Room for the colour of the day, then the hours.
    const mb = 32;
    const pw = W - ml - mr;
    const ph = H - mt - mb;
    const x = (i) => ml + (n > 1 ? (i / (n - 1)) * pw : 0);
    const y = (v) => mt + ph - (Math.max(v, 0) / m.top) * ph;
    const area = (low, high) => {
      let d = `M${x(0)},${y(high[0])}`;
      for (let i = 1; i < n; i++) d += `L${x(i)},${y(high[i])}`;
      for (let i = n - 1; i >= 0; i--) d += `L${x(i)},${y(low[i])}`;
      return `${d}Z`;
    };
    const line = (values) => {
      let d = "";
      let pen = false;
      values.forEach((v, i) => {
        if (v === null || v === undefined) {
          pen = false;
          return;
        }
        d += `${pen ? "L" : "M"}${x(i)},${y(v)}`;
        pen = true;
      });
      return d;
    };
    // One segment per run of equal values, so the dashes run on.
    const steps = (values) => {
      let d = "";
      let i = 0;
      while (i < n) {
        const v = values[i];
        let j = i + 1;
        while (j < n && values[j] === v) j++;
        if (v !== null && v !== undefined) {
          d += `M${x(i)},${y(v)}L${x(Math.min(j, n - 1))},${y(v)}`;
          if (j < n && values[j] !== null && values[j] !== undefined) {
            d += `L${x(j)},${y(values[j])}`;
          }
        }
        i = j;
      }
      return d;
    };
    // Runs of equal values: [first index, index after the last, value].
    const runs = (values) => {
      const found = [];
      for (let i = 0; i < n; ) {
        let j = i + 1;
        while (j < n && values[j] === values[i]) j++;
        found.push([i, j, values[i]]);
        i = j;
      }
      return found;
    };
    // A bucket's band reaches the next one; the last one, the right edge.
    const edge = (j) => (j < n ? x(j) : W - mr);
    const offpeakRuns = c.offpeak ? runs(c.offpeak).filter(([, , v]) => v) : [];
    const colorRuns = c.colors ? runs(c.colors) : [];
    const dayColors = this.hass?.themes?.darkMode ? DAY_COLORS.dark : DAY_COLORS.light;
    const lastSoft = [...c.soft].reverse().find((v) => v !== null && v !== undefined);
    const ticks = [];
    const tickStep = niceCeil(m.top / 4);
    for (let v = 0; v <= m.top + 1e-9; v += tickStep) ticks.push(v);
    const every = c.count > 100 ? 3 : 1;
    const hours = [];
    for (let i = 0; i < n; i++) {
      const t = new Date(m.start + i * m.step);
      if (t.getMinutes() === 0 && t.getHours() % every === 0) hours.push({ i, t });
    }
    const hover = this._hover;
    const shed = m.appliances.filter((a) => a.shed.length);
    return html`
      <svg
        width=${W}
        height=${H}
        role="img"
        aria-label=${this._t("chart_summary", { hours: this._chartHours })}
        @pointermove=${(ev) => this._onHover(ev, ml, pw, n)}
        @pointerleave=${() => (this._hover = null)}
      >
        <defs>
          ${m.appliances.map(
            (a) => svg`<pattern
              id=${`hatch-${a.slot}`}
              patternUnits="userSpaceOnUse"
              width="6"
              height="6"
              patternTransform="rotate(45)"
            >
              <rect width="6" height="6" fill=${a.color} fill-opacity="0.12"></rect>
              <line x1="0" y1="0" x2="0" y2="6" stroke=${a.color} stroke-width="2"></line>
            </pattern>`,
          )}
        </defs>
        ${offpeakRuns.map(
          ([i, j]) => svg`<rect
              class="offpeak-band"
              x=${x(i)}
              y=${mt}
              width=${Math.max(edge(j) - x(i), 0)}
              height=${ph}
            ></rect>
            ${edge(j) - x(i) > 140
              ? svg`<text class="period-label" x=${x(i) + 6} y=${mt + 14}>
                  ${this._t("chart_offpeak")}
                </text>`
              : nothing}`,
        )}
        ${colorRuns.map(
          ([i, j, color]) => svg`<rect
            class="day-strip"
            x=${x(i)}
            y=${mt + ph + 3}
            width=${Math.max(edge(j) - x(i), 0)}
            height="6"
            rx="2"
            fill=${dayColors[color] || "transparent"}
          >
            <title>${this._t(color)}</title>
          </rect>`,
        )}
        ${ticks.map(
          (v) => svg`<line class="gridline" x1=${ml} x2=${W - mr} y1=${y(v)} y2=${y(v)}></line>
            <text class="tick" x=${ml - 6} y=${y(v) + 4} text-anchor="end">${this._kw(v)}</text>`,
        )}
        ${hours.map(
          ({ i, t }) => svg`<text class="tick" x=${x(i)} y=${H - 6} text-anchor="middle">
            ${t.toLocaleTimeString(this.hass.language, { hour: "2-digit", minute: "2-digit" })}
          </text>`,
        )}
        ${m.stack.map(
          ({ appliance, low, high }) => svg`<path
            class="stack"
            d=${area(low, high)}
            fill=${appliance.color}
            fill-opacity="0.85"
          ></path>`,
        )}
        ${m.house
          ? (() => {
              const grid = c.grid.map((v) => v ?? 0);
              const house = m.house.map((v, i) => v ?? grid[i]);
              const supplyHigh = house.map((h, i) => Math.max(h, grid[i]));
              const chargeLow = house.map((h, i) => Math.min(h, grid[i]));
              return svg`<path
                  d=${area(grid, supplyHigh)}
                  fill=${m.sources.supply}
                  fill-opacity="0.3"
                ></path>
                <path d=${area(chargeLow, grid)} fill=${m.sources.charge} fill-opacity="0.3"></path>
                <path class="house-line" d=${line(m.house)}></path>`;
            })()
          : nothing}
        ${m.avoided.map(
          ({ appliance, low, high }) => svg`<path
            class="stack"
            d=${area(low, high)}
            fill=${`url(#hatch-${appliance.slot})`}
          ></path>`,
        )}
        ${m.lines.map(
          (d) => svg`<path class="device-line" d=${line(d.power)} stroke=${d.color}></path>`,
        )}
        <path class="soft-line" d=${steps(c.soft)}></path>
        ${lastSoft !== undefined
          ? svg`<text class="limit-label" x=${W - mr - 2} y=${y(lastSoft) - 5} text-anchor="end">
              ${this._t("chart_soft")} ${this._kw(lastSoft)} kW
            </text>`
          : nothing}
        ${c.hard !== null && c.hard !== undefined
          ? svg`<line class="hard-line" x1=${ml} x2=${W - mr} y1=${y(c.hard)} y2=${y(c.hard)}></line>
              <text class="limit-label" x=${W - mr - 2} y=${y(c.hard) - 5} text-anchor="end">
                ${this._t("chart_hard")} ${this._kw(c.hard)} kW
              </text>`
          : nothing}
        <path class="grid-line" d=${line(c.grid)}></path>
        ${hover !== null
          ? svg`<line class="cursor" x1=${x(hover)} x2=${x(hover)} y1=${mt} y2=${mt + ph}></line>
              ${c.grid[hover] !== null
                ? svg`<circle class="dot" cx=${x(hover)} cy=${y(c.grid[hover])} r="4"></circle>`
                : nothing}`
          : nothing}
      </svg>
      ${hover !== null ? this._renderTooltip(m, hover, x(hover), W) : nothing}
      <div class="legend">
        <span><i class="key grid"></i>${this._t("chart_grid")}</span>
        ${offpeakRuns.length
          ? html`<span><i class="key offpeak"></i>${this._t("chart_offpeak")}</span>`
          : nothing}
        ${colorRuns.length
          ? html`<span
              ><i
                class="key"
                style="background: linear-gradient(90deg, ${dayColors.blue} 0 33%, ${dayColors.white} 33% 66%, ${dayColors.red} 66%)"
              ></i
              >${this._t("chart_day_color")}</span
            >`
          : nothing}
        ${m.house
          ? html`<span><i class="key house"></i>${this._t("chart_house")}</span>
              <span
                ><i class="key" style="background: ${m.sources.supply}; opacity: 0.5"></i>${this._t(
                  "chart_supply",
                )}</span
              >
              <span
                ><i class="key" style="background: ${m.sources.charge}; opacity: 0.5"></i>${this._t(
                  "chart_charge",
                )}</span
              >`
          : nothing}
        <span><i class="key soft"></i>${this._t("chart_soft")}</span>
        ${c.hard !== null && c.hard !== undefined
          ? html`<span><i class="key hard"></i>${this._t("chart_hard")}</span>`
          : nothing}
        ${m.stack.map(
          ({ appliance }) =>
            html`<span><i class="key" style="background: ${appliance.color}"></i>${appliance.power_name || appliance.name}</span>`,
        )}
        ${m.avoided.length
          ? html`<span><i class="key avoided"></i>${this._t("chart_avoided")}</span>`
          : nothing}
      </div>
      ${m.devices.length
        ? html`<div class="legend devices">
            <span class="devices-title">${this._t("chart_devices")}</span>
            ${m.devices.map(
              (d) => html`<span class="device ${d.shown ? "" : "off"}">
                <button
                  class="device-toggle"
                  aria-pressed=${d.shown}
                  title=${this._t("chart_device_toggle", { name: d.name })}
                  @click=${() => this._toggleDevice(d)}
                >
                  <i class="key device" style="border-color: ${d.color}"></i>${d.name}
                </button>
                ${this._admin
                  ? html`<button
                  class="device-add"
                  title=${this._t("chart_add_shedding", { name: d.name })}
                  aria-label=${this._t("chart_add_shedding", { name: d.name })}
                  @click=${() => this._addDevice(d)}
                >
                  <ha-icon icon="mdi:plus-circle-outline"></ha-icon>
                </button>`
                  : nothing}
              </span>`,
            )}
          </div>`
        : nothing}
      ${shed.length
        ? html`<div class="timeline" style="--left: ${ml}px; --right: ${mr}px">
            ${shed.map(
              (a) => html`<div class="row">
                <span class="row-name">${a.name}</span>
                <div class="track">
                  ${a.shed.map((s) => {
                    const span = m.n * m.step;
                    const from = (new Date(s.start).getTime() - m.start) / span;
                    const to = (new Date(s.end).getTime() - m.start) / span;
                    return html`<span
                      class="bar ${s.reason}"
                      style="left: ${from * 100}%; width: ${Math.max((to - from) * 100, 0.5)}%; --c: ${a.color}"
                      title="${this._t("chart_shed")} · ${this._t(`reason_${s.reason}`)} · ${this._time(s.start)} → ${this._time(s.end)}"
                    ></span>`;
                  })}
                </div>
              </div>`,
            )}
          </div>`
        : nothing}
    `;
  }

  _toggleDevice(device) {
    this._devicesShown = { ...this._devicesShown, [device.power_entity]: !device.shown };
    try {
      localStorage.setItem(DEVICES_KEY, JSON.stringify(this._devicesShown));
    } catch {
      // Not kept: shown as chosen until the page reloads.
    }
  }

  // A new appliance, with the device's name and power sensor: its switch remains to be chosen.
  async _addDevice(device) {
    await this._select("appliances");
    await this._edit({
      name: device.name,
      power_entity: device.power_entity,
      running_entity: device.power_entity,
      running_states: ["on"],
    });
    await this.updateComplete;
    this.shadowRoot.querySelector(".editor")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  _onHover(ev, ml, pw, n) {
    const rect = ev.currentTarget.getBoundingClientRect();
    const i = Math.round(((ev.clientX - rect.left - ml) / pw) * (n - 1));
    this._hover = i < 0 || i >= n ? null : i;
  }

  _renderTooltip(m, i, left, width) {
    const c = m.c;
    const at = new Date(m.start + i * m.step);
    const value = (v) => (v === null || v === undefined ? "–" : `${this._kw(v)} kW`);
    const flip = left > width / 2;
    return html`<div
      class="tooltip"
      style=${flip ? `right: ${width - left + 12}px` : `left: ${left + 12}px`}
    >
      <div class="tip-time">
        ${at.toLocaleTimeString(this.hass.language, { hour: "2-digit", minute: "2-digit" })}
        ${c.colors?.[i]
          ? html`· ${this._chip(c.colors[i])}
              ${this._t(c.offpeak[i] ? "offpeak" : "peak")}`
          : nothing}
      </div>
      <div><i class="key grid"></i>${this._t("chart_grid")} <b>${value(c.grid[i])}</b></div>
      ${m.house && m.house[i] !== null
        ? html`<div><i class="key house"></i>${this._t("chart_house")} <b>${value(m.house[i])}</b></div>
            ${m.house[i] - (c.grid[i] ?? 0) > 0.05
              ? html`<div>
                  <i class="key" style="background: ${m.sources.supply}"></i>${this._t("chart_supply")}
                  <b>${value(m.house[i] - (c.grid[i] ?? 0))}</b>
                </div>`
              : nothing}
            ${(c.grid[i] ?? 0) - m.house[i] > 0.05
              ? html`<div>
                  <i class="key" style="background: ${m.sources.charge}"></i>${this._t("chart_charge")}
                  <b>${value((c.grid[i] ?? 0) - m.house[i])}</b>
                </div>`
              : nothing}`
        : nothing}
      ${c.soft[i] !== null
        ? html`<div><i class="key soft"></i>${this._t("chart_soft")} <b>${value(c.soft[i])}</b></div>`
        : nothing}
      ${m.stack.map(
        ({ appliance }) =>
          html`<div>
            <i class="key" style="background: ${appliance.color}"></i>${appliance.power_name || appliance.name}
            <b>${value(appliance.power[i])}</b>
          </div>`,
      )}
      ${m.lines
        .filter((d) => (d.power[i] ?? 0) >= 0.01)
        .map(
          (d) =>
            html`<div>
              <i class="key device" style="border-color: ${d.color}"></i>${d.name}
              <b>${value(d.power[i])}</b>
            </div>`,
        )}
      ${m.avoided
        .filter(({ appliance }) => appliance.avoided[i] > 0)
        .map(
          ({ appliance }) =>
            html`<div>
              <i class="key avoided"></i>${appliance.name} (${this._t("chart_avoided").toLowerCase()})
              <b>${value(appliance.avoided[i])}</b>
            </div>`,
        )}
    </div>`;
  }

  // --- Energy --------------------------------------------------------------

  _eur(value, digits = 2) {
    return Number(value).toLocaleString(this.hass?.language, {
      style: "currency",
      currency: "EUR",
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    });
  }

  _kwh(value) {
    const digits = value >= 100 ? 0 : 1;
    return `${Number(value).toLocaleString(this.hass?.language, {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    })} kWh`;
  }

  _date(iso, options) {
    return localDay(iso).toLocaleDateString(this.hass?.locale?.language || this.hass?.language, options);
  }

  _renderEnergy() {
    const e = this._energy;
    const [first, last] = this._energyPeriod();
    // Shown until the period asked for comes: dimmed.
    const stale = e && e.key !== this._energyKey(first, last);
    return html`
      ${this._energyError
        ? html`<div class="banner error">${this._t("error", { message: this._energyError })}</div>`
        : nothing}
      ${this._renderEnergyNav(first, last)}
      ${!e
        ? html`<div class="loading">…</div>`
        : html`<div class="energy-body ${stale ? "stale" : ""}">
            ${!e.source
              ? html`<div class="banner warning">${this._t("energy_no_source")}</div>`
              : nothing}
            <div class="grid">
              ${this._renderTotals(
                e,
                this._t("energy_summary_title"),
                null,
                sumDays(e.days),
                this._energyScale !== "day",
              )}
              ${this._renderPrices(e)}
            </div>
            ${e.billed?.length ? html`<div class="card">${this._renderBilled(e, e.days, true)}</div>` : nothing}
            ${this._renderEnergyHistory(e, first, last)}
            ${this._energyScale === "day" && e.days.length === 1 && e.days[0].devices?.length
              ? html`<div class="card">${this._renderDeviceUses(e.days[0])}</div>`
              : nothing}
            ${e.source
              ? html`<p class="muted note">${this._t(`energy_source_${e.source}`)}
                  (${e.entities.map((id) => this._entityName(id)).join(", ")})</p>`
              : nothing}
            ${e.solar || e.battery
              ? html`<p class="muted note">${this._t("energy_savings_help")}</p>`
              : nothing}
            ${e.shedding ? html`<p class="muted note">${this._t("energy_shed_help")}</p>` : nothing}
          </div>`}
    `;
  }

  _periodLabel(first, last) {
    const scale = this._energyScale;
    if (scale === "day") {
      return this._date(first, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    }
    if (scale === "week") {
      return `${this._date(first, { day: "numeric", month: "short" })} – ${this._date(last, {
        day: "numeric",
        month: "short",
        year: "numeric",
      })}`;
    }
    if (scale === "month") return this._date(first, { month: "long", year: "numeric" });
    return this._t("energy_tempo_year", { from: first.slice(0, 4), to: last.slice(0, 4) });
  }

  _renderEnergyNav(first, last, scales = ["day", "week", "month", "year"], more = nothing) {
    const today = this._dayToday(this._dayMode);
    const anchor = this._energyAnchor || today;
    const scale = this._energyScale;
    const later = first > today || shiftPeriod(scale, anchor, 1) > today;
    const current = first <= today && today <= last;
    return html`<div class="card energy-nav">
      <div class="range" role="group">
        ${scales.map(
          (s) => html`<button
            class=${scale === s ? "active" : ""}
            aria-pressed=${scale === s}
            @click=${() => this._showEnergy(s, this._energyAnchor)}
          >
            ${this._t(`energy_scale_${s}`)}
          </button>`,
        )}
      </div>
      <div class="stepper">
        <button
          class="icon-button"
          title=${this._t("energy_previous")}
          aria-label=${this._t("energy_previous")}
          @click=${() => this._showEnergy(scale, shiftPeriod(scale, anchor, -1))}
        >
          <ha-icon icon="mdi:chevron-left"></ha-icon>
        </button>
        <span class="period-name">${this._periodLabel(first, last)}</span>
        <button
          class="icon-button"
          title=${this._t("energy_next")}
          aria-label=${this._t("energy_next")}
          ?disabled=${later}
          @click=${() => this._showEnergy(scale, shiftPeriod(scale, anchor, 1))}
        >
          <ha-icon icon="mdi:chevron-right"></ha-icon>
        </button>
        <button ?disabled=${current} @click=${() => this._showEnergy(scale, null)}>
          ${this._t("energy_now")}
        </button>
      </div>
      <div class="nav-extra">${this._renderDayMode()} ${more}</div>
    </div>`;
  }

  _renderPrices(e) {
    return html`<div class="card">
      <h2>${this._t("prices_title")}</h2>
      <table class="prices">
        <thead>
          <tr>
            <th></th>
            <th>${this._t("offpeak")}</th>
            <th>${this._t("peak")}</th>
          </tr>
        </thead>
        <tbody>
          ${COLORS.map(
            (color) => html`<tr>
              <th>${this._chip(color)}</th>
              ${["offpeak", "peak"].map((period) => {
                const key = `${color}_${period}`;
                const now = e.current === key;
                return html`<td class=${now ? "now" : ""}>
                  ${this._eur(e.prices[key], 4)}
                  ${now ? html`<span class="badge">${this._t("price_now")}</span>` : nothing}
                </td>`;
              })}
            </tr>`,
          )}
        </tbody>
      </table>
      <p class="muted">
        ${this._t("offpeak_hours", { start: e.offpeak_start, end: e.offpeak_end })}
        ${e.default_prices.length ? html`<br />${this._t("prices_default")}` : nothing}
      </p>
    </div>`;
  }

  _renderTotals(e, title, subtitle, { totals, saved, count, taken, lost }, showDays) {
    // The colours of the days counted: today, only its own.
    const counted = [...COLORS, "unknown"].filter((c) => count[c]);
    const colors = counted.length ? counted : COLORS;
    const cell = (t) => html`<td>
      <div>${this._kwh(t.kwh)}</div>
      <div class="muted">${this._eur(t.eur)}</div>
    </td>`;
    const add = plus;
    const savings = [
      ...(e.solar ? ["solar"] : []),
      ...(e.battery ? ["battery"] : []),
      ...(e.shedding ? ["shed"] : []),
      ...(saved.export_offpeak.kwh + saved.export_peak.kwh > 0 ? ["export"] : []),
    ];
    const gain = (t) => html`<td>
      <div>${this._kwh(t.kwh)}</div>
      <div class=${t.eur < -0.005 ? "loss" : "gain"}>${this._eur(t.eur)}</div>
    </td>`;
    const savedOffpeak = add(...savings.map((n) => saved[`${n}_offpeak`]));
    const savedPeak = add(...savings.map((n) => saved[`${n}_peak`]));
    const offpeak = add(...colors.map((c) => totals[`${c}_offpeak`]));
    const peak = add(...colors.map((c) => totals[`${c}_peak`]));
    return html`<div class="card">
      <h2>${title}</h2>
      ${subtitle ? html`<p class="muted subtitle">${subtitle}</p>` : nothing}
      <table class="totals">
        <thead>
          <tr>
            <th></th>
            <th>${this._t("offpeak")}</th>
            <th>${this._t("peak")}</th>
            <th>${this._t("energy_total")}</th>
          </tr>
        </thead>
        <tbody>
          ${colors.map((color) => {
            const o = totals[`${color}_offpeak`];
            const p = totals[`${color}_peak`];
            return html`<tr>
              <th>
                ${this._chip(color)}
                ${showDays && count[color]
                  ? html`<div class="muted">${this._t("energy_days", { n: count[color] })}</div>`
                  : nothing}
              </th>
              ${cell(o)} ${cell(p)} ${cell(add(o, p))}
            </tr>`;
          })}
        </tbody>
        ${colors.length > 1
          ? html`<tbody>
              <tr class="total">
                <th>${this._t("energy_total")}</th>
                ${cell(offpeak)} ${cell(peak)} ${cell(add(offpeak, peak))}
              </tr>
            </tbody>`
          : nothing}
        ${TAKERS.some((n) => taken[`${n}_offpeak`].kwh + taken[`${n}_peak`].kwh > 0.05)
          ? html`<tbody class="takers">
              ${TAKERS.filter((n) => taken[`${n}_offpeak`].kwh + taken[`${n}_peak`].kwh > 0.05).map(
                (name) => html`<tr>
                  <th>
                    ${this._savingKey(name)}${this._t("energy_of_which", {
                      name: this._t(`energy_${name}`).toLowerCase(),
                    })}
                  </th>
                  ${cell(taken[`${name}_offpeak`])} ${cell(taken[`${name}_peak`])}
                  ${cell(add(taken[`${name}_offpeak`], taken[`${name}_peak`]))}
                </tr>`,
              )}
            </tbody>`
          : nothing}
        ${savings.length
          ? html`<tbody class="savings">
              <tr>
                <th colspan="4" class="section">${this._t("energy_savings")}</th>
              </tr>
              ${savings.map((name) => {
                const o = saved[`${name}_offpeak`];
                const p = saved[`${name}_peak`];
                return html`<tr>
                  <th>
                    ${this._savingKey(name)}${this._t(`energy_${name}`)}
                  </th>
                  ${gain(o)} ${gain(p)} ${gain(add(o, p))}
                </tr>`;
              })}
              ${savings.length > 1
                ? html`<tr class="sum">
                    <th>${this._t("energy_saved_total")}</th>
                    ${gain(savedOffpeak)} ${gain(savedPeak)} ${gain(add(savedOffpeak, savedPeak))}
                  </tr>`
                : nothing}
              ${lost && lost.offpeak.eur + lost.peak.eur >= 0.005
                ? html`<tr class="lost" title=${this._t("energy_lost_help")}>
                    <th>${this._t("energy_lost")}</th>
                    ${[lost.offpeak, lost.peak, add(lost.offpeak, lost.peak)].map(
                      (t) => html`<td><div class="muted">${this._eur(t.eur)}</div></td>`,
                    )}
                  </tr>`
                : nothing}
            </tbody>`
          : nothing}
      </table>
    </div>`;
  }

  // The bars of the period: its hours, days or months, empty ones included.
  // Each knows the period to open when clicked.
  _energyGroups(e, first, last) {
    const scale = this._energyScale;
    if (scale === "day") {
      // The whole day, its hours to come empty: a Tempo day from the end of
      // the off-peak hours to the same time the next day, a calendar day from
      // midnight to midnight.
      const byHour = new Map((e.hours || []).map((h) => [new Date(h.start).getTime(), h]));
      const [hh, mm] = e.calendar ? [0, 0] : (e.offpeak_end || "06:00").split(":").map(Number);
      const day = localDay(first);
      const end = new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1, hh, mm);
      const groups = [];
      for (let i = 0; ; i++) {
        const at = new Date(day.getFullYear(), day.getMonth(), day.getDate(), hh + i, mm);
        if (at >= end) break;
        const h = byHour.get(at.getTime());
        const time = at.toLocaleTimeString(this.hass.language, { hour: "2-digit", minute: "2-digit" });
        groups.push({
          key: at.toISOString(),
          label: time,
          title: h ? `${time} · ${this._t(h.color)} · ${this._t(h.offpeak ? "offpeak" : "peak")}` : time,
          ...sumDays(h ? [hourAsDay(h)] : []),
        });
      }
      return groups;
    }
    const byDay = new Map(e.days.map((d) => [d.day, d]));
    if (scale === "year") {
      const groups = [];
      for (let i = 0; i < 12; i++) {
        const month = shiftPeriod("month", first, i);
        const [mFirst, mLast] = periodOf("month", month);
        groups.push({
          key: month,
          open: ["month", month],
          label: this._date(month, { month: "short" }),
          title: this._date(month, { month: "long", year: "numeric" }),
          ...sumDays(e.days.filter((d) => d.day >= mFirst && d.day <= mLast)),
        });
      }
      return groups;
    }
    const groups = [];
    for (let day = first; day <= last; day = addDays(day, 1)) {
      groups.push({
        key: day,
        open: ["day", day],
        label:
          scale === "week"
            ? this._date(day, { weekday: "short", day: "numeric" })
            : this._date(day, { day: "numeric" }),
        title: this._date(day, { weekday: "long", day: "numeric", month: "long" }),
        ...sumDays(byDay.has(day) ? [byDay.get(day)] : []),
      });
    }
    return groups;
  }

  _renderUnit() {
    const toggle = (value, label) => html`<button
      class=${this._energyUnit === value ? "active" : ""}
      aria-pressed=${this._energyUnit === value}
      @click=${() => (this._energyUnit = value)}
    >
      ${label}
    </button>`;
    return html`<div class="range" role="group">${toggle("kwh", "kWh")} ${toggle("eur", "€")}</div>`;
  }

  _renderEnergyHistory(e, first, last) {
    return html`<div class="card chart-card">
      <div class="chart-head">
        <h2>${this._t("energy_history")}</h2>
        ${this._renderUnit()}
      </div>
      <div class="energy-box chart-box">${this._renderEnergyChart(e, this._energyGroups(e, first, last))}</div>
      ${this._energyScale !== "day" ? html`<p class="muted note">${this._t("energy_drill")}</p>` : nothing}
    </div>`;
  }

  // The legend key of a saving; none for the energy sold.
  _savingKey(name) {
    if (name === "export") return nothing;
    if (name === "shed") return html`<i class="key avoided"></i>`;
    if (TAKERS.includes(name)) {
      return html`<i class="key taker" style="--stripe: ${TAKER_COLORS[name]}"></i>`;
    }
    return html`<i class="key" style="background: ${this._savingColors()[name]}"></i>`;
  }

  _savingColors() {
    return this.hass?.themes?.darkMode ? SAVING_COLORS.dark : SAVING_COLORS.light;
  }

  _renderEnergyChart(e, groups) {
    const unit = this._energyUnit;
    const savingColors = this._savingColors();
    // The grid's tranches, then solar and battery on top (a loss is not drawn).
    // Each tranche: the house, then what the car and the battery took, hatched.
    const stack = [
      ...TRANCHES.flatMap((k) => [
        {
          key: k,
          color: TRANCHE_COLORS[k],
          of: (g) => {
            const { car, charge } = g.uses[k];
            const t = g.totals[k];
            return { kwh: t.kwh - car.kwh - charge.kwh, eur: t.eur - car.eur - charge.eur };
          },
        },
        ...TAKERS.map((name) => ({
          key: name,
          color: `url(#${name}-${k})`,
          of: (g) => g.uses[k][name],
        })),
      ]),
      ...SAVINGS.filter((n) => hasSaving(e, n)).map((n) => ({
        key: n,
        color: savingColors[n],
        of: (g) => plus(g.saved[`${n}_offpeak`], g.saved[`${n}_peak`]),
      })),
    ];
    const value = (part, g) => Math.max(part.of(g)[unit], 0);
    const format = (v) => (unit === "eur" ? this._eur(v) : this._kwh(v));
    const totalOf = (g) => stack.reduce((s, part) => s + value(part, g), 0);
    if (!groups.length || groups.every((g) => totalOf(g) === 0)) {
      return html`<p class="muted">${this._t("energy_no_data")}</p>`;
    }
    const W = Math.max(this._energyWidth || 0, 280);
    const H = Math.round(Math.min(Math.max(W * 0.25, 240), 360));
    const ml = 52;
    const mr = 12;
    const mt = 10;
    const mb = 24;
    const pw = W - ml - mr;
    const ph = H - mt - mb;
    // The top of the axis on a tick, above the highest bar.
    const highest = Math.max(...groups.map(totalOf)) * 1.05;
    const tickStep = niceCeil(highest / 4);
    const top = tickStep * Math.ceil(highest / tickStep - 1e-9);
    // The bars glide to their new heights; a new one grows from the axis.
    const target = { top };
    groups.forEach((g, i) => {
      for (const part of stack) {
        const v = value(part, g);
        if (v > 0) target[`${i}|${part.key}|${part.color}`] = v;
      }
    });
    const at = this._glide("bars", target, { top });
    const y = (v) => mt + ph - (v / at.top) * ph;
    const band = pw / groups.length;
    const barW = Math.max(Math.min(band * 0.7, 48), 2);
    const ticks = [];
    for (let v = 0; v <= Math.min(top, at.top) + 1e-9; v += tickStep) ticks.push(v);
    // As many labels as fit, about one per 56 px (hours: on round hours).
    let every = Math.max(1, Math.ceil(56 / band));
    if (this._energyScale === "day") every = [1, 2, 3, 4, 6, 12].find((n) => n >= every) || 12;
    // The car's or the battery's meter on standby (a few Wh an hour) is neither
    // drawn nor in the legend.
    const least = unit === "eur" ? 0.005 : 0.05;
    const shown = (part, v) => v > 0 && !(TAKERS.includes(part.key) && v < least);
    const drawn = stack.filter((part) => groups.some((g) => shown(part, value(part, g))));
    // One legend entry per kind: the car's and the battery's hatching whatever the tranche.
    const rank = (part) => (TRANCHES.includes(part.key) ? 0 : TAKERS.includes(part.key) ? 1 : 2);
    const used = drawn
      .filter((part, i) => drawn.findIndex((p) => p.key === part.key) === i)
      .sort((a, b) => rank(a) - rank(b));
    const hatched = TRANCHES.filter((k) => drawn.some((p) => p.color.endsWith(`-${k})`)));
    const hover = this._energyHover;
    const tick = (v) =>
      unit === "eur"
        ? Number(v).toLocaleString(this.hass?.language, { maximumFractionDigits: 2 })
        : this._kw(v);
    return html`
      <svg
        width=${W}
        height=${H}
        role="img"
        aria-label=${this._t("energy_summary", {
          period: this._t(
            { day: "energy_per_hour", year: "energy_per_month" }[this._energyScale] || "energy_per_day",
          ),
        })}
        class=${groups.some((g) => g.open) ? "drill" : ""}
        @click=${() => {
          const g = groups[this._energyHover];
          if (g?.open) this._showEnergy(...g.open);
        }}
        @pointermove=${(ev) => {
          const rect = ev.currentTarget.getBoundingClientRect();
          const i = Math.floor((ev.clientX - rect.left - ml) / band);
          this._energyHover = i < 0 || i >= groups.length ? null : i;
        }}
        @pointerleave=${() => (this._energyHover = null)}
      >
        <defs>
          <pattern
            id="shed-hatch"
            patternUnits="userSpaceOnUse"
            width="6"
            height="6"
            patternTransform="rotate(45)"
          >
            <rect class="hatch-back" width="6" height="6"></rect>
            <line class="hatch-line" x1="0" y1="0" x2="0" y2="6"></line>
          </pattern>
          ${hatched.flatMap((k) =>
            TAKERS.map(
              (name) => svg`<pattern
                id=${`${name}-${k}`}
                patternUnits="userSpaceOnUse"
                width="6"
                height="6"
                patternTransform="rotate(45)"
              >
                <rect width="6" height="6" fill=${TRANCHE_COLORS[k]}></rect>
                <line x1="0" y1="0" x2="0" y2="6" stroke=${TAKER_COLORS[name]} stroke-width="2.5"></line>
              </pattern>`,
            ),
          )}
        </defs>
        ${ticks.map(
          (v) => svg`<line class="gridline" x1=${ml} x2=${W - mr} y1=${y(v)} y2=${y(v)}></line>
            <text class="tick" x=${ml - 6} y=${y(v) + 4} text-anchor="end">${tick(v)}</text>`,
        )}
        ${groups.map((g, i) => {
          const cx = ml + band * (i + 0.5);
          let base = 0;
          return svg`
            ${hover === i
              ? svg`<rect class="bar-hover" x=${ml + band * i} y=${mt} width=${band} height=${ph}></rect>`
              : nothing}
            ${stack.map((part) => {
              const v = at[`${i}|${part.key}|${part.color}`] || 0;
              if (!shown(part, Math.max(v, value(part, g)))) return nothing;
              const y0 = y(base);
              base += v;
              return svg`<rect
                class="bar-seg"
                x=${cx - barW / 2}
                y=${y(base)}
                width=${barW}
                height=${Math.max(y0 - y(base), 0)}
                fill=${part.color}
              ></rect>`;
            })}
            ${i % every === 0
              ? svg`<text class="tick" x=${cx} y=${H - 6} text-anchor="middle">${g.label}</text>`
              : nothing}
          `;
        })}
      </svg>
      ${hover !== null ? this._renderEnergyTooltip(e, groups[hover], ml + band * (hover + 0.5), W) : nothing}
      <div class="legend">
        ${used.map(
          (part) => html`<span
            >${SAVINGS.includes(part.key) || TAKERS.includes(part.key)
              ? this._savingKey(part.key)
              : html`<i class="key" style="background: ${part.color}"></i>`}${this._partName(part.key)}${SAVINGS.includes(
              part.key,
            ) && unit === "eur"
              ? ` (${this._t("energy_saved")})`
              : nothing}</span
          >`,
        )}
      </div>
    `;
  }

  _partName(key) {
    if (SAVINGS.includes(key) || TAKERS.includes(key)) return this._t(`energy_${key}`);
    const [color, period] = key.split("_");
    return `${this._t(color)} · ${this._t(period)}`;
  }

  _renderEnergyTooltip(e, g, left, width) {
    const flip = left > width / 2;
    const rows = TRANCHES.filter((k) => g.totals[k].kwh > 0).reverse();
    const grid = plus(...TRANCHES.map((k) => g.totals[k]));
    const line = (color, name, t) => html`<div>
      <i class="key" style="background: ${color}"></i>${name}
      <b>${this._kwh(t.kwh)}</b> · ${this._eur(t.eur)}
    </div>`;
    const of = (name) => plus(g.saved[`${name}_offpeak`], g.saved[`${name}_peak`]);
    const exported = of("export");
    return html`<div class="tooltip" style=${flip ? `right: ${width - left + 16}px` : `left: ${left + 16}px`}>
      <div class="tip-time">${g.title}</div>
      ${rows.map((k) => line(TRANCHE_COLORS[k], this._partName(k), g.totals[k]))}
      <div>
        ${this._t("energy_total")} <b>${this._kwh(grid.kwh)}</b> · <b>${this._eur(grid.eur)}</b>
        ${TAKERS.map((name) => {
          const t = plus(g.taken[`${name}_offpeak`], g.taken[`${name}_peak`]);
          return t.kwh > 0.05
            ? html`<div class="muted">
                ${this._savingKey(name)}${this._t("energy_of_which", {
                  name: this._t(`energy_${name}`).toLowerCase(),
                })}
                ${this._kwh(t.kwh)} · ${this._eur(t.eur)}
              </div>`
            : nothing;
        })}
      </div>
      ${SAVINGS.filter((n) => hasSaving(e, n) && of(n).kwh > 0).map((n) => {
        const t = of(n);
        return html`<div>
          ${this._savingKey(n)}${this._t(`energy_${n}`)}
          <b>${this._kwh(t.kwh)}</b> · <span class="gain">${this._eur(t.eur)}</span>
        </div>`;
      })}
      ${exported.kwh > 0
        ? html`<div>
            ${this._t("energy_export")} <b>${this._kwh(exported.kwh)}</b> ·
            <span class="gain">${this._eur(exported.eur)}</span>
          </div>`
        : nothing}
    </div>`;
  }

  _renderAppliances() {
    const appliances = this._snapshot.appliances;
    return html`
      ${this._renderPowerLive()}
      ${this._draft && !this._draft.id ? this._renderEditor() : nothing}
      ${appliances.length === 0 && !this._draft
        ? html`<div class="card"><p class="muted">${this._t("no_appliance")}</p></div>`
        : nothing}
      <div class="grid">
        ${appliances.map((a) =>
          this._draft?.id === a.id ? this._renderEditor() : this._renderAppliance(a),
        )}
      </div>
      ${this._draft
        ? nothing
        : html`<button class="primary add" @click=${() => this._edit(null)}>
            <ha-icon icon="mdi:plus"></ha-icon>${this._t("add")}
          </button>`}
    `;
  }

  _renderAppliance(a) {
    const behaviour =
      a.behaviour === "reduced" && a.reduced_option
        ? `${this._t("behaviour_reduced")} → ${a.reduced_option}`
        : this._t(`behaviour_${a.behaviour}`);
    const details = [
      behaviour,
      this._t(`hours_${a.hours}`),
      this._t("priority", { value: a.priority }),
    ];
    const scheduled = COLORS.filter((c) => a[`schedule_${c}`]);
    if (a.hard_only) details.push(this._t("hard_only"));
    if (a.early_return) details.push(this._t("early_detail"));
    if (a.keep_entity) {
      details.push(
        this._t("keep", { entity: this._entityName(a.keep_entity), value: a.keep_at }),
      );
    }
    if (scheduled.length) {
      details.push(
        this._t("schedules", { colors: scheduled.map((c) => this._t(c).toLowerCase()).join(", ") }),
      );
    }
    return html`
      <div class="card appliance ${a.enabled ? "" : "disabled"}">
        <div class="row">
          <div class="grow">
            <div class="name">
              ${a.name}
              ${a.status.shed
                ? html`<span class="badge"
                    >${this._t("shed")}${a.status.early_done ? ` · ${this._t("early_done")}` : ""} ·
                    ${this._t("until", { time: this._time(a.status.until) })}</span
                  >`
                : a.status.kept_until
                  ? html`<span class="badge quiet"
                      >${this._t(a.status.early_back ? "early_back" : "kept")} ·
                      ${this._t("until", { time: this._time(a.status.kept_until) })}</span
                    >`
                  : a.status.watched
                  ? html`<span class="badge ${a.status.running ? "" : "quiet"}"
                      >${this._t(a.status.running ? "running_now" : "watched")} ·
                      ${this._t("until", { time: this._time(a.status.until) })}</span
                    >`
                  : nothing}
            </div>
            <div class="muted entity">${a.entity_id}</div>
            <div class="muted">
              ${a.colors.map((c) => this._chip(c))} ${details.join(" · ")}
            </div>
            ${a.status.shed ? this._renderDraws(a) : nothing}
          </div>
          <label class="switch" title=${a.enabled ? this._t("enabled") : this._t("disabled")}>
            <input
              type="checkbox"
              .checked=${a.enabled}
              aria-label=${this._t("field_enabled")}
              @change=${(ev) => this._toggle(a, ev.target.checked)}
            />
            <span class="slider"></span>
          </label>
        </div>
        <div class="actions">
          <button @click=${() => this._edit(a)}>${this._t("edit")}</button>
          <button class="danger" @click=${() => this._delete(a)}>${this._t("delete")}</button>
        </div>
      </div>
    `;
  }

  _renderEditor() {
    const draft = this._draft;
    return html`
      <div class="card editor">
        <h2>${draft.id ? draft.name : this._t("new_appliance")}</h2>
        <p class="muted">${this._t(`help_${draft.behaviour}`)}</p>
        ${this._formsReady
          ? html`${this._form(draft, this._schemaTop(draft))}
              ${draft.entity_id
                ? html`<div class="muted entity picked">${draft.entity_id}</div>`
                : nothing}
              ${this._form(draft, this._schemaRest(draft))}
              ${draft.behaviour === "alert"
                ? nothing
                : html`<h3>${this._t("schedules_title")}</h3>
                    <p class="muted">${this._t("schedules_help")}</p>
                    ${this._form(draft, this._schemaSchedules(draft))}`}`
          : html`<div class="loading">…</div>`}
        ${this._formError
          ? html`<div class="banner error">${this._t("error", { message: this._formError })}</div>`
          : nothing}
        <div class="actions">
          <button @click=${this._cancel}>${this._t("cancel")}</button>
          <button class="primary" ?disabled=${this._saving || !this._valid(draft)} @click=${this._save}>
            ${this._t("save")}
          </button>
        </div>
      </div>
    `;
  }

  _modes(entityId) {
    const state = this.hass.states[entityId];
    if (!state) return [];
    const domain = entityId.split(".")[0];
    const attributes = state.attributes;
    if (domain === "climate") return attributes.preset_modes || [];
    if (domain === "water_heater") return attributes.operation_list || [];
    return attributes.options || [];
  }

  _form(draft, schema) {
    return html`<ha-form
      .hass=${this.hass}
      .data=${draft}
      .schema=${schema}
      .computeLabel=${(field) => this._t(`field_${field.name}`)}
      @value-changed=${this._changed}
    ></ha-form>`;
  }

  // What to do, then to which entity: the entity's domains follow the behaviour.
  _schemaTop(draft) {
    const option = (value, label) => ({ value, label });
    const domains =
      draft.behaviour === "off"
        ? OFF_DOMAINS
        : draft.behaviour === "reduced"
          ? REDUCED_DOMAINS
          : undefined;
    return [
      {
        name: "behaviour",
        required: true,
        selector: {
          select: {
            mode: "dropdown",
            options: ["off", "reduced", "alert"].map((b) => option(b, this._t(`behaviour_${b}`))),
          },
        },
      },
      {
        name: "entity_id",
        required: true,
        selector: { entity: domains ? { domain: domains } : {} },
      },
    ];
  }

  _schemaRest(draft) {
    const option = (value, label) => ({ value, label });
    const behaviour = draft.behaviour;
    const notify = Object.keys(this.hass.services?.notify || {})
      .sort()
      .map((service) => option(`notify.${service}`, service));
    // A plain string field: the text selector leaves a gap below it.
    const schema = [{ name: "name", required: true, type: "string" }];
    if (behaviour === "reduced") {
      schema.push({
        name: "reduced_option",
        required: true,
        selector: {
          select: {
            mode: "dropdown",
            custom_value: true,
            options: this._modes(draft.entity_id).map((m) => option(m, m)),
          },
        },
      });
    }
    if (behaviour === "alert") {
      schema.push(
        { name: "running_entity", selector: { entity: {} } },
        {
          name: "running_above",
          selector: { number: { min: 0, step: 10, mode: "box", unit_of_measurement: "W" } },
        },
        { name: "running_states", selector: { text: {} } },
      );
    }
    schema.push(
      {
        name: "colors",
        required: true,
        selector: {
          select: { multiple: true, options: COLORS.map((c) => option(c, this._t(c))) },
        },
      },
      {
        name: "hours",
        required: true,
        selector: {
          select: {
            mode: "dropdown",
            options: ["peak", "day"].map((h) => option(h, this._t(`option_hours_${h}`))),
          },
        },
      },
      {
        name: "notify",
        selector: { select: { mode: "dropdown", custom_value: true, options: notify } },
      },
      { name: "priority", selector: { number: { min: 0, max: 100, step: 1, mode: "box" } } },
      { name: "power_entity", selector: { entity: { domain: "sensor", device_class: "power" } } },
      {
        name: "power_kw",
        selector: { number: { min: 0, max: 50, step: 0.1, mode: "box", unit_of_measurement: "kW" } },
      },
      { name: "backup_entity", selector: { entity: { domain: "sensor", device_class: "power" } } },
      { name: "hard_only", selector: { boolean: {} } },
      { name: "keep_entity", selector: { entity: { domain: ["sensor", "number", "input_number"] } } },
      { name: "keep_at", selector: { number: { step: "any", mode: "box" } } },
      { name: "early_return", selector: { boolean: {} } },
      {
        name: "early_kw",
        selector: { number: { min: 0, max: 50, step: 0.1, mode: "box", unit_of_measurement: "kW" } },
      },
      { name: "enabled", selector: { boolean: {} } },
    );
    return schema;
  }

  _schemaSchedules(draft) {
    const schema = [];
    if (draft.behaviour === "reduced") {
      schema.push({
        name: "normal_option",
        selector: {
          select: {
            mode: "dropdown",
            custom_value: true,
            options: this._modes(draft.entity_id).map((m) => ({ value: m, label: m })),
          },
        },
      });
    }
    for (const color of COLORS) {
      schema.push({ name: `schedule_${color}`, selector: { entity: { domain: "schedule" } } });
    }
    return schema;
  }

  _valid(draft) {
    if (!draft.name || !draft.entity_id || !draft.colors?.length) return false;
    if (draft.behaviour === "reduced" && !draft.reduced_option) return false;
    const keepAt = draft.keep_at !== null && draft.keep_at !== undefined && draft.keep_at !== "";
    if (!!draft.keep_entity !== keepAt) return false;
    const scheduled = COLORS.some((c) => draft[`schedule_${c}`]);
    if (scheduled && draft.behaviour === "reduced" && !draft.normal_option) return false;
    return true;
  }

  // --- Actions ---------------------------------------------------------

  async _edit(appliance) {
    this._formError = null;
    this._draft = appliance
      ? {
          ...EMPTY,
          ...appliance,
          running_states: (appliance.running_states || []).join(", "),
        }
      : { ...EMPTY };
    delete this._draft.status;
    if (!this._formsReady) {
      try {
        await loadForms();
        this._formsReady = true;
      } catch (err) {
        this._formError = err.message || String(err);
      }
    }
  }

  _changed(ev) {
    // Two forms share the draft: each sends only its own fields.
    const value = { ...this._draft, ...ev.detail.value };
    // Another behaviour: a mode chosen for the old entity no longer applies.
    if (value.entity_id !== this._draft.entity_id || value.behaviour !== this._draft.behaviour) {
      if (!this._modes(value.entity_id || "").includes(value.reduced_option)) {
        value.reduced_option = null;
      }
    }
    // A model of the wizard: the mode it prefers, once the entity is chosen.
    const template = this._template;
    if (template?.prefer && value.behaviour === "reduced" && value.entity_id && !value.reduced_option) {
      value.reduced_option = preferred(this._modes(value.entity_id), template.prefer);
    }
    // Named after its entity until a name is typed.
    if (!value.name && value.entity_id) value.name = this._entityName(value.entity_id);
    this._draft = value;
  }

  _cancel() {
    this._draft = null;
    this._template = null;
    this._formError = null;
  }

  _payload(draft) {
    const appliance = { ...draft };
    appliance.running_states = String(draft.running_states || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (!appliance.running_states.length) appliance.running_states = ["on"];
    for (const key of Object.keys(appliance)) {
      if (appliance[key] === "" || appliance[key] === undefined) appliance[key] = null;
    }
    if (appliance.behaviour === "alert") {
      for (const color of COLORS) appliance[`schedule_${color}`] = null;
    }
    if (appliance.priority === null) appliance.priority = 0;
    if (appliance.running_above === null) appliance.running_above = 50;
    if (!appliance.id) delete appliance.id;
    return appliance;
  }

  async _save() {
    this._saving = true;
    this._formError = null;
    try {
      await this.hass.callWS({
        type: "tempo_planner/appliances/save",
        appliance: this._payload(this._draft),
      });
      this._draft = null;
      this._template = null;
    } catch (err) {
      this._formError = err.message || String(err);
    } finally {
      this._saving = false;
    }
  }

  async _toggle(appliance, enabled) {
    try {
      const { status, ...rest } = appliance;
      await this.hass.callWS({
        type: "tempo_planner/appliances/save",
        appliance: { ...rest, enabled },
      });
    } catch (err) {
      this._error = err.message || String(err);
    }
  }

  // --- Power ---------------------------------------------------------------

  async _select(tab) {
    if (!this._tabs().includes(tab)) return;
    this._tab = tab;
    if (["appliances", "settings", "announcements"].includes(tab) && !this._formsReady) {
      try {
        await loadForms();
        this._formsReady = true;
      } catch (err) {
        this._error = err.message || String(err);
      }
    }
    if (tab === "settings") this._loadSettings();
    if (tab === "usages") {
      if (!USAGE_SCALES.includes(this._energyScale)) {
        this._showEnergy("month", this._energyAnchor);
      } else if (!this._energy?.families) {
        this._loadEnergy();
      }
    }
  }

  _powerSettings() {
    const { power_kw, level, soft_limit_now, hard_limit_now, early, ...settings } = this._snapshot.power;
    return settings;
  }

  _applianceKw(a) {
    const state = a.power_entity ? this.hass.states[a.power_entity] : null;
    if (state && !isNaN(Number(state.state))) {
      const unit = (state.attributes.unit_of_measurement || "W").toLowerCase();
      return unit === "kw" ? Number(state.state) : Number(state.state) / 1000;
    }
    return a.power_kw;
  }

  _kw(value) {
    return Number(value).toLocaleString(this.hass?.language, { maximumFractionDigits: 1 });
  }

  // The power now, and the order appliances are shed in.
  _renderPowerLive() {
    const p = this._snapshot.power;
    const order = this._snapshot.appliances.filter((a) => a.behaviour !== "alert");
    return html`
      <div class="grid">
      <div class="card">
        <h2>${this._t("power_now")}</h2>
        ${!p.enabled
          ? html`<p class="muted">${this._t("power_off")}</p>`
          : p.power_kw === null || p.power_kw === undefined
            ? html`<p class="muted">${this._t("power_no_reading")}</p>`
            : this._renderGauge(p)}
      </div>
      <div class="card">
        <h2>${this._t("power_order")}</h2>
        <p class="muted">${this._t("power_order_help")}</p>
        <ol class="order">
          ${order.map((a, index) => {
            const kw = this._applianceKw(a);
            return html`<li>
              <div class="grow">
                <div class="name">${a.name}</div>
                <div class="muted">
                  ${kw === null || kw === undefined ? this._t("unknown_power") : `${this._kw(kw)} kW`}
                  ${a.hard_only ? html` · ${this._t("hard_only")}` : nothing}
                  ${a.status.shed
                    ? html` · <span class="badge">${this._t("shed")}</span>`
                    : nothing}
                </div>
              </div>
              <button
                class="icon"
                title=${this._t("up")}
                aria-label=${this._t("up")}
                ?disabled=${index === 0}
                @click=${() => this._move(order, index, -1)}
              >
                ▲
              </button>
              <button
                class="icon"
                title=${this._t("down")}
                aria-label=${this._t("down")}
                ?disabled=${index === order.length - 1}
                @click=${() => this._move(order, index, 1)}
              >
                ▼
              </button>
            </li>`;
          })}
        </ol>
      </div>
      </div>
    `;
  }

  _renderGauge(p) {
    const top = Math.max(p.hard_limit_now || 0, p.soft_limit_now || 0, p.power_kw, 1) * 1.15;
    const pct = (value) => `${Math.min(100, (Math.max(value, 0) / top) * 100)}%`;
    return html`
      <div class="power">
        <span class="value">${this._kw(Math.max(p.power_kw, 0))} kW</span>
        <span class="level ${p.level}">${this._t(`level_${p.level}`)}</span>
      </div>
      <div class="gauge" role="img" aria-label="${this._kw(p.power_kw)} kW">
        <div class="fill ${p.level}" style="width: ${pct(p.power_kw)}"></div>
        ${p.soft_limit_now !== null && p.soft_limit_now !== undefined
          ? html`<div class="mark soft" style="left: ${pct(p.soft_limit_now)}"></div>`
          : nothing}
        ${p.hard_limit_now !== null && p.hard_limit_now !== undefined
          ? html`<div class="mark hard" style="left: ${pct(p.hard_limit_now)}"></div>`
          : nothing}
      </div>
      <div class="muted">
        ${p.soft_limit_now !== null && p.soft_limit_now !== undefined
          ? this._t("soft_limit", { value: this._kw(p.soft_limit_now) })
          : nothing}
        ${p.hard_limit_now !== null && p.hard_limit_now !== undefined
          ? html` · ${this._t("hard_limit", { value: this._kw(p.hard_limit_now) })}`
          : nothing}
      </div>
    `;
  }

  _powerSchema() {
    const kw = { number: { min: 0, max: 100, step: 0.1, mode: "box", unit_of_measurement: "kW" } };
    const seconds = { number: { min: 0, max: 3600, step: 5, mode: "box", unit_of_measurement: "s" } };
    return [
      { name: "enabled", selector: { boolean: {} } },
      // The meter's apparent power too (VA): what its breaker compares with the subscription.
      {
        name: "power_entity",
        selector: {
          entity: {
            filter: [
              { domain: "sensor", device_class: "power" },
              { domain: "sensor", device_class: "apparent_power" },
            ],
          },
        },
      },
      { name: "chart_entity", selector: { entity: { domain: "sensor", device_class: "power" } } },
      { name: "house_entity", selector: { entity: { domain: "sensor", device_class: "power" } } },
      { name: "soft_limit_kw", selector: kw },
      { name: "hard_limit_kw", selector: kw },
      {
        name: "soft_limits",
        type: "expandable",
        title: this._t("field_soft_limits"),
        schema: ["blue", "white", "red"].flatMap((c) =>
          ["peak", "offpeak"].map((period) => ({ name: `${c}_${period}`, selector: kw })),
        ),
      },
      { name: "restore_margin_kw", selector: kw },
      { name: "soft_delay_s", selector: seconds },
      { name: "hard_delay_s", selector: seconds },
      { name: "restore_delay_s", selector: seconds },
      {
        name: "early",
        type: "expandable",
        flatten: true,
        title: this._t("field_early"),
        schema: [
          { name: "early_enabled", selector: { boolean: {} } },
          { name: "early_act", selector: { boolean: {} } },
          { name: "early_from", selector: { time: {} } },
          {
            name: "early_margin_kwh",
            selector: { number: { min: 0, max: 50, step: 0.1, mode: "box", unit_of_measurement: "kWh" } },
          },
          { name: "early_grid_kw", selector: kw },
          { name: "early_grid_delay_s", selector: seconds },
          { name: "early_confirm_s", selector: seconds },
        ],
      },
    ];
  }

  // What the early return weighed last, or would have done while observing.
  _renderEarlyStatus() {
    const early = this._snapshot.power?.early;
    if (!this._snapshot.power?.early_enabled || !early?.at) return nothing;
    const name = (id) => this._snapshot.appliances.find((a) => a.id === id)?.name || id;
    const lines = Object.entries(early.would || {}).map(([id, at]) =>
      this._t("early_status_would", { name: name(id), time: this._time(at) }),
    );
    const learnt = [
      ...(early.learned?.base ? [this._t("early_learnt_base")] : []),
      ...(early.learned?.appliances?.length ? [this._t("early_learnt_draw")] : []),
    ];
    if (learnt.length) lines.push(this._t("early_status_learnt", { what: learnt.join(", ") }));
    if (early.missing) lines.push(this._t("early_status_missing"));
    else if (early.surplus_kwh !== null && early.surplus_kwh !== undefined && early.next) {
      lines.push(
        this._t("early_status_surplus", { surplus: early.surplus_kwh.toFixed(1), name: name(early.next) }),
      );
    }
    return lines.length ? html`${lines.map((l) => html`<p class="muted">${l}</p>`)}` : nothing;
  }

  // --- Settings -------------------------------------------------------------

  async _loadSettings() {
    try {
      [this._settings, this._usages] = await Promise.all([
        this.hass.callWS({ type: "tempo_planner/settings/get" }),
        this.hass.callWS({ type: "tempo_planner/families/get" }),
      ]);
    } catch (err) {
      this._error = err.message || String(err);
    }
  }

  // An entity, or the token, the planner can do without: said in its label.
  _settingLabel(field) {
    const label = this._settingText("label", field.name);
    const entity = field.selector?.entity || field.selector?.statistic || field.name === "conso_api_token";
    return entity && !field.required ? `${label} ${this._t("optional")}` : label;
  }

  // The settings refused, as the backend names them ("same_meter, billed_mixed").
  _settingsError(message) {
    return message
      .split(", ")
      .map((code) => (TEXTS.en[`settings_error_${code}`] ? this._t(`settings_error_${code}`) : code))
      .join(" ");
  }

  _settingText(kind, name) {
    const language = (this.hass?.language || "en").split("-")[0];
    const texts = SETTING_TEXTS[language] || SETTING_TEXTS.en;
    return texts[kind][name] ?? SETTING_TEXTS.en[kind][name] ?? (kind === "label" ? name : "");
  }

  _renderSettings() {
    if (!this._formsReady || !this._settings) return html`<div class="loading">…</div>`;
    return html`
      <div class="settings-head">
        <p class="muted note">${this._t("settings_reload")}</p>
        <button @click=${() => this._openWizard()}>
          <ha-icon icon="mdi:auto-fix"></ha-icon> ${this._t("wizard_open")}
        </button>
      </div>
      <div class="masonry">${SETTINGS_CARDS.map((card) =>
        this._renderSettingsCard(card),
      )}${this._renderUsageSettings()}</div>
    `;
  }

  // A card of the Settings tab, or a step of the wizard: then `nav` replaces its buttons.
  _renderSettingsCard(card, nav = null) {
    const fields = Object.fromEntries(this._settings.schema.map((f) => [f.name, f]));
    const pick = (names) => names.filter((name) => fields[name]).map((name) => fields[name]);
    const drafts = this._setDrafts || {};
    const draft = drafts[card.id] || {};
    const change = (part, value) => {
      this._setDrafts = { ...drafts, [card.id]: { ...draft, [part]: { ...draft[part], ...value } } };
      this._setNotes = { ...this._setNotes, [card.id]: null };
    };
    const schema = [
      ...pick(card.keys),
      ...(card.group
        ? [
            {
              type: "expandable",
              name: "",
              flatten: true,
              title: this._t(card.group.title),
              schema: pick(card.group.keys),
            },
          ]
        : []),
    ];
    const error = this._setErrors?.[card.id];
    const note = this._setNotes?.[card.id];
    const saving = this._setSaving === card.id;
    const suggested = (nav && this._wizMarks?.[card.id]) || new Set();
    const helper = (name) => {
      const help = this._settingText("help", name);
      return suggested.has(name) ? `${this._t("wizard_suggested")} ${help}` : help;
    };
    return html`<div class="card settings-card">
      <h2><ha-icon icon=${card.icon}></ha-icon> ${this._t(card.title || `settings_${card.id}`)}</h2>
      ${card.help ? html`<p class="muted card-help">${this._t(card.help)}</p>` : nothing}
      ${schema.length
        ? html`<ha-form
            .hass=${this.hass}
            .data=${{ ...this._settings.values, ...draft.options }}
            .schema=${schema}
            .computeLabel=${(field) => this._settingLabel(field)}
            .computeHelper=${(field) => helper(field.name)}
            @value-changed=${(ev) => change("options", ev.detail.value)}
          ></ha-form>`
        : nothing}
      ${card.extra === "power" ? this._renderPowerSettings(draft, change, card.simple) : nothing}
      ${card.extra === "dishwasher" ? this._renderDishwasherSettings(draft, change) : nothing}
      ${card.extra === "heating" ? this._renderHeatingSettings(draft, change) : nothing}
      ${error
        ? html`<div class="banner error">${this._t("error", { message: this._settingsError(error) })}</div>`
        : nothing}
      ${nav ||
      html`<div class="actions">
        ${note ? html`<span class="muted">${this._t(note)}</span>` : nothing}
        <button
          ?disabled=${!drafts[card.id] || saving}
          @click=${() => {
            const { [card.id]: _, ...rest } = drafts;
            this._setDrafts = rest;
            this._setErrors = { ...this._setErrors, [card.id]: null };
          }}
        >
          ${this._t("cancel")}
        </button>
        <button
          class="primary"
          ?disabled=${!drafts[card.id] || saving}
          @click=${() => this._saveSettingsCard(card)}
        >
          ${saving ? "…" : this._t("save")}
        </button>
      </div>`}
    </div>`;
  }

  // The family of each device: saved apart, without a reload.
  _renderUsageSettings() {
    const { families, devices } = this._usages || {};
    if (!devices?.length) return nothing;
    const id = "usages";
    const drafts = this._setDrafts || {};
    const draft = drafts[id];
    const error = this._setErrors?.[id];
    const note = this._setNotes?.[id];
    const saving = this._setSaving === id;
    const options = families.map((value) => ({ value, label: this._t(`family_${value}`) }));
    const names = Object.fromEntries(devices.map((d) => [d.id, d.name]));
    return html`<div class="card settings-card">
      <h2><ha-icon icon="mdi:chart-donut"></ha-icon> ${this._t("settings_usages")}</h2>
      <p class="muted">${this._t("settings_usages_help")}</p>
      <ha-form
        .hass=${this.hass}
        .data=${{ ...Object.fromEntries(devices.map((d) => [d.id, d.family])), ...draft }}
        .schema=${devices.map((d) => ({
          name: d.id,
          required: true,
          selector: { select: { options, mode: "dropdown" } },
        }))}
        .computeLabel=${(field) => names[field.name]}
        @value-changed=${(ev) => {
          this._setDrafts = { ...drafts, [id]: ev.detail.value };
          this._setNotes = { ...this._setNotes, [id]: null };
        }}
      ></ha-form>
      ${error ? html`<div class="banner error">${this._t("error", { message: error })}</div>` : nothing}
      <div class="actions">
        ${note ? html`<span class="muted">${this._t(note)}</span>` : nothing}
        <button
          ?disabled=${!draft || saving}
          @click=${() => {
            const { [id]: _, ...rest } = drafts;
            this._setDrafts = rest;
            this._setErrors = { ...this._setErrors, [id]: null };
          }}
        >
          ${this._t("cancel")}
        </button>
        <button class="primary" ?disabled=${!draft || saving} @click=${() => this._saveUsages(draft)}>
          ${saving ? "…" : this._t("save")}
        </button>
      </div>
    </div>`;
  }

  async _saveUsages(draft) {
    const id = "usages";
    this._setSaving = id;
    this._setErrors = { ...this._setErrors, [id]: null };
    try {
      const known = new Set(this._usages.devices.map((d) => d.id));
      const families = Object.fromEntries(
        Object.entries(draft).filter(([device, family]) => known.has(device) && family),
      );
      const result = await this.hass.callWS({ type: "tempo_planner/families/save", families });
      this._usages = { ...this._usages, devices: result.devices };
      // The Energy tab reads them again.
      energyCache.clear();
      this._energy = null;
      this._energyAt = 0;
      const { [id]: _, ...rest } = this._setDrafts || {};
      this._setDrafts = rest;
      this._setNotes = { ...this._setNotes, [id]: "saved" };
    } catch (err) {
      this._setErrors = { ...this._setErrors, [id]: err.message || String(err) };
    } finally {
      this._setSaving = null;
    }
  }

  // `simple`, for the wizard: only what a first setup needs, the delays left as they are.
  _renderPowerSettings(draft, change, simple = false) {
    let schema = this._powerSchema();
    let early = [];
    if (simple) {
      const flat = schema.flatMap((field) => (field.flatten ? field.schema : [field]));
      const pick = (names) => names.map((name) => flat.find((field) => field.name === name)).filter(Boolean);
      // The early return apart, with what it does: a lone switch under the limits goes unseen.
      schema = pick(WIZARD_POWER.filter((name) => name !== "early_enabled"));
      early = pick(["early_enabled"]);
    }
    const form = (fields) => html`<ha-form
      .hass=${this.hass}
      .data=${{ ...this._powerSettings(), ...draft.extra }}
      .schema=${fields}
      .computeLabel=${(field) => this._t(POWER_LABELS[field.name] || `field_${field.name}`)}
      @value-changed=${(ev) => change("extra", ev.detail.value)}
    ></ha-form>`;
    return html`
      <h3>${this._t("settings_shedding")}</h3>
      <p class="muted">${this._t("power_help")}</p>
      ${form(schema)}
      ${early.length
        ? html`<h3>${this._t("field_early")}</h3>
            <p class="muted card-help">${this._t("wizard_early_help")}</p>
            ${form(early)}`
        : nothing}
    `;
  }

  // The heating's settings, as saved: without what was learnt.
  _heatingSettings() {
    const { model, days, last_day, draw_now, preheat_status, suggestions, ...saved } =
      this._snapshot.heating || {};
    return saved;
  }

  _heatingSchema() {
    const celsius = { number: { min: 5, max: 30, step: 0.5, mode: "box", unit_of_measurement: "°C" } };
    const temperature = { entity: { domain: "sensor", device_class: "temperature" } };
    // Only an appliance with a power sensor tells when the heating runs: without one,
    // nothing is learnt but the evenings. One chosen already stays, said so.
    const chosen = this._heatingSettings().appliance_id;
    const appliances = (this._snapshot.appliances || [])
      .filter((a) => a.power_entity || a.id === chosen)
      .map((a) => ({
        value: a.id,
        label: a.power_entity ? a.name : this._t("heating_no_power", { name: a.name }),
      }));
    return [
      { name: "enabled", selector: { boolean: {} } },
      { name: "indoor_entities", selector: { entity: { ...temperature.entity, multiple: true } } },
      { name: "outdoor_entity", selector: temperature },
      { name: "appliance_id", selector: { select: { options: appliances, mode: "dropdown" } } },
      { name: "floor_c", selector: celsius },
      {
        name: "preheat",
        type: "expandable",
        flatten: true,
        title: this._t("field_heating_preheat"),
        schema: [
          { name: "preheat_enabled", selector: { boolean: {} } },
          { name: "preheat_act", selector: { boolean: {} } },
          { name: "preheat_entities", selector: { entity: { domain: "climate", multiple: true } } },
          { name: "preheat_max_c", selector: celsius },
          { name: "preheat_not_before", selector: { time: {} } },
        ],
      },
    ];
  }

  // What the house is learnt from, what it taught, and tonight's preheat.
  _renderHeatingSettings(draft, change) {
    return html`
      <p class="muted">${this._t("heating_help")}</p>
      <ha-form
        .hass=${this.hass}
        .data=${{ ...this._heatingSettings(), ...draft.extra }}
        .schema=${this._heatingSchema()}
        .computeLabel=${(field) => this._t(`field_heating_${field.name}`)}
        @value-changed=${(ev) => change("extra", ev.detail.value)}
      ></ha-form>
      ${this._snapshot.heating?.enabled ? html`<p class="muted">${this._t("learnt_moved")}</p>` : nothing}
    `;
  }

  _renderHeatingModel() {
    const heating = this._snapshot.heating;
    if (!heating?.enabled) return nothing;
    const m = heating.model || {};
    const number = (value, digits) =>
      value.toLocaleString(this.hass.locale?.language, {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      });
    const pad = (h) => `${String(h).padStart(2, "0")}:00`;
    const hours = Object.keys(m.evening || {}).map(Number);
    const evening = Object.values(m.evening || {}).reduce((sum, kw) => sum + kw, 0);
    // Each value with the samples it stands on.
    const rows = [
      ["heating_cooling", m.cooling_k, (v) => number(v * 15, 2)],
      ["heating_rate", m.rate, (v) => number(v, 1)],
      ["heating_kwh_per_c", m.kwh_per_c, (v) => number(v, 1)],
      ["heating_draw", m.draw, (v) => number(v, 1)],
    ]
      .filter(([, learnt]) => learnt?.samples && learnt.value !== null)
      .map(([key, learnt, shown]) => [this._t(key, { value: shown(learnt.value) }), learnt.samples, learnt.usable]);
    if (hours.length) {
      rows.push([
        this._t("heating_evening", {
          value: number(evening, 1),
          from: pad(Math.min(...hours)),
          to: pad(Math.max(...hours) + 1),
        }),
        m.evenings,
        m.usable_evening,
      ]);
    }
    return html`
      ${heating.days
        ? html`<p class="muted">
            ${this._t("heating_days", { days: heating.days, day: this._date(heating.last_day) })}
          </p>`
        : nothing}
      ${rows.length
        ? html`<ul class="learnt">
            ${rows.map(
              ([text, n, usable]) => html`<li>
                ${text}
                <span class="muted">— ${this._t(usable ? "heating_used" : "heating_not_yet", { n })}</span>
              </li>`,
            )}
          </ul>`
        : html`<p class="muted">${this._t("heating_none")}</p>`}
      ${heating.draw_now != null && m.draw?.usable
        ? html`<p class="muted">${this._t("heating_draw_now", { value: number(heating.draw_now, 1) })}</p>`
        : nothing}
    `;
  }

  // Learnt enough to drive what was only observed: proposed, with a button.
  _renderSuggestions() {
    const suggestions = this._admin ? this._snapshot.heating?.suggestions || [] : [];
    return suggestions.map(
      (suggestion) => html`<div class="banner info suggestion">
        <span>${this._t(`suggest_${suggestion}`)}</span>
        <span class="suggestion-actions">
          <button @click=${() => this._answerSuggestion(suggestion, false)}>${this._t("suggest_decline")}</button>
          <button class="primary" @click=${() => this._answerSuggestion(suggestion, true)}>
            ${this._t("suggest_accept")}
          </button>
        </span>
      </div>`,
    );
  }

  async _answerSuggestion(suggestion, accept) {
    try {
      await this.hass.callWS({ type: "tempo_planner/heating/suggestion", suggestion, accept });
    } catch (err) {
      this._error = err.message || String(err);
    }
  }

  _renderPreheatStatus() {
    const heating = this._snapshot.heating;
    const status = heating?.preheat_status;
    if (!heating?.preheat_enabled || !status?.date) return nothing;
    const target = status.target != null ? status.target : status.set_to;
    let line = null;
    if (status.restored) line = this._t("preheat_status_restored", { time: this._time(status.restored) });
    else if (status.started)
      line = this._t(status.observing ? "preheat_status_would" : "preheat_status_started", {
        target,
        start: this._time(status.started),
      });
    else if (status.reason === "color") line = this._t("preheat_status_color");
    else if (status.reason === "mild") line = this._t("preheat_status_mild", { floor: status.floor ?? heating.floor_c });
    else if (status.reason === "setpoint") line = this._t("preheat_status_setpoint");
    else if (status.start) line = this._t("preheat_status_planned", { target, start: this._time(status.start) });
    return line ? html`<p class="muted">${line}</p>` : nothing;
  }

  // The dishwasher's delayed start, set to the planned time when it is prepared.
  _renderDishwasherSettings(draft, change) {
    const { last, ...saved } = this._snapshot.dishwasher || {};
    return html`
      <h3>${this._t("settings_delayed")}</h3>
      <p class="muted">${this._t("dishwasher_help")}</p>
      <ha-form
        .hass=${this.hass}
        .data=${{ ...saved, ...draft.extra }}
        .schema=${[
          { name: "enabled", selector: { boolean: {} } },
          { name: "trigger_entity", selector: { entity: {} } },
          { name: "delay_entity", selector: { entity: { domain: ["number", "input_number"] } } },
        ]}
        .computeLabel=${(field) => this._t(DISHWASHER_LABELS[field.name] || `field_${field.name}`)}
        @value-changed=${(ev) => change("extra", ev.detail.value)}
      ></ha-form>
      ${last
        ? html`<p class="muted">
            ${this._t("dishwasher_last", { at: this._time(last.at), start: this._time(last.start) })}
          </p>`
        : nothing}
    `;
  }

  // The shedding's or the dishwasher's part first: saving the rest reloads the integration.
  async _saveSettingsCard(card) {
    const draft = (this._setDrafts || {})[card.id];
    if (!draft) return true;
    this._setSaving = card.id;
    this._setErrors = { ...this._setErrors, [card.id]: null };
    try {
      if (draft.extra && card.extra === "power") {
        await this.hass.callWS({
          type: "tempo_planner/power/save",
          power: cleanPower({ ...this._powerSettings(), ...draft.extra }),
        });
      }
      if (draft.extra && card.extra === "dishwasher") {
        const { last, ...saved } = this._snapshot.dishwasher || {};
        const dishwasher = { ...saved, ...draft.extra };
        for (const key of ["trigger_entity", "delay_entity"]) {
          if (!dishwasher[key]) dishwasher[key] = null;
        }
        await this.hass.callWS({ type: "tempo_planner/dishwasher/save", dishwasher });
      }
      if (draft.extra && card.extra === "heating") {
        await this.hass.callWS({
          type: "tempo_planner/heating/save",
          heating: cleanHeating({ ...this._heatingSettings(), ...draft.extra }),
        });
      }
      if (draft.options) {
        const keys = [...card.keys, ...(card.group?.keys || [])];
        const settings = Object.fromEntries(
          keys.map((key) => {
            const value = draft.options[key];
            return [key, value === "" || value === undefined ? null : value];
          }),
        );
        const result = await this.hass.callWS({ type: "tempo_planner/settings/save", settings });
        this._settings = { ...this._settings, values: result.values };
      }
      const { [card.id]: _, ...rest } = this._setDrafts || {};
      this._setDrafts = rest;
      this._setNotes = { ...this._setNotes, [card.id]: "saved" };
      return true;
    } catch (err) {
      this._setErrors = { ...this._setErrors, [card.id]: err.message || String(err) };
      return false;
    } finally {
      this._setSaving = null;
    }
  }


  // --- Setup wizard ----------------------------------------------------------

  async _openWizard() {
    this._wizStep = 0;
    this._wizBusy = true;
    this._wizMarks = {};
    try {
      if (!this._formsReady) {
        await loadForms();
        this._formsReady = true;
      }
      [this._setup] = await Promise.all([
        this.hass.callWS({ type: "tempo_planner/setup/get" }),
        this._loadSettings(),
      ]);
    } catch (err) {
      this._error = err.message || String(err);
      this._wizStep = null;
    } finally {
      this._wizBusy = false;
    }
  }

  // Put aside or gone through: either way it no longer opens by itself.
  async _closeWizard() {
    const ids = new Set(WIZARD_STEPS.map((step) => step.id));
    this._setDrafts = Object.fromEntries(Object.entries(this._setDrafts || {}).filter(([id]) => !ids.has(id)));
    this._setErrors = Object.fromEntries(Object.entries(this._setErrors || {}).filter(([id]) => !ids.has(id)));
    this._wizStep = null;
    this._draft = null;
    this._template = null;
    try {
      await this.hass.callWS({ type: "tempo_planner/setup/finish" });
    } catch (err) {
      this._error = err.message || String(err);
    }
  }

  _wizardGo(index) {
    this._draft = null;
    this._template = null;
    this._wizStep = index;
    const card = WIZARD_STEPS[index];
    if (!(card.id in (this._wizMarks || {}))) this._wizardPrefill(card);
    this.shadowRoot.querySelector(".content")?.scrollIntoView({ block: "start" });
  }

  // The step's draft, filled in with what the integrations suggest for what is still unset.
  _wizardPrefill(card) {
    const suggestions = this._setup?.suggestions || {};
    const unset = new Set(this._setup?.unset || []);
    const keys = [...(card.keys || []), ...(card.group?.keys || [])];
    const marks = new Set();
    const options = Object.fromEntries(keys.map((key) => [key, this._settings.values[key]]));
    for (const key of keys) {
      if (key in suggestions && unset.has(key)) {
        options[key] = suggestions[key];
        marks.add(key);
      }
    }
    const current =
      card.extra === "power" ? this._powerSettings() : card.extra === "heating" ? this._heatingSettings() : {};
    const extra = {};
    for (const key of WIZARD_EXTRAS[card.extra] || []) {
      if (key in suggestions && !current[key]) {
        extra[key] = suggestions[key];
        marks.add(key);
      }
    }
    this._wizMarks = { ...this._wizMarks, [card.id]: marks };
    if (!marks.size) return;
    const draft = {};
    if (keys.some((key) => marks.has(key))) draft.options = options;
    if (Object.keys(extra).length) draft.extra = extra;
    this._setDrafts = { ...this._setDrafts, [card.id]: draft };
  }

  _wizardSkip(card) {
    const { [card.id]: _, ...rest } = this._setDrafts || {};
    this._setDrafts = rest;
    this._setErrors = { ...this._setErrors, [card.id]: null };
    this._wizardGo(this._wizStep + 1);
  }

  // Saved as its card would be: a choice refused keeps the step open, with why.
  async _wizardNext(card) {
    if (await this._saveSettingsCard(card)) this._wizardGo(this._wizStep + 1);
  }

  _wizardNav(card) {
    const index = this._wizStep;
    const last = WIZARD_STEPS.length - 1;
    const busy = this._setSaving === card.id || this._wizBusy;
    // An appliance being edited is saved or cancelled first.
    const held = busy || !!this._draft;
    let forward;
    if (index === 0) {
      forward = html`<button @click=${() => this._closeWizard()}>${this._t("wizard_later")}</button>
        <button class="primary" @click=${() => this._wizardGo(1)}>${this._t("wizard_start")}</button>`;
    } else if (index === last) {
      forward = html`<button class="primary" @click=${() => this._closeWizard()}>${this._t("wizard_finish")}</button>`;
    } else {
      forward = html`<button ?disabled=${held} @click=${() => this._wizardSkip(card)}>${this._t("wizard_skip")}</button>
        <button class="primary" ?disabled=${held} @click=${() => this._wizardNext(card)}>
          ${busy ? "…" : this._t("wizard_next")}
        </button>`;
    }
    return html`<div class="actions wizard-nav">
      ${index > 0
        ? html`<button ?disabled=${held} @click=${() => this._wizardGo(index - 1)}>${this._t("wizard_back")}</button>`
        : nothing}
      <span class="spacer"></span>
      ${forward}
    </div>`;
  }

  _renderWizard() {
    if (this._wizBusy || !this._settings || !this._formsReady) return html`<div class="loading">…</div>`;
    const index = this._wizStep;
    const card = WIZARD_STEPS[index];
    const nav = this._wizardNav(card);
    const marks = this._wizMarks?.[card.id]?.size || 0;
    let body;
    if (card.id === "welcome") body = this._renderWizardWelcome(card, nav);
    else if (card.id === "summary") body = this._renderWizardSummary(card, nav);
    else if (card.appliances) body = this._renderWizardAppliances(card, nav);
    else body = this._renderSettingsCard(card, nav);
    return html`<div class="wizard">
      <div class="wizard-head">
        <h1>${this._t("wizard_title")}</h1>
        <span class="muted">${this._t("wizard_step", { n: index + 1, total: WIZARD_STEPS.length })}</span>
        <button class="link" @click=${() => this._closeWizard()}>${this._t("wizard_quit")}</button>
      </div>
      <ol class="wizard-steps">
        ${WIZARD_STEPS.map(
          (step, i) => html`<li class=${i === index ? "active" : i < index ? "done" : ""} title=${this._t(step.title)}>
            <ha-icon icon=${step.icon}></ha-icon>
          </li>`,
        )}
      </ol>
      ${marks ? html`<div class="banner info">${this._t("wizard_prefilled", { count: marks })}</div>` : nothing}
      ${body}
    </div>`;
  }

  _renderWizardWelcome(card, nav) {
    return html`<div class="card settings-card">
      <h2><ha-icon icon=${card.icon}></ha-icon> ${this._t(card.title)}</h2>
      <p>${this._t(card.help)}</p>
      <ul class="wizard-list">
        ${WIZARD_STEPS.slice(1, -1).map(
          (step) => html`<li><ha-icon icon=${step.icon}></ha-icon> ${this._t(step.title)}</li>`,
        )}
      </ul>
      <p class="muted">${this._t("wizard_welcome_skip")}</p>
      ${nav}
    </div>`;
  }

  // The appliances so far, and a model to start the next one from.
  _renderWizardAppliances(card, nav) {
    const appliances = this._snapshot.appliances;
    return html`<div class="card settings-card">
      <h2><ha-icon icon=${card.icon}></ha-icon> ${this._t(card.title)}</h2>
      <p class="muted">${this._t(card.help)}</p>
      ${appliances.length
        ? html`<ul class="wizard-list">
            ${appliances.map(
              (a) => html`<li>
                <ha-icon icon="mdi:check"></ha-icon> ${a.name}
                <span class="muted">${this._t(`behaviour_${a.behaviour}`)}</span>
              </li>`,
            )}
          </ul>`
        : nothing}
      ${this._draft
        ? this._renderEditor()
        : html`<div class="templates">
            ${TEMPLATES.map(
              (template) => html`<button class="template" @click=${() => this._fromTemplate(template)}>
                <ha-icon icon=${template.icon}></ha-icon>
                <span>
                  <strong>${this._t(`template_${template.id}`)}</strong>
                  <span class="muted">${this._t(`template_${template.id}_help`)}</span>
                </span>
              </button>`,
            )}
          </div>`}
      ${nav}
    </div>`;
  }

  async _fromTemplate(template) {
    // Heating and hot water are named so; anything else after its entity.
    const name = template.prefer ? this._t(`template_${template.id}`) : "";
    await this._edit({ ...template.draft, name });
    this._template = template;
  }

  // Where the house stands now, and what only says what it would do.
  _renderWizardSummary(card, nav) {
    const values = this._settings.values;
    const { appliances, power, heating } = this._snapshot;
    const hhmm = (value) => String(value || "").slice(0, 5);
    const mode = (enabled, act) => this._t(!enabled ? "summary_off" : act ? "summary_act" : "summary_observe");
    const rows = [
      [
        "mdi:calendar-star",
        "wizard_tempo",
        values.tomorrow_color_entity
          ? this._t("summary_colors_entity", { name: this._entityName(values.tomorrow_color_entity) })
          : this._t("summary_colors_rte"),
      ],
      [
        "mdi:file-sign",
        "wizard_contract",
        this._t("summary_contract", {
          start: hhmm(values.offpeak_start),
          end: hhmm(values.offpeak_end),
          kw: this._kw(values.max_power_kw),
        }),
      ],
      ["mdi:power-plug", "wizard_appliances", this._t("summary_appliances", { count: appliances.length })],
      [
        "mdi:home-battery",
        "wizard_battery",
        values.battery_soc_entity ? this._entityName(values.battery_soc_entity) : this._t("summary_none"),
      ],
      ["mdi:home-lightning-bolt", "summary_shedding", this._t(power.enabled ? "summary_on" : "summary_off")],
      ["mdi:battery-arrow-up", "summary_early", mode(power.early_enabled, power.early_act)],
      ["mdi:school-outline", "summary_learning", this._t(heating?.enabled ? "summary_on" : "summary_off")],
      [
        "mdi:radiator",
        "summary_preheat",
        mode(heating?.enabled && heating?.preheat_enabled, heating?.preheat_act),
      ],
    ];
    return html`<div class="card settings-card">
      <h2><ha-icon icon=${card.icon}></ha-icon> ${this._t(card.title)}</h2>
      <table class="wizard-summary">
        ${rows.map(
          ([icon, title, value]) => html`<tr>
            <td><ha-icon icon=${icon}></ha-icon></td>
            <th>${this._t(title)}</th>
            <td>${value}</td>
          </tr>`,
        )}
      </table>
      <p class="muted">${this._t(card.help)}</p>
      ${nav}
    </div>`;
  }

  // --- Announcements -----------------------------------------------------

  _renderAnnouncements() {
    if (!this._formsReady) return html`<div class="loading">…</div>`;
    const draft = this._announceDraft || this._snapshot.announcements;
    const option = (value, label) => ({ value, label });
    const notify = Object.keys(this.hass.services?.notify || {})
      .sort()
      .map((service) => option(`notify.${service}`, service));
    const change = (values) => {
      this._announceDraft = { ...draft, ...values };
      this._announceNote = null;
    };
    const form = (schema) => html`<ha-form
      .hass=${this.hass}
      .data=${draft}
      .schema=${schema}
      .computeLabel=${(field) => this._t(`field_${field.name}`)}
      @value-changed=${(ev) => change(ev.detail.value)}
    ></ha-form>`;
    // Three chips to toggle, coloured like the days.
    const colors = (key) => html`<div class="color-toggles" role="group" aria-label=${this._t("field_colors")}>
      ${COLORS.map((c) => {
        const on = (draft[key] || []).includes(c);
        return html`<button
          class="chip ${c} ${on ? "" : "off"}"
          aria-pressed=${on}
          @click=${() =>
            change({
              [key]: on ? draft[key].filter((x) => x !== c) : COLORS.filter((x) => x === c || draft[key].includes(x)),
            })}
        >
          ${on ? "✓ " : ""}${this._t(c)}
        </button>`;
      })}
    </div>`;
    const head = (title, enabledKey, channel) => html`<div class="section-head">
      <h2>${this._t(title)}</h2>
      ${channel
        ? html`<button
            ?disabled=${!!this._announceDraft}
            title=${this._t("announce_test_help")}
            @click=${() => this._testAnnouncement(channel)}
          >
            ${this._t("announce_test")}
          </button>`
        : nothing}
      ${enabledKey
        ? html`<label class="switch" title=${this._t(`field_${enabledKey}`)}>
            <input
              type="checkbox"
              .checked=${!!draft[enabledKey]}
              aria-label=${this._t(`field_${enabledKey}`)}
              @change=${(ev) => change({ [enabledKey]: ev.target.checked })}
            />
            <span class="slider"></span>
          </label>`
        : nothing}
    </div>`;
    return html`
      <p class="muted intro">${this._t("announcements_help")}</p>
      <div class="announce">
        <div class="stack">
          <div class="card ${draft.notify_enabled ? "" : "disabled"}">
            ${head("announce_notify", "notify_enabled", "notify")}
            <p class="muted">${this._t("announce_notify_help")}</p>
            ${colors("notify_colors")}
            ${form([
              {
                name: "notify_targets",
                selector: { select: { multiple: true, custom_value: true, options: notify } },
              },
            ])}
          </div>
          <div class="card ${draft.summary_enabled ? "" : "disabled"}">
            ${head("announce_summary", "summary_enabled", "summary")}
            <p class="muted">
              ${this._t("announce_summary_help", { time: this._snapshot.offpeak_start || "22:00" })}
            </p>
            ${colors("summary_colors")}
          </div>
          <div class="card">
            ${head("announce_car")}
            <p class="muted">${this._t("announce_car_help")}</p>
            ${form([
              {
                name: "car_reminder_pct",
                selector: { number: { min: 0, max: 100, step: 5, mode: "box", unit_of_measurement: "%" } },
              },
            ])}
          </div>
        </div>
        <div class="card ${draft.voice_enabled ? "" : "disabled"}">
          ${head("announce_voice", "voice_enabled", "voice")}
          <p class="muted">${this._t("announce_voice_help")}</p>
          ${colors("voice_colors")}
          ${form([
            {
              type: "grid",
              name: "",
              flatten: true,
              column_min_width: "220px",
              schema: [
                { name: "voice_time", selector: { time: { no_second: true } } },
                {
                  name: "voice_volume",
                  selector: { number: { min: 0, max: 100, step: 5, mode: "slider", unit_of_measurement: "%" } },
                },
              ],
            },
            { name: "tts_entity", selector: { entity: { domain: "tts" } } },
            { name: "media_players", selector: { entity: { domain: "media_player", multiple: true } } },
            { name: "voice_only_home", selector: { boolean: {} } },
          ])}
        </div>
      </div>
      ${this._announceError
        ? html`<div class="banner error">${this._t("error", { message: this._announceError })}</div>`
        : nothing}
      <div class="actions">
        ${this._announceNote ? html`<span class="muted">${this._t(this._announceNote)}</span>` : nothing}
        <button
          ?disabled=${!this._announceDraft}
          @click=${() => {
            this._announceDraft = null;
            this._announceError = null;
          }}
        >
          ${this._t("cancel")}
        </button>
        <button class="primary" ?disabled=${!this._announceDraft} @click=${this._saveAnnouncements}>
          ${this._t("save")}
        </button>
      </div>
    `;
  }

  async _saveAnnouncements() {
    this._announceError = null;
    const announcements = { ...this._announceDraft };
    for (const key of ["tts_entity", "car_reminder_pct", "voice_volume"]) {
      if (announcements[key] === "" || announcements[key] === undefined) announcements[key] = null;
    }
    try {
      await this.hass.callWS({ type: "tempo_planner/announcements/save", announcements });
      this._announceDraft = null;
      this._announceNote = "saved";
    } catch (err) {
      this._announceError = err.message || String(err);
    }
  }

  async _testAnnouncement(channel) {
    this._announceError = null;
    try {
      await this.hass.callWS({ type: "tempo_planner/announcements/test", channel });
      this._announceNote = "announce_sent";
    } catch (err) {
      this._announceError = err.message || String(err);
    }
  }

  async _move(order, index, step) {
    const moved = [...order];
    [moved[index], moved[index + step]] = [moved[index + step], moved[index]];
    try {
      for (const [priority, appliance] of moved.entries()) {
        if (appliance.priority === priority) continue;
        const { status, ...rest } = appliance;
        await this.hass.callWS({
          type: "tempo_planner/appliances/save",
          appliance: { ...rest, priority },
        });
      }
    } catch (err) {
      this._error = err.message || String(err);
    }
  }

  async _delete(appliance) {
    if (!window.confirm(this._t("confirm_delete", { name: appliance.name }))) return;
    try {
      await this.hass.callWS({
        type: "tempo_planner/appliances/delete",
        appliance_id: appliance.id,
      });
    } catch (err) {
      this._error = err.message || String(err);
    }
  }

  static styles = css`
    :host {
      display: block;
      min-height: 100%;
      background: var(--primary-background-color);
      color: var(--primary-text-color);
      font-family: var(--ha-font-family-body, Roboto, sans-serif);
    }
    .toolbar {
      display: flex;
      align-items: center;
      height: var(--header-height, 56px);
      padding: 0 12px;
      background: var(--app-header-background-color, var(--primary-color));
      color: var(--app-header-text-color, var(--text-primary-color));
      border-bottom: var(--app-header-border-bottom, none);
      box-sizing: border-box;
    }
    .to-card {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      margin-left: auto;
      min-height: 40px;
      padding: 0 12px;
      border: 1px solid currentColor;
      border-radius: 20px;
      background: none;
      color: inherit;
      font: inherit;
      font-size: 14px;
      white-space: nowrap;
      cursor: pointer;
    }
    .draws {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      margin: 4px 12px 0 0;
      font-size: 13px;
      color: var(--secondary-text-color);
      --mdc-icon-size: 16px;
    }
    .draws ha-icon {
      flex: none;
    }
    .draws.on,
    .draws.backup {
      color: var(--primary-text-color);
      font-weight: 500;
    }
    .draws.on ha-icon {
      color: var(--warning-color, #ffa600);
    }
    .draws.backup ha-icon {
      color: var(--error-color, #db4437);
    }
    .learnt-card h2 ha-icon {
      vertical-align: -3px;
      color: var(--secondary-text-color);
    }
    .title {
      margin-left: 12px;
      font-size: 20px;
      font-weight: 400;
    }
    .tabs {
      display: flex;
      gap: 4px;
      padding: 0 16px;
      /* The tabs don't fit a phone: they scroll, not the page. */
      overflow-x: auto;
      scrollbar-width: none;
      background: var(--app-header-background-color, var(--primary-color));
    }
    .tab {
      background: none;
      border: none;
      border-bottom: 2px solid transparent;
      border-radius: 0;
      color: var(--app-header-text-color, var(--text-primary-color));
      opacity: 0.75;
      padding: 12px 16px;
      font: inherit;
      font-weight: 500;
      white-space: nowrap;
      cursor: pointer;
    }
    .tab.active {
      opacity: 1;
      border-bottom-color: currentColor;
    }
    .content {
      max-width: 1600px;
      margin: 0 auto;
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }
    /* The cards of a tab, side by side on a large screen. */
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 400px), 1fr));
      align-items: start;
      gap: 16px;
    }
    /* Cards of uneven heights, in columns: no gap under the short ones. */
    .masonry {
      column-width: 400px;
      column-gap: 16px;
    }
    .masonry > .card {
      break-inside: avoid;
      margin: 0 0 16px;
    }
    .grid .editor {
      grid-column: 1 / -1;
    }
    .card {
      background: var(--card-background-color, var(--ha-card-background));
      border-radius: var(--ha-card-border-radius, 12px);
      border: 1px solid var(--divider-color);
      box-shadow: var(--ha-card-box-shadow, none);
      padding: 16px;
    }
    .order {
      list-style: none;
      margin: 0;
      padding: 0;
      counter-reset: order;
    }
    .order li {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 8px 0;
      counter-increment: order;
    }
    .order li::before {
      content: counter(order);
      width: 24px;
      color: var(--secondary-text-color);
      font-weight: 500;
    }
    .order li + li {
      border-top: 1px solid var(--divider-color);
    }
    button.icon {
      padding: 4px 10px;
      font-size: 12px;
    }
    .power {
      display: flex;
      align-items: baseline;
      gap: 12px;
      flex-wrap: wrap;
    }
    .power .value {
      font-size: 32px;
      font-weight: 400;
    }
    .level {
      padding: 2px 10px;
      border-radius: 12px;
      font-size: 13px;
      font-weight: 500;
      background: var(--success-color, #43a047);
      color: #fff;
    }
    .level.soft,
    .fill.soft {
      background: var(--warning-color, #ffa600);
    }
    .level.hard,
    .fill.hard {
      background: var(--error-color, #db4437);
    }
    .gauge {
      position: relative;
      height: 12px;
      margin: 12px 0 8px;
      border-radius: 6px;
      background: var(--divider-color);
      overflow: hidden;
    }
    .fill {
      height: 100%;
      background: var(--success-color, #43a047);
      transition: width 0.3s;
    }
    .mark {
      position: absolute;
      top: 0;
      bottom: 0;
      width: 2px;
      background: var(--primary-text-color);
      opacity: 0.6;
    }
    .mark.hard {
      opacity: 1;
    }
    .chart-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }
    .chart-head h2 {
      margin: 0;
    }
    .range {
      display: flex;
      gap: 4px;
    }
    .range button {
      padding: 4px 12px;
    }
    .range button.active {
      background: var(--primary-color);
      border-color: var(--primary-color);
      color: var(--text-primary-color, #fff);
    }
    .chart-box {
      position: relative;
      margin-top: 12px;
    }
    .chart-box svg {
      display: block;
      touch-action: pan-y;
    }
    .gridline {
      stroke: var(--divider-color);
      stroke-width: 1;
    }
    .tick {
      fill: var(--secondary-text-color);
      font-size: 11px;
    }
    .stack {
      stroke: var(--card-background-color, var(--ha-card-background, #fff));
      stroke-width: 1;
    }
    .grid-line {
      fill: none;
      stroke: var(--primary-text-color);
      stroke-width: 2;
      stroke-linejoin: round;
    }
    /* The Energy dashboard's devices: dashed lines in their own colour. */
    .device-line {
      fill: none;
      stroke-width: 1.5;
      stroke-dasharray: 5 3;
      stroke-linejoin: round;
    }
    .legend.devices {
      align-items: center;
    }
    .devices-title {
      width: 100%;
      font-weight: 500;
    }
    .device {
      display: inline-flex;
      align-items: center;
    }
    .device.off {
      opacity: 0.45;
    }
    .device-toggle,
    .device-add {
      display: inline-flex;
      align-items: center;
      padding: 2px;
      border: none;
      background: none;
      color: inherit;
      font: inherit;
      cursor: pointer;
    }
    .device-add {
      --mdc-icon-size: 18px;
      color: var(--primary-color);
    }
    .key.device {
      height: 0;
      border-top: 2px dashed;
      background: none;
    }
    /* The limits in neutral ink and dashes, apart from the series' colours. */
    .house-line {
      fill: none;
      stroke: var(--secondary-text-color);
      stroke-width: 1.5;
      stroke-linejoin: round;
    }
    .soft-line {
      fill: none;
      stroke: var(--secondary-text-color);
      stroke-width: 2;
      stroke-dasharray: 6 4;
    }
    .limit-label {
      fill: var(--secondary-text-color);
      font-size: 11px;
      paint-order: stroke;
      stroke: var(--card-background-color, #fff);
      stroke-width: 3px;
    }
    .hard-line {
      stroke: var(--error-color, #db4437);
      stroke-width: 2;
      stroke-dasharray: 2 4;
    }
    .cursor {
      stroke: var(--secondary-text-color);
      stroke-width: 1;
    }
    .dot {
      fill: var(--primary-text-color);
      stroke: var(--card-background-color, #fff);
      stroke-width: 2;
    }
    .tooltip {
      position: absolute;
      top: 8px;
      z-index: 1;
      padding: 8px 10px;
      border-radius: 8px;
      background: var(--card-background-color, #fff);
      border: 1px solid var(--divider-color);
      box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
      font-size: 13px;
      line-height: 1.6;
      pointer-events: none;
      white-space: nowrap;
    }
    .tip-time {
      font-weight: 500;
    }
    .legend {
      display: flex;
      flex-wrap: wrap;
      gap: 4px 16px;
      margin-top: 8px;
      font-size: 13px;
      color: var(--secondary-text-color);
    }
    .key {
      display: inline-block;
      width: 12px;
      height: 12px;
      margin-right: 6px;
      border-radius: 3px;
      vertical-align: -1px;
    }
    .key.grid {
      height: 2px;
      vertical-align: 3px;
      background: var(--primary-text-color);
    }
    .key.house {
      height: 2px;
      vertical-align: 3px;
      background: var(--secondary-text-color);
    }
    .key.soft,
    .key.hard {
      height: 0;
      vertical-align: 3px;
      border-top: 2px dashed var(--secondary-text-color);
      border-radius: 0;
    }
    .key.hard {
      border-top: 2px dotted var(--error-color, #db4437);
    }
    .toggles {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }
    .bar-seg {
      stroke: var(--card-background-color, var(--ha-card-background, #fff));
      stroke-width: 1;
    }
    .bar-hover {
      fill: var(--secondary-text-color);
      opacity: 0.08;
    }
    table.prices,
    table.totals {
      width: 100%;
      border-collapse: collapse;
      font-variant-numeric: tabular-nums;
    }
    table.prices th,
    table.prices td,
    table.totals th,
    table.totals td {
      padding: 6px 8px;
      text-align: right;
      vertical-align: top;
    }
    table.prices th:first-child,
    table.totals th:first-child {
      text-align: left;
    }
    table.prices thead th,
    table.totals thead th {
      font-size: 13px;
      font-weight: 500;
      color: var(--secondary-text-color);
    }
    table.prices tbody tr + tr,
    table.totals tbody tr + tr,
    table.totals tr.total {
      border-top: 1px solid var(--divider-color);
    }
    table.totals tr.total {
      font-weight: 500;
    }
    table.totals td .muted,
    table.totals td .gain,
    table.totals td .loss,
    table.totals th .muted {
      font-size: 13px;
      font-weight: 400;
    }
    table.prices td,
    table.totals td {
      white-space: nowrap;
    }
    table.prices td.now {
      font-weight: 600;
      box-shadow: inset 0 0 0 2px var(--primary-color);
      border-radius: 6px;
    }
    .energy-nav {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px 16px;
      padding: 8px 16px;
    }
    .stepper {
      display: flex;
      align-items: center;
      gap: 4px;
    }
    .period-name {
      min-width: 12em;
      text-align: center;
      font-weight: 500;
    }
    .period-name::first-letter {
      text-transform: uppercase;
    }
    .energy-body {
      display: flex;
      flex-direction: column;
      gap: 16px;
    }
    .icon-button {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 4px;
      border-radius: 50%;
    }
    .stale {
      opacity: 0.5;
      transition: opacity 0.2s;
    }
    svg.drill {
      cursor: pointer;
    }
    ul.learnt {
      margin: 4px 0 8px;
      padding-left: 20px;
    }
    ul.learnt li {
      margin: 2px 0;
    }
    .card.dishwasher {
      margin-top: 16px;
    }
    .card.dishwasher h2 ha-icon {
      vertical-align: -3px;
      color: var(--secondary-text-color);
    }
    .reliability-colors {
      display: flex;
      flex-wrap: wrap;
      gap: 4px 12px;
      align-items: center;
    }
    .reliability-misses {
      font-size: 14px;
      margin: 4px 0 0;
    }
    .reliability-misses summary {
      cursor: pointer;
      color: var(--secondary-text-color);
    }
    .reliability-misses ul {
      list-style: none;
      margin: 4px 0 0;
      padding: 0;
    }
    .reliability-misses li {
      display: flex;
      gap: 6px;
      align-items: center;
      padding: 2px 0;
    }
    .reliability-misses li > span:first-child {
      min-width: 6em;
    }
    .home-row {
      display: flex;
      gap: 12px;
      align-items: flex-start;
      padding: 8px 0;
    }
    .home-row + .home-row {
      border-top: 1px solid var(--divider-color);
    }
    .home-row ha-icon {
      color: var(--secondary-text-color);
      margin-top: 4px;
    }
    .gauge.small {
      height: 6px;
      margin: 4px 0;
    }
    .days-left {
      display: flex;
      gap: 16px;
      margin-top: 6px;
    }
    .warn {
      color: var(--warning-color, #ffa600);
    }
    .split {
      display: flex;
      height: 10px;
      margin: 12px 0 8px;
      border-radius: 5px;
      overflow: hidden;
      background: var(--divider-color);
    }
    .split span {
      transition: width 0.45s ease-in-out;
    }
    .split span + span {
      border-left: 2px solid var(--card-background-color, #fff);
    }
    .today-row {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      padding: 4px 0;
      font-variant-numeric: tabular-nums;
    }
    .usage-body {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 16px 32px;
      margin: 8px 0 16px;
    }
    .ring {
      position: relative;
      flex: 1 1 280px;
      min-width: 0;
      max-width: 380px;
      aspect-ratio: 1;
      margin: 0 auto;
    }
    .ring svg {
      display: block;
      width: 100%;
      height: 100%;
    }
    .ring path {
      stroke: var(--card-background-color, #fff);
      stroke-width: 0.6;
    }
    .ring g {
      transition: opacity 0.15s;
    }
    .ring g.opens {
      cursor: pointer;
    }
    .ring g.dim {
      opacity: 0.3;
    }
    .ring-middle {
      position: absolute;
      inset: 30%;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      padding: 0;
      border: none;
      border-radius: 50%;
      background: none;
      color: inherit;
      font: inherit;
      text-align: center;
      line-height: 1.3;
    }
    button.ring-middle {
      cursor: pointer;
    }
    .ring-middle b {
      font-size: 22px;
      font-weight: 500;
      white-space: nowrap;
    }
    .ring-middle .muted,
    .ring-middle .back {
      font-size: 13px;
    }
    .ring-middle ha-icon {
      --mdc-icon-size: 14px;
    }
    .usage-detail {
      flex: 1 1 320px;
      min-width: 0;
      font-variant-numeric: tabular-nums;
    }
    .usage-detail h3 {
      margin: 0 0 12px;
      font-size: 16px;
      font-weight: 500;
    }
    .usage-detail h3 .muted {
      font-weight: 400;
    }
    .usage-detail p {
      margin: 8px 0 0;
    }
    /* Room kept for what a pointed slice adds, so that the detail stays put. */
    .usage-more {
      display: flow-root;
      min-height: calc(2 * 1.5em + 8px);
    }
    .usage-hours {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 6px;
    }
    .usage-hours span + span {
      text-align: right;
    }
    .usage-hours b {
      font-size: 22px;
      font-weight: 500;
    }
    .usage-bar {
      display: flex;
      gap: 1px;
      height: 20px;
      border-radius: 4px;
      overflow: hidden;
    }
    .usage-bar span {
      flex: 0 1 0;
      transition: flex-grow 0.45s ease-in-out;
    }
    .usage-bar i {
      flex: none;
      width: 3px;
    }
    .usage-detail table {
      width: 100%;
      margin-top: 12px;
      border-collapse: collapse;
    }
    .usage-detail th,
    .usage-detail td {
      padding: 7px 0 7px 8px;
      border-top: 1px solid var(--divider-color);
      font-weight: 400;
      text-align: right;
      vertical-align: baseline;
      white-space: nowrap;
    }
    .usage-detail thead th {
      border-top: none;
      color: var(--secondary-text-color);
    }
    .usage-detail th:first-child {
      padding-left: 0;
      text-align: left;
    }
    .usage-detail td .muted {
      display: inline-block;
      width: 3.2em;
    }
    .usage-rows {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(min(100%, 260px), 1fr));
      gap: 0 16px;
      border-top: 1px solid var(--divider-color);
      padding-top: 8px;
      font-variant-numeric: tabular-nums;
    }
    .usage-row {
      display: flex;
      align-items: center;
      min-width: 0;
      border-radius: 8px;
    }
    .usage-row.active {
      background: var(--secondary-background-color);
    }
    .usage-name {
      flex: 1;
      min-width: 0;
      min-height: 40px;
      box-sizing: border-box;
      display: flex;
      align-items: center;
      gap: 4px 8px;
      padding: 4px 8px;
      border: none;
      border-radius: 8px;
      background: none;
      color: inherit;
      font: inherit;
      text-align: left;
    }
    button.usage-name {
      cursor: pointer;
    }
    .usage-name .key {
      flex: none;
      margin: 0;
    }
    .usage-label {
      flex: 1;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    button.usage-name .usage-label {
      text-decoration: underline dotted;
      text-underline-offset: 3px;
    }
    .usage-name .usage-bar {
      flex: none;
      width: 64px;
      height: 12px;
    }
    .usage-value {
      font-weight: 500;
      white-space: nowrap;
    }
    .usage-row.off .usage-name {
      opacity: 0.5;
    }
    .usage-eye {
      flex: none;
      width: 40px;
      height: 40px;
      padding: 0;
      border: none;
      background: none;
      color: var(--secondary-text-color);
      cursor: pointer;
    }
    .usage-eye ha-icon {
      --mdc-icon-size: 18px;
    }
    .devices-used {
      margin-top: 12px;
      border-top: 1px solid var(--divider-color);
      padding-top: 8px;
    }
    .card > .devices-used:first-child {
      margin-top: 0;
      border-top: none;
      padding-top: 0;
    }
    button.link {
      padding: 4px 0;
      border: none;
      background: none;
      color: var(--primary-color);
      font: inherit;
      cursor: pointer;
    }
    .devices-used h3 {
      margin: 4px 0 2px;
      font-size: 15px;
      font-weight: 500;
    }
    .devices-used .share {
      margin: 0 0 8px;
    }
    .today-stepper {
      margin: 4px 0 8px;
    }
    .today-energy .day-mode {
      margin-top: 8px;
    }
    .nav-extra {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }
    .today-stepper .period-name {
      min-width: 10em;
    }
    .today-energy.loading > :not(.chart-head):not(.today-stepper):not(.day-mode) {
      opacity: 0.5;
    }
    .device-row {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 72px auto;
      align-items: center;
      gap: 12px;
      padding: 3px 0;
      font-variant-numeric: tabular-nums;
    }
    .device-row.part {
      padding-left: 16px;
      color: var(--secondary-text-color);
      font-size: 13px;
    }
    .device-name {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .device-bar {
      height: 6px;
      border-radius: 3px;
      background: var(--divider-color);
      overflow: hidden;
    }
    .device-bar span {
      display: block;
      height: 100%;
      background: var(--primary-color);
      transition: width 0.45s ease-in-out;
    }
    .usage-head {
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      justify-content: space-between;
      gap: 0 16px;
      margin: 0 0 12px;
    }
    .usage-head h2 {
      margin: 0;
    }
    .usage-head .usage-back {
      margin-left: auto;
    }
    .device-value {
      text-align: right;
      white-space: nowrap;
    }
    h3.billed-title {
      margin: 16px 0 4px;
      font-size: 15px;
      font-weight: 500;
    }
    .today-row.total {
      border-top: 1px solid var(--divider-color);
      margin-top: 4px;
      padding-top: 8px;
    }
    .hatch-back {
      fill: var(--secondary-text-color);
      fill-opacity: 0.12;
    }
    .hatch-line {
      stroke: var(--secondary-text-color);
      stroke-width: 2;
    }
    .gain {
      color: var(--success-color, #43a047);
    }
    .loss {
      color: var(--error-color, #db4437);
    }
    table.totals th.section {
      padding-top: 16px;
      font-size: 13px;
      font-weight: 500;
      color: var(--secondary-text-color);
    }
    table.totals tbody.savings tr.sum {
      border-top: 1px solid var(--divider-color);
      font-weight: 500;
    }
    table.totals tbody.savings th {
      font-weight: 400;
    }
    .subtitle {
      margin-top: -8px;
    }
    .note {
      margin: 0;
      font-size: 13px;
    }
    .key.taker {
      background: repeating-linear-gradient(
        45deg,
        var(--stripe) 0 2px,
        var(--disabled-color, #bdbdbd) 2px 5px
      );
    }
    table.totals tbody.takers th {
      font-weight: 400;
      font-size: 14px;
      color: var(--secondary-text-color);
    }
    .key.offpeak {
      background: var(--secondary-text-color);
      opacity: 0.25;
    }
    .offpeak-band {
      fill: var(--secondary-text-color);
      opacity: 0.1;
    }
    .period-label {
      fill: var(--secondary-text-color);
      font-size: 11px;
      font-weight: 500;
    }
    .tooltip .chip {
      font-size: 11px;
      padding: 0 8px;
      margin: 0 2px;
    }
    .key.avoided {
      background: repeating-linear-gradient(
        45deg,
        var(--secondary-text-color) 0 2px,
        transparent 2px 5px
      );
    }
    .timeline {
      margin-top: 12px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .timeline .row {
      display: grid;
      grid-template-columns: minmax(80px, 160px) 1fr;
      align-items: center;
      gap: 8px;
      font-size: 13px;
    }
    .row-name {
      color: var(--secondary-text-color);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .track {
      position: relative;
      height: 12px;
      border-radius: 6px;
      background: var(--divider-color);
    }
    .bar {
      position: absolute;
      top: 0;
      bottom: 0;
      border-radius: 6px;
      background: var(--c);
    }
    .bar.power {
      background: repeating-linear-gradient(45deg, var(--c) 0 3px, transparent 3px 6px);
      border: 1px solid var(--c);
      box-sizing: border-box;
    }
    .editor h3,
    .card > h3 {
      margin: 24px 0 0;
      font-size: 16px;
      font-weight: 500;
    }
    .card h2 {
      margin: 0 0 12px;
      font-size: 18px;
      font-weight: 500;
    }
    .days {
      display: flex;
      flex-wrap: wrap;
      gap: 12px 32px;
    }
    .label {
      color: var(--secondary-text-color);
      font-size: 14px;
      margin-bottom: 6px;
    }
    .period {
      display: flex;
      align-items: center;
      gap: 8px;
      margin-top: 16px;
      color: var(--secondary-text-color);
    }
    .calendar {
      margin-top: 16px;
      padding-top: 12px;
      border-top: 1px solid var(--divider-color);
    }
    .cal-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 8px;
    }
    .cal-grid {
      display: grid;
      grid-template-columns: repeat(7, minmax(0, 1fr));
      gap: 4px;
      max-width: 300px;
      margin: 0 auto;
    }
    .cal-weekday {
      text-align: center;
      font-size: 12px;
      color: var(--secondary-text-color);
      text-transform: uppercase;
    }
    .cal-day {
      height: 28px;
      display: flex;
      align-items: center;
      justify-content: center;
      border-radius: 6px;
      border: 1px solid transparent;
      font: inherit;
      font-size: 12px;
      padding: 0;
      color: var(--secondary-text-color);
      background: none;
    }
    button.cal-day {
      cursor: pointer;
    }
    button.cal-day:hover {
      filter: brightness(1.1);
      outline: 2px solid var(--primary-color);
      outline-offset: 1px;
    }
    .cal-day.blue {
      background: #1e88e5;
      color: #fff;
    }
    .cal-day.white {
      background: #fff;
      color: #212121;
      border-color: var(--divider-color);
    }
    .cal-day.red {
      background: #e53935;
      color: #fff;
    }
    .cal-day.none {
      opacity: 0.6;
    }
    .cal-day.unknown {
      border-color: var(--divider-color);
    }
    .cal-day.probable {
      background: none;
      border: 2px dashed;
      color: var(--primary-text-color);
    }
    .cal-day.probable.blue {
      border-color: #1e88e5;
    }
    .cal-day.probable.white {
      border-color: var(--primary-text-color);
    }
    .cal-day.probable.red {
      border-color: #e53935;
    }
    .cal-day.today {
      box-shadow:
        0 0 0 2px var(--card-background-color, #fff),
        0 0 0 4px var(--primary-text-color);
      font-weight: 700;
    }
    .cal-counts {
      display: flex;
      justify-content: center;
      gap: 16px;
      margin-top: 10px;
      font-size: 13px;
      color: var(--secondary-text-color);
    }
    .cal-counts span {
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }
    .cal-counts .cal-day {
      width: 12px;
      height: 12px;
      border-radius: 3px;
    }
    .chip {
      display: inline-block;
      padding: 2px 10px;
      border-radius: 12px;
      font-size: 13px;
      font-weight: 500;
      border: 1px solid transparent;
      margin-right: 4px;
    }
    .chip.blue {
      background: #1e88e5;
      color: #fff;
    }
    .chip.white {
      background: #fff;
      color: #212121;
      border-color: var(--divider-color);
    }
    .chip.red {
      background: #e53935;
      color: #fff;
    }
    .chip.unknown {
      background: var(--disabled-color, #bdbdbd);
      color: var(--primary-text-color);
    }
    .chip.probable {
      background: none;
      border: 2px dashed;
      color: var(--primary-text-color);
    }
    .chip.probable.blue {
      border-color: #1e88e5;
    }
    .chip.probable.white {
      border-color: var(--primary-text-color);
    }
    .chip.probable.red {
      border-color: #e53935;
    }
    .list {
      list-style: none;
      margin: 0;
      padding: 0;
    }
    .list li {
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 8px 0;
    }
    .list li + li {
      border-top: 1px solid var(--divider-color);
    }
    .row {
      display: flex;
      align-items: flex-start;
      gap: 12px;
    }
    .grow {
      flex: 1;
      min-width: 0;
    }
    .name {
      font-weight: 500;
      overflow-wrap: anywhere;
    }
    .muted {
      color: var(--secondary-text-color);
      font-size: 14px;
      margin: 4px 0 0;
    }
    .badge.quiet {
      background: var(--secondary-text-color, #727272);
    }
    .badge {
      display: inline-block;
      margin-left: 8px;
      padding: 1px 8px;
      border-radius: 10px;
      background: var(--error-color, #db4437);
      color: #fff;
      font-size: 12px;
      font-weight: 500;
    }
    .entity {
      font-family: var(--ha-font-family-code, monospace);
      font-size: 13px;
      overflow-wrap: anywhere;
    }
    .entity.picked {
      margin: 4px 0 16px;
    }
    /* A settings card's help, apart from its first field's label. */
    .muted.card-help {
      margin-bottom: 16px;
    }
    /* Two forms in a row, no entity picked yet between them. */
    .editor ha-form + ha-form {
      display: block;
      margin-top: 16px;
    }
    .appliance.disabled .grow {
      opacity: 0.6;
    }
    .intro {
      margin: 0;
    }
    /* The short cards stacked beside the tall one. */
    .announce {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 400px), 1fr));
      align-items: start;
      gap: 16px;
    }
    .announce .stack {
      display: grid;
      grid-template-columns: minmax(0, 1fr);
      gap: 16px;
    }
    .announce .card {
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .announce .card p {
      margin: 0;
    }
    .announce .card.disabled > :not(.section-head),
    .card.dishwasher.disabled > :not(.section-head) {
      opacity: 0.55;
    }
    .color-toggles {
      display: flex;
      gap: 8px;
    }
    .color-toggles .chip {
      font: inherit;
      font-size: 14px;
      padding: 4px 14px;
      cursor: pointer;
      margin: 0;
    }
    .color-toggles .chip.off {
      background: transparent;
      color: var(--secondary-text-color);
      border-color: var(--divider-color);
    }
    .section-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .section-head h2,
    .section-head h3 {
      margin: 0;
      flex: 1;
    }
    .actions {
      display: flex;
      justify-content: flex-end;
      gap: 8px;
      margin-top: 12px;
    }
    button {
      font: inherit;
      font-weight: 500;
      padding: 8px 14px;
      border-radius: 18px;
      border: 1px solid var(--divider-color);
      background: none;
      color: var(--primary-color);
      cursor: pointer;
    }
    button:disabled {
      opacity: 0.5;
      cursor: default;
    }
    button.primary {
      background: var(--primary-color);
      border-color: var(--primary-color);
      color: var(--text-primary-color, #fff);
    }
    button.danger {
      color: var(--error-color, #db4437);
    }
    button.add {
      align-self: flex-start;
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }
    .banner {
      padding: 12px 16px;
      border-radius: 8px;
    }
    .banner.error {
      background: rgba(219, 68, 55, 0.12);
      color: var(--error-color, #db4437);
    }
    .banner.info {
      background: rgba(3, 169, 244, 0.12);
      color: var(--primary-text-color);
    }
    .banner.suggestion {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }
    .suggestion-actions {
      display: flex;
      gap: 8px;
    }
    .settings-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }
    .settings-head button,
    .template {
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }
    .wizard {
      display: flex;
      flex-direction: column;
      gap: 16px;
      max-width: 720px;
      margin: 0 auto;
    }
    .wizard-head {
      display: flex;
      align-items: baseline;
      gap: 12px;
      flex-wrap: wrap;
    }
    .wizard-head h1 {
      margin: 0;
      font-size: 1.4em;
      flex: 1;
    }
    .wizard-steps {
      display: flex;
      gap: 6px;
      list-style: none;
      margin: 0;
      padding: 0;
    }
    .wizard-steps li {
      flex: 1;
      display: flex;
      justify-content: center;
      padding: 6px 0;
      border-bottom: 3px solid var(--divider-color);
      color: var(--secondary-text-color);
    }
    .wizard-steps li.done {
      border-color: var(--primary-color);
    }
    .wizard-steps li.active {
      border-color: var(--primary-color);
      color: var(--primary-color);
    }
    .wizard-list {
      list-style: none;
      padding: 0;
      margin: 8px 0;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .wizard-list li {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .wizard-nav .spacer {
      flex: 1;
    }
    .templates {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
      gap: 8px;
      margin: 8px 0;
    }
    .template {
      text-align: start;
      padding: 12px;
    }
    .template > span {
      display: flex;
      flex-direction: column;
      gap: 2px;
    }
    .wizard .editor {
      box-shadow: none;
      border: 1px solid var(--divider-color);
    }
    .wizard-summary {
      border-collapse: collapse;
      width: 100%;
    }
    .wizard-summary th,
    .wizard-summary td {
      text-align: start;
      padding: 6px 8px;
      border-bottom: 1px solid var(--divider-color);
    }
    .wizard-summary th {
      font-weight: 500;
    }
    .banner.warning {
      background: rgba(255, 166, 0, 0.14);
      color: var(--warning-color, #ffa600);
    }
    .loading {
      color: var(--secondary-text-color);
      padding: 16px;
      text-align: center;
    }
    .switch {
      position: relative;
      display: inline-block;
      width: 40px;
      height: 22px;
      flex: none;
    }
    .switch input {
      opacity: 0;
      width: 0;
      height: 0;
    }
    .slider {
      position: absolute;
      inset: 0;
      border-radius: 11px;
      background: var(--disabled-color, #bdbdbd);
      cursor: pointer;
      transition: background 0.2s;
    }
    .slider::before {
      content: "";
      position: absolute;
      width: 18px;
      height: 18px;
      left: 2px;
      top: 2px;
      border-radius: 50%;
      background: #fff;
      transition: transform 0.2s;
    }
    .switch input:checked + .slider {
      background: var(--primary-color);
    }
    .switch input:checked + .slider::before {
      transform: translateX(18px);
    }
    .switch input:focus-visible + .slider {
      outline: 2px solid var(--primary-color);
      outline-offset: 2px;
    }
    @media (max-width: 600px) {
      .content {
        padding: 12px;
      }
      .days {
        gap: 20px;
      }
      .tabs {
        padding: 0 4px;
      }
      .tab {
        padding: 12px 10px;
      }
      table.prices th,
      table.prices td,
      table.totals th,
      table.totals td {
        padding: 6px 4px;
        font-size: 14px;
      }
    }
    @media (prefers-reduced-motion: reduce) {
      * {
        transition: none !important;
      }
    }
  `;
}

customElements.define("tempo-planner-panel", TempoPlannerPanel);
