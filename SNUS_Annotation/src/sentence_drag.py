"""Plain-text controls shared by the anonymous annotation panels."""
import re

from PyQt5.QtCore import QMimeData, QPointF, QSize, Qt
from PyQt5.QtGui import QColor, QDrag, QPainter, QTextCursor, QTextOption
from PyQt5.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)


# Retain punctuation and closing quotes. This is a display convenience only.
_BOUNDARY = re.compile(r"""(?:[。！？!?]+|\.+(?=\s|$))["'”’」』）》】]*|[\r\n]+""")


def sentences(text):
    start = 0
    for end in _BOUNDARY.finditer(text):
        part = text[start:end.end()].strip()
        if part:
            yield part
        start = end.end()
    last = text[start:].strip()
    if last:
        yield last


class CaptionEditor(QPlainTextEdit):
    """Only a drag from a handle linked to this editor counts as a source pick."""

    def __init__(self, initial, on_pick):
        super().__init__()
        self._on_pick = on_pick
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setTabChangesFocus(True)
        self.setPlainText(initial)
        self.moveCursor(QTextCursor.End)
        self.setMinimumHeight(72)

    def insert_sentence(self, slot, sentence, method='double_click'):
        if self.isReadOnly() or not self.isEnabled() or not sentence:
            return
        cursor = self.textCursor()
        cursor.clearSelection()
        cursor.beginEditBlock()
        cursor.insertText(sentence)
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        self.setFocus(Qt.OtherFocusReason)
        self._on_pick(dict(slot=slot, sentence=sentence, method=method))

    def _allowed(self, event):
        # Trust the live source widget, never an ID supplied via the clipboard.
        src = event.source()
        if isinstance(src, _Grip):
            if (src.row.target is not self or self.isReadOnly()
                    or event.mimeData().text() != src.row.sentence):
                event.ignore()
                return False
            event.setDropAction(Qt.CopyAction)
        return True

    def dragEnterEvent(self, event):
        if self._allowed(event):
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if self._allowed(event):
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if not self._allowed(event):
            return
        src = event.source()
        super().dropEvent(event)  # Qt places the caret at the actual drop point.
        if event.isAccepted() and isinstance(src, _Grip):
            self._on_pick(dict(slot=src.row.slot, sentence=src.row.sentence, method='drag'))


class _Grip(QWidget):
    def __init__(self, row):
        super().__init__(row)
        self.row = row
        self.anchor = None
        self.setFixedWidth(23)
        self.setMinimumHeight(24)
        self.setCursor(Qt.OpenHandCursor)
        self.setAccessibleName('拖动整句')
        self.setToolTip('拖动到编辑框可插入整句')

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor('#151515' if self.underMouse() else '#737373'))
        p.setPen(Qt.NoPen)
        for x in (8, 14):
            for y in (7, 12, 17):
                p.drawEllipse(QPointF(x, y), 1.5, 1.5)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.anchor = event.pos()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, event):
        self.anchor = None
        self.setCursor(Qt.OpenHandCursor)

    def mouseMoveEvent(self, event):
        if self.anchor is None or not (event.buttons() & Qt.LeftButton):
            return
        if (event.pos() - self.anchor).manhattanLength() < QApplication.startDragDistance():
            return
        self.anchor = None
        self.setCursor(Qt.OpenHandCursor)
        data = QMimeData()
        data.setText(self.row.sentence)
        drag = QDrag(self)
        drag.setMimeData(data)
        drag.setPixmap(self.row.grab())
        drag.setHotSpot(self.rect().center())
        drag.exec_(Qt.CopyAction)


class _Text(QLabel):
    def __init__(self, row):
        super().__init__(row)
        self.row = row
        self.setTextFormat(Qt.PlainText)
        self.setText(row.sentence)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.setToolTip('双击插入整句，选中部分文字后按 Ctrl+C 复制')
        self.setStyleSheet(
            "font-family:'Times New Roman','FangSong','仿宋';font-size:17px;"
            "font-weight:bold;color:black;selection-background-color:#ccc;"
            "selection-color:black;background:transparent;"
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != self.width():
            self.setMinimumHeight(0)
            self.setMinimumHeight(self.heightForWidth(self.width()))

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.row.target.insert_sentence(self.row.slot, self.row.sentence)
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


class _Row(QFrame):
    def __init__(self, sentence, slot, target):
        super().__init__()
        self.sentence, self.slot, self.target = sentence, slot, target
        self.setObjectName('sentenceRow')
        self.setAttribute(Qt.WA_Hover)
        self.setStyleSheet('QFrame#sentenceRow:hover{background:#e2e2e2;border-radius:4px;}')
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 1, 4, 1)
        layout.setSpacing(2)
        layout.addWidget(_Grip(self))
        layout.addWidget(_Text(self), 1)


class SentenceList(QScrollArea):
    """One source panel. Slot numbers are anonymous and start at one."""

    def __init__(self, text, slot, target):
        super().__init__()
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setMinimumHeight(54)
        self.setStyleSheet('QScrollArea{background:transparent;border:none;}')
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        for sentence in sentences(text):
            layout.addWidget(_Row(sentence, slot, target))
        if not layout.count():
            layout.addWidget(QLabel('未填写描述'))
        layout.addStretch()
        self.setWidget(panel)
        panel.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)

    def sizeHint(self):
        return QSize(320, 60)
