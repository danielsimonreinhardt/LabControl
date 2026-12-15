"""Prueft den Ablauf "IO-131 BattSim Kartenzustand raeumen" (1.0.8, tools/make_testcase_io131.py):

file  -- erzeugte Datei: Bestaetigung zuerst, Raeumen nach der Regel (1,0 V, alle Zellen, Ausgang ~2 s, alles aus),
         14 Pruefschritte "Zelle n < 0,8 V" ohne Abbruch, Abbruch-Block, Anforderung IO-131, kein ALLE AUS am Ende
sim   -- derselbe Ablauf ohne Bestaetigung (die geht nur im Fenster) als `labcontrol run --simulation` gegen den
         nachgebildeten Batterie-Simulator mit Kartenzustand nach dem Einschalten:
           * Zustand raeumbar (Zelle 3: 4,97 V, Zelle 6: 4,59 V)        -> bestanden (bereit zum Anschliessen)
           * Karte haengt trotz Ansteuerung (sticky)                     -> rot, genau Zelle 3 und 6
           * Gegenprobe nur Fernsteuerung ein/aus (raeumt nicht ab)      -> rot, genau Zelle 3 und 6

Offscreen, Simulation, keine Hardware (no_hardware.block() auch im Kindprozess).
Aufruf:  python tools/check_io131.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "device-driver"), str(ROOT / "lab_gui"), str(ROOT / "tools")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FAILURES: list[str] = []
RESIDUE = "3=4.97,6=4.59,1=0.0,13=0.0"     # wie am 15.12.: Zelle 3 und 6 bei "aus" um 5 V, 1/13 bei 0 V


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'OK  ' if ok else 'FEHL'} {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def child_main() -> int:
    import no_hardware
    no_hardware.block()
    import headless
    return headless.main(["labcontrol", *sys.argv[2:]])


def run_cli(path: Path, out: Path, residue: str = "", sticky: bool = False) -> tuple[int, dict, str]:
    data = Path(tempfile.mkdtemp(prefix="lc-io131-data-"))
    (data / "settings.json").write_text(json.dumps({"simulation_mode": True}), encoding="utf-8")
    env = dict(os.environ, LABCONTROL_DATA_DIR=str(data), PYTHONIOENCODING="utf-8")
    env.pop("LABCONTROL_NETWORK_DIR", None)
    env["LABCONTROL_SIM_BATTSIM_RESIDUE"] = residue
    env["LABCONTROL_SIM_BATTSIM_RESIDUE_STICKY"] = "1" if sticky else ""
    proc = subprocess.run([sys.executable, __file__, "--child", "run", str(path), "--simulation",
                           "--wait-devices", "20", "--json", str(out)], env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=180)
    try:
        result = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        result = {}
    return proc.returncode, result, proc.stdout + proc.stderr


def failed_cells(result: dict, first_read_index: int) -> list[int]:
    return sorted(row["index"] - first_read_index + 1 for row in result.get("checks", [])
                  if row.get("verdict") == "failed")


def section_file() -> None:
    print("file -- erzeugte Ablaufdatei")
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.instance() or QCoreApplication([])
    import make_testcase_io131 as mk
    import testcase_model as tm
    folder = Path(tempfile.mkdtemp(prefix="lc-io131-file-"))
    path = mk.write(folder)
    steps, meta = tm.load_testcase(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    check("Dateiname", path.name == "IO-131 BattSim Kartenzustand raeumen.json", path.name)
    check("zuerst Bestaetigung 'kein Pruefling'", steps[0].step_type == "confirm"
          and "KEIN Prüfling" in steps[0].params.get("text", ""))
    check("dann 1 s Warten (Mithoeren vor Fernsteuerung EIN)", steps[1].step_type == "wait" and steps[1].duration == 1.0)
    actions = [(s.action, s.value, s.duration) for s in steps[2:9]]
    check("Raeumen nach der Regel", [a for a, _v, _d in actions] == [
        "BS_REMOTE_ON", "BS_ALL_VOLT", "BS_ALL_ON", "BS_OUT_ON", "BS_OUT_OFF", "BS_ALL_OFF", "BS_REMOTE_OFF"]
        and actions[1][1] == 1.0 and actions[3][2] == 2.0, str(actions))
    reads = steps[9:23]
    check("14 Pruefschritte Zelle 1..14, < 0,8 V, ohne Abbruch",
          [s.hil_channel for s in reads] == list(range(1, 15))
          and all(s.action == "BS_CELL_READ" and s.check_enabled and s.check_field == "bs_cell"
                  and s.check_max == 0.799 and s.check_min < 0 and not s.check_abort for s in reads))
    tail = [(s.step_type, s.action) for s in steps[23:]]
    check("Abbruch-Block: Ausgang, Zellen, Fernsteuerung aus", tail == [
        ("on_abort", tail[0][1]), ("action", "BS_OUT_OFF"), ("action", "BS_ALL_OFF"), ("action", "BS_REMOTE_OFF"),
        ("end", tail[-1][1])], str(tail))
    check("alle Geraeteschritte am Pi-Simulator", all(s.device_id == mk.DEFAULT_DEVICE for s in steps
                                                       if s.step_type == "action"))
    check("Anforderung IO-131, Beschreibung, kein ALLE AUS am Ende", meta.get("requirements") == ["IO-131"]
          and "bereit zum Anschließen" in meta.get("description", "") and not meta.get("all_off_at_end"))
    check("Geraetename in der Datei (Zuordnung am Pi)",
          data.get("devices", {}).get(mk.DEFAULT_DEVICE, {}).get("label") == "Batterie-Simulator", str(data.get("devices")))
    check("Struktur gueltig", not tm.validate_structure(steps)[2])


def section_sim() -> None:
    print("sim -- Lauf ohne Fenster gegen den nachgebildeten Batterie-Simulator")
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.instance() or QCoreApplication([])
    import make_testcase_io131 as mk
    import testcase_model as tm
    from device_worker import SIM_BATTSIM_ID
    folder = Path(tempfile.mkdtemp(prefix="lc-io131-sim-"))
    steps = [s for s in mk.build_steps(SIM_BATTSIM_ID) if s.step_type != "confirm"]
    full = folder / "io131.json"
    tm.save_steps(steps, full, {SIM_BATTSIM_ID: ("battsim", "Batterie-Simulator")},
                  meta={"requirements": ["IO-131"]})
    first_read = next(i for i, s in enumerate(steps) if s.action == "BS_CELL_READ") + 1   # 1-basiert

    code, result, text = run_cli(full, folder / "clear.json", RESIDUE)
    check("Kartenzustand raeumbar -> bestanden (Exit 0)", code == 0 and result.get("outcome") == "passed",
          f"{code} {result.get('outcome')}: {text[-500:]}")
    check("alle 14 Zellen geprueft", len([r for r in result.get("checks", []) if r.get("verdict") == "passed"]) == 14,
          str([r.get("verdict") for r in result.get("checks", [])]))

    code, result, text = run_cli(full, folder / "sticky.json", RESIDUE, sticky=True)
    cells = failed_cells(result, first_read)
    check("Karte haengt -> rot (Exit 1)", code == 1 and result.get("outcome") != "passed",
          f"{code} {result.get('outcome')}: {text[-400:]}")
    check("rot nennt genau Zelle 3 und 6", cells == [3, 6], str(cells))

    only_remote = [s for s in steps if s.step_type == "wait" or (
        s.step_type == "action" and s.action in ("BS_REMOTE_ON", "BS_REMOTE_OFF", "BS_CELL_READ"))]
    probe = folder / "nur-fernsteuerung.json"
    tm.save_steps(only_remote, probe, {SIM_BATTSIM_ID: ("battsim", "Batterie-Simulator")})
    code, result, text = run_cli(probe, folder / "probe.json", RESIDUE)
    cells = failed_cells(result, 4)
    check("Gegenprobe Fernsteuerung ein/aus: Zustand bleibt, rot Zelle 3 und 6", code == 1 and cells == [3, 6],
          f"{code} {cells}: {text[-400:]}")


def main() -> int:
    section_file()
    section_sim()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} PRUEFUNG(EN) FEHLGESCHLAGEN: {FAILURES}")
        return 1
    print("Alles ok.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        sys.exit(child_main())
    sys.exit(main())
