"""Display-Schoner im Touch-Profil (1.0.7, PI-96 c, PI-97 a, PI-98 a).

- nach der eingestellten Zeit ohne Eingabe: Display aus (wlopm --off) und schwarzes Vollbild darueber
- Eingabe haelt wach; 0 = nie; Testablauf (keep_awake) haelt wach und weckt
- Beruehrung: beim Druck Display an, erst beim Loslassen weg; ein Klick aufs Hauptfenster loest nichts aus
- Ereignisse (wake) wecken und starten die Wartezeit neu; Rueckfall, wenn die Eingabe das schwarze Bild verfehlt
- Modus "black": nur das schwarze Bild, kein wlopm
- Beenden: Display wieder an; Einstellung 10 min Standard, Zeile nur im Touch-Profil

Nur Oberflaeche mit nachgebildetem swayidle/wlopm und simulierter Uhr, keine Hardware.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "device-driver"), str(ROOT / "lab_gui"), str(ROOT / "tools")]
os.environ["QT_QPA_PLATFORM"] = "offscreen"

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'OK  ' if ok else 'FEHL'} {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def main() -> int:
    from PySide6.QtCore import QObject, QPoint, Qt, Signal
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QPushButton
    app = QApplication.instance() or QApplication([])
    import no_hardware
    no_hardware.block()
    import display_sleep as ds

    class FakeWatcher(QObject):
        input_idle = Signal()
        input_resumed = Signal()
        running = False

        def start(self):
            self.running = True

        def stop(self):
            self.running = False

    now = [1000.0]
    power: list[bool] = []
    busy = [False]

    def make(mode="dpms", minutes=10):
        watcher = FakeWatcher()
        sleep = ds.DisplaySleep(lambda: busy[0], watcher=watcher, power=lambda on: power.append(on) or True,
                                clock=lambda: now[0])
        sleep.set_mode(mode)
        sleep.set_timeout_min(minutes)
        sleep.set_enabled(True)
        return sleep, watcher

    def advance(seconds, sleep, step=1.0):
        t = 0.0
        while t < seconds:
            now[0] += step
            t += step
            sleep.check()
        app.processEvents()

    print("Ausschalten nach der Wartezeit")
    sleep, watcher = make()
    check("Start: swayidle laeuft, Display einmal an", watcher.running and power == [True], str(power))
    power.clear()
    advance(30, sleep)
    watcher.input_idle.emit()            # 5 s ohne Eingabe gemeldet
    advance(9 * 60, sleep, step=5)
    check("nach 9 min noch an", not sleep.asleep)
    advance(70, sleep, step=5)
    check("nach 10 min aus", sleep.asleep)
    check("wlopm --off", power == [False], str(power))
    overlay = sleep._overlay
    check("schwarzes Vollbild sichtbar", overlay is not None and overlay.isVisible())

    print("Beruehrung weckt, loest nichts aus")
    window = QPushButton("Darunter")
    clicks = []
    window.clicked.connect(lambda: clicks.append(1))
    window.resize(400, 300)
    window.show()
    app.processEvents()
    sleep._overlay.raise_()
    app.processEvents()
    power.clear()
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=QPoint(200, 150))
    app.processEvents()
    check("Beruehrung verfehlt das schwarze Bild: Knopf darunter nicht ausgeloest", clicks == [], str(clicks))
    check("... weckt trotzdem", not sleep.asleep and power == [True], str(power))
    watcher.input_idle.emit()
    advance(10 * 60 + 5, sleep, step=5)
    check("wieder aus", sleep.asleep)
    QTest.keyClick(window, Qt.Key.Key_Space)
    app.processEvents()
    check("Taste: Knopf nicht ausgeloest, wach", clicks == [] and not sleep.asleep, str(clicks))
    watcher.input_idle.emit()
    advance(10 * 60 + 5, sleep, step=5)
    power.clear()
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
    app.processEvents()
    check("Druck: Display an", power == [True], str(power))
    check("Druck: schwarzes Bild bleibt bis zum Loslassen", overlay.isVisible() and sleep.asleep)
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
    app.processEvents()
    check("Loslassen: wach, schwarzes Bild weg", not sleep.asleep and not overlay.isVisible())
    check("Knopf darunter nie ausgeloest", clicks == [], str(clicks))
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=QPoint(200, 150))
    check("danach normal bedienbar", clicks == [1], str(clicks))
    window.close()

    print("Eingabe haelt wach")
    watcher.input_resumed.emit()
    advance(30 * 60, sleep, step=10)
    check("30 min mit Eingabe: an", not sleep.asleep)

    print("Ereignisse und Testablauf (PI-97 a)")
    watcher.input_idle.emit()
    advance(10 * 60 + 5, sleep, step=5)
    check("wieder aus", sleep.asleep)
    power.clear()
    sleep.wake("Ablaufende")
    check("wake: an, ohne Beruehrung", not sleep.asleep and power == [True], str(power))
    advance(9 * 60, sleep, step=5)
    check("Wartezeit nach dem Ereignis neu gestartet", not sleep.asleep)
    busy[0] = True
    advance(60 * 60, sleep, step=30)
    check("Testablauf: 60 min an", not sleep.asleep)
    busy[0] = False
    advance(10 * 60 + 5, sleep, step=5)
    check("nach dem Ablauf wieder aus", sleep.asleep)
    busy[0] = True
    advance(1, sleep)
    check("Ablauf beginnt (z. B. vom Partner): weckt", not sleep.asleep)
    busy[0] = False

    print("Rueckfall: Eingabe verfehlt das schwarze Bild")
    advance(10 * 60 + 5, sleep, step=5)
    check("aus", sleep.asleep)
    watcher.input_resumed.emit()
    app.processEvents()
    check("Eingabe gemeldet: schwarzes Bild noch da", sleep.asleep)
    sleep._fallback.timeout.emit()
    check("nach dem Rueckfall wach", not sleep.asleep and not sleep._overlay.isVisible())

    print("Einstellung 'nie' und Beenden")
    watcher.input_idle.emit()
    sleep.set_timeout_min(0)
    advance(120 * 60, sleep, step=60)
    check("nie: bleibt an", not sleep.asleep)
    sleep.set_timeout_min(1)
    advance(65, sleep, step=5)
    check("1 min: aus", sleep.asleep)
    power.clear()
    sleep.shutdown()
    check("Beenden: Display an, swayidle beendet", power == [True] and not watcher.running and not sleep.asleep,
          str(power))

    print("Modus 'black' (PI-96 c Rueckweg)")
    power.clear()
    sleep2, watcher2 = make(mode="black", minutes=1)
    watcher2.input_idle.emit()
    advance(65, sleep2, step=5)
    check("schwarzes Bild ohne wlopm", sleep2.asleep and power == [], str(power))
    sleep2.wake("Test")
    check("wach ohne wlopm", not sleep2.asleep and power == [], str(power))
    sleep2.shutdown()

    print("swayidle-Ausgabe")
    events = []
    w = ds.IdleWatcher()
    w.input_idle.connect(lambda: events.append("idle"))
    w.input_resumed.connect(lambda: events.append("resume"))
    w.feed(b"idl")
    w.feed(b"e\nresume\n")
    check("Zeilen auch in Stuecken", events == ["idle", "resume"], str(events))
    check("ohne Wayland/swayidle nicht verfuegbar (hier)", not ds.available() or sys.platform.startswith("linux"))

    print("Einstellung")
    import settings as settings_mod
    tmp = pathlib.Path(tempfile.mkdtemp())
    settings_mod.SETTINGS_PATH = tmp / "settings.json"
    settings_mod.SETTINGS_PATH.write_text(json.dumps({"display_sleep_min": 7}), encoding="utf-8")
    s = settings_mod.Settings()
    check("ungueltiger Wert -> 10 min (PI-98 a)", s.display_sleep_min == 10)
    got = []
    s.display_sleep_changed.connect(got.append)
    s.set_display_sleep_min(5)
    check("speichern und melden", s.display_sleep_min == 5 and got == [5]
          and json.loads(settings_mod.SETTINGS_PATH.read_text(encoding="utf-8"))["display_sleep_min"] == 5)
    check("Modus Standard dpms", s.display_sleep_mode == "dpms")
    from settings_tab import SettingsTab
    tab = SettingsTab()
    tab.set_display_sleep(15, False)
    check("Zeile am PC verborgen", tab._display_sleep_row.isHidden())
    tab.set_display_sleep(15, True)
    picked = []
    tab.display_sleep_selected.connect(picked.append)
    tab._display_sleep_combo.setCurrentIndex(tab._display_sleep_combo.findData(30))
    check("Zeile im Touch-Profil, Auswahl gemeldet", not tab._display_sleep_row.isHidden() and picked == [30],
          str(picked))
    check("Texte", tab._display_sleep_combo.itemText(0) == "nie"
          and tab._display_sleep_combo.itemText(tab._display_sleep_combo.findData(10)) == "10 min")

    print()
    if FAILURES:
        print("FEHLGESCHLAGEN:", FAILURES)
        return 1
    print("Alles ok. (nur Oberfläche, swayidle/wlopm nachgebildet, keine Hardware)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
