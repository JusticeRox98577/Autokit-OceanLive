from loguru import logger
logger.remove()
from androguard.misc import AnalyzeAPK
a, d, dx = AnalyzeAPK("AutoKit.apk")
names = ["Lcn/manstep/phonemirrorBox/util/u$a;", "Lcn/manstep/phonemirrorBox/z$i;",
         "Lcn/manstep/phonemirrorBox/util/k$c;", "Lcn/manstep/phonemirrorBox/util/k$d;",
         "Lcn/manstep/phonemirrorBox/util/k$g;", "Lcn/manstep/phonemirrorBox/util/u$c$a;",
         "Lcn/manstep/phonemirrorBox/MainActivity$m$a;"]
with open("autokit_code3.txt", "w", encoding="utf-8") as f:
    for n in names:
        c = dx.get_class_analysis(n)
        f.write("\n\n===== " + n + " =====\n")
        f.write(c.get_vm_class().get_source() if c else "(not found)\n")
print("done")