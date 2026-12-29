"""Window control with real Windows controls on a separate, invisible desktop. The user's own windows are neither listed nor touched."""
import ctypes as ct
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock,patch

import desktop as d
import knowledge

PAGE,PASSWORD,READONLY,DISABLED=0xC4,0x20,0x800,0x08000000
# Another program with one window and the wanted controls. It reports its handles, then every button that is pressed.
PROGRAM="""
import ctypes as ct,json,os,sys,threading
from ctypes import wintypes as wt
limit=threading.Timer(60,os._exit,(0,));limit.daemon=True;limit.start()  # Even if the test is killed, nothing stays behind.
desk,title,shown,controls=json.loads(sys.argv[1])
u=ct.WinDLL('user32')
u.CreateDesktopW.restype=u.CreateWindowExW.restype=wt.HWND
u.CreateDesktopW.argtypes=[wt.LPCWSTR,ct.c_void_p,ct.c_void_p,wt.DWORD,wt.DWORD,ct.c_void_p]
u.SetThreadDesktop.argtypes=[wt.HANDLE]
u.CreateWindowExW.argtypes=[wt.DWORD,wt.LPCWSTR,wt.LPCWSTR,wt.DWORD,*[ct.c_int]*4,wt.HWND,wt.HMENU,wt.HINSTANCE,ct.c_void_p]
u.DefWindowProcW.restype=ct.c_ssize_t
u.DefWindowProcW.argtypes=message=[wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM]
Proc=ct.WINFUNCTYPE(ct.c_ssize_t,*message)
@Proc
def answer(h,msg,a,b):
    if msg==0x111 and a>>16==0:print(b,flush=True)
    return u.DefWindowProcW(h,msg,a,b)
class Kind(ct.Structure):
    _fields_=[('style',wt.UINT),('proc',Proc),('a',ct.c_int),('b',ct.c_int),*[(k,wt.HANDLE) for k in 'cdef'],('menu',wt.LPCWSTR),('name',wt.LPCWSTR)]
assert u.SetThreadDesktop(u.CreateDesktopW(desk,None,None,0,0x10000000,None))
u.RegisterClassW(ct.byref(Kind(proc=answer,name='JarvisStage')))
top=u.CreateWindowExW(0,'JarvisStage',title,0xCF0000,0,0,400,300,None,None,None,None)
made=[top]+[u.CreateWindowExW(0,name,text,0x50000000|style,0,30*i,200,25,top,None,None,None) for i,(name,text,style) in enumerate(controls)]
if shown:u.ShowWindow(wt.HWND(top),4)
print(json.dumps(made),flush=True)
msg=wt.MSG()
while u.GetMessageW(ct.byref(msg),None,0,0)>0:
    u.TranslateMessage(ct.byref(msg));u.DispatchMessageW(ct.byref(msg))
"""


@unittest.skipUnless(os.name=='nt','Windows only')
class Stage(unittest.TestCase):
    """Windows of another program on a desktop of their own."""
    def setUp(self):
        self.u=ct.WinDLL('user32')
        self.u.CreateDesktopW.restype=wt.HANDLE
        self.u.CreateDesktopW.argtypes=[wt.LPCWSTR,ct.c_void_p,ct.c_void_p,wt.DWORD,wt.DWORD,ct.c_void_p]
        self.u.SetThreadDesktop.argtypes=self.u.CloseDesktop.argtypes=[wt.HANDLE]
        self.name=f'jarvis-test-{os.getpid()}-{time.monotonic_ns()}'
        self.desk=self.u.CreateDesktopW(self.name,None,None,0,0x10000000,None)
        if not self.desk:
            self.skipTest('no separate desktop on this machine')
        self.addCleanup(self.u.CloseDesktop,self.desk)
        self.enterContext(patch.object(d,'stop_event',threading.Event()))

    def show(self,title,*controls,shown=True):
        program=subprocess.Popen([sys.executable,'-B','-c',PROGRAM,json.dumps([self.name,title,shown,controls])],stdout=subprocess.PIPE)
        self.addCleanup(program.stdout.close)
        self.addCleanup(program.wait,5)
        self.addCleanup(program.kill)
        self.program=program
        return json.loads(program.stdout.readline())

    def on(self,fn,*args):
        """Run on a thread that belongs to the stage, so that Windows lists only the windows there."""
        result=[]
        def work():
            self.u.SetThreadDesktop(self.desk)
            try:
                result.extend((fn(*args),None))
            except Exception as exc:
                result.extend((None,exc))
        worker=threading.Thread(target=work)
        worker.start()
        worker.join()
        if result[1]:
            raise result[1]
        return result[0]

    def notepad(self,*controls):
        """The same window, reported as Notepad. The real program would open on the user's desktop."""
        made=self.show('无标题',*controls)
        real=d.windows
        self.enterContext(patch.object(d,'windows',lambda:[dict(w,app='Notepad') for w in real()]))
        return made,self.on(d.windows)[0]

    def text(self,handle):
        return self.on(d.note_contents,handle)


class Windows(Stage):
    def test_only_visible_windows_and_no_handles_for_the_page(self):
        self.show('Report')
        self.show('Hidden helper',shown=False)
        rows=self.on(d.windows)
        self.assertEqual([r['title'] for r in rows],['Report'])
        self.assertEqual(self.on(d.handle,dict(op='windows')),[dict(id=rows[0]['id'],title='Report',app=rows[0]['app'])])
        self.assertEqual(self.on(d.current,rows[0]['id'])['hwnd'],rows[0]['hwnd'])
        with self.assertRaises(ValueError):
            self.on(d.current,'gone')

    def test_window_states_are_read_back(self):
        self.show('Report')
        win=self.on(d.windows)[0]
        handle=wt.HWND(win['hwnd'])
        for verb,state in (('minimize','IsIconic'),('restore',None),('maximize','IsZoomed')):
            self.assertTrue(self.on(d.window_action,win,verb)['verified'],verb)
            if state:
                self.assertTrue(getattr(self.u,state)(handle),verb)
        # A window on another desktop can never come to the front, and that is said.
        self.assertFalse(self.on(d.window_action,win,'focus')['verified'])
        for verb in ('close','', None):
            with self.assertRaises(ValueError):
                self.on(d.window_action,win,verb)

    def test_a_stopped_job_changes_nothing(self):
        self.show('Report')
        win=self.on(d.windows)[0]
        d.stop_event.set()
        with self.assertRaisesRegex(ValueError,'已停止'):
            self.on(d.window_action,win,'minimize')
        self.assertFalse(self.u.IsIconic(wt.HWND(win['hwnd'])))


class Notes(Stage):
    def test_text_is_appended_and_read_back(self):
        (_,edit),win=self.notepad(('Edit','',PAGE))
        self.assertTrue(self.on(d.append_note,win,'第一行')['verified'])
        self.assertTrue(self.on(d.append_note,win,'second\r\nthird')['verified'])
        self.assertEqual(self.text(edit),'第一行\nsecond\nthird')
        for wrong in ('','  ','x'*4001,'a\0b',None):
            with self.assertRaises(ValueError):
                self.on(d.append_note,win,wrong)
        self.assertEqual(self.text(edit),'第一行\nsecond\nthird')

    def test_an_unclear_editor_is_left_alone(self):
        (_,a,b),win=self.notepad(('Edit','one',PAGE),('Edit','find',0))
        with self.assertRaisesRegex(ValueError,'唯一'):
            self.on(d.append_note,win,'x')
        self.assertEqual((self.text(a),self.text(b)),('one','find'))
        with self.assertRaisesRegex(ValueError,'记事本'):
            self.on(d.append_note,dict(win,app='winword'),'x')

    def test_a_change_in_between_stops_the_input(self):
        (_,edit),win=self.notepad(('Edit','draft',PAGE))
        with patch.object(d,'check',lambda:d.editor_message(edit,12,0,ct.c_wchar_p('typed by the user'))):
            with self.assertRaisesRegex(ValueError,'已改变'):
                self.on(d.append_note,win,'x')
        self.assertEqual(self.text(edit),'typed by the user')

    def test_another_document_or_a_lost_part_is_never_reported_as_done(self):
        (_,edit),win=self.notepad(('Edit','draft',PAGE))
        with patch.object(d,'note_editor',side_effect=[edit,edit,edit+1]),self.assertRaisesRegex(ValueError,'已改变'):
            self.on(d.append_note,win,'x')
        self.assertEqual(self.text(edit),'draft')
        self.on(d.editor_message,edit,0xC5,8)
        answer=self.on(d.append_note,win,'a longer line')
        self.assertEqual((answer['verified'],'未通过核对' in answer['message']),(False,True))

    def test_a_very_long_document_is_refused(self):
        (_,edit),win=self.notepad(('Edit','',PAGE))
        self.on(d.editor_message,edit,0xC5,300000)
        self.on(d.editor_message,edit,12,0,ct.c_wchar_p('长'*150001))
        with self.assertRaisesRegex(ValueError,'过大'):
            self.on(d.append_note,win,'x')


class Controls(Stage):
    def setUp(self):
        super().setUp()
        # The accessibility reader runs in PowerShell on the user's desktop, so only the native part is used here.
        self.reader=self.enterContext(patch.object(d,'ps',side_effect=lambda *_:[]))

    def offered(self,win):
        return {row['name'] or 'field':(ident,row) for ident,row in self.on(d.controls,win).items()}

    def test_only_harmless_controls_are_offered(self):
        self.show('Editor',('Edit','',0),('Edit','has text',0),('Edit','',PASSWORD),('Edit','',READONLY),('Button','&Preview',0),
                  ('Button','Bold',3),('Button','Later',DISABLED),('Button','Submit',0),('Button','OK',0),('Button','付款',0),('Static','label',0))
        self.assertEqual(sorted((r['action'],r['name']) for r in self.on(d.controls,self.on(d.windows)[0]).values()),[('fill',''),('invoke','Preview')])
        for title in ('Bank transfer','登录','Setup'):
            with self.assertRaises(ValueError):
                self.on(d.controls,dict(self.on(d.windows)[0],title=title))

    def test_a_field_is_filled_and_a_button_is_pressed(self):
        _,edit,button=self.show('Editor',('Edit','',0),('Button','Preview',0))
        win=self.on(d.windows)[0]
        found=self.offered(win)
        for wrong in ('','two\nlines','x'*1001,5):
            with self.assertRaises(ValueError):
                self.on(d.apply_control,win,dict(control=found['field'][0],text=wrong))
        self.assertTrue(self.on(d.apply_control,win,dict(control=found['field'][0],text='季度报告'))['verified'])
        self.assertEqual(self.text(edit),'季度报告')
        # The field is no longer empty, so the same step finds nothing to fill.
        with self.assertRaisesRegex(ValueError,'找不到'):
            self.on(d.apply_control,win,dict(control=found['field'][0],text='again'))
        # What the program does with the click cannot be read back, and that is said.
        self.assertFalse(self.on(d.apply_control,win,dict(control=found['Preview'][0]))['verified'])
        self.assertEqual(int(self.program.stdout.readline()),button)

    def test_a_replaced_control_is_not_used(self):
        _,button=self.show('Editor',('Button','Preview',0))
        win=self.on(d.windows)[0]
        ident,row=self.offered(win)['Preview']
        with patch.object(d,'controls',return_value={ident:row}):
            self.on(d.editor_message,button,12,0,ct.c_wchar_p('Erase'))
            with self.assertRaisesRegex(ValueError,'已改变'):
                self.on(d.apply_control,win,dict(control=ident))
        self.on(d.editor_message,button,0xF5)
        self.assertEqual(int(self.program.stdout.readline()),button)
        self.program.kill()
        self.assertEqual(self.program.stdout.read(),b'')  # Only the click of this test arrived.

    def test_the_accessibility_reader_acts_and_reports(self):
        self.show('Editor')
        win=self.on(d.windows)[0]
        rows=[dict(id='1',name='Search',action='fill',kind='Edit'),dict(id='2',name='View',action='select',kind='TabItem')]
        self.reader.side_effect=lambda *_:rows
        found=self.offered(win)
        for name,status,verified,text in (('Search','filled',True,'已填入'),('View','selected',True,'已选中'),('View','sent',False,'核对')):
            self.reader.side_effect=[rows,dict(status=status,verified=verified)]
            self.assertIn(text,self.on(d.apply_control,win,dict(control=found[name][0],text='x'))['message'])
        sent=self.reader.call_args.args[0]
        self.assertEqual((sent['op'],sent['name'],sent['title']),('act','View','Editor'))


class Programs(unittest.TestCase):
    def setUp(self):
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(d,'ROOT',self.folder))
        self.enterContext(patch.object(d,'DRAFTS',self.folder/'Jarvis Drafts'))
        self.stop=self.enterContext(patch.object(d,'stop_event',threading.Event()))
        self.enterContext(patch.object(self.stop,'wait'))
        self.spawn=self.enterContext(patch.object(d.subprocess,'Popen'))
        self.open=self.enterContext(patch.object(d.os,'startfile',create=True))
        self.list=self.enterContext(patch.object(d,'windows',return_value=[]))

    def win(self,app,title='x',hwnd=1):
        return dict(id=f'w{hwnd}',hwnd=hwnd,pid=9,title=title,app=app)

    def test_a_started_program_is_found_by_its_new_window(self):
        old,new=self.win('chrome','Old',1),self.win('chrome','New',2)
        self.list.side_effect=[[old],[old],[old,new]]
        answer=d.launch(dict(kind='app',name='Google Chrome',target='Chrome!App'))
        self.assertEqual((answer['verified'],answer['window']),(True,dict(id='w2',title='New',app='chrome')))
        self.assertEqual(self.spawn.call_args.args[0][1],'shell:AppsFolder\\Chrome!App')
        # The only window of a program that was already open.
        self.list.side_effect=None
        self.list.return_value=[old]
        self.assertEqual(d.launch(dict(kind='shortcut',name='Google Chrome',target='C:/chrome.lnk'))['window']['id'],'w1')
        self.open.assert_called_once_with('C:/chrome.lnk')

    def test_two_possible_windows_are_not_guessed(self):
        self.list.return_value=[self.win('chrome','A',1),self.win('chrome','B',2)]
        for before in (self.list.return_value,[]):
            both=iter([before])
            self.list.side_effect=lambda:next(both,self.list.return_value)
            answer=d.launch(dict(kind='shortcut',name='Chrome',target='C:/chrome.lnk'))
            self.assertEqual((answer['verified'],'window' in answer),(False,False))

    def test_a_started_program_can_be_arranged(self):
        self.list.side_effect=[[],[self.win('notepad')]]
        with patch.object(d,'window_action',return_value=dict(verified=False,message='未确认')) as arrange:
            answer=d.launch(dict(kind='system',name='Notepad',target='notepad.exe'),'maximize')
        self.assertEqual((arrange.call_args.args[1],answer['verified'],answer['message']),('maximize',False,'未确认'))
        self.list.side_effect=None
        for row in (dict(kind='system',name='x',target='cmd.exe'),dict(kind='script',name='x',target='a')):
            self.spawn.reset_mock()
            with self.assertRaises(ValueError):
                d.launch(row)
            self.spawn.assert_not_called()

    def test_drafts_are_new_files_with_the_exact_text(self):
        text='周报 <一>\nA & B'
        for app,suffix in (('notepad','.txt'),('word','.docx')):
            with self.subTest(app=app):
                self.list.side_effect=lambda:[self.win('editor',next(self.folder.rglob('*'+suffix)).name)] if list(self.folder.rglob('*'+suffix)) else []
                answer=d.handle(dict(op='execute',confirmed=True,step=dict(op='draft',app=app,text=text)))
                file=next(self.folder.rglob('*'+suffix))
                self.assertTrue(answer['verified'])
                self.assertIn(str(file),answer['message'])
                saved=file.read_text('utf-8-sig') if suffix=='.txt' else '\n'.join(c for _,c in knowledge.sections(file.read_bytes(),suffix))
                self.assertEqual(saved,text)
        self.spawn.assert_called_once()
        self.open.assert_called_once()
        self.list.side_effect=None
        self.spawn.side_effect=OSError
        answer=d.draft('notepad',text)
        self.assertEqual((answer['verified'],len(list(self.folder.rglob('*.txt')))),(False,2))
        for app,wrong in (('paint','x'),('word',''),('word','a\x07b'),('notepad','x'*12001),('notepad',None)):
            with self.assertRaises(ValueError):
                d.draft(app,wrong)

    def test_a_search_goes_to_the_browser_as_text(self):
        d.handle(dict(op='execute',confirmed=True,step=dict(op='search',query='天气 & q=1')))
        self.open.assert_called_once_with('https://www.google.com/search?q=%E5%A4%A9%E6%B0%94+%26+q%3D1')
        for step in (dict(op='search',query=''),dict(op='search',query='x'*401),dict(op='format'),dict(op='launch',app='gone'),
                     dict(op='launch',app='a',verb='close')):
            with self.assertRaises(ValueError):
                d.handle(dict(op='execute',confirmed=True,step=step))
        self.open.assert_called_once()

    def test_steps_reach_the_selected_window(self):
        self.list.return_value=[self.win('notepad',hwnd=3)]
        for step,name in ((dict(op='window',window='w3',verb='focus'),'window_action'),(dict(op='control',window='w3',control='c'),'apply_control'),
                          (dict(op='append',window='w3',text='t'),'append_note')):
            with patch.object(d,name,return_value=dict(verified=True)) as run:
                self.assertTrue(d.handle(dict(op='execute',confirmed=True,step=step))['verified'])
                self.assertEqual(run.call_args.args[0]['hwnd'],3)
        with patch.object(d,'controls',return_value={'c':dict(id='secret',name='Find',action='fill',kind='Edit')}):
            self.assertEqual(d.handle(dict(op='controls',window='w3')),[dict(id='c',name='Find',action='fill',kind='Edit')])

    def test_one_confirmed_job_at_a_time(self):
        step=dict(op='search',query='x')
        for wrong in (dict(op='execute',step=step),dict(op='execute',step=step,confirmed='yes'),dict(op='erase',step=step,confirmed=True)):
            with self.assertRaises(ValueError):
                d.handle(wrong)
        with d.run_lock:
            with self.assertRaisesRegex(ValueError,'进行中'):
                d.handle(dict(op='execute',step=step,confirmed=True))
        self.open.assert_not_called()
        d.handle(dict(op='execute',step=step,confirmed=True))
        self.open.assert_called_once()

    @unittest.skipUnless(os.name=='nt','Windows only')
    def test_f8_stops_a_running_job(self):
        pressed=threading.Event()
        def keys(code):
            return 0x8000 if code==0x77 and pressed.is_set() else 0
        def slow(step):
            pressed.set()
            self.until(self.stop.is_set)
        with patch.object(d.ct.windll.user32,'GetAsyncKeyState',keys),patch.object(d,'dispatch',slow):
            with self.assertRaisesRegex(ValueError,'已停止'):
                d.handle(dict(op='execute',step={},confirmed=True))
        self.assertFalse(d.run_lock.locked())

    def until(self,ready):
        end=time.monotonic()+3
        while not ready():
            self.assertLess(time.monotonic(),end)
            time.sleep(.01)

    def test_the_program_list_leaves_out_risky_entries(self):
        menu=self.folder/'Microsoft/Windows/Start Menu/Programs'
        menu.mkdir(parents=True)
        for name in ('Paint','Uninstall Paint','Windows PowerShell','重置设置'):
            (menu/(name+'.lnk')).write_bytes(b'x')
        with patch.object(d,'catalog',{}),patch.dict(d.os.environ,dict(APPDATA=str(self.folder),ProgramData=str(self.folder/'none'))):
            with patch.object(d,'ps',side_effect=OSError):
                self.assertEqual([a['name'] for a in d.handle(dict(op='apps'))],['Calculator','Notepad','Paint'])
            rows=[dict(kind='app',name='Good',target='A!B'),dict(kind='app',name='Odd',target='-x'),dict(kind='app',name='Quote',target='a"b'),
                  dict(kind='app',name='',target='C'),dict(kind='app',name='Notepad',target='N!A')]
            with patch.object(d,'ps',return_value=rows):
                self.assertEqual(len(d.scan()),3)
                self.assertEqual([a['name'] for a in d.scan(True)],['Calculator','Good','Notepad'])


if __name__=='__main__':
    unittest.main()
