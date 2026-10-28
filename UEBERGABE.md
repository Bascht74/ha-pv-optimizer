# Übergabe ha-pv-optimizer – Stand 28.10.2026

Diese Datei übergibt das Projekt an eine neue Claude-Sitzung. Sie fasst zusammen, was nicht im
Code, in `CLAUDE.md`, `README.md` oder `CHANGELOG.md` steht: Stand der Anlagen, Entscheidungen,
Regeln des Eigners, Messwerte und offene Punkte. Für Architektur, Prüfliste, Versionsschema und
Log-Konvention gilt weiter `CLAUDE.md`; dort steht nichts doppelt.

Das Repository ist öffentlich. Die drei Anlagen heißen hier nur **DT** (Dachterrasse), **pv** und
**Schuppen** (Schuppen Rechts). Was sich nur mit privaten Daten erklären lässt (Adressen, Zugänge,
Namen), steht nicht hier. Uhrzeiten: bis 25.10.2026 MESZ, seitdem MEZ (UTC+1).

---

## 1 Ziel und Stand

**Ziel.** Ein einziger Home-Assistant-Blueprint (`PV-Ladesteuerung.yaml`) steuert je Anlage einen
Deye-Hybridwechselrichter mit Batterie: Die Batterie wird gedrosselt so geladen, dass sie erst
spät am Tag voll ist; Einspeisespitzen werden in Batterie und Warmwasser gekappt; nachts hält eine
Entlade-Untergrenze nur so viel zurück, wie die nächsten Tage wieder auffüllen. Nie Netzladung,
fester Tarif. Jede Entscheidung ist über Logbuch und Diagnose-Aufzeichnung nachrechenbar.

**Was funktioniert (belegt durch die Sichtung aller drei Anlagen bis 16.10. 19:00):**

- Alle drei Anlagen laufen mit dem Blueprint. Im Nachspiel jedes aufgezeichneten Laufs traf der
  Blueprint dieselbe Entscheidung wie an der Anlage; kein Fehlentscheid gefunden.
- Von 196 Registerwerten, die der Blueprint seit V7.1.1 schreiben wollte, kamen 192 genau so am
  Wechselrichter an (meist nach 1 s); die vier fehlenden hat er selbst nachgeschrieben.
- Das Halten der Untergrenze hat seit 07.10. netto etwa 0 € gekostet (Annahme 30 ct Bezug /
  8 ct Einspeisung). Keine andere Untergrenze oder Ladestrategie hätte seit 08.10. eine kWh
  Einspeisung vermieden.
- Feine Zählung des Hausverbrauchs (Riemann über die Deye-Lastleistung statt Deye-Tageszähler)
  läuft laut Aufzeichnung seit 12.10. an allen drei Anlagen.
- Wochenablage der Aufzeichnung lief am 12.10. an allen drei Anlagen.
- Tests: 409 bestanden, 10 übersprungen (ohne lokale Aufzeichnung); CI auf `main` grün.

**Was nicht oder noch nicht belegt ist:**

- V7.3.0 bis V7.5.1 sind an keiner Anlage mit Daten geprüft (erste Vollladung mit Puffer,
  Nachholen nach Neustart, Warmwasser-Boost an pv). Sichtung steht aus, siehe offene Punkte.
- Schuppen: evcc und Blueprint arbeiten gegeneinander (Kona lädt im Stop-and-go aus dem Netz),
  das Halten für die fällige Vollladung lief drei Nächte aus dem Netz. Entscheidungen offen.
- Temperaturkorrektur des Verbrauchsprofils: nur vorbereitet (Aufzeichnung), nicht gebaut.
- Kompressor-Sperre (Prio 3): an keiner Anlage wirksam, absichtlich (siehe Entscheidungen).

**Stand je Anlage (zuletzt belegt):**

| | DT | pv | Schuppen |
|---|---|---|---|
| Blueprint-Version | V7.2.1 belegt (16.10.), V7.4.0 noch nicht importiert, heute unbekannt | V7.5.0 seit 17.10. 16:35 MESZ | V7.4.0 seit 17.10. 01:38 UTC |
| Batterie | 2 × 314 Ah = 628 Ah | 2 × 200 Ah = 400 Ah (2 × 10 kWh) | 985 Ah (Wert am Deye), Master + Slave parallel |
| Max. Ladestrom | 300 A (Register nimmt nicht mehr) | 200 A | 210 A |
| WR-Eigenverbrauch (Feld) | 90 W | 120 W | 170 W |
| Mindest-/Ziel-Ladestand Entlade-Planung | 20 / 50 | 20 / 50 | 20 / 50 |
| Notstrom-Zeitraum | 48 h (Vorgabe) | 36 h | nicht festgehalten |
| Schatten-BMS-Feld | leer | belegt (ESPHome-Batteriemonitor) | nicht festgehalten |
| Wärmepumpe | Viessmann Vitocal (ViCare), Warmwasser-Boost aktiv, heizt seit ~07.10. | Vaillant aroTHERM (myPyllant), Boost seit 17.10. aktiv | Boost aus |
| Einspeisung | ja, Grenze 6600 W, Peak-Schwelle 6500 W, Boost-Schwelle 6400 W | ja, kein Peak-Shaving | derzeit nein (später bis 60 %) |
| Wallbox | nur Test-Wallbox in evcc | nur Test-Wallbox in evcc | zwei Ladepunkte (Tesla links, Kona rechts) |

Am Schuppen läuft daneben eine Sungrow-Anlage (Süd/West) mit Volleinspeisung; sie gehört nicht zur
Steuerung.

---

## 2 Aufbau

### Dateien

| Datei | Aufgabe |
|---|---|
| `PV-Ladesteuerung.yaml` | Der Blueprint (`domain: automation`, `mode: queued`, `max: 20`, 600 Traces). Einzige Datei, die an den Anlagen läuft. |
| `pv-steuerung.yaml_` | Vorlage für das Helfer-Package je Anlage (Helfer, Timer, Halbstundenzähler, Riemann-Summe, Eingriffs-Sensor, `rest_command`, `shell_command`). Fünf `<HIER EINTRAGEN>`-Stellen. |
| `CHANGELOG.md` | Keep a Changelog, eine Sektion je Version; der Release-Workflow nimmt sie als Release-Notes. |
| `CLAUDE.md` | Arbeitsregeln, Prüfliste (14 Punkte), Versionsschema, Log-Konvention, Architektur. |
| `README.md` | Nutzerdoku: Funktionen, Installation, Logbuch, Aufzeichnung. |
| `tests/ha_jinja.py` | Rendert die `variables:`-Kette außerhalb von Home Assistant. |
| `tests/conftest.py` | Szenarien, Aufzeichnungs-Loader (`szenario_aus_aufzeichnung`), unabhängige Referenzen `plan_referenz`, `reserve_referenz`. |
| `tests/kaskade.py` | Spielt den `choose:`-Teil nach: welcher Zweig gewinnt, was er schreibt. |
| `tests/test_struktur.py` | Mechanische Prüfungen (Duplikate, `!input`, Klammern, Version, CHANGELOG). |
| `tests/test_rechnung.py` | Rechen-Regressionen mit handgerechneten Erwartungswerten. |
| `tests/test_kaskade.py` | Je Zweig ein Szenario; Abdeckungstest liest die Zweige aus dem Blueprint. |
| `tests/test_aufzeichnung.py` | Schickt lokale Aufzeichnungen durch die Kette; ohne Datei übersprungen. |
| `tests/fixtures/` | Nur README im Repo; `*.jsonl` sind private Standortdaten (gitignored). |
| `.github/workflows/check.yml` | `pytest -q` bei jedem Push auf `main` und jedem PR. |
| `.github/workflows/release.yml` | Release von Hand (`workflow_dispatch` auf `main`): Tests, Version aus `blueprint.name`, CHANGELOG-Sektion, Tag + Release; Eingabe `ersetzen` für Nachträge. |
| `.github/pull_request_template.md` | PR-Checkliste = Prüfliste in Kurzform. |

### Abhängigkeiten

- **Home Assistant** (an den Anlagen 2026.10.x; an pv unbekannt). Ab 2026.10.0 fängt
  `continue_on_error` auch rohe Fehler einer Integration (wichtig für myPyllant).
- **Deye-Wechselrichter** über die Solarman-Modbus-Integration (ha-solarman): `number`-Entitäten für
  max. Ladestrom, sechs ToU-Min-SOC-Register, optional Abschalt-SOC; Sensoren für SOC,
  Batterie-/Netz-/Lastleistung, Tageszähler. Betriebsart „Last zuerst“, ToU auf „Capacity“.
- **Solcast PV Forecast** (HACS): je Dachfläche Sensoren „heute“ (mit `detailedForecast`),
  „morgen“, „Tag 3“, „Tag 4“. Einzige PV-Prognose.
- **File-Integration** (Notify-Entität `notify.pv_optimizer_aufzeichnung`, nur über die Oberfläche
  anlegbar) plus `allowlist_external_dirs` in `configuration.yaml` für die Aufzeichnung.
- **evcc** (optional): „Charge Remaining Energy“, „angesteckt“, Utility-Meter über „Charge Total
  Import“; evcc-Optimizer-Add-on optional als reine Zweitmeinung (`rest_command`).
- **Wärmepumpe** (optional): `water_heater`, Temperatursensor, Einmal-Ladung als `button` oder
  `switch`, optional Ziel- und Hysterese-`number`.
- **Wetter** (optional): `weather`-Entitäten (Open-Meteo, DWD, met.no) nur für die Aufzeichnung.
- `sun.sun`, `zone.home` (Breitengrad für die Untergangsschätzung beim Nachholen).
- **Tarif:** fest. Preise unbekannt; Rechnungen nehmen 30 ct Bezug / 8 ct Einspeisung an.
- Tests: Python 3.12, `jinja2`, `pyyaml`, `pytest` (`requirements-dev.txt`).

### Erwartete Entitäten (Blueprint-Felder)

Pflicht heißt: Die Startprüfung nennt das Feld im Logbuch und stoppt den Lauf, solange es fehlt.
Jedes Entity-Feld hat `default: ""` bzw. `[]` (siehe `CLAUDE.md`).

| Sektion | Pflicht | Optional |
|---|---|---|
| 1 Batterie | Ladezustand SOC (Wert des Wechselrichters), Batterie-Leistung, Batteriekapazität gesamt (Ah, > 0) | Schatten-BMS-SOC, Zähler „insgesamt geladen“ |
| 2 Wechselrichter | max. Ladestrom (`number`), ToU-Programm 1–6 Min-SOC (`number`) | Abschalt-Ladestand bei Netzausfall |
| 3 Netz/PV/Verbrauch | Netz-Leistung, Netz-Einspeisung heute, PV-Erzeugung heute (Liste), Hausverbrauch halbstündlich (Liste) | Notstromlast halbstündlich, Außentemperatur, Wetter-Entitäten |
| 4 Solcast | Prognose heute (Liste) | morgen, Tag 3, Tag 4 (ohne „morgen“ keine Entlade-Planung) |
| 5 Helfer | Logbuch-Anker, Batterie heute voll, höchster SOC heute, Speicherverlust gesamt, offener Verlust-Kandidat, Verbrauchsprofil (JSON), Eingriffsdauer, drei Timer (Peak-Hold, Anlaufphase, WP-Laufzeit) | Lade-Modus, 100-%-Tage-Liste, Blockade beendet, Netzbezug beim Halten, Temperatur- und Notstromprofil (JSON) |
| 7 Wärmepumpe | nur mit `wp_boost_aktiv`: Warmwasserspeicher, Warmwasser-Temperatur, Einmal-Ladung | Ziel-/Hysterese-`number`, Kompressor-Sensor |
| 9 Wallbox | – | Wallbox-Ladung halbstündlich, offener Ladebedarf, angesteckt, Optimizer-Adresse |

Die Helfer legt das Package an (`input_boolean`, `input_select` Lade-Modus ohne `initial:`,
`input_text` für JSON-Profile und 100-%-Liste, `input_number`, `timer` mit `restore`,
`utility_meter` ohne `cycle:`, Riemann-Summe der Hauslast, Binärsensor „Ladesteuerung Eingriff
Aktiv“ mit history_stats). Der Maximalwert im Eingriffs-Sensor muss dem Feld „Maximaler
Ladestrom“ entsprechen, sonst misst die Eingriffsdauer die Tageslichtdauer.

### Ablauf in einem Satz je Teil

Fester 5-Minuten-Lauf mit Prioritätskaskade (Prio 1 Fall B, 2 Wärmepumpen-Anlaufsperre,
3 Kompressor-Sperre, 4 Peak-Shaving, 5 Morgen-Blockade, 6 dynamisches Fertigladen, 7 Notbetrieb
ohne Ladestand), Warmwasser-Gruppe (Start/Ende/Watchdog/Schalter aus), halbstündlicher
Profil-Lauf (`update_json`), Wartung 23:58, Abrechnung und Prüfung bei Sonnenuntergang, stündliche
Optimizer-Zweitmeinung (Minute 12), Montags-Ablage, Nachholen nach Neustart. Einzelheiten:
`CLAUDE.md`, Abschnitt „Blueprint architecture“.

---

## 3 Installieren, testen, prüfen

**An einer Anlage:** `README.md`, Abschnitt Installation (Package aus der Vorlage, Blueprint über
die Rohdatei-URL von `main` importieren, Automation anlegen). Updates = erneut importieren;
GitHub liefert bis zu 5 Minuten aus dem Cache; in der Automation gesetzte Werte überdecken neue
Vorgaben.

**Lokal:**

```bash
pip install -r requirements-dev.txt
pytest -q            # erwartet: 409 passed, 10 skipped ohne Aufzeichnungen
python3 -m pytest -q # falls „pytest“ zu einem anderen Python gehört
```

**Mit echten Daten:** Aufzeichnung (`/config/pv_optimizer/aufzeichnung.jsonl`, wöchentlich
abgelegt) nach `tests/fixtures/<standort>_<von>_bis_<bis>.jsonl` legen, Standort `dachterrasse`,
`pv` oder `schuppen`. Die standortbezogenen Tests suchen `<standort>_20*.jsonl`; ein anderer Name
überspringt sie still. Stärkste Analyse: jeden Lauf mit `szenario_aus_aufzeichnung` und
`kaskade.zweig_und_aktionen` nachspielen und gegen Register und Logbuch halten. Zeitzonen:
Aufzeichnung lokale Zeit mit Offset, `last_changed` UTC.

**CI:** `Prüfungen` läuft bei jedem Push auf `main` und jedem PR. **Release:** Workflow `Release`
auf `main` mit der Version als Eingabe; Tags lassen sich aus Sitzungen nicht pushen.
Release-Reihenfolge und Prüfliste: `CLAUDE.md`. Vor jedem Release Release-Text gegen `git diff`
und Datum prüfen (bis V7.0.0 fand diese Prüfung in fünf Releases in Folge etwas).

---

## 4 Branches und Pull Requests (Stand 28.10.2026)

Kein offener PR. Jeder Branch auf GitHub ist inhaltlich in `main` enthalten; lokal lag nichts
Ungesichertes. Fehlen tut keinem Branch etwas; alle außer `main` und diesem können auf Wort des
Eigners gelöscht werden.

| Branch | PR | Stand |
|---|---|---|
| `main` | – | V7.5.1, veröffentlicht 17.10. (Tag `V7.5.1`), CI grün |
| `uebergabe-2026-10-28` | keiner (gewollt) | diese Datei |
| `claude/project-thread-yzhzx6` | #91 | gemergt (CHANGELOG V7.5.1) |
| `claude/rundung-hoechster-ladestand-g2cmag` | #90 | gemergt (V7.5.1) |
| `claude/wp-boost-switch-pv-k03bwg` | #87, #88, #89 | gemergt (V7.5.0) |
| `claude/project-thread-h7v4so` | #84, #85, #86 | gemergt (V7.3.0, V7.4.0) |
| `claude/project-thread-8gjodx` | #81, #82, #83 | gemergt (V7.2.0, V7.2.1); 1 Commit nicht in der Historie, patchgleich in `main` |
| `claude/project-thread-1aziu8` | #80 | gemergt (Vorlage) |
| `claude/project-thread-627lem` | #75, #77, #79 | gemergt (V7.1.x) |
| `claude/project-thread-oul1we` | #78 | gemergt (CHANGELOG V7.1.0) |
| `claude/project-thread-i17y5x` | #76 | gemergt (Vorlage) |
| `claude/project-thread-02ejv4` | #74 | gemergt (V7.0.0-Nachtrag, Release `ersetzen`) |
| `claude/project-thread-i1mh77` | #66, #68, #73 | gemergt |
| `claude/project-thread-dlqxov` | #72 | gemergt (V7.0.0) |
| `claude/project-thread-9vguql` | #71 | gemergt (CHANGELOG V7.0.0) |
| `claude/project-thread-l9viqb` | #58, #59, #64, #70 | gemergt |
| `claude/project-thread-dxvz8o` | #69 | gemergt (V7.0.0) |
| `claude/balancing-entfernen-cyr8ts` | #67 | gemergt (V7.0.0) |
| `claude/release-v6-17-0-uybxwk` | #65 | gemergt |
| `claude/pruefung-v6-16-0-erster-tag-4s01j9` | #60, #61, #62 | gemergt; 1 Commit patchgleich in `main` |
| `claude/project-thread-btv541` | #56, #57 | gemergt; 1 Commit patchgleich |
| `claude/project-thread-5124by` | #55 | gemergt; 1 Commit patchgleich |
| `claude/project-thread-qr9eal` | #54 | gemergt; 1 Commit patchgleich |
| `claude/project-thread-kjfqop` | #53 | gemergt; 1 Commit patchgleich |
| `claude/project-thread-m8gtqx` | #52 | per Squash gemergt; 6 Commits nicht in der Historie, Inhalt in `main` (Diff = PR, +215/−8) |
| `claude/project-thread-8gieey` | #51 | gemergt; 1 Commit patchgleich |
| `claude/project-thread-5kb89n` | #49 | per Squash gemergt; Inhalt in `main` (+46/−12) |
| `claude/schatten-bms-soc-0ngtjb` | #40 | per Squash gemergt; Inhalt in `main` (+253/−23) |
| `claude/project-thread-f4sjbg` | #38 | gemergt; 2 Commits patchgleich |
| `dev` | – | alte Entwicklungslinie bis V6.12.3 (20.09.); 1 Commit patchgleich in `main` |

Geschlossen ohne Merge: #41 (Hilfetexte; Wortlaut ging in #42 mit). #63 kam von einem inzwischen
gelöschten Branch und ist gemergt.

---

## 5 Getroffene Entscheidungen (mit Grund)

Nicht erneut vorschlagen, außer neue Daten widersprechen.

| Entscheidung | Grund |
|---|---|
| Fester Tarif, nie Netzladung; Winter-Halten ohne Netzladung gewollt | Tarif ist fest; Halten verschiebt bei festem Preis nur, spart aber nie Bezug, darum nur so viel halten, wie die nächsten Tage auffüllen. |
| Zellausgleich restlos entfernt, „voll“ = 99 % (V7.0.0) | Das BMS regelt oben selbst. Nie wieder einbauen. |
| Vollladung nach 9 Tagen ohne Vollladung behalten, Ziel 100 % plus Puffer 5…20 Punkte (V7.3.0) | Abgerundet verfehlt ein Tag knapp unter Prognose die Vollladung; der Puffer wächst je weiterem Tag. |
| Keine Spannungs-Schreibvorgänge (V6.13.0), keine Temperatur-Ladebegrenzung (V7.0.0) | Das BMS sperrt unter 0 °C selbst; Frost nur über BMS. |
| Kompressor-Sperre (Prio 3) bleibt als toter Zweig im Blueprint; Feld bleibt an allen Anlagen leer | Wort des Eigners („wir aktivieren was irgendwann“). Drei Befunde dagegen: ViCare-Sensor 10 min verzögert, 11 min Nachhalten, und bei „Last zuerst“ schiebt 0 A den Rest ins Netz statt in die Batterie. Nie löschen, Aktivieren nie ungefragt vorschlagen; wenn er aktivieren will, zuerst diese drei Befunde nennen. |
| Winter-Halten Stufe 1 (Mindest 20 / Ziel 50) an allen drei Anlagen | Tabelle mit 240 simulierten Wintern: spart ~7 € je Anlage und Winter gegenüber 50/90; Stufe 2 brächte nur 0,4–1,5 € mehr. |
| Notstrom-Zeitraum als Feld, Vorgabe 48 h; pv 36 h | Wunsch des Eigners; die Reserve endet ohnehin, wo die Sonne reicht. |
| Notstromreserve nimmt den Abschalt-SOC ohne SOC-Versatz (V7.0.0) | Das BMS an pv hält seinen gemeldeten Stand bis die Zellspannung fällt; nur zurückdrehen, wenn eine Nacht unter 30 % ein frühes Abschalten zeigt. |
| Schatten-BMS-Feld bleibt (pv) | Echte zweite Messung; der Deye-SOC an pv weicht oberhalb ~80 % bis 28 Punkte ab. Abschalt-SOC am Deye nie senken, nicht auf Spannungsbetrieb. |
| Solcast-Ausfall ohne Absicherung | Wort des Eigners („ist dann so“). |
| Solcast-Mischung P50/P10 nicht ändern | Mischung lag an DT im Oktober nur 4 % über dem Ertrag. |
| Prognosevertrauen 24–72 h erst nach Oktober bewerten | Zu wenig Daten im September. |
| Traces 600; Git-Historie nicht umschreiben | Wort des Eigners. |
| Peak-Shaving-Auswertung erst nächstes Jahr; an pv gibt es kein Peak-Shaving | Herbst ohne Spitzen; Einspeisegrenze am Netzanschluss, Energie über der Grenze ist geschenkt. |
| evcc-Optimizer-Vergleich nicht von sich aus neu auswerten | Drei Zeiträume ausgewertet, nie besser; bei festem Tarif nicht zu erwarten. |
| Warmwasser-Boost-Energie bleibt im Hausprofil (DT) | Bewertet, Wirkung klein. |
| DT: Ziel PV 59 °C, Hysterese PV 10 K, Strom je Ladung 4,9 kWh | Gemessen 4,9 kWh je Ladung; Hysterese 10 spart 10–24 % Energie und halbiert die Verdichterstarts; ein niedrigeres Ziel spart nur proportional. |
| pv-Wärmepumpe: Zeitfenster bleibt, Boost-Schwelle 11 800 W bleibt | Legionellenschutz; nur das Tag-Tor startet dort. |
| Keine Input-Felder für reine Diagnose | Jedes Feld kostet Handarbeit je Anlage; nur Felder, die eine Steuerentscheidung tragen. |
| Versionsstufe nach Aufwand der Instanz, nicht nach Diff | Entferntes Feld ohne Wirkung = MINOR (steht in `CLAUDE.md`). |
| Hausverbrauch über Riemann der Lastleistung im Package | Deye-kWh-Register springen nur alle 10 min in 0,1-kWh-Stufen. |
| „PV Power Geglättet“ bleibt an den Anlagen | Nur Dashboard; der Blueprint liest sie nicht. |
| Tests rechnen an einem neutralen Ort | Nie echte Standortkoordinaten ins Repo. |
| Drei Anlagen gleich halten | Ausnahme: Warmwasser-Konfiguration je Anlage. |
| Schuppen: Nilan-Heizung im Energie-Dashboard als Gas; Emulator-Offset −180 W | Entscheidungen des Eigners (Grund nicht festgehalten). |

Verworfen, nicht erneut vorschlagen: Prognose nur bei Änderung aufzeichnen, 10-A-Schwelle Fall B,
Absenkregel beim Peak-Shaving (damals Prio 5; schwingt), Klemmung auf Register-Maximum, eigenes Wochentagsprofil, gestaffelte
ToU-Werte, Erhaltungsspannung als Diagnosefeld.

---

## 6 Regeln und Vorlieben des Eigners

Ergänzend zu `CLAUDE.md`; wo beides abweicht, gilt diese Liste.

**Gespräch**

- Deutsch. Er liest keinen Code: Reviews und Erklärungen in Prosa. Trotzdem fertige Codeblöcke
  zum Kopieren und Schritt-für-Schritt-Anleitungen im Gespräch ausschreiben, nie nur auf eine
  Datei verweisen. Vergleiche als Tabelle.
- Jede Frage an ihn steht im Gespräch selbst, nummeriert, mit Wortoptionen und markierter
  Empfehlung, so dass „1 ja, 2 C“ als Antwort reicht. Entscheidungslisten gern als bearbeitbare
  Tabelle mit Empfehlungsspalte.
- Unsicheres klar kennzeichnen, nichts erfinden; Recherche an Primärquellen.
- „-->“ vor einem Satz heißt Widerspruch und gilt. Nachrichten kommen manchmal in zwei Teilen:
  kurz warten, lange Nachrichten erst ganz lesen. Schickt er Dateien in mehreren Nachrichten mit
  „Warte damit“: quittieren und den Auftrag abwarten. „Mach weiter.“ auf eine Bitte um
  Screenshots heißt: ohne sie weitermachen.
- Nachfassen höchstens zweimal; Punkte, die bei ihm liegen, nicht ungefragt nachfassen. Pausen
  respektieren.
- Lange Läufe: zuerst liefern, was geht.
- Optionale Befunde benennen, nicht ungefragt bauen. Ein Vorschlag darf sterben.
- Schickt er nur ein Artefakt (YAML, Screenshot): gegen den bekannten Stand prüfen. Nach einem
  Reimport die bereinigte Automation als YAML-Codeblock liefern.
- An pv nie „Nullregelung“ schreiben (pv speist ein).

**Git und Release**

- Branch, PR und Merge nach `main` ohne Rückfrage (geht der Commit-Rückfrage in `CLAUDE.md` vor).
- Release nur auf sein Wort; die Versionsnummer entscheidet er, nach Art der Änderung. Nummer
  vorschlagen und begründen statt fragen. Nach dem Release in Prosa sagen, was sich ändert und ob
  er etwas tun muss.
- Eine Version, die noch keine Anlage importiert hat, nimmt Nachträge unter derselben Nummer auf
  (`ersetzen`); ist das nicht sicher feststellbar, neue Nummer.
- Änderungen nur an `tests/`: ohne Versionssprung, ohne CHANGELOG-Sektion.
- Nie Zugangsdaten, Schlüssel, Koordinaten oder andere private Daten ins Repo.
- Prüf-Agenten nur lesend starten; ein Agent mit Schreibrechten hat einmal die Arbeitsdatei
  verändert. Vor jedem Commit `git diff` lesen.

**Arbeit an den Anlagen**

- Schreiben in Home Assistant ist eine Produktivänderung: nur auf sein ausdrückliches Wort.
- Schuppen: lieber selbst machen als anleiten (Package, Konfig prüfen, Neustart). Was der
  HA-Connector nicht kann (z. B. `.storage`): Befehle fürs SSH-Add-on mit Prüf-`grep`,
  `ha core stop`, Backup, `sed`, `ha core start`.
- DT und pv sind aus der Cloud nicht erreichbar; dort Anleitungen. Template-Sensoren immer unter
  `template:` (`- sensor:`), nie unter `sensor:`, und als vollständige Datei liefern.
- Allowlist der Aufzeichnung in `configuration.yaml`, nie im Package.
- Die VS-Code-Warnung „DisallowedExtraPropWarning“ an `triggers:`/`variables:` im `template:`-Block
  ist ein veraltetes Editor-Schema; nicht erneut untersuchen.
- Effort-Stufe und Modell wählt er selbst.

---

## 7 Bekannte Fehler und Grenzen

| Befund | Wirkung | Stand |
|---|---|---|
| Kompressor-Sperre (Prio 3) ohne Sensor tot | keine | gewollt |
| `wp_boost_startet_gleich` liest `ww_tag_frei` statt `ww_tag_start` (Reihenfolge: `blockade_aktiv` liest es) | Kann einen Peak-Timer-Start unterdrücken, wenn das Tag-Tor frei ist, der Batteriepuffer aber fehlt | latent, an keiner Anlage wirksam (Stand 17.10.) |
| Nachholen nach Neustart (V7.4.0): Ist der erste Lauf selbst ein fester Termin, laufen früher verpasste dahinter; Neustart innerhalb 15 s nach einem Sonnenuntergangs-Termin verliert ihn; nach Absturz kann ein Lauf doppelt kommen; Sonnenuntergang nur am selben Tag, Halbstundenläufe nie | selten | benannt, nicht gebaut |
| Entladestoß direkt nach Ladeende (Restrisiko der Regel „Untergrenze beim Laden nicht anheben“) | nicht beziffert | benannt, nicht gebaut |
| Notbetrieb ohne Ladestand: springt der Sensor schneller als 5 min zwischen ungültigen Werten, startet die Wartezeit neu, keine Warnung | Strom bleibt stehen | ohne Helfer nicht lösbar |
| Verlustbuchung in einer Haltenacht ohne Entladung möglich | 0 Fälle mit V7.3.0 in 61 Abenden | nur Anzeige |
| Abregelungs-Meldung kann übertreiben (Arm „heute schon voll“, Batterie entlädt längst) | nur Meldung | bekannt |
| Warmwasser-Boost kann vor dem Verdichterstart als beendet gelten, wenn die Einspeisung an der Grenze steht (Ladung endet ~52 statt 59 °C) | Sommerfall | benannt, nicht gebaut |
| Schuppen: Verlustzähler sieht abgeregelte PV nicht (keine Einspeisung, Buchung auf Tageseinspeisung begrenzt) | Verlust unterschätzt | gilt bis zur Einspeisung |
| DT: Eingriffs-Sensor zählt nach Sonnenuntergang weiter | nur Tor des Abendhinweises „nicht voll“ | Stand 25.09. |
| Unbelegt: dass die ToU-Untergrenze im Inselbetrieb nicht gilt (Deye-Doku); die Notstromreserve baut darauf | – | nur ein Test klärt es |
| Netz-Sensor liefert vereinzelte Ausreißer (z. B. −6790 W für 2 s) | Auswertungen: Läufe mit negativer Hauslast verwerfen | Filter bei jeder Spitzenauswertung |
| Schuppen 08.10.: Halbstundenzähler sprangen ohne Neustart auf den Stand vor dem Nullen zurück | einmalig | Ursache unbekannt |
| Halte-Meldung rundet den Ladestand kaufmännisch, der Tageshöchststand wird abgerundet; `speicherverlust_gesamt` an pv mit langen Nachkommastellen | Anzeige | benannt, siehe offene Punkte |

---

## 8 Messwerte, auf die sich Entscheidungen stützen

- **Deye-Energiezähler** aktualisieren nur alle 10 min in fester Phase, Stufe 0,1 kWh; Leistung alle
  ~5 s. Kein Energieregister für den Notstromausgang, nur Leistung.
- **DT-Ladestrom-Register** nimmt höchstens 300 A (340 wird nach 26–236 s als 300 zurückgelesen).
- **Warmwasser DT:** 4,9 kWh Strom je Ladung (zwei Schnitte: 4,8 und 5,1 kWh); Verdichter springt
  25–41 min nach dem Auslösen an; Speicher 634,4 l (356,5 l Warmwasser, 277,9 l Heizungspuffer).
  Hysterese 10 statt 5: 10–24 % weniger Energie, halb so viele Starts, Geld im Rauschen.
- **Tag-Tor Warmwasser:** mit 4,9 kWh öffnete die erste Fassung in 9 von 440 Tagläufen (tot);
  nach Korrektur („Batterie puffert den Rest“) 56.
- **Winter-Tabelle 23.09.** (240 Winter, Rechnung): Mehrkosten gegen „immer bis 20 %“ heute 50/90:
  11,2 € (DT) / 10,1 € (pv); Stufe 1: 4,5 / 2,6 €. Für DT veraltet: Haus braucht mit Heizung
  4,7-mal so viel wie angenommen; die Rangfolge der Stufen ändert das nicht.
- **Hauslast:** DT seit ~07.10. 38–76 kWh/Tag (September 7–13), nachts 2–3 kW; je Grad kälter
  ~4,4 kWh/Tag mehr, kältestes Tagesmittel bisher 7,4 °C. pv 11–21 kWh/Tag, Schuppen 27–33 kWh/Tag
  plus Autos 5–39 kWh. pv und Schuppen ohne Heizsignal.
- **Solcast im Oktober** (Anteil der P50, der ankam): DT 76 % (letzte Woche 66 %, morgens und
  spätnachmittags zu hoch), pv 97 %, Schuppen 82 %. Im September an allen Tagen 5–35 % zu hoch.
- **Temperaturkorrektur:** Nenner `21 − T_Mittel` war im September in 40 % der Halbstunden ≤ 0;
  89,6 % der Rohfaktoren lagen außerhalb 0,5–2,0. Wetterquellen im Oktober je Standort nur
  0,04–0,4 K auseinander, Außenfühler untereinander 1,1–1,3 K: Fühlerlage zählt mehr als die Quelle.
- **Halten seit 07.10.:** DT 12,8 kWh mehr Netzbezug, aber 13,4 kWh mehr in der Batterie; pv 0,2 kWh;
  Schuppen 0,6 kWh; Mehr-Einspeisung überall 0.
- **Neustarts:** 65 in der Aufzeichnung bis 16.10., einer verschluckte einen Lauf (Anlass V7.4.0).
- **pv nachts:** Netzleistung beim Entladen −100…+221 W (0,2–0,5 kWh Einspeisung je Nacht); am
  16.10. am Gerät behoben, danach +4…+8 W Bezug (erst vier Läufe gesehen).
- **pv-SOC-Skalen:** Deye-SOC bis 28 Punkte unter dem Schatten-BMS (oberhalb ~80 %, wächst nicht
  über Tage); der Schatten folgt dem Ladezähler konsistent.
- **Schuppen evcc (22.10.):** Nacht zum 21.10. 71 Ladestarts des Kona, 4,8 kWh fast nur Netz.
  Halten für die Vollladung: 19,3 kWh Netzbezug in drei Nächten, am 22.10. nur 95 % erreicht.
  Hausverbrauch ~29 kWh/Tag gegen 19–21 kWh Solcast-Prognose (20.10.). Kona lädt dreiphasig bis
  ~11 kW; 1 kW im Stop-and-go ist evccs Einphasen-Minimum.
- **Optimizer-Vergleich** (drei Zeiträume bis 06.10.): nie besser als der Blueprint.
- **Notbetrieb ohne Ladestand:** 0 Fälle in 878 Läufen; reine Absicherung.

---

## 9 Was nicht im Repo liegt

Aufzeichnungen, Analyseberichte, Referenzkopien der Automationen und Packages je Anlage sowie
Baupläne (Heizungs-Boost) liegen in den Projektdateien der bisherigen Claude-Sitzung, nicht im
Repo, weil sie Standortdaten enthalten. Der Eigner kann sie bereitstellen. Außerhalb des
PV-Themas lief zuletzt noch eine Prüfung einer Sauger-Automation am Schuppen; sie gehört nicht zu
diesem Projekt.

---

## 10 Offene Punkte

`wartet`: „Dich“ = Eigner, „Claude“ = nächste Claude-Sitzung. Werte vom 22.10. (evcc) vor jeder
Änderung neu lesen.

```json
{
  "offene_punkte": [
    {
      "ueberschrift": "Soll am Schuppen in evcc „Fahrzeug Laden unterstützen“ (Autostart aus der Hausbatterie) auf 0, also aus, gestellt werden?",
      "beschreibung": "Seit 20.10. lud der Kona im Stop-and-go aus dem Netz (Nacht zum 21.10.: 71 Starts, 4,8 kWh fast nur Netz). Kette: `select.evcc_buffer_start_soc` steht auf 70 %, die Hausbatterie lag bei 80 % und mehr, also startete evcc das Auto in der Annahme, die Batterie springe ein. Der Blueprint hielt die Batterie aber für die fällige Vollladung (ToU-Untergrenze = Ladestand), der Strom kam aus dem Netz, evcc meldete „Unzureichende PV“, stoppte nach 180 s und startete 60 s später neu. Ob der Deye Batterie abgibt, entscheidet am Schuppen der Blueprint; evcc kann das nicht wissen. Ändern geht per HA-Connector (Produktivänderung, nur auf Wort des Eigners) oder durch den Eigner selbst.",
      "art": "entscheidung",
      "wartet": "Dich",
      "option1": "Ja, auf 0 stellen (Claude per HA-Connector oder der Eigner selbst).",
      "option2": "Nein, bleibt bei 70 %.",
      "empfehlung": "Option 1: beendet Stop-and-go und Netzbezug fürs Auto; oberhalb seiner Mindestladung startet evcc dann nur bei echtem Überschuss.",
      "fertig_wenn": [
        "Aktueller Wert neu gelesen",
        "`select.evcc_buffer_start_soc` steht auf 0, zurückgelesen",
        "Ladeverlauf des Kona zeigt über mehrere Tage keine Serien kurzer Ladestarts mehr"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Soll am Schuppen „Haus hat Priorität“ (`select.evcc_priority_soc`) von 70 auf 20 % sinken, also Auto zuerst?",
      "beschreibung": "Der Schuppen speist derzeit nicht ein; der Deye regelt auf null Einspeisung. evcc sieht Überschuss deshalb nur als Ladeleistung der Hausbatterie, und nur solange diese über „Haus hat Priorität“ steht (aus der evcc-Doku abgeleitet, nicht am Gerät getestet). „Auto erst bei vollem Akku“ geht dort nicht: ein voller Akku lädt nicht, evcc sieht null, der Deye regelt ab. Bei festem Tarif ist es fast gleich, ob PV ins Auto oder in den Akku geht; verloren ist nur abgeregelte PV. 20 % deckt sich mit dem Mindest-Ladestand 20 % im Blueprint, der den offenen Ladebedarf angesteckter Autos ohnehin vor der Batterie einplant.",
      "art": "entscheidung",
      "wartet": "Dich",
      "option1": "Ja, 20 % (Auto zuerst).",
      "option2": "Bleibt bei 70 %.",
      "empfehlung": "Option 1: die einzige Einstellung, mit der die Autos am Schuppen ohne Einspeisung zuverlässig Sonne bekommen.",
      "fertig_wenn": [
        "Wert neu gelesen, auf 20 gesetzt, zurückgelesen",
        "An einem Sonnentag lädt ein angestecktes Auto aus PV, während der Akku über 20 % steht"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Wer stellt am Schuppen die Mindestladung der Autos zwischen 80 % (wenig Sonne) und 65/75 % (Sonne in Sicht) um?",
      "beschreibung": "Mindestladung in evcc heißt: sofort laden bis X %, darüber nur PV bis zum Ladelimit 85 %. Wunsch des Eigners: bei wenig Sonne beide Autos 80 %, bei Sonne Tesla 65 % und Kona 75 %. Weg A: von Hand nach Jahreszeit (bis Ende Februar 80 %, ab März 65/75 %), sofort, ohne Code, ohne Prognose. Weg B (nicht empfohlen): kleine Automation mit Solcast-Tagessummen, zu grob für den Mittagsüberschuss. Weg C: Der Blueprint rechnet aus seiner Halbstunden-Planung (PV, Hausprofil, Vertrauen nach Vorlauf, Ladebedarf der Autos), ob der Überschuss der nächsten Tage für die Autos reicht, und schreibt das in einen Helfer; eine kleine Automation am Schuppen stellt damit `select.evcc_links_min_soc` und `select.evcc_rechts_min_soc`. C braucht ein neues optionales Feld (MINOR; die Wahl von C ist die nötige Zustimmung) und Tests; DT und pv merken nichts. Bis Februar wird auch C fast immer „wenig Sonne“ melden (20.10.: erwarteter Überschuss 3,6–11 kWh). Bei A oder C werden beide Mindestladungen jetzt auf 80 % gesetzt. Hinweis: der Tesla begrenzt sich in seiner App selbst auf 80 %; die 85 % aus evcc erreicht er erst, wenn das Limit dort steigt.",
      "art": "entscheidung",
      "wartet": "Dich",
      "option1": "C: Der Blueprint liefert das Signal, eine Automation stellt evcc; bis dahin A.",
      "option2": "A: von Hand nach Jahreszeit.",
      "empfehlung": "Option 1: dieselbe Rechnung wie für den Akku, und der Blueprint bekommt keinen Schreibzugriff auf evcc; bis C läuft, gilt A.",
      "fertig_wenn": [
        "Beide Mindestladungen stehen auf 80 %, zurückgelesen",
        "Bei C: PR mit optionalem Feld, Tests und CHANGELOG gemergt und veröffentlicht; Automation am Schuppen angelegt und beim ersten Umschalten beobachtet",
        "Bei A: Termin Anfang März zum Zurückstellen auf 65/75 % vereinbart"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Soll ein Auto am Schuppen schnell aus der Hausbatterie laden dürfen, wenn der Akku danach ohnehin wieder voll würde?",
      "beschreibung": "Lohnt nur, wenn am nächsten Tag sonst PV abgeregelt würde: dann schafft das Auto Platz, den die Sonne füllt. Sonst tauscht es bei festem Tarif nur Akku- gegen Netzstrom zum selben Preis. Im Winter tritt der Fall praktisch nicht auf. Mit Einspeisung (später bis 60 %) ändert sich die Rechnung.",
      "art": "entscheidung",
      "wartet": "Dich",
      "option1": "Später: mit Frühjahrsdaten oder nach Freischalten der Einspeisung bewerten.",
      "option2": "Jetzt mitbauen.",
      "empfehlung": "Option 1: erst zählen, wie oft der Fall eintritt (Regel 11 der Prüfliste).",
      "fertig_wenn": [
        "Frühjahrsaufzeichnung zeigt, an wie vielen Tagen PV abgeregelt wurde, während ein Auto angesteckt war",
        "Bauen oder Verwerfen entschieden"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Soll die hängende Automation „EVCC Kona nach Ladestart / Anschließen abfragen“ am Schuppen repariert werden?",
      "beschreibung": "Nebenbefund vom 22.10., nicht Teil des Blueprints: Die Automation wartet am Ende darauf, dass „EVCC Ladeleistung Wallboxen“ den Text „0“ meldet; der Sensor meldet aber „0.0“. Der Lauf hängt bis zur Zeitgrenze von 12 h, jeder neue Ladestart wird als „bereits aktiv“ abgewiesen, der Kona wird höchstens alle 12 h abgefragt. Abhilfe: numerisch vergleichen (z. B. Wert unter 0,1) statt Text.",
      "art": "entscheidung",
      "wartet": "Dich",
      "option1": "Ja, Claude ändert die Bedingung per HA-Connector.",
      "option2": "So lassen oder der Eigner ändert selbst.",
      "empfehlung": "Option 1: kleine, umkehrbare Änderung; sonst kennt evcc den Ladestand des Kona nur alle 12 h.",
      "fertig_wenn": [
        "Bedingung vergleicht numerisch, Automation neu geladen",
        "Beim nächsten Ladestart endet der Lauf nach dem Ladeende statt nach 12 h (Trace)"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Am Schuppen hat das Halten für die fällige Vollladung drei Nächte Netzbezug gekostet; Kosten und Nutzen sind noch nicht ausgewertet.",
      "beschreibung": "Nebenbefund vom 22.10.: Der Blueprint hielt den Akku spätestens ab der Nacht zum 20.10., weil er seit 10.10. nicht voll war (Vollladung nach 9 Tagen fällig, Ziel 100 % plus Puffer). Drei Nächte lief das Haus aus dem Netz (19,3 kWh beim Halten), am 22.10. kam der Akku mit voller Ladeleistung nur auf 95 %. Bei ~29 kWh Hausverbrauch und ~20 kWh Prognose am Tag kann ein Volltag im Winter lange ausbleiben. Bei festem Tarif kostet Halten erst, wenn am Volltag mehr abgeregelt wird als Platz frei war; der Schuppen speist nicht ein, abgeregelte PV sieht der Verlustzähler nicht. Das Halten löst außerdem den evcc-Autostart aus (siehe erste Frage). Voraussetzung: der Eigner stellt die Aufzeichnung des Schuppens ab 17.10. bereit.",
      "art": "hinweis",
      "wartet": "Claude",
      "fertig_wenn": [
        "Haltenächte, Netzbezug beim Halten und Volltage seit 20.10. ausgezählt",
        "Dem Eigner mit Zahlen vorgelegt: so lassen oder Änderung mit Versionsstufe"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "V7.5.1 an DT und pv neu importieren.",
      "beschreibung": "Zuletzt belegt: pv V7.5.0 seit 17.10. (mit aktivem Warmwasser-Boost), DT V7.2.1 (16.10.), dort V7.4.0 noch nicht importiert. Blueprint erneut von der Rohdatei-URL auf `main` importieren (GitHub-Cache bis 5 min). Kein neues Pflichtfeld seit V7.0.0; gesetzte Werte in der Automation überdecken neue Vorgaben.",
      "art": "aufgabe",
      "wartet": "Dich",
      "fertig_wenn": [
        "Logbuch-Meldungen an DT und pv beginnen mit [V7.5.1",
        "Aufzeichnung zeigt V7.5.1, Startprüfung meldet kein fehlendes Pflichtfeld"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Soll Claude V7.5.1 am Schuppen per HA-Connector einspielen?",
      "beschreibung": "Der Schuppen läuft V7.4.0 seit 17.10. V7.5.0 betrifft nur den Warmwasser-Boost (dort aus), V7.5.1 rundet den höchsten Tages-Ladestand auf 0,1 ab. Kein neues Feld. Vorgehen: Blueprint-Import mit Überschreiben, Automation neu laden, bei Bedarf Neustart, danach die installierte Datei auf [V7.5.1] prüfen (HA formatiert die Datei um). Produktivänderung, nur auf Wort des Eigners.",
      "art": "entscheidung",
      "wartet": "Dich",
      "option1": "Ja, Claude spielt V7.5.1 per Connector ein.",
      "option2": "Nein, Schuppen bleibt auf V7.4.0 oder der Eigner importiert selbst.",
      "empfehlung": "Option 1: hält die drei Anlagen auf demselben Stand; die Änderungen wirken am Schuppen kaum, das Risiko ist gering.",
      "fertig_wenn": [
        "Installierte Blueprint-Datei trägt [V7.5.1]",
        "Erste Läufe ohne Fehler, Logbuch mit [V7.5.1"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Am Schuppen Batterie- und Netzleistung auf Sensoren umstellen, die beide Wechselrichter erfassen.",
      "beschreibung": "Stand 16.10. (Wort des Eigners): Die Felder „Batterie-Leistung (W)“ und „Netz-Leistung (W)“ der Schuppen-Automation liefern nur den Master; die Umstellung war fürs Wochenende 17./18.10. geplant, Ergebnis unbekannt. Bisher 0 geänderte Entscheidungen; wichtig für Peak-Shaving und für Auswertungen (Hauslast = PV + Batterie + Netz).",
      "art": "aufgabe",
      "wartet": "Dich",
      "fertig_wenn": [
        "Beide Felder zeigen Werte, die beide Wechselrichter umfassen",
        "Nächste Sichtung findet eine plausible Hauslast in der Aufzeichnung"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "An DT und pv die ausgelieferten Package-Nacharbeiten abschließen.",
      "beschreibung": "Ausgeliefert, Erledigung nicht bestätigt: Logbuch-Helfer umbenennen (Anzeigename „Logbuch“), Effizienz-Sensoren fürs Dashboard (unter `template:` mit `- sensor:`), Balancing-Reste löschen (Timer `zellausgleich_nachlauf`, Option `top_balancing` im Lade-Modus; erst nach dem Reimport, sonst bricht eine alte Startprüfung ab), evcc-Solcast-Sensor. Fertige Packages je Anlage liegen in den Projektdateien.",
      "art": "aufgabe",
      "wartet": "Dich",
      "fertig_wenn": [
        "Eigner bestätigt jeden der vier Punkte oder verwirft ihn"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "An DT und pv prüfen, ob die alte Package-Automation „PV-Optimizer: Aufzeichnung wochenweise ablegen“ gelöscht ist.",
      "beschreibung": "Seit V7.2.0 legt der Blueprint die Aufzeichnung montags um 00:00:30 selbst ab; das Package behält nur den `shell_command`. Bleibt die alte Automation stehen, versuchen zwei Läufe dieselbe Ablage. Laut Aufzeichnung lief die Wochenablage am 12.10. an beiden Anlagen.",
      "art": "aufgabe",
      "wartet": "Dich",
      "fertig_wenn": [
        "Alte Automation existiert an DT und pv nicht mehr",
        "Montags genau eine Wochenablage je Anlage"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Sunsynk-Karte an DT und pv (Heizungs-Last, Solcast-Restprognose): Stand klären.",
      "beschreibung": "Dashboard-Anpassung, unabhängig vom Blueprint; ausgeliefert, Stand unbekannt.",
      "art": "aufgabe",
      "wartet": "Dich",
      "fertig_wenn": [
        "Eigner bestätigt erledigt oder verworfen"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Ursache der Ausfälle der Deye-Anbindung an DT prüfen.",
      "beschreibung": "Geladene Gesamtenergie und Ladestrom-Register waren 02.10. ~12:30–24:00, 04.10. ~11:00–12:30 und ab 05.10. ~15:30 (am 06.10. 09:30 noch) „nicht verfügbar“; davor 12 Tage ohne Ausfall, an pv nie. Der Blueprint verhält sich dabei richtig (Lauf bricht ab, Tagesreset liegt vor dem Deye-Retry). Prüfen kann nur der Eigner an Gerät und Logger.",
      "art": "aufgabe",
      "wartet": "Dich",
      "fertig_wenn": [
        "Ursache gefunden und behoben, oder zwei Wochen Aufzeichnung ohne Ausfall"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Solcast-Fläche im Ostdach-Konto des Schuppens auf solcast.com umbenennen.",
      "beschreibung": "Die Site heißt dort noch „Carport und Ostdach“, umfasst seit 06.10. aber nur das Ostdach (5,88 kWp); die Carports haben eigene Sites in einem zweiten Konto. Kosmetisch, ohne Wirkung auf die Steuerung. Umbenennen kann nur der Eigner.",
      "art": "aufgabe",
      "wartet": "Dich",
      "fertig_wenn": [
        "Site heißt „Ostdach“"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Sollen die drei Anlagen jetzt gesichtet und danach monatlich geprüft werden?",
      "beschreibung": "Empfohlen war eine Sichtung in der Woche ab 19.10., danach monatlich, früher nur nach Release oder Umbau; der Eigner hat noch nicht entschieden. Seit der letzten Sichtung (bis 16.10. 19:00) ungeprüft: erste Vollladung mit Puffer (V7.3.0) an DT und pv; nächtliche Netzleistung an pv beim Entladen über eine ganze Woche (am 16.10. am Gerät behoben); Schuppen-Sensoren nach der Umstellung; greift das Nachholen nach Neustarts (Logbuch „Nachholen:“, V7.4.0); erster Warmwasser-Boost an pv. Methode: Aufzeichnungen nach `tests/fixtures/`, jeden Lauf mit `tests/kaskade.py` nachspielen und gegen Register und Logbuch halten.",
      "art": "entscheidung",
      "wartet": "Dich",
      "option1": "Ja: jetzt eine Sichtung, danach monatlich.",
      "option2": "Nur nach einem Release oder Umbau.",
      "empfehlung": "Option 1: drei Releases (V7.3.0 bis V7.5.1) und zwei Geräteänderungen sind seit der letzten Sichtung nicht an Daten geprüft.",
      "fertig_wenn": [
        "Eigner hat Aufzeichnungen und Logbücher aller drei Anlagen ab 16.10. bereitgestellt",
        "Die fünf Prüfpunkte sind mit Zahlen beantwortet",
        "Bericht geliefert, Fragen nummeriert mit Empfehlung im Gespräch gestellt"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Prognosevertrauen für 24 bis 72 Stunden Vorlauf mit den Oktober-Daten bewerten.",
      "beschreibung": "Festgelegt: erst nach Oktober bewerten. Verdacht aus wenigen Septembertagen: Die feste P50/P10-Mischung und `vertrauen_tag3` (0,7) / `vertrauen_tag4` (0,5) ziehen dieselbe Unsicherheit doppelt ab, weil P10 mit dem Vorlauf stärker fällt als P50. Ein zu kleiner Beitrag von Tag 3 und 4 hebt die nächtliche Untergrenze, die teure Seite. Die Mischung selbst bleibt (Entscheidung). Erst klären, ob doppelt abgezogen wird, dann wie viel. Voraussetzung: Aufzeichnungen vom Eigner.",
      "art": "hinweis",
      "wartet": "Claude",
      "fertig_wenn": [
        "Vorlauftabelle P50, P10 und Mischung gegen Ertrag je Vorlauf aus den Oktober-Aufzeichnungen aller drei Anlagen",
        "Wirkung auf die Untergrenze nachgespielt (Nächte, kWh)",
        "Empfehlung dem Eigner als nummerierte Frage vorgelegt"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Temperaturkorrektur des Verbrauchsprofils erst bauen, wenn kalte Wochen aufgezeichnet sind.",
      "beschreibung": "Geplant, nicht gebaut (Modell wie evcc: Last × (21 − T_Prognose) / (21 − T_Mittel), Klammer 0,5–2,0, ab 18 °C aus). DT heizt seit ~07.10. mit der Wärmepumpe: 38–76 kWh/Tag, je Grad kälter ~4,4 kWh mehr; kältestes Tagesmittel bisher 7,4 °C, das reicht noch nicht. pv und Schuppen ohne Heizsignal. Bekannte Bruchstelle: Der Nenner war im September in 40 % der Halbstunden ≤ 0, also braucht die Formel einen Nenner-Schutz. Der Nachlauf des gelernten Temperaturprofils ist kein Fehler (gleiche EMA wie das Verbrauchsprofil), nie isoliert beschleunigen. Wirkungsstelle wäre die Abendsumme der Entlade-Planung. Ein neues Feld nur mit Zustimmung des Eigners.",
      "art": "hinweis",
      "wartet": "Claude",
      "fertig_wenn": [
        "Mehrere Wochen mit Tagesmitteln unter etwa 5 °C aufgezeichnet",
        "Slot-Zeilen zeigen, wie weit Profil und Messung auseinanderliegen und ob das eine Entscheidung kippt (Regeln 10 und 11)",
        "Vorschlag mit Nenner-Schutz vorgelegt oder verworfen"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Ersten Warmwasser-Boost an pv in Aufzeichnung und Logbuch prüfen.",
      "beschreibung": "pv hat seit 17.10. den Boost an (Vaillant aroTHERM über myPyllant, Einmal-Ladung als Schalter, Ziel PV 59 °C, Hysterese PV 10 K, Ziel normal 52 °C, 1,5 kWh je Ladung, Anlauf 20 min, Laufzeit 60 min, Hysterese-Feld leer). Die Einspeisung an pv erreicht die Boost-Schwelle 11 800 W nie, also startet nur das Tag-Tor, und das braucht eine volle Batterie (seit 08.10. kein Tag offen). Beim ersten Boost prüfen: Schalter an, Laufzeit, Schalter am Laufzeitende aus, Watchdog, Sollwert danach wieder 52 °C, kein Netzbezug, kein abgebrochener Lauf.",
      "art": "hinweis",
      "wartet": "Claude",
      "fertig_wenn": [
        "Erster Boost an pv in Logbuch oder Aufzeichnung gefunden",
        "Schalter am Ende aus, Speicher-Soll 52 °C, Timer idle",
        "Kein abgebrochener Lauf im Trace"
      ],
      "thema": "Wärmepumpe"
    },
    {
      "ueberschrift": "Home-Assistant-Version an pv prüfen (mindestens 2026.10.0).",
      "beschreibung": "myPyllant meldet Schreibfehler als rohe `aiohttp.ClientResponseError`; `continue_on_error` fängt sie erst ab Home Assistant 2026.10.0. Davor bricht ein Fehler beim Boost-Befehl den ganzen Lauf ab. Welche Version an pv läuft, ist unbekannt (das HA an pv ist nur im lokalen Netz erreichbar).",
      "art": "aufgabe",
      "wartet": "Dich",
      "fertig_wenn": [
        "Version an pv 2026.10.0 oder neuer bestätigt oder aktualisiert"
      ],
      "thema": "Wärmepumpe"
    },
    {
      "ueberschrift": "Sollen zwei kleine Anzeige-Rundungen beim nächsten Blueprint-Release mitgenommen werden?",
      "beschreibung": "Benannt, nicht gebaut: (1) Die Halte-Meldung rundet den Ladestand kaufmännisch, der höchste Tages-Ladestand wird seit V7.5.1 auf 0,1 abgerundet; in einer Meldung können beide Zahlen um 0,1 auseinanderliegen. (2) An pv trägt der Helfer „Speicherverlust gesamt“ lange Nachkommastellen (Rohwerte des Schatten-BMS). Beides ändert keine Entscheidung (PATCH).",
      "art": "entscheidung",
      "wartet": "Dich",
      "option1": "Beim nächsten Release mitnehmen (PATCH).",
      "option2": "So lassen.",
      "empfehlung": "Option 1, aber nur zusammen mit einer anderen Änderung; allein ist es kein Release wert.",
      "fertig_wenn": [
        "Entscheidung getroffen",
        "Bei Option 1: im nächsten PR mit Test und CHANGELOG-Eintrag"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Wenn der Schuppen einspeisen darf (bis 60 %), evcc-Strategie und Verlustrechnung neu bewerten.",
      "beschreibung": "Derzeit speist der Schuppen nicht ein; Überschuss an einem Volltag wird abgeregelt, der Verlustzähler sieht ihn nicht. Mit Einspeisung sieht evcc Überschuss am Netzzähler, „Auto zuerst“ gegen „Akku zuerst“ und die Schnellladen-Frage stellen sich neu, der Verlustzähler wird aussagekräftig. Der Eigner meldet, wann es so weit ist.",
      "art": "hinweis",
      "wartet": "Dich",
      "fertig_wenn": [
        "Einspeisung am Schuppen freigeschaltet",
        "evcc-Einstellungen und Blueprint-Annahmen mit den ersten Wochen Daten neu bewertet"
      ],
      "thema": "PV"
    },
    {
      "ueberschrift": "Warmwasser an DT steht bei 60–71 °C; das ist eine Einstellung an der Wärmepumpe, nicht im Blueprint.",
      "beschreibung": "Sichtung 16.10.: Der Speicher an DT lag bei 60–71 °C, der Normalwert im Blueprint ist 50 °C (Boost-Ziel 59 °C). Ursache ist die Konfiguration der Anlage durch den Heizungsbauer. Eine höhere Normaltemperatur kostet jede reguläre Ladung zum vollen Preis. Ob der Eigner das ändern lässt, ist offen.",
      "art": "hinweis",
      "wartet": "Dich",
      "fertig_wenn": [
        "Eigner hat entschieden, ob es so bleibt oder geändert wird"
      ],
      "thema": "Wärmepumpe"
    },
    {
      "ueberschrift": "Heizungs-Boost und Nachtabsenkung an DT sind nur geplant; vor jeder weiteren Arbeit zwei Vorfragen klären.",
      "beschreibung": "Bauplan in den Projektdateien, nichts gebaut. Die Stufenlogik wäre gratis (Tag-Tor mit größerer Schwelle), der Aufwand liegt in drei neuen Feldern und einem eigenen Timer. Vorfragen: (1) In wie vielen Halbstunden lagen Einspeisung über der Boost-Schwelle und Außentemperatur unter 12 °C gleichzeitig vor (Regel 11)? (2) Bietet ViCare die Temperatur der 277,9-l-Heizungspufferzone als Stellgröße an? Das wäre der harmlosere Eingriff als Heizkurve oder Raumtemperatur. Der Einwand des Eigners gegen die Nachtabsenkung trägt (PV an DT erst ab Mittag). Ein Vorschlag darf sterben.",
      "art": "hinweis",
      "wartet": "Dich",
      "fertig_wenn": [
        "Eigner sagt, ob das Thema weiterverfolgt wird",
        "Falls ja: beide Vorfragen beantwortet, bevor gebaut wird"
      ],
      "thema": "Wärmepumpe"
    },
    {
      "ueberschrift": "Optional: Horizont bzw. Verschattung der DT-Fläche im Solcast-Konto prüfen.",
      "beschreibung": "Im Oktober kamen an DT 76 % der mittleren Prognose an (letzte Woche 66 %), der Fehlbetrag liegt morgens und am späten Nachmittag; Vermutung: Verschattung bei tiefer Sonne. Für die Planung im Oktober ohne Wirkung, weil die Mischung aus P50 und P10 nur 4 % über dem Ertrag lag. Prüfen kann nur der Eigner im Konto.",
      "art": "hinweis",
      "wartet": "Dich",
      "fertig_wenn": [
        "Eigner hat geprüft oder verworfen"
      ],
      "thema": "PV"
    }
  ]
}
```
