# Changelog

Alle nennenswerten Änderungen an der Labor-Steuerungs-App. Format angelehnt an
[Keep a Changelog](https://keepachangelog.com/de/1.0.0/), Versionierung nach
Semantic Versioning (`lab_gui/version.py`).

## [1.0.14] – 2026-12-31

### Neu
- **Multimeter Rigol DM858E und DM858** (`device-driver/rigol_dm858e`), neue Geräteart `dmm`:
  - **Anschluss:** LAN über VXI-11, ohne NI-VISA; USB nur mit installiertem VISA. Adresse in **Einstellungen →
    Geräte → Multimeter im Netzwerk (Rigol DM858/DM858E)**, mehrere durch Komma.
  - **Kachel:** Messwert, Messfunktion, Messbereich, Geschwindigkeit; Überlauf als „OL“. Umschalten am Gerät zieht
    die Kachel nach. In der Übersicht Messwert, Funktion und Bereich.
  - **12 Messfunktionen:** Gleich-/Wechselspannung, Gleich-/Wechselstrom, Widerstand 2-/4-Draht, Kapazität, Frequenz,
    Periodendauer, Durchgang, Diode, Temperatur. Bereiche je nach Modell.
  - **Testablauf:** Funktion, Bereich und Geschwindigkeit einstellen; je Messgröße eine Lese-Aktion mit Prüfung und
    Variable. Sie scheitert, wenn das Gerät etwas anderes misst oder überläuft. Prüfgrenzen mit 6 Nachkommastellen.
  - **Verlauf, Aufzeichnung, Laufbericht:** je Messgröße eine eigene Kurve mit fester Einheit.
  - **Netzwerk/MCP und Verbund:** lesen, steuern, Lese-Aktionen mit Messwert in `reading`; Partnerkachel bedienbar.
  - **Simulationsmodus:** simuliertes DM858E (`dmm:SIM`).
  - Jedes Multimeter hat einen eigenen Thread: Eine lange Messung oder eine tote Adresse hält kein anderes Gerät auf.
- **Dateiformat 8** (Bausteine 7) für Abläufe mit Multimeter-Schritten; alle anderen behalten ihr Format.

### Geprüft
- Mock: `check_rigol_dm858` (Treiber, pyvisa-Transport gegen einen lokalen SCPI-Server, Verbindungsabbruch und
  Wiederverbinden, Dateiformat, Kachel, Ablauf, REST und Verbund mit zwei Hauptfenstern), dazu alle übrigen Prüfungen.
- Hardware: noch nicht. Am DM858E prüfen: Verbindung über LAN, Dauer der Messung je Funktion, Verhalten der Anzeige am
  Gerät, während LabControl misst (Liste in `device-driver/rigol_dm858e/README.md`).

## [1.0.13] – 2026-12-30

### Behoben
- **Verbund: Alter der Partnerwerte (PI-113 a).** `age_s` einer Partnerkachel (MCP, REST) zählte nur bis zur Abfrage
  beim Besitzer; die Zeit danach auf diesem Rechner fehlte. Sie zählt jetzt mit, und zwar ab der Antwort des Partners.
  Bisher begann sie erst, wenn die Oberfläche den Stand verarbeitet hatte: Hing sie, galt ein alter Stand als frisch.

### Geändert
- **Verbund: nach dem Schalten sofort neu abfragen (PI-113 a).** Nach jeder Bedienung, nach ALLE AUS und nach dem
  Abschalten einzelner Geräte holt LabControl den Stand des Partners sofort und 0,4 s später noch einmal, statt bis zu
  1 s zu warten. Wer unmittelbar nach dem Befehl liest, kann trotzdem noch den alten Messwert bekommen.

### Geprüft
- Mock: `check_partner_link` um Alter, Abfrage nach dem Schalten (Bedienen, ALLE AUS, Fehler) und Beenden erweitert,
  dazu alle übrigen Prüfungen unter Windows.
- Hardware, Nachtrag zu 1.0.12: Das Nachkopieren des Logs auf das echte Netzlaufwerk ist am Pi nachgewiesen. Ein
  mitten im Stück abgebrochenes Anhängen wurde fortgesetzt, die Kopie ist bytegleich und ohne Doppel.

## [1.0.12] – 2026-12-29

### Geändert
- **Log immer lokal, Kopie auf dem Netzlaufwerk (Nutzerwunsch).** Bisher schrieb LabControl `labdash.log` und
  `share_access.log` direkt aufs Netzlaufwerk und nur ersatzweise lokal; was während eines Ausfalls lokal landete,
  kam nie aufs Netzlaufwerk. Anlass: Am 28./29.12. lehnte das Netzlaufwerk jedes Schreiben ab.
  - Geschrieben wird immer in die lokale Datei im Datenordner. Sie bleibt dort, rotiert bei 2 MB mit 10 älteren
    Dateien (Zugriffsprotokoll 1 MB, 3 ältere).
  - Ein eigener Thread hängt jede Minute und beim Beenden das Neue an die Datei auf dem Netzlaufwerk an
    (`log_copy.py`), in Stücken von 64 KB. Nach einem Ausfall wird der Rückstand nachgeholt, auch über einen Neustart hinweg.
  - Bricht das Anhängen mittendrin ab, setzt LabControl an der richtigen Stelle fort: Es fehlt keine Zeile, und
    keine steht doppelt da.
  - Läuft neben dem Fenster eine Kommandozeile, kopiert nur die Instanz mit der Sperre. Die Sperre wird deshalb beim
    Beenden erst nach dem Log freigegeben.
  - Beim ersten Start mit dieser Version kommen auch die alten lokalen Logdateien aufs Netzlaufwerk. Ihre Zeilen stehen
    dort dann hinter neueren.
- Einstellungen → Allgemein zeigt, ob die Kopie aktuell ist, sonst den Grund.

### Geprüft
- Mock: `check_app_logging` neu geschrieben (Anhängen, Rotation lokal und am Ziel, Ausfall, Abbruch mitten in der
  Zeile, Neustart, Rückstand, hängendes Netzlaufwerk, Sperre), dazu alle übrigen Prüfungen unter Windows.
- Hardware: am PC mit dem gestörten Netzlaufwerk (es lehnte Schreiben mit Windows-Fehler 112 ab): lokal alle Zeilen da,
  kein Aufruf wartet, Status nennt den Grund. Offen: Nachkopieren auf das echte Netzlaufwerk, wenn es wieder schreibt,
  und der Betrieb am Pi.

## [1.0.11] – 2026-12-17

### Behoben
- **Generator-Suche belegt fremde CH340-Ports (PI-104 a, PI-105 a, PI-106 a).** LabControl öffnete alle 30 s jeden
  CH340-Port und schickte den Handshake von JDS2915 und MHS-5200A, unabhängig davon, welche Generatoren eingetragen
  waren. Bei belegtem Port versuchte es LabControl alle 3 s erneut. Betroffen war die Konsole des Eval Boards (COM24,
  ebenfalls CH340): boardtest meldete zeitweise „Zugriff verweigert“, die Befehle landeten in der Konsole.
  - **Nur gemerkte Ports:** Von selbst öffnet LabControl nur Ports, an denen schon ein Generator erkannt wurde
    (COM-Name bzw. USB-Pfad, Einstellung `fg_ports`). Beim ersten Start übernimmt es die Ports der bekannten
    Generatoren, z. B. COM21.
  - **Generator suchen …** (Einstellungen → Geräte): einen CH340-Port wählen und einmal absuchen; ein gefundener
    Generator wird gemerkt.
  - **DTR/RTS aus:** Generator-Ports werden mit DTR und RTS aus geöffnet (MHS-5200A: RTS über die
    Hardware-Flusssteuerung, nur DTR aus). Bisher setzte pyserial beim Öffnen beide aktiv, was an einer Reset-Leitung
    eines fremden Geräts einen Reset auslösen kann.
  - **Gerät entfernen …** (Einstellungen → Geräte): ein einzelnes, nicht verbundenes Gerät vergessen. Ein Generator
    verliert dabei seinen gemerkten Port.

### Geprüft
- Mock: `check_fg_ports` (unbekannter Port nie geöffnet, gemerkter schon, Suche von Hand an Konsole und Generator,
  Übernahme, Einstellungen, Reihenfolge DTR/RTS vor dem Öffnen), dazu alle übrigen Prüfungen.
- Hardware: noch nicht. Am JDS2915 (FG 1) und MHS-5200A prüfen, dass sie mit DTR/RTS aus antworten, sobald FG 1
  wieder angeschlossen ist; am PC, dass COM24 nicht mehr geöffnet wird (Log, boardtest).

## [1.0.10] – 2026-12-15

### Geändert
- **canflash-Paket aus neXtBSW (TOOL-422):** `deploy_pi.ps1 -Canflash` übernimmt die erste Zeile einer
  `STAND.txt` im Paket als Stand. Das Paket aus `canflash.py runtime-files` ist kein Git-Ordner, bisher stand dort
  „unbekannt“. Der Kopf des Skripts nennt den Befehl zum Bauen des Pakets.
- **Anforderungen:** PyYAML entfernt, canflash braucht es im Paket nicht. Am Pi kommt mit dem Update `intelhex`
  dazu (über `update_pi.sh`, weil sich `requirements.txt` ändert).

### Geprüft
- Mock: Paket für den Batterie-Simulator gebaut (neXtBSW 2c23fd9d1, BattSimFW 57182c9 = 0.5.8, frischer Build),
  16 Dateien, kein Schlüssel. Abbild bis auf die eingebettete Commit-Kennung gleich dem 0.5.8 vom Gerätetermin.
  Kopieren auf den Pi und Flashen am Gerät noch nicht.

## [1.0.9] – 2026-12-15

### Neu
- **Geräte am eigenen CAN-Bus flashen (PI-100 a, PI-101 a, PI-102 b).** Zuerst der Batterie-Simulator: Der
  Rechner, an dessen Bus er hängt (am Pi `can0`), flasht ihn selbst mit canflash aus neXtBSW. Am PC muss dafür
  kein CAN-Adapter an diesem Bus stecken.
  - **Ablauf:**
    - Prüfen: verbunden, Ausgang AUS, kein Testablauf, keine Sicherheitsabschaltung, kein anderer Vorgang.
    - Fernsteuerung AUS. Kommt der Simulator nicht in „Standby, Ausgang 0“, wird nicht geflasht.
    - Kanal freigeben, canflash laufen lassen, Kanal zurücknehmen.
    - Neue Firmware-Version aus 0x121 abwarten.
    - Während des Flashens sendet LabControl kein 0x130. Das fehlende 0x121 löst keine Sicherheitsabschaltung
      aus, denn während eines Testablaufs wird nie geflasht.
  - **Ergebnis:** canflash-Ausgabe, Zeile „Check OK (CRC-32 …)“, Firmware vorher/nachher, Stand des
    Werkzeug-Pakets und der Hinweis auf IO-131 (Kartenzustand räumen, bevor ein Prüfling angeschlossen wird).
  - **REST:** `POST /api/v1/tiles/{id}/flash` mit Datei (Base64) und SHA-256, `GET /api/v1/flash/{id}`. Nur
    diese Route nimmt große Rümpfe an (bis 8 MB), und das nur mit gültigem Token. Geräte des Verbund-Partners
    (`@rechner/…`) reicht LabControl an den Partner weiter.
  - **MCP:** `flash_device(device_id, hex_file)` liest die Datei auf dem eigenen Rechner und schickt sie mit,
    `get_flash(flash_id)` fragt den Stand ab.
  - **Von Hand:** Einstellungen → Geräte → **Gerät flashen …**, Datei vom Netzlaufwerk (`LABCONTROL/firmware`).
  - **Freigabe:** dieselbe wie beim Bedienen (Hauptschalter bzw. Verbund, „Steuern“ für das Gerät).
- **canflash am Pi (PI-100 a):** `deploy_pi.ps1 -Canflash <Ordner>` kopiert das Werkzeug-Paket aus neXtBSW nach
  `~/nextbsw-tools`. Der Stand steht in `STAND.txt`. Schlüsseldateien im Paket brechen das Kopieren ab.
  - canflash läuft mit dem Python von LabControl, wenn der Werkzeug-Ordner kein eigenes `.venv` hat. Dafür gibt
    es neu `intelhex` und `PyYAML` in `requirements.txt`.
  - socketcan-Kanäle gehen als Name an canflash (`--channel can0`), `--project` nennt das Projekt, weil neben
    einer hochgeladenen Datei kein Build-Ordner liegt.
  - **Abhängigkeit:** Das braucht ein canflash, das den Kanal als Text annimmt (neXtBSW-Aufgabe).

### Geprüft
- Ohne Hardware: neues `check_device_flash`.
  - Ablauf mit nachgebildetem Worker und nachgebildetem canflash als echtem Unterprozess: Reihenfolge,
    Check-Zeile, Firmware 0.5.7 → 0.5.8, Hinweis, Stand
  - Ablehnungen: Ausgang an, Testablauf, schon ein Vorgang, falsche SHA-256, keine Firmware-Datei, kein
    Standby (Kanal nie freigegeben), canflash scheitert (Kanal zurück)
  - REST-Upload und Stand, Token vor großem Rumpf, andere Routen weiter höchstens 4 KB, Hauptschalter aus
  - Weiterreichen an den Partner (Ablage)
  - Dialog
- Angepasst: `check_canflash` (socketcan mit Namen erlaubt, Python-Rückfall) und `check_network_share`
  (21 MCP-Werkzeuge).
- Ebenfalls grün: `check_translations`, `check_partner_link`, `check_partner_v2`, `check_partner_devices`,
  `check_verbund_v4`, `check_verbund_read`, `check_io131`, `check_hardware_isolation`, `check_headless_run`,
  `check_battsim`, `check_touch_ui`.
- Nicht geprüft:
  - Weiterreichen eines Uploads PC → Pi mit zwei echten Instanzen
  - MCP-Werkzeug gegen ein echtes Gerät
  - canflash am Pi (wartet auf die neXtBSW-Anpassung)
  - Flashen am Gerät (nur mit Ja des Nutzers)

## [1.0.8] – 2026-12-15

### Neu
- **Ablauf „IO-131 BattSim Kartenzustand raeumen“** (Safety, Regel vom 15.12.2026): räumt nach Einschalten oder
  Flashen des Batterie-Simulators den Kartenzustand ab, bevor eine BCU oder ein Prüfling angeschlossen wird.
  - **Ablauf:** Bestätigung „kein Prüfling angeschlossen“, 1 s Mithören, dann Fernsteuerung EIN, alle Zellen 1,0 V
    und ein, Ausgang EIN etwa 2 s. Danach Ausgang, Zellen und Fernsteuerung aus.
  - **Prüfung:** je Zelle ein Schritt „Istwert unter 0,8 V“ ohne Abbruch. Bestanden heißt bereit zum Anschließen,
    rot nennt die Zellen. Ein Abbruch-Block schaltet Ausgang, Zellen und Fernsteuerung aus.
  - Erzeugt mit `tools/make_testcase_io131.py <Ablauf-Ordner>`. Standard ist der Simulator am Pi, vom PC aus
    gesehen.
- **Lese-Aktionen über Netz und Verbund:** `BS_CELL_READ` (Kanal = Zelle) und `BS_STACK_READ` gehen jetzt über REST,
  MCP (`control_device`) und den Verbund. Sie ändern nichts, die Antwort trägt den Istwert in `"reading"`. In der
  Aktionsliste stehen sie mit `"reads": true`.
  - Ein Ablauf am PC kann damit Zellspannungen am Pi-Simulator prüfen. Bisher scheiterte der Schritt mit „geht über
    den Verbund nicht“.
  - Kommt bei einer Lese-Aktion kein Wert zurück (z. B. älterer Partner), scheitert der Schritt bzw. der
    MCP-Aufruf. Er wird nie mit 0 V weitergeprüft.
- **Simulation:** Der nachgebildete Batterie-Simulator kann einen Kartenzustand nach dem Einschalten nachbilden
  (`inject_card_residue`, in Läufen über `LABCONTROL_SIM_BATTSIM_RESIDUE`, nur im Simulationsmodus).

### Dokumentation
- **Verbund (PI-99):** `pi-verbund.md` rät, den Pi nur über ein Netz (Kabel) anzubinden. Mit Kabel und WLAN fragt
  der Pi den PC über das Kabel an. Ist die Firewall-Freigabe am PC auf die WLAN-Adresse beschränkt, meldet der
  PC „verbunden“ und der Pi „Timeout“.

### Geprüft
- Ohne Hardware: neues `check_io131`. Es prüft die Ablaufdatei und fährt den Ablauf als `labcontrol run
  --simulation` gegen den nachgebildeten Simulator mit dem Zustand vom 15.12. (Zelle 3: 4,97 V, Zelle 6: 4,59 V).
  - räumbar: bestanden
  - Karte hängt: rot mit genau Zelle 3 und 6
  - Gegenprobe nur Fernsteuerung ein/aus: rot mit Zelle 3 und 6
- Ohne Hardware: neues `check_verbund_read`. Es prüft Istwert in `reading` am echten ShareServer, Weitergabe über
  PartnerLink und MCP-Durchreichung sowie „kein Istwert ⇒ Fehler“.
- Ebenfalls grün: `check_network_share`, `check_partner_link`, `check_partner_v2`, `check_partner_devices`,
  `check_verbund_v4`, `check_verbund_sync`, `check_battsim`, `check_battsim_tile`, `check_battsim_log`,
  `check_headless_run`, `check_abort_block`, `check_confirm_wait`, `check_hardware_isolation`,
  `check_translations`.
- Nicht geprüft:
  - Lauf vom PC über den Verbund mit zwei echten Instanzen
  - Ablauf am Gerät (Gerätetest nur mit Ja des Nutzers)

## [1.0.7] – 2026-12-01

### Neu
- **Display-Schoner am Pi (PI-96 c, PI-97 a, PI-98 a).**
  - **Abschalten:** Nach einstellbarer Zeit ohne Berührung geht das Display aus (**Einstellungen → Allgemein →
    Display aus nach:**, Standard 10 min, „nie“ schaltet ihn ab). Die Zeile gibt es nur im Touch-Profil unter
    Linux/Wayland. Ausgeschaltet wird über den Energiesparmodus des HDMI-Ausgangs (`wlopm`), dazu legt sich ein
    schwarzes Vollbild darüber.
  - **Wecken:** Eine Berührung irgendwo weckt das Display und löst selbst nichts aus. Auch eine Berührung, die
    das schwarze Bild verfehlt, wird geschluckt.
  - **Wach bleiben:** Während eines Testablaufs bleibt es an, auch bei einem Ablauf des PCs mit Geräten des Pi.
    Wecken und die Wartezeit neu starten: Sicherheitsabschaltung, ALLE AUS, Ende eines Ablaufs und ein
    Bestätigungsschritt.
  - **Eingabe erkennen:** über `swayidle`. Beim Beenden schaltet LabControl das Display wieder an.
  - **Rückweg:** Wird ein Display im Energiesparmodus nicht dunkel, schaltet `"display_sleep_mode": "black"` in
    `settings.json` auf nur schwarzes Bild um.
  - **Am PC** ändert sich nichts.
- Geprüft (nur Oberfläche, `swayidle`/`wlopm` nachgebildet, simulierte Uhr, keine Hardware): neues
  `check_display_sleep` deckt ab:
  - Abschalten nach der Wartezeit und Wachhalten durch Eingabe
  - Druck und Loslassen auf dem schwarzen Bild
  - verfehlte Berührung und Taste lösen nichts aus
  - Testablauf, Ereignisse und Rückfall
  - „nie“, Beenden, Modus „black“
  - Einstellung und Texte

  Außerdem grün: `check_translations`, `check_touch_ui`, `check_control_tab`, `check_touch_focus`,
  `check_verbund_v4`.
- Am Pi mit Hardware geprüft (Display mit USB-Touch „QDTECH MPI7002“ an HDMI-A-1):
  - Das Display zeigt kurz „No signal“ und wird dann ganz dunkel.
  - Eine Berührung an einer leeren Stelle weckt es, auch nach über einer Stunde Standby, ohne etwas auszulösen.
  - Der Weg über `swayidle` (Berührung trifft das schwarze Bild nicht) weckt ebenfalls.
  - Bis wieder ein Bild erscheint, vergehen etwa 2 s, so lange braucht der Monitor nach dem Energiesparmodus.

### Dokumentation
- **Neu: `ENTSCHEIDUNGEN.md`** mit allen getroffenen Entscheidungen PI-1 bis PI-95 (Wahl und Anmerkung), auf
  die CHANGELOG und Code verweisen. Bisher standen sie nur im Entscheidungsboard.
- **Nachgezogen:** Netzteil im Übergabezustand wird beim Start ausgeschaltet (1.0.5, `bedienung.md`,
  `geraete.md`). Die 200-MB-Grenze löscht nur am Pi, am PC warnt sie (1.0.3). Ein nur lesbares Netzlaufwerk
  liefert weiter Abläufe (1.0.3). UNI-T: am echten Gerät geprüft, Ablaufschritte „Scharf schalten“/„Auf Erfassung
  warten“, scharf schalten nur bis 50 ms/div (1.0.3).

## [1.0.6] – 2026-11-27

### Behoben
- **Touch-Bildschirm (Pi): Knöpfe behalten nach dem Tippen keine Farbe mehr.** Ein getippter Knopf blieb
  fokussiert und damit blau getönt mit hellem Rahmen. So sah z. B. „Handbedienung“ nach dem Ausschalten aus wie
  eingeschaltet. Dazu bleibt am Touch-Bildschirm der Hover-Zustand nach dem Tippen stehen, weil kein Mauszeiger
  die Fläche verlässt. Im Touch-Profil haben Knöpfe deshalb keine Fokus- und Hover-Färbung mehr. Das gilt global,
  in eingefärbten Kacheln, für OUT-Schalter, Preset-Plätze, „Alles AUS“, die −/+ Tasten und die Navigation.
  Während des Drückens ist der Knopf weiter hervorgehoben. Am PC bleibt alles wie bisher, Tastaturfokus und
  Hover sind dort sichtbar.
- Geprüft (nur Oberfläche, keine Hardware): neues `check_touch_focus`. Es zeichnet jeden Knopftyp vor und nach
  einem simulierten Tipp (Fokus und Zeiger darüber): Im Touch-Profil sind beide Bilder gleich, am PC
  verschieden, beim Drücken hervorgehoben. `check_touch_ui`, `check_control_tab`, `check_control_tile_sizes`
  und `check_arrange_overlay` sind grün. Am Pi selbst noch nicht angetippt.

## [1.0.5] – 2026-11-27

### Geändert
- **Netzteil im Übergabezustand wird beim Verbinden ausgeschaltet (PI-94 a).** Beim Beenden übergibt LabControl
  jedes HCS-Netzteil mit 1 V / 0 A und Ausgang EIN (das Gerät hat keine Ausgangstaste). Fand die App es nach dem
  Neustart so vor, bedeutete das erste „Strom setzen“ sofort Spannung am Prüfling, ohne dass „Ausgang EIN“
  geschickt wurde (Pi-Neustart 24.11.: 12 V am Evalboard). Jetzt schaltet LabControl ein Netzteil, das beim
  Verbinden mit Ausgang EIN und 0 A Strombegrenzung steht, auf Ausgang AUS. Ausgang EIN mit Strom > 0 (Hinweis
  „beim Verbinden EIN“, PI-81 a) und Handbedienung bleiben unberührt.
- **Claude (MCP) sperrt Partnergeräte nicht mehr (PI-95 a).** Nutzte Claude über den PC ein Pi-Gerät, war dessen
  Kachel am Pi bis 10 min nach dem letzten Claude-Befehl gesperrt, am PC dagegen bedienbar. Jetzt steht am Pi
  nur „⇄ MCP“, die Kachel bleibt bedienbar – wie bei den Geräten am PC selbst. Die Belegung bleibt: fehlt das
  Lebenszeichen des PCs 3 s, schaltet der Pi wie bisher ab („Aus bei Verbindungsverlust“), fremde Aufrufer
  bekommen weiter 409. Testabläufe sperren unverändert.

### Behoben
- **Anordnen am Touch-Bildschirm (Pi): Kacheln rücken beim Ziehen zur Seite.** Im verkleinerten Abbild bewegte
  sich bisher nur die gegriffene Kachel; wohin sie fällt, zeigte sich erst nach dem Loslassen. Jetzt ordnet sich
  die Ansicht schon während des Ziehens um wie am PC: die gegriffene Kachel hinterlässt einen gestrichelten
  Platz an der Stelle, an der sie landen wird, die anderen Kacheln gleiten zur Seite und machen dort Platz.
  Abgelegt wird genau im gezeigten Platz. Gilt für Übersicht und Steuerung; ein Tipp ohne Bewegung ändert
  weiterhin nichts.
- **Steuerung: Raster manchmal nur ein bis zwei Spalten breit (seit 1.0.4).** Der Generator im UNI-T meldete
  seine neue Größe (eine Spalte), solange er noch zwei Kanäle breit war; die Rasterzelle (wächst nur) wurde
  dadurch rund 580 px breit. Die Meldung kommt jetzt erst, wenn Kanal 2 ausgeblendet ist.
- Geprüft (nur Oberfläche/Simulation, keine Hardware): `check_arrange_overlay` erweitert (Kacheln weichen
  schon beim Ziehen aus, Ablage im gezeigten Platz), `check_control_tile_sizes` erweitert (Zelle nicht breiter
  als nötig), `check_control_tab` (war wegen des Spaltenfehlers rot), `check_unit_mso_awg`, `check_mhs5200a`,
  `check_dashboard_relayout`, `check_touch_ui`, `check_hide_offline_tiles`, `check_scope_tile_offline`,
  `check_translations` grün. Bilder des Ziehens im Touch-Profil 1024 × 600 angesehen. Am Pi selbst noch nicht
  ausprobiert.
- Geprüft für PI-94 a/PI-95 a (nur Mock/Simulation, keine Hardware): `check_psu_found_on` erweitert
  (Übergabezustand und 24 V / 0 A werden ausgeschaltet), `check_verbund_v4` angepasst (Kachel beim Besitzer
  „⇄ MCP“, bedienbar), `check_partner_v2` (Testablauf sperrt weiter), `check_partner_link`,
  `check_partner_devices`, `check_fg_dc_duty`, `check_device_reset`, `check_psu_manual_window`,
  `check_network_share` grün. Am echten HCS erst mit dem nächsten Pi-Neustart.

## [1.0.4] – 2026-11-24

### Geändert
- **Steuerung: J-Link-Kachel eine Rasterzelle statt zwei.** Die Kachel war zwei Zellen hoch, die untere Hälfte leer.
  Die fünf Knöpfe (Prüfen, Reset, Anhalten, Starten, Flashen) stehen jetzt in der Kopfzeile neben Farbe und
  Umbenennen; der Untertitel „J-Link“ (doppelt zum Kachelnamen) entfällt. Die Kachel ist damit so groß wie eine
  Oszilloskop-Kachel (gemessen 298 × 166 px bei 300 × 180 px Zelle).
- **Steuerung: Generator im UNI-T (ein Kanal) eine Spalte breit statt 2 × 2 Zellen.** Modulation und Last standen
  als eigener Kasten neben dem Kanal, darunter blieb viel Platz frei. Jetzt stehen sie unter den Feldern des Kanals
  vor „Ausgang“, ohne eigene Rahmen; die Kachel braucht eine Spalte und zwei Zellen (297 × 364 px). Dafür kürzer:
  „Mod.-Form“, „Mod.-Frequenz“, Untertitel „Generator (…)“, Eingabefelder 140 px, Last 100 px. Generatoren mit
  zwei Kanälen (JDS2915, MHS-5200A) bleiben wie bisher. Kacheln mit gespeichertem Platz bleiben dort; die frei
  gewordene Spalte lässt sich durch Verschieben füllen.
- **Panel-Farben: zehn statt sieben, besser unterscheidbar.** Neu Oliv, Braun und Weinrot; Blau, Türkis, Grün,
  Orange, Violett, Pink und Grau neu abgestimmt. Kleinster Farbabstand (CIEDE2000) zweier Töne im dunklen Theme
  jetzt 14,5 (vorher 8,0 bei Blau/Grau, 11,1 bei Türkis/Grün), im hellen 10,0 (vorher 5,0); Text und gedämpfter
  Text auf jeder Farbe mindestens 4,5:1. Gespeicherte Farben bleiben, nur ihr Ton ändert sich.
- Geprüft (nur Oberfläche bzw. rechnerisch, keine Hardware): neu `check_control_tile_sizes` (unter Windows mit
  echten Pixelmaßen) und `check_panel_tints`; `check_unit_mso_awg`, `check_mhs5200a`, `check_control_tab`,
  `check_translations`, `check_touch_ui`, `check_dashboard_relayout`, `check_arrange_overlay`,
  `check_hide_offline_tiles`, `check_scope_tile_offline`, `check_partner_devices`, `check_jlink`,
  `check_device_reset` grün. In der .exe noch nicht angesehen.

## [1.0.3] – 2026-11-22

### Hinzugefügt
- **Einstellungen → Allgemein: „Nicht verbundene Geräte ausblenden“.** Bisher blieben bekannte, aber getrennte Geräte
  als graue Kachel in der Übersicht stehen; mit dem Häkchen verschwinden sie, die verbundenen rücken auf. Kommt ein
  Gerät zurück, erscheint seine Kachel an ihrer alten Stelle; Verschieben der sichtbaren Kacheln behält den Platz der
  ausgeblendeten. Standard aus (Verhalten wie bisher), gespeichert in `settings.json` (`hide_offline_tiles`). Die
  Steuerungs-Ansicht blendete getrennte Geräte schon vorher aus. Nur Oberfläche geprüft (`check_hide_offline_tiles`
  mit Übersicht und Hauptfenster im Simulationsmodus; `check_dashboard_relayout`, `check_dashboard_detach`,
  `check_arrange_overlay`, `check_touch_ui`, `check_translations` grün), in der .exe noch nicht angesehen.
- **Funktionsgenerator MHS-5200A (MHS-5206A … 5225A) über USB.** Neuer Treiber `device-driver/mhs5200a`
  (serielles Protokoll mit 57600 Baud, RTS/CTS) mit Simulator auf Ebene der seriellen Zeilen. Gleiche Geräteart
  `fg`, Aktionen und Kachel wie der JDS2915; erkannt am CH340-Port nach dessen Handshake und als
  `fg:mhs5200a-<Port>` geführt (der Ablauf-Editor erkennt so die Regeln des Geräts). Zwei Kanäle; Sinus,
  Rechteck, Dreieck, Rampen, Arbiträr 1–16; Tastverhältnis nur bei Rechteck; Offset in Volt (das Gerät rechnet in
  Prozent der Amplitude, LabControl hält ihn beim Amplitudenwechsel fest); −20-dB-Dämpfung bis 2 V automatisch,
  ohne Überhöhung beim Umschalten. Keine Phase: am Gerät ergibt die Einstellung p einen Versatz von 180° − (p mod
  180°). **Am MHS-5225A geprüft**, Ausgang mit dem RTB2002 nachgemessen: `tools/check_mhs5200a.py --hardware`
  grün. Puls und DC lehnt der Treiber ab; Tastgrad-Hinweise in Kachel und Ablauf-Editor kennen jetzt auch „nur bei
  Rechteck“.

### Geändert
- **RTB2002 mit Firmware 02.202 nachgeprüft** (`check_rs_rtb --hardware --signal-ch1` bei 1 und 10 kHz, Signal vom
  MHS-5225A): alle Eigenheiten wie unter 01.210; neu richtig sind die Daten bei 2,5 GS/s (die Grenze 1,25 GS/s
  bleibt für ältere Firmware) und `CHANnel:ZOFFset?`. Zwei Kanäle mit Trigger an CH2 jetzt am Gerät geprüft.
  Der Simulator meldet 02.202.

### Behoben
- **Netzlaufwerk nur lesbar: Abläufe bleiben sichtbar (PI-91 a).** War das Netzlaufwerk nicht beschreibbar (am
  23./24.11. meldete der USB-Speicher an der FRITZ!Box „nicht genug Speicherplatz“), suchten Ablaufliste, REST und
  MCP `list_testcases` nur im leeren lokalen Ordner. Die gemeinsamen Ordner (Abläufe, Bausteine, Varianten) kommen
  jetzt vom Netzlaufwerk, solange es lesbar ist (der Hintergrund-Thread prüft das, die Oberfläche wartet nie
  darauf); Erfassungen und Berichte bleiben wie bisher lokal und werden nachgeschoben. `/api/v1/testcases` nennt
  `source` (`network`, `network_readonly`, `local`, `off`) und `problem`, MCP `list_testcases` dazu einen Hinweis.
  Geprüft: `check_data_store` (neu: nur lesbar, ganz weg), am echten, gerade nur lesbaren Netzlaufwerk (11 Abläufe
  gefunden, Quelle `network_readonly`), `check_runs_api`, `check_network_share`, `check_variants`,
  `check_linked_blocks`, `check_headless_run` grün; in der .exe noch nicht.
- **Am PC keine wartenden Erfassungen mehr löschen (PI-92 a).** Über 200 MB lokal wartender Dateien löschte
  LabControl auch am PC die ältesten – am 24.11. ging so eine nie verschobene Erfassung verloren. Am PC wird jetzt
  nichts gelöscht, sondern einmal gewarnt (Log und Statusleiste); auf der SD-Karte des Pi bleibt die Grenze.
  Geprüft: `check_data_store` (PC: nichts gelöscht, Warnung einmal; Pi: wie bisher).
- **UNI-T: Scharf schalten bei langsamer Zeitbasis (PI-93 c).** Ab 100 ms/div arbeitet das MSO1154HD-S im
  Scan-Betrieb und meldet dauerhaft „SCAN“ statt „READY“; `arm` wurde dann erst beim Auslösen (oder nie) „scharf“
  (Evalboard-Termin 23.11., Fenster 8 s). Scharf schalten (MCP `arm`, Ablaufschritt) geht am UNI-T jetzt bis
  50 ms/div (Fenster bis 0,4 s) und wird darüber sofort mit Meldung abgelehnt, bevor ein Befehl ans Gerät geht;
  `acquire` bleibt bei jeder Zeitbasis erlaubt. Ob „SCAN“ ein Ereignis nach dem Scharf schalten sauber erfasst,
  wird später am Gerät geprüft. Am Gerät geprüft: 50 ms/div → READY nach 0,7 s, 8-s-Fenster abgelehnt ohne
  Gerätebefehl; Simulator: `check_unit_mso`, `check_scope_arm` grün.
- **Log: pyvisa-Fehlermeldungen bei ausgeschaltetem SCPI-Oszilloskop.** pyvisa schrieb jeden gescheiterten
  Verbindungsversuch der Erkennung (alle 10 s) selbst als ERROR mit Traceback ins Log, 5 517 Zeilen an einem Tag.
  Seine eigene Ausgabe kommt jetzt erst ab CRITICAL; die Treiber melden Verbindungsfehler weiter selbst. Geprüft:
  pyvisa-Meldung unterdrückt, eigene Meldungen bleiben (nur Prozess, nicht in der .exe).
- **Getrenntes Oszilloskop stand als „Belegt (andere App?)“ in der Kachel.** Beim Trennen (PicoScope abgesteckt,
  UNI-T nicht mehr erreichbar) setzte die Übersichtskachel den Status auf „belegt“; intern (MCP, `list_scopes`) stand
  es richtig auf „offline“. Jetzt eigener Status „Nicht verbunden“ (auch vor dem ersten gemeldeten Zustand, in der
  Steuerungs-Kachel ebenso); die Statustexte der Oszilloskop-Kachel haben jetzt auch eine englische Fassung. Nur
  Oberfläche geprüft (`check_scope_tile_offline`; `check_control_tab`, `check_partner_link`, `check_translations`,
  `check_partner_devices`, `check_dashboard_relayout` grün), am Gerät und in der .exe noch nicht angesehen.
- **RTB2000: Zeitpunkt 0 an der Triggerflanke auch bei langen Aufzeichnungen.** Ab 200 000 Punkten
  (`ACQuire:POINts`) liefert das RTB2002 die Daten gegen den Kopf verschoben: die Flanke lag rund 50 Punkte
  (zwei Kanäle: rund 28) nach t = 0, bei 5 ms Fenster also 0,8 µs. Der Adapter verschiebt den Trigger-Index um
  die gemessene Tabelle `rs_rtb2000.driver.TRIGGER_DELAY_POINTS`; danach ±5 Punkte. Der Simulator bildet den
  Nachlauf nach, `check_rs_rtb` prüft die Lage der Flanke jetzt auf ±2 (Simulator) bzw. ±10 Punkte (Gerät).

## [1.0.2] – 2026-11-22

### Hinzugefügt
- **Oszilloskop Rohde & Schwarz RTB2000 (RTB2002/RTB2004) über SCPI per LAN.** Neuer Treiber
  `device-driver/rs_rtb2000` (VXI-11 oder SCPI-Socket über `pyvisa-py`, kein NI-VISA nötig) mit SCPI-Simulator,
  `scope_api`-Adapter `rs_rtb_adapter.py` (Daten binär als REAL,32 in Volt, Zeitachse aus dem Kopf der Daten,
  bis 10 Mio. Samples je Kanal, Bandbreite aus `*OPT?`). Das Gerät hängt unter der Geräteart `scpiscope` wie das
  UNI-T MSO1000HD: dieselbe Adressliste, dieselbe Kachel, Erfassungen über Netzwerk/MCP. Neue Weiche
  `scope_api/scpi.py` wählt Treiber und Adapter an der Antwort auf `*IDN?`; der Simulationsmodus zeigt zusätzlich
  `scpiscope:SIM-RTB`. **Am RTB2002 (Firmware 01.210) über LAN geprüft**, auch über die Netzwerk-Schnittstelle:
  `tools/check_rs_rtb.py --hardware` grün, `tools/check_unit_mso.py` weiter grün. Am Gerät gefunden und
  berücksichtigt: 12 × 10 Teilungen, Begrenzung bei 99,9 % des Bereichs (Übersteuerung ab 99,5 %), vom Bedienen
  eingeschaltete Triggerfilter (verschoben den Trigger um 2 µs, werden jetzt abgeschaltet), `*OPC?` vor `SINGle`
  nötig, falsche Daten bei 2,5 GS/s (Adapter bleibt bei 1,25 GS/s), VXI-11 langsam und nach Timeouts ohne freie
  Verbindungen -- Erkennung und Daten laufen darum über den SCPI-Socket (Port 5025, ~1,4 MB/s statt 0,25 MB/s).
  Einzelheiten in `device-driver/rs_rtb2000/README.md`.
- **Scharf schalten / Auf Erfassung warten auch am RTB2000.** Der Adapter unterstützt `cancel`, `on_armed` und
  `on_triggered` (1.0.1, PI-72 a); `check_scope_arm` prüft RTB-Simulator: scharf, Ergebnis nach dem Schalten,
  Abbruch über release. **Nur gegen den Simulator geprüft**, am RTB2002 noch nicht. Im Simulationsmodus gibt es
  jetzt zwei „Oszilloskop (LAN)“: ein Ablauf mit SCPI-Oszilloskop-Schritten braucht dort das Zielgerät in der Zeile
  (`check_scope_arm` entsprechend angepasst).
- **Funktionsgenerator im UNI-T-Oszilloskop (AWG1 der MSO1000HD-S) als eigener Funktionsgenerator (PI-88 b).**
  Neuer Treiber `device-driver/unit_mso_awg` (eigene VXI-11-Verbindung, SCPI-Simulator `mock.py`). Der Generator
  erscheint ohne eigene Einstellung als `fg:<Adresse>:AWG1`, sobald ein eingetragenes UNI-T-Oszilloskop erreichbar
  ist und `AWG1:OUTPut?` beantwortet (ein Modell ohne Generator wird nur einmal gefragt); im Simulationsmodus als
  `fg:SIM:AWG1`. Beim Verbinden wird nichts geschaltet. Dieselben Aktionen wie der JDS2915 (Kurvenform, Frequenz,
  Amplitude, Offset, Tastgrad, Ausgang EIN/AUS) in Kachel, Übersicht, Ablauf, Fernsteuerung/MCP und beim
  Verbund-Partner, mit einem Kanal und ohne Phase; dazu **Modulation** (`FG_MODE_BASE/AM/FM/ASK/FSK/SWEEP`,
  Modulationsform, -frequenz, AM-Tiefe, FM-Hub, Umtastrate, Sprungfrequenz, Wobbelart/-bereich/-zeit) und
  **Lastwiderstand** (`FG_LOAD`, 50 … 1 000 000 Ω). ALLE AUS, Watchdog und Abbruch schalten seinen Ausgang aus
  (direkt, nicht hinter wartenden Aufträgen). Die Kachel zeigt beim UNI-T einen Kanal und einen Kasten „Modulation
  und Last“ mit den Feldern der gemeldeten Art. Beide Generatoren teilen sich Geräteart, Signale und Kachel; was sie
  unterscheidet, steht im Treibermodul (`lab_gui/fg_profiles.py`). Fernsteuerung/MCP listen je Generator nur seine
  Aktionen. Am Gerät gefunden und berücksichtigt: das Oszilloskop hat **eine** Ausgabe für alle Verbindungen
  (Antworten landeten bei der Erfassung -- jetzt Gerätesperre, siehe unten), während eine Erfassung eingerichtet
  wird nimmt es bis ~1,5 s nichts an (Generator darum in eigenem Thread, der DeviceWorker bleibt frei), Last erst
  ab 50 Ω (Handbuch: 1 Ω) und Amplitude/Offset gelten an der eingestellten Last, Tastgrad in RAMP schaltet die
  Ausgabe still auf Rechteck (Tastgrad darum nur bei Rechteck/Puls), ASK-Umtastrate ist `AWG1:FSK:RATio`
  (im Handbuch fehlt sie). Einzelheiten in `device-driver/unit_mso_awg/README.md`.
  **Gegen den Simulator geprüft:** `tools/check_unit_mso_awg.py` (Treiber, Gerätesperre, DeviceWorker mit
  Erkennung/Ablauf/Fernsteuerung/Kachel/ALLE AUS/Abbruch, Ablauf-Modell, Kachel, Übersicht, Verbund) sowie
  `check_fg_dc_duty`, `check_stale_per_device`, `check_partner_devices`, `check_partner_link`,
  `check_operation_log`, `check_abort_block`, `check_unit_mso`, `check_scope_arm`, `check_hardware_isolation`,
  `check_last_switch`, `check_jds66xx`, `check_network_share`, `check_translations` und weitere grün.
  **Am MSO1154HD-S (Firmware V1.01.0081) geprüft**, Ausgang an CH2 gemessen, nur kleine Pegel (≤ 2 Vss,
  ≤ 1 V Offset, ≤ 1 MHz): `check_unit_mso_awg --hardware` grün -- Rechteck mit Tastgrad, Sinus 1 MHz, DC, Ausgang
  AUS, Last 50 Ω, AM/FSK, unbekannter Befehl; über den DeviceWorker: Erkennung, Abfrage während drei Erfassungen
  (Kurven unverfälscht), Ablauf-Aktion, ALLE AUS (16 ms). **Nicht** am Gerät: Kachel und MCP in der laufenden App
  (nur offscreen/Simulator), Frequenzen über 1 MHz, Amplituden über 2 Vss.

### Behoben
- **SCPI-Oszilloskope: eine Erkennung schloss alle Verbindungen des Programms.** `VisaTransport.close()` schloss
  auch den ResourceManager von pyvisa -- den gibt es je Backend nur einmal im Prozess, sein `close()` beendet
  alle Verbindungen darüber (am Gerät gefunden: jede Erkennung alle 10 s trennte den Generator; mit UNI-T und RTB
  zugleich hätte die Erkennung des einen die Erfassung des anderen abgebrochen). Jetzt schließt jede Verbindung nur
  sich selbst (UNI-T- und RTB-Treiber). Dazu am UNI-T: **eine Ausgabe für alle VXI-11-Verbindungen** -- eine
  Gerätesperre je Host lässt nur ganze Abfragen abwechseln (Erfassung, Erkennung, Generator). Am MSO1154HD-S
  geprüft: ohne Sperre brachen Erfassungen bei gleichzeitigen Generator-Abfragen ab, mit Sperre drei Erfassungen
  unverfälscht und keine Fehler; `check_unit_mso --hardware` dabei nicht erneut gelaufen, `check_unit_mso`,
  `check_rs_rtb`, `check_scope_api` (Simulator) grün.
- **UNI-T MSO1154HD-S: Erfassungen am echten Gerät.** Bisher brach jede Erfassung über Netzwerk/MCP mit
  „Lesen von 2 Bytes gescheitert: VI_ERROR_IO“ ab -- der Treiber war nur gegen den Simulator geschrieben. Am Gerät
  (Firmware V1.01.0081) gefunden und behoben: VXI-11-Antworten müssen am Stück gelesen werden (das Gerät meldet
  1024 Byte Empfangsgröße und bricht kleinere Leseanfragen mit Fehler ab), die Präambel kommt als Textzeile, im
  Rohmodus liefert es nur nach `:WAVeform:POINts` mehr als einen Punkt, STARt zählt ab 0 und rückt nach jedem
  Lesen weiter, direkt nach STOP sind die Daten noch unfertig (0,6 s Wartezeit), der Speicher deckt 8 statt 10
  Teilungen ab (Zeitbasis und Vorlauf rechnen damit, t = 0 aus `XORigin`), „scharf“ erst ab Status READY. Stücke
  zu 250 000 statt 25 000 Punkten. Simulator an das Geräteverhalten angepasst. **Am Gerät geprüft** (Adapter
  direkt, Kalibrierausgang 1 kHz an CH1): frei, Auto, Einzeltrigger steigend/fallend, Vorlauf 0/10/20/25/50 %,
  AC-Kopplung, Offset, vier Kanäle, Abtastintervall, Trigger-Timeout, Scharf schalten mit Abbruch;
  `check_unit_mso --hardware` grün; Mock: `check_unit_mso`, `check_scope_arm`, `check_rs_rtb`,
  `check_partner_devices`, `check_partner_link`, `check_battsim` grün. Über die laufende App/MCP noch nicht
  geprüft, danach über MCP in der App (erste 1.0.2-.exe): acquire, measure, get_capture, plot_capture, arm,
  wait_capture, release_scope, Fehlerfälle. Einzelheiten in `device-driver/unit_mso1000hd/README.md`.
- **UNI-T: Fenster und Vorlauf wie angefragt.** Am Gerät verlängert eine größere Speichertiefe oft nur das
  Fenster (die Abtastrate je Zeitbasis ist begrenzt): 2 ms mit 10 % Vorlauf kamen als 8 ms mit 30 % Vorlauf. Der
  Adapter schneidet die Aufzeichnung jetzt auf das angefragte Fenster um den Trigger zu. Am Gerät geprüft
  (Adapter direkt): 20 µs … 100 ms, Vorlauf 0/10/20/25/50 %, Flanke bei t = 0 auf < 0,3 µs.
- **SCPI-Oszilloskope: „scope_busy (Erkennung)“ bei fast jeder Erfassung am UNI-T.** Die Erkennung versuchte
  zuerst den SCPI-Socket (Port 5025, für das RTB2000); das UNI-T lässt ihn unbeantwortet, der Versuch hing 10 s
  -- bei einer Erkennung alle 10 s war das Gerät fast dauernd belegt, und jede neue Verbindung für eine Erfassung
  kostete weitere 10 s. Jetzt begrenzt das Zeitlimit auch den Verbindungsaufbau, und die Erkennung merkt sich je
  Adresse den Weg, der zuletzt geantwortet hat: 0,02 s statt 10 s. Am UNI-T geprüft; RTB nur gegen den
  Simulator (`check_rs_rtb`).
- **UNI-T: Daten binär (WORD) statt als Text, ganze 5M lesbar.** Die Umrechnung aus dem Handbuch ist falsch
  (YORigin ist in Zählwerten, nicht in Volt); richtig ist V = (Zählwert − YREF − YORigin) · YINC -- am Gerät Punkt
  für Punkt gleich den ASCII-Werten (0,2/0,5/1 V/div, Offset 0/−1,5/−3 V). 250 000 Punkte in 0,05 s statt 1,6 s;
  eine Erfassung dauert mit einem Kanal ~2 s statt 3–8 s, mit vier ~5 s statt 18 s. `:WAVeform:POINts` ist die
  Stückgröße, die Gesamtlänge kommt aus `:WAVeform:STOP?` -- vorher wurden bei Speichertiefe 5M nur die ersten
  1 Mio. Punkte gelesen. Am Gerät geprüft (5 Mio. Punkte in 3,3 s, alle Fälle von oben erneut grün,
  `check_unit_mso --hardware` grün); Simulator liefert WORD wie das Gerät.
- **UNI-T: Warnung bei begrenztem Offset.** Das Gerät begrenzt `CHANnel:OFFSet` ohne Fehlermeldung auf ±8 Teilungen
  (0,1 V/div → ±0,8 V); der Adapter liest die Mitte zurück und warnt jetzt. Am Gerät geprüft (±0,4 V um 3 V → Warnung,
  ±2 V um 3 V → keine).
- **Einstellungen → Netzwerk-Freigabe: Haken nach dem Start leer.** Die Freigabe galt, aber die Haken „Lesen“,
  „Steuern“ und „Messen“ standen leer, bis man einmal klickte: der gespeicherte Stand wurde nur auf Zeilen
  angewendet, die es beim Laden schon gab, die Geräte werden aber erst danach erkannt. Die Tabelle merkt sich den
  Stand jetzt und wendet ihn auf jede neue Zeile an. Nur Oberfläche geprüft (`check_share_table_order`, schlägt mit
  dem alten Stand fehl; `check_network_share`, `check_partner_link` grün), in der .exe noch nicht angesehen.
- **Kurvenbild: Kanäle CH1…CH4 farbig.** Die Farbtabelle kannte nur die PicoScope-Kanäle A…D; bei UNI-T und R&S
  (CH1…CH4) waren alle Kurven, Legenden und die Triggerlinie schwarz und nicht zu unterscheiden. Jetzt CH1 blau,
  CH2 rot, CH3 grün, CH4 gelb wie A…D -- gilt für MCP `plot_capture` und das Fenster „Kurve“. Mit dem Simulator
  geprüft (Bild mit vier Kanälen, `check_scope_api`, `check_unit_mso`, `check_rs_rtb`).

## [1.0.1] – 2026-11-15

### Hinzugefügt
- **Uhr in der Leiste oben.** Ganz links vor dem Sicherheits-Chip steht jetzt die Systemzeit (hh:mm:ss) als
  neutraler Chip, am PC und in der Touch-Bedienung; das Datum steht im Tooltip. Feste Breite, damit die Leiste
  nicht mit jeder Sekunde springt. Mock-verifiziert (`check_touch_ui`, Bilder offscreen hell/dunkel); in der .exe
  und am Pi-Display noch nicht angesehen.
- **Ablaufzeilen mit der Maus verschieben.** Im Testablauf-Editor lässt sich eine Zeile an ihrer Nummer
  (Spalte „#“) greifen und an eine neue Stelle ziehen; eine Linie zeigt beim Ziehen die Einfügestelle. Es gelten
  dieselben Regeln wie bei den Pfeil-Knöpfen: ein Baustein wandert über seine Kopfzeile als Ganzes, eine Zeile
  landet nie mitten in einem fremden Baustein, Mitgliederzeilen bleiben in ihrem Baustein. Ein Klick auf „#“ der
  Kopfzeile klappt den Baustein weiter ein und aus. Mock-verifiziert (`check_row_drag`, echte Mausereignisse
  offscreen); in der laufenden App am PC noch nicht ausprobiert.
- **Status-Chips auch für Partnergeräte.** Die Chips oben zeigten nur die Geräte des eigenen Rechners. Jetzt hat
  jedes Gerät des Verbund-Partners, das als Kachel erscheint, einen eigenen Chip mit „⇄“. Im Tooltip und in der
  Liste „Gerätezustand“ steht der Rechnername davor („Pi · NT 16V-30A“). Bricht die Verbindung ab, zeigen die Chips
  „✕“; bei „Verbund aus“ verschwinden sie. Kachelfarben vergibt für Partnergeräte weiter nur der Besitzer.
  Mock-verifiziert (`check_partner_link`); in der laufenden App an PC und Pi noch nicht.
- **PicoScope, UNI-T und J-Link auch beim Verbund-Partner (PI-67 a).** Pi und PC zeigen jetzt dieselben Kacheln:
  Oszilloskope und J-Link des Partners erscheinen in Übersicht und Steuerung, mit Status-Chip „⇄“. Das Oszilloskop
  zeigt Status (frei, belegt, Verbunden (MCP)), Modell und Seriennummer, der J-Link Ziel, Zielspannung und die
  letzte Bedienung mit Ergebnis. Es sind reine Anzeige-Kacheln: Erfassen, Trennen, Kurve, PicoScope 7, Prüfen,
  Reset und Flashen gibt es nur an dem Rechner, an dem das Gerät hängt; Umbenennen und Kachelfarbe gehen wie bei
  den anderen Partnerkacheln an den Besitzer. Im Testablauf-Editor stehen sie nicht zur Auswahl. Claude sieht sie
  in `list_devices`, steuern kann es sie nicht (`control_available` false, Aktion → `control_not_permitted`). Die
  Freigabe liefert dafür Modell/Seriennummer und den J-Link-Stand mit; Oszilloskop und J-Link gelten dort nicht
  mehr nach 2 s als veraltet (sie melden nur Änderungen). Mock-verifiziert (`check_partner_devices`,
  `check_partner_link`; Gegenprobe ohne Änderung schlägt fehl); an PC und Pi noch nicht.
- **Testablauf: „Bestätigung“ und „Warten seit Aktion“ (PI-71 a).** Für Evalboard-Abläufe, bei denen jedes Aus/Ein,
  Flashen und jeder J-Link-Schritt ein ausdrückliches Ja braucht und Zeitregeln gelten. Beide im Einfügen-Menü.
  - **Bestätigung:** Zeile mit Text; der Lauf hält an und zeigt im Fenster eine Rückfrage mit **Weiter** und
    **Abbrechen**. Abbrechen (auch Escape/Schließen) wirkt wie Stop: Lauf aus, ALLE AUS. Die Rückfrage ist nicht
    modal (ALLE AUS bleibt erreichbar), hat keinen Standardknopf (ein verirrtes Enter bestätigt nichts) und folgt im
    Touch-Profil dem üblichen Dialogmuster. Über REST/MCP sichtbar (`waiting` in `/api/v1/runs/{id}` und
    `run_waiting` in `/api/v1/status`, Meldung „wartet auf Bestätigung: …“), aber bewusst nicht bestätigbar.
  - **Warten seit Aktion:** Gerät, Aktion, „≥ … s“ – wartet, bis seit der letzten Ausführung der Aktion an dem Gerät
    mindestens so lange vergangen ist (z. B. ≥ 65 s seit Netzteil „Ausgang EIN“). Partnergeräte und Rollen gehen wie
    in Aktionszeilen. Bezug ist die Quittung der Aktion **im laufenden Ablauf**; kam sie noch nicht vor, wartet der
    Schritt die volle Zeit. Bewusst nicht der Schaltzeitpunkt aus dem Worker: Kachel, Frontplatte oder der Partner
    selbst können dazwischen geschaltet haben, ohne dass dieser Rechner es weiß – die volle Zeit ist dann die
    sichere Annahme (seit PI-77 a zählt jede Schaltung über LabControl, siehe „Geändert“). „(automatisch)“ passt auf jedes Gerät der Art (jüngster Treffer zählt), die Frist läuft auf
    einem genauen Timer und gilt auch nach Anhalten als Mindestzeit.
  - Bericht und Laufaufzeichnung vermerken „bestätigt“/„abgebrochen“ und die tatsächliche Wartezeit.
  - Ohne Fenster (`labcontrol run`) startet ein Ablauf mit Bestätigung nicht (Exit 3 mit Meldung), statt mitten im
    Lauf abzubrechen oder still weiterzulaufen.
  - Dateiformat 4 (Bausteine: 3) nur für Abläufe mit diesen Schritten: ältere Versionen lehnen sie mit Meldung ab,
    statt die Bestätigung als unbekannten Schritt still zu überspringen. Andere Abläufe bleiben Format 2/3.

  Mock-verifiziert (`check_confirm_wait`: Format/Laden, Runner mit und ohne vorherige Aktion, Partner, Bestätigen,
  Abbrechen, Stopp per HTTP, Status über REST, Touch-Profil, Bericht, Kommandozeile; Gegenprobe ohne die Änderung
  schlägt fehl); am Gerät noch nicht.
- **Oszilloskop scharf schalten und auf Erfassung warten (PI-72 a, PI-73 a).** Bisher lieferten Oszi-Schritte nur
  einen Kennwert aus einer sofortigen Blockerfassung, und `acquire` über MCP blockierte bis zu 30 s auf den
  Trigger – dazwischen ließ sich nichts schalten. Jetzt gibt es einen gemeinsamen Erfassungskern im Scope-Dienst,
  den Ablauf und REST/MCP nutzen:
  - **Testablauf, PicoScope und UNI-T MSO1000HD** (das UNI-T hat damit erstmals Ablaufschritte, Gerät „Oszilloskop
    (LAN)“): **Scharf schalten** (Kanal = Quelle, Bereich, Tastkopf, Kopplung, Flanke, Pegel, Fenster, Vortrigger
    über „Oszilloskop-Parameter…“) ist fertig, sobald das Gerät auf den Trigger wartet; die folgenden Schritte
    laufen weiter (z. B. Generator aus, 12 V ein). **Auf Erfassung warten** (Höchstzeit, Kennwert, Kanal) holt das
    Ergebnis; kein Trigger in der Höchstzeit = Schritt fehlgeschlagen mit Meldung. Der Kennwert (V, s, Hz, %) ist
    prüfbar und in eine Variable speicherbar wie bei den bisherigen Oszi-Schritten; der Bericht zeigt die Kurve als
    Bild und nennt die CSV-Datei (Abschnitt „Oszilloskop-Erfassungen“, in `run-result.json` `scope_captures`).
    Getriggert, aber die Daten werden noch gelesen (UNI-T: 250 kS als ASCII), zählt nicht als „kein Trigger“.
  - Stop, Fehler und Laufende brechen eine noch scharfe Erfassung ab und geben das Oszilloskop frei; während des
    Laufs sind Erfassungen über Netzwerk/MCP an diesem Gerät gesperrt (eine scharfe MCP-Erfassung wird beim Start
    abgebrochen). Nicht im selben Ablauf mit den alten Kennwert-Schritten am selben PicoScope, nicht an
    Partner-Oszilloskopen und nicht ohne Fenster (der Lauf startet dann nicht).
  - **MCP/REST:** neue Werkzeuge `arm` (kehrt sofort mit `capture_id` zurück, scharf bis `arm_timeout_s`, höchstens
    3600 s) und `wait_capture` (Ergebnis wie `acquire`, ohne Trigger nach `timeout_s` `state: "armed"`);
    `get_capture` mit der Kennung zeigt vorher den Zustand, `release_scope` bricht ab, `list_scopes` meldet
    `armed`. Endpunkte `POST /api/v1/scopes/{id}/arm` und `POST /api/v1/captures/{cid}/wait`. `acquire` und die
    Haltezeit von 60 s bleiben wie sie sind.
  - Jedes Oszilloskop hat jetzt einen eigenen Thread im Scope-Dienst (vorher einer für alle), damit eine wartende
    Erfassung das andere Gerät und das Trennen nicht blockiert. Das Öffnen des UNI-T wartet bis zu 3 s auf eine
    laufende Erkennung, statt mit `scope_busy` abzubrechen.
  - Dateiformat 5 (Bausteine: 4) nur für Abläufe mit diesen Schritten; andere bleiben Format 2/3/4.

  **Nur Mock geprüft** (`check_scope_arm`: Kern mit PicoScope-Mock und UNI-T-Simulator, REST, echter MCP-Server,
  Format, Editor, Hauptfenster mit Lauf per HTTP inkl. Timeout, Stopp und langsamem Lesen; dazu `check_confirm_wait`,
  `check_scope_api`, `check_unit_mso`, `check_network_share` scopes/app, `check_translations`). Am echten
  PicoScope und UNI-T noch nicht – Abbruch (`ps2000_stop` bzw. `:STOP`) und Scharf-Meldung sind dort zu prüfen.
- **Testablauf: „Warten auf Freigabe“ und MCP-Werkzeug `continue_run` (PI-74 a).** Ein eigener Schritt, den ein
  Programm freigibt (Skript, CI, Claude über MCP), etwa wenn außerhalb von LabControl geflasht wird. Die
  „Bestätigung“ bleibt unverändert nur am Bildschirm – am Ablauf ist so sichtbar, ob ein Mensch oder ein Programm
  weiterschaltet.
  - Zeile mit optionaler **Kennung** (z. B. `flash_ok`) und **Höchstzeit** „≤ … s“; im Einfügen-Menü. Ohne
    Freigabe in der Höchstzeit ist der Schritt fehlgeschlagen („keine Freigabe … – Höchstzeit abgelaufen“, ALLE
    AUS). Anhalten (Debuggen) hält die Höchstzeit an; eine Freigabe während der Pause wirkt nach „Weiter“.
  - Freigabe über `POST /api/v1/runs/{id}/continue` (`key`, `step`, `by` optional) bzw. MCP
    `continue_run(run_id, key, step)`. Nur mit Steuerrecht wie beim Schalten (`403 remote_control_inactive`);
    passen Kennung oder Schritt nicht, `409 release_mismatch` mit dem wartenden Schritt; außerdem `404 unknown_run`,
    `409 not_running`, `409 not_waiting_release`. Wartet der Lauf auf eine Bestätigung, lehnt `continue` mit
    `409 confirm_local_only` ab.
  - `get_run`/`GET /runs/{id}` zeigen `"waiting": {"kind": "release", "key", "step", "timeout_s", "remaining_s"}`
    (auch `run_waiting` im Status), nach der Freigabe die Meldung `released` mit Aufrufer. Bericht und
    Laufaufzeichnung vermerken „freigegeben von <Aufrufer> um <Uhrzeit>“ bzw. den Ablauf der Höchstzeit.
  - Freigeben geht nur über den Server der laufenden Instanz: ohne Fenster (`labcontrol run`) startet ein Ablauf
    mit diesem Schritt nicht (Exit 3 mit Meldung), im Fenster nicht bei ausgeschalteter Netzwerkfreigabe.
  - Dateiformat 6 (Bausteine: 5) nur für Abläufe mit diesem Schritt; andere bleiben beim bisherigen Format.

  **Nur Mock geprüft** (`check_release_step`: Format, Runner, Editor, Hauptfenster mit Freigabe per HTTP, falscher
  Kennung/Schritt, ohne Steuerrecht, Höchstzeit, Bestätigung weiterhin nicht über das Netz, echter MCP-Server mit
  `continue_run`, Kommandozeile; dazu `check_confirm_wait`, `check_scope_arm`, `check_translations`,
  `check_network_share` app); am Gerät noch nicht.
- **Abbruch-Block im Testablauf (PI-76 a).** Ein Ablauf kann einen eigenen Block „Abbruch-Block … Ende“ haben
  (Einfügen-Menü, landet am Ende des Ablaufs, höchstens einer, nur oberste Ebene). Seine Schritte laufen nur bei
  einem Abbruch – Stop (Knopf, REST/MCP), Schrittfehler, verletzte Prüfung bzw. Überwachen-Grenze mit Abbruch,
  „Abbrechen“ bei der Bestätigung, Höchstzeit von „Warten auf Freigabe“, Verbindungsverlust im Verbund –, nie bei
  normalem Ende. Reihenfolge frei, z. B. Generator aus, 1 s warten, 24 V aus, 12 V aus; Geräte, die im Block nicht
  vorkommen, bleiben, wie sie sind.
  - Erlaubt sind Aktionen, die einen Ausgang oder Sollwert setzen (Netzteil, Last, microHIL, Funktionsgenerator,
    Batterie-Simulator, CAN/Restbus), und Warten. Nicht erlaubt (Zeile markiert, Start gesperrt): Prüfungen und
    Lese-Aktionen (können gerade im Fehlerfall scheitern), Bestätigung und Warten auf Freigabe (beim Abbruch soll
    niemand etwas tun müssen), Oszilloskop, J-Link, UDS, XCP und Arbiträrsignal (lange Laufzeit, kein Ausgang),
    Variablen und verschachtelte Blöcke. Der Block darf höchstens 60 s dauern; die Grenze gilt auch zur Laufzeit.
  - Scheitert ein Schritt (Gerät weg, Ablehnung), laufen die übrigen trotzdem; danach werden zur Sicherheit die
    Geräte abgeschaltet, die der Ablauf schaltet (Rückfall auf die Standard-Abschaltung, siehe „Geändert“).
  - Ist beim Abbruch noch eine Aktion des Laufs unterwegs, wartet der Block bis zu 5 s auf deren Quittung. Während
    Block und Abschaltung gilt der Lauf noch als laufend (die Belegung beim Verbund-Partner bleibt, ein zweiter
    Stop ändert nichts); Sicherheitsabschaltung und ALLE AUS führen den Block nicht aus bzw. brechen ihn ab.
  - Bericht („Abschaltung beim Abbruch“ mit den Schritten des Blocks und Ergebnis), Ergebnis-JSON und `get_run`
    (`shutdown`) nennen, ob Abbruch-Block oder Standard-Abschaltung lief, welche Geräte abgeschaltet wurden und
    welche nicht erreichbar waren.
  - Dateiformat 7 (Bausteine: 6) nur für Abläufe mit Abbruch-Block, damit ältere Versionen ihn nicht still
    ignorieren; andere Abläufe bleiben beim bisherigen Format.
- **`POST /api/v1/devices-off`** (Verbund): schaltet nur die genannten Geräte ab (`{"devices": [...], "reason"}`),
  wie ALLE AUS nur mit Token; nicht erreichbare Geräte als `502 devices_off_incomplete` mit `failures`. Damit
  schaltet der Leitstand beim Abbruch die Partnergeräte seines Ablaufs ab; kennt der Partner die Route nicht
  (ältere Version), schaltet er dort zur Sicherheit ALLE AUS.

  **Nur Mock geprüft** (`check_abort_block`: Dateiformat und Regeln, Runner bei Stop/Fehler/Prüfung/Bestätigung/
  Freigabe-Höchstzeit/Verbindungsverlust, nicht bei normalem Ende, Fehler im Block mit Rückfall, Höchstdauer,
  Watchdog und ALLE AUS, RunSession mit Attrappe, Partner, Editor, Hauptfenster in der Simulation mit Stopp per
  HTTP, ALLE AUS-Knopf und `/devices-off`); an PC, Pi und Geräten noch nicht.

### Geändert
- **Abschaltung beim Abbruch nur für geschaltete Geräte und den Auslöser (PI-79 a).** Bisher schaltete jeder
  Abbruch eines Testablaufs alle Geräte ab, auch solche, die der Ablauf nie geschaltet hat – am Termin gingen so die
  24 V einer Endstufe mit aus, deren Netzteil nur in einem Überwachen-Block gelesen wurde. Jetzt schalten Stop,
  Schrittfehler, verletzte Prüfung und Sicherheitsabschaltung (Grenzwert, Messwerte veraltet, Gerät getrennt)
  während eines Laufs ohne Abbruch-Block nur die Geräte ab, an denen der Ablauf eine schaltende Aktion ausführt
  (auch in Bausteinen, über Rollen und im Abbruch-Block), dazu das auslösende Gerät (Quelle der verletzten
  Prüfung/Überwachung, Gerät des gescheiterten Schritts, das Gerät mit Grenzwertverletzung bzw. das veraltete).
  Nur gelesene Geräte bleiben, wie sie sind – auch beim Verbund-Partner, der nur noch diese Geräte abschaltet statt
  ALLE AUS. Die Sicherheitsabschaltung im Lauf führt den Abbruch-Block nicht aus. Unverändert: ALLE AUS/NOTAUS
  (Knopf, REST, MCP `all_off`) und eine Sicherheitsabschaltung ohne Lauf schalten alles ab; der
  Verbindungsverlust-Schutz im Verbund (PI-68) bleibt; Läufe von der Kommandozeile enden weiter mit ALLE AUS.
  „Am Ende ALLE AUS“ greift nur noch bei normalem Ende, nicht nach Fehler/Abbruch. Der Editor zeigt unter der
  Tabelle „Beim Abbruch aus: <Geräte>“ bzw. „Abbruch-Block: <Geräte>“, Einzelheiten im Tooltip. MCP-Texte zu
  `stop_run`/`get_run` angepasst. **Nur Mock geprüft** (`check_abort_block`; angepasst `check_confirm_wait`,
  `check_release_step`, die bisher ALLE AUS nach Abbrechen/Fehler erwarteten); an Hardware noch nicht.
- **„Warten seit Aktion“ zählt jede Schaltung über LabControl, auch im Verbund (PI-77 a).** Bisher galt nur die
  Ausführung im laufenden Ablauf; ein Aus/Ein an der Kachel kurz vor dem Lauf blieb unbemerkt, und „Resets ≥ 65 s
  auseinander“ am Evalboard ließ sich so nicht sicher einhalten. Jetzt merkt sich der Besitzer eines Geräts (der
  Rechner, an dem es steckt) je Gerät und Aktion Zeitpunkt und Herkunft jeder **erfolgreichen** Schaltung: Kachel,
  Preset, Ablauf, MCP/REST, gekoppeltes Programm, Befehl des Verbund-Partners, ALLE AUS, J-Link-Bedienung.
  Abgelehnte oder fehlgeschlagene Befehle und Lesen zählen nicht, die Frontplatte auch nicht (nicht erkennbar).
  Über die Freigabe meldet jede Kachel das neue Feld `last_switch` mit dem **Alter** in Sekunden statt einer
  Uhrzeit – so spielt die Uhrabweichung zwischen PC und Pi keine Rolle. Ein Ablauf am Partner nutzt diesen Stand
  aus dem sekündlichen Abgleich; wäre die Frist laut einem Stand von vor dem Schrittbeginn schon um, wartet er auf
  den nächsten Abgleich (höchstens etwa 1 s, ohne neuen Stand nach 5 s die volle Zeit). Eine Schaltung während des
  Wartens verlängert die Frist. Volle Zeit, wenn nichts bekannt ist: nach einem Neustart von LabControl, ohne
  Verbindung zum Partner, bei einem Partner mit älterer Version. Bericht und Laufaufzeichnung vermerken Alter und
  Herkunft („Ausgang EIN zuletzt vor 42.0 s (Kachel am Pi) – wartet 23.0 s“) bzw. den Grund für die volle Zeit.
  Dateiformat unverändert. Nur Mock geprüft (`check_last_switch`: Worker verbucht Kachel/Preset/Ablauf/MCP/
  Verbund/ALLE AUS, nicht Lesen/Fehlschläge; Runner mit Auskunft, altem Stand, Verbindungsabbruch; zwei
  Hauptfenster: Kachel und MCP am Besitzer, Partner-Befehl beim Besitzer verbucht und im Ablauf am Partner
  berücksichtigt; dazu `check_confirm_wait`, `check_release_step`, `check_partner_link`, `check_partner_v2`,
  `check_network_share`, `check_verbund_sync`, `check_operation_log`, `check_battsim_log`, `check_translations`);
  an PC und Pi noch nicht.
- **Touch-Bedienung ohne Vollbild-Knopf.** Am Pi läuft LabControl als Kiosk immer im Vollbild; der Knopf oben
  rechts verließ nur versehentlich den Kiosk. In der Touch-Bedienung fehlt er jetzt, am PC bleibt er.
  Mock-verifiziert (`check_touch_ui`); am Pi-Display noch nicht angesehen.
- **Abschalten bei Verbindungsverlust je Gerät wählbar (PI-68 a).** Bisher schaltete der Besitzer alle vom
  Partner belegten Geräte ab, wenn dessen Lebenszeichen 3 s ausblieb (Testablauf oder Claude über den PC). Im WLAN
  kam das bei kurzen Aussetzern vor und schaltete das Netzteil des Evalboards am Pi mitten im Betrieb ab. Jetzt
  hat die Freigabe-Tabelle (Einstellungen → Netzwerk) die Spalte „Aus bei Verbindungsverlust“. Standard ist
  weiter „abschalten“. Ohne Haken hebt der Besitzer nur die Belegung auf, und das Gerät bleibt, wie es ist – etwa
  das Netzteil, das ein Board dauerhaft versorgt. Der Haken gilt am Rechner, an dem das Gerät hängt. Unverändert:
  Der Leitstand bricht einen Ablauf nach 3 s ohne bestätigtes Lebenszeichen ab. Mock-verifiziert
  (`check_partner_v2`: ohne Haken bleibt der Ausgang EIN, mit Haken aus nach etwa 3 s; `check_verbund_v4`); an
  PC und Pi noch nicht.

### Behoben
- **Fehlermeldung fehlte in `get_run` bei Läufen im Fenster.** Scheiterte ein Schritt, blieb `error` im
  Laufregister leer – über REST/MCP war nur „error“ als Status zu sehen, nicht warum. Ursache: Der Lauf endete
  schon im selben Signal, bevor das Fenster die Meldung eintragen konnte. Jetzt übernimmt das Register sie beim
  Laufende aus der Laufaufzeichnung (mit Meldung `failed` vor `end`). Mock-verifiziert (`check_release_step`
  window, Start per HTTP und im Fenster; Gegenprobe ohne Korrektur schlägt fehl; `check_scope_arm` liest die
  Meldung wieder über das Register); am Gerät noch nicht.
- **Vollbild-Knopf am PC schief und zu hoch.** Das Symbol saß links von der Mitte (der Abstand für einen
  Menüpfeil aus dem Theme galt auch hier), und der Knopf war höher als „ALLE AUS“ daneben. Jetzt sind beide
  gleich hoch, das Symbol mittig. Mock-verifiziert (`check_touch_ui`, Bild offscreen); in der .exe am PC noch
  nicht angesehen.
- **Übersicht wurde nach einer Oszilloskop-Erfassung höher.** Nach der ersten Erfassung über Netzwerk/MCP bekam
  die Oszilloskop-Kachel eine Zeile „Letzte Erfassung“ dazu, mit ihr wuchs die ganze Übersicht; dasselbe kurz bei
  „Trennen“. Jetzt stehen „Trennen“ und „Kurve“ als Symbole in der Zeile von „PicoScope 7 öffnen“, ihr Platz ist
  immer reserviert, Uhrzeit und Kennwerte der Erfassung stehen im Tooltip von „Kurve“. Die Kachel bleibt so hoch
  wie vorher. Ausführlich zeigt die Erfassung weiter die Kachel unter Steuerung. Mock-verifiziert (Höhe vor/nach
  einer Erfassung offscreen gemessen, PC und Touch; `check_network_share`); in der .exe noch nicht angesehen.
- **Gelöschte Geräte blieben beim Verbund-Partner sichtbar.** „Nicht verbundene Geräte löschen“ entfernte ein
  Gerät aus Kacheln, Einstellungen und Editor, nicht aber aus der Netzwerk-Freigabe – der Partner bekam es weiter
  geliefert und zeigte eine getrennte Kachel (am Pi: der gelöschte Funktionsgenerator an COM20 des PCs). Jetzt
  verschwindet es auch dort. Mock-verifiziert (`check_device_reset`, Gegenprobe ohne Korrektur schlägt fehl);
  am Pi noch nicht, dafür brauchen PC und Pi den neuen Stand.
- **Falsche OVP/OCP-Warnung in der Kachel eines Partner-Netzteils.** Am PC zeigte die Kachel eines Netzteils am Pi
  „Spannung (12V) liegt über der OVP-Schwelle (1V) … Strom (0.5A) liegt über der OCP-Schwelle (0A)“, obwohl das
  Netzteil mit 12 V lief. OVP/OCP des Partners sind am Leitstand unbekannt (die Felder sind dort ausgeblendet und
  standen auf ihrem Startwert 1 V / 0 A); die Warnung schaltete sich trotzdem wieder sichtbar. Jetzt entfällt sie
  in Partnerkacheln – Grenzwerte prüft der Besitzer. Mock-verifiziert (`check_partner_link`, Gegenprobe ohne
  Korrektur schlägt fehl); am Gerät (HCS16 am Pi, PC-App) noch nicht, dafür braucht die PC-App den neuen Stand.
- **Testablauf mit Funktionsgenerator brach nach 2–3 s ab (PI-78 a).** Jeder Lauf mit einem Generator-Schritt
  endete mit „Messwerte veraltet für Gerät 'fg:…'“, auch in einem reinen Warteschritt. Ursache: Der Watchdog
  bekam vom Generator nie ein Lebenszeichen (nur Netzteil, Last, CAN und microHIL meldeten sich bei ihm), und der
  Generator wurde ohnehin nur alle 2 s abgefragt. Dasselbe galt für den Batterie-Simulator. Jetzt:
  - Der gemeldete Zustand von Generator und Batterie-Simulator zählt für den Watchdog.
  - Die Frist bis „veraltet“ gilt je Geräteart: Funktionsgenerator 5 s (steht im Treiber), alle anderen weiter
    2 s. Sie gilt gleich für Watchdog, Bedingungen im Ablauf, „stale“ der Netzwerk-Freigabe/MCP und das Display.
    Partnergeräte (`@<rechner>/<id>`) bekommen sie über ihre Geräteart; der Besitzer setzt „veraltet“ in der
    Kachel mit derselben Frist, ein Partner-Generator gilt daher nicht mehr nach 2 s als getrennt.
  - Der Generator wird alle 0,5 s statt alle 2 s abgefragt, je Zyklus aber nur der Ausgang (beide Kanäle) und
    drei weitere Einstellungen der Reihe nach: 4 statt 12 serielle Abfragen. EIN/AUS am Gerät steht nach
    spätestens 0,5 s in der Kachel, die übrigen Einstellungen nach etwa 2 s. Nach einem eigenen Schreibbefehl
    wird nur das betroffene Feld sofort zurückgelesen (bei Form und Frequenz auch die Amplitude, die das Gerät
    still begrenzen kann) statt aller 12. Ein langsamer Generator-Zyklus wird wie bei den anderen Geräten mit
    „Poll-Zyklus langsam“ geloggt.

  Nur Mock geprüft (`check_stale_per_device`: Watchdog mit verstellter Uhr, Partnerkachel über LiveState und
  Freigabe, Abfrage gegen eine Nachbildung der Registerbank; Gegenprobe auf dem alten Stand schlägt fehl;
  `check_jds66xx`, `check_partner_devices`, `check_partner_link`, `check_network_share`, `check_confirm_wait`,
  `check_reconnect_async`, `check_last_switch` unverändert grün); am JDS2915 (COM21) noch nicht.
- **ALLE AUS meldete nicht erreichbare Geräte nicht; Netzteil morgens EIN (PI-81 a).** Befund aus dem Pi-Log: Am
  Abend war HCS16 per Verbund eingeschaltet, um 19:58:14 antworteten beide Netzteile nicht mehr („getrennt“), 4 s
  später fuhr der Pi herunter. Das ALLE AUS beim Beenden fand kein Netzteil mehr vor und schaltete nichts – ohne
  das zu melden. Die HCS-34xx behalten ihren Ausgang selbst, morgens standen sie auf EIN. Entscheidung a:
  sichtbar machen, nichts automatisch schalten.
  - **ALLE AUS nennt, was es nicht erreicht hat:** jedes Gerät mit Ausgang (Netzteil, Last, Generator, microHIL),
    das in dieser Sitzung verbunden war und beim ALLE AUS nicht mehr verbunden ist oder nicht antwortet, steht als
    WARNING „… nicht verbunden (getrennt vor … s, zuletzt Ausgang EIN) – Ausgang unbekannt“ im Log, dazu eine
    Sammelzeile. Wird ein Gerät mit Ausgang EIN getrennt, steht das schon beim Trennen im Log. Die Statuszeile
    zeigt „ALLE AUS: nicht erreichbar, Ausgang unbekannt: …“, `POST /api/v1/all-off` (MCP `all_off`) liefert die
    Geräte in `unreachable`, ALLE AUS am Verbund-Partner meldet dessen Liste ebenso. Bricht ALLE AUS einen
    Testablauf ab, wartet die Abschaltung auf diese Rückmeldung und der Bericht (Abschnitt „Abschaltung beim
    Abbruch“), `run-result.json` und `get_run` nennen die Geräte unter „Nicht erreichbar (Ausgang unbekannt)“
    bzw. `shutdown.unreachable`. Beim Abschalten einzelner Geräte (Abbruch eines Laufs, `POST /devices-off` vom
    Partner, abgelaufene Belegung) gilt dasselbe für den Log. Simulierte Geräte, die man abschaltet, zählen nicht.
  - **Chip „beim Verbinden EIN“ in der Netzteil-Kachel:** findet LabControl beim Verbinden (Start oder
    Wiederverbinden) ein Netzteil mit Ausgang EIN und Strombegrenzung > 0 vor, zeigt die Kachel einen gelben Chip
    (Sollwerte im Tooltip) und der Log eine WARNING. Er verschwindet, sobald das Netzteil über LabControl geschaltet
    wird (Ausgang, Spannung, Strom, Speicherplatz, Handbedienung – von der Kachel, aus einem Ablauf, über MCP oder
    den Partner), es Ausgang AUS meldet oder getrennt wird. Der Übergabezustand beim Beenden (Mindestspannung, 0 A,
    Ausgang EIN – das Gerät hat keine Ausgangstaste) löst ihn nicht aus: mit 0 A liefert der Ausgang nichts. Auch
    beim Verbund-Partner sichtbar (Feld `found_on` im Kachel-Status, auch in `read_device`).
  - Nebenbei: `PartnerLink` verband das Ergebnis von „Abschalten einzelner Geräte“ doppelt (harmlos, entfernt).

  Nur Mock geprüft (`check_psu_found_on`: ALLE AUS mit per Poll-Timeout getrenntem Netzteil → WARNING,
  `unreachable`, Bericht; Verbinden mit 12 V / 0,5 A EIN → Chip, Übergabezustand 1 V / 0 A EIN → kein Chip,
  Schalten → Chip weg, Partnerfeld; `check_abort_block`, `check_partner_link`, `check_partner_devices`,
  `check_partner_v2`, `check_verbund_v4`, `check_network_share`, `check_runs_api`, `check_psu_manual`,
  `check_psu_output`, `check_last_switch`, `check_stale_per_device`, `check_reconnect_async`, `check_control_tab`,
  `check_translations` unverändert grün); am Pi und an den HCS-34xx noch nicht.
- **Funktionsgenerator: DC lieferte nicht die eingestellte Spannung, Tastgrad bei Rechteck wirkungslos (PI-75 a,
  PI-80 a).** Gerätebefund **an Hardware gemessen** (JDS2915, 17.11.2026, CH1 ohne Last, PicoScope 10:1): In DC
  gibt das Gerät etwa Offset + Amplitude/2 aus (Amplitude 0/1/2,5/5 V bei Offset 0 → 0,01/0,47/1,21/2,41 V;
  2,5 V bei Offset 1/2,5 V → 2,29/3,73 V); bei Amplitude genau 0 kommt der Offset nur zu etwa 1/10 an (2,5 V →
  0,22 V, mit 0,01/0,1 V Amplitude 2,61/2,57 V). Der Tastgrad wirkt nur bei Puls (99 % → 98,9 %, 10 % → 9,97 %);
  Rechteck 1 kHz mit 10 % und 99 % ergab jeweils 50 %.
  - **DC:** Beim Umschalten auf DC (Kachel, `FG_WAVE_DC` aus Ablauf, MCP, REST, Verbund) setzt LabControl die
    Amplitude auf 0,01 V (kleinster Wert ≠ 0, nicht 0), die Spannung ist der Offset (`FG_OFFS`); am Ausgang liegt
    sie plus 5 mV (halbe Amplitude). Hat jemand die Amplitude am Gerät verstellt, setzt `FG_OFFS` in DC sie vorher
    wieder auf 0,01 V. `FG_AMPL` wird in DC **abgelehnt** (Schritt scheitert mit Meldung, MCP/REST
    `device_error` mit Meldung) – nicht still ignoriert: ein Ablauf, der in DC eine Amplitude setzt, meint eine
    andere Spannung, als dann anläge. Die Kachel zeigt in DC nur **Spannung** (= Offset), Amplitude ausgeblendet,
    Frequenz und Tastverhältnis gesperrt; die Übersicht zeigt „DC  3.30 V“.
  - **Tastgrad nur bei Puls:** Das Tastverhältnis-Feld ist nur bei Puls bedienbar. `FG_DUTY` bei jeder anderen
    Form wird abgelehnt (Kachel, Ablauf, MCP/REST, Verbund), die Form wird nie still umgeschaltet. Ein Ablauf, der
    an einer Stelle mit erkennbarer Form (Wellenform-Schritt davor, ohne Blockgrenze dazwischen) `FG_DUTY` bei
    Nicht-Puls oder `FG_AMPL` in DC ausführt, startet nicht (Meldung mit Schritt, Kanal und Form); sonst scheitert
    der Schritt zur Laufzeit. Presets schicken in DC keine Amplitude und außerhalb Puls kein Tastverhältnis.
  - Treiber: `set_waveform_checked`/`set_offset_checked`/`set_amplitude_checked`/`set_duty_checked`,
    `DC_AMPLITUDE_V`, `DC_RESIDUAL_V`; der Mock bildet die Messung nach (`output_dc_voltage`, `effective_duty`).
    MCP-Anweisungen und -Beschreibung von `control_device`, `list_devices` (Hinweise je Aktion), Doku.

  Die Umsetzung ist **nur Mock geprüft** (`check_fg_dc_duty`: Messwerte im Mock, Treiber-Helfer, Worker über
  Ablauf/Kachel/Fernsteuerung, Ablehnung vor dem Start und zur Laufzeit, Kachel, Preset, Übersicht;
  `check_stale_per_device` angepasst: Tastgrad jetzt bei Puls, vorher Formabfrage; `check_jds66xx`,
  `check_last_switch`, `check_partner_devices`, `check_network_share`, `check_control_tab`, `check_touch_ui`,
  `check_abort_block`, `check_headless_run`, `check_translations` unverändert grün); am JDS2915 noch nicht.

## [1.0.0] – 2026-11-15

Erste Release-Version (PI-65). Sie fasst alle Stände seit 0.6.2 zusammen (die Einträge unten, chronologisch mit
der jeweiligen Zwischenversion). Download als `.exe` im GitHub-Release `v1.0.0`, Dokumentation unter
https://danielsimonreinhardt.github.io/LabControl/.

### Hinzugefügt
- **Englische Oberflächentexte vervollständigt (1.0.0, PI-64 a).** Alle Texte der Oberfläche haben jetzt einen
  englischen Eintrag; die neue Prüfung `tools/check_translations.py` meldet künftig jeden Text ohne Übersetzung
  und abweichende Platzhalter.
- **Release-Workflow (1.0.0).** Ein Tag `v*` baut die `.exe` und veröffentlicht sie als eigenes Release mit
  `release_notes.md`; der Build aus `master` heißt weiter „latest“, ist aber als Vorabversion markiert, damit
  „Latest release“ auf GitHub die Release-Version zeigt.
- **Doku: Verwandte Projekte (0.70.1, PI-66 b).** Links auf [microHIL](https://github.com/danielsimonreinhardt/microHIL),
  [BatterySimulator](https://github.com/danielsimonreinhardt/BatterySimulator) und
  [neXtBSW](https://github.com/danielsimonreinhardt/neXtBSW) (die beiden letzten noch nicht öffentlich) im
  Überblick, im Gerätekapitel und im README.
- **Dokumentation (0.70.0, PI-60 b, PI-61 a, PI-62 b, PI-63 a, Review DR-1 b).** Deutsche Doku in `docs/de/`
  (Überblick, Schnellstart, Geräte, Bedienung, Testabläufe, Prüfling, Automatisierung, Raspberry Pi und Verbund,
  Für Entwickler) mit Mermaid-Diagrammen, als Website über GitHub Pages (MkDocs Material, `mkdocs.yml`, Workflow
  `.github/workflows/docs.yml`, baut mit `--strict`). Screenshots erzeugt `tools/docs_screenshots.py` aus dem
  Simulationsmodus (ohne echte Geräte, Datenordner im Bild als `<Datenordner>`). README neu (Englisch, kurz, mit
  Links), `lab_gui/README.md` auf Start/Version/.exe-Bau gekürzt.
- **Ablauf-Eigenschaft „Am Ende ALLE AUS“ (0.70.0, Review DR-5 b).** Im Dialog „Eigenschaften des Ablaufs“;
  für neue Abläufe vorbelegt, bestehende Abläufe ohne die Angabe verhalten sich wie bisher. Ist sie an, schaltet
  auch ein normal beendeter Lauf (aus dem Fenster, über REST/MCP) am Ende ALLE AUS; Fehler, Stopp und Läufe von der
  Kommandozeile schalten wie bisher immer ab.

### Geändert
- **Simulationsmodus auch in der .exe (0.70.0, Review DR-3 b).** Bisher in Release-Builds gesperrt; jetzt
  verfügbar, damit Hobbyisten LabControl ohne Geräte ausprobieren können. Solange er an ist, steht oben in der
  Leiste der Chip **„SIMULATION“** (Warnfarbe). Umschalten stellt jetzt auch Prüfling (UDS/XCP), Flashen und J-Link
  sofort um, nicht erst beim nächsten Start.
- **Heimnetz-Angaben entfernt (0.70.0, Review DR-7 a).** `tools/pi/deploy_pi.ps1` verlangt `-PiHost`,
  `tools/pi/netzlaufwerk_pi.sh` die Freigabe als Pflichtangabe; Beispiele in Handbuch, Platzhaltern und Prüfungen
  nutzen `192.168.1.x`. Eingebautes Handbuch (de/en): Simulationsmodus und Farbschema aktualisiert.

### Behoben
- **ALLE AUS setzt die PWM-Kanäle des microHIL zurück (0.70.0, Review DR-4 a).** Bisher blieben sie stehen; die
  Begründung „PWM ist in der Kachel nicht bedienbar“ galt nicht mehr. **Mock-verifiziert** (`check_review_doku`);
  am microHIL noch nicht hardware-verifiziert.
- Tooltips der Geräte-Freigaben (Einstellungen → Netzwerk) nannten noch den seit 0.57.0 entfernten Hauptschalter.

Mock-verifiziert für 0.70.0: neue Prüfung `tools/check_review_doku.py` (Simulation in der .exe, Chip, PWM,
„Am Ende ALLE AUS“). Flashen über CAN am Pi (SocketCAN) geht weiterhin nicht – canflash nimmt nur Kanalnummern;
dafür ist in neXtBSW TOOL-289 angelegt (Review DR-6 a).
- **Abläufe debuggen (0.69.0, FT-12, PI-58 a).** Neue Knöpfe in der Ablauf-Leiste: **Anhalten/Weiter**,
  **Einzelschritt**, **Haltepunkt an der markierten Zeile** (roter Punkt in der Nummernspalte, nur in der Sitzung,
  nicht in der Datei) und **Ab der markierten Zeile starten** (nur auf oberster Ebene, nicht innerhalb eines
  Blocks). Angehalten wird an Schrittgrenzen; eine laufende Wartezeit hält sofort an und läuft mit dem Rest
  weiter (ein laufendes Arbiträrsignal endet erst). Während der Pause zeigt der Editor Variablen und letzte
  Messwerte; Geräte bleiben, wie sie sind, Grenzwerte, Watchdog und Überwachen-Blöcke laufen weiter, Stopp und
  ALLE AUS wirken wie sonst. Haltepunkte gelten nur für Läufe aus dem Fenster, nie für REST, MCP oder
  Kommandozeile. **Mock-verifiziert:** neue Prüfung `tools/check_debug.py` (Runner, Editor, Hauptfenster mit
  simuliertem Netzteil). Am Gerät nicht von Hand bedient (reine Oberfläche).
- **Ergebnis-Übersicht und Trends (0.68.0, FT-11, PI-57 a).** Neuer Reiter **„Ergebnisse“**: alle Läufe von PC
  und Pi aus den Berichtsordnern im gemeinsamen Ordner (`<rechner>/reports/run_*.json`) und dem lokalen, je Ablauf
  mit Start, Rechner, Variante, Ergebnis und Prüfungen (neueste zuerst, Bestanden-Quote), dazu **wackelnde
  Prüfungen** (dieselbe Prüfung mal bestanden, mal nicht, mit Anzahl der Wechsel), **Trend** je Prüfung (letzter
  Messwert je Lauf mit Grenzen, Punkte grün/rot) und **Vergleich** zweier markierter Läufe Prüfung für Prüfung;
  der HTML-Bericht eines Laufs lässt sich öffnen. Liest neu ein beim Öffnen und jede Minute. Kommandozeile:
  `main.py history [--testcase NAME] [--last N] [--html datei]`. Läufe ohne Fenster legen ihr Ergebnis
  (run-result.json, JUnit, Bericht) jetzt auch im Berichtsordner ab, damit Nachtläufe ohne `--json` in der
  Übersicht erscheinen. **Mock-verifiziert:** neue Prüfung `tools/check_history.py`. **Mit echten Daten geprüft
  (15.11.2026):** `history` über die Berichtsordner von PC und Pi – 10 Abläufe, darunter alle Läufe dieser
  Woche; Reiter offscreen mit diesen Daten gerendert (Trend der UDS-Versorgung aus PI-46).
- **Restbus aus DBC mit E2E (0.67.0, FT-6, PI-56 c).** Je CAN-Interface ein Restbus: Botschaften aus der DBC
  (eigene DBC-Angabe möglich, sonst die des Interfaces) zyklisch senden (Zyklus aus `GenMsgCycleTime`, änderbar),
  Signale per Name und physikalischem Wert (Grenzen und Wertetabelle der DBC). E2E je Botschaft nach AUTOSAR
  Profil **P01, P02, P11** (Data-ID-Modi BOTH/ALT/LOW/NIBBLE) oder nur Zähler, eigene Umsetzung in
  `can_bus/e2e.py`, Angaben wie in neXtBSW `rte.yaml` (`can.qualifiers.<Botschaft>.e2e`) und von dort per Knopf
  übernehmbar (gelesen mit dem Python des neXtBSW-Ordners). CAN-Kachel: **Restbus starten/stoppen** und
  **„Restbus…“** (Botschaften wählen, Werte live setzen, E2E). Ablaufschritte am CAN-Interface: „Restbus
  starten“, „Restbus stoppen“, „Restbus-Signal setzen“ (Wert auch aus einem Parameter, FT-5). ALLE AUS stoppt den
  Restbus; beim Verbinden steht er, bis er gestartet wird. **Mock-verifiziert:** neue Prüfung
  `tools/check_restbus.py` (Prüfwerte CRC8/CRC8H2F, Zähler und Data-ID-Varianten je Profil, Zyklen, Grenzen,
  simulierter Bus, ALLE AUS, Abläufe, Editor, Ansicht, Kachel); die CRCs zusätzlich einmalig gegen das
  neXtBSW-Referenzmodell gegengeprüft (15 000 Fälle, keine Abweichung; nichts davon im Repo).
  **Hardware-verifiziert (15.11.2026, Evalboard am PC/A-CAN):** Restbus mit `EvalBoard.dbc`, `PC_Command`
  (0x210, 100 ms) mit E2E P01 aus der `rte.yaml` des Demo-Projekts; Qualifier `PC_Command.Qlf` am Board über XCP:
  vor dem Start 8 (QLF_ERROR_TIMEOUT), mit Restbus 1 (QLF_OK, auch nach „Restbus-Signal setzen“ Setpoint_mV =
  4000), nach dem Stopp wieder 8 – Ablauf „PI-56 Restbus PC_Command Evalboard“, Exit 0. Gegenprobe mit falscher
  Data ID 0x0211: 4 (QLF_ERROR_CRC), Ablauf „PI-56 Restbus falsche Data ID“.
- **Varianten und Parametersätze (0.66.0, FT-5, PI-55 a).** Variantendateien im gemeinsamen Ordner
  `varianten/` (`{"name", "description", "roles": {Rolle: Geräte-ID}, "vars": {Name: Zahl}}`), bearbeitet über
  den neuen Knopf **„Varianten bearbeiten…“** in der Ablauf-Leiste (Liste, Rollen mit Geräteauswahl, Parameter).
  Daneben wählt eine Auswahlliste die Variante für den nächsten Lauf (gemerkt). Schritte und Bedingungen können
  statt eines Geräts eine **Rolle** tragen (`role:<Name>`, in der Geräteauswahl als ⟨Rolle⟩); vor dem Lauf setzt
  die Variante das Gerät ein (unbelegte Rolle oder falsche Geräteart = nicht gestartet). Je Aktionszeile holt
  **„Werte aus Parametern…“** Sollwert, Dauer und Prüfgrenzen aus Parametern (`params["refs"]`); der Runner setzt
  sie beim Ausführen ein, ein fehlender Parameter bricht ab. Startvariablen = Parameter der Variante, darüber
  `--var`. Bericht und `run-result.json` nennen Variante und Parameter. Kommandozeile: `run --variant NAME` und
  `run --matrix datei.csv` (eine Zeile = ein Lauf, Spalte `variant` optional, sonst Parameter; Ausgabedateien mit
  Zeilennummer, Exit = schlimmster Lauf), auch über die laufende Instanz; REST `POST /runs` und MCP
  `run_testcase` nehmen `variant`. **Mock-verifiziert:** neue Prüfung `tools/check_variants.py` (Dateien, Rollen,
  Parameter, Matrix, Läufe in der Simulation, Editor und Dialoge). **Hardware-verifiziert (15.11.2026, PC mit
  Evalboard, HCS16 am Pi):** Variante „Evalboard PC“ (Rolle Versorgung = `@raspberrypi/psu:HCS16`, U_nom 12 V,
  Grenzen 11 500–12 500 mV), Ablauf „PI-55 Variante Evalboard“ per `main.py run --variant` über die laufende
  Instanz: Netzteil des Pi über die Rolle auf den Parameterwert gesetzt, UDS-Versorgung 11 965 mV gegen die
  Parametergrenzen bestanden, Variante und Parameter im Bericht, Exit 0.
- **Firmware über CAN flashen (0.65.0, PI-54 b).** Neue UDS-Aktion **„Firmware flashen (CAN)“** im Testablauf
  (Datei, Warten auf den Bootloader, Steuergerät bei mehreren am Bus), ein Knopf **„Firmware über CAN
  flashen…“** in der Prüfling-Kachel und `main.py flash <datei> [--wait S] [--ecu NAME]` (ein Lauf mit genau
  diesem Schritt: Sperre, laufende Instanz, Bericht, JUnit und Exit-Codes wie bei `run`). LabControl startet
  dafür `canflash` aus neXtBSW als Unterprozess (neuer Eintrag Einstellungen → Prüfling → **„Flashen
  (canflash)“** = neXtBSW-Ordner mit `tools/canflash` und `.venv`, **„Projekt (canflash)“** = Projektname für
  `--ecu`, daraus Speicher-Layout und Diagnose-Adressen; der Schritt kann ein anderes Projekt nennen) und gibt den
  CAN-Kanal des Prüflings für die
  Dauer frei (`DeviceWorker.hold_can`; vorher musste LabControl geschlossen werden); danach öffnet es den Kanal
  wieder, UDS/XCP verbinden sich neu. Vector-Kanäle werden auf den globalen Kanalindex von canflash umgerechnet.
  Fortschritt in Log, Statusleiste und Kachel, Datei mit SHA-256 im Log; Stopp beendet canflash. Im
  Simulationsmodus ohne neXtBSW-Ordner wird das Flashen nachgebildet. **Mock-verifiziert:** neue Prüfung
  `tools/check_canflash.py` (Ersatz-canflash: Ablauf mit Kanal-Freigabe, Fortschritt, Fehler, Abbruch,
  Zeitüberschreitung, Projekt-Vorgabe, `labcontrol flash` in der Simulation). **Hardware-verifiziert (15.11.2026,
  Evalboard am PC/A-CAN, HCS16 12 V):** Ablauf „PI-54 Flashen ueber CAN Evalboard“ per `main.py run` über die
  laufende Instanz – UDS lesen, Demo-Firmware neXtBSW `dev` 3cba3467 (neu gebaut, A2L byte-gleich mit der im
  gemeinsamen Ordner; Hex jetzt unter `firmware/`) über LabControl geflasht: Kanal freigegeben, canflash 267 kB in
  21 s (Bootloader 0.3.13, CRC OK), Kanal nach 0,1 s wieder verbunden, 3 s später UDS-Versorgung 12 004 mV,
  Exit 0. Vorversuch ohne Projektangabe endete wie vorgesehen mit der canflash-Meldung im Bericht und Kanal zurück.
- **Zeitprüfungen: beobachteten microHIL-Kanal schneller abfragen (0.64.5, FT-7, FP-18 b).** Solange ein
  Überwachen-Block einen Analog- oder Digitaleingang des microHIL beobachtet, liest der Worker genau diesen Kanal
  im 100-ms-Takt mit (sonst nur im 1-s-Vollzyklus); am Blockende, bei Abbruch oder Stopp endet das. Die Auflösung
  im Bericht fällt dadurch von ~1 s auf ~100 ms. **Mock-verifiziert:** `check_timing_checks` (Kommandozeile mit
  simuliertem microHIL: Auflösung < 300 ms).
- **XCP: Kennlinien und Kennfelder (0.64.4, FT-10).** Der A2L-Leser kennt jetzt CHARACTERISTIC CURVE/MAP mit
  AXIS_DESCR und AXIS_PTS im Format von neXtBSW a2lgen (RTE-26): Werte als Objekt `<Name>` in Speicher-Reihenfolge
  (Kennfeld spaltenweise, je X-Stützstelle die Werte über Y), eigene Stützstellen (STD_AXIS, im Datensatz vor den
  Werten) als `<Name>_X`/`<Name>_Y`, gemeinsame (COM_AXIS) als AXIS_PTS-Objekt; Datensatzteile nach MOD_COMMON
  ALIGNMENT_* ausgerichtet. Lesen, Schreiben (Grenzen, Rückleseprobe) und Messliste wie bei Werten. Der Dialog
  zeigt die Dimensionen. **Mock-verifiziert:** `check_xcp` Abschnitt „curves“ mit den Formen aus den
  a2lgen-Tests (Kennfeld mit gemeinsamer X- und eigener Y-Achse samt Füllbyte, Kennlinien über gemeinsame und
  eigene Stützstellen). Am Evalboard nicht geprüft (das Demo-Projekt hat keine Kennlinien).
- **XCP-Messliste und Kachel (0.64.3, FT-10).** Einstellungen → Prüfling: **Messliste (XCP)** (A2L-Namen) und
  **Abfragerate** (Vorgabe 10 Hz, 0,5–50 Hz). `XcpService` fragt die Liste zyklisch ab, solange sie jemand braucht:
  die neue Kachel **„Prüfling (XCP)“** (Start/Stopp, Werte, Fehler; Übersicht mit Zustand und letztem Wert) oder
  ein Lauf, dessen Bedingungen bzw. Überwachen-Blöcke XCP-Messgrößen lesen – „Prüfling (XCP)“ ist dort jetzt eine
  Quelle (Feld = A2L-Name), der Lauf schaltet die Abfrage für seine Dauer ein. Die Werte laufen außerdem in Verlauf
  und Aufzeichnung (Gerät `xcp:dut`). Ein Lesefehler beendet die Abfrage mit Meldung. **Mock-verifiziert:** neue
  Prüfung `tools/check_xcp_tile.py` (Kachel, ~10 Werte/s, Verlauf, Lauf mit XCP-Bedingung und Überwachen). **Hardware-verifiziert
  (15.11.2026, Evalboard, PC/A-CAN):** Ablauf über MCP mit Überwachen-Block auf DemoSwc.MotorNtc_mV (Band
  0–5000 mV, 3 s): der Lauf schaltet die Abfrage selbst ein, 29 Werte, Auflösung 109 ms, bestanden, Exit 0.

### Behoben
- **XCP: Nullwerte erschienen als „-0“ (0.64.2, am Evalboard gesehen 14.11.2026).** Die RAT_FUNC-Umrechnung
  lieferte für 0 eine negative Null. **Mock-verifiziert:** `check_xcp`. **Hardware-verifiziert (PI-53 a,
  14.11.2026, 22:15):** Demo-Firmware aus neXtBSW `dev` 3cba3467 in einem eigenen Worktree gebaut und per CAN
  geflasht (`canflash`, Bootloader 0.3.13, CRC geprüft), A2L/PDX aus demselben Stand im gemeinsamen Ordner.
  XCP am Evalboard (PC, A-CAN, HCS16 12 V): EPK passt, sieben Objekte gelesen (Poti 1 744 mV, gefiltert
  1 656 mV, Taster/LEDs 0, PC_Command.Qlf 8 = QLF_ERROR_TIMEOUT, FilterAlpha 0,125); FilterAlpha 0,125 → 0,5 →
  0,125 geschrieben und jeweils zurückgelesen, alter Wert wiederhergestellt. UDS-Lesetest mit der neuen
  Firmware ebenfalls bestanden. Damit XCP-Grundlage (0.64.0) an Hardware belegt.
- **XCP: verständliche Meldung, wenn die A2L nicht zur Firmware passt (0.64.1, PI-52 a, 14.11.2026).** Am
  Evalboard (PC, A-CAN, HCS16 12 V) antwortete der neXtBSW-XCP-Slave auf CONNECT, wies aber schon das Lesen des
  EPK an der Adresse der A2L vom 29.09. mit ERR_ACCESS_DENIED ab – der Slave liest nur innerhalb der Objekte der
  laufenden Firmware. Statt „ERR_ACCESS_DENIED (0x24)“ meldet LabControl jetzt „EPK an 0x… nicht lesbar – die A2L
  passt nicht zur Firmware auf dem Steuergerät“. **Mock-verifiziert:** `check_xcp` (A2L mit falscher EPK-Adresse).
  **Hardware:** CONNECT am Evalboard bestätigt; Lesen/Schreiben braucht eine zur Firmware passende A2L (PI-53).

### Hinzugefügt
- **XCP am Prüfling, Grundlage (0.64.0, FT-10, FP-28 a / FP-29 b, 14.11.2026).** Eigene Umsetzung (kein Code aus
  neXtBSW übernommen) für das A2L-Subset von neXtBSW `tools/a2lgen`:
  - `xcp_a2l.py` liest MOD_PAR (EPK), MOD_COMMON, IF_DATA XCP (IDs, 29-Bit über Bit 31, T1, MAX_CTO),
    COMPU_METHOD (IDENTICAL, LINEAR, RAT_FUNC, TAB_VERB), MEASUREMENT und CHARACTERISTIC VALUE/VAL_BLK mit
    Grenzen; Kennlinien/Kennfelder noch nicht.
  - `xcp_client.py`: XCP on CAN über denselben CAN-Abgriff wie UDS (CONNECT, SHORT_UPLOAD, SET_MTA/UPLOAD,
    DOWNLOAD; Schreiben über mehrere Frames nicht atomar). `xcp_service.py`: eigener Thread, EPK-Abgleich nach
    jedem Verbinden – passt er nicht, wird nichts gelesen oder geschrieben.
  - Einstellungen → Geräte → Prüfling: Feld **A2L (XCP)**, Statuszeile mit Messgrößen/Parametern/IDs.
  - Testablauf-Schritte „Prüfling (XCP)“: **Messgröße lesen** (Wert für Prüfung/Variable) und **Parameter
    schreiben** (nur in den A2L-Grenzen, mit Rückleseprobe); Schreiben nur aus GUI/Ablauf (FP-29 b).
  - Nachgebildeter XCP-Slave mit eigener A2L am simulierten Bus (`xcp_sim.py`).
  - Kommandozeile wartet bei UDS-/XCP-Schritten auch auf das CAN-Interface des Prüflings.
  - **Mock-verifiziert:** neue Prüfung `tools/check_xcp.py` (A2L-Leser, Master gegen Nachbildung, Dienst mit
    Grenzen/EPK, Schritte, Kommandozeile). Am Evalboard noch nicht. Messliste mit Abfrage für Verlauf/
    Aufzeichnung/Zeitprüfungen und Kachel folgen (0.64.1).

### Behoben
- **Spannungsprofil am Netzteil des Verbund-Partners (0.63.2, FP-17 b, am Evalboard gefunden 14.11.2026).** Ein
  Arbiträrsignal/eine Rampe auf ein Gerät am Pi wurde vor dem Start abgelehnt („PSU_ARB geht über den Verbund
  nicht“), obwohl je Sollwert nur `PSU_VOLT` gesendet wird – die Vorprüfung prüft jetzt die Zielaktion. Danach
  brach die Rampe nach 2 s mit „zu viele Befehle“ ab: der Partner nimmt höchstens 5 Fernbefehle/s an (Token-Eimer
  zum Schutz von ALLE AUS). Arbiträrsignale auf Partnergeräten halten deshalb mindestens 220 ms Abstand.
  Bericht und Zeitprüfungen nennen das Gerät mit seinem Namen statt der Kennung.
  **Mock-verifiziert:** `check_voltage_profiles` Abschnitt „partner“. **Hardware-verifiziert (PI-51, 14.11.2026,
  12:33):** Ablauf über MCP am PC, HCS16 am Pi mit laufendem Evalboard S32K144: UDS-Versorgung vorher 11 984 mV,
  Rampe 12 → 10 V in 5 s (25 Sollwerte, Abstand 219–254 ms, Mittel 222 ms), 5 s halten, Rampe 10 → 12 V
  (25 Sollwerte, 219–224 ms), danach 12 V und UDS-Versorgung 11 984 mV; Überwachen 9,5–12,5 V bestanden
  (15 Messwerte, Auflösung 1,03 s über den Verbund); Exit 0, Soll/Ist-Diagramme im Bericht. Damit auch FT-2
  (0.62.0) und FT-7 live (0.63.0) an Hardware belegt; HCS16 danach unverändert 12 V, Ausgang EIN.

### Hinzugefügt
- **Zeitprüfungen auf Aufzeichnungen (0.63.1, FT-7, FP-19 b, 14.11.2026).** `main.py timing <datei>` prüft
  „Im Band bleiben“ (`--band MIN:MAX`) und „Erreichen innerhalb“ (`--reach "OP WERT" --within S`) auf einem Kanal
  einer LabControl-Aufzeichnung (CSV/MF4, Kanal „Gerät/Messgröße“) oder einer Oszi-Erfassung (CSV aus
  `captures/`, Kanal „A“/„CH1“), optional im Fenster `--from/--to`; `--list` zeigt die Kanäle, `--json` schreibt
  das Ergebnis. Dieselbe Auswertung wie der Block „Überwachen“ (`timing_files.py` über `timing_checks.Monitor`),
  mit Auflösung der Datei (z. B. 1 µs bei der Oszi-Erfassung). Exit 0/1/3. CAN-Lücken gehen nur live (die
  Aufzeichnung enthält keine CAN-Frames). **Mock-verifiziert:** `check_timing_checks` Abschnitt „files“
  (CSV, MF4, Oszi-CSV, Fenster, Kommandozeile mit Exit-Codes).
- **Zeitprüfungen live (0.63.0, FT-7, FP-18 c, 14.11.2026).** Neuer Block **„Überwachen … Ende“** im Testablauf:
  die Quelle wie bei einer Messwert-Bedingung (Netzteil, Last, microHIL-Kanal, CAN-Signal), drei Arten –
  **Im Band bleiben**, **Erreichen innerhalb** (gemessene Zeit = Reaktionszeit) und **CAN-Lücken** (auch die aus
  PI-50 b übernommene Überwachung, ob eine Botschaft ausbleibt). Verletzung = nicht bestandene Prüfung (Exit 1),
  optional „Bei Verletzung abbrechen“. Auswertung in `timing_checks.py` (Qt-frei, für 0.63.1 auch auf
  Aufzeichnungen). Bericht: Abschnitt „Zeitprüfungen“ (Ergebnis, Messwert, Auflösung der Quelle, Meldung) und
  Kurvenausschnitt mit Band/Schwelle; `run-result.json` unter `timing_checks`, JUnit je Ausführung ein Testfall.
  Zu grobe Auflösung für eine Frist (mehr als die halbe Frist) gilt als verletzt (FP-18 a); schnelleres Abfragen
  der betroffenen Kanäle (FP-18 b) folgt. **Mock-verifiziert:** neue Prüfung `tools/check_timing_checks.py`
  (Auswertung, Runner mit nachgebildeten Messwerten und CAN-Frames, Abbruch/Exit-Code, Schleife, Bericht/JUnit/
  JSON, Editor, Dialog, Kommandozeile).

### Hinzugefügt
- **Spannungsprofile schlank (0.62.0, FT-2, PI-50 b, 14.11.2026).** Statt eines eigenen Profil-Schritts ergänzt
  das vorhandene Arbiträrsignal, was fehlte:
  - Form **„Rampe“**: linear von Start nach Ziel über die Schrittdauer, am Ende genau der Zielwert; im Dialog
    Start/Ziel statt Offset/Amplitude, ohne Frequenz, Ziel im Gerätebereich (Netzteil ab 1 V, FP-15).
  - Update-Intervall **„Auto“** (0): so schnell wie quittiert, mindestens 100 ms (FP-16 b). Das Intervall gilt
    jetzt **von Senden zu Senden** (bisher: Quittung + Intervall, die Signale liefen dadurch langsamer als
    eingestellt); quittiert das Gerät langsamer, folgt der nächste Wert sofort.
  - **Soll gegen Ist** im Bericht: je Arbiträrsignal-Schritt ein Diagramm (Soll als Haltekurve, Ist vom selben
    Gerät) und eine Tabelle „Sollwertverläufe“ mit Zahl der Sollwerte, Start → Ziel und tatsächlichen Abständen
    min/mittel/max (je Ausführung, Schleifen getrennt); `run-result.json` unter `setpoints`.
  - Profile (Einbruch, Treppe, Startprofil) entstehen aus „Spannung setzen“, Rampe, „Ausgang AUS“, Schleifen und
    verknüpften Bausteinen; UDS vorher/nachher mit den UDS-Schritten. Partner-Netzteile (FP-17 b) gehen über
    denselben Weg, die Abstände bestimmt dann das Netz.
  - **Mock-verifiziert:** neue Prüfung `tools/check_voltage_profiles.py` (Rampenwerte, Abstände bei schneller,
    langsamer und fester Quittung, Zielwert am Ende, Schleifen, Bericht, Dialog, Kommandozeile).

### Behoben
- **Prüfling-Kachel hieß „Prüfling 1“ statt wie eingestellt (0.61.3, am Evalboard gesehen 14.11.2026).** Der
  Name aus Einstellungen → Geräte → Prüfling wird jetzt Kachel-, Bericht- und Netzwerkname, solange die Kachel
  ihren automatischen Namen (oder den vorigen Prüflingsnamen) trägt; ein selbst vergebener Kachelname bleibt.
  **Mock-verifiziert:** `check_uds_tile` (Name übernommen, Änderung folgt, eigener Name bleibt).
  **Hardware:** am PC mit dem Evalboard angesehen (siehe UDS-Grundlage).

### Hinzugefügt
- **Verknüpfte Bausteine (0.61.2, PI-49 b, 13.11.2026).** „Baustein einfügen“ verweist jetzt auf die
  Baustein-Datei, statt die Schritte zu kopieren: Die Kopfzeile zeigt „Baustein (verknüpft)“, die Zeilen sind
  gesperrt, und beim Laden sowie vor jedem Start (Fenster, Kommandozeile, REST/MCP) gilt der aktuelle Inhalt der
  Baustein-Datei – eine Änderung am Baustein wirkt in allen Abläufen. Die Ablauf-Datei trägt am ersten Schritt
  `link` (Datei relativ zu `blocks/`, Name, Schrittzahl; Format 3) und die Schritte als Kopie; fehlt die
  Baustein-Datei, läuft die Kopie mit Hinweis in Statuszeile bzw. Ausgabe. „Verknüpfung zum Baustein lösen“
  (oder eine eingefügte/entfernte Zeile im Baustein) macht daraus eine bearbeitbare Kopie; auch ein einzelner
  Schritt wird verknüpft. Gedacht u. a. für Fehler am microHIL als Bausteinpaar setzen/aufheben (statt der
  zurückgenommenen Fehlerbox). Bausteine selbst bleiben flach. **Mock-verifiziert:** neue Prüfung
  `tools/check_linked_blocks.py` (Format, Auflösen, fehlende Datei, Editor sperren/lösen/nachladen,
  Kommandozeile führt den aktuellen Baustein aus).

### Entfernt
- **Fehlerbox am microHIL wieder zurückgenommen (0.61.1, PI-48 d, 13.11.2026).** Die in 0.61.0 (FT-9) gebaute
  Fehlerbox (benannte Schaltfolgen, eigene Kachel, Sperre der microHIL-Kanäle) war vor allem eine zweite
  Bedienschicht über den vorhandenen HIL-Schritten. Fehler werden stattdessen als Bausteine aus HIL-Schritten
  abgebildet; bei Fehlschlag oder Stopp schaltet ALLE AUS die microHIL-Ausgänge wie bisher ab. 0.61.0 war nie auf
  GitHub und am echten microHIL nie geschaltet. Die Kommandozeile,
  Abläufe und Dateiformat sind wie in 0.60.2. **Mock-verifiziert:** volle Prüfsuite.

### Behoben
- **Kommandozeile über die laufende Instanz schaltete am Ende nicht ALLE AUS (0.59.2, am Pi gefunden
  13.11.2026).** FP-4 a gilt auch für diesen Weg: der Start trägt jetzt `"all_off_at_end": true`, die Instanz
  schaltet am Laufende ihre eigenen Geräte ab (nicht die des Verbund-Partners, anders als `POST /all-off`).
  Ein Lauf über REST/MCP ohne diese Angabe verhält sich wie aus dem Fenster. **Mock-verifiziert:**
  `check_runs_api` (mit und ohne Angabe). **Hardware-verifiziert am Pi (09:30):** nach dem Lauf über die Instanz
  „ALL OFF (cli: Lauf beendet)“, HCS60 Ausgang aus.
- **CAN-Kachel: Spalten sprangen in der Delta-Ansicht (0.58.1, Nutzerfeedback 13.11.2026).** Δt, ID und Daten
  passten ihre Breite bei jedem Frame an den Inhalt an; folgte „101.2 ms“ auf „99.8 ms“, sprang die Spalte.
  Jetzt haben sie eine feste Startbreite (Δt für „999.9 ms“) und wachsen nur noch mit, nie zurück (auch die
  Daten-Spalte im Verlauf); „Anzeige leeren“ setzt sie zurück. **Mock-verifiziert:** `check_can_delta` (Breiten
  gleich bei 99,8/101,2/9,1 ms, kürzere Daten machen nicht schmaler, Sekunden passen). Am Pi noch nicht angesehen.
- **Testablauf-Bericht ließ sich seit 0.28.0 nicht erstellen (0.58.0, gefunden 13.11.2026).** `run_report.py` hatte
  einen Syntaxfehler (Anführungszeichen in der Schriftangabe, eingeführt mit den Ersatzschriften); „Report öffnen“
  und „PDF exportieren“ scheiterten beim Laden des Moduls. Keine Prüfung lud das Modul. Jetzt schreibt
  `check_headless_run` den HTML-Bericht bei jedem Lauf. **Mock-verifiziert.**
- **„Anordnen“ in der Steuerung legte Kacheln unter Linux ans Ende statt in die Zielzelle (0.57.2, CI 13.11.2026).**
  Die Zielzelle kam aus `QGridLayout.cellRect`; das liefert unter Linux nach dem Umordnen leere Zellen (Höhe 0),
  die Kachel landete dann in Zeile 10. Die Rasterlinien kommen jetzt aus den echten Positionen der Kacheln
  (`ControlTab._touch_grid_lines`/`_grid_line`), dieselbe Grundlage wie das Abbild beim Anordnen. Zwei Prüfungen
  waren nur unter Linux rot und sind jetzt plattformfest: `check_arrange_overlay` zieht auf eine gleich große Kachel,
  `check_dashboard_relayout` erlaubt ein einmaliges Mitwachsen bei einem neuen, breiteren Messwert auch für die
  Geometrie (andere Schriftbreiten unter Linux). `check_pairing` wartet bis 10 s auf die Ablehnung (unter Last
  kam sie nach mehr als 4 s an). **Mock-verifiziert:** alle Prüfungen unter Linux (WSL Ubuntu) und
  Windows; am Pi (Touch) noch nicht von Hand geprüft.
- **CAN-Botschaften kamen am Pi stoßweise an (0.57.1, Nutzerfeedback 12.11.2026).** Gemessen am Pi (nur lesend,
  eigener Socket auf can0): alle 8 Botschaften des Batterie-Simulators kommen exakt alle 100,0 ms, der Bus ist
  sauber. LabControl las CAN aber nur einmal je Poll-Zyklus, nach Last (~320 ms) und Netzteilen (je ~100–140 ms) —
  am Pi bis ~700 ms je Zyklus; dazwischen stauten sich die Frames, der Kernel verwarf einzelne (`RX dropped 10`).
  Jetzt liest je CAN-Interface ein eigener Thread (`device_worker.CanReader`) fortlaufend und gibt Rohframes und
  DBC-Signale sofort an die Anzeige; die CAN-Knoten (Batterie-Simulator) bekommen die Frames weiter im Worker, in
  Reihenfolge. Der Lese-Thread wartet nie blockierend (CanBus.recv teilt die Sperre mit send), damit die zyklische
  Botschaft 0x130 nicht verzögert wird. **Mock-verifiziert:** neue Prüfung `tools/check_can_reader.py` (gleichmäßig
  trotz blockiertem Worker, Reihenfolge, Zähler, Fehler, Senden unverzögert, Simulation). **Hardware-verifiziert**
  am Pi seit 12.11. 23:27: rund 80 Frames/s gleichmäßig, `RX dropped` bleibt bei 10.

### Geändert
- **Programme koppeln statt Hauptschalter mit Zeitfenster (0.57.0, PI-41 c / PI-44 b, 12.11.2026).**
  - Den Schalter „Fernsteuerung für andere Rechner“ mit Zeitfenster, seine Restzeit-Anzeige in der Leiste oben und das
    Zeitlimit gibt es nicht mehr. Steuern dürfen nur noch der gekoppelte Verbund-Partner, Programme am eigenen Rechner
    („Claude (MCP) darf steuern“) und **gekoppelte Programme**. Wer nur den allgemeinen Token hat, darf lesen.
  - **Koppeln wie der Partner:** `tools/labcontrol_pair.py ADRESSE NAME` fragt an (`POST /api/v1/pair` mit
    `"kind": "program"`) und zeigt einen Code; LabControl fragt „Programm „Name“ (Adresse) möchte koppeln und
    steuern“, „Code gleich – koppeln“ erzeugt einen eigenen Schlüssel, speichert nur seinen SHA-256-Fingerabdruck
    (`share_programs`) und gibt ihn dem Programm genau einmal. Der Schlüssel gilt nur als `Authorization`-Kopfzeile;
    die Freigabeliste und alle Sperren gelten weiter, das Protokoll nennt das Programm (`Programm:<Name>`), der
    Status meldet `remote_control.program`.
  - **Einstellungen → Netzwerk → „Gekoppelte Programme“:** Liste mit Name, Adresse, Datum; der Papierkorb hebt die
    Kopplung auf, der Schlüssel gilt sofort nicht mehr.
  - MCP-Server: Hinweise und Anleitung umgestellt (Kopplung als Programm, wenn er auf einem anderen Rechner läuft).
  - **Mock-verifiziert:** neue Prüfung `tools/check_program_pairing.py` (Ende-zu-Ende mit echtem Server und dem
    Kopplungs-Skript: Dialog, Schlüssel einmal, Steuern ohne Hauptschalter, Freigabeliste, nur Kopfzeile, Ablehnen,
    Aufheben); bestehende Prüfungen auf den entfallenen Schalter umgestellt. Am Gerät noch nicht ausprobiert.
- **Steuer-Kacheln synchron, Name und Farbe vom Besitzer (0.56.0, PI-43 b, 12.11.2026).**
  - **Felder folgen dem Gerät:** Der Worker meldet nach jeder erfolgreich gesetzten Netzteil-Spannung/-Strombegrenzung
    die Sollwerte (`psu_setpoints`, vorher nur beim Verbinden und nach der Handbedienung) und nach jedem Last-Sollwert
    Modus und Wert (neues Signal `load_setpoint`), egal ob Kachel, Verbund-Partner, Claude, Testablauf oder Preset.
    LiveState führt sie als Felder (`set_voltage`/`set_current`, neu `setpoint`/`setpoint_mode` bei der Last), der
    Partner speist sie in seine Kachel. Die Kacheln übernehmen nur Änderungen am Gerät und nie in ein Feld, in dem
    gerade getippt wird; die Last-Modusauswahl folgt der Modus-Abfrage. Behebt nebenbei, dass eine Partnerkachel eine
    laufende Netzteil-Eingabe jede Sekunde zurücksetzte.
  - **Name und Kachelfarbe:** Die Freigabe meldet die Farbe des Besitzers (`color`); Umbenennen und Umfärben in einer
    Partnerkachel gehen über die neue Route `POST /api/v1/tiles/{id}/meta` (nur gekoppelter Partner) an den Besitzer,
    der sie wie eine eigene Änderung übernimmt. Partnerkacheln zeigen dafür wieder den Stift. Die Anordnung bleibt je
    Rechner.
  - **Mock-verifiziert:** neue Prüfung `tools/check_verbund_sync.py` (Worker-Meldungen aus Kachel und Fernsteuerung,
    Felder folgen, Fokus schützt die Eingabe, Name/Farbe vom Partner), `check_partner_link` erweitert (gekoppelt:
    Sollwerte, Last, Farbe, Name, Umbenennen geht an den Besitzer; Meta nur für den Partner). Zwischen PC und Pi noch
    nicht ausprobiert.
- **Verbund in beide Richtungen gleichwertig (0.55.0, Nutzerwunsch 12.11.2026).** Am Pi fehlten die Geräte des PCs,
  weil dessen Freigabeliste leer war. Jetzt sieht und bedient der gekoppelte Partner (Verbund-Kennung von der
  eingetragenen Adresse, PI-39 b) **alle** Geräte des anderen Rechners, unabhängig von der Freigabeliste
  (`share_api.visible_tiles`/`_controllable`). Die Liste gilt weiter für alle anderen Aufrufer und für Claude: Die
  Kacheln an den Partner tragen die Listen-Freigabe (`shared`), und `partner_tiles` reicht an MCP nur Freigegebenes
  durch, steuerbar nur mit „Steuern“. **Mock-verifiziert** (`check_partner_link`: Partner sieht/bedient nicht
  freigegebene Geräte, Fremde weiter nur die Liste, MCP-Durchreichung gefiltert). Zwischen PC und Pi noch nicht
  ausprobiert.
- **Knöpfe: Text oder Symbol (0.54.0, Review KN-1 bis KN-16 vom 12.11.2026).** Artefakt „Knöpfe: Text oder Symbol“,
  alle 186 Knöpfe aus PC- und Touch-Ansicht geprüft.
  - **Nur noch Symbol (Name im Tooltip):** J-Link Prüfen, Reset, Anhalten, Starten und Flashen (jetzt Download-Pfeil,
    alle in einer Reihe, KN-2 b); Oszilloskop Trennen und Kurve (KN-3 a); am Pi Neu einlesen, Start und Stop der
    Ausführen-Ansicht (Start/Stop bleiben breit, KN-4 b); im Editor Start und Stop (KN-5 b); Hilfe und Interface
    hinzufügen (KN-7 a); am Pi auch CAN Senden/Je ID/Leeren (KN-8 b) sowie Pause, Aufnahme und Diagramm entfernen
    im Verlauf (KN-9 a).
  - **„PicoScope 7 öffnen“ nur am PC**, im Touch-Profil ausgeblendet (KN-3, Notiz).
  - **Testablauf-Editor:** Der Hinweis „Noch kein Testablauf“ hat keine Knöpfe mehr („Ablauf öffnen …“ war doppelt
    zu Laden). Neu in der Werkzeugleiste neben Laden: **Neuer Ablauf** (Blatt mit Plus) leert die Tabelle bis auf
    eine Startzeile und löst die Verbindung zur Datei; mit geladenem oder eingetragenem Ablauf fragt er vorher nach
    (KN-5, Notiz).
  - **Symbol vor dem Text:** Handbedienung (Hand), FAIL zurücksetzen, die beiden Lösch-Knöpfe in den Geräte-
    Einstellungen und Koppeln… (KN-12 a, KN-14 a).
  - **Tooltips ergänzt:** alle ✓-Knöpfe ohne eigenen Tooltip zeigen „Übernehmen“ (in `IconButton`), Vollbild und
    Ein/Aus in der Leiste oben (KN-16 a).
  - Unverändert nach Review: Navigation mit Text, ALLE AUS/Quittieren, EIN/AUS, Presets und Zeitfenster, Export
    CSV/MF4, Dialog-Knöpfe, Diagramm/Signal/Y-Achse/Leeren/Verwerfen am Pi mit Text.
  - **Mock-verifiziert:** `check_testcase_hint` umgestellt (Neuer Ablauf mit und ohne Rückfrage, Start/Stop nur
    Symbol), übrige Prüfungen, Bildschirmfotos PC und Touch.
- **Knopf „Anordnen“ nur noch als Symbol (0.53.2, Nutzerwunsch 12.11.2026).** Verschiebe-Kreuz, im Modus Anordnen
  ein Haken auf Akzentfarbe; „Anordnen“ bzw. „Fertig“ stehen nur noch im Tooltip. Spart Platz für die Chips.
  **Mock-verifiziert** (`check_touch_ui`, `check_arrange_overlay`).
- **Sicherheits-Chip fest links in der Leiste oben (0.53.1, Nutzerwunsch 12.11.2026).** Er stand bisher im
  wischbaren Bereich und verschwand, wenn man die Geräte-Chips zur Seite wischte. Jetzt steht er vor diesem Bereich
  (`TopBar.adopt(..., leading=...)`), am PC und im Touch-Profil; ein Klick darauf öffnet wie bei den anderen Chips
  „Gerätezustand“. **Mock-verifiziert** (`check_touch_ui`: Chip außerhalb des Wischbereichs, bleibt beim Wischen
  sichtbar).
- **PC-Oberfläche nach dem Touch-Konzept, Verbund ohne Hauptschalter (0.53.0, Nutzerwunsch und PI-39 b,
  12.11.2026).**
  - **Rahmen wie im Touch-Profil auch am PC:** Navigation links (Symbol + Text, schmaler als am Pi) statt
    Reiterleiste, Leiste oben mit Sicherheits-, Verbund-, MCP- und Geräte-Chips, Vollbild-Knopf und ALLE AUS statt
    der Statusleiste unten. Meldungen erscheinen als kurzer Hinweis am unteren Fensterrand (vorher Statusleiste; im
    Touch-Profil waren sie bisher gar nicht zu sehen). Was am großen Bildschirm sinnvoll ist, bleibt: das Dashboard
    als Streifen über allen Seiten (abdockbar), Kacheln direkt mit der Maus ziehen (kein „Anordnen“), normale
    Schrift- und Feldgrößen, Tooltips, Tippen in Zahlenfelder. Die Rahmen-Regeln stehen dafür in
    `touch_ui.shell_qss()` (immer aktiv), `touch_qss()` enthält nur noch die Touch-Größen.
  - **PI-39 b – gekoppelter Partner ohne Hauptschalter:** Eine Anfrage mit Verbund-Kennung von der eingetragenen
    Partner-Adresse darf ohne Hauptschalter bedienen und belegen (`share_api.is_partner_caller`, LiveState kennt die
    aufgelöste Partner-IP). Die Kopplung mit Code-Bestätigung an beiden Rechnern ist die Freigabe. Der Hauptschalter
    mit Zeitfenster heißt jetzt „Fernsteuerung für andere Rechner“ und gilt nur noch für Fremde.
  - **MCP-Schalter und -Chip:** Die Ausnahme „Dieser Rechner ohne Hauptschalter“ heißt jetzt „Claude (MCP) darf
    steuern“ und steht direkt unter „Freigabe aktivieren“. Der Chip „MCP“ in der Leiste oben ist grün, wenn Claude
    steuern darf, sonst grau (nur lesen). Claude bedient Partnergeräte nach der Regel des eigenen Rechners.
  - **Mock-verifiziert:** `check_partner_link` (Partner bedient ohne Hauptschalter; ohne Verbund-Kennung oder von
    fremder Adresse weiter abgewiesen), `check_touch_ui` (PC-Rahmen, Wechsel PC ↔ Touch, Hinweis für Meldungen),
    alle übrigen Prüfungen. Zwischen PC und Pi noch nicht ausprobiert.
- **Verbund ohne eigenen Reiter: Partnergeräte in Übersicht und Steuerung (0.52.0, Nutzerwunsch 12.11.2026).**
  - Der Reiter „Verbund“ mit seinen allgemeinen Partnerkacheln ist weg. Die freigegebenen Geräte des anderen Rechners
    stehen in Übersicht und Steuerung mit denselben Kacheln wie eigene Geräte (Netzteil, Last, Batterie-Simulator,
    Funktionsgenerator, microHIL; CAN nur in der Übersicht), unter dem Namen, den sie am Partner haben. Einziges
    Merkmal ist ein Netzwerk-Symbol hinter dem Kacheltitel (`lab_gui/remote_badge.py`, Tooltip: Rechnername).
  - `lab_gui/partner_devices.py` übersetzt den Schnappschuss des Partners in dieselben Signale wie der DeviceWorker
    (Kennung `@<rechner>/<id>`) und die Bedienung einer Partnerkachel in Partner-Aktionen (dieselben Codes wie
    Freigabe und MCP). „Ausgang EIN“ am Netzteil schickt wie bei eigenen Geräten erst Spannung und Strom, dann den
    Ausgang. Was der Partner nicht fernsteuern lässt (Handbedienung, OVP/OCP, Speicherplätze, PWM, 12-V-Ausgänge,
    Grenzwert des Batterie-Simulators, Umbenennen), ist in der Partnerkachel ausgeblendet.
  - Bedienbar nur mit Freigabe „Steuern“, eingeschaltetem Hauptschalter am Partner, ohne Testablauf/Sicherheits-
    abschaltung dort und mit frischen Werten; sonst ist die Kachel gesperrt. Der Verbund-Chip färbt sich dann gelb
    und nennt den Grund im Tooltip (vorher im Kopf des Reiters). Eine abgelehnte Bedienung zeigt ihren Grund kurz an
    der Kachel.
  - Damit die Partnerkachel Ausgangszustand und Sollwerte zeigen kann, meldet die Freigabe jetzt beim Netzteil auch
    `output`, `set_voltage`, `set_current` und bei der Last `input`.
  - Anordnen: Das Abbild der Übersicht lag im Touch-Profil über der Dashboard-Fläche statt über dem sichtbaren
    Ausschnitt der Seite und war deshalb nicht herausgezoomt; jetzt liegt es über der Seite.
  - **Mock-verifiziert:** neue Prüfung `tools/check_partner_devices.py` (Rundlauf Zustand → Freigabe → Partnerkachel,
    Bedienbarkeit, jede Bedienung → richtiger Aktionscode), `check_partner_link` auf die neue Darstellung umgestellt
    (Partnerkachel in Übersicht und Steuerung, Bedienen kommt beim Partner an, Sperre bei Hauptschalter aus,
    Verbindungsverlust). Zwischen PC und Pi noch nicht ausprobiert.
- **Touch-Oberfläche nach dem ersten Verbund-Test am Pi (0.51.0, Nutzerfeedback und PI-37 a, 12.11.2026).**
  - **Texttastatur:** Im Kiosk am Pi öffnete ein Textfeld (Partner-Adresse, Namen, Dateinamen) keine Tastatur;
    squeekboard läuft zwar, wird ohne Taskleiste aber nie eingeblendet. Im Touch-Profil öffnet jetzt jedes Textfeld
    eine eigene Tastatur im Stil des Zahlenfelds (`lab_gui/touch_keyboard.py`): QWERTZ mit Umlauten, Umschalten für
    einen Buchstaben, Zeichenebene, `. : - _ / @`, Leerzeichen, Löschen, Rücktaste; Validator und Höchstlänge des
    Felds gelten, „Übernehmen“ meldet den Text wie eine Eingabe von Hand. Zahlen- und Hex-Felder behalten ihr
    Tastenfeld. PI-6 a gilt damit für Texte nicht mehr.
  - **Anordnen mit Übersicht:** Im Modus „Anordnen“ ließ sich nicht wischen, Kacheln außerhalb des Bildes waren nicht
    erreichbar. Jetzt liegt über Übersicht und Steuerung ein auf die Fensterfläche verkleinertes Abbild aller Kacheln
    (`lab_gui/arrange_overlay.py`); Kachel greifen, ablegen, die Ansicht ordnet um. Dabei gefunden: In der Steuerung
    rechnete die Zielzelle im Touch-Profil mit gleich hohen Zeilen, die Kacheln haben dort aber ihre natürliche Höhe --
    ab der zweiten Zeile landete eine Kachel daneben. Die Rechnung nimmt jetzt die echten Rastergrenzen.
  - **CAN-Bus-Einstellungen:** Statt einer Tabelle mit zehn Spalten (passte bei 1024 px nicht) eine Karte je Interface
    in zwei Zeilen: Interface, Kanal (Lupe, Warnsymbol), Gerät am Bus, Entfernen / Bitrate, Bezeichnung, DBC-Datei;
    die Serial-Baudrate erscheint nur bei SLCAN.
  - **Erklärtexte entfernt** (Nutzervorgabe: Erklärtexte nur als letztes Mittel, wieder hinzufügen nur, wo Feedback
    zeigt, dass etwas nicht selbsterklärend ist): alle Hinweisabsätze in den Einstellungen (Simulation, CAN, SCPI,
    J-Link, Sicherheit, Netzwerk-Freigabe, Fernsteuerung, Freigabe je Gerät, Verbund, Geräte-Info), der Hinweis zur
    Handbedienung des Netzteils, der Arbiträrsignal-Hinweis im Prüfschritt; Klammerzusätze an Häkchen und Feldern
    gekürzt („Simulationsmodus“, „Dark Mode“, „Touch-Bedienung“, „Kachelfarben“, „Partner-Adresse“ …). Leere
    Testablauf-Liste und Ablaufliste am Pi zeigen nur noch Titel, Knöpfe und den Ordner. Kopplung bestätigen: kurze
    Frage, Knopf „Code gleich – koppeln“ statt Hinweistext. Tooltips bleiben.

### Behoben
- **0.51.0:** PC-Log: Ein nicht gesteckter CAN-Adapter schrieb alle 3 s „CAN-Interface … nicht erreichbar“, stundenlang;
  jetzt nur beim ersten Mal und bei neuem Grund. Die Verbund-Warnung „Uhren weichen um … ab“ kam bei jeder kleinen
  Änderung des Messwerts erneut ins Log, jetzt nur, wenn sie neu auftritt.
- **0.50.2:** Netzteil HCS-34xx: Kam auf die Messwert-Abfrage `GETD` nur ein leeres „OK“ (am Pi am 12.11.2026, vermutlich
  das verspätete OK eines Sollwert-Befehls), warf der Treiber einen `ValueError`. Der Worker trennte das Netzteil als
  „unerwarteter Fehler“ und setzte es beim Wiederverbinden auf 0 A. Jetzt fragt der Treiber bei einer unklaren
  Antwort einmal neu; bleibt sie unklar, ist das ein normaler Kommunikationsfehler. Auch die übrigen Antworten mit
  Nicht-Ziffern werden als Kommunikationsfehler gemeldet. Prüfung: `check_serial_unplug` (Mock).
- **0.50.1:** Ein beim Verbund-Partner nur eingetragener, aber nicht antwortender Batterie-Simulator (z. B. Vector-Adapter
  nicht gesteckt) sperrte hier das Senden von 0x130 von Hand bzw. per CAN-Schritt. Es zählt jetzt nur ein Simulator,
  der online ist (am 12.11.2026 beim ersten echten Koppeln von PC und Pi gesehen).

### Hinzugefügt
- **Kachel „Prüfling“ (0.60.2, FT-1 Teil 3, 13.11.2026).** Sobald ein Prüfling eingestellt ist (im
  Simulationsmodus immer), erscheint er als Gerät in Steuerung, Übersicht (Session, Zahl der DTCs, letzte
  Bedienung) und Leiste oben („ECU“), online mit seinem CAN-Interface. Die Kachel wechselt die Session,
  entsperrt, liest eine DID (Werte mit Einheiten aus dem ODX), liest und löscht den Fehlerspeicher (mit Texten)
  und setzt das Steuergerät zurück (Löschen und Reset mit Rückfrage); während eines Testlaufs ist sie gesperrt.
  Englische Texte für alle UDS-Teile. Behoben dabei: ein ISO-TP-Sendeversuch auf einen schon geschlossenen Bus
  (beim Beenden) warf einen Traceback. Die Kommandozeile startet schneller (~2 s statt ~4,4 s): `main.py` lädt
  das Hauptfenster erst nach der Weiche, `headless` den Instanz-Client nur bei laufender Instanz;
  `check_runs_api` wartet unter Last bis 120 s auf den Kindprozess. **Mock-verifiziert:** neue Prüfung
  `tools/check_uds_tile.py`.
- **UDS-Schritte im Testablauf (0.60.1, FT-1 Teil 2, 13.11.2026).** Neue Geräteart „Prüfling (UDS)“ mit den
  Aktionen Session wechseln, Entsperren, DID lesen, DID schreiben, Fehlerspeicher lesen/löschen, Routine, Reset
  und rohe Anfrage. Parameter über „UDS-Parameter…“ (Auswahl aus dem ODX: Sessions, Stufen, DIDs mit Elementen
  und Einheiten, Routinen), gespeichert in `params` (Format v3). Jeder Schritt hat eine Erwartung „positive
  Antwort“ oder „negative Antwort (NRC 0x..)“; Fehlerspeicher lesen kann verlangen, dass DTCs gesetzt, nicht
  gesetzt oder der Speicher leer ist. Eine Abweichung zählt als verletzte Prüfung und bricht ab (Exit 1), keine
  Antwort als Fehler (Exit 2). „DID lesen“ liefert den Wert eines Elements (Wertetabelle: Rohwert) für die
  Prüfung mit Bereich, Anforderungen und eine Variable – so lassen sich etwa Startzähler oder Versorgung in
  Bedingungen nutzen. Ohne eingestellten Prüfling startet ein Ablauf mit UDS-Schritten nicht. Bericht und
  Kommandozeile wie bei den anderen Schritten. **Mock-verifiziert:** neue Prüfung `tools/check_uds_steps.py`
  (Urteile, ganzer Ablauf gegen das nachgebildete Steuergerät über `labcontrol run`, Abweichungen Exit 1,
  fehlender Prüfling Exit 3, Editor und Dialog). Am Evalboard noch nicht.
- **UDS-Grundlage (0.60.0, FT-1 Teil 1, FP-9 a / FP-10 b / FP-11 b / FP-12 a, 13.11.2026).**
  - ODX-Leser (`uds_odx.py`, eigene Implementierung, nur Standardbibliothek) für den Export von neXtBSW
    `tools/diaggen` (`.odx-d` oder `.pdx`): Sessions, Security-Stufen, DIDs mit Elementen (Kodierung, Byte-
    Reihenfolge, Skalierung, Wertetabelle, Einheit), Routinen, DTCs, CAN-IDs, Füllbyte, P2.
  - UDS-Client (`uds_client.py`) mit can-isotp und udsoncan (neue Abhängigkeiten, reines Python): der Bus bleibt
    beim Geräte-Worker, ISO-TP bekommt die Frames direkt aus dem CAN-Lesethread (`CanTap`), nicht erst im
    Poll-Zyklus. Dienste: Session (mit TesterPresent), Entsperren (wie neXtBSW: UID aus 0xF18C, HMAC-SHA256),
    DID lesen/schreiben, Fehlerspeicher lesen/löschen, Routine, Reset, rohe Anfrage; Ergebnis positiv oder NRC.
  - `UdsService`: eigener Thread, Ergebnisse als Signal; Einstellungen → Geräte → „Prüfling (UDS)“: Name,
    CAN-Interface, ODX-Datei, Schlüsselname. Der Master-Schlüssel liegt als `<gemeinsamer Ordner>/keys/<Name>.key`
    (64 Hex-Zeichen, FP-11 b) und wird nie geloggt oder gespeichert.
  - Nachgebildetes Steuergerät am simulierten Bus (`uds_sim.py`, „LabControl SimECU“, eigenes ODX): im
    Simulationsmodus ohne Einstellung der Prüfling „Simulation“.
  - Ablaufschritte und Kachel folgen (0.60.1/0.60.2).
  - **Mock-verifiziert:** neue Prüfung `tools/check_uds.py` (ODX der Nachbildung und ein frischer diaggen-Export
    des neXtBSW-Demo-Projekts, Schlüssel, alle Dienste über den echten CAN-Lesethread, NRCs 0x31/0x33/0x35/0x7F,
    Schlüssel aus dem gemeinsamen Ordner, Antwortzeit < 0,5 s). **Hardware-verifiziert am Evalboard S32K144
    (14.11.2026, PI-46 a, PC an A-CAN, HCS16 12 V):** Testablauf über REST/MCP mit ODX aus diaggen – Session
    Default/Extended, DIDs lesen (Software-Kennung, Seriennummer, Workspace, EcuConditions.supply 11 965 mV bei
    11,98 V am Netzteil, Startzähler), Fehlerspeicher lesen; LedSelfTest antwortet ohne Entsperren korrekt mit
    NRC 0x33. Entsperren und Schreiben noch nicht (Schlüssel liegt nicht im gemeinsamen Ordner).
- **Anforderungen (0.59.3, FT-3, FP-22 d / FP-23 a / FP-24 a, 13.11.2026).**
  - Register: Einstellungen → Allgemein → „Anforderungsregister“, StrictDoc-Dateien direkt (z. B. neXtBSW
    `doc/requirements/safety/ssr.sdoc`, SSR und Klauseln) sowie CSV/Markdown-Tabellen für andere Projekte.
  - Prüfungsdialog: Feld „Anforderungen“ mit Vervollständigung aus dem Register; die Zeile zeigt sie hinter
    der Prüfung. Anforderungen des ganzen Ablaufs weiter unter „Eigenschaften des Ablaufs…“.
  - Urteil je Anforderung: bestanden nur, wenn mindestens eine Prüfung lief und alle bestanden; eine verletzte
    → nicht bestanden; ohne gelaufene Prüfung → nicht geprüft. Anforderungen des ganzen Ablaufs gelten für alle
    Prüfungen und sind nur bei vollständig durchgelaufenem Ablauf bestanden. Bericht (Abschnitt
    „Anforderungen“), `run-result.json` (`requirements`) und JUnit (`requirement.<ID>`) nennen es.
  - `labcontrol coverage [--results ORDNER] [--register DATEI] [--csv x.csv] [--md x.md]`: Abdeckung über alle
    `run_*.json` (Standard: Berichtsordner aller Rechner auf dem Netzlaufwerk); je ID das Urteil des jüngsten
    Laufs, Zahl der Läufe, Registereinträge ohne Lauf als „nicht geprüft“.
  - **Mock-verifiziert:** neue Prüfung `tools/check_requirements.py` (Parser auch gegen das echte `ssr.sdoc`,
    Urteile, Abdeckung, Editor, Lauf mit Register und `coverage`).
- **Messmittel (0.59.1, FT-8, FP-20 a / FP-21 a, 13.11.2026).** Beim Verbinden meldet jedes Gerät Typ,
  Seriennummer und Firmware (Last, Funktionsgenerator, microHIL per Kennungsabfrage; Netzteil: Typ aus den
  Nennwerten, USB-Seriennummer, keine Firmware-Abfrage; Oszilloskope und Batterie-Simulator aus ihren Meldungen).
  Einstellungen → Geräte → „Messmittel“: Inventarnummer, Kalibrierdatum und Fälligkeit je Gerät, gespeichert in
  `messmittel.json` im gemeinsamen Ordner (PC und Pi sehen denselben Stand). Bericht (Abschnitt „Messmittel“),
  `run-result.json` (`instruments`, `warnings`) und JUnit (`property instrument`, `calibration.expired`,
  Warnung in `system-err`) nennen die verwendeten Messmittel; eine abgelaufene Kalibrierung ist nur eine Warnung,
  der Lauf gilt weiter als bestanden. **Mock-verifiziert:** neue Prüfung `tools/check_instruments.py`.
- **Testläufe über REST, MCP und die laufende Instanz, Nachtlauf am Pi (0.59.0, FP-2 c / FP-6 a, 13.11.2026).**
  - REST: `GET /api/v1/testcases` (Abläufe im gemeinsamen Ordner), `POST /api/v1/runs` `{"testcase", "vars"}`,
    `GET /api/v1/runs[/<id>]` (Stand mit Meldungen), `…/result`, `…/junit`, `…/report`, `POST …/stop`
    (wie Stop: ALLE AUS). Starten/Stoppen wie Steuern: Token, Steuerrecht für den Aufrufer, Sperrzustand frei.
    Nur Abläufe aus dem gemeinsamen Ordner; einen Dateipfad (`"path"`) darf nur ein Aufrufer am selben Rechner
    nennen. Der Ablauf wird in den Editor geladen (der Kiosk zeigt ihn); hat der Editor ungespeicherte
    Änderungen, lehnt der Start ab (`editor_modified`), fehlen Geräte ebenso (`devices_missing`).
  - Jeder Lauf, auch aus dem Fenster, steht im Laufregister (`run_registry.py`) und legt
    `run_<id>.json/.xml/.html` im Berichtsordner ab (aufs Netzlaufwerk wie die anderen Berichte).
  - MCP: `list_testcases`, `run_testcase`, `get_run` (auch Ergebnis-JSON und JUnit), `stop_run`.
  - Kommandozeile: läuft LabControl schon, geht `run` über die laufende Instanz (`instance_cli.py`) statt mit
    Exit 3 abzulehnen; wartet bei fehlenden Geräten bis `--wait-devices`, holt Ergebnis, JUnit und Bericht,
    Strg+C hält den Lauf an. `devices` listet die Kacheln der Instanz.
  - Nachtlauf am Pi: `tools/pi/nightly_pi.sh <ablauf.json> [HH:MM]` richtet `labcontrol-nightly.timer` ein
    (`--now` einmal sofort, `--off` abschalten).
  - **Mock-verifiziert:** neue Prüfung `tools/check_runs_api.py` (API mit Stub, echtes Fenster mit Freigabe:
    Start, Stand, Dateien, Fehlerfälle, Stopp; Kommandozeile über die Instanz mit Exit 0 und Dateien).
  - **Hardware-verifiziert am Pi (13.11.2026, 09:28, 0.59.1):** bei laufendem Kiosk `devices` über die Instanz
    (eigene und Partnergeräte) und `run` mit HCS60 auf 1 V / 0 A über die Instanz → Exit 0, Ergebnis, JUnit und
    Bericht geholt, `run_<id>.*` im Berichtsordner, Messmittel HCS60 mit Typ und Seriennummer; Nachtlauf mit
    `nightly_pi.sh` eingerichtet, einmal ausgelöst (Exit 0) und wieder abgeschaltet. Dabei fiel das fehlende
    ALLE AUS am Ende auf (0.59.2).
- **Fundament für die neuen Prüfstandsfunktionen (0.58.0, Umsetzungsplan FP-1..29, 13.11.2026).**
  - **Kommandozeile ohne Fenster** (FT-4): `python lab_gui/main.py run ablauf.json --report x.html --junit x.xml
    --json x.json --var name=wert --simulation --wait-devices 15 --timeout 0` (als .exe `LabControl.exe run …`),
    dazu `devices`. Wartet auf die Geräte des Ablaufs, schreibt HTML-Bericht, JUnit-XML (je Prüfschritt ein
    Testfall, Anforderungen als `property`) und `run-result.json` (Grundlage für Anforderungs-Abdeckung und Trends).
    Exit-Codes (FP-3 a): 0 bestanden, 1 nicht bestanden (auch verletzte Prüfung mit Abbruch), 2 Abbruch/Fehler/
    Sicherheitsabschaltung, 3 Konfiguration oder Geräte fehlen, 130 unterbrochen (Strg+C/SIGTERM). Am Ende immer
    ALLE AUS (FP-4 a), beim Beenden wie das Fenster: Netzteile mit 1 V / 0 A zur Handbedienung frei. Geräte eines
    Verbund-Partners und J-Link-Schritte gehen ohne Fenster noch nicht (Exit 3).
  - **Sperre gegen eine zweite Instanz** auf demselben Datenordner (`labcontrol.lock`, `instance_lock.py`): ein
    zweites Fenster meldet „LabControl läuft bereits.“, die Kommandozeile endet mit Exit 3. Der Lauf über die
    laufende Instanz (FP-2 c, z. B. am Pi neben dem Kiosk) kommt mit den REST-Läufen in 0.59.
  - **Ablaufformat v3** (FP-5 a): je Schritt `params` (für UDS, Profile, Fehlerbox, XCP) und `requirements`;
    unbekannte Felder aus neueren Versionen bleiben beim Laden und Speichern erhalten, auch im Editor. Für den
    ganzen Ablauf `meta` mit Beschreibung, Anforderungen und Quelle/Senke, im Editor über „Eigenschaften des
    Ablaufs…“. Ohne diese Inhalte wird weiter Format 2 geschrieben, ältere Versionen lesen die Datei also weiter.
  - **Verriegelung Netzteil/Last im Testablauf** (FP-7 b): Einstellungen → Sicherheit → Paare aus Netzteil und
    Last. Im Ablauf wird „Ausgang EIN“ abgelehnt, solange das andere Gerät des Paares an ist oder sein Zustand
    unbekannt ist (der Lauf endet mit Fehler und ALLE AUS). Ein Ablauf kann das mit „Netzteil und Last gleichzeitig
    (Quelle/Senke)“ aufheben, z. B. um eine Batterie nachzubilden; der Bericht vermerkt Verriegelung und Freigabe.
    Kachel, Speicherplätze und Netzwerk sind bewusst nicht verriegelt. Nur Geräte dieses Rechners (FP-8 a).
  - Die Ablauf-Steuerung steckt nicht mehr im Hauptfenster, sondern in `run_session.py` (`RunSession`,
    `DeviceDirectory`, `Interlock`); Fenster und Kommandozeile nutzen denselben Weg.
  - **Mock-verifiziert:** neue Prüfung `tools/check_headless_run.py` (Format v3 inkl. Editor, Verriegelung,
    Kommandozeile mit allen Exit-Codes, JUnit, JSON, Bericht, zweite Instanz; SIGTERM nur unter Linux) und alle
    46 Prüfungen unter Windows und Linux (WSL Ubuntu). `check_device_portability` erwartet jetzt Format 2 für
    Dateien ohne v3-Inhalte.
  - **Hardware-verifiziert am Pi (13.11.2026, 08:55, 0.58.1):** Kommandozeile bei laufendem Kiosk → Exit 3;
    Dienst gestoppt, `devices` listet Last, HCS60, CAN und Batterie-Simulator; Gut-Lauf mit HCS60 auf 1 V / 0 A
    (Ausgang kurz EIN, Prüfung 0,12 V im Bereich) → Exit 0 mit JUnit, JSON und Bericht; mit Paar HCS60/Last lehnt
    der Ablauf „Last EIN“ bei eingeschaltetem Netzteil ab → Exit 2, ALLE AUS, die Last war nie eingeschaltet.
    Danach jeweils Freigabe der Netzteile wie beim Beenden. Quelle/Senke nur mock-verifiziert (nicht am
    parallel verdrahteten Paar ausprobiert).
- `tools/pi/netzlaufwerk_pi.sh`: hängt ein SMB-Netzlaufwerk am Pi per systemd-Automount ein (`nofail`, 15 s Frist,
  Zugangsdaten nur in `/etc/labcontrol/smb-credentials`, Passwort verdeckt abgefragt) und trägt `<mount>/LABCONTROL`
  als Netzlaufwerk in LabControl ein (12.11.2026). Am PC ist das Netzlaufwerk `\\192.168.178.1\data_exchange\LABCONTROL`
  eingetragen (Zugangsdaten in der Windows-Anmeldeinformationsverwaltung); die Datenablage hat die vorhandenen
  Erfassungen dorthin verschoben.
- **Verbund: Koppeln statt Token abtippen (0.50.0, Nutzerwunsch 12.11.2026).**
  - Einstellungen → Netzwerk → Verbund: Adresse eintragen, **„Koppeln…“**. Beide Rechner zeigen denselben
    6-stelligen Code, am anderen erscheint „Kopplung anfragen“ mit „Koppeln“/„Ablehnen“. Nach der Bestätigung
    tauschen beide ihre Token aus, tragen sich gegenseitig als Partner ein (der Gefragte nimmt Absenderadresse und
    gemeldeten Port) und schalten den Verbund ein -- am Pi muss nichts getippt werden.
  - Neue Routen `/api/v1/pair` (Anfrage), `/pair/<id>` (Stand, nach Bestätigung mit Token), `/pair/<id>/complete`
    und `/cancel`, ohne Token. Geschützt durch die Bestätigung am Bildschirm mit Code-Vergleich, eine geheime
    Anfrage-ID (128 Bit), 60 s Frist, höchstens eine offene Anfrage und 3 s Sperre nach Ablehnen/Abbruch
    (`lab_gui/pairing.py`, `pairing_dialog.py`). Der eigene Token wird erst nach der Bestätigung übergeben; fehlt
    einer, wird er vorher erzeugt. Die Freigabe-Einstellung (lokales Netz) stellt LabControl nicht selbst um, die
    Statuszeile erinnert daran.
  - **Mock-verifiziert:** neue Prüfung `tools/check_pairing.py` (Tabelle, Routen, zwei Hauptfenster: Koppeln mit
    Verbindungsaufbau, Ablehnen, Abbrechen). Alle 38 Prüfungen unter Windows grün, die betroffenen auch unter Linux.
    Zwischen PC und Pi noch nicht ausprobiert.
- **Verbund Pi + PC, Stufe V4: Claude über den PC, gemeinsame Aufzeichnung, ein 0x130-Sender, LAN-Oszilloskop an
  einem Rechner (0.49.0, Entscheidungen PI-28 a, PI-29 a, PI-32 a, PI-33 a, 12.11.2026).**
  - Claude/MCP (PI-32 a): Der MCP-Server spricht weiter nur mit dem PC. Dessen Freigabe zeigt Aufrufern auf demselben
    Rechner zusätzlich die Geräte des Partners als `@<Rechner>/<ID>` (z. B. `@raspberrypi/psu:0001`, mit `partner` im
    Eintrag); andere Aufrufer und der Partner selbst bekommen nichts durchgereicht (keine Schleife). Befehle daran
    prüft der PC (Hauptschalter bzw. lokale Ausnahme, Sperrzustand, Aktion und Wert gegen die Nennwerte der
    Partnerkachel) und reicht sie an den Besitzer weiter, der wie immer selbst prüft. Vorher belegt der PC das Gerät
    dort („Claude (MCP)“, `lab_gui/partner_passthrough.py`); weitere Geräte erweitern die Belegung. Lebenszeichen wie
    bei Abläufen: fehlt es 3 s, schaltet der Besitzer ab. Die Belegung endet nach 10 min ohne Claude-Befehl, bei
    ALLE AUS, Sicherheitsabschaltung, Ablaufstart und Umstellen des Verbunds (Freigeben schaltet nichts ab).
    `control_blocked`/`at` nennen, an welchem Rechner es hakt. MCP-Hinweistext ergänzt.
  - Aufzeichnung (PI-33 a): Werte von Partner-Netzteilen, -Lasten und -microHILs laufen jetzt auch in Verlauf und
    Aufzeichnung (CSV/MF4) des Leitstands, nicht nur in Bedingungen und Bericht (Sekundentakt, Zeitstempel beim
    Eintreffen). Die Freigabe meldet die Uhrzeit mit Millisekunden (`clock`); weichen die Uhren um mehr als 1 s ab,
    zeigt der Verbund-Chip einen Hinweis (NTP prüfen).
  - CAN (PI-28 a): Der Batterie-Simulator-Treiber hört 0x130 mit. Sendet ein anderer Teilnehmer 0x130 (z. B. LabControl
    am anderen Rechner), wird „Fernsteuerung EIN“ abgelehnt; vor dem ersten Einschalten wird 0,5 s mitgehört. Ein
    fremder Sender während der eigenen Fernsteuerung steht in Kachel, Freigabe (`foreign_sender`) und Log. 0x130 von
    Hand oder per CAN-Schritt ist gesperrt, solange am Bus ein Batterie-Simulator hängt oder der Verbund-Partner einen
    führt.
  - LAN-Oszilloskop (PI-29 a): Die Freigabe meldet die eingetragenen LAN-Oszilloskope (`lan_scopes`); ist dieselbe
    Adresse an beiden Rechnern eingetragen, zeigen Verbund-Chip und Einstellungen einen Hinweis.
  - Belegung erweitern: PartnerLink gab eine alte Belegung bisher in einem eigenen Thread frei -- die neue Anforderung
    konnte vorher ankommen und an der eigenen alten Belegung scheitern. Freigeben und Belegen laufen jetzt
    nacheinander im selben Thread.
  - **Mock-verifiziert:** neue Prüfung `tools/check_verbund_v4.py` (zwei Hauptfenster: Durchreichen, Bedienen über die
    Freigabe des PCs wie der MCP-Server, Belegung und Sperre beim Besitzer, ALLE AUS, Leerlauf, Abschalten nach 3 s
    ohne Lebenszeichen, Verlauf/Aufzeichnung, Hinweise, 0x130-Sperre), `check_battsim` um fremde 0x130-Sender
    erweitert. Alle 37 Prüfungen unter Windows grün, die betroffenen auch unter Linux (WSL). Mit echter Hardware noch
    nicht geprüft (Batterie-Simulator am Pi, Claude über den PC).
- **J-Link als Gerät am PC: Flashen, Reset, Anhalten, Starten (0.48.0, Verbund V3, Entscheidung PI-31 a,
  11.11.2026).**
  - Treiber `device-driver/jlink/` über den J-Link Commander, je Bedienung ein eigener Prozess -- LabControl hält den
    J-Link nie dauerhaft, der Debugger in der IDE bleibt nutzbar. Keine Hintergrund-Abfrage (jede öffnet die Sonde).
    Zeitlimit 30 s (Flashen 180 s); bei Ablauf nennt die Meldung den EDU-Bestätigungsdialog als wahrscheinlichen
    Grund. `.bin` abgelehnt (keine Startadresse), HEX/SREC/ELF gehen.
  - `lab_gui/jlink_service.py`: eigene Threads statt DeviceWorker (Flashen blockiert sonst den Abfrage-Zyklus der
    Netzteile), höchstens eine Bedienung gleichzeitig, Log je Bedienung wie PI-15, beim Flashen mit Dateiname und
    SHA-256.
  - Einstellungen → Geräte → J-Link: Zielbaustein, SWD/JTAG, Takt, optional Seriennummer und Pfad zum Commander
    (sonst automatisch gesucht). Kachel in Steuerung und Übersicht (Ziel, Zielspannung, Kern, letzte Bedienung,
    Datei; Prüfen, Reset, Anhalten, Starten, Flashen…). In der Simulation gibt es `jlink:SIM`.
  - Testablauf: Geräteart „J-Link“ mit „Firmware flashen“ (Datei in der Wert-Spalte, neues Feld
    `TestStep.file_path`), „Reset“, „Anhalten“, „Starten“, „Verbindung prüfen“; ein Fehler bricht den Ablauf ab.
    Der Watchdog überwacht J-Links nicht (keine Messwerte). Über den Verbund geht der J-Link nicht -- Abläufe mit
    J-Link startet man am PC (Leitstand). RTT-Ausgabe (PI-31 b) folgt später.
  - **Mock-verifiziert:** neue Prüfung `tools/check_jlink.py` (aufgezeichnete Commander-Ausgaben, Treiber gegen einen
    nachgebauten Commander inkl. Fehler und Zeitlimit, Dienst mit Simulation, Hauptfenster mit Kachel, Testablauf,
    Fehlerabbruch, Editor). Kein echter J-Link angesprochen (EDU-Dialog) -- Hardware-Test steht aus. Alle 36
    Prüfungen unter Windows grün, die betroffenen auch unter Linux (WSL).
  - `check_touch_ui`: Mit der J-Link-Kachel rutschte die Netzteil-Kachel in die rechte Spalte (x ≈ 900) -- außerhalb
    des nur 800 px breiten Offscreen-Bildschirms, Mausereignisse dort gehen verloren (unter Linux). Die Prüfung stellt
    das Netzteil jetzt nach vorn und meldet bei einem Fehlschlag, welches Widget getroffen wurde.
- **Verbund Pi + PC, Stufe V2: gemeinsame Testabläufe mit Belegung und Lebenszeichen (0.47.0, Entscheidungen
  PI-24 a, PI-25 a, PI-26 a, 11.11.2026).**
  - Leitstand (PI-24 a): Partnergeräte stehen in der Geräteauswahl des Testablaufs („Pi · Netzteil 1“, ID
    `@<Rechner>/<ID>`, `verbund_ids.py`); ihre Messwerte (Netzteil, Last, microHIL) kommen aus der Abfrage im
    Sekundentakt in Bedingungen, Pass/Fail-Prüfungen und Bericht. Ein Schritt am Partnergerät geht über die Freigabe
    des Partners und wartet auf dessen Bestätigung. Nicht über den Verbund: Arbiträrsignal, Leseschritte, CAN --
    solche Abläufe starten mit Meldung nicht, ebenso ohne Verbindung zum Partner.
  - Speichern mit aktivem Verbund schreibt auch eigene Geräte mit Rechnernamen; Laden löst den eigenen Rechnernamen
    auf, ein unbekannter Rechner fällt auf ein gleichnamiges eigenes Gerät zurück (umgesteckt).
  - Belegung (PI-25 a): Beim Start belegt der Leitstand die Partnergeräte, die der Ablauf bedient (`POST
    /api/v1/leases`, `lease_table.py`; dieselben Hürden wie das Bedienen). Beim Besitzer: Kachel gesperrt mit Hinweis
    „belegt durch <Rechner> · <Ablauf>“ (Handbedienung bleibt), kein Preset, Bedienungen anderer Aufrufer -> 409
    `leased`; die Belegung steht als `leased_by` in der Kachel der Freigabe. Freigabe am Ende des Laufs.
  - Lebenszeichen (PI-26 a): Leitstand verlängert jede Sekunde; ohne Verlängerung 3 s lang schaltet der Besitzer die
    belegten Geräte ab (neuer Worker-Slot `devices_off`, wie ALLE AUS je Gerät) und meldet es; der Leitstand bricht
    nach 3 s ohne bestätigtes Lebenszeichen den Lauf ab.
  - Mock-verifiziert: neue Prüfung `tools/check_partner_v2.py` mit zwei Hauptfenstern (Besitzer „pi-sim“ +
    Leitstand): Belegungstabelle, Editor/Speichern/Laden, Lauf mit Partner-Netzteil inkl. Prüfung auf dessen
    Messwert, Kachel gesperrt (Sollwert/Ausgang aus, Handbedienung frei), fremde Bedienung 409, Freigabe nach dem
    Ende, Ablehnung nicht unterstützter Aktionen, ALLE AUS bricht ab, Netz weg: Besitzer schaltet nach 3 s ab und
    Leitstand bricht nach 3 s ab. Unter Windows (35 Prüfungen) und Linux (WSL) grün.
  - **Am Pi geprüft (11.11.2026, Simulation, ohne Geräte):** Testaufbau als Leitstand auf dem Pi selbst gegen das
    laufende LabControl 0.47.0 (lokal, weil der Hauptschalter sich bewusst nicht aus der Ferne einschalten lässt):
    Belegung erteilt und in der Kachel gemeldet, Bedienen mit Belegung ok, fremde Bedienung `leased`, mit Lebenszeichen
    nach 5 s noch belegt (5,0 V), danach ohne Lebenszeichen abgeschaltet -- laut Pi-Log 3,0 s nach dem letzten
    Lebenszeichen (22:50:19,8 -> 22:50:22,800), Spannung 0 V, Verlängern danach `unknown_lease`. Pi-Einstellungen
    danach zurückgesetzt. Offen: Lauf vom PC aus mit echten Geräten am Pi.

### Geändert
- **ALLE AUS bricht einen laufenden Testablauf ab (0.47.0).** Bisher schaltete der Knopf (und ALLE AUS über
  MCP/Netzwerk) nur die Ausgänge ab, der Ablauf lief weiter, und sein nächster Schritt konnte sie wieder
  einschalten. Jetzt endet der Lauf mit „ALLE AUS – Ablauf abgebrochen“. Gefunden beim Verbund V2: ALLE AUS vom
  Partner muss einen gemeinsamen Ablauf beenden.

### Hinzugefügt
- **Testablauf speichern: Konfliktprüfung (0.46.0, Entscheidung PI-30 a, 11.11.2026).** Pi und PC teilen sich den
  Ordner der Abläufe (PI-12 b). Wurde die geöffnete Datei seit dem Laden/letzten Speichern anderswo geändert (Vergleich
  über den Inhalt, SHA-256 -- Änderungszeiten sind auf Netzlaufwerken zu ungenau), fragt „Speichern“ nach:
  „Überschreiben“, „Als Kopie speichern“ (Vorgabe; „Name (Kopie).json“, „(Kopie 2)“, …) oder „Abbrechen“. Der
  Speichern-Dialog startet bei der geladenen Datei. Handbuch de/en ergänzt.
  - **Mock-verifiziert:** neue Prüfung `tools/check_testcase_save_conflict.py` (unverändert ohne Rückfrage, Abbrechen,
    Kopie und zweite Kopie, Überschreiben, kein Fehlalarm danach, anderer Name ohne Rückfrage).
- **Verbund Pi + PC, Stufe V1: Partnergeräte sehen und bedienen, ALLE AUS über beide Rechner (0.45.0,
  Entscheidungen PI-23 a, PI-27 a, 11.11.2026).** Eine LabControl-Instanz koppelt sich über die vorhandene
  Netzwerk-Freigabe mit einer zweiten (z. B. PC mit dem Pi); jedes Gerät bleibt beim Rechner, an dem es steckt, und
  der prüft weiter Token, Freigabe, Hauptschalter, Grenzwerte und Sperren.
  - Einstellungen → Netzwerk → „Verbund mit einem zweiten LabControl“: Adresse (Port 8420, wenn keiner angegeben),
    Token des Partners, optional Anzeigename (sonst sein Rechnername). Gespeichert als `partner_*` in den
    Einstellungen.
  - Neuer Reiter „Verbund“ (nur mit eingetragenem Partner, im Touch-Profil auch in der Navigation): Kopf mit
    Verbindung, Version, Hauptschalter und Sperre des Partners; je freigegebenem Partnergerät eine Kachel
    „Pi · Netzteil 1“, generisch aus der Freigabe gebaut (Werte aus `fields`, Bedienelemente aus `actions` mit den
    Wertebereichen des Besitzers, Kanalfeld für Funktionsgenerator/microHIL/Batterie-Simulator). Ergebnis jeder
    Bedienung in der Kachel (✓/✕ mit Grund), gesperrt mit Grund, solange am Partner der Hauptschalter aus ist.
  - Statuszeile/Leiste oben: Chip „⇄ Pi“ (verbunden) bzw. „✕ Pi“ (getrennt), auch in „Gerätezustand“.
  - ALLE AUS (Knopf, über MCP/Netzwerk) und die Sicherheitsabschaltung schicken zusätzlich ALLE AUS an den Partner
    (PI-27 a), in eigenem Thread vor wartenden Bedienungen. ALLE AUS, das vom Partner selbst kommt, wird nicht
    zurückgereicht (Kennung `X-LabControl-Peer`); Stop/Fehler eines Testablaufs und das Beenden der App schalten
    am Partner nichts ab.
  - Bedienungen an Partnergeräten stehen im eigenen Log („Verbund Pi Netzteil 1: PSU_VOLT (wert=5) -> ok“) und
    beim Partner als „Fernsteuerung von <IP> Verbund:<Rechner>“. `/api/v1/status` nennt zusätzlich `host`.
  - Abfrage im Sekundentakt (Status + Werte), Befehle der Reihe nach in einem Thread.
  - Noch nicht in V1: Partnergeräte in der Übersicht und in Testabläufen, Belegung und Lebenszeichen (V2).
  - **Mock-verifiziert:** neue Prüfung `tools/check_partner_link.py` (47 Punkte: Client gegen echten ShareServer mit
    Stub-Executor, Hauptfenster mit Partner, Bedienen, Wertebereich, Hauptschalter, ALLE AUS in alle Richtungen ohne
    Ping-Pong, Verbindungsverlust und Wiederkehr, falscher Token, Verbund aus); `check_touch_ui` zählt nur sichtbare
    Reiter. Handbuch de/en ergänzt. Unter Windows und Linux (WSL) grün.
  - **Über das Netz geprüft (11.11.2026, ohne echte Geräte):** Pi mit 0.45.0 vorübergehend in Simulation, PC als
    Testaufbau ohne App (ShareServer mit Stub auf Port 8421). Pi liefert Rechnername, Version, Kacheln und Werte;
    Bedienen ohne Hauptschalter am Pi abgewiesen (`remote_control_inactive`); ALLE AUS vom PC mit Verbund-Kennung am
    Pi ausgeführt, ohne Rückweg; ALLE AUS am Pi (wie per MCP) ausgeführt und an den PC geschickt. **Kam am PC nicht
    an:** Die Windows-Firewall lässt eingehende Verbindungen zum Python-Testaufbau nicht durch; der Pi meldet das als
    Fehler im Log. Für den echten Verbund braucht LabControl am PC eine Firewall-Freigabe für Port 8420 im privaten
    Netz. Pi-Einstellungen danach zurückgesetzt. Offen: Bedienen mit eingeschaltetem Hauptschalter an echten Geräten.
- **Testablauf am PC: Hinweis „Noch kein Testablauf“ statt leerer Tabelle (0.44.0, Entscheidung PI-22 a,
  11.11.2026).** Über der Tabelle stehen der Ordner der Abläufe (gemeinsamer Ordner auf dem Netzlaufwerk oder lokal)
  und die Knöpfe „Ablauf öffnen …“ und „Neuen Ablauf beginnen“ (Cursor in die erste Zeile). Der Hinweis verschwindet
  beim Laden, bei Strukturänderungen über die Werkzeugleiste und sobald der Fokus in die Tabelle geht. Das Touch-Profil
  hat weiter seine eigene Ausführen-Ansicht. Handbuch de/en ergänzt.
  - **Mock-verifiziert:** neue Prüfung `tools/check_testcase_hint.py` (Startzustand, „Neu“, Laden, Fokus, Zeile
    hinzufügen, Fokus auf den Hinweis-Knopf blendet nicht aus, Englisch).

### Geändert
- **Touch-Verbesserungen auch am PC (0.43.0, Entscheidungen PI-17 a, PI-18 a, PI-20 b, PI-21 c, 11.11.2026).**
  - PI-17: Statusleiste mit einem Chip je Gerät (Symbol + Kurzname, z. B. „✓ NT1“) statt „Name: Zustand“, am PC
    22 px hoch; voller Name im Tooltip, Klick öffnet „Gerätezustand“.
  - PI-18: Sicherheit als Chip mit Schild-Symbol (aus/aktiv/ausgelöst), Zustand im Tooltip.
  - PI-20: Scrollleisten fest 12 px breit, Griff 6 px; beim Überfahren füllt der Griff die Leiste (Eigenschaft
    `hot`, gesetzt von `theme.ScrollbarHover`, nur am PC installiert -- QSS `:hover` erreicht den Griff nicht,
    geprüft). Der Inhalt daneben springt dabei nicht. Pfeiltasten der Leisten entfallen. Touch-Profil unverändert
    (6-px-Positionsanzeige).
  - PI-21: Übersicht startet ohne gespeicherte Wahl kompakt („Kompakter Modus als Standard“), Umschalter bleibt;
    eine gespeicherte Wahl gilt weiter.
  - PI-19 zurückgezogen: meine Beschreibung des PC-Testablaufs im Board war falsch (dort gibt es keine Ablaufliste),
    neu gefragt als PI-22.
  - Handbuch (de/en): Statuszeile, Sicherheitsstatus, Standardansicht.
  - **Mock-verifiziert:** `check_touch_ui` (Chips und Schild am PC 22 px, Klick öffnet „Gerätezustand“, Standard
    kompakt) und neu `tools/check_scrollbar_hover.py` (Griff 6 → 10 px, Leiste bleibt 12 px, Touch ohne Filter).
    Am echten Bildschirm noch nicht angesehen.

### Hinzugefügt
- **Neues Logo auch in der Windows-App: Splash und Taskleisten-Symbol (0.42.0, Nutzerwunsch 11.11.2026).** Das Logo
  aus dem Pi-Bootscreen (Messbildschirm mit Sprungantwort, „Lab**Control**“, „MESSEN · STEUERN · PRÜFEN“) ersetzt das
  amberfarbene „L“ und den alten Amber-Splash.
  - Eine Quelle: `lab_gui/brand.py` beschreibt Bildmarke, Schriftzug und Farben (Slate Ops Dark) als SVG und rendert
    mit QtSvg. Daraus entstehen Fenster-/Taskleisten-Symbol zur Laufzeit (`app_icon.py`), die `.ico` der .exe
    (`tools/generate_icon.py`), der .exe-Splash 480 × 280 mit Version (`tools/generate_splash.py`, Ladetext unten
    links in Grau, `LabControl.spec` liest Position und Farbe aus `brand.py`) und das Pi-Boot-Logo
    (`tools/pi/branding/make_branding.py`).
  - Für 16 und 24 px eine vereinfachte Bildmarke (ohne Gitter, dickere Striche), sonst verschwimmt sie in Titel- und
    Taskleiste. Auf hellem und dunklem Hintergrund angesehen.
  - **Mock-verifiziert:** Symbol lädt in allen 7 Größen, .exe mit PyInstaller gebaut (QtSvg enthalten); die .exe
    selbst nicht gestartet (würde echte Geräte suchen).
- **Jede Bedienung steht im Log (0.41.0, Entscheidung PI-15 a, 10.11.2026).** Bisher protokollierte nur der
  Batterie-Simulator seine Bedienungen; „Sollwert 12 V, Ausgang EIN“ an Netzteil, Last, Funktionsgenerator oder
  microHIL ließ sich im `labdash.log` nicht nachvollziehen. Jetzt eine Zeile je Bedienung, im selben Format wie beim
  Batterie-Simulator: `<Gerät> <id>: <Aktion> (wert=…, kanal=…) per Kachel|Preset|Testablauf -> ok|FEHLER [Grund]`.
  - Kachel: alle Setter des DeviceWorkers (Sollwerte, Ausgänge, Modi, OVP/OCP, Speicherplatz, Relais, PWM,
    Strombegrenzung) laufen über `_operate`, das nach dem Treiberaufruf die Zeile schreibt.
  - Preset: die Steuerung meldet beim Laden „Preset“ an den Worker und danach wieder „Kachel“; das läuft über
    dieselbe Warteschlange wie die Befehle, die Reihenfolge stimmt also.
  - Testablauf: jede schreibende Aktion; Leseaktionen (`HIL_IN_READ`, `HIL_AIN_READ`, `BS_CELL_READ`,
    `BS_STACK_READ`) nicht. Fernsteuerung/MCP behält ihre eigene Zeile mit Aufrufer.
  - Neue Prüfung `tools/check_operation_log.py` (Kachel, Fehlerfall, Preset, Testablauf, Leseaktion, Reihenfolge
    über den Worker-Thread). **Mock-verifiziert** unter Windows und Linux (WSL); Pi siehe unten.

### Geändert
- **Boot-Logo: Unterzeile „MESSEN · STEUERN · PRÜFEN“ statt „NETZTEILE · LASTEN · MESSEN“, Bildmarke ohne
  Standfuß und Polklemmen -- nur noch der Messbildschirm (Nutzerwunsch 11.11.2026).** `make_branding.py` neu ausgeführt (`splash.png`), am Pi ins Plymouth-Theme übernommen und die
  initramfs neu gebaut.
- **Pi: Bootloader-Bild ausgeblendet (Entscheidung PI-16 a, 11.11.2026).** Mit `KIOSK_BOOTLOADER=1 kiosk_pi.sh`
  ausgeführt: Bootloader-EEPROM auf den Stand 30.10.2026 aktualisiert (vorher 11.05.2026), bisherige Einstellungen
  übernommen, dazu `DISABLE_HDMI=1`. **Hardware-verifiziert:** nach dem Neustart `rpi-eeprom-update` „up to date“,
  `DISABLE_HDMI=1` aktiv, Kiosk-Dienst und LabControl laufen. Dialoge ohne Fensterleiste vom Nutzer am Display bestätigt.

### Behoben
- **Kiosk: verbleibendes kurzes Flackern untersucht (Nutzerhinweis 11.11.2026, nur Doku).** Am Pi mit
  Kernel-DRM-Protokoll, `labwc -d` und `WAYLAND_DEBUG=1` gemessen: kein Moduswechsel (nur einer beim Kernelstart,
  1024×600 bleibt); labwc zeigt beim Start einen leeren Puffer (7,32 s), swaybg liefert das Logo bei 7,41 s --
  rund 0,1 s Schwarz. wlroots kann das vorhandene Bild nicht übernehmen, ohne Eingriff in labwc/wlroots nicht
  vermeidbar; vom Nutzer als akzeptabel eingestuft. In `tools/pi/README.md` vermerkt. Diagnose am Pi wieder entfernt.
- **Kiosk: schwarze Lücke beim Booten blieb (0.40.4, Nutzerhinweis 11.11.2026).** Der Kiosk-Dienst setzte mit
  `TTYReset`/`TTYVHangup` tty1 zurück, auf dem das Boot-Logo liegt -- tty1 fiel in den Textmodus, die leere Konsole
  übermalte das Logo knapp zwei Sekunden lang, bis labwc stand (Journal: 5,7 s bis 7,6 s). Beides entfernt;
  zusätzlich `fbcon=map:9`, damit die Textkonsole gar nicht mehr auf den Bildschirm zeichnet (Bootmeldungen dann
  nur noch per SSH/Journal; `--undo` stellt die Kommandozeile wieder her).

### Hinzugefügt
- **Kiosk ohne Bootloader-Bild und ohne schwarze Lücke, Dialoge ohne Fensterleiste; Sicherheit als Chip (0.40.3,
  Nutzerhinweise 11.11.2026).**
  - Beim Kaltstart erschien erst der Pi-Bootloader-Bildschirm, dann das Logo, kurz Schwarz, dann wieder das Logo.
    `kiosk_pi.sh` kann `DISABLE_HDMI=1` im Bootloader-EEPROM setzen -- das schreibt den Bootloader mit der neuesten
    Firmware neu, deshalb nur mit `KIOSK_BOOTLOADER=1` (Entscheidung PI-16 offen; alte Konfiguration gesichert) --, und ersetzt die
    Anmeldung über lightdm durch den Systemdienst `labcontrol-kiosk.service`: labwc direkt auf tty1, das Boot-Logo gibt
    vorher die Grafik frei, bleibt aber stehen (`plymouth deactivate`), und endet erst mit `--retain-splash`, wenn
    labwc den Logo-Hintergrund zeigt (lightdm hatte es ganz beendet). lightdm und die Text-Anmeldung auf tty1 sind
    dafür abgeschaltet, `--undo` stellt beides wieder her.
  - Dialoge ohne Fensterleiste: labwc zeichnet keine (`windowRule serverDecoration="no"` in `~/.config/labwc/rc.xml`),
    Qt auch nicht (`QT_WAYLAND_DISABLE_WINDOWDECORATION=1` in der Dienst-Ergänzung `kiosk.conf`).
  - Touch-Leiste: „Sicherheit“ als Chip mit Schild-Symbol (aus/aktiv/ausgelöst) statt Text, wie die Geräte-Chips;
    am PC unverändert. `check_touch_ui` prüft beides.
- **Kiosk: Mauszeiger ausgeblendet (0.40.2, Nutzerwunsch 11.11.2026).** `kiosk_pi.sh` legt ein unsichtbares
  Zeiger-Theme an (`~/.icons/labcontrol-invisible`, ein transparentes 1×1-Bild für alle Zeigernamen der installierten
  Themes) und setzt `XCURSOR_THEME` für labwc (`~/.config/labwc/environment`) und den Dienst (systemd-Ergänzung
  `kiosk-cursor.conf`, Qt-Fenster setzen ihren Zeiger selbst). Gilt auch über Hintergrund, Bildschirmtastatur und
  Dialogen; `--undo` nimmt es zurück. Am Pi nach Neustart geprüft (Umgebung von labwc und LabControl).
- **Kiosk: eigene Sitzung ohne Desktop und Leiste (0.40.1, 11.11.2026).** Am Pi liefen nach 0.40.0 Desktop und Leiste
  weiter: Raspberry Pi OS startet labwc mit `-m`, dann werden die Autostart-Dateien aller Konfig-Ordner
  zusammengeführt und `/etc/xdg/labwc/autostart` startet `pcmanfm-pi` und `wf-panel-pi` immer mit. `kiosk_pi.sh`
  legt jetzt die Sitzung `labcontrol-kiosk` an (wie `labwc-pi`, aber ohne `-m`) und stellt die automatische Anmeldung
  darauf um (Sicherung von `lightdm.conf`, `--undo` stellt sie wieder her). Am Pi nach Neustart geprüft.
- **Raspberry Pi: Kiosk mit LabControl-Logo (0.40.0, Nutzerwunsch 11.11.2026).** Beim Booten nur das Logo, kein
  Desktop, danach LabControl im Vollbild.
  - Neues Logo (`tools/pi/branding/make_branding.py` → `logo.svg`, `logo-mark.svg`, `splash.png`): Messbildschirm mit
    Sprungantwort (gedämpftes Überschwingen -- Messen und Regeln), darunter zwei Polklemmen; Schriftzug „Lab“ hell,
    „Control“ in Himmelblau, Farben aus Slate Ops Dark, damit Boot, Hintergrund und App ineinander übergehen.
  - `tools/pi/kiosk_pi.sh`: Plymouth-Theme `labcontrol` statt Himbeere (auch beim Herunterfahren), Kernel ohne
    Himbeeren/Cursor/Meldungen, Firmware ohne Regenbogen, labwc-Sitzung ohne Desktop und Leiste mit dem Logo als
    Hintergrund (swaybg); Bildschirmtastatur, Ein/Aus-Taste und der LabControl-Autostart bleiben. Originale werden
    gesichert, `--undo` nimmt alles zurück.

- **GUI-Review nach ui-ux-pro-max umgesetzt (0.39.0, Nutzerentscheidung 11.11.2026).** Durchsicht der Touch-Oberfläche
  am Pi (8 Befunde, Review-Artefakt mit Auswahl je Punkt). Umgesetzt wie entschieden:
  - UX-1 a: Im Touch-Profil zeigt die Leiste oben je Gerät einen Chip mit Symbol und Kurzname (✓ verbunden, ✕ getrennt,
    Ⓗ Handbedienung, z. B. „✓ NT1“) statt „Name: Zustand“ -- die Zeile war ab vier Geräten abgeschnitten und vor allem
    an der Farbe lesbar. Ein Tipp auf die Leiste öffnet „Gerätezustand“ mit vollen Namen. Am PC unverändert.
  - UX-2 a: Getrennte Geräte (Dashboard, microHIL, Oszilloskop, „Kein Gerät verbunden“) in Theme-Farben statt festem
    `#9e9e9e`: zurückgenommene Fläche, gestrichelter Rahmen, oben rechts Symbol + „getrennt“
    (`no_device_tile.OfflineBadge`, `offline_group_qss`). Im dunklen Theme war die graue Kachel das hellste Element.
  - UX-3 a: EIN/AUS-Tasten (Netzteil, Last, Funktionsgenerator, Batterie-Simulator): aktives AUS neutral (dunklere
    Fläche, kräftiger Rahmen, fett) statt rot; aktives EIN bleibt grün. Rot bleibt Gefahr (ALLE AUS, FAIL). Auch am PC.
  - UX-6 a: Einheitliche Schrift im Touch-Profil. Verlauf und Testablauf hatten 12 px statt 14 px: Qt polierte beim
    Umschalten in beliebiger Reihenfolge und fror bei Kindern die alte Schrift ein. Jetzt erst Schrift, dann
    Stylesheet, danach einmal geordnet von oben nach unten neu poliert (`MainWindow._repolish_top_down`). Start/Stop
    im Testablauf 18 px. Kacheltitel lassen sich in Qt per Stylesheet nicht getrennt vergrößern (geprüft) und bleiben
    fett in Grundschrift. Folgen der größeren Schrift abgefangen, damit das Fenster weiter auf 1024 px passt:
    Funktionsgenerator-Kanäle im Touch-Profil untereinander (974 → 494 px), Preset-Felder 116 statt 128 px,
    Hinweistexte im Testablauf umbrechend, verborgener Editor zählt im Touch-Profil nicht zur Mindestgröße.
  - UX-7 a: Testablauf ohne Abläufe: Hinweis mittig mit Symbol, Ordner und „Neu einlesen“; Schrittliste, Fortschritt und
    Status erst mit gewähltem Ablauf; Start/Stop bleiben bis dahin gesperrt.
  - UX-8 a: Scrollleisten im Touch-Profil 6 px als reine Positionsanzeige (bedient wird per Wischen).
  - Nicht geändert (Entscheidung „so lassen“): UX-4 ALLE AUS im dunklen Theme, UX-5 Häkchen-Felder.
  - **Mock-verifiziert** (`check_touch_ui` um UX-1/2/3/6/8 erweitert -- gegen den alten Stand rot außer UX-6, das nur unter
    Windows auftrat und dort per Schriftmessung belegt ist; `check_touch_run` leerer Zustand; alle 29 Prüfungen grün in
    WSL und unter Windows), am Pi per Bildschirmfoto angesehen.

- **Neues Farb-Theme „Slate Ops“ (0.38.0, Nutzerwahl 11.11.2026).** Ersetzt Modern Light / Amber Industrial in
  beiden Modi (Slate Ops Light / Slate Ops Dark): Schiefergrau mit Himmelblau als Akzent (Vorschlag ui-ux-pro-max,
  Kategorie IoT-/Ops-Dashboard). Grün ist bewusst nicht Akzent, sondern bleibt „bestanden/EIN“. Umgesetzt über das
  bestehende Token-System in `theme.py`, kein zweites Theme-System:
  - Neue Palette-Tokens `border_strong` (Feldrahmen), `on_accent` / `on_status` (Schrift auf Akzent- bzw.
    Status-Flächen), `focus` (Tastaturfokus) und `drag_outline` (Kachel ziehen); neue Form-Tokens `METRICS`
    (Radien, Abstände, Fokusbreite).
  - Fest verdrahtetes Weiß bzw. `surface` als Schrift auf farbigen Flächen ersetzt (ALLE AUS, Sicherheits-Banner,
    Start/Stop im Touch-Ablauf, EIN/AUS-Tasten, Segment-Tasten, Tastenfeld, PicoScope-Knopf); Pass/Fail- und
    Blink-Zeilen im Testablauf schreiben auf der Statusfarbe mit `on_status`. Inline-Radien kommen aus `METRICS`,
    der Ziehen-Rahmen aus `drag_outline` statt fest `#2f7dfd`.
  - Tastaturfokus sichtbar: `:focus`-Regeln für Knöpfe, Eingabefelder, Auswahllisten und Checkboxen, dazu eigene
    Fokusrahmen für Presets, ALLE AUS, PicoScope-Knopf, Digital-Ausgänge und AUS|EIN-Schalter.
  - Behoben: Hinweistexte, Trennlinien und Status-Zeilen (Log-Pfad, Netzlaufwerk-Daten, Freigabe) im Reiter
    Einstellungen sowie die CAN-Zusammenfassung im Testablauf behielten nach dem Live-Umschalten Hell/Dunkel die alte
    Farbe (Hinweis im Dark-Theme 2,4:1). Jetzt über globale Theme-Regeln (`QLabel[role="hint"]`,
    `QLabel[tone=...]` per `theme.set_tone`, `QFrame[role="separator"]`).
  - **Mock-verifiziert (offscreen, Simulation):** WCAG-Kontrast aller Text-/Flächenpaare beider Modi nachgerechnet
    (Text ≥ 4,5:1 inkl. `text_muted` auf allen Panel-Tönungen, Feldrahmen/Fokus ≥ 3:1); Fokus-Prüfung über alle
    Knöpfe/Felder aller Reiter, Desktop und Touch, hell und dunkel: 0 ohne sichtbaren Fokus; nach Live-Umschalten
    keine Widgets mit Farben des alten Modus; Screenshots Desktop 1400 x 900 und Touch 1024 x 600 / 800 x 480;
    `check_touch_ui`, `check_control_tab`, `check_touch_run`, `check_touch_keypad`, `check_dashboard_*` grün.
    Am echten Display/Pi noch nicht angesehen.
  - Unverändert fest (bewusst themeunabhängig): Export-Grafiken/Berichte (`scope_plot`, `report_chart`,
    `run_report`), Freigabe-Webseite (`share_render`), App-Symbol/Splash (Amber-Branding), Kurvenfarben
    (`timeline_tab.SERIES_COLORS`), graue „kein Gerät“-Kachel (`no_device_tile`).

### Behoben
- **Touch-Profil: kein Rahmen um den Seiteninhalt (0.39.4, 11.11.2026).** Nach dem Entfernen des Dashboard-Rahmens
  (0.39.2) lief am Pi noch die Linie des Haupt-Reiterwidgets um den ganzen Inhalt -- die Navigation links ersetzt dort
  die Reiterleiste, die Linie wirkte mit den Kacheln darin weiter wie Rahmen im Rahmen. Im Touch-Profil ohne diese
  Linie (`QTabWidget#mainTabs::pane`); Reiter in den Einstellungen behalten ihren Rahmen. **Mock-verifiziert**
  (`check_touch_ui`), am Pi per Bildschirmfoto angesehen.
- **Touch-Übersicht: microHIL-Kachel rechts abgeschnitten (0.39.3, 11.11.2026).** Mit den Pi-Schriften verteilte
  QGridLayout die Breiten überlappender Kachel-Spannen ungenau (einzelne Rasterspalten bis 32 statt 8 px), die
  microHIL-Kachel ragte über die Seite. Im mehrzeiligen Touch-Raster legen die Kacheln ihre Breite jetzt nicht mehr
  selbst fest; jede Rasterspalte trägt ihren Abstand mit (20 px, Raster ohne waagerechten Abstand -- QGridLayout lässt
  den Abstand bei Spalten ohne beginnende Kachel weg), jede Kachel bekommt genau ihre Spanne abzüglich 12 px Luft. Am
  Pi nachgemessen: alle Kacheln mindestens so breit wie ihr Inhalt, rechter Rand höchstens 856 von 866 px.
  **Mock-verifiziert**, am Pi offscreen gemessen und per Bildschirmfoto angesehen.
- **Touch-Übersicht: immer kompakt, kein Rahmen im Rahmen (0.39.2, Nutzerwunsch 11.11.2026).** Am Pi sah die
  Übersicht aus wie Rahmen im Rahmen (Dashboard-Gruppe mit eigener Fläche um die Kacheln), und der Umschalter
  Normal/Kompakt war dort überflüssig.
  - Im Touch-Profil ist die Übersicht immer kompakt, ohne Umschalter und ohne eigenen Rahmen/eigene Fläche; die
    gespeicherte Wahl gilt am PC unverändert weiter (`DashboardWidget._user_compact` / `_apply_view`).
  - Kompaktkacheln im Touch-Profil etwas größer: Werte 20 statt 16 px, Symbole 22 statt 18 px, mehr Innenabstand
    (`_DevicePanel.set_large`). Damit nichts über den Rand ragt: höchstens vier Werte je Zeile (Batterie-Simulator
    zweizeilig, 894 → 572 px), microHIL-Bereiche untereinander (980 → 354 px), hohe Kacheln spannen wie in der
    Normalansicht so viele Zeilen, wie sie brauchen. Nach dem Umschalten wird einmal verzögert neu gemessen (Qt lieferte
    kurz noch die alte Breite, die Breiten-Ratsche hielt sie fest).
  - **Mock-verifiziert** (`check_touch_ui`: kompakt ohne Umschalter, Werte 20 px, kein Rahmen, keine Kachel über dem
    Rand, Rückweg zur gespeicherten Ansicht; Dashboard-Prüfungen grün), am Pi per Bildschirmfoto angesehen.
- **Nachbesserung GUI-Review am echten Display (0.39.1, 11.11.2026).** Die Status-Chips füllten die ganze Leiste
  (jetzt natürliche Größe, 28 px hoch, linksbündig); auf schmalen Kacheln der Kompaktansicht lag „getrennt“ über dem
  Kacheltitel (jetzt nur das Symbol, wenn neben dem Titel kein Platz ist); im leeren Testablauf verteilten sich
  Überschrift und Hinweis über die ganze Höhe (jetzt oben zusammen, Start/Stop unten). `check_touch_ui` prüft die
  Chip-Größe. **Mock-verifiziert**, am Pi-Display per Bildschirmfoto angesehen.
- **Prüfungen fassten echte Geräte an (0.38.2, 11.11.2026).** Nach dem Aufspielen von 0.38.1 meldete der Dienst am Pi
  „Last getrennt: Konnte Zahl nicht aus Antwort lesen: 'CC'“ und „multiple access on port?“ -- genau während der
  Prüfläufe am Pi, ebenso bei jedem Aufspielen vorher (09:14, 09:32, 09:43). Ursache: Der Simulationsmodus fügt nur
  simulierte Geräte hinzu, echte sucht der Worker weiter. `check_touch_ui` (seit 0.32.0) baute ein `MainWindow`
  ohne Sperre und öffnete die laufende Last mit (Linux erlaubt zwei Programme am selben seriellen Port). Am PC hätte
  es freie Geräte verbunden und beim Schließen ALLE AUS bzw. die Netzteil-Freigabe (1 V / 0 A / EIN) gesendet. Die
  App selbst war nicht betroffen.
  - Neu `tools/no_hardware.py` (`block()`: keine Suche nach Last, Netzteil, microHIL, Funktionsgenerator,
    PicoScope), in `check_touch_ui` genutzt; die Prüfung stellt zusätzlich fest, dass nur simulierte Geräte
    verbunden sind.
  - Neu `tools/check_hardware_isolation.py`: Jede Prüfung, die ein `MainWindow` oder einen `DeviceWorker` baut, muss
    die Gerätesuche abschalten (mit dem alten `check_touch_ui` rot).
  - **Hardware-verifiziert:** neuer `check_touch_ui` am Pi bei laufendem Dienst mit echter Last -- keine Trennung im
    Dienst-Log (vorher je Lauf 3–4). Alle 29 Prüfungen grün in WSL und unter Windows.
- **Linux: Ein/Aus-Knopf als eigenes kleines Fenster; Linux-CI rot (0.38.1, 11.11.2026).** Nach dem Push von 0.37.3
  war der CI-Job „Linux checks“ rot (`check_touch_keypad`). In WSL nachgestellt, zwei Ursachen:
  - Die Knöpfe der Touch-Leiste (Anordnen, Vollbild, Ein/Aus) wurden ohne Elternteil angelegt.
    `set_power_available(True)` machte den Ein/Aus-Knopf dadurch zu einem eigenen 48 × 44-Fenster -- auch ohne
    Touch-Profil, überall unter Linux mit logind (WSL, Linux-PC; nicht am Pi im Touch-Profil, nicht unter Windows, nicht
    in der CI ohne logind). Das Fenster hielt außerdem die Ereignisschleife offen (`check_shutdown_signals` in WSL
    4,8 s statt < 4 s). Jetzt hängen die Knöpfe an der Leiste. `check_touch_ui` prüft, dass kein eigenes Fenster
    entsteht (mit dem alten Stand rot).
  - `check_touch_keypad` stürzte unter Linux mit PySide6 6.12 beim Interpreter-Ende ab (Exit 139, in WSL 4 von 5 Läufen,
    auch schon mit Stand 0.35.0): offene Fenster wurden erst nach der QApplication abgeräumt. Die Prüfung räumt sie jetzt
    vorher ab (5 von 5 Läufen Exit 0). Die App selbst war davon nicht betroffen.
  - **Mock-verifiziert:** alle 28 Prüfungen grün in WSL (Ubuntu, Python 3.14, PySide6 6.12) und unter Windows.
- **Touch: Bildschirmtastatur blitzte weiter auf (0.37.3, Nutzer am Pi-Display, 11.11.2026).** Der Weg aus 0.37.2
  (`WA_InputMethodEnabled` aus) wirkt nicht: Qt fragt das Fokus-Objekt per `InputMethodQuery` nach `ImEnabled`, und
  `QLineEdit` beantwortet das selbst mit Ja, solange es beschreibbar ist -- das Attribut liest Qt dabei gar nicht. Die
  Prüfung las nur das Attribut und war deshalb grün. Jetzt beantworten die Felder mit eigenem Tastenfeld die Frage im
  Touch-Profil selbst mit Nein (`touch_keypad.deny_keyboard` am inneren Textfeld und an den CAN-Nutzdaten,
  `SteppedSpinBox.inputMethodQuery` am Zahlenfeld); der Attribut-Weg ist wieder entfernt. **Mock-verifiziert:**
  `check_touch_ui` stellt jetzt genau diese Frage (Zahlenfeld, inneres Textfeld, CAN-Nutzdaten: Nein; normales Textfeld
  und ohne Touch-Profil: Ja) -- mit 0.37.2 rot, jetzt grün; alle 28 Prüfungen grün. **Am Display bestätigt**
  (Nutzer, 11.11.2026): Zahlenfeld öffnet ohne Tastatur-Aufblitzen und ohne Fensterleiste, Sollwert an die KEL102.
- **Touch: Bildschirmtastatur blitzte beim Öffnen des Zahlenfelds auf, Zahlenfeld mit Fensterleiste (0.37.2, Nutzer am
  Pi-Display, 11.11.2026).**
  - Ein echter Fingertipp gibt dem inneren Textfeld den Fokus, bevor der Tipp das Zahlenfeld öffnet; das Textfeld meldete
    dem System eine Texteingabe, und die Bildschirmtastatur erschien kurz. Im Touch-Profil melden Felder mit eigenem
    Tastenfeld (Zahlenfelder, CAN-Nutzdaten) jetzt keine Texteingabe mehr an (`WA_InputMethodEnabled`, über den
    `TouchSizer`, ohne Touch-Profil zurück); normale Textfelder behalten die Bildschirmtastatur. Nach dem Schließen
    bleibt kein Textcursor im Feld.
  - Das Zahlenfeld hat keine Fensterleiste mehr (Titel steht im Feld, „Abbruch“ schließt), dafür einen Rahmen.
  - **Mock-verifiziert** (`check_touch_ui`: Texteingabe ab- und wieder angemeldet, normales Textfeld unberührt;
    `check_touch_keypad`: ohne Fensterleiste; alle 28 Prüfungen grün). Das Aufblitzen selbst ist offscreen nicht
    nachstellbar (dort gibt ein simulierter Tipp keinen Fokus) -- Bestätigung am Display steht aus.
- **Touch: Tipp auf ein Zahlenfeld öffnete das Tastenfeld nicht (0.37.1, Nutzer am Pi-Display, 11.11.2026).** Seit 0.33.0
  wertete `SteppedSpinBox.mousePressEvent` den Tipp aus -- ein Finger auf dem WERT trifft aber das innere Textfeld des
  Zahlenfelds, dort kam nie etwas an (stattdessen Textcursor). Die Prüfung klickte direkt aufs Zahlenfeld und sah das
  nicht. Jetzt fängt ein Ereignisfilter am inneren Textfeld den Tipp ab. Betrifft alle Zahlenfelder im Touch-Profil
  (Netzteil, Last, Funktionsgenerator, microHIL, Batterie-Simulator, CAN-ID). **Mock-verifiziert** mit echtem
  Fingertipp über das Fenster (`QTest.touchEvent`): `check_touch_keypad` (freies Feld, kein Textcursor) und
  `check_touch_ui` (Netzteil-Feld in der wischbaren Steuerung); beide mit dem alten Stand rot, alle 28 Prüfungen grün.
- **CAN-Bus beim Beenden schließen (0.36.2, 11.11.2026).** Am Pi stand bei jedem Neustart des Dienstes
  „SocketcanBus was not properly shut down“ im Log: Die CAN-Knoten senden beim Beenden ihre Abschiedsframes
  (Batterie-Simulator: Ausgang sperren, Fernsteuerung abgeben -- das war schon richtig), der Bus selbst blieb aber
  offen. `DeviceWorker.stop_timers` schließt ihn jetzt, nachdem die Timer stehen. **Mock-verifiziert**
  (`check_battsim`: „Beenden schließt den CAN-Bus“, mit dem alten Stand rot), am Pi im Dienst-Log nach Neustart geprüft.
- **Batterie-Zellsollwerte am Pi leer, sporadischer Fehler beim Beenden (0.36.1, 11.11.2026).**
  - In 0.36.0 hatten die Zellsollwerte im Touch-Profil keine −/+ Tasten (`NoButtons`). Unter Qt 6.12 (am Pi, PySide6
    ist nicht festgelegt, kommt also auch an den PC) ist das Textfeld eines Zahlenfelds mit `NoButtons` und
    Stylesheet-`padding` nur 1 px breit -- der Wert war unsichtbar; unter 6.11 (PC) nicht. Im Minimalfall nachgestellt
    (jede `padding`-Angabe, auch 0). Die Zellen behalten jetzt ihre −/+ Tasten (passt am Pi: Raster 638 von 794 px);
    `check_touch_ui` prüft die Breite des Textfelds.
  - Beim Beenden warf `DashboardWidget.eventFilter` sporadisch in verschachtelten Ereignissen immer wieder (Aufruf von
    `viewport()` auf schon abgebautem Objekt, seit 0.36.0) -- jetzt Vergleich mit einer gemerkten Referenz. Am Pi
    offscreen: alter Stand 3 von 15 Läufen mit Fehler, neuer 0 von 15.
  - Ausgeschaltete Zellen: Zusatz „(aus)“ entfällt im Touch-Profil weiter (grau).

### Hinzugefügt
- **Touch-Profil, Schritt 6: Dialoge passen auf 1024 × 600 (0.37.0, Pi-Plan Phase 4, 11.11.2026).** Am Pi gemessen:
  Benutzerhandbuch 820 × 720, Kurve der letzten Erfassung 1000 × 560 + Rand, „Signal“ im Verlauf als Menü mit 31+
  Einträgen (rund 1360 px bei 44 px je Zeile, nicht wischbar); Datei-Dialog 654 × 433 mit 19-px-Zeilen.
  - `touch_ui.fit_to_screen`: Im Touch-Profil wird jeder Dialog beim Anzeigen auf den Bildschirm begrenzt (Höhe abzüglich
    Titelleiste); Datei-Dialoge (am Pi der Qt-eigene) bekommen den ganzen Bildschirm und fingergroße Zeilen.
  - Verlauf: „Signal“ öffnet im Touch-Profil eine Liste zum Wischen, nach Gerät gegliedert; ein Tipp wählt.
  - Kurve der letzten Erfassung: im Touch-Profil 960 × 440 mit Knopf „Schließen“ (im Vollbild gibt es keine
    Fensterleiste).
  - Zahlenfelder in Dialogen (Y-Achse) bekommen wie in den Kacheln große −/+ Tasten.
  - Auch am PC: Qt-eigene Texte waren nie übersetzt (Standardknöpfe „Cancel“, „Close“ in Qt-Dialogen, am Pi der ganze
    Datei-Dialog). `Translator` lädt jetzt `qtbase_<sprache>` passend zur App-Sprache, auch beim Umschalten.
  - **Mock-verifiziert** (`check_touch_ui.py`: Handbuch, Datei-Dialog und Signal-Liste passen, Liste wischbar, Tipp wählt,
    Y-Achse mit −/+, Qt-Texte deutsch und beim Sprachwechsel englisch; alle 28 Prüfungen grün), am Pi offscreen per
    Bildschirmfoto angesehen. Nicht geprüft: Bildschirmtastatur beim Umbenennen (braucht den Finger am Display).
- **Touch-Profil, Schritt 5: Übersicht mehrzeilig, Batterie-Simulator 2 × 7, Zeitfenster-Tasten (0.36.0, Pi-Plan
  Phase 4, 11.11.2026).**
  - Übersicht: Im Touch-Profil packt das Dashboard die Kacheln nach der verfügbaren Breite (Spaltenzahl aus der Breite,
    beliebig viele Zeilen nach unten, `DashboardWidget.set_multi_row`) statt in zwei Zeilen mit waagerechtem Scrollen
    -- die HIL-Kachel war am 1024-px-Display rechts angeschnitten. Die Spalten teilen sich die volle Breite; die
    Zellhöhe richtet sich nach den einfachen Kacheln, HIL und Batterie-Simulator spannen so viele Zeilen, wie sie
    brauchen (vorher 238 px je Kachel wegen der halben HIL-Höhe, jetzt 157 px). Rahmentitel „Dashboard“ entfällt (die
    Navigation nennt die Seite), der Ansicht-Umschalter steht als 44-px-Knopf unter den Kacheln. Ziehen im Modus
    „Anordnen“ nutzt dasselbe Packen. Am PC unverändert.
  - Batterie-Simulator (Steuerung): Zellen im Touch-Profil als 2 × 7-Raster (1–7 | 8–14) ohne eigenen Scrollbereich
    (14 Zeilen zu 44 px passten nicht, und der innere Scrollbereich fing das Wischen ab). Ein Tipp auf den
    Zellsollwert öffnet das Zahlenfeld, „Setzen“ sendet den Sollwert; ausgeschaltete Zellen grau statt „(aus)“,
    „(Fehler)“ statt „(Sollwertfehler)“. (In 0.36.0 ohne −/+, siehe 0.36.1.)
  - Verlauf: Zeitfenster im Touch-Profil als Tastenleiste 30 s … 30 min statt Auswahlliste (ein Tipp statt zwei).
  - Nebenbei behoben (auch am PC): die Spaltenüberschrift „Sollwert“ der Batterie-Zellen stand über der ✓-Spalte
    statt über dem Feld.
  - **Mock-verifiziert** (`check_touch_ui.py`: kein Abschneiden, keine Überlappung, mehrzeilig, HIL ganz sichtbar,
    2 × 7 mit Rückweg in eine Spalte, Zeitfenster-Tasten mit Rückweg; alle 28 Prüfungen grün unter Windows,
    `check_touch_ui` auch am Pi), am Pi offscreen per Bildschirmfoto angesehen (1024 × 600, Fenster-Mindestbreite 955).
    Mit dem Finger am Display noch nicht ausprobiert.
- **Touch-Profil, Schritt 4: Wischen, Modus „Anordnen“, Beschriftungen statt Tooltips (0.35.0, Pi-Plan Phase 4, 10.11.2026).**
  - Wischen (kinetisches Scrollen) in allen Scroll-Flächen, Listen und Tabellen im Touch-Profil -- über den
    `TouchSizer`, also auch in später erscheinenden Kacheln; ohne Touch-Profil wieder aus. Ein normaler Tipp auf einen
    Knopf in einer wischbaren Fläche kommt weiter an (geprüft).
  - Kacheln in Übersicht und Steuerung verschiebt man im Touch-Profil nur noch im Modus **Anordnen** (Knopf in der Leiste
    oben, wird zu „Fertig“): sonst ist Ziehen über den Kacheltitel Wischen. Am PC unverändert.
  - Symbol-Knöpfe, die sich bisher nur per Tooltip erklärten (gibt es am Touch nicht), tragen im Touch-Profil einen
    kurzen Text (`touch_ui.touch_label`): Verlauf „Pause/Weiter“, „Leeren“, „Diagramm“, „Signal“, „Y-Achse“,
    „Entfernen“, „Aufnahme“, „Verwerfen“; CAN „Senden“, „Je ID“, „Leeren“. Der Text folgt Zustand und Sprache.
  - **Mock-verifiziert** (`check_touch_ui.py`: Wischen an/aus, Anordnen mit Rückweg, Beschriftungen mit Zustand und
    Rückweg, Klick in wischbarer Fläche; alle 28 Prüfungen grün), am Pi angesehen. Das Wischgefühl mit dem Finger
    steht aus (offscreen nicht prüfbar).
- **Touch-Profil, Schritt 3: Testabläufe am Pi nur ausführen (0.34.0, Pi-Plan Phase 4, PI-7 a, 10.11.2026).**
  - Neu `lab_gui/touch_run_view.py`: Im Touch-Profil zeigt der Reiter „Testablauf“ statt des Editors (7 Spalten,
    viele Dialoge) eine Ausführen-Ansicht. Links die gespeicherten Abläufe aus dem gemeinsamen Ordner (Netzlaufwerk
    `testcases/`, sonst lokal; mit Knopf zum Neueinlesen, leer mit Hinweis), rechts Name, Schritte als lesbare Zeilen
    („Netzteil (automatisch) – Spannung setzen (12) · 1 s“, „Schleife (3×)“), Fortschritt „4 / 7“, der aktuelle Schritt
    markiert und mitgescrollt, Status groß (Fehler rot, bestanden grün), Start und Stop als große Knöpfe.
  - Antippen lädt den Ablauf über denselben Weg wie „Laden…“ im Editor (`TestcaseTab._load_path`, inkl. Geräte-Zuordnung
    über den Namen); gestartet wird über `run_requested` wie mit dem Start-Knopf, Stop quittiert auch einen
    Schrittfehler. Während eines Laufs sind Liste und Start gesperrt. Ohne Touch-Profil bleibt der Editor wie bisher.
  - **Mock-verifiziert** (`tools/check_touch_run.py`: Umschalten, Liste, Laden, Start, Fortschritt, Fehler mit
    Quittung, Rückweg; alle 28 Prüfungen grün), am Pi offscreen hell und dunkel mit einem simulierten Lauf angesehen.
    Nicht enthalten: Bericht öffnen (am Pi gibt es keinen Browser).
- **Touch-Profil: Durchsicht auf Stimmigkeit (0.33.1, Nutzerhinweis „Elemente nicht gleich hoch“, 10.11.2026).**
  Gemessen am Pi (1024 × 600, Pi-Schriften): Knöpfe waren 40/42/60 px hoch, Eingabefelder 32–40, Zahlenfelder 40–47;
  Beschriftungen standen oben statt mittig neben den Feldern; das Fenster verlangte mindestens 1054 × 715 px, also mehr
  als der Bildschirm (im Vollbild wurde der Inhalt unter seine Mindestgröße gedrückt).
  - Neu `TouchSizer` (`touch_ui.py`): Im Touch-Profil bekommen alle Knöpfe, Eingabefelder, Auswahllisten und
    Zahlenfelder einheitlich 44 px Höhe, reine Symbol-Knöpfe 44 × 44, Formular-Beschriftungen dieselbe Mindesthöhe
    (stehen mittig). Ausgenommen: Tabellenzellen, Dashboard (reine Anzeige), Tastenfeld, Navigation, Leiste, Presets.
    Angewendet beim Anzeigen jedes Widgets (einen Durchlauf später, wenn es an seinem Platz hängt), beim Ausschalten
    wird alles zurückgesetzt. Rechenlast am Pi im Leerlauf unverändert (0 %).
  - Übersicht im Touch-Profil scrollbar (volle Kachelhöhe trieb das Fenster auf 715 px).
  - Steuerung im Touch-Profil: Kacheln in natürlicher Höhe statt gleich hoher Rasterzellen (große Leerflächen in Last,
    Oszilloskop, Funktionsgenerator), Zellbreite nach Mindestbreite -- dadurch zwei Spalten auf 1024 px; breite Kacheln
    verlangen nicht mehr Spalten, als da sind.
  - Presets im Touch-Profil: statt zweier 24 × 22-px-Eck-Knöpfe ein „⋯“-Knopf in voller Höhe mit Menü
    Speichern/Umbenennen; Hinweistext ausgeblendet, damit die Reihe auf 1024 px passt.
  - Allgemein: Netzteil-Warnung OVP/OCP belegt ohne Text keine Leerzeile mehr; ✓ der Last wie alle anderen (dünn).
    Abdock-Knopf des Dashboards im Touch-Profil ausgeblendet.
  - Ergebnis: Fenster mindestens 1014 × 492 px. **Mock-verifiziert** (`check_touch_ui.py` um Größen, Presets,
    Dashboard und Rückweg erweitert; alle 27 Prüfungen grün), am Pi hell und dunkel angesehen.
  - Bekannt, für die nächsten Schritte: Dashboard scrollt weiter waagerecht (HIL-Kachel angeschnitten, Schritt 4.5);
    Testablauf-Editor unverändert (Schritt 4.3); Kompakt-Knopf des Dashboards noch klein.
- **Touch-Profil, Schritt 2: Zahlen- und Hex-Tastenfeld, große −/+ Tasten (0.33.0, Pi-Plan Phase 4, PI-6 a, 10.11.2026).**
  - Neu `lab_gui/touch_keypad.py`: Im Touch-Profil öffnet ein Tipp auf den Wert eines Zahlenfelds (nicht auf −/+) ein
    Tastenfeld statt Textcursor und Bildschirmtastatur. Kopfzeile mit Bezeichnung (aus dem Formular), Bereich und Einheit;
    erster Tastendruck ersetzt den alten Wert, Nachkommastellen wie im Feld, ± nur bei negativem Bereich. Außerhalb des
    Bereichs ist „Setzen“ gesperrt und der Bereich rot. „Setzen“ übernimmt den Wert und löst den ✓-Knopf derselben Zeile
    aus (`control_tab._row` merkt ihn sich; ein Häkchen wie „Extended“ zählt nicht), „Abbruch“ ändert nichts.
  - CAN-ID (Anzeige zur Basis 16) mit Hex-Tasten A–F, CAN-Nutzdaten („01 A2 FF“) mit Hex-Tastenfeld und Leertaste,
    höchstens 8 Bytes.
  - Zahlenfelder in den Kacheln: „−“ links und „+“ rechts vom Wert in voller Feldhöhe statt kleiner Pfeile übereinander,
    Felder mindestens 160 px breit. Halten zählt weiter wie bisher schneller. Die Tabellenzellen im Testablauf-Editor
    bleiben unverändert (der Editor wird am Pi mit Schritt 3 zur Ausführen-Ansicht).
  - Bekannt: Mit eingeschalteten individuellen Panel-Farben überschreibt deren Feld-Stil die −/+-Darstellung (am Pi aus).
  - **Mock-verifiziert** (`tools/check_touch_keypad.py`: Eingabe, Bereich, Hex, Tipp öffnet nur im Touch-Profil, Setzen
    sendet über den ✓-Knopf, Abbruch, CAN-ID neben „Extended“, Nutzdaten) unter Windows, alle 27 Prüfungen grün;
    Darstellung am Pi offscreen mit Pi-Schriften angesehen. Fingerbedienung steht aus.
- **Raspberry Pi: Kiosk-Vollbild und Knopf zum Ausschalten (0.32.1, Nutzerwunsch 10.11.2026).**
  - Der Dienst startet LabControl im Vollbild (`LABCONTROL_WINDOW=fullscreen` in `tools/pi/labcontrol.service`):
    ohne Fensterrahmen und Taskleiste. Der Vollbild-Knopf in der Touch-Leiste verlässt es und schaltet es wieder ein;
    sein Symbol folgt dem tatsächlichen Fensterzustand.
  - Neuer Ein/Aus-Knopf in der Touch-Leiste (nur unter Linux, wenn logind das Ausschalten ohne Passwort erlaubt):
    Rückfrage „Herunterfahren / Neu starten / Abbrechen“ (Abbrechen ist vorgewählt), dann über logind (`system_power.py`).
    Der Weg ist derselbe wie aus dem Desktop-Menü: LabControl gibt vorher die Netzteile frei (0.30.2).
  - **Mock-verifiziert** (`check_touch_ui.py`: Vollbild an/aus mit Symbol, Knopf nur mit logind, alle drei Antworten der
    Rückfrage; `check_pi_setup.py` erwartet Vollbild) unter Windows; am Pi siehe unten.
- **Touch-Profil, Schritt 1: Gerüst für kleine Touch-Displays (0.32.0, Pi-Plan Phase 4, PI-5 a, 10.11.2026).**
  Neue Einstellung „Touch-Bedienung“ (Allgemein), neues Modul `lab_gui/touch_ui.py`. Gleiche Widgets wie am PC, nur
  anders angeordnet und größer:
  - Reiter als große Schaltflächen links (Symbol und Text), die Reiterleiste oben entfällt.
  - Die Übersicht (Dashboard) ist ein eigener Reiter statt eines festen Streifens über allen Reitern; Abdocken gibt es
    im Touch-Profil nicht.
  - Oben eine Leiste mit Gerätezustand (wischbar), Fernsteuerungs-Hinweis, Vollbild-Knopf und ALLE AUS (mindestens
    96 × 44 px) statt der Statusleiste, die mit vielen Geräten breiter als 1024 px wurde.
  - Schrift um 20 % größer, Knöpfe und Eingabefelder mindestens etwa 40 px hoch, breitere Spin-Pfeile, große Häkchen
    und Scrollbalken (zusätzliche Stylesheet-Regeln über dem Theme).
  - Solange nie gewählt, schaltet LabControl das Profil auf Bildschirmen bis 1024 × 600 von selbst ein (nicht ohne
    echte Anzeige, also nicht in Tests/CI). Aus- und Einschalten geht ohne Neustart.
  - Noch nicht enthalten (nächste Schritte): Zahlenfeld für Sollwerte (PI-6), Testabläufe am Pi nur ausführen (PI-7),
    Wischen in Listen, Beschriftungen statt Tooltips, Kachel-Raster für Übersicht und Batterie-Simulator.
  - **Mock-verifiziert** (`tools/check_touch_ui.py`: Vorschlag nach Bildschirmgröße, Ein/Aus mit Rückweg, Leiste oben,
    Navigation, Abdocksperre, Neustart mit gespeicherter Einstellung) unter Windows; alle 26 Prüfungen grün.
    **Am Pi angesehen** (Display 1024 × 600, Bildschirmfotos aller Reiter); die Bedienung per Finger steht aus.
- **Raspberry Pi: Abziehen serieller Geräte wird erkannt, CAN per PCAN-USB (0.31.1, 10.11.2026).**
  Beim Umstecken am Pi (Netzteil ab, PCAN-USB an) gefunden: Unter Linux meldet pyserial einen abgezogenen USB-Adapter beim
  Leeren des Eingangspuffers als `termios.error`, das ist kein `OSError`. Die Treiber fingen nur `SerialException`/`OSError`.
  Folge: Das Netzteil galt weiter als verbunden, **jeder Abfrage-Zyklus brach ab** (617-mal in 2,5 min, nur im
  Systemprotokoll, nicht in `labdash.log`), und alle danach abgefragten Geräte -- CAN und Batterie-Simulator -- wären
  stehen geblieben. Beim Beenden scheiterte die Netzteil-Freigabe mit einem Traceback.
  - Netzteil, Last, Funktionsgenerator und microHIL: `termios.error` zählt jetzt als Verbindungsfehler
    (`SERIAL_ERRORS` je Treiber; unter Windows unverändert).
  - DeviceWorker: Ein unerwarteter Fehler an Netzteil oder Last trennt nur dieses Gerät und steht mit Traceback im Log;
    der Zyklus fragt die übrigen Geräte trotzdem ab.
  - CAN am Pi: PCAN-USB (SocketCAN, `can0`) mit dem Batterie-Simulator in Betrieb. `setup_pi.sh` legt eine udev-Regel an,
    die jeden USB-CAN-Adapter beim Einstecken mit 500 kbit/s hochfährt (LabControl setzt die Bitrate unter Linux nicht
    selbst, dafür braucht es root).
  - **Mock-verifiziert** (`tools/check_serial_unplug.py`: alle vier Treiber mit SerialException, OSError und unter Linux
    termios.error; Worker trennt nur das kaputte Gerät, CAN läuft weiter) unter Windows und am Pi. **Am Gerät:** Batterie-
    Simulator (BattSimFW 0.5.7) am Pi über PCAN-USB verbunden, Status, Stapelspannung und 48-V-Versorgung in der Kachel,
    nichts geschaltet; nach einem Neustart des Pi kommt `can0` über die udev-Regel mit 500 kbit/s hoch und LabControl
    findet den Batterie-Simulator von selbst wieder. Gegenprobe am Pi: der alte HCS-Treiber (0.31.0) lässt `termios.error`
    durch. Das Abziehen selbst ist mit dem Netzteil noch einmal am Gerät nachzuprüfen.
  - **Nachtrag 11.11.2026, hardware-verifiziert mit der Last** (KEL102 am Pi, `ttyACM0`, ID `load:48DC385B3435` aus der
    Seriennummer, Stand 0.37.0): USB abgezogen -> sofort „getrennt“ (Lesefehler, nur dieses Gerät), wieder angesteckt ->
    nach etwa 1 s erneut verbunden, CAN und Batterie-Simulator liefen dabei weiter. Sollwert per Zahlenfeld vom Nutzer am
    Display gesetzt; Eingang nicht eingeschaltet.
- **Alle Betriebsdaten aufs Netzlaufwerk (0.31.0, Entscheidungen PI-12 b und PI-13 a, 10.11.2026).**
  Nutzerwunsch: Alles, was LabControl im Betrieb erzeugt, soll aufs Netzlaufwerk, damit man es später auswerten kann. Das
  Feld „Log-Ordner (Netzlaufwerk)“ aus 0.29.0 heißt jetzt **„Netzlaufwerk (Log und Daten)“** (Einstellung `network_dir`,
  Umgebungsvariable `LABCONTROL_NETWORK_DIR` statt `LABCONTROL_LOG_DIR`; 0.29.0 war nie veröffentlicht).

  | Ort auf dem Netzlaufwerk | Inhalt |
  |---|---|
  | `<rechner>/labdash.log`, `share_access.log` | Log und Zugriffsprotokoll (bisher `labdash-<rechner>.log` direkt im Ordner) |
  | `<rechner>/captures/`, `reports/`, `recordings/` | Oszilloskop-Erfassungen, Ablauf-Berichte, Verlaufs-Aufzeichnungen |
  | `testcases/`, `blocks/` | Testabläufe und Bausteine, gemeinsam für Pi und PC |

  - Neu `lab_gui/data_store.py`: Erfassungen und Berichte entstehen weiter zuerst lokal. Ein eigener Thread schiebt fertige
    Dateien (älter als 30 s) jede Minute aufs Netzlaufwerk und löscht sie danach lokal -- ein hängendes Netzlaufwerk hält
    Oberfläche und Geräte nie auf. Kopiert wird über eine `.part`-Datei mit Größenvergleich; gleichnamige Dateien bekommen
    „-1“. Auch ältere lokale Dateien aus der Zeit vor der Einstellung werden verschoben.
  - Nicht erreichbar (PI-13 a): Dateien bleiben lokal und werden nachgeschoben. Lokal bleiben höchstens 200 MB, darüber
    werden die ältesten noch nicht verschobenen Dateien gelöscht (steht im Log). Die Grenze gilt nur mit eingestelltem
    Netzlaufwerk oder wenn der Datenordner auf einer SD-Karte liegt; am PC ohne Netzlaufwerk ändert sich nichts.
  - Speichern-Dialoge (PDF-Bericht, CSV/MF4-Aufzeichnung) und die Ordner für Testabläufe/Bausteine zeigen aufs
    Netzlaufwerk, wenn es bei der letzten Prüfung erreichbar war, sonst lokal (PI-12 b).
  - Der CSV-Pfad einer Erfassung (Netzwerk-Freigabe/MCP `csv_path`) zieht nach dem Verschieben mit.
  - Einstellungen: unter dem Feld eine zweite Zeile, wohin die Daten gehen und wie viele Dateien lokal warten.
  - **Mock-verifiziert** (`tools/check_data_store.py`: Verschieben, frische und `.part`-Dateien, Namensgleichheit,
    nicht erreichbar mit Grenze und Nachschieben, Kopierfehler, Thread, CSV-Pfad, Anzeige; `check_app_logging.py` an die
    neuen Pfade angepasst); alle 24 Prüfungen unter Windows und am Pi grün. **Am Pi ausprobiert** (Dienst, Simulation,
    `/dev/shm` als Ersatz-Netzlaufwerk): eine 5 min alte Erfassung lag nach dem Start in `raspberrypi/captures/`, lokal
    gelöscht, Log in `raspberrypi/labdash.log`; Einstellung danach wieder zurückgenommen. **Nicht geprüft:** echtes
    SMB/NFS-Netzlaufwerk (steht noch nicht fest).
- **Raspberry Pi: Netzteile auch beim Neustart aus dem Desktop freigeben (0.30.2, 10.11.2026).**
  Beim ersten Neustart des Pi mit laufendem Dienst fehlte im Log das Beenden. Nachgestellt mit einem eigenen kopflosen labwc:
  Endet der Wayland-Compositor vor LabControl, beendet Qt den Prozess sofort („The Wayland connection broke“, Exit-Code 255),
  ohne `closeEvent` -- die Netzteile wurden **nicht** freigegeben, im Log stand nichts. `QT_WAYLAND_RECONNECT=1` hilft nicht
  (Absturz, Code 139).
  - Neu `lab_gui/shutdown_inhibit.py`: Unter Linux hält LabControl eine Verzögerungs-Sperre von systemd-logind für
    „shutdown“. Vor dem Herunterfahren meldet logind `PrepareForShutdown`, LabControl schließt auf demselben Weg wie beim
    Schließen des Fensters (Freigabe der Netzteile), solange der Desktop noch läuft. Danach fährt logind fort.
    Ohne logind (Windows, WSL ohne systemd) passiert nichts; SIGTERM bleibt als zweiter Weg.
  - Signal und logind schließen zusammen nur einmal (`shutdown_signals.once`).
  - `setup_pi.sh` gibt logind bis zu 15 s dafür (`InhibitDelayMaxSec`, Standard 5 s).
  - Bleibt offen: Abmelden vom Desktop ohne Herunterfahren beendet LabControl weiterhin ohne Freigabe (am Pi mit
    automatischer Anmeldung kein üblicher Weg).
  - **Mock-verifiziert** (`tools/check_shutdown_inhibit.py`: Ablauf mit nachgebildetem logind, Abbruch, nur einmal schließen,
    Windows; am Pi zusätzlich die echte Sperre in `systemd-inhibit --list`). **Am Pi ausprobiert** (Simulation, ohne Geräte):
    Neustart per `systemctl reboot` -- Log „System wird heruntergefahren“, Netzteil freigegeben, Ende mit Code 0, nach dem
    Neustart startet der Dienst von selbst und hält die Sperre wieder. **Hardware-verifiziert am Pi** (10.11.2026, HCS-34xx
    16 V/30 A `psu:0001` am 12-V-Eval-Board, Nutzer am Touch-Display): Neustart über das Desktop-Menü gibt das Netzteil vor
    dem Desktop-Ende frei (Log und Gerät: 1 V, Ausgang EIN), danach startet LabControl von selbst und verbindet das Netzteil
    wieder. Ebenso am Gerät bestätigt: Werte in der Kachel wie am Gerät, Sollwert 12 V, Ausgang EIN/AUS, Handbedienung
    ein/aus, „Nicht verbundene Geräte löschen“ per Touch.
- **Raspberry Pi: Einrichtung, Autostart als Dienst, Update vom PC (0.30.0, Pi-Plan Phase 2, 10.11.2026).**
  Neuer Ordner `tools/pi` (Überblick in `tools/pi/README.md`):
  - `setup_pi.sh` richtet den Pi ein: Python-Umgebung nur mit den Qt-Basismodulen (`PySide6-Essentials`, spart gut 300 MB),
    Benutzerdienst und Autostart, Auslagerung nur im Arbeitsspeicher (zram, keine Datei auf der SD-Karte),
    Gerätegruppen `dialout`/`plugdev`. Das Systemprotokoll hält Raspberry Pi OS schon nur im Arbeitsspeicher; das Skript
    prüft das nur (0.30.1: die zunächst eingebaute 50-MB-Grenze für ein Protokoll auf der Karte war damit überflüssig).
  - `labcontrol.service`: LabControl startet mit dem Desktop. Beim Herunterfahren oder `systemctl --user stop` kommt SIGTERM
    und LabControl gibt wie beim Schließen des Fensters die Netzteile frei (bis 20 s). Nach einem Absturz startet der Dienst
    nach 5 s neu (höchstens 5-mal in 10 min); Schließen des Fensters beendet ihn ohne Neustart.
  - `deploy_pi.ps1` (am PC) schiebt den lokalen Stand per SSH direkt auf den Pi (nicht über GitHub) und ruft dort
    `update_pi.sh` auf: Stand holen, Pakete nur bei geänderter `requirements.txt`, Dienst neu starten.
  - `slim_sd.sh` hält fest, was auf der 8-GB-Karte entfernt wurde (PI-14 Stufe 2: Browser, Compiler, fremde Firmware,
    Sprachdateien und Doku, 3,1 GB statt 180 MB frei).
  - In der App: Umgebungsvariable `LABCONTROL_WINDOW=maximized|fullscreen` für den Fensterzustand beim Start (ohne Variable
    wie bisher) und die feste Wayland-App-ID `labcontrol`. Der Dienst startet heute maximiert; Vollbild kommt mit dem
    Touch-Profil, damit man es in der App wieder verlassen kann.
  - **Mock-verifiziert** (`tools/check_pi_setup.py`: Fensterzustände, Dienst passt zu `setup_pi.sh`, Neustart-Regeln,
    Autostart, Skript-Syntax) unter Windows und am Pi. **Am Pi ausprobiert** (Raspberry Pi 5, 2 GB, Pi OS 13, Simulation, ohne
    Geräte): Dienst startet maximiert (245 MB, etwa 7 % eines Kerns), nach SIGKILL nach 5 s neu gestartet, `systemctl --user stop`
    gibt das simulierte Netzteil frei und endet in 0,4 s mit Code 0. **Nicht ausprobiert:** echtes Herunterfahren mit
    angeschlossenem Netzteil (Phase 3) und der Start nach einem Neustart des Pi.
- **CAN-Kachel (Control-Reiter): Delta-Ansicht, eine Zeile je ID (0.24.0, Nutzerwunsch).**
  Über der Tabelle der CAN-Kachel schaltet der Haken „Delta-Ansicht (eine Zeile je ID)“ vom Verlauf (neueste Frames oben, wie
  bisher, Standard) auf eine Tabelle mit **einer Zeile je ID**: **ID**, **Δt** (Zeit seit dem vorigen Frame derselben ID, unter
  1 s in ms, sonst in s; beim ersten Frame „–“), **Daten** (aktueller Payload) und **Signale (DBC)** (bei hinterlegter DBC-Datei
  die Decodierung des aktuellen Frames). Die Zeilen sind nach ID sortiert und springen nicht; Standard- und Extended-ID mit
  gleichem Zahlenwert sind getrennte Zeilen. Δt kommt aus den Zeitstempeln der Frames (Bus bzw. Treiber), nicht aus der
  Ankunftszeit in der App; springt der Zeitstempel zurück, steht „–“ statt eines negativen Werts. Beide Ansichten werden
  laufend gefüllt, das Umschalten zeigt also sofort den aktuellen Stand.
  - Zusätzlich ein Knopf „Anzeige leeren“ neben dem Haken (leert Verlauf und Delta-Ansicht), damit nicht mehr gesendete IDs
    nicht bis zum App-Neustart stehen bleiben.
  - Nur die Anzeige im Control-Reiter; Netzwerk-Freigabe, MCP und Dashboard unverändert. Englische Texte ergänzt.
  - **Mock-verifiziert** (`tools/check_can_delta.py`, 24 Prüfungen: Umschalter, Sortierung, Δt, Payload, Standard/Extended,
    Zeitstempelsprung, DBC-Signale, Leeren, 5000 Frames auf 20 IDs; Screenshot offscreen angesehen). **Nicht am Gerät
    angesehen:** Die Darstellung mit echtem Busverkehr (Vector, BattSimFW) steht aus.
- **Batterie-Simulator: Treiber und Anzeige für die neue Firmware BattSimFW (0.23.0, Board `labcontrol-battsim-v2` a, 30.10.2026).**
  Der Treiber liest jetzt `BattSimV2.dbc` (Kopie aus BattSimFW, `projects/battsim_master/BattSimV2.dbc`; `BattSimV1.dbc` entfällt,
  V2 enthält den Inhalt von V1 unverändert) und wertet die Statusbotschaft **0x121** aus, die nur die neue Firmware sendet.
  - **FAIL-Grund 1..6** (`fail_reason`, Klartext in `fail_reason_name`): Timeout 0x130, Alive-Fehler 0x130, Überlast 48 V,
    Watchdog-/Safety-Reset, **Strommessung ungültig** (5, Stufe C, Review C-1) und **Überspannung Zelle** (6, Review C-2). Der Grund steht in
    der Zeile „Zustand“ der Control-Kachel, als Kachelfeld „FAIL-Grund“ im Dashboard und in der Netzwerk-Freigabe/MCP (`fail_reason`).
  - **Kanalstatus 0..7** je Zelle (`CellState.status`, `status_name`; Netzwerk/MCP `cellN_status`), neu **4 „Sollwert unter Pegelboden“**:
    Ohne Last kommt die Endstufe nicht unter etwa 0,70 V (am Gerät am 30.10.2026 gemessen, BattSimFW Sicherheitsdoku Abschnitt 6.4/7). Ein
    freigegebener Kanal mit Sollwert zwischen 0 und 0,7 V meldet Status 4, ist weiter freigegeben und liegt bei seinem Boden; die Kachel zeigt
    „(Sollwert unter Pegelboden)“. Das ist kein FAIL.
  - **Regler** (`controller_on`, Kachelfeld „Regler“, Netzwerk/MCP `controller`), **Versorgungsstrom** (`supply_current`, 48 V), Überlast, LIMIT und
    **Firmware-Version** (`fw_version`, z. B. 0.3.1) aus 0x121. Bei der alten Firmware bleiben diese Felder `None`/leer, nichts ändert sich.
  - **Nachbildung** (`SimulatedBattSim(firmware="v2")`, im Simulationsmodus der App): Kanalstatus 2/1/4, 0x121, FAIL-Gründe 1 (Timeout, nach 300 ms),
    3 (Überlast) und für Tests 5/6 über `inject_fail()`. Die Prüfungen der Firmware selbst (200 ms ungültige Strommessung, 0,2 V Überspannung) laufen im
    SIL-Test von BattSimFW, nicht hier.
  - **Mock-verifiziert** (`tools/check_battsim.py`: neue Prüfungen für 0x121, Kanalstatus 4, FAIL-Gründe 1, 3, 5, 6 mit Rückweg, Version, Gegenprobe alte
    Firmware, DeviceWorker-Zustand und Live-Anzeige; `check_control_tab`, `check_network_share`, `check_dashboard_detach` grün; Kachel und
    Control-Zeile offscreen gerendert).
  - **Hardware-verifiziert am 30.10.2026 gegen BattSimFW 0.3.3** (Master V1 am CANcaseXL Kanal 2, kein Prüfling, keine Last; Details beim Eintrag 0.23.1).
    Nicht hardware-verifiziert bleibt nur die Pegelboden-Messung mit dem Prüfling (BCU-Board).
  - Zusätzlich: Wert 4 und die Grenze 0..7 der Statusfelder in der DBC kommen aus BattSimFW (Review E-2).

### Geändert
- **Log bevorzugt auf ein Netzlaufwerk, weniger Schreibvorgänge (0.29.0, Nutzer, 10.11.2026).**
  Vor dem ersten Lauf auf dem Raspberry Pi geprüft, was LabControl auf die SD-Karte schreibt. Nutzerwunsch: das Log soll
  künftig vorrangig auf ein Netzlaufwerk schreiben.
  - **Bestandsaufnahme (Windows-Log 30.10.–10.11.2026):** etwa 2 700 Log-Zeilen bzw. 300 KB pro Tag, davon rund 80 % eine
    einzige Zeile alle 33 s („CH340-Port COM18 ist kein Funktionsgenerator“, die Board-Konsole) und weitere 474×
    „Funktionsgenerator-Port … konnte nicht geöffnet werden“. Sonst schreibt LabControl nur bei Bedienung: `settings.json`,
    `device_labels.json`, `timeline_layout.json`, `presets.json` je Änderung (wenige KB), Exporte (Aufnahmen, Berichte) auf
    Knopfdruck, je Oszilloskop-Erfassung eine CSV (~100 KB, werden nie gelöscht: 43 Dateien / 4,6 MB in sechs Wochen).
    Zusammen deutlich unter 1 MB pro Tag, für eine SD-Karte unkritisch. Die vielen kleinen Einzelschreibvorgänge des Logs
    sind der einzige Dauerposten.
  - **Wiederholte Meldungen gedrosselt:** „kein Funktionsgenerator“, „Port … konnte nicht geöffnet werden“ (Last,
    Netzteil, Funktionsgenerator, microHIL) und „microHIL-Port nicht eindeutig“ stehen höchstens alle 10 min je Port im
    Log statt bei jedem Verbindungsversuch.
  - **Log-Ordner (Netzlaufwerk):** neues Feld in Einstellungen > Allgemein (oder Umgebungsvariable `LABCONTROL_LOG_DIR`,
    die gewinnt). LabControl schreibt dann `labdash-<Rechnername>.log` (5 MB × 10) und das Zugriffsprotokoll der Freigabe
    als `share_access-<Rechnername>.log` dorthin; PC und Pi können denselben Ordner nutzen. Ist der Ordner nicht nutzbar,
    schreibt es lokal (wie bisher `labdash.log`, 1 MB × 3), versucht es jede Minute erneut und vermerkt beide Wechsel
    (beim Zurückwechseln mit Hinweis, seit wann Meldungen lokal stehen). Unter dem Feld steht, wohin gerade geschrieben
    wird. Die lokale Datei entsteht erst, wenn wirklich etwas lokal landet.
  - **Unter Linux zählt nichts auf der SD-Karte als Netzlaufwerk:** weder ein Ordner auf dem Dateisystem von `/` (dort
    landet auch ein nicht eingehängter Mountpoint) noch eine andere `mmcblk`-Partition wie `/boot/firmware`
    (`/proc/self/mounts`).
  - **Eigener Log-Thread:** Geschrieben wird nicht mehr im aufrufenden Thread. Ein hängendes Netzlaufwerk blockiert damit
    weder Oberfläche noch Geräte-Worker (sicherheitsrelevant: „Alle aus“ und Grenzwert-Trips laufen dort). Die
    Warteschlange fasst 10 000 Meldungen; läuft sie voll, wird verworfen und das im Log vermerkt. Beim Beenden wartet
    LabControl höchstens 3 s auf den Log-Thread.
  - **Geprüft:** neu `tools/check_app_logging.py` (Ziel, Ausweichen bei fehlendem Ordner und bei Schreibfehler, Rückkehr
    mit Hinweis, SD-Karten-Erkennung mit nachgebauter `/proc/self/mounts`, Zugriffsprotokoll, Hänger: Aufrufer blockiert
    nicht, Verwerfen wird gemeldet, Beenden mit Frist; Drosselung; Einstellungen-Reiter). Alle 21 `tools/check_*.py` grün
    unter Windows und Linux (WSL). Echte App unter Linux: mit Log-Ordner auf eigenem Dateisystem (`/dev/shm`) nur dort
    geschrieben, keine lokale Log-Datei; mit nicht eingehängtem Mountpoint lokal mit Hinweis, Mountpoint bleibt leer.
    **Nicht geprüft:** echtes Netzlaufwerk (SMB/NFS), Abbruch der Verbindung im Betrieb, Raspberry Pi.
  - `tools/check_psu_output.py` (Abfragerate 3,5–6,5 Hz) war in WSL zweimal knapp darunter (3,3 Hz), beide Male unter
    Last; danach je 6 von 6 Läufen grün, auch mit dem Stand vor dieser Änderung. Auf dem Pi in Phase 2 beobachten.
  - Noch offen: Oszilloskop-CSV-Dateien wachsen ohne Grenze; Betriebssystem-Seite am Pi (journald, Swap, noatime)
    gehört zu Phase 2.
- **Raspberry Pi, Phase 1 abgeschlossen: Testabläufe zwischen PC und Pi austauschbar, stabile IDs, Datenordner, Linux-Prüflauf (0.28.0, Nutzer, 10.11.2026).**
  - **Testabläufe und Bausteine nennen ihre Geräte zusätzlich mit Art und Namen** (`"devices"` in der Datei). Lädt man die Datei
    auf einem Rechner, der eine ID nicht kennt, ordnet LabControl sie dem einzigen bekannten Gerät gleicher Art und gleichen
    Namens zu (Aktions- und Bedingungs-Gerät). Beispiel: `psu:COM6` am PC wird am Pi zu `psu:usb-1-1.2:1.0`,
    `battsim:vector:59177:1` zu `battsim:socketcan:can0`, wenn die Geräte auf beiden Rechnern gleich heißen. Die Statuszeile
    meldet „Geräte über ihren Namen zugeordnet: …“, das Log jede Zuordnung. Kein oder mehr als ein Treffer: ID bleibt, die
    Zeile zeigt wie bisher „nicht verbunden“. Ältere Dateien ohne den Eintrag laden unverändert; ältere Programmversionen
    ignorieren ihn (Format-Version unverändert). Voraussetzung: Geräte auf PC und Pi gleich benennen (Entscheidung PI-1).
  - **Stabile Ersatz-IDs unter Linux:** Geräte ohne eindeutige USB-Seriennummer (16-V-Netzteil, Funktionsgenerator) bekamen
    die ID aus dem Portnamen. Unter Linux wechselt `/dev/ttyUSBn` mit der Steckreihenfolge; dort kommt die ID jetzt aus dem
    USB-Pfad (`psu:usb-1-1.2:1.0`), stabil, solange das Gerät an derselben Buchse bleibt. Windows unverändert (`psu:COM6`).
  - **Datenordner:** `LABCONTROL_DATA_DIR` legt ihn auf jeder Plattform fest (z. B. USB-SSD am Pi). Unter Linux aus dem Repo
    gestartet liegt er sonst in `$XDG_DATA_HOME/labcontrol` (Standard `~/.local/share/labcontrol`), nicht im Repo, damit
    `git pull` ihn nie berührt. Lässt er sich nicht anlegen, nimmt LabControl ohne Abbruch den alten Ort. Windows unverändert.
  - **Netzwerk-Freigabe unter Linux:** Der Port ließ sich nach dem Stoppen der Freigabe oder einem schnellen Neustart nicht
    sofort wieder belegen, sobald vorher Anfragen beantwortet worden waren („Address already in use“, bis ~60 s). Ursache:
    `SO_REUSEADDR` war wegen der Windows-Falle überall aus; unter Linux überbrückt es nur TIME_WAIT und ist jetzt an. In WSL
    nachgestellt (drei Anfragen, Stopp, erneutes Binden: ohne Option Fehler, mit Option sofort bindbar). Windows unverändert.
  - **Beenden:** Die Timer des Device-Workers werden jetzt vor dem Ende seines Threads in diesem Thread angehalten. Unter
    Linux meldete Qt sonst beim Prozessende „Timers cannot be stopped from another thread“ (harmlos, aber Lärm im Log).
  - **Schrift:** App-Symbol und Oszilloskop-Grafik nennen nach „Segoe UI“ Ersatzschriften (DejaVu Sans auf dem Pi,
    `lab_gui/fonts.py`), der Testablauf-Report ebenso.
  - **CI:** neuer Workflow `.github/workflows/linux-checks.yml` (Ubuntu, x86) lässt alle `tools/check_*.py` laufen. Er läuft
    erst nach dem nächsten Push (Push erst mit lauffähigem Stand am Pi, Nutzer).
  - **Geprüft:** alle 20 `tools/check_*.py` grün unter Windows UND auf echtem Linux (WSL, Ubuntu 26.04, Python 3.14, PySide6
    6.12; alle Abhängigkeiten installierbar). Neu `tools/check_device_portability.py` (Zuordnung, Grenzfälle, Bausteine,
    Laden/Speichern im Testablauf-Reiter, Datenordner) und Erweiterungen in `tools/check_platform_linux.py` (microHIL-
    Schnittstellennummer aus Linux-Portdaten, Ersatz-ID). Dazu ein Start der echten App unter Linux (offscreen,
    Simulation): läuft, ~250 MB Speicher nach 12 s, SIGTERM beendet sie mit Freigabe des Netzteils, Exit-Code 0.
    **Nicht geprüft:** Raspberry Pi (arm64), echte Geräte unter Linux, SocketCAN-Adapter, Touch-Display. Die microHIL-
    Erkennung unter Linux ist nur gegen nachgebaute Portdaten geprüft.
- **Raspberry Pi, Phase 1 (Teil 1): Start unter Linux möglich, Beenden per Signal wie Fenster schließen, SocketCAN (0.27.0, Nutzer, 10.11.2026).**
  Erster Schritt der Portierung auf einen Raspberry Pi mit 1024×600-Touch-Display (Plan und Entscheidungen PI-1 bis PI-11 im
  Plan-Artefakt vom 10.11.2026). Unter Windows ändert sich am Verhalten nichts.
  - **PicoScope-Treiber:** lud beim Import `ctypes.WinDLL("setupapi")`. Unter Linux gibt es `WinDLL` nicht, damit wäre die ganze
    App schon beim Start abgebrochen, auch ohne Oszilloskop. Die SetupAPI wird jetzt nur unter Windows geladen; `usb_present()`
    liest unter Linux `/sys/bus/usb/devices/*/idVendor|idProduct`. `launch_app()` liefert ohne `PicoScope.exe` wie bisher False.
    Die Bibliothek heißt unter Linux `libps2000.so` (Pico-Linux-SDK); ob es sie für arm64 gibt, ist noch nicht geprüft.
  - **Beenden per Signal:** SIGTERM (z. B. `systemctl stop`, Herunterfahren des Pi), SIGINT (Strg+C) und SIGHUP laufen jetzt
    über `MainWindow.close()`, also denselben Weg wie das Schließen des Fensters: Netzteile freigeben (1 V / 0 A / Ausgang EIN),
    CAN-Knoten abmelden, Worker beenden. Bisher beendete ein Signal den Prozess ohne all das. Ein zweites Signal während des
    Abbaus wird ignoriert. Ein Timer (250 ms) gibt Python im Qt-Event-Loop Gelegenheit, den Handler auszuführen
    (`lab_gui/shutdown_signals.py`).
  - **CAN:** `INTERFACE_LIST` hängt vom Betriebssystem ab: Windows `vector`, `pcan`, `slcan` (unverändert), Linux `socketcan`,
    `pcan`, `slcan`. Für SocketCAN (Entscheidung PI-4: USB-Adapter, Vorschlag PEAK PCAN-USB) setzt das System die Bitrate beim
    Hochfahren von `can0`; LabControl gibt sie nicht an python-can weiter (siehe `device-driver/can_bus/README.md`).
  - **Mock-verifiziert:** neu `tools/check_shutdown_signals.py` (SIGTERM im Hauptfenster gibt das simulierte Netzteil frei,
    zweites Signal ignoriert, Signal aus einem anderen Thread während `app.exec()`; Gegenprobe ohne Weck-Timer: Fenster schloss
    erst nach 3 s Notbremse) und `tools/check_platform_linux.py` (Linux unter Windows nachgestellt: `sys.platform` = "linux",
    `ctypes.WinDLL` entfernt; PicoScope-Import, sysfs-Erkennung mit nachgebautem Ordnerbaum, SocketCAN ohne Bitrate, Gegenprobe
    Windows). Alle 19 `tools/check_*.py` grün. **Nicht geprüft:** echtes Linux, Raspberry Pi, SocketCAN-Adapter, Signal von
    systemd.
  - Noch offen in Phase 1: stabile Geräte-IDs (Portnamen wechseln unter Linux; Abläufe müssen zwischen Pi und PC austauschbar
    sein, PI-1), einstellbarer Datenordner, Schrift statt fest „Segoe UI“, microHIL-Schnittstellenerkennung unter Linux,
    Linux-Job in der CI.
- **Batterie-Simulator: Bedienung der Kachel steht im Log (0.26.1, Nutzer, 07.11.2026).**
  Am 07.11. sendete LabControl gegen 18 Uhr Fernsteuerung, Ausgang EIN und ein Freigabemuster an den Simulator, ohne dass
  eine Logzeile die Quelle nannte: Fernsteuerung (MCP/Netzwerk) wurde protokolliert („Fernsteuerung: …“), die Bedienung der
  Kachel im Fenster und Testablauf-Schritte nicht. Der Nutzer hatte die Kachel bedient; der Treiber stellt nach dem
  Wiederverbinden nichts selbst wieder her (`set_remote(True)` setzt den Ausgang auf gesperrt, der Worker ruft beim Verbinden
  keine Setter auf). Jetzt schreibt jede Schreibaktion eine Zeile
  `Batterie-Simulator <id>: <BS_…> (wert=…, kanal=…) per Kachel|Testablauf -> ok|FEHLER [Grund]`; Lese-Aktionen
  (`BS_CELL_READ`, `BS_STACK_READ`) nicht, Fernsteuerung bleibt bei der bisherigen Zeile (keine Doppelung).
  **Mock-verifiziert** (`tools/check_battsim_log.py`, 11 Prüfungen; `check_battsim`, `check_battsim_tile` unverändert grün).
  Verhalten der Kachel und des Treibers sonst unverändert; nicht am Gerät gesehen (reine Logzeile).
- **Netzteil HCS-34xx: Schalter „Handbedienung“ statt gleichzeitiger Bedienung; Ausgang beim Verbinden unverändert (0.26.0, Nutzerwunsch, 06.11.2026).**
  Das Gerät hat keine Ausgangstaste, und jeder Befehl sperrt seine Regler (LED „Rear control“). Eine gleichzeitige Bedienung von
  Hand und per LabControl (`ENDS` nach jedem Befehl, 0.25.0) ist deshalb nicht sinnvoll; die LED blinkte dabei im Takt der Abfrage
  (am Gerät bestätigt, beide Netzteile). Stattdessen gibt es je Netzteil einen Umschalter in der Kachel des Control-Reiters:
  - **Handbedienung:** LabControl gibt das Gerät frei – **Strom 0 A, Spannung auf das Minimum 1 V** (0 V nimmt das Gerät nicht an,
    mit 0 A Strombegrenzung liegt trotzdem nichts an), **Ausgang EIN**, Regler entsperrt (`ENDS`, einmalig) – und spricht es danach
    nicht mehr an: keine Abfrage, die LED bleibt aus. Die Felder der Kachel sind gesperrt; Fernsteuerung, MCP und Testablauf werden
    mit „Netzteil in Handbedienung“ abgelehnt; „Alle aus“ lässt das Gerät unberührt. Dashboard: Kachel wie nicht verfügbar,
    Statusleiste: „Handbedienung“. Scheitert die Freigabe, bleibt das Gerät unter Kontrolle von LabControl.
  - **Zurück zu LabControl:** der Zustand des Geräts (Ausgang, Sollspannung, Sollstrom) wird in die Kachel übernommen, nichts wird
    gesendet.
  - **Beenden von LabControl:** jedes Netzteil wird wie bei der Handbedienung freigegeben (1 V, 0 A, Ausgang EIN), statt wie bisher
    ausgeschaltet – es ist danach von Hand benutzbar. Sicherheits-Abschaltung („Alle aus“, Grenzwert-Trip) schaltet den Ausgang
    weiterhin aus.
  - **Beim Verbinden** wird der Ausgang nicht mehr ausgeschaltet (0.25.0 tat das, das Gerät zeigte „OP OFF“ und war von Hand
    nicht benutzbar). Der Zustand des Geräts wird übernommen, die Felder zeigen die Sollwerte des Geräts.
  - Der Treiber sendet kein `ENDS` mehr nach jedem Befehl (halbiert den Verkehr zum Gerät); `release_keyboard()` sendet es einmal.
    Befehle über 150 ms stehen mit Befehlsname im Log (höchstens eine Meldung je 10 s). Befehl und `ENDS` in einem Schreibvorgang
    zu bündeln geht nicht (am Gerät geprüft: der zweite Befehl wird nicht verarbeitet).
  - **Mock-verifiziert** (`check_psu_manual`, `check_psu_manual_window`, `check_hcs34xx_verify`, `check_reconnect_async`,
    `check_psu_output`, `check_network_share`). **Am Gerät verifiziert (Nutzer, 06.11.2026, beide Netzteile):** Start ohne „OP OFF“,
    Freigabe mit 1 V / 0 A / EIN (Display zeigt die Werte, „OP OFF“ erscheint nur bei abgeschaltetem Ausgang), LED „Rear control“
    aus in der Handbedienung, Regler am Gerät drehbar, Rückwechsel übernimmt die Geräte-Werte, Beenden der App gibt das Netzteil
    frei (Log: „Beenden: Netzteil … zur Handbedienung freigegeben“). Offen: die langen Poll-Zyklen aus dem App-Log von 0.25.0
    (bis 766 ms für `psu:COM6`) sind ungeklärt – in 75 s Dauerabfrage ohne App gab es keinen Hänger über 150 ms; in der
    0.26.0-Sitzung traten sie nicht auf.
- **Netzteil HCS-34xx: echtes „Ausgang AUS“ per `SOUT`, Regler am Gerät bleiben bedienbar (0.25.0, Nutzerwunsch, 04.11.2026).**
  - *Überholt in 0.26.0:* `ENDS` nach jedem Befehl und das Ausschalten des Ausgangs beim Verbinden entfallen, siehe oben.
  Bisher stand in Treiber, Doku und App, das Gerät kenne kein Ausgang-Ein/Aus; „AUS“ war ein Strom von 0 A (Workaround, Ursache von
  BUGS_OFFEN #37 und des Sperrens der Sollwert-Knöpfe bei „Aus“). Das Gerät hat die Befehle aber, nur nicht in der Anleitung
  ([sigrok-Wiki](https://sigrok.org/wiki/Manson_HCS-3xxx_series)): `SOUT0`/`SOUT1` und `GOUT`.
  - **Am Gerät geprüft (HCS-3404, 60 V, USB-Seriennummer 0001, COM4, LabControl dabei geschlossen):** `SOUT1` -> `GOUT` = 1, die
    Spannung sinkt ohne Last in etwa 10 s unter 0,6 V; `SOUT0` -> `GOUT` = 0, 2,5 V nach unter 2 s; Sollwerte (2,5 V / 0,2 A) bleiben
    unverändert; `GOUT` antwortet sofort nach `SOUT`. Danach mit der neuen Treiberklasse wiederholt (`set_output(False/True)` mit
    Rückleseprüfung), Gerät wieder im vorgefundenen Zustand (Ausgang an).
  - **Treiber** (`hcs34xx/driver.py`): `get_output()`, `set_output(on)` (Rückleseprüfung per `GOUT`, bis zu 3 Versuche, sonst
    `PowerSupplyValueError`). `set_current()` setzt nur noch die Strombegrenzung.
  - **Worker/Kachel:** Verbinden, „Alle aus“, `PSU_OUT_ON`/`PSU_OUT_OFF` (Fernsteuerung, MCP, Testablauf) und die EIN/AUS-Knöpfe schalten
    wirklich; die Sollwerte bleiben dabei stehen. „EIN“ setzt erst Spannung und Strom, dann den Ausgang (nie ein alter Sollwert aus einer
    früheren Sitzung). **„Spannung setzen“/„Strom setzen“ sind bei „Aus“ nicht mehr gesperrt** (die Sperre gab es nur wegen der Emulation).
    `PSU_CURR` schaltet weder ein noch aus; die Ableitung „Strom > 0 A = ein“ im Worker entfällt. Beim Verbinden wird der Ausgang
    weiterhin ausgeschaltet (jetzt mit `SOUT1`).
  - **Ausgang von außen geschaltet** (Fernsteueranschluss auf der Rückseite, anderes Programm; an der Front gibt es keine
    Ausgangstaste): Alle 5 Abfragen (~1 s) wird `GOUT` gelesen, der Schalter in der Kachel folgt. Am Gerät gemessen (Worker-Kette gegen
    COM4, Ausgang am Worker vorbei per Treiber umgeschaltet): Meldung nach 0,98 s (AUS) und 0,11 s (EIN).
  - **Regler am Gerät („Rear control“):** Ursache für „sofort im Fernsteuer-Modus“: Jeder Befehl sperrt die Regler für Spannung und
    Strom (mehr Bedienelemente hat das Gerät nicht) für ~5 s, die Dauerabfrage hielt die Sperre dauerhaft. Am Gerät gemessen: eine Abfrage -> LED ~5 s an; `GETD` + sofort `ENDS` -> LED bleibt aus und
    das Gerät ist bedienbar, auch bei 10 Hz; `GETD` alle 5 s ohne `ENDS` -> LED dauerhaft an (langsamer abfragen hilft also nicht).
    Der Treiber sendet deshalb nach **jedem** Befehl `ENDS` (`_release_keyboard`). Ein Gerät, das `ENDS` nicht quittiert, wird für die
    Verbindung abgeschaltet statt jeden Befehl in den Timeout laufen zu lassen.
  - **Netzteil wird mit 5 Hz statt 10 Hz abgefragt** (`PSU_POLL_INTERVAL_S` = 0,2 s): Befehl + `ENDS` kosten am Gerät ~33 ms, zwei
    Netzteile hätten sonst den größten Teil des 100-ms-Takts im gemeinsamen Worker-Thread belegt.
  - **Fernsteuerung/MCP/Handbuch:** Beschreibungen der Aktionen (`PSU_CURR`, `PSU_OUT_ON`, `PSU_OUT_OFF`) und Hinweise in
    `labcontrol_mcp` und `manual_de/en.md` angepasst. Der Mock zeigt wie das Gerät 0 V, solange der Ausgang aus ist.
  - **Mock-verifiziert:** neu `tools/check_psu_output.py` (Worker: Schalten, Alle aus, Fernsteuer-Aktionen, von außen geschalteter
    Ausgang wird erkannt, Fehlschlag meldet den wirklichen Zustand, Abfragerate 5 Hz; Kachel: Reihenfolge Spannung/Strom/Ausgang, Knöpfe
    bei „Aus“ bedienbar), `check_hcs34xx_verify` (SOUT/GOUT, Wiederholung, `ENDS` nach jedem Befehl, Gerät ohne `ENDS`),
    `check_reconnect_async`, `check_network_share` (an die neue Semantik angepasst), `check_control_tab`, `check_device_reset` grün.
  - **Am Gerät geprüft (04.11.2026, `DeviceWorker` allein gegen das 60-V-Netzteil COM4, LabControl geschlossen):** Verbinden meldet
    „verbunden“ und AUS, Dauerabfrage mit ~4-5 Hz ohne Ausfall, `set_psu_output(True)` -> 2,48 V und `GOUT` = an, Wiederherstellen
    des vorgefundenen Zustands (Ausgang an, 2,5 V / 0,2 A). **Nicht an der gebauten App geprüft:** Kachel EIN/AUS per Klick,
    LED „Rear control“ bei laufender App, `psu:COM6` (16 V; dort ist `SOUT` nicht erprobt).
  - **Offen:** `SOUT` wurde nur am HCS-3404 (60 V) getestet; das 16-V-Netzteil (`psu:COM6`) ist baugleiche Reihe, aber nicht geprüft. Antwortet
    es nicht auf `SOUT`/`GOUT`, schlägt `set_output` mit einem Fehler fehl (kein stilles „ok“).

- **Prozessorlast der GUI stark gesenkt (0.24.3).** Gemessen an der laufenden App 0.24.0 (py-spy, 20 s): Der GUI-Thread lag bei rund
  60 % eines Kerns, davon etwa 55 % der aktiven Zeit im Dashboard-Layout (`DashboardWidget.eventFilter` -> `_relayout_panels` ->
  `pack_tiles`), der Worker-Thread nur bei rund 6 %.
  - **Ursache:** Jede Textänderung in einer Kachel (Messwerte, 10 Hz je Gerät) löst ein `LayoutRequest` am Container aus, und der Handler
    berechnete jedes Mal das komplette Layout neu (sizeHint aller Kacheln, alle Widgets aus dem Layout nehmen und wieder einfügen,
    Packen, `activate()`). Das Umsortieren löste selbst wieder `LayoutRequest`s aus, die Neuberechnung hielt sich also in einer
    Dauerschleife am Laufen: im Simulationsmodus 190 Neuberechnungen je Sekunde in der Normalansicht, in der Kompaktansicht 50 je Sekunde
    zu je 11 ms.
  - **Fix:** Bei einem `LayoutRequest` wird nur neu angeordnet, wenn sich etwas ändert: Reihenfolge oder Ansicht, oder eine der Ratschen
    (Breite, Zellhöhe) müsste wachsen (`_layout_is_current`). Weil die Breiten ohnehin nur wachsen, ändert sich am Ergebnis nichts.
    Ein 500-ms-Timer prüft dasselbe als Sicherheitsnetz, falls eine Kachel wächst, ohne dass ein `LayoutRequest` folgt.
    Gewollte Änderungen (Ansichtswechsel, Drag & Drop, neue Kachel) rechnen wie bisher sofort.
  - **Kleinere Posten:** Die Ein/Aus-Knöpfe (`_style_toggle_buttons`, `_style_digital_out_toggle`) setzen ihr Stylesheet nur noch bei
    geändertem Zustand statt bei jedem Update, und die LED-Punkte des microHIL (`_dot_pixmap`) werden je Zustand und Farbe
    zwischengespeichert, statt bei jedem Update aus der Icon-Schrift gerendert zu werden.
  - **Gemessen** (`tools/bench_gui_load.py`, Simulationsmodus, offscreen, Schwankung von Lauf zu Lauf): Normalansicht 43 % -> 13-18 % eines
    Kerns, Kompaktansicht 86 % -> 21-28 %; Neuberechnungen des Layouts im Dauerbetrieb von 190 je Sekunde auf rund 0 (nur noch beim
    Start und bei echten Änderungen). **Mock-verifiziert** (`tools/check_dashboard_relayout.py`: keine Dauerschleife, breitere/höhere
    Kachel und neue Reihenfolge rechnen weiterhin neu, Ansichtswechsel stellt die Normalansicht wieder her, keine Überlappung);
    `check_control_tab`, `check_dashboard_detach`, `check_battsim`, `check_battsim_tile`, `check_can_delta` grün.
    **Nicht an der laufenden App gemessen:** Die Last mit echten Geräten ist erst mit der gebauten 0.24.3 nachzumessen
    (Task-Manager oder `py-spy record -p <PID>`).
  - **Nicht angefasst:** Der Rest der Last liegt im Qt-Hauptteil (Zeichnen), im Abruf der Netzteile (`get_display`, ~2,5 %) und beim
    Auflisten der COM-Ports (`comports`, ~1 %, alle 3 s mehrfach); jeweils klein, ohne Messung nicht lohnend.

- **CAN-Kachel: Delta-Ansicht als Icon-Knopf statt Checkbox mit Text (0.24.1, Nutzerwunsch).** Der Umschalter ist jetzt ein
  einrastender Knopf mit Delta-Icon (Δ, `mdi.delta`) ohne Beschriftung, links neben „Anzeige leeren“; die Erklärung steht im
  Tooltip. Verhalten der Ansicht unverändert (siehe 0.24.0). Der Checkbox-Text entfällt aus den Sprachdateien, der Tooltip ist
  neu (de/en). **Mock-verifiziert** (`tools/check_can_delta.py` mit dem Knopf, Screenshot offscreen angesehen); nicht an der
  laufenden App angesehen.

### Behoben
- **Batterie-Simulator-Kachel: Zellspannungs-Vorgabe sprang auf den alten Wert zurück (z. B. 4,2 V), die Eingabe kam nie am Gerät an (0.24.2).**
  Ursache: Das Sollwertfeld einer Zelle wurde bei jedem Zustandsupdate (10 Hz) mit dem im Treiber gehaltenen Sollwert überschrieben,
  sobald es den Fokus nicht hatte. Ein Klick auf den Haken (✓) nimmt dem Feld aber schon beim **Drücken** den Fokus, das Senden folgt
  erst beim **Loslassen**. Ein Zustandsupdate dazwischen setzte das Feld auf den alten Treiberwert zurück, und gesendet wurde dieser
  Wert statt der Eingabe. Der Treiber hielt hier für alle 14 Zellen noch 4,2 V aus einer früheren Vorgabe (an der laufenden App
  0.24.0 über die Freigabe-API gelesen); daher immer 4,2 V. Dasselbe galt für das Grenzwert-Feld mit seinem Haken.
  - **Fix:** Eine Eingabe im Feld bleibt stehen, bis der gemeldete Zustand sie bestätigt (gleicher Wert) oder 30 s nach dem letzten
    Tippen vergangen sind (`BATTSIM_EDIT_HOLD_S`); danach zeigt das Feld wieder den Gerätezustand. Pfeil-Schritte am Feld zählen als
    Eingabe. Felder ohne Eingabe folgen dem Zustand wie bisher, auch Änderungen von außen (MCP, Netzwerk) werden wieder übernommen.
  - **Enter sendet wie der Haken (Nutzerwunsch):** In den Feldern „Zelle“, „Alle Zellen“ und „Grenzwert je Zelle“ löst Enter
    (auch Ziffernblock-Enter) den Haken daneben aus; getippter Text wird vorher als Wert übernommen. Fokuswechsel ohne Enter sendet
    weiterhin nichts. Die Eingabe bleibt nach Enter stehen, bis der Zustand sie bestätigt (wie nach dem Klick).
  - **Mock-verifiziert** (`tools/check_battsim_tile.py`, 22 Prüfungen: Druck-/Loslass-Ablauf mit Zustandsupdate dazwischen, Bestätigung,
    Änderung von außen, Pfeil-Schritte, Ablauf nach 30 s, Grenzwert-Feld, Enter in allen drei Feldern); der Fehler ließ sich vor dem Fix offscreen nachstellen
    (gesendet wurde 4,2 statt 3,3). `check_battsim`, `check_control_tab` grün. **Nicht an der laufenden App/am Gerät geprüft.**
    Am Gerät wurde dafür nichts gesendet (Fernsteuerung war aktiv).
- **Alle Kacheln standen alle 3 s bis zu 2,3 s still, der CAN-Zähler „Empfangen“ hing hinterher (0.23.2, BUGS_OFFEN #38).**
  Ursache (am 30.10.2026 an der laufenden App 0.23.0 gemessen): Alle Geräte teilen sich einen Worker-Thread. Dessen
  Verbindungsversuch (`_try_reconnect`, alle 3 s) öffnete jeden in Windows gelisteten Netzteil-Port und wartete auf die
  Antwort. Ein ausgeschaltetes Netzteil hält seinen Port (CP210x) aber weiter, dann läuft der Lesevorgang in den Timeout
  von 1 s. Mit zwei solchen Netzteilen (COM4, COM6) stand der gesamte Poll alle 3 s rund 2,2 s still; CAN-Frames liefen
  in dieser Zeit in die Warteschlange und kamen danach in 32er-Blöcken (= `CAN_DRAIN_LIMIT`) wieder heraus. Gemessen über
  die Freigabe-API in 30 s: zehnmal 2,1–2,4 s Pause, dazwischen 7 Zyklen im 0,11-s-Takt mit jeweils genau +32.
  - **Verbindungsversuche laufen in einem Probe-Thread** (`_reconnect_executor`, wie schon bei den SCPI-Oszilloskopen) für
    Netzteil, Last und Funktionsgenerator. Der Worker übernimmt nur das fertige Ergebnis (`_on_reconnect_done`); je Gerät
    läuft höchstens ein Versuch gleichzeitig. Das Netzteil wird weiterhin auf 0 A gesetzt, **bevor** es als verbunden gilt
    (Sicherheitsregel aus `_reconnect_psus` unverändert, nur im Probe-Thread). Die FG-Sperrfrist nach abgelehntem Handshake
    (`FG_REPROBE_INTERVAL_S`) bleibt. Folge: Ein frisch eingeschaltetes Gerät erscheint im selben Takt wie bisher (≤ 3 s),
    aber ohne dass die anderen Geräte dabei einfrieren.
  - **CAN-Abruf mit Zeitbudget** (`CAN_DRAIN_BUDGET_S` = 50 ms) statt höchstens 32 Frames je Zyklus. War ein Zyklus einmal
    länger, wächst der Rückstand so nicht mehr; die Rechenzeit je Zyklus bleibt begrenzt.
  - **Diagnose:** Dauert ein `_poll()`-Lauf länger als 0,5 s, steht im Log „Poll-Zyklus langsam: … (Gerät x ms, …)“, höchstens
    alle 10 s. Damit lässt sich ein langsames Gerät künftig direkt benennen.
  - **Mock-verifiziert** (`tools/check_reconnect_async.py`: `_try_reconnect` mit zwei stummen Netzteilen kehrt nach 16 ms zurück
    statt nach ~2 s, kein doppelter Probe auf einen laufenden Versuch, antwortendes Netzteil wird mit 0 A übernommen, stumme bleiben
    getrennt und werden im nächsten Tick erneut versucht, Generator mit abgelehntem Handshake bekommt die Sperrfrist, ein Zyklus holt
    1000 Frames ab statt 32, Warnung bei langsamem Poll); `check_battsim`, `check_hcs34xx_verify`, `check_device_reset`,
    `check_control_tab` grün.
  - **Hardware-verifiziert (31.10.2026, App 0.23.3 mit dem Fix, `can:vector:59177:1`, 30 s über die Freigabe-API):**
    längste Pause im `rx_count` 0,25 s (vorher 2,1–2,4 s alle 3 s), mittlere Pause 0,11 s, Schrittgröße 8–16 (vorher
    immer 32), `age_s` im Mittel 0,06 s (max. 0,23 s); im Log seit dem Start keine Warnung „Poll-Zyklus langsam“.
    **Einschränkung:** Beide Netzteile waren bei der Messung ausgeschaltet. Das ursprüngliche Bild (alle Kacheln ~1,3 s alt
    bei eingeschalteten Netzteilen) wurde nicht nachgestellt; die belegte Ursache (blockierende Verbindungsversuche) ist
    damit beseitigt. Sollte es bei laufenden Netzteilen wieder auftreten, nennt das Log jetzt das langsame Gerät. Der
    microHIL-Verbindungsversuch (`_reconnect_hils`) läuft weiter im Worker-Thread, ist aber nicht als Verursacher belegt.
- **Netzteil: „Ausgang AUS“ meldete „ok“, der Ausgang blieb an (0.21.1, BUGS_OFFEN #37, sicherheitsrelevant).**
  Das HCS-34xx quittiert Schreibbefehle mit „OK“, verwirft aber gelegentlich den ersten (am Board
  reproduziert). Der Treiber liest jetzt nach `set_current`/`set_voltage` den Sollwert per `GETS`
  zurück und wiederholt bis zu 3-mal; stimmt er dann nicht, gibt es einen Fehler
  (`PowerSupplyValueError`) statt „ok“. Gilt damit auch für `PSU_OUT_OFF`, `PSU_CURR`, den
  Testablauf und `all_off` (meldet das Netzteil als fehlgeschlagen).
  - **Mock-verifiziert** (`tools/check_hcs34xx_verify.py`: verworfener erster Befehl wird nachgeholt,
    dauerhaft verworfener Sollwert wird als Fehler gemeldet), `check_control_tab` grün.
  - **Hardware-verifiziert (2026-10-19, App 0.21.1, 5 V / 0,5 A, `psu:COM6` mit Board, `psu:0001` ohne Last):**
    `PSU_OUT_OFF` und `all_off` schalteten jeweils beim ersten Senden ab, auch nach 20 s Pause
    (`psu:COM6`: 0,09–0,12 V nach 5–8 s; `psu:0001`: 0,78 V und fallend nach ~20 s, 1,11 V nach 8 s --
    die Spannung sinkt am Gerät langsam). Nur wenige Durchläufe; ob die Wiederholung im Treiber
    je ansprang, wurde nicht geprüft (Log nicht ausgewertet).
  - **Zweite Hardware-Bestätigung (30.10.2026, App 0.23.0, `psu:COM6`, 3 V / 0,5 A, keine Last):** Zwei Zyklen
    `PSU_OUT_ON` / `PSU_OUT_OFF` mit jeweils über 20 s Pause vor dem Befehl. Beide Aus-Befehle wirkten beim ersten Senden
    (Spannung 2,97 V → 0,46 V nach ~3 s → 0,09–0,11 V nach ~7 s; zuvor 2,99 V → 0,17 V nach ~4,5 s). Das Einschalten
    zeigte den Messwert nach 2–3 s (0,04 V → 3,00 V in CV). Nicht beobachtet: ein verlorener erster Befehl; ob die
    Wiederholung im Treiber je ansprang, ist weiterhin nicht belegt (der Treiber loggt sie nicht). `psu:0001` war
    ausgeschaltet und wurde nicht erneut geprüft.

### Geändert
- **Batterie-Simulator: Kanalstatus 4 heißt jetzt „OL“ (Open Load) (0.23.3, 30.10.2026).**
  Der Anzeigetext „Sollwert unter Pegelboden“ war unverständlich und zu lang. Die Kachel zeigt hinter dem Istwert jetzt „(OL)“, mit Tooltip „Open Load“;
  `status_name` des Treibers und das Netzwerk-/MCP-Feld `cellN_status` liefern „OL“. Das Verhalten ist unverändert: Status 4 ist weiter ein
  Hinweis (kein FAIL, Kanal freigegeben, `below_floor`).
  - `device-driver/battsim/BattSimV2.dbc`: Wert 4 der 16 `CELLnn_STATUS` heißt „OL“, die Signalkommentare sagen „OL (open load): Sollwert unter dem Pegelboden ohne Last“
    (gleiche Änderung wie in BattSimFW, Zweig `status4-ol`; dort kein neuer Firmware-Stand, 0.3.3 bleibt).
  - Treiber (`CELL_STATUS_NAMES[4]`), Übersetzungen de/en (`(OL)`, `Open Load`), Hilfetexte der MCP-Schnittstelle und der Treiber-README angepasst.
  - **Erklärung nur im Handbuch** (de/en, Abschnitt Batterie-Simulator, neuer Punkt „Kanalstatus OL“): ohne Last bleibt der Ausgang bei etwa 0,7 V, mit Last folgt er bis 0,3 V;
    kein Fehler, kein FAIL, der Regler arbeitet in diesem Bereich nicht; auch mit Prüfling kann der Hinweis erscheinen, weil die Firmware den Strom einzelner Kanäle nicht kennt.
  - **Geprüft gegen die Nachbildung** (`check_battsim.py`, `check_control_tab.py`, `check_network_share.py`); **nicht am Gerät geprüft** (reine Textänderung, kein Gerätezugriff).
  - Die Einträge 0.23.0 und 0.23.1 unten nennen noch den alten Text; das war der Stand zur Zeit der Messung.

- **Batterie-Simulator: 0.23.0 am Gerät verifiziert, DBC-Kommentare zum Pegelboden (0.23.1, 30.10.2026).**
  Die Anzeige der neuen Firmware ist am echten Gerät geprüft (BattSimFW 0.3.3, Master V1, ohne Prüfling und ohne Last); dazu eine Textkorrektur.
  - **Hardware-verifiziert (30.10.2026, App 0.23.0 gegen BattSimFW 0.3.3):**
    - `tools/check_battsim.py --hardware` lesend und mit `--remote`: Alles ok; 0x121 meldet Firmware 0.3.3, FAIL-Grund 0, Regler ein, 48 V 0,260 A bei 14 Zellen mit 3,7 V.
    - Treiber am Gerät (eigenes Skript mit dem LabControl-Treiber): Zelle 1 mit 0,5 V ohne Last: Ist 0,706 V, Kanalstatus **4 „Sollwert unter Pegelboden“**, freigegeben, kein FAIL;
      bei 1,0 V Status 2 „ein“; Stopp von 0x130 ohne Abschiedsframes: Zustand FAIL, **FAIL-Grund 1 „Timeout 0x130“** im Klartext, Ausgang aus; danach FAIL zurückgesetzt.
    - **In der laufenden App über die Netzwerk-/MCP-Freigabe** (`read_device`, `control_device`): Die Kachel „Batterie-Simulator 1“ liefert die neuen Felder `fail_reason` („keiner“),
      `controller` (1), `supply_current` (0,216 A im Standby, 0,22 A mit Zelle 1), `fw_version` („0.3.3“) und `cellN_status` („aus“, „Sollwert unter Pegelboden“). Zelle 1 mit 0,5 V
      über `BS_CELL_VOLT`/`BS_CELL_ON`/`BS_OUT_ON`: `cell1_status` = „Sollwert unter Pegelboden“, `fail_reason` weiter „keiner“. **Regler:** Nach `2E 0211 01` (Diagnose, auf dem
      von der App geteilten CAN-Kanal) zeigt die App `controller` = 0, nach `2E 0211 00` wieder 1.
    - Ende: Ausgang aus, Fernsteuerung aus, Standby, Werkskalibrierung, Regler an.
  - **Ohne Last:** Der Boden von etwa 0,70 V tritt nur **ohne äußere Last** auf (BattSimFW Sicherheitsdoku Abschnitt 10.3: schon mit 1 kΩ oder 100 Ω folgt der Ausgang dem Sollwert bis 0,3 V herab).
    Status 4 ist ein Hinweis, kein Fehler (BattSimFW Review T-1). Die Kommentare in `device-driver/battsim/driver.py` und `README.md` sagen das jetzt.
  - `device-driver/battsim/BattSimV2.dbc`: neue Signalkommentare der 16 `CELLnn_STATUS` aus BattSimFW (nur Kommentare, keine Änderung der Signale).
  - **Nicht hardware-verifiziert:** Die Pegelboden-Messung mit dem Prüfling (BCU-Board); der FAIL-Grund in der App selbst (dort nur der Grund 1 über das Skript, nicht über die Kachel).

- **Batterie-Simulator: Alive-Zähler der Steuerbotschaften zählt 1..14 statt 0..15 (0.22.1, Entscheidung
  des Nutzers im neXtBSW-Board `bs-alive-rx` b, 28.10.2026).** Die neue Simulator-Firmware (BattSimFW
  Stufe B) prüft den Zähler von 0x130, 0x100–0x105 und 0x131/0x132 mit dem Bereich 1..14, so wie die
  alte Firmware ihn sendet; 0 und 15 sind dort ein Alive-Fehler, bei 0x130 nach der Entprellung FAIL.
  Der Treiber beginnt bei 1, nach 14 folgt 1. Die Nachbildung sendet ihren Zähler ebenso. Die alte
  Firmware wertet den Zähler nicht aus, das Verhalten dort bleibt gleich.
  - **Mock-verifiziert** (`tools/check_battsim.py`: Alive 0x130 nur 1..14 und nach 14 folgt 1, alle
    übrigen Prüfungen grün).
  - **Nicht hardware-verifiziert:** Das folgt mit dem Geräteteil von BattSimFW Stufe B
    (`check_battsim.py --hardware --remote` gegen die neue Firmware).
- **Repo-Struktur: alle Geräte-Treiber in `device-driver/` (0.20.2, Nutzerwunsch).** `can_bus`,
  `hcs34xx`, `jds66xx`, `korad_kel102`, `microhil` und `picoscope2000` liegen jetzt unter
  `device-driver/` (per `git mv`, Historie bleibt erhalten); **neue Treiber werden ab jetzt
  immer dort angelegt** (in `NEUEN_TREIBER_ANLEGEN.md` festgehalten). `scope_api/` bleibt im
  Stamm -- es ist die herstellerneutrale Oszilloskop-Schicht, kein Treiber.
  - `device-driver` ist wegen des Bindestrichs kein Python-Paket, sondern ein **Suchpfad**:
    eingetragen in `lab_gui/main.py`, `LabControl.spec` (`sys.path` für den CAN-Import beim
    Bauen und `pathex` für die Analyse) und allen Skripten in `tools/`. Dadurch bleiben sämtliche
    Importe (`from hcs34xx.driver import ...`) unverändert -- kein Code in `lab_gui/`,
    `scope_api/` oder den Treibern selbst musste angepasst werden.
  - Links und Pfadangaben in `README.md`, `lab_gui/README.md`, `scope_api/README.md` und
    `NEUEN_TREIBER_ANLEGEN.md` nachgezogen (ältere CHANGELOG-Einträge bleiben, wie sie waren).
  - **Verifiziert:** alle Prüfskripte in `tools/` grün (`check_jds66xx`, `check_scope_api`,
    `check_device_reset`, `check_dashboard_detach`, `check_control_tab`, `check_network_share`)
    sowie ein lokaler PyInstaller-Build aus `LabControl.spec`: `.exe` gebaut, alle sechs
    Treiber-Pakete laut Analyse aus `device-driver/` eingebunden, keine fehlenden Module.
    Die gebaute `.exe` selbst noch nicht gestartet (Test mit der CI-`.exe`).
- **Control-Reiter: Kacheln frei im Raster platzierbar (0.20.1, Nutzerfeedback T7).** Mit 0.20.0
  ließen sich Lücken nicht belegen (Screenshot: freie Zelle unter „Netzteil 16V-30A“ neben dem
  2×2-Funktionsgenerator, das PicoScope ließ sich nicht hineinziehen). Ursache: die Plätze
  ergaben sich nur aus der Reihenfolge (dichtes Packen), und für diese Anordnung gibt es keine
  Reihenfolge -- Ziehen sortierte die Kachel nur vor/hinter die nächste ein, das Packen legte sie
  woanders hin.
  - Jetzt merkt sich jede Kachel ihre **Zelle** (Zeile, Spalte; `settings.json`:
    `control_tile_cells`). Ziel beim Ziehen ist die Zelle unter dem schwebenden Abbild (dessen
    obere linke Ecke, auf die nächste Zelle gerundet -- egal, wo man die Titelzeile gegriffen
    hat). Liegt dort schon eine Kachel, weicht **nur diese** zur nächsten freien Stelle aus; alle
    anderen werden vorher platziert und bleiben garantiert stehen.
  - Neue Funktion `tile_grid.place_tiles` (Wunschzellen + Nachrücken bei Kollision, z. B. wenn
    das Fenster schmaler wird; Kacheln ohne Zelle wie bisher dicht). Leere Zeilen/Spalten
    innerhalb des belegten Bereichs behalten die Zellgröße, damit Lücken nicht zusammenfallen.
  - Übergang: ohne gespeicherte Zellen gilt die bisherige Reihenfolge, die Anordnung sieht nach
    dem Update also aus wie vorher; ab dem ersten Ziehen werden Zellen gespeichert. Getrennte
    Geräte behalten ihre Zelle.
  - **Verifiziert im Simulationsmodus (offscreen):** `check_control_tab.py` grün, Abschnitt
    Drag & Drop neu: `place_tiles` (Wunschzellen, Lücke bleibt, Kollision, schmales Fenster,
    Verhalten ohne Zellen), Kachel in die unterste Lücke neben 2×2-Kacheln (Vorschau und
    Ablegen, alle anderen bleiben stehen, sichtbar an der richtigen Stelle, gespeichert), auf
    eine belegte Stelle (nur die Kachel im Weg weicht aus), Abbrechen, Neustart mit gleicher
    Anordnung, keine Überlappung. Das Ziehen mit der Maus selbst geht offscreen nicht.
    Übrige Prüfskripte grün. **Noch offen:** Test mit der `.exe` (T7).

### Hinzugefügt
- **Batterie-Simulator als eigenes Gerät über CAN (0.22.0, Nutzerwunsch, Plan BS-1.1–1.7).** Der
  selbst gebaute Simulator des Longboard-Projekts (14 isolierte Zellkanäle, S32K146) lässt sich jetzt aus
  LabControl fernsteuern – Voraussetzung für die MC33771C-Nachweise am BCU-Board (neXtBSW IO-115/IO-27).
  Entscheidungen im Longboard-Entscheidungsboard (bs-architektur, bs-umfang-v1, bs-grenzwert, bs-aufbau).
  **Mock-verifiziert und am Gerät geprüft (2026-10-22, BS-1.8, siehe „Hardware-verifiziert“ am Ende dieses
  Eintrags).**
  - **Neue Schicht CAN-Geräte** (`device-driver/can_bus/node.py`): ein Gerät, das über CAN spricht, öffnet
    keinen eigenen Bus, sondern hängt als `CanNode` an einem konfigurierten Interface. Grund: PCAN/SLCAN
    lassen einen Kanal nur einmal öffnen, und der Simulator soll den Bus mit dem Prüfling teilen. Damit geht
    jedes Interface, das LabControl kennt (Nutzer: „alle CAN-Interfaces müssen gehen“). Zyklisch gesendet wird
    in einem eigenen `CanScheduler`-Thread je Interface (10-ms-Takt), **nicht** im 100-ms-Poll: der Simulator
    verlangt 0x130 alle 100 ms und fällt sonst aus der Fernsteuerung, und der Poll-Thread kann durch
    blockierende Zugriffe anderer Geräte länger stehen. `CanBus.send()/recv()` dafür per Lock serialisiert.
    `MockCanBus` kennt jetzt Gegenstellen (`attach_peer`), `sent_frames` ist auf 500 begrenzt.
  - **Treiber** `device-driver/battsim/` (`driver.py`, `mock.py`, `README.md`, `BattSimV1.dbc` als Kopie
    aus dem Simulator-Projekt): Kodierung per cantools, Alive-Zähler je Botschaft, 0x130 alle 100 ms,
    Zellbotschaften jede Sekunde und jeweils sofort bei Änderung. Online, solange 0x120 kommt (Timeout 1 s).
    Gesendet wird **nur bei „Fernsteuerung EIN“** – ein zyklisches REMOTE=1 würde eine am Bedienfeld gewählte
    Fernsteuerung sonst sofort beenden. Der Mock bildet das **Gerät** nach (Zustandsautomat der Firmware).
  - **Verhalten der bestehenden Firmware** vorab aus dem Simulink-Modell gelesen (BS-1.0, Workspace
    `BatterieSimulator/doc/can-verhalten.md`) und im Treiber berücksichtigt: Zellfreigabe wird in der
    Firmware nach boolean gewandelt (1 „disable“ der DBC wirkt als EIN) – der Treiber sendet 0 für aus;
    Zellstatus meldet 0 für „ein“ (DBC: 2); ohne 0x130 sind die Ausgänge nach 4,5–6 s aus (FAIL), Rückweg
    MODE=1 → MODE=2 („FAIL zurücksetzen“); Kanal 15/16 der DBC sind auch in der Firmware aus (14 Kanäle).
  - **Einstellungen**: neue Spalte „Gerät am Bus“ in der CAN-Tabelle (`can_configs` Schlüssel `"device"`).
    Gerät-ID `battsim:<Interface>`; ein Simulator je Bus (feste CAN-IDs).
  - **Kacheln**: Dashboard (Zustand, Ausgang, Stapel, kleinste/größte Spannung der eingeschalteten Zellen),
    Control-Reiter (Fernsteuerung, Ausgang, FAIL zurücksetzen, alle Zellen, Grenzwert, je Zelle Sollwert,
    Freigabe, Istwert). Grenzwert je Zelle 4,30 V voreingestellt, bis 5,0 V, gespeichert in
    `settings.battsim_voltage_limits`; der Treiber lehnt höhere Sollwerte ab – aus jeder Quelle.
  - **ALLE AUS** sperrt den Ausgang und sendet weiter (sonst FAIL nach 4,5–6 s); **Schließen der App**
    gibt die Fernsteuerung geordnet ab (`DeviceWorker.shutdown_can_nodes`, synchron im `closeEvent`).
  - **Testablauf**: Aktionen `BS_*` (Fernsteuerung, Ausgang, Zellspannung einzeln/alle, Zelle ein/aus,
    FAIL zurücksetzen) und Lese-Aktionen Zell-/Stapelspannung mit Pass/Fail-Prüfung; Kanal = Zelle,
    bei Aktionen ohne Zelle wird die Kanalwahl ausgeblendet.
  - **Netzwerk/MCP**: `battsim` in `CONTROL_KINDS` mit denselben Aktionen ohne Lese-Aktionen; Lesefelder
    Zustand, Ausgang, Fernsteuerung, Stapel, Grenzwert und je Zelle Ist-/Sollwert/ein. MCP-Anweisungen
    um die Reihenfolge (Fernsteuerung → Sollwerte → Ausgang) ergänzt. Freigabe-Tabelle kennt die Geräteart.
  - Doku: Treiber-README, `can_bus/README.md` (Abschnitt CAN-Geräte), `NEUEN_TREIBER_ANLEGEN.md` (Vorlage
    für CAN-Geräte), Root-README, Benutzerhandbuch DE/EN, Übersetzungen.
  - **Verifiziert nur gegen die Nachbildung:** neues `tools/check_battsim.py` grün (44 Prüfungen: Takt
    und Alive von 0x130/0x100, Grenzwert, Zelle aus = 0, FAIL nach 5,2 s ohne 0x130 und Rückweg,
    Fernsteuerung aus beendet das Senden, Shutdown-Frames, offline nach 1 s; dazu der Weg über den
    `DeviceWorker` im Simulationsmodus mit Testablauf-Dispatch, ALLE AUS ohne FAIL, `shutdown_can_nodes`).
    Übrige Prüfskripte grün (`check_network_share`, `check_control_tab`, `check_dashboard_detach`,
    `check_device_reset`, `check_unit_mso`, `check_scope_api`), Kacheln im Offscreen-Rendering angesehen.
  - **Hardware-verifiziert (2026-10-22, BS-1.8, App/Treiber 0.22.0 aus dem Quellstand, CANcaseXL Kanal 2 =
    `vector:59177:1`, 500 kbit/s, Zellabgriff J19 unbelegt, mit dem Nutzer am Gerät):**
    - `check_battsim.py --hardware` (nur lesen) und `--remote --volts 3.7` grün: Status 0x120 kommt, Fernsteuerung,
      Sollwert, Ausgang ein/aus, Zelle 5 aus (≈ 0,03 V, Multimeter 0,028 V), alle 14 Zellen folgen innerhalb 0,5 s;
      Zellstatus roh 1 = aus, 0 = ein bestätigt. Neue Option `--hold <s>` hält jede Stufe zum Ablesen am Multimeter
      (nur Prüfskript, Treiber unverändert, daher keine Versionsänderung).
    - **FAIL-Verhalten:** Senden hart abgebrochen (RUN, Ausgang ein) → FAIL nach **5,16 s**, alle Zellen < 1 V nach
      5,36 s (Modell 4,5–6 s); „FAIL zurücksetzen“ (`MODE=1`, dann `MODE=2`) führt zurück in REMOTE, Ausgang aus.
      In STOP (Fernsteuerung über die Fronttaste, nie ein 0x130) gibt es erwartungsgemäß kein FAIL (11 s beobachtet).
    - **App und MCP:** Spalte „Gerät am Bus“ mit `vector:59177:1`, Kachel erscheint, Gerät antwortet; MCP
      `list_devices`/`read_device`/`control_device` (nach Freigabe Lesen + Steuern der Kachel in den Einstellungen):
      Fernsteuerung, alle Zellen 3,7 V, Ausgang ein/aus, Zelle 5 aus und wieder ein, Fernsteuerung aus, jeweils
      gegengelesen. Das Bedienen in der Kachel selbst (Sollwert, Zelle ein/aus, FAIL zurücksetzen) hat der Nutzer
      nicht gemeldet, ist also **nicht bestätigt**.
    - **Abweichungen vom Modell:** keine am Protokoll. Gefunden: Istwerte und Ausgang je Kanal weichen ab (Soll
      3,7 V, Multimeter −15 … +40 mV, Meldung −16 … +73 mV gegen Multimeter, Zelle 13 mit festem Offset ≈ +70 mV),
      der Handbetrieb startet mit dem zuletzt gesetzten Sollwert, einmal blieb Zelle 5 nach „Alle ein“ aus
      (nicht reproduzierbar), das Kachelfeld „Fernsteuerung“ zeigt die Anforderung, nicht den Gerätezustand.
      Details und Reset-/Einschaltpulse am Zellabgriff: Workspace `BatterieSimulator`, `doc/can-verhalten.md` (letzter
      Abschnitt) und die Hardware-Analysen. Treiber-README entsprechend ergänzt.
    - **Gefunden, nicht behoben:** BUGS_OFFEN #38 (Poll-Zyklus der App ≈ 1,3 s statt 100 ms, CAN-Zähler springt um
      32, Zustand kommt mit ≈ 1 s Verzögerung). Das Senden an den Simulator läuft im eigenen Thread und ist nicht betroffen,
      der Empfang (Istwerte, Online-Erkennung mit 1 s Timeout) läuft im Poll und geht dadurch nach.
- **Oszilloskop UNI-T MSO1000HD (MSO1154HD-S) über SCPI/LAN (0.21.0, Nutzerwunsch „analog zum
  PicoScope“).** **Nur gegen den Simulator verifiziert -- das Gerät ist noch nicht da;
  Hardware-Prüfung steht aus.** Grundlage: UNI-T MSO1000HD Programming Manual V1.0.
  - **Treiber** `device-driver/unit_mso1000hd/`: `driver.py` (SCPI über pyvisa, LAN per
    VXI-11 mit dem reinen Python-Backend pyvisa-py -- kein NI-VISA nötig, auch nicht in der
    `.exe`; USB nur mit NI-VISA), `mock.py` (das *Gerät* auf SCPI-Ebene nachgebildet, der echte
    Treiber- und Adaptercode läuft im Simulationsmodus mit), `guard.py` (Erkennung und
    Erfassungen fallen sich nicht ins Wort), `README.md` mit allen Annahmen.
  - **scope_api-Adapter** `scope_api/unit_mso_adapter.py`: herstellerneutrale Anfrage → Kanäle
    (1-2-5 V/div, Tastkopf, analoger Offset), Zeitbasis (10 Teilungen, Speichertiefe 25K…5M nach
    gewünschter Auflösung über das ganze Fenster), Pre-Trigger über `TIMebase:OFFSet`,
    Flankentrigger als Einzelerfassung mit Status-Polling (auto/none per `TRIGger:FORCe`,
    single mit `trigger_timeout`), Rücklesen der tatsächlichen Einstellungen, Daten als ASCII in
    Volt. Kanäle `CH1`…`CH4`, 12 bit, Bandbreite aus dem Modellnamen.
  - **LabControl:** neue Geräteart `scpiscope` (ID `scpiscope:<IP>`). Einstellungen → Geräte →
    „Oszilloskope im Netzwerk (SCPI)“: Adressen eintragen; der DeviceWorker prüft sie alle 10 s
    per `*IDN?` in einem eigenen Thread (eine nicht erreichbare Adresse friert den Poll-Zyklus
    nicht ein). Dashboard- und Control-Kachel wie beim PicoScope, ohne Start-Knopf;
    `ScopeService` bedient beide Gerätearten, damit gehen Häkchen „Messen“, Netzwerk-Endpunkte
    und alle MCP-Werkzeuge (`list_scopes`, `acquire`, `plot_capture`, …) unverändert. Im
    Simulationsmodus zusätzlich `scpiscope:SIM`. Testablauf-Aktionen (wie `PICO_VPP`) gibt es für
    dieses Gerät noch nicht.
  - **Abhängigkeiten:** `pyvisa>=1.14`, `pyvisa-py>=0.7` in `requirements.txt`;
    `LabControl.spec` bindet `pyvisa_py` als hiddenimport ein (pyvisa lädt sein Backend nur über
    den Modulnamen, dieselbe Falle wie bei python-can).
  - Nebenbei: in der Oszilloskop-Control-Kachel bricht die Zeile „Modell (Seriennummer)“ jetzt um
    -- die lange MSO-Bezeichnung zog sonst die Zellbreite des ganzen Rasters hoch (3 → 2 Spalten,
    von `check_control_tab.py` gefunden).
  - Doku: Treiber-README, `scope_api/README.md`, Root-README, `NEUEN_TREIBER_ANLEGEN.md`
    (Vorlage für Netzwerkgeräte), Benutzerhandbuch DE/EN, MCP-Anweisungen (Kanalnamen).
  - **Verifiziert nur im Simulationsmodus:** neues `tools/check_unit_mso.py` grün (Modell/
    Adressen, Erfassungen über Treiber + Adapter: Rechteck/Sinus/Offset-Welligkeit, Pre-Trigger,
    steigende/fallende Flanke, auto/none/single, Fehlerfälle, hängendes Gerät; Weg über
    `ScopeService` wie bei Netzwerk/MCP); übrige Prüfskripte grün (`check_scope_api`,
    `check_network_share`, `check_dashboard_detach`, `check_device_reset`, `check_control_tab`).
    **Offen, sobald das Gerät da ist:** `check_unit_mso.py --hardware --address <IP>
    --signal-ch1 rechteck:1000:3` (Vorzeichen von `CHANnel:OFFSet`/`TIMebase:OFFSet`, Bezug von
    `SCALe` auf den Tastkopf, RAW-Speicher = Bildschirmfenster, Statusfolge nach `RUN`,
    Übertragungsdauer ASCII), Erkennung in der App, `.exe`-Build mit pyvisa-py.
- **Control-Reiter: Oszilloskop-Kachel, abgesetzte Preset-Leiste, Anordnen wie im Dashboard
  (0.20.0, Nutzerwunsch).**
  - **Oszilloskop-Kachel** (`control_tab.PicoscopeControlGroup`). Konzeptlücke: Name und
    Panel-Farbe lassen sich nur im Control-Reiter setzen, das PicoScope hatte dort aber keine
    Kachel (`on_device_known` brach für `picoscope` bewusst ab). Jetzt: Stift (umbenennen) und
    Farbkreis wie bei allen Geräten -- beides wirkt auch auf die Dashboard-Kachel und die
    Statusleiste --, dazu Status, Typ mit Seriennummer, letzte Erfassung über Netzwerk/MCP und die
    Knöpfe „PicoScope 7 öffnen“ (trennt vorher, wie auf der Dashboard-Kachel), „Trennen“ (nur bei
    MCP-Verbindung) und „Kurve“. Keine Kanal-/Trigger-Einstellungen (Grundsatz unverändert), kein
    Preset-Zustand. Kachelgröße „small“. `DashboardWidget._on_picoscope_launch_requested` heißt
    jetzt `launch_picoscope`, weil beide Kacheln es nutzen.
  - **Preset-Leiste** als eigener Kasten mit Überschrift „Presets“ und Hinweis „alle Geräte auf
    einmal“ (Fläche `surface_alt`, Rahmen, links bündig mit dem Kachelraster, vertikal fest). Vorher
    standen die fünf Knöpfe ohne Trennung direkt über den Geräte-Kacheln.
  - **Drag & Drop wie im Dashboard.** Ziehen an der Titelzeile gab es schon, aber ohne Vorschau und
    mit der alten Zielberechnung, die gegen eine Anordnung *ohne* die gezogene Kachel rechnete
    (im Dashboard als BUGS_OFFEN.md #30 behoben). Jetzt übernommen: die Kachel bleibt beim Ziehen
    unsichtbar an ihrem Platz, die übrigen rücken live zur Seite und gleiten dorthin, Loslassen
    übernimmt genau die Vorschau (kein Nachspringen), Abbrechen/Escape stellt den alten Stand her.
    Die Zellen werden aus Basiszelle und Abstand gerechnet statt über `QGridLayout.cellRect()`,
    das direkt nach einem Relayout veraltete Werte lieferte (nachgemessen). Getrennte Geräte
    behalten ihren Platz in der gespeicherten Reihenfolge. `rect_distance` liegt jetzt in
    `tile_grid.py` (von Dashboard und Control-Reiter genutzt).

### Behoben
- **Control-Reiter: Kacheln lagen übereinander oben links (0.20.0).** Beim Prüfen gefunden: eine
  neue Sektion hatte noch kein Eltern-Widget, wurde beim Verbinden kurz ein eigenes Fenster und
  beim Einsetzen ins Raster umgehängt -- was sie wieder versteckte, bis Qt sie verzögert erneut
  zeigte. Lief dazwischen schon das nächste Relayout (mehrere Geräte verbinden kurz
  nacheinander; im Simulationsmodus immer), fiel sie aus dem Raster und lag sichtbar, aber
  ungelayoutet über den anderen. Jetzt hängt sie von Anfang an im Raster-Container.
- **„PicoScope 7 öffnen“** hatte keine englische Übersetzung.

### Verifiziert (0.20.0)
- **Im Simulationsmodus (offscreen):** neues `tools/check_control_tab.py` grün -- keine
  Überlappung nach dem Start, Oszilloskop-Kachel (Status vom Worker, Typ, Umbenennen wirkt auf
  Control- und Dashboard-Kachel und wird gespeichert, Farbe ebenso, Trennen/Kurve folgen dem
  ScopeService), Preset-Kasten (Überschrift, bündig), Drag & Drop (gezogene Kachel behält ihre
  Zelle, über der eigenen Lücke keine Änderung, Vorschau sortiert hinter die Ziel-Kachel ohne zu
  speichern, keine Überlappung in Vorschau und danach, Loslassen übernimmt die Vorschau und
  speichert, Abbrechen stellt her). Das eigentliche Ziehen mit der Maus (`QDrag.exec`) geht
  offscreen nicht -- geprüft sind die Schritte, die Qt dabei aufruft. Bildschirmfotos angesehen.
  `check_dashboard_detach.py`, `check_device_reset.py`, `check_network_share.py` grün.
  **Noch offen:** Test durch den Nutzer (Ziehen mit der Maus, Aussehen, Umbenennen/Farbe am echten
  2204A).
- **Dashboard abdockbar (0.19.0, Nutzerwunsch).** Neuer Knopf unten rechts im Dashboard, links
  neben dem Ansicht-Umschalter: öffnet das Dashboard in einem eigenen Fenster, z. B. um es auf
  einen zweiten Bildschirm zu schieben. Das Hauptfenster zeigt es dann nicht mehr, die Reiter
  bekommen die frei gewordene Höhe. Schließen des Fensters (Kreuz oder derselbe Knopf, der jetzt
  „wieder ins Hauptfenster holen“ anzeigt) setzt es an alter Stelle unter dem Sicherheitsbanner
  wieder ein.
  - Umgehängt wird dasselbe `DashboardWidget`, nicht eine Kopie -- alle Verbindungen zu Worker,
    Einstellungen, Kachelfarben, Reihenfolge und Oszilloskop-Knöpfen laufen unverändert weiter.
  - Neues Modul `lab_gui/dashboard_window.py`. Das Fenster hat bewusst kein Eltern-Fenster: unter
    Windows bliebe es sonst immer über dem Hauptfenster und würde mit ihm minimiert; so steht es
    unabhängig auf dem zweiten Bildschirm, mit eigenem Taskleisten-Eintrag. Beim Beenden der App
    wird es mit geschlossen.
  - Position/Größe (`dashboard_window_geometry`) und der Zustand (`dashboard_detached`) stehen in
    `settings.json`: das Fenster geht beim nächsten Abdocken und nach einem Neustart wieder dort
    auf, wo es zuletzt war. Ist der zweite Bildschirm nicht mehr da, rückt Qt es auf einen
    vorhandenen.
  - Der Knopf „ALLE AUS“ bleibt in der Statusleiste des Hauptfensters.
  - **Verifiziert im Simulationsmodus (offscreen):** neues `tools/check_dashboard_detach.py`
    (Abdocken, Kachel bekommt im Fenster weiter Messwerte, kein zweites Fenster bei Doppelklick,
    Schließen per Kreuz und per Knopf, alte Lage beim erneuten Abdocken, Beenden schließt das
    Fenster mit, Neustart geht wieder abgedockt auf) grün; Bildschirmfotos beider Fenster
    angesehen. `check_network_share.py` und `check_device_reset.py` grün. **Noch offen:** Test
    durch den Nutzer an echten Bildschirmen (zweiter Monitor). **Am echten
    System bestätigt (T6, `.exe` aus der CI mit 0.20.0):** Abdocken, zweiter Bildschirm,
    Zurückholen, Lage merken und Neustart im abgedockten Zustand wie beschrieben.
- **Oszilloskope über MCP, Phase 3: Erfassungen als Bild (0.18.0, Nutzerwunsch).** Der
  Assistent kann eine Kurve jetzt ansehen statt nur Kennwerte und Hüllkurve zu lesen.
  - **`lab_gui/scope_plot.py`** zeichnet mit QPainter (keine neue Abhängigkeit -- matplotlib
    würde die `.exe` um viele MB vergrößern; deshalb in `lab_gui/` und nicht im Qt-freien
    `scope_api/`): Kopfzeile mit Trigger, Abtastintervall, Modell, ID, Uhrzeit (wird bei
    schmalen Bildern hinten gekürzt); je Kanal eine Legende mit Bereich, Kopplung, min/max,
    Vss, Effektivwert, Frequenz, ggf. „ÜBERSTEUERT“; Kanalfarben wie PicoScope 7; t = 0 am
    Trigger und Triggerpegel als Strichlinien; gemeinsame, auf die Daten skalierte
    Spannungsachse mit Raster aus der 1-2-5-Reihe; Zeitraster auf runden Werten ab t = 0 (die
    erste Fassung teilte stur in 10 und beschriftete „-512 ns“/„299 µs“). Je Pixelspalte Min
    und Max, damit kurze Spitzen sichtbar bleiben. Zahlen mit SI-Vorsilbe; 999,96 Hz wird zu
    „1.000 kHz“ statt „1000 Hz“ bzw. „0.9998 kHz“ (beides in der ersten Fassung gesehen).
  - **`GET /api/v1/captures/{cid}/plot`** (`channels`, `t_start_s`, `t_stop_s`, `width`
    400–2000, `height` 250–1200) liefert `image/png`; Freigaberegeln wie bei den Ausschnitten.
  - **MCP-Werkzeug `plot_capture`** gibt das PNG als Bildinhalt plus eine Textzeile zurück; die
    Anweisungen empfehlen es bei unerwarteten Werten, Störungen und Einschwingvorgängen.
  - **Kachel**: Zeile „Letzte Erfassung: 11:31:00 · A 3.35 Vss 1.000 kHz“ und Knopf **„Kurve“**
    (öffnet das Bild in einem Fenster), damit der Nutzer sieht, was gemessen wurde.
  - **Beim Testen gefunden:** `tr()` hat selbst einen Parameter `text` -- ein Platzhalter
    `{text}` in der Kachelzeile warf TypeError; umbenannt in `{summary}`.
  - **Nicht umgesetzt**, weil schon vorhanden: „feinere Ausschnitte in `get_capture`“ aus dem
    Plan (Zeitfenster, roh/Mittel/Min-Max gibt es seit Phase 2).
  - **Verifiziert am Mock/ohne Hardware:** `check_network_share.py` komplett grün, neu im
    Abschnitt `scopes`: PNG-Signatur, Standardgröße, Klemmen der Größe, Ausschnitt/Kanal,
    Fehlercodes, Freigabe, 405 auf POST, Kurztext-Signal; im Abschnitt `app` über den echten
    MCP-Kindprozess: 12 Werkzeuge, `plot_capture` liefert ein PNG (45 KB) samt Text, gezoomt,
    unbekannte ID als Werkzeugfehler, Kachelzeile sichtbar, „Kurve“ öffnet ein Fenster.
    Bilder mit echten Schriften gerendert und angesehen (Mock: Rechteck + Sinus, Zoom auf die
    Flanke). **Mit echten Messdaten:** die CSV der T2-Messung am 2204A gerendert -- 10 Perioden,
    reales ±1-LSB-Rauschen, im Zoom genau ein Sample in der Flanke (Auflösungsgrenze bei
    1,28 µs).
  - **Über die laufende App verifiziert (T4, 2026-09-28):** LabControl 0.18.0 mit echtem
    2204A, JDS2915 Kanal 1 (Sinus 10 kHz/5 Vss, vorgefundene Einstellung, nur eingeschaltet und
    danach wieder aus): `acquire` 10 005 Hz, 5,06 Vss, eff 1,766 V (Soll 1,768 V);
    `plot_capture` gesamt (fünf Perioden, Kanal B flach) und gezoomt auf ±5 µs (8-Bit-Stufen
    von ~39 mV, Nulldurchgang genau bei t = 0) vom Assistenten angesehen und ausgewertet. Der
    Nutzer bestätigte Kachelzeile und Knopf „Kurve“ (öffnet das Bild).
- **Behoben: Knöpfe „Kurve“ und „Trennen“ auf der Oszilloskop-Kachel verschwanden beim
  Überfahren mit der Maus (0.18.1, Nutzerfeedback).** Ursache: ihre Zeilen nutzten
  `theme.no_own_background()`, dessen nacktes `background: transparent;` auch für die Knöpfe
  darin gilt. Beim Hover werden Schrift und Symbol hell (für den Akzent-Hintergrund gedacht),
  der Hintergrund blieb aber transparent -- hell auf heller Kachel. Außerhalb des Hovers sahen
  sie nur wie flacher Text aus. Fix wie in `control_tab._row_stylesheet`: transparent per
  `QWidget`-Typ-Selektor, danach `theme.form_control_qss()`, dessen Knopfregeln gewinnen;
  bei Theme-Wechsel neu gesetzt. **Verifiziert:** Kachel gerendert (Knöpfe jetzt mit normalem
  Hintergrund und Rahmen), `check_network_share.py app i18n` grün. Den Hover selbst konnte ich
  nicht auslösen (Mausbewegung per QTest kommt in der Remote-Sitzung nicht als Hover an).
  **Am echten Gerät bestätigt (T5):** nach Neustart eine Erfassung über MCP am 2204A, der
  Nutzer fuhr über „Trennen“ und „Kurve“ -- beide bleiben sichtbar.
- **„Gerätezuordnung löschen“ zweigeteilt (0.17.0, Nutzerwunsch).** Einstellungen → Geräte hat
  jetzt zwei Knöpfe:
  - **„Nicht verbundene Geräte löschen“** (neu): vergisst nur Geräte, die gerade nicht
    verbunden sind -- Name (`DeviceRegistry.forget`), Sicherheits-Grenzwerte, Panel-Farbe und
    Netzwerk-Freigabe (neu: `Settings.forget_device_settings`, meldet nur tatsächlich
    Geändertes) sowie Kachel, Control-Sektion, Einstellungs-Sektionen, Statuszeilen-Eintrag
    und Testablauf-Auswahl (`_forget_device`, derselbe Weg wie beim bisherigen Knopf).
    Verbundene Geräte behalten Namen, Grenzwerte, Farbe und Freigabe. Die Statuszeile meldet
    die Anzahl bzw. „Keine nicht verbundenen Geräte vorhanden“.
  - **„Alle Geräte löschen“**: der bisherige Knopf „Gerätezuordnung löschen“, Verhalten
    unverändert (mit aktivierten Panel-Farben bekommt ein verbundenes Gerät danach wie bisher
    sofort automatisch die nächste freie Farbe).
  - Beide mit Rückfrage; Handbuch (DE/EN) und Übersetzungen nachgezogen.
  - **Verifiziert am Mock/ohne Hardware:** neues `tools/check_device_reset.py` (ganze App im
    Simulationsmodus mit umgelenkten Einstellungen: zwei bekannte, nicht verbundene Geräte
    werden samt Einstellungen und Kacheln entfernt, das verbundene simulierte Netzteil behält
    alles; zweiter Klick ohne Offline-Geräte löscht nichts; „Alle Geräte löschen“ unverändert),
    `check_network_share.py settings i18n` grün, Reiter offscreen gerendert. Nicht an der
    laufenden App mit echten Geräten geklickt.
- **Oszilloskope über MCP, Phase 2: Scope-Dienst, Netzwerk-Endpunkte, Häkchen „Messen“,
  MCP-Werkzeuge (0.16.0, Nutzerwunsch).** Ab jetzt kann ein KI-Assistent über den MCP-Server
  mit dem PicoScope messen. Entscheidungen E1–E3 vom 2026-09-28 umgesetzt.
  - **`lab_gui/scope_service.py`**: alle DLL-Aufrufe für Netzwerk/MCP laufen in **einem
    eigenen Thread**, nicht im DeviceWorker (dessen Poll-Zyklus würde einfrieren) und nicht
    wechselnd in den Server-Threads. Die Verbindung bleibt nach einer Erfassung offen und wird
    **60 s nach der letzten** getrennt (E2). Am 2204A gemessen: erste Erfassung 3,6 s,
    jede weitere **0,05 s** statt erneut ~4,5 s mit Relaisklicken.
  - **Exklusives Handle zwischen DeviceWorker und Scope-Dienst**: neuer Wächter
    `picoscope2000/guard.py`. Die vier Stellen, an denen der Worker das echte Gerät öffnet oder
    schließt (Erkennung, Test-Session öffnen/schließen, Einzelaktion ohne Session), fragen ihn
    ohne Warten an; die Pause nach dem Schließen (2 s) gilt jetzt für beide. Hält der
    Scope-Dienst das Gerät, meldet die Erkennung den Zustand „mcp“ statt fälschlich „belegt“.
  - **Testablauf hat Vorrang**: `_on_run_requested` ruft vor dem Öffnen der Test-Session
    `ScopeService.begin_test()` -- keine neuen Erfassungen, eine laufende wird abgewartet
    (höchstens 45 s, blockiert so lange den GUI-Thread), dann getrennt. Nach Laufende wieder
    frei. Erfassungen während des Laufs → 409 `scope_in_test_run`.
  - **Endpunkte** in `share_api.py` (weiter Qt-frei, Dienst als Parameter wie der Executor):
    `GET /api/v1/scopes`, `GET /api/v1/scopes/{id}[/capabilities]`,
    `POST /api/v1/scopes/{id}/acquire|release`, `GET /api/v1/captures/{cid}`,
    `POST /api/v1/captures/{cid}/measure`. Fehlercodes aus `scope_api` mit passendem HTTP-Status
    (400/404/409/429/502/504). Jede Erfassung und jedes Trennen steht mit Aufrufer im
    `labdash.log`.
  - **Freigabe „Messen“ (E1)**: eigenes Häkchen je Oszilloskop in Einstellungen → Netzwerk
    (Tabelle hat jetzt eine Spalte „Messen“ und eine Zeile für das Oszilloskop). Braucht Token
    und „Lesen“, aber **nicht** den Hauptschalter -- ein Oszilloskop schaltet nichts. Wie bei
    „Steuern“ an die Geräteart gebunden, auch beim Laden einer von Hand editierten
    `settings.json`. Erfassungen eines nicht (mehr) freigegebenen Oszilloskops sind auch über
    ihre ID nicht erreichbar (404).
  - **Kachel**: Zustand „Verbunden (MCP)“ und Knopf **„Trennen“**; „PicoScope 7 öffnen“ trennt
    vorher, sonst könnte die App das Gerät nicht öffnen.
  - **MCP-Server**: sechs neue Werkzeuge `list_scopes`, `get_scope_capabilities`, `acquire`,
    `get_capture`, `measure`, `release_scope`, Hinweise zu allen neuen Fehlercodes, 60 s
    Wartezeit für Oszilloskop-Aufrufe (Trigger bis 30 s + Öffnen). Die Anweisungen sagen dem
    Assistenten, vor der ersten Messung an einem neuen Messpunkt nach Tastkopf und Pegel zu
    fragen und nach einer Messreihe zu trennen. `plot_capture` (Bild) folgt in Phase 3.
  - **Erfassungen** liegen zusätzlich als CSV in `captures/` neben der App (E3, in
    `.gitignore`).
  - **Verifiziert am Mock/ohne Hardware:** `tools/check_network_share.py` mit neuem Abschnitt
    `scopes` (46 Prüfungen: Freigabe, Token, Methoden, alle Fehlercodes, Testablauf-Vorrang,
    Beschäftigt, Abstecken, Trennen, Leerlauf-Trennung) und erweitertem Abschnitt `app` (echte
    App im Simulationsmodus, echter MCP-Kindprozess: elf Werkzeuge, Erfassung 1 kHz/50 %,
    Fehler mit Hinweis, Kachel wieder „frei“ nach dem Trennen, Protokoll). Alle übrigen
    Abschnitte unverändert grün; die Freigabe eines Geräts enthält jetzt `"measure"`.
  - **An echter Hardware (2204A) verifiziert** (2026-09-28, Scope-Dienst ohne App, Sinus
    10 kHz/5 Vss vom JDS2915 an A): Erfassung 10 000 Hz/5,06 Vss, Wächter hält das Handle
    und weist den Worker ab, Trennen gibt frei, erneutes Öffnen nach der Pause, Übergabe an eine
    Test-Session (`begin_test` 1,0 s, danach PICO_VPP-Pfad 5020 mV, MCP währenddessen
    `scope_in_test_run`, danach wieder frei), nach Beenden direkt öffenbar.
  - **Ganzer Weg über die laufende App und Claude Code verifiziert (T2, 2026-09-28):**
    LabControl 0.16.0 aus dem Repo, „Messen“ angehakt, MCP-Server in Claude Code neu verbunden.
    `list_scopes` → `picoscope:default` messbar; `acquire` ohne Signal: Rauschschwelle greift
    an beiden offenen Eingängen, auto-Modus meldet „kein Trigger“; JDS2915 Kanal 1 über MCP
    auf Rechteck 1 kHz 0…3,3 V: `single` bei 1,65 V/20 % → **1000,04 Hz, Tastgrad 50,01 %,
    3,302 V, 20 Flanken**, keine Warnungen; `get_capture` um den Trigger (roh, Flanke direkt
    nach t = 0), `measure` im Fenster 0–2,5 ms (5 Flanken), CSV mit 7813 Samples lesbar;
    Kachel/LiveState „mcp“, nach `release_scope` wieder „free“. Generator danach auf den
    vorgefundenen Stand (beide Ausgänge aus, Kanal 1 Sinus 10 kHz 5 V) und zurückgelesen.
  - **Dabei aufgefallen:** die Repo-Version nutzt `lab_gui/settings.json` mit **eigenem
    Token** -- der MCP-Server hatte den der `.exe` und bekam beim Erfassen 401 (Lesen geht
    tokenfrei, deshalb fiel es erst dort auf). Behoben durch Eintragen des Tokens der
    Repo-Version in die MCP-Konfiguration; beim Wechsel zurück zur `.exe` Token angleichen.
  - **„PicoScope 7 öffnen“ während einer MCP-Verbindung verifiziert (T3, 2026-09-28):** nach
    einer Erfassung zeigte die Kachel „Verbunden (MCP)“; Klick durch den Nutzer → LabControl
    trennt (Zustand über MCP danach `idle`), PicoScope 7 startet und findet das 2204A. Solange
    PicoScope 7 offen ist, lehnt `acquire` mit **409 `scope_busy_external`** und Hinweis ab,
    ohne etwas belegt zurückzulassen (Zustand bleibt `idle`). Den Knopf „Trennen“ hat der
    Nutzer dabei nicht gesondert geprüft. **Noch offen:** die gebaute `.exe`.
- **Oszilloskope über MCP, Phase 1: herstellerneutrale Schicht `scope_api/` (0.15.0,
  Nutzerwunsch).** Ziel: der KI-Assistent misst und wertet über den MCP-Server mit dem
  PicoScope 2204A aus, und ein zweites Oszilloskop (entschieden: SCPI-Tischgerät per LAN)
  braucht später nur einen weiteren Adapter. Plan und Entscheidungen E1–E7 vom 2026-09-28:
  <https://claude.ai/artifact/PbSiAExdmfT1kjTkVpnStc>. **Noch nicht über die App erreichbar**
  -- Scope-Thread, Endpunkte in `share_api`, Freigabe „Messen“ und MCP-Werkzeuge sind Phase 2.
  - **Bibliothekswahl:** das 2204A bleibt bei `picosdk-python-wrappers` (bereits im Einsatz,
    deckt `ps2000` samt Trigger, Streaming und Signalgenerator ab). `pyPicoSDK` (Pico, v1.7.5)
    kann nur ps6000a/psospa/ps5000a (6000E, 3000E/5000E, 5000D) und kommt für das 2204A nicht
    in Frage; seine Form (Abtastrate statt Timebase-Index, Schwelle in mV) war aber Vorbild.
  - **`scope_api/base.py`**: `Capabilities` (Kanäle, Bereiche, Speicher, Triggerarten, ...),
    `AcquireRequest` mit vollständiger Prüfung von JSON-Eingaben, `Capture`, `ScopeError` mit
    stabilen Codes. Alles in V/s/Hz; jede Anfrage trägt die komplette Einstellung
    (zustandslos), zurück kommen die **tatsächlich** eingestellten Werte.
  - **`scope_api/analysis.py`**: Kennwerte im Host statt in der Mess-Engine des Geräts, damit
    beide Scopes dieselben Zahlen liefern: Pegel, Frequenz/Periode, Tastgrad, 10–90-%-Anstieg
    und -Abfall, Über-/Unterschwingen, Flankenzahl, dazu Min/Max-Hüllkurve (kurze Spitzen
    bleiben erhalten) und ein kompakter Bericht (Hüllkurve max. 200 Paare, 2-Kanal-Bericht
    ~10 KB statt ~100 KB Rohwerte).
  - **`scope_api/store.py`**: Erfassungen mit `capture_id`, die letzten 50 im Speicher, jede
    als CSV (Entscheidung E3: Datei **und** HTTP-Abruf). Ausschnitte (roh/Mittel/Min-Max)
    und Neuauswertung im Zeitfenster ohne neue Messung.
  - **`scope_api/pico2000_adapter.py`** + Treiber: `picoscope2000` kann jetzt beide Kanäle
    gleichzeitig, AC/DC und einen **echten Flanken-Trigger** mit Pre-Trigger
    (`configure_channels`/`get_timebase`/`run_block_raw`). Das Warten ist begrenzt (danach
    `ps2000_stop`), anders als die Endlosschleife in `capture_block()`. `capture_block()`/
    `measure()` und damit `PICO_*` im Testablauf sind **unverändert**; die Umstellung auf
    `SCOPE_*` ist Phase 4 (E6). Zeitbasis und Speicher fragt der Adapter beim Gerät ab
    (`ps2000_get_timebase`) statt eine Tabelle zu pflegen.
  - **Mock** mit synthetischen, triggerbaren Signalen (Rechteck mit endlichen Flanken, Sinus,
    Konstante, Rauschen, Übersteuerung, AC-Kopplung). `triggered` im auto-Modus wird am
    Signal abgelesen, weil die ps2000-API nicht meldet, ob getriggert oder nach Timeout frei
    erfasst wurde.
  - **An der Hardware gefunden und behoben:** offene Eingänge lieferten aus dem Rauschen
    Fantasie-Frequenzen (15 kHz / 620 kHz). Neu: **Rauschschwelle** (unter 2 % des Bereichs
    keine Flankenauswertung, mit Hinweis „kleineren Bereich wählen“) und **rauschabhängige
    Hysterese** (10 % des Hubs, bei Rauschen bis 3 σ, höchstens 40 %).
  - **`numpy`** steht jetzt direkt in `requirements.txt` (kam bisher nur über `asammdf`).
  - **Verifiziert am Mock/ohne Hardware:** `tools/check_scope_api.py` -- Auswertung gegen
    rechnerisch bekannte Signale (Frequenz, Tastgrad, Anstiegszeit, Effektivwert, Rauschen,
    Zeitfenster, Hüllkurve), Prüfung der Anfragen, Adapter über den Mock (Bereichswahl,
    Tastkopf 10:1, Zeitbasiswahl 10 ms/2 Kanäle → 2,56 µs/3907 Samples, Triggerlage und
    -richtung, Übersteuerung, alle Fehlercodes), Speicher/CSV/Verdrängung. Import von
    `device_worker` und der alte Mock-Pfad (`measure()`) unverändert.
  - **An echter Hardware (2204A, GP816/090) verifiziert** (2026-09-28, **ohne Signal an den
    Eingängen**): Öffnen und Fähigkeiten, freilaufend mit 2 Kanälen (1 ms → 320 ns/3125
    Samples, vom Gerät gewählt), 1 Kanal mit 10 ns, `single` ohne Signal → `trigger_timeout`
    samt Abbruch per `ps2000_stop`, `auto` ohne Trigger erfasst trotzdem, Rauschschwelle an
    offenen Eingängen.
  - **Mit bekanntem Signal verifiziert (T1, 2026-09-28):** Funktionsgenerator JDS2915 (`fg:COM14`)
    Kanal 1 per BNC an Scope-Kanal A, über den MCP-Server eingestellt. Vorher-Messung ohne
    Eingriff (Sinus 10 kHz / 5 Vss vom Nutzer eingestellt): 10 000 Hz, 5,02 Vss, Effektivwert
    1,760 V (Soll 1,768 V). Rechteck 1 kHz 0…3,3 V: `single` steigend bei 1,65 V mit 20 %
    Pre-Trigger → Flanke genau am erwarteten Index, **1000,04 Hz, Tastgrad 49,99 %, oberer
    Pegel 3,302 V**; 50 % Pre-Trigger mit 10 ns → Flanke genau in der Mitte (Index 1000).
    Danach Kanal 1 auf den vorgefundenen Stand zurückgestellt (Sinus 10 kHz, 5 V, Ausgang an --
    nicht wie angekündigt ausgeschaltet, weil er vorher an war), per Zurücklesen und
    Scope-Messung bestätigt; Kanal 2 nicht angefasst.
  - **Dabei gefunden und behoben:** bei grobem Abtastintervall meldete `rise_time` das Intervall
    statt der Flanke (1,15 µs bei 1,28 µs Intervall). Anstiegs-/Abfallzeiten unter 2
    Abtastintervallen werden jetzt nicht mehr ausgegeben, sondern mit Hinweis auf ein feineres
    Intervall. **Grenze des 2204A:** die Generatorflanke ist ~2,2 Samples bei 10 ns (~22 ns,
    von Hand aus den Rohwerten nachgerechnet) und damit genau an der Auflösungsgrenze -- je
    nach Lage zwischen den Samples kommt ein Wert oder der Hinweis. Schnellere Flanken als
    ~20–40 ns lassen sich mit dem 2204A nicht messen.
- **Funktionsgenerator JDS2915 (JDS66xx-Protokoll) als neue Geräteart `fg` (0.14.0,
  Nutzerwunsch).** Treiber, Mock, Dashboard-Kachel, Steuerungs-Sektion, Testablauf-Aktionen,
  Fernsteuerung/MCP und ALLE AUS. Grundlage ist das Joy-IT-Dokument
  „JT-JDS6600-Communication-protocol“ (2024-04-23); das JDS2915 nutzt dieselben Register.
  - **Treiber** `jds66xx/` (`driver.py`, `mock.py`, `README.md`): Werte in SI-Einheiten, die
    Gerätekodierung (0,01 Hz, mV, 0,01 V mit Nullpunkt 1000, 0,1 %, 0,1 °) bleibt in der
    Datei. Wertebereiche werden **vor** dem Senden geprüft (`FunctionGeneratorValueError`,
    Verbindung bleibt); Timeout/Fehlantwort sind `FunctionGeneratorError` (Verbindung tot).
    Der Mock nutzt dieselben Prüfungen.
  - **Erkennung über CH340 (`1A86:7523`) ist nicht eindeutig** -- dieselbe VID/PID trägt auch
    ein fremdes Board dieses Rechners (Konsole, antwortet mit `error`). Deshalb gilt ein Port
    erst nach Handshake (`:r21=.` muss `:r21=<Zahl>.` liefern) als Generator. Ein
    durchgefallener Port wird nur alle 30 s erneut angesprochen (`FG_REPROBE_INTERVAL_S`).
    Folge: ein erst später eingeschalteter Generator wird bis zu 30 s später erkannt.
  - **Verbinden ändert nichts am Gerät** (anders als das Netzteil): der Zustand wird
    zurückgelesen und angezeigt. Ein Poll alle 2 s (`FG_POLL_INTERVAL_MS`) erkennt Eingriffe am
    Gerät; nach jedem eigenen Schreibbefehl wird sofort neu gelesen.
  - **Steuerung**: je Kanal Form, Frequenz, Amplitude (Spitze-Spitze, Leerlauf), Offset,
    Tastverhältnis, Ausgang; Phase einmal (Kanal 2 zu 1). Preset-Leiste unterstützt den
    Generator. ALLE AUS schaltet beide Ausgänge ab, die Signalparameter bleiben.
  - **Testablauf**: `FG_FREQ/AMPL/OFFS/DUTY/PHASE`, `FG_WAVE_SINE/SQUARE/PULSE/TRIANGLE/DC`,
    `FG_OUT_ON/OFF`; Kanal im generischen Kanal-Slot wie beim microHIL. **Bewusst nicht
    umgesetzt:** weitere Wellenformen (Rauschen, Arbiträr, ...) im Testablauf, Verlaufs-
    Diagramme für Frequenz/Amplitude, Sicherheits-Grenzwerte (ein Generator hat keine
    Messwerte für den Watchdog), Frequenz-Multiplikatoren mHz/µHz beim Schreiben.
  - **Fernsteuerung/MCP**: `fg` ist steuerbar (Allowlist in `remote_actions.py`, Bereiche
    identisch zum Testeditor, vom Prüfskript verglichen).
  - **Verifiziert am Mock/ohne Hardware:** `tools/check_jds66xx.py` (Kodierung gegen eine
    Nachbildung der Registerbank, Handshake gegen Konsole/Echo/stumme Ports, Ablehnung
    ungültiger Werte), Offscreen-GUI im Simulationsmodus (Kachel, Sektion, Bedienung,
    Testablauf-Aktionen, ALLE AUS, LiveState, Testeditor-Zeile) sowie
    `tools/check_network_share.py` unverändert grün.
  - **An echter Hardware (JDS2915) verifiziert** (2026-09-25, nichts an den Ausgängen
    angeschlossen): Handshake, Modell/Seriennummer, Lesen des Vollzustands (~47 ms, der
    2-s-Poll ist also unkritisch), Schreiben und exaktes Zurücklesen von Frequenz (0,01 Hz bis
    15 MHz), Amplitude, Offset (auch negativ), Tastverhältnis, Phase, Wellenform und Ausgang je
    Kanal (Kanal 1 schalten lässt Kanal 2 unberührt), Ablehnung eines ungültigen Werts ohne
    Verbindungsabbruch, sowie über den `DeviceWorker` Erkennung als `fg:COM11`, alle
    Testablauf-Aktionen und ALLE AUS. Der Ausgangszustand wurde danach wiederhergestellt.
  - **An der Hardware gefunden:** die Amplitude ist **frequenzabhängig begrenzt** -- bis 5 MHz
    wurden 20 V angenommen, bei 15 MHz klemmt das Gerät still auf 10 V (Sinus und Rechteck).
    Die Anzeige zeigt deshalb den zurückgelesenen Wert. Eine Klemmung der *Frequenz* je
    Wellenform gab es bis 15 MHz nicht (Annahme im README war falsch, korrigiert).
    **Noch offen:** Signal am Ausgang mit dem Oszilloskop nachgemessen, Erkennung nach dem
    Einschalten (bis 30 s), gebaute `.exe`.
  - **Prüfskript gegen echte Generatoren gesichert:** `tools/check_network_share.py` schließt
    die App mit ALLE AUS; ein angeschlossener Generator wurde dabei mit abgeschaltet
    (Ausgänge aus, Parameter unverändert). Der Abschnitt `app` schaltet die Erkennung des
    Generators jetzt ab.
- **Lokaler Zugriff braucht den Hauptschalter der Fernsteuerung nicht (0.13.0,
  Nutzerwunsch).** Der Hauptschalter „Fernsteuerung aktiv" mit Zeitlimit galt für
  *alle* schreibenden Zugriffe, auch für Programme auf demselben Rechner -- also auch
  für den MCP-Server, der über `127.0.0.1` kommt. Neue Einstellung „Zugriffe von diesem
  PC brauchen den Hauptschalter nicht" (`share_local_bypass`, **Standard: an**) im
  Netzwerk-Reiter. **Folge, bewusst:** ein lokaler Assistent kann dann ohne Zeitfenster
  steuern. Wer das nicht will, nimmt den Haken heraus.
  - **Was entfällt, was bleibt:** entfällt nur der Hauptschalter samt Zeitlimit. Token,
    „Steuern" je Gerät, Sperre bei Testlauf und Sicherheitsabschaltung, Wertebereich,
    Sicherheits-Grenzwerte, Nennwerte, Drosselung und die Allowlist gelten für lokale
    Aufrufer unverändert; ALLE AUS ging ohnehin immer.
  - **„Lokal" wird an der Verbindung erkannt** (`share_server._is_local`): Loopback,
    oder Quelladresse gleich lokaler Zieladresse der Verbindung -- Letzteres deckt einen
    Aufrufer ab, der die LAN-Adresse des eigenen Rechners benutzt. Ein Rechner im Netz
    kann beides nicht erzeugen. Bewusst nicht an einem Header o.ä. festgemacht, den der
    Aufrufer selbst setzen könnte.
  - **Wirkt an beiden Prüfstellen:** im Server-Thread (`share_api.remote_effective`) und
    in der zweiten Prüfung im GUI-Thread (`main_window._on_share_action`, liest die
    Einstellung frisch). `dispatch(..., local=)` legt das Flag in den Schnappschuss, so
    dass keine Funktionssignatur im Lesepfad geändert werden musste.
  - **API:** `GET /api/v1/status` -> `remote_control` bekommt `effective` (gilt die
    Freigabe für *diesen* Aufrufer), `local` und `local_bypass`; `active`/`remaining_s`
    betreffen weiter nur den Hauptschalter. Clients sollen sich nach `effective`
    richten -- der MCP-Server und sein Selbsttest tun das jetzt. Die Kachel-Antwort
    (`control_available`/`control_blocked`) ist ebenfalls aufruferabhängig. Im Protokoll
    steht `127.0.0.1 (lokal)`.
  - **Prüfskript sicher gegen echte Hardware:** der Simulationsmodus sucht trotzdem an
    den COM-Ports nach echten Geräten, und ein Test, der beim Schließen ALLE AUS
    auslöst, hätte sie erreicht -- gefährlich, sobald an ihnen ein Aufbau hängt. Der
    Abschnitt `app` schaltet die Erkennung jetzt ab und prüft, dass nur
    Simulationsgeräte vorkommen. 291 Prüfungen (vorher 230).
  - **Verifiziert am Mock** (nur Simulationsgeräte): reine Logik (lokal/fremd, Ausnahme
    an/aus, alle bleibenden Sperren), Erkennung an einem echten Socket, Einstellung und
    Persistenz, sowie die ganze App über die volle Kette inkl. Sperre bei veraltetem
    Schnappschuss. **Noch offen:** Verifikation an echter Hardware und in der gebauten
    `.exe`.
- **Fernsteuerung über das Netzwerk und MCP-Server für KI-Assistenten (0.12.0).**
  Die Netzwerk-Freigabe kann jetzt auch **schreiben**: Sollwerte setzen,
  Ausgänge und Relais schalten, alles abschalten -- gedacht für einen
  KI-Assistenten (Claude Code) oder eine eigene App. Weil dabei reale Hardware
  bewegt wird, ist der Schreibweg strenger als der Lesezugriff und hat mehrere
  voneinander unabhängige Sperren.
  - **Bedingungen, alle nötig** (`share_api.py`, Reihenfolge = Reihenfolge der
    Abweisungen): (1) **Token**, immer und nur als `Authorization`-Header, nie
    als `?token=` -- URLs landen in Logs und Verläufen, und ein Header erzwingt
    bei Webseiten einen CORS-Preflight, den der Server nie beantwortet; auch bei
    tokenfreiem Lesen. (2) Kachel sichtbar, sonst 404 (ununterscheidbar von
    „gibt es nicht"). (3) **„Steuern"** beim Gerät angehakt, sonst 403. (4)
    **Hauptschalter „Fernsteuerung aktiv"** an, sonst 403. (5) Kein Testlauf und
    keine Sicherheitsabschaltung, sonst 409 -- Lesen bleibt möglich. (6) Gerät
    online, sonst 409. (7) Aktion, Wert und Kanal gültig, sonst 400. (8) Sollwert
    **nicht über einem aktiven Sicherheits-Grenzwert** des Geräts, sonst 400 --
    der Watchdog löst erst bei einer *Messung* darüber aus, ein Sollwert darüber
    würde also erst angelegt und dann abgeschaltet.
  - **Hauptschalter mit Zeitlimit.** Nach jedem Programmstart aus, nicht in
    `settings.json` gespeichert, schaltet sich nach einstellbarer Zeit
    (`share_control_timeout_min`, Standard 60, 1-480) selbst wieder ab. Als
    *Ablaufzeit auf der monotonen Uhr* in `LiveState` abgelegt statt als Flag:
    die Freigabe erlischt dann von selbst, der Server-Thread vergleicht bei jeder
    Anfrage gegen die Uhr, auch wenn im GUI-Thread nichts mehr läuft. Solange er
    an ist, zeigt die Statuszeile einen orangefarbenen Hinweis mit Restzeit. Beim
    Ablauf bleiben die Geräte in ihrem Zustand. Nur der Nutzer kann ihn
    einschalten; die API hat dafür bewusst keinen Weg.
  - **ALLE AUS ist die einzige Ausnahme** (`POST /api/v1/all-off`): verlangt nur
    den Token und geht auch bei ausgeschaltetem Hauptschalter, laufendem
    Testlauf und nach einer Sicherheitsabschaltung -- die Richtung, in der nichts
    kaputtgehen kann. Läuft über `_safe_stop`, also wie der Knopf.
  - **Aktions-Allowlist** (`lab_gui/remote_actions.py`, Qt-frei): Last (`CURR`,
    `VOLT`, `RES`, `POW`, `OUT_ON/OFF`), Netzteil (`PSU_VOLT`, `PSU_CURR`,
    `PSU_OUT_ON/OFF`), microHIL (`HIL_OUT_*`, `HIL_RELAY_*`, `HIL_AOUT`).
    **Nicht** fernsteuerbar: CAN-Frames senden, PicoScope, Arbiträrsignal --
    auch dann nicht, wenn `share_devices` von Hand editiert wird
    (`Settings._control_allowed` und `share_api._controllable` sichern doppelt).
    Wertebereiche wie `testcase_model.ACTION_VALUE_RANGE`; ein Prüfskript-Abschnitt
    vergleicht beide Kataloge Eintrag für Eintrag, weil `testcase_model` über
    `i18n` Qt importiert und hier nicht importiert werden darf.
  - **Antwort des Geräts wird abgewartet** (`lab_gui/share_remote.py`,
    `RemoteBridge`): `{"ok":true}` heißt, das Gerät hat bestätigt, nicht nur
    „abgeschickt". Für einen Client, der Messgeräte steuert, ist „Netzteil nicht
    verbunden" die entscheidende Information; ein blindes 202 ließe ihn raten.
    Nach 8 s ohne Antwort kommt ein 202 `pending` (Kommando unterwegs, Ausgang
    unbekannt, per GET nachsehen). Weg: Server-Thread -> Signal -> GUI-Thread
    (`main_window._on_share_action`) -> Signal -> `DeviceWorker.
    execute_remote_action` -> `remote_action_completed` -> zurück.
  - **Zweite Prüfung im GUI-Thread** unmittelbar vor dem Dispatch: der
    Schnappschuss des Server-Threads darf zwischen Prüfung und Ausführung
    veraltet sein (Trip oder Teststart in genau dieser Lücke). Im Prüfskript
    gezielt erzwungen: Schnappschuss meldet „frei", `SafetyMonitor` ist
    ausgelöst -> 409, das Kommando erreicht das Gerät nicht.
  - **Eigenes Ergebnissignal statt `action_completed`**: das gehört dem
    `TestRunner`; ein Fernsteuer-Ergebnis dort einzuspeisen würde einem laufenden
    Testablauf ein fremdes Ergebnis unterschieben. `_dispatch_action` wird
    trotzdem wiederverwendet -- gleiche Gerätelogik, gleiche Fehlermeldungen.
  - **Notaus nicht aushungern**: höchstens 2 Aktionen gleichzeitig unterwegs (weitere
    429), Token-Eimer (Burst 10, dann 5/s) gegen Schreibfluten -- jede Aktion belegt
    den Worker für eine serielle Ein-/Ausgabe, und ALLE AUS reiht sich hinter ihnen
    ein. Die Server-Slots (8) bleiben so für Lesen und ALLE AUS frei.
  - **Protokoll**: jede Aktion mit Adresse des Aufrufers und jede Abweisung im
    Hauptlog `labdash.log` (INFO/WARNING), bewusst nicht im abschaltbaren
    Zugriffslog -- wer eine überraschende Geräte-Reaktion sucht, muss sehen
    können, ob sie aus dem Netz kam.
  - **Netzteil-Besonderheit** (BUGS.md #1b): „Ausgang AUS" ist beim HCS-34xx nur
    Strom 0 A, `PSU_CURR` > 0 schaltet wieder ein. Steht in der Aktionsbeschreibung
    der API. Der EIN/AUS-Schalter im Control-Tab folgt einer Fernsteuer-Aktion
    (`psu_output_state`), die Sollwertfelder dort bleiben unverändert.
  - **Einstellungen -> Netzwerk**: Hauptschalter „Fernsteuerung aktiv" mit
    Zeitlimit, „Steuern" in der Tabelle jetzt bedienbar (nur für Last, Netzteil,
    microHIL; setzt „Lesen" voraus und nimmt es beim Abwählen von „Lesen"
    zurück), microHIL-Zeilen in der Tabelle. **Token wird beim Einschalten der
    Freigabe automatisch erzeugt** -- vorher antwortete die API bis zum Druck auf
    „Neu erzeugen" mit 503, und der Weg dorthin war nicht offensichtlich.
  - **API-Änderungen (abwärtskompatibel)**: `GET /api/v1/tiles/{id}` listet
    `actions` (mit Wertebereich, Einheit, Kanälen), `control_available` und
    `control_blocked` (Sperrgrund); `GET /api/v1/status` meldet `remote_control`
    (`active`, `remaining_s`); `POST /api/v1/tiles/{id}/actions` und
    `POST /api/v1/all-off` neu. POST auf einen Lese-Pfad -> 405.
  - **`labcontrol_mcp/` (neu): MCP-Server** als eigener Prozess außerhalb der
    `.exe`, nur Standardbibliothek plus das Paket `mcp` (eigene `requirements.txt`,
    eigene `.venv`). Fünf Werkzeuge: `get_status`, `list_devices`, `read_device`,
    `control_device`, `all_off`. Übersetzt nur Werkzeugaufrufe in HTTP -- er kann
    nichts, was die Schnittstelle nicht ohnehin erlaubt, und hat keinen Weg, den
    Hauptschalter einzuschalten. Fehler kommen als Werkzeugfehler mit Hinweis, was
    zu tun ist; die Anweisungen an den Assistenten (erst lesen, nur Erbetenes tun,
    nach dem Schreiben gegenprüfen, im Zweifel `all_off`) reisen als
    `instructions` mit. Mit `selftest.py` prüfbar, ohne etwas zu steuern.
  - **Verifiziert am Mock** (Simulationsmodus): reine Schreib-Logik mit
    Stub-Executor (Token, Reihenfolge der Abweisungen, Validierung, Grenzwerte,
    ALLE AUS), die komplette App mit echten HTTP-Anfragen (Netzteil, Last und
    microHIL werden wirklich gesetzt und am Messwert bzw. im Control-Tab
    gegengeprüft; Sperre durch Trip/Testlauf; Lücken-Fall; ALLE AUS trotz Trip;
    Drosselung mit freiem ALLE AUS; Ablauf des Zeitfensters ohne GUI-Zutun; von
    Hand ausschalten; „Steuern" entziehen) und der MCP-Server als echter
    stdio-Kindprozess gegen dieselbe App (Werkzeugliste, Schreiben mit Wirkung am
    Messwert, Fehlertexte, falscher Token, App nicht erreichbar).
  - **Verifiziert an echter Hardware** (gebaute `LabControl_v0.12.0.exe`, Netzteil
    16V-60A an COM6, Hauptschalter vom Nutzer in der App eingeschaltet): Schreiben
    ohne Hauptschalter -> 403; `PSU_VOLT` 2,0 V und `PSU_CURR` 0,1 A vom Gerät
    bestätigt; Wert außer Bereich -> 400; `ALLE AUS` bestätigt und erreicht alle
    angeschlossenen Geräte (Last, beide Netzteile); Aktionen und Abweisungen mit
    Aufrufer in `labdash.log`. Per direktem Treiberzugriff gegengeprüft: die
    Sollwerte kommen im Gerät an (`GETS` liefert 2,0 V / 0,1 A, danach 0,0 A).
    **Nicht verifiziert:** die Spannung am Ausgang. Die Anzeige blieb bei 0,06 V /
    0,04 A, obwohl der Sollwert stimmte -- vermutlich ist der Ausgang am Gerät
    selbst (Ausgangstaste) aus, was sich per Protokoll nicht ändern lässt
    (siehe `hcs34xx/README.md`). Ein Test mit tatsächlich eingeschaltetem Ausgang
    steht aus. Ebenso `load` und `microHIL` an echter Hardware (waren nicht
    verbunden bzw. nicht freigegeben) und der MCP-Server gegen die `.exe`.
    Hinweis: die Geräteerkennung dauerte mit den derzeit angeschlossenen Geräten
    über 30 s, das Netzteil war erst danach online -- nicht neu, aber merklich.
- **Netzwerk-Freigabe: ausgewählte Kacheln im lokalen Netz bereitstellen
  (Phase 1, nur lesend).** Ein kleiner HTTP-Server in LabControl stellt
  einzelne Dashboard-Kacheln -- nicht die ganze App -- für andere Geräte im
  LAN bereit, z.B. für ein ESP32-Display im Labor oder einen Browser auf dem
  Handy. Standardmäßig vollständig inert: aus, nur Loopback, keine Kachel
  freigegeben, Token erforderlich. Gebaut auf der Standardbibliothek
  (`http.server`), also **keine neue Abhängigkeit** und keine Änderung an
  `requirements.txt` oder `LabControl.spec`.
  - **Einstellungen-Tab, neuer Unterreiter „Netzwerk":** An/Aus, Erreichbarkeit
    (nur dieser PC / ganzes Netz, als Auswahlliste statt Freitext -- die
    Entscheidung ist sicherheitsrelevant und soll nicht vertippbar sein),
    Port, Zugangstoken mit „Neu erzeugen"/„Kopieren", optional tokenfreier
    Lesezugriff für einfache Displays, optionales Zugriffsprotokoll und eine
    fertige Adresse zum Abtippen in den ESP32-Sketch. Darunter eine Tabelle
    mit einer Zeile je Gerät und den Spalten „Lesen"/„Steuern".
  - **Endpoints** unter `/api/v1/`: `status` (App-Version, Sperrzustand,
    Watchdog-Zustand, Auth-Modus), `tiles` (Liste der freigegebenen Kacheln),
    `tiles/{id}` (eine Kachel mit aktuellen Werten), `values` (Sammelabruf,
    damit ein Client mit mehreren Kacheln eine statt N Anfragen braucht).
    Numerische Felder tragen `value`, Text-/Enum-Felder `text` -- nie beides,
    damit ein Client auf Vorhandensein prüfen kann statt auf den Typ zu raten.
  - **Anzeige für schwache Clients:** `/display` liefert kompaktes HTML
    (~750 Byte, Inline-CSS, kein JavaScript) mit `<meta http-equiv="refresh">`
    -- ein ESP32 braucht damit weder JS-Engine noch eigenen Timer.
    `/display?fmt=text` liefert stattdessen `key=value`-Zeilen. `/` ist eine
    winzige Einrichtungsseite mit den fertigen URLs. Veraltete oder getrennte
    Werte werden rot und beschriftet dargestellt.
  - **Sperrzustand:** `lock` (`free`/`test_running`/`safety_tripped`) steht in
    jeder Antwort. Die Fernsteuerung (siehe nächster Eintrag) nutzt ihn zum Abweisen
    schreibender Zugriffe. Gespeist aus
    `safety.SafetyMonitor.state_changed` und dem Testlauf-Zustand des
    `TestRunner` -- ausdrücklich NICHT aus `device_worker.set_test_running()`,
    das trotz des Namens nur die PicoScope-Reconnect-Probe pausiert.
  - **Zugriffsschutz:** Token per `Authorization: Bearer` oder `?token=`
    (manche minimalen ESP32-HTTP-Clients können keine Header setzen),
    verglichen mit `hmac.compare_digest`. Die Freigabeliste wird an genau
    einer Stelle ausgewertet (`share_api.visible_tiles`) und gilt für jeden
    Pfad, auch `/display` und `/`. „Nicht freigegeben" und „existiert nicht"
    liefern dieselbe 404-Antwort, damit sich die Liste nicht abtasten lässt.
    Kein Dateisystem-Serving (explizite Routing-Tabelle statt Pfadabbildung),
    kein CORS-Header, `nosniff`, Deckelung auf 20 Kachel-IDs je Anfrage und
    8 gleichzeitige Anfragen. Bewusst **kein HTTPS**: ein Zertifikat, das ein
    ESP32 prüfen kann, gibt es im Heimlabor nicht -- selbstsigniert hieße
    Pinning oder `setInsecure()`, also Sicherheitsgefühl statt Sicherheit.
    Der Schutz liegt darin, dass nichts lauscht, bis es eingeschaltet wird.
  - **Neue Module:** `lab_gui/live_state.py` (thread-sicherer Schnappschuss,
    einzige Brücke zwischen GUI- und Server-Thread), `lab_gui/share_api.py`
    (Routing/Auth/JSON), `lab_gui/share_render.py` (HTML/Text),
    `lab_gui/share_server.py` (Socket- und Thread-Lebensdauer). `share_api`
    und `share_render` sind bewusst Qt-frei und damit ohne `QApplication` und
    ohne offenen Socket prüfbar.
  - **Verifiziert am Mock** (Simulationsmodus, `psu:SIM`/`load:SIM`) und
    **an echter Hardware** (angeschlossenes HCS-34xx an COM6 lieferte Werte
    über `/api/v1/tiles/{id}`): Kachelliste, Werte, `/display`, Auth mit und
    ohne Token, Sperrzustand bei Watchdog-Trip und Testlauf, Entziehen einer
    Freigabe im laufenden Betrieb (ohne Serverneustart), Portwechsel,
    belegter Port, 30 parallele Anfragen und sauberes Beenden während
    laufender Anfragen. `.exe` gebaut (`LabControl_v0.11.0.exe`, alle fünf
    neuen Module im Bundle) und der `--windowed`-Fall gezielt nachgestellt
    (`sys.stderr = None` plus echte Anfragen inkl. kaputter Anfragezeile).
    Anschließend die gebaute `.exe` mit angeschlossener Hardware gestartet:
    echtes HCS-34xx an COM6 lieferte Live-Werte über `/api/v1/tiles/{id}`
    und `/display` (0,060 V / 0,060 A / CC), getrennte Geräte erschienen
    korrekt als `online:false` mit `stale:true`, ein nicht freigegebenes
    microHIL blieb unsichtbar (404), 20 Anfragen in Folge ohne Fehler
    (die `stderr`-Falle hätte hier zugeschlagen), Zugriffslog landete
    ausschließlich in `share_access.log` (genau eine Zeile in
    `labdash.log`: der Serverstart), und beim Schließen stoppte der Server
    laut Log VOR `ALL OFF`. **Noch offen:** das echte ESP32-Display.
  - **Prüfskript `tools/check_network_share.py`** (230 Prüfungen in sieben
    Abschnitten: `pure`, `remote`, `server`, `settings`, `i18n`, `windowed`,
    `app`, einzeln aufrufbar). Kein Testframework -- das Projekt kommt bewusst ohne
    aus, deshalb ein eigenständiges Skript nach dem Muster der übrigen
    `tools/`-Skripte. `settings.json`/`device_labels.json` werden dabei in
    ein Temp-Verzeichnis umgelenkt, der echte Stand bleibt unberührt.

### Technisch
- **`lab_gui/field_catalog.py` (neu): gemeinsamer Feldkatalog.** Namen und
  Einheiten je `(Geräteart, Feld)` lagen bisher dreifach verstreut
  (`timeline_tab.KIND_FIELDS` ohne CAN und ohne `mode`,
  `recording.FIELD_INFO` nur Last/Netzteil, `dashboard.FIELD_DEFS` nur nach
  Feldnamen ohne Geräteart). Der Server-Thread braucht denselben Katalog,
  darf dafür aber kein Qt-Widget-Modul importieren -- ohne die Extraktion
  hinge `share_api.py` an `dashboard.py` samt `qtawesome`. `KIND_FIELDS` und
  `LOAD_MODE_SHORT` sind unverändert dorthin gezogen und werden
  re-importiert, keine Aufrufstelle ändert sich. `dashboard.FIELD_DEFS` und
  `recording.FIELD_INFO` bleiben bewusst unangetastet (anzeige- bzw.
  exportseitig), siehe den Haltepunkt-Kommentar im Modul-Docstring.
- **`sys.stderr` ist `None` im `--windowed`-Build.**
  `BaseHTTPRequestHandler.log_message()`/`log_error()` schreiben
  bedingungslos dorthin -- ohne Override hätte **jede** Anfrage in der `.exe`
  einen `AttributeError` geworfen, im Dev-Betrieb völlig unauffällig. Beide
  sind in `share_server.py` überschrieben.
- **`allow_reuse_address = False`.** Pythons `HTTPServer` setzt es auf 1;
  unter Windows erlaubt `SO_REUSEADDR` damit einem **fremden Prozess**, einen
  bereits gebundenen Port zu übernehmen (anders als unter Unix, wo es nur
  TIME_WAIT überbrückt). Verifiziert, dass ein sofortiger Neustart auf
  demselben Port trotzdem gelingt.
- **Eigenes Zugriffsprotokoll** in `share_access.log` statt in `labdash.log`:
  letzteres ist auf 1 MB x 3 gedeckelt und die Datei, die man nach einer
  nächtlichen Sicherheitsabschaltung liest -- eine Zeile je Anfrage hätte sie
  bei 1 Hz Polling binnen Stunden leergerollt. Standardmäßig aus.
- **Dritter Thread.** Der Modul-Docstring von `device_worker.py` nennt jetzt
  GUI, DeviceWorker und den HTTP-Server; die Regeln für die Thread-Grenze
  stehen ausführlich in `live_state.py`.
- `Settings.reset_device_settings()` löscht zusätzlich `share_devices` -- die
  Freigabe ist eine geräteindividuelle Einstellung, und der Button
  „Gerätezuordnung löschen" verspricht, alles Gerätebezogene zu entfernen.

- **microHIL: einstellbare PWM-Frequenz.** `microhil/driver.py` um
  `set_pwm_frequency(hz)`/`get_pwm_frequency()` erweitert (`PWMFREQ`/
  `PWMFREQ?`, microHIL-Firmware seit 2026-09-09) -- gilt für PWM1-4
  GEMEINSAM, kein Kanalindex (ein Timer, TIM3). Treiber klemmt
  client-seitig auf `PWM_FREQ_MIN_HZ..PWM_FREQ_MAX_HZ` (1-20000 Hz), die
  Obergrenze ist oszilloskopisch verifiziert (microHIL-Repo,
  `docs/hardware-notes.md`): ab ca. 100 kHz zeigt die Ausgangsstufe
  (PUSH-PULL OUTPUT DRIVER, BC807/BC817) bereits deutlich verschliffene
  Flanken, bei 20 kHz noch sauber. `microhil/mock.py` entsprechend ergänzt
  (Default-Frequenz 1098 Hz, wie ein frisch gebootetes reales Gerät vor dem
  ersten `PWMFREQ`). GUI-Anbindung (Frequenzfeld in `control_tab.py`)
  bewusst noch nicht gemacht -- bisher nur der Treiber, wie angefragt.
- **CAN-Bus: SLCAN-Interface (microHIL CAN1/zweiter COM-Port).** Siehe
  [FEATURES.md](FEATURES.md) Punkt 2. Bisher unterstützte `can_bus/driver.py`
  nur `interface="vector"`/`"pcan"` (Fremd-Software/Vendor-DLLs) --
  `INTERFACE_LIST` um `"slcan"` ergänzt (`can.interfaces.slcan`, pure Python
  + `pyserial`, keine Vendor-DLL nötig). Hauptanwendungsfall: der zweite
  USB-COM-Port des microHIL (CAN1, Interface 2 des USB-Composite-Geräts,
  siehe `microhil/driver.py`-Moduldocstring), der bisher bewusst außerhalb
  des HIL-Treibers lag und dadurch nicht nutzbar war -- funktioniert aber
  mit jedem SLCAN-fähigen Adapter.
  - **Discovery:** `python-can`s `slcanBus` implementiert keine eigene
    Kanal-Erkennung (`can.detect_available_configs(interfaces=["slcan"])`
    liefert immer `[]`, gegen python-can 4.6.1 nachgeprüft) -- neue Funktion
    `can_bus/driver.py::_slcan_serial_configs()` erkennt Kandidaten stattdessen
    direkt über `serial.tools.list_ports` (jeder serielle Port ist ein
    möglicher SLCAN-Adapter) und filtert dabei den microHIL-HIL-Protokoll-Port
    (Interface 0, identische VID:PID wie der CAN1-Port) heraus, indem sie den
    bereits gelösten Fall aus `microhil/driver.py::MicroHIL.discover()`
    wiederverwendet (hwid/LOCATION-Interface-Erkennung), statt ihn neu zu
    erfinden -- bei Mehrdeutigkeit (`HilError`) wird lieber nichts gefiltert,
    als einen echten SLCAN-Kandidaten fälschlich zu verstecken. `CanBus.
    discover_configs()` ruft für `"slcan"` diese Funktion statt
    `can.detect_available_configs()` auf, unverändert für vector/pcan.
  - **Serielle Baudrate:** `CanBus.__init__` bekommt einen neuen optionalen
    Parameter `serial_baudrate` (nur für `"slcan"` wirksam, baut daraus den
    python-can-Parameter `tty_baudrate`; Default `DEFAULT_SLCAN_SERIAL_
    BAUDRATE = 115200`) -- zu unterscheiden von der CAN-Bus-`bitrate`, die
    für alle Interface-Typen gilt. `device_worker.py::_reconnect_can()`
    reicht `cfg.get("serial_baudrate")` durch. `requirements.txt` von
    `python-can>=4.3` auf `>=4.5` angehoben (der Parametername
    `tty_baudrate` existiert erst ab 4.5.0, davor `ttyBaudrate`).
  - **Settings-Tab:** `_CanConfigTable` (`settings_tab.py`) bekommt eine
    neue Spalte "Serial-Baudrate" (`SteppedSpinBox`, 1200-2.000.000 Bd) --
    nur für `"slcan"`-Zeilen aktiv, bei Vector/PCAN deaktiviert (bewusst nicht
    versteckt, damit keine je Zeile verschwindende Spalte verwirrt), live
    umgeschaltet über `interface_combo.currentIndexChanged`. Wird in
    `settings.py::can_configs` nur für `"slcan"`-Einträge mit persistiert
    (`serial_baudrate`-Feld), um bestehende Vector/PCAN-Konfigurationen nicht
    mit einem für sie bedeutungslosen Feld zu füllen.
  - **Mock:** `can_bus/mock.py::MockCanBus` übernimmt dieselbe
    Konstruktor-Signatur (`serial_baudrate`-Parameter, ungenutzt außer als
    gespiegeltes Attribut) für Drop-in-Kompatibilität im Simulationsmodus.
  - `LabControl.spec::CAN_HIDDENIMPORTS` (aus `INTERFACE_LIST` abgeleitet)
    zieht `can.interfaces.slcan` automatisch mit, keine Änderung dort nötig.
  - Zunächst nur im Mock verifiziert (Konstruktor-kwargs-Aufbau, simulierte
    `serial.tools.list_ports`-Einträge, `Settings.can_configs`-Roundtrip,
    `_CanConfigTable`-Spalten offscreen, `MockCanBus`). **Am 2026-09-09
    zusätzlich an echter Hardware verifiziert** (microHIL am selben PC,
    HIL-Port COM6 dabei von einer anderen Session belegt): Windows meldet
    den HIL-Port tatsächlich ohne, den CAN1-Port mit LOCATION-Marker
    (`...x.2`) -- `discover_configs()` erkennt/benennt `COM7` korrekt und
    filtert das belegte `COM6` richtig heraus. Echte SLCAN-Verbindung
    öffnet/schließt wiederholt sauber, Senden von Standard- und
    Extended-Frames ohne Fehler, kompletter Produktionspfad
    `DeviceWorker._reconnect_can()` -> Signale -> `_poll()` lief fehlerfrei.
    **Bidirektional an echtem CAN-Bus-Traffic verifiziert** (zweite Session
    desselben Tages, Vector VN1610 Kanal 1 physisch an den microHIL-CAN1-Port
    angeschlossen): erste Verkabelung zeigte durchgehend `Bus Error`/`Error
    Passive`/`Error Warning` (SLCAN-Statusflags `0xA4`) und null empfangene
    Rohbytes auf `COM7`, während der interne Loopback-Selbsttest (`Y`)
    weiterhin sauber lief -- klar als Verkabelungs-/Terminierungsproblem statt
    Software-Fehler identifiziert (direkt über die serielle Schnittstelle
    verifiziert, unabhängig von python-can). Nach Korrektur der Verkabelung
    liefen Standard- und Extended-Frames in beiden Richtungen fehlerfrei
    durch, inkl. vollem `DeviceWorker`-Pfad mit korrekter DBC-Decodierung
    eines real gesendeten Frames (siehe DBC-Eintrag unten).
- **CAN-Bus: DBC-Datei-Import + Signal-Decodierung.** Siehe
  [FEATURES.md](FEATURES.md) Punkt 3. Neues Modul `can_bus/dbc.py`
  (`load_dbc()`/`decode_frame()`, basiert auf neuer Abhängigkeit
  `cantools`, siehe `requirements.txt`) -- bewusst eigenständig statt Teil
  von `can_bus/driver.py`: Decodierung arbeitet ausschließlich auf bereits
  empfangenen `CanFrame`-Objekten und ist unabhängig vom Interface-Typ
  (vector/pcan/...). Pro konfiguriertem CAN-Interface lässt sich im
  Einstellungen-Tab optional eine DBC-Datei hinterlegen (neue Spalte
  "DBC-Datei" in `settings_tab._CanConfigTable`, neue Zelle
  `_DbcFileCell` mit Dateiauswahl-/Entfernen-Button; probeweises Laden
  beim Auswählen fängt eine kaputte/falsche Datei sofort mit einer
  Fehlermeldung ab statt erst später lautlos im Log zu verschwinden),
  persistiert in `settings.py::can_configs` unter dem neuen optionalen
  Schlüssel `"dbc_path"`. `device_worker.DeviceWorker` lädt/aktualisiert
  die DBC-Datenbank je Interface (`_reload_can_dbcs()`, gecacht nach Pfad,
  läuft im bestehenden `_reconnect_can()`-Zyklus mit) und decodiert jeden
  empfangenen Frame zusätzlich zu den unverändert weiter gemeldeten
  Rohdaten über ein neues eigenes Signal `can_signals_decoded`
  (device_id, arbitration_id, `can_bus.dbc.DecodedFrame`) -- bewusst
  getrennt vom bestehenden `can_frame_received` (Rohdaten-Signal bleibt
  unverändert, Rohdaten sind weiterhin wichtig fürs Debugging), damit ein
  späterer weiterer Abnehmer (z.B. Testablauf-Solange/Wenn-Bedingungen,
  siehe FEATURES.md Punkt 3: bewusst zurückgestellter Folgewunsch) sich
  unabhängig von der GUI-Anzeige einklinken kann, ohne `can_bus/dbc.py`
  ändern zu müssen. Sichtbar in `control_tab.CanControlGroup`: neue vierte
  Spalte "Signale (DBC)" in der Live-Traffic-Tabelle ergänzt die
  zugehörige Rohdaten-Zeile um `Signalname=Wert Einheit`, bleibt leer ohne
  hinterlegte DBC-Datei oder bei unbekannter arbitration_id. Mit
  `MockCanBus` und einer selbst geschriebenen Test-DBC (zwei Botschaften,
  eine mit `VAL_`-Enum-Wertetabelle) end-to-end gegen `DeviceWorker`,
  `_CanConfigTable`/`_DbcFileCell` und `ControlTab`/`CanControlGroup`
  geprüft (Simulationsmodus, offscreen). **Vollständig an echter Hardware
  verifiziert** (Vector VN1610 Kanal 1 als reale Gegenstelle am
  microHIL-CAN1-Port): ein real gesendeter Frame (Arbitration-ID 0x123,
  Rohwert 1000 fürs Signal `Speed`) lief durch den kompletten
  `DeviceWorker`-Pfad -- sowohl `can_frame_received` (Rohdaten) als auch
  `can_signals_decoded` (DBC) feuerten korrekt, decodierter Wert exakt
  `Speed=100.0 km/h` wie erwartet (1000 · 0,1). **Zusätzlich mit einer
  echten, produktiven Fahrzeug-DBC verifiziert**
  (`FLEXDRIVE__A_CAN_25KW35.dbc`, Longboard-Projekt des Nutzers,
  21 Nachrichten mit nicht-byte-ausgerichteten Bitfeldern, negativen
  Skalierungsfaktoren, Offsets und `VAL_`-Enum-Wertetabellen): Laden/
  Decodieren korrekt (u.a. Enum-Werte als String statt Rohzahl, z.B.
  `BCU_M_DISP_STAT` -> `"showroom mode"`), voller Hardware-Roundtrip mit
  einer echten `FLXDRV_BCU_M_STATUS`-Botschaft (VN1610 -> microHIL ->
  `DeviceWorker`) inkl. mehrerer korrekt decodierter Enum-Felder. Nur
  Multiplex-Signale kamen in dieser DBC nicht vor -- weiterhin ungetestet.
- **Eigenes App-Icon (Taskleiste, Fenster, .exe).** Neues Modul
  `lab_gui/app_icon.py` zeichnet ein amberfarbenes "L" im Splash-Look
  (`tools/generate_splash.py`-Farben BG/ACCENT/TEXT) per QPainter statt als
  gepflegte Bilddatei. `main.py` setzt es zur Laufzeit über
  `QApplication.setWindowIcon()` (bestimmt das Taskleisten-Symbol der
  laufenden App); `tools/generate_icon.py` rendert dieselben Pixmaps in
  `lab_gui/icons/app_icon.ico` (mehrere Auflösungen, PNG-in-ICO), das
  `LabControl.spec` per `EXE(icon=...)` einbettet -- vorher fehlte der
  EXE ein Icon komplett (generischer Windows-Platzhalter in Taskleiste/
  Explorer).
- **Control-Tab: festes Kachelraster (4 Größen) + Drag&Drop; Dashboard-Tab:
  feste Kachelhöhen (einfach/doppelt).** Siehe [FEATURES.md](FEATURES.md)
  Punkt 4/5. Neues gemeinsames Modul `lab_gui/tile_grid.py`
  (`pack_tiles()`/`pack_tiles_by_row()`, dichtes Greedy-Packen wie CSS-Grid
  `auto-flow: dense`, plus geteilte Drag-Pixmap-Erzeugung). Control-Tab:
  `FlowLayout` abgelöst durch `QGridLayout`, vier feste Kachelgrößen
  (Small/Mid_h/Mid_v/Big, kind-abhängig, `TILE_SIZE_BY_KIND`), neu
  persistierte Reihenfolge `Settings.control_tile_order` (analog
  `panel_order`). Dashboard-Tab: `QHBoxLayout` abgelöst durch `QGridLayout`
  mit max. 2 Zeilen, nur `hil` bekommt doppelte Höhe
  (`TILE_HEIGHT_BY_KIND`), zwei einfache Kacheln stapeln sich automatisch
  in einer Spalte -- bestehende `Settings.panel_order`-Persistenz
  unverändert weiterverwendet.
- **Settings-Tab: "Geräte-Info"-Sektion zeigt die microHIL-Firmwareversion.**
  `microhil/driver.py` liest sie bereits über `*IDN?` mit (neu:
  `MicroHIL.get_firmware_version()`, `parse_idn_fields()`), `device_worker.py`
  meldet sie beim Verbinden über das neue `hil_info`-Signal an
  `settings_tab.SettingsTab.set_hil_firmware_version()`. Analog für
  `microhil/mock.py` im Simulationsmodus (liefert `"MOCK"`).
- **PicoScope 2204A/2205A: Dashboard-Kachel + Start-Button für PicoScope 7.**
  Neues Treiber-Paket `picoscope2000/` (ps2000-API via `picosdk`, gegen
  echte Hardware verifiziert -- trotz "A" im Namen brauchen 2204A/2205A die
  ÄLTERE ps2000-API, nicht ps2000a, siehe `picoscope2000/README.md`).
  LabControl kopiert bewusst NICHT den Funktionsumfang der PicoScope-7-App
  (Kanäle, Trigger, Kurvenanzeige) -- die Dashboard-Kachel
  (`lab_gui/picoscope_panel.py`) zeigt nur, ob das Gerät frei oder von einer
  anderen App (typischerweise PicoScope 7 selbst) belegt ist, plus Variante/
  Seriennummer, und bietet einen Button, der die PicoScope-7-App startet.
  `device_worker._reconnect_picoscope()` verbindet dafür bei jedem
  Reconnect-Tick neu und trennt sofort wieder (kein dauerhaft offenes
  Handle, sonst könnte PicoScope 7 das Gerät nie selbst öffnen) und nutzt
  `picoscope2000.driver.usb_present()` (Windows-SetupAPI, unabhängig von der
  ps2000.dll), um "belegt" von "gar nicht angeschlossen" zu unterscheiden --
  beides liefert bei `ps2000_open_unit()` denselben Fehlercode.
- **PicoScope: Testablauf-Aktionen für Spitzenwert/Vpp/RMS.** Vier neue
  Aktionen (`PICO_VMAX`/`PICO_VMIN`/`PICO_VPP`/`PICO_VRMS`, siehe
  `testcase_model.PICO_ACTIONS`) führen eine einzelne Blockerfassung durch
  (`PicoScope2000.measure()`, neu in `picoscope2000/driver.py`+`mock.py`)
  und liefern einen Kennwert zurück -- nutzbar für Pass/Fail-Prüfungen und
  `store_var` (als while/if-Bedingung), analog zu `HIL_AIN_READ`. Kanal
  (A/B) und Spannungsbereich sind pro Testschritt einstellbar (neue
  `picoscope_page` im Testcase-Editor, siehe `testcase_tab.py`).
  **Wichtiger Fund dabei:** `ps2000_open_unit()` (blockierend, ~3,5s) pumpt
  offenbar intern Windows-Messages, wodurch die Dashboard-Kachel ihre
  periodische Reconnect-Probe VERSCHACHTELT mitten in einen laufenden
  Testschritt hineinlaufen lassen kann (an echter Hardware reproduziert,
  gleicher Thread) -- ein simples Flag+Warten löst das NICHT (der äußere
  Aufruf kann erst zurückkehren, wenn der innere das tut). Behoben über
  eigenen, deutlich langsameren Reconnect-Timer für das PicoScope (30s statt
  3s, `device_worker.PICOSCOPE_RECONNECT_INTERVAL_MS`), Pause während eines
  Testlaufs (`set_test_running()`) und einen automatischen Retry in
  `testcase_runner.py`, falls trotzdem einmal eine Verschachtelung auftritt
  (sofortiger Abbruch statt Warten + neuer, nicht verschachtelter Versuch
  nach 6s, siehe `picoscope2000/README.md`).
- **PicoScope: Verbindung bleibt für die gesamte Laufdauer offen statt pro
  Aktion neu zu verbinden.** `main_window._on_run_requested()` öffnet vor
  Laufstart einmalig eine Session (`device_worker.open_picoscope_session`),
  falls Schritte tatsächlich PicoScope-Aktionen enthalten, und schließt sie
  erst am Laufende (`close_picoscope_sessions`, bei fertig/gestoppt/
  fehlgeschlagen). Läufe ohne PicoScope-Beteiligung öffnen gar nichts.
  Gemessener Effekt (3 Aktionen, echte Hardware): 13,8s → 4,6s -- der
  Vorteil wächst mit der Schrittzahl. Schlägt das Session-Öffnen selbst fehl
  (z.B. verschachtelte Reconnect-Probe), fällt `_execute_picoscope_action`
  automatisch auf den alten Pro-Aktion-Pfad zurück (inkl. Retry).
  **Nebenbei gefundener Bug:** Der Safety-Watchdog (`begin_run_supervision`)
  brach jeden Testlauf mit PicoScope-Schritt nach `STALE_TIMEOUT_S`
  fälschlich als "Messwerte veraltet" ab, weil PicoScope (anders als PSU/
  Last/HIL) keine periodischen Messwerte liefert -- PicoScope-device_ids
  werden jetzt bewusst von der Watchdog-Überwachung ausgeschlossen (kein
  steuerbarer Ausgang, daher auch keine Sicherheitsrelevanz).
- **Testablauf: microHIL-Lesewert in Variable speichern (für Solange/Wenn-Bedingungen).**
  `HIL_IN_READ`/`HIL_AIN_READ`-Schritte im Testcase-Editor können den
  gelesenen Wert jetzt zusätzlich in eine benannte Variable schreiben
  (`TestStep.store_var`, neues Feld "In Variable speichern:" im
  "Prüfung…"-Dialog, bewusst unabhängig vom Pass/Fail-Häkchen).
  `testcase_runner.TestRunner` legt den Wert nach `on_action_completed` in
  seinen Variablenspeicher (`self._vars`) ab, sodass er als Bedingung
  (`cond_source="variable"`) in einem späteren Solange/Wenn-Baustein
  genutzt werden kann -- Testabläufe können damit erstmals auf eine live
  microHIL-Messung reagieren (verzweigen/loopen) statt nur linear bzw. mit
  festen Werten zu laufen. Dafür musste `device_worker.py::_dispatch_action`
  den gelesenen Wert überhaupt erst über `action_completed` zurückmelden
  (neuer Kanal-Parameter + Rückgabewert für alle microHIL-Aktionen, vorher
  nur `(bool, str)`).
- **microHIL: bekannte Hardware-Defekte je Board ausblenden.** Die
  microHIL-Firmware liefert seit Kurzem eine eindeutige, aus der STM32-UID
  abgeleitete Board-ID über `*IDN?` (Feld `SN=...`, identisch mit der
  bereits vorhandenen USB-Seriennummer, aus der `device_worker.py` die
  `device_id` `"hil:<serial>"` bildet). `microhil/driver.py` bekommt eine
  neue Registry `KNOWN_HARDWARE_DEFECTS`/`defects_for_device_id()` (Quelle:
  `docs/hardware-notes.md` im microHIL-Repo) -- `control_tab.HilControlGroup`
  deaktiviert damit den PWR12-1-Schalter+Strombegrenzung für das aktuell
  betroffene Board (defekter Verpolschutz-MOSFET, liefert 0V), und
  `microhil_panel.MicroHilPanel` markiert die CURR1/CURR2-Anzeige (beide
  Ansichten) als "n/v" statt einen bekannt unzuverlässigen Messwert zu
  zeigen. Ein anderes microHIL-Board (andere Seriennummer) ist davon nicht
  betroffen. `MicroHIL.get_serial()` neu in `microhil/driver.py`.
- **CAN-Bus-Unterstützung** (Vector CANcase XL, PEAK PCAN-USB): neuer,
  vendor-unabhängiger Treiber `can_bus/` (`driver.py::CanBus` wrapt
  `python-can`, `interface="vector"`/`"pcan"` je nach Hersteller-Treiber
  -- Vector XL Driver Library bzw. PCAN-Basic müssen separat installiert
  sein; `mock.py::MockCanBus` für den Simulationsmodus). CAN-Interfaces
  werden anders als Last/Netzteil nicht automatisch erkannt (kein
  sicheres Identify ohne bekannte Bitrate) -- stattdessen im
  Einstellungen-Tab explizit konfiguriert (Interface-Typ/Kanal/Bitrate,
  Kanalsuche über `CanBus.discover_configs()`), `settings.py::can_configs`
  persistiert. Neue Dashboard-Kachel (gesendete/empfangene Frames) und
  Control-Tab-Sektion (`CanControlGroup`: Frame senden + Live-Traffic-
  Tabelle) nach demselben Muster wie Last/Netzteil. Testablauf-
  Integration: neue Aktion "CAN-Frame senden" (`CAN_SEND`) mit eigenem
  Dialog (`can_frame_dialog.py::CanFrameDialog` für Arbitration-ID/
  Daten-Bytes/Extended-Flag, analog `signal_dialog.py` für
  Arbiträrsignale) und eigenem Signal-Pfad in `device_worker.py`/
  `testcase_runner.py` (eine CAN-ID + Datenbytes passen nicht in den
  normalen float-Wertkanal der übrigen Aktionen). Sicherheits-Watchdog
  (`safety.py`) bekommt einen CAN-Heartbeat (`on_can_stats`), damit ein in
  einem Testlauf verwendetes CAN-Interface nicht fälschlich als
  "veraltet" abgebrochen wird (CAN hat keine U/I/P-Messwerte). DBC-
  Signaldecodierung und ein "auf CAN-Frame warten"-Prüfschritt sind
  bewusst zurückgestellt (siehe [FEATURES.md](FEATURES.md) Punkt 3).
- **microHIL-Treiber** (`microhil/driver.py::MicroHIL`): neuer Treiber für
  das eigene STM32F446-Test-/HIL-Gerät (4 Relais, 8 Digitalausgänge,
  8 Digitaleingänge, 4 Analogeingänge, 2 Analogausgänge, 2 schaltbare
  12V-Ausgänge mit Stromsense, 4 PWM-Kanäle) über dessen USB-CDC-
  Kommandoprotokoll. Bewusst als Test dafür geschrieben, ob die microHIL-
  Protokolldoku allein für eine unabhängige Treiber-Implementierung
  ausreicht -- entstanden ohne Zugriff auf den Firmware-Quellcode, nur
  aus `docs/protocol.md`/`docs/can-usb.md` des microHIL-Repos. Größte
  Abweichung vom bisherigen Treiber-Schema (hcs34xx/korad_kel102): das
  Gerät meldet sich als USB-Composite-Device mit zwei COM-Ports gleicher
  VID:PID (HIL-Protokoll + separates CAN1/SLCAN-Interface, letzteres
  bewusst außerhalb dieses Treibers, siehe `can_bus/driver.py`) --
  `discover()` unterscheidet beide über die aus `ListPortInfo`
  extrahierte USB-Interface-Nummer, mit Fallback für Ports ohne
  bestimmbare Kennung (auf reale hwid-Strings dieses Geräts verifiziert).
  `AOUT`/`PWM` klemmen einen außerhalb des gültigen Bereichs liegenden
  Wert firmwareseitig statt ihn abzulehnen -- der Treiber klemmt deshalb
  client-seitig mit, damit der intern sichtbare Sollwert stimmt.
  **Nicht** gegen echte Hardware verifiziert (kein Gerät verfügbar) und
  **nicht** in `device_worker.py`/Dashboard/Testablauf eingebunden --
  eigenständiges Modul wie die übrigen Treiber, GUI-Integration und
  `mock.py` folgen bei Bedarf.
- **microHIL: Mock-Treiber und Dashboard-Kachel** (`microhil/mock.py`,
  `lab_gui/microhil_panel.py::MicroHilPanel`): `MockMicroHIL` bildet
  dieselbe Schnittstelle wie `MicroHIL` nach (analog zu hcs34xx/
  korad_kel102), inkl. der PWM/OUT1-4-Verriegelung, für GUI-Tests ohne
  Hardware. `MicroHilPanel` ist eine eigenständige Dashboard-Kachel statt
  eine Erweiterung von `dashboard._DevicePanel` -- dessen generisches
  FIELD_DEFS/QFormLayout-Schema (eine Werteliste) passt nicht auf 4
  Relais + 8 Digitalein-/-ausgänge + 4 Analogeingänge + 2 Analogausgänge +
  2 schaltbare 12V-Ausgänge. Vier Bereiche (Digital IO, Analog IO,
  Relais, 12V-OUT) untereinander mit Trennlinien, Bit-Zustände als
  nummerierte LED-Punkte (qtawesome `mdi.circle`/`mdi.circle-outline`,
  Farbe `Palette.check_pass`/`text_muted`). PWM bewusst nicht auf dem
  Dashboard (Sollwert/Steuerelement, kein Ist-Zustand -- Kandidat für
  einen künftigen Control-Tab-Abschnitt). Visuell per
  `tools/preview_microhil_panel.py` (rendert die Kachel offscreen mit
  Beispielwerten in beiden Themes + im getrennten Zustand) geprüft, u.a.
  einen anfänglichen Bug gefunden und behoben: die Bereichs-Überschriften
  saßen direkt im QVBoxLayout statt in einem `no_own_background()`-
  Wrapper und zeigten deshalb einen sichtbaren Seitenhintergrund-Balken
  quer durchs Panel (derselbe Fehlerklasse wie BUGS_GESCHLOSSEN.md #8).
  Im 12V-OUT-Bereich trennt ein zusätzliches Strom-Icon (`mdi.current-dc`,
  dieselbe Ikonografie wie `dashboard.FIELD_ICONS["current"]`) den
  Schaltzustand optisch von der Stromangabe. Deren Einheit steht dort
  auf ausdrücklichen Wunsch bereits als "mA", **obwohl**
  `driver.get_current_sense_mv()` nach wie vor nur die rohe Sense-Spannung
  in mV liefert (Umrechnungsfaktor fehlt noch in der Firmware, siehe
  microHIL-Roadmap) -- der angezeigte Zahlenwert ist bis zur
  Firmware-Umrechnung also weiterhin die mV-Zahl, nur mit "mA"
  beschriftet. Bei der GUI-Integration unbedingt korrigieren, sobald die
  Firmware echte mA liefert (siehe Kommentar in `_Pwr12Row`).
  `MicroHilPanel.set_compact()` schaltet zusätzlich auf eine Kompaktansicht
  um: erst ein 2x2-Raster (oben links Digital IO, unten links Analog IO,
  oben rechts Relais, unten rechts 12V-OUT), nach Rückmeldung ("immer noch
  deutlich höher als die Last-/Netzteil-Kompaktansicht") durch eine
  einzeilige Anordnung ersetzt: alle Bereiche NEBENEINANDER statt gestapelt
  (halbiert die Höhe auf 80px, war beim 2x2-Raster noch 182px). Relais und
  12V-OUT zu einer Gruppe zusammengefasst (Absprache -- beide klein genug,
  4 bzw. 2 Kanäle, um keine eigene Spalte mehr zu rechtfertigen), Analog IO
  (AIN+AOUT) in eine einzige Zeile geflacht. Digital IO bleibt als einzige
  Ausnahme zweizeilig (IN + OUT übereinander, 16 Einzel-Bits passen nicht
  sinnvoll in eine Zeile) und bestimmt damit die Zeilenhöhe. Kompakt- und
  Normalansicht nutzen dabei eigene Widget-Instanzen (ein Qt-Widget kann
  nur in einem Layout gleichzeitig haengen), alle `update_*()`-Methoden
  füllen deshalb beide Sätze gleichzeitig -- dasselbe Duplizierungsprinzip
  wie bei `dashboard._DevicePanel`s Normal-/Kompaktwerten.
  **Jetzt an `device_worker.py`/`DashboardWidget`/`device_registry.py`
  angeschlossen** (kind "hil"): `DeviceWorker._reconnect_hils()` findet den
  microHIL über `MicroHIL.discover()` (unterstützt bewusst nur EIN Gerät
  gleichzeitig -- Eigenentwicklung ohne Mehrfacheinsatz vorgesehen, siehe
  Kommentar dort), `_poll_hil()` fragt Digital-/Analog-/Relais-/12V-OUT-
  Zustand ab und meldet ihn über neue `hil_*`-Signale ans Dashboard.
  Eigener, langsamerer Poll-Timer (`HIL_POLL_INTERVAL_MS` = 1s statt der
  100ms von Last/Netzteil/CAN): ein voller microHIL-Zyklus braucht bis zu
  ~135ms (21 Kommandos, 6 davon mit ~10ms ADC-Latenz) und hätte im
  gemeinsamen 100ms-Takt die Abfrage aller anderen Geräte spürbar
  verlangsamt. AOUT1/2 bleiben bewusst bei "--" (kein `AOUT?`-Kommando zum
  Zurücklesen). `control_tab.on_device_known()` überspringt kind=="hil"
  explizit -- ohne diesen Guard hätte der bestehende else-Zweig (nur
  load/psu unterschieden, alles andere als CAN behandelt) fälschlich eine
  `CanControlGroup` für den microHIL angelegt. `MicroHilPanel.
  set_panel_color()` ergänzt, weil `DashboardWidget.set_panel_colors_enabled()`
  diese Methode unterschiedslos auf jedem Panel aufruft. Gegen ein
  angeschlossenes reales Gerät verifiziert (`*IDN?` → "microHIL,fw=0.1.0"),
  dabei nebenbei live bestätigt, warum die mA-Beschriftung oben mit Vorsicht
  zu genießen ist: bei BEIDEN 12V-OUT-Kanälen ausgeschaltet zeigte die
  Stromsense trotzdem ~400 "mA" (tatsächlich mV Rauschen einer floatenden
  ADC-Leitung) an.
  Kompaktansicht weiter verdichtet (Absprache): Analog IO (AIN+AOUT) UND
  die zu einer Gruppe zusammengefassten Relais+12V-OUT sitzen jetzt
  jeweils in einem 3x2-Raster statt einer einzeiligen Zeile -- spart
  Breite, ohne die Zeilenhöhe zu erhöhen, die ohnehin schon Digital IO
  vorgibt (`_ValueGrid(columns=3)` bzw. neu `_RelayPwr12Grid`: Relais 1-3
  in Zeile 1, Relais 4 + der komplette `_Pwr12Row` in Zeile 2 -- als zwei
  einfache Zeilen statt eines `QGridLayout` mit spaltenübergreifendem
  Widget, weil Qt dessen benötigte Breite nicht zuverlässig gleichmäßig
  auf die überspannten Spalten verteilt, siehe Kommentar in
  `_RelayPwr12Grid`). Beim Verifizieren dabei einen echten Bug in der
  Verdrahtung gefunden und behoben: `DeviceWorker._reconnect_hils()` fing
  nur `HilError` ab, `MicroHIL(port)` kann beim Öffnen des seriellen
  Ports aber auch pyserials rohe `SerialException`
  (`OSError`-Unterklasse) werfen (z. B. Port durch eine zweite
  App-Instanz belegt) -- ungefangen riss das den kompletten
  `_try_reconnect()`-Zyklus ab und verhinderte damit auch die
  Wiederverbindung von Last/Netzteil/CAN im selben Tick (an echter
  Hardware reproduziert: zweiter App-Prozess gegen dieselbe COM6). Jetzt
  wie ein `HilError` behandelt (loggen, überspringen, nächster
  `RECONNECT_INTERVAL_MS`-Tick versucht es erneut). Derselbe
  Codepfad-Musterfehler (`serial.Serial()` ungefangen in
  `HCS34xx.__init__`/`KoradKEL102.__init__`, nur die jeweilige
  `PowerSupplyError`/`LoadError` in `_reconnect_psus`/`_reconnect_loads`
  abgefangen) besteht vermutlich auch dort, aber unangetastet gelassen
  -- ausserhalb des microHIL-Verdrahtungsauftrags.
- **Baustein-Kopfzeile mit eigener Unternummerierung und Zusammenfassung**:
  Die Kopfzeile eines per "Baustein einfügen" hinzugefügten Bausteins zählt
  in der Spalte "#" jetzt normal in der Hauptsequenz mit, während die dazu
  gehörenden Zeilen eine eigene Unternummerierung bekommen (z.B. "4.1",
  "4.2" unter Kopfzeile "4"). Der Anfang dieser Zeilen ist zusätzlich als
  GANZES um 16px nach rechts verschoben (`BLOCK_MEMBER_INDENT_PX`): die
  Zelle "#" und das Gerät-Feld wandern als komplettes Element nach rechts,
  mit sichtbarer Leerfläche am Zeilenanfang, so dass die hierarchische
  Unterordnung unter die Kopfzeile erkennbar ist. Den Versatz nimmt die
  Gerät-Spalte in ihrer Breite auf (sie wird um denselben Betrag
  schmaler), damit ihr rechter Rand -- und damit jede folgende Spalte --
  an der normalen Position bleibt und die Datenspalten über alle Zeilen
  hinweg bündig vergleichbar sind. Umgesetzt über echte Widget-Geometrie
  statt Stylesheet-Padding (`_apply_member_row_shifts`), da Padding je nach
  Widget-Typ nur den Zell-INHALT einrückt: bei QComboBox/QDoubleSpinBox/
  QSpinBox/QLineEdit verschiebt es zwar die ganze Box, bei einfachen
  QWidget-Containern (Checkbox-/Prüfung-Zelle) dagegen nur deren Inhalt bei
  weiterhin voller Zellfüllung. Da QTableWidget die Geometrie seiner
  Zellen-Widgets bei jedem Layout (Scrollen, Spalten-Resize,
  Zeilenmutation) selbst zurücksetzt, hält ein Event-Filter den Versatz
  nach; die Spalte "#" ist kein Widget, sondern ein QTableWidgetItem und
  wird deshalb von einem eigenen Delegate (`_NumColumnDelegate`) versetzt
  gezeichnet. Die Kopfzeile selbst bleibt unverschoben und zeigt
  dauerhaft "Baustein"/Bausteinname/Schrittzahl (z.B. "2 Schritte") an --
  auch im aufgeklappten Zustand, statt wieder die rohen Geräte-/Aktion-/
  Wert-Felder ihres ersten Schritts freizugeben (`_sync_header_overlay`).
  Die Spalte "Dauer" der Kopfzeile zeigt statt der Dauer des ersten
  Baustein-Schritts die aufsummierte Gesamtdauer aller Baustein-Schritte an
  und ist nicht mehr editierbar; die Spalte "Prüfung" der Kopfzeile lässt
  sich ebenfalls nicht mehr bearbeiten und färbt sich stattdessen nach dem
  Gesamtergebnis aller im Baustein angelegten Prüfungen ein (grün nur, wenn
  alle bestanden haben, sonst rot) -- auch dies unabhängig vom
  Ein-/Ausklapp-Zustand (neue Klasse `_ReadonlyCellOverlay`,
  `_sync_duration_overlay`/`_sync_check_overlay`/
  `_update_block_check_aggregate` in `testcase_tab.py`).
- **Eigenes Increment-Verhalten der Pfeil-Buttons an Sollwert-Eingabefeldern**:
  Ein einfacher Klick auf Hoch/Runter an den Sollwert-Spinboxen im
  Control-Tab (Last: Sollwert; Netzteil: Spannung/Strom/OVP/OCP) ändert den
  Wert jetzt um 0,1, ein gehaltener Klick um 1,0 pro Schritt alle 0,2s,
  statt wie zuvor Qts eingebautes Klick-/Halte-Verhalten zu verwenden
  (siehe [FEATURES.md](FEATURES.md) Punkt 3). Neue Klasse
  `lab_gui/step_spinbox.py::SteppedDoubleSpinBox` (ersetzt `QDoubleSpinBox`
  in den betroffenen Feldern in `lab_gui/control_tab.py`), wertet die
  Maus-Events auf den Pfeil-Subcontrols selbst aus statt Qts internes
  Auto-Repeat zu nutzen; Tastatur-Pfeiltasten und Mausrad bleiben
  unverändert (dort gilt weiterhin `singleStep`).
- **Testablauf-Schritt „Warten“**: Neuer Kontrollfluss-Schritttyp im
  Testablauf-Editor (Menü „Zeile hinzufügen“ → „Warten“), der den
  Testablauf-Fortschritt beim Ausführen einfach um die angegebene
  Zeitspanne pausiert, ohne eine Geräteaktion auszulösen -- z.B. um vor
  einer Prüfung gezielt auf ein langsames Einschwingen zu warten. Zeile
  besteht nur aus einem Dauer-Feld (Sekunden) und
  Aktiv-Checkbox; Fortschrittsanzeige/Report zeigen „Warten (X s)“ wie bei
  den anderen Kontrollfluss-Schritten (`testcase_model.py`:
  `CONTROL_STEP_TYPES`/`CONTROL_STEP_LABELS`; `testcase_runner.py`:
  `_advance()`; `testcase_tab.py`; `run_report.py`; `block_dialog.py`).
- **Benutzerhandbuch / Hilfe**: Neuer Button „Hilfe“ im Einstellungen-Tab
  öffnet ein vollstaendiges Benutzerhandbuch, das Dashboard, alle vier
  Reiter (Steuerung/Testablauf/Verlauf/Einstellungen), den
  Sicherheits-Watchdog und die Statuszeile beschreibt (siehe
  [FEATURES.md](FEATURES.md) Punkt 3). Neues Modul
  `lab_gui/help_dialog.py` (`HelpDialog`) zeigt den Text ueber
  `QTextBrowser.setMarkdown()` direkt in der App an, statt einen
  externen Browser/PDF-Reader zu oeffnen -- funktioniert dadurch
  identisch im Dev-Betrieb und in der `.exe`. Der Anleitungstext liegt
  als mitgelieferte Markdown-Datei je Sprache unter neuem `lab_gui/help/`
  (`manual_de.md`/`manual_en.md`), gebuendelt nach demselben
  MEIPASS-Muster wie `translations/`/`icons/` (`LabControl.spec`:
  `datas`).
- **Wiederverwendbare Testcase-Bausteine**: Ein zusammenhaengender
  Zeilenbereich des Testablauf-Editors (z.B. ein Entladeprofil) laesst sich
  jetzt unter einem Namen als eigene Datei ablegen und in beliebiger Stelle
  desselben oder eines anderen Testablaufs wieder einfuegen, statt haeufige
  Schrittfolgen jedes Mal neu aufzubauen (siehe [FEATURES.md](FEATURES.md)
  Punkt 3). Neue Toolbar-Buttons „Baustein speichern…“/„Baustein
  einfügen…“ neben den bestehenden Laden/Speichern-Buttons
  (`lab_gui/testcase_tab.py`, `_save_block`/`_insert_block_from_file`);
  Zeilenbereich + Name werden im neuen `block_dialog.SaveBlockDialog`
  gewaehlt, das den Bereich per `testcase_model.validate_structure()` gegen
  strukturelle Unwucht prueft (z.B. eine Schleife ohne ihr „Ende“ im Bereich)
  und den OK-Button dafuer sperrt. Eigenes Dateiformat
  `testcase_model.save_block`/`load_block` (`"labor-testcase-block"`,
  zusaetzlich zum Schritte-Array mit Namen versehen), abgelegt unter dem
  neuen Verzeichnis `blocks/` neben `testcases/`, damit ein Baustein nicht
  versehentlich ueber „Testablauf laden…“ als vollstaendiger Ablauf geoeffnet
  werden kann. Ein eingefuegter Baustein (ab zwei Zeilen) erscheint im Editor
  standardmaessig eingeklappt auf nur seine erste Zeile reduziert, mit
  Klapp-Pfeil-Icon in der Zeilennummer-Spalte zum Auf-/Zuklappen; im
  aufgeklappten Zustand sind die uebrigen Baustein-Zeilen wie ein
  Schleifen-/Wenn-Rumpf zusaetzlich eingerueckt. Rein editorseitige
  Gruppierung (neue Klasse `testcase_tab._BlockGroup`) ohne Einfluss auf
  Testschritt-Daten, Speichern oder Ausfuehrung -- verborgene Zeilen bleiben
  ganz normal Teil von `steps()`; waehrend eines Testlaufs klappt eine
  eingeklappte Gruppe automatisch auf, sobald ihr laufender Schritt erreicht
  wird (`_reveal_row`), damit der Fortschritt sichtbar bleibt.
- **Platzhalter-Kachel „Kein Gerät verbunden"**: Dashboard und Control-Tab
  zeigen jetzt eine graue Hinweis-Kachel, solange kein einziges Gerät (weder
  Last noch Netzteil) verbunden ist -- neues Modul `lab_gui/no_device_tile.py`
  (`NoDeviceTile`), eingebunden in `DashboardWidget`/`ControlTab`
  (`_update_empty_tile`, aufgerufen bei jedem Online-/Offline-Wechsel).
  Hintergrundfarbe (`#9e9e9e`) ist bewusst fest verdrahtet statt aus
  `theme.Palette` -- bleibt dadurch in beiden Themes und unabhängig von
  individuellen Panel-Farben (`panel_color.py`) immer gleich grau.
- **Dashboard-Panel bleibt nach dem Trennen stehen (ausgegraut)**: Ein
  einmal bekanntes Geräte-Panel im Dashboard verschwindet beim Trennen nicht
  mehr, sondern wird fest grau eingefärbt (dieselben Farben wie die
  „Kein Gerät verbunden"-Kachel, siehe oben) und bekommt oben rechts ein
  „Verbindung getrennt"-Icon (`mdi.lan-disconnect`) --
  `_DevicePanel.set_online` (`dashboard.py`), Position per `resizeEvent`
  nachgeführt. Die zuletzt bekannte Kachel bleibt damit als Erinnerung
  sichtbar, statt spurlos zu verschwinden. Die Platzhalter-Kachel
  „Kein Gerät verbunden" richtet sich dadurch jetzt danach, ob JEMALS ein
  Gerät bekannt wurde, nicht mehr nach dessen Online-Status. Im Control-Tab
  bleibt das bisherige Verhalten (Sektion verschwindet beim Trennen)
  unverändert.
- **Button „Gerätezuordnung löschen" im Einstellungen-Tab**: Setzt alle
  gespeicherten Geräte-Namen (`device_registry.DeviceRegistry.reset_all`),
  Sicherheits-Grenzwerte und Panel-Farben (`settings.Settings.
  reset_device_settings`) auf die Standardwerte zurück, mit
  Rückfrage (`settings_tab.py`, `QMessageBox.question`, analog zu
  `timeline_tab._on_recording_clear_clicked`). Wirkt sofort live, kein
  Neustart nötig, und unterscheidet zwei Fälle je zuvor bekanntem Gerät
  (`main_window._on_reset_devices_requested`): ein AKTUELL VERBUNDENES Gerät
  bekommt nur einen frischen Standardnamen (über `DeviceRegistry.
  on_device_added`, wie beim allerersten Verbinden — darüber laufen
  Dashboard/Control-Tab/Testablauf/Verlauf/Statusleiste/Einstellungen-Tab
  automatisch über die bestehende `device_known`-Verkabelung mit), ein NICHT
  verbundenes Gerät (z.B. eine ausgegraute Dashboard-Kachel) wird dagegen
  komplett vergessen (`main_window._forget_device`, neue
  `forget_device()`-Methode in `dashboard.py`/`control_tab.py`/
  `settings_tab.py`/`testcase_tab.py` sowie Aufräumen der Statuszeile) —
  ohne diese Unterscheidung blieb ein getrenntes Gerät trotz Klick auf den
  Button überall sichtbar stehen, nur umbenannt statt vergessen.
- **Last-Modus im Dashboard-Panel**: Das Dashboard-Panel der elektronischen
  Last zeigt jetzt zusätzlich zu Spannung/Strom/Leistung den aktuell aktiven
  Betriebsmodus an (CC/CV/CR/CW/SHORT), analog zur bestehenden CC/CV-Anzeige
  beim Netzteil. Neues `DeviceWorker`-Signal `load_function_state`
  (`device_worker.py`, fragt `KoradKEL102.get_function()` pro Poll-Zyklus
  sowie sofort nach dem Verbinden ab) → `DashboardWidget.set_load_mode`
  (`dashboard.py`), inkl. Mapping der SET-Codes (`CURR/VOLT/RES/POW`) und der
  von echter Hardware zurückgelieferten Kurzform (`CC/CV/CR/CW`) auf dieselbe
  Anzeige (`LOAD_MODE_SHORT`).
- **Individuelle Panel-Hintergrundfarben (Dashboard/Control)**: Jedes
  Geräte-Panel kann über einen neuen Paletten-Button im Panel-Header eine von
  7 Akzentfarben bekommen (Blau/Türkis/Grün/Orange/Violett/Pink/Grau, je
  Theme eigens abgestimmt) oder „Kein (Standard)". Die Farbe gilt pro
  Geräte-ID und wird in Dashboard und Control-Tab synchron angezeigt, damit
  ein Gerät überall an derselben Farbe erkennbar bleibt. Global
  ein-/ausschaltbar im Einstellungen-Tab (Standard: aus); die Auswahl bleibt
  beim Ausschalten gespeichert. Neues Modul `lab_gui/panel_color.py`
  (`PanelColorButton`, `apply_panel_tint`), Farbwerte in
  `theme.Palette.panel_tints`.
- **Testablauf: Plus- und Menü-Klick am „Zeile hinzufügen"-Button getrennt**:
  Ein Klick auf das Plus-Icon fügt jetzt direkt eine neue Aktionsschritt-Zeile
  ein, ohne das Dropdown-Menü zu öffnen; ein Klick auf den Menü-Pfeil öffnet
  wie bisher das Auswahlmenü (Schleife/Solange/Wenn/…). Neue Klasse
  `SplitIconButton` (`lab_gui/icons.py`, `QToolButton` mit
  `MenuButtonPopup`-Modus statt `IconButton`/`QPushButton`, das Icon- und
  Menü-Klick nicht unterscheiden kann) — nur für diesen Button verwendet
  (`lab_gui/testcase_tab.py`).
- **Aufnahme-Start/Stopp zu einem Button vereint**: Statt getrennter
  „Aufnahme starten"/„Aufnahme stoppen"-Buttons gibt es im Verlauf-Reiter
  jetzt einen einzigen Button — statisch rot, solange keine Aufnahme läuft,
  blinkt rot während der Aufnahme (`lab_gui/timeline_tab.py`). Dafür bekam
  `IconButton` eine `set_color_override()`-Methode für eine vom Theme
  unabhängige Icon-Farbe (`lab_gui/icons.py`).
- **Aufnahme zeichnet nur noch Diagramm-zugeordnete Signale auf**: Bisher
  zeichnete `Recorder` Messwerte aller bekannten Geräte auf, unabhängig
  davon, ob sie einem Diagramm im Verlauf-Reiter zugeordnet sind. Jetzt
  werden nur Signale aufgezeichnet, die aktuell mindestens einem Diagramm
  zugeordnet sind (`Recorder.set_active_signals`,
  `TimelineTab.active_signals_changed`/`active_signal_keys`). **Achtung**:
  Solange kein Signal einem Diagramm zugeordnet ist (Startzustand mit leerem
  Diagramm), zeichnet eine gestartete Aufnahme zunächst nichts auf.
- **Desktop-Benachrichtigung bei Lauf-Ende/Fehler**: Über
  `QSystemTrayIcon.showMessage` (nur wenn ein System-Tray verfügbar ist —
  auf dem Kiosk-Pi ohne Taskleiste bleibt die Funktion ein stilles No-Op),
  ein-/ausschaltbar im Einstellungen-Tab (Standard: an). Praktisch bei
  langen unbeaufsichtigten Läufen (z.B. Akku-Zyklen über Nacht).
- **Arbiträrsignal-Generator: Dreieck- und Sägezahn-Signalform, einstellbarer
  Tastgrad beim Rechtecksignal**: Zusätzlich zu Sinus/Rechteck stehen jetzt
  Dreieck- und Sägezahn-Kurven zur Verfügung; beim Rechtecksignal lässt sich
  der Tastgrad (Anteil High-Phase) statt des bisher fest verdrahteten 50/50
  einstellen (`TestStep.arb_duty`, `lab_gui/testcase_model.py::arb_value`,
  neues Tastgrad-Feld in `lab_gui/signal_dialog.py`, nur bei Rechteck
  sichtbar).
- **Verlauf-Diagramme: vertikale Gitterlinien + feste Y-Achsen-Skalierung**:
  Diagramme zeigen jetzt zusätzlich zu horizontalen auch vertikale
  Gitterlinien. Die Y-Achsen-Skalierung lässt sich je Diagramm per neuem
  Button im Diagramm-Header von automatisch (bisheriges Verhalten) auf feste,
  selbst gesetzte Wertebereiche umschalten (`lab_gui/timeline_tab.py`,
  `_ScopeChart.set_y_mode`/`set_fixed_range`, neuer `_YAxisDialog`) — gilt
  bewusst nur für die laufende Session, keine Persistenz über
  `timeline_layout.json`.
- Version auf 0.8.0 angehoben.
- **Bootloader-Splash beim .exe-Start**: Die Onefile-.exe entpackt sich bei
  jedem Start komplett in ein Temp-Verzeichnis, bevor Python überhaupt läuft
  — bisher ohne jede Rückmeldung, fühlte sich wie ein Hänger an. Ein
  PyInstaller-`Splash` (`LabControl.spec`, Bild aus
  `tools/generate_splash.py`) erscheint jetzt bereits während dieser Phase
  und wird von `lab_gui/main.py` (`pyi_splash.close()`) geschlossen, sobald
  das Hauptfenster steht. Im Dev-Betrieb ohne Onefile-Build ein No-Op.
- **.exe-Größe von 258 MB auf ~92 MB reduziert**: Der PySide6-PyInstaller-Hook
  bündelte bisher ungenutzte Qt-Submodule mit — allein `Qt6WebEngineCore.dll`
  war 205 MB groß, dazu QtQml/QtQuick/Qt3D/QtCharts/QtLocation/virtuelle
  Tastatur, obwohl nichts davon im Programm verwendet wird (reines
  QtWidgets-Programm). Jetzt explizit über `excludes` in
  `LabControl.spec` ausgeschlossen — das reduziert nebenbei auch die
  Onefile-Entpackzeit bei jedem Start spürbar. `pandas`/`numexpr` bewusst
  NICHT ausgeschlossen: `asammdf` importiert `pandas` fest auf Modulebene
  (`asammdf/blocks/mdf_v4.py`), ein Ausschluss hätte den MF4-Export
  gebrochen.
- **GitHub-Actions-Build nutzt jetzt dieselbe `.spec`-Datei wie der lokale
  Build**: Der Workflow (`.github/workflows/build-exe.yml`) rief PyInstaller
  bisher direkt per CLI-Flags auf, komplett unabhängig von den lokalen
  `.spec`-Dateien — Splash und die Qt-Submodul-`excludes` (siehe oben)
  hätten sich dadurch NICHT auf die automatisch veröffentlichten Releases
  ausgewirkt. Neue, versionsdynamische `LabControl.spec` (liest die
  Versionsnummer zur Baubauzeit aus `lab_gui/version.py`, statt sie wie
  bisher im Dateinamen und `name=` hart zu verdrahten) ersetzt sowohl die
  alten, pro Version manuell angelegten `.spec`-Dateien als auch die
  CLI-Flags im Workflow (`pyinstaller LabControl.spec`). Einzige `.spec`-
  Datei, die nicht mehr über `*.spec` in `.gitignore` ausgeschlossen ist
  (die CI braucht sie beim Checkout).
- **Pfeil-Icons an Zahlenfeldern besser erkennbar**: Die Auf/Ab-Pfeile an
  Eingabefeldern (z.B. Sollwerte) waren mit 10×10px auf dem Touch-Kiosk kaum
  als Pfeil erkennbar und nicht themefähig (feste PNG-Datei, keine Bindung an
  die Textfarbe der aktiven Palette). Werden jetzt aus `qtawesome` erzeugt
  (`mdi.chevron-up`/`mdi.chevron-down`, wie alle anderen Icons im Programm)
  statt als statische Datei gepflegt — dadurch größer (14×14px) und
  automatisch farblich zur aktiven Palette passend (`lab_gui/theme.py`).
- **Software-Presets: 5 feste, geräteübergreifende Preset-Plätze**: Ersetzt
  die frühere, rein geräteseitige PSU-Preset-Funktion (P1/P2/P3 auf dem
  HCS-34xx selbst) durch eine neue Preset-Leiste ganz oben im Control-Tab
  (`lab_gui/presets.py`: `PresetStore`, `lab_gui/control_tab.py`:
  `PresetBar`). 5 Plätze, lokal als JSON gespeichert; jeder Platz speichert
  je aktuell sichtbarem Gerät (Last und/oder Netzteil, auch mehrere
  gleichzeitig) Sollwerte UND Schaltstatus (Last-Eingang/PSU-Ausgang)
  gemeinsam. Jeder Platz ist ein größerer (`lab_gui/control_tab.py`:
  `_PresetSlotButton`), dezent hervorgehobener Haupt-Button (Preset laden)
  mit zwei kleinen Sub-Buttons Speichern (übernimmt den
  aktuellen Zustand aller sichtbaren Geräte-Panels) und Umbenennen, die als
  Ecken-Buttons oben rechts bzw. unten rechts optisch zum Haupt-Button
  gehören statt in einer eigenen Reihe daneben zu stehen. „Laden" schreibt
  sofort auf die Hardware (inkl. Ein-/Ausschalten) statt nur die
  Eingabefelder vorzubelegen — ein gespeicherter Schaltstatus lässt sich
  nicht sinnvoll nur anzeigen, ohne ihn auch anzuwenden. Es gibt dafür keine
  separate Preset-Zeile mehr in den einzelnen Geräte-Panels (Last/Netzteil).
  Die Hervorhebung nutzt bewusst denselben abgetönten Farbton wie die
  individuellen Geräte-Panel-Farben (`Palette.panel_tints`, fix "blue") statt
  des vollen Theme-Akzenttons — letzterer wirkte als Dauerfläche zu grell.
- Version auf 0.9.0 angehoben.
- Version auf 0.9.3 angehoben (bündelt u.a. mehrere an echter Hardware
  verifizierte Fixes, siehe [BUGS_GESCHLOSSEN.md](BUGS_GESCHLOSSEN.md)).

### Geändert
- **Einstellungen-Tab in Unterreiter aufgeteilt (Allgemein/Geräte/CAN-Bus/
  Sicherheit)**: Die bisher rein durch Trennlinien gegliederte, mit
  wachsender Geräteanzahl unübersichtlich gewordene lange Liste ist jetzt ein
  verschachteltes `QTabWidget` (`SettingsTab._build_*_page()`), jeder
  Unterreiter einzeln scrollbar (neuer Helfer `settings_tab._scrollable()`,
  analog zur bestehenden `QScrollArea` in `control_tab.py`) statt den
  gesamten Tab bei vielen Geräten (Sicherheits-Grenzwerte, Geräte-Info)
  vertikal wachsen zu lassen. Rein interne Umstrukturierung — die öffentliche
  Schnittstelle von `SettingsTab` (Signale, `on_device_known()`/
  `set_*()`-Methoden) ist unverändert, `main_window.py` musste nicht
  angepasst werden.
- **Simulationsmodus nur noch im Dev-Betrieb verfügbar**: In der von
  PyInstaller gebauten Release-`.exe` ist die Option im Einstellungen-Tab
  jetzt komplett ausgeblendet, `Settings.simulation_mode` liefert dort
  zusätzlich hart `False` (auch falls eine ältere `settings.json` noch
  `true` enthält) — verhindert, dass ein Release-Build versehentlich mit
  simulierten statt echten Geräten läuft (siehe [FEATURES.md](FEATURES.md)
  Punkt 4). Unterscheidung über `sys.frozen`, neue Konstante
  `paths.IS_FROZEN`, analog zum bereits bestehenden Muster in
  `paths.app_dir()`.
- **Einstellungen-Tab: thematisch gruppiert + Buttons nicht mehr volle
  Breite**: Dünne Trennlinien (neue Helfer `settings_tab._separator()`)
  gliedern den Tab jetzt in Simulationsmodus / Darstellung (Dark Mode,
  Benachrichtigungen, Panel-Farben, Sprache) / Hilfe / Geräteverwaltung
  („Gerätezuordnung löschen") / Sicherheit (Grenzwerte). Die Trennlinie vor
  dem Simulationsmodus wird in der Release-`.exe` zusammen mit der
  (ohnehin ausgeblendeten) Option selbst versteckt, sonst stünde dort eine
  Linie ohne Inhalt darüber. „Hilfe"- und „Gerätezuordnung löschen"-Button
  sind jetzt (neuer Helfer `settings_tab._button_row()`, analog zur
  bestehenden `language_row`) nur noch so breit wie ihr Text statt über die
  volle Tab-Breite gestreckt — `QPushButton` hat standardmäßig eine
  horizontale `Minimum`-SizePolicy (kann wachsen), die ihn in einem
  `QVBoxLayout` ohne einschränkenden Wrapper auf die volle verfügbare
  Breite zieht.
- **„Panel-Farbe wählen…"-Button im Control-Tab nur noch bei aktivierten
  individuellen Panel-Farben sichtbar**: Vorher stand der Button in jeder
  Geräte-Sektion, auch wenn die Option „Individuelle Panel-Hintergrundfarben"
  im Einstellungen-Tab ausgeschaltet war — eine Auswahl anzubieten, die
  gerade gar nicht wirkt, war irreführend. Neue Methode
  `LoadControlGroup.set_colors_enabled`/`PsuControlGroup.set_colors_enabled`
  (`lab_gui/control_tab.py`), aufgerufen von `ControlTab.
  set_panel_colors_enabled` (bestehender globaler An/Aus-Schalter) und für
  neu hinzukommende Geräte direkt in `ControlTab.on_device_known`.

### Entfernt
- **Testablauf-Aktion „Preset P1/P2/P3 abrufen"**: Griff auf die
  geräteseitigen HCS-34xx-Presets zu (`hcs34xx/driver.py: recall_memory`);
  im Control-Tab gab es dafür schon länger keinen Button mehr, nur noch diese
  Aktion im Testablauf-Editor. Durch die neuen Software-Presets (siehe oben)
  ersetzt — die sind bewusst nicht im Testablauf-Editor nutzbar, nur im
  Control-Tab. Bestehende Testablauf-Dateien mit dieser Aktion lassen sich
  weiterhin öffnen (unbekannter Aktionscode fällt beim Bearbeiten der Zeile
  auf die erste verfügbare Aktion zurück, kein Absturz).

### Behoben
- **Netzteil: Spannungs- und Strombegrenzung waren fest auf 60 V / 10 A verdrahtet
  statt an die Nennwerte des Geräts gebunden (0.12.1, Nutzerfeedback).** Ein
  Netzteil 16 V / 30 A ließ sich nur bis 10 A einstellen (die OCP-Schwelle sogar
  nur bis 11 A) und bot dabei 60 V an, obwohl es 16,2 V liefert. Das Gerät meldet
  seine Nennwerte selbst (`GMAX`, hier 16,2 V / 33,0 A), der Treiber las sie auch
  aus -- nur wurden sie nirgends benutzt.
  - **`DeviceWorker.psu_ratings`** (neu) meldet die Nennwerte beim (Wieder-)
    Verbinden, vor OVP/OCP, damit die Felder erst ihren Bereich bekommen und die
    Schwellen dann hineinpassen.
  - **Steuerfeld** (`PsuControlGroup.set_ratings`): Spannung, Strom, OVP und OCP
    gehen bis zum Nennwert des jeweiligen Geräts -- nach oben (33 A statt 10 A)
    **und nach unten** (16,2 V statt 60 V). Die Mindestspannung von 1 V bleibt, das
    Gerät nimmt darunter nichts an.
  - **Sicherheits-Grenzwerte** (Einstellungen -> Sicherheit) folgen ebenfalls den
    Nennwerten. Liegt ein gespeicherter Grenzwert darüber, klemmt ihn die Spinbox
    und der gespeicherte Wert folgt der Anzeige -- ein Grenzwert oberhalb dessen,
    was das Gerät liefern kann, war ohnehin wirkungslos; die Klemmung geht also in
    die sichere Richtung.
  - **Testeditor:** die statischen Rahmen sind Obergrenzen für die ganze
    Gerätefamilie und ein Gerät, das (noch) nichts gemeldet hat: Strom jetzt bis 40 A
    (`testcase_model.ACTION_VALUE_RANGE`, `safety.SAFETY_LIMIT_FIELDS`). Zusätzlich
    warnt die Wertebox, wenn ein Sollwert über dem Maximum des gewählten Netzteils
    liegt.
  - **Fernsteuerung:** `remote_actions.validate`/`describe` ersetzen den statischen
    Rahmen durch den Nennwert des Geräts (`LiveState.on_psu_ratings`); die
    Kachel-Antwort nennt ihn als `ratings`. Ein 16-V-Netzteil weist 20 V ab, ein
    30-A-Netzteil nimmt 25 A an. Ohne gemeldete Nennwerte gilt der statische Rahmen.
  - **Verifiziert am Mock:** die Kette Worker -> Steuerfeld/Sicherheits-Grenzwerte/
    Testeditor/Fernsteuerung mit dem Mock (60 V / 10 A) und mit erzwungenen
    16,2 V / 33 A; 25 A und 20 V über die Netzwerk-Schnittstelle. Die echten
    Nennwerte des Geräts (16,2 V / 33,0 A) wurden per direktem Treiberzugriff
    ausgelesen. **Noch offen:** die laufende App mit dem echten Netzteil -- die
    COM-Ports waren beim Test von einer laufenden `LabControl_v0.12.0.exe`
    belegt.
- **CAN/Vector: Eigene, vom Controller mangels ACK automatisch wiederholte
  Sendeversuche erschienen faelschlich als eingehende Botschaften in der
  Live-Traffic-Tabelle (Nutzerfeedback, live an echter Vector-Hardware
  beobachtet: identische Botschaft laeuft endlos auf beiden konfigurierten
  Kanaelen auf, Interface-LED zeigt CanErr).** Kein Bug im eigentlichen
  Retry-Verhalten selbst -- ein CAN-Controller wiederholt einen gesendeten
  Frame automatisch auf Protokollebene, solange kein zweiter Busteilnehmer
  das ACK-Bit setzt (bestaetigt: Bus korrekt terminiert, aber bewusst ohne
  zweiten Teilnehmer betrieben) -- ABER `CanBus.recv()` (can_bus/driver.py)
  gab bisher jede Nachricht aus derselben Empfangs-Queue ungeprueft als
  "empfangen" weiter. python-cans Vector-Backend liefert ueber dieselbe
  Queue (`xlReceive`) neben echten RX-Frames auch TX-Bestaetigungen EIGENER
  gesendeter Frames -- markiert per `msg.is_rx=False`
  (can/interfaces/vector/canlib.py, Flag `XL_CAN_MSG_FLAG_TX_COMPLETED`),
  inklusive jedes einzelnen automatischen Wiederholungsversuchs. `CanBus.
  recv()` ueberspringt jetzt Nachrichten mit `is_rx=False`, bevor sie an
  device_worker.py weitergereicht werden. Fuer slcan/PCAN ein No-Op (dort
  bleibt `is_rx` beim python-can-Standardwert `True`, da diese Backends kein
  eigenes TX-Bestaetigungs-Event ueber recv() liefern). Behebt NICHT das
  zugrundeliegende Verhalten (der Controller wiederholt ungeachtet dessen
  weiter, bis ein ACK kommt oder die Verbindung neu aufgebaut wird -- reines
  Bus-/Protokollverhalten, kein Softwarefehler) -- macht es aber korrekt
  sichtbar statt es als echten RX-Verkehr misszudeuten. Per Offscreen-Test
  mit einem simulierten Vector-Bus-Objekt verifiziert (drei is_rx=False-
  Events werden uebersprungen, der darauffolgende echte RX-Frame korrekt
  geliefert, leere Queue weiterhin `None`). Noch nicht gegen echte
  Vector-Hardware durch den Nutzer bestaetigt.
- **CAN: In den Einstellungen geloeschtes Interface blieb als ausgegraute
  "getrennt"-Kachel im Dashboard/Control-Tab stehen, statt komplett zu
  verschwinden (Nutzerfeedback).** Last/Netzteil/HIL duerfen so eine graue
  Karteileiche nach dem Trennen bewusst behalten (echtes Hotplug, siehe
  main_window._replay_known_devices) -- CAN-Interfaces haben aber KEIN
  Hotplug (siehe device_worker.py-Modulkommentar): ein device_id wird
  ausschliesslich ueber die Konfigurationsliste im Einstellungen-Tab
  bekannt. Ein geloeschter Eintrag hatte bisher trotzdem keinerlei
  Aufraeum-Effekt auf DeviceRegistry/Dashboard/Control-Tab/Testablauf --
  genau denselben, bereits einmal fuer den "Geraetezuordnung loeschen"-
  Button geloesten Bug (siehe dashboard.DashboardWidget.forget_device), nur
  diesmal fuer eine einzelne geloeschte CAN-Zeile statt fuer alle Geraete
  auf einmal. Neue main_window._on_can_configs_changed() vergleicht bei
  jeder Aenderung der CAN-Konfiguration die neue Liste gegen alle der
  Registry bekannten CAN-device_ids (aktuell verbunden ODER als graue
  Kachel aus einer frueheren Sitzung bekannt) und vergisst jedes fehlende
  vollstaendig -- ueber denselben forget_device()-Pfad, den auch der
  globale Reset-Button nutzt (DeviceRegistry bekommt dafuer eine neue
  forget()-Methode fuer genau EIN Geraet statt aller). SIM_CAN_ID
  (Simulationsmodus) bewusst ausgenommen, da es nie aus dieser
  Konfigurationsliste stammt. Per Offscreen-Funktionstest verifiziert
  (Geraet ueber device_known simuliert bekannt gemacht, Kachel/Sektion/
  Registry-Eintrag entstehen wie erwartet; nach simuliertem Zeilen-Loeschen
  sind alle drei restlos verschwunden). Noch nicht in der laufenden App
  durch den Nutzer bestaetigt.
- **CAN: Fehlgeschlagene Verbindung (z.B. SLCAN-Interface) tauchte nirgends
  in der App auf -- weder Dashboard noch Control-Tab noch sonstwo
  (Nutzerfeedback).** War kein Anzeige-Bug in Dashboard/Control-Tab (deren
  Kachel-/Sektions-Erzeugung ist generisch je device_id, unabhaengig vom
  CAN-Interface-Typ -- per gezieltem Funktionstest gegen device_worker.
  DeviceWorker.set_can_configs() bestaetigt), sondern eine tatsaechlich
  gescheiterte Verbindung: `_reconnect_can()` fing `CanConnectionError`
  bisher AUSSCHLIESSLICH mit `logger.warning(...)` ab -- sichtbar nur in
  `labdash.log`, nirgends in der GUI. Ein konkreter Fall stand bereits im
  Log: `CAN-Interface can:slcan:COM4 nicht erreichbar: ... PermissionError
  (13, 'Zugriff verweigert', ...)` -- COM4 war durch einen anderen Prozess
  belegt, die App versuchte lautlos alle drei Sekunden erneut, ohne das
  jemals irgendwo erkennbar zu machen. Exakt dasselbe Muster wie beim
  fruehen Vector-`app_name`-Bug ("das Interface tauchte in der GUI schlicht
  nie auf"), nur diesmal fuer echte Verbindungsfehler statt Discovery.
  Neues Signal `DeviceWorker.can_connect_error(device_id, message)` (in
  `_reconnect_can()` UND im bestehenden Trennungs-Pfad in `_poll()`
  emittiert) macht das jetzt sichtbar: die CAN-Bus-Tabelle im
  Einstellungen-Tab bekommt eine neue Status-Spalte, die bei einer
  konfigurierten, aber (noch) nicht erreichbaren Zeile ein Warnsymbol mit
  dem Fehlertext als Tooltip zeigt -- verschwindet automatisch, sobald die
  Verbindung klappt (`can_connected`) oder die Zeile bearbeitet wird (alter
  Fehler waere sonst irrefuehrend). Per Offscreen-Funktionstest verifiziert
  (eigenes Skript: `set_can_configs`/`_reconnect_can` mit ungueltigem Port
  ausgeloest, Icon+Tooltip erscheinen, verschwinden nach erfolgreichem
  Connect bzw. Zeilen-Edit). Noch nicht in der laufenden App/an echter
  Hardware durch den Nutzer bestaetigt -- insbesondere bleibt offen, was
  COM4 auf dessen Rechner tatsaechlich blockiert.
- **CAN-Mock: Live-Traffic-Tabelle im Control-Tab lief im Simulationsbetrieb
  scheinbar endlos mit Botschaften voll (Nutzerfeedback).** Ursache lag in
  `can_bus/mock.py`: `MockCanBus.recv()` ignorierte den `timeout`-Parameter
  komplett und lieferte bei JEDEM Aufruf sofort einen neuen Demo-Frame,
  statt wie der reale `CanBus.recv()` (`can_bus/driver.py`) bei leerem Bus
  `None` zurückzugeben. `DeviceWorker._poll()` (`lab_gui/device_worker.py`)
  ruft `recv(timeout=0.0)` im 100-ms-Takt bis zu `CAN_DRAIN_LIMIT`-mal (32)
  auf und hängt jeden Treffer sofort an die Live-Traffic-Tabelle im
  Control-Tab an (`control_tab.CanControlGroup.append_frame`) -- im
  Mock-Betrieb also ca. 320 "neue" Frames pro Sekunde, unabhängig davon, ob
  überhaupt etwas gesendet wurde. `MockCanBus` liefert jetzt nur noch alle
  `DEMO_INTERVAL_S` (0,5 s) einen Frame und sonst `None`, wie ein echter,
  gerade ruhiger Bus. Bisher nur per Codelektüre/Nachvollzug der Poll-Logik
  verifiziert -- noch nicht in der laufenden App bestätigt (betrifft nur den
  Mock, keine echte CAN-Hardware).
- **CAN: In der gebauten .exe fehlten sämtliche python-can-Backends --
  Ursache von "Keine Kanäle gefunden" (v0.9.17).** python-can lädt seine
  Interface-Backends nicht per normalem `import`, sondern zur Laufzeit über
  Modulnamen als String (`can.interfaces.BACKENDS` →
  `importlib.import_module`). PyInstallers statische Analyse sieht solche
  Importe nicht, und weder python-can noch pyinstaller-hooks-contrib liefern
  dafür einen Hook -- in `LabControl_v0.9.16.exe` war nachweislich das Paket
  `can.interfaces` enthalten, aber kein einziges Backend (`grep` auf die
  .exe: 0 Treffer für `can.interfaces.vector`/`pcan`). `detect_available_
  configs()` verschluckt den ImportError pro Interface-Typ und liefert
  wortlos eine leere Liste, weshalb der Fehler nur als "Keine Kanäle
  gefunden" sichtbar war -- und aus dem Quellcode heraus prinzipiell nie
  reproduzierbar, weil dort alle Backends normal importierbar sind.
  `LabControl.spec` setzt jetzt `hiddenimports` aus
  `can_bus.driver.INTERFACE_LIST` ab (nicht hart verdrahtet, damit ein
  später ergänzter Interface-Typ nicht erneut still aus dem Build fällt).
- **CAN: "Keine Kanäle gefunden" nannte den Grund nicht.** Ein nicht
  ladbares Backend sah exakt aus wie "kein Gerät angeschlossen" -- beide
  Fehlerpfade waren lautlos, was die Ursachensuche oben lange blockiert hat.
  Neu: `CanBus.backend_problem()` unterscheidet beides, `discover_configs()`
  loggt den Grund und füllt optional ein `errors`-Dict, und der Settings-Tab
  zeigt ihn in der Meldung an.
- **CAN/Vector: Kanäle wurden über eine fremde CANalyzer-Konfiguration statt
  über die Hardware aufgelöst.** `python-can`s `VectorBus` defaultet
  `app_name` auf `"CANalyzer"`; da `can_bus/driver.py` das nie überschrieb,
  bedeutete `channel=0` nicht "Kanal 0 des angeschlossenen Geräts", sondern
  "der Kanal, den die Vector Hardware Config der Anwendung *CANalyzer* auf
  Position 0 zugewiesen hat". Ohne eingerichtete CANalyzer-Anwendung
  scheiterte damit jeder Verbindungsversuch (`xlGetApplConfig failed`, im
  `DeviceWorker` nur als Log-Warnung sichtbar -- das Interface tauchte in der
  GUI schlicht nie auf); war sie auf ein anderes Gerät gemappt, verband sich
  LabControl klaglos mit der falschen Hardware (Status "verbunden", aber nie
  ein Frame). `_vector_bus_kwargs()` setzt jetzt immer `app_name=None` und
  bindet den Kanal über die Seriennummer.
- **CAN/Vector: Kanalauswahl bot mehrdeutige, doppelte Nummern an.**
  `discover_configs()` meldete den Hardware-Kanal (0/1 je Gerät), der
  Verbindungsaufbau erwartete aber einen globalen Index über alle
  Vector-Geräte -- an einer VN1610 samt virtuellen Kanälen ergab die Auswahl
  dadurch viermal nur "0"/"1", ununterscheidbar, und die beiden virtuellen
  Kanäle waren überhaupt nicht erreichbar. Kanäle werden jetzt als
  eindeutiges Token `"<seriennummer>:<hw_kanal>"` geführt und im
  Settings-Tab mit sprechendem Namen angeboten ("VN1610 Channel 1
  (S/N 75816)"). Bestehende `settings.json` mit reiner Kanalnummer bleiben
  lauffähig (als globaler Index). An echter VN1610 verifiziert: alle vier
  Kanäle verbinden, Frame-Versand/-Empfang über `DeviceWorker` geprüft.
- **microHIL: PWR12-1/CURR1/CURR2 blieben in der GUI gesperrt, obwohl das
  Board längst repariert ist.** `KNOWN_HARDWARE_DEFECTS["2065386A5631"]`
  (siehe `microhil/driver.py`) stammte aus einer Session, in der Q22+Q28
  (PWR12-1) und U18/U19 (CURR1/CURR2) am realen Board tatsächlich defekt
  bzw. nicht bestückt waren -- alle drei sind seit 2026-09-08 repariert
  und real kalibriert (microHIL-Repo, `docs/hardware-notes.md`/
  `calibration.md`), der Eintrag war seitdem veraltet und sperrte
  funktionierende Kanäle grundlos. Eintrag entfernt.
- **CAN-Bus: „Zeit (s)"-Spalte im Control-Tab-Traffic-Log zeigte an echter
  Hardware eine riesige, abgeschnittene Zahl statt einer kleinen
  Sekundenangabe.** Ursache: `CanBus.recv()` reichte `msg.timestamp` von
  `python-can` unveraendert durch -- dessen Referenzpunkt ist
  backend-abhaengig; beim Vector-Backend (an echter VN1610-Hardware
  verifiziert, Loopback-Test Kanal 0↔Kanal 1) ist das Unix-Epoch-Zeit
  (~1,79 Mrd.), nicht die vom `CanControlGroup.append_frame`-Tabellenkopf
  ("Zeit (s)") und von `MockCanBus` (liefert kleine
  `time.monotonic()`-relative Werte) erwartete kleine Zahl -- im Mock-Modus
  daher nie aufgefallen. `CanBus` merkt sich jetzt den Verbindungszeitpunkt
  (`_opened`) und liefert `timestamp` als Sekunden seit dem Oeffnen, wie
  `MockCanBus` es bereits tat (`can_bus/driver.py`).
- **Testablauf-Editor: Pfeil-Buttons schoben eine Zeile in einen
  eingeklappten Baustein hinein statt ihn zu überspringen**:
  `_move_selected_row()` kannte Bausteine bisher gar nicht und verschob
  stur um eine Tabellenzeile -- landete eine normale Zeile dabei auf einer
  (bei eingeklappten Bausteinen unsichtbaren) Mitgliederzeile, wurde sie
  fälschlich Teil des Bausteins, dessen Zeilenzahl/Grenzen liefen
  auseinander. Prüft jetzt, ob die Zielposition in einem FREMDEN Baustein
  liegt, und springt in dem Fall komplett darüber; eine eigene
  Mitgliederzeile darf ihren Baustein durch Verschieben nicht verlassen
  (weder zur Kopfzeile hoch noch unten heraus). Als Nebeneffekt desselben
  fehlenden Gruppenbezugs ließ sich auch eine Baustein-KOPFZEILE nicht
  verschieben, ohne den Baustein auseinanderzureißen (nur ihr einzelner
  erster Schritt wanderte) -- neue Methode `_move_block()` verschiebt jetzt
  Kopf- und Mitgliederzeilen als Einheit und tauscht dabei mit einer
  einzelnen Nachbarzeile oder komplett mit einem angrenzenden anderen
  Baustein (`lab_gui/testcase_tab.py`).
- **[BUGS.md #16, tatsächliche Root Cause -- vorheriger Fix wirkungslos]
  Control-Tab: „Kein Gerät verbunden"-Kachel blieb nach „Geräte-Zuordnung
  löschen" gleichzeitig mit weiterhin verbundenen Geräten sichtbar**: Der
  vorherige Fix (`_update_empty_tile()` zusätzlich im Relabel-Pfad
  aufrufen) traf nicht die eigentliche Ursache und blieb laut
  Nutzer-Rückmeldung im Live-Test wirkungslos. Tatsächliche Ursache:
  `_update_empty_tile()` prüfte `section.isVisible()` — das hängt in Qt
  aber von der GESAMTEN Vorfahrenkette ab, nicht nur vom eigenen
  Sichtbarkeits-Flag. Der „Geräte-Zuordnung löschen"-Button sitzt im
  Einstellungen-Tab; während er geklickt wird, ist der Control-Tab
  zwangsläufig NICHT die aktive Seite des `QTabWidget` und daher selbst
  unsichtbar — dadurch lieferte JEDE Geräte-Sektion `isVisible() == False`,
  unabhängig vom tatsächlichen Verbindungsstatus. Die Platzhalter-Kachel
  wurde so fälschlich sichtbar geschaltet und blieb es auch nach dem
  Zurückwechseln auf den Control-Tab, während die eigentlich verbundenen
  Sektionen (ihr eigenes Sichtbarkeits-Flag war ja unverändert) ebenfalls
  wieder erschienen. Per gezieltem Offscreen-Repro (ControlTab als Seite
  eines `QTabWidget` mit einer zweiten, aktiven Seite) reproduziert und
  verifiziert. Fix: `_update_empty_tile()` nutzt jetzt `isHidden()` (das
  eigene, explizit gesetzte hide()/show()-Flag einer Sektion, unabhängig
  vom Sichtbarkeitszustand der Vorfahren) statt `isVisible()`
  (`lab_gui/control_tab.py`).
- **[BUGS.md #20] Testablauf-Editor: „Zeile hinzufügen" fügte bei markierter
  Baustein-Kopfzeile in den Baustein ein statt darunter**:
  `_insert_at_selection()` berechnete die Einfügeposition immer als
  `selected_row + 1`, ohne zu prüfen, ob die markierte Zeile die Kopfzeile
  eines Bausteins ist — landete dadurch strikt innerhalb des Bausteins
  statt danach. Ist die markierte Zeile eine Baustein-Kopfzeile, wird jetzt
  hinter den gesamten Baustein eingefügt (`group.start + group.count`);
  betrifft denselben Mechanismus auch bei „Baustein einfügen…"
  (`lab_gui/testcase_tab.py`).
- **[BUGS.md #22] Testablauf-Editor: „Zeile entfernen" bei
  Baustein-Kopfzeile löschte nicht den ganzen Baustein, keine
  „modifiziert"-Kennzeichnung**: Drei zusammenhängende Punkte rund um
  eingefügte Bausteine. a)/b) „Zeile entfernen" bei markierter (im
  eingeklappten Zustand ohnehin einzig markierbarer) Baustein-Kopfzeile
  löscht jetzt den kompletten Bereich statt nur der Kopfzeile — im
  aufgeklappten Zustand bleibt das Entfernen einzelner Mitgliederzeilen
  unverändert möglich. c) Neues `_BlockGroup.modified`-Flag, gesetzt von
  `_on_row_inserted`/`_on_row_removed` bei einer Zeilenzahl-Änderung
  INNERHALB eines bestehenden Bausteins (nicht beim Auflösen/kompletten
  Löschen) — die Kopfzeilen-Zusammenfassung zeigt bei gesetztem Flag
  zusätzlich zum Namen „(modifiziert)" an (`lab_gui/testcase_tab.py`).
- **[BUGS.md #21] Eigenes Increment-Verhalten der Pfeil-Buttons nur im
  Control-Tab umgesetzt, nicht app-übergreifend**: `SteppedDoubleSpinBox`
  (siehe Eintrag oben) war bisher nur an den Sollwert-Feldern in
  `control_tab.py` im Einsatz, alle übrigen Zahlen-Eingabefelder der App
  nutzten weiterhin Qts eingebautes Klick-/Halte-Verhalten. Gemeinsame
  Maus-Event-Logik nach `_SteppedSpinMixin` ausgelagert; neue
  `SteppedSpinBox`-Klasse für Ganzzahl-Felder (Default 1/Klick, 10/Schritt
  beim Halten, pro Feld über `small_step`/`large_step` anpassbar, z.B.
  50/200 für das ms-Intervall im Arbiträrsignal-Dialog) ergänzt
  `SteppedDoubleSpinBox`. Jetzt überall eingesetzt: Sicherheits-Grenzwerte
  (`settings_tab.py`), Wert-/Dauer-Felder und Durchlaufzahl bei Schleifen
  (`testcase_tab.py`), Bedingungs-Werte und max. Iterationen
  (`condition_dialog.py`), Prüfung Min/Max (`check_dialog.py`),
  Arbiträrsignal-Parameter (`signal_dialog.py`), Y-Achsen-Grenzwerte
  (`timeline_tab.py`), Zeilenbereich von/bis (`block_dialog.py`)
  (`lab_gui/step_spinbox.py` und die genannten Module).
- **Mitgelieferte Sprachdateien/Benutzerhandbuch in der `.exe` unerreichbar
  (Sprachumschaltung fiel lautlos auf Deutsch zurück, Hilfe-Dialog zeigte
  eine leere Fläche)**: `LabControl.spec` bündelte `lab_gui/translations`
  und `lab_gui/help` mit demselben `lab_gui/`-Präfix als Ziel-Verzeichnis
  im Onefile-Build, wodurch sie zur Laufzeit unter
  `<Extraktionsordner>/lab_gui/translations/…` bzw. `…/lab_gui/help/…`
  landeten. `i18n._TRANSLATIONS_DIR`/`help_dialog._HELP_DIR` suchten dort
  aber ohne dieses Präfix (`<Extraktionsordner>/translations/…` bzw.
  `…/help/…`) — ein Nachweis über den Inhalt eines echten
  Extraktions-Temp-Ordners bestätigte die Abweichung. Die Ziel-Pfade in
  `LabControl.spec: datas` sind jetzt flach (`translations`, `help`
  statt `lab_gui/translations`, `lab_gui/help`), passend zum bereits
  vorhandenen Code; per Neu-Build verifiziert (Archiv-Inspektion zeigt
  `translations\de.json`/`help\manual_de.md` an der erwarteten Stelle).
  Betraf vermutlich jede bisher gebaute `.exe` seit Einführung von
  `LabControl.spec` (v0.9.0) — nicht neu durch das Benutzerhandbuch-Feature
  in dieser Session, nur dadurch aufgefallen.
- **[Sicherheitskritisch] Setzen von Strom/Spannung schaltete den
  PSU-Ausgang real ein, obwohl der Schalter auf „Aus" stand** (an echter
  HCS-34xx-Hardware reproduziert): Die Spannung/Strom-„Setzen"-Buttons im
  Control-Tab griffen unabhängig vom Ausgang-Schalter direkt durch und hoben
  damit den emulierten „Aus"-Zustand (Strom=0A) unbemerkt auf. Die Buttons
  sind jetzt gesperrt, solange der Ausgang nicht aktiv über „EIN"
  eingeschaltet wurde (`lab_gui/control_tab.py`). Das HCS-34xx hat laut
  eigener Treiber-Doku kein echtes Ausgang-AUS-Kommando — dieser Fix schließt
  nur den GUI-Pfad, nicht automatisierte Testablauf-Aktionen, die
  PSU_VOLT/PSU_CURR unabhängig von PSU_OUT_ON/OFF verwenden.
- **Dashboard-Panels ohne erkennbare Trennung beim ersten Start**:
  Nebenwirkung des Bug-8-Fixes (Container-Hintergrund jetzt `pal.surface`,
  identisch zur Panel-Fläche) — der sehr helle Standard-Rahmen reichte allein
  nicht mehr als Trennung. Panels haben jetzt immer einen deutlich
  sichtbaren Rahmen (`pal.text_muted`), unabhängig von einer individuellen
  Farbe (`lab_gui/dashboard.py`).
- **Panel-Farbwahl und Umbenennen-Button jetzt nur noch im Control-Tab**:
  Beide Bedienelemente aus dem reinen Anzeige-Dashboard entfernt; der
  Umbenennen-Button existierte im Control-Tab bisher gar nicht und wurde dort
  neu ergänzt (`lab_gui/dashboard.py`, `lab_gui/control_tab.py`,
  `lab_gui/main_window.py`).
- **Individuelle Panel-Farben im Dark Mode kaum sichtbar**: Die Tönungswerte
  lagen mit einer Leuchtdichte von ~34-45 fast auf demselben Niveau wie die
  Panel-Fläche selbst (~34) — praktisch unsichtbar. Neue Werte liegen bei
  ~65-83, deutlich abgesetzt (`lab_gui/theme.py`).
- **Panel-Farben werden jetzt automatisch vergeben**: Beim Aktivieren der
  Option „Individuelle Panel-Hintergrundfarben" im Einstellungen-Tab bekommt
  jedes bereits bekannte Gerät automatisch eine unterschiedliche Farbe, statt
  dass jedes Panel manuell eingefärbt werden muss; bereits gesetzte Farben
  bleiben beim Aus-/Wiedereinschalten erhalten (`lab_gui/main_window.py`).
- **Einstellungen-Tab: Sicherheits-Grenzwerte-Panels unnötig über die volle
  Breite gestreckt**: `QFormLayout`s Default-Wachstumspolicy ließ die
  Feld-Spalte auf volle Breite wachsen; Panels sind jetzt kompakt, nur so
  breit wie der Inhalt braucht (`lab_gui/settings_tab.py`).
- **Individuelle Panel-Farbe färbte auch Buttons/Eingabefelder im Panel ein**
  (an echter Hardware reproduziert, erster Fix-Versuch am echten Gerät noch
  wirkungslos): Root Cause war eine selektorlose `background-color: X;`-
  Eigenschaft auf der GroupBox bzw. den Sollwert-Zeilen-Wrappern
  (`control_tab._row`) — sobald im selben Instanz-Stylesheet zusätzlich
  Selektor-Regeln (die neuen Button-/Eingabefeld-Regeln) folgen, wird eine
  führende selektorlose Eigenschaft von Qt nicht mehr zuverlässig nur auf
  das eine Widget beschränkt und schlägt weiter auf Kind-Widgets durch. Die
  Button-/Eingabefeld-Regeln wurden in eine geteilte Funktion
  `theme.form_control_qss()` ausgelagert; die eigene Hintergrundfarbe wird
  jetzt mit explizitem Typ-Selektor geschrieben (`QGroupBox { ... }` /
  `QWidget { ... }`), wodurch normale QSS-Spezifität dafür sorgt, dass die
  spezifischere Button-/Eingabefeld-Regel zuverlässig gewinnt
  (`lab_gui/theme.py`, `lab_gui/panel_color.py`, `lab_gui/control_tab.py`).
- **Zeilen-Beschriftungen (Sollwert/Spannung/Modus/Ausgang usw.) zeigen jetzt
  die individuelle Panel-Farbe**: Anders als Buttons/Eingabefelder (siehe
  vorheriger Punkt) sollen reine Text-Beschriftungen sich optisch in die
  getönte Panel-Fläche einfügen statt sich davon abzuheben. Die von
  `QFormLayout` automatisch erzeugten Zeilen-Labels hatten bisher kein
  eigenes Stylesheet und zeigten dadurch die allgemeine Seiten-
  Hintergrundfarbe statt der Panel-Tönung. Neue Hilfsfunktion
  `control_tab._detint_label()` setzt „background: transparent;" auf jedes
  Zeilen-Label, damit die Panel-Fläche dahinter durchscheint
  (`lab_gui/control_tab.py`).
- **Testablauf-Reiter: "Zeile hinzufügen"-Button sah anders aus als übrige
  Buttons**: `SplitIconButton` (`icons.py`) ist als einziger Button im
  Programm ein `QToolButton` statt `QPushButton` (für Qt's
  `MenuButtonPopup`-Modus) — dem globalen Stylesheet fehlte dafür jede
  Regel, wodurch der Button komplett auf natives Styling zurückfiel (andere
  Farbe, native statt theme-eigene Hover-Hervorhebung). Neue
  `QToolButton`-Regeln (identisch zu `QPushButton`) plus
  `QToolButton::menu-button` (Trennlinie zur Menü-Pfeil-Klickzone) in
  `theme.form_control_qss()` ergänzt.
- **"Zeile hinzufügen"-Button: "+"-Icon nicht zentriert, Dropdown-Pfeil zu
  groß**: Nachbesserung zum vorherigen Punkt. Qt zentriert das Icon eines
  `QToolButton` standardmäßig über die gesamte Button-Breite inkl. der
  reservierten Menü-Pfeil-Zone statt nur über die eigentliche
  Icon-Klickfläche — zusätzliches `padding-right` gleicht das aus. Der
  native (grobe) Pfeil wurde durch dasselbe schlanke qtawesome-Chevron wie
  bei den Spinbox-Pfeilen ersetzt (`QToolButton::menu-arrow` — das
  zuständige Subcontrol bei `MenuButtonPopup`, weder `down-arrow` noch
  `menu-indicator` griffen hier) (`lab_gui/theme.py`).
- **Getrenntes Gerät nach App-Neustart spurlos aus dem Dashboard
  verschwunden**: Der "einmal bekannt"-Status eines Geräts existierte bisher
  nur im laufenden Prozess (`DashboardWidget._panels`) — nach einem Neustart
  fehlte die ausgegraute Erinnerungs-Kachel für ein aktuell nicht
  verbundenes, aber früher schon einmal gesehenes Gerät komplett, obwohl sein
  Name weiterhin in `device_labels.json` stand. Neue Methode
  `DeviceRegistry.known_devices()` plus `main_window._replay_known_devices()`
  (aufgerufen einmalig beim Start, nach allen `_wire_*()`-Verkabelungen):
  spielt für jedes gespeicherte Gerät `device_known` erneut ein und markiert
  es als offline (`_on_load_connected`/`_on_psu_connected` mit
  `online=False`) — dieselben Pfade wie bei einer echten
  Verbindungsänderung, daher ohne Sonderfall in Dashboard/Control-Tab/
  Statusleiste. Ein tatsächliches (Wieder-)Verbinden überschreibt diesen
  Startzustand danach ganz normal.
- **Ausgegraute Dashboard-Kachel im Dark Mode kaum lesbar** (Screenshot-Bug):
  Zwei Ursachen. (1) Die feste Titel-Textfarbe (`OFFLINE_TEXT`, dunkel) war
  für die native `QGroupBox::title`-Zeile gedacht, aber gegen das
  Amber-Industrial-Theme nicht kontrastreich genug geplant — jetzt ohne
  eigene Farbregel, fällt zurück auf die globale
  `QGroupBox::title { color: pal.text }`-Regel (dieselbe, die die normalen
  Online-Panels bereits problemlos nutzen). (2) Das „Verbindung
  getrennt"-Icon oben rechts (`_offline_icon`) war als direktes Kind-Widget
  der `QGroupBox` OHNE `theme.no_own_background()` angelegt und erbte
  dadurch die globale `QWidget { background-color: pal.bg }`-Regel — im Dark
  Mode ein praktisch schwarzes Quadrat, das das Icon-Pixmap komplett
  verdeckte. Jetzt mit `no_own_background()` transparent (`lab_gui/
  dashboard.py`).
- **„Verbindung getrennt"-Icon trotz Fix oben weiterhin kaum erkennbar**:
  Ursache war diesmal nicht Sichtbarkeit, sondern die Symbolwahl selbst --
  `mdi.lan-disconnect` (zwei Geräte-Rechtecke + Verbindungslinie + X) ist bei
  18px zu detailreich, um noch als Silhouette erkennbar zu sein, unabhängig
  vom Theme. Ersetzt durch `mdi.close-network-outline` (ein Geräte-Symbol
  mit deutlichem X, klare Silhouette) und auf 22px vergrößert (`lab_gui/
  dashboard.py`).
- **[BUGS.md #17] Testablauf-Aktion „Netzteil: Ausgang EIN" (`PSU_OUT_ON`)
  änderte ungewollt die Spannung**: Der Schritt hatte ein aktives
  Spannungs-Wertfeld und überschrieb beim Ausführen immer den zuletzt per
  `PSU_VOLT` gesetzten Sollwert. `PSU_OUT_ON` ist jetzt eine reine
  Schaltaktion (analog `PSU_OUT_OFF`) — lässt die Spannung unangetastet und
  hebt nur den Strom auf mind. 0,1A an (`lab_gui/testcase_model.py`:
  `VALUELESS_ACTIONS`/`ACTION_VALUE_RANGE`; `lab_gui/device_worker.py`:
  `_dispatch_action`).
- **[BUGS.md #16] Control-Tab: „Kein Gerät verbunden"-Kachel blieb nach
  „Geräte-Zuordnung löschen" sichtbar, obwohl andere Geräte weiter verbunden
  waren**: `ControlTab.on_device_known` prüfte die Sichtbarkeit der
  Platzhalter-Kachel bisher nur beim Neuanlegen einer Sektion, nicht im
  Relabel-Pfad (bereits existierende Sektion eines weiterhin verbundenen
  Geräts) — genau dieser Pfad läuft aber beim Reset-Button für jedes
  weiterhin verbundene Gerät. `_update_empty_tile()` wird jetzt auch dort
  aufgerufen (`lab_gui/control_tab.py`).
- **[BUGS.md #15, Nachbesserung zu 10e] Neu angeschlossenes Gerät bekam bei
  bereits aktiver Panel-Farben-Option keine automatische Farbe**: 10e deckte
  nur das Einschalten der Option für bereits bekannte Geräte ab. Die
  Vergabe-Logik ist jetzt in `_assign_free_panel_colors()` ausgelagert und
  wird zusätzlich in `_on_device_known_panel_color` für ein einzelnes neu
  hinzukommendes Gerät angestoßen, wenn die Option schon aktiv ist
  (`lab_gui/main_window.py`).
- **[BUGS.md #18] Testablauf-Editor: eingeklappter Baustein zeigte die
  echte erste Schritt-Zeile statt einer Zusammenfassung**: Die Kopfzeile
  eines eingeklappten Bausteins zeigte bisher die echten Geräte-/Aktions-/
  Wert-Widgets des ersten Schritts. Neue `_BlockHeaderOverlay`-Klasse blendet
  im eingeklappten Zustand „Baustein"/Bausteinname/Schrittzahl als rein
  visuelle Fläche über den (weiterhin unveränderten, allein
  datenführenden) Zellen-Widgets ein — `steps()`/`_row_to_step` lesen
  dadurch unverändert die echten Werte, unabhängig vom Ein-/Ausklapp-Zustand
  (`lab_gui/testcase_tab.py`).
- **[BUGS_GESCHLOSSEN.md #24] Einstellungen „Sicherheit": leere
  Grenzwert-Panels für CAN, Oszilloskop und microHIL**: `SAFETY_LIMIT_
  FIELDS` (`lab_gui/safety.py`) definiert Grenzwertfelder nur für
  `"psu"`/`"load"` — für die anderen Gerätearten legte
  `SettingsTab.on_device_known()` trotzdem eine leere `_DeviceSafetyGroup`
  an. Wird jetzt übersprungen, wenn keine Felder definiert sind
  (`lab_gui/settings_tab.py`).
- **[BUGS_GESCHLOSSEN.md #26] Sicherheitsbanner („Messwerte veraltet…"):
  weißer Text auf weißem statt rotem Grund**: Das Banner-Label übernahm
  mangels eigener `background-color` die globale
  `QWidget { background-color: pal.bg }`-Regel statt den roten
  Container-Hintergrund durchscheinen zu lassen. `_style_safety_banner()`
  setzt am Label jetzt zusätzlich `background: transparent`
  (`lab_gui/main_window.py`).
- **[BUGS_GESCHLOSSEN.md #27] Testablauf-Editor: Mausrad über einem
  Eingabefeld verstellte dessen Wert statt die Zeilenliste zu scrollen**:
  `QAbstractSpinBox`/`QComboBox` verarbeiten ein Mausrad-Event unabhängig
  vom Fokus, sobald der Mauszeiger darüber steht. `_SteppedSpinMixin`
  (`lab_gui/step_spinbox.py`, wirkt app-weit auf `SteppedDoubleSpinBox`/
  `SteppedSpinBox`) und die neue `_NoWheelComboBox`
  (`lab_gui/testcase_tab.py`, für die Geräte-/Aktions-/PicoScope-Comboboxen
  der Testablauf-Tabelle) ignorieren Mausrad-Events jetzt ohne Fokus —
  inkl. `setFocusPolicy(Qt.StrongFocus)`, da Qt sonst beim ersten
  Mausrad-Event selbst schon fokussieren würde, bevor die
  Fokus-Prüfung greift.
- **[BUGS_GESCHLOSSEN.md #28] Watchdog löste bei Testlaufstart fälschlich
  „Messwerte veraltet" für ein nie existierendes Gerät aus**:
  `MainWindow._resolve_device_id()` reichte einen nicht-leeren `device_id`
  aus einem Testablauf-Schritt bisher ungeprüft durch, ohne Abgleich gegen
  tatsächlich verbundene Geräte. Ein veralteter/nie realer `device_id`-Wert
  in einer gespeicherten Testablauf-Datei (z. B. `"psu0001"`, ein Format,
  das der Verbindungscode nie selbst erzeugt) wurde dadurch als „aufgelöst"
  behandelt und in die Watchdog-Überwachung aufgenommen, bekam aber nie
  einen Messwert — der Watchdog löste deshalb zuverlässig genau
  `STALE_TIMEOUT_S` nach Laufstart aus, unabhängig vom tatsächlichen
  Testfortschritt. `_resolve_device_id()` prüft einen expliziten
  `device_id` jetzt gegen `self._online_devices` und lehnt ihn mit klarer
  Fehlermeldung ab, wenn kein passendes Gerät online ist
  (`lab_gui/main_window.py`).
- **[BUGS_GESCHLOSSEN.md #23] `_reconnect_psus`/`_reconnect_loads`: rohe
  `SerialException` beim Portöffnen ungefangen**: `HCS34xx.__init__`/
  `KoradKEL102.__init__` öffnen den seriellen Port direkt und werfen dabei
  kein `PowerSupplyError`/`LoadError`, sondern pyserials rohe
  `SerialException` (`OSError`-Unterklasse), z. B. wenn eine zweite
  App-Instanz den Port bereits hält. Ungefangen riss das den kompletten
  `_try_reconnect()`-Zyklus ab und verhinderte damit auch die
  Wiederverbindung anderer, bereits erkannter Geräte im selben Tick --
  derselbe Fehler, der für den microHIL bereits zuvor behoben wurde.
  `_reconnect_psus()`/`_reconnect_loads()` fangen `OSError` jetzt analog
  zu `_reconnect_hils()` zusätzlich ab (`lab_gui/device_worker.py`).
- **[BUGS_GESCHLOSSEN.md #29] Testablauf-Editor: `DEVICE_ACTIONS[kind]`
  ohne Fallback konnte bei unbekannter/veralteter Geräteart in einer
  geladenen Testablauf-Datei crashen**: `_refresh_actions_for_row()`
  (`lab_gui/testcase_tab.py`) und `action_label()`
  (`lab_gui/testcase_model.py`) griffen mit einem ungeschützten
  Dict-Subscript auf `DEVICE_ACTIONS[kind]` zu -- eine Geräteart, die
  (aktuell oder in einer künftigen App-Version) nicht in `DEVICE_ACTIONS`
  steht, führte zu `KeyError`. Beide Stellen nutzen jetzt `.get()` mit
  Fallback (leere Aktionsliste bzw. unveränderter Aktionscode), analog
  zum bereits vorhandenen Fallback in `kind_label()`.
- **[BUGS_GESCHLOSSEN.md #25] microHIL-Control-Kachel: PWM1-4 optisch
  nicht als zu OUT1-4 zugehörig erkennbar, Einheit Promille statt
  Prozent**: `HilControlGroup` (`lab_gui/control_tab.py`) ordnet die
  PWM1-4-Formularzeilen jetzt direkt unter OUT1-8 ein (vorher zwischen den
  AOUT-Zeilen, weit weg von OUT1-8, mit dem PWM hardwareseitig verriegelt
  ist -- `microhil/driver.py: INTERLOCKED_CHANNELS`), Zeilenlabel jetzt
  `"PWM {n} (→ OUT{n}):"`. Die Sollwertfelder zeigen/nehmen jetzt Prozent
  (0,0-100,0 %, `SteppedDoubleSpinBox`) statt Promille entgegen; die
  Umrechnung (`permille = round(percent * 10)`) passiert nur an der
  GUI-Grenze, das Geräteprotokoll (`set_pwm()`) bleibt Promille, und
  bestehende Presets (`capture_state()`/`apply_state()`) bleiben unverändert
  kompatibel.
- **[BUGS_GESCHLOSSEN.md #30] Dashboard-Drag&Drop "Platz machen"
  funktionierte nicht, Kachel landete immer am Ende** -- der Anlauf in
  v0.10.1 hat den Bug NICHT behoben (an der laufenden 0.10.1 weiterhin
  reproduziert); damals wurde nur die Fix-Logik nachgerechnet, nie ein Drag
  gegen die echte Widget-Geometrie gefahren. Tatsächlich waren es drei
  Ursachen in `lab_gui/dashboard.py`:
  - `_order_with_dragged_at()` bestimmte die Zielzelle aus der Mausposition
    gegen das Bild auf dem Schirm (mit gezogener Kachel), die
    Kachelpositionen dagegen aus einem `pack_tiles_by_row()` OHNE sie --
    das Entfernen packt aber alles neu, dieselbe Zellkoordinate meint in
    beiden Anordnungen etwas anderes. In der Kompaktansicht (einzelne
    Zeile, je Kachel eigene Breite) rechnete die Formel zudem mit
    `_panel_width`/`_cell_height` aus der Normalansicht und schickte
    ausnahmslos JEDE Kachel ans Ende. Die Zielbestimmung arbeitet jetzt auf
    den echten Rasterzellen der angezeigten Anordnung (neu: `_tile_rects()`
    über `QGridLayout.cellRect()`, unbeeinflusst von laufenden
    Einrutsch-Animationen) und sortiert die Kachel als Listenindex vor bzw.
    hinter der getroffenen Kachel ein.
  - `_drop_panel()` rechnete die Zielposition beim Loslassen erneut aus,
    obwohl die Live-Vorschau die Kacheln längst umsortiert hatte -- die
    Kachel sprang dadurch woandershin als angezeigt. Der Drop übernimmt
    jetzt die zuletzt vorgeschaute Reihenfolge.
  - Die ausgeblendete gezogene Kachel belegte ihre Rasterzelle NICHT
    weiter: `QGridLayout` ignoriert versteckte Widgets und zog ihre Spalte
    auf Breite 0 zusammen -- es entstand gar keine Lücke, und die
    Zielbestimmung lieferte für denselben ruhig gehaltenen Mauspunkt
    abwechselnd zwei Reihenfolgen (Flackern). Behoben über
    `QSizePolicy.setRetainSizeWhenHidden(True)` für die Dauer des Drags.

  Verifiziert per Offscreen-Test mit echten Qt-Drag-Events
  (`QDragEnter`/`QDragMove`/`QDropEvent`): alle 24 Kachelkombinationen in
  Normal- und die 24 in Kompaktansicht landen an der erwarteten Stelle, die
  Vorschau stimmt jeweils mit dem Ergebnis nach dem Loslassen überein, dazu
  Ablegen ins Leere, Flacker-Test und Abbruch-Pfad.
- **[BUGS_GESCHLOSSEN.md #33] Verlaufs-Anzeige: fehlende Kanäle für
  microHIL und CAN** (Oszi bewusst nicht umgesetzt, kein kontinuierlicher
  Live-Messwert vorhanden, siehe BUGS_OFFEN.md #39): `lab_gui/
  timeline_tab.py` zeigt jetzt alle microHIL-Kanäle (AIN1-4, PWR12-Strom,
  IN1-8/OUT1-8/REL1-4) sowie dynamisch entstehende DBC-decodierte
  CAN-Signale.
- **[BUGS_GESCHLOSSEN.md #34] CAN-Bus-Einstellungen: Kanal-Spalte zeigte
  nur "Seriennummer:Index" statt sprechendem Namen aus dem Auswahl-Popup**:
  `settings_tab.py: _CanConfigTable` zeigt nach der Kanalauswahl jetzt den
  sprechenden Namen an, verbindet intern aber weiterhin über das
  tatsächliche Kanal-Token.
- **[BUGS_GESCHLOSSEN.md #35] While/If-Bausteine: microHIL/CAN nicht
  direkt als Messquelle wählbar** (Oszi bewusst nicht umgesetzt, siehe
  BUGS_OFFEN.md #39): `condition_dialog.py`/`testcase_runner.py` erlauben
  jetzt microHIL-Analog-/Digitaleingänge (mit Kanalauswahl) und
  DBC-decodierte CAN-Signale (freier Signalpfad "Nachricht.Signal") direkt
  als while/if-Bedingungsquelle, ohne Umweg über einen vorgeschalteten
  Lese-Schritt mit "In Variable speichern".
- **[BUGS_GESCHLOSSEN.md #36, Nummer angenommen -- Datei existierte in
  diesem Checkout noch nicht, bitte mit der eigentlichen Liste abgleichen]
  Dashboard-Kompaktansicht: schmale Kachel liess sich nicht in eine
  zweite Zeile ziehen** (in der Normalansicht ging das bereits, siehe
  BUGS_GESCHLOSSEN.md #30/FEATURES.md Punkt 5): Die Kompaktansicht war in
  `lab_gui/dashboard.py` an drei Stellen stur auf eine einzelne Zeile
  verdrahtet, unabhängig vom bereits vorhandenen 2-zeiligen
  Packalgorithmus (`pack_tiles_by_row`) der Normalansicht --
  `_tile_rects()` wies jeder Kachel pauschal `(0, col)` zu,
  `_relayout_panels()` platzierte beim Zeichnen ebenso pauschal in Zeile 0,
  und `_order_with_dragged_at()` bestimmte "davor/dahinter" beim Ziehen
  ausschließlich über die x- statt (wie in der Normalansicht) über die
  y-Koordinate. Alle drei Stellen nutzen jetzt denselben
  `pack_tiles_by_row(order, spans, max_rows=2)`-Aufruf wie die
  Normalansicht (Kachelspannen bleiben dabei immer `(1, 1)`, da
  Kompaktinhalt für jede Geräteart einzeilig ist -- nur die
  Hoehenklassen aus `TILE_HEIGHT_BY_KIND` gelten weiterhin ausschließlich
  in der Normalansicht). Zwei schmale Kacheln können sich dadurch jetzt
  auch in der Kompaktansicht eine Spalte teilen (übereinander), per
  Drag&Drop oder bereits automatisch beim dichten Packen, statt zwingend
  in einer einzigen, ggf. horizontal scrollenden Zeile zu landen. Per
  Offscreen-Test verifiziert (eigenes Skript, kein fester Bestandteil des
  Repos): Normalansicht-Referenzverhalten unverändert (zwei einfache
  Kacheln stapeln sich weiterhin automatisch), Kompaktansicht nutzt jetzt
  ebenfalls zwei Zeilen, ein simulierter Drop auf die untere Hälfte einer
  Kachel sortiert die gezogene Kachel korrekt dahinter ein und lässt sie
  nach dem Re-Layout tatsächlich in Zeile 2 derselben Spalte landen
  (screenshotbestätigt).

  Nachtrag (Nutzerfeedback nach erstem Test): Zeilenhöhe passte noch
  nicht. Der erste Anlauf oben nahm an, Kompaktinhalt sei für jede
  Geräteart einzeilig, und wies deshalb überall pauschal (1, 1) als
  Kachelspanne zu. Empirisch (sizeHint().height()) stimmt das nicht:
  psu/load/can sind in der Kompaktansicht rund 26px hoch, microHIL
  (Digital-IO-Block) aber rund 68px und PicoScope (Status über dem Button
  gestapelt) sogar rund 76px -- beide bleiben also auch dort zweizeilig,
  obwohl PicoScope in der Normalansicht als "kurz" gilt
  (TILE_HEIGHT_BY_KIND). Eine so hohe Kachel, gezwungen in row_span=1,
  verzerrte die Zeilenhöhe für alle Spalten dieser Zeile, statt (wie eine
  echte Doppelzeile) beide Zeilen selbst zu belegen. Neue, von der
  Normalansicht unabhängige Klassifizierung COMPACT_TILE_HEIGHT_BY_KIND
  (hil und picoscope: "double") -- _tile_span() schlägt darüber nach,
  welche der beiden Tabellen gilt (self._compact). _tile_rects()/
  _relayout_panels() nutzen jetzt einheitlich _tile_span() statt der
  vorherigen Pauschalzuweisung, inklusive einer eigenen Zeilenhöhen-
  Ratsche _compact_cell_height (analog zu _cell_height der Normalansicht,
  aber unabhängig davon geführt, da die natürlichen Größen dort um
  Größenordnungen auseinander liegen). Eine solche Doppel-Kachel kann
  dadurch, wie in der Normalansicht, nie nur der oberen oder unteren Zeile
  zugewiesen werden, sondern belegt beim Packen immer beide.

  Ebenfalls per Offscreen-Test verifiziert: microHIL bekommt jetzt
  row_span=2, dessen Gesamthöhe entspricht exakt psu.height() + Abstand +
  load.height() einer daneben gestapelten Spalte (screenshotbestätigt).
  Vom Nutzer in der laufenden App bestätigt.

  Nachtrag 2 (Nutzerfeedback nach zweitem Test): unter einer breiten
  Kachel ließen sich keine zwei schmalen anordnen. Konkretes Beispiel:
  2 Netzteile, 1 Last, 2 CAN-Bus, 1 Oszilloskop -- "CAN-Bus 2" ließ sich
  nicht neben "CAN-Bus 1" unter die breitere "Last 150W" ziehen, obwohl
  dort sichtbar Platz war. Ursache war konzeptionell: die Kompaktansicht
  hatte GENAU EINE Spalte je Kachel (Spaltenbreite = Kachelbreite), und
  eine Spalte kann je Zeile nur eine einzige Kachel aufnehmen -- die
  Anordnung war damit prinzipiell unmöglich, egal wohin gezogen wurde.
  (Ein erster Anlauf, alle Kacheln einer Spalte auf die breiteste
  anzugleichen, hätte lediglich die optische Täuschung beseitigt, war aber
  Platzverschwendung und wurde verworfen.)

  Fix: Die Kompaktansicht bekommt ein feines horizontales Raster
  (COMPACT_COLUMN_UNIT = 8px, zusammen mit GRID_SPACING eine Rasterweite
  von 20px). Kacheln haben dort jetzt auch eine SPALTENspanne -- analog
  zur bereits vorhandenen Zeilenspanne -- die aus der (weiterhin je Gerät
  geratschten) natürlichen Breite auf die nächste Rasterweite aufgerundet
  wird, im Mittel also ~10px Verschnitt statt einer Angleichung aller
  Kacheln an die breiteste. `pack_tiles_by_row()` konnte gemischte
  Spaltenspannen bereits, es fehlten nur echte Werte: `_tile_span()`
  liefert sie jetzt aus `_compact_col_spans` (von `_relayout_panels()`
  vor dem Packen gefüllt, damit Layout und Ziel-Bestimmung beim Ziehen
  garantiert dieselben Spannen sehen), `_tile_rects()` vereinigt die
  Zellrechtecke jetzt über beide Spannen, und alle Rasterspalten bekommen
  dieselbe Mindestbreite (beim Rückwechsel in die Normalansicht wieder
  aufgehoben, sonst bliebe rechts eine leere Geisterspalte stehen).

  Damit einher ging eine zweite nötige Änderung: die Entscheidung
  "davor/dahinter" beim Ziehen (`_order_with_dragged_at()`) lief bisher
  über die y-Achse (obere/untere Hälfte der Zielkachel), sobald der Zeiger
  waagerecht innerhalb ihrer Spalte lag. Da Kacheln jetzt auch
  NEBENeinander in derselben Zeile liegen können, wäre das für zwei
  nebeneinanderliegende Kacheln unbedienbar gewesen; stattdessen
  entscheidet nun die dominante der beiden auf die halbe Kachelausdehnung
  normierten Abweichungen von der Kachelmitte. Beide Achsen zeigen dabei
  in dieselbe Leserichtung, da das dichte Packing erst eine Spalte nach
  unten und dann nach rechts füllt: "weiter unten" und "weiter rechts"
  heißen gleichermaßen "dahinter".

  Per Offscreen-Test verifiziert (14 Prüfungen): Normalansicht
  unverändert (col_span=1 je Kachel), Kompaktansicht nutzt beide Zeilen,
  Drop auf die untere Hälfte landet in Zeile 2 derselben Spalte, microHIL
  belegt beide Zeilen mit passender Höhe, zwei schmale Kacheln liegen
  nebeneinander in Zeile 2 unter einer breiten und behalten dabei ihre
  jeweils eigene Breite, und der Rückwechsel in die Normalansicht
  hinterlässt keine Geisterspalten (screenshotbestätigt).

## [0.6.2]

### Hinzugefügt
- **Nachlauf-Report**: Nach einem Testlauf (auch nach Stop oder Fehlerabbruch)
  erzeugt der neue „Report"-Button im Testablauf-Reiter einen selbst-
  enthaltenen HTML-Report (`lab_gui/reports/`, per Browser geöffnet) mit
  Gesamtverdikt, einer Ergebnistabelle der Pass/Fail-Prüfungen je Schritt,
  einem chronologischen Zeitverlauf des Laufs und Messwert-Diagrammen
  (Spannung/Strom/Leistung über die Laufzeit, QPainter-gerendert und als
  PNG eingebettet — keine neue Abhängigkeit). Optionaler PDF-Export über
  denselben Button (Qt-Bordmittel: `QTextDocument` + `QPdfWriter`). Neue
  Module `lab_gui/run_record.py`, `lab_gui/report_chart.py`,
  `lab_gui/run_report.py`. Der Testablauf-Editor merkt sich außerdem die
  zuletzt geladene/gespeicherte Datei; ihr Name erscheint im Report (sonst
  „Unbenannt").
- **Kompakte Dashboard-Ansicht**: umschaltbar über einen Icon-Button unten
  rechts im Dashboard-Bereich, Zustand wird in `settings.json` persistiert.
  Im Kompaktmodus zeigt jedes Geräte-Panel eine einzige Zeile mit den
  Messwerten, beschriftet nur durch Icons (Blitz = Spannung, DC-Symbol =
  Strom, Tacho = Leistung, Pfeile = CC/CV-Modus; voller Name als Tooltip) —
  der Gerätename steht bereits im Rahmentitel des Panels und braucht daher
  keine eigene Zeile. Insgesamt gut die Hälfte weniger vertikale Höhe, mehr
  Platz für die Tabs darunter (`lab_gui/dashboard.py`,
  `Settings.dashboard_compact`).

### Geändert
- **Gerätename als Rahmentitel**: Alle Geräte-Panels (Dashboard und
  Steuerung-Tab) zeigen den Namen jetzt als natives QGroupBox-„title“ auf dem
  oberen Rahmen, genau wie der „Dashboard“-Titel selbst — statt als eigenes
  QLabel im Panel-Inneren. Folgt damit automatisch Theme-Wechseln (Farbe,
  Fettdruck), ohne eigene Stylesheet-Pflege (`lab_gui/dashboard.py`,
  `lab_gui/control_tab.py`).
- **Dashboard-Panels kompakter**: Umbenennen-Button und Geräteart-Icon
  (Stecker-Symbol fürs Netzteil, Widerstand-Symbol für die Last — ersetzt die
  bisherige Textzeile „Labornetzteil“/„Elektronische Last“, voller Name
  weiterhin als Tooltip) haben keine eigene Zeile mehr, sondern sitzen direkt
  in der ersten bzw. letzten Werte-Zeile (oben/unten rechts) — spart zwei
  Zeilen Höhe pro Panel. Die feste Panel-Breite (bisher 220px) wird jetzt
  dynamisch aus dem tatsächlichen Inhalt aller Panels berechnet und
  angeglichen (`DashboardWidget._relayout_panels`, analog zu
  `ControlTab._equalize_sections`) statt fest verdrahtet zu sein — sonst
  wären längere Werte (z.B. die dritte Nachkommastelle bei der Last) oder
  längere Übersetzungen abgeschnitten worden (`lab_gui/dashboard.py`).
- **Control-Panels vereinheitlicht**: alle Geräte-Panels im Steuerung-Tab
  sind jetzt gleich groß (Höhe und Breite des größten Panels; erscheint die
  OVP/OCP-Warnung, darf das Netzteil-Panel weiterhin wachsen). Die
  EIN/AUS-Schalter für den Ausgang sitzen in allen Panels ganz unten, und
  bei der elektronischen Last steht der Übernehmen-Button jetzt direkt
  rechts neben dem Sollwert-Feld statt in einer eigenen Zeile
  (`lab_gui/control_tab.py`).
- **Aufnahme-Bereich im Verlauf-Tab kompakter und nach unten verschoben**:
  statt vier Zeilen (Status, Hinweistext, zwei Button-Reihen) jetzt eine
  einzige Zeile — Start/Stop/Zurücksetzen als reine Material-Design-Icon-
  Buttons (voller Name im Tooltip), die Export-Buttons mit Kurzlabel
  „CSV…“/„MF4…“ und die Statusanzeige rechts daneben. Der erklärende
  Hinweistext ist in den Tooltip der GroupBox gewandert. Sitzt jetzt unter
  statt über den Diagrammen, aber bewusst außerhalb von deren QScrollArea —
  bleibt dadurch immer sichtbar am unteren Tab-Rand, auch wenn mehrere
  Diagramme Scrollen nötig machen (`lab_gui/timeline_tab.py`).
- Version auf 0.6.2 angehoben.

### Behoben
- **Dashboard-Panels sprangen sichtbar hin und her**: Die dynamische
  Breitenangleichung hob bei jedem Messwert-Update erst die Fixierung aller
  Panels auf und fixierte danach nur bei abweichender *Geometrie* neu —
  Zurücksetzen und Neu-Fixieren wechselten sich über die selbst ausgelösten
  LayoutRequests endlos ab, die Panels pendelten zwischen natürlicher und
  angeglichener Breite. Zusätzlich schwankt die natürliche Inhaltsbreite mit
  jedem Messwert um einige Pixel (Ziffern sind in der Proportionalschrift
  unterschiedlich breit), was die Panels permanent zittern ließ. Die Breite
  wird jetzt als Ratsche geführt (wächst nur auf die breiteste je gesehene
  Anforderung; in der Kompaktansicht je Panel, in der Normalansicht
  gemeinsam) und nur neu gesetzt, wenn die gesetzte Beschränkung tatsächlich
  abweicht; zurückgesetzt wird sie nur beim Ansichtswechsel
  (`lab_gui/dashboard.py`: `_relayout_panels`).
- Icon-only-Buttons mit angehängtem Menü (z.B. der Report-Button) quetschten
  das Icon sichtbar an den linken Rand, weil die knappe Standardbreite den
  von Qt zusätzlich gezeichneten Dropdown-Pfeil nicht einrechnete — solche
  Buttons werden jetzt automatisch breiter (`lab_gui/icons.py`).
- Bei hohen Fenstern verteilte das Hauptlayout überschüssige Höhe je zur
  Hälfte auf Dashboard und Tabs — das Dashboard wurde dadurch weit über
  seinen Inhalt hinaus gestreckt (besonders auffällig in der Kompaktansicht,
  wo die Panel-Zeile dann mittig in einem leeren Rahmen schwebte). Das
  Dashboard ist jetzt vertikal fixiert und die Tabs bekommen den gesamten
  Überschuss (`lab_gui/dashboard.py`, `lab_gui/main_window.py`).
- Die feste Höhe der Dashboard-ScrollArea wird jetzt bei jedem LayoutRequest
  des Panel-Containers nachgezogen. Bisher blieb sie veraltet, wenn der
  Panel-Inhalt nach der Berechnung noch wuchs (z.B. erste Messwerte nach dem
  Verbinden) — die Panels konnten dadurch unten leicht abgeschnitten werden.
- **[Sicherheitskritisch] Netzteil startete mit eingeschaltetem Ausgang**: Das
  HCS-34xx-Protokoll kennt kein echtes Ausgang-AUS-Kommando (nur Emulation
  über Stromsollwert 0 A) — beim (Wieder-)Verbinden wurde bislang nie aktiv
  auf 0 A gesetzt, sodass ein von einer früheren Sitzung oder manuell
  eingeschalteter Ausgang real eingeschaltet blieb, während die GUI
  standardmäßig „Aus" anzeigte (realer Hardware-Zustand wich von der Anzeige
  ab). Jetzt wird beim Verbindungsaufbau explizit auf 0 A gesetzt, bevor das
  Gerät als verbunden gilt (`lab_gui/device_worker.py`).
- **[Sicherheitskritisch] Sicherheits-Grenzwerte sind jetzt geräte-individuell
  statt geräteartweit global**: Der Software-Watchdog (`lab_gui/safety.py`)
  prüfte Last-/Netzteil-Grenzwerte bisher gemeinsam für alle Geräte einer Art
  — bei zwei baugleichen Netzteilen ließen sich also keine unterschiedlichen
  Schwellen setzen. Grenzwerte sind jetzt pro Geräte-ID konfigurierbar; der
  Einstellungen-Tab erzeugt dafür dynamisch eine eigene Grenzwert-Sektion je
  bekanntem Gerät, analog zu den Steuerung-Panels (`lab_gui/settings.py`,
  `lab_gui/settings_tab.py`). **Achtung**: Das Speicherformat für
  `safety_limits` in `settings.json` hat sich geändert (Schlüssel jetzt
  Geräte-ID statt Geräteart) — zuvor gespeicherte globale Grenzwerte werden
  beim Update nicht automatisch übernommen und müssen neu gesetzt werden.
- **Dark Mode: EIN-Buttons im Control-Panel jetzt grün**: `success` ist im
  Amber-Industrial-Theme bewusst amber (Theme-Akzent) statt grün — dadurch
  war der aktive Ausgang-Zustand im Dark Mode farblich kaum von anderen
  Buttons zu unterscheiden. Die EIN/AUS-Anzeige nutzt jetzt `check_pass`
  (immer grün/rot in beiden Themes, wie schon bei den Pass/Fail-Ergebnissen)
  statt `success` (`lab_gui/control_tab.py`).
- **Last-Panel flackerte beim Übernehmen im Control-Tab**: Der
  Sollwert-Übernehmen-Button rief die Worker-Setter bislang direkt als
  Python-Methode auf statt über eine Qt-Signal/Slot-Verbindung — das umging
  Qt's Thread-Routing und führte die blockierende Serial-I/O synchron im
  GUI-Thread statt im Worker-Thread aus (kurzes Einfrieren/Neuzeichnen).
  Jetzt korrekt über eine neue `DeviceWorker.set_load_setpoint`-Slot-Methode
  verbunden, wie bereits beim Netzteil-Pfad (`lab_gui/main_window.py`,
  `lab_gui/device_worker.py`).
- **Verlaufs-Diagramme aktualisierten nur mit ~2 Hz**: `_ScopeChart.
  paintEvent` berechnet das angezeigte Zeitfenster bei jedem Aufruf live über
  die aktuelle Uhrzeit — bei nur 2 Hz Repaint-Rate wirkte das Scrollen
  sichtbar ruckelig. Repaint-Intervall von 500 ms auf 33 ms (~30 Hz)
  reduziert (`lab_gui/timeline_tab.py`). Schnelleres Neuzeichnen allein
  brachte aber nichts, solange die zugrundeliegenden Messwerte selbst nur
  alle 500 ms (2 Hz) neu abgefragt wurden — `device_worker.POLL_INTERVAL_MS`
  daher zusätzlich auf 100 ms (10 Hz) gesenkt (5×), bewusst konservativ statt
  auf die vollen 30 Hz: pro Zyklus werden alle Geräte sequentiell abgefragt
  (eine Last macht bereits 4 Kommandos pro Zyklus), das HCS-34xx hängt an
  einem CP210x-USB-UART-Wandler (9600 Baud, oft ~16 ms Windows-VCP-
  Latenz-Timer pro Leseaufruf) — ein zu aggressiver Wert könnte ein Gerät mit
  Kommandos überfordern und Timeouts als (fälschliche) Verbindungsabbrüche
  auslösen (`lab_gui/device_worker.py`). **Noch nicht an echter Hardware
  verifiziert** (aktuell kein Gerät angeschlossen) — bei häufigeren
  „getrennt"-Log-Einträgen nach dem Update den Wert wieder erhöhen.
- **Testschritt-Tabelle: Spaltenbreiten skalierten nicht sinnvoll**: Beim
  Skalieren des Hauptfensters wuchs bisher nur die „Aktion"-Spalte (einzige
  Stretch-Spalte) übermäßig. „#", „Dauer" und „Aktiv" sind jetzt fest
  (`Fixed`), alle übrigen Spalten (inkl. „Aktion") teilen sich den
  verbleibenden Platz gleichmäßig (`Stretch`) (`lab_gui/testcase_tab.py`).
- **Control-Tab: Außenabstand zum Fensterrand ergänzt**: Die Geräte-Panels
  stießen links/oben direkt an den Fensterrand. `FlowLayout` (eigene
  Layout-Implementierung, `lab_gui/flow_layout.py`) berücksichtigte
  `contentsMargins()` nur in `minimumSize()` (der Container forderte dadurch
  zwar mehr Platz an), nicht aber in `setGeometry()`/`_do_layout()` — Panels
  wurden weiterhin relativ zum vollen, nicht margin-reduzierten Rect
  platziert, ein zunächst versuchter Fix allein in `control_tab.py` (Margin
  setzen) blieb daher wirkungslos. `setGeometry()`/`heightForWidth()` ziehen
  die Margins jetzt korrekt ab (`rect.marginsRemoved(...)`), Panels haben
  denselben Außenabstand wie den Innenabstand zueinander
  (`lab_gui/flow_layout.py`, `lab_gui/control_tab.py`).
- **Grauer Rand/graue Flecken um verschachtelte Panels — betraf mehr als nur
  das Dashboard**: Ursprünglich am Dashboard bemerkt (ScrollArea/Container
  zeigten den allgemeinen Seiten-Hintergrund `pal.bg` statt der Fläche der
  umschließenden GroupBox `pal.surface`, sichtbar als grauer Rand z.B. um das
  „Last 150W"-Panel), aber derselbe Effekt trat unabhängig davon an
  mehreren weiteren Stellen auf: reine Layout-Wrapper-`QWidget`s (Zeilen im
  Control-Tab-Formular, die Diagramm-Legende im Verlauf-Tab, der
  Status-Container in der Statusleiste) sowie `QLabel`s, die direkt (ohne
  Wrapper) im Layout einer `QGroupBox` hängen (Untertitel, Grenzwert-Warnung,
  Diagramm-Titel) malten ebenfalls opak den Seiten- statt den
  GroupBox-/Statusleisten-Hintergrund — sichtbar als graue Streifen/Flecken
  z.B. hinter jeder Eingabezeile im Steuerung-Tab oder unter dem
  Diagramm-Titel im Verlauf-Tab. Neue Hilfsfunktion `theme.no_own_background()`
  (Instanz-Stylesheet statt einer riskanten globalen `QGroupBox QWidget`-Regel,
  die wegen höherer Selektor-Spezifität versehentlich auch Buttons/Eingabefelder
  überschreiben würde) an allen gefundenen Stellen angewendet
  (`lab_gui/theme.py`, `lab_gui/dashboard.py`, `lab_gui/control_tab.py`,
  `lab_gui/timeline_tab.py`, `lab_gui/main_window.py`). In Light- und
  Dark-Theme verifiziert.
- **Diagramm-Hintergrund war immer schwarz**: `plot_bg`/`plot_grid` waren in
  beiden Paletten fest auf ein dunkles Oszilloskop-Schwarz gesetzt. Im
  Light-Theme jetzt hell (passend zur restlichen UI); im
  Amber-Industrial-Theme bewusst unverändert dunkel (`lab_gui/theme.py`).
- **Netzteil-Schalter im Control-Tab blieben nach „Alle Aus" auf EIN
  stehen**: Anders als bei der Last (Zustand kommt per echter
  Hardware-Rückfrage aus dem Poll-Zyklus) ist der EIN/AUS-Schalter eines
  Netzteil-Panels rein lokaler GUI-Zustand (das HCS-34xx-Protokoll kennt
  keine Abfrage des tatsächlichen Ausgangszustands). Schaltete der Worker den
  Ausgang selbst ab — „Alle Aus"-Button, Safety-Watchdog-Trip, Fenster
  schließen —, erfuhr das Panel davon nichts und zeigte weiter „EIN", obwohl
  der Ausgang real bereits aus war. Neues `DeviceWorker`-Signal
  `psu_output_state` informiert das Control-Tab-Panel jetzt explizit, sowohl
  beim Abschalten (`all_outputs_off`/`_kill_psu`) als auch beim
  (Wieder-)Verbinden (`lab_gui/device_worker.py`, `lab_gui/control_tab.py`,
  `lab_gui/main_window.py`).

## [0.6.1]

### Geändert
- **Aufzeichnung in den Verlauf-Tab verschoben**: der bisher eigenständige
  „Aufzeichnung"-Reiter (v0.3.0) ist entfallen; Start/Stop/Zurücksetzen sowie
  CSV-/MF4-Export sitzen jetzt oben im „Verlauf"-Tab, direkt über den
  Diagrammen, da beide Funktionen dieselben Messwerte betreffen. Der
  bisherige „Aufzeichnung zurücksetzen"-Button der Diagramm-Steuerung (löscht
  nur die Ringpuffer der Live-Ansicht) heißt jetzt „Anzeige zurücksetzen“, um
  ihn klar vom neuen, separaten Aufzeichnung-Reset zu unterscheiden — beide
  wirken unabhängig voneinander.
- Version auf 0.6.1 angehoben.

## [0.6.0]

### Hinzugefügt
- **Software-Watchdog / Sicherheitsabbruch**: schrittunabhängige, geräteartweite
  Grenzwerte (max. Spannung/Strom/Leistung je für Lasten und Netzteile,
  neuer Reiter-Abschnitt „Globale Grenzwerte" in den Einstellungen). Wird ein
  aktivierter Grenzwert überschritten, schalten **alle** Ausgänge sofort ab
  (Last: Ausgang AUS, Netzteil: Strom auf 0 A) — unabhängig davon, ob und
  welcher Testschritt gerade läuft (`lab_gui/safety.py`,
  `DeviceWorker.all_outputs_off`). Der Auslöser ist latchend: ein rotes
  Banner mit Grund bleibt stehen, bis er über „Quittieren" bestätigt wird;
  bis dahin ist ein Testlauf-Start gesperrt. Ein Statusleisten-Indikator
  zeigt „Sicherheit: AUS/AKTIV/AUSGELÖST".
- Während eines laufenden Testablaufs überwacht der Watchdog zusätzlich die
  beteiligten Geräte auf Verbindungsabbruch/veraltete Messwerte (2 s
  Toleranz, wie `testcase_runner.MEASUREMENT_STALE_S`) und löst ebenfalls
  aus — das deckt insbesondere unbeaufsichtigte Übernacht-Läufe ab, bei
  denen ein Gerät die Verbindung verliert.
- **Safe-Stop**: Stop-Button, ein fehlgeschlagener Testschritt und das
  Schließen des Fensters schalten jetzt ebenfalls alle Ausgänge ab (bisher
  blieb der zuletzt gesetzte Sollwert unbegrenzt aktiv). Zusätzlich ein
  manueller „ALLE AUS"-Panic-Button im Dashboard-Header.
- **Datei-Logging** (`lab_gui/app_logging.py`, `labdash.log` neben der .exe/
  dem Skript, rotierend): Verbindungs-Ereignisse, Sicherheitsabbrüche und
  Abschaltversuche sind damit auch bei der `--windowed`-.exe im Nachhinein
  nachvollziehbar.

## [0.5.0]

### Hinzugefügt
- **Pass/Fail-Grenzwerte pro Testschritt**: Jeder Aktionsschritt kann optional
  einen erwarteten Wertebereich für eine Messgröße (Spannung/Strom/Leistung
  des Schritt-Geräts) bekommen, z.B. „Spannung muss 11,8–12,2 V sein". Neue
  Spalte „Prüfung" im Testcase-Editor mit Kurzzusammenfassung („U: 11.8–12.2 V")
  und Dialog (`lab_gui/check_dialog.py`, analog zum Bedingungs-Dialog; sperrt
  OK bei Minimum > Maximum). Der Runner bewertet **die erste Messung nach
  Ablauf der Wartezeit** des Schritts (bzw. nach dem Signalende eines
  Arbiträrsignal-Schritts) — bewusst nicht den bis zu 500 ms alten
  Cache-Stand, der bei kurzer Wartezeit noch von vor dem Sollwert stammen
  könnte. Bleibt die Messung aus (Gerät tot/getrennt), schlägt der Schritt
  fehl (fail-fast wie bei Bedingungen).
- Ergebnisanzeige: bestandene Schritte werden dauerhaft grün, fehlgeschlagene
  rot markiert (in Schleifen „sticky": einmal rot bleibt rot); der Messwert
  steht als Tooltip an der Prüfzelle. Bestanden ist auch im Dark-Theme grün
  (neuer Palettenwert `check_pass`, da `success` dort bewusst amber ist). Die Statuszeile zeigt am Ende
  „Fertig – BESTANDEN (n Prüfungen)" bzw. „Fertig – NICHT bestanden (k/n
  Prüfungen fehlgeschlagen)"; die Farben bleiben zur Inspektion stehen, bis
  der nächste Lauf startet. Pro Schritt wählbar: „Bei Verletzung abbrechen"
  stoppt den Lauf sofort wie ein Gerätefehler (Quittieren über Stop),
  ansonsten läuft der Test durch und sammelt alle Ergebnisse.
- Deaktivierte Schritte werden weiterhin übersprungen und zählen nicht als
  Prüfung; die Prüfungszähler zählen jede Ausführung (ein Prüfschritt in
  einer 10er-Schleife = 10 Prüfungen).
- An echter Hardware verifiziert: HCS-Netzteil (U-/I-Prüfungen, Fail ohne
  Abbruch, Abbruchpfad inkl. Safe-Stop-Auslösung, automatische
  Geräteauflösung) und Korad-Last (U-/I-/P-Prüfungen ohne Quelle an den
  Klemmen, Fail-/Abbruchpfad, Eingang-aus-Wiederherstellung). Hinweis aus
  der Netzteil-Verifikation: Die Dauer-Spalte muss die reale Einschwingzeit
  abdecken — ohne Last fällt die Ausgangsspannung nach einem niedrigeren
  Sollwert nur langsam (Bleeder), siehe `lab_gui/README.md`.

### Geändert
- Version auf 0.5.0 angehoben. Testablauf-Dateiformat bleibt v2; Dateien ohne
  Prüfungen sind unverändert kompatibel, die neuen `check_*`-Felder werden
  beim Laden älterer Dateien mit Defaults aufgefüllt.

### Behoben
- Gesperrte Eingabefelder (`setEnabled(False)`) sahen app-weit exakt wie
  aktive aus, weil das globale Stylesheet keine `:disabled`-Regeln hatte und
  damit die native Ausgrau-Darstellung von Qt überschrieb — aufgefallen im
  „Prüfung definieren"-Dialog, dessen Felder bei inaktiver Prüfung gesperrt
  sind. Jetzt werden Eingabefelder und Checkboxen in beiden Themes sichtbar
  ausgegraut (betrifft z.B. auch das Wert-Feld bei Aktionen ohne Zahlenwert).

## [0.4.0]

### Hinzugefügt
- **Ablaufsteuerung im Testcase-Editor**: Schleifen, If/Else-Verzweigungen,
  While-Schleifen und einfache Laufvariablen, beliebig verschachtelbar —
  z.B. „wiederhole Schritte 3–7 zehnmal“ für Lade-/Entlade-Zyklen bei
  Akku-Tests, oder „entlade solange Spannung > 3,0 V“. Neuer Zeilentyp-Dropdown
  über das „+“-Menü im Testcase-Tab (Aktionsschritt/Schleife/Solange/Wenn/
  Sonst/Ende/Variable setzen/Variable erhöhen); Block-Start und -Ende werden
  als Paar eingefügt, verschachtelte Bloecke werden im Editor eingerückt
  dargestellt. Der Start-Button wird gesperrt, solange die Blockstruktur
  nicht ausbalanciert ist (fehlendes „Ende“, „Sonst“ ohne „Wenn“, …).
- **Bedingungen** (`lab_gui/condition_dialog.py`, neuer Dialog analog zu
  `signal_dialog.py`) können sich auf einen Live-Messwert (Spannung/Strom/
  Leistung eines Geräts, automatisch oder gezielt ausgewählt), die
  verstrichene Zeit (seit Blockstart oder seit Teststart) oder eine
  Laufvariable beziehen. Der Testrunner (`testcase_runner.py`) cached dafür
  neu die zuletzt empfangenen Messwerte (`DeviceWorker.load_measurement`/
  `psu_measurement`) und lässt den Ablauf bei einer veralteten oder fehlenden
  Messung bewusst fehlschlagen (fail-fast), statt mit einem stehengebliebenen
  Wert weiterzurechnen. While-Schleifen haben eine konfigurierbare
  Endlosschleifen-Bremse („Max. Durchläufe“, Default 1000).
- Neues Testablauf-Dateiformat v2 (`{"format": "labor-testcase", "version": 2,
  "steps": [...]}` statt eines nackten Arrays) für die zusätzlichen Felder;
  alte v1-Dateien werden weiterhin geladen. **v2-Dateien lassen sich nicht
  mit älteren Programmversionen öffnen** (klare Fehlermeldung statt Absturz).
- **Simulationsmodus simuliert jetzt auch eine elektronische Last**
  (`korad_kel102/mock.py`, `MockKoradKEL102`, analog zur bestehenden
  simulierten PSU) — damit lässt sich der Haupt-Anwendungsfall der neuen
  Bedingungen („entlade solange Spannung > 3,0 V“) ohne angeschlossene
  Hardware durchspielen.

### Geändert
- Version auf 0.4.0 angehoben.

## [0.3.0]

### Hinzugefügt
- **Neuer „Aufzeichnung“-Tab**: Start/Stop-Messwert-Logging für alle bekannten
  Geräte (Zeitstempel, Geräte-ID, Kanal, Wert), unabhängig vom Timeline-Tab
  und ohne dessen 30-Minuten-Ringpuffer-Deckelung. Neues Modul
  `lab_gui/recording.py` (`Recorder`) hängt sich dafür — analog zum
  Timeline-Tab — direkt an `DeviceWorker.load_measurement`/`psu_measurement`,
  sammelt aber nur, während eine Aufnahme aktiv ist.
- **Export als CSV und MF4** (`lab_gui/recording_export.py`): CSV im
  Long-Format (eine Zeile je Messwert), MF4 (ASAM MDF4, über die neue
  Abhängigkeit `asammdf`) mit einem Signal je Gerät+Kanal und eigenem
  Zeitvektor — beides ohne Resampling, auch bei unregelmäßig eintreffenden
  Messwerten (z.B. nach einem kurzen Verbindungsabbruch) verlustfrei. Export
  ist auch bei laufender Aufnahme möglich (liefert den Zwischenstand). Fehlt
  `asammdf`, bleibt der CSV-Export unabhängig davon nutzbar; der MF4-Export
  meldet den fehlenden Import als normale Fehlermeldung statt abzustürzen.

### Geändert
- Version auf 0.3.0 angehoben.

## [0.2.1]

### Hinzugefügt
- **Mehrsprachigkeit** (Deutsch/Englisch): JSON-basiertes i18n-System
  (`lab_gui/i18n.py`, `lab_gui/translations/{de,en}.json`) mit dem deutschen
  Originaltext als Schlüssel, damit noch nicht übersetzte Stellen automatisch
  auf Deutsch zurückfallen statt zu fehlen. Sprachwahl im Settings-Tab, wirkt
  sofort ohne Neustart; Control-, Dashboard-, Testcase-Tab und Signal-Dialog
  sind umgestellt.
- **Neuer „Timeline“-Tab**: fortlaufende Oszilloskop-Ansicht aller
  Geräte-Messwerte in Ringpuffern, mehrere per Button hinzufügbare Diagramme
  mit gemeinsamer Y-Achse je Einheit, eigenes QPainter-Rendering (keine
  externe Plot-Bibliothek nötig). Layout wird lokal gespeichert
  (`lab_gui/timeline_layout.json`, nicht versioniert).
- **OVP/OCP-Schwellenüberwachung**: Das Netzteil meldet seine aktuellen
  Schutzschwellen aktiv (neues `DeviceWorker`-Signal `psu_limits`);
  Control- und Testcase-Tab warnen jetzt, wenn ein eingegebener Sollwert die
  Schwelle überschreiten würde, statt dass das Gerät ihn kommentarlos
  ignoriert.
- **Zeilen-Hervorhebung im Testcase-Editor**: Die aktuell ausgewählte Zeile
  wird farblich markiert (Theme-Palette, Priorität
  Fehler > aktiver Schritt > Auswahl).

### Geändert
- Geräte-Panel im Control-Tab nutzt jetzt ein Flow-Layout (`flow_layout.py`)
  und bricht bei schmalem Fenster automatisch um, statt abgeschnitten zu
  werden.
- CI-Workflow bündelt `translations/` jetzt mit in die .exe.
- Version auf 0.2.1 angehoben.

### Behoben
- Beide Gerätetreiber (`hcs34xx`, `korad_kel102`) fingen ein ungültig
  gewordenes Serial-Port-Handle (z.B. nach Windows-Standby) nicht ab — die
  rohe `SerialException`/`OSError` lief an `device_worker.py` vorbei, das nur
  auf `PowerSupplyError`/`LoadError` reagiert, wodurch ein totes Gerät
  fälschlich als verbunden angezeigt blieb.
- `hcs34xx`: Ein von der aktuellen OVP/OCP-Schwelle abgelehnter Sollwert
  wurde wie ein Verbindungsabbruch behandelt statt als abgelehnter Wert
  erkannt zu werden.
- Testcase-Editor, Zeilenauswahl: Die „#“-Spalte war nicht anklickbar (fehlendes
  `ItemIsSelectable`-Flag); Verschieben/Entfernen einer Zeile ließ die
  farbliche Markierung teils an der falschen Zeile hängen, weil Qt während
  `removeRow()`/`insertRow()` zwischenzeitlich eine eigene, unpassende
  Auswahl feuert; das Öffnen des Geräte-/Aktion-Dropdowns einer markierten
  Zeile färbte fälschlich das komplette Popup-Menü statt nur die
  Tabellenzeile ein.

## [0.2.0]

### Hinzugefügt
- **Farb-Themes**: zwei durchgängige Paletten ("Modern Light" als Default,
  "Amber Industrial" als Dark Mode), umschaltbar per Checkbox im
  Settings-Tab und persistiert über Neustarts. Betrifft Hintergründe,
  Buttons, Tabs, Tabelle, Eingabefelder, Statuslabels sowie die
  Oszilloskop-Vorschau im Signal-Dialog. Theme-Wechsel wirkt sofort, ohne
  Neustart.
- **Material-Design-Icons** (qtawesome) für die Buttons in Testcase- und
  Control-Tab sowie den Umbenennen-Button im Dashboard; Icon-Farbe folgt
  automatisch dem aktiven Theme inkl. Hover-/Disabled-Zustand
  (`lab_gui/icons.py`).
- **Ausgang-Status farblich hervorgehoben**: Der EIN/AUS-Button der
  elektronischen Last färbt sich nach dem tatsächlichen, per Hardware-Abfrage
  (`get_input()`) ermittelten Zustand. Beim Netzteil (HCS-34xx, das laut
  Treiber-Doku keinen echten Ausgangsstatus liefert) zeigt die Färbung
  stattdessen den zuletzt hier geklickten Zustand.
- Simulationsmodus (virtuelles Labornetzteil `hcs34xx/mock.py`) für GUI-Tests
  ohne angeschlossene Hardware, umschaltbar im Settings-Tab.
- GitHub-Actions-Workflow zum automatischen Bauen der Windows-.exe bei jedem
  Push auf `master`.

### Geändert
- Geräte-Panel im Control-Tab richtet sich jetzt an seiner tatsächlichen
  Inhaltsbreite aus (linksbündig), statt sich über die volle Tab-Breite zu
  strecken.
- Version auf 0.2.0 angehoben.

### Technisch
- Neue Module: `lab_gui/theme.py` (Paletten + QSS), `lab_gui/icons.py`
  (IconButton), `lab_gui/settings.py`/`lab_gui/settings_tab.py`
  (persistierte App-Einstellungen: Simulationsmodus, Dark Mode).
- `DeviceWorker` sendet ein neues Signal `load_input_state` (device_id, on).
