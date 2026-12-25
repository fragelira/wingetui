
import sys
import subprocess
import re

from PySide6.QtWidgets import QProgressBar
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget,
    QVBoxLayout, QHBoxLayout, QLineEdit,
    QPushButton, QTableWidget, QTableWidgetItem,
    QLabel, QMessageBox, QHeaderView
)
from PySide6.QtCore import QThread, Signal

class Worker(QThread):
    output_received = Signal(str)
    progress_changed = Signal(int)
    finished_command = Signal(str, str)

    def __init__(self, command, task):
        super().__init__()
        self.command = command
        self.task = task
        self.process = None

    def run(self):
        output = ""

        try:
            self.process = subprocess.Popen(
                self.command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1
            )

            for line in self.process.stdout:
                output += line
                self.output_received.emit(line)

                # Detect percentage output
                match = re.search(r'(\d{1,3})%', line)

                if match:
                    percentage = min(100, int(match.group(1)))
                    self.progress_changed.emit(percentage)

            self.process.wait()

            self.finished_command.emit(
                output,
                self.task
            )

        except Exception as e:
            self.finished_command.emit(str(e), self.task)

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
class WingetApp(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("WinGet Package Manager")
        self.resize(900, 600)

        self.worker = None

        central = QWidget()
        self.setCentralWidget(central)

        layout = QVBoxLayout(central)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = QLabel("Package Manager")
        title.setStyleSheet("font-size: 22px; font-weight: bold;")
        layout.addWidget(title)

        # Search
        search_layout = QHBoxLayout()

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search applications...")
        self.search.returnPressed.connect(self.search_packages)

        search_btn = QPushButton("Search")
        search_btn.clicked.connect(self.search_packages)

        search_layout.addWidget(self.search)
        search_layout.addWidget(search_btn)

        layout.addLayout(search_layout)

        # Package table
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(
            ["Name", "Package ID", "Version"]
        )

        self.table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )

        self.table.setSelectionMode(
            QTableWidget.SelectionMode.ExtendedSelection
        )

        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )

        layout.addWidget(self.table)

        # Buttons
        buttons = QHBoxLayout()

        for name, callback in [
            ("Install", self.install),
            ("Uninstall", self.uninstall),
            ("Upgrade All", self.upgrade),
            ("Installed Apps", self.list_installed),
            ("Stop Process", self.stop_process)
            
        ]:
            btn = QPushButton(name)
            btn.clicked.connect(callback)
            buttons.addWidget(btn)

        layout.addLayout(buttons)

        # Activity
        layout.addWidget(QLabel("Activity"))

        self.status = QLabel("Ready")
        self.status.setStyleSheet("color: #777;")
        layout.addWidget(self.status)

        # Progress Bar
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)


        # Theme
        self.setStyleSheet("""
            QWidget {
                background: white;
                color: #202020;
                font-family: Segoe UI;
                font-size: 10pt;
            }

            QLineEdit {
                border: 1px solid #ccc;
                padding: 9px;
                border-radius: 5px;
            }

            QPushButton {
                background: #f3f3f3;
                border: 1px solid #ddd;
                padding: 8px 16px;
                border-radius: 5px;
            }

            QPushButton:hover {
                background: #e5e5e5;
            }

            QTableWidget {
                border: 1px solid #ddd;
                gridline-color: #eee;
                selection-background-color: #e5f1fb;
                selection-color: #202020;
                alternate-background-color: #fafafa;
            }

            QHeaderView::section {
                background: #f7f7f7;
                padding: 8px;
                border: none;
                border-bottom: 1px solid #ddd;
                font-weight: bold;
            }
        """)

    def get_installed_packages(self):
        result = subprocess.run(
            ["winget", "list", "--disable-interactivity"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace"
        )

        installed = set()

        for line in result.stdout.splitlines():
            match = re.search(
                r'([A-Za-z0-9][A-Za-z0-9._+-]+(?:\.[A-Za-z0-9._+-]+)+)',
                line
            )

            if match:
                installed.add(match.group(1).lower())

        return installed
    def run_command(self, command, task):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(
                self, "Busy", "Please wait for the current command."
            )
            return

        self.status.setText(f"{task.capitalize()}...")

        if task == "search" or task == "installed":
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 100)
            self.progress.setValue(0)

        self.worker = Worker(command, task)

        self.worker.output_received.connect(
            lambda line: self.status.setText(line.strip()[:120])
        )

        self.worker.progress_changed.connect(
            self.progress.setValue
        )

        self.worker.finished_command.connect(
            self.handle_result
        )

        self.worker.start()

    def handle_result(self, output, task):
        if task in ("search", "installed"):
            self.populate_table(output, task)

        self.progress.setRange(0, 100)
        self.progress.setValue(100)

        self.status.setText(
            f"{task.capitalize()} completed."
        )

    def populate_table(self, output, task):
        self.table.setRowCount(0)

        installed_packages = self.get_installed_packages()

        lines = output.splitlines()
        separator_index = -1

        for i, line in enumerate(lines):
            if re.match(r"^\s*-{3,}", line):
                separator_index = i
                break

        if separator_index < 0:
            self.status.setText("No package results found.")
            return

        header = lines[separator_index - 1]

        name_start = header.find("Name")
        id_start = header.find("Id")
        version_start = header.find("Version")

        if min(name_start, id_start, version_start) < 0:
            self.status.setText("Could not parse results.")
            return

        for line in lines[separator_index + 1:]:

            if not line.strip():
                continue

            name = line[name_start:id_start].strip()
            package_id = line[id_start:version_start].strip()
            remainder = line[version_start:].split()

            if not name or not package_id or not remainder:
                continue

            version = remainder[0]

            row = self.table.rowCount()
            self.table.insertRow(row)

            values = [name, package_id, version]

            for col, value in enumerate(values):
                item = QTableWidgetItem(value)

                if package_id.lower() in installed_packages:
                    item.setBackground(QColor("#d4edda"))
                    item.setForeground(QColor("#155724"))

                self.table.setItem(row, col, item)

        self.status.setText(
            f"{self.table.rowCount()} packages found."
        )
    def search_packages(self):
        query = self.search.text().strip()

        if not query:
            return

        self.run_command([
            "winget", "search", query,
            "--accept-source-agreements"
        ], "search")

    def list_installed(self):
        self.run_command([
            "winget", "list",
            "--accept-source-agreements"
        ], "installed")

    def selected_packages(self):
        rows = sorted({
            index.row()
            for index in self.table.selectionModel().selectedRows()
        })

        return [
            self.table.item(row, 1).text()
            for row in rows
            if self.table.item(row, 1)
        ]

    def install(self):
        packages = self.selected_packages()

        if not packages:
            return

        self.run_batch(packages, "install")

    def uninstall(self):
        packages = self.selected_packages()

        if not packages:
            return

        self.run_batch(packages, "uninstall")

    def run_batch(self, packages, action):
        commands = []

        for package in packages:
            if action == "install":
                commands.append([
                    "winget", "install", "--id", package, "-e",
                    "--accept-package-agreements",
                    "--accept-source-agreements"
                ])
            else:
                commands.append([
                    "winget", "uninstall", "--id", package, "-e"
                ])

        command = [
            "powershell", "-NoProfile", "-Command",
            "& { " + "; ".join(
                " & " + subprocess.list2cmdline(cmd)
                for cmd in commands
            ) + " }"
        ]

        self.run_command(command, action)

    def upgrade(self):
        self.run_command([
            "winget", "upgrade", "--all",
            "--accept-package-agreements",
            "--accept-source-agreements"
        ], "upgrade")

    def stop_process(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.status.setText("Stopping process...")

            self.status.setText("Process stopped.")
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    window = WingetApp()
    window.show()

    sys.exit(app.exec())
