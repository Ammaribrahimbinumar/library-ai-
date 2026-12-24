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
