#!/usr/bin/env python3
"""Grava o LOGIN HTTPS da nWay (que fecha em 31/12/2026).

O jogo pede o token em dois servidores HTTPS:
  prod.prcon.nwaygames.com:25000  (/auth/version, /auth/get_pid, /auth/login, ...)
  api.nwayplay.io:7080            (/login -> accessToken + domainList)
Este programa atende no lugar deles com um certificado proprio, repassa tudo ao
servidor real (conferindo o certificado de verdade) e grava pedido e resposta.

As gravacoes tem token e dados pessoais: ficam em capturas/ e NUNCA sobem pro GitHub.
"""
import argparse, datetime, http.client, http.server, json, os, re, socket, ssl, struct, threading, time

AQUI = os.path.dirname(os.path.abspath(__file__))
ALVOS = {25000: "prod.prcon.nwaygames.com", 7080: "api.nwayplay.io"}
SALTO = {"connection", "keep-alive", "proxy-connection", "transfer-encoding", "te", "trailer", "upgrade", "host", "content-length"}
# O jogo da Steam recusa certificado proprio. Com o VersionUrl trocado para
# http://127.0.0.1:25000 (tools/trocar_endereco.py) ele fala HTTP puro com este
# programa; aqui trocamos os enderecos da resposta para o resto vir por aqui tambem.
ENDERECO = re.compile(rb"https:(\\*/\\*/)([a-z0-9.-]+\.(?:nwaygames\.com|nwayplay\.io)):(25000|7080)")
IPS = {}
trava = threading.Lock()
seq = 0


def agora():
    return datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]


def log(m):
    with trava:
        print(f"{agora()} {m}", flush=True)


def trocar_enderecos(resp, eu="127.0.0.1"):
    def f(m):
        porta, host = int(m[3]), m[2].decode()
        if ALVOS[porta] != host:
            log(f"porta {porta} agora vai para {host}"); ALVOS[porta] = host; IPS[porta] = ip_real(host)
        return b"http:" + m[1] + eu.encode() + b":" + m[3]
    # as salas (8190/8090, sem TLS) passam pelo capture_proxy.py deste PC; no PS4 seguem direto para a nWay
    if eu == "127.0.0.1": resp = re.sub(rb'("host":\s*)"(?:message|lobby)\.nwayplay\.io"', rb'\1"127.0.0.1"', resp)
    return ENDERECO.sub(f, resp)


# ---------- arena (a sala da luta: TCP e UDP 26000) ----------
# O /match/poll diz em qual arena entrar. Trocamos o endereco por este PC e repassamos tudo, gravando os bytes.
ARENA = {"tcp": None, "udp": None, "arq": None, "conta": 0}


def trocar_arena(resp, pasta, eu="127.0.0.1"):
    try: a = json.loads(resp)["data"]["match"]["arena"]
    except (ValueError, KeyError, TypeError): return resp
    if not a or not a.get("tcp_host"): return resp
    ARENA["tcp"], ARENA["udp"] = (a["tcp_host"], a["tcp_port"]), (a["udp_host"], a["udp_port"])
    if not ARENA["arq"]: ARENA["arq"] = os.path.join(pasta, datetime.datetime.now().strftime("arena_%Y%m%d-%H%M%S.jsonl"))
    log(f"ARENA {a['tcp_host']}:{a['tcp_port']} -> gravando em {os.path.basename(ARENA['arq'])}")
    for k in ("tcp_host", "udp_host"):
        resp = re.sub(rb'("%s":\s*)"[^"]*"' % k.encode(), b'\\1"' + eu.encode() + b'"', resp)
    for k in ("tcp_port", "udp_port"):
        resp = re.sub(rb'("%s":\s*)\d+' % k.encode(), rb'\g<1>26000', resp)
    return resp


def anota(via, n, lado, dados):
    with trava, open(ARENA["arq"], "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "via": via, "con": n, "lado": lado, "hex": dados.hex()}) + "\n")


def novo_n():
    with trava: ARENA["conta"] += 1; return ARENA["conta"]


def arena_tcp(escuta):
    s = socket.socket(); s.bind((escuta, 26000)); s.listen(8)

    def passa(a, b, n, lado):
        tot = 0
        try:
            while True:
                d = a.recv(65536)
                if not d: break
                b.sendall(d); anota("tcp", n, lado, d); tot += len(d)
        except OSError: pass
        for x in (a, b):
            try: x.shutdown(socket.SHUT_RDWR)
            except OSError: pass
        log(f"arena TCP #{n} {lado} fechou ({tot} bytes)")

    while True:
        c, _ = s.accept(); n = novo_n()
        if not ARENA["tcp"]: c.close(); continue
        try: u = socket.create_connection(ARENA["tcp"], 10); u.settimeout(None)
        except OSError as e: log(f"arena TCP nao abriu: {e}"); c.close(); continue
        for x in (c, u): x.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        log(f"arena TCP #{n} aberta")
        threading.Thread(target=passa, args=(c, u, n, "jogo"), daemon=True).start()
        threading.Thread(target=passa, args=(u, c, n, "arena"), daemon=True).start()


def arena_udp(escuta):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind((escuta, 26000)); idas = {}
    if hasattr(socket, "SIO_UDP_CONNRESET"): s.ioctl(socket.SIO_UDP_CONNRESET, False)

    def volta(u, c, n):
        while True:
            try: d = u.recv(65536)
            except OSError: continue
            s.sendto(d, c); anota("udp", n, "arena", d)

    while True:
        try: d, c = s.recvfrom(65536)
        except OSError: continue
        if not ARENA["udp"]: continue
        k = (c, ARENA["udp"])
        if k not in idas:
            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.connect(ARENA["udp"]); n = novo_n(); idas[k] = (u, n)
            log(f"arena UDP #{n} aberta"); threading.Thread(target=volta, args=(u, c, n), daemon=True).start()
        u, n = idas[k]
        try: u.send(d); anota("udp", n, "jogo", d)
        except OSError: pass


def ip_real(host, dns="8.8.8.8"):
    """Pergunta direto ao DNS publico: o hosts do PC aponta pra ca e daria volta."""
    q = os.urandom(2) + b"\x01\x00\x00\x01" + b"\0" * 6
    q += b"".join(bytes([len(p)]) + p.encode() for p in host.split(".")) + b"\0\0\x01\0\x01"
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(4)
    s.sendto(q, (dns, 53)); r = s.recv(2048); s.close()
    n = struct.unpack(">H", r[6:8])[0]; i = len(q)
    for _ in range(n):
        if r[i] & 0xC0 == 0xC0: i += 2
        else:
            while r[i]: i += r[i] + 1
            i += 1
        t, _, _, tam = struct.unpack(">HHIH", r[i:i + 10]); i += 10
        if t == 1: return socket.inet_ntoa(r[i:i + 4])
        i += tam
    raise OSError("sem IP para " + host)


class ConexaoReal(http.client.HTTPSConnection):
    def __init__(self, host, port, ip):
        super().__init__(host, port, timeout=30, context=ssl.create_default_context()); self.ip = ip

    def connect(self):
        s = socket.create_connection((self.ip, self.port), 15)
        self.sock = self._context.wrap_socket(s, server_hostname=self.host)


class Atende(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a): pass

    def corpo(self):
        if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            b = b""
            while True:
                n = int(self.rfile.readline().split(b";")[0], 16)
                if n == 0:
                    while self.rfile.readline().strip(): pass
                    return b
                b += self.rfile.read(n); self.rfile.readline()
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def tudo(self):
        global seq
        porta = self.server.server_address[1]; host = ALVOS[porta]; req = self.corpo()
        cab = {k: v for k, v in self.headers.items() if k.lower() not in SALTO and k.lower() != "accept-encoding"}
        cab["Accept-Encoding"] = "identity"
        if req or self.command == "POST": cab["Content-Length"] = str(len(req))
        erro = None
        try:
            c = ConexaoReal(host, porta, IPS[porta])
            c.request(self.command, self.path, body=req or None, headers=cab)
            r = c.getresponse(); resp = r.read(); st, hr = r.status, r.getheaders(); c.close()
        except Exception as e:
            erro = repr(e); st, hr, resp = 502, [], b'{"result":-1}'
        with trava:
            seq += 1; n = seq
        reg = {"n": n, "hora": datetime.datetime.now().isoformat(), "cliente": self.client_address[0], "servidor": f"{host}:{porta}",
               "metodo": self.command, "caminho": self.path, "cab_pedido": list(self.headers.items()),
               "pedido": req.decode("latin1"), "status": st, "cab_resposta": hr, "resposta": resp.decode("latin1"), "erro": erro}
        with trava, open(self.server.arq, "a", encoding="utf-8") as f:
            f.write(json.dumps(reg, ensure_ascii=False) + "\n")
        # na tela so o caminho e os tamanhos, nunca o conteudo (tem token)
        log(f"#{n} {self.command} {host}:{porta}{self.path.split('?')[0]} pedido={len(req)} -> {st} resposta={len(resp)}" + (f" ERRO {erro}" if erro else ""))
        if not isinstance(self.connection, ssl.SSLSocket): 
            eu = (self.headers.get("Host") or "").split(":")[0]
            if not re.fullmatch(r"\d+\.\d+\.\d+\.\d+", eu): eu = "127.0.0.1"
            resp = trocar_arena(trocar_enderecos(resp, eu), os.path.dirname(self.server.arq), eu)
        self.send_response_only(st)
        for k, v in hr:
            if k.lower() not in SALTO: self.send_header(k, v)
        self.send_header("Content-Length", str(len(resp))); self.end_headers()
        if self.command != "HEAD": self.wfile.write(resp)

    do_GET = do_POST = do_PUT = do_HEAD = do_DELETE = do_OPTIONS = tudo


class Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def finish_request(self, sock, addr):
        # o TLS e feito aqui (na thread do cliente), pra uma recusa de certificado aparecer no log
        try:
            sock.settimeout(60)
            tls = sock.recv(1, socket.MSG_PEEK) == b"\x16"
            t = self.ctx.wrap_socket(sock, server_side=True) if tls else sock
        except Exception as e:
            log(f"TLS RECUSADO por {addr[0]} na porta {self.server_address[1]}: {e}"); return
        log(f"{'TLS OK' if tls else 'HTTP'} {addr[0]} porta {self.server_address[1]}")
        try: super().finish_request(t, addr)
        except (OSError, ValueError) as e: log(f"conexao de {addr[0]} terminou: {type(e).__name__}")
        finally:
            try: t.close()
            except OSError: pass


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--escuta", default="127.0.0.1", help="0.0.0.0 para aceitar o PS4")
    a = ap.parse_args()
    d = os.path.join(AQUI, "capturas"); os.makedirs(d, exist_ok=True)
    arq = os.path.join(d, datetime.datetime.now().strftime("login_%Y%m%d-%H%M%S.jsonl"))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(os.path.join(AQUI, "cert", "servidor.pem"), os.path.join(AQUI, "cert", "servidor.key"))
    for porta, host in ALVOS.items():
        s = Servidor((a.escuta, porta), Atende); s.ctx, s.arq = ctx, arq; IPS[porta] = ip_real(host)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        log(f"escutando {a.escuta}:{porta} -> {host} ({IPS[porta]})")
    for f in (arena_tcp, arena_udp): threading.Thread(target=f, args=(a.escuta,), daemon=True).start()
    log(f"gravando em {arq}")
    threading.Event().wait()


if __name__ == "__main__":
    main()
