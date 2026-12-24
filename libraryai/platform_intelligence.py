from __future__ import annotations

import json
import plistlib
import re
import struct
import tarfile
import zipfile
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
            result.update({k: v for k, v in iso.items() if v})
            if iso["filesystem"]:
                result["metadata_source"].append("ISO 9660 primary volume descriptor")
                result["confidence"] = "medium" if iso["os_guess"] else "medium"
                result["platform"] = "Linux" if iso["os_guess"].startswith("Linux") else "Windows" if "Windows" in iso["os_guess"] else "macOS" if "macOS" in iso["os_guess"] else "unknown"
            else:
                result["notes"].append("No ISO 9660 primary volume descriptor found; may use UDF or another layout.")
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
                result["notes"].append("MSI package signature recognised; Windows Installer database metadata is not parsed yet.")
        elif ext in {".wim", ".esd"}:
            result["format"] = ext[1:].upper()
        return result

    if ext in MACOS_EXTENSIONS:
        result["platform"] = "macOS"
        result["item_type"] = "macOS installer or disk image"
        result["format"] = ext[1:].upper()
        if ext == ".dmg":
            try:
                trailer = _read_at(path, max(0, size - 512), min(512, size))
                if b"koly" in trailer:
                    result["metadata_source"].append("Apple UDIF trailer signature")
                    result["confidence"] = "medium"
            except OSError:
                pass
        else:
            try:
                if _read_at(path, 0, 4) == b"xar!":
                    result["metadata_source"].append("Apple XAR package signature")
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
            result["notes"].append("APK recognised. AndroidManifest.xml is often binary XML and needs a dedicated decoder for full metadata.")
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
