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
