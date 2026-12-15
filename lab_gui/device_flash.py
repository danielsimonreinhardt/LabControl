"""Firmware eines Geraets am eigenen CAN-Bus flashen (1.0.9, PI-100 a, PI-101 a, PI-102 b).

Zuerst der Batterie-Simulator (BattSimFW, Bootloader nextbsw-bl): ein Geraet am CAN-Bus DIESES Rechners -- am Pi
"battsim:socketcan:can0" -- bekommt eine Anwendungs-Hex-Datei, ohne dass am PC ein Adapter an diesem Bus steckt.
Gestartet ueber REST/MCP (auch vom Verbund-Partner, die Datei kommt mit dem Auftrag) oder von Hand
(Einstellungen -> Geraete -> "Geraet flashen ...", Datei vom Netzlaufwerk).

Ablauf einer Anfrage (GUI-Thread):

  pruefen      Geraet bekannt und flashbar, verbunden, kein Testablauf, Ausgang AUS, kein anderer Flash-Vorgang,
               canflash vorhanden (Werkzeug-Paket, PI-100 a)
  standby      BS_REMOTE_OFF ueber den Worker, dann innerhalb STANDBY_TIMEOUT_S: Zustand "Standby", Ausgang aus
               -- sonst Abbruch ohne zu flashen. Ab hier sendet LabControl kein 0x130 mehr.
  flashen      CanFlashService mit eigenem Ziel (Interface des Geraets, Werkzeug-Ordner, project.yaml): der Worker
               gibt den Kanal frei (Abschalt-Frames, Knoten getrennt -- kein Sicherheitsabbruch, weil waehrend eines
               Testablaufs gar nicht geflasht wird), canflash laeuft, der Kanal wird wieder geoeffnet
  pruefen      bis VERIFY_TIMEOUT_S auf einen frischen Zustand mit fw_version (0x121) warten
  fertig       Ergebnis: canflash-Ausgabe, Zeile "Check OK (CRC-32 ...)", fw_version vorher/nachher und der Hinweis
               auf die Regel IO-131 (Kartenzustand raeumen, bevor ein Pruefling angeschlossen wird)

Den Zustand liest der Server-Thread ueber FlashRegistry (Kopie unter Lock), GET /api/v1/flash/<id>.
"""
from __future__ import annotations

import hashlib
import itertools
import logging
import re
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from canflash_service import FIRMWARE_SUFFIXES, CanFlashService
from i18n import tr

logger = logging.getLogger(__name__)

STANDBY_TIMEOUT_S = 3.0      # nach BS_REMOTE_OFF: Zustand "Standby", Ausgang aus
VERIFY_TIMEOUT_S = 20.0      # nach dem Flashen: neue fw_version aus 0x121
STEP_MS = 200
MAX_FIRMWARE_BYTES = 4 * 1024 * 1024
KEEP_JOBS = 20
# Request-Nummern fuer den Worker (execute_remote_action) -- weit weg von denen der RemoteBridge
_WORKER_IDS = itertools.count(50_000_000)
_CHECK_LINE = re.compile(r"Check OK.*", re.IGNORECASE)
FLASHABLE_KINDS = ("battsim",)
DEFAULT_PROJECTS = {"battsim": "projects/battsim_master/project.yaml"}
IO131_HINT = ("IO-131: Nach dem Flashen gilt die Regel „Kartenzustand räumen“ – vor dem Anschließen einer BCU oder "
              "eines Prüflings den Ablauf „IO-131 BattSim Kartenzustand raeumen“ fahren (kein Prüfling "
              "angeschlossen).")


def can_of(device_id: str) -> str:
    """Interface eines Geraets am Bus: "battsim:socketcan:can0" -> "can:socketcan:can0"."""
    return "can:" + device_id.split(":", 1)[1] if ":" in device_id else ""


def check_line(lines: list[str]) -> str:
    """Die Zeile "Check OK (CRC-32 ...)" aus der canflash-Ausgabe ("" ohne)."""
    for line in reversed(lines):
        match = _CHECK_LINE.search(line)
        if match:
            return match.group(0).strip()
    return ""


def tools_stand(tools_dir: str) -> str:
    """Erste Zeile von <Werkzeug-Ordner>/STAND.txt (deploy_pi.ps1 -Canflash, PI-100 a); "" ohne."""
    if not tools_dir:
        return ""
    try:
        text = (Path(tools_dir).expanduser() / "STAND.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text.strip().splitlines()[0] if text.strip() else ""


def file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


class FlashRegistry:
    """Zustand der Flash-Vorgaenge, lesbar aus dem Server-Thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, dict] = {}

    def put(self, job: dict) -> None:
        with self._lock:
            self._jobs[job["id"]] = dict(job, output=list(job.get("output", [])))
            while len(self._jobs) > KEEP_JOBS:
                self._jobs.pop(next(iter(self._jobs)))

    def get(self, flash_id: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(flash_id)
            return dict(job, output=list(job["output"])) if job is not None else None


class DeviceFlasher(QObject):
    """Flashen von Geraeten am eigenen CAN-Bus (zuerst Batterie-Simulator)."""

    # an DeviceWorker.execute_remote_action (queued): Nr., Geraet, Art, Aktion, Wert, Kanal, Quelle
    worker_action = Signal(int, str, str, str, float, int, str)
    # an DeviceWorker.hold_can -- vom eigenen CanFlashService durchgereicht
    hold_requested = Signal(str, bool)
    # Zustand eines Vorgangs (Kopie) fuer Oberflaeche und Log
    job_changed = Signal(dict)

    def __init__(self, registry: FlashRegistry | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.registry = registry or FlashRegistry()
        self._tools_dir = ""
        self._projects: dict[str, str] = dict(DEFAULT_PROJECTS)
        self._simulation = False
        self._blocked = lambda: ""          # "" oder Grund (Testablauf laeuft ...)
        self._states: dict[str, tuple[float, dict]] = {}   # Geraet -> (monotonic, Zustand)
        self._job: dict | None = None
        self._ids = itertools.count(1)
        self._pending_action = 0
        self._service = CanFlashService(self)
        self._service.hold_requested.connect(self.hold_requested)
        self._service.progress.connect(self._on_progress)
        self._service.finished.connect(self._on_flashed)
        self._timer = QTimer(self)
        self._timer.setInterval(STEP_MS)
        self._timer.timeout.connect(self._tick)

    # -- Einstellungen ------------------------------------------------------------------

    def configure(self, tools_dir: str, projects: dict | None, simulation: bool) -> None:
        """tools_dir: Werkzeug-Ordner mit tools/canflash (am Pi das mitkopierte Paket, PI-100 a; leer in der
        Simulation = nachgebildetes Flashen). projects: Geraeteart -> project.yaml (relativ zum Werkzeug-Ordner)."""
        self._tools_dir = tools_dir or ""
        self._projects = {**DEFAULT_PROJECTS, **(projects or {})}
        self._simulation = simulation

    def set_blocked(self, blocked) -> None:
        self._blocked = blocked

    # -- Zustand der Geraete --------------------------------------------------------------

    @Slot(str, object)
    def on_battsim_state(self, device_id: str, state: object) -> None:
        if isinstance(state, dict):
            self._states[device_id] = (time.monotonic(), dict(state))

    @Slot(str, str)
    def on_device_removed(self, _kind: str, device_id: str) -> None:
        self._states.pop(device_id, None)

    @Slot(str, bool)
    def on_can_hold_changed(self, device_id: str, held: bool) -> None:
        self._service.on_can_hold_changed(device_id, held)

    def flashable(self) -> list[str]:
        """Geraete dieses Rechners, die sich flashen lassen (verbunden)."""
        return sorted(d for d in self._states if d.split(":", 1)[0] in FLASHABLE_KINDS)

    def busy(self) -> bool:
        return self._job is not None

    # -- Start ---------------------------------------------------------------------------

    def start(self, device_id: str, file_path: str, source: str, sha256: str = "") -> tuple[str, str]:
        """Vorgang beginnen. Liefert (Kennung, "") oder ("", Ablehnungsgrund). Das Ergebnis steht danach in der
        FlashRegistry und kommt ueber job_changed."""
        reason = self._refuse(device_id, file_path)
        if reason:
            logger.warning("Flashen %s abgelehnt (%s): %s", device_id, source or "?", reason)
            return "", reason
        path = Path(file_path)
        digest = file_digest(path)
        if sha256 and sha256.lower() != digest:
            return "", tr("SHA-256 der Datei stimmt nicht")
        kind = device_id.split(":", 1)[0]
        self._service.configure({"can_device": can_of(device_id), "nextbsw_dir": self._tools_dir,
                                 "flash_project": self._projects.get(kind, "")},
                                self._simulation)
        problem = self._service.problem()
        if problem:
            return "", problem
        before = self._states.get(device_id, (0.0, {}))[1].get("fw_version") or ""
        tools = tools_stand(self._tools_dir)
        job = {"id": f"f{next(self._ids)}-{int(time.time())}", "device": device_id, "kind": kind,
               "file": path.name, "path": str(path), "sha256": digest, "source": source, "state": "standby",
               "ok": None, "message": tr("Fernsteuerung aus …"), "percent": -1, "check": "",
               "fw_before": before, "fw_version": "", "output": [], "hint": "", "tools": tools,
               "started": time.time(), "ended": 0.0}
        self._job = job
        self._phase_since = time.monotonic()
        logger.info("Flashen %s (%s): %s, SHA-256 %s, Firmware vorher %s, Werkzeug %s", device_id, source or "?",
                    path.name, digest, before or "?", tools or "?")
        self._publish()
        self._pending_action = next(_WORKER_IDS)
        self.worker_action.emit(self._pending_action, device_id, kind, "BS_REMOTE_OFF", 0.0, 0, "Flashen")
        self._timer.start()
        return job["id"], ""

    def _refuse(self, device_id: str, file_path: str) -> str:
        if self._job is not None:
            return tr("Es wird schon geflasht ({device})", device=self._job["device"])
        kind = device_id.split(":", 1)[0]
        if kind not in FLASHABLE_KINDS:
            return tr("{device} lässt sich nicht flashen", device=device_id)
        blocked = self._blocked() or ""
        if blocked:
            return blocked
        seen = self._states.get(device_id)
        if seen is None:
            return tr("{device} ist nicht verbunden", device=device_id)
        if seen[1].get("output_on"):
            return tr("Ausgang ist an – erst Ausgang AUS, dann flashen")
        path = Path(file_path)
        if path.suffix.lower() not in FIRMWARE_SUFFIXES:
            return tr("Keine Firmware-Datei ({suffixes})", suffixes=", ".join(FIRMWARE_SUFFIXES))
        try:
            size = path.stat().st_size
        except OSError:
            return tr("Firmware-Datei nicht gefunden: {path}", path=file_path)
        if not 0 < size <= MAX_FIRMWARE_BYTES:
            return tr("Firmware-Datei leer oder zu groß")
        return ""

    # -- Ablauf ---------------------------------------------------------------------------

    @Slot(int, bool, str, float)
    def on_worker_result(self, request_id: int, ok: bool, message: str, _value: float) -> None:
        job = self._job
        if job is None or request_id != self._pending_action:
            return
        self._pending_action = 0
        if not ok:
            self._finish(False, tr("Fernsteuerung AUS gescheitert: {message}", message=message or "?"))

    def _tick(self) -> None:
        job = self._job
        if job is None:
            self._timer.stop()
            return
        now = time.monotonic()
        seen_at, state = self._states.get(job["device"], (0.0, {}))
        if job["state"] == "standby":
            if self._pending_action:
                if now - self._phase_since > STANDBY_TIMEOUT_S + 5.0:
                    self._finish(False, tr("Keine Antwort auf Fernsteuerung AUS"))
                return
            fresh = seen_at > self._phase_since
            if fresh and state.get("status_name") == "Standby" and not state.get("output_on"):
                job["state"] = "flashing"
                job["message"] = tr("canflash läuft …")
                self._phase_since = now
                self._publish()
                self._service.start(job["path"], source=f"Flashen {job['device']}")
            elif now - self._phase_since > STANDBY_TIMEOUT_S:
                self._finish(False, tr("Nicht in Standby mit Ausgang AUS (Zustand {status}, Ausgang {out}) – "
                                       "nicht geflasht", status=state.get("status_name") or "?",
                                       out=tr("an") if state.get("output_on") else tr("aus")))
        elif job["state"] == "verify":
            if seen_at > self._phase_since and state.get("fw_version"):
                job["fw_version"] = str(state.get("fw_version"))
                self._finish(True, tr("{file} geflasht, {check}, Firmware {fw}", file=job["file"],
                                      check=job["check"] or tr("ohne Check-Zeile"), fw=job["fw_version"]))
            elif now - self._phase_since > VERIFY_TIMEOUT_S:
                self._finish(False, tr("Geflasht, aber keine Firmware-Version aus 0x121 innerhalb {s:.0f} s",
                                       s=VERIFY_TIMEOUT_S))

    def _on_progress(self, _request: int, percent: int, line: str) -> None:
        job = self._job
        if job is None:
            return
        job["output"].append(line)
        del job["output"][:-200]
        if percent >= 0:
            job["percent"] = percent
            job["message"] = tr("Download {p} %", p=percent)
        self._publish()

    def _on_flashed(self, _request: int, ok: bool, message: str) -> None:
        job = self._job
        if job is None or job["state"] != "flashing":
            return
        job["output"] = self._service.output()
        job["check"] = check_line(job["output"])
        if not ok:
            self._finish(False, message)
            return
        job["state"] = "verify"
        job["message"] = tr("Warte auf Firmware-Version (0x121) …")
        self._phase_since = time.monotonic()
        self._publish()

    def cancel(self, reason: str) -> None:
        """ALLE AUS/Beenden: laufendes canflash beenden (der Bootloader bleibt dann im Zweifel aktiv)."""
        job = self._job
        if job is None:
            return
        if job["state"] == "flashing":
            self._service.cancel()          # meldet ueber finished -> _on_flashed
        else:
            self._finish(False, tr("Abgebrochen: {reason}", reason=reason))

    def _finish(self, ok: bool, message: str) -> None:
        job, self._job = self._job, None
        self._timer.stop()
        if job is None:
            return
        # Hinweis IO-131, sobald canflash gelaufen ist: ab da wurde die MCU zurueckgesetzt
        reset = ok or job["state"] in ("flashing", "verify")
        job.update(state="done" if ok else "failed", ok=ok, message=message, ended=time.time(),
                   hint=IO131_HINT if reset and job["kind"] == "battsim" else "")
        (logger.info if ok else logger.warning)("Flashen %s: %s", job["device"], message)
        self.registry.put(job)
        self.job_changed.emit(dict(job))

    def _publish(self) -> None:
        job = self._job
        if job is not None:
            self.registry.put(job)
            self.job_changed.emit(dict(job))


class FlashGateway:
    """Fuer den Server-Thread (share_api, als state.flash): Uploads ablegen, Stand lesen, Partnergeraete
    weiterreichen. Kein Qt -- nur Dateien, die FlashRegistry (Lock) und der zustandslose PartnerClient."""

    def __init__(self, registry: FlashRegistry, upload_dir, partner=None) -> None:
        self._registry = registry
        self._upload_dir = Path(upload_dir)
        self._partner = partner          # PartnerLink oder None
        self._lock = threading.Lock()

    def save_upload(self, file_name: str, data: bytes, sha256: str) -> Path:
        """Datei unter <Datenordner>/flash ablegen: <SHA-256 kurz>_<Name>; alte Uploads bis auf 10 loeschen."""
        name = Path(file_name).name
        with self._lock:
            self._upload_dir.mkdir(parents=True, exist_ok=True)
            path = self._upload_dir / f"{sha256[:12]}_{name}"
            path.write_bytes(data)
            older = sorted(self._upload_dir.glob("*_*"), key=lambda p: p.stat().st_mtime, reverse=True)[10:]
            for old in older:
                try:
                    old.unlink()
                except OSError:
                    pass
        return path

    def status(self, flash_id: str) -> dict | None:
        if flash_id.startswith("@"):
            prefix, _, remote_id = flash_id.partition("/")
            client = self._partner.client() if self._partner is not None else None
            if client is None or not remote_id:
                return None
            reply = client.flash_status(remote_id)
            return dict(reply, flash_id=flash_id, device=_qualify(prefix, reply.get("device", "")))
        return self._registry.get(flash_id)

    def partner_start(self, tile_id: str, remote_id: str, payload: dict) -> dict:
        client = self._partner.client() if self._partner is not None else None
        if client is None:
            raise RuntimeError("Verbund aus")
        reply = client.flash_start(remote_id, payload, lease=self._partner.lease_id())
        prefix = tile_id.split("/", 1)[0]
        flash_id = f"{prefix}/{reply.get('flash_id', '')}"
        return {"ok": True, "flash_id": flash_id, "device": tile_id, "file": reply.get("file"),
                "sha256": reply.get("sha256"), "status": f"/api/v1/flash/{flash_id}"}


def _qualify(prefix: str, device_id: str) -> str:
    return f"{prefix}/{device_id}" if device_id and not device_id.startswith("@") else device_id
