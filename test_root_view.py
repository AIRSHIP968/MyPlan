"""验证按选择新增、列菜单与树根画布，使用隔离工作簿。"""
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PySide6.QtCore import Qt,QTimer,QPoint
from PySide6.QtWidgets import QApplication,QToolBar,QLineEdit
from PySide6.QtTest import QTest
from main import Controller,Table,Plan
from tasks import new
from workbook import read


class RootViewUI(unittest.TestCase):
    def test_canvas_and_table(self):
        qt = QApplication.instance() or QApplication([])
        def pump():
            for _ in range(5):
                qt.processEvents()

        def click(window,action):
            button = window.findChild(QToolBar).widgetForAction(action)
            self.assertTrue(button.isVisible() and button.isEnabled())
            QTest.mouseClick(button,Qt.LeftButton)
            pump()

        with TemporaryDirectory(dir=Path.cwd()) as root:
            p = Plan(root)
            try:
                a,b = [dict(new(),title=name) for name in ('甲','乙')]
                p.change(lambda s:s['rows'].extend([a,b]))
                controller = Controller.__new__(Controller)
                controller.qt,controller.store = qt,p
                w = controller.main = Table(controller)
                p.changed = lambda:QTimer.singleShot(0,w.render)
                w.show()
                pump()
                def submit(action,title):
                    click(w,action)
                    field=qt.focusWidget()
                    self.assertIsInstance(field,QLineEdit)
                    field.setText(title)
                    QTest.keyClick(field,Qt.Key_Return)
                    pump()
                    return next(k for k,t in p.index.items() if t['title']==title)
                self.assertIsNone(w.current())
                cat=submit(w.add,'新分类')
                self.assertTrue(p.index[cat]['category'])
                w.tree.select(cat)
                one=submit(w.sub,'子级一')
                self.assertEqual(p.index[one]['parent'],cat)
                w.tree.select(one)
                two=submit(w.add,'子级二')
                self.assertEqual(p.index[two]['parent'],cat)
                self.assertIsNone(p.index[two]['a'])
                self.assertIsNone(p.index[two]['b'])
                w.grid.clearSelection()
                click(w,w.tree.buttons[1])
                other=submit(w.add,'另一个分类')
                self.assertTrue(p.index[other]['category'])
                self.assertTrue(w.tree.flat)
                w.grid.clearSelection()
                click(w,w.tree.map_button)
                v=w.canvas
                def pos(k,part=None):
                    node = v.nodes[k]
                    return v.mapFromScene(node.pos()+(node.controls()[part] if part else node.rect.center()))
                def press(k,part=None):
                    QTest.qWait(180)
                    QTest.mouseMove(v.viewport(),pos(k))
                    QTest.mouseClick(v.viewport(),Qt.LeftButton,Qt.NoModifier,pos(k,part))
                    pump()
                def commit(title):
                    self.assertIsInstance(v.editor,QLineEdit)
                    v.editor.setText(title)
                    QTest.keyClick(v.editor,Qt.Key_Return)
                    pump()
                    self.assertIsNone(v.editor)
                    self.assertEqual(v.task()['title'],title)
                    return v.selected
                def key(k,mod=Qt.NoModifier):
                    QTest.keyClick(v,k,mod)
                    pump()
                def drag(source,target,offset=0):
                    QTest.qWait(180)
                    pt = pos(target)+QPoint(0,offset)
                    QTest.mousePress(v.viewport(),Qt.LeftButton,Qt.ShiftModifier,pos(source))
                    QTest.mouseMove(v.viewport(),pt,10)
                    QTest.mouseRelease(v.viewport(),Qt.LeftButton,Qt.ShiftModifier,pt)
                    pump()
                A,B = a['id'],b['id']
                click(w,w.add)
                C = commit('旅行计划')
                self.assertTrue(p.index[C]['category'])
                press(A,'child')
                x = commit('第一项')
                key(Qt.Key_Return)
                y = commit('第二项')
                self.assertEqual(p.index[y]['parent'],A)
                run = p.index[y]['run']
                key(Qt.Key_Up,Qt.AltModifier)
                self.assertLess(p.index[y]['pos'],p.index[x]['pos'])
                self.assertEqual(p.index[y]['run'],run)
                key(Qt.Key_Down,Qt.AltModifier)
                self.assertGreater(p.index[y]['pos'],p.index[x]['pos'])
                key(Qt.Key_Tab)
                z = commit('下级')
                key(Qt.Key_F2)
                v.editor.selectAll()
                QTest.keyClick(v.editor,Qt.Key_Delete)
                self.assertIn(z,p.index)
                commit('下级新名称')
                drag(y,B)
                self.assertEqual(p.index[y]['parent'],B)
                self.assertEqual(p.index[z]['parent'],y)
                drag(B,z)
                self.assertNotIn(p.index[B].get('parent'),(z,y))
                key(Qt.Key_Z,Qt.ControlModifier)
                self.assertEqual(p.index[y]['parent'],A)
                key(Qt.Key_Y,Qt.ControlModifier)
                self.assertEqual(p.index[y]['parent'],B)
                press(x,'peer')
                sibling = commit('同级按钮')
                self.assertEqual(p.index[sibling]['parent'],A)
                key(Qt.Key_Delete)
                self.assertNotIn(sibling,p.index)
                press(x)
                key(Qt.Key_Tab)
                v.editor.setText('取消录入')
                QTest.keyClick(v.editor,Qt.Key_Escape)
                self.assertIsNone(v.editor)
                self.assertFalse(any(t['title']=='取消录入' for t in p.index.values()))
                drag(x,y,round(v.nodes[y].rect.height()/2)-1)
                self.assertEqual(p.index[x]['parent'],B)
                self.assertGreater(p.index[x]['pos'],p.index[y]['pos'])
                key(Qt.Key_Z,Qt.ControlModifier)
                self.assertEqual(p.index[x]['parent'],A)
                press(B,'fold')
                self.assertNotIn(z,v.nodes)
                v.search.setText('新名称')
                QTest.keyClick(v.search,Qt.Key_Return)
                self.assertEqual(v.selected,z)
                self.assertIn(z,v.nodes)
                v.focus_branch(y)
                self.assertEqual(set(v.nodes),{z,y})
                w.tree.up()
                self.assertEqual(v.root,B)
                v.focus_branch('all')
                v.expand(1)
                self.assertEqual(set(v.nodes),{'',A,B,C,cat,other})
                v.expand(0)
                QTest.qWait(180)
                for k,node in v.nodes.items():
                    for j,other in v.nodes.items():
                        if k!=j:
                            self.assertFalse(node.sceneBoundingRect().intersects(other.sceneBoundingRect()))
                v.toggle(A)
                v.zoom_to(1.25)
                v.centerOn(v.nodes[B])
                QTest.qWait(200)
                before = pos(B)
                click(w,w.tree.buttons[0])
                self.assertIn(p.find(z)[1],w.model.order)
                row = w.model.order.index(p.find(z)[1])+1
                for col in ['任务名称','状态','开始时间','备注','重要程度','整体进度']:
                    idx = w.model.index(row,(w.sheet['columns']+['任务流程','整体进度']).index(col))
                    menu = w.cell_menu(idx)
                    titles = [act.text() for act in menu.actions()]
                    self.assertTrue(titles)
                    self.assertEqual('删除任务' in titles,col=='任务名称')
                    self.assertEqual('清空开始时间' in titles,col=='开始时间')
                    menu.deleteLater()
                click(w,w.tree.map_button)
                self.assertLess((pos(B)-before).manhattanLength(),6)
                self.assertAlmostEqual(v.transform().m11(),1.25)
                self.assertNotIn(x,v.nodes)
                self.assertTrue(p.flush(),p.error)
                saved = {t['id']:t for t in read(p.path)[0]['rows']}
                self.assertEqual(saved[z]['parent'],y)
                self.assertEqual(saved[y]['parent'],B)
                self.assertEqual(saved[z]['title'],'下级新名称')
                v.leave()
                w.hide()
                w.deleteLater()
                pump()
            finally:
                p.pool.shutdown()
                p.db.close()


if __name__=='__main__':
    unittest.main()
