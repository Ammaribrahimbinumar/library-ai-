from fastapi import HTTPException

from libraryai.power_organiser import clean_filename, _child


def test_filename_cleanup_replaces_plus_underscores_and_decodes():
    assert clean_filename("God+Father+by+Mahmood+Ahmed+Moodi.PDF") == "God Father by Mahmood Ahmed Moodi.pdf"
    assert clean_filename("My__Book%20Title.pdf") == "My Book Title.pdf"


def test_filename_cleanup_handles_empty_and_reserved_names():
    assert clean_filename("___ .pdf") == "Untitled.pdf"
    assert clean_filename("CON.pdf") == "_CON.pdf"


def test_child_rejects_parent_traversal(tmp_path):
    try:
        _child(tmp_path.resolve(), "../outside")
    except HTTPException as exc:
        assert exc.status_code == 400
    else:
        raise AssertionError("Parent traversal must be rejected")


def test_child_allows_safe_nested_folder(tmp_path):
    root = tmp_path.resolve()
    assert _child(root, "Books/Urdu").is_relative_to(root)
