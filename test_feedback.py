"""隔离测试实际鼠标路径，避免访问用户工作簿。"""
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt,QPoint,QEvent
from PySide6.QtGui import QHelpEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QToolTip,QToolBar,QStyle,QLabel
from test_portable import session
from main import Controller,Table
from tasks import new
import feedback,views,flow


class FeedbackTest(unittest.TestCase):
    def test_links(self):
        qt = QApplication.instance() or QApplication([])
        label = QLabel('<a href="all">Home</a>')
        feedback.breadcrumb(label)
        label.resize(300,32)
        actions = []
        label.linkActivated.connect(actions.append)
        label.show()
        qt.processEvents()
        try:
            pt = QPoint(8,16)
            QTest.mouseMove(label,QPoint(280,16))
            QTest.mouseMove(label,pt)
            self.assertEqual(label.cursor().shape(),Qt.PointingHandCursor)
            QTest.mouseClick(label,Qt.LeftButton,Qt.NoModifier,pt)
            self.assertEqual(actions,['all'])
            QTest.mouseMove(label,QPoint(280,16))
            self.assertEqual(label.cursor().shape(),Qt.ArrowCursor)
        finally:
            label.close()

    def test_pointer(self):
        qt = QApplication.instance() or QApplication([])
        if not hasattr(qt,'feedback'):
            feedback.install(qt)
        qt.setStyleSheet(views.STYLE+feedback.STYLE)
        self.assertEqual(qt.style().styleHint(QStyle.SH_ToolTip_WakeUpDelay),500)
        with TemporaryDirectory(dir=Path.cwd()) as root,session(root) as p:
            a,b,c = [dict(new(),title=x) for x in ('分类','分支','末级')]
            b['parent'],c['parent'] = a['id'],b['id']
            p.change(lambda s:s['rows'].extend([a,b,c]))
            app = Controller.__new__(Controller)
            app.qt,app.store = qt,p
            w = app.main = Table(app)
            w.show()
            QTest.qWait(300)
            g = w.grid
            v = g.viewport()
            def move(widget,pt):
                QTest.mouseMove(widget,pt)
                qt.processEvents()
            def tip(widget,pt):
                with patch.object(QToolTip,'showText') as show:
                    qt.sendEvent(widget,QHelpEvent(QEvent.ToolTip,pt,widget.mapToGlobal(pt)))
                    self.assertTrue(show.called)
                    return show.call_args.args[1]
            try:
                self.assertTrue(p.flush())
                before = (p.path.stat().st_mtime_ns,len(p.history),w.current(),qt.focusWidget())
                row = g.visualRect(w.model.index(2,w.tree.col))
                with patch.object(flow,'progress',wraps=flow.progress) as progress:
                    move(v,row.center())
                    QTest.qWait(150)
                    progress.assert_not_called()
                self.assertEqual(g.hot_row,2)
                self.assertEqual(v.cursor().shape(),Qt.OpenHandCursor)
                self.assertIn('双击',tip(v,row.center()))
                add = QPoint(row.right()-12,row.center().y())
                move(v,add)
                self.assertIn('新增下级',tip(v,add))
                self.assertEqual(v.cursor().shape(),Qt.PointingHandCursor)
                status = g.visualRect(w.model.index(3,w.sheet['columns'].index('状态')))
                move(v,status.center())
                self.assertEqual(g.hot_row,3)
                self.assertIn('单击修改状态',tip(v,status.center()))
                self.assertIn('标为成功',tip(v,QPoint(status.right()-6,status.center().y())))
                header = g.horizontalHeader().viewport()
                move(header,QPoint(row.right(),8))
                self.assertEqual(g.hot_row,-1)
                self.assertIn('列宽',tip(header,QPoint(row.right(),8)))
                button = w.findChild(QToolBar).widgetForAction(w.add)
                move(button,button.rect().center())
                self.assertIn('Ctrl+N',tip(button,button.rect().center()))
                self.assertTrue(button._glow.isVisible())
                child_button = w.findChild(QToolBar).widgetForAction(w.sub)
                self.assertFalse(child_button.isEnabled())
                self.assertIn('选中任务',tip(child_button,child_button.rect().center()))
                self.assertTrue(p.flush())
                self.assertEqual(before,(p.path.stat().st_mtime_ns,len(p.history),w.current(),qt.focusWidget()))
                # 拖向自身下级时禁止放置，不调用 Plan 移动。
                target = g.visualRect(w.model.index(3,w.tree.col)).center()
                move(v,row.center())
                QTest.mousePress(v,Qt.LeftButton,Qt.NoModifier,row.center())
                move(v,target)
                self.assertEqual(v.cursor().shape(),Qt.ForbiddenCursor)
                QTest.mouseRelease(v,Qt.LeftButton,Qt.NoModifier,target)
                self.assertEqual(p.index[c['id']]['parent'],b['id'])
                w.show_map()
                QTest.qWait(350)
                canvas = w.canvas
                node = canvas.nodes[b['id']]
                center = canvas.mapFromScene(node.mapToScene(node.rect.center()))
                move(canvas.viewport(),center)
                self.assertIn(a['id'],canvas.hot_path)
                child = canvas.mapFromScene(node.mapToScene(node.controls()['child']))
                move(canvas.viewport(),child)
                self.assertIn('新增下级',tip(canvas.viewport(),child))
                self.assertEqual(canvas.hot_part,'child')
            finally:
                w.hide()
                w.deleteLater()
                qt.processEvents()
