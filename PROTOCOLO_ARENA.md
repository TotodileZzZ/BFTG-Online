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
