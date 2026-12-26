package local.jarvis.companion;

import android.app.Activity;
import android.app.KeyguardManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.net.Uri;
import android.os.Bundle;
import android.util.Base64;
import android.view.WindowManager;
import android.webkit.*;
import android.widget.*;
import org.json.JSONObject;
import java.io.*;
import static java.nio.charset.StandardCharsets.UTF_8;

public final class Main extends Activity {
    private WebView web;
    private LinearLayout layout;
    private String answer;
    private static final int OPEN=1, SAVE=2, AUTH=3;
    private Uri pendingOffer;
    private final BroadcastReceiver screen=new BroadcastReceiver(){
        @Override public void onReceive(Context ctx,Intent event){
            if(Intent.ACTION_SCREEN_OFF.equals(event.getAction())&&web!=null){
                dispose();
                guide("屏幕已关闭，连接已结束。请重新选择配对文件。");
            }
        }
    };

    private void guide(String text){
        TextView label=new TextView(this);
        label.setText(text);
        label.setPadding(32,32,32,32);
        layout.addView(label);
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        layout=new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setOnApplyWindowInsetsListener((v,i)->{
            v.setPadding(i.getSystemWindowInsetLeft(), i.getSystemWindowInsetTop(),
                         i.getSystemWindowInsetRight(),i.getSystemWindowInsetBottom());
            return i;
        });
        Button choose=new Button(this);
        choose.setText("选择电脑生成的 .joffer 文件");
        choose.setOnClickListener(v->startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT)
                .setType("*/*").addCategory(Intent.CATEGORY_OPENABLE),OPEN));
        layout.addView(choose);
        guide("在电脑输入「手机直连」，下载 Android 配对文件。请在同一网络使用，只打开自己生成的文件。配对需要确认手机锁屏凭据，熄屏将断开。");
        registerReceiver(screen,new IntentFilter(Intent.ACTION_SCREEN_OFF));
        setContentView(layout);
    }

    private String read(InputStream input) throws IOException {
        try(InputStream stream=input; ByteArrayOutputStream bytes=new ByteArrayOutputStream()){
            byte[] b=new byte[4096];
            for(int n;(n=stream.read(b))!=-1;){
                if(bytes.size()+n>48000)throw new IOException();
                bytes.write(b,0,n);
            }
            return bytes.toString("UTF-8");
        }
    }

    private void open(Uri uri) throws Exception {
        String offer=read(getContentResolver().openInputStream(uri)).trim();
        if(!offer.matches("[A-Za-z0-9+/]+={0,2}"))throw new IOException();
        JSONObject obj=new JSONObject(new String(Base64.decode(offer,Base64.DEFAULT),UTF_8));
        String sdp=obj.getString("sdp");
        if(!"offer".equals(obj.getString("type"))||!sdp.contains("m=application ")||
           sdp.contains("m=audio")||sdp.contains("m=video")||!sdp.contains("a=fingerprint:sha-256 "))
            throw new IOException();
        String html=read(getAssets().open("phone.html")).replace("__OFFER__",offer);
        layout.removeViewAt(1);
        dispose();
        WebView view=web=new WebView(this);
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest request){return true;}
            @Override public WebResourceResponse shouldInterceptRequest(WebView view,WebResourceRequest request){
                return new WebResourceResponse("text/plain","UTF-8",new ByteArrayInputStream(new byte[0]));
            }
        });
        WebSettings settings=web.getSettings();
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        settings.setJavaScriptEnabled(true);
        web.addJavascriptInterface(new Object(){
            @JavascriptInterface public void save(String packet){
                runOnUiThread(()->{
                    if(view!=web||packet==null||packet.length()>32000||answer!=null)return;
                    answer=packet;
                    startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT)
                        .addCategory(Intent.CATEGORY_OPENABLE).setType("application/octet-stream")
                        .putExtra(Intent.EXTRA_TITLE,"phone.jpair"),SAVE);
                });
            }
        },"NativePair");
        layout.addView(web,new LinearLayout.LayoutParams(-1,0,1));
        web.loadDataWithBaseURL("https://jarvis.invalid/",html,"text/html","UTF-8",null);
    }

    @Override protected void onActivityResult(int code,int result,Intent data){
        super.onActivityResult(code,result,data);
        if(code==AUTH){
            Uri offer=pendingOffer;
            pendingOffer=null;
            if(result==RESULT_OK&&offer!=null){
                try{open(offer);}
                catch(Exception ex){Toast.makeText(this,"无法加载，请重新生成配对文件",Toast.LENGTH_LONG).show();}
            }
            return;
        }
        String saved=answer;
        if(code==SAVE)answer=null;
        if(result!=RESULT_OK||data==null)return;
        try{
            Uri uri=data.getData();
            if(!"content".equals(uri.getScheme()))throw new IOException();
            if(code==OPEN){
                KeyguardManager keyguard=getSystemService(KeyguardManager.class);
                Intent auth=keyguard.createConfirmDeviceCredentialIntent("Jarvis Direct","确认本次手机配对");
                if(auth==null||!keyguard.isDeviceSecure()){
                    Toast.makeText(this,"请先设置手机锁屏密码，或使用浏览器配对页",Toast.LENGTH_LONG).show();
                    return;
                }
                pendingOffer=uri;
                startActivityForResult(auth,AUTH);
            }
            if(code==SAVE&&saved!=null){
                try(OutputStream out=getContentResolver().openOutputStream(uri,"wt")){
                    out.write(saved.getBytes(UTF_8));
                }
                Toast.makeText(this,"回执已保存，请传回电脑核对",Toast.LENGTH_LONG).show();
            }
        } catch(Exception ex){
            Toast.makeText(this,"请检查配对文件或保存位置",Toast.LENGTH_LONG).show();
        }
    }
    private void dispose(){
        if(web!=null){layout.removeView(web);web.removeJavascriptInterface("NativePair");web.destroy();web=null;}
        answer=null;
    }
    @Override protected void onDestroy(){unregisterReceiver(screen);dispose();super.onDestroy();}
}
