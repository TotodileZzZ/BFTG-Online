#!/usr/bin/env python3
"""Separa as mensagens da arena gravadas pelo capture_login.py: u32 tamanho (total), u32 tipo, corpo."""
import collections, glob, json, struct, sys


def mensagens(arq):
    b = collections.defaultdict(bytes); t0 = None
    for l in open(arq):
        r = json.loads(l); k = (r["con"], r["lado"]); t0 = t0 or r["t"]; b[k] += bytes.fromhex(r["hex"])
        while len(b[k]) >= 8:
            n, tipo = struct.unpack_from("<II", b[k])
            if n < 8 or n > 1 << 20: print("QUEBROU", k, b[k][:16].hex()); b[k] = b""; break
            if len(b[k]) < n: break
            yield r["t"] - t0, r["lado"], tipo, b[k][8:n]; b[k] = b[k][n:]


if __name__ == "__main__":
    arq = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob("capturas/guardar/arena_*.jsonl"))[-1]
    M = list(mensagens(arq)); c = collections.OrderedDict()
    for t, l, k, b in M: c.setdefault((l, k), []).append((t, b))
    for (l, k), v in c.items():
        print(f"\n{l:5} {k:08x} x{len(v)}  de {v[0][0]:.2f} a {v[-1][0]:.2f}s  corpo {sorted({len(b) for _, b in v})}")
        for t, b in v[:3] + (v[-2:] if len(v) > 4 else []): print(f"   {t:7.2f} {b[:96].hex(' ', 4)}")
