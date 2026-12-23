"""Prepara o recorte de uma peça para a régua (img/escala/<id>.webp).
Uso: swiftc ferramentas/recorte.swift -o /tmp/recorte && /tmp/recorte "foto.jpg=>recorte.png"
     python3 ferramentas/escala.py recorte.png <id> <altura_cm>        (precisa de Pillow)
Apara tudo que é transparente: a altura da imagem passa a ser a altura real da peça."""
import sys
from pathlib import Path
from PIL import Image
ori, pid, cm = sys.argv[1], sys.argv[2], float(sys.argv[3])
im = Image.open(ori).convert("RGBA")
im = im.crop(im.getchannel("A").point(lambda v: 255 if v > 60 else 0).getbbox())
h = min(im.height, round(cm * 27))
im = im.resize((round(im.width * h / im.height), h), Image.LANCZOS)
d = Path(__file__).resolve().parent.parent / "img/escala" / f"{pid}.webp"
im.save(d, quality=88, method=6)
print(d, im.size)
