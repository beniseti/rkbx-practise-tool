"""Genera el icono de la app (logo de la web: cuatro barras cian / magenta sobre fondo oscuro).

    python packaging/make_icon.py

Escribe `packaging/app.ico` (16-256 px; lo usan PyInstaller y los instaladores de Inno Setup),
`src/rkbx_practice/ui/assets/app_icon.png` (icono de las ventanas) y el de la web:
`cloud/rkbx_cloud/web/favicon.ico` (16-48 px), `icon.png` (256 px) y `apple-touch-icon.png` (180 px). Necesita Pillow solo para
generarlos: los archivos van en el repositorio y la app no depende de Pillow.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
BG = (14, 12, 22, 255)          # panel de la web (#0E0C16)
BORDER = (42, 38, 56, 255)      # #2A2638
CYAN = (34, 229, 255)
PINK = (255, 43, 214)
BARS = ((0.40, CYAN), (1.0, PINK), (0.65, CYAN), (0.85, PINK))   # como neon.LogoMark
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def draw(size: int) -> Image.Image:
    s = 4                                   # supermuestreo para bordes suaves
    n = size * s
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    radius = round(n * 0.22)
    d.rounded_rectangle((0, 0, n - 1, n - 1), radius=radius, fill=BG,
                        outline=BORDER if size >= 32 else None, width=max(1, n // 64))
    # Barras: en los tamaños pequeños, más gruesas para que se lean
    bar = n * (0.13 if size >= 32 else 0.15)
    gap = n * (0.075 if size >= 32 else 0.06)
    total = 4 * bar + 3 * gap
    x0 = (n - total) / 2
    max_h = n * 0.62
    glow = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    bars = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bars)
    for i, (frac, color) in enumerate(BARS):
        h = max_h * frac
        x = x0 + i * (bar + gap)
        y = (n - h) / 2
        box = (x, y, x + bar, y + h)
        bd.rounded_rectangle(box, radius=bar / 2, fill=color + (255,))
        if size >= 32:
            gd.rounded_rectangle((x - bar * 0.35, y - bar * 0.35, x + bar * 1.35, y + h + bar * 0.35),
                                 radius=bar, fill=color + (110,))
    if size >= 32:
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(n * 0.035)))
    img.alpha_composite(bars)
    # Que el brillo no salga del cuadrado redondeado
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, n - 1, n - 1), radius=radius, fill=255)
    img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", (n, n), 0), mask))
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    frames = [draw(s) for s in SIZES]
    ico = ROOT / "packaging" / "app.ico"
    frames[-1].save(ico, format="ICO", sizes=[(s, s) for s in SIZES],
                    append_images=frames[:-1])
    png = ROOT / "src" / "rkbx_practice" / "ui" / "assets" / "app_icon.png"
    frames[-1].save(png)
    web = ROOT / "cloud" / "rkbx_cloud" / "web"
    small = [f for f in frames if f.width <= 48]
    small[-1].save(web / "favicon.ico", format="ICO", sizes=[(f.width, f.width) for f in small],
                   append_images=small[:-1])
    frames[-1].save(web / "icon.png")
    # iOS no usa transparencia: fondo del panel en todo el cuadrado
    touch = Image.new("RGBA", (180, 180), BG)
    touch.alpha_composite(draw(180))
    touch.convert("RGB").save(web / "apple-touch-icon.png")
    print(f"Escritos {ico}, {png} y los iconos de la web")


if __name__ == "__main__":
    main()
