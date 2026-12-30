"""Fila + arena de fas do Power Rangers: BFTG (usado pelo login_bftg.py). Ver PROTOCOLO_ARENA.md.

Salas e ranqueada usam o mesmo caminho: /match/find -> /match/poll -> arena TCP -> /match/get_match_result.
A arena acerta o relogio, espera os dois carregarem, da a largada, repassa os golpes e decide quem venceu.
Sempre em TCP_RELAY (os golpes passam por aqui), que foi o modo gravado inteiro em 28/12/2026.
"""
import asyncio, random, struct, threading, time, uuid
from datetime import datetime

log = lambda *a: print(datetime.now().strftime("%H:%M:%S.%f")[:-3], *a, flush=True)
PALCOS = ("Arena_Harwood_County", "Arena_SPD_Base", "Arena_Command_Center")
ESPERA_FILA, SEM_POLL, ESPERA_ENTRAR, ESPERA_CARREGAR, PARTIDA_MAX, GUARDA = 180, 20, 40, 120, 3600, 900
ATRASO_GOLPE, LARGADA_MS = 4, 2000
FOLGA_ASSISTIR, FIM_ASSISTIR = 60, 4      # quadros de folga para golpe atrasado; segundos entre o resultado e o "acabou"


def tipo(nome):
    """Numero da mensagem = djb2 do nome, com sinal, em valor absoluto (confere com as 17 gravadas)."""
    h = 5381
    for c in nome: h = (h * 33 + ord(c)) & 0xFFFFFFFF
    return h if h < 1 << 31 else (1 << 32) - h


T = {n: tipo(n) for n in ("CA_Time AC_Time CA_Join AC_JoinOk AC_JoinFail CA_Ping AC_LatencyCheck CA_LatencyCheck AC_NetworkSelection "
     "AC_StartLoading CA_UpdateLoadingProgress AC_StartRound AC_Frame CCA_Action CA_Rollback CA_GameStats CA_RoundEnd AC_RoundEnd "
     "AC_OpponentAborted AC_CancelMatch CA_LeaveMatch CA_Select AC_Select CA_PostMatch AC_PostMatch CA_FinishPostMatch AC_FinishPostMatch").split()}
NOME = {v: k for k, v in T.items()}


def quadro(nome, corpo=b""):
    return struct.pack("<II", len(corpo) + 8, T[nome]) + corpo


def texto(b, i):
    n = struct.unpack_from("<H", b, i)[0]
    if i + 2 + n > len(b): raise ValueError("texto cortado")
    return b[i + 2:i + 2 + n].decode("utf-8", "replace"), i + 2 + n


def vidas(b):
    """CA_RoundEnd -> [(vida, vida maxima)] de cada lado."""
    r = []; n, i = struct.unpack_from("<H", b)[0], 2
    if n != 2: raise ValueError("esperava 2 jogadores")
    for _ in range(n):
        s = []
        for _ in range(2):
            k = struct.unpack_from("<H", b, i)[0]; s.append(sum(struct.unpack_from(f"<{k}I", b, i + 2))); i += 2 + 4 * k
        k = struct.unpack_from("<H", b, i)[0]; i += 2
        for _ in range(k): _, i = texto(b, i); i += 4      # estatisticas: nome + u32
        r.append(tuple(s))
    return r


class Partida:
    def __init__(self, a, b, tipo_, ajustes):
        self.id, self.num, self.tipo, self.ajustes = str(uuid.uuid4()), random.randrange(1, 1 << 16), tipo_, ajustes
        self.pids = [a["pid"], b["pid"]]; random.shuffle(self.pids)
        self.perfis = {x["pid"]: x["perfil"] for x in (a, b)}; self.times = {x["pid"]: x["time"] for x in (a, b)}
        self.palco, self.criada = random.choice(PALCOS), time.time()
        self.con, self.carregou, self.fins, self.saiu = {}, set(), {}, set()
        self.t0, self.acabou, self.vencedor, self.aplicada, self.saidas = None, None, None, False, {}
        self.semente, self.blocos, self.novos, self.seguro, self.abortou = 0, [], ([], []), 0, None

    # ---------- quem assiste (lido no codigo do jogo: SpectatorMatchConnection, SpectatorData, SpectatorSimulationHandler) ----------
    # O espectador recebe so os botoes e refaz a luta: cada bloco traz as MUDANCAS de botao dos dois lados e ate que quadro ja da para simular.
    def quadro_agora(self): return int((time.monotonic() - self.t0) * 60) if self.t0 else 0

    def golpe(self, lado, b):
        """CCA_Action: o botao vale ATRASO_GOLPE quadros depois do quadro enviado."""
        f, n = struct.unpack_from("<HH", b, 14)
        if not n: return
        f += (self.quadro_agora() - f + 32768) // 65536 * 65536 + ATRASO_GOLPE      # o quadro vem em 16 bits
        if f <= self.seguro: log(f"ASSISTIR {self.id[:8]}: golpe do quadro {f} chegou depois do {self.seguro}")
        self.novos[lado].append((f, struct.unpack_from("<I", b, 18)[0]))

    def fecha_bloco(self, ate):
        self.seguro = max(self.seguro, ate); b = struct.pack("<HH", 1, 2)       # 1 rodada, 2 jogadores
        for g in self.novos:
            b += struct.pack("<H", len(g)) + b"".join(struct.pack("<iI", *x) for x in g) + struct.pack("<i", self.seguro); g.clear()
        self.blocos.append(b + struct.pack("<Qii", self.semente, 0, self.seguro))

    def andamento(self):
        fim = self.acabou and (self.abortou is not None or time.time() - self.acabou > FIM_ASSISTIR)
        return {"is_finished": bool(fim), "user_status": [7 if self.abortou == i else 0 for i in (0, 1)],        # 7 = desistiu
                # a rodada 0 vai SEMPRE, mesmo antes da largada: com a lista vazia o jogo procura a rodada -1, da erro e trava no carregamento
                "rounds_info": [{"round": 0, "start_offset": 0, "end_offset": max(len(self.blocos) - 1, 0), "random_seed": self.semente,
                                 "result": self.vencedor if self.acabou else -1}]}

    def trecho(self, de, ate):
        b = self.blocos[max(de, 0):ate + 1]; return struct.pack("<H", len(b)) + b"".join(b)


class Partidas:
    def __init__(self):
        self.trava, self.fila, self.por_pid, self.por_id, self.ultimo = threading.RLock(), {}, {}, {}, {}

    # ---------- fila (chamado pelo HTTP) ----------
    def procurar(self, pid, corpo, perfil):
        mt = str(corpo.get("match_type") or "")[:16]; cod = corpo.get("join_code"); cod = cod[:128] if isinstance(cod, str) else None
        if mt == "LOBBY" and not cod: raise ValueError("sala sem codigo")
        eu = {"pid": pid, "tipo": mt, "codigo": cod, "revanche": bool(corpo.get("rematch")), "perfil": perfil,
              "time": corpo.get("team") or {}, "ajustes": corpo.get("match_settings") or {"format": 0, "time": 12000},
              "desde": time.time(), "poll": time.time()}
        with self.trava:
            self.limpar(); self.fila.pop(pid, None); self.por_pid.pop(pid, None)
            for o in sorted(self.fila.values(), key=lambda x: x["desde"]):
                if o["tipo"] != mt or o["codigo"] != cod or o["revanche"] != eu["revanche"]: continue
                if eu["revanche"] and (self.ultimo.get(pid) != o["pid"] or self.ultimo.get(o["pid"]) != pid): continue
                if not cod and o["ajustes"] != eu["ajustes"]: continue
                p = Partida(o, eu, mt, o["ajustes"]); del self.fila[o["pid"]]; self.por_id[p.id] = p
                for x, y in ((pid, o["pid"]), (o["pid"], pid)): self.por_pid[x] = p; self.ultimo[x] = y
                log(f"PARTIDA {p.id[:8]} {mt}: {p.pids[0][:3]}... x {p.pids[1][:3]}..."); return
            self.fila[pid] = eu; log(f"FILA {mt} {pid[:3]}... esperando ({len(self.fila)} na fila)")

    def achou(self, pid):
        with self.trava:
            if pid in self.fila: self.fila[pid]["poll"] = time.time()
            p = self.por_pid.get(pid); return p if p and not p.acabou else None

    def cancelar(self, pid):
        with self.trava: self.fila.pop(pid, None)

    def limpar(self):
        t = time.time()
        for k, x in list(self.fila.items()):
            if t - x["poll"] > SEM_POLL or t - x["desde"] > ESPERA_FILA + 5: del self.fila[k]
        for k, p in list(self.por_id.items()):
            if (p.acabou and t - p.acabou > GUARDA) or t - p.criada > PARTIDA_MAX + GUARDA:
                del self.por_id[k]
                for x in p.pids:
                    if self.por_pid.get(x) is p: del self.por_pid[x]

    # ---------- arena ----------
    def manda(self, p, dados, menos=None):
        for s, w in list(p.con.items()):
            if s != menos and not w.is_closing():
                if w.transport.get_write_buffer_size() > 1 << 20: w.close()
                else: w.write(dados)

    def fim(self, p, vencedor, motivo):
        if p.acabou: return
        if p.blocos: p.fecha_bloco(p.quadro_agora())        # o ultimo bloco sai junto com o resultado
        p.vencedor, p.acabou = vencedor, time.time()
        self.manda(p, quadro("AC_RoundEnd", struct.pack("<BI", 1, vencedor)))
        log(f"FIM {p.id[:8]}: venceu o lado {vencedor} ({motivo})")

    async def conduz(self, p):
        """Os dois entraram: mesma ordem da arena oficial, sem a tentativa de P2P."""
        await asyncio.sleep(0.2); self.manda(p, quadro("AC_LatencyCheck")); await asyncio.sleep(0.3)
        self.manda(p, quadro("AC_NetworkSelection", struct.pack("<II", 0, ATRASO_GOLPE))); self.manda(p, quadro("AC_StartLoading"))
        lim = time.time() + ESPERA_CARREGAR
        while len(p.carregou) < 2 and not p.acabou:
            if time.time() > lim: return self.fim(p, next(iter(p.carregou), 0), "o outro nao carregou")
            await asyncio.sleep(0.05)
        if p.acabou: return
        ms = int(time.time() * 1000); p.semente = random.getrandbits(31)
        self.manda(p, quadro("AC_StartRound", struct.pack("<IIQQ", 0, p.semente, ms, ms + LARGADA_MS)))
        log(f"LARGADA {p.id[:8]}"); await asyncio.sleep(LARGADA_MS / 1000); p.t0 = time.monotonic(); n = 0
        while not p.acabou and p.con:
            q = int((time.monotonic() - p.t0) * 1000); self.manda(p, quadro("AC_Frame", struct.pack("<QI", q, q * 60 // 1000))); n += 1
            if n % 3 == 0 and p.quadro_agora() > FOLGA_ASSISTIR: p.fecha_bloco(p.quadro_agora() - FOLGA_ASSISTIR)
            if p.fins and time.time() - min(x[0] for x in p.fins.values()) > 5: self.decide(p)
            if q > PARTIDA_MAX * 1000: self.fim(p, 0, "tempo maximo")
            await asyncio.sleep(max(0, p.t0 + n * 0.2 - time.monotonic()))

    def decide(self, p):
        v = [x[1] for x in p.fins.values()]
        if len(v) == 2 and v[0] != v[1]: log(f"AVISO {p.id[:8]}: os dois contaram vidas diferentes {v}")
        (a, am), (b, bm) = v[0]; a, b = a / max(am, 1), b / max(bm, 1)
        self.fim(p, 0 if a >= b else 1, f"vida {a:.0%} x {b:.0%}")

    async def trata(self, r, w):
        ip = w.get_extra_info("peername")[0]; p = lado = None
        w.get_extra_info("socket").setsockopt(6, 1, 1)
        try:
            while True:
                n, t = struct.unpack("<II", await asyncio.wait_for(r.readexactly(8), 60 if p else 20))
                if not 8 <= n <= 65536: raise ValueError(f"tamanho {n}")
                b = await asyncio.wait_for(r.readexactly(n - 8), 20); nome = NOME.get(t)
                if nome == "CA_Time": w.write(quadro("AC_Time", b[:8] + struct.pack("<Q", time.time_ns() // 1000)))
                elif nome == "CA_Join":
                    if p: raise ValueError("entrou duas vezes")
                    mid, i = texto(b, 0); pid, _ = texto(b, i); x = self.por_id.get(mid)
                    if not x or pid not in x.pids or x.acabou or x.t0: log(f"arena recusou {ip}: partida desconhecida"); w.close(); return
                    lado = x.pids.index(pid)
                    if lado in x.con: log(f"arena recusou {ip}: lado ja ocupado"); w.close(); return
                    p = x; p.con[lado] = w; log(f"ARENA {p.id[:8]}: lado {lado} entrou ({ip})")
                    w.write(quadro("AC_JoinOk", struct.pack("<IIII", lado, 0, p.num, 0)))
                    if len(p.con) == 2: p.tarefa = asyncio.create_task(self.conduz(p))
                    else: p.espera = asyncio.create_task(self.sozinho(p))
                elif not p: raise ValueError("falou antes de entrar")
                elif nome == "CCA_Action":
                    self.manda(p, quadro(nome, b), menos=lado)      # o golpe vai igual para o outro
                    if not p.acabou: p.golpe(lado, b)
                elif nome == "CA_UpdateLoadingProgress":
                    if struct.unpack("<I", b[:4])[0] >= 100: p.carregou.add(lado)
                elif nome == "CA_RoundEnd":
                    p.fins[lado] = (time.time(), vidas(b))
                    if len(p.fins) == 2 or len(p.con) < 2: self.decide(p)
                elif nome in ("CA_Select", "CA_PostMatch"): self.manda(p, quadro("AC" + nome[2:], b), menos=lado)
                elif nome == "CA_FinishPostMatch": self.manda(p, quadro("AC_FinishPostMatch", b), menos=lado)
                elif nome == "CA_LeaveMatch": break
                elif nome not in ("CA_Ping", "CA_LatencyCheck", "CA_Rollback", "CA_GameStats"): log(f"arena: mensagem {t:08x} nova, {len(b)} bytes: {b[:48].hex()}")
        except (asyncio.IncompleteReadError, ConnectionError, asyncio.TimeoutError, OSError): pass
        except (ValueError, struct.error) as e: log(f"arena derrubou {ip}: {e}")
        finally:
            if p and p.con.get(lado) is w:
                del p.con[lado]
                if not p.acabou:
                    log(f"ARENA {p.id[:8]}: lado {lado} saiu no meio")
                    if len(p.fins) and lado in p.fins: self.decide(p)
                    else: p.abortou = lado; self.manda(p, quadro("AC_OpponentAborted")); self.fim(p, 1 - lado, "o outro saiu")
            w.close()

    async def sozinho(self, p):
        await asyncio.sleep(ESPERA_ENTRAR)
        if len(p.con) < 2 and not p.acabou and not p.t0 and not hasattr(p, "tarefa"):
            log(f"ARENA {p.id[:8]}: o adversario nao entrou"); p.acabou = time.time(); p.aplicada = True
            for w in list(p.con.values()): w.close()

    def ligar(self, bind, porta):
        async def roda():
            async with await asyncio.start_server(self.trata, bind, porta, limit=1 << 17) as s:
                log(f"arena: {bind}:{porta}"); await s.serve_forever()
        threading.Thread(target=lambda: asyncio.run(roda()), daemon=True).start()
