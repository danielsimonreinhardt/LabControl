"""Popup-Dialog zur Definition einer Pass/Fail-Pruefung im Testcase-Editor.

Eine Pruefung legt fuer einen Aktionsschritt einen erwarteten Wertebereich
[Minimum, Maximum] einer Messgroesse (Spannung/Strom/Leistung) fest. Nach
Ablauf der Wartezeit des Schritts bewertet der Runner die naechste Messung
des Schritt-Geraets dagegen und meldet das Ergebnis (gruene/rote Zeile,
siehe testcase_runner._finish_step). Optional bricht eine Verletzung den
Lauf ab (check_abort), sonst laeuft er weiter und das Gesamtergebnis am
Ende zaehlt die Fehlschlaege.

Aufbau nach dem Muster von condition_dialog.ConditionDialog (params-Dict
rein, params() raus); anders als dort gibt es hier eine echte Validierung:
Minimum > Maximum sperrt den OK-Button, statt den Fehler stillschweigend
zu uebernehmen.
"""
from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from i18n import Translator, tr
from step_spinbox import SteppedDoubleSpinBox
from testcase_model import COND_FIELD_LABELS, COND_FIELD_UNITS, TestStep, check_summary
from testcase_properties import split_requirements
from theme import current as current_palette


def _params_to_step(params: dict) -> TestStep:
    return TestStep(
        check_enabled=params["enabled"],
        check_field=params["field"],
        check_min=params["min"],
        check_max=params["max"],
        check_abort=params["abort"],
        store_var=params.get("store_var", ""),
    )


class CheckDialog(QDialog):
    def __init__(
        self,
        params: dict,
        is_arb: bool,
        field_choices: dict[str, tuple[str, str]] | None = None,
        var_store_supported: bool = False,
        parent=None,
        requirement_ids: list[str] | None = None,
        decimals: int = 3,
    ) -> None:
        """params: dict mit enabled/field/min/max/abort/store_var (siehe
        testcase_tab._build_action_row). is_arb steuert nur den Hinweis, dass
        bei einem Arbiträrsignal-Schritt nach dem Signalende gemessen wird.

        field_choices: code -> (Anzeigename, Einheit) fuer das Messgroessen-
        Auswahlfeld. Default (None) sind die drei allgemeinen Messgroessen
        Spannung/Strom/Leistung (COND_FIELD_LABELS/-UNITS, wie bisher) --
        eine microHIL-Lese-Aktion liefert aber nur EINEN Wert und bekommt
        von testcase_tab.py entsprechend genau einen Eintrag uebergeben
        (siehe open_check_dialog() dort), statt der drei Last/Netzteil-
        Messgroessen, die dort keinen Sinn ergeben.

        var_store_supported: nur bei einer microHIL-Lese-Aktion True (siehe
        open_check_dialog()) -- blendet ein zusaetzliches Feld ein, um den
        gelesenen Wert in eine Variable zu schreiben (nutzbar als
        while/if-Bedingung, cond_source="variable"). Bewusst UNABHAENGIG vom
        Enabled-Haken der Pass/Fail-Pruefung, da man einen Wert auch ohne
        Bereichspruefung speichern koennen soll."""
        super().__init__(parent)
        self._field_choices = field_choices or {
            code: (COND_FIELD_LABELS[code], COND_FIELD_UNITS.get(code, "")) for code in COND_FIELD_LABELS
        }
        self._var_store_supported = var_store_supported

        layout = QVBoxLayout(self)
        self._form = QFormLayout()

        self._enabled_check = QCheckBox()
        self._form.addRow(" ", self._enabled_check)

        self._field_combo = QComboBox()
        self._populate_field_combo()
        self._form.addRow(" ", self._field_combo)

        # Multimeter (decimals=6): bis 100 MΩ, sonst reichen 100000
        limits = (-1e9, 1e9) if decimals > 3 else (-100000, 100000)
        self._min_spin = SteppedDoubleSpinBox()
        self._min_spin.setDecimals(decimals)
        self._min_spin.setRange(*limits)
        self._form.addRow(" ", self._min_spin)

        self._max_spin = SteppedDoubleSpinBox()
        self._max_spin.setDecimals(decimals)
        self._max_spin.setRange(*limits)
        self._form.addRow(" ", self._max_spin)

        self._abort_check = QCheckBox()
        self._form.addRow(" ", self._abort_check)
        layout.addLayout(self._form)

        self._var_edit = QLineEdit()
        self._var_row_label = QLabel()
        if self._var_store_supported:
            self._var_edit.setPlaceholderText(tr("Variablenname"))
            self._form.addRow(self._var_row_label, self._var_edit)

        # Anforderungen, die diese Pruefung nachweist (FT-3), mit Vervollstaendigung aus dem Register
        self._req_edit = QLineEdit()
        self._req_edit.setPlaceholderText("SSR-012(a), SYS-150")
        if requirement_ids:
            self._req_edit.setCompleter(_ListCompleter(sorted(requirement_ids), self._req_edit))
        self._req_row_label = QLabel()
        self._form.addRow(self._req_row_label, self._req_edit)

        self._summary_label = QLabel()
        self._summary_label.setWordWrap(True)
        self._summary_label.setStyleSheet(f"color: {current_palette().text_muted}; font-style: italic;")
        layout.addWidget(self._summary_label)

        self._warning_label = QLabel()
        self._warning_label.setWordWrap(True)
        self._warning_label.setStyleSheet(f"color: {current_palette().warning};")
        layout.addWidget(self._warning_label)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)

        self._enabled_check.toggled.connect(self._update_state)
        self._field_combo.currentIndexChanged.connect(self._on_field_changed)
        self._min_spin.valueChanged.connect(self._update_state)
        self._max_spin.valueChanged.connect(self._update_state)
        self._abort_check.toggled.connect(self._update_state)
        self._var_edit.textChanged.connect(self._update_state)

        self._load_params(params)
        self._on_field_changed()

        Translator.instance().language_changed.connect(self._retranslate)
        self._retranslate()

    def _populate_field_combo(self) -> None:
        current = self._field_combo.currentData() if self._field_combo.count() else None
        self._field_combo.blockSignals(True)
        self._field_combo.clear()
        for code, (base, unit) in self._field_choices.items():
            self._field_combo.addItem(f"{tr(base)} ({unit})" if unit else tr(base), code)
        index = self._field_combo.findData(current) if current else 0
        self._field_combo.setCurrentIndex(max(index, 0))
        self._field_combo.blockSignals(False)

    def _retranslate(self) -> None:
        self.setWindowTitle(tr("Prüfung definieren"))
        self._populate_field_combo()
        self._enabled_check.setText(tr("Prüfung aktiv"))
        self._abort_check.setText(tr("Bei Verletzung abbrechen"))
        self._form.labelForField(self._field_combo).setText(tr("Messgröße:"))
        self._form.labelForField(self._min_spin).setText(tr("Minimum:"))
        self._form.labelForField(self._max_spin).setText(tr("Maximum:"))
        self._req_row_label.setText(tr("Anforderungen:"))
        if self._var_store_supported:
            self._var_row_label.setText(tr("In Variable speichern:"))
            self._var_edit.setToolTip(
                tr("Optional -- der gelesene Wert wird zusätzlich in dieser Variable abgelegt, nutzbar als Bedingung in einem späteren Solange/Wenn-Baustein.")
            )
        self._update_state()

    def _load_params(self, params: dict) -> None:
        self._enabled_check.setChecked(bool(params.get("enabled", False)))
        default_field = next(iter(self._field_choices))
        field_index = self._field_combo.findData(params.get("field") or default_field)
        self._field_combo.setCurrentIndex(max(field_index, 0))
        self._min_spin.setValue(params.get("min", 0.0))
        self._max_spin.setValue(params.get("max", 0.0))
        self._abort_check.setChecked(bool(params.get("abort", False)))
        self._var_edit.setText(params.get("store_var", ""))
        self._req_edit.setText(", ".join(params.get("requirements", [])))

    def _on_field_changed(self) -> None:
        unit = self._field_choices.get(self._field_combo.currentData(), ("", ""))[1]
        suffix = f" {unit}" if unit else ""
        self._min_spin.setSuffix(suffix)
        self._max_spin.setSuffix(suffix)
        self._update_state()

    def _update_state(self) -> None:
        enabled = self._enabled_check.isChecked()
        for widget in (self._field_combo, self._min_spin, self._max_spin, self._abort_check):
            widget.setEnabled(enabled)

        invalid = enabled and self._min_spin.value() > self._max_spin.value()
        self._warning_label.setText(tr("Minimum ist größer als Maximum.") if invalid else "")
        self._warning_label.setVisible(invalid)
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not invalid)

        store_var = self._var_edit.text().strip() if self._var_store_supported else ""
        if enabled:
            summary = check_summary(_params_to_step(self.params()))
            if self._abort_check.isChecked():
                summary = f"{summary} {tr('(Abbruch)')}"
        else:
            summary = tr("Keine Prüfung")
        if store_var:
            summary = f"{summary} → {store_var}"
        self._summary_label.setText(summary)

    def params(self) -> dict:
        return dict(
            enabled=self._enabled_check.isChecked(),
            field=self._field_combo.currentData() or next(iter(self._field_choices)),
            min=self._min_spin.value(),
            max=self._max_spin.value(),
            abort=self._abort_check.isChecked(),
            store_var=self._var_edit.text().strip() if self._var_store_supported else "",
            requirements=split_requirements(self._req_edit.text()),
        )


class _ListCompleter(QCompleter):
    """Vervollstaendigt nur das letzte Element einer durch Komma/Semikolon getrennten Liste."""

    def __init__(self, items: list[str], edit: QLineEdit) -> None:
        super().__init__(items, edit)
        self._edit = edit
        self.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setFilterMode(Qt.MatchFlag.MatchContains)

    def splitPath(self, path: str) -> list[str]:  # noqa: N802 (Qt override)
        return [re.split(r"[,;]\s*", path)[-1].strip()]

    def pathFromIndex(self, index) -> str:  # noqa: N802 (Qt override)
        head = re.split(r"([,;]\s*)", self._edit.text())
        prefix = "".join(head[:-1])
        return prefix + super().pathFromIndex(index)
