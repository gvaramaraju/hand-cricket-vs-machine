"""One-off generator for the six reference hand images (0-5 fingers).

Deliberately NOT model-generated -- these are simple, deterministic vector
drawings via Pillow, so the finger count is guaranteed correct every time.
X2 only uses these for appearance/placement guidance, never to invent the
count itself. Re-run any time to regenerate; costs nothing, no network.
"""

import os

from PIL import Image, ImageDraw

OUT_DIR = os.path.join(os.path.dirname(__file__), "assets", "computer_hands")
SIZE = (400, 400)
BG = (20, 22, 18, 0)  # transparent
PALM = (214, 176, 140)
OUTLINE = (120, 90, 65)

# (dx, dy, length, angle-ish lean) per finger slot, thumb first
FINGER_SLOTS = [
    {"base": (110, 230), "tip_up": (70, 130), "tip_down": (110, 210)},   # thumb
    {"base": (160, 190), "tip_up": (155, 60), "tip_down": (160, 175)},   # index
    {"base": (200, 180), "tip_up": (200, 40), "tip_down": (200, 165)},   # middle
    {"base": (240, 185), "tip_up": (245, 55), "tip_down": (240, 170)},   # ring
    {"base": (275, 200), "tip_up": (285, 90), "tip_down": (275, 185)},   # pinky
]


def draw_hand(count: int) -> Image.Image:
    img = Image.new("RGBA", SIZE, BG)
    draw = ImageDraw.Draw(img)

    # Palm
    draw.rounded_rectangle([100, 220, 300, 340], radius=40, fill=PALM, outline=OUTLINE, width=4)

    # Fingers: first `count` slots extended, rest curled
    for i, slot in enumerate(FINGER_SLOTS):
        base = slot["base"]
        tip = slot["tip_up"] if i < count else slot["tip_down"]
        width = 26 if i > 0 else 34
        draw.line([base, tip], fill=PALM, width=width)
        draw.ellipse(
            [tip[0] - width / 2, tip[1] - width / 2, tip[0] + width / 2, tip[1] + width / 2],
            fill=PALM, outline=OUTLINE, width=3,
        )
        draw.ellipse(
            [base[0] - width / 2, base[1] - width / 2, base[0] + width / 2, base[1] + width / 2],
            fill=PALM,
        )

    draw.text((190, 350), str(count), fill=(235, 240, 230))
    return img


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    for n in range(6):
        path = os.path.join(OUT_DIR, f"{n}.png")
        draw_hand(n).save(path)
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
