#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Proxy de captura do backend da nWay (Power Rangers: Battle for the Grid).

O jogo (PS4 com PSN real) resolve os hosts da nWay pelo nosso DNS -> este PC.
Este proxy escuta as portas da nWay, repassa pros servidores REAIS da nWay e
GRAVA tudo. As portas de lobby/mensagens (8190/8090) sao TCP com JSON em TEXTO,
entao a gente le o protocolo direto. A 7080 e TLS: a gente so repassa os bytes
(o PS4 fala TLS fim-a-fim com a nWay real -> cert valido -> conecta), gravando
em bruto (cifrado) por garantia.

PRAZO: o backend da nWay FECHA 31/12/2026. Capturar antes disso.

Como o PC usa 8.8.8.8 (nao o nosso DNS), resolvemos o IP real aqui mesmo, sem loop.

Uso:  python -X utf8 -u capture_proxy.py --bind 0.0.0.0 --out capturas
Depois: DNS do PS4 = IP deste PC, e os hosts lobby/message.nwayplay.io caem aqui.
"""
import asyncio, struct, json, os, socket, argparse, itertools
from datetime import datetime

LOBBY_HOST = "lobby.nwayplay.io"      # mesmo IP de message/api.nwayplay.io
FALLBACK_IP = "3.224.232.209"         # IP real visto em 28/12/2026 (fallback)
MAX_FRAME = 1 << 20

# porta local -> (rotulo, eh_tls)
PORTS = {8190: ("lobby", False), 8090: ("message", False), 7080: ("tls-login", True)}

_logfh = None

def ts():
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]

def log(msg):
    print(msg, flush=True)
    if _logfh:
        _logfh.write(msg + "\n"); _logfh.flush()

def real_ip():
    """IP real da nWay. O PC usa DNS publico (8.8.8.8), nao o nosso, entao nao ha loop."""
    try:
        ip = socket.gethostbyname(LOBBY_HOST)
        # se por acaso resolveu pro proprio redirect, usa o fallback
        if ip.startswith("192.168.") or ip.startswith("127."):
            return FALLBACK_IP
        return ip
    except Exception:
        return FALLBACK_IP

def extrair_frames(buf):
    """Framing da nWay: 8 bytes LE (tamanho total, inclui o cabecalho) + JSON UTF-8.
    Retorna (lista de (raw, obj|None), resto). Para no primeiro tamanho implausivel."""
    out = []
    while len(buf) >= 8:
        n = struct.unpack("<Q", buf[:8])[0]
        if n < 8 or n > MAX_FRAME:
            break
        if len(buf) < n:
            break
        payload = buf[8:n]
        try:
            obj = json.loads(payload.decode("utf-8"))
        except Exception:
            obj = None
        out.append((buf[:n], obj))
        buf = buf[n:]
    return out, buf

_counter = itertools.count(1)

async def _pump(reader, writer, on_data):
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            on_data(data)
            writer.write(data)
            await writer.drain()
    except Exception:
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass

async def handle(client_reader, client_writer, port, label, tls, up_ip, outdir):
    sid = next(_counter)
    peer = client_writer.get_extra_info("peername")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = os.path.join(outdir, f"{stamp}_{label}_{port}_{sid}")
    log(f"[{ts()}] ABRE  {label}:{port} sid={sid} de {peer} -> {up_ip}:{port}")
    try:
        up_reader, up_writer = await asyncio.open_connection(up_ip, port)
    except Exception as e:
        log(f"[{ts()}] ERRO upstream {up_ip}:{port}: {e}")
        try: client_writer.close()
        except Exception: pass
        return

    fh = {"c2s": open(base + "_c2s.bin", "wb"), "s2c": open(base + "_s2c.bin", "wb")}
    buf = {"c2s": b"", "s2c": b""}
    tot = {"c2s": 0, "s2c": 0}

    def make_on(direction):
        arrow = "C->S" if direction == "c2s" else "S->C"
        def on_data(data):
            fh[direction].write(data); fh[direction].flush()
            tot[direction] += len(data)
            if not tls:
                buf[direction] += data
                frames, buf[direction] = extrair_frames(buf[direction])
                for raw, obj in frames:
                    if obj is not None:
                        path = obj.get("path", "")
                        code = obj.get("code", "")
                        extra = f" path={path!r}" if path else ""
                        extra += f" code={code}" if code != "" else ""
                        log(f"[{ts()}] {label}:{port} {arrow} sid={sid}{extra}  {json.dumps(obj, ensure_ascii=False)}")
                    else:
                        log(f"[{ts()}] {label}:{port} {arrow} sid={sid}  <quadro {len(raw)}B nao-JSON>")
        return on_data

    try:
        await asyncio.gather(
            _pump(client_reader, up_writer, make_on("c2s")),
            _pump(up_reader, client_writer, make_on("s2c")),
        )
    finally:
        for f in fh.values():
            try: f.close()
            except Exception: pass
        log(f"[{ts()}] FECHA {label}:{port} sid={sid}  C->S={tot['c2s']}B S->C={tot['s2c']}B  (raw: {os.path.basename(base)}_*.bin)")

async def main():
    global _logfh
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--out", default="capturas")
    ap.add_argument("--upstream", default="", help="IP real da nWay (vazio = resolve sozinho)")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    _logfh = open(os.path.join(args.out, "captura.log"), "a", encoding="utf-8")

    up_ip = args.upstream or real_ip()
    log(f"[{ts()}] === proxy de captura nWay/BFTG ===  upstream real = {up_ip}")
    log(f"[{ts()}] gravando em: {os.path.abspath(args.out)}")

    servers = []
    for port, (label, tls) in PORTS.items():
        try:
            srv = await asyncio.start_server(
                lambda r, w, p=port, l=label, t=tls: handle(r, w, p, l, t, up_ip, args.out),
                args.bind, port)
            servers.append(srv)
            log(f"[{ts()}] escutando {args.bind}:{port} ({label}{', TLS relay' if tls else ', JSON'}) -> {up_ip}:{port}")
        except Exception as e:
            log(f"[{ts()}] ERRO ao escutar {port}: {e}")

    if not servers:
        log("nenhuma porta subiu; saindo."); return
    await asyncio.gather(*(s.serve_forever() for s in servers))

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
