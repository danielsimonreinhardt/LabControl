"""Multimeter im DeviceWorker (Rigol DM858/DM858E, 1.0.14): verbinden, zyklisch messen, Aktionen ausfuehren.

Eine Messung dauert je nach Funktion bis zu einigen Sekunden, und eine tote Adresse blockiert bis zum Timeout.
Deshalb hat jedes Geraet seinen eigenen Thread (ThreadPoolExecutor mit einem Arbeiter): Ein-/Ausgabe laeuft nur
dort, streng nacheinander, und haelt weder den Poll der anderen Geraete noch ein zweites Multimeter auf. Alles
andere (Listen, Signale, Fortsetzungen) laeuft im Worker-Thread; Ergebnisse kommen ueber _job_done dorthin.

Der DeviceWorker besitzt den DmmPool und reicht dessen Signale weiter.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from rigol_dm858e.driver import (
    DM858, DM858Error, DM858ValueError, SIM_DEVICE_ID, SIM_RESOURCE, device_id_for, normalize_resource, run_action,
)

logger = logging.getLogger(__name__)

# Pause zwischen zwei Messungen; laeuft noch eine, faellt der Takt aus
POLL_INTERVAL_MS = 200
# Neuer Verbindungsversuch bei nicht erreichbaren Adressen
CONNECT_INTERVAL_MS = 5000
NOT_CONNECTED = "Multimeter nicht verbunden"


class _Session:
    """Eine offene Verbindung. dead setzt der E/A-Thread, damit schon eingereihte Auftraege nicht jeder fuer
    sich in den Timeout laufen."""

    def __init__(self, device: DM858) -> None:
        self.device = device
        self.dead = False


class _Entry:
    def __init__(self, device_id: str, resource: str) -> None:
        self.device_id = device_id
        self.resource = resource
        self.io = ThreadPoolExecutor(max_workers=1, thread_name_prefix="dmm-io")
        self.session: _Session | None = None
        self.busy = False      # Verbindungsversuch oder Messung unterwegs
        self.removed = False   # aus den Einstellungen entfernt


class DmmPool(QObject):
    connected = Signal(str, bool)
    identity = Signal(str, str)       # device_id, *IDN?-Antwort
    state = Signal(str, object)       # device_id, Zustand wie DM858.state()
    # Ergebnis aus dem E/A-Thread: (_Entry, Art, _Session|None, ok, Meldung, Wert/Zustand, Fortsetzung)
    _job_done = Signal(object, str, object, bool, str, object, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._entries: dict[str, _Entry] = {}
        self._stopped = False
        self._job_done.connect(self._on_job_done)
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self.poll)
        self._connect_timer = QTimer(self)
        self._connect_timer.timeout.connect(self.connect_missing)

    # -- Bestand (Worker-Thread) ------------------------------------------------------------

    def start(self) -> None:
        self.connect_missing()
        self._connect_timer.start(CONNECT_INTERVAL_MS)
        self._poll_timer.start(POLL_INTERVAL_MS)

    def stop(self) -> None:
        """Beim Beenden: Timer aus, Verbindungen in ihrem Thread schliessen (ohne darauf zu warten)."""
        self._stopped = True
        self._poll_timer.stop()
        self._connect_timer.stop()
        for entry in list(self._entries.values()):
            self._close(entry)
        self._entries.clear()

    def set_addresses(self, addresses: list) -> None:
        """Adressliste aus den Einstellungen; das simulierte Geraet (set_simulated) bleibt unberuehrt."""
        wanted: dict[str, str] = {}
        for address in addresses:
            try:
                resource = normalize_resource(str(address))
            except ValueError:
                continue
            if resource != SIM_RESOURCE:
                wanted[device_id_for(resource)] = resource
        for device_id, entry in list(self._entries.items()):
            if device_id != SIM_DEVICE_ID and wanted.get(device_id) != entry.resource:
                self._remove(device_id)
        for device_id, resource in wanted.items():
            if device_id not in self._entries:
                self._entries[device_id] = _Entry(device_id, resource)

    def set_simulated(self, on: bool) -> None:
        if on and SIM_DEVICE_ID not in self._entries:
            self._entries[SIM_DEVICE_ID] = _Entry(SIM_DEVICE_ID, SIM_RESOURCE)
        elif not on and SIM_DEVICE_ID in self._entries:
            self._remove(SIM_DEVICE_ID)

    def is_connected(self, device_id: str) -> bool:
        entry = self._entries.get(device_id)
        return entry is not None and entry.session is not None

    def _remove(self, device_id: str) -> None:
        entry = self._entries.pop(device_id)
        was_connected = entry.session is not None
        self._close(entry)
        if was_connected:
            logger.info("Multimeter %s abgemeldet", device_id)
            self.connected.emit(device_id, False)

    @staticmethod
    def _close(entry: _Entry) -> None:
        session, entry.session, entry.removed = entry.session, None, True
        if session is not None:
            entry.io.submit(session.device.close)   # nach einem laufenden Auftrag, nicht mittendrin
        entry.io.shutdown(wait=False)

    # -- Auftraege -----------------------------------------------------------------------------

    @Slot()
    def connect_missing(self) -> None:
        for entry in self._entries.values():
            if entry.session is None and not entry.busy:
                entry.busy = True
                entry.io.submit(self._connect_job, entry)

    @Slot()
    def poll(self) -> None:
        for entry in self._entries.values():
            if entry.session is not None and not entry.busy:
                entry.busy = True
                entry.io.submit(self._device_job, entry, "poll", entry.session, lambda dmm: dmm.state(), None)

    def run(self, device_id: str, action: str, value: float, done: Callable[[bool, str, float], None]) -> None:
        """DMM_*-Aktion; done(ok, Meldung, Messwert) kommt im Worker-Thread, sobald das Geraet fertig ist."""
        entry = self._entries.get(device_id)
        if entry is None or entry.session is None:
            done(False, NOT_CONNECTED, 0.0)
            return
        entry.io.submit(self._device_job, entry, "action", entry.session,
                        lambda dmm: run_action(dmm, action, value), done)

    # -- E/A-Thread ----------------------------------------------------------------------------

    def _connect_job(self, entry: _Entry) -> None:
        try:
            device = DM858.connect(entry.resource)
        except Exception as exc:  # noqa: BLE001 -- der Thread darf nie still sterben
            if not isinstance(exc, DM858Error):
                logger.exception("Multimeter %s: Verbinden gescheitert", entry.device_id)
            self._report(entry, "connect", None, False, str(exc), None, None)
            return
        self._report(entry, "connect", _Session(device), True, "", device.identify(), None)

    def _device_job(self, entry: _Entry, kind: str, session: _Session, work, done) -> None:
        if session.dead:
            self._report(entry, kind, session, False, NOT_CONNECTED, None, done)
            return
        try:
            result = work(session.device)
        except DM858ValueError as exc:   # abgelehnt, Verbindung lebt
            self._report(entry, kind, session, False, str(exc), None, done)
        except Exception as exc:  # noqa: BLE001
            if not isinstance(exc, DM858Error):
                logger.exception("Multimeter %s: Auftrag gescheitert", entry.device_id)
            session.dead = True
            session.device.close()
            self._report(entry, kind, session, False, str(exc), None, done)
        else:
            self._report(entry, kind, session, True, "", result, done)

    def _report(self, *result) -> None:
        try:
            self._job_done.emit(*result)
        except RuntimeError:   # Beenden: das Qt-Objekt gibt es nicht mehr
            pass

    # -- Ergebnis (Worker-Thread) -----------------------------------------------------------------

    @Slot(object, str, object, bool, str, object, object)
    def _on_job_done(self, entry: _Entry, kind: str, session, ok: bool, message: str, result, done) -> None:
        if kind != "action":
            entry.busy = False
        if kind == "connect":
            self._on_connect_done(entry, session, ok, message, result)
            return
        if entry.session is session and session.dead:
            entry.session = None
            logger.warning("Multimeter %s getrennt: %s", entry.device_id, message)
            self.connected.emit(entry.device_id, False)
        elif kind == "poll" and ok and entry.session is session:
            self.state.emit(entry.device_id, result)
        if done is not None:
            done(ok, message, float(result or 0.0))

    def _on_connect_done(self, entry: _Entry, session, ok: bool, message: str, identity) -> None:
        if not ok:
            logger.debug("Multimeter %s (%s) nicht erreichbar: %s", entry.device_id, entry.resource, message)
            return
        if entry.removed or self._stopped:   # inzwischen entfernt: der Thread ist schon zu, close() ist kurz
            session.device.close()
            return
        entry.session = session
        logger.info("Multimeter %s verbunden (%s)", entry.device_id, identity)
        self.connected.emit(entry.device_id, True)
        self.identity.emit(entry.device_id, identity)
