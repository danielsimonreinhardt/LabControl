"""Kachel "Multimeter" in der Steuerung (Rigol DM858/DM858E, 1.0.14): Messwert, Messfunktion, Messbereich und
Messgeschwindigkeit. Die Kachel meldet DMM_*-Aktionscodes (rigol_dm858e.driver), dieselben wie Testablauf,
Netzwerk und Verbund. Angezeigt wird, was das Geraet zurueckmeldet -- auch eine Umschaltung an der Front."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QVBoxLayout

from i18n import Translator, tr
from icons import IconButton
from panel_color import PanelColorButton, apply_panel_tint
from rigol_dm858e import driver as dmm
from theme import Palette, ThemeManager
from theme import current as current_palette

# So lange behaelt eine Auswahl ihren Stand, auch wenn eine schon laufende Messung noch den alten meldet
HOLD_S = 1.5


def value_text(state: dict) -> str:
    """Messwert mit passendem Vorsatz, "OL" bei Ueberlauf."""
    if state.get("overload"):
        return "OL"
    if state.get("value") is None:
        return "--"
    return dmm.format_value(state["quantity"], state["value"])


def range_text(state: dict) -> str:
    if state.get("range") is None:
        return "--"
    text = dmm.format_range(state["function"], state["range"])
    return f"{text} ({tr('Auto')})" if state.get("range_auto") else text


class DmmControlGroup(QGroupBox):
    dmm_action = Signal(str, str, float)         # device_id, DMM_*-Code, Wert
    panel_color_requested = Signal(str, object)
    rename_requested = Signal(str, str, str)

    def __init__(self, device_id: str, label: str) -> None:
        super().__init__()
        self._device_id = device_id
        self._color_key: str | None = None
        self._state: dict = {}
        self._hold_until = 0.0
        self.setTitle(label)
        outer = QVBoxLayout(self)
        self._subtitle = QLabel()
        self._color_button = PanelColorButton()
        self._color_button.color_selected.connect(lambda key: self.panel_color_requested.emit(self._device_id, key))
        self._rename_button = IconButton("mdi.pencil-outline", "")
        self._rename_button.clicked.connect(self._on_rename_clicked)
        top = QHBoxLayout()
        top.addWidget(self._subtitle, 1)
        top.addWidget(self._color_button)
        top.addWidget(self._rename_button)
        outer.addLayout(top)
        self._value = QLabel("--")
        self._value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        outer.addWidget(self._value)
        self._form = QFormLayout()
        outer.addLayout(self._form)
        self._function_combo = QComboBox()
        self._range_combo = QComboBox()
        self._speed_combo = QComboBox()
        for combo in (self._function_combo, self._range_combo, self._speed_combo):
            combo.activated.connect(lambda _i, c=combo: self._on_activated(c))   # nur Bedienung, nicht setCurrentIndex
            self._form.addRow(" ", combo)
            self._form.labelForField(combo).setStyleSheet("background: transparent;")
        outer.addStretch(1)
        ThemeManager.instance().changed.connect(self._on_theme_changed)
        Translator.instance().language_changed.connect(self._retranslate)
        self._on_theme_changed(current_palette())
        self._retranslate()

    # -- Anzeige -------------------------------------------------------------------------------

    def _retranslate(self) -> None:
        self._color_button.setToolTip(tr("Panel-Farbe wählen…"))
        self._rename_button.setToolTip(tr("Gerät umbenennen"))
        self._form.labelForField(self._function_combo).setText(tr("Messfunktion:"))
        self._form.labelForField(self._range_combo).setText(tr("Messbereich:"))
        self._form.labelForField(self._speed_combo).setText(tr("Geschwindigkeit:"))
        self._function_combo.clear()
        for action, code in dmm.FUNCTION_ACTIONS.items():
            self._function_combo.addItem(tr(dmm.FUNCTIONS[code].label), (action, 0.0))
        self._speed_combo.clear()
        for action, name in dmm.SPEED_ACTIONS.items():
            self._speed_combo.addItem(tr(dmm.SPEED_LABELS[name]), (action, 0.0))
        self._range_key = None   # Bereichsliste neu aufbauen
        self._show_state()

    def _show_state(self) -> None:
        state = self._state
        self._subtitle.setText(tr("Multimeter") + (f" ({state['model']})" if state.get("model") else ""))
        self._value.setText(value_text(state) if state else "--")
        function = state.get("function")
        if function not in dmm.FUNCTIONS:
            self._function_combo.setCurrentIndex(-1)
            for combo in (self._range_combo, self._speed_combo):
                combo.setEnabled(False)
                combo.setCurrentIndex(-1)
            return
        if time.monotonic() < self._hold_until or any(
                c.view().isVisible() for c in (self._function_combo, self._range_combo, self._speed_combo)):
            return
        self._select(self._function_combo, f"DMM_{function}")
        ranges = dmm.ranges_for(function, state.get("model") or "")
        if self._range_key != (function, ranges):
            self._range_key = (function, ranges)
            self._range_combo.clear()
            if ranges:
                self._range_combo.addItem(tr("Automatisch"), (dmm.RANGE_AUTO_ACTION, 0.0))
            for index, value in enumerate(ranges, start=1):
                self._range_combo.addItem(dmm.format_range(function, value), (dmm.RANGE_ACTION, float(index)))
        self._range_combo.setEnabled(bool(ranges))
        if ranges and state.get("range_auto"):
            self._range_combo.setCurrentIndex(0)
        elif ranges and state.get("range"):
            nearest = min(range(len(ranges)), key=lambda i: abs(ranges[i] - state["range"]))
            self._range_combo.setCurrentIndex(nearest + 1)
        speed = state.get("speed")
        self._speed_combo.setEnabled(speed in dmm.SPEEDS)
        if speed in dmm.SPEEDS:
            self._select(self._speed_combo, f"DMM_SPEED_{speed.upper()}")
        else:
            self._speed_combo.setCurrentIndex(-1)

    @staticmethod
    def _select(combo: QComboBox, action: str) -> None:
        for index in range(combo.count()):
            if combo.itemData(index)[0] == action:
                combo.setCurrentIndex(index)
                return

    def set_state(self, state: dict) -> None:
        self._state = dict(state)
        self._show_state()

    def _on_activated(self, combo: QComboBox) -> None:
        action, value = combo.currentData()
        self._hold_until = time.monotonic() + HOLD_S
        self.dmm_action.emit(self._device_id, action, value)

    def _on_theme_changed(self, palette: Palette) -> None:
        self._subtitle.setStyleSheet(f"color: {palette.text_muted}; background: transparent;")
        self._value.setStyleSheet(f"color: {palette.text}; background: transparent; font-size: 20pt; font-weight: bold;")
        apply_panel_tint(self, self._color_key)

    # -- Kachel-Schnittstelle --------------------------------------------------------------

    def set_label(self, label: str) -> None:
        self.setTitle(label)

    def set_panel_color(self, color_key: str | None) -> None:
        self._color_key = color_key
        apply_panel_tint(self, color_key)
        self._color_button.set_current_color(color_key)

    def set_colors_enabled(self, enabled: bool) -> None:
        self._color_button.setVisible(enabled)

    def _on_rename_clicked(self) -> None:
        new_label, ok = QInputDialog.getText(self, tr("Gerät umbenennen"), tr("Name:"), text=self.title())
        if ok and new_label.strip():
            self.rename_requested.emit("dmm", self._device_id, new_label.strip())

    def capture_state(self) -> dict:
        """Presets schalten das Multimeter nicht um: die Messleitungen stecken oft noch fuer etwas anderes."""
        return {}

    def apply_state(self, state: dict) -> None:
        pass
