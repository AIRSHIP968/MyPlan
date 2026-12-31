import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from tasks import new,now
from scheduler import check
from data import Store
from workbook import sheet,read,render,NAME
from plan import Plan
import flow as f


class Tests(unittest.TestCase):
    def setUp(self):
        self.t = dict(new(),title='计划')
        self.a,self.b,self.c = [dict(new(),title=name,parent=self.t['id']) for name in ('甲','乙','丙')]
        self.s = sheet(rows=[self.t,self.a,self.b,self.c])

    def submit(self,x,name='已完成',result=''):
        f.transition(self.s,x,name,result)
        f.sync(self.s)

    def test_tree(self):
        t,a,b,c = self.s['rows']
        t['mode'] = f.MODES[1]
        b['a'] = 10000
        f.sync(self.s)
        f.move(self.s,b,t['id'],a['id'])
        self.assertIs(f.children(self.s['rows'],t['id'],'pos')[0],b)
        self.assertIs(f.children(self.s['rows'],t['id'])[0],a)
        self.assertEqual(f.current([a,b,c]),[a])
        self.submit(a)
        self.assertEqual(f.state(b),'待开始')
        self.assertEqual(b['a'],10000)
        f.move(self.s,c,b['id'])
        with self.assertRaises(ValueError):
            f.move(self.s,b,c['id'])
        f.sync(self.s)
        self.submit(c)
        self.assertTrue(b['done'] and t['done'])
        self.submit(c,'进行中')
        self.assertFalse(b['done'] or t['done'])
        f.remove(self.s,{b['id']},False)
        self.assertEqual(c['parent'],t['id'])

    def test_trial(self):
        t,a,b,c = self.s['rows']
        t['mode'] = f.MODES[2]
        f.sync(self.s)
        self.submit(a,'未通过')
        self.assertEqual(f.state(b),'待开始')
        self.assertEqual(f.progress(t,self.s['rows']),0)
        self.submit(b)
        self.assertTrue(t['done'])
        self.assertEqual(f.state(c),'跳过')
        self.submit(b,'进行中')
        self.submit(b,'未通过')
        self.submit(c,'未通过')
        self.assertEqual(f.state(t),'失败')
        self.assertEqual(f.progress(t,self.s['rows']),0)

    def test_dependencies(self):
        t,a,b,c = self.s['rows']
        c['deps'] = [a['id'],b['id']]
        self.submit(a)
        self.assertEqual(f.state(c),'等待前置任务')
        c['any'] = True
        f.sync(self.s)
        self.assertEqual(f.state(c),'待开始')
        b['deps'] = [c['id']]
        with self.assertRaises(ValueError):
            f.sync(self.s)

    def test_results(self):
        t,a,b,c = self.s['rows']
        t['mode'] = f.MODES[3]
        a['routes'] = {'通过':[f.ACTIONS[1],b['id']],'备选':[f.ACTIONS[1],c['id']]}
        b['routes'] = {'退回':[f.ACTIONS[2],a['id']]}
        c['routes'] = {'重试':[f.ACTIONS[3],None],'通过':[f.ACTIONS[4],None]}
        f.sync(self.s)
        self.assertEqual(f.state(b),'等待前置任务')
        self.submit(a,'已完成','通过')
        self.assertEqual(f.current([a,b,c]),[b])
        self.assertEqual(f.progress(t,self.s['rows']),50)
        with self.assertRaises(ValueError):
            self.submit(a,'已完成','通过')
        self.submit(b,'未通过','退回')
        self.assertEqual(f.current([a,b,c]),[a])
        self.submit(a,'未通过','备选')
        self.submit(c,'未通过','重试')
        self.assertEqual(f.current([a,b,c]),[c])
        self.submit(c,'已完成','通过')
        self.assertEqual(f.progress(t,self.s['rows']),100)
        self.assertEqual([h['result'] for h in c['history'] if h['result']],['重试','通过'])

    def test_reminders(self):
        db = Store(':memory:')
        n = now()
        self.a.update(alarms=[[n,0]],follow=[[n+60,1]])
        for state in f.BLOCK:
            self.assertFalse(check(db,dict(self.a,state=state),n))
        f.mark(self.a,'等待中')
        self.assertFalse(check(db,self.a,n))
        self.assertEqual(check(db,self.a,n+60),'等待跟进')
        f.mark(self.t,'已暂停')
        self.assertTrue(list(f.reminder_nodes(self.s['rows']))[1]['blocked'])
        db.db.close()

    def test_upgrade(self):
        t,a,b,c = self.s['rows']
        a.pop('parent')
        b.pop('parent')
        f.mark(a,'进行中')
        f.mark(b,'等待激活')
        b['deps'] = [a['id']]
        t.update(steps=[a,b],mode='顺序推进',extra={'编号':'001'})
        c['stage'] = a['id']
        old = sheet(rows=[t,c])
        old['columns'].append('编号')
        with TemporaryDirectory(dir=str(Path.cwd())) as root:
            path = Path(root)/NAME
            with patch('flow.check_graph'):
                render([old],path)
            before = path.read_bytes()
            p = Plan(root)
            try:
                self.assertFalse(p.error,p.error)
                self.assertEqual((p.backups/'统一任务迁移前.xlsx').read_bytes(),before)
                rows = read(path)[0]['rows']
                self.assertEqual(len(rows),4)
                self.assertEqual(rows[0]['extra'],{'编号':'001'})
                self.assertNotIn('steps',rows[0])
                self.assertEqual(rows[1]['parent'],a['id'])
                self.assertEqual(rows[2]['history'],a['history'])
                self.assertEqual(rows[3]['deps'],[a['id']])
                pattern = f.template(rows,rows[0])
                self.assertTrue(all(not x.get('history') for x in pattern))
                p.finish(c)
                self.assertEqual(f.state(p.index[b['id']]),'待开始')
                p.undo()
                self.assertFalse(p.index[c['id']]['done'])
                p.undo(True)
                self.assertTrue(p.flush(),p.error)
                self.assertTrue(read(path)[0]['rows'][1]['done'])
                bg = Plan(root,True)
                try:
                    self.assertEqual(len(bg.reminders()),4)
                finally:
                    bg.pool.shutdown()
                    bg.db.close()
            finally:
                p.pool.shutdown()
                p.db.close()


if __name__=='__main__':
    unittest.main()
