import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from test_portable import session
from openpyxl import load_workbook
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QToolBar
from views import FloatingPage,STYLE
from main import Controller,Table
from tasks import new
from workbook import NAME
import portable as schema


class Memos(unittest.TestCase):
    def test_chat(self):
        qt = QApplication.instance() or QApplication([])
        qt.setStyleSheet(STYLE)
        tmp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        clean = folder/'clean'
        clean.mkdir()
        with session(folder) as p:
            p.save(dict(new(),title='会议准备',state='正常执行'))
            p.settings(floating=True,widget_layer='普通')
            app = Controller.__new__(Controller)
            app.qt,app.store = qt,p
            main = app.main = Table(app)
            w = app.widget = FloatingPage(app)
            p.memos_changed = app.sync_memos
            main.show()
            w.apply_settings()
            w.redraw()
            qt.processEvents()
            QTest.mouseClick(w.hand,Qt.LeftButton)
            w.move(20,20)
            initial = w.height()
            top = w.pos()
            task_height = w.tree.height()
            w.render_tasks(p.tasks(),int(datetime(2026,12,28,9,5).timestamp()))
            self.assertIn('09:05',w.date.text())
            w.update_clock(int(datetime(2026,12,28,9,6).timestamp()))
            self.assertIn('09:06',w.date.text())
            QTest.mouseClick(w.memo_button,Qt.LeftButton)
            QTest.qWait(230)
            QTest.mouseClick(main.findChild(QToolBar).widgetForAction(main.memo_action),Qt.LeftButton)
            main.activateWindow()
            qt.processEvents()
            m,n = main.memo_panel,w.memo_panel
            self.assertEqual(w.pos(),top)
            self.assertGreaterEqual(w.height(),initial+130)
            self.assertEqual(w.tree.height(),task_height)
            self.assertGreaterEqual(n.mapTo(w,n.rect().topLeft()).y(),initial)
            self.assertTrue(n.isVisible() and min(w.split.sizes())>0)
            text = '=1+1\n  保留空格  '
            with patch('plan.datetime') as clock:
                clock.now.return_value = datetime(2026,12,28,18,50,10)
                m.input.setPlainText('=1+1')
                QTest.keyClick(m.input,Qt.Key_End)
                QTest.keyClick(m.input,Qt.Key_Return,Qt.ShiftModifier)
                m.input.insertPlainText('  保留空格  ')
                QTest.keyClick(m.input,Qt.Key_Return)
                self.assertEqual(m.input.toPlainText(),'')
                self.assertEqual(p.memos[0][1],text)
                n.input.setPlainText(text)
                QTest.mouseClick(n.arrow,Qt.LeftButton)
                self.assertEqual(p.memos[0],p.memos[1])
                self.assertEqual(m.model.rowCount(),2)
                clock.now.return_value = datetime(2026,12,29,12,50,10)
                n.input.setPlainText('第三条')
                QTest.keyClick(n.input,Qt.Key_Return)
                QTest.keyClick(n.input,Qt.Key_Return)
            m.search.setText('保留')
            self.assertEqual(m.model.rowCount(),2)
            n.edit(n.model.rows[1])
            n.input.setPlainText('修改')
            n.send()
            self.assertEqual(m.model.rows,[p.memos[0]])
            self.assertEqual(p.memos[1],['2026-12-28 18:50:10','修改'])
            m.search.clear()
            m.dates.setCurrentIndex(1)
            self.assertEqual(m.model.rows,[p.memos[2]])
            m.remove(m.model.rows[0])
            self.assertEqual(n.model.rowCount(),2)
            w.lock(True)
            n.input.setPlainText('草稿')
            n.send()
            self.assertEqual(len(p.memos),2)
            w.lock(False)
            with patch.object(p,'journal',side_effect=OSError('磁盘空间不足')):
                n.send()
            self.assertEqual(n.input.toPlainText(),'草稿')
            self.assertEqual(len(p.memos),2)
            n.send()
            n.remove(n.model.rows[1])
            self.assertEqual([r[1] for r in m.model.rows],[text,'草稿'])
            QTest.mouseClick(w.memo_button,Qt.LeftButton)
            QTest.qWait(230)
            self.assertTrue(n.isHidden())
            self.assertEqual(w.height(),initial)
            self.assertEqual(w.pos(),top)
            area = w.screen().availableGeometry()
            w.move(20,area.bottom()-initial+1)
            edge = w.pos()
            QTest.mouseClick(w.memo_button,Qt.LeftButton)
            QTest.qWait(230)
            self.assertLessEqual(w.geometry().bottom(),area.bottom())
            self.assertGreaterEqual(n.height(),130)
            QTest.mouseClick(w.memo_button,Qt.LeftButton)
            QTest.qWait(230)
            self.assertEqual(w.pos(),edge)
            w.hide()
            main.hide()
            w.deleteLater()
            main.deleteLater()
            qt.processEvents()
            expected = p.memos
            self.assertTrue(p.flush(),p.error)
            p.export(clean/NAME)
        wb = load_workbook(clean/NAME)
        ws = wb['便利贴']
        self.assertEqual((ws.max_column,ws.max_row),(2,3))
        self.assertEqual(ws['B2'].data_type,'s')
        self.assertEqual(ws['A2'].value,datetime(2026,12,28,18,50,10))
        wb.close()
        for path in [folder,clean]:
            with session(path) as p:
                self.assertEqual(p.memos,expected)
                self.assertEqual(len(p.index),1)

    def test_upgrade(self):
        with TemporaryDirectory(dir=Path.cwd()) as folder:
            with session(folder) as p:
                p.save(dict(new(),title='保留任务'))
                self.assertTrue(p.flush(),p.error)
                path = p.path
            wb = load_workbook(path)
            del wb['便利贴']
            del wb['_拾时资源']
            wb[schema.CONFIG]['B1'] = 3
            wb.worksheets[0].delete_cols(wb.worksheets[0].max_column)
            wb.save(path)
            original = path.read_bytes()
            with session(folder) as p:
                self.assertEqual(len(p.index),1)
                self.assertTrue(p.flush(),p.error)
            self.assertIn('便利贴',load_workbook(path).sheetnames)
            self.assertTrue(any(x.read_bytes()==original for x in path.parent.rglob('结构升级前*.xlsx')))
