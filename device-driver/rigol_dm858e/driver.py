"""Rigol DM858E / DM858 (Tischmultimeter, 5 1/2 Stellen) -- SCPI über VISA.

Grundlage: RIGOL "DM858 Series Programming Guide" (PDF in diesem Ordner). Verbindung über pyvisa:

- LAN (empfohlen): VXI-11, Ressource ``TCPIP0::<ip>::inst0::INSTR``, mit dem reinen
  Python-Backend pyvisa-py (kein NI-VISA nötig, auch nicht in der .exe).
- USB (USB-TMC, Buchse hinten): nur mit installiertem VISA (NI-VISA, ``@ivi``) und voller VISA-Adresse.

Der Treiber ist synchron und blockierend; der DeviceWorker ruft ihn je Gerät aus einem eigenen Thread
auf, denn eine Messung dauert je nach Funktion und Integrationszeit bis zu einigen Sekunden.

STAND 1.0.14: nur gegen mock.SimulatedInstrument geprüft, NICHT an einem echten Gerät. Offene Punkte
stehen in README.md.
"""
from __future__ import annotations

import ipaddress
import math
import re
from dataclasses import dataclass

KIND = "dmm"
SIM_RESOURCE = "SIM"
SIM_DEVICE_ID = f"{KIND}:SIM"

DEFAULT_TIMEOUT_S = 3.0
# READ? wartet auf das Ende der Messung (grosse Kapazitaeten und langsame Integration dauern am laengsten).
READ_TIMEOUT_S = 10.0
# Frische-Grenze fuer Testablauf/Freigabe (field_catalog.KIND_STALE_TIMEOUT_S): laenger als eine
# haengende Messung, damit erst die Trennung und nicht schon eine langsame Messung als Ausfall gilt.
STALE_TIMEOUT_S = 12.0
# Messwert bei Ueberlauf bzw. ohne Daten: 9.9E+37 (Programming Guide)
OVERLOAD_LIMIT = 9.0e36


class DM858Error(RuntimeError):
    """Verbindung oder Gerät gestört (Verbindung gilt als tot)."""


class DM858ValueError(DM858Error):
    """Gerät oder Treiber hat einen Wert/Befehl abgelehnt, die Verbindung lebt noch."""


@dataclass(frozen=True)
class Function:
    code: str              # Kurzname in LabControl
    label: str             # deutscher Anzeigename (Uebersetzungsschluessel)
    scpi: str              # Parameter von [SENSe:]FUNCtion
    quantity: str          # Messgroesse, siehe QUANTITIES
    unit: str              # Einheit, in der das Geraet den Wert liefert
    range_cmd: str = ""    # Wurzel von :RANGe / :RANGe:AUTO, "" = kein Bereich
    ranges: tuple[float, ...] = ()
    range_unit: str = ""
    nplc_cmd: str = ""     # "" = keine Integrationszeit


_VOLT_AC = (0.1, 1.0, 10.0, 100.0, 750.0)
# Strom und Kapazitaet: der letzte Bereich haengt am Modell, siehe ranges_for()
_CURR = (100e-6, 1e-3, 10e-3, 100e-3, 1.0)
_RES = (100.0, 1e3, 10e3, 100e3, 1e6, 10e6, 100e6)
_CAP = (1e-9, 10e-9, 100e-9, 1e-6, 10e-6, 100e-6, 1e-3)

FUNCTIONS: dict[str, Function] = {f.code: f for f in (
    Function("DCV", "Gleichspannung", "VOLT:DC", "voltage", "V", "VOLT:DC:RANG",
             (0.1, 1.0, 10.0, 100.0, 1000.0), "V", "VOLT:DC:NPLC"),
    Function("ACV", "Wechselspannung", "VOLT:AC", "voltage", "V", "VOLT:AC:RANG", _VOLT_AC, "V"),
    Function("DCI", "Gleichstrom", "CURR:DC", "current", "A", "CURR:DC:RANG", _CURR, "A", "CURR:DC:NPLC"),
    Function("ACI", "Wechselstrom", "CURR:AC", "current", "A", "CURR:AC:RANG", _CURR, "A"),
    Function("RES", "Widerstand (2-Draht)", "RES", "resistance", "Ω", "RES:RANG", _RES, "Ω", "RES:NPLC"),
    Function("FRES", "Widerstand (4-Draht)", "FRES", "resistance", "Ω", "FRES:RANG", _RES, "Ω", "FRES:NPLC"),
    Function("CAP", "Kapazität", "CAP", "capacitance", "F", "CAP:RANG", _CAP, "F"),
    # Bereich von Frequenz und Periode = Spannungsbereich des Eingangs
    Function("FREQ", "Frequenz", "FREQ", "frequency", "Hz", "FREQ:VOLT:RANG", _VOLT_AC, "V"),
    Function("PER", "Periodendauer", "PER", "period", "s", "PER:VOLT:RANG", _VOLT_AC, "V"),
    Function("CONT", "Durchgang", "CONT", "resistance", "Ω"),
    Function("DIOD", "Diode", "DIOD", "voltage", "V"),
    Function("TEMP", "Temperatur", "TEMP", "temperature", "°C"),
)}

# Messgroesse -> (Anzeigename, Einheit in LabControl, Faktor zur Einheit des Geraets). Je Messgroesse EINE
# feste Einheit fuer Verlauf, Aufzeichnung, Pruefung und Fernsteuerung; F und s in nF und ms, damit Grenzen
# im Testablauf ohne viele Nullen eingebbar sind.
QUANTITIES: dict[str, tuple[str, str, float]] = {
    "voltage": ("Spannung", "V", 1.0),
    "current": ("Strom", "A", 1.0),
    "resistance": ("Widerstand", "Ω", 1.0),
    "frequency": ("Frequenz", "Hz", 1.0),
    "period": ("Periodendauer", "ms", 1e3),
    "capacitance": ("Kapazität", "nF", 1e9),
    "temperature": ("Temperatur", "°C", 1.0),
}

# Integrationszeit (Programming Guide): nur DCV, DCI, RES, FRES
SPEEDS: dict[str, float] = {"fast": 0.4, "medium": 5.0, "slow": 20.0}
SPEED_LABELS = {"fast": "Schnell", "medium": "Mittel", "slow": "Langsam"}

# FUNC? liefert die Kurzform in Anfuehrungszeichen, DC ohne Zusatz ("VOLT", "CURR")
_FUNCTION_BY_REPLY = {**{f.scpi: f.code for f in FUNCTIONS.values()}, "VOLT": "DCV", "CURR": "DCI"}


@dataclass(frozen=True)
class IdnInfo:
    vendor: str
    model: str
    serial: str
    firmware: str


@dataclass(frozen=True)
class Reading:
    """Ein Messwert. value ist in der Einheit aus QUANTITIES und None bei Ueberlauf."""
    function: str
    value: float | None
    overload: bool = False

    @property
    def quantity(self) -> str:
        return FUNCTIONS[self.function].quantity

    @property
    def unit(self) -> str:
        return QUANTITIES[self.quantity][1]


def ranges_for(code: str, model: str) -> tuple[float, ...]:
    """Messbereiche einer Funktion: das DM858E endet bei 3 A und 1 mF, das DM858 bei 10 A und 10 mF."""
    ranges = FUNCTIONS[code].ranges
    is_e = model.upper().endswith("E")
    if code in ("DCI", "ACI"):
        return ranges + ((3.0,) if is_e else (10.0,))
    if code == "CAP" and not is_e:
        return ranges + (10e-3,)
    return ranges


# -- Adressen und Geraete-IDs (wie unit_mso1000hd) ---------------------------------------


def normalize_resource(address: str) -> str:
    """Eingabe -> VISA-Ressource: IP/Hostname wird VXI-11, eine volle VISA-Adresse bleibt."""
    text = address.strip()
    if not text:
        raise ValueError("Leere Adresse")
    if text.upper() == SIM_RESOURCE:
        return SIM_RESOURCE
    if "::" in text:
        return text
    return f"TCPIP0::{text}::inst0::INSTR"


def device_id_for(resource: str) -> str:
    """Stabile Kennung: im LAN die Adresse, bei USB die Seriennummer aus der VISA-Adresse."""
    if resource == SIM_RESOURCE:
        return SIM_DEVICE_ID
    parts = resource.split("::")
    head = parts[0].upper()
    if head.startswith("TCPIP") and len(parts) >= 2:
        return f"{KIND}:{parts[1]}"
    if head.startswith("USB") and len(parts) >= 4:
        return f"{KIND}:{parts[3]}"
    return f"{KIND}:{resource.replace('::', '_')}"


def is_valid_address(address: str) -> bool:
    text = address.strip()
    if not text:
        return False
    if "::" in text or text.upper() == SIM_RESOURCE:
        return True
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", text))


# -- Transport ----------------------------------------------------------------------------


class VisaTransport:
    """Duenne Huelle um eine pyvisa-Ressource; jeder Fehler wird zu DM858Error."""

    def __init__(self, resource: str, timeout_s: float = DEFAULT_TIMEOUT_S) -> None:
        try:
            import pyvisa
        except ImportError as exc:  # pragma: no cover -- requirements.txt
            raise DM858Error("pyvisa ist nicht installiert (requirements.txt).") from exc
        self._res = None
        backend = "@py" if resource.upper().startswith("TCPIP") else "@ivi"
        try:
            self._res = pyvisa.ResourceManager(backend).open_resource(
                resource, open_timeout=int(timeout_s * 1000))
            self._res.timeout = int(timeout_s * 1000)
            self._res.read_termination = "\n"
            self._res.write_termination = "\n"
        except Exception as exc:  # noqa: BLE001 -- pyvisa-, OS- und Backend-Fehler
            self.close()
            raise DM858Error(f"{resource} lässt sich nicht öffnen: {exc}") from exc

    def set_timeout(self, seconds: float) -> None:
        try:
            self._res.timeout = int(seconds * 1000)
        except Exception as exc:  # noqa: BLE001
            raise DM858Error(f"Timeout nicht setzbar: {exc}") from exc

    def write(self, command: str) -> None:
        try:
            self._res.write(command)
        except Exception as exc:  # noqa: BLE001
            raise DM858Error(f"Senden von {command!r} gescheitert: {exc}") from exc

    def read_line(self) -> str:
        try:
            return self._res.read().strip()
        except Exception as exc:  # noqa: BLE001
            raise DM858Error(f"Lesen gescheitert: {exc}") from exc

    def close(self) -> None:
        """Nur die eigene Verbindung, NICHT den ResourceManager: pyvisa fuehrt je Backend einen einzigen,
        sein close() trennte auch die Oszilloskope (siehe unit_mso1000hd)."""
        res, self._res = self._res, None
        if res is not None:
            try:
                res.close()
            except Exception:  # noqa: BLE001 -- Aufraeumen darf nie scheitern
                pass


# -- Geraet -------------------------------------------------------------------------------


class DM858:
    """Ein DM858/DM858E. ``transport``: write/read_line/set_timeout/close (VisaTransport oder Simulator)."""

    def __init__(self, transport) -> None:
        self._t = transport
        self._idn: IdnInfo | None = None

    @classmethod
    def open(cls, resource: str, timeout_s: float = DEFAULT_TIMEOUT_S) -> "DM858":
        if resource == SIM_RESOURCE:
            from rigol_dm858e.mock import SimulatedInstrument
            return cls(SimulatedInstrument())
        return cls(VisaTransport(resource, timeout_s))

    @classmethod
    def connect(cls, resource: str, timeout_s: float = DEFAULT_TIMEOUT_S) -> "DM858":
        """Oeffnen, Kennung pruefen, Trigger vorbereiten. Ein fremdes Geraet bekommt nur *IDN?."""
        dmm = cls.open(resource, timeout_s)
        try:
            dmm.idn()
            dmm.prepare()
        except BaseException:
            dmm.close()
            raise
        return dmm

    def close(self) -> None:
        self._t.close()

    def __enter__(self) -> "DM858":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    # -- Grundbausteine -------------------------------------------------------------------

    def query(self, command: str) -> str:
        self._t.write(command)
        return self._t.read_line()

    def _query_float(self, command: str) -> float:
        text = self.query(command)
        try:
            value = float(text.split(",")[0])
        except ValueError as exc:
            raise DM858Error(f"{command}: Antwort {text!r} ist keine Zahl") from exc
        if math.isnan(value):
            raise DM858Error(f"{command}: Antwort {text!r} ist keine Zahl")
        return value

    def pop_error(self) -> tuple[int, str]:
        """Aeltester Eintrag der Fehlerliste, (0, ...) = keiner."""
        text = self.query("SYST:ERR?")
        match = re.match(r'\s*([+-]?\d+)\s*,?\s*"?(.*?)"?\s*$', text)
        if not match:
            raise DM858Error(f"SYST:ERR?: Antwort {text!r} nicht verstanden")
        return int(match.group(1)), match.group(2)

    def _set(self, *commands: str) -> None:
        """Einstellen und nachfragen, ob das Geraet es angenommen hat."""
        self._t.write("*CLS")   # alte Eintraege gehoeren nicht zu diesen Befehlen
        for command in commands:
            self._t.write(command)
        code, message = self.pop_error()
        if code:
            raise DM858ValueError(f"Multimeter lehnt {commands[-1]} ab: {code} {message}")

    # -- Kennung --------------------------------------------------------------------------

    def idn(self) -> IdnInfo:
        if self._idn is None:
            text = self.query("*IDN?")
            parts = [p.strip() for p in text.split(",")]
            if len(parts) < 4 or "RIGOL" not in parts[0].upper() or not parts[1].upper().startswith("DM858"):
                raise DM858Error(f"Kein Rigol DM858/DM858E: {text!r}")
            self._idn = IdnInfo(*parts[:4])
        return self._idn

    def identify(self) -> str:
        """Kennung fuer die Messmittel-Liste (instruments.parse_idn)."""
        info = self.idn()
        return ",".join((info.vendor, info.model, info.serial, info.firmware))

    @property
    def model(self) -> str:
        return self.idn().model

    # -- Einstellen -----------------------------------------------------------------------

    def prepare(self) -> None:
        """READ? soll genau EINE sofort ausgeloeste Messung liefern. Funktion und Bereich bleiben."""
        self._set("ABOR", "TRIG:SOUR IMM", "TRIG:COUN 1", "SAMP:COUN 1")

    def get_function(self) -> str:
        text = self.query("FUNC?")
        code = _FUNCTION_BY_REPLY.get(text.strip().strip('"').upper())
        if code is None:
            raise DM858Error(f"FUNC?: unbekannte Messfunktion {text!r}")
        return code

    def set_function(self, code: str) -> None:
        if code not in FUNCTIONS:
            raise DM858ValueError(f"Unbekannte Messfunktion {code!r}")
        self._set(f'FUNC "{FUNCTIONS[code].scpi}"')

    def ranges(self, code: str) -> tuple[float, ...]:
        return ranges_for(code, self.model)

    def get_range(self, code: str) -> tuple[float | None, bool | None]:
        """(Bereich, Automatik) der Funktion; (None, None) ohne Bereich."""
        root = FUNCTIONS[code].range_cmd
        if not root:
            return None, None
        auto = self.query(f"{root}:AUTO?").strip().upper() in ("1", "ON", "+1")
        return self._query_float(f"{root}?"), auto

    def set_range_auto(self, code: str) -> None:
        root = FUNCTIONS[code].range_cmd
        if not root:
            raise DM858ValueError(f"{FUNCTIONS[code].label} hat keinen einstellbaren Messbereich")
        self._set(f"{root}:AUTO ON")

    def set_range_index(self, code: str, index: int) -> None:
        """Fester Bereich nach Stufe (1 = kleinster); schaltet die Automatik am Geraet aus."""
        ranges = self.ranges(code)
        if not ranges:
            raise DM858ValueError(f"{FUNCTIONS[code].label} hat keinen einstellbaren Messbereich")
        if not 1 <= index <= len(ranges):
            raise DM858ValueError(f"{FUNCTIONS[code].label} hat die Messbereiche 1 bis {len(ranges)}, "
                                  f"nicht {index}")
        self._set(f"{FUNCTIONS[code].range_cmd} {ranges[index - 1]:G}")

    def get_speed(self, code: str) -> str | None:
        cmd = FUNCTIONS[code].nplc_cmd
        if not cmd:
            return None
        nplc = self._query_float(f"{cmd}?")
        return min(SPEEDS, key=lambda name: abs(SPEEDS[name] - nplc))

    def set_speed(self, code: str, speed: str) -> None:
        cmd = FUNCTIONS[code].nplc_cmd
        if speed not in SPEEDS:
            raise DM858ValueError(f"Unbekannte Messgeschwindigkeit {speed!r}")
        if not cmd:
            raise DM858ValueError(f"{FUNCTIONS[code].label} hat keine einstellbare Messgeschwindigkeit")
        self._set(f"{cmd} {SPEEDS[speed]:g}")

    # -- Messen --------------------------------------------------------------------------

    def read(self) -> Reading:
        """Neue Messung ausloesen und auf den Wert warten. Wird waehrenddessen am Geraet umgeschaltet, ist
        unklar, wozu der Wert gehoert -- dann noch einmal messen."""
        code = self.get_function()
        for _attempt in range(3):
            self._t.set_timeout(READ_TIMEOUT_S)
            try:
                value = self._query_float("READ?")
            finally:
                self._t.set_timeout(DEFAULT_TIMEOUT_S)
            temperature_unit = self.query("UNIT:TEMP?").strip().upper() if code == "TEMP" else "C"
            after = self.get_function()
            if after == code:
                return self._reading(code, value, temperature_unit)
            code = after
        raise DM858ValueError("Messfunktion wurde während der Messung umgeschaltet")

    @staticmethod
    def _reading(code: str, value: float, temperature_unit: str) -> Reading:
        if abs(value) >= OVERLOAD_LIMIT:
            return Reading(code, None, True)
        if temperature_unit.startswith("F"):
            value = (value - 32.0) / 1.8
        elif temperature_unit.startswith("K"):
            value -= 273.15
        return Reading(code, value * QUANTITIES[FUNCTIONS[code].quantity][2])

    def read_quantity(self, quantity: str) -> float:
        """Messwert, wenn das Geraet gerade diese Messgroesse misst -- sonst DM858ValueError. So prueft ein
        Testablauf nie Ohm gegen eine Spannungsgrenze, nur weil am Geraet jemand umgeschaltet hat."""
        reading = self.read()
        if reading.quantity != quantity:
            raise DM858ValueError(f"Multimeter misst {FUNCTIONS[reading.function].label}, "
                                  f"nicht {QUANTITIES[quantity][0]}")
        if reading.value is None:
            raise DM858ValueError("Messbereich überschritten oder Eingang offen (Überlauf)")
        return reading.value

    def state(self) -> dict:
        """Messwert und Einstellungen fuer Kachel, Freigabe und Verlauf (DeviceWorker.dmm_state)."""
        reading = self.read()
        code = reading.function
        range_, auto = self.get_range(code)
        return {
            "model": self.model, "function": code, "quantity": reading.quantity, "unit": reading.unit,
            "value": reading.value, "overload": reading.overload,
            "range": range_, "range_auto": auto, "speed": self.get_speed(code),
        }


# -- Aktionen (Kachel, Testablauf, Fernsteuerung) -------------------------------------------

FUNCTION_ACTIONS: dict[str, str] = {f"DMM_{code}": code for code in FUNCTIONS}
SPEED_ACTIONS: dict[str, str] = {f"DMM_SPEED_{name.upper()}": name for name in SPEEDS}
READ_ACTIONS: dict[str, str] = {
    "DMM_READ_V": "voltage", "DMM_READ_A": "current", "DMM_READ_OHM": "resistance",
    "DMM_READ_HZ": "frequency", "DMM_READ_MS": "period", "DMM_READ_NF": "capacitance",
    "DMM_READ_C": "temperature",
}
RANGE_AUTO_ACTION = "DMM_RANGE_AUTO"
RANGE_ACTION = "DMM_RANGE"
MAX_RANGE_INDEX = 8   # CAP am DM858
ACTION_LABELS: dict[str, str] = {
    **{action: f"{FUNCTIONS[code].label} messen" for action, code in FUNCTION_ACTIONS.items()},
    RANGE_AUTO_ACTION: "Messbereich automatisch",
    RANGE_ACTION: "Messbereich fest (Stufe, 1 = kleinster)",
    **{action: f"Messgeschwindigkeit {SPEED_LABELS[name]}" for action, name in SPEED_ACTIONS.items()},
    **{action: f"{QUANTITIES[quantity][0]} lesen" for action, quantity in READ_ACTIONS.items()},
}


def run_action(dmm: DM858, action: str, value: float = 0.0) -> float:
    """DMM_*-Aktion ausfuehren. Lese-Aktionen liefern den Messwert, alle anderen 0."""
    if action in READ_ACTIONS:
        return dmm.read_quantity(READ_ACTIONS[action])
    if action in FUNCTION_ACTIONS:
        dmm.set_function(FUNCTION_ACTIONS[action])
    elif action in SPEED_ACTIONS:
        dmm.set_speed(dmm.get_function(), SPEED_ACTIONS[action])
    elif action == RANGE_AUTO_ACTION:
        dmm.set_range_auto(dmm.get_function())
    elif action == RANGE_ACTION:
        dmm.set_range_index(dmm.get_function(), int(round(value)))
    else:
        raise DM858ValueError(f"Unbekannte Aktion {action!r} für Multimeter")
    return 0.0


# -- Anzeige ---------------------------------------------------------------------------------

_PREFIXES = ((1e9, "G"), (1e6, "M"), (1e3, "k"), (1.0, ""), (1e-3, "m"), (1e-6, "µ"), (1e-9, "n"), (1e-12, "p"))


def format_si(value: float, unit: str, digits: int = 6) -> str:
    """0.001234 A -> "1.234 mA". Temperatur und Ausgangswert 0 ohne Vorsatz."""
    if unit == "°C":
        return f"{value:.2f} {unit}"
    if value == 0:
        return f"0 {unit}"
    # nach dem Runden waehlen, sonst wird 0,9999999 V zu "1000 mV"
    size = abs(float(f"{value:.{digits}g}"))
    factor, prefix = next((p for p in _PREFIXES if size >= p[0]), _PREFIXES[-1])
    return f"{value / factor:.{digits}g} {prefix}{unit}"


def format_value(quantity: str, value: float) -> str:
    """Wert in LabControl-Einheit (QUANTITIES) -> Anzeige mit passendem Vorsatz."""
    _name, unit, factor = QUANTITIES[quantity]
    base = {"capacitance": "F", "period": "s"}.get(quantity, unit)
    return format_si(value / factor, base)


def format_range(code: str, value: float) -> str:
    return format_si(value, FUNCTIONS[code].range_unit, 3)
