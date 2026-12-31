"""Verbund Pi + PC, Stufe V1 (PI-23 a, PI-27 a): Verbindung zur Partner-Instanz.

Was diese Klasse tut:
  * fragt den Partner im Sekundentakt ab (Status + alle freigegebenen Kacheln mit Werten) und
    meldet das Ergebnis als PartnerSnapshot an die Oberflaeche (Reiter "Verbund", Status-Chip);
  * schickt Bedienungen an Partnergeraete -- der Reihe nach in EINEM Thread, damit "Spannung
    setzen" vor "Ausgang EIN" ankommt;
  * schickt ALLE AUS an den Partner -- in einem eigenen Thread, also nie hinter wartenden
    Bedienungen (wie share_remote es fuer die eigene Seite garantiert).

Was sie bewusst NICHT tut: pruefen, ob eine Bedienung zulaessig ist. Das macht der Besitzer des
Geraets (Token, Freigabe, Hauptschalter, Grenzwerte, Sperre) -- hier wird nur weitergereicht und
das Ergebnis gemeldet.

Threads: Abfrage-Thread, Befehls-Thread, ALLE-AUS-Threads. Keiner beruehrt Qt-Objekte; Ergebnisse
gehen ueber Signale dieses QObjects, das im GUI-Thread lebt (emit aus einem Python-Thread wird
zur Queued Connection, wie in share_remote.py).
"""
from __future__ import annotations

import itertools
import logging
import queue
import threading
import time

from PySide6.QtCore import QObject, Signal

from partner_client import PartnerClient, PartnerError, PartnerSnapshot, normalize_url

logger = logging.getLogger(__name__)

POLL_INTERVAL_S = 1.0
# Nach dem Schalten (PI-113 a): sofort abfragen und kurz darauf noch einmal -- der Besitzer misst das Netzteil
# nur alle 0,2 s, die erste Abfrage kann also noch den alten Messwert liefern
AFTER_SWITCH_S = 0.4
META_ACTION = "META"   # Name/Kachelfarbe aendern (send_meta, PI-43 b)
# Belegung (PI-26 a): Lebenszeichen jede Sekunde; der Besitzer schaltet nach 3 s ohne ab, der Leitstand
# bricht nach 3 s ohne bestaetigtes Lebenszeichen ab -- beide Seiten mit derselben Frist.
LEASE_RENEW_S = 1.0
LEASE_TTL_S = 3.0


def _quiet(call, *args) -> None:
    """Aufruf ohne Fehlermeldung (Freigeben einer Belegung: klappt es nicht, laeuft sie beim Partner ab)."""
    try:
        call(*args)
    except Exception:  # noqa: BLE001
        pass

# Fehlercodes der API in Worten (Statuszeile, Kachel). Unbekannte Codes erscheinen roh.
ERROR_TEXTS = {
    "unreachable": "nicht erreichbar",
    "bad_response": "keine LabControl-Antwort",
    "unauthorized": "Token falsch",
    "token_not_configured": "dort kein Token eingerichtet",
    "unknown_tile": "Gerät nicht freigegeben",
    "control_not_permitted": "Steuern dort nicht freigegeben",
    "remote_control_inactive": "Fernsteuerung dort aus",
    "locked": "dort gesperrt (Testlauf oder Sicherheitsabschaltung)",
    "device_offline": "Gerät dort getrennt",
    "value_out_of_range": "Wert außerhalb des Bereichs",
    "exceeds_safety_limit": "über dem Sicherheits-Grenzwert",
    "rate_limited": "zu viele Befehle",
    "busy": "dort beschäftigt",
    "device_error": "Gerät meldet Fehler",
    "all_off_incomplete": "ALLE AUS dort unvollständig",
    "leased": "dort belegt",
    "unknown_lease": "Belegung abgelaufen",
    "verbund_only": "nur für den gekoppelten Partner",
    "invalid_value": "ungültiger Wert",
}


def error_text(code: str) -> str:
    return ERROR_TEXTS.get(code, code)


class PartnerLink(QObject):
    # Neuer Stand vom Partner (None = keine Verbindung / Verbund aus)
    snapshot_changed = Signal(object)
    # verbunden?, Grund als Text ("" wenn verbunden)
    connection_changed = Signal(bool, str)
    # Anfrage-Nr. (aus send_action), device_id, Aktion, ok, Meldung
    action_finished = Signal(int, str, str, bool, str)
    # ok, Meldung
    all_off_finished = Signal(bool, str)
    # PI-81 a: ALLE AUS hat beim Partner diese Geraete nicht erreicht (IDs beim Partner) -- vor all_off_finished
    all_off_unreachable = Signal(list)
    # Belegung (V2): ok, Meldung -- Antwort auf acquire_lease
    lease_acquired = Signal(bool, str)
    # Belegung verloren (Lebenszeichen nicht bestaetigt): Grund
    lease_lost = Signal(str)
    # intern: (Generation der Belegung, Belegungs-ID oder "", Fehlertext)
    _lease_result = Signal(int, str, str)

    # intern: (Generation, Snapshot | None, Fehlercode, Meldung) aus dem Abfrage-Thread
    _polled = Signal(int, object, str, str)
    # intern: Abschaltung einzelner Geraete (devices_off, PI-79 a): Anfrage-Nr., abgeschaltet, nicht erreichbar
    _devices_off_result = Signal(int, list, list)

    def __init__(self, own_name: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._own_name = own_name
        self._config: dict = {"enabled": False, "address": "", "token": "", "name": ""}
        self._client: PartnerClient | None = None
        self._generation = itertools.count(1)
        self._current_gen = 0
        self._stop = threading.Event()
        self._poll_now = threading.Event()      # geschaltet: nicht auf die naechste Abfrage warten (PI-113 a)
        self._poll_thread: threading.Thread | None = None
        self._actions: queue.Queue = queue.Queue()
        self._action_thread: threading.Thread | None = None
        self._snapshot: PartnerSnapshot | None = None
        self._connected = False
        self._reason = "aus"
        self._request_ids = itertools.count(1)
        # Istwerte von Lese-Aktionen (1.0.8, IO-131): Anfrage-Nr. -> "reading" der Antwort; im Bedien-Thread
        # gesetzt, VOR action_finished, und im GUI-Thread mit take_reading() abgeholt
        self._readings: dict[int, float] = {}
        self._readings_lock = threading.Lock()
        # Belegung: ID (vom Befehls-Thread gelesen -- Zuweisung einer str ist atomar), Generation gegen
        # verspaetete Antworten, Stopp-Ereignis des Lebenszeichen-Threads
        self._lease_id = ""
        self._lease_gen = 0
        self._lease_gens = itertools.count(1)
        self._lease_stop = threading.Event()
        self._polled.connect(self._on_polled)
        self._lease_result.connect(self._on_lease_result)
        self._off_callbacks: dict[int, object] = {}
        self._devices_off_result.connect(self._on_devices_off_result)

    # -- Konfiguration -----------------------------------------------------------

    def apply(self, config: dict) -> None:
        """Aus Settings.partner_config_changed. Startet/stoppt die Abfrage bei jeder Aenderung."""
        self._config = dict(config)
        self._shutdown_threads()
        self._snapshot = None
        url = normalize_url(config.get("address", "")) if config.get("enabled") else ""
        if not url:
            self._client = None
            self._set_connection(False, "aus" if not config.get("enabled") else "Adresse fehlt")
            self.snapshot_changed.emit(None)
            return
        self._client = PartnerClient(url, config.get("token", ""), self._own_name)
        self._current_gen = next(self._generation)
        self._stop = threading.Event()
        self._poll_now = threading.Event()
        self._actions = queue.Queue()
        self._poll_thread = threading.Thread(
            target=self._poll_loop, args=(self._client, self._current_gen, self._stop, self._poll_now),
            name="PartnerPoll", daemon=True)
        self._action_thread = threading.Thread(
            target=self._action_loop, args=(self._client, self._actions, self._stop, self._poll_now),
            name="PartnerActions", daemon=True)
        self._poll_thread.start()
        self._action_thread.start()
        self._set_connection(False, "verbinde …")
        logger.info("Verbund: Partner %s eingetragen", url)

    def stop(self) -> None:
        """Beim Beenden der App: Threads anhalten (sie sind daemon, warten aber nicht lange)."""
        self._shutdown_threads()

    def _shutdown_threads(self) -> None:
        self.release_lease()
        self._stop.set()
        self._poll_now.set()      # Abfrage-Thread aufwecken
        self._actions.put(None)   # Befehls-Thread aufwecken
        self._current_gen = 0
        self._poll_thread = self._action_thread = None

    # -- Zustand -----------------------------------------------------------------

    @property
    def enabled(self) -> bool:
        return self._client is not None

    @property
    def url(self) -> str:
        return self._client.base_url if self._client else ""

    def is_connected(self) -> bool:
        return self._connected

    def reason(self) -> str:
        return self._reason

    def snapshot(self) -> PartnerSnapshot | None:
        return self._snapshot

    def name(self) -> str:
        """Anzeigename: eingetragener Name, sonst Rechnername des Partners, sonst "Partner"."""
        if self._config.get("name"):
            return self._config["name"]
        if self._snapshot is not None and self._snapshot.host:
            return self._snapshot.host
        return "Partner"

    def _set_connection(self, connected: bool, reason: str) -> None:
        changed = connected != self._connected or reason != self._reason
        self._connected, self._reason = connected, reason
        if changed:
            self.connection_changed.emit(connected, reason)

    def _on_polled(self, generation: int, snapshot, code: str, message: str) -> None:
        if generation != self._current_gen:
            return   # Ergebnis einer alten Konfiguration
        if snapshot is None:
            was = self._connected
            self._snapshot = None
            reason = error_text(code) + (f" ({message})" if message and code == "unreachable" else "")
            self._set_connection(False, reason)
            if was:
                logger.warning("Verbund: Verbindung zu %s verloren: %s", self.url, reason)
            self.snapshot_changed.emit(None)
            return
        if not self._connected:
            logger.info("Verbund: verbunden mit %s (%s, LabControl %s, %d Geräte)",
                        snapshot.host or "?", self.url, snapshot.version, len(snapshot.tiles))
        self._snapshot = snapshot
        self._set_connection(True, "")
        self.snapshot_changed.emit(snapshot)

    # -- Threads -----------------------------------------------------------------

    def _poll_loop(self, client: PartnerClient, generation: int, stop: threading.Event,
                   poll_now: threading.Event) -> None:
        pause = POLL_INTERVAL_S
        while not stop.is_set():
            try:
                snap = client.snapshot()
                self._polled.emit(generation, snap, "", "")
            except PartnerError as exc:
                self._polled.emit(generation, None, exc.code, str(exc))
            except Exception as exc:   # nie den Thread verlieren
                logger.exception("Verbund: Abfrage fehlgeschlagen")
                self._polled.emit(generation, None, "bad_response", str(exc))
            # Schaltet jemand waehrend der Abfrage, ist poll_now schon gesetzt: gleich noch einmal
            switched = poll_now.wait(pause)
            poll_now.clear()
            pause = AFTER_SWITCH_S if switched else POLL_INTERVAL_S

    def _action_loop(self, client: PartnerClient, actions: queue.Queue, stop: threading.Event,
                     poll_now: threading.Event) -> None:
        while not stop.is_set():
            item = actions.get()
            if item is None or stop.is_set():
                return
            request_id, device_id, action, value, channel, label = item
            if action == META_ACTION:   # Name/Farbe (send_meta), value ist das dict
                details = ", ".join(f"{k}={v}" for k, v in value.items())
            else:
                details = ", ".join(part for part in (
                    f"wert={value:g}" if value is not None else "",
                    f"kanal={channel}" if channel is not None else "") if part)
            what = f"Verbund {label or device_id}: {action}" + (f" ({details})" if details else "")
            try:
                if action == META_ACTION:
                    payload = client.meta(device_id, value)
                else:
                    payload = client.action(device_id, action, value, channel, lease=self._lease_id)
            except PartnerError as exc:
                message = error_text(exc.code)
                if exc.code == "leased" and exc.payload.get("holder"):
                    message += f" ({exc.payload.get('holder')})"
                logger.warning("%s -> FEHLER %s", what, message)
                self.action_finished.emit(request_id, device_id, action, False, message)
                continue
            except Exception as exc:
                logger.exception("%s -> FEHLER", what)
                self.action_finished.emit(request_id, device_id, action, False, str(exc))
                continue
            finally:
                poll_now.set()      # auch nach einem Fehler: vielleicht hat das Geraet doch geschaltet
            if payload.get("ok") is None:
                logger.warning("%s -> unbestätigt (Gerät hat nicht rechtzeitig geantwortet)", what)
                self.action_finished.emit(request_id, device_id, action, False, "unbestätigt, Werte prüfen")
            else:
                reading = payload.get("reading")
                if isinstance(reading, (int, float)) and not isinstance(reading, bool):
                    with self._readings_lock:
                        self._readings[request_id] = float(reading)
                    logger.info("%s -> ok (%g)", what, reading)
                else:
                    logger.info("%s -> ok", what)
                self.action_finished.emit(request_id, device_id, action, True, str(payload.get("message") or ""))

    # -- Bedienen ----------------------------------------------------------------

    def send_action(self, device_id: str, action: str, value: float | None = None,
                    channel: int | None = None, label: str = "") -> int:
        """Reiht eine Bedienung ein. Liefert die Anfrage-Nr. (in action_finished), 0 wenn der
        Verbund aus ist."""
        if self._client is None:
            return 0
        request_id = next(self._request_ids)
        self._actions.put((request_id, device_id, action, value, channel, label))
        return request_id

    def take_reading(self, request_id: int) -> float | None:
        """Istwert einer Lese-Aktion (Feld "reading" der Antwort), einmal abholbar; None ohne Wert."""
        with self._readings_lock:
            return self._readings.pop(request_id, None)

    def send_meta(self, device_id: str, meta: dict, label: str = "") -> int:
        """Name/Kachelfarbe eines Partnergeraets beim Besitzer aendern (PI-43 b); gleiche Reihe wie die
        Bedienungen, Ergebnis in action_finished (Aktion META_ACTION)."""
        if self._client is None:
            return 0
        request_id = next(self._request_ids)
        self._actions.put((request_id, device_id, META_ACTION, dict(meta), None, label))
        return request_id

    # -- Belegung und Lebenszeichen (PI-25 a, PI-26 a) -----------------------------

    def client(self):
        """Aktueller PartnerClient (None ohne Verbund). Zustandslos, auch aus dem Server-Thread nutzbar (Flashen,
        1.0.9)."""
        return self._client

    def lease_id(self) -> str:
        return self._lease_id

    def lease_active(self) -> bool:
        return bool(self._lease_id)

    def acquire_lease(self, devices: list[str], run: str) -> bool:
        """Belegt die Geraete beim Partner (eigener Thread). Antwort ueber lease_acquired; danach
        meldet sich diese Instanz alle LEASE_RENEW_S, bis release_lease(). False: Verbund aus."""
        client = self._client
        if client is None:
            return False
        # Eine bestehende Belegung erst im SELBEN Thread freigeben, dann neu belegen -- sonst kann die neue
        # Anforderung vor der Freigabe ankommen und an der eigenen alten Belegung scheitern (Erweitern
        # einer Claude-Belegung, partner_passthrough.py)
        old = self._lease_id
        self._lease_id = ""
        self._lease_stop.set()
        generation = next(self._lease_gens)
        self._lease_gen = generation

        def run_acquire() -> None:
            if old:
                _quiet(client.lease_release, old)
            try:
                lease = client.lease_acquire(devices, run, LEASE_TTL_S)
            except PartnerError as exc:
                detail = exc.payload.get("device") or ""
                holder = exc.payload.get("holder") or ""
                text = error_text(exc.code) + (f": {detail}" if detail else "") + (f" ({holder})" if holder else "")
                self._lease_result.emit(generation, "", text)
                return
            except Exception as exc:
                self._lease_result.emit(generation, "", str(exc))
                return
            self._lease_result.emit(generation, lease, "")

        threading.Thread(target=run_acquire, name="PartnerLease", daemon=True).start()
        return True

    def _on_lease_result(self, generation: int, lease: str, error: str) -> None:
        client = self._client
        if generation < 0:   # Lebenszeichen-Thread: Belegung verloren
            if -generation == self._lease_gen and self._lease_id:
                self._lease_id = ""
                self._lease_gen = 0
                logger.error("Verbund: Belegung bei %s verloren: %s", self.url, error)
                self.lease_lost.emit(error)
            return
        if generation != self._lease_gen or client is None:
            if lease and client is not None:   # verspaetet (inzwischen abgebrochen) -> gleich freigeben
                threading.Thread(target=lambda: _quiet(client.lease_release, lease), daemon=True).start()
            return
        if not lease:
            logger.warning("Verbund: Belegung bei %s abgelehnt: %s", client.base_url, error)
            self.lease_acquired.emit(False, error)
            return
        self._lease_id = lease
        self._lease_stop = threading.Event()
        threading.Thread(target=self._heartbeat_loop, args=(client, lease, self._lease_stop, generation),
                         name="PartnerHeartbeat", daemon=True).start()
        logger.info("Verbund: Geräte bei %s belegt, Lebenszeichen alle %.0f s", client.base_url, LEASE_RENEW_S)
        self.lease_acquired.emit(True, "")

    def _heartbeat_loop(self, client: PartnerClient, lease: str, stop: threading.Event, generation: int) -> None:
        last_ok = time.monotonic()
        while not stop.wait(LEASE_RENEW_S):
            try:
                client.lease_renew(lease)
                last_ok = time.monotonic()
                continue
            except PartnerError as exc:
                if exc.code == "unknown_lease":
                    self._lease_lost_from_thread(generation, "Belegung beim Partner abgelaufen")
                    return
                problem = error_text(exc.code)
            except Exception as exc:   # nie den Thread verlieren
                problem = str(exc)
            if time.monotonic() - last_ok >= LEASE_TTL_S:
                self._lease_lost_from_thread(
                    generation, f"kein Lebenszeichen bestätigt seit {LEASE_TTL_S:.0f} s ({problem})")
                return

    def _lease_lost_from_thread(self, generation: int, reason: str) -> None:
        self._lease_result.emit(-generation, "", reason)

    def release_lease(self) -> None:
        """Belegung aufheben (Ablauf zu Ende/gestoppt). Idempotent."""
        lease, client = self._lease_id, self._client
        self._lease_id = ""
        self._lease_gen = 0
        self._lease_stop.set()
        if lease and client is not None:
            logger.info("Verbund: Belegung bei %s freigegeben", client.base_url)
            threading.Thread(target=lambda: _quiet(client.lease_release, lease), daemon=True).start()

    def devices_off(self, device_ids: list[str], reason: str, done) -> bool:
        """Nur die genannten Geraete beim Partner abschalten (Abbruch eines Testablaufs, PI-79 a; POST
        /devices-off). Eigener Thread wie ALLE AUS. done(abgeschaltet, nicht erreichbar) kommt im GUI-Thread mit
        den IDs beim Partner. Kennt der Partner die Route nicht (aeltere Version), schaltet er zur Sicherheit
        ALLES ab (ALLE AUS). False, wenn der Verbund aus ist."""
        client, poll_now = self._client, self._poll_now
        if client is None:
            return False
        request_id = next(self._request_ids)
        self._off_callbacks[request_id] = done
        ids = list(device_ids)

        def run() -> None:
            try:
                payload = client.devices_off(ids, reason)
                if payload.get("ok") is True:
                    off, failed = ids, []
                else:   # 202: keine Rueckmeldung in der Wartezeit -- nicht bestaetigt
                    off, failed = [], ids
            except PartnerError as exc:
                if exc.code in ("not_found", "method_not_allowed"):
                    logger.error("Verbund: %s kennt das Abschalten einzelner Geräte nicht -- ALLE AUS dort",
                                 client.base_url)
                    try:
                        client.all_off()
                        off, failed = ids, []
                    except Exception:  # noqa: BLE001
                        off, failed = [], ids
                else:
                    failures = exc.payload.get("failures") if isinstance(exc.payload, dict) else None
                    failed = [str(d) for d in failures if str(d) in ids] if failures else ids
                    off = [d for d in ids if d not in failed]
                    logger.error("Verbund: Abschalten an %s (%s): %s", client.base_url, reason, error_text(exc.code))
            except Exception:  # noqa: BLE001 -- nie den Thread verlieren
                logger.exception("Verbund: Abschalten an %s fehlgeschlagen", client.base_url)
                off, failed = [], ids
            finally:
                poll_now.set()
            logger.warning("Verbund: Abschalten an %s (%s): aus %s, nicht erreichbar %s", client.base_url, reason,
                           ", ".join(off) or "-", ", ".join(failed) or "-")
            self._devices_off_result.emit(request_id, off, failed)

        logger.warning("Verbund: Abschalten an %s wird gesendet (%s): %s", client.base_url, reason, ", ".join(ids))
        threading.Thread(target=run, name="PartnerDevicesOff", daemon=True).start()
        return True

    def _on_devices_off_result(self, request_id: int, off: list, failed: list) -> None:
        done = self._off_callbacks.pop(request_id, None)
        if done is not None:
            done(list(off), list(failed))

    def all_off(self, reason: str) -> bool:
        """ALLE AUS am Partner (PI-27 a). Eigener Thread, damit es nie hinter Bedienungen wartet.
        False, wenn der Verbund aus ist (dann gibt es nichts weiterzureichen)."""
        client, poll_now = self._client, self._poll_now
        if client is None:
            return False

        def run() -> None:
            try:
                payload = client.all_off()
            except PartnerError as exc:
                failures = exc.payload.get("failures") if isinstance(exc.payload, dict) else None
                message = error_text(exc.code) + (f": {', '.join(failures)}" if failures else "")
                logger.error("Verbund: ALLE AUS an %s FEHLGESCHLAGEN (%s): %s", client.base_url, reason, message)
                self._report_unreachable(client, exc.payload)
                self.all_off_finished.emit(False, message)
                return
            except Exception as exc:
                logger.exception("Verbund: ALLE AUS an %s fehlgeschlagen", client.base_url)
                self.all_off_finished.emit(False, str(exc))
                return
            finally:
                poll_now.set()
            ok = payload.get("ok") is True
            logger.warning("Verbund: ALLE AUS an %s (%s) -> %s", client.base_url, reason,
                           "ok" if ok else "unbestätigt")
            self._report_unreachable(client, payload)
            self.all_off_finished.emit(ok, "" if ok else "unbestätigt")

        logger.warning("Verbund: ALLE AUS an %s wird gesendet (%s)", client.base_url, reason)
        threading.Thread(target=run, name="PartnerAllOff", daemon=True).start()
        return True

    def _report_unreachable(self, client, payload) -> None:
        """PI-81 a: Geraete, die ALLE AUS beim Partner nicht erreicht hat (fehlgeschlagen oder vorher getrennt) --
        Ausgang unbekannt. Aeltere Partner liefern das Feld nicht."""
        raw = payload.get("unreachable") if isinstance(payload, dict) else None
        ids = [str(d) for d in raw if isinstance(d, str) and d] if isinstance(raw, list) else []
        if ids:
            logger.warning("Verbund: ALLE AUS an %s: nicht erreichbar, Ausgang unbekannt: %s", client.base_url,
                           ", ".join(ids))
            self.all_off_unreachable.emit(ids)
