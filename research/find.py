from loguru import logger
logger.remove()
from androguard.misc import AnalyzeAPK
a, d, dx = AnalyzeAPK("AutoKit.apk")
keys = ["paplink", "package-archive", "upload_log", "HideSettings"]
want = set()
for s in dx.get_strings():
    v = s.get_value()
    if any(k.lower() in v.lower() for k in keys):
        for cls, meth in s.get_xref_from():
            want.add(cls.name)
            print("STRING", repr(v[:100]), "IN", cls.name, meth.name)
hide = dx.get_class_analysis("Lcn/manstep/phonemirrorBox/AutoKitHideSettingsActivity;")
if hide:
    for cls in hide.get_xref_from():
        want.add(cls.name)
        print("OPENS HIDDEN SETTINGS:", cls.name)
with open("autokit_code.txt", "w", encoding="utf-8") as f:
    for c in dx.get_classes():
        if c.name in want and not c.is_external():
            f.write("\n\n===== " + c.name + " =====\n")
            try:
                f.write(c.get_vm_class().get_source())
            except Exception as e:
                f.write("(could not decompile: %s)\n" % e)
print("done, classes written:", len(want))