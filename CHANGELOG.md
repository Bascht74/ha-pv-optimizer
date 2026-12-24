# Changelog

Alle nennenswerten Änderungen an `PV-Ladesteuerung.yaml`. Das Format folgt
[Keep a Changelog](https://keepachangelog.com/de/1.1.0/), die Versionsnummern dem Schema
`V<MAJOR>.<MINOR>.<PATCH>` aus `CLAUDE.md` (PATCH: kein Verhaltenswechsel, MINOR: neue Funktion
oder gewollte Verhaltensänderung, MAJOR: bestehende Instanzen brauchen Handarbeit). Jede Version
wird mit dem Merge nach `main` sofort produktiv; das Datum ist der Tag des Merges, der zugleich
das GitHub-Release erzeugt. Der Versionsstempel steht in `blueprint.name` und `bp_version`, jede
Logbuch-Meldung trägt ihn.

## [Unreleased]

## [V7.6.0] - 2026-12-13

### Added
- New input "highest discharge floor" (default 90 %). The discharge planning never sets the floor
  above it, even when the target or the emergency reserve asks for more. A reserve larger than the
  battery used to hold it near full for weeks; now a full battery falls back to this value as soon
  as the house draws power. 100 % turns the limit off.

## [V7.5.1] - 2026-10-17

### Fixed
- The day's highest state of charge is stored rounded down to 0.1 %. A shadow BMS reports a dozen
  decimals, and Home Assistant does not round an `input_number` to its step, so the helper showed
  the raw sensor value. Rounded down, the comparison with the whole-percent target at sunset comes
  out the same as with the raw value, and every log text shows the value rounded down. The hold
  below the day's maximum and the loss candidate at sunset read the stored value: the hold starts
  at a state of charge less than 0.1 point lower, the candidate grows by less than 0.1 % of the
  capacity.

## [V7.5.0] - 2026-10-17

### Added
- The one-shot hot-water charge can be a switch as well as a button. A switch is turned on at the
  start and, if it still reports on when the run time ends, off again. The watchdog switches it
  off too, but only when it finds the target still at the boost value and has reset it. Some
  integrations offer the one-shot charge only as a switch, and one left on keeps heating past the
  run time.

### Changed
- The heat pump's hysteresis entity is optional. Without it the boost changes only the target
  temperature and the pump keeps its own hysteresis; the boost hysteresis still sets the tank
  temperature below which a boost starts. Some integrations expose the hysteresis read-only.

### Fixed
- The boost start no longer resends a command the heat-pump integration rejects on every run. It
  started its timers after the commands, so each run that still met the start conditions resent them
  and ended before the battery cascade. Timers and log line now come first: it tries again once the
  run time has ended, and the logbook names the boost as the reason the charge current is held.
- After the run time ends early because the heat pump takes no surplus, the boost no longer starts
  again in the same run. Its start conditions saw the cancelled timer as idle and counted the wait
  from the earlier start, so a new boost went out, the end of the cancelled run time reset it at
  once, and its timers still held the charge current.
- Log messages gave the heat pump's hysteresis in °C; it is a temperature difference and now
  reads K.

## [V7.4.0] - 2026-10-17

### Added
- After a restart, reload or re-enable, the first run queues the timed runs Home Assistant skipped
  meanwhile: the first missed 23:58 maintenance (for its own day), today's sunset settlement and
  sunset check, and that Monday's archive of the recording. Home Assistant does not repeat a missed
  time or sun trigger, so a restart around sunset or midnight lost that run.

### Changed
- The discharge floor is no longer raised while the battery charges. It has no effect then, and
  around midday the plan drifts across a 5 % step and back as tomorrow's half hours move under the
  24-hour trust limit, so the floor flipped up and down within minutes. Lowering it while charging,
  and every write while the battery is idle or discharging, stay as they were.

## [V7.3.0] - 2026-10-16

### Changed
- When a full charge is due, the overnight discharge floor adds a buffer to the 100 % target and
  is rounded up to the next 5 % step instead of down. Rounded down and without a buffer, a day
  only slightly under the forecast left the battery short of full. The buffer starts at 5 points
  and grows by 5 points for each further day the battery stays short of full, up to 20.
- A due full charge now applies from the sunset before the due day instead of from midnight. The
  floor then holds the evening's discharge back already; switching at midnight left only what the
  battery had not yet discharged by then. The evening notices still judge the day that just ended.
- The discharge-floor log names the buffer, the attempt from the second one on, and the days
  without a full charge counted up to tomorrow; the recording adds the buffer, that day count,
  the due flag of the current day and its target, so each full-charge decision can be traced.
- The storage-loss candidate at sunset is parked only on days the charge current was actually
  throttled (charge-intervention time of at least 15 minutes; a sensor without a number parks
  every day). Export at maximum charge current is PV above the charging power, or the inverter
  overshooting into export while it balances battery power against the grid meter; no charge
  control could have stored it.

### Fixed
- Grid import while the discharge floor holds is settled at sunset itself, in its own run that also
  writes the decision line to the recording. The half-hourly sum counts towards the new night from
  sunset on, so settling half an hour later booked the first evening half hour to the previous
  night; a half-hourly run queued past sunset still counts towards the day.
- The logbook entry for a realised storage loss no longer says "yesterday" and "overnight", since
  the booking often happens the same evening; it names the state of charge against the discharge
  floor that triggered it.
- The discharge-floor log no longer names a 100 % target when a full charge is due but no surplus
  is forecast; the plan then uses the configured target.

## [V7.2.1] - 2026-10-10

### Changed
- The logbook names the start of an empty "100-%-Tage" list once, with the day it starts from
  and the number of days after which the discharge planning aims for full.
- The weekly archiving of the diagnostic recording logs whether the file was renamed, and when
  the rename fails, the command's return code and error text.

## [V7.2.0] - 2026-10-10

### Changed
- An empty "100-%-Tage" list now gets the day of its first midnight run as its start. An empty
  list counted as "full today", so an instance started at a time of year when the battery never
  reaches full would never reach the forced full charge after nine days.
- The blueprint itself now archives the diagnostic recording each Monday shortly after midnight,
  calling the template's `shell_command` with the ISO week just ended. The template no longer
  carries its own automation for it; remove that automation from existing packages, the
  `shell_command` stays.
- The helper template's optional dashboard block adds inverter efficiency today and overall,
  battery efficiency (under `template:`) and a smoothed PV power. The blueprint reads none of
  them.
- The helper template states that the allowlist for the diagnostic recording belongs in
  `configuration.yaml`: from a package's `homeassistant:` section Home Assistant takes only
  `customize` and silently ignores the rest.

## [V7.1.1] - 2026-10-06

### Fixed
- A car's remaining energy counts only when its charge point has both "Autos: offener Ladebedarf"
  and "Autos: angesteckt" assigned and the car is plugged in. Without the plugged-in sensor the
  blueprint cannot tell an unplugged car, whose remaining energy evcc reports from 0 %, from a
  waiting one, so a remaining energy without its partner no longer holds back the battery's surplus.

## [V7.1.0] - 2026-10-06

### Added
- "Autos: angesteckt" (section 9) takes one plugged-in sensor per charge point, in the order of
  "Autos: offener Ladebedarf". A car that is not plugged in no longer counts: evcc reports its
  remaining energy from 0 % up to the charge limit, so an unplugged car held back the whole surplus
  the battery would have charged from. Left empty, every remaining energy counts as before.
- The helper template moves the diagnostic recording aside every Monday shortly after midnight, as
  one file per ISO week, so a single file no longer grows without limit and a finished week can be
  fetched on its own. A site that already copied the template adds the `shell_command` and the
  automation at its end; without them the recording keeps growing in one file as before.

## [V7.0.0] - 2026-10-06

### Added
- "PV-Erzeugung heute" and "Hausverbrauch halbstündlich" take several sensors, one per inverter, for
  plants where inverters run in parallel on one battery. The blueprint sums them, so the trend
  correction compares the whole plant's production with a forecast that covers all of it, and the
  consumption profile learns the whole house load; every half-hourly meter is reset after its half
  hour. An instance with one sensor per field works unchanged.
- "Batteriekapazität gesamt (Ah)" (section 1) replaces "Kapazität EINES Packs (Ah)": the sum over
  all packs, which demand, Fall B and discharge planning compute with. Until now the blueprint
  multiplied the pack capacity by the number of assigned cell-temperature fields, which are gone; one
  total also covers packs of different sizes. The default 0 means "not entered": the startup check
  then stops the run and names the field, so an instance cannot silently plan with a fraction of its
  battery.
- "Entlade-Planung: Eigenverbrauch des Wechselrichters (W)" sets what the inverter draws from the
  battery itself during a grid outage, on top of the load at the backup output. The backup reserve
  counted a fixed 90 W for it, while the draw differs between models and adds up when several
  inverters run in parallel. The field defaults to 90 W, so an instance that leaves it alone behaves
  as before.

### Changed
- The battery counts as full for the day once the regulating state of charge reaches 99 % by day,
  instead of when a cell voltage reaches the balancing threshold. Peak shaving, the emergency branch,
  the sunset accounting and the 100-%-day list read this marker as before; the run that sets it logs
  it and clears the "battery not full" notice, which now names the day's highest charge against 99 %.
- The discharge planning still aims at 100 % after nine days without a full battery, now counted from
  that marker. A full day counts the moment the marker is set rather than when the list takes it at
  23:58, so the evening after a full charge no longer plans for 100 %. Log, notice and recording call
  it a full charge (`vollladung_faellig` replaces `zellausgleich_faellig`), since no balancing follows
  it any more.
- Fall B, the sunset and midnight runs and the emergency branch without state of charge always write
  the configured maximum charge current, and Prio 6 and peak shaving are capped by it alone.
- The priorities are renumbered without the two removed branches: Fall B is Prio 1, the timed top-up
  Prio 6, the emergency branch Prio 7. The input sections after section 7 move up by two, and the
  general ToU minimum moves to the charging-strategy section.
- With "Schatten-BMS: Ladezustand SOC (%)" assigned, the backup reserve takes the inverter's shutdown
  charge level as a level on the shadow scale instead of raising it by the gap between the two
  readings. A BMS that holds its reported charge level near empty until the cell voltage drops lets
  the inverter run down close to really empty in an outage, so the shift kept the night floor too
  high by the whole gap on days without a full charge. Instances without the field are unaffected.
- The diagnostic recording carries `batterie_kapazitaet_ah` in `konfiguration` instead of
  `pack_capacity_ah`, plus the new `wr_eigenverbrauch_w`; the cell temperatures, the charge rates,
  `notfall_ampere`, `temperatur_limit_ampere` and `target_p0` are no longer recorded.

### Removed
- Cell balancing (former Prio 1): the blueprint no longer throttles the charge current to the minimum
  when a cell reaches the threshold; the BMS reduces the current at the top on its own. With it go the
  cell-voltage trigger, the battery-voltage fallback for a failed BMS, the follow-up timer and the
  inputs for the highest cell voltage of each pack, the battery voltage, the balancing start voltage,
  its duration and the full-battery voltage. Home Assistant ignores their leftover values; the package
  template no longer creates the timer or the `top_balancing` mode.
- The charge-current limit by cell temperature (former Prio 0): the blueprint no longer derives a
  charge rate from the coldest and warmest cell, so protection at low and high cell temperatures is
  left to the BMS. With it go the six cell-temperature fields and the eight charge-rate fields, the
  cap, notice and log line for BMS sensors that are offline, its input "Max. Ladestrom bei
  BMS-Ausfall", and the morning blockade's exception for that case. Home Assistant ignores the
  leftover values.
- "Kapazität EINES Packs (Ah)", replaced by the total capacity above.

### Fixed
- A half-hourly meter that the previous half-hour run did not reset (first run of a new instance, a
  missed run, a restart gap) holds hours or days of consumption, which the consumption and backup
  profiles learned as one half hour; the backup profile's cold start filled every slot with it. The
  meters are now reset with `utility_meter.reset`, and a reading counts only when that reset lies at
  most 40 minutes back; otherwise the run resets the meter, learns the reading into neither profile
  nor the grid-import sum of the hold, logs it and writes `null` in its place in the recording's slot
  line. Existing instances discard one half hour once after the update, because their meters were
  zeroed by calibration so far.
- The half hour that is skipped for an invalid profile helper resets the meters as well, so they no
  longer run up until the midnight rebuild; an unreadable house meter is no longer learned as zero.
- "Solcast: Prognose heute" is now a required field: without it the run stops with the notice that
  names missing fields, instead of planning the charge as if no PV were coming.

## [V6.18.0] - 2026-10-06

### Added
- The four Solcast fields ("Prognose heute", "morgen", "Tag 3", "Tag 4") take several sensors, one
  per roof surface, for sites that run a separate Solcast instance per roof. The blueprint adds them
  half hour by half hour before anything is computed from them, so charging, morning blockade and
  discharge planning see the whole plant. An instance with one sensor per field works unchanged.
- The discharge planning counts every half hour on the date of its own forecast array, so a roof whose
  sensors roll over at midnight later than the others still counts once per day. The diagnostic
  recording keeps one entry per assigned Solcast sensor, each with its own array.

## [V6.17.0] - 2026-10-06

### Removed
- The four required fields "PV-Leistung geglättet (W)", "Solcast: aktuelle Leistung (W)", "Solcast:
  verbleibende Leistung heute (kWh)" and "Solcast: Prognose nächste Stunde (kWh)". No decision read
  them; the charge planning takes its forecast from "Solcast: Prognose heute (mit Array)". Leftover
  entries are ignored, and an instance that left one empty no longer stops at the startup check. A
  smoothed PV power sensor built only for the first field can be deleted.

### Fixed
- The helper template counts the half-hourly house consumption from a Riemann sum of the total load
  power instead of the inverter's daily counter, which refreshes only every ten minutes in 0.1 kWh
  steps and so read stale or 0 late in a half hour. A site that copied the template adds the sensor
  over "Load Power" and points the meter's `source:` at it.

## [V6.16.1] - 2026-09-25

### Fixed
- The Prio 5 and Prio 7 messages named the battery temperature limit whenever it sat below the
  configured maximum, even when the new charge current stayed far under it. They now name it only
  when it actually caps the value written.
- Messages about the morning blockade blamed the forecast when no feed-in peak was expected any
  more, although the expected peak is the forecast minus the house consumption and the running
  consumption measurement alone can move it across the threshold. The start and end of the
  blockade now quote the expected peak with the forecast and consumption of its half hour; the
  Prio 5 note and the evening diagnosis no longer name the forecast as the cause.

## [V6.16.0] - 2026-09-25

### Added
- "Entlade-Planung: Zeitraum der Notstromreserve (h)" sets how far the backup reserve looks ahead,
  12 to 72 hours, 48 by default as before. The reserve still ends by itself where the cautious
  forecast covers the backup load again; the horizon only bounds it through long grey stretches.
- Emergency mode when the inverter reports no state of charge (no number, 0 or above 100). Read as
  an empty battery, it latched Fall B until sunset and could raise the discharge floor. Now every
  decision on the SOC pauses (charge control, floor writes, hold and loss accounting, the optimizer
  request), Prio 8 charges by day at full current within the temperature limit after five minutes,
  and a warning every 30 minutes names the outage; the recording's slot line then carries no SOC.

### Changed
- The battery temperature limit is computed from the cell temperatures rounded to half a degree
  toward the safe side, the coldest cell down and the hottest up. Following every jump of the
  sensor rewrote the charge-current register many times a day for a few amperes each; the message
  names the rounded value when it differs from the measurement.
- The automation keeps 600 run traces instead of 800. Home Assistant holds every stored trace in
  memory and rewrites all of them at each shutdown, while the diagnostic recording now carries
  what the deeper trace history was kept for; 600 still reach back more than a day.

### Removed
- The remark "Prognose unsicher" is gone from the log messages. It appeared whenever P10 and P50 of
  the next hour lay more than a fifth apart, the normal state of a daytime forecast, so it marked
  nearly every message and said nothing; the P10/P50 blend already carries that uncertainty.

### Fixed
- The heat-pump compressor lock now carries its yes and no as a real boolean instead of the
  bare words `true` and `false`. Home Assistant turns `True` into a boolean but leaves `true`
  as text, and a non-empty text counts as yes in any expression that combines it with
  something else. Read as a whole condition — the only place it is read today — both forms
  decide the same way, so nothing behaves differently; the trap is gone for whoever reads the
  value next.
- The evening diagnosis after a holding night states grid import and the day's highest SOC against
  the target and no longer calls the planning too bold: by sunset an afternoon hold can have raised
  the floor register and Solcast has revised today's forecast. Every run line records the refill
  today's forecast promises (`auffuellung_heute_pct`); the night runs carry the planning's view.
- The "battery did not reach full" notification replaces the previous one instead of stacking up,
  and the next top-balancing start removes it. With the discharge planning assigned it names the
  overdue cell balancing instead of advising to check the design, because what is missing is sun.
- Hold detection compares the discharge-floor registers in the inverter's own scale and counts a
  floor as holding only a full 5 % step above the minimum register. The minimum is written with
  the rounded-up offset between the two SoC scales, which drifts until the next write, so a
  register at the minimum could count as holding and book a phantom night import.
- A number below 0.0001 no longer aborts the run: Home Assistant renders it as exponent text, and
  the next calculation stops before the recording line. The Fall B buffer is rounded to four places;
  a shadow-BMS offset, free capacity or battery buffer above the floor that small counts as zero,
  since rounding them would move the floor or the charge current.
- The discharge-floor message quotes the backup reserve's shutdown SOC in the shadow BMS's scale,
  with the inverter's value beside it, so the reserve arithmetic adds up where a shadow BMS is
  assigned. The six registers are called discharge floors of the ToU programs, not grid-charging
  targets, since the blueprint never charges from the grid.
- The charging lead time counts back from the end of the charging window, where the expected
  surplus falls below 15 % of the day's peak, not from the last surplus. Its field description and
  the Fall B and top-up messages now say so. The top-up message names what the current was sized
  for (lead time, next half hour, window end, or an even spread when not even the maximum current
  covers the need) and gives an expected full time only where the lead-time calculation carries it.
- When several reasons for Fall B hold at once, its message names the forecast shortfall before
  the charging-window one. The window reason quotes what the whole remaining day would deliver,
  which contradicted the numbers whenever the day itself fell short.
- The end-of-blockade message names the condition that ended it, with the values compared; at the
  latest start that is the next half hour's need, recoverable charge deficit included, against its
  surplus minus buffer, or that no half hour starts before the configured upper limit any more.
  The end-of-peak-shaving message names the quantity the timer watches, PV minus house
  consumption, split into grid export and battery charge; the export alone stays low while the
  battery absorbs.
- The sunset and midnight messages say "Sicherheits-Obergrenze" and "gesenkt" when the battery
  temperature limit sets the night current below the maximum or below the previous setpoint,
  instead of always claiming to open it to the maximum.
- The description of "ToU-Programm 1" asks for "Charging" disabled on all six programs, because
  otherwise the inverter charges from the grid up to the floor the blueprint writes.
- Field descriptions state what the values do: the helper for today's highest SOC also decides
  when the discharge planning holds, the target SOC sets the floor as target minus the expected
  refill, the backup-circuit meter feeds the reserve, and the balancing start voltage explains its
  default next to the steeper range.

## [V6.15.1] - 2026-09-21

### Fixed
- The top-balancing start message no longer claims to calibrate anything. It still announced an
  internal state of charge set to 100 %, a step that went out with the shadow BMS, so the line
  reported an action the blueprint has not taken since and contradicted the charge level it
  printed in the same breath.
- Every message that prints the state of charge now says which one it is. Where a shadow BMS is
  assigned, the blueprint plans on its reading while the inverter shows its own, so a bare
  percentage left the reader to guess which of the two scales a number belonged to. Those messages
  now name the shadow BMS and give the inverter's value beside it, and stay as they were where no
  shadow BMS is assigned.

## [V6.15.0] - 2026-09-21

### Added
- Hot water can be made from a sunny day, not only from a feed-in peak. The boost used to start
  only once the grid export passed its threshold — surplus the battery was already refusing — so
  on an ordinary autumn day nothing released it and the heat pump took the tank from the battery
  in the evening or before sunrise. A second gate now reads the day's forecast: if one charge's
  worth of energy can be taken out of the remaining surplus and the escalation still does not
  trigger, the energy is there even when none of it is reaching the grid. The moment has to carry
  the draw as well, so the gate also asks that sun minus house consumption exceeds the power the
  charging plan wants — read before the battery takes its share, because a charging battery holds
  the grid export at zero — and that enough surplus hours are left for the boost's run time and
  its charging lead. It carries a tank-temperature limit of its own, because curtailed energy at
  the feed-in gate is free while forecast surplus is not; whichever of the two limits is the
  tighter one governs. It stands down during the morning blockade, whose own charging start is
  figured with a buffer that knows nothing of a hot-water draw, and while the battery does not
  hold a charge plus the general buffer above its discharge floor, so a cloud gap is carried by
  the battery rather than by the grid. The new field "Strom je Warmwasser-Ladung (kWh)" carries
  the amount and is the switch: left at 0, the blueprint behaves as before and no configured
  instance changes.

### Changed
- The hot-water boost no longer tops up an almost full tank. Its hysteresis is the distance below
  the boost target at which a boost may begin, and the default moves to a wider gap. Every charge
  costs the same pipe and start-up heat whatever its size, so a short top-up returns far less per
  kilowatt-hour than a full one, and a narrow gap lets a run of sunny days produce one small charge
  a day. Only the default and the help text change; an instance that sets the field keeps its value.

## [V6.14.0] - 2026-09-21

### Changed
- The mandatory startup-phase timer is no longer named after the heat pump. Whatever starts it,
  peak shaving leaves the charge current alone while it runs, and that holds with or without the
  heat-pump boost configured, so the timer is the way to keep the battery out of the way of any
  large appliance. Field label and help text say that now; the field itself is unchanged, so no
  instance needs reassigning.
- One battery pack is mandatory, every further one is optional. The three BMS 2 fields (cell
  voltage and both cell temperatures) are no longer demanded by the startup check, so a
  single-pack site can leave them empty the way the BMS 3 fields already could. With them
  empty the blueprint computes with one pack throughout: capacity, temperature limit and
  cell balancing all read pack 1 alone. The worked example behind the charge rates now says
  which number is the pack count, which only read as obvious while two packs were assumed.
- The help text of the state-of-charge field read as if the shadow-BMS field below it had to be
  filled in too. Both descriptions now say plainly that the second sensor is optional: left empty,
  the inverter's own reading alone drives the whole cascade, and only a filled-in shadow field
  brings both values into the conversion of the discharge-floor registers.

### Removed
- The escalation ceiling on the state of charge is gone as an input. No branch ever read the
  field, while the escalation itself stops at a fixed 97 % that sits in its own entry condition —
  so the field could only ever have lowered a ceiling that already held, and it never did. The
  fixed limit stays; what goes is the field that made it look adjustable per site. An instance
  that still assigns the key is unaffected, the blueprint simply ignores it, and from this release
  the configuration block of the diagnostic recording carries one key fewer than older lines.

### Fixed
- The helper template no longer gives the half-hourly meters a cycle of their own. The blueprint
  zeroes them every thirty minutes anyway, and a daily cycle put the meter's own reset on the
  same second as the run that reads the last slot before midnight, which the run loses because
  it queues behind the five-minute run. That slot then learned a zero and the running mean
  pulled it down further every night. A site that already copied the template has to drop the
  `cycle:` line from each half-hourly meter it actually runs — house consumption, each wallbox,
  the backup circuit; the counters evaluated per period keep theirs. Re-importing the blueprint
  does not touch its package.
- The helper template no longer pins the charge mode to `normal` at startup. The mode is
  memory, not decoration: the morning blockade holds through the end of its window only by
  recognising itself, and the top-up branch leaves case B alone for the same reason. With
  `initial:` set, Home Assistant skips restoring the value, so every restart quietly dropped
  that memory. Without it a freshly created helper still starts on the first option. Here too a
  site that already copied the template has to delete the `initial:` line itself.
- The helper template gives every timer `restore: true`. Without it a timer that was running when
  Home Assistant restarts comes back idle, and the branch it guards then reads a state that no
  longer exists: the cell-balancing cooldown, the peak-shaving hold, the startup phase and the
  boost runtime each end silently mid-run. A site that already copied the template has to add the
  four lines itself.
- The help text of the startup-phase timer and of its duration field said the battery drops to
  0 A while the timer runs. It does not: that branch holds the charge current at the value it
  last had and leaves lowering to the branches that own it, which the branch comment has said
  all along. The same wrong picture had been carried from one wording to the next.
- The logbook line for an interrupted peak-shaving hold named the heat pump as the reason. The
  condition it reports only tests that the startup-phase timer runs, and anything may have
  started it, so the line now names the timer instead of guessing the appliance.
- A pack is now assigned as a whole or not at all: as soon as one of a pack's three sensors is
  set, the startup check demands the other two and names the missing one. A half-assigned pack
  used to compute silently wrong numbers — a missing highest cell temperature was read as 99 °C
  and throttled the charge current to zero, a missing lowest one left the pack out of the
  capacity, and a missing cell voltage left it unwatched during cell balancing.
- The lowest cell temperature of pack 1 is a mandatory field now. Left empty, no pack counted
  as reachable and the whole system ran on the emergency charge current for good, reporting
  the BMS as offline — a state that is indistinguishable from a real outage in the logbook,
  while the cause was an unassigned field the startup check could have named.
- The second-opinion request to the optimizer now describes the battery the inverter actually
  enforces. Its minimum state of charge is the ToU register in force instead of the general
  minimum, so the schedules it returns can be compared with the blueprint's own plan; a request
  built on a floor the inverter does not release yields schedules that could never have been
  run. The floor is capped at the current state of charge, because a floor above the starting
  point leaves no feasible schedule at all. Charge and discharge efficiency now come from the
  same constants the blueprint's own planning uses, so both sides of the comparison assume the
  same battery. Diagnosis only; no register is written on that run. In the recording, `s_min_pct`
  of the request now reports the floor that was actually sent instead of the general minimum, so
  those lines cannot be compared across this release.
- The run that learns the consumption profiles now converts the discharge floor into the same
  scale as the rest of the blueprint. It keeps its own copies of the hold detection because the
  variable chain does not run there, and those copies compared the raw register against a minimum
  that is meant in the second BMS's scale. Where the two scales differ, a floor one step above the
  minimum counted as "not holding", so the night side of the loss accounting stayed silently at
  zero, and the cap on the accumulated night import came out short by the offset. Without a second
  sensor the offset is zero and nothing changes. The slot line of the recording now carries the
  offset itself, and its floor and held-back energy are in the same scale as the run line, where
  they previously were not despite the same names.

## [V6.13.0] - 2026-09-20

### Added
- An optional second state-of-charge sensor. Where a more accurate BMS measures the same
  battery, the whole cascade now computes in its scale, and the difference to the inverter's
  own reading is applied at the register boundary only: added when the discharge floor is
  written, subtracted when it is read back. The inverter enforces its ToU registers against
  its own BMS, so a floor derived from the accurate reading was enforced at the wrong state
  of charge. Without the sensor the difference is zero and nothing changes.
- A logbook message when the second reading is unusable and control falls back to the
  inverter's own value. Nothing about the behaviour shows that fallback, and a reading taken
  as zero would pull the floor to the bottom.

### Changed
- The state-of-charge field is now explicitly the value the inverter itself sees; the more
  accurate sensor belongs in the new field. Instances that followed the earlier hint and put
  a shadow sensor in the old field have to swap the two before the new one takes effect.
- The inverter's shutdown state of charge is converted into the control scale before the
  backup reserve builds on it, because that reserve is what holds in an outage.
- Without discharge planning the ToU minimum is written converted as well, so the configured
  percentage means the same state of charge everywhere it is used.
- The balancing voltage stays as an input, now only as the threshold at which the measured pack
  voltage counts as full while every BMS is offline — the fallback that starts a balancing run
  when no cell voltages are readable. It is named and described for that role; value and effect
  are unchanged.

### Removed
- The blueprint no longer writes any voltage to the inverter. Raising the float voltage for a
  cell-balancing run, setting it back when the cooldown timer expires and the midnight check that
  caught a voltage left raised by a lost timer are gone, together with the two float-voltage
  inputs and the timer triggers that existed only to drive them. Writing a setpoint the charger
  already manages means owning its failure modes for no gain: cell balancing works through the
  throttled charge current alone.

## [V6.12.3] - 2026-09-20

### Fixed
- The mandatory-helpers section still offered the shadow BMS helpers as fields that may stay
  empty, and a comment on the fallback for a total BMS outage still explained itself through the
  shadow BMS. Both were written in the release that removed it, and they name something the
  blueprint no longer has.


## [V6.12.2] - 2026-09-18

### Fixed
- Two field texts still described the charge counter as part of the shadow BMS, alongside a
  discharge counter the blueprint no longer has. The counter is the probe that tells the blueprint
  whether the inverter connection is alive: when it reports unavailable the run is stopped instead
  of steering on substitute values. The section text even offered it as a field that may stay
  empty, which would have dropped half of that probe without a word.
- The installation step still told the reader to delete the optional package blocks. They ship
  commented out, so there is nothing to delete, and cutting in that region is how a whole
  utility_meter group was once lost along with the house meter next to it.


## [V6.12.1] - 2026-09-18

### Fixed
- The second opinion recorded a night low for the evcc optimizer that was not one. Its horizon
  ends after 24 hours, and beyond it there is nothing left to gain, so the solver parks the
  battery at 100 % for the rest of the plan and covers the house from the grid on paper. Whenever
  the detected night fell into that stretch, the recorded low described the edge of the horizon
  rather than a decision, and read as if the optimizer wanted a far higher floor than it does. The
  low is now reported only when the plan actually discharges over the night; `nacht_abfall` gives
  the drop it found, so a missing value says why.


## [V6.12.0] - 2026-09-18

### Removed
- The shadow BMS leaves the blueprint. Deriving a state of charge from the energy counters is a
  battery concern, not a charge-control one: the blueprint never owned the formula, it only wrote
  the tare helpers the external sensor read back. It now consumes a state of charge like any other
  measurement and no longer cares where it comes from. Gone with it are the inputs for the shadow
  BMS sensor and both tare helpers, the discharge counter that had no other use, the trigger and
  branch for recalibrating while the battery leaves 100 %, and the tare anchoring in the
  cell-balancing branch. The charge counter stays: it is also the probe that tells the blueprint
  the inverter connection is alive.
- The helper package no longer ships the two tare helpers; they belong to the shadow BMS.
- **Instances running a shadow BMS:** its zero point was anchored by this blueprint, and nothing
  writes the tare helpers any more. The sensor keeps reporting, but its value drifts from the day
  of the update, so a shadow BMS needs its own automation to set the tare whenever the battery is
  demonstrably full. Where the shadow BMS is not assigned as "Ladezustand SOC (%)", nothing steers
  on it and the drift is cosmetic.

### Added
- The five mandatory input sections now name the fields inside them that may stay empty, and the
  function that is lost with each. A section marked mandatory otherwise suggests every field in it
  has to be assigned, while several of them only gate an optional feature.
- Tests for the priority cascade: one scenario per branch, stating which branch wins and what it
  writes to the inverter, plus the couplings in which a change to one branch can quietly disable
  another. A coverage test reads the branch aliases out of the blueprint and compares them with the
  ones the scenarios reach, so a new branch turns it red until a scenario covers it.


## [V6.11.0] - 2026-09-18

### Added
- A logbook entry for the case in which surplus is actually lost: the inverter curtails once the
  feed-in passes the peak-shaving threshold and it can no longer route the current into the
  battery. That is the counter-condition to the peak-shaving branch, which does not start on a
  full battery, so until now the one situation that costs yield was the only one not reported.
  The debounced export trigger reports it once per crossing, the half-hour run keeps a lasting
  curtailment visible.

### Changed
- The charge-current simulation halves the search interval instead of stepping through it in
  1 A increments. The simulated capacity is monotonic in the current, so bisection returns the
  same value in a fixed number of rounds. The stepping scan ran up to the configured maximum
  whenever the demand could not be covered in the window at all, which is the most common case
  and the one where the result is only a fallback.
- The optional parts of the helper package ship commented out instead of asking to delete them.
  Home Assistant validates each group as a whole, so one forgotten placeholder in the wallbox or
  backup-circuit blocks dropped the mandatory half-hourly house meter with it, and the error then
  pointed at an unassigned field rather than at its cause.
- Traces are kept for 800 runs instead of 400, so a diagnosis still finds the day before last.
- The diagnostic recording is set up outside the web root. Everything under `/config/www` is
  served at `/local` without any authentication, and the recording describes the site in detail.
  The setup releases one directory through `allowlist_external_dirs` and names Samba, the file
  editor or scp as the way to fetch the file.
- The weather recording keys each source by its integration instead of its entity id. Entity names
  carry the site location on some integrations, and only the source matters for comparing forecast
  error; one entity per integration keeps the mapping unambiguous. Without a registry entry the
  position in the selection is used, never the entity id.
- The note appended to the peak-shaving message when no morning blockade ran is marked as
  informative instead of a misjudgement of the forecast. Shaving a peak is what the branch is for,
  and it costs nothing while the battery still takes charge; the new curtailment entry reports the
  case that does.

### Removed
- The calendar guard that suppressed the morning blockade from November to February, together
  with the snow detection that hung off it. The detection could never fire, because its own
  condition required one of those months while the blockade excluded them in the same chain.
  What the guard was for is answered more precisely elsewhere: the blockade only starts when the
  forecast expects an export peak worth shaving, and the reality check pulls the available
  surplus down to what the panels actually produce, so covered panels keep it from starting.

### Fixed
- Two field descriptions offered a shadow BMS as supplied although the package states it is not
  included, and the description of the battery power sensor did not name the sign convention the
  export and discharge detection depend on.
- The blueprint description named the state before the discharge planning existed. It now says
  what the automation does today, which is the first text Home Assistant shows in the list.
- The description of the first time-of-use field promised a nightly recharge from the grid. That
  behaviour went away when the discharge planning took over the registers. The field now states
  what it does and names the inverter operation mode the value needs to take effect.
- Three comments claimed a 30 s debounce for the two export triggers where the code has two
  minutes for both. The reason for the equal debounce is now written once, at the trigger it
  belongs to, instead of being restated in contradictory form at three places.
- The optimizer request in the package waited up to two minutes. The run sits in the same queue
  as monitoring and peak shaving, so a hanging optimizer delayed control; it now gives up after
  twenty seconds, which is ample for a local service and diagnosis only anyway.

## [V6.10.0] - 2026-09-13

### Added
- Backup reserve for sites with a backup circuit: without grid the inverter ignores the
  time-of-use floor and discharges to its shutdown SOC, so the discharge floor never drops
  below that SOC plus the largest cumulative deficit of the backup load (learned profile plus
  inverter self-consumption, after discharge losses) against the P10 forecast over the next
  48 hours. PV surplus in between reduces the later deficit; the result is rounded up to the
  5 % step. Active only while a backup profile is assigned.
- Optional input for the inverter's "Battery Shutdown SOC" entity as the base of the reserve;
  without it the reserve assumes 10 %.

### Changed
- The half-hour forecast table keeps a pure P10 series per day next to the blend, and the
  floor message and the recording carry the reserve, its deficit and the moment it peaks.

## [V6.9.0] - 2026-09-13

### Added
- Optional inputs for the backup circuit: a half-hourly energy meter of the load on the
  inverter's UPS output and a helper in which the blueprint learns its 48-slot profile
  (watt-hours per half hour). Both are recorded per half hour; nothing is controlled yet.
  The profile is the basis for a backup reserve in a later version.

### Changed
- The discharge floor is planned per half hour over a rolling 72-hour window instead of per
  calendar day. The forecast trust applies by lead time (under 24 hours in full, then the two
  configured factors) to each slot's surplus, deficits count in full, and the running sum is
  clamped at zero: deficits before a sunny stretch are carried by the floor itself and do not
  reduce the refill. Nothing switches at midnight or at sunrise any more; the two trust
  inputs now read "24 to 48 hours" and "48 to 72 hours ahead".
- The refill is measured up to the largest intermediate maximum, so the target is reached
  at the end of the best sun day rather than at midnight after the evening consumption.
- Tomorrow, day 3 and day 4 use their own Solcast half-hour arrays when the sensors carry
  `detailedForecast`; otherwise the day total is spread in today's shape. Days are matched by
  the date of their array, so a late sensor roll-over at midnight no longer shifts the horizon.
- The recording carries the half-hour arrays of the three following days (state, P10 and
  start only) and the first counted slot of the plan.
- README names the inverter setting "Battery Operation Mode: Voltage" as a reason for a
  floor that is not honoured: in that mode the SOC fields of the time-of-use programs are
  ignored.

## [V6.8.0] - 2026-09-12

### Added
- A template trigger reports once per night when the battery keeps discharging more than
  three points below the ToU register: the inverter is not honouring the floor, and
  rewriting it lower would only give the hold away. The register is left as it is.

### Changed
- The hold (floor clamped to the current SOC) is written only once the battery discharges
  and the SOC has dropped below the day's maximum. While it charges there is nothing to
  hold, and following the rising SOC produced a register write and a logbook entry every
  five points; a brief draw caught by the five-minute cycle does not count as discharging.
- The floor is no longer lowered while the SOC already sits below the register; lowering
  to a new plan value stays possible once the SOC is at the register again.
- The optimizer second opinion receives the same PV forecast as the blueprint: today's
  P10/P50 blend with the reality check, tomorrow the trusted day total of the discharge
  planning. Differences in the schedule then come from the planning, not from the data.

## [V6.7.0] - 2026-09-12

### Added
- Charging messages say when the battery is expected to be full: the time-based charge
  and the morning blockade name the end of the planned charge window, Fall B and peak
  shaving the moment the free capacity is covered at full current. The sunset message
  and the discharge-floor message say when the floor is expected to be reached, from
  the consumption profile. The recording carries the estimates of every run next to the
  real times: the moment the battery became full and, per half hour, whether the floor
  holds, so plan and outcome can be compared from the file.
- Optional wallbox coupling (section 11, two multi-select entity fields from the evcc
  integration): the charging energy of the loadpoints per half hour stays out of the
  consumption profile and the live anchoring, and the open charging demand of the connected
  cars is taken from the earliest surplus slots before the battery is planned, so charge
  window, Fall B and blockade see only what the cars leave. The package template carries one
  utility meter per loadpoint.
- Second opinion from the evcc optimizer: with the add-on address in the new optional text
  field, an hourly run posts the forecast, the learned profile and the battery state to the
  optimizer through a rest_command from the package and records its schedule (charge start,
  full time, night minimum, SOC curve) next to the blueprint's plan values as an `optimizer`
  line. Diagnosis only, the run touches no register.
- Optional outdoor-temperature sensor, recorded per half hour in the `slot` line so the
  consumption can later be evaluated against temperature; with the optional helper
  "Temperaturprofil (JSON)" the profile run also learns the mean temperature per half hour,
  groundwork for a temperature correction of the consumption profile.
- Optional multi-select of weather entities: every half hour the profile run records each
  source's hourly temperature forecast for the next 24 hours as a `wetter` line next to the
  measured outdoor temperature, so the most accurate source for the site can be picked from
  data before it feeds a correction.

### Changed
- The house-load profile is anchored to the running half hour: from 15 minutes into the
  slot the measured consumption is projected to the full slot (capped at three times the
  profile) and fades into the profile over four slots. Demand, Fall B, blockade and the
  expected export peak use this live profile; the daily total for the discharge planning
  and the profile learning stay on the pure profile.

## [V6.6.0] - 2026-09-12

### Added
- Every logbook message starts with the run key `[Vx.y.z · HH:MM:SS]`, the start time of the
  run that made the decision; every recording line of that run carries the same key as
  `kennung`. The message and the line with the values behind it can now be matched
  directly instead of by nearby timestamps.
- `README.md` documents installation, the logbook pattern and the three recording line
  types.

### Changed
- Counting figures of the calculation ("19 of 22 slots usable", "time distribution",
  "highest slot minus house load") no longer appear in logbook messages; the profile
  message speaks of the consumption profile instead of the JSON helper.

## [V6.5.0] - 2026-09-12

### Added
- The diagnostic recording gets a line for every run that changed a register, mode or
  timer (art: entscheidung), in addition to the half-hourly line (art: lauf). A logbook
  decision can thus always be recomputed from the values of the very run that made it,
  not from the nearest half hour.
- Without the recording entity a daily diagnosis at sunset says that today's decisions
  cannot be recomputed and where the setup is described.

### Changed
- Logbook messages name the action, the decision with both compared values and the two
  or three figures that carry it; the full derivation moved to the recording. The five
  longest messages (time-based charge, Fall B, morning blockade, peak shaving, discharge
  floor) shrink to roughly a third. The forecast-blend add-on appears only when the
  reality check actually cuts the forecast, the house-load add-on is gone.

## [V6.4.0] - 2026-09-12

### Added
- The storage-loss counter now also books the night side of the discharge planning:
  when the floor held the battery at night and the battery still reached full the next
  day, the smaller of grid import during the hold (capped at the energy held back) and
  the day's export is booked as loss, both values in the message. When the battery did
  not reach full, a diagnosis names the floor and the shortfall instead. Needs the new
  optional helper "Netzbezug während Haltephase (kWh)"; without it nothing changes.
- The diagnostic recording carries the computed decision values of every run
  (discharge floor and its candidates, hold state, charge targets, Fall B, blockade,
  reality check), and the profile run adds a slot line with the half hour's house
  consumption and hold state, so a day and the night-side loss can be recomputed
  from the file alone, helper or not.

### Changed
- The recording is written after the variable chain instead of in the middle of it,
  which is what makes the decision values available to it.

## [V6.3.0] - 2026-09-12

### Changed
- The discharge planning starts its forecast horizon with the day whose PV ends the
  night: today's forecast between midnight and sunrise, tomorrow's otherwise. Before,
  the second half of every night was planned with a horizon shifted by one day, so the
  floor jumped at midnight and again at sunrise, and the register writes clustered in
  the early morning. The confidence weights follow the forecast distance as before.

## [V6.2.1] - 2026-09-11

### Fixed
- The discharge-floor message named the new floor as the value the SOC was compared
  with, which reads as a contradiction when the floor is lowered: the write rule
  compares with the higher of new floor and current register. The message now names
  the register when that is the operand.

## [V6.2.0] - 2026-09-08

### Added
- Forecast misjudgements are recorded in both directions: the peak-shaving message
  notes when a peak arrives on a day the forecast had ruled out (no morning
  blockade), with the values that made the decision; at sunset a diagnosis is
  logged when the morning blockade ran but the export never crossed the threshold.

### Changed
- The discharge floor is written to the ToU registers only once the SOC is within
  2 points of it, instead of 10. The floor only acts when the SOC reaches it, so an
  earlier write changes nothing and gets rewritten by the next forecast update.
- The discharge floor is rounded down to a 5 % step. The forecast carries no finer
  resolution, and rounding down is the direction that discharges rather than exports.
  Holding at the current SOC stays exact.

### Fixed
- Log add-ons (forecast blend, house load, temperature limit, forecast uncertainty)
  were glued to the preceding sentence without a space: Home Assistant strips the
  leading space of a rendered variable, so the space now lives in the message.
- The discharge-floor message showed its candidates rounded to the nearest integer
  while the written value was rounded down; it now shows one decimal and states the
  rounding.

## [V6.1.2] - 2026-09-07

### Fixed
- Two comments still referred to a "Prio 8" that no longer exists since the
  priorities were renumbered; they now name the Prio 7 condition and the Prio 7
  charge they describe. No behaviour change.

## [V6.1.1] - 2026-09-07

### Fixed
- On days without an expected export peak the time-based charge stays throttled.
  The previous version raised it to the maximum current there; the battery would
  then sit at 100 % for hours, while the throttle exists to reach full as late as
  the forecast allows. Only the morning blockade depends on the expected peak.

## [V6.1.0] - 2026-09-07

### Changed
- The morning blockade and the throttled top-up of the time-based charge apply
  only on days with an expected export peak: the highest forecast slot minus the
  house load of that slot must reach 90 % of the peak-shaving threshold. Both
  mechanisms hold back battery capacity for a peak that would otherwise be
  curtailed; on a day without such a peak they only export energy the battery
  could have taken, so the battery charges at full current from the first sun.
  The peak is read from the forecast array already in use, no new input.

## [V6.0.0] - 2026-09-07

### Added
- Discharge planning with a dynamic ToU minimum SOC. Each run derives the floor
  from the cumulative net balance of up to three forecast days (Solcast tomorrow,
  day 3, day 4 as new optional inputs; PV damped per day and reduced by charging
  losses, consumption from the learned profile): the battery is discharged at
  night only as far as the coming days refill it to the target, and never held
  so high that a sunny day would export. The reserve gives way only when keeping
  it would force export. New inputs: reserve SOC, target SOC, confidence for day
  3 and 4, P50 weight. Without the tomorrow forecast assigned, nothing changes.
- The floor is written only when it can act: a change of at least 5 points and
  the SOC within 10 points of the higher of old and new floor, or a hold.
- While the cell balancing is overdue the planning target becomes 100 %, so the
  full charge lands on the last day of a sunny stretch and never comes from the
  grid.

### Changed
- The stored-loss booking compares the night's low against the current ToU
  floor instead of the fixed minimum.
- The sunset warning about a battery that did not fill is suppressed while the
  planning target is below 100 %; staying below it is then intended.

### Removed
- The winter forced grid charge, whole: its three triggers, the priority branch
  that held the charge current, the midnight safety resets of the grid-charge
  switch, and the inputs for the grid-charge switch, the grid-charge current, the
  forced-charge current, the "forced charge active" helper and the cooldown
  duration. Cell balancing is reached through PV only; the discharge planning
  raises its target to 100 % when the balancing is overdue. The remaining
  priorities are renumbered 0 to 7 without a gap.
- The escalation minimum SOC input and the two rules that set the ToU programs
  after two full days or nine days without a full charge.
- Instances that still assign any removed input must drop those lines before
  the blueprint loads; the cooldown timer input stays and is now named
  "Zellausgleich-Nachlauf".

## [V5.10.3] - 2026-09-04

### Fixed
- The heat-pump entity fields can be left empty on a site without a heat pump.
  They were inserted directly into action targets, and Home Assistant refuses to
  load an automation with an empty target ("expected 'all' or 'none'"), so the
  fields had to hold placeholder entities. They are now templated and guarded,
  and the mandatory-field check demands them only while the boost is enabled.
  The logbook anchor and the grid-charge current join the mandatory-field list,
  as both are used directly.

## [V5.10.2] - 2026-09-04

### Fixed
- The diagnostic recording writes again. The Solcast forecast attribute carries
  its slot starts as datetime objects, which the template JSON encoder rejects;
  the whole line was lost with a render error. Slot starts are now written as
  ISO strings, and the test harness rejects datetime objects the same way Home
  Assistant does, so the case is covered.

## [V5.10.1] - 2026-09-04

### Fixed
- The half-hour consumption slot is derived from the trigger time, not from the
  clock at execution. The queued automation can delay the half-hour run by
  minutes; from 15 minutes on, the measured energy landed in the following slot
  of the consumption profile that the morning blockade and Prio 8 rely on. The
  midnight detection of that run uses the same basis.
- The fallback for an unreadable charge-current register is the configured
  maximum current instead of a fixed 140 A, so an unknown reading cannot trigger
  a raise. The remaining fallbacks on computed current values could never apply
  and are removed; each current quantity now has a single default.

## [V5.10.0] - 2026-09-04

### Added
- Optional diagnostic recording. When an entity named
  `notify.pv_optimizer_aufzeichnung` exists (File integration), every half-hour run
  appends one JSON line with all input values: configuration, entity states with
  `last_changed`, and the attributes the blueprint reads, above all the Solcast
  forecast this run actually saw. Solcast reshapes the curve during the day, so a
  later export cannot reproduce a decision. Without the entity nothing happens;
  no new input field. The test harness rebuilds a run from such a line.

### Changed
- The automation queue holds 20 runs instead of 10. With 21 triggers, several of
  which fire in bursts, and single runs that can take up to 50 s through the
  restart grace period, the Modbus retry and the heat-pump read-back loops, ten
  slots filled up and everything beyond was dropped without a trace in the log.

### Fixed
- The daily housekeeping no longer depends on the inverter answering. The Modbus
  retry ends the run when the connection stays down, and the helper resets came
  after it: a midnight outage left "full today" and the blockade marker set for
  the whole next day, locking out top balancing, peak shaving and the morning
  blockade. The resets and the 100 %-day list now run before the retry; only the
  checks that read inverter registers stay behind it.
- Battery capacity derives from the configured packs, not from the packs whose
  BMS happens to report. A dropout of seconds halved the energy model for that
  run, and the Prio 8 hysteresis then held the current set from it.
- The hot-water boost cannot start on a dead temperature sensor. An unavailable
  reading fell back to 50 degrees, which reads as "cold" and satisfied the start
  condition while never satisfying "target reached".
- The mandatory-field check runs right after the input variables, before the
  first block that reads a measurement. It sat behind the housekeeping blocks,
  which had already worked with substitute values by the time it stopped the run.

## [V5.9.0] - 2026-09-04

### Added
- Prio 8 and Fall B report the running half-hour's house consumption against the
  learned profile when it lies well above it. The reality check covers the PV side
  only, so an unplanned large load ate the same surplus without appearing in the log.

### Changed
- The morning blockade applies the forecast haircut to the blend rather than to the
  surplus, so house load is no longer discounted along with it. The latest start came
  out too high by house load times one minus the haircut - the same order as the margin
  the branch decides on, since it always picks the tightest workable start.

### Fixed
- The reality check compares like with like across the running half-hour slot. The
  daily counter already includes the elapsed part of the current slot while the
  forecast sum leaves it out, so the denominator was too small and the ratio too
  optimistic within every half hour - the direction that costs charge, since an
  overstated surplus delays escalation.
- The hot-water boost waits out a grace period after a watchdog end. The end condition
  (export above the peak threshold) necessarily satisfies the start condition at the
  lower boost threshold while the water is still cold, so the boost restarted in the
  same second and a fresh startup lock held the battery at 0 A. The grace period
  derives from the configured startup duration and needs no new input.
- Prio 6 no longer overwrites the stored mode while it reads "blockade". Exit detection
  keys on that mode, and in a scheduled run the peak hold timer starts only after it,
  so an overwrite loses the exit until the midnight reset. The guard sits around the
  mode write alone; the capping itself is untouched.
- Two peak-shaving entries named an action their branch never performs and a reason it
  never evaluates. Both now state what the branch does and which condition applied.
- The morning blockade and Fall B print their derivation with the same precision as
  the decision line, which switches to two decimals at a narrow margin. Cut to one
  decimal, the printed calculation could reverse the comparison it was meant to show.

## V5.8.2 - 2026-08-22

### Changed
- blend_p50_anteil back to 0.5, weighting P50 and P10 equally again. With the
  quadratic discount removed the weighting carries the forecast uncertainty alone, and
  at 0.333 it plans so far below the yield a wide P10/P50 band delivers that Fall B
  escalates while the remaining window still covers the demand.

## V5.8.1 - 2026-08-19

### Fixed
- The safety-cap branch no longer reacts to a momentary sensor dropout: packs_online
  carries no debounce, so a single missing reading pulls the temperature limit down to
  the emergency current, which the branch writes straight to the register. It now acts
  only when the limit rests on a measured temperature or the outage has been confirmed
  over the debounce period, and does nothing in the uncertain state between the two.
- Fall B restores the charge current when something throttled it mid-day. While the
  mode is fall_b_max, Prio 8 stops without regulating and the entry block writes only
  on the mode change, so a current pulled down by the safety cap stayed there until
  sunset. Both sides aim at the capped maximum, so an active limit cannot start a
  tug-of-war between them.
- A missing space in the Fall B log entry ran two words together.

## V5.8.0 - 2026-08-17

### Changed
- The forecast blend is weighted by the internal parameter blend_p50_anteil (0.333 by
  default) instead of averaging P50 and P10 equally, and the separate uncertainty
  discount on the PV side is gone: it was blend/P50, applied to the very blend it was
  derived from, so the P10 gap counted twice and entered the plan quadratically.
- The blockade's demand factor drops prognose_unsicherheit for the same reason. With
  the weighting already carrying the uncertainty on the supply side, a second factor on
  the demand side tightens both at once. prognose_unsicherheit remains only as a
  diagnostic figure in the log, and its value depends on the chosen weighting.
- The charging window's cut-off scales with the discount. It compared discounted slots
  against an undiscounted peak, so the window length hung on how much had been
  discounted rather than on the shape of the forecast alone.
- The trend note always states the weighting. Without the uncertainty discount the
  reality check leaves the forecast untouched on most days, and no entry would
  otherwise say what the expected yield rests on.

## V5.7.2 - 2026-08-15

### Fixed
- Fall B's decision line names the right quantity when the charging lead shrinks to
  zero. With a lead of zero hours the two figures are separated by the charging window
  alone, so the entry names the window and the actual reason: the late slots deliver
  too little to sustain the charge current.

## V5.7.1 - 2026-08-09

### Changed
- The decision line of the blockade and Fall B entries switches to two decimals
  when the two figures lie less than 0.1 kWh apart. Rounded to one, a genuine
  difference printed as the same number on both sides of the operator and read
  as a contradiction; rounding one side up and the other down would have hidden
  the same problem behind a gap wider than the real one.

### Fixed
- The safety-cap branch no longer fires at night. The setpoint sits at maximum then by
  design and no charge current flows, so the cap protects nothing while overwriting the
  night value and filling the log whenever the BMS drops out after sunset. It engages
  again at sunrise, well before any meaningful yield.

## V5.7.0 - 2026-08-03

### Changed
- The blockade log entry closes each calculation with its result, omits the
  factor cap and the top-up term where they do not apply, marks the named time
  when it sits at the configured upper limit, and states the surplus expected
  before charging begins on the same basis as the figure it is compared with.
  The previous total was uncorrected while the figure beside it was not, so the
  difference between them invited a wrong reading.

### Fixed
- The mode bypass in Prio 8 no longer overrides the no-lowering threshold. The
  bypass exists so a single pass can regulate through after another branch has
  written, but it released lowering as well, so every peak-shaving episode ended
  with the current pulled back down on a nearly full battery, delaying the very
  top-off the threshold protects. Raising still bypasses freely, and below the
  threshold nothing changes.
- The morning blockade yields to the export trigger only when peak shaving can
  actually start. During the heat-pump start lockout the hold timer is cancelled
  rather than started, so the blockade gave up its daily marker for a branch
  that never ran, and the boost and peak thresholds sit close enough together to
  coincide regularly. Once the timer really runs, the blockade steps aside as
  before.

## V5.6.1 - 2026-08-02

### Fixed
- Prio 8 no longer writes the register when the target already matches the current
  setpoint. The mode bypass releases the hysteresis whenever another branch wrote
  last, but it never asked whether anything actually changes, so the result was a
  no-op write plus an entry announcing an adjustment of zero amps. Every other
  regulating branch already guards its write this way.
- The charge mode is now cleared outside the write branch, so it still follows when
  there was nothing to write and its bypass does not stay armed run after run.
- The hot-water boost end no longer reports the runtime timer as expired. The export
  fallback stops the runtime early and the branch runs in that case as well, where
  that reason was simply wrong.

## V5.6.0 - 2026-08-02

### Added
- A safety-cap branch heads the cascade and returns the charge current to the active
  safety limit whenever the setpoint sits above it. The limit only capped the targets
  the other branches compute, so it took effect solely when one of them wrote anyway:
  above the no-lowering threshold Prio 8 stops regulating, and the lowering hysteresis
  needs a 20 A gap, so a smaller overhang stayed in place indefinitely with cell
  voltages and temperatures unmonitored.

### Changed
- Fall B writes the capped maximum instead of the raw one. It holds its value until
  sunset, so with the BMS offline it would have charged at full current for the rest
  of the day, and it would have fought the new branch for the register on every
  five-minute cycle.

### Fixed
- The BMS-offline warning and logbook message no longer claim charging continues
  below the cap when the current actually sits above it.

## V5.5.1 - 2026-08-01

### Fixed
- The heat-pump lockout branches no longer overwrite the charge mode while it reads
  "blockade". Exit detection for the morning blockade keys on the stored mode, so any
  branch that overwrites it mid-blockade leaves the exit unregistered: the daily marker
  stays unset and the end is never logged. It also stripped the blockade of the
  "already running" state that shields it from the two-hour minimum. Peak shaving is
  unaffected because it clears the blockade in the same run, before the cascade writes.

## V5.5.0 - 2026-07-31

### Changed
- Prio 8 raises the setpoint by 10 A immediately, or by 5 A after an hour without a
  write. This reverts the immediate 5 A rule: with the charging window narrowing
  through the afternoon, the target climbs fast enough to clear the 10 A threshold on
  its own, so the rule only added register writes without filling the battery any
  sooner. The problem it originally addressed no longer occurs once the window itself
  narrows.
- The morning-blockade message calls its figure the expected start of charging rather
  than the latest one. It is recalculated on every run, so a time announced in the
  morning can still move, and "latest" read as a commitment that was then not kept. The
  input keeps its name, since that one really is a hard limit.

## V5.4.0 - 2026-07-30

### Changed
- Fall B now checks against a shortened charging lead, half an hour less than
  Prio 8 plans with. Without that gap it fires every afternoon: the moment Prio 8
  can no longer meet the lead, the Fall B condition is met as well, even though
  the full window still holds enough energy. "The energy does not suffice at all"
  and "only the lead is missed" are two different situations and no longer get
  the same answer.
- The gap sits on the Fall B side rather than as a surcharge on Prio 8, so the
  charge current stays as it is and with it the headroom kept for peak-shaving.
  Putting it on the Prio 8 side would charge faster than needed on days where
  output continues well into the evening.

### Fixed
- The Fall B message quoted the surplus of the entire remaining window while the
  decision was made on the shortened one, which read like a contradiction:
  available above needed, yet escalating. It now states the figures the decision
  rests on, and adds what would be available through to the end of the day.
- Durations appeared as raw hour values in log messages instead of readable ones.

## V5.3.0 - 2026-07-29

### Changed
- The hot-water boost only blocks Prio 8 while enough charging time remains afterwards.
  A long boost consumed the entire charging lead and left the battery idle through the
  best part of the afternoon. If the boost outlasts the time available beyond the
  charging lead, Prio 8 keeps regulating and heat pump and battery share the surplus.
- The morning blockade applies a haircut to the forecast, as Prio 8 does. Until the
  reality check has a usable value, the inverse of the escalation factor (1/1.2) stands
  in for it; once the check applies, the measured figure takes over. The blockade
  previously planned with raw forecast values while the afternoon regulation worked
  with reduced ones, so it held on to output that was never going to arrive. The Prio 7
  log message names the applied haircut and where it comes from.

### Fixed
- Peak shaving no longer undercuts the Prio 8 charge target. It sits ahead of Prio 8 in
  the cascade and derived its value from the step logic alone, so it could set its own
  step even when Prio 8 wanted a higher current in the same run. The step logic is
  unchanged, it just cannot pull the value down any more - both branches want surplus
  in the battery, and the higher value serves both.
- The heat-pump watchdog waits two minutes after the last timer change. The runtime
  branch sets the target back immediately, but the heat pump adopts it with a delay, so
  the watchdog read the old value in the same run and reported a safety reset that had
  not happened. For its actual purpose - a value still wrong hours later, or a timer
  lost across a restart - the delay is irrelevant.

## V5.2.0 - 2026-07-29

### Changed
- The morning blockade now applies the same charging window and charging lead as
  Prio 8. It summed surplus through to the last slot of the day and granted itself the
  full day, so dusk slots that cannot sustain the charge current counted as available
  and the latest start time sat too late.

## V5.1.1 - 2026-07-29

### Changed
- The mandatory-field check now sits directly before the priority cascade instead of
  aborting the run ahead of the midnight maintenance, the loss tracking and the
  watchdog branches. A missing field stops the charge-current control, which is the
  part that would otherwise regulate on substitute values, and leaves the
  housekeeping intact.

### Fixed
- The mandatory-field check reported the half-hourly house-consumption input as
  unassigned on every run. The variable was only defined inside the JSON-profile
  block and undefined everywhere else; it is now assigned with the other inputs, so
  the check sees the value that was there all along.

## V5.1.0 - 2026-07-29

### Changed
- The charging window now ends where forecast output drops below 15 % of the day's
  peak instead of running to the last slot with any output at all. Dusk slots cover
  demand on paper while almost nothing reaches the battery, which held the charge
  current down all afternoon. The reference is the whole day including elapsed slots:
  against the strongest remaining slot the threshold would move once the midday peak
  has passed, and the window would grow again in the evening.
- Prio 8 raises the charge current as soon as the target is 5 A above the setpoint,
  without the previous one-hour wait. The target grows slowly over the afternoon, so
  the wait often meant it never took effect, and charging too little costs energy
  that is missing later. Lowering stays deliberately slow and still only happens
  below the no-lowering threshold.
- The current search runs in 1 A steps over the whole range rather than a coarse 5 A
  pass followed by a fine one, and evaluates the window both with and without the
  charging lead, taking the higher result. Switching between the two would not be
  monotonic - more demand could then yield less current.
- Fall B also triggers when demand cannot be met within the charging lead, not only
  when it cannot be met at all. A high setpoint costs nothing there because PV limits
  the charge anyway, and it fills the battery as early as possible instead of
  dropping the lead the moment it gets tight.

## V5.0.0 - 2026-07-29

### Added
- New input "PV-Erzeugung heute (kWh)" feeding a reality check on the forecast: measured
  daily yield is compared against the forecast blend for the elapsed part of the day, and
  the ratio lowers the expected yield of the remaining slots. It applies from the midpoint
  of the charging window onwards; earlier in the day a single gap in the clouds dominates
  the ratio.
- The charging window spans the slots where forecast PV exceeds house load, so both ends
  are cut on physical grounds rather than by an arbitrary threshold.
- A startup check names unassigned mandatory entity fields and stops the run instead of
  regulating on substitute values.

### Changed
- Forecast haircuts now reduce expected PV yield per slot instead of multiplying the
  simulated charge current. Forecast uncertainty and reality check express the same thing
  - yield will fall short of the planned blend - so the larger haircut wins rather than
  both stacking. A multiplier on the ampere value also raised it in slots where PV, not
  the charge current, was the limit, and had no effect there.
- Prio 8 gains a lead time in place of its safety factor: the simulation runs over the
  remaining slots truncated by that lead, so the required current follows from it instead
  of being estimated. A fixed factor cannot express a fixed lead time - the same lead
  needs a different factor depending on demand and slot shape.
- If the truncated window cannot cover the demand, the full window is used, so the lead
  never lowers the current.
- Safety factor and inverter offset now add up instead of competing via max(), which
  swallowed the factor entirely at low currents. The offset only compensates the inverter
  regulating below its setpoint and is not a reserve.
- The morning blockade no longer multiplies in that factor, so a larger charging lead no
  longer shortens the peak-shaving window.
- Durations are entered as HH:MM:SS like the other duration fields rather than as a
  decimal number of hours.

### Removed
- Input "Sicherheitsfaktor für Ungeplantes", replaced by "Ladevorlauf". Together with the
  new mandatory PV yield input, existing instances need reconfiguration.

### Fixed
- Section headings rendered as "1." throughout: Home Assistant renders blueprint names
  as Markdown, and both "1." and "1)" open an ordered list, each section being its own
  block. They now use a separator Markdown ignores.
- The Deye availability check no longer reports an unassigned entity field as an outage,
  which would mask the actual cause.

[Unreleased]: https://github.com/Bascht74/ha-pv-optimizer/compare/V7.6.0...HEAD
[V7.6.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V7.5.1...V7.6.0
[V7.5.1]: https://github.com/Bascht74/ha-pv-optimizer/compare/V7.5.0...V7.5.1
[V7.5.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V7.4.0...V7.5.0
[V7.4.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V7.3.0...V7.4.0
[V7.3.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V7.2.1...V7.3.0
[V7.2.1]: https://github.com/Bascht74/ha-pv-optimizer/compare/V7.2.0...V7.2.1
[V7.2.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V7.1.1...V7.2.0
[V7.1.1]: https://github.com/Bascht74/ha-pv-optimizer/compare/V7.1.0...V7.1.1
[V7.1.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V7.0.0...V7.1.0
[V7.0.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.18.0...V7.0.0
[V6.18.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.17.0...V6.18.0
[V6.17.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.16.1...V6.17.0
[V6.16.1]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.16.0...V6.16.1
[V6.16.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.15.1...V6.16.0
[V6.15.1]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.15.0...V6.15.1
[V6.15.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.14.0...V6.15.0
[V6.14.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.13.0...V6.14.0
[V6.13.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.12.3...V6.13.0
[V6.12.3]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.12.2...V6.12.3
[V6.12.2]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.12.1...V6.12.2
[V6.12.1]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.12.0...V6.12.1
[V6.12.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.11.0...V6.12.0
[V6.11.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.10.0...V6.11.0
[V6.10.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.9.0...V6.10.0
[V6.9.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.8.0...V6.9.0
[V6.8.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.7.0...V6.8.0
[V6.7.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.6.0...V6.7.0
[V6.6.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.5.0...V6.6.0
[V6.5.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.4.0...V6.5.0
[V6.4.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.3.0...V6.4.0
[V6.3.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.2.1...V6.3.0
[V6.2.1]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.2.0...V6.2.1
[V6.2.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.1.2...V6.2.0
[V6.1.2]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.1.1...V6.1.2
[V6.1.1]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.1.0...V6.1.1
[V6.1.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V6.0.0...V6.1.0
[V6.0.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V5.10.3...V6.0.0
[V5.10.3]: https://github.com/Bascht74/ha-pv-optimizer/compare/V5.10.2...V5.10.3
[V5.10.2]: https://github.com/Bascht74/ha-pv-optimizer/compare/V5.10.1...V5.10.2
[V5.10.1]: https://github.com/Bascht74/ha-pv-optimizer/compare/V5.10.0...V5.10.1
[V5.10.0]: https://github.com/Bascht74/ha-pv-optimizer/compare/V5.9.0...V5.10.0
[V5.9.0]: https://github.com/Bascht74/ha-pv-optimizer/releases/tag/V5.9.0
