"""Control-Tab: Eingabemasken fuer die wichtigsten Funktionen aller verbundenen Geraete.

Pro verbundener Geraete-Instanz (Last oder Netzteil) wird eine eigene,
unabhaengige Steuersektion angezeigt -- bei zwei baugleichen Netzteilen also
zwei Sektionen, die getrennt voneinander angesteuert werden koennen. Eine
Sektion erscheint erst, wenn das zugehoerige Geraet verbunden ist, und wird
beim Trennen wieder versteckt (nicht zerstoert), damit beim Wiederverbinden
keine eingestellten Werte verloren gehen.
"""
from __future__ import annotations

import bisect
import time
from pathlib import Path

import qtawesome as qta
from PySide6.QtCore import (
    QEasingCurve, QEvent, QMimeData, QObject, QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer, Signal,
)
from PySide6.QtGui import QColor, QDrag, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import Translator, tr
from icons import IconButton
from jds66xx import driver as jds_driver
from jds66xx.driver import WAVE_DC, WAVE_PULSE
from fg_profiles import FG_PARAM_ACTIONS, module_of_state as fg_module_of_state
from microhil.driver import (
    AOUT_COUNT,
    AOUT_MAX_MV,
    OUT_COUNT,
    PWM_COUNT,
    PWR12_COUNT,
    RELAY_COUNT,
    defects_for_device_id,
)
from microhil_panel import _dot_pixmap
from no_device_tile import NoDeviceTile
from panel_color import PanelColorButton, apply_panel_tint
from picoscope_panel import STATUS_TEXT as PICOSCOPE_STATUS_TEXT
from presets import PresetStore, SLOT_COUNT
from step_spinbox import SteppedDoubleSpinBox, SteppedSpinBox
from theme import METRICS, Palette, ThemeManager, form_control_qss, set_tone, touch_active
from touch_keypad import attach_hex_keypad, set_apply_partner
from theme import current as current_palette
from tile_grid import (
    CONTROL_TILE_DRAG_MIME_TYPE,
    PANEL_DRAG_HANDLE_HEIGHT,
    cell_size_ratchet,
    make_drag_pixmap,
    place_tiles,
)

# Obergrenze der im Live-Traffic-Tisch angezeigten Zeilen (siehe
# CanControlGroup.append_frame) -- reine GUI-Anzeige, kein Log/Export, daher
# reicht ein kleiner Ausschnitt der zuletzt empfangenen Frames.
CAN_TRAFFIC_ROW_LIMIT = 50

# So lange (s) nach der letzten Eingabe in einem Sollwert-/Grenzwertfeld des
# Batterie-Simulators ueberschreibt der gemeldete Zustand das Feld nicht (siehe
# BattSimControlGroup._keeps_user_edit). Danach zeigt es wieder den Geraetezustand.
BATTSIM_EDIT_HOLD_S = 30.0
CAN_STANDARD_ID_MAX = 0x7FF
CAN_EXTENDED_ID_MAX = 0x1FFFFFFF


def _format_can_id(arbitration_id: int, extended: bool) -> str:
    return f"0x{arbitration_id:X}" if extended else f"0x{arbitration_id:03X}"


def _format_can_delta(seconds: float | None) -> str:
    """Anzeige-Text des Zeitabstands zweier Frames mit gleicher ID (Delta-Ansicht
    der CAN-Kachel): unter 1 s in ms, darueber in s. None = noch kein Vorgaenger."""
    if seconds is None:
        return "–"
    if seconds < 1.0:
        return f"{seconds * 1000:.1f} ms"
    return f"{seconds:.3f} s"


def _format_decoded_value(value: object) -> str:
    """Anzeige-Text eines einzelnen DBC-decodierten Signalwerts (siehe
    CanControlGroup.append_decoded_signals) -- cantools liefert je nach
    Signaldefinition int/float (skalierter Messwert) oder str (VAL_-Enum-
    Choice, z.B. "CHARGING" statt der rohen Zahl). Floats werden ohne
    unnoetige Nachkommastellen dargestellt (z.B. "12.3" statt "12.300000000000001",
    ein bekanntes Rundungsartefakt reiner IEEE-754-Multiplikation bei der
    Skalierung)."""
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


# Feste Kachelgroessen im Control-Tab-Raster (FEATURES.md Punkt 4), als
# Vielfache einer Basiszelle (siehe ControlTab._relayout_grid): Small ist
# 1x1, die uebrigen sind Vielfache davon. Werte sind (col_span, row_span).
TILE_SPANS: dict[str, tuple[int, int]] = {
    "small": (1, 1),
    "mid_h": (2, 1),
    "mid_v": (1, 2),
    "big": (2, 2),
}
# kind -> Kachelgroesse. Small fuer Last/Netzteil (wenige Formularzeilen),
# Big fuer microHIL (mit Abstand die meisten Bedienelemente), alles andere
# (aktuell nur "can", das analog zum bestehenden `else: CanControlGroup`-
# Zweig in on_device_known behandelt wird) bekommt Mid_v -- der Live-
# Traffic-Tisch (CanControlGroup._traffic_table) braucht mehr Hoehe als
# Breite.
TILE_SIZE_BY_KIND: dict[str, str] = {
    "load": "small", "psu": "small", "hil": "big", "fg": "big", "picoscope": "small", "scpiscope": "small",
    "battsim": "big", "jlink": "small", "dmm": "small",
}

# Obergrenze fuer das Strombegrenzung-Eingabefeld (HilControlGroup) -- rein
# provisorisch: die Firmware kennt aktuell noch kein Kommando dafuer (siehe
# microhil/driver.py: set_current_limit()-Docstring), es gibt also keine
# vom Geraet vorgegebene Grenze, an der sich dieser Wert orientieren koennte.
HIL_CURRENT_LIMIT_MAX_MA = 3000

# Interner SCPI-Funktionscode (siehe korad_kel102/driver.py: FUNCTIONS) ->
# deutscher Basis-Anzeigename (Uebersetzungsschluessel fuer i18n.tr).
LOAD_MODES = {
    "CURR": "Konstantstrom (CC)",
    "VOLT": "Konstantspannung (CV)",
    "RES": "Konstantwiderstand (CR)",
    "POW": "Konstantleistung (CW)",
    "SHORT": "Kurzschluss (SHORT)",
}

LOAD_MODE_UNITS = {
    "CURR": ("A", 0, 40),
    "VOLT": ("V", 0, 150),
    "RES": ("Ohm", 0, 7500),
    "POW": ("W", 0, 300),
    "SHORT": ("", 0, 0),
}


def _row_stylesheet(pal: Palette) -> str:
    """Stylesheet fuer den _row()-Wrapper: transparent (siehe theme.
    no_own_background) DAMIT ZUSAETZLICH theme.form_control_qss(), sonst
    schlaegt eine individuelle Panel-Faerbung (panel_color.apply_panel_tint)
    auf die in der Zeile enthaltenen Buttons/Eingabefelder durch (BUGS.md
    #10f, an echter Hardware reproduziert).

    WICHTIG: "background: transparent" MUSS hier als "QWidget { ... }"-Regel
    mit explizitem Typ-Selektor stehen, NICHT als nackte Eigenschaft ohne
    Selektor -- siehe ausfuehrliche Begruendung in panel_color.
    apply_panel_tint(). Ein QWidget-Typ-Selektor matcht zwar technisch auch
    die enthaltenen QPushButton/QDoubleSpinBox (Qt-QSS-Typselektoren matchen
    Subklassen), die nachfolgende spezifischere "QPushButton { ... }"-Regel
    aus form_control_qss() gewinnt dort aber zuverlaessig (normale
    QSS-Spezifitaet innerhalb ein und desselben Stylesheets, per Test
    bestaetigt) -- nur der ungenutzte Rest-Platz in der Zeile bleibt
    transparent und zeigt die (ggf. getoente) GroupBox-Flaeche durch."""
    return f"QWidget {{ background: transparent; }}\n{form_control_qss(pal)}"


def _row(*widgets: QWidget) -> QWidget:
    """Reiht Widgets (z.B. Eingabefeld + Setzen-Button) in einer Zeile auf."""
    container = QWidget()
    container.setStyleSheet(_row_stylesheet(current_palette()))
    row_layout = QHBoxLayout(container)
    row_layout.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        row_layout.addWidget(widget)
    row_layout.addStretch()
    # Touch-Profil: "Setzen" im Zahlenfeld loest den Uebernehmen-Knopf (✓) dieser Zeile aus
    for field, button in zip(widgets, widgets[1:]):
        # nur echte Knoepfe, kein Haekchen (CAN-ID-Zeile: "Extended" daneben)
        if isinstance(field, QAbstractSpinBox) and isinstance(button, QAbstractButton) and not button.isCheckable():
            set_apply_partner(field, button)
    return container


def _hide_form_row(widget: QWidget) -> None:
    """Widget samt Formular-Beschriftung ausblenden (Partnerkachel, ControlTab.set_remote); steht es nicht in
    einem QFormLayout, nur das Widget."""
    parent = widget.parentWidget()
    node = parent.layout() if parent is not None else None
    stack = [node] if node is not None else []
    while stack:
        layout = stack.pop()
        if isinstance(layout, QFormLayout) and layout.indexOf(widget) >= 0:
            layout.setRowVisible(widget, False)
            return
        for i in range(layout.count()):
            child = layout.itemAt(i).layout()
            if child is not None:
                stack.append(child)
    widget.hide()


def _detint_label(form: QFormLayout, field: QWidget | QHBoxLayout) -> None:
    """Laesst die von QFormLayout automatisch erzeugte Zeilen-Beschriftung
    (z.B. "Sollwert:") die individuelle Panel-Faerbung durchscheinen, statt
    opak die allgemeine Seitenhintergrundfarbe zu zeigen -- anders als
    _row_stylesheet() betrifft das NUR reinen Text (color bleibt unberuehrt),
    keine Buttons/Eingabefelder, die sollen weiterhin die normale
    Theme-Farbe behalten (siehe BUGS.md #10f). Eine reine "background:
    transparent"-Eigenschaft ohne weitere Selektor-Regeln im selben String
    ist hier -- anders als bei _row_stylesheet()/apply_panel_tint() -- sicher
    (siehe deren Docstrings zur Ursache), da nichts anderes damit gemischt
    wird; deshalb auch ohne Theme-Wechsel-Refresh, die Eigenschaft ist
    farbunabhaengig."""
    label = form.labelForField(field)
    if label is not None:
        label.setStyleSheet("background: transparent;")


def _style_toggle_buttons(
    on_button: QPushButton, off_button: QPushButton, state: bool | None, pal: Palette
) -> None:
    """Hebt den Button des aktiven Zustands hervor: EIN gruen gefuellt, AUS neutral (dunklere
    Flaeche, kraeftiger Rahmen, fett). Bis 0.38.2 war aktives AUS rot gefuellt -- Rot steht sonst fuer
    Gefahr (ALLE AUS, FAIL), markierte hier aber den sicheren Zustand (GUI-Review UX-3, 11.11.2026).

    state=None (Zustand noch unbekannt, z.B. vor der ersten Hardware-Rueckfrage
    bei der Last) laesst beide Buttons im neutralen Standard-Look.

    Nutzt bewusst pal.check_pass statt pal.success: success ist eine reine
    Schriftfarbe (siehe theme.Palette), die EIN/AUS-Anzeige eines Ausgangs ist eine sicherheitsrelevante
    Information (auf einen Blick erkennbar, ob Spannung/Strom anliegt) und
    muss deshalb in beiden Themes gruen bleiben -- check_pass ist genau dafuer
    vorgesehen (siehe dessen Docstring in theme.py)."""
    # Zustandsupdates kommen mit 10 Hz je Geraet; setStyleSheet loest jedes Mal ein Neu-Polieren
    # des Widgets aus, auch wenn sich nichts geaendert hat -- deshalb nur bei Aenderung setzen.
    style_key = (state, pal.check_pass, pal.border, pal.border_strong, pal.text, pal.on_status)
    if getattr(on_button, "_toggle_style_key", None) == style_key:
        return
    on_button._toggle_style_key = style_key
    on_style = f"background-color: {pal.check_pass}; color: {pal.on_status}; font-weight: bold;"
    off_style = (f"background-color: {pal.border}; color: {pal.text}; font-weight: bold;"
                 f" border: 2px solid {pal.border_strong};")
    on_button.setStyleSheet(on_style if state is True else "")
    off_button.setStyleSheet(off_style if state is False else "")


class _DigitalOutToggle(QPushButton):
    """Schalter fuer die Digitalausgaenge (OUT1-8) in HilControlGroup --
    LED-Punkt + Kanalnummer, dieselbe Ikonografie wie im Dashboard
    (microhil_panel.DOT_ON/DOT_OFF), hier zusaetzlich klickbar. Ersetzt den
    ehemaligen _channel_toggle (blosse Farbfuellung ohne jede Kennzeichnung
    im AUS-Zustand): Variante 04 aus dem Schalterkatalog, vom Nutzer
    ausdruecklich fuer OUT1-8 gewaehlt. Vorteil gegenueber Farbfuellung
    allein: identische Bildsprache in Dashboard und Control-Tab -- derselbe
    Punkt bedeutet ueberall dasselbe.

    Dot-Icon als QLabel-Pixmap (wie microhil_panel._dot_cell), NICHT ueber
    QToolButton.setIcon()/setIconSize(): eine erste Fassung nutzte genau das
    und produzierte in der echten App (nicht im Offscreen-Preview-Skript!)
    einen auf einen Strich zusammengequetschten Punkt -- QToolButtons interne
    Icon-Rect-Berechnung fuer ToolButtonTextUnderIcon skaliert das Icon
    offenbar nicht immer seitenverhaeltnistreu, wenn das Widget insgesamt
    sehr klein ist. Zwei echte QLabel in einer QVBoxLayout (wie im Dashboard
    seit je bewaehrt) umgehen dieses Problem, weil QLabel.setPixmap() das
    Bild unveraendert zeichnet, ohne eigene Skalierungslogik."""

    def __init__(self, number: int) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setFixedSize(36, 44)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 4)
        layout.setSpacing(2)
        self.dot_label = QLabel()
        self.dot_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dot_label.setStyleSheet("background: transparent; border: none;")
        self.number_label = QLabel(str(number))
        self.number_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.number_label.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(self.dot_label)
        layout.addWidget(self.number_label)


def _digital_out_toggle(number: int) -> _DigitalOutToggle:
    return _DigitalOutToggle(number)


def _style_digital_out_toggle(button: _DigitalOutToggle, on: bool, pal: Palette) -> None:
    """Setzt LED-Pixmap, Zahlenfarbe und Rahmen eines _DigitalOutToggle
    passend zum Checked-Zustand -- Icon/Farbe exakt wie microhil_panel.
    _dot_pixmap (check_pass statt success, siehe dessen Begruendung in
    theme.py: die EIN/AUS-Anzeige eines Ausgangs ist sicherheitsrelevant und
    muss deshalb in beiden Themes gruen bleiben)."""
    # Siehe _style_toggle_buttons: nur bei geaendertem Zustand/geaenderter Palette neu setzen.
    touch = touch_active()
    style_key = (on, pal.check_pass, pal.text_muted, pal.text, pal.border, pal.surface_alt, pal.focus, touch)
    if getattr(button, "_toggle_style_key", None) == style_key:
        return
    button._toggle_style_key = style_key
    button.dot_label.setPixmap(_dot_pixmap(on, pal))
    button.number_label.setStyleSheet(f"background: transparent; border: none; color: {pal.text};")
    button.setStyleSheet(
        f"QPushButton {{ border: 1px solid {pal.border}; border-radius: {METRICS.radius_md}px; "
        f"background-color: {pal.surface_alt}; }}"
        + ("" if touch else f"QPushButton:focus {{ border-color: {pal.focus}; }}")   # Touch: 1.0.6
    )


class _SegmentedToggle(QPushButton):
    """Zweigeteilter AUS|EIN-Schalter fuer Relais und 12V-Ausgaenge in
    HilControlGroup -- Variante 07 aus dem Schalterkatalog, vom Nutzer
    ausdruecklich fuer diese beiden Gruppen gewaehlt (nur bis zu 4 Kanaele,
    das rechtfertigt den zusaetzlichen Platzbedarf gegenueber der
    kompakteren LED-Variante bei OUT1-8): ausgeschriebener Text statt
    blosser Farbcodierung, wichtig bei Relais/12V, wo ein versehentlich
    uebersehener EIN-Zustand echte Spannung am Ausgang bedeutet.

    Eigener paintEvent statt QSS: ein Qt-Stylesheet kennt pro Widget-Zustand
    nur EINE Hintergrundfarbe, kann also nicht zwei unabhaengig gefaerbte
    Textbereiche in demselben Button gleichzeitig darstellen. isChecked()/
    toggled/setChecked bleiben unveraendert (geerbt von QPushButton) --
    HilControlGroup behandelt diesen Schalter dadurch identisch zum
    ehemaligen _channel_toggle."""

    SEGMENT_LABELS = ("AUS", "EIN")

    def __init__(self) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setFixedSize(72, 30)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        pal = current_palette()
        on = self.isChecked()
        enabled = self.isEnabled()
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        half_width = rect.width() / 2
        off_rect = QRectF(rect.left(), rect.top(), half_width, rect.height())
        on_rect = QRectF(rect.left() + half_width, rect.top(), half_width, rect.height())

        idle_bg = QColor(pal.surface_alt)
        muted = QColor(pal.text_muted)
        off_bg = QColor(pal.border) if (not on and enabled) else idle_bg
        on_bg = QColor(pal.check_pass) if (on and enabled) else idle_bg
        off_text = QColor(pal.text) if (not on and enabled) else muted
        on_text = QColor(pal.on_status) if (on and enabled) else muted

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip_path = QPainterPath()
        radius = METRICS.radius_md
        clip_path.addRoundedRect(rect, radius, radius)
        painter.setClipPath(clip_path)
        painter.fillRect(off_rect, off_bg)
        painter.fillRect(on_rect, on_bg)
        painter.setClipping(False)

        painter.setPen(QPen(off_text))
        painter.drawText(off_rect, Qt.AlignmentFlag.AlignCenter, tr(self.SEGMENT_LABELS[0]))
        painter.setPen(QPen(on_text))
        painter.drawText(on_rect, Qt.AlignmentFlag.AlignCenter, tr(self.SEGMENT_LABELS[1]))

        # Tastaturfokus: Rahmen in Fokusfarbe und doppelt so breit.
        if self.hasFocus():
            painter.setPen(QPen(QColor(pal.focus), METRICS.focus_width))
        else:
            painter.setPen(QPen(QColor(pal.border), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, radius, radius)
        painter.end()


def _segmented_toggle_cell(label_text: str) -> tuple[QWidget, _SegmentedToggle, QLabel]:
    """Ein _SegmentedToggle mit vorangestelltem Kanal-Label (z.B. "REL1") --
    anders als bei _digital_out_toggle steckt die Kanalkennung hier NICHT im
    Schalter selbst (kein Platz neben "AUS"/"EIN"), sondern in einem
    separaten Label darueber (siehe Schalterkatalog, Variante 07: "Kanal-ID:
    separates Label davor")."""
    cell = QWidget()
    layout = QVBoxLayout(cell)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(2)
    caption = QLabel(label_text)
    caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
    toggle = _SegmentedToggle()
    layout.addWidget(caption, alignment=Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(toggle, alignment=Qt.AlignmentFlag.AlignCenter)
    return cell, toggle, caption


class LoadControlGroup(QGroupBox):
    apply_function = Signal(str, str)         # device_id, SCPI mode code
    apply_setpoint = Signal(str, str, float)  # device_id, SCPI mode code, value
    set_input = Signal(str, bool)             # device_id, on
    panel_color_requested = Signal(str, object)  # device_id, color_key (str | None)
    rename_requested = Signal(str, str, str)  # kind, device_id, new_label

    def __init__(self, device_id: str, label: str) -> None:
        super().__init__()
        self._device_id = device_id
        self._color_key: str | None = None
        # Geraetename als natives QGroupBox-Title (wie DashboardWidget/
        # _DevicePanel), statt als eigenes QLabel im Panel-Inneren.
        self.setTitle(label)

        outer = QVBoxLayout(self)
        self._subtitle = QLabel()
        # background: transparent -- sonst zeigt dieses direkt im GroupBox-
        # Layout haengende QLabel opak den allgemeinen Seitenhintergrund statt
        # der GroupBox-Flaeche (siehe theme.no_own_background).
        self._subtitle.setStyleSheet(f"color: {current_palette().text_muted}; background: transparent;")
        self._color_button = PanelColorButton()
        self._color_button.color_selected.connect(self._on_color_selected)
        # Umbenennen-Button sitzt seit BUGS.md #10c hier statt im Dashboard-
        # Panel (dort entfernt) -- Control-Tab ist der einzige Ort mit
        # Geraete-Bedienelementen, daher passt eine Umbenennen-Aktion
        # thematisch besser hierher als ins reine Anzeige-Dashboard.
        self._rename_button = IconButton("mdi.pencil-outline", "")
        self._rename_button.clicked.connect(self._on_rename_clicked)
        subtitle_row = QHBoxLayout()
        subtitle_row.addWidget(self._subtitle, 1)
        subtitle_row.addWidget(self._color_button)
        subtitle_row.addWidget(self._rename_button)
        outer.addLayout(subtitle_row)
        ThemeManager.instance().changed.connect(self._on_theme_changed)

        self._form = QFormLayout()
        outer.addLayout(self._form)

        self._mode_combo = QComboBox()
        self._populate_mode_combo()
        self._mode_combo.currentIndexChanged.connect(self._on_mode_index_changed)
        self._form.addRow(" ", self._mode_combo)
        _detint_label(self._form, self._mode_combo)

        self._setpoint_spin = SteppedDoubleSpinBox()
        self._setpoint_spin.setDecimals(3)
        self._setpoint_spin.setMaximumWidth(150)
        self._apply_button = IconButton("mdi.check", "")   # wie alle anderen ✓-Knoepfe
        self._apply_button.clicked.connect(self._on_apply)
        self._setpoint_row = _row(self._setpoint_spin, self._apply_button)
        self._form.addRow(" ", self._setpoint_row)
        _detint_label(self._form, self._setpoint_row)
        self._on_mode_index_changed(self._mode_combo.currentIndex())

        # Ausgang-Schalter sitzen ganz unten im Panel -- der Stretch drueckt
        # sie an den unteren Rand, auch wenn das Panel (siehe ControlTab.
        # _relayout_grid) auf die Hoehe seiner Rasterzelle gebracht wird.
        outer.addStretch(1)
        self._output_form = QFormLayout()
        self._input_layout = input_layout = QHBoxLayout()
        self._on_button = QPushButton()
        self._off_button = QPushButton()
        # Expanding statt addStretch(): beide Buttons teilen sich zu gleichen
        # Teilen die Feldbreite, die QFormLayout auch den anderen Zeilen
        # (Modus-Combo, Sollwert-Spinbox) gibt, statt schmal und mit
        # ungenutztem Leerraum danebenzustehen.
        self._on_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._off_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._on_button.clicked.connect(lambda: self.set_input.emit(self._device_id, True))
        self._off_button.clicked.connect(lambda: self.set_input.emit(self._device_id, False))
        input_layout.addWidget(self._on_button)
        input_layout.addWidget(self._off_button)
        self._output_form.addRow(" ", input_layout)
        _detint_label(self._output_form, input_layout)
        outer.addLayout(self._output_form)

        # Solange noch keine Hardware-Rueckfrage eingetroffen ist (siehe
        # set_input_state, gespeist vom DeviceWorker-Polling), ist der
        # tatsaechliche Eingangszustand unbekannt -- neutrale Buttons statt
        # eines geratenen Zustands.
        self._input_on: bool | None = None
        self._update_input_buttons()

        Translator.instance().language_changed.connect(self._retranslate)
        self._retranslate()

    def _populate_mode_combo(self) -> None:
        current_code = self._mode_combo.currentData() if self._mode_combo.count() else None
        self._mode_combo.blockSignals(True)
        self._mode_combo.clear()
        for code, base_label in LOAD_MODES.items():
            self._mode_combo.addItem(tr(base_label), code)
        index = self._mode_combo.findData(current_code) if current_code else 0
        self._mode_combo.setCurrentIndex(max(index, 0))
        self._mode_combo.blockSignals(False)

    def _retranslate(self) -> None:
        self._subtitle.setText(tr("Elektronische Last (KEL102)"))
        self._color_button.setToolTip(tr("Panel-Farbe wählen…"))
        self._rename_button.setToolTip(tr("Gerät umbenennen"))
        self._populate_mode_combo()
        self._form.labelForField(self._mode_combo).setText(tr("Modus:"))
        self._form.labelForField(self._setpoint_row).setText(tr("Sollwert:"))
        self._apply_button.setToolTip(tr("Übernehmen"))
        self._on_button.setText(tr("EIN"))
        self._off_button.setText(tr("AUS"))
        self._output_form.labelForField(self._input_layout).setText(tr("Ausgang:"))

    def set_input_state(self, on: bool) -> None:
        self._input_on = on
        self._update_input_buttons()

    # Geraetestand in die Felder (PI-43 b): nur bei Aenderung am Geraet und nie in ein Feld, in dem gerade
    # jemand tippt -- der Verbund-Partner meldet jede Sekunde, der eigene Worker nach jeder Bedienung
    _LOAD_FUNCTION_CODES = {"CC": "CURR", "CV": "VOLT", "CR": "RES", "CW": "POW"}

    def set_device_mode(self, function_code: str) -> None:
        code = self._LOAD_FUNCTION_CODES.get(str(function_code).upper(), str(function_code).upper())
        if code not in LOAD_MODES or code == getattr(self, "_device_mode", None):
            return
        self._device_mode = code
        if self._mode_combo.hasFocus() or self._mode_combo.view().isVisible() or self._setpoint_spin.hasFocus():
            return
        index = self._mode_combo.findData(code)
        if index >= 0 and index != self._mode_combo.currentIndex():
            self._mode_combo.setCurrentIndex(index)   # -> _on_mode_index_changed: Einheit und Bereich

    def set_device_setpoint(self, mode_code: str, value: float) -> None:
        key = (str(mode_code), round(float(value), 6))
        if key == getattr(self, "_device_setpoint", None):
            return
        self._device_setpoint = key
        if self._setpoint_spin.hasFocus() or self._mode_combo.hasFocus() or self._mode_combo.view().isVisible():
            return
        index = self._mode_combo.findData(key[0])
        if index >= 0 and index != self._mode_combo.currentIndex():
            self._mode_combo.setCurrentIndex(index)
        self._setpoint_spin.blockSignals(True)
        self._setpoint_spin.setValue(key[1])
        self._setpoint_spin.blockSignals(False)

    def _update_input_buttons(self) -> None:
        _style_toggle_buttons(self._on_button, self._off_button, self._input_on, current_palette())

    def _on_theme_changed(self, palette: Palette) -> None:
        self._subtitle.setStyleSheet(f"color: {palette.text_muted}; background: transparent;")
        self._setpoint_row.setStyleSheet(_row_stylesheet(palette))
        self._update_input_buttons()
        apply_panel_tint(self, self._color_key)

    def set_label(self, label: str) -> None:
        self.setTitle(label)

    def _on_color_selected(self, color_key) -> None:
        self.panel_color_requested.emit(self._device_id, color_key)

    def set_panel_color(self, color_key: str | None) -> None:
        self._color_key = color_key
        apply_panel_tint(self, color_key)
        self._color_button.set_current_color(color_key)

    def set_colors_enabled(self, enabled: bool) -> None:
        """Blendet den Panel-Farbe-Button aus, solange individuelle
        Panel-Farben global deaktiviert sind (Einstellungen-Tab) -- eine
        Auswahlmoeglichkeit fuer eine Funktion anzuzeigen, die gerade gar
        nicht wirkt, waere irrefuehrend."""
        self._color_button.setVisible(enabled)

    def _on_rename_clicked(self) -> None:
        new_label, ok = QInputDialog.getText(
            self, tr("Gerät umbenennen"), tr("Name:"), text=self.title()
        )
        if ok and new_label.strip():
            self.rename_requested.emit("load", self._device_id, new_label.strip())

    def _on_mode_index_changed(self, index: int) -> None:
        code = self._mode_combo.itemData(index)
        unit, lo, hi = LOAD_MODE_UNITS[code]
        self._setpoint_spin.setSuffix(f" {unit}" if unit else "")
        self._setpoint_spin.setRange(lo, hi)
        self._setpoint_spin.setEnabled(code != "SHORT")

    def _on_apply(self) -> None:
        code = self._mode_combo.currentData()
        self.apply_function.emit(self._device_id, code)
        if code != "SHORT":
            self.apply_setpoint.emit(self._device_id, code, self._setpoint_spin.value())

    def capture_state(self) -> dict:
        """Aktueller Zustand fuer die globale Preset-Leiste (siehe PresetBar).

        Schaltstatus nur enthalten, wenn er bereits per Hardware-Rueckfrage
        bekannt ist (siehe set_input_state) -- sonst wuerde ein spaeteres
        Laden dieses Presets einen ungeprueft geratenen Zustand erzwingen.
        """
        state = {"mode": self._mode_combo.currentData(), "value": self._setpoint_spin.value()}
        if self._input_on is not None:
            state["input_on"] = self._input_on
        return state

    def apply_state(self, state: dict) -> None:
        """Uebernimmt ein Preset (siehe PresetBar) -- fuellt die Felder UND
        schreibt sofort auf die Hardware (Sollwert per _on_apply, Eingang per
        set_input), da ein Schaltstatus anders als ein reiner Sollwert nicht
        sinnvoll nur "vorbelegt, aber nicht angewendet" dargestellt werden
        kann."""
        index = self._mode_combo.findData(state.get("mode"))
        if index >= 0:
            self._mode_combo.setCurrentIndex(index)
        try:
            self._setpoint_spin.setValue(float(state.get("value", 0.0)))
        except (TypeError, ValueError):
            pass
        self._on_apply()
        if "input_on" in state:
            self.set_input.emit(self._device_id, bool(state["input_on"]))


class PsuControlGroup(QGroupBox):
    set_voltage = Signal(str, float)   # device_id, volts
    set_current = Signal(str, float)   # device_id, amps
    set_output = Signal(str, bool)     # device_id, Ausgang ein/aus
    set_ovp = Signal(str, float)       # device_id, volts
    set_ocp = Signal(str, float)       # device_id, amps
    recall_memory = Signal(str, int)   # device_id, index
    set_manual = Signal(str, bool)     # device_id, Handbedienung an/aus
    panel_color_requested = Signal(str, object)  # device_id, color_key (str | None)
    rename_requested = Signal(str, str, str)  # kind, device_id, new_label

    def __init__(self, device_id: str, label: str) -> None:
        super().__init__()
        self._device_id = device_id
        self._color_key: str | None = None
        # Geraetename als natives QGroupBox-Title (wie DashboardWidget/
        # _DevicePanel), statt als eigenes QLabel im Panel-Inneren.
        self.setTitle(label)

        outer = QVBoxLayout(self)
        self._subtitle = QLabel()
        # background: transparent -- sonst zeigt dieses direkt im GroupBox-
        # Layout haengende QLabel opak den allgemeinen Seitenhintergrund statt
        # der GroupBox-Flaeche (siehe theme.no_own_background).
        self._subtitle.setStyleSheet(f"color: {current_palette().text_muted}; background: transparent;")
        self._color_button = PanelColorButton()
        self._color_button.color_selected.connect(self._on_color_selected)
        # Umbenennen-Button sitzt seit BUGS.md #10c hier statt im Dashboard-
        # Panel (dort entfernt) -- Control-Tab ist der einzige Ort mit
        # Geraete-Bedienelementen, daher passt eine Umbenennen-Aktion
        # thematisch besser hierher als ins reine Anzeige-Dashboard.
        self._rename_button = IconButton("mdi.pencil-outline", "")
        self._rename_button.clicked.connect(self._on_rename_clicked)
        # PI-81 a: gelber Chip, wenn das Netzteil beim Verbinden mit Ausgang EIN (Strombegrenzung > 0) vorgefunden
        # wurde -- bis es ueber LabControl geschaltet wird oder Ausgang AUS meldet (DeviceWorker.psu_found_on)
        self._found_on_chip = QLabel()
        self._found_on_chip.setObjectName("psuFoundOnChip")
        self._found_on_chip.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self._found_on_chip.hide()
        self._found_on: dict | None = None
        subtitle_row = QHBoxLayout()
        subtitle_row.addWidget(self._subtitle, 1)
        subtitle_row.addWidget(self._found_on_chip)
        subtitle_row.addWidget(self._color_button)
        subtitle_row.addWidget(self._rename_button)
        outer.addLayout(subtitle_row)
        ThemeManager.instance().changed.connect(self._on_theme_changed)
        self._style_found_on_chip(current_palette())

        self._form = QFormLayout()
        outer.addLayout(self._form)

        self._voltage_spin = SteppedDoubleSpinBox()
        self._voltage_spin.setDecimals(1)
        self._voltage_spin.setRange(1, 60)  # Geraet nimmt Werte unter 1V nicht an
        self._voltage_spin.setSuffix(" V")
        self._voltage_spin.setMaximumWidth(120)
        self._voltage_button = IconButton("mdi.check", "")
        self._voltage_button.clicked.connect(
            lambda: self.set_voltage.emit(self._device_id, self._voltage_spin.value())
        )
        self._voltage_row = _row(self._voltage_spin, self._voltage_button)
        self._form.addRow(" ", self._voltage_row)
        _detint_label(self._form, self._voltage_row)

        self._current_spin = SteppedDoubleSpinBox()
        self._current_spin.setDecimals(1)
        self._current_spin.setRange(0, 10)
        self._current_spin.setSuffix(" A")
        self._current_spin.setMaximumWidth(120)
        self._current_button = IconButton("mdi.check", "")
        self._current_button.clicked.connect(
            lambda: self.set_current.emit(self._device_id, self._current_spin.value())
        )
        self._current_row = _row(self._current_spin, self._current_button)
        self._form.addRow(" ", self._current_row)
        _detint_label(self._form, self._current_row)

        self._ovp_spin = SteppedDoubleSpinBox()
        self._ovp_spin.setDecimals(1)
        self._ovp_spin.setRange(1, 65)  # Geraet nimmt Werte unter 1V nicht an
        self._ovp_spin.setSuffix(" V")
        self._ovp_spin.setMaximumWidth(120)
        self._ovp_button = IconButton("mdi.check", "")
        self._ovp_button.clicked.connect(lambda: self.set_ovp.emit(self._device_id, self._ovp_spin.value()))
        self._ovp_row = _row(self._ovp_spin, self._ovp_button)
        self._form.addRow(" ", self._ovp_row)
        _detint_label(self._form, self._ovp_row)

        self._ocp_spin = SteppedDoubleSpinBox()
        self._ocp_spin.setDecimals(1)
        self._ocp_spin.setRange(0, 11)
        self._ocp_spin.setSuffix(" A")
        self._ocp_spin.setMaximumWidth(120)
        self._ocp_button = IconButton("mdi.check", "")
        self._ocp_button.clicked.connect(lambda: self.set_ocp.emit(self._device_id, self._ocp_spin.value()))
        self._ocp_row = _row(self._ocp_spin, self._ocp_button)
        self._form.addRow(" ", self._ocp_row)
        _detint_label(self._form, self._ocp_row)

        # Das Geraet ignoriert Spannungs-/Stromwerte oberhalb der aktuell
        # eingestellten OVP/OCP-Schwelle kommentarlos (siehe hcs34xx/driver.py)
        # -- dieser Hinweis vergleicht die Eingabefelder live, statt den
        # Nutzer erst beim Klick auf "Setzen" scheitern zu lassen.
        self._limit_warning = QLabel("")
        # Partnerkachel (ControlTab.set_remote): OVP/OCP des Partners sind hier unbekannt, die Felder
        # stehen auf ihrem Startwert (1 V / 0 A) -- dann keine Warnung, der Besitzer prueft selbst (1.0.1)
        self._limits_known = True
        self._limit_warning.setWordWrap(True)
        self._limit_warning.setStyleSheet(f"color: {current_palette().warning}; background: transparent;")
        outer.addWidget(self._limit_warning)

        self._voltage_spin.valueChanged.connect(self._update_limit_warning)
        self._current_spin.valueChanged.connect(self._update_limit_warning)
        self._ovp_spin.valueChanged.connect(self._update_limit_warning)
        self._ocp_spin.valueChanged.connect(self._update_limit_warning)
        self._update_limit_warning()

        # Umschalter Handbedienung / Kontrolle durch LabControl (siehe DeviceWorker.set_psu_manual).
        self._manual_button = IconButton("mdi.hand-right", "", text=" ")   # Symbol davor (Review KN-12 a)
        self._manual_button.setCheckable(True)
        self._manual_button.toggled.connect(self._on_manual_toggled)

        # Ausgang-Schalter ganz unten im Panel (siehe LoadControlGroup) -- der
        # Stretch drueckt sie an den unteren Rand, auch bei angeglichener
        # Panel-Hoehe (ControlTab._relayout_grid).
        outer.addStretch(1)
        outer.addWidget(self._manual_button)
        self._output_form = QFormLayout()
        self._output_layout = QHBoxLayout()
        self._output_on_button = QPushButton()
        self._output_off_button = QPushButton()
        self._output_on_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._output_off_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._output_on_button.clicked.connect(self._on_output_on)
        self._output_off_button.clicked.connect(self._on_output_off)
        self._output_layout.addWidget(self._output_on_button)
        self._output_layout.addWidget(self._output_off_button)
        self._output_form.addRow(" ", self._output_layout)
        _detint_label(self._output_form, self._output_layout)
        outer.addLayout(self._output_form)

        # Startzustand AUS; der Worker meldet den wirklichen Zustand (GOUT) beim Verbinden und
        # danach laufend (psu_output_state).
        self._output_on: bool | None = False
        self._manual = False
        self._update_output_buttons()

        Translator.instance().language_changed.connect(self._retranslate)
        self._retranslate()

    def _retranslate(self) -> None:
        self._subtitle.setText(tr("Labornetzteil (HCS-34xx)"))
        self._color_button.setToolTip(tr("Panel-Farbe wählen…"))
        self._rename_button.setToolTip(tr("Gerät umbenennen"))
        self._form.labelForField(self._voltage_row).setText(tr("Spannung:"))
        self._form.labelForField(self._current_row).setText(tr("Strom:"))
        self._output_form.labelForField(self._output_layout).setText(tr("Ausgang:"))
        self._form.labelForField(self._ovp_row).setText(tr("OVP:"))
        self._form.labelForField(self._ocp_row).setText(tr("OCP:"))
        for button in (self._voltage_button, self._current_button, self._ovp_button, self._ocp_button):
            button.setToolTip(tr("Setzen"))
        self._output_on_button.setText(tr("EIN"))
        self._output_off_button.setText(tr("AUS"))
        self._manual_button.setText(tr("Handbedienung"))
        self._manual_button.setToolTip(
            tr("Gibt das Netzteil zur Bedienung am Gerät frei: LabControl spricht es dann nicht mehr an.")
        )
        self._update_limit_warning()
        self._render_found_on()

    def set_found_on(self, info: dict | None) -> None:
        """PI-81 a: beim Verbinden mit Ausgang EIN vorgefunden ({"voltage", "current"}: Sollwerte, None = nicht
        lesbar) bzw. None -- nur Anzeige, geschaltet wird nichts."""
        self._found_on = dict(info) if isinstance(info, dict) else None
        self._render_found_on()

    def found_on_visible(self) -> bool:
        return not self._found_on_chip.isHidden()

    def _render_found_on(self) -> None:
        info = self._found_on
        self._found_on_chip.setVisible(info is not None)
        if info is None:
            return
        self._found_on_chip.setText(tr("beim Verbinden EIN"))
        volts, amps = info.get("voltage"), info.get("current")
        setpoints = (tr("{voltage} V / {current} A", voltage=f"{float(volts):g}", current=f"{float(amps):g}")
                     if volts is not None and amps is not None else tr("unbekannt"))
        self._found_on_chip.setToolTip(tr(
            "Ausgang war beim Verbinden EIN (Sollwerte {setpoints}). LabControl hat nichts geschaltet. "
            "Der Hinweis verschwindet, sobald das Netzteil über LabControl geschaltet wird oder Ausgang AUS meldet.",
            setpoints=setpoints))

    def _style_found_on_chip(self, palette: Palette) -> None:
        self._found_on_chip.setStyleSheet(
            f"color: {palette.warning}; font-weight: bold; border: 1px solid {palette.warning};"
            f" border-radius: 8px; padding: 0px 6px; background: transparent;")

    def _on_manual_toggled(self, checked: bool) -> None:
        self.set_manual.emit(self._device_id, checked)

    def set_manual_state(self, manual: bool) -> None:
        """Vom Worker gemeldeter Modus (psu_manual_state): sperrt in der Handbedienung alle Felder,
        die LabControl sonst an das Geraet schicken wuerde."""
        self._manual = manual
        self._manual_button.blockSignals(True)
        self._manual_button.setChecked(manual)
        self._manual_button.blockSignals(False)
        for widget in (
            self._voltage_spin, self._voltage_button, self._current_spin, self._current_button,
            self._ovp_spin, self._ovp_button, self._ocp_spin, self._ocp_button,
            self._output_on_button, self._output_off_button,
        ):
            widget.setEnabled(not manual)

    def set_setpoints(self, volts: float, amps: float) -> None:
        """Uebernimmt die Sollwerte des Geraets (beim Verbinden, nach der Handbedienung und seit 0.56.0 nach
        jeder Aenderung, auch vom Verbund-Partner, PI-43 b). Nur die Felder, es wird nichts gesendet; nur bei
        Aenderung am Geraet und nie in ein Feld, in dem gerade jemand tippt (der Partner meldet jede Sekunde)."""
        last = getattr(self, "_device_setpoints", None)
        self._device_setpoints = (round(float(volts), 6), round(float(amps), 6))
        for n, (spin, value) in enumerate(((self._voltage_spin, volts), (self._current_spin, amps))):
            if last is not None and abs(last[n] - float(value)) < 1e-6:
                continue
            if spin.hasFocus():
                continue
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)
        self._update_limit_warning()

    def set_ratings(self, max_voltage: float, max_current: float) -> None:
        """Setzt die Feldbereiche auf die Nennwerte DIESES Geraets (GMAX).

        Vorher galten fest 60 V / 10 A (OCP 11 A) -- zu weit fuer ein 16-V-Geraet
        und zu eng fuer eines mit 30 A. Die Mindestspannung von 1 V bleibt: das
        Geraet nimmt Werte darunter kommentarlos nicht an.
        """
        if max_voltage < 1.0 or max_current <= 0.0:
            return
        for spin, low, high in (
            (self._voltage_spin, 1.0, max_voltage),
            (self._current_spin, 0.0, max_current),
            (self._ovp_spin, 1.0, max_voltage),
            (self._ocp_spin, 0.0, max_current),
        ):
            spin.blockSignals(True)
            spin.setRange(low, high)
            spin.blockSignals(False)
        self._update_limit_warning()

    def set_limits(self, ovp: float, ocp: float) -> None:
        """Uebernimmt die vom Geraet bekannte OVP/OCP-Schwelle in die Felder.

        Nur beim (Wieder-)Verbinden und nach einem eigenen "Setzen"-Klick
        aufgerufen (siehe device_worker._emit_psu_limits) -- nicht bei jedem
        Poll-Zyklus, damit eine laufende Eingabe hier nicht ueberschrieben wird.
        """
        self._ovp_spin.blockSignals(True)
        self._ovp_spin.setValue(ovp)
        self._ovp_spin.blockSignals(False)
        self._ocp_spin.blockSignals(True)
        self._ocp_spin.setValue(ocp)
        self._ocp_spin.blockSignals(False)
        self._update_limit_warning()

    def set_limits_unknown(self) -> None:
        """Partnerkachel: OVP/OCP liegen beim Besitzer, die Warnung entfaellt (ControlTab.set_remote)."""
        self._limits_known = False
        self._update_limit_warning()

    def _update_limit_warning(self) -> None:
        messages = []
        if not self._limits_known:
            self._limit_warning.setText("")
            self._limit_warning.setVisible(False)
            return
        if self._voltage_spin.value() > self._ovp_spin.value():
            messages.append(
                tr(
                    "Spannung ({voltage:g}V) liegt über der OVP-Schwelle "
                    "({threshold:g}V) -- wird vom Gerät kommentarlos abgelehnt.",
                    voltage=self._voltage_spin.value(), threshold=self._ovp_spin.value(),
                )
            )
        if self._current_spin.value() > self._ocp_spin.value():
            messages.append(
                tr(
                    "Strom ({current:g}A) liegt über der OCP-Schwelle "
                    "({threshold:g}A) -- wird vom Gerät kommentarlos abgelehnt.",
                    current=self._current_spin.value(), threshold=self._ocp_spin.value(),
                )
            )
        self._limit_warning.setText(" ".join(messages))
        # Leer ausgeblendet: belegte sonst eine Leerzeile ueber "Handbedienung" (Touch-Durchsicht 10.11.2026)
        self._limit_warning.setVisible(bool(messages))

    def _on_theme_changed(self, palette: Palette) -> None:
        self._subtitle.setStyleSheet(f"color: {palette.text_muted}; background: transparent;")
        self._limit_warning.setStyleSheet(f"color: {palette.warning}; background: transparent;")
        self._style_found_on_chip(palette)
        for row in (self._voltage_row, self._current_row, self._ovp_row, self._ocp_row):
            row.setStyleSheet(_row_stylesheet(palette))
        self._update_output_buttons()
        apply_panel_tint(self, self._color_key)

    def set_label(self, label: str) -> None:
        self.setTitle(label)

    def _on_color_selected(self, color_key) -> None:
        self.panel_color_requested.emit(self._device_id, color_key)

    def set_panel_color(self, color_key: str | None) -> None:
        self._color_key = color_key
        apply_panel_tint(self, color_key)
        self._color_button.set_current_color(color_key)

    def set_colors_enabled(self, enabled: bool) -> None:
        """Blendet den Panel-Farbe-Button aus, solange individuelle
        Panel-Farben global deaktiviert sind (Einstellungen-Tab) -- eine
        Auswahlmoeglichkeit fuer eine Funktion anzuzeigen, die gerade gar
        nicht wirkt, waere irrefuehrend."""
        self._color_button.setVisible(enabled)

    def _on_rename_clicked(self) -> None:
        new_label, ok = QInputDialog.getText(
            self, tr("Gerät umbenennen"), tr("Name:"), text=self.title()
        )
        if ok and new_label.strip():
            self.rename_requested.emit("psu", self._device_id, new_label.strip())

    def capture_state(self) -> dict:
        """Aktueller Zustand fuer die globale Preset-Leiste (siehe PresetBar)."""
        return {
            "voltage": self._voltage_spin.value(),
            "current": self._current_spin.value(),
            "output_on": bool(self._output_on),
        }

    def apply_state(self, state: dict) -> None:
        """Uebernimmt ein Preset (siehe PresetBar) -- fuellt die Felder UND
        schaltet den Ausgang sofort auf den gespeicherten Zustand (ueber
        _on_output_on/_on_output_off, damit dieselbe Sicherheitslogik greift
        wie bei einem manuellen EIN/AUS-Klick, siehe _update_output_buttons)."""
        try:
            self._voltage_spin.setValue(float(state.get("voltage", self._voltage_spin.value())))
            self._current_spin.setValue(float(state.get("current", self._current_spin.value())))
        except (TypeError, ValueError):
            pass
        if state.get("output_on"):
            self._on_output_on()
        else:
            self._on_output_off()

    def _on_output_on(self) -> None:
        # Erst die Sollwerte, dann den Ausgang: so liegt beim Einschalten sofort der gewollte
        # Wert an und nie ein alter Sollwert aus einer frueheren Sitzung.
        self.set_voltage.emit(self._device_id, self._voltage_spin.value())
        self.set_current.emit(self._device_id, self._current_spin.value())
        self.set_output.emit(self._device_id, True)
        self._output_on = True
        self._update_output_buttons()

    def _on_output_off(self) -> None:
        self.set_output.emit(self._device_id, False)
        self._output_on = False
        self._update_output_buttons()

    def set_output_state(self, on: bool) -> None:
        """Wird vom Worker aufgerufen, wenn ER den Ausgang setzt (Alle-Aus,
        Safety-Trip, Verbindungsaufbau) statt eines direkten Klicks hier im
        Panel -- siehe device_worker.psu_output_state. Ohne das bliebe der
        Schalter faelschlich auf "EIN" stehen, obwohl der Ausgang laengst
        abgeschaltet wurde."""
        self._output_on = on
        self._update_output_buttons()

    def _update_output_buttons(self) -> None:
        _style_toggle_buttons(self._output_on_button, self._output_off_button, self._output_on, current_palette())
        # Frueher waren "Spannung setzen"/"Strom setzen" bei "Aus" gesperrt (BUGS.md #1b): "Aus" war
        # nur ein Strom von 0 A, und ein neuer Sollwert hob es unbemerkt auf. Seit dem echten
        # Ausgang-AUS (SOUT, 0.25.0) ist das Vorgeben der Sollwerte bei ausgeschaltetem Ausgang
        # ungefaehrlich -- und sinnvoll: erst einstellen, dann einschalten.


class _FgChannelBox(QGroupBox):
    """Ein Kanal (1/2) der FgControlGroup: Wellenform, Frequenz, Amplitude,
    Offset, Tastverhaeltnis und der EIN/AUS-Schalter dieses Ausgangs."""

    def __init__(self, channel: int) -> None:
        super().__init__()
        self.channel = channel
        # Treibermodul des Generators (fg_profiles): Formen, Grenzen, Tastgrad-Regel (1.0.2); bis zur ersten
        # Meldung der JDS2915
        self.module = jds_driver
        self.setTitle(tr("Kanal {n}", n=channel))
        outer = QVBoxLayout(self)
        self.form = QFormLayout()
        outer.addLayout(self.form)

        self.wave_combo = QComboBox()
        for code, name in self.module.WAVEFORMS.items():
            self.wave_combo.addItem(tr(name), code)
        self.wave_button = IconButton("mdi.check", "")
        self.wave_row = _row(self.wave_combo, self.wave_button)

        def spin(decimals: int, low: float, high: float, suffix: str, step: float, big: float) -> SteppedDoubleSpinBox:
            box = SteppedDoubleSpinBox(small_step=step, large_step=big)
            box.setDecimals(decimals)
            box.setRange(low, high)
            box.setSuffix(f" {suffix}")
            box.setMaximumWidth(150)
            return box

        self.freq_spin = spin(2, jds_driver.MIN_FREQUENCY_HZ, jds_driver.MAX_FREQUENCY_HZ, "Hz", 1.0, 1000.0)
        self.ampl_spin = spin(3, 0.0, jds_driver.MAX_AMPLITUDE_V, "V", 0.1, 1.0)
        self.offs_spin = spin(2, -jds_driver.MAX_OFFSET_V, jds_driver.MAX_OFFSET_V, "V", 0.1, 1.0)
        self.duty_spin = spin(1, 0.0, 100.0, "%", 1.0, 10.0)
        self.freq_button = IconButton("mdi.check", "")
        self.ampl_button = IconButton("mdi.check", "")
        self.offs_button = IconButton("mdi.check", "")
        self.duty_button = IconButton("mdi.check", "")
        self.freq_row = _row(self.freq_spin, self.freq_button)
        self.ampl_row = _row(self.ampl_spin, self.ampl_button)
        self.offs_row = _row(self.offs_spin, self.offs_button)
        self.duty_row = _row(self.duty_spin, self.duty_button)
        self.rows = (self.wave_row, self.freq_row, self.ampl_row, self.offs_row, self.duty_row)
        for row in self.rows:
            self.form.addRow(" ", row)
            _detint_label(self.form, row)

        outer.addStretch(1)
        self.output_form = QFormLayout()
        self.output_layout = QHBoxLayout()
        self.on_button = QPushButton()
        self.off_button = QPushButton()
        self.on_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.off_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.output_layout.addWidget(self.on_button)
        self.output_layout.addWidget(self.off_button)
        self.output_form.addRow(" ", self.output_layout)
        _detint_label(self.output_form, self.output_layout)
        outer.addLayout(self.output_form)

        # None = noch keine Rueckmeldung des Geraets (siehe set_output_state).
        self.output_on: bool | None = None
        # Zuletzt zurueckgelesene Werte -- set_values() schreibt nur ein Feld,
        # dessen Geraetewert sich GEAENDERT hat (siehe FgControlGroup.set_state).
        self.last: dict | None = None
        # Vom Geraet gemeldete Form (None = noch unbekannt): bestimmt, welche Felder gelten (_apply_waveform_rows)
        self.device_waveform: int | None = None
        self.retranslate()

    def set_single(self, single: bool) -> None:
        """Einziger Kanal des Generators (1.0.4): ohne Rahmen und Titel "Kanal 1", die Kachel ist der Rahmen."""
        self.single = single
        self.layout().setContentsMargins(*((0, 0, 0, 0) if single else (11, 11, 11, 11)))
        for spin in (self.freq_spin, self.ampl_spin, self.offs_spin, self.duty_spin):
            spin.setMaximumWidth(140 if single else 150)   # einspaltig: Kachel passt in eine Rasterspalte
        self.setStyleSheet("QGroupBox { border: none; margin-top: 0px; padding-top: 0px; "
                           "background-color: transparent; }" if single else "")
        self.retranslate()

    def retranslate(self) -> None:
        self.setTitle("" if getattr(self, "single", False) else tr("Kanal {n}", n=self.channel))
        labels = (tr("Form:"), tr("Frequenz:"), tr("Amplitude:"), tr("Offset:"), tr("Tastverhältnis:"))
        for row, text in zip(self.rows, labels):
            self.form.labelForField(row).setText(text)
        self.ampl_spin.setToolTip(tr("Spitze-Spitze an der eingestellten Last") if self.module.HAS_LOAD
                                  else tr("Spitze-Spitze, Leerlauf"))
        self._apply_waveform_rows()
        for button in (self.wave_button, self.freq_button, self.ampl_button, self.offs_button, self.duty_button):
            button.setToolTip(tr("Setzen"))
        self.output_form.labelForField(self.output_layout).setText(tr("Ausgang:"))
        self.on_button.setText(tr("EIN"))
        self.off_button.setText(tr("AUS"))
        current = self.wave_combo.currentData()
        self.wave_combo.blockSignals(True)
        for index in range(self.wave_combo.count()):
            code = self.wave_combo.itemData(index)
            self.wave_combo.setItemText(index, tr(self.module.waveform_name(code)))
        self.wave_combo.setCurrentIndex(max(self.wave_combo.findData(current), 0))
        self.wave_combo.blockSignals(False)

    def apply_module(self, module) -> None:
        """Anderer Generator (1.0.2): Formen und Grenzen aus seinem Treibermodul."""
        self.module = module
        self.wave_combo.blockSignals(True)
        self.wave_combo.clear()
        for code, name in module.WAVEFORMS.items():
            self.wave_combo.addItem(tr(name), code)
        self.wave_combo.blockSignals(False)
        self.freq_spin.setRange(max(module.MIN_FREQUENCY_HZ, 0.01), module.MAX_FREQUENCY_HZ)
        self.ampl_spin.setRange(0.0, module.MAX_AMPLITUDE_V)
        self.offs_spin.setRange(-module.MAX_OFFSET_V, module.MAX_OFFSET_V)
        self.last = None   # naechste Meldung fuellt alle Felder
        self.device_waveform = None
        self.retranslate()

    def set_values(self, values: dict) -> None:
        """Uebernimmt zurueckgelesene Werte in die Felder -- aber nur die, die
        sich gegenueber dem letzten Auslesen geaendert haben (beim ersten Mal
        alle). So folgen die Felder einem Eingriff am Geraet, ohne dass der
        periodische Abgleich eine gerade laufende Eingabe ueberschreibt."""
        previous = self.last or {}
        widgets = {
            "frequency": self.freq_spin, "amplitude": self.ampl_spin,
            "offset": self.offs_spin, "duty": self.duty_spin,
        }
        for key, box in widgets.items():
            if self.last is None or previous.get(key) != values[key]:
                box.blockSignals(True)
                box.setValue(values[key])
                box.blockSignals(False)
        if self.last is None or previous.get("waveform") != values["waveform"]:
            code = values["waveform"]
            if self.wave_combo.findData(code) < 0:
                self.wave_combo.addItem(tr(self.module.waveform_name(code)), code)
            self.wave_combo.blockSignals(True)
            self.wave_combo.setCurrentIndex(self.wave_combo.findData(code))
            self.wave_combo.blockSignals(False)
        self.last = dict(values)
        if self.device_waveform != values["waveform"]:
            self.device_waveform = values["waveform"]
            self._apply_waveform_rows()

    def _apply_waveform_rows(self) -> None:
        """Felder nach der Form des Geraets (1.0.1): in DC nur "Spannung" (= Offset; Amplitude steht auf 0,01 V,
        PI-75 a), Frequenz und Tastverhaeltnis gesperrt; das Tastverhaeltnis ist nur bei Puls bedienbar
        (PI-80 a). Solange die Form unbekannt ist, bleibt alles wie gehabt."""
        dc = self.device_waveform == WAVE_DC
        self.form.setRowVisible(self.ampl_row, not dc)
        self.form.labelForField(self.offs_row).setText(tr("Spannung:") if dc else tr("Offset:"))
        self.offs_spin.setToolTip(tr("Gleichspannung am Ausgang (Leerlauf)") if dc else "")
        self.freq_spin.setEnabled(not dc)
        self.freq_button.setEnabled(not dc)
        # PI-80 a: JDS2915 nur Puls; Generator im UNI-T-Oszilloskop Rechteck und Puls (1.0.2); MHS-5200A nur
        # Rechteck (1.0.3)
        duty_ok = self.device_waveform is None or self.device_waveform in self.module.DUTY_WAVEFORMS
        self.duty_spin.setEnabled(duty_ok)
        self.duty_button.setEnabled(duty_ok)
        self.duty_spin.setToolTip("" if duty_ok else tr("nur bei Puls") if self.module.DUTY_WAVEFORMS == (WAVE_PULSE,)
                                  else tr("nur bei Rechteck") if WAVE_PULSE not in self.module.DUTY_WAVEFORMS
                                  else tr("nur bei Rechteck und Puls"))

    def set_output_state(self, on: bool) -> None:
        self.output_on = on
        self.update_buttons()

    def update_buttons(self) -> None:
        _style_toggle_buttons(self.on_button, self.off_button, self.output_on, current_palette())

    def apply_theme(self, palette: Palette) -> None:
        for row in self.rows:
            row.setStyleSheet(_row_stylesheet(palette))
        self.update_buttons()


class _FgModulationBox(QGroupBox):
    """Modulation (Art, Modulationsform, je Art ihre Parameter) und Lastwiderstand des Generators im
    UNI-T-Oszilloskop (1.0.2, PI-88 b). Sendet Aktionscodes wie Ablauf und MCP (fg_profiles.FG_PARAM_ACTIONS);
    welche Zeilen sichtbar sind, bestimmt die vom Geraet gemeldete Art (MODE_PARAMS)."""

    action = Signal(str, float)   # Aktionscode, Wert (0 bei Aktionen ohne Wert)

    # Zahlen-Parameter: Feld -> (Aktionscode, Nachkommastellen, kleiner/grosser Schritt)
    NUMERIC = {
        "mod_freq": ("FG_MOD_FREQ", 2, 1.0, 100.0),
        "am_depth": ("FG_AM_DEPTH", 1, 1.0, 10.0),
        "fm_dev": ("FG_FM_DEV", 2, 1.0, 100.0),
        "fsk_rate": ("FG_FSK_RATE", 2, 1.0, 100.0),
        "fsk_freq": ("FG_FSK_FREQ", 2, 1.0, 1000.0),
        "sweep_start": ("FG_SWEEP_START", 2, 1.0, 1000.0),
        "sweep_stop": ("FG_SWEEP_STOP", 2, 1.0, 1000.0),
        "sweep_time": ("FG_SWEEP_TIME", 3, 0.01, 1.0),
    }
    # Kurz "Mod.-Form/-Frequenz" (1.0.4): die laengste Beschriftung bestimmt die Breite der einspaltigen Kachel
    LABELS = {"mode": "Modulation:", "mod_wave": "Mod.-Form:", "mod_freq": "Mod.-Frequenz:",
              "am_depth": "AM-Tiefe:", "fm_dev": "FM-Hub:", "fsk_rate": "Umtastrate:", "fsk_freq": "Sprungfrequenz:",
              "sweep_type": "Wobbelart:", "sweep_start": "Startfrequenz:", "sweep_stop": "Stoppfrequenz:",
              "sweep_time": "Wobbelzeit:", "load": "Last:"}

    def __init__(self) -> None:
        super().__init__()
        from unit_mso_awg import driver as awg
        self._awg = awg
        # Im Kanalkasten eingebettet (Generator mit einem Kanal, 1.0.4): ohne eigenen Rahmen und Titel
        self.embedded = False
        self.form = QFormLayout(self)
        self.rows: dict[str, QWidget] = {}
        self.widgets: dict[str, QWidget] = {}
        self.last: dict = {}
        self.device_mode: str | None = None

        def combo_row(field: str, items, names: dict, prefix: str) -> None:
            combo = QComboBox()
            for item in items:
                combo.addItem(tr(names[item]), item)
            button = IconButton("mdi.check", "")
            button.clicked.connect(lambda _=False, c=combo: self.action.emit(f"{prefix}{c.currentData()}", 0.0))
            self.widgets[field] = combo
            self._add_row(field, _row(combo, button), button)

        combo_row("mode", awg.MODES, awg.MODE_NAMES, "FG_MODE_")
        combo_row("mod_wave", awg.MOD_WAVES, awg.MOD_WAVE_NAMES, "FG_MOD_WAVE_")
        for field in ("mod_freq", "am_depth", "fm_dev", "fsk_rate", "fsk_freq"):
            self._numeric_row(field)
        combo_row("sweep_type", awg.SWEEP_TYPES, awg.SWEEP_TYPE_NAMES, "FG_SWEEP_")
        for field in ("sweep_start", "sweep_stop", "sweep_time"):
            self._numeric_row(field)
        load = self._spin(0, awg.MIN_LOAD_OHM, awg.MAX_LOAD_OHM, "Ω", 1.0, 50.0)
        load.setMaximumWidth(100)   # "1000000 Ω" passt; mit zwei Knoepfen sonst breiteste Zeile (1.0.4)
        load_button = IconButton("mdi.check", "")
        load_button.clicked.connect(lambda: self.action.emit("FG_LOAD", load.value()))
        self._high_z_button = IconButton("mdi.infinity", "")
        self._high_z_button.clicked.connect(lambda: self.action.emit("FG_LOAD", awg.HIGH_Z_OHM))
        self.widgets["load"] = load
        self._add_row("load", _row(load, load_button, self._high_z_button), load_button)
        self._apply_mode_rows()

    @staticmethod
    def _spin(decimals: int, low: float, high: float, suffix: str, step: float, big: float) -> SteppedDoubleSpinBox:
        box = SteppedDoubleSpinBox(small_step=step, large_step=big)
        box.setDecimals(decimals)
        box.setRange(low, high)
        box.setSuffix(f" {suffix}")
        box.setMaximumWidth(150)
        return box

    def _numeric_row(self, field: str) -> None:
        code, decimals, step, big = self.NUMERIC[field]
        _cmd, unit, low, high, _name = self._awg.NUMERIC_PARAMS[field]
        spin = self._spin(decimals, max(low, 10.0 ** -decimals) if low > 0 else low, high, unit, step, big)
        button = IconButton("mdi.check", "")
        button.clicked.connect(lambda _=False, s=spin, c=code: self.action.emit(c, s.value()))
        self.widgets[field] = spin
        self._add_row(field, _row(spin, button), button)

    def _add_row(self, field: str, row: QWidget, button: QAbstractButton) -> None:
        button.setToolTip(tr("Setzen"))
        self.rows[field] = row
        self.form.addRow(" ", row)
        _detint_label(self.form, row)

    def set_embedded(self, embedded: bool) -> None:
        """Eingebettet unter den Feldern des Kanals statt als eigener Kasten daneben (1.0.4)."""
        self.embedded = embedded
        self.form.setContentsMargins(*((0, 0, 0, 0) if embedded else (11, 11, 11, 11)))
        for field, widget in self.widgets.items():
            if field in self.NUMERIC:
                widget.setMaximumWidth(140 if embedded else 150)
        self.setStyleSheet("QGroupBox { border: none; margin-top: 0px; padding-top: 0px; "
                           "background-color: transparent; }" if embedded else "")
        self.retranslate()

    def labels(self) -> list[QWidget]:
        return [self.form.labelForField(row) for row in self.rows.values()]

    def retranslate(self) -> None:
        self.setTitle("" if self.embedded else tr("Modulation und Last"))
        for field, row in self.rows.items():
            self.form.labelForField(row).setText(tr(self.LABELS[field]))
        names = {"mode": self._awg.MODE_NAMES, "mod_wave": self._awg.MOD_WAVE_NAMES,
                 "sweep_type": self._awg.SWEEP_TYPE_NAMES}
        for field, table in names.items():
            combo = self.widgets[field]
            for index in range(combo.count()):
                combo.setItemText(index, tr(table.get(combo.itemData(index), combo.itemData(index))))
        self.widgets["load"].setToolTip(tr("Last, an der Amplitude und Offset gelten; 1 000 000 Ω = hochohmig"))
        self._high_z_button.setToolTip(tr("Hochohmig"))

    def set_values(self, state: dict) -> None:
        """Wie _FgChannelBox.set_values: nur Felder, deren Geraetewert sich geaendert hat."""
        for field, widget in self.widgets.items():
            if field not in state or self.last.get(field) == state[field]:
                continue
            value = state[field]
            widget.blockSignals(True)
            if isinstance(widget, QComboBox):
                index = widget.findData(value)
                if index < 0:
                    names = {**self._awg.MOD_WAVE_NAMES, **self._awg.MODE_NAMES}
                    widget.addItem(tr(names.get(value, str(value))), value)
                    index = widget.findData(value)
                widget.setCurrentIndex(index)
            else:
                widget.setValue(float(value))
            widget.blockSignals(False)
            self.last[field] = value
        if state.get("mode") != self.device_mode:
            self.device_mode = state.get("mode")
            self._apply_mode_rows()

    def _apply_mode_rows(self) -> None:
        """Sichtbar: Art, Last und die Parameter der vom Geraet gemeldeten Art."""
        shown = set(self._awg.MODE_PARAMS.get(self.device_mode or "BASE", ()))
        for field, row in self.rows.items():
            self.form.setRowVisible(row, field in ("mode", "load") or field in shown)

    def apply_theme(self, palette: Palette) -> None:
        for row in self.rows.values():
            row.setStyleSheet(_row_stylesheet(palette))


class FgControlGroup(QGroupBox):
    """Steuersektion eines Funktionsgenerators (jds66xx): zwei gleichartige
    Kanalkaesten nebeneinander plus die Phase (Kanal 2 relativ zu Kanal 1).
    Seit 1.0.2 auch der Generator im UNI-T-Oszilloskop (unit_mso_awg): ein Kanal, keine Phase, dazu
    Modulation und Lastwiderstand (_FgModulationBox) -- die Kachel richtet sich nach dem gemeldeten Profil.

    Anders als Last/Netzteil kennt der Generator eine echte Rueckfrage aller
    Einstellungen, auch des Ausgangszustands -- die Schalter zeigen deshalb
    immer den vom Geraet gemeldeten Stand (set_state), nie einen geratenen."""

    set_output = Signal(str, int, bool)       # device_id, channel, on
    set_waveform = Signal(str, int, int)      # device_id, channel, Wellenformcode
    set_frequency = Signal(str, int, float)   # device_id, channel, Hz
    set_amplitude = Signal(str, int, float)   # device_id, channel, V
    set_offset = Signal(str, int, float)      # device_id, channel, V
    set_duty = Signal(str, int, float)        # device_id, channel, %
    set_phase = Signal(str, float)            # device_id, Grad
    # Modulation und Last (1.0.2): device_id, Aktionscode (fg_profiles.FG_PARAM_ACTIONS), Wert, Kanal
    fg_action = Signal(str, str, float, int)
    panel_color_requested = Signal(str, object)  # device_id, color_key (str | None)
    rename_requested = Signal(str, str, str)  # kind, device_id, new_label
    # Kachelgroesse im Raster geaendert (tile_size_key, 1.0.4): Steuerung legt neu an
    tile_size_changed = Signal(str)   # device_id

    def __init__(self, device_id: str, label: str) -> None:
        super().__init__()
        self._device_id = device_id
        self._color_key: str | None = None
        self._single = False   # ein Kanal: Modulation/Last unter dem Kanal, Kachel eine Spalte breit (1.0.4)
        self._module = jds_driver   # Treibermodul laut letzter Meldung (fg_profiles), bis dahin JDS2915
        self.setTitle(label)

        outer = QVBoxLayout(self)
        self._subtitle = QLabel()
        self._subtitle.setStyleSheet(f"color: {current_palette().text_muted}; background: transparent;")
        self._color_button = PanelColorButton()
        self._color_button.color_selected.connect(self._on_color_selected)
        self._rename_button = IconButton("mdi.pencil-outline", "")
        self._rename_button.clicked.connect(self._on_rename_clicked)
        subtitle_row = QHBoxLayout()
        subtitle_row.addWidget(self._subtitle, 1)
        subtitle_row.addWidget(self._color_button)
        subtitle_row.addWidget(self._rename_button)
        outer.addLayout(subtitle_row)
        ThemeManager.instance().changed.connect(self._on_theme_changed)

        channels_row = QHBoxLayout()
        # Touch-Profil: Kanaele untereinander (_on_theme_changed) -- nebeneinander brauchten sie mit der
        # einheitlichen 14-px-Schrift 974 px und passten nicht mehr auf das 1024-px-Display (UX-6)
        self._channels_row = channels_row
        self._boxes = {n: _FgChannelBox(n) for n in (1, 2)}
        for n, box in self._boxes.items():
            channels_row.addWidget(box)
            box.wave_button.clicked.connect(lambda _=False, n=n: self._emit_waveform(n))
            box.freq_button.clicked.connect(
                lambda _=False, n=n: self.set_frequency.emit(self._device_id, n, self._boxes[n].freq_spin.value()))
            box.ampl_button.clicked.connect(
                lambda _=False, n=n: self.set_amplitude.emit(self._device_id, n, self._boxes[n].ampl_spin.value()))
            box.offs_button.clicked.connect(
                lambda _=False, n=n: self.set_offset.emit(self._device_id, n, self._boxes[n].offs_spin.value()))
            box.duty_button.clicked.connect(
                lambda _=False, n=n: self.set_duty.emit(self._device_id, n, self._boxes[n].duty_spin.value()))
            box.on_button.clicked.connect(lambda _=False, n=n: self.set_output.emit(self._device_id, n, True))
            box.off_button.clicked.connect(lambda _=False, n=n: self.set_output.emit(self._device_id, n, False))
        outer.addLayout(channels_row, 1)

        self._phase_form = QFormLayout()
        self._phase_spin = SteppedDoubleSpinBox(small_step=1.0, large_step=10.0)
        self._phase_spin.setDecimals(1)
        self._phase_spin.setRange(0.0, 360.0)
        self._phase_spin.setSuffix(" °")
        self._phase_spin.setMaximumWidth(150)
        self._phase_button = IconButton("mdi.check", "")
        self._phase_button.clicked.connect(lambda: self.set_phase.emit(self._device_id, self._phase_spin.value()))
        self._phase_row = _row(self._phase_spin, self._phase_button)
        self._phase_form.addRow(" ", self._phase_row)
        _detint_label(self._phase_form, self._phase_row)
        outer.addLayout(self._phase_form)
        self._last_phase: float | None = None

        # Modulation und Last (nur Generator im UNI-T-Oszilloskop, 1.0.2): neben dem Kanal, erst sichtbar,
        # wenn das Geraet sich mit diesem Profil meldet
        self._modulation = _FgModulationBox()
        self._modulation.action.connect(lambda code, value: self.fg_action.emit(self._device_id, code, value, 1))
        self._modulation.hide()
        channels_row.addWidget(self._modulation)

        Translator.instance().language_changed.connect(self._retranslate)
        self._retranslate()
        self._on_theme_changed(current_palette())

    def _retranslate(self) -> None:
        if self._module is jds_driver:
            self._subtitle.setText(tr("Funktionsgenerator (JDS66xx)"))
        else:
            # Einspaltig (1.0.4) kurz "Generator", sonst bestimmt der Untertitel die Breite der Kachel
            self._subtitle.setText(tr("Generator ({model})" if self._single else "Funktionsgenerator ({model})",
                                      model=self._module.TITLE))
        self._color_button.setToolTip(tr("Panel-Farbe wählen…"))
        self._rename_button.setToolTip(tr("Gerät umbenennen"))
        self._phase_form.labelForField(self._phase_row).setText(tr("Phase (Kanal 2 zu 1):"))
        self._phase_button.setToolTip(tr("Setzen"))
        for box in self._boxes.values():
            box.retranslate()
        self._modulation.retranslate()
        self._align_single_labels()

    def tile_size_key(self) -> str:
        """Kachelgroesse im Raster (ControlTab._tile_span): ein Kanal eine Spalte (mid_v), sonst 2 x 2 (1.0.4)."""
        return "mid_v" if self._single else "big"

    def _apply_module(self, module) -> None:
        """Anderes Geraeteprofil gemeldet (1.0.2): Kanaele, Phase, Modulation/Last danach ein-/ausblenden."""
        self._module = module
        # Zuerst umhaengen: Qt blendet ein Widget beim Wechsel des Eltern-Widgets aus
        size_changed = self._set_single(len(module.CHANNELS) == 1)
        for n, box in self._boxes.items():
            box.apply_module(module)
            box.setVisible(n in module.CHANNELS)
        self._phase_form.setRowVisible(self._phase_row, module.HAS_PHASE)
        self._modulation.setVisible(module.HAS_MODULATION or module.HAS_LOAD)
        self._last_phase = None
        self._retranslate()
        if size_changed:
            # Erst jetzt melden, wenn Kanal 2 schon ausgeblendet ist: frueher kam die Meldung aus _set_single, die
            # Kachel hatte da noch die Breite von zwei Kanaelen (602 px) und die Rasterzelle (waechst nur) wurde
            # bei einer Spalte so breit, dass in die Steuerung nur noch ein bis zwei Spalten passten (1.0.5)
            self.tile_size_changed.emit(self._device_id)

    def _set_single(self, single: bool) -> bool:
        """Ein Kanal (UNI-T, 1.0.4): Modulation und Last unter die Felder des Kanals (vor "Ausgang"), die Kachel
        braucht dann eine statt zwei Spalten. Vorher standen sie als eigener Kasten daneben, die Kachel war
        2 x 2 Zellen gross und halb leer (Nutzer 24.11.2026)."""
        if single == self._single:
            return False
        self._single = single
        box = self._boxes[1]
        if single:
            self._channels_row.removeWidget(self._modulation)
            box.layout().insertWidget(1, self._modulation)   # nach den Feldern, vor Abstand und "Ausgang"
        else:
            box.layout().removeWidget(self._modulation)
            self._channels_row.addWidget(self._modulation)
        self._modulation.set_embedded(single)
        box.set_single(single)
        return True

    def _align_single_labels(self) -> None:
        """Eingebettet: Beschriftungen von Kanal und Modulation gleich breit, damit die Felder untereinander
        stehen (zwei Formulare haben sonst je ihre eigene Spalte)."""
        box = self._boxes[1]
        labels = [box.form.labelForField(row) for row in box.rows]
        labels.append(box.output_form.labelForField(box.output_layout))
        labels += self._modulation.labels()
        for label in labels:
            label.setMinimumWidth(0)
        if self._single:
            width = max(label.sizeHint().width() for label in labels)
            for label in labels:
                label.setMinimumWidth(width)

    def _emit_waveform(self, channel: int) -> None:
        code = self._boxes[channel].wave_combo.currentData()
        if code is not None:
            self.set_waveform.emit(self._device_id, channel, int(code))

    def refresh_enabled(self) -> None:
        """Nach dem Aufheben einer Sperre (ControlTab.set_lease): Felder wieder nach der Form freigeben."""
        for box in self._boxes.values():
            box._apply_waveform_rows()

    def channel_rows(self, channel: int) -> dict:
        """Fuer Pruefungen: Sichtbarkeit/Bedienbarkeit der Felder eines Kanals."""
        box = self._boxes[channel]
        return {"amplitude_visible": box.form.isRowVisible(box.ampl_row),
                "offset_label": box.form.labelForField(box.offs_row).text(),
                "frequency_enabled": box.freq_spin.isEnabled(), "duty_enabled": box.duty_spin.isEnabled()}

    def set_state(self, state: dict) -> None:
        """Ausgaenge immer, Feldwerte nur bei Aenderung am Geraet (siehe
        _FgChannelBox.set_values)."""
        module = fg_module_of_state(state)
        if module is not self._module:
            self._apply_module(module)
        for n, (on, values) in enumerate(zip(state["outputs"], state["channels"]), start=1):
            box = self._boxes[n]
            box.set_output_state(bool(on))
            box.set_values(values)
        phase = state.get("phase")
        if phase is not None and (self._last_phase is None or self._last_phase != phase):
            self._phase_spin.blockSignals(True)
            self._phase_spin.setValue(phase)
            self._phase_spin.blockSignals(False)
        self._last_phase = phase
        if module.HAS_MODULATION or module.HAS_LOAD:
            self._modulation.set_values(state)

    def modulation_rows(self) -> dict:
        """Fuer Pruefungen: sichtbare Zeilen der Modulation/Last und ob die Kachel sie zeigt."""
        box = self._modulation
        return {"visible": not box.isHidden(), "channel2": not self._boxes[2].isHidden(),
                "phase": self._phase_form.isRowVisible(self._phase_row),
                "rows": [f for f, row in box.rows.items() if box.form.isRowVisible(row)],
                "values": {f: (w.currentData() if isinstance(w, QComboBox) else w.value())
                           for f, w in box.widgets.items()}}

    def _on_theme_changed(self, palette: Palette) -> None:
        self._subtitle.setStyleSheet(f"color: {palette.text_muted}; background: transparent;")
        self._phase_row.setStyleSheet(_row_stylesheet(palette))
        self._modulation.apply_theme(palette)
        for box in self._boxes.values():
            box.apply_theme(palette)
        apply_panel_tint(self, self._color_key)
        # Touch-Profil meldet sich ueber changed: Kanaele untereinander statt nebeneinander
        self._channels_row.setDirection(QBoxLayout.Direction.TopToBottom if ThemeManager.instance().touch
                                        else QBoxLayout.Direction.LeftToRight)

    def set_label(self, label: str) -> None:
        self.setTitle(label)

    def _on_color_selected(self, color_key) -> None:
        self.panel_color_requested.emit(self._device_id, color_key)

    def set_panel_color(self, color_key: str | None) -> None:
        self._color_key = color_key
        apply_panel_tint(self, color_key)
        self._color_button.set_current_color(color_key)

    def set_colors_enabled(self, enabled: bool) -> None:
        self._color_button.setVisible(enabled)

    def _on_rename_clicked(self) -> None:
        new_label, ok = QInputDialog.getText(
            self, tr("Gerät umbenennen"), tr("Name:"), text=self.title()
        )
        if ok and new_label.strip():
            self.rename_requested.emit("fg", self._device_id, new_label.strip())

    def capture_state(self) -> dict:
        """Zustand fuer die globale Preset-Leiste (siehe PresetBar). Ausgaenge
        nur, wenn das Geraet sie schon gemeldet hat."""
        state: dict = {"phase": self._phase_spin.value(), "channels": []}
        if self._module is not jds_driver:   # 1.0.2: Generator im UNI-T-Oszilloskop
            state["profile"] = self._module.PROFILE
            for field, widget in self._modulation.widgets.items():
                state[field] = widget.currentData() if isinstance(widget, QComboBox) else widget.value()
        for n, box in self._boxes.items():
            if n not in self._module.CHANNELS:
                continue
            state["channels"].append({
                "waveform": box.wave_combo.currentData(), "frequency": box.freq_spin.value(),
                "amplitude": box.ampl_spin.value(), "offset": box.offs_spin.value(),
                "duty": box.duty_spin.value(), "output_on": box.output_on,
            })
        return state

    def apply_state(self, state: dict) -> None:
        """Uebernimmt ein Preset: fuellt die Felder UND schreibt alles sofort
        aufs Geraet. Reihenfolge je Kanal: erst Form und Werte, der Ausgang
        zuletzt -- ein Preset soll kein halb eingestelltes Signal anlegen.
        Generator im UNI-T-Oszilloskop (1.0.2): zuerst Last (Amplitude/Offset gelten an ihr), danach die
        Modulationsparameter, die Art zuletzt vor dem Ausgang. Ein Preset des anderen Generatortyps setzt nur
        Kanal 1 bzw. die Werte, die dieser Generator kennt."""
        channels = state.get("channels", [])[:len(self._module.CHANNELS)]
        params = [f for f in ("load",) + tuple(self._modulation.widgets) if f in state and f != "mode"] \
            if self._module.HAS_MODULATION or self._module.HAS_LOAD else []
        for field in dict.fromkeys(params):
            value = state[field]
            code = next((c for c, (f, fixed) in FG_PARAM_ACTIONS.items()
                         if f == field and (fixed is None or fixed == value)), None)
            if code is not None:
                self.fg_action.emit(self._device_id, code, float(value) if FG_PARAM_ACTIONS[code][1] is None
                                    else 0.0, 1)
        for n, saved in enumerate(channels, start=1):
            box = self._boxes[n]
            try:
                index = box.wave_combo.findData(int(saved.get("waveform")))
                if index >= 0:
                    box.wave_combo.setCurrentIndex(index)
                box.freq_spin.setValue(float(saved.get("frequency", box.freq_spin.value())))
                box.ampl_spin.setValue(float(saved.get("amplitude", box.ampl_spin.value())))
                box.offs_spin.setValue(float(saved.get("offset", box.offs_spin.value())))
                box.duty_spin.setValue(float(saved.get("duty", box.duty_spin.value())))
            except (TypeError, ValueError):
                continue
            self._emit_waveform(n)
            code = box.wave_combo.currentData()
            if code != WAVE_DC:   # PI-75 a: in DC setzt die Form die Amplitude, Frequenz wirkt nicht
                self.set_frequency.emit(self._device_id, n, box.freq_spin.value())
                self.set_amplitude.emit(self._device_id, n, box.ampl_spin.value())
            self.set_offset.emit(self._device_id, n, box.offs_spin.value())
            if code in self._module.DUTY_WAVEFORMS:   # PI-80 a: Tastverhaeltnis nur bei Puls (JDS)
                self.set_duty.emit(self._device_id, n, box.duty_spin.value())
        if self._module.HAS_PHASE:
            try:
                self._phase_spin.setValue(float(state.get("phase", self._phase_spin.value())))
            except (TypeError, ValueError):
                pass
            self.set_phase.emit(self._device_id, self._phase_spin.value())
        mode = state.get("mode") if self._module.HAS_MODULATION else None
        if f"FG_MODE_{mode}" in FG_PARAM_ACTIONS:
            self.fg_action.emit(self._device_id, f"FG_MODE_{mode}", 0.0, 1)
        for n, saved in enumerate(channels, start=1):
            if saved.get("output_on") is not None:
                self.set_output.emit(self._device_id, n, bool(saved["output_on"]))


class _EnterTriggersButton(QObject):
    """Enter/Return in einem Eingabefeld loest den Haken-Knopf daneben aus (wie ein Klick).

    QAbstractSpinBox verarbeitet Enter selbst (nimmt den Text als Wert und meldet
    editingFinished, das aber auch beim Verlassen des Felds kommt) -- deshalb ein Filter auf das
    Feld und sein Textfeld statt eines Signals: gesendet wird nur auf Enter, nicht beim Wegklicken."""

    def __init__(self, spin: QDoubleSpinBox, button: QPushButton) -> None:
        super().__init__(spin)
        self._spin = spin
        self._button = button
        spin.installEventFilter(self)
        spin.lineEdit().installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt override)
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._spin.interpretText()   # getippten Text als Wert uebernehmen, bevor gesendet wird
            self._button.click()
            return True
        return False


class BattSimControlGroup(QGroupBox):
    """Steuersektion des Batterie-Simulators (battsim, CAN-Knoten, seit 0.22.0).

    Oben Fernsteuerung, Ausgang und Zuruecksetzen aus FAIL, darunter je Zelle
    Sollwert, Freigabe und die vom Geraet gemeldete Istspannung. Sollwerte
    gehen sofort an den Treiber, der sie im naechsten Sendetakt verschickt;
    der Ausgang wirkt erst bei eingeschalteter Fernsteuerung (Firmware:
    REMOTE/STOP -> RUN). Die Schalter zeigen den vom Geraet gemeldeten Zustand
    (BATTSIM_STATUS, BATTSIM_OUTPUT_STATUS), die Haken die Vorgabe."""

    set_remote = Signal(str, bool)
    set_output = Signal(str, bool)
    set_cell_voltage = Signal(str, int, float)
    set_all_voltages = Signal(str, float)
    set_cell_enabled = Signal(str, int, bool)
    set_all_enabled = Signal(str, bool)
    reset_fail = Signal(str)
    voltage_limit_changed = Signal(str, float)
    panel_color_requested = Signal(str, object)
    rename_requested = Signal(str, str, str)

    def __init__(self, device_id: str, label: str, cell_count: int = 14,
                 voltage_limit: float = 4.30) -> None:
        super().__init__()
        self._device_id = device_id
        self._color_key: str | None = None
        self._remote_on: bool | None = None
        self._output_on: bool | None = None
        # Felder, in die der Nutzer getippt hat (Feld -> Zeitpunkt der letzten
        # Eingabe), und ob gerade der Zustand ins Feld geschrieben wird (dann ist
        # valueChanged keine Nutzereingabe). Siehe _keeps_user_edit.
        self._edited_at: dict[QWidget, float] = {}
        self._applying_state = False
        self.setTitle(label)

        outer = QVBoxLayout(self)
        self._subtitle = QLabel()
        self._color_button = PanelColorButton()
        self._color_button.color_selected.connect(lambda key: self.panel_color_requested.emit(self._device_id, key))
        self._rename_button = IconButton("mdi.pencil-outline", "")
        self._rename_button.clicked.connect(self._on_rename_clicked)
        subtitle_row = QHBoxLayout()
        subtitle_row.addWidget(self._subtitle, 1)
        subtitle_row.addWidget(self._color_button)
        subtitle_row.addWidget(self._rename_button)
        outer.addLayout(subtitle_row)

        self._status_label = QLabel()
        self._status_label.setWordWrap(True)
        outer.addWidget(self._status_label)

        self._remote_on_button = QPushButton()
        self._remote_off_button = QPushButton()
        self._output_on_button = QPushButton()
        self._output_off_button = QPushButton()
        self._reset_button = IconButton("mdi.restore-alert", "", text=" ")   # Symbol davor (Review KN-12 a)
        self._remote_on_button.clicked.connect(lambda: self.set_remote.emit(self._device_id, True))
        self._remote_off_button.clicked.connect(lambda: self.set_remote.emit(self._device_id, False))
        self._output_on_button.clicked.connect(lambda: self.set_output.emit(self._device_id, True))
        self._output_off_button.clicked.connect(lambda: self.set_output.emit(self._device_id, False))
        self._reset_button.clicked.connect(lambda: self.reset_fail.emit(self._device_id))

        self._form = QFormLayout()
        self._remote_row = _row(self._remote_on_button, self._remote_off_button)
        self._output_row = _row(self._output_on_button, self._output_off_button, self._reset_button)
        self._all_spin = SteppedDoubleSpinBox(small_step=0.001, large_step=0.1)
        self._all_spin.setDecimals(4)
        self._all_spin.setSuffix(" V")
        self._all_spin.setValue(3.7)
        self._all_button = IconButton("mdi.check", "")
        self._all_button.clicked.connect(lambda: self.set_all_voltages.emit(self._device_id, self._all_spin.value()))
        _EnterTriggersButton(self._all_spin, self._all_button)
        self._all_on_button = QPushButton()
        self._all_off_button = QPushButton()
        self._all_on_button.clicked.connect(lambda: self.set_all_enabled.emit(self._device_id, True))
        self._all_off_button.clicked.connect(lambda: self.set_all_enabled.emit(self._device_id, False))
        self._all_row = _row(self._all_spin, self._all_button, self._all_on_button, self._all_off_button)
        self._limit_spin = SteppedDoubleSpinBox(small_step=0.01, large_step=0.1)
        self._limit_spin.setDecimals(2)
        self._limit_spin.setRange(0.1, 5.0)
        self._limit_spin.setSuffix(" V")
        self._limit_spin.valueChanged.connect(lambda _v, s=self._limit_spin: self._mark_edited(s))
        self._limit_button = IconButton("mdi.check", "")
        self._limit_button.clicked.connect(self._on_limit_clicked)
        _EnterTriggersButton(self._limit_spin, self._limit_button)
        self._limit_row = _row(self._limit_spin, self._limit_button)
        for row in (self._remote_row, self._output_row, self._all_row, self._limit_row):
            self._form.addRow(" ", row)
            _detint_label(self._form, row)
        outer.addLayout(self._form)

        grid_host = QWidget()
        grid_host.setStyleSheet(_row_stylesheet(current_palette()))
        self._grid_host = grid_host
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(2)
        self._grid = grid
        # Kopfzeile je Zellblock: am PC ein Block (14 Zeilen), im Touch-Profil zwei (2 x 7, siehe _place_cells)
        self._grid_headers = [[QLabel() for _ in range(4)] for _ in range(2)]
        self._cell_numbers: list[QLabel] = []
        self._cell_spins: list[SteppedDoubleSpinBox] = []
        self._cell_buttons: list[IconButton] = []
        self._cell_checks: list[QCheckBox] = []
        self._cell_actuals: list[QLabel] = []
        for i in range(cell_count):
            n = i + 1
            spin = SteppedDoubleSpinBox(small_step=0.001, large_step=0.1)
            spin.setDecimals(4)
            spin.setSuffix(" V")
            spin.setMaximumWidth(130)
            spin.valueChanged.connect(lambda _v, s=spin: self._mark_edited(s))
            button = IconButton("mdi.check", "")
            button.clicked.connect(lambda _=False, n=n, s=spin: self.set_cell_voltage.emit(self._device_id, n, s.value()))
            _EnterTriggersButton(spin, button)
            set_apply_partner(spin, button)   # Touch: "Setzen" im Zahlenfeld sendet den Zellsollwert
            check = QCheckBox()
            check.clicked.connect(lambda on, n=n: self.set_cell_enabled.emit(self._device_id, n, bool(on)))
            actual = QLabel("--")
            actual.setMinimumWidth(90)
            self._cell_numbers.append(QLabel(f"{n}"))
            self._cell_spins.append(spin)
            self._cell_buttons.append(button)
            self._cell_checks.append(check)
            self._cell_actuals.append(actual)
        self._grid_scroll = QScrollArea()
        self._grid_scroll.setWidgetResizable(True)
        self._grid_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._grid_scroll.setWidget(grid_host)
        outer.addWidget(self._grid_scroll, 1)
        self._outer = outer
        self._two_blocks: bool | None = None
        self._place_cells(False)

        self.set_voltage_limit(voltage_limit)
        ThemeManager.instance().changed.connect(self._on_theme_changed)
        Translator.instance().language_changed.connect(self._retranslate)
        self._retranslate()
        self._on_theme_changed(current_palette())

    def _retranslate(self) -> None:
        self._subtitle.setText(tr("Batterie-Simulator (CAN, {n} Zellen)", n=len(self._cell_spins)))
        self._color_button.setToolTip(tr("Panel-Farbe wählen…"))
        self._rename_button.setToolTip(tr("Gerät umbenennen"))
        self._form.labelForField(self._remote_row).setText(tr("Fernsteuerung:"))
        self._form.labelForField(self._output_row).setText(tr("Ausgang:"))
        self._form.labelForField(self._all_row).setText(tr("Alle Zellen:"))
        self._form.labelForField(self._limit_row).setText(tr("Grenzwert je Zelle:"))
        self._remote_on_button.setText(tr("EIN"))
        self._remote_off_button.setText(tr("AUS"))
        self._output_on_button.setText(tr("EIN"))
        self._output_off_button.setText(tr("AUS"))
        self._reset_button.setText(tr("FAIL zurücksetzen"))
        self._reset_button.setToolTip(tr("Aus dem Fehlerzustand zurück in die Fernsteuerung (Ausgang bleibt aus)"))
        self._all_button.setToolTip(tr("Allen Zellen diesen Sollwert geben"))
        self._all_on_button.setText(tr("alle ein"))
        self._all_off_button.setText(tr("alle aus"))
        self._limit_button.setToolTip(tr("Grenzwert übernehmen (höhere Sollwerte werden abgelehnt)"))
        for headers in self._grid_headers:
            for header, text in zip(headers, (tr("Zelle"), tr("Sollwert"), tr("ein"), tr("Istwert"))):
                header.setText(text)
        self._render_status(None)

    def _place_cells(self, two_blocks: bool) -> None:
        """Zellraster: am PC eine Spalte mit 14 Zeilen in einem Scrollbereich, im Touch-Profil zwei
        Bloecke 1-7 | 8-14 nebeneinander ohne eigenen Scrollbereich -- 14 Zeilen zu 44 px passen nicht
        auf 600 px, und ein Scrollbereich im wischbaren Steuerungsreiter faengt das Wischen ab."""
        if two_blocks == self._two_blocks:
            return
        self._two_blocks = two_blocks
        grid = self._grid
        cells = list(zip(self._cell_numbers, self._cell_spins, self._cell_buttons,
                         self._cell_checks, self._cell_actuals))
        for widget in [*self._grid_headers[0], *self._grid_headers[1], *(w for cell in cells for w in cell)]:
            grid.removeWidget(widget)
        per_block = -(-len(cells) // 2) if two_blocks else len(cells)
        blocks = 2 if two_blocks else 1
        stride = 6   # 5 Spalten je Block + 1 Abstandsspalte
        for block in range(2):
            # Zelle | Sollwert (Feld; Spalte 2 ist der Haken) | ein | Istwert
            for header, col in zip(self._grid_headers[block], (0, 1, 3, 4)):
                header.setVisible(block < blocks)
                if block < blocks:
                    grid.addWidget(header, 0, block * stride + col)
        for i, cell in enumerate(cells):
            block, row = divmod(i, per_block)
            for col, widget in enumerate(cell):
                grid.addWidget(widget, row + 1, block * stride + col)
        for column in range(2 * stride):
            grid.setColumnMinimumWidth(column, 0)
            grid.setColumnStretch(column, 0)
        if two_blocks:
            grid.setColumnMinimumWidth(stride - 1, 16)
        grid.setHorizontalSpacing(4 if two_blocks else 8)
        for actual in self._cell_actuals:
            actual.setMinimumWidth(0 if two_blocks else 90)
        self._render_cells()
        # Zellsollwerte behalten im Touch-Profil ihre -/+ Tasten. Ohne (NoButtons) waere die Zeile schmaler,
        # aber Qt 6.12 macht das Textfeld eines Zahlenfelds mit NoButtons und Stylesheet-padding 1 px breit
        # (Wert unsichtbar, am Pi gesehen 11.11.2026; 6.11 nicht betroffen).
        for spin in self._cell_spins:
            spin.setMaximumWidth(16777215 if two_blocks else 130)   # Touch: Breite aus dem Stylesheet
        # Touch: Raster direkt in die Kachel (natuerliche Hoehe), am PC zurueck in den Scrollbereich
        host = self._grid_host
        if two_blocks:
            self._grid_scroll.takeWidget()
            self._grid_scroll.hide()
            self._outer.addWidget(host)
            host.show()
        elif self._grid_scroll.widget() is not host:
            self._outer.removeWidget(host)
            self._grid_scroll.setWidget(host)
            self._grid_scroll.show()

    def _on_limit_clicked(self) -> None:
        self.set_voltage_limit(self._limit_spin.value())
        self.voltage_limit_changed.emit(self._device_id, self._limit_spin.value())

    def _mark_edited(self, spin: QWidget) -> None:
        if not self._applying_state:
            self._edited_at[spin] = time.monotonic()

    def _keeps_user_edit(self, spin: QDoubleSpinBox, target: float) -> bool:
        """True, solange der gemeldete Zustand (`target`) das Feld NICHT ueberschreiben darf.

        Ein Klick auf den Haken neben dem Feld nimmt dem Feld schon beim Druecken den Fokus,
        das Senden (clicked) folgt erst beim Loslassen. Dazwischen kommt ein Zustandsupdate
        (10 Hz) und setzte das Feld auf den alten Treiberwert zurueck -- gesendet wurde dann
        der alte Wert statt der Eingabe. Deshalb gilt eine Eingabe bis BATTSIM_EDIT_HOLD_S
        nach dem letzten Tippen oder bis der Zustand sie bestaetigt (gleicher Wert)."""
        if spin.hasFocus():
            return True
        edited = self._edited_at.get(spin)
        if edited is None:
            return False
        if abs(spin.value() - target) < 1e-6 or time.monotonic() - edited >= BATTSIM_EDIT_HOLD_S:
            del self._edited_at[spin]
            return False
        return True

    def set_voltage_limit(self, volts: float) -> None:
        was_applying = self._applying_state
        self._applying_state = True
        try:
            self._limit_spin.setValue(volts)
            for spin in [self._all_spin, *self._cell_spins]:
                spin.setRange(0.0, volts)
        finally:
            self._applying_state = was_applying

    def set_state(self, state: dict) -> None:
        self._remote_on = bool(state.get("remote"))
        self._output_on = state.get("output_on")
        pal = current_palette()
        _style_toggle_buttons(self._remote_on_button, self._remote_off_button, self._remote_on, pal)
        _style_toggle_buttons(self._output_on_button, self._output_off_button, self._output_on, pal)
        for button in (self._output_on_button, self._output_off_button, self._reset_button):
            button.setEnabled(self._remote_on)
        self._reset_button.setVisible(bool(state.get("failed")))
        if abs(self._limit_spin.value() - float(state.get("voltage_limit", 0.0))) > 1e-6 \
                and not self._keeps_user_edit(self._limit_spin, float(state.get("voltage_limit", 0.0))):
            self.set_voltage_limit(float(state["voltage_limit"]))
        for cell, spin, check, actual in zip(state.get("cells", []), self._cell_spins,
                                             self._cell_checks, self._cell_actuals):
            if not self._keeps_user_edit(spin, float(cell["setpoint"])):
                spin.blockSignals(True)
                spin.setValue(float(cell["setpoint"]))
                spin.blockSignals(False)
            check.setChecked(bool(cell["enable"]))
        self._cells_state = list(state.get("cells", []))
        self._render_cells()
        self._render_status(state)

    def _render_cells(self) -> None:
        """Istwerte je Zelle. Im Touch-Profil (2 x 7, schmal) ohne "(aus)" -- ausgeschaltete Zellen
        stehen dort grau -- und mit kurzem "(Fehler)" statt "(Sollwertfehler)"."""
        compact = bool(self._two_blocks)
        pal = current_palette()
        for cell, actual in zip(getattr(self, "_cells_state", []), self._cell_actuals):
            volts = cell.get("voltage")
            text = "--" if volts is None else f"{volts:.3f} V"
            off = False
            if cell.get("error"):
                text += " " + (tr("(Fehler)") if compact else tr("(Sollwertfehler)"))
            elif cell.get("below_floor"):
                text += " " + tr("(OL)")
            elif cell.get("enabled") is False:
                off = True
                if not compact:
                    text += " " + tr("(aus)")
            actual.setText(text)
            actual.setToolTip(tr("Open Load") if cell.get("below_floor") and not cell.get("error")
                              else tr("Zelle aus") if off and compact else "")
            muted = pal.text_muted if off and compact else ""
            if actual.property("mutedColor") != muted:   # 10 Hz: Stylesheet nur bei Wechsel setzen
                actual.setProperty("mutedColor", muted)
                actual.setStyleSheet(f"color: {muted};" if muted else "")

    def _render_status(self, state: dict | None) -> None:
        if not state:
            self._status_label.setText(tr("Zustand: --"))
            return
        parts = [tr("Zustand: {name}", name=state.get("status_name", "--"))]
        stack = state.get("stack_voltage")
        if stack is not None:
            parts.append(tr("Stapel {v} V", v=f"{stack:.3f}"))
        reason = state.get("fail_reason")
        if reason:   # 0 = keiner, None = alte Firmware ohne 0x121
            parts.append(tr("Grund: {name}", name=state.get("fail_reason_name") or str(reason)))
        controller = state.get("controller_on")
        if controller is not None:
            parts.append(tr("Regler ein") if controller else tr("Regler aus"))
        current = state.get("supply_current")
        if current is not None:
            parts.append(tr("48 V {a} A", a=f"{current:.2f}"))
        if state.get("fw_version"):
            parts.append(tr("Firmware {v}", v=state["fw_version"]))
        if state.get("tx_error"):
            parts.append(tr("Senden gestört: {err}", err=state["tx_error"]))
        if state.get("foreign_sender"):   # PI-28
            parts.append(tr("anderer Rechner sendet 0x130"))
        self._status_label.setText(" · ".join(parts))
        pal = current_palette()
        color = (pal.danger if state.get("failed") or (state.get("foreign_sender") and state.get("remote"))
                 else pal.warning if state.get("foreign_sender") else pal.text)
        self._status_label.setStyleSheet(f"color: {color}; background: transparent;")

    def _on_theme_changed(self, palette: Palette) -> None:
        self._subtitle.setStyleSheet(f"color: {palette.text_muted}; background: transparent;")
        for row in (self._remote_row, self._output_row, self._all_row, self._limit_row, self._grid_host):
            row.setStyleSheet(_row_stylesheet(palette))
        apply_panel_tint(self, self._color_key)
        self._place_cells(ThemeManager.instance().touch)   # Touch-Profil meldet sich ueber changed
        self._render_cells()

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
            self.rename_requested.emit("battsim", self._device_id, new_label.strip())

    def capture_state(self) -> dict:
        """Preset: Sollwerte und Freigaben, bewusst NICHT Fernsteuerung und
        Ausgang -- ein Preset soll keine Spannung an einen Pruefling legen."""
        return {
            "setpoints": [s.value() for s in self._cell_spins],
            "enables": [c.isChecked() for c in self._cell_checks],
        }

    def apply_state(self, state: dict) -> None:
        for n, (volts, on) in enumerate(zip(state.get("setpoints", []), state.get("enables", [])), start=1):
            try:
                self.set_cell_voltage.emit(self._device_id, n, float(volts))
                self.set_cell_enabled.emit(self._device_id, n, bool(on))
            except (TypeError, ValueError):
                continue


class CanControlGroup(QGroupBox):
    """Steuersektion fuer ein CAN-Interface: Formular zum Senden eines
    einzelnen Frames + eine kleine Live-Traffic-Tabelle. Anders als Last/
    Netzteil kein Dauer-Sollwert -- daher deutlich schlanker als
    LoadControlGroup/PsuControlGroup (kein Preset-Zustand, keine
    Sicherheits-Grenzwerte: ein Bus hat keinen "Ausgang", der abzuschalten
    waere, siehe device_worker.py)."""

    send_frame = Signal(str, int, str, bool)  # device_id, arbitration_id, data (Hex-String), extended
    panel_color_requested = Signal(str, object)  # device_id, color_key (str | None)
    rename_requested = Signal(str, str, str)  # kind, device_id, new_label
    restbus_run_requested = Signal(str, bool)   # FT-6: device_id, an/aus
    restbus_open_requested = Signal(str)        # FT-6: Restbus-Ansicht oeffnen

    def __init__(self, device_id: str, label: str) -> None:
        super().__init__()
        self._device_id = device_id
        self._color_key: str | None = None
        # arbitration_id der zuletzt per append_frame eingefuegten Zeile --
        # append_decoded_signals gleicht damit ab, dass eine spaeter
        # eintreffende Decodierung wirklich noch zur zuletzt eingefuegten
        # Zeile gehoert (siehe dort).
        self._last_frame_id: int | None = None
        self._last_frame_extended = False
        # Delta-Ansicht (eine Zeile je ID): sortierte Schluessel (id, extended),
        # je Schluessel der Zeitstempel des letzten Frames (fuer das Delta).
        self._delta_keys: list[tuple[int, bool]] = []
        self._delta_last_ts: dict[tuple[int, bool], float] = {}
        self.setTitle(label)

        outer = QVBoxLayout(self)
        self._subtitle = QLabel()
        self._subtitle.setStyleSheet(f"color: {current_palette().text_muted}; background: transparent;")
        self._color_button = PanelColorButton()
        self._color_button.color_selected.connect(self._on_color_selected)
        self._rename_button = IconButton("mdi.pencil-outline", "")
        self._rename_button.clicked.connect(self._on_rename_clicked)
        subtitle_row = QHBoxLayout()
        subtitle_row.addWidget(self._subtitle, 1)
        subtitle_row.addWidget(self._color_button)
        subtitle_row.addWidget(self._rename_button)
        outer.addLayout(subtitle_row)
        ThemeManager.instance().changed.connect(self._on_theme_changed)

        self._form = QFormLayout()
        outer.addLayout(self._form)

        self._id_spin = SteppedSpinBox()
        self._id_spin.setDisplayIntegerBase(16)
        self._id_spin.setPrefix("0x")
        self._extended_check = QCheckBox()
        self._extended_check.toggled.connect(self._on_extended_toggled)
        self._on_extended_toggled(False)
        self._id_row = _row(self._id_spin, self._extended_check)
        self._form.addRow(" ", self._id_row)
        _detint_label(self._form, self._id_row)

        self._data_edit = QLineEdit()
        self._data_edit.setPlaceholderText("01 A2 FF")
        attach_hex_keypad(self._data_edit)   # Touch-Profil: Hex-Tastenfeld statt Bildschirmtastatur
        self._send_button = IconButton("mdi.send-outline", "")
        self._send_button.clicked.connect(self._on_send_clicked)
        self._data_row = _row(self._data_edit, self._send_button)
        self._form.addRow(" ", self._data_row)
        _detint_label(self._form, self._data_row)

        # 4. Spalte "Signale" (decodierte DBC-Werte, siehe
        # append_decoded_signals) -- rein additiv, ersetzt "Daten" (Rohdaten)
        # nicht, siehe FEATURES.md Punkt 3. Bleibt leer, solange fuer dieses
        # Interface keine DBC-Datei hinterlegt ist oder die arbitration_id
        # eines Frames darin nicht definiert ist.
        self._traffic_table = QTableWidget(0, 4)
        self._traffic_table.setHorizontalHeaderItem(0, QTableWidgetItem())
        self._traffic_table.setHorizontalHeaderItem(1, QTableWidgetItem())
        self._traffic_table.setHorizontalHeaderItem(2, QTableWidgetItem())
        self._traffic_table.setHorizontalHeaderItem(3, QTableWidgetItem())
        self._traffic_table.verticalHeader().setVisible(False)
        self._traffic_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        # Daten-Spalte waechst nur mit (_widen_column), statt bei jedem Frame auf den Inhalt zu springen
        self._traffic_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._traffic_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self._traffic_table.setMinimumHeight(160)

        # Delta-Ansicht: je ID (und Standard/Extended getrennt) EINE Zeile mit dem
        # Zeitabstand zum vorigen Frame derselben ID und dem aktuellen Payload.
        # Zeilen nach ID sortiert, damit sie nicht springen.
        self._delta_table = QTableWidget(0, 4)
        for column in range(4):
            self._delta_table.setHorizontalHeaderItem(column, QTableWidgetItem())
        self._delta_table.verticalHeader().setVisible(False)
        self._delta_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        # ID, Δt und Daten wachsen nur mit (_widen_column): mit "an Inhalt anpassen" sprang die Spalte bei
        # jedem Wechsel 99,8 ms <-> 101,2 ms (Nutzerfeedback 13.11.2026). Δt reserviert gleich "999.9 ms".
        for column in range(3):
            self._delta_table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
        self._delta_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self._delta_table.setMinimumHeight(160)

        self._table_stack = QStackedWidget()
        self._table_stack.addWidget(self._traffic_table)
        self._table_stack.addWidget(self._delta_table)

        self._delta_button = IconButton("mdi.delta", "")
        self._delta_button.setCheckable(True)
        self._delta_button.toggled.connect(self._on_delta_toggled)
        self._clear_button = IconButton("mdi.delete-sweep-outline", "")
        self._clear_button.clicked.connect(self.clear_traffic)
        # Touch-Profil: kurze Texte statt Tooltips
        # Am Pi ohne Text, nur Symbol wie am PC (Review KN-8 b)
        # Restbus aus DBC (FT-6, PI-56 c): starten/stoppen und Ansicht (Botschaften, Werte, E2E)
        self._restbus_button = IconButton("mdi.bus-multiple", "")
        self._restbus_button.setCheckable(True)
        self._restbus_button.toggled.connect(lambda on: self.restbus_run_requested.emit(self._device_id, on))
        self._restbus_edit_button = IconButton("mdi.tune-variant", "")
        self._restbus_edit_button.clicked.connect(lambda: self.restbus_open_requested.emit(self._device_id))
        self._restbus_state: dict = {}
        view_row = QHBoxLayout()
        view_row.addWidget(self._delta_button)
        view_row.addWidget(self._clear_button)
        view_row.addStretch(1)
        view_row.addWidget(self._restbus_button)
        view_row.addWidget(self._restbus_edit_button)
        outer.addLayout(view_row)
        outer.addWidget(self._table_stack, 1)

        Translator.instance().language_changed.connect(self._retranslate)
        self._retranslate()

    def _retranslate(self) -> None:
        self._subtitle.setText(tr("CAN-Bus"))
        self._color_button.setToolTip(tr("Panel-Farbe wählen…"))
        self._rename_button.setToolTip(tr("Gerät umbenennen"))
        self._form.labelForField(self._id_row).setText(tr("ID / Extended:"))
        self._extended_check.setText(tr("Extended"))
        self._form.labelForField(self._data_row).setText(tr("Daten (Hex):"))
        self._send_button.setToolTip(tr("Senden"))
        self._traffic_table.setHorizontalHeaderLabels(
            [tr("Zeit (s)"), tr("ID"), tr("Daten"), tr("Signale (DBC)")]
        )
        self._delta_table.setHorizontalHeaderLabels(
            [tr("ID"), tr("Δt"), tr("Daten"), tr("Signale (DBC)")]
        )
        self._delta_button.setToolTip(
            tr("Delta-Ansicht: je ID eine Zeile mit dem Zeitabstand zum vorigen Frame derselben ID und dem aktuellen Payload.")
        )
        self._reset_column_widths()
        self._clear_button.setToolTip(tr("Anzeige leeren"))
        self._restbus_edit_button.setToolTip(tr("Restbus…"))
        self.set_restbus_state(self._restbus_state)

    def set_restbus_state(self, state: dict) -> None:
        """Zustand des Restbus dieses Interfaces (DeviceWorker.restbus_state)."""
        self._restbus_state = dict(state or {})
        running = bool(self._restbus_state.get("running"))
        self._restbus_button.blockSignals(True)
        self._restbus_button.setChecked(running)
        self._restbus_button.blockSignals(False)
        self._restbus_button.setEnabled(bool(self._restbus_state.get("available")))
        count = sum(1 for m in (self._restbus_state.get("messages") or {}).values() if m.get("enabled"))
        if not self._restbus_state.get("available"):
            tip = tr("Restbus: keine Botschaften eingerichtet")
        elif running:
            tip = tr("Restbus stoppen ({n} Botschaften)", n=count)
        else:
            tip = tr("Restbus starten ({n} Botschaften)", n=count)
        errors = self._restbus_state.get("errors") or []
        self._restbus_button.setToolTip(tip + ("\n" + "\n".join(errors[-3:]) if errors else ""))

    def _on_extended_toggled(self, extended: bool) -> None:
        self._id_spin.setRange(0, CAN_EXTENDED_ID_MAX if extended else CAN_STANDARD_ID_MAX)

    def _on_send_clicked(self) -> None:
        self.send_frame.emit(
            self._device_id, self._id_spin.value(), self._data_edit.text().strip(),
            self._extended_check.isChecked(),
        )

    def _on_delta_toggled(self, delta: bool) -> None:
        self._table_stack.setCurrentWidget(self._delta_table if delta else self._traffic_table)

    def clear_traffic(self) -> None:
        """Leert Verlauf und Delta-Ansicht (z.B. wenn sich die Bus-Teilnehmer geaendert haben)."""
        self._traffic_table.setRowCount(0)
        self._delta_table.setRowCount(0)
        self._delta_keys.clear()
        self._delta_last_ts.clear()
        self._last_frame_id = None
        self._reset_column_widths()

    # Breitester Text der Δt-Spalte unter 1 s; darueber ("12.345 s") waechst sie einmal mit
    _DELTA_WIDTH_SAMPLE = "999.9 ms"

    def _widen_column(self, table: QTableWidget, column: int, text: str) -> None:
        """Spalte nur verbreitern, nie schmaler machen -- springt nicht mit jedem neuen Wert."""
        metrics = table.fontMetrics()
        needed = metrics.horizontalAdvance(text) + 2 * metrics.averageCharWidth() + 6
        header = table.horizontalHeader()
        if needed > header.sectionSize(column):
            header.resizeSection(column, needed)

    def _reset_column_widths(self) -> None:
        """Startbreiten aus Kopfzeile und typischem Inhalt (auch nach Leeren und Sprachwechsel)."""
        for table, column, sample in ((self._delta_table, 0, "0x7FF"), (self._delta_table, 1, self._DELTA_WIDTH_SAMPLE),
                                      (self._delta_table, 2, "00 00 00 00"), (self._traffic_table, 2, "00 00 00 00")):
            header_item = table.horizontalHeaderItem(column)
            table.horizontalHeader().resizeSection(column, 0)
            self._widen_column(table, column, sample)
            if header_item is not None and header_item.text():
                self._widen_column(table, column, header_item.text())

    def _delta_row(self, arbitration_id: int, extended: bool) -> int:
        """Zeile der ID in der Delta-Tabelle, legt sie sortiert an, falls neu."""
        key = (arbitration_id, extended)
        position = bisect.bisect_left(self._delta_keys, key)
        if position < len(self._delta_keys) and self._delta_keys[position] == key:
            return position
        self._delta_keys.insert(position, key)
        self._delta_table.insertRow(position)
        id_item = QTableWidgetItem(_format_can_id(arbitration_id, extended))
        delta_item = QTableWidgetItem("–")
        delta_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._delta_table.setItem(position, 0, id_item)
        self._delta_table.setItem(position, 1, delta_item)
        self._delta_table.setItem(position, 2, QTableWidgetItem(""))
        self._delta_table.setItem(position, 3, QTableWidgetItem(""))
        return position

    def _update_delta(self, arbitration_id: int, data_hex: str, extended: bool, timestamp: float) -> None:
        key = (arbitration_id, extended)
        row = self._delta_row(arbitration_id, extended)
        previous = self._delta_last_ts.get(key)
        delta = timestamp - previous if previous is not None and timestamp >= previous else None
        self._delta_last_ts[key] = timestamp
        delta_text = _format_can_delta(delta)
        self._delta_table.item(row, 1).setText(delta_text)
        self._delta_table.item(row, 2).setText(data_hex)
        self._widen_column(self._delta_table, 0, _format_can_id(arbitration_id, extended))
        self._widen_column(self._delta_table, 1, delta_text)
        self._widen_column(self._delta_table, 2, data_hex)
        # Eine zur vorigen Botschaft gehoerende Decodierung nicht stehen lassen --
        # append_decoded_signals traegt die neue unmittelbar danach nach.
        self._delta_table.item(row, 3).setText("")

    def append_frame(self, arbitration_id: int, data_hex: str, extended: bool, timestamp: float) -> None:
        id_text = _format_can_id(arbitration_id, extended)
        self._update_delta(arbitration_id, data_hex, extended, timestamp)
        self._traffic_table.insertRow(0)
        self._traffic_table.setItem(0, 0, QTableWidgetItem(f"{timestamp:.3f}"))
        self._traffic_table.setItem(0, 1, QTableWidgetItem(id_text))
        self._traffic_table.setItem(0, 2, QTableWidgetItem(data_hex))
        self._widen_column(self._traffic_table, 2, data_hex)
        # Spalte "Signale" bleibt zunaechst leer -- eine ggf. passende
        # Decodierung trifft (falls ueberhaupt) unmittelbar danach separat
        # per append_decoded_signals ein, siehe dort.
        self._traffic_table.setItem(0, 3, QTableWidgetItem(""))
        self._last_frame_id = arbitration_id
        self._last_frame_extended = extended
        while self._traffic_table.rowCount() > CAN_TRAFFIC_ROW_LIMIT:
            self._traffic_table.removeRow(self._traffic_table.rowCount() - 1)

    def append_decoded_signals(self, arbitration_id: int, decoded) -> None:
        """Ergaenzt die Spalte "Signale" der zuletzt per append_frame
        eingefuegten Zeile um die DBC-decodierten Werte -- ``decoded`` ist
        ein can_bus.dbc.DecodedFrame (siehe control_tab.ControlTab.
        on_can_signals_decoded).

        Verlaesst sich auf die Aufrufreihenfolge in device_worker.
        DeviceWorker._poll (can_frame_received wird dort fuer jeden Frame
        IMMER unmittelbar vor einem etwaigen can_signals_decoded fuer
        denselben Frame emittiert, beide ueber Queued Connections in genau
        dieser Reihenfolge zugestellt) -- die arbitration_id-Pruefung unten
        ist nur ein zusaetzliches Sicherheitsnetz: sollte diese Annahme
        doch einmal nicht zutreffen, bleibt die Spalte fuer diesen Frame
        schlicht leer, statt eine falsche Zeile zu befuellen.
        """
        if self._traffic_table.rowCount() == 0 or arbitration_id != self._last_frame_id:
            return
        text = ", ".join(
            f"{signal.name}={_format_decoded_value(signal.value)}"
            + (f" {signal.unit}" if signal.unit else "")
            for signal in decoded.signals
        )
        self._traffic_table.setItem(0, 3, QTableWidgetItem(text))
        key = (arbitration_id, self._last_frame_extended)
        if key in self._delta_last_ts:
            self._delta_table.item(self._delta_row(*key), 3).setText(text)

    def _on_theme_changed(self, palette: Palette) -> None:
        self._subtitle.setStyleSheet(f"color: {palette.text_muted}; background: transparent;")
        for row in (self._id_row, self._data_row):
            row.setStyleSheet(_row_stylesheet(palette))
        apply_panel_tint(self, self._color_key)

    def set_label(self, label: str) -> None:
        self.setTitle(label)

    def _on_color_selected(self, color_key) -> None:
        self.panel_color_requested.emit(self._device_id, color_key)

    def set_panel_color(self, color_key: str | None) -> None:
        self._color_key = color_key
        apply_panel_tint(self, color_key)
        self._color_button.set_current_color(color_key)

    def set_colors_enabled(self, enabled: bool) -> None:
        self._color_button.setVisible(enabled)

    def _on_rename_clicked(self) -> None:
        new_label, ok = QInputDialog.getText(
            self, tr("Gerät umbenennen"), tr("Name:"), text=self.title()
        )
        if ok and new_label.strip():
            self.rename_requested.emit("can", self._device_id, new_label.strip())

    def capture_state(self) -> dict:
        # Kein sinnvoller "Preset-Zustand" fuer ein CAN-Interface (kein
        # Dauer-Sollwert wie bei Last/Netzteil) -- die globale Preset-Leiste
        # (PresetBar) ruft capture_state/apply_state trotzdem fuer JEDE
        # sichtbare Sektion auf, daher leere Implementierung statt Absturz.
        return {}

    def apply_state(self, state: dict) -> None:
        pass


class PicoscopeControlGroup(QGroupBox):
    """Control-Kachel fuer ein Oszilloskop (seit 0.20.0, Nutzerwunsch): vor allem,
    damit es wie jedes andere Geraet einen eigenen Namen und eine Panel-Farbe
    bekommt -- beides gibt es nur im Control-Tab (BUGS.md #10b), das PicoScope
    hatte bis dahin nur seine Dashboard-Kachel.

    Inhalt wie auf der Dashboard-Kachel (picoscope_panel.py): Status, Typ und
    Seriennummer, "PicoScope 7 oeffnen", "Trennen" (solange der ScopeService es
    fuer Netzwerk/MCP haelt) und die letzte Erfassung mit "Kurve". Keine
    Kanal-/Trigger-Einstellungen: LabControl kopiert die PicoScope-7-App nicht,
    Erfassungen stellt der Assistent je Anfrage vollstaendig ein. Kein Preset-
    Zustand (wie CanControlGroup)."""

    launch_requested = Signal(str)   # device_id -- PicoScope 7 starten (vorher trennen)
    release_requested = Signal(str)  # device_id -- ScopeService-Verbindung trennen
    plot_requested = Signal(str)     # device_id -- letzte Erfassung als Bild
    panel_color_requested = Signal(str, object)  # device_id, color_key (str | None)
    rename_requested = Signal(str, str, str)  # kind, device_id, new_label

    def __init__(self, device_id: str, label: str, kind: str = "picoscope") -> None:
        super().__init__()
        self._device_id = device_id
        # "scpiscope" (UNI-T MSO1000HD ueber LAN, seit 0.21.0): ohne
        # "PicoScope 7 oeffnen", sonst gleich.
        self._kind = kind
        self._color_key: str | None = None
        self._status = "offline"   # bis der erste Zustand kommt (1.0.2; vorher "Belegt")
        self._variant = ""
        self._serial = ""
        self._capture_text = ""
        self.setTitle(label)

        outer = QVBoxLayout(self)
        self._subtitle = QLabel()
        self._color_button = PanelColorButton()
        self._color_button.color_selected.connect(self._on_color_selected)
        self._rename_button = IconButton("mdi.pencil-outline", "")
        self._rename_button.clicked.connect(self._on_rename_clicked)
        subtitle_row = QHBoxLayout()
        subtitle_row.addWidget(self._subtitle, 1)
        subtitle_row.addWidget(self._color_button)
        subtitle_row.addWidget(self._rename_button)
        outer.addLayout(subtitle_row)

        self._form = QFormLayout()
        outer.addLayout(self._form)
        self._status_label = QLabel()
        self._form.addRow(" ", self._status_label)
        _detint_label(self._form, self._status_label)
        self._device_label = QLabel()
        # "Modell (Seriennummer)" kann lang sein (UNI-T MSO1000HD, seit 0.21.0) --
        # umbrechen statt die Basiszellbreite des ganzen Rasters hochzuziehen.
        self._device_label.setWordWrap(True)
        self._form.addRow(" ", self._device_label)
        _detint_label(self._form, self._device_label)
        self._capture_label = QLabel()
        self._capture_label.setWordWrap(True)
        self._form.addRow(" ", self._capture_label)
        _detint_label(self._form, self._capture_label)

        self._launch_button = IconButton("mdi.open-in-new", "", text=tr("PicoScope 7 öffnen"))
        self._launch_button.clicked.connect(lambda: self.launch_requested.emit(self._device_id))
        # Trennen und Kurve nur Symbol, "PicoScope 7 öffnen" nur am PC (Review KN-3 a mit Notiz)
        self._release_button = IconButton("mdi.lan-disconnect", "")
        self._release_button.clicked.connect(lambda: self.release_requested.emit(self._device_id))
        self._plot_button = IconButton("mdi.chart-line", "")
        self._plot_button.clicked.connect(lambda: self.plot_requested.emit(self._device_id))
        self._launch_button.setVisible(kind == "picoscope" and not ThemeManager.instance().touch)
        self._button_row = _row(self._launch_button, self._release_button, self._plot_button)
        outer.addWidget(self._button_row)
        outer.addStretch(1)

        ThemeManager.instance().changed.connect(self._on_theme_changed)
        Translator.instance().language_changed.connect(self._retranslate)
        self._on_theme_changed(current_palette())
        self._retranslate()

    def _retranslate(self) -> None:
        self._subtitle.setText(tr("Oszilloskop"))
        self._color_button.setToolTip(tr("Panel-Farbe wählen…"))
        self._rename_button.setToolTip(tr("Gerät umbenennen"))
        self._form.labelForField(self._status_label).setText(tr("Status:"))
        self._form.labelForField(self._device_label).setText(tr("Gerät:"))
        self._form.labelForField(self._capture_label).setText(tr("Letzte Erfassung:"))
        self._status_label.setText(tr(PICOSCOPE_STATUS_TEXT.get(self._status, "Unbekannt")))
        device = self._variant or "--"
        self._device_label.setText(f"{device} ({self._serial})" if self._serial else device)
        self._capture_label.setText(self._capture_text or "--")
        self._launch_button.setText(tr("PicoScope 7 öffnen"))
        self._release_button.setToolTip(tr("Verbindung für Erfassungen über Netzwerk/MCP sofort trennen"))
        self._plot_button.setToolTip(tr("Letzte Erfassung über Netzwerk/MCP als Bild anzeigen"))
        self._release_button.setVisible(self._status == "mcp")
        self._plot_button.setEnabled(bool(self._capture_text))

    def _on_theme_changed(self, palette: Palette) -> None:
        self._subtitle.setStyleSheet(f"color: {palette.text_muted}; background: transparent;")
        self._button_row.setStyleSheet(_row_stylesheet(palette))
        apply_panel_tint(self, self._color_key)
        self._launch_button.setVisible(self._kind == "picoscope" and not ThemeManager.instance().touch)

    def set_state(self, status: str, variant: str, serial: str) -> None:
        """Wie PicoscopePanel.set_state: leere variant/serial behalten den letzten Stand."""
        self._status = status
        self._variant = variant or self._variant
        self._serial = serial or self._serial
        self._retranslate()

    def set_last_capture(self, text: str) -> None:
        self._capture_text = text
        self._retranslate()

    def set_display_only(self) -> None:
        """Kachel eines Partnergeraets (1.0.1, PI-67 a): nur Status und Geraet -- Erfassungen, Trennen und
        PicoScope 7 nur am Rechner, an dem das Oszilloskop haengt."""
        self._button_row.hide()
        _hide_form_row(self._capture_label)

    def set_label(self, label: str) -> None:
        self.setTitle(label)

    def _on_color_selected(self, color_key) -> None:
        self.panel_color_requested.emit(self._device_id, color_key)

    def set_panel_color(self, color_key: str | None) -> None:
        self._color_key = color_key
        apply_panel_tint(self, color_key)
        self._color_button.set_current_color(color_key)

    def set_colors_enabled(self, enabled: bool) -> None:
        self._color_button.setVisible(enabled)

    def _on_rename_clicked(self) -> None:
        new_label, ok = QInputDialog.getText(
            self, tr("Gerät umbenennen"), tr("Name:"), text=self.title()
        )
        if ok and new_label.strip():
            self.rename_requested.emit(self._kind, self._device_id, new_label.strip())

    def capture_state(self) -> dict:
        return {}

    def apply_state(self, state: dict) -> None:
        pass


class JLinkControlGroup(QGroupBox):
    """Kachel fuer den J-Link (PI-31 a, jlink_service.py): Ziel, Zielspannung und Kern (Stand der
    letzten Bedienung -- der J-Link wird nicht im Hintergrund abgefragt), letzte Bedienung mit
    Ergebnis, Knoepfe fuer Pruefen, Reset, Anhalten, Starten und Firmware flashen. Kein Preset-Zustand."""

    action_requested = Signal(str, str, str)      # device_id, Aktion, Datei
    panel_color_requested = Signal(str, object)
    rename_requested = Signal(str, str, str)

    def __init__(self, device_id: str, label: str) -> None:
        super().__init__()
        self._device_id = device_id
        self._color_key: str | None = None
        self._state: dict = {}
        self._display_only = False
        self.setTitle(label)
        outer = QVBoxLayout(self)
        self._subtitle = QLabel()
        self._color_button = PanelColorButton()
        self._color_button.color_selected.connect(lambda key: self.panel_color_requested.emit(self._device_id, key))
        self._rename_button = IconButton("mdi.pencil-outline", "")
        self._rename_button.clicked.connect(self._on_rename_clicked)
        subtitle_row = QHBoxLayout()
        # Kein Untertitel "J-Link" (doppelt zum Kachelnamen): die Knoepfe brauchen die Breite (1.0.4)
        self._subtitle.hide()
        outer.addLayout(subtitle_row)

        self._form = QFormLayout()
        outer.addLayout(self._form)
        self._target_label = QLabel()
        self._vtref_label = QLabel()
        self._last_label = QLabel()
        self._file_label = QLabel()
        for widget in (self._target_label, self._vtref_label, self._last_label, self._file_label):
            widget.setWordWrap(True)
            self._form.addRow(" ", widget)
            _detint_label(self._form, widget)

        # Nur Symbole (Review KN-2 b, 12.11.2026); was sie tun, steht im Tooltip
        self._check_button = IconButton("mdi.connection", "")
        self._reset_button = IconButton("mdi.restart", "")
        self._halt_button = IconButton("mdi.pause", "")
        self._go_button = IconButton("mdi.play", "")
        self._flash_button = IconButton("mdi.download", "")
        for button, action in ((self._check_button, "JLINK_CHECK"), (self._reset_button, "JLINK_RESET"),
                               (self._halt_button, "JLINK_HALT"), (self._go_button, "JLINK_GO")):
            button.clicked.connect(lambda _c=False, a=action: self._request(a, ""))
        self._flash_button.clicked.connect(self._on_flash_clicked)
        self._buttons = (self._check_button, self._reset_button, self._halt_button, self._go_button,
                         self._flash_button)
        self._button_row = _row(self._check_button, self._reset_button, self._halt_button, self._go_button,
                                self._flash_button)
        # Knoepfe in der Kopfzeile statt einer eigenen Zeile (1.0.4): so passt die Kachel in eine Rasterzelle
        # wie Netzteil und Oszilloskop, statt zwei Zellen hoch zu sein (Nutzer 24.11.2026)
        subtitle_row.addWidget(self._button_row)
        subtitle_row.addStretch(1)
        subtitle_row.addWidget(self._color_button)
        subtitle_row.addWidget(self._rename_button)
        outer.addStretch(1)

        ThemeManager.instance().changed.connect(self._on_theme_changed)
        Translator.instance().language_changed.connect(self._retranslate)
        self._on_theme_changed(current_palette())
        self._retranslate()

    def _retranslate(self) -> None:
        state = self._state
        self._subtitle.setText(tr("J-Link"))
        self._color_button.setToolTip(tr("Panel-Farbe wählen…"))
        self._rename_button.setToolTip(tr("Gerät umbenennen"))
        self._form.labelForField(self._target_label).setText(tr("Ziel:"))
        self._form.labelForField(self._vtref_label).setText(tr("Zielspannung:"))
        self._form.labelForField(self._last_label).setText(tr("Zuletzt:"))
        self._form.labelForField(self._file_label).setText(tr("Datei:"))
        device = state.get("device") or tr("nicht eingestellt")
        self._target_label.setText(f"{device} · {state.get('interface', 'SWD')} · {state.get('speed', 0)} kHz"
                                   + (f" · {state['core']}" if state.get("core") else ""))
        vtref = state.get("vtref")
        self._vtref_label.setText(f"{vtref:.2f} V".replace(".", ",") if isinstance(vtref, (int, float)) else "--")
        action = tr(JLINK_ACTION_TEXT.get(state.get("action", ""), state.get("action", "")))
        if state.get("busy"):
            last = tr("{action} läuft …", action=action)
        elif "ok" in state:
            mark = "✓" if state.get("ok") else "✕"
            last = f"{mark} {state.get('time', '')} {action}" + (f": {state['message']}" if state.get("message") else "")
        else:
            last = "--"
        self._last_label.setText(last)
        set_tone(self._last_label, "muted" if state.get("busy") or "ok" not in state
                 else "success" if state.get("ok") else "danger")
        path = state.get("last_file", "")
        self._file_label.setText(Path(path).name if path else "--")
        self._file_label.setToolTip(path)
        self._check_button.setToolTip(tr("Mit dem Ziel verbinden: Zielspannung und Kern lesen (der Kern läuft weiter)"))
        self._reset_button.setToolTip(tr("Reset"))
        self._halt_button.setToolTip(tr("Anhalten"))
        self._go_button.setToolTip(tr("Starten"))
        self._flash_button.setToolTip(tr("Firmware-Datei wählen und flashen (danach Reset und Start)"))
        for button in self._buttons:
            button.setEnabled(not state.get("busy"))

    def _on_theme_changed(self, palette: Palette) -> None:
        self._subtitle.setStyleSheet(f"color: {palette.text_muted}; background: transparent;")
        self._button_row.setStyleSheet(_row_stylesheet(palette))
        apply_panel_tint(self, self._color_key)

    def _on_flash_clicked(self) -> None:
        start = self._state.get("last_file", "")
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Firmware-Datei wählen"), start,
            tr("Firmware (*.hex *.srec *.s19 *.mot *.elf *.axf *.out);;Alle Dateien (*)"))
        if path:
            self._request("JLINK_FLASH", path)

    def _request(self, action: str, path: str) -> None:
        if not self._display_only:
            self.action_requested.emit(self._device_id, action, path)

    def set_display_only(self) -> None:
        """Kachel eines Partnergeraets (1.0.1, PI-67 a): Ziel, Zielspannung und letzte Bedienung -- Pruefen,
        Reset, Anhalten, Starten und Flashen nur am Rechner, an dem der J-Link haengt."""
        self._display_only = True
        self._button_row.hide()

    def set_state(self, state: dict) -> None:
        self._state = dict(state)
        self._retranslate()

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
            self.rename_requested.emit("jlink", self._device_id, new_label.strip())

    def capture_state(self) -> dict:
        return {}

    def apply_state(self, state: dict) -> None:
        pass


JLINK_ACTION_TEXT = {
    "JLINK_CHECK": "Verbindung prüfen", "JLINK_FLASH": "Firmware flashen", "JLINK_RESET": "Reset",
    "JLINK_HALT": "Anhalten", "JLINK_GO": "Starten",
}


class HilControlGroup(QGroupBox):
    """Steuersektion fuer den microHIL: Schalter fuer Digitalausgaenge
    (OUT1-8), Relais (REL1-4) und 12V-Ausgaenge (PWR12 1-2), Eingabefelder
    fuer Analogausgaenge (AOUT1-2) sowie eine Strombegrenzung je 12V-Kanal.

    Digitaleingaenge (IN1-8) sind absichtlich NICHT hier -- rein lesend, das
    Dashboard (microhil_panel.MicroHilPanel) zeigt sie bereits an, eine
    zweite Anzeige derselben Werte im Control-Tab waere redundant.

    PWM1-4 (Nutzerfeedback: fehlte hier komplett) wie AOUT als Sollwertfeld
    + Uebernehmen-Button statt als Kanal-Schalter -- kein einfaches Ein/Aus
    wie OUT/Relais/PWR12, sondern ein kontinuierlicher Wert, analog zu den
    AOUT-Feldern oben. Mit OUT1-4 hardwareseitig verriegelt (siehe microhil/
    driver.py: INTERLOCKED_CHANNELS) -- ein gesetzter PWM-Wert > 0 schaltet
    den gleichnamigen Digitalausgang zwangsweise aus; der OUT-Schalter zeigt
    das beim naechsten Poll-Zyklus korrekt an (set_output_states()), ohne
    dass PWM hier extra dagegen verriegelt werden muesste. Deshalb stehen die
    PWM-Zeilen im Formular direkt unter der OUT-Zeile statt bei AOUT (BUGS_
    OFFEN.md #25) -- die Zeilenlabels ("PWM {n} (→ OUT{n})", siehe
    _retranslate) machen den Zusammenhang zusaetzlich textlich klar.

    PWM-Sollwert wird als Prozent (0,0-100,0 %, eine Nachkommastelle)
    eingegeben/angezeigt (BUGS_OFFEN.md #25) -- das Geraeteprotokoll
    (microhil/driver.py: set_pwm()/PWM_MAX_PERMILLE) bleibt bei Promille
    (0-1000), die Umrechnung (`permille = round(percent * 10)`) passiert
    ausschliesslich an der GUI-Grenze beim Absenden (set_pwm-Signal) bzw.
    beim Ablegen in einem Preset (capture_state, siehe dort).

    Kanal-Schalter als einzelne checkable Buttons statt EIN/AUS-Buttonpaaren
    wie bei LoadControlGroup/PsuControlGroup -- bei bis zu 8 Kanaelen (OUT)
    waere ein Buttonpaar pro Kanal deutlich zu hoch. Zwei unterschiedliche
    Auspraegungen je nach Kanalzahl (Absprache, siehe Schalterkatalog-
    Artefakt): OUT1-8 nutzt _digital_out_toggle (LED-Punkt + Nummer, kompakt
    genug fuer 8 Kanaele in einer Zeile), Relais/PWR12 (hoechstens 4 Kanaele)
    nutzen _SegmentedToggle (ausgeschriebenes AUS|EIN) -- dort ist genug
    Platz, und ein uebersehener EIN-Zustand bedeutet echte Spannung am
    Ausgang. Ihr Zustand wird bei jedem Poll-Zyklus mit der echten Hardware synchronisiert
    (siehe set_output_states/set_relay_states/set_pwr12_states, gespeist von
    device_worker.hil_digital_state/hil_relay_state/hil_pwr12_state -- exakt
    dieselben Signale, die auch das Dashboard fuellen) -- anders als beim
    HCS-34xx-Netzteil (kein Software-Ausgang-Ein/Aus, siehe hcs34xx/README.md)
    braucht es hier also KEINEN erzwungenen Sicherheits-Reset beim Verbinden:
    ein bereits eingeschalteter Kanal wird korrekt als "ein" angezeigt statt
    unbemerkt zurueckgesetzt zu werden.

    AOUT-Felder werden NIE vom Geraet zurueckgelesen (kein `AOUT?`-Kommando,
    siehe microhil/driver.py) -- sie zeigen also nur den zuletzt hier selbst
    eingegebenen Sollwert, wie microhil_panel.MicroHilPanel es fuer das
    Dashboard bereits dokumentiert.

    Strombegrenzung (Eingabefeld je 12V-Kanal): microHIL-Firmware kennt
    aktuell (protocol.md) kein Kommando dafuer, nur CURR?/CURRRAW? zum reinen
    Auslesen der Stromsense -- das eigentliche Begrenzen ist geplante
    Firmware-Arbeit (siehe microhil/driver.py: set_current_limit()-Docstring),
    nicht Teil dieser GUI. Das Feld ist bereits vorbereitet (sendet den
    vorgeschlagenen, noch nicht mit der Firmware abgestimmten Befehl
    `ILIM <ch> <mA>`) -- ein Klick auf "Übernehmen" schlaegt bis zur
    entsprechenden Firmware-Aenderung mit `ERR UNKNOWN` fehl, was
    device_worker._guard_hil wie jeden anderen Kommunikationsfehler behandelt
    (Verbindung wird geschlossen, automatischer Wiederverbindungsversuch nach
    RECONNECT_INTERVAL_MS) -- auf dem simulierten Geraet (microhil.mock)
    funktioniert es dagegen bereits."""

    set_output = Signal(str, int, bool)         # device_id, Kanal (1-8), ein
    set_analog_output = Signal(str, int, int)   # device_id, Kanal (1-2), mV
    set_pwm = Signal(str, int, int)             # device_id, Kanal (1-4), Promille
    set_relay = Signal(str, int, bool)          # device_id, Kanal (1-4), ein
    set_pwr12 = Signal(str, int, bool)          # device_id, Kanal (1-2), ein
    set_current_limit = Signal(str, int, int)   # device_id, Kanal (1-2), mA
    panel_color_requested = Signal(str, object)  # device_id, color_key (str | None)
    rename_requested = Signal(str, str, str)  # kind, device_id, new_label

    def __init__(self, device_id: str, label: str) -> None:
        super().__init__()
        self._device_id = device_id
        self._color_key: str | None = None
        self.setTitle(label)

        outer = QVBoxLayout(self)
        self._subtitle = QLabel()
        self._subtitle.setStyleSheet(f"color: {current_palette().text_muted}; background: transparent;")
        self._color_button = PanelColorButton()
        self._color_button.color_selected.connect(self._on_color_selected)
        self._rename_button = IconButton("mdi.pencil-outline", "")
        self._rename_button.clicked.connect(self._on_rename_clicked)
        subtitle_row = QHBoxLayout()
        subtitle_row.addWidget(self._subtitle, 1)
        subtitle_row.addWidget(self._color_button)
        subtitle_row.addWidget(self._rename_button)
        outer.addLayout(subtitle_row)
        ThemeManager.instance().changed.connect(self._on_theme_changed)

        self._form = QFormLayout()
        outer.addLayout(self._form)

        # -- Digitalausgaenge (OUT1-8) --
        self._out_buttons = [_digital_out_toggle(ch) for ch in range(1, OUT_COUNT + 1)]
        for button in self._out_buttons:
            _style_digital_out_toggle(button, False, current_palette())
        for ch, button in enumerate(self._out_buttons, start=1):
            button.toggled.connect(lambda on, c=ch: self.set_output.emit(self._device_id, c, on))
            button.toggled.connect(lambda on, b=button: _style_digital_out_toggle(b, on, current_palette()))
        self._out_row = _row(*self._out_buttons)
        self._form.addRow(" ", self._out_row)
        _detint_label(self._form, self._out_row)

        # -- PWM (PWM1-4) -- Sollwertfeld + Uebernehmen-Button wie AOUT
        # (kontinuierlicher Wert, kein Kanal-Schalter). Direkt unter der
        # OUT-Zeile statt bei AOUT platziert, weil PWM1-4 hardwareseitig mit
        # OUT1-4 verriegelt ist (siehe Klassendocstring, BUGS_OFFEN.md #25).
        # Eingabe/Anzeige in Prozent (0,0-100,0 %); das Geraeteprotokoll
        # bleibt Promille, Umrechnung nur an dieser GUI-Grenze.
        self._pwm_spins: list[SteppedDoubleSpinBox] = []
        self._pwm_rows: list[QWidget] = []
        for ch in range(1, PWM_COUNT + 1):
            spin = SteppedDoubleSpinBox()
            spin.setDecimals(1)
            spin.setRange(0, 100)
            spin.setSuffix(" %")
            spin.setMaximumWidth(120)
            button = IconButton("mdi.check", "")
            button.clicked.connect(
                lambda _, c=ch, s=spin: self.set_pwm.emit(self._device_id, c, round(s.value() * 10))
            )
            row = _row(spin, button)
            self._form.addRow(" ", row)
            _detint_label(self._form, row)
            self._pwm_spins.append(spin)
            self._pwm_rows.append(row)

        # -- Analogausgaenge (AOUT1-2) -- je Kanal ein eigenes Sollwert-Feld
        # + Uebernehmen-Button (kein Massen-"Setzen" wie bei den Schaltern
        # oben: ein Zahlenwert braucht einen expliziten Bestaetigungs-Klick,
        # analog zu PsuControlGroup.voltage/current).
        self._aout_spins: list[SteppedSpinBox] = []
        self._aout_rows: list[QWidget] = []
        for ch in range(1, AOUT_COUNT + 1):
            spin = SteppedSpinBox(small_step=10, large_step=100)
            spin.setRange(0, AOUT_MAX_MV)
            spin.setSuffix(" mV")
            spin.setMaximumWidth(120)
            button = IconButton("mdi.check", "")
            button.clicked.connect(lambda _, c=ch, s=spin: self.set_analog_output.emit(self._device_id, c, s.value()))
            row = _row(spin, button)
            self._form.addRow(" ", row)
            _detint_label(self._form, row)
            self._aout_spins.append(spin)
            self._aout_rows.append(row)

        # -- Relais (REL1-4) -- Segmented AUS|EIN statt blosser Farbfuellung
        # (Absprache, Variante 07 im Schalterkatalog): anders als bei OUT1-8
        # teilen sich hier alle Kanaele EINE Zeile mit einer gemeinsamen
        # Formular-Beschriftung ("Relais:"), der Schalter selbst zeigt keine
        # Kanalnummer -- deshalb je Kanal ein eigenes "REL{n}"-Caption-Label
        # ueber dem Schalter (_segmented_toggle_cell), das PWR12-Aequivalent
        # unten braucht das NICHT (dort hat jeder Kanal ohnehin schon eine
        # eigene Formularzeile mit eigenem Label).
        self._relay_buttons: list[_SegmentedToggle] = []
        relay_cells: list[QWidget] = []
        for ch in range(1, RELAY_COUNT + 1):
            cell, toggle, _caption = _segmented_toggle_cell(f"REL{ch}")
            toggle.toggled.connect(lambda on, c=ch: self.set_relay.emit(self._device_id, c, on))
            self._relay_buttons.append(toggle)
            relay_cells.append(cell)
        self._relay_row = _row(*relay_cells)
        self._form.addRow(" ", self._relay_row)
        _detint_label(self._form, self._relay_row)

        # -- 12V-Ausgaenge (PWR12 1-2) + Strombegrenzung je Kanal --
        # Kanaele mit bekanntem Hardware-Defekt auf DIESEM Board (siehe
        # microhil/driver.py: KNOWN_HARDWARE_DEFECTS/defects_for_device_id,
        # Quelle docs/hardware-notes.md im microHIL-Repo) werden deaktiviert
        # statt scheinbar funktionsfaehig angezeigt -- device_id enthaelt seit
        # device_worker._reconnect_hils bereits die USB-Seriennummer
        # ("hil:<serial>"), identisch mit dem Firmware-seitigen *IDN?-
        # SN=-Feld, es braucht also keine zusaetzliche Geraeteabfrage hier.
        hil_defects = defects_for_device_id(device_id)
        # Segmented AUS|EIN wie bei Relais oben (Absprache, Variante 07) --
        # hier ohne _segmented_toggle_cell/Caption-Label: jeder Kanal hat
        # bereits seine eigene Formularzeile mit eigenem Label
        # ("12V-Ausgang {n}:", siehe _retranslate), eine zusaetzliche
        # Kanalkennung am Schalter selbst waere redundant.
        self._pwr12_buttons: list[_SegmentedToggle] = []
        self._limit_spins: list[SteppedSpinBox] = []
        self._pwr12_rows: list[QWidget] = []
        for ch in range(1, PWR12_COUNT + 1):
            broken = f"pwr12:{ch}" in hil_defects
            toggle = _SegmentedToggle()
            toggle.toggled.connect(lambda on, c=ch: self.set_pwr12.emit(self._device_id, c, on))
            limit_spin = SteppedSpinBox(small_step=10, large_step=100)
            limit_spin.setRange(0, HIL_CURRENT_LIMIT_MAX_MA)
            limit_spin.setSuffix(" mA")
            limit_spin.setMaximumWidth(120)
            limit_button = IconButton("mdi.check", "")
            limit_button.clicked.connect(
                lambda _, c=ch, s=limit_spin: self.set_current_limit.emit(self._device_id, c, s.value())
            )
            if broken:
                defect_tooltip = tr(
                    "Bekannter Hardware-Defekt auf diesem Board (siehe docs/hardware-notes.md "
                    "im microHIL-Repo) -- deaktiviert bis zur Reparatur."
                )
                toggle.setEnabled(False)
                toggle.setToolTip(defect_tooltip)
                limit_spin.setEnabled(False)
                limit_spin.setToolTip(defect_tooltip)
                limit_button.setEnabled(False)
                limit_button.setToolTip(defect_tooltip)
            row = _row(toggle, limit_spin, limit_button)
            self._form.addRow(" ", row)
            _detint_label(self._form, row)
            self._pwr12_buttons.append(toggle)
            self._limit_spins.append(limit_spin)
            self._pwr12_rows.append(row)

        Translator.instance().language_changed.connect(self._retranslate)
        self._retranslate()

    def _retranslate(self) -> None:
        self._subtitle.setText(tr("microHIL"))
        self._color_button.setToolTip(tr("Panel-Farbe wählen…"))
        self._rename_button.setToolTip(tr("Gerät umbenennen"))
        self._form.labelForField(self._out_row).setText(tr("Digitalausgänge:"))
        for i, row in enumerate(self._pwm_rows, start=1):
            self._form.labelForField(row).setText(tr("PWM {n} (→ OUT{n}):", n=i))
        for i, row in enumerate(self._aout_rows, start=1):
            self._form.labelForField(row).setText(tr("Analogausgang {n}:", n=i))
        self._form.labelForField(self._relay_row).setText(tr("Relais:"))
        for i, row in enumerate(self._pwr12_rows, start=1):
            self._form.labelForField(row).setText(tr("12V-Ausgang {n}:", n=i))

    def _on_theme_changed(self, palette: Palette) -> None:
        self._subtitle.setStyleSheet(f"color: {palette.text_muted}; background: transparent;")
        for row in (self._out_row, self._relay_row, *self._aout_rows, *self._pwm_rows, *self._pwr12_rows):
            row.setStyleSheet(_row_stylesheet(palette))
        for button in self._out_buttons:
            _style_digital_out_toggle(button, button.isChecked(), palette)
        for button in (*self._relay_buttons, *self._pwr12_buttons):
            # _SegmentedToggle liest die Palette in seinem eigenen paintEvent
            # jedes Mal frisch (current_palette()) -- ein update() reicht,
            # um mit den neuen Farben neu zu zeichnen.
            button.update()
        apply_panel_tint(self, self._color_key)

    def set_label(self, label: str) -> None:
        self.setTitle(label)

    def _on_color_selected(self, color_key) -> None:
        self.panel_color_requested.emit(self._device_id, color_key)

    def set_panel_color(self, color_key: str | None) -> None:
        self._color_key = color_key
        apply_panel_tint(self, color_key)
        self._color_button.set_current_color(color_key)

    def set_colors_enabled(self, enabled: bool) -> None:
        self._color_button.setVisible(enabled)

    def _on_rename_clicked(self) -> None:
        new_label, ok = QInputDialog.getText(
            self, tr("Gerät umbenennen"), tr("Name:"), text=self.title()
        )
        if ok and new_label.strip():
            self.rename_requested.emit("hil", self._device_id, new_label.strip())

    def _sync_toggles(self, buttons: list[QWidget], states: list[bool], styler=None) -> None:
        pal = current_palette()
        for button, on in zip(buttons, states):
            button.blockSignals(True)
            button.setChecked(on)
            button.blockSignals(False)
            if styler is not None:
                styler(button, on, pal)
            else:
                # _SegmentedToggle braucht keinen externen Styler (siehe
                # _on_theme_changed) -- setChecked() stoesst Qt-intern
                # bereits ein Repaint an, ein zusaetzliches update() stellt
                # das auch bei blockierten Signalen sicher.
                button.update()

    def set_output_states(self, states: list[bool]) -> None:
        self._sync_toggles(self._out_buttons, states, _style_digital_out_toggle)

    def set_relay_states(self, states: list[bool]) -> None:
        self._sync_toggles(self._relay_buttons, states)

    def set_pwr12_states(self, states: list[bool]) -> None:
        self._sync_toggles(self._pwr12_buttons, states)

    def capture_state(self) -> dict:
        """Aktueller Zustand fuer die globale Preset-Leiste (siehe PresetBar)."""
        return {
            "outputs": [b.isChecked() for b in self._out_buttons],
            "analog_out": [s.value() for s in self._aout_spins],
            # Weiterhin in Promille abgelegt (nicht im UI-Prozent des Spins),
            # damit bestehende Presets unveraendert kompatibel bleiben --
            # siehe Klassendocstring/BUGS_OFFEN.md #25.
            "pwm": [round(s.value() * 10) for s in self._pwm_spins],
            "relays": [b.isChecked() for b in self._relay_buttons],
            "pwr12": [b.isChecked() for b in self._pwr12_buttons],
            "current_limits": [s.value() for s in self._limit_spins],
        }

    def apply_state(self, state: dict) -> None:
        """Uebernimmt ein Preset (siehe PresetBar) -- schreibt jeden Wert
        sofort auf die Hardware (Signal-Emits), analog zu
        LoadControlGroup.apply_state. Fehlende/kaputte Eintraege werden
        uebersprungen statt die uebrigen Kanaele zu blockieren."""
        for ch, on in enumerate(state.get("outputs", []), start=1):
            self.set_output.emit(self._device_id, ch, bool(on))
        for ch, mv in enumerate(state.get("analog_out", []), start=1):
            try:
                self.set_analog_output.emit(self._device_id, ch, int(mv))
            except (TypeError, ValueError):
                pass
        for ch, permille in enumerate(state.get("pwm", []), start=1):
            try:
                self.set_pwm.emit(self._device_id, ch, int(permille))
            except (TypeError, ValueError):
                pass
        for ch, on in enumerate(state.get("relays", []), start=1):
            self.set_relay.emit(self._device_id, ch, bool(on))
        for ch, on in enumerate(state.get("pwr12", []), start=1):
            self.set_pwr12.emit(self._device_id, ch, bool(on))
        for ch, ma in enumerate(state.get("current_limits", []), start=1):
            try:
                self.set_current_limit.emit(self._device_id, ch, int(ma))
            except (TypeError, ValueError):
                pass


PRESET_BUTTON_SIZE = QSize(132, 60)
PRESET_SUB_BUTTON_SIZE = QSize(24, 22)
PRESET_SUB_BUTTON_MARGIN = 3
# Touch-Profil: Laden-Flaeche + "⋯"-Knopf. 116 statt 128 px seit der einheitlichen 14-px-Schrift
# (GUI-Review UX-6): sonst bestimmte die Preset-Leiste mit 908 px die Fensterbreite (> 1024 px).
PRESET_TOUCH_SIZE = QSize(116, 60)
PRESET_TOUCH_MORE_WIDTH = 40


class _PresetSlotButton(QWidget):
    """Ein einzelner Preset-Platz: ein grosser, deutlich hervorgehobener
    Haupt-Button (Preset laden) mit den beiden Sub-Buttons Speichern und
    Umbenennen als kleine Ecken-Buttons oben rechts bzw. unten rechts --
    optisch Teil des Haupt-Buttons statt einer eigenen Reihe daneben. Die
    Sub-Buttons sind eigene Kind-Widgets, ueber move()+raise_() auf dem
    Haupt-Button platziert (Qt-Layouts kennen kein Ueberlappen von Kindern
    mit unterschiedlicher Klickfaeche, daher hier bewusst absolute
    Positionierung statt eines Layouts)."""

    load_clicked = Signal()
    save_clicked = Signal()
    rename_clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(PRESET_BUTTON_SIZE)

        self._main_button = QPushButton(self)
        self._main_button.setGeometry(0, 0, PRESET_BUTTON_SIZE.width(), PRESET_BUTTON_SIZE.height())
        self._main_button.clicked.connect(self.load_clicked)

        self._save_button = self._make_sub_button("mdi.content-save-outline")
        self._save_button.move(
            PRESET_BUTTON_SIZE.width() - PRESET_SUB_BUTTON_SIZE.width() - PRESET_SUB_BUTTON_MARGIN,
            PRESET_SUB_BUTTON_MARGIN,
        )
        self._save_button.clicked.connect(self.save_clicked)

        self._rename_button = self._make_sub_button("mdi.pencil-outline")
        self._rename_button.move(
            PRESET_BUTTON_SIZE.width() - PRESET_SUB_BUTTON_SIZE.width() - PRESET_SUB_BUTTON_MARGIN,
            PRESET_BUTTON_SIZE.height() - PRESET_SUB_BUTTON_SIZE.height() - PRESET_SUB_BUTTON_MARGIN,
        )
        self._rename_button.clicked.connect(self.rename_clicked)

        # Touch-Profil: statt der zwei kleinen Eck-Knoepfe (24 x 22 px, fuer Finger zu klein) ein
        # "⋯"-Knopf rechts in voller Hoehe mit Menue Speichern/Umbenennen (set_touch).
        self._more_button = IconButton("mdi.dots-vertical", "")
        self._more_button.setParent(self)
        menu = QMenu(self._more_button)
        self._save_action = menu.addAction("", self.save_clicked)
        self._rename_action = menu.addAction("", self.rename_clicked)
        self._more_button.clicked.connect(
            lambda: menu.exec(self._more_button.mapToGlobal(self._more_button.rect().bottomLeft())))
        self._more_button.hide()
        self._touch = False

    def set_touch(self, on: bool) -> None:
        if on == self._touch:
            return
        self._touch = on
        if on:
            width, height = PRESET_TOUCH_SIZE.width(), PRESET_TOUCH_SIZE.height()
            self.setFixedSize(PRESET_TOUCH_SIZE)
            self._main_button.setGeometry(0, 0, width - PRESET_TOUCH_MORE_WIDTH - 2, height)
            self._more_button.setFixedSize(PRESET_TOUCH_MORE_WIDTH, height)
            self._more_button.move(width - PRESET_TOUCH_MORE_WIDTH, 0)
        else:
            self.setFixedSize(PRESET_BUTTON_SIZE)
            self._main_button.setGeometry(0, 0, PRESET_BUTTON_SIZE.width(), PRESET_BUTTON_SIZE.height())
        self._save_button.setVisible(not on)
        self._rename_button.setVisible(not on)
        self._more_button.setVisible(on)

    def _make_sub_button(self, icon_name: str) -> IconButton:
        button = IconButton(icon_name, "")
        button.setParent(self)
        button.setFixedSize(PRESET_SUB_BUTTON_SIZE)
        button.setIconSize(QSize(14, 14))
        button.raise_()  # ueber dem Haupt-Button, sonst schluckt der die Klicks
        return button

    def set_text(self, text: str) -> None:
        self._main_button.setText(text)

    def set_tooltips(self, load: str, save: str, rename: str) -> None:
        self._main_button.setToolTip(load)
        self._save_button.setToolTip(save)
        self._rename_button.setToolTip(rename)
        self._save_action.setText(save)
        self._rename_action.setText(rename)

    def apply_style(self, pal: Palette) -> None:
        """Haupt-Button dezent hervorgehoben statt im neutralen Standard-
        Button-Look -- ein Preset-Platz ist eine haeufig genutzte
        Schnellzugriffs-Aktion und soll auf einen Blick auffindbar sein.

        Nutzt bewusst denselben abgetoenten Farbton wie die individuellen
        Geraete-Panel-Farben (pal.panel_tints, siehe panel_color.py) statt
        des vollen Akzent-Tons (pal.accent) -- letzterer wirkte zu grell/
        knallig als dauerhafte Flaeche. "blue" ist hier kein Bezug zu einem
        bestimmten Geraet (Presets sind geraeteuebergreifend), sondern nur
        als ruhiger, einheitlicher Ton fuer alle 5 Plaetze gewaehlt. Text in
        pal.text statt pal.surface, da die Panel-Tints (anders als pal.accent)
        bewusst nah an der normalen Oberflaechenhelligkeit liegen -- genau wie
        beim GroupBox-Titel einer getoenten Geraete-Panel bleibt pal.text
        darauf gut lesbar. Ein Rahmen in der Akzentfarbe bei Hover/Pressed
        gibt weiterhin klares Klick-Feedback, ohne die Ruheflaeche zu grell
        zu machen. Die Sub-Buttons bleiben bewusst im normalen IconButton-Look
        (globales Stylesheet), damit sie sich als "kleinere Nebenaktion" vom
        Haupt-Button abheben."""
        tint = pal.panel_tints["blue"]
        # Touch: ohne :focus/:hover, die nach dem Tippen stehen blieben (1.0.6)
        focus_hover = "" if touch_active() else f"""
            QPushButton:focus {{
                border: {METRICS.focus_width}px solid {pal.focus};
            }}
            QPushButton:hover {{
                border: 2px solid {pal.accent};
            }}"""
        self._main_button.setStyleSheet(f"""
            QPushButton {{
                background-color: {tint};
                color: {pal.text};
                border: 1px solid {pal.border};
                border-radius: 8px;
                font-weight: bold;
                padding: 2px 4px;
            }}
            {focus_hover}
            QPushButton:pressed {{
                border: 2px solid {pal.accent_hover};
            }}
        """)


class PresetBar(QWidget):
    """Leiste mit 5 festen, geraeteuebergreifenden Preset-Plaetzen (siehe
    presets.py) ganz oben im Control-Tab.

    Seit 0.20.0 als eigener, abgesetzter Kasten mit Ueberschrift "Presets"
    (Nutzerfeedback: die Knoepfe standen ohne Trennung direkt ueber den
    Geraete-Kacheln und wirkten wie eine weitere Kachelreihe). Eigene Flaeche
    (surface_alt) mit Rahmen, links buendig mit dem Kachelraster darunter
    (gleicher Aussenabstand wie ControlTab._grid_spacing)."""

    load_requested = Signal(int)    # slot index
    save_requested = Signal(int)
    rename_requested = Signal(int)  # slot index

    def __init__(self, presets: PresetStore) -> None:
        super().__init__()
        self._presets = presets
        outer = QHBoxLayout(self)
        self._outer = outer
        self.set_side_margin(12)
        # Vertikal fest: sonst teilt sich die Leiste ueberschuessige Hoehe mit
        # dem Kachel-Scrollbereich und wird zu einem hohen, leeren Kasten.
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._frame = QWidget()
        self._frame.setObjectName("presetBar")
        # Ohne das malt ein einfaches QWidget seinen QSS-Hintergrund nicht
        # (siehe _safety_banner in main_window.py).
        self._frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer.addWidget(self._frame)
        layout = QHBoxLayout(self._frame)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)
        self._slot_layout = layout

        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading_row = QHBoxLayout()
        heading_row.setSpacing(6)
        self._heading_icon = QLabel()
        self._heading_label = QLabel()
        heading_row.addWidget(self._heading_icon)
        heading_row.addWidget(self._heading_label)
        heading_row.addStretch()
        heading.addStretch()
        heading.addLayout(heading_row)
        self._hint_label = QLabel()
        heading.addWidget(self._hint_label)
        heading.addStretch()
        layout.addLayout(heading)
        layout.addSpacing(8)

        self._slot_buttons: list[_PresetSlotButton] = []
        for slot in range(SLOT_COUNT):
            slot_button = _PresetSlotButton()
            slot_button.load_clicked.connect(lambda s=slot: self.load_requested.emit(s))
            slot_button.save_clicked.connect(lambda s=slot: self.save_requested.emit(s))
            slot_button.rename_clicked.connect(lambda s=slot: self.rename_requested.emit(s))
            layout.addWidget(slot_button)
            self._slot_buttons.append(slot_button)
        # Faktor 1: der Rest der Breite geht hierhin, nicht zwischen
        # Ueberschrift und Knoepfe.
        layout.addStretch(1)

        presets.preset_changed.connect(self._refresh_names)
        Translator.instance().language_changed.connect(self._refresh_names)
        ThemeManager.instance().changed.connect(self._on_theme_changed)
        self._on_theme_changed(current_palette())
        self._refresh_names()

    def set_side_margin(self, margin: int) -> None:
        self._outer.setContentsMargins(margin, 12, margin, 0)

    def _on_theme_changed(self, pal: Palette) -> None:
        self._frame.setStyleSheet(
            f"QWidget#presetBar {{ background-color: {pal.surface_alt};"
            f" border: 1px solid {pal.border}; border-radius: 8px; }}"
        )
        self._heading_label.setStyleSheet(f"color: {pal.text}; font-weight: bold; background: transparent;")
        self._hint_label.setStyleSheet(f"color: {pal.text_muted}; background: transparent;")
        self._heading_icon.setStyleSheet("background: transparent;")
        self._heading_icon.setPixmap(qta.icon("mdi.bookmark-multiple-outline", color=pal.text).pixmap(18, 18))
        for button in self._slot_buttons:
            button.apply_style(pal)
        # Touch-Profil (ThemeManager.set_touch meldet sich ebenfalls ueber changed)
        touch = ThemeManager.instance().touch
        for button in self._slot_buttons:
            button.set_touch(touch)
        self._hint_label.setVisible(not touch)   # spart Breite: 1024-px-Bildschirm
        self._slot_layout.setSpacing(6 if touch else 10)

    def _refresh_names(self, *_args) -> None:
        self._heading_label.setText(tr("Presets"))
        self._hint_label.setText(tr("alle Geräte auf einmal"))
        for slot, button in enumerate(self._slot_buttons):
            button.set_text(self._presets.name(slot))
            button.set_tooltips(tr("Preset laden"), tr("Preset speichern"), tr("Preset umbenennen"))


class ControlTab(QWidget):
    """Scrollbar, damit auf kleinen/hochskalierten Bildschirmen nichts unerreichbar wird."""

    # kind ("load"/"psu"), device_id, neu erzeugte Sektion -- fuer die einmalige
    # Verkabelung ihrer Signale mit dem DeviceWorker durch MainWindow.
    section_created = Signal(str, str, QWidget)
    # Herkunft der folgenden Bedienungen fuers Log ("Preset"/"Kachel", PI-15) -> DeviceWorker.set_operation_source
    operation_source = Signal(str)
    panel_color_requested = Signal(str, object)  # device_id, color_key (str | None)
    rename_requested = Signal(str, str, str)  # kind, device_id, new_label
    # J-Link-Kachel (PI-31 a): device_id, Aktion, Datei -> MainWindow -> JLinkService
    jlink_action_requested = Signal(str, str, str)
    # Pruefling-Kachel (FT-1): Befehl, Argumente -> MainWindow -> UdsService
    uds_command_requested = Signal(str, object)
    # XCP-Kachel (FT-10, 0.64.3): Messliste abfragen ja/nein
    restbus_run_requested = Signal(str, bool)   # FT-6: can_id, an/aus
    restbus_open_requested = Signal(str)        # FT-6: can_id
    xcp_polling_requested = Signal(bool)
    # Neue Kachel-Reihenfolge nach einem Drag&Drop im Raster (Liste von
    # device_ids) -- MainWindow verdrahtet das mit Settings.
    # set_control_tile_order(), analog zu dashboard.py: panel_order_changed.
    tile_order_changed = Signal(list)
    # Feste Zellen {device_id: (Zeile, Spalte)} nach einem Drag&Drop (seit
    # 0.20.1) -- MainWindow verdrahtet das mit Settings.set_control_tile_cells.
    tile_cells_changed = Signal(dict)

    def __init__(self, presets: PresetStore) -> None:
        super().__init__()
        self._presets = presets
        # Belegung durch den Verbund-Leitstand (set_lease): Hinweis je Kachel und die dafuer gesperrten Widgets
        self._lease_banners: dict[str, QLabel] = {}
        self._lease_locked: dict[str, list[QWidget]] = {}
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        self._preset_bar = PresetBar(presets)
        self._preset_bar.load_requested.connect(self._on_preset_load)
        self._preset_bar.save_requested.connect(self._on_preset_save)
        self._preset_bar.rename_requested.connect(self._on_preset_rename)
        outer_layout.addWidget(self._preset_bar)

        content = QWidget()
        self._grid_container = content
        self._grid = QGridLayout(content)
        # Fester Abstand zwischen den Kacheln UND zum Rand (wie zuvor bei
        # FlowLayout: gleicher Aussen- wie Innenabstand), da QGridLayout
        # (anders als FlowLayout) seine Aussenraender nicht selbst nullt.
        self._grid_spacing = 12
        self._grid.setSpacing(self._grid_spacing)
        self._grid.setContentsMargins(
            self._grid_spacing, self._grid_spacing, self._grid_spacing, self._grid_spacing
        )
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        self._scroll_area = QScrollArea()
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setWidget(content)
        # Loest bei jeder Breitenaenderung des sichtbaren Ausschnitts einen
        # Umbruch des Rasters aus (siehe eventFilter/_relayout_grid) -- das
        # Pendant zu FlowLayouts eingebautem Umbruch bei Groessenaenderung,
        # den QGridLayout nicht von sich aus bietet.
        self._scroll_area.viewport().installEventFilter(self)
        outer_layout.addWidget(self._scroll_area)
        # Preset-Kasten buendig mit dem Kachelraster: dessen Rand ist
        # _grid_spacing innerhalb des Scrollbereich-Rahmens.
        self._preset_bar.set_side_margin(self._grid_spacing + self._scroll_area.frameWidth())

        # Platzhalter, solange kein Geraet verbunden ist (siehe
        # _update_empty_tile) -- von Anfang an sichtbar, da beim Start noch
        # keine Sektion existiert.
        self._empty_tile = NoDeviceTile()
        self._grid.addWidget(self._empty_tile, 0, 0)

        self._sections: dict[str, QWidget] = {}
        # device_id -> (max. Spannung, max. Strom) laut GMAX, siehe set_psu_ratings
        self._psu_ratings: dict[str, tuple[float, float]] = {}
        # PI-81 a: Netzteile, die beim Verbinden mit Ausgang EIN vorgefunden wurden (set_psu_found_on)
        self._psu_found_on: dict[str, dict] = {}
        self._section_kind: dict[str, str] = {}
        # Rohe (gespeicherte) Panel-Farbwahl je Geraet -- unabhaengig vom
        # An/Aus-Schalter (siehe set_panel_colors_enabled), damit eine
        # deaktivierte Auswahl beim Wieder-Aktivieren erhalten bleibt.
        self._panel_colors: dict[str, str | None] = {}
        self._colors_enabled = False

        # Kachel-Reihenfolge (device_id-Liste) -- seit 0.20.1 nur noch der
        # Startstand fuer Kacheln ohne feste Zelle (_tile_cells, siehe
        # _relayout_grid/tile_grid.place_tiles).
        self._tile_order: list[str] = []
        # Gewuenschte Reihenfolge (device_id-Liste), die noch nicht (voll-
        # staendig) angewendet werden konnte, weil die betroffenen Geraete
        # beim Aufruf von set_tile_order() noch nicht verbunden waren --
        # wird bei jedem neuen Geraet erneut versucht (siehe on_device_known,
        # exakt das Muster aus dashboard.py: _pending_panel_order).
        self._pending_tile_order: list[str] = []
        # Aktuell angeglichene Basiszellgroesse (0 = noch keine gesetzt) --
        # als Ratsche gefuehrt, analog zu DashboardWidget._panel_width.
        self._cell_width = 0
        self._cell_height = 0
        self._max_cols = 1
        # Touch-Profil: Kacheln in natuerlicher Hoehe statt gleich hoher Rasterzellen (am schmalen
        # Bildschirm standen sonst grosse Leerflaechen in kleinen Kacheln); beim Umschalten die
        # Ratsche zuruecksetzen, damit die Zellen zu den neuen Bedienelement-Groessen passen.
        self._touch_layout = False
        ThemeManager.instance().changed.connect(lambda _pal: QTimer.singleShot(0, self._check_touch_layout))

        # Drag & Drop (Kachel-Reihenfolge im Raster) -- dieselbe Technik wie
        # in dashboard.py (DashboardWidget), nur mit eigenem MIME-Typ
        # (CONTROL_TILE_DRAG_MIME_TYPE) und 2D-Zielzellen-Berechnung statt
        # der dortigen 1D-x-Koordinate.
        content.setAcceptDrops(True)
        content.installEventFilter(self)
        self._drag_device_id: str | None = None
        self._drag_start_pos = None
        # Waehrend eines Drags ausgeblendete Kachel -- wie dashboard.py
        # (_drag_hidden_panel), siehe _start_tile_drag/_preview_tile_drag.
        self._drag_hidden_section: QWidget | None = None
        # Griffpunkt in der gezogenen Kachel (siehe _target_cell).
        self._drag_hotspot = None
        # Feste Zellen je Kachel (seit 0.20.1, siehe tile_grid.place_tiles) und
        # die waehrend eines Drags live vorgeschlagenen Zellen.
        self._tile_cells: dict[str, tuple[int, int]] = {}
        self._drag_preview_cells: dict[str, tuple[int, int]] | None = None
        # Anzahl Zeilen/Spalten mit gesetzter Mindestgroesse (siehe
        # _relayout_grid) -- zum Zuruecksetzen, wenn das Raster schrumpft.
        self._sized_rows = 0
        self._sized_cols = 0
        self._uds_odx = None   # ODX des Pruefings fuer die UDS-Kachel (set_uds_odx)

        # Nach einem Sprachwechsel aendern sich Label-Breiten/-Hoehen -- die
        # Kachelgroessen muessen dann neu angeglichen werden.
        Translator.instance().language_changed.connect(self._relayout_grid)

    def on_device_known(self, kind: str, device_id: str, label: str) -> None:
        section = self._sections.get(device_id)
        if section is not None:
            section.set_label(label)
            # BUGS.md #16: dieser Pfad wird auch beim "Geraetezuordnung
            # loeschen"-Reset fuer weiterhin verbundene Geraete durchlaufen
            # (main_window._on_reset_devices_requested -> on_device_added),
            # im selben Zug wie forget_device() fuer nicht mehr verbundene
            # Geraete -- ohne diesen Aufruf blieb die Sichtbarkeit der
            # "kein Geraet verbunden"-Kachel je nach Reihenfolge veraltet.
            self._update_empty_tile()
            return
        if kind == "load":
            section = LoadControlGroup(device_id, label)
        elif kind == "psu":
            section = PsuControlGroup(device_id, label)
            if device_id in self._psu_ratings:
                section.set_ratings(*self._psu_ratings[device_id])
            if device_id in self._psu_found_on:
                section.set_found_on(self._psu_found_on[device_id])
        elif kind == "hil":
            section = HilControlGroup(device_id, label)
        elif kind == "fg":
            section = FgControlGroup(device_id, label)
            section.tile_size_changed.connect(lambda _d: self._relayout_grid())
        elif kind == "picoscope":
            # Seit 0.20.0 mit eigener Kachel (Name, Farbe, Status), siehe
            # PicoscopeControlGroup -- vorher fiel es hier bewusst heraus.
            section = PicoscopeControlGroup(device_id, label)
        elif kind == "scpiscope":
            section = PicoscopeControlGroup(device_id, label, kind="scpiscope")
        elif kind == "battsim":
            section = BattSimControlGroup(device_id, label)
        elif kind == "jlink":
            section = JLinkControlGroup(device_id, label)
            section.action_requested.connect(self.jlink_action_requested)
        elif kind == "dmm":
            from dmm_tile import DmmControlGroup   # Multimeter (1.0.14)
            section = DmmControlGroup(device_id, label)
        elif kind == "xcp":
            from xcp_tile import XcpControlGroup   # Pruefling XCP (FT-10, 0.64.3)
            section = XcpControlGroup(device_id, label)
            section.polling_requested.connect(self.xcp_polling_requested)
        elif kind == "uds":
            from uds_tile import UdsControlGroup   # Pruefling (FT-1, 0.60.2)
            section = UdsControlGroup(device_id, label)
            section.command_requested.connect(self.uds_command_requested)
            if self._uds_odx is not None:
                section.set_odx(self._uds_odx)
        else:
            section = CanControlGroup(device_id, label)
            section.restbus_run_requested.connect(self.restbus_run_requested)
            section.restbus_open_requested.connect(self.restbus_open_requested)
        # Sofort in den Raster-Container haengen: ohne Eltern wird eine Sektion
        # beim setVisible(True) in _set_online kurz ein eigenes Fenster, und das
        # spaetere addWidget haengt sie um -- was sie wieder versteckt, bis Qt
        # sie verzoegert (queued) erneut zeigt. Lief in diesem Moment schon das
        # naechste _relayout_grid (mehrere Geraete verbinden kurz nacheinander,
        # im Simulationsmodus immer), fiel die Sektion aus dem Raster und lag
        # danach sichtbar, aber ungelayoutet oben links ueber den anderen.
        section.setParent(self._grid_container)
        section.hide()
        section.set_colors_enabled(self._colors_enabled)
        section.panel_color_requested.connect(self.panel_color_requested)
        section.rename_requested.connect(self.rename_requested)
        section.installEventFilter(self)
        self._sections[device_id] = section
        self._section_kind[device_id] = kind
        if device_id not in self._tile_order:
            self._tile_order.append(device_id)
        # Zieht die neue Kachel sofort an die vom Nutzer zuletzt gewaehlte
        # Position, falls fuer dieses Geraet schon eine gespeicherte
        # Reihenfolge vorliegt (siehe set_tile_order) -- sonst bliebe sie
        # einfach am Ende, egal wo sie hingehoert.
        self._apply_pending_tile_order()
        self._relayout_grid()
        self.section_created.emit(kind, device_id, section)

    def forget_device(self, device_id: str) -> None:
        """Entfernt ein Geraet vollstaendig -- fuer den "Geraetezuordnung
        loeschen"-Button (main_window._on_reset_devices_requested) und fuer
        ein einzelnes, in den Einstellungen geloeschtes CAN-Interface
        (main_window._on_can_configs_changed), siehe
        dashboard.DashboardWidget.forget_device fuer die Begruendung. Die
        Sektion ist bei einem getrennten Geraet ohnehin schon versteckt
        (siehe _set_online), wird hier aber zusaetzlich zerstoert statt nur
        unsichtbar zu bleiben."""
        section = self._sections.pop(device_id, None)
        if section is None:
            return
        self._grid.removeWidget(section)
        section.deleteLater()
        self._panel_colors.pop(device_id, None)
        self._section_kind.pop(device_id, None)
        if device_id in self._tile_order:
            self._tile_order.remove(device_id)
        self._relayout_grid()
        self._update_empty_tile()

    def set_panel_color(self, device_id: str, color_key: str | None) -> None:
        self._panel_colors[device_id] = color_key
        section = self._sections.get(device_id)
        if section is not None:
            section.set_panel_color(color_key if self._colors_enabled else None)

    def set_panel_colors_enabled(self, enabled: bool) -> None:
        self._colors_enabled = enabled
        for device_id, section in self._sections.items():
            section.set_panel_color(self._panel_colors.get(device_id) if enabled else None)
            section.set_colors_enabled(enabled)

    def set_drag_allowed(self, allowed: bool) -> None:
        """Touch-Profil: Kacheln nur im Modus "Anordnen" verschiebbar (MainWindow)."""
        self._drag_allowed = allowed

    def scroll_area(self) -> QScrollArea:
        return self._scroll_area

    # -- Partnergeraete (Verbund, partner_devices.py, 0.52.0) ------------------------------

    # Was der Partner nicht fernsteuern laesst (remote_actions.py): in dessen Kachel ausgeblendet
    _REMOTE_HIDDEN = {
        "psu": ("_manual_button", "_ovp_row", "_ocp_row", "_limit_warning"),
        "battsim": ("_limit_row",),
        "hil": ("_pwm_rows", "_pwr12_rows"),
    }

    def section(self, device_id: str):
        return self._sections.get(device_id)

    def set_remote(self, device_id: str, host: str) -> None:
        """Kachel eines Partnergeraets: Symbol hinter dem Titel, nicht fernsteuerbare Bedienelemente
        ausgeblendet. Sonst dieselbe Kachel wie fuer ein eigenes Geraet; Umbenennen und Farbe gehen seit
        0.56.0 an den Besitzer (PI-43 b, MainWindow._on_rename_requested/_on_panel_color_requested)."""
        section = self._sections.get(device_id)
        if section is None:
            return
        from remote_badge import attach
        attach(section, host)
        names = self._REMOTE_HIDDEN.get(self._section_kind.get(device_id, ""), ())
        for name in names:
            found = getattr(section, name, None)
            for widget in (found if isinstance(found, list) else [found]):
                if isinstance(widget, QWidget):
                    _hide_form_row(widget)
        if hasattr(section, "set_limits_unknown"):
            section.set_limits_unknown()
        if hasattr(section, "set_display_only"):   # Oszilloskop, J-Link: nur Anzeige (PI-67 a)
            section.set_display_only()
        self._relayout_grid()

    def set_remote_controllable(self, device_id: str, allowed: bool) -> None:
        """Bedienbar nur, wenn der Partner es erlaubt (Freigabe "Steuern", Fernsteuerung dort an, frei).
        Anzeige-Kacheln (Oszilloskop, J-Link) haben keine Bedienung -- Umbenennen/Farbe bleiben dort an."""
        section = self._sections.get(device_id)
        if section is not None:
            section.setEnabled(allowed or hasattr(section, "set_display_only"))

    # -- Anordnen mit Uebersicht (arrange_overlay.py) ----------------------------------

    def arrange_snapshot(self):
        from arrange_overlay import tile_rects_in
        container = self._scroll_area.widget()
        return container.grab(), tile_rects_in(container, self._sections)

    def arrange_begin(self, device_id: str) -> None:
        """Anordnen-Abbild hebt eine Kachel an: wie _start_tile_drag ausblenden, die Zelle bleibt belegt."""
        section = self._sections.get(device_id)
        if section is None:
            return
        self._set_keeps_space_when_hidden(section, True)
        self._drag_hidden_section = section
        self._drag_preview_cells = None
        section.hide()

    def arrange_preview(self, device_id: str, pos, grab) -> bool:
        """Vorschau wie beim Ziehen am PC (_preview_tile_drag), ohne Animation -- das Abbild nimmt die
        Ansicht danach neu auf und laesst die Kacheln selbst gleiten. True, wenn sich etwas geaendert hat."""
        if device_id not in self._sections:
            return False
        self._drag_hotspot = grab
        cells = self._cells_with_dragged_at(device_id, pos)
        if cells == self._positions(self._placed_ids()):
            return False
        self._drag_preview_cells = cells
        self._relayout_grid()
        self._grid.activate()
        return True

    def arrange_drop(self, device_id: str, pos, grab) -> None:
        """Wie ein Drop beim Ziehen: die zuletzt gezeigte Vorschau gilt; ohne Vorschau Zielzelle aus der
        Ecke des Abbilds (Zeiger minus Griffpunkt)."""
        if device_id not in self._sections:
            return
        if self._drag_hidden_section is None:
            self._drag_preview_cells = None
        self._drag_hotspot = grab
        self._drop_tile(device_id, pos)

    def arrange_cancel(self, _device_id: str) -> None:
        self._finish_tile_drag()
        self._relayout_grid()

    def set_tile_order(self, order: list[str]) -> None:
        """Wendet eine gespeicherte Kachel-Reihenfolge an (siehe settings.py:
        Settings.control_tile_order) -- von MainWindow einmalig beim Start
        aufgerufen, i.d.R. BEVOR die zugehoerigen Geraete ueberhaupt bekannt
        sind (exakt das Muster aus dashboard.DashboardWidget.set_panel_order).
        Noch unbekannte device_ids werden vorgemerkt (siehe
        _pending_tile_order) und ziehen ihre Kachel an die richtige Stelle,
        sobald sie in on_device_known() entsteht."""
        self._pending_tile_order = list(order)
        self._apply_pending_tile_order()
        self._relayout_grid()

    def set_tile_cells(self, cells: dict) -> None:
        """Gespeicherte feste Zellen (Settings.control_tile_cells), einmalig
        beim Start; auch fuer Geraete, die noch nicht verbunden sind."""
        self._tile_cells = {d: (int(r), int(c)) for d, (r, c) in cells.items()}
        self._relayout_grid()

    def _apply_pending_tile_order(self) -> None:
        known = [d for d in self._pending_tile_order if d in self._sections]
        unknown_existing = [d for d in self._tile_order if d not in known]
        self._tile_order = known + unknown_existing

    def _check_touch_layout(self) -> None:
        touch = ThemeManager.instance().touch
        if touch == self._touch_layout:
            return
        self._touch_layout = touch
        self._cell_width = 0
        self._cell_height = 0
        self._relayout_grid()

    def _relayout_grid(self) -> None:
        """Legt alle aktuell VERBUNDENEN Sektionen in ein Raster mit fester
        Basiszellgroesse (siehe TILE_SPANS/TILE_SIZE_BY_KIND). Getrennte
        Geraete werden uebersprungen -- ihre Sektion bleibt versteckt (siehe
        _set_online) und nimmt keinen Platz im Raster ein.

        Seit 0.20.1 mit festen Zellen (_tile_cells, per Drag & Drop gesetzt,
        siehe tile_grid.place_tiles) statt reiner Reihenfolge -- damit bleiben
        auch Luecken erhalten und lassen sich gezielt belegen. Leere Zeilen und
        Spalten innerhalb des belegten Bereichs behalten deshalb die
        Basiszellgroesse (setRow/ColumnMinimum*), sonst fiele eine Luecke in
        sich zusammen und die Kacheln daneben rueckten optisch nach.

        Groesse ist ueber setMinimumSize (nicht setFixedSize) erzwungen,
        analog zur bisherigen _equalize_sections(): eine wachsende OVP/OCP-
        Warnung im Netzteil-Panel darf weiterhin lokal mehr Platz beanspruchen,
        statt abgeschnitten zu werden.
        """
        self._update_empty_tile()
        ids = self._placed_ids()
        if not ids:
            self._size_grid_lines(0, 0)
            return
        spans = {device_id: self._tile_span(device_id) for device_id in ids}

        # Basiszellgroesse: Ratsche ueber alle sichtbaren Sektionen, gewichtet
        # nach Spannweite (siehe cell_size_ratchet) -- stellt sicher, dass
        # z.B. eine "Big"-Kachel (2x2) im Normalfall die deutlich groessere
        # HilControlGroup bequem fasst, ohne dass 2x Zellgroesse kleiner als
        # deren natuerliche sizeHint() ausfaellt.
        # Touch-Profil: Mindestbreite statt Wunschbreite, damit am 1024-px-Bildschirm zwei Spalten passen
        width_sizes = [((self._sections[d].minimumSizeHint() if self._touch_layout else self._sections[d].sizeHint()).width(),
                        spans[d][0]) for d in ids]
        height_sizes = [(self._sections[d].sizeHint().height(), spans[d][1]) for d in ids]
        self._cell_width = cell_size_ratchet(self._cell_width, width_sizes)
        self._cell_height = cell_size_ratchet(self._cell_height, height_sizes)

        unit = self._cell_width + self._grid_spacing
        viewport_width = self._scroll_area.viewport().width()
        self._max_cols = max(1, viewport_width // unit) if unit > 0 else 1

        positions = self._positions(ids)
        for section in self._sections.values():
            self._grid.removeWidget(section)
        for device_id, (row, col) in positions.items():
            section = self._sections[device_id]
            col_span, row_span = spans[device_id]
            if self._touch_layout:
                col_span = min(col_span, self._max_cols)   # breite Kachel nicht breiter als die Spalten
            min_width = col_span * self._cell_width + (col_span - 1) * self._grid_spacing
            min_height = row_span * self._cell_height + (row_span - 1) * self._grid_spacing
            if self._touch_layout:
                min_height = 0   # natuerliche Hoehe, siehe _check_touch_layout
            section.setMinimumSize(min_width, min_height)
            self._grid.addWidget(
                section, row, col, row_span, col_span,
                alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
            )
        rows = max(row + spans[d][1] for d, (row, _col) in positions.items())
        cols = max(col + min(spans[d][0], self._max_cols) for d, (_row, col) in positions.items())
        self._size_grid_lines(rows, cols)

    def _size_grid_lines(self, rows: int, cols: int) -> None:
        for row in range(max(rows, self._sized_rows)):
            self._grid.setRowMinimumHeight(row, self._cell_height if row < rows and not self._touch_layout else 0)
        for col in range(max(cols, self._sized_cols)):
            self._grid.setColumnMinimumWidth(col, self._cell_width if col < cols else 0)
        self._sized_rows, self._sized_cols = rows, cols

    def _placed_ids(self) -> list[str]:
        """Kacheln, die gerade einen Rasterplatz belegen: alle verbundenen (nicht
        versteckten) Sektionen -- plus die gerade gezogene, die fuer die Dauer
        des Drags nur ausgeblendet ist und ihre Zelle behalten soll (siehe
        _start_tile_drag). In _tile_order-Reihenfolge (Startstand fuer Kacheln
        ohne feste Zelle)."""
        return [
            d for d in self._tile_order
            if d in self._sections
            and (not self._sections[d].isHidden() or self._sections[d] is self._drag_hidden_section)
        ]

    def _positions(self, ids: list[str], preview: bool = True) -> dict[str, tuple[int, int]]:
        """Zelle je Kachel: waehrend eines Drags die Vorschau, sonst die festen
        Zellen (siehe tile_grid.place_tiles)."""
        if preview and self._drag_preview_cells is not None:
            fixed = self._drag_preview_cells
        else:
            fixed = self._tile_cells
        spans = {device_id: self._tile_span(device_id) for device_id in ids}
        return place_tiles(ids, spans, self._max_cols, fixed)

    def _tile_span(self, device_id: str) -> tuple[int, int]:
        kind = self._section_kind.get(device_id, "")
        # Kachel kann ihre Groesse selbst bestimmen (Funktionsgenerator mit einem Kanal, 1.0.4)
        own = getattr(self._sections.get(device_id), "tile_size_key", None)
        size_key = own() if own is not None else TILE_SIZE_BY_KIND.get(kind, "mid_v")
        return TILE_SPANS[size_key]

    # -- Drag & Drop (Kachel-Anordnung im Raster) -----------------------------
    # Dieselbe Technik wie in dashboard.py (DashboardWidget), nur mit eigenem
    # MIME-Typ (CONTROL_TILE_DRAG_MIME_TYPE) und 2D-Zielzellen-Berechnung
    # statt der dortigen 1D-x-Koordinate (siehe pack_tiles/tile_grid.py).

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt override)
        if obj is self._scroll_area.viewport():
            if event.type() == QEvent.Type.Resize:
                unit = self._cell_width + self._grid_spacing
                if unit > 0:
                    new_max_cols = max(1, self._scroll_area.viewport().width() // unit)
                    if new_max_cols != self._max_cols:
                        self._relayout_grid()
            return False
        if obj is self._grid_container:
            event_type = event.type()
            if event_type == QEvent.Type.DragEnter:
                if event.mimeData().hasFormat(CONTROL_TILE_DRAG_MIME_TYPE):
                    event.acceptProposedAction()
                    return True
            elif event_type == QEvent.Type.DragMove:
                if event.mimeData().hasFormat(CONTROL_TILE_DRAG_MIME_TYPE):
                    event.acceptProposedAction()
                    dragged_id = bytes(event.mimeData().data(CONTROL_TILE_DRAG_MIME_TYPE)).decode("utf-8")
                    self._preview_tile_drag(dragged_id, event.position())
                    return True
            elif event_type == QEvent.Type.Drop:
                if event.mimeData().hasFormat(CONTROL_TILE_DRAG_MIME_TYPE):
                    dragged_id = bytes(event.mimeData().data(CONTROL_TILE_DRAG_MIME_TYPE)).decode("utf-8")
                    self._drop_tile(dragged_id, event.position())
                    event.acceptProposedAction()
                    return True
            return False
        if obj in self._sections.values():
            self._handle_tile_drag_event(obj, event)
            return False
        return super().eventFilter(obj, event)

    def _device_id_for_section(self, section: QWidget) -> str | None:
        for device_id, candidate in self._sections.items():
            if candidate is section:
                return device_id
        return None

    def _handle_tile_drag_event(self, section: QWidget, event) -> None:
        """Erkennt den Beginn eines Kachel-Drags -- nur wenn der Druckpunkt im
        oberen Rahmentitel-Streifen liegt (siehe PANEL_DRAG_HANDLE_HEIGHT), und
        erst nach QApplication.startDragDistance() Bewegung (Qt-Standard-
        Schwelle, verhindert versehentliches Ziehen bei einem blossen Tipp/
        Klick, wichtig auf dem touchbedienten Kiosk-Display)."""
        event_type = event.type()
        if event_type == QEvent.Type.MouseButtonPress:
            # Touch-Profil: verschieben nur im Modus "Anordnen", sonst ist Ziehen Wischen (set_arrange_mode)
            if (event.button() == Qt.MouseButton.LeftButton and event.position().y() <= PANEL_DRAG_HANDLE_HEIGHT
                    and getattr(self, "_drag_allowed", True)):
                self._drag_device_id = self._device_id_for_section(section)
                self._drag_start_pos = event.position()
            return
        if event_type == QEvent.Type.MouseMove:
            if self._drag_device_id is None or self._drag_start_pos is None:
                return
            if (event.position() - self._drag_start_pos).manhattanLength() < QApplication.startDragDistance():
                return
            device_id = self._drag_device_id
            press_pos = self._drag_start_pos
            self._drag_device_id = None
            self._drag_start_pos = None
            self._start_tile_drag(section, device_id, press_pos)
            return
        if event_type in (QEvent.Type.MouseButtonRelease, QEvent.Type.Leave):
            self._drag_device_id = None
            self._drag_start_pos = None

    def _start_tile_drag(self, section: QWidget, device_id: str, press_pos) -> None:
        """Wie im Dashboard (seit 0.20.0): die echte Kachel wird waehrend des
        Ziehens ausgeblendet, behaelt aber ihre Zelle; die Vorschau zeigt live,
        wo sie landet (_preview_tile_drag), verschobene Kacheln gleiten an ihren
        neuen Platz (_animate_relayout). Seit 0.20.1 ist das Ziel die ZELLE unter
        dem Abbild der Kachel (feste Platzierung), nicht mehr eine Position in
        der Reihenfolge -- sonst blieben Luecken neben grossen Kacheln
        unerreichbar (Nutzer-Screenshot T7)."""
        drag = QDrag(section)
        mime = QMimeData()
        mime.setData(CONTROL_TILE_DRAG_MIME_TYPE, device_id.encode("utf-8"))
        drag.setMimeData(mime)
        drag.setPixmap(make_drag_pixmap(section))
        # Hotspot = urspruenglicher Druckpunkt (relativ zur Sektion): ohne
        # das faellt Qt auf (0, 0) zurueck, die Kachel "springt" beim
        # Drag-Start sichtbar so, dass ihre Ecke statt des gegriffenen Punkts
        # unter dem Cursor/Finger sitzt.
        drag.setHotSpot(press_pos.toPoint())
        self._drag_hotspot = press_pos.toPoint()

        self._set_keeps_space_when_hidden(section, True)
        self._drag_hidden_section = section
        self._drag_preview_cells = None
        section.hide()
        action = drag.exec(Qt.DropAction.MoveAction)
        if action == Qt.DropAction.IgnoreAction:
            # Kein gueltiger Drop (ausserhalb losgelassen, Escape): Kachel
            # zurueck, Anordnung wie vor dem Drag.
            self._finish_tile_drag()
            self._relayout_grid()

    def _finish_tile_drag(self) -> None:
        section = self._drag_hidden_section
        self._drag_hidden_section = None
        self._drag_preview_cells = None
        self._drag_hotspot = None
        if section is not None:
            self._set_keeps_space_when_hidden(section, False)
            section.show()

    @staticmethod
    def _set_keeps_space_when_hidden(section: QWidget, keep: bool) -> None:
        """Siehe dashboard.DashboardWidget._set_keeps_space_when_hidden: ohne
        das zieht QGridLayout die Zelle der ausgeblendeten Kachel zusammen,
        die Luecke waere unsichtbar und die Vorschau flackerte."""
        policy = section.sizePolicy()
        policy.setRetainSizeWhenHidden(keep)
        section.setSizePolicy(policy)

    def _tile_rects(self, positions: dict[str, tuple[int, int]]) -> dict[str, QRect]:
        """Pixel-Rechteck je Kachel aus ihrer Zelle und der festen Basiszelle
        (_cell_width/_cell_height, siehe _relayout_grid) -- nicht aus
        section.geometry(), die waehrend einer Animation eine Zwischenposition
        zeigt, und nicht aus QGridLayout.cellRect(), das direkt nach einem
        Relayout veraltete Zellen lieferte (im Test nachgemessen)."""
        step_x = self._cell_width + self._grid_spacing
        step_y = self._cell_height + self._grid_spacing
        margin = self._grid.contentsMargins()
        rects: dict[str, QRect] = {}
        for device_id, (row, col) in positions.items():
            col_span, row_span = self._tile_span(device_id)
            col_span = min(col_span, self._max_cols)
            if self._touch_layout:
                # Touch: Zeilen in natuerlicher Hoehe -> echte Rastergrenzen statt Vielfache der Basiszelle
                # (sonst landete eine Kachel ab der zweiten Zeile daneben, gemessen 12.11.2026). Die Grenzen
                # kommen aus den Kacheln selbst (_touch_grid_lines), nicht aus QGridLayout.cellRect: das
                # lieferte unter Linux leere Zellen (Hoehe 0), die Kachel landete am Ende (CI 12.11.2026)
                tops, lefts = self._touch_grid_lines()
                top = self._grid_line(tops, row, step_y, margin.top())
                left = self._grid_line(lefts, col, step_x, margin.left())
                bottom = self._grid_line(tops, row + row_span, step_y, margin.top()) - self._grid_spacing
                rects[device_id] = QRect(left, top, col_span * step_x - self._grid_spacing, max(1, bottom - top))
                continue
            rects[device_id] = QRect(
                margin.left() + col * step_x, margin.top() + row * step_y,
                col_span * step_x - self._grid_spacing, row_span * step_y - self._grid_spacing,
            )
        return rects

    def _target_cell(self, dragged_id: str, pos, base: dict[str, tuple[int, int]]) -> tuple[int, int]:
        """Zelle, in der die gezogene Kachel mit ihrer oberen linken Ecke landen
        wuerde. Es zaehlt das schwebende Abbild, nicht der Mauszeiger: wer eine
        Kachel rechts in der Titelzeile greift, legt sie dort ab, wo ihr Abbild
        liegt (Ecke = Zeiger minus Griffpunkt, auf die naechste Zelle gerundet).
        Spalte so begrenzt, dass die Spanne passt; Zeile hoechstens direkt
        unter der bisher untersten Kachel."""
        step_x = self._cell_width + self._grid_spacing
        step_y = self._cell_height + self._grid_spacing
        margin = self._grid.contentsMargins()
        hotspot = self._drag_hotspot
        corner_x = pos.x() - (hotspot.x() if hotspot is not None else 0)
        corner_y = pos.y() - (hotspot.y() if hotspot is not None else 0)
        col_span = min(self._tile_span(dragged_id)[0], self._max_cols)
        if self._touch_layout:
            row, col = self._nearest_grid_cell(corner_x, corner_y)
        else:
            col = round((corner_x - margin.left()) / step_x) if step_x > 0 else 0
            row = round((corner_y - margin.top()) / step_y) if step_y > 0 else 0
        bottoms = [r + self._tile_span(d)[1] for d, (r, _c) in base.items() if d != dragged_id]
        max_row = max(bottoms, default=0)
        return (max(0, min(row, max_row)), max(0, min(col, self._max_cols - col_span)))

    def _touch_grid_lines(self) -> tuple[dict[int, int], dict[int, int]]:
        """Touch-Profil: obere Kante je Zeile und linke Kante je Spalte, abgelesen an den platzierten,
        sichtbaren Kacheln (dieselben Rechtecke wie im Abbild beim Anordnen)."""
        tops: dict[int, int] = {}
        lefts: dict[int, int] = {}
        for device_id, (row, col) in self._positions(self._placed_ids()).items():
            section = self._sections.get(device_id)
            if section is None or section.isHidden():
                continue
            geometry = section.geometry()
            tops[row] = min(tops.get(row, geometry.top()), geometry.top())
            lefts[col] = min(lefts.get(col, geometry.left()), geometry.left())
        return tops, lefts

    @staticmethod
    def _grid_line(known: dict[int, int], index: int, step: int, start: int) -> int:
        """Kante der Zeile/Spalte `index`: abgelesen, sonst zwischen den Nachbarn verteilt bzw. mit der
        Basiszelle fortgesetzt (Zeilen, in denen keine Kachel beginnt; unter der letzten Kachel)."""
        if index in known:
            return known[index]
        below = [i for i in known if i < index]
        above = [i for i in known if i > index]
        if below and above:
            lo, hi = max(below), min(above)
            return round(known[lo] + (known[hi] - known[lo]) * (index - lo) / (hi - lo))
        if below:
            lo = max(below)
            return known[lo] + (index - lo) * max(1, step)
        if above:
            hi = min(above)
            return known[hi] - (hi - index) * max(1, step)
        return start + index * max(1, step)

    def _nearest_grid_cell(self, x: float, y: float) -> tuple[int, int]:
        """Touch-Profil: Zeile/Spalte, deren obere linke Ecke am naechsten an (x, y) liegt (Kanten aus den
        Kacheln, _touch_grid_lines). Unter der letzten Zeile geht es in Schritten der Basiszelle weiter."""
        tops, lefts = self._touch_grid_lines()
        step_y = max(1, self._cell_height + self._grid_spacing)
        step_x = max(1, self._cell_width + self._grid_spacing)
        margin = self._grid.contentsMargins()
        last_row = max(tops, default=0) + 1
        row_tops = [self._grid_line(tops, r, step_y, margin.top()) for r in range(last_row + 1)]
        col_lefts = [self._grid_line(lefts, c, step_x, margin.left()) for c in range(max(1, self._max_cols))]
        row = min(range(len(row_tops)), key=lambda r: (abs(row_tops[r] - y), r))
        if y > row_tops[-1]:
            row = len(row_tops) - 1 + round((y - row_tops[-1]) / step_y)
        col = min(range(len(col_lefts)), key=lambda c: (abs(col_lefts[c] - x), c))
        return row, col

    def _cells_with_dragged_at(self, dragged_id: str, pos) -> dict[str, tuple[int, int]]:
        """Zellen aller platzierten Kacheln, WENN die gezogene jetzt bei `pos`
        (relativ zum Raster-Container) fallen wuerde. Ausgangspunkt ist immer
        die Anordnung VOR dem Drag (nicht die letzte Vorschau), sonst schoeben
        sich Kacheln beim Ueberfahren immer weiter. Die gezogene Kachel bekommt
        ihre Zielzelle mit Vorrang; nur wer dort im Weg liegt, rueckt weiter
        (tile_grid.place_tiles), alle anderen bleiben stehen."""
        ids = self._placed_ids()
        base = self._positions(ids, preview=False)
        target = self._target_cell(dragged_id, pos, base)
        if base.get(dragged_id) == target:
            return base
        fixed = dict(base)
        fixed[dragged_id] = target
        spans = {device_id: self._tile_span(device_id) for device_id in ids}

        def cells_of(device_id: str, row: int, col: int) -> set[tuple[int, int]]:
            col_span, row_span = spans[device_id]
            return {(row + dr, col + dc) for dr in range(row_span) for dc in range(min(col_span, self._max_cols))}

        # Wer nicht im Weg liegt, wird vor den Verdraengten platziert und bleibt
        # damit garantiert stehen -- ein verdraengter Kachel darf nur in freie
        # Zellen ausweichen, nie eine unbeteiligte weiterschieben.
        blocked = cells_of(dragged_id, *target)
        bystanders = sorted(
            (d for d in ids if d != dragged_id and not (cells_of(d, *base[d]) & blocked)),
            key=lambda d: base[d],
        )
        return place_tiles(ids, spans, self._max_cols, fixed, priority=[dragged_id, *bystanders])

    def _preview_tile_drag(self, dragged_id: str, pos) -> None:
        """Waehrend DragMove: Kacheln schon so anordnen, als waere hier
        losgelassen worden. Uebersprungen, wenn sich nichts aendert."""
        if dragged_id not in self._sections:
            return
        cells = self._cells_with_dragged_at(dragged_id, pos)
        if cells == self._positions(self._placed_ids()):
            return
        self._drag_preview_cells = cells
        self._animate_relayout()

    def _animate_relayout(self) -> None:
        """Wie _relayout_grid(), laesst aber verschobene Kacheln kurz an ihren
        neuen Platz gleiten statt zu springen (siehe dashboard._animate_relayout)."""
        old_positions = {s: s.pos() for s in self._sections.values() if s.isVisible()}
        self._relayout_grid()
        self._grid.activate()
        for section, old_pos in old_positions.items():
            new_pos = section.pos()
            if new_pos == old_pos:
                continue
            animation = QPropertyAnimation(section, b"pos", section)
            animation.setDuration(140)
            animation.setStartValue(old_pos)
            animation.setEndValue(new_pos)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)
            animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _drop_tile(self, dragged_id: str, drop_pos) -> None:
        """Uebernimmt die zuletzt VORGESCHAUTE Anordnung, statt aus drop_pos
        neu zu rechnen (sonst springt die Kachel beim Loslassen nochmal, siehe
        dashboard._drop_panel), und speichert die Zellen ALLER platzierten
        Kacheln -- getrennte Geraete behalten ihre zuletzt gespeicherte Zelle."""
        if dragged_id not in self._sections:
            return
        cells = self._drag_preview_cells
        if cells is None:
            cells = self._cells_with_dragged_at(dragged_id, drop_pos)
        self._tile_cells.update(cells)
        # Reihenfolge nachziehen (Lesereihenfolge der Zellen) -- Startstand fuer
        # Kacheln ohne Zelle und fuer aeltere Einstellungen; getrennte Geraete
        # behalten ihren Platz darin.
        placed = sorted(cells, key=lambda d: cells[d])
        placed_iter = iter(placed)
        placed_set = set(placed)
        self._tile_order = [next(placed_iter) if d in placed_set else d for d in self._tile_order]
        self._finish_tile_drag()
        self._relayout_grid()
        self.tile_order_changed.emit(list(self._tile_order))
        self.tile_cells_changed.emit(dict(self._tile_cells))

    def on_label_changed(self, kind: str, device_id: str, label: str) -> None:
        section = self._sections.get(device_id)
        if section is not None:
            section.set_label(label)

    def set_load_online(self, device_id: str, online: bool) -> None:
        self._set_online(device_id, online)

    def set_psu_online(self, device_id: str, online: bool) -> None:
        self._set_online(device_id, online)

    def set_can_online(self, device_id: str, online: bool) -> None:
        self._set_online(device_id, online)

    def set_hil_online(self, device_id: str, online: bool) -> None:
        self._set_online(device_id, online)

    def set_fg_online(self, device_id: str, online: bool) -> None:
        self._set_online(device_id, online)

    def set_picoscope_online(self, device_id: str, online: bool) -> None:
        self._set_online(device_id, online)

    def set_scpiscope_online(self, device_id: str, online: bool) -> None:
        self._set_online(device_id, online)   # Partnerkachel (MainWindow._on_partner_device_online)

    def update_picoscope_state(self, device_id: str, status: str, variant: str, serial: str) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, PicoscopeControlGroup):
            section.set_state(status, variant, serial)

    def update_picoscope_capture(self, device_id: str, capture_id: str, text: str) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, PicoscopeControlGroup):
            section.set_last_capture(text)

    def set_fg_state(self, device_id: str, state: dict) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, FgControlGroup):
            section.set_state(state)

    def set_battsim_online(self, device_id: str, online: bool) -> None:
        self._set_online(device_id, online)

    def set_uds_odx(self, odx) -> None:
        """ODX des Pruefings fuer die Auswahllisten der Kachel (FT-1)."""
        self._uds_odx = odx
        for section in self._sections.values():
            if hasattr(section, "set_odx"):
                section.set_odx(odx)

    def set_uds_state(self, device_id: str, state: dict) -> None:
        section = self._sections.get(device_id)
        if section is not None and hasattr(section, "set_odx"):
            section.set_state(state)

    def set_uds_online(self, device_id: str, online: bool) -> None:
        self._set_online(device_id, online)

    def set_xcp_online(self, device_id: str, online: bool) -> None:
        self._set_online(device_id, online)

    def set_restbus_state(self, device_id: str, state: dict) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, CanControlGroup):
            section.set_restbus_state(state)

    def set_xcp_state(self, device_id: str, state: dict, module: str = "") -> None:
        section = self._sections.get(device_id)
        if section is not None and hasattr(section, "set_values"):
            section.set_module(module)
            section.set_state(state)

    def set_xcp_values(self, device_id: str, payload: dict) -> None:
        section = self._sections.get(device_id)
        if section is not None and hasattr(section, "set_values"):
            section.set_values(payload)

    def set_dmm_online(self, device_id: str, online: bool) -> None:
        self._set_online(device_id, online)

    def set_dmm_state(self, device_id: str, state: dict) -> None:
        section = self._sections.get(device_id)
        if section is not None:
            section.set_state(state)

    def set_jlink_online(self, device_id: str, online: bool) -> None:
        self._set_online(device_id, online)

    def set_jlink_state(self, device_id: str, state: dict) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, JLinkControlGroup):
            section.set_state(state)

    def set_battsim_state(self, device_id: str, state: dict) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, BattSimControlGroup):
            section.set_state(state)

    def on_can_frame(self, device_id: str, arbitration_id: int, data_hex: str, extended: bool, timestamp: float) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, CanControlGroup):
            section.append_frame(arbitration_id, data_hex, extended, timestamp)

    def on_can_signals_decoded(self, device_id: str, arbitration_id: int, decoded) -> None:
        """decoded: can_bus.dbc.DecodedFrame -- nur emittiert, wenn fuer
        dieses Interface eine DBC-Datei hinterlegt ist und diese die
        arbitration_id kennt (siehe device_worker.DeviceWorker.
        can_signals_decoded). Ergaenzt die zuletzt per on_can_frame
        eingetragene Zeile um die decodierten Signalwerte, ersetzt die
        Rohdaten-Spalten dort NICHT (siehe FEATURES.md Punkt 3)."""
        section = self._sections.get(device_id)
        if isinstance(section, CanControlGroup):
            section.append_decoded_signals(arbitration_id, decoded)

    def set_hil_digital_state(self, device_id: str, inputs: list, outputs: list) -> None:
        # Nur outputs relevant -- inputs sind rein lesend und werden bereits
        # im Dashboard angezeigt (siehe HilControlGroup-Docstring).
        section = self._sections.get(device_id)
        if isinstance(section, HilControlGroup):
            section.set_output_states(outputs)

    def set_hil_relay_state(self, device_id: str, relays: list) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, HilControlGroup):
            section.set_relay_states(relays)

    def set_hil_pwr12_state(self, device_id: str, enabled: list, current_ma: list) -> None:
        # current_ma hier ungenutzt -- die Sektion synchronisiert nur
        # den Schaltzustand, die Strommessung zeigt bereits das Dashboard.
        section = self._sections.get(device_id)
        if isinstance(section, HilControlGroup):
            section.set_pwr12_states(enabled)

    def _update_empty_tile(self) -> None:
        # BUGS.md #16 (Root Cause, per Live-Debug in einem QTabWidget mit
        # zweitem Tab bestaetigt): NICHT s.isVisible() verwenden. isVisible()
        # ist NICHT die eigene, explizit gesetzte Sichtbarkeit einer Sektion
        # (das waere hier gewollt) -- Qt liefert dort false, sobald IRGENDEIN
        # Vorfahre im Widget-Baum unsichtbar ist. ControlTab selbst ist aber
        # nur die AKTIVE Seite eines QTabWidget (siehe main_window.py):
        # solange z.B. der SettingsTab angezeigt wird (wo der "Geraetezu-
        # ordnung loeschen"-Button sitzt, der on_device_known/forget_device
        # und damit diese Methode ausloest), ist die ControlTab-Seite selbst
        # unsichtbar -- dann liefert JEDE Sektion isVisible()==False, egal ob
        # sie fuer ein verbundenes Geraet regulaer sichtbar geschaltet wurde.
        # Die Kachel wuerde dadurch faelschlich sichtbar geschaltet und blieb
        # es auch nach dem Zurueckwechseln auf den Control-Tab, waehrend die
        # eigentlich verbundenen Geraete-Sektionen (ihr eigenes Sichtbarkeits-
        # Flag blieb ja unveraendert "sichtbar") ebenfalls wieder erschienen
        # -- genau das gemeldete gleichzeitige Anzeigen beider.
        #
        # isHidden() dagegen spiegelt NUR das eigene, explizit gesetzte
        # hide()/show()-Flag der Sektion wider (siehe Qt-Doku), unabhaengig
        # vom Sichtbarkeitszustand der Vorfahren -- genau das hier benoetigte
        # "ist diese Sektion fuer ihr Geraet als verbunden markiert".
        # Die gerade gezogene Kachel ist nur ausgeblendet, zaehlt also mit.
        self._empty_tile.setVisible(not any(
            not s.isHidden() or s is self._drag_hidden_section for s in self._sections.values()
        ))

    def _set_online(self, device_id: str, online: bool) -> None:
        section = self._sections.get(device_id)
        if section is not None:
            section.setVisible(online)
        self._relayout_grid()

    def set_psu_ratings(self, device_id: str, max_voltage: float, max_current: float) -> None:
        # Auch merken, falls der Abschnitt erst spaeter angelegt wird.
        self._psu_ratings[device_id] = (max_voltage, max_current)
        section = self._sections.get(device_id)
        if isinstance(section, PsuControlGroup):
            section.set_ratings(max_voltage, max_current)

    def set_psu_limits(self, device_id: str, ovp: float, ocp: float) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, PsuControlGroup):
            section.set_limits(ovp, ocp)

    def set_load_input_state(self, device_id: str, on: bool) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, LoadControlGroup):
            section.set_input_state(on)

    def set_load_setpoint(self, device_id: str, mode_code: str, value: float) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, LoadControlGroup):
            section.set_device_setpoint(mode_code, value)

    def set_load_mode(self, device_id: str, function_code: str) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, LoadControlGroup):
            section.set_device_mode(function_code)

    def set_psu_output_state(self, device_id: str, on: bool) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, PsuControlGroup):
            section.set_output_state(on)

    def set_psu_setpoints(self, device_id: str, volts: float, amps: float) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, PsuControlGroup):
            section.set_setpoints(volts, amps)

    def set_psu_manual_state(self, device_id: str, manual: bool) -> None:
        section = self._sections.get(device_id)
        if isinstance(section, PsuControlGroup):
            section.set_manual_state(manual)

    def set_psu_found_on(self, device_id: str, info: object) -> None:
        """PI-81 a: Chip "beim Verbinden EIN" (info = {"voltage", "current"}) bzw. weg (None)."""
        if isinstance(info, dict):
            self._psu_found_on[device_id] = dict(info)
        else:
            self._psu_found_on.pop(device_id, None)
        section = self._sections.get(device_id)
        if isinstance(section, PsuControlGroup):
            section.set_found_on(info if isinstance(info, dict) else None)

    def _on_preset_save(self, slot: int) -> None:
        devices = {
            device_id: section.capture_state()
            for device_id, section in self._sections.items()
            if section.isVisible()
        }
        self._presets.save(slot, devices)

    # -- Belegung durch den Verbund-Leitstand (PI-25 a) ------------------------------

    def set_lease(self, device_id: str, text: str, lock: bool = True) -> None:
        """text: "belegt durch PC · Ablauf" sperrt die Kachel fuer die Bedienung vor Ort und zeigt den
        Hinweis oben in der Kachel; "" hebt die Sperre auf. Der Schalter "Handbedienung" bleibt
        bedienbar (ALLE AUS und Sicherheitsabschaltung sitzen ohnehin nicht in der Kachel).
        lock=False (Claude per MCP, PI-95 a): nur der Hinweis, die Kachel bleibt bedienbar."""
        section = self._sections.get(device_id)
        if section is None:
            return
        banner = self._lease_banners.get(device_id)
        if text:
            if banner is None:
                banner = QLabel()
                banner.setWordWrap(True)
                set_tone(banner, "warning", strong=True)
                layout = section.layout()
                if isinstance(layout, QBoxLayout):
                    layout.insertWidget(0, banner)
                self._lease_banners[device_id] = banner
            banner.setText("⇄ " + text)
            banner.show()
            if not lock:
                return
            disabled = self._lease_locked.setdefault(device_id, [])
            keep = getattr(section, "_manual_button", None)
            # Wird regelmaessig erneut aufgerufen (MainWindow, 250 ms): Zustandsmeldungen eines Geraets
            # koennen Knoepfe der Kachel wieder freischalten -- die Sperre zieht dann nach.
            # findChildren nimmt in PySide6 nur EINE Klasse -- deshalb QWidget und hier filtern
            for widget in section.findChildren(QWidget):
                if not isinstance(widget, (QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit)):
                    continue
                if widget is keep or not widget.isEnabled():
                    continue
                widget.setEnabled(False)
                if widget not in disabled:
                    disabled.append(widget)
            return
        if banner is not None:
            banner.hide()
        for widget in self._lease_locked.pop(device_id, []):
            try:
                widget.setEnabled(True)
            except RuntimeError:
                pass   # Widget inzwischen geloescht
        refresh = getattr(section, "refresh_enabled", None)
        if refresh is not None:
            refresh()   # z. B. Funktionsgenerator: Tastverhaeltnis nur bei Puls (PI-80 a)

    def lease_text(self, device_id: str) -> str:
        """Fuer Pruefungen: angezeigter Belegungshinweis ("" = frei)."""
        banner = self._lease_banners.get(device_id)
        return banner.text() if banner is not None and not banner.isHidden() else ""

    def _on_preset_load(self, slot: int) -> None:
        # Herkunft "Preset" fuer die Bedienungen im Log (PI-15); die Bedienungen und diese Meldung laufen
        # in derselben Reihenfolge ueber die Warteschlange des Worker-Threads.
        self.operation_source.emit("Preset")
        try:
            for device_id, state in self._presets.devices(slot).items():
                section = self._sections.get(device_id)
                if device_id in self._lease_locked:
                    continue   # vom Verbund-Leitstand belegt (PI-25 a): auch kein Preset
                if section is not None and section.isVisible():
                    section.apply_state(state)
        finally:
            self.operation_source.emit("Kachel")

    def _on_preset_rename(self, slot: int) -> None:
        name, ok = QInputDialog.getText(
            self, tr("Preset umbenennen"), tr("Name:"), text=self._presets.name(slot)
        )
        if ok and name.strip():
            self._presets.rename(slot, name.strip())
