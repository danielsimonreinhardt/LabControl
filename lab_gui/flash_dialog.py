"""Dialog "Geraet flashen" (1.0.9, PI-101 a): Geraet am eigenen CAN-Bus von Hand flashen, Datei vom Netzlaufwerk.

Derselbe Ablauf wie ueber REST/MCP (device_flash.DeviceFlasher): Fernsteuerung aus, Standby pruefen, canflash,
Firmware-Version aus 0x121. Der Dialog zeigt nur Fortschritt und Ergebnis; Schliessen bricht nichts ab.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QProgressBar, QPushButton, QVBoxLayout,
)

import data_store
from canflash_service import FIRMWARE_SUFFIXES
from i18n import tr


def firmware_dir() -> str:
    """Startordner der Dateiauswahl: LABCONTROL/firmware auf dem Netzlaufwerk (wie PI-54), sonst der Datenordner."""
    base = data_store.store().network_base()
    if base is not None:
        folder = base / "firmware"
        return str(folder if folder.is_dir() else base)
    return str(data_store.store().local_root)


class FlashDialog(QDialog):
    def __init__(self, flasher, labels: dict[str, str], parent=None) -> None:
        super().__init__(parent)
        self._flasher = flasher
        self._flash_id = ""
        self.setWindowTitle(tr("Gerät flashen"))
        self.setMinimumWidth(520)

        self._device = QComboBox()
        for device_id in flasher.flashable():
            self._device.addItem(labels.get(device_id) or device_id, device_id)
        self._file = QLineEdit()
        self._file.setReadOnly(True)
        self._browse = QPushButton(tr("Datei …"))
        self._browse.clicked.connect(self._choose_file)
        file_row = QHBoxLayout()
        file_row.addWidget(self._file, 1)
        file_row.addWidget(self._browse)
        form = QFormLayout()
        form.addRow(tr("Gerät:"), self._device)
        form.addRow(tr("Firmware:"), file_row)

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._status = QLabel()
        self._status.setWordWrap(True)
        self._output = QPlainTextEdit()
        self._output.setReadOnly(True)
        self._output.setMaximumBlockCount(400)

        self._buttons = QDialogButtonBox()
        self._start = self._buttons.addButton(tr("Flashen"), QDialogButtonBox.ButtonRole.AcceptRole)
        self._close = self._buttons.addButton(QDialogButtonBox.StandardButton.Close)
        self._start.clicked.connect(self._on_start)
        self._close.clicked.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self._progress)
        layout.addWidget(self._status)
        layout.addWidget(self._output, 1)
        layout.addWidget(self._buttons)
        flasher.job_changed.connect(self._on_job)
        self._update_start()

    def _choose_file(self) -> None:
        pattern = " ".join(f"*{suffix}" for suffix in FIRMWARE_SUFFIXES)
        path, _ = QFileDialog.getOpenFileName(self, tr("Firmware wählen"), firmware_dir(),
                                              tr("Firmware ({pattern})", pattern=pattern))
        if path:
            self._file.setText(path)
        self._update_start()

    def _update_start(self) -> None:
        self._start.setEnabled(bool(self._device.currentData()) and bool(self._file.text())
                               and not self._flasher.busy())
        if self._device.count() == 0:
            self._status.setText(tr("Kein flashbares Gerät verbunden"))

    def _on_start(self) -> None:
        flash_id, reason = self._flasher.start(self._device.currentData(), self._file.text(), tr("von Hand"))
        if not flash_id:
            self._status.setText(reason)
            return
        self._flash_id = flash_id
        self._output.clear()
        self._start.setEnabled(False)
        self._browse.setEnabled(False)
        self._device.setEnabled(False)

    def _on_job(self, job: dict) -> None:
        if job.get("id") != self._flash_id:
            return
        percent = int(job.get("percent", -1))
        if percent >= 0:
            self._progress.setValue(percent)
        lines = job.get("output") or []
        shown = self._output.blockCount() if self._output.toPlainText() else 0
        for line in lines[shown:]:
            self._output.appendPlainText(line)
        if job.get("state") in ("done", "failed"):
            parts = [job.get("message", "")]
            if job.get("fw_before") or job.get("fw_version"):
                parts.append(tr("Firmware {before} → {after}", before=job.get("fw_before") or "?",
                                after=job.get("fw_version") or "?"))
            if job.get("hint"):
                parts.append(job["hint"])
            self._status.setText("\n".join(p for p in parts if p))
            self._browse.setEnabled(True)
            self._device.setEnabled(True)
            self._update_start()
        else:
            self._status.setText(job.get("message", ""))

    def selected_file(self) -> str:
        return self._file.text()

    def set_file(self, path: str) -> None:
        """Fuer Pruefungen: Datei ohne Dateiauswahl setzen."""
        self._file.setText(str(Path(path)))
        self._update_start()
