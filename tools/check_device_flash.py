"""Prueft das Flashen von Geraeten am eigenen CAN-Bus (1.0.9, device_flash.py, PI-100 a, PI-101 a, PI-102 b):

service  -- canflash_service: socketcan-Kanal als Name, --project relativ zum Werkzeug-Ordner, Python von
            LabControl, wenn der Werkzeug-Ordner kein .venv hat
flasher  -- DeviceFlasher mit nachgebildetem Worker und nachgebildetem canflash (Unterprozess):
            Erfolg (Reihenfolge Fernsteuerung aus -> Standby -> Kanal frei -> canflash -> Kanal zurueck ->
            fw_version, Check-Zeile, IO-131-Hinweis), Ausgang an, kein Standby, Testablauf, schon ein Vorgang,
            falsche SHA-256, canflash scheitert
rest     -- ShareServer: Upload -> 202 mit flash_id, GET /flash/<id>, SHA-256 falsch, Geraeteart nicht flashbar,
            nur der Flash-Pfad nimmt grosse Ruempfe an und nur mit Token
gateway  -- FlashGateway: Upload ablegen, Partner-Vorgang weiterreichen ("@rechner/<id>")
dialog   -- FlashDialog: Datei setzen, Flashen, Ergebnis mit Firmware-Version und Hinweis

Offscreen, keine Hardware.  Aufruf:  python tools/check_device_flash.py
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import sys
import tempfile
import textwrap
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "device-driver"), str(ROOT / "lab_gui"), str(ROOT / "tools")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
DATA = Path(tempfile.mkdtemp(prefix="lc-device-flash-"))
os.environ["LABCONTROL_DATA_DIR"] = str(DATA)
os.environ.pop("LABCONTROL_NETWORK_DIR", None)
(DATA / "settings.json").write_text(json.dumps({"simulation_mode": True}), encoding="utf-8")

import no_hardware  # noqa: E402

no_hardware.block()

from PySide6.QtCore import QObject, QTimer, Signal, Slot  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FAILURES: list[str] = []
DEVICE = "battsim:socketcan:can0"
CAN = "can:socketcan:can0"
TOKEN = "flash-check-token"


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'OK  ' if ok else 'FEHL'} {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def spin(app, seconds: float, until=None) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.02)
    return until() if until is not None else True


def make_tools(exit_code: int = 0) -> Path:
    """Werkzeug-Ordner wie das Paket am Pi: tools/canflash/canflash.py (nachgebildet), kein .venv."""
    tools = Path(tempfile.mkdtemp(prefix="lc-tools-"))
    script = tools / "tools" / "canflash" / "canflash.py"
    script.parent.mkdir(parents=True)
    script.write_text(textwrap.dedent(f"""
        import json, sys, time
        open(r"{tools / 'argv.json'}", "w").write(json.dumps(sys.argv[1:]))
        for p in (10, 50, 100):
            print(f"  {{p * 2430:7d}}/243000 bytes ({{p:3d}} %)", flush=True)
            time.sleep(0.05)
        if {exit_code}:
            print("error: negative response 0x35 (invalidKey)", flush=True)
            sys.exit({exit_code})
        print("Check OK (CRC-32 0x4869E51D)", flush=True)
        print("ECU reset", flush=True)
    """), encoding="utf-8")
    (tools / "STAND.txt").write_text("neXtBSW abc1234, kopiert 2026-12-15\n", encoding="utf-8")
    (tools / "projects" / "battsim_master").mkdir(parents=True)
    (tools / "projects" / "battsim_master" / "project.yaml").write_text("name: battsim_master\n", encoding="utf-8")
    return tools


def make_hex(text: str = ":00000001FF\n") -> Path:
    path = Path(tempfile.mkdtemp(prefix="lc-hex-")) / "app.ecu.hex"
    path.write_text(text, encoding="ascii")
    return path


class FakeWorker(QObject):
    """Batterie-Simulator am Bus: antwortet auf BS_REMOTE_OFF, gibt den Kanal frei, meldet danach die neue
    Firmware."""
    remote_action_completed = Signal(int, bool, str, float)
    can_hold_changed = Signal(str, bool)
    battsim_state = Signal(str, object)

    def __init__(self, standby: bool = True) -> None:
        super().__init__()
        self.events: list[tuple] = []
        self.standby = standby
        self.fw = "0.5.7"
        self.state = {"status_name": "Fernsteuerung", "output_on": False, "fw_version": self.fw}
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._report)
        self.timer.start()
        self.online = True

    def _report(self) -> None:
        if self.online:
            self.battsim_state.emit(DEVICE, dict(self.state))

    @Slot(int, str, str, str, float, int, str)
    def execute_remote_action(self, request_id, device_id, kind, action, value, channel, source) -> None:
        self.events.append(("action", device_id, action, source))
        if action == "BS_REMOTE_OFF" and self.standby:
            self.state["status_name"] = "Standby"
        QTimer.singleShot(20, lambda: self.remote_action_completed.emit(request_id, True, "", 0.0))

    @Slot(str, bool)
    def hold_can(self, can_id: str, on: bool) -> None:
        self.events.append(("hold", can_id, on))
        self.online = not on
        if not on:
            self.fw = "0.5.8"
            self.state["fw_version"] = self.fw
        QTimer.singleShot(30, lambda: self.can_hold_changed.emit(can_id, on))


def new_flasher(worker: FakeWorker, tools: Path, blocked: str = ""):
    from device_flash import DeviceFlasher
    flasher = DeviceFlasher()
    flasher.configure(str(tools), {}, False)
    flasher.set_blocked(lambda: blocked)
    worker.battsim_state.connect(flasher.on_battsim_state)
    flasher.worker_action.connect(worker.execute_remote_action)
    worker.remote_action_completed.connect(flasher.on_worker_result)
    flasher.hold_requested.connect(worker.hold_can)
    worker.can_hold_changed.connect(flasher.on_can_hold_changed)
    jobs: list[dict] = []
    flasher.job_changed.connect(jobs.append)
    return flasher, jobs


def section_service() -> None:
    print("service -- canflash-Aufruf")
    import canflash_service as cs
    check("socketcan: Kanal als Name", cs.bus_arguments(CAN) == ["--interface", "socketcan", "--channel", "can0"])
    check("vector bleibt Index", cs.bus_arguments("can:vector:5:1", lambda s, c: 3)[-1] == "3")
    try:
        cs.bus_arguments("can:pcan:PCAN_USBBUS1")
        rejected = False
    except ValueError:
        rejected = True
    check("andere Interfaces mit Namen weiter abgelehnt", rejected)
    tools = make_tools()
    program, args = cs.build_command(str(tools), CAN, "x.hex", project="projects/battsim_master/project.yaml")
    check("--project relativ zum Werkzeug-Ordner",
          args[-2:] == ["--project", str(tools / "projects" / "battsim_master" / "project.yaml")], str(args[-2:]))
    check("ohne .venv: Python von LabControl", Path(program) == Path(sys.executable), program)


def section_flasher(app) -> None:
    print("flasher -- Ablauf mit nachgebildetem Worker und canflash")
    from device_flash import IO131_HINT
    tools = make_tools()
    hex_path = make_hex()
    worker = FakeWorker()
    flasher, jobs = new_flasher(worker, tools)
    spin(app, 0.5)
    check("Batterie-Simulator flashbar", flasher.flashable() == [DEVICE], str(flasher.flashable()))
    flash_id, reason = flasher.start(DEVICE, str(hex_path), "Test")
    check("Start angenommen", bool(flash_id) and not reason, reason)
    second, why = flasher.start(DEVICE, str(hex_path), "Test")
    check("zweiter Vorgang abgelehnt", not second and "schon" in why, why)
    spin(app, 15.0, lambda: flasher.registry.get(flash_id) and flasher.registry.get(flash_id)["state"] in
         ("done", "failed"))
    job = flasher.registry.get(flash_id) or {}
    check("fertig und ok", job.get("state") == "done" and job.get("ok") is True, str(job.get("message")))
    check("Check-Zeile", job.get("check") == "Check OK (CRC-32 0x4869E51D)", job.get("check"))
    check("Firmware vorher/nachher", job.get("fw_before") == "0.5.7" and job.get("fw_version") == "0.5.8",
          f"{job.get('fw_before')} -> {job.get('fw_version')}")
    check("Hinweis IO-131", job.get("hint") == IO131_HINT)
    check("Stand des Werkzeug-Pakets im Ergebnis", job.get("tools") == "neXtBSW abc1234, kopiert 2026-12-15",
          str(job.get("tools")))
    check("canflash-Ausgabe im Ergebnis", any("100 %" in line for line in job.get("output", [])))
    order = [e[:3] for e in worker.events]
    check("Reihenfolge: Fernsteuerung aus, Kanal frei, Kanal zurueck",
          order == [("action", DEVICE, "BS_REMOTE_OFF"), ("hold", CAN, True), ("hold", CAN, False)], str(order))
    argv = json.loads((tools / "argv.json").read_text(encoding="utf-8"))
    check("canflash-Aufruf: flash, Datei, socketcan can0, project",
          argv[:2] == ["flash", str(hex_path)] and argv[argv.index("--interface") + 1] == "socketcan"
          and argv[argv.index("--channel") + 1] == "can0"
          and argv[argv.index("--project") + 1].endswith(str(Path("projects/battsim_master/project.yaml"))),
          str(argv))
    check("Zwischenstaende gemeldet", {j["state"] for j in jobs} >= {"standby", "flashing", "verify", "done"},
          str({j["state"] for j in jobs}))

    worker.state.update(output_on=True)
    spin(app, 0.3)
    flash_id, reason = flasher.start(DEVICE, str(hex_path), "Test")
    check("Ausgang an -> abgelehnt, nichts gesendet", not flash_id and "Ausgang" in reason
          and len(worker.events) == 3, reason)
    worker.state.update(output_on=False)

    blocked_flasher, _ = new_flasher(FakeWorker(), tools, blocked="Ein Testablauf läuft")
    spin(app, 0.3)
    flash_id, reason = blocked_flasher.start(DEVICE, str(hex_path), "Test")
    check("Testablauf -> abgelehnt", not flash_id and "Testablauf" in reason, reason)

    spin(app, 0.3)
    flash_id, reason = flasher.start(DEVICE, str(hex_path), "Test", sha256="0" * 64)
    check("falsche SHA-256 -> abgelehnt", not flash_id and "SHA-256" in reason, reason)
    flash_id, reason = flasher.start(DEVICE, str(hex_path.with_suffix(".txt")), "Test")
    check("keine Firmware-Datei -> abgelehnt", not flash_id, reason)

    stuck = FakeWorker(standby=False)
    stuck_flasher, _ = new_flasher(stuck, tools)
    spin(app, 0.3)
    flash_id, _ = stuck_flasher.start(DEVICE, str(hex_path), "Test")
    spin(app, 6.0, lambda: (stuck_flasher.registry.get(flash_id) or {}).get("state") in ("done", "failed"))
    job = stuck_flasher.registry.get(flash_id) or {}
    check("kein Standby -> nicht geflasht, Kanal nie freigegeben",
          job.get("state") == "failed" and "Standby" in job.get("message", "")
          and not any(e[0] == "hold" for e in stuck.events) and not job.get("hint"), str(job.get("message")))

    bad_tools = make_tools(exit_code=1)
    bad = FakeWorker()
    bad_flasher, _ = new_flasher(bad, bad_tools)
    spin(app, 0.3)
    flash_id, _ = bad_flasher.start(DEVICE, str(hex_path), "Test")
    spin(app, 15.0, lambda: (bad_flasher.registry.get(flash_id) or {}).get("state") in ("done", "failed"))
    job = bad_flasher.registry.get(flash_id) or {}
    check("canflash scheitert -> failed mit Grund, Kanal zurueck, Hinweis",
          job.get("state") == "failed" and "invalidKey" in job.get("message", "")
          and bad.events[-1][:3] == ("hold", CAN, False) and job.get("hint"), str(job.get("message")))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class StubExecutor:
    def __init__(self, registry) -> None:
        self.registry = registry
        self.calls: list[tuple] = []

    def submit_flash(self, device_id, path, sha256, client, local=False, verbund=False, program=False):
        import share_api
        self.calls.append((device_id, path, sha256))
        self.registry.put({"id": "f1-1", "device": device_id, "state": "flashing", "ok": None, "output": ["x"],
                           "path": path})
        return share_api.RemoteResult("ok", message="f1-1")

    def submit_action(self, *args, **kwargs):
        import share_api
        return share_api.RemoteResult("ok")


def post(port: int, path: str, body: bytes, token: str = TOKEN) -> tuple[int, dict]:
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def get(port: int, path: str) -> tuple[int, dict]:
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    request.add_header("Authorization", f"Bearer {TOKEN}")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def section_rest(app) -> None:
    print("rest -- Upload und Stand ueber die Netzwerk-Freigabe")
    from device_flash import FlashGateway, FlashRegistry
    from live_state import LiveState
    from share_server import ShareServer
    state = LiveState()
    for kind, device_id in (("battsim", DEVICE), ("psu", "psu:B1")):
        state.on_device_known(kind, device_id, device_id)
        state.set_online(device_id, True)
    state.on_battsim_state(DEVICE, {"status_name": "Standby", "output_on": False, "cells": []})
    state.on_psu_measurement("psu:B1", 12.0, 0.1, False)
    registry = FlashRegistry()
    upload_dir = Path(tempfile.mkdtemp(prefix="lc-upload-"))
    state.flash = FlashGateway(registry, upload_dir)
    port = free_port()
    cfg = {"enabled": True, "bind": "127.0.0.1", "port": port, "token": TOKEN, "read_requires_token": True,
           "access_log": False, "local_bypass": False,
           "devices": {DEVICE: {"read": True, "control": True}, "psu:B1": {"read": True, "control": True}}}
    state.set_share_config(cfg)
    state.set_remote_control(True, 600.0)
    executor = StubExecutor(registry)
    server = ShareServer(state, executor)
    server.apply(cfg)
    app.processEvents()
    try:
        data = (":10000000" + "00" * 16 + "F0\n") * 400          # ~18 KB, groesser als die normale Grenze
        raw = data.encode("ascii")
        payload = {"file_name": "app.ecu.hex", "sha256": hashlib.sha256(raw).hexdigest(),
                   "data": base64.b64encode(raw).decode("ascii")}
        body = json.dumps(payload).encode("utf-8")
        status, reply = post(port, f"/api/v1/tiles/{DEVICE}/flash", body)
        check("Upload -> 202 mit flash_id", status == 202 and reply.get("flash_id") == "f1-1", f"{status} {reply}")
        saved = Path(executor.calls[-1][1]) if executor.calls else Path()
        check("Datei abgelegt, Inhalt gleich", saved.is_file() and saved.read_bytes() == raw
              and saved.parent == upload_dir, str(saved))
        status, reply = get(port, "/api/v1/flash/f1-1")
        check("GET /flash/<id> liefert den Stand ohne Pfad", status == 200 and reply.get("state") == "flashing"
              and "path" not in reply, f"{status} {reply}")
        check("unbekannter Vorgang -> 404", get(port, "/api/v1/flash/nix")[0] == 404)
        wrong = dict(payload, sha256="0" * 64)
        status, reply = post(port, f"/api/v1/tiles/{DEVICE}/flash", json.dumps(wrong).encode())
        check("SHA-256 falsch -> 400 sha256_mismatch", status == 400 and reply.get("error") == "sha256_mismatch",
              f"{status} {reply}")
        bad_name = dict(payload, file_name="../x.hex")
        status, reply = post(port, f"/api/v1/tiles/{DEVICE}/flash", json.dumps(bad_name).encode())
        check("Dateiname mit Pfad -> 400", status == 400 and reply.get("error") == "invalid_file_name", str(reply))
        status, reply = post(port, "/api/v1/tiles/psu:B1/flash", body)
        check("Netzteil -> not_flashable", status == 400 and reply.get("error") == "not_flashable", str(reply))
        status, reply = post(port, f"/api/v1/tiles/{DEVICE}/flash", body, token="falsch")
        check("grosser Rumpf ohne gueltigen Token -> 401", status == 401, f"{status} {reply}")
        status, _ = post(port, "/api/v1/tiles/psu:B1/actions", b"{" + b" " * 6000 + b"}")
        check("andere Routen weiter hoechstens 4 KB (413)", status == 413, str(status))
        state.set_remote_control(False, 0.0)
        status, reply = post(port, f"/api/v1/tiles/{DEVICE}/flash", body)
        check("Hauptschalter aus -> 403 (PI-102 b)", status == 403, f"{status} {reply}")
    finally:
        server.stop()


def section_gateway() -> None:
    print("gateway -- Ablage und Verbund")
    from device_flash import FlashGateway, FlashRegistry

    class FakeClient:
        def __init__(self):
            self.started = None

        def flash_start(self, device_id, payload, lease=""):
            self.started = (device_id, payload["file_name"], lease)
            return {"ok": True, "flash_id": "f9-1", "file": payload["file_name"], "sha256": payload["sha256"]}

        def flash_status(self, flash_id):
            return {"flash_id": flash_id, "device": DEVICE, "state": "done", "ok": True}

    class FakeLink:
        def __init__(self):
            self.c = FakeClient()

        def client(self):
            return self.c

        def lease_id(self):
            return "lease-1"

    link = FakeLink()
    gateway = FlashGateway(FlashRegistry(), Path(tempfile.mkdtemp(prefix="lc-gw-")), link)
    for n in range(12):
        gateway.save_upload(f"a{n}.hex", b"x", f"{n:064x}")
        time.sleep(0.01)
    check("hoechstens 10 Uploads bleiben", len(list(gateway._upload_dir.glob("*"))) == 10)
    reply = gateway.partner_start(f"@raspberrypi/{DEVICE}", DEVICE, {"file_name": "a.hex", "sha256": "1" * 64})
    check("Partner-Vorgang: Kennung mit Rechner", reply["flash_id"] == "@raspberrypi/f9-1"
          and link.c.started == (DEVICE, "a.hex", "lease-1"), str(reply))
    status = gateway.status("@raspberrypi/f9-1")
    check("Partner-Stand weitergereicht", status["state"] == "done" and status["flash_id"] == "@raspberrypi/f9-1"
          and status["device"] == f"@raspberrypi/{DEVICE}", str(status))


def section_dialog(app) -> None:
    print("dialog -- Geraet flashen von Hand")
    from flash_dialog import FlashDialog
    tools = make_tools()
    worker = FakeWorker()
    flasher, _ = new_flasher(worker, tools)
    spin(app, 0.3)
    dialog = FlashDialog(flasher, {DEVICE: "Batterie-Simulator"})
    check("Geraet in der Auswahl", dialog._device.count() == 1 and dialog._device.currentData() == DEVICE)
    check("ohne Datei kein Start", not dialog._start.isEnabled())
    dialog.set_file(str(make_hex()))
    check("mit Datei Start frei", dialog._start.isEnabled())
    dialog._start.click()
    spin(app, 15.0, lambda: "IO-131" in dialog._status.text())
    text = dialog._status.text()
    check("Ergebnis mit Firmware und Hinweis", "0.5.7 → 0.5.8" in text and "IO-131" in text, text)
    check("Fortschritt 100 %", dialog._progress.value() == 100, str(dialog._progress.value()))
    dialog.deleteLater()


def main() -> int:
    app = QApplication.instance() or QApplication([])
    section_service()
    section_flasher(app)
    section_rest(app)
    section_gateway()
    section_dialog(app)
    print()
    if FAILURES:
        print(f"{len(FAILURES)} PRUEFUNG(EN) FEHLGESCHLAGEN: {FAILURES}")
        return 1
    print("Alles ok.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
