"""Compile in an isolated tree with a disposable debug key."""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil, subprocess, sys

root=Path(__file__).resolve().parents[1]
with TemporaryDirectory() as folder:
    work=Path(folder)
    (work/'android').mkdir()
    for name in ('android/AndroidManifest.xml','android/Main.java','android/build.py','phone.html'):
        shutil.copyfile(root/name,work/name)
    subprocess.run([sys.executable,'-B','android/build.py'],cwd=work,check=True,timeout=160)
    assert (work/'.local-ai/android/Jarvis-Direct.apk').stat().st_size>0
