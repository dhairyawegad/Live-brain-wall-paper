"""Make AppIcon.icns from the v4 preview frame: the brain on a black rounded square."""
import os, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFilter

src, out = sys.argv[1], sys.argv[2]
im = Image.open(src).convert("RGB")
# square crop around the brain (frame is 3840x2160, brain roughly centred slightly right)
cx, cy, half = 1935, 1050, 880
art = im.crop((cx - half, cy - half, cx + half, cy + half)).resize((824, 824), Image.LANCZOS)
canvas = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
mask = Image.new("L", (824, 824), 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, 823, 823), radius=185, fill=255)
shadow = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
sm = Image.new("L", (1024, 1024), 0)
ImageDraw.Draw(sm).rounded_rectangle((100, 112, 923, 935), radius=185, fill=110)
shadow.putalpha(sm.filter(ImageFilter.GaussianBlur(14)))
canvas = Image.alpha_composite(canvas, shadow)
tile = Image.new("RGBA", (824, 824), (0, 0, 0, 255))
tile.paste(art, (0, 0))
tile.putalpha(mask)
canvas.alpha_composite(tile, (100, 100))
with tempfile.TemporaryDirectory() as d:
    iconset = os.path.join(d, "AppIcon.iconset")
    os.mkdir(iconset)
    for s in (16, 32, 128, 256, 512):
        canvas.resize((s, s), Image.LANCZOS).save(f"{iconset}/icon_{s}x{s}.png")
        canvas.resize((s * 2, s * 2), Image.LANCZOS).save(f"{iconset}/icon_{s}x{s}@2x.png")
    subprocess.run(["iconutil", "-c", "icns", iconset, "-o", out], check=True)
canvas.save(out.replace(".icns", "-1024.png"))
print("icon ->", out)
