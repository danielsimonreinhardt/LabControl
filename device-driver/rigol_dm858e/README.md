# Rigol DM858E / DM858 – Tischmultimeter über SCPI

> **Stand 1.0.14: nur gegen den Simulator geprüft, noch nicht an einem echten Gerät.** Grundlage ist der
> „DM858 Series Programming Guide“ (`RIGOL_DM858X_PROG_ANL-EN.pdf`). Offene Punkte: siehe
> [Am Gerät zu prüfen](#am-gerät-zu-prüfen).

Treiber für das 5½-stellige Multimeter DM858E und das größere DM858. In LabControl die Geräteart `dmm`
(„Multimeter“): Kachel, Übersicht, Verlauf, Aufzeichnung, Testablauf, Netzwerk/MCP und Verbund.

## Verbindung

```
LabControl ──pyvisa──> pyvisa-py (@py) ──VXI-11 über LAN──> DM858E
```

- **LAN (empfohlen):** Ressource `TCPIP0::<IP>::inst0::INSTR`, kein NI-VISA nötig, läuft auch in der `.exe`.
- **USB** (Buchse hinten, USB-TMC): nur mit installiertem VISA (`@ivi`), volle Adresse `USB0::…::INSTR` eintragen.

Einrichten:

1. Am Multimeter eine **feste IP** vergeben (oder im Router reservieren). Die Adresse ist die Kennung
   (`dmm:<IP>`); Name, Farbe und Freigaben hängen daran.
2. LabControl → Einstellungen → Geräte → „Multimeter im Netzwerk (Rigol DM858/DM858E)“: IP eintragen, mehrere durch
   Komma.
3. Alle 5 s versucht LabControl eine nicht verbundene Adresse. Meldet sich ein DM858/DM858E, erscheint die Kachel.
   Ein anderes Gerät an der Adresse bekommt nur `*IDN?`.

## Dateien

| Datei | Inhalt |
|---|---|
| `driver.py` | SCPI-Treiber `DM858`, Tabelle der Messfunktionen, Aktionscodes `DMM_*`, Anzeigeformat |
| `mock.py` | `SimulatedInstrument` auf SCPI-Ebene; der echte Treibercode läuft im Simulationsmodus mit |

In LabControl: `lab_gui/dmm_pool.py` (ein Thread je Gerät), `lab_gui/dmm_tile.py` (Kachel).

## Messfunktionen

| Code | Funktion | Bereiche (Stufe 1 = kleinster) | Geschwindigkeit |
|---|---|---|---|
| `DCV` | Gleichspannung | 100 mV, 1, 10, 100, 1000 V | ja |
| `ACV` | Wechselspannung | 100 mV, 1, 10, 100, 750 V | – |
| `DCI` | Gleichstrom | 100 µA, 1, 10, 100 mA, 1 A, 3 A (DM858: 10 A) | ja |
| `ACI` | Wechselstrom | wie Gleichstrom | – |
| `RES` / `FRES` | Widerstand 2-/4-Draht | 100 Ω, 1, 10, 100 kΩ, 1, 10, 100 MΩ | ja |
| `CAP` | Kapazität | 1, 10, 100 nF, 1, 10, 100 µF, 1 mF (DM858: auch 10 mF) | – |
| `FREQ` / `PER` | Frequenz / Periodendauer | Spannungsbereich des Eingangs wie `ACV` | – |
| `CONT`, `DIOD`, `TEMP` | Durchgang, Diode, Temperatur | – | – |

- **Geschwindigkeit:** Schnell 0,4 / Mittel 5 / Langsam 20 PLC (1 PLC = 20 ms).
- **Einheiten in LabControl:** V, A, Ω, Hz, ms (Periodendauer), nF (Kapazität), °C – unabhängig von der Einstellung
  am Gerät. Die Kachel zeigt passende Vorsätze (mV, kΩ, µF).

## Eigenheiten / Einschränkungen

- **Jede Messung ist ein `READ?`.** Beim Verbinden stellt LabControl Trigger und Zähler auf genau eine sofortige
  Messung (`ABOR`, `TRIG:SOUR IMM`, `TRIG:COUN 1`, `SAMP:COUN 1`). Messfunktion und Bereich bleiben, wie sie sind.
- **Überlauf** (`9.9E37`, auch offener Eingang bei Widerstand/Diode): Kachel zeigt „OL“, es gibt keinen Messwert.
  Eine Lese-Aktion scheitert dann mit Meldung.
- **Lese-Aktionen prüfen die Messgröße:** „Spannung lesen“ scheitert, wenn das Gerät gerade Widerstand misst. Sie
  schalten nie selbst um – das macht ein eigener Schritt („Gleichspannung messen“).
- **Bedienung am Gerät** bleibt möglich; die Kachel zieht nach. Wird während einer Messung umgeschaltet, misst der
  Treiber noch einmal.
- **Umschalten mit angeschlossenen Leitungen:** Strommessung an einer Spannungsquelle ist ein Kurzschluss, wenn die
  Leitungen in den Strombuchsen stecken. Presets schalten das Multimeter deshalb nicht um.
- **Kein Ausgang:** ALLE AUS und die Abschaltung bei Verbindungsverlust ändern am Multimeter nichts.
- **Nicht umgesetzt:** Statistik, Speicher auslesen, Nullwert (REL), dB/dBm, zweite Anzeige, Fühlertyp der Temperatur
  (am Gerät einstellen), externer Trigger.

## Am Gerät zu prüfen

```powershell
python tools/check_rigol_dm858.py --hardware --address 192.168.1.60
```

Liest die Kennung und misst 10-mal mit der eingestellten Funktion. `--functions` schaltet zusätzlich jede Messfunktion
durch – **vorher die Messleitungen abziehen**.

- [ ] Verbindung über VXI-11 mit `pyvisa-py`, auch nach einem abgebrochenen Zugriff
- [ ] Antwort auf `SYST:ERR?` (Form `+0,"No error"`) und `FUNC?` (Kurzform in Anführungszeichen)
- [ ] Dauer von `READ?` je Funktion und Geschwindigkeit, vor allem große Kapazitäten (Timeout 10 s)
- [ ] Verhalten der Anzeige am Gerät und der Tasten, während LabControl misst
- [ ] USB-TMC über NI-VISA
