"""Run from the project root. Only generated data is used."""
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from PySide6.QtWidgets import QApplication
from PySide6.QtNetwork import QLocalSocket
from test_portable import session
from tasks import new
from workbook import NAME, read


class Smoke(unittest.TestCase):
    def test_autosave(self):
        with TemporaryDirectory() as tmp:
            with session(tmp) as p:
                self.assertFalse(p.index)
                parent = dict(new(), title='展览')
                child = dict(new(), title='布展', parent=parent['id'])
                leaf = dict(new(), title='清单', parent=child['id'])
                extra = dict(new(), title='临时')
                for task in (parent, child, leaf, extra):
                    p.save(task)
                p.save(dict(leaf, title='展品清单'))
                p.delete(extra)
                deadline = time.monotonic() + 15
                while (p.dirty or p.job) and time.monotonic() < deadline:
                    p.tick()
                    time.sleep(.05)
                self.assertFalse(p.dirty or p.job or p.error, p.error)
                self.assertEqual(len(read(p.path)[0]['rows']), 3)
            with session(tmp) as fresh:
                self.assertEqual(fresh.index[leaf['id']]['title'], '展品清单')
                self.assertEqual(fresh.index[leaf['id']]['parent'], child['id'])
                self.assertEqual(fresh.index[child['id']]['parent'], parent['id'])
                self.assertNotIn(extra['id'], fresh.index)

    def test_frozen(self):
        with TemporaryDirectory() as tmp:
            exe = Path(tmp)/'ShishiEdit.exe'
            shutil.copyfile(root/'dist'/exe.name, exe)
            user = 'Demo'+uuid4().hex
            env = dict(os.environ, LOCALAPPDATA=tmp, APPDATA=tmp, USERNAME=user,
                       PATH=str(Path(os.environ['SystemRoot'])/'System32'))
            for key in ('PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','QT_PLUGIN_PATH'):
                env.pop(key, None)
            book = Path(tmp)/'ShishiReminder'/NAME
            process = subprocess.Popen([str(exe)], cwd=tmp, env=env)
            try:
                for _ in range(200):
                    self.assertIsNone(process.poll())
                    sock = QLocalSocket()
                    sock.connectToServer('ShishiReminder-'+user)
                    if sock.waitForConnected(200):
                        self.assertTrue(sock.waitForReadyRead(15000))
                        self.assertEqual(bytes(sock.readAll()), b'plan1')
                        break
                    time.sleep(.15)
                else:
                    self.fail('No startup response')
                self.assertFalse(read(book)[0]['rows'])
                subprocess.run([str(exe)], cwd=tmp, env=env, timeout=45, check=True)
                self.assertIsNone(process.poll())
            finally:
                if process.poll() is None:
                    subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],
                                   check=True,stdout=subprocess.DEVNULL)
                process.wait(timeout=15)
                # Windows may retain an image handle briefly after taskkill returns.
                for attempt in range(50):
                    try:
                        exe.unlink()
                        break
                    except PermissionError:
                        if attempt == 49:
                            raise
                        time.sleep(.1)


if __name__ == '__main__':
    app = QApplication([])
    suite = unittest.defaultTestLoader.loadTestsFromNames([
        '__main__.Smoke', 'test_lifecycle.Lifecycle.test_widget',
        'test_lifecycle.Lifecycle.test_reminders_export',
        'test_transfer.Transfer.test_restore', 'test_portable.Portable.test_export_clean'])
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
