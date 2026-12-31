"""Simuliertes DM858E auf SCPI-Ebene: der echte Treiber (driver.py) laeuft unveraendert darueber.

Nachgebildet nach dem Programming Guide, nicht nach einem echten Geraet: Kurzformen in FUNC?,
9.9E+37 bei Ueberlauf, Fehlerliste mit SYST:ERR?, je Funktion eigener Bereich und eigene Integrationszeit.
"""
from __future__ import annotations

import math

from rigol_dm858e.driver import FUNCTIONS, SPEEDS, DM858Error, ranges_for

SIM_MODEL = "DM858E"
SIM_SERIAL = "SIM0000000"
SIM_FIRMWARE = "00.00.00.SIM"

_REPLY = {"VOLT:DC": "VOLT", "CURR:DC": "CURR"}


class SimulatedInstrument:
    """write/read_line/set_timeout/close wie VisaTransport.

    Fuer Pruefungen: ``values`` (Wert je Funktion in Geraeteeinheit), ``noise``, ``fail`` (naechster Zugriff
    scheitert wie eine getrennte Verbindung), ``temperature_unit``, ``on_read`` (Aufruf waehrend READ?),
    ``log`` (alle empfangenen Befehle)."""

    def __init__(self, model: str = SIM_MODEL) -> None:
        self.model = model
        self.idn = f"RIGOL TECHNOLOGIES,{model},{SIM_SERIAL},{SIM_FIRMWARE}"
        self.values = {"DCV": 5.0, "ACV": 1.0, "DCI": 0.1, "ACI": 0.05, "RES": 1000.0, "FRES": 1000.0,
                       "CAP": 100e-9, "FREQ": 1000.0, "PER": 1e-3, "CONT": 0.5, "DIOD": 0.6, "TEMP": 23.0}
        self.noise = 2e-5
        self.fail = False
        self.temperature_unit = "C"
        self.on_read = None
        self.log: list[str] = []
        self.closed = False
        self._function = "DCV"
        self._auto = {code: True for code, f in FUNCTIONS.items() if f.range_cmd}
        self._range = {code: f.ranges[-1] for code, f in FUNCTIONS.items() if f.range_cmd}
        self._nplc = {code: SPEEDS["slow"] for code, f in FUNCTIONS.items() if f.nplc_cmd}
        self._errors: list[tuple[int, str]] = []
        self._replies: list[str] = []
        self._count = 0

    # -- Transport -------------------------------------------------------------------------

    def set_timeout(self, seconds: float) -> None:
        pass

    def close(self) -> None:
        self.closed = True

    def write(self, command: str) -> None:
        if self.fail or self.closed:
            raise DM858Error("Simulator: Verbindung getrennt")
        self.log.append(command)
        self._execute(command.strip())

    def read_line(self) -> str:
        if self.fail or self.closed or not self._replies:
            raise DM858Error("Simulator: keine Antwort (Timeout)")
        return self._replies.pop(0)

    # -- Bedienung "am Geraet" ----------------------------------------------------------------

    def press_function(self, code: str) -> None:
        self._function = code

    # -- SCPI ------------------------------------------------------------------------------

    def _error(self, code: int, text: str) -> None:
        if len(self._errors) < 20:
            self._errors.append((code, text))

    def _execute(self, command: str) -> None:
        head, _, arg = command.partition(" ")
        head, arg = head.upper(), arg.strip()
        if head == "*IDN?":
            self._replies.append(self.idn)
        elif head == "*CLS":
            self._errors.clear()
        elif head == "SYST:ERR?":
            code, text = self._errors.pop(0) if self._errors else (0, "No error")
            self._replies.append(f'{code:+d},"{text}"')
        elif head == "ABOR" or (head, arg.upper()) in (("TRIG:SOUR", "IMM"), ("TRIG:COUN", "1"), ("SAMP:COUN", "1")):
            pass
        elif head == "FUNC?":
            scpi = FUNCTIONS[self._function].scpi
            self._replies.append(f'"{_REPLY.get(scpi, scpi)}"')
        elif head == "FUNC":
            code = next((c for c, f in FUNCTIONS.items() if f.scpi == arg.strip('"').upper()), None)
            if code is None:
                self._error(-224, "Illegal parameter value")
            else:
                self._function = code
        elif head == "UNIT:TEMP?":
            self._replies.append(self.temperature_unit)
        elif head == "READ?":
            self._replies.append(f"{self._measure():.8E}")
            if self.on_read is not None:
                self.on_read()
        elif not self._setting(head, arg):
            self._error(-113, "Undefined header")

    def _setting(self, head: str, arg: str) -> bool:
        query = head.endswith("?")
        name = head.rstrip("?")
        for code, function in FUNCTIONS.items():
            if function.range_cmd and name == function.range_cmd + ":AUTO":
                if query:
                    self._replies.append("1" if self._auto[code] else "0")
                else:
                    self._auto[code] = arg.upper() in ("ON", "1")
                return True
            if function.range_cmd and name == function.range_cmd:
                if query:
                    self._replies.append(f"{self._active_range(code):.8E}")
                elif any(math.isclose(float(arg), r) for r in ranges_for(code, self.model)):
                    self._range[code], self._auto[code] = float(arg), False
                else:
                    self._error(-224, "Illegal parameter value")
                return True
            if function.nplc_cmd and name == function.nplc_cmd:
                if query:
                    self._replies.append(f"{self._nplc[code]:.8E}")
                elif float(arg) in SPEEDS.values():
                    self._nplc[code] = float(arg)
                else:
                    self._error(-224, "Illegal parameter value")
                return True
        return False

    def _input_level(self, code: str) -> float:
        """Groesse, nach der sich der Bereich richtet (Frequenz/Periode: Eingangsspannung)."""
        return abs(self.values["ACV"] if code in ("FREQ", "PER") else self.values[code])

    def _active_range(self, code: str) -> float:
        if not self._auto[code]:
            return self._range[code]
        ranges = ranges_for(code, self.model)
        return next((r for r in ranges if self._input_level(code) <= r * 1.1), ranges[-1])

    def _measure(self) -> float:
        code = self._function
        limit = {"DIOD": 2.1, "CONT": 1000.0}.get(code, math.inf)
        if FUNCTIONS[code].range_cmd:
            limit = self._active_range(code) * 1.2
        if self._input_level(code) > limit:
            return 9.9e37
        self._count += 1
        value = self.values[code] * (1 + self.noise * math.sin(self._count * 0.7))
        if code == "TEMP" and self.temperature_unit == "F":
            return value * 1.8 + 32
        if code == "TEMP" and self.temperature_unit == "K":
            return value + 273.15
        return value
