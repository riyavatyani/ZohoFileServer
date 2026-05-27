"""
client_pyqt.py — PyQt6 Desktop Client
=======================================
Install: pip install PyQt6
Run:     python client_pyqt.py

Features:
  - VS Code-style dark theme via QSS stylesheets
  - Login page with animated connect button
  - Dashboard: storage stats, pie chart, recent transfers
  - File browser: drag-drop upload, breadcrumb navigation,
    sortable table, row actions, right-click context menu
  - File preview: text (syntax-aware), image, hex dump
  - Transfer history panel with filter
  - Progress dialogs with speed + ETA
  - Change password dialog
  - All operations fully threaded — UI never freezes
"""

import os
import sys
import json
import time
import tempfile
import threading
from pathlib import Path

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QStackedWidget,
    QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout,
    QLabel, QPushButton, QLineEdit, QFrame, QSplitter,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QDialog, QDialogButtonBox, QProgressBar, QTextEdit, QScrollArea,
    QFileDialog, QMessageBox, QInputDialog, QMenu, QTabWidget,
    QSizePolicy, QListWidget, QListWidgetItem, QToolBar, QStatusBar,
    QTreeWidget, QTreeWidgetItem,
)
from PyQt6.QtCore import (
    Qt, QThread, pyqtSignal, QSize, QTimer, QMimeData, QPoint,
    QRunnable, QThreadPool, pyqtSlot, QObject,
)
from PyQt6.QtGui import (
    QFont, QColor, QPalette, QDragEnterEvent, QDropEvent,
    QAction, QIcon, QPixmap, QPainter, QBrush, QPen,
    QLinearGradient, QKeySequence,
)

from connection import ServerConnection
import hashlib
import gzip
import subprocess
import socket as _socket


# ─────────────────────────────────────────────
#  THEME / PALETTE
# ─────────────────────────────────────────────
QSS = """
QMainWindow, QDialog, QWidget#root {
    background: #0f0f1a;
    color: #e2e8f0;
}
QWidget {
    background: transparent;
    color: #e2e8f0;
    font-family: 'Segoe UI', Arial, sans-serif;
    font-size: 13px;
}
/* ── Cards ── */
QFrame#card {
    background: #1a1a2e;
    border: 1px solid #2e2e4e;
    border-radius: 10px;
}
QFrame#topbar {
    background: #141428;
    border-bottom: 1px solid #2e2e4e;
}
QFrame#sidebar {
    background: #141428;
    border-right: 1px solid #2e2e4e;
}
/* ── Buttons ── */
QPushButton {
    background: #1e1e32;
    color: #c8c8e8;
    border: 1px solid #2e2e4e;
    border-radius: 7px;
    padding: 7px 16px;
    font-weight: 500;
}
QPushButton:hover { background: #2a2a44; border-color: #4a4a7a; }
QPushButton:pressed { background: #1a1a2e; }
QPushButton:disabled { color: #4a4a6a; border-color: #1e1e32; }
QPushButton#primary {
    background: #7c6af7;
    color: white;
    border: none;
    font-weight: 600;
}
QPushButton#primary:hover { background: #6a58e0; }
QPushButton#primary:pressed { background: #5a48c8; }
QPushButton#danger {
    background: transparent;
    color: #f87171;
    border: 1px solid #f8717140;
}
QPushButton#danger:hover { background: #f8717115; }
QPushButton#success {
    background: #4ade8020;
    color: #4ade80;
    border: 1px solid #4ade8040;
}
QPushButton#success:hover { background: #4ade8035; }
/* ── Inputs ── */
QLineEdit {
    background: #1a1a2e;
    border: 1px solid #2e2e4e;
    border-radius: 7px;
    padding: 8px 12px;
    color: #e2e8f0;
    selection-background-color: #7c6af7;
}
QLineEdit:focus { border-color: #7c6af7; }
/* ── Table ── */
QTableWidget {
    background: #141428;
    gridline-color: #1e1e32;
    border: none;
    color: #e2e8f0;
    selection-background-color: #7c6af730;
    selection-color: #e2e8f0;
    alternate-background-color: #161626;
}
QTableWidget::item { padding: 6px 10px; border: none; }
QTableWidget::item:hover { background: #7c6af715; }
QTableWidget::item:selected { background: #7c6af730; color: #e2e8f0; }
QHeaderView::section {
    background: #1a1a2e;
    color: #7878a0;
    border: none;
    border-bottom: 1px solid #2e2e4e;
    padding: 8px 10px;
    font-weight: 600;
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}
QHeaderView::section:hover { color: #e2e8f0; background: #22223a; }
/* ── Scrollbar ── */
QScrollBar:vertical {
    background: #141428; width: 6px; margin: 0;
}
QScrollBar::handle:vertical {
    background: #2e2e4e; border-radius: 3px; min-height: 20px;
}
QScrollBar::handle:vertical:hover { background: #3e3e5e; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal {
    background: #141428; height: 6px; margin: 0;
}
QScrollBar::handle:horizontal {
    background: #2e2e4e; border-radius: 3px; min-width: 20px;
}
QScrollBar::handle:horizontal:hover { background: #3e3e5e; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
/* ── Progress ── */
QProgressBar {
    background: #1e1e32;
    border: none;
    border-radius: 4px;
    height: 6px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 #7c6af7, stop:1 #a78bfa);
    border-radius: 4px;
}
/* ── Tabs ── */
QTabWidget::pane {
    border: none;
    background: #0f0f1a;
}
QTabBar::tab {
    background: transparent;
    color: #7878a0;
    padding: 10px 20px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 500;
}
QTabBar::tab:selected {
    color: #7c6af7;
    border-bottom-color: #7c6af7;
}
QTabBar::tab:hover:!selected { color: #c8c8e8; }
/* ── TextEdit ── */
QTextEdit {
    background: #141428;
    border: 1px solid #2e2e4e;
    border-radius: 8px;
    color: #e2e8f0;
    font-family: 'Consolas', 'JetBrains Mono', monospace;
    font-size: 12px;
    padding: 8px;
    selection-background-color: #7c6af7;
}
/* ── Menu ── */
QMenu {
    background: #1a1a2e;
    border: 1px solid #2e2e4e;
    border-radius: 8px;
    padding: 4px;
    color: #e2e8f0;
}
QMenu::item { padding: 8px 20px 8px 12px; border-radius: 5px; }
QMenu::item:selected { background: #7c6af720; color: #a78bfa; }
QMenu::separator { height: 1px; background: #2e2e4e; margin: 4px 8px; }
/* ── Status bar ── */
QStatusBar {
    background: #141428;
    border-top: 1px solid #2e2e4e;
    color: #7878a0;
    font-size: 12px;
    padding: 3px 12px;
}
/* ── Live Events badge ── */
QLabel#event_badge {
    background: #4ade8030;
    color: #4ade80;
    border: 1px solid #4ade8050;
    border-radius: 10px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#event_badge_warn {
    background: #fbbf2430;
    color: #fbbf24;
    border: 1px solid #fbbf2450;
    border-radius: 10px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}
/* ── Log viewer ── */
QTextEdit#logview {
    background: #0a0a12;
    color: #4ade80;
    font-family: Consolas, monospace;
    font-size: 11px;
    border: 1px solid #1e1e32;
    border-radius: 6px;
}
/* ── Tooltip ── */
QToolTip {
    background: #1a1a2e;
    border: 1px solid #3e3e5e;
    border-radius: 6px;
    color: #e2e8f0;
    padding: 6px 10px;
}
"""

# Colors
C = {
    "bg":      "#0f0f1a",
    "surface": "#1a1a2e",
    "card":    "#22223a",
    "border":  "#2e2e4e",
    "accent":  "#7c6af7",
    "green":   "#4ade80",
    "red":     "#f87171",
    "yellow":  "#fbbf24",
    "cyan":    "#38bdf8",
    "text":    "#e2e8f0",
    "muted":   "#7878a0",
}

FILE_ICONS = {
    "dir": "📁",
    ".py": "🐍", ".js": "📜", ".ts": "📜", ".jsx": "📜", ".tsx": "📜",
    ".html": "🌐", ".css": "🎨", ".md": "📄", ".txt": "📄",
    ".json": "📋", ".xml": "📋", ".yaml": "📋", ".yml": "📋",
    ".jpg": "🖼", ".jpeg": "🖼", ".png": "🖼", ".gif": "🖼",
    ".bmp": "🖼", ".svg": "🖼", ".webp": "🖼",
    ".mp4": "🎬", ".avi": "🎬", ".mkv": "🎬", ".mov": "🎬",
    ".mp3": "🎵", ".wav": "🎵", ".flac": "🎵",
    ".pdf": "📕", ".doc": "📄", ".docx": "📄",
    ".csv": "📊", ".xlsx": "📊", ".xls": "📊",
    ".zip": "📦", ".tar": "📦", ".gz": "📦", ".rar": "📦",
    ".exe": "⚙", ".sh": "⚙", ".bat": "⚙",
    ".sql": "🗄", ".db": "🗄",
}
TEXT_EXTS = {".txt",".py",".js",".ts",".jsx",".tsx",".html",".css",".md",
             ".json",".xml",".yaml",".yml",".csv",".log",".sh",".bat",
             ".ini",".cfg",".sql",".java",".c",".cpp",".h",".cs",".go",
             ".rs",".rb",".php",".toml",".env"}
IMAGE_EXTS = {".jpg",".jpeg",".png",".gif",".bmp",".webp",".ico"}
PDF_EXTS  = {".pdf"}


def get_icon(name: str, ftype: str) -> str:
    if ftype == "dir":
        return "📁"
    ext = Path(name).suffix.lower()
    return FILE_ICONS.get(ext, "📄")


def fmt_size(b: int) -> str:
    for u in ("B","KB","MB","GB","TB"):
        if b < 1024: return f"{b:.1f} {u}"
        b /= 1024
    return f"{b:.1f} TB"


def fmt_time(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


# ─────────────────────────────────────────────
#  WORKER — run callables in QThreadPool
# ─────────────────────────────────────────────
class _Signals(QObject):
    done    = pyqtSignal(object)
    error   = pyqtSignal(str)
    progress = pyqtSignal(int, int)


class Worker(QRunnable):
    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.signals = _Signals()
        self.setAutoDelete(True)

    @pyqtSlot()
    def run(self):
        try:
            result = self.fn(*self.args, **self.kwargs)
            self.signals.done.emit(result)
        except Exception as e:
            self.signals.error.emit(str(e))


def run_async(fn, *args, on_done=None, on_error=None, **kwargs):
    w = Worker(fn, *args, **kwargs)
    if on_done:  w.signals.done.connect(on_done)
    if on_error: w.signals.error.connect(on_error)
    QThreadPool.globalInstance().start(w)
    return w


# ─────────────────────────────────────────────
#  STAT CARD WIDGET
# ─────────────────────────────────────────────
class StatCard(QFrame):
    def __init__(self, icon: str, label: str, value: str, color: str):
        super().__init__()
        self.setObjectName("card")
        self.setMinimumWidth(140)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)

        top = QHBoxLayout()
        icon_lbl = QLabel(icon)
        icon_lbl.setStyleSheet(f"font-size: 20px; color: {color};")
        top.addWidget(icon_lbl)
        top.addStretch()
        lay.addLayout(top)

        self._val = QLabel(value)
        self._val.setStyleSheet(f"font-size: 24px; font-weight: 700; color: {color};")
        lay.addWidget(self._val)

        lbl = QLabel(label)
        lbl.setStyleSheet("color: #7878a0; font-size: 12px;")
        lay.addWidget(lbl)

    def set_value(self, v: str):
        self._val.setText(v)


# ─────────────────────────────────────────────
#  PROGRESS DIALOG
# ─────────────────────────────────────────────
class ProgressDialog(QDialog):
    def __init__(self, parent, title: str, filename: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setFixedSize(440, 120)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowCloseButtonHint)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(8)

        self._name = QLabel(filename)
        self._name.setStyleSheet("font-weight: 500; color: #e2e8f0;")
        self._name.setWordWrap(True)
        lay.addWidget(self._name)

        self._bar = QProgressBar()
        self._bar.setRange(0, 100)
        lay.addWidget(self._bar)

        self._info = QLabel("Starting…")
        self._info.setStyleSheet("color: #7878a0; font-size: 12px;")
        lay.addWidget(self._info)

        self._start = time.time()

    def update_progress(self, done: int, total: int):
        pct = int(done / total * 100) if total else 0
        self._bar.setValue(pct)
        elapsed = time.time() - self._start
        speed = done / elapsed if elapsed > 0.1 else 0
        eta = int((total - done) / speed) if speed > 0 else 0
        self._info.setText(
            f"{fmt_size(done)} / {fmt_size(total)}  ({pct}%)   "
            f"{fmt_size(int(speed))}/s   ETA {eta}s"
        )
        QApplication.processEvents()


# ─────────────────────────────────────────────
#  FILE PREVIEW DIALOG
# ─────────────────────────────────────────────
class PreviewDialog(QDialog):
    def __init__(self, parent, name: str, data: bytes, total: int):
        super().__init__(parent)
        self.setWindowTitle(f"Preview — {name}")
        self.resize(820, 580)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Header
        hdr = QFrame()
        hdr.setStyleSheet("background:#1a1a2e; border-bottom:1px solid #2e2e4e;")
        hdr_lay = QHBoxLayout(hdr)
        hdr_lay.setContentsMargins(16, 10, 16, 10)
        icon_lbl = QLabel(get_icon(name, "file"))
        icon_lbl.setStyleSheet("font-size:18px;")
        hdr_lay.addWidget(icon_lbl)
        title = QLabel(name)
        title.setStyleSheet("font-weight:600; color:#e2e8f0; font-size:13px;")
        hdr_lay.addWidget(title)
        hdr_lay.addStretch()
        size_s = fmt_size(len(data))
        if len(data) < total:
            size_s += f"  (preview — full: {fmt_size(total)})"
        sz_lbl = QLabel(size_s)
        sz_lbl.setStyleSheet("color:#7878a0; font-size:12px;")
        hdr_lay.addWidget(sz_lbl)
        lay.addWidget(hdr)

        # Content
        ext = Path(name).suffix.lower()
        if ext in IMAGE_EXTS:
            self._show_image(lay, data, name)
        elif ext in PDF_EXTS:
            self._show_pdf(lay, data, name)
        elif ext in TEXT_EXTS:
            self._show_text(lay, data)
        else:
            self._show_hex(lay, data)

        # Close button
        btn = QPushButton("Close")
        btn.setObjectName("primary")
        btn.setFixedWidth(100)
        btn.clicked.connect(self.accept)
        foot = QHBoxLayout()
        foot.setContentsMargins(16, 8, 16, 12)
        foot.addStretch()
        foot.addWidget(btn)
        lay.addLayout(foot)

    def _show_text(self, lay, data: bytes):
        try:
            text = data.decode("utf-8", errors="replace")
        except Exception:
            text = repr(data)
        te = QTextEdit()
        te.setReadOnly(True)
        te.setPlainText(text)
        te.setFont(QFont("Consolas", 10))
        lay.addWidget(te)

    def _show_image(self, lay, data: bytes, name: str = ""):
        ext = Path(name).suffix.lower() if name else ".img"
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
        tmp.write(data)
        tmp.close()
        pix = QPixmap(tmp.name)
        os.unlink(tmp.name)
        if pix.isNull():
            self._show_text(lay, b"Cannot display image.")
            return
        # Zoomable image viewer
        self._pix_orig = pix
        self._zoom = 1.0
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._img_lbl = QLabel()
        self._img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._img_lbl.setStyleSheet("background:#0f0f1a;")
        scroll.setWidget(self._img_lbl)
        lay.addWidget(scroll)
        # Zoom controls
        zoom_bar = QHBoxLayout()
        zoom_bar.setContentsMargins(8, 4, 8, 4)
        for txt, delta in [("🔍−", -0.25), ("Fit", 0), ("🔍+", 0.25)]:
            b = QPushButton(txt)
            b.setFixedWidth(60)
            d = delta
            b.clicked.connect(lambda _, d=d: self._zoom_image(d))
            zoom_bar.addWidget(b)
        zoom_bar.addStretch()
        lay.addLayout(zoom_bar)
        self._zoom_image(0)  # initial fit

    def _zoom_image(self, delta: float):
        if not hasattr(self, "_pix_orig"): return
        if delta == 0:
            # Fit to window
            self._zoom = 1.0
            scaled = self._pix_orig.scaled(
                780, 480,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
        else:
            self._zoom = max(0.1, min(5.0, self._zoom + delta))
            new_w = int(self._pix_orig.width()  * self._zoom)
            new_h = int(self._pix_orig.height() * self._zoom)
            scaled = self._pix_orig.scaled(
                new_w, new_h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
        self._img_lbl.setPixmap(scaled)

    def _show_pdf(self, lay, data: bytes, name: str):
        """Show PDF: try Qt PDF module, fallback to info + save button."""
        try:
            from PyQt6.QtPdf import QPdfDocument
            from PyQt6.QtPdfWidgets import QPdfView
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
            tmp.write(data)
            tmp.close()
            self._pdf_tmp = tmp.name
            doc = QPdfDocument(self)
            doc.load(tmp.name)
            view = QPdfView(self)
            view.setDocument(doc)
            view.setPageMode(QPdfView.PageMode.MultiPage)
            view.setZoomMode(QPdfView.ZoomMode.FitInView)
            lay.addWidget(view)
            self._pdf_doc = doc  # keep ref
        except Exception:
            # Fallback: save to temp and show info
            info = QLabel(
                f"📕  PDF preview requires PyQt6.QtPdf (included in PyQt6 ≥ 6.4)\n"
                f"File: {name}  |  Size: {fmt_size(len(data))}\n\n"
                f"Click 'Save PDF' below to open it in your system PDF viewer."
            )
            info.setStyleSheet("color:#e2e8f0; font-size:13px; padding:20px;")
            info.setAlignment(Qt.AlignmentFlag.AlignCenter)
            info.setWordWrap(True)
            lay.addWidget(info)
            # Save button
            save_row = QHBoxLayout()
            save_row.setContentsMargins(8,4,8,4)
            save_btn = QPushButton("💾  Save PDF to disk")
            save_btn.setObjectName("primary")
            save_btn.setFixedWidth(200)
            _data = data; _name = name
            def _save_pdf():
                path, _ = QFileDialog.getSaveFileName(self, "Save PDF", _name, "PDF (*.pdf)")
                if path:
                    with open(path, "wb") as ff: ff.write(_data)
                    import subprocess, sys
                    if sys.platform == "win32": os.startfile(path)
                    elif sys.platform == "darwin": subprocess.run(["open", path])
                    else: subprocess.run(["xdg-open", path])
            save_btn.clicked.connect(_save_pdf)
            save_row.addStretch(); save_row.addWidget(save_btn); save_row.addStretch()
            lay.addLayout(save_row)

    def _show_hex(self, lay, data: bytes):
        lines = []
        for i in range(0, min(len(data), 4096), 16):
            chunk = data[i:i+16]
            hex_p = " ".join(f"{b:02x}" for b in chunk)
            asc_p = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            lines.append(f"{i:08x}  {hex_p:<47}  {asc_p}")
        if len(data) > 4096:
            lines.append(f"\n... ({fmt_size(len(data) - 4096)} more not shown)")
        te = QTextEdit()
        te.setReadOnly(True)
        te.setPlainText("\n".join(lines))
        te.setFont(QFont("Consolas", 10))
        lay.addWidget(te)


# ─────────────────────────────────────────────
#  CHANGE PASSWORD DIALOG
# ─────────────────────────────────────────────
class ChangePasswordDialog(QDialog):
    def __init__(self, parent, conn: ServerConnection):
        super().__init__(parent)
        self.setWindowTitle("Change Password")
        self.setFixedSize(360, 260)
        self._conn = conn
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)

        QLabel_h = QLabel("Change Password")
        QLabel_h.setStyleSheet("font-size:16px; font-weight:700; color:#e2e8f0;")
        lay.addWidget(QLabel_h)

        form = QFormLayout()
        form.setSpacing(10)
        self._old = QLineEdit(); self._old.setEchoMode(QLineEdit.EchoMode.Password)
        self._new = QLineEdit(); self._new.setEchoMode(QLineEdit.EchoMode.Password)
        self._cnf = QLineEdit(); self._cnf.setEchoMode(QLineEdit.EchoMode.Password)
        for lbl, w in [("Current:", self._old), ("New:", self._new), ("Confirm:", self._cnf)]:
            l = QLabel(lbl)
            l.setStyleSheet("color:#7878a0; font-size:12px;")
            form.addRow(l, w)
        lay.addLayout(form)

        self._msg = QLabel("")
        self._msg.setStyleSheet("color: #f87171; font-size: 12px;")
        self._msg.setWordWrap(True)
        lay.addWidget(self._msg)

        lay.addStretch()
        btns = QHBoxLayout()
        cancel = QPushButton("Cancel"); cancel.clicked.connect(self.reject)
        ok = QPushButton("Change"); ok.setObjectName("primary")
        ok.clicked.connect(self._do_change)
        btns.addStretch(); btns.addWidget(cancel); btns.addWidget(ok)
        lay.addLayout(btns)
        self._cnf.returnPressed.connect(self._do_change)

    def _do_change(self):
        old, new, cnf = self._old.text(), self._new.text(), self._cnf.text()
        if not old or not new:
            self._msg.setText("All fields required."); return
        if new != cnf:
            self._msg.setText("New passwords do not match."); return
        if len(new) < 6:
            self._msg.setText("Minimum 6 characters."); return
        self._msg.setText("Changing…")
        def do():
            return self._conn.change_password(old, new)
        run_async(do,
            on_done=lambda r: (
                QMessageBox.information(self, "Success", "Password changed!"),
                self.accept()
            ) if "200" in r else self._msg.setText("Wrong current password."),
            on_error=lambda e: self._msg.setText(e)
        )


# ─────────────────────────────────────────────
#  DASHBOARD TAB
# ─────────────────────────────────────────────
class DashboardTab(QWidget):
    def __init__(self, conn: ServerConnection, history: list):
        super().__init__()
        self._conn    = conn
        self._history = history
        self._build()
        self.refresh()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(20)

        # Title
        title = QLabel(f"Welcome, {self._conn.username}")
        title.setStyleSheet("font-size:20px; font-weight:700; color:#e2e8f0;")
        root.addWidget(title)
        sub = QLabel(f"Connected to {self._conn.host}:{self._conn.port}")
        sub.setStyleSheet("color:#7878a0; font-size:12px; margin-top:-14px;")
        root.addWidget(sub)

        # Stat cards
        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)
        self._c_size  = StatCard("💾", "Storage used",     "—", C["cyan"])
        self._c_files = StatCard("📄", "Files",            "—", C["green"])
        self._c_dirs  = StatCard("📁", "Folders",          "—", C["yellow"])
        self._c_sess  = StatCard("👥", "Active sessions",  "—", C["accent"])
        for c in (self._c_size, self._c_files, self._c_dirs, self._c_sess):
            cards_row.addWidget(c)
        root.addLayout(cards_row)

        # Middle row: mini pie + recent transfers
        mid = QHBoxLayout()
        mid.setSpacing(16)

        # Storage card (text-based progress)
        stor_card = QFrame()
        stor_card.setObjectName("card")
        stor_card.setFixedWidth(240)
        stor_lay = QVBoxLayout(stor_card)
        stor_lay.setContentsMargins(16, 14, 16, 14)
        stor_lay.setSpacing(8)
        QLabel_ = QLabel("Storage")
        QLabel_.setStyleSheet("color:#7878a0; font-size:11px; font-weight:600; letter-spacing:1px;")
        stor_lay.addWidget(QLabel_)
        self._stor_bar = QProgressBar()
        self._stor_bar.setRange(0, 100)
        self._stor_bar.setValue(0)
        self._stor_bar.setTextVisible(False)
        self._stor_bar.setFixedHeight(8)
        stor_lay.addWidget(self._stor_bar)
        self._stor_lbl = QLabel("— used")
        self._stor_lbl.setStyleSheet("color:#e2e8f0; font-size:13px; font-weight:600;")
        stor_lay.addWidget(self._stor_lbl)
        self._free_lbl = QLabel("")
        self._free_lbl.setStyleSheet("color:#7878a0; font-size:12px;")
        stor_lay.addWidget(self._free_lbl)
        stor_lay.addStretch()
        mid.addWidget(stor_card)

        # Recent transfers
        rec_card = QFrame()
        rec_card.setObjectName("card")
        rec_lay = QVBoxLayout(rec_card)
        rec_lay.setContentsMargins(16, 14, 16, 14)
        rec_lay.setSpacing(6)
        rec_hdr = QLabel("Recent Transfers")
        rec_hdr.setStyleSheet("color:#7878a0; font-size:11px; font-weight:600; letter-spacing:1px;")
        rec_lay.addWidget(rec_hdr)
        self._rec_table = QTableWidget(0, 4)
        self._rec_table.setHorizontalHeaderLabels(["", "File", "Size", "Time"])
        self._rec_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._rec_table.horizontalHeader().setDefaultSectionSize(70)
        self._rec_table.setColumnWidth(0, 30)
        self._rec_table.verticalHeader().setVisible(False)
        self._rec_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._rec_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._rec_table.setAlternatingRowColors(True)
        self._rec_table.setShowGrid(False)
        rec_lay.addWidget(self._rec_table)
        mid.addWidget(rec_card)
        root.addLayout(mid)
        root.addStretch()

    def refresh(self):
        def fetch():
            info   = self._conn.disk_info()
            status = self._conn.server_status()
            return info, status
        run_async(fetch, on_done=self._update, on_error=lambda e: None)

    def _update(self, result):
        info, status = result
        used = info.get("total_size", 0)
        fc   = info.get("file_count", 0)
        dc   = info.get("dir_count",  0)
        sess = status.get("active_sessions", "—")
        cap  = 1024 * 1024 * 1024   # assume 1 GB cap display
        pct  = min(100, int(used / cap * 100))

        self._c_size.set_value(fmt_size(used))
        self._c_files.set_value(str(fc))
        self._c_dirs.set_value(str(dc))
        self._c_sess.set_value(str(sess))
        self._stor_bar.setValue(pct)
        self._stor_lbl.setText(fmt_size(used) + " used")
        self._free_lbl.setText(f"{pct}% of display cap")

        # Recent transfers
        self._rec_table.setRowCount(0)
        for e in self._history[:8]:
            r = self._rec_table.rowCount()
            self._rec_table.insertRow(r)
            arrow = "⬆" if e["direction"] == "upload" else "⬇"
            col   = "#4ade80" if e["direction"] == "upload" else "#38bdf8"
            a = QTableWidgetItem(arrow)
            a.setForeground(QColor(col))
            a.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._rec_table.setItem(r, 0, a)
            self._rec_table.setItem(r, 1, QTableWidgetItem(e["name"]))
            sz = QTableWidgetItem(fmt_size(e["size"]))
            sz.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._rec_table.setItem(r, 2, sz)
            self._rec_table.setItem(r, 3, QTableWidgetItem(fmt_time(e["time"])))


# ─────────────────────────────────────────────
#  FILES TAB
# ─────────────────────────────────────────────
class FilesTab(QWidget):
    upload_done = pyqtSignal()

    def __init__(self, conn: ServerConnection, history: list, dashboard: DashboardTab):
        super().__init__()
        self.setAcceptDrops(True)
        self._conn       = conn
        self._history    = history
        self._dashboard  = dashboard
        self._files: list[dict] = []
        self._path_stack: list[str] = []
        self._current_path = "."
        self._sort_col  = 1
        self._sort_asc  = True
        self._build()
        self.refresh()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Toolbar
        tb = QFrame()
        tb.setStyleSheet("background:#141428; border-bottom:1px solid #2e2e4e;")
        tb_lay = QHBoxLayout(tb)
        tb_lay.setContentsMargins(12, 8, 12, 8)
        tb_lay.setSpacing(6)

        def tbtn(text, obj_name=None, tooltip=None):
            b = QPushButton(text)
            if obj_name: b.setObjectName(obj_name)
            if tooltip:  b.setToolTip(tooltip)
            b.setFixedHeight(32)
            return b

        self._btn_up    = tbtn("⬆  Upload",    "primary", "Upload files (or drag & drop)")
        self._btn_dl    = tbtn("⬇  Download",  "success", "Download selected file")
        self._btn_prev  = tbtn("👁  Preview",   None,      "Preview selected file")
        self._btn_del   = tbtn("🗑  Delete",    "danger",  "Delete selected item")
        self._btn_mkdir = tbtn("📁  New Folder")
        self._btn_ren   = tbtn("✏  Rename")
        self._btn_copy  = tbtn("⧉  Copy",      None,      "Server-side copy")
        self._btn_share = tbtn("🔗  Share",     None,      "Create shareable link")
        self._btn_ver   = tbtn("🕒  Versions",  None,      "View/restore file versions")
        self._btn_ref   = tbtn("⟳")
        self._btn_ref.setFixedWidth(36)

        for b in (self._btn_up, self._btn_dl, self._btn_prev,
                  self._btn_del, self._btn_mkdir, self._btn_ren,
                  self._btn_copy, self._btn_share, self._btn_ver):
            tb_lay.addWidget(b)
            b.setEnabled(False)

        self._btn_up.setEnabled(True)
        self._btn_mkdir.setEnabled(True)
        tb_lay.addStretch()

        self._search = QLineEdit()
        self._search.setPlaceholderText("🔍  Search files…")
        self._search.setFixedWidth(200)
        self._search.textChanged.connect(self._filter)
        tb_lay.addWidget(self._search)
        tb_lay.addWidget(self._btn_ref)
        root.addWidget(tb)

        # Breadcrumb
        self._bc_frame = QFrame()
        self._bc_frame.setStyleSheet(
            "background:#141428; border-bottom:1px solid #1e1e32;")
        self._bc_lay = QHBoxLayout(self._bc_frame)
        self._bc_lay.setContentsMargins(12, 5, 12, 5)
        self._bc_lay.setSpacing(2)
        root.addWidget(self._bc_frame)
        self._render_breadcrumb()

        # File table
        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["", "Name", "Size", "Type", "Modified"])
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 36)
        self._table.setColumnWidth(2, 90)
        self._table.setColumnWidth(3, 70)
        self._table.setColumnWidth(4, 155)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setAlternatingRowColors(True)
        self._table.setShowGrid(False)
        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.setSortingEnabled(False)
        root.addWidget(self._table)

        # Status bar at bottom of tab
        self._tab_status = QLabel("  Loading…")
        self._tab_status.setStyleSheet(
            "background:#141428; border-top:1px solid #1e1e32;"
            "color:#7878a0; font-size:12px; padding:4px 12px;")
        root.addWidget(self._tab_status)

        # Signals
        self._btn_up.clicked.connect(self._upload)
        self._btn_dl.clicked.connect(self._download)
        self._btn_prev.clicked.connect(self._preview)
        self._btn_del.clicked.connect(self._delete)
        self._btn_mkdir.clicked.connect(self._mkdir)
        self._btn_ren.clicked.connect(self._rename)
        self._btn_ref.clicked.connect(self.refresh)
        self._btn_copy.clicked.connect(self._copy_file)
        self._btn_share.clicked.connect(self._share_file)
        self._btn_ver.clicked.connect(self._file_versions)
        self._table.itemSelectionChanged.connect(self._on_selection)
        self._table.cellDoubleClicked.connect(self._on_double_click)
        self._table.customContextMenuRequested.connect(self._context_menu)
        self._table.horizontalHeader().sectionClicked.connect(self._on_sort_click)

    # ── Breadcrumb ─────────────────────────────

    def _render_breadcrumb(self):
        for i in reversed(range(self._bc_lay.count())):
            w = self._bc_lay.itemAt(i).widget()
            if w: w.deleteLater()

        def bc_btn(text, callback):
            b = QPushButton(text)
            b.setStyleSheet(
                "background:transparent; border:none; color:#7c6af7;"
                "font-size:12px; padding:2px 4px;")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(callback)
            return b

        root_btn = bc_btn("🏠 root", lambda: self._navigate_to("."))
        self._bc_lay.addWidget(root_btn)

        for i, part in enumerate(self._path_stack):
            sep = QLabel(" / ")
            sep.setStyleSheet("color:#3e3e5e; font-size:12px;")
            self._bc_lay.addWidget(sep)
            idx = i
            if i == len(self._path_stack) - 1:
                lbl = QLabel(part)
                lbl.setStyleSheet("color:#e2e8f0; font-size:12px; font-weight:600;")
                self._bc_lay.addWidget(lbl)
            else:
                cum = "/".join(self._path_stack[:i+1])
                btn = bc_btn(part, lambda _, p=cum: self._navigate_to(p))
                self._bc_lay.addWidget(btn)

        self._bc_lay.addStretch()

        if self._path_stack:
            back = QPushButton("← Back")
            back.setStyleSheet(
                "background:#1e1e32; border:1px solid #2e2e4e; color:#7878a0;"
                "border-radius:5px; font-size:11px; padding:2px 10px;")
            back.clicked.connect(self._navigate_back)
            self._bc_lay.addWidget(back)

    # ── Navigation ─────────────────────────────

    def _navigate_to(self, path: str):
        if path == ".":
            self._path_stack = []
            self._current_path = "."
        else:
            self._current_path = path
            self._path_stack = path.split("/")
        self._render_breadcrumb()
        self.refresh()

    def _navigate_back(self):
        if self._path_stack:
            self._path_stack.pop()
            self._current_path = "/".join(self._path_stack) if self._path_stack else "."
        self._render_breadcrumb()
        self.refresh()

    # ── Refresh / populate ────────────────────

    def refresh(self, delay: float = 0.0):
        self._tab_status.setText("  Loading…")
        def fetch():
            if delay: time.sleep(delay)
            return self._conn.list_files(self._current_path)
        run_async(fetch, on_done=self._populate, on_error=self._on_err)

    def _populate(self, files: list[dict]):
        self._files = files
        self._filter(self._search.text())
        total = len(files)
        dirs  = sum(1 for f in files if f["type"] == "dir")
        self._tab_status.setText(
            f"  {total} item{'s' if total != 1 else ''}   "
            f"({dirs} folder{'s' if dirs != 1 else ''})   "
            f"{'root' if self._current_path == '.' else self._current_path}")

    def _filter(self, query: str = ""):
        q = query.lower()
        filtered = [f for f in self._files if q in f["name"].lower()]
        # dirs first
        dirs  = sorted([f for f in filtered if f["type"] == "dir"],
                       key=lambda x: x.get("name","").lower(),
                       reverse=not self._sort_asc)
        fls   = sorted([f for f in filtered if f["type"] == "file"],
                       key=lambda x: x.get(
                           ["name","name","size","type","modified"][self._sort_col], ""),
                       reverse=not self._sort_asc)
        self._render_table(dirs + fls)

    def _render_table(self, files: list[dict]):
        self._table.setRowCount(0)
        for f in files:
            r = self._table.rowCount()
            self._table.insertRow(r)
            # Icon
            ic = QTableWidgetItem(get_icon(f["name"], f["type"]))
            ic.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            ic.setData(Qt.ItemDataRole.UserRole, f)
            self._table.setItem(r, 0, ic)
            # Name
            nm = QTableWidgetItem(f["name"])
            if f["type"] == "dir":
                nm.setForeground(QColor(C["yellow"]))
            elif Path(f["name"]).suffix.lower() in {
                ".py",".js",".ts",".jsx",".go",".rs",".java",".c",".cpp"}:
                nm.setForeground(QColor(C["cyan"]))
            else:
                nm.setForeground(QColor(C["text"]))
            self._table.setItem(r, 1, nm)
            # Size
            sz = QTableWidgetItem(
                fmt_size(f["size"]) if f["type"] == "file" else "—")
            sz.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            sz.setForeground(QColor(C["muted"]))
            self._table.setItem(r, 2, sz)
            # Type
            tp = QTableWidgetItem(f["type"])
            tp.setForeground(QColor(C["muted"]))
            tp.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setItem(r, 3, tp)
            # Modified
            mod = QTableWidgetItem(f.get("modified","")[:16])
            mod.setForeground(QColor(C["muted"]))
            self._table.setItem(r, 4, mod)
        self._table.setRowHeight(0, 34) if files else None
        for r in range(self._table.rowCount()):
            self._table.setRowHeight(r, 34)

    def _on_err(self, msg: str):
        self._tab_status.setText(f"  Error: {msg}")

    def _on_sort_click(self, col: int):
        if col == 0: return
        if self._sort_col == col:
            self._sort_asc = not self._sort_asc
        else:
            self._sort_col = col
            self._sort_asc = True
        self._filter(self._search.text())

    # ── Selection ──────────────────────────────

    def _on_selection(self):
        has  = len(self._table.selectedItems()) > 0
        f    = self._selected_file()
        is_f = has and f and f["type"] == "file"
        self._btn_dl.setEnabled(is_f)
        self._btn_prev.setEnabled(is_f)
        self._btn_del.setEnabled(has)
        self._btn_ren.setEnabled(has)
        self._btn_copy.setEnabled(has)
        self._btn_share.setEnabled(is_f)
        self._btn_ver.setEnabled(is_f)

    def _selected_file(self) -> dict | None:
        rows = self._table.selectedItems()
        if not rows:
            return None
        return self._table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)

    def _on_double_click(self, row: int, col: int):
        f = self._table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if f["type"] == "dir":
            new_path = f["name"] if self._current_path == "." \
                       else f"{self._current_path}/{f['name']}"
            self._navigate_to(new_path)
        else:
            ext = Path(f["name"]).suffix.lower()
            if ext in TEXT_EXTS or ext in IMAGE_EXTS or ext in PDF_EXTS:
                self._preview()
            else:
                self._download()

    # ── Context menu ───────────────────────────

    def _context_menu(self, pos: QPoint):
        f = self._selected_file()
        if not f: return
        menu = QMenu(self)
        if f["type"] == "dir":
            menu.addAction("Open folder",  lambda: self._on_double_click(
                self._table.currentRow(), 0))
        else:
            menu.addAction("⬇  Download",  self._download)
            ext = Path(f["name"]).suffix.lower()
            if ext in TEXT_EXTS or ext in IMAGE_EXTS or ext in PDF_EXTS:
                menu.addAction("👁  Preview", self._preview)
        menu.addSeparator()
        menu.addAction("⧉  Copy",     self._copy_file)
        if f["type"] == "file":
            menu.addAction("🔗  Share Link",  self._share_file)
            menu.addAction("🕒  Versions",    self._file_versions)
            menu.addAction("🔒  Checksum",    self._file_checksum)
        menu.addSeparator()
        menu.addAction("✏  Rename", self._rename)
        menu.addAction("🗑  Delete", self._delete)
        menu.exec(self._table.viewport().mapToGlobal(pos))

    # ── Drag & Drop ────────────────────────────

    def dragEnterEvent(self, e: QDragEnterEvent):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e: QDropEvent):
        urls = e.mimeData().urls()
        paths = [u.toLocalFile() for u in urls if Path(u.toLocalFile()).is_file()]
        for p in paths:
            self._upload_single(p)

    # ── File operations ────────────────────────

    def _upload(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Select files to upload")
        for p in paths:
            self._upload_single(p)

    def _upload_single(self, local_path: str):
        name  = Path(local_path).name
        remote = name if self._current_path == "." \
                  else f"{self._current_path}/{name}"
        fsize = os.path.getsize(local_path)

        # ── Floating progress toast (non-blocking) ──────────────────────
        toast = QFrame(self)
        toast.setStyleSheet(
            "QFrame { background:#1a1a2e; border:1px solid #7c6af7;"
            "border-radius:10px; } "
            "QLabel { color:#e2e8f0; font-size:12px; } "
            "QProgressBar { background:#2e2e4e; border:none; border-radius:3px; height:6px; }"
            "QProgressBar::chunk { background:#7c6af7; border-radius:3px; }"
        )
        toast.setFixedWidth(320)
        t_lay = QVBoxLayout(toast)
        t_lay.setContentsMargins(14, 10, 14, 10)
        t_lay.setSpacing(5)
        t_name = QLabel(f"⬆  {name}")
        t_name.setStyleSheet("font-weight:600; color:#e2e8f0;")
        t_name.setMaximumWidth(290)
        t_lay.addWidget(t_name)
        t_bar = QProgressBar()
        t_bar.setRange(0, 100)
        t_bar.setTextVisible(False)
        t_bar.setFixedHeight(6)
        t_lay.addWidget(t_bar)
        t_info = QLabel("Starting…")
        t_info.setStyleSheet("color:#7878a0; font-size:11px;")
        t_lay.addWidget(t_info)
        toast.adjustSize()

        def _pos_toast():
            pw, ph = self.width(), self.height()
            tw, th = toast.width(), toast.height()
            toast.move(pw - tw - 16, ph - th - 40)
        _pos_toast()
        toast.show()
        toast.raise_()
        self._active_toasts = getattr(self, "_active_toasts", [])
        self._active_toasts.append(toast)

        _start = time.time()
        def _update_toast(s, t):
            pct = int(s / t * 100) if t else 0
            elapsed = time.time() - _start
            speed = s / elapsed if elapsed > 0.1 else 0
            eta = int((t - s) / speed) if speed > 0 else 0
            QTimer.singleShot(0, lambda: (
                t_bar.setValue(pct),
                t_info.setText(
                    f"{fmt_size(s)} / {fmt_size(t)}  ({pct}%)  "
                    f"{fmt_size(int(speed))}/s  ETA {eta}s"
                )
            ))

        def do():
            return self._conn.upload(local_path, remote, _update_toast)

        def done(r):
            toast.deleteLater()
            if toast in self._active_toasts: self._active_toasts.remove(toast)
            self._history.insert(0, {"time": time.time(), "direction": "upload",
                                      "name": name, "size": fsize, "status": "ok"})
            self._history = self._history[:100]
            self.refresh(delay=0.3)
            self._dashboard.refresh()
            # Brief success flash
            ok_toast = QFrame(self)
            ok_toast.setStyleSheet(
                "background:#4ade8020; border:1px solid #4ade8060;"
                "border-radius:8px;")
            ok_lay = QHBoxLayout(ok_toast)
            ok_lay.setContentsMargins(12,8,12,8)
            ok_lay.addWidget(QLabel(f"✓  Uploaded: {name}"))
            ok_toast.setFixedWidth(280)
            ok_toast.adjustSize()
            _pos2 = lambda: ok_toast.move(self.width()-ok_toast.width()-16,
                                           self.height()-ok_toast.height()-40)
            _pos2()
            ok_toast.show(); ok_toast.raise_()
            QTimer.singleShot(2500, ok_toast.deleteLater)

        def err(e):
            toast.deleteLater()
            if toast in self._active_toasts: self._active_toasts.remove(toast)
            self._history.insert(0, {"time": time.time(), "direction": "upload",
                                      "name": name, "size": 0, "status": "error"})
            QMessageBox.critical(self, "Upload Failed", e)

        run_async(do, on_done=done, on_error=err)

    def _download(self):
        f = self._selected_file()
        if not f or f["type"] == "dir":
            QMessageBox.information(self, "Download", "Select a file."); return
        save, _ = QFileDialog.getSaveFileName(self, "Save as", f["name"])
        if not save: return
        remote = f.get("path", f["name"])
        dlg = ProgressDialog(self, "Downloading", f["name"])
        dlg.show()

        def do():
            def prog(r, t): QTimer.singleShot(0, lambda: dlg.update_progress(r, t))
            return self._conn.download(remote, save, prog)

        def done(received):
            dlg.close()
            self._history.insert(0, {"time": time.time(), "direction": "download",
                                      "name": f["name"], "size": received, "status": "ok"})

        def err(e):
            dlg.close()
            QMessageBox.critical(self, "Download Failed", e)

        run_async(do, on_done=done, on_error=err)

    def _preview(self):
        f = self._selected_file()
        if not f or f["type"] == "dir": return
        remote = f.get("path", f["name"])

        def do(): return self._conn.download_bytes(remote)
        def done(res): PreviewDialog(self, f["name"], res[0], res[1]).exec()
        def err(e): QMessageBox.critical(self, "Preview Failed", e)
        run_async(do, on_done=done, on_error=err)

    def _delete(self):
        f = self._selected_file()
        if not f: return
        ans = QMessageBox.question(self, "Confirm Delete",
            f"Delete '{f['name']}'? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ans != QMessageBox.StandardButton.Yes: return
        remote = f.get("path", f["name"])
        def do(): return self._conn.delete(remote)
        def done(_): self.refresh(delay=0.2); self._dashboard.refresh()
        def err(e): QMessageBox.critical(self, "Delete Failed", e)
        run_async(do, on_done=done, on_error=err)

    def _mkdir(self):
        name, ok = QInputDialog.getText(self, "New Folder", "Folder name:")
        if not ok or not name.strip(): return
        full = name.strip() if self._current_path == "." \
               else f"{self._current_path}/{name.strip()}"
        def do(): return self._conn.mkdir(full)
        def done(_): self.refresh(delay=0.2)
        def err(e): QMessageBox.critical(self, "Mkdir Failed", e)
        run_async(do, on_done=done, on_error=err)

    def _rename(self):
        f = self._selected_file()
        if not f: return
        new_name, ok = QInputDialog.getText(self, "Rename",
            f"Rename '{f['name']}' to:", text=f["name"])
        if not ok or not new_name.strip(): return
        old_path = f.get("path", f["name"])
        new_path = new_name.strip() if self._current_path == "." \
                   else f"{self._current_path}/{new_name.strip()}"
        def do(): return self._conn.rename(old_path, new_path)
        def done(_): self.refresh(delay=0.2)
        def err(e): QMessageBox.critical(self, "Rename Failed", e)
        run_async(do, on_done=done, on_error=err)


    def _copy_file(self):
        f = self._selected_file()
        if not f: return
        new_name, ok = QInputDialog.getText(
            self, "Copy File", f"Copy '{f['name']}' to new name:", text=f["name"] + "_copy")
        if not ok or not new_name.strip(): return
        src_path = f.get("path", f["name"])
        dst_path = new_name.strip() if self._current_path == "."                    else f"{self._current_path}/{new_name.strip()}"
        def do(): return self._conn.copy_file(src_path, dst_path)
        def done(r):
            self.refresh(delay=0.2)
            # success toast
            ok_t = QFrame(self)
            ok_t.setStyleSheet("background:#4ade8020;border:1px solid #4ade8060;border-radius:8px;")
            ol = QHBoxLayout(ok_t); ol.setContentsMargins(12,8,12,8)
            ol.addWidget(QLabel(f"✓  Copied to: {new_name.strip()}"))
            ok_t.setFixedWidth(300); ok_t.adjustSize()
            ok_t.move(self.width()-ok_t.width()-16, self.height()-ok_t.height()-40)
            ok_t.show(); ok_t.raise_()
            QTimer.singleShot(2500, ok_t.deleteLater)
        def err(e): QMessageBox.critical(self, "Copy Failed", e)
        run_async(do, on_done=done, on_error=err)

    def _share_file(self):
        f = self._selected_file()
        if not f or f["type"] == "dir": return
        remote = f.get("path", f["name"])
        # Ask expiry time
        hours, ok = QInputDialog.getInt(
            self, "Share Link", "Link expires in (hours):", 1, 1, 720)
        if not ok: return
        expires_s = hours * 3600
        def do(): return self._conn.create_share_link(remote, expires_s)
        def done(resp):
            # Parse link ID from response like "200 LINK_ID=abc123 EXPIRES=3600s"
            link_id = ""
            for part in resp.split():
                if part.startswith("LINK_ID="):
                    link_id = part.split("=", 1)[1]
            ShareLinkDialog(self, link_id, f["name"], hours).exec()
        def err(e): QMessageBox.critical(self, "Share Failed", e)
        run_async(do, on_done=done, on_error=err)

    def _file_versions(self):
        f = self._selected_file()
        if not f or f["type"] == "dir": return
        remote = f.get("path", f["name"])
        def do(): return self._conn.get_versions(f["name"])
        def done(versions): VersionsDialog(self, self._conn, f["name"], remote, versions).exec()
        def err(e): QMessageBox.critical(self, "Versions Failed", e)
        run_async(do, on_done=done, on_error=err)

    def _file_checksum(self):
        f = self._selected_file()
        if not f or f["type"] == "dir": return
        remote = f.get("path", f["name"])
        def do(): return self._conn.checksum(remote)
        def done(resp):
            md5 = resp.replace("200 MD5=", "").replace("200 ", "")
            dlg = QDialog(self); dlg.setWindowTitle("File Checksum"); dlg.setFixedSize(480, 180)
            lay = QVBoxLayout(dlg); lay.setContentsMargins(24,20,24,20); lay.setSpacing(12)
            lay.addWidget(QLabel(f"File:  {f['name']}"))
            md5_row = QHBoxLayout()
            md5_lbl = QLabel(f"MD5:  {md5}")
            md5_lbl.setStyleSheet("font-family:Consolas; color:#38bdf8; font-size:13px;")
            md5_row.addWidget(md5_lbl)
            copy_btn = QPushButton("📋 Copy")
            copy_btn.setFixedWidth(80)
            copy_btn.clicked.connect(lambda: (
                QApplication.clipboard().setText(md5),
                copy_btn.setText("✓ Copied!")
            ))
            md5_row.addWidget(copy_btn)
            lay.addLayout(md5_row)
            info = QLabel("Use this MD5 hash to verify file integrity after downloading.")
            info.setStyleSheet("color:#7878a0; font-size:11px;")
            info.setWordWrap(True); lay.addWidget(info)
            close = QPushButton("Close"); close.setObjectName("primary")
            close.clicked.connect(dlg.accept)
            br = QHBoxLayout(); br.addStretch(); br.addWidget(close)
            lay.addLayout(br)
            dlg.exec()
        def err(e): QMessageBox.critical(self, "Checksum Failed", e)
        run_async(do, on_done=done, on_error=err)


# ─────────────────────────────────────────────
#  SHARE LINK DIALOG
# ─────────────────────────────────────────────
class ShareLinkDialog(QDialog):
    def __init__(self, parent, link_id: str, filename: str, hours: int):
        super().__init__(parent)
        self.setWindowTitle("Share Link Created")
        self.setFixedSize(500, 260)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)

        hdr = QLabel("🔗  Share Link Created")
        hdr.setStyleSheet("font-size:15px; font-weight:700; color:#e2e8f0;")
        lay.addWidget(hdr)

        info = QLabel(f"File: {filename}   |   Expires in {hours} hour{'s' if hours!=1 else ''}")
        info.setStyleSheet("color:#7878a0; font-size:12px;")
        lay.addWidget(info)

        self._link_id = link_id
        id_frame = QFrame()
        id_frame.setObjectName("card")
        id_lay = QHBoxLayout(id_frame)
        id_lay.setContentsMargins(14, 10, 14, 10)
        id_lbl = QLabel(link_id)
        id_lbl.setStyleSheet("font-family:Consolas; color:#7c6af7; font-size:15px; font-weight:600;")
        id_lay.addWidget(id_lbl)
        id_lay.addStretch()
        self._copy_btn = QPushButton("📋 Copy ID")
        self._copy_btn.setFixedWidth(100)
        self._copy_btn.clicked.connect(self._copy)
        id_lay.addWidget(self._copy_btn)
        lay.addWidget(id_frame)

        note = QLabel(
            "Recipients use this Link ID in the client's 'Open Shared' dialog\n"
            "to download the file without needing an account.\n"
            "One-time link: expires after first use or time limit."
        )
        note.setStyleSheet("color:#7878a0; font-size:11px;")
        note.setWordWrap(True)
        lay.addWidget(note)

        br = QHBoxLayout(); br.addStretch()
        close = QPushButton("Close"); close.setObjectName("primary")
        close.clicked.connect(self.accept); br.addWidget(close)
        lay.addLayout(br)

    def _copy(self):
        QApplication.clipboard().setText(self._link_id)
        self._copy_btn.setText("✓ Copied!")


# ─────────────────────────────────────────────
#  VERSIONS DIALOG
# ─────────────────────────────────────────────
class VersionsDialog(QDialog):
    def __init__(self, parent, conn: ServerConnection,
                 filename: str, remote_path: str, versions: list):
        super().__init__(parent)
        self.setWindowTitle(f"Versions — {filename}")
        self.setFixedSize(480, 320)
        self._conn = conn
        self._filename = filename
        self._remote = remote_path
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        hdr = QLabel(f"🕒  File Versions — {filename}")
        hdr.setStyleSheet("font-size:14px; font-weight:700;")
        lay.addWidget(hdr)

        if not versions:
            empty = QLabel("No previous versions saved.\nVersions are created automatically on overwrite or delete.")
            empty.setStyleSheet("color:#7878a0; font-size:12px; padding:20px;")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setWordWrap(True)
            lay.addWidget(empty)
        else:
            note = QLabel(f"{len(versions)} version(s) saved  •  Last {len(versions)} kept automatically")
            note.setStyleSheet("color:#7878a0; font-size:11px;")
            lay.addWidget(note)

            self._list = QListWidget()
            self._list.setStyleSheet("background:#141428; border:1px solid #2e2e4e;")
            for i, v in enumerate(versions):
                ver_n = i + 1
                item = QListWidgetItem(f"  v{ver_n}  —  {v}")
                item.setData(Qt.ItemDataRole.UserRole, ver_n)
                self._list.addItem(item)
            self._list.setCurrentRow(len(versions) - 1)
            lay.addWidget(self._list)

            restore_btn = QPushButton("↩  Restore selected version")
            restore_btn.setObjectName("primary")
            restore_btn.clicked.connect(self._restore)
            lay.addWidget(restore_btn)

        br = QHBoxLayout(); br.addStretch()
        close = QPushButton("Close"); close.clicked.connect(self.accept)
        br.addWidget(close); lay.addLayout(br)

    def _restore(self):
        item = self._list.currentItem()
        if not item: return
        ver_n = item.data(Qt.ItemDataRole.UserRole)
        ans = QMessageBox.question(self, "Restore Version",
            f"Restore v{ver_n} of '{self._filename}'?\nThe current file will be saved as a new version first.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ans != QMessageBox.StandardButton.Yes: return
        def do(): return self._conn.restore_version(self._filename, ver_n)
        def done(r):
            QMessageBox.information(self, "Restored", f"Version v{ver_n} restored successfully.")
            self.accept()
        def err(e): QMessageBox.critical(self, "Restore Failed", e)
        run_async(do, on_done=done, on_error=err)


# ─────────────────────────────────────────────
#  HISTORY TAB
# ─────────────────────────────────────────────
class HistoryTab(QWidget):
    def __init__(self, history: list):
        super().__init__()
        self._history = history
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)

        hdr = QHBoxLayout()
        title = QLabel("Transfer History")
        title.setStyleSheet("font-size:16px; font-weight:700;")
        hdr.addWidget(title)
        hdr.addStretch()
        clear = QPushButton("🗑  Clear")
        clear.setObjectName("danger")
        clear.clicked.connect(self._clear)
        hdr.addWidget(clear)
        root.addLayout(hdr)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["", "File name", "Size", "Status", "Time"])
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.setColumnWidth(0, 36)
        self._table.setColumnWidth(2, 90)
        self._table.setColumnWidth(3, 80)
        self._table.setColumnWidth(4, 155)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setAlternatingRowColors(True)
        self._table.setShowGrid(False)
        root.addWidget(self._table)

    def refresh(self):
        self._table.setRowCount(0)
        for e in self._history:
            r = self._table.rowCount()
            self._table.insertRow(r)
            self._table.setRowHeight(r, 34)

            arrow = "⬆" if e["direction"] == "upload" else "⬇"
            col   = C["green"] if e["direction"] == "upload" else C["cyan"]
            a = QTableWidgetItem(arrow)
            a.setForeground(QColor(col))
            a.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setItem(r, 0, a)

            self._table.setItem(r, 1, QTableWidgetItem(e["name"]))

            sz = QTableWidgetItem(fmt_size(e["size"]))
            sz.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            sz.setForeground(QColor(C["muted"]))
            self._table.setItem(r, 2, sz)

            ok = e["status"] == "ok"
            st = QTableWidgetItem("✓ OK" if ok else "✗ Error")
            st.setForeground(QColor(C["green"] if ok else C["red"]))
            st.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setItem(r, 3, st)

            self._table.setItem(r, 4, QTableWidgetItem(fmt_time(e["time"])))

    def _clear(self):
        self._history.clear()
        self._table.setRowCount(0)



# ─────────────────────────────────────────────
#  ADMIN PANEL TAB
# ─────────────────────────────────────────────
class AdminTab(QWidget):
    """
    Admin-only panel: manage users, view all sessions, server log tail.
    Visible only when logged in as 'admin'.
    """
    def __init__(self, conn: ServerConnection):
        super().__init__()
        self._conn = conn
        self._build()
        self.refresh()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        title = QLabel("Admin Panel")
        title.setStyleSheet("font-size:18px; font-weight:700; color:#e2e8f0;")
        root.addWidget(title)
        sub = QLabel("Manage users and monitor the server")
        sub.setStyleSheet("color:#7878a0; font-size:12px; margin-top:-12px;")
        root.addWidget(sub)

        # ── User management ────────────────────────────────────────────
        users_card = QFrame()
        users_card.setObjectName("card")
        u_lay = QVBoxLayout(users_card)
        u_lay.setContentsMargins(16, 14, 16, 14)
        u_lay.setSpacing(10)

        u_hdr = QHBoxLayout()
        u_title = QLabel("Users")
        u_title.setStyleSheet(
            "color:#7878a0; font-size:11px; font-weight:600; letter-spacing:1px;")
        u_hdr.addWidget(u_title)
        u_hdr.addStretch()

        add_btn = QPushButton("➕  Add User")
        add_btn.setObjectName("success")
        add_btn.setFixedHeight(28)
        add_btn.clicked.connect(self._add_user)
        u_hdr.addWidget(add_btn)

        del_btn = QPushButton("🗑  Remove")
        del_btn.setObjectName("danger")
        del_btn.setFixedHeight(28)
        del_btn.clicked.connect(self._remove_user)
        u_hdr.addWidget(del_btn)

        ref_btn = QPushButton("⟳")
        ref_btn.setFixedWidth(32)
        ref_btn.setFixedHeight(28)
        ref_btn.setToolTip("Refresh")
        ref_btn.clicked.connect(self.refresh)
        u_hdr.addWidget(ref_btn)
        u_lay.addLayout(u_hdr)

        self._user_table = QTableWidget(0, 3)
        self._user_table.setHorizontalHeaderLabels(["Username", "Created", "Dir Size"])
        self._user_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch)
        self._user_table.setColumnWidth(1, 160)
        self._user_table.setColumnWidth(2, 100)
        self._user_table.verticalHeader().setVisible(False)
        self._user_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._user_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self._user_table.setShowGrid(False)
        self._user_table.setAlternatingRowColors(True)
        self._user_table.setFixedHeight(180)
        u_lay.addWidget(self._user_table)
        root.addWidget(users_card)

        # ── Server info ────────────────────────────────────────────────
        info_card = QFrame()
        info_card.setObjectName("card")
        i_lay = QVBoxLayout(info_card)
        i_lay.setContentsMargins(16, 14, 16, 14)
        i_lay.setSpacing(8)
        i_title = QLabel("Server Info")
        i_title.setStyleSheet(
            "color:#7878a0; font-size:11px; font-weight:600; letter-spacing:1px;")
        i_lay.addWidget(i_title)
        self._info_lbl = QLabel("Loading…")
        self._info_lbl.setStyleSheet(
            "color:#e2e8f0; font-family:Consolas; font-size:12px; padding:4px;")
        self._info_lbl.setWordWrap(True)
        i_lay.addWidget(self._info_lbl)
        root.addWidget(info_card)
        root.addStretch()

    def refresh(self):
        # Load users from users.json directly (admin has server access)
        import json as _json
        from pathlib import Path as _Path
        users_file = _Path(__file__).parent / "users.json"
        shared_dir = _Path(__file__).parent / "shared_files"

        def fetch():
            users_data = {}
            if users_file.exists():
                try:
                    users_data = _json.loads(users_file.read_text(encoding="utf-8"))
                except Exception:
                    pass
            # Get dir sizes
            sizes = {}
            for uname in users_data:
                udir = shared_dir / uname
                if udir.exists():
                    sizes[uname] = sum(
                        f.stat().st_size for f in udir.rglob("*") if f.is_file())
                else:
                    sizes[uname] = 0
            status = self._conn.server_status()
            return users_data, sizes, status

        def done(result):
            users_data, sizes, status = result
            self._user_table.setRowCount(0)
            for uname, info in users_data.items():
                r = self._user_table.rowCount()
                self._user_table.insertRow(r)
                self._user_table.setRowHeight(r, 32)

                nm = QTableWidgetItem(uname)
                nm.setForeground(QColor(C["accent"]) if uname == "admin"
                                 else QColor(C["text"]))
                self._user_table.setItem(r, 0, nm)

                created = info.get("created", "—")[:19]
                self._user_table.setItem(r, 1, QTableWidgetItem(created))

                sz = QTableWidgetItem(fmt_size(sizes.get(uname, 0)))
                sz.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                sz.setForeground(QColor(C["muted"]))
                self._user_table.setItem(r, 2, sz)

            lines = [
                f"Server:           {status.get('server','—')}",
                f"Active sessions:  {status.get('active_sessions','—')}",
                f"Total users:      {len(users_data)}",
            ]
            self._info_lbl.setText("\n".join(lines))

        run_async(fetch, on_done=done, on_error=lambda e: None)

    def _add_user(self):
        uname, ok = QInputDialog.getText(self, "Add User", "New username:")
        if not ok or not uname.strip(): return
        pw, ok2 = QInputDialog.getText(self, "Add User", f"Password for '{uname}':",
                                        QLineEdit.EchoMode.Password)
        if not ok2 or not pw: return
        import json as _json, hashlib as _hash
        from pathlib import Path as _Path
        from datetime import datetime as _dt
        users_file = _Path(__file__).parent / "users.json"
        shared_dir = _Path(__file__).parent / "shared_files"
        try:
            data = _json.loads(users_file.read_text(encoding="utf-8")) if users_file.exists() else {}
            if uname.strip() in data:
                QMessageBox.warning(self, "Add User", f"User '{uname}' already exists.")
                return
            data[uname.strip()] = {
                "pw_hash": _hash.sha256(pw.encode()).hexdigest(),
                "created": str(_dt.now())[:19]
            }
            users_file.write_text(_json.dumps(data, indent=2), encoding="utf-8")
            (shared_dir / uname.strip()).mkdir(parents=True, exist_ok=True)
            QMessageBox.information(self, "Add User", f"User '{uname}' created.")
            self.refresh()
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

    def _remove_user(self):
        rows = self._user_table.selectedItems()
        if not rows:
            QMessageBox.information(self, "Remove User", "Select a user first.")
            return
        uname = self._user_table.item(rows[0].row(), 0).text()
        if uname == "admin":
            QMessageBox.warning(self, "Remove User", "Cannot remove admin user.")
            return
        ans = QMessageBox.question(self, "Confirm",
            f"Remove user '{uname}'?\nTheir files will NOT be deleted.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ans != QMessageBox.StandardButton.Yes: return
        import json as _json
        from pathlib import Path as _Path
        users_file = _Path(__file__).parent / "users.json"
        try:
            data = _json.loads(users_file.read_text(encoding="utf-8"))
            data.pop(uname, None)
            users_file.write_text(_json.dumps(data, indent=2), encoding="utf-8")
            QMessageBox.information(self, "Removed", f"User '{uname}' removed.")
            self.refresh()
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))



# ─────────────────────────────────────────────
#  SEARCH TAB  (server-side filename search)
# ─────────────────────────────────────────────
class SearchTab(QWidget):
    def __init__(self, conn: ServerConnection, files_tab):
        super().__init__()
        self._conn = conn
        self._files_tab = files_tab
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Search Files")
        title.setStyleSheet("font-size:18px; font-weight:700;")
        root.addWidget(title)
        sub = QLabel("Search filenames across your entire server directory")
        sub.setStyleSheet("color:#7878a0; font-size:12px; margin-top:-10px;")
        root.addWidget(sub)

        # Search bar
        row = QHBoxLayout(); row.setSpacing(8)
        self._query = QLineEdit()
        self._query.setPlaceholderText("Enter filename or partial name…")
        self._query.setFixedHeight(36)
        self._query.returnPressed.connect(self._do_search)
        search_btn = QPushButton("🔍  Search")
        search_btn.setObjectName("primary")
        search_btn.setFixedHeight(36)
        search_btn.setFixedWidth(110)
        search_btn.clicked.connect(self._do_search)
        row.addWidget(self._query); row.addWidget(search_btn)
        root.addLayout(row)

        self._status = QLabel("")
        self._status.setStyleSheet("color:#7878a0; font-size:12px;")
        root.addWidget(self._status)

        # Results table
        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["", "Name", "Path", "Size"])
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._table.setColumnWidth(0, 36)
        self._table.setColumnWidth(1, 200)
        self._table.setColumnWidth(3, 90)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setAlternatingRowColors(True)
        self._table.setShowGrid(False)
        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._ctx_menu)
        self._table.cellDoubleClicked.connect(self._nav_to)
        root.addWidget(self._table)

        hint = QLabel("Double-click a result to navigate to it in the Files tab")
        hint.setStyleSheet("color:#3e3e5e; font-size:11px;")
        root.addWidget(hint)

    def _do_search(self):
        q = self._query.text().strip()
        if not q: return
        self._status.setText("Searching…")
        self._table.setRowCount(0)
        def fetch(): return self._conn.search_files(q)
        def done(results):
            self._table.setRowCount(0)
            for f in results:
                r = self._table.rowCount()
                self._table.insertRow(r)
                self._table.setRowHeight(r, 34)
                ic = QTableWidgetItem(get_icon(f["name"], f["type"]))
                ic.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                ic.setData(Qt.ItemDataRole.UserRole, f)
                self._table.setItem(r, 0, ic)
                nm = QTableWidgetItem(f["name"])
                if f["type"] == "dir": nm.setForeground(QColor(C["yellow"]))
                self._table.setItem(r, 1, nm)
                self._table.setItem(r, 2, QTableWidgetItem(f.get("path", "")))
                sz = QTableWidgetItem(fmt_size(f["size"]) if f["type"]=="file" else "—")
                sz.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                sz.setForeground(QColor(C["muted"]))
                self._table.setItem(r, 3, sz)
            self._status.setText(f"{len(results)} result(s) for '{q}'")
        def err(e): self._status.setText(f"Error: {e}")
        run_async(fetch, on_done=done, on_error=err)

    def _nav_to(self, row, col):
        f = self._table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if not f: return
        # Navigate files tab to the parent directory
        path = f.get("path", f["name"])
        parts = path.split("/")
        if len(parts) > 1:
            parent = "/".join(parts[:-1])
        else:
            parent = "."
        self._files_tab._navigate_to(parent)
        # Switch to files tab
        nb = self.parent()
        if nb:
            for i in range(nb.count()):
                if nb.tabText(i).strip() in ("Files", "  Files  "):
                    nb.setCurrentIndex(i)
                    break

    def _ctx_menu(self, pos):
        row = self._table.currentRow()
        if row < 0: return
        f = self._table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if not f: return
        menu = QMenu(self)
        menu.addAction("📂  Navigate to folder", lambda: self._nav_to(row, 0))
        menu.addSeparator()
        if f["type"] == "file":
            menu.addAction("⬇  Download", lambda: self._download_result(f))
        menu.exec(self._table.viewport().mapToGlobal(pos))

    def _download_result(self, f):
        save, _ = QFileDialog.getSaveFileName(self, "Save as", f["name"])
        if not save: return
        remote = f.get("path", f["name"])
        dlg = ProgressDialog(self, "Downloading", f["name"])
        dlg.show()
        def do():
            def prog(r, t): QTimer.singleShot(0, lambda: dlg.update_progress(r, t))
            return self._conn.download(remote, save, prog)
        def done(r): dlg.close()
        def err(e): dlg.close(); QMessageBox.critical(self, "Download Failed", e)
        run_async(do, on_done=done, on_error=err)


# ─────────────────────────────────────────────
#  LIVE EVENTS TAB  (real-time server push)
# ─────────────────────────────────────────────
class LiveEventsTab(QWidget):
    new_event = pyqtSignal(dict)

    def __init__(self, conn: ServerConnection):
        super().__init__()
        self._conn = conn
        self._events = []
        self._listener_thread = None
        self._running = False
        self.new_event.connect(self._add_event_row)
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        hdr = QHBoxLayout()
        title = QLabel("Live Events")
        title.setStyleSheet("font-size:18px; font-weight:700;")
        hdr.addWidget(title)
        hdr.addStretch()

        self._status_badge = QLabel("● Disconnected")
        self._status_badge.setObjectName("event_badge_warn")
        hdr.addWidget(self._status_badge)

        self._sub_btn = QPushButton("Subscribe")
        self._sub_btn.setObjectName("success")
        self._sub_btn.setFixedHeight(28)
        self._sub_btn.clicked.connect(self._toggle_subscribe)
        hdr.addWidget(self._sub_btn)

        clear_btn = QPushButton("Clear")
        clear_btn.setFixedHeight(28)
        clear_btn.clicked.connect(self._clear)
        hdr.addWidget(clear_btn)
        root.addLayout(hdr)

        sub = QLabel("Real-time notifications when files are uploaded, deleted, or users connect")
        sub.setStyleSheet("color:#7878a0; font-size:12px; margin-top:-10px;")
        root.addWidget(sub)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["Time", "Event", "File / Info", "User"])
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._table.setColumnWidth(0, 140)
        self._table.setColumnWidth(1, 130)
        self._table.setColumnWidth(3, 100)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setAlternatingRowColors(True)
        self._table.setShowGrid(False)
        root.addWidget(self._table)

    def _toggle_subscribe(self):
        if self._running:
            self._running = False
            self._sub_btn.setText("Subscribe")
            self._status_badge.setText("● Disconnected")
            self._status_badge.setObjectName("event_badge_warn")
            self._status_badge.setStyle(self._status_badge.style())
        else:
            self._running = True
            self._sub_btn.setText("Unsubscribe")
            self._status_badge.setText("● Live")
            self._status_badge.setObjectName("event_badge")
            self._status_badge.setStyle(self._status_badge.style())
            self._start_listener()

    def _start_listener(self):
        # Subscribe on the connection (opens server-push channel)
        def listen():
            try:
                resp = self._conn._subscribe_and_listen(self._emit_event,
                                                         lambda: self._running)
            except Exception as e:
                QTimer.singleShot(0, lambda: self._status_badge.setText(f"● Error: {e}"))
        self._listener_thread = threading.Thread(target=listen, daemon=True)
        self._listener_thread.start()

    def _emit_event(self, event: dict):
        self.new_event.emit(event)

    def _add_event_row(self, event: dict):
        self._events.insert(0, event)
        r = 0
        self._table.insertRow(r)
        self._table.setRowHeight(r, 34)

        ts = time.strftime("%H:%M:%S", time.localtime(event.get("ts", time.time())))
        self._table.setItem(r, 0, QTableWidgetItem(ts))

        ev_type = event.get("event", "unknown")
        ev_item = QTableWidgetItem(ev_type)
        color = C["green"] if "upload" in ev_type else                 C["red"]   if "delete" in ev_type else                 C["cyan"]  if "online" in ev_type else C["muted"]
        ev_item.setForeground(QColor(color))
        self._table.setItem(r, 1, ev_item)

        data = event.get("data", {})
        info = data.get("filename", data.get("username", ""))
        self._table.setItem(r, 2, QTableWidgetItem(info))
        self._table.setItem(r, 3, QTableWidgetItem(data.get("username", data.get("uploader", ""))))

    def _clear(self):
        self._events.clear()
        self._table.setRowCount(0)

    def stop(self):
        self._running = False


# ─────────────────────────────────────────────
#  LOG VIEWER TAB  (admin only)
# ─────────────────────────────────────────────
class LogViewerTab(QWidget):
    def __init__(self, conn: ServerConnection):
        super().__init__()
        self._conn = conn
        self._build()
        self.refresh()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        hdr = QHBoxLayout()
        title = QLabel("Server Log")
        title.setStyleSheet("font-size:18px; font-weight:700;")
        hdr.addWidget(title)
        hdr.addStretch()

        self._lines_spin = QLineEdit("100")
        self._lines_spin.setFixedWidth(60)
        self._lines_spin.setPlaceholderText("Lines")
        hdr.addWidget(QLabel("Lines:"))
        hdr.addWidget(self._lines_spin)

        ref_btn = QPushButton("⟳ Refresh")
        ref_btn.setFixedHeight(28)
        ref_btn.clicked.connect(self.refresh)
        hdr.addWidget(ref_btn)

        auto_btn = QPushButton("⏱ Auto (5s)")
        auto_btn.setFixedHeight(28)
        auto_btn.setCheckable(True)
        auto_btn.toggled.connect(self._toggle_auto)
        hdr.addWidget(auto_btn)

        self._filter = QLineEdit()
        self._filter.setPlaceholderText("Filter log…")
        self._filter.setFixedWidth(160)
        self._filter.textChanged.connect(self._apply_filter)
        hdr.addWidget(self._filter)
        root.addLayout(hdr)

        self._log_view = QTextEdit()
        self._log_view.setObjectName("logview")
        self._log_view.setReadOnly(True)
        self._log_view.setFont(QFont("Consolas", 10))
        root.addWidget(self._log_view)

        self._raw_lines = []
        self._timer = QTimer()
        self._timer.timeout.connect(self.refresh)

    def _toggle_auto(self, checked: bool):
        if checked:
            self._timer.start(5000)
        else:
            self._timer.stop()

    def refresh(self):
        try:
            n = int(self._lines_spin.text())
        except ValueError:
            n = 100
        def fetch(): return self._conn.get_log(n)
        def done(lines):
            self._raw_lines = lines
            self._apply_filter(self._filter.text())
        run_async(fetch, on_done=done, on_error=lambda e: None)

    def _apply_filter(self, query: str):
        q = query.lower()
        filtered = [l for l in self._raw_lines if not q or q in l.lower()]
        # Colorize lines
        html = []
        for line in filtered:
            esc = line.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")
            if "ERROR" in line:
                esc = f'<span style="color:#f87171;">{esc}</span>'
            elif "WARNING" in line or "FAIL" in line or "RATE" in line:
                esc = f'<span style="color:#fbbf24;">{esc}</span>'
            elif "AUTH OK" in line or "UPLOAD" in line or "DOWNLOAD" in line:
                esc = f'<span style="color:#4ade80;">{esc}</span>'
            elif "DELETE" in line or "CLOSE" in line:
                esc = f'<span style="color:#f87171;">{esc}</span>'
            elif "CONNECT" in line:
                esc = f'<span style="color:#38bdf8;">{esc}</span>'
            else:
                esc = f'<span style="color:#7878a0;">{esc}</span>'
            html.append(esc)
        self._log_view.setHtml("<br>".join(html) if html else "<span style='color:#3e3e5e;'>No log entries</span>")
        # Scroll to bottom
        sb = self._log_view.verticalScrollBar()
        sb.setValue(sb.maximum())


# ─────────────────────────────────────────────
#  MAIN WINDOW
# ─────────────────────────────────────────────
class MainWindow(QMainWindow):
    def __init__(self, conn: ServerConnection):
        super().__init__()
        self._conn    = conn
        self._history: list[dict] = []
        self.setWindowTitle(f"File Server — {conn.username}@{conn.host}:{conn.port}")
        self.resize(1100, 700)
        self.setMinimumSize(800, 520)
        self._build()

    def _build(self):
        central = QWidget()
        central.setObjectName("root")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Top bar
        topbar = QFrame()
        topbar.setObjectName("topbar")
        topbar.setFixedHeight(48)
        tb_lay = QHBoxLayout(topbar)
        tb_lay.setContentsMargins(16, 0, 16, 0)

        logo = QLabel("📡  File Server")
        logo.setStyleSheet("font-size:15px; font-weight:700; color:#7c6af7;")
        tb_lay.addWidget(logo)

        info = QLabel(f"{self._conn.host}:{self._conn.port}  ·  {self._conn.username}")
        info.setStyleSheet("color:#7878a0; font-size:12px; margin-left:12px;")
        tb_lay.addWidget(info)
        tb_lay.addStretch()

        changepw_btn = QPushButton("🔑  Change Password")
        changepw_btn.clicked.connect(self._change_pw)
        logout_btn   = QPushButton("⏻  Logout")
        logout_btn.setObjectName("danger")
        logout_btn.clicked.connect(self._logout)

        shared_btn = QPushButton("🔗  Open Shared")
        shared_btn.clicked.connect(self._open_shared)

        for b in (shared_btn, changepw_btn, logout_btn):
            b.setFixedHeight(30)
            tb_lay.addWidget(b)
        root.addWidget(topbar)

        # Tabs
        self._tabs = QTabWidget()
        self._tabs.setDocumentMode(True)
        root.addWidget(self._tabs)

        self._dash_tab   = DashboardTab(self._conn, self._history)
        self._files_tab  = FilesTab(self._conn, self._history, self._dash_tab)
        self._hist_tab   = HistoryTab(self._history)
        self._search_tab = SearchTab(self._conn, self._files_tab)
        self._live_tab   = LiveEventsTab(self._conn)

        self._tabs.addTab(self._dash_tab,   "  Dashboard  ")
        self._tabs.addTab(self._files_tab,  "  Files  ")
        self._tabs.addTab(self._search_tab, "  🔍 Search  ")
        self._tabs.addTab(self._hist_tab,   "  History  ")
        self._tabs.addTab(self._live_tab,   "  ⚡ Live  ")

        # Admin-only tabs
        if self._conn.username == "admin":
            self._admin_tab = AdminTab(self._conn)
            self._log_tab   = LogViewerTab(self._conn)
            self._tabs.addTab(self._admin_tab, "  ⚙ Admin  ")
            self._tabs.addTab(self._log_tab,   "  📋 Log  ")

        self._tabs.currentChanged.connect(self._on_tab_change)

        # Status bar
        self.statusBar().showMessage(
            f"Connected to {self._conn.host}:{self._conn.port} as {self._conn.username}")

    def _on_tab_change(self, idx: int):
        tab = self._tabs.widget(idx)
        name = self._tabs.tabText(idx).strip()
        if name == "Dashboard":  self._dash_tab.refresh()
        if name == "History":    self._hist_tab.refresh()
        if name == "⚙ Admin" and hasattr(self, "_admin_tab"):  self._admin_tab.refresh()
        if name == "📋 Log"   and hasattr(self, "_log_tab"):    self._log_tab.refresh()

    def _change_pw(self):
        ChangePasswordDialog(self, self._conn).exec()

    def _open_shared(self):
        """Download a file using a one-time share link (no auth needed)."""
        link_id, ok = QInputDialog.getText(
            self, "Open Shared File", "Enter Share Link ID:")
        if not ok or not link_id.strip(): return
        save, _ = QFileDialog.getSaveFileName(self, "Save shared file as")
        if not save: return
        lid = link_id.strip()
        dlg = ProgressDialog(self, "Downloading shared file", lid)
        dlg.show()
        def do():
            # Use a temporary connection just for GETSHARED (no auth)
            import socket as _s
            sock = _s.socket(_s.AF_INET, _s.SOCK_STREAM)
            sock.settimeout(30)
            sock.connect((self._conn.host, self._conn.port))
            rf = sock.makefile("rb")
            def rl():
                l = rf.readline(8192)
                return l.decode("utf-8").strip() if l else ""
            rl()  # banner
            # AUTH with our own creds to get through banner
            import hashlib as _h
            # Actually GETSHARED needs no auth per server — but we still need to pass the banner
            # Send GETSHARED directly after banner
            sock.sendall(("GETSHARED " + lid + "\n").encode("utf-8"))
            resp = rl()
            parts = resp.split()
            if parts[0] != "200":
                rf.close(); sock.close()
                raise RuntimeError(f"Link not found or expired: {resp}")
            fsize = int(parts[2])
            # Get filename from response
            fname = save
            for p in parts:
                if p.startswith("NAME="): fname = p.split("=",1)[1]
            received = 0
            with open(save, "wb") as f:
                while received < fsize:
                    chunk = rf.read(min(65536, fsize - received))
                    if not chunk: break
                    f.write(chunk)
                    received += len(chunk)
                    QTimer.singleShot(0, lambda r=received, t=fsize:
                                      dlg.update_progress(r, t))
            rf.close(); sock.close()
            return received
        def done(r):
            dlg.close()
            QMessageBox.information(self, "Download Complete",
                f"Downloaded {fmt_size(r)} successfully.")
        def err(e):
            dlg.close()
            QMessageBox.critical(self, "Shared Download Failed", str(e))
        run_async(do, on_done=done, on_error=err)

    def _logout(self):
        self._conn.disconnect()
        self.close()
        # Re-show login
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        login = LoginWindow()
        login.show()
        app._login = login

    def closeEvent(self, e):
        try:
            if hasattr(self, "_live_tab"): self._live_tab.stop()
            self._conn.disconnect()
        except Exception: pass
        e.accept()


# ─────────────────────────────────────────────
#  LOGIN WINDOW
# ─────────────────────────────────────────────
class LoginWindow(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("File Server — Connect")
        self.setFixedSize(420, 480)
        self._conn: ServerConnection | None = None
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 36, 40, 36)
        lay.setSpacing(0)

        # Logo
        logo_lay = QVBoxLayout()
        logo_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo = QLabel("📡")
        logo.setStyleSheet("font-size:40px;")
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_lay.addWidget(logo)
        title = QLabel("File Server")
        title.setStyleSheet("font-size:22px; font-weight:700; color:#e2e8f0;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_lay.addWidget(title)
        sub = QLabel("Secure multi-user file sharing")
        sub.setStyleSheet("color:#7878a0; font-size:12px;")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_lay.addWidget(sub)
        lay.addLayout(logo_lay)
        lay.addSpacing(28)

        # Card frame
        card = QFrame()
        card.setObjectName("card")
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(20, 20, 20, 20)
        card_lay.setSpacing(10)

        # Fields
        self._host = QLineEdit("127.0.0.1")
        self._port = QLineEdit("5000")
        self._user = QLineEdit()
        self._user.setPlaceholderText("Username")
        self._pw   = QLineEdit()
        self._pw.setPlaceholderText("Password")
        self._pw.setEchoMode(QLineEdit.EchoMode.Password)

        # Server row
        srv_row = QHBoxLayout()
        srv_row.setSpacing(8)
        self._host.setPlaceholderText("Server IP")
        self._port.setFixedWidth(80)
        srv_row.addWidget(self._host)
        srv_row.addWidget(self._port)
        card_lay.addLayout(srv_row)
        card_lay.addWidget(self._user)
        card_lay.addWidget(self._pw)

        self._err_lbl = QLabel("")
        self._err_lbl.setStyleSheet(
            "color:#f87171; font-size:12px; background:#f8717115;"
            "border:1px solid #f8717130; border-radius:6px; padding:6px 10px;")
        self._err_lbl.setWordWrap(True)
        self._err_lbl.hide()
        card_lay.addWidget(self._err_lbl)

        self._connect_btn = QPushButton("Connect")
        self._connect_btn.setObjectName("primary")
        self._connect_btn.setFixedHeight(40)
        self._connect_btn.clicked.connect(self._do_connect)
        card_lay.addWidget(self._connect_btn)
        lay.addWidget(card)

        hint = QLabel("Default: admin / admin123")
        hint.setStyleSheet("color:#3e3e5e; font-size:11px;")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addSpacing(10)
        lay.addWidget(hint)
        lay.addStretch()
        self._pw.returnPressed.connect(self._do_connect)

    def _do_connect(self):
        host = self._host.text().strip()
        port_s = self._port.text().strip()
        user = self._user.text().strip()
        pw   = self._pw.text()
        if not all([host, port_s, user, pw]):
            self._show_err("All fields are required."); return
        try: port = int(port_s)
        except ValueError: self._show_err("Port must be a number."); return

        self._connect_btn.setEnabled(False)
        self._connect_btn.setText("Connecting…")
        self._err_lbl.hide()

        def do():
            return ServerConnection(host, port, user, pw)

        def done(conn):
            self._connect_btn.setEnabled(True)
            self._connect_btn.setText("Connect")
            self._conn = conn
            self.accept()

        def err(e):
            self._connect_btn.setEnabled(True)
            self._connect_btn.setText("Connect")
            self._show_err(str(e))

        run_async(do, on_done=done, on_error=err)

    def _show_err(self, msg: str):
        self._err_lbl.setText(msg)
        self._err_lbl.show()

    def get_connection(self) -> ServerConnection | None:
        return self._conn


# ─────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────
def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)

    # Dark palette base
    pal = app.palette()
    pal.setColor(QPalette.ColorRole.Window,          QColor(C["bg"]))
    pal.setColor(QPalette.ColorRole.WindowText,      QColor(C["text"]))
    pal.setColor(QPalette.ColorRole.Base,            QColor(C["surface"]))
    pal.setColor(QPalette.ColorRole.AlternateBase,   QColor("#161626"))
    pal.setColor(QPalette.ColorRole.Text,            QColor(C["text"]))
    pal.setColor(QPalette.ColorRole.Button,          QColor(C["surface"]))
    pal.setColor(QPalette.ColorRole.ButtonText,      QColor(C["text"]))
    pal.setColor(QPalette.ColorRole.Highlight,       QColor(C["accent"]))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("white"))
    pal.setColor(QPalette.ColorRole.ToolTipBase,     QColor(C["surface"]))
    pal.setColor(QPalette.ColorRole.ToolTipText,     QColor(C["text"]))
    app.setPalette(pal)

    login = LoginWindow()
    result = login.exec()
    if result != QDialog.DialogCode.Accepted:
        sys.exit(0)

    conn = login.get_connection()
    if not conn:
        sys.exit(0)

    win = MainWindow(conn)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
