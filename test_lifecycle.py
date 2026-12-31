"""状态、挂件和跨工作簿恢复的隔离回归测试。"""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch
from PySide6.QtWidgets import QApplication,QMenu
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from openpyxl import load_workbook
from test_portable import session
from workbook import NAME,DEFAULT_COLUMNS,read,sheet
from tasks import new,now
from scheduler import check
from views import FloatingPage
from widget_panel import WidgetPanel
from widget_options import project,defaults,timing
import flow,state_ui,portable


class Lifecycle(TestCase):
    def test_conditions(self):
        a,b,c = [dict(new(),title=v) for v in '甲乙丙']
        b.update(parent=a['id'],progress=37)
        c.update(parent=a['id'],a=now()+3600)
        s = sheet(rows=[a,b,c])
        a['mode'] = '顺序执行'
        flow.sync(s)
        self.assertEqual(flow.state(c),'等待前置任务')
        flow.transition(s,b,'失败',reason='受阻')
        flow.sync(s)
        self.assertFalse(b['done'])
        self.assertEqual(flow.progress(b,s['rows']),37)
        self.assertEqual(flow.state(c),'等待前置任务')
        flow.transition(s,b,'正常执行')
        flow.transition(s,b,'成功')
        flow.sync(s)
        self.assertEqual(flow.state(c),'等待开始时间')
        c['a'] = now()-60
        flow.sync(s)
        self.assertEqual(flow.state(c),'待开始')
        flow.transition(s,c,'等待反馈')
        flow.sync(s)
        count = len(c['history'])
        flow.sync(s)
        self.assertEqual(len(c['history']),count)
        self.assertEqual(flow.state(c),'等待反馈')
        self.assertFalse(a['done'])
        flow.transition(s,c,'成功')
        flow.sync(s)
        self.assertTrue(a['done'])
        flow.transition(s,c,'正常执行')
        flow.sync(s)
        self.assertFalse(a['done'])

    def test_routes_and_time(self):
        t,a,b = [dict(new(),title=v) for v in '甲乙丙']
        a.update(parent=t['id'],routes={'放弃':['激活指定任务',b['id']]})
        b.update(parent=t['id'])
        s = sheet(rows=[t,a,b])
        flow.sync(s)
        flow.transition(s,a,'放弃')
        flow.sync(s)
        self.assertEqual(flow.state(b),'待开始')
        self.assertFalse(a['done'])
        with patch('flow.now',side_effect=[100,160,220,280,400]):
            for name in ('正常执行','等待反馈','暂时搁置','正常执行','失败'):
                flow.transition(s,b,name)
        times,attempts,success,total = flow.metrics(b,900)
        self.assertEqual([times[k] for k in flow.ACTIVE[:3]],[180,60,60])
        self.assertEqual((attempts,success,total),(1,0,1))
        self.assertEqual(b['first_start'],100)
        self.assertEqual(b['finished_at'],400)

    def test_reminders_export(self):
        with TemporaryDirectory(dir=Path.cwd()) as root:
            clean = Path(root)/'clean'
            clean.mkdir()
            with session(root) as p:
                stamp = now()//60*60
                t = dict(new(),title='任务',created=0,alarms=[[stamp,0]])
                p.save(t)
                p.set_state(t,'暂时搁置','待确认')
                p.update_task(t['id'],lambda s,x:x.update(resume_at=stamp+120))
                self.assertIsNone(check(p,p.index[t['id']],stamp))
                self.assertEqual(check(p,p.index[t['id']],stamp+120),'恢复提醒')
                p.ack(t)
                self.assertIsNone(check(p,p.index[t['id']],stamp+121))
                p.set_state(t,'失败','未通过审核',source='桌面挂件')
                self.assertIsNone(check(p,p.index[t['id']],stamp+180))
                opt = dict(defaults(),closed=[t['id']],branches={t['id']:False},seconds=52)
                p.settings(widget_tree=opt)
                p.export(clean/NAME)
            with session(clean) as copy:
                u = copy.index[t['id']]
                self.assertEqual(flow.state(u),'失败')
                self.assertFalse(u['done'])
                self.assertEqual(u['reason'],'未通过审核')
                self.assertEqual(u['history'][-1]['source'],'桌面挂件')
                self.assertIn('待确认',state_ui.reasons(copy,u))
                self.assertEqual(copy.cfg['widget_tree'],opt)
                self.assertEqual(flow.metrics(u),flow.metrics(u,u['finished_at']+500))

    def test_widget(self):
        qt = QApplication.instance() or QApplication([])
        with TemporaryDirectory(dir=Path.cwd()) as root,session(root) as p:
            a = dict(new(),title='计划')
            b = dict(new(),title='分支',parent=a['id'])
            c = dict(new(),title='执行',parent=b['id'],state='正常执行')
            p.change(lambda s:s['rows'].extend([a,b,c]))
            p.settings(floating=True)
            app = Mock(qt=qt,store=p,main=None)
            w = app.widget = FloatingPage(app)
            app.apply = lambda:(w.apply_settings(),w.redraw())
            app.apply()
            qt.processEvents()
            try:
                self.assertTrue(w.locked and w.hand.isVisible() and w.hand.isEnabled())
                self.assertTrue(w.windowFlags() & Qt.WindowTransparentForInput)
                self.assertFalse(w.tree.isEnabled())
                self.assertIn('1 项',w.date.text())
                self.assertEqual(w.items[c['id']].parent(),w.items[b['id']])
                QTest.mouseClick(w.hand,Qt.LeftButton)
                self.assertFalse(w.locked)
                self.assertFalse(w.windowFlags() & Qt.WindowTransparentForInput)
                QTest.mouseClick(w.actions[0],Qt.LeftButton)
                app.open.assert_called_once()
                w.locate(w.items[c['id']],0)
                app.locate.assert_called_once()
                w.items[b['id']].setExpanded(False)
                self.assertIn(b['id'],p.cfg['widget_tree']['closed'])
                self.assertNotIn(b['id'],p.cfg.get('collapsed',[]))
                panel = WidgetPanel(app)
                panel.nodes[a['id']].setCheckState(0,Qt.Unchecked)
                self.assertFalse(w.items)
                panel.all_branches(True)
                self.assertTrue(w.items)
                menu = QMenu()
                state_ui.fill_menu(menu,p,c,'桌面挂件')
                next(x for x in menu.actions() if x.text()=='失败').trigger()
                self.assertEqual(flow.state(p.index[c['id']]),'失败')
                w.timeout()
                self.assertTrue(w.locked)
                self.assertTrue(p.flush(),p.error)
            finally:
                w.hide()
                w.deleteLater()
                qt.processEvents()

