"""单工作簿的提交、日志重放、备份及提醒索引。Qt 线程独占 SQLite。"""
import flow
import portable as schema
import json
import os
import shutil
import sqlite3
import time
import zipfile
from copy import copy,deepcopy
from contextlib import nullcontext
import hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from contextlib import closing

from data import Store, DEFAULT
from tasks import now, toggle
from datetime import datetime
from workbook import check_memo,MEMO_TIME,reserve_memo_name,NAME, Unsupported, digest, encode, prepare, read, sheet, validate, temporary


def indexed(book):
    return {t['id']:t for s in book for t in s['rows'] if t['title'].strip()}


def reminders(book):
    return {x['id']:x for s in book for x in flow.reminder_nodes(s['rows'])}


def stamp(path):
    try:
        st = path.stat()
        return st.st_mtime_ns,st.st_size
    except FileNotFoundError:
        return None


def guard(path,expected):
    if path.with_name('~$'+path.name).exists():
        raise PermissionError('工作簿正被占用，请关闭外部编辑器。')
    if digest(path)!=expected:
        raise RuntimeError('检测到外部版本冲突，未覆盖原文件。')


def mirror(path,backups,sha):
    backups.mkdir(exist_ok=True)
    tmp = temporary(backups)
    try:
        shutil.copyfile(path,tmp)
        if digest(tmp)!=sha:
            raise RuntimeError('备份时原件已变化。')
        os.replace(tmp,backups/'最近校验.xlsx')
    finally:
        tmp.unlink(missing_ok=True)


def backup_original(path,expected,backups,name='统一任务迁移前.xlsx'):
    if expected:
        backups.mkdir(exist_ok=True)
        original = backups/name
        if not original.exists():
            copy = temporary(backups)
            try:
                shutil.copyfile(path,copy)
                if digest(copy)!=expected:
                    raise RuntimeError('升级备份校验失败')
                copy.rename(original)
            finally:
                copy.unlink(missing_ok=True)


def stage(book,path,expected,backups):
    guard(path,expected)
    backup_original(path,expected,backups)
    tmp = prepare(book,path.parent)
    try:
        backups.mkdir(exist_ok=True)
        src = path if expected else tmp
        old = temporary(backups)
        try:
            shutil.copyfile(src,old)
            if digest(old)!=(expected or digest(tmp)):
                raise RuntimeError('写入期间工作簿已变化，已停止替换。')
            os.replace(old,backups/('计划-%d.xlsx'%time.time_ns()))
        finally:
            old.unlink(missing_ok=True)
        for past in sorted(backups.glob('计划-*.xlsx'))[:-6]:
            past.unlink()
        sha = digest(tmp)
        return tmp,sha
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


class Plan(Store):
    def __init__(self,root,background=False):
        self.root = Path(root)
        self.root.mkdir(parents=True,exist_ok=True)
        self.backups = self.root/'历史备份'
        self.db = sqlite3.connect(self.root/'reminders.db')
        self.db.executescript("""
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS events(task TEXT,stamp INTEGER,reason TEXT,
            pending INTEGER,PRIMARY KEY(task,stamp));
        CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY,body TEXT);
        CREATE TABLE IF NOT EXISTS pending(id INTEGER PRIMARY KEY,body TEXT,base TEXT,candidate TEXT);
        CREATE TABLE IF NOT EXISTS snapshot(id INTEGER PRIMARY KEY,body TEXT,digest TEXT);
        """)
        row = self.db.execute('SELECT body FROM settings WHERE id=1').fetchone()
        self.cfg = {**DEFAULT,**(json.loads(row[0]) if row else {})}
        self.path = Path(self.cfg.get('directory',self.root))/self.cfg.get('filename',NAME)
        self.backups = self.backup_dir(self.path)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.history,self.future = [],[]
        self.active = self.rev = 0
        self.job = None
        self.error = self.notice = ''
        self.dirty = False
        self.retry = self.poll = 0
        self.changed = lambda:None
        self.memos_changed = lambda:None
        self.lazy = False
        self.extensions = dict(book_id=schema.uid())
        self.generation = 0
        self.load(background)

    def backup_dir(self,path):
        folder = self.root/'历史备份'
        if path==self.root/NAME:
            return folder
        key = hashlib.sha256(str(path.absolute()).casefold().encode()).hexdigest()[:20]
        return folder/key

    def portable_settings(self):
        return {k:v for k,v in self.cfg.items() if k not in schema.DEVICE}

    def package(self,book=None):
        # 只在主线程读取缓存。写线程得到与本次提交绑定的不可变快照。
        book = self.book if book is None else book
        events = [list(row) for row in self.db.execute(
            'SELECT task,stamp,reason,pending FROM events ORDER BY task,stamp')]
        data = dict(self.extensions,settings=deepcopy(self.portable_settings()),
                    active=book[min(self.active,len(book)-1)]['sid'],events=events)
        return [dict(book[0],workspace=data),*book[1:]]

    def adopt(self,book,source=None,switching=False):
        data = book[0].pop('workspace',None)
        expected = self.base if source is None else source
        upgrade = any([tab.pop('upgrade_status',False) for tab in book])
        for tab in book:
            if tab.pop('renamed_memo',False) or tab.pop('renamed_resource',False):
                self.notice = '原同名任务表已保留并改名为「'+tab['name']+'」。'
                upgrade = True
        if (data is None or upgrade) and expected and digest(self.path)==expected:
            backup_original(self.path,expected,self.backups,'结构升级前-'+expected[:16]+'.xlsx')
        for tab in book:
            tab.setdefault('sid',schema.uid())
            tab.pop('renumber',None)
            previous = encode(tab['rows'])
            if not switching:
                flow.sync(tab)
            if previous!=encode(tab['rows']):
                tab['needs_ids'] = True
        if data is None:
            # 仅旧格式允许从本机导入已有规则、视图和事件。
            self.extensions = dict(book_id=schema.uid())
            if 'legacy_memos' in book[0]:
                self.extensions['memos'] = book[0].pop('legacy_memos')
            views = self.cfg.get('root_views',{})
            for tab in book:
                old = 'sheet:'+tab['name']
                if old in views:
                    views['sheet:'+tab['sid']] = views.pop(old)
            keys = indexed(book)
            with self.db:
                for key, in self.db.execute('SELECT DISTINCT task FROM events').fetchall():
                    if key not in keys:
                        self.db.execute('DELETE FROM events WHERE task=?',(key,))
            book[0]['needs_ids'] = True
        else:
            device = {k:self.cfg[k] for k in schema.DEVICE if k in self.cfg}
            cfg = data.pop('settings',{})
            schema.check_config(cfg)
            self.cfg = {**DEFAULT,**cfg,**device}
            active = data.pop('active',None)
            self.active = next((i for i,s in enumerate(book) if s['sid']==active),0)
            with (nullcontext() if switching else self.db):
                self.db.execute('DELETE FROM events')
                self.db.executemany('INSERT INTO events VALUES(?,?,?,?)',data.pop('events',[]))
            data.setdefault('book_id',schema.uid())
            self.extensions = data
        self.active = min(self.active,len(book)-1)
        self.generation += 1

    def journal(self,book):
        self.db.execute("""INSERT INTO pending VALUES(1,?,?,'')
            ON CONFLICT(id) DO UPDATE SET body=excluded.body,base=excluded.base""",
            (encode(self.package(book)),self.base))

    def touch(self):
        with self.db:
            self.journal(self.book)
        self.rev += 1
        self.dirty = True
        self.due = time.monotonic()+.35

    @property
    def memos(self):
        return self.extensions.get('memos',[])

    def change_memo(self,record=None,text=None):
        self.materialize()
        if self.error or self.path.with_name('~$'+self.path.name).exists():
            raise RuntimeError(self.error or '工作簿被占用，请关闭外部编辑器再重试。')
        if record is None or text is not None:
            check_memo(text)
        # 记录在会话中按对象身份定位。写入期间只替换列表，旧快照保持不变。
        items = list(self.memos)
        if record is None:
            items.append([datetime.now().strftime(MEMO_TIME),text])
        else:
            index = next((i for i,item in enumerate(items) if item is record),None)
            if index is None:
                raise ValueError('该记录已被修改或删除，请核对后重试。')
            if text is None:
                items.pop(index)
            else:
                items[index] = [record[0],text]
        previous = self.extensions
        self.extensions = dict(previous,memos=items)
        try:
            self.touch()
        except Exception:
            self.extensions = previous
            raise
        self.memos_changed()

    def settings(self,**kw):
        portable = set(kw)-schema.DEVICE
        if portable:
            self.materialize()
        if all(k in self.cfg and self.cfg[k]==v for k,v in kw.items()):
            return
        old = self.cfg
        self.cfg = dict(old,**deepcopy(kw))
        try:
            with self.db:
                if portable:
                    schema.check_config(self.portable_settings())
                    self.touch()
                if schema.DEVICE.intersection(kw):
                    self.save_device()
        except Exception:
            self.cfg = old
            raise

    def save_device(self):
        device = {k:self.cfg[k] for k in schema.DEVICE if k in self.cfg}
        self.db.execute('REPLACE INTO settings VALUES(1,?)',(encode(device),))

    def activate(self,index):
        if index!=self.active:
            self.active = index
            self.touch()

    def export(self,target):
        self.materialize()
        if self.dirty or self.job:
            # 即使原件存在冲突，仍允许用保留在事务日志中的本地快照导出新文件。
            self.flush()
        target = Path(target).resolve()
        if target.suffix.lower()!='.xlsx' or target==self.path.resolve():
            raise ValueError('请选择另一个 .xlsx 文件名。')
        if target.exists():
            raise FileExistsError('导出目标已经存在，请使用新的文件名以保留原件。')
        guard(target,'')
        tmp = prepare(self.package(),target.parent)
        try:
            guard(target,'')
            tmp.rename(target)
        finally:
            tmp.unlink(missing_ok=True)

    def load(self,background=False):
        p = self.path
        log = self.db.execute('SELECT body,base,candidate FROM pending').fetchone()
        snap = self.db.execute('SELECT body,digest FROM snapshot').fetchone()
        previous = json.loads(snap[0]) if snap else None
        if (background and not log and previous and 'events' in previous and previous.get('version')==schema.VERSION
                and previous['stamp']==list(stamp(p) or ()) and snap[1]==digest(p)):
            with self.db:
                self.db.execute('DELETE FROM events')
                self.db.executemany('INSERT INTO events VALUES(?,?,?,?)',previous['events'])
            self.cfg.update(previous['settings'])
            self.old_widget_snapshot = not previous.get('widget_fields')
            self.book = previous['sheets']
            self.seen = stamp(p)
            self.base = snap[1]
            self.index = indexed(self.book)
            self.lazy = True
            return
        self.base = digest(p)
        if self.base and not (previous or {}).get('tree'):
            backup_original(p,self.base,self.backups)
        if log:
            self.due = 0
            raw,base,candidate = log
            self.book = json.loads(raw)
            for tab in self.book:
                cols = tab['columns']
                if '剩余时间' in cols:
                    cols[cols.index('剩余时间')] = '时间信息'
                if '提醒时间' not in cols:
                    cols.append('提醒时间')
                for task in tab['rows']:
                    if task.get('state') in flow.LEGACY:
                        flow.upgrade(task)
                        tab['upgrade_status'] = True
                if flow.migrate(tab):
                    tab["needs_ids"] = True
            import task_resources
            task_resources.migrate(self.book)
            reserve_memo_name(self.book)
            validate(self.book)
            self.adopt(self.book)
            if self.base!=base and (not candidate or self.base!=candidate):
                self.base = base
                self.error = '检测到外部版本冲突。待写入修改已保留，请选择冲突处理。'
            self.dirty = True
        elif not self.base and not snap:
            legacy = self.root/'tasks.db'
            rows = []
            if legacy.exists():
                with closing(sqlite3.connect(legacy.as_uri()+'?mode=ro',uri=True)) as src:
                    rows = [json.loads(t[0]) for t in src.execute('SELECT body FROM tasks')]
                    cfg = src.execute('SELECT body FROM settings WHERE id=1').fetchone()
                    if cfg:
                        self.cfg.update(json.loads(cfg[0]))
                    with self.db:
                        self.db.executemany('INSERT OR IGNORE INTO events VALUES(?,?,?,?)',
                                            src.execute('SELECT task,stamp,reason,pending FROM events'))
            self.book = [sheet(rows=rows)]
            self.commit(self.book,False)
        else:
            try:
                self.book = read(p)
                guard_hash = digest(p)
                if guard_hash!=self.base:
                    raise Unsupported('读取时文件已改变，请稍后重试。')
            except (FileNotFoundError,zipfile.BadZipFile) as exc:
                self.restore(exc)
            except Exception as exc:
                if not snap:
                    raise
                self.book = read(self.backups/'最近校验.xlsx',self.path.parent)
                self.base = snap[1]
                self.error = '原件未修改，显示最近备份。'+str(exc)
            if 'workspace' in self.book[0] or not self.dirty:
                self.adopt(self.book)
        self.index = indexed(self.book)
        self.seen = stamp(self.path)
        if not self.error and any([s.pop('needs_ids',False) for s in self.book]):
            self.commit(self.book,False)
        if self.dirty and not self.error:
            self.flush()
        elif not self.error:
            if not snap or snap[1]!=self.base or not (self.backups/'最近校验.xlsx').exists():
                mirror(p,self.backups,self.base)
            self.snapshot()

    def restore(self,reason):
        for old in [self.backups/'最近校验.xlsx']+sorted(self.backups.glob('计划-*.xlsx'),reverse=True)+[self.backups/'统一任务迁移前.xlsx']:
            try:
                data = read(old,self.path.parent)
            except Exception:
                continue
            self.adopt(data)
            self.book = data
            if self.path.exists():
                guard(self.path,self.base)
                # 不把解析失败的原件当作可覆盖的空白文件。
                damaged = self.path.with_name('原件-%d.xlsx'%time.time_ns())
                self.path.rename(damaged)
            self.base = ''
            self.commit(data,False)
            self.notice = '原工作簿缺失或损坏，已从 '+old.name+' 恢复。请核对最近修改。'
            return
        raise RuntimeError('未找到可恢复的备份，未重建空表。'+str(reason))

    def snapshot(self,switching=False):
        fields = ('id','title','a','b','created','later','custom','paused','done','notes','parent','alarms','a_unit','b_unit','state','since','blocked','skip','ended','mode','follow','priority','progress','chosen','routes','run','pos','reason','resume_at','finished_at','first_start','hold','deps','category','styles','stopped_progress','resources','hidden_resources','preferred_resource')
        sheets = [sheet(s['name'],[{k:t[k] for k in fields if k in t}
                                    for t in flow.reminder_nodes(s['rows'])]) for s in self.book]
        events = self.db.execute('SELECT task,stamp,reason,pending FROM events').fetchall()
        body = encode(dict(version=schema.VERSION,settings=self.portable_settings(),events=events,
                           tree=True,widget_fields=True,stamp=self.seen,sheets=sheets))
        with (nullcontext() if switching else self.db):
            self.db.execute('REPLACE INTO snapshot VALUES(1,?,?)',(body,self.base))

    def materialize(self):
        if self.lazy:
            self.load()
            self.lazy = False
            if self.error:
                self.changed()

    def reconcile(self,old,idx):
        for key,t in old.items():
            u = idx.get(key)
            if not u:
                self.db.execute('DELETE FROM events WHERE task=?',(key,))
                continue
            if u['a']!=t['a']:
                self.db.execute("DELETE FROM events WHERE task=? AND reason='任务开始'",(key,))
            if u['b']!=t['b'] or u.get('b_unit')!=t.get('b_unit'):
                self.db.execute("DELETE FROM events WHERE task=? AND reason IN ('即将截止','已到截止时间','任务已逾期')",(key,))
            if u.get('alarms',[])!=t.get('alarms',[]):
                self.db.execute("DELETE FROM events WHERE task=? AND reason IN ('单次提醒','每日提醒','每周提醒','每月提醒')",(key,))
            if u.get('follow')!=t.get('follow') or u.get('state')!=t.get('state'):
                self.db.execute("DELETE FROM events WHERE task=? AND reason='等待跟进'",(key,))
            if u.get('resume_at')!=t.get('resume_at') or flow.state(u)!=flow.state(t):
                self.db.execute("DELETE FROM events WHERE task=? AND reason IN ('恢复提醒','阻碍处理')",(key,))
            if u['paused'] or u['later'] or u.get('blocked') or flow.ended(u) or flow.state(u)=='等待前置任务' or flow.state(u)!=flow.state(t):
                super().ack(u)

    def tasks(self):
        return [dict(t) for t in self.index.values()]

    def reminders(self):
        return list(reminders(self.book).values())

    def find(self,key,book=None):
        for i,s in enumerate(self.book if book is None else book):
            for j,t in enumerate(s['rows']):
                if t['id']==key:
                    return i,j
        return None

    def commit(self,book,remember=True):
        for tab in book:
            if not remember or not any(tab is old for old in self.book):
                flow.sync(tab)
                if remember:
                    count = len(tab['rows'])
                    self.successors(tab)
                    if len(tab['rows'])!=count:
                        flow.sync(tab)
        validate(book)
        idx = indexed(book)
        old = reminders(self.book) if hasattr(self,'index') else {}
        with self.db:
            self.reconcile(old,reminders(book))
            self.journal(book)
        if remember:
            self.history = (self.history+[self.book])[-40:]
            self.future.clear()
        self.book,self.index = book,idx
        self.active = min(self.active,len(book)-1)
        self.rev += 1
        self.dirty = True
        self.due = time.monotonic()+.35
        self.changed()

    def change(self,fn):
        self.materialize()
        book = deepcopy(self.book)
        fn(book[self.active])
        if book!=self.book:
            self.commit(book)

    def undo(self,redo=False):
        src,dst = (self.future,self.history) if redo else (self.history,self.future)
        if src:
            previous = self.book
            self.commit(deepcopy(src[-1]),False)
            dst.append(previous)
            src.pop()

    def save(self,t,reset=False,nested=False):
        self.materialize()
        if hasattr(self,'batch'):
            self.batch.append(dict(t))
            return
        book = deepcopy(self.book)
        t = deepcopy(t)
        t.pop('blocked',None)
        loc = self.find(t['id'])
        if loc:
            i,j = loc
            book[i]['rows'][j].update(t)
        else:
            book[self.active]['rows'].append(dict(t))
        self.commit(book)

    def advance(self,n):
        if any(flow.state(t)=='等待开始时间' and t['a'] is not None and t['a']<=n for t in self.index.values()):
            self.materialize()
            book = deepcopy(self.book)
            for tab in book:
                flow.sync(tab)
            if book!=self.book:
                self.commit(book,False)

    def update_task(self,key,fn):
        self.materialize()
        loc = self.find(key)
        if not loc:
            raise ValueError('该任务已删除。')
        book = deepcopy(self.book)
        i,j = loc
        fn(book[i],book[i]['rows'][j])
        if book!=self.book:
            self.commit(book)

    def set_state(self,t,name,reason='',result='',source='手动'):
        self.update_task(t['id'],lambda s,x:flow.transition(s,x,name,result,reason,source))

    def finish(self,t):
        self.materialize()
        task = self.index[t['id']]
        self.set_state(task,'正常执行' if flow.ended(task) else '成功',source='快速切换')

    def successors(self,tab):
        for task in list(tab['rows']):
            if (not task['done'] or not task['repeat'] or task['b'] is None or task.get('child')
                    or self.index.get(task['id'],{}).get('done')):
                continue
            self.batch = []
            try:
                task['done'] = False
                toggle(self,task,now())
                for u in self.batch:
                    if u['id']!=task['id']:
                        for field in ('history','archive','state','ended','progress','derived','pos','run','result',
                                      'first_start','finished_at','reason','end_reason','since','resume_at','stopped_progress'):
                            u.pop(field,None)
                        tab['rows'].insert(tab['rows'].index(task)+1,u)
            finally:
                del self.batch

    def delete(self,t):
        self.materialize()
        i,_ = self.find(t['id'])
        book = deepcopy(self.book)
        flow.remove(book[i],{t['id']},False)
        self.commit(book)

    def ack(self,t):
        self.materialize()
        with self.db:
            if self.db.execute('UPDATE events SET pending=0 WHERE task=? AND pending=1',(t['id'],)).rowcount:
                self.touch()

    def record(self,t,stamp,reason):
        self.materialize()
        with self.db:
            super().ack(t)
            self.db.execute('INSERT INTO events VALUES(?,?,?,1)',(t['id'],stamp,reason))
            if t['later']:
                i,j = self.find(t['id'])
                book = deepcopy(self.book)
                book[i]['rows'][j]['later'] = 0
                self.commit(book,False)
            else:
                self.touch()

    def launch(self):
        self.writing = self.rev
        self.job = self.pool.submit(stage,self.package(),self.path,self.base,self.backups)

    def collect(self):
        job,self.job = self.job,None
        tmp,sha = job.result()
        try:
            # 替换与日志清除之间崩溃时，启动可识别已经写入的版本。
            with self.db:
                self.db.execute('UPDATE pending SET candidate=?',(sha,))
            guard(self.path,self.base)
            if self.base:
                os.replace(tmp,self.path)
            else:
                tmp.rename(self.path)
            self.base = sha
            self.seen = stamp(self.path)
            mirror(self.path,self.backups,sha)
            with self.db:
                if self.rev==self.writing:
                    self.db.execute('DELETE FROM pending')
                    self.snapshot()
                    self.save_device()
                    self.dirty = False
                else:
                    self.db.execute("UPDATE pending SET base=?,candidate=''",(sha,))
            self.error = ''
        finally:
            tmp.unlink(missing_ok=True)

    def flush(self):
        try:
            while self.job or self.dirty:
                if not self.job:
                    self.launch()
                self.collect()
            return True
        except Exception as exc:
            self.error = str(exc)
            return False

    def tick(self,editing=False):
        clock = time.monotonic()
        try:
            if self.job and self.job.done():
                self.collect()
            if self.job or clock<self.retry:
                return
            if self.dirty:
                if clock>=self.due:
                    self.launch()
            elif clock>=self.poll and not editing:
                self.poll = clock+3
                if stamp(self.path)!=self.seen:
                    self.reload()
        except Exception as exc:
            self.error = str(exc)
            self.retry = clock+5

    def reload(self):
        if self.dirty or self.job:
            raise RuntimeError('仍有本地修改未写入，已停止外部重载。')
        before = digest(self.path)
        book = read(self.path)
        guard(self.path,before)
        idx = indexed(book)
        mirror(self.path,self.backups,before)
        self.adopt(book,before)
        self.lazy = False
        self.book,self.index,self.base = book,idx,before
        self.active = min(self.active,len(book)-1)
        self.seen = stamp(self.path)
        self.history.clear()
        self.future.clear()
        self.memos_changed()
        self.error = ''
        if any([s.pop('needs_ids',False) for s in self.book]):
            self.commit(self.book,False)
        else:
            self.snapshot()
        self.changed()

    def resolve(self):
        if self.job:
            self.collect()
        if self.dirty:
            if not self.flush():
                raise RuntimeError(self.error)
        elif self.path.exists():
            try:
                self.reload()
            except zipfile.BadZipFile as exc:
                self.base = digest(self.path)
                self.restore(exc)
        else:
            self.restore('文件已移除')
            if not self.flush():
                raise RuntimeError(self.error)

    def keep_local(self):
        if self.job:
            raise RuntimeError('正在校验，请稍后重试。')
        if self.path.with_name('~$'+self.path.name).exists():
            raise PermissionError('请先关闭外部编辑器。')
        if self.path.exists():
            other = self.path.with_name('外部版本-%d.xlsx'%time.time_ns())
            self.path.rename(other)
        self.base = ''
        self.commit(self.book,False)
        if not self.flush():
            raise RuntimeError(self.error)

    def settle(self):
        self.materialize()
        if not self.flush():
            raise RuntimeError('当前工作簿未保存，已停止切换。'+self.error)
        guard(self.path,self.base)

    def preview(self,path,directory=None):
        """只读候选工作簿，尚不写入本机缓存或修改当前任务。"""
        path = Path(path).resolve()
        if path.suffix.lower()!='.xlsx' or not path.is_file():
            raise ValueError('请选择可读取的拾时 .xlsx 工作簿。')
        sha = digest(path)
        guard(path,sha)
        try:
            book = read(path,directory,strict=True)
        except (zipfile.BadZipFile,KeyError,TypeError,IndexError) as exc:
            raise ValueError('工作簿损坏或结构不完整：'+str(exc)) from exc
        guard(path,sha)
        data = book[0].get('workspace')
        warnings = []
        if data is None:
            data = book[0]['workspace'] = dict(settings=deepcopy(DEFAULT),book_id=schema.uid(),
                                              events=[],active=book[0]['sid'])
            if 'legacy_memos' in book[0]:
                data['memos'] = book[0].pop('legacy_memos')
            warnings.append('早期文件只能恢复文件中实际保存的内容。')
        if any(s.get('upgrade_status') for s in book):
            warnings.append('旧版结构将先备份，再升级。')
        if any(s.get('renumber') for s in book):
            warnings.append('层级编号与排序不符，将按父任务 ID 和同级顺序重新生成。')
        if data.get('active') not in {s['sid'] for s in book}:
            warnings.append('原工作表不存在，将显示第一张工作表。')
            data['active'] = book[0]['sid']
            book[0]['needs_ids'] = True
        for tab in book:
            if any(t['title'] and ('pos' not in t or 'run' not in t) for t in tab['rows']):
                flow.normalize(tab['rows'])
                tab['needs_ids'] = True
            for name,pattern in tab.get('templates',{}).items():
                if not isinstance(name,str) or not name.strip() or not isinstance(pattern,list) or not pattern:
                    raise ValueError('模板名称或内容无效。')
                if not all(t.get('id') and t.get('title') for t in pattern):
                    raise ValueError('模板任务缺少 ID 或名称：'+name)
        tasks = indexed(book)
        cfg = data.get('settings',{})
        resources = {r['id'] for t in tasks.values() for r in t.get('resources',[])}
        for t in tasks.values():
            for item in t.get('history',[]):
                if not isinstance(item,dict) or item.get('task_id',t['id'])!=t['id']:
                    raise ValueError('任务历史关联无效：'+t['title'])
            if t.get('child') and t['child'] not in tasks:
                raise ValueError('重复任务后继不存在：'+t['title'])
            if any(k not in resources for k in t.get('hidden_resources',[])+
                   ([t['preferred_resource']] if t.get('preferred_resource') else [])):
                warnings.append('部分继承资源已不在文件中，请检查资源设置。')
        for group in ('tables','root_views'):
            for state in cfg.get(group,{}).values():
                if any(state.get(f) and state[f] not in tasks for f in ('focus','selected')):
                    warnings.append('部分视图定位目标已不存在，将忽略失效定位。')
        children = sum(bool(t.get('parent')) for t in tasks.values())
        reminders = sum(len(t.get('alarms',[]))+len(t.get('follow',[]))+bool(t.get('resume_at'))
                        for t in tasks.values())
        summary = (f"工作表 {len(book)} 张    任务及分类 {len(tasks)} 项（下级 {children} 项）\n"
                   f"便利贴 {len(data.get('memos',[]))} 条    独立及跟进提醒 {reminders} 条\n"
                   f"提醒执行记录 {len(data.get('events',[]))} 条    资源 {len(resources)} 项\n"
                   +'\n'.join(dict.fromkeys(warnings or ['检查通过'])))
        return dict(path=path,sha=sha,book=book,summary=summary)

    def import_book(self,preview,restore=True):
        self.settle()
        source = preview['path']
        guard(source,preview['sha'])
        if not restore and source==self.path.resolve():
            return
        target = source
        book = deepcopy(preview['book'])
        upgrade = any(s.get('needs_ids') for s in book)
        if restore:
            directory = self.root/'工作簿'
            directory.mkdir(exist_ok=True)
            target = directory/source.name
            n = 1
            while target.exists() or target==self.path:
                n += 1
                target = directory/(source.stem+' ('+str(n)+').xlsx')
        elif (self.root/'历史备份').resolve() in source.parents:
            raise ValueError('历史备份请使用完整恢复，不能作为活动文件直接改写。')
        if upgrade:
            backup_original(source,preview['sha'],self.backup_dir(source),
                            '结构升级前-'+preview['sha'][:16]+'.xlsx')
        self._install(book,target,preview,restore or upgrade,restore)

    def open_book(self,path):
        self.settle()
        self.import_book(self.preview(path),False)

    def new_book(self,path):
        self.settle()
        tab = sheet()
        tab['workspace'] = dict(book_id=schema.uid(),settings=deepcopy(DEFAULT),active=tab['sid'],events=[])
        self._install([tab],Path(path).resolve())

    def save_as(self,path):
        self.settle()
        book = deepcopy(self.package())
        book[0]['workspace']['book_id'] = schema.uid()
        self._install(book,Path(path).resolve())

    def _install(self,book,target,preview=None,write=True,restore=False):
        """在副本上准备运行状态。文件和 SQLite 均成功后才发布新的活动引用。"""
        replacing = preview is not None and target==preview['path']
        expected = preview['sha'] if replacing else ''
        if (self.root/'历史备份').resolve() in target.parents:
            raise ValueError('请选择历史备份目录以外的工作位置。')
        if target.suffix.lower()!='.xlsx' or not target.parent.is_dir():
            raise ValueError('请选择有效的 .xlsx 保存位置。')
        if not replacing and target.exists():
            raise FileExistsError('目标文件已存在，请使用新名称。')
        guard(target,expected)
        candidate = copy(self)
        candidate.path,candidate.backups = target,self.backup_dir(target)
        candidate.history,candidate.future = [],[]
        candidate.job,candidate.dirty,candidate.lazy = None,False,False
        candidate.rev = 0
        candidate.error = candidate.notice = ''
        candidate.poll = candidate.retry = 0
        candidate.active = 0
        candidate.cfg = dict(directory=str(target.parent),filename=target.name)
        recent = [str(target),str(self.path),*self.cfg.get('recent_books',[])]
        candidate.cfg['recent_books'] = list(dict.fromkeys(recent))[:12]
        points = list(self.cfg.get('restore_points',[]))
        if restore:
            name = '恢复前-'+datetime.now().strftime('%Y%m%d-%H%M%S-')+self.base[:12]+'.xlsx'
            backup_original(self.path,self.base,self.backups,name)
            points.insert(0,[str(self.backups/name),str(self.path)])
        candidate.cfg['restore_points'] = points[:20]
        for s in book:
            s.pop('needs_ids',None)
        tmp = undo = None
        published = False
        try:
            if write:
                tmp = prepare(book,target.parent)
                if replacing:
                    undo = temporary(target.parent)
                    shutil.copyfile(target,undo)
                    if digest(undo)!=expected:
                        raise RuntimeError('升级前源文件已变化。')
            candidate.base = digest(tmp) if write else expected
            candidate.book,candidate.index = book,indexed(book)
            # adopt 与 snapshot 共用本事务，不允许嵌套提交。
            with self.db:
                candidate.adopt(book,'',switching=True)
                candidate.save_device()
                guard(self.path,self.base)
                if preview:
                    guard(preview['path'],preview['sha'])
                guard(target,expected)
                if write:
                    if replacing:
                        os.replace(tmp,target)
                    else:
                        tmp.rename(target)
                    published = True
                guard(target,candidate.base)
                candidate.seen = stamp(target)
                candidate.snapshot(switching=True)
                mirror(target,candidate.backups,candidate.base)
            self.__dict__.update(candidate.__dict__)
        except Exception:
            if published and digest(target)==candidate.base:
                if undo:
                    os.replace(undo,target)
                else:
                    target.rename(tmp)
            raise
        finally:
            for item in (tmp,undo):
                if item:
                    item.unlink(missing_ok=True)

    def relocate(self,directory):
        target = Path(directory)/self.path.name
        if target==self.path:
            return
        if target.exists():
            raise ValueError('该目录已有同名文件，未覆盖。请选择其他文件夹。')
        if not self.flush():
            raise RuntimeError(self.error)
        guard(self.path,self.base)
        self.materialize()
        tmp = prepare(self.package(),target.parent)
        try:
            guard(self.path,self.base)
            tmp.rename(target)
            self.settings(directory=str(target.parent),filename=target.name)
            self.path = target
            self.backups = self.backup_dir(target)
            self.base = digest(target)
            mirror(target,self.backups,self.base)
            self.seen = stamp(target)
            self.snapshot()
        finally:
            tmp.unlink(missing_ok=True)
