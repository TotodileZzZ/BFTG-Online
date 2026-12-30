# BFTG-Online: servidor próprio de online para Power Rangers: Battle for the Grid

Servidor de fãs que substitui o backend oficial da **nWay** no *Power Rangers: Battle for the Grid*
(que **fecha em 31/12/2026**), para jogar o online entre amigos no **PS4**, no **PS5**, no **Nintendo Switch** e no
**PC (Steam)**, com **crossplay**.

> Projeto pessoal, para consoles com jailbreak e cópias próprias. Não inclui o jogo nem libera DLC.
> Só refaz o protocolo de rede para preservar o modo online.

## Situação (30/12/2026)

| | PC (Steam) | PS4 (GoldHEN) | PS5 (nexHEN, sem PSN) | Switch (Atmosphère) |
|---|---|---|---|---|
| Login, perfil e progresso | ✅ | ✅ | ✅ | ✅ |
| Salas (criar, procurar, entrar) | ✅ | ✅ | ✅ | ✅ criou a sala |
| Luta por sala | ✅ com o PS4 e o Switch | ✅ com o PC, o PS5 e o Switch | ✅ com o PS4 e o Switch | ✅ com o PC, o PS4 e o PS5 |
| Assistir enquanto espera a vez na sala | ✅ | ✅ | falta testar | ✅ |
| Ranqueada | ✅ com o PS4 | ✅ com o PC e o PS5 | ✅ com o PS4 | falta testar |
| Classificação de 3 lutas | ✅ | ✅ | falta testar | falta testar |
| Placar e perfil | ✅ | ✅ | ✅ | ✅ |

Nada disso passa pela nWay. Testado com a versão **2.9.2** do jogo.

### Ainda não testado
- **Fila ranqueada com mais de 2 pessoas procurando ao mesmo tempo.** Só foi testada com duas. O servidor junta quem chega com
  quem espera há mais tempo e tira os dois da fila, então quem já está lutando não deve ser escolhido.
  Uma simulação com 6 pessoas formou os pares certos, mas isso **ainda não foi visto no jogo**.
- **Ranqueada no Switch**, com qualquer outro aparelho.

### Salas com 3 ou mais pessoas
Testado em 30/12/2026 com os quatro aparelhos na mesma sala:
- Lutam os **dois primeiros da fila**. Quem espera **assiste à luta**, com alguns segundos de atraso, e depois volta para a sala.
- No fim, quem ganhou fica e quem perdeu vai para o fim da fila.
- Se o dono da sala sai, outra pessoa vira dona na hora e a sala continua.

Ainda não fazem nada no servidor: expulsar alguém, passar a sala para outra pessoa sem sair, mudar as opções da sala depois de
criada e os convites.

> Se você já usava uma versão anterior do servidor, **feche e abra o jogo** depois de atualizar: o endereço de assistir só é lido
> quando o jogo abre. Sem isso, quem espera fica preso em "Conectando ao oponente".

**Valores estimados** (nunca gravados no oficial): o XP da vitória em sala (100) e a liga que alguns resultados da
classificação dão. Vieram do oficial: 540 de XP por vitória ranqueada, 12 por derrota, ±1 troféu e a tabela de ligas.

**Diferente do oficial de propósito:** a tabela de ligas vai em ordem. O jogo pega a liga pela posição na lista, e o
oficial mandava fora de ordem, o que mostrava o nome errado (Ouro IV no lugar de Ouro II).

**Todo mundo entra com os heróis no nível 100.** É só enfeite: o rank continua vindo das lutas. Para voltar ao normal, troque
`NIVEL_MAXIMO` para `False` no `login_bftg.py` antes de as pessoas entrarem (quem já entrou fica no 100).

**Defeito do próprio jogo:** os 4 quadros brancos do perfil só mostram o título. O valor é escrito, mas não aparece.

**Não tem:** lista de amigos da nWayPlay.

## Temporadas
A última do oficial (57) vale até **01/01/2027 às 17:00** (horário de Brasília). Nessa hora começa a nossa **Temporada 1**, e
depois troca a cada 31 dias, sozinha.

- **Zera** liga, troféus, posição e placar. **Fica** nível, heróis, vitórias e progresso; o resultado antigo vai para o histórico.
- A classificação tem **3 lutas, todas contra gente**. No oficial eram 3 contra bot e mais 5.
- Rank depois das 3: 0 vitórias = Bronze V, 1 = Bronze II, 2 = Prata III, 3 = Ouro IV.
- O oficial começava acima do zero quem estava de Platina para cima. Aqui todo mundo refaz a classificação.
- Não há banner de prêmio, então a tela de "temporada encerrada" não deve aparecer.

A virada foi testada entrando no jogo com a temporada já trocada, e não com o jogo aberto na hora. Para ver antes da data,
use uma **cópia** do `contas.db` e `--inicio` com um horário (epoch) que já passou:
```
python3 -X utf8 -u login_bftg.py --banco copia.db --inicio 1798570317
```

## Como funciona
1. O jogo pede `/auth/version` ao endereço que está no `global-metadata.dat`. O oficial é HTTPS e o jogo recusa
   certificado próprio, então o plugin entrega uma **cópia desse arquivo com o nosso endereço em HTTP**.
   O arquivo do jogo não muda. No Switch não há plugin: a cópia vai no cartão SD, pelo LayeredFS do Atmosphère.
2. O nosso login responde com o resto dos endereços, usando o mesmo IP pelo qual o jogo chegou. Por isso funciona na
   rede de casa e no ZeroTier sem configurar nada, e **não precisa de DNS nem de `hosts`**.
3. As lutas (sala e ranqueada) passam pela **arena**, que repassa os golpes de um jogador para o outro.

| Porta TCP | Programa | Para quê |
|---|---|---|
| 25000 | `login_bftg.py` | conta, perfil, temporada, placar, fila, resultado e assistir à luta |
| 7080 | `login_bftg.py` | crachá das salas e endereços |
| 26000 | `login_bftg.py` | arena (a luta) |
| 8190 / 8090 | `server_bftg.py` | salas e mensagens |

Detalhes da fila e da arena: [PROTOCOLO_ARENA.md](PROTOCOLO_ARENA.md).

## Servidor
Precisa só de **Python 3**, sem instalar nada. Os dois programas rodam juntos, na mesma máquina:
```
python3 -X utf8 -u login_bftg.py  --bind 0.0.0.0
python3 -X utf8 -u server_bftg.py --bind 0.0.0.0
```
As contas ficam no `contas.db`, criado na primeira vez. **Faça backup dele**: é o progresso de todo mundo.

No Linux, para ligar sozinho, copie os arquivos para `~/bftg-local/`, os de `servico/` para `~/.config/systemd/user/` e rode:
```
systemctl --user daemon-reload
systemctl --user enable --now bftg-login bftg-online
loginctl enable-linger
```

> Feito para rede de casa ou ZeroTier. O login vai em HTTP, sem criptografia: não abra essas portas para a internet.

## PC (Steam)
1. Baixe o [Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader/releases) de 64 bits e copie o
   `dinput8.dll` dele para a pasta do jogo com o nome **`version.dll`**.
   Com o nome `dinput8.dll` não funciona: o jogo só carrega essa DLL depois de já ter lido o endereço.
2. Crie a pasta `plugins` dentro da pasta do jogo e copie para ela o `out/BFTG-Online.asi`.
3. Na mesma pasta `plugins`, crie o `server.txt` só com o IP do servidor, por exemplo `192.168.3.19`.
4. Abra o jogo pela Steam e entre no online.

O registro fica em `plugins/BFTG-Online.log`. Para voltar ao normal, apague o `version.dll` e a pasta `plugins`.

## PS4 (GoldHEN)
1. Copie `out/BFTG-Plus.prx` para `/data/GoldHEN/plugins/`.
2. No `/data/GoldHEN/plugins.ini`, acrescente:
   ```
   [CUSA15284]
   /data/GoldHEN/plugins/BFTG-Plus.prx
   ```
3. Crie `/data/GoldHEN/BFTG/server.txt` só com o IP do servidor.
4. Abra o jogo. Devem aparecer os avisos **"BFTG Online: plugin carregado"** e **"BFTG Online: servidor ..."**.

O plugin também libera a checagem de PS Plus do online. O registro fica em `/data/GoldHEN/BFTG/plugin.log`.
Sem o `server.txt`, o login continua no endereço original.

## PS5 (nexHEN), sem PSN
É o jogo de PS4 (CUSA15284) rodando no PS5. **Precisa estar na versão 1.24**; em outra, o plugin avisa e não mexe em nada.
Não precisa de conta na PSN, de DNS nem de atualizar o console.
1. Copie `out/BFTG-PS5.prx` para `/data/GoldHEN/plugins/`.
2. No `/data/nexHEN/plugins.ini`, acrescente:
   ```
   [CUSA15284]
   /data/GoldHEN/plugins/BFTG-PS5.prx?autoload
   ```
3. Crie `/data/GoldHEN/BFTG/server.txt` só com o IP do servidor.
4. Abra o jogo. Devem aparecer **"plugin carregado"**, **"servidor ..."** e **"login sem PSN pronto"**.

O plugin responde no lugar da PSN só dentro do jogo. O nome é o do usuário do PS5, e o número da conta é sorteado na primeira
vez e guardado em `/data/GoldHEN/BFTG/conta_<usuário>.txt`. **Não apague esse arquivo**: sem ele, o console vira um jogador novo.

## Nintendo Switch (Atmosphère)
Testado com o título `0100E1E00CF1A000` na atualização **2.9.2**. Não tem plugin: é um arquivo só, no cartão SD, e o jogo
instalado não muda. O arquivo sai da **sua** cópia do jogo; ele não está aqui e não serve o do PC.
1. No nxdumptool, abra a atualização 2.9.2 do jogo em `nca / nca fs dump options`, escolha **`Program #0`** e a parte RomFS
   (em `use base/patch title`, o jogo base). Com `browse nca fs section`, copie só
   `Data/Managed/Metadata/global-metadata.dat`.
2. No PC, faça a cópia com o IP do seu servidor:
   ```
   python -X utf8 tools/trocar_endereco.py global-metadata.dat novo.dat http://IP_DO_SERVIDOR:25000
   ```
3. Com o jogo fechado, copie o `novo.dat` para o cartão SD, com este nome e nesta pasta:
   `/atmosphere/contents/0100E1E00CF1A000/romfs/Data/Managed/Metadata/global-metadata.dat`
4. Abra o jogo e entre no online.

Para voltar ao normal, apague a pasta `/atmosphere/contents/0100E1E00CF1A000`. Se o IP do servidor mudar, repita os passos 2 e 3.

O jogo ainda pede ao sistema do console a confirmação da conta. O teste foi feito em um console que usa um servidor de contas
próprio, e não o da Nintendo. **Não use em um console conectado à Nintendo**: há risco de banimento.

Duas coisas são só do Switch, e o servidor já trata: antes do casual, da ranqueada e das salas o jogo pergunta se a conta pode
jogar online (`/platform/nintendo/token_check`), e a entrada nas salas é reconhecida pela chave do cadastro, não pelo aparelho.

## Trazer a conta oficial (só até 31/12/2026)
O `capture_login.py` fica entre o jogo e a nWay e grava o login; o `tools/importar_conta.py` leva o nível, os heróis e o
progresso para o `contas.db`:
```
python -X utf8 -u capture_login.py --escuta IP_DESTE_PC
python -X utf8 tools/importar_conta.py capturas/login_....jsonl contas.db
```
Aponte o `server.txt` para esse PC durante a gravação, com o nosso `login_bftg.py` parado nele.
O gravador pede um certificado qualquer em `cert/`:
`openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj /CN=bftg -keyout cert/servidor.key -out cert/servidor.pem`

**As gravações têm token e dados pessoais. Nunca publique a pasta `capturas/`.**

## Arquivos
| Arquivo | O que é |
|---|---|
| `login_bftg.py` | Login, perfil, temporada, fila, ranqueada e resultado |
| `arena_bftg.py` | A fila e a arena, usadas pelo `login_bftg.py` |
| `server_bftg.py` | Salas e mensagens |
| `stun_bftg.py` | STUN próprio. Hoje não é usado, porque a luta passa sempre pela arena |
| `dados/` | Tabelas do jogo: ligas, níveis, temporada, heróis |
| `servico/` | Serviços do systemd para o Linux |
| `plugin/` e `out/BFTG-Plus.prx` | Plugin do PS4: código e pronto para usar |
| `plugin_ps5/` e `out/BFTG-PS5.prx` | Plugin do PS5: código e pronto para usar |
| `plugin_pc/` e `out/BFTG-Online.asi` | Plugin do PC: código e pronto para usar |
| `capture_login.py`, `capture_proxy.py` | Gravadores do protocolo oficial |
| `tools/build.sh`, `tools/build_pc.sh` | Compilam os plugins (os do PS4 e do PS5 usam OpenOrbis e o SDK do GoldHEN; ajuste os caminhos) |
| `tools/teste_login.py`, `tools/teste_temporada.py`, `tools/teste_conta_nova.py`, `tools/test_client.py` | Testes sem o jogo |
| `tools/teste_fila.py`, `tools/teste_assistir.py` | Testes sem o jogo da sala com 3 pessoas e de quem assiste |
| `tools/ver_login.py`, `tools/ver_arena.py` | Resumem as gravações |
| `tools/desapontar_login.cmd`, `tools/desapontar_steam.cmd` | Limpam as linhas antigas do `hosts` |
| `tools/apontar_steam_*.cmd`, `tools/instalar-dns-bftg.sh`, `tools/trocar_endereco.py` | Jeito antigo, por `hosts`, DNS ou troca do arquivo. Só para gravar o oficial (o `trocar_endereco.py` também prepara o arquivo do Switch) |

Os IPs `192.168.x.x` nos scripts são da minha rede: troque pelos da sua.
