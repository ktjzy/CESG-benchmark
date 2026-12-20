"""Run with python -B check_drag_v5.py. No network or files are required."""
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt
from PyQt5.QtGui import QDropEvent, QMouseEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QVBoxLayout, QWidget

from controls import application
from sentence_drag import CaptionEditor, SentenceList, _Grip, _Text, sentences


def drop(editor, source, text):
    """Deliver a real Qt text drop, substituting a source for offscreen mode."""
    class Drop(QDropEvent):
        def source(self):
            return source

    data = QMimeData()
    data.setText(text)
    pos = editor.textCursor()
    pos.setPosition(1)
    event = Drop(QPointF(editor.cursorRect(pos).center()), Qt.CopyAction, data,
                 Qt.LeftButton, Qt.NoModifier)
    editor.dropEvent(event)
    return event.isAccepted()


def main():
    assert list(sentences(' 甲。“乙？”\n C 1.5. D\n末句')) == ['甲。', '“乙？”', 'C 1.5.', 'D', '末句']
    app = application()
    picks = []
    editor = CaptionEditor('首尾', picks.append)
    sentence = '拿铲子的男子没戴安全帽，车旁的男子也没戴安全帽。'
    panel = SentenceList(sentence + '第二句。', 2, editor)
    panel.setFixedHeight(60)
    other = CaptionEditor('首尾', picks.append)
    window = QWidget()
    layout = QVBoxLayout(window)
    for widget in (panel, editor, other):
        layout.addWidget(widget)
    window.resize(630, 320)
    window.show()
    for _ in range(8):
        app.processEvents()

    assert panel.verticalScrollBar().maximum() == 0
    first, second = panel.findChildren(_Text)
    grip = panel.findChildren(_Grip)[0]
    assert first.textFormat() == Qt.PlainText
    QTest.mouseDClick(first, Qt.LeftButton)
    assert editor.toPlainText() == '首尾' + sentence
    assert picks == [dict(slot=2, sentence=sentence, method='double_click')]
    editor.undo()
    assert editor.toPlainText() == '首尾'
    editor.redo()
    assert editor.toPlainText() == '首尾' + sentence
    editor.undo()

    assert drop(editor, grip, sentence)
    assert editor.toPlainText() == '首' + sentence + '尾'
    assert first.text() == sentence
    assert picks[-1] == dict(slot=2, sentence=sentence, method='drag')
    editor.undo()
    assert editor.toPlainText() == '首尾'

    # A cross-task drag or mismatched payload cannot be attributed to a source.
    assert not drop(other, grip, sentence)
    assert not drop(editor, grip, '其他内容。')
    assert editor.toPlainText() == other.toPlainText() == '首尾'
    assert drop(editor, None, '外部输入')
    assert editor.toPlainText() == '首外部输入尾'

    # Select a fragment on the source and copy it as plain text.
    QTest.mousePress(second, Qt.LeftButton, pos=QPoint(2, 9))
    end = second.fontMetrics().horizontalAdvance('第二')
    app.sendEvent(second, QMouseEvent(QEvent.MouseMove, QPointF(end, 9),
                                     Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    QTest.mouseRelease(second, Qt.LeftButton, pos=QPoint(end, 9))
    QTest.keyClick(second, Qt.Key_C, Qt.ControlModifier)
    assert app.clipboard().text() == '第二'
    other.paste()
    assert other.toPlainText() == '首尾第二'
    editor.setReadOnly(True)
    QTest.mouseDClick(first, Qt.LeftButton)
    assert not drop(editor, grip, sentence)
    assert editor.toPlainText() == '首外部输入尾'
    assert len(picks) == 2
    print('Anonymous caption controls passed.')


if __name__ == '__main__':
    main()
