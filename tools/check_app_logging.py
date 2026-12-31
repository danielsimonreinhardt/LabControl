"""Prueft das Logging: immer lokal, Kopie auf dem Netzlaufwerk (app_logging, log_copy; 1.0.12):

copy     -- anhaengen statt neu schreiben, nur ganze Zeilen, Rotation lokal und am Ziel, Neustart, neues Ziel
outage   -- Ausfall: lokal vollstaendig, danach nachgeholt; Abbruch mitten im Anhaengen ohne Luecke und Doppel
gap      -- Rueckstand lokal schon wegrotiert: Hinweis, der Rest kommt
dir      -- Ordner nicht erreichbar / auf der Systemplatte (Linux: nicht eingehaengter Mountpoint)
pipeline -- Log-Thread, Zugriffsprotokoll, haengendes Netzlaufwerk, volle Warteschlange, Sperre (copy=False)
tab      -- LABCONTROL_NETWORK_DIR gewinnt; Einstellungen-Reiter zeigt Ziel und meldet Aenderungen

Unter Linux dient /dev/shm (tmpfs, eigenes Dateisystem) als "Netzlaufwerk". Aufruf:  python tools/check_app_logging.py
"""
from __future__ import annotations

import logging
import os
import pathlib
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "device-driver"))
sys.path.insert(0, str(ROOT / "lab_gui"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
DATA = pathlib.Path(tempfile.mkdtemp(prefix="lc-data-"))
os.environ["LABCONTROL_DATA_DIR"] = str(DATA)   # vor dem Import von paths/app_logging
os.environ.pop("LABCONTROL_NETWORK_DIR", None)

import app_logging as al  # noqa: E402
import log_copy as lc  # noqa: E402

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'OK  ' if ok else 'FEHL'} {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def network_base() -> pathlib.Path:
    if sys.platform == "win32":
        return pathlib.Path(tempfile.mkdtemp(prefix="lc-net-"))
    return pathlib.Path(tempfile.mkdtemp(prefix="lc-net-", dir="/dev/shm"))


def rec(text: str, name: str = "test") -> logging.LogRecord:
    return logging.LogRecord(name, logging.INFO, __file__, 0, text, None, None)


def read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


class Rig:
    """Lokaler Handler mit Kopie, ohne Threads."""

    def __init__(self, name: str, max_bytes: int = 100_000, backups: int = 5) -> None:
        self.local = DATA / f"{name}.log"
        self.net = network_base()
        self.args = (self.local, max_bytes, backups)
        self.restart()

    def restart(self) -> None:
        self.handler = lc.LocalLogHandler(*self.args)
        self.handler.setFormatter(logging.Formatter("%(message)s"))
        self.file = lc.LogFile(self.handler, "labdash.log")
        self.copier = lc.LogCopier([self.file], "pc", al.network_dir_problem)
        self.copier.set_network_dir(self.net)

    def log(self, *texts: str) -> None:
        for text in texts:
            self.handler.handle(rec(text))

    def target_lines(self) -> list[str]:
        """Alle Zeilen am Ziel, aelteste zuerst, samt rotierten Dateien."""
        target = self.net / "pc" / "labdash.log"
        return [line for i in range(lc.NETWORK_BACKUPS, -1, -1) for line in read(lc.backup(target, i)).splitlines()]


def check_copy() -> None:
    print("copy -- lokal schreiben, Neues anhaengen")
    rig = Rig("c1")
    rig.log("eins", "zwei")
    check("lokal sofort da, am Ziel noch nichts", read(rig.local) == "eins\nzwei\n" and rig.target_lines() == [])
    rig.copier.sync_once()
    check("kopiert", rig.target_lines() == ["eins", "zwei"], str(rig.target_lines()))
    target = rig.net / "pc" / "labdash.log"
    check("Status: Kopie aktuell", rig.copier.status() == {"target": "network", "path": str(rig.local),
                                                           "copy": str(target), "reason": ""}, str(rig.copier.status()))
    target.write_text("schon da\n" + target.read_text(encoding="utf-8"), encoding="utf-8")
    rig.log("drei")
    rig.copier.sync_once()
    rig.copier.sync_once()
    check("nur Neues angehaengt, Vorhandenes bleibt", rig.target_lines() == ["schon da", "eins", "zwei", "drei"],
          str(rig.target_lines()))
    rig.handler.stream.write("halbe Ze")
    rig.handler.stream.flush()
    rig.copier.sync_once()
    check("unfertige Zeile wartet", rig.target_lines()[-1] == "drei")
    rig.handler.stream.write("ile\n")
    rig.handler.stream.flush()
    rig.handler.close()
    rig.restart()
    rig.log("nach Neustart")
    rig.copier.sync_once()
    check("Neustart setzt an der Stelle fort", rig.target_lines()[-3:] == ["drei", "halbe Zeile", "nach Neustart"]
          and len(rig.target_lines()) == 6, str(rig.target_lines()))
    first = rig.net
    rig.net = network_base()
    rig.copier.set_network_dir(rig.net)
    rig.copier.sync_once()
    check("neues Ziel bekommt alles", len(rig.target_lines()) == 5, str(rig.target_lines()))
    rig.net = first
    rig.copier.set_network_dir(first)
    rig.copier.sync_once()
    check("zurueck zum alten Ziel: nichts doppelt", len(rig.target_lines()) == 6)

    rig = Rig("c2", max_bytes=200)
    texts = [f"Zeile {i:03d}" for i in range(140)]
    for i in range(0, 140, 20):      # 200 Bytes je Runde, rotiert unterwegs mehrfach
        rig.log(*texts[i:i + 20])
        rig.copier.sync_once()
    check("lokale Rotation: vollstaendig und in Reihenfolge", rig.target_lines() == texts, str(len(rig.target_lines())))
    check("lokal rotiert mit Obergrenze", rig.local.with_name("c2.log.5").exists()
          and not rig.local.with_name("c2.log.6").exists())

    saved = lc.NETWORK_MAX_BYTES, lc.CHUNK_BYTES
    lc.NETWORK_MAX_BYTES, lc.CHUNK_BYTES = 500, 95
    try:
        rig = Rig("c3")
        rig.log(*texts)
        rig.copier.sync_once()
    finally:
        lc.NETWORK_MAX_BYTES, lc.CHUNK_BYTES = saved
    check("Ziel rotiert, grosser Rueckstand in Stuecken", rig.target_lines() == texts
          and (rig.net / "pc" / "labdash.log.2").exists(), str(len(rig.target_lines())))

    # Umbenennen scheitert (unter Windows: Datei in einem Editor offen)
    rig = Rig("c4", max_bytes=100)
    rig.log("a" * 60)
    real = lc.rotate_files
    lc.rotate_files = lambda path, backups: (_ for _ in ()).throw(PermissionError("in Benutzung"))
    try:
        rig.log("b" * 60, "c" * 60)
    finally:
        lc.rotate_files = real
    check("Rotation gescheitert: nichts verloren", len(read(rig.local).splitlines()) == 3, read(rig.local))
    if sys.platform == "win32":
        folder = pathlib.Path(tempfile.mkdtemp(prefix="lc-rot-"))
        for name in ("x.log", "x.log.1", "x.log.2"):
            (folder / name).write_text(name, encoding="utf-8")
        with open(folder / "x.log", encoding="utf-8"):
            try:
                lc.rotate_files(folder / "x.log", 5)
                failed = False
            except OSError:
                failed = True
        check("geoeffnete Datei: aeltere bleiben, wo sie sind", failed and read(folder / "x.log.1") == "x.log.1"
              and not (folder / "x.log.3").exists())


def check_outage() -> None:
    print("outage -- Netzlaufwerk faellt aus")
    messages: list[str] = []

    class Grab(logging.Handler):
        def emit(self, record):
            messages.append(record.getMessage())

    grab = Grab()
    lc.logger.addHandler(grab)
    lc.logger.setLevel(logging.INFO)
    rig = Rig("o1", max_bytes=300, backups=10)
    rig.log("vorher")
    rig.copier.sync_once()
    real_fsync = os.fsync

    def full(_fd):
        raise OSError(28, "Es steht nicht genug Speicherplatz zur Verfuegung")

    texts = [f"Ausfall {i:03d}" for i in range(60)]
    os.fsync = full
    try:
        for i in range(0, 60, 20):
            rig.log(*texts[i:i + 20])
            rig.copier.sync_once()
    finally:
        os.fsync = real_fsync
    status = rig.copier.status()
    check("Status: Grund und lokale Datei", status["target"] == "local" and "Speicherplatz" in status["reason"]
          and status["path"] == str(rig.local), str(status))
    check("Ausfall einmal gemeldet, nicht jede Runde", sum("nicht nutzbar" in m for m in messages) == 1, str(messages))
    rig.handler.close()
    rig.restart()
    rig.copier.sync_once()
    # full() scheitert erst nach dem Schreiben: die Zeilen sind also schon angekommen
    check("danach vollstaendig, nichts doppelt (auch nach Neustart)", rig.target_lines() == ["vorher", *texts],
          str(rig.target_lines()[:5]))

    rig = Rig("o2")
    rig.log("vorher")
    rig.copier.sync_once()
    rig.log(*texts)
    target = rig.net / "pc" / "labdash.log"
    os.fsync = full
    try:
        rig.copier.sync_once()
    finally:
        os.fsync = real_fsync
    data = target.read_bytes()
    target.write_bytes(data[:100])       # nur ein Teil kam an, mitten in einer Zeile
    rig.log("spaeter")
    rig.copier.sync_once()
    check("Abbruch mitten in der Zeile: genau fortgesetzt", rig.target_lines() == ["vorher", *texts, "spaeter"],
          str(rig.target_lines()[:12]))
    check("Rueckkehr gemeldet", any("wieder nutzbar" in m for m in messages), str(messages))

    print("gap -- Rueckstand lokal nicht mehr da")
    messages.clear()
    rig = Rig("g1", max_bytes=100, backups=2)
    rig.log("vorher")
    rig.copier.sync_once()
    rig.log(*texts)
    rig.copier.sync_once()
    rig.copier.sync_once()
    lines = rig.target_lines()
    check("Hinweis auf fehlende Meldungen, einmal", sum("fehlen" in m for m in messages) == 1, str(messages))
    check("der vorhandene Rest kommt", lines[0] == "vorher" and lines[1:] == texts[-(len(lines) - 1):]
          and len(lines) > 10, str(lines[:3]))
    lc.logger.removeHandler(grab)


def check_dir() -> None:
    print("dir -- Ordner nicht nutzbar")
    rig = Rig("d1")
    rig.copier.set_network_dir(DATA / "gibt-es-nicht")
    rig.log("x")
    rig.copier.sync_once()
    check("fehlender Ordner: lokal mit Grund", rig.copier.status()["reason"] == "Ordner nicht erreichbar"
          and "x" in read(rig.local), str(rig.copier.status()))
    rig.copier.set_network_dir(None)
    rig.copier.sync_once()
    check("ohne Netzlaufwerk: lokal, kein Grund", rig.copier.status()["target"] == "local"
          and rig.copier.status()["reason"] == "")
    saved = sys.platform
    try:
        sys.platform = "linux"
        # /tmp ist auf neueren Systemen tmpfs -- ein Ordner im Home liegt sicher auf "/"
        problem = al.network_dir_problem(pathlib.Path(tempfile.gettempdir()) if saved == "win32"
                                         else pathlib.Path(tempfile.mkdtemp(dir=pathlib.Path.home())))
    finally:
        sys.platform = saved
    check("Linux: Ordner auf der Systemplatte zaehlt nicht als Netzlaufwerk", "Systemplatte" in problem, problem)
    mounts = ("/dev/mmcblk0p2 / ext4 rw,noatime 0 0\n"
              "/dev/mmcblk0p1 /boot/firmware vfat rw 0 0\n"
              "//nas/labor /mnt/labor cifs rw 0 0\n"
              "/dev/sda1 /mnt/usb\\040ssd ext4 rw 0 0\n")
    check("Mount-Quelle: /boot/firmware ist die SD-Karte",
          al.mount_source("/boot/firmware/logs", mounts) == "/dev/mmcblk0p1")
    check("Mount-Quelle: /mnt/labor ist die Freigabe", al.mount_source("/mnt/labor/logs", mounts) == "//nas/labor")
    check("Mount-Quelle: Leerzeichen im Mountpoint", al.mount_source("/mnt/usb ssd/x", mounts) == "/dev/sda1")
    check("Mount-Quelle: /mnt/laborx gehoert nicht zu /mnt/labor",
          al.mount_source("/mnt/laborx", mounts) == "/dev/mmcblk0p2")


def wait_for(condition, seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


def check_pipeline() -> None:
    print("pipeline -- Log-Thread, Zugriffsprotokoll, Haenger")
    net = network_base()
    log = logging.getLogger("check")
    al.setup_logging(str(net), copy=False)
    local_file, host = al.LOG_PATH, al.host_name()
    main_file = net / host / "labdash.log"
    log.info("ohne Sperre")
    check("lokal geschrieben", wait_for(lambda: "ohne Sperre" in read(local_file)))
    al.shutdown()
    check("ohne Sperre (copy=False) wird nicht kopiert", not main_file.exists())

    al.setup_logging(str(net), copy=False)
    al.start_copy()
    log.info("mit Sperre")
    al._pipeline.copier._wake.set()
    check("mit Sperre auch die Zeilen der anderen Instanz", wait_for(lambda: "ohne Sperre" in read(main_file)))
    check("Status: Kopie im Rechner-Unterordner", wait_for(lambda: al.status()["target"] == "network")
          and al.status()["copy"] == str(main_file) and al.status()["path"] == str(local_file), str(al.status()))
    check("ohne Zugriffe keine Zugriffsprotokoll-Datei",
          not (net / host / "share_access.log").exists() and not (DATA / "share_access.log").exists())
    access = logging.getLogger("check.access")
    access.propagate = False
    access.addHandler(al.access_log_handler())
    access.info("127.0.0.1 GET /api/v1/status")
    log.info("letzte Meldung")
    check("shutdown kopiert den Rest", al.shutdown() and "letzte Meldung" in read(main_file)
          and "mit Sperre" in read(main_file))
    check("Zugriffsprotokoll eigene Datei, auch kopiert", "GET /api/v1/status" in read(net / host / "share_access.log")
          and "GET /api/v1/status" in read(DATA / "share_access.log") and "GET /api/v1/status" not in read(main_file))

    # Netzlaufwerk haengt: jeder Zugriff blockiert
    release = threading.Event()
    real_problem = al.network_dir_problem
    al.network_dir_problem = lambda _directory: (release.wait(30), "haengt")[1]
    try:
        al.setup_logging(str(net))
        log.info("waehrend Haenger")
        check("Netzlaufwerk haengt: lokal wird weiter geschrieben", wait_for(lambda: "waehrend Haenger" in read(local_file)))
        started = time.monotonic()
        ok = al.shutdown(timeout=1.0)
        check("shutdown kehrt nach der Frist zurueck", not ok and time.monotonic() - started < 3.0)
    finally:
        release.set()
        al.network_dir_problem = real_problem
    al.shutdown(timeout=10.0)
    al._pipeline = None

    # volle Warteschlange: jeder Schreibvorgang dauert 0,5 s
    al.setup_logging("")
    pipeline = al._pipeline
    handler = pipeline._handlers[al.MAIN]
    real_handle = handler.handle

    def slow(record):
        time.sleep(0.5)
        return real_handle(record)

    handler.handle = slow
    started = time.monotonic()
    for i in range(al.QUEUE_SIZE + 500):
        log.info("Flut %d", i)
    elapsed = time.monotonic() - started
    check("Aufrufer blockiert nicht", elapsed < 3.0, f"{elapsed:.2f} s")
    check("volle Warteschlange verwirft und zaehlt", pipeline.dropped >= 450, str(pipeline.dropped))
    handler.handle = real_handle
    check("verworfene Meldungen stehen im Log", wait_for(lambda: "Log-Meldung(en) verworfen" in read(local_file), 30))
    check("shutdown danach erfolgreich", al.shutdown(timeout=10.0))


def check_env_and_tab() -> None:
    print("Umgebungsvariable und Einstellungen-Reiter")
    os.environ[al.NETWORK_DIR_ENV] = "/mnt/labor/logs"
    check("LABCONTROL_NETWORK_DIR gewinnt gegen die Einstellung", al.effective_network_dir("//nas/x") == "/mnt/labor/logs")
    del os.environ[al.NETWORK_DIR_ENV]
    check("ohne Variable gilt die Einstellung", al.effective_network_dir("//nas/x") == "//nas/x")

    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from settings_tab import SettingsTab
    tab = SettingsTab()
    seen = []
    tab.network_dir_changed.connect(seen.append)
    tab.set_network_dir("//nas/labor/logs")
    tab._network_dir_edit.setText("  /mnt/labor/logs ")
    tab._network_dir_edit.editingFinished.emit()
    check("Feld meldet den Ordner (ohne Leerzeichen)", seen == ["/mnt/labor/logs"], str(seen))
    tab.set_log_status({"target": "local", "path": "/home/pi/.local/share/labcontrol/labdash.log",
                        "reason": "Ordner nicht erreichbar"})
    text = tab._log_status_label.text()
    check("Status zeigt Ausweichen mit Grund", "nicht nutzbar (Ordner nicht erreichbar)" in text and "labdash.log" in text, text)
    tab.set_log_status({"target": "network", "path": "/x/labdash.log", "copy": "/mnt/labor/pi/labdash.log", "reason": ""})
    check("Status zeigt die Kopie", "/mnt/labor/pi/labdash.log" in tab._log_status_label.text(), tab._log_status_label.text())
    tab.set_network_dir("", env_override="/mnt/x")
    check("Variable gesetzt: Feld gesperrt", not tab._network_dir_edit.isEnabled() and tab._network_dir_edit.text() == "/mnt/x")
    app.processEvents()


def check_repeating() -> None:
    print("Wiederholte Meldungen (fremder CH340-Port, belegter Port)")
    import device_worker as dw
    seen: list[str] = []

    class Grab(logging.Handler):
        def emit(self, record):
            seen.append(record.getMessage())

    grab = Grab()
    dw.logger.addHandler(grab)
    try:
        for _ in range(5):
            dw._log_repeating("fg_rejected/COM18", logging.INFO, "CH340-Port %s ist kein Funktionsgenerator", "COM18")
        dw._log_repeating("fg_rejected/COM19", logging.INFO, "CH340-Port %s ist kein Funktionsgenerator", "COM19")
        check("je Port nur einmal im Intervall", seen == ["CH340-Port COM18 ist kein Funktionsgenerator",
                                                          "CH340-Port COM19 ist kein Funktionsgenerator"], str(seen))
        dw._last_logged["fg_rejected/COM18"] -= dw.LOG_REPEAT_INTERVAL_S
        dw._log_repeating("fg_rejected/COM18", logging.INFO, "CH340-Port %s ist kein Funktionsgenerator", "COM18")
        check("nach 10 min wieder", len(seen) == 3)
    finally:
        dw.logger.removeHandler(grab)


def main() -> int:
    check_copy()
    check_outage()
    check_dir()
    check_pipeline()
    check_repeating()
    check_env_and_tab()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} PRUEFUNG(EN) FEHLGESCHLAGEN: {FAILURES}")
        return 1
    print("Alles ok.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
