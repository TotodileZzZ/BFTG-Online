#!/usr/bin/env python3
"""Resume uma gravacao do capture_login.py ESCONDENDO token, chaves, nomes e ids."""
import glob, json, re, sys
from urllib.parse import parse_qsl
SEC = re.compile(r"token|key|ticket|pid|channel_id|_id$|^id$|name|email|(^|_)ip$|code$|signature|sig$", re.I)

def m(k, v):
    if isinstance(v, dict): return {a: m(a, b) for a, b in v.items()}
    if isinstance(v, list): return [m(k, x) for x in v[:2]] + ([f"...{len(v)} itens"] if len(v) > 2 else [])
    if isinstance(v, str):
        if v[:1] in "{[":
            try: return {"JSON-EM-TEXTO": m(k, json.loads(v))}
            except ValueError: pass
        if SEC.search(k) and len(v) > 5: return f"<{len(v)} car>"
        return v[:160]
    return v

f = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob("capturas/login_*.jsonl"))[-1]
print(f); vistos = {}
for l in open(f, encoding="utf8"):
    r = json.loads(l)
    if any(k.lower() == "user-agent" and v.startswith("curl") for k, v in r["cab_pedido"]): continue
    p = r["servidor"] + r["caminho"].split("?")[0]; vistos[p] = vistos.get(p, 0) + 1
    if vistos[p] > 1: continue
    q = r["pedido"]
    try: q = m("", json.loads(q))
    except ValueError: q = {k: m(k, v) for k, v in parse_qsl(q, keep_blank_values=True)} or q[:80]
    try: s = m("", json.loads(r["resposta"].encode("latin1")))
    except ValueError: s = r["resposta"][:120]
    print(f"\n## {r['n']} {r['metodo']} {p} {r['status']}", {k: m(k, v) for k, v in r["cab_pedido"] if k.lower() not in ("host", "accept", "connection", "content-length", "accept-encoding")})
    print("  >", json.dumps(q, ensure_ascii=False)[:900]); print("  <", json.dumps(s, ensure_ascii=False)[:1100])
print("\nTOTAL", json.dumps(vistos, indent=1))
