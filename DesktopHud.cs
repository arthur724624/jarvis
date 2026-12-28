using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

// Optional tray companion. Never reads a screen, microphone, or camera.
class DesktopHud : Form {
    const string Url="http://127.0.0.1:8765/";
    static readonly string Root=Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,".."));
    readonly NotifyIcon tray=new NotifyIcon();
    readonly System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer();
    Point start;
    float angle;
    bool hotkey;
    [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr h,int id,uint flags,uint key);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr h,int id);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool ShowWindowAsync(IntPtr h,int n);

    static bool Ready(){
        try{
            var req=(HttpWebRequest)WebRequest.Create(Url);
            req.Proxy=null;req.AllowAutoRedirect=false;req.Timeout=1200;req.ReadWriteTimeout=1200;
            using(var response=req.GetResponse())
            using(var reader=new StreamReader(response.GetResponseStream())){
                return reader.ReadToEnd()==File.ReadAllText(Path.Combine(Root,"index.html"));
            }
        }catch(WebException){return false;}
    }
    static void PauseVoice(){
        if(!Ready())throw new InvalidOperationException("本机服务未就绪或与当前版本不匹配。");
        var req=(HttpWebRequest)WebRequest.Create(Url+"companion");
        req.Proxy=null;req.AllowAutoRedirect=false;req.Timeout=1500;req.ReadWriteTimeout=1500;
        req.Method="POST";req.ContentType="application/json";
        req.Headers["Origin"]=Url.TrimEnd('/');req.Headers["X-Jarvis"]="1";
        var bytes=System.Text.Encoding.UTF8.GetBytes("{\"op\":\"pauseVoice\"}");
        req.ContentLength=bytes.Length;
        using(var output=req.GetRequestStream())output.Write(bytes,0,bytes.Length);
        using(var res=req.GetResponse())
        using(var reader=new StreamReader(res.GetResponseStream())){
            if(!reader.ReadToEnd().Replace(" ","").Contains("\"voicePaused\":true"))
                throw new InvalidOperationException("未收到暂停回执。");
        }
    }
    static void Open(bool recovery=false){
        var target=Url+(recovery?"#recovery":"");
        try{
            if(!Ready()){
                var info=new ProcessStartInfo("pythonw.exe","-B server.py --no-browser");
                info.WorkingDirectory=Root;info.UseShellExecute=false;
                using(var service=Process.Start(info)){
                    for(int i=0;i<30&&!service.HasExited&&!Ready();i++)Thread.Sleep(350);
                }
                if(!Ready())throw new Exception("服务未就绪，请先运行 Start-Jarvis.cmd 检查本机服务。");
            }
            if(!recovery)foreach(string browser in new[]{"chrome","msedge"}){
                foreach(var proc in Process.GetProcessesByName(browser)){
                    using(proc){
                        var h=proc.MainWindowHandle;
                        if(h!=IntPtr.Zero&&(proc.MainWindowTitle.StartsWith("J.A.R.V.I.S. · 个人控制台")||
                                proc.MainWindowTitle.StartsWith("F.R.I.D.A.Y. · 专业任务助理"))){
                            ShowWindowAsync(h,9);SetForegroundWindow(h);return;
                        }
                    }
                }
            }
            foreach(string path in new[]{@"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                    @"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"}){
                var executable=Environment.ExpandEnvironmentVariables(path);
                if(File.Exists(executable)){Process.Start(executable,"--app="+target);return;}
            }
            Process.Start(target);
        }catch(Exception e){MessageBox.Show(e.Message,"JARVIS");}
    }
    DesktopHud(){
        FormBorderStyle=FormBorderStyle.None;ShowInTaskbar=false;TopMost=true;DoubleBuffered=true;
        BackColor=TransparencyKey=Color.Magenta;Opacity=.90;ClientSize=new Size(108,108);
        StartPosition=FormStartPosition.Manual;
        var area=Screen.PrimaryScreen.WorkingArea;
        Location=new Point(area.Right-140,area.Bottom-150);
        var menu=new ContextMenuStrip();
        menu.Items.Add("打开控制台    Ctrl+Alt+J",null,delegate{Open();});
        menu.Items.Add("显示 / 隐藏悬浮核心",null,delegate{Visible=!Visible;});
        menu.Items.Add("恢复中心",null,delegate{Open(true);});
        var pause=menu.Items.Add("暂停监听",null,delegate{
            try{PauseVoice();tray.Text="JARVIS · 后台已暂停，网页下次心跳停听";}
            catch(Exception e){MessageBox.Show(e.Message,"JARVIS");}
        });
        menu.Opening+=delegate{
            bool ok=false;
            try{ok=Ready();}catch(IOException){}
            pause.Enabled=ok;
            tray.Text=ok?"JARVIS · 本机服务已连接":"JARVIS · 未连接本版服务";
        };
        menu.Items.Add("退出托盘（保留本机服务）",null,delegate{Close();});
        ContextMenuStrip=menu;
        tray.Icon=SystemIcons.Application;tray.Text="JARVIS · Ctrl+Alt+J";
        tray.ContextMenuStrip=menu;tray.DoubleClick+=delegate{Open();};tray.Visible=true;
        timer.Interval=60;timer.Tick+=delegate{angle=(angle+2)%360;Invalidate();};
        VisibleChanged+=delegate{timer.Enabled=Visible;};
        MouseDown+=delegate(object s,MouseEventArgs e){start=e.Location;};
        MouseMove+=delegate(object s,MouseEventArgs e){
            if(e.Button==MouseButtons.Left)Location=new Point(Left+e.X-start.X,Top+e.Y-start.Y);
        };
        DoubleClick+=delegate{Open();};
        Shown+=delegate{
            hotkey=RegisterHotKey(Handle,1,0x4003,0x4a);
            if(!hotkey)tray.ShowBalloonTip(4000,"JARVIS","快捷键已被占用，请双击悬浮核心。",ToolTipIcon.Info);
            Open();
        };
        FormClosed+=delegate{
            if(hotkey)UnregisterHotKey(Handle,1);
            timer.Dispose();tray.Visible=false;tray.Dispose();
        };
    }
    protected override void WndProc(ref Message m){
        if(m.Msg==0x312&&m.WParam.ToInt32()==1)Open();
        base.WndProc(ref m);
    }
    protected override void OnPaint(PaintEventArgs e){
        var g=e.Graphics;g.SmoothingMode=SmoothingMode.AntiAlias;
        using(var bg=new SolidBrush(Color.FromArgb(6,26,41)))
        using(var line=new Pen(Color.FromArgb(73,146,171),1))
        using(var bright=new Pen(Color.FromArgb(106,229,255),3)){
            g.FillEllipse(bg,2,2,104,104);
            g.DrawEllipse(line,5,5,98,98);
            for(int i=0;i<60;i++)g.DrawArc(line,10,10,88,88,i*6,3);
            for(int i=0;i<3;i++){
                g.DrawArc(bright,16,16,76,76,angle+i*120,84);
                g.DrawArc(line,22,22,64,64,-angle+i*120,99);
            }
            for(int i=0;i<5;i++)g.DrawEllipse(line,31+i*4,31,46-i*8,46);
            g.FillEllipse(Brushes.LightCyan,49,49,10,10);
        }
    }
    [STAThread] static int Main(string[] args){
        if(args.Length==1&&args[0]=="--check")return Ready()?0:1;
        bool created;
        using(var single=new Mutex(true,@"Local\JarvisDesktopHUD8765",out created)){
            if(!created){Open();return 0;}
            Application.EnableVisualStyles();Application.Run(new DesktopHud());
        }
        return 0;
    }
}
