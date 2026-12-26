# Pellet Manager

Pellet Manager schätzt den Pelletverbrauch aus vorhandenen Home-Assistant-Sensoren. Die Integration liest ausschließlich HA-Zustände. Sie baut keine Verbindung zum Kessel auf und verändert keine Einstellungen. Version **1.1.0** wurde lokal mit synthetischen Daten unter Home Assistant Core 2025.12.5 getestet. Die CI prüft zusätzlich Core 2026.12.2. Die Validierung am Referenzkessel steht aus.

## Installation

1. Für einen lokalen Test den Ordner `custom_components/pellet_manager` in das gleichnamige Unterverzeichnis des HA-Konfigurationsordners kopieren und Home Assistant neu starten.
2. Alternativ nach Veröffentlichung die GitHub-URL in HACS unter „Benutzerdefinierte Repositories“ als Integration hinzufügen, Pellet Manager herunterladen und HA neu starten.
3. Unter Einstellungen → Geräte & Dienste → Integration hinzufügen „Pellet Manager“ auswählen. Je Anlage einen eigenen Namen vergeben.

Als Quelle eignet sich etwa die [ÖkoFEN-Integration](https://github.com/dominikamann/oekofen-pellematic-compact). Im ersten Schritt das Verbrauchsmodell wählen. Jeder Eintrag führt eine eigene Bilanz. Für ein Lager nur einen Eintrag zur Verbrauchsabrechnung verwenden.

| Modell | Quellen und Verhalten |
| --- | --- |
| `auger` | Zustand, Förder- und Pausenzeit. Eine zusätzliche Modulation in % liefert eine unabhängige Vergleichsrate. Deren Ausfall beeinflusst die Hauptbilanz nicht. |
| `modulation` | Zustand und Modulation von 0 bis 100 %. Rate in kg/h = Nennleistung in kW × Modulation / 100 / Heizwert / Wirkungsgrad. Standardwerte 20 kW, 4,8 kWh/kg und 0,90. Die lineare Leistungsannahme muss vor Ort geprüft werden. |
| `levels` | Zustand und einheitlose numerische Stufe. Die Tabelle `1=0.36,2=0.72,3=1.08` weist jeder Stufe direkt kg/h zu. Auch inaktive Stufen wie 0 explizit hinterlegen. Unbekannte Stufen erzeugen eine Lücke. |
| `counter` | Fortlaufender Verbrauchszähler in g, kg oder t. Nur positive Differenzen zählen. Nach Neustart, Rückgang oder Datenlücke wird ein neuer Ausgangswert gesetzt. Keine Tageszähler oder Restbestände auswählen. |

Beim Zählermodell ist die Rate ein rückblickender Mittelwert zwischen Änderungen. Nach einer Frischefrist ohne Änderung bei weiterhin gültigen Meldungen zeigt sie 0. Die Bilanz verwendet ausschließlich gemeldete Differenzen. Bei grober Zählerauflösung können sich Mengen um die Tagesgrenze verschieben.

### Einrichtung am Beispiel ÖkoFEN

Ab 1.0.5 schlägt die Einrichtung Quellsensoren vor, deren Entitäts-ID wie bei der ÖkoFEN-Integration auf `_l_state`, `_l_runtimeburner`, `_l_resttimeburner` oder `_l_modulation` endet. Ein Vorschlag erscheint nur, wenn genau ein Sensor passt, also etwa nicht bei mehreren Kesseln. Die Vorschläge immer prüfen. Die optionale Vergleichsmodulation wird beim Modell `auger` nicht vorbelegt.

| Feld | Bedeutung |
| --- | --- |
| Betriebszustand | Einheitloser Kesselzustand aus L_state oder deutscher Text aus L_statetext |
| Förderzeit | Laufzeit der Schnecke pro Zyklus, etwa L_runtimeburner |
| Pausenzeit | Pause pro Zyklus, etwa L_resttimeburner |
| Kapazität und Warnschwelle | Vorschläge 6000 und 400 kg. Die Warnung gilt einschließlich der Schwelle. Die Warnschwelle lässt sich später unter „Konfigurieren“ ändern, die Kapazität nicht. |
| Anfangsbestand | Selbst schätzen und ausdrücklich bestätigen. Die Lagerkapazität ist kein Füllstand. |
| Förderleistung | Geschätzter Durchsatz bei ununterbrochener Förderung in kg/h |
| Preis | EUR pro Tonne. Bei 0 bleiben die Kosten unbekannt. |

Ab 1.0.2 die Kodierung anhand gleichzeitig gemeldeter Kesselwerte prüfen. Für `L_state = 4` bei Leistungsbrand oder `5` bei Nachlauf die Option „ÖkoFEN-Bitmaske“ ausgeschaltet lassen. Steht `16` für Leistungsbrand oder `32` für Nachlauf, die Option einschalten. Die Bitmaske muss genau einen Zustand in den Bits 0 bis 12 enthalten. Höhere Flags werden ignoriert. In beiden Fällen bleibt der aktive Code `4`. Der Wert 4 allein ist mehrdeutig, denn in einer Bitmaske bedeutet er Zündung.

Alternativ werden eindeutige deutsche Kesseltexte wie `Leistungsbrand`, `Nachlauf` und `Aus` bei ausgeschalteter Bitmaske unterstützt. Groß- und Kleinschreibung, Leerzeichen, Bindestriche und Umschreibungen wie `ue` für `ü` spielen ab 1.0.3 keine Rolle, `Pelletwarnung` und `Pelletswarnung` gelten beide. Unbekannte Texte und mehrdeutige Kombinationen sind ungültig. Die Formate orientieren sich an der [Diagnoselogik der ÖkoFEN-Integration](https://github.com/dominikamann/oekofen-pellematic-compact/blob/main/custom_components/oekofen_pellematic_compact/diagnosis.py).

Bei der Einrichtung von `auger` als aktive Codes zunächst nur `4` eingeben. Die Vergleichsmodulation kann leer bleiben. Vorübergehend unbekannte oder nicht verfügbare Sensorwerte verhindern die Einrichtung ab 1.0.1 nicht. Fehlende Einheiten bei solchen Werten werden erst beim nächsten verfügbaren Messwert geprüft. Bei Zustand 4 und zweimal 0 s bleibt die Rate unbekannt. Im Nachlauf (5) sind zweimal 0 s gültig.

Zeiten benötigen ms, s, min oder h. Vor der Nutzung beide HA-Werte im Leistungsbrand mit den Rohdaten vergleichen. Die Umrechnung der gerätespezifischen Einheit zs ist noch offen. Ein gemeinsamer Skalierungsfaktor kürzt sich im Verhältnis heraus.

## Schätzung und Grenzen

Standardmäßig zählt nur Zustand 4 (Leistungsbrand). Unter „Konfigurieren“ können geprüfte aktive Codes kommagetrennt angegeben werden. Codes außerhalb 0–12 werden nur akzeptiert, wenn sie ausdrücklich als aktiv ausgewählt wurden. Für alle übrigen bekannten Codes gilt bei gültigen Eingaben 0 kg/h. Dadurch können Zündung und Softstart fehlen. Dauerlauf (0) ist noch zu prüfen. Unbekannte Codes, negative oder fehlende Zeiten sowie eine Zyklusdauer von null im Leistungsbrand führen zu einer unbekannten Rate.

Ab 1.0.4 können zusätzliche Codes unter „Inaktive Codes“ ausdrücklich als Stillstand mit 0 kg/h markiert werden. An der Referenzanlage meldet `L_state` im Zustand „Aus“ den Wert `99`, während `L_statetext` „Aus“ zeigt. Einen Code nur eintragen, wenn der gleichzeitig gemeldete Text oder das Kesseldisplay den Stillstand bestätigt. Ein Code darf nicht zugleich aktiv sein. Die Codes gelten für den Rohwert, auch bei eingeschalteter Bitmaske. Ab 1.0.5 ist `99` vorbelegt, auch für bestehende Einträge, die das Feld noch nie gespeichert haben, sofern 99 nicht als aktiver Code eingetragen ist. Wer das nicht will, leert das Feld. Alle anderen unbekannten Codes bleiben eine Lücke.

```text
Rate [kg/h] = Förderleistung × Förderzeit / (Förderzeit + Pausenzeit)
```

Der Startwert 9,42 kg/h ist eine Näherung aus 20 kW, 4,8 kWh/kg, 90 % Wirkungsgrad und dem Förderanteil 7726 / (7726 + 8000). Er ist weder gemessen noch eine Herstellerangabe. Das Beispiel ergibt rund 4,63 kg/h. Die Modulation geht nicht nochmals ein. Unter „Konfigurieren“ gilt eine neue Förderleistung ab dem Änderungszeitpunkt. Für die Kalibrierung über einen gut erfassten Zeitraum die alte Förderleistung mit dem Verhältnis aus tatsächlichem und geschätztem Verbrauch multiplizieren.

Bei Zustandsänderungen und alle 30 Sekunden prüft die Integration den HA-Zustand. Für ein gültiges Intervall multipliziert sie die vorherige Rate mit der verstrichenen Zeit in Stunden (linke Rechteckregel). Beide Endpunkte müssen gültig sein. Überschreitet das Alter einer benötigten HA-Meldung oder der Abstand der Auswertungen die Frischefrist, entfällt das Intervall. Standard sind 300 Sekunden, einstellbar von 30 bis 86400 Sekunden. Bei zeitversetzten Aktualisierungen werden die jeweils letzten gültigen Werte kombiniert. Kurze Zwischenzustände können die Schätzung beeinflussen. Auch unveränderte Werte müssen regelmäßig gemeldet werden. Ein HA-Bericht garantiert keine frische Gerätemessung.

Die Datenabdeckung zeigt den Anteil gezählter Sekunden an der überwachten Laufzeit, einschließlich gültiger Stillstandszeiten. HA-Ausfallzeiten bleiben außen vor. „Ungültige Quelldaten“ meldet aktuelle Lücken. Bei Lücken bleiben Bestand und Gesamtverbrauch stehen, sofern sie nicht über den optionalen Brennerstundenzähler überbrückt werden (siehe unten). Ein leerer Schätzbestand begrenzt den Verbrauchszähler nicht.

Tages-, Monats- und Jahreswerte richten sich nach der HA-Zeitzone. Intervalle über Mitternacht werden aufgeteilt. Die Zeiträume überlappen sich und dürfen nicht addiert werden. Für eigene Langzeitstatistiken den Gesamtverbrauch verwenden. Die Kosten bewerten den gesamten jeweiligen Zeitraum mit dem **aktuellen** Preis, auch nach einer Preisänderung.

## Reichweite und Messqualität

Die Qualitätsanzeige unterscheidet gültige, fehlende, ungültige und veraltete Daten sowie Zählerstart und Rücksetzung. Die Attribute `valid_days_7` und `valid_days_30` zählen ausreichend erfasste Tage. Die letzten sieben oder dreißig abgeschlossenen lokalen Kalendertage liefern erst einen Verbrauchswert, wenn jeder Tag mindestens 95 % Zeitabdeckung inklusive HA-Ausfällen erreicht. Ein Tag mit Zeitumstellung kann 23 oder 25 Stunden haben. Fehlende Minuten werden nicht hochgerechnet.

Die Reichweite teilt den Bestand durch den mittleren Tagesverbrauch der letzten sieben abgeschlossenen Tage. Bis zur Warnung zählt die Menge oberhalb der Warnschwelle. Bei fehlender Historie, ungültigen aktuellen Daten oder einem Mittel von null bleibt die Prognose unbekannt. Wetter, Jahreszeiten und Änderungen des Heizbedarfs können die Reichweite stark beeinflussen.

## Bestand ändern

Unter Entwicklerwerkzeuge → Aktionen die Anlage auswählen. Eine Lieferung erhöht den Bestand, eine Korrektur ersetzt ihn. Beispiel für eine Lieferung von 750 kg mit zu ersetzender Eintrags-ID:

```yaml
action: pellet_manager.add_delivery
data:
  config_entry_id: "EINTRAGS_ID"
  kg: 750
  price: 310  # optional, EUR/t
```

Für eine Korrektur `pellet_manager.set_stock` mit denselben Feldern verwenden. Lieferungen müssen positiv sein, Korrekturen dürfen null sein. Überfüllung wird abgelehnt. Der Lieferpreis steht im Journal. Für die Kostensensoren gilt weiterhin der konfigurierte aktuelle Preis. Beide Aktionen speichern sofort und lassen den Verbrauchszähler unverändert. Das Attribut `last_transaction` am Bestand enthält die letzte Änderung mit Unix-Zeit, Menge und Vorher-/Nachher-Werten.

Mit `pellet_manager.get_history` und `config_entry_id` als einzigem Feld liefert HA die Buchungen als Antwort im Feld `transactions`. Das Journal umfasst Lieferungen, Korrekturen, Referenzmessungen und Förderleistungsänderungen ab dem Upgrade. Die Zeitstempel sind Unix-Sekunden. Die letzte alte Transaktion bleibt erhalten.

### Kalibrierung der Schnecke

`measure_stock` steht ab 1.0.3 für alle Modelle zur Verfügung und setzt dort den gemessenen Bestand. Ein Kalibriervorschlag entsteht nur beim Modell `auger`.

1. Einen verlässlich bestimmten Bestand in kg mit `pellet_manager.measure_stock` erfassen. Diese Aktion setzt den Bestand und startet ein Messintervall. Die Felder heißen `config_entry_id` und `kg`.
2. Alle Lieferungen über `add_delivery` buchen. Eine gewöhnliche Korrektur mit `set_stock` beendet die Messreihe und verwirft den Vorschlag.
3. Den nächsten verlässlichen Bestand wieder mit `measure_stock` erfassen. Der tatsächliche Verbrauch ergibt sich aus Anfangsbestand plus Lieferungen minus Endbestand.
4. Den Sensor „Kalibriervorschlag“ und die Bilanz im Journal prüfen. `pellet_manager.apply_calibration` mit der Eintrags-ID übernimmt den Vorschlag ab sofort. Der Sensor „Aktuelle Förderleistung“ zeigt den wirksamen Wert. Die Optionen zeigen ab 1.0.3 die wirksame Förderleistung. Bleibt der Wert unverändert, bleibt die Kalibrierung erhalten. Ein geänderter Wert ersetzt die gelernte Förderleistung. Nach der Übernahme eine neue Referenzmessung beginnen.

Die exponentielle Glättung verwendet `neu = bisher × (1 + Lernrate × (tatsächlich / geschätzt − 1))`. Voreingestellt sind 0,15. Ein Vorschlag setzt mindestens 24 Stunden, 50 kg geschätzten Verbrauch, 95 % Abdeckung der verstrichenen Zeit und ein Verhältnis zwischen 0,5 und 2 voraus. Das sind vorsichtige Softwarevorgaben ohne Messnachweis für diese Anlage. Eine ungenaue Füllstandsschätzung oder ein Lieferschein allein reicht als Referenz nicht aus.

## Datenlücken über Brennerstunden überbrücken (optional, ab 1.1.0)

Fällt die Datenquelle aus, etwa weil der Kessel im Netzwerk nicht erreichbar ist oder HA neu startet, zählt die Schätzung in dieser Zeit nichts. Liefert der Kessel einen fortlaufenden Brennerstundenzähler (ÖkoFEN: `L_runtime`, in h), kann die Integration solche Lücken nachträglich überbrücken. Den Zähler unter „Konfigurieren“ auswählen. Das Feld wird bewusst nicht vorausgefüllt. Ein leeres Feld schaltet die Funktion wieder ab.

- **Lernen:** Solange die Daten gültig sind, laufen Schätzung und Zähler nebeneinander. Daraus ergibt sich das Verhältnis „kg je Zählerstunde“. Beim Modell `auger` wird es je Einheit Förderleistung gelernt, eine Kalibrierung wirkt also auch auf spätere Überbrückungen. Neue aktive oder inaktive Codes oder eine geänderte Bitmaske starten das Lernen neu.
- **Überbrücken:** Endet eine Lücke von mindestens 10 Minuten, wird die Zählerdifferenz über die Lücke mit diesem Verhältnis in kg umgerechnet. Das gilt auch für die Zeit, in der HA nicht lief. Die letzte Rate wird nie fortgeschrieben.
- **Bedingungen:** Gebucht wird erst ab 20 gelernten Zählerstunden. Abgelehnt und gezählt werden ein Rückgang des Zählers und ein Anstieg um mehr als die verstrichene Zeit plus eine Stunde. Kürzere Lücken bleiben wie bisher ungezählt.
- **Buchung:** Jede Überbrückung steht als `bridge_gap` im Journal (`get_history`), mit Beginn, Ende, Zählerstunden, Verhältnis und Bestand vorher und nachher. Die Menge wird gleichmäßig über die Lücke auf die Kalendertage verteilt. Die überbrückte Zeit zählt für die Vollständigkeit der 7- und 30-Tage-Werte. Die Datenabdeckung zeigt weiterhin nur direkt gemessene Zeit. Ihre Attribute `bridged_kg`, `bridged_hours`, `bridge_ratio`, `learned_counter_hours` und `rejected_bridges` zeigen den Stand.
- **Genauigkeit:** Der ÖkoFEN-Zähler meldet nur volle Stunden, je Lücke also etwa ±1 Zählerstunde, bei der Referenzanlage rund ±4 kg. Er zählt etwas mehr als den reinen Leistungsbrand. Das Verhältnis gleicht das im Mittel aus, Unterschiede im Betriebsmuster nicht.

An der Referenzanlage hätten die Daten seit dem 18.12. ein Verhältnis von 4,15 kg je Zählerstunde ergeben. Für den Netzwerkausfall am 25. und 26.12. wären 24,8 kg und 29,1 kg gebucht worden. Der Speicher liegt in einer eigenen Datei, eine beschädigte Datei startet das Lernen mit einer Warnung neu.

## Befüllungen des Zwischenbehälters (optional, ab 1.1.0)

Bei Kesseln mit Saugsystem meldet der Betriebszustand das Saugen. Bei ÖkoFEN ist das `L_state = 7` bzw. `L_statetext = „Saugen“`, mit Bitmaske 128. Daraus erkennt die Integration Befüllungen des Zwischenbehälters. Die Funktion dient nur der Diagnose. Sie verändert weder Bestand noch Verbrauch noch Kalibrierung. Hintergrund, Befunde der Referenzanlage und Grenzen stehen in [docs/saugsystem-und-kalibrierung.md](docs/saugsystem-und-kalibrierung.md).

**Idee:** Jeder Saugvorgang endet mit vollem Behälter. Ein füllstandsgesteuerter Saugvorgang beginnt, wenn der Füllstandsmelder „leer“ meldet. Vom Ende eines beliebigen Saugvorgangs bis zum Beginn des nächsten füllstandsgesteuerten verbrennt der Kessel daher jedes Mal dieselbe nutzbare Füllmenge. Die Brennerschätzung je Intervall sollte nahezu konstant sein. Ihre Streuung zeigt Modellfehler. Weil Schnecke und Behälter volumetrisch arbeiten, hängt das kaum von der Schüttdichte ab. Absolute Kilogramm liefert das Verfahren allein nicht, dafür braucht es eine Bestandsmessung oder eine gewogene Füllung.

Saugvorgänge zu fest eingestellten Saugzeiten beginnen bei unbekanntem Füllstand. Sie schließen kein Intervall ab, beenden aber das vorherige und starten nach dem Saugen ein neues. Ein Saugvorgang gilt als zeitgesteuert, wenn er zwischen 60 s vor und 300 s nach einer eingetragenen Saugzeit beginnt, gerechnet in der HA-Zeitzone.

**Einrichtung:** Unter „Konfigurieren“ die Erkennung einschalten und die am Kessel eingestellten Saugzeiten eintragen, z. B. `19:00`. Der Eintrag lädt danach neu. Beim Ausschalten verschwinden die zugehörigen Entitäten wieder. Für das Zählermodell steht die Funktion nicht zur Verfügung, weil es keinen Zustand gibt.

| Option | Standard | Bedeutung |
| --- | --- | --- |
| Zustandscode Saugen | 7 | Bei eingeschalteter Bitmaske ebenfalls 7. Darf kein aktiver Code sein. |
| Feste Saugzeiten | leer | HH:MM, kommagetrennt |
| Kürzester gültiger Saugvorgang | 30 s | Kürzere Läufe verwerfen das nächste Intervall. |
| Längster gültiger Saugvorgang | 1800 s | Längere Läufe, etwa bei leerem Lager oder Teilfüllung, verwerfen das nächste Intervall. |
| Gemessene nutzbare Füllmenge | 0 = unbekannt | Nur zur Anzeige des Verhältnisses „Füllmenge / Median der Schätzung“. |

Die Erkennung liest nur den Zustand. Fehler bei Förder- oder Pausenzeit stören sie daher nicht. Der Zustand muss mindestens alle 75 s frisch gemeldet werden, die ÖkoFEN-Integration meldet etwa alle 30 s. Eine längere Lücke, ein Neustart von HA, ein Neuladen des Eintrags, eine Lücke während des Saugens oder ein beim Start schon laufender Saugvorgang verwerfen das laufende Intervall, weil eine Befüllung verpasst worden sein könnte. Gültig ist ein Intervall bei mindestens 95 % Datenabdeckung, positiver Schätzung und unveränderter Förderleistung, unveränderten aktiven und inaktiven Codes und Bitmaske. Beginn und Ende sind auf das Abfrageraster genau, also etwa ±30 s.

| Entität (Diagnose) | Inhalt |
| --- | --- |
| Saugen aktiv | Meldet der Kessel gerade Saugen? |
| Befüllungen Zwischenbehälter | Anzahl gültiger Saugvorgänge. Attribut `last_run` mit Beginn, Ende, Dauer, Art (`level` oder `scheduled`) und Gültigkeit. |
| Geschätzter Verbrauch je Behälterfüllung | Median der Brennerschätzung über die letzten bis zu 10 gültigen füllstandsgesteuerten Intervalle, ab 3 Intervallen. Attribute: `last_kg`, `valid_intervals`, `spread_pct` (Standardabweichung / Mittel) und `ratio`. |

`pellet_manager.get_history` liefert zusätzlich `refills` mit bis zu 100 Intervallen. Jedes enthält Beginn, Ende, `kg`, `coverage`, `active_s` (Zeit in aktiven Codes), `startup_s` (Zeit in Start, Zündung und Softstart, Codes 1–3), `kind`, `valid` sowie `run_s` und `run_ok` des anschließenden Saugvorgangs. Damit lässt sich außerhalb von HA etwa der Verbrauch je Füllung gegen `active_s` und `startup_s` regressieren oder die Saugdauer gegen die vorher verbrannte Menge. Die Saugdauer enthält eine Anlaufphase und ist deshalb nur bedingt ein Mengenmaß. Die Zustandszeiten zählen nur gültig abgedeckte Sekunden. Die Diagnose liegt in einer eigenen Speicherdatei. Ist sie beschädigt, beginnt sie mit einer Warnung leer, ohne die Bestandsbuchhaltung zu blockieren.

An der Referenzanlage ergab ein Nachspielen des Zustandsverlaufs von sechs Tagen sechs gültige Intervalle mit etwa 6,1 h Leistungsbrand und 1,6 % Streuung. Die Integration selbst ist dort noch nicht im Betrieb erprobt.

## Speicherung und Upgrade von 0.1.0

Vor dem Upgrade ein HA-Backup anlegen und die Integrationsdateien bei erhaltenem Konfigurationseintrag aktualisieren. Bestehende Einträge verwenden weiterhin `auger`. Bestand, Zähler, Perioden und manuelle Einstellungen bleiben erhalten. Die neue Tageshistorie beginnt beim Upgrade. Ein Downgrade erfordert das zugehörige Backup. Bei beschädigter Speicherdatei den Speicherstand aus einem Backup wiederherstellen. Die Fehlermeldung nennt den Dateipfad. Wer bewusst neu beginnen will, entfernt die Datei samt ihren `.corrupt.*`-Kopien.

Pro Eintrag speichert HA die Zähler und den Bestand atomar in .storage. Reguläre Änderungen werden bis zu 60 Sekunden gebündelt. Ab 1.0.6 geben die Sensoren gerundete Zustände aus, Mengen auf 0,1 kg, Prozentwerte auf 0,1 %, Raten auf 0,01 kg/h und Kosten auf 0,01 EUR. Dadurch schreibt der HA-Recorder nur bei sichtbaren Änderungen einen neuen Eintrag. Gerechnet und gespeichert wird weiterhin ungerundet. Bei einem Absturz kann das letzte Speicherintervall fehlen. Nach einem Neustart beginnt die Zeitmessung neu. Löschen des Eintrags entfernt dessen gespeicherten Stand. Für eine Neuinstallation oder ein Update daher nur die Integrationsdateien ersetzen und den Eintrag behalten. Quellsensoren und Lagerkapazität lassen sich nur durch Neuanlage ändern.

[Automationsbeispiel](automation-quelldaten.yaml): Meldet in HA, wenn die Quelldaten länger als 30 Minuten ungültig sind, etwa weil der Kessel im Netzwerk nicht erreichbar ist, und entfernt die Meldung wieder, sobald Daten ankommen. Unter Einstellungen → Automationen → Neu → YAML bearbeiten einfügen und die IDs anpassen. Eine Benachrichtigung aufs Handy ist als Kommentar vorbereitet.

[Dashboard-Beispiel](dashboard.yaml) als manuelle Karte einfügen und alle IDs anhand der erzeugten Entitäten ersetzen. Es werden ausschließlich eingebaute Karten verwendet. Die Statistik-Karten am Ende zeigen Tages- und Monatsverbrauch sowie den Bestand über lange Zeiträume. Sie lesen die dauerhaft gespeicherten Stundenstatistiken von HA und sind daher nicht auf die Aufbewahrungsdauer des Rohverlaufs begrenzt. Die Werte beginnen mit der Installation; ältere Zeiträume bleiben leer.

## Prüfung an der Referenzanlage

- Im Leistungsbrand zwei von null verschiedene Zeiten und deren Einheiten mit den HA-Zuständen abgleichen. Nur synthetische Beispiele ins Repository aufnehmen.
- Beim Übergang von Zustand 4 in den Nachlauf prüfen, ob die Rate auf null fällt. Bei einer fehlenden Quelle müssen Rate und Qualität die Lücke zeigen.
- Bei einem geplanten HA-Neustart Bestand und Gesamtverbrauch davor und danach vergleichen. Es darf keine nachträgliche Buchung der Ausfallzeit geben.
- Über einen repräsentativen Zeitraum die Bilanz aus zwei gemessenen Beständen und sämtlichen Lieferungen mit der Schätzung vergleichen. Abweichung und Abdeckung zusammen beurteilen.

## Entwicklung

`model.py` enthält Berechnung und Buchungen, `suction.py` die Erkennung der Befüllungen, `bridge.py` die Überbrückung von Lücken, `storage.py` die Persistenz. Der HA-Adapter in `__init__.py` verbindet Ereignisse und Aktionen mit den Entitätsplattformen. Tests mit Python 3.13 oder 3.14 (passende Version in der ersten Zeile wählen) im Repository-Stamm ausführen.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -m pytest -q
.venv/bin/ruff check custom_components tests
```

Repository auf GitHub unter [danielporta/ha-pellet-manager](https://github.com/danielporta/ha-pellet-manager). Vor einem Release Beschreibung und Themen im Repository prüfen und die CI-Prüfungen [HACS](https://www.hacs.xyz/docs/publish/integration/) und Hassfest kontrollieren. Lizenzvorschlag ist MIT. Eine Freigabe steht aus.

## Credits und technische Vorbilder

Danke an die Autorinnen und Autoren dieser Projekte. Pellet Manager implementiert die Verfahren eigenständig.

- [Mauricio Díaz Orlich / Pellet Tracker](https://github.com/madd0/pellet_tracker) (MIT) gab den Anstoß für die exponentiell geglättete Kalibrierung, diskrete Leistungsstufen und die Reichweitenanzeige. Hier beruhen die Kalendertage auf vollständigen Tagesbilanzen.
- [Christian Karrié / oekofen-api](https://github.com/ckarrie/oekofen-api) (MIT) dokumentiert ÖkoFEN-Metadaten, Faktoren und Überlegungen zur Auswertung der Modulation.
- [Peter Fuerle / Oekofen-Spy](https://gitlab.com/p3605/oekofen-spy) (MIT) inspirierte die energiebasierte Verbrauchsschätzung aus Leistung, Betriebsdauer und Heizwert. Pellet Manager berücksichtigt zusätzlich Modulationsgrad und Wirkungsgrad.
- [dominikamann und Mitwirkende / ÖkoFEN Pellematic & GreenFOX](https://github.com/dominikamann/oekofen-pellematic-compact) (Apache-2.0) stellen die HA-Datenquelle der Referenzanlage bereit. Ihre Sensorimplementierung und Dokumentation halfen bei der Einordnung von Zeitwerten und firmwareabhängigen Attributen.
