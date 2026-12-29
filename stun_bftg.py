#!/usr/bin/env python3
"""STUN de fas do Power Rangers: BFTG, no lugar de stun.prcon.nwaygames.com (UDP 3478/3479).

Diz a cada jogador qual e o endereco dele visto de fora, para os dois se acharem
na luta (P2P). Formato publico: RFC 5389/5780. A resposta nunca e maior que o
necessario e so sai para pedidos STUN validos.
"""
import argparse, select, socket, struct, time
from datetime import datetime

MAGIA = 0x2112A442
PORTAS = (3478, 3479)


def end(tipo, ip, porta, x=b""):
    b = socket.inet_aton(ip); p = porta
    if x: p ^= MAGIA >> 16; b = bytes(a ^ c for a, c in zip(b, struct.pack(">I", MAGIA)))
    return struct.pack(">HHBBH", tipo, 8, 0, 1, p) + b


def pedido(d):
    """Devolve (id, trocar_porta) ou None se nao for um Binding Request."""
    if len(d) < 20 or len(d) > 548: return None
    t, n = struct.unpack(">HH", d[:4])
    if t != 1 or n != len(d) - 20 or n % 4: return None
    i, troca = 20, 0
    while i + 4 <= len(d):
        a, m = struct.unpack(">HH", d[i:i + 4])
        if i + 4 + m > len(d): return None
        if a == 3 and m == 4: troca = struct.unpack(">I", d[i + 4:i + 8])[0]
        i += 4 + (m + 3 & ~3)
    return d[4:20], troca


def meu_ip(cliente):
    """IP deste PC na rede do cliente (serve para LAN e ZeroTier ao mesmo tempo)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try: s.connect(cliente); return s.getsockname()[0]
    finally: s.close()


def main():
    a = argparse.ArgumentParser(); a.add_argument("--bind", default="0.0.0.0"); a.add_argument("--outro-ip", default="", help="2o IP deste servidor, se houver")
    a = a.parse_args(); s = {}
    for p in PORTAS:
        s[p] = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s[p].bind((a.bind, p))
    log = lambda m: print(datetime.now().strftime("%H:%M:%S"), m, flush=True)
    log(f"STUN em {a.bind}:{PORTAS}"); visto = {}
    while True:
        for k in select.select(list(s.values()), [], [])[0]:
            try:
                d, c = k.recvfrom(2048); r = pedido(d)
                if not r: continue
                porta = k.getsockname()[1]; outra = PORTAS[1 - PORTAS.index(porta)]
                if r[1] & 4: continue            # pediu resposta de outro IP: so temos um (o oficial tambem ficou mudo no teste)
                sai = outra if r[1] & 2 else porta; ip = meu_ip(c)
                corpo = end(1, *c) + end(0x802B, ip, sai) + end(0x802C, a.outro_ip or ip, outra) + end(0x20, *c, b"x")
                s[sai].sendto(struct.pack(">HH", 0x101, len(corpo)) + r[0] + corpo, c)
                if time.time() - visto.get(c[0], 0) > 60:
                    if len(visto) > 5000: visto.clear()
                    visto[c[0]] = time.time(); log(f"{c[0]} perguntou o endereco (porta {c[1]})")
            except OSError: pass


if __name__ == "__main__":
    try: main()
    except KeyboardInterrupt: pass
