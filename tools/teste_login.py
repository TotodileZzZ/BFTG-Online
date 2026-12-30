#!/usr/bin/env python3
"""Sobe o servidor de login numa porta de teste, repete os pedidos gravados e compara o FORMATO com a resposta oficial."""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); cap = sys.argv[1]
tmp = tempfile.mkdtemp(); db = os.path.join(tmp, "t.db"); falhas = []
subprocess.run([sys.executable, "-X", "utf8", os.path.join(R, "tools", "importar_conta.py"), cap, db], check=True)
srv = subprocess.Popen([sys.executable, "-X", "utf8", "-u", os.path.join(R, "login_bftg.py"), "--bind", "127.0.0.1", "--porta-conta", "25001", "--porta-nway", "7081", "--porta-arena", "26001", "--banco", db])
stun = subprocess.Popen([sys.executable, os.path.join(R, "stun_bftg.py"), "--bind", "127.0.0.1"])
time.sleep(1.5)

def pede(porta, cam, corpo=None):
    c = http.client.HTTPConnection("127.0.0.1", porta, timeout=10)
    c.request("GET" if corpo is None else "POST", cam, None if corpo is None else json.dumps(corpo), {"Content-Type": "application/json"})
    r = c.getresponse(); return r.status, json.loads(r.read())

def dif(of, no, onde=""):
    if onde.endswith(".tracked"): return []      # estatisticas mudam de jogador para jogador
    if isinstance(of, dict) and isinstance(no, dict):
        x = [f"{onde}.{k} falta" for k in of if k not in no] if not (of and all(k.isdigit() for k in of)) else []
        for k in of:
            if k in no: x += dif(of[k], no[k], f"{onde}.{k}")
        return x
    if isinstance(of, list) and isinstance(no, list): return dif(of[0], no[0], onde + "[0]") if of and no else []
    if of is None or no is None or type(of) is type(no): return []
    return [f"{onde}: {type(of).__name__} virou {type(no).__name__}"]

def confere(nome, ok, extra=""):
    print("OK  " if ok else "FALHA", nome, extra)
    if not ok: falhas.append(nome)

try:
    token = pid = None; feitos = set(); req = {}
    for l in open(cap, encoding="utf-8"):
        r = json.loads(l); cam = r["caminho"].split("?")[0]
        if r["n"] < 14 or cam in feitos: continue
        feitos.add(cam); of = json.loads(r["resposta"].encode("latin1")); q = json.loads(r["pedido"]) if r["pedido"] else None
        if q and "access_token" in q and token: q["access_token"] = token
        if cam == "/user/inspect": q["target_pid"] = pid
        st, no = pede(7081 if "7080" in r["servidor"] else 25001, r["caminho"], q); req[cam] = q
        if cam == "/auth/login" and st == 200: token, pid = no["data"]["access_token"], no["data"]["pid"]
        if cam == "/auth/version": of["settings"], no["settings"] = json.loads(of["settings"]), json.loads(no["settings"])
        if cam.startswith("/match/"): continue
        d = dif(of, no); confere(cam, st == 200 and not d, "; ".join(d)[:300])
        if cam == "/login" and st == 200:
            f = lambda t: json.loads(base64.urlsafe_b64decode(t.split(".")[1] + "=="))
            a, b = f(of["accessToken"]), f(no["accessToken"]); confere("cracha com os mesmos campos", set(a) == set(b))
            confere("cracha da mesma pessoa", all(a[k] == b[k] for k in ("pid", "displayName", "gamePid", "created", "title")) or (a["pid"], a["displayName"], a["gamePid"]) == (b["pid"], b["displayName"], b["gamePid"]))
    st, n = pede(25001, "/auth/get_pid", {"channel": "steam", "channel_id": "1"}); confere("conta nova", st == 200 and len(n["data"]["pid"]) == 8)
    np = n["data"]; st, n2 = pede(25001, "/auth/login", {"pid": np["pid"], "login_key": np["login_key"], "device_id": "x" * 40, "market": "steam"}); confere("login da conta nova", st == 200)
    st, _ = pede(7081, "/login", {"loginkey": "", "platformTag": "Novo", "deviceId": "x" * 40}); confere("cracha da conta nova", st == 200)
    st, c1 = pede(7081, "/signup", {"gameTitle": "BFTG", "gameAccessToken": n2["data"]["access_token"], "platformTag": "Novo", "deviceId": "outro"})
    ch = c1.get("loginKey") or ""; confere("cadastro nas salas da conta nova", st == 200 and len(ch) == 64 and c1["accessToken"] and c1["pid"] and len(c1["domainList"]) == 2)
    st, c2 = pede(7081, "/signup", {"gameTitle": "BFTG", "gameAccessToken": n2["data"]["access_token"], "platformTag": "Novo", "deviceId": "outro"}); confere("cadastro repetido: mesma conta e mesma chave", (c2.get("pid"), c2.get("loginKey")) == (c1.get("pid"), ch))
    st, c3 = pede(7081, "/login", {"loginkey": ch, "platformTag": "Novo", "deviceId": "x" * 40}); confere("entrada depois do cadastro: mesma conta", st == 200 and c3["pid"] == c1["pid"])
    st, c4 = pede(7081, "/login", {"loginkey": ch, "platformTag": "Novo", "deviceId": "aparelho-que-mudou"}); confere("Switch: entra pela chave com outro aparelho", st == 200 and c4["pid"] == c1["pid"])
    for nome, d in (("vazio", {"deviceId": ""}), ("ausente", {}), ("nulo", {"deviceId": None})):
        st, c5 = pede(7081, "/login", {"loginkey": ch, "platformTag": "Novo", **d}); confere(f"Switch: entra pela chave com aparelho {nome}", st == 200 and c5.get("pid") == c1["pid"])
    confere("sem chave e sem aparelho: recusado", pede(7081, "/login", {"loginkey": "", "deviceId": ""})[0] == 401)
    confere("chave falsa com outro aparelho: recusado", pede(7081, "/login", {"loginkey": "0" * 64, "deviceId": "aparelho-que-mudou"})[0] == 401)
    confere("cadastro com sessao falsa: recusado", pede(7081, "/signup", {"gameTitle": "BFTG", "gameAccessToken": "mentira", "deviceId": "x" * 40})[0] == 401)
    confere("cadastro sem sessao: recusado", pede(7081, "/signup", {"gameTitle": "BFTG", "deviceId": "x" * 40})[0] == 401)
    st, n3 = pede(25001, "/platform/get_pids", {**req["/platform/get_pids"], "platform_ids": ["1", "2"]}); confere("acha amigo da Steam", n3.get("data") == {"1": np["pid"]})
    confere("roubar conta com chave errada: recusado", pede(25001, "/auth/login", {"pid": pid, "login_key": "f" * 100})[0] == 401)
    confere("pegar conta so pelo id: recusado", pede(25001, "/auth/get_pid", {"channel": "steam", "channel_id": "1"})[0] == 409)
    confere("sessao de outro: recusada", pede(25001, "/user/get_user", {"pid": pid, "access_token": n2["data"]["access_token"]})[0] == 401)
    confere("sem sessao: recusado", pede(25001, "/user/get_user", {"pid": pid})[0] == 401)
    confere("cracha de aparelho desconhecido: recusado", pede(7081, "/login", {"deviceId": "zzz"})[0] == 401)
    # ---- partida inteira com dois jogadores simulados, na sala e na ranqueada, comparando com a gravacao ----
    sys.path.insert(0, R); import arena_bftg as A, threading
    of = [json.loads(l) for l in open(os.path.join(os.path.dirname(cap), "login_20261228-204637.jsonl"), encoding="utf-8")]
    of_poll = [json.loads(r["resposta"].encode("latin1")) for r in of if r["caminho"] == "/match/poll"]; of_poll = [x for x in of_poll if "match" in x["data"]]
    of_res = [json.loads(r["resposta"].encode("latin1")) for r in of if "get_match_result" in r["caminho"]]
    # a gravacao da ranqueada foi a 1a partida e a da sala a 2a
    eu = {"pid": pid, "access_token": token, "market": "steam"}; ele = {"pid": np["pid"], "access_token": n2["data"]["access_token"], "market": "psn"}
    team = {"zord_id": 2, "heroes": [{"hero_id": 1, "skin_id": "Default", "color_id": 1}, {"hero_id": 14, "skin_id": "Default", "color_id": 1}, {"hero_id": 22, "skin_id": "Default", "color_id": 1}]}

    class Jogador:
        def __init__(s, m, pid):
            s.s = socket.create_connection(("127.0.0.1", 26001)); s.s.settimeout(12); s.rec = []; s.b = b""
            s.envia("CA_Time", struct.pack("<Q", 7)); x = lambda t: struct.pack("<H", len(t)) + t.encode()
            s.ate("AC_Time"); s.envia("CA_Join", x(m) + x(pid) + bytes(40))
        def envia(s, n, c=b""): s.s.sendall(A.quadro(n, c))
        def ate(s, n):
            while True:
                while len(s.b) < 8 or len(s.b) < struct.unpack("<I", s.b[:4])[0]:
                    d = s.s.recv(4096)
                    if not d: raise ConnectionError("fechou")
                    s.b += d
                t, k = struct.unpack("<II", s.b[:8]); c, s.b = s.b[8:t], s.b[t:]; s.rec.append(A.NOME[k])
                if A.NOME[k] == n: return c

    def fim(v0, v1):
        lado = lambda v: struct.pack("<H3I", 3, v, v, v) + struct.pack("<H3I", 3, 1000, 1000, 1000) + struct.pack("<H", 1) + b"\x05\x00combo" + struct.pack("<I", 9)
        return struct.pack("<H", 2) + lado(v0) + lado(v1) + b"\0\0" + struct.pack("<I", 1)

    for modo, k in (("RANKED", 0), ("LOBBY", 1)):
        q = {"team": team, "match_type": modo, "rematch": False, "join_code": None if modo == "RANKED" else "BFTG@0:x", "match_settings": {"format": 0, "time": 12000}}
        pede(25001, "/match/find", {**eu, **q}); a = pede(25001, "/match/poll", eu)[1]; confere(f"{modo}: sozinho fica na fila", a["data"] == {"match_id": "0"})
        if modo == "LOBBY":
            pede(25001, "/match/find", {**ele, **q, "join_code": "BFTG@0:outra"}); confere("LOBBY: salas diferentes nao se misturam", pede(25001, "/match/poll", ele)[1]["data"] == {"match_id": "0"})
        pede(25001, "/match/find", {**ele, **q}); a = pede(25001, "/match/poll", eu)[1]; b = pede(25001, "/match/poll", ele)[1]
        lim = lambda x: {**x, "data": {**x["data"], "match": {**x["data"]["match"], "profiles": {"a": list(x["data"]["match"]["profiles"].values())[0]}}}}
        d = dif(lim(of_poll[k]), lim(a)); confere(f"{modo}: adversario no formato oficial", not d, "; ".join(d)[:300])
        m = a["data"]["match"]; sl = m["pid_slots"]; confere(f"{modo}: os dois na mesma partida", m["id"] == b["data"]["match_id"] and set(sl) == {pid, np["pid"]})
        confere(f"{modo}: resultado antes da hora nao sai", pede(25001, "/match/get_match_result", {**eu, "match_id": m["id"]})[1]["result"] == -1)
        J = [Jogador(m["id"], x) for x in sl]
        for j in J: j.ate("AC_StartLoading"); j.envia("CA_UpdateLoadingProgress", struct.pack("<I", 100))
        r = [j.ate("AC_StartRound") for j in J]; confere(f"{modo}: mesma largada para os dois", r[0] == r[1])
        golpe = os.urandom(22); J[0].ate("AC_Frame"); J[0].envia("CCA_Action", golpe); confere(f"{modo}: golpe chega igual no outro", J[1].ate("CCA_Action") == golpe)
        ganha = sl.index(pid); v = (500, 0) if ganha == 0 else (0, 500)
        for j in J: j.envia("CA_RoundEnd", fim(*v))
        e = [j.ate("AC_RoundEnd") for j in J]; confere(f"{modo}: vencedor certo", e == [struct.pack("<BI", 1, ganha)] * 2)
        confere(f"{modo}: mesma ordem da arena oficial", [x for x in J[1].rec if x not in ("AC_Frame", "CCA_Action")] == ["AC_Time", "AC_JoinOk", "AC_LatencyCheck", "AC_NetworkSelection", "AC_StartLoading", "AC_StartRound", "AC_RoundEnd"], str(J[1].rec[:7]))
        x = pede(25001, "/match/get_match_result", {**eu, "match_id": m["id"]})[1]; pede(25001, "/match/get_match_result", {**eu, "match_id": m["id"]}); y = pede(25001, "/match/get_match_result", {**ele, "match_id": m["id"]})[1]
        d = [z for z in dif(of_res[k], x) if ".heroes." not in z and "season_history" not in z and "placement" not in z and "selection" not in z]; confere(f"{modo}: resultado no formato oficial", not d, "; ".join(d)[:300])
        confere(f"{modo}: ganhou/perdeu", (x["data"]["match_result"]["user_match_result"], y["data"]["match_result"]["user_match_result"]) == (1, 2))
        print("     vitorias", x["data"]["user_info"]["play_stats"]["matches_won"], "trofeus", x["data"]["user_info"]["user_stats"]["trophies"], "nivel", x["data"]["user_info"]["user_stats"]["user_level"])
        for j in J: j.s.close()
    for quem, z in ((eu, x), (ele, y)):
        hs = pede(25001, "/user/get_user", quem)[1]["data"]; confere(f"{quem['market']}: todos os herois no nivel 100, sem passar do teto depois das lutas",
            {(h["hero_level"], h["hero_xp"]) for h in hs["heroes"].values()} == {(100, 87480000)} and len(hs["heroes"]) == 26 and hs["user_stats"]["user_level"] == 2600)
        confere(f"{quem['market']}: luta no teto nao soma XP", {h["hero_xp"] for h in z["data"]["match_result"]["heroes"].values()} == {0})
    li = pede(25001, "/data/league", eu)[1]["data"]["leagues"]; confere("ligas em ordem", [x["id"] for x in li] == list(range(1, 32)))
    g = pede(25001, "/user/get_user", eu)[1]["data"]; u = g["user_stats"]; h = g["pvp_info"]["season_history"][str(u["latest_season_id"])]
    confere("perfil: trofeus e liga da temporada iguais aos da conta", (h["trophies"], h["league"], h["rank"]) == (u["trophies"], u["league_id"], u["rank"]), str((h, u)))
    pl = pede(25001, "/leaderboard/get_leaderboard", {**eu, "leaderboard_id": 56})[1]["data"]; it = pl["leaderboard_items"] + pl["relative_items"]
    # sem 3 herois validos em TODAS as linhas o jogo fecha ao abrir o placar
    confere("placar: 3 herois validos por linha", it and all(len(x["extra_info"]["heroes_used"]) == 3 and all(set(h) == {"color_id", "hero_id", "skin_id"} and h["hero_id"] in range(1, 27)
            for h in x["extra_info"]["heroes_used"]) for x in it), str(it)[:300])
    confere("placar: posicao igual a da conta", pl["player_position"] == u["rank"] == [x["item_id"] for x in it].index(pid) + 1, str((pl["player_position"], u["rank"])))
    confere("placar: plataforma do login", all(x["extra_info"]["market"] == eu["market"] for x in it if x["item_id"] == pid))
    confere("placar: mostra o ultimo time", [h["hero_id"] for x in it if x["item_id"] == pid for h in x["extra_info"]["heroes_used"]][:3] == [h["hero_id"] for h in q["team"]["heroes"]], str(it)[:300])
    pede(25001, "/match/find", {**eu, **q}); pede(25001, "/match/find", {**ele, **q}); m = pede(25001, "/match/poll", eu)[1]["data"]["match"]; J = [Jogador(m["id"], x) for x in m["pid_slots"]]
    for j in J: j.ate("AC_StartLoading"); j.envia("CA_UpdateLoadingProgress", struct.pack("<I", 100))
    J[1].ate("AC_Frame"); J[0].s.close(); J[1].ate("AC_OpponentAborted"); confere("quem fica ganha se o outro sai", J[1].ate("AC_RoundEnd") == struct.pack("<BI", 1, 1))
    try: Jogador(m["id"], "intruso").ate("AC_JoinOk"); confere("intruso na arena: recusado", False)
    except (ConnectionError, OSError): confere("intruso na arena: recusado", True)
    for i, (porta, flag, volta) in enumerate(((3478, 0, 3478), (3479, 0, 3479), (3478, 2, 3479))):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(2); s.bind(("127.0.0.1", 0)); tid = os.urandom(12)
        a = struct.pack(">HHI", 3, 4, flag) if flag else b""
        s.sendto(struct.pack(">HHI", 1, len(a), 0x2112A442) + tid + a, ("127.0.0.1", porta)); d, de = s.recvfrom(600)
        confere(f"STUN {porta} flag {flag}", d[:2] == b"\x01\x01" and len(d) == 68 and d[8:20] == tid and struct.unpack(">H", d[26:28])[0] == s.getsockname()[1] and de[1] == volta)
finally:
    srv.terminate(); stun.terminate(); srv.wait(); stun.wait(); shutil.rmtree(tmp, ignore_errors=True)
print("\nTUDO OK" if not falhas else f"\nFALHAS: {falhas}"); sys.exit(bool(falhas))
