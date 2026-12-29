#!/usr/bin/env python3
"""Traz para o nosso servidor a conta gravada da nWay (nivel, herois, progresso, #numero).

Uso: importar_conta.py GRAVACAO.jsonl [MAIS_NOVAS.jsonl ...] contas.db
"""
import base64, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import login_bftg as L

g = {}
for l in (l for a in sys.argv[1:-1] for l in open(a, encoding="utf-8")):
    r = json.loads(l)
    if r["status"] == 200 and r["pedido"]:
        try: n = (json.loads(r["pedido"]), json.loads(r["resposta"].encode("latin1")))
        except ValueError: continue
        c = r["caminho"].split("?")[0]; velho = g.get(c)
        # o progresso so vem quando o jogo pede; nao perder o da gravacao anterior
        if c == "/user/get_user" and velho and "client_data" not in n[1]["data"]: n[1]["data"]["client_data"] = velho[1]["data"].get("client_data", {})
        g[c] = n
b = L.Banco(sys.argv[-1]); q, r = g["/auth/login"]; pid = q["pid"]; u = g["/user/get_user"][1]["data"]
t = g["/login"][1]["accessToken"].split(".")[1]; j = json.loads(base64.urlsafe_b64decode(t + "=" * (-len(t) % 4)))
if not b.um("SELECT 1 FROM contas WHERE pid=?", pid): b.criar(pid=pid)
d = L.conta_nova()
for k in d:
    if k in u: d[k] = {**d[k], **u[k]} if isinstance(d[k], dict) else u[k]
if "/user/edit_profile" in g: d["profile"].update(g["/user/edit_profile"][1]["data"]["profile"])
fim = g.get("/match/get_match_result")          # o resultado mais novo tem nivel e trofeus atualizados
if fim and fim[0]["pid"] == pid and "data" in fim[1]:
    for k, v in fim[1]["data"]["user_info"].items():
        if k in d and k != "client_data": d[k] = v
b.salvar(pid, d)
b.grava("UPDATE contas SET chave=?, pid_nway=?, etiqueta=?, criada=? WHERE pid=?", L.sha(r["data"]["login_key"]), j["pid"],
        j["displayName"].rsplit("#", 1)[1], u["time_created"], pid)
print("conta importada: nivel", d["user_stats"]["user_level"], "|", sum(h["wins"] for h in d["heroes"].values()), "vitorias de herois | progresso", d["client_data"]["versions"])
