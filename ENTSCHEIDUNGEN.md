# Entscheidungen

Getroffene Entscheidungen zu LabControl (Raspberry Pi, PC, Verbund, Funktionen), neueste zuerst. Jede
Entscheidung hat eine Kennung (PI-…), auf die CHANGELOG und Code verweisen. „Wahl“ ist die gewählte
Option, „Anmerkung“ die Notiz dazu. Neue Entscheidungen kommen oben unter „Einzelentscheidungen“ dazu.

## Einzelentscheidungen

### PI-113 – Alter der Werte vom Partner (30.12.2026)
- **Wahl a:** Alter ab Empfang mitzählen und nach jedem Schalten den Stand sofort neu holen. Umgesetzt in 1.0.13.

### PI-111 – Freigabe: LabControl 1.0.12, Log immer lokal (29.12.2026)
- **Wahl a:** Pull Request, bei grünen Prüfungen mergen, neue .exe für den PC, Pi aktualisieren.

### PI-108 – Pi-Stand passt nicht zu master (17.12.2026)
- **Wahl a:** Deploy-Repo am Pi per Force-Push auf master setzen, Arbeitskopie zurücksetzen, dann normal aufspielen.

### PI-107 – Freigabe: LabControl 1.0.11 (17.12.2026)
- **Wahl a:** Pull Request, mergen, Pi und PC aktualisieren.

### PI-106 – Einzelne Geräte entfernen bzw. nicht mehr verbinden (17.12.2026)
- **Wahl a:** Einstellungen → Geräte → „Gerät entfernen …“ für ein nicht verbundenes Gerät: Name, Grenzwerte und Kachel werden gelöscht, ein Generator verliert seinen gemerkten Port.

### PI-105 – DTR/RTS beim Öffnen von CH340-Ports (17.12.2026)
- **Wahl a:** Generator-Ports (Suche und Betrieb) mit DTR/RTS aus öffnen; am JDS2915 und MHS-5200A prüfen, sobald FG 1 wieder da ist.

### PI-104 – Welche CH340-Ports darf die Generator-Suche öffnen? (17.12.2026)
- **Wahl a:** Nur Ports, an denen schon ein Generator erkannt wurde (COM-Name bzw. USB-Pfad). Ein neuer Generator wird über Einstellungen → Geräte → „Generator suchen …“ verbunden; ohne Aktion wird kein fremder Port geöffnet.

### PI-103 – Freigabe: Werkzeug-Paket und LabControl 1.0.10 auf den Pi (17.12.2026)
- **Wahl a:** Pull Request, mergen, Pi aktualisieren und Paket kopieren; vorher prüfen, dass HCS16 aus ist (Eval Board stromlos).

### PI-102 – Welche Freigabe braucht Flashen von außen? (15.12.2026)
- **Wahl b:** Nur die bestehende Freigabe: Wer das Gerät steuern darf (Hauptschalter bzw. Verbund, „Steuern“ für das Gerät), darf es auch flashen.

### PI-101 – Wie kommt die Hex-Datei auf den Pi? (15.12.2026)
- **Wahl a:** Mit dem Auftrag: MCP-Werkzeug und REST-Aufruf schicken die Datei über den Verbund an den Besitzer, der die SHA-256-Summe prüft, sie ablegt und flasht.
- **Anmerkung:** Es soll auch manuell möglich sein, update-fähige Geräte zu flashen. Dafür braucht es einen Eintrag im Einstellungs-Menü mit der Option, ein flashbares hex vom Netzlaufwerk auszuwählen

### PI-100 – Wie kommt canflash auf den Pi? (15.12.2026)
- **Wahl a:** Beim Aufspielen mitkopieren: `deploy_pi.ps1` kopiert einen festen Stand der neXtBSW-Werkzeuge vom PC auf den Pi (eigener Ordner, nicht im LabControl-Repo), die Python-Pakete kommen ins LabControl-venv, den Stand nennt jedes Flash-Ergebnis.

### PI-99 – Verbund: Pi mit Kabel und WLAN, PC lässt nur eine Adresse durch (11.12.2026)
- **Wahl a:** Verbund nur über Kabel. Der Pi bekommt per Kabel eine feste Adresse (Reservierung im Router), Partner-Adresse und Firewall-Freigabe am PC zeigen auf diese Adresse, WLAN am Pi ist aus.

### PI-98 – Display-Schoner: Einstellung und Standard (01.12.2026)
- **Wahl a:** Standard **10 min**; Einstellungen → Allgemein, „Display aus nach“ mit Aus, 1, 2, 5, 10, 15, 30, 60 min (nur im Touch-Profil sichtbar).

### PI-97 – Display-Schoner: Was hält das Display wach, was weckt es? (01.12.2026)
- **Wahl a:** **Während eines Testablaufs bleibt es an.** Außerdem wecken es: Sicherheitsabschaltung, ALLE AUS, Ende eines Ablaufs und ein Ablaufschritt „Bestätigung“, der auf dich wartet.

### PI-96 – Display-Schoner: Wie geht das Display aus? (01.12.2026)
- **Wahl c:** Energiesparmodus (`wlopm`), das Display wird wirklich dunkel; vorher ein 10-s-Test am Display. Zeigt der Test, dass es nicht dunkel wird, zurück auf ein schwarzes Bild in LabControl (Licht bleibt an).

### PI-95 – Pi-Netzteile gesperrt, solange Claude (MCP) sie nutzt? (27.11.2026)
- **Wahl a:** Für Claude keine Sperre am Pi: die Kachel bleibt dort bedienbar und zeigt nur „von Claude über Labor genutzt“. Das Lebenszeichen bleibt (fehlt es 3 s, gilt wie bisher „Aus bei Verbindungsverlust“). Gleiches Verhalten wie bei den Geräten am PC. Testabläufe sperren weiter.
- **Anmerkung:** Hinweistext kürzen: nur "MCP"

### PI-94 – Netzteil nach Neustart der App: Ausgang steht EIN (1 V / 0 A) (27.11.2026)
- **Wahl a:** Beim Verbinden ein Netzteil im Übergabezustand (Ausgang EIN, 0 A) sofort auf Ausgang AUS schalten. Dieser Zustand stammt von LabControl selbst; Handbedienung und „beim Verbinden EIN“ mit Strom > 0 bleiben unberührt.

### PI-93 – Scharf schalten bei langsamer Zeitbasis (UNI-T, ab 0,1 s/div)? (24.11.2026)
- **Wahl c:** b sofort, a später nach der Prüfung am Gerät.
  - a: „SCAN“ als scharf werten, vorher am Gerät prüfen (Generator-Ausgang an einen freien Kanal, nicht am Evalboard – du sagst mir, wann umgesteckt ist).
  - b: Scharf schalten am UNI-T nur bis 50 ms/div (Fenster bis 400 ms); längere Fenster mit verständlicher Meldung ablehnen.

### PI-92 – Lokale 200-MB-Grenze am PC: noch nicht verschobene Erfassungen löschen? (24.11.2026)
- **Wahl a:** Am PC nichts Unverschobenes löschen, stattdessen ab 200 MB eine Warnung (Log + Statusleiste); am Pi bleibt die Grenze.

### PI-91 – Abläufe lesen, wenn das Netzlaufwerk nicht beschreibbar ist? (24.11.2026)
- **Wahl a:** Gemeinsame Ordner (Abläufe, Bausteine, Varianten) vom Netzlaufwerk lesen, solange es lesbar ist – auch wenn Schreiben scheitert; `list_testcases`/REST melden ausdrücklich, wenn der Ordner gar nicht erreichbar ist (statt leerer Liste).

### PI-90 – 1.0.2 nach master mergen, bevor das RTB geprüft ist? (22.11.2026)
- **Wahl a:** Mergen, sobald die Linux-Prüfung grün ist; der Contributor prüft danach, eine nötige Korrektur kommt als 1.0.3.

### PI-89 – Generator im Oszilloskop beim Beenden der App abschalten? (22.11.2026)
- **Wahl a:** So lassen: Beenden schaltet den Generatorausgang ab (wie beim JDS).

### PI-88 – Eingebauten Funktionsgenerator des MSO1154HD-S unterstützen? (22.11.2026)
- **Wahl b:** Wie a, zusätzlich Modulation (AM/FM/ASK/FSK/Wobbeln) und Lastwiderstand.
  - a: Als eigener Funktionsgenerator mit denselben Aktionen wie der JDS2915 (Kurvenform, Frequenz, Amplitude, Offset, Tastgrad, Ausgang EIN/AUS): Kachel, MCP, Ablaufschritte, ALLE AUS und Watchdog schalten ihn ab. Modulation und Arbiträr erst später.

### PI-87 – Pull Request #1 (Linux checks bei Pull Requests) mergen? (20.11.2026)
- **Wahl b:** Jetzt mergen als Squash (ein einzelner Commit auf master), danach aufräumen.

### PI-86 – Wie streng soll die Regel sein? (20.11.2026)
- **Wahl b:** Wie a, zusätzlich muss „Linux checks“ im Pull Request grün sein. Dafür ergänze ich in `linux-checks.yml` den Auslöser `pull_request`.
  - a: Pull Request Pflicht, auch für dich als Admin. Keine Pflicht-Prüfungen.

### PI-85 – Wie richten wir die Regel ein? (20.11.2026)
- **Wahl a:** Ich installiere `gh` per winget. Du meldest dich einmal mit `gh auth login` im Browser an. Danach lege ich die Regel per API an, prüfe sie und kann später auch die Pull Requests selbst anlegen.

### PI-84 – Stand mit PI-76/79/81/75/80 auf den Pi spielen? (17.11.2026)
- **Wahl a:** Jetzt auf den Pi spielen und die PC-.exe neu bauen. Ich prüfe vorher, dass HCS16 kein Board versorgt (Strom ≈ 0) und kein Lauf aktiv ist, sonst warte ich.

### PI-83 – Wohin mit dem Archiv? (17.11.2026)
- **Wahl b:** Nicht ins Repo: `archiv/` in .gitignore, Kopie auf das Netzlaufwerk (LABCONTROL/archiv).

### PI-82 – Erledigte LabControl-Artefakte löschen? (17.11.2026)
- **Wahl b:** Alle außer dem Stilkatalog löschen (falls du ihn für ein weiteres Farbschema noch nutzen willst).

### PI-81 – Netzteile morgens EIN vorgefunden (17.11.2026)
- **Wahl a:** Sichtbar machen: Das Log und der Bericht nennen beim ALLE AUS jedes Gerät, das nicht erreichbar war („Ausgang unbekannt“). Findet LabControl beim Verbinden ein Netzteil mit Ausgang EIN vor, zeigt die Kachel einen gelben Hinweis-Chip „beim Verbinden EIN“ (Tooltip mit Spannung/Strom), bis jemand schaltet. Kein automatisches Schalten.

### PI-80 – Funktionsgenerator: Tastgrad 99 % im Rechteck wirkungslos (17.11.2026)
- **Wahl a:** Erst mit der PI-75-Messung ohne Last nachmessen (Rechteck 1 kHz mit 10/50/90/99 %, Puls mit 99 %). Wirkt der Tastgrad im Rechteck nicht wie eingestellt: Ablauf-Schritt und Kachel lassen „Tastgrad“ nur noch bei Puls zu, bei Rechteck lehnt der Ablauf vor dem Start mit Meldung ab.

### PI-79 – Nur überwachte Geräte beim Abbruch ausschalten? (17.11.2026)
- **Wahl a:** Bei der **Sicherheitsabschaltung** nur die Geräte aus, die der Ablauf selbst schaltet, dazu das Gerät, das den Abbruch auslöst (z. B. das Netzteil mit zu hohem Strom). Nur gelesene Geräte bleiben, wie sie sind. Der Editor zeigt „Beim Abbruch aus: …“, der Bericht nennt die ausgeschalteten Geräte.

### PI-78 – Funktionsgenerator: Abbruch „Messwerte veraltet“ nach 2 s (17.11.2026)
- **Wahl a:** **Grenze je Gerät**: der Treiber gibt seine Grenze an (FG z. B. 5 s, alle anderen bleiben bei 2 s), **und** der FG fragt im Lauf nur noch die nötigen Felder jedes Mal ab, den Rest seltener, damit er wieder unter 1 s kommt.

### PI-77 – „Warten seit Aktion“: auch Schaltungen von Hand zählen? (17.11.2026)
- **Wahl a:** Der Besitzer des Geräts merkt sich je Gerät und Aktion den Zeitpunkt jeder Schaltung, die durch LabControl geht (Kachel, Ablauf, MCP, Partner), und teilt ihn im Verbund. Frontplatte zählt nicht (nicht erkennbar). Nach einem Neustart von LabControl ist der Zeitpunkt unbekannt → volle Wartezeit.

### PI-76 – Was schaltet ein Ablaufabbruch ab? (17.11.2026)
- **Wahl a:** **Abbruch-Block** im Ablauf: eigene Schritte, die bei jedem Abbruch laufen (Reihenfolge frei, Geräte, die dort nicht vorkommen, bleiben, wie sie sind). Ohne Block wie heute. Die Sicherheitsabschaltung (Watchdog) schaltet weiter alles ab.

### PI-75 – Funktionsgenerator JDS2915: DC-Modus liefert mehr als den Offset (17.11.2026)
- **Wahl a:** Erst am Gerät nachmessen (ohne Last, Oszi), welche Regel gilt. Danach im Treiber: bei DC setzt LabControl die Amplitude selbst auf 0, die Kachel zeigt in DC nur noch „Spannung“ (= Offset).

### PI-74 – Ablauf auf Freigabe durch Claude warten lassen? (17.11.2026)
- **Wahl a:** Neuer, eigener Schritt **„Warten auf Freigabe“**, den ein Programm mit Steuerrecht freigibt (MCP `continue_run`, REST), mit Höchstzeit; danach FAIL. Die „Bestätigung“ bleibt nur am Bildschirm.

### PI-73 – MCP: Oszilloskop asynchron scharf schalten? (17.11.2026)
- **Wahl a:** Neues Werkzeug **`arm`**: gibt sofort eine Kennung zurück; **`wait_capture`** (mit Höchstzeit) bzw. `get_capture` holen das Ergebnis, sobald getriggert. Dazwischen kann die Session schalten.

### PI-72 – Ablaufschritt „Oszilloskop scharf schalten“ mit Trigger? (17.11.2026)
- **Wahl a:** Zwei neue Schritte für PicoScope und UNI-T: **„Scharf schalten“** (Kanal/Quelle, Flanke, Pegel, Fenster, Vortrigger) kehrt sofort zurück, die folgenden Schritte laufen weiter; **„Auf Erfassung warten“** (mit Höchstzeit) holt das Ergebnis. Kurve als CSV und Bild im Bericht, Kennwerte prüfbar wie heute.

### PI-71 – Neue Schrittarten für Evalboard-Abläufe: welche zuerst? (16.11.2026)
- **Wahl a:** Erst (1) und (2) – sie reichen für den ersten Ablauf aus PI-69 –, dann (5) für Block B, und (3)/(4) nach Bedarf.

### PI-70 – WLAN-Aussetzer zwischen PC und Pi: wie lösen? (16.11.2026)
- **Wahl a:** **LAN-Kabel** zwischen Pi und Router bzw. PC. Der Aufbau bleibt, wie er ist.

### PI-69 – Evalboard-Tests künftig als LabControl-Testabläufe? (16.11.2026)
- **Wahl a:** Mischbetrieb wie oben, in dieser Reihenfolge: erst das WLAN-Problem (PI-70), dann der Ablauf „Aus/Ein mit Zeitregeln (≥ 10 s aus, ≥ 65 s seit dem letzten Reset) + S0-Strom“, danach Block B (Komparator mit Generator und Oszilloskop).

### PI-68 – Abschalten bei Verbindungsverlust: für alle gleich oder je Gerät? (16.11.2026)
- **Wahl a:** Einstellung **je Gerät** (Haken in der Kachel bzw. der Geräteliste): Standard „abschalten“ für alle Geräte, außer du nimmst den Haken heraus – also HCS16 aus, HCS60 und Last an.

### PI-67 – PicoScope und J-Link auch beim Partner als Kachel? (16.11.2026)
- **Wahl a:** Beide als **Anzeige-Kachel** beim Partner: PicoScope mit Status (frei/belegt, Gerät), J-Link mit Ziel, Zielspannung und letzter Aktion. Bedienen (Erfassen, Flashen, Prüfen) nur am Rechner, an dem das Gerät hängt.

### PI-66 – Doku: Links auf Batterie-Simulator und neXtBSW? (15.11.2026)
- **Wahl b:** Jetzt schon verlinken (Besucher sehen 404, bis du sie öffentlich stellst).

### PI-65 – Pi auf 0.70.0 aktualisieren? (15.11.2026)
- **Wahl a:** Jetzt: ins Pi-Repo pushen, pullen, Dienst neu starten, HCS16 danach wieder auf 12 V / 0,5 A.
- **Anmerkung:** Es ist Zeit für Version 1.0.0; Veröffentlichung der ersten Release Version

### PI-64 – Englische Oberflächentexte nachziehen? (15.11.2026)
- **Wahl a:** Jetzt alle 234 übersetzen (en.json), dazu eine Prüfung, die neue Texte ohne englischen Eintrag meldet.

### PI-63 – Doku: Bilder und Diagramme (15.11.2026)
- **Wahl a:** Screenshots per Skript (`tools/docs_screenshots.py`): die App im Simulationsmodus, PC- und Touch-Layout, mit festen Beispielabläufen. Bei neuen Versionen lassen sie sich neu erzeugen. Dazu Mermaid-Diagramme (Aufbau, Verbund, Ablauf eines Laufs). Bilder vor langem Text.

### PI-62 – Doku: Gliederung und Reihenfolge (15.11.2026)
- **Wahl b:** Diese Gliederung in einem Rutsch, ein Review am Ende.

### PI-61 – Doku: Sprache jetzt und später (15.11.2026)
- **Wahl a:** Deutsch in `docs/de/`; später kommt Englisch parallel in `docs/en/` mit denselben Dateinamen. Das README bleibt kurz auf Englisch (für Besucher auf GitHub) mit dem Hinweis „Dokumentation zurzeit auf Deutsch“ und Links.

### PI-60 – Doku: Form und Ort auf GitHub (15.11.2026)
- **Wahl b:** Wie a, dazu eine eigene Doku-Website über GitHub Pages (MkDocs: Navigation links, Suche), automatisch gebaut bei jedem Push.
  - a: Markdown-Dateien in `docs/` im Repo: GitHub zeigt sie direkt an, Diagramme als Mermaid (rendert GitHub selbst), Bilder in `docs/bilder/`. Das README wird zum kurzen Einstieg mit Links. Doku und Code ändern sich im selben Commit.

### PI-59 – 0.65.0–0.69.0 pushen und den Pi aktualisieren? (15.11.2026)
- **Wahl a:** Pushen (GitHub und Pi), am Pi pullen und den Dienst neu starten; danach HCS16 wieder auf 12 V / 0,5 A.

### PI-58 – FT-12 Abläufe debuggen: welcher Umfang? (15.11.2026)
- **Wahl a:** Haltepunkte je Zeile (nur in der Sitzung, nicht in der Datei), Anhalten/Weiter/Einzelschritt in der Ablauf-Leiste, „Ab hier starten“ im Kontextmenü, Variablen und letzte Messwerte während der Pause. Geräte bleiben, wie sie sind; Grenzwerte, Watchdog und Überwachen-Blöcke laufen weiter; Wartezeiten halten an. Nur in der Oberfläche, nicht über Kommandozeile/MCP.

### PI-57 – FT-11 Ergebnis-Übersicht und Trends: wo und wie? (15.11.2026)
- **Wahl a:** Jeder Lauf schreibt run-result.json. Neuer Reiter „Ergebnisse“: Läufe von PC und Pi, Filter je Ablauf, Verlauf bestanden/nicht bestanden, wackelnde Prüfungen (wechselndes Urteil), Messwert-Trend je Prüfung als Diagramm, Vergleich zweier Läufe. Dazu `main.py history` mit HTML-Ausgabe.

### PI-56 – FT-6 Restbus aus DBC: welcher Umfang? (15.11.2026)
- **Wahl c:** Wie a, zusätzlich E2E-Zähler/CRC nach dem neXtBSW-Profil.
  - a: Restbus je CAN-Interface: Botschaften aus der DBC auswählen (Zykluszeit aus der DBC, änderbar), Startwerte. Ablaufschritte „Restbus starten/stoppen“ und „Signal setzen“ (Botschaft.Signal = physikalischer Wert, Grenzen aus der DBC). Kachel zum Ein/Aus und Signale setzen. Ohne E2E-Zähler/CRC.

### PI-55 – FT-5 Varianten und Parametersätze: welcher Umfang? (15.11.2026)
- **Wahl a:** Variantendatei `/varianten/.json` mit Rollen („Versorgung“ → psu:HCS16, „Last“ → …) und Variablenwerten. Schritte können statt einer Geräte-ID eine Rolle tragen. Variante wählbar in der Ablauf-Leiste und per `--variant`; tabellengesteuert per `--matrix datei.csv` (eine Zeile = ein Lauf). Bericht und run-result.json nennen die Variante.

### PI-54 – Flashen über CAN aus LabControl heraus (15.11.2026)
- **Wahl b:** Wie a, dazu ein Knopf „Flashen …“ in der Prüfling-Kachel (Dateiauswahl, Fortschritt).
  - a: Ablaufschritt „Firmware flashen (CAN)“ am Prüfling und `main.py flash `: LabControl gibt den CAN-Kanal des Prüflings für die Dauer frei, startet canflash als Unterprozess (neXtBSW-Pfad in Einstellungen → Prüfling), Fortschritt im Log und im Bericht, danach Kanal wieder öffnen und UDS/XCP neu verbinden. Exit-Code ≠ 0 → Schritt nicht bestanden.

### PI-53 – XCP am Evalboard: passende Firmware/A2L besorgen? (14.11.2026)
- **Wahl a:** Demo-Firmware aus dem neXtBSW-Stand `main` in einem eigenen, sauberen Worktree bauen, per J-Link flashen, die A2L aus demselben Build nehmen; dann lesen und DemoSwc.CalPrm.FilterAlpha einmal schreiben, zurücklesen und auf den alten Wert zurücksetzen. UDS-Lesetest danach zur Kontrolle wiederholen. (J-Link EDU: einmal am Tag kann ein Bestätigungsdialog erscheinen – dann sage ich Bescheid.)
- **Anmerkung:** Flashen bevorzugt per CA N

### PI-52 – XCP-Hardwaretest am Evalboard: mit welcher Firmware? (14.11.2026)
- **Wahl a:** Erst lesen probieren: du schaltest das HCS16 wieder auf 12 V, ich lese mit der vorhandenen A2L nur EPK und Messgrößen. Passt der EPK nicht, melde ich das und frage nach b.

### PI-51 – Freigabe: Hardwaretest Spannungsprofil am Evalboard (HCS16)? (14.11.2026)
- **Wahl a:** Ja, wie beschrieben.

### PI-50 – FT-2 Spannungsprofile: wie geplant bauen oder Vorhandenes nutzen? (14.11.2026)
- **Wahl b:** Schlank: Arbiträrsignal um die Form **„Rampe“** (Start → Ziel, beide Richtungen) und das Intervall „so schnell wie quittiert, min. 100 ms“ ergänzen; im Bericht Soll gegen Ist und tatsächliche Abstände je Arbiträrsignal-Schritt. Profile = (verknüpfte) Bausteine; UDS vorher/nachher mit UDS-Schritten; CAN-Lücken mit FT-7.

### PI-49 – Korrektur zu PI-48: Aufräumen gibt es schon – was soll noch kommen? (13.11.2026)
- **Wahl b:** Nur verknüpfte Bausteine (Verweis statt Kopie: Änderung am Baustein wirkt in allen Abläufen; Datei bleibt ohne Baustein lauffähig).

### PI-48 – Fehlerbox oder Testablauf-Bausteine? (13.11.2026)
- **Wahl d:** Fehlerbox zurückbauen: Fehler sind Bausteinpaare, Aufräumen-Abschnitt + verknüpfte Bausteine ersetzen sie; Kachel und Kanal-Sperre entfallen.

### PI-47 – Fehlerbox am echten microHIL testen: was hängt an den Relais und Ausgängen?
- **entfallen** mit PI-48 d (Fehlerbox zurückgebaut, Fehler als Bausteine aus HIL-Schritten)

### PI-46 – UDS-Hardwaretest am Evalboard: wo hängt es, und wer legt den Schlüssel ab? (13.11.2026)
- **Wahl a:** Evalboard am PC (Interface in der Notiz), Firmware ist drauf.
- **Anmerkung:** A-CAN

### PI-45 – Freigabe: Pi und PC mit 0.57.1 neu starten? (12.11.2026)
- **Wahl a:** Ja, jetzt neu starten (Pi und PC).

### PI-44 – PI-41 c: Wie koppelt sich ein Programm? (12.11.2026)
- **Wahl b:** **Wie die Partner-Kopplung:** Das Programm fragt an und zeigt einen Code, LabControl zeigt „Programm XY möchte koppeln“ mit demselben Code, Bestätigen dort. Der Ablauf ist derselbe wie Pi ↔ PC, braucht aber ein Programm, das einen Code ausgeben kann.

### PI-43 – Was heißt „Einstellungen der Steuer-Kacheln synchron“? (12.11.2026)
- **Wahl b:** Wie a, dazu Name und Farbe der Kachel: Umbenennen und Umfärben am einen Rechner gilt auch am anderen. Der Besitzer des Geräts führt.
  - a: Nur die Eingabefelder: Sollwerte, Modus, Ausgang und Zellwerte folgen auf beiden Rechnern dem Gerät. Setzt einer 12 V, steht im Feld des anderen auch 12 V, solange dort niemand gerade tippt.

### PI-41 – „Fernsteuerung für andere Rechner“ – irreführend, besprechen (12.11.2026)
- **Wahl c:** Ersetzen: Auch Skripte und Rechner werden gekoppelt (Code bestätigen) statt zeitlich freigeschaltet. Es gibt dann eine Liste gekoppelter Clients.

### PI-40 – Freigabe: Pi und PC mit 0.54.0 neu starten? (12.11.2026)
- **Wahl a:** Ja, jetzt neu starten (Pi und PC).

### PI-39 – Hauptschalter mit Zeitfenster im Verbund? (12.11.2026)
- **Wahl b:** **Gekoppelter Partner ohne Hauptschalter, auch für Claude.** Claude bedient Pi-Geräte wie PC-Geräte, also mit der Ausnahme „ohne Hauptschalter“ am PC frei.
- **Anmerkung:** Status des MCP als Chip in die Statusleiste, Schalter für MCP in die Einstellungen

### PI-38 – Freigabe: Pi-Dienst mit 0.52.0 neu starten? (12.11.2026)
- **Wahl a:** Ja, jetzt neu starten (Pi und PC).

### PI-37 – Texteingabe am Pi: Felder öffnen keine Tastatur (12.11.2026)
- **Wahl a:** Eigene Texttastatur in LabControl, im Stil des Zahlenfelds: Feldname oben, Buchstaben (QWERTZ mit Umschalt und Umlauten), Ziffernreihe, Zeichen wie `. : - _ / @`, Leerzeichen, Löschen, Abbruch, Übernehmen. Öffnet im Touch-Profil bei jedem Textfeld. Unabhängig von squeekboard und Kiosk, am PC per Prüfung testbar.

### PI-36 – Freigabe: Seriennummern jetzt schreiben? (12.11.2026)
- **Wahl a:** Ja, so durchführen, mit „HCS16“ und „HCS60“.

### PI-35 – Seriennummern der Netzteile umprogrammieren: wie vorgehen? (12.11.2026)
- **Wahl a:** Erst lesend prüfen, dann schreiben: am PC das Silicon-Labs-Werkzeug (Simplicity Studio, „Xpress Configurator“ für CP210x) installieren, je ein Netzteil anstecken. Es zeigt Teilenummer, ob es ein Original ist, und ob die Beschreibung gesperrt ist, ohne etwas zu schreiben. Ist alles in Ordnung: nur die Seriennummer ändern (z. B. „HCS16“ und „HCS60“), zurücklesen, neu anstecken. Ich leite Schritt für Schritt an, du klickst. Ist es ein Nachbau oder gesperrt: zurück zu PI-34 a.

### PI-34 – Namen der beiden Netzteile am Pi (12.11.2026)
- **Wahl a:** Name nach Gerätetyp: LabControl liest beim Verbinden die Nennwerte (GMAX) und nennt die Netzteile `psu:hcs-16v` und `psu:hcs-60v`. Gleich, egal an welcher Buchse und wie viele stecken. Nur zwei Netzteile desselben Typs bräuchten zusätzlich die Buchse im Namen.
- **Anmerkung:** Kannst du prüfen, ob Seriennummern umprogrammieren gefahrlos möglich ist? Dann würde ich c) bevorzugen

## Übersicht PI-1 bis PI-45 und Nutzerwünsche (10.–12.11.2026)

| Punkt | Wahl | Bedeutung |
|---|---|---|
| **Grundlagen (10.11.)** | | |
| PI-1 Rolle | c | LabControl läuft am Pi und am PC; Abläufe und Einstellungen austauschbar |
| PI-2 Windows | a | weiter pflegen, eine Codebasis, CI für beide |
| PI-3 Pi | a | vorhandener Pi 5 mit 2 GB reicht (gemessen: 247 MB für LabControl) |
| PI-4 CAN | a | PCAN-USB mit SocketCAN |
| PI-5 Oberfläche | a | Touch-Profil in derselben Oberfläche |
| PI-6 Eingabe | a | eigenes Zahlen- und Hex-Feld, Systemtastatur für Text |
| PI-7 Abläufe | a | am Pi ausführen, bearbeiten am PC |
| PI-8 Fehltipps | b | einfacher Tipp, kein Halten für „Ausgang EIN“ |
| PI-9 Installation | a | Python-Umgebung und systemd |
| PI-10 PicoScope | a | am Pi, sobald die Bibliothek läuft |
| PI-11 Display | a | vorhandenes 7-Zoll-HDMI-Display |
| **Daten und Betrieb (10./11.11.)** | | |
| PI-12 Netzlaufwerk | b | Betriebsdaten je Rechner, Abläufe und Bausteine gemeinsam |
| PI-13 Ausfall | a | lokal bis 200 MB, später nachschieben |
| PI-14 SD-Karte | b | Stufe 1 und 2 entfernt, etwa 3 GB frei |
| PI-15 Log | a | jede Bedienung mit Herkunft · umgesetzt 0.41 |
| PI-16 Bootloader | a | aktualisiert, Bild ausgeblendet · umgesetzt |
| **PC-Oberfläche (11.11.)** | | |
| PI-17 Statuschips | a | auch am PC · umgesetzt 0.43 |
| PI-18 Sicherheits-Chip | a | auch am PC · umgesetzt 0.43 |
| PI-19 | – | zurückgezogen, ersetzt durch PI-22 |
| PI-20 Scrollleisten | b | schmal, beim Überfahren breit · umgesetzt 0.43 |
| PI-21 Übersicht | c | Umschalter bleibt, kompakt als Standard · umgesetzt 0.43 |
| PI-22 Testablauf am PC | a | Hinweis „Noch kein Testablauf“ mit „Öffnen“ und „Neu“ · umgesetzt 0.44 |
| **Verbund Pi + PC (11.11.)** | | |
| PI-23 Grundmodell | a | Verbund, Geräte bleiben, wo sie stecken · V1 umgesetzt 0.45 |
| PI-24 Leitstand | a | der startende Rechner führt, Partnergeräte als „Pi · NT1“ · umgesetzt 0.47 |
| PI-25 Belegung | a | belegte Kacheln am Besitzer gesperrt, ALLE AUS frei · umgesetzt 0.47 |
| PI-26 Verbindungsverlust | a | Lebenszeichen 1 s, nach 3 s Abschalten und Abbruch · umgesetzt 0.47 |
| PI-27 ALLE AUS | a | wirkt immer auf beide, solange gekoppelt · umgesetzt 0.45 |
| PI-28 CAN | a | nur der Pi sendet 0x130, Mithören vor dem Einschalten · umgesetzt 0.49 |
| PI-29 LAN-Oszilloskop | a | gehört einem Rechner, Warnung bei doppeltem Eintrag · umgesetzt 0.49 |
| PI-30 Speichern | a | Konfliktprüfung: Überschreiben / Kopie / Abbrechen · umgesetzt 0.46 |
| PI-31 J-Link | a | Flashen, Reset, Anhalten/Starten; RTT später · umgesetzt 0.48 |
| PI-32 MCP | a | über den PC, Pi-Geräte durchgereicht · umgesetzt 0.49 |
| PI-33 Aufzeichnung | a | der Leitstand zeichnet alles auf · umgesetzt 0.49 |
| **Geräte am Pi (12.11.)** | | |
| PI-34 Netzteil-Namen | a (c bevorzugt) | Name nach Gerätetyp; lieber Seriennummern umprogrammieren, falls gefahrlos · Prüfung und Vorgehen in PI-35 |
| PI-35 Prüfung | a | erst lesend prüfen, dann nur Seriennummern ändern · gemacht am Pi: beide echte CP2102, nicht gesperrt · Freigabe in PI-36 |
| PI-36 Schreiben | a | Seriennummern HCS16 / HCS60 geschrieben und zurückgelesen, Pi-Einstellungen übernommen (Sicherung settings.json.vor-PI-36), Dienst mit 0.50.2 neu gestartet · erledigt 12.11. |
| PI-37 Texteingabe | a | eigene Texttastatur im Touch-Profil · umgesetzt 0.51.0 |
| Verbund-Reiter | Nutzerwunsch | Reiter entfernt, Partnergeräte in Übersicht und Steuerung, Symbol als einziges Merkmal · umgesetzt 0.52.0 |
| PI-38 Neustart 0.52 | a | Pi-Dienst und PC-App neu gestartet (12.11. 17:06), alle Pi-Geräte wieder verbunden, Netzteile übernommen; der PC zeigt die 4 Pi-Geräte live, Steuern gesperrt, weil am Pi der Hauptschalter aus ist; nichts geschaltet · erledigt |
| PI-39 Hauptschalter im Verbund | b | gekoppelter Partner ohne Hauptschalter (Verbund-Kennung + eingetragene Adresse), auch für Claude über den PC; Notiz umgesetzt: Schalter „Claude (MCP) darf steuern“ in den Einstellungen, Chip „MCP“ oben; Hauptschalter mit Zeitfenster nur noch „für andere Rechner“ · umgesetzt 0.53.0 |
| PC-Oberfläche | Nutzerwunsch | Touch-Konzept auch am PC: Navigation links, Leiste oben statt Statusleiste, Meldungen als Hinweis; Dashboard-Streifen, Ziehen mit der Maus und normale Größen bleiben · umgesetzt 0.53.0 |
| KN-1…16 Knöpfe | Review | Text oder Symbol je Knopfgruppe, Entscheidungen im eigenen Artefakt · umgesetzt 0.54.0 |
| PI-40 Neustart 0.54 | Freigabe im Chat | Pi-Dienst und PC-App neu gestartet (12.11. 20:31), alle Pi-Geräte wieder verbunden; der PC meldet die 5 Pi-Geräte bedienbar, obwohl am Pi der Hauptschalter aus ist (PI-39 b im echten Verbund, nur gelesen, nichts geschaltet) · erledigt |
| Verbund symmetrisch | Nutzerwunsch | der gekoppelte Partner sieht und bedient alle Geräte des anderen Rechners, Freigabeliste nur noch für Fremde und Claude · umgesetzt 0.55.0 |
| PI-41 Hauptschalter für Fremde | c | Schalter mit Zeitfenster ersetzen durch gekoppelte Programme · umgesetzt 0.57.0 (PI-44) |
| PI-44 Programm koppeln | b | wie die Partner-Kopplung: tools/labcontrol_pair.py zeigt Code, LabControl fragt „Programm … möchte koppeln und steuern“, eigener Schlüssel (nur Fingerabdruck gespeichert), Liste „Gekoppelte Programme“ mit Aufheben · umgesetzt 0.57.0 |
| PI-43 Kacheln synchron | b | Felder folgen dem Gerät (alle Bedienwege), Name und Farbe vom Besitzer, Umbenennen/Umfärben in der Partnerkachel geht an ihn; Anordnung je Rechner · umgesetzt 0.56.0 |
| CAN stoßweise am Pi | Nutzerfeedback | Bus gemessen sauber (8 IDs exakt 100 ms); Ursache CAN-Lesen im seriellen Abfragezyklus (bis 700 ms) → eigener Lese-Thread je Interface · umgesetzt 0.57.1 |
| PI-45 Neustart 0.57.1 | Freigabe im Chat | Pi und PC neu gestartet (23:27): Zähler läuft mit 80 Botschaften/s mit, can0 verwirft keine mehr (dropped bleibt 10), Batterie-Simulator ohne „antwortet nicht mehr“ beim Start, beide sehen sich (PC 5, Pi 2 Geräte); nichts geschaltet · erledigt |
