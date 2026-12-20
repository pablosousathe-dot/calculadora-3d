"""Troca o ícone instalado (manifest.json) conforme a época — horário de Brasília.
Natal: 1/12 a 25/12 • Ano Novo: 26/12 a 1/1 • resto do ano: ícone normal."""
import json, datetime, re, hashlib
v = lambda f: f + '?v=' + hashlib.md5(open(f, 'rb').read()).hexdigest()[:8]  # muda o endereço quando o desenho muda: o Chrome percebe e troca o ícone instalado
now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - datetime.timedelta(hours=3)
m, d = now.month, now.day
s = 'natal' if (m == 12 and d <= 25) else 'ano' if ((m == 12 and d >= 26) or (m == 1 and d == 1)) else ''
p = f'icon-{s}-' if s else 'icon-'
icons = [
    {"src": v(f"{p}192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
    {"src": v(f"{p}512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
    {"src": v(f"{p}maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
]
if not s:
    icons.append({"src": v("icon.svg"), "sizes": "any", "type": "image/svg+xml", "purpose": "any"})
man = json.load(open('manifest.json', encoding='utf-8'))
if man.get('icons') != icons:
    man['icons'] = icons
    open('manifest.json', 'w', encoding='utf-8').write(json.dumps(man, ensure_ascii=False, indent=2) + '\n')
    sw = open('sw.js', encoding='utf-8').read()
    sw = re.sub(r"lucra3d-v(\d+)", lambda x: f"lucra3d-v{int(x.group(1)) + 1}", sw, count=1)
    open('sw.js', 'w', encoding='utf-8').write(sw)
    print('changed', s or 'normal')
else:
    print('no change')
