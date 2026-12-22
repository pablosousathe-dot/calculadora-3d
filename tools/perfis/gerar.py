#!/usr/bin/env python3
"""Gera os perfis de impressora do Conversor 3MF a partir dos perfis do OrcaSlicer.
Uso: python3 gerar.py <pasta resources/profiles do OrcaSlicer> <pasta de saida (perfis)>
Para cada impressora (preset instanciavel) grava perfis/m/<id>.json com:
  machine  -> configuracao completa (heranca resolvida)
  processes-> ate 1 perfil por altura de camada (heranca resolvida)
  filaments-> 1 perfil generico por tipo (PLA, PETG, ABS...)
e perfis/index.json com a lista para a busca.
"""
import json, os, re, sys, hashlib

PULA = {'OrcaFilamentLibrary', 'OrcaArena'}
def vendors(root):
    return sorted(f[:-5] for f in os.listdir(root) if f.endswith('.json') and f[:-5] not in PULA and os.path.isdir(os.path.join(root, f[:-5])))
FOCO = {'Snapmaker U1','Flashforge Creator 5','Flashforge Creator 5 Pro'}
TYPES = ['PLA','PETG','ABS','ASA','TPU','PLA-CF','PETG-CF','PA','PC','PVA']
META = {'type','name','inherits','from','setting_id','instantiation','include','renamed_from','description','compatible_printers','compatible_printers_condition','compatible_prints','compatible_prints_condition','version','is_custom_defined','filament_id'}

def load_vendor(root, v):
    d = json.load(open(os.path.join(root, v + '.json'), encoding='utf-8-sig'))
    out = {'machine': {}, 'process': {}, 'filament': {}, 'model': {}}
    for kind, key in (('machine', 'machine_list'), ('process', 'process_list'), ('filament', 'filament_list'), ('model', 'machine_model_list')):
        for it in d.get(key, []):
            p = os.path.join(root, v, it['sub_path'])
            try:
                out[kind][it['name']] = json.load(open(p, encoding='utf-8-sig'))
            except Exception as e:
                print('aviso: nao li', p, e, file=sys.stderr)
    return out

def resolver(pools):
    cache = {}
    def find(kind, name):
        for pool in pools:
            if name in pool[kind]:
                return pool[kind][name]
        return None
    def res(kind, name, depth=0):
        k = (kind, name)
        if k in cache: return cache[k]
        j = find(kind, name)
        if j is None or depth > 20: return None
        cfg = {}
        if j.get('inherits'):
            base = res(kind, j['inherits'], depth + 1)
            if base: cfg.update(base)
        for inc in j.get('include', []) or []:
            b = res(kind, inc, depth + 1)
            if b: cfg.update({kk: vv for kk, vv in b.items() if kk not in META})
        cfg.update({kk: vv for kk, vv in j.items() if kk not in ('include',)})
        cache[k] = cfg
        return cfg
    return res, find

def lh_of(c):
    try: return float(c.get('layer_height', '0.2'))
    except Exception: return 0.2

def main(root, outdir):
    lib = load_vendor(root, 'OrcaFilamentLibrary') if os.path.exists(os.path.join(root, 'OrcaFilamentLibrary.json')) else {'machine': {}, 'process': {}, 'filament': {}, 'model': {}}
    os.makedirs(os.path.join(outdir, 'm'), exist_ok=True)
    index = []
    for v in vendors(root):
        try:
            pool = load_vendor(root, v)
        except Exception as e:
            print('aviso: marca', v, e, file=sys.stderr); continue
        res, find = resolver([pool, lib])
        for name, raw in pool['machine'].items():
            if raw.get('instantiation') != 'true': continue
            m = res('machine', name)
            if not m: continue
            model = m.get('printer_model', '')
            nd = m.get('nozzle_diameter', ['0.4'])
            # processos compativeis
            procs = []
            for pn, pr in pool['process'].items():
                if pr.get('instantiation') != 'true': continue
                cp = pr.get('compatible_printers') or []
                if name in cp:
                    c = res('process', pn)
                    if c: procs.append((pn, c))
            if not procs:
                # marcas que não listam as impressoras: usa os processos 'soltos' que servem para o bico
                nz = str(nd[0] if isinstance(nd, list) else nd)
                for pn, pr in pool['process'].items():
                    if pr.get('instantiation') != 'true' or pr.get('compatible_printers'): continue
                    cond = pr.get('compatible_printers_condition') or ''
                    mm = re.search(r'nozzle_diameter\[0\]\s*==\s*([\d.]+)', cond)
                    if mm and abs(float(mm.group(1)) - float(nz)) > 1e-6: continue
                    mp = re.search(r'printer_model\s*==\s*\\?"([^"\\]+)', cond)
                    if mp and mp.group(1) != model: continue
                    if not mm and re.search(r'@\S*\d\.\d', pn) and nz not in pn: continue
                    c = res('process', pn)
                    if c: procs.append((pn, c))
            byl = {}
            dflt = m.get('default_print_profile', '')
            for pn, c in procs:
                l = round(lh_of(c), 3)
                score = (0 if pn == dflt else 1, 0 if re.search(r'Standard|Optimal|Normal', pn) else 1, len(pn))
                if l not in byl or score < byl[l][0]: byl[l] = (score, pn, c)
            processes = [{'name': pn, 'lh': l, 'cfg': c} for l, (s, pn, c) in sorted(byl.items())]
            # filamentos genericos por tipo
            fils = {}
            for fn, fr in list(pool['filament'].items()):
                if fr.get('instantiation') != 'true': continue
                cp = fr.get('compatible_printers') or []
                if name not in cp: continue
                c = res('filament', fn)
                if not c: continue
                t = (c.get('filament_type') or [''])[0]
                if t not in TYPES: continue
                generic = 1 if fn.lower().startswith('generic') else 0
                score = (-generic, len(fn))
                if t not in fils or score < fils[t][0]: fils[t] = (score, fn, c)
            for t in TYPES:
                if t in fils: continue
                # genérico da biblioteca do OrcaSlicer
                fn = 'Generic %s @System' % t
                c = res('filament', fn)
                if c: fils[t] = ((9, 0), fn, c)
            filaments = {t: {'name': fn, 'cfg': c} for t, (s, fn, c) in fils.items()}
            if not processes or 'PLA' not in filaments:
                continue
            area = m.get('printable_area', ['0x0', '256x0', '256x256', '0x256'])
            pts = []
            for p in area:
                try: a, b = p.split('x'); pts.append((float(a), float(b)))
                except Exception: pass
            if not pts: pts = [(0, 0), (256, 256)]
            xs = [a for a, b in pts]; ys = [b for a, b in pts]
            mid = hashlib.md5(name.encode('utf-8')).hexdigest()[:10]
            data = {'id': mid, 'vendor': v, 'name': name, 'model': model, 'machine': m, 'processes': processes, 'filaments': filaments}
            json.dump(data, open(os.path.join(outdir, 'm', mid + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
            index.append({'id': mid, 'v': v, 'n': name, 'mo': model, 'nz': nd[0] if isinstance(nd, list) else nd, 'ex': len(nd) if isinstance(nd, list) else 1,
                          'bed': [min(xs), min(ys), max(xs), max(ys), float(m.get('printable_height', '250'))], 'f': 1 if model in FOCO else 0})
    index.sort(key=lambda x: (-x['f'], x['v'], x['n']))
    json.dump({'gerado': os.environ.get('ORCA_REV', ''), 'impressoras': index}, open(os.path.join(outdir, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('impressoras:', len(index))
    # autoteste: as impressoras do foco precisam existir
    falta = [f for f in FOCO if not any(i['mo'] == f for i in index)]
    if falta:
        print('ERRO: faltam perfis do foco:', falta); sys.exit(1)

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
