# Microfone do Lucas — diagnóstico (2026-12-18, noite)

## Sintoma
A ligação conecta e o pitch "toca" (`played_pitch: true`, rc=0), mas a Heidi
não ouve nada e o celular dela mostra **"Microfone silenciado"** do lado do
Lucas. Aconteceu em todas as tentativas de 18/12 (21:57, 22:36, 00:33, 00:44,
00:50 UTC).

## O que já foi descartado
- **Botão de mudo no WhatsApp Web**: o script já clica em "ligar microfone"
  depois de conectar (commit d51b1ae). O log confirma
  `mic was muted — clicked to unmute`, e mesmo assim nada sai.
- **Microfone virtual**: `lucas_mic` existe, é a fonte padrão, não está
  mutado, volume 100%. O `paplay` do pitch retorna rc=0.
- **Sessão do WhatsApp**: `check_session.py` confirmou LOGGED_IN em
  18/12 23:24 — não precisa escanear QR de novo.

## Causa raiz (confirmada pelo mic_test.py no Codespace, 18/12 ~22:00)
O Chromium **não enxerga nenhum dispositivo de áudio**:
`enumerateDevices()` retorna `[]`, `getUserMedia({audio:true})` falha com
`NotFoundError`, RMS 0.00000, e `pactl list clients` nunca mostra o Chromium
— ele nunca se conecta ao PulseAudio. Sem dispositivo de entrada, o
WhatsApp Web já começa com o microfone desligado e clicar no botão não
adianta: não há microfone nenhum para ligar.

Hipótese principal: o Chromium enumera áudio via **ALSA**, e o Codespace não
tinha a ponte ALSA -> PulseAudio (`libasound2-plugins` + `~/.asoundrc`).
O `setup.sh` original instalava `pulseaudio` mas não essa ponte.

## O que foi tentado e descartado: microfone falso do Chromium
Verificado localmente em 18/12: com `--use-fake-device-for-media-stream`
+ `--use-file-for-fake-audio-capture=<wav>`, o Chromium mostra o
dispositivo falso, o `getUserMedia` funciona e o áudio chega (RMS > 0).
**Mas o arquivo toca em loop e começa a tocar na hora da discagem**,
não na hora que a ligação conecta — com 8s de toque antes de atender,
a Heidi ouviria o pitch cortado no meio e repetindo. Não serve para a
ligação ao vivo. O caminho certo é fazer o Chromium ouvir o microfone
virtual de verdade, com o pitch tocado só depois da conexão (como o
`wa_call.py` já faz).

## Correção preparada (não testada ainda no Codespace)
- `alsa_test.py`: roda no Codespace, sem ligar para ninguém. Mede o
  microfone antes da correção, instala `libasound2-plugins` + `alsa-utils`,
  escreve `~/.asoundrc` (default ALSA -> PulseAudio), e mede de novo
  tocando um tom no `mic_in` — se o RMS subir, o microfone virtual está
  chegando no Chromium e o Lucas vai ser ouvido.
- `setup.sh`: agora instala `libasound2-plugins alsa-utils` e escreve o
  `~/.asoundrc` (para instalações futuras).

## Próximo passo
Rodar no Codespace: `bash start_audio.sh && ./venv/bin/python alsa_test.py`
e ler o `VERDICT` no `alsa_test_result.json`. Se der FIXED, a próxima
ligação de teste para a Heidi (só quando ela disser) deve sair com voz.
Se der NOT FIXED, o próximo suspeito é o Chromium não usar nem ALSA nem
PulseAudio nesse ambiente — aí o plano B é o dispositivo falso com o
arquivo reestruturado (silêncio + pitch) ou outro navegador.
