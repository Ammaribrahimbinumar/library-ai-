import zipfile
from libraryai.platform_intelligence import inspect_platform_file

def test_msix_manifest_metadata(tmp_path):
    path = tmp_path / 'sample.msix'
    xml = '''<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"><Identity Name="Example.App" Publisher="CN=Example" Version="2.4.1.0" ProcessorArchitecture="x64"/><Properties><DisplayName>Example Application</DisplayName></Properties><Applications><Application Id="Main" Executable="app.exe"/></Applications></Package>'''
    with zipfile.ZipFile(path, 'w') as archive: archive.writestr('AppxManifest.xml', xml)
    result = inspect_platform_file(path)
    assert result['name'] == 'Example Application'
    assert result['version'] == '2.4.1.0'
    assert result['architecture'] == 'x64'

def test_jar_manifest_metadata(tmp_path):
    path = tmp_path / 'sample.jar'
    with zipfile.ZipFile(path, 'w') as archive: archive.writestr('META-INF/MANIFEST.MF', 'Implementation-Title: Example Tool\nImplementation-Version: 3.2\nImplementation-Vendor: Example Org\n')
    result = inspect_platform_file(path)
    assert result['name'] == 'Example Tool'
    assert result['version'] == '3.2'

def test_unsupported_extension(tmp_path):
    path = tmp_path / 'file.txt'; path.write_text('x')
    try: inspect_platform_file(path)
    except ValueError: return
    assert False, 'Unsupported file should be rejected'

def test_apk_text_manifest_metadata(tmp_path):
    path = tmp_path / "sample.apk"
    manifest = b'''<manifest xmlns:android="http://schemas.android.com/apk/res/android"
      package="org.example.demo" android:versionCode="12" android:versionName="1.2">
      <application android:label="Demo App"/>
    </manifest>'''
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("AndroidManifest.xml", manifest)
    result = inspect_platform_file(path)
    assert result["name"] == "Demo App"
    assert "org.example.demo" in result["notes"][0]
    assert result["version"] == "1.2"


def test_udf_volume_descriptor_detection(tmp_path):
    import struct
    from libraryai.platform_intelligence import _udf_info
    path = tmp_path / "disc.iso"
    with path.open("wb") as handle:
        handle.truncate(258 * 2048)
    with path.open("r+b") as handle:
        handle.seek(16 * 2048 + 1); handle.write(b"BEA01")
        handle.seek(17 * 2048 + 1); handle.write(b"NSR03")
        anchor = bytearray(2048)
        struct.pack_into("<H", anchor, 0, 2)
        struct.pack_into("<II", anchor, 16, 2048, 257)
        handle.seek(256 * 2048); handle.write(anchor)
        lvd = bytearray(2048)
        struct.pack_into("<H", lvd, 0, 6)
        label = bytearray(128)
        label[0] = 8
        label[1:8] = b"TESTVOL"
        label[-1] = 8
        lvd[84:212] = label
        handle.seek(257 * 2048); handle.write(lvd)
    info = _udf_info(path)
    assert info["filesystem"] == "UDF"
    assert info["volume_label"] == "TESTVOL"

def test_macos_pkg_xar_package_info(tmp_path):
    import struct
    import zlib
    path = tmp_path / "example.pkg"
    package_info = b'<pkg-info identifier="org.example.pkg" version="5.1" install-location="/" auth="root"><title>Example Installer</title></pkg-info>'
    toc = (f'<xar><toc><file><name>PackageInfo</name><type>file</type><data><length>{len(package_info)}</length><offset>0</offset><size>{len(package_info)}</size></data></file></toc></xar>').encode()
    compressed = zlib.compress(toc)
    header = b"xar!" + struct.pack(">HHQQI", 28, 1, len(compressed), len(toc), 0)
    path.write_bytes(header + compressed + package_info)
    result = inspect_platform_file(path)
    assert result["platform"] == "macOS"
    assert result["name"] == "Example Installer"
    assert result["version"] == "5.1"
    assert result["confidence"] == "high"

def test_debian_package_control_metadata(tmp_path):
    import io
    import tarfile
    path = tmp_path / 'sample.deb'
    control_bytes = b'Package: example-app\nVersion: 7.4.1\nArchitecture: amd64\nMaintainer: Example Org\n'
    tar_buffer = io.BytesIO()
    with tarfile.open(fileobj=tar_buffer, mode='w:gz') as archive:
        info = tarfile.TarInfo('./control')
        info.size = len(control_bytes)
        archive.addfile(info, io.BytesIO(control_bytes))
    members = [('debian-binary', b'2.0\n'), ('control.tar.gz', tar_buffer.getvalue())]
    raw = bytearray(b'!<arch>\n')
    for name, data in members:
        header = (f'{name + chr(47):<16}{0:<12}{0:<6}{0:<6}{0o100644:<8}{len(data):<10}`\n').encode('ascii')
        raw.extend(header)
        raw.extend(data)
        if len(data) % 2:
            raw.extend(b'\n')
    path.write_bytes(raw)
    result = inspect_platform_file(path)
    assert result['name'] == 'example-app'
    assert result['version'] == '7.4.1'
    assert result['architecture'] == 'amd64'

def test_dmg_udif_volume_metadata(tmp_path):
    import plistlib
    import struct
    path = tmp_path / 'sample.dmg'
    xml = plistlib.dumps({'volume-name':'Sample Volume'})
    trailer = bytearray(512)
    trailer[:4] = b'koly'
    struct.pack_into('>I', trailer, 488, 1)
    struct.pack_into('>Q', trailer, 492, 4096)
    struct.pack_into('>QQ', trailer, 216, 0, len(xml))
    path.write_bytes(xml + trailer)
    result = inspect_platform_file(path)
    assert result['platform'] == 'macOS'
    assert result['volume_label'] == 'Sample Volume'
    assert result['sector_count'] == 4096
