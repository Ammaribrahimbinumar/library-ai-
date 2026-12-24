import zipfile
from libraryai.archive_intelligence import inspect_archive

def test_archive_listing_flags_traversal_without_extracting(tmp_path):
    path = tmp_path / 'sample.zip'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('books/book.pdf', b'content')
        archive.writestr('../escape.txt', b'not extracted')
    result = inspect_archive(path)
    assert result['file_count'] == 2 and result['extracted'] is False
    assert sum(x['path_traversal_name'] for x in result['members']) == 1
