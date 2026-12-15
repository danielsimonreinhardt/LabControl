"""Erzeugt den Ablauf "IO-131 BattSim Kartenzustand raeumen" (1.0.8).

Regel (vom Nutzer beschlossen, 15.12.2026): nach jedem Einschalten und jedem Flashen des Batterie-Simulators,
BEVOR eine BCU oder ein Pruefling angeschlossen wird. Nach Einschalten oder Reset der MCU haengt in einzelnen
Karten ein Zustand (Zelle "aus", aber etwa 5 V oder 0 V); Fernsteuerung ein/aus raeumt ihn nicht ab, eine echte
Ansteuerung schon:

  1. Bestaetigung: kein Pruefling angeschlossen, dann 1 s Warten (Treiber hoert 0x130 mit, PI-28)
  2. BS_REMOTE_ON, BS_ALL_VOLT 1,0 V, BS_ALL_ON, BS_OUT_ON, etwa 2 s
  3. BS_OUT_OFF, BS_ALL_OFF, BS_REMOTE_OFF
  4. alle 14 Istwerte unter 0,8 V (OL-Boden etwa 0,68 V) -- jede Zelle ein eigener Pruefschritt, ein roter
     Schritt nennt die Zelle

Bestanden = bereit zum Anschliessen. Rot = nicht bereit (die roten Schritte nennen die Zellen).
Abbruch-Block: Ausgang aus, Zellen aus, Fernsteuerung aus.

Aufruf:  python tools/make_testcase_io131.py <Zielordner> [--device <id>] [--label <Name>]
         Standard-Geraet: Batterie-Simulator am Pi, vom PC aus gesehen (@raspberrypi/battsim:socketcan:can0).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "device-driver"), str(ROOT / "lab_gui")]

NAME = "IO-131 BattSim Kartenzustand raeumen"
DEFAULT_DEVICE = "@raspberrypi/battsim:socketcan:can0"
DEFAULT_LABEL = "Batterie-Simulator"
CLEAR_VOLTAGE_V = 1.0
DRIVE_S = 2.0
READY_BELOW_V = 0.8          # Regel: alle Istwerte unter 0,8 V (OL-Boden etwa 0,68 V)
LISTEN_WAIT_S = 1.0           # vor Fernsteuerung EIN (Mithoeren, PI-28)
SETTLE_S = 2.0               # nach Fernsteuerung aus, bis die Zellbotschaften den neuen Stand melden
CONFIRM_TEXT = ("IO-131: Ist KEIN Prüfling (BCU) am Batterie-Simulator angeschlossen? Der Ablauf legt etwa 2 s "
                "lang 1,0 V an alle 14 Zellen und prüft danach, dass alle Zellen unter 0,8 V liegen.")
DESCRIPTION = ("IO-131 (Safety): Kartenzustand des Batterie-Simulators räumen – nach jedem Einschalten und jedem "
               "Flashen, bevor eine BCU oder ein Prüfling angeschlossen wird. Voraussetzung: kein Prüfling "
               "angeschlossen. Bestanden = bereit zum Anschließen. Rot = nicht bereit: die roten Schritte "
               "„Zellspannung lesen“ nennen die Zellen (Istwert ab 0,8 V).")


def build_steps(device_id: str):
    from battsim.driver import CELL_COUNT
    from testcase_model import TestStep

    def act(action: str, value: float = 0.0, duration: float = 0.3, channel: int = 1, **extra) -> TestStep:
        return TestStep(device_kind="battsim", device_id=device_id, action=action, value=value,
                        duration=duration, hil_channel=channel, **extra)

    steps = [TestStep(step_type="confirm", params={"text": CONFIRM_TEXT}),
             # Der Treiber hoert vor "Fernsteuerung EIN" erst 0,5 s mit, ob ein anderer 0x130 sendet (PI-28)
             TestStep(step_type="wait", duration=LISTEN_WAIT_S)]
    steps += [act("BS_REMOTE_ON", duration=1.0),
              act("BS_ALL_VOLT", CLEAR_VOLTAGE_V),
              act("BS_ALL_ON"),
              act("BS_OUT_ON", duration=DRIVE_S),
              act("BS_OUT_OFF"),
              act("BS_ALL_OFF"),
              act("BS_REMOTE_OFF", duration=SETTLE_S)]
    # Pruefgrenze: Istwert < 0,8 V. check_max ist einschliesslich, deshalb 0,799; unten Spielraum fuer Rauschen.
    steps += [act("BS_CELL_READ", duration=0.0, channel=cell, check_enabled=True, check_field="bs_cell",
                  check_min=-0.5, check_max=round(READY_BELOW_V - 0.001, 3), check_abort=False)
              for cell in range(1, CELL_COUNT + 1)]
    steps += [TestStep(step_type="on_abort"),
              act("BS_OUT_OFF", duration=0.0),
              act("BS_ALL_OFF", duration=0.0),
              act("BS_REMOTE_OFF", duration=0.0),
              TestStep(step_type="end")]
    return steps


def write(target_dir: Path, device_id: str = DEFAULT_DEVICE, label: str = DEFAULT_LABEL) -> Path:
    from testcase_model import save_steps, validate_structure
    steps = build_steps(device_id)
    problems = validate_structure(steps)[2]
    if problems:
        raise ValueError(f"Ablauf ungueltig: {problems}")
    path = Path(target_dir) / f"{NAME}.json"
    save_steps(steps, path, {device_id: ("battsim", label)},
               meta={"description": DESCRIPTION, "requirements": ["IO-131"], "all_off_at_end": False})
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("target_dir")
    parser.add_argument("--device", default=DEFAULT_DEVICE)
    parser.add_argument("--label", default=DEFAULT_LABEL)
    args = parser.parse_args()
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.instance() or QCoreApplication([])
    print(write(Path(args.target_dir), args.device, args.label))
    return 0


if __name__ == "__main__":
    sys.exit(main())
