#!/usr/bin/env python3
"""Servidor de LOGIN de fas do Power Rangers: Battle for the Grid.

Substitui os dois servidores HTTPS da nWay (fecham em 31/12/2026):
  prod.prcon.nwaygames.com:25000  conta, perfil, temporada, placar
  api.nwayplay.io:7080            /login -> accessToken das salas + enderecos
As respostas seguem o que o servidor oficial mandava em 28/12/2026.
O jogo recusa certificado proprio, entao aqui e HTTP puro e o endereco e trocado
quando o jogo abre (plugin/ no PS4, plugin_pc/ no PC). So usa a biblioteca padrao.

  python3 login_bftg.py            escuta em todas as redes
"""
import argparse, base64, hashlib, hmac, http.server, json, os, random, re, secrets, sqlite3, threading, time
from datetime import datetime

import arena_bftg

AQUI = os.path.dirname(os.path.abspath(__file__))
MAX_CORPO = 2 << 20
SESSAO_VALE = 7 * 86400
JOGO_BASE = "1110100"


def dado(nome):
    with open(os.path.join(AQUI, "dados", nome + ".json"), encoding="utf-8") as f:
        return json.load(f)


VERSAO, LIGAS, MENSAGENS, NIVEIS = dado("version"), dado("league"), dado("message"), dado("hero_level")
LIGAS["leagues"].sort(key=lambda x: x["id"])    # o jogo pega a liga pela POSICAO; o oficial mandava fora de ordem e mostrava o nome errado
TEMPORADA, HEROIS = dado("season"), dado("heroes")


def log(*a):
    print(datetime.now().strftime("%H:%M:%S.%f")[:-3], *a, flush=True)


def sha(t):
    return hashlib.sha256(t.encode()).hexdigest()


class Erro(Exception):
    def __init__(self, status, motivo):
        super().__init__(motivo); self.status = status


# ---------- contas ----------
class Banco:
    """Uma conta por pid do jogo. O resto (perfil, herois, progresso) fica num JSON."""

    def __init__(self, arq):
        self.trava = threading.RLock(); self.girada = None
        self.db = sqlite3.connect(arq, check_same_thread=False)
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS contas(pid TEXT PRIMARY KEY, canal TEXT, canal_id TEXT, chave TEXT,
            pid_nway TEXT UNIQUE, etiqueta TEXT, criada INTEGER, dados TEXT);
          CREATE UNIQUE INDEX IF NOT EXISTS por_canal ON contas(canal, canal_id) WHERE canal_id IS NOT NULL;
          CREATE TABLE IF NOT EXISTS sessoes(token TEXT PRIMARY KEY, pid TEXT, aparelho TEXT, ip TEXT, vista INTEGER);
          CREATE TABLE IF NOT EXISTS config(nome TEXT PRIMARY KEY, valor TEXT);""")
        self.db.execute("INSERT OR IGNORE INTO config VALUES('segredo', ?)", (secrets.token_hex(32),))
        self.db.commit()
        self.segredo = self.db.execute("SELECT valor FROM config WHERE nome='segredo'").fetchone()[0].encode()

    def um(self, sql, *a):
        with self.trava: return self.db.execute(sql, a).fetchone()

    def todos(self, sql, *a):
        with self.trava: return self.db.execute(sql, a).fetchall()

    def grava(self, sql, *a):
        with self.trava, self.db: self.db.execute(sql, a)

    def criar(self, pid=None, canal=None, canal_id=None, chave=None):
        pid = pid or novo_pid(self)
        self.grava("INSERT INTO contas VALUES(?,?,?,?,?,?,?,?)", pid, canal, canal_id, sha(chave) if chave else None,
                   secrets.token_hex(16), f"{random.randrange(10000):04d}", int(time.time()), json.dumps(conta_nova()))
        log(f"conta nova {pid[:3]}... ({canal or 'ja tinha na nWay'})")
        return pid

    def dados(self, pid):
        r = self.um("SELECT dados FROM contas WHERE pid=?", pid)
        return json.loads(r[0]) if r else None

    def salvar(self, pid, d):
        self.grava("UPDATE contas SET dados=? WHERE pid=?", json.dumps(d, ensure_ascii=False), pid)


def novo_pid(b):
    while True:
        p = "".join(secrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(8))
        if not b.um("SELECT 1 FROM contas WHERE pid=?", p): return p


def conta_nova():
    return {
        "profile": {"name": "", "banner": 0, "icon": 0, "country": "BR"},
        "heroes": {str(h): {"draws": 0, "hero_idx": h, "hero_level": 0, "hero_xp": 0, "losses": 0,
                            "story_progress": 0, "wins": 0} for h in HEROIS},
        "play_stats": {"gold_spent": 0, "matches_lost": 0, "matches_played": 0, "matches_won": 0,
                       "matches_won_streak": 0, "matches_won_streak_best": 0, "pvp_season_rank_best": 0,
                       "pvp_trophies_most": 0, "user_auth_link": 1, "user_league_highest": 0},
        "pvp_info": {"crossplay_enabled": True, "season_history": {}, **sem_classificar()},
        "user_stats": {"bonus_points": 0, "gold_free": 0, "gold_paid": 0, "grid_points": 0, "latest_season_id": temporada()["season_now"],
                       "latest_season_played": 0, "league_id": 0, "rank": -1, "trophies": 0, "user_level": 1, "user_xp": 0},
        "recent_played": [],
        "client_data": {"progression_data": {}, "versions": {"save_version": 3, "sync_version": 0}},
    }


# ---------- pecas ----------
INICIO = TEMPORADA["season_now"] + TEMPORADA["season_interval"]    # quando acaba a ultima temporada oficial e comeca a nossa numero 1


def temporada(quando=None):
    """A ultima oficial (57) vale ate INICIO; dali em diante sao as nossas, contadas de novo a partir da 1."""
    t, passo = dict(TEMPORADA), TEMPORADA["season_interval"]
    k = (int(time.time() if quando is None else quando) - INICIO) // passo
    if k >= 0:
        t["season_now"], t["season_number"] = INICIO + k * passo, k + 1
        t["season_prev"] = t["season_now"] - passo if k else TEMPORADA["season_now"]; t["season_leaderboard"] += k + 1
    return t


def sem_classificar():
    """Classificacao em branco. No oficial eram 3 lutas contra bot e 5 contra gente; aqui sao so 3, contra gente.
    O jogo fecha se o historico tiver mais lutas que o limite: os limites so mudam com o historico zerado."""
    return {"placement_league": None, "placement_length": 3, "placement_record": "",
            "selected_league": None, "selection_length": 0, "selection_record": ""}


def encurtar(d):
    """Conta criada com a regra antiga (3 + 5) e que ainda nao lutou passa para a de 3 lutas. Diz se mudou."""
    v = d["pvp_info"]; s, c, ns, nc = lutas(v)
    if s or c or d["user_stats"]["league_id"] > 0 or (ns, nc) == (0, 3): return False
    v.update(sem_classificar()); return True


def virar(d):
    """Passa a conta para a temporada atual: guarda o resultado da que acabou e zera liga, trofeus e classificacao."""
    t, u, v = temporada(), d["user_stats"], d["pvp_info"]; velha = u.get("latest_season_id") or TEMPORADA["season_now"]
    if velha >= t["season_now"]: return False
    v["season_history"] = historico(d, temporada(velha))
    if u["league_id"] > 0: d["fim"] = {"id": velha, "league_id": u["league_id"], "trophies": u["trophies"], "rank": u["rank"]}
    u.update(bonus_points=0, latest_season_id=t["season_now"], latest_season_played=0, league_id=0, rank=-1, trophies=0)
    v.update(sem_classificar()); return True


def girar(b):
    """Na virada, passa todas as contas de uma vez, para o placar tambem recomecar."""
    agora = temporada()["season_now"]
    if b.girada == agora: return
    with b.trava:
        if b.girada == agora: return
        n = 0
        for pid, j in b.todos("SELECT pid, dados FROM contas"):
            d = json.loads(j)
            if virar(d): b.salvar(pid, d); n += 1
        b.girada = agora
    if n: log(f"TEMPORADA {temporada()['season_number']}: {n} contas recomecaram")


def juntar(a, b):
    """Junta o progresso do jogo com o salvo sem nunca perder nada."""
    if isinstance(a, dict) and isinstance(b, dict):
        r = dict(a)
        for k, v in b.items(): r[k] = juntar(a[k], v) if k in a else v
        return r
    if isinstance(a, list) and isinstance(b, list):
        return a + [x for x in b if x not in a]
    if isinstance(a, bool) or isinstance(b, bool): return b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)): return max(a, b)
    return b if b not in (None, "") else a


def historico(d, t=None):
    """A tela de perfil le trofeus e liga daqui, e nao de user_stats: a temporada atual precisa andar junto."""
    t, u, h = t or temporada(), d["user_stats"], d["pvp_info"].get("season_history") or {}
    k = str(t["season_now"])
    if k not in h and not u["latest_season_played"]: return h
    return {**h, k: {"bonus_points": u["bonus_points"], "league": u["league_id"], "rank": u["rank"], "season_number": t["season_number"], "trophies": u["trophies"]}}


def publico(pid, d, completo=False):
    est = dict(d["user_stats"], latest_season_id=temporada()["season_now"])
    r = {"pid": pid, "profile": d["profile"], "play_stats": d["play_stats"], "pvp_info": dict(d["pvp_info"], season_history=historico(d), unclaimed_season_id=(d.get("fim") or {}).get("id", 0)), "user_stats": est}
    if completo: r["heroes"] = d["heroes"]
    return r


def texto(v, maximo=64):
    return re.sub(r"[\x00-\x1f\x7f<>]", "", v)[:maximo] if isinstance(v, str) else ""


def jwt(carga, segredo):
    b = lambda x: base64.urlsafe_b64encode(x).rstrip(b"=")
    m = b(b'{"alg":"HS256","typ":"JWT"}') + b"." + b(json.dumps(carga, separators=(",", ":")).encode())
    return (m + b"." + b(hmac.new(segredo, m, hashlib.sha256).digest())).decode()


# ---------- pedidos ----------
class Pedido:
    def __init__(self, corpo, ip, host, banco, partidas):
        self.c, self.ip, self.host, self.b, self.partidas, self.pid, self.token = corpo, ip, host, banco, partidas, None, None

    def sessao(self):
        t, pid = self.c.get("access_token"), self.c.get("pid")
        r = self.b.um("SELECT pid, vista FROM sessoes WHERE token=?", sha(t)) if isinstance(t, str) and t else None
        if not r or r[0] != pid or r[1] < time.time() - SESSAO_VALE: raise Erro(401, "sessao invalida")
        self.b.grava("UPDATE sessoes SET vista=?, ip=? WHERE token=?", int(time.time()), self.ip, sha(t))
        self.pid, self.token = pid, t

    def ok(self, dados=None, **mais):
        r = {"result": 0, "server_time": int(time.time()), **mais}
        if self.token: r["access_token"] = self.token
        if dados is not None: r["data"] = dados
        return r


def p_version(p):
    v = json.loads(json.dumps(VERSAO))
    v["settings"]["Connection"].update(frontendServer=f"http://{p.host}:{PORTAS['conta']}",
                                       nwayplayServer=f"http://{p.host}:{PORTAS['nway']}", spectatorServer=f"http://{p.host}:{PORTAS['conta']}")
    v["settings"] = json.dumps(v["settings"])
    return v


def p_get_pid(p):
    canal, cid = texto(p.c.get("channel"), 32).lower(), texto(p.c.get("channel_id"), 256)
    if not canal or not cid: raise Erro(400, "sem canal")
    chave = secrets.token_hex(48)
    with p.b.trava:
        r = p.b.um("SELECT pid FROM contas WHERE canal=? AND canal_id=?", canal, cid)
        # sem a Steam/PSN confirmando quem e, uma conta que ja existe nao pode ser entregue so pelo id
        if r: raise Erro(409, "conta ja existe; o jogo perdeu a chave salva")
        pid = p.b.criar(canal=canal, canal_id=cid, chave=chave)
    return p.ok({"pid": pid, "login_key": chave, "nwayplay_login_key": "", "user_level": 1})


def p_login(p):
    pid, chave = p.c.get("pid"), p.c.get("login_key")
    if not (isinstance(pid, str) and re.fullmatch(r"[A-Za-z0-9]{4,40}", pid) and isinstance(chave, str) and 16 <= len(chave) <= 1024):
        raise Erro(400, "login sem pid/chave")
    with p.b.trava:
        r = p.b.um("SELECT chave FROM contas WHERE pid=?", pid)
        if not r: p.b.criar(pid=pid, chave=chave)                      # conta que veio da nWay: vale a 1a chave
        elif r[0] is None: p.b.grava("UPDATE contas SET chave=? WHERE pid=?", sha(chave), pid)
        elif not hmac.compare_digest(r[0], sha(chave)): raise Erro(401, "chave diferente da conta")
        t = secrets.token_urlsafe(48)
        p.b.grava("DELETE FROM sessoes WHERE vista<?", int(time.time()) - SESSAO_VALE)
        p.b.grava("INSERT INTO sessoes VALUES(?,?,?,?,?)", sha(t), pid, texto(p.c.get("device_id"), 128), p.ip, int(time.time()))
        merc = texto(p.c.get("market"), 16).lower(); d = p.b.dados(pid)
        mudou = nivelar(d) | encurtar(d)
        if merc and d.get("mercado") != merc: d["mercado"] = merc; mudou = True
        if mudou: p.b.salvar(pid, d)
    log(f"LOGIN {pid[:3]}... {texto(p.c.get('market'), 16)} {texto(p.c.get('version'), 20)} de {p.ip}")
    return {"result": 0, "data": {"access_token": t, "compatible_patch_version": -1, "login_key": chave,
            "need_update_nwayplay_login_key": False, "nwayplay_link": False, "nwayplay_login_key": "", "pid": pid,
            "server_time": int(time.time())}}


def chave_salas(p, pid_nway): return hmac.new(p.b.segredo, b"salas:" + pid_nway.encode(), hashlib.sha256).hexdigest()


def dono_da_chave(p):
    """Conta dona da loginKey que nos demos no cadastro das salas (o jogo devolve em 'loginkey')."""
    ch = p.c.get("loginkey") or p.c.get("loginKey")
    if not (isinstance(ch, str) and re.fullmatch(r"[0-9a-f]{64}", ch)): return None
    for pid, pn in p.b.todos("SELECT pid, pid_nway FROM contas"):
        if pn and hmac.compare_digest(chave_salas(p, pn), ch): return (pid,)


def p_nway_login(p):
    """O jogo nao manda o pid na entrada das salas; quem entrou e achado pela chave do cadastro ou, sem ela, pelo aparelho
    que acabou de passar pelo /auth/login. No Switch so a chave serve: o aparelho nao bate com o do login."""
    ap, tj = texto(p.c.get("deviceId"), 128), p.c.get("gameAccessToken")
    if isinstance(tj, str) and tj: r = p.b.um("SELECT pid FROM sessoes WHERE token=? AND vista>?", sha(tj), int(time.time()) - SESSAO_VALE)
    else: r = dono_da_chave(p) or (p.b.um("SELECT pid FROM sessoes WHERE aparelho=? AND ip=? AND vista>? ORDER BY vista DESC", ap, p.ip, int(time.time()) - 86400) if ap else None)
    if not r: raise Erro(401, f"nenhum login recente desse aparelho (chave de {len(texto(p.c.get('loginkey'), 999))} letras, aparelho de {len(ap)})")
    pid = r[0]; pid_nway, etiqueta, criada = p.b.um("SELECT pid_nway, etiqueta, criada FROM contas WHERE pid=?", pid)
    d = p.b.dados(pid); nome = texto(p.c.get("platformTag"), 32) or d["profile"]["name"] or "Ranger"
    if not d["profile"]["name"]: d["profile"]["name"] = nome; p.b.salvar(pid, d)
    ms = int(time.time() * 1000)
    tok = jwt({"ts": ms, "ip": p.ip, "pid": pid_nway, "sid": secrets.token_hex(16), "presence": 2, "email": "",
               "displayName": f"{nome}#{etiqueta}", "deviceId": ap, "created": criada * 1000, "intro": "", "gamePid": pid,
               "title": "BFTG"}, p.b.segredo)
    log(f"CRACHA {nome}#{etiqueta} de {p.ip}")
    return {"pid": pid_nway, "accessToken": tok, "path": "/login", "counter": 0, "result": 0,
            "domainList": [{"name": "messageTcp", "host": p.host, "port": 8090}, {"name": "lobbyTcp", "host": p.host, "port": 8190}],
            "error": {"num": 0, "text": ""}, "maintenance": None}


def p_nway_cadastro(p):
    """Quem nunca teve conta nas salas (conta nova) passa aqui uma vez. E a mesma resposta da entrada, mais a loginKey que o
    jogo guarda no save; dali em diante ele usa /login. Lido no codigo do jogo: o oficial nunca foi gravado fazendo isto."""
    if not isinstance(p.c.get("gameAccessToken"), str): raise Erro(401, "cadastro sem a sessao do jogo")
    r = p_nway_login(p)
    return dict(r, path="/signup", loginKey=chave_salas(p, r["pid"]))


def p_sync(p):
    e = p.c.get("data") if isinstance(p.c.get("data"), dict) else {}
    with p.b.trava:
        d = p.b.dados(p.pid); c = d["client_data"]; v = c["versions"]
        n = (e.get("versions") or {}).get("sync_version"); n = n if type(n) is int and 0 <= n < 1 << 31 else 0
        # igual ao oficial: a versao so sobe se o progresso mudou, e "stale" avisa o jogo que a dele ficou para tras
        if isinstance(e.get("progression_data"), dict):
            novo = juntar(c["progression_data"], e["progression_data"])
            if novo != c["progression_data"]: c["progression_data"] = novo; v["sync_version"] += 1
        v["sync_version"] = max(v["sync_version"], n)
        pr = e.get("profile_data") or {}
        if not d["profile"]["name"]: d["profile"]["name"] = texto(pr.get("name"), 32)
        p.b.salvar(p.pid, d)
    return p.ok(stale=v["sync_version"] != n, sync_version=v["sync_version"])


def p_get_user(p):
    d = p.b.dados(p.pid); criada = p.b.um("SELECT criada FROM contas WHERE pid=?", p.pid)[0]
    r = publico(p.pid, d, True)
    r.update(_id=sha(p.pid)[:24], continent_code="SA", country_code=d["profile"]["country"], data_version=0,
             match_version=p.c.get("patch_version") if type(p.c.get("patch_version")) is int else 0,
             recent_played=d["recent_played"], time_created=criada)
    if p.c.get("need_client_data"): r["client_data"] = d["client_data"]
    return p.ok(r, in_placement=classificando(d), popups=[])


def p_edit_profile(p):
    e = p.c.get("profile") or {}
    with p.b.trava:
        d = p.b.dados(p.pid); pf = d["profile"]
        if texto(e.get("name"), 32): pf["name"] = texto(e["name"], 32)
        for k in ("banner", "icon"):
            if type(e.get(k)) is int: pf[k] = e[k]
        if texto(e.get("country"), 2): pf["country"] = texto(e["country"], 2)
        p.b.salvar(p.pid, d)
    return p.ok(dict(publico(p.pid, d), client_data=d["client_data"], continent_code="SA", country_code=pf["country"]))


def p_inspect(p):
    alvo = p.c.get("target_pid"); d = p.b.dados(alvo) if isinstance(alvo, str) else None
    if not d: raise Erro(404, "jogador nao encontrado")
    cid = p.b.um("SELECT canal_id FROM contas WHERE pid=?", alvo)[0]
    prog = d["client_data"]["progression_data"]
    # o perfil de outra pessoa mostra as estatisticas somadas; aqui valem as da plataforma em que ela joga
    est = prog.get("statTracking") or next((v["statTracking"] for v in prog.values() if isinstance(v, dict) and "statTracking" in v), {"tracked": {}})
    cd = dict(d["client_data"], progression_data={"global_data": {"banners": [0]}, **prog, "statTracking": {"tracked": est.get("tracked", {})}})
    return p.ok(dict(publico(alvo, d, True), client_data=cd), platform_id=cid or "")


def p_crossplay(p):
    with p.b.trava:
        d = p.b.dados(p.pid); d["pvp_info"]["crossplay_enabled"] = bool(p.c.get("crossplay_enabled")); p.b.salvar(p.pid, d)
    return p.ok()


def time_valido(t):
    """Os herois de um time no formato do placar, ou None se nao forem 3 conhecidos."""
    hs = t.get("heroes") if isinstance(t, dict) else None
    if not isinstance(hs, list) or len(hs) < 3: return None
    r = []
    for h in hs[:3]:
        if not isinstance(h, dict) or type(h.get("hero_id")) is not int or h["hero_id"] not in HEROIS: return None
        r.append({"color_id": h["color_id"] if h.get("color_id") in (1, 2) else 1, "hero_id": h["hero_id"], "skin_id": texto(h.get("skin_id"), 48) or "Default"})
    return r


def ultimo_time(d):
    """O placar desenha SEMPRE 3 herois: com a lista vazia o jogo procura um heroi que nao existe e fecha.
    Quem ainda nao tem time guardado aparece com os 3 herois que mais usou."""
    t = time_valido({"heroes": d.get("ultimo_time")})
    if t: return t
    usados = sorted(HEROIS, key=lambda h: (-sum(d["heroes"].get(str(h), {}).get(k, 0) for k in ("wins", "losses")), h))
    return [{"color_id": 1, "hero_id": h, "skin_id": "Default"} for h in usados[:3]]


def plataforma(canal, d):
    """Conta trazida da nWay nao tem canal: vale a do ultimo login ou, antes dele, a do progresso salvo."""
    if canal or d.get("mercado"): return canal or d["mercado"]
    return "psn" if "ps4" in d["client_data"]["progression_data"] else "steam"


def colocados(b):
    """Quem tem trofeus, do primeiro ao ultimo."""
    l = [(pid, json.loads(j)) for pid, j in b.todos("SELECT pid, dados FROM contas")]
    return sorted((x for x in l if x[1]["user_stats"]["trophies"] > 0), key=lambda x: -x[1]["user_stats"]["trophies"])


def posicoes(b):
    """Acerta a posicao de cada um no nosso ranking."""
    with b.trava:
        for i, (pid, d) in enumerate(colocados(b)):
            if d["user_stats"]["rank"] == i + 1: continue
            d["user_stats"]["rank"] = i + 1; d["pvp_info"]["season_history"] = historico(d); b.salvar(pid, d)


def p_placar(p):
    """So quem tem trofeus aparece."""
    canal = dict(p.b.todos("SELECT pid, canal FROM contas"))
    l = colocados(p.b)
    itens = [{"extra_info": {"active_markets": [plataforma(canal.get(pid), d)], "heroes_used": ultimo_time(d), "league_id": d["user_stats"]["league_id"], "market": plataforma(canal.get(pid), d),
              "profile": d["profile"], "trophies": d["user_stats"]["trophies"], "user_level": d["user_stats"]["user_level"]},
              "item_id": pid, "item_name": d["profile"]["name"], "movement": 0, "rankChange": 0,
              "score": d["user_stats"]["trophies"]} for pid, d in l[:1000]]
    pos = next((i + 1 for i, x in enumerate(l) if x[0] == p.pid), 0)
    return p.ok({"leaderboard_items": itens, "player_position": pos, "relative_items": itens[max(0, pos - 2):pos + 1] if pos else []})


def p_get_pids(p):
    ids = [x for x in (p.c.get("platform_ids") or []) if isinstance(x, str)][:500]
    r = {}
    for i in ids:
        a = p.b.um("SELECT pid FROM contas WHERE canal=? AND canal_id=?", texto(p.c.get("market"), 32).lower(), i)
        if a: r[i] = a[0]
    return p.ok(r)


def p_temporada_ini(p):
    """Tela 'comecou a temporada': o jogo pede enquanto a temporada atual nao estiver no historico da conta."""
    t = temporada()
    with p.b.trava:
        d = p.b.dados(p.pid); h = dict(d["pvp_info"].get("season_history") or {}); h.setdefault(str(t["season_now"]), {})
        d["pvp_info"]["season_history"] = h; d["pvp_info"]["season_history"] = historico(d); p.b.salvar(p.pid, d)
    u = publico(p.pid, d)["user_stats"]
    return p.ok({"season_id": t["season_now"], "season_info": t, "user_stats": u, "league_id": u["league_id"], "is_league_reset": False})


def p_temporada_fim(p):
    """Tela 'acabou a temporada', uma vez por conta. Sem liga na que acabou nao ha o que mostrar: o jogo fica esperando."""
    t = temporada()
    with p.b.trava:
        d = p.b.dados(p.pid); f = d.pop("fim", None)
        if f: p.b.salvar(p.pid, d)
    if not f: return p.ok({"season_info": t, "waiting_seconds": 86400})
    return p.ok({"season_info": t, "waiting_seconds": 0, "season_id": f["id"], "league_id": f["league_id"], "trophies": f["trophies"], "rank": f["rank"],
                 "rewards": {"banners": []}, "user_stats": publico(p.pid, d)["user_stats"]})


# ---------- fila e resultado ----------
# 540 (vitoria ranqueada) e 12 (derrota) foram gravados no oficial. A vitoria em sala nunca foi gravada:
# 100 e a media das contas antigas (2 vitorias sem derrota = 200 de XP).
XP_GANHOU, XP_SALA, XP_PERDEU = 540, 100, 12


NIVEL_MAXIMO = True      # todo mundo que entra ja fica com os herois no topo (100); e so enfeite, o rank continua vindo das lutas
TETO = max(NIVEIS["hero_levels"], key=lambda n: n["level"])


def nivelar(d):
    """Poe todos os herois no nivel maximo. Diz se mudou alguma coisa."""
    if not NIVEL_MAXIMO or all(h["hero_xp"] == TETO["xp_needed_total"] and h["hero_level"] == TETO["level"] for h in d["heroes"].values()): return False
    for h in d["heroes"].values(): h.update(hero_xp=TETO["xp_needed_total"], hero_level=TETO["level"])
    d["user_stats"]["user_level"] = TETO["level"] * len(d["heroes"]); return True


def nivel(xp):
    return max((n["level"] for n in NIVEIS["hero_levels"] if n["xp_needed_total"] <= xp), default=0)


def liga(trofeus):
    return max((x["id"] for x in LIGAS["leagues"] if x["bonus_save_trophy"] < trofeus), default=0)


def p_match_find(p):
    d = p.b.dados(p.pid); cid = p.b.um("SELECT canal_id FROM contas WHERE pid=?", p.pid)[0]
    try: p.partidas.procurar(p.pid, p.c, {"market": texto(p.c.get("market"), 16) or "steam", "channel_id": cid or "", "profile": d["profile"],
                             "user_stats": {k: v for k, v in publico(p.pid, d)["user_stats"].items() if not k.startswith("gold")},
                             "crossplay_enabled": d["pvp_info"]["crossplay_enabled"], "patch": p.c.get("patch_version")})
    except ValueError as e: raise Erro(400, str(e))
    return p.ok({"timeout": arena_bftg.ESPERA_FILA})


def p_match_poll(p):
    m = p.partidas.achou(p.pid)
    if not m: return p.ok({"match_id": "0"}, msg="Match not assigned to user", pid=p.pid, url=f"http://{p.host}:{PORTAS['conta']}/")
    return p.ok(dados_da_luta(p, m))


def dados_da_luta(p, m):
    def perfil(pid):
        x, i = m.perfis[pid], m.pids.index(pid)
        return {"age": None, "channel_id": x["channel_id"], "client_version": "", "cr_diff": None, "crossplay_enabled": x["crossplay_enabled"],
                "excluded_opponent_pids": [], "is_rematch": False, "is_spectator": False, "join_code": m.id, "last_opponent": m.pids[1 - i],
                "last_update": int(m.criada), "market": x["market"], "match_settings": m.ajustes, "match_state": 0, "match_type": m.tipo,
                "mmr": x["user_stats"]["trophies"], "patch_version": x["patch"], "pid": pid, "profile": x["profile"], "rank": 0, "region": "SA",
                "team": m.times[pid], "user_stats": x["user_stats"], "version": "2.9.2"}
    a = PORTAS["arena"]
    return {"match_id": m.id, "result": 0, "rsa_priv": None, "rsa_pub": None, "match": {
        "arena": {"healthy": True, "tcp_host": p.host, "tcp_port": a, "udp_host": p.host, "udp_port": a, "ws_host": "", "ws_port": 0},
        "code": None, "create_type": m.tipo, "game_result": -1, "id": m.id, "lobby_id": None, "match_settings": m.ajustes, "pid_slots": m.pids,
        "profiles": {x: perfil(x) for x in m.pids}, "rematch": False,
        "rollback_limit_info": {"consecutive_in_row_millisec": 1000, "rollback_limit_count": 1, "rollback_limit_frames": 70},
        "spectator": {"buffer_frame": 120, "delay_frame": 0, "fast_foward_speed_multiplier": 40, "prepare_frame": 300, "speed_up_ratio": 1.1,
                      "speed_up_threshold_1": 1.8, "speed_up_threshold_2": 2.5, "status_poll_interval": 1.0},
        "stage_name": m.palco, "state": 0, "stun": {"ip": p.host, "port": 3478}, "timestamp": int(m.criada)}}


def assistir(p, cam):
    """/spectator/match/<id>/metadata | info | data/<de>/<ate>: quem espera a vez na sala assiste a luta."""
    x = re.fullmatch(r"/spectator/match/([^/]{1,128})/(?:(metadata|info)|data/(\d{1,7})/(\d{1,7}))", cam)
    m = x and p.partidas.por_id.get(x[1])
    # luta que ja acabou nao abre: com o erro o jogo devolve a pessoa para a sala
    if not m or (x[2] == "metadata" and m.acabou): raise Erro(404, "luta nao encontrada")
    if x[2] == "metadata": log(f"ASSISTIR {m.id[:8]}: {p.ip} entrou"); return p.ok(dados_da_luta(p, m))
    return p.ok(m.andamento()) if x[2] else m.trecho(int(x[3]), int(x[4]))


# Classificacao da temporada: ate acabar nao ha trofeu, liga nem posicao. Quantas lutas sao vem de cada conta (sem_classificar).
# Gravado no oficial: 3 de selecao, WWW -> liga 12, LLW -> liga 4; depois 5, na liga 12, LWWWW e LWLWW -> 13. O resto da conta e ESTIMATIVA.
def lutas(v):
    return v.get("selection_record") or "", v.get("placement_record") or "", v.get("selection_length", 3), v.get("placement_length", 5)


def classificando(d):
    s, c, ns, nc = lutas(d["pvp_info"]); return len(s) < ns or len(c) < nc


def classificar(d, ganhou):
    """Anota uma luta da classificacao; na ultima, entrega a liga e os trofeus."""
    v, u, r = d["pvp_info"], d["user_stats"], "W" if ganhou else "L"; s, c, ns, nc = lutas(v)
    if len(s) < ns:
        v["selection_record"] = s = s + r
        if len(s) == ns: v["selected_league"] = max(1, 4 * s.count("W"))
        return
    v["placement_record"] = c = c + r
    if len(c) < nc: return
    if ns: x = (v.get("selected_league") or 1) + (-1, -1, 0, 1, 1, 2)[c.count("W")]
    else: x = 4 * c.count("W")                                         # so 3 lutas: 0 = Bronze V, 1 = Bronze II, 2 = Prata, 3 = Ouro IV
    v["placement_league"] = x = min(max(1, x), 13)
    u["league_id"], u["trophies"] = x, next(l["bonus_save_trophy"] for l in LIGAS["leagues"] if l["id"] == x) + 2


def aplicar(b, m):
    """Grava o resultado nas duas contas, uma vez so."""
    if m.aplicada: return
    m.aplicada = True; antes = {x: b.dados(x) for x in m.pids}; ranq = m.tipo == "RANKED"
    m.classif = {}
    for i, pid in enumerate(m.pids):
        d, ganhou = json.loads(json.dumps(antes[pid])), i == m.vencedor; e, o = d["play_stats"], m.pids[1 - i]
        e["matches_played"] += 1; e["matches_won" if ganhou else "matches_lost"] += 1
        e["matches_won_streak"] = e["matches_won_streak"] + 1 if ganhou else 0
        e["matches_won_streak_best"] = max(e["matches_won_streak_best"], e["matches_won_streak"])
        her = {}; m.classif[pid] = cla = ranq and classificando(d)
        for h in (m.times[pid].get("heroes") or [])[:3]:
            k = str(h.get("hero_id")) if isinstance(h, dict) else ""
            if k not in d["heroes"]: continue
            xp = (XP_GANHOU if ranq and not cla else XP_SALA) if ganhou else XP_PERDEU; x = d["heroes"][k]
            xp = max(0, min(xp, TETO["xp_needed_total"] - x["hero_xp"])); x["hero_xp"] += xp    # acima do teto a barra do jogo se perde
            x["wins" if ganhou else "losses"] += 1
            x["hero_level"] = max(x["hero_level"], nivel(x["hero_xp"])); her[k] = {"draws": 0, "hero_xp": xp, "losses": int(not ganhou), "wins": int(ganhou)}
        d["ultimo_time"] = time_valido(m.times[pid]) or d.get("ultimo_time")
        u = d["user_stats"]; u["user_level"] = sum(x["hero_level"] for x in d["heroes"].values()); delta = mudou = None
        if ranq: u["latest_season_played"] += 1
        if cla: classificar(d, ganhou)
        elif ranq:
            velho = u["trophies"]; u["trophies"] = max(0, velho + (1 if ganhou else -1)); delta = u["trophies"] - velho
            mudou = liga(u["trophies"]) - u["league_id"]; u["league_id"] += mudou
        d["pvp_info"]["season_history"] = historico(d)
        d["recent_played"] = ([{"channel": m.perfis[o]["market"], "channel_id": m.perfis[o]["channel_id"], "name": m.perfis[o]["profile"]["name"], "pid": o}]
                              + [x for x in d["recent_played"] if x["pid"] != o])[:10]
        b.salvar(pid, d)
        m.saidas[pid] = {"bonus_bar": {"UIText_BonusBarDamageDone": 0, "UIText_BonusBarMMRDiff": 0, "UIText_BonusBarWinStreak": 0} if ranq else None,
            "bonus_save": False if ranq else None, "bonus_trophies": 0 if ranq else None, "global_match_result": m.vencedor, "heroes": her,
            "league_change": mudou, "league_id": None, "league_used": None, "opponent_medal_change": None, "pid": None, "placement_result": None,
            "pvp_trophies": None, "selection_result": None, "trophies_delta": delta, "user_match_result": 1 if ganhou else 2}
    if ranq: posicoes(b)


def p_match_result(p):
    m = p.partidas.por_id.get(p.c.get("match_id")) if isinstance(p.c.get("match_id"), str) else None
    if not m or p.pid not in m.pids: raise Erro(404, "partida desconhecida")
    if not m.acabou or m.vencedor is None: return {"result": -1, "msg": "Match result not ready"}
    with p.b.trava: aplicar(p.b, m)
    d, o = p.b.dados(p.pid), p.b.dados(m.pids[1 - m.pids.index(p.pid)])["user_stats"]
    return p.ok({"in_placement": m.tipo == "RANKED" and classificando(d), "match_result": m.saidas[p.pid], "opponent_league": o["league_id"], "opponent_rank": o["rank"],
                 "opponent_trophies": o["trophies"], "rematch_available": True,
                 "user_info": dict(publico(p.pid, d, True), recent_played=d["recent_played"])})


def p_match_cancel(p):
    p.partidas.cancelar(p.pid); return p.ok(msg="success")


ABERTOS = {"/auth/version": p_version, "/auth/get_pid": p_get_pid, "/auth/login": p_login, "/status/maintenance": lambda p: {"result": 0}}
COM_SESSAO = {
    "/match/find": p_match_find, "/match/poll": p_match_poll, "/match/cancel": p_match_cancel, "/match/get_match_result": p_match_result,
    "/season/info": lambda p: p.ok(temporada()), "/season/start": p_temporada_ini, "/season/end": p_temporada_fim,
    "/data/league": lambda p: p.ok(LIGAS), "/data/message": lambda p: p.ok(MENSAGENS), "/data/hero_level": lambda p: p.ok(NIVEIS),
    "/user/sync_client_data": p_sync, "/user/get_user": p_get_user, "/user/edit_profile": p_edit_profile,
    "/user/inspect": p_inspect, "/user/set_crossplay": p_crossplay, "/leaderboard/get_leaderboard": p_placar,
    "/platform/get_pids": p_get_pids, "/platform/get_platform_ids": lambda p: p.ok({}), "/analytics/add": lambda p: p.ok(),
    # Switch: o jogo so libera casual, ranqueada e salas se vier multiplayer_allowed (lido no codigo do jogo)
    "/platform/nintendo/token_check": lambda p: p.ok({"multiplayer_allowed": True}),
    # nao da pra confirmar compras aqui, entao so o jogo base: quem tem DLC continua sendo reconhecido pela propria loja
    "/platform/verify_dlc": lambda p: p.ok({"owned_list": [JOGO_BASE]}),
}
NWAY = {"/login": p_nway_login, "/signup": p_nway_cadastro}
PORTAS = {"conta": 25000, "nway": 7080, "arena": 26000}


class Atende(http.server.BaseHTTPRequestHandler):
    protocol_version, server_version, sys_version, timeout = "HTTP/1.1", "bftg", "", 60

    def log_message(self, *a): pass

    def responde(self, st, o):
        b = o if isinstance(o, bytes) else json.dumps(o, ensure_ascii=False).encode()
        self.send_response(st); self.send_header("Content-Type", "application/octet-stream" if b is o else "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def trata(self):
        cam = self.path.split("?")[0]; ip = self.client_address[0]
        try:
            n = self.headers.get("Content-Length") or "0"
            if not n.isdigit() or int(n) > MAX_CORPO or self.headers.get("Transfer-Encoding"):
                self.close_connection = True; raise Erro(413, "corpo invalido")
            bruto = self.rfile.read(int(n))
            try: corpo = json.loads(bruto) if bruto else {}
            except ValueError: raise Erro(400, "nao e JSON")
            if not isinstance(corpo, dict): raise Erro(400, "nao e objeto")
            host = (self.headers.get("Host") or "").split(":")[0]
            if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host): host = self.connection.getsockname()[0]
            p = Pedido(corpo, ip, self.server.publico or host, self.server.banco, self.server.partidas)
            if self.server.papel == "nway": f = NWAY.get(cam)
            elif cam.lstrip("/").startswith("spectator/"): c = "/" + cam.lstrip("/"); f = lambda p: assistir(p, c)
            else:
                girar(self.server.banco); f = ABERTOS.get(cam)
                if not f and cam in COM_SESSAO: p.sessao(); f = COM_SESSAO[cam]
            if not f:
                log(f"SEM RESPOSTA PRONTA: {self.command} {cam} campos={sorted(corpo)[:20]}"); raise Erro(404, "desconhecido")
            self.responde(200, f(p))
        except Erro as e:
            log(f"{e.status} {cam} de {ip}: {e}"); self.responde(e.status, {"result": -1})
        except (ConnectionError, TimeoutError): self.close_connection = True
        except Exception as e:
            log(f"ERRO {cam}: {e!r}"); self.responde(500, {"result": -1})

    do_GET = do_POST = trata


class Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True
    def handle_error(self, r, a): log(f"conexao de {a[0]} caiu")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--bind", default="0.0.0.0"); a.add_argument("--banco", default=os.path.join(AQUI, "contas.db"))
    a.add_argument("--porta-conta", type=int, default=25000); a.add_argument("--porta-nway", type=int, default=7080)
    a.add_argument("--porta-arena", type=int, default=26000)
    a.add_argument("--publico", default="", help="endereco a anunciar (vazio = o mesmo que o jogo usou)")
    a.add_argument("--inicio", type=int, default=INICIO, help="quando comeca a nossa temporada 1 (epoch); serve para testar a virada antes da hora")
    a = a.parse_args(); globals()["INICIO"] = a.inicio; PORTAS.update(conta=a.porta_conta, nway=a.porta_nway, arena=a.porta_arena); b = Banco(a.banco)
    partidas = arena_bftg.Partidas(); partidas.ligar(a.bind, a.porta_arena); girar(b); posicoes(b)
    for papel in ("conta", "nway"):
        porta = PORTAS[papel]
        s = Servidor((a.bind, porta), Atende); s.papel, s.banco, s.publico, s.partidas = papel, b, a.publico, partidas
        threading.Thread(target=s.serve_forever, daemon=True).start(); log(f"{papel}: {a.bind}:{porta}")
    threading.Event().wait()


if __name__ == "__main__":
    try: main()
    except KeyboardInterrupt: pass
