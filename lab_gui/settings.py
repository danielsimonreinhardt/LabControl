"""Persistente App-Einstellungen (Simulationsmodus, Dark Mode, Sprache,
geraete-individuelle Sicherheits-Grenzwerte, Desktop-Benachrichtigungen,
geraete-individuelle Panel-Hintergrundfarben, Dashboard-Kachel-Reihenfolge).

Analog zu device_registry.py lokal als JSON-Datei gespeichert, damit die
Einstellung Neustarts uebersteht.
"""
from __future__ import annotations

import copy
import json
import sys

from PySide6.QtCore import QObject, Signal

from i18n import DEFAULT_LANGUAGE
from live_state import DEFAULT_DEVICE_SHARE, default_share_config
from paths import app_dir
from remote_actions import CONTROL_KINDS, OUTPUT_KINDS, SCOPE_KINDS
from safety import SAFETY_LIMIT_FIELDS, default_device_limits, device_kind

SETTINGS_PATH = app_dir() / "settings.json"

# Bindeadressen der Netzwerk-Freigabe: entweder nur dieser PC oder alle
# Schnittstellen. Mehr Auswahl waere nur mehr Gelegenheit zum Vertippen.
SHARE_BIND_LOCAL = "127.0.0.1"
SHARE_BIND_LAN = "0.0.0.0"
SHARE_BIND_CHOICES = (SHARE_BIND_LOCAL, SHARE_BIND_LAN)
# Unter 1024 braucht es unter Unix Root-Rechte und unter Windows kollidiert
# man mit Systemdiensten -- fuer eine Labor-App gibt es keinen Grund dazu.
SHARE_PORT_MIN = 1024
SHARE_PORT_MAX = 65535
# Zeitfenster des Hauptschalters "Fernsteuerung aktiv" in Minuten. Nach oben
# begrenzt, damit aus einem Zeitfenster keine Dauerfreigabe wird (der Schalter
# selbst wird nicht gespeichert, siehe live_state.LiveState.set_remote_control).
SHARE_CONTROL_TIMEOUT_MIN = 1
SHARE_CONTROL_TIMEOUT_MAX = 480


def _clamp_port(port: int) -> int:
    return max(SHARE_PORT_MIN, min(SHARE_PORT_MAX, port))


def _control_allowed(device_id: str, read: bool, control: bool) -> bool:
    """Fernsteuerung setzt Lesefreigabe voraus (ohne Sicht auf die Kachel gibt
    es kein Steuern) und geht nur fuer fernsteuerbare Geraetearten -- CAN und
    Oszilloskop nie, siehe remote_actions.CONTROL_KINDS. Wird beim Lesen der
    settings.json ebenso angewandt wie im Setter, damit eine von Hand
    editierte Datei die Regel nicht umgehen kann."""
    return bool(control) and bool(read) and device_kind(device_id) in CONTROL_KINDS


def _measure_allowed(device_id: str, read: bool, measure: bool) -> bool:
    """Erfassen ueber Netzwerk/MCP (Haekchen "Messen", Entscheidung E1 vom
    2026-09-28) setzt Lesen voraus und gibt es nur fuer Oszilloskope
    (remote_actions.SCOPE_KINDS) -- beim Laden wie im Setter angewandt."""
    return bool(measure) and bool(read) and device_kind(device_id) in SCOPE_KINDS


def _clamp_control_timeout(minutes: int) -> int:
    return max(SHARE_CONTROL_TIMEOUT_MIN, min(SHARE_CONTROL_TIMEOUT_MAX, minutes))


class Settings(QObject):
    simulation_mode_changed = Signal(bool)
    dark_mode_changed = Signal(bool)
    touch_mode_changed = Signal(bool)
    display_sleep_changed = Signal(int)   # Minuten, 0 = nie (PI-98 a)
    dashboard_compact_changed = Signal(bool)
    language_changed = Signal(str)
    safety_limits_changed = Signal(dict)
    notifications_enabled_changed = Signal(bool)
    panel_colors_enabled_changed = Signal(bool)
    hide_offline_tiles_changed = Signal(bool)
    panel_color_changed = Signal(str, object)  # device_id, color_key (str | None)
    can_configs_changed = Signal(list)  # list[dict]: interface/channel/bitrate/label/dbc_path
    restbus_configs_changed = Signal(dict)  # FT-6: {can_id: {"dbc", "messages"}}
    # Ein grobes Signal statt sechs feinen (Praezedenzfall can_configs_changed):
    # der HTTP-Server hat EINEN Lebenszyklus, sechs getrennte Neustart-Pfade
    # waeren nur fehleranfaelliger. Traegt den kompletten Freigabe-Block.
    share_config_changed = Signal(dict)
    # Adressen der SCPI-Oszilloskope (IP oder VISA-Adresse), siehe scpi_scopes.
    scpi_scopes_changed = Signal(list)
    multimeters_changed = Signal(list)   # Adressen der Multimeter (1.0.14), siehe multimeters
    fg_ports_changed = Signal(dict)   # PI-104 a: Port-Schluessel -> device_id
    # Verbund-Partner (PI-23 a, partner_link.py): kompletter Block wie share_config_changed.
    partner_config_changed = Signal(dict)
    keep_on_loss_changed = Signal(object)   # set[str], PI-68 a
    # J-Link (PI-31 a, jlink_service.py): kompletter Block
    jlink_config_changed = Signal(dict)
    # Verriegelung Netzteil/Last im Testablauf (FP-7 b): Liste der Gruppen
    interlock_groups_changed = Signal(list)
    # Anforderungsregister (FT-3): Liste der Dateien (.sdoc, .csv, .md)
    requirement_registers_changed = Signal(list)
    # Pruefling fuer UDS (FT-1, FP-12 a): kompletter Block
    dut_config_changed = Signal(dict)

    def __init__(self) -> None:
        super().__init__()
        self._data = self._load()

    @staticmethod
    def _load() -> dict:
        try:
            return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        try:
            SETTINGS_PATH.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        except OSError:
            pass  # Einstellung bleibt fuer die laufende Session gueltig, nur Persistenz betroffen

    @property
    def simulation_mode(self) -> bool:
        # Seit 0.70.0 (Review DR-3) auch in der .exe: Hobbyisten sollen LabControl ohne Geraete ausprobieren
        # koennen. Verwechslungsschutz ist der Chip "SIMULATION" oben in der Leiste (MainWindow._render_sim_chip).
        return bool(self._data.get("simulation_mode", False))

    def set_simulation_mode(self, enabled: bool) -> None:
        if enabled == self.simulation_mode:
            return
        self._data["simulation_mode"] = enabled
        self._save()
        self.simulation_mode_changed.emit(enabled)

    @property
    def dark_mode(self) -> bool:
        return bool(self._data.get("dark_mode", False))

    @property
    def touch_mode(self) -> bool | None:
        """Touch-Bedienung (touch_ui.py): True/False, None = noch nie gesetzt -> das Hauptfenster
        entscheidet nach der Bildschirmgroesse (bis 1024 x 600 an)."""
        value = self._data.get("touch_mode")
        return value if isinstance(value, bool) else None

    def set_touch_mode(self, enabled: bool) -> None:
        if enabled == self.touch_mode:
            return
        self._data["touch_mode"] = bool(enabled)
        self._save()
        self.touch_mode_changed.emit(bool(enabled))

    @property
    def display_sleep_min(self) -> int:
        """Display-Schoner (Touch-Profil, PI-98 a): Minuten ohne Bedienung bis "Display aus", 0 = nie."""
        from display_sleep import CHOICES_MIN, DEFAULT_MIN
        value = self._data.get("display_sleep_min", DEFAULT_MIN)
        return value if isinstance(value, int) and value in CHOICES_MIN else DEFAULT_MIN

    def set_display_sleep_min(self, minutes: int) -> None:
        if minutes == self.display_sleep_min:
            return
        self._data["display_sleep_min"] = int(minutes)
        self._save()
        self.display_sleep_changed.emit(int(minutes))

    @property
    def display_sleep_mode(self) -> str:
        """"dpms" (Energiesparmodus, Standard) oder "black" (nur schwarzes Bild, PI-96 c) -- nur in settings.json."""
        value = self._data.get("display_sleep_mode")
        return value if value in ("dpms", "black") else "dpms"

    @property
    def flash_tools_dir(self) -> str:
        """Werkzeug-Ordner mit tools/canflash fuer das Flashen von Geraeten am eigenen Bus (1.0.9, PI-100 a) --
        nur in settings.json. Leer: am Pi ~/nextbsw-tools (deploy_pi.ps1 -WithCanflash), sonst der neXtBSW-Ordner
        des Prueflings."""
        value = str(self._data.get("flash_tools_dir") or "").strip()
        if value:
            return value
        if sys.platform.startswith("linux"):
            return "~/nextbsw-tools"
        return str(self.dut_config.get("nextbsw_dir") or "")

    @property
    def flash_projects(self) -> dict:
        """Geraeteart -> project.yaml (relativ zum Werkzeug-Ordner) -- nur in settings.json, sonst Vorgabe aus
        device_flash.DEFAULT_PROJECTS."""
        value = self._data.get("flash_projects")
        return {str(k): str(v) for k, v in value.items()} if isinstance(value, dict) else {}

    def set_dark_mode(self, enabled: bool) -> None:
        if enabled == self.dark_mode:
            return
        self._data["dark_mode"] = enabled
        self._save()
        self.dark_mode_changed.emit(enabled)

    @property
    def dashboard_compact(self) -> bool:
        # Ohne gespeicherte Wahl kompakt (PI-21 c, 11.11.2026: "Kompakter Modus als Standard"); der Umschalter bleibt
        return bool(self._data.get("dashboard_compact", True))

    def set_dashboard_compact(self, enabled: bool) -> None:
        if enabled == self.dashboard_compact:
            return
        self._data["dashboard_compact"] = enabled
        self._save()
        self.dashboard_compact_changed.emit(enabled)

    @property
    def dashboard_detached(self) -> bool:
        """Dashboard in eigenem Fenster (siehe dashboard_window.py) -- wird beim
        Start wiederhergestellt. Kein Signal: nur MainWindow liest und schreibt."""
        return bool(self._data.get("dashboard_detached", False))

    def set_dashboard_detached(self, detached: bool) -> None:
        if detached == self.dashboard_detached:
            return
        self._data["dashboard_detached"] = detached
        self._save()

    @property
    def dashboard_window_geometry(self) -> str:
        """Position/Groesse des Dashboard-Fensters (QWidget.saveGeometry, Base64),
        damit es wieder auf dem zweiten Bildschirm aufgeht."""
        stored = self._data.get("dashboard_window_geometry")
        return stored if isinstance(stored, str) else ""

    def set_dashboard_window_geometry(self, geometry: str) -> None:
        if geometry == self.dashboard_window_geometry:
            return
        self._data["dashboard_window_geometry"] = geometry
        self._save()

    @property
    def notifications_enabled(self) -> bool:
        return bool(self._data.get("notifications_enabled", True))

    def set_notifications_enabled(self, enabled: bool) -> None:
        if enabled == self.notifications_enabled:
            return
        self._data["notifications_enabled"] = enabled
        self._save()
        self.notifications_enabled_changed.emit(enabled)

    @property
    def panel_colors_enabled(self) -> bool:
        return bool(self._data.get("panel_colors_enabled", False))

    def set_panel_colors_enabled(self, enabled: bool) -> None:
        if enabled == self.panel_colors_enabled:
            return
        self._data["panel_colors_enabled"] = enabled
        self._save()
        self.panel_colors_enabled_changed.emit(enabled)

    @property
    def hide_offline_tiles(self) -> bool:
        """Nicht verbundene Geraete in der Uebersicht ausblenden statt ausgegraut zeigen (1.0.3, Standard aus)."""
        return bool(self._data.get("hide_offline_tiles", False))

    def set_hide_offline_tiles(self, enabled: bool) -> None:
        if enabled == self.hide_offline_tiles:
            return
        self._data["hide_offline_tiles"] = enabled
        self._save()
        self.hide_offline_tiles_changed.emit(enabled)

    def panel_color(self, device_id: str) -> str | None:
        """Gespeicherte Panel-Farbe EINES Geraets (device_id), unabhaengig
        vom An/Aus-Schalter panel_colors_enabled -- siehe panel_color.py."""
        stored = self._data.get("panel_colors")
        value = stored.get(device_id) if isinstance(stored, dict) else None
        return value if isinstance(value, str) else None

    def set_panel_color(self, device_id: str, color_key: str | None) -> None:
        if color_key == self.panel_color(device_id):
            return
        stored = self._data.get("panel_colors")
        colors = dict(stored) if isinstance(stored, dict) else {}
        if color_key is None:
            colors.pop(device_id, None)
        else:
            colors[device_id] = color_key
        self._data["panel_colors"] = colors
        self._save()
        self.panel_color_changed.emit(device_id, color_key)

    @property
    def panel_order(self) -> list[str]:
        """Zuletzt per Drag&Drop gewaehlte Dashboard-Kachel-Reihenfolge
        (Liste von device_ids, links nach rechts) -- siehe dashboard.py:
        DashboardWidget.set_panel_order()/panel_order_changed. Kein
        Live-Signal wie bei panel_color: die Reihenfolge betrifft nur das
        Dashboard selbst, kein zweiter Ort (Control-Tab o.ae.) muss
        synchron gehalten werden."""
        stored = self._data.get("panel_order")
        return list(stored) if isinstance(stored, list) else []

    def set_panel_order(self, order: list[str]) -> None:
        if order == self.panel_order:
            return
        self._data["panel_order"] = list(order)
        self._save()

    @property
    def control_tile_cells(self) -> dict[str, tuple[int, int]]:
        """Feste Rasterzellen (Zeile, Spalte) der Control-Tab-Kacheln seit 0.20.1
        (siehe control_tab.ControlTab.set_tile_cells, tile_grid.place_tiles).
        Leer = alte Anordnung aus control_tile_order."""
        stored = self._data.get("control_tile_cells")
        if not isinstance(stored, dict):
            return {}
        cells: dict[str, tuple[int, int]] = {}
        for device_id, cell in stored.items():
            if isinstance(cell, list) and len(cell) == 2 and all(isinstance(v, int) and v >= 0 for v in cell):
                cells[device_id] = (cell[0], cell[1])
        return cells

    def set_control_tile_cells(self, cells: dict) -> None:
        data = {device_id: [int(row), int(col)] for device_id, (row, col) in cells.items()}
        if data == self._data.get("control_tile_cells"):
            return
        self._data["control_tile_cells"] = data
        self._save()

    @property
    def control_tile_order(self) -> list[str]:
        """Zuletzt per Drag&Drop gewaehlte Control-Tab-Kachel-Reihenfolge
        (Liste von device_ids) -- siehe control_tab.py: ControlTab.
        set_tile_order()/tile_order_changed. Kein Live-Signal, exakt
        analog zu panel_order oben (nur der Control-Tab selbst liest/
        schreibt diese Reihenfolge)."""
        stored = self._data.get("control_tile_order")
        return list(stored) if isinstance(stored, list) else []

    def set_control_tile_order(self, order: list[str]) -> None:
        if order == self.control_tile_order:
            return
        self._data["control_tile_order"] = list(order)
        self._save()

    @property
    def can_configs(self) -> list[dict]:
        """Konfigurierte CAN-Interfaces:
        [{interface, channel, bitrate, label, dbc_path}, ...].

        Anders als bei Last/Netzteil gibt es fuer CAN keine Hotplug-
        Autodiscovery (siehe can_bus/README.md) -- die Liste ist die einzige
        Quelle, welche Interfaces device_worker.py ueberhaupt verbinden soll.

        "dbc_path" ist optional (fehlt oder leerer String, wenn keine DBC-
        Datei hinterlegt ist) -- Pfad zu einer .dbc-Datei, mit der
        device_worker.DeviceWorker empfangene CAN-Frames zusaetzlich zu den
        Rohdaten in benannte, skalierte Signale decodiert (siehe
        can_bus/dbc.py, FEATURES.md Punkt 3).
        """
        stored = self._data.get("can_configs")
        return copy.deepcopy(stored) if isinstance(stored, list) else []

    def set_can_configs(self, configs: list[dict]) -> None:
        self._data["can_configs"] = copy.deepcopy(configs)
        self._save()
        self.can_configs_changed.emit(copy.deepcopy(configs))

    @property
    def scpi_scopes(self) -> list[str]:
        """Adressen der SCPI-Oszilloskope (UNI-T MSO1000HD, seit 0.21.0): IP-Adresse,
        Hostname oder vollstaendige VISA-Adresse. Keine Autodiscovery im LAN --
        wie bei CAN ist die Liste die einzige Quelle (siehe
        device-driver/unit_mso1000hd/README.md)."""
        stored = self._data.get("scpi_scopes")
        if not isinstance(stored, list):
            return []
        return [str(a).strip() for a in stored if str(a).strip()]

    @property
    def fg_ports(self) -> dict[str, str] | None:
        """CH340-Ports, an denen ein Funktionsgenerator erkannt wurde (PI-104 a, 1.0.11): Port-Schluessel
        (device_worker._port_fallback_id, z. B. "COM21" bzw. "usb-1-1.2:1.0") -> device_id. Nur diese Ports
        oeffnet die automatische Suche. None = noch nie gespeichert (MainWindow uebernimmt dann einmalig die
        bekannten Generatoren)."""
        stored = self._data.get("fg_ports")
        if not isinstance(stored, dict):
            return None
        return {str(k): str(v) for k, v in stored.items()}

    def set_fg_ports(self, ports: dict[str, str]) -> None:
        cleaned = {str(k): str(v) for k, v in ports.items() if str(k)}
        if cleaned == self.fg_ports:
            return
        self._data["fg_ports"] = cleaned
        self._save()
        self.fg_ports_changed.emit(dict(cleaned))

    def learn_fg_port(self, port_key: str, device_id: str) -> None:
        ports = dict(self.fg_ports or {})
        ports[port_key] = device_id
        self.set_fg_ports(ports)

    def forget_fg_ports(self, device_id: str) -> None:
        """Generator entfernt: seinen Port nicht mehr automatisch oeffnen (PI-106 a)."""
        ports = self.fg_ports
        if ports and device_id in ports.values():
            self.set_fg_ports({k: v for k, v in ports.items() if v != device_id})

    def set_scpi_scopes(self, addresses: list[str]) -> None:
        cleaned = [str(a).strip() for a in addresses if str(a).strip()]
        if cleaned == self.scpi_scopes:
            return
        self._data["scpi_scopes"] = cleaned
        self._save()
        self.scpi_scopes_changed.emit(list(cleaned))

    @property
    def multimeters(self) -> list[str]:
        """Adressen der Multimeter (Rigol DM858/DM858E, 1.0.14), Form und Regeln wie scpi_scopes."""
        stored = self._data.get("multimeters")
        if not isinstance(stored, list):
            return []
        return [str(a).strip() for a in stored if str(a).strip()]

    def set_multimeters(self, addresses: list[str]) -> None:
        cleaned = [str(a).strip() for a in addresses if str(a).strip()]
        if cleaned == self.multimeters:
            return
        self._data["multimeters"] = cleaned
        self._save()
        self.multimeters_changed.emit(list(cleaned))

    @property
    def battsim_voltage_limits(self) -> dict[str, float]:
        """Grenzwert je Zelle je Batterie-Simulator (device_id -> V, seit 0.22.0).
        Fehlt ein Eintrag, gilt battsim.driver.DEFAULT_VOLTAGE_LIMIT_V (4,30 V,
        Board-Entscheidung bs-grenzwert); erlaubt sind 0,1-5,0 V."""
        stored = self._data.get("battsim_voltage_limits")
        if not isinstance(stored, dict):
            return {}
        result = {}
        for device_id, volts in stored.items():
            try:
                result[str(device_id)] = min(5.0, max(0.1, float(volts)))
            except (TypeError, ValueError):
                continue
        return result

    def set_battsim_voltage_limit(self, device_id: str, volts: float) -> None:
        limits = self.battsim_voltage_limits
        limits[device_id] = min(5.0, max(0.1, float(volts)))
        self._data["battsim_voltage_limits"] = limits
        self._save()

    @property
    def language(self) -> str:
        return str(self._data.get("language", DEFAULT_LANGUAGE))

    def set_language(self, language: str) -> None:
        if language == self.language:
            return
        self._data["language"] = language
        self._save()
        self.language_changed.emit(language)

    @property
    def network_dir(self) -> str:
        """Netzlaufwerk fuer Log und Betriebsdaten (leer = nur lokal, siehe app_logging und
        data_store). Kein Signal: das Hauptfenster stellt beide direkt um."""
        return str(self._data.get("network_dir", ""))

    def set_network_dir(self, path: str) -> None:
        path = path.strip()
        if path == self.network_dir:
            return
        self._data["network_dir"] = path
        self._save()

    @property
    def safety_limits(self) -> dict:
        """Rohe, geraete-individuelle Sicherheits-Grenzwerte: device_id ->
        {field: {"enabled": bool, "value": float}} (siehe safety.py).

        Anders als bei den anderen Settings-Properties kein Deep-Merge ueber
        Defaults -- welche device_ids ueberhaupt existieren, ist erst zur
        Laufzeit bekannt (siehe device_safety_limits() fuer den Zugriff auf
        EIN konkretes, ggf. noch unbekanntes Geraet mit Default-Fallback).
        Wird unveraendert an SafetyMonitor durchgereicht.
        """
        stored = self._data.get("safety_limits")
        return copy.deepcopy(stored) if isinstance(stored, dict) else {}

    def device_safety_limits(self, device_id: str, kind: str) -> dict:
        """Grenzwerte fuer EIN Geraet, ueber die Kind-Defaults gemergt.

        Deep-Merge des gespeicherten Stands ueber die Defaults, damit
        fehlende/kaputte Eintraege (aeltere settings.json, von Hand editiert,
        oder ein Geraet ohne bisherige eigene Konfiguration) auf einen
        gueltigen Default zurueckfallen statt einen KeyError auszuloesen.
        """
        merged = default_device_limits(kind)
        stored = self._data.get("safety_limits", {})
        entry_map = stored.get(device_id) if isinstance(stored, dict) else None
        if isinstance(entry_map, dict):
            for field, entry in entry_map.items():
                if field not in merged or not isinstance(entry, dict):
                    continue
                if "enabled" in entry:
                    merged[field]["enabled"] = bool(entry["enabled"])
                if "value" in entry:
                    try:
                        merged[field]["value"] = float(entry["value"])
                    except (TypeError, ValueError):
                        pass
        return merged

    # -- Netzwerk-Freigabe (siehe live_state.py, share_server.py) -----------

    @property
    def share_config(self) -> dict:
        """Kompletter Freigabe-Block, ueber die Defaults gemergt.

        Deep-Merge statt rohem Durchreichen -- exakt aus demselben Grund wie
        bei device_safety_limits(): eine aeltere oder von Hand editierte
        settings.json darf im HTTP-Server-Thread keinen KeyError ausloesen,
        wo niemand ihn abfaengt. Fehlende/kaputte Eintraege fallen auf den
        Default zurueck.
        """
        cfg = default_share_config()
        cfg["enabled"] = bool(self._data.get("share_enabled", cfg["enabled"]))
        cfg["read_requires_token"] = bool(
            self._data.get("share_read_requires_token", cfg["read_requires_token"])
        )
        cfg["access_log"] = bool(self._data.get("share_access_log", cfg["access_log"]))
        cfg["local_bypass"] = bool(self._data.get("share_local_bypass", cfg["local_bypass"]))
        bind = self._data.get("share_bind")
        if bind in SHARE_BIND_CHOICES:
            cfg["bind"] = bind
        try:
            cfg["port"] = _clamp_port(int(self._data.get("share_port", cfg["port"])))
        except (TypeError, ValueError):
            pass
        try:
            cfg["control_timeout_min"] = _clamp_control_timeout(
                int(self._data.get("share_control_timeout_min", cfg["control_timeout_min"]))
            )
        except (TypeError, ValueError):
            pass
        token = self._data.get("share_token")
        if isinstance(token, str):
            cfg["token"] = token
        programs = self._data.get("share_programs")
        if isinstance(programs, list):
            cfg["programs"] = [
                {"name": str(p.get("name", ""))[:40], "ip": str(p.get("ip", ""))[:64],
                 "created": str(p.get("created", ""))[:32], "key_sha256": p["key_sha256"]}
                for p in programs
                if isinstance(p, dict) and isinstance(p.get("key_sha256"), str) and len(p["key_sha256"]) == 64]
        stored = self._data.get("share_devices")
        if isinstance(stored, dict):
            for device_id, entry in stored.items():
                if not isinstance(device_id, str) or not isinstance(entry, dict):
                    continue
                flags = {
                    key: bool(entry.get(key, default))
                    for key, default in DEFAULT_DEVICE_SHARE.items()
                }
                flags["control"] = _control_allowed(device_id, flags["read"], flags["control"])
                flags["measure"] = _measure_allowed(device_id, flags["read"], flags["measure"])
                cfg["devices"][device_id] = flags
        return cfg

    def _emit_share_config(self) -> None:
        self.share_config_changed.emit(self.share_config)

    def set_share_enabled(self, enabled: bool) -> None:
        if bool(enabled) == self.share_config["enabled"]:
            return
        self._data["share_enabled"] = bool(enabled)
        self._save()
        self._emit_share_config()

    def set_share_bind(self, bind: str) -> None:
        # Nur die zwei angebotenen Adressen -- die Sicherheitsentscheidung
        # "nur dieser PC" vs. "ganzes Netz" soll explizit und tippfehlerfrei
        # bleiben (im Einstellungen-Tab eine QComboBox, kein Freitext).
        if bind not in SHARE_BIND_CHOICES or bind == self.share_config["bind"]:
            return
        self._data["share_bind"] = bind
        self._save()
        self._emit_share_config()

    def set_share_port(self, port: int) -> None:
        try:
            port = _clamp_port(int(port))
        except (TypeError, ValueError):
            return
        if port == self.share_config["port"]:
            return
        self._data["share_port"] = port
        self._save()
        self._emit_share_config()

    def set_share_token(self, token: str) -> None:
        if not isinstance(token, str) or token == self.share_config["token"]:
            return
        self._data["share_token"] = token
        self._save()
        self._emit_share_config()

    def set_share_read_requires_token(self, required: bool) -> None:
        if bool(required) == self.share_config["read_requires_token"]:
            return
        self._data["share_read_requires_token"] = bool(required)
        self._save()
        self._emit_share_config()

    def set_share_local_bypass(self, enabled: bool) -> None:
        if bool(enabled) == self.share_config["local_bypass"]:
            return
        self._data["share_local_bypass"] = bool(enabled)
        self._save()
        self._emit_share_config()

    def set_share_access_log(self, enabled: bool) -> None:
        if bool(enabled) == self.share_config["access_log"]:
            return
        self._data["share_access_log"] = bool(enabled)
        self._save()
        self._emit_share_config()

    def add_share_program(self, name: str, ip: str, key_sha256: str, created: str) -> None:
        """Gekoppeltes Programm eintragen (PI-44 b); gespeichert wird nur der Fingerabdruck des Schluessels."""
        programs = [p for p in self.share_config["programs"] if p["key_sha256"] != key_sha256]
        programs.append({"name": name, "ip": ip, "created": created, "key_sha256": key_sha256})
        self._data["share_programs"] = programs
        self._save()
        self._emit_share_config()

    def remove_share_program(self, key_sha256: str) -> None:
        programs = [p for p in self.share_config["programs"] if p["key_sha256"] != key_sha256]
        if len(programs) == len(self.share_config["programs"]):
            return
        self._data["share_programs"] = programs
        self._save()
        self._emit_share_config()

    def set_share_control_timeout_min(self, minutes: int) -> None:
        try:
            minutes = _clamp_control_timeout(int(minutes))
        except (TypeError, ValueError):
            return
        if minutes == self.share_config["control_timeout_min"]:
            return
        self._data["share_control_timeout_min"] = minutes
        self._save()
        self._emit_share_config()

    # -- J-Link (PI-31 a, siehe jlink_service.py) -----------------------------

    @property
    def jlink_config(self) -> dict:
        """{"enabled", "device", "interface", "speed", "serial", "commander"}: Zielbaustein (z. B.
        "S32K144"), SWD/JTAG, Takt in kHz, Seriennummer (leer = einziger J-Link), Pfad zum Commander
        (leer = automatisch suchen)."""
        stored = self._data.get("jlink")
        stored = stored if isinstance(stored, dict) else {}

        def text(key: str, limit: int = 200) -> str:
            value = stored.get(key, "")
            return value.strip()[:limit] if isinstance(value, str) else ""
        interface = stored.get("interface") if stored.get("interface") in ("SWD", "JTAG") else "SWD"
        try:
            speed = max(5, min(50000, int(stored.get("speed", 4000))))
        except (TypeError, ValueError):
            speed = 4000
        return {"enabled": bool(stored.get("enabled", False)), "device": text("device", 60),
                "interface": interface, "speed": speed, "serial": text("serial", 20),
                "commander": text("commander", 400)}

    def set_jlink_config(self, **changes) -> None:
        current = self.jlink_config
        merged = {**current, **{k: v for k, v in changes.items() if k in current}}
        self._data["jlink"] = merged
        if self.jlink_config == current:
            return
        self._save()
        self.jlink_config_changed.emit(self.jlink_config)

    # -- Verriegelung Netzteil/Last (FP-7 b, run_session.Interlock) ------------

    @property
    def interlock_groups(self) -> list[list[str]]:
        """Gruppen von Geraete-IDs (Netzteile und Lasten), von denen im Testablauf hoechstens eines
        eingeschaltet sein darf, z. B. [["psu:HCS60", "load:48DC385B3435"]]. Nur Geraete dieses
        Rechners (FP-8 a): Verbund-IDs ("@host/...") werden verworfen."""
        stored = self._data.get("interlock_groups")
        result: list[list[str]] = []
        for group in stored if isinstance(stored, list) else []:
            if not isinstance(group, list):
                continue
            ids: list[str] = []
            for device_id in group:
                device_id = str(device_id).strip()
                if (device_id.startswith(("psu:", "load:")) and not device_id.startswith("@")
                        and device_id not in ids):
                    ids.append(device_id)
            if len(ids) >= 2:
                result.append(ids)
        return result

    def set_interlock_groups(self, groups: list) -> None:
        current = self.interlock_groups
        self._data["interlock_groups"] = [list(g) for g in groups if isinstance(g, (list, tuple))]
        if self.interlock_groups == current:
            return
        self._save()
        self.interlock_groups_changed.emit(self.interlock_groups)

    # -- Pruefling (FT-1 UDS, FP-12 a) --------------------------------------------

    DUT_SIM_ODX = "builtin:sim"

    @property
    def dut_config(self) -> dict:
        """Pruefling fuer UDS: {"name", "can_device" (z. B. "can:socketcan:can0", leer = einziges CAN-Interface),
        "odx" (Pfad zur .odx-d/.pdx von diaggen, "builtin:sim" = nachgebildetes Steuergeraet), "key" (Name der
        Schluesseldatei <gemeinsam>/keys/<key>.key), "request_id"/"response_id" (0 = aus dem ODX)}."""
        stored = self._data.get("dut")
        stored = stored if isinstance(stored, dict) else {}

        def text(key: str, limit: int = 300) -> str:
            value = stored.get(key, "")
            return value.strip()[:limit] if isinstance(value, str) else ""

        def can_id(key: str) -> int:
            try:
                value = int(stored.get(key, 0) or 0)
            except (TypeError, ValueError):
                return 0
            return value if 0 <= value <= 0x1FFFFFFF else 0
        def rate() -> float:
            try:
                value = float(stored.get("xcp_rate_hz", 10.0) or 10.0)
            except (TypeError, ValueError):
                return 10.0
            return min(max(value, 0.5), 50.0)
        return {"name": text("name", 60), "can_device": text("can_device", 120), "odx": text("odx"),
                "key": text("key", 64), "request_id": can_id("request_id"), "response_id": can_id("response_id"),
                "a2l": text("a2l"), "xcp_measure": text("xcp_measure", 4000), "xcp_rate_hz": rate(),
                # PI-54: canflash aus <nextbsw_dir>/tools/canflash, Projekt (--ecu) fuer Layout und Adressen
                "nextbsw_dir": text("nextbsw_dir"), "flash_ecu": text("flash_ecu", 80)}

    def set_dut_config(self, **changes) -> None:
        current = self.dut_config
        self._data["dut"] = {**current, **{k: v for k, v in changes.items() if k in current}}
        if self.dut_config == current:
            return
        self._save()
        self.dut_config_changed.emit(self.dut_config)

    # -- Anforderungsregister (FT-3, requirements.py) ---------------------------

    @property
    def requirement_registers(self) -> list[str]:
        """Dateien mit Anforderungen (StrictDoc .sdoc, CSV, Markdown) fuer Vervollstaendigung und Bericht."""
        stored = self._data.get("requirement_registers")
        return [str(p).strip() for p in stored if str(p).strip()] if isinstance(stored, list) else []

    def set_requirement_registers(self, paths: list) -> None:
        clean = [str(p).strip() for p in paths if str(p).strip()]
        if clean == self.requirement_registers:
            return
        self._data["requirement_registers"] = clean
        self._save()
        self.requirement_registers_changed.emit(clean)

    # -- Restbus je CAN-Interface (FT-6, can_bus/restbus.py) -------------------------

    @property
    def restbus_configs(self) -> dict:
        """{can_id: {"dbc": Pfad oder "", "messages": [...]}}"""
        stored = self._data.get("restbus")
        return {str(k): dict(v) for k, v in stored.items() if isinstance(v, dict)} if isinstance(stored, dict) else {}

    def set_restbus_config(self, can_id: str, config: dict) -> None:
        configs = self.restbus_configs
        if configs.get(can_id) == config:
            return
        configs[can_id] = dict(config)
        self._data["restbus"] = configs
        self._save()
        self.restbus_configs_changed.emit(configs)

    # -- Variante fuer den naechsten Lauf (FT-5, variants.py) -------------------

    @property
    def selected_variant(self) -> str:
        value = self._data.get("selected_variant", "")
        return value.strip()[:200] if isinstance(value, str) else ""

    def set_selected_variant(self, name: str) -> None:
        name = str(name or "").strip()[:200]
        if name == self.selected_variant:
            return
        self._data["selected_variant"] = name
        self._save()

    # -- Verbund-Partner (PI-23 a, siehe partner_link.py) ---------------------

    @property
    def partner_config(self) -> dict:
        """{"enabled", "address", "token", "name"} -- Adresse wie eingegeben (partner_client.
        normalize_url macht daraus die URL), Name leer = Rechnername des Partners."""
        def text(key: str, limit: int) -> str:
            value = self._data.get(key, "")
            return value.strip()[:limit] if isinstance(value, str) else ""
        return {
            "enabled": bool(self._data.get("partner_enabled", False)),
            "address": text("partner_address", 200),
            "token": text("partner_token", 200),
            "name": text("partner_name", 24),
        }

    def set_partner_config(self, **changes) -> None:
        current = self.partner_config
        merged = {**current, **{k: v for k, v in changes.items() if k in current}}
        merged["enabled"] = bool(merged["enabled"])
        for key in ("address", "token", "name"):
            merged[key] = str(merged[key]).strip()
        if merged == current:
            return
        for key, value in merged.items():
            self._data[f"partner_{key}"] = value
        self._save()
        self.partner_config_changed.emit(self.partner_config)

    @property
    def keep_on_loss(self) -> set[str]:
        """Geraete dieses Rechners, die NICHT abgeschaltet werden, wenn das Lebenszeichen des Verbund-Partners
        ausbleibt (PI-68 a: je Geraet, Standard abschalten). Eigener Schluessel, verbindet den Verbund nicht neu."""
        stored = self._data.get("partner_keep_on_loss")
        return {d for d in stored if isinstance(d, str)} if isinstance(stored, list) else set()

    def off_on_loss(self, device_id: str) -> bool:
        # Geraete ohne Ausgang (Multimeter) haben nichts abzuschalten
        if device_kind(device_id) in set(CONTROL_KINDS) - set(OUTPUT_KINDS):
            return False
        return device_id not in self.keep_on_loss

    def set_off_on_loss(self, device_id: str, on: bool) -> None:
        keep = self.keep_on_loss
        changed = (device_id in keep) == bool(on)
        if not changed:
            return
        if on:
            keep.discard(device_id)
        else:
            keep.add(device_id)
        self._data["partner_keep_on_loss"] = sorted(keep)
        self._save()
        self.keep_on_loss_changed.emit(self.keep_on_loss)

    def set_share_device(self, device_id: str, read: bool, control: bool, measure: bool = False) -> None:
        """Freigabe EINES Geraets. Analog zu set_panel_color geraete-individuell
        in einem Dict abgelegt (share_devices), nicht als eigener Schluessel."""
        entry = {"read": bool(read),
                 "control": _control_allowed(device_id, bool(read), bool(control)),
                 "measure": _measure_allowed(device_id, bool(read), bool(measure))}
        if self.share_config["devices"].get(device_id) == entry:
            return
        stored = self._data.get("share_devices")
        devices = dict(stored) if isinstance(stored, dict) else {}
        if entry == DEFAULT_DEVICE_SHARE:
            devices.pop(device_id, None)  # Default nicht mitschleppen
        else:
            devices[device_id] = entry
        self._data["share_devices"] = devices
        self._save()
        self._emit_share_config()

    def forget_device_settings(self, device_id: str) -> None:
        """Loescht die geraete-individuellen Einstellungen EINES Geraets
        (Sicherheits-Grenzwerte, Panel-Farbe, Netzwerk-Freigabe) -- Gegenstueck
        zu reset_device_settings() fuer den Button "Nicht verbundene Geraete
        loeschen" (siehe main_window._on_remove_offline_devices_requested).
        Meldet nur, was sich tatsaechlich geaendert hat."""
        changed_limits = changed_color = changed_share = False
        for key in ("safety_limits", "panel_colors", "share_devices"):
            stored = self._data.get(key)
            if isinstance(stored, dict) and device_id in stored:
                stored = dict(stored)
                del stored[device_id]
                self._data[key] = stored
                changed_limits |= key == "safety_limits"
                changed_color |= key == "panel_colors"
                changed_share |= key == "share_devices"
        if not (changed_limits or changed_color or changed_share):
            return
        self._save()
        if changed_limits:
            self.safety_limits_changed.emit(self.safety_limits)
        if changed_color:
            self.panel_color_changed.emit(device_id, None)
        if changed_share:
            self._emit_share_config()

    def reset_device_settings(self) -> None:
        """Loescht alle geraete-individuellen Einstellungen (Sicherheits-
        Grenzwerte + Panel-Farben) -- Teil des "Geraetezuordnung loeschen"-
        Buttons im Einstellungen-Tab (siehe settings_tab.py), zusammen mit
        DeviceRegistry.reset_all() (Labels).

        Meldet die Aenderung live fuer jedes betroffene Geraet (statt nur
        die Datei zu leeren), damit Dashboard/Control-Tab sofort wieder die
        Standardfarbe zeigen -- ueber set_panel_color(..., None) waere das
        hier NICHT passiert, da dessen "bereits gleich"-Kurzschluss (siehe
        dort) eine erneute Emission unterdrueckt haette, sobald die
        gespeicherte Farbe ohnehin schon None ist.
        """
        previous_colors = self._data.get("panel_colors")
        device_ids_with_color = list(previous_colors.keys()) if isinstance(previous_colors, dict) else []
        self._data["safety_limits"] = {}
        self._data["panel_colors"] = {}
        # Die Netzwerk-Freigabe ist ebenfalls geraete-individuell und muss
        # deshalb mit zurueckgesetzt werden -- sonst bliebe nach dem Loeschen
        # der Geraetezuordnung eine Kachel weiter nach aussen freigegeben,
        # obwohl der Button verspricht, alles Geraetebezogene zu entfernen.
        self._data["share_devices"] = {}
        self._save()
        self.safety_limits_changed.emit({})
        for device_id in device_ids_with_color:
            self.panel_color_changed.emit(device_id, None)
        self._emit_share_config()

    def set_safety_limit(self, device_id: str, field: str, enabled: bool, value: float) -> None:
        kind = device_kind(device_id)
        valid_fields = {f for f, *_ in SAFETY_LIMIT_FIELDS.get(kind, [])}
        if field not in valid_fields:
            return
        current = self.device_safety_limits(device_id, kind)
        if current[field]["enabled"] == enabled and current[field]["value"] == value:
            return
        current[field] = {"enabled": enabled, "value": value}
        all_limits = self._data.get("safety_limits")
        if not isinstance(all_limits, dict):
            all_limits = {}
        all_limits[device_id] = current
        self._data["safety_limits"] = all_limits
        self._save()
        self.safety_limits_changed.emit(copy.deepcopy(all_limits))
