"""Build a local debug APK from the installed SDK without Gradle downloads."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import subprocess
import zipfile

src=Path(__file__).resolve().parent
root=src.parent
sdk=Path(os.getenv('ANDROID_HOME',str(Path(os.environ['LOCALAPPDATA'])/'Android/Sdk')))
tools=sdk/'build-tools/35.0.0'
android=sdk/'platforms/android-35/android.jar'
jdk=Path(os.getenv('JARVIS_JDK',r'C:\Program Files\Android\Android Studio\jbr'))/'bin'
out=root/'.local-ai/android'
out.mkdir(parents=True,exist_ok=True)
key=out/'debug.jks'
apk=out/'Jarvis-Direct.apk'
with TemporaryDirectory() as temp:
    work=Path(temp)
    def run(*args):
        subprocess.run(args,cwd=work,check=True,timeout=100)
    if not key.exists():
        run(jdk/'keytool.exe','-genkeypair','-alias','androiddebugkey','-keyalg','RSA','-keysize','2048',
            '-validity','3650','-keystore',key,'-storepass','android','-keypass','android','-dname','CN=Android Debug')
    (work/'classes').mkdir()
    run(jdk/'javac.exe','-encoding','UTF-8','--release','11','-classpath',android,
        '-d','classes',src/'Main.java')
    run(jdk/'java.exe','-cp',tools/'lib/d8.jar','com.android.tools.r8.D8','--min-api','26','--lib',android,
        *sorted((work/'classes').rglob('*.class')))
    run(tools/'aapt2.exe','link','-I',android,'--manifest',src/'AndroidManifest.xml','-o','base.apk')
    with zipfile.ZipFile(work/'base.apk','a') as z:
        z.write(work/'classes.dex','classes.dex')
        z.write(root/'phone.html','assets/phone.html')
    run(tools/'zipalign.exe','4','base.apk','ready.apk')
    signer=[jdk/'java.exe','-jar',tools/'lib/apksigner.jar']
    run(*signer,'sign','--ks',key,'--ks-pass','pass:android','--out',apk,'ready.apk')
    run(*signer,'verify','--verbose',apk)
    print(apk)
