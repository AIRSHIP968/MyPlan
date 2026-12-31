"""Build a local Windows candidate. No publishing or data directory collection."""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
version = (root/'VERSION').read_text('ascii').strip()
if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
    raise SystemExit('Expected VERSION in X.Y.Z form')
number = tuple(map(int,version.split('.'))) + (0,)
work = root/'build'
work.mkdir(exist_ok=True)
info = work/'version.txt'
info.write_text(f"""VSVersionInfo(
 ffi=FixedFileInfo(filevers={number},prodvers={number},mask=63,flags=0,OS=0x40004,fileType=1,subtype=0,date=(0,0)),
 kids=[StringFileInfo([StringTable('040904b0', [
 StringStruct('ProductName','MyPlan'),StringStruct('FileDescription','MyPlan'),
 StringStruct('FileVersion','{version}'),StringStruct('ProductVersion','{version}'),
 StringStruct('OriginalFilename','ShishiEdit.exe')])]),
 VarFileInfo([VarStruct('Translation',[1033,1200])])])""", encoding='ascii')
subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--noupx',
                '--windowed','--onefile','--name','ShishiEdit','--version-file',str(info),
                '--specpath',str(work),'main.py'],cwd=root,check=True)
exe = root/'dist'/'ShishiEdit.exe'
digest = hashlib.sha256(exe.read_bytes()).hexdigest()
(exe.parent/'SHA256SUMS.txt').write_text(f'{digest}  {exe.name}\n',encoding='ascii')
print('MyPlan',version,digest)
