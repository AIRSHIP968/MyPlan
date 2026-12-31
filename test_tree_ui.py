"""真实点击两种视图与流程工具栏，使用隔离工作簿。"""
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import QApplication,QToolBar,QLineEdit
from PySide6.QtTest import QTest
from main import Controller,Table,Plan
from tasks import new
from workbook import read


class TreeUI(unittest.TestCase):
    def test_switch_and_flow(self):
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
                for i in (1,0):
                    click(w,w.tree.buttons[i])
                    self.assertEqual(w.tree.flat,bool(i))
                rect = w.grid.visualRect(w.model.index(1,w.flow.start()))
                QTest.mouseClick(w.grid.viewport(),Qt.LeftButton,Qt.NoModifier,rect.center())
                pump()
                v = w.viewer
                self.assertTrue(v.isVisible())
                self.assertEqual(v.scope,a['id'])
                self.assertEqual(v.model.order,[])
                click(v,v.add)
                field = qt.focusWidget()
                self.assertIsInstance(field,QLineEdit)
                field.setText('下级')
                QTest.keyClick(field,Qt.Key_Return)
                pump()
                click(v,v.tree.buttons[1])
                self.assertTrue(v.tree.flat)
                self.assertFalse(w.tree.flat)
                self.assertEqual(v.model.order,[2])
                self.assertEqual(v.model.task(1)['parent'],a['id'])
                self.assertTrue(p.flush(),p.error)
                self.assertEqual(read(p.path)[0]['rows'][2]['parent'],a['id'])
                v.close()
                self.assertTrue(w.isVisible())
                w.hide()
                w.deleteLater()
                pump()
            finally:
                p.pool.shutdown()
                p.db.close()


if __name__=='__main__':
    unittest.main()
