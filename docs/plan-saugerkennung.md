# Umsetzungsplan: Erkennung der Befüllungen (v1.1.0)

> **Stand 2026-12-20, überarbeitet:** Der HA-Verlauf zeigt, dass der Kessel das Saugen als
> `L_state = 7` meldet. Die Erkennung nutzt deshalb den Betriebszustand statt eines
> Leistungssensors. Außerdem reichen die Intervalle jetzt vom Ende eines Saugvorgangs bis zum
> **Beginn** eines füllstandsgesteuerten. Zeitgesteuerte Saugvorgänge (konfigurierte Saugzeiten)
> schließen kein Intervall ab. Die übrigen Review-Ergebnisse bleiben gültig, soweit sie nicht die
> Leistungsmessung betreffen: eigener Store, Anker nach Neustart verwerfen, Fingerprint, Reload nur
> beim Ein- und Ausschalten, Entitäten aufräumen, keine automatische Kalibrierung. Hysterese,
> Zusammenfassen von Läufen, Energie und die Prüfung der Einheit sind entfallen. Neu ist: Die
> Erkennung liest den Zustand separat mit eigener Frischegrenze (75 s). So stören Fehler bei Förder-
> oder Pausenzeit sie nicht.
>
> Der ursprüngliche Plan für den Leistungssensor folgt unten zur Nachvollziehbarkeit.

## Ursprünglicher Plan: Saugerkennung über Strommessung

Kontext: siehe `docs/saugsystem-und-kalibrierung.md`. Die Funktion dient nur der Diagnose und
Plausibilisierung. Sie ändert weder Verbrauch, Bestand noch Kalibrierung und schreibt nichts an den
Kessel.

Ein Subagent hat diesen Plan geprüft (Stand 2026-12-20). Die Änderungen gegenüber dem ersten Entwurf
stehen unten unter „Review-Ergebnis“.

## Ziel

Ein optionaler Leistungssensor (W oder kW) liefert die Stromaufnahme des Kessels. Die Integration
erkennt daran Saugvorgänge (Saugturbine ca. 1400 W) und bildet Intervalle zwischen zwei gültigen
Saugvorgängen. Für jedes Intervall wird festgehalten:

- geschätzter Brennerverbrauch
- Abdeckung
- Zeit in aktiven Zuständen und in Start, Zündung und Softstart (Codes 1–3)
- Dauer und Energie des Saugvorgangs

Aus den gültigen Intervallen ergeben sich Median, Streuung und, bei bekannter Füllmenge, das
Verhältnis Füllmenge zu Schätzung. Dieses Verhältnis wird nur angezeigt.

## Reine Logik: `suction.py`

- `SuctionLog`
  - persistiert: `count`, `intervals` (maximal 50), `last_run`, fortlaufende Zustandszeiten
    `active_s` und `startup_s`
  - nur zur Laufzeit: `anchor`, Laufzustand, Energie, letzter Messwert, Ausstehendes Laufende
- Erkennung mit **Hysterese**: Ein bei `≥ threshold`, Aus bei `< 0,6 × threshold`.
- **Laufende verzögert abschließen:** Nach der fallenden Flanke wird `MERGE = 20 s` gewartet. Steigt
  die Leistung in dieser Zeit wieder, läuft derselbe Saugvorgang weiter. Der Stand des Brenners
  (Snapshot) wird an der fallenden Flanke festgehalten.
- **Laufbewertung:**
  - unter 5 s: Störspitze, wird ignoriert
  - 5 s bis unter `min_s`: verdächtig, Anker verwerfen
  - über `max_s`: verdächtig (leeres Lager, Teilfüllung), Anker verwerfen
  - gültig: Intervall abschließen und neuen Anker setzen
- **Datenlücken:** unknown, unavailable oder eine ungültige Einheit verwerfen den Anker. Ein
  laufender Saugvorgang wird ungültig.
  - Keine Altersprüfung: Viele Leistungssensoren melden nur bei Änderungen.
  - Stattdessen ein **Watchdog** im 30-s-Takt: Läuft ein Saugvorgang länger als `max_s`, wird er
    ungültig.
- **Neustart:** Der Anker wird nicht gespeichert, nach jedem Setup oder Reload ist er also leer.
  Liegt der erste Messwert schon über der Schwelle, ist dieser Lauf ungültig, weil sein Beginn
  unbekannt ist. Ein Intervall geht so pro Neustart verloren. Ausfallzeiten werden dadurch nie
  überbrückt.
- **Intervall gültig,** wenn alle drei Bedingungen erfüllt sind:
  - Abdeckung ≥ 95 %
  - `kg > 0`
  - gleicher Fingerprint aus Förderleistung, Modell sowie aktiven und inaktiven Codes und Bitmaske
- **Statistik:** Aus den letzten 10 gültigen Intervallen, ab 3 Intervallen: Median, Streuung
  (Standardabweichung durch Mittelwert) und optional `ratio = Füllmenge / Median`.

## Zustandszeiten

`Meter.sample` rechnet mit der Rate des **vorherigen** Samples. Deshalb wird im Coordinator der
Statuscode an derselben Stelle gemerkt, an der die Rate gesetzt wird, und auf `None` gesetzt, wenn
die Rate `None` ist. `Δcovered` wird dem vorherigen Code zugerechnet. Die Codes werden separat
über `parse_input` gelesen, weil `primary` sie auf 4 oder 5 reduziert. Hinweis für die Doku: Die
Codes 1–3 gelten nur als abgedeckt, wenn sie gültig sind. Dann ist ihre Rate 0, sofern sie nicht
aktiv sind.

## HA-Adapter

- **Eigener Store** `pellet_manager.<entry_id>.suction`.
  - Ungültige Daten erzeugen eine Warnung und einen leeren Neustart.
  - Die Bestandsbuchhaltung wird dadurch nie blockiert. Auch ein Downgrade bleibt möglich.
  - Beim Löschen des Eintrags wird der Store mit entfernt.
- **Optionen:** `power_sensor` (optional), `suction_threshold` (1000 W), `suction_min` (30 s),
  `suction_max` (1800 s), `hopper` (0 = unbekannt).
  - Ein geleerter Selektor entfernt `power_sensor` aus den Optionen.
  - Die Einheit muss W oder kW sein. Unknown und unavailable werden akzeptiert.
  - Der Leistungssensor darf keine der Quellen sein.
  - Es muss `min < max` gelten.
- `options_changed` arbeitet wie bisher. Hat sich `power_sensor` geändert, folgt danach
  `async_schedule_reload`. Schwelle, Grenzen und Füllmenge wirken ohne Reload.
- **Listener** nur für den Leistungssensor. `refresh_inputs` wird nur an Flanken aufgerufen, für
  einen aktuellen Snapshot. Ansonsten läuft nur die lokale Integration der Energie.
  `async_update_listeners` wird nur bei sichtbaren Änderungen ausgelöst.
- **Eine Zeitbasis:** `manager.clock()` (UTC). Sie ist für Tests austauschbar.
- **Entitäten** (Kategorie Diagnose, nur mit Leistungssensor):
  - `binary_sensor.suction` (RUNNING)
  - `sensor.refills` (Anzahl). Attribut: `last_run`.
  - `sensor.refill_consumption` (kg, Median). Attribute: `last_kg`, `valid_intervals`,
    `spread_pct`, `ratio`.
  - Wird der Sensor entfernt, werden die Registry-Einträge aufgeräumt.
  - Einträge ohne Leistungssensor behalten die bisherige Zahl an Entitäten.
- **Dienst:** `get_history` liefert zusätzlich `refills`.

## Tests

- Rein:
  - Hysterese und Zusammenfassen kurz unterbrochener Läufe
  - Störspitze, zu kurze und zu lange Läufe
  - Watchdog ohne Ereignisse
  - Lücke und unavailable
  - erster Messwert über der Schwelle
  - Intervallbildung mit Zustandszeiten
  - Fingerprint-Wechsel
  - Ringpuffer
  - Statistik
  - Serialisierung und ungültige Speicherdaten
- HA:
  - Leistungssensor per Optionen hinzufügen, Reload, Entitäten
  - zwei Saugvorgänge mit gesteuerter Uhr ergeben ein Intervall
  - `get_history.refills`
  - ungültige Einheit
  - Entfernen über die Optionen räumt die Entitäten auf
  - Anzahl der Entitäten ohne Leistungssensor unverändert

## Review-Ergebnis (übernommen)

Eigener Store statt Ledger-Feld. Entfernbarer Selektor. Keine Altersprüfung, dafür Watchdog. Anker
nach Neustart verwerfen. `refresh_inputs` nur an Flanken. Hysterese, Zusammenfassen und kurze Läufe
als verdächtig. Zustandscode an der Rate ausrichten. Eine Zeitbasis. Fingerprint. Reload nur bei
neuem Sensor. Entitäten aufräumen. Weniger Sensoren, kein automatisch angewendeter
Förderleistungsvorschlag.

## Nicht-Ziele

- Keine automatische Übernahme der Kalibrierung.
- Keine Buchung von Bestand oder Verbrauch aus Saugvorgängen.
- Kein Saugen-Sensor aus `L_state = 7`, solange das nicht beobachtet wurde.
