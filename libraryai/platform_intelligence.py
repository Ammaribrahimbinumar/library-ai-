from __future__ import annotations

import json
import plistlib
import re
import struct
import shutil
import subprocess
import tarfile
import zipfile
import zlib
import xml.etree.ElementTree as ET
from pathlib import Path


PLATFORM_EXTENSIONS = {
    ".exe", ".dll", ".sys", ".msi", ".msix", ".appx", ".cab", ".wim", ".esd",
    ".iso", ".img", ".vhd", ".vhdx", ".dmg", ".pkg", ".appimage", ".deb",
    ".rpm", ".flatpak", ".snap", ".run", ".bin", ".elf", ".apk", ".jar",
}
WINDOWS_EXTENSIONS = {".exe", ".dll", ".sys", ".msi", ".msix", ".appx", ".cab", ".wim", ".esd"}
MACOS_EXTENSIONS = {".dmg", ".pkg"}
LINUX_EXTENSIONS = {".appimage", ".deb", ".rpm", ".flatpak", ".snap", ".run"}
OS_IMAGE_EXTENSIONS = {".iso", ".img", ".wim", ".esd", ".vhd", ".vhdx"}


def _read_at(path: Path, offset: int, length: int) -> bytes:
    with path.open("rb") as handle:
        handle.seek(offset)
        return handle.read(length)


def _clean(value: object, limit: int = 300) -> str:
    if value is None:
        return ""
    return str(value).replace("\x00", "").strip()[:limit]


def _iso_info(path: Path) -> dict:
    result = {"filesystem": "", "volume_label": "", "system_id": "", "os_guess": "", "architecture": "unknown"}
    try:
        pvd = _read_at(path, 16 * 2048, 2048)
    except OSError:
        return result
    if len(pvd) < 2048 or pvd[1:6] != b"CD001":
        return result
    result["filesystem"] = "ISO 9660"
    result["system_id"] = _clean(pvd[8:40].decode("ascii", "ignore"))
    label = _clean(pvd[40:72].decode("ascii", "ignore"))
    result["volume_label"] = label
    probe = (label + " " + result["system_id"]).lower()
    if any(word in probe for word in ("ubuntu", "debian", "fedora", "arch", "linux", "mint", "kali", "rocky", "alma")):
        result["os_guess"] = "Linux (distribution suggested by ISO label)"
    elif any(word in probe for word in ("windows", "winpe", "microsoft")):
        result["os_guess"] = "Microsoft Windows (suggested by ISO label)"
    elif "mac" in probe or "os x" in probe or "darwin" in probe:
        result["os_guess"] = "Apple macOS (suggested by ISO label)"
    return result


def _binary_info(path: Path) -> dict:
    header = _read_at(path, 0, 64)
    result = {"binary_format": "", "architecture": "", "bitness": "", "target_os": ""}
    if header.startswith(b"\x7fELF") and len(header) >= 20:
        result["binary_format"] = "ELF"
        result["bitness"] = {1: "32-bit", 2: "64-bit"}.get(header[4], "unknown")
        endian = "<" if header[5] == 1 else ">" if header[5] == 2 else ""
        machine = struct.unpack(endian + "H", header[18:20])[0] if endian else 0
        result["architecture"] = {3: "x86", 40: "ARM", 62: "x86_64", 183: "ARM64", 8: "MIPS", 243: "RISC-V"}.get(machine, f"ELF machine {machine}")
        result["target_os"] = "Linux/Unix (ELF; exact OS not guaranteed)"
    elif header[:4] in (b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe"):
        result.update(binary_format="Mach-O", target_os="macOS/iOS family")
        result["bitness"] = "64-bit" if header[:4] in (b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe") else "32-bit"
        endian = ">" if header[:4] in (b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf") else "<"
        cpu = struct.unpack(endian + "I", header[4:8])[0]
        result["architecture"] = {7: "x86", 0x01000007: "x86_64", 12: "ARM", 0x0100000C: "ARM64"}.get(cpu, f"Mach-O CPU {cpu}")
    elif header[:4] in (b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"):
        result.update(binary_format="Universal/Fat Mach-O", target_os="Apple platform")
    elif header[:2] == b"MZ":
        result.update(binary_format="Windows PE/COFF (DOS header detected)", target_os="Windows")
        try:
            pe_offset = struct.unpack("<I", _read_at(path, 0x3c, 4))[0]
            pe = _read_at(path, pe_offset, 6)
            if pe[:4] == b"PE\x00\x00":
                machine = struct.unpack("<H", pe[4:6])[0]
                result["architecture"] = {0x014c: "x86", 0x8664: "x86_64", 0x01c0: "ARM", 0xaa64: "ARM64"}.get(machine, f"PE machine 0x{machine:04x}")
        except (OSError, struct.error):
            pass
    return result


def _deb_control(path: Path) -> dict:
    result = {}
    try:
        with path.open("rb") as handle:
            if handle.read(8) != b"!<arch>\n":
                return result
            while True:
                header = handle.read(60)
                if len(header) < 60:
                    break
                name = header[:16].decode("ascii", "ignore").strip().rstrip("/")
                try:
                    size = int(header[48:58].decode("ascii", "ignore").strip())
                except ValueError:
                    break
                data = handle.read(size)
                if size % 2:
                    handle.read(1)
                if name.startswith("control.tar"):
                    import io
                    try:
                        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as archive:
                            member = next((m for m in archive.getmembers() if m.name.lstrip("./") == "control"), None)
                            if member:
                                stream = archive.extractfile(member)
                                if stream:
                                    for line in stream.read(128 * 1024).decode("utf-8", "replace").splitlines():
                                        if ": " in line:
                                            k, v = line.split(": ", 1)
                                            if k.lower() in {"package", "version", "architecture", "maintainer", "description"}:
                                                result[k.lower()] = v[:500]
                    except (tarfile.TarError, OSError):
                        pass
                    break
    except OSError:
        pass
    return result


def _msix_manifest(path: Path) -> dict:
    """Read a bounded AppxManifest.xml from an MSIX/APPX ZIP container."""
    result = {}
    try:
        with zipfile.ZipFile(path) as archive:
            names = [name for name in archive.namelist() if name.lower().endswith("appxmanifest.xml")]
            if not names:
                return result
            info = archive.getinfo(names[0])
            if info.file_size > 2 * 1024 * 1024:
                return result
            raw = archive.read(names[0])
        root = ET.fromstring(raw)
        identity = next((node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "Identity"), None)
        props = next((node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "Properties"), None)
        app = next((node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "Application"), None)
        if identity is not None:
            result.update(name=_clean(identity.attrib.get("Name")), version=_clean(identity.attrib.get("Version")),
                          publisher=_clean(identity.attrib.get("Publisher")), architecture=_clean(identity.attrib.get("ProcessorArchitecture")))
        if props is not None:
            for node in props:
                tag = node.tag.rsplit("}", 1)[-1]
                if tag == "DisplayName" and node.text:
                    result["display_name"] = _clean(node.text)
                elif tag == "PublisherDisplayName" and node.text and not result.get("publisher"):
                    result["publisher"] = _clean(node.text)
        if app is not None:
            result["application_id"] = _clean(app.attrib.get("Id"))
            result["executable"] = _clean(app.attrib.get("Executable"))
        if result:
            result["manifest_source"] = "AppxManifest.xml"
    except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError):
        pass
    return result


def _java_manifest(path: Path) -> dict:
    result = {}
    try:
        with zipfile.ZipFile(path) as archive:
            name = next((n for n in archive.namelist() if n.upper() == "META-INF/MANIFEST.MF"), None)
            if not name or archive.getinfo(name).file_size > 512 * 1024:
                return result
            raw = archive.read(name).decode("utf-8", "replace")
        for line in raw.splitlines():
            if ": " not in line:
                continue
            key, value = line.split(": ", 1)
            if key.lower() in {"implementation-title", "implementation-version", "implementation-vendor", "bundle-name", "bundle-version", "main-class"}:
                result[key.lower().replace("-", "_")] = _clean(value)
        if result:
            result["manifest_source"] = "META-INF/MANIFEST.MF"
    except (OSError, zipfile.BadZipFile, KeyError):
        pass
    return result


def _udf_info(path: Path) -> dict:
    """Read UDF recognition and logical-volume label from bounded descriptors."""
    result = {"filesystem": "", "volume_label": ""}
    try:
        recognition = [_read_at(path, sector * 2048, 2048) for sector in (16, 17, 18)]
        if not any(block[1:6] in (b"BEA01", b"NSR02", b"NSR03") for block in recognition if len(block) >= 6):
            return result
        result["filesystem"] = "UDF"
        anchor = _read_at(path, 256 * 2048, 2048)
        if len(anchor) < 2048 or struct.unpack("<H", anchor[:2])[0] != 2:
            return result
        extent_length, extent_location = struct.unpack("<II", anchor[16:24])
        if extent_length <= 0 or extent_length > 16 * 1024 * 1024:
            return result
        lvd = _read_at(path, extent_location * 2048, min(extent_length, 2048))
        if len(lvd) < 212 or struct.unpack("<H", lvd[:2])[0] != 6:
            return result
        dstring = lvd[84:212]
        if not dstring:
            return result
        used = dstring[-1]
        payload = dstring[:max(0, min(used, 127))]
        if payload:
            compression = payload[0]
            if compression == 8:
                label = payload[1:].decode("ascii", "replace")
            elif compression == 16:
                label = payload[1:].decode("utf-16-be", "replace")
            else:
                label = ""
            result["volume_label"] = _clean(label)
    except (OSError, struct.error):
        pass
    return result


def _axml_string_pool(data: bytes, offset: int) -> tuple[list[str], int]:
    if offset + 28 > len(data):
        raise ValueError("Truncated Android XML string pool")
    chunk_type, header_size, chunk_size = struct.unpack_from("<HHI", data, offset)
    if chunk_type != 0x0001 or chunk_size < header_size or offset + chunk_size > len(data):
        raise ValueError("Invalid Android XML string pool")
    string_count, style_count, flags, strings_start, styles_start = struct.unpack_from("<IIIII", data, offset + 8)
    if string_count > 200000 or header_size < 28:
        raise ValueError("Android XML string pool exceeds safe bounds")
    utf8 = bool(flags & 0x100)
    strings_base = offset + strings_start
    strings = []
    def length8(pos: int) -> tuple[int, int]:
        first = data[pos]
        if first & 0x80:
            return ((first & 0x7f) << 8) | data[pos + 1], pos + 2
        return first, pos + 1
    def length16(pos: int) -> tuple[int, int]:
        first = struct.unpack_from("<H", data, pos)[0]
        if first & 0x8000:
            second = struct.unpack_from("<H", data, pos + 2)[0]
            return ((first & 0x7fff) << 16) | second, pos + 4
        return first, pos + 2
    for index in range(string_count):
        rel = struct.unpack_from("<I", data, offset + header_size + index * 4)[0]
        pos = strings_base + rel
        if pos >= offset + chunk_size:
            strings.append("")
            continue
        if utf8:
            _, pos = length8(pos)
            byte_len, pos = length8(pos)
            raw = data[pos:pos + min(byte_len, 1024 * 1024)]
            strings.append(raw.decode("utf-8", "replace"))
        else:
            char_len, pos = length16(pos)
            raw = data[pos:pos + min(char_len, 512 * 1024) * 2]
            strings.append(raw.decode("utf-16-le", "replace"))
    return strings, offset + chunk_size


def _apk_manifest(path: Path) -> dict:
    """Read package/version/application attributes from text or binary AndroidManifest.xml."""
    result = {}
    try:
        with zipfile.ZipFile(path) as archive:
            name = next((n for n in archive.namelist() if n.lower() == "androidmanifest.xml"), None)
            if not name or archive.getinfo(name).file_size > 8 * 1024 * 1024:
                return result
            raw = archive.read(name)
        if raw.lstrip().startswith(b"<"):
            root = ET.fromstring(raw)
            android = "{http://schemas.android.com/apk/res/android}"
            result.update(package=_clean(root.attrib.get("package")),
                          version_code=_clean(root.attrib.get(android + "versionCode")),
                          version_name=_clean(root.attrib.get(android + "versionName")))
            app = next((node for node in root if node.tag.rsplit("}", 1)[-1] == "application"), None)
            if app is not None:
                result["application_label"] = _clean(app.attrib.get(android + "label"))
            return result
        if len(raw) < 8 or struct.unpack_from("<H", raw, 0)[0] != 0x0003:
            return result
        total = struct.unpack_from("<I", raw, 4)[0]
        if total > len(raw) or total < 8:
            return result
        strings: list[str] = []
        offset = struct.unpack_from("<H", raw, 2)[0]
        while offset + 8 <= total:
            chunk_type, header_size, chunk_size = struct.unpack_from("<HHI", raw, offset)
            if chunk_size < 8 or offset + chunk_size > total:
                break
            if chunk_type == 0x0001:
                strings, next_offset = _axml_string_pool(raw, offset)
                offset = next_offset
                continue
            if chunk_type == 0x0102 and header_size >= 16 and offset + 36 <= total:
                name_idx = struct.unpack_from("<I", raw, offset + 20)[0]
                tag = strings[name_idx] if name_idx < len(strings) else ""
                attribute_start, attribute_size, attribute_count = struct.unpack_from("<HHH", raw, offset + 24)
                if attribute_count > 4096 or attribute_size < 20:
                    offset += chunk_size
                    continue
                base = offset + 16 + attribute_start
                attrs = {}
                for index in range(attribute_count):
                    pos = base + index * attribute_size
                    if pos + 20 > offset + chunk_size:
                        break
                    attr_name = struct.unpack_from("<I", raw, pos + 4)[0]
                    raw_value = struct.unpack_from("<I", raw, pos + 8)[0]
                    value_type = raw[pos + 15]
                    value_data = struct.unpack_from("<I", raw, pos + 16)[0]
                    key = strings[attr_name] if attr_name < len(strings) else ""
                    if raw_value != 0xffffffff and raw_value < len(strings):
                        value = strings[raw_value]
                    elif value_type == 0x03 and value_data < len(strings):
                        value = strings[value_data]
                    elif value_type in (0x10, 0x11):
                        value = str(value_data)
                    else:
                        value = ""
                    if key:
                        attrs[key] = value
                if tag == "manifest":
                    result.update(package=_clean(attrs.get("package")),
                                  version_code=_clean(attrs.get("versionCode")),
                                  version_name=_clean(attrs.get("versionName")))
                elif tag == "application":
                    result["application_label"] = _clean(attrs.get("label"))
            offset += chunk_size
    except (OSError, zipfile.BadZipFile, KeyError, struct.error, ET.ParseError, ValueError):
        return {}
    return result


def _dmg_info(path: Path) -> dict:
    """Read the UDIF trailer and bounded XML property list from a macOS disk image."""
    result = {"filesystem": "UDIF", "volume_label": "", "image_variant": "", "sector_count": 0}
    try:
        size = path.stat().st_size
        if size < 512:
            return {}
        trailer = _read_at(path, size - 512, 512)
        if len(trailer) != 512 or trailer[:4] != b"koly":
            return {}
        result["image_variant"] = str(struct.unpack(">I", trailer[488:492])[0])
        result["sector_count"] = int(struct.unpack(">Q", trailer[492:500])[0])
        xml_offset, xml_length = struct.unpack(">QQ", trailer[216:232])
        if 0 < xml_length <= 16 * 1024 * 1024 and xml_offset + xml_length <= size:
            xml = _read_at(path, xml_offset, xml_length)
            info = plistlib.loads(xml)
            if isinstance(info, dict):
                def find_value(value, wanted):
                    if isinstance(value, dict):
                        for key, child in value.items():
                            if str(key).lower().replace("_", "-") in wanted and isinstance(child, (str, int)):
                                return str(child)
                            found = find_value(child, wanted)
                            if found:
                                return found
                    elif isinstance(value, list):
                        for child in value:
                            found = find_value(child, wanted)
                            if found:
                                return found
                    return ""
                label = find_value(info, {"volume-name", "volumename", "volume-label"})
                if label:
                    result["volume_label"] = _clean(label)
                result["metadata_source"] = "UDIF XML property list"
    except (OSError, struct.error, plistlib.InvalidFileException, ValueError, TypeError):
        return {}
    return result


def _xar_package_info(path: Path) -> dict:
    """Read the XAR table of contents and PackageInfo metadata from a macOS PKG."""
    result = {}
    try:
        with path.open("rb") as handle:
            header = handle.read(28)
            if len(header) != 28 or header[:4] != b"xar!":
                return result
            header_size, version = struct.unpack(">HH", header[4:8])
            compressed_len, uncompressed_len = struct.unpack(">QQ", header[8:24])
            if header_size < 28 or compressed_len > 16 * 1024 * 1024 or uncompressed_len > 32 * 1024 * 1024:
                return result
            compressed = handle.read(compressed_len)
            decoder = zlib.decompressobj()
            toc = decoder.decompress(compressed, uncompressed_len + 1)
            if len(toc) != uncompressed_len or not decoder.eof:
                return result
            root = ET.fromstring(toc)
            heap_start = header_size + compressed_len
            for node in root.iter():
                if node.tag.rsplit("}", 1)[-1] != "file":
                    continue
                name_node = next((x for x in node if x.tag.rsplit("}", 1)[-1] == "name"), None)
                if name_node is None or (name_node.text or "") != "PackageInfo":
                    continue
                data_node = next((x for x in node if x.tag.rsplit("}", 1)[-1] == "data"), None)
                if data_node is None:
                    break
                fields = {x.tag.rsplit("}", 1)[-1]: (x.text or "").strip() for x in data_node}
                length = int(fields.get("length", "0"))
                offset = int(fields.get("offset", "0"))
                if not 0 < length <= 2 * 1024 * 1024 or offset < 0:
                    break
                handle.seek(heap_start + offset)
                payload = handle.read(length)
                encoding = next((x.attrib.get("style", "") for x in data_node if x.tag.rsplit("}", 1)[-1] == "encoding"), "")
                if "gzip" in encoding:
                    import gzip
                    import io
                    with gzip.GzipFile(fileobj=io.BytesIO(payload)) as stream:
                        payload = stream.read(2 * 1024 * 1024 + 1)
                if len(payload) > 2 * 1024 * 1024:
                    break
                info = ET.fromstring(payload)
                result.update({key: _clean(info.attrib.get(key)) for key in
                               ("identifier", "version", "install-location", "auth")})
                title = next((x for x in info if x.tag.rsplit("}", 1)[-1] in {"title", "description"}), None)
                if title is not None:
                    result["display_name"] = _clean(title.text)
                result["metadata_source"] = "XAR PackageInfo"
                break
    except (OSError, ValueError, struct.error, ET.ParseError, zlib.error, EOFError):
        return {}
    return result


def _squashfs_metadata(path: Path, member: str) -> dict:
    """Read one known text metadata member through unsquashfs stdout; never extract to disk."""
    executable = shutil.which("unsquashfs")
    if not executable:
        return {}
    try:
        completed = subprocess.run([executable, "-cat", str(path), member],
            capture_output=True, text=True, timeout=30, check=False, shell=False)
        if completed.returncode != 0 or len(completed.stdout) > 1024 * 1024:
            return {}
        values = {}
        for line in completed.stdout.splitlines():
            match = re.match(r"^\s*(name|version|summary|description|architectures|base|confinement)\s*:\s*(.*?)\s*$", line, re.I)
            if match:
                values[match.group(1).lower()] = _clean(match.group(2), 500)
        return values
    except (OSError, subprocess.TimeoutExpired):
        return {}


def _msiinfo_properties(path: Path) -> dict:
    """Use optional msitools metadata reader; never install or execute the MSI."""
    executable = shutil.which("msiinfo")
    if not executable:
        return {}
    try:
        completed = subprocess.run([executable, "export", str(path), "Property"],
            capture_output=True, text=True, timeout=30, check=False, shell=False)
        if completed.returncode != 0:
            return {}
        properties = {}
        for line in completed.stdout.splitlines():
            fields = line.split("\t")
            if len(fields) >= 2:
                properties[fields[0].strip()] = fields[1].strip()
        return {key: properties.get(key, "") for key in
                ("ProductName", "ProductVersion", "Manufacturer", "ProductCode", "UpgradeCode")}
    except (OSError, subprocess.TimeoutExpired):
        return {}


def inspect_platform_file(path: Path) -> dict:
    """Inspect package and executable signatures/metadata. Never executes or mounts the item."""
    if not path.exists() or not path.is_file():
        raise ValueError("The selected item is not an available regular file")
    ext = path.suffix.lower()
    if ext not in PLATFORM_EXTENSIONS:
        raise ValueError("Unsupported software or operating-system file type")

    size = path.stat().st_size
    result = {
        "filename": path.name, "extension": ext, "size_bytes": size,
        "platform": "unknown", "item_type": "unknown", "name": "",
        "version": "", "publisher": "", "architecture": "unknown",
        "bitness": "unknown", "format": "", "os_guess": "",
        "metadata_source": [], "confidence": "low", "notes": [],
    }

    if ext in OS_IMAGE_EXTENSIONS or ext == ".iso":
        result["item_type"] = "operating_system_or_disk_image"
        result["platform"] = "cross-platform/unknown"
        result["format"] = "Disk image"
        if ext == ".iso":
            iso = _iso_info(path)
            if iso["filesystem"]:
                result.update({k: v for k, v in iso.items() if v})
                result["metadata_source"].append("ISO 9660 primary volume descriptor")
                result["confidence"] = "medium"
                result["platform"] = "Linux" if iso["os_guess"].startswith("Linux") else "Windows" if "Windows" in iso["os_guess"] else "macOS" if "macOS" in iso["os_guess"] else "unknown"
            else:
                udf = _udf_info(path)
                result.update({k: v for k, v in udf.items() if v})
                if udf["filesystem"]:
                    result["metadata_source"].append("UDF volume descriptors")
                    result["confidence"] = "medium"
                else:
                    result["notes"].append("No ISO 9660 or UDF volume descriptor found.")
        elif ext in {".wim", ".esd"}:
            result.update(platform="Windows", format=ext[1:].upper(), item_type="Windows deployment image")
        return result

    if ext in WINDOWS_EXTENSIONS:
        result["platform"] = "Windows"
        result["item_type"] = "Windows installer or executable"
        if ext in {".exe", ".dll", ".sys"}:
            binary = _binary_info(path)
            result.update({k: v for k, v in binary.items() if v})
            result["format"] = binary.get("binary_format", "")
            if binary.get("binary_format", "").startswith("Windows PE"):
                result["confidence"] = "medium"
                result["metadata_source"].append("PE executable signature")
                try:
                    import pefile
                    pe = pefile.PE(str(path), fast_load=True)
                    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
                    for entry in getattr(pe, "FileInfo", []):
                        for group in entry:
                            for item in group:
                                key = item.Name.decode(errors="ignore") if isinstance(item.Name, bytes) else str(item.Name)
                                value = item.String.decode(errors="ignore") if isinstance(item.String, bytes) else str(item.String)
                                key = key.lower()
                                if key in {"productname", "filedescription"} and not result["name"]:
                                    result["name"] = _clean(value)
                                elif key in {"companyname", "legalcopyright"} and not result["publisher"]:
                                    result["publisher"] = _clean(value)
                                elif key == "fileversion" and not result["version"]:
                                    result["version"] = _clean(value)
                    pe.close()
                    if result["name"] or result["publisher"] or result["version"]:
                        result["metadata_source"].append("Windows PE version resource")
                        result["confidence"] = "high"
                except ImportError:
                    result["notes"].append("Install optional pefile for embedded Windows publisher/version metadata.")
                except Exception as exc:
                    result["notes"].append("PE version resource could not be read: " + _clean(exc, 180))
        elif ext in {".msi", ".msix", ".appx"}:
            result["format"] = ext[1:].upper()
            if ext in {".msix", ".appx"}:
                manifest = _msix_manifest(path)
                result.update({k: v for k, v in manifest.items() if k in {"name", "version", "publisher", "architecture"}})
                if manifest:
                    result["name"] = _clean(manifest.get("display_name") or result["name"])
                    result["metadata_source"].append("AppxManifest.xml")
                    result["confidence"] = "high"
                    if manifest.get("executable"):
                        result["notes"].append("Application executable: " + _clean(manifest.get("executable")))
                else:
                    result["notes"].append("No readable AppxManifest.xml was found in the package.")
            else:
                properties = _msiinfo_properties(path)
                result["name"] = _clean(properties.get("ProductName"))
                result["version"] = _clean(properties.get("ProductVersion"))
                result["publisher"] = _clean(properties.get("Manufacturer"))
                if any(properties.values()):
                    result["metadata_source"].append("msitools MSI Property table")
                    result["confidence"] = "high"
                    result["notes"].append("MSI metadata was read by the optional msiinfo utility; package was not installed.")
                else:
                    result["notes"].append("MSI signature recognised. Install msitools for read-only ProductName, version and manufacturer metadata.")
        elif ext in {".wim", ".esd"}:
            result["format"] = ext[1:].upper()
        return result

    if ext in MACOS_EXTENSIONS:
        result["platform"] = "macOS"
        result["item_type"] = "macOS installer or disk image"
        result["format"] = ext[1:].upper()
        if ext == ".dmg":
            dmg = _dmg_info(path)
            if dmg:
                result.update({k: v for k, v in dmg.items() if k != "metadata_source" and v not in ("", None)})
                result["metadata_source"].append(dmg.get("metadata_source", "Apple UDIF trailer"))
                result["confidence"] = "high" if dmg.get("volume_label") else "medium"
            else:
                result["notes"].append("UDIF trailer not found or its metadata could not be decoded.")
        else:
            try:
                if _read_at(path, 0, 4) == b"xar!":
                    result["metadata_source"].append("Apple XAR package signature")
                    package = _xar_package_info(path)
                    result["name"] = _clean(package.get("display_name") or package.get("identifier"))
                    result["version"] = _clean(package.get("version"))
                    result["publisher"] = ""
                    if package:
                        result["metadata_source"].append(package.get("metadata_source", "XAR PackageInfo"))
                        result["confidence"] = "high"
                    else:
                        result["confidence"] = "medium"
            except OSError:
                pass
        result["notes"].append("Package recognised safely; contents are not mounted or installed.")
        return result

    if ext in LINUX_EXTENSIONS:
        result["platform"] = "Linux"
        result["item_type"] = "Linux package or executable"
        result["format"] = ext[1:].upper()
        if ext == ".deb":
            fields = _deb_control(path)
            result["name"] = fields.get("package", "")
            result["version"] = fields.get("version", "")
            result["publisher"] = fields.get("maintainer", "")
            result["architecture"] = fields.get("architecture", "unknown")
            if fields:
                result["metadata_source"].append("Debian control metadata")
                result["confidence"] = "high"
        elif ext == ".rpm":
            try:
                import rpmfile
                with rpmfile.open(str(path)) as rpm:
                    result["name"] = _clean(getattr(rpm, "name", ""))
                    result["version"] = _clean(getattr(rpm, "version", ""))
                    result["architecture"] = _clean(getattr(rpm, "arch", "unknown"))
                    result["publisher"] = _clean(getattr(rpm, "vendor", ""))
                    if result["name"] or result["version"]:
                        result["metadata_source"].append("RPM package header")
                        result["confidence"] = "high"
            except ImportError:
                result["notes"].append("Install optional rpmfile for RPM package header metadata.")
            except Exception as exc:
                result["notes"].append("RPM metadata could not be read: " + _clean(exc, 180))
        elif ext in {".appimage", ".run", ".bin"}:
            binary = _binary_info(path)
            result.update({k: v for k, v in binary.items() if v})
            if binary.get("binary_format") == "ELF":
                result["metadata_source"].append("ELF binary header")
                result["confidence"] = "medium"
        elif ext == ".snap":
            metadata = _squashfs_metadata(path, "meta/snap.yaml")
            result["name"] = _clean(metadata.get("name"))
            result["version"] = _clean(metadata.get("version"))
            if metadata:
                result["metadata_source"].append("snap.yaml via unsquashfs stdout")
                result["confidence"] = "high"
            else:
                result["notes"].append("Install the free unsquashfs utility to read snap.yaml without extracting the package.")
        else:
            result["notes"].append("Package type recognised by extension; package manifest inspection is not yet available.")
        return result

    if ext in {".apk", ".jar"}:
        result["platform"] = "Android/Java"
        result["item_type"] = "Java or Android package"
        result["format"] = ext[1:].upper()
        if ext == ".jar":
            manifest = _java_manifest(path)
            result["name"] = manifest.get("implementation_title") or manifest.get("bundle_name") or ""
            result["version"] = manifest.get("implementation_version") or manifest.get("bundle_version") or ""
            result["publisher"] = manifest.get("implementation_vendor") or ""
            if manifest:
                result["metadata_source"].append("Java archive manifest")
                result["confidence"] = "high"
        else:
            manifest = _apk_manifest(path)
            result["name"] = _clean(manifest.get("application_label") or manifest.get("package"))
            result["version"] = _clean(manifest.get("version_name") or manifest.get("version_code"))
            result["notes"].append("Android package ID: " + _clean(manifest.get("package")))
            if manifest:
                result["metadata_source"].append("AndroidManifest.xml")
                result["confidence"] = "high"
            else:
                result["notes"].append("AndroidManifest.xml could not be decoded; no package metadata was guessed.")
        return result
    return result


def inspect_app_bundle(bundle: Path) -> dict:
    """Read macOS .app/Contents/Info.plist without launching the application."""
    if bundle.suffix.lower() != ".app" or not bundle.is_dir():
        raise ValueError("Select a macOS .app bundle directory")
    plist_path = bundle / "Contents" / "Info.plist"
    if not plist_path.is_file():
        raise ValueError("App bundle has no Contents/Info.plist")
    try:
        with plist_path.open("rb") as handle:
            info = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException) as exc:
        raise ValueError(f"Could not read app bundle metadata: {exc}") from exc
    return {
        "filename": bundle.name, "platform": "macOS", "item_type": "macOS application bundle",
        "name": _clean(info.get("CFBundleDisplayName") or info.get("CFBundleName")),
        "version": _clean(info.get("CFBundleShortVersionString") or info.get("CFBundleVersion")),
        "publisher": _clean(info.get("NSHumanReadableCopyright")),
        "bundle_identifier": _clean(info.get("CFBundleIdentifier")),
        "executable": _clean(info.get("CFBundleExecutable")),
        "architecture": "see bundled executable",
        "metadata_source": ["Contents/Info.plist"], "confidence": "high",
        "executed": False,
    }
