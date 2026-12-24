from libraryai.advanced_intelligence import _fingerprint, _jaccard, _normalise

def test_fingerprint_and_normalisation():
    assert _normalise('Hello, WORLD! اردو') == _normalise('hello world اردو')
    assert _fingerprint('one two three four five six') == _fingerprint('one two three four five six')
    assert len(_fingerprint('one two three four five six')[0]) == 64

def test_jaccard():
    assert _jaccard({'a','b'}, {'b','c'}) == 1/3
    assert _jaccard(set(), set()) == 0

def test_drive_identity_returns_best_effort_capacity(tmp_path):
    from libraryai.advanced_intelligence import _device_identity
    device, filesystem, total, free = _device_identity(tmp_path)
    assert device
    assert filesystem
    assert total is None or total > 0
    assert free is None or free >= 0
