"""Read the small amount of APK metadata needed by the AutoKit helper; no SDK needed."""
from dataclasses import dataclass
from pathlib import Path
import struct
import xml.etree.ElementTree as ET
import zipfile


ANDROID = "{http://schemas.android.com/apk/res/android}"


@dataclass(frozen=True)
class ApkInfo:
    package: str
    version_name: str
    version_code: int
    min_sdk: int
    shared_user_id: str
    native_abis: tuple


def _binary_elements(data):
    """Yield start tags and attributes from Android's binary XML string/element chunks."""
    if len(data) < 8:
        raise ValueError("The APK manifest is incomplete")
    kind, header, total = struct.unpack_from("<HHI", data)
    if kind != 3 or header < 8 or total > len(data):
        raise ValueError("Unsupported APK manifest format")
    strings = []
    offset = header
    while offset + 8 <= total:
        kind, head, size = struct.unpack_from("<HHI", data, offset)
        if head < 8 or size < head or offset + size > total:
            raise ValueError("Malformed APK manifest chunk")
        end = offset + size

        def index(value):
            if value >= len(strings):
                raise ValueError("Invalid manifest string index")
            return strings[value]

        if kind == 1:
            if head < 28:
                raise ValueError("Malformed manifest string pool")
            count, _, flags, start, _ = struct.unpack_from("<IIIII", data, offset + 8)
            if count > 100000 or offset + head + count * 4 > end:
                raise ValueError("Oversized manifest string pool")
            utf8 = bool(flags & 256)

            def length(pos):
                if pos >= end:
                    raise ValueError("Truncated manifest string")
                if utf8:
                    value = data[pos]
                    if value & 128:
                        if pos + 2 > end:
                            raise ValueError("Truncated manifest string")
                        return ((value & 127) << 8) | data[pos + 1], pos + 2
                    return value, pos + 1
                if pos + 2 > end:
                    raise ValueError("Truncated manifest string")
                value = struct.unpack_from("<H", data, pos)[0]
                if value & 32768:
                    if pos + 4 > end:
                        raise ValueError("Truncated manifest string")
                    return ((value & 32767) << 16) | struct.unpack_from("<H", data, pos + 2)[0], pos + 4
                return value, pos + 2

            strings = []
            for i in range(count):
                pos = offset + start + struct.unpack_from("<I", data, offset + head + i * 4)[0]
                if utf8:
                    _, pos = length(pos)
                chars, pos = length(pos)
                size_bytes = chars if utf8 else chars * 2
                if pos + size_bytes > end:
                    raise ValueError("Truncated manifest string")
                strings.append(data[pos:pos + size_bytes].decode("utf-8" if utf8 else "utf-16le"))
        elif kind == 0x102:
            if head < 16 or offset + 36 > end:
                raise ValueError("Malformed manifest element")
            _, name, attr_start, attr_size, count = struct.unpack_from("<IIHHH", data, offset + 16)
            if attr_size < 20 or offset + 16 + attr_start + count * attr_size > end:
                raise ValueError("Malformed manifest attributes")
            attrs = {}
            for i in range(count):
                pos = offset + 16 + attr_start + i * attr_size
                _, key, raw, _, _, value_type, value = struct.unpack_from("<IIIHBBI", data, pos)
                if raw != 0xffffffff:
                    parsed = index(raw)
                elif value_type == 3:
                    parsed = index(value)
                elif value_type in (16, 17):
                    parsed = value
                else:
                    parsed = ""
                attrs[index(key)] = parsed
            yield index(name), attrs
        offset = end


def inspect_apk(path):
    try:
        with zipfile.ZipFile(Path(path)) as archive:
            manifests = [item for item in archive.infolist() if item.filename == "AndroidManifest.xml"]
            if len(manifests) != 1 or manifests[0].file_size > 4 * 1024 * 1024:
                raise ValueError("Choose a standalone APK, not firmware, an APK bundle, or a split-only package")
            data = archive.read(manifests[0])
            abis = tuple(sorted({name.split("/")[1] for name in archive.namelist()
                                 if name.startswith("lib/") and name.endswith(".so") and len(name.split("/")) >= 3}))
        if data.lstrip().startswith(b"<"):
            root = ET.fromstring(data)
            elements = [(node.tag, {key.replace(ANDROID, ""): value for key, value in node.attrib.items()})
                        for node in root.iter()]
        else:
            elements = list(_binary_elements(data))
        manifest = next(attrs for name, attrs in elements if name == "manifest")
        sdk = next((attrs for name, attrs in elements if name == "uses-sdk"), {})
        if manifest.get("split"):
            raise ValueError("Split APKs are not supported; select a standalone/universal APK")
        package = str(manifest.get("package", ""))
        if not package or "." not in package:
            raise ValueError("APK package identity is missing")
        return ApkInfo(package, str(manifest.get("versionName", "")),
                       int(manifest.get("versionCode", 0)), int(sdk.get("minSdkVersion", 1)),
                       str(manifest.get("sharedUserId", "")), abis)
    except (zipfile.BadZipFile, KeyError, StopIteration, ET.ParseError, UnicodeError, struct.error) as exc:
        raise ValueError("Cannot read a valid standalone Android APK manifest") from exc


def validate_for_icc(info):
    if info.package in {"cn.manstep.phonemirrorBox", "com.fisker.fiskerotainstaller",
                         "com.tomtom.ivi.fisker.product.fiskerapp"} or info.shared_user_id:
        raise ValueError("Choose an ordinary app APK. Replacing AutoKit, Fisker system apps, or shared-UID apps is outside this helper")
    if info.min_sdk > 27:
        raise ValueError("This APK requires Android API %s; the documented 2.6 ICC uses API 27" % info.min_sdk)
    if info.native_abis and not {"x86", "x86_64"}.intersection(info.native_abis):
        raise ValueError("This APK has no x86/x86_64 native build for the ICC; use a universal or Intel-compatible APK")
