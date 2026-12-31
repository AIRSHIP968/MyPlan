"""树形与平铺视图共用同一 GridModel 和选区。"""
from PySide6.QtCore import Qt,QTimer,QEvent
import task_links
import feedback
from html import escape
from PySide6.QtCore import QRect
from PySide6.QtGui import QFontMetrics,QColor,QPainter,QPen,QActionGroup
from PySide6.QtWidgets import QTableView,QApplication,QInputDialog,QAbstractItemView
from cells import CellEditor,display
from workbook import LEGACY_COLUMNS
from tasks import deadline,now
import flow


def paint_status(p,rect,t):
    name = flow.state(t)
    color = QColor(flow.COLORS[name])
    p.save()
    p.setClipRect(rect)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    x,y = rect.left()+8,rect.center().y()
    p.drawEllipse(x-3,y-3,7,7)
    p.setPen(color)
    label = rect.adjusted(16,0,-21,0)
    p.drawText(label,Qt.AlignVCenter,p.fontMetrics().elidedText(name,Qt.ElideRight,label.width()))
    x = rect.right()-16
    p.setPen(QPen(color if t['done'] else QColor('#a6b6bf'),1.3))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(x,y-6,12,12,3,3)
    if t['done']:
        p.drawLine(x+2,y,x+5,y+3)
        p.drawLine(x+5,y+3,x+10,y-3)
    p.restore()


def category_actions(view,rect):
    right = min(rect.right(),view.viewport().width()-1)
    if right-rect.left()<350:
        return {}
    return {'流程':right-130,'＋ 任务':right-76}


def reserve_actions(rect,t,tr):
    k = t['id']
    if tr.flat or not tr.groups.get(k):
        return False
    badge = tr.badges.get(k,('',None))[0] if tr.closed(k) else ''
    required = 106+16*tr.level.get(k,0)+task_links.icon_width(tr.resource_summary(t))
    if badge:
        required += tr.w.grid.fontMetrics().horizontalAdvance(badge)+10
    return rect.width()>=required


def quick_actions(view,rect,t,tr):
    if tr.category(t):
        return category_actions(view,rect)
    if not reserve_actions(rect,t,tr) or view.hot_row!=view.rowAt(rect.center().y()):
        return {}
    return {'流程':rect.right()-64,'＋':rect.right()-26}


def name_layout(view,idx,rect,t,tr):
    k = t['id']
    category = tr.category(t)
    font = view.font() if category else idx.data(Qt.FontRole) or view.font()
    font.setBold(category or (not tr.flat and bool(tr.groups.get(k))) or font.bold())
    fm = QFontMetrics(font)
    right = rect.right()
    if category:
        actions = category_actions(view,rect)
        badge = tr.badges.get(k,(str(len(tr.groups.get(k,[])))+' 项',None))[0]
        left = rect.left()+25
        right = actions.get('流程',min(right,view.viewport().width()-1))-12
        if actions:
            right -= fm.horizontalAdvance(badge)+20
    else:
        left = rect.left()+(4 if tr.flat else 19+tr.level.get(k,0)*16)
        if reserve_actions(rect,t,tr):
            right -= 68
        if not tr.flat and tr.closed(k) and k in tr.badges:
            right -= fm.horizontalAdvance(tr.badges[k][0])+6
    text,icon = task_links.title_layout(fm,t['title'],left,right-1,rect.center().y(),tr.resource_summary(t))
    return font,text,icon,left


def paint_category(p,view,idx,rect,t,tr,selected):
    k = t['id']
    p.save()
    p.setClipRect(rect)
    p.fillRect(rect,QColor('#cde9e2' if selected else '#e7f3f0'))
    p.fillRect(rect.left(),rect.top(),3,rect.height(),QColor('#278673'))
    x,y = rect.left()+13,rect.center().y()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor('#146959'),1.7,Qt.SolidLine,Qt.RoundCap))
    if tr.groups.get(k):
        if tr.closed(k):
            p.drawLine(x-2,y-4,x+2,y)
            p.drawLine(x+2,y,x-2,y+4)
        else:
            p.drawLine(x-4,y-2,x,y+2)
            p.drawLine(x,y+2,x+4,y-2)
    actions = category_actions(view,rect)
    end = actions.get('流程',rect.right())-10
    font,title,icon,left = name_layout(view,idx,rect,t,tr)
    p.setFont(font)
    p.setPen(QColor('#095e50'))
    align = Qt.AlignLeft|Qt.AlignVCenter
    count = len(tr.groups.get(k,[]))
    badge,alarm = tr.badges.get(k,(f'{count} 项',None))
    p.drawText(left,rect.top(),max(0,end-left),rect.height(),align,title)
    task_links.paint(p,icon,tr.resource_summary(t))
    offset = icon.right()+10 if not icon.isEmpty() else left+14+p.fontMetrics().horizontalAdvance(title)
    font.setBold(False)
    p.setFont(font)
    if actions:
        p.setPen(QColor('#aa4919' if alarm else '#50766e'))
        p.drawText(offset,rect.top(),max(0,end-offset),rect.height(),align,badge)
        p.setPen(QColor('#116957'))
        for text,left in actions.items():
            p.drawText(left,rect.top(),76,rect.height(),align,text)
    p.restore()


class NameDelegate(CellEditor):
    def paint(self,p,opt,idx):
        g = self.parent()
        if g.hot_row==idx.row() and g.hot_col==idx.column() and idx.flags() & Qt.ItemIsEditable:
            col = idx.model().sheet['columns'][idx.column()]
            if col in ('重要程度','开始时间','截止时间','提醒时间'):
                from PySide6.QtWidgets import QStyleOptionViewItem
                text = QStyleOptionViewItem(opt)
                text.rect = opt.rect.adjusted(0,0,-19,0)
                self.content(p,text,idx)
                bg = idx.data(Qt.BackgroundRole)
                if g.selectionModel().isSelected(idx):
                    bg = opt.palette.highlight()
                if bg:
                    p.fillRect(opt.rect.adjusted(opt.rect.width()-19,0,0,0),bg)
            else:
                self.content(p,opt,idx)
        else:
            self.content(p,opt,idx)
        if g.hot_row!=idx.row():
            return
        p.save()
        r = opt.rect
        p.setClipRect(r)
        p.fillRect(r,feedback.tint(14))
        if idx.column()==g.hot_col:
            p.fillRect(r,feedback.tint(17))
            if idx.flags() & Qt.ItemIsEditable:
                p.setBrush(Qt.NoBrush)
                p.setPen(feedback.tint(158))
                p.drawRect(r.adjusted(0,0,-1,-1))
                col = idx.model().sheet['columns'][idx.column()]
                if col in ('重要程度','开始时间','截止时间','提醒时间'):
                    x,y = r.right()-10,r.center().y()
                    p.setPen(QPen(QColor(feedback.ACCENT),1.4))
                    p.setRenderHint(QPainter.Antialiasing)
                    if col=='重要程度':
                        p.drawLine(x-4,y-2,x,y+2)
                        p.drawLine(x,y+2,x+4,y-2)
                    else:
                        p.drawEllipse(x-6,y-6,12,12)
                        p.drawLine(x,y,x,y-4)
                        p.drawLine(x,y,x+3,y+1)
        p.restore()

    def content(self,p,opt,idx):
        m = idx.model()
        tr = m.window.tree
        t = m.task(idx.row())
        if tr.category(t):
            return paint_category(p,self.parent(),idx,opt.rect,t,tr,self.parent().selectionModel().isSelected(idx))
        if t and t['title'] and idx.column()==m.sheet['columns'].index('状态'):
            super().paint(p,opt,idx)
            paint_status(p,opt.rect,t)
            return
        if not t or idx.column()!=tr.col or (tr.flat and not tr.resource_summary(t)) or not t['title']:
            return super().paint(p,opt,idx)
        k = t['id']
        level = 0 if tr.flat else tr.level.get(k,0)
        rect = opt.rect
        x,y = rect.left()+10+level*16,rect.center().y()
        parent = not tr.flat and bool(tr.groups.get(k))
        closed = not tr.flat and tr.closed(k)
        badge,alarm = tr.badges.get(k,('',None)) if closed else ('',None)
        p.save()
        p.setClipRect(rect)
        selected = self.parent().selectionModel().isSelected(idx)
        p.fillRect(rect,QColor('#daeee9') if selected else idx.data(Qt.BackgroundRole) or QColor('white'))
        p.setPen(QPen(QColor(feedback.ACCENT if idx.row()==self.parent().hot_row else '#d6e1e4'),1))
        for a in range(level):
            xx = rect.left()+10+a*16
            p.drawLine(xx,rect.top(),xx,rect.bottom())
        if level:
            p.drawLine(x-16,y,x-5,y)
        if parent:
            p.setPen(QPen(QColor('#52716c'),1.5))
            if closed:
                p.drawLine(x-2,y-4,x+2,y)
                p.drawLine(x+2,y,x-2,y+4)
            else:
                p.drawLine(x-4,y-2,x,y+2)
                p.drawLine(x,y+2,x+4,y-2)
        font,text,icon,left = name_layout(self.parent(),idx,rect,t,tr)
        p.setFont(font)
        space = p.fontMetrics().horizontalAdvance(badge)+6 if badge else 0
        p.setPen(idx.data(Qt.ForegroundRole) or QColor('#263f3b'))
        p.drawText(rect.adjusted(left-rect.left(),0,-space,0),Qt.AlignVCenter|Qt.AlignLeft,text)
        task_links.paint(p,icon,tr.resource_summary(t))
        actions = quick_actions(self.parent(),rect,t,tr)
        if actions:
            p.setPen(QColor(feedback.ACCENT))
            for name,start in actions.items():
                p.drawText(QRect(start,rect.top(),36 if name=='流程' else 26,rect.height()),Qt.AlignCenter,name)
        if reserve_actions(rect,t,tr):
            rect = rect.adjusted(0,0,-68,0)
        if badge:
            p.setPen(QColor('#b04c20' if alarm else '#547771'))
            p.drawText(rect.adjusted(0,0,-3,0),Qt.AlignRight|Qt.AlignVCenter,badge)
        p.restore()


class Grid(QTableView):
    hot_row = hot_col = -1
    path_area = None

    def mark_path(self,idx,pos,t):
        tr = self.model().window.tree
        area = None
        if t and idx.column()==tr.col and not tr.flat:
            level = tr.level.get(t['id'],0)
            rect = self.visualRect(idx)
            if level and pos.x()<rect.left()+level*16:
                first = tr.visible_rows.get(t.get('parent'))
                if first and first<idx.row() and not self.model().draft:
                    x = rect.left()+10+(level-1)*16
                    top = self.rowViewportPosition(first)+self.rowHeight(first)//2
                    area = QRect(x-2,top-2,17,rect.center().y()-top+5)
        if area!=self.path_area:
            for part in (self.path_area,area):
                if part:
                    self.viewport().update(part)
            self.path_area = area

    def mark_row(self,row=-1,col=-1):
        if (row,col)==(self.hot_row,self.hot_col):
            return
        old = self.hot_row
        self.hot_row,self.hot_col = row,col
        for r in {old,row}:
            if r>=0:
                self.viewport().update(0,self.rowViewportPosition(r),self.viewport().width(),self.rowHeight(r))

    def clear_hover(self,*args):
        if self.path_area:
            self.viewport().update(self.path_area)
            self.path_area = None
        self.mark_row()
        feedback.glow(self.viewport())
        if self.model() and hasattr(self.model().window,'tree'):
            w = self.model().window
            for g in (w.grid,w.tree.frozen):
                if g is not self:
                    g.mark_row()

    def viewportEvent(self,event):
        if event.type()==QEvent.Leave:
            self.clear_hover()
        return super().viewportEvent(event)

    def name_part(self,idx,pos,t):
        tr = self.model().window.tree
        rect = self.visualRect(idx)
        k = t['id']
        actions = quick_actions(self,rect,t,tr)
        for name,x in reversed(list(actions.items())):
            if pos.x()>=x:
                end = list(actions.values())[1] if name=='流程' else rect.right()+1
                return name,QRect(x,rect.top(),end-x,rect.height())
        font,title,icon,start = name_layout(self,idx,rect,t,tr)
        if icon.contains(pos):
            return '资源',icon
        if tr.flat:
            return '',rect
        x = rect.left()+(13 if tr.category(t) else 10+tr.level.get(k,0)*16)
        if tr.groups.get(k) and abs(pos.x()-x)<=10:
            return '折叠',QRect(x-10,rect.top(),21,rect.height())
        badge,alarm = tr.badges.get(k,('',None))
        if alarm:
            fm = QFontMetrics(font)
            width = fm.horizontalAdvance(badge)
            if tr.category(t) and actions:
                left = icon.right()+10 if not icon.isEmpty() else start+14+fm.horizontalAdvance(title)
            else:
                left = rect.right()-width-3-(68 if actions else 0)
            area = QRect(left,rect.top(),width+4,rect.height())
            if area.contains(pos):
                return '定位',area
        return '',rect

    def feedback_at(self,pos,help_event):
        if self.preview is not None:
            return
        idx = self.indexAt(pos)
        if self.state()==QAbstractItemView.EditingState and idx==self.currentIndex():
            return
        r,c = idx.row(),idx.column()
        m = self.model()
        t = m.task(r)
        tr = m.window.tree
        row = r if t and t['title'] else -1
        if not help_event:
            self.mark_path(idx,pos,t)
            for g in (m.window.grid,tr.frozen):
                if g.isVisible():
                    g.mark_row(row,c if self is g else -1)
        if not idx.isValid():
            return
        rect = self.visualRect(idx)
        hand = feedback.HAND
        if r==0:
            return hand,'切换已成功父任务的折叠状态',rect
        if row<0:
            if c==tr.col:
                return hand,'单击输入任务名称 · Ctrl+N 新增',rect
            return
        if c==tr.col:
            part,area = self.name_part(idx,pos,t)
            if part=='资源':
                area,tip = task_links.hover(m.window.store.index,t,area,pos)
                return hand,tip,area
            if part:
                tip = {'折叠':'展开下级' if tr.closed(t['id']) else '折叠下级','定位':'定位临期或逾期任务',
                       '流程':'查看任务流程'}.get(part,'新增下级任务（Ctrl+Enter）')
                return hand,tip,area
            tip = escape(t['title'])+' · 双击或 F2 编辑 · 右键查看更多操作'
            if self.path_area and help_event:
                tip = ' › '.join(escape(x['title']) for x in flow.path(m.window.store.index,t))+' · '+tip
            if not tr.flat:
                return Qt.OpenHandCursor,tip+' · 拖动调整所属任务',None
            return hand,tip,None
        col = m.headerData(c,Qt.Horizontal,Qt.ToolTipRole)
        if col=='状态':
            if pos.x()>=rect.right()-19:
                rect.setLeft(rect.right()-19)
                return hand,'重新打开' if flow.ended(t) else '标为成功',rect
            tip = (idx.data(Qt.ToolTipRole)+' · ') if help_event else ''
            return hand,tip+'单击修改状态',rect.adjusted(0,0,-20,0)
        if col=='任务流程':
            return hand,'单击打开任务流程',rect
        if col=='整体进度':
            return hand,'右键选择“设置进度” · 输入 -1 恢复自动汇总',rect
        tip = str(idx.data(Qt.ToolTipRole) or '')+' · ' if help_event else ''
        if idx.flags() & Qt.ItemIsEditable:
            return hand,tip+('单击选择重要程度' if col=='重要程度' else '单击编辑'+col),None
        return hand,tip+'单击选择 · 右键查看更多操作',None

    drag_key = None
    preview = None
    def keyPressEvent(self,e):
        tr = self.model().window.tree
        idx = self.currentIndex()
        if self.state()!=QAbstractItemView.EditingState and idx.column()==tr.col and self.model().task(idx.row()):
            if tr.keys(self,e):
                e.accept()
                return
        super().keyPressEvent(e)

    def setModel(self,model):
        super().setModel(model)
        self.setMouseTracking(True)
        model.modelAboutToBeReset.connect(self.clear_hover)
        self.verticalScrollBar().valueChanged.connect(self.clear_hover)
        self.horizontalScrollBar().valueChanged.connect(self.clear_hover)
        def target(pos):
            idx = self.indexAt(pos)
            t = model.task(idx.row()) if idx.isValid() and idx.row()>0 else None
            return t and t['id']
        self.resource_drop = task_links.Drop(self,model.window.store,target)

    def link_at(self,idx,pos):
        tr = self.model().window.tree
        if idx.isValid() and idx.column()==tr.col:
            t = self.model().task(idx.row())
            if t:
                icon = name_layout(self,idx,self.visualRect(idx),t,tr)[2]
                if icon.contains(pos):
                    return pos.x()-icon.x()+1

    def mouseDoubleClickEvent(self,e):
        if not self.link_at(self.indexAt(e.position().toPoint()),e.position().toPoint()):
            super().mouseDoubleClickEvent(e)

    def mousePressEvent(self,e):
        self.drag_key = self.preview = None
        self.press_x = e.position().x()
        idx = self.indexAt(e.position().toPoint())
        m = self.model()
        tr = m.window.tree
        t = m.task(idx.row())
        if e.button()==Qt.LeftButton:
            hit = self.link_at(idx,e.position().toPoint())
            if hit:
                task_links.activate(self,m.window.store,t['id'],hit-1,e.globalPosition().toPoint(),
                                    lambda:m.window.flow.details(t,t,4))
                return
        if e.button()==Qt.LeftButton and t and t['title'] and idx.column()==tr.col and not tr.flat:
            k = t['id']
            part,_ = self.name_part(idx,e.position().toPoint(),t)
            if part in ('流程','＋ 任务','＋'):
                self.setCurrentIndex(idx)
                if part=='流程':
                    m.window.open_flow(t)
                else:
                    m.window.perform(lambda:m.window.create(t,'child'))
                return
            if part=='定位':
                m.window.reveal(tr.badges[k][1])
                return
            if part=='折叠':
                tr.toggle(t)
                return
            self.press = e.position().toPoint()
            self.drag_key = k
        super().mousePressEvent(e)

    def mouseMoveEvent(self,e):
        if not self.drag_key or not (e.buttons() & Qt.LeftButton):
            return super().mouseMoveEvent(e)
        if (e.position().toPoint()-self.press).manhattanLength()<QApplication.startDragDistance():
            return
        idx = self.indexAt(e.position().toPoint())
        m = self.model()
        t = m.task(idx.row())
        if self.preview is None:
            self.clear_hover()
        previous = self.preview
        self.preview = ()
        ancestor = t
        while ancestor and ancestor['id']!=self.drag_key:
            ancestor = m.window.store.index.get(ancestor.get('parent'))
        if t and t['title'] and not ancestor:
            rect = self.visualRect(idx)
            ratio = (e.position().toPoint().y()-rect.top())/max(1,rect.height())
            edge = -1 if ratio<.26 else 1 if ratio>.74 else 0
            self.preview = (t['id'],edge,idx.row())
            if previous!=self.preview and not edge and m.window.tree.closed(t['id']):
                def expand():
                    if self.drag_key and self.preview and self.preview[:2]==(t['id'],0) and m.window.tree.closed(t['id']):
                        m.window.tree.toggle(t)
                QTimer.singleShot(600,self,expand)
        self.viewport().setCursor(Qt.ClosedHandCursor if self.preview else Qt.ForbiddenCursor)
        if previous!=self.preview:
            for target in (previous,self.preview):
                if target:
                    r = target[2]
                    self.viewport().update(0,self.rowViewportPosition(r)-2,self.viewport().width(),self.rowHeight(r)+4)

    def paintEvent(self,e):
        super().paintEvent(e)
        if self.path_area:
            p = QPainter(self.viewport())
            p.setPen(QPen(feedback.tint(175),2))
            r = self.path_area.adjusted(2,2,-2,-2)
            p.drawLine(r.topLeft(),r.bottomLeft())
            p.drawLine(r.bottomLeft(),r.bottomRight())
            p.end()
        if self.preview:
            key,edge,r = self.preview
            tr = self.model().window.tree
            rect = self.visualRect(self.model().index(r,tr.col))
            p = QPainter(self.viewport())
            p.setPen(QPen(QColor(feedback.ACCENT),2))
            level = tr.level.get(key,0)+(not edge)
            if edge:
                p.fillRect(0,rect.top(),self.viewport().width(),rect.height(),feedback.tint(22))
                y = rect.top() if edge<0 else rect.bottom()
                p.drawLine(10+level*16,y,self.viewport().width(),y)
            else:
                p.fillRect(0,rect.top(),self.viewport().width(),rect.height(),QColor(45,165,140,55))
            label = ('插入' if edge else '移入')+f' · 第{level+1}级'
            rect.setLeft(max(rect.left(),rect.right()-p.fontMetrics().horizontalAdvance(label)-12))
            p.fillRect(rect,QColor('#e3f4ef'))
            p.drawText(rect,Qt.AlignCenter,label)
            p.end()

    def mouseReleaseEvent(self,e):
        preview,k = self.preview,self.drag_key
        self.preview = self.drag_key = None
        if preview is not None:
            self.viewport().unsetCursor()
            self.setState(QAbstractItemView.NoState)
            self.viewport().update()
            tr = self.model().window.tree
            if preview:
                tr.w.perform(lambda:tr.drop(k,*preview[:2]))
            return
        super().mouseReleaseEvent(e)

    def resizeEvent(self,e):
        super().resizeEvent(e)
        if self.model() and getattr(self.model().window,'tree',None) and self is self.model().window.grid:
            self.model().window.tree.pin()


class Tree:
    def __init__(self,w,bar,view):
        self.w = w
        cfg = w.store.cfg
        self.flat = False if w.scope else cfg.get('flat',False)
        self.view_order = {}
        self.members = set()
        self.hidden = set(cfg.get('flow_collapsed' if w.scope else 'collapsed',[]))
        self.focus = None
        self.level,self.groups,self.badges = {},{},{}
        self.categories = set()
        bar.addSeparator()
        group = QActionGroup(w)
        self.buttons = []
        for i,title in enumerate(('树形','平铺')):
            a = bar.addAction(title)
            a.setCheckable(True)
            group.addAction(a)
            a.setChecked(i==self.flat)
            a.triggered.connect(lambda checked=False,n=i:self.switch(bool(n)))
            self.buttons.append(a)
        self.map_button = bar.addAction('树根视图')
        self.map_button.setCheckable(True)
        group.addAction(self.map_button)
        self.map_button.triggered.connect(lambda checked=False:w.show_map())
        view.addAction('全部展开',lambda:self.expand(0))
        view.addAction('全部折叠',lambda:self.expand(1))
        view.addAction('展开至指定层级…',self.choose_level)
        view.addAction('返回上一级',self.up)
        view.addAction('显示全部任务',lambda:self.set_focus(None))
        self.freeze = view.addAction('冻结任务名称列')
        self.freeze.setCheckable(True)
        self.freeze.setChecked(cfg.get('freeze',False))
        self.freeze.triggered.connect(self.pin_change)
        g = w.grid
        f = self.frozen = Grid(g)
        f.hide()
        f.setModel(w.model)
        f.setItemDelegate(NameDelegate(f))
        f.setSelectionModel(g.selectionModel())
        f.setEditTriggers(g.editTriggers())
        f.verticalHeader().hide()
        f.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        f.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        f.setContextMenuPolicy(Qt.CustomContextMenu)
        f.customContextMenuRequested.connect(lambda pos:w.context(pos,f))
        f.clicked.connect(lambda idx:w.click(idx,f))
        f.verticalScrollBar().valueChanged.connect(g.verticalScrollBar().setValue)
        g.verticalScrollBar().valueChanged.connect(f.verticalScrollBar().setValue)
        g.horizontalScrollBar().valueChanged.connect(self.pin)
        g.horizontalScrollBar().valueChanged.connect(lambda _:g.viewport().update())
        g.horizontalHeader().sectionResized.connect(self.pin)
        f.horizontalHeader().sectionResized.connect(lambda j,o,n:g.setColumnWidth(j,n) if not self.pinning and j==self.col and n else None)
        self.pinning = False
        feedback.breadcrumb(w.crumb)
        w.crumb.linkActivated.connect(self.navigate)

    @property
    def col(self):
        return self.w.sheet['columns'].index('任务名称')

    def pin_change(self,b):
        self.w.store.settings(freeze=b)
        self.pin()

    def pin(self,*args):
        if self.w.mapping:
            self.frozen.hide()
            return
        if self.pinning:
            return
        g,f = self.w.grid,self.frozen
        f.setVisible(self.freeze.isChecked() and g.horizontalScrollBar().value()>0)
        if f.isHidden():
            return
        self.pinning = True
        for j in range(self.w.model.columnCount()):
            f.setColumnHidden(j,j!=self.col)
        f.setColumnWidth(self.col,g.columnWidth(self.col))
        f.horizontalHeader().setFixedHeight(g.horizontalHeader().height())
        f.setGeometry(g.viewport().x(),0,g.columnWidth(self.col),g.viewport().height()+g.viewport().y())
        for i in range(self.w.model.rowCount()):
            f.setRowHeight(i,g.rowHeight(i))
        f.verticalScrollBar().setValue(g.verticalScrollBar().value())
        f.raise_()
        self.pinning = False

    def category(self,t):
        return bool(t and not self.flat and t['id'] in self.categories)

    def closed(self,k):
        return k in self.hidden and not self.w.model.filtering

    def resource_summary(self,t):
        key = t['id']
        if key not in self.icons:
            self.icons[key] = task_links.summary(self.w.store.index,t)
        return self.icons[key]

    def project(self,m):
        self.icons = {}
        self.visible_rows = {}
        from html import escape
        s = self.w.sheet
        rows = s['rows']
        nodes = {x['id']:x for x in rows}
        m.owners = {k:x['title'] for k,x in nodes.items()}
        groups = self.groups = {}
        self.level,self.badges = {},{}
        scope = self.w.scope
        self.members = set(nodes) if not scope else set()
        matches = set()
        for i,x in enumerate(rows):
            groups.setdefault(x.get('parent'),[]).append(i)
            if not self.w.mapping and m.filtering and flow.state(x) in m.states and (not m.query or any(m.query in display(x,c,m.owners,s).casefold() for c in s['columns'] if c not in LEGACY_COLUMNS)):
                matches.update(v['id'] for v in (flow.path(nodes,x) if not self.flat else [x]))
        if scope:
            todo = list(groups.get(scope,[]))
            for i in todo:
                k = rows[i]['id']
                self.members.add(k)
                todo.extend(groups.get(k,[]))
        self.categories = {x['id'] for x in rows if x.get('parent')==scope and x['title']
                           and (x.get('category') or x['id'] in groups)}
        m.done = sum(nodes[k]['done'] for k in self.members-self.categories)
        if self.w.mapping:
            m.order = []
            return
        if self.focus not in self.members:
            self.focus = None
        crumb = self.w.crumb
        crumb.setVisible(bool(self.focus or scope))
        if self.focus or scope:
            path = flow.path(nodes,nodes[self.focus or scope])
            links = ['<a href="all">全部任务</a>']
            for x in path:
                links.append('<a href="'+escape(x['id'])+'">'+escape(x['title'])+'</a>')
            crumb.setText('  ›  '.join(links))
        def ordered(ids):
            if scope:
                return sorted(ids,key=lambda i:self.view_order.get(rows[i]['id'],rows[i].get('run',10**12)))
            return sorted(ids,key=lambda i:rows[i].get('pos',10**12))
        def walk(ids,level):
            for i in ordered(ids):
                x = rows[i]
                k = x['id']
                if m.filtering and k not in matches:
                    continue
                self.level[k] = level
                yield i
                if not self.closed(k):
                    yield from walk(groups.get(k,[]),level+1)
                elif k in groups:
                    sub = flow.branch(rows,x)[1:]
                    due = sorted((deadline(v),v['id']) for v in sub if not flow.ended(v) and deadline(v) is not None and deadline(v)<=now()+86400)
                    alert = (' 逾期' if due[0][0]<now() else ' 临期') if due else ''
                    self.badges[k] = (f"{sum(v['done'] for v in sub)}/{len(sub)} {flow.progress(x,rows)}%"+alert,due[0][1] if due else None)
        if self.flat:
            ids = [i for i,x in enumerate(rows) if x['id'] in self.members and (not m.filtering or x['id'] in matches)]
            m.order = sorted(ids,key=lambda i:self.view_order.get(rows[i]['id'],i) if scope else rows[i].get('flat_pos',i))
        else:
            root = [rows.index(nodes[self.focus])] if self.focus else groups.get(scope,[])
            m.order = list(walk(root,0))
            self.visible_rows = {rows[i]['id']:r for r,i in enumerate(m.order,1)}

    def remember(self):
        if self.w.scope:
            self.w.store.settings(flow_collapsed=list(self.hidden))
        else:
            self.w.store.settings(collapsed=list(self.hidden),flat=self.flat)

    def save(self):
        self.remember()
        self.w.render()

    def toggle(self,t):
        if self.w.mapping:
            return self.w.canvas.toggle(t['id'])
        self.hidden.symmetric_difference_update([t['id']])
        self.save()
        self.select(t['id'])

    def select(self,key):
        pos = self.w.store.find(key)
        if pos and pos[1] in self.w.model.order:
            self.w.grid.setCurrentIndex(self.w.model.index(self.w.model.order.index(pos[1])+1,self.col))

    def switch(self,flat):
        selected = self.w.current()
        if self.w.mapping and selected and not flat:
            for ancestor in flow.path(self.w.store.index,selected)[:-1]:
                self.hidden.discard(ancestor['id'])
        self.w.hide_map()
        self.flat = flat
        self.buttons[int(flat)].setChecked(True)
        self.focus = None
        self.save()
        if selected:
            self.select(selected['id'])
        else:
            self.w.grid.clearSelection()

    def expand(self,n):
        if self.w.mapping:
            return self.w.canvas.expand(n)
        if self.flat:
            self.switch(False)
        depth = len(flow.path(self.w.store.index,self.w.store.index.get(self.w.scope)))
        for x in self.w.sheet['rows']:
            if x['id'] not in self.members:
                continue
            if n and len(flow.path(self.w.store.index,x))-depth>=n:
                self.hidden.add(x['id'])
            else:
                self.hidden.discard(x['id'])
        self.save()

    def choose_level(self):
        n,ok = QInputDialog.getInt(self.w,'展开层级','显示至第几级',2,1,999)
        if ok:
            self.expand(n)

    def navigate(self,key):
        if not self.w.scope or key in self.members:
            self.set_focus(key)
        elif key=='all':
            self.w.close()
        else:
            self.w.open_flow(self.w.store.index[key])

    def set_focus(self,key):
        if self.w.mapping:
            return self.w.canvas.focus_branch(key or 'all')
        self.focus = None if key=="all" else key
        self.flat = False
        self.buttons[0].setChecked(True)
        self.hidden.discard(key)
        self.w.model.query = ''
        self.w.model.states = list(flow.STATES)
        self.save()

    def up(self):
        if self.w.mapping:
            parent = self.w.store.index.get(self.w.canvas.focus_id,{}).get('parent')
            return self.w.canvas.focus_branch(parent if parent in self.members else 'all')
        if self.w.scope and not self.focus:
            self.navigate(self.w.store.index[self.w.scope].get('parent') or 'all')
        else:
            self.set_focus(self.w.store.index.get(self.focus,{}).get('parent'))

    def move(self,k,p,before=None):
        if self.w.scope and p!=self.w.scope and p not in self.members:
            raise ValueError('移出当前流程请在主页操作。')
        self.w.store.change(lambda s:flow.move(s,flow.find(s['rows'],k),p,before))
        if self.w.scope:
            self.view_order = {x['id']:x.get('pos',0) for x in self.w.sheet['rows']}
        if self.w.mapping:
            self.w.canvas.selected = k
            self.w.canvas.closed.discard(p or '')
            self.w.render()
        else:
            self.w.reveal(k)

    def step(self,t,direction):
        group = flow.children(self.w.sheet['rows'],t.get('parent'),'pos')
        i = group.index(t)+direction
        if 0<=i<len(group):
            self.drop(t['id'],group[i]['id'],direction)

    def drop(self,k,target,edge):
        t = self.w.store.index[target]
        p = t.get('parent')
        if not edge:
            return self.move(k,target)
        group = flow.children(self.w.sheet['rows'],p,'pos')
        idx = group.index(t)+(edge>0)
        before = group[idx]['id'] if idx<len(group) else None
        if k!=before:
            self.move(k,p,before)

    def shift(self,t,down):
        p = t.get('parent')
        if down:
            group = flow.children(self.w.sheet['rows'],p,'pos')
            i = group.index(t)
            if i:
                self.move(t['id'],group[i-1]['id'])
        elif p and p!=self.w.scope:
            self.drop(t['id'],p,1)

    def choose(self,t):
        rows = self.w.sheet['rows']
        avoid = flow.branch(rows,t)
        options = {'顶层':self.w.scope}
        for x in rows:
            if x['id'] in self.members and x['title'] and x not in avoid:
                options[x['title']+' · '+x['id'][:8]] = x['id']
        name,ok = QInputDialog.getItem(self.w,'移动分支','新上级',list(options),0,False)
        if ok:
            self.move(t['id'],options[name])

    def menu(self,menu,t,act,mutate):
        if t.get('parent')==self.w.scope and not self.groups.get(t['id']):
            act(menu,'转为任务' if t.get('category') else '转为分类',
                mutate(lambda s,v:v.pop('category') if v.get('category') else v.update(category=True)))
        for title,kind in [('新增同级任务','peer'),('新增下级任务','child'),('新增后续任务','next'),('插入上级任务','above')]:
            act(menu,title,lambda k=kind:self.w.create(t,k))
        act(menu,'提升层级',lambda:self.shift(t,False))
        act(menu,'降低层级',lambda:self.shift(t,True))
        act(menu,'移动至其他父任务…',lambda:self.choose(t))
        def duplicate(s,v):
            copies = flow.template(s['rows'],v,True)
            copies[0]['title'] += ' 副本'
            flow.insert(s,v,copies[0],'peer')
            s['rows'].extend(copies[1:])
        act(menu,'复制任务及下级结构',mutate(duplicate))
        act(menu,'聚焦当前任务',lambda:self.set_focus(t['id']))
        act(menu,'定位至树形结构',lambda:self.w.reveal(t['id']))

    def keys(self,g,e):
        t = self.w.current()
        if not t:
            return False
        k,mods = e.key(),e.modifiers() & ~Qt.KeypadModifier
        if k in (Qt.Key_Enter,Qt.Key_Return) and mods in (Qt.NoModifier,Qt.ControlModifier,Qt.ShiftModifier):
            self.w.perform(lambda:self.w.create(t,'child' if mods==Qt.ControlModifier else 'next' if mods==Qt.ShiftModifier else 'peer'))
        elif k in (Qt.Key_Tab,Qt.Key_Backtab) and mods in (Qt.NoModifier,Qt.ShiftModifier):
            self.w.perform(lambda:self.shift(t,k==Qt.Key_Tab and not mods))
        elif k==Qt.Key_F2 and not mods:
            g.edit(g.currentIndex())
        elif k in (Qt.Key_Left,Qt.Key_Right) and not mods and not self.flat:
            key = t['id']
            if self.groups.get(key) and self.closed(key)==(k==Qt.Key_Right):
                self.toggle(t)
            elif k==Qt.Key_Left and t.get('parent'):
                self.select(t['parent'])
            elif k==Qt.Key_Right and self.groups.get(key):
                for i in self.w.model.order:
                    if i>=0 and self.w.sheet['rows'][i].get('parent')==key:
                        self.select(self.w.sheet['rows'][i]['id'])
                        break
        else:
            return False
        return True
