"""Prueft PI-104 a, PI-105 a, PI-106 a (1.0.11): die Generator-Suche oeffnet nur gemerkte CH340-Ports, ein fremder
CH340 (Board-Konsole) bleibt unberuehrt; "Generator suchen …" sucht einen Port einmal; ein entfernter Generator
verliert seinen Port; CH340-Ports werden mit DTR/RTS aus geoeffnet.

worker   -- DeviceWorker mit nachgebildetem JDS66xx/MHS5200A und zwei CH340-Ports (COM21 Generator, COM24 Konsole)
manual   -- search_fg_port: Konsole -> "no_generator", nichts gemerkt; neuer Generator -> gemerkt
migrate  -- fg_ports_from_known und Settings.learn/forget_fg_ports
serial   -- jds66xx.driver.open_quiet: DTR/RTS vor dem Oeffnen aus, bei rtscts nur DTR
window   -- MainWindow/SettingsTab: Knoepfe und Verdrahtung

Keine Hardware (no_hardware.block()).  Aufruf:  python tools/check_fg_ports.py
"""
from __future__ import annotations

import inspect
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "device-driver"), str(ROOT / "lab_gui"), str(ROOT / "tools")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
DATA = Path(tempfile.mkdtemp(prefix="lc-fg-ports-"))
os.environ["LABCONTROL_DATA_DIR"] = str(DATA)
os.environ.pop("LABCONTROL_NETWORK_DIR", None)
(DATA / "settings.json").write_text(json.dumps({"simulation_mode": False}), encoding="utf-8")

import no_hardware  # noqa: E402

no_hardware.block()

from PySide6.QtCore import QCoreApplication  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

app = QCoreApplication.instance() or QCoreApplication([])
import device_worker as dw  # noqa: E402

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'OK  ' if ok else 'FEHL'} {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def spin(seconds: float, until=None) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.005)
    return until() if until is not None else True


PORTS = ["COM21", "COM24"]          # COM21: Generator, COM24: Board-Konsole (fremdes Geraet am CH340)
GENERATOR_PORTS = {"COM21", "COM30"}
OPENED: list[str] = []


def ports_info():
    return [SimpleNamespace(device=p, serial_number=None, location=None, description="USB-SERIAL CH340")
            for p in PORTS]


class FakeJds:
    @classmethod
    def discover_ports(cls):
        return ports_info()

    def __init__(self, port):
        self.port = port
        OPENED.append(port)

    def probe(self):
        return self.port in GENERATOR_PORTS

    def close(self):
        pass


class FakeMhs(FakeJds):
    def __init__(self, port):   # zweiter Handshake am selben Port zaehlt nicht als eigenes Oeffnen
        self.port = port

    def probe(self):
        return False


dw.JDS66xx = FakeJds
dw.mhs_driver.MHS5200A = FakeMhs


def make_worker(fg_ports):
    worker = dw.DeviceWorker(simulation_mode=False, fg_ports=fg_ports)
    worker.connected = []
    worker.learned = []
    worker.searches = []
    worker._fg_connected_now = lambda device_id, gen: worker.connected.append(device_id)
    worker.fg_port_learned.connect(lambda key, d: worker.learned.append((key, d)))
    worker.fg_search_finished.connect(lambda port, ok, detail: worker.searches.append((port, ok, detail)))
    return worker


def settle(worker, seconds=1.0):
    spin(seconds, lambda: not worker._reconnect_pending)
    spin(0.05)


def section_worker() -> None:
    print("worker -- automatische Suche nur an gemerkten Ports")
    OPENED.clear()
    worker = make_worker({})
    worker._reconnect_fgs()
    settle(worker)
    check("ohne gemerkte Ports: kein CH340-Port geoeffnet", OPENED == [], str(OPENED))

    OPENED.clear()
    worker = make_worker({"COM21": "fg:COM21"})
    for _ in range(3):
        worker._reconnect_fgs()
        settle(worker)
    check("gemerkter Port COM21 geoeffnet, Konsole COM24 nie", OPENED == ["COM21"], str(OPENED))
    check("Generator an COM21 verbunden", worker.connected == ["fg:COM21"], str(worker.connected))
    check("bekannter Port: nichts neu gemerkt", worker.learned == [], str(worker.learned))

    OPENED.clear()
    worker = make_worker(None)
    worker._reconnect_fgs()
    settle(worker)
    check("fg_ports=None (nur Pruefskripte): alle CH340-Ports wie bisher", sorted(OPENED) == PORTS, str(OPENED))
    check("... und der gefundene Port wird gemeldet", ("COM21", "fg:COM21") in worker.learned, str(worker.learned))


def section_manual() -> None:
    print("manual -- Generator suchen …")
    OPENED.clear()
    worker = make_worker({})
    worker.search_fg_port("COM24")
    settle(worker)
    check("Konsole: genau einmal geoeffnet", OPENED == ["COM24"], str(OPENED))
    check("Konsole: Ergebnis 'no_generator'", worker.searches == [("COM24", False, "no_generator")],
          str(worker.searches))
    check("Konsole: nicht gemerkt", worker.learned == [] and worker._fg_ports == {}, str(worker.learned))
    OPENED.clear()
    worker._reconnect_fgs()
    settle(worker)
    check("danach oeffnet die automatische Suche COM24 nicht", OPENED == [], str(OPENED))

    PORTS.append("COM30")
    try:
        OPENED.clear()
        worker.searches.clear()
        worker.search_fg_port("COM30")
        settle(worker)
        check("neuer Generator an COM30 verbunden", worker.connected == ["fg:COM30"], str(worker.connected))
        check("COM30 gemerkt", worker.learned == [("COM30", "fg:COM30")] and worker._fg_ports == {"COM30": "fg:COM30"},
              str(worker.learned))
        check("Ergebnis gefunden", worker.searches == [("COM30", True, "fg:COM30")], str(worker.searches))
        worker.searches.clear()
        worker.search_fg_port("COM99")
        check("fehlender Port -> 'missing'", worker.searches == [("COM99", False, "missing")], str(worker.searches))
        worker.set_fg_ports({})
        check("set_fg_ports uebernimmt die Liste (nach Entfernen)", worker._fg_ports == {})
    finally:
        PORTS.remove("COM30")

    sim = make_worker({})
    sim._simulation_mode = True
    sim.search_fg_port("COM21")
    check("Simulation: keine Suche", sim.searches == [("COM21", False, "simulation")], str(sim.searches))


def section_migrate() -> None:
    print("migrate -- Uebernahme und Einstellungen")
    got = dw.fg_ports_from_known(["fg:COM21", "fg:mhs5200a-COM5", "fg:usb-1-1.2:1.0", "fg:192.168.1.50:AWG1",
                                  dw.SIM_FG_ID, "psu:HCS16", "@raspberrypi/fg:COM3"])
    check("bekannte CH340-Generatoren behalten ihren Port",
          got == {"COM21": "fg:COM21", "COM5": "fg:mhs5200a-COM5", "usb-1-1.2:1.0": "fg:usb-1-1.2:1.0"}, str(got))
    from settings import Settings
    settings = Settings()
    check("ohne Eintrag: fg_ports ist None (Uebernahme beim Start)", settings.fg_ports is None)
    seen: list[dict] = []
    settings.fg_ports_changed.connect(seen.append)
    settings.set_fg_ports(got)
    settings.learn_fg_port("COM30", "fg:COM30")
    check("learn_fg_port ergaenzt und meldet", settings.fg_ports.get("COM30") == "fg:COM30" and len(seen) == 2)
    settings.forget_fg_ports("fg:COM21")
    check("forget_fg_ports entfernt den Port des Geraets", "COM21" not in settings.fg_ports, str(settings.fg_ports))
    check("gespeichert", "COM30" in json.loads((DATA / "settings.json").read_text(encoding="utf-8"))["fg_ports"])


def section_serial() -> None:
    print("serial -- DTR/RTS aus vor dem Oeffnen (PI-105 a)")
    from jds66xx import driver as jds
    events: list[tuple] = []

    class RecSerial:
        def __init__(self, **kwargs):
            object.__setattr__(self, "port", None)
            self.kwargs = kwargs
            events.append(("init", kwargs.get("port")))

        def __setattr__(self, name, value):
            if name in ("dtr", "rts", "port") and "kwargs" in self.__dict__:
                events.append((name, value))
            object.__setattr__(self, name, value)

        def open(self):
            events.append(("open", self.port))

    original = jds.serial.Serial
    jds.serial.Serial = RecSerial
    try:
        jds.open_quiet("COM21", baudrate=115200, timeout=1.0)
        check("ohne Port angelegt, DTR und RTS aus, dann Port, dann open",
              events == [("init", None), ("dtr", False), ("rts", False), ("port", "COM21"), ("open", "COM21")],
              str(events))
        events.clear()
        jds.open_quiet("COM5", baudrate=57600, rtscts=True)
        check("rtscts (MHS-5200A): nur DTR aus", ("rts", False) not in events and ("dtr", False) in events
              and events[-1] == ("open", "COM5"), str(events))
    finally:
        jds.serial.Serial = original
    mhs_src = (ROOT / "device-driver" / "mhs5200a" / "driver.py").read_text(encoding="utf-8")
    check("JDS66xx und MHS5200A oeffnen ueber open_quiet",
          "open_quiet(" in inspect.getsource(jds.JDS66xx.__init__) and "self._ser = open_quiet(" in mhs_src)


def section_window() -> None:
    print("window -- Knoepfe und Verdrahtung")
    main_src = (ROOT / "lab_gui" / "main_window.py").read_text(encoding="utf-8")
    tab_src = (ROOT / "lab_gui" / "settings_tab.py").read_text(encoding="utf-8")
    check("Einstellungen: 'Gerät entfernen …' und 'Generator suchen …'",
          'tr("Gerät entfernen …")' in tab_src and 'tr("Generator suchen …")' in tab_src)
    check("_forget_device vergisst den Generator-Port", "self._settings.forget_fg_ports(device_id)" in main_src)
    check("Worker bekommt die gemerkten Ports und meldet neue",
          "fg_ports=fg_ports" in main_src and "fg_port_learned.connect(self._settings.learn_fg_port)" in main_src
          and "fg_ports_changed.connect(self._worker.set_fg_ports)" in main_src)


def main() -> int:
    section_worker()
    section_manual()
    section_migrate()
    section_serial()
    section_window()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} PRUEFUNG(EN) FEHLGESCHLAGEN: {FAILURES}")
        return 1
    print("Alles ok.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
