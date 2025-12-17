import sys
import traceback
import io
import csv

from PySide6.QtCore import Slot, Signal, QObject, QThread
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QPlainTextEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QLabel, QSpinBox,
    QFileDialog, QMessageBox, QLineEdit
)

from src.assembler import to_ir, assemble
from src.gui_backend import run_binary_bytes


class WorkerSignals(QObject):
    finished = Signal(dict)   # payload: {'state': state, 'log': str, 'binary_len': int, 'dump_range': (start,end)}
    error = Signal(str)       # payload: traceback text


class AssembleRunWorker(QThread):
    """
    Worker thread: TEXT -> IR -> assemble -> run, emits signals with results.
    Variant #20: algebraic syntax + ACC-machine.
    """
    def __init__(self, program_text: str, mem_size: int, regs_count: int, dump_range_text: str):
        super().__init__()
        self.program_text = program_text
        self.mem_size = mem_size
        self.regs_count = regs_count
        self.dump_range_text = dump_range_text
        self.signals = WorkerSignals()

    def parse_range(self, s: str):
        if "-" not in s:
            raise ValueError("Range must be start-end")
        a, b = s.split("-", 1)
        return int(a.strip()), int(b.strip())

    def parse_text_rows(self, text: str):
        """
        Variant 20: accepts lines like:
          LOAD_CONST 306
          READ_MEM
          WRITE_MEM 453
          SQRT 909

        Also tolerates commas:
          LOAD_CONST,306
        Comments (# ...) are ignored.
        """
        rows = []
        for raw in (text or "").splitlines():
            line = raw.strip()
            if not line:
                continue
            if "#" in line:
                line = line.split("#", 1)[0].strip()
                if not line:
                    continue

            # allow CSV-ish input too
            line = line.replace(",", " ")
            parts = [p for p in line.split() if p]
            if parts:
                rows.append(parts)
        return rows

    def run(self):
        # This is executed in background thread: do not touch GUI here.
        try:
            log_lines = []

            def log(s):
                log_lines.append(str(s))

            rows = self.parse_text_rows(self.program_text)
            log("Converting TEXT -> IR...")
            ir = to_ir(rows)
            log("IR:\n" + "\n".join(f"{i:03}: {instr}" for i, instr in enumerate(ir)))

            log("Assembling to bytes...")
            binary = assemble(ir)
            log(f"Assembled {len(binary)} bytes")

            log(f"Running interpreter (mem={self.mem_size}, regs={self.regs_count})...")
            state = run_binary_bytes(bytes(binary), mem_size=self.mem_size, regs_count=self.regs_count)

            # Validate dump range now (still safe here)
            start, end = self.parse_range(self.dump_range_text)
            if start < 0 or end >= self.mem_size or start > end:
                raise ValueError("Dump range out of bounds or invalid")

            acc = state.get("acc", None)
            if acc is None:
                # For compatibility: ACC is mirrored in R0
                regs = state.get("regs", [])
                acc = regs[0] if regs else 0
            log(f"ACC: {acc}")

            payload = {
                "state": state,
                "log": "\n".join(log_lines),
                "binary_len": len(binary),
                "dump_range": (start, end)
            }
            self.signals.finished.emit(payload)
        except Exception:
            tb = traceback.format_exc()
            self.signals.error.emit(tb)


class UVMGUI(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("UVM (Variant 20)")
        self.resize(1040, 740)

        # A bit of styling (small facelift)
        self.setStyleSheet("""
            QWidget { background: #0f172a; color: #e5e7eb; }
            QLabel { color: #e5e7eb; font-weight: 600; }
            QPlainTextEdit, QLineEdit, QSpinBox, QTableWidget {
                background: #0b1220;
                color: #e5e7eb;
                border: 1px solid #243044;
                border-radius: 10px;
                padding: 8px;
                selection-background-color: #2563eb;
            }
            QTableWidget { gridline-color: #243044; }
            QHeaderView::section {
                background: #111c33;
                color: #e5e7eb;
                border: 1px solid #243044;
                padding: 6px;
                font-weight: 700;
            }
            QPushButton {
                background: #1f2a44;
                color: #e5e7eb;
                border: 1px solid #2b3a55;
                border-radius: 10px;
                padding: 10px 14px;
                font-weight: 700;
            }
            QPushButton:hover { background: #27365a; }
            QPushButton:disabled { background: #111827; color: #6b7280; border-color: #1f2937; }
        """)

        main_layout = QVBoxLayout(self)

        # Top: editor + controls
        self.editor = QPlainTextEdit()
        self.editor.setPlainText(
            """# Variant 20 (ACC-machine)
# Syntax (algebraic):
#   LOAD_CONST <const>
#   READ_MEM
#   WRITE_MEM <addr>
#   SQRT <addr>
#
# Example: ACC=123; MEM[100]=ACC; ACC=100; ACC=MEM[ACC]
LOAD_CONST 123
WRITE_MEM 100
LOAD_CONST 100
READ_MEM
"""
        )
        self.editor.setFont(QFont("Consolas", 11))

        title = QLabel("Program (TEXT assembler, Variant 20):")
        main_layout.addWidget(title)
        main_layout.addWidget(self.editor, stretch=3)

        controls_row = QHBoxLayout()

        self.assemble_run_btn = QPushButton("Assemble & Run")
        controls_row.addWidget(self.assemble_run_btn)
        self.assemble_run_btn.clicked.connect(self.on_assemble_run)

        controls_row.addWidget(QLabel("Mem words:"))
        self.mem_size_spin = QSpinBox()
        self.mem_size_spin.setRange(1, 1 << 20)
        self.mem_size_spin.setValue(1 << 16)
        controls_row.addWidget(self.mem_size_spin)

        controls_row.addWidget(QLabel("Regs (compat):"))
        self.regs_spin = QSpinBox()
        self.regs_spin.setRange(1, 1024)
        self.regs_spin.setValue(32)
        controls_row.addWidget(self.regs_spin)

        controls_row.addWidget(QLabel("Dump range:"))
        self.dump_range_edit = QLineEdit("100-220")
        controls_row.addWidget(self.dump_range_edit)

        self.load_btn = QPushButton("Load .txt")
        self.load_btn.clicked.connect(self.load_text)
        controls_row.addWidget(self.load_btn)

        self.save_btn = QPushButton("Save .txt")
        self.save_btn.clicked.connect(self.save_text)
        controls_row.addWidget(self.save_btn)

        main_layout.addLayout(controls_row)

        # Middle: Memory table
        main_layout.addWidget(QLabel("Memory dump (data memory):"))
        self.mem_table = QTableWidget()
        self.mem_table.setColumnCount(2)
        self.mem_table.setHorizontalHeaderLabels(["Addr", "Value"])
        self.mem_table.setAlternatingRowColors(False)
        main_layout.addWidget(self.mem_table, stretch=2)

        # Bottom: log
        main_layout.addWidget(QLabel("Log / IR:"))
        self.log = QPlainTextEdit()
        self.log.setFont(QFont("Consolas", 10))
        self.log.setReadOnly(True)
        main_layout.addWidget(self.log, stretch=1)

        self._current_worker = None

    def append_log(self, text: str):
        self.log.appendPlainText(text)

    def load_text(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open program", "", "Text Files (*.txt);;All Files (*)")
        if not path:
            return
        with open(path, "r", encoding="utf-8") as f:
            self.editor.setPlainText(f.read())

    def save_text(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save program", "program.txt", "Text Files (*.txt);;All Files (*)")
        if not path:
            return
        if not path.lower().endswith(".txt"):
            path += ".txt"
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(self.editor.toPlainText())

    @Slot()
    def on_assemble_run(self):
        self.assemble_run_btn.setEnabled(False)
        self.append_log("Starting assemble & run...")

        program_text = self.editor.toPlainText()
        mem_size = int(self.mem_size_spin.value())
        regs_count = int(self.regs_spin.value())
        dump_range_text = self.dump_range_edit.text().strip()

        worker = AssembleRunWorker(program_text, mem_size, regs_count, dump_range_text)
        worker.signals.finished.connect(self._on_worker_finished)
        worker.signals.error.connect(self._on_worker_error)
        self._current_worker = worker
        worker.start()

    @Slot(dict)
    def _on_worker_finished(self, payload: dict):
        state = payload["state"]
        log_text = payload["log"]
        binary_len = payload["binary_len"]
        start, end = payload["dump_range"]

        self.append_log(log_text)
        self.append_log(f"Binary size: {binary_len} bytes")
        self.append_log("Program executed. Updating memory table...")

        count = end - start + 1
        self.mem_table.setRowCount(count)

        mem = state.get("mem", [])
        for i, addr in enumerate(range(start, end + 1)):
            self.mem_table.setItem(i, 0, QTableWidgetItem(str(addr)))
            try:
                val = mem[addr]
            except Exception:
                val = "<out of range>"
            self.mem_table.setItem(i, 1, QTableWidgetItem(str(val)))

        self.append_log("Memory dump updated")
        QMessageBox.information(self, "Success", "Program executed and memory dump updated.")
        self.assemble_run_btn.setEnabled(True)
        self._current_worker = None

    @Slot(str)
    def _on_worker_error(self, tb_text: str):
        self.append_log("Error during assemble/run:\n" + tb_text)
        QMessageBox.critical(self, "Error", "An error occurred. See log for details.")
        self.assemble_run_btn.setEnabled(True)
        self._current_worker = None


def start_program():
    app = QApplication(sys.argv)
    win = UVMGUI()
    win.show()
    sys.exit(app.exec())
