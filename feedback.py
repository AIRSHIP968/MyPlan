"""仅在界面层处理指针、提示和局部强调。"""
from html import escape
from PySide6.QtCore import QObject,QEvent,Qt,QRect,QVariantAnimation
from PySide6.QtGui import QColor,QPainter,QPen
from PySide6.QtWidgets import (QWidget,QAbstractButton,QToolButton,QComboBox,QAbstractSpinBox,
    QMenu,QMenuBar,QTabBar,QHeaderView,QSplitterHandle,QSizeGrip,QAbstractSlider,
    QLineEdit,QTextEdit,QPlainTextEdit,QAbstractItemView,QToolTip,QProxyStyle,QStyle,QApplication)

DURATION = 120
DELAY = 500
RADIUS = 5
ACCENT = '#16816e'
HAND = Qt.PointingHandCursor
STYLE = """
QLineEdit:enabled:hover,QTextEdit:enabled:hover,QPlainTextEdit:enabled:hover {border-color:#79afa6}
QAbstractButton:disabled,QMenu::item:disabled,QAbstractSpinBox:disabled,QComboBox:disabled {color:#89969f}
QToolButton:checked,QPushButton:checked,QMenu::item:checked {background:#d5ede6;color:#105b50}
QAbstractButton:focus,QComboBox:focus,QAbstractSpinBox:focus {border-color:#316fc6}
QSplitter::handle:hover,QScrollBar::handle:hover {background:#76aba4}
QToolTip {background:#f8fcfb;color:#244843;border:1px solid #adccc6;padding:4px}
"""

class Style(QProxyStyle):
    def styleHint(self,hint,option=None,widget=None,returnData=None):
        if hint==QStyle.SH_ToolTip_WakeUpDelay:
            return DELAY
        if hint==QStyle.SH_ToolTip_FallAsleepDelay:
            return 0
        return super().styleHint(hint,option,widget,returnData)


def tint(alpha=40,danger=False):
    color = QColor('#e54c50' if danger else ACCENT)
    color.setAlpha(alpha)
    return color


def highlight(p,rect,pressed=False,danger=False,opacity=1.):
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setOpacity(opacity)
    p.setBrush(tint(72 if pressed else 34,danger))
    p.setPen(QPen(tint(185 if pressed else 110,danger),1))
    p.drawRoundedRect(rect.adjusted(0,0,-1,-1),RADIUS,RADIUS)
    p.restore()


class Glow(QWidget):
    """透明子控件不参与布局、命中或焦点。只重绘命中区域。"""
    def __init__(self,parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.fade = QVariantAnimation(self)
        self.fade.setDuration(DURATION)
        self.fade.valueChanged.connect(lambda _:self.update())
        self.fade.finished.connect(self.finish)
        self.down = False
        self.danger = False

    def finish(self):
        if not self.fade.currentValue():
            self.hide()

    def animate(self,on):
        self.fade.stop()
        self.fade.setStartValue(.35 if on else self.fade.currentValue() or 0.)
        self.fade.setEndValue(1. if on else 0.)
        self.fade.start()

    def paintEvent(self,event):
        if self.isEnabled():
            p = QPainter(self)
            header = self.parentWidget().parentWidget()
            opacity = self.fade.currentValue() or 0.
            if not (hasattr(header,'paint_feedback') and header.paint_feedback(p,self.geometry(),self.down,opacity)):
                highlight(p,self.rect(),self.down,self.danger,opacity)
            if isinstance(header,QHeaderView) and getattr(header,'sorting',False):
                x,y = self.width()-8,self.height()//2
                p.setPen(QPen(QColor(ACCENT),1.4))
                p.drawLine(x-3,y-1,x,y-4)
                p.drawLine(x,y-4,x+3,y-1)
                p.drawLine(x-3,y+1,x,y+4)
                p.drawLine(x,y+4,x+3,y+1)
            p.end()


def glow(w,rect=None,danger=False,down=False):
    layer = getattr(w,'_glow',None)
    if rect is None or rect.isEmpty():
        if layer and layer.isVisible() and layer.fade.endValue()!=0.:
            layer.animate(False)
        return
    if not layer:
        layer = w._glow = Glow(w)
    changed = not layer.isVisible() or layer.geometry()!=rect or layer.fade.endValue()==0.
    repaint = (layer.danger,layer.down)!=(danger,down)
    layer.danger,layer.down = danger,down
    if changed:
        layer.setGeometry(rect)
        layer.animate(True)
        layer.raise_()
        layer.show()
    elif repaint:
        layer.update()


def breadcrumb(label):
    def mark(link):
        source = label.text().replace(' style="background-color:#d5ede6"','')
        if link:
            key = '<a href="'+escape(link)+'"'
            source = source.replace(key,key+' style="background-color:#d5ede6"')
        if source!=label.text():
            label.setText(source)
        label.setCursor(HAND if link else Qt.ArrowCursor)
        label.setToolTip(source+'<br>单击返回此层级' if link else '')
    label.linkHovered.connect(mark)


def action_text(a):
    title = a.toolTip() or a.text()
    key = a.shortcut().toString()
    return title+('（'+key+'）' if key and key not in title else '')


def header(h,pos):
    horizontal = h.orientation()==Qt.Horizontal
    x = pos.x() if horizontal else pos.y()
    j = h.logicalIndexAt(x)
    if j<0:
        return None
    start,size = h.sectionViewportPosition(j),h.sectionSize(j)
    edge = h.logicalIndexAt(start-1) if x-start<4 else j if start+size-x<=4 else -1
    if edge>=0 and h.sectionResizeMode(edge)==QHeaderView.Interactive:
        return (Qt.SizeHorCursor if horizontal else Qt.SizeVerCursor,
                '拖动调整列宽' if horizontal else '拖动调整行高',None)
    if not h.sectionsClickable():
        return None
    area = QRect(start,0,size,h.height()) if horizontal else QRect(0,start,h.width(),size)
    name = h.model().headerData(j,h.orientation(),Qt.ToolTipRole)
    if horizontal and getattr(h,'sorting',False):
        return HAND,str(name or '')+' · 单击排序 · Ctrl+F 筛选'+(' · 拖动换列' if j and h.sectionsMovable() else ''),area
    return HAND,'单击选择'+('列' if horizontal else '行'),area


def target(w,pos,help_event):
    parent = w.parentWidget()
    if isinstance(parent,QAbstractItemView) and w is parent.viewport():
        if hasattr(parent,'feedback_at'):
            return parent.feedback_at(pos,help_event)
        if isinstance(parent,QHeaderView):
            return header(parent,pos)
        idx = parent.indexAt(pos)
        if idx.isValid() and idx.flags() & (Qt.ItemIsSelectable|Qt.ItemIsEditable|Qt.ItemIsUserCheckable):
            tip = ''
            if help_event:
                tip = idx.data(Qt.ToolTipRole) or str(idx.data() or '')
                action = parent.property('itemAction') or ('双击编辑' if idx.flags() & Qt.ItemIsEditable else '单击选择')
                if idx.flags() & Qt.ItemIsUserCheckable and idx.data(Qt.CheckStateRole) is not None:
                    action = '单击复选框切换'
                tip = tip.replace('</qt>','<br>'+action+'</qt>') if tip.endswith('</qt>') else tip+' · '+action
            return HAND,tip,parent.visualRect(idx)
        return None
    if isinstance(w,(QMenu,QMenuBar)):
        a = w.actionAt(pos)
        if a and not a.isSeparator():
            if not a.isEnabled():
                return Qt.ArrowCursor,a.property('unavailable') or a.text(),None
            return HAND,action_text(a),w.actionGeometry(a)
    elif isinstance(w,QTabBar):
        i = w.tabAt(pos)
        if i>=0:
            return HAND,w.tabText(i)+' · 单击切换'+(' · 双击重命名' if w.property('sheets') else ''),w.tabRect(i)
    elif isinstance(w,QAbstractButton):
        a = w.defaultAction() if isinstance(w,QToolButton) else None
        tip = action_text(a) if a else w.toolTip() or w.text() or w.accessibleName()
        if not w.isEnabled():
            return Qt.ArrowCursor,(a and a.property('unavailable')) or w.property('unavailable') or tip,None
        if not tip and isinstance(parent,QLineEdit):
            tip = '清空输入'
        if tip=='便利贴' and w.isCheckable():
            tip = '收起便利贴' if w.isChecked() else '展开便利贴'
        return HAND,tip,w.rect()
    elif isinstance(w,QSplitterHandle):
        return (Qt.SizeHorCursor if w.orientation()==Qt.Horizontal else Qt.SizeVerCursor),'拖动调整分区大小',w.rect()
    elif isinstance(w,QSizeGrip):
        return Qt.SizeFDiagCursor,'拖动调整窗口大小',w.rect()
    elif isinstance(w,QAbstractSlider):
        return Qt.ClosedHandCursor if w.isSliderDown() else Qt.OpenHandCursor,w.toolTip() or '拖动滚动',None
    elif isinstance(w,(QComboBox,QAbstractSpinBox)):
        if not w.isEnabled():
            return Qt.ArrowCursor,w.property('unavailable') or w.toolTip(),None
        tip = w.toolTip() or ('单击选择' if isinstance(w,QComboBox) else '单击箭头调整数值')
        if help_event and isinstance(w,QComboBox) and w.fontMetrics().horizontalAdvance(w.currentText())>w.width()-30:
            tip = escape(w.currentText())+' · '+tip
        return HAND,tip,w.rect()
    elif isinstance(w,QLineEdit) or isinstance(parent,(QTextEdit,QPlainTextEdit)) and parent.viewport() is w:
        field = w if isinstance(w,QLineEdit) else parent
        if not field.isEnabled():
            return Qt.ArrowCursor,field.property('unavailable') or (parent and parent.property('unavailable')),None
        if isinstance(parent,QAbstractSpinBox):
            return Qt.IBeamCursor,parent.toolTip() or '输入数值或使用箭头调整',None
        tip = field.toolTip() or field.placeholderText() or ('拖动选择文字' if field.isReadOnly() else '单击编辑')
        if help_event and isinstance(field,QLineEdit) and field.fontMetrics().horizontalAdvance(field.displayText())>field.width()-12:
            tip = escape(field.displayText())+' · '+tip
        return Qt.IBeamCursor,tip,None
    elif getattr(w,'move_handle',False):
        return Qt.ClosedHandCursor if w.mouseGrabber() is w else Qt.OpenHandCursor,'拖动移动挂件',w.rect()


EVENTS = frozenset((QEvent.Enter,QEvent.Leave,QEvent.MouseMove,QEvent.MouseButtonPress,
                    QEvent.MouseButtonRelease,QEvent.ToolTip,QEvent.Wheel,QEvent.Hide,QEvent.Show,
                    QEvent.EnabledChange))


class Feedback(QObject):
    def eventFilter(self,w,event):
        kind = event.type()
        if kind not in EVENTS:
            return False
        if not isinstance(w,QWidget) or isinstance(w,Glow):
            return False
        if kind==QEvent.EnabledChange:
            if not w.isEnabled() and getattr(w,'_pointed',False):
                w.unsetCursor()
                glow(w)
            return False
        if kind==QEvent.Show:
            if isinstance(w,(QAbstractItemView,QTabBar,QMenu,QMenuBar,QAbstractButton)):
                w.setMouseTracking(True)
            return False
        if kind in (QEvent.Leave,QEvent.Hide,QEvent.Wheel):
            if hasattr(w,'_tip_area'):
                w._tip_area = None
            if kind!=QEvent.Hide:
                QToolTip.hideText()
            glow(w)
            return False
        help_event = kind==QEvent.ToolTip
        if help_event and QApplication.mouseButtons():
            return True
        if not help_event and kind!=QEvent.Enter and (kind!=QEvent.MouseMove or event.buttons()):
            QToolTip.hideText()
        if w.window().windowFlags() & Qt.WindowTransparentForInput:
            return help_event
        pos = event.pos() if help_event else event.position().toPoint()
        if kind==QEvent.MouseMove and getattr(w,'_tip_area',None) and not w._tip_area.contains(pos):
            w._tip_area = None
            QToolTip.hideText()
        result = target(w,pos,help_event)
        if not result:
            if getattr(w,'_pointed',False):
                w.unsetCursor()
                w._pointed = False
                glow(w)
            return False
        cursor,tip,rect = result
        if help_event:
            if tip:
                w._tip_area = rect or w.rect()
                QToolTip.showText(event.globalPos(),tip,w,w._tip_area)
            return True
        if not w.isEnabled():
            return False
        if kind==QEvent.MouseMove and event.buttons() and isinstance(w.parentWidget(),QHeaderView):
            if w.cursor().shape() in (Qt.SplitHCursor,Qt.SplitVCursor,Qt.SizeHorCursor,Qt.SizeVerCursor):
                return False
            if w.parentWidget().sectionsMovable():
                cursor = Qt.ClosedHandCursor
        if cursor is not None and w.cursor().shape()!=cursor:
            w.setCursor(cursor)
        w._pointed = True
        down = kind==QEvent.MouseButtonPress or kind==QEvent.MouseMove and bool(event.buttons())
        glow(w,rect,tip.startswith(('删除','移除','清除选中','解除关联')) if tip else False,down)
        return False


def install(app):
    app.setStyle(Style('Fusion'))
    app.feedback = Feedback(app)
    app.installEventFilter(app.feedback)
