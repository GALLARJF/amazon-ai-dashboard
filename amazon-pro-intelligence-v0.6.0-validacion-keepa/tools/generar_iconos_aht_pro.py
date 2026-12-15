"""Genera los iconos AHT PRO (herramienta de desarrollo; el servicio solo sirve los PNG/ICO ya generados).
Diseño: fondo azul petróleo oscuro, «AHT» blanco, gráfico ascendente cian y «PRO» cian. ORIGINAL del director (PNG 1254x1254 recibido de José el 14/12/2026): se pasa como argumento y se reescala; sin argumento se usa el dibujo de respaldo.
Uso: python tools/generar_iconos_aht_pro.py [original.png]   (requiere Pillow)"""
import sys
import os
from PIL import Image, ImageDraw, ImageFont
FONDO, BLANCO, CIAN = (8, 38, 48), (255, 255, 255), (34, 211, 238)
FUENTE = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "icons")

def dibujar(px, seguro=1.0):
    """seguro<1 reduce el contenido hacia el centro (maskable: todo dentro de la zona segura, círculo del 80 %)."""
    S = 4; n = px * S; im = Image.new("RGB", (n, n), FONDO); d = ImageDraw.Draw(im)
    c = n / 2; u = n * seguro   # lado útil
    x0 = c - u / 2; y0 = c - u / 2
    def P(fx, fy): return (x0 + fx * u, y0 + fy * u)
    f1 = ImageFont.truetype(FUENTE, int(u * 0.30)); f2 = ImageFont.truetype(FUENTE, int(u * 0.20))
    d.text(P(0.5, 0.20), "AHT", font=f1, fill=BLANCO, anchor="mm")
    # gráfico ascendente: tres barras crecientes + línea con punta de flecha
    for i, h in enumerate((0.10, 0.17, 0.25)):
        bx = 0.24 + i * 0.17; d.rounded_rectangle([P(bx, 0.62 - h), P(bx + 0.11, 0.62)], radius=int(u * 0.012), fill=CIAN)
    pts = [P(0.20, 0.50), P(0.40, 0.42), P(0.55, 0.46), P(0.80, 0.30)]
    d.line(pts, fill=CIAN, width=max(2, int(u * 0.028)), joint="curve")
    ex, ey = pts[-1]; a = u * 0.07
    d.polygon([(ex + a * 0.55, ey - a * 0.55), (ex - a * 0.9, ey - a * 0.35), (ex + a * 0.35, ey + a * 0.9)], fill=CIAN)
    d.text(P(0.5, 0.80), "PRO", font=f2, fill=CIAN, anchor="mm")
    return im.resize((px, px), Image.LANCZOS)

def desde_original(ruta):
    """Iconos a partir del PNG exacto: «any» con esquinas redondeadas transparentes; apple-touch y maskable opacos a sangre con el color de fondo del original."""
    src = Image.open(ruta).convert("RGB"); W = src.size[0]; fondo = src.getpixel((int(W * 0.07), int(W * 0.5)))
    def redondeada(px):
        S = 4; m = Image.new("L", (px * S, px * S), 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, px * S - 1, px * S - 1], radius=int(px * S * 0.235), fill=255)
        im = src.resize((px, px), Image.LANCZOS).convert("RGBA"); im.putalpha(m.resize((px, px), Image.LANCZOS)); return im
    def opaco(px, escala):
        lienzo = Image.new("RGB", (px, px), fondo); n = int(px * escala); ic = redondeada(n); lienzo.paste(ic, ((px - n) // 2, (px - n) // 2), ic); return lienzo
    for px, nombre in ((192, "icon-192.png"), (512, "icon-512.png"), (32, "favicon-32.png")): redondeada(px).save(os.path.join(OUT, nombre))
    opaco(180, 1.0).save(os.path.join(OUT, "apple-touch-icon.png"))
    opaco(512, 0.64).save(os.path.join(OUT, "icon-maskable-512.png"))   # el icono completo cabe en el círculo seguro (radio 40 %): diagonal del cuadrado 0,64 → 0,45 de radio, con esquinas redondeadas dentro de 0,40
    redondeada(256).save(os.path.join(OUT, "favicon.ico"), sizes=[(16, 16), (32, 32), (48, 48)])

def main():
    os.makedirs(OUT, exist_ok=True)
    if len(sys.argv) > 1: return desde_original(sys.argv[1])
    dibujar(192).save(os.path.join(OUT, "icon-192.png")); dibujar(512).save(os.path.join(OUT, "icon-512.png"))
    dibujar(180).save(os.path.join(OUT, "apple-touch-icon.png"))
    dibujar(512, seguro=0.62).save(os.path.join(OUT, "icon-maskable-512.png"))   # contenido dentro del círculo seguro (≥ 80 % del lado = radio 40 %)
    dibujar(256).save(os.path.join(OUT, "favicon.ico"), sizes=[(16, 16), (32, 32), (48, 48)])
    dibujar(32).save(os.path.join(OUT, "favicon-32.png"))
if __name__ == "__main__": main()
