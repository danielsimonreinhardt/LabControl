"""Rotierendes Datei-Logging fuer die Labor-App: immer lokal, Kopie auf dem Netzlaufwerk.

Die gebaute .exe laeuft mit --windowed (siehe .github/workflows/build-exe.yml),
stdout/stderr gehen also ins Leere. Ohne eigenes Logging waere ein
Sicherheitsabbruch (siehe safety.py) waehrend eines unbeaufsichtigten
Uebernacht-Laufs im Nachhinein nicht mehr nachvollziehbar.

- Geschrieben wird immer in die lokale labdash.log im Datenordner (seit 1.0.12, Nutzer 29.12.2026,
  nachdem das Netzlaufwerk Schreiben ablehnte; vorher direkt aufs Netzlaufwerk, lokal nur ersatzweise).
- Ist ein Netzlaufwerk eingestellt (Einstellungen > Allgemein oder LABCONTROL_NETWORK_DIR, die Variable
  gewinnt), haengt ein eigener Thread jede Minute das Neue an <netzlaufwerk>/<rechnername>/labdash.log an,
  siehe log_copy. PC und Pi koennen so dasselbe Netzlaufwerk nutzen.
- Es kopiert nur die Instanz, die die Sperre (instance_lock) haelt: setup_logging(..., copy=False), nach dem
  Holen der Sperre start_copy(). Eine Kommandozeile neben dem laufenden Fenster schreibt in dieselbe lokale
  Datei, die das Fenster mitkopiert.
- Unter Linux zaehlt ein Ordner auf der SD-Karte nicht als Netzlaufwerk: weder auf
  dem Dateisystem von "/" (ein nicht eingehaengter Mountpoint ist ein leerer
  Ordner dort) noch auf einer anderen mmcblk-Partition (/boot/firmware).
- Auch lokal schreibt ein eigener Thread. Laeuft die Warteschlange voll, werden
  Meldungen verworfen und gezaehlt.
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import queue
import socket
import sys
import threading
from pathlib import Path

from log_copy import LocalLogHandler, LogCopier, LogFile
from paths import app_dir

LOG_PATH = app_dir() / "labdash.log"
NETWORK_DIR_ENV = "LABCONTROL_NETWORK_DIR"
# Lokal bleibt genug liegen, um einen Ausfall des Netzlaufwerks von vielen Tagen nachzukopieren
LOCAL_MAX_BYTES = 2_000_000
LOCAL_BACKUPS = 10
ACCESS_MAX_BYTES = 1_000_000
ACCESS_BACKUPS = 3
QUEUE_SIZE = 10_000
STOP_TIMEOUT_S = 3.0

MAIN = "main"
ACCESS = "access"

_FORMATS = {
    MAIN: "%(asctime)s %(levelname)s [%(name)s] %(message)s",
    ACCESS: "%(asctime)s %(message)s",
}

logger = logging.getLogger(__name__)


def host_name() -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in socket.gethostname()) or "rechner"


def mount_source(path: str, mounts_text: str) -> str:
    """Geraet/Quelle des Dateisystems, auf dem `path` liegt (laengster passender
    Mountpoint aus /proc/self/mounts; Leerzeichen dort als \\040 kodiert)."""
    best, source = "", ""
    for line in mounts_text.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        mountpoint = parts[1].replace("\\040", " ")
        inside = path == mountpoint or path.startswith(mountpoint.rstrip("/") + "/")
        if inside and len(mountpoint) >= len(best):
            best, source = mountpoint, parts[0]
    return source


def network_dir_problem(directory: Path) -> str:
    """Leer, wenn `directory` als Log-Ziel taugt, sonst der Grund (Anzeige/Log). Unter Linux
    zaehlt nichts auf der SD-Karte: weder das Dateisystem von "/" (dort landet auch ein
    nicht eingehaengter Mountpoint) noch eine andere mmcblk-Partition wie /boot/firmware."""
    try:
        if not directory.is_dir():
            return "Ordner nicht erreichbar"
        if sys.platform != "win32":
            if os.stat(directory).st_dev == os.stat("/").st_dev:
                return "liegt auf der Systemplatte, Netzlaufwerk nicht eingehängt?"
            try:
                mounts = Path("/proc/self/mounts").read_text(encoding="utf-8")
            except OSError:
                mounts = ""
            if mount_source(os.path.realpath(directory), mounts).startswith("/dev/mmcblk"):
                return "liegt auf der SD-Karte"
        if not os.access(directory, os.W_OK):
            return "kein Schreibrecht"
    except OSError as exc:
        return str(exc)
    return ""


class _DroppingQueueHandler(logging.handlers.QueueHandler):
    """Blockiert nie: ist die Warteschlange voll, wird verworfen und gezaehlt."""

    def __init__(self, pipeline: "_LogPipeline", key: str) -> None:
        super().__init__(pipeline.queue)
        self._pipeline = pipeline
        self._key = key

    def enqueue(self, record: logging.LogRecord) -> None:
        try:
            self.queue.put_nowait((self._key, record))
        except queue.Full:
            self._pipeline.dropped += 1


class _LogPipeline:
    def __init__(self) -> None:
        self.queue: queue.Queue = queue.Queue(QUEUE_SIZE)
        self.dropped = 0
        self._reported_dropped = 0
        self._lock = threading.Lock()
        self._handlers = {
            MAIN: LocalLogHandler(LOG_PATH, LOCAL_MAX_BYTES, LOCAL_BACKUPS),
            ACCESS: LocalLogHandler(app_dir() / "share_access.log", ACCESS_MAX_BYTES, ACCESS_BACKUPS),
        }
        for key, handler in self._handlers.items():
            handler.setFormatter(logging.Formatter(_FORMATS[key]))
        self.copier = LogCopier([LogFile(self._handlers[MAIN], "labdash.log"),
                                 LogFile(self._handlers[ACCESS], "share_access.log")],
                                host_name(), network_dir_problem)
        self._thread = threading.Thread(target=self._run, name="labcontrol-log", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while True:
            item = self.queue.get()
            if item is None:
                return
            key, record = item
            if self.dropped != self._reported_dropped:
                lost = self.dropped - self._reported_dropped
                self._reported_dropped = self.dropped
                self._handlers[MAIN].handle(logging.LogRecord(
                    __name__, logging.WARNING, __file__, 0,
                    f"{lost} Log-Meldung(en) verworfen (Warteschlange voll)", None, None))
            self._handlers[key].handle(record)     # nimmt die Sperre, die auch log_copy beim Lesen nutzt

    def handler(self, key: str) -> logging.Handler:
        return _DroppingQueueHandler(self, key)

    def stop(self, timeout: float) -> bool:
        try:
            self.queue.put(None, timeout=timeout)
        except queue.Full:
            return False
        self._thread.join(timeout)
        if self._thread.is_alive():
            return False
        copied = self.copier.stop(timeout)      # die letzten Meldungen noch mitnehmen
        for handler in self._handlers.values():
            handler.close()
        return copied


_pipeline: _LogPipeline | None = None


def effective_network_dir(configured: str) -> str:
    """LABCONTROL_NETWORK_DIR gewinnt gegen die Einstellung."""
    return os.environ.get(NETWORK_DIR_ENV) or (configured or "")


def setup_logging(network_dir: str = "", copy: bool = True) -> None:
    """copy=False: noch nicht aufs Netzlaufwerk kopieren, erst nach start_copy() (Sperre, siehe oben)."""
    global _pipeline
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    # pyvisa meldet jeden gescheiterten Verbindungsversuch selbst als ERROR mit Traceback -- bei einem
    # ausgeschalteten SCPI-Oszilloskop alle 10 s (Erkennung), 5 517 Zeilen an einem Tag (1.0.3). Die Treiber
    # uebersetzen diese Fehler ohnehin in eigene Meldungen; pyvisas eigene Ausgabe nur noch ab CRITICAL.
    logging.getLogger("pyvisa").setLevel(logging.CRITICAL)
    if _pipeline is None:
        _pipeline = _LogPipeline()
        root.addHandler(_pipeline.handler(MAIN))
    set_network_dir(network_dir)
    if copy:
        start_copy()


def start_copy() -> None:
    if _pipeline is not None:
        _pipeline.copier.start()


def set_network_dir(configured: str) -> None:
    """Ziel der Kopie aendern (leer = nur lokal). Kehrt sofort zurueck; geprueft wird im Kopier-Thread."""
    if _pipeline is None:
        return
    directory = effective_network_dir(configured)
    _pipeline.copier.set_network_dir(Path(directory).expanduser() if directory else None)


def access_log_handler() -> logging.Handler | None:
    """Handler fuer das Zugriffsprotokoll der Netzwerk-Freigabe (eigene Datei, wird genauso kopiert)."""
    return _pipeline.handler(ACCESS) if _pipeline is not None else None


def status() -> dict:
    """Haupt-Log: path = lokale Datei; target "network" = Kopie (copy) aktuell, "local" = keine Kopie,
    reason nennt den Grund, wenn ein Netzlaufwerk eingestellt ist."""
    if _pipeline is None:
        return {"target": "local", "path": str(LOG_PATH), "copy": "", "reason": ""}
    return _pipeline.copier.status()


def shutdown(timeout: float = STOP_TIMEOUT_S) -> bool:
    """Restliche Meldungen schreiben, ein letztes Mal kopieren und die Threads beenden. False, wenn das
    Netzlaufwerk haengt -- die Threads sind Daemons und halten das Beenden nicht auf."""
    global _pipeline
    if _pipeline is None:
        return True
    ok = _pipeline.stop(timeout)
    if ok:
        root = logging.getLogger()
        for handler in list(root.handlers):
            if isinstance(handler, _DroppingQueueHandler):
                root.removeHandler(handler)
        _pipeline = None
    return ok
