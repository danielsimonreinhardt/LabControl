"""Thread-sicherer Schnappschuss aller Live-Messwerte fuer den HTTP-Server-
Thread der Netzwerk-Freigabe (siehe share_server.py).

DIES IST DIE EINZIGE BRUECKE zwischen GUI-Thread und Server-Thread.

  Geschrieben  ausschliesslich aus dem GUI-Thread ueber Qt-Slots -- exakt
               dasselbe Muster wie recording.Recorder, verdrahtet in
               MainWindow._setup_worker() gleich neben self._recorder.
  Gelesen      ausschliesslich per snapshot() aus dem Server-Thread.
  Uebergeben   werden NUR tiefkopierte Standard-Python-Typen (str/int/float/
               bool/list/dict) -- niemals ein QObject, ein Widget, ein
               Treiber-Handle oder eine Referenz auf eine hier gehaltene
               Struktur.

Was der Server-Thread NICHT darf (und warum):
  * Settings lesen           -- macht Datei-I/O und ist nicht thread-sicher.
  * i18n.tr() aufrufen       -- Translator ist ein QObject. Stattdessen
                                rendert der GUI-Thread die Feldnamen bei
                                language_changed hier vor (refresh_labels).
  * DeviceRegistry/DeviceWorker/Widgets anfassen -- alles Qt-Objekte des
                                GUI- bzw. Worker-Threads.

Damit hat die App drei Threads statt bisher zwei (siehe auch den
Modul-Docstring von device_worker.py): GUI, DeviceWorker und der
HTTP-Server samt einem Thread je Verbindung.

Das Lock wird immer nur fuer wenige Dict-Zuweisungen bzw. eine Tiefkopie
gehalten -- niemals ueber I/O. Bewusst ein einfaches Lock und kein RLock:
Wiedereintritt wird nicht gebraucht, und ein RLock wuerde ein
versehentliches verschachteltes Acquire verstecken statt es zu verklemmen.
"""
from __future__ import annotations

import copy
import os
import threading
import time

from PySide6.QtCore import QObject, Slot

from field_catalog import (
    DEFAULT_STALE_TIMEOUT_S, DMM_SIGNAL_FIELDS, FIELD_DEFS, LOAD_MODE_SHORT, STATE_ONLY_KINDS, kind_stale_timeout_s,
)
from i18n import tr
from lease_table import LeaseTable
from pairing import PairingTable
from run_registry import RunRegistry

# Ab wann ein Wert als "steht" gilt. Bewusst identisch zu
# safety.STALE_TIMEOUT_S (dort loest dieselbe Frist den Watchdog aus) --
# ein Wert, den der Sicherheits-Watchdog als veraltet ansieht, soll auch
# ueber die Netzwerk-Freigabe als veraltet erscheinen. Standard; je Geraeteart
# gilt field_catalog.kind_stale_timeout_s (Funktionsgenerator 5 s, PI-78 a) --
# so kommt die passende Grenze auch beim Verbund-Partner an ("stale" der Kachel).
STALE_TIMEOUT_S = DEFAULT_STALE_TIMEOUT_S

# Voreinstellung der Netzwerk-Freigabe. Bewusst vollstaendig inert: aus,
# nur Loopback, nichts freigegeben, Token noetig. Ein Upgrade einer
# aelteren settings.json erbt damit ein Feature, das nichts oeffnet.
# settings.Settings.share_config merged den gespeicherten Stand hierueber
# -- genau wie safety.default_device_limits() fuer die Grenzwerte.
DEFAULT_SHARE_CONFIG: dict = {
    "enabled": False,
    "bind": "127.0.0.1",
    "port": 8420,
    "token": "",
    "read_requires_token": True,
    "access_log": False,
    # Wie lange der Hauptschalter "Fernsteuerung aktiv" nach dem Einschalten
    # gilt. Der Schalter selbst wird bewusst NICHT gespeichert (siehe
    # LiveState.set_remote_control) -- nur diese Dauer ist eine Einstellung.
    "control_timeout_min": 60,
    # Zugriffe VOM SELBEN RECHNER (z.B. der MCP-Server) brauchen den Hauptschalter
    # nicht. Token, "Steuern" je Geraet und die Sperren (Testlauf, Sicherheits-
    # abschaltung) gelten trotzdem. Gedacht fuer Programme, die der Nutzer selbst auf
    # diesem PC betreibt; das Zeitfenster schuetzt vor allem vor Zugriffen von aussen.
    "local_bypass": True,
    # device_id -> {"read": bool, "control": bool, "measure": bool}. "control"
    # existiert von Anfang an mit Default False, damit die JSON-Form stabil
    # bleibt, wenn die Fernsteuerung (Phase 2) dazukommt. "measure" (seit
    # 0.16.0): Erfassungen ueber Netzwerk/MCP, nur fuer Oszilloskope.
    "devices": {},
    # Gekoppelte Programme (PI-41 c / PI-44 b): [{"name", "ip", "created", "key_sha256"}] -- eigener
    # Schluessel je Programm, gespeichert nur als SHA-256; damit darf das Programm steuern (Freigabeliste gilt)
    "programs": [],
}

DEFAULT_DEVICE_SHARE: dict = {"read": False, "control": False, "measure": False}


def default_share_config() -> dict:
    return copy.deepcopy(DEFAULT_SHARE_CONFIG)


class LiveState(QObject):
    """Haelt je Geraet den zuletzt gemeldeten Stand aller Messgroessen.

    Kein Ringpuffer und keine Historie -- das ist Aufgabe von
    timeline_tab.SignalSeries bzw. recording.Recorder. Hier steht bewusst
    nur der JEWEILS AKTUELLE Wert plus sein Zeitstempel, weil eine
    Netzwerk-Anfrage genau das braucht und ein Verlauf ueber die Leitung
    nur Bandbreite kostet.
    """

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        # device_id -> {"kind", "label", "online", "fields": {...}, "ts"}
        self._devices: dict[str, dict] = {}
        self._safety_state = "off"      # von SafetyMonitor.state_changed
        self._test_running = False      # von MainWindow (TestRunner)
        self._share = default_share_config()
        # Hauptschalter der Fernsteuerung als Ablaufzeit auf der monotonen
        # Uhr (0 = aus). Bewusst eine ZEIT statt eines Flags: die Freigabe
        # erlischt dann von selbst, auch wenn im GUI-Thread nichts mehr
        # laeuft, das sie zuruecknehmen koennte -- der Server-Thread
        # vergleicht bei jeder Anfrage selbst gegen die Uhr.
        self._remote_until = 0.0
        # device_id -> {feld: {"enabled", "value"}} (rohe Form aus
        # Settings.safety_limits), fuer die Sollwert-Pruefung der
        # Fernsteuerung (siehe remote_actions.limit_violation).
        self._safety_limits: dict = {}
        # (kind, field) -> uebersetzter Anzeigename, im GUI-Thread
        # vorgerendert (siehe Modul-Docstring: kein tr() im Server-Thread).
        self._labels: dict[tuple[str, str], str] = {}
        self.refresh_labels()
        # Belegungen durch den Verbund-Partner (Verbund V2, PI-25/26): eigene, thread-sichere Tabelle;
        # share_api belegt/verlaengert/gibt frei, MainWindow raeumt Abgelaufenes ab.
        self.leases = LeaseTable()
        # Kopplung mit einem zweiten LabControl (Token austauschen, pairing.py); share_api nimmt Anfragen
        # an, MainWindow zeigt den Bestaetigungsdialog und uebernimmt das Ergebnis.
        self.pairing = PairingTable()
        # Testlaeufe fuer /api/v1/runs (0.59.0): thread-sicheres Register, MainWindow traegt ein
        self.runs = RunRegistry()
        # Namen der Ablaeufe im gemeinsamen Ordner fuer /api/v1/testcases (MainWindow setzt die Funktion)
        self.list_testcases = lambda: []
        # Woher die Liste kommt (PI-91 a, 1.0.3): {"source": network|network_readonly|local|off, "problem": ...}
        self.testcases_source = lambda: {}
        # Verbund-Partner (PI-32 a): seine Kacheln, wie sie der Abfrage-Thread zuletzt geliefert hat --
        # share_api reicht sie an Aufrufer auf DIESEM Rechner (MCP) durch. {} = kein Partner verbunden.
        self._partner: dict = {}
        # IP-Adresse des gekoppelten Partners (PI-39 b): Anfragen mit Verbund-Kopf von dieser Adresse
        # brauchen keinen Hauptschalter (share_api.is_partner_caller). "" = kein Verbund.
        self._partner_ip = ""
        # Kachelfarbe je eigenem Geraet (Settings.panel_color): der Verbund-Partner zeigt sie mit (PI-43 b)
        self._colors: dict[str, str] = {}
        # PI-77 a: switch_log.SwitchLog des DeviceWorkers (thread-sicher, MainWindow setzt ihn) -- je Kachel
        # die letzte Schaltung je Aktion als Alter in s ("last_switch"), fuer "Warten seit Aktion" beim Partner
        self.switch_log = None

    @Slot(str, object)
    def set_panel_color(self, device_id: str, color_key) -> None:
        with self._lock:
            if color_key:
                self._colors[device_id] = str(color_key)
            else:
                self._colors.pop(device_id, None)

    def set_partner_ip(self, ip: str) -> None:
        with self._lock:
            self._partner_ip = ip or ""

    @Slot(object)
    def set_partner(self, partner: dict | None) -> None:
        """{"host", "name", "tiles": [...], "received": monotone Zeit} oder None (getrennt/aus)."""
        with self._lock:
            self._partner = copy.deepcopy(partner) if partner else {}

    # -- Interne Helfer (immer unter gehaltenem Lock aufzurufen) -------------

    def _entry(self, device_id: str) -> dict:
        entry = self._devices.get(device_id)
        if entry is None:
            # Kann vor on_device_known() passieren: der DeviceWorker
            # emittiert seine erste Messung ggf. bevor die Registry das
            # Geraet gemeldet hat. kind aus dem ID-Praefix ableiten (gleiche
            # Regel wie safety.device_kind), label spaeter nachreichen.
            entry = {
                "kind": device_id.split(":", 1)[0],
                "label": device_id,
                "online": True,
                "fields": {},
                "ts": time.monotonic(),
            }
            self._devices[device_id] = entry
        return entry

    def _write(self, device_id: str, **fields) -> None:
        with self._lock:
            entry = self._entry(device_id)
            entry["fields"].update(fields)
            entry["ts"] = time.monotonic()

    # -- Geraeteregistrierung (von DeviceRegistry gespeist) ------------------
    # Signatur und Verdrahtung exakt wie recording.Recorder.on_device_known/
    # on_label_changed.

    @Slot(str, str, str)
    def on_device_known(self, kind: str, device_id: str, label: str) -> None:
        with self._lock:
            entry = self._entry(device_id)
            entry["kind"] = kind
            entry["label"] = label

    @Slot(str, str, str)
    def on_label_changed(self, kind: str, device_id: str, label: str) -> None:
        self.on_device_known(kind, device_id, label)

    def forget(self, device_id: str) -> None:
        """Geraet vergessen ("Nicht verbundene Geraete loeschen", MainWindow._forget_device): sonst lieferte
        /api/v1/values es weiter und der Verbund-Partner zeigte eine getrennte Kachel (1.0.1)."""
        with self._lock:
            self._devices.pop(device_id, None)
            self._colors.pop(device_id, None)

    def set_online(self, device_id: str, online: bool) -> None:
        with self._lock:
            self._entry(device_id)["online"] = bool(online)

    # -- Messwerte (von DeviceWorker gespeist) -------------------------------

    @Slot(str, float, float, float)
    def on_load_measurement(self, device_id: str, voltage: float, current: float, power: float) -> None:
        self._write(device_id, voltage=voltage, current=current, power=power)

    @Slot(str, str)
    def on_load_function_state(self, device_id: str, code: str) -> None:
        # Gleiche Uebersetzung wie im Dashboard (dashboard.set_load_mode):
        # Hardware liefert CC/CV/CR/CW, der Mock die SET-Codes CURR/VOLT/...
        self._write(device_id, mode=LOAD_MODE_SHORT.get(code, code))

    @Slot(str, float, float, bool)
    def on_psu_measurement(self, device_id: str, voltage: float, current: float, constant_current: bool) -> None:
        # Dieselbe Ableitung wie dashboard.update_psu: das HCS-34xx meldet
        # keinen Funktionscode, nur ein CC-Flag.
        self._write(device_id, voltage=voltage, current=current,
                    mode="CC" if constant_current else "CV")

    # Zustand und Sollwerte (seit 0.52.0): der Verbund-Partner zeigt damit eine vollwertige Kachel
    @Slot(str, bool)
    def on_psu_output_state(self, device_id: str, on: bool) -> None:
        self._write(device_id, output=int(bool(on)))

    @Slot(str, float, float)
    def on_psu_setpoints(self, device_id: str, voltage: float, current: float) -> None:
        self._write(device_id, set_voltage=voltage, set_current=current)

    @Slot(str, object)
    def on_psu_found_on(self, device_id: str, info: object) -> None:
        """PI-81 a: beim Verbinden mit Ausgang EIN vorgefunden (1), sonst 0 -- Chip in der Partnerkachel."""
        self._write(device_id, found_on=int(info is not None))

    @Slot(str, bool)
    def on_load_input_state(self, device_id: str, on: bool) -> None:
        self._write(device_id, input=int(bool(on)))

    @Slot(str, str, float)
    def on_load_setpoint(self, device_id: str, mode_code: str, value: float) -> None:
        self._write(device_id, setpoint=float(value), setpoint_mode=str(mode_code))

    @Slot(str, float, float)
    def on_psu_ratings(self, device_id: str, max_voltage: float, max_current: float) -> None:
        """Nennwerte (GMAX) des Netzteils -- die Fernsteuerung prueft Sollwerte
        gegen SIE statt gegen feste 60 V / 10 A (siehe remote_actions.validate)."""
        with self._lock:
            self._entry(device_id)["ratings"] = {
                "max_voltage": max_voltage, "max_current": max_current}

    @Slot(str, int, int)
    def on_can_stats(self, device_id: str, tx_count: int, rx_count: int) -> None:
        self._write(device_id, tx_count=tx_count, rx_count=rx_count)

    @Slot(str, list, list)
    def on_hil_digital_state(self, device_id: str, inputs: list, outputs: list) -> None:
        self._write(device_id,
                    **{f"in{n}": int(bool(v)) for n, v in enumerate(inputs, start=1)},
                    **{f"out{n}": int(bool(v)) for n, v in enumerate(outputs, start=1)})

    @Slot(str, list)
    def on_hil_relay_state(self, device_id: str, relays: list) -> None:
        self._write(device_id, **{f"rel{n}": int(bool(v)) for n, v in enumerate(relays, start=1)})

    @Slot(str, list)
    def on_hil_analog_input(self, device_id: str, values: list) -> None:
        self._write(device_id, **{f"ain{n}": v for n, v in enumerate(values, start=1)})

    @Slot(str, list, list)
    def on_hil_pwr12_state(self, device_id: str, enables: list, currents: list) -> None:
        # Nur die Stromsense-Werte -- die Enable-Flags stehen so nicht im
        # Feldkatalog (siehe field_catalog.HIL_SIGNAL_FIELDS, dort ebenfalls
        # nur pwr12_N_current).
        self._write(device_id, **{f"pwr12_{n}_current": v for n, v in enumerate(currents, start=1)})

    @Slot(str, str, str, str)
    def on_picoscope_state(self, device_id: str, status: str, variant: str, serial: str) -> None:
        # Modell/Seriennummer seit 1.0.1 (PI-67 a, Kachel beim Verbund-Partner); leer = letzten Stand behalten
        # (wie PicoscopePanel.set_state)
        self._write(device_id, status=status, **({"model": variant} if variant else {}),
                    **({"serial": serial} if serial else {}))

    @Slot(str, dict)
    def on_jlink_state(self, device_id: str, state: dict) -> None:
        """J-Link (jlink_service.state_changed, 1.0.1 PI-67 a): Stand der letzten Bedienung fuer die Anzeige-
        Kachel beim Verbund-Partner. Nur der Dateiname, nicht der Pfad auf diesem Rechner."""
        vtref = state.get("vtref")
        self._write(device_id, **{
            "target": state.get("device") or None, "interface": state.get("interface") or None,
            "speed": state.get("speed") or None, "core": state.get("core") or None,
            "vtref": vtref if isinstance(vtref, (int, float)) else None,
            "busy": int(bool(state.get("busy"))), "action": state.get("action") or None,
            "result": int(bool(state["ok"])) if "ok" in state else None,
            "message": state.get("message") or None, "time": state.get("time") or None,
            "file": os.path.basename(state.get("last_file") or "") or None,
        })

    @Slot(str, object)
    def on_fg_state(self, device_id: str, state: dict) -> None:
        """Zustand des Funktionsgenerators (siehe device_worker.fg_state). Felder je nach Generator
        (fg_profiles): Phase nur mit zwei Kanaelen, Modulation/Last nur beim Generator im UNI-T-Oszilloskop
        (Codes wie bei den Aktionen: mode "AM", mod_wave "SINE", sweep_type "LIN")."""
        from fg_profiles import module_of_state  # Qt-frei, aber selten gebraucht
        module = module_of_state(state)
        fields: dict = {}
        if state.get("phase") is not None:
            fields["phase"] = state["phase"]
        if state.get("profile"):
            fields["profile"] = state["profile"]
        for n, (on, ch) in enumerate(zip(state["outputs"], state["channels"]), start=1):
            fields.update({
                f"out{n}": int(bool(on)), f"wave{n}": module.waveform_name(ch["waveform"]),
                f"freq{n}": ch["frequency"], f"ampl{n}": ch["amplitude"],
                f"offs{n}": ch["offset"], f"duty{n}": ch["duty"],
            })
        for field in getattr(module, "PARAM_FIELDS", ()):
            if field in state:
                fields[field] = state[field]
        self._write(device_id, **fields)

    @Slot(str, object)
    def on_battsim_state(self, device_id: str, state: dict) -> None:
        """Zustand des Batterie-Simulators (siehe device_worker.battsim_state).
        Ausgang/Freigabe als 0/1, None solange das Geraet nichts gemeldet hat."""
        def _flag(value):
            return None if value is None else int(bool(value))

        fields: dict = {
            "status": state.get("status_name"),
            "output": _flag(state.get("output_on")),
            "remote": int(bool(state.get("remote"))),
            "stack_voltage": state.get("stack_voltage"),
            "voltage_limit": state.get("voltage_limit"),
            # nur neue Firmware (0x121), sonst None
            "fail_reason": state.get("fail_reason_name") or None,
            "controller": _flag(state.get("controller_on")),
            "supply_current": state.get("supply_current"),
            "fw_version": state.get("fw_version"),
            "foreign_sender": int(bool(state.get("foreign_sender"))),
        }
        for cell in state.get("cells", []):
            n = cell["index"]
            fields[f"cell{n}_voltage"] = cell.get("voltage")
            fields[f"cell{n}_setpoint"] = cell.get("setpoint")
            fields[f"cell{n}_on"] = _flag(cell.get("enabled"))
            fields[f"cell{n}_status"] = cell.get("status_name") or None
        self._write(device_id, **fields)

    @Slot(str, object)
    def on_dmm_state(self, device_id: str, state: dict) -> None:
        """Multimeter (1.0.14): nur das Feld der aktuellen Messgroesse traegt einen Wert, die uebrigen sind leer --
        sonst stuende neben einem Widerstand noch die Spannung von vorhin."""
        fields: dict = {key: None for key in DMM_SIGNAL_FIELDS}
        fields[state["quantity"]] = state.get("value")
        auto = state.get("range_auto")
        self._write(device_id, **fields, function=state["function"], overload=int(bool(state.get("overload"))),
                    range=state.get("range"), range_auto=None if auto is None else int(bool(auto)),
                    speed=state.get("speed"), model=state.get("model"))

    # -- Sperrzustand --------------------------------------------------------

    @Slot(str)
    def on_safety_state_changed(self, state: str) -> None:
        with self._lock:
            self._safety_state = state

    def set_test_running(self, running: bool) -> None:
        """Wird von MainWindow gesetzt, NICHT von DeviceWorker.

        device_worker.set_test_running() ist trotz des gleichen Namens etwas
        anderes: es pausiert nur die PicoScope-Reconnect-Probe und weiss
        nichts ueber den Testablauf als solchen. Massgeblich ist der
        TestRunner im GUI-Thread (siehe main_window._on_run_requested und
        das run_finished/run_stopped/step_failed-Tripel).
        """
        with self._lock:
            self._test_running = bool(running)

    def _lock_state(self) -> str:
        """Abgeleiteter Sperrzustand, Rangfolge tripped > running > free.

        Nur unter gehaltenem Lock aufrufen -- er wird zusammen mit den
        Messwerten in EINEM Schnappschuss ausgeliefert, damit eine Anfrage
        nie einen zerrissenen Zustand sieht (Werte von vor einem Trip mit
        lock:"free" von danach).

        Der schreibende Endpoint antwortet bei != "free" mit HTTP 409 --
        UND der GUI-Thread-Slot (main_window._on_share_action) prueft
        unmittelbar vor dem Dispatch erneut self._safety.is_tripped() /
        self._test_runner.is_running(): der Schnappschuss darf zwischen
        Pruefung und Ausfuehrung veraltet sein (TOCTOU). ALLE AUS ist die
        einzige Schreib-Aktion, die davon ausgenommen ist.
        """
        if self._safety_state == "tripped":
            return "safety_tripped"
        if self._test_running:
            return "test_running"
        return "free"

    # -- Fernsteuerung: Hauptschalter und Grenzwerte --------------------------

    def set_remote_control(self, active: bool, duration_s: float = 0.0) -> None:
        """Schaltet die Fernsteuerung fuer `duration_s` Sekunden frei bzw. sofort
        ab. Nur aus dem GUI-Thread aufrufen.

        Beim App-Start ist die Fernsteuerung IMMER aus -- der Zustand wird nicht
        in settings.json abgelegt. Wer sie einschaltet, gibt bewusst ein
        Zeitfenster her (siehe control_timeout_min), keine Dauerfreigabe.
        """
        with self._lock:
            self._remote_until = time.monotonic() + max(0.0, duration_s) if active else 0.0

    def remote_remaining_s(self) -> float:
        """Restdauer der Freigabe in Sekunden (0 = aus oder abgelaufen)."""
        with self._lock:
            return max(0.0, self._remote_until - time.monotonic())

    def remote_active(self) -> bool:
        return self.remote_remaining_s() > 0.0

    @Slot(dict)
    def set_safety_limits(self, limits: dict) -> None:
        with self._lock:
            self._safety_limits = copy.deepcopy(limits)

    # -- Freigabekonfiguration -----------------------------------------------

    @Slot(dict)
    def set_share_config(self, config: dict) -> None:
        with self._lock:
            self._share = copy.deepcopy(config)

    # -- Uebersetzte Feldnamen -----------------------------------------------

    def refresh_labels(self) -> None:
        """Rendert alle Feld-Anzeigenamen im GUI-Thread vor.

        An Translator.language_changed zu haengen (siehe main_window.
        _wire_share). Der Server-Thread darf tr() nicht selbst aufrufen,
        weil Translator ein QObject ist.
        """
        labels = {key: tr(name) for key, (name, _unit) in FIELD_DEFS.items()}
        with self._lock:
            self._labels = labels

    # -- Lesen (Server-Thread!) ----------------------------------------------

    def snapshot(self, device_ids: list[str] | None = None) -> dict:
        """Tiefkopierter Gesamtzustand fuer EINE HTTP-Anfrage.

        Die einzige Methode, die der Server-Thread aufrufen darf (neben
        share_config()). device_ids=None liefert alle bekannten Geraete;
        gefiltert wird NICHT hier, sondern in share_api -- dieses Modul
        kennt die Freigaberegeln absichtlich nicht, es reicht sie nur
        zusammen mit den Werten heraus.
        """
        now = time.monotonic()
        with self._lock:
            ids = list(self._devices) if device_ids is None else device_ids
            devices = {d: copy.deepcopy(self._devices[d]) for d in ids if d in self._devices}
            share = copy.deepcopy(self._share)
            labels = dict(self._labels)
            lock = self._lock_state()
            safety_state = self._safety_state
            test_running = self._test_running
            remaining = max(0.0, self._remote_until - now)
            safety_limits = copy.deepcopy(self._safety_limits)
            partner = copy.deepcopy(self._partner)
            partner_ip = self._partner_ip
            colors = dict(self._colors)
        if partner:
            partner["age_s"] = round(now - partner.pop("received", now), 3)
        # Ausserhalb des Locks: reine Rechnung auf der bereits geloesten Kopie.
        for entry in devices.values():
            age = now - entry.pop("ts")
            entry["age_s"] = round(age, 3)
            # Oszilloskope/J-Link melden nur Aenderungen -- ihr Stand gilt, bis ein neuer kommt (1.0.1, PI-67 a)
            kind = entry.get("kind")
            entry["stale"] = age > kind_stale_timeout_s(kind) and kind not in STATE_ONLY_KINDS
        return {
            "devices": devices,
            "share": share,
            "labels": labels,
            "lock": lock,
            "safety": safety_state,
            "test_running": test_running,
            "remote": {"active": remaining > 0.0, "remaining_s": round(remaining, 1)},
            "safety_limits": safety_limits,
            # Belegungen durch den Verbund-Partner (PI-25 a), ohne die geheime Belegungs-ID
            "leases": {device_id: {"holder": lease.holder_name(), "run": lease.run}
                       for device_id, lease in self.leases.snapshot().items()},
            # Verbund-Partner (PI-32 a), {} ohne Verbindung
            "partner": partner,
            "partner_ip": partner_ip,
            "colors": colors,
            # Laufender Ablauf wartet auf Bestaetigung/"Warten seit" (PI-71 a) bzw. Freigabe (PI-74 a), sonst None
            "run_waiting": self.runs.current_waiting(),
            # Letzte Schaltung je Geraet und Aktion (PI-77 a): {device_id: {action: {"age_s", "source"}}}
            "last_switch": self.switch_log.ages() if self.switch_log is not None else {},
        }

    def share_config(self) -> dict:
        """Nur die Freigabekonfiguration (Server-Thread), ohne die Messwerte
        zu kopieren -- fuer Anfragen, die gar keine Werte brauchen."""
        with self._lock:
            return copy.deepcopy(self._share)
