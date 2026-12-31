import html
import task_links
from datetime import datetime
import flow
from PySide6.QtCore import QRectF,Qt,QTimer,QPoint,QSize,QEvent,QVariantAnimation,QEasingCurve
from PySide6.QtGui import QFont,QPainter,QColor,QPainterPath,QPixmap,QIcon,QPen
from PySide6.QtWidgets import (QWidget,QLabel,QVBoxLayout,QHBoxLayout,QMenu,QSizeGrip,
    QColorDialog,QTreeWidget,QTreeWidgetItem,QHeaderView,QInputDialog,QToolButton,QSplitter,QSizePolicy)
from tasks import now
from dialogs import widget_opacity
from widget_options import options,project,timing,hierarchy
import state_ui
from branch_colors import MODES,FAMILIES,THEMES,SHADES,assign,display_colors
from memo_ui import memo_icon,MemoPanel

STYLE = """
QWidget {color:#202d44; font: 14px 'Microsoft YaHei UI';}
QWidget#page,QDialog,QScrollArea,QWidget#list {background:#f4f6fa;border:none}
QFrame#card {background:white;border-radius:13px}
QLabel,QCheckBox {background:transparent}
QPushButton,QLineEdit,QComboBox,QDateTimeEdit,QSpinBox,QPlainTextEdit {
background:white;border:1px solid #e0e6ef;border-radius:7px;padding:6px 9px}
QPushButton:enabled:hover {background:#eef7f4;color:#10644f}
QPushButton#primary {background:#2465de;color:white;border:none;padding:8px 15px}
QPushButton#primary:hover {background:#164fc1}
QMenu {background:white;padding:5px;border:1px solid #dde3ed}
QMenu::item {padding:7px 18px}
QMenu::item:enabled:selected {background:#edf6f3;color:#10644f}
QCheckBox::indicator {width:18px;height:18px}
QScrollBar:vertical {width:8px;background:transparent}
QScrollBar::handle:vertical {background:#ccd6e4;border-radius:4px;min-height:25px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
"""


def label(text, size=14, color='#202d44', bold=False):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setStyleSheet(f'font-size:{size}px;color:{color};font-weight:{600 if bold else 400}')
    return w


class DragLabel(QLabel):
    move_handle = True
    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton and not self.window().locked:
            self.setCursor(Qt.ClosedHandCursor)
            self.window().windowHandle().startSystemMove()

    def mouseReleaseEvent(self,event):
        self.setCursor(Qt.OpenHandCursor)


def tool_icon(name,active=False):
    img = QPixmap(44,44)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.scale(2,2)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor('#2067c9' if active else '#677788'),1.55,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    if name=='open':
        p.drawRoundedRect(3,4,16,14,2,2)
        p.drawLine(3,8,19,8)
        p.drawLine(8,8,8,18)
    elif name=='close':
        p.drawLine(5,5,17,17)
        p.drawLine(17,5,5,17)
    elif name=='settings':
        p.drawEllipse(5,5,12,12)
        p.drawEllipse(9,9,4,4)
        p.translate(11,11)
        for _ in range(8):
            p.drawLine(0,-6,0,-8)
            p.rotate(45)
    else:
        path = QPainterPath()
        path.moveTo(7,13)
        path.lineTo(7,5)
        for x,y in [(7,5),(10,3),(13,5),(16,8)]:
            path.lineTo(x,y)
            path.cubicTo(x,y-2,x+3,y-2,x+3,y)
            path.lineTo(x+3,10)
        path.cubicTo(19,22,10,22,6,17)
        path.lineTo(2,12)
        path.cubicTo(1,10,4,9,7,13)
        p.drawPath(path)
    p.end()
    return QIcon(img)


class TaskTree(QTreeWidget):
    def __init__(self):
        super().__init__()
        self.bands = {}
        self.visible_keys = []
        self.hot_key = None
        self.hot_path = {}
        self.path_rows = {}

    def set_bands(self,visible,colors,parents,strength):
        keys = [k for k,d in visible]
        if keys!=self.visible_keys:
            self.hide_feedback()
            self.visible_keys = keys
        self.bands = {}
        if not colors:
            return
        # 链仅包含真实父任务，叶子沿用最近父任务的色块和竖条。
        chain = []
        for i,(key,depth) in enumerate(visible):
            del chain[depth-1:]
            header = depth==1 or key in parents
            if header:
                tone = QColor(colors[key])
                strip = QColor(tone)
                strip.setAlphaF(min(.95,.77*strength/100))
                chain.append((tone,strip))
            tone = chain[-1][0]
            percent = 32 if depth==1 else (24 if depth==2 else 21) if header else 12
            fill = QColor(tone)
            fill.setAlphaF(percent*strength/10000)
            following = visible[i+1][1] if i+1<len(visible) else 0
            start = header or i>0 and visible[i-1][1]>depth
            end = following<=len(chain)
            self.bands[key] = tuple(chain),fill,start,end,following

    def hide_feedback(self):
        self.set_path(None)
        layer = getattr(self.viewport(),'_glow',None)
        if layer:
            layer.hide()

    def scrollContentsBy(self,dx,dy):
        self.hide_feedback()
        super().scrollContentsBy(dx,dy)

    def set_path(self,index):
        key = index.siblingAtColumn(0).data(Qt.UserRole) if index and index.isValid() else None
        if key==self.hot_key:
            return
        self.hot_key = key
        previous_depth = len(self.hot_path)
        self.path_rows = {}
        path = {}
        if key:
            child = index
            while child.parent().isValid():
                node = child.parent()
                path[node.data(Qt.UserRole)] = node
                self.path_rows[node.data(Qt.UserRole)] = child.row()
                child = node
        for row in list(self.hot_path.values())+list(path.values()):
            r = self.visualRect(row)
            if r.isValid():
                self.viewport().update(0,r.top(),self.viewport().width(),r.height())
        self.hot_path = path
        self.viewport().update(0,0,self.indentation()*(max(previous_depth,len(path))+2),self.viewport().height())

    def viewportEvent(self,event):
        if event.type()==QEvent.Leave and hasattr(self,'hot_key'):
            self.set_path(None)
        return super().viewportEvent(event)

    def clip_branch(self,p,rect,band):
        chain,_,start,end,_ = band
        area = QRectF(rect).adjusted((len(chain)-1)*self.indentation(),0,0,0)
        if area.width()<=0:
            return False
        p.setRenderHint(QPainter.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(area.adjusted(0,2 if start else -5,0,-2 if end else 5),5,5)
        p.setClipPath(shape,Qt.IntersectClip)
        return True

    def drawRow(self,p,option,index):
        key = index.data(Qt.UserRole)
        band = self.bands.get(key)
        r = option.rect
        p.save()
        p.setClipRect(r,Qt.IntersectClip)
        if band:
            chain,fill,start,end,following = band
            step = self.indentation()
            for i,(tone,strip) in enumerate(chain[:-1]):
                # 祖先色带与当前分支互斥，同一横向区间只混色一次。
                x = r.left()+i*step
                bottom = 2 if following<=i+1 else 0
                shade = QColor(tone)
                shade.setAlphaF(strip.alphaF()*.12)
                p.fillRect(x,r.top(),step,r.height()-bottom,shade)
                p.fillRect(x,r.top(),2,r.height()-bottom,strip)
            if self.clip_branch(p,r,band):
                if key in self.hot_path:
                    fill = QColor(fill)
                    fill.setAlphaF(min(.65,fill.alphaF()+.09))
                p.fillRect(r,fill)
                x = r.left()+(len(chain)-1)*step
                p.fillRect(x,r.top(),3,r.height(),chain[-1][1])
        elif key in self.hot_path:
            p.fillRect(r,QColor(22,129,110,22))
        p.restore()
        super().drawRow(p,option,index)

    def paint_feedback(self,p,area,down,opacity):
        if area.width()!=self.viewport().width():
            return False
        idx = self.indexAt(area.center())
        band = self.bands.get(idx.siblingAtColumn(0).data(Qt.UserRole))
        if not band:
            return False
        color = QColor(band[1])
        color.setAlphaF((.16 if down else .09)*opacity)
        rect = area.translated(-area.topLeft())
        if self.clip_branch(p,rect,band):
            p.fillRect(rect,color)
        return True

    def feedback_at(self,pos,help_event):
        idx = self.indexAt(pos)
        if self.isEnabled() and not help_event:
            self.set_path(idx)
        if not idx.isValid() or not self.isEnabled():
            return
        rect = self.visualRect(idx)
        if idx.column()==0:
            if pos.x()<rect.left():
                if self.model().hasChildren(idx) and pos.x()>=rect.left()-self.indentation():
                    rect.setLeft(rect.left()-self.indentation())
                    rect.setWidth(self.indentation())
                    return Qt.PointingHandCursor,'折叠下级' if self.isExpanded(idx) else '展开下级',rect
                return
            if idx.data(Qt.UserRole+1):
                _,icon = self.itemDelegateForColumn(0).layout(rect,idx)
                if icon.contains(pos):
                    store = self.window().app.store
                    area,tip = task_links.hover(store.index,store.index[idx.data(Qt.UserRole)],icon,pos)
                    return Qt.PointingHandCursor,tip,area
            dot = idx.data(Qt.DecorationRole)
            if dot and not dot.isNull() and pos.x()<rect.left()+19:
                rect.setWidth(19)
                return Qt.PointingHandCursor,'右键修改状态',rect
        tip = (idx.data(Qt.ToolTipRole) or '').replace('</qt>','<br>双击定位任务 · 右键查看更多操作</qt>') if help_event else ''
        rect.setLeft(0)
        rect.setRight(self.viewport().width()-1)
        return Qt.PointingHandCursor,tip,rect

    def link_at(self,pos):
        idx = self.indexAt(pos)
        if idx.isValid() and idx.column()==0 and idx.data(Qt.UserRole+1):
            _,icon = self.itemDelegateForColumn(0).layout(self.visualRect(idx),idx)
            if icon.contains(pos):
                return idx.data(Qt.UserRole),pos.x()-icon.x()

    def mousePressEvent(self,e):
        if self.isEnabled() and e.button()==Qt.LeftButton:
            hit = self.link_at(e.position().toPoint())
            if hit:
                k,offset = hit
                page = self.window()
                task_links.activate(self,page.app.store,k,offset,e.globalPosition().toPoint(),
                                    lambda:page.manage_resources(k))
                return
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self,e):
        if not self.link_at(e.position().toPoint()):
            super().mouseDoubleClickEvent(e)

    def drawBranches(self,p,rect,index):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        x,y = rect.right()-7,rect.center().y()
        if self.lines and index.parent().isValid():
            node,i = index,1
            step = self.indentation()
            while node.parent().isValid():
                parent = node.parent()
                key = parent.data(Qt.UserRole)
                band = self.bands.get(key)
                color = band[1].darker(132) if band else QColor('#718da0')
                hot = self.path_rows.get(key,-1)
                color.setAlpha(230 if hot>=node.row() else 125)
                xx = x-step*i
                p.setPen(QPen(color,1.7 if hot>=node.row() else 1))
                if i==1:
                    p.drawLine(xx,rect.top(),xx,y)
                    if hot!=node.row():
                        color.setAlpha(125)
                        p.setPen(QPen(color,1))
                    p.drawLine(xx,y,x-5,y)
                if node.row()+1<self.model().rowCount(parent):
                    color.setAlpha(230 if hot>node.row() else 125)
                    p.setPen(QPen(color,1.7 if hot>node.row() else 1))
                    p.drawLine(xx,y if i==1 else rect.top(),xx,rect.bottom())
                node,i = parent,i+1
        if self.model().hasChildren(index):
            p.setPen(QPen(QColor('#667c8e'),1.5,Qt.SolidLine,Qt.RoundCap))
            p.translate(x,y)
            if self.isExpanded(index):
                p.rotate(90)
            p.drawLine(-2,-4,2,0)
            p.drawLine(2,0,-2,4)
        p.restore()


class FloatingPage(QWidget):
    def __init__(self,app):
        super().__init__()
        self.app = app
        self.locked = True
        self.arranging = True
        self.saved_size = None
        self.shape = None
        self.items = {}
        self.task_count = 0
        self.clock_minute = None
        self.setWindowTitle('拾时 · 桌面挂件')
        self.setObjectName('floatingPage')
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.base_color = QColor('#fdfefe')
        self.base_color.setAlphaF(widget_opacity(app.store.cfg)/100)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8,6,8,1)
        layout.setSpacing(1)
        top = QHBoxLayout()
        top.setSpacing(2)
        layout.addLayout(top)
        self.date = DragLabel()
        self.date.setMinimumWidth(120)
        self.date.setStyleSheet('font-size:13px;font-weight:600;color:#43556d')
        top.addWidget(self.date,1)
        self.slot = QWidget()
        self.slot.setFixedSize(28,28)
        top.addWidget(self.slot)
        def tool(name,title,action):
            b = QToolButton(self)
            b.setFixedSize(28,28)
            b.setIconSize(QSize(19,19))
            b.setIcon(tool_icon(name))
            b.setToolTip(title)
            b.clicked.connect(lambda checked=False:action())
            b.setStyleSheet('QToolButton {background:transparent;border:none;border-radius:6px} QToolButton:hover {background:#e1eaf5}')
            b.setCursor(Qt.PointingHandCursor)
            return b
        # 单独的原生工具窗口保留精确的手形命中区，主体可整体穿透。
        self.hand = tool('hand','激活挂件',lambda:self.lock(not self.locked))
        self.hand.setWindowFlags(Qt.Tool|Qt.FramelessWindowHint|Qt.WindowDoesNotAcceptFocus|Qt.NoDropShadowWindowHint)
        self.hand.setAttribute(Qt.WA_AlwaysShowToolTips)
        self.setAttribute(Qt.WA_AlwaysShowToolTips)
        self.hand.setAttribute(Qt.WA_TranslucentBackground)
        self.hand.setAttribute(Qt.WA_ShowWithoutActivating)
        self.actions = [tool('open','打开我的计划',app.open),
                        tool('settings','挂件设置',lambda:app.settings(widget=True)),
                        tool('close','隐藏挂件',self.close)]
        for b in self.actions:
            top.addWidget(b)
        self.tree = tree = TaskTree()
        tree.lines = True
        tree.setColumnCount(2)
        self.resource_drop = task_links.Drop(tree,app.store,lambda pos:tree.indexAt(pos).data(Qt.UserRole))
        tree.setItemDelegateForColumn(0,task_links.WidgetName(tree))
        tree.setHeaderHidden(True)
        tree.setIndentation(15)
        tree.setIconSize(QSize(13,13))
        tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        tree.setUniformRowHeights(True)
        tree.setExpandsOnDoubleClick(False)
        tree.setFocusPolicy(Qt.NoFocus)
        tree.setStyleSheet('QTreeWidget {background:transparent;border:none;font-size:13px} QTreeWidget::item {height:27px;border:0} QTreeWidget::item:selected {background:rgba(65,115,160,26);color:#174a76}')
        tree.header().setStretchLastSection(False)
        tree.header().setSectionResizeMode(0,QHeaderView.Stretch)
        tree.header().setSectionResizeMode(1,QHeaderView.Fixed)
        tree.setContextMenuPolicy(Qt.CustomContextMenu)
        tree.customContextMenuRequested.connect(self.menu)
        tree.itemDoubleClicked.connect(self.locate)
        tree.itemCollapsed.connect(lambda item:self.fold(item,True))
        tree.itemExpanded.connect(lambda item:self.fold(item,False))
        self.split = QSplitter(Qt.Vertical)
        self.split.setHandleWidth(6)
        self.split.setChildrenCollapsible(False)
        self.split.setStyleSheet('QSplitter::handle {background:#d6e2e6;border-radius:2px;margin:0 6px} QSplitter::handle:hover {background:#76aba4}')
        self.split.splitterMoved.connect(self.memo_resized)
        tasks = QWidget()
        tasks.setMinimumHeight(60)
        tasks.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Ignored)
        stack = QVBoxLayout(tasks)
        stack.setContentsMargins(0,0,0,0)
        stack.setSpacing(1)
        stack.addWidget(tree,1)
        tree.setMinimumHeight(30)
        self.split.addWidget(tasks)
        layout.addWidget(self.split,1)
        self.memo_panel = None
        self.slide = QVariantAnimation(self)
        self.slide.setDuration(170)
        self.slide.setEasingCurve(QEasingCurve.OutCubic)
        self.slide.valueChanged.connect(self.slide_frame)
        self.slide.finished.connect(self.slide_done)
        self.empty = label('暂无符合条件的任务',13,'#8090a4')
        self.empty.setAlignment(Qt.AlignCenter)
        stack.addWidget(self.empty,1)
        bottom = QHBoxLayout()
        self.memo_button = tool('memo','便利贴',self.toggle_memos)
        self.memo_button.setIcon(memo_icon())
        self.memo_button.setCheckable(True)
        self.memo_button.setFixedSize(27,25)
        self.memo_button.toggled.connect(lambda on:self.memo_button.setToolTip('收起便利贴' if on else '展开便利贴'))
        self.memo_button.setToolTip('展开便利贴')
        self.memo_button.setStyleSheet(self.memo_button.styleSheet()+' QToolButton:checked {background:#dcece8}')
        bottom.addWidget(self.memo_button)
        bottom.addStretch()
        self.grip = QSizeGrip(self)
        bottom.addWidget(self.grip)
        stack.addLayout(bottom)
        self.setMinimumSize(310,100)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.timeout.connect(self.remember)
        self.idle = QTimer(self)
        self.idle.setSingleShot(True)
        self.idle.timeout.connect(self.timeout)
        app.qt.installEventFilter(self)
        self.slot.installEventFilter(self)
        geo = app.store.cfg.get('geo')
        if app.store.cfg.get('widget_rect'):
            from file_ui import fit_window
            fit_window(self,app.store.cfg['widget_rect'])
        elif geo:
            self.restoreGeometry(bytes.fromhex(geo))
        self.arranging = False

    def toggle_memos(self):
        if self.locked:
            return
        self.slide.stop()
        if self.memo_button.isChecked():
            if self.memo_panel is None:
                self.memo_panel = MemoPanel(self.app.store,compact=True)
                self.memo_panel.setMinimumHeight(1)
                self.memo_panel.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Ignored)
                self.split.addWidget(self.memo_panel)
                self.split.setStretchFactor(0,1)
                self.split.setStretchFactor(1,0)
                self.memo_panel.hide()
            if self.memo_panel.isHidden():
                self.before_notes = self.height()
                self.before_notes_pos = self.pos()
                self.notes_pos = self.pos()
                self.memo_panel.setMaximumHeight(1)
                self.memo_panel.show()
            self.memo_panel.open_panel()
            area = self.screen().availableGeometry()
            room = area.bottom()+1-self.before_notes_pos.y()-self.before_notes-self.split.handleWidth()
            # 优先保留任务区和顶部位置，底部不足时只移动必要的距离。
            end = min(max(130,self.app.store.cfg.get('memo_height',180)),
                      max(130,room),max(130,area.height()-105))
        else:
            end = 0
        self.setMinimumHeight(100)
        self.memo_panel.setMinimumHeight(1)
        self.slide.setStartValue(self.split.sizes()[1])
        self.slide.setEndValue(end)
        self.slide.start()

    def slide_frame(self,value):
        pixels = max(1,int(value))
        self.arranging = True
        area = self.screen().availableGeometry()
        if self.pos()!=self.notes_pos:
            self.before_notes_pos = self.pos()
        height = min(area.height(),self.before_notes+self.split.handleWidth()+pixels)
        y = max(area.top(),min(self.before_notes_pos.y(),area.bottom()+1-height))
        self.memo_panel.setMaximumHeight(pixels)
        self.setGeometry(self.x(),y,self.width(),height)
        self.notes_pos = self.pos()
        self.split.setSizes([max(60,self.split.height()-pixels-self.split.handleWidth()),pixels])
        self.arranging = False

    def slide_done(self):
        if self.memo_button.isChecked():
            self.memo_panel.setMaximumHeight(16777215)
            self.memo_panel.setMinimumHeight(130)
            self.setMinimumHeight(235)
            self.memo_panel.list.scrollToBottom()
            if not self.locked:
                self.memo_panel.input.setFocus()
        else:
            self.arranging = True
            self.memo_panel.hide()
            self.setMinimumHeight(100)
            self.resize(self.width(),self.before_notes)
            if self.pos()==self.notes_pos:
                self.move(self.before_notes_pos)
                self.clamp()
            self.arranging = False
            self.redraw()

    def memo_resized(self,pos,index):
        if self.memo_button.isChecked() and not self.locked:
            self.debounce.start(350)

    def eventFilter(self,obj,event):
        kind = event.type()
        if obj is self.slot and kind in (QEvent.Move,QEvent.Resize,QEvent.Show):
            self.position_hand()
        if not self.locked and kind in (QEvent.MouseButtonPress,QEvent.MouseMove,QEvent.Wheel,QEvent.KeyPress):
            if isinstance(obj,QWidget) and (obj is self or self.isAncestorOf(obj) or obj is self.hand):
                self.restart()
        return False

    def restart(self):
        opt = options(self.app.store.cfg)
        self.idle.stop()
        if not self.locked and opt['lock']:
            self.idle.start(opt['seconds']*1000)

    def timeout(self):
        qt = self.app.qt
        if qt.activeModalWidget() or qt.activePopupWidget() or qt.mouseButtons() or (self.app.main and self.app.main.editing()):
            self.restart()
        else:
            self.lock(True)

    def lock(self,locked):
        if self.locked!=locked:
            self.locked = locked
            self.apply_settings()
            self.redraw()

    def position_hand(self):
        if self.isVisible():
            self.hand.move(self.slot.mapToGlobal(QPoint()))
            self.hand.show()
        else:
            self.hand.hide()

    def apply_settings(self):
        cfg = self.app.store.cfg
        opt = options(cfg)
        flags = Qt.Tool|Qt.FramelessWindowHint
        if cfg['widget_layer']=='底层':
            flags |= Qt.WindowStaysOnBottomHint
        elif cfg['widget_layer']=='置顶':
            flags |= Qt.WindowStaysOnTopHint
        if self.locked:
            self.tree.hide_feedback()
            flags |= Qt.WindowTransparentForInput|Qt.WindowDoesNotAcceptFocus
        self.arranging = True
        if self.windowFlags()!=flags:
            pos = self.pos()
            self.hand.hide()
            self.setWindowFlags(flags)
            self.move(pos)
        if self.memo_panel:
            self.memo_panel.setEnabled(not self.locked)
        for w in [self.tree,self.grip,self.date,self.memo_button,*self.actions]:
            w.setEnabled(not self.locked)
        self.date.setCursor(Qt.ArrowCursor if self.locked else Qt.OpenHandCursor)
        self.hand.setIcon(tool_icon('hand',not self.locked))
        self.hand.setToolTip('激活挂件' if self.locked else '锁定并穿透')
        bg = 'rgba(255,255,255,1)' if self.locked else '#dbeafe'
        self.hand.setStyleSheet('QToolButton {border:0;border-radius:6px;background:'+bg+'} QToolButton:hover {background:#e1eaf5}')
        self.base_color.setAlphaF(widget_opacity(cfg)/100)
        self.update()
        self.resize(opt['width'],self.height() if opt['auto'] or self.memo_button.isChecked() else opt['height'])
        self.clamp()
        self.setVisible(cfg['floating'])
        if cfg['floating'] and cfg['widget_layer']=='底层':
            self.lower()
        self.position_hand()
        self.arranging = False
        self.restart()

    def paintEvent(self,event):
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(event.rect(),self.base_color)
        p.end()

    def clamp(self):
        screen = self.app.qt.screenAt(self.frameGeometry().center()) or self.app.qt.primaryScreen()
        area = screen.availableGeometry()
        self.resize(min(area.width(),self.width()),min(area.height(),self.height()))
        self.move(max(area.left(),min(self.x(),area.right()-self.width()+1)),
                  max(area.top(),min(self.y(),area.bottom()-self.height()+1)))

    def remember(self):
        values = {}
        if self.isVisible() or ('geo' in self.app.store.cfg and 'widget_rect' not in self.app.store.cfg):
            rect = self.geometry()
            if self.memo_button.isChecked():
                rect.setHeight(self.before_notes)
                if self.pos()==self.notes_pos:
                    rect.moveTopLeft(self.before_notes_pos)
            values['widget_rect'] = list(rect.getRect())
        if self.memo_button.isChecked() and self.slide.state()!=QVariantAnimation.Running:
            values['memo_height'] = self.split.sizes()[1]
        if self.saved_size:
            values['widget_tree'] = dict(options(self.app.store.cfg),**self.saved_size)
            self.saved_size = None
        self.app.store.settings(**values)

    def moveEvent(self,event):
        if hasattr(self,'debounce'):
            self.position_hand()
            if not self.arranging:
                self.debounce.start(350)

    def resizeEvent(self,event):
        if not self.arranging and not self.locked and event.oldSize().isValid():
            self.saved_size = dict(width=self.width(),height=self.before_notes if self.memo_button.isChecked() else self.height(),auto=False)
            self.debounce.start(350)
        if hasattr(self,'tree'):
            self.adjust_column()
            self.position_hand()

    def hideEvent(self,event):
        self.hand.hide()

    def closeEvent(self,event):
        self.remember()
        self.app.floating(False)
        event.ignore()

    def update_clock(self,n):
        self.clock_minute = n//60
        dt = datetime.fromtimestamp(n)
        self.date.setText(f"{dt:%m月%d日} 周{'一二三四五六日'[dt.weekday()]}  {dt:%H:%M}  ·  {self.task_count} 项")

    def redraw(self):
        self.render_tasks(self.app.store.tasks(),now())

    def locate(self,item,column):
        if not self.locked:
            t = self.app.store.index.get(item.data(0,Qt.UserRole))
            if t:
                self.app.locate(t)

    def manage_resources(self,k):
        if not self.locked:
            t = self.app.store.index[k]
            self.app.locate(t)
            self.app.main.flow.details(t,t,4)

    def menu(self,pos):
        if self.locked:
            return
        menu = QMenu(self)
        item = self.tree.itemAt(pos)
        if item:
            t = self.app.store.index[item.data(0,Qt.UserRole)]
            state_ui.fill_menu(menu,self.app.store,t,'桌面挂件')
            menu.addSeparator()
            menu.addAction('打开任务',lambda:self.app.locate(t))
            if not t.get('parent') or t['id'] in self.parents:
                self.branch_menu(menu,t['id'])
            task_links.add_menu(menu,self,self.app.store,t,lambda:self.manage_resources(t['id']))
        menu.addAction('全部展开',lambda:self.expand(0))
        menu.addAction('全部折叠',lambda:self.expand(1))
        menu.addAction('展开至指定层级…',self.choose_level)
        menu.exec(self.tree.viewport().mapToGlobal(pos))
        menu.deleteLater()
        self.restart()

    def branch_menu(self,menu,key):
        store = self.app.store
        root = not store.index[key].get('parent')
        opt = options(store.cfg)
        sub = menu.addMenu('分类主题色系' if root else '分支背景色')
        if root:
            choices = zip(FAMILIES,THEMES)
        else:
            choices = SHADES[self.family[key]]
        for name,color in choices:
            swatch = QPixmap(18,16)
            swatch.fill(QColor(color))
            action = sub.addAction(QIcon(swatch),name)
            action.setCheckable(True)
            action.setChecked(self.tones[key]==color)
            action.triggered.connect(lambda checked=False,c=color:self.set_branch_color(key,c))
        def pick():
            color = QColorDialog.getColor(QColor(self.tones[key]),self,'自定义分支背景色')
            if color.isValid():
                self.set_branch_color(key,color.name())
        sub.addAction('自定义颜色…',pick)
        if key in opt['branch_colors'] or key in opt['families']:
            sub.addAction('恢复自动配色',lambda:self.set_branch_color(key,None))

    def set_branch_color(self,key,color):
        store = self.app.store
        task = store.index.get(key)
        if self.locked or not task or task.get('parent') and key not in self.parents:
            return
        opt = options(store.cfg)
        colors = dict(opt['branch_colors'])
        families = dict(opt['families'])
        colors.pop(key,None)
        families.pop(key,None)
        if color:
            if not task.get('parent') and color in THEMES:
                families[key] = FAMILIES[THEMES.index(color)]
            else:
                colors[key] = color
            if task.get('parent') or opt['fill_mode']!=MODES[2]:
                opt['fill_mode'] = MODES[3]
        opt.update(branch_colors=colors,families=families)
        opt['color_slots'] = assign(hierarchy(store.tasks()),opt)[0]
        store.settings(widget_tree=opt)
        self.redraw()

    def choose_level(self):
        n,ok = QInputDialog.getInt(self,'显示层级','显示到第几级',2,1,100000)
        if ok:
            self.expand(n)

    def expand(self,n):
        if self.locked:
            return
        opt = options(self.app.store.cfg)
        groups,order = hierarchy(self.app.store.tasks())
        opt['closed'] = [t['id'] for t,d in order if n and d>=n and groups[t['id']]]
        self.app.store.settings(widget_tree=opt)
        self.redraw()

    def fold(self,item,close):
        if self.locked:
            return
        opt = options(self.app.store.cfg)
        keys = set(opt['closed'])
        (keys.add if close else keys.discard)(item.data(0,Qt.UserRole))
        opt['closed'] = sorted(keys)
        self.app.store.settings(widget_tree=opt)
        self.redraw()

    def adjust_column(self):
        self.tree.setColumnWidth(1,min(int(self.width()*.47),getattr(self,'time_width',90)))

    def render_tasks(self,tasks,n):
        opt = options(self.app.store.cfg)
        tree_data = hierarchy(tasks)
        rows = project(tasks,n,opt,tree_data)
        self.parents = {key for key,children in tree_data[0].items() if children}
        slots,self.family,self.tones = assign(tree_data,opt)
        # 仅完整层级的新分配落盘，筛选投影永远不提交。
        if slots!=opt['color_slots']:
            opt['color_slots'] = slots
            if opt['fill_mode'] in MODES[2:] and not self.app.store.lazy and not self.app.store.error:
                self.app.store.settings(widget_tree=opt)
        fields = opt['fields']
        closed = set(opt['closed'])
        tree = self.tree
        shape = [(t['id'],t.get('parent')) for t,d,hit,stats in rows]
        scroll = tree.verticalScrollBar()
        offset = scroll.value()
        tree.setUpdatesEnabled(False)
        tree.blockSignals(True)
        try:
            tree.lines = '层级连线' in fields
            if shape!=self.shape:
                tree.hide_feedback()
                tree.clear()
                self.items.clear()
                for k,parent in shape:
                    item = QTreeWidgetItem(self.items.get(parent,tree))
                    item.setData(0,Qt.UserRole,k)
                    self.items[k] = item
                self.shape = shape
            hidden = set()
            visible = []
            count = self.time_width = 0
            for t,d,hit,(success,total,due) in rows:
                k = t['id']
                item = self.items[k]
                item.setExpanded(k not in closed)
                if t.get('parent') in hidden:
                    hidden.add(k)
                    continue
                if k in closed:
                    hidden.add(k)
                visible.append((k,d))
                count += int(hit)
                text,color = timing(t,n,fields,tasks)
                if item.childCount() and k in closed:
                    text = f'{success}/{total}'+('  逾期' if due else '')
                    if due:
                        color = '#c64144'
                elif total and '下级数量' in fields:
                    text = (text+'  ·  ' if text else '')+f'{total} 项'
                item.setText(0,t['title'])
                item.setData(0,Qt.UserRole+1,task_links.summary(self.app.store.index,t))
                item.setText(1,text)
                item.setTextAlignment(1,Qt.AlignRight|Qt.AlignVCenter)
                self.time_width = max(self.time_width,tree.fontMetrics().horizontalAdvance(text)+14)
                font = tree.font()
                if d==1:
                    font.setPixelSize(14)
                font.setWeight(QFont.Bold if d==1 else QFont.Medium if k in self.parents else QFont.Normal)
                item.setFont(0,font)
                item.setForeground(0,QColor('#162b40' if hit else '#43546a'))
                item.setForeground(1,QColor(color if hit else '#52667b'))
                dot = state_ui.dot(flow.state(t)) if '状态' in fields else QIcon()
                if not dot.isNull():
                    # 锁定只禁止交互，禁用态仍显示真实状态色。
                    dot.addPixmap(dot.pixmap(tree.iconSize()),QIcon.Disabled)
                item.setIcon(0,dot)
                path = ' › '.join(v['title'] for v in flow.path(self.app.store.index,t))
                resources = task_links.res.visible(self.app.store.index,t)
                if resources:
                    text += '\n'+task_links.tip(resources)
                for col in (0,1):
                    item.setToolTip(col,'<qt>'+html.escape(path)+'<br>'+html.escape(state_ui.description(t))+'<br>'+html.escape(text).replace('\n','<br>')+'</qt>')
            colors = display_colors(tree_data,opt,{k for k,d in visible})
            tree.set_bands(visible,colors,self.parents,opt['fill_strength'])
            self.adjust_column()
            tree.setVisible(bool(rows))
            self.empty.setVisible(not rows)
            self.arranging = True
            if opt['auto'] and not self.saved_size and not self.memo_button.isChecked() and self.slide.state()!=QVariantAnimation.Running:
                self.resize(self.width(),max(105,min(opt['maximum'],63+len(visible)*27)))
                self.clamp()
            self.task_count = count
            self.update_clock(n)
            self.position_hand()
            tree.doItemsLayout()
            scroll.setValue(offset)
        finally:
            self.arranging = False
            tree.blockSignals(False)
            tree.setUpdatesEnabled(True)
