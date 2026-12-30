#!/usr/bin/env python3
"""Tres jogadores na mesma fila de luta de uma sala. Uso: teste_fila.py [server_bftg.py]"""
import asyncio, base64, json, os, struct, subprocess, sys, time
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); erros = 0
SRV = sys.argv[1] if len(sys.argv) > 1 else os.path.join(R, "server_bftg.py")


def confere(nome, bom, extra=""):
    global erros; erros += not bom; print("OK  " if bom else "FALHOU", nome, "" if bom else extra)


class J:
    async def liga(s, pid):
        s.pid, s.c, s.vistos = pid, 0, []; s.r, s.w = await asyncio.open_connection("127.0.0.1", 18191)
        tok = "x." + base64.urlsafe_b64encode(json.dumps({"displayName": pid, "gamePid": pid}).encode()).decode().rstrip("=") + ".x"
        await s.pede("/authenticate", pid=pid, accessToken=tok); return s
    async def pede(s, cam, **k):
        s.c += 1; b = json.dumps(dict(k, path=cam, counter=s.c)).encode(); s.w.write(struct.pack("<Q", 8 + len(b)) + b); await s.w.drain(); await s.ouve()
    async def ouve(s, t=.15):
        try:
            while True:
                n = struct.unpack("<Q", await asyncio.wait_for(s.r.readexactly(8), t))[0]; s.vistos.append(json.loads(await s.r.readexactly(n - 8)))
        except (asyncio.TimeoutError, asyncio.IncompleteReadError): pass
    def tira(s, code): r = [x for x in s.vistos if x.get("code") == code]; s.vistos = [x for x in s.vistos if x.get("code") != code]; return r


async def main():
    a, b, c = [await J().liga(x) for x in ("switch", "ps4", "ps5")]; T = (a, b, c)
    async def todos():
        for j in T: await j.ouve()
    async def comecou():
        await todos(); r = [j.tira(3052) for j in T]; return r[0][0]["matchPidList"] if r[0] and all(len(x) == 1 for x in r) else [len(x) for x in r]
    async def fila():
        await todos(); q = [j.tira(3050) for j in T]; return [e["pid"] for e in q[0][-1]["matchQueues"]["0"]["0"]] if q[0] else None
    await a.pede("/lobby/create", lobbyName="S", numOfMatches=4); sala = next(x for x in a.vistos if "lobbyData" in x)["lobbyData"]["lobbyId"]
    for j in (b, c): await j.pede("/lobby/join", lobbyId=sala)
    for j in T: await j.pede("/lobby/match/join", matchQueueNum=0, spectateMode=0)
    confere("fila na ordem de chegada", await fila() == ["switch", "ps4", "ps5"])
    await a.pede("/lobby/match/set/ready"); await b.ouve(); b.tira(3051); await a.pede("/lobby/match/cancel/ready"); await b.ouve(); r = b.tira(3051)
    confere("cancelar o pronto avisa os outros", bool(r) and r[-1]["ready"] is False and r[-1]["pid"] == "switch")
    await b.pede("/lobby/match/set/ready"); confere("um so pronto nao comeca", await comecou() == [0, 0, 0])
    await a.pede("/lobby/match/set/ready"); confere("os dois primeiros prontos: luta comeca com o terceiro esperando", await comecou() == ["switch", "ps4"])
    await c.pede("/lobby/match/set/ready"); confere("terceiro pronto nao comeca outra luta no meio", await comecou() == [0, 0, 0])
    await todos(); [j.tira(3050) for j in T]; await b.pede("/lobby/match/finish", pidToExclude="ps4"); confere("quem perdeu vai para o fim", await fila() == ["switch", "ps5", "ps4"])
    confere("aviso de fim com os dois que lutaram", [x["matchPidList"] for x in c.tira(3053)] == [["switch", "ps4"]])
    for j in (a, c): await j.pede("/lobby/match/set/ready")
    confere("proxima luta: vencedor contra quem esperava", await comecou() == ["switch", "ps5"])
    c.w.close(); T = (a, b); await asyncio.sleep(.2); confere("quem cai no meio da luta sai da fila", await fila() == ["switch", "ps4"])
    confere("e sai da sala", any(x["pid"] == "ps5" for x in a.tira(3001)))
    for j in (a, b): await j.pede("/lobby/match/set/ready")
    confere("os que ficaram lutam de novo", await comecou() == ["switch", "ps4"])
    await todos(); [j.tira(3050) for j in T]; await a.pede("/lobby/match/finish", pidToExclude="switch"); confere("so dois: a ordem nao muda (igual ao oficial)", await fila() == ["switch", "ps4"])
    await a.pede("/lobby/match/leaveAndJoin", matchQueueNum=0, spectateMode=0); confere("ir para o fim da fila", await fila() == ["ps4", "switch"])
    b.vistos.clear(); await a.pede("/lobby/leave"); await todos()
    confere("ordem dos avisos do oficial: fila, novo dono, saiu", [x["code"] for x in b.vistos if x.get("code") in (3001, 3004, 3050)] == [3050, 3004, 3001], str([(x["code"], x.get("pid") or x.get("hostPid")) for x in b.vistos if "code" in x]))
    confere("dono sai: o outro vira dono e a fila fica certa", [x["hostPid"] for x in b.tira(3004)] == ["ps4"] and [e["pid"] for e in b.tira(3050)[-1]["matchQueues"]["0"]["0"]] == ["ps4"])


p = subprocess.Popen([sys.executable, "-X", "utf8", "-u", SRV, "--bind", "127.0.0.1", "--lobby-port", "18191", "--msg-port", "18091"], stdout=subprocess.DEVNULL)
try: time.sleep(1.5); asyncio.run(main())
finally: p.kill(); p.wait()
print("\nTUDO OK" if not erros else f"\n{erros} FALHA(S)"); sys.exit(bool(erros))
