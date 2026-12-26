"""Masterguard Watch • Windows login-session monitor."""

import csv, json, os, sys, time, subprocess, traceback
from datetime import datetime
from pathlib import Path
from collections import deque
from PySide6.QtCore import Qt, QTimer, QThread, Signal, QPointF, QUrl, QLockFile
from PySide6.QtGui import QIcon, QColor, QPainter, QPen, QPixmap, QPolygonF, QDesktopServices, QAction
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QLabel,
    QFrame,
    QGridLayout,
    QVBoxLayout,
    QHBoxLayout,
    QTabWidget,
    QPushButton,
    QComboBox,
    QCheckBox,
    QSpinBox,
    QFormLayout,
    QLineEdit,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QMessageBox,
    QSystemTrayIcon,
    QMenu,
    QDialog,
    QFileDialog,
    QAbstractItemView,
    QInputDialog,
    QScrollArea,
)
from engine import FIELDS, display, plan, stamp
from watch import Session, State, Journal, home, prefs, save_prefs, MODES, METRICS

APP = "Masterguard Watch"
COLORS = {
    "normal": "#007764",
    "critical": "#b33138",
    "warning": "#9d5612",
    "lost": "#8f3442",
    "waiting": "#36566e",
    "paused": "#475569",
}
UNITS = ["V", "V", "Hz", "%", "%", "min : sec", "V", "V", "°C"]
STYLE = """
QWidget {font: 10pt 'Segoe UI';color:#192f45;}
QMainWindow,QDialog,QTabWidget::pane,QWidget#base {background:#f1f5f8;}
QLabel {background:transparent;}
QLabel#header {font-size:23px;font-weight:700;color:#123048;}
QLabel#muted {color:#465d74;font-size:12px;}
QLabel#metric {font-size:24px;color:#0b4553;font-weight:650;}
QLabel#tag {font-size:12px;font-weight:650;color:#13596a;background:#dcf0f3;border-radius:4px;padding:4px 8px;}
QFrame#card {background:white;border:1px solid #d6e1ea;border-radius:9px;}
QPushButton {border-radius:5px;border:1px solid #c5d3dd;background:white;color:#1b3d58;padding:7px 12px;font-weight:600;}
QPushButton:hover {background:#e2eef5;}
QPushButton#primary {background:#076c74;border:1px solid #076c74;color:white;}
QPushButton#primary:hover {background:#00565c;}
QPushButton:disabled,QPushButton#primary:disabled {background:#e5e9ec;color:#81919c;border-color:#d6e1ea;}
QLineEdit,QComboBox,QSpinBox {background:white;border:1px solid #becfda;border-radius:4px;padding:5px 8px;}
QPlainTextEdit,QTableWidget {background:white;alternate-background-color:#f6fafc;border:1px solid #d3e2eb;selection-background-color:#d1ede9;selection-color:#134b54;}
QPlainTextEdit {font:10pt Consolas;}
QHeaderView::section {padding:6px;border:0;background:#e0eaf0;color:#354b61;font-weight:600;}
QTabWidget::pane {border:none;border-top:1px solid #cfdae2;}
QTabBar::tab {padding:10px 15px;border-bottom:3px solid transparent;color:#4f6276;}
QTabBar::tab:selected {border-bottom:3px solid #067474;color:#006e72;font-weight:650;}
QCheckBox {spacing:7px;padding:3px;}
QMenu {background:white;border:1px solid #d9e3eb;padding:4px;}
QMenu::item {padding:7px 22px;}
QMenu::item:selected {background:#deeeee;}
"""


def label(s="", name="", wrap=False):
    a = QLabel(str(s))
    a.setObjectName(name)
    a.setTextFormat(Qt.TextFormat.PlainText)
    a.setWordWrap(wrap)
    return a


def button(text, callback, style=""):
    w = QPushButton(text)
    w.setObjectName(style)
    w.setAutoDefault(False)
    w.clicked.connect(lambda _: callback())
    return w


def spin(value, lo, hi, suffix):
    w = QSpinBox()
    w.setRange(lo, hi)
    w.setValue(value)
    w.setSuffix(suffix)
    return w


def table(titles):
    t = QTableWidget(0, len(titles))
    t.setHorizontalHeaderLabels(titles)
    t.verticalHeader().hide()
    t.setAlternatingRowColors(True)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def addrow(t, vals, at=None):
    if at is None:
        at = t.rowCount()
    t.insertRow(at)
    for i, v in enumerate(vals):
        c = QTableWidgetItem(str(v))
        c.setToolTip(str(v))
        t.setItem(at, i, c)


def icon(level):
    px = QPixmap(64, 64)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(COLORS[level]))
    p.setPen(QPen(QColor("white"), 3))
    p.drawRoundedRect(3, 3, 58, 58, 16, 16)
    p.setPen(QPen(QColor("#ffffff"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    lines = {
        "normal": [(15, 33), (27, 44), (48, 20)],
        "paused": [(20, 32), (44, 32)],
        "waiting": [(20, 32), (44, 32)],
        "lost": [(20, 20), (44, 44)],
    }
    if level in lines:
        p.drawPolyline(QPolygonF([QPointF(*v) for v in lines[level]]))
        if level == "lost":
            p.drawLine(20, 44, 44, 20)
    else:
        p.drawLine(32, 16, 32, 34)
        p.drawPoint(32, 47)
    p.end()
    return QIcon(px)


class Plot(QWidget):
    def __init__(self):
        super().__init__()
        self.data = deque(maxlen=240)
        self.key = "cell_v"
        self.setMinimumHeight(124)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        samples = [(t, d.get(self.key) if d else None) for t, d in self.data]
        valid = [v for t, v in samples if v is not None]
        if not valid:
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Waiting for measurements")
            return
        pad = max(0.01, (max(valid) - min(valid)) * 0.15, abs(max(valid)) * 0.002)
        lo, hi = min(valid) - pad, max(valid) + pad
        l, r, t, b = 68, self.width() - 15, 13, self.height() - 26
        for i in range(3):
            y = int(t + i * (b - t) / 2)
            p.setPen(QColor("#dce7ed"))
            p.drawLine(l, y, r, y)
            p.setPen(QColor("#52697a"))
            p.drawText(0, y + 4, f"{hi-i*(hi-lo)/2:.2f}")
        t0, t1 = samples[0][0], samples[-1][0]
        p.drawText(l, b + 21, datetime.fromtimestamp(t0).strftime("%H:%M:%S"))
        if t0 != t1:
            p.drawText(r - 58, b + 21, datetime.fromtimestamp(t1).strftime("%H:%M:%S"))
        p.setPen(QPen(QColor("#068381"), 2.3))
        prev = None
        for when, v in samples:
            if v is None:
                prev = None
                continue
            pt = QPointF(
                l + (r - l) * (when - t0) / max(0.001, t1 - t0), b - (b - t) * (v - lo) / (hi - lo)
            )
            if prev is not None:
                p.drawLine(prev, pt)
            else:
                p.drawEllipse(pt, 2, 2)
            prev = pt
        if prev is not None:
            p.drawEllipse(prev, 3, 3)
        p.end()


class Job(QThread):
    def __init__(self, svc, action, arg):
        super().__init__()
        self.svc = svc
        self.action = action
        self.arg = arg
        self.payload = None
        self.error = ""

    def run(self):
        try:
            self.payload = self.svc.run(self.action, self.arg)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            try:
                self.svc.close()
            except Exception:
                pass


def autostart(value=None):
    if sys.platform != "win32":
        return False
    import winreg

    args = (
        [sys.executable]
        if getattr(sys, "frozen", False)
        else [str(Path(sys.executable).with_name("pythonw.exe")), str(Path(__file__).resolve())]
    ) + ["--tray"]
    line = subprocess.list2cmdline(args)
    if value and len(line) > 259:
        raise ValueError("Startup path too long; use a shorter local folder.")
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\CurrentVersion\Run",
        0,
        winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE,
    ) as k:
        if value is True:
            winreg.SetValueEx(k, "MasterguardWatch", 0, winreg.REG_SZ, line)
        if value is False:
            try:
                winreg.DeleteValue(k, "MasterguardWatch")
            except FileNotFoundError:
                pass
        try:
            return winreg.QueryValueEx(k, "MasterguardWatch")[0] == line
        except FileNotFoundError:
            return False


WARN = {
    "beeper": "Disabling the UPS beeper can silence local warnings, including during an outage. Windows alerts are not a substitute.",
    "id": "This changes the protocol address used by other software. Use an isolated, single UPS. Update other clients afterwards.",
    "packs": "Count external BPA1000 cabinets, NOT individual batteries. Three internal batteries alone = 0. A wrong count can distort backup estimates.",
}


class EditorDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.owner = parent
        self.base = None
        self.busy = False
        self.setWindowTitle("Masterguard Watch   /   Device settings")
        self.setMinimumWidth(610)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.addWidget(
            label("Device settings" + ("   /   SIMULATION" if parent.demo else ""), "header")
        )
        layout.addWidget(
            label("Exclusive access   •   Live polling and tray alerts are suspended.", "tag")
        )
        self.device = label("Reading hardware and settings…", "", True)
        layout.addWidget(self.device)
        self.current = label("", "", True)
        layout.addWidget(self.current)
        fields = QFormLayout()
        self.field = QComboBox()
        for k, name in FIELDS.items():
            self.field.addItem(name, k)
        self.value = QComboBox()
        fields.addRow("Change one setting", self.field)
        fields.addRow("New value", self.value)
        layout.addLayout(fields)
        self.hint = label("", "muted", True)
        layout.addWidget(self.hint)
        self.preview = label("", "tag", True)
        layout.addWidget(self.preview)
        self.ack = QCheckBox("Authorized maintenance • all UPS outputs unloaded • cabinet count checked")
        layout.addWidget(self.ack)
        self.confirm = QLineEdit()
        layout.addWidget(self.confirm)
        self.status = label("", "", True)
        self.status.setMinimumHeight(46)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.fetch = button("Read again", self.inspect)
        self.apply = button("Apply and verify", self.change, "primary")
        self.back = button("Return to monitor", self.reject)
        for w in [self.fetch, self.apply, self.back]:
            row.addWidget(w)
        self.field.currentIndexChanged.connect(self.populate)
        self.value.currentIndexChanged.connect(self.preview_change)
        self.ack.toggled.connect(self.validate)
        self.confirm.textChanged.connect(self.validate)
        self.allowed = False
        self.populate()

    def inspect(self):
        self.owner.until = time.monotonic() + 90
        self.base = None
        self.allowed = False
        self.current.clear()
        self.status.setText("Reading WH, GSN, GS and Q3…")
        self.set_busy(True)
        self.owner.launch("inspect")

    def set_busy(self, b):
        self.busy = b
        for w in [self.fetch, self.back]:
            w.setEnabled(not b)
        for w in [self.field, self.value, self.ack, self.confirm]:
            w.setEnabled(not b and self.allowed)
        self.validate()

    def receive(self, action, payload, error):
        self.allowed = False
        self.base = None
        if error:
            self.status.setText(error)
            self.current.clear()
        elif action == "inspect":
            self.base, reason = payload
            s = self.base
            self.allowed = not reason
            self.device.setText(
                f"{s.model}  /  ID {s.id:02d}  /  {s.cells} cells  /  FW {s.fw}  /  {s.serial}"
            )
            self.current.setText(
                f'Beeper: {display("beeper",s.beeper)}     •     External cabinets: {s.packs}     •     Communication ID: {s.id:02d}'
            )
            self.confirm.setPlaceholderText(f"Type APPLY {s.id:02d} exactly to confirm")
            self.status.setText(reason or "Review valid for 75 seconds. No automatic writes or retries.")
        else:
            self.current.clear()
            self.device.setText("Verified by reading the UPS configuration again.")
            self.status.setText("Read-back matched. Return to monitoring or read settings again.")
        self.populate()
        self.set_busy(False)

    def populate(self):
        k = self.field.currentData()
        self.value.clear()
        for i in range({"id": 100, "beeper": 2, "packs": 3}[k]):
            self.value.addItem(display(k, i), i)
        if self.base:
            self.value.setCurrentIndex(self.value.findData(getattr(self.base, k)))
        self.preview_change()

    def preview_change(self):
        self.ack.setChecked(False)
        self.confirm.clear()
        k = self.field.currentData()
        v = self.value.currentData()
        self.hint.setText(
            WARN[k]
            + "  Cell count, charging and output voltage, limits and inverter controls are locked."
        )
        if self.base and v is not None:
            self.preview.setText(
                f"{FIELDS[k]}:   {display(k,getattr(self.base,k))}    →    {display(k,v)}"
            )
        else:
            self.preview.setText("No pending change")
        self.validate()

    def validate(self):
        self.apply.setEnabled(
            bool(
                self.base
                and not self.busy
                and self.allowed
                and self.ack.isChecked()
                and self.value.currentData() != getattr(self.base, self.field.currentData())
                and self.confirm.text() == f"APPLY {self.base.id:02d}"
            )
        )

    def change(self):
        if not self.apply.isEnabled():
            return
        if (
            QMessageBox.question(
                self,
                "Confirm one change",
                self.preview.text()
                + "\n\n"
                + self.hint.text()
                + "\n\nSend this change once and verify it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        arg = (
            self.base,
            self.field.currentData(),
            self.value.currentData(),
            self.confirm.text(),
            self.ack.isChecked(),
        )
        self.set_busy(True)
        self.status.setText("Rechecking identity and live status before applying…")
        self.owner.launch("apply", arg)

    def reject(self):
        if not self.busy:
            super().reject()

    def closeEvent(self, e):
        if self.busy:
            e.ignore()
        else:
            super().closeEvent(e)


class Monitor(QMainWindow):
    def __init__(self, path, demo=False):
        super().__init__()
        self.demo = demo
        self.path = path
        self.cfg = prefs(path)
        self.session = Session(path, demo)
        self.journal = Journal(path)
        self.state = State()
        self.pending = None
        self.edit = None
        self.quitting = False
        self.pause = False
        self.last = 0
        self.next = 0
        self.backoff = 3
        self.data = {}
        self.errors = {}
        self.session_count = 0
        self.session_id = None
        self.disk_error = False
        self.muted = False
        self.setWindowTitle(APP + (" — DEMO" if demo else ""))
        self.resize(970, 725)
        if QApplication.primaryScreen():
            self.resize(self.size().boundedTo(QApplication.primaryScreen().availableGeometry().size()))
        root = QWidget()
        root.setObjectName("base")
        self.setCentralWidget(root)
        panel = QVBoxLayout(root)
        panel.setSpacing(10)
        panel.setContentsMargins(21, 17, 21, 15)
        h = QHBoxLayout()
        panel.addLayout(h)
        h.addWidget(label(APP, "header"))
        h.addStretch()
        h.addWidget(label("SIMULATION   /   NO USB" if demo else "NATIVE USB    /    READ ONLY", "tag"))
        self.configure = button("Device settings…", self.enter_settings)
        h.addWidget(self.configure)
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        row = QHBoxLayout(self.banner)
        row.setContentsMargins(16, 12, 16, 12)
        self.head = label("", wrap=True)
        self.head.setStyleSheet("color:white;font-size:17px;font-weight:650")
        self.since = label("")
        self.since.setStyleSheet("color:white;font-size:12px")
        row.addWidget(self.head, 1)
        row.addWidget(self.since)
        panel.addWidget(self.banner)
        self.tabs = QTabWidget()
        panel.addWidget(self.tabs, 1)

        def newpage(title):
            tab = QWidget()
            self.tabs.addTab(tab, title)
            col = QVBoxLayout(tab)
            col.setContentsMargins(1, 12, 1, 1)
            col.setSpacing(9)
            return col

        livepage = newpage("Overview")
        self.identity = label("Waiting for Series A identification", "muted", True)
        livepage.addWidget(self.identity)
        self.tiles = {}
        grid = QGridLayout()
        grid.setSpacing(9)
        for i, k in enumerate(METRICS):
            tile = QFrame()
            tile.setObjectName("card")
            v = QVBoxLayout(tile)
            v.setContentsMargins(14, 8, 14, 9)
            v.setSpacing(3)
            v.addWidget(label(METRICS[k] + "   /   " + UNITS[i], "muted"))
            self.tiles[k] = label("—", "metric")
            v.addWidget(self.tiles[k])
            grid.addWidget(tile, i // 3, i % 3)
        livepage.addLayout(grid)
        trendbox = QFrame()
        trendbox.setObjectName("card")
        box = QVBoxLayout(trendbox)
        box.setContentsMargins(14, 8, 14, 6)
        row = QHBoxLayout()
        row.addWidget(label("Recent readings"))
        row.addStretch()
        self.metric_box = QComboBox()
        for k, v in METRICS.items():
            self.metric_box.addItem(v + "  /  " + UNITS[list(METRICS).index(k)], k)
        self.metric_box.setCurrentIndex(7)
        self.plot = Plot()
        self.plot_change()
        self.metric_box.currentIndexChanged.connect(self.plot_change)
        row.addWidget(self.metric_box)
        box.addLayout(row)
        box.addWidget(self.plot, 1)
        livepage.addWidget(trendbox, 1)
        self.flags = label("No valid sample yet", "muted", True)
        livepage.addWidget(self.flags)
        diag = newpage("Battery and UPS")
        self.information = table(["Source", "Parameter", "Reported value"])
        diag.addWidget(self.information)
        self.details_btn = button("Save raw read-only report…", lambda: self.launch("details"))
        diag.addWidget(self.details_btn)
        diag.addWidget(
            label(
                "Pack voltage is derived from the cell reading × series cell count. It is not a capacity test. Reports may contain the UPS serial number.",
                "muted",
                True,
            )
        )
        hist = newpage("Stored faults")
        hist.addWidget(
            label(
                "Saved records are historical. The live alarm flags are shown on Overview.", "tag", True
            )
        )
        self.faulttable = table(["Slot", "Code", "Description", "Raw value", "UPS elapsed time"])
        hist.addWidget(self.faulttable)
        self.faulttime = label("Awaiting FLT", "muted", True)
        hist.addWidget(self.faulttime)
        self.histbtn = button("Read history now", lambda: self.launch("refresh"))
        hist.addWidget(self.histbtn)
        e = newpage("Activity")
        self.events = table(["Local time", "Event", "Details"])
        e.addWidget(self.events)
        self.events.setWordWrap(True)
        e.addWidget(
            label(
                "Most recent 150 events. Open the data folder for daily CSV files and settings audit.",
                "muted",
                True,
            )
        )
        e.addWidget(
            button(
                "Open data folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.path)))
            )
        )
        for line in self.journal.recent():
            self.show_event(line)
        o = newpage("Preferences")
        o.addWidget(label("These settings affect this PC only. They never change the UPS.", "tag", True))
        form = QFormLayout()
        form.setVerticalSpacing(12)
        o.addLayout(form)
        self.controls = {}
        for name, k, x, y, u in [
            ("Poll every", "period", 2, 60, " seconds"),
            ("High load at or above", "warning", 50, 100, " %"),
            ("Low charge at or below", "low", 5, 50, " %"),
            ("Keep CSV files for", "retention", 1, 365, " days"),
        ]:
            self.controls[k] = spin(self.cfg[k], x, y, u)
            form.addRow(name, self.controls[k])
        self.notify = QCheckBox("Desktop notifications for status changes and USB loss")
        self.notify.setChecked(self.cfg["notify"])
        o.addWidget(self.notify)
        self.startup = QCheckBox("Start in the tray when I sign in to Windows")
        self.startup.setEnabled(sys.platform == "win32" and not demo)
        if self.startup.isEnabled():
            try:
                self.startup.setChecked(autostart())
            except OSError:
                self.startup.setEnabled(False)
        o.addWidget(self.startup)
        o.addWidget(button("Save preferences", self.save, "primary"))
        self.pref_status = label("", "muted", True)
        o.addWidget(self.pref_status)
        o.addWidget(
            label(
                "Only one program can use this USB interface. Pause to release it for PPSet. No action will shut down your PC or transfer the load. The UPS may report bypass without identifying the cause.",
                "muted",
                True,
            )
        )
        o.addWidget(label("Local data   /   " + str(path), "muted", True))
        o.addStretch()
        self.info = label("", "muted", True)
        panel.addWidget(self.info)
        bottom = QHBoxLayout()
        panel.addLayout(bottom)
        self.toggle = button("Pause / release USB", self.toggle_monitor)
        bottom.addWidget(self.toggle)
        self.refresh = button("Refresh now", lambda: self.launch("refresh"))
        bottom.addWidget(self.refresh)
        if demo:
            self.scenario = QComboBox()
            self.scenario.addItems(MODES)
            self.scenario.currentTextChanged.connect(lambda m: self.launch("mode", m))
            bottom.addWidget(self.scenario)
        bottom.addStretch()
        bottom.addWidget(button("Hide to tray", self.hide_window, "primary"))
        bottom.addWidget(button("Exit", self.stop))
        self.tray = QSystemTrayIcon(icon("waiting"), self)
        self.menu = QMenu()
        self.menu.addAction("Open dashboard", self.present)
        self.pause_action = self.menu.addAction("Pause / release USB", self.toggle_monitor)
        self.menu.addAction("Device settings…", self.enter_settings)
        self.menu.addAction("Preferences", self.to_prefs)
        self.menu.addSeparator()
        self.menu.addAction("Exit monitor", self.stop)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.activate)
        self.tray.messageClicked.connect(self.present)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(500)
        self.paint_state()
        self.update_actions()
        self.record_event("Started", "Simulator only" if demo else "Read-only USB polling")
        self.tick()

    def activate(self, reason):
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.present()

    def present(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self.edit:
            self.edit.raise_()
            self.edit.activateWindow()

    def to_prefs(self):
        if not self.edit:
            self.tabs.setCurrentIndex(4)
        self.present()

    def save(self):
        cfg = {k: w.value() for k, w in self.controls.items()}
        cfg["notify"] = self.notify.isChecked()
        try:
            if self.startup.isEnabled():
                autostart(self.startup.isChecked())
            save_prefs(self.path, cfg)
            self.cfg = cfg
            self.journal.day = None
            self.pref_status.setText("Preferences saved. Thresholds apply at the next reading.")
            self.record_event("Preferences", "Local alert and logging preferences saved")
        except Exception as e:
            self.pref_status.setText("Could not save all preferences: " + str(e))

    def plot_change(self):
        self.plot.key = self.metric_box.currentData()
        self.plot.update()

    def show_event(self, row):
        addrow(self.events, row, 0)
        if self.events.rowCount() > 150:
            self.events.removeRow(150)
        self.events.resizeRowToContents(0)

    def record_event(self, kind, msg, alert=False):
        row = (stamp(), kind, str(msg).replace("\n", " ")[:800])
        self.show_event(row)
        try:
            self.journal.append("events", row, self.cfg["retention"])
        except OSError as err:
            self.log_error(err)
        if alert and self.cfg["notify"] and self.tray.isVisible():
            ic = QSystemTrayIcon.MessageIcon
            self.tray.showMessage(
                ("DEMO   " if self.demo else "") + APP + "  /  " + kind,
                row[2][:245],
                (
                    ic.Critical
                    if kind == "Critical"
                    else ic.Information if kind == "Recovered" else ic.Warning
                ),
                9000,
            )

    def log_error(self, err):
        self.info.setText("Log failure: " + str(err))
        if not self.disk_error:
            self.show_event((stamp(), "Log error", str(err)))
        self.disk_error = True

    def paint_state(self):
        lvl = self.state.level
        self.banner.setStyleSheet("QFrame#banner {border-radius:8px;background:" + COLORS[lvl] + ";}")
        self.head.setText(self.state.message)
        self.setWindowIcon(icon(lvl))
        self.tray.setIcon(icon(lvl))
        tip = ("DEMO | " if self.demo else "") + APP + "\n" + self.state.message
        if self.data and lvl in ["normal", "critical", "warning"]:
            d = self.data["live"]
            tip += f"\n{d['charge_pct']:.0f}% battery   /   {d['load_pct']:.0f}% load   /   {d['pack_v']:.2f} V"
        self.tray.setToolTip(tip[:126])
        if lvl in ("paused", "lost", "waiting"):
            for w in self.tiles.values():
                w.setText("—")
            self.since.setText("No live readings")
            self.flags.setText(
                "Live status unavailable. Earlier measurements and stored history are not current status."
            )
            if self.plot.data and self.plot.data[-1][1] is not None:
                self.plot.data.append((time.time(), None))
        self.plot.update()

    def lost(self, reason):
        ev = self.state.change("lost", "USB communication lost  ·  Status unknown")
        if ev:
            self.record_event("USB lost", reason, True)
        self.info.setText(reason[:280])
        self.paint_state()
        self.session_id = None
        self.next = time.monotonic() + self.backoff
        self.backoff = min(60, self.backoff * 2)

    def display_data(self, result):
        h, d = result["hw"], result["live"]
        ident = (h["model"], h["firmware"], h["address"])
        if ident != self.session_id:
            self.session_id = ident
            self.data = {}
            self.plot.data.clear()
            self.information.setRowCount(0)
            self.state.faults = None
            self.faulttable.setRowCount(0)
            self.faulttime.setText("Awaiting history")
        self.backoff = 3
        self.last = time.monotonic()
        self.data.update(result)
        if "GBS" in result:
            self.errors.clear()
        self.identity.setText(
            f"{h['model']}     /     FW {h['firmware']}     /     ID {h['address']}     /     {h['cells']} cells     /     {result['source']}"
        )
        self.since.setText("Updated   " + d["time"][11:19])
        for k, w in self.tiles.items():
            v = d[k]
            w.setText(
                f"{v//60:d}:{v%60:02d}"
                if k == "runtime_s"
                else (
                    f"{v:.0f}"
                    if k in ("charge_pct", "load_pct")
                    else f"{v:.2f}" if k in ("pack_v", "cell_v") else f"{v:.1f}"
                )
            )
        self.flags.setText(
            f"Status   {d['status_bits']}      /      Test   {d['test_bits']}   •   {d['test_result']}      /      Runtime is an estimate"
        )
        self.plot.data.append((time.time(), d))
        if "FLT" in result:
            self.faulttable.setRowCount(0)
            for x in result["FLT"]:
                addrow(
                    self.faulttable,
                    [x[k] for k in ["slot", "code", "description", "raw_value", "device_time"]],
                )
            self.faulttime.setText(
                "Last history read: "
                + stamp()
                + "    /    Raw values are device records, not live readings."
            )
        if "GBS" in result:
            self.data["gbs_time"] = stamp()
        if "GBS" in result or "FLT" in result or self.information.rowCount() == 0:
            self.information.setRowCount(0)
            for page in ["hw", "GBS"]:
                for k, v in self.data.get(page, {}).items():
                    addrow(
                        self.information,
                        ["WH" if page == "hw" else "GBS", k.replace("_", " ").capitalize(), v],
                    )
            if "gbs_time" in self.data:
                addrow(self.information, ["GBS", "Last read", self.data["gbs_time"]])
        for k, m in self.state.update(result, self.cfg):
            self.record_event(k, m, k not in ("Stored history", "Connected"))
        if "aux_error" in result:
            msg = result["aux_error"]
            if msg not in self.errors:
                self.record_event("Diagnostics", msg)
                self.errors[msg] = True
            if msg.startswith("FLT"):
                self.faulttime.setText("History not refreshed: " + msg)
        self.paint_state()
        self.info.setText(
            f"Polling every {self.cfg['period']} s   /   "
            + result.get("aux_error", "Background monitoring active. Close to keep running in the tray.")
        )
        try:
            self.journal.sample(h, d, self.state.message, self.cfg["retention"])
            if self.disk_error:
                self.disk_error = False
                self.record_event("Log", "Sample logging restored")
        except OSError as e:
            self.log_error(e)

    def update_actions(self):
        ready = not (self.pending or self.quitting or self.edit)
        for w in [self.toggle, self.pause_action]:
            w.setEnabled(ready)
        for w in [self.histbtn, self.refresh, self.details_btn, self.configure]:
            w.setEnabled(ready and not self.pause)
        if self.demo:
            self.scenario.setEnabled(ready and not self.pause)
        self.toggle.setText("Resume monitoring" if self.pause else "Pause / release USB")
        self.pause_action.setText(self.toggle.text())

    def launch(self, action, arg=None):
        if self.pending is not None or self.quitting:
            return
        if self.edit and action not in ("inspect", "apply"):
            return
        if not self.edit and action in ("inspect", "apply"):
            return
        if action == "apply" and not self.demo and "--settings" not in sys.argv:
            return
        job = Job(self.session, action, arg)
        self.pending = job
        job.finished.connect(self.finished)
        self.update_actions()
        job.start()

    def finished(self):
        job = self.pending
        self.pending = None
        job.deleteLater()
        a, val, err = job.action, job.payload, job.error
        if self.quitting:
            self.finalize()
            return
        self.next = time.monotonic() + self.cfg["period"]
        if a in ("inspect", "apply"):
            if self.edit:
                self.edit.receive(a, val, err)
            if a == "apply":
                self.record_event(
                    "Device settings", err or f"Verified {job.arg[1]} = {job.arg[2]}", bool(err)
                )
        elif a == "pause":
            self.record_event("Paused", "USB released; alarms suspended")
            self.state.change("paused", "Paused  ·  USB released")
            self.paint_state()
            self.info.setText("Click Resume monitoring after closing PPSet or the service tool.")
        elif err:
            self.lost(err)
        elif a == "details":
            self.state.change("waiting", "Refreshing after report…")
            self.paint_state()
            self.next = 0
            name = QFileDialog.getSaveFileName(
                self, "Save raw replies", str(self.path / "diagnostics.json"), "JSON (*.json)"
            )[0]
            if name:
                try:
                    Path(name).write_text(
                        json.dumps(dict(time=stamp(), simulation=self.demo, replies=val), indent=2),
                        encoding="utf-8",
                    )
                except OSError as e:
                    QMessageBox.warning(self, APP, str(e))
        else:
            self.display_data(val)
        self.update_actions()
        if self.request_edit and not self.edit:
            self.request_edit = False
            QTimer.singleShot(0, self.enter_settings)

    request_edit = False

    def enter_settings(self):
        self.present()
        if self.edit or self.pause or self.quitting:
            return
        if not self.demo and "--settings" not in sys.argv:
            QMessageBox.information(
                self,
                APP,
                "This session is read only. For authorized maintenance, exit the monitor from the tray, then run device_settings.bat or MasterguardWatch.exe --settings. Do not edit an alarmed or bypassed UPS.",
            )
            return
        if self.pending:
            self.request_edit = True
            return
        self.edit = EditorDialog(self)
        self.until = time.monotonic() + 90
        self.session.editor.ticket = None
        self.state.change("paused", "Device settings  ·  Monitoring suspended")
        self.paint_state()
        self.record_event("Settings", "Entered exclusive settings mode; alerts suspended")
        self.edit.finished.connect(self.resume)
        self.edit.open()
        self.edit.inspect()

    def resume(self, *args):
        if not self.edit:
            return
        self.session.editor.ticket = None
        self.edit.deleteLater()
        self.edit = None
        self.record_event("Settings", "Closed editor; resuming read-only monitoring")
        self.state.change("waiting", "Refreshing status…")
        self.paint_state()
        if not self.demo and "--settings" in sys.argv:
            sys.argv.remove("--settings")
        self.session.slow = 0
        self.next = 0
        self.update_actions()
        self.tick()

    def toggle_monitor(self):
        if self.pending or self.edit:
            return
        self.pause = not self.pause
        if self.pause:
            self.launch("pause")
        else:
            self.next = 0
            self.backoff = 3
            self.state.change("waiting", "Reconnecting…")
            self.paint_state()
            self.tick()
        self.update_actions()

    def tick(self):
        now = time.monotonic()
        if self.quitting:
            return
        if self.edit:
            if (
                now >= self.until
                and not self.pending
                and not self.edit.busy
                and QApplication.activeModalWidget() in (self.edit, None)
            ):
                self.edit.reject()
            return
        if self.pause:
            return
        if (
            self.last
            and now - self.last > max(12, 2 * self.cfg["period"] + 5)
            and self.state.level in ("normal", "warning", "critical")
        ):
            self.lost("Stale data — no recent valid live reading")
        if not self.pending and now >= self.next:
            self.launch("poll")

    def hide_window(self):
        if self.tray.isVisible():
            self.hide()
        else:
            self.showMinimized()

    def closeEvent(self, e):
        if not self.quitting:
            e.ignore()
            if not self.edit:
                self.hide_window()
        else:
            e.accept()

    def stop(self):
        if self.edit:
            self.present()
            return
        self.quitting = True
        self.timer.stop()
        self.statusBar().showMessage("Closing USB…")
        if not self.pending:
            self.finalize()

    def finalize(self):
        self.session.close()
        self.tray.hide()
        self.record_event("Stopped", "Utility exited")
        QApplication.quit()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    app.setWindowIcon(icon("waiting"))
    if "--smoke" in sys.argv:
        import usb.core, usb.backend.libusb1, libusb_package
        import tempfile

        if not libusb_package.get_library_path():
            return 2
        if sys.platform == "win32" and not usb.backend.libusb1.get_backend(
            find_library=libusb_package.find_library
        ):
            return 3
        with tempfile.TemporaryDirectory() as d:
            h = Session(Path(d), True)
            try:
                if h.run("poll")["hw"]["model"] != "A1000":
                    return 4
            finally:
                h.close()
        return 0
    demo = "--demo" in sys.argv
    path = home(demo)
    lock = QLockFile(str(path / "monitor.lock"))
    lock.setStaleLockTime(0)
    request = path / "show.request"
    if not lock.tryLock(200):
        if lock.error() != QLockFile.LockError.LockFailedError:
            QMessageBox.warning(None, APP, "Cannot lock the local data folder. Check permissions.")
            return 1
        if "--tray" not in sys.argv:
            request.touch()
        if "--settings" in sys.argv:
            QMessageBox.information(
                None,
                APP,
                "Another instance is open. Exit it from the tray before starting exclusive device settings.",
            )
        return 0
    request.unlink(missing_ok=True)
    win = Monitor(path, demo)

    def reveal():
        if request.exists():
            try:
                request.unlink()
            except OSError:
                return
            win.present()

    win.timer.timeout.connect(reveal)
    if "--tray" not in sys.argv or not win.tray.isVisible():
        win.show()
    if "--settings" in sys.argv:
        QTimer.singleShot(0, win.enter_settings)
    try:
        return app.exec()
    finally:
        win.timer.stop()
        if win.pending:
            win.pending.wait()
        win.session.close()
        lock.unlock()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        if QApplication.instance():
            QMessageBox.critical(None, APP, str(e))
        else:
            raise
        sys.exit(1)
