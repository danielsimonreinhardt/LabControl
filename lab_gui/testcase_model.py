"""Datenmodell fuer Testablauf-Schritte (Testcase-Editor)."""
from __future__ import annotations

import json
import logging
import math
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path

from i18n import tr
from battsim.driver import CELL_COUNT as BATTSIM_CELL_COUNT
from battsim.driver import MAX_CELL_VOLTAGE_V as BATTSIM_MAX_CELL_VOLTAGE_V
from fg_profiles import FG_PARAM_ACTION_LABELS, FG_PARAM_VALUE_RANGE, FG_WAVE_ACTIONS, module_for_device_id
from fg_profiles import MAX_AMPLITUDE_V as FG_MAX_AMPLITUDE_V
from fg_profiles import MAX_FREQUENCY_HZ as FG_MAX_FREQUENCY_HZ
from fg_profiles import MAX_OFFSET_V as FG_MAX_OFFSET_V
from fg_profiles import MIN_FREQUENCY_HZ as FG_MIN_FREQUENCY_HZ
from rigol_dm858e import driver as dmm_driver
from microhil.driver import AOUT_MAX_MV
from picoscope2000.common import VOLTAGE_RANGE_CODES as PICO_VOLTAGE_RANGE_CODES
from scope_steps import CHECK_FIELD as SCOPE_CHECK_FIELD
from scope_steps import SCOPE_ACTIONS, SCOPE_WAIT
from scope_steps import unit as scope_unit

# Interner Aktionscode -> deutscher Basis-Anzeigename (Uebersetzungsschluessel
# fuer i18n.tr, siehe action_label()), je Geraeteart ("load"/"psu").
LOAD_ACTIONS = {
    "CURR": "Konstantstrom (CC)",
    "VOLT": "Konstantspannung (CV)",
    "RES": "Konstantwiderstand (CR)",
    "POW": "Konstantleistung (CW)",
    "OUT_ON": "Ausgang EIN",
    "OUT_OFF": "Ausgang AUS",
    "ARB": "Arbiträrsignal",
}

PSU_ACTIONS = {
    "PSU_VOLT": "Spannung setzen",
    "PSU_CURR": "Strom setzen",
    "PSU_OUT_ON": "Ausgang EIN",
    "PSU_OUT_OFF": "Ausgang AUS",
    "PSU_ARB": "Arbiträrsignal",
}

CAN_ACTIONS = {
    "CAN_SEND": "CAN-Frame senden",
    # Restbus aus DBC (FT-6, PI-56 c): Botschaften/E2E stehen in den Einstellungen des Interfaces,
    # RESTBUS_SET traegt Botschaft, Signal und Wert in params (Wert auch aus einem Parameter, FT-5)
    "RESTBUS_START": "Restbus starten",
    "RESTBUS_STOP": "Restbus stoppen",
    "RESTBUS_SET": "Restbus-Signal setzen",
}
RESTBUS_ACTIONS = ("RESTBUS_START", "RESTBUS_STOP", "RESTBUS_SET")


def restbus_summary(step) -> str:
    """Kurztext eines Restbus-Schritts fuer Editor, Ablaufansicht und Bericht."""
    if step.action != "RESTBUS_SET":
        return "–"
    p = step.params or {}
    value = p.get("value", step.value)
    value_text = f"{value:g}" if isinstance(value, (int, float)) else str(value)
    ref = ((p.get("refs") or {}).get("value"))
    return f"{p.get('message', '?')}.{p.get('signal', '?')} = " + (f"⟨{ref}⟩" if ref else value_text)

# microHIL-Aktionen (siehe microhil/driver.py). Jede Aktion bezieht sich auf
# genau EINEN Kanal (device_worker.MicroHIL-Methoden nehmen alle einen
# Kanalindex) -- welcher, steht in TestStep.hil_channel statt im
# Aktionscode selbst (anders als z.B. eine hypothetische "OUT1_ON"), damit
# die Kanalauswahl ein normales Editor-Feld bleibt statt die Aktionsliste
# je Aktion um die jeweilige Kanalzahl aufzublaehen (8 OUT + 4 RELAY + 2
# AOUT + 8 IN + 4 AIN waeren sonst 26 Eintraege). HIL_IN_READ/HIL_AIN_READ
# lesen den aktuellen Kanalzustand direkt vom Geraet (siehe
# device_worker._dispatch_action) statt aus dem 1s-Poll-Cache -- der
# gelesene Wert kommt darum sofort und fliesst nur in eine optionale
# Pass/Fail-Pruefung ein (siehe HIL_READ_ACTIONS/testcase_runner.py).
HIL_ACTIONS = {
    "HIL_OUT_ON": "Digitalausgang EIN",
    "HIL_OUT_OFF": "Digitalausgang AUS",
    "HIL_RELAY_ON": "Relais EIN",
    "HIL_RELAY_OFF": "Relais AUS",
    "HIL_AOUT": "Analogausgang setzen",
    "HIL_IN_READ": "Digitaleingang lesen",
    "HIL_AIN_READ": "Analogeingang lesen",
}

# Aktionscode -> Kanalzahl des jeweiligen microHIL-Kanaltyps (siehe
# microhil/driver.py: OUT_COUNT/RELAY_COUNT/AOUT_COUNT/IN_COUNT/AIN_COUNT) --
# begrenzt die Kanal-Spinbox im Editor (siehe testcase_tab._build_action_row)
# auf die tatsaechlich vorhandenen Kanaele je Aktion.
HIL_CHANNEL_COUNTS = {
    "HIL_OUT_ON": 8,
    "HIL_OUT_OFF": 8,
    "HIL_RELAY_ON": 4,
    "HIL_RELAY_OFF": 4,
    "HIL_AOUT": 2,
    "HIL_IN_READ": 8,
    "HIL_AIN_READ": 4,
    # Funktionsgenerator: alle Aktionen haben 2 Kanaele (siehe FG_ACTIONS).
    **{code: 2 for code in ("FG_FREQ", "FG_AMPL", "FG_OFFS", "FG_DUTY", "FG_PHASE", "FG_WAVE_SINE",
                             "FG_WAVE_SQUARE", "FG_WAVE_PULSE", "FG_WAVE_TRIANGLE", "FG_WAVE_DC",
                             "FG_OUT_ON", "FG_OUT_OFF")},
    # Modulation und Last (1.0.2, PI-88 b): nur der Generator im UNI-T-Oszilloskop, ein Kanal
    **{code: 1 for code in FG_PARAM_ACTION_LABELS},
    # Batterie-Simulator: Kanal = Zelle (1..14) bei den Zell-Aktionen, 0 = ohne
    # Kanal (testcase_tab blendet die Kanalwahl dann aus).
    **{code: BATTSIM_CELL_COUNT for code in ("BS_CELL_VOLT", "BS_CELL_ON", "BS_CELL_OFF", "BS_CELL_READ")},
    **{code: 0 for code in ("BS_REMOTE_ON", "BS_REMOTE_OFF", "BS_OUT_ON", "BS_OUT_OFF", "BS_ALL_VOLT",
                            "BS_ALL_ON", "BS_ALL_OFF", "BS_RESET_FAIL", "BS_STACK_READ")},
}

# Lese-Aktionen (siehe HIL_ACTIONS-Kommentar): liefern anders als alle
# anderen Aktionen einen Messwert zurueck, den testcase_runner.py sofort
# (ohne auf den naechsten Poll-Zyklus zu warten) gegen eine optionale
# Pass/Fail-Pruefung auswertet.
HIL_READ_ACTIONS = {"HIL_IN_READ", "HIL_AIN_READ"}

# PicoScope-Aktionen: jede fuehrt eine einzelne Blockerfassung durch (siehe
# picoscope2000.driver.PicoScope2000.measure()) und liefert einen daraus
# abgeleiteten Kennwert (mV) zurueck -- reine Lese-Aktionen wie
# HIL_IN_READ/HIL_AIN_READ, siehe PICO_READ_ACTIONS unten. Kein eigenes
# "PICO_CHANNEL"-Feld im TestStep: der Zielkanal (A=1/B=2) nutzt denselben
# generischen Kanal-Slot wie microHIL (TestStep.hil_channel, siehe dessen
# Docstring), der Spannungsbereich wird -- da execute_action keinen eigenen
# Range-Parameter hat -- als VOLTAGE_RANGE_CODES-Zahlencode im sonst bei
# Lese-Aktionen unbenutzten `value`-Feld transportiert (siehe
# testcase_tab._build_action_row: picoscope_page, device_worker.
# _dispatch_action).
PICO_ACTIONS = {
    "PICO_VMAX": "Maximum (Spitzenwert)",
    "PICO_VMIN": "Minimum (Spitzenwert)",
    "PICO_VPP": "Spitze-Spitze (Vpp)",
    "PICO_VRMS": "Effektivwert (RMS)",
}
PICO_READ_ACTIONS = {"PICO_VMAX", "PICO_VMIN", "PICO_VPP", "PICO_VRMS"}
# Oszilloskop "Scharf schalten" / "Auf Erfassung warten" (1.0.1, PI-72 a, scope_steps.py): PicoScope UND UNI-T
# ("scpiscope"), ueber den ScopeService statt den DeviceWorker. Der Warteschritt liefert einen Kennwert wie eine
# Lese-Aktion (Pruefung, Variable).
SCOPE_READ_ACTIONS = {SCOPE_WAIT}

# Funktionsgenerator (siehe jds66xx/driver.py). Wie bei microHIL bezieht sich
# jede Aktion auf einen Kanal (1/2), der im generischen Kanal-Slot
# TestStep.hil_channel steht (Name historisch, siehe dort). Ausnahme
# FG_PHASE: die Phase gibt es nur einmal (Kanal 2 relativ zu Kanal 1), der
# Kanal wird ignoriert. Wellenformen sind eigene, wertlose Aktionen statt
# eines Auswahlfelds im Wert-Slot -- so bleibt die Kanalzeile identisch zu
# microHIL, und die haeufigen Formen sind ein Klick. Weitere Formen (Rauschen,
# Arbitraer, ...) sind vom Control-Tab aus waehlbar, nicht im Testablauf.
FG_ACTIONS = {
    "FG_FREQ": "Frequenz setzen",
    "FG_AMPL": "Amplitude setzen",
    "FG_OFFS": "Offset setzen",
    "FG_DUTY": "Tastverhältnis setzen",
    "FG_PHASE": "Phase setzen",
    "FG_WAVE_SINE": "Wellenform Sinus",
    "FG_WAVE_SQUARE": "Wellenform Rechteck",
    "FG_WAVE_PULSE": "Wellenform Puls",
    "FG_WAVE_TRIANGLE": "Wellenform Dreieck",
    "FG_WAVE_DC": "Wellenform DC",
    "FG_OUT_ON": "Ausgang EIN",
    "FG_OUT_OFF": "Ausgang AUS",
    # 1.0.2 (PI-88 b): Modulation und Lastwiderstand, nur Generator im UNI-T-Oszilloskop (der JDS2915 lehnt ab)
    **FG_PARAM_ACTION_LABELS,
}
FG_CHANNELS = 2

# Batterie-Simulator (device-driver/battsim, seit 0.22.0). Kanal-Slot wie beim
# Funktionsgenerator (TestStep.hil_channel) = Zelle. Ausgang EIN wirkt nur bei
# eingeschalteter Fernsteuerung (BS_REMOTE_ON zuerst). Die Lese-Aktionen
# liefern den zuletzt gemeldeten Istwert (V) fuer eine Pass/Fail-Pruefung.
BATTSIM_ACTIONS = {
    "BS_REMOTE_ON": "Fernsteuerung EIN",
    "BS_REMOTE_OFF": "Fernsteuerung AUS",
    "BS_OUT_ON": "Ausgang EIN",
    "BS_OUT_OFF": "Ausgang AUS",
    "BS_CELL_VOLT": "Zellspannung setzen",
    "BS_ALL_VOLT": "Alle Zellspannungen setzen",
    "BS_CELL_ON": "Zelle EIN",
    "BS_CELL_OFF": "Zelle AUS",
    "BS_ALL_ON": "Alle Zellen EIN",
    "BS_ALL_OFF": "Alle Zellen AUS",
    "BS_RESET_FAIL": "FAIL zurücksetzen",
    "BS_CELL_READ": "Zellspannung lesen",
    "BS_STACK_READ": "Stapelspannung lesen",
}
BATTSIM_READ_ACTIONS = {"BS_CELL_READ", "BS_STACK_READ"}

# Multimeter (device-driver/rigol_dm858e, 1.0.14). Je Messgroesse eine Lese-Aktion mit fester Einheit: sie
# scheitert, wenn das Geraet gerade etwas anderes misst.
DMM_ACTIONS = dict(dmm_driver.ACTION_LABELS)
DMM_READ_ACTIONS = set(dmm_driver.READ_ACTIONS)
DMM_READ_CHECK_FIELD = {code: f"dmm_{quantity}" for code, quantity in dmm_driver.READ_ACTIONS.items()}
DMM_CHECK_FIELD_LABELS = {f"dmm_{key}": name for key, (name, _unit, _f) in dmm_driver.QUANTITIES.items()}

# J-Link (Verbund V3, PI-31 a; lab_gui/jlink_service.py). Laeuft nicht ueber den DeviceWorker,
# sondern ueber den JLinkService; "Firmware flashen" traegt die Datei in TestStep.file_path.
JLINK_ACTIONS = {
    "JLINK_FLASH": "Firmware flashen",
    "JLINK_RESET": "Reset",
    "JLINK_HALT": "Anhalten",
    "JLINK_GO": "Starten",
    "JLINK_CHECK": "Verbindung prüfen",
}


# UDS am Pruefling (FT-1, 0.60.1, uds_steps.py/uds_service.py). Parameter in TestStep.params (Format v3),
# jeder Schritt mit Erwartung "positiv" oder "NRC 0x.." (params["expect"]); DID lesen liefert einen Wert fuer
# Pruefung und Variable (wie die anderen Lese-Aktionen).
UDS_ACTIONS = {
    "UDS_SESSION": "Session wechseln",
    "UDS_SECURITY": "Entsperren",
    "UDS_READ_DID": "DID lesen",
    "UDS_WRITE_DID": "DID schreiben",
    "UDS_READ_DTC": "Fehlerspeicher lesen",
    "UDS_CLEAR_DTC": "Fehlerspeicher löschen",
    "UDS_ROUTINE": "Routine",
    "UDS_RESET": "Reset",
    "UDS_RAW": "Rohe Anfrage",
    "UDS_FLASH": "Firmware flashen (CAN)",   # PI-54: canflash als Unterprozess (canflash_service.py)
}
UDS_READ_ACTIONS = {"UDS_READ_DID"}
# XCP am Pruefling (0.64.0, FT-10): Parameter in params (xcp_steps.py); Schreiben nur aus GUI/Ablauf (FP-29 b)
XCP_ACTIONS = {
    "XCP_READ": "Messgröße lesen",
    "XCP_WRITE": "Parameter schreiben",
}
XCP_READ_ACTIONS = {"XCP_READ"}
XCP_CHECK_FIELD_LABELS = {"xcp_value": "Wert"}
XCP_READ_CHECK_FIELD = {"XCP_READ": "xcp_value"}
UDS_CHECK_FIELD_LABELS = {"uds_value": "Wert"}
UDS_READ_CHECK_FIELD = {"UDS_READ_DID": "uds_value"}


def battsim_step_detail(step) -> str:
    """Kurzbeschreibung eines Batterie-Simulator-Schritts fuer Statuszeile und
    Laufbericht (testcase_tab, run_report): Zelle und ggf. Spannung."""
    parts = []
    if HIL_CHANNEL_COUNTS.get(step.action, 0):
        parts.append(tr("Zelle {n}", n=step.hil_channel))
    if step.action in ("BS_CELL_VOLT", "BS_ALL_VOLT"):
        parts.append(f"{step.value:g} V")
    return ", ".join(parts) or "–"


def dmm_step_detail(step) -> str:
    """Kurzbeschreibung eines Multimeter-Schritts fuer Statuszeile und Laufbericht: nur die Bereichsstufe."""
    return tr("Stufe {n}", n=int(round(step.value))) if step.action == dmm_driver.RANGE_ACTION else "–"


# Vereinigung aller Lese-Aktionen ueber alle Geraetearten -- Aktionscodes
# sind global eindeutig (je Praefix HIL_/PICO_), ein Kind-Check zusaetzlich
# zur Codepruefung ist daher nicht noetig (siehe testcase_runner.py:
# on_action_completed/_finish_step).
READ_ACTIONS = (HIL_READ_ACTIONS | PICO_READ_ACTIONS | BATTSIM_READ_ACTIONS | UDS_READ_ACTIONS | XCP_READ_ACTIONS
                | SCOPE_READ_ACTIONS | DMM_READ_ACTIONS)

# Arbiträrsignal-Aktionscode je Geraeteart -> Liste der Aktionscodes, die als
# Zielgroesse (das tatsaechlich modulierte Sollwert-Kommando) waehlbar sind.
# Schaltaktionen (Ausgang EIN/AUS, Presets) scheiden aus, da sie keinen
# Zahlenwert entgegennehmen.
ARB_ACTIONS = {"ARB", "PSU_ARB"}

ARB_TARGETS: dict[str, list[str]] = {
    "load": ["CURR", "VOLT", "RES", "POW"],
    "psu": ["PSU_VOLT", "PSU_CURR"],
}

# Interner Signalform-Code -> deutscher Basis-Anzeigename (Uebersetzungsschluessel
# fuer i18n.tr, siehe arb_shape_label()). Zentral hier statt dupliziert in
# signal_dialog.py/testcase_tab.py, da beide dieselbe Zuordnung brauchen.
ARB_SHAPE_LABELS = {"sine": "Sinus", "square": "Rechteck", "triangle": "Dreieck", "sawtooth": "Sägezahn",
                    "ramp": "Rampe"}
# Rampe (0.62.0, FT-2/PI-50 b): linear von arb_offset (Start) nach arb_amplitude (Ziel) ueber die Schrittdauer;
# am Ende wird genau der Zielwert gesetzt (testcase_runner._continue_arb). Frequenz/Tastgrad spielen keine Rolle.
ARB_RAMP = "ramp"
# arb_interval_ms == 0: "so schnell wie quittiert", aber nicht oefter als alle ARB_AUTO_MIN_INTERVAL_MS (FP-16 b)
ARB_AUTO_MIN_INTERVAL_MS = 100


def arb_shape_label(shape: str) -> str:
    return tr(ARB_SHAPE_LABELS.get(shape, shape))


# Geraet des Verbund-Partners (FP-17 b, 0.63.2): der Partner nimmt Fernbefehle hoechstens mit
# share_remote.RATE_PER_S = 5/s an (Token-Eimer, schuetzt ALLE AUS) -- 220 ms Abstand mit Reserve
ARB_PARTNER_MIN_INTERVAL_MS = 220


def arb_spacing_ms(interval_ms: int, partner: bool = False) -> int:
    """Mindestabstand zwischen zwei gesendeten Sollwerten (von Senden zu Senden); beim Verbund-Partner nie
    kuerzer als ARB_PARTNER_MIN_INTERVAL_MS."""
    spacing = int(interval_ms) if int(interval_ms) > 0 else ARB_AUTO_MIN_INTERVAL_MS
    return max(spacing, ARB_PARTNER_MIN_INTERVAL_MS) if partner else spacing


def arb_summary(shape: str, target_label: str, offset: float, amplitude: float, frequency: float) -> str:
    """Kurzbeschreibung eines Arbitraersignals (Editorzeile, Statuszeile)."""
    if shape == ARB_RAMP:
        return f"{arb_shape_label(shape)}: {target_label}, {offset:g} → {amplitude:g}"
    return f"{arb_shape_label(shape)}: {target_label}, {offset:g}±{amplitude:g}, {frequency:g} Hz"

DEVICE_ACTIONS = {
    "load": LOAD_ACTIONS,
    "psu": PSU_ACTIONS,
    "can": CAN_ACTIONS,
    "hil": HIL_ACTIONS,
    "picoscope": {**PICO_ACTIONS, **SCOPE_ACTIONS},
    "scpiscope": dict(SCOPE_ACTIONS),
    "fg": FG_ACTIONS,
    "battsim": BATTSIM_ACTIONS,
    "dmm": DMM_ACTIONS,
    "jlink": JLINK_ACTIONS,
    "uds": UDS_ACTIONS,
    "xcp": XCP_ACTIONS,
}

# Geraeteart -> deutscher Basis-Anzeigename (Uebersetzungsschluessel).
DEVICE_KIND_LABELS = {
    "load": "Last",
    "psu": "Netzteil",
    "can": "CAN-Bus",
    "hil": "microHIL",
    "picoscope": "Oszilloskop",
    "scpiscope": "Oszilloskop (LAN)",
    "fg": "Funktionsgenerator",
    "battsim": "Batterie-Simulator",
    "dmm": "Multimeter",
    "jlink": "J-Link",
    "uds": "Prüfling (UDS)",
    "xcp": "Prüfling (XCP)",
}

# Geraetearten, die U/I/P-Messwerte liefern (siehe testcase_runner.py:
# on_load_measurement/on_psu_measurement) -- steuert NEBEN der Bedingungs-
# Geraeteauswahl (siehe COND_DEVICE_KINDS unten) auch, ob eine Aktionszeile im
# Testablauf-Editor eine Pass/Fail-Pruefung anbietet (testcase_tab.py:
# `checkable = kind in MEASUREMENT_DEVICE_KINDS or code in READ_ACTIONS`) --
# deshalb bewusst NICHT um "hil"/"can" erweitert, auch wenn beide inzwischen
# als Bedingungsquelle waehlbar sind (siehe COND_DEVICE_KINDS): eine
# Schaltaktion wie HIL_OUT_ON haette sonst faelschlich einen aktivierten
# Pruef-Button, ohne dass der Runner dafuer je eine Messung liefert.
MEASUREMENT_DEVICE_KINDS = ("load", "psu")

# Geraetearten, die als while/if-Bedingungsquelle waehlbar sind (BUGS_
# GESCHLOSSEN.md #35, siehe condition_dialog.py: ConditionDialog). microHIL
# (Analog-/Digitaleingang) und CAN (DBC-decodierte Signale) liefern ihre
# Werte ueber eigene Cache-Strukturen im Runner (testcase_runner.py:
# TestRunner._hil_measurements/_can_signals, siehe _eval_hil_condition/
# _eval_can_condition) statt ueber _measurements wie load/psu, und sind
# deshalb bewusst NICHT auch in MEASUREMENT_DEVICE_KINDS selbst (siehe
# dessen Docstring).
COND_DEVICE_KINDS = MEASUREMENT_DEVICE_KINDS + ("hil", "can", "xcp")

# Alte Testablauf-Dateien speichern die Geraeteart noch unter dem Feldnamen
# "device" mit den frueheren deutschen Anzeigenamen als Wert.
_LEGACY_DEVICE_KIND = {"Last": "load", "Netzteil": "psu"}

# Aktionen, die keinen Zahlenwert benoetigen (Wert-Feld wird deaktiviert).
# PSU_OUT_ON ist eine reine Schaltaktion (siehe BUGS.md #17): sie laesst die
# per PSU_VOLT/PSU_CURR gesetzten Sollwerte unangetastet und schaltet nur den
# Ausgang ein (SOUT, siehe DeviceWorker._dispatch_action) -- ebenso PSU_OUT_OFF
# (seit 0.25.0 ein echtes Ausgang-AUS, vorher Strom 0 A).
# Arbiträrsignal-Aktionen brauchen ebenfalls keinen Wert im normalen Feld --
# ihre Parameter (Signalform, Amplitude, ...) kommen aus dem Definieren-Dialog
# (siehe signal_dialog.py) und liegen in den arb_*-Feldern von TestStep.
# CAN_SEND traegt seine Nutzdaten ebenfalls in eigenen Feldern (can_*, siehe
# TestStep) statt im normalen Wert-Feld -- eine CAN-ID + Datenbytes passen
# nicht in einen einzelnen float.
VALUELESS_ACTIONS = {
    "OUT_ON", "OUT_OFF", "PSU_OUT_ON", "PSU_OUT_OFF",
    "ARB", "PSU_ARB",
    "CAN_SEND", "RESTBUS_START", "RESTBUS_STOP", "RESTBUS_SET",
    "HIL_OUT_ON", "HIL_OUT_OFF", "HIL_RELAY_ON", "HIL_RELAY_OFF",
    "HIL_IN_READ", "HIL_AIN_READ",
    "PICO_VMAX", "PICO_VMIN", "PICO_VPP", "PICO_VRMS",
    "FG_WAVE_SINE", "FG_WAVE_SQUARE", "FG_WAVE_PULSE", "FG_WAVE_TRIANGLE", "FG_WAVE_DC",
    "FG_OUT_ON", "FG_OUT_OFF",
    *(code for code in FG_PARAM_ACTION_LABELS if code not in FG_PARAM_VALUE_RANGE),
    "BS_REMOTE_ON", "BS_REMOTE_OFF", "BS_OUT_ON", "BS_OUT_OFF", "BS_CELL_ON", "BS_CELL_OFF",
    "BS_ALL_ON", "BS_ALL_OFF", "BS_RESET_FAIL", "BS_CELL_READ", "BS_STACK_READ",
    *JLINK_ACTIONS,
    *UDS_ACTIONS,
    *XCP_ACTIONS,
    *SCOPE_ACTIONS,
    *(code for code in DMM_ACTIONS if code != dmm_driver.RANGE_ACTION),
}

# Einheit/Min/Max fuer das Wert-Feld je Aktionscode (Einheiten sind
# sprachunabhaengig, daher nicht ueber i18n.tr uebersetzt). Die
# Netzteil-Spannungsgrenzen (1-60V) sind keine willkuerliche GUI-Beschraenkung,
# sondern spiegeln eine echte Geraete-Eigenschaft: Werte unter 1V werden vom
# HCS-34xx kommentarlos ignoriert (siehe hcs34xx/driver.py: MIN_VOLTAGE).
ACTION_VALUE_RANGE: dict[str, tuple[str, float, float]] = {
    "CURR": ("A", 0, 40),
    "VOLT": ("V", 0, 150),
    "RES": ("Ohm", 0, 7500),
    "POW": ("W", 0, 300),
    "SHORT": ("", 0, 0),
    "OUT_ON": ("", 0, 0),
    "OUT_OFF": ("", 0, 0),
    "PSU_VOLT": ("V", 1, 60),
    "PSU_CURR": ("A", 0, 40),
    "PSU_OUT_ON": ("", 0, 0),
    "PSU_OUT_OFF": ("", 0, 0),
    "ARB": ("", 0, 0),
    "PSU_ARB": ("", 0, 0),
    "CAN_SEND": ("", 0, 0),
    "RESTBUS_START": ("", 0, 0),
    "RESTBUS_STOP": ("", 0, 0),
    "RESTBUS_SET": ("", 0, 0),
    "HIL_OUT_ON": ("", 0, 0),
    "HIL_OUT_OFF": ("", 0, 0),
    "HIL_RELAY_ON": ("", 0, 0),
    "HIL_RELAY_OFF": ("", 0, 0),
    # Import statt Zahlenliteral, damit das nicht wieder aus dem Tritt
    # geraet, sobald sich AOUT_MAX_MV aendert (siehe dortigen Docstring --
    # ist bereits einmal passiert: AOUT wurde kalibriert, dieser Wert war
    # noch auf dem alten rohen DAC-Bereich 0..3300 stehengeblieben).
    "HIL_AOUT": ("mV", 0, AOUT_MAX_MV),
    "HIL_IN_READ": ("", 0, 0),
    "HIL_AIN_READ": ("", 0, 0),
    # value_spin (Seite 0) wird fuer PICO_*-Aktionen nie angezeigt (eigene
    # picoscope_page, siehe testcase_tab._build_action_row) -- Eintraege nur
    # der Vollstaendigkeit halber, analog zu den HIL_*-Lese-Aktionen oben.
    "PICO_VMAX": ("", 0, 0),
    "PICO_VMIN": ("", 0, 0),
    "PICO_VPP": ("", 0, 0),
    "PICO_VRMS": ("", 0, 0),
    "FG_FREQ": ("Hz", FG_MIN_FREQUENCY_HZ, FG_MAX_FREQUENCY_HZ),
    "FG_AMPL": ("V", 0, FG_MAX_AMPLITUDE_V),
    "FG_OFFS": ("V", -FG_MAX_OFFSET_V, FG_MAX_OFFSET_V),
    "FG_DUTY": ("%", 0, 100),
    "FG_PHASE": ("°", 0, 360),
    "FG_WAVE_SINE": ("", 0, 0),
    "FG_WAVE_SQUARE": ("", 0, 0),
    "FG_WAVE_PULSE": ("", 0, 0),
    "FG_WAVE_TRIANGLE": ("", 0, 0),
    "FG_WAVE_DC": ("", 0, 0),
    "FG_OUT_ON": ("", 0, 0),
    "FG_OUT_OFF": ("", 0, 0),
    **{code: FG_PARAM_VALUE_RANGE.get(code, ("", 0, 0)) for code in FG_PARAM_ACTION_LABELS},
    # Geraetegrenze 5 V; der eingestellte Grenzwert je Zelle (Voreinstellung
    # 4,30 V) wird im Treiber geprueft und lehnt hoehere Werte mit Meldung ab.
    "BS_CELL_VOLT": ("V", 0, BATTSIM_MAX_CELL_VOLTAGE_V),
    "BS_ALL_VOLT": ("V", 0, BATTSIM_MAX_CELL_VOLTAGE_V),
    **{code: ("", 0, 0) for code in ("BS_REMOTE_ON", "BS_REMOTE_OFF", "BS_OUT_ON", "BS_OUT_OFF",
                                      "BS_CELL_ON", "BS_CELL_OFF", "BS_ALL_ON", "BS_ALL_OFF",
                                      "BS_RESET_FAIL", "BS_CELL_READ", "BS_STACK_READ")},
    **{code: ("", 0, 0) for code in JLINK_ACTIONS},
    **{code: ("", 0, 0) for code in UDS_ACTIONS},
    **{code: ("", 0, 0) for code in XCP_ACTIONS},
    **{code: ("", 0, 0) for code in SCOPE_ACTIONS},
    **{code: ("", 0, 0) for code in DMM_ACTIONS},
    dmm_driver.RANGE_ACTION: ("", 1, dmm_driver.MAX_RANGE_INDEX),
}

# Kontrollfluss-Schritttypen (Ablaufsteuerung) neben dem normalen
# Geraete-Aktionsschritt ("action"). "loop"/"while"/"if" eroeffnen einen
# Block, der durch ein zugehoeriges "end" geschlossen wird (siehe
# validate_structure()); "else" ist optional und nur innerhalb eines
# "if"-Blocks gueltig. "set_var"/"inc_var" setzen bzw. erhoehen eine
# Laufvariable, die in Bedingungen als cond_source=="variable" gelesen wird.
# "wait" wartet nur die in duration angegebene Zeitspanne, ohne Geraeteaktion.
STEP_TYPE_ACTION = "action"
# PI-71 a (1.0.1): "confirm" haelt den Lauf an, bis der Nutzer in der Oberflaeche bestaetigt (Text in
# params["text"]); "wait_since" wartet, bis seit der letzten Ausfuehrung der Aktion `action` an device_kind/
# device_id in diesem Lauf mindestens `duration` Sekunden vergangen sind (siehe testcase_runner).
# PI-74 a (1.0.1): "await_release" haelt den Lauf an, bis ein Programm mit Steuerrecht ihn ueber REST/MCP
# (continue_run) freigibt; Kennung in params["key"], Hoechstzeit in `duration` (danach FAIL). Bewusst getrennt von
# "confirm", das nur am Bildschirm geht -- am Ablauf ist sichtbar, ob ein Mensch oder ein Programm freigibt.
CONTROL_STEP_TYPES = {"loop", "while", "if", "else", "end", "set_var", "inc_var", "wait", "monitor",
                      "confirm", "wait_since", "await_release", "on_abort"}
# Schrittarten, die aeltere Programmversionen still uebersprungen haetten (unbekannter step_type = No-Op):
# eine Datei mit ihnen bekommt Format 4, das aeltere Versionen mit Meldung ablehnen.
V4_STEP_TYPES = {"confirm", "wait_since"}
# Format 5 (1.0.1, PI-72 a): Oszilloskop-Schritte "Scharf schalten"/"Auf Erfassung warten" -- eine aeltere Version
# schickte sie an den DeviceWorker bzw. kennt das UNI-T im Ablauf gar nicht; sie lehnt die Datei mit Meldung ab.
V5_ACTIONS = set(SCOPE_ACTIONS)
# Format 6 (1.0.1, PI-74 a): Schritt "Warten auf Freigabe" -- eine aeltere Version liesse ihn still aus.
V6_STEP_TYPES = {"await_release"}
# Format 7 (1.0.1, PI-76 a): Abbruch-Block -- eine aeltere Version liefe ihn als normale Schritte mit bzw. liesse
# ihn beim Abbruch weg und schaltete alles ab; sie lehnt die Datei mit Meldung ab.
V7_STEP_TYPES = {"on_abort"}
# Format 8 (1.0.14): Multimeter-Schritte -- eine aeltere Version kennt die Geraeteart nicht.
V8_ACTIONS = set(DMM_ACTIONS)
# "monitor" (0.63.0, FT-7): Block "Ueberwachen … Ende" -- zeitbezogene Pruefung (timing_checks.py) ueber die
# Schritte im Block; Quelle in den cond_*-Feldern (wie eine Messwert-Bedingung), Art/Grenzen in params["monitor"]
# "on_abort" (1.0.1, PI-76 a): Block "Abbruch-Block … Ende" -- laeuft NICHT im normalen Ablauf, sondern nur bei
# einem Abbruch (Stopp, Fehler, verletzte Pruefung/Grenze, Abbrechen bei der Bestaetigung, Freigabe-Hoechstzeit,
# Verbindungsverlust), siehe testcase_runner. Hoechstens einer je Ablauf, nur auf oberster Ebene.
BLOCK_START_TYPES = {"loop", "while", "if", "monitor", "on_abort"}
CONDITION_STEP_TYPES = {"while", "if"}

# step_type-Basis-Anzeigenamen (Uebersetzungsschluessel), analog zu
# DEVICE_KIND_LABELS/LOAD_ACTIONS oben.
CONTROL_STEP_LABELS = {
    "loop": "Schleife",
    "while": "Solange",
    "if": "Wenn",
    "else": "Sonst",
    "end": "Ende",
    "set_var": "Variable setzen",
    "inc_var": "Variable erhöhen",
    "wait": "Warten",
    "monitor": "Überwachen",
    "confirm": "Bestätigung",
    "wait_since": "Warten seit",
    "await_release": "Warten auf Freigabe",
    "on_abort": "Abbruch-Block",
}

COND_SOURCES = ("measurement", "time", "variable")
COND_FIELDS = ("voltage", "current", "power")
COND_OPS = ("<", "<=", ">", ">=", "==", "!=")
COND_OP_LABELS = {"<": "<", "<=": "≤", ">": ">", ">=": "≥", "==": "=", "!=": "≠"}
COND_TIME_REFS = ("block", "run")
COND_FIELD_UNITS = {
    "voltage": "V", "current": "A", "power": "W", "hil_ain": "mV", "hil_in": "",
    "pico_vmax": "mV", "pico_vmin": "mV", "pico_vpp": "mV", "pico_vrms": "mV",
    "bs_cell": "V", "bs_stack": "V",
    # Kennwert eines Oszilloskop-Warteschritts: Einheit je Kennwert (V, s, Hz, %), siehe check_unit()
    SCOPE_CHECK_FIELD: "",
    **{f"dmm_{key}": unit for key, (_name, unit, _f) in dmm_driver.QUANTITIES.items()},
}
COND_FIELD_LABELS = {"voltage": "Spannung", "current": "Strom", "power": "Leistung"}

# check_field-Codes fuer HIL_AIN_READ/HIL_IN_READ/PICO_* (siehe
# HIL_READ_ACTIONS/PICO_READ_ACTIONS) -- eigene Einheit/Symbol statt
# Spannung/Strom/Leistung, da eine Lese-Aktion nur EINEN Wert liefert (kein
# Auswahlfeld noetig, siehe testcase_tab.py: open_check_dialog()). Die
# HIL-Codes ("hil_ain"/"hil_in") sind seit BUGS_GESCHLOSSEN.md #35 AUCH als
# cond_field bei cond_device_kind=="hil" gueltig (siehe condition_dialog.py:
# ConditionDialog._populate_field_combo/testcase_runner._eval_hil_condition)
# -- deshalb bewusst NICHT auch in COND_FIELDS/COND_FIELD_LABELS selbst (die
# sind fuer die device-uebergreifende Spannung/Strom/Leistung-Auswahl, die
# HIL-Codes brauchen zusaetzlich einen Kanalindex, siehe TestStep.hil_channel).
# Die PICO-Codes sind (noch) nirgends als cond_field nutzbar -- PicoScope
# liefert nur punktuelle Lese-Aktions-Werte, keinen kontinuierlichen
# Live-Messwert wie load/psu/hil (siehe BUGS_OFFEN.md #33/#35, "Oszi").
HIL_CHECK_FIELD_LABELS = {"hil_ain": "Analogwert", "hil_in": "Zustand (0/1)"}
PICO_CHECK_FIELD_LABELS = {
    "pico_vmax": "Maximum", "pico_vmin": "Minimum",
    "pico_vpp": "Spitze-Spitze", "pico_vrms": "Effektivwert (RMS)",
}

# HIL-/PicoScope-Lese-Aktionscode -> zugehoeriger check_field-Code (siehe
# HIL_CHECK_FIELD_LABELS/PICO_CHECK_FIELD_LABELS/COND_FIELD_UNITS oben) --
# fuer testcase_tab.py: open_check_dialog(), das aus dem gerade gewaehlten
# Aktionscode den passenden field_choices-Eintrag fuer CheckDialog bauen muss.
HIL_READ_CHECK_FIELD = {"HIL_AIN_READ": "hil_ain", "HIL_IN_READ": "hil_in"}
PICO_READ_CHECK_FIELD = {
    "PICO_VMAX": "pico_vmax", "PICO_VMIN": "pico_vmin",
    "PICO_VPP": "pico_vpp", "PICO_VRMS": "pico_vrms",
}
# Batterie-Simulator: Lese-Aktionen wie oben, Wert in V.
BATTSIM_CHECK_FIELD_LABELS = {"bs_cell": "Zellspannung", "bs_stack": "Stapelspannung"}
BATTSIM_READ_CHECK_FIELD = {"BS_CELL_READ": "bs_cell", "BS_STACK_READ": "bs_stack"}
# Oszilloskop "Auf Erfassung warten" (PI-72 a): der in params["measurement"] gewaehlte Kennwert
SCOPE_CHECK_FIELD_LABELS = {SCOPE_CHECK_FIELD: "Kennwert"}
SCOPE_READ_CHECK_FIELD = {SCOPE_WAIT: SCOPE_CHECK_FIELD}

# Kurzsymbole fuer die kompakte Pruefungs-Zusammenfassung in der
# Testcase-Tabelle (siehe check_summary()) -- sprachunabhaengig, daher nicht
# uebersetzt. Die Messgroessen selbst sind dieselben wie bei Bedingungen
# (COND_FIELDS); die Leistung wird beim Netzteil aus U*I berechnet (siehe
# testcase_runner.on_psu_measurement).
CHECK_FIELD_SYMBOLS = {
    "voltage": "U", "current": "I", "power": "P", "hil_ain": "AIN", "hil_in": "IN",
    "pico_vmax": "VMAX", "pico_vmin": "VMIN", "pico_vpp": "VPP", "pico_vrms": "VRMS",
    "bs_cell": "UZ", "bs_stack": "US", "uds_value": "DID", "xcp_value": "XCP", SCOPE_CHECK_FIELD: "Oszi",
    "dmm_voltage": "U", "dmm_current": "I", "dmm_resistance": "R", "dmm_frequency": "f", "dmm_period": "T",
    "dmm_capacitance": "C", "dmm_temperature": "ϑ",
}

# Aktuelle Testablauf-Dateiversion (siehe save_steps/load_steps). Version 1
# war ein nacktes JSON-Array ohne Umschlag/Versionsnummer. Version 3 (0.58.0, FP-5 a): je Schritt
# "params" (Parameter neuer Aktionen, Schema je Aktion), "requirements" (Anforderungs-IDs) und
# unbekannte Felder bleiben erhalten; dazu "meta" fuer den ganzen Ablauf (siehe TESTCASE_META_KEYS).
# Ohne diese Inhalte wird weiter Version 2 geschrieben, damit aeltere Programmversionen die Datei lesen.
# Version 4 (1.0.1, PI-71 a): wie 3, nur mit Schritten aus V4_STEP_TYPES -- eine aeltere Version laesst die
# Bestaetigung sonst still aus. Version 5 (1.0.1, PI-72 a): wie 4, nur mit Oszilloskop-Schritten (V5_ACTIONS).
# Version 6 (1.0.1, PI-74 a): wie 5, nur mit "Warten auf Freigabe" (V6_STEP_TYPES).
# Version 7 (1.0.1, PI-76 a): wie 6, nur mit Abbruch-Block (V7_STEP_TYPES).
# Version 8 (1.0.14): wie 7, nur mit Multimeter-Schritten (V8_ACTIONS).
FILE_FORMAT_VERSION = 8
_V7 = 7
_V6 = 6
_V5 = 5
_V4 = 4
_V3 = 3
_V2 = 2

# Ablauf-Eigenschaften (Datei "meta"): Beschreibung, Anforderungs-IDs des ganzen Ablaufs, ob Netzteil
# und Last trotz Verriegelung gleichzeitig eingeschaltet sein duerfen (Quelle/Senke, FP-7 b), und ob ein normal
# beendeter Lauf aus dem Fenster am Ende ALLE AUS schaltet (0.70.0, Review DR-5; neue Ablaeufe: an).
TESTCASE_META_KEYS = ("description", "requirements", "source_sink", "all_off_at_end")
NEW_TESTCASE_META = {"all_off_at_end": True}

_log = logging.getLogger(__name__)

# Aktuelle Baustein-Dateiversion (siehe save_block/load_block). Eigener
# Zaehler statt FILE_FORMAT_VERSION, da Testablauf- und Baustein-Dateien
# unabhaengig voneinander weiterentwickelt werden koennen -- ein Baustein
# ist bewusst nur ein benannter Ausschnitt (steps + name), kein vollstaendiger
# Testablauf.
BLOCK_FILE_FORMAT_VERSION = 1


@dataclass
class TestStep:
    device_kind: str = "load"
    # Ziel-Geraeteinstanz (device_id aus device_worker.py). Leer = "die einzige
    # aktuell verbundene Instanz dieser Art" -- so bleiben alte, mit nur einem
    # Geraet je Art erstellte Testablaeufe ohne Anpassung lauffaehig.
    device_id: str = ""
    action: str = "CURR"
    # Bei PICO_VMAX/PICO_VMIN/PICO_VPP/PICO_VRMS (siehe PICO_READ_ACTIONS)
    # zweckentfremdet: kein Sollwert (das Feld ist sonst bei Lese-Aktionen
    # bedeutungslos, siehe HIL_IN_READ/HIL_AIN_READ), sondern der
    # VOLTAGE_RANGE_CODES-Zahlencode (picoscope2000.common) des gewaehlten
    # Spannungsbereichs -- execute_action hat kein eigenes Range-Feld, siehe
    # testcase_tab._build_action_row: picoscope_page.
    value: float = 0.0
    # Dauer (s): bei normalen Aktionen die Wartezeit NACH dem (sofortigen)
    # Setzen des Sollwerts, bevor der naechste Schritt beginnt. Bei einem
    # Arbiträrsignal-Schritt (action in ARB_ACTIONS) ist es stattdessen die
    # Laufzeit des Signals selbst -- der Schritt ist also selbst "die Aktion".
    # Bei "set_var"/"inc_var" ist es weiterhin die Wartezeit NACH dem Schritt;
    # bei "wait" ist es die gesamte Wartezeit des Schritts selbst (es gibt
    # keine Aktion daneben); bei allen anderen Kontrollfluss-Schritten
    # (loop/while/if/else/end) wird sie ignoriert.
    duration: float = 0.0
    enabled: bool = True
    # -- Arbiträrsignal-Parameter (nur relevant wenn action in ARB_ACTIONS) --
    arb_shape: str = "sine"       # "sine" | "square" | "triangle" | "sawtooth" | "ramp"
    arb_target: str = ""          # tatsaechlich gesendeter Aktionscode, z.B. "VOLT"/"PSU_CURR"
    arb_amplitude: float = 0.0    # Signal schwingt zwischen offset-amplitude und offset+amplitude; Rampe: Zielwert
    arb_offset: float = 0.0       # Rampe: Startwert
    arb_frequency: float = 1.0    # Hz
    arb_interval_ms: int = 200    # Mindestabstand zweier Sollwerte (Senden zu Senden), 0 = so schnell wie quittiert
    arb_duty: float = 0.5         # nur "square": Tastgrad (Anteil High-Phase), 0..1

    # -- CAN-Frame-Parameter (nur relevant wenn action == "CAN_SEND") -----
    # Ein periodisches Senden (z.B. alle 100ms fuer die Dauer des Schritts)
    # braucht keine eigenen Felder -- laesst sich mit den vorhandenen
    # Kontrollfluss-Schritten (loop + wait um einen CAN_SEND-Schritt) bauen,
    # genau wie jede andere wiederholte Aktion auch.
    can_id: int = 0            # Arbitration-ID (11-bit Standard oder 29-bit Extended)
    can_data: str = ""         # Hex-String, z.B. "01 A2 FF" (max. 8 Bytes, klassisches CAN)
    can_extended: bool = False  # 29-bit Extended-ID statt 11-bit Standard-ID

    # -- Datei (nur JLINK_FLASH): Firmware (HEX/SREC/ELF) mit vollem Pfad --
    file_path: str = ""

    # -- Geraete-Kanal (microHIL + PicoScope) -----------------------------
    # Urspruenglich nur fuer microHIL gedacht (Name historisch gewachsen),
    # inzwischen genereller Kanal-Slot fuer JEDE Geraeteart mit mehreren
    # gleichartigen Kanaelen -- execute_action/_dispatch_action kennen nur
    # dieses eine Kanal-Feld (siehe testcase_runner.py: execute_action.emit).
    # microHIL: 1-basierter Kanalindex, gueltiger Bereich je Aktion siehe
    # HIL_CHANNEL_COUNTS; bei HIL_AOUT ist `value` (mV) der Sollwert, bei
    # HIL_IN_READ/HIL_AIN_READ hat `value` keine Bedeutung (siehe
    # HIL_READ_ACTIONS). PicoScope (PICO_*-Aktionen, siehe PICO_ACTIONS):
    # 1=Kanal A, 2=Kanal B.
    hil_channel: int = 1
    # Nur relevant bei action in READ_ACTIONS (HIL_READ_ACTIONS/
    # PICO_READ_ACTIONS): Variablenname, in den der gelesene Wert zusaetzlich
    # zur (optionalen) Pass/Fail-Pruefung geschrieben wird (siehe
    # testcase_runner.on_action_completed). Leer = nicht speichern. Damit
    # laesst sich eine microHIL-/PicoScope-Lesung als Bedingung in einem
    # spaeteren while/if verwenden (dort cond_source="variable" waehlen).
    store_var: str = ""

    # -- Ablaufsteuerung: Schritttyp-Diskriminator ------------------------
    # "action" (Standard, s.o.) | "loop" | "while" | "if" | "else" | "end"
    # | "set_var" | "inc_var". Bei allen Nicht-"action"-Typen spielen
    # device_kind/action/arb_* keine Rolle.
    step_type: str = STEP_TYPE_ACTION
    loop_count: int = 2         # nur "loop": Anzahl Durchlaeufe
    max_iterations: int = 1000  # nur "while": Endlosschleifen-Schutz, 0 = unbegrenzt
    var_name: str = ""          # nur "set_var"/"inc_var" (Zielvariable); `value` ist der Setz-/Inkrementwert

    # -- Bedingung (nur "while"/"if", siehe CONDITION_STEP_TYPES) --------
    cond_source: str = "measurement"   # "measurement" | "time" | "variable"
    cond_device_kind: str = "load"
    cond_device_id: str = ""           # leer = automatisch (einziges verbundenes Geraet dieser Art)
    cond_field: str = "voltage"        # "voltage" | "current" | "power"
    cond_op: str = "<"
    cond_value: float = 0.0
    cond_time_ref: str = "block"       # "block" (seit Blockstart) | "run" (seit Teststart)
    cond_var: str = ""                 # Variablenname bei cond_source=="variable"

    # -- Pass/Fail-Pruefung (optional, nur Aktionsschritte) ---------------
    # Nach Ablauf der Wartezeit (bzw. nach dem Signalende bei ARB-Schritten)
    # wird die erste danach eintreffende Messung des Schritt-Geraets gegen
    # [check_min, check_max] geprueft (siehe testcase_runner._finish_step).
    check_enabled: bool = False
    check_field: str = "voltage"  # "voltage" | "current" | "power" (siehe COND_FIELDS)
    check_min: float = 0.0
    check_max: float = 0.0
    check_abort: bool = False     # True = Lauf bei Verletzung abbrechen (wie Geraetefehler)

    # -- Format v3 (0.58.0, FP-5 a) ----------------------------------------
    # Parameter neuer Aktionen (UDS, Profile, XCP ...) statt je Feature eigener Felder
    params: dict = field(default_factory=dict)
    # Anforderungs-IDs, die dieser Schritt (mit seiner Pruefung) nachweist (FT-3)
    requirements: list = field(default_factory=list)
    # Felder aus einer neueren Programmversion, die hier unbekannt sind -- beim Speichern unveraendert
    # zurueckgeschrieben, damit Laden und Speichern nichts verliert
    extra: dict = field(default_factory=dict)
    # Verknuepfter Baustein (0.61.2, PI-49 b), nur am ersten Schritt des Bereichs:
    # {"block": Datei relativ zum Baustein-Ordner, "name": Bausteinname, "count": Zahl der Schritte}.
    # Die Datei enthaelt die Schritte zusaetzlich als Kopie (laeuft auch ohne Baustein-Datei).
    link: dict = field(default_factory=dict)


STEP_FIELDS = frozenset(f.name for f in fields(TestStep))
# Diese Felder bringt erst Format v3 mit
_V3_STEP_FIELDS = ("params", "requirements", "extra", "link")


def carry_v3_fields(target: TestStep, source: TestStep) -> TestStep:
    """Uebernimmt params/requirements/extra von `source` (der Editor baut Schritte aus seinen
    Eingabefeldern neu auf und kennt diese Felder nicht). Liefert `target`. `link` nicht: das
    setzt der Editor aus seinen Baustein-Gruppen."""
    target.params = dict(source.params)
    target.requirements = list(source.requirements)
    target.extra = dict(source.extra)
    return target


def arb_value(step: "TestStep", t: float) -> float:
    """Momentanwert des Arbiträrsignals von `step` zum Zeitpunkt t (Sekunden)."""
    if step.arb_shape == ARB_RAMP:
        frac = min(max(t / max(getattr(step, "duration", 0.0), 1e-9), 0.0), 1.0)
        value = step.arb_offset + (step.arb_amplitude - step.arb_offset) * frac
        _unit, lo, hi = ACTION_VALUE_RANGE.get(step.arb_target, ("", value, value))
        return min(max(value, lo), hi) if lo < hi else value
    period = 1.0 / max(step.arb_frequency, 1e-9)
    # Phasenanteil innerhalb der aktuellen Periode, 0..1 -- Grundlage fuer
    # square/triangle/sawtooth, die alle stueckweise-lineare bzw. stufige
    # Kurven ueber genau diesen Anteil beschreiben.
    phase_frac = (t % period) / period
    if step.arb_shape == "square":
        raw = 1.0 if phase_frac < step.arb_duty else -1.0
    elif step.arb_shape == "triangle":
        # 0 -> 1 (erste Haelfte), 1 -> 0 (zweite Haelfte) linear, auf -1..1 skaliert.
        raw = (4.0 * phase_frac - 1.0) if phase_frac < 0.5 else (3.0 - 4.0 * phase_frac)
    elif step.arb_shape == "sawtooth":
        # Linearer Anstieg -1..1 ueber die Periode, danach Sprung zurueck auf -1.
        raw = 2.0 * phase_frac - 1.0
    else:
        raw = math.sin(2.0 * math.pi * phase_frac)
    value = step.arb_offset + step.arb_amplitude * raw
    unit, lo, hi = ACTION_VALUE_RANGE.get(step.arb_target, ("", value, value))
    if lo < hi:
        value = min(max(value, lo), hi)
    return value


def is_arb_action(action_code: str) -> bool:
    return action_code in ARB_ACTIONS


def is_control_step(step: TestStep) -> bool:
    return step.step_type != STEP_TYPE_ACTION


def is_block_start(step: TestStep) -> bool:
    return step.step_type in BLOCK_START_TYPES


@dataclass
class BlockMatch:
    """Verknuepfung der drei Marker-Zeilen eines Kontrollfluss-Blocks.

    Unter allen drei Indizes (start_index, ggf. else_index, end_index) im
    `matching`-Dict von validate_structure() abgelegt, damit Runner/Editor von
    jeder der drei Zeilen aus die anderen nachschlagen koennen, ohne je nach
    Aufrufstelle unterschiedliche Lookup-Richtungen zu brauchen.
    """

    start_index: int
    else_index: int | None
    end_index: int


def validate_structure(
    steps: list[TestStep], abort_rules: bool = True,
) -> tuple[dict[int, BlockMatch], list[int], list[tuple[int, str]]]:
    """Prueft die Verschachtelung der Block-Marker (loop/while/if/else/end).

    Ein Stack-Scan ueber alle Schritte (auch deaktivierte -- die Struktur muss
    unabhaengig vom "enabled"-Flag konsistent sein, sonst koennte ein spaeteres
    Aktivieren einen unbalancierten Ablauf erzeugen). Rueckgabe:
      - matching: siehe BlockMatch, erreichbar ueber jede der drei Marker-Zeilen.
      - depths: Einrueckungstiefe je Zeile (0 = oberste Ebene) fuer die
        Editor-Darstellung; Start-/Sonst-/Ende-Zeile liegen auf der Tiefe des
        Blocks selbst, der Blockinhalt eine Ebene tiefer.
      - errors: (Zeilenindex, Fehlermeldung) fuer strukturelle Probleme --
        "end" ohne offenen Block, "else" ausserhalb/doppelt in einem "if",
        am Dateiende nicht geschlossene Bloecke; mit abort_rules auch die Regeln
        des Abbruch-Blocks (PI-76 a, siehe _abort_block_errors).
    """
    matching: dict[int, BlockMatch] = {}
    depths = [0] * len(steps)
    errors: list[tuple[int, str]] = []
    # Je offener Block: [start_index, kind, else_index-oder-None].
    stack: list[list] = []
    depth = 0

    for i, step in enumerate(steps):
        t = step.step_type
        if t in BLOCK_START_TYPES:
            depths[i] = depth
            stack.append([i, t, None])
            depth += 1
        elif t == "else":
            if not stack or stack[-1][1] != "if":
                errors.append((i, tr("„Sonst“ ohne zugehöriges „Wenn“")))
                depths[i] = depth
                continue
            if stack[-1][2] is not None:
                errors.append((i, tr("Mehrfaches „Sonst“ im selben „Wenn“-Block")))
                depths[i] = depth
                continue
            depth -= 1
            depths[i] = depth
            stack[-1][2] = i
            depth += 1
        elif t == "end":
            if not stack:
                errors.append((i, tr("„Ende“ ohne offenen Block")))
                depths[i] = depth
                continue
            depth -= 1
            depths[i] = depth
            start_index, _kind, else_index = stack.pop()
            match = BlockMatch(start_index=start_index, else_index=else_index, end_index=i)
            matching[start_index] = match
            matching[i] = match
            if else_index is not None:
                matching[else_index] = match
        else:
            depths[i] = depth

    for start_index, _kind, _else_index in stack:
        errors.append((start_index, tr("Block nicht geschlossen (fehlendes „Ende“)")))

    if abort_rules:
        errors.extend(_abort_block_errors(steps, matching, depths))
        errors.sort(key=lambda item: item[0])
    return matching, depths, errors


# -- Abbruch-Block (1.0.1, PI-76 a) und Abschaltung beim Abbruch (PI-79 a) --------------------------------------
#
# Ein Abbruch-Block enthaelt nur Schritte, die ohne Mensch, Programm oder Messung in begrenzter Zeit sicher
# durchlaufen: Geraeteaktionen, die einen Ausgang/Sollwert setzen (Netzteil, Last, microHIL, Funktionsgenerator,
# Batterie-Simulator, CAN-Frame/Restbus), und Warten. Nicht erlaubt: Pruefungen und Lese-Aktionen (koennen gerade
# im Fehlerfall scheitern), Bestaetigung/Freigabe (niemand muss beim Abbruch etwas tun), Oszilloskop, J-Link, UDS,
# XCP (lange Laufzeiten, kein Ausgang), Arbitraersignal (laeuft ueber die Schrittdauer), Variablen und Bloecke.
ABORT_BLOCK_MAX_S = 60.0
ABORT_BLOCK_DEVICE_KINDS = ("psu", "load", "hil", "fg", "battsim", "can")
# Geraetearten, die die Abschaltung kennt (device_worker._kill_*; CAN: Restbus anhalten)
OFF_DEVICE_KINDS = ("psu", "load", "hil", "fg", "battsim")


def abort_block_range(steps: list[TestStep]) -> tuple[int, int] | None:
    """(Start, Ende) des ersten Abbruch-Blocks (Indizes der Marker-Zeilen) oder None."""
    matching, _depths, _errors = validate_structure(steps, abort_rules=False)
    for i, step in enumerate(steps):
        if step.step_type == "on_abort" and i in matching:
            return i, matching[i].end_index
    return None


def abort_block_steps(steps: list[TestStep]) -> list[int]:
    """Indizes der aktiven Schritte im Abbruch-Block (leer = kein Block oder nur deaktivierte Schritte)."""
    span = abort_block_range(steps)
    if span is None or not steps[span[0]].enabled:
        return []
    return [i for i in range(span[0] + 1, span[1]) if steps[i].enabled and steps[i].step_type in ("action", "wait")]


def abort_step_problem(step: TestStep) -> str:
    """"" = darf im Abbruch-Block stehen, sonst der Grund."""
    if step.step_type == "wait":
        return ""
    if step.step_type != STEP_TYPE_ACTION:
        return tr("Im Abbruch-Block gehen nur Geräteaktionen und Warten")
    if step.device_kind not in ABORT_BLOCK_DEVICE_KINDS:
        return tr("{kind} geht im Abbruch-Block nicht", kind=kind_label(step.device_kind))
    if step.action in READ_ACTIONS or step.action in ARB_ACTIONS:
        return tr("{action} geht im Abbruch-Block nicht", action=action_label(step.device_kind, step.action))
    if step.check_enabled:
        return tr("Prüfungen gehen im Abbruch-Block nicht")
    return ""


def _abort_block_errors(steps: list[TestStep], matching: dict, depths: list[int]) -> list[tuple[int, str]]:
    errors: list[tuple[int, str]] = []
    starts = [i for i, s in enumerate(steps) if s.step_type == "on_abort"]
    for n, start in enumerate(starts):
        if n:
            errors.append((start, tr("Nur ein Abbruch-Block je Ablauf")))
            continue
        if depths[start] != 0:
            errors.append((start, tr("Der Abbruch-Block steht nur auf oberster Ebene, nicht in einem Block")))
            continue
        match = matching.get(start)
        if match is None:
            continue   # nicht geschlossen, schon gemeldet
        total = 0.0
        for i in range(start + 1, match.end_index):
            step = steps[i]
            problem = abort_step_problem(step)
            if problem:
                errors.append((i, problem))
            elif step.enabled:
                total += max(0.0, step.duration)
        if total > ABORT_BLOCK_MAX_S:
            errors.append((start, tr("Abbruch-Block dauert {seconds:g} s – höchstens {limit:g} s", seconds=total,
                                     limit=ABORT_BLOCK_MAX_S)))
    return errors


def switching_step(step: TestStep) -> bool:
    """Schaltet dieser (aktive Aktions-)Schritt ein Geraet, das die Abschaltung kennt? Lesen zaehlt nicht."""
    if step.step_type != STEP_TYPE_ACTION or not step.enabled:
        return False
    if step.device_kind == "can":
        return step.action == "RESTBUS_START"
    return step.device_kind in OFF_DEVICE_KINDS and step.action not in READ_ACTIONS


def switched_devices(steps: list[TestStep]) -> list[tuple[str, str]]:
    """(Geraeteart, device_id) aller Geraete, die der Ablauf schaltet (PI-79 a), in Reihenfolge des ersten
    Auftretens -- auch im Abbruch-Block, ohne Schritte in deaktivierten Bloecken. device_id "" = automatisch."""
    matching, _depths, _errors = validate_structure(steps, abort_rules=False)
    result: list[tuple[str, str]] = []
    index = 0
    while index < len(steps):
        step = steps[index]
        if step.step_type in BLOCK_START_TYPES and not step.enabled and index in matching:
            index = matching[index].end_index + 1
            continue
        if switching_step(step) and (step.device_kind, step.device_id) not in result:
            result.append((step.device_kind, step.device_id))
        index += 1
    return result


FG_WAVE_ACTION_NAMES = {"FG_WAVE_SINE": "Sinus", "FG_WAVE_SQUARE": "Rechteck", "FG_WAVE_PULSE": "Puls",
                        "FG_WAVE_TRIANGLE": "Dreieck", "FG_WAVE_DC": "DC"}


def fg_waveform_refusal(steps: list[TestStep]) -> tuple[int, str] | None:
    """PI-75 a/PI-80 a: (Index, Grund) des ersten Funktionsgenerator-Schritts, der an seiner Stelle nicht zur
    Kurvenform passt -- "Tastverhältnis setzen" bei einer anderen Form als Puls (JDS2915) bzw. Rechteck/Puls
    (Generator im UNI-T-Oszilloskop, 1.0.2), "Amplitude setzen" in DC. None = nichts statisch erkennbar.

    Bewusst vorsichtig: bekannt ist die Form nur nach einem "Wellenform …"-Schritt desselben Geraets und Kanals
    davor auf derselben Ebene; jede Blockzeile (Schleife, Wenn, Sonst, Ende, Ueberwachen, Abbruch-Block) loescht
    das Wissen, weil dort ein anderer Weg oder ein zweiter Durchlauf hinfuehren kann. Was hier nicht erkennbar
    ist, lehnt der Worker zur Laufzeit ab (Schritt scheitert)."""
    matching, _depths, _errors = validate_structure(steps, abort_rules=False)
    known: dict[tuple[str, int], str] = {}
    skip_until = -1
    for index, step in enumerate(steps):
        if index <= skip_until:
            continue
        if step.step_type in BLOCK_START_TYPES and not step.enabled and index in matching:
            skip_until = matching[index].end_index   # deaktivierter Block laeuft nicht
            known.clear()
            continue
        if step.step_type in BLOCK_START_TYPES or step.step_type in ("else", "end"):
            known.clear()
            continue
        if not step.enabled or step.step_type != STEP_TYPE_ACTION or step.device_kind != "fg":
            continue
        key = (step.device_id, int(step.hil_channel))
        # 1.0.2: Generator im UNI-T-Oszilloskop (an der Geraete-ID erkennbar) -- Tastgrad bei Rechteck und Puls
        module = module_for_device_id(step.device_id)
        if step.action in FG_WAVE_ACTION_NAMES:
            known[key] = step.action
        elif (step.action == "FG_DUTY" and key in known
              and FG_WAVE_ACTIONS[known[key]] not in module.DUTY_WAVEFORMS):
            wave = tr(module.waveform_name(FG_WAVE_ACTIONS[known[key]]))
            if module.DUTY_WAVEFORMS == (FG_WAVE_ACTIONS["FG_WAVE_PULSE"],):
                return index, tr("Schritt {n}: „Tastverhältnis setzen“ wirkt nur bei Wellenform Puls – Kanal "
                                 "{channel} steht hier auf {wave}", n=index + 1, channel=key[1], wave=wave)
            if FG_WAVE_ACTIONS["FG_WAVE_PULSE"] not in module.DUTY_WAVEFORMS:   # MHS-5200A (1.0.3)
                return index, tr("Schritt {n}: „Tastverhältnis setzen“ wirkt nur bei Wellenform Rechteck – Kanal "
                                 "{channel} steht hier auf {wave}", n=index + 1, channel=key[1], wave=wave)
            return index, tr("Schritt {n}: „Tastverhältnis setzen“ wirkt nur bei Rechteck und Puls – Kanal "
                             "{channel} steht hier auf {wave}", n=index + 1, channel=key[1], wave=wave)
        elif step.action == "FG_AMPL" and known.get(key) == "FG_WAVE_DC":
            return index, tr("Schritt {n}: in DC gibt es keine Amplitude – die Spannung gibt „Offset setzen“ vor "
                             "(Kanal {channel})", n=index + 1, channel=key[1])
    return None


def abort_block_devices(steps: list[TestStep]) -> list[tuple[str, str]]:
    """(Geraeteart, device_id) der Aktionen im Abbruch-Block, in Reihenfolge des ersten Auftretens."""
    result: list[tuple[str, str]] = []
    for i in abort_block_steps(steps):
        step = steps[i]
        if step.step_type == STEP_TYPE_ACTION and (step.device_kind, step.device_id) not in result:
            result.append((step.device_kind, step.device_id))
    return result


def condition_summary(step: TestStep) -> str:
    """Anzeigetext einer Bedingung (Zeile/Statuszeile), z.B.

    "Last (automatisch): Spannung < 3.0 V", "Zeit seit Blockstart ≥ 3600 s",
    "i < 10". Kennt keine Geraete-Anzeigenamen (dafuer fehlt der Kontext) --
    der Editor zeigt bei bekannten Geraeten stattdessen deren Label an.
    """
    op = COND_OP_LABELS.get(step.cond_op, step.cond_op)
    if step.cond_source == "measurement":
        device = (
            step.cond_device_id
            if step.cond_device_id
            else tr("{kind} (automatisch)", kind=kind_label(step.cond_device_kind))
        )
        if step.cond_device_kind in ("can", "xcp"):
            # cond_field ist hier kein fester Code, sondern der frei
            # eingegebene Signalpfad "Nachricht.Signal" (BUGS_GESCHLOSSEN.md
            # #35) -- bereits menschenlesbar, keine Uebersetzung/Einheit.
            field = step.cond_field or "?"
            unit = ""
        else:
            field_labels = COND_FIELD_LABELS if step.cond_device_kind != "hil" else HIL_CHECK_FIELD_LABELS
            field = tr(field_labels.get(step.cond_field, step.cond_field))
            if step.cond_device_kind == "hil":
                field = f"{field} {step.hil_channel}"
            unit = COND_FIELD_UNITS.get(step.cond_field, "")
        return tr(
            "{device}: {field} {op} {value:g} {unit}",
            device=device, field=field, op=op, value=step.cond_value, unit=unit,
        ).rstrip()
    if step.cond_source == "time":
        ref = tr("seit Blockstart") if step.cond_time_ref == "block" else tr("seit Teststart")
        return tr("Zeit {ref} {op} {value:g} s", ref=ref, op=op, value=step.cond_value)
    if step.cond_source == "variable":
        return f"{step.cond_var or '?'} {op} {step.cond_value:g}"
    return ""


def monitor_source(step: TestStep, labels: dict | None = None) -> tuple[str, str]:
    """(Quelle, Einheit) eines Blocks "Ueberwachen" (FT-7), z. B. ("Netzteil (automatisch): Spannung", "V").
    labels: device_id -> Anzeigename (Bericht), sonst steht die Kennung da."""
    device = ((labels or {}).get(step.cond_device_id) or step.cond_device_id
              or tr("{kind} (automatisch)", kind=kind_label(step.cond_device_kind)))
    if step.cond_device_kind in ("can", "xcp"):   # Signalpfad bzw. A2L-Messgroesse als Text
        return f"{device}: {step.cond_field or '?'}", ""
    field_labels = COND_FIELD_LABELS if step.cond_device_kind != "hil" else HIL_CHECK_FIELD_LABELS
    field = tr(field_labels.get(step.cond_field, step.cond_field))
    if step.cond_device_kind == "hil":
        field = f"{field} {step.hil_channel}"
    return f"{device}: {field}", COND_FIELD_UNITS.get(step.cond_field, "")


def monitor_summary(step: TestStep, labels: dict | None = None) -> str:
    import timing_checks
    config = (step.params or {}).get("monitor")
    source, unit = monitor_source(step, labels)
    text = timing_checks.summary(config, source, unit)
    return text + (" · " + tr("abbrechen") if timing_checks.clean_config(config)["abort"] else "")


def confirm_text(step: TestStep) -> str:
    """Text eines Bestaetigungsschritts (PI-71 a)."""
    return str((step.params or {}).get("text") or "").strip()


def wait_since_actions(device_kind: str) -> list[str]:
    """Aktionen, auf die sich "Warten seit" beziehen kann: alle der Geraeteart ausser Lesen und Signal."""
    return [code for code in DEVICE_ACTIONS.get(device_kind, {})
            if code not in READ_ACTIONS and code not in ARB_ACTIONS]


def wait_since_summary(step: TestStep, device: str = "") -> str:
    """"≥ 65 s seit Ausgang EIN (Netzteil 1)" (PI-71 a). device: Anzeigename, sonst Kennung/automatisch."""
    device = device or step.device_id or tr("{kind} (automatisch)", kind=kind_label(step.device_kind))
    return tr("≥ {seconds:g} s seit {action} ({device})", seconds=step.duration, device=device,
              action=action_label(step.device_kind, step.action))


RELEASE_KEY_MAX = 60   # Laenge der Freigabe-Kennung (Editor; REST nimmt bis zu 100 Zeichen an)


def release_key(step: TestStep) -> str:
    """Kennung eines Schritts "Warten auf Freigabe" (PI-74 a), "" = keine."""
    return str((step.params or {}).get("key") or "").strip()


def release_summary(step: TestStep) -> str:
    """"„flash_ok“ (≤ 30 s)" bzw. "(≤ 30 s)" ohne Kennung (PI-74 a)."""
    key = release_key(step)
    limit = tr("≤ {seconds:g} s", seconds=step.duration)
    return f"„{key}“ ({limit})" if key else f"({limit})"


def check_unit(step: TestStep) -> str:
    """Einheit des geprueften Werts; beim Oszilloskop-Warteschritt die des gewaehlten Kennwerts (PI-72 a)."""
    if step.check_field == SCOPE_CHECK_FIELD:
        return scope_unit(step.params)
    return COND_FIELD_UNITS.get(step.check_field, "")


def check_summary(step: TestStep) -> str:
    """Anzeigetext einer Pass/Fail-Pruefung, z.B. "U: 11.8–12.2 V".

    Leer, wenn keine Pruefung aktiv ist. Bewusst sprachunabhaengig
    (Kurzsymbol + Einheit statt uebersetzter Messgroessen-Namen), damit die
    schmale Tabellenspalte nicht ueberlaeuft.
    """
    if not step.check_enabled:
        return ""
    symbol = CHECK_FIELD_SYMBOLS.get(step.check_field, step.check_field)
    if step.check_field == SCOPE_CHECK_FIELD:
        symbol = str((step.params or {}).get("measurement") or "vmax")
    unit = check_unit(step)
    return f"{symbol}: {step.check_min:g}–{step.check_max:g} {unit}".rstrip()


def clean_meta(meta: dict | None) -> dict:
    """Ablauf-Eigenschaften in fester Form; leere Eintraege fallen weg, unbekannte bleiben erhalten."""
    result = {}
    for key, value in (meta or {}).items():
        if key == "requirements":
            value = [str(r).strip() for r in (value or []) if str(r).strip()]
        elif key == "description":
            value = str(value or "").strip()
        elif key in ("source_sink", "all_off_at_end"):
            value = bool(value)
        if value in ("", [], False, None, {}):
            continue
        result[key] = value
    return result


def _step_to_item(step: TestStep, v3: bool) -> dict:
    item = asdict(step)
    extra = item.pop("extra")
    if not item.get("link"):
        item.pop("link")
    if not v3:
        item.pop("params")
        item.pop("requirements")
        item.pop("link", None)
        return item
    for key, value in extra.items():
        item.setdefault(key, value)
    return item


def needs_v3(steps: list[TestStep], meta: dict | None = None) -> bool:
    return bool(clean_meta(meta)) or any(step.params or step.requirements or step.extra or step.link
                                         for step in steps)


def needs_v4(steps: list[TestStep]) -> bool:
    return any(step.step_type in V4_STEP_TYPES for step in steps)


def needs_v5(steps: list[TestStep]) -> bool:
    return any(step.step_type == STEP_TYPE_ACTION and step.action in V5_ACTIONS for step in steps)


def needs_v6(steps: list[TestStep]) -> bool:
    return any(step.step_type in V6_STEP_TYPES for step in steps)


def needs_v7(steps: list[TestStep]) -> bool:
    return any(step.step_type in V7_STEP_TYPES for step in steps)


def needs_v8(steps: list[TestStep]) -> bool:
    return any(step.step_type == STEP_TYPE_ACTION and step.action in V8_ACTIONS for step in steps)


def testcase_payload(steps: list[TestStep], known_devices: dict | None = None, meta: dict | None = None) -> dict:
    """Dateiinhalt eines Ablaufs (auch fuer REST/Kommandozeile, ohne Datei)."""
    v8 = needs_v8(steps)
    v7 = v8 or needs_v7(steps)
    v6 = v7 or needs_v6(steps)
    v5 = v6 or needs_v5(steps)
    v4 = v5 or needs_v4(steps)
    v3 = v4 or needs_v3(steps, meta)
    payload = {
        "format": "labor-testcase",
        "version": (FILE_FORMAT_VERSION if v8 else _V7 if v7 else _V6 if v6 else _V5 if v5 else _V4 if v4 else _V3 if v3
                    else _V2),
        "steps": [_step_to_item(step, v3) for step in steps],
        "devices": device_map(steps, known_devices or {}),
    }
    if v3 and clean_meta(meta):
        payload["meta"] = clean_meta(meta)
    return payload


def save_steps(steps: list[TestStep], path: Path, known_devices: dict | None = None,
               meta: dict | None = None) -> None:
    payload = testcase_payload(steps, known_devices, meta)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


# -- Geraete zwischen Rechnern zuordnen (Raspberry Pi und PC, 10.11.2026) ---
#
# Testablaeufe nennen Geraete per device_id. Die ist nur bei Geraeten mit
# eindeutiger USB-Seriennummer auf jedem Rechner gleich (z.B. "psu:0001");
# sonst haengt sie am Anschluss ("psu:COM6" am PC, "psu:usb-1-1.2:1.0" am Pi),
# und CAN-IDs nennen den Adapter ("can:vector:..." vs. "can:socketcan:can0").
# Deshalb steht in der Datei zusaetzlich der Name jedes verwendeten Geraets
# ("devices"); beim Laden wird eine hier unbekannte ID dem bekannten Geraet
# gleicher Art und gleichen Namens zugeordnet. Aeltere Programmversionen
# lesen nur "steps" und ignorieren den Eintrag.


def _used_device_ids(steps: list[TestStep]) -> set[str]:
    return {i for step in steps for i in (step.device_id, step.cond_device_id) if i}


def device_map(steps: list[TestStep], known_devices: dict) -> dict:
    """{device_id: {"kind", "label"}} fuer alle in `steps` verwendeten Geraete,
    soweit `known_devices` (device_id -> (kind, label)) sie kennt."""
    result = {}
    for device_id in sorted(_used_device_ids(steps)):
        if device_id in known_devices:
            kind, label = known_devices[device_id]
            result[device_id] = {"kind": kind, "label": label}
    return result


def remap_devices(steps: list[TestStep], file_devices: dict, known_devices: dict) -> dict[str, str]:
    """Ordnet in `steps` jede hier unbekannte device_id dem einzigen bekannten
    Geraet gleicher Art und gleichen Namens zu (aendert `steps`). Kein oder mehr
    als ein Treffer: ID bleibt (Zeile zeigt "nicht verbunden"). Liefert alt -> neu."""
    mapping: dict[str, str] = {}
    for old_id in _used_device_ids(steps):
        entry = file_devices.get(old_id)
        if old_id in known_devices or not isinstance(entry, dict):
            continue
        label = str(entry.get("label", "")).strip()
        if not label:
            continue
        matches = [device_id for device_id, (kind, known_label) in known_devices.items()
                   if kind == entry.get("kind") and known_label.strip() == label]
        if len(matches) == 1:
            mapping[old_id] = matches[0]
    for step in steps:
        step.device_id = mapping.get(step.device_id, step.device_id)
        step.cond_device_id = mapping.get(step.cond_device_id, step.cond_device_id)
    return mapping


def load_device_map(path: Path) -> dict:
    """Der "devices"-Eintrag einer Testablauf- oder Baustein-Datei ({} bei aelteren Dateien)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    devices = data.get("devices") if isinstance(data, dict) else None
    return devices if isinstance(devices, dict) else {}


def _steps_from_items(items: list[dict]) -> list[TestStep]:
    steps = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(tr("Ungültiger Schritt in der Datei: {item}", item=str(item)[:60]))
        item = dict(item)
        if "device" in item and "device_kind" not in item:
            legacy = item.pop("device")
            item["device_kind"] = _LEGACY_DEVICE_KIND.get(legacy, legacy)
            item.setdefault("device_id", "")
        # Unbekannte Felder (neuere Programmversion) nicht verwerfen, sondern mitfuehren (Format v3)
        extra = dict(item.pop("extra", None) or {})
        for key in [k for k in item if k not in STEP_FIELDS]:
            extra[key] = item.pop(key)
        if extra:
            _log.info("Testablauf: unbekannte Schrittfelder bleiben erhalten: %s", ", ".join(sorted(extra)))
        if not isinstance(item.get("params", {}), dict):
            raise ValueError(tr("„params“ muss ein Objekt sein"))
        if not isinstance(item.get("requirements", []), list):
            raise ValueError(tr("„requirements“ muss eine Liste sein"))
        if not isinstance(item.get("link", {}), dict):
            raise ValueError(tr("„link“ muss ein Objekt sein"))
        steps.append(TestStep(**item, extra=extra))
    return steps


def load_testcase(path: Path) -> tuple[list[TestStep], dict]:
    """Schritte und Ablauf-Eigenschaften ("meta", siehe TESTCASE_META_KEYS) einer Datei."""
    return testcase_from_data(json.loads(path.read_text(encoding="utf-8")))


def testcase_from_data(data) -> tuple[list[TestStep], dict]:
    if isinstance(data, list):
        return _steps_from_items(data), {}   # Altes Dateiformat (v1): nacktes Array ohne Umschlag.
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        raise ValueError(tr("Keine Testablauf-Datei"))
    version = int(data.get("version", 0))
    if version > FILE_FORMAT_VERSION:
        raise ValueError(
            tr(
                "Testablauf-Datei stammt aus einer neueren Programmversion "
                "(Format {version}) und kann nicht geladen werden.",
                version=version,
            )
        )
    meta = data.get("meta") or {}
    if not isinstance(meta, dict):
        raise ValueError(tr("„meta“ muss ein Objekt sein"))
    return _steps_from_items(data["steps"]), clean_meta(meta)


def load_steps(path: Path) -> list[TestStep]:
    return load_testcase(path)[0]


def save_block(steps: list[TestStep], name: str, path: Path, known_devices: dict | None = None) -> None:
    """Speichert einen (typischerweise per SaveBlockDialog ausgewaehlten)
    Ausschnitt von Schritten als benannten, wiederverwendbaren Baustein --
    eigenes Dateiformat statt save_steps(), da ein Baustein zusaetzlich einen
    Namen traegt und kein vollstaendiger, eigenstaendig lauffaehiger
    Testablauf sein muss (z.B. ein einzelner Block-Rumpf ohne Start/Ende)."""
    # Bausteine bleiben Format 1; Felder aus v3 nur, wenn ein Schritt sie traegt (aeltere Versionen
    # koennten den Baustein dann nicht laden, aber auch nichts damit anfangen)
    steps = [replace(step, link={}) for step in steps]   # Bausteine sind flach (keine Verknuepfung in sich)
    v8 = needs_v8(steps)   # Multimeter -> Format 7
    v7 = v8 or needs_v7(steps)   # PI-76 a: Abbruch-Block -> Format 6
    v6 = v7 or needs_v6(steps)   # PI-74 a: Warten auf Freigabe -> Format 5
    v5 = v6 or needs_v5(steps)   # PI-72 a: Oszilloskop-Schritte -> Format 4
    v4 = v5 or needs_v4(steps)   # PI-71 a: Bestaetigung/Warten seit -> Format 3, aeltere Versionen lehnen ab
    v3 = v4 or needs_v3(steps)
    payload = {
        "format": "labor-testcase-block",
        "version": BLOCK_FILE_FORMAT_VERSION + (
            6 if v8 else 5 if v7 else 4 if v6 else 3 if v5 else 2 if v4 else 1 if v3 else 0),
        "name": name,
        "steps": [_step_to_item(step, v3) for step in steps],
        "devices": device_map(steps, known_devices or {}),
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def load_block(path: Path) -> tuple[str, list[TestStep]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    version = int(data.get("version", 0))
    if version > BLOCK_FILE_FORMAT_VERSION + 6:
        raise ValueError(
            tr(
                "Baustein-Datei stammt aus einer neueren Programmversion "
                "(Format {version}) und kann nicht geladen werden.",
                version=version,
            )
        )
    name = str(data.get("name") or path.stem)
    return name, _steps_from_items(data.get("steps", []))


def kind_label(device_kind: str) -> str:
    return tr(DEVICE_KIND_LABELS.get(device_kind, device_kind))


def action_label(device_kind: str, action_code: str) -> str:
    # .get(device_kind, {}) statt Subscript: analog zu kind_label() oben --
    # device_kind kann bei einem aus einer gespeicherten Testablauf-Datei
    # geladenen, aktuell unbekannten Geraet nicht in DEVICE_ACTIONS stehen
    # (siehe BUGS_OFFEN.md #29). action_code kommt dann unveraendert zurueck,
    # genau wie beim bestehenden Fallback fuer einen unbekannten Aktionscode.
    base_label = DEVICE_ACTIONS.get(device_kind, {}).get(action_code)
    return tr(base_label) if base_label is not None else action_code


# -- Verknuepfte Bausteine (0.61.2, PI-49 b) ------------------------------------
#
# "Baustein einfuegen" verweist auf die Baustein-Datei, statt die Schritte zu kopieren: der erste Schritt des
# Bereichs traegt `link`, die Schritte stehen zusaetzlich als Kopie in der Ablauf-Datei. Beim Laden ersetzt der
# aktuelle Inhalt der Baustein-Datei den Bereich; fehlt sie oder ist sie unlesbar, laeuft die Kopie.

def block_ref(path: Path, blocks_dir: Path) -> str:
    """Verweis auf eine Baustein-Datei: relativ zum Baustein-Ordner (PC und Pi teilen ihn), sonst absolut."""
    try:
        return Path(path).resolve().relative_to(Path(blocks_dir).resolve()).as_posix()
    except (ValueError, OSError):
        return str(path)


def block_path(ref: str, blocks_dir: Path) -> Path:
    path = Path(ref)
    return path if path.is_absolute() else Path(blocks_dir) / path


def link_count(steps: list[TestStep], index: int) -> int:
    """Zahl der Schritte des an `index` beginnenden verknuepften Bereichs (auf das Ablaufende begrenzt)."""
    try:
        count = int(steps[index].link.get("count", 1))
    except (TypeError, ValueError):
        count = 1
    return max(1, min(count, len(steps) - index))


def resolve_links(steps: list[TestStep], file_devices: dict,
                  blocks_dir: Path) -> tuple[list[TestStep], dict, list[str]]:
    """Ersetzt verknuepfte Bereiche durch den aktuellen Inhalt ihrer Baustein-Datei. Liefert (Schritte,
    Geraetenamen der Ablauf-Datei ergaenzt um die der Bausteine, Probleme)."""
    result: list[TestStep] = []
    devices = dict(file_devices)
    problems: list[str] = []
    index = 0
    while index < len(steps):
        step = steps[index]
        if not step.link:
            result.append(step)
            index += 1
            continue
        count = link_count(steps, index)
        link = dict(step.link, count=count)
        ref = str(link.get("block", ""))
        try:
            path = block_path(ref, blocks_dir)
            name, block_steps = load_block(path)
            block_devices = load_device_map(path)
            if not block_steps:
                raise ValueError(tr("leer"))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            label = link.get("name") or ref
            reason = (tr("Datei fehlt") if isinstance(exc, FileNotFoundError)
                      else exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc))
            problems.append(tr("Baustein „{name}“ nicht lesbar ({error}) – gespeicherte Kopie verwendet",
                               name=label, error=reason))
            _log.warning("Verknuepfter Baustein %s: %s -- Kopie aus der Ablauf-Datei", ref, exc)
            result.append(replace(step, link=link))
            result.extend(steps[index + 1:index + count])
            index += count
            continue
        for block_step in block_steps:
            block_step.link = {}
        block_steps[0].link = {"block": ref, "name": name, "count": len(block_steps)}
        for device_id, entry in block_devices.items():
            devices.setdefault(device_id, entry)
        result.extend(block_steps)
        index += count
    return result, devices, problems


def load_testcase_linked(path: Path, blocks_dir: Path) -> tuple[list[TestStep], dict, dict, list[str]]:
    """Wie load_testcase, mit aufgeloesten Bausteinen: (Schritte, meta, Geraetenamen, Probleme)."""
    steps, meta = load_testcase(path)
    steps, devices, problems = resolve_links(steps, load_device_map(path), blocks_dir)
    return steps, meta, devices, problems
