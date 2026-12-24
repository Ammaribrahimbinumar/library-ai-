from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1] / "assets"
ROOT.mkdir(parents=True, exist_ok=True)
S = 1024
im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
ImageDraw.Draw(shadow).rounded_rectangle((72, 82, 952, 962), radius=190, fill=(5, 30, 80, 90))
im.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(34)))
tile = Image.new("RGBA", (S, S), (0, 0, 0, 0))
td = ImageDraw.Draw(tile)
for y in range(64, 944):
    t = (y - 64) / 880
    td.line((64, y, 960, y), fill=(int(18*t), int(108-44*t), int(245-36*t), 255))
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle((64, 64, 960, 960), radius=190, fill=255)
im.alpha_composite(Image.composite(tile, Image.new("RGBA", (S, S), (0, 0, 0, 0)), mask))
d = ImageDraw.Draw(im)
d.rounded_rectangle((172, 244, 850, 800), radius=72, fill=(4,55,155,255), outline=(74,174,255,255), width=16)
d.rounded_rectangle((180, 310, 846, 802), radius=66, fill=(14,119,245,255), outline=(112,202,255,255), width=12)
d.polygon([(198,360),(470,410),(512,450),(512,830),(226,766),(190,710)], fill=(236,246,255,255))
d.polygon([(826,360),(554,410),(512,450),(512,830),(798,766),(834,710)], fill=(255,255,255,255))
d.line((512,452,512,822), fill=(151,183,225,255), width=12)
for line in [(250,520,440,554),(250,580,440,614),(250,640,414,670),(584,554,774,520),(584,614,774,580),(610,670,774,640)]:
    d.line(line, fill=(150,180,220,255), width=12)
d.text((635,420), "AI", fill=(0,94,220,255), stroke_width=1)
d.ellipse((280,430,650,800), fill=(8,42,112,255), outline=(2,24,76,255), width=8)
d.ellipse((312,462,618,768), fill=(245,250,255,255), outline=(95,177,255,255), width=10)
d.rounded_rectangle((570,710,650,910), radius=38, fill=(5,31,91,255))
d.polygon([(464,520),(484,570),(534,590),(484,610),(464,660),(444,610),(394,590),(444,570)], fill=(0,119,255,255))
d.polygon([(552,636),(565,668),(597,681),(565,694),(552,726),(539,694),(507,681),(539,668)], fill=(0,119,255,255))
for box, col in [((770,160,850,240),(112,205,255,255)),((860,260,916,316),(190,229,255,255)),((820,340,876,396),(58,157,255,255))]:
    d.rounded_rectangle(box, radius=16, fill=col)
icon = im.resize((512,512), Image.Resampling.LANCZOS)
icon.save(ROOT/"libraryai.png", optimize=True)
icon.save(ROOT/"libraryai.ico", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
icon.save(ROOT/"libraryai.icns", format="ICNS")
print("Created assets/libraryai.png, .ico and .icns")
