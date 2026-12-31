"""Inspect the Windows candidate before uploading a CI artifact."""
import re
import sys
from pathlib import Path
from PyInstaller.archive.readers import CArchiveReader

exe = Path(__file__).resolve().parents[1]/'dist'/'ShishiEdit.exe'
archive = CArchiveReader(str(exe))
forbidden = re.compile(r'\.(xls\w*|db\w*|sqlite\w*|csv|bak|log|pem|key|pfx|ttf|otf|md)$|lib(ssl|crypto)-1[_-]',re.I)
paths = {str(Path.home()), str(exe.parents[1])}
patterns = [(path.lower().replace('\\', sep)+sep).encode(enc) for path in paths
            for sep in ('\\','/') for enc in ('utf8','utf-16le')]

def check(name, data, module_name=False):
    if (not module_name and forbidden.search(name)) or name.startswith(('test_', 'tools.smoke', 'tools.screenshots')):
        raise SystemExit('Unexpected file: '+name)
    blob = (name.encode()+data).lower()
    if any(value in blob for value in patterns):
        raise SystemExit('Local path found in '+name)

modules = 0
for name in archive.toc:
    check(name,archive.extract(name))
    if name.lower().endswith('.pyz'):
        pyz = archive.open_embedded_archive(name)
        for module in pyz.toc:
            check(module,pyz.extract(module,raw=True) or b'', module_name=True)
            modules += 1
if not modules:
    sys.exit('Missing module archive')
print('Checked',len(archive.toc),'archive entries and',modules,'modules')
print('Runtime DLLs:',', '.join(k for k in archive.toc if k.lower().endswith('.dll')
      and not k.lower().startswith(('api-ms-','pyside6\\plugins'))))
