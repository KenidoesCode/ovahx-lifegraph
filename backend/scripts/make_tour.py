"""Assemble the captured screens into docs/images/tour.gif (used by `make screenshots`)."""
from PIL import Image, ImageChops

from app import config

IMAGES = config.ROOT / "docs" / "images"
frames = sorted((config.ROOT / "tests" / "e2e" / ".tmp" / "frames").glob("*.png"))
images = [Image.open(f).convert("RGB").resize((1080, 675), Image.LANCZOS)
          .quantize(colors=96, dither=Image.Dither.NONE) for f in frames]
images[0].save(IMAGES / "tour.gif", save_all=True, append_images=images[1:],
               duration=2200, loop=0, optimize=True)
print(f"tour.gif: {len(images)} frames")


def trim_blank_bottom(name: str) -> None:
    """Element shots of scrolling tables can end in empty background; cut it off."""
    path = IMAGES / name
    image = Image.open(path).convert("RGB")
    box = ImageChops.difference(image, Image.new("RGB", image.size, image.getpixel((2, image.height - 2)))).getbbox()
    if box:
        image.crop((0, 0, image.width, min(image.height, box[3] + 16))).save(path, optimize=True)


trim_blank_bottom("verification-labels.png")
