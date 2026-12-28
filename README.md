# BFTG-Online — servidor próprio de online para Power Rangers: Battle for the Grid

Servidor de fãs que substitui o backend oficial **nWay** do *Power Rangers: Battle for the Grid*
(que **fechou em 31/12/2026**), para jogar o **online entre amigos** em **PS4** e **PC (Steam)** —
com **crossplay** entre as duas plataformas. PS5 é um TODO (ver no fim).

> Projeto pessoal, para consoles com jailbreak / cópias próprias. Não distribui o jogo nem qualquer
> conteúdo da nWay/Hasbro. Só reimplementa o protocolo de rede para preservar o modo online.

## O que funciona
- **Login** no online (o jogo autentica no nosso servidor).
- **Salas** (casual/custom): criar, procurar, entrar, chat, sair — com lista de jogadores e o time de cada um.
- **Partida completa**: fila → pronto → começar → fim, e a **luta em P2P** (mesmo netcode do oficial).
- **Crossplay PS4 × PC**.

## O que NÃO funciona (e por quê)
- **Ranqueado**, **placar (leaderboard)** e **amigos**: esses recursos moram no *frontend* HTTPS
  (`prod.prcon.nwaygames.com`), que é criptografado e não passa pelos canais que o servidor controla.
  Reproduzi-los exigiria implementar um backend HTTPS inteiro **e** o console confiar num certificado
  próprio (bloqueio no PS4). Para dois amigos, as **Salas já entregam a partida 1v1 real**.

## Como funciona (resumo técnico)
- O jogo fala com `lobby.nwayplay.io` (porta **8190**) e `message.nwayplay.io` (porta **8090**) por
  **TCP com JSON em texto** (sem TLS). Framing: **8 bytes little-endian** (tamanho total do quadro,
  incluindo o cabeçalho) + **JSON UTF-8**.
- Cada requisição tem `path` + `counter`; a resposta ecoa os dois + `result` (0 = ok) / `error` / `maintenance`.
- Notificações do servidor usam `path:"cmd"` + um `code` numérico (ex.: 1020 conta, 3000 entrou na sala,
  3050 fila, 3052 início da partida...).
- A partida é **P2P**: no início (`code 3052`) o servidor manda `arenaServerInfo` **vazio** e os dois
  clientes se conectam direto (não há "servidor de arena").
- O **token** de login ainda vem do `prod.prcon` **real** (HTTPS), que fica **sem redirecionar**. Enquanto
  o frontend oficial estiver vivo, o login funciona assim; para funcionar 100% sem a nWay seria preciso
  um emissor de token próprio (TODO).

## Componentes
| Arquivo | O que é |
|---|---|
| `server_bftg.py` | O servidor de fãs (Python 3, só stdlib). Escuta 8190 (lobby) + 8090 (msg). |
| `plugin/source/main.c` | Plugin GoldHEN **BFTG-Plus**: libera o online numa conta PSN **sem PS Plus** (faz hook de `sceNpCheckPlus`/`sceNpPollAsync`). |
| `out/BFTG-Plus.prx` | O plugin já compilado (pronto pra usar no PS4). |
| `tools/build.sh` | Compila o plugin (precisa do OpenOrbis Toolchain + GoldHEN SDK; ajuste os caminhos no topo). |
| `tools/test_client.py` | Teste local: 2 clientes simulados (login/sala/busca/entrar/chat/partida). |
| `tools/instalar-dns-bftg.sh` | (Linux/dnsmasq) redireciona `lobby/message.nwayplay.io` → o servidor. |
| `tools/apontar_steam_*.cmd` | (Windows) aponta a Steam pro servidor via arquivo `hosts`. |
| `capture_proxy.py` | Ferramenta usada para **capturar** o protocolo real (referência/dev). |

> Os IPs nos scripts (`192.168.3.x`) são **exemplos** da minha rede — ajuste pra sua.

## Setup — servidor
Roda em qualquer máquina com Python 3 (PC Windows, Linux, etc.). Sem dependências externas.
```
python -X utf8 -u server_bftg.py --bind 0.0.0.0
```
Escuta `0.0.0.0:8190` (lobby) e `0.0.0.0:8090` (msg). Em Linux dá pra rodar como serviço `systemd --user`
(é assim que rodo no meu servidor doméstico, 24/7).

## Setup — PS4
1. **Plugin**: copie `out/BFTG-Plus.prx` pra `/data/GoldHEN/plugins/` e registre no
   `/data/GoldHEN/plugins.ini`, na seção do jogo (ex.: `[CUSA15284]`), apontando pro `.prx`.
   (Só é necessário se a sua conta PSN **não tem PS Plus**; o online do jogo exige Plus, e o plugin libera.)
2. **Servidor** rodando numa máquina da sua rede (ex.: `192.168.3.19`).
3. **DNS**: aponte o DNS do PS4 pra essa máquina e faça ela redirecionar
   `lobby.nwayplay.io` e `message.nwayplay.io` → o IP do servidor, deixando `prod.prcon.nwaygames.com`
   **real** (pro token). Em Linux/dnsmasq use `tools/instalar-dns-bftg.sh`.
4. Abra o jogo → online → **Salas**.

## Setup — PC (Steam)
1. **Servidor** rodando (pode ser a mesma máquina).
2. Edite o `hosts` do Windows (como admin) apontando `lobby.nwayplay.io` e `message.nwayplay.io`
   → o IP do servidor (deixe `prod.prcon` em paz). Há atalhos prontos em `tools/` (ex.:
   `apontar_steam_pro_servidor.cmd`); `desapontar_steam.cmd` reverte.
3. Abra o jogo → online → **Salas**. Entra na mesma sala do PS4 (crossplay).

## Teste local (sem o jogo)
```
python -X utf8 -u server_bftg.py --lobby-port 18190 --msg-port 18090 &
python -X utf8 -u tools/test_client.py 18190 18090
```
Simula 2 jogadores e valida o fluxo inteiro (login → sala → busca → entrar → chat → partida).

## PS5 — TODO
Portar quando eu tiver o jogo no PS5. O servidor e o protocolo são os mesmos (crossplay); muda só a
forma de liberar o online / rodar o plugin no PS5.
