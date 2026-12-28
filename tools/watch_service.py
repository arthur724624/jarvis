"""Explicit foreground supervisor. No installation or automatic startup."""
import argparse, subprocess, sys, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def supervise(launch,delay=time.sleep):
    for attempt in range(4):
        try:
            with launch() as child:
                try:
                    code=child.wait()
                except KeyboardInterrupt:
                    # Ctrl+C goes to the whole foreground console group.
                    try:
                        child.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        child.terminate()
                    return 0
        except KeyboardInterrupt:
            return 0
        if code in (0,130,-2,-1073741510,3221225786):
            return 0
        if attempt<3:
            print('Unexpected exit',code,'retry in',4<<attempt,'seconds',flush=True)
            delay(4<<attempt)
    print('Stopped after repeated failure. Offline diagnostics: python -B server.py --safe-mode')
    return 1


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',action='store_true',required=True,help='start the real service without opening a browser')
    parser.parse_args()
    raise SystemExit(supervise(lambda:subprocess.Popen([sys.executable,'-B',str(ROOT/'server.py'),'--no-browser'],cwd=ROOT)))
