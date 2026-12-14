# Pellet Manager

Pellet Manager schätzt den Pelletverbrauch aus drei vorhandenen Home-Assistant-Sensoren. Die Integration liest ausschließlich HA-Zustände. Sie baut keine Verbindung zum Kessel auf und verändert keine Einstellungen. Version 0.1.0 wurde mit synthetischen Daten unter [Home Assistant Core 2025.12.5](https://github.com/home-assistant/core/releases/tag/2025.12.5) getestet. Der Praxistest steht aus.

## Installation

1. Für einen lokalen Test den Ordner `custom_components/pellet_manager` in das gleichnamige Unterverzeichnis des HA-Konfigurationsordners kopieren und Home Assistant neu starten.
2. Alternativ nach Veröffentlichung die GitHub-URL in HACS unter „Benutzerdefinierte Repositories“ als Integration hinzufügen, Pellet Manager herunterladen und HA neu starten.
3. Unter Einstellungen → Geräte & Dienste → Integration hinzufügen „Pellet Manager“ auswählen. Je Anlage einen eigenen Namen vergeben.

Als Quelle eignet sich etwa die [ÖkoFEN-Integration](https://github.com/dominikamann/oekofen-pellematic-compact). Andere Quellen benötigen dieselbe Zustandscodierung.

| Feld | Bedeutung |
| --- | --- |
| Betriebszustand | Einheitloser numerischer Code 0 bis 12, etwa L_state |
| Förderzeit | Laufzeit der Schnecke pro Zyklus, etwa L_runtimeburner |
| Pausenzeit | Pause pro Zyklus, etwa L_resttimeburner |
| Kapazität und Warnschwelle | Vorschläge 6000 und 400 kg. Die Warnung gilt einschließlich der Schwelle. |
| Anfangsbestand | Selbst schätzen und ausdrücklich bestätigen. Die Lagerkapazität ist kein Füllstand. |
| Förderleistung | Geschätzter Durchsatz bei ununterbrochener Förderung in kg/h |
| Preis | EUR pro Tonne. Bei 0 bleiben die Kosten unbekannt. |

Zeiten benötigen ms, s, min oder h. Vor der Nutzung beide HA-Werte im Leistungsbrand mit den Rohdaten vergleichen. Die Umrechnung der gerätespezifischen Einheit zs ist noch offen. Ein gemeinsamer Skalierungsfaktor kürzt sich im Verhältnis heraus.

## Schätzung und Grenzen

Nur Zustand 4 (Leistungsbrand) zählt. Für alle übrigen bekannten Codes gilt bei gültigen Eingaben 0 kg/h. Dadurch können Zündung und Softstart fehlen. Dauerlauf (0) ist noch zu prüfen. Unbekannte Codes, negative oder fehlende Zeiten sowie eine Zyklusdauer von null im Leistungsbrand führen zu einer unbekannten Rate.

```text
Rate [kg/h] = Förderleistung × Förderzeit / (Förderzeit + Pausenzeit)
```

Der Startwert 9,42 kg/h ist eine Näherung aus 20 kW, 4,8 kWh/kg, 90 % Wirkungsgrad und dem Förderanteil 7726 / (7726 + 8000). Er ist weder gemessen noch eine Herstellerangabe. Das Beispiel ergibt rund 4,63 kg/h. Die Modulation geht nicht nochmals ein. Unter „Konfigurieren“ gilt eine neue Förderleistung ab dem Änderungszeitpunkt. Für die Kalibrierung über einen gut erfassten Zeitraum die alte Förderleistung mit dem Verhältnis aus tatsächlichem und geschätztem Verbrauch multiplizieren.

Bei Zustandsänderungen und alle 30 Sekunden prüft die Integration den HA-Zustand. Für ein gültiges Intervall multipliziert sie die vorherige Rate mit der verstrichenen Zeit in Stunden (linke Rechteckregel). Beide Endpunkte müssen gültig sein. Ist eine der letzten HA-Meldungen älter als fünf Minuten oder die Lücke größer, entfällt das Intervall. Auch unveränderte Werte müssen regelmäßig gemeldet werden. Ein HA-Bericht garantiert keine frische Gerätemessung.

Die Datenabdeckung zeigt den Anteil gezählter Sekunden an der überwachten Laufzeit, einschließlich gültiger Stillstandszeiten. HA-Ausfallzeiten bleiben außen vor. „Ungültige Quelldaten“ meldet aktuelle Lücken. Bei Lücken bleiben Bestand und Gesamtverbrauch stehen. Ein leerer Schätzbestand begrenzt den Verbrauchszähler nicht.

Tages-, Monats- und Jahreswerte richten sich nach der HA-Zeitzone. Intervalle über Mitternacht werden aufgeteilt. Die Zeiträume überlappen sich und dürfen nicht addiert werden. Für eigene Langzeitstatistiken den Gesamtverbrauch verwenden. Die Kosten bewerten den gesamten jeweiligen Zeitraum mit dem **aktuellen** Preis, auch nach einer Preisänderung.

## Bestand ändern

Unter Entwicklerwerkzeuge → Aktionen die Anlage auswählen. Eine Lieferung erhöht den Bestand, eine Korrektur ersetzt ihn. Beispiel für eine Lieferung von 750 kg mit zu ersetzender Eintrags-ID:

```yaml
action: pellet_manager.add_delivery
data:
  config_entry_id: "EINTRAGS_ID"
  kg: 750
```

Für eine Korrektur `pellet_manager.set_stock` mit denselben Feldern verwenden. Lieferungen müssen positiv sein, Korrekturen dürfen null sein. Überfüllung wird abgelehnt. Beide Aktionen speichern sofort und lassen den Verbrauchszähler unverändert. Das Attribut `last_transaction` am Bestand enthält die letzte Änderung mit Unix-Zeit, Menge und Vorher-/Nachher-Werten.

Pro Eintrag speichert HA die Zähler und den Bestand atomar in .storage. Reguläre Änderungen werden bis zu 60 Sekunden gebündelt. Bei einem Absturz kann das letzte Speicherintervall fehlen. Nach einem Neustart beginnt die Zeitmessung neu. Löschen des Eintrags entfernt dessen gespeicherten Stand.

[Dashboard-Beispiel](dashboard.yaml) als manuelle Karte einfügen und alle IDs anhand der erzeugten Entitäten ersetzen. Es werden ausschließlich eingebaute Karten verwendet.

## Entwicklung

`model.py` enthält Berechnung und Buchungen, `storage.py` die Persistenz. Der HA-Adapter in `__init__.py` verbindet Ereignisse und Aktionen mit den Entitätsplattformen. Tests mit Python 3.13 im Repository-Stamm ausführen.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
LITELLM_LOCAL_MODEL_COST_MAP=True .venv/bin/python -m pytest -q
.venv/bin/ruff check custom_components tests
```

Vor Veröffentlichung GitHub-Adresse und Codeowner im Manifest bestätigen, Beschreibung und Themen im Repository setzen und die CI-Prüfungen [HACS](https://www.hacs.xyz/docs/publish/integration/) und Hassfest kontrollieren. Lizenzvorschlag ist MIT. Eine Freigabe steht aus.

## Credits und technische Vorbilder

Danke an die Autorinnen und Autoren dieser Projekte. Pellet Manager implementiert die Verfahren eigenständig.

- [Mauricio Díaz Orlich / Pellet Tracker](https://github.com/madd0/pellet_tracker) (MIT) gab den Anstoß für die exponentiell geglättete Kalibrierung, diskrete Leistungsstufen und die Reichweitenanzeige. Hier beruhen die Kalendertage auf vollständigen Tagesbilanzen.
- [Christian Karrié / oekofen-api](https://github.com/ckarrie/oekofen-api) (MIT) dokumentiert ÖkoFEN-Metadaten, Faktoren und Überlegungen zur Auswertung der Modulation.
- [Peter Fuerle / Oekofen-Spy](https://gitlab.com/p3605/oekofen-spy) (MIT) inspirierte die energiebasierte Verbrauchsschätzung aus Leistung, Betriebsdauer und Heizwert. Pellet Manager berücksichtigt zusätzlich Modulationsgrad und Wirkungsgrad.
- [dominikamann und Mitwirkende / ÖkoFEN Pellematic & GreenFOX](https://github.com/dominikamann/oekofen-pellematic-compact) (Apache-2.0) stellen die HA-Datenquelle der Referenzanlage bereit. Ihre Sensorimplementierung und Dokumentation halfen bei der Einordnung von Zeitwerten und firmwareabhängigen Attributen.
