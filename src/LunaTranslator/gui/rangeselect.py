from qtsymbols import *
import windows, NativeUtils, gobject
from myutils.config import globalconfig
from myutils.hwnd import safepixmap
from gui.dynalang import LAction, LDialog, LFormLayout
from gui.usefulwidget import getspinbox, ColorButton
from traceback import print_exc
import weakref


class SideGrip(QWidget):
    def __init__(self, parent, edge):
        QWidget.__init__(self, parent)
        if edge == Qt.Edge.LeftEdge:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
            self.resizeFunc = self.resizeLeft
        elif edge == Qt.Edge.TopEdge:
            self.setCursor(Qt.CursorShape.SizeVerCursor)
            self.resizeFunc = self.resizeTop
        elif edge == Qt.Edge.RightEdge:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
            self.resizeFunc = self.resizeRight
        else:
            self.setCursor(Qt.CursorShape.SizeVerCursor)
            self.resizeFunc = self.resizeBottom
        self.mousePos = None

    def resizeLeft(self, delta):
        window = self.window()
        width = max(window.minimumWidth(), window.width() - delta.x())
        geo = window.geometry()
        geo.setLeft(geo.right() - width)
        window.setGeometry(geo)

    def resizeTop(self, delta):
        window = self.window()
        height = max(window.minimumHeight(), window.height() - delta.y())
        geo = window.geometry()
        geo.setTop(geo.bottom() - height)
        window.setGeometry(geo)

    def resizeRight(self, delta):
        window = self.window()
        width = max(window.minimumWidth(), window.width() + delta.x())
        window.resize(width, window.height())

    def resizeBottom(self, delta):
        window = self.window()
        height = max(window.minimumHeight(), window.height() + delta.y())
        window.resize(window.width(), height)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self.mousePos = event.pos()

    def mouseMoveEvent(self, event: QMouseEvent):
        if self.mousePos is not None:
            delta = event.pos() - self.mousePos
            self.resizeFunc(delta)

    def mouseReleaseEvent(self, _):
        self.mousePos = None


class Mainw(QMainWindow):
    _gripSize = 8

    def __init__(self, x):
        QMainWindow.__init__(self, x)

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | self.windowFlags())
        self.sideGrips = [
            SideGrip(self, Qt.Edge.LeftEdge),
            SideGrip(self, Qt.Edge.TopEdge),
            SideGrip(self, Qt.Edge.RightEdge),
            SideGrip(self, Qt.Edge.BottomEdge),
        ]
        # corner grips should be "on top" of everything, otherwise the side grips
        # will take precedence on mouse events, so we are adding them *after*;
        # alternatively, widget.raise_() can be used
        self.cornerGrips = [QSizeGrip(self) for i in range(4)]
        for s in self.cornerGrips:
            s.setStyleSheet("background-color: transparent;")

    @property
    def gripSize(self):
        return self._gripSize

    def updateGrips(self):
        self.setContentsMargins(*[self.gripSize] * 4)

        outRect = self.rect()
        # an "inner" rect used for reference to set the geometries of size grips
        inRect = outRect.adjusted(
            self.gripSize, self.gripSize, -self.gripSize, -self.gripSize
        )

        # top left
        self.cornerGrips[0].setGeometry(QRect(outRect.topLeft(), inRect.topLeft()))
        # top right
        self.cornerGrips[1].setGeometry(
            QRect(outRect.topRight(), inRect.topRight()).normalized()
        )
        # bottom right
        self.cornerGrips[2].setGeometry(
            QRect(inRect.bottomRight(), outRect.bottomRight())
        )
        # bottom left
        self.cornerGrips[3].setGeometry(
            QRect(outRect.bottomLeft(), inRect.bottomLeft()).normalized()
        )

        # left edge
        self.sideGrips[0].setGeometry(0, inRect.top(), self.gripSize, inRect.height())
        # top edge
        self.sideGrips[1].setGeometry(inRect.left(), 0, inRect.width(), self.gripSize)
        # right edge
        self.sideGrips[2].setGeometry(
            inRect.left() + inRect.width(), inRect.top(), self.gripSize, inRect.height()
        )
        # bottom edge
        self.sideGrips[3].setGeometry(
            self.gripSize, inRect.top() + inRect.height(), inRect.width(), self.gripSize
        )

    def resizeEvent(self, event):
        QMainWindow.resizeEvent(self, event)
        self.updateGrips()


_all_rangeadjusts = weakref.WeakSet()


def set_global_mousetransp(b, update_switch=True):
    """全局设置 鼠标穿透范围框：写配置并应用到所有存活的范围框；
    update_switch 时同步 OCR 设置页的开关（右键菜单路径）。"""
    globalconfig["ocrrangemousetransp"] = b
    for r in list(_all_rangeadjusts):
        try:
            r._mousetransp_changed()
        except RuntimeError:
            pass
    if update_switch:
        gobject.base.ocr_mousetransp_sync.emit(b)


def _hover_fill_color():
    """悬停高亮色（含透明度，用户配置；默认黑 @10%，同原 不透明度）。"""
    color = QColor(globalconfig.get("ocrrangehovercolor", "#1a000000"))
    if not color.isValid():
        color = QColor("#1a000000")
    return color


def add_overlay_style_rows(container):
    """原地显示翻译 的样式子项（背景颜色/文字颜色/对齐，每行一个卡
    子项）——OCR 设置的原地显示翻译折叠卡与选框右键菜单的样式飞层
    共用；任一侧修改经 ocr_style_sync 信号同步另一侧的控件（弱引用，
    控件销毁后跳过）。container 须支持 addContentWidget。"""
    import weakref

    def setstyle():
        getattr(gobject.base.textsource, "setstyle", lambda: None)()

    def onchanged(key):
        def _(_val):
            setstyle()
            gobject.base.ocr_style_sync.emit(key)

        return _

    def syncfrom(key, w, default):
        ref = weakref.ref(w)

        def _(k):
            if k != key:
                return
            w = ref()
            if w is None:
                return
            w.blockSignals(True)
            try:
                if isinstance(w, ColorButton):
                    w.setSelectedColor(
                        QColor(globalconfig.get(key, default) or default)
                    )
                else:
                    w.setCurrentData(globalconfig.get(key, default))
            finally:
                w.blockSignals(False)

        gobject.base.ocr_style_sync.connect(_)

    def row(label, w):
        r = QWidget()
        lay = QHBoxLayout(r)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(LLabel(label))
        lay.addStretch(1)
        lay.addWidget(w)
        container.addContentWidget(r)

    bgbtn = ColorButton(
        None,
        globalconfig,
        "ocr_translation_overlay_background",
        callback=onchanged("ocr_translation_overlay_background"),
        alpha=True,
        tips="背景颜色",
        default="#ffffffff",
    )
    syncfrom("ocr_translation_overlay_background", bgbtn, "#ffffffff")
    row("背景颜色", bgbtn)
    textbtn = ColorButton(
        None,
        globalconfig,
        "ocr_translation_overlay_textcolor",
        callback=onchanged("ocr_translation_overlay_textcolor"),
        tips="文字颜色",
        default="#000000",
    )
    syncfrom("ocr_translation_overlay_textcolor", textbtn, "#000000")
    row("文字颜色", textbtn)
    aligncombo = getsimplecombobox(
        ["左上", "右上", "中上", "居中"],
        globalconfig,
        "ocr_translation_overlay_alignment",
        internal=["topleft", "topright", "topcenter", "center"],
        callback=onchanged("ocr_translation_overlay_alignment"),
        default="topleft",
    )
    syncfrom("ocr_translation_overlay_alignment", aligncombo, "topleft")
    row("对齐", aligncombo)


class yangshisetting(PopupWidget):
    """样式飞层（右键菜单-样式）：鼠标悬停/边框/原地显示翻译 三张卡，
    在光标处弹出，点外部关闭。"""

    def __init__(self, p):
        super().__init__(p, Qt.WindowType.WindowCloseButtonHint)
        self.setWindowTitle("样式")
        form = LFormLayout(self)
        spin = getspinbox(
            0,
            1,
            globalconfig,
            "ocrrangealpha",
            default=0.1,
            double=True,
            callback=gobject.base.textsource.setstyle,
        )
        form.addRow("不透明度", spin)
        spin = getspinbox(
            1,
            20,
            globalconfig,
            "ocrrangewidth",
            default=1,
            callback=gobject.base.textsource.setstyle,
        )
        form.addRow("宽度", spin)
        colorbtn = ColorButton(
            self,
            globalconfig,
            "ocrrangecolor",
            callback=gobject.base.textsource.setstyle,
            default="#000000",
        )
        form.addRow("颜色", colorbtn)
        self.show()


class rangeadjust(Mainw):
    closesignal = pyqtSignal()
    traceoffsetsignal = pyqtSignal(QPoint)

    @property
    def isfocus(self):
        return self.__isfocus

    @isfocus.setter
    def isfocus(self, f):
        def cleanother():
            for r in self.ranges:
                range_ui: "rangeadjust" = r.range_ui
                if range_ui != self:
                    if range_ui.__isfocus:
                        range_ui.__isfocus = False
                        range_ui.setstyle()

        if sum(r.range_ui._rect.isValid() for r in self.ranges) > 1:
            if f:
                cleanother()
                self.__isfocus = True
            else:
                self.__isfocus = False
        else:
            cleanother()
            self.__isfocus = False
        self.setstyle()

    def mouseDoubleClickEvent(self, a0):
        self.isfocus = not self.isfocus
        gobject.base.translation_ui.startTranslater()
        return super().mouseDoubleClickEvent(a0)

    def starttrace(self, pos):
        self.tracepos = self.geometry().topLeft()
        self.traceposstart = pos

    def traceoffset(self, curr: QPoint):
        hwnd = gobject.base.hwnd
        if not hwnd:
            self.tracepos = QPoint()
            return
        if windows.MonitorFromWindow(hwnd) != windows.MonitorFromWindow(
            int(self.winId())
        ):
            self.tracepos = QPoint()
            return
        keystate = windows.GetKeyState(windows.VK_LBUTTON)
        if keystate < 0 and windows.GetForegroundWindow() == int(self.winId()):
            self.tracepos = QPoint()
            return
        if self._isTracking:
            self.tracepos = QPoint()
            return
        _geo = self.geometry()
        if self.tracepos.isNull():
            self.tracepos = _geo.topLeft()
            self.traceposstart = curr
        target = self.tracepos + (curr - self.traceposstart) * self.devicePixelRatioF()
        self.setGeometry(QRect(target.x(), target.y(), _geo.width(), _geo.height()))

    def rect(self):
        geo = self.geometry()
        return QRectF(
            0,
            0,
            geo.width() / self.devicePixelRatioF(),
            geo.height() / self.devicePixelRatioF(),
        ).toRect()

    def __init__(self, parent, ranges):
        super().__init__(parent)
        self._ready = False
        self._mousetransp = False
        self.__isfocus = False
        self._borderhidden = False
        self.ranges: list = ranges
        self.traceoffsetsignal.connect(self.traceoffset)
        self.label = QLabel(self)
        self.setstyle()
        self.closesignal.connect(self.close)
        self.tracepos = QPoint()
        self.drag_label = QLabel(self)
        self.drag_label.setGeometry(0, 0, 4000, 2000)
        self._isTracking = False
        self._rect = QRect()
        self._styledlg = None
        self.setWindowFlags(
            Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.showmenu)
        for s in self.cornerGrips:
            s.raise_()
        windows.WindowFocus.giveup(self.winId())
        self._ready = True
        self._updateWindowRgn()

    def showmenu(self, _):
        menu = QMenu(self)
        multiregion = LAction("多重区域模式", menu)
        multiregion.setCheckable(True)
        multiregion.setChecked(globalconfig.get("multiregion", False))
        menu.addAction(multiregion)
        focus = None
        if globalconfig.get("multiregion", False):
            focus = LAction("聚焦", menu)
            focus.setCheckable(True)
            focus.setChecked(self.isfocus)
            menu.addAction(focus)
        menu.addSeparator()
        style = LAction("样式", menu)
        menu.addAction(style)
        close = LAction("关闭", menu)
        mousetransp = LAction("鼠标穿透窗口", menu)
        mousetransp.setCheckable(True)
        mousetransp.setChecked(self._mousetransp)
        menu.addAction(mousetransp)
        menu.addSeparator()
        style = LAction("样式", menu)
        menu.addAction(style)
        menu.addSeparator()
        close = LAction("关闭", menu)
        menu.addAction(close)
        action = menu.exec(QCursor.pos())
        if action == multiregion:
            checked = multiregion.isChecked()
            globalconfig["multiregion"] = checked
            if not checked:
                gobject.base.textsource.leaveone()
        elif action == style:
            yangshisetting(self)
        elif action == mousetransp:
            set_global_mousetransp(mousetransp.isChecked())
        elif action == close:
            self._rect = QRect()
            self.isfocus = False
            self.close()

    def _updateWindowRgn(self):
        hwnd = int(self.winId())
        if not hwnd:
            return
        # 鼠标穿透或悬停高亮全透明时，仅保留四条边框可响应鼠标，内部鼠标穿透。
        if self._mousetransp or _hover_fill_color().alpha() == 0:
            geo = self.geometry()
            if geo.width() > 0 and geo.height() > 0:
                border = round(
                    max(
                        globalconfig.get("ocrrangewidth", 1),
                        self.gripSize,
                    )
                    * self.devicePixelRatioF()
                )
                NativeUtils.SetWindowFrameRgn(
                    int(hwnd), geo.width(), geo.height(), border
                )
        else:
            NativeUtils.ClearWindowRgn(int(hwnd))

    @property
    def _mousetransp(self):
        # 全局设置（右键菜单 / OCR 设置页共用），跨范围框恒定生效
        return globalconfig.get("ocrrangemousetransp", False)

    def _mousetransp_changed(self):
        if self._mousetransp:
            # 穿透模式下不显示悬停半透明高亮，避免边框内侧出现额外半透明带
            self.drag_label.setStyleSheet("background-color:none")
        if getattr(self, "_ready", False):
            self._updateWindowRgn()

    def set_border_hidden(self, hidden: bool):
        """仅藏边框（原地显示翻译模式的 隐藏范围框）：边框宽度视为 0，
        框与原地译文保持可见；不影响选区（截图矩形不变）。"""
        if self._borderhidden == hidden:
            return
        self._borderhidden = hidden
        self.setstyle()

    def setstyle(self):
        self.label.setStyleSheet(
            " border:%spx solid %s; background-color: rgba(0,0,0, %s); border-radius:0;"
            % (
                0 if self._borderhidden else globalconfig.get("ocrrangewidth", 1),
                "red" if self.isfocus else globalconfig.get("ocrrangecolor", "#000000"),
                1 / 255,
            )
        )
        if getattr(self, "_ready", False):
            self._updateWindowRgn()

    def mouseMoveEvent(self, e: QMouseEvent):
        if self._isTracking:
            self._endPos = e.pos() - self._startPos
            _geo = self.geometry()
            _geo.translate(self._endPos)
            self.setGeometry(_geo)

    def mousePressEvent(self, e: QMouseEvent):
        if e.button() == Qt.MouseButton.LeftButton:
            self._isTracking = True
            self._startPos = QPoint(e.pos().x(), e.pos().y())

    def mouseReleaseEvent(self, e: QMouseEvent):
        if e.button() == Qt.MouseButton.LeftButton:
            self._isTracking = False
            self._startPos = None
            self._endPos = None

    def rectoffset(self, rect: QRect):
        r = round(globalconfig.get("ocrrangewidth", 1) * self.devicePixelRatioF())
        return rect.adjusted(r, r, -r, -r)

    def setGeometry(self, r: QRect):
        windows.MoveWindow(
            int(self.winId()), r.left(), r.top(), r.width(), r.height(), True
        )

    def geometry(self):
        rect = windows.GetWindowRect(int(self.winId()))
        return QRect(rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1])

    def moveEvent(self, _):
        if self._rect.isValid():
            self._rect = self.rectoffset(self.geometry())

    def enterEvent(self, _):
        if self._mousetransp:
            return
        self.drag_label.setStyleSheet(
            "background-color: %s;" % _hover_fill_color().name(
                QColor.NameFormat.HexArgb)
        )

    def leaveEvent(self, _):
        if self._mousetransp:
            return
        self.drag_label.setStyleSheet("background-color:none")

    def resizeEvent(self, a0):
        self.label.setGeometry(self.rect())
        if self._rect.isValid():
            self._rect = self.rectoffset(self.geometry())
        if getattr(self, "_ready", False):
            self._updateWindowRgn()
        super().resizeEvent(a0)

    def getrect(self):
        return self._rect

    def setrect(self, rect: QRect, show=True):
        self.tracepos = QPoint()
        if rect.isValid():
            if show:
                self.show()
            r = round(globalconfig.get("ocrrangewidth", 1) * self.devicePixelRatioF())
            self.setGeometry(rect.adjusted(-r, -r, r, r))
            self.label.setGeometry(self.rect())
            self.label.raise_()
            for s in self.cornerGrips:
                s.raise_()
        self._rect = rect
        # 由于使用movewindow而非qt函数，导致内部执行绪有问题。


def rangeselct_function(callback, parent: QWidget = None, hideshow=False):
    p = gobject.base.translation_ui
    if hideshow:
        currpos = p.pos()
        _save = {}
        # hide会有隐藏动画残影
        if parent:
            currpos2 = parent.pos()
            parent.move(-9999, -9999)
        p.move(-9999, -9999)
        try:
            gobject.base.textsource.pause_recognition()
            for _ in gobject.base.textsource.ranges:
                _save[_] = _.range_ui.getrect()
                _.range_ui.setrect(QRect(-9999, -9999, 1, 1), show=False)
        except:
            print_exc()

    def reset():
        if not hideshow:
            return
        gobject.base.translation_ui.move(currpos)
        if parent:
            parent.move(currpos2)
        try:
            for _ in gobject.base.textsource.ranges:
                _.range_ui.setrect(_save[_], show=False)
            gobject.base.textsource.resume_recognition()
        except:
            print_exc()

    p = p.winid if p.isVisible() else None
    color = QColor(globalconfig.get("ocrrangecolor", "#000000"))

    called = []

    def __cb(x1, y1, x2, y2, xoff, yoff, ptr, size):
        x1, x2 = min(x1, x2), max(x1, x2)
        y1, y2 = min(y1, y2), max(y1, y2)
        pix = safepixmap(ptr[:size]).copy(x1, y1, x2 - x1, y2 - y1).toImage()
        reset()
        rect = QRect(x1 + xoff, y1 + yoff, x2 - x1, y2 - y1)
        callback(rect, pix)
        called.append(0)

    cb = NativeUtils.CreateSelectRangeWindow_CB(__cb)
    NativeUtils.CreateSelectRangeWindow(
        p,
        globalconfig.get("ocrselectalpha", 0.3),
        color.red(),
        color.green(),
        color.blue(),
        globalconfig.get("ocrrangewidth", 1),
        cb,
    )
    if not called:
        reset()
        callback(QRect(), None)
