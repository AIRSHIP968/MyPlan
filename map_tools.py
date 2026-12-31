"""树根画布的工具栏、会话撤销及可见区域排布。"""
from copy import deepcopy
from PySide6.QtCore import Qt,QPointF,QRectF,QSignalBlocker
from PySide6.QtWidgets import (QToolButton,QComboBox,QMenu,QDialog,QFormLayout,
                               QSpinBox,QCheckBox,QPushButton,QLabel,QHBoxLayout)
import map_layout as layout


class MapTools:
    def build_tools(self,bar):
        self.cfg = layout.settings({})
        self.layout_back,self.layout_forward = [],[]
        self.mode = QComboBox()
        self.mode.addItems(layout.MODES)
        self.mode.setToolTip('选择布局 · 拖动节点自动进入自由布局')
        self.mode.currentTextChanged.connect(self.set_mode)
        self.mode.setFocusPolicy(Qt.NoFocus)
        bar.addWidget(self.mode)
        def button(title,call,tip=None):
            b = QToolButton()
            b.setFocusPolicy(Qt.NoFocus)
            b.setText(title)
            b.setToolTip(tip or title)
            b.clicked.connect(lambda checked=False:call())
            bar.addWidget(b)
            return b
        button('整理全部',self.organize,'整理全部节点（Ctrl+Z 可撤销）')
        self.local_button = button('整理分支',lambda:self.organize(True),'只整理选中节点的下级')
        self.local_button.setProperty('unavailable','请先选中有可见下级的节点')
        button('适应',self.fit,'适应窗口')
        button('定位根',self.home,'定位根节点')
        button('100%',lambda:self.zoom_to(1.),'恢复 100% 缩放')
        fold = button('收展',lambda:None)
        menu = QMenu(fold)
        menu.addAction('全部展开',lambda:self.expand(0))
        menu.addAction('全部折叠',lambda:self.expand(1))
        fold.setMenu(menu)
        fold.setPopupMode(QToolButton.InstantPopup)
        button('视图设置',self.configure,'布局密度、节点尺寸、间距和简洁模式')

    def configure(self):
        self.finish()
        previous = deepcopy(self.cfg)
        dlg = QDialog(self)
        dlg.setWindowTitle('树根视图设置 · 即时预览')
        form = QFormLayout(dlg)
        density = QComboBox()
        density.addItems(list(layout.DENSITIES))
        density.setCurrentText(self.cfg['density'])
        form.addRow('布局密度',density)
        fields = {}
        def preview():
            self.cfg.update({k:w.value() for k,w in fields.items()})
            self.cfg['density'] = density.currentText()
            self.cfg['simple'] = simple.isChecked()
            if self.cfg['mode']==layout.FREE:
                self.preview_spacing(previous)
            self.layout_tree(reflow=True)
        for key,label,lo,hi in layout.FIELDS:
            box = fields[key] = QSpinBox()
            box.setRange(lo,hi)
            box.setValue(self.cfg[key])
            box.setSuffix(' %' if key=='size' else ' px')
            box.valueChanged.connect(preview)
            form.addRow(label,box)
        def apply_density(name):
            for k,value in layout.preset(name).items():
                with QSignalBlocker(fields[k]):
                    fields[k].setValue(value)
            preview()
        density.currentTextChanged.connect(apply_density)
        simple = QCheckBox('简洁模式 · 下级仅显示文字和状态点')
        simple.setChecked(self.cfg['simple'])
        simple.toggled.connect(preview)
        form.addRow(simple)
        form.addRow(QLabel('自由布局按原位置比例调整间距，可取消或撤销。'))
        row = QHBoxLayout()
        for title,call in [('取消',dlg.reject),('完成',dlg.accept)]:
            b = QPushButton(title)
            b.clicked.connect(call)
            row.addWidget(b)
        form.addRow(row)
        self.saver.stop()
        self.previewing = True
        dlg.adjustSize()
        dlg.move(self.mapToGlobal(self.rect().topRight())-dlg.rect().topRight())
        accepted = dlg.exec()
        self.previewing = False
        if accepted:
            self.record_layout(previous)
        else:
            self.cfg = previous
            self.layout_tree()
        self.setFocus()
        self.saver.start(200)

    def preview_spacing(self,previous):
        # 以打开面板时的坐标为基准，不在连续预览中累积误差。
        points = previous['positions']
        if self.root not in points:
            return
        x0,y0 = points[self.root][:2]
        def pitch(cfg):
            factor = cfg['font']/13*cfg['size']/100
            if self.sides[self.root]==0:
                return 82*factor+cfg['horizontal']+cfg['branch']/2,26*factor+layout.gap(cfg,True)
            return 82*factor+layout.gap(cfg,False),26*factor+cfg['vertical']+cfg['branch']/2
        x,y = pitch(self.cfg)
        a,b = pitch(previous)
        todo = [self.root]
        for k in todo:
            todo.extend(self.group[k])
            if k in points:
                px,py = points[k][:2]
                self.cfg['positions'][k][:2] = [x0+(px-x0)*(x/a),y0+(py-y0)*(y/b)]

    def marker(self):
        history = self.w.store.history
        return id(history[-1]) if history else None

    def can_layout_undo(self,redo=False):
        stack = self.layout_forward if redo else self.layout_back
        return bool(stack and stack[-1][0]==self.marker())

    def record_layout(self,previous):
        if previous!=self.cfg:
            self.layout_back.append((self.marker(),previous))
            del self.layout_back[:-24]
            self.layout_forward.clear()
            self.w.enable()
        self.remember()

    def undo_canvas(self,redo=False):
        if not self.can_layout_undo(redo):
            self.w.store.undo(redo)
            return
        src,dst = self.layout_back,self.layout_forward
        if redo:
            src,dst = dst,src
        dst.append((self.marker(),self.cfg))
        _,self.cfg = src.pop()
        self.layout_tree()
        self.remember()

    def set_mode(self,name):
        if self.cfg['mode']==name:
            return
        previous = deepcopy(self.cfg)
        if name==layout.FREE and not self.cfg['positions']:
            self.cfg['positions'] = deepcopy(self.cfg['automatic'])
        self.cfg['mode'] = name
        self.layout_tree(reflow=True)
        self.home()
        self.record_layout(previous)
        self.setFocus()

    def to_free(self):
        if self.cfg['mode']!=layout.FREE:
            self.cfg['positions'].update(deepcopy(self.cfg['automatic']))
            self.cfg['mode'] = layout.FREE
        with QSignalBlocker(self.mode):
            self.mode.setCurrentText(layout.FREE)

    def update_bounds(self):
        bounds = QRectF()
        for node in self.nodes.values():
            bounds = bounds.united(node.rect.translated(node.pos()))
        self.bounds = bounds.adjusted(-24,-24,24,24)
        self.setSceneRect(self.bounds.adjusted(-100000,-100000,100000,100000))

    def organize(self,local=False):
        if local and self.selected not in self.nodes:
            return
        previous = deepcopy(self.cfg)
        origin = self.nodes[self.root].pos()
        if local and self.selected!=self.root:
            self.to_free()
            root = self.selected
            side = self.sides[root]
            target,directions = layout.arrange(self.nodes,self.parents,root,self.cfg,side)
            anchor = self.nodes[root].pos()
            fixed = [node.rect.translated(node.pos()) for k,node in self.nodes.items() if k not in target]
            for k,pt in target.items():
                if k==root:
                    continue
                node = self.nodes[k]
                end = self.vacant(node,pt+anchor,fixed,side)
                fixed.append(node.rect.translated(end))
                self.cfg['positions'][k] = [end.x(),end.y(),directions[k],True]
        else:
            poses = self.cfg[self.position_key()]
            for key in self.nodes:
                poses.pop(key,None)
        self.layout_tree(reflow=True)
        if (not local or self.selected==self.root) and not origin.isNull():
            saved = self.cfg[self.position_key()]
            for k,node in self.nodes.items():
                node.setPos(node.pos()+origin)
                saved[k][:2] = [node.x(),node.y()]
            self.update_bounds()
            self.connect_nodes()
        self.record_layout(previous)
        self.setFocus()

    def reposition_branch(self,key,target,edge):
        if key not in self.nodes:
            return
        todo = [key]
        for k in todo:
            self.cfg['positions'].pop(k,None)
            todo.extend(self.group[k])
        if edge and target in self.nodes:
            node = self.nodes[key]
            sibling = self.nodes[target]
            side = self.sides[target]
            if side:
                gap = (node.rect.height()+sibling.rect.height())/2+self.cfg['vertical']
                step = QPointF(0,edge*gap)
            else:
                gap = (node.rect.width()+sibling.rect.width())/2+self.cfg['horizontal']
                step = QPointF(edge*gap,0)
            pt = sibling.pos()+step
            exclude = set(todo)
            fixed = [n.rect.translated(n.pos()) for k,n in self.nodes.items() if k not in exclude]
            while any(node.rect.translated(pt).intersects(r) for r in fixed):
                pt += step
            self.cfg['positions'][key] = [pt.x(),pt.y(),side,True]
        self.layout_tree()

    def position_key(self):
        return 'positions' if self.cfg['mode']==layout.FREE else 'automatic'

    def vacant(self,node,point,occupied,side):
        rect = node.rect.translated(point)
        space = self.cfg['vertical' if side else 'horizontal']
        step = (rect.height() if side else rect.width())+space
        # 沿同级方向交替搜索，避开已有手动布局。
        i = 0
        while True:
            offset = ((i+1)//2)*step*(1 if i%2 else -1)
            at = point+(QPointF(0,offset) if side else QPointF(offset,0))
            area = node.rect.translated(at).adjusted(-2,-2,2,2)
            if not any(area.intersects(r) for r in occupied):
                return at
            i += 1

    def place_nodes(self,reflow):
        cfg = self.cfg
        root = self.root
        free = cfg['mode']==layout.FREE
        saved = cfg[self.position_key()]
        auto,sides = layout.arrange(self.nodes,self.parents,root,cfg)
        if reflow and not free:
            for key in self.nodes:
                saved.pop(key,None)
        # 聚焦时复用已有坐标，不覆盖未显示的分支。
        offset = QPointF(*saved[root][:2]) if root in saved else QPointF()
        occupied = []
        pending = []
        for k,parent in self.parents.items():
            node = self.nodes[k]
            node.link.setVisible(parent is not None)
            if k in saved:
                x,y,s,_ = saved[k]
                node.setPos(x,y)
                sides[k] = s
                occupied.append(node.rect.translated(node.pos()))
            else:
                pending.append(k)
        if self.resized and not reflow:
            for k in self.resized:
                if k==root or k not in saved or saved[k][3]:
                    continue
                node = self.nodes[k]
                occupied.remove(node.rect.translated(node.pos()))
                at = self.vacant(node,node.pos(),occupied,sides[k])
                node.setPos(at)
                saved[k][:2] = [at.x(),at.y()]
                occupied.append(node.rect.translated(at))
        incremental = bool(occupied)
        loads = {-1:0,1:0}
        if incremental:
            for k,parent in self.parents.items():
                if k in saved and k!=root and sides[k]:
                    loads[sides[k]] += self.nodes[k].rect.height()+cfg['vertical']
        for k in pending:
            node = self.nodes[k]
            parent = self.parents[k]
            pt = auto[k]+offset
            if incremental and parent is not None:
                a = self.nodes[parent]
                if parent==root and cfg['mode'] in (layout.BOTH,layout.FREE):
                    side = 1 if loads[1]<=loads[-1] else -1
                    if sides[root]==0:
                        side = 0
                    if side:
                        loads[side] += node.rect.height()+cfg['branch']
                else:
                    side = sides[k] if parent==root else sides[parent]
                sides[k] = side
                gap = layout.gap(cfg,not side)
                if side:
                    pt = a.pos()+QPointF(side*((a.rect.width()+node.rect.width())/2+gap),0)
                else:
                    pt = a.pos()+QPointF(0,(a.rect.height()+node.rect.height())/2+gap)
                pt = self.vacant(node,pt,occupied,side)
                occupied.append(node.rect.translated(pt))
            node.setPos(pt)
            if k!='@draft':
                saved[k] = [pt.x(),pt.y(),sides[k],False]
        self.sides = sides
        with QSignalBlocker(self.mode):
            self.mode.setCurrentText(cfg['mode'])
        self.update_bounds()
        self.connect_nodes()
        self.update_local_button()
        self.w.enable()
        self.viewport().update()

    def update_local_button(self):
        self.local_button.setEnabled(self.selected in self.nodes and bool(self.group[self.selected])
                                     and self.selected not in self.closed)
