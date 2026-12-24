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
