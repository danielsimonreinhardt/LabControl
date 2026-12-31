"""Gemeinsamer Katalog aller Messgroessen: Anzeigename und Einheit je
(Geraeteart, Feld), plus die bevorzugte Feldreihenfolge je Geraeteart.

Warum ueberhaupt ein eigenes Modul: die Netzwerk-Freigabe (siehe
share_api.py) laeuft in einem eigenen Thread und darf deshalb KEIN Qt und
kein Widget-Modul der App importieren -- sie braucht aber Namen und
Einheiten. Ohne dieses Modul muesste sie dashboard.py (71 kB Widgets samt
qtawesome) oder timeline_tab.py importieren, nur um zu erfahren, dass
Spannung in Volt gemessen wird. Dieses Modul importiert ausser den
Kanalzahl-Konstanten aus microhil/driver.py nichts.

Bewusster Haltepunkt: dashboard.FIELD_DEFS und recording.FIELD_INFO bleiben
unangetastet. Beide sind anzeige- bzw. exportseitig (dashboard: nur nach
field_key ohne Geraeteart, weil ein Panel seine Art ohnehin kennt;
recording: flaches Mapping fuer CSV-Spalten/MF4-Kanalnamen). Sie hier
mitzuziehen waere ein eigener, riskanterer Umbau ohne Nutzen fuer die
Netzwerk-Freigabe -- wer das spaeter angeht, faengt bei diesem Kommentar an.
"""
from __future__ import annotations

from jds66xx.driver import STALE_TIMEOUT_S as FG_STALE_TIMEOUT_S
from rigol_dm858e.driver import QUANTITIES as DMM_QUANTITIES, STALE_TIMEOUT_S as DMM_STALE_TIMEOUT_S
from microhil.driver import AIN_COUNT, IN_COUNT, OUT_COUNT, PWR12_COUNT, RELAY_COUNT
from verbund_ids import split as split_device_id

# -- Plotbare Signale (Verlauf-Tab) ---------------------------------------
# field_key -> (deutscher Basis-Anzeigename, Einheit); die Einheit ist
# sprachunabhaengig und wird NICHT ueber i18n.tr uebersetzt.
#
# Diese drei Dicts und KIND_FIELDS sind woertlich aus timeline_tab.py
# hierher gezogen und muessen genau so bleiben: der Verlauf-Tab plottet
# numerische Reihen, ein nicht-numerisches Feld wie "mode" wuerde dort als
# waehlbares Signal auftauchen und beim Zeichnen scheitern.
LOAD_SIGNAL_FIELDS = {
    "voltage": ("Spannung", "V"),
    "current": ("Strom", "A"),
    "power": ("Leistung", "W"),
}
PSU_SIGNAL_FIELDS = {
    "voltage": ("Spannung", "V"),
    "current": ("Strom", "A"),
}
# microHIL-Kanaele (BUGS_GESCHLOSSEN.md #33) -- Kanalzahlen aus
# microhil/driver.py statt hart verdrahtet, damit eine spaetere Aenderung
# dort nicht hier separat nachgezogen werden muss. Digitalkanaele (IN/OUT/
# REL) sind 0/1-Werte ohne Einheit.
HIL_SIGNAL_FIELDS = {
    **{f"ain{n}": (f"Analogeingang {n}", "mV") for n in range(1, AIN_COUNT + 1)},
    **{f"pwr12_{n}_current": (f"12V-Ausgang {n} Strom", "mA") for n in range(1, PWR12_COUNT + 1)},
    **{f"in{n}": (f"Digitaleingang {n}", "") for n in range(1, IN_COUNT + 1)},
    **{f"out{n}": (f"Digitalausgang {n}", "") for n in range(1, OUT_COUNT + 1)},
    **{f"rel{n}": (f"Relais {n}", "") for n in range(1, RELAY_COUNT + 1)},
}
# Multimeter (1.0.14): je Messgroesse ein eigenes Feld mit fester Einheit -- schaltet das Geraet von Volt auf Ohm
# um, laeuft die Spannungskurve nicht mit Ohm-Werten weiter.
DMM_SIGNAL_FIELDS = {key: (name, unit) for key, (name, unit, _factor) in DMM_QUANTITIES.items()}
KIND_FIELDS = {"load": LOAD_SIGNAL_FIELDS, "psu": PSU_SIGNAL_FIELDS, "hil": HIL_SIGNAL_FIELDS,
               "dmm": DMM_SIGNAL_FIELDS}

# -- Nicht plotbare Zusatzfelder ------------------------------------------
# Zustandsfelder, die es NUR ueber die Netzwerk-Freigabe und im Dashboard
# gibt, nicht im Verlauf-Tab (siehe KIND_FIELDS oben): Textwerte bzw.
# monoton steigende Zaehler, die als Kurve nichts hergeben.
LOAD_STATE_FIELDS = {"mode": ("Modus", ""), "input": ("Eingang", ""),
                     # seit 0.56.0 (PI-43 b): zuletzt gesetzter Sollwert und sein Modus (CURR/VOLT/RES/POW)
                     "setpoint": ("Sollwert", ""), "setpoint_mode": ("Sollwert-Modus", "")}
# output/set_* seit 0.52.0: der Verbund-Partner zeigt damit Ausgangszustand und Sollwerte in seiner Kachel
PSU_STATE_FIELDS = {"mode": ("Modus", ""), "output": ("Ausgang", ""),
                    "set_voltage": ("Sollspannung", "V"), "set_current": ("Strombegrenzung", "A"),
                    # 1.0.1 (PI-81 a): 1 = beim Verbinden mit Ausgang EIN vorgefunden, bis ueber LabControl geschaltet
                    "found_on": ("Beim Verbinden EIN", "")}
CAN_STATE_FIELDS = {
    "tx_count": ("Gesendet", ""),
    "rx_count": ("Empfangen", ""),
}
# model/serial seit 1.0.1 (PI-67 a): der Verbund-Partner zeigt damit dieselbe Kachel
PICOSCOPE_STATE_FIELDS = {"status": ("Status", ""), "model": ("Modell", ""), "serial": ("Seriennummer", "")}
# J-Link (1.0.1, PI-67 a): Stand der letzten Bedienung (jlink_service), fuer die Anzeige beim Verbund-Partner.
# result: 1 = ok, 0 = Fehler, leer = noch keine Bedienung; busy: 1 waehrend eine Bedienung laeuft.
JLINK_STATE_FIELDS = {
    "target": ("Ziel", ""), "interface": ("Schnittstelle", ""), "speed": ("Takt", "kHz"), "core": ("Kern", ""),
    "vtref": ("Zielspannung", "V"), "busy": ("Läuft", ""), "action": ("Aktion", ""), "result": ("Ergebnis", ""),
    "message": ("Meldung", ""), "time": ("Uhrzeit", ""), "file": ("Datei", ""),
}
# Funktionsgenerator: je Kanal Ausgang (0/1), Wellenform (Text), Frequenz,
# Amplitude (Spitze-Spitze), Offset, Tastverhaeltnis; dazu die Phase. Nicht im
# Verlauf-Tab plotbar (siehe KIND_FIELDS) -- es sind Einstellungen, keine
# Messwerte.
FG_STATE_FIELDS = {
    **{f"out{n}": (f"Ausgang {n}", "") for n in (1, 2)},
    **{f"wave{n}": (f"Wellenform {n}", "") for n in (1, 2)},
    **{f"freq{n}": (f"Frequenz {n}", "Hz") for n in (1, 2)},
    **{f"ampl{n}": (f"Amplitude {n}", "V") for n in (1, 2)},
    **{f"offs{n}": (f"Offset {n}", "V") for n in (1, 2)},
    **{f"duty{n}": (f"Tastverhältnis {n}", "%") for n in (1, 2)},
    "phase": ("Phase", "°"),
    # 1.0.2 (PI-88 b): welcher Generator (Treibermodul, fg_profiles) -- leer/fehlt = JDS2915; nur beim
    # Generator im UNI-T-Oszilloskop Modulation und Lastwiderstand (Namen wie unit_mso_awg.driver.PARAM_FIELDS)
    "profile": ("Gerätetyp", ""),
    "mode": ("Modulation", ""),
    "load": ("Lastwiderstand", "Ω"),
    "mod_wave": ("Modulationsform", ""),
    "mod_freq": ("Modulationsfrequenz", "Hz"),
    "am_depth": ("AM-Tiefe", "%"),
    "fm_dev": ("FM-Hub", "Hz"),
    "fsk_rate": ("Umtastrate", "Hz"),
    "fsk_freq": ("Sprungfrequenz", "Hz"),
    "sweep_type": ("Wobbelart", ""),
    "sweep_start": ("Startfrequenz", "Hz"),
    "sweep_stop": ("Stoppfrequenz", "Hz"),
    "sweep_time": ("Wobbelzeit", "s"),
}
# Multimeter: Einstellungen und Ueberlauf (1 = Messwert ausserhalb des Bereichs, das Feld der Messgroesse ist leer)
DMM_STATE_FIELDS = {
    "function": ("Messfunktion", ""), "overload": ("Überlauf", ""), "range": ("Messbereich", ""),
    "range_auto": ("Bereichsautomatik", ""), "speed": ("Messgeschwindigkeit", ""), "model": ("Modell", ""),
}
FG_PARAM_FIELD_ORDER = ["profile", "mode", "load", "mod_wave", "mod_freq", "am_depth", "fm_dev", "fsk_rate",
                        "fsk_freq", "sweep_type", "sweep_start", "sweep_stop", "sweep_time"]
# Batterie-Simulator (seit 0.22.0): Zustand und je Zelle Istwert, Sollwert und
# gemeldete Freigabe. 14 bestueckte Zellen (battsim.driver.CELL_COUNT), hier
# als Zahl statt Import -- dieses Modul soll ausser microhil nichts ziehen.
BATTSIM_CELL_COUNT = 14
BATTSIM_STATE_FIELDS = {
    "status": ("Zustand", ""),
    "output": ("Ausgang", ""),
    "remote": ("Fernsteuerung", ""),
    "stack_voltage": ("Stapelspannung", "V"),
    "voltage_limit": ("Grenzwert je Zelle", "V"),
    # Statusbotschaft 0x121 der neuen Firmware (BattSimFW); bei der alten bleibt der Wert leer
    "fail_reason": ("FAIL-Grund", ""),
    "controller": ("Regler", ""),
    "supply_current": ("Versorgungsstrom", "A"),
    "fw_version": ("Firmware", ""),
    # PI-28: ein anderer Teilnehmer sendet 0x130 (1) -- dann ist "Fernsteuerung EIN" hier gesperrt
    "foreign_sender": ("Anderer 0x130-Sender", ""),
    **{f"cell{n}_voltage": (f"Zelle {n} Istwert", "V") for n in range(1, BATTSIM_CELL_COUNT + 1)},
    **{f"cell{n}_setpoint": (f"Zelle {n} Sollwert", "V") for n in range(1, BATTSIM_CELL_COUNT + 1)},
    **{f"cell{n}_on": (f"Zelle {n} ein", "") for n in range(1, BATTSIM_CELL_COUNT + 1)},
    **{f"cell{n}_status": (f"Zelle {n} Status", "") for n in range(1, BATTSIM_CELL_COUNT + 1)},
}

# -- Flacher Gesamtkatalog fuer die Netzwerk-Freigabe ---------------------
# (kind, field) -> (deutscher Basis-Anzeigename, Einheit). Anders als
# dashboard.FIELD_DEFS zusaetzlich nach Geraeteart geschluesselt: "voltage"
# heisst bei Last und Netzteil zwar gleich, aber ein Feldname ist nur
# zusammen mit der Geraeteart eindeutig (vgl. "mode", das bei der Last aus
# LOAD_MODE_SHORT kommt und beim Netzteil aus dem CC/CV-Flag).
FIELD_DEFS: dict[tuple[str, str], tuple[str, str]] = {
    **{("load", f): v for f, v in {**LOAD_SIGNAL_FIELDS, **LOAD_STATE_FIELDS}.items()},
    **{("psu", f): v for f, v in {**PSU_SIGNAL_FIELDS, **PSU_STATE_FIELDS}.items()},
    **{("can", f): v for f, v in CAN_STATE_FIELDS.items()},
    **{("hil", f): v for f, v in HIL_SIGNAL_FIELDS.items()},
    **{("picoscope", f): v for f, v in PICOSCOPE_STATE_FIELDS.items()},
    **{("scpiscope", f): v for f, v in PICOSCOPE_STATE_FIELDS.items()},
    **{("fg", f): v for f, v in FG_STATE_FIELDS.items()},
    **{("battsim", f): v for f, v in BATTSIM_STATE_FIELDS.items()},
    **{("dmm", f): v for f, v in {**DMM_SIGNAL_FIELDS, **DMM_STATE_FIELDS}.items()},
    **{("jlink", f): v for f, v in JLINK_STATE_FIELDS.items()},
}

# Anzeigereihenfolge je Geraeteart -- bestimmt, in welcher Reihenfolge die
# Felder in der JSON-Antwort und auf dem ESP32-Display stehen. Bewusst
# dieselbe Reihenfolge wie die Dashboard-Kacheln (dashboard.LOAD_FIELD_KEYS
# etc.), damit ein externes Display und die Kachel daneben gleich aussehen.
KIND_FIELD_ORDER: dict[str, list[str]] = {
    "load": ["voltage", "current", "power", "mode", "input", "setpoint", "setpoint_mode"],
    "psu": ["voltage", "current", "mode", "output", "set_voltage", "set_current", "found_on"],
    "can": ["tx_count", "rx_count"],
    "hil": list(HIL_SIGNAL_FIELDS),
    "picoscope": list(PICOSCOPE_STATE_FIELDS),
    "scpiscope": list(PICOSCOPE_STATE_FIELDS),
    "jlink": list(JLINK_STATE_FIELDS),
    "fg": [f"{k}{n}" for n in (1, 2) for k in ("out", "wave", "freq", "ampl", "offs", "duty")] + ["phase"]
          + FG_PARAM_FIELD_ORDER,
    "battsim": list(BATTSIM_STATE_FIELDS),
    "dmm": [*DMM_SIGNAL_FIELDS, *DMM_STATE_FIELDS],
}

# Geraete, die nur bei einer Aenderung melden (Zustand statt laufender Messwerte): ihr Stand veraltet nicht
# (live_state.snapshot setzt kein "stale"), sonst galten sie nach 2 s beim Verbund-Partner als getrennt.
STATE_ONLY_KINDS = ("picoscope", "scpiscope", "jlink")

# Frische-Grenze (s) je Geraeteart (PI-78 a): ab wann der letzte Wert eines Geraets als veraltet gilt --
# Watchdog im Testablauf (safety), Bedingungen/Pruefungen (testcase_runner) und "stale" der Freigabe
# (live_state; beim Verbund-Partner kommt es so mit der Kachel an). Standard 2 s; eine Geraeteart, die
# ihre Werte langsamer liefert, nennt ihre Grenze im Treiber.
DEFAULT_STALE_TIMEOUT_S = 2.0
KIND_STALE_TIMEOUT_S: dict[str, float] = {"fg": FG_STALE_TIMEOUT_S, "dmm": DMM_STALE_TIMEOUT_S}


def kind_stale_timeout_s(kind: str) -> float:
    return KIND_STALE_TIMEOUT_S.get(kind, DEFAULT_STALE_TIMEOUT_S)


def stale_timeout_s(device_id: str) -> float:
    """Frische-Grenze eines Geraets aus seiner ID ("fg:COM21", auch Partnergeraete
    "@raspberrypi/fg:COM21" -- die Art steht vor dem ':')."""
    _host, local_id = split_device_id(device_id)
    return kind_stale_timeout_s(local_id.partition(":")[0])

# Last-Funktionscode -> kompakte Anzeige. get_function() liefert auf echter
# Hardware bereits die Kurzform (CC/CV/CR/CW, siehe korad_kel102/README.md
# "Bekannte Eigenheiten"), MockKoradKEL102 dagegen den SET-Code aus
# korad_kel102.driver.FUNCTIONS (CURR/VOLT/RES/POW) -- beide Formate werden
# hier auf dieselbe Anzeige gemappt.
LOAD_MODE_SHORT: dict[str, str] = {
    "CURR": "CC", "CC": "CC",
    "VOLT": "CV", "CV": "CV",
    "RES": "CR", "CR": "CR",
    "POW": "CW", "CW": "CW",
    "SHORT": "SHORT",
}


def field_info(kind: str, field: str) -> tuple[str, str]:
    """(deutscher Basisname, Einheit) fuer EIN Feld, mit Fallback auf den
    rohen Feldnamen ohne Einheit.

    Fallback statt KeyError, weil die Netzwerk-Freigabe den Katalog aus dem
    Server-Thread liest: ein unbekanntes Feld (z.B. nach einem Treiber-
    Update, das ein neues Signal emittiert, bevor es hier eingetragen ist)
    soll eine etwas magere Antwort liefern statt die Anfrage abzubrechen.
    """
    return FIELD_DEFS.get((kind, field), (field, ""))


def field_order(kind: str, present) -> list[str]:
    """Feldreihenfolge einer Kachel: Katalogreihenfolge zuerst, danach alles,
    was das Geraet sonst noch gemeldet hat.

    Der Anhang ist Absicht: meldet ein Treiber nach einem Update ein Feld,
    das hier noch nicht eingetragen ist, taucht es hinten auf statt still zu
    verschwinden (gleiches Motiv wie der Fallback in field_info).
    """
    ordered = [f for f in KIND_FIELD_ORDER.get(kind, []) if f in present]
    extra = [f for f in present if f not in ordered]
    return ordered + sorted(extra)
