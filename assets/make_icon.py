"""Regenerate assets/VideoVietDub.ico. Needs Pillow; run from the project root: python assets/make_icon.py."""

from pathlib import Path

from PIL import Image, ImageDraw

NAVY, ACCENT, WHITE = (19, 36, 67), (40, 85, 205), (255, 255, 255)
SIZE = 1024


def gradient(size):
    image = Image.new("RGB", (size, size))
    for y in range(size):
        t = y / (size - 1)
        image.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(NAVY, ACCENT, strict=True)))
    return image.resize((size, size)).crop((0, 0, 1, size)).resize((size, size))


def main():
    canvas = gradient(SIZE)
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, SIZE - 1, SIZE - 1), radius=SIZE // 5, fill=255)
    canvas.putalpha(mask)

    draw = ImageDraw.Draw(canvas)
    unit = SIZE / 32
    # Speaker cone: rectangle body plus a wider mouth, then two sound arcs.
    draw.rounded_rectangle((7 * unit, 12 * unit, 11 * unit, 20 * unit), radius=unit, fill=WHITE)
    draw.polygon(
        [(11 * unit, 12 * unit), (16 * unit, 7.5 * unit), (16 * unit, 24.5 * unit), (11 * unit, 20 * unit)], fill=WHITE
    )
    arcs = ((13 * unit, 7 * unit, 25 * unit, 25 * unit), (16 * unit, 3 * unit, 30 * unit, 29 * unit))
    for index, box in enumerate(arcs):
        draw.arc(box, start=-55, end=55, fill=WHITE, width=round(unit * (2.0 if index == 0 else 1.8)))

    target = Path(__file__).resolve().with_name("VideoVietDub.ico")
    canvas.save(target, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote", target)


if __name__ == "__main__":
    main()
