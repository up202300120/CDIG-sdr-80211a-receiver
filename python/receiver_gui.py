"""Qt controls for the Companion receiver."""
import importlib.util
import os
from pathlib import Path
import sys

from PyQt5 import Qt


def add_controls(receiver):
    panel = Qt.QGroupBox("Receiver controls")
    layout = Qt.QFormLayout(panel)
    controls = (
        ("Frequency (Hz)", "frequency", Qt.QDoubleSpinBox(), 1, 6000000000),
        ("Detection threshold", "threshold", Qt.QDoubleSpinBox(), 0.000001, 1),
        ("Correlation window (samples)", "correlation_window", Qt.QSpinBox(), 1, 128),
        ("Pluto manual gain (dB)", "manual_gain", Qt.QDoubleSpinBox(), 0, 73),
    )
    for label, name, field, minimum, maximum in controls:
        if name == "frequency":
            field.setDecimals(0)
        elif name == "threshold":
            field.setDecimals(6)
            field.setSingleStep(0.05)
        field.setRange(minimum, maximum)
        field.setValue(getattr(receiver, name))
        field.setKeyboardTracking(False)
        field.valueChanged.connect(
            lambda value, name=name, field=field: update_control(receiver, name, field, value)
        )
        field.setObjectName(name)
        layout.addRow(label, field)

    layout.addRow("Source", Qt.QLabel(f"{receiver.source_mode} (choose on next run)"))
    receiver.top_layout.insertWidget(0, panel)


def update_control(receiver, name, field, value):
    previous = getattr(receiver, name)
    try:
        getattr(receiver, f"set_{name}")(int(value) if name == "frequency" else value)
    except (ValueError, RuntimeError) as error:
        setattr(receiver, name, previous)
        with Qt.QSignalBlocker(field):
            field.setValue(previous)
        Qt.QMessageBox.warning(receiver, "Receiver setting", str(error))


def select_source(options):
    dialog = Qt.QDialog()
    dialog.setWindowTitle("Receiver source")
    form = Qt.QFormLayout(dialog)
    source = Qt.QComboBox()
    source.addItems(["pluto", "file", "synthetic"])
    source.setCurrentText(options.source_mode)
    path = Qt.QLineEdit(options.iq_file)
    browse = Qt.QPushButton("Browse…")

    def choose_file():
        filename, _ = Qt.QFileDialog.getOpenFileName(dialog, "Select recorded IQ", path.text())
        if filename:
            path.setText(filename)

    def update_file_controls(mode):
        path.setEnabled(mode == "file")
        browse.setEnabled(mode == "file")

    def accept():
        if source.currentText() == "file":
            recording = Path(path.text()).expanduser()
            if not recording.is_file() or recording.stat().st_size % 8:
                Qt.QMessageBox.warning(dialog, "Invalid IQ file", "Choose a complete cf32 recording.")
                return
        dialog.accept()

    browse.clicked.connect(choose_file)
    source.currentTextChanged.connect(update_file_controls)
    update_file_controls(source.currentText())
    row = Qt.QHBoxLayout()
    row.addWidget(path)
    row.addWidget(browse)
    form.addRow("Source mode", source)
    form.addRow("Recorded IQ", row)
    buttons = Qt.QDialogButtonBox(Qt.QDialogButtonBox.Ok | Qt.QDialogButtonBox.Cancel)
    buttons.accepted.connect(accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if dialog.exec_() != Qt.QDialog.Accepted:
        return None
    return source.currentText(), path.text()


def main():
    script, *args = sys.argv[1:]
    spec = importlib.util.spec_from_file_location("cdig_generated", script)
    generated = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(Path(script).resolve().parent))
    spec.loader.exec_module(generated)
    options = generated.argument_parser().parse_args(args)
    app = Qt.QApplication([])
    selection = select_source(options)
    if selection is not None:
        mode, path = selection
        os.execv(sys.executable, [sys.executable, "-u", script, *args,
                                  "--source-mode", mode, "--iq-file", path])


if __name__ == "__main__":
    main()
