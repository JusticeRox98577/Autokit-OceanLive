from loguru import logger
logger.remove()
from androguard.misc import AnalyzeAPK
a, d, dx = AnalyzeAPK("AutoKit.apk")
want = set()
targets = [("Lcn/manstep/phonemirrorBox/util/k;", "^(d|i|j|o)$"),
           ("Lcn/manstep/phonemirrorBox/util/t;", "^(y|x)$")]
for cls, name in targets:
    for m in dx.find_methods(classname=cls, methodname=name):
        for c, meth, off in m.get_xref_from():
            want.add(c.name)
            print("CALLS", m.name, "FROM", c.name, meth.name)
for s in dx.get_strings():
    v = s.get_value()
    if v.startswith("/") and len(v) < 80 and any(k in v.lower() for k in ["api", "app", "update", "version", "upgrade", "check", "box"]):
        for c, meth in s.get_xref_from():
            want.add(c.name)
            print("PATH", repr(v), "IN", c.name, meth.name)
with open("autokit_code2.txt", "w", encoding="utf-8") as f:
    for c in dx.get_classes():
        if c.name in want and not c.is_external():
            f.write("\n\n===== " + c.name + " =====\n")
            try:
                f.write(c.get_vm_class().get_source())
            except Exception as e:
                f.write("(could not decompile: %s)\n" % e)
print("done", len(want))