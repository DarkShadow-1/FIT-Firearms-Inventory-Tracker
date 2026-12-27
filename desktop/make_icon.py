"""Draw the FIT app icon (green rounded square with "FIT") as .ico and .png."""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent)
size = 512
img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((16, 16, size - 16, size - 16), radius=96, fill=(61, 90, 60, 255))
font = None
for name in ("arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"):
    try:
        font = ImageFont.truetype(name, 210)
        break
    except OSError:
        continue
font = font or ImageFont.load_default(size=210)
box = d.textbbox((0, 0), "FIT", font=font)
w, h = box[2] - box[0], box[3] - box[1]
d.text(((size - w) / 2 - box[0], (size - h) / 2 - box[1]), "FIT", font=font, fill="white")
img.save(out / "fit.png")
img.save(out / "fit.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("icon written to", out)
