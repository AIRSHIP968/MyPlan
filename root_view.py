"""任务树根画布。只缓存布局与视图状态，内容和修改均由 Plan 管理。"""
from collections import defaultdict
from html import escape
from math import pow
import map_layout as layout
from map_tools import MapTools
from map_drag import MapDrag

from PySide6.QtCore import Qt, QPointF, QRectF, QTimer, QVariantAnimation, QEasingCurve, QEvent
from PySide6.QtGui import QColor, QPen, QFont, QFontMetricsF, QPainter, QPainterPath
from PySide6.QtWidgets import (QGraphicsView,QGraphicsScene,QGraphicsItem,QGraphicsPathItem,
    QWidget,QSizePolicy,QLineEdit,QHBoxLayout,QLabel,QToolButton,QApplication,QMenu,QToolTip)

import flow
from tasks import new,now

ROOT = ''
DRAFT = '@draft'
def curve(a,b,vertical=False):
    line = QPainterPath(a)
    mid = (a+b)/2
    if vertical:
        line.cubicTo(QPointF(a.x(),mid.y()),QPointF(b.x(),mid.y()),b)
    else:
        line.cubicTo(QPointF(mid.x(),a.y()),QPointF(mid.x(),b.y()),b)
    return line


def connection(source,target):
    a,b = source.rect.translated(source.pos()),target.rect.translated(target.pos())
    delta = b.center()-a.center()
    dx = abs(delta.x())-(a.width()+b.width())/2
    dy = abs(delta.y())-(a.height()+b.height())/2
    vertical = dy>=0 if source.view.sides.get(target.key)==0 else dx<0 and dy>dx
    if vertical:
        return curve(QPointF(a.center().x(),a.bottom() if delta.y()>0 else a.top()),
                     QPointF(b.center().x(),b.top() if delta.y()>0 else b.bottom()),True)
    return curve(QPointF(a.right() if delta.x()>0 else a.left(),a.center().y()),
                 QPointF(b.left() if delta.x()>0 else b.right(),b.center().y()))


import task_links
from branch_colors import PALETTE,automatic
import feedback


class Node(QGraphicsItem):
    def __init__(self,view,key):
        super().__init__()
        self.view,self.key = view,key
        self.rect = QRectF()
        self.signature = None
        self.link = QGraphicsPathItem()
        self.link.setZValue(-2)
        view.scene().addItem(self.link)
        view.scene().addItem(self)

    def bind(self,title,level,theme,badge,count,style,resources=None):
        cfg = self.view.cfg
        signature = (title,level,theme,badge,count,style,resources,cfg['size'],cfg['font'],cfg['simple'])
        if self.signature==signature:
            return
        self.signature = signature
        self.style = style
        self.title,self.level,self.theme,self.badge,self.count = title,level,theme,badge,count
        self.simple = level>=2 and cfg['simple']
        self.font = QFont(self.view.font())
        factor = cfg['size']/100
        self.font.setPixelSize(round((cfg['font']+(3,1,0)[min(level,2)])*factor))
        self.font.setBold(level<2 or style.get('bold',False))
        fm = QFontMetricsF(self.font)
        limit = round(188*factor)
        text = ' '.join(title.splitlines())
        if fm.horizontalAdvance(text)>limit:
            first = fm.elidedText(text,Qt.ElideRight,limit).rstrip('…')
            rest = fm.elidedText(text[len(first):],Qt.ElideRight,limit)
            self.label = first+'\n'+rest
        else:
            self.label = text
        lines = self.label.split('\n')
        width = max(fm.horizontalAdvance(s) for s in lines)+20*factor+(12 if level else 0)
        height = max(22,round(fm.height()*len(lines)+10*factor))
        self.prepareGeometryChange()
        self.resources = resources
        self.reserve = task_links.icon_width(resources)+4 if resources and not self.simple else 0
        width = round(width+self.reserve)
        self.rect = QRectF(-width/2,-height/2,width,height)
        self.icon = QRectF(width/2-self.reserve-4,-9,task_links.icon_width(resources),18).toRect()
        self.update()

    def boundingRect(self):
        return self.rect.adjusted(-1.8,-1.8,1.8,1.8)

    def controls(self):
        side = self.view.sides.get(self.key,1) or 1
        x = side*(self.rect.width()/2+12)
        result = {'child':QPointF(x,0)}
        if self.count:
            result['fold'] = QPointF(x,-20)
        if self.key!=self.view.root:
            result['peer'] = QPointF(x,20)
        return result

    def hit(self,pos):
        if self.rect.contains(pos):
            if self.reserve and self.view.detail() and self.icon.contains(pos.toPoint()):
                return 'resource'
            return 'body'

    def paint(self,p,option,widget=None):
        v,k,r = self.view,self.key,self.rect
        chosen = k==v.selected or k==v.match or k in v.multi
        hover = v.hover==k and v.drag is None and not v.moving
        fill,ink = self.theme
        dark = self.level==0
        p.setRenderHint(QPainter.Antialiasing)
        if not self.simple or chosen or hover:
            background = QColor('#175e56' if dark else fill)
            if self.level>1:
                background = QColor(ink)
                background.setAlpha(22 if self.level==2 else 12)
            p.setBrush(QColor(self.style['bg']) if self.style.get('bg') else background)
            p.setPen(QPen(QColor('#2674cd' if chosen else ink),2 if chosen else 1)
                     if chosen or hover or k in v.lineage and not dark else Qt.NoPen)
            p.drawRoundedRect(r,7,7)
        if hover:
            p.setPen(Qt.NoPen)
            p.setBrush(feedback.tint(58 if v.press is not None else int(28*v.hover_fade.currentValue())))
            p.drawRoundedRect(r,7,7)
            if v.hot_part=='resource':
                feedback.highlight(p,v.resource_area,v.pressing)
        if self.level and self.badge:
            color = '#c54842' if '逾期' in self.badge else flow.COLORS.get(self.badge.split('  ·  ')[0],ink)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(r.left()+11,0),3.3,3.3)
        p.setFont(self.font)
        p.setPen(QColor(self.style.get('fg','white' if dark else ink if self.level==1 else '#23384b')))
        p.drawText(r.adjusted(12 if self.level else 0,0,-self.reserve,0),Qt.AlignCenter,self.label)
        if self.reserve and v.detail():
            task_links.paint(p,self.icon,self.resources,dark)

    def paint_controls(self,p):
        v = self.view
        p.save()
        p.translate(self.pos())
        for name,center in self.controls().items():
            active = v.hot_part==name
            p.setBrush(QColor('#a4d6cb' if v.pressing else '#d4f1e9') if active else QColor('white'))
            p.setPen(QPen(QColor(self.theme[1]),1.3))
            p.drawEllipse(center,9,9)
            if name=='fold':
                step = QPointF(3*(v.sides.get(self.key) or 1),0) if self.key in v.closed else QPointF(0,3)
                side = QPointF(-step.y(),step.x())
                for offset in (side,-side):
                    p.drawLine(center-step+offset,center+step)
            else:
                if name=='peer':
                    p.drawLine(center+QPointF(-4,-4),center+QPointF(4,-4))
                    center += QPointF(0,2)
                p.drawLine(center+QPointF(-3.5,0),center+QPointF(3.5,0))
                p.drawLine(center+QPointF(0,-3.5),center+QPointF(0,3.5))
        p.restore()


class RootView(MapDrag,MapTools,QGraphicsView):
    def __init__(self,w):
        super().__init__()
        self.w = w
        self.setScene(QGraphicsScene(self))
        self.resource_drop = task_links.Drop(self,w.store,lambda pos:self.hit(self.mapToScene(pos))[0])
        self.setObjectName('rootView')
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setBackgroundBrush(QColor('#f7f9fc'))
        self.setRenderHints(QPainter.Antialiasing|QPainter.TextAntialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.init_drag()
        self.sides = {}
        self.previewing = False
        self.nodes = {}
        self.selected = self.hover = self.match = self.focus_id = None
        self.hot_part = None
        self.hot_path = set()
        self.pressing = False
        self.hover_fade = QVariantAnimation(self)
        self.hover_fade.setDuration(feedback.DURATION)
        self.hover_fade.setStartValue(.4)
        self.hover_fade.setEndValue(1.)
        self.hover_fade.valueChanged.connect(self.fade_frame)
        self.root = ROOT
        self.lineage = set()
        self.closed = set()
        self.drag = self.press = self.drop_hint = self.editor = self.draft = None
        self.generation = w.store.generation
        self.session = self.layout_version = self.structure = None
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.unfold_target)
        self.saver = QTimer(self)
        self.saver.setSingleShot(True)
        self.saver.timeout.connect(self.remember)
        self.controls = QWidget()
        bar = QHBoxLayout(self.controls)
        bar.setContentsMargins(12,5,10,5)
        self.controls.setObjectName('mapTools')
        self.controls.setStyleSheet('''
            QWidget#mapTools {background:white;border-top:1px solid #edf1f4}
            QLineEdit {border:1px solid #d8e1e7;border-radius:5px;padding:4px 9px}
            QLineEdit:focus {border-color:#207a68}
            QToolButton {color:#375065;font-size:13px}
        ''')
        self.crumb = QLabel()
        self.crumb.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        feedback.breadcrumb(self.crumb)
        self.crumb.linkActivated.connect(self.focus_branch)
        self.crumb.setStyleSheet('font-size:13px')
        bar.addWidget(self.crumb,1)
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜索任务 · 回车定位')
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(180)
        self.search.returnPressed.connect(self.find_next)
        self.search.textChanged.connect(self.reset_match)
        bar.addWidget(self.search)
        self.build_tools(bar)
        self.controls.hide()
        self.hide()

    def reset_match(self):
        self.match = None
        if self.crumb.text()=='未找到匹配任务':
            self.crumb.setText(self.breadcrumb)
        self.viewport().update()

    def task(self):
        return self.w.store.index.get(self.selected)

    def remember(self):
        if (self.session is None or self.generation!=self.w.store.generation
                or self.press is not None or self.previewing or self.draft):
            return
        center = self.mapToScene(self.viewport().width()//2,self.viewport().height()//2)
        prefs = dict(self.w.store.cfg.get('root_views',{}))
        prefs[self.session] = dict(scale=self.transform().m11(),center=[center.x(),center.y()],
                                   closed=sorted(self.closed),focus=self.focus_id,selected=self.selected,
                                   layout=self.cfg)
        self.w.store.settings(root_views=prefs,**({} if self.w.scope else {'root_active':True}))

    def leave(self):
        self.finish()
        self.cancel_drag()
        self.saver.stop()
        self.remember()
        self.session = None
        self.delay.stop()
        self.drag = self.press = self.drop_hint = None
        self.controls.hide()
        self.hide()

    def sync(self):
        session = self.w.view_key()
        changed = session!=self.session or self.generation!=self.w.store.generation
        if changed:
            self.remember()
            self.session = session
            self.generation = self.w.store.generation
            saved = self.w.store.cfg.get('root_views',{})
            prefs = saved.get(session,saved.get('sheet:'+self.w.sheet['name'],{}) if not self.w.scope else {})
            self.cfg = layout.settings(prefs.get('layout',{}))
            self.layout_back.clear()
            self.layout_forward.clear()
            self.multi.clear()
            self.closed = set(prefs.get('closed',[]))
            self.focus_id = prefs.get('focus')
            self.selected = prefs.get('selected')
            self.hover = None
            self.search.clear()
        if self.editor or self.press is not None:
            return
        if not changed and self.layout_version==(id(self.w.sheet),now()//60,self.draft):
            return
        if changed:
            self.structure = None
        self.layout_tree()
        if changed:
            if 'center' in prefs and 'layout' in prefs:
                self.zoom_to(prefs['scale'])
                self.centerOn(QPointF(*prefs['center']))
            else:
                width = max(abs(self.bounds.left()),abs(self.bounds.right()))*2
                height = max(abs(self.bounds.top()),abs(self.bounds.bottom()))*2
                scale = min(1.,self.viewport().width()/width,self.viewport().height()/height)
                self.zoom_to(prefs.get('scale',max(.65,scale)))
                self.home()

    def layout_tree(self,reflow=False):
        w = self.w
        rows = w.sheet['rows']
        tasks = w.store.index
        if self.focus_id not in w.tree.members:
            self.focus_id = None
        self.root = self.focus_id or w.scope or ROOT
        group = defaultdict(list)
        for t in rows:
            if t['title'] and t['id'] in w.tree.members:
                group[t.get('parent') or ROOT].append(t['id'])
        for keys in group.values():
            keys.sort(key=lambda k:tasks[k].get('pos',0))
        if not self.draft:
            shape = {k:tuple(children) for k,children in group.items()}
            if self.structure is not None and not self.focus_id:
                # 只有既有节点被移动或重排才重排自动布局，增删和改名尽量保留原位置。
                old = self.structure
                for parent in old.keys() & shape.keys():
                    keep = set(old[parent]).intersection(shape[parent])
                    if [k for k in old[parent] if k in keep]!=[k for k in shape[parent] if k in keep]:
                        reflow = True
                        break
                if old!=shape:
                    previous = {k:p for p,group_keys in old.items() for k in group_keys}
                    if any(k in previous and previous[k]!=p for p,children in shape.items() for k in children):
                        reflow = True
            self.structure = shape
        if self.draft:
            anchor,kind = self.draft
            if anchor not in tasks and anchor!=ROOT:
                self.draft = None
            else:
                parent = anchor if kind=='child' else tasks[anchor].get('parent') or ROOT
                siblings = group[parent]
                if kind=='child':
                    siblings.insert(0,DRAFT)
                elif kind=='above':
                    siblings[siblings.index(anchor)] = DRAFT
                    group[DRAFT] = [anchor]
                else:
                    siblings.insert(siblings.index(anchor)+1,DRAFT)
        self.group = group
        path = flow.path(tasks,tasks.get(self.focus_id))
        links = ['<a href="all">我的计划</a>']
        links.extend('<a href="'+escape(t['id'])+'">'+escape(t['title'])+'</a>'
                     for t in path if t['id'] in w.tree.members)
        self.breadcrumb = '  ›  '.join(links)
        self.crumb.setText(self.breadcrumb)
        self.crumb.setToolTip(self.breadcrumb)
        parents = {self.root:None}
        order = [(self.root,0,0)]
        themes = {}
        stamp = now()
        self.layout_version = id(w.sheet),stamp//60,self.draft
        self.resized = set()
        used = set(self.cfg['colors'].values())
        for k,level,color in order:
            if k not in self.nodes:
                self.nodes[k] = Node(self,k)
            node = self.nodes[k]
            t = tasks.get(k)
            title = t['title'] if t else '输入名称' if k==DRAFT else '我的计划'
            badges = []
            if t:
                badges.append(flow.state(t))
            if t and not flow.ended(t) and flow.time_state(t,stamp)=='已逾期':
                badges.append('已逾期')
            if group[k]:
                badges.append(f'{len(group[k])} 项')
            style = (t or {}).get('styles',{}).get('任务名称',{})
            if level==1:
                ink = self.cfg['colors'].get(k) or w.store.cfg.get('widget_tree',{}).get('branch_colors',{}).get(k)
                if not ink:
                    i = color
                    while i<color+12 and automatic(i) in used:
                        i += 1
                    ink = automatic(i)
                    used.add(ink)
                if k!=DRAFT:
                    self.cfg['colors'][k] = ink
                base = QColor(ink)
                themes[color] = (QColor(*[round(255*.83+n*.17) for n in base.getRgb()[:3]]).name(),ink)
            if node.signature and node.title!=title:
                self.resized.add(k)
            node.bind(title,level,themes.get(color,PALETTE[0]),'  ·  '.join(badges),len(group[k]),style,task_links.summary(self.w.store.index,t))
            if t:
                import state_ui
                tip = task_links.tip(task_links.res.visible(self.w.store.index,t))
                node.setToolTip('<qt>'+escape(title+'\n'+state_ui.description(t)+('\n'+tip if tip else '')).replace('\n','<br>')+'</qt>')
            if k not in self.closed:
                for i,child in enumerate(group[k]):
                    parents[child] = k
                    order.append((child,level+1,i if level==0 else color))
        for k in self.nodes.keys()-parents.keys():
            node = self.nodes.pop(k)
            self.scene().removeItem(node.link)
            self.scene().removeItem(node)
        self.hot_path.clear()
        self.hover = self.hot_part = None
        self.parents = parents
        if self.selected not in parents:
            self.selected = None
        self.highlight()
        self.multi.intersection_update(parents)
        self.place_nodes(reflow)
        if not self.draft and self.press is None:
            self.saver.start(240)

    def connect_nodes(self,keys=None):
        for k in self.parents if keys is None else keys:
            parent = self.parents[k]
            if parent is None:
                continue
            node,source = self.nodes[k],self.nodes[parent]
            path = connection(source,node)
            if path!=node.link.path():
                node.link.setPath(path)
            pen = (QPen(QColor(feedback.ACCENT),2.8) if k in self.hot_path else
                   QPen(QColor(node.theme[1] if k in self.lineage else '#bdcdd7'),2.4 if k in self.lineage else 1.45))
            if pen!=node.link.pen():
                node.link.setPen(pen)

    def highlight(self):
        self.lineage = set()
        k = self.selected
        while k in self.parents:
            self.lineage.add(k)
            k = self.parents[k]

    def select(self,key):
        old = self.lineage
        self.selected = key
        self.update_local_button()
        self.saver.start(250)
        self.highlight()
        self.connect_nodes(old ^ self.lineage)
        self.w.enable()
        self.viewport().update()

    def fit(self):
        self.zoom_to(min(1.5,self.viewport().width()/self.bounds.width(),self.viewport().height()/self.bounds.height()))
        self.centerOn(self.bounds.center())
        self.saver.start(250)

    def home(self):
        self.centerOn(self.nodes[self.root].pos())
        self.saver.start(250)

    def zoom_to(self,scale,pos=None):
        pos = self.viewport().rect().center() if pos is None else pos
        fixed = self.mapToScene(pos)
        scale = min(3,max(.04,scale))
        self.resetTransform()
        self.scale(scale,scale)
        self.centerOn(fixed+(self.mapToScene(self.viewport().rect().center())-self.mapToScene(pos)))
        self.w.percent.setText(f'{scale:.0%}')
        self.saver.start(250)

    def wheelEvent(self,e):
        if self.editor:
            self.finish()
        self.zoom_to(self.transform().m11()*pow(1.15,e.angleDelta().y()/120),e.position().toPoint())
        e.accept()

    def focus_branch(self,k):
        self.focus_id = None if k=='all' else k
        self.closed.discard(self.focus_id or self.w.scope or ROOT)
        self.layout_tree()
        self.home()

    def expand(self,n):
        todo = [(self.root,0 if self.root==ROOT else 1)]
        for k,d in todo:
            if not n or d<n:
                self.closed.discard(k)
            elif self.group[k]:
                self.closed.add(k)
            todo.extend((x,d+1) for x in self.group[k])
        self.layout_tree(reflow=True)
        self.saver.start(200)

    def toggle(self,k):
        self.closed.symmetric_difference_update([k])
        self.layout_tree(reflow=True)
        self.saver.start(200)

    def locate(self,k):
        if k not in self.w.tree.members:
            return
        chain = flow.path(self.w.store.index,self.w.store.index[k])
        if self.focus_id and self.focus_id not in [t['id'] for t in chain]:
            self.focus_id = None
        self.closed.discard(ROOT)
        for x in chain[:-1]:
            self.closed.discard(x['id'])
        self.layout_tree()
        self.select(k)
        self.centerOn(self.nodes[k])
        self.saver.start(200)

    def find_next(self):
        text = self.search.text().strip().casefold()
        if not text:
            return
        hits = [t['id'] for t in self.w.sheet['rows'] if t['id'] in self.w.tree.members and t['title'] and text in t['title'].casefold()]
        if not hits:
            self.crumb.setText('未找到匹配任务')
            return
        self.match = hits[(hits.index(self.match)+1)%len(hits)] if self.match in hits else hits[0]
        self.locate(self.match)

    def edit_node(self,t=None,kind=None):
        self.finish()
        self.setFocus()
        k = t['id'] if t else self.root
        if kind:
            if (not t and self.focus_id) or (k==self.focus_id and kind!='child'):
                self.focus_branch('all')
                if not t:
                    k = self.root
            if k in (ROOT,self.w.scope):
                kind = 'child'
            if kind=='child':
                self.closed.discard(k)
            self.draft = k,kind
            self.layout_tree()
            k = DRAFT
        self.select(k)
        node = self.nodes[k]
        self.ensureVisible(node,120,55)
        pt = self.mapFromScene(node.scenePos()+node.rect.center())
        field = self.editor = QLineEdit(self.viewport())
        field.setProperty('flowInput',True)
        field.setMaxLength(32767)
        field.setPlaceholderText('输入分类名称' if not t and not self.w.scope else '输入任务名称')
        field.setGeometry(max(3,min(pt.x()-108,self.viewport().width()-220)),max(2,min(pt.y()-18,self.viewport().height()-38)),216,36)
        if not kind:
            field.setText(t['title'])
        field.installEventFilter(self)
        field.editingFinished.connect(self.finish)
        field.show()
        field.setFocus()
        field.selectAll()

    def eventFilter(self,obj,e):
        if obj is getattr(self,"editor",None) and e.type()==QEvent.KeyPress and e.key() in (Qt.Key_Escape,Qt.Key_Return,Qt.Key_Enter):
            self.finish(e.key()==Qt.Key_Escape)
            return True
        return super().eventFilter(obj,e)

    def finish(self,cancel=False):
        field = self.editor
        if not field:
            return
        title = field.text().strip()
        self.editor = None
        field.hide()
        field.deleteLater()
        key = self.selected
        draft,self.draft = self.draft,None
        if draft:
            anchor,kind = draft
            key = anchor
        if title and not cancel:
            created = dict(new(),title=title)
            def change(s):
                if not draft:
                    flow.find(s['rows'],key)['title'] = title
                elif anchor==ROOT or anchor==self.w.scope:
                    if self.w.scope:
                        created['parent'] = self.w.scope
                    else:
                        created['category'] = True
                    s['rows'].append(created)
                else:
                    parent = flow.find(s['rows'],anchor)
                    if kind=='peer' and anchor in self.w.tree.categories:
                        created['category'] = True
                    flow.insert(s,parent,created,kind)
            if self.w.perform(lambda:self.w.store.change(change)) and draft:
                key = created['id']
        self.selected = key
        self.layout_version = None
        self.w.render()
        if key in self.nodes:
            self.ensureVisible(self.nodes[key],60,40)
        if not self.search.hasFocus():
            self.setFocus()
        self.w.enable()
        self.saver.start(200)

    def detail(self):
        return self.transform().m11()>=.55

    def hit(self,point):
        if self.hover in self.nodes and self.detail():
            node = self.nodes[self.hover]
            local = node.mapFromScene(point)
            for op,center in node.controls().items():
                if (local-center).manhattanLength()<12:
                    return node.key,op
        for item in self.scene().items(point):
            if isinstance(item,Node):
                op = item.hit(item.mapFromScene(point))
                if op:
                    return item.key,op
        return None,None

    def fade_frame(self,value):
        if self.hover in self.nodes:
            self.nodes[self.hover].update()

    def point_node(self,k,op,point=None):
        if k not in self.nodes:
            k = op = None
        if op=='resource':
            node = self.nodes[k]
            area,self.resource_tip = task_links.hover(
                self.w.store.index,self.w.store.index[k],node.icon,node.mapFromScene(point).toPoint())
            if (k,op)==(self.hover,self.hot_part) and area==self.resource_area:
                return
            self.resource_area = area
        if (k,op)==(self.hover,self.hot_part) and op!='resource':
            return
        QToolTip.hideText()
        if k!=self.hover and k is not None:
            self.hover_fade.stop()
            self.hover_fade.start()
        old = self.hot_path
        self.hot_path = set()
        parent = k
        while parent in self.parents:
            self.hot_path.add(parent)
            parent = self.parents[parent]
        self.connect_nodes((old ^ self.hot_path) & self.parents.keys())
        for key in (self.hover,k):
            if key in self.nodes:
                node = self.nodes[key]
                self.scene().update(node.sceneBoundingRect().adjusted(-28,-34,28,34))
        self.hover,self.hot_part = k,op

    def viewportEvent(self,event):
        if event.type()==QEvent.Leave and hasattr(self,'nodes'):
            self.point_node(None,None)
        if event.type()==QEvent.ToolTip:
            point = self.mapToScene(event.pos())
            k,op = self.hit(point)
            tip = '拖动画布 · Ctrl 拖动框选 · 滚轮缩放'
            if k in self.nodes:
                self.point_node(k,op,point)
                body = '我的计划' if k==ROOT else escape(self.nodes[k].title)+' · 双击或 F2 编辑'
                body += ' · 拖动移动 · Alt 关闭吸附'
                if k!=self.root:
                    body += ' · Shift 拖动调整所属或排序'
                if self.nodes[k].badge:
                    body += ' · '+self.nodes[k].badge
                tip = {'child':'新增下级任务（Tab）','peer':'新增同级任务',
                       'fold':'展开下级' if k in self.closed else '折叠下级',
                       'resource':getattr(self,'resource_tip','')}.get(op,body+' · 右键查看更多操作')
            if self.press is None:
                QToolTip.showText(event.globalPos(),tip,self.viewport())
            return True
        return super().viewportEvent(event)

    def mousePressEvent(self,e):
        self.finish()
        self.setFocus()
        pt = e.position().toPoint()
        k,op = self.hit(self.mapToScene(pt))
        if k not in self.multi or op!='body' or e.modifiers() & Qt.ShiftModifier:
            self.multi.clear()
        self.select(k)
        if e.button()!=Qt.LeftButton:
            return
        self.pressing = True
        self.point_node(k,op,self.mapToScene(pt))
        if k in self.nodes:
            self.nodes[k].update()
        if op=='resource':
            node = self.nodes[k]
            offset = node.mapFromScene(self.mapToScene(pt)).x()-node.icon.x()
            t = self.w.store.index[k]
            task_links.activate(self,self.w.store,k,offset,e.globalPosition().toPoint(),lambda:self.w.flow.details(t,t,4))
        elif op=='fold':
            self.toggle(k)
        elif op in ('child','peer'):
            self.edit_node(self.task(),op)
        else:
            self.begin_gesture(k,pt,e.modifiers())

    def mouseDoubleClickEvent(self,e):
        self.press = None
        k,op = self.hit(self.mapToScene(e.position().toPoint()))
        if op=='body' and k and e.button()==Qt.LeftButton:
            self.select(k)
            self.edit_node(self.task())

    def mouseMoveEvent(self,e):
        pos = e.position().toPoint()
        if self.press is not None:
            self.update_gesture(pos,e.modifiers())
            return
        point = self.mapToScene(pos)
        k,op = self.hit(point)
        if k is None and self.hover in self.nodes and self.detail():
            node = self.nodes[self.hover]
            local = node.mapFromScene(point)
            side = self.sides.get(self.hover) or 1
            if 0<side*local.x()-node.rect.width()/2<23 and abs(local.y())<30:
                k = self.hover
        self.point_node(k,op,point)
        self.setCursor(Qt.PointingHandCursor if op and op!='body' else Qt.OpenHandCursor)

    def drop_at(self,point):
        closest = None
        area = QRectF(point.x()-12,point.y()-41,24,82)
        for node in self.scene().items(area):
            if not isinstance(node,Node):
                continue
            k = node.key
            rect = node.rect.translated(node.pos())
            if not rect.left()-12<=point.x()<=rect.right()+12:
                continue
            vertical = self.sides[k]==0
            dist = abs(point.y()-rect.center().y())-rect.height()/2
            if dist>40 or (closest and dist>=closest[0]):
                continue
            delta = point.x()-rect.center().x() if vertical else point.y()-rect.center().y()
            size = rect.width() if vertical else rect.height()
            edge = 0 if abs(delta)<size*.26 or k==self.root else (-1 if delta<0 else 1)
            closest = dist,k,edge
        if closest:
            _,k,edge = closest
            ancestor = k
            while ancestor is not None:
                if ancestor==self.selected:
                    return None
                ancestor = self.parents[ancestor]
            return k,edge

    def unfold_target(self):
        if self.drag is not None and self.drop_hint and self.drop_hint[0] in self.closed:
            self.closed.discard(self.drop_hint[0])
            self.layout_tree()

    def drawForeground(self,p,rect):
        if self.drag is None:
            if self.hover in self.nodes and self.detail() and not self.moving and self.box is None:
                self.nodes[self.hover].paint_controls(p)
            if self.moving or self.box is not None:
                self.draw_gesture(p,rect)
            return
        p.save()
        if self.drop_hint:
            k,edge = self.drop_hint
            target = self.nodes[k]
            r = target.rect.translated(target.pos())
            p.setPen(QPen(QColor(feedback.ACCENT),2))
            p.setBrush(QColor(35,155,123,45))
            if edge:
                p.fillRect(r,feedback.tint(27))
                if self.sides[k]==0:
                    x = r.center().x()+edge*(r.width()/2+2)
                    p.drawLine(QPointF(x,r.top()),QPointF(x,r.bottom()))
                else:
                    y = r.center().y()+edge*(r.height()/2+2)
                    p.drawLine(QPointF(r.left(),y),QPointF(r.right(),y))
                target = self.nodes[self.parents[k]]
            else:
                p.drawRoundedRect(r,10,10)
            p.setPen(QPen(QColor('#168477'),1.6,Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            if self.sides[k]==0:
                p.drawPath(curve(target.pos()+QPointF(0,target.rect.height()/2),self.drag,True))
            else:
                side = 1 if self.drag.x()>target.pos().x() else -1
                p.drawPath(curve(target.pos()+QPointF(side*target.rect.width()/2,0),self.drag))
        node = self.nodes[self.selected]
        p.setOpacity(.58 if self.drop_hint else .32)
        p.translate(self.drag-node.rect.center())
        node.paint(p,None)
        p.restore()

    def mouseReleaseEvent(self,e):
        key,hint = self.selected,self.drop_hint
        self.commit_gesture()
        point = self.mapToScene(e.position().toPoint())
        k,op = self.hit(point)
        self.point_node(k,op,point)
        self.setCursor(Qt.PointingHandCursor if op and op!='body' else Qt.OpenHandCursor)
        if hint and key:
            self.multi.clear()
            k,edge = hint
            before = self.w.sheet
            if k==ROOT:
                ok = self.w.perform(lambda:self.w.tree.move(key,None))
            else:
                self.closed.discard(k)
                ok = self.w.perform(lambda:self.w.tree.drop(key,k,edge))
            if ok and before is not self.w.sheet and self.cfg['mode']==layout.FREE:
                self.reposition_branch(key,k,edge)
        self.viewport().update()

    def contextMenuEvent(self,e):
        self.finish()
        k,_ = self.hit(self.mapToScene(e.pos()))
        self.select(k)
        t = self.task()
        menu = QMenu(self)
        if t:
            task_links.add_menu(menu,self,self.w.store,t,lambda:self.w.flow.details(t,t,4))
        if t and k==self.w.scope:
            menu.addAction('新增子级',lambda:self.edit_node(t,'child'))
            menu.addAction('任务详情…',lambda:self.w.flow.details(t,t))
        elif t:
            menu.addAction('重命名',lambda:self.edit_node(t))
            menu.addAction('上移',lambda:self.w.perform(lambda:self.w.tree.step(t,-1)))
            menu.addAction('下移',lambda:self.w.perform(lambda:self.w.tree.step(t,1)))
            menu.addSeparator()
            menu.addAction(self.w.finish)
            self.w.flow.task_menu(menu,t)
            menu.addAction('删除任务',lambda:self.w.perform(lambda:self.w.delete_keys({k})))
        else:
            menu.addAction(self.w.add)
            menu.addAction('全部展开',lambda:self.expand(0))
            menu.addAction('全部折叠',lambda:self.expand(1))
            menu.addAction('适应窗口',self.fit)
        menu.exec(e.globalPos())
        menu.deleteLater()

    def event(self,e):
        if e.type()==QEvent.KeyPress and e.key()==Qt.Key_Tab and e.modifiers()==Qt.NoModifier and self.hasFocus():
            self.edit_node(self.task(),'child')
            return True
        return super().event(e)

    def keyPressEvent(self,e):
        t = self.task()
        key = e.key()
        if self.editor or not self.hasFocus():
            return super().keyPressEvent(e)
        if t and t['id']==self.w.scope and (key==Qt.Key_Delete or e.modifiers()==Qt.AltModifier):
            return
        if key==Qt.Key_Escape and self.press is not None:
            self.cancel_drag()
        elif self.press is not None:
            return
        elif e.modifiers()==Qt.ControlModifier and key in (Qt.Key_Z,Qt.Key_Y):
            self.w.perform(lambda:self.undo_canvas(key==Qt.Key_Y))
        elif e.modifiers()==Qt.AltModifier and key in (Qt.Key_Up,Qt.Key_Down) and t:
            self.w.perform(lambda:self.w.tree.step(t,-1 if key==Qt.Key_Up else 1))
        elif key in (Qt.Key_Enter,Qt.Key_Return):
            self.w.add_task()
        elif key==Qt.Key_F2 and t:
            self.edit_node(t)
        elif key==Qt.Key_Delete and t:
            self.w.perform(lambda:self.w.delete_keys({t['id']}))
        else:
            super().keyPressEvent(e)

