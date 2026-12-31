"""Prueft das Multimeter Rigol DM858E/DM858 (1.0.14): Treiber, Simulator und Einbindung in LabControl.

- driver   -- Treiber gegen den Simulator (SCPI-Ebene): Kennung, Funktionen, Bereiche, Ueberlauf, Einheiten,
              abgelehnte Werte, Umschalten am Geraet waehrend der Messung, Adressen
- visa     -- echter pyvisa-Transport gegen einen SCPI-Server auf 127.0.0.1 (Rohsocket)
- worker   -- DeviceWorker: verbinden, messen, Aktionen, Verbindungsabbruch, neu verbinden, Adressliste, Abschalten
- format   -- Testablauf-Datei Format 8 nur mit Multimeter-Schritten
- app      -- ZWEI Hauptfenster (Simulation): Kachel, Uebersicht, Ablauf mit Pruefung, REST, Verbund

Offscreen, ohne Hardware:  python tools/check_rigol_dm858.py [Abschnitt ...]

Am echten Geraet:  python tools/check_rigol_dm858.py --hardware --address 192.168.1.60 [--functions]
Liest die Kennung und misst 10-mal mit der eingestellten Funktion. Mit --functions wird zusaetzlich jede
Messfunktion einmal eingestellt und danach die vorige wiederhergestellt -- vorher die Messleitungen abziehen
(Strom- und Widerstandsmessung an einer Spannung schaden Geraet oder Schaltung).
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "device-driver"), str(ROOT / "lab_gui"), str(ROOT / "tools")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
DATA = Path(tempfile.mkdtemp(prefix="lc-dmm-check-"))
os.environ["LABCONTROL_DATA_DIR"] = str(DATA)
os.environ.pop("LABCONTROL_NETWORK_DIR", None)
(DATA / "settings.json").write_text(json.dumps({"simulation_mode": True}), encoding="utf-8")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from rigol_dm858e import driver as d  # noqa: E402
from rigol_dm858e.mock import SimulatedInstrument  # noqa: E402

FAILURES: list[str] = []
TOKEN = "token-B"
HOST_B = "pi-sim"


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'OK  ' if ok else 'FEHL'} {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def near(value, target, rel=0.001) -> bool:
    return value is not None and abs(value - target) <= abs(target) * rel


def rejected(func) -> str:
    """Meldung eines abgelehnten Werts; "" wenn nichts abgelehnt wurde."""
    try:
        func()
    except d.DM858ValueError as exc:
        return str(exc)
    return ""


def fails(func) -> bool:
    try:
        func()
    except d.DM858ValueError:
        return False
    except d.DM858Error:
        return True
    return False


# -- driver ----------------------------------------------------------------------------------------------

def section_driver(_app) -> None:
    print("driver -- Treiber gegen den Simulator")
    sim = SimulatedInstrument()
    dmm = d.DM858(sim)
    dmm.idn()
    dmm.prepare()
    check("Kennung", dmm.model == "DM858E" and dmm.identify().startswith("RIGOL TECHNOLOGIES,DM858E,"))
    check("Verbinden aendert Funktion und Bereich nicht", not any(c.startswith("FUNC ") or "RANG" in c for c in sim.log))
    foreign = SimulatedInstrument()
    foreign.idn = "KEYSIGHT,34461A,1,2"
    check("fremdes Geraet abgelehnt, bekam nur *IDN?", fails(d.DM858(foreign).idn) and foreign.log == ["*IDN?"])

    expected = {"DCV": 5.0, "ACV": 1.0, "DCI": 0.1, "ACI": 0.05, "RES": 1000.0, "FRES": 1000.0, "CAP": 100.0,
                "FREQ": 1000.0, "PER": 1.0, "CONT": 0.5, "DIOD": 0.6, "TEMP": 23.0}
    bad = []
    for action, code in d.FUNCTION_ACTIONS.items():
        d.run_action(dmm, action)
        state = dmm.state()
        if state["function"] != code or not near(state["value"], expected[code]):
            bad.append((code, state))
    check("jede Messfunktion: einstellen, zuruecklesen, Wert in LabControl-Einheit (nF, ms)", not bad, str(bad))

    for unit, name in (("F", "Fahrenheit"), ("K", "Kelvin")):
        sim.temperature_unit = unit
        d.run_action(dmm, "DMM_TEMP")
        check(f"Temperatur aus {name} in °C", near(dmm.read().value, 23.0), str(dmm.read()))

    d.run_action(dmm, "DMM_DCV")
    d.run_action(dmm, "DMM_RANGE", 1)
    state = dmm.state()
    check("Stufe 1 = 100 mV, Automatik aus", state["range"] == 0.1 and state["range_auto"] is False, str(state))
    check("5 V im 100-mV-Bereich: Ueberlauf ohne Wert", state["overload"] and state["value"] is None, str(state))
    check("Lesen bei Ueberlauf scheitert", "Überlauf" in rejected(lambda: d.run_action(dmm, "DMM_READ_V")))
    d.run_action(dmm, "DMM_RANGE_AUTO")
    check("Automatik wieder an", dmm.state()["range_auto"] is True and near(dmm.read().value, 5.0))
    check("Lesen liefert den Wert", near(d.run_action(dmm, "DMM_READ_V"), 5.0))
    message = rejected(lambda: d.run_action(dmm, "DMM_READ_OHM"))
    check("andere Messgroesse lesen scheitert mit Meldung", "Gleichspannung" in message and "Widerstand" in message, message)
    check("Stufe 6 bei Gleichspannung abgelehnt", "1 bis 5" in rejected(lambda: d.run_action(dmm, "DMM_RANGE", 6)))
    for action, speed in d.SPEED_ACTIONS.items():
        d.run_action(dmm, action)
        check(f"Geschwindigkeit {speed}", dmm.state()["speed"] == speed)
    d.run_action(dmm, "DMM_TEMP")
    check("Temperatur: kein Bereich, keine Geschwindigkeit",
          rejected(lambda: d.run_action(dmm, "DMM_RANGE_AUTO")) and rejected(lambda: d.run_action(dmm, "DMM_SPEED_FAST")))
    check("vom Geraet abgelehnter Befehl -> Wertfehler, Verbindung lebt",
          "-224" in rejected(lambda: dmm._set("VOLT:DC:RANG 7")) and near(dmm.read().value, 23.0))

    d.run_action(dmm, "DMM_DCV")
    presses = ["RES"]
    sim.on_read = lambda: sim.press_function(presses.pop()) if presses else None
    reading = dmm.read()
    check("Umschalten waehrend der Messung: Wert gehoert zur neuen Funktion",
          reading.function == "RES" and near(reading.value, 1000.0), str(reading))
    sim.on_read = None
    sim.fail = True
    check("Verbindung weg -> DM858Error", fails(dmm.read))

    check("Bereiche DM858E: 3 A, 1 mF; DM858: 10 A, 10 mF",
          (d.ranges_for("DCI", "DM858E")[-1], d.ranges_for("CAP", "DM858E")[-1]) == (3.0, 1e-3)
          and (d.ranges_for("DCI", "DM858")[-1], d.ranges_for("CAP", "DM858")[-1]) == (10.0, 10e-3))
    check("MAX_RANGE_INDEX = laengste Bereichsliste",
          d.MAX_RANGE_INDEX == max(len(d.ranges_for(c, m)) for c in d.FUNCTIONS for m in ("DM858", "DM858E")))
    check("Adressen", d.normalize_resource(" 192.168.1.60 ") == "TCPIP0::192.168.1.60::inst0::INSTR"
          and d.device_id_for("TCPIP0::192.168.1.60::inst0::INSTR") == "dmm:192.168.1.60"
          and d.device_id_for("USB0::0x1AB1::0x0C94::DM8E1::INSTR") == "dmm:DM8E1"
          and d.is_valid_address("dmm.local") and not d.is_valid_address("a b"))
    shown = [d.format_value("current", 0.0123456), d.format_value("capacitance", 100.0), d.format_value("period", 1.0),
             d.format_value("voltage", 0.99999999), d.format_value("voltage", -0.005), d.format_range("RES", 1e8)]
    check("Anzeige mit Vorsatz", shown == ["12.3456 mA", "100 nF", "1 ms", "1 V", "-5 mV", "100 MΩ"], str(shown))


# -- visa ------------------------------------------------------------------------------------------------

def section_visa(_app) -> None:
    print("visa -- echter pyvisa-Transport gegen einen lokalen SCPI-Server")
    sim = SimulatedInstrument()
    server = socket.create_server(("127.0.0.1", 0))

    def serve() -> None:
        conn, _addr = server.accept()
        with conn, conn.makefile("rwb") as stream:
            for line in stream:
                command = line.decode("ascii").strip()
                sim.write(command)
                if command.endswith("?"):
                    stream.write((sim.read_line() + "\n").encode("ascii"))
                    stream.flush()

    threading.Thread(target=serve, daemon=True).start()
    port = server.getsockname()[1]
    dmm = d.DM858.connect(f"TCPIP0::127.0.0.1::{port}::SOCKET")
    d.run_action(dmm, "DMM_RES")
    state = dmm.state()
    check("Kennung, Umschalten, Messen", state["function"] == "RES" and near(state["value"], 1000.0), str(state))
    dmm.close()
    check("nach dem Schliessen: DM858Error statt fremder Fehler", fails(dmm.read))
    server.close()
    check("niemand an der Adresse -> DM858Error",
          fails(lambda: d.DM858.connect(f"TCPIP0::127.0.0.1::{port}::SOCKET", 1.0)))


# -- worker ----------------------------------------------------------------------------------------------

def spin(app, seconds: float, until=None) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.005)
    return bool(until()) if until is not None else False


def section_worker(app) -> None:
    print("worker -- DeviceWorker mit simuliertem Multimeter")
    import device_worker as dw
    import dmm_pool

    dmm_pool.CONNECT_INTERVAL_MS = 300
    worker = dw.DeviceWorker(simulation_mode=False)
    states: list[dict] = []
    events: list[tuple] = []
    results: list[tuple] = []
    identities: list[tuple] = []
    worker.dmm_state.connect(lambda _id, s: states.append(s))
    worker.dmm_connected.connect(lambda i, on: events.append((i, on)))
    worker.action_completed.connect(lambda *r: results.append(r))
    worker.device_identity.connect(lambda *r: identities.append(r))

    def act(action: str, value: float = 0.0) -> tuple:
        results.clear()
        worker.execute_action(d.SIM_DEVICE_ID, "dmm", action, value, 0)
        spin(app, 5.0, lambda: bool(results))
        return results[0] if results else (None, "keine Antwort", None)

    check("nicht verbunden: Aktion scheitert sofort", act("DMM_DCV")[:2] == (False, dmm_pool.NOT_CONNECTED))
    pool = worker._dmms
    pool.set_simulated(True)
    pool.start()
    check("verbindet und misst", spin(app, 5.0, lambda: len(states) >= 2) and events == [(d.SIM_DEVICE_ID, True)]
          and near(states[-1]["value"], 5.0), str(events))
    check("Kennung fuer die Messmittel", identities and identities[0][:2] == (d.SIM_DEVICE_ID, "dmm")
          and "DM858E" in identities[0][2], str(identities))
    result = act("DMM_READ_V")
    check("Lese-Aktion liefert den Wert", result[0] is True and near(result[2], 5.0), str(result))
    check("Lesen gilt nicht als Schaltung", worker.switch_log.last("dmm", d.SIM_DEVICE_ID, "DMM_READ_V") is None)
    check("Funktion umschalten", act("DMM_RES")[0] is True
          and spin(app, 3.0, lambda: states[-1]["function"] == "RES")
          and worker.switch_log.last("dmm", d.SIM_DEVICE_ID, "DMM_RES") is not None)
    result = act("DMM_READ_V")
    check("falsche Messgroesse: Fehler, Verbindung bleibt", result[0] is False and "Widerstand" in result[1]
          and pool.is_connected(d.SIM_DEVICE_ID), str(result))
    check("Abschalten: Multimeter gilt als aus (kein Ausgang)",
          worker._devices_off([d.SIM_DEVICE_ID, "dmm:weg"]) == ([d.SIM_DEVICE_ID], [], ["dmm:weg"]))

    entry = pool._entries[d.SIM_DEVICE_ID]
    first = entry.session
    first.device._t.fail = True
    result = act("DMM_DCV")
    check("Verbindungsabbruch: Aktion scheitert, Geraet getrennt", result[0] is False
          and spin(app, 2.0, lambda: (d.SIM_DEVICE_ID, False) in events), str(result))
    check("verbindet sich wieder", spin(app, 5.0, lambda: events[-1] == (d.SIM_DEVICE_ID, True))
          and entry.session is not first)

    # Haengende Messung: der Worker-Thread bleibt frei, wartende Aktionen kommen danach dran
    release = threading.Event()
    entry.session.device._t.on_read = lambda: release.wait(5.0)
    spin(app, 0.5)
    results.clear()
    t0 = time.monotonic()
    worker.execute_action(d.SIM_DEVICE_ID, "dmm", "DMM_ACV", 0.0, 0)
    blocked = time.monotonic() - t0
    check("lange Messung haelt den Worker nicht auf", blocked < 0.1 and not results, f"{blocked:.3f} s")
    entry.session.device._t.on_read = None
    release.set()
    check("Aktion danach ausgefuehrt", spin(app, 3.0, lambda: bool(results)) and results[0][0] is True, str(results))

    worker.set_multimeters(["127.0.0.1", "", "SIM"])
    check("Adressliste: eigene Kennung, Simulation bleibt", set(pool._entries) == {"dmm:127.0.0.1", d.SIM_DEVICE_ID},
          str(set(pool._entries)))
    count = len(states)
    check("unerreichbares Geraet haelt das andere nicht auf", spin(app, 1.5, lambda: len(states) >= count + 3))
    worker.set_multimeters([])
    pool.set_simulated(False)
    check("entfernt: getrennt gemeldet", events[-1] == (d.SIM_DEVICE_ID, False) and not pool._entries, str(events))
    worker.stop_timers()


# -- format ----------------------------------------------------------------------------------------------

def section_format(_app) -> None:
    print("format -- Testablauf-Datei")
    import testcase_model as tm

    psu = tm.TestStep(device_kind="psu", device_id="psu:SIM", action="PSU_VOLT", value=5.0)
    dmm = tm.TestStep(device_kind="dmm", device_id=d.SIM_DEVICE_ID, action="DMM_READ_V", check_enabled=True,
                      check_field="dmm_voltage", check_min=-1e-6, check_max=0.000002)
    path = DATA / "dmm.json"
    tm.save_steps([psu], path)
    check("ohne Multimeter: Format unveraendert", json.loads(path.read_text(encoding="utf-8"))["version"] < 8)
    tm.save_steps([psu, dmm], path)
    check("mit Multimeter: Format 8", json.loads(path.read_text(encoding="utf-8"))["version"] == 8)
    loaded, _meta = tm.load_testcase(path)
    check("Laden verlustfrei", loaded[1].check_max == 0.000002 and loaded[1].action == "DMM_READ_V")
    tm.save_block([dmm], "Baustein", path)
    check("Baustein verlustfrei", tm.load_block(path)[1][0].check_field == "dmm_voltage")
    check("Einheit der Pruefung", tm.check_summary(dmm).endswith("V"), tm.check_summary(dmm))
    check("jede Lese-Aktion hat Pruefgroesse, Namen und Einheit",
          all(tm.DMM_READ_CHECK_FIELD[c] in tm.DMM_CHECK_FIELD_LABELS and tm.DMM_READ_CHECK_FIELD[c] in tm.CHECK_FIELD_SYMBOLS
              for c in tm.DMM_READ_ACTIONS))


# -- app -------------------------------------------------------------------------------------------------

def make_window(settings_data: dict):
    from main_window import MainWindow
    from settings import Settings
    settings = Settings()
    settings._data = {"simulation_mode": True, **settings_data}
    window = MainWindow(settings)
    window.resize(1280, 800)
    window.show()
    return window


def ask(app, port: int, path: str, body=None):
    box: dict = {}

    def http() -> None:
        request = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1{path}",
                                         data=json.dumps(body).encode() if body else None,
                                         headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                box["r"] = response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            box["r"] = exc.code, json.loads(exc.read() or b"{}")

    threading.Thread(target=http, daemon=True).start()
    spin(app, 20.0, lambda: "r" in box)
    return box.get("r", (0, {}))


def choose(combo, text: str) -> None:
    """Auswahl wie mit der Maus (activated kommt nur bei Bedienung)."""
    index = combo.findText(text)
    combo.setCurrentIndex(index)
    combo.activated.emit(index)


def section_app(app) -> None:
    print("app -- zwei Hauptfenster")
    import verbund_ids
    from testcase_model import TestStep, save_steps

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    sim_id = d.SIM_DEVICE_ID
    window_b = make_window({"share_enabled": True, "share_bind": "127.0.0.1", "share_port": port, "share_token": TOKEN,
                            "share_devices": {sim_id: {"read": True, "control": True}}})
    server_b = window_b._share_server
    server_b._app_info = {**server_b._app_info, "host": HOST_B}
    if server_b._server is not None:
        server_b._server.share_app_info = server_b._app_info
    window_b._live_state.set_remote_control(True, 3600.0)
    window_a = make_window({"partner_enabled": True, "partner_address": f"127.0.0.1:{port}", "partner_token": TOKEN,
                            "partner_name": "Pi"})
    remote_id = verbund_ids.qualify(HOST_B, sim_id)
    tile = lambda w, i: w.control_tab.section(i)  # noqa: E731
    check("Multimeter in beiden Fenstern, Partnerkachel da", spin(app, 20.0, lambda: all(
        tile(w, sim_id) is not None and tile(w, sim_id)._state for w in (window_a, window_b))
        and tile(window_a, remote_id) is not None and tile(window_a, remote_id)._state))

    own = tile(window_b, sim_id)
    panel = window_b.dashboard._panels[sim_id]
    check("Kachel zeigt den Messwert", own._value.text().endswith("V") and own._function_combo.currentText() == "Gleichspannung"
          and own._range_combo.currentText() == "Automatisch" and own._speed_combo.currentText() == "Langsam",
          own._value.text())
    check("Uebersicht zeigt Wert, Funktion, Bereich", panel._value_labels["dm_function"].text() == "Gleichspannung"
          and panel._value_labels["dm_range"].text() == "10 V (Auto)", panel._value_labels["dm_range"].text())
    choose(own._range_combo, "100 mV")
    check("Kachel: fester Bereich -> OL", spin(app, 4.0, lambda: own._value.text() == "OL"), own._value.text())
    choose(own._function_combo, "Widerstand (2-Draht)")
    check("Kachel: Funktion umgestellt", spin(app, 4.0, lambda: own._state["function"] == "RES")
          and spin(app, 4.0, lambda: own._range_combo.count() == 8), str(own._state))
    own.set_state({**own._state, "function": "TEMP", "quantity": "temperature", "value": 23.0, "range": None,
                   "range_auto": None, "speed": None})
    check("Temperatur: Bereich und Geschwindigkeit gesperrt",
          not own._range_combo.isEnabled() and not own._speed_combo.isEnabled())
    window_b.show()

    status, body = ask(app, port, f"/tiles/{sim_id}/actions", {"action": "DMM_READ_OHM"})
    check("REST: Lesen liefert 'reading'", status == 200 and near(body.get("reading"), 1000.0), f"{status} {body}")
    status, body = ask(app, port, f"/tiles/{sim_id}/actions", {"action": "DMM_READ_V"})
    check("REST: falsche Messgroesse -> Fehler mit Grund", status == 502 and "Widerstand" in body.get("message", ""),
          f"{status} {body}")
    status, body = ask(app, port, f"/tiles/{sim_id}")
    fields = {f["key"]: f.get("value", f.get("text")) for f in body.get("fields", [])}
    check("REST: nur die aktuelle Messgroesse hat einen Wert", near(fields.get("resistance"), 1000.0)
          and fields.get("voltage") is None and fields.get("function") == "RES", str(fields))

    window_b._live_state.set_partner_ip("127.0.0.1")
    partner = tile(window_a, remote_id)
    check("Partnerkachel folgt", spin(app, 6.0, lambda: partner._state.get("function") == "RES"
                                      and near(partner._state.get("value"), 1000.0) and partner.isEnabled()),
          str(partner._state))
    choose(partner._function_combo, "Kapazität")
    check("Bedienung an der Partnerkachel wirkt am Besitzer",
          spin(app, 6.0, lambda: own._state.get("function") == "CAP"), str(own._state))

    here = dict(device_kind="dmm", device_id=sim_id)
    there = dict(device_kind="dmm", device_id=remote_id)
    limits = dict(check_enabled=True, check_field="dmm_voltage", check_min=4.99, check_max=5.01)
    steps = [TestStep(**here, action="DMM_DCV"), TestStep(**here, action="DMM_READ_V", **limits),
             TestStep(**there, action="DMM_DCV"), TestStep(**there, action="DMM_RANGE", value=3.0),
             TestStep(**there, action="DMM_READ_V", **limits)]
    path = DATA / "testcases" / "multimeter.json"
    path.parent.mkdir(exist_ok=True)
    save_steps(steps, path)
    finished, failed = [], []
    runner = window_a._test_runner
    runner.run_finished.connect(lambda: finished.append(1))
    runner.step_failed.connect(lambda _i, m: failed.append(m))
    check("Ablauf laden", window_a.testcase_tab._load_path(path))
    window_a._on_run_requested()
    spin(app, 30.0, lambda: bool(finished or failed))
    check("Ablauf mit eigenem und Partner-Multimeter bestanden", bool(finished) and not failed,
          str(failed) or window_a.testcase_tab._status_label.text())
    record = window_a._run_recorder.record()
    samples = {(s.device_id, s.field) for s in record.samples if s.device_id.endswith(sim_id)} if record else set()
    check("Laufbericht enthaelt die Messwerte", (sim_id, "voltage") in samples, str(samples))
    check("Partner: Bereich per Ablauf fest auf 10 V", spin(app, 3.0, lambda: own._state.get("range") == 10.0
                                                            and own._state.get("range_auto") is False), str(own._state))

    settings_tab = window_a.settings_tab
    settings_tab._dmm_edit.setText("192.0.2.1, a b")
    settings_tab._on_dmm_edited()
    check("Einstellungen: gueltige Adresse uebernommen, ungueltige im Tooltip",
          window_a._settings.multimeters == ["192.0.2.1"] and "a b" in settings_tab._dmm_edit.toolTip()
          and spin(app, 3.0, lambda: "dmm:192.0.2.1" in window_a._worker._dmms._entries))
    settings_tab._dmm_edit.setText("")
    settings_tab._on_dmm_edited()
    check("Bei Verbindungsverlust nichts abzuschalten", not window_a._settings.off_on_loss(sim_id)
          and window_a._settings.off_on_loss("psu:SIM"))
    for window in (window_a, window_b):
        window.close()
    app.processEvents()


# -- hardware ----------------------------------------------------------------------------------------------

def hardware(address: str, functions: bool) -> None:
    resource = d.normalize_resource(address)
    print(f"hardware -- {resource}")
    with d.DM858.connect(resource) as dmm:
        print(f"  Kennung: {dmm.identify()}")
        for _ in range(10):
            t0 = time.monotonic()
            state = dmm.state()
            shown = "OL" if state["overload"] else d.format_value(state["quantity"], state["value"])
            print(f"  {state['function']}: {shown}  Bereich {state['range']} auto={state['range_auto']} "
                  f"{state['speed']}  {time.monotonic() - t0:.2f} s")
        if functions:
            before = dmm.get_function()
            try:
                for code in d.FUNCTIONS:
                    dmm.set_function(code)
                    t0 = time.monotonic()
                    reading = dmm.read()
                    check(f"{code}: zurueckgelesen, {time.monotonic() - t0:.2f} s", reading.function == code, str(reading))
            finally:
                dmm.set_function(before)
        check("Fehlerliste des Geraets leer", dmm.pop_error()[0] == 0)


SECTIONS = {"driver": section_driver, "visa": section_visa, "worker": section_worker, "format": section_format,
            "app": section_app}


def main() -> int:
    parser = argparse.ArgumentParser(description="Multimeter Rigol DM858E pruefen")
    parser.add_argument("sections", nargs="*", choices=[*SECTIONS, []])
    parser.add_argument("--hardware", action="store_true")
    parser.add_argument("--address")
    parser.add_argument("--functions", action="store_true")
    args = parser.parse_args()
    if args.hardware:
        if not args.address:
            parser.error("--hardware braucht --address")
        hardware(args.address, args.functions)
    else:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        import no_hardware
        no_hardware.block()
        for name in args.sections or SECTIONS:
            SECTIONS[name](app)
    print()
    if FAILURES:
        print(f"{len(FAILURES)} PRUEFUNG(EN) FEHLGESCHLAGEN: {FAILURES}")
        return 1
    print("Alles ok.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
