# Saugsystem, Zwischenbehälter und Kalibrierung

Arbeitsnotiz, Stand 2026-12-20. Enthält Annahmen und offene Punkte, keine validierten Ergebnisse.

## Ziel

Zusätzlich die Stromaufnahme des Kessels messen und damit Saugvorgänge erkennen. Die Saugvorgänge
werden dann mit der Brennerschätzung (Förderschnecke, Taktzeiten) abgeglichen. Daraus soll eine
unabhängige Plausibilitätsprüfung und Kalibrierung der Förderleistung entstehen.

## Befund aus dem HA-Verlauf (14.–20.12.2026, Referenzanlage)

Ausgewertet über die HA-API, nur lesend. Rohdaten liegen nicht im Repo.

- **`L_state = 7` / `L_statetext = „Saugen“` kommt vor:** 11-mal in knapp 6 Tagen, 90–240 s lang.
  Damit ist keine Strommessung nötig. Die Dauern sind auf etwa 30 s gerastert, entsprechend dem
  Abfrageintervall der ÖkoFEN-Integration.
- **Saugen unterbricht den Brenner:** Vorher 4 (Leistungsbrand), danach 99, 5, 1 oder 3.
  Während des Saugens wird nichts verbrannt.
- **Zwei Arten von Saugvorgängen:**
  - **zeitgesteuert, täglich um 19:00:** kurz (90 s) und nur, wenn der Behälter nicht voll ist. Am
    Tag nach einer Füllung um 18:22 fiel er aus.
  - **füllstandsgesteuert, zu wechselnden Zeiten:** lang (210–240 s)
- **Leistungsbrand-Zeit vom Ende eines Saugvorgangs bis zum Beginn eines füllstandsgesteuerten
  Saugvorgangs:** 6,13 / 5,94 / 6,10 / 6,21 / 6,13 / 6,01 h, also etwa ±2 %. Das bestätigt die
  Massenbilanz. Am Ende eines Saugvorgangs ist der Behälter „voll“, zu Beginn eines
  füllstandsgesteuerten Saugvorgangs „leer“ (Füllstandsmelder). Dazwischen wird jedes Mal dieselbe
  **nutzbare Füllmenge** verbrannt.
- **Erste Schätzung der nutzbaren Füllmenge:**
  - Der Pellet Manager zeichnet erst seit dem 18.12. auf. Für ein Intervall liegt eine Schätzung vor:
    **27,0 kg** in 6,01 h Leistungsbrand, also im Mittel 4,5 kg/h.
  - Rechnerisch aus 20 kW, 4,8 kWh/kg und 90 % Wirkungsgrad: etwa 4,6 kg/h × 6,1 h ≈ 28 kg.
  - Diese Füllmenge (Volumen zwischen „leer“ und „voll“) ist kleiner als das Gesamtvolumen des
    Behälters.
- **Saugdauer ist ungefähr proportional zur Nachfüllmenge:** etwa 37 s pro Stunde Leistungsbrand,
  sowohl bei den 90-s- als auch bei den 210–240-s-Läufen. Wegen des 30-s-Rasters ist das nur grob.
- **Anlaufphase des Saugvorgangs (Hinweis des Betreibers):** Vermutlich läuft die Turbine erst an
  und baut Unterdruck auf, bevor Pellets durch den Schlauch kommen. Eventuell gibt es auch einen
  Nachlauf zum Leeren des Schlauchs. Dann gilt eher `Dauer ≈ Anlaufzeit + k × Menge` statt reiner
  Proportionalität.
  - Die bisherigen Daten können das nicht entscheiden. Bei 1,7 h und 2,8 h Leistungsbrand dauerte
    das Nachsaugen beide Male 90 s, das spricht eher für einen festen Anteil. Das 30-s-Raster
    überdeckt den Unterschied aber.
  - Mit etwa 30 oder mehr Saugvorgängen lässt eine Regression von Saugdauer auf die vorherige
    Leistungsbrand-Zeit die Anlaufzeit trotz Raster grob schätzen.
  - **Für die Massenbilanz ist das unerheblich.** Sie nutzt nur Beginn und Ende des Saugens als
    Füllstandsmarken („leer“ bzw. „voll“), nicht die Dauer. Während des Saugens ruht der Brenner.
- **Manuelle Zeitmessung (geplant, später):** Siehe Protokoll unten.
- **Konsequenz für die Intervalle:** Gemessen von Saugende zu Saugende schwanken die Intervalle
  stark, je nach dem 19:00-Nachfüllen. Sinnvoll ist das Intervall **vom Ende eines beliebigen
  Saugvorgangs bis zum Beginn eines füllstandsgesteuerten Saugvorgangs**. Zeitgesteuerte
  Saugvorgänge müssen dafür erkannt werden, etwa über konfigurierte Saugzeiten.
- **Nebenbefund Zeiteinheit:** `L_runtimeburner` liegt im Leistungsbrand bei etwa 77–80 s,
  `L_resttimeburner` bei 80 s, in anderen Phasen bei 82, 20 oder 0 s. Die Einheit `zs` entspricht also
  Hundertstelsekunden (Faktor 0,01), nicht Zehntelsekunden. Das Verhältnis und damit die Rate
  ändert sich dadurch nicht.
- **Nebenbefund Qualität:** Die Datenqualität springt mehrmals täglich kurz auf `invalid`, die
  Abdeckung liegt bei 93 %. Die Ursache ist noch zu klären, vermutlich Übergangswerte beim
  Zustandswechsel.

## Erkennung von Saugvorgängen

1. **Kesselstatus:** `L_state = 7` („Saugen“) laut Gerätezuordnung. **Inzwischen beobachtet**, siehe
   oben. Die folgenden Überlegungen stammen von davor.
   Offen ist, ob der Kessel parallel zum Brennbetrieb saugt und der Status dabei auf 4 bleibt.
   Das Abfrageintervall der ÖkoFEN-Integration kann kurze Saugvorgänge verpassen. Die
   Pellet-Manager-Integration behandelt 7 bereits als inaktiv, also mit Rate 0. Das ist richtig, denn
   Saugen fördert nur in den Zwischenbehälter und verbrennt nichts. Ein Saugvorgang darf deshalb
   nie als Verbrauch zählen, sonst wird doppelt gezählt.
2. **Weitere JSON-Felder:** Unter den Entitäten der ÖkoFEN-Integration nach `saug`, `suction`,
   `popper`, `zw` oder `hopper` suchen. Ob es solche Felder bei Firmware V4.00b gibt, ist unbekannt.
3. **Strommessung (geplant):** Laut Datenblatt hat die Saugturbine **1400 W**. Der Hilfsstrom des
   Kessels liegt bei Nennlast unter 0,12 kW, die Zündung bei 250 W und der Raumaustragungsantrieb
   bei 250–370 W. Ein Saugvorgang sollte deshalb als klarer Sprung erkennbar sein. Es ist eine rein
   lesende Messung ohne Eingriff in den Kessel.

## Zwischenbehälter (PES 20)

- Es gibt **keine bestätigte Herstellerangabe** zum Fassungsvermögen. Weder die Technischen Daten
  PES 10–56 (05/2025) noch die Betriebsanleitung nennen einen Wert. Die Planungsmappe war nicht
  abrufbar (über 10 MB).
- Eine Händlerangabe nennt „Behälterinhalt 62 l“. Bei etwa 650 kg/m³ wären das rund 40 kg. Unklar
  ist, ob sich das auf den Zwischenbehälter bezieht.
- Zum Vergleich die offiziellen Werte anderer Modelle: Compact und Condens 10–18 kW 32 kg (50 l),
  Maxi 56 kg.
- ÖkoFEN gibt an, dass die Füllmenge je nach Schüttdichte und Raumhöhe um **bis zu 20 %** schwankt.
- Arbeitswert: **ca. 30–40 kg pro Füllung**. Das muss gemessen werden, zum Beispiel durch Abwiegen
  einer Füllung oder über die Korrelation unten.

## Bewertung: Brenn-Messung gegenüber Saugzählung

- Die ±20 % sind hauptsächlich ein **systematischer** Fehler (Pelletsorte, Anlage) und kein Rauschen
  von Füllung zu Füllung. Innerhalb einer Lieferung ist die Menge pro Saugvorgang vermutlich
  ähnlich. Das gilt, wenn der Füllstandsmelder das Saugen auslöst. Wird zu festen Zeiten gesaugt,
  schwankt die Menge.
- Die Brenn-Messung hat dieselbe Abhängigkeit von der Schüttdichte. Die Förderschnecke fördert ein
  Volumen. Der Startwert 9,42 kg/h ist zudem nur abgeleitet und nicht gemessen.
- Fazit: Die Brenn-Messung bleibt die Hauptquelle, weil sie zeitlich fein auflöst. Die Saugzählung
  dient als unabhängiger, grober Abgleich in Stufen von etwa 35 kg. Systematische Fehler beseitigt
  keine der beiden Methoden allein. Dafür braucht es einen echten Vergleichswert: Lieferungen mit
  bekannter Menge und Bestandsprüfungen.

## Massenbilanz zwischen zwei Saugvorgängen

Endet jeder Saugvorgang beim selben Füllstand „voll“, gilt:

> Verbrauch zwischen dem Ende von Saugvorgang n und dem Ende von Saugvorgang n+1
> = angesaugte Menge in Saugvorgang n+1

- Der Füllstand zu **Beginn** eines Saugvorgangs ist dafür egal. Wichtig ist nur, dass alle
  Saugvorgänge am gleichen Endpunkt aufhören.
- Bedingungen: keine Teilfüllung (leerer Lagerraum, Verstopfung, Abbruch durch Zeitlimit). Der
  Pufferbestand in Brennerschnecke und Zellradschleuse bleibt ungefähr konstant und ist klein.
- Löst der Füllstandsmelder das Saugen aus (von „min“ bis „voll“), ist die angesaugte Menge pro
  Saugvorgang ein festes Volumen. Bei zeitgesteuertem Saugen schwankt sie. Die Saugdauer ist dann
  höchstens ein grober Näherungswert für die Menge.
- **Wichtig:** Förderschnecke und Zwischenbehälter arbeiten beide **volumetrisch**. Ändert sich die
  Schüttdichte, etwa bei einer neuen Lieferung, ändern sich beide Werte etwa im gleichen Verhältnis.
  Das Verhältnis „Brennerschätzung pro Füllung“ hängt deshalb weitgehend nicht von der Dichte ab.
  Eine Ausnahme könnte die Pelletlänge sein.
  - Gut daran: Die Streuung dieses Verhältnisses zeigt Fehler im Modell selbst, unabhängig von der
    Dichte. Beispiele sind nicht erfasste Zünd- und Softstart-Phasen, ein Einfluss der Modulation
    oder falsche Taktzeiten.
  - Grenze: Die absolute Menge in kg lässt sich so **nicht** bestimmen. Dafür braucht es einmal einen
    echten Vergleichswert, etwa eine abgewogene Füllung oder eine Lieferung mit Bestandsprüfung.
- Idee zur Auswertung: Den tatsächlichen Verbrauch pro Intervall (eine Füllung) per Regression gegen
  die Zeit in Leistungsbrand (Status 4) und in Start, Zündung und Softstart (Status 1–3) rechnen.
  Daraus lässt sich schätzen, wie viel bisher durch die nicht gezählten Zündphasen fehlt.

## Umsetzungsstand

Version 1.1.0 erkennt Befüllungen aus dem Betriebszustand (Code 7). Der erste Entwurf mit einem
Leistungssensor wurde verworfen, weil der Kessel das Saugen selbst meldet. Bedienung und Entitäten
stehen im README im Abschnitt „Befüllungen des Zwischenbehälters“, Entwurf und Review in
`docs/plan-saugerkennung.md`.

- Intervalle reichen vom Ende eines beliebigen Saugvorgangs bis zum Beginn eines
  füllstandsgesteuerten. Saugvorgänge zu den eingetragenen Saugzeiten (hier 19:00) schließen kein
  Intervall ab.
- Nachspielen des echten Zustandsverlaufs (14.–20.12., Abtastung alle 30 s): 11 Saugvorgänge, davon
  4 als zeitgesteuert erkannt, und 6 gültige füllstandsgesteuerte Intervalle. Leistungsbrand je
  Intervall 5,94–6,21 h, Streuung 1,6 %.
- Im Live-Betrieb ist die Integration noch nicht erprobt.

## Protokoll: Saugvorgang manuell stoppen

Ziel: Anlaufzeit (Turbine an bis erste Pellets) und Förderzeit trennen und die Zeitstempel mit dem
HA-Verlauf abgleichen. Uhrzeit vom Handy mit Sekunden notieren. Die Handyuhr geht wie HA nach NTP,
daher sind beide vergleichbar.

Zeitpunkte je Saugvorgang:

1. **T0** Turbine läuft an, deutlich hörbar.
2. **T1** Erste Pellets im Schlauch, Prasseln oder Rauschen.
3. **T2** Pelletstrom endet.
4. **T3** Turbine aus.

Außerdem notieren: Läuft die Raumaustragung (Schnecke im Lager) schon vor T0? Gibt es Pausen oder
mehrere Takte?

Den Lauf um 19:00 kann man planen. Ab etwa 18:59 am Kessel sein. Füllstandsgesteuerte Läufe kommen
nach etwa 6 h Leistungsbrand seit dem letzten Saugen. Mindestens 2 Läufe je Art messen.

| Datum | Art (19:00 / Füllstand) | T0 | T1 | T2 | T3 | HA: Beginn 7 | HA: Ende 7 | Bemerkung |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 20.12.2026 | Füllstand | | | | | 12:35:29 | 12:39:29 (danach 1, Start) | 5,85 h Leistungsbrand seit letztem Saugende; HA-Dauer 240 s; Betreiber meldete Ende kurz vor 12:39:29 |

Auswertung:

- Anlaufzeit = T1 − T0
- Förderzeit = T2 − T1
- Nachlauf = T3 − T2
- Verzögerung der HA-Erfassung = „HA: Beginn 7“ − T0 (zeigt das Abfrageraster)

## Offene Punkte

- [x] Prüfen, ob `L_state = 7` in HA auftaucht. Ja, siehe Befund.
- [x] Strommessung: nicht nötig.
- [ ] Saugzeiten im Kesselmenü prüfen. Im Verlauf ist nur 19:00 sichtbar. Weitere Zeiten, die bei
      vollem Behälter ausfallen, wären unsichtbar, sollten aber trotzdem eingetragen werden.
- [ ] Version 1.1.0 installieren, Saugerkennung einschalten, Saugzeit 19:00 eintragen.
- [ ] Anlaufphase manuell stoppen (Protokoll oben).
- [ ] Nutzbare Füllmenge einmal messen oder über Bestandsmessungen bestimmen.
- [ ] Nach etwa 10 gültigen Intervallen: Streuung bewerten und `refills` aus `get_history` gegen
      `active_s` und `startup_s` regressieren. Danach entscheiden, ob Codes 1–3 aktiv werden.
- [ ] Noch offen: Kalibrierhilfe, die das Verhältnis aus Saugintervallen als Vorschlag in den
      bestehenden Kalibrierablauf einspeist. Erst nach Bewertung echter Daten.

## Quellen

- ÖkoFEN, Technische Daten Pellematic PES(K)(B) 10–56 kW, Version 05/2025, darin die
  Leistungsangaben der Antriebe auf S. 7
- ÖkoFEN, Betriebsanleitung Pellematic PES(K)(B), Kapitel 7.2 „Pellets Saugsystem“
- Technische Daten Pellematic Condens 10–18 kW und Compact: Zwischenbehälter 32 kg
- Händlerkatalog resotec, „ÖkoFEN Pellematic PES“: Behälterinhalt 62 l
