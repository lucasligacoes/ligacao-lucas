# Programa do Lucas no GitHub Codespaces — guia completo

## Veredito (resumo)

**GitHub Codespaces é o melhor candidato grátis.** É o único lugar grátis, sem
cartão, que dá um Linux de verdade com internet aberta — o que a ligação
precisa. Mas tem uma ressalva honesta: **ninguém provou que UDP/WebRTC
funciona dentro de um Codespace.** A documentação do GitHub diz que a saída
para a internet é aberta ("allowed to make outbound connections", "no way to
restrict it") e o Codespace roda sobre Azure, onde UDP de saída é permitido.
Isso é evidência forte, mas não é prova. Por isso o passo 1 dentro do
Codespace é o **teste de rede** (`netcheck.py` + `webrtc_test.py`): se passar,
a ligação tem tudo para funcionar; se falhar, o Codespace também não serve e
o caminho passa a ser um VPS barato (ver o fim deste guia).

## O que é o Codespaces (grátis)

- Conta pessoal GitHub Free: **120 core-hours/mês + 15 GB-month de
  armazenamento** = **60 horas por mês numa máquina de 2 cores / 8 GB**.
- **Não precisa de cartão.** Sem forma de pagamento, o uso é bloqueado quando
  a cota acaba (limite de gasto $0,00) — não gera cobrança surpresa.
- Cada Codespace é um container Linux na sua própria VM (Azure), com rede
  própria. Entrada da internet é bloqueada, mas **saída é aberta**.
- Limites: o Codespace para sozinho após no máximo **12 horas** ligado, e
  após **30 minutos sem uso** (dá para subir o tempo de inatividade para até
  4 horas nas configurações). Os arquivos (inclusive a sessão do WhatsApp em
  `profile/`) ficam salvos enquanto o Codespace existir; se ele for apagado,
  a Heidi precisa escanear o QR de novo.

## O que a Heidi precisa fazer (ela, no celular)

1. **Criar uma conta no GitHub** (github.com → Sign up): só e-mail e senha.
   Não pede cartão, CPF nem documento. Depois confirmar o e-mail.
2. **Criar um repositório** chamado `ligacao-lucas` (público ou privado,
   tanto faz) e subir os arquivos deste programa + os arquivos desta pasta
   `codespaces/` (o `devcontainer.json` vai dentro de `.devcontainer/`).
   O Muse prepara os arquivos; ela só precisa criar o repositório e aceitar
   o envio — ou, se preferir, ela cria o repositório vazio e o Muse envia
   tudo por ele (ver "Acesso do Muse" abaixo).
3. **Criar o Codespace**: no repositório, botão `Code` → aba `Codespaces` →
   `Create codespace on main`. Máquina de **2 cores** (para a cota render
   60 horas). Esperar abrir.
4. **Dar acesso ao Muse**: para o Muse rodar os comandos dentro do
   Codespace, ele precisa de acesso. O jeito é a Heidi gerar um **Personal
   Access Token (PAT)** no GitHub (Settings → Developer settings → Personal
   access tokens → gerar um token com acesso ao repositório e aos
   codespaces) e passar para o Muse pela **Secure Vault** (nunca no chat).
   Sem isso, o Muse não consegue rodar o programa lá dentro — e rodar os
   comandos pelo terminal do navegador no celular é inviável.

## Acesso do Muse ao Codespace

Com o PAT (variável `GH_TOKEN`), o Muse usa o GitHub CLI:
```bash
gh auth login --with-token < token.txt   # uma vez
gh codespace list                         # ver o codespace dela
gh codespace ssh -c <nome-do-codespace>  # entrar e rodar comandos
gh codespace cp <nome>:/workspaces/ligacao-lucas/qr.png ./qr.png  # baixar o QR
```
Sem o PAT, não há como o Muse entrar. Essa é a parte mais chata do caminho
— mas é uma vez só.

## Arquivos do repositório

Na raiz do repositório `ligacao-lucas`:
- `wa_call.py`, `wa_login.py`, `wa_answer.py` — o programa (copiados daqui).
- `lucas_pitch.wav` — a voz do Lucas.
- `webrtc_test.py`, `webrtc_test.html`, `probe_egress.py`, `probe_turn.py`,
  `find_ice_servers.py`, `test_detection.py` — testes e sondas.
- `patch_codespaces.py`, `netcheck.py`, `setup.sh`, `start_audio.sh` —
  desta pasta.
- `.devcontainer/devcontainer.json` — o conteúdo de `devcontainer.json`
  desta pasta.
- NÃO copiar: `venv/`, `profile/` (a sessão será refeita com novo QR),
  `recordings/`, `*.log`, `qr.png`, `__pycache__/`, `local_proxy.py`
  (o proxy local só existe por causa da VM daqui; no Codespace a internet
  é direta e ele não é usado).

## Setup dentro do Codespace (o Muse roda)

O `devcontainer.json` já roda `setup.sh` sozinho ao criar o Codespace.
O que o `setup.sh` faz:
1. Instala via apt: python3, venv, pip, pulseaudio, pulseaudio-utils,
   ffmpeg, libzbar0.
2. Cria `venv/`, instala `playwright`, `pyzbar`, `pillow`.
3. Instala o Chromium do Playwright (`install chromium` + `install-deps`).
4. Roda `patch_codespaces.py`: tira o proxy fixo `127.0.0.1:8899` e o
   caminho fixo do Chrome dos 4 scripts (vira variável de ambiente
   `LUCAS_PROXY` / `LUCAS_CHROME`; sem elas, internet direta + Chromium
   do Playwright). Testado: aplica limpo, é idempotente e os 4 arquivos
   continuam compilando.
5. Roda `start_audio.sh`: sobe o PulseAudio e cria `mic_in`, `call_out`
   e `lucas_mic` (os mesmos dispositivos daqui). Escreve `audio.env`.
6. Roda `netcheck.py` (teste de UDP/STUN) e mostra PASS ou FAIL.

## A trava: teste de rede ANTES de qualquer ligação

1. `netcheck.py` — cria um socket UDP e manda um STUN binding request
   para `stun.l.google.com:19302`. PASS = recebeu resposta com endereço
   reflexivo (UDP + STUN funcionam). FAIL = UDP bloqueado aqui também.
2. `webrtc_test.py` — abre o Chromium e coleta candidatos ICE. Tem que
   aparecer `srflx` (STUN) ou `relay` (TURN). Só `host` = sem mídia.
3. **Só se os dois passarem** é que vale ligar para a Heidi.
   Se `netcheck.py` der FAIL, pare aqui: o Codespace não resolve, e não
   adianta ligar para ninguém.

## Depois do teste de rede OK

1. `bash start_audio.sh` (se a sessão reiniciou).
2. Rodar `wa_login.py` em segundo plano; baixar `qr.png` e mostrar para a
   Heidi escanear (WhatsApp → Aparelhos conectados). A conta é a mesma:
   **21920509490**.
3. Teste de ligação: `./venv/bin/python wa_call.py 5521978603678 --duration 30`
   (número de teste da Heidi). Ela atende e confirma se ouve o Lucas.
   O `wa_call.py` já tem a detecção corrigida: só toca o pitch se o timer
   da ligação avançar de verdade; se ficar "conectando", registra
   `media_not_established` e não toca nada.
4. Só depois do teste OK **e** com aprovação dela, ligar para as empresas.
5. `wa_answer.py` (atender quando ela liga para o 21920509490) também já
   está pronto: `./venv/bin/python wa_answer.py --wait 300 --duration 30`.

## Se o teste de rede FALHAR no Codespace

Então nenhum lugar grátis sem cartão resolve, e a saída é um VPS barato
(todos pedem cartão para pagar — a Heidi não tem, então isso é decisão
dela, não há jeito grátis):
- **IONOS VPS XS: US$ 2/mês** (preço de entrada; 1 vCPU, 1 GB RAM) —
  o VPS mais barato achado em dezembro/2026.
- **Contabo Cloud VPS S: ~US$ 4,99/mês** (4 vCPU, 8 GB RAM) — melhor
  custo-benefício; o Cloud VPS 4 sai ~US$ 5,28–6,93/mês.
- **Hostinger KVM 1: US$ 6,49/mês** no plano de 24 meses (renova a US$ 11,99).
- **DigitalOcean Basic: US$ 4,00/mês** (1 vCPU, 1 GB RAM).
Num VPS a rede é aberta de verdade (UDP liberado), então o programa roda
igual ao daqui, sem proxy. Preços de dezembro/2026, ver na hora de comprar.

## Alternativas descartadas (por quê)

- **Replit (grátis):** saída de rede restrita; TCP/UDP arbitrários
  bloqueados, tudo passa por proxy HTTP — o mesmo modo de falha da VM
  daqui. Não serve para WebRTC.
- **Google Colab (grátis, sem cartão):** os termos proíbem SSH, remote
  desktop, rodar o runtime por interface web e servidores — exatamente o
  que o programa faz. Runtime efêmero (12 h), sem SSH no plano grátis.
  Não serve.
- **Fly.io (grátis):** sem cartão dá só US$ 1 de crédito por 7 dias, e a
  máquina para após 5 minutos ligada. Com cartão, US$ 5/mês. Sem cartão
  não dá para usar de verdade.
- **Oracle Cloud Always Free:** exige cartão de crédito/débito para
  verificação de identidade no cadastro (não aceita pré-pago/virtual).
  Fora, porque ela não tem cartão.
- **Gitpod/Ona:** o Gitpod Classic foi desligado em 15/10/2025 e o Ona
  Cloud encerrado em 31/10/2026; não aceita novos cadastros. Morto.
- **AWS / Google Cloud / Azure (free tier):** todos exigem cartão.
- **Plataformas de ligação (Retell, Vapi, Bland, Rytora) e WhatsApp
  Calling API:** já descartadas antes — custam por minuto e/ou pedem
  KYC/cartão/permissão do cliente.
