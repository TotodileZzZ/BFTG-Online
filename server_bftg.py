#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Servidor de fãs do Power Rangers: Battle for the Grid (backend nWay).

Cuida das SALAS: presença, criar/procurar/entrar/sair, chat e o aviso de início da
luta (3052). O login, a fila, a ranqueada e a arena ficam no login_bftg.py, que deve
rodar junto: é ele que diz ao jogo o endereço deste servidor.

Protocolo (lobby 8190 e mensagens 8090): TCP com quadros de 8 bytes LE (tamanho
TOTAL, inclui o cabeçalho) + JSON UTF-8 compacto. Pedido tem `path`+`counter`;
resposta ecoa os dois + `result`/`error`/`maintenance`. Notificações do servidor
vêm com `path:"cmd"` + `code` (1020 conta, 1030 amigo/presença, 1031 msg de sala,
3006 qualidade). O 1º quadro de cada conexão é `/authenticate` (pid+accessToken);
aceitamos qualquer token e lemos pid/nome do próprio JWT (sem validar assinatura).

Uso:  python -X utf8 -u server_bftg.py [--lobby-port 8190] [--msg-port 8090]
"""
import asyncio, struct, json, base64, time, argparse, uuid
from datetime import datetime

# ---- regiões de ping (cqchecker). Por ora os IPs reais capturados da AWS;
#      trocar por um ping nosso quando formos 100% self-host. ----
CHECKER_LIST = {"EU": "3.124.81.159", "AN": "3.230.22.131", "NA": "3.230.22.131",
                "SA": "18.229.206.35", "AS": "13.239.162.169", "OC": "13.239.162.169",
                "AF": "3.124.81.159"}

def ts_ms():
    return int(time.time() * 1000)

def log(*a):
    print(datetime.now().strftime("%H:%M:%S.%f")[:-3], *a, flush=True)

def jwt_payload(token):
    """Decodifica o meio do JWT (sem validar). Devolve dict ou {}."""
    try:
        p = token.split(".")[1]
        p += "=" * (-len(p) % 4)
        return json.loads(base64.urlsafe_b64decode(p).decode("utf-8", "replace"))
    except Exception:
        return {}

# ---- estado global ----
PLAYERS = {}   # pid -> Player
LOBBIES = {}   # lobbyId -> Lobby
VERBOSE = False # loga todo frame C->S (menos ping/cqstatus); liga só p/ investigar

class Player:
    def __init__(self, pid, display, gamepid, created):
        self.pid = pid
        self.display = display
        self.gamepid = gamepid
        self.created = created or ts_ms()
        self.presence = 2          # 2 = online
        self.cqstatus = {}
        self.conns = {}            # "lobby"/"msg" -> Conn
        self.lobby_id = None
        self.player_data = ""      # blob .NET do /lobby/create (p/ reusar no join)

class Lobby:
    def __init__(self, host, req):
        self.id = "l-%s-%d" % (host.pid, ts_ms())
        self.host = host.pid
        self.name = req.get("lobbyName", "Unnamed")
        self.host_display = req.get("hostDisplayName", host.display)
        self.max_players = req.get("maxPlayers", 8)
        self.private_slots = req.get("privateSlots", 0)
        self.num_matches = req.get("numOfMatches", 4)
        self.settings = req.get("settings", [])
        self.is_private = bool(req.get("privateSlots", 0)) or any(
            s.get("name") == "hasPassword" and s.get("value") for s in self.settings)
        self.created = ts_ms()
        self.members = []          # lista de pid na ordem dos slots
        self.player_blob = {}      # pid -> playerData
        # filas de partida: {num: {"0":[{pid,ready,spectateMode}], "1":[]}}  (num = 0..numOfMatches-1)
        self.queues = {n: {"0": [], "1": []} for n in range(self.num_matches)}
        self.lutas = {}            # num da fila -> (pids que estão lutando, quando começou)

    def add(self, player, blob):
        if player.pid not in self.members:
            self.members.append(player.pid)
        self.player_blob[player.pid] = blob
        player.lobby_id = self.id

    def remove(self, pid):
        if pid in self.members:
            self.members.remove(pid)
        self.player_blob.pop(pid, None)

    def data(self):
        return {
            "lobbyId": self.id, "hostPid": self.host, "hostDisplayName": self.host_display,
            "lobbyName": self.name, "maxPlayers": self.max_players, "isPrivate": self.is_private,
            "privateSlots": self.private_slots, "numOfMatches": self.num_matches,
            "created": self.created, "settings": self.settings, "region": "NA",
            "useAllocator": False, "minConnectionQuality": 0,
        }

    def players_map(self):
        out = {}
        for slot, pid in enumerate(self.members):
            p = PLAYERS.get(pid)
            out[str(slot)] = {
                "pid": pid, "slot": slot,
                "gamePid": p.gamepid if p else "",
                "displayName": p.display if p else pid,
                "playerData": self.player_blob.get(pid, ""),
                "invitedBy": "", "joinedAt": ts_ms(),
            }
        return out

    def queues_json(self, only=None):
        src = self.queues if only is None else {only: self.queues.get(only, {"0": [], "1": []})}
        return {str(n): {sub: list(lst) for sub, lst in subs.items()} for n, subs in src.items()}

    def find_entry(self, pid):
        for n, subs in self.queues.items():
            for sub, lst in subs.items():
                for e in lst:
                    if e["pid"] == pid:
                        return n, sub, e
        return None

    def search_entry(self):
        return {"playerCnt": len(self.members), "invitedPlayerCnt": 0, **self.data()}

    def player_entry(self, pid):
        """Dados de UM jogador (p/ o push 3000 'entrou')."""
        slot = self.members.index(pid) if pid in self.members else 0
        p = PLAYERS.get(pid)
        return {"pid": pid, "slot": slot,
                "gamePid": p.gamepid if p else "",
                "displayName": p.display if p else pid,
                "playerData": self.player_blob.get(pid, ""),
                "invitedBy": "", "joinedAt": ts_ms()}

# ---- conexão ----
class Conn:
    def __init__(self, reader, writer, kind):
        self.r = reader
        self.w = writer
        self.kind = kind        # "lobby" (8190) ou "msg" (8090)
        self.player = None

    async def send(self, obj):
        payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.w.write(struct.pack("<Q", 8 + len(payload)) + payload)
        await self.w.drain()

    async def cmd(self, code, **fields):
        """Notificação do servidor (path 'cmd' + code)."""
        o = dict(fields); o["path"] = "cmd"; o["code"] = code
        await self.send(o)

def ok(req, **fields):
    """Resposta padrão: ecoa path+counter + result 0."""
    o = dict(fields)
    o["path"] = req.get("path", "")
    o["counter"] = req.get("counter", 0)
    o["result"] = 0
    o["error"] = {"num": 0, "text": ""}
    o["maintenance"] = None
    return o

def account_of(p):
    return {"pid": p.pid, "presence": p.presence, "ban": 0, "verified": False,
            "displayName": p.display, "created": p.created, "intro": ""}

async def push_to(target_pid, kind, code, **fields):
    p = PLAYERS.get(target_pid)
    if p and kind in p.conns:
        try: await p.conns[kind].cmd(code, **fields)
        except Exception: pass

# ---- handlers ----
async def h_authenticate(conn, req):
    pid = req.get("pid", "")
    jwt = jwt_payload(req.get("accessToken", ""))
    display = jwt.get("displayName") or pid
    gamepid = jwt.get("gamePid", "")
    created = jwt.get("created") or ts_ms()
    p = PLAYERS.get(pid)
    if not p:
        p = Player(pid, display, gamepid, created)
        PLAYERS[pid] = p
    else:
        p.display, p.gamepid = display, gamepid
    p.conns[conn.kind] = conn
    conn.player = p
    log("AUTH %s (%s) em %s" % (display, pid[:8], conn.kind))
    # empurra a conta (1020) e, no canal de mensagens, a presença (1030)
    await conn.cmd(1020, account=account_of(p), connected=True)
    if conn.kind == "msg":
        await conn.cmd(1030, friend={"pid": "", "displayName": "", "presence": 0,
                                     "ts": 0, "state": 0, "lastRead": 0},
                       account=account_of(p), rr=False)
    return None  # /authenticate não tem eco de result

async def h_cqchecker(conn, req):
    return ok(req, checkerList=CHECKER_LIST)

async def h_friend_list(conn, req):
    return ok(req, friends=[], maxPage=200)

async def h_friend_invite(conn, req):
    return ok(req, inviteList=[])

async def h_match(conn, req):
    return ok(req, messages=None)

async def h_block_list(conn, req):
    return ok(req, users=[], maxPage=200)

async def h_invitation_list(conn, req):
    return ok(req, messages=None)

async def h_cqstatus(conn, req):
    if conn.player:
        conn.player.cqstatus = req.get("cqStatus", {})
    return ok(req)

async def h_presence(conn, req):
    p = conn.player
    pres = req.get("presence", 2)
    if p:
        p.presence = pres
        await push_to(p.pid, "msg", 1030,
                      friend={"pid": "", "displayName": "", "presence": 0, "ts": 0,
                              "state": 0, "lastRead": 0},
                      account=account_of(p), rr=False)
    return ok(req, presence=pres)

async def h_lobby_create(conn, req):
    p = conn.player
    await sai_da_sala(p)
    lob = Lobby(p, req)
    lob.add(p, req.get("playerData", ""))
    p.player_data = req.get("playerData", "")
    LOBBIES[lob.id] = lob
    log("CREATE lobby %s por %s" % (lob.id, p.display))
    # resposta PRIMEIRO (como na captura), depois os pushes
    await conn.send(ok(req, lobbyData=lob.data(), lobbyPlayers=lob.players_map()))
    await conn.cmd(1031, msg={"type": 3, "groupId": "", "senderName": p.display,
                              "from": p.pid, "to": lob.id,
                              "msg": "UIText_Lobby_System_JoinedRoom_01", "ts": ts_ms(),
                              "metadata": ""})
    await conn.cmd(3006, lobbyId=lob.id, pid=p.pid, quality=4)
    return None

async def h_lobby_search(conn, req):
    p = conn.player
    found = []
    for lob in LOBBIES.values():
        if lob.is_private:
            continue
        if lob.host == (p.pid if p else None):
            continue
        if len(lob.members) >= lob.max_players:
            continue
        found.append(lob.search_entry())
    return ok(req, lobbyList=found or None)

async def h_lobby_join(conn, req):
    p = conn.player
    lid = req.get("lobbyId") or req.get("lobbyID") or ""
    lob = LOBBIES.get(lid)
    if not lob:
        o = ok(req); o["result"] = 1
        o["error"] = {"num": 404, "text": "lobby not found"}
        return o
    if p.lobby_id != lob.id:
        await sai_da_sala(p)
    lob.add(p, req.get("playerData", p.player_data))
    log("JOIN %s -> %s" % (p.display, lid))
    # resposta ao que entrou PRIMEIRO (inclui as filas de partida)
    await conn.send(ok(req, lobbyData=lob.data(), lobbyPlayers=lob.players_map(),
                       matchQueues=lob.queues_json()))
    await conn.cmd(3006, lobbyId=lob.id, pid=p.pid, quality=4)
    # avisa os OUTROS membros (o host!) que entrou alguém: code 3000 com slot+dados.
    # (o chat "entrou na sala" vem depois, quando o cliente manda /lobby/message)
    entry = lob.player_entry(p.pid)
    for pid in lob.members:
        if pid == p.pid:
            continue
        await push_to(pid, "lobby", 3000, lobbyId=lob.id, lobbyPlayer=entry, connectionQuality=4)
    return None

async def h_set_playerdata(conn, req):
    """Jogador trocou time/personagens: guarda e avisa os outros (push 3003)."""
    p, lob = _cur_lobby(conn)
    pd = req.get("playerData", "")
    if p:
        p.player_data = pd
    if lob:
        lob.player_blob[p.pid] = pd
    await conn.send(ok(req))
    if lob:
        for pid in lob.members:
            if pid == p.pid:
                continue
            await push_to(pid, "lobby", 3003, lobbyId=lob.id, pid=p.pid, playerData=pd)
    return None

async def h_lobby_message(conn, req):
    p = conn.player
    lob = LOBBIES.get(p.lobby_id) if p else None
    full = {"type": 3, "groupId": "", "senderName": p.display if p else "",
            "from": p.pid if p else "", "to": p.lobby_id if p else "",
            "msg": req.get("msg", ""), "ts": ts_ms(), "metadata": req.get("metadata", "")}
    targets = lob.members if lob else ([p.pid] if p else [])
    for pid in targets:
        await push_to(pid, "lobby", 1031, msg=full)
    return None  # a "resposta" é o broadcast 1031

async def sai_da_sala(p):
    """Tira o jogador da sala e da fila de luta (saiu, caiu ou foi para outra sala) e avisa quem ficou."""
    lob = LOBBIES.get(p.lobby_id) if p.lobby_id else None
    p.lobby_id = None
    if not lob:
        return
    n = tira_da_fila(lob, p.pid)
    lob.remove(p.pid)
    if not lob.members:
        LOBBIES.pop(lob.id, None)
        return
    # A ORDEM importa (igual ao oficial): fila sem ele, novo host (3004) e só no fim "saiu" (3001). Com o 3001 antes,
    # o jogo procura o host antigo, que já não está na lista, e crasha.
    if n is not None:
        await lob_push(lob, 3050, lobbyId=lob.id, matchQueues=lob.queues_json(n))
    if lob.host == p.pid:
        lob.host = lob.members[0]
        await lob_push(lob, 3004, lobbyId=lob.id, hostPid=lob.host)
    await lob_push(lob, 3001, lobbyId=lob.id, pid=p.pid)
    if n is not None:
        await tenta_comecar(lob, n)

async def h_lobby_leave(conn, req):
    if conn.player:
        await sai_da_sala(conn.player)
    return ok(req)

async def lob_push(lob, code, **fields):
    """Empurra uma notificação (code) a todos os membros da sala, no canal lobby."""
    for pid in list(lob.members):
        await push_to(pid, "lobby", code, **fields)

def _cur_lobby(conn):
    p = conn.player
    return (p, LOBBIES.get(p.lobby_id) if p and p.lobby_id else None)

# Fila de luta: só os DOIS PRIMEIROS lutam (GetUsersForMatch no jogo); os outros esperam a vez. No fim, quem perdeu manda
# /lobby/match/finish com o próprio pid em pidToExclude e vai para o fim da fila; quem ganhou fica.
def fim_da_luta(lob, n):
    if lob.lutas.pop(n, None):
        for e in lob.queues[n]["0"]:
            e["ready"] = False

def tira_da_fila(lob, pid):
    ent = lob.find_entry(pid)
    if not ent:
        return None
    n, sub, e = ent
    lob.queues[n][sub].remove(e)
    if pid in lob.lutas.get(n, ((), 0))[0]:
        fim_da_luta(lob, n)
    return n

async def tenta_comecar(lob, n):
    dois = lob.queues[n]["0"][:2]
    if n in lob.lutas or len(dois) < 2 or not all(x["ready"] for x in dois):
        return
    mid = "BFTG@0:" + str(uuid.uuid4())
    pids = [x["pid"] for x in dois]
    lob.lutas[n] = (pids, time.monotonic())
    log("MATCH START %s fila %d pids=%s" % (mid, n, pids))
    # arenaServerInfo VAZIO, como no oficial: a arena vem depois, pelo login_bftg.py
    await lob_push(lob, 3052, lobbyId=lob.id, matchId=mid, matchPidList=pids,
                   matchQueueNum=n, arenaServerInfo={})

async def h_match_join(conn, req):
    """Entra na fila; se já estava em uma (/leaveAndJoin também cai aqui), vai para o fim."""
    p, lob = _cur_lobby(conn)
    if not lob:
        o = ok(req); o["result"] = 1; o["error"] = {"num": 404, "text": "no lobby"}; return o
    qn = int(req.get("matchQueueNum", 0)); sm = int(req.get("spectateMode", 0))
    velha = tira_da_fila(lob, p.pid)
    lob.queues.setdefault(qn, {"0": [], "1": []})
    lob.queues[qn]["0"].append({"pid": p.pid, "ready": False, "spectateMode": sm})
    log("MATCH/JOIN %s fila %d" % (p.display, qn))
    await conn.send(ok(req))
    for n in sorted({qn, qn if velha is None else velha}):
        await lob_push(lob, 3050, lobbyId=lob.id, matchQueues=lob.queues_json(n))
        await tenta_comecar(lob, n)
    return None

async def h_match_ready(conn, req):
    p, lob = _cur_lobby(conn)
    if not lob:
        return ok(req)
    await conn.send(ok(req))
    ent = lob.find_entry(p.pid)
    if not ent:
        return None
    n, sub, e = ent
    # "pronto" de quem estava lutando há um tempo: a luta acabou sem ninguém mandar o /finish
    pids, desde = lob.lutas.get(n, ((), 0))
    if p.pid in pids and time.monotonic() - desde > 15:
        fim_da_luta(lob, n)
        await lob_push(lob, 3050, lobbyId=lob.id, matchQueues=lob.queues_json(n))
    e["ready"] = True
    await lob_push(lob, 3051, lobbyId=lob.id, pid=p.pid, ready=True)
    await tenta_comecar(lob, n)
    return None

async def h_match_cancel_ready(conn, req):
    p, lob = _cur_lobby(conn)
    await conn.send(ok(req))
    ent = lob.find_entry(p.pid) if lob else None
    if not ent:
        return None
    n, sub, e = ent
    if p.pid in lob.lutas.get(n, ((), 0))[0]:      # o jogo cancela sozinho quando a luta não consegue abrir
        lob.lutas.pop(n)
    e["ready"] = False
    log("MATCH/CANCELA PRONTO %s" % p.display)
    await lob_push(lob, 3051, lobbyId=lob.id, pid=p.pid, ready=False)
    return None

async def h_match_spectate(conn, req):
    p, lob = _cur_lobby(conn)
    await conn.send(ok(req))
    ent = lob.find_entry(p.pid) if lob else None
    if ent:
        ent[2]["spectateMode"] = int(req.get("spectateMode", 0))
        await lob_push(lob, 3050, lobbyId=lob.id, matchQueues=lob.queues_json(ent[0]))
    return None

async def h_match_finish(conn, req):
    p, lob = _cur_lobby(conn)
    if not lob:
        return ok(req)
    await conn.send(ok(req))
    ent = lob.find_entry(p.pid)
    if not ent:
        return None
    n = ent[0]; lst = lob.queues[n]["0"]
    pids = list(lob.lutas[n][0]) if n in lob.lutas else [x["pid"] for x in lst[:2]]
    if p.pid not in pids:
        return None
    lob.lutas.pop(n, None)
    for e in lst:
        e["ready"] = False
    # sem ninguém esperando, o oficial deixava a ordem como estava
    sai = next((e for e in lst[:2] if e["pid"] == req.get("pidToExclude")), None)
    if sai and len(lst) > 2:
        lst.remove(sai); lst.append(sai)
    await lob_push(lob, 3050, lobbyId=lob.id, matchQueues=lob.queues_json(n))
    await lob_push(lob, 3053, lobbyId=lob.id, matchQueueNum=n, matchPidList=pids, matchData=None)
    return None

async def h_match_leave(conn, req):
    p, lob = _cur_lobby(conn)
    if not lob:
        return ok(req)
    n = tira_da_fila(lob, p.pid) or 0
    await conn.send(ok(req))
    await lob_push(lob, 3050, lobbyId=lob.id, matchQueues=lob.queues_json(n))
    await tenta_comecar(lob, n)
    return None

async def h_ping(conn, req):
    return None  # keepalive, sem resposta

HANDLERS = {
    "/authenticate": h_authenticate,
    "/lobby/get/cqchecker": h_cqchecker,
    "/friend/list": h_friend_list,
    "/friend/get/invite": h_friend_invite,
    "/match": h_match,
    "/block/list": h_block_list,
    "/lobby/invitation/list": h_invitation_list,
    "/lobby/set/cqstatus": h_cqstatus,
    "/user/presence/edit": h_presence,
    "/lobby/create": h_lobby_create,
    "/lobby/search": h_lobby_search,
    "/lobby/join": h_lobby_join,
    "/lobby/message": h_lobby_message,
    "/lobby/set/playerdata": h_set_playerdata,
    "/lobby/leave": h_lobby_leave,
    "/lobby/match/join": h_match_join,
    "/lobby/match/set/ready": h_match_ready,
    "/lobby/match/finish": h_match_finish,
    "/lobby/match/leave": h_match_leave,
    "/lobby/match/leaveAndJoin": h_match_join,
    "/lobby/match/cancel/ready": h_match_cancel_ready,
    "/lobby/match/set/spectate": h_match_spectate,
    "/ping": h_ping,
}

async def handle_conn(reader, writer, kind):
    conn = Conn(reader, writer, kind)
    peer = writer.get_extra_info("peername")
    log("conexão %s de %s" % (kind, peer))
    buf = b""
    authed = False
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            buf += data
            while len(buf) >= 8:
                n = struct.unpack("<Q", buf[:8])[0]
                if n < 8 or n > (1 << 20) or len(buf) < n:
                    break
                payload = buf[8:n]; buf = buf[n:]
                try:
                    req = json.loads(payload.decode("utf-8"))
                except Exception:
                    continue
                path = req.get("path", "")
                if VERBOSE and path not in ("/ping", "/lobby/set/cqstatus"):
                    log("  <= %s  %s" % (path, json.dumps(req, ensure_ascii=False)[:300]))
                if not authed and path != "/authenticate":
                    await conn.send({"path": "", "counter": 0, "result": 1,
                                     "error": {"num": 100, "text": "not authorized client."},
                                     "maintenance": None})
                    continue
                h = HANDLERS.get(path)
                if h is None:
                    log("  path sem handler: %s  %s" % (path, json.dumps(req)[:200]))
                    resp = ok(req)
                else:
                    resp = await h(conn, req)
                    if path == "/authenticate":
                        authed = True
                if resp is not None:
                    await conn.send(resp)
    except Exception as e:
        log("erro conn %s: %s" % (kind, e))
    finally:
        p = conn.player
        if p:
            if p.conns.get(kind) is conn:
                p.conns.pop(kind, None)
                if kind == "lobby":
                    await sai_da_sala(p)
            if not p.conns:
                PLAYERS.pop(p.pid, None)
        try: writer.close()
        except Exception: pass
        log("fechou %s de %s" % (kind, peer))

async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--lobby-port", type=int, default=8190)
    ap.add_argument("--msg-port", type=int, default=8090)
    args = ap.parse_args()
    s1 = await asyncio.start_server(lambda r, w: handle_conn(r, w, "lobby"), args.bind, args.lobby_port)
    s2 = await asyncio.start_server(lambda r, w: handle_conn(r, w, "msg"), args.bind, args.msg_port)
    log("=== servidor BFTG (fãs) no ar ===")
    log("lobby  %s:%d" % (args.bind, args.lobby_port))
    log("msg    %s:%d" % (args.bind, args.msg_port))
    log("(login, fila, ranqueada e arena ficam no login_bftg.py)")
    await asyncio.gather(s1.serve_forever(), s2.serve_forever())

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
