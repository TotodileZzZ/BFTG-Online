# Fila e arena da ranqueada (gravado em 28/12/2026)

Nomes tirados do `global-metadata.dat`. O número de cada mensagem é o **djb2 do nome, como inteiro com sinal, em valor absoluto**
(bate com as 17 mensagens gravadas), então dá para calcular as que não apareceram.
**Salas e ranqueada usam o mesmo caminho:** depois do aviso 3052 da sala, o jogo faz `/match/find` com `match_type:"LOBBY"` e
`join_code` = matchId do 3052, e luta na arena.

## Fila (HTTP, porta 25000)
1. `POST /match/find` {team, match_type:"RANKED", rematch, join_code, match_settings:{format, time}} → `{timeout:180}`
2. `POST /match/poll` a cada ~2 s → `{match_id:"0"}`, msg "Match not assigned to user", até vir `match` com
   `arena{tcp_host, tcp_port, udp_host, udp_port}`, `pid_slots`, `profiles` dos dois, `stage_name`, `stun{ip, port}`,
   `rollback_limit_info` e `spectator`.
3. Luta na arena.
4. `POST /match/get_match_result` {match_id, retry_count} → resultado, troféus e `user_info` atualizado.

## Arena (TCP 26000, sem criptografia)
Quadro: `u32 tamanho total` + `u32 tipo` + corpo, little-endian. Texto: `u16 tamanho` + bytes + `00` (?).

| tipo | sentido | nome | corpo |
|---|---|---|---|
| 383c3669 | jogo → arena | CA_Time | u64 relógio do jogo (µs) |
| 3279a157 | arena → jogo | AC_Time | u64 relógio do jogo, u64 relógio da arena (5 vezes no começo) |
| 38419928 | jogo → arena | CA_Join | matchId, pid, versão, tempo do round, patch, ... |
| 5f81b0ce | arena → jogo | AC_JoinOk | u32 lado, u32 0, u32 sessão, u32 udpPort |
| 7b32d124 | arena → jogo | AC_OpponentAborted | vazio (deduzido, não gravado) |
| 24e769b2 | jogo → arena | CA_Rollback | 3 × u32 quadro |
| 383e67ca | jogo → arena | CA_Ping | u64 relógio, u32 último quadro recebido (1 por segundo) |
| 46e4c296 | arena → jogo | AC_LatencyCheck | vazio |
| 60fc2f25 | arena → jogo | AC_InitUDP | vazio (começa a tentativa de P2P) |
| 16f32ad6 | jogo → arena | CA_LatencyCheck | vazio |
| 7f490918 | arena → jogo | AC_NetworkSelection | u32 tipo (0 = TCP_RELAY), u32 inputDelay (4) |
| 553092ac | arena → jogo | AC_StartLoading | vazio |
| 67fe5dc2 | jogo → arena | CA_UpdateLoadingProgress | u32 (100) |
| 25f873a2 | arena → jogo | AC_StartRound | u32 round, u32 semente, u64 agora, u64 início (~2 s depois) |
| 7f4acd0d | arena → jogo | AC_Frame | u64 ms desde o início, u32 quadro (a cada 200 ms, 60 quadros/s) |
| 1288c4f7 | os dois sentidos | CCA_Action | u16 sequência, u16 última recebida, u16 lado, u64 relógio, u16 quadro, u16 quantos, u32 botões (22 bytes; a arena repassa ao outro) |
| 108335b1 | jogo → arena | CA_GameStats | vida e estado dos dois (1 por segundo) |
| 3a0aab67 | jogo → arena | CA_RoundEnd | vida e estatísticas dos dois lados |
| 37666327 | arena → jogo | AC_RoundEnd | u8 acabou, u32 lado vencedor |

Se a arena não consegue ligar os dois direto (P2P), ela escolhe TCP_RELAY. Foi o caso nas duas lutas gravadas, talvez por causa do
gravador no meio. A nossa arena usa sempre TCP_RELAY.

## Assistir (HTTP, porta 25000)
Lido no código do jogo em 30/12/2026; **não foi gravado no oficial**. O endereço base é o `spectatorServer`, que vem com os outros
endereços e só é lido quando o jogo abre. `<id>` é o da luta na arena. Quem assiste recebe só os botões e o jogo refaz a luta.

| pedido | resposta |
|---|---|
| `POST /spectator/match/<id>/metadata` | os mesmos dados do `/match/poll` |
| `POST /spectator/match/<id>/info`, repetido durante a luta | `is_finished`, `user_status` (um por lado; 7 = desistiu) e `rounds_info` |
| `GET /spectator/match/<id>/data/<de>/<até>` | os blocos de botões, binário; os dois números entram na conta |

- `rounds_info`: `round`, `start_offset`, `end_offset` (último bloco pronto), `random_seed` (a semente do AC_StartRound) e `result`
  (-1 enquanto luta, depois o lado vencedor).
- A rodada 0 tem de estar na lista **mesmo antes da largada**. Com a lista vazia, o jogo trava em "Carregando partida".
- O jogo só pede blocos quando `end_offset` é maior que 0.

Binário, little-endian: `u16 blocos`; em cada bloco, `u16 rodadas`; em cada rodada, `u16 jogadores`; em cada jogador, `u16 quantos`,
(`i32 quadro`, `u32 botões`) × quantos e `i32 último quadro`; no fim da rodada, `u64 semente`, `i32 rodada` e `i32 quadro até onde já
dá para simular`. Vão só as **mudanças** de botão, e cada uma vale 4 quadros depois do quadro do CCA_Action (o `inputDelay`).

## Fila da sala (TCP 8190)
- Lutam os dois primeiros da fila. No fim, quem perdeu manda `/lobby/match/finish` com o próprio pid em `pidToExclude`.
- Quando alguém sai, a ordem dos avisos importa: **3050** (fila), **3004** (novo dono, se for o caso) e **3001** (saiu). Com o 3001 antes
  do 3004, o jogo de quem ficou fecha com erro.
