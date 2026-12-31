"""Katalog der ueber die Netzwerk-Schnittstelle erlaubten Schreib-Aktionen
(Fernsteuerung, siehe share_api.py).

Bewusst Qt-frei, aus demselben Grund wie field_catalog.py: share_api laeuft im
HTTP-Server-Thread und darf kein Widget-Modul importieren. Die Aktionscodes
und Wertebereiche entsprechen testcase_model.ACTION_VALUE_RANGE (dort dieselbe
Quelle fuer den Testeditor) -- testcase_model importiert aber i18n und damit
Qt und kommt hier deshalb nicht in Frage. Gegen Auseinanderlaufen sichert
tools/check_network_share.py ab: der Abschnitt "remote" vergleicht beide
Kataloge Eintrag fuer Eintrag.

Bewusst eine ALLOWLIST und keine Weiterleitung von device_worker.
_dispatch_action: dort gibt es Aktionen, die per Netzwerk nichts verloren haben
(CAN-Frames senden, PicoScope-Messungen, Lese-Aktionen des Testablaufs).
Nicht enthalten und damit von aussen nicht ausloesbar:
  * CAN_SEND (beliebige Frames auf einem Fahrzeug-/Prueflingsbus)
  * PICO_* (Oszilloskop-Sitzungen, exklusives Handle)
  * ARB/PSU_ARB (Arbitraersignal: laeuft als Folge von Sollwerten im
    TestRunner, nicht als Einzelaktion)
  * HIL_*_READ (Werte liefert ohnehin GET /api/v1/tiles/{id})

Netzteil (seit 0.25.0): PSU_OUT_ON/PSU_OUT_OFF schalten den Ausgang wirklich (SOUT,
mit Rueckkontrolle per GOUT), die Sollwerte bleiben dabei unveraendert. PSU_CURR
setzt nur die Strombegrenzung und schaltet nichts mehr (frueher: 0 A = "aus",
Strom > 0 A = wieder "ein", siehe BUGS.md #1b).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

from battsim.driver import CELL_COUNT as BATTSIM_CELL_COUNT
from battsim.driver import MAX_CELL_VOLTAGE_V as BATTSIM_MAX_CELL_VOLTAGE_V
from fg_profiles import (FG_PARAM_ACTION_LABELS, FG_PARAM_ACTIONS, FG_PARAM_VALUE_RANGE, MAX_AMPLITUDE_V,
                         MAX_FREQUENCY_HZ, MAX_OFFSET_V, MIN_FREQUENCY_HZ)
from rigol_dm858e import driver as dmm_driver
from microhil.driver import AOUT_COUNT, AOUT_MAX_MV, OUT_COUNT, RELAY_COUNT

# Geraetearten, die ueberhaupt fernsteuerbar sind. CAN und Oszilloskop bleiben
# bewusst draussen (siehe Modul-Docstring).
CONTROL_KINDS = ("load", "psu", "hil", "fg", "battsim", "dmm")
# davon mit Ausgang ("Aus bei Verbindungsverlust"); das Multimeter misst nur
OUTPUT_KINDS = ("load", "psu", "hil", "fg", "battsim")
# Geraetearten, die sich ueber Netzwerk/MCP flashen lassen (1.0.9, device_flash.FLASHABLE_KINDS)
FLASH_KINDS = ("battsim",)
# Geraetearten mit Erfassungen ueber Netzwerk/MCP (scope_api, Haekchen "Messen").
SCOPE_KINDS = ("picoscope", "scpiscope")


@dataclass(frozen=True)
class RemoteAction:
    code: str
    label: str            # deutscher Basisname, sprachneutral wie field_catalog
    unit: str = ""
    minimum: float = 0.0
    maximum: float = 0.0
    needs_value: bool = False
    channels: int = 0     # 0 = kein Kanal; sonst gueltig sind 1..channels
    limit_field: str = ""  # zugehoeriger Sicherheits-Grenzwert (safety.py)
    # Nennwert des Geraets (GMAX), der das statische Maximum ERSETZT, sobald bekannt:
    # "max_voltage" / "max_current". Das statische Maximum ist nur der Rahmen fuer
    # ein Geraet, dessen Nennwerte (noch) nicht gemeldet wurden.
    rating_field: str = ""
    note: str = ""
    # Lese-Aktion (1.0.8, IO-131): aendert am Geraet nichts, die Antwort traegt den Istwert in "reading"
    reads: bool = False


def _a(*args, **kwargs) -> RemoteAction:
    return RemoteAction(*args, **kwargs)


_FG_PARAM_NOTES = {
    "FG_LOAD": "nur Generator im UNI-T-Oszilloskop; 1000000 = hochohmig, am Gerät ab 50 Ohm. Amplitude und Offset "
               "gelten an dieser Last (die Spannung am Ausgang ändert sich nicht)",
    "FG_FSK_RATE": "nur Generator im UNI-T-Oszilloskop; gilt für ASK und FSK",
}


REMOTE_ACTIONS: dict[str, dict[str, RemoteAction]] = {
    "load": {a.code: a for a in (
        _a("CURR", "Konstantstrom (CC) setzen", "A", 0, 40, True, limit_field="max_current"),
        _a("VOLT", "Konstantspannung (CV) setzen", "V", 0, 150, True, limit_field="max_voltage"),
        _a("RES", "Konstantwiderstand (CR) setzen", "Ohm", 0, 7500, True),
        _a("POW", "Konstantleistung (CW) setzen", "W", 0, 300, True, limit_field="max_power"),
        _a("OUT_ON", "Ausgang EIN"),
        _a("OUT_OFF", "Ausgang AUS"),
    )},
    "psu": {a.code: a for a in (
        _a("PSU_VOLT", "Spannung setzen", "V", 1, 60, True, limit_field="max_voltage",
           rating_field="max_voltage"),
        _a("PSU_CURR", "Strom setzen", "A", 0, 40, True, limit_field="max_current",
           rating_field="max_current",
           note="setzt die Strombegrenzung, schaltet den Ausgang weder ein noch aus"),
        _a("PSU_OUT_ON", "Ausgang EIN",
           note="schaltet den Ausgang ein, Spannung und Strombegrenzung bleiben wie eingestellt"),
        _a("PSU_OUT_OFF", "Ausgang AUS",
           note="schaltet den Ausgang aus (Spannung sinkt ohne Last langsam), Sollwerte bleiben"),
    )},
    "hil": {a.code: a for a in (
        _a("HIL_OUT_ON", "Digitalausgang EIN", channels=OUT_COUNT),
        _a("HIL_OUT_OFF", "Digitalausgang AUS", channels=OUT_COUNT),
        _a("HIL_RELAY_ON", "Relais EIN", channels=RELAY_COUNT),
        _a("HIL_RELAY_OFF", "Relais AUS", channels=RELAY_COUNT),
        _a("HIL_AOUT", "Analogausgang setzen", "mV", 0, AOUT_MAX_MV, True, channels=AOUT_COUNT),
    )},
    "fg": {a.code: a for a in (
        _a("FG_FREQ", "Frequenz setzen", "Hz", MIN_FREQUENCY_HZ, MAX_FREQUENCY_HZ, True, channels=2),
        _a("FG_AMPL", "Amplitude setzen (Spitze-Spitze)", "V", 0, MAX_AMPLITUDE_V, True, channels=2,
           note="in DC abgelehnt -- dort ist die Spannung der Offset (PI-75 a)"),
        _a("FG_OFFS", "Offset setzen", "V", -MAX_OFFSET_V, MAX_OFFSET_V, True, channels=2,
           note="in DC die Ausgangsspannung (JDS2915: Amplitude steht dort auf 0,01 V, am Ausgang Offset + 5 mV)"),
        _a("FG_DUTY", "Tastverhältnis setzen", "%", 0, 100, True, channels=2,
           note="JDS2915 nur bei Wellenform Puls (bei Rechteck wirkt es am Gerät nicht, PI-80 a), Generator im "
                "UNI-T-Oszilloskop bei Rechteck und Puls; sonst abgelehnt"),
        _a("FG_PHASE", "Phase setzen", "°", 0, 360, True, channels=2,
           note="nur JDS2915: gilt für Kanal 2 relativ zu Kanal 1, der Kanal wird ignoriert"),
        _a("FG_WAVE_SINE", "Wellenform Sinus", channels=2),
        _a("FG_WAVE_SQUARE", "Wellenform Rechteck", channels=2),
        _a("FG_WAVE_PULSE", "Wellenform Puls", channels=2),
        _a("FG_WAVE_TRIANGLE", "Wellenform Dreieck", channels=2),
        _a("FG_WAVE_DC", "Wellenform DC", channels=2),
        _a("FG_OUT_ON", "Ausgang EIN", channels=2),
        _a("FG_OUT_OFF", "Ausgang AUS", channels=2),
        # 1.0.2 (PI-88 b): Modulation und Lastwiderstand -- nur der Generator im UNI-T-Oszilloskop (ein Kanal),
        # der JDS2915 lehnt sie mit Meldung ab
        *(_a(code, FG_PARAM_ACTION_LABELS[code], *FG_PARAM_VALUE_RANGE[code], True, channels=1,
             note=_FG_PARAM_NOTES.get(code, "nur Generator im UNI-T-Oszilloskop"))
          if code in FG_PARAM_VALUE_RANGE else
          _a(code, FG_PARAM_ACTION_LABELS[code], channels=1, note="nur Generator im UNI-T-Oszilloskop")
          for code in FG_PARAM_ACTIONS),
    )},
    # Batterie-Simulator (seit 0.22.0). Bewusst eine eigene Geraeteart, nicht
    # "CAN senden": es gehen nur diese Befehle raus, keine beliebigen Frames.
    "battsim": {a.code: a for a in (
        _a("BS_REMOTE_ON", "Fernsteuerung EIN",
           note="Voraussetzung fuer alle anderen Befehle; Ausgang bleibt dabei aus"),
        _a("BS_REMOTE_OFF", "Fernsteuerung AUS", note="Geraet geht in STANDBY, alle Zellen aus"),
        _a("BS_OUT_ON", "Ausgang EIN", note="legt die freigegebenen Zellspannungen an"),
        _a("BS_OUT_OFF", "Ausgang AUS", note="alle Zellen gebrueckt (0 V)"),
        _a("BS_CELL_VOLT", "Zellspannung setzen", "V", 0, BATTSIM_MAX_CELL_VOLTAGE_V, True,
           channels=BATTSIM_CELL_COUNT,
           note="Werte ueber dem eingestellten Grenzwert je Zelle (Voreinstellung 4,30 V) "
                "lehnt der Treiber ab"),
        _a("BS_ALL_VOLT", "Alle Zellspannungen setzen", "V", 0, BATTSIM_MAX_CELL_VOLTAGE_V, True,
           note="gleicher Grenzwert wie bei BS_CELL_VOLT"),
        _a("BS_CELL_ON", "Zelle EIN", channels=BATTSIM_CELL_COUNT),
        _a("BS_CELL_OFF", "Zelle AUS", channels=BATTSIM_CELL_COUNT),
        _a("BS_ALL_ON", "Alle Zellen EIN"),
        _a("BS_ALL_OFF", "Alle Zellen AUS"),
        _a("BS_RESET_FAIL", "FAIL zuruecksetzen",
           note="nach Ausfall der Fernsteuerung; danach Ausgang erneut einschalten"),
        # 1.0.8 (IO-131): Lesen ueber den Verbund, damit ein Ablauf am Partner Zellspannungen pruefen kann
        _a("BS_CELL_READ", "Zellspannung lesen", "V", channels=BATTSIM_CELL_COUNT, reads=True,
           note="aendert nichts; Istwert der Zelle in 'reading' (V)"),
        _a("BS_STACK_READ", "Stapelspannung lesen", "V", reads=True,
           note="aendert nichts; Istwert in 'reading' (V)"),
    )},
    # Multimeter (1.0.14): hat keinen Ausgang. Lesen loest eine neue Messung aus und scheitert, wenn das Geraet
    # eine andere Messgroesse misst oder ueberlaeuft (dmm_driver.read_quantity).
    "dmm": {a.code: a for a in (
        *(_a(code, dmm_driver.ACTION_LABELS[code]) for code in dmm_driver.FUNCTION_ACTIONS),
        _a(dmm_driver.RANGE_AUTO_ACTION, dmm_driver.ACTION_LABELS[dmm_driver.RANGE_AUTO_ACTION]),
        _a(dmm_driver.RANGE_ACTION, dmm_driver.ACTION_LABELS[dmm_driver.RANGE_ACTION], "", 1,
           dmm_driver.MAX_RANGE_INDEX, True,
           note="Stufe der aktuellen Messfunktion, z. B. bei DCV 1 = 100 mV ... 5 = 1000 V"),
        *(_a(code, dmm_driver.ACTION_LABELS[code], note="nur DCV, DCI, RES, FRES")
          for code in dmm_driver.SPEED_ACTIONS),
        *(_a(code, dmm_driver.ACTION_LABELS[code], dmm_driver.QUANTITIES[quantity][1], reads=True,
             note=f"loest eine Messung aus; Messwert in 'reading' ({dmm_driver.QUANTITIES[quantity][1]})")
          for code, quantity in dmm_driver.READ_ACTIONS.items()),
    )},
}


def effective_range(definition: RemoteAction, ratings: dict | None) -> tuple[float, float]:
    """(Minimum, Maximum) einer Aktion fuer DIESES Geraet.

    Ist der Nennwert des Geraets bekannt (`ratings` aus LiveState, GMAX), gilt er
    statt des statischen Rahmens -- nach oben UND nach unten: ein 16-V-Netzteil
    nimmt keine 20 V an, ein 30-A-Netzteil aber sehr wohl 25 A.
    """
    maximum = definition.maximum
    rated = (ratings or {}).get(definition.rating_field) if definition.rating_field else None
    if isinstance(rated, (int, float)) and not isinstance(rated, bool) and rated > definition.minimum:
        maximum = float(rated)
    return definition.minimum, maximum


def for_profile(kind: str, definition: RemoteAction | None, profile: str | None) -> RemoteAction | None:
    """Aktion fuer DIESES Geraet (1.0.2): beim Funktionsgenerator nach seinem Treiberprofil (Feld "profile",
    fg_profiles) -- ohne Phase kein FG_PHASE, Modulation/Last nur wo vorhanden, Kanalzahl des Geraets.
    None = gibt es an diesem Geraet nicht."""
    if definition is None or kind != "fg":
        return definition
    from fg_profiles import module_for
    module = module_for(profile)
    if definition.code == "FG_PHASE" and not module.HAS_PHASE:
        return None
    if definition.code in FG_PARAM_ACTIONS:
        field = FG_PARAM_ACTIONS[definition.code][0]
        if not (module.HAS_LOAD if field == "load" else module.HAS_MODULATION):
            return None
    channels = min(definition.channels, len(module.CHANNELS)) if definition.channels else 0
    return replace(definition, channels=channels) if channels != definition.channels else definition


def describe(kind: str, ratings: dict | None = None, profile: str | None = None) -> list[dict]:
    """Aktionsliste einer Geraeteart fuer die JSON-Antwort (Feld "actions"); `profile` siehe for_profile."""
    result = []
    for action in REMOTE_ACTIONS.get(kind, {}).values():
        action = for_profile(kind, action, profile)
        if action is None:
            continue
        item: dict = {"action": action.code, "label": action.label}
        if action.needs_value:
            low, high = effective_range(action, ratings)
            item.update({"value": {"unit": action.unit, "min": low, "max": high}})
        if action.channels:
            item["channels"] = action.channels
        if action.note:
            item["note"] = action.note
        if action.reads:
            item["reads"] = True
        result.append(item)
    return result


def validate(kind: str, action: str, value, channel,
             ratings: dict | None = None, profile: str | None = None) -> tuple[RemoteAction | None, str, dict]:
    """Prueft eine angeforderte Aktion. Liefert (Aktion, Fehlercode, Details);
    bei Erfolg (Aktion, "", {}).

    Fehlercodes: unknown_action, value_required, invalid_value,
    value_out_of_range, channel_required, invalid_channel,
    channel_out_of_range. `value`/`channel` sind die rohen JSON-Werte
    (None = nicht angegeben). `ratings`: Nennwerte des Geraets (GMAX), falls bekannt.
    """
    definition = for_profile(kind, REMOTE_ACTIONS.get(kind, {}).get(action), profile)
    if definition is None:
        return None, "unknown_action", {"allowed": [a["action"] for a in describe(kind, ratings, profile)]}
    if definition.needs_value:
        if value is None:
            return None, "value_required", {"unit": definition.unit}
        # bool ist in Python ein int -- true/false ist hier kein Zahlenwert.
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return None, "invalid_value", {}
        low, high = effective_range(definition, ratings)
        if not low <= value <= high:
            return None, "value_out_of_range", {"min": low, "max": high, "unit": definition.unit}
    if definition.channels:
        if channel is None:
            return None, "channel_required", {"channels": definition.channels}
        if isinstance(channel, bool) or not isinstance(channel, int):
            return None, "invalid_channel", {}
        if not 1 <= channel <= definition.channels:
            return None, "channel_out_of_range", {"channels": definition.channels}
    return definition, "", {}


def limit_violation(definition: RemoteAction, value: float, limits: dict) -> tuple[str, float] | None:
    """Ueberschreitet der Sollwert einen AKTIVEN Sicherheits-Grenzwert dieses
    Geraets? Liefert (Feldname, Grenzwert) oder None.

    Grund: der Watchdog (safety.py) loest erst bei einer MESSUNG oberhalb des
    Grenzwerts aus. Ein Sollwert darueber wuerde also erst angelegt und dann
    abgeschaltet -- besser gar nicht erst anlegen. `limits` ist die rohe Form
    aus Settings.safety_limits fuer EIN Geraet: {feld: {"enabled", "value"}}.
    Nicht aktivierte Grenzwerte (das ist der Default) zaehlen nicht.
    """
    if not definition.limit_field:
        return None
    entry = limits.get(definition.limit_field) if isinstance(limits, dict) else None
    if not isinstance(entry, dict) or not entry.get("enabled"):
        return None
    try:
        limit = float(entry["value"])
    except (KeyError, TypeError, ValueError):
        return None
    if value > limit:
        return definition.limit_field, limit
    return None
