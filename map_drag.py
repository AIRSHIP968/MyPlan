"""树根画布手势。普通移动仅更新图元，松开才提交逻辑坐标。"""
from bisect import bisect_left
from copy import deepcopy
from PySide6.QtCore import Qt,QTimer,QPointF,QRectF
from PySide6.QtGui import QColor,QPen
from PySide6.QtWidgets import QApplication
import feedback


class MapDrag:
    def init_drag(self):
        self.multi = set()
        self.moving = {}
        self.box = self.gesture = None
        self.guides = []
        self.overlap = False
        self.edge_timer = QTimer(self)
        self.edge_timer.setInterval(24)
        self.edge_timer.timeout.connect(self.scroll_edge)

    def begin_gesture(self,k,pt,mods):
        self.press = self.pointer = pt
        self.start_point = self.mapToScene(pt)
        self.start_center = self.mapToScene(self.viewport().width()//2,self.viewport().height()//2)
        self.saver.stop()
        if k is None:
            self.gesture = 'box' if mods & (Qt.ControlModifier|Qt.ShiftModifier) else 'pan'
        elif mods & Qt.ShiftModifier:
            self.gesture = 'structure' if k!=self.root else 'blocked'
        else:
            self.gesture = 'move'
        self.setCursor(Qt.CrossCursor if self.gesture=='box' else
                       Qt.ForbiddenCursor if self.gesture=='blocked' else Qt.ClosedHandCursor)

    def start_move(self):
        self.original_cfg = deepcopy(self.cfg)
        self.point_node(None,None)
        records = self.cfg[self.position_key()]
        self.moving = {}
        self.owners = {}
        # 遍历时从多选中最上层的节点开始，折叠的后代也随分支移动。
        chosen = self.multi|{self.selected}
        todo = [(self.root,None)]
        for k,owner in todo:
            if owner is None and k in chosen:
                owner = k
            if owner is not None:
                self.owners[k] = owner
                if k in self.nodes:
                    self.moving[k] = self.nodes[k].pos()
                elif k in records:
                    self.moving[k] = QPointF(*records[k][:2])
            todo.extend((child,owner) for child in self.group[k])
        self.branch_roots = set(self.owners.values())
        self.live = self.moving.keys() & self.nodes.keys()
        fixed = [node.pos() for k,node in self.nodes.items() if k not in self.live]
        self.axes = sorted(p.x() for p in fixed),sorted(p.y() for p in fixed)
        self.original_sides = dict(self.sides)
        self.edge_timer.start()

    def scroll_edge(self):
        if self.press is None:
            self.edge_timer.stop()
            return
        def amount(v,size):
            return max(-18,min(18,v-32 if v<32 else max(0,v-size+32)))
        dx = amount(self.pointer.x(),self.viewport().width())
        dy = amount(self.pointer.y(),self.viewport().height())
        if dx or dy:
            center = self.mapToScene(self.viewport().width()//2,self.viewport().height()//2)
            self.centerOn(center+QPointF(dx,dy)/self.transform().m11())
            self.update_gesture(self.pointer,QApplication.keyboardModifiers())

    def align(self,delta):
        target = self.moving[self.selected]+delta
        for axis,values in enumerate(self.axes):
            if not values:
                continue
            v = target.y() if axis else target.x()
            i = bisect_left(values,v)
            snap = min(values[max(0,i-1):i+1],key=lambda n:abs(n-v))
            if abs(snap-v)*self.transform().m11()<=5:
                self.guides.append((axis,snap))
                if axis:
                    target.setY(snap)
                else:
                    target.setX(snap)
        return target-self.moving[self.selected]

    def move_point(self,k):
        point = self.moving[k]+self.delta
        owner = self.owners[k]
        if owner in self.flipped:
            point.setX(2*(self.moving[owner].x()+self.delta.x())-point.x())
        return point

    def update_gesture(self,pos,mods):
        self.pointer = pos
        point = self.mapToScene(pos)
        if self.gesture=='pan':
            self.centerOn(self.start_center-QPointF(pos-self.press)/self.transform().m11())
            return
        if self.gesture=='blocked':
            return
        if not self.moving and self.drag is None and (pos-self.press).manhattanLength()<QApplication.startDragDistance():
            return
        if self.gesture=='box':
            self.box = QRectF(self.start_point,point).normalized()
            self.multi = {item.key for item in self.scene().items(self.box) if hasattr(item,'key')
                          and self.box.intersects(item.rect.translated(item.pos()))}
        elif self.gesture=='structure':
            if not self.edge_timer.isActive():
                self.edge_timer.start()
            self.drag = point
            hint = self.drop_at(point)
            self.setCursor(Qt.ClosedHandCursor if hint else Qt.ForbiddenCursor)
            if hint!=self.drop_hint:
                self.delay.stop()
                if hint and hint[1]==0 and hint[0] in self.closed:
                    self.delay.start(550)
            self.drop_hint = hint
        elif self.gesture=='move':
            if not self.moving:
                self.start_move()
            old_guides = self.guides
            self.guides = []
            delta = point-self.start_point
            self.delta = delta if mods & Qt.AltModifier else self.align(delta)
            self.flipped = set()
            center = self.nodes[self.root].pos().x()
            for k in self.branch_roots:
                if self.parents[k]==self.root and self.original_sides[k]:
                    direction = 1 if self.moving[k].x()+self.delta.x()>=center else -1
                    if direction!=self.original_sides[k]:
                        self.flipped.add(k)
            for k in self.live:
                self.nodes[k].setPos(self.move_point(k))
                self.sides[k] = self.original_sides[k]*(-1 if self.owners[k] in self.flipped else 1)
            self.connect_nodes(self.live)
            was_over = self.overlap
            self.overlap = len(self.live)<len(self.nodes) and any(self.collides(k) for k in self.live)
            if was_over or self.overlap:
                self.viewport().update(0,self.viewport().height()-45,205,45)
            for axis,n in old_guides+self.guides:
                at = self.mapFromScene(QPointF(n,n))
                if axis:
                    self.viewport().update(0,at.y()-2,self.viewport().width(),5)
                else:
                    self.viewport().update(at.x()-2,0,5,self.viewport().height())
            return
        self.viewport().update()

    def collides(self,k):
        node = self.nodes[k]
        rect = node.rect.translated(node.pos())
        return any(hasattr(item,'key') and item.key not in self.live
                   and rect.intersects(item.rect.translated(item.pos())) for item in self.scene().items(rect))

    def draw_gesture(self,p,rect):
        p.save()
        pen = QPen(QColor('#429b92'),1,Qt.DashLine)
        pen.setCosmetic(True)
        p.setPen(pen)
        if self.box is not None:
            p.setBrush(feedback.tint(24))
            p.drawRect(self.box)
        for axis,n in self.guides:
            if axis:
                p.drawLine(QPointF(rect.left(),n),QPointF(rect.right(),n))
            else:
                p.drawLine(QPointF(n,rect.top()),QPointF(n,rect.bottom()))
        if self.overlap:
            p.resetTransform()
            p.setPen(QColor('#915728'))
            p.setBrush(QColor('#fff3de'))
            hint = QRectF(12,self.viewport().height()-42,184,30)
            p.drawRoundedRect(hint,6,6)
            p.drawText(hint,Qt.AlignCenter,'节点重叠 · 可继续移动')
        p.restore()

    def clear_gesture(self):
        self.delay.stop()
        self.edge_timer.stop()
        self.pressing = self.overlap = False
        self.guides.clear()
        self.moving = {}
        self.gesture = self.box = self.press = self.drag = self.drop_hint = None

    def cancel_drag(self):
        if self.moving:
            for k in self.live:
                self.nodes[k].setPos(self.moving[k])
            self.sides = self.original_sides
            self.connect_nodes(self.live)
        self.clear_gesture()
        self.unsetCursor()
        self.viewport().update()

    def commit_gesture(self):
        if self.moving:
            self.to_free()
            saved = self.cfg['positions']
            for k in self.moving:
                pt = self.move_point(k)
                side = self.sides[k] if k in self.live else saved[k][2]*(-1 if self.owners[k] in self.flipped else 1)
                saved[k] = [pt.x(),pt.y(),side,True]
            self.update_bounds()
            self.clear_gesture()
            self.record_layout(self.original_cfg)
        else:
            if self.box is not None and self.multi:
                self.select(next(k for k in self.parents if k in self.multi))
            self.clear_gesture()
            self.saver.start(220)
