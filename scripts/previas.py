"""Gera c/<n>/index.html: a prévia que aparece ao compartilhar cada capítulo.
Rode depois de mudar capitulos.json: python3 scripts/previas.py
A imagem é balajourney/og/<n>.jpg (1200x630); sem ela, usa balajourney/og.jpg."""
import json, os
from html import escape as e
S = 'https://balaverso.github.io/'
for c in json.load(open('capitulos.json', encoding='utf-8')):
    n, t, d = c['n'], e(f"{c['title']} · {c['place']}"), e(c['hook'])
    img = f'balajourney/og/{n}.jpg'
    img = S + (img if os.path.exists(img) else 'balajourney/og.jpg')
    os.makedirs(f'c/{n}', exist_ok=True)
    open(f'c/{n}/index.html', 'w', encoding='utf-8').write(f'''<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{t} · Balajourney</title>
<meta name="description" content="{d}">
<link rel="canonical" href="{S}">
<meta property="og:type" content="article"><meta property="og:site_name" content="Balajourney">
<meta property="og:title" content="{t}"><meta property="og:description" content="{d}">
<meta property="og:url" content="{S}c/{n}/"><meta property="og:image" content="{img}">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<script>location.replace('../../#d{n}')</script>
<noscript><meta http-equiv="refresh" content="0;url=../../#d{n}"></noscript>
</head><body><p><a href="../../#d{n}">{t}</a></p></body></html>
''')
