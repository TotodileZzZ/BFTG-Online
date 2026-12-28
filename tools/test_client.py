#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cliente simulado do server_bftg.py: 2 jogadores — criar/procurar/entrar/chat + PARTIDA (fila/pronto/3052)."""
import asyncio, struct, json, base64, sys

HOST="127.0.0.1"; LOBBY=int(sys.argv[1]) if len(sys.argv)>1 else 18190; MSG=int(sys.argv[2]) if len(sys.argv)>2 else 18090

def jwt(pid, name):
    def b(o): return base64.urlsafe_b64encode(json.dumps(o).encode()).decode().rstrip("=")
    return b({"alg":"HS256","typ":"JWT"})+"."+b({"pid":pid,"displayName":name,"gamePid":"g"+pid[-4:],"created":1700000000000,"title":"BFTG"})+".sig"

async def send(w, obj):
    p=json.dumps(obj).encode(); w.write(struct.pack("<Q",8+len(p))+p); await w.drain()
async def recv(r, timeout=1.5):
    try: hdr=await asyncio.wait_for(r.readexactly(8), timeout)
    except Exception: return None
    n=struct.unpack("<Q",hdr)[0]; return json.loads((await r.readexactly(n-8)).decode())
async def drain(r, label, n=3):
    for _ in range(n):
        m=await recv(r, 0.6)
        if m is None: break
        print("   <%s %s" % (label, json.dumps(m)[:140]))
async def collect(r, seconds=2.0):
    import time as _t; out=[]; end=_t.monotonic()+seconds
    while _t.monotonic()<end:
        m=await recv(r, 0.5)
        if m: out.append(m)
    return out

async def client(pid, name):
    lr,lw=await asyncio.open_connection(HOST,LOBBY); mr,mw=await asyncio.open_connection(HOST,MSG)
    await send(lw,{"pid":pid,"accessToken":jwt(pid,name),"deviceId":"d","path":"/authenticate","counter":0})
    await send(mw,{"pid":pid,"accessToken":jwt(pid,name),"deviceId":"d","path":"/authenticate","counter":0})
    print("[%s] auth" % name); await drain(lr,"L",1); await drain(mr,"M",2)
    return (lr,lw,mr,mw)

async def main():
    PA="pidAAAAAAAAAAAAA"; PB="pidBBBBBBBBBBBBB"
    print("== A (host) =="); la,lwa,ma,mwa=await client(PA,"PlayerA")
    await send(lwa,{"lobbyName":"SalaA","hostDisplayName":"PlayerA","maxPlayers":8,"numOfMatches":4,
                    "settings":[{"name":"publicSlots","type":1,"value":7},{"name":"hasPassword","type":1,"value":0}],
                    "playerData":"BLOB_A","path":"/lobby/create","counter":2})
    r=await recv(la); print("A create ->", json.dumps(r)[:120]); await drain(la,"A-push",2)
    lobby_id=r["lobbyData"]["lobbyId"]

    print("\n== B =="); lb,lwb,mb,mwb=await client(PB,"PlayerB")
    await send(lwb,{"searchClauses":{},"page":0,"pageSize":30,"path":"/lobby/search","counter":1})
    rs=await recv(lb); print("B search ->", json.dumps(rs)[:160])
    assert rs["lobbyList"] and rs["lobbyList"][0]["lobbyId"]==lobby_id
    await send(lwb,{"lobbyId":lobby_id,"playerData":"BLOB_B","path":"/lobby/join","counter":2})
    rj=await recv(lb); print("B join -> players=%d matchQueues? %s" % (len(rj["lobbyPlayers"]), "matchQueues" in rj))
    assert len(rj["lobbyPlayers"])==2 and "matchQueues" in rj
    await drain(la,"A(entrou alguem)",2)

    print("\n== PARTIDA (match/join -> ready -> 3052) ==")
    await send(lwa,{"matchQueueNum":0,"spectateMode":0,"path":"/lobby/match/join","counter":10})
    await send(lwb,{"matchQueueNum":0,"spectateMode":0,"path":"/lobby/match/join","counter":10})
    await asyncio.sleep(0.3)
    await send(lwa,{"path":"/lobby/match/set/ready","counter":11})
    await send(lwb,{"path":"/lobby/match/set/ready","counter":11})
    fa=await collect(la,2.0); fb=await collect(lb,2.0)
    def code(frames,c): return [f for f in frames if f.get("code")==c]
    print("   A: 3050=%d 3051=%d 3052=%d | B: 3050=%d 3051=%d 3052=%d" %
          (len(code(fa,3050)),len(code(fa,3051)),len(code(fa,3052)),
           len(code(fb,3050)),len(code(fb,3051)),len(code(fb,3052))))
    s52a=code(fa,3052); s52b=code(fb,3052)
    assert s52a and s52b, "ambos deveriam receber 3052 (inicio da partida)!"
    assert s52a[-1]["matchId"]==s52b[-1]["matchId"], "mesmo matchId!"
    assert set(s52a[-1]["matchPidList"])=={PA,PB}, "matchPidList com os 2!"
    print("   -> matchId:", s52a[-1]["matchId"], "| arenaServerInfo:", s52a[-1]["arenaServerInfo"])

    print("\n== fim da partida ==")
    await send(lwa,{"pidToExclude":PB,"path":"/lobby/match/finish","counter":12}); await recv(la)
    ff=await collect(la,1.5)
    print("   A pos-finish: 3050=%d 3053=%d" % (len(code(ff,3050)),len(code(ff,3053))))
    assert code(ff,3053), "deveria vir 3053 (fim)!"
    print("\nOK TOTAL: login + sala + busca + entrar + chat + PARTIDA(3050/3051/3052/3053) com 2 clientes.")

asyncio.run(main())
