import sqlite3
from fastapi.testclient import TestClient
from libraryai.config import database_path
from libraryai.db import initialize_database
from libraryai.advanced_intelligence import initialize_advanced_database
from libraryai.main import app

def test_schema_initialisation_repeatable(tmp_path, monkeypatch):
    monkeypatch.setenv('LIBRARYAI_DATA_DIR', str(tmp_path / 'data'))
    initialize_database(); initialize_advanced_database(); initialize_database(); initialize_advanced_database()
    with sqlite3.connect(database_path()) as db:
        names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {'collections','roots','files','document_metadata','backup_settings','audit_log','image_hash_variants','duplicate_reviews'} <= names

def test_health_and_collection_api(tmp_path, monkeypatch):
    monkeypatch.setenv('LIBRARYAI_DATA_DIR', str(tmp_path / 'api-data'))
    with TestClient(app) as client:
        assert client.get('/api/health').json()['status'] == 'ok'
        response = client.post('/api/collections', json={'name':'Test library','description':'CI'})
        assert response.status_code == 200
        assert any(x['name']=='Test library' for x in client.get('/api/collections').json())

def test_backup_restore_keeps_safety_copy(tmp_path, monkeypatch):
    monkeypatch.setenv('LIBRARYAI_DATA_DIR', str(tmp_path / 'restore-data'))
    with TestClient(app) as client:
        first = client.post('/api/collections', json={'name':'Original'})
        assert first.status_code == 200
        backup = client.post('/api/backup/database')
        assert backup.status_code == 200
        filename = backup.json()['filename']
        client.post('/api/collections', json={'name':'Temporary'})
        restored = client.post('/api/backup/restore', params={'filename':filename})
        assert restored.status_code == 200
        names = {x['name'] for x in client.get('/api/collections').json()}
        assert names == {'Original'}
        assert restored.json()['safety_backup']

def test_safe_rename_undo_and_empty_directory_guard(tmp_path, monkeypatch):
    monkeypatch.setenv('LIBRARYAI_DATA_DIR', str(tmp_path / 'file-ops-data'))
    library = tmp_path / 'library'
    library.mkdir()
    source = library / 'original.txt'
    source.write_text('keep this data', encoding='utf-8')
    with TestClient(app) as client:
        collection = client.post('/api/collections', json={'name':'File operations'}).json()
        root = client.post('/api/roots', json={'collection_id':collection['id'],'path':str(library),'label':'test'}).json()
        with __import__('libraryai.db', fromlist=['connect']).connect() as db:
            cursor = db.execute("INSERT INTO files(root_id,path,name,extension,size_bytes,category,scan_status) VALUES (?,?,?,?,?,?,?)",
                (root['id'],str(source),source.name,'.txt',source.stat().st_size,'other','indexed'))
            file_id = cursor.lastrowid
        renamed = client.post(f'/api/files/{file_id}/rename', params={'new_name':'renamed.txt'})
        assert renamed.status_code == 200
        assert not source.exists() and (library / 'renamed.txt').is_file()
        history = client.get('/api/organise/history', params={'root_id':root['id']}).json()
        operation_id = history[0]['id']
        undone = client.post(f'/api/organise/undo/{operation_id}')
        assert undone.status_code == 200
        assert source.read_text(encoding='utf-8') == 'keep this data'
        made = client.post('/api/directories', json={'root_id':root['id'],'relative_path':'safe-folder'})
        assert made.status_code == 200
        child = library / 'safe-folder' / 'do-not-delete.txt'
        child.write_text('preserve', encoding='utf-8')
        refused = client.delete('/api/directories', params={'root_id':root['id'],'relative_path':'safe-folder'})
        assert refused.status_code == 409
        assert child.read_text(encoding='utf-8') == 'preserve'

def test_frozen_data_directories_are_per_user_and_platform_safe(tmp_path, monkeypatch):
    from libraryai import config
    monkeypatch.delenv('LIBRARYAI_DATA_DIR', raising=False)
    monkeypatch.setattr(config.sys, 'frozen', True, raising=False)
    monkeypatch.setattr(config.sys, 'platform', 'win32')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    assert config.data_directory() == tmp_path / 'local' / 'LibraryAI'
    monkeypatch.setattr(config.sys, 'platform', 'darwin')
    assert config.data_directory() == config.Path.home() / 'Library' / 'Application Support' / 'LibraryAI'
    monkeypatch.setattr(config.sys, 'platform', 'linux')
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'xdg'))
    assert config.data_directory() == tmp_path / 'xdg' / 'libraryai'

def test_pdf_metadata_and_text_extraction(tmp_path):
    import pymupdf
    from libraryai.document_intelligence import analyze_pdf
    path = tmp_path / 'sample.pdf'
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), 'LibraryAI sample electronics reference')
    document.set_metadata({'title':'Electronics Reference','author':'Test Author'})
    document.save(path)
    document.close()
    result = analyze_pdf(path)
    assert result['title'] == 'Electronics Reference'
    assert result['author'] == 'Test Author'
    assert 'electronics reference' in result['extracted_text'].lower()

def test_ocr_processes_every_page_without_page_cap(tmp_path, monkeypatch):
    import pymupdf
    from libraryai import ocr
    path = tmp_path / 'many-pages.pdf'
    document = pymupdf.open()
    for index in range(30):
        page = document.new_page()
        page.insert_text((72, 72), f'Page {index + 1}')
    document.save(path)
    document.close()
    monkeypatch.setattr(ocr, 'ocr_status', lambda: {'available':True,'installed_languages':['eng']})
    monkeypatch.setattr(ocr.pytesseract, 'image_to_string', lambda image, **kwargs: 'recognised text')
    result = ocr.ocr_pdf(path, languages='eng')
    assert result['pages_processed'] == 30
    assert result['total_pages'] == 30
    assert result['truncated'] is False
    assert result['ocr_text'].count('recognised text') == 30

def test_scan_hashes_duplicates_and_marks_removed_files_missing(tmp_path, monkeypatch):
    from libraryai.scanner import scan_root
    from libraryai.db import connect
    monkeypatch.setenv('LIBRARYAI_DATA_DIR', str(tmp_path / 'scan-data'))
    library = tmp_path / 'scan-library'
    library.mkdir()
    first = library / 'first.txt'
    second = library / 'second.txt'
    first.write_text('same exact content', encoding='utf-8')
    second.write_text('same exact content', encoding='utf-8')
    with TestClient(app) as client:
        collection = client.post('/api/collections', json={'name':'Scan test'}).json()
        root = client.post('/api/roots', json={'collection_id':collection['id'],'path':str(library),'label':'scan test'}).json()
        scan = scan_root(root['id'])
        assert scan['status'] == 'completed' and scan['files_seen'] == 2
        groups = client.get('/api/duplicates').json()
        assert len(groups) == 1 and groups[0]['copies'] == 2
        second.unlink()
        scan_root(root['id'])
        groups = client.get('/api/duplicates').json()
        assert groups == []
        with connect() as db:
            missing = db.execute('SELECT scan_status FROM files WHERE path=?', (str(second),)).fetchone()
        assert missing['scan_status'] == 'missing'

def test_image_ocr_api_saves_layout_and_makes_labels_searchable(tmp_path, monkeypatch):
    from PIL import Image
    import libraryai.main as main_module
    from libraryai.scanner import scan_root
    monkeypatch.setenv('LIBRARYAI_DATA_DIR', str(tmp_path / 'image-ocr-data'))
    library = tmp_path / 'image-ocr-library'
    library.mkdir()
    Image.new('RGB', (120, 80), 'white').save(library / 'circuit.png')
    monkeypatch.setattr(main_module, 'ocr_image', lambda path, languages: {'text':'R1 10k resistor','words':[{'text':'R1','left':1}], 'layout':[{'text':'R1 10k resistor'}], 'word_count':3, 'languages':languages, 'width':120, 'height':80})
    with TestClient(app) as client:
        collection = client.post('/api/collections', json={'name':'Image OCR'}).json()
        root = client.post('/api/roots', json={'collection_id':collection['id'],'path':str(library),'label':'image OCR'}).json()
        scan_root(root['id'])
        items = client.get('/api/files').json()['items']
        file_id = items[0]['id']
        saved = client.post(f'/api/files/{file_id}/ocr-image', params={'languages':'eng'})
        assert saved.status_code == 200 and saved.json()['word_count'] == 3
        fetched = client.get(f'/api/files/{file_id}/image-ocr')
        assert fetched.json()['layout'][0]['text'] == 'R1 10k resistor'
        found = client.get('/api/files', params={'q':'10k resistor'}).json()
        assert found['total'] == 1

def test_organiser_can_apply_previewed_suggested_filename_and_undo(tmp_path, monkeypatch):
    import pymupdf
    from libraryai.db import connect
    from libraryai.scanner import scan_root
    monkeypatch.setenv('LIBRARYAI_DATA_DIR', str(tmp_path / 'rename-organiser-data'))
    library = tmp_path / 'rename-organiser-library'
    library.mkdir()
    source = library / 'unknown-book.pdf'
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72,72),'Basic electronics study guide')
    doc.save(source)
    doc.close()
    with TestClient(app) as client:
        collection = client.post('/api/collections', json={'name':'Rename organiser'}).json()
        root = client.post('/api/roots', json={'collection_id':collection['id'],'path':str(library),'label':'rename organiser'}).json()
        scan_root(root['id'])
        with connect() as db:
            file_row = db.execute('SELECT id FROM files WHERE path=?',(str(source),)).fetchone()
            db.execute('INSERT INTO document_metadata(file_id,title,author,language_hint,extracted_text) VALUES (?,?,?,?,?)',(file_row['id'],'Basic Electronics','Ammar Ibrahim','English','basic electronics'))
        preview = client.post('/api/organise/preview', json={'root_id':root['id'],'file_ids':[],'rename_suggested':True}).json()
        item = next(x for x in preview['items'] if x['file_id']==file_row['id'])
        assert item['rename_will_apply'] is True
        assert item['destination'].endswith('Basic Electronics - Ammar Ibrahim.pdf')
        applied = client.post('/api/organise/apply', json={'root_id':root['id'],'file_ids':[],'rename_suggested':True})
        assert applied.status_code == 200
        assert not source.exists()
        from pathlib import Path
        destination = Path(item['destination'])
        assert destination.is_file()
        history = client.get('/api/organise/history', params={'root_id':root['id']}).json()
        undone = client.post(f'/api/organise/undo/{history[0]["id"]}')
        assert undone.status_code == 200 and source.is_file()

def test_changed_drive_identity_requires_explicit_acknowledgement(tmp_path, monkeypatch):
    import libraryai.advanced_intelligence as advanced
    monkeypatch.setenv('LIBRARYAI_DATA_DIR', str(tmp_path / 'drive-identity-data'))
    library = tmp_path / 'registered-drive'
    library.mkdir()
    with TestClient(app) as client:
        collection = client.post('/api/collections', json={'name':'Drive identity'}).json()
        root = client.post('/api/roots', json={'collection_id':collection['id'],'path':str(library),'label':'External SSD'}).json()
        monkeypatch.setattr(advanced, '_device_identity', lambda path: ('device-A','NTFS',1000,500))
        assert client.post('/api/drives/refresh-identities').status_code == 200
        monkeypatch.setattr(advanced, '_device_identity', lambda path: ('device-B','NTFS',1000,500))
        refreshed = client.post('/api/drives/refresh-identities').json()
        assert refreshed['roots'][0]['identity_changed'] is True
        identities = client.get('/api/drives/identities').json()
        assert identities[0]['identity_changed'] == 1
        blocked = client.post(f"/api/roots/{root['id']}/scan")
        assert blocked.status_code == 409
        acknowledged = client.post('/api/drives/acknowledge-identity', params={'root_id':root['id']})
        assert acknowledged.status_code == 200
        identities = client.get('/api/drives/identities').json()
        assert identities[0]['identity_changed'] == 0
        assert identities[0]['device_id'] == 'device-B'

def test_root_remap_updates_catalogue_paths_without_moving_files(tmp_path, monkeypatch):
    from libraryai.db import connect
    from libraryai.scanner import scan_root
    monkeypatch.setenv('LIBRARYAI_DATA_DIR', str(tmp_path / 'remap-data'))
    old_root = tmp_path / 'old-drive' / 'Library'
    new_root = tmp_path / 'new-drive' / 'Library'
    old_root.mkdir(parents=True)
    new_root.mkdir(parents=True)
    (old_root / 'book.pdf').write_bytes(b'old source remains')
    (new_root / 'book.pdf').write_bytes(b'copied file already here')
    with TestClient(app) as client:
        collection = client.post('/api/collections', json={'name':'Remap test'}).json()
        root = client.post('/api/roots', json={'collection_id':collection['id'],'path':str(old_root),'label':'Remappable library'}).json()
        scan_root(root['id'])
        refused = client.post(f'/api/roots/{root["id"]}/remap', params={'new_path':str(new_root)})
        assert refused.status_code == 400
        remapped = client.post(f'/api/roots/{root["id"]}/remap', params={'new_path':str(new_root),'confirm':'true'})
        assert remapped.status_code == 200
        assert remapped.json()['files_present_at_new_path'] == 1
        with connect() as db:
            saved_root = db.execute('SELECT path FROM roots WHERE id=?',(root['id'],)).fetchone()
            saved_file = db.execute('SELECT path,sha256 FROM files WHERE root_id=?',(root['id'],)).fetchone()
        assert saved_root['path'] == str(new_root.resolve())
        assert saved_file['path'] == str((new_root / 'book.pdf').resolve())
        assert saved_file['sha256'] is None
        assert (old_root / 'book.pdf').is_file() and (new_root / 'book.pdf').is_file()
