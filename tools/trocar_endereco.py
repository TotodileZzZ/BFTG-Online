#!/usr/bin/env python3
"""Gera uma copia do global-metadata.dat com o endereco de login trocado.

Uso: trocar_endereco.py ORIGINAL SAIDA [novo_endereco]
So muda um texto, mantendo o tamanho (completa com espacos dentro do JSON).
Nao grava em cima do original.
"""
import json, os, sys

VELHO = b'"https://prod.prcon.nwaygames.com:25000/auth/version?market={market}&version={version}"'
ent, sai = sys.argv[1:3]
base = sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:25000"
assert os.path.abspath(ent) != os.path.abspath(sai), "a saida nao pode ser o original"
d = open(ent, "rb").read()
assert d.count(VELHO) == 1, f"esperava 1 endereco, achei {d.count(VELHO)}"
novo = f'"{base}/auth/version?market={{market}}&version={{version}}"'.encode()
assert len(novo) <= len(VELHO), "endereco novo comprido demais"
novo = novo.ljust(len(VELHO))
i = d.index(VELHO); r = d[:i] + novo + d[i + len(VELHO):]
a = r.rindex(b"{", 0, i); json.loads(r[a:r.index(b"}", i + len(novo) - 1) + 1])
assert len(r) == len(d)
open(sai, "wb").write(r)
print(f"ok: {sum(x != y for x, y in zip(d, r))} bytes mudaram em {hex(i)}, tamanho igual ({len(r)})")
