"""Kopiert die lokalen Logdateien regelmaessig aufs Netzlaufwerk (1.0.12, Nutzer 29.12.2026).

Geschrieben wird immer lokal (app_logging). Ein eigener Thread haengt jede Minute das Neue an die Datei
auf dem Netzlaufwerk an. Ein volles, haengendes oder fehlendes Netzlaufwerk beruehrt das Log so nie;
der Rueckstand wird nachgeholt, solange ihn die lokalen Dateien (samt rotierten) noch enthalten.

Wie weit kopiert ist, steht je Ziel in <logdatei>.sync.json: Kennung der lokalen Datei (Hash ihrer ersten
Zeile, uebersteht das Umbenennen beim Rotieren) und Position darin. Vor jedem Anhaengen wird zusaetzlich die
Groesse der Zieldatei vermerkt ("pending"). Bricht das Anhaengen ab, zeigt ein Vergleich ab dieser Stelle, was
schon angekommen ist -- es fehlt nichts, und nichts steht doppelt da.
"""
from __future__ import annotations

import hashlib
import json
import logging
import logging.handlers
import os
import threading
import time
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)

COPY_INTERVAL_S = 60.0
NETWORK_MAX_BYTES = 5_000_000
NETWORK_BACKUPS = 10
CHUNK_BYTES = 64_000     # klein: auf einem wackeligen Netzlaufwerk kommt so trotzdem etwas voran
ROTATE_RETRY_S = 60.0


def backup(path: Path, index: int) -> Path:
    return path.with_name(f"{path.name}.{index}") if index else path


def rotate_files(path: Path, backups: int) -> None:
    """path -> .1 -> .2 ... Laesst sich path nicht umbenennen (unter Windows gerade geoeffnet), kommt OSError,
    bevor eine aeltere Datei verschoben ist -- sonst schoebe jeder neue Versuch die alten weiter hinaus."""
    probe = path.with_name(path.name + ".roll")
    os.replace(path, probe)
    os.replace(probe, path)
    for index in range(backups - 1, -1, -1):
        source = backup(path, index)
        if source.exists():
            os.replace(source, backup(path, index + 1))


class LocalLogHandler(logging.handlers.RotatingFileHandler):
    """Rotiert wie das Original; scheitert das Umbenennen, wird in dieselbe Datei weitergeschrieben."""

    def __init__(self, path: Path, max_bytes: int, backups: int) -> None:
        super().__init__(path, maxBytes=max_bytes, backupCount=backups, encoding="utf-8", delay=True)
        self._no_rotate_until = 0.0

    def shouldRollover(self, record: logging.LogRecord) -> bool:   # noqa: N802 -- logging-API
        return time.monotonic() >= self._no_rotate_until and bool(super().shouldRollover(record))

    def doRollover(self) -> None:   # noqa: N802 -- logging-API
        if self.stream:
            self.stream.close()
            self.stream = None      # emit() oeffnet neu
        try:
            rotate_files(Path(self.baseFilename), self.backupCount)
        except OSError:
            self._no_rotate_until = time.monotonic() + ROTATE_RETRY_S


def _file_id(path: Path) -> str | None:
    """Hash der ersten Zeile, None ohne vollstaendige Zeile."""
    with open(path, "rb") as file:
        head = file.read(4096)
    line, newline, _rest = head.partition(b"\n")
    return hashlib.sha1(line).hexdigest() if newline or len(head) == 4096 else None


class LogFile:
    """Eine Logdatei und ihre Kopie. sync() laeuft nur im Kopier-Thread."""

    def __init__(self, handler: LocalLogHandler, name: str) -> None:
        self._handler = handler
        self.path = Path(handler.baseFilename)
        self.name = name
        self._state_path = self.path.with_name(self.path.name + ".sync.json")
        self._states: dict[str, dict] = {}
        try:
            loaded = json.loads(self._state_path.read_text(encoding="utf-8"))
            self._states = {k: v for k, v in loaded.items() if isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            pass    # noch nie kopiert

    def sync(self, folder: Path) -> int:
        """Alles Neue anhaengen, liefert die Zahl der Bytes. OSError, wenn das Ziel nicht schreibbar ist."""
        key = str(folder)
        target = folder / self.name
        copied = 0
        while True:
            state = self._states.get(key, {})
            chunk = self._next_chunk(state)
            if chunk is None:
                return copied
            file_id, offset, data = chunk
            folder.mkdir(exist_ok=True)
            self._append(target, key, state, file_id, offset, data)
            copied += len(data)

    def _next_chunk(self, state: dict) -> tuple[str, int, bytes] | None:
        # Sperre des Handlers: waehrend des (lokalen, kurzen) Lesens wird nicht geschrieben und nicht rotiert.
        # Auf dem Netzlaufwerk wird nie mit dieser Sperre gearbeitet.
        self._handler.acquire()
        try:
            files = []      # aelteste zuerst
            for index in range(self._handler.backupCount, -1, -1):
                path = backup(self.path, index)
                file_id = _file_id(path) if path.exists() else None
                if file_id is not None:
                    files.append((file_id, path))
            start, offset = 0, 0
            if state.get("id"):
                known = [i for i, (file_id, _path) in enumerate(files) if file_id == state["id"]]
                if known:
                    start, offset = known[0], int(state.get("offset", 0))
                elif files:
                    logger.warning("Log-Kopie: Anschluss in %s nicht gefunden, Meldungen davor fehlen auf dem "
                                   "Netzlaufwerk", self.path)
                    state.clear()   # nur einmal melden
            for file_id, path in files[start:]:
                with open(path, "rb") as file:
                    file.seek(offset)
                    data = file.read(CHUNK_BYTES)
                if len(data) < CHUNK_BYTES or b"\n" in data:
                    data = data[:data.rfind(b"\n") + 1]     # nur ganze Zeilen
                if data:
                    return file_id, offset, data
                offset = 0
            return None
        finally:
            self._handler.release()

    def _append(self, target: Path, key: str, state: dict, file_id: str, offset: int, data: bytes) -> None:
        size = target.stat().st_size if target.exists() else 0
        pending = state.get("pending") or []
        done = 0
        if len(pending) == 3 and pending[:2] == [file_id, offset]:
            done = _already_there(target, int(pending[2]), size, data)
        if not done:
            if size and size + len(data) > NETWORK_MAX_BYTES:
                try:
                    rotate_files(target, NETWORK_BACKUPS)
                    size = 0
                except OSError:
                    pass    # Datei gerade geoeffnet: weiter anhaengen, naechstes Mal rotieren
            self._save(key, {**state, "pending": [file_id, offset, size]})
        if done < len(data):
            with open(target, "ab") as file:
                file.write(data[done:])
                file.flush()
                os.fsync(file.fileno())     # ein volles Laufwerk soll hier auffallen, nicht spaeter
        self._save(key, {"id": file_id, "offset": offset + len(data)})

    def _save(self, key: str, state: dict) -> None:
        self._states[key] = state
        part = self._state_path.with_name(self._state_path.name + ".part")
        try:
            part.write_text(json.dumps(self._states, indent=1), encoding="utf-8")
            os.replace(part, self._state_path)
        except OSError:
            pass    # gilt weiter im Speicher


def _already_there(target: Path, start: int, size: int, data: bytes) -> int:
    """Wie viele Bytes von data stehen nach einem abgebrochenen Anhaengen schon ab `start` in der Datei?"""
    if size <= start:
        return 0
    with open(target, "rb") as file:
        file.seek(start)
        there = file.read(len(data))
    if there == data[:len(there)] and start + len(there) == size:
        return len(there)
    return 0    # dazwischen hat jemand anderes geschrieben: lieber doppelt als verloren


class LogCopier:
    """Thread, der die Logdateien jede Minute aufs Netzlaufwerk nachfuehrt."""

    def __init__(self, files: list[LogFile], subdir: str, problem: Callable[[Path], str],
                 interval_s: float = COPY_INTERVAL_S) -> None:
        self._files = files
        self._subdir = subdir          # je Rechner ein Unterordner im Netzlaufwerk
        self._problem = problem
        self._interval = interval_s
        self._lock = threading.Lock()
        self._dir: Path | None = None
        self._failing_since: float | None = None
        self._wake = threading.Event()
        self._stop = False
        self._thread: threading.Thread | None = None
        self._state = self._local_state("")

    def _local_state(self, reason: str) -> dict:
        return {"target": "local", "path": str(self._files[0].path), "copy": "", "reason": reason}

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="labcontrol-log-copy", daemon=True)
            self._thread.start()

    def set_network_dir(self, directory: Path | None) -> None:
        with self._lock:
            self._dir = directory
            self._failing_since = None
            self._state = self._local_state("")
        self._wake.set()

    def status(self) -> dict:
        with self._lock:
            return dict(self._state)

    def stop(self, timeout: float) -> bool:
        """Noch einmal kopieren und enden. False, wenn das Netzlaufwerk haengt; der Rest kommt beim naechsten Start."""
        self._stop = True
        self._wake.set()
        if self._thread is None:
            return True
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def _run(self) -> None:
        while True:
            self._wake.wait(self._interval)
            self._wake.clear()
            stopping = self._stop
            try:
                self.sync_once()
            except Exception:   # noqa: BLE001 -- der Thread darf nie sterben
                logger.exception("Log-Kopie: unerwarteter Fehler")
            if stopping:
                return

    def sync_once(self) -> None:
        with self._lock:
            directory = self._dir
        if directory is None:
            return
        folder = directory / self._subdir
        problem = self._problem(directory)
        if not problem:
            try:
                for file in self._files:
                    file.sync(folder)
            except OSError as exc:
                problem = f"Schreiben fehlgeschlagen: {exc}"
        with self._lock:
            if self._dir != directory:      # waehrenddessen umgestellt
                return
            since = self._failing_since
            if problem:
                self._failing_since = since or time.time()
                self._state = self._local_state(problem)
            else:
                self._failing_since = None
                self._state = {"target": "network", "path": str(self._files[0].path),
                               "copy": str(folder / self._files[0].name), "reason": ""}
        # Nur bei Wechsel melden, nicht jede Minute
        if problem and since is None:
            logger.warning("Log-Kopie: Netzlaufwerk %s nicht nutzbar (%s) -- Log bleibt lokal in %s und wird "
                           "nachkopiert, neuer Versuch jede Minute", directory, problem, self._files[0].path)
        elif not problem and since is not None:
            logger.info("Log-Kopie: Netzlaufwerk wieder nutzbar, Meldungen seit %s nachkopiert",
                        time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(since)))
