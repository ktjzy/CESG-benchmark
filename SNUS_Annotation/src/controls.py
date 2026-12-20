"""Shared Qt controls and monochrome stylesheet for the SNUS workstations."""
import os
import math
from functools import lru_cache
from PyQt5.QtSvg import QSvgRenderer
import sys
from pathlib import Path

from PyQt5.QtCore import Qt, QSize, QPointF, QRectF, QTimer
from PyQt5.QtGui import (
    QIcon, QPixmap, QPainter, QColor, QPen, QFont, QFontDatabase, QPalette,
    QKeySequence, QTextOption
)
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QFrame, QCheckBox, QSizePolicy,
    QPlainTextEdit, QDialog, QToolButton, QHeaderView, QTableWidget,
    QAbstractItemView, QTableWidgetItem, QShortcut, QButtonGroup, QScrollArea,
    QLineEdit, QSpinBox, QStackedWidget, QGridLayout, QFileDialog, QProgressBar
)

ASSETS = Path(__file__).resolve().parent / 'assets'

TITLE = 'SNUS 安全场景人机协同标注系统'
INK = '#000000'
FAMILIES = ['Times New Roman','FangSong','仿宋']
STYLE = """
QWidget, QToolTip, QAbstractItemView, QMenu, QHeaderView::section {
    font-family:'Times New Roman','FangSong','仿宋'; font-size:17px; font-weight:bold; color:#000000;
}
QMainWindow, QWidget#central {background:#efefef;}
QDialog {background:#f8f8f8;}
QFrame#header {background:white;border:0;border-bottom:1px solid #c6c6c6;}
QFrame#paper {border:1px solid #c7c7c7;border-radius:9px;background:white;}
QFrame#inner {border:1px solid #d2d2d2;border-radius:6px;background:#f8f8f8;}
QFrame#sound {border:1px solid #c4c4c4;border-radius:7px;background:#f6f6f6;}
QFrame#tabbar {background:#fafafa; border-bottom:1px solid #c7c7c7;}
QFrame#base {background:#f8f8f8;border-top:1px solid #c6c6c6;}
QLabel {background:transparent;}
QPushButton,QToolButton {background:#fff; border:1px solid #a4a4a4; border-radius:5px; padding:6px 13px; font-size:16px; min-height:19px;}
QPushButton:hover,QToolButton:hover {background:#ececec;border-color:#333333; color:#000000;}
QPushButton:pressed,QToolButton:pressed{background:#d8d8d8;}
QPushButton:focus {border-color:#000000;}
QPushButton:disabled,QToolButton:disabled {background:#f2f2f2; color:#777777; border-color:#d3d3d3;}
QPushButton#primary {background:#000000; border:1px solid #000000; color:white; font-size:17px; padding:7px 19px;}
QPushButton#primary:hover {background:#333333; border-color:#333333;}
QPushButton#primary:disabled {background:#e7e7e7; color:#656565; border-color:#d5d5d5;}
QPushButton#primary:pressed {background:#4b4b4b;}
QPushButton#quiet {color:#000000; border:1px solid #999999;background:#ffffff;}
QPushButton#quiet:hover {background:#eaeaea;}
QPushButton#ghost,QToolButton#ghost {background:transparent;border:1px solid transparent; padding:5px 7px;color:#000000;}
QPushButton#ghost:hover,QToolButton#ghost:hover {background:#e9e9e9;border-color:#cacaca;}
QPushButton#ghost:focus,QToolButton#ghost:focus {border-color:#777777;}
QPushButton#switch {font-size:16px; background:white;border-color:#b7b7b7; padding:5px 12px;}
QPushButton#switch:checked {color:#000000;background:#e3e3e3;border:1px solid #181818;}
QPushButton#stage {min-height:36px; border-radius:0; background:transparent; padding:4px 12px; border:0; border-bottom:3px solid transparent; color:#000000; font-size:18px;}
QPushButton#stage:hover {background:#eeeeee;}
QPushButton#stage:checked {background:#e4e4e4; border-bottom:3px solid #000000; color:#000000;}
QToolButton#sample {min-height:54px;background:white; color:#000000; border:1px solid #cccccc; border-radius:5px; padding:3px 4px; font-size:16px;}
QToolButton#sample:checked {background:#eaeaea;color:#000000; border:2px solid #000000;}
QToolButton#sample:hover {border-color:#666666;}
QToolButton#choice {padding:7px; border-radius:7px;}
QToolButton#choice:checked {background:#e7e7e7;border:2px solid #000000;}
QPlainTextEdit, QTableWidget { background:#fff; color:#000000; selection-background-color:#d5d5d5;
  selection-color:#000000; border:1px solid #aaaaaa; border-radius:5px; }
QPlainTextEdit {padding:9px; font-size:19px;}
QPlainTextEdit:focus {border:1px solid #000000;}
QPlainTextEdit[flat="true"] {background:transparent; border:none; padding:0px; font-size:17px;}
QHeaderView::section {padding:2px 1px;background:#eeeeee; color:#000000; border:0; border-bottom:1px solid #c4c4c4; font-size:15px;}
QTableWidget {font-size:16px; alternate-background-color:#f8f8f8; gridline-color:#e0e0e0;}
QTableWidget::item {padding:0; border-bottom:1px solid #e0e0e0;}
QTableWidget::item:selected {color:#000000; background:#dddddd;}
QCheckBox {spacing:9px; font-size:17px;}
QCheckBox::indicator {width:16px;height:16px;border-radius:3px;border:1px solid #8d8d8d;background:white;}
QCheckBox::indicator:hover {border:1px solid #000000;}
QCheckBox::indicator:checked {background:#000000; border-color:#000000; image:url(@CHECK@);}
QScrollBar:vertical {border:none; background:#f3f3f3; width:9px; margin:0;}
QScrollBar::handle:vertical {background:#a0a0a0; min-height:22px; border-radius:4px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
QLineEdit,QSpinBox {background:white; color:black; border:1px solid #ababab; border-radius:5px; padding:7px 10px; font-size:18px;}
QLineEdit:focus,QSpinBox:focus {border-color:#111;}
QLineEdit:disabled,QSpinBox:disabled {color:#555; background:#eee;}
QPushButton#role {font-size:18px; min-height:35px; padding:6px 12px; border:1px solid #aaa; border-radius:6px;}
QPushButton#role:checked {background:#111; color:white; border-color:#111;}
QPushButton#role:hover:!checked {background:#eee;border-color:#444;}
QProgressBar {border:0; background:#dbdbdb; border-radius:3px;}
QProgressBar::chunk {background:#111; border-radius:3px;}
QToolTip {background:#ffffff; border:1px solid #bbbbbb; font-size:15px; padding:4px;}
"""


def textfont(px):
    f=QFont('Times New Roman')
    f.setFamilies(FAMILIES)
    f.setPixelSize(px)
    f.setBold(True)
    return f


@lru_cache(maxsize=180)
def glyph(name, color=INK, size=20):
    svg = (ASSETS/'icons'/(name+'.svg')).read_bytes().replace(b'currentColor',color.encode())
    ren = QSvgRenderer(svg)
    if not ren.isValid():
        raise ValueError(name)
    pm=QPixmap(size*2,size*2)
    pm.fill(Qt.transparent)
    p=QPainter(pm)
    ren.render(p)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def logo(n):
    pm=QPixmap(n,n)
    pm.fill(Qt.transparent)
    p=QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor('#000000'))
    p.drawRoundedRect(QRectF(0,0,n,n),n*.22,n*.22)
    p.drawPixmap(int(n*.14),int(n*.14),glyph('scan-eye','#ffffff',round(n*.72)))
    p.end()
    return pm


def art(name, color=INK, size=20):
    return QIcon(glyph(name,color,size))


class WrappingLabel(QLabel):
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if event.oldSize().width()!=self.width():
            self.setMinimumHeight(0)
            self.setMinimumHeight(self.heightForWidth(self.width()))


def label(text, size=17, color=INK, bold=True, wrap=False):
    v=WrappingLabel(text) if wrap else QLabel(text)
    v.setTextFormat(Qt.PlainText)
    v.setStyleSheet(f'font-size:{size}px; color:{color}; font-weight:bold;')
    v.setWordWrap(wrap)
    return v


def small(t):
    return label(t,15,INK)


def iconview(name, size=20, color=INK):
    v=QLabel()
    v.setPixmap(glyph(name,color,size))
    v.setFixedSize(size,size)
    return v


def line(vertical=False):
    v=QFrame()
    v.setStyleSheet('background:#cccccc; border:none;')
    if vertical:
        v.setFixedSize(1,20)
    else:
        v.setFixedHeight(1)
    return v


def box(name='inner'):
    v=QFrame()
    v.setObjectName(name)
    return v


def row(*items,gap=8):
    h=QHBoxLayout()
    h.setContentsMargins(0,0,0,0)
    h.setSpacing(gap)
    for obj in items:
        if obj is None:
            h.addStretch(1)
        elif isinstance(obj,QWidget):
            h.addWidget(obj)
        else:
            h.addLayout(obj)
    return h


def col(host,x=14,y=12,gap=10):
    l=QVBoxLayout(host)
    l.setContentsMargins(x,y,x,y)
    l.setSpacing(gap)
    return l


def button(text,fn,icon='',kind='',compact=False):
    b=QToolButton() if compact else QPushButton()
    b.setText(text)
    if icon:
        b.setIcon(art(icon,'#ffffff' if kind=='primary' else INK,18))
        b.setIconSize(QSize(18,18))
    if kind: b.setObjectName(kind)
    b.clicked.connect(lambda _checked=False:fn())
    b.setCursor(Qt.PointingHandCursor)
    return b


def tool(icon,title,fn):
    b=button('',fn,icon,'ghost',True)
    b.setToolTip(title)
    b.setAccessibleName(title)
    b.setFixedWidth(33)
    return b


def editor(text,edit=False):
    w=QPlainTextEdit()
    w.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    w.setPlainText(text)
    w.setReadOnly(not edit)
    w.setProperty('flat', not edit)
    w.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Ignored)
    w.setMinimumHeight(78)
    w.setTabChangesFocus(True)
    return w


class Photo(QWidget):
    """Scale to fit. The guide box is drawn on the widget, never on the source image."""
    def __init__(self, pix, pop=None):
        super().__init__()
        self.pic = pix
        self.pop = pop
        self.zoom = 1.0
        self.offset = QPointF()
        self.drag = None
        self.region = None
        self.setMinimumSize(130, 130)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.setToolTip('滚轮缩放，按住左键拖动。双击查看大图。')

    def fit(self):
        self.offset = QPointF()
        self.zoom = 1
        self.update()

    def adjust(self, factor):
        self.zoom = max(1., min(self.zoom * factor, 5.))
        if self.zoom <= 1.001:
            self.fit()
        self.setCursor(Qt.OpenHandCursor if self.zoom > 1 else Qt.ArrowCursor)
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor('#eaeaea'))
        if self.pic.isNull():
            p.drawText(self.rect(), Qt.AlignCenter, '图像未找到')
            return
        w,h = self.width()-2, self.height()-2
        m = min(w/self.pic.width(), h/self.pic.height()) * self.zoom
        dx,dy = self.pic.width()*m, self.pic.height()*m
        bound = lambda n,lim: max(-lim, min(n,lim))
        ox = bound(self.offset.x(), max(0., (dx-w)/2))
        oy = bound(self.offset.y(), max(0., (dy-h)/2))
        self.offset = QPointF(ox,oy)
        x,y = 1+(w-dx)/2+ox, 1+(h-dy)/2+oy
        p.drawPixmap(QRectF(x,y,dx,dy), self.pic, QRectF(self.pic.rect()))
        if self.region:
            obj, (u,v,a,b) = self.region
            r = QRectF(x+u*dx,y+v*dy,a*dx,b*dy)
            p.setPen(QPen(QColor(INK),5,Qt.SolidLine))
            p.drawRect(r)
            p.setPen(QPen(QColor('#ffffff'),2.5))
            p.drawRect(r)
            p.setPen(QPen(QColor(INK),1,Qt.SolidLine))
            p.drawRect(r)
            font = textfont(17)
            p.setFont(font)
            name = QRectF(r.left()-1,r.top()-24,p.fontMetrics().horizontalAdvance(obj)+14,24)
            if name.top()<2:
                name.moveTop(r.top()+1)
            name.moveLeft(min(max(1,name.left()),max(1,self.width()-name.width()-1)))
            p.fillRect(name, QColor('#ffffff'))
            p.setPen(QColor(INK))
            p.drawRect(name)
            p.drawText(name,Qt.AlignCenter,obj)
        p.setPen(QPen(QColor('#9b9b9b'),1))
        p.drawRect(self.rect().adjusted(0,0,-1,-1))

    def wheelEvent(self,e):
        self.adjust(1.18 if e.angleDelta().y()>0 else 1/1.18)

    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton and self.zoom > 1:
            self.drag = e.localPos()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self,e):
        if self.drag is not None:
            self.offset += e.localPos() - self.drag
            self.drag = e.localPos()
            self.update()

    def mouseReleaseEvent(self,e):
        self.drag = None
        self.setCursor(Qt.OpenHandCursor if self.zoom > 1 else Qt.ArrowCursor)

    def mouseDoubleClickEvent(self,e):
        if self.pop:
            self.pop()
        else:
            self.fit()


def application():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app=QApplication(sys.argv)
    app.setStyle('Fusion')
    fonts=Path(os.getenv('WINDIR','C:/Windows'))/'Fonts'
    for name in ('simfang.ttf','times.ttf','timesbd.ttf'):
        QFontDatabase.addApplicationFont(str(fonts/name))
    app.setFont(textfont(17))
    palette=app.palette()
    for role,colour in ((QPalette.Text,INK),(QPalette.WindowText,INK),
                        (QPalette.ButtonText,INK),(QPalette.Highlight,'#dddddd'),
                        (QPalette.HighlightedText,INK),(QPalette.Link,INK),
                        (QPalette.PlaceholderText,'#555555')):
        palette.setColor(role,QColor(colour))
    app.setPalette(palette)
    app.setStyleSheet(STYLE.replace('@CHECK@',(ASSETS/'icons'/'check-white.svg').as_posix()))
    return app
