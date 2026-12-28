"""Approximate executable-line coverage, CPython 3.12+ sys.monitoring.
Includes module initialization, child threads and definitions but not subprocesses.
"""
import os, sys, unittest, types, dis
from pathlib import Path

if '--help' in sys.argv:
    print('line_coverage.py [--voice] [--missing]')
    raise SystemExit
ROOT=Path(__file__).resolve().parents[1]
for key in list(os.environ):
    if key.startswith(('JARVIS_', 'ANTHROPIC_', 'OLLAMA_', 'GOOGLE_ROUTES_')):
        os.environ.pop(key)
sys.path.insert(0,str(ROOT))
modules=['server','agents','missions','planner','reasoning','local_ai','dispatch','desktop','dialogue',
         'companion','vault','pulse','personal','semantic','learning','knowledge','flight','research',
         'sentinel','traffic','awareness','builder','webapp','project_bundle','vision','duplex',
         'local_speech','speech_bridge','voice_worker']
voice='--voice' in sys.argv
if voice:
    modules=['voice_worker','local_speech','duplex']
else:
    modules.extend(['availability','studio','advice','engine246'])
paths={str(ROOT/(m+'.py')):m for m in modules}

def lines(code):
    result={i.positions.lineno for i in dis.get_instructions(code)
            if i.positions.lineno and i.opname not in ('RESUME','RETURN_GENERATOR','CACHE','EXTENDED_ARG')}
    for child in code.co_consts:
        if isinstance(child,types.CodeType):
            result.update(lines(child))
    return result

def measure():
    m=sys.monitoring
    slot=m.COVERAGE_ID
    totals={name:lines(compile(Path(path).read_bytes(),path,'exec')) for path,name in paths.items()}
    covered={name:set() for name in totals}
    def record(code,line):
        name=paths.get(code.co_filename)
        if name is not None:
            covered[name].add(line)
        return m.DISABLE
    m.use_tool_id(slot,'genesis-line-count')
    try:
        m.register_callback(slot,m.events.LINE,record)
        m.set_events(slot,m.events.LINE)
        suite=unittest.defaultTestLoader.discover(str(ROOT),pattern='test_voice.py' if voice else 'test_*.py')
        result=unittest.TextTestRunner().run(suite)
    finally:
        m.set_events(slot,0)
        m.register_callback(slot,m.events.LINE,None)
        m.free_tool_id(slot)
    if not result.testsRun or not result.wasSuccessful():
        raise SystemExit(1)
    count=total=0
    for name,source in totals.items():
        n=len(covered[name]&source)
        count+=n
        total+=len(source)
        print(name,n,len(source))
        if '--missing' in sys.argv:
            print('Uncovered',name,','.join(map(str,sorted(source-covered[name]))))
    print('Approx. monitored lines:',count,'/',total,round(count*100/total,2),'%')
    if not voice:
        extra=('availability','studio','advice','engine246')
        old=count-sum(len(covered[k]&totals[k]) for k in extra)
        base=total-sum(len(totals[k]) for k in extra)
        n=sum(len(covered[k]&totals[k]) for k in extra[1:])
        new=sum(len(totals[k]) for k in extra[1:])
        print('New modules:',n,'/',new,round(n*100/new,2),'%')
        print('Comparable 29 modules:',old,'/',base,round(old*100/base,2),'%')
    if not covered['voice_worker' if voice else 'server']:
        raise SystemExit('No line data for server.py')

if __name__=='__main__':
    measure()
