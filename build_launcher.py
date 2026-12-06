"""Build the launcher using an installed Android SDK and JDK 17+."""
from pathlib import Path
import argparse, os, shutil, subprocess, zipfile
r=Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--sdk',help='Android SDK directory (or set ANDROID_SDK_ROOT)')
parser.add_argument('--build-tools',default='36.0.0')
parser.add_argument('--platform',default='android-35')
parser.add_argument('--java-home',default=os.environ.get('JAVA_HOME'))
args=parser.parse_args()
default_sdk=(Path(os.environ.get('LOCALAPPDATA',''))/'Android/Sdk') if os.name=='nt' else Path.home()/'Library/Android/sdk'
sdk=Path(args.sdk or os.environ.get('ANDROID_SDK_ROOT') or os.environ.get('ANDROID_HOME') or default_sdk)
exe='.exe' if os.name=='nt' else ''
java_path=shutil.which('java')
if args.java_home:
 jdk=Path(args.java_home)/'bin'
elif java_path:
 jdk=Path(java_path).resolve().parent
else:
 parser.error('Set JAVA_HOME or put JDK 17+ on PATH')
bt=sdk/'build-tools'/args.build_tools
jar=sdk/'platforms'/args.platform/'android.jar'
for needed in (bt/('aapt'+exe),bt/'lib/d8.jar',bt/'lib/apksigner.jar',jar,jdk/('javac'+exe)):
 if not needed.is_file():parser.error('Missing build dependency: '+str(needed))
build=r/'build'; build.mkdir(exist_ok=True)
classes=build/'classes'; classes.mkdir(exist_ok=True)
dex=build/'dex'; dex.mkdir(exist_ok=True)
def run(*args): subprocess.run([str(a) for a in args],check=True)
run(bt/('aapt'+exe),'package','-f','-M',r/'launcher/AndroidManifest.xml','-S',r/'launcher/res','-I',jar,'-F',build/'resources.apk')
run(jdk/('javac'+exe),'-encoding','UTF-8','--release','8','-classpath',jar,'-d',classes,*sorted((r/'launcher/src').rglob('*.java')))
run(jdk/('java'+exe),'-cp',bt/'lib/d8.jar','com.android.tools.r8.D8','--lib',jar,'--min-api','26','--output',dex,*sorted(classes.rglob('*.class')))
with zipfile.ZipFile(build/'resources.apk') as src,zipfile.ZipFile(build/'unsigned.apk','w') as dst:
 for item in src.infolist(): dst.writestr(item,src.read(item.filename))
 dst.write(dex/'classes.dex','classes.dex')
run(bt/('zipalign'+exe),'-f','4',build/'unsigned.apk',build/'aligned.apk')
key=r/'launcher-debug.keystore'
if not key.exists(): run(jdk/('keytool'+exe),'-genkeypair','-keystore',key,'-storepass','android','-keypass','android','-alias','launcher','-keyalg','RSA','-keysize','2048','-validity','10000','-dname','CN=Ocean Android Home local build')
apksigner=bt/'lib/apksigner.jar'
run(jdk/('java'+exe),'-jar',apksigner,'sign','--ks',key,'--ks-key-alias','launcher','--ks-pass','pass:android','--key-pass','pass:android','--out',r/'OceanAndroidHome-1.0.apk',build/'aligned.apk')
run(jdk/('java'+exe),'-jar',apksigner,'verify','--verbose',r/'OceanAndroidHome-1.0.apk')
run(bt/('aapt'+exe),'dump','badging',r/'OceanAndroidHome-1.0.apk')
print('BUILT',r/'OceanAndroidHome-1.0.apk')
