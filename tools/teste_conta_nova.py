#!/usr/bin/env python3
"""Sobe os dois servidores em portas de teste e leva duas contas novas do login ate dentro da mesma sala. Uso: teste_conta_nova.py"""
import asyncio, json, os, struct, subprocess, sys, tempfile, time, urllib.request
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); erros = 0


def confere(nome, bom):
    global erros; erros += not bom; print("OK  " if bom else "FALHOU", nome)


def pede(porta, cam, d):
    q = urllib.request.Request(f"http://127.0.0.1:{porta}{cam}", json.dumps(d).encode(), {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(q, timeout=5).read())


def nova(i, nome, m="psn"):
    n = pede(25001, "/auth/get_pid", {"channel": m, "channel_id": str(i)})["data"]
    l = pede(25001, "/auth/login", {"pid": n["pid"], "login_key": n["login_key"], "device_id": f"dev{i}", "market": m})["data"]
    if m == "nsa":
        k = pede(25001, "/platform/nintendo/token_check", {"pid": n["pid"], "access_token": l["access_token"], "channel": m, "channel_id": str(i), "params": {"token": "x"}})
        confere("Switch liberado para o online", k.get("result") == 0 and k["data"].get("multiplayer_allowed") is True)
    return pede(7081, "/signup", {"gameTitle": "BFTG", "gameAccessToken": l["access_token"], "platformTag": nome, "deviceId": f"dev{i}"})


async def envia(w, o): b = json.dumps(o).encode(); w.write(struct.pack("<Q", 8 + len(b)) + b); await w.drain()


async def le(r):
    n = struct.unpack("<Q", await asyncio.wait_for(r.readexactly(8), 5))[0]; return json.loads(await r.readexactly(n - 8))


async def entra(c):
    r = []
    for porta in (18191, 18091):
        rd, w = await asyncio.open_connection("127.0.0.1", porta)
        await envia(w, {"pid": c["pid"], "accessToken": c["accessToken"], "deviceId": "d", "path": "/authenticate", "counter": 0}); r += [rd, w, await le(rd)]
    return r


async def main():
    x, y = nova(1, "Um"), nova(2, "Dois", "nsa"); a, b = await entra(x), await entra(y)
    confere("contas novas entram nas salas e nas mensagens", all(q[k].get("connected") and q[k]["account"]["pid"] == c["pid"] for q, c in ((a, x), (b, y)) for k in (2, 5)))
    await envia(a[1], {"lobbyName": "S", "hostDisplayName": "Um", "maxPlayers": 8, "numOfMatches": 4, "playerData": "a", "path": "/lobby/create", "counter": 2,
                       "settings": [{"name": "publicSlots", "type": 1, "value": 7}, {"name": "hasPassword", "type": 1, "value": 0}]})
    sala = (await le(a[0]))["lobbyData"]["lobbyId"]; confere("cria sala", bool(sala))
    await envia(b[1], {"searchClauses": {}, "page": 0, "pageSize": 30, "path": "/lobby/search", "counter": 1})
    confere("a outra ve a sala", any(l["lobbyId"] == sala for l in (await le(b[0]))["lobbyList"]))
    await envia(b[1], {"lobbyId": sala, "playerData": "b", "path": "/lobby/join", "counter": 2}); confere("a outra entra: 2 na sala", len((await le(b[0]))["lobbyPlayers"]) == 2)


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    py = [sys.executable, "-X", "utf8", "-u"]; q = subprocess.DEVNULL
    p = [subprocess.Popen(py + [os.path.join(R, "login_bftg.py"), "--bind", "127.0.0.1", "--porta-conta", "25001", "--porta-nway", "7081", "--porta-arena", "26001", "--banco", os.path.join(t, "c.db")], stdout=q),
         subprocess.Popen(py + [os.path.join(R, "server_bftg.py"), "--bind", "127.0.0.1", "--lobby-port", "18191", "--msg-port", "18091"], stdout=q)]
    try: time.sleep(2); asyncio.run(main())
    finally:
        for z in p: z.kill(); z.wait()
print("\nTUDO OK" if not erros else f"\n{erros} FALHA(S)"); sys.exit(bool(erros))
