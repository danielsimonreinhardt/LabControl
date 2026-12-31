"""Prueft Lese-Aktionen ueber Netz und Verbund (1.0.8, IO-131):

rest     -- BS_CELL_READ/BS_STACK_READ an einem echten ShareServer: Istwert kommt als "reading" zurueck,
            Schaltaktionen tragen kein "reading", Aktionsliste nennt die Lese-Aktionen mit reads=true,
            Kanal wird geprueft
link     -- PartnerLink gegen denselben Server: take_reading() liefert den Wert genau einmal
passthru -- PartnerPassthrough (MCP an einem Partnergeraet): Wert geht an die RemoteBridge; fehlt er bei einer
            Lese-Aktion, wird daraus ein Fehler statt 0 V

Offscreen, keine Hardware.  Aufruf:  python tools/check_verbund_read.py
"""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "device-driver"), str(ROOT / "lab_gui"), str(ROOT / "tools")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
DATA = Path(tempfile.mkdtemp(prefix="lc-verbund-read-"))
os.environ["LABCONTROL_DATA_DIR"] = str(DATA)
os.environ.pop("LABCONTROL_NETWORK_DIR", None)
(DATA / "settings.json").write_text(json.dumps({"simulation_mode": True}), encoding="utf-8")

import no_hardware  # noqa: E402

no_hardware.block()

from PySide6.QtWidgets import QApplication  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FAILURES: list[str] = []
TOKEN = "verbund-read-token"
CELL_VOLTS = {n: 0.5 + n / 100 for n in range(1, 15)}   # Zelle n -> eindeutiger Wert


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'OK  ' if ok else 'FEHL'} {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class StubExecutor:
    """Steht fuer den Worker des Besitzers: Lese-Aktionen liefern einen Wert wie DeviceWorker._dispatch_action."""

    def __init__(self) -> None:
        self.actions: list[tuple] = []

    def submit_action(self, device_id, kind, action, value, channel, client, local=False, verbund=False,
                      program=False):
        import share_api
        self.actions.append((device_id, action, value, channel))
        if action == "BS_CELL_READ":
            return share_api.RemoteResult("ok", value=CELL_VOLTS[channel])
        if action == "BS_STACK_READ":
            return share_api.RemoteResult("ok", value=sum(CELL_VOLTS.values()))
        return share_api.RemoteResult("ok")

    def submit_all_off(self, client):
        import share_api
        return share_api.RemoteResult("ok")

    def submit_meta(self, device_id, meta, client):
        import share_api
        return share_api.RemoteResult("ok")


def start_owner(app):
    from PySide6.QtCore import QTimer
    from live_state import LiveState
    from share_server import ShareServer
    state = LiveState()
    bs = {"status_name": "Standby", "output_on": False, "remote": False, "stack_voltage": 0.0,
          "voltage_limit": 4.3, "fail_reason_name": "", "controller_on": False, "supply_current": 0.0,
          "fw_version": "0.5.8", "foreign_sender": False,
          "cells": [{"index": n, "voltage": 0.0, "setpoint": 0.0, "enabled": False, "status_name": "OL"}
                    for n in range(1, 15)]}
    state.on_device_known("battsim", "battsim:B1", "Batterie-Simulator")
    state.set_online("battsim:B1", True)
    state.on_battsim_state("battsim:B1", bs)
    refresh = QTimer(app)
    refresh.setInterval(300)
    refresh.timeout.connect(lambda: state.on_battsim_state("battsim:B1", bs))
    refresh.start()
    port = free_port()
    cfg = {"enabled": True, "bind": "127.0.0.1", "port": port, "token": TOKEN,
           "read_requires_token": True, "access_log": False, "local_bypass": False,
           "devices": {"battsim:B1": {"read": True, "control": True}}}
    state.set_share_config(cfg)
    state.set_remote_control(True, 600.0)
    executor = StubExecutor()
    server = ShareServer(state, executor)
    server.apply(cfg)
    app.processEvents()
    return state, server, executor, port, refresh


def spin(app, seconds: float, until=None) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.02)
    return until() if until is not None else True


def section_rest(executor, port) -> None:
    print("rest -- Lese-Aktionen am ShareServer")
    import remote_actions
    from partner_client import PartnerClient, PartnerError
    client = PartnerClient(f"http://127.0.0.1:{port}", TOKEN, "PC-A")
    snap = client.snapshot()
    tile = next((t for t in snap.tiles if t["id"] == "battsim:B1"), {})
    actions = {a["action"]: a for a in tile.get("actions", [])}
    check("Aktionsliste nennt BS_CELL_READ mit reads und 14 Kanaelen",
          actions.get("BS_CELL_READ", {}).get("reads") is True and actions["BS_CELL_READ"].get("channels") == 14,
          str(actions.get("BS_CELL_READ")))
    check("Schaltaktionen ohne reads", "reads" not in actions.get("BS_ALL_ON", {"reads": 1}))

    for cell in (1, 7, 14):
        reply = client.action("battsim:B1", "BS_CELL_READ", None, cell)
        check(f"Zelle {cell}: Istwert in 'reading'", reply.get("ok") is True
              and abs(reply.get("reading", -1) - CELL_VOLTS[cell]) < 1e-9, str(reply))
    check("Besitzer bekam Kanal und keinen Wert", executor.actions[-1] == ("battsim:B1", "BS_CELL_READ", 0.0, 14),
          str(executor.actions[-1]))
    reply = client.action("battsim:B1", "BS_STACK_READ")
    check("Stapelspannung in 'reading'", abs(reply.get("reading", -1) - sum(CELL_VOLTS.values())) < 1e-9,
          str(reply))
    reply = client.action("battsim:B1", "BS_ALL_OFF")
    check("Schaltaktion ohne 'reading'", reply.get("ok") is True and "reading" not in reply, str(reply))
    for channel, code in ((None, "channel_required"), (15, "channel_out_of_range")):
        try:
            client.action("battsim:B1", "BS_CELL_READ", None, channel)
            got = ""
        except PartnerError as exc:
            got = exc.code
        check(f"Kanal {channel} -> {code}", got == code, got)
    check("Netz-Lese-Aktionen (ohne Multimeter) sind genau Zell- und Stapelspannung",
          {c for k, a in remote_actions.REMOTE_ACTIONS.items() if k != "dmm" for c, d in a.items() if d.reads}
          == {"BS_CELL_READ", "BS_STACK_READ"})


def section_link(app, port) -> None:
    print("link -- PartnerLink holt den Istwert ab")
    from partner_link import PartnerLink
    link = PartnerLink("PC-A")
    done: dict[int, tuple] = {}
    link.action_finished.connect(lambda rid, dev, act, ok, msg: done.__setitem__(rid, (ok, msg)))
    link.apply({"enabled": True, "address": f"127.0.0.1:{port}", "token": TOKEN})
    try:
        spin(app, 5.0, lambda: link.snapshot() is not None if hasattr(link, "snapshot") else True)
        rid = link.send_action("battsim:B1", "BS_CELL_READ", None, 3, "Test")
        spin(app, 5.0, lambda: rid in done)
        check("Lese-Aktion beendet ok", done.get(rid, (False,))[0] is True, str(done.get(rid)))
        value = link.take_reading(rid)
        check("take_reading liefert den Wert der Zelle 3", value is not None and abs(value - CELL_VOLTS[3]) < 1e-9,
              str(value))
        check("take_reading nur einmal", link.take_reading(rid) is None)
        rid2 = link.send_action("battsim:B1", "BS_ALL_OFF", None, None, "Test")
        spin(app, 5.0, lambda: rid2 in done)
        check("Schaltaktion: kein Wert abholbar", done.get(rid2, (False,))[0] is True and link.take_reading(rid2) is None)
    finally:
        link.stop()


def section_passthrough(app) -> None:
    print("passthru -- MCP an einem Partnergeraet")
    from PySide6.QtCore import QObject, Signal
    from partner_passthrough import PartnerPassthrough

    class FakeLink(QObject):
        action_finished = Signal(int, str, str, bool, str)
        lease_acquired = Signal(bool, str)
        lease_lost = Signal(str)

        def __init__(self):
            super().__init__()
            self.readings: dict[int, float] = {}
            self.next = 100

        def send_action(self, *args, **kwargs):
            self.next += 1
            return self.next

        def take_reading(self, rid):
            return self.readings.pop(rid, None)

        def name(self):
            return "LabPi"

        def acquire_lease(self, *args):
            return True

        def release_lease(self):
            pass

        def lease_active(self):
            return True

    class FakeBridge(QObject):
        partner_action_requested = Signal(int, str, str, str, str, float, int, str)

        def __init__(self):
            super().__init__()
            self.results: dict[int, tuple] = {}

        def complete(self, rid, ok, code, message, value):
            self.results[rid] = (ok, code, message, value)

    link, bridge = FakeLink(), FakeBridge()
    passthru = PartnerPassthrough(link, bridge, lambda: "")
    passthru._devices = {"battsim:B1"}          # Belegung steht schon (kein Umweg ueber acquire)
    passthru._send((1, "battsim:B1", "@labpi/battsim:B1", "battsim", "BS_CELL_READ", 0.0, 5))
    link.readings[link.next] = 0.73
    link.action_finished.emit(link.next, "battsim:B1", "BS_CELL_READ", True, "")
    app.processEvents()
    check("Wert geht an die RemoteBridge", bridge.results.get(1) == (True, "", "", 0.73), str(bridge.results.get(1)))
    passthru._send((2, "battsim:B1", "@labpi/battsim:B1", "battsim", "BS_CELL_READ", 0.0, 5))
    link.action_finished.emit(link.next, "battsim:B1", "BS_CELL_READ", True, "")   # ohne "reading"
    app.processEvents()
    res = bridge.results.get(2, ())
    check("Lese-Aktion ohne Istwert -> Fehler statt 0 V", res[:2] == (False, "partner_error"), str(res))
    passthru._send((3, "battsim:B1", "@labpi/battsim:B1", "battsim", "BS_ALL_OFF", 0.0, 0))
    link.action_finished.emit(link.next, "battsim:B1", "BS_ALL_OFF", True, "")
    app.processEvents()
    check("Schaltaktion ohne Wert bleibt ok", bridge.results.get(3, ())[:1] == (True,), str(bridge.results.get(3)))


def section_window_guard() -> None:
    print("window -- Ablauf am Leitstand: Lese-Schritt ohne Istwert scheitert")
    import inspect
    import main_window
    src = inspect.getsource(main_window.MainWindow._on_partner_action_finished)
    check("_on_partner_action_finished nimmt den Istwert und lehnt fehlenden ab",
          "take_reading" in src and "READ_ACTIONS" in src and "kein Istwert vom Partner" in src)


def main() -> int:
    app = QApplication.instance() or QApplication([])
    _state, server, executor, port, refresh = start_owner(app)
    try:
        section_rest(executor, port)
        section_link(app, port)
        section_passthrough(app)
        section_window_guard()
    finally:
        refresh.stop()
        server.stop()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} PRUEFUNG(EN) FEHLGESCHLAGEN: {FAILURES}")
        return 1
    print("Alles ok.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
