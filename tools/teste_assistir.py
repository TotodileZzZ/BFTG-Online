#!/usr/bin/env python3
"""Luta de sala simulada com um terceiro assistindo do jeito que o jogo faz. Uso: teste_assistir.py"""
import json, os, random, socket, struct, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path.insert(0, R); erros = 0
import arena_bftg as A


def confere(nome, bom, extra=""):
    global erros; erros += not bom; print("OK  " if bom else "FALHOU", nome, "" if bom else extra)


def pede(porta, cam, d=None, cru=False):
    q = urllib.request.Request(f"http://127.0.0.1:{porta}{cam}", None if d is None else json.dumps(d).encode(), {"Content-Type": "application/json"})
    try: b = urllib.request.urlopen(q, timeout=5).read(); return b if cru else json.loads(b)
    except urllib.error.HTTPError as e: return e.code


def nova(i):
    n = pede(25001, "/auth/get_pid", {"channel": "psn", "channel_id": str(i)})["data"]
    l = pede(25001, "/auth/login", {"pid": n["pid"], "login_key": n["login_key"], "device_id": f"dev{i}", "market": "psn"})["data"]
    return {"pid": n["pid"], "access_token": l["access_token"], "market": "psn"}


class Jogador:
    def __init__(s, m, pid):
        s.s = socket.create_connection(("127.0.0.1", 26001)); s.s.settimeout(15); s.b = b""; s.seq = 0; s.verdade = []
        x = lambda t: struct.pack("<H", len(t)) + t.encode(); s.envia("CA_Time", struct.pack("<Q", 7)); s.ate("AC_Time"); s.envia("CA_Join", x(m) + x(pid) + bytes(40))
        s.lado = struct.unpack("<I", s.ate("AC_JoinOk")[:4])[0]
    def envia(s, n, c=b""): s.s.sendall(A.quadro(n, c))
    def ate(s, n):
        while True:
            while len(s.b) < 8 or len(s.b) < struct.unpack("<I", s.b[:4])[0]:
                d = s.s.recv(4096)
                if not d: raise ConnectionError("fechou")
                s.b += d
            t, k = struct.unpack("<II", s.b[:8]); c, s.b = s.b[8:t], s.b[t:]
            if A.NOME[k] == n: return c
    def botao(s, q, v):
        s.seq += 1; s.envia("CCA_Action", struct.pack("<HHHQHHI", s.seq, 0, s.lado, 0, q & 0xFFFF, 1, v)); s.verdade.append((q + 4, v))


class Espectador(threading.Thread):
    """Mesmos passos de SpectatorMatchConnection/SpectatorData/SpectatorRoundData."""
    def __init__(s, m): super().__init__(daemon=True); s.m, s.rec, s.sim, s.ent, s.st, s.ultimo, s.avisos = f"/spectator/match/{m}", -1, 0, ([], []), None, False, []
    def run(s):
        while True:
            s.st = pede(25001, s.m + "/info", {"device_id": "x"})["data"]
            if not s.st["rounds_info"]: s.avisos.append("lista de rodadas vazia: o jogo trava no carregamento"); return
            r = s.st["rounds_info"][-1]; fim = r["end_offset"]
            if fim > 0 and s.rec + 1 <= fim: s.le(pede(25001, f"{s.m}/data/{s.rec + 1}/{fim}", cru=True), fim, r)
            if s.st["is_finished"]: return
            time.sleep(.5)
    def le(s, b, fim, r):
        i = 0
        def u(f): nonlocal i; v = struct.unpack_from("<" + f, b, i); i += struct.calcsize("<" + f); return v[0]
        n = u("H"); s.avisos += [] if n == fim - s.rec else ["quantidade de blocos"]
        for _ in range(n):
            for _ in range(u("H")):
                antes = s.sim
                for j in range(u("H")):
                    for _ in range(u("H")):
                        g = (u("i"), u("I")); s.avisos += ["golpe atrasado"] if g[0] <= antes else []; s.ent[j].append(g)
                    u("i")
                s.avisos += [] if u("Q") == r["random_seed"] else ["semente"]; u("i"); s.sim = u("i")
        s.avisos += [] if i == len(b) else ["sobrou byte"]; s.rec = fim; s.ultimo |= r["result"] >= 0
    def botao(s, lado, q):
        v = 0
        for f, x in s.ent[lado]:
            if f > q: break
            v = x
        return v


def fim(v0, v1):
    lado = lambda v: struct.pack("<H3I", 3, v, v, v) + struct.pack("<H3I", 3, 1000, 1000, 1000) + struct.pack("<H", 0)
    return struct.pack("<H", 2) + lado(v0) + lado(v1)


def luta(cod, c, abandona):
    for x in c: pede(25001, "/match/find", {**x, "team": TIME, "match_type": "LOBBY", "rematch": False, "join_code": cod, "match_settings": {"format": 0, "time": 12000}})
    d = pede(25001, "/match/poll", c[0])["data"]; m = d["match_id"]; J = [Jogador(m, p) for p in d["match"]["pid_slots"]]
    meta = pede(25001, f"/spectator/match/{m}/metadata", {"device_id": "x"}); confere("dados da luta iguais aos de quem joga", meta["result"] == 0 and meta["data"] == d)
    e = Espectador(m); e.start()
    for j in J: j.ate("AC_StartLoading"); j.envia("CA_UpdateLoadingProgress", struct.pack("<I", 100))
    sem = {struct.unpack_from("<II", j.ate("AC_StartRound"))[1] for j in J}; [j.ate("AC_Frame") for j in J]; t0 = time.monotonic()
    while time.monotonic() - t0 < 5:
        for j in J:
            if random.random() < .5: j.botao(int((time.monotonic() - t0) * 60), random.choice((0, 1, 2, 4, 8, 0x10, 0x18, 0x110, 0x40000)))
        time.sleep(.04)
    if abandona: J[1].s.close(); J[0].ate("AC_OpponentAborted")
    else:
        for j in J: j.envia("CA_RoundEnd", fim(400, 0))
        J[0].ate("AC_RoundEnd")
    e.join(12); confere("espectador fica sabendo que acabou e sai", not e.is_alive()); r = e.st["rounds_info"][0]
    confere("mesma semente dos jogadores", sem == {r["random_seed"]}); confere("sem falha nos blocos", not e.avisos, str(set(e.avisos)))
    confere(f"botoes iguais nos {e.sim} quadros, dos dois lados", e.sim > 250 and all(e.botao(i, q) == next((v for f, v in reversed(J[i].verdade) if f <= q), 0) for i in (0, 1) for q in range(e.sim + 1)))
    confere("resultado certo", r["result"] == 0 and e.ultimo); confere("desistencia marcada" if abandona else "ninguem marcado como desistente", e.st["user_status"] == ([0, 7] if abandona else [0, 0]))
    confere("luta acabada nao abre para assistir", pede(25001, f"/spectator/match/{m}/metadata", {}) == 404)


TIME = {"zord_id": 2, "heroes": [{"hero_id": h, "skin_id": "Default", "color_id": 1} for h in (1, 14, 22)]}
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    p = subprocess.Popen([sys.executable, "-X", "utf8", "-u", os.path.join(R, "login_bftg.py"), "--bind", "127.0.0.1", "--porta-conta", "25001", "--porta-nway", "7081", "--porta-arena", "26001", "--banco", os.path.join(t, "c.db")], stdout=open(os.path.join(t, "log"), "w"))
    try:
        time.sleep(2); c = nova(1), nova(2); confere("luta que nao existe: recusada", pede(25001, "/spectator/match/nada/metadata", {}) == 404)
        for cod, ab in (("BFTG@0:a", False), ("BFTG@0:b", True)): print("--", "desistencia" if ab else "luta ate o fim"); luta(cod, c, ab)
    finally: p.kill(); p.wait(); L = open(os.path.join(t, "log"), encoding="utf8", errors="replace").read(); print("\n".join(x for x in L.splitlines() if "ERRO" in x or "chegou depois" in x or "derrubou" in x))
q = A.Partida({"pid": "a", "perfil": 0, "time": 0}, {"pid": "b", "perfil": 0, "time": 0}, "LOBBY", {}); q.t0 = time.monotonic() - 65600 / 60; q.golpe(0, struct.pack("<HHHQHHI", 1, 0, 0, 0, 70, 1, 8)); q.golpe(0, struct.pack("<HHHQHHI", 1, 0, 0, 0, 65530, 1, 8))
confere("luta de mais de 18 minutos: o quadro continua contando", [x[0] for x in q.novos[0]] == [65536 + 74, 65534])
print("\nTUDO OK" if not erros else f"\n{erros} FALHA(S)"); sys.exit(bool(erros))
