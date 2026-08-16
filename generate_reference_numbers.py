"""One-off generator for keycap-style number reference images (0-5),
replacing the hand illustrations. Sidesteps the finger-count accuracy
problem entirely -- a numeral is either right or obviously wrong, with
none of the "4 vs 5 fingers" ambiguity a hand illustration has.

Same proven format as generate_reference_hands.py: flat PNG, transparent
background -- the one configuration that's actually rendered something
in live X2 testing (see reactor_client.py comments / README).
"""

import os

from PIL import Image, ImageDraw, ImageFont

OUT_DIR = os.path.join(os.path.dirname(__file__), "assets", "computer_numbers")
SIZE = (400, 400)
BG = (0, 0, 0, 0)  # transparent
CIRCLE = (61, 130, 111)  # moss-teal, matches the project's palette
OUTLINE = (235, 240, 230)
TEXT = (245, 248, 244)


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNSDisplay-Bold.otf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def draw_number(n: int) -> Image.Image:
    img = Image.new("RGBA", SIZE, BG)
    draw = ImageDraw.Draw(img)

    cx, cy, r = 200, 200, 170
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=CIRCLE, outline=OUTLINE, width=8)

    font = _load_font(220)
    text = str(n)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text((cx - tw / 2 - bbox[0], cy - th / 2 - bbox[1]), text, fill=TEXT, font=font)

    return img


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    for n in range(6):
        path = os.path.join(OUT_DIR, f"{n}.png")
        draw_number(n).save(path)
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
