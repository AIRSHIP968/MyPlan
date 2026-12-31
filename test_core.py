import unittest
from datetime import datetime
from tasks import new, status, toggle, boundary
from scheduler import check
from data import Store


class Tests(unittest.TestCase):
    def setUp(self):
        self.db = Store(':memory:')
        self.t = dict(new(), created=0, a=1000, b=501000)
        self.db.save(self.t)

    def test_progress(self):
        self.assertEqual([status(self.t,n)[0] for n in (0,1000,500999,501000,501001)], [3,2,2,2,0])
        self.assertEqual(status(self.t,251000)[3],0.5)
        toggle(self.db,self.t,251000)
        self.assertEqual(status(self.t,251000)[0],4)

    def test_optional_dates(self):
        from tasks import GROUPS
        for a,b,expected in [(None,None,'待办'),(100,None,'进行中'),
                             (None,200,'待完成'),(100,200,'进行中')]:
            t = dict(new(),a=a,b=b)
            result = status(t,150)
            self.assertEqual(GROUPS[result[0]],expected)
            self.assertEqual(result[3] is None,a is None or b is None)
            self.assertEqual(status(dict(t,done=True),250)[2],'成功')
        self.assertEqual(status(dict(new(),a=100,b=100),101)[0],0)

    def test_independent_alarms(self):
        from scheduler import occurrence
        first = int(datetime(2028,1,31,9).timestamp())
        feb = int(datetime(2028,2,29,9).timestamp())
        self.assertEqual(occurrence(first,3,feb),feb)
        t = dict(new(),created=first,alarms=[[first,1],[first+60,0]])
        self.assertEqual(check(self.db,t,first),'每日提醒')
        self.db.ack(t)
        self.assertEqual(check(self.db,t,first+60),'单次提醒')

    def test_schedule(self):
        t = self.t
        for n in [1000,241800,414600,490200,499200,501000,508200]:
            self.assertTrue(check(self.db,t,n))
            self.db.ack(t)
            self.assertIsNone(check(self.db,t,n+1))
        t['paused'] = True
        self.assertIsNone(check(self.db,t,600000))

    def test_resume(self):
        t = self.t
        self.assertTrue(check(self.db,t,520000))
        self.assertEqual(self.db.event(t)[0],515400)
        self.assertEqual(self.db.db.execute('SELECT count(*) FROM events').fetchone()[0],1)
        t['later'] = 520600
        self.db.save(t)
        self.assertFalse(check(self.db,t,520599))
        self.assertTrue(check(self.db,t,520600))
        self.assertEqual(self.db.tasks()[0]['later'],0)

    def test_precision(self):
        stamp = int(datetime(2028,2,12,14,30).timestamp())
        for unit, start, end in [('月',(1,0,0),(29,23,59)), ('日',(12,0,0),(12,23,59)),
                                 ('小时',(12,14,0),(12,14,59)), ('分钟',(12,14,30),(12,14,30))]:
            for last,expected in enumerate((start,end)):
                self.assertEqual(datetime.fromtimestamp(boundary(stamp,unit,last)),
                                 datetime(2028,2,*expected))

    def test_month_period(self):
        stamp = int(datetime(2028,2,12,14,30).timestamp())
        self.t.update(a=boundary(stamp,'月'),b=boundary(stamp,'月',True),
                      a_unit='月',b_unit='月',priority='重要',repeat=3)
        toggle(self.db,self.t,self.t['b'])
        u = next(x for x in self.db.tasks() if not x['done'])
        self.assertEqual(datetime.fromtimestamp(u['a']),datetime(2028,3,1))
        self.assertEqual(datetime.fromtimestamp(u['b']),datetime(2028,3,31,23,59))
        self.assertEqual(u['priority'],'重要')
        toggle(self.db,self.t,self.t['b'])
        toggle(self.db,self.t,self.t['b'])
        self.assertEqual(len(self.db.tasks()),2)

    def test_month(self):
        end = int(datetime(2028,1,31,10).timestamp())
        self.t.update(a=end-3600,b=end,repeat=3)
        for day in [29,31]:
            t = next(x for x in self.db.tasks() if not x['done']) if day==31 else self.t
            toggle(self.db,t,t['b'])
            u = next(x for x in self.db.tasks() if not x['done'])
            self.assertEqual(datetime.fromtimestamp(u['b']).day,day)


if __name__=='__main__':
    unittest.main()

