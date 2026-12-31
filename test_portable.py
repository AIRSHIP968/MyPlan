"""仅使用临时目录和离屏 Qt。"""
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from openpyxl import load_workbook, Workbook
from PySide6.QtWidgets import QApplication
from main import Table,Controller
from plan import Plan
from workbook import NAME,ID,META,DEFAULT_COLUMNS,sheet,read
from tasks import new
import flow
import portable as schema


@contextmanager
def session(folder):
    p = Plan(folder)
    try:
        yield p
    finally:
        p.pool.shutdown()
        p.db.close()


class Portable(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.other = self.root/'clean'
        self.other.mkdir()

    def test_export_clean(self):
        qt = QApplication.instance() or QApplication([])
        def window(p):
            c = Controller.__new__(Controller)
            c.qt,c.store = qt,p
            w = c.main = Table(c)
            w.show()
            qt.processEvents()
            return w
        with session(self.root) as p:
            a = dict(new(),title='分类')
            b = dict(new(),title='工作',parent=a['id'],alarms=[[1800000000,2]],
                     extra={'编号':'001'},styles={'编号':{'bold':True}},substate='核对',end_reason='测试')
            c = dict(new(),title='后续',parent=a['id'],deps=[b['id']])
            a['mode'] = '自定义执行'
            b['routes'] = {'通过':['激活指定任务',c['id']]}
            s = sheet('工作表二',[a,b,c])
            s['columns'].append('编号')
            s['widths']['编号'] = 182
            s['rules']['编号'] = 2
            s['hidden'] = ['编号']
            flow.normalize(s['rows'])
            s['templates'] = {'测试':flow.template(s['rows'],a)}
            p.commit(p.book+[s])
            p.activate(1)
            p.settings(before='15,5',interval=42,widget_mode='紧凑',geo='00')
            p.record(b,1800000000,'每周提醒')
            p.ack(b)
            p.change(lambda tab:tab['rows'][1].update(notes='已修改'))
            w = window(p)
            w.tree.set_focus(a['id'])
            w.model.query = '工作'
            w.zoom.setValue(125)
            w.tree.toggle(a)
            w.flow.actions[1].setChecked(False)
            header = w.grid.horizontalHeader()
            header.moveSection(4,5)
            order = w.column_order
            self.assertTrue(order)
            w.show_map()
            w.canvas.toggle(a['id'])
            w.canvas.zoom_to(1.3)
            w.canvas.remember()
            from unittest.mock import patch
            with patch('table.QFileDialog.getSaveFileName',return_value=(str(self.other/NAME),'')):
                w.export_excel()
            self.assertTrue((self.other/NAME).exists())
            with self.assertRaises(FileExistsError):
                p.export(self.other/NAME)
            self.assertTrue(p.flush(),p.error)
            w.canvas.leave()
            w.hide()
            w.deleteLater()
            qt.processEvents()
        self.assertEqual(list(self.other.iterdir()),[self.other/NAME])
        with session(self.other) as p:
            self.assertEqual(len(p.index),3)
            self.assertEqual(p.active,1)
            self.assertNotIn('geo',p.cfg)
            self.assertEqual(p.cfg['interval'],42)
            self.assertEqual(p.cfg['widget_mode'],'紧凑')
            self.assertEqual(p.event(b),(1800000000,'每周提醒',0))
            t = p.index[b['id']]
            self.assertEqual(t['notes'],'已修改')
            self.assertEqual(t['alarms'],b['alarms'])
            self.assertEqual(t['substate'],'核对')
            self.assertEqual(t['end_reason'],'测试')
            self.assertEqual(t['extra'],b['extra'])
            self.assertTrue(t['styles']['编号']['bold'])
            self.assertEqual(t['routes'],b['routes'])
            self.assertEqual(p.index[c['id']]['deps'],[b['id']])
            self.assertTrue(p.index[c['id']]['history'])
            self.assertIn('测试',p.book[1]['templates'])
            w = window(p)
            self.assertTrue(w.mapping)
            self.assertEqual(w.canvas.transform().m11(),1.3)
            self.assertIn(a['id'],w.canvas.closed)
            self.assertIn(a['id'],w.tree.hidden)
            self.assertEqual(w.tree.focus,a['id'])
            self.assertEqual(w.model.query,'工作')
            self.assertEqual(w.column_order,order)
            self.assertEqual(w.zoom.value(),125)
            self.assertFalse(w.flow.actions[1].isChecked())
            self.assertEqual(w.sheet['widths']['编号'],182)
            w.tree.switch(False)
            self.assertTrue(w.grid.isColumnHidden(w.sheet['columns'].index('编号')))
            w.hide()
            w.deleteLater()
            qt.processEvents()

    def test_external(self):
        with session(self.root) as p:
            a,b,c = [dict(new(),title=k) for k in '甲乙丙']
            p.change(lambda s:s['rows'].extend([a,b,c]))
            self.assertTrue(p.flush(),p.error)
            wb = load_workbook(p.path)
            ws = wb.worksheets[0]
            ws.title = '新名称'
            ws['A2'] = '已修改'
            ws.cell(3,DEFAULT_COLUMNS.index('状态')+1,'暂时搁置')
            ws.delete_rows(4)
            ws.append(['新增'])
            wb[schema.REL]['B3'] = a['id']
            wb.save(p.path)
            p.reload()
            self.assertEqual(p.index[a['id']]['title'],'已修改')
            self.assertEqual(p.index[b['id']]['parent'],a['id'])
            self.assertEqual(p.index[b['id']]['history'][-1]['source'],'外部编辑')
            self.assertNotIn(c['id'],p.index)
            key = next(k for k,t in p.index.items() if t['title']=='新增')
            self.assertTrue(p.flush(),p.error)
            self.assertEqual(key,read(p.path)[0]['rows'][2]['id'])
            wb = load_workbook(p.path)
            ws = wb.worksheets[0]
            col = len(DEFAULT_COLUMNS)+1
            ws.cell(3,col).value = a['id']
            wb.save(p.path)
            with self.assertRaisesRegex(ValueError,'重复'):
                p.reload()
            ws.cell(3,col).value = b['id']
            wb[schema.DEPS].append([b['id'],'不存在'])
            wb.save(p.path)
            with self.assertRaisesRegex(ValueError,'缺失'):
                p.reload()
            wb[schema.DEPS].delete_rows(2)
            wb[schema.REL]['B2'] = b['id']
            wb.save(p.path)
            with self.assertRaises(ValueError):
                p.reload()
            before = p.path.read_bytes()
            p.settings(interval=10)
            self.assertFalse(p.flush())
            self.assertEqual(before,p.path.read_bytes())
            self.assertTrue(p.dirty)
            p.export(self.other/NAME)
            self.assertEqual(read(self.other/NAME)[0]['workspace']['settings']['interval'],10)

    def test_legacy(self):
        with session(self.root) as p:
            wb = Workbook()
            ws = wb.active
            ws.append(DEFAULT_COLUMNS+[ID,META])
            ws.append(['旧记录']+[None]*(len(DEFAULT_COLUMNS)-1)+['old','{}'])
            wb.save(p.path)
            raw = p.path.read_bytes()
            with p.db:
                p.db.execute('REPLACE INTO settings VALUES(1,?)',(json.dumps(dict(before='7',collapsed=['old'])),))
                p.db.execute("INSERT INTO events VALUES('old',123,'测试',0)")
        with session(self.root) as p:
            self.assertFalse(p.error,p.error)
            self.assertEqual(next(p.backups.glob('结构升级前-*.xlsx')).read_bytes(),raw)
            wb = load_workbook(p.path)
            self.assertTrue(all(wb[k].sheet_state=='hidden' for k in schema.RESERVED))
            self.assertEqual(p.cfg['before'],'7')
            self.assertEqual(p.event({'id':'old'}),(123,'测试',0))
            self.assertEqual(read(p.path)[0]['workspace']['settings']['collapsed'],['old'])

    def test_replay_and_cache(self):
        t = dict(new(),title='恢复',alarms=[[1800000000,0]])
        with session(self.root) as p:
            p.save(t)
            p.settings(interval=19)
            p.record(t,1800000000,'单次提醒')
            # 不 flush，模拟日志事务提交后进程中断。
        with session(self.root) as p:
            self.assertFalse(p.error,p.error)
            self.assertEqual(p.cfg['interval'],19)
            self.assertEqual(p.event(t),(1800000000,'单次提醒',1))
            self.assertEqual(read(p.path)[0]['rows'][0]['title'],'恢复')
            with p.db:
                p.db.execute('DELETE FROM events')
        p = Plan(self.root,True)
        try:
            self.assertTrue(p.lazy)
            self.assertEqual(p.event(t),(1800000000,'单次提醒',1))
            p.ack(t)
            self.assertTrue(p.flush(),p.error)
            self.assertEqual(read(p.path)[0]['workspace']['events'][0][-1],0)
        finally:
            p.pool.shutdown()
            p.db.close()
