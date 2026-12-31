"""Testcase-Tab: zeilenbasierter Editor + Ausfuehrung fuer Testablauf-Schritte.

Jede Zeile beschreibt einen Schritt: Geraet, Aktion, Wert, Dauer (Wartezeit
nach dem Schritt) und ob der Schritt aktiv ist. Die eigentliche Ausfuehrung
uebernimmt ein TestRunner (siehe testcase_runner.py), der ueber
run_requested/stop_requested angesteuert wird.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import qtawesome as qta
from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from block_dialog import SaveBlockDialog
from can_frame_dialog import CanFrameDialog
from check_dialog import CheckDialog
from condition_dialog import ConditionDialog
from monitor_dialog import MonitorDialog, monitor_step
from i18n import Translator, tr
from icons import IconButton, SplitIconButton
import app_logging
import data_store
import scope_steps
import variants
import verbund_ids
from scope_steps import SCOPE_ACTIONS
from testcase_model import NEW_TESTCASE_META
from paths import app_dir
from signal_dialog import SignalDialog
from step_spinbox import SteppedDoubleSpinBox, SteppedSpinBox
from testcase_properties import TestcasePropertiesDialog
from theme import METRICS, Palette, ThemeManager
from touch_run_view import TouchRunView
from theme import current as current_palette
from theme import set_tone
from testcase_model import (
    ABORT_BLOCK_MAX_S,
    abort_block_devices,
    abort_block_steps,
    switched_devices,
    ACTION_VALUE_RANGE,
    ARB_TARGETS,
    BATTSIM_CHECK_FIELD_LABELS,
    DMM_CHECK_FIELD_LABELS,
    DMM_READ_CHECK_FIELD,
    dmm_step_detail,
    BATTSIM_READ_CHECK_FIELD,
    COND_FIELD_UNITS,
    COND_DEVICE_KINDS,
    CONTROL_STEP_LABELS,
    DEVICE_ACTIONS,
    DEVICE_KIND_LABELS,
    HIL_CHANNEL_COUNTS,
    HIL_CHECK_FIELD_LABELS,
    HIL_READ_CHECK_FIELD,
    MEASUREMENT_DEVICE_KINDS,
    PICO_CHECK_FIELD_LABELS,
    PICO_READ_ACTIONS,
    PICO_READ_CHECK_FIELD,
    PICO_VOLTAGE_RANGE_CODES,
    READ_ACTIONS,
    SCOPE_CHECK_FIELD_LABELS,
    SCOPE_READ_CHECK_FIELD,
    STEP_TYPE_ACTION,
    UDS_CHECK_FIELD_LABELS,
    UDS_READ_CHECK_FIELD,
    XCP_CHECK_FIELD_LABELS,
    XCP_READ_CHECK_FIELD,
    VALUELESS_ACTIONS,
    TestStep,
    action_label,
    arb_shape_label,
    arb_summary,
    battsim_step_detail,
    carry_v3_fields,
    check_summary,
    condition_summary,
    confirm_text,
    is_arb_action,
    kind_label,
    RELEASE_KEY_MAX,
    release_key,
    release_summary,
    wait_since_actions,
    wait_since_summary,
    load_block,
    load_device_map,
    load_testcase,
    monitor_summary,
    load_testcase_linked,
    block_path,
    block_ref,
    link_count,
    remap_devices,
    save_block,
    save_steps,
    testcase_payload,
    validate_structure,
)

logger = logging.getLogger(__name__)

# Spaltenindizes der Tabelle (siehe BASE_COLUMNS) -- als benannte Konstanten,
# damit ein spaeteres Einfuegen/Umsortieren von Spalten nicht wieder alle
# verstreuten Literalindizes brechen kann.
COL_NUM, COL_DEVICE, COL_ACTION, COL_VALUE, COL_DURATION, COL_CHECK, COL_ENABLED = range(7)
# Datenrolle der Nummernzelle mit den Format-v3-Feldern eines Schritts (siehe _insert_row)
ROLE_V3_FIELDS = Qt.ItemDataRole.UserRole + 1
ROLE_BREAKPOINT = Qt.ItemDataRole.UserRole + 2   # FT-12: Haltepunkt an dieser Zeile (nur in der Sitzung)

# Kehrwert von PICO_VOLTAGE_RANGE_CODES -- fuer die Lauf-Statuszeile
# (_set_step_status), die aus TestStep.value (Zahlencode) wieder den
# Anzeigenamen des Spannungsbereichs braucht.
_PICO_RANGE_BY_CODE = {code: name for name, code in PICO_VOLTAGE_RANGE_CODES.items()}

# step_type -> welche Spalten eine Kontrollfluss-Zeile tatsaechlich mit einem
# Widget belegt (COL_NUM = Zeilennummer ist immer vorhanden, COL_DEVICE immer
# ein Label; COL_CHECK bleibt bei Kontrollfluss-Zeilen leer -- Pruefungen gibt
# es nur an Aktionsschritten). Nur zur Dokumentation der Zeilenlayouts, siehe
# _build_control_row:
#   loop:            COL_VALUE = Durchlaufzahl-Spinbox,        COL_ENABLED = Aktiv
#   while/if:        COL_VALUE = Bedingungs-Zusammenfassung,   COL_ENABLED = Aktiv (nur "while"/"if"-Zeile selbst)
#   else/end:        keine weiteren Spalten
#   set_var/inc_var: COL_ACTION = Variablenname, COL_VALUE = Wert, COL_DURATION = Dauer, COL_ENABLED = Aktiv
#   wait:            COL_DURATION = Wartezeit,                 COL_ENABLED = Aktiv
#   confirm:         COL_ACTION = Text der Rueckfrage,         COL_ENABLED = Aktiv          (PI-71 a)
#   wait_since:      COL_ACTION = Geraet, COL_VALUE = Aktion, COL_DURATION = Mindestzeit, COL_ENABLED = Aktiv
#   await_release:   COL_ACTION = Kennung,  COL_DURATION = Hoechstzeit,  COL_ENABLED = Aktiv     (PI-74 a)
#   on_abort:        COL_ENABLED = Aktiv (Abbruch-Block, PI-76 a; Inhalt bis zum "Ende" laeuft nur beim Abbruch)
CONTROL_ROW_WITH_CHECKBOX = {"loop", "while", "if", "set_var", "inc_var", "wait", "monitor", "confirm",
                             "wait_since", "await_release", "on_abort"}


class _NoWheelComboBox(QComboBox):
    """QComboBox, die Mausrad-Events ohne Fokus ignoriert statt die Auswahl
    zu aendern -- fuer die Zeilen-Widgets der Testablauf-Tabelle (device_
    combo/action_combo/PicoScope-Kanal-/Bereich-Combo): reines Scrollen der
    Zeilenliste soll nicht versehentlich die Auswahl in einer der vielen
    dicht gepackten Comboboxen pro Zeile verstellen (siehe BUGS_OFFEN.md
    #27, analog zu _SteppedSpinMixin.wheelEvent in step_spinbox.py).
    StrongFocus statt Qt-Default WheelFocus, aus demselben Grund wie dort:
    sonst wuerde Qt beim ersten Mausrad-Event selbst schon den Fokus
    vergeben, bevor hasFocus() unten geprueft wird."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:
        if not self.hasFocus():
            event.ignore()
            return
        super().wheelEvent(event)


def _cond_params_to_step(params: dict) -> TestStep:
    return TestStep(
        cond_source=params["cond_source"],
        cond_device_kind=params["cond_device_kind"],
        cond_device_id=params["cond_device_id"],
        cond_field=params["cond_field"],
        cond_op=params["cond_op"],
        cond_value=params["cond_value"],
        cond_time_ref=params["cond_time_ref"],
        cond_var=params["cond_var"],
        # Nur bei cond_device_kind=="hil" relevant (Kanalindex AIN/IN, siehe
        # condition_dialog.ConditionDialog), Default 1 fuer aeltere, ohne
        # dieses Feld gespeicherte Bedingungen (BUGS_GESCHLOSSEN.md #35).
        hil_channel=params.get("hil_channel", 1),
    )


def _check_params_to_step(params: dict) -> TestStep:
    return TestStep(
        check_enabled=params["enabled"],
        check_field=params["field"],
        check_min=params["min"],
        check_max=params["max"],
        check_abort=params["abort"],
        store_var=params.get("store_var", ""),
    )

# Deutsche Basis-Anzeigenamen (Uebersetzungsschluessel) der Spaltenkoepfe.
# "#" ist sprachunabhaengig.
BASE_COLUMNS = ["#", "Gerät", "Aktion", "Wert", "Dauer (s)", "Prüfung", "Aktiv"]
# Default-Spaltenbreiten (Pixel) fuer die drei Spalten mit fester Breite
# (siehe FIXED_COLUMNS) bei der Standard-Fenstergroesse (1000x700 Hauptfenster
# -> ca. 958px Tabellenbreite). Alle uebrigen Spalten (Geraet/Aktion/Wert/
# Pruefung) teilen sich den verbleibenden Platz gleichmaessig per Stretch-
# Resize-Modus (siehe __init__) -- kein fester Wert noetig/sinnvoll.
# Spalte 0 etwas breiter als eine reine "9"-Ziffer + Klapp-Icon braeuchte --
# Baustein-Unternummern ("4.1", "4.2", ...) sind laenger als einstellige
# Hauptnummern (siehe _renumber_rows).
DEFAULT_COLUMN_WIDTHS = {0: 58, 4: 94, 6: 77}

# Spalten mit fester Breite (Zeilennummer/Dauer/Aktiv) -- bleiben beim
# Skalieren des Hauptfensters unveraendert. Alle anderen Spalten (inkl.
# "Aktion") sind Stretch und teilen sich den Rest gleichmaessig, statt dass
# "Aktion" allein den kompletten uebrigen Platz einnimmt.
FIXED_COLUMNS = {COL_NUM, COL_DURATION, COL_ENABLED}

# Rechtsversatz (Pixel), um den eine Baustein-Mitgliederzeile ALS GANZES
# (die komplette Zeile als grafisches Element, nicht ihr Inhalt innerhalb
# der Zellen) nach rechts verschoben wird -- sichtbare Leerflaeche am
# Zeilenanfang, wie bei hierarchisch untergeordneten Eintraegen. Umgesetzt
# ueber echte Widget-Geometrie (_apply_member_row_shifts) plus einen
# versetzt zeichnenden Delegate fuer die Item-Spalte "#"
# (_NumColumnDelegate) -- Stylesheet-Padding scheidet aus, weil es je nach
# Widget-Typ nur den Inhalt einrueckt statt das Element zu verschieben.
BLOCK_MEMBER_INDENT_PX = 16


class _NumColumnDelegate(QStyledItemDelegate):
    """Zeichnet die Zelle der Spalte "#" einer Baustein-Mitgliederzeile um
    BLOCK_MEMBER_INDENT_PX nach rechts versetzt (Hintergrund UND Nummer) --
    die Spalte ist ein QTableWidgetItem statt eines Zellen-Widgets, ihre
    Darstellung laesst sich daher nur ueber den Delegate verschieben
    (Stylesheet-Padding und fuehrende Leerzeichen im Text bleiben dort
    wirkungslos, per Screenshot-Vergleich verifiziert). Das Gegenstueck fuer
    die Zellen-WIDGETS der uebrigen Spalten ist
    TestcaseTab._apply_member_row_shifts."""

    def __init__(self, indent_for_row, parent=None) -> None:
        super().__init__(parent)
        # Callback statt direkter TestcaseTab-Referenz, damit der Delegate
        # nichts ueber Gruppen/Kopfzeilen wissen muss.
        self._indent_for_row = indent_for_row

    def paint(self, painter, option, index) -> None:  # noqa: N802 (Qt-Override)
        indent = self._indent_for_row(index.row())
        if indent:
            option = QStyleOptionViewItem(option)
            # translated() statt adjusted(): adjusted(indent, 0, 0, 0) zieht
            # nur den linken Rand nach innen und VERKLEINERT die Zelle -- der
            # zentrierte Text wandert dadurch nur um den halben Betrag (per
            # Pixelmessung bestaetigt: 8 statt 16 px) und der Versatz wirkte
            # wie gar keiner. translated() verschiebt die ganze Zelle; was
            # rechts hinausragt, klippt die Tabelle ohnehin an der Zellgrenze.
            option.rect = option.rect.translated(indent, 0)
        super().paint(painter, option, index)


DEFAULT_DIR = app_dir() / "testcases"
# Ablage fuer wiederverwendbare Bausteine (siehe block_dialog.SaveBlockDialog,
# save_block/load_block in testcase_model.py) -- eigenes Verzeichnis statt
# DEFAULT_DIR, da ein Baustein kein vollstaendiger Testablauf ist und beim
# Laden ueber "Testablauf laden…" nicht versehentlich als solcher geoeffnet
# werden soll.
BLOCKS_DIR = app_dir() / "blocks"

BLINK_INTERVAL_MS = 400

# Zeichen, die in Windows-Dateinamen ungueltig sind -- fuer den Default-
# Dateinamen im Speichern-Dialog eines Bausteins (siehe _save_block), dessen
# Name frei eingegeben wird. Der Nutzer kann den vorgeschlagenen Dateinamen im
# QFileDialog jederzeit noch anpassen, dies ist nur eine sinnvolle Vorbelegung.
_INVALID_FILENAME_CHARS = '<>:"/\\|?*'


def _file_digest(path: Path) -> str | None:
    """SHA-256 des Dateiinhalts; None, wenn nicht lesbar (dann keine Konfliktpruefung). Inhalt statt
    Aenderungszeit: auf Netzlaufwerken ist die Zeit zu grob und zwischen Rechnern nicht verlaesslich."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _same_file(a: Path, b: Path) -> bool | None:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return None


def _free_copy_path(path: Path) -> Path:
    """"Ablauf.json" -> "Ablauf (Kopie).json", "Ablauf (Kopie 2).json", ..."""
    for n in range(1, 1000):
        suffix = tr(" (Kopie)") if n == 1 else tr(" (Kopie {n})", n=n)
        candidate = path.with_name(f"{path.stem}{suffix}{path.suffix}")
        if not candidate.exists():
            return candidate
    return path.with_name(f"{path.stem} ({datetime.now():%Y%m%d-%H%M%S}){path.suffix}")


def _sanitize_filename(name: str) -> str:
    cleaned = "".join(" " if c in _INVALID_FILENAME_CHARS else c for c in name).strip()
    return cleaned or "baustein"

# Trennzeichen fuer den itemData-Schluessel des Geraete-Combos (siehe
# _device_key/_parse_device_key). QComboBox.findData() vergleicht userData
# ueber Qt/PySide-QVariant-Konvertierung; bei zusammengesetzten Python-Objekten
# (Tupel) wie zuvor verwendet ist dieser Vergleich in der Praxis nicht
# zuverlaessig (abhaengig davon, wie das Tupel konstruiert wurde, liefert
# findData() teils -1 fuer ein eigentlich vorhandenes, gleiches Tupel). Ein
# einfacher String-Schluessel umgeht das zuverlaessig.
_DEVICE_KEY_SEP = "\x1f"


def _device_key(kind: str, device_id: str) -> str:
    return f"{kind}{_DEVICE_KEY_SEP}{device_id}"


def _parse_device_key(key: str | None) -> tuple[str, str]:
    if not key:
        return "load", ""
    kind, _, device_id = key.partition(_DEVICE_KEY_SEP)
    return kind, device_id


@dataclass
class _BlockGroup:
    """Rein editorseitige Gruppierung eines ueber "Baustein einfügen"
    hinzugefuegten Zeilenbereichs (siehe TestcaseTab._insert_block_from_file)
    -- erlaubt, den Bereich im Editor auf die erste (Kopf-)Zeile einzuklappen.

    Wirkt sich NICHT auf die Testschritt-Daten aus: steps()/Speichern/
    Ausfuehrung kennen keine Gruppen und iterieren immer ueber alle Zeilen,
    auch eingeklappt verborgene. Wird beim Speichern/Laden eines Testablaufs
    nicht mit persistiert -- nur eine Anzeige-Erleichterung fuer die aktuelle
    Editier-Sitzung, siehe TestcaseTab._on_row_inserted/_on_row_removed fuer
    die Nachfuehrung bei Zeilenmutationen.

    start: Zeilenindex der Kopfzeile (immer sichtbar, zeigt den ersten
        Baustein-Schritt normal an -- "nur eine Testschrittzeile" im
        eingeklappten Zustand).
    count: Gesamtzahl Zeilen inkl. Kopfzeile.
    collapsed: True = Zeilen start+1..start+count-1 sind ausgeblendet.
    """

    start: int
    count: int
    name: str
    collapsed: bool = True
    # Verknuepfter Baustein (0.61.2, PI-49 b): Verweis auf die Baustein-Datei (testcase_model.block_ref),
    # "" = Kopie. Verknuepfte Zeilen sind gesperrt; eine Aenderung an der Zeilenzahl loest die Verknuepfung.
    link: str = ""
    # True, sobald sich die Zeilenzahl durch Hinzufuegen/Entfernen einzelner
    # Zeilen INNERHALB des aufgeklappten Bausteins veraendert hat (BUGS.md
    # #22c) -- gesetzt von TestcaseTab._on_row_inserted/_on_row_removed,
    # ausgewertet von _sync_header_overlay ("(modifiziert)"-Zusatz zum Namen).
    modified: bool = False
    # Schwebender Zusammenfassungs-Overlay ueber der Kopfzeile im
    # eingeklappten Zustand (siehe _BlockHeaderOverlay/TestcaseTab.
    # _sync_header_overlay) -- nur waehrend collapsed=True erzeugt/sichtbar,
    # lazy statt beim Einfuegen, siehe dort.
    overlay: _BlockHeaderOverlay | None = None
    # Nicht-interaktive Ueberdeckungen der Spalten "Dauer" (Gesamtdauer des
    # Bausteins) und "Pruefung" (Aggregat-Faerbung, siehe
    # TestcaseTab._sync_duration_overlay/_sync_check_overlay) -- anders als
    # `overlay` oben IMMER sichtbar, solange die Kopfzeile existiert (auch
    # aufgeklappt), da die Kopfzeile diese beiden Spalten dauerhaft als
    # Baustein-Zusammenfassung zeigt statt als editierbares Feld des ersten
    # Baustein-Schritts. Ebenfalls lazy erzeugt.
    duration_overlay: _ReadonlyCellOverlay | None = None
    check_overlay: _ReadonlyCellOverlay | None = None


class _BlockHeaderOverlay(QWidget):
    """Rein visuelle Zusammenfassungsflaeche ueber der Kopfzeile eines
    eingeklappten Bausteins (BUGS.md #18: "Gerät" -> "Baustein", "Aktion" ->
    Bausteinname, "Wert" -> Schrittzahl). Schwebt als Kind von
    QTableWidget.viewport() UEBER den echten Zellen-Widgets in COL_DEVICE/
    COL_ACTION/COL_VALUE der Kopfzeile, ohne sie zu ersetzen -- die echten
    Widgets bleiben unveraendert vorhanden und die alleinige Datenquelle fuer
    steps()/_row_to_step, nur optisch verdeckt. Das haelt diesen rein
    kosmetischen Bug von der Testschritt-Datenhaltung fern, die pro Zeile
    direkt an die Zellen-Widgets gekoppelt ist (siehe _action_row_to_step).

    Ein Klick auf die Flaeche waehlt trotzdem die Kopfzeile aus (wie ein
    Klick auf eine normale Zelle), statt stumm zu verpuffen oder an die
    verdeckten Widgets durchgereicht zu werden (was z.B. ungewollt ein
    Dropdown darunter oeffnen wuerde)."""

    def __init__(self, on_click) -> None:
        super().__init__()
        self._on_click = on_click
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)
        self.device_label = QLabel()
        self.action_label = QLabel()
        self.value_label = QLabel()
        for label in (self.device_label, self.action_label, self.value_label):
            layout.addWidget(label, 1)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt-Override)
        self._on_click()
        super().mousePressEvent(event)


class _ReadonlyCellOverlay(QWidget):
    """Nicht-interaktive Ueberdeckung EINER Zelle der Kopfzeile eines
    Bausteins (Spalte "Dauer" bzw. "Pruefung", siehe TestcaseTab.
    _sync_duration_overlay/_sync_check_overlay). Anders als
    _BlockHeaderOverlay bleibt diese Flaeche auch im aufgeklappten Zustand
    sichtbar -- die Kopfzeile zeigt in diesen beiden Spalten dauerhaft eine
    Baustein-Zusammenfassung (Gesamtdauer bzw. Pruefergebnis-Farbe) statt des
    editierbaren Felds des ersten Baustein-Schritts, das sie verdeckt.

    Ein Klick waehlt wie bei _BlockHeaderOverlay die Kopfzeile aus, statt an
    das verdeckte Widget (Dauer-Spinbox/Pruefungs-Button) durchgereicht zu
    werden."""

    def __init__(self, on_click) -> None:
        super().__init__()
        self._on_click = on_click
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.label)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt-Override)
        self._on_click()
        super().mousePressEvent(event)


class _RowDragHandler(QObject):
    """Zeilen mit der Maus verschieben (1.0.1): an der Spalte "#" greifen, ziehen, loslassen.

    Die Zellen-Widgets machen Qts eingebautes InternalMove unbrauchbar (es verschiebt nur Items). Deshalb
    zeigt der Handler beim Ziehen nur eine Einfuegelinie und fuehrt beim Loslassen die Pfeil-Logik
    (TestcaseTab._move_selected_row) so oft aus, bis die Zeile an der Luecke steht -- Bausteine wandern so
    als Ganzes, fremde Bausteine werden uebersprungen, Mitgliederzeilen bleiben in ihrem Baustein.
    """

    AUTOSCROLL_PX = 24

    def __init__(self, tab: "TestcaseTab", table: QTableWidget) -> None:
        super().__init__(tab)
        self._tab = tab
        self._table = table
        self._press_row = -1
        self._press_pos = None
        self._dragging = False
        self._gap = -1
        self._line = QFrame(table.viewport())
        self._line.setFixedHeight(3)
        self._line.hide()
        self._line.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        table.viewport().installEventFilter(self)

    def is_dragging(self) -> bool:
        return self._dragging

    def gap(self) -> int:
        return self._gap

    def gap_at(self, y: int) -> int:
        """Luecke (Einfuegeindex 0..rowCount) unter der Viewport-Hoehe y; eingeklappte Bausteine zaehlen als
        eine Zeile."""
        table = self._table
        row = table.rowAt(y)
        if row < 0:
            return table.rowCount() if y >= 0 else 0
        rect = table.visualRect(table.model().index(row, COL_NUM))
        if y < rect.center().y():
            return row
        group = self._tab._group_at_header(row)
        if group is not None and group.collapsed:
            return group.start + group.count
        return row + 1

    def _gap_y(self, gap: int) -> int:
        table = self._table
        for row in range(min(gap, table.rowCount() - 1), -1, -1):
            if table.isRowHidden(row):
                continue
            rect = table.visualRect(table.model().index(row, COL_NUM))
            return rect.top() if row >= gap else rect.bottom() + 1
        return 0

    def _show_line(self) -> None:
        self._line.setStyleSheet(f"background: {current_palette().accent}; border: none;")
        self._line.setGeometry(0, self._gap_y(self._gap) - 1, self._table.viewport().width(), 3)
        self._line.show()
        self._line.raise_()

    def _reset(self) -> None:
        self._press_row = -1
        self._press_pos = None
        self._dragging = False
        self._gap = -1
        self._line.hide()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt-Override)
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            index = self._table.indexAt(event.position().toPoint())
            self._reset()
            if index.isValid() and index.column() == COL_NUM and self._table.isEnabled():
                self._press_row = index.row()
                self._press_pos = event.position().toPoint()
            return False
        if kind == QEvent.Type.MouseMove and self._press_row >= 0:
            pos = event.position().toPoint()
            if not self._dragging:
                if (pos - self._press_pos).manhattanLength() < QApplication.startDragDistance():
                    return False
                self._dragging = True
                self._table.selectRow(self._press_row)
                self._table.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            bar = self._table.verticalScrollBar()
            if pos.y() < self.AUTOSCROLL_PX:
                bar.setValue(bar.value() - 1)
            elif pos.y() > self._table.viewport().height() - self.AUTOSCROLL_PX:
                bar.setValue(bar.value() + 1)
            self._gap = self.gap_at(pos.y())
            self._show_line()
            return True
        if kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            if not self._dragging:
                self._reset()
                return False
            row, gap = self._press_row, self._gap
            self._reset()
            self._table.viewport().unsetCursor()
            self._tab.move_row_to_gap(row, gap)
            return True
        return False


class TestcaseTab(QWidget):
    run_requested = Signal()
    # FT-12 (PI-58 a): Debuggen
    pause_requested = Signal()
    resume_requested = Signal(bool)       # True = Einzelschritt
    run_from_requested = Signal(int)      # ab dieser Zeile starten
    variant_changed = Signal(str)   # FT-5: gewaehlte Variante (Name, "" = keine)
    stop_requested = Signal()
    open_report_requested = Signal()
    export_report_pdf_to = Signal(object)  # Path
    notify_requested = Signal(str, str)  # title, message -- siehe main_window._show_notification
    # PI-71 a: Antwort auf die Rueckfrage eines Bestaetigungsschritts (True = Weiter) -> TestRunner.confirm
    confirm_answered = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        # Seite 0: Editor (bisher der ganze Reiter); Seite 1: Ausfuehren-Ansicht fuers
        # Touch-Profil (touch_run_view.py, PI-7 a), umgeschaltet in _check_touch.
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        self._page_stack = QStackedWidget()
        outer_layout.addWidget(self._page_stack)
        self._editor_page = QWidget()
        self._page_stack.addWidget(self._editor_page)
        layout = QVBoxLayout(self._editor_page)

        # Zuletzt geladene/gespeicherte Testablauf-Datei, fuer den Testablauf-
        # Namen im Nachlauf-Report (siehe run_report.py) -- ohne Datei
        # (neu erstellter, ungespeicherter Ablauf) zeigt der Report "Unbenannt".
        self._current_path: Path | None = None
        # Inhalt der Datei beim Laden/Speichern (SHA-256), fuer die Konfliktpruefung (PI-30 a)
        self._file_digest: str | None = None
        # Verbund (set_verbund): eigener Rechnername, Partner, Verbund an
        self._verbund: tuple[str, str, bool] = (app_logging.host_name(), "", False)
        self._report_available = False

        # device_id -> (kind, label) fuer alle in dieser Session bekannten Geraete;
        # gespeist von DeviceRegistry ueber on_device_known()/on_label_changed().
        self._known_devices: dict[str, tuple[str, str]] = {}

        # psu device_id -> (OVP, OCP), gespeist von DeviceWorker.psu_limits ueber
        # on_psu_limits(). Nur fuer Zeilen mit konkret ausgewaehltem Geraet nutzbar
        # (bei "automatisch" steht das Zielgeraet erst zur Laufzeit fest).
        self._psu_limits: dict[str, tuple[float, float]] = {}
        # device_id -> (max. Spannung, max. Strom) laut GMAX. Der Wertebereich der
        # Spinbox ist statisch und gilt fuer die ganze Geraetefamilie; das Maximum
        # des konkret gewaehlten Geraets kommt als Warnung dazu (siehe
        # refresh_value_warning).
        self._psu_ratings: dict[str, tuple[float, float]] = {}

        self._blink_timer = QTimer(self)
        self._blink_timer.timeout.connect(self._toggle_blink)
        self._blink_row = -1
        self._blink_on = False
        self._error_row = -1
        self._selected_row = -1

        # Ein-/ausklappbare Bausteine (siehe _BlockGroup) -- rein editorseitig,
        # unabhaengig von den Testschritt-Daten.
        self._block_groups: list[_BlockGroup] = []

        # Ergebnisse der Pass/Fail-Pruefungen des aktuellen/letzten Laufs:
        # Zeile -> bestanden. "Sticky fail": schlaegt ein Schritt in EINER
        # Schleifeniteration fehl, bleibt die Zeile rot, auch wenn spaetere
        # Iterationen bestehen. Die Zaehler zaehlen dagegen jede Ausfuehrung
        # (ein Pruefschritt in einer 10er-Schleife = 10 Pruefungen).
        self._check_results: dict[int, bool] = {}
        self._checks_total = 0
        self._checks_failed = 0

        # "Bereit"/"Läuft…"/"Fertig"/"Gestoppt" (siehe _set_status) statt
        # eines Fehlertexts -- fuer die Retranslate braucht der aktuelle
        # Status einen stabilen Schluessel statt des schon uebersetzten Texts.
        self._status_key = "Bereit"
        self._status_key_kwargs: dict = {}
        # Anzeige des aktuell aktiven Durchlaufs (innerste laufende
        # Schleife/While, siehe on_iteration_changed) -- bereits uebersetzter
        # Text, der an die "Schritt x/y..."-Statuszeile angehaengt wird.
        self._iteration_text = ""

        # Aus validate_structure() (siehe testcase_model.py), von
        # _revalidate_structure() nach jeder Strukturaenderung neu berechnet;
        # Runner.start() validiert zusaetzlich als Backstop.
        self._structure_ok = True
        self._is_running = False

        button_row = QHBoxLayout()
        self._add_button = SplitIconButton("mdi.plus", "")
        self._remove_button = IconButton("mdi.minus", "")
        self._up_button = IconButton("mdi.arrow-up", "")
        self._down_button = IconButton("mdi.arrow-down", "")
        self._clear_all_button = IconButton("mdi.delete-sweep-outline", "")
        # "Neu" neben "Laden" (Review KN-5, Notiz): ersetzt die Knoepfe im Hinweis "Noch kein Testablauf"
        self._new_button = IconButton("mdi.file-plus-outline", "")
        self._load_button = IconButton("mdi.folder-open-outline", "")
        self._save_button = IconButton("mdi.content-save-outline", "")
        # Getauscht (BUGS.md #19): das Plus-Icon liest sich intuitiv als
        # "Baustein hinzufuegen" (einfuegen), nicht als "speichern" -- der
        # reine Puzzleteil-Umriss ohne Plus passt besser zu "speichern".
        self._block_save_button = IconButton("mdi.puzzle-outline", "")
        self._block_insert_button = IconButton("mdi.puzzle-plus-outline", "")
        self._block_unlink_button = IconButton("mdi.link-variant-off", "")
        self._block_unlink_button.setEnabled(False)
        self._loaded_link_digests: dict = {}
        # Ablauf-Eigenschaften (Format v3 "meta", 0.58.0): Beschreibung, Anforderungen, Quelle/Senke
        self._meta: dict = dict(NEW_TESTCASE_META)   # neue Ablaeufe: "Am Ende ALLE AUS" an (DR-5)
        self._props_button = IconButton("mdi.tune-variant", "")
        # Varianten (FT-5, PI-55 a): Auswahl fuer den naechsten Lauf + Dialog zum Bearbeiten
        self._variant_name = ""
        self._variant_roles: dict[str, str] = {}     # Rolle -> Geraeteart (aus allen Varianten)
        self._variant_vars: list[str] = []
        self._variant_combo = QComboBox()
        self._variant_combo.setMinimumWidth(150)
        self._variant_combo.currentIndexChanged.connect(self._on_variant_selected)
        self._variants_button = IconButton("mdi.tag-multiple-outline", "")
        self._variants_button.clicked.connect(self._edit_variants)
        self._add_menu = QMenu(self._add_button)
        self._action_add_action = self._add_menu.addAction("")
        self._action_add_loop = self._add_menu.addAction("")
        self._action_add_while = self._add_menu.addAction("")
        self._action_add_if = self._add_menu.addAction("")
        self._action_add_monitor = self._add_menu.addAction("")
        self._action_add_else = self._add_menu.addAction("")
        self._action_add_end = self._add_menu.addAction("")
        self._action_add_set_var = self._add_menu.addAction("")
        self._action_add_inc_var = self._add_menu.addAction("")
        self._action_add_wait = self._add_menu.addAction("")
        # PI-71 a: Warten seit einer Aktion, Bestaetigung (Neuanlage mit Netzteil EIN / 10 s als Vorgabe)
        self._action_add_wait_since = self._add_menu.addAction("")
        self._action_add_confirm = self._add_menu.addAction("")
        self._action_add_wait_since.triggered.connect(lambda: self._insert_new_step(TestStep(
            step_type="wait_since", device_kind="psu", action="PSU_OUT_ON", duration=10.0)))
        self._action_add_confirm.triggered.connect(lambda: self._insert_new_step(TestStep(step_type="confirm")))
        # PI-74 a: Warten auf Freigabe durch ein Programm (REST/MCP), Vorgabe 60 s Hoechstzeit
        self._action_add_release = self._add_menu.addAction("")
        self._action_add_release.triggered.connect(lambda: self._insert_new_step(TestStep(
            step_type="await_release", duration=60.0)))
        # PI-76 a: Abbruch-Block (hoechstens einer, am Ende des Ablaufs)
        self._action_add_abort = self._add_menu.addAction("")
        self._action_add_abort.triggered.connect(self._insert_abort_block)
        self._confirm_dialog = None
        self._action_add_action.triggered.connect(lambda: self._insert_new_step(TestStep()))
        self._action_add_loop.triggered.connect(lambda: self._insert_block("loop"))
        self._action_add_while.triggered.connect(lambda: self._insert_block("while"))
        self._action_add_if.triggered.connect(lambda: self._insert_block("if"))
        self._action_add_monitor.triggered.connect(lambda: self._insert_block("monitor"))
        self._action_add_else.triggered.connect(lambda: self._insert_new_step(TestStep(step_type="else")))
        self._action_add_end.triggered.connect(lambda: self._insert_new_step(TestStep(step_type="end")))
        self._action_add_set_var.triggered.connect(lambda: self._insert_new_step(TestStep(step_type="set_var")))
        self._action_add_inc_var.triggered.connect(lambda: self._insert_new_step(TestStep(step_type="inc_var")))
        self._action_add_wait.triggered.connect(lambda: self._insert_new_step(TestStep(step_type="wait")))
        self._add_button.setMenu(self._add_menu)
        self._add_button.clicked.connect(self._add_row_clicked)
        self._remove_button.clicked.connect(self._remove_selected_row)
        self._up_button.clicked.connect(lambda: self._move_selected_row(-1))
        self._down_button.clicked.connect(lambda: self._move_selected_row(1))
        self._clear_all_button.clicked.connect(self._clear_all_rows)
        self._new_button.clicked.connect(self._new_testcase)
        self._load_button.clicked.connect(self._load_from_file)
        self._save_button.clicked.connect(self._save_to_file)
        self._block_save_button.clicked.connect(self._save_block)
        self._block_insert_button.clicked.connect(self._insert_block_from_file)
        self._block_unlink_button.clicked.connect(self._unlink_selected_block)
        self._props_button.clicked.connect(self._edit_properties)
        for button in (
            self._add_button, self._remove_button, self._up_button, self._down_button,
            self._clear_all_button,
        ):
            button_row.addWidget(button)
        button_row.addWidget(self._block_save_button)
        button_row.addWidget(self._block_insert_button)
        button_row.addWidget(self._block_unlink_button)
        button_row.addStretch()
        button_row.addWidget(self._variant_combo)
        button_row.addWidget(self._variants_button)
        button_row.addWidget(self._props_button)
        button_row.addWidget(self._new_button)
        button_row.addWidget(self._load_button)
        button_row.addWidget(self._save_button)
        layout.addLayout(button_row)

        # PI-22 a: Hinweis ueber der leeren Tabelle, solange weder ein Ablauf geladen noch etwas
        # bearbeitet ist. Verschwindet beim Laden, bei jeder Strukturaenderung ueber die Knoepfe und
        # sobald der Fokus in die Tabelle geht (siehe _dismiss_hint/_on_focus_changed).
        self._hint_box = QFrame()
        self._hint_box.setObjectName("testcaseEmptyHint")
        hint_layout = QHBoxLayout(self._hint_box)
        hint_layout.setContentsMargins(14, 10, 14, 10)
        hint_layout.setSpacing(12)
        self._hint_icon = QLabel()
        hint_layout.addWidget(self._hint_icon, 0, Qt.AlignmentFlag.AlignTop)
        hint_text_col = QVBoxLayout()
        hint_text_col.setSpacing(2)
        self._hint_title = QLabel()
        self._hint_text = QLabel()
        self._hint_text.setWordWrap(True)
        self._hint_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        hint_text_col.addWidget(self._hint_title)
        hint_text_col.addWidget(self._hint_text)
        hint_layout.addLayout(hint_text_col, 1)
        # Ohne eigene Knoepfe (Review KN-5): Oeffnen war doppelt zu "Laden", "Neu" steht in der Leiste
        layout.addWidget(self._hint_box)
        self._hint_dismissed = False

        self._table = QTableWidget(0, len(BASE_COLUMNS))
        header = self._table.horizontalHeader()
        # Feste Spalten (FIXED_COLUMNS) bekommen ihre Default-Breite und bleiben
        # beim Skalieren des Fensters unveraendert (Fixed); alle uebrigen
        # Spalten (inkl. "Aktion") sind Stretch und teilen sich den
        # verbleibenden Platz automatisch zu gleichen Teilen -- die initiale
        # Interactive-Breite vor dem Umschalten auf Fixed/Stretch wird
        # zunaechst gesetzt, damit resizeSection() ueberhaupt greift.
        for col in range(len(BASE_COLUMNS)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        for col, width in DEFAULT_COLUMN_WIDTHS.items():
            header.resizeSection(col, width)
        for col in range(len(BASE_COLUMNS)):
            mode = QHeaderView.ResizeMode.Fixed if col in FIXED_COLUMNS else QHeaderView.ResizeMode.Stretch
            header.setSectionResizeMode(col, mode)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._table.itemSelectionChanged.connect(self._on_selection_changed)
        self._table.cellClicked.connect(self._on_table_cell_clicked)
        # Versetzt gezeichnete Spalte "#" fuer Baustein-Mitgliederzeilen
        # (siehe _NumColumnDelegate/BLOCK_MEMBER_INDENT_PX) -- die uebrigen
        # Spalten dieser Zeilen verschiebt _apply_member_row_shifts als echte
        # Widget-Geometrie um denselben Betrag.
        self._num_delegate = _NumColumnDelegate(self._member_indent_for_row, self._table)
        self._table.setItemDelegateForColumn(COL_NUM, self._num_delegate)
        # Baustein-Kopfzeilen-Overlay (siehe _sync_header_overlay) muss bei
        # Spaltenbreiten-Aenderung (Stretch-Spalten beim Fenster-Resize) und
        # beim vertikalen Scrollen neu positioniert werden, da es als freies
        # Kind von viewport() haengt statt als Zellen-Widget mitzuwandern.
        header.sectionResized.connect(lambda *_: self._sync_all_header_overlays())
        self._table.verticalScrollBar().valueChanged.connect(lambda *_: self._sync_all_header_overlays())
        # Beim Scrollen/Spalten-Resize legt QTableWidget die Zellen-Widgets neu
        # aus und verwirft dabei den Rechtsversatz der Mitgliederzeilen -- der
        # Event-Filter faengt das pro Widget ab, diese Sammel-Aufrufe holen
        # zusaetzlich die Zeilen nach, die dabei kein eigenes Move-Event
        # bekommen haben (z.B. gerade erst wieder eingeblendete).
        header.sectionResized.connect(lambda *_: self._apply_member_row_shifts())
        self._table.verticalScrollBar().valueChanged.connect(lambda *_: self._apply_member_row_shifts())
        layout.addWidget(self._table)
        self._row_drag = _RowDragHandler(self, self._table)

        run_row = QHBoxLayout()
        # Nur Symbol wie die uebrige Werkzeugleiste (Review KN-5 b)
        self._run_button = IconButton("mdi.play", "")
        self._stop_button = IconButton("mdi.stop", "")
        self._stop_button.setEnabled(False)
        self._run_button.clicked.connect(self.run_requested.emit)
        self._stop_button.clicked.connect(self._on_stop_clicked)
        self._status_label = QLabel()
        self._status_kind = "info"  # "info" | "success" | "error", siehe _set_status
        self._status_label.setStyleSheet(f"color: {current_palette().text_muted};")
        # Debuggen (FT-12, PI-58 a): Anhalten/Weiter, Einzelschritt, Haltepunkt, ab markierter Zeile starten
        self._pause_button = IconButton("mdi.pause", "")
        self._pause_button.setEnabled(False)
        self._pause_button.clicked.connect(self._on_pause_clicked)
        self._step_button = IconButton("mdi.debug-step-over", "")
        self._step_button.setEnabled(False)
        self._step_button.clicked.connect(lambda: self.resume_requested.emit(True))
        self._break_button = IconButton("mdi.record-circle-outline", "")
        self._break_button.clicked.connect(self._toggle_breakpoint)
        self._run_from_button = IconButton("mdi.play-box-outline", "")
        self._run_from_button.clicked.connect(self._on_run_from_clicked)
        self._paused = False
        run_row.addWidget(self._run_button)
        run_row.addWidget(self._stop_button)
        run_row.addWidget(self._pause_button)
        run_row.addWidget(self._step_button)
        run_row.addWidget(self._break_button)
        run_row.addWidget(self._run_from_button)
        run_row.addWidget(self._status_label)
        run_row.addStretch()
        # PI-79 a: was beim Abbruch abgeschaltet wird (bzw. die Geraete des Abbruch-Blocks), Einzelheiten im Tooltip
        self._abort_chip = QLabel()
        self._abort_chip.setObjectName("abortOffChip")
        self._abort_chip.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        run_row.addWidget(self._abort_chip)

        self._report_button = IconButton("mdi.file-chart-outline", "")
        self._report_button.setEnabled(False)
        self._report_menu = QMenu(self._report_button)
        self._action_report_html = self._report_menu.addAction("")
        self._action_report_pdf = self._report_menu.addAction("")
        self._action_report_html.triggered.connect(self.open_report_requested.emit)
        self._action_report_pdf.triggered.connect(self._pick_pdf_path)
        self._report_button.setMenu(self._report_menu)
        run_row.addWidget(self._report_button)
        layout.addLayout(run_row)
        # Waehrend einer Pause: Variablen und letzte Messwerte (FT-12)
        self._debug_label = QLabel()
        self._debug_label.setWordWrap(True)
        self._debug_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._debug_label.setVisible(False)
        layout.addWidget(self._debug_label)

        ThemeManager.instance().changed.connect(self._on_theme_changed)

        self._run_view = TouchRunView()
        self._page_stack.addWidget(self._run_view)
        self._run_view.file_selected.connect(self._on_run_view_file)
        self._run_view.refresh_requested.connect(self._refresh_run_view_files)
        self._run_view.start_requested.connect(
            lambda: self.run_requested.emit() if self._run_button.isEnabled() else None)
        self._run_view.stop_requested.connect(self._on_stop_clicked)
        self._touch = False
        ThemeManager.instance().changed.connect(lambda _pal: self._check_touch())

        self._add_row_clicked()

        # Bedienungen, die den Ablauf veraendern, blenden den Hinweis aus (nach _add_row_clicked oben,
        # damit die Startzeile ihn nicht gleich wieder verschwinden laesst).
        for button in (self._add_button, self._remove_button, self._up_button, self._down_button,
                       self._clear_all_button, self._block_insert_button):
            button.clicked.connect(self._dismiss_hint)
        self._add_menu.triggered.connect(lambda _action: self._dismiss_hint())
        QApplication.instance().focusChanged.connect(self._on_focus_changed)

        Translator.instance().language_changed.connect(self._retranslate)
        self._retranslate()

    def _retranslate(self) -> None:
        self._table.setHorizontalHeaderLabels([tr(c) if c != "#" else c for c in BASE_COLUMNS])
        self._table.horizontalHeaderItem(COL_NUM).setToolTip(tr("Zeile an der Nummer greifen und verschieben"))
        self._add_button.setToolTip(tr("Zeile hinzufügen"))
        self._remove_button.setToolTip(tr("Zeile entfernen"))
        self._up_button.setToolTip(tr("Nach oben"))
        self._down_button.setToolTip(tr("Nach unten"))
        self._clear_all_button.setToolTip(tr("Alle Zeilen löschen"))
        self._new_button.setToolTip(tr("Neuer Ablauf"))
        self._load_button.setToolTip(tr("Laden…"))
        self._save_button.setToolTip(tr("Speichern…"))
        self._block_save_button.setToolTip(tr("Baustein speichern…"))
        self._block_insert_button.setToolTip(tr("Baustein einfügen…"))
        self._block_unlink_button.setToolTip(tr("Verknüpfung zum Baustein lösen"))
        self._props_button.setToolTip(tr("Eigenschaften des Ablaufs…"))
        self._variants_button.setToolTip(tr("Varianten bearbeiten…"))
        self._variant_combo.setToolTip(tr("Variante für den nächsten Lauf: Rollen → Geräte, Parameter → Werte"))
        if self._variant_combo.count():
            self._variant_combo.setItemText(0, tr("(keine Variante)"))
        self._action_add_action.setText(tr("Aktionsschritt"))
        self._action_add_loop.setText(tr("Schleife (n×) … Ende"))
        self._action_add_while.setText(tr("Solange … Ende"))
        self._action_add_if.setText(tr("Wenn … Ende"))
        self._action_add_monitor.setText(tr("Überwachen … Ende"))
        self._action_add_else.setText(tr("Sonst"))
        self._action_add_end.setText(tr("Ende"))
        self._action_add_set_var.setText(tr("Variable setzen"))
        self._action_add_inc_var.setText(tr("Variable erhöhen"))
        self._action_add_wait.setText(tr("Warten"))
        self._action_add_wait_since.setText(tr("Warten seit Aktion"))
        self._action_add_confirm.setText(tr("Bestätigung"))
        self._action_add_release.setText(tr("Warten auf Freigabe"))
        self._action_add_abort.setText(tr("Abbruch-Block … Ende"))
        self._run_button.setToolTip(tr("Start"))
        self._stop_button.setToolTip(tr("Stop"))
        self._pause_button.setToolTip(tr("Weiter") if getattr(self, "_paused", False) else tr("Anhalten"))
        self._step_button.setToolTip(tr("Einzelschritt"))
        self._break_button.setToolTip(tr("Haltepunkt an der markierten Zeile an/aus"))
        self._run_from_button.setToolTip(tr("Ab der markierten Zeile starten"))
        self._report_button.setToolTip(tr("Report…"))
        self._action_report_html.setText(tr("Report öffnen (HTML)"))
        self._action_report_pdf.setText(tr("Als PDF exportieren…"))
        self._refresh_hint()
        self._set_status(self._status_key, kind=self._status_kind, **self._status_key_kwargs)
        for row in range(self._table.rowCount()):
            self._retranslate_row(row)
        self._revalidate_structure()

    def _retranslate_row(self, row: int) -> None:
        number_item = self._table.item(row, COL_NUM)
        step_type = number_item.data(Qt.ItemDataRole.UserRole) or STEP_TYPE_ACTION
        if step_type != STEP_TYPE_ACTION:
            self._retranslate_control_row(row, step_type)
            return

        device_combo: QComboBox = self._table.cellWidget(row, COL_DEVICE)
        action_combo: QComboBox = self._table.cellWidget(row, COL_ACTION)
        value_stack: QStackedWidget = self._table.cellWidget(row, COL_VALUE)
        arb_page: QWidget = value_stack.widget(1)

        # _populate_device_combo() emits currentIndexChanged unconditionally
        # (siehe dort), was ueber die verkabelten Row-Closures die
        # Aktions-Combo mit ihrem urspruenglichen (bei Zeilenerstellung
        # gesetzten) Default neu befuellen wuerde -- die aktuell ausgewaehlte
        # Aktion vorher sichern und danach explizit wiederherstellen.
        current_action = action_combo.currentData()
        self._populate_device_combo(device_combo, _parse_device_key(device_combo.currentData()))
        self._refresh_actions_for_row(action_combo, device_combo, current_action)
        arb_page._refresh_summary()
        arb_page._arb_button.setToolTip(tr("Signal definieren…"))
        check_page = self._table.cellWidget(row, COL_CHECK)
        check_page._refresh_summary()
        check_page._check_button.setToolTip(tr("Prüfung…"))

    def _retranslate_control_row(self, row: int, step_type: str) -> None:
        label: QLabel = self._table.cellWidget(row, COL_DEVICE)
        if label is not None and step_type != "end":
            label.setText(tr(CONTROL_STEP_LABELS.get(step_type, step_type)))
        elif label is not None and not label.text():
            label.setText(tr("Ende"))  # vorlaeufig, _revalidate_structure ergaenzt den Blocktyp
        if step_type in ("while", "if", "monitor"):
            container = self._table.cellWidget(row, COL_VALUE)
            cond_button = container.findChild(IconButton)
            if cond_button is not None:
                cond_button.setToolTip(tr("Überwachung…") if step_type == "monitor" else tr("Bedingung…"))
            container._refresh_summary()
        if step_type in ("set_var", "inc_var"):
            name_edit: QLineEdit = self._table.cellWidget(row, COL_ACTION)
            if name_edit is not None:
                name_edit.setPlaceholderText(tr("Variablenname"))
        if step_type == "confirm":
            text_edit = self._table.cellWidget(row, COL_ACTION)
            if isinstance(text_edit, QLineEdit):
                text_edit.setPlaceholderText(tr("Text der Rückfrage"))
        if step_type == "await_release":
            key_edit = self._table.cellWidget(row, COL_ACTION)
            if isinstance(key_edit, QLineEdit):
                key_edit.setPlaceholderText(tr("Kennung"))
                key_edit.setToolTip(tr("Kennung, die ein Programm bei der Freigabe angibt (continue_run)"))
            duration_spin = self._table.cellWidget(row, COL_DURATION)
            if duration_spin is not None:
                duration_spin.setToolTip(tr("Höchstzeit bis zur Freigabe; danach scheitert der Schritt"))
        if step_type == "wait_since":
            device_combo = self._table.cellWidget(row, COL_ACTION)
            if isinstance(device_combo, QComboBox):
                device_combo.setToolTip(tr("Gerät, an dem die Aktion zählt"))
                self._populate_device_combo(device_combo, _parse_device_key(device_combo.currentData()))
            action_combo = self._table.cellWidget(row, COL_VALUE)
            if isinstance(action_combo, QComboBox):
                action_combo.setToolTip(tr("Aktion, seit deren letzter Ausführung im Lauf gewartet wird"))
            duration_spin = self._table.cellWidget(row, COL_DURATION)
            if duration_spin is not None:
                duration_spin.setToolTip(tr("Mindestzeit seit der Aktion; kam sie im Lauf noch nicht vor, "
                                            "wird die volle Zeit gewartet"))

    def _on_theme_changed(self, palette: Palette) -> None:
        self._apply_status_style()
        self._refresh_hint()
        # Arbiträrsignal-Zusammenfassung je Zeile (arb_page, Index 1 im
        # value_stack) haengt nicht am ThemeManager-Signal -- Zeilen kommen
        # und gehen (Zeile hinzufuegen/entfernen/verschieben), ein direktes
        # Signal-Connect pro Label wuerde beim Entfernen einer Zeile nicht
        # sauber wieder abgehaengt. Stattdessen hier zentral ueber die aktuell
        # vorhandenen Zeilen iterieren.
        for row in range(self._table.rowCount()):
            value_stack = self._table.cellWidget(row, COL_VALUE)
            if isinstance(value_stack, QStackedWidget):
                arb_page = value_stack.widget(1)
                arb_summary_label = arb_page.findChild(QLabel)
                arb_summary_label.setStyleSheet(f"color: {palette.text_muted}; font-style: italic;")
                refresh = getattr(value_stack.widget(0), "_refresh_limit_warning", None)
                if refresh is not None:
                    refresh()
                check_page = self._table.cellWidget(row, COL_CHECK)
                check_label = getattr(check_page, "_summary_label", None)
                if check_label is not None:
                    check_label.setStyleSheet(f"color: {palette.text_muted}; font-style: italic;")
            elif value_stack is not None:
                # Kontrollfluss-Zeile (while/if-Bedingungscontainer oder
                # loop-Spinbox, siehe _build_control_row) -- kein
                # QStackedWidget, hoechstens eine Zusammenfassungs-Label
                # nachzufaerben.
                summary_label = value_stack.findChild(QLabel)
                if summary_label is not None:
                    summary_label.setStyleSheet(f"color: {palette.text_muted}; font-style: italic;")
            self._apply_row_style(row)

    # -- Statusanzeige ----------------------------------------------------------

    def _report_remapped(self, mapping: dict[str, str], file_devices: dict) -> None:
        """Meldet Geraete, die beim Laden ueber ihren Namen zugeordnet wurden
        (testcase_model.remap_devices, z.B. Datei vom PC auf dem Pi geladen)."""
        if not mapping:
            return
        for old_id, new_id in sorted(mapping.items()):
            logger.info("Testablauf: Geraet %s ueber den Namen '%s' zugeordnet -> %s",
                        old_id, file_devices[old_id].get("label", ""), new_id)
        names = ", ".join(sorted({str(file_devices[old_id].get("label", "")) for old_id in mapping}))
        self._set_status("Geräte über ihren Namen zugeordnet: {names}", names=names)

    def _set_status(self, key: str, kind: str = "info", **kwargs) -> None:
        self._status_key = key
        self._status_key_kwargs = kwargs
        self._status_kind = kind
        self._apply_status_style()
        self._status_label.setText(tr(key, **kwargs))
        if hasattr(self, "_run_view"):
            self._run_view.set_status(self._status_label.text(), kind)

    def _apply_status_style(self) -> None:
        pal = current_palette()
        if self._status_kind == "error":
            self._status_label.setStyleSheet(f"color: {pal.danger}; font-weight: bold;")
        elif self._status_kind == "success":
            self._status_label.setStyleSheet(f"color: {pal.success}; font-weight: bold;")
        else:
            self._status_label.setStyleSheet(f"color: {pal.text_muted};")

    # -- Geraeteregistrierung (von MainWindow/DeviceRegistry gespeist) --------

    def on_device_known(self, kind: str, device_id: str, label: str) -> None:
        self._known_devices[device_id] = (kind, label)
        self._refresh_device_combos()

    def on_label_changed(self, kind: str, device_id: str, label: str) -> None:
        self._known_devices[device_id] = (kind, label)
        self._refresh_device_combos()

    def knows_device(self, device_id: str, kind: str, label: str) -> bool:
        """Ist das Geraet schon so bekannt? (MainWindow meldet Partnergeraete nur bei Aenderung.)"""
        return self._known_devices.get(device_id) == (kind, label)

    def device_label(self, device_id: str) -> str:
        entry = self._known_devices.get(device_id)
        return entry[1] if entry else ""

    def show_message(self, text: str, kind: str = "info") -> None:
        """Meldung in der Statuszeile des Reiters (kind: "info" | "success" | "error")."""
        self._set_status(text, kind)

    def forget_device(self, device_id: str) -> None:
        """Entfernt ein Geraet aus der Geraete-Auswahl der Testablauf-Zeilen
        -- fuer den "Geraetezuordnung loeschen"-Button (main_window.
        _on_reset_devices_requested) und fuer ein einzelnes, in den
        Einstellungen geloeschtes CAN-Interface (main_window.
        _on_can_configs_changed), siehe dashboard.DashboardWidget.
        forget_device fuer die Begruendung. Bereits in
        Testablauf-Zeilen ausgewaehlte device_ids bleiben unveraendert
        gespeichert -- die Combo faellt fuer sie auf den schon bestehenden
        "nicht verbunden"-Fallback zurueck (siehe _populate_device_combo)."""
        if self._known_devices.pop(device_id, None) is not None:
            self._refresh_device_combos()

    def on_psu_ratings(self, device_id: str, max_voltage: float, max_current: float) -> None:
        self._psu_ratings[device_id] = (max_voltage, max_current)

    def on_psu_limits(self, device_id: str, ovp: float, ocp: float) -> None:
        self._psu_limits[device_id] = (ovp, ocp)
        for row in range(self._table.rowCount()):
            value_stack = self._table.cellWidget(row, COL_VALUE)
            if not isinstance(value_stack, QStackedWidget):
                continue  # Kontrollfluss-Zeile -- kein Wert-Feld mit OVP/OCP-Warnung
            value_spin = value_stack.widget(0)
            refresh = getattr(value_spin, "_refresh_limit_warning", None)
            if refresh is not None:
                refresh()

    def _refresh_device_combos(self) -> None:
        for row in range(self._table.rowCount()):
            combo = self._table.cellWidget(row, COL_DEVICE)
            if not isinstance(combo, QComboBox):
                combo = self._table.cellWidget(row, COL_ACTION)   # "Warten seit" (PI-71 a): Geraet in "Aktion"
                if not getattr(combo, "_wait_since_device", False):
                    continue
            self._populate_device_combo(combo, _parse_device_key(combo.currentData()))

    def _condition_device_items(self) -> list[tuple[str, str, str]]:
        """Wie _device_combo_items(), aber als (Anzeigetext, kind, device_id)
        statt eines kodierten Combo-Schluessels -- fuer ConditionDialog, das
        (anders als die Zeilen-Closures hier) keinen Zugriff auf
        testcase_tab._device_key/_parse_device_key haben soll."""
        items = [
            (tr("{kind} (automatisch)", kind=kind_label(kind)), kind, "")
            for kind in COND_DEVICE_KINDS
        ]
        for device_id, (kind, label) in sorted(self._known_devices.items(), key=lambda kv: kv[1][1]):
            if kind not in COND_DEVICE_KINDS:
                continue
            items.append((f"{label} ({kind_label(kind)})", kind, device_id))
        for role, kind in sorted(self._variant_roles.items()):
            if kind in COND_DEVICE_KINDS:
                items.append((f"⟨{role}⟩ ({kind_label(kind)})", kind, variants.role_ref(role)))
        return items

    def _device_combo_items(self) -> list[tuple[str, str]]:
        items = [
            (tr("{kind} (automatisch)", kind=kind_label(kind)), _device_key(kind, ""))
            for kind in DEVICE_KIND_LABELS
        ]
        for device_id, (kind, label) in sorted(self._known_devices.items(), key=lambda kv: kv[1][1]):
            if kind not in DEVICE_ACTIONS:
                # Geraeteart ohne Testablauf-Aktionen -- nicht anbieten
                continue
            items.append((f"{label} ({kind_label(kind)})", _device_key(kind, device_id)))
        for role, kind in sorted(self._variant_roles.items()):
            if kind in DEVICE_ACTIONS:     # FT-5: Rolle statt Geraet, die Variante belegt sie beim Start
                items.append((f"⟨{role}⟩ ({kind_label(kind)})", _device_key(kind, variants.role_ref(role))))
        return items

    def _populate_device_combo(
        self, combo: QComboBox, selected: tuple[str, str] | None
    ) -> None:
        if selected is None:
            selected = ("load", "")
        selected_key = _device_key(*selected)
        combo.blockSignals(True)
        combo.clear()
        for text, key in self._device_combo_items():
            combo.addItem(text, key)
        index = combo.findData(selected_key)
        if index < 0:
            kind, device_id = selected
            if variants.is_role(device_id):
                combo.addItem(tr("⟨{role}⟩ (in keiner Variante)", role=variants.role_name(device_id)), selected_key)
                index = combo.count() - 1
            elif device_id:
                # Aus einer gespeicherten Datei geladenes Geraet, das diese
                # Session noch nicht gesehen hat -- Eintrag beibehalten statt
                # die Auswahl stillschweigend zu verwerfen.
                combo.addItem(tr("{device_id} (nicht verbunden)", device_id=device_id), selected_key)
                index = combo.count() - 1
            else:
                index = max(combo.findData(_device_key(kind, "")), 0)
        combo.setCurrentIndex(index)
        combo.blockSignals(False)
        combo.currentIndexChanged.emit(index)

    def _device_display(self, kind: str, device_id: str) -> str:
        if variants.is_role(device_id):
            return f"⟨{variants.role_name(device_id)}⟩"
        if device_id in self._known_devices:
            return self._known_devices[device_id][1]
        base = kind_label(kind)
        if not device_id:
            return tr("{kind} (automatisch)", kind=base)
        return tr("{kind} ({device_id}, nicht verbunden)", kind=base, device_id=device_id)

    # -- Zeilenverwaltung -----------------------------------------------------

    def _add_row_clicked(self) -> None:
        self._insert_new_step(TestStep())

    def _insert_at_selection(self) -> int:
        """Einfuegeposition fuer einen neuen Schritt: direkt nach der
        markierten Zeile, sonst ans Ende -- so landen neu eingefuegte
        Kontrollfluss-Bloecke da, wo der Nutzer gerade arbeitet, statt immer
        am Tabellenende. Ist die markierte Zeile die Kopfzeile eines
        Bausteins (BUGS.md #20), landet die neue Zeile hinter dem GESAMTEN
        Baustein statt zwischen Kopfzeile und erster Mitgliederzeile -- ein
        Einfuegen "in den Baustein hinein" waere fuer den Nutzer nicht von
        einer regulaeren Folgezeile zu unterscheiden."""
        if self._selected_row >= 0:
            group = self._group_at_header(self._selected_row)
            if group is not None:
                return group.start + group.count
            return self._selected_row + 1
        return self._table.rowCount()

    def _insert_new_step(self, step: TestStep) -> None:
        index = self._insert_at_selection()
        self._insert_row(index, step)
        self._table.selectRow(index)
        self._revalidate_structure()

    def _insert_block(self, kind: str) -> None:
        """Fuegt einen Block-Start (loop/while/if) zusammen mit seinem
        passenden "Ende" als Paar ein, mit leerem Rumpf dazwischen."""
        index = self._insert_at_selection()
        self._insert_row(index, TestStep(step_type=kind))
        self._insert_row(index + 1, TestStep(step_type="end"))
        self._table.selectRow(index)
        self._revalidate_structure()

    def _insert_abort_block(self) -> None:
        """PI-76 a: Abbruch-Block am Ende des Ablaufs anlegen (Netzteil AUS als erster Schritt); gibt es schon
        einen, wird er markiert."""
        for row in range(self._table.rowCount()):
            item = self._table.item(row, COL_NUM)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == "on_abort":
                self._table.selectRow(row)
                self._reveal_row(row)
                return
        index = self._table.rowCount()
        self._insert_row(index, TestStep(step_type="on_abort"))
        self._insert_row(index + 1, TestStep(device_kind="psu", action="PSU_OUT_OFF"))
        self._insert_row(index + 2, TestStep(step_type="end"))
        self._table.selectRow(index + 1)
        self._revalidate_structure()

    def _refresh_actions_for_row(
        self, action_combo: QComboBox, device_combo: QComboBox, current_action: str
    ) -> None:
        kind, _device_id = _parse_device_key(device_combo.currentData())
        action_combo.blockSignals(True)
        action_combo.clear()
        # .get() statt Subscript: kind kann bei einem aus einer gespeicherten
        # Testablauf-Datei geladenen, aktuell unbekannten Geraet (z.B. neuere
        # Geraeteart, oder beschaedigtes device_kind-Feld) nicht in
        # DEVICE_ACTIONS stehen -- die Action-Combo bleibt dann leer statt zu
        # crashen (siehe BUGS_OFFEN.md #29).
        for code in DEVICE_ACTIONS.get(kind, []):
            action_combo.addItem(action_label(kind, code), code)
        index = action_combo.findData(current_action)
        action_combo.setCurrentIndex(max(index, 0))
        action_combo.blockSignals(False)
        action_combo.currentIndexChanged.emit(action_combo.currentIndex())

    def _insert_row(self, row_index: int, step: TestStep) -> None:
        self._table.insertRow(row_index)
        self._on_row_inserted(row_index)
        # Landet die neue Zeile innerhalb einer eingeklappten Gruppe (z.B.
        # "Zeile hinzufügen" bei noch markierter, inzwischen verborgener
        # Zeile eines kollabierten Bausteins), muss sie sofort mit verborgen
        # werden -- sonst waere sie trotz "eingeklappt" sichtbar.
        group = self._group_containing(row_index)
        if group is not None and group.collapsed and row_index != group.start:
            self._table.setRowHidden(row_index, True)

        number_item = QTableWidgetItem()
        number_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        number_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        number_item.setData(Qt.ItemDataRole.UserRole, step.step_type)
        # Format v3: params/requirements/unbekannte Felder haben (noch) keine Eingabefelder in der Zeile
        # und reisen hier mit, damit _row_to_step sie nicht verliert
        number_item.setData(ROLE_V3_FIELDS, carry_v3_fields(TestStep(), step))
        self._table.setItem(row_index, COL_NUM, number_item)

        if step.step_type == STEP_TYPE_ACTION:
            self._build_action_row(row_index, step)
        else:
            self._build_control_row(row_index, step)

        self._renumber_rows()

    def _build_action_row(self, row_index: int, step: TestStep) -> None:
        device_combo = _NoWheelComboBox()
        self._table.setCellWidget(row_index, COL_DEVICE, device_combo)

        action_combo = _NoWheelComboBox()
        self._table.setCellWidget(row_index, COL_ACTION, action_combo)

        value_spin = SteppedDoubleSpinBox()
        value_spin.setDecimals(3)

        arb_page = QWidget()
        arb_layout = QHBoxLayout(arb_page)
        arb_layout.setContentsMargins(2, 0, 2, 0)
        arb_summary_label = QLabel()
        arb_summary_label.setStyleSheet(f"color: {current_palette().text_muted}; font-style: italic;")
        arb_button = IconButton("mdi.sine-wave", tr("Signal definieren…"))
        arb_page._arb_button = arb_button
        arb_layout.addWidget(arb_summary_label, 1)
        arb_layout.addWidget(arb_button)
        arb_page._params = dict(
            shape=step.arb_shape,
            # ARB_TARGETS kennt kein "can" (CAN_SEND ist kein Arbiträrsignal-
            # Ziel, siehe testcase_model.ARB_ACTIONS) -- Fallback-Leerstring
            # hier nur, damit arb_page._params fuer JEDE Geraeteart befuellt
            # werden kann (siehe on_action_changed: Seite bleibt fuer diese
            # Aktion einfach unsichtbar/ungenutzt).
            target=step.arb_target or ARB_TARGETS.get(step.device_kind, [""])[0],
            amplitude=step.arb_amplitude,
            offset=step.arb_offset,
            frequency=step.arb_frequency,
            interval_ms=step.arb_interval_ms,
            duty=step.arb_duty,
        )

        can_page = QWidget()
        can_layout = QHBoxLayout(can_page)
        can_layout.setContentsMargins(2, 0, 2, 0)
        can_summary_label = QLabel()
        can_summary_label.setStyleSheet("font-style: italic;")
        set_tone(can_summary_label, "muted")   # Farbe ueber Theme-Regel, folgt Hell/Dunkel live
        can_button = IconButton("mdi.card-bulleted-outline", tr("CAN-Frame definieren…"))
        can_layout.addWidget(can_summary_label, 1)
        can_layout.addWidget(can_button)
        can_page._params = dict(id=step.can_id, data=step.can_data, extended=step.can_extended)

        # microHIL: Kanalauswahl (siehe testcase_model.HIL_CHANNEL_COUNTS) +
        # eigene Wert-Spinbox statt der normalen `value_spin` -- eine
        # microHIL-Aktion bezieht sich immer auf einen von mehreren
        # gleichartigen Kanaelen (8x OUT, 4x RELAIS, ...), waehrend
        # `value_spin` (Seite 0) bei Last/Netzteil ein einzelnes Geraet ohne
        # Kanalwahl adressiert. Nur bei HIL_AOUT traegt der Schritt
        # ueberhaupt einen Zahlenwert (siehe VALUELESS_ACTIONS) -- die
        # Wert-Spinbox bleibt bei allen anderen HIL-Aktionen einfach
        # deaktiviert, analog zu `value_spin` bei einer valuelosen Aktion.
        hil_page = QWidget()
        hil_layout = QHBoxLayout(hil_page)
        hil_layout.setContentsMargins(2, 0, 2, 0)
        hil_channel_label = QLabel(tr("Kanal"))
        hil_channel_spin = SteppedSpinBox(small_step=1, large_step=1)
        hil_channel_spin.setRange(1, HIL_CHANNEL_COUNTS.get(step.action, 8))
        hil_channel_spin.setValue(max(1, step.hil_channel))
        hil_value_spin = SteppedDoubleSpinBox(small_step=1.0, large_step=50.0)
        if step.device_kind in ("fg", "battsim"):
            # Funktionsgenerator/Batterie-Simulator: Nachkommastellen (0,01 Hz, mV) und ein weiter
            # Rahmen, bevor on_action_changed den Bereich der Aktion setzt --
            # sonst wuerde ein gespeicherter Wert schon beim Laden auf den
            # Vorgabebereich 0..99,99 bzw. auf ganze Zahlen gekuerzt.
            hil_value_spin.setDecimals(3)
            hil_value_spin.setRange(-1e9, 1e9)
        else:
            hil_value_spin.setDecimals(0)
        hil_value_spin.setValue(step.value)
        hil_layout.addWidget(hil_channel_label)
        hil_layout.addWidget(hil_channel_spin)
        hil_layout.addWidget(hil_value_spin, 1)
        hil_page._channel_spin = hil_channel_spin
        hil_page._value_spin = hil_value_spin

        # PicoScope: Kanalauswahl (A/B, ueber denselben generischen
        # Kanal-Slot wie microHIL -- siehe testcase_model.TestStep.
        # hil_channel-Docstring, 1=A/2=B) + Spannungsbereich. Kein
        # value_spin/hil_value_spin-Aequivalent: alle PICO_*-Aktionen sind
        # reine Lese-Aktionen (siehe VALUELESS_ACTIONS), `value` traegt hier
        # stattdessen den Range-Zahlencode (siehe TestStep.value-Docstring).
        picoscope_page = QWidget()
        picoscope_layout = QHBoxLayout(picoscope_page)
        picoscope_layout.setContentsMargins(2, 0, 2, 0)
        picoscope_channel_label = QLabel(tr("Kanal"))
        picoscope_channel_combo = _NoWheelComboBox()
        picoscope_channel_combo.addItem("A", 1)
        picoscope_channel_combo.addItem("B", 2)
        picoscope_channel_combo.setCurrentIndex(1 if step.hil_channel == 2 else 0)
        picoscope_range_label = QLabel(tr("Bereich"))
        picoscope_range_combo = _NoWheelComboBox()
        for range_name, range_code in PICO_VOLTAGE_RANGE_CODES.items():
            picoscope_range_combo.addItem(range_name, range_code)
        range_index = picoscope_range_combo.findData(int(step.value)) if step.value else -1
        picoscope_range_combo.setCurrentIndex(range_index if range_index >= 0 else picoscope_range_combo.findData(7))
        picoscope_layout.addWidget(picoscope_channel_label)
        picoscope_layout.addWidget(picoscope_channel_combo)
        picoscope_layout.addWidget(picoscope_range_label)
        picoscope_layout.addWidget(picoscope_range_combo, 1)
        picoscope_page._channel_combo = picoscope_channel_combo
        picoscope_page._range_combo = picoscope_range_combo

        # J-Link "Firmware flashen" (PI-31 a): Dateiname + Knopf zum Waehlen, voller Pfad im Tooltip
        file_page = QWidget()
        file_layout = QHBoxLayout(file_page)
        file_layout.setContentsMargins(2, 0, 2, 0)
        file_label = QLabel()
        file_button = IconButton("mdi.folder-open-outline", tr("Firmware-Datei wählen…"))
        file_layout.addWidget(file_label, 1)
        file_layout.addWidget(file_button)
        file_page._path = step.file_path
        file_page._label = file_label

        def refresh_file_label() -> None:
            path = file_page._path
            file_label.setText(Path(path).name if path else tr("keine Datei gewählt"))
            file_label.setToolTip(path)
            set_tone(file_label, "muted" if path else "warning")

        def choose_file() -> None:
            start = file_page._path or str(data_store.target_dir("testcases"))
            path_str, _ = QFileDialog.getOpenFileName(
                self, tr("Firmware-Datei wählen"), start,
                tr("Firmware (*.hex *.srec *.s19 *.mot *.elf *.axf *.out);;Alle Dateien (*)"))
            if path_str:
                file_page._path = path_str
                refresh_file_label()

        file_button.clicked.connect(choose_file)
        file_page._refresh = refresh_file_label
        refresh_file_label()

        # UDS (FT-1): Parameter in step.params, Zusammenfassung + Knopf "UDS…" (uds_step_dialog.py)
        uds_page = QWidget()
        uds_layout = QHBoxLayout(uds_page)
        uds_layout.setContentsMargins(2, 0, 2, 0)
        uds_label = QLabel()
        set_tone(uds_label, "muted")
        uds_button = IconButton("mdi.car-connected", tr("UDS-Parameter…"))
        uds_layout.addWidget(uds_label, 1)
        uds_layout.addWidget(uds_button)
        uds_page._params = dict(step.params) if step.device_kind in ("uds", "xcp") \
            or step.action == "RESTBUS_SET" or step.action in SCOPE_ACTIONS else {}

        def refresh_uds_label() -> None:
            # dieselbe Seite fuer UDS (FT-1), XCP (FT-10), Restbus (FT-6) und Oszilloskop scharf schalten/warten
            # (PI-72 a): Zusammenfassung + Knopf
            if (action_combo.currentData() or "") in SCOPE_ACTIONS:
                code = action_combo.currentData()
                kind = _parse_device_key(device_combo.currentData())[0]
                uds_label.setText(scope_steps.summary(code, uds_page._params, kind))
                uds_button.setToolTip(tr("Oszilloskop-Parameter…"))
                return
            if (action_combo.currentData() or "") == "RESTBUS_SET":
                from types import SimpleNamespace

                from testcase_model import restbus_summary
                uds_label.setText(restbus_summary(SimpleNamespace(action="RESTBUS_SET", params=uds_page._params,
                                                                  value=0.0)))
                uds_button.setToolTip(tr("Restbus-Signal…"))
                return
            if (action_combo.currentData() or "").startswith("XCP_"):
                import xcp_steps
                uds_label.setText(xcp_steps.summary(action_combo.currentData() or "", uds_page._params) or "–")
                uds_button.setToolTip(tr("XCP-Parameter…"))
                return
            import uds_steps
            uds_label.setText(uds_steps.summary(action_combo.currentData() or "", uds_page._params) or "–")
            uds_button.setToolTip(tr("UDS-Parameter…"))

        def open_uds_dialog() -> None:
            action = action_combo.currentData() or ""
            if action in SCOPE_ACTIONS:
                from scope_step_dialog import ScopeStepDialog
                kind = _parse_device_key(device_combo.currentData())[0]
                dialog = ScopeStepDialog(action, kind, uds_page._params, self)
            elif action == "RESTBUS_SET":
                from restbus_dialog import RestbusStepDialog
                provider = getattr(self, "_restbus_db_provider", None)
                device_id = _parse_device_key(device_combo.currentData())[1]
                dialog = RestbusStepDialog(uds_page._params, provider(device_id) if provider else None, self)
            elif action.startswith("XCP_"):
                from xcp_step_dialog import XcpStepDialog
                dialog = XcpStepDialog(action, uds_page._params, self._xcp_a2l(), self)
            else:
                from uds_step_dialog import UdsStepDialog
                dialog = UdsStepDialog(action, uds_page._params, self._uds_odx(), self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                uds_page._params = dialog.params()
                refresh_uds_label()
                if action in SCOPE_ACTIONS:
                    check_page._refresh_summary()   # Kennwert/Einheit der Pruefung folgen dem Dialog

        uds_button.clicked.connect(open_uds_dialog)
        uds_page._refresh = refresh_uds_label

        value_stack = QStackedWidget()
        value_stack.addWidget(value_spin)       # Index 0: normaler Zahlenwert
        value_stack.addWidget(arb_page)         # Index 1: Arbiträrsignal-Zusammenfassung + Button
        value_stack.addWidget(can_page)         # Index 2: CAN-Frame-Zusammenfassung + Button
        value_stack.addWidget(hil_page)         # Index 3: microHIL Kanal + Wert
        value_stack.addWidget(picoscope_page)   # Index 4: PicoScope Kanal + Bereich
        value_stack.addWidget(file_page)        # Index 5: J-Link-Firmware-Datei
        value_stack.addWidget(uds_page)         # Index 6: UDS-Parameter (FT-1)
        self._table.setCellWidget(row_index, COL_VALUE, value_stack)

        duration_spin = SteppedDoubleSpinBox()
        duration_spin.setRange(0, 36000)
        duration_spin.setDecimals(1)
        duration_spin.setSuffix(" s")
        duration_spin.setValue(step.duration)
        self._table.setCellWidget(row_index, COL_DURATION, duration_spin)
        duration_spin.valueChanged.connect(lambda _=None, s=duration_spin: self._notify_duration_changed(s))

        # Pass/Fail-Pruefung: Zusammenfassung + Dialog-Button, gleiches Muster
        # wie die Bedingungszelle einer while/if-Zeile (siehe _build_control_row).
        check_page = QWidget()
        check_page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        check_page_layout = QHBoxLayout(check_page)
        check_page_layout.setContentsMargins(2, 0, 2, 0)
        check_summary_label = QLabel()
        check_summary_label.setStyleSheet(f"color: {current_palette().text_muted}; font-style: italic;")
        check_button = IconButton("mdi.checkbox-marked-circle-outline", tr("Prüfung…"))
        check_page_layout.addWidget(check_summary_label, 1)
        check_page_layout.addWidget(check_button)
        # FT-5 (PI-55 a): Sollwert/Dauer/Grenzen aus Parametern der Variante
        refs_button = IconButton("mdi.variable", tr("Werte aus Parametern…"))
        check_page_layout.addWidget(refs_button)
        check_page._refs = variants.step_refs(step)
        check_page._summary_label = check_summary_label
        check_page._check_button = check_button
        check_page._check_params = dict(
            enabled=step.check_enabled,
            field=step.check_field,
            min=step.check_min,
            max=step.check_max,
            abort=step.check_abort,
            store_var=step.store_var,
            # Anforderungen dieses Schritts (FT-3) -- fuer Aktionszeilen die massgebliche Quelle, siehe _row_to_step
            requirements=list(step.requirements),
        )

        def refresh_check_summary() -> None:
            params = check_page._check_params
            store_var = params.get("store_var", "")
            if not params["enabled"]:
                summary = "–" if not store_var else tr("Keine Prüfung")
            else:
                summary_step = _check_params_to_step(params)
                if (action_combo.currentData() or "") in SCOPE_ACTIONS:   # Kennwert und Einheit (PI-72 a)
                    summary_step.params = dict(uds_page._params)
                summary = check_summary(summary_step)
                if params["abort"]:
                    summary = f"{summary} {tr('(Abbruch)')}"
            if store_var:
                summary = f"{summary} → {store_var}"
            if params.get("requirements"):
                summary = f"{summary} · {', '.join(params['requirements'])}"
            refs = getattr(check_page, "_refs", {})
            if refs:
                summary = f"{summary} · " + ", ".join(f"{tr(variants.REF_FIELDS[k])} ← {v}" for k, v in refs.items())
            check_summary_label.setText(summary)
            refs_button.setStyleSheet("" if not refs else f"color: {current_palette().accent};")

        check_page._refresh_summary = refresh_check_summary
        refresh_check_summary()

        def open_check_dialog() -> None:
            code = action_combo.currentData() or ""
            field_choices = None
            field_code = (HIL_READ_CHECK_FIELD.get(code) or PICO_READ_CHECK_FIELD.get(code)
                          or BATTSIM_READ_CHECK_FIELD.get(code) or UDS_READ_CHECK_FIELD.get(code)
                          or XCP_READ_CHECK_FIELD.get(code) or SCOPE_READ_CHECK_FIELD.get(code)
                          or DMM_READ_CHECK_FIELD.get(code))
            if field_code is not None:
                # Nur der eine Wert, den die jeweilige Lese-Aktion (HIL_AIN_READ/
                # HIL_IN_READ/PICO_*) tatsaechlich liefert -- die drei
                # generischen Last/Netzteil-Messgroessen (Default in
                # CheckDialog) waeren hier bedeutungslos.
                unit = COND_FIELD_UNITS.get(field_code, "")
                label = (HIL_CHECK_FIELD_LABELS.get(field_code) or PICO_CHECK_FIELD_LABELS.get(field_code)
                         or BATTSIM_CHECK_FIELD_LABELS.get(field_code) or UDS_CHECK_FIELD_LABELS.get(field_code)
                         or XCP_CHECK_FIELD_LABELS.get(field_code) or DMM_CHECK_FIELD_LABELS.get(field_code)
                         or SCOPE_CHECK_FIELD_LABELS[field_code])
                if code in SCOPE_ACTIONS:   # PI-72 a: der im Warteschritt gewaehlte Kennwert mit Einheit
                    unit = scope_steps.unit(uds_page._params)
                    label = scope_steps.measurement_label(
                        scope_steps.clean_params(code, uds_page._params)["measurement"])
                field_choices = {field_code: (label, unit)}
            # Nur eine Lese-Aktion (microHIL oder PicoScope) liefert ueberhaupt
            # einen Wert, der sich sinnvoll in eine Variable schreiben laesst
            # (siehe testcase_runner.on_action_completed) -- Last/Netzteil
            # haben keinen entsprechenden Mechanismus.
            var_store_supported = code in READ_ACTIONS
            dialog = CheckDialog(
                check_page._check_params,
                is_arb=is_arb_action(code),
                field_choices=field_choices,
                var_store_supported=var_store_supported,
                parent=self,
                requirement_ids=self._requirement_ids(),
                decimals=6 if code in DMM_READ_CHECK_FIELD else 3,   # Multimeter: µV/µA
            )
            if dialog.exec() == CheckDialog.DialogCode.Accepted:
                check_page._check_params = dialog.params()
                refresh_check_summary()

        check_button.clicked.connect(open_check_dialog)

        def open_refs_dialog() -> None:
            from variant_dialog import RefsDialog
            dialog = RefsDialog(check_page._refs, self._parameter_names(), self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                check_page._refs = dialog.refs()
                refresh_check_summary()

        refs_button.clicked.connect(open_refs_dialog)
        self._table.setCellWidget(row_index, COL_CHECK, check_page)

        enabled_check = QCheckBox()
        enabled_check.setChecked(step.enabled)
        enabled_container = QWidget()
        enabled_container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        enabled_layout = QHBoxLayout(enabled_container)
        enabled_layout.addWidget(enabled_check)
        enabled_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        enabled_layout.setContentsMargins(0, 0, 0, 0)
        self._table.setCellWidget(row_index, COL_ENABLED, enabled_container)

        def current_kind() -> str:
            return _parse_device_key(device_combo.currentData())[0]

        def refresh_actions(current_action: str = step.action) -> None:
            self._refresh_actions_for_row(action_combo, device_combo, current_action)

        def refresh_value_warning() -> None:
            kind = current_kind()
            code = action_combo.currentData() or ""
            device_id = _parse_device_key(device_combo.currentData())[1]
            limits = self._psu_limits.get(device_id) if kind == "psu" and device_id else None
            ratings = self._psu_ratings.get(device_id) if kind == "psu" and device_id else None
            index = 0 if code == "PSU_VOLT" else 1
            if ratings is not None and code in ("PSU_VOLT", "PSU_CURR") \
                    and value_spin.value() > ratings[index]:
                value_spin.setStyleSheet(f"border: 1px solid {current_palette().warning};")
                value_spin.setToolTip(
                    tr(
                        "{value:g} liegt über dem Maximum dieses Netzteils ({maximum:g}) "
                        "-- wird vom Netzteil abgelehnt.",
                        value=value_spin.value(), maximum=ratings[index],
                    )
                )
                return
            threshold = None
            if limits is not None:
                if code == "PSU_VOLT":
                    threshold, limit_label = limits[0], "OVP"
                elif code == "PSU_CURR":
                    threshold, limit_label = limits[1], "OCP"
            if threshold is not None and value_spin.value() > threshold:
                value_spin.setStyleSheet(f"border: 1px solid {current_palette().warning};")
                value_spin.setToolTip(
                    tr(
                        "{value:g} liegt über der aktuellen {limit_label}-Schwelle ({threshold:g}) "
                        "-- wird vom Netzteil kommentarlos abgelehnt.",
                        value=value_spin.value(), limit_label=limit_label, threshold=threshold,
                    )
                )
            else:
                value_spin.setStyleSheet("")
                value_spin.setToolTip("")

        value_spin._refresh_limit_warning = refresh_value_warning
        value_spin.valueChanged.connect(refresh_value_warning)

        def refresh_arb_summary() -> None:
            kind = current_kind()
            params = arb_page._params
            target_label = action_label(kind, params["target"]) if params["target"] else "?"
            arb_summary_label.setText(arb_summary(params["shape"], target_label, params["offset"],
                                                  params["amplitude"], params["frequency"]))

        arb_page._refresh_summary = refresh_arb_summary

        def open_signal_dialog() -> None:
            kind = current_kind()
            device_id = _parse_device_key(device_combo.currentData())[1]
            limits = self._psu_limits.get(device_id) if kind == "psu" and device_id else None
            dialog = SignalDialog(kind, duration_spin.value(), arb_page._params, self, limits=limits)
            if dialog.exec() == SignalDialog.DialogCode.Accepted:
                arb_page._params = dialog.params()
                refresh_arb_summary()

        arb_button.clicked.connect(open_signal_dialog)

        def refresh_can_summary() -> None:
            params = can_page._params
            id_text = f"0x{params['id']:X}" if params["extended"] else f"0x{params['id']:03X}"
            data = params["data"] or "–"
            can_summary_label.setText(f"ID {id_text}: {data}")

        can_page._refresh_summary = refresh_can_summary
        refresh_can_summary()

        def open_can_dialog() -> None:
            dialog = CanFrameDialog(can_page._params, parent=self)
            if dialog.exec() == CanFrameDialog.DialogCode.Accepted:
                can_page._params = dialog.params()
                refresh_can_summary()

        can_button.clicked.connect(open_can_dialog)

        def on_action_changed(index: int) -> None:
            kind = current_kind()
            code = action_combo.itemData(index) or ""
            unit, lo, hi = ACTION_VALUE_RANGE.get(code, ("", -1000, 10000))
            value_spin.setSuffix(f" {unit}" if unit else "")
            value_spin.setRange(lo, hi)
            value_spin.setEnabled(code not in VALUELESS_ACTIONS)
            if is_arb_action(code):
                if arb_page._params.get("target") not in ARB_TARGETS.get(kind, []):
                    arb_page._params["target"] = ARB_TARGETS[kind][0]
                refresh_arb_summary()
                value_stack.setCurrentIndex(1)
            elif code == "CAN_SEND":
                refresh_can_summary()
                value_stack.setCurrentIndex(2)
            elif code == "RESTBUS_SET" or code in SCOPE_ACTIONS:
                refresh_uds_label()
                value_stack.setCurrentIndex(6)
            elif kind in ("hil", "fg", "battsim"):
                channels = HIL_CHANNEL_COUNTS.get(code, 8)
                hil_channel_spin.setRange(1, max(1, channels))
                # 0 = Aktion ohne Kanal (Batterie-Simulator: Fernsteuerung, Ausgang, ...)
                hil_channel_spin.setVisible(channels > 0)
                hil_channel_label.setVisible(channels > 0)
                hil_value_spin.setDecimals({"fg": 3, "battsim": 4}.get(kind, 0))
                hil_value_spin.setSuffix(f" {unit}" if unit else "")
                hil_value_spin.setRange(lo, hi)
                # Nicht nur deaktivieren, sondern ganz ausblenden: bei
                # HIL_IN_READ/HIL_AIN_READ/HIL_OUT_ON/HIL_OUT_OFF/
                # HIL_RELAY_ON/HIL_RELAY_OFF gibt es keinen Sollwert neben
                # dem Kanal -- ein zusaetzliches, nur gegrautes Eingabefeld
                # war irrefuehrend (Nutzerfeedback).
                has_value = code not in VALUELESS_ACTIONS
                hil_value_spin.setEnabled(has_value)
                hil_value_spin.setVisible(has_value)
                value_stack.setCurrentIndex(3)
            elif kind == "picoscope":
                value_stack.setCurrentIndex(4)
            elif code == "JLINK_FLASH":
                value_stack.setCurrentIndex(5)
            elif kind in ("uds", "xcp"):
                refresh_uds_label()
                value_stack.setCurrentIndex(6)
            else:
                value_stack.setCurrentIndex(0)
            # Pass/Fail-Pruefung setzt eine Messung voraus, die der Runner
            # sofort (Lese-Aktion) oder ueber den Poll-Zyklus (Last/Netzteil,
            # siehe MEASUREMENT_DEVICE_KINDS) bekommt -- fuer alle anderen
            # Aktionen (CAN_SEND, HIL-Schaltaktionen) gibt es keine Quelle
            # dafuer; _finish_step wuerde sonst 2s auf eine nie eintreffende
            # Messung warten und den GESAMTEN Testlauf mit "keine aktuelle
            # Messung" abbrechen (siehe testcase_runner.MEASUREMENT_STALE_S).
            checkable = kind in MEASUREMENT_DEVICE_KINDS or code in READ_ACTIONS
            check_button.setEnabled(checkable)
            refresh_value_warning()

        device_combo.currentIndexChanged.connect(lambda _=None: refresh_value_warning())
        device_combo.currentIndexChanged.connect(lambda _=None: refresh_actions())
        action_combo.currentIndexChanged.connect(on_action_changed)
        self._populate_device_combo(device_combo, (step.device_kind, step.device_id))
        value_spin.setValue(step.value)

    def _build_control_row(self, row_index: int, step: TestStep) -> None:
        t = step.step_type

        label = QLabel()
        label.setStyleSheet("font-weight: bold;")
        self._table.setCellWidget(row_index, COL_DEVICE, label)

        if t in CONTROL_ROW_WITH_CHECKBOX:
            enabled_check = QCheckBox()
            enabled_check.setChecked(step.enabled)
            enabled_container = QWidget()
            enabled_container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            enabled_layout = QHBoxLayout(enabled_container)
            enabled_layout.addWidget(enabled_check)
            enabled_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            enabled_layout.setContentsMargins(0, 0, 0, 0)
            self._table.setCellWidget(row_index, COL_ENABLED, enabled_container)

        if t == "loop":
            count_spin = SteppedSpinBox()
            count_spin.setRange(1, 100000)
            count_spin.setSuffix(" ×")
            count_spin.setValue(max(step.loop_count, 1))
            count_spin.valueChanged.connect(lambda _=None: self._revalidate_structure())
            self._table.setCellWidget(row_index, COL_VALUE, count_spin)

        elif t == "monitor":
            container = QWidget()
            h_layout = QHBoxLayout(container)
            h_layout.setContentsMargins(2, 0, 2, 0)
            summary_label = QLabel()
            summary_label.setStyleSheet(f"color: {current_palette().text_muted}; font-style: italic;")
            monitor_button = IconButton("mdi.clock-check-outline", tr("Überwachung…"))
            h_layout.addWidget(summary_label, 1)
            h_layout.addWidget(monitor_button)
            container._cond_params = dict(
                cond_device_kind=step.cond_device_kind, cond_device_id=step.cond_device_id,
                cond_field=step.cond_field, hil_channel=step.hil_channel,
                monitor=dict((step.params or {}).get("monitor") or {}),
            )

            def refresh_monitor_summary() -> None:
                summary_label.setText(monitor_summary(monitor_step(container._cond_params)))

            container._refresh_summary = refresh_monitor_summary
            refresh_monitor_summary()

            def open_monitor_dialog() -> None:
                dialog = MonitorDialog(container._cond_params, self._condition_device_items(), parent=self)
                if dialog.exec() == MonitorDialog.DialogCode.Accepted:
                    params = dialog.params()
                    container._cond_params = {key: params[key] for key in
                                              ("cond_device_kind", "cond_device_id", "cond_field", "hil_channel",
                                               "monitor")}
                    refresh_monitor_summary()
                    self._revalidate_structure()

            monitor_button.clicked.connect(open_monitor_dialog)
            self._table.setCellWidget(row_index, COL_VALUE, container)

        elif t in ("while", "if"):
            container = QWidget()
            h_layout = QHBoxLayout(container)
            h_layout.setContentsMargins(2, 0, 2, 0)
            summary_label = QLabel()
            summary_label.setStyleSheet(f"color: {current_palette().text_muted}; font-style: italic;")
            cond_button = IconButton("mdi.help-rhombus-outline", tr("Bedingung…"))
            h_layout.addWidget(summary_label, 1)
            h_layout.addWidget(cond_button)
            container._cond_params = dict(
                cond_source=step.cond_source,
                cond_device_kind=step.cond_device_kind,
                cond_device_id=step.cond_device_id,
                cond_field=step.cond_field,
                cond_op=step.cond_op,
                cond_value=step.cond_value,
                cond_time_ref=step.cond_time_ref,
                cond_var=step.cond_var,
                hil_channel=step.hil_channel,
            )
            if t == "while":
                container._cond_params["max_iterations"] = step.max_iterations

            def refresh_summary() -> None:
                summary_label.setText(condition_summary(_cond_params_to_step(container._cond_params)))

            container._refresh_summary = refresh_summary
            refresh_summary()

            def open_condition_dialog() -> None:
                dialog = ConditionDialog(
                    container._cond_params, self._condition_device_items(), is_while=(t == "while"), parent=self
                )
                if dialog.exec() == ConditionDialog.DialogCode.Accepted:
                    container._cond_params = dialog.params()
                    refresh_summary()
                    self._revalidate_structure()

            cond_button.clicked.connect(open_condition_dialog)
            self._table.setCellWidget(row_index, COL_VALUE, container)

        elif t in ("set_var", "inc_var"):
            name_edit = QLineEdit(step.var_name)
            name_edit.setPlaceholderText(tr("Variablenname"))
            name_edit.textChanged.connect(lambda _=None: self._revalidate_structure())
            self._table.setCellWidget(row_index, COL_ACTION, name_edit)

            value_spin = SteppedDoubleSpinBox()
            value_spin.setDecimals(3)
            value_spin.setRange(-1e9, 1e9)
            value_spin.setValue(step.value)
            self._table.setCellWidget(row_index, COL_VALUE, value_spin)

            duration_spin = SteppedDoubleSpinBox()
            duration_spin.setRange(0, 36000)
            duration_spin.setDecimals(1)
            duration_spin.setSuffix(" s")
            duration_spin.setValue(step.duration)
            self._table.setCellWidget(row_index, COL_DURATION, duration_spin)
            duration_spin.valueChanged.connect(lambda _=None, s=duration_spin: self._notify_duration_changed(s))

        elif t == "wait":
            duration_spin = SteppedDoubleSpinBox()
            duration_spin.setRange(0, 36000)
            duration_spin.setDecimals(1)
            duration_spin.setSuffix(" s")
            duration_spin.setValue(step.duration)
            self._table.setCellWidget(row_index, COL_DURATION, duration_spin)
            duration_spin.valueChanged.connect(lambda _=None, s=duration_spin: self._notify_duration_changed(s))

        elif t == "confirm":
            # PI-71 a: Text der Rueckfrage; der volle Text steht im Tooltip (die Spalte ist schmal)
            text_edit = QLineEdit(confirm_text(step))
            text_edit.setToolTip(text_edit.text())
            text_edit.textChanged.connect(text_edit.setToolTip)
            self._table.setCellWidget(row_index, COL_ACTION, text_edit)

        elif t == "await_release":
            # PI-74 a: Kennung der Freigabe und Hoechstzeit
            key_edit = QLineEdit(release_key(step))
            key_edit.setMaxLength(RELEASE_KEY_MAX)
            self._table.setCellWidget(row_index, COL_ACTION, key_edit)
            duration_spin = SteppedDoubleSpinBox()
            duration_spin.setRange(0.1, 86400)
            duration_spin.setDecimals(1)
            duration_spin.setPrefix("≤ ")
            duration_spin.setSuffix(" s")
            duration_spin.setValue(step.duration)
            self._table.setCellWidget(row_index, COL_DURATION, duration_spin)
            duration_spin.valueChanged.connect(lambda _=None, s=duration_spin: self._notify_duration_changed(s))

        elif t == "wait_since":
            # PI-71 a: Geraet (wie in einer Aktionszeile, auch Partner und Rollen) und Aktion, Mindestzeit
            device_combo = _NoWheelComboBox()
            device_combo._wait_since_device = True
            action_combo = _NoWheelComboBox()
            self._table.setCellWidget(row_index, COL_ACTION, device_combo)
            self._table.setCellWidget(row_index, COL_VALUE, action_combo)

            def refresh_since_actions(keep: str | None = None) -> None:
                kind, _device_id = _parse_device_key(device_combo.currentData())
                current = keep if keep is not None else action_combo.currentData()
                action_combo.blockSignals(True)
                action_combo.clear()
                for code in wait_since_actions(kind):
                    action_combo.addItem(action_label(kind, code), code)
                action_combo.setCurrentIndex(max(action_combo.findData(current), 0))
                action_combo.blockSignals(False)

            device_combo.currentIndexChanged.connect(lambda _=None: refresh_since_actions())
            self._populate_device_combo(device_combo, (step.device_kind, step.device_id))
            refresh_since_actions(step.action)

            duration_spin = SteppedDoubleSpinBox()
            duration_spin.setRange(0, 36000)
            duration_spin.setDecimals(1)
            duration_spin.setPrefix("≥ ")
            duration_spin.setSuffix(" s")
            duration_spin.setValue(step.duration)
            self._table.setCellWidget(row_index, COL_DURATION, duration_spin)
            duration_spin.valueChanged.connect(lambda _=None, s=duration_spin: self._notify_duration_changed(s))

        self._retranslate_control_row(row_index, t)

    def _remove_selected_row(self) -> None:
        # Bewusst self._selected_row (die tatsaechlich markierte Zeile) statt
        # currentRow() (Tastatur-/Eingabefokus) -- sonst entfernt/verschiebt
        # der Button eine andere Zeile als die farblich hervorgehobene, sobald
        # der Fokus z.B. durch einen Klick in ein Wert-/Dauer-Feld einer
        # anderen Zeile abgewandert ist, ohne die Markierung zu aendern.
        row = self._selected_row
        if row < 0:
            return
        # Qt feuert waehrend removeRow() ein itemSelectionChanged mit einer
        # selbst gewaehlten (nicht immer sinnvollen, z.B. auf die letzte
        # Zeile springenden) Zwischenauswahl. Reagiert unser Handler darauf,
        # faerbt er eine Zeile ein, die durch die Index-Verschiebung danach
        # nicht mehr dieselben Widgets referenziert -- die Farbe blieb dann
        # an der falschen (verschobenen) Zeile haengen. Deshalb waehrend der
        # Tabellenmutation die Signale blocken und den Endzustand danach
        # einmalig sauber neu berechnen, statt auf Zwischenereignisse zu
        # reagieren (siehe auch _move_selected_row).
        # Ist die markierte Zeile die Kopfzeile eines Bausteins (BUGS.md
        # #22a/b), soll "Zeile entfernen" den gesamten Baustein loeschen --
        # im eingeklappten Zustand ist ohnehin nur die Kopfzeile markierbar,
        # im aufgeklappten Zustand bleibt das Entfernen einzelner
        # Mitgliederzeilen ueber den else-Zweig unveraendert moeglich.
        group = self._group_at_header(row)
        count = group.count if group is not None else 1
        self._table.blockSignals(True)
        for _ in range(count):
            self._on_row_removed(row)
            self._table.removeRow(row)
        self._table.blockSignals(False)
        self._renumber_rows()
        self._resync_selection()
        self._revalidate_structure()

    def _move_selected_row(self, offset: int) -> None:
        row = self._selected_row
        if row < 0:
            return
        # Ist die markierte Zeile die Kopfzeile eines Bausteins, muss der
        # GESAMTE Baustein als Einheit verschoben werden -- siehe _move_block.
        group = self._group_at_header(row)
        if group is not None:
            self._move_block(group, offset)
            return

        target = row + offset
        if not (0 <= target < self._table.rowCount()):
            return
        own_group = self._group_containing(row)
        foreign_group = self._group_containing(target)
        if foreign_group is not None and foreign_group is not own_group:
            # Zielposition liegt innerhalb eines FREMDEN (ggf. eingeklappten)
            # Bausteins -- als Ganzes ueberspringen statt mittendrin
            # einzufuegen, sonst wuerde eine normale Zeile faelschlich zur
            # Mitgliederzeile dieses Bausteins (Zeilenzahl+Grenzen liefen
            # auseinander, siehe Bugreport). Beim Abwaertsverschieben (offset>0)
            # liegt `row` VOR dem fremden Baustein -- ihr Entfernen zieht
            # dessen Zeilen um eins nach vorn, "dahinter" landet daher bei
            # start+count-1, nicht start+count (sonst eine Zeile zu weit).
            # Beim Aufwaertsverschieben liegt `row` dahinter, dessen Entfernen
            # veraendert die (davorliegenden) Indizes des Bausteins nicht.
            target = foreign_group.start if offset < 0 else foreign_group.start + foreign_group.count - 1
            if not (0 <= target < self._table.rowCount()):
                return
        if own_group is not None and not (own_group.start < target < own_group.start + own_group.count):
            # Eine Mitgliederzeile darf ihren eigenen Baustein durch
            # Verschieben nicht verlassen (weder zur Kopfzeile hoch noch nach
            # unten heraus) -- dafuer gibt es "Baustein speichern"/manuelles
            # Neuanlegen, nicht die Pfeil-Buttons.
            return

        step = self._row_to_step(row)
        self._table.blockSignals(True)
        self._on_row_removed(row)
        self._table.removeRow(row)
        self._insert_row(target, step)
        self._table.selectRow(target)
        self._table.blockSignals(False)
        self._resync_selection()
        self._revalidate_structure()

    def move_row_to_gap(self, row: int, gap: int) -> None:
        """Ziehen mit der Maus (_RowDragHandler): Zeile bzw. Baustein (Kopfzeile) an die Luecke `gap`
        (Einfuegeindex) bringen -- schrittweise ueber _move_selected_row, damit dieselben Regeln wie bei den
        Pfeil-Knoepfen gelten. Endet, sobald die Luecke erreicht ist oder kein Schritt mehr moeglich ist."""
        if not (0 <= row < self._table.rowCount()):
            return
        group = self._group_at_header(row)
        count = group.count if group is not None else 1
        if row <= gap <= row + count:
            return
        self._table.selectRow(row)
        self._resync_selection()
        offset = -1 if gap < row else 1
        for _ in range(self._table.rowCount() + 1):
            current = self._selected_row
            if current < 0:
                break
            if (offset < 0 and current <= gap) or (offset > 0 and current + count >= gap):
                break
            self._move_selected_row(offset)
            if self._selected_row == current:
                break

    def _move_block(self, group: _BlockGroup, offset: int) -> None:
        """Verschiebt einen kompletten Baustein (Kopf- plus Mitgliederzeilen)
        als Einheit um eine Position nach oben/unten. Steht dabei eine
        einzelne fremde Zeile im Weg, wird nur mit ihr getauscht; steht ein
        ganzer anderer Baustein im Weg, wird komplett mit ihm getauscht,
        statt Kopf-/Mitgliederzeilen der beiden Bausteine zu vermischen."""
        start, count = group.start, group.count
        if offset < 0:
            if start == 0:
                return
            neighbor = self._group_containing(start - 1)
            span = neighbor.count if neighbor is not None else 1
            neighbor_start = start - span
        else:
            end = start + count
            if end >= self._table.rowCount():
                return
            neighbor = self._group_containing(end)
            span = neighbor.count if neighbor is not None else 1
            neighbor_start = end

        own_steps = [self._row_to_step(r) for r in range(start, start + count)]
        neighbor_steps = [self._row_to_step(r) for r in range(neighbor_start, neighbor_start + span)]
        lo = min(start, neighbor_start)

        # Aus der Gruppenliste nehmen, BEVOR Zeilen entfernt werden: die
        # generische Nachfuehrung in _on_row_removed soll fuer group/neighbor
        # selbst nicht laufen (sie werden unten an der neuen Position komplett
        # neu angelegt), nur fuer alle UEBRIGEN (unbeteiligten) Bausteine.
        self._dissolve_group_overlay(group)
        if neighbor is not None:
            self._dissolve_group_overlay(neighbor)
        self._block_groups = [g for g in self._block_groups if g is not group and g is not neighbor]

        self._table.blockSignals(True)
        for r in reversed(range(lo, lo + count + span)):
            self._on_row_removed(r)
            self._table.removeRow(r)

        if offset < 0:
            for i, step in enumerate(own_steps):
                self._insert_row(lo + i, step)
            for i, step in enumerate(neighbor_steps):
                self._insert_row(lo + count + i, step)
            new_start, neighbor_new_start = lo, lo + count
        else:
            for i, step in enumerate(neighbor_steps):
                self._insert_row(lo + i, step)
            for i, step in enumerate(own_steps):
                self._insert_row(lo + span + i, step)
            neighbor_new_start, new_start = lo, lo + span

        new_group = _BlockGroup(start=new_start, count=count, name=group.name, collapsed=group.collapsed,
                                link=group.link)
        self._block_groups.append(new_group)
        self._apply_group_visibility(new_group)
        if neighbor is not None:
            new_neighbor = _BlockGroup(
                start=neighbor_new_start, count=neighbor.count,
                name=neighbor.name, collapsed=neighbor.collapsed, link=neighbor.link,
            )
            self._block_groups.append(new_neighbor)
            self._apply_group_visibility(new_neighbor)

        self._table.selectRow(new_start)
        self._table.blockSignals(False)
        self._resync_selection()
        self._revalidate_structure()

    def _clear_all_rows(self) -> None:
        if self._table.rowCount() == 0:
            return
        if QMessageBox.question(
            self,
            tr("Alle Zeilen löschen"),
            tr("Wirklich alle Zeilen dieses Testablaufs löschen? Das lässt sich nicht rückgängig machen."),
        ) != QMessageBox.StandardButton.Yes:
            return
        self._table.blockSignals(True)
        self._table.setRowCount(0)
        self._table.blockSignals(False)
        self._clear_block_groups()
        self._clear_all_row_colors()
        self._resync_selection()
        self._revalidate_structure()

    def _resync_selection(self) -> None:
        """Liest die tatsaechliche Tabellenauswahl neu ein und faerbt alle
        Zeilen einmalig konsistent neu -- als Abschluss einer Zeilenmutation
        (Verschieben/Entfernen), waehrend der Tabellensignale blockiert waren
        (siehe _move_selected_row/_remove_selected_row)."""
        rows = self._table.selectionModel().selectedRows()
        self._selected_row = rows[0].row() if rows else -1
        for row in range(self._table.rowCount()):
            self._apply_row_style(row)

    def _renumber_rows(self) -> None:
        """Nummeriert alle Zeilen neu. Zeilen innerhalb eines Bausteins (siehe
        _BlockGroup) bekommen statt der fortlaufenden Hauptnummer eine eigene
        Unternummerierung "<Kopfzeilennummer>.<Position>" (z.B. "4.1", "4.2"),
        die Kopfzeile selbst zaehlt normal in der Hauptsequenz mit -- die
        Zeile danach setzt die Hauptsequenz nahtlos fort (z.B. "5"), als waere
        der Baustein nur eine einzelne Zeile. Bausteine sind nicht
        verschachtelbar (siehe _insert_block_from_file), daher genuegt eine
        flache Zuordnung Zeile -> Position innerhalb ihres Bausteins."""
        member_position = {
            row: position
            for group in self._block_groups
            for position, row in enumerate(range(group.start + 1, group.start + group.count), start=1)
        }
        main_number = 0
        current_header_number = ""
        for row in range(self._table.rowCount()):
            item = self._table.item(row, COL_NUM)
            if row in member_position:
                # Der Rechtsversatz dieser Zelle kommt vom _NumColumnDelegate
                # (ganze Zelle inkl. Hintergrund versetzt gezeichnet), die
                # Ausrichtung innerhalb der Zelle bleibt wie bei jeder
                # anderen Zeile zentriert.
                item.setText(f"{current_header_number}.{member_position[row]}")
                continue
            main_number += 1
            current_header_number = str(main_number)
            item.setText(current_header_number)

    # -- Ein-/ausklappbare Bausteine -------------------------------------------
    #
    # Ein per "Baustein einfügen" hinzugefuegter Zeilenbereich wird als
    # _BlockGroup nachverfolgt und kann ueber die Kopfzeile ein-/ausgeklappt
    # werden (siehe _on_table_cell_clicked). Rein editorseitig -- die
    # Gruppen-Liste wird bei jeder Zeilenmutation ueber _on_row_inserted/
    # _on_row_removed nachgefuehrt, damit start/count auch nach Verschieben/
    # Entfernen anderer Zeilen stimmen; die Kopfzeile selbst zu entfernen oder
    # zu verschieben loest die Gruppierung wieder auf (Zeilen werden dabei
    # eingeblendet, statt als verwaiste versteckte Zeilen zurueckzubleiben).

    def _group_at_header(self, row: int) -> _BlockGroup | None:
        for group in self._block_groups:
            if group.start == row:
                return group
        return None

    def _group_containing(self, row: int) -> _BlockGroup | None:
        for group in self._block_groups:
            if group.start <= row < group.start + group.count:
                return group
        return None

    # -- Ganze Mitgliederzeilen nach rechts verschieben ------------------------
    #
    # Der Zeilenanfang einer Baustein-Mitgliederzeile wird ALS GANZES um
    # BLOCK_MEMBER_INDENT_PX nach rechts verschoben (Leerflaeche am
    # Zeilenanfang, hierarchische Unterordnung), nicht nur der Inhalt
    # innerhalb der Zellen: die Zelle "#" zeichnet der _NumColumnDelegate
    # versetzt, das Geraet-Feld bekommt tatsaechlich versetzte Geometrie.
    # Den Versatz nimmt die Geraet-Spalte in ihrer Breite auf (sie wird um
    # denselben Betrag schmaler) -- dadurch bleibt ihr rechter Rand und damit
    # jede folgende Spalte an der normalen Position, die Datenspalten bleiben
    # ueber alle Zeilen hinweg buendig vergleichbar und nichts laeuft rechts
    # aus der Tabelle hinaus. QTableWidget setzt die Widget-Geometrie bei
    # jedem Layout (Scrollen, Spalten-Resize, Zeilenmutation) selbst auf die
    # unversetzte Zellposition zurueck -- ein Event-Filter (siehe
    # eventFilter) korrigiert das sofort wieder, _apply_member_row_shifts
    # uebernimmt die (De-)Markierung nach Strukturaenderungen.

    def _member_indent_for_row(self, row: int) -> int:
        """Rechtsversatz der Zeile: BLOCK_MEMBER_INDENT_PX fuer Zeilen
        INNERHALB eines Bausteins (die Kopfzeile selbst bleibt
        unverschoben), sonst 0. Auch vom Spalten-"#"-Delegate abgefragt."""
        group = self._group_containing(row)
        if group is not None and row != group.start:
            return BLOCK_MEMBER_INDENT_PX
        return 0

    def _cell_indent(self, row: int, col: int) -> int:
        """Versatz eines einzelnen Zellen-Widgets: nur die Geraet-Spalte
        traegt ihn (und wird dafuer schmaler, siehe
        _set_cell_widget_geometry) -- alle Spalten rechts davon behalten ihre
        normale Position."""
        return self._member_indent_for_row(row) if col == COL_DEVICE else 0

    def _set_cell_widget_geometry(self, widget: QWidget, row: int, col: int, indent: int) -> None:
        # Basis ist Qts eigenes Zellrechteck (visualRect) statt
        # columnViewportPosition/columnWidth: genau diese Geometrie gibt
        # QTableView einem Zellen-Widget normalerweise, inklusive der
        # 1px-Korrektur fuer die Gitterlinie. So ist eine unversetzte Zeile
        # pixelgenau wie zuvor und die versetzte weicht ausschliesslich um
        # den Einzug ab.
        rect = self._table.visualRect(self._table.model().index(row, col))
        target = QRect(
            rect.x() + indent, rect.y(), rect.width() - indent, rect.height()
        )
        if widget.geometry() != target:
            widget.setGeometry(target)

    def _apply_member_row_shifts(self) -> None:
        """Markiert die Zellen-Widgets aller Baustein-Mitgliederzeilen fuer
        den Rechtsversatz (Event-Filter installieren, Geometrie setzen) bzw.
        hebt die Markierung wieder auf, wenn eine Zeile keine Mitgliederzeile
        mehr ist (Gruppe aufgeloest/verschoben). Nach jeder
        Strukturaenderung von _revalidate_structure aufgerufen."""
        for row in range(self._table.rowCount()):
            for col in range(1, self._table.columnCount()):
                widget = self._table.cellWidget(row, col)
                if widget is None:
                    continue
                indent = self._cell_indent(row, col)
                if indent:
                    if not getattr(widget, "_member_shift_col", None) == col:
                        widget._member_shift_col = col
                        widget.installEventFilter(self)
                    self._set_cell_widget_geometry(widget, row, col, indent)
                elif getattr(widget, "_member_shift_col", None) is not None:
                    widget._member_shift_col = None
                    widget.removeEventFilter(self)
                    self._set_cell_widget_geometry(widget, row, col, 0)
        # Spalte "#" wird vom Delegate versetzt gezeichnet -- Neuzeichnen
        # anstossen, damit ein geaenderter Versatz sofort sichtbar wird.
        self._table.viewport().update()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt-Override)
        # Korrigiert die Geometrie eines fuer den Rechtsversatz markierten
        # Zellen-Widgets, sobald QTableWidget sie beim eigenen Layouten
        # (Scrollen/Resize/Zeilenmutation) auf die unversetzte Zellposition
        # zurueckgesetzt hat. Kein Endlos-Pingpong: unsere Korrektur setzt
        # die Geometrie nur bei Abweichung (siehe _set_cell_widget_geometry),
        # das darauf folgende Move-Event trifft dann bereits die Zielposition.
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize):
            col = getattr(obj, "_member_shift_col", None)
            if col is not None:
                row = self._row_of_widget(obj, col)
                if row >= 0:
                    indent = self._cell_indent(row, col)
                    if indent:
                        self._set_cell_widget_geometry(obj, row, col, indent)
        return super().eventFilter(obj, event)

    def _apply_group_visibility(self, group: _BlockGroup) -> None:
        for row in range(group.start + 1, group.start + group.count):
            self._table.setRowHidden(row, group.collapsed)
        self._sync_header_overlay(group)
        self._sync_duration_overlay(group)
        self._sync_check_overlay(group)

    def _unhide_group_rows(self, group: _BlockGroup) -> None:
        for row in range(group.start, group.start + group.count):
            if 0 <= row < self._table.rowCount():
                self._table.setRowHidden(row, False)

    def _sync_header_overlay(self, group: _BlockGroup) -> None:
        """Erzeugt/aktualisiert/positioniert den Kopfzeilen-Overlay (siehe
        _BlockHeaderOverlay) -- zeigt "Baustein"/Bausteinname/Schrittzahl an,
        UNABHAENGIG vom Ein-/Ausklapp-Zustand (die Kopfzeile bleibt so immer
        als Baustein-Zusammenfassung erkennbar, statt beim Aufklappen wieder
        die rohen Geraet-/Aktion/Wert-Felder des ersten Baustein-Schritts
        freizugeben). Muss nach jeder Aenderung, die Text (group.name/count),
        Position (Zeile verschoben/Spalten resized) oder Faerbung betreffen
        koennte, erneut aufgerufen werden -- siehe _sync_all_header_overlays
        fuer den zentralen Sammel-Aufruf."""
        row = group.start
        if not (0 <= row < self._table.rowCount()):
            if group.overlay is not None:
                group.overlay.hide()
            return
        if group.overlay is None:
            group.overlay = _BlockHeaderOverlay(lambda g=group: self._table.selectRow(g.start))
            group.overlay.setParent(self._table.viewport())
        overlay = group.overlay
        overlay.device_label.setText(tr("Baustein (verknüpft)") if group.link else tr("Baustein"))
        overlay.device_label.setToolTip(group.link)
        name = f"{group.name} {tr('(modifiziert)')}" if group.modified and not group.link else group.name
        overlay.action_label.setText(name)
        overlay.value_label.setText(tr("1 Schritt") if group.count == 1 else tr("{n} Schritte", n=group.count))
        pal = current_palette()
        color = self._row_style_color(row) or pal.surface
        label_style = f"color: {self._row_text_color(color)}; font-style: italic;"
        for label in (overlay.device_label, overlay.action_label, overlay.value_label):
            label.setStyleSheet(label_style)
        overlay.setStyleSheet(f"background-color: {color};")
        # Der Overlay verdeckt das eigentliche Widget in Spalte COL_DEVICE
        # komplett -- ohne diese Uebernahme des dort hinterlegten
        # _indent_depth (siehe _revalidate_structure) wuerde die Kopfzeile im
        # eingeklappten Zustand IMMER unabhaengig von ihrer tatsaechlichen
        # Verschachtelungstiefe (z.B. innerhalb einer Schleife/eines
        # Wenn-Blocks) ohne Einrueckung erscheinen, obwohl das darunterliegende
        # Widget korrekt eingerueckt waere.
        col1 = self._table.cellWidget(row, COL_DEVICE)
        depth = getattr(col1, "_indent_depth", 0)
        overlay.layout().setContentsMargins(6 + depth * 18, 0, 6, 0)
        self._position_header_overlay(group)
        overlay.show()
        overlay.raise_()

    def _position_header_overlay(self, group: _BlockGroup) -> None:
        if group.overlay is None:
            return
        row = group.start
        x = self._table.columnViewportPosition(COL_DEVICE)
        width = sum(self._table.columnWidth(c) for c in (COL_DEVICE, COL_ACTION, COL_VALUE))
        y = self._table.rowViewportPosition(row)
        height = self._table.rowHeight(row)
        group.overlay.setGeometry(x, y, width, height)

    def _row_of_widget(self, widget: QWidget, column: int) -> int:
        """Ermittelt die aktuelle Zeile eines Zellen-Widgets ueber Identitaet
        statt eines beim Erzeugen erfassten Zeilenindex -- letzterer wuerde
        durch spaeteres Einfuegen/Entfernen/Verschieben ANDERER Zeilen
        veralten. Fuer die kleinen Testablauf-Tabellen dieser App (typisch
        wenige Dutzend Zeilen) ist die lineare Suche unproblematisch."""
        for row in range(self._table.rowCount()):
            if self._table.cellWidget(row, column) is widget:
                return row
        return -1

    def _notify_duration_changed(self, spin: QDoubleSpinBox) -> None:
        """Haengt an jeder Dauer-Spinbox (siehe _build_action_row/
        _build_control_row) -- aktualisiert die Gesamtdauer-Anzeige der
        Kopfzeile, falls die geaenderte Zeile Teil eines (auf- oder
        eingeklappten) Bausteins ist."""
        row = self._row_of_widget(spin, COL_DURATION)
        if row < 0:
            return
        group = self._group_containing(row)
        if group is not None:
            self._sync_duration_overlay(group)

    def _block_total_duration(self, group: _BlockGroup) -> float:
        """Aufsummierte Dauer aller Schritte des Bausteins (Kopfzeile
        inklusive) -- fuer die Anzeige in der Dauer-Spalte der Kopfzeile
        (siehe _sync_duration_overlay). Bewusst eine einfache Summe der
        einzelnen `duration`-Felder ohne Beruecksichtigung von
        Schleifen-Wiederholungen o.ae. -- das entspricht der Dauer EINES
        Durchlaufs des Baustein-Rumpfs, wie er im Editor sichtbar ist."""
        return sum(
            self._row_to_step(row).duration
            for row in range(group.start, group.start + group.count)
        )

    def _sync_duration_overlay(self, group: _BlockGroup) -> None:
        """Zeigt in der Dauer-Spalte der Kopfzeile die aufsummierte
        Gesamtdauer des Bausteins an, statt der (editierbaren) Dauer des
        ersten Baustein-Schritts, die sie verdeckt. Anders als der
        Geraet/Aktion/Wert-Overlay (_sync_header_overlay) unabhaengig vom
        collapsed-Zustand immer sichtbar -- die Kopfzeile bleibt auch
        aufgeklappt die Baustein-Zusammenfassung fuer diese Spalte."""
        row = group.start
        if not (0 <= row < self._table.rowCount()):
            if group.duration_overlay is not None:
                group.duration_overlay.hide()
            return
        if group.duration_overlay is None:
            group.duration_overlay = _ReadonlyCellOverlay(lambda g=group: self._table.selectRow(g.start))
            group.duration_overlay.setParent(self._table.viewport())
        overlay = group.duration_overlay
        overlay.label.setText(f"{self._block_total_duration(group):g} s")
        pal = current_palette()
        color = self._row_style_color(row) or pal.surface
        overlay.label.setStyleSheet(f"color: {self._row_text_color(color)};")
        overlay.setStyleSheet(f"background-color: {color};")
        x = self._table.columnViewportPosition(COL_DURATION)
        width = self._table.columnWidth(COL_DURATION)
        y = self._table.rowViewportPosition(row)
        height = self._table.rowHeight(row)
        overlay.setGeometry(x, y, width, height)
        overlay.show()
        overlay.raise_()

    def _sync_check_overlay(self, group: _BlockGroup) -> None:
        """Blockt die Pruefungs-Spalte der Kopfzeile gegen Bearbeitung (kein
        eigener Pruefungs-Dialog fuer den Baustein als Ganzes). Die
        Faerbung nach Pruefergebnis passiert NICHT hier, sondern ueber die
        normale Zeilenfarbe (siehe _update_block_check_aggregate/
        _row_style_color) -- die Kopfzeile traegt dafuer selbst einen
        Eintrag in _check_results, genau wie jede andere geprueft Zeile,
        die Ueberdeckung uebernimmt nur denselben Hintergrund."""
        row = group.start
        if not (0 <= row < self._table.rowCount()):
            if group.check_overlay is not None:
                group.check_overlay.hide()
            return
        if group.check_overlay is None:
            group.check_overlay = _ReadonlyCellOverlay(lambda g=group: self._table.selectRow(g.start))
            group.check_overlay.setParent(self._table.viewport())
        overlay = group.check_overlay
        pal = current_palette()
        color = self._row_style_color(row) or pal.surface
        overlay.setStyleSheet(f"background-color: {color};")
        x = self._table.columnViewportPosition(COL_CHECK)
        width = self._table.columnWidth(COL_CHECK)
        y = self._table.rowViewportPosition(row)
        height = self._table.rowHeight(row)
        overlay.setGeometry(x, y, width, height)
        overlay.show()
        overlay.raise_()

    def _sync_all_header_overlays(self) -> None:
        for group in self._block_groups:
            self._sync_header_overlay(group)
            self._sync_duration_overlay(group)
            self._sync_check_overlay(group)

    def _dissolve_group_overlay(self, group: _BlockGroup) -> None:
        if group.overlay is not None:
            group.overlay.deleteLater()
            group.overlay = None
        if group.duration_overlay is not None:
            group.duration_overlay.deleteLater()
            group.duration_overlay = None
        if group.check_overlay is not None:
            group.check_overlay.deleteLater()
            group.check_overlay = None

    def _clear_block_groups(self) -> None:
        for group in self._block_groups:
            self._dissolve_group_overlay(group)
        self._block_groups = []

    def _toggle_group(self, group: _BlockGroup) -> None:
        group.collapsed = not group.collapsed
        self._apply_group_visibility(group)
        if group.collapsed and group.start < self._selected_row < group.start + group.count:
            # Die markierte Zeile wuerde sonst unsichtbar markiert bleiben.
            self._table.selectRow(group.start)
        self._revalidate_structure()

    def _reveal_row(self, row: int) -> None:
        """Klappt die Gruppe auf, falls `row` gerade darin verborgen ist --
        z.B. wenn der Runner (siehe on_step_started) eine Zeile innerhalb
        eines eingeklappten Bausteins erreicht, damit der Fortschritt
        sichtbar bleibt statt in einer verborgenen Zeile zu blinken."""
        group = self._group_containing(row)
        if group is not None and group.collapsed and row != group.start:
            group.collapsed = False
            self._apply_group_visibility(group)
            self._revalidate_structure()

    def _on_table_cell_clicked(self, row: int, column: int) -> None:
        if column != COL_NUM:
            return
        group = self._group_at_header(row)
        if group is not None:
            self._toggle_group(group)

    def _on_row_inserted(self, row_index: int) -> None:
        for group in self._block_groups:
            if row_index <= group.start:
                group.start += 1
            elif group.start < row_index < group.start + group.count:
                group.count += 1
                group.modified = True
                group.link = ""     # Zeilenzahl weicht vom Baustein ab: Kopie

    def _on_row_removed(self, row_index: int) -> None:
        remaining: list[_BlockGroup] = []
        for group in self._block_groups:
            if row_index < group.start:
                group.start -= 1
                remaining.append(group)
            elif row_index == group.start:
                # Kopfzeile entfernt -- Gruppierung loest sich auf.
                self._unhide_group_rows(group)
                self._dissolve_group_overlay(group)
            elif group.start < row_index < group.start + group.count:
                group.count -= 1
                group.link = ""     # Zeilenzahl weicht vom Baustein ab: Kopie
                if group.count > 1:
                    group.modified = True
                    remaining.append(group)
                else:
                    self._unhide_group_rows(group)
                    self._dissolve_group_overlay(group)
            else:
                remaining.append(group)
        self._block_groups = remaining

    # -- Lesen/Schreiben der Zeilen -------------------------------------------

    def _row_to_step(self, row: int) -> TestStep:
        number_item = self._table.item(row, COL_NUM)
        step_type = number_item.data(Qt.ItemDataRole.UserRole) or STEP_TYPE_ACTION
        if step_type == STEP_TYPE_ACTION:
            step = self._action_row_to_step(row)
        else:
            step = self._control_row_to_step(row, step_type)
        carried = number_item.data(ROLE_V3_FIELDS)
        if isinstance(carried, TestStep):
            step = carry_v3_fields(step, carried)
        if step_type == "monitor":
            # params["monitor"] pflegt der Dialog der Zeile; er ist massgeblich (andere params bleiben)
            step.params = {**step.params, "monitor": dict(self._table.cellWidget(row, COL_VALUE)._cond_params
                                                             .get("monitor") or {})}
        if step_type == "confirm":   # PI-71 a: das Textfeld der Zeile ist massgeblich
            step.params = {**step.params, "text": self._table.cellWidget(row, COL_ACTION).text().strip()}
        if step_type == "await_release":   # PI-74 a: Kennung aus dem Textfeld ("" = keine)
            key = self._table.cellWidget(row, COL_ACTION).text().strip()
            step.params = {k: v for k, v in {**step.params, "key": key}.items() if k != "key" or key}
        if step_type == STEP_TYPE_ACTION and (step.device_kind in ("uds", "xcp") or step.action == "RESTBUS_SET"):
            # UDS-Parameter (FT-1) pflegt der UDS-Dialog der Zeile; er ist massgeblich
            uds_page = self._table.cellWidget(row, COL_VALUE).widget(6)
            step.params = dict(getattr(uds_page, "_params", {}))
        elif step_type == STEP_TYPE_ACTION and step.action in SCOPE_ACTIONS:
            # Oszilloskop-Parameter (PI-72 a) pflegt der Dialog der Zeile; nur die der gewaehlten Aktion
            uds_page = self._table.cellWidget(row, COL_VALUE).widget(6)
            step.params = scope_steps.clean_params(step.action, getattr(uds_page, "_params", {}), step.device_kind)
        if step_type == STEP_TYPE_ACTION:
            # Anforderungen pflegt der Pruefungsdialog (FT-3); er ist fuer Aktionszeilen massgeblich
            check_page = self._table.cellWidget(row, COL_CHECK)
            params = getattr(check_page, "_check_params", {})
            if "requirements" in params:
                step.requirements = list(params["requirements"])
            refs = dict(getattr(check_page, "_refs", {}) or {})
            step.params = {k: v for k, v in (step.params or {}).items() if k != "refs"}
            if refs:
                step.params["refs"] = refs
        return step

    def set_restbus_db_provider(self, provider) -> None:
        """Restbus (FT-6): (can_id) -> cantools-Datenbank oder None (Auswahl im Schrittdialog)."""
        self._restbus_db_provider = provider

    def set_xcp_a2l_provider(self, provider) -> None:
        """XCP (FT-10): () -> A2l des Prueflings oder None (Objektauswahl im XCP-Dialog)."""
        self._xcp_a2l_provider = provider

    def _xcp_a2l(self):
        provider = getattr(self, "_xcp_a2l_provider", None)
        return provider() if provider is not None else None

    def set_uds_odx_provider(self, provider) -> None:
        """Von MainWindow: () -> ODX des eingestellten Pruefings (uds_odx.OdxDiag) oder None."""
        self._uds_odx_provider = provider

    def _uds_odx(self):
        provider = getattr(self, "_uds_odx_provider", None)
        return provider() if provider is not None else None

    def set_requirement_provider(self, provider) -> None:
        """Von MainWindow: () -> Liste der Anforderungs-IDs aus dem Register (Vervollstaendigung)."""
        self._requirement_provider = provider

    def _requirement_ids(self) -> list[str]:
        provider = getattr(self, "_requirement_provider", None)
        try:
            return list(provider()) if provider is not None else []
        except Exception:  # noqa: BLE001 -- ein kaputtes Register darf den Dialog nicht verhindern
            logger.exception("Anforderungsregister nicht lesbar")
            return []

    def _action_row_to_step(self, row: int) -> TestStep:
        device_combo: QComboBox = self._table.cellWidget(row, COL_DEVICE)
        action_combo: QComboBox = self._table.cellWidget(row, COL_ACTION)
        value_stack: QStackedWidget = self._table.cellWidget(row, COL_VALUE)
        value_spin: QDoubleSpinBox = value_stack.widget(0)
        arb_page: QWidget = value_stack.widget(1)
        can_page: QWidget = value_stack.widget(2)
        hil_page: QWidget = value_stack.widget(3)
        picoscope_page: QWidget = value_stack.widget(4)
        file_page: QWidget = value_stack.widget(5)
        duration_spin: QDoubleSpinBox = self._table.cellWidget(row, COL_DURATION)
        check_page = self._table.cellWidget(row, COL_CHECK)
        enabled_container = self._table.cellWidget(row, COL_ENABLED)
        enabled_check: QCheckBox = enabled_container.findChild(QCheckBox)

        kind, device_id = _parse_device_key(device_combo.currentData())
        action_code = action_combo.currentData() or ""
        params = arb_page._params
        can_params = can_page._params
        check_params = check_page._check_params
        # microHIL-Aktionen tragen ihren Wert (nur HIL_AOUT) in der eigenen
        # hil_page-Spinbox statt in value_spin; PicoScope-Aktionen tragen den
        # gewaehlten Spannungsbereichs-Code (siehe TestStep.value-Docstring)
        # aus picoscope_page._range_combo (siehe _build_action_row).
        if kind in ("hil", "fg", "battsim"):
            value = hil_page._value_spin.value()
        elif action_code in SCOPE_ACTIONS:
            value = 0.0   # PI-72 a: Einstellungen in params
        elif kind == "picoscope":
            value = float(picoscope_page._range_combo.currentData())
        else:
            value = value_spin.value()
        # Kanal-Slot: microHIL nutzt hil_page, PicoScope picoscope_page --
        # beide schreiben in dasselbe TestStep.hil_channel-Feld (siehe dessen
        # Docstring: generischer Kanal-Slot, Name historisch gewachsen).
        channel = picoscope_page._channel_combo.currentData() if kind == "picoscope" else hil_page._channel_spin.value()
        return TestStep(
            device_kind=kind,
            device_id=device_id,
            action=action_code,
            value=value,
            hil_channel=channel,
            duration=duration_spin.value(),
            enabled=enabled_check.isChecked(),
            arb_shape=params["shape"],
            arb_target=params["target"],
            arb_amplitude=params["amplitude"],
            arb_offset=params["offset"],
            arb_frequency=params["frequency"],
            arb_interval_ms=params["interval_ms"],
            arb_duty=params.get("duty", 0.5),
            can_id=can_params["id"],
            can_data=can_params["data"],
            can_extended=can_params["extended"],
            file_path=file_page._path if action_code == "JLINK_FLASH" else "",
            check_enabled=check_params["enabled"],
            check_field=check_params["field"],
            check_min=check_params["min"],
            check_max=check_params["max"],
            check_abort=check_params["abort"],
            store_var=check_params.get("store_var", ""),
        )

    def _control_row_to_step(self, row: int, step_type: str) -> TestStep:
        enabled = True
        enabled_container = self._table.cellWidget(row, COL_ENABLED)
        if enabled_container is not None:
            enabled_check = enabled_container.findChild(QCheckBox)
            if enabled_check is not None:
                enabled = enabled_check.isChecked()

        if step_type == "loop":
            count_spin: QSpinBox = self._table.cellWidget(row, COL_VALUE)
            return TestStep(step_type="loop", loop_count=count_spin.value(), enabled=enabled)

        if step_type == "monitor":
            return monitor_step(self._table.cellWidget(row, COL_VALUE)._cond_params, enabled)

        if step_type in ("while", "if"):
            container = self._table.cellWidget(row, COL_VALUE)
            params = container._cond_params
            return TestStep(
                step_type=step_type,
                enabled=enabled,
                max_iterations=params.get("max_iterations", 1000) if step_type == "while" else 1000,
                cond_source=params["cond_source"],
                cond_device_kind=params["cond_device_kind"],
                cond_device_id=params["cond_device_id"],
                cond_field=params["cond_field"],
                cond_op=params["cond_op"],
                cond_value=params["cond_value"],
                cond_time_ref=params["cond_time_ref"],
                cond_var=params["cond_var"],
                hil_channel=params.get("hil_channel", 1),
            )

        if step_type in ("set_var", "inc_var"):
            name_edit: QLineEdit = self._table.cellWidget(row, COL_ACTION)
            value_spin: QDoubleSpinBox = self._table.cellWidget(row, COL_VALUE)
            duration_spin: QDoubleSpinBox = self._table.cellWidget(row, COL_DURATION)
            return TestStep(
                step_type=step_type,
                enabled=enabled,
                var_name=name_edit.text().strip(),
                value=value_spin.value(),
                duration=duration_spin.value(),
            )

        if step_type == "wait":
            duration_spin: QDoubleSpinBox = self._table.cellWidget(row, COL_DURATION)
            return TestStep(step_type="wait", enabled=enabled, duration=duration_spin.value())

        if step_type == "confirm":   # Text in params["text"], siehe _row_to_step
            return TestStep(step_type="confirm", enabled=enabled)

        if step_type == "await_release":   # Kennung in params["key"], siehe _row_to_step
            duration_spin: QDoubleSpinBox = self._table.cellWidget(row, COL_DURATION)
            return TestStep(step_type="await_release", enabled=enabled, duration=duration_spin.value())

        if step_type == "on_abort":   # PI-76 a
            return TestStep(step_type="on_abort", enabled=enabled)

        if step_type == "wait_since":
            device_combo: QComboBox = self._table.cellWidget(row, COL_ACTION)
            action_combo: QComboBox = self._table.cellWidget(row, COL_VALUE)
            duration_spin: QDoubleSpinBox = self._table.cellWidget(row, COL_DURATION)
            kind, device_id = _parse_device_key(device_combo.currentData())
            return TestStep(step_type="wait_since", enabled=enabled, device_kind=kind, device_id=device_id,
                            action=action_combo.currentData() or "", duration=duration_spin.value())

        # "else"/"end": keine weiteren Felder.
        return TestStep(step_type=step_type)

    def steps(self) -> list[TestStep]:
        steps = [self._row_to_step(row) for row in range(self._table.rowCount())]
        for group in self._block_groups:
            if group.link and 0 <= group.start < len(steps):
                steps[group.start].link = {"block": group.link, "name": group.name, "count": group.count}
        return steps

    def meta(self) -> dict:
        """Ablauf-Eigenschaften (Format v3 "meta"), z.B. source_sink fuer die Verriegelung."""
        return dict(self._meta)

    def _content_key(self) -> str:
        payload = testcase_payload(self.steps(), meta=self._meta)
        payload.pop("devices", None)
        return json.dumps(payload, sort_keys=True, ensure_ascii=False)

    def mark_clean(self) -> None:
        """Aktueller Inhalt gilt als gespeichert (nach Laden/Speichern/Neu, beim Start)."""
        self._clean_key = self._content_key()
        self._loaded_link_digests = self._link_digests()

    def is_modified(self) -> bool:
        """Ungespeicherte Aenderungen im Editor? Ein Lauf ueber REST/MCP laedt sonst darueber (0.59.0)."""
        return getattr(self, "_clean_key", None) != self._content_key()

    def current_path(self) -> Path | None:
        return self._current_path

    def load_for_run(self, path: Path) -> str:
        """Laedt einen Ablauf ohne Rueckfrage-Dialog fuer einen Lauf ueber REST/MCP; "" = geladen,
        sonst der Fehler."""
        try:
            load_testcase(path)
        except (OSError, ValueError, TypeError) as exc:
            return str(exc)
        return "" if self._load_path(path) else tr("Laden fehlgeschlagen")

    def _edit_properties(self) -> None:
        dialog = TestcasePropertiesDialog(self._meta, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._meta = dialog.meta()

    # -- Speichern/Laden -----------------------------------------------------

    def _save_to_file(self) -> None:
        # Gemeinsamer Ordner auf dem Netzlaufwerk (PI-12 b), sonst lokal DEFAULT_DIR; mit geladenem
        # Ablauf startet der Dialog bei dieser Datei.
        start = str(self._current_path) if self._current_path else str(data_store.target_dir("testcases"))
        path_str, _ = QFileDialog.getSaveFileName(
            self, tr("Testablauf speichern"), start, tr("Testablauf (*.json)")
        )
        if not path_str:
            return
        path = Path(path_str)
        if path.suffix != ".json":
            path = path.with_suffix(".json")
        path = self._resolve_save_conflict(path)
        if path is None:
            return
        try:
            file_steps, known = self._steps_for_file(self.steps())
            save_steps(file_steps, path, known, self._meta)
        except OSError as exc:
            QMessageBox.critical(self, tr("Fehler beim Speichern"), str(exc))
            return
        self._current_path = path
        self._file_digest = _file_digest(path)
        self.mark_clean()

    # -- Verbund Pi + PC (PI-24 a, verbund_ids.py) -----------------------------------

    def set_verbund(self, own_host: str, partner_host: str, enabled: bool) -> None:
        """Von MainWindow: eigener Rechnername, Rechnername des Partners ("" = unbekannt), Verbund an?"""
        self._verbund = (own_host, partner_host, enabled)

    def _steps_for_file(self, steps: list[TestStep]) -> tuple[list[TestStep], dict]:
        """Mit aktivem Verbund bekommen auch eigene Geraete den eigenen Rechnernamen, damit die Datei
        am anderen Rechner dasselbe meint. Liefert (Schritte, Geraetenamen) fuer die Datei."""
        own, _partner, enabled = self._verbund
        if not enabled or not own:
            return steps, self._known_devices
        known = dict(self._known_devices)
        result = []
        for step in steps:
            step = dataclasses.replace(step)
            for attr in ("device_id", "cond_device_id"):
                old = getattr(step, attr)
                new = verbund_ids.qualify_local(old, own)
                if new != old and old in self._known_devices:
                    known[new] = self._known_devices[old]
                setattr(step, attr, new)
            result.append(step)
        return result, known

    def _localize_from_file(self, steps: list[TestStep], file_devices: dict) -> dict:
        """Rechnernamen aus der Datei aufloesen (aendert `steps`): eigener Rechner -> eigene ID,
        Partner bleibt "@Partner/ID". Liefert die Geraetenamen der Datei mit denselben IDs."""
        own, partner, _enabled = self._verbund
        local_ids = {d for d in self._known_devices if not verbund_ids.is_qualified(d)}
        mapping: dict[str, str] = {}
        for step in steps:
            for attr in ("device_id", "cond_device_id"):
                old = getattr(step, attr)
                new = verbund_ids.localize(old, own, partner, local_ids)
                if new != old:
                    mapping[old] = new
                    setattr(step, attr, new)
        return {mapping.get(device_id, device_id): entry for device_id, entry in file_devices.items()}

    # -- PI-30 a: Konfliktpruefung beim Speichern ----------------------------------
    # Pi und PC teilen sich den Ordner der Ablaeufe (PI-12 b). Wurde die geoeffnete Datei seither
    # anderswo geaendert, ueberschreibt "Speichern" das nicht stillschweigend.

    def _resolve_save_conflict(self, path: Path) -> Path | None:
        """Ziel nach der Konfliktpruefung: path, eine Kopie daneben oder None (abgebrochen)."""
        if (self._current_path is None or self._file_digest is None or not path.exists()
                or _same_file(path, self._current_path) is False):
            return path
        current = _file_digest(path)
        if current is None or current == self._file_digest:
            return path
        choice = self._ask_save_conflict(path)
        if choice == "overwrite":
            logger.warning("Testablauf %s: anderswo geändert, trotzdem überschrieben", path.name)
            return path
        if choice == "copy":
            copy = _free_copy_path(path)
            logger.info("Testablauf %s: anderswo geändert, als Kopie %s gespeichert", path.name, copy.name)
            return copy
        return None

    def _ask_save_conflict(self, path: Path) -> str:
        """"overwrite" | "copy" | "cancel" (eigene Methode, damit Pruefungen sie ersetzen koennen)."""
        try:
            changed = datetime.fromtimestamp(path.stat().st_mtime).strftime("%d.%m. %H:%M:%S")
        except OSError:
            changed = "?"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("Testablauf wurde geändert"))
        box.setText(tr("„{name}“ wurde seit dem Öffnen geändert (zuletzt {time}), vermutlich an einem "
                       "anderen Rechner. Überschreiben verwirft diese Änderungen.", name=path.name, time=changed))
        overwrite = box.addButton(tr("Überschreiben"), QMessageBox.ButtonRole.DestructiveRole)
        copy = box.addButton(tr("Als Kopie speichern"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("Abbrechen"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(copy)
        box.exec()
        clicked = box.clickedButton()
        return "overwrite" if clicked is overwrite else "copy" if clicked is copy else "cancel"

    def _load_from_file(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, tr("Testablauf laden"), str(data_store.target_dir("testcases")), tr("Testablauf (*.json)")
        )
        if not path_str:
            return
        self._load_path(Path(path_str))

    def _load_path(self, path: Path) -> bool:
        """Laedt einen Ablauf in den Editor (auch fuer die Ausfuehren-Ansicht im Touch-Profil)."""
        try:
            steps, meta, file_devices, problems = load_testcase_linked(path, data_store.target_dir("blocks"))
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.critical(self, tr("Fehler beim Laden"), str(exc))
            return False
        self._meta = meta
        self._current_path = path
        self._file_digest = _file_digest(path)
        self._dismiss_hint()
        file_devices = self._localize_from_file(steps, file_devices)
        self._report_remapped(remap_devices(steps, file_devices, self._known_devices), file_devices)

        self._table.setRowCount(0)
        self._clear_block_groups()
        for step in steps:
            self._insert_row(self._table.rowCount(), step)
        for index, step in enumerate(steps):
            if step.link:
                group = _BlockGroup(start=index, count=link_count(steps, index),
                                    name=str(step.link.get("name") or ""), link=str(step.link.get("block") or ""))
                self._block_groups.append(group)
                self._apply_group_visibility(group)
        if not steps:
            self._add_row_clicked()
        self._revalidate_structure()
        self._sync_run_view_test()
        self.mark_clean()
        if problems:
            self._set_status("{text}", kind="error", text="; ".join(problems))
        return True

    def refresh_linked_blocks(self) -> None:
        """Vor einem Lauf: hat sich eine verknuepfte Baustein-Datei seit dem Laden geaendert, den (unveraenderten)
        Ablauf neu laden, damit der Lauf den aktuellen Baustein ausfuehrt."""
        if self._current_path is None or self.is_modified() or not any(g.link for g in self._block_groups):
            return
        if self._link_digests() != self._loaded_link_digests:
            logger.info("Testablauf %s: verknüpfter Baustein geändert, neu geladen", self._current_path.name)
            self._load_path(self._current_path)

    def _link_digests(self) -> dict:
        blocks = data_store.target_dir("blocks")
        return {group.link: _file_digest(block_path(group.link, blocks))
                for group in self._block_groups if group.link}

    # -- Ausfuehren-Ansicht (Touch-Profil, touch_run_view.py) ---------------------

    # -- Hinweis "Noch kein Testablauf" (PI-22 a) ------------------------------

    def hint_visible(self) -> bool:
        """Steht der Hinweis gerade (nicht ausgeblendet)? Fuer Pruefskripte."""
        return not self._hint_dismissed

    def _refresh_hint(self) -> None:
        if not hasattr(self, "_hint_box"):
            return
        self._hint_box.setVisible(not self._hint_dismissed)
        if self._hint_dismissed:
            return
        pal = current_palette()
        self._hint_title.setText(tr("Noch kein Testablauf"))
        self._hint_text.setText(str(data_store.target_dir("testcases")))   # Ordner der Ablaeufe, ohne Erklaertext
        self._hint_icon.setPixmap(qta.icon("mdi.playlist-edit", color=pal.text_muted).pixmap(32, 32))
        self._hint_title.setStyleSheet("font-weight: bold;")
        self._hint_text.setStyleSheet(f"color: {pal.text_muted};")
        self._hint_box.setStyleSheet(
            f"QFrame#testcaseEmptyHint {{ background: {pal.surface_alt}; border: 1px solid {pal.border};"
            f" border-radius: 6px; }}")

    def _dismiss_hint(self) -> None:
        if self._hint_dismissed:
            return
        self._hint_dismissed = True
        self._hint_box.setVisible(False)

    def _new_testcase(self) -> None:
        """Knopf "Neuer Ablauf" (Review KN-5): Tabelle auf eine leere Startzeile, keine Datei mehr
        zugeordnet (Speichern fragt nach einem neuen Namen). Mit Inhalt vorher nachfragen."""
        has_content = self._current_path is not None or self._table.rowCount() > 1
        if has_content and QMessageBox.question(
                self, tr("Neuer Ablauf"),
                tr("Den aktuellen Ablauf schließen und einen neuen beginnen? Nicht gespeicherte Änderungen gehen "
                   "verloren.")) != QMessageBox.StandardButton.Yes:
            return
        self._table.blockSignals(True)
        self._table.setRowCount(0)
        self._table.blockSignals(False)
        self._clear_block_groups()
        self._clear_all_row_colors()
        self._selected_row = -1   # sonst fuegt _add_row_clicked hinter der alten Auswahl ein (Zeile 1 leer)
        self._meta = dict(NEW_TESTCASE_META)
        self._current_path = None
        self._file_digest = None
        self._add_row_clicked()
        self._revalidate_structure()
        self._sync_run_view_test()
        self.mark_clean()
        self._dismiss_hint()
        if self._table.rowCount() > 0:
            self._table.selectRow(0)
            widget = self._table.cellWidget(0, COL_DEVICE)
            (widget or self._table).setFocus()

    def _on_focus_changed(self, _old, new) -> None:
        if not self._hint_dismissed and new is not None and (
                new is self._table or self._table.isAncestorOf(new)):
            self._dismiss_hint()

    def _check_touch(self) -> None:
        touch = ThemeManager.instance().touch
        if touch == self._touch:
            return
        self._touch = touch
        self._page_stack.setCurrentWidget(self._run_view if touch else self._editor_page)
        # Die verborgene Seite zaehlt sonst bei der Mindestgroesse mit (QStackedWidget nimmt die groesste):
        # der Editor verlangte mit 14-px-Schrift 904 px -> Fenster breiter als 1024 px (GUI-Review UX-6)
        hidden, shown = (self._editor_page, self._run_view) if touch else (self._run_view, self._editor_page)
        hidden.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        shown.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        if touch:
            self._refresh_run_view_files()
            self._sync_run_view_test()

    def _refresh_run_view_files(self) -> None:
        folder = data_store.target_dir("testcases")
        try:
            files = sorted(folder.glob("*.json"), key=lambda p: p.stem.lower())
        except OSError:
            files = []
        self._run_view.set_files(folder, files, self._current_path)

    def _on_run_view_file(self, path: Path) -> None:
        if self._is_running:
            return
        self._load_path(path)

    def _sync_run_view_test(self) -> None:
        if not hasattr(self, "_run_view"):
            return
        if self._current_path is None:
            self._run_view.set_test(None, [])
        else:
            self._run_view.set_test(self._current_path.stem, [self._describe_step(s) for s in self.steps()])
        self._sync_run_view_buttons()

    def _sync_run_view_buttons(self) -> None:
        if hasattr(self, "_run_view"):
            self._run_view.set_running(self._is_running, self._run_button.isEnabled() and self._current_path is not None)

    def _wait_since_device(self, step: TestStep) -> str:
        """Anzeigename des Geraets eines "Warten seit"-Schritts ("" = automatisch, wie wait_since_summary)."""
        return self._device_display(step.device_kind, step.device_id) if step.device_id else ""

    def _describe_step(self, step: TestStep) -> str:
        """Eine Zeile je Schritt fuer die Ausfuehren-Ansicht."""
        if step.step_type == "confirm":
            return f"{tr(CONTROL_STEP_LABELS['confirm'])}: {confirm_text(step) or '–'}"
        if step.step_type == "wait_since":
            return f"{tr('Warten')} {wait_since_summary(step, self._wait_since_device(step))}"
        if step.step_type == "await_release":
            return f"{tr(CONTROL_STEP_LABELS['await_release'])} {release_summary(step)}"
        if step.step_type in CONTROL_STEP_LABELS and step.step_type not in ("wait", "set_var", "inc_var"):
            text = tr(CONTROL_STEP_LABELS[step.step_type])
            if step.step_type == "loop":
                text += f" ({step.loop_count}×)"
            elif step.step_type == "monitor":
                text += f": {monitor_summary(step)}"
            return text
        if step.step_type == "wait":
            return tr("Warten ({duration:g} s)", duration=step.duration)
        if step.step_type in ("set_var", "inc_var"):
            return f"{step.var_name} {'=' if step.step_type == 'set_var' else '+='} {step.value:g}"
        if step.step_type == "end":
            return tr("Ende")
        device = self._device_display(step.device_kind, step.device_id)
        text = f"{device} – {action_label(step.device_kind, step.action)}"
        if step.action == "CAN_SEND":
            text += f" (0x{step.can_id:X}: {step.can_data or '–'})"
        elif step.action == "RESTBUS_SET":
            from testcase_model import restbus_summary
            text += f" ({restbus_summary(step)})"
        elif step.action in SCOPE_ACTIONS:   # PI-72 a
            text += f" ({scope_steps.summary(step.action, step.params, step.device_kind)})"
        elif not is_arb_action(step.action) and step.value:
            text += f" ({step.value:g})"
        if step.duration and step.step_type == STEP_TYPE_ACTION:
            text += " · " + tr("{duration:g} s", duration=step.duration)
        return text

    # -- Wiederverwendbare Bausteine ------------------------------------------
    #
    # Ein Baustein ist ein benannter, in sich strukturell ausgeglichener
    # Ausschnitt eines Testablaufs (siehe SaveBlockDialog), der in einem
    # eigenen Verzeichnis (BLOCKS_DIR) abgelegt und spaeter an beliebiger
    # Stelle -- auch in einem ganz anderen Testablauf -- wieder eingefuegt
    # werden kann, statt haeufige Schrittfolgen (z.B. ein Entladeprofil)
    # jedes Mal neu aufzubauen.

    def _save_block(self) -> None:
        steps = self.steps()
        if not steps:
            return
        dialog = SaveBlockDialog(steps, self._selected_row, parent=self)
        if dialog.exec() != SaveBlockDialog.DialogCode.Accepted:
            return
        name = dialog.block_name()
        block_steps = dialog.selected_steps()

        default_path = data_store.target_dir("blocks") / f"{_sanitize_filename(name)}.json"
        path_str, _ = QFileDialog.getSaveFileName(
            self, tr("Baustein speichern"), str(default_path), tr("Baustein (*.json)")
        )
        if not path_str:
            return
        path = Path(path_str)
        if path.suffix != ".json":
            path = path.with_suffix(".json")
        try:
            file_steps, known = self._steps_for_file(block_steps)
            save_block(file_steps, name, path, known)
        except OSError as exc:
            QMessageBox.critical(self, tr("Fehler beim Speichern"), str(exc))

    def _insert_block_from_file(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, tr("Baustein einfügen"), str(data_store.target_dir("blocks")), tr("Baustein (*.json)")
        )
        if not path_str:
            return
        try:
            name, block_steps = load_block(Path(path_str))
            file_devices = load_device_map(Path(path_str))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            QMessageBox.critical(self, tr("Fehler beim Laden"), str(exc))
            return
        if not block_steps:
            return
        file_devices = self._localize_from_file(block_steps, file_devices)
        self._report_remapped(remap_devices(block_steps, file_devices, self._known_devices), file_devices)

        index = self._insert_at_selection()
        for offset, step in enumerate(block_steps):
            self._insert_row(index + offset, step)

        # Verknuepft (0.61.2, PI-49 b): auch ein einzelner Schritt ist eine Gruppe, damit der Verweis
        # mitgespeichert wird; "Verknüpfung lösen" macht daraus eine bearbeitbare Kopie.
        group = _BlockGroup(start=index, count=len(block_steps), name=name,
                            link=block_ref(Path(path_str), data_store.target_dir("blocks")))
        self._block_groups.append(group)
        self._apply_group_visibility(group)

        self._table.selectRow(index)
        self._revalidate_structure()

    def _unlink_selected_block(self) -> None:
        group = self._group_containing(self._selected_row)
        if group is None or not group.link:
            return
        group.link = ""
        self._revalidate_structure()

    def _apply_link_locks(self) -> None:
        """Zeilen verknuepfter Bausteine sperren (Zellen-Widgets aus), andere freigeben. Die Kopfzeile zeigt
        "Baustein (verknüpft)" (_sync_header_overlay)."""
        linked = {row: group for group in self._block_groups if group.link
                  for row in range(group.start, group.start + group.count)}
        for row in range(self._table.rowCount()):
            group = linked.get(row)
            for col in range(1, self._table.columnCount()):
                widget = self._table.cellWidget(row, col)
                if widget is None:
                    continue
                locked_before = getattr(widget, "_link_prev_enabled", None) is not None
                if group is not None and not locked_before:
                    widget._link_prev_enabled = widget.isEnabled()
                    widget.setEnabled(False)
                elif group is None and locked_before:
                    widget.setEnabled(widget._link_prev_enabled)
                    widget._link_prev_enabled = None
        self._update_unlink_enabled()

    def _update_unlink_enabled(self) -> None:
        group = self._group_containing(self._selected_row)
        self._block_unlink_button.setEnabled(not self._is_running and group is not None and bool(group.link))

    def current_testcase_name(self) -> str:
        return self._current_path.stem if self._current_path else tr("Unbenannt")

    def current_variant(self) -> str:
        """Gewaehlte Variante (FT-5, Name im Ordner "varianten"; "" = keine)."""
        return getattr(self, "_variant_name", "")

    def set_variant(self, name: str) -> None:
        self._variant_name = name or ""
        self.reload_variants()

    def reload_variants(self) -> None:
        """Variantenliste, Rollen und Parameternamen neu aus dem Ordner lesen (Start, nach dem Dialog)."""
        try:
            found, _problems = variants.list_variants(data_store.target_dir(variants.FOLDER))
        except OSError:
            found = []
        self._variant_roles = variants.known_roles(found)
        self._variant_vars = variants.known_vars(found)
        combo = self._variant_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(tr("(keine Variante)"), "")
        for variant in found:
            combo.addItem(variant.name, variant.name)
        if self._variant_name and combo.findData(self._variant_name) < 0:
            combo.addItem(tr("{name} (fehlt)", name=self._variant_name), self._variant_name)
        combo.setCurrentIndex(max(0, combo.findData(self._variant_name)))
        combo.blockSignals(False)
        self._refresh_device_combos()

    def _on_variant_selected(self, _index: int) -> None:
        name = self._variant_combo.currentData() or ""
        if name != self._variant_name:
            self._variant_name = name
            self.variant_changed.emit(name)

    def _edit_variants(self) -> None:
        from variant_dialog import VariantDialog
        dialog = VariantDialog(data_store.target_dir(variants.FOLDER), self._known_devices, self)
        dialog.exec()
        self.reload_variants()

    def _parameter_names(self) -> list[str]:
        """Parameter der Varianten und Variablen des Ablaufs (Auswahl im Dialog "Werte aus Parametern")."""
        names = set(self._variant_vars)
        for row in range(self._table.rowCount()):
            try:
                step = self._row_to_step(row)
            except Exception:  # noqa: BLE001 -- halbfertige Zeile
                continue
            for name in (step.var_name, step.store_var, step.cond_var):
                if name:
                    names.add(name)
        return sorted(names)

    def _pick_pdf_path(self) -> None:
        path_str, _ = QFileDialog.getSaveFileName(
            self, tr("Report als PDF exportieren"), str(data_store.target_dir("reports")), tr("PDF (*.pdf)")
        )
        if not path_str:
            return
        path = Path(path_str)
        if path.suffix.lower() != ".pdf":
            path = path.with_suffix(".pdf")
        self.export_report_pdf_to.emit(path)

    def set_report_available(self, available: bool) -> None:
        self._report_available = available
        self._report_button.setEnabled(available and not self._is_running)

    # -- Struktur-Validierung (Schleifen/If/While-Verschachtelung) --------------
    #
    # Nach jeder Zeilenmutation neu berechnet: Einrueckungstiefe je Zeile
    # (Anzeige ueber padding-left am Label/Combo in Spalte 1, siehe
    # _apply_row_style), "Ende (Schleife/Solange/Wenn)"-Beschriftung, und ob
    # der Start-Button ueberhaupt gedrueckt werden darf. testcase_runner.start()
    # validiert zusaetzlich als Backstop (Dateien koennen von Hand bearbeitet
    # oder aus einer aelteren Programmversion geladen worden sein).

    def _revalidate_structure(self) -> None:
        self._renumber_rows()
        self._apply_link_locks()
        steps = self.steps()
        matching, depths, errors = validate_structure(steps)
        error_by_row = dict(errors)
        end_kind_labels = {"loop": tr("Schleife"), "while": tr("Solange"), "if": tr("Wenn"),
                           "monitor": tr("Überwachen"), "on_abort": tr("Abbruch-Block")}

        # group_member_rows markiert die Zeilen INNERHALB eines (auf- oder
        # eingeklappten) Bausteins (ohne die Kopfzeile selbst) -- sie werden
        # als ganze Zeile nach rechts verschoben (siehe
        # _apply_member_row_shifts), unabhaengig von der hier berechneten
        # Schleifen/If-Verschachtelungstiefe.
        group_by_header = {group.start: group for group in self._block_groups}
        group_member_rows: set[int] = set()
        for group in self._block_groups:
            group_member_rows.update(range(group.start + 1, group.start + group.count))

        for row in range(self._table.rowCount()):
            step = steps[row]
            col1 = self._table.cellWidget(row, COL_DEVICE)
            if col1 is None:
                continue
            col1._indent_depth = depths[row] if row < len(depths) else 0
            col1._structure_error = row in error_by_row
            if row in error_by_row:
                col1.setToolTip(error_by_row[row])
            elif step.step_type == "end" and row in matching:
                suffix = end_kind_labels.get(steps[matching[row].start_index].step_type, "")
                col1.setText(tr("Ende ({kind})", kind=suffix) if suffix else tr("Ende"))
                col1.setToolTip("")
            elif step.step_type in ("while", "if"):
                col1.setToolTip("")
            else:
                col1.setToolTip("")

        self._refresh_abort_chip(steps, not errors)
        self._structure_ok = not errors
        if errors:
            self._run_button.setToolTip(
                tr("Struktur unvollständig: {message}", message=error_by_row[errors[0][0]])
            )
        else:
            self._run_button.setToolTip(tr("Start"))
        self._update_run_enabled()

        # Klapp-Pfeil (Kopfzeile einer Baustein-Gruppe) bzw. keine Markierung
        # in Spalte "#" -- siehe _on_table_cell_clicked fuer den Klick-Handler.
        pal = current_palette()
        for row in range(self._table.rowCount()):
            number_item = self._table.item(row, COL_NUM)
            if number_item is None:
                continue
            group = group_by_header.get(row)
            if group is not None:
                icon_name = "mdi.chevron-right" if group.collapsed else "mdi.chevron-down"
                number_item.setIcon(qta.icon(icon_name, color=pal.text))
                number_item.setToolTip(
                    tr(
                        "Baustein „{name}“ ({n} Schritte) -- zum Ein-/Ausklappen klicken",
                        name=group.name, n=group.count,
                    )
                )
            elif row in group_member_rows:
                number_item.setIcon(QIcon())
                number_item.setToolTip(
                    tr("Teil des Bausteins „{name}“", name=self._group_containing(row).name)
                )
            else:
                number_item.setIcon(QIcon())
                number_item.setToolTip("")

        self._sync_all_header_overlays()

        for row in range(self._table.rowCount()):
            self._apply_row_style(row)

        # Rechtsversatz der kompletten Mitgliederzeilen zuletzt -- die
        # Zellen-Widgets muessen dafuer bereits ihre endgueltige Zeilen-/
        # Spaltenzuordnung haben (siehe _apply_member_row_shifts).
        self._apply_member_row_shifts()

    def abort_chip_text(self) -> str:
        """Text der Anzeige "Beim Abbruch aus: …" (fuer Pruefungen)."""
        return self._abort_chip.text()

    def _refresh_abort_chip(self, steps: list[TestStep], structure_ok: bool) -> None:
        """PI-76 a/PI-79 a: kompakte Zeile, was ein Abbruch abschaltet -- ohne Block die Geraete, die der Ablauf
        schaltet, mit Block dessen Geraete. Einzelheiten (Regel, Ausloeser, Rueckfall) im Tooltip."""
        if not hasattr(self, "_abort_chip"):
            return
        names = lambda pairs: ", ".join(self._device_display(kind, device_id) for kind, device_id in pairs)
        switched = switched_devices(steps) if structure_ok else []
        block = abort_block_steps(steps) if structure_ok else []
        if block:
            devices = abort_block_devices(steps)
            text = tr("Abbruch-Block: {devices}", devices=names(devices) or "–")
            tip = [tr("Beim Abbruch (Stopp, Fehler, verletzte Prüfung, Abbrechen, Freigabe-Höchstzeit, "
                      "Verbindungsverlust) laufen die Schritte des Abbruch-Blocks der Reihe nach, höchstens "
                      "{seconds:g} s. Andere Geräte bleiben, wie sie sind.", seconds=ABORT_BLOCK_MAX_S),
                   tr("Scheitert ein Schritt, werden danach die Geräte abgeschaltet, die der Ablauf schaltet: "
                      "{devices}", devices=names(switched) or "–")]
        else:
            text = tr("Beim Abbruch aus: {devices}", devices=names(switched) or "–")
            tip = [tr("Beim Abbruch werden die Geräte abgeschaltet, die der Ablauf schaltet, dazu das Gerät, "
                      "das den Abbruch auslöst. Nur gelesene Geräte bleiben, wie sie sind.")]
        tip.append(tr("Sicherheitsabschaltung: ohne Abbruch-Block die Geräte des Ablaufs und das auslösende. "
                      "ALLE AUS schaltet weiterhin alles ab."))
        self._abort_chip.setText(text)
        self._abort_chip.setToolTip("\n".join(tip))
        pal = current_palette()
        self._abort_chip.setStyleSheet(f"color: {pal.text_muted}; border: 1px solid {pal.text_muted};"
                                       " border-radius: 8px; padding: 1px 8px;")
        self._abort_chip.setVisible(any(s.step_type == STEP_TYPE_ACTION for s in steps))

    def _update_run_enabled(self) -> None:
        self._run_button.setEnabled(not self._is_running and self._structure_ok)
        self._sync_run_view_buttons()

    # -- Ausfuehrung -----------------------------------------------------------

    def set_running(self, running: bool) -> None:
        self._is_running = running
        self._stop_button.setEnabled(running)
        self._pause_button.setEnabled(running)
        self._step_button.setEnabled(running)
        self._break_button.setEnabled(not running)
        self._run_from_button.setEnabled(not running)
        if not running:
            self._set_paused_ui(False)
        self._table.setEnabled(not running)
        for button in (
            self._add_button,
            self._remove_button,
            self._up_button,
            self._down_button,
            self._new_button,
            self._load_button,
            self._save_button,
            self._block_save_button,
            self._block_insert_button,
            self._props_button,
        ):
            button.setEnabled(not running)
        self._update_unlink_enabled()
        self._report_button.setEnabled(self._report_available and not running)
        self._update_run_enabled()

    # -- Debuggen (FT-12) ------------------------------------------------------------

    def breakpoints(self) -> set[int]:
        rows = set()
        for row in range(self._table.rowCount()):
            item = self._table.item(row, COL_NUM)
            if item is not None and item.data(ROLE_BREAKPOINT):
                rows.add(row)
        return rows

    def set_breakpoint(self, row: int, on: bool) -> None:
        item = self._table.item(row, COL_NUM)
        if item is None:
            return
        item.setData(ROLE_BREAKPOINT, bool(on))
        item.setIcon(qta.icon("mdi.circle", color=current_palette().danger) if on else QIcon())
        item.setToolTip(tr("Haltepunkt") if on else "")

    def _toggle_breakpoint(self) -> None:
        row = self._selected_row
        if row < 0 or row >= self._table.rowCount():
            self._set_status("Erst eine Zeile markieren", "error")
            return
        self.set_breakpoint(row, row not in self.breakpoints())

    def _on_run_from_clicked(self) -> None:
        row = self._selected_row
        if row < 0:
            self._set_status("Erst eine Zeile markieren", "error")
            return
        self.run_from_requested.emit(row)

    def _on_pause_clicked(self) -> None:
        if self._paused:
            self.resume_requested.emit(False)
        else:
            self.pause_requested.emit()

    def _set_paused_ui(self, paused: bool) -> None:
        self._paused = paused
        self._pause_button.set_icon("mdi.play" if paused else "mdi.pause")
        self._pause_button.setToolTip(tr("Weiter") if paused else tr("Anhalten"))
        if not paused:
            self._debug_label.setVisible(False)

    def on_paused(self, index: int, snapshot: dict) -> None:
        """Runner angehalten vor Schritt `index`: Zeile zeigen, Variablen und letzte Messwerte darunter."""
        self._set_paused_ui(True)
        if 0 <= index < self._table.rowCount():
            self._reveal_row(index)
        self._set_status("Angehalten vor Schritt {index}", index=index + 1)
        variables = snapshot.get("vars") or {}
        values = snapshot.get("values") or {}
        lines = []
        if variables:
            lines.append(tr("Variablen: ") + ", ".join(f"{k} = {v:g}" for k, v in sorted(variables.items())))
        else:
            lines.append(tr("Variablen: keine"))
        if values:
            shown = sorted(values.items())[:24]
            lines.append(tr("Letzte Messwerte: ") + "; ".join(
                f"{name} = {value:g}{(' ' + unit) if unit else ''} ({age:.1f} s)" for name, (value, unit, age)
                in shown) + (" …" if len(values) > len(shown) else ""))
        self._debug_label.setText("\n".join(lines))
        self._debug_label.setVisible(True)

    def on_resumed(self) -> None:
        self._set_paused_ui(False)
        self._set_status("Läuft…")

    def on_run_started(self) -> None:
        self._clear_all_row_colors()
        self._iteration_text = ""
        self._report_available = False
        self.set_running(True)
        self._run_view.set_progress(-1)
        self._set_status("Läuft…")

    def on_iteration_changed(self, _row: int, iteration: int, total: int) -> None:
        # Nur die innerste gerade aktive Schleife/While wird angezeigt (siehe
        # testcase_runner.iteration_changed) -- bei verschachtelten Schleifen
        # ein bewusster Kompromiss statt einer vollen Stack-Anzeige.
        if total:
            self._iteration_text = tr("(Durchlauf {i}/{n})", i=iteration, n=total)
        else:
            self._iteration_text = tr("(Durchlauf {i})", i=iteration)

    def on_step_started(self, index: int, step: TestStep) -> None:
        self._reveal_row(index)
        self._start_blink(index)
        self._run_view.set_progress(index)
        total = self._table.rowCount()
        if step.step_type == "monitor":
            self._set_status("Schritt {index}/{total}: Überwachen – {detail} {iter}", index=index + 1, total=total,
                             detail=monitor_summary(step), iter=self._iteration_text)
            return
        if step.step_type in ("set_var", "inc_var"):
            op = "=" if step.step_type == "set_var" else "+="
            detail = f"{step.var_name} {op} {step.value:g}"
            self._set_status(
                "Schritt {index}/{total}: {detail} {iter}",
                index=index + 1, total=total, detail=detail, iter=self._iteration_text,
            )
            return
        if step.step_type == "wait":
            self._set_status(
                "Schritt {index}/{total}: Warten ({duration:g} s) {iter}",
                index=index + 1, total=total, duration=step.duration, iter=self._iteration_text,
            )
            return
        if step.step_type == "confirm":
            self._set_status("Schritt {index}/{total}: wartet auf Bestätigung – {prompt} {iter}", index=index + 1,
                             total=total, prompt=confirm_text(step) or "–", iter=self._iteration_text)
            return
        if step.step_type == "await_release":
            self._set_status("Schritt {index}/{total}: wartet auf Freigabe {detail} {iter}", index=index + 1,
                             total=total, detail=release_summary(step), iter=self._iteration_text)
            return
        if step.step_type == "wait_since":
            self._set_status("Schritt {index}/{total}: Warten {detail} {iter}", index=index + 1, total=total,
                             detail=wait_since_summary(step, self._wait_since_device(step)),
                             iter=self._iteration_text)
            return
        label = action_label(step.device_kind, step.action)
        device_display = self._device_display(step.device_kind, step.device_id)
        if is_arb_action(step.action):
            target_label = action_label(step.device_kind, step.arb_target)
            detail = (arb_summary(step.arb_shape, target_label, step.arb_offset, step.arb_amplitude,
                                  step.arb_frequency) + f", {step.duration:g} s")
        elif step.action == "CAN_SEND":
            id_text = f"0x{step.can_id:X}" if step.can_extended else f"0x{step.can_id:03X}"
            detail = f"ID {id_text}: {step.can_data or '–'}"
        elif step.action.startswith("RESTBUS_"):
            from testcase_model import restbus_summary
            detail = restbus_summary(step)
        elif step.device_kind == "hil":
            if step.action == "HIL_AOUT":
                detail = tr("Kanal {ch}: {value:g} mV", ch=step.hil_channel, value=step.value)
            else:
                detail = tr("Kanal {ch}", ch=step.hil_channel)
        elif step.device_kind == "fg":
            detail = tr("Kanal {ch}", ch=step.hil_channel)
            if step.action not in VALUELESS_ACTIONS:   # auch Modulation/Last (1.0.2)
                detail += f": {step.value:g}"
        elif step.device_kind == "battsim":
            detail = battsim_step_detail(step)
        elif step.device_kind == "dmm":
            detail = dmm_step_detail(step)
        elif step.action in SCOPE_ACTIONS:
            detail = scope_steps.summary(step.action, step.params, step.device_kind)
        elif step.device_kind == "picoscope":
            ch = "A" if step.hil_channel != 2 else "B"
            range_name = _PICO_RANGE_BY_CODE.get(int(step.value), "?")
            detail = tr("Kanal {ch}, {range}", ch=ch, range=range_name)
        elif step.device_kind == "jlink":
            detail = Path(step.file_path).name if step.action == "JLINK_FLASH" else "–"
        elif step.device_kind == "uds":
            import uds_steps
            detail = uds_steps.summary(step.action, step.params) or "–"
        else:
            detail = f"{step.value}"
        self._set_status(
            "Schritt {index}/{total}: {device} – {action} ({detail}) {iter}",
            index=index + 1,
            total=total,
            device=device_display,
            action=label,
            detail=detail,
            iter=self._iteration_text,
        )

    def on_abort_step_started(self, index: int, step: TestStep) -> None:
        """PI-76 a: Schritt des Abbruch-Blocks laeuft -- Zeile markieren, Status "Abbruch-Block: …"."""
        if not 0 <= index < self._table.rowCount():
            return
        self._reveal_row(index)
        self._start_blink(index)
        detail = (tr("Warten ({duration:g} s)", duration=step.duration) if step.step_type == "wait" else
                  f"{self._device_display(step.device_kind, step.device_id)} – "
                  f"{action_label(step.device_kind, step.action)}")
        self._set_status("Abbruch-Block, Schritt {index}: {detail}", index=index + 1, detail=detail)

    # -- Bestaetigungsschritt (PI-71 a) ---------------------------------------------

    def on_confirm_requested(self, index: int, text: str) -> None:
        """Runner wartet auf "Weiter"/"Abbrechen": Rueckfrage zeigen (nicht modal, ALLE AUS bleibt bedienbar)."""
        from confirm_dialog import ConfirmStepDialog

        self._close_confirm_dialog()
        dialog = ConfirmStepDialog(index + 1, text, parent=self.window())
        dialog.answered.connect(self._on_confirm_answered)
        dialog.finished.connect(dialog.deleteLater)
        self._confirm_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        self.notify_requested.emit(tr("Bestätigung nötig"), text or tr("Weiter?"))

    def confirm_dialog(self):
        """Offene Rueckfrage oder None (fuer Pruefungen)."""
        return self._confirm_dialog

    def _on_confirm_answered(self, accepted: bool) -> None:
        self._confirm_dialog = None
        self.confirm_answered.emit(accepted)
        if not accepted:
            self._on_stop_clicked()   # wie der Stopp-Knopf: Abbruch-Block bzw. geschaltete Geraete aus (PI-76 a)

    def _close_confirm_dialog(self) -> None:
        dialog, self._confirm_dialog = self._confirm_dialog, None
        if dialog is not None:
            dialog.dismiss()

    def on_step_result(self, index: int, passed: bool, value: float) -> None:
        self._checks_total += 1
        if not passed:
            self._checks_failed += 1
        self._check_results[index] = self._check_results.get(index, True) and passed
        self._apply_row_style(index)
        check_page = self._table.cellWidget(index, COL_CHECK)
        summary_label = getattr(check_page, "_summary_label", None)
        if summary_label is not None:
            summary_label.setToolTip(tr("Gemessen: {value:g}", value=value))
        group = self._group_containing(index)
        if group is not None:
            self._update_block_check_aggregate(group)
            self._apply_row_style(group.start)

    def _update_block_check_aggregate(self, group: _BlockGroup) -> None:
        """Fasst die Pruefergebnisse aller Schritte eines Bausteins zu einem
        Gesamtergebnis fuer dessen Kopfzeile zusammen (gruen nur, wenn ALLE
        bislang ausgewerteten Unter-Pruefungen bestanden haben) -- dieses
        Aggregat wird wie ein normales Zeilenergebnis in _check_results
        abgelegt, damit die vorhandene Faerbe-/Overlay-Logik
        (_row_style_color/_apply_row_style) es ohne Sonderfall fuer die
        Kopfzeile mitbehandelt. Schritte ohne aktive Pruefung liefern nie
        einen Eintrag in _check_results und fliessen daher nicht ein --
        ohne jede Pruefung im Baustein bleibt die Kopfzeile ungefaerbt."""
        rows_with_result = [
            row for row in range(group.start, group.start + group.count)
            if row in self._check_results
        ]
        if not rows_with_result:
            return
        self._check_results[group.start] = all(self._check_results[row] for row in rows_with_result)

    def on_run_finished(self) -> None:
        self._close_confirm_dialog()
        self._stop_blink()
        self._iteration_text = ""
        self.set_running(False)
        if self._checks_total:
            if self._checks_failed:
                self._set_status(
                    "Fertig – NICHT bestanden ({failed}/{total} Prüfungen fehlgeschlagen)",
                    kind="error",
                    failed=self._checks_failed,
                    total=self._checks_total,
                )
            else:
                self._set_status(
                    "Fertig – BESTANDEN ({total} Prüfungen)",
                    kind="success",
                    total=self._checks_total,
                )
        else:
            self._set_status("Fertig")
        self.notify_requested.emit(tr("Testlauf beendet"), self._status_label.text())

    def on_run_stopped(self) -> None:
        self._close_confirm_dialog()
        self._stop_blink()
        self._iteration_text = ""
        self.set_running(False)
        self._set_status("Gestoppt")

    def on_step_failed(self, index: int, message: str) -> None:
        self._close_confirm_dialog()
        self._reveal_row(index)
        self._stop_blink()
        self._error_row = index
        self._apply_row_style(index)
        # Ablauf ist intern zwar schon gestoppt, aber der Fehler bleibt sichtbar
        # (rote Zeile) und die Bedienelemente gesperrt, bis er ueber "Stop"
        # quittiert wird -- set_running(True) haelt dafuer den Stop-Button aktiv.
        self.set_running(True)
        total = self._table.rowCount()
        self._set_status(
            "Fehler bei Schritt {index}/{total}: {message} — mit Stop quittieren",
            kind="error",
            index=index + 1,
            total=total,
            message=message,
        )
        self.notify_requested.emit(tr("Testlauf-Fehler"), self._status_label.text())

    def _on_stop_clicked(self) -> None:
        self._close_confirm_dialog()
        self.stop_requested.emit()
        self._stop_blink()
        self._iteration_text = ""
        self._clear_all_row_colors()
        self.set_running(False)
        self._set_status("Gestoppt")

    # -- Auswahl-/Blink-/Fehleranzeige -----------------------------------------
    #
    # Eine Zeile kann gleichzeitig "ausgewaehlt" (Klick des Nutzers), "aktiv"
    # (blinkt gruen waehrend der Ausfuehrung) und/oder "fehlgeschlagen" (rot,
    # bis per Stop quittiert) sein. _row_style_color() loest das nach fester
    # Prioritaet auf (Fehler > Blinken > Auswahl), damit sich die Zustaende
    # nicht gegenseitig unbeabsichtigt ueberschreiben -- z.B. darf ein Klick
    # auf die gerade blinkende Zeile das Gruen nicht durch die (dezentere)
    # Auswahlfarbe ersetzen. Farben kommen aus der aktiven Palette (siehe
    # theme.py), damit die Hervorhebung zu beiden Farb-Themes passt.

    @staticmethod
    def _row_text_color(color: str | None) -> str:
        """Schriftfarbe zu einer Zeilenfarbe aus _row_style_color: auf den
        gefuellten Statusflaechen (bestanden/Blinken = check_pass, Fehler =
        danger) on_status, sonst die normale Textfarbe."""
        pal = current_palette()
        return pal.on_status if color in (pal.check_pass, pal.danger) else pal.text

    def _row_style_color(self, row: int) -> str | None:
        pal = current_palette()
        if row == self._error_row:
            return pal.danger
        if row == self._blink_row and self._blink_on:
            # check_pass statt success: als gefuellte Zeilenflaeche mit
            # on_status-Schrift (success ist eine reine Schriftfarbe).
            return pal.check_pass
        # Dauerhaftes Pass/Fail-Ergebnis einer Pruefung (siehe on_step_result):
        # unter Fehler/Blinken (die gerade laufende Zeile soll sichtbar
        # blinken, auch wenn sie in einer frueheren Schleifeniteration schon
        # ein Ergebnis hat), aber ueber der dezenteren Auswahlfarbe.
        # check_pass (gefuellte Flaeche, Schrift on_status) statt success
        # (reine Schriftfarbe), siehe theme.Palette.check_pass.
        if row in self._check_results:
            return pal.check_pass if self._check_results[row] else pal.danger
        if row == self._selected_row:
            return pal.selection
        return None

    def _apply_row_style(self, row: int) -> None:
        if row < 0 or row >= self._table.rowCount():
            return
        color = self._row_style_color(row)
        text_color = self._row_text_color(color)
        style = f"background-color: {color}; color: {text_color};" if color else ""
        # Der Baustein-Rechtsversatz einer Zeile steckt NICHT im Stylesheet,
        # sondern in der Widget-Geometrie bzw. im Delegate der Spalte "#"
        # (siehe _apply_member_row_shifts/_NumColumnDelegate): Padding wuerde
        # je nach Widget-Typ nur den Inhalt einruecken statt das Element zu
        # verschieben. Hier bleibt nur die (davon unabhaengige)
        # Schleifen/If-Verschachtelungstiefe _indent_depth, die wie zuvor als
        # Texteinzug in Spalte COL_DEVICE dargestellt wird.
        combo_style = self._combo_row_style(color)
        field_style = self._field_row_style(color)
        for col in range(1, self._table.columnCount()):
            widget = self._table.cellWidget(row, col)
            if widget is None:
                continue
            if col == COL_DEVICE:
                # Spalte 1 traegt zusaetzlich die Einrueckung (Verschachtelung
                # von Schleifen/If) und ggf. eine Fehlermarkierung, siehe
                # _revalidate_structure() -- beides an _indent_depth/
                # _structure_error am Widget selbst abgelegt, weil dieselbe
                # Zeile beim Verschieben/Neuladen komplett neu aufgebaut wird.
                depth = getattr(widget, "_indent_depth", 0)
                has_error = getattr(widget, "_structure_error", False)
                border = f"border: 1px solid {current_palette().danger};" if has_error else ""
                left = depth * 18
                if isinstance(widget, QComboBox):
                    widget.setStyleSheet(self._combo_row_style(color, left, border))
                else:
                    base = f"background-color: {color}; color: {text_color};" if color else ""
                    widget.setStyleSheet(f"{base} padding-left: {left}px; {border}")
            elif isinstance(widget, QComboBox):
                widget.setStyleSheet(combo_style)
            elif isinstance(widget, (QDoubleSpinBox, QSpinBox, QLineEdit)):
                # Diese "nativen" Eingabefelder teilen sich mit QComboBox
                # dieselbe globale Regel in theme.py::form_control_qss() --
                # ein simples "padding-left" reicht hier aus demselben Grund
                # nicht (siehe _combo_row_style), daher ebenfalls die
                # vollstaendig selbst-deklarierte Variante verwenden.
                widget.setStyleSheet(field_style)
            else:
                widget.setStyleSheet(style)
        number_item = self._table.item(row, COL_NUM)
        if number_item is not None:
            number_item.setBackground(QBrush(QColor(color)) if color else QBrush())
            number_item.setForeground(QBrush(QColor(text_color)) if color else QBrush())
        # Baustein-Kopfzeilen-Overlay traegt seinen eigenen Hintergrund
        # (haengt nicht als Zellen-Widget an der Schleife oben, siehe
        # _BlockHeaderOverlay) -- separat nachziehen, damit Auswahl-/Blink-/
        # Fehlerfarbe auch im eingeklappten Zustand sichtbar bleiben.
        group = self._group_at_header(row)
        if group is not None:
            self._sync_header_overlay(group)
            self._sync_duration_overlay(group)
            self._sync_check_overlay(group)

    def _combo_row_style(self, color: str | None, indent_px: int = 0, border: str = "") -> str:
        # QComboBox braucht einen eigenen Stylesheet-Zweig: eine einfache
        # "background-color: ...;"-Deklaration ohne Selektor faerbt zwar die
        # Box selbst, wird aber zusaetzlich an das Popup (QAbstractItemView)
        # vererbt, das intern als Kind-Widget an der Combobox haengt -- ohne
        # den expliziten Gegen-Selektor waere beim Aufklappen die GESAMTE
        # Liste eingefaerbt statt nur der Zeile im Hintergrund. Sobald das
        # Popup ueberhaupt ein eigenes Stylesheet bekommt, schaltet Qt fuer
        # dessen Eintraege von der palettenbasierten Standarddarstellung auf
        # reines CSS-Rendering um -- die Standard-Hoverhervorhebung faellt
        # dann ersatzlos weg, wenn man sie nicht explizit ueber
        # "::item:hover"/"::item:selected" nachbaut (die globale
        # "selection-background-color"-Regel aus theme.py greift hier NICHT
        # mehr, weil dieses spezifischere Stylesheet sie ueberschreibt).
        #
        # Border/Hintergrund/Padding werden hier VOLLSTAENDIG neu deklariert
        # (nicht nur "padding-left") statt sich auf eine Kaskade mit der
        # globalen QComboBox-Regel aus theme.py::form_control_qss() zu
        # verlassen -- ein bloßes "padding-left" ergab dort im echten Theme
        # (mit bereits gesetztem "padding: 3px 6px;") nur einen kaum
        # sichtbaren Bruchteil des gewuenschten Einzugs statt der vollen
        # Pixelzahl. Mit vollstaendig eigener Deklaration "gehoert" dieses
        # Stylesheet der ComboBox allein, keine Kaskade noetig.
        pal = current_palette()
        combo_bg = color or pal.surface
        box_border = border or f"border: 1px solid {pal.border_strong};"
        return (
            f"QComboBox {{"
            f" background-color: {combo_bg}; color: {self._row_text_color(color)};"
            f" {box_border} border-radius: {METRICS.radius_sm}px;"
            f" padding: 3px 6px 3px {6 + indent_px}px; }}"
            f"QComboBox:focus {{ border-color: {pal.focus}; }}"
            f"QComboBox QAbstractItemView {{"
            f" background-color: {pal.surface}; color: {pal.text}; }}"
            f"QComboBox QAbstractItemView::item {{"
            f" background-color: {pal.surface}; color: {pal.text}; padding: 3px 6px; }}"
            f"QComboBox QAbstractItemView::item:hover {{"
            f" background-color: {pal.selection}; color: {pal.text}; }}"
            f"QComboBox QAbstractItemView::item:selected {{"
            f" background-color: {pal.selection}; color: {pal.text}; }}"
        )

    def _field_row_style(self, color: str | None, indent_px: int = 0, border: str = "") -> str:
        """Wie _combo_row_style, aber fuer die uebrigen "nativen" Eingabefelder
        (QLineEdit/QDoubleSpinBox/QSpinBox), die dieselbe globale Regel aus
        theme.py::form_control_qss() teilen und daher denselben
        Kaskaden-Effekt zeigen -- ebenfalls vollstaendig selbst deklariert
        statt nur "padding-left" (siehe dortiger Kommentar)."""
        pal = current_palette()
        bg = color or pal.surface
        box_border = border or f"border: 1px solid {pal.border_strong};"
        # Mit Selektor (statt nackter Deklaration), damit :focus greifen kann.
        return (
            f"QLineEdit, QAbstractSpinBox {{"
            f" background-color: {bg}; color: {self._row_text_color(color)}; {box_border}"
            f" border-radius: {METRICS.radius_sm}px; padding: 3px 6px 3px {6 + indent_px}px; }}"
            f"QLineEdit:focus, QAbstractSpinBox:focus {{ border-color: {pal.focus}; }}"
        )

    def _on_selection_changed(self) -> None:
        # Bewusst ueber das Selection-Model statt currentRow() -- currentRow()
        # ist der Fokus/die "current item", die beim Entfernen/Einfuegen von
        # Zeilen (siehe _move_selected_row: removeRow + _insert_row +
        # selectRow) kurzzeitig von der tatsaechlich markierten Zeile
        # abweichen kann. Das fuehrte dazu, dass nach einem Verschieben eine
        # andere als die verschobene Zeile farblich hervorgehoben blieb.
        rows = self._table.selectionModel().selectedRows()
        row = rows[0].row() if rows else -1
        if row == self._selected_row:
            return
        old_row = self._selected_row
        self._selected_row = row
        if old_row >= 0:
            self._apply_row_style(old_row)
        if row >= 0:
            self._apply_row_style(row)
        self._update_unlink_enabled()

    def _start_blink(self, row: int) -> None:
        self._stop_blink()
        self._blink_row = row
        self._blink_on = False
        self._toggle_blink()
        self._blink_timer.start(BLINK_INTERVAL_MS)

    def _stop_blink(self) -> None:
        self._blink_timer.stop()
        row = self._blink_row
        self._blink_row = -1
        if row >= 0:
            self._apply_row_style(row)

    def _toggle_blink(self) -> None:
        self._blink_on = not self._blink_on
        self._apply_row_style(self._blink_row)

    def _clear_all_row_colors(self) -> None:
        self._error_row = -1
        self._check_results.clear()
        self._checks_total = 0
        self._checks_failed = 0
        for row in range(self._table.rowCount()):
            self._apply_row_style(row)
            # Auch den "Gemessen: ..."-Tooltip des letzten Laufs entfernen.
            check_page = self._table.cellWidget(row, COL_CHECK)
            summary_label = getattr(check_page, "_summary_label", None)
            if summary_label is not None:
                summary_label.setToolTip("")
