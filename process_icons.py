"""One-shot script to process temp icons into resources/icons/ for the dark theme."""
from PIL import Image, ImageDraw
import numpy as np
import math
import os

icons_dir = "resources/icons"
temp_dir = "temp"
os.makedirs(icons_dir, exist_ok=True)


def tint_icon(src_path, dst_name, color=(224, 224, 224), rotate=0, flip_h=False):
    img = Image.open(src_path).convert("RGBA")
    if flip_h:
        img = img.transpose(Image.FLIP_LEFT_RIGHT)
    arr = np.array(img, dtype=np.float32)
    r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
    luminosity = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    icon_alpha = np.clip((1.0 - luminosity) * (a / 255.0), 0, 1)
    out = np.zeros_like(arr)
    out[:, :, 0] = color[0]
    out[:, :, 1] = color[1]
    out[:, :, 2] = color[2]
    out[:, :, 3] = (icon_alpha * 255).clip(0, 255).astype(np.uint8)
    result = Image.fromarray(out.astype(np.uint8), "RGBA")
    if rotate:
        result = result.rotate(rotate, expand=True)
    result = result.resize((32, 32), Image.LANCZOS)
    dst = os.path.join(icons_dir, dst_name)
    result.save(dst)
    print(f"  saved {dst}")


# Camera icon
tint_icon(f"{temp_dir}/camera.png", "camera.png")

# Zoom icons (replace old magnifying-glass with +/-)
tint_icon(f"{temp_dir}/plus.png", "zoom-in.png")
tint_icon(f"{temp_dir}/minus.png", "zoom-out.png")

# Rotation icons
tint_icon(f"{temp_dir}/rotate-right.png", "rotate-cw.png")
tint_icon(f"{temp_dir}/rotate-right.png", "rotate-ccw.png", flip_h=True)

# Directional arrow icons (right=0, up=90, left=180, down=-90 / 270)
tint_icon(f"{temp_dir}/right-arrow.png", "arrow-right.png", rotate=0)
tint_icon(f"{temp_dir}/right-arrow.png", "arrow-left.png", rotate=180)
tint_icon(f"{temp_dir}/right-arrow.png", "arrow-up.png", rotate=90)
tint_icon(f"{temp_dir}/right-arrow.png", "arrow-down.png", rotate=270)

# Background-color icon: circle outline + small filled square in centre
bg_img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
draw = ImageDraw.Draw(bg_img)
draw.ellipse([2, 2, 29, 29], outline=(224, 224, 224, 255), width=2)
draw.rectangle([12, 12, 19, 19], fill=(224, 224, 224, 200))
bg_img.save(os.path.join(icons_dir, "bg-color.png"))
print("  saved resources/icons/bg-color.png")

print("Done!")

# Info icon
tint_icon(f"{temp_dir}/info.png", "info.png")

# Views icon: a cube in outline
big = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
pen = ImageDraw.Draw(big)
top, middle = [(64, 14), (108, 38), (64, 62), (20, 38)], (64, 62)
for line in ([*top, top[0]], [(20, 38), (20, 88), (64, 114), (108, 88), (108, 38)],
             [middle, (64, 114)]):
    pen.line(line, fill=(224, 224, 224, 255), width=8, joint="curve")
big.resize((32, 32), Image.LANCZOS).save(os.path.join(icons_dir, "views.png"))
print("  saved resources/icons/views.png")

# Scan icon: a stack of planes with one of them solid
S = 8  # drawn larger, for smooth edges
scan = Image.new("RGBA", (32 * S, 32 * S), (0, 0, 0, 0))
draw = ImageDraw.Draw(scan)
for x, alpha in (3, 0), (11, 255), (19, 0):
    corners = [(x * S, 9 * S), ((x + 9) * S, 3 * S), ((x + 9) * S, 23 * S), (x * S, 29 * S)]
    if alpha:
        draw.polygon(corners, fill=(224, 224, 224, alpha))
    draw.line(corners + corners[:2], fill=(224, 224, 224, 255), width=2 * S, joint="curve")
scan.resize((32, 32), Image.LANCZOS).save(os.path.join(icons_dir, "scan.png"))
print("  saved resources/icons/scan.png")

# Record icon: a red dot in a ring
record = Image.new("RGBA", (32 * S, 32 * S), (0, 0, 0, 0))
draw = ImageDraw.Draw(record)
draw.ellipse([4 * S, 4 * S, 28 * S, 28 * S], outline=(224, 224, 224, 255), width=2 * S)
draw.ellipse([9 * S, 9 * S, 23 * S, 23 * S], fill=(232, 72, 64, 255))
record.resize((32, 32), Image.LANCZOS).save(os.path.join(icons_dir, "record.png"))
print("  saved resources/icons/record.png")

# Moves icon: a curve through three keyframes
moves = Image.new("RGBA", (32 * S, 32 * S), (0, 0, 0, 0))
draw = ImageDraw.Draw(moves)
curve = [(x * S, (16 - 8 * math.sin((x - 5) / 22 * 2 * math.pi)) * S) for x in range(5, 28)]
draw.line(curve, fill=(224, 224, 224, 255), width=2 * S, joint="curve")
for x, y in curve[0], curve[11], curve[-1]:
    r = 3.6 * S
    draw.polygon([(x, y - r), (x + r, y), (x, y + r), (x - r, y)], fill=(224, 112, 80, 255))
moves.resize((32, 32), Image.LANCZOS).save(os.path.join(icons_dir, "moves.png"))
print("  saved resources/icons/moves.png")

# Looks icon: three colours that overlap
looks = Image.new("RGBA", (32 * S, 32 * S), (0, 0, 0, 0))
for (x, y), fill in (((16, 11), (224, 224, 224, 255)), ((10.5, 20.5), (224, 112, 80, 255)),
                     ((21.5, 20.5), (120, 160, 200, 255))):
    disc = Image.new("RGBA", looks.size, (0, 0, 0, 0))
    r = 7.6
    ImageDraw.Draw(disc).ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S],
                                 fill=(*fill[:3], 190))
    looks = Image.alpha_composite(looks, disc)
looks.resize((32, 32), Image.LANCZOS).save(os.path.join(icons_dir, "looks.png"))
print("  saved resources/icons/looks.png")
