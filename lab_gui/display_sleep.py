"""Display-Schoner im Touch-Profil (Pi, 1.0.7; PI-96 c, PI-97 a, PI-98 a).

Nach einstellbarer Zeit ohne Bedienung geht das Display aus, eine Beruehrung irgendwo weckt es wieder. Die weckende
Beruehrung loest nichts aus: ein schwarzes Vollbild-Fenster liegt ueber allem und faengt sie ab.

- Keine Eingabe: ``swayidle`` (ext-idle-notify des Compositors) meldet nach PROBE_S Sekunden ohne Eingabe "idle" und
  bei der naechsten Eingabe "resume" -- alle Eingaben, auch in Dialogen, ohne Python-Filter auf jedem Qt-Ereignis.
  Die eigentliche Wartezeit zaehlt DisplaySleep selbst, damit auch Ereignisse (Ablaufende ...) sie neu starten.
- Ausschalten: ``wlopm --off '*'`` (Energiesparmodus des HDMI-Ausgangs, Modus "dpms") plus das schwarze Fenster;
  im Modus "black" nur das schwarze Fenster (Rueckweg, falls ein Display im Energiesparmodus nicht dunkel wird).
- Wach bleiben (PI-97 a): solange keep_awake() wahr ist (Testablauf hier oder ein Ablauf des Partners mit Geraeten
  dieses Rechners). wake() von aussen: Sicherheitsabschaltung, ALLE AUS, Ablaufende, Bestaetigung.
- Nur unter Linux mit Wayland, swayidle und (fuer "dpms") wlopm; sonst bleibt alles wie bisher.
"""
from __future__ import annotations

import logging
import os
import shutil
import sys
import time
from typing import Callable

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QWidget

logger = logging.getLogger(__name__)

_T = QEvent.Type
_PRESS_EVENTS = frozenset({_T.MouseButtonPress, _T.TouchBegin, _T.KeyPress})
_RELEASE_EVENTS = frozenset({_T.MouseButtonRelease, _T.TouchEnd, _T.TouchCancel, _T.KeyRelease})
_INPUT_EVENTS = _PRESS_EVENTS | _RELEASE_EVENTS | frozenset({
    _T.MouseButtonDblClick, _T.MouseMove, _T.TouchUpdate, _T.Wheel, _T.ShortcutOverride, _T.Shortcut,
    _T.ContextMenu})

CHOICES_MIN = (0, 1, 2, 5, 10, 15, 30, 60)   # 0 = aus
DEFAULT_MIN = 10                              # PI-98 a
MODES = ("dpms", "black")
PROBE_S = 5            # swayidle: so lange ohne Eingabe gilt "keine Eingabe" (Zeitpunkt = Meldung - PROBE_S)
CHECK_MS = 1000
RESUME_FALLBACK_MS = 2000   # Eingabe gemeldet, aber das schwarze Fenster bekam keinen Druck: trotzdem wecken


def available(mode: str = "dpms") -> bool:
    """Display-Schoner moeglich: Linux, Wayland, swayidle (und wlopm fuer "dpms")."""
    if not sys.platform.startswith("linux") or not os.environ.get("WAYLAND_DISPLAY"):
        return False
    if shutil.which("swayidle") is None:
        return False
    return mode != "dpms" or shutil.which("wlopm") is not None


class IdleWatcher(QObject):
    """swayidle als Kindprozess: input_idle nach PROBE_S ohne Eingabe, input_resumed bei der naechsten Eingabe."""

    input_idle = Signal()
    input_resumed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._proc: QProcess | None = None
        self._buffer = b""

    def start(self) -> None:
        if self._proc is not None:
            return
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        proc.readyReadStandardOutput.connect(self._read)
        proc.finished.connect(self._on_finished)
        proc.start("swayidle", ["-w", "timeout", str(PROBE_S), "echo idle", "resume", "echo resume"])
        self._proc = proc

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        proc.finished.disconnect(self._on_finished)
        proc.terminate()
        if not proc.waitForFinished(1000):
            proc.kill()

    def _read(self) -> None:
        if self._proc is None:
            return
        self.feed(bytes(self._proc.readAllStandardOutput()))

    def feed(self, data: bytes) -> None:
        """Ausgabe von swayidle ("idle"/"resume" je Zeile, auch in Stuecken)."""
        self._buffer += data
        *lines, self._buffer = self._buffer.split(b"\n")
        for line in lines:
            word = line.strip()
            if word == b"idle":
                self.input_idle.emit()
            elif word == b"resume":
                self.input_resumed.emit()

    def _on_finished(self, code: int, _status) -> None:
        logger.warning("Display-Schoner: swayidle beendet (Code %s), Display bleibt an", code)
        self._proc = None


def set_display_power(on: bool) -> bool:
    """wlopm --on/--off fuer alle Ausgaenge, ohne zu warten."""
    ok = QProcess.startDetached("wlopm", ["--on" if on else "--off", "*"])
    ok = ok[0] if isinstance(ok, tuple) else ok
    if not ok:
        logger.warning("Display-Schoner: wlopm %s nicht ausfuehrbar", "--on" if on else "--off")
    return bool(ok)


class SleepOverlay(QWidget):
    """Schwarzes Vollbild ueber allem: faengt die weckende Beruehrung ab (Druck UND Loslassen), damit darunter
    nichts ausgeloest wird."""

    pressed = Signal()
    released = Signal()

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setObjectName("displaySleepOverlay")
        # modal: liegt ueber einem offenen Dialog und bekommt dessen Eingaben
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.setAutoFillBackground(True)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor("black"))
        self.setPalette(palette)
        self.setStyleSheet("QWidget#displaySleepOverlay { background-color: black; }")
        self.is_pressed = False

    def mousePressEvent(self, event) -> None:   # Touch kommt als synthetisierte Maus an
        self.is_pressed = True
        self.pressed.emit()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self.is_pressed = False
        self.released.emit()
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        event.accept()

    def keyPressEvent(self, event) -> None:
        self.pressed.emit()
        self.released.emit()
        event.accept()


class DisplaySleep(QObject):
    """Zeitsteuerung des Display-Schoners. watcher/power/clock austauschbar fuer Pruefungen."""

    sleep_changed = Signal(bool)   # True = Display aus

    def __init__(self, keep_awake: Callable[[], bool], parent: QObject | None = None,
                 watcher: IdleWatcher | None = None, power: Callable[[bool], bool] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(parent)
        self._keep_awake = keep_awake
        self._watcher = watcher if watcher is not None else IdleWatcher(self)
        self._power = power if power is not None else set_display_power
        self._clock = clock
        self._timeout_s = DEFAULT_MIN * 60
        self._mode = "dpms"
        self._enabled = False
        self._asleep = False
        self._input_idle = False
        now = clock()
        self._last_input = now
        self._last_event = now
        self._overlay: SleepOverlay | None = None
        self._watcher.input_idle.connect(self._on_input_idle)
        self._watcher.input_resumed.connect(self._on_input_resumed)
        self._timer = QTimer(self)
        self._timer.setInterval(CHECK_MS)
        self._timer.timeout.connect(self.check)
        self._fallback = QTimer(self)
        self._fallback.setSingleShot(True)
        self._fallback.setInterval(RESUME_FALLBACK_MS)
        self._fallback.timeout.connect(self._finish_wake_if_untouched)

    # -- Einstellungen ------------------------------------------------------------------------------------------

    @property
    def asleep(self) -> bool:
        return self._asleep

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_timeout_min(self, minutes: int) -> None:
        self._timeout_s = max(0, int(minutes)) * 60
        self._last_event = self._clock()
        if self._timeout_s == 0 and self._asleep:
            self.wake("Display-Schoner aus")

    def set_mode(self, mode: str) -> None:
        self._mode = mode if mode in MODES else "dpms"

    def set_enabled(self, on: bool) -> None:
        if on == self._enabled:
            return
        self._enabled = on
        if on:
            self._last_event = self._clock()
            self._input_idle = False
            self._watcher.start()
            if self._mode == "dpms":
                self._power(True)   # falls ein Absturz das Display aus hinterlassen hat
            self._timer.start()
        else:
            self._timer.stop()
            if self._asleep:
                self.wake("Display-Schoner aus")
            self._watcher.stop()

    def shutdown(self) -> None:
        """Beim Beenden: Display wieder an, swayidle beenden."""
        self._timer.stop()
        if self._asleep:
            self.wake("Beenden")
        self._watcher.stop()

    # -- Ablauf -------------------------------------------------------------------------------------------------

    def wake(self, reason: str = "") -> None:
        """Ereignis (Sicherheitsabschaltung, Ablaufende ...): Display an und Wartezeit neu starten."""
        self._last_event = self._clock()
        if not self._asleep:
            return
        logger.info("Display an (%s)", reason or "Ereignis")
        if self._mode == "dpms":
            self._power(True)
        self._hide_overlay()

    def check(self) -> None:
        if not self._enabled:
            return
        now = self._clock()
        if self._keep_awake():
            if self._asleep:
                self.wake("Testablauf")
            self._last_event = now
            return
        if self._asleep or self._timeout_s == 0:
            return
        if not self._input_idle:
            self._last_input = now
        if now - max(self._last_input, self._last_event) >= self._timeout_s:
            self._sleep()

    def eventFilter(self, obj, event) -> bool:
        """Nur solange das Display aus ist installiert: Eingaben an ANDERE Fenster (falls die Beruehrung das
        schwarze Bild verfehlt, z. B. ein Dialog liegt davor) werden geschluckt und wecken wie das schwarze Bild."""
        if not self._asleep or event.type() not in _INPUT_EVENTS:
            return False
        overlay = self._overlay
        if overlay is not None and (obj is overlay or obj is overlay.windowHandle()):
            return False
        if event.type() in _PRESS_EVENTS:
            self._on_overlay_pressed()
        elif event.type() in _RELEASE_EVENTS:
            self._on_overlay_released()
        return True

    def _sleep(self) -> None:
        logger.info("Display aus (%d min ohne Bedienung, %s)", self._timeout_s // 60,
                    "Energiesparmodus" if self._mode == "dpms" else "schwarzes Bild")
        self._asleep = True
        app = QCoreApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        overlay = self._ensure_overlay()
        overlay.is_pressed = False
        overlay.showFullScreen()
        overlay.raise_()
        overlay.activateWindow()
        if self._mode == "dpms":
            self._power(False)
        self.sleep_changed.emit(True)

    def _ensure_overlay(self) -> SleepOverlay:
        if self._overlay is None:
            self._overlay = SleepOverlay()
            self._overlay.pressed.connect(self._on_overlay_pressed)
            self._overlay.released.connect(self._on_overlay_released)
        return self._overlay

    def _hide_overlay(self) -> None:
        self._fallback.stop()
        if self._overlay is not None:
            self._overlay.hide()
        if self._asleep:
            self._asleep = False
            app = QCoreApplication.instance()
            if app is not None:
                app.removeEventFilter(self)
            self.sleep_changed.emit(False)

    def _on_overlay_pressed(self) -> None:
        if not self._asleep:
            return
        logger.info("Display an (Berührung)")
        self._last_event = self._clock()
        if self._mode == "dpms":
            self._power(True)

    def _on_overlay_released(self) -> None:
        # erst beim Loslassen weg: sonst traefe das Loslassen den Knopf darunter
        self._last_event = self._clock()
        self._hide_overlay()

    def _on_input_idle(self) -> None:
        self._input_idle = True
        self._last_input = self._clock() - PROBE_S

    def _on_input_resumed(self) -> None:
        self._input_idle = False
        self._last_input = self._clock()
        if self._asleep:
            # Display schon anschalten; das schwarze Fenster bleibt bis zum Loslassen. Kam die Beruehrung dort
            # nicht an (anderes Fenster vorn), weckt der Rueckfall nach RESUME_FALLBACK_MS trotzdem.
            if self._mode == "dpms":
                self._power(True)
            self._fallback.start()

    def _finish_wake_if_untouched(self) -> None:
        if self._asleep and not (self._overlay is not None and self._overlay.is_pressed):
            logger.info("Display an (Eingabe außerhalb des schwarzen Bildes)")
            self._last_event = self._clock()
            self._hide_overlay()
