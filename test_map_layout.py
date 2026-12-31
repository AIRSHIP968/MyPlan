"""用临时工作簿和 Qt 真实鼠标事件验证树根坐标及结构操作。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from test_portable import session
from PySide6.QtCore import Qt,QPoint,QPointF,QEvent,QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QComboBox,QSpinBox,QCheckBox
from main import Controller,Table
from tasks import new
import portable
import map_layout as layout


class Layout(TestCase):
    def window(self,p):
        controller = Controller.__new__(Controller)
        controller.qt,controller.store = self.qt,p
        w = controller.main = Table(controller)
        w.resize(1100,680)
        w.show()
        self.qt.processEvents()
        w.show_map()
        self.qt.processEvents()
        self.v = w.canvas
        return w

    def close_window(self,w):
        w.canvas.leave()
        w.hide()
        w.deleteLater()
        self.qt.sendPostedEvents(w,QEvent.DeferredDelete)

    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])
        folder = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        book = session(self.root)
        self.p = p = book.__enter__()
        self.addCleanup(book.__exit__,None,None,None)
        rows = [dict(new(),title=name,state='正常执行') for name in
                ['甲','乙','分支','末级','同级','下级','很长的任务名称'*12]]
        self.keys = [t['id'] for t in rows]
        for i,j in [(2,0),(3,2),(4,0),(5,1),(6,1)]:
            rows[i]['parent'] = self.keys[j]
        p.change(lambda s:s['rows'].extend(rows))
        self.w = self.window(p)
        self.addCleanup(self.close_window,self.w)

    def point(self,k):
        return self.v.mapFromScene(self.v.nodes[k].pos())

    def drag(self,start,end,mod=Qt.NoModifier):
        v = self.v.viewport()
        QTest.mouseMove(v,start)
        QTest.mousePress(v,Qt.LeftButton,mod,start)
        QTest.mouseMove(v,end)
        QTest.mouseRelease(v,Qt.LeftButton,mod,end)
        self.qt.processEvents()

    def snapshot(self):
        return {k:n.pos() for k,n in self.v.nodes.items()}

    def test_move_and_recover(self):
        v,p = self.v,self.p
        a,b,x,y,z,*_ = self.keys
        original = deepcopy(p.book)
        before = self.snapshot()
        item = v.nodes[x]
        view = v.viewport()
        start = self.point(a)
        old_path = item.link.path()
        rev = p.rev
        QTest.mouseMove(view,start)
        QTest.mousePress(view,Qt.LeftButton,Qt.NoModifier,start)
        QTest.mouseMove(view,start+QPoint(18,63))
        QTest.qWait(310)
        self.assertEqual(rev,p.rev)
        self.assertNotEqual(old_path,item.link.path())
        QTest.mouseRelease(view,Qt.LeftButton,Qt.NoModifier,start+QPoint(18,63))
        self.assertEqual(p.rev,rev+1)
        self.assertIs(v.nodes[x],item)
        after = self.snapshot()
        for k in (a,x,y,z):
            self.assertEqual(after[k]-before[k],QPointF(18,63))
        self.assertEqual(after[b],before[b])
        self.assertEqual(v.cfg['mode'],layout.FREE)
        QTest.keyClick(v,Qt.Key_Z,Qt.ControlModifier)
        self.assertEqual(before,self.snapshot())
        QTest.keyClick(v,Qt.Key_Y,Qt.ControlModifier)
        self.assertEqual(after,self.snapshot())
        v.toggle(x)
        self.drag(self.point(x),self.point(x)+QPoint(39,28))
        v.toggle(x)
        self.assertEqual(v.nodes[y].pos()-after[y],v.nodes[x].pos()-after[x])
        self.assertEqual(after[a],v.nodes[a].pos())
        self.assertEqual(p.book,original)
        self.assertEqual(v.nodes[x].pos()-v.nodes[y].pos(),after[x]-after[y])
        v.zoom_to(1.23)
        v.centerOn(v.nodes[b])
        v.toggle(x)
        v.remember()
        saved = deepcopy(v.cfg)
        screen = self.point(b)
        target = self.root/'导出.xlsx'
        p.export(target)
        self.assertTrue(p.flush(),p.error)
        with session(self.root/'clean') as copy:
            copy.import_book(copy.preview(target))
            w = self.window(copy)
            try:
                self.assertEqual(saved,w.canvas.cfg)
                self.assertAlmostEqual(w.canvas.transform().m11(),1.23)
                self.assertLess((self.point(b)-screen).manhattanLength(),5)
                self.assertNotIn(y,w.canvas.nodes)
                w.canvas.toggle(x)
                self.assertEqual(self.snapshot()[y],QPointF(*saved['positions'][y][:2]))
            finally:
                self.close_window(w)
        with session(self.root/'clean') as restored:
            self.assertEqual(restored.cfg['root_views'][self.w.view_key()]['layout'],saved)

    def test_modes_and_groups(self):
        a,b,x,y,z,*_ = self.keys
        v = self.v
        self.assertEqual(v.cfg['mode'],layout.BOTH)
        self.assertLess(v.nodes[a].x()*v.nodes[b].x(),0)
        self.assertEqual(len(v.nodes[self.keys[-1]].label.splitlines()),2)
        for name in layout.MODES[:4]:
            v.mode.setCurrentText(name)
            for k,node in v.nodes.items():
                for j,other in v.nodes.items():
                    if j!=k:
                        self.assertFalse(node.sceneBoundingRect().intersects(other.sceneBoundingRect()))
                if k:
                    delta = node.pos()-v.nodes[v.parents[k]].pos()
                    if name==layout.DOWN:
                        self.assertGreater(delta.y(),0)
                    if name==layout.RIGHT:
                        self.assertGreater(delta.x(),0)
                    if name==layout.LEFT:
                        self.assertLess(delta.x(),0)
        v.set_mode(layout.BOTH)
        before = self.snapshot()
        self.drag(self.point(''),self.point('')+QPoint(43,29))
        for k,pt in self.snapshot().items():
            self.assertEqual(pt-before[k],QPointF(43,29))
        side = v.sides[a]
        self.drag(self.point(a),self.point('')+QPoint(-side*160,150))
        self.assertEqual(v.sides[a],-side)
        self.assertLess((v.nodes[x].x()-v.nodes[a].x())*side,0)
        moved = self.snapshot()
        v.set_mode(layout.DOWN)
        v.set_mode(layout.FREE)
        self.assertEqual(self.snapshot(),moved)
        self.drag(self.point(y),self.point(y)+QPoint(0,48))
        before = self.snapshot()
        v.select(a)
        v.organize(True)
        for k in (a,b,'',self.keys[-1]):
            self.assertEqual(before[k],v.nodes[k].pos())
        self.assertNotEqual(before[y],v.nodes[y].pos())
        v.undo_canvas()
        self.assertEqual(self.snapshot(),before)
        v.organize()
        v.undo_canvas()
        self.assertEqual(self.snapshot(),before)

    def test_box_snap_zoom(self):
        a,b,x,y,z,*_ = self.keys
        v = self.v
        v.set_mode(layout.RIGHT)
        before = self.snapshot()
        rect = v.nodes[x].sceneBoundingRect().united(v.nodes[y].sceneBoundingRect())
        self.drag(v.mapFromScene(rect.topLeft())-QPoint(4,2),v.mapFromScene(rect.bottomRight())+QPoint(4,2),Qt.ControlModifier)
        self.assertTrue({x,y}.issubset(v.multi))
        self.drag(self.point(x),self.point(x)+QPoint(17,70))
        self.assertEqual(v.nodes[x].pos()-before[x],v.nodes[y].pos()-before[y])
        self.assertEqual(v.nodes[a].pos(),before[a])
        self.assertNotEqual(v.nodes[x].pos(),before[x])
        pt = QPoint(350,214)
        anchor = v.mapToScene(pt)
        v.zoom_to(1.5,pt)
        self.assertLess((anchor-v.mapToScene(pt)).manhattanLength(),2)
        v.zoom_to(1)
        v.home()
        start = self.point(y)
        QTest.mousePress(v.viewport(),Qt.LeftButton,Qt.NoModifier,start)
        end = QPoint(start.x()+25,self.point(a).y()+3)
        v.update_gesture(end,Qt.NoModifier)
        self.assertTrue(v.guides)
        v.update_gesture(end,Qt.AltModifier)
        self.assertFalse(v.guides)
        v.update_gesture(self.point(a),Qt.AltModifier)
        self.assertTrue(v.overlap)
        v.cancel_drag()
        QTest.mouseRelease(v.viewport(),Qt.LeftButton,Qt.NoModifier,start)

    def test_edge_and_structure(self):
        a,b,x,y,z,child,long_name = self.keys
        v,p = self.v,self.p
        v.set_mode(layout.RIGHT)
        v.set_mode(layout.FREE)
        view = v.viewport()
        start = self.point(y)
        center = v.mapToScene(view.rect().center())
        QTest.mousePress(view,Qt.LeftButton,Qt.NoModifier,start)
        QTest.mouseMove(view,QPoint(view.width()-4,start.y()))
        QTest.qWait(85)
        self.assertGreater(v.mapToScene(view.rect().center()).x(),center.x())
        QTest.keyClick(v,Qt.Key_Escape)
        QTest.mouseRelease(view,Qt.LeftButton,Qt.NoModifier,start)
        self.assertFalse(v.edge_timer.isActive())
        v.home()
        run = p.index[z]['run']
        self.drag(self.point(z),self.point(x)-QPoint(0,int(v.nodes[x].rect.height()/2)-1),Qt.ShiftModifier)
        self.assertLess(p.index[z]['pos'],p.index[x]['pos'])
        self.assertEqual(p.index[z]['run'],run)
        self.drag(self.point(x),self.point(b),Qt.ShiftModifier)
        self.assertEqual(p.index[x].get('parent'),b)
        self.assertEqual(p.index[y].get('parent'),x)
        self.assertEqual(v.parents[x],b)
        self.assertFalse(v.nodes[x].sceneBoundingRect().intersects(v.nodes[b].sceneBoundingRect()))
        before = self.snapshot()
        v.edit_node(p.index[b],'child')
        v.editor.setText('新子任务')
        QTest.keyClick(v.editor,Qt.Key_Return)
        for key,pt in before.items():
            self.assertEqual(v.nodes[key].pos(),pt)
            self.assertFalse(v.nodes[key].sceneBoundingRect().intersects(v.nodes[v.selected].sceneBoundingRect()))

    def test_config(self):
        v = self.v
        checked = []
        def preview():
            dlg = self.qt.activeModalWidget()
            dlg.findChild(QComboBox).setCurrentText('标准')
            dlg.findChildren(QSpinBox)[1].setValue(17)
            dlg.findChild(QCheckBox).setChecked(True)
            checked.append((v.cfg['density'],v.cfg['font'],v.nodes[self.keys[2]].simple))
            dlg.accept()
        QTimer.singleShot(10,preview)
        v.configure()
        self.assertEqual(checked,[('标准',17,True)])
        v.undo_canvas()
        self.assertEqual(v.cfg['density'],'紧凑')
        for invalid in [{'mode':'未知'},{'positions':{'a':[1,2,3,True]}},
                        {'positions':{'a':[float('nan'),2,1,False]}},{'font':False}]:
            with self.assertRaises(ValueError):
                portable.check_config({'root_views':{'sheet:test':{'layout':invalid}}})
