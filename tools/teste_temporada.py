#!/usr/bin/env python3
"""Vira a temporada numa COPIA do banco e confere conta por conta; depois joga a classificacao de 3 lutas.
  python -X utf8 tools/teste_temporada.py copia_do_contas.db"""
import json, os, sqlite3, sys, tempfile, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")); import login_bftg as L
falhas = []
def confere(nome, ok, extra=""):
    print("OK  " if ok else "FALHA", nome, "" if ok else extra); falhas.extend([] if ok else [nome])

# calendario: antes da hora nada muda, depois conta 1, 2, 3...
real, passo = L.INICIO, L.TEMPORADA["season_interval"]
confere("antes da virada continua a oficial", L.temporada(real - 1) == L.TEMPORADA)
a, b2 = L.temporada(real), L.temporada(real + passo)
confere("vira para a 1 e depois para a 2", (a["season_number"], b2["season_number"], b2["season_now"] - a["season_now"], b2["season_prev"]) == (1, 2, passo, a["season_now"]), str((a, b2)))
confere("a 1 aponta para a ultima oficial", a["season_prev"] == L.TEMPORADA["season_now"] and a["season_now"] == real)

arq = os.path.join(tempfile.mkdtemp(), "t.db"); o = sqlite3.connect(sys.argv[1]); n = sqlite3.connect(arq); o.backup(n); o.close(); n.close()
b = L.Banco(arq); pids = [x[0] for x in b.todos("SELECT pid FROM contas")]; antes = {p: b.dados(p) for p in pids}
L.INICIO = real + passo * 100; b.girada = None; L.girar(b); confere("sem virada nenhuma conta muda", all(b.dados(p) == antes[p] for p in pids))
L.INICIO = int(time.time()) - 60; L.girar(b); dep = {p: b.dados(p) for p in pids}; agora = L.temporada()["season_now"]
for p in pids:
    x, y = antes[p], dep[p]; u, v = y["user_stats"], y["pvp_info"]
    confere(f"{p[:3]}: liga, trofeus e posicao zerados", (u["league_id"], u["trophies"], u["rank"], u["bonus_points"]) == (0, 0, -1, 0), str(u))
    confere(f"{p[:3]}: 3 lutas, nenhuma contra bot, historico vazio", (v["selection_length"], v["placement_length"], v["selection_record"], v["placement_record"]) == (0, 3, "", "") and L.classificando(y), str(v))
    confere(f"{p[:3]}: nivel, herois, vitorias e progresso intactos", all(x[k] == y[k] for k in ("heroes", "play_stats", "profile", "client_data", "recent_played")) and x["user_stats"]["user_level"] == u["user_level"])
    velho = v["season_history"].get(str(L.TEMPORADA["season_now"]))
    if x["user_stats"]["league_id"]: confere(f"{p[:3]}: temporada antiga guardada", velho and (velho["trophies"], velho["league"], velho["season_number"]) == (x["user_stats"]["trophies"], x["user_stats"]["league_id"], 57), str(velho))
b.girada = None; L.girar(b); confere("virar de novo nao mexe em nada", all(b.dados(p) == dep[p] for p in pids))
confere("placar comeca vazio", L.colocados(b) == [])

for p in pids:
    q = types.SimpleNamespace(b=b, pid=p, ok=lambda d=None, **k: {"data": d, **k}); tinha = antes[p]["user_stats"]["league_id"]; k = str(agora)
    ini = L.publico(p, b.dados(p)); confere(f"{p[:3]}: jogo vai pedir a tela de inicio", k not in ini["pvp_info"]["season_history"])
    confere(f"{p[:3]}: tela de fim so para quem tinha liga", bool(ini["pvp_info"]["unclaimed_season_id"]) == bool(tinha))
    f = L.p_temporada_fim(q)["data"]
    confere(f"{p[:3]}: fim com o resultado antigo", (f["waiting_seconds"], f["league_id"], f["trophies"], f["rewards"]) == (0, tinha, antes[p]["user_stats"]["trophies"], {"banners": []}) if tinha else f["waiting_seconds"] > 0, str(f))
    confere(f"{p[:3]}: fim nao repete", L.p_temporada_fim(q)["data"]["waiting_seconds"] > 0 and not L.publico(p, b.dados(p))["pvp_info"]["unclaimed_season_id"])
    i = L.p_temporada_ini(q)["data"]; h = L.publico(p, b.dados(p))["pvp_info"]["season_history"]
    confere(f"{p[:3]}: inicio nao repete", k in h and h[k]["season_number"] == 1 and i["is_league_reset"] is False and i["league_id"] == 0, str(i))

for seq, liga in (("LLL", 1), ("LWL", 4), ("WLW", 8), ("WWW", 12)):
    d = json.loads(json.dumps(b.dados(pids[0]))); v = d["pvp_info"]
    for c in seq:
        assert L.classificando(d); L.classificar(d, c == "W")
        confere(f"{seq}: historico nunca passa do limite", len(v["selection_record"]) <= v["selection_length"] and len(v["placement_record"]) <= v["placement_length"])
    t = d["user_stats"]["trophies"]; confere(f"{seq}: liga {liga}, e os trofeus batem com ela", not L.classificando(d) and d["user_stats"]["league_id"] == liga == L.liga(t), str(d["user_stats"]))
b.db.close(); print("\nTUDO OK" if not falhas else f"\nFALHAS: {falhas}"); sys.exit(bool(falhas))
