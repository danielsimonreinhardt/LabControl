"""MCP-Server fuer LabControl: gibt einem KI-Assistenten (z.B. Claude Code)
Werkzeuge, um freigegebene Messgeraete zu lesen und zu steuern.

Laeuft als EIGENER Prozess ausserhalb der LabControl-.exe und spricht deren
Netzwerk-Schnittstelle an (siehe lab_gui/share_api.py). Alle Sicherheits-
entscheidungen fallen dort, nicht hier: dieser Server ist nur ein Uebersetzer
von Werkzeugaufrufen in HTTP-Anfragen. Er kann nichts, was die HTTP-Schnittstelle
nicht ohnehin erlaubt -- und diese verlangt den Token, die Freigabe "Steuern"
je Geraet und ein Steuerrecht: am selben Rechner den Schalter "Claude (MCP) darf
steuern", auf einem anderen Rechner eine Kopplung als Programm (tools/labcontrol_pair.py,
seit 0.57.0; der eigene Schluessel ersetzt dann den Token).

Konfiguration ueber Umgebungsvariablen:
  LABCONTROL_URL    Basisadresse, Standard http://127.0.0.1:8420
  LABCONTROL_TOKEN  Zugangstoken (LabControl -> Einstellungen -> Netzwerk) bzw. Schluessel des gekoppelten
                    Programms

Nur Standardbibliothek plus das Paket "mcp" (siehe requirements.txt).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import TextContent, ToolAnnotations

BASE_URL = os.environ.get("LABCONTROL_URL", "http://127.0.0.1:8420").rstrip("/")
TOKEN = os.environ.get("LABCONTROL_TOKEN", "")

# Muss ueber der Wartezeit des Servers liegen (share_remote.ALL_OFF_TIMEOUT_S =
# 15 s), sonst bricht dieser Client vor der Antwort des Geraets ab.
TIMEOUT_S = 25.0
# Oszilloskop-Erfassungen: Trigger-Timeout (max. 30 s) + Oeffnen (~4,5 s, dazu
# bis 2 s Pause nach dem letzten Schliessen) + Uebertragung.
SCOPE_TIMEOUT_S = 60.0
# wait_capture: LabControl wartet hoechstens so lange je Aufruf (scope_service.MAX_WAIT_S), der Client etwas laenger.
WAIT_MAX_S = 50.0

# Was der Assistent tun kann, wenn eine Anfrage abgewiesen wird. Die Codes sind
# die "error"-Felder der Antworten von lab_gui/share_api.py.
HINTS = {
    "unauthorized": "Der Token stimmt nicht. Aktuellen Token in LabControl unter Einstellungen -> "
                    "Netzwerk ablesen und LABCONTROL_TOKEN in der MCP-Konfiguration anpassen.",
    "token_not_configured": "In LabControl ist noch kein Token erzeugt. Freigabe aktivieren oder "
                            "unter Einstellungen -> Netzwerk 'Neu erzeugen' druecken.",
    "remote_control_inactive": "Steuern ist fuer diesen Zugang nicht erlaubt: am selben Rechner ist "
                               "'Claude (MCP) darf steuern' (Einstellungen -> Netzwerk) aus, oder LabControl "
                               "laeuft auf einem anderen Rechner und dieser MCP-Server ist dort nicht als "
                               "Programm gekoppelt. NUR DER NUTZER kann das aendern -- bitte darum bitten, "
                               "nicht versuchen zu umgehen.",
    "control_not_permitted": "Fuer dieses Geraet ist 'Steuern' in LabControl nicht angehakt.",
    "unknown_tile": "Unbekanntes oder nicht freigegebenes Geraet. list_devices zeigt, was freigegeben ist.",
    "locked": "Ein Testablauf laeuft oder die Sicherheitsabschaltung hat ausgeloest. Steuern ist gesperrt; "
              "lesen geht weiter. Nur 'all_off' bleibt moeglich.",
    "device_offline": "Das Geraet ist gerade nicht verbunden (USB/Kabel?).",
    "flash_refused": "Der Besitzer flasht nicht (Grund in 'message', z. B. Ausgang an, Testablauf, schon ein Vorgang, "
                     "canflash fehlt). Den Grund dem Nutzer nennen, nicht umgehen.",
    "not_flashable": "Dieses Geraet laesst sich nicht ueber LabControl flashen.",
    "sha256_mismatch": "Die Datei kam beschaedigt an -- erneut versuchen.",
    "device_error": "Das Geraet hat den Befehl abgelehnt oder ist nicht erreichbar (siehe message).",
    "exceeds_safety_limit": "Der Sollwert liegt ueber dem in LabControl aktiven Sicherheits-Grenzwert dieses "
                            "Geraets. Kleineren Wert waehlen; den Grenzwert aendert nur der Nutzer.",
    "value_out_of_range": "Wert ausserhalb des zulaessigen Bereichs (min/max stehen in der Antwort).",
    "rate_limited": "Zu viele Befehle in kurzer Zeit. Kurz warten.",
    "busy": "Es sind bereits zwei Befehle unterwegs. Kurz warten.",
    "all_off_incomplete": "Nicht alle Geraete liessen sich abschalten (Liste 'failures'). Nutzer informieren.",
    # Oszilloskope
    "unknown_scope": "Unbekanntes oder nicht freigegebenes Oszilloskop. list_scopes zeigt, was freigegeben ist.",
    "measure_not_permitted": "Fuer dieses Oszilloskop ist 'Messen' in LabControl (Einstellungen -> Netzwerk) "
                             "nicht angehakt. Nur der Nutzer kann das aendern.",
    "scope_in_test_run": "Ein Testablauf nutzt das Oszilloskop gerade. Nach dessen Ende erneut versuchen.",
    "scope_busy": "Das Oszilloskop ist gerade beschaeftigt (andere Erfassung oder LabControl selbst). "
                  "Ein paar Sekunden warten.",
    "scope_busy_external": "Das Oszilloskop ist angeschlossen, aber von einem anderen Programm belegt "
                           "(vermutlich PicoScope 7). Den Nutzer bitten, es zu schliessen.",
    "invalid_request": "Anfrage ungueltig (siehe message). get_scope_capabilities nennt, was geht.",
    "setting_not_supported": "Das Geraet kann diese Einstellung nicht; die Antwort nennt den naechsten "
                             "erlaubten Wert (z.B. max_range_v, min_interval_s).",
    "level_out_of_range": "Trigger-Pegel liegt ausserhalb des Messbereichs der Quelle: Pegel oder Bereich anpassen.",
    "duration_too_long": "Die Dauer passt nicht in den Speicher; max_duration_s nennt das Maximum.",
    "trigger_timeout": "Kein Trigger in der Wartezeit. Pegel/Flanke/Quelle pruefen, mit trigger_mode='auto' "
                       "nachsehen, was anliegt, oder den Nutzer nach dem Signal fragen.",
    "unknown_capture": "Erfassung nicht (mehr) im Speicher (es werden die letzten 50 gehalten). "
                       "Die CSV-Datei (csv_path) kann noch vorhanden sein.",
    "unknown_measurement": "Unbekannter Kennwert; 'allowed' listet die moeglichen.",
    "scope_armed": "An dem Oszilloskop wartet schon eine scharfe Erfassung. Mit wait_capture abholen oder mit "
                   "release_scope abbrechen.",
    "capture_pending": "Die Erfassung ist noch scharf und hat noch keine Daten. Erst wait_capture.",
    "cancelled": "Die scharfe Erfassung wurde abgebrochen (release_scope, Trennen in LabControl oder ein "
                 "Testablauf hat das Oszilloskop uebernommen). Bei Bedarf neu scharf schalten.",
    # Testlaeufe (0.59.0)
    "unknown_testcase": "Ablauf nicht im gemeinsamen Ordner. list_testcases zeigt die Namen.",
    "unknown_run": "Unbekannte Lauf-ID (es werden die letzten 30 Laeufe gehalten).",
    "editor_modified": "Im Editor von LabControl gibt es ungespeicherte Aenderungen. Den Nutzer bitten, zu "
                       "speichern oder zu verwerfen -- nicht umgehen.",
    "devices_missing": "Geraete des Ablaufs sind nicht verbunden (siehe message).",
    "invalid_testcase": "Der Ablauf laesst sich nicht laden oder hat keine aktiven Aktionsschritte (siehe message).",
    "not_running": "Dieser Lauf laeuft nicht (mehr).",
    "not_ready": "Der Lauf ist noch nicht fertig; Ergebnisdateien gibt es erst danach.",
    # Warten auf Freigabe (PI-74 a)
    "not_waiting_release": "Der Lauf wartet gerade nicht an einem Schritt 'Warten auf Freigabe' (get_run: "
                           "'waiting'). Nichts freigeben, was nicht wartet.",
    "release_mismatch": "Der Lauf wartet an einem anderen Freigabe-Schritt als angegeben ('waiting' nennt Schritt "
                        "und Kennung). Pruefen, ob wirklich dieser Wartepunkt gemeint ist.",
    "confirm_local_only": "Der Lauf wartet auf eine Bestaetigung, die NUR der Nutzer im LabControl-Fenster geben "
                          "kann. Den Nutzer darauf hinweisen -- nicht umgehen.",
}

INSTRUCTIONS = """\
Steuert reale Laborgeraete (Netzteile, elektronische Last, microHIL, Funktionsgenerator,
Batterie-Simulator, Multimeter) ueber LabControl und misst mit Oszilloskopen. Das ist Hardware: ein falscher Befehl kann Prueflinge
beschaedigen.

Vorgehen:
- Zuerst get_status und list_devices lesen. Steuern geht nur, wenn 'remote_control.effective' true
  ist UND das Geraet control_available=true meldet. ('effective' ist wahr, wenn am selben Rechner
  'Claude (MCP) darf steuern' an ist oder dieser Zugang als Programm gekoppelt ist.) Ist es falsch,
  den Nutzer bitten, das in LabControl einzuschalten -- nicht umgehen.
- Nur das tun, worum der Nutzer gebeten hat. Ausgaenge nicht von dir aus einschalten.
- Nach jedem Schreiben den Zustand mit read_device gegenpruefen (Messwert, nicht nur 'ok').
- Bei Auffaelligkeiten (unerwartete Werte, Fehlermeldungen) sofort all_off und den Nutzer informieren.
- Netzteil HCS-34xx: PSU_OUT_ON/PSU_OUT_OFF schalten den Ausgang wirklich (Sollwerte bleiben); PSU_CURR
  setzt nur die Strombegrenzung. Ohne Last sinkt die Spannung nach 'Ausgang AUS' langsam (~10 s) --
  fuer 'ist aus' den Zustand per read_device nach einigen Sekunden pruefen, nicht den ersten Messwert.
  Steht ein Netzteil in 'Handbedienung' (Schalter in der Kachel, nur der Nutzer bedient ihn), ist es nicht
  verfuegbar und Aktionen werden abgelehnt -- nicht umgehen, den Nutzer fragen.
  Feld found_on=1: das Netzteil stand beim Verbinden mit Ausgang EIN (Strombegrenzung > 0) -- LabControl hat
  nichts geschaltet; den Nutzer fragen, bevor du es bedienst. Es gilt, bis es ueber LabControl geschaltet wird.
- Funktionsgenerator JDS2915 (fg): Gleichspannung = FG_WAVE_DC (setzt die Amplitude selbst auf 0,01 V), dann
  FG_OFFS value=Spannung; am Ausgang liegt Offset + 5 mV (in DC gibt das Geraet Offset + Amplitude/2 aus, bei
  Amplitude genau 0 nur ~1/10 des Offsets). FG_AMPL ist in DC abgelehnt. FG_DUTY wirkt nur bei FG_WAVE_PULSE
  und ist sonst abgelehnt (Rechteck bleibt am Geraet 50 %) -- erst die Form setzen, nie umgehen.
- Funktionsgenerator MHS-5200A (fg, ID 'fg:mhs5200a-...', Feld profile='mhs5200a'): zwei Kanaele, keine Phase,
  kein Puls, kein DC. FG_DUTY nur bei FG_WAVE_SQUARE. FG_OFFS in Volt, hoechstens 120 % der halben Amplitude;
  FG_AMPL haelt den Offset in Volt und wird abgelehnt, wenn er nicht mehr passt (erst FG_OFFS senken).
- Generator im UNI-T-Oszilloskop (fg, ID '...:AWG1', Feld profile='unit_mso_awg'): EIN Kanal (channel=1), keine
  Phase. Dieselben FG_*-Aktionen; DC: FG_WAVE_DC, dann FG_OFFS = Spannung (keine Amplitude). FG_DUTY nur bei
  Rechteck und Puls. FG_WAVE_TRIANGLE = Rampe (Dreieck). Dazu Modulation: FG_MODE_BASE/AM/FM/ASK/FSK/SWEEP,
  FG_MOD_WAVE_SINE/SQUARE/UPRAMP/DNRAMP/NOISE, FG_MOD_FREQ, FG_AM_DEPTH, FG_FM_DEV, FG_FSK_RATE (ASK und FSK),
  FG_FSK_FREQ, FG_SWEEP_LIN/LOG, FG_SWEEP_START/STOP, FG_SWEEP_TIME; Lastwiderstand FG_LOAD (Ohm, 50..1000000,
  1000000 = hochohmig) -- Amplitude/Offset gelten an dieser Last, die Spannung am Ausgang aendert sich nicht.
  Sein Ausgang haengt oft am Eingang desselben Oszilloskops; nach dem Einstellen dort messen.
- Batterie-Simulator (battsim, 14 Zellen, Kanal = Zelle): erst BS_REMOTE_ON, dann Sollwerte
  (BS_CELL_VOLT/BS_ALL_VOLT) und Freigaben (BS_CELL_ON/BS_ALL_ON), zuletzt BS_OUT_ON. Ueber dem
  Grenzwert je Zelle (Feld voltage_limit) wird abgelehnt. Istwerte in cellN_voltage, Zustand in
  status ('Fernsteuerung' im Betrieb; 'FAIL' -> BS_RESET_FAIL, danach BS_OUT_ON erneut).
  BS_CELL_READ channel=Zelle und BS_STACK_READ lesen nur (Istwert in 'reading', V); vor einem
  Pruefling-Anschluss nach jedem Einschalten oder Flashen den Ablauf 'IO-131 BattSim Kartenzustand
  raeumen' fahren (kein Pruefling angeschlossen).
- Multimeter Rigol DM858E (dmm): erst die Messfunktion (DMM_DCV, DMM_RES, ...), dann lesen (DMM_READ_V/A/OHM/HZ/MS/
  NF/C, Wert in 'reading'). Lesen scheitert, wenn das Geraet etwas anderes misst oder ueberlaeuft (Feld overload=1).
  Vor DMM_DCI/DMM_ACI den Nutzer fragen, wo die Messleitungen stecken: in den Strombuchsen ist das Multimeter fast ein
  Kurzschluss. Vor Widerstand/Kapazitaet/Diode/Durchgang muss die Schaltung spannungsfrei sein.
- Flashen (flash_device, nur auf Bitte des Nutzers): Datei liegt auf diesem Rechner, das Geraet am Bus seines
  Besitzers (auch '@<rechner>/...'). Nach dem Flashen des Batterie-Simulators gilt IO-131 (siehe oben).
  Neue Firmware (BattSimFW, Statusbotschaft 0x121): fail_reason nennt den Grund ('Timeout 0x130',
  'Ueberlast 48 V', 'Strommessung ungueltig', 'Ueberspannung Zelle' ...), controller = Regler 1/0,
  supply_current in A, cellN_status = Kanalstatus (u. a. 'OL' = open load: Sollwert unter
  etwa 0,7 V ohne Last, die Endstufe liegt dann bei ihrem Boden, KEIN FAIL), fw_version. Bei der alten Firmware
  sind diese Felder leer.
- Verbund (zweite LabControl-Instanz, z. B. Raspberry Pi): deren Geraete erscheinen hier mit der Kennung
  '@<rechner>/<id>' (z. B. '@raspberrypi/psu:0001') und 'partner' im Eintrag. Sie werden genauso bedient;
  der Befehl geht ueber diesen Rechner an den Besitzer, der Grenzwerte, Handbedienung und Sperren
  prueft ('control_blocked' nennt den Grund, 'at' bei remote_control_inactive den Rechner).
  Das Geraet ist dort dann fuer Claude belegt; faellt die Verbindung 3 s aus, endet die Belegung und der
  Besitzer schaltet es ab (ausser dort ist 'Aus bei Verbindungsverlust' fuer dieses Geraet abgewaehlt).
  all_off wirkt auf beide Rechner.

Oszilloskope (list_scopes, get_scope_capabilities, acquire, arm, wait_capture, get_capture, measure,
plot_capture, release_scope):
- Messen schaltet nichts, braucht aber das Haekchen 'Messen' je Oszilloskop (kein Steuerrecht).
- Vor der ersten Messung an einem neuen Messpunkt den Nutzer nach Tastkopf (1:1/10:1) und erwartetem
  Pegel fragen und den Bereich (range_v) passend waehlen -- das Oszilloskop kann die Verdrahtung nicht pruefen.
- Alles in V, s, Hz. acquire liefert Kennwerte, Warnungen und eine Huellkurve, keine Rohdaten; Details
  ueber get_capture (Ausschnitt) oder die CSV-Datei (csv_path), Neuauswertung ohne neue Messung ueber measure.
  Mit plot_capture die Kurve als Bild ansehen, auch gezoomt -- vor allem bei unerwarteten Werten, Stoerungen,
  Schwingen oder Einschwingvorgaengen, die Kennwerte allein nicht zeigen.
- 'overrange' oder Warnungen ernst nehmen (Bereich erhoehen). Ein Kennwert None hat seinen Grund in 'unavailable'.
- Kanalnamen stehen in get_scope_capabilities: PicoScope 'A'/'B', UNI-T MSO1000HD (scpiscope) 'CH1'..'CH4',
  R&S RTB2002 (scpiscope) 'CH1'/'CH2' bzw. RTB2004 'CH1'..'CH4'.
- Die Verbindung bleibt 60 s nach der letzten Erfassung offen (PicoScope 7 kann das Geraet dann nicht
  oeffnen). Nach einer Messreihe release_scope aufrufen.
- Einschaltvorgaenge u. ae.: arm schaltet scharf und kehrt sofort mit capture_id zurueck (das Geraet wartet
  dann auf den Trigger, hoechstens arm_timeout_s). Danach schalten (control_device), dann wait_capture(capture_id)
  -- liefert das Ergebnis wie acquire, oder nach timeout_s state='armed' (bleibt scharf; erneut warten oder
  release_scope bricht ab). get_capture zeigt vorher nur den Zustand. Je Oszilloskop eine scharfe Erfassung.

Testablaeufe (list_testcases, run_testcase, get_run, stop_run, continue_run):
- Ein Ablauf ist eine gespeicherte, vom Nutzer erstellte Schrittfolge; statt vieler Einzelbefehle laeuft er
  mit Pruefungen, Sicherheits-Watchdog und Bericht wie aus dem Fenster. Nur Ablaeufe starten, um die der
  Nutzer gebeten hat. Steuerrecht wie bei control_device; waehrend des Laufs ist Steuern gesperrt.
- run_testcase liefert eine Lauf-ID; mit get_run den Stand abfragen (running, step, checks_failed,
  exit_code: 0 bestanden, 1 nicht bestanden, 2 Abbruch/Fehler). Am Ende stehen Bericht/JUnit/Ergebnis bereit
  (get_run mit file='result' liefert die Pruefergebnisse als JSON). stop_run haelt an; wie bei jedem Abbruch
  laeuft dann der Abbruch-Block des Ablaufs, sonst werden die Geraete abgeschaltet, die der Ablauf schaltet,
  plus das ausloesende -- nur gelesene bleiben an. 'shutdown' in get_run nennt Art (block/standard/watchdog/
  all_off), abgeschaltete ('off') und nicht erreichbare ('unreachable') Geraete. all_off schaltet ALLES ab.
- 'waiting' in get_run (auch 'run_waiting' in get_status): kind='confirm' = der Ablauf wartet auf eine
  Bestaetigung (Text in 'text'), die NUR der Nutzer im LabControl-Fenster geben kann -- den Nutzer darauf
  hinweisen, nicht umgehen. kind='wait_since' = Mindestzeit seit einer Schaltaktion, Rest in 'remaining_s'.
  kind='release' = Schritt 'Warten auf Freigabe' (Kennung in 'key', Rest in 'remaining_s'; ohne Freigabe
  in der Hoechstzeit scheitert der Lauf): freigeben mit continue_run(run_id, key) -- nur, wenn der Nutzer
  darum gebeten hat oder die vereinbarte Bedingung erfuellt ist. Steuerrecht wie bei control_device; der
  Bericht vermerkt die Freigabe mit Aufrufer und Uhrzeit.
"""

server = MCPServer("labcontrol", instructions=INSTRUCTIONS)


def _request(method: str, path: str, payload: dict | None = None,
             timeout: float = TIMEOUT_S) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(BASE_URL + path, data=data, method=method)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if TOKEN:
        request.add_header("Authorization", f"Bearer {TOKEN}")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, _parse(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, _parse(exc.read())
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise ToolError(
            f"LabControl unter {BASE_URL} nicht erreichbar ({exc}). Laeuft die App, ist die "
            f"Netzwerk-Freigabe aktiviert und stimmen Adresse und Port?"
        ) from exc


def _parse(raw: bytes) -> dict:
    try:
        parsed = json.loads(raw.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else {"raw": parsed}
    except (UnicodeDecodeError, ValueError):
        return {"raw": raw.decode("utf-8", "replace")[:500]}


def _fail(status: int, body: dict) -> ToolError:
    """Uebersetzt eine abgewiesene Anfrage in einen Werkzeugfehler mit Hinweis."""
    code = body.get("error", f"http_{status}")
    details = {k: v for k, v in body.items() if k not in ("v", "ok", "error")}
    text = f"{code} (HTTP {status})"
    if details:
        text += f": {json.dumps(details, ensure_ascii=False)}"
    if code in HINTS:
        text += f"\nHinweis: {HINTS[code]}"
    return ToolError(text)


def _fetch_png(path: str) -> bytes:
    """GET auf eine Bild-Route. Fehler kommen wie sonst als JSON und werden zu ToolError."""
    request = urllib.request.Request(BASE_URL + path, method="GET")
    if TOKEN:
        request.add_header("Authorization", f"Bearer {TOKEN}")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            data = response.read()
            if response.headers.get_content_type() != "image/png":
                raise ToolError(f"Unerwartete Antwort ({response.headers.get_content_type()}) statt PNG.")
            return data
    except urllib.error.HTTPError as exc:
        raise _fail(exc.code, _parse(exc.read())) from exc
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise ToolError(
            f"LabControl unter {BASE_URL} nicht erreichbar ({exc}). Laeuft die App, ist die "
            f"Netzwerk-Freigabe aktiviert und stimmen Adresse und Port?"
        ) from exc


def _checked(method: str, path: str, payload: dict | None = None, timeout: float = TIMEOUT_S) -> dict:
    status, body = _request(method, path, payload, timeout)
    if status in (200, 202):
        return body
    raise _fail(status, body)


READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)


@server.tool(annotations=READ_ONLY)
def get_status() -> dict:
    """Zustand von LabControl: Version, Sperrzustand ('lock': free / test_running /
    safety_tripped), Sicherheits-Watchdog ('safety') und ob die Fernsteuerung fuer DICH gerade freigegeben
    ist ('remote_control.effective'; 'local' sagt, ob der Aufruf vom selben Rechner kommt, 'program' nennt
    das gekoppelte Programm, als das dieser Zugang gilt). Zuerst aufrufen."""
    return _checked("GET", "/api/v1/status")


@server.tool(annotations=READ_ONLY)
def list_devices() -> dict:
    """Alle freigegebenen Geraete mit aktuellen Messwerten. Je Geraet: 'fields' (Messwerte mit
    Einheit), 'online'/'stale', und -- falls fuer Steuern freigegeben -- 'actions' (erlaubte Aktionen mit
    Wertebereich und Kanaelen) sowie 'control_available' bzw. der Sperrgrund in 'control_blocked'."""
    return _checked("GET", "/api/v1/values")


@server.tool(annotations=READ_ONLY)
def read_device(device_id: str) -> dict:
    """Aktuelle Messwerte EINES Geraets (z.B. 'psu:COM6', 'load:48DC385B3435'). Nach jedem Schreiben
    aufrufen, um die Wirkung zu pruefen. 'age_s' ist das Alter des Werts in Sekunden."""
    return _checked("GET", "/api/v1/tiles/" + urllib.parse.quote(device_id, safe=":"))


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False))
def control_device(device_id: str, action: str, value: float | None = None,
                   channel: int | None = None) -> dict:
    """Fuehrt EINE Aktion an einem Geraet aus. Die erlaubten 'action'-Codes samt Wertebereich und
    Kanalzahl stehen je Geraet in list_devices ('actions'). Beispiele:
      Netzteil  PSU_VOLT value=5.0 (V) | PSU_CURR value=0.5 (A) | PSU_OUT_ON | PSU_OUT_OFF
      Last      CURR value=2.0 (A) | VOLT (V) | RES (Ohm) | POW (W) | OUT_ON | OUT_OFF
      microHIL  HIL_OUT_ON/HIL_OUT_OFF channel=1..8 | HIL_RELAY_ON/HIL_RELAY_OFF channel=1..4 |
                HIL_AOUT channel=1..2 value=mV
      Funktionsgenerator  FG_FREQ (Hz) | FG_AMPL (V, Spitze-Spitze) | FG_OFFS (V) | FG_DUTY (%) |
                FG_WAVE_SINE/SQUARE/PULSE/TRIANGLE/DC | FG_OUT_ON/FG_OUT_OFF, jeweils channel=1..2
                DC-Spannung: FG_WAVE_DC (setzt die Amplitude selbst auf 0,01 V), dann FG_OFFS value=Spannung;
                am Ausgang liegt Offset + 5 mV. FG_AMPL ist in DC abgelehnt. FG_DUTY nur bei FG_WAVE_PULSE
                (bei Rechteck bleibt das Geraet bei 50 %), sonst abgelehnt -- die Form wird nie still umgeschaltet.
                Generator im UNI-T-Oszilloskop ('...:AWG1'): nur channel=1, dazu FG_MODE_*, FG_MOD_*, FG_AM_DEPTH,
                FG_FM_DEV, FG_FSK_*, FG_SWEEP_*, FG_LOAD (Ohm) -- siehe list_devices 'actions'.
      Batterie-Simulator  BS_* (siehe list_devices); Lese-Aktionen BS_CELL_READ channel=1..14 und BS_STACK_READ
                aendern nichts und liefern den Istwert in 'reading' (V).
      Multimeter  DMM_DCV | DMM_ACV | DMM_RES | ... (Messfunktion) | DMM_RANGE_AUTO | DMM_RANGE value=Stufe
                (1 = kleinster Bereich) | DMM_SPEED_SLOW/MEDIUM/FAST; Lese-Aktionen DMM_READ_V, DMM_READ_A,
                DMM_READ_OHM, DMM_READ_HZ, DMM_READ_MS, DMM_READ_NF, DMM_READ_C mit dem Messwert in 'reading'.
    'value' nur bei Aktionen mit Wert, 'channel' nur beim microHIL, Funktionsgenerator und Batterie-Simulator. Bei Erfolg kommt 'ok': true zurueck
    (das Geraet hat bestaetigt); mit 'status': 'pending' ist der Befehl unterwegs, sein Ausgang aber
    unbekannt -- dann mit read_device nachsehen. Fehler kommen als Werkzeugfehler mit Hinweis."""
    payload: dict = {"action": action}
    if value is not None:
        payload["value"] = value
    if channel is not None:
        payload["channel"] = channel
    return _checked("POST", "/api/v1/tiles/" + urllib.parse.quote(device_id, safe=":") + "/actions", payload)


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def all_off() -> dict:
    """NOTAUS: schaltet ALLE Ausgaenge aller Geraete ab (Last-Eingang, Netzteil-Strom auf 0 A,
    microHIL-Ausgaenge). Geht immer -- auch ohne Steuerrecht, bei laufendem Testablauf und
    nach einer Sicherheitsabschaltung. Bei Zweifeln oder Auffaelligkeiten sofort aufrufen.
    'unreachable' nennt Geraete, die ALLE AUS nicht erreicht hat (fehlgeschlagen oder vorher getrennt) --
    deren Ausgang ist unbekannt (ein HCS-34xx behaelt seinen Zustand): den Nutzer darauf hinweisen."""
    return _checked("POST", "/api/v1/all-off", {})


# -- Testablaeufe (0.59.0) -------------------------------------------------------


@server.tool(annotations=READ_ONLY)
def list_testcases() -> dict:
    """Namen der gespeicherten Testablaeufe im gemeinsamen Ordner (fuer run_testcase) und die letzten
    Laeufe mit Ergebnis."""
    names = _checked("GET", "/api/v1/testcases")
    runs = _checked("GET", "/api/v1/runs")
    result = {"testcases": names.get("testcases", []), "recent_runs": runs.get("runs", [])[:10]}
    source, problem = names.get("source", ""), names.get("problem", "")
    if source:
        result["source"] = source
    if source == "local" and problem:
        result["note"] = (f"Der gemeinsame Ordner auf dem Netzlaufwerk ist nicht erreichbar ({problem}); gezeigt "
                          "wird nur der lokale Ordner. Den Nutzer bitten, das Netzlaufwerk zu pruefen.")
    elif source == "network_readonly":
        result["note"] = (f"Netzlaufwerk nur lesbar ({problem}): Ablaeufe laufen, Berichte und Erfassungen bleiben "
                          "lokal, bis es wieder beschreibbar ist.")
    return result


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False))
def run_testcase(testcase: str, variables: dict[str, float] | None = None, variant: str | None = None) -> dict:
    """Startet einen gespeicherten Testablauf (Name aus list_testcases, z. B. 'ladetest.json'). Optional
    Laufvariablen vorbelegen und eine Variante waehlen (Name einer Variantendatei im gemeinsamen Ordner
    'varianten'; belegt Rollen mit Geraeten und Parameter mit Werten; ohne Angabe die im Editor gewaehlte).
    Liefert die Lauf-ID ('run'); danach mit get_run den Stand abfragen. Schaltet Geraete gemaess Ablauf -- nur
    auf Bitte des Nutzers starten."""
    payload: dict = {"testcase": testcase}
    if variables:
        payload["vars"] = variables
    if variant:
        payload["variant"] = variant
    return _checked("POST", "/api/v1/runs", payload, timeout=TIMEOUT_S)


@server.tool(annotations=READ_ONLY)
def get_run(run_id: str, file: str | None = None) -> dict:
    """Stand eines Laufs (running, step/steps_total, checks_total/checks_failed, status, exit_code, error,
    Meldungen in 'events', 'waiting': wartet auf Bestaetigung im LabControl-Fenster, Mindestzeit oder Freigabe
    ueber continue_run; 'shutdown' nach einem Abbruch: Abbruch-Block oder Standard-Abschaltung, abgeschaltete
    und nicht erreichbare Geraete). Mit file='result' stattdessen das Ergebnis als JSON (je Pruefschritt Werte und
    Urteil, Anforderungen, Geraete); file='junit' liefert das JUnit-XML als Text. Den HTML-Bericht oeffnet
    der Nutzer in LabControl oder im Berichtsordner."""
    path = "/api/v1/runs/" + urllib.parse.quote(run_id, safe="")
    if file is None:
        return _checked("GET", path + "?events=0")
    if file == "result":
        return _checked("GET", f"{path}/result")
    if file != "junit":
        raise ToolError("file muss 'result' oder 'junit' sein")
    request = urllib.request.Request(BASE_URL + f"{path}/junit", method="GET")
    if TOKEN:
        request.add_header("Authorization", f"Bearer {TOKEN}")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            return {"junit": response.read().decode("utf-8", "replace")}
    except urllib.error.HTTPError as exc:
        raise _fail(exc.code, _parse(exc.read())) from exc
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise ToolError(f"LabControl unter {BASE_URL} nicht erreichbar ({exc}).") from exc


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def stop_run(run_id: str) -> dict:
    """Haelt einen laufenden Testablauf an (wie der Stop-Knopf): Abbruch-Block des Ablaufs, sonst werden die
    Geraete abgeschaltet, die der Ablauf schaltet. Fuer alles aus: all_off."""
    return _checked("POST", "/api/v1/runs/" + urllib.parse.quote(run_id, safe="") + "/stop", {})


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False))
def continue_run(run_id: str, key: str | None = None, step: int | None = None) -> dict:
    """Gibt einen Lauf frei, der an einem Schritt 'Warten auf Freigabe' wartet (get_run: waiting.kind='release');
    danach schaltet der Ablauf weiter. key (Kennung des Schritts, waiting.key) und/oder step (Schrittnummer)
    angeben, damit nicht versehentlich ein anderer Wartepunkt freigegeben wird. Eine Bestaetigung
    (waiting.kind='confirm') geht hierueber NICHT -- die gibt nur der Nutzer im LabControl-Fenster."""
    payload: dict = {"by": "MCP"}
    if key is not None:
        payload["key"] = key
    if step is not None:
        payload["step"] = step
    return _checked("POST", "/api/v1/runs/" + urllib.parse.quote(run_id, safe="") + "/continue", payload)


# -- Oszilloskope --------------------------------------------------------------


FLASH_WAIT_MAX_S = 50.0       # je Aufruf (wie wait_capture); flash_device/get_flash erneut aufrufen
FLASH_UPLOAD_TIMEOUT_S = 90.0
FLASH_MAX_FILE_BYTES = 4 * 1024 * 1024
FLASH_FINAL = ("done", "failed")


def _flash_wait(flash_id: str, wait_s: float) -> dict:
    """Stand eines Flash-Vorgangs, bis er fertig ist oder wait_s um ist."""
    import time
    deadline = time.monotonic() + max(0.0, min(float(wait_s), FLASH_WAIT_MAX_S))
    path = "/api/v1/flash/" + urllib.parse.quote(flash_id, safe="")
    while True:
        status = _checked("GET", path)
        if status.get("state") in FLASH_FINAL or time.monotonic() >= deadline:
            return status
        time.sleep(1.0)


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False))
def flash_device(device_id: str, hex_file: str, wait_s: float = 50.0) -> dict:
    """Flasht ein Geraet am CAN-Bus seines Besitzers mit einer Anwendungs-Hex-Datei (zuerst Batterie-Simulator,
    z. B. '@raspberrypi/battsim:socketcan:can0'). hex_file ist ein Pfad auf DIESEM Rechner; die Datei geht mit dem
    Auftrag an den Besitzer (bis 4 MB, SHA-256 wird geprueft). Nur auf Bitte des Nutzers.
    Der Besitzer lehnt ab, wenn der Ausgang an ist, ein Testablauf laeuft oder er nicht in Standby kommt; sonst:
    Fernsteuerung aus, Kanal frei, canflash, neue Firmware-Version aus 0x121. Wartet hoechstens wait_s (bis 50 s);
    noch nicht fertig -> mit get_flash(flash_id) weiter warten. Ergebnis: state done/failed, ok, message, check
    ('Check OK (CRC-32 ...)'), fw_before, fw_version, output (canflash-Ausgabe), hint (Batterie-Simulator: vor
    dem Anschliessen eines Prueflings den Ablauf 'IO-131 BattSim Kartenzustand raeumen' fahren)."""
    import base64
    import hashlib
    path = os.path.expanduser(hex_file)
    try:
        size = os.path.getsize(path)
        if not 0 < size <= FLASH_MAX_FILE_BYTES:
            raise ToolError(f"{hex_file}: leer oder groesser als {FLASH_MAX_FILE_BYTES // (1024 * 1024)} MB")
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        raise ToolError(f"{hex_file} nicht lesbar: {exc}") from exc
    payload = {"file_name": os.path.basename(path), "sha256": hashlib.sha256(data).hexdigest(),
               "data": base64.b64encode(data).decode("ascii")}
    started = _checked("POST", "/api/v1/tiles/" + urllib.parse.quote(device_id, safe=":") + "/flash", payload,
                       timeout=FLASH_UPLOAD_TIMEOUT_S)
    result = _flash_wait(str(started.get("flash_id", "")), wait_s)
    return {"flash_id": started.get("flash_id"), "sha256": payload["sha256"], **result}


@server.tool(annotations=READ_ONLY)
def get_flash(flash_id: str, wait_s: float = 30.0) -> dict:
    """Stand eines Flash-Vorgangs (flash_device), wartet hoechstens wait_s (bis 50 s) auf das Ende."""
    return _flash_wait(flash_id, wait_s)


def _scope_path(scope_id: str, suffix: str = "") -> str:
    return "/api/v1/scopes/" + urllib.parse.quote(scope_id, safe=":") + suffix


@server.tool(annotations=READ_ONLY)
def list_scopes() -> dict:
    """Freigegebene Oszilloskope mit Zustand: 'measure' (fuer Erfassungen freigegeben),
    'measure_available'/'measure_blocked' (geht es JETZT, sonst Grund), 'state' (idle / connected /
    acquiring / armed / test / offline), Modell und Seriennummer. 'disconnect_in_s': Restzeit bis zum
    automatischen Trennen einer offenen Verbindung; bei 'armed' nennt 'armed_capture' die scharfe Erfassung."""
    return _checked("GET", "/api/v1/scopes")


@server.tool(annotations=READ_ONLY)
def get_scope_capabilities(scope_id: str) -> dict:
    """Was ein Oszilloskop kann: Kanaele mit Bereichen (+-V Vollausschlag am Eingang, ohne Tastkopf)
    und Kopplungen, max. Abtastrate, Speichertiefe, Bandbreite, Aufloesung, Triggerarten/-quellen und
    Hinweise ('notes'). Vor der ersten Erfassung lesen und die Einstellungen danach waehlen."""
    return _checked("GET", _scope_path(scope_id, "/capabilities"))


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def acquire(scope_id: str, channels: list[dict], duration_s: float | None = None,
            sample_interval_s: float | None = None, samples: int | None = None,
            pre_trigger_pct: float = 0.0, trigger_mode: str = "auto", trigger_source: str | None = None,
            trigger_level_v: float = 0.0, trigger_edge: str = "rising", trigger_timeout_s: float = 1.0,
            measurements: list[str] | None = None, envelope_points: int = 200) -> dict:
    """Eine Erfassung mit vollstaendiger Einstellung (nichts bleibt von vorher stehen).

    channels: Liste von {"name": "A", "range_v": 5, "coupling": "DC"|"AC", "probe": 1|10}; range_v ist
      der Vollausschlag +-V an der Tastkopfspitze, gewaehlt wird der naechstgroessere Geraetebereich.
    Zeit: GENAU EINES von duration_s (feinste Aufloesung, die in den Speicher passt) oder
      sample_interval_s; optional samples. pre_trigger_pct: Anteil der Erfassung vor dem Trigger (t=0).
    Trigger: trigger_mode 'none' (freilaufend) | 'auto' (wartet trigger_timeout_s, erfasst dann trotzdem)
      | 'single' (nur mit Trigger, sonst Fehler trigger_timeout); Quelle = erster Kanal, falls nicht
      angegeben; Pegel in V an der Tastkopfspitze; Flanke 'rising'|'falling'.
    measurements: z.B. ["vpp","frequency","duty","rise_time"] (Standard: vmin, vmax, vpp, vmean, vrms,
      frequency, duty). Weitere: vbase, vtop, amplitude, period, fall_time, overshoot, undershoot, edge_count.
    Antwort: capture_id, triggered, tatsaechliche Einstellungen ('actual'), Kennwerte je Kanal mit
    'overrange' und Gruenden fuer fehlende Werte ('unavailable'), 'warnings', eine Min/Max-Huellkurve mit
    envelope_points Abschnitten (0 = keine) und csv_path mit allen Rohdaten. Dauert bei der ersten
    Erfassung ~5 s laenger (Verbinden)."""
    timing: dict = {"pre_trigger_pct": pre_trigger_pct}
    if duration_s is not None:
        timing["duration_s"] = duration_s
    if sample_interval_s is not None:
        timing["sample_interval_s"] = sample_interval_s
    if samples is not None:
        timing["samples"] = samples
    trigger: dict = {"mode": trigger_mode, "level_v": trigger_level_v, "edge": trigger_edge,
                     "timeout_s": trigger_timeout_s}
    if trigger_source is not None:
        trigger["source"] = trigger_source
    payload: dict = {"channels": channels, "timing": timing, "trigger": trigger,
                     "envelope_points": envelope_points}
    if measurements:
        payload["measurements"] = measurements
    return _checked("POST", _scope_path(scope_id, "/acquire"), payload, timeout=SCOPE_TIMEOUT_S)


def _arm_payload(channels: list[dict], duration_s: float | None, sample_interval_s: float | None,
                 samples: int | None, pre_trigger_pct: float, trigger_mode: str, trigger_source: str | None,
                 trigger_level_v: float, trigger_edge: str, timeout_s: float, measurements: list[str] | None,
                 envelope_points: int) -> dict:
    timing: dict = {"pre_trigger_pct": pre_trigger_pct}
    if duration_s is not None:
        timing["duration_s"] = duration_s
    if sample_interval_s is not None:
        timing["sample_interval_s"] = sample_interval_s
    if samples is not None:
        timing["samples"] = samples
    trigger: dict = {"mode": trigger_mode, "level_v": trigger_level_v, "edge": trigger_edge, "timeout_s": timeout_s}
    if trigger_source is not None:
        trigger["source"] = trigger_source
    payload: dict = {"channels": channels, "timing": timing, "trigger": trigger, "envelope_points": envelope_points}
    if measurements:
        payload["measurements"] = measurements
    return payload


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def arm(scope_id: str, channels: list[dict], trigger_level_v: float, duration_s: float | None = None,
        sample_interval_s: float | None = None, samples: int | None = None, pre_trigger_pct: float = 10.0,
        trigger_source: str | None = None, trigger_edge: str = "rising", trigger_mode: str = "single",
        arm_timeout_s: float = 60.0, measurements: list[str] | None = None, envelope_points: int = 200) -> dict:
    """Schaltet das Oszilloskop scharf und kehrt SOFORT zurueck, sobald es auf den Trigger wartet -- danach
    kann geschaltet werden (z. B. Netzteil ein), das Ereignis wird trotzdem erfasst. Einstellungen wie acquire
    (channels, Zeit, Trigger-Quelle/Pegel/Flanke, pre_trigger_pct, measurements). trigger_mode 'single'
    (nur mit Trigger) oder 'auto' (nach arm_timeout_s trotzdem erfassen). arm_timeout_s: wie lange es
    hoechstens scharf bleibt (bis 3600 s); ohne Trigger danach Fehler trigger_timeout.
    Antwort: capture_id, state ('armed', selten schon 'done'), trigger. Ergebnis mit wait_capture(capture_id)
    holen; release_scope bricht ab. Je Oszilloskop nur eine scharfe Erfassung (sonst scope_armed)."""
    payload = _arm_payload(channels, duration_s, sample_interval_s, samples, pre_trigger_pct, trigger_mode,
                           trigger_source, trigger_level_v, trigger_edge, arm_timeout_s, measurements,
                           envelope_points)
    return _checked("POST", _scope_path(scope_id, "/arm"), payload, timeout=SCOPE_TIMEOUT_S)


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def wait_capture(capture_id: str, timeout_s: float = 30.0) -> dict:
    """Wartet auf eine mit arm scharf geschaltete Erfassung, hoechstens timeout_s (bis 50 s je Aufruf).
    Getriggert: Ergebnis wie acquire (state 'done', Kennwerte, Warnungen, Huellkurve, csv_path). Noch kein
    Trigger: state 'armed' mit 'expires_in_s' -- sie bleibt scharf, erneut aufrufen oder mit release_scope
    abbrechen. state 'triggered': getriggert, die Daten werden noch gelesen -- erneut aufrufen. Lief die Frist von arm ab oder wurde abgebrochen, kommt der Fehler (trigger_timeout, cancelled)."""
    wait = max(0.0, min(float(timeout_s), WAIT_MAX_S))
    return _checked("POST", "/api/v1/captures/" + urllib.parse.quote(capture_id, safe="") + "/wait",
                    {"timeout_s": wait}, timeout=wait + 15.0)


@server.tool(annotations=READ_ONLY)
def get_capture(capture_id: str, channel: str | None = None, t_start_s: float | None = None,
                t_stop_s: float | None = None, max_points: int = 500, mode: str = "minmax") -> dict:
    """Ausschnitt einer Erfassung (Zeit t in s, t=0 ist der Trigger). Passt das Fenster in
    max_points (hoechstens 2000), kommen Rohwerte ('raw'); sonst verdichtet: mode 'minmax' (Min/Max je
    Abschnitt, Spitzen bleiben erhalten) oder 'mean'. Fuer vollstaendige Rohdaten die CSV-Datei
    (csv_path) direkt lesen. Eine mit arm scharf geschaltete Erfassung liefert vor dem Trigger nur ihren
    Zustand (state 'armed', ohne Daten)."""
    query = {"max_points": max_points, "mode": mode}
    if channel:
        query["channel"] = channel
    if t_start_s is not None:
        query["t_start_s"] = t_start_s
    if t_stop_s is not None:
        query["t_stop_s"] = t_stop_s
    return _checked("GET", "/api/v1/captures/" + urllib.parse.quote(capture_id, safe="") + "?"
                    + urllib.parse.urlencode(query))


@server.tool(annotations=READ_ONLY)
def measure(capture_id: str, measurements: list[str] | None = None, channel: str | None = None,
            t_start_s: float | None = None, t_stop_s: float | None = None) -> dict:
    """Kennwerte einer gespeicherten Erfassung neu berechnen, optional nur fuer einen Kanal und ein
    Zeitfenster -- ohne neue Messung. Namen wie bei acquire."""
    payload: dict = {}
    if measurements:
        payload["measurements"] = measurements
    if channel:
        payload["channel"] = channel
    if t_start_s is not None:
        payload["t_start_s"] = t_start_s
    if t_stop_s is not None:
        payload["t_stop_s"] = t_stop_s
    return _checked("POST", "/api/v1/captures/" + urllib.parse.quote(capture_id, safe="") + "/measure", payload)


@server.tool(annotations=READ_ONLY)
def plot_capture(capture_id: str, channels: list[str] | None = None, t_start_s: float | None = None,
                 t_stop_s: float | None = None, width: int = 1000, height: int = 560) -> list[Image | TextContent]:
    """Eine gespeicherte Erfassung als Bild (PNG) ansehen -- wie ein Oszilloskop-Schirm: Kopfzeile mit
    Trigger und Abtastintervall, je Kanal eine Legende mit Bereich, min/max, Vss, Effektivwert und
    Frequenz, t = 0 am Trigger (senkrechte Strichlinie), Triggerpegel als waagerechte Strichlinie.
    Die Spannungsachse ist gemeinsam fuer alle Kanaele und auf die Daten skaliert. Je Pixelspalte
    werden Min und Max gezeichnet, kurze Spitzen bleiben sichtbar. Mit t_start_s/t_stop_s auf einen
    Ausschnitt zoomen (z.B. eine Flanke), mit channels auf einzelne Kanaele beschraenken.
    width 400..2000, height 250..1200 Pixel. Liest nur -- misst nicht neu."""
    query: dict = {"width": width, "height": height}
    if channels:
        query["channels"] = ",".join(channels)
    if t_start_s is not None:
        query["t_start_s"] = t_start_s
    if t_stop_s is not None:
        query["t_stop_s"] = t_stop_s
    png = _fetch_png("/api/v1/captures/" + urllib.parse.quote(capture_id, safe="") + "/plot?"
                     + urllib.parse.urlencode(query))
    window = ""
    if t_start_s is not None or t_stop_s is not None:
        window = f", Ausschnitt {t_start_s if t_start_s is not None else 'Anfang'} .. " \
                 f"{t_stop_s if t_stop_s is not None else 'Ende'} s"
    return [Image(data=png, format="png"),
            TextContent(type="text", text=f"Erfassung {capture_id}{window} ({len(png)} Byte PNG).")]


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def release_scope(scope_id: str) -> dict:
    """Verbindung zum Oszilloskop sofort trennen (sonst nach 60 s ohne Erfassung automatisch), damit
    z.B. die PicoScope-7-App es wieder oeffnen kann. Bricht eine scharfe Erfassung (arm) ab ('cancelled').
    Gespeicherte Erfassungen bleiben erhalten."""
    return _checked("POST", _scope_path(scope_id, "/release"), {})


if __name__ == "__main__":
    server.run("stdio")
