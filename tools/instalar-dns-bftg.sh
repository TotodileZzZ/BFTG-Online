#!/bin/bash
# Soma os hosts da nWay (Power Rangers: Battle for the Grid) ao DNS do renwspy,
# apontando lobby/message.nwayplay.io pro proprio notebook (onde roda o bftg-online).
# prod.prcon.nwaygames.com NAO e redirecionado (o jogo pega o token real).
# Uso:  sudo bash ~/bftg-local/instalar-dns-bftg.sh            (instala)
#       sudo bash ~/bftg-local/instalar-dns-bftg.sh --desfazer (remove)
set -eu
[ "$(id -u)" = 0 ] || { echo "Rode com: sudo bash $0"; exit 1; }

LAN=/etc/renwspy/dns-lan.conf
ZT=/etc/renwspy/dns-zt.conf
HOSTS="lobby.nwayplay.io message.nwayplay.io"
SVC="renwspy-dns@lan renwspy-dns@zt"

remover(){
  for f in "$LAN" "$ZT"; do
    [ -f "$f" ] || continue
    for h in $HOSTS; do sed -i "\#address=/$h/#d" "$f"; done
  done
  systemctl restart $SVC
  echo "Removido: hosts da nWay tirados do DNS."
}

if [ "${1:-}" = --desfazer ]; then remover; exit 0; fi

add_to(){
  local f="$1" ip="$2"
  [ -f "$f" ] || { echo "AVISO: $f nao existe, pulando"; return; }
  for h in $HOSTS; do
    grep -q "address=/$h/" "$f" || echo "address=/$h/$ip" >> "$f"
  done
}

add_to "$LAN" 192.168.3.19
add_to "$ZT"  192.168.192.23
systemctl restart $SVC
sleep 2
if systemctl is-active --quiet renwspy-dns@lan && systemctl is-active --quiet renwspy-dns@zt; then
  echo "PRONTO: lobby/message.nwayplay.io -> notebook. prod.prcon continua real."
  echo "Confira:  getent hosts lobby.nwayplay.io"
else
  echo "ERRO: o DNS nao subiu; desfazendo..."; remover; exit 1
fi
