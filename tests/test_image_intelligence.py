from pathlib import Path
from PIL import Image, ImageDraw
from libraryai.image_intelligence import hash_distance, inspect_image, thumbnail_bytes

def test_image_inspection_and_variants(tmp_path):
    path = tmp_path / 'diagram.png'
    image = Image.new('RGB', (320, 220), 'white')
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 40, 110, 120), outline='black', width=4)
    image.save(path)
    before = path.read_bytes()
    result = inspect_image(path)
    assert (result['width'], result['height']) == (320, 220)
    assert set(result['variant_hashes']) == {'original', 'rotate90', 'rotate180', 'rotate270', 'center_crop'}
    assert path.read_bytes() == before
    assert thumbnail_bytes(path)

def test_hash_distance():
    assert hash_distance('0000000000000000', '0000000000000001') == 1
    assert hash_distance('bad', '0000000000000000') == 64

def test_image_ocr_returns_searchable_words_and_layout(tmp_path, monkeypatch):
    from PIL import Image
    from libraryai import image_ocr
    path = tmp_path / 'schematic.png'
    Image.new('RGB', (200, 100), 'white').save(path)
    monkeypatch.setattr(image_ocr, 'ocr_status', lambda: {'available':True,'installed_languages':['eng']})
    fake = {'text':['R1','10k',''], 'conf':['95','88','-1'], 'left':[10,45,0], 'top':[20,20,0],
            'width':[15,20,0], 'height':[10,10,0], 'block_num':[1,1,0], 'par_num':[1,1,0], 'line_num':[1,1,0]}
    monkeypatch.setattr(image_ocr.pytesseract, 'image_to_data', lambda *a, **k: fake)
    result = image_ocr.ocr_image(path, languages='eng')
    assert result['text'] == 'R1 10k'
    assert result['word_count'] == 2
    assert result['words'][0]['left'] == 10
    assert result['layout'][0]['text'] == 'R1 10k'
