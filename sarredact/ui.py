"""SARRedact desktop UI (PySide6): open a PDF, find personal data, review, export."""
from __future__ import annotations

import os
import sys
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QBrush, QColor, QDesktopServices, QFont, QImage, QKeySequence,
                           QPainter, QPen, QShortcut)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView,
                               QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox,
                               QPlainTextEdit, QProgressDialog, QPushButton, QScrollArea, QSizePolicy,
                               QStyle, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from sarredact import APP_NAME, PUBLISHER, __version__, detect, theme
from sarredact.export import export, log_paths
from sarredact.pdfdoc import Cancelled, PageText, PdfFile
from sarredact.project import Project

SUPPORT_URL = "https://github.com/AVC-Technology-Ltd/SARRedact#support-sarredact"
PDF_FILTER = "PDF documents (*.pdf);;All files (*)"
RED = QColor(230, 57, 70)
GREEN = QColor(46, 196, 113)
YELLOW = QColor(255, 209, 64)
GAP = 14  # pixels between pages


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


# --------------------------------------------------------------------------- workers
class Worker(QThread):
    progress = Signal(int, int)
    failed = Signal(str)
    succeeded = Signal(object)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self._fn, self._args, self._kwargs = fn, args, kwargs
        self.cancel_requested = False

    def run(self):
        try:
            result = self._fn(*self._args, progress=lambda a, b: self.progress.emit(a, b),
                              cancelled=lambda: self.cancel_requested, **self._kwargs)
        except Cancelled:
            self.failed.emit("")
        except Exception as e:  # surfaced to the user
            self.failed.emit(f"{type(e).__name__}: {e}")
        else:
            self.succeeded.emit(result)


def read_texts(pdf: PdfFile, progress=None, cancelled=None) -> list[PageText]:
    out = []
    for i in range(len(pdf)):
        if cancelled and cancelled():
            raise Cancelled()
        out.append(pdf.text(i))
        if progress:
            progress(i + 1, len(pdf))
    return out


def find_data(texts: list[PageText], use_spacy: bool, progress=None, cancelled=None):
    return detect.find([t.text for t in texts], progress=progress, cancelled=cancelled, use_spacy=use_spacy)


# --------------------------------------------------------------------------- document view
class DocView(QWidget):
    """All pages, one under another, with the personal data found drawn over them.

    Click a highlight to select it, double-click to keep or redact it everywhere, drag on the
    page to redact something that was missed.
    """

    selected = Signal(int)                 # item id, -1 for none
    toggled = Signal(int)                  # item id double-clicked
    areaDrawn = Signal(int, tuple)         # page, rect in page points

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.pdf: PdfFile | None = None
        self.project: Project | None = None
        self.zoom = 1.0
        self.preview = False
        self.selected_id = -1
        self._cache: OrderedDict = OrderedDict()
        self._tops: list[float] = []
        self._drag = None      # (page, start point in page points)
        self._temp = None      # (page, rect)

    # geometry ------------------------------------------------------------------------
    def set_document(self, pdf: PdfFile | None, project: Project | None):
        self.pdf, self.project = pdf, project
        self._cache.clear()
        self.selected_id = -1
        self.relayout()

    def set_zoom(self, zoom: float):
        if abs(zoom - self.zoom) > 1e-3:
            self.zoom = zoom
            self._cache.clear()
            self.relayout()

    def relayout(self):
        self._tops = []
        if not self.project:
            self.setFixedSize(10, 10)
            self.update()
            return
        y = GAP
        widest = 0.0
        for w, h in self.project.page_sizes:
            self._tops.append(y)
            y += h * self.zoom + GAP
            widest = max(widest, w)
        self.setFixedSize(int(widest * self.zoom + 2 * GAP), int(y))
        self.update()

    def page_rect(self, page: int) -> QRectF:
        w, h = self.project.page_sizes[page]
        x = (self.width() - w * self.zoom) / 2
        return QRectF(x, self._tops[page], w * self.zoom, h * self.zoom)

    def to_widget(self, page: int, r) -> QRectF:
        pr = self.page_rect(page)
        z = self.zoom
        return QRectF(pr.x() + r[0] * z, pr.y() + r[1] * z, (r[2] - r[0]) * z, (r[3] - r[1]) * z)

    def page_at(self, pos: QPointF) -> tuple[int, QPointF] | None:
        for i in range(len(self._tops)):
            pr = self.page_rect(i)
            if pr.contains(pos):
                return i, QPointF((pos.x() - pr.x()) / self.zoom, (pos.y() - pr.y()) / self.zoom)
        return None

    def item_y(self, item) -> int:
        r = item.rects[0]
        return int(self.page_rect(item.page).y() + r[1] * self.zoom)

    # painting --------------------------------------------------------------------------
    def _image(self, page: int) -> QImage:
        key = page
        img = self._cache.get(key)
        if img is None:
            dpr = self.devicePixelRatioF()
            pil = self.pdf.render(page, self.zoom * dpr)
            data = pil.tobytes()
            img = QImage(data, pil.width, pil.height, 3 * pil.width, QImage.Format.Format_RGB888).copy()
            img.setDevicePixelRatio(dpr)
            self._cache[key] = img
            while len(self._cache) > 10:
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(key)
        return img

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(112, 112, 112))
        if not self.project or not self.pdf:
            p.setPen(QColor(235, 235, 235))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                       "Press  1. Open PDF  to begin, or drag a PDF here")
            return
        visible = QRectF(e.rect())
        sel_entity = None
        if self.selected_id != -1:
            it = self.project.item(self.selected_id)
            sel_entity = it.entity if it else None
        by_page: dict[int, list] = {}
        for it in self.project.items:
            by_page.setdefault(it.page, []).append(it)
        for i in range(len(self._tops)):
            pr = self.page_rect(i)
            if not pr.intersects(visible):
                continue
            p.fillRect(pr.translated(3, 3), QColor(0, 0, 0, 90))
            p.drawImage(pr, self._image(i))
            p.setPen(QPen(QColor(0, 0, 0), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(pr)
            for it in by_page.get(i, []):
                for r in it.rects:
                    wr = self.to_widget(i, r)
                    if self.preview:
                        if it.redact:
                            p.fillRect(wr, QColor(0, 0, 0))
                        continue
                    colour = RED if it.redact else GREEN
                    fill = QColor(colour)
                    fill.setAlpha(80 if it.redact else 45)
                    p.fillRect(wr, fill)
                    if it.id == self.selected_id:
                        p.setPen(QPen(YELLOW.darker(130), 3))
                    elif it.entity == sel_entity:
                        p.setPen(QPen(YELLOW.darker(130), 2, Qt.PenStyle.DashLine))
                    else:
                        p.setPen(QPen(colour, 1))
                    p.drawRect(wr)
        if self._temp:
            page, r = self._temp
            p.setPen(QPen(QColor(0, 0, 0), 2, Qt.PenStyle.DashLine))
            p.setBrush(QColor(255, 209, 64, 60))
            p.drawRect(self.to_widget(page, r))

    # mouse -------------------------------------------------------------------------------
    def _hit(self, pos: QPointF):
        if not self.project:
            return None
        found = self.page_at(pos)
        if not found:
            return None
        page, pt = found
        best = None
        for it in self.project.items_on(page):
            for r in it.rects:
                if r[0] - 2 <= pt.x() <= r[2] + 2 and r[1] - 2 <= pt.y() <= r[3] + 2:
                    area = (r[2] - r[0]) * (r[3] - r[1])
                    if best is None or area < best[0]:
                        best = (area, it)
        return best[1] if best else None

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or not self.project:
            return
        it = self._hit(e.position())
        if it:
            self.selected_id = it.id
            self.selected.emit(it.id)
            self._drag = None
        else:
            if self.selected_id != -1:
                self.selected_id = -1
                self.selected.emit(-1)
            found = self.page_at(e.position())
            self._drag = (found[0], found[1]) if found else None
        self._temp = None
        self.update()

    def mouseDoubleClickEvent(self, e):
        it = self._hit(e.position())
        if it:
            self.toggled.emit(it.id)

    def mouseMoveEvent(self, e):
        it = None if self._drag else self._hit(e.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if it else
                       Qt.CursorShape.CrossCursor if self.page_at(e.position()) else Qt.CursorShape.ArrowCursor)
        if not self._drag:
            return
        page, start = self._drag
        pr = self.page_rect(page)
        w, h = self.project.page_sizes[page]
        x = min(w, max(0.0, (e.position().x() - pr.x()) / self.zoom))
        y = min(h, max(0.0, (e.position().y() - pr.y()) / self.zoom))
        self._temp = (page, (min(start.x(), x), min(start.y(), y), max(start.x(), x), max(start.y(), y)))
        self.update()

    def mouseReleaseEvent(self, e):
        temp = self._temp
        self._drag = self._temp = None
        if temp:
            page, r = temp
            if (r[2] - r[0]) * self.zoom >= 5 and (r[3] - r[1]) * self.zoom >= 5:
                self.areaDrawn.emit(page, r)
        self.update()


# --------------------------------------------------------------------------- data list
class DataList(QTreeWidget):
    """Everything found, grouped by type. Untick an entry to keep it visible everywhere."""

    entityToggled = Signal(str, bool)   # key, redact
    entityChosen = Signal(str)

    def __init__(self):
        super().__init__()
        self.setHeaderLabels(["Personal data", "Places"])
        self.setRootIsDecorated(True)
        self.setUniformRowHeights(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.setStyleSheet("QTreeWidget { background: white; border: 1px solid black; }"
                           "QTreeWidget::item:selected { background: black; color: white; }"
                           "QHeaderView::section { background: #c0c0c0; border: 0; "
                           "border-bottom: 1px solid black; padding: 2px 4px; font-weight: bold; }")
        self.itemChanged.connect(self._changed)
        self.itemClicked.connect(self._clicked)
        self._rows: dict[str, QTreeWidgetItem] = {}
        self._building = False

    def rebuild(self, project: Project | None):
        self._building = True
        expanded = {self.topLevelItem(i).text(0).split(" (")[0] for i in range(self.topLevelItemCount())
                    if self.topLevelItem(i).isExpanded()}
        first = self.topLevelItemCount() == 0
        self.clear()
        self._rows.clear()
        if project:
            groups: dict[str, list] = {}
            counts: dict[str, int] = {}
            for it in project.items:
                counts[it.entity] = counts.get(it.entity, 0) + 1
            for key, ent in project.entities.items():
                if counts.get(key):
                    groups.setdefault(ent.category, []).append(ent)
            for cat in detect.CATEGORIES:
                ents = groups.get(cat)
                if not ents:
                    continue
                top = QTreeWidgetItem([f"{cat} ({len(ents)})", ""])
                f = top.font(0)
                f.setBold(True)
                top.setFont(0, f)
                top.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.addTopLevelItem(top)
                for ent in sorted(ents, key=lambda e: (-counts[e.key], e.label.lower())):
                    row = QTreeWidgetItem([ent.label, str(counts[ent.key])])
                    row.setData(0, Qt.ItemDataRole.UserRole, ent.key)
                    row.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable |
                                 Qt.ItemFlag.ItemIsUserCheckable)
                    state = project.entity_state(ent.key)
                    row.setCheckState(0, Qt.CheckState.Checked if state == "redact" else
                                      Qt.CheckState.Unchecked if state == "keep" else
                                      Qt.CheckState.PartiallyChecked)
                    colour = QBrush(QColor(30, 120, 70) if state == "keep" else QColor(0, 0, 0))
                    row.setForeground(0, colour)
                    row.setForeground(1, colour)
                    row.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    row.setToolTip(0, "Ticked: redacted everywhere. Untick to keep it visible everywhere.")
                    top.addChild(row)
                    self._rows[ent.key] = row
                top.setExpanded(first or cat in expanded)
        self._building = False

    def select_entity(self, key: str | None):
        self.blockSignals(True)
        self.clearSelection()
        row = self._rows.get(key) if key else None
        if row:
            row.setSelected(True)
            self.scrollToItem(row)
        self.blockSignals(False)

    def _changed(self, row, col):
        if self._building or col != 0:
            return
        key = row.data(0, Qt.ItemDataRole.UserRole)
        if key:
            self.entityToggled.emit(key, row.checkState(0) == Qt.CheckState.Checked)

    def _clicked(self, row, col):
        key = row.data(0, Qt.ItemDataRole.UserRole)
        if key:
            self.entityChosen.emit(key)


# --------------------------------------------------------------------------- dialogs
class FindDialog(QDialog):
    def __init__(self, parent, has_auto: bool):
        super().__init__(parent)
        self.setWindowTitle("Find personal data")
        form = QFormLayout(self)
        intro = QLabel("Every page is checked for names, email addresses, phone numbers, addresses "
                       "and postcodes, dates of birth, NI and NHS numbers, bank and card details, "
                       "vehicle registrations, IP addresses and ID numbers.")
        intro.setWordWrap(True)
        form.addRow(intro)
        self.spacy = QCheckBox("Also use the spaCy language model to find names\n(only if it is installed)")
        self.spacy.setChecked(True)
        form.addRow("Names:", self.spacy)
        if has_auto:
            warn = QLabel("Running this again finds everything afresh. Anything you kept visible stays "
                          "kept, and redactions you added by hand are not changed.")
            warn.setWordWrap(True)
            warn.setStyleSheet("color: #a00000")
            form.addRow(warn)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.setMinimumWidth(480)


class ExportDialog(QDialog):
    def __init__(self, parent, project: Project, settings: QSettings):
        super().__init__(parent)
        self.setWindowTitle("Export redacted PDF")
        self.setMinimumWidth(600)
        form = QFormLayout(self)
        src = Path(project.pdf_path)
        self.path = QLineEdit(str(src.with_name(f"{src.stem}_redacted.pdf")))
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.path)
        row.addWidget(browse)
        form.addRow("Save as:", row)
        self.dpi = QComboBox()
        self.dpi.addItem("Standard (150 dpi, smaller file)", 150)
        self.dpi.addItem("Good (200 dpi)", 200)
        self.dpi.addItem("High (300 dpi, larger file)", 300)
        self.dpi.setCurrentIndex(max(0, self.dpi.findData(int(settings.value("dpi", 200)))))
        form.addRow("Quality:", self.dpi)
        self.operator = QLineEdit(settings.value("operator", ""))
        form.addRow("Your name:", self.operator)
        self.reference = QLineEdit()
        self.reference.setPlaceholderText("e.g. SAR-2026-014")
        form.addRow("SAR reference:", self.reference)
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Optional notes for the redaction log")
        self.notes.setFixedHeight(70)
        form.addRow("Notes:", self.notes)
        self.reviewed = QCheckBox("I have read every page and checked that all third-party\n"
                                  "personal data is redacted.")
        self.reviewed.setStyleSheet("font-weight: bold")
        form.addRow(self.reviewed)
        note = QLabel("Each page is saved as an image with the redactions burned in, so redacted text "
                      "cannot be copied or recovered (the copy is not searchable). The original PDF is "
                      "not modified. A redaction log (.txt and .json) is saved next to the copy.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #505050")
        form.addRow(note)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText("Export")
        ok.setEnabled(False)
        self.reviewed.toggled.connect(ok.setEnabled)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)

    def _browse(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save redacted PDF", self.path.text(), "PDF document (*.pdf)")
        if path:
            self.path.setText(path)


# --------------------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings(PUBLISHER, APP_NAME)
        self.project: Project | None = None
        self.pdf: PdfFile | None = None
        self.texts: list[PageText] = []
        self.worker: Worker | None = None

        self.setWindowTitle(APP_NAME)
        self.resize(1400, 860)
        self.setAcceptDrops(True)

        # document window ---------------------------------------------------------------
        self.view = DocView()
        self.view.selected.connect(self._select_item)
        self.view.toggled.connect(self._toggle_item_entity)
        self.view.areaDrawn.connect(self._area_drawn)
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.view)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.scroll.setStyleSheet("QScrollArea { border: 1px solid black; background: #707070; }")
        self.scroll.verticalScrollBar().valueChanged.connect(self._scrolled)

        self.prev_btn = self._btn("< Page", lambda: self.goto_page(self.current_page() - 1))
        self.next_btn = self._btn("Page >", lambda: self.goto_page(self.current_page() + 1))
        self.page_label = QLabel("")
        self.page_label.setMinimumWidth(140)
        self.zoom_box = QComboBox()
        self.zoom_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for text, z in (("Fit width", 0), ("Fit page", -1), ("75%", 0.75), ("100%", 1.0),
                        ("125%", 1.25), ("150%", 1.5), ("200%", 2.0)):
            self.zoom_box.addItem(text, z)
        self.zoom_box.currentIndexChanged.connect(lambda _: self._apply_zoom())
        self.preview_box = QCheckBox("Preview redaction")
        self.preview_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.preview_box.toggled.connect(self._toggle_preview)
        bar = QHBoxLayout()
        for w in (self.prev_btn, self.next_btn, self.page_label):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(QLabel("Zoom:"))
        bar.addWidget(self.zoom_box)
        bar.addSpacing(12)
        bar.addWidget(self.preview_box)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(self.scroll, 1)
        lv.addLayout(bar)

        # personal data window ----------------------------------------------------------
        self.data_list = DataList()
        self.data_list.entityToggled.connect(self._entity_ticked)
        self.data_list.entityChosen.connect(self._entity_chosen)
        data = QWidget()
        dv = QVBoxLayout(data)
        dv.setContentsMargins(0, 0, 0, 0)
        tip = QLabel("Ticked = redacted. Untick something once and it is kept visible everywhere it appears.")
        tip.setWordWrap(True)
        dv.addWidget(tip)
        dv.addWidget(self.data_list, 1)

        self._build_menus()

        # steps panel --------------------------------------------------------------------
        self.open_btn = self._step_btn("1. Open PDF", QStyle.StandardPixmap.SP_DialogOpenButton,
                                       self.open_dialog, "Open the documents for the SAR (Ctrl+O)")
        self.find_btn = self._step_btn("2. Find personal data", QStyle.StandardPixmap.SP_FileDialogContentsView,
                                       self.find_dialog, "Highlight personal data on every page (Ctrl+D)")
        self.keep_btn = self._step_btn("3. Keep visible", QStyle.StandardPixmap.SP_DialogApplyButton,
                                       None, "Keep the selected data visible everywhere it appears - "
                                             "use for the requester's own data (K)")
        self.keep_btn.setCheckable(True)
        self.keep_btn.toggled.connect(lambda on: self._set_entity_redact(not on))
        self.one_btn = self._btn("Change this one only", self._toggle_one)
        self.one_btn.setToolTip("Keep or redact just the selected highlight, not the others (Shift+K)")
        self.export_btn = self._step_btn("4. Export", QStyle.StandardPixmap.SP_DialogSaveButton,
                                         self.export_dialog, "Save the redacted PDF and log (Ctrl+E)")
        help_text = QLabel(
            "<b>How to review</b><br>"
            "Personal data is highlighted in <span style='color:#c62832'><b>red</b></span>. "
            "Click the requester's name (or email, address...) and press <b>3. Keep visible</b>, or "
            "double-click it. Every other place it appears turns "
            "<span style='color:#1e8a4c'><b>green</b></span> too.<br><br>"
            "Missed something? <b>Drag over it</b> on the page. Text is then redacted everywhere it "
            "appears; a box over a picture or signature is redacted on that page.<br><br>"
            "Read every page with <b>Preview redaction</b> on before exporting.<br><br>"
            "<b>Keys:</b> K keep, R redact, Shift+K this one only, Del remove a redaction you added, "
            "P preview.")
        help_text.setWordWrap(True)
        help_text.setStyleSheet("color: black; padding: 2px")
        side = QWidget()
        side.setFixedWidth(290)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(8)
        self.count_label = QLabel()
        self.count_label.setWordWrap(True)
        self.count_label.hide()
        self.selection_label = QLabel()
        self.selection_label.setWordWrap(True)
        self.selection_label.setMinimumHeight(58)
        self.selection_label.setStyleSheet("background: white; border: 1px solid black; padding: 5px")
        self.selection_label.hide()
        sv.addWidget(self.open_btn)
        sv.addWidget(self.find_btn)
        sv.addSpacing(6)
        sv.addWidget(self.count_label)
        sv.addWidget(self.selection_label)
        sv.addWidget(self.keep_btn)
        sv.addWidget(self.one_btn)
        sv.addSpacing(6)
        sv.addWidget(self.export_btn)
        sv.addSpacing(8)
        sv.addWidget(help_text)
        sv.addStretch(1)
        sv.addWidget(theme.EmbossedLogo(112), 0, Qt.AlignmentFlag.AlignHCenter)
        sv.addSpacing(4)

        self.doc_win = theme.GemWindow("No document", left)
        self.data_win = theme.GemWindow("Personal data", data)
        self.data_win.setFixedWidth(300)
        self.side_win = theme.GemWindow(APP_NAME, side)
        central = theme.Desktop()
        ch = QHBoxLayout(central)
        ch.setContentsMargins(8, 8, 8, 8)
        ch.setSpacing(8)
        ch.addWidget(self.doc_win, 1)
        ch.addWidget(self.data_win)
        ch.addWidget(self.side_win)
        self.setCentralWidget(central)

        self.autosave = QTimer(self)
        self.autosave.setSingleShot(True)
        self.autosave.setInterval(1500)
        self.autosave.timeout.connect(self.save_project)
        self._shortcuts()
        self._update_enabled()
        self.statusBar().showMessage("Everything runs on this PC. Documents are never uploaded.")

    # -- construction helpers ------------------------------------------------------
    def _step_btn(self, text, icon, slot, tip):
        b = QPushButton(text)
        f = QFont(b.font())
        f.setBold(True)
        f.setPointSize(f.pointSize() + 1)
        b.setFont(f)
        b.setMinimumHeight(38)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setToolTip(tip)
        if slot:
            b.clicked.connect(slot)
        return b

    def _btn(self, text, slot):
        b = QPushButton(text)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.clicked.connect(slot)
        return b

    def _build_menus(self):
        m = self.menuBar().addMenu("&File")
        self.open_act = QAction("&Open PDF...", self, shortcut=QKeySequence.StandardKey.Open,
                                triggered=self.open_dialog)
        self.save_act = QAction("&Save review", self, shortcut=QKeySequence.StandardKey.Save,
                                triggered=self.save_project)
        self.export_act = QAction("&Export redacted PDF...", self, shortcut="Ctrl+E", triggered=self.export_dialog)
        for a in (self.open_act, self.save_act, self.export_act):
            m.addAction(a)
        m.addSeparator()
        m.addAction(QAction("E&xit", self, triggered=self.close))
        d = self.menuBar().addMenu("&Document")
        self.find_act = QAction("&Find personal data...", self, shortcut="Ctrl+D", triggered=self.find_dialog)
        self.phrase_act = QAction("&Redact a word or phrase everywhere...", self, shortcut="Ctrl+F",
                                  triggered=self.redact_phrase)
        self.keep_all_act = QAction("&Keep everything in this category", self, triggered=lambda: self._category(False))
        self.red_all_act = QAction("Re&dact everything in this category", self, triggered=lambda: self._category(True))
        for a in (self.find_act, self.phrase_act):
            d.addAction(a)
        d.addSeparator()
        d.addAction(self.keep_all_act)
        d.addAction(self.red_all_act)
        h = self.menuBar().addMenu("&Help")
        h.addAction(QAction("&Support SARRedact...", self, triggered=self.open_support))
        h.addSeparator()
        h.addAction(QAction("&About SARRedact", self, triggered=self.about))

    def _shortcuts(self):
        keys = {
            "K": lambda: self._set_entity_redact(False), "R": lambda: self._set_entity_redact(True),
            "Shift+K": self._toggle_one, "Delete": self._delete_manual,
            "P": lambda: self.preview_box.toggle(),
            "PgDown": lambda: self.goto_page(self.current_page() + 1),
            "PgUp": lambda: self.goto_page(self.current_page() - 1),
        }
        for k, fn in keys.items():
            QShortcut(QKeySequence(k), self).activated.connect(fn)

    def _update_enabled(self):
        has = self.project is not None
        for a in (self.save_act, self.export_act, self.find_act, self.phrase_act):
            a.setEnabled(has)
        for b in (self.find_btn, self.export_btn, self.prev_btn, self.next_btn):
            b.setEnabled(has)
        it = self._selected()
        for a in (self.keep_all_act, self.red_all_act):
            a.setEnabled(it is not None)
        self.keep_btn.setEnabled(it is not None)
        self.one_btn.setEnabled(it is not None)
        self.keep_btn.blockSignals(True)
        self.keep_btn.setChecked(bool(it and self.project.entity_state(it.entity) == "keep"))
        self.keep_btn.blockSignals(False)

    # -- opening ---------------------------------------------------------------------
    def open_dialog(self):
        if self.worker:
            return
        start = self.settings.value("last_dir", str(Path.home()))
        path, _ = QFileDialog.getOpenFileName(self, "Open PDF", start, PDF_FILTER)
        if path:
            self.open_pdf(path)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls and not self.worker:
            self.open_pdf(urls[0].toLocalFile())

    def open_pdf(self, path: str, ask_resume: bool = True):
        if self.project:
            self.save_project()
        try:
            pdf = PdfFile(path)
        except Exception as ex:
            msg = str(ex)
            hint = ("\n\nIf the PDF is password protected, remove the password first (open it and "
                    "save or print a copy without one)." if "password" in msg.lower() else "")
            QMessageBox.critical(self, APP_NAME, f"Could not open this PDF.\n\n{msg}{hint}")
            return
        if len(pdf) == 0:
            QMessageBox.critical(self, APP_NAME, "This PDF has no pages.")
            pdf.close()
            return
        size = os.path.getsize(path)
        project = None
        sidecar = Project.sidecar_path(path)
        if sidecar.exists():
            try:
                saved = Project.load(sidecar, path)
                same = saved.pdf_size == size and len(saved.page_sizes) == len(pdf)
                if same and (not ask_resume or QMessageBox.question(
                        self, APP_NAME, "A saved review of this PDF was found. Carry on from where you left off?"
                ) == QMessageBox.StandardButton.Yes):
                    project = saved
            except Exception:
                pass
        if project is None:
            project = Project(pdf_path=path, pdf_size=size, page_sizes=list(pdf.sizes))

        def loaded(texts):
            if self.pdf:
                self.pdf.close()
            self.pdf, self.project, self.texts = pdf, project, texts
            self.settings.setValue("last_dir", str(Path(path).parent))
            self.setWindowTitle(f"{Path(path).name} - {APP_NAME}")
            self.doc_win.title.setTitle(Path(path).name)
            self.view.set_document(pdf, project)
            self._apply_zoom()
            self.scroll.verticalScrollBar().setValue(0)
            self._select_item(-1)
            self._changed(save=False)
            if not project.analysed:
                self.statusBar().showMessage("PDF opened. Click '2. Find personal data' when you're ready.")

        def failed():
            pdf.close()

        self._run(read_texts, "Reading pages...", loaded, pdf, on_fail=failed)

    # -- view ---------------------------------------------------------------------------
    def _apply_zoom(self):
        if not self.project:
            return
        z = self.zoom_box.currentData()
        # leave room for the vertical scroll bar whether or not it is showing yet
        vw = self.scroll.width() - self.scroll.verticalScrollBar().sizeHint().width() - 2 * GAP - 8
        vh = self.scroll.viewport().height() - 2 * GAP
        widest = max(w for w, _ in self.project.page_sizes)
        tallest = max(h for _, h in self.project.page_sizes)
        if z == 0:
            z = vw / widest
        elif z == -1:
            z = min(vw / widest, vh / tallest)
        page = self.current_page()
        self.view.set_zoom(max(0.2, z))
        self.goto_page(page, select=False)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.zoom_box.currentData() in (0, -1):
            QTimer.singleShot(0, self._apply_zoom)

    def current_page(self) -> int:
        if not self.project or not self.view._tops:
            return 0
        y = self.scroll.verticalScrollBar().value() + self.scroll.viewport().height() / 3
        page = 0
        for i, top in enumerate(self.view._tops):
            if top <= y:
                page = i
        return page

    def goto_page(self, page: int, select: bool = True):
        if not self.project:
            return
        page = max(0, min(self.project.page_count - 1, page))
        self.scroll.verticalScrollBar().setValue(int(self.view._tops[page] - GAP / 2))
        self._scrolled()

    def _scrolled(self, *_):
        if self.project:
            self.page_label.setText(f"Page {self.current_page() + 1} of {self.project.page_count}")

    def _show_item(self, it):
        y = self.view.item_y(it)
        bar = self.scroll.verticalScrollBar()
        top, h = bar.value(), self.scroll.viewport().height()
        if not (top + 40 <= y <= top + h - 60):
            bar.setValue(int(y - h / 3))

    def _toggle_preview(self, on):
        self.view.preview = on
        self.view.update()

    # -- selection and decisions ------------------------------------------------------
    def _selected(self):
        if not self.project or self.view.selected_id == -1:
            return None
        return self.project.item(self.view.selected_id)

    def _select_item(self, item_id: int):
        self.view.selected_id = item_id
        it = self._selected()
        self.data_list.select_entity(it.entity if it else None)
        self._refresh_panel()
        self.view.update()
        self._update_enabled()

    def _entity_chosen(self, key: str):
        items = self.project.entity_items(key)
        if not items:
            return
        # go to the next place it appears after the current selection, so repeated clicks step through
        cur = self._selected()
        nxt = items[0]
        if cur and cur.entity == key:
            idx = next((n for n, i in enumerate(items) if i.id == cur.id), -1)
            nxt = items[(idx + 1) % len(items)]
        self.view.selected_id = nxt.id
        self._show_item(nxt)
        self._refresh_panel()
        self.view.update()
        self._update_enabled()

    def _refresh_panel(self):
        p = self.project
        if not p:
            return
        self.selection_label.show()
        self.count_label.show()
        red, kept = p.counts()
        status = "" if p.analysed else "<br>(personal data search not run yet)"
        blank = [i + 1 for i, t in enumerate(self.texts) if len(t.text.strip()) < 20]
        warn = ""
        if blank:
            pages = ", ".join(map(str, blank[:8])) + ("..." if len(blank) > 8 else "")
            warn = (f"<br><span style='color:#a00000'><b>{plural(len(blank), 'page')} with no text</b> "
                    f"(scanned?): {pages}. Check by eye and drag boxes over personal data.</span>")
        self.count_label.setText(f"{red} redacted, {kept} kept visible{status}{warn}")
        it = self._selected()
        if it:
            ent = p.entities.get(it.entity)
            items = p.entity_items(it.entity)
            pages = len({i.page for i in items})
            state = p.entity_state(it.entity)
            colour, action = {"redact": ("#c62832", "Redacted"), "keep": ("#1e8a4c", "Kept visible"),
                              "mixed": ("#a06000", "Partly kept")}[state]
            label = ent.label if ent else it.text
            if len(label) > 60:
                label = label[:57] + "..."
            here = "" if it.redact == (state == "redact") or state != "mixed" else \
                f" (this one {'redacted' if it.redact else 'kept'})"
            self.selection_label.setText(
                f"<b>{ent.category if ent else it.category}</b>: {_html(label)}<br>"
                f"<span style='color:{colour}'><b>{action}</b></span>{here} - "
                f"{plural(len(items), 'place')} on {plural(pages, 'page')}")
        else:
            self.selection_label.setText("Click a highlight on the page, or an entry in the list, to select it.")

    def _changed(self, save: bool = True):
        self.data_list.rebuild(self.project)
        it = self._selected()
        self.data_list.select_entity(it.entity if it else None)
        self._refresh_panel()
        self.view.update()
        self._update_enabled()
        self._scrolled()
        if save:
            self.autosave.start()

    def _set_entity_redact(self, redact: bool):
        it = self._selected()
        if not it:
            return
        self._apply_entity(it.entity, redact)

    def _apply_entity(self, key: str, redact: bool):
        p = self.project
        n_all = len(p.entity_items(key))
        changed = p.set_entity(key, redact)
        self._changed()
        ent = p.entities.get(key)
        name = ent.label if ent else "it"
        if changed:
            others = n_all - 1
            extra = f" The other {plural(others, 'place')} {'was' if others == 1 else 'were'} changed for you." \
                if others > 0 else ""
            self.statusBar().showMessage(
                f"'{name}' {'redacted' if redact else 'kept visible'} in {plural(n_all, 'place')}.{extra}", 8000)

    def _toggle_item_entity(self, item_id: int):
        it = self.project.item(item_id) if self.project else None
        if it:
            self.view.selected_id = it.id
            self._apply_entity(it.entity, self.project.entity_state(it.entity) != "redact")

    def _entity_ticked(self, key: str, redact: bool):
        items = self.project.entity_items(key)
        if items:
            self.view.selected_id = items[0].id
            self._show_item(items[0])
        QTimer.singleShot(0, lambda: self._apply_entity(key, redact))

    def _toggle_one(self):
        it = self._selected()
        if it:
            it.redact = not it.redact
            self._changed()
            self.statusBar().showMessage(
                f"This one {'redacted' if it.redact else 'kept visible'}; the others are unchanged.", 6000)

    def _category(self, redact: bool):
        it = self._selected()
        if not it:
            return
        cat = it.category
        keys = [k for k, e in self.project.entities.items() if e.category == cat]
        if not redact and QMessageBox.question(
                self, APP_NAME, f"Keep every '{cat}' entry visible, including other people's?"
        ) != QMessageBox.StandardButton.Yes:
            return
        for k in keys:
            self.project.set_entity(k, redact)
        self._changed()

    def _area_drawn(self, page: int, rect):
        p = self.project
        chars = self.texts[page].chars_in(rect) if page < len(self.texts) else []
        chars = [c for c in chars if not self.texts[page].text[c].isspace()]
        start, end = (min(chars), max(chars) + 1) if chars else (0, 0)
        text = self.texts[page].text if chars else ""
        while start < end and not text[start].isalnum():   # loose drags catch punctuation
            start += 1
        while end > start and not text[end - 1].isalnum():
            end -= 1
        if end > start:
            phrase = " ".join(self.texts[page].text[start:end].split())
            ent, n = p.add_text(page, start, end, self.texts)
            items = p.entity_items(ent.key)
            here = next((i for i in items if i.page == page and i.start <= start < i.end), items[0] if items else None)
            self.view.selected_id = here.id if here else -1
            self._changed()
            short = phrase if len(phrase) <= 40 else phrase[:37] + "..."
            self.statusBar().showMessage(
                f"'{short}' redacted in {plural(len(items), 'place')}"
                f"{' across the document' if len(items) > 1 else ''}. Del removes it.", 8000)
        else:
            it = p.add_area(page, rect)
            self.view.selected_id = it.id
            self._changed()
            self.statusBar().showMessage("Area redacted on this page. Del removes it.", 6000)

    def _delete_manual(self):
        it = self._selected()
        if not it:
            return
        if it.source != "manual":
            self.statusBar().showMessage("Found automatically: press K to keep it visible instead.", 6000)
            return
        self.project.delete_entity(it.entity)
        self.view.selected_id = -1
        self._changed()

    def redact_phrase(self):
        if not self.project:
            return
        text, ok = QInputDialog.getText(self, "Redact everywhere", "Word or phrase to redact on every page:")
        words = text.split()
        if not ok or not words:
            return
        import re
        pat = re.compile(r"(?<!\w)" + r"\s+".join(re.escape(w) for w in words) + r"(?!\w)", re.IGNORECASE)
        for pg, pt in enumerate(self.texts):
            m = pat.search(pt.text)
            if m:
                ent, _ = self.project.add_text(pg, m.start(), m.end(), self.texts)
                items = self.project.entity_items(ent.key)
                self.view.selected_id = items[0].id
                self._show_item(items[0])
                self._changed()
                self.statusBar().showMessage(f"Redacted in {plural(len(items), 'place')}.", 6000)
                return
        QMessageBox.information(self, APP_NAME, f"'{text}' was not found in the text of this PDF.")

    # -- detection ------------------------------------------------------------------------
    def find_dialog(self):
        if not self.project or self.worker:
            return
        dlg = FindDialog(self, any(i.source == "auto" for i in self.project.items))
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self._run(find_data, "Finding personal data...", self._found, self.texts, dlg.spacy.isChecked())

    def _found(self, result):
        hits, labels = result
        self.project.apply_detection(hits, labels, self.texts)
        self.view.selected_id = -1
        self._changed()
        self.save_project()
        n_ent = len({i.entity for i in self.project.items if i.source == "auto"})
        n = sum(1 for i in self.project.items if i.source == "auto")
        QMessageBox.information(
            self, APP_NAME,
            f"Found {plural(n_ent, 'piece')} of personal data in {plural(n, 'place')}, all highlighted for redaction.\n\n"
            "Next: click the requester's own name, email address, address and so on, and press "
            "'3. Keep visible' (or double-click it). Every other place it appears is kept too.\n\n"
            "Then read every page with 'Preview redaction' on, and drag over anything that was missed.")

    # -- export -------------------------------------------------------------------------------
    def export_dialog(self):
        if not self.project or self.worker:
            return
        p = self.project
        if not p.analysed and QMessageBox.question(
                self, APP_NAME, "The personal data search has not been run on this PDF. Export anyway?"
        ) != QMessageBox.StandardButton.Yes:
            return
        if p.items and all(i.redact for i in p.items) and QMessageBox.question(
                self, APP_NAME, "Nothing is marked 'Keep visible', so the requester's own details will also "
                                "be redacted. Continue?") != QMessageBox.StandardButton.Yes:
            return
        dlg = ExportDialog(self, p, self.settings)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        out = dlg.path.text().strip()
        if not out:
            return
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        if Path(out).resolve() == Path(p.pdf_path).resolve():
            QMessageBox.warning(self, APP_NAME, "Choose a different file name - the original PDF must not be overwritten.")
            return
        if Path(out).exists() and QMessageBox.question(
                self, APP_NAME, f"{Path(out).name} already exists. Replace it?") != QMessageBox.StandardButton.Yes:
            return
        self.settings.setValue("operator", dlg.operator.text())
        self.settings.setValue("dpi", dlg.dpi.currentData())
        self.save_project()
        self._run(export, "Exporting redacted PDF...", self._export_done, p, out,
                  dpi=dlg.dpi.currentData(), operator=dlg.operator.text().strip(),
                  reference=dlg.reference.text().strip(), reviewed=dlg.reviewed.isChecked(),
                  notes=dlg.notes.toPlainText().strip())

    def _export_done(self, log):
        out = log["output"]["file"]
        _, txt = log_paths(out)
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setText(f"Export complete.\n\nPDF: {out}\nLog: {txt}\n\n"
                    "Read the exported PDF through once more before releasing it.")
        open_btn = box.addButton("Open folder", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Ok)
        box.exec()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(out).parent)))

    # -- background jobs --------------------------------------------------------------
    def _run(self, fn, label, on_done, *args, on_fail=None, **kwargs):
        dlg = QProgressDialog(label, "Cancel", 0, 1000, self)
        dlg.setWindowTitle(APP_NAME)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(300)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        w = Worker(fn, *args, **kwargs)
        self.worker = w

        def progress(a, b):
            dlg.setValue(int(a / max(1, b) * 1000))
            dlg.setLabelText(f"{label}\npage {a} of {b}")

        def finished_ok(result):
            dlg.close()
            self.worker = None
            on_done(result)

        def finished_err(msg):
            dlg.close()
            self.worker = None
            if on_fail:
                on_fail()
            if msg:
                QMessageBox.critical(self, APP_NAME, msg)
            else:
                self.statusBar().showMessage("Cancelled.", 4000)
            if self.project:
                self._changed(save=False)

        def cancel():
            w.cancel_requested = True
            dlg.setLabelText("Cancelling...")

        w.progress.connect(progress)
        w.succeeded.connect(finished_ok)
        w.failed.connect(finished_err)
        dlg.canceled.connect(cancel)
        w.start()

    # -- misc ------------------------------------------------------------------------
    def save_project(self):
        if not self.project:
            return
        try:
            path = self.project.save()
            self.statusBar().showMessage(f"Review saved to {path.name}", 3000)
        except OSError as e:
            self.statusBar().showMessage(f"Could not save review: {e}", 8000)

    def open_support(self):
        QDesktopServices.openUrl(QUrl(SUPPORT_URL))

    def about(self):
        QMessageBox.about(self, f"About {APP_NAME}",
                          f"<h3>{APP_NAME} {__version__}</h3>"
                          "<p>Free, offline PDF redaction for UK Subject Access Requests.</p>"
                          f"<p>&copy; 2026 {PUBLISHER}. Apache License 2.0.</p>"
                          "<p>Built with PDFium (pypdfium2), Pillow and Qt (PySide6).</p>"
                          f"<p>SARRedact is free. If it helps you, you can "
                          f"<a href='{SUPPORT_URL}'>support its development</a>.</p>"
                          "<p>SARRedact assists redaction; it is provided as is, without warranty. You remain "
                          "responsible for reviewing every page before releasing a document.</p>")

    def closeEvent(self, e):
        if self.worker:
            QMessageBox.information(self, APP_NAME, "Please wait for the current job to finish or cancel it first.")
            e.ignore()
            return
        self.save_project()
        if self.pdf:
            self.pdf.close()
        e.accept()


def _html(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main(argv=None) -> int:
    argv = sys.argv if argv is None else argv
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(PUBLISHER)
    theme.apply(app)
    w = MainWindow()
    w.show()
    if len(argv) > 1 and Path(argv[1]).exists():
        w.open_pdf(argv[1])
    return app.exec()
