# lowlat-capture

*[English](README.md)*

Ferramentas para **medir e reduzir o atraso de placas de captura HDMI USB (UVC) no Windows**, para
jogar um console no monitor do PC através da placa de captura. O primeiro alvo são as placas da
classe MacroSilicon MS2131 (`USB\VID_345F&PID_2131`, aparecem como "USB3 Video"), usadas com OBS
Studio, Veyra e PushFPS.

## Por que este projeto existe

Uma placa de captura de baixa latência boa custa caro no Brasil, e para muita gente ela está fora
de alcance. As placas baratas com MS2130/MS2131 são fáceis de achar, mas atrasam a imagem o
bastante para atrapalhar quem joga por elas. Este projeto mede esse atraso com precisão, explica de
onde ele vem e procura tirar o máximo dessas placas baratas. Faço isso para mim e para a comunidade
brasileira, e todo o resultado é aberto. Um motivo pessoal também: jogar GTA VI, que roda a 30 fps no
PlayStation 5 (aqui, um PS5 modelo base, o primeiro "fat", com leitor de disco), com imagem melhor e
mais fluidez, usando a geração de quadros e o upscaling do PC.

Nada aqui substitui nem altera drivers do Windows.

> **⚠️ Aviso: use por sua conta e risco.** As ferramentas de firmware (`tools/fw-probe/`) leem e
> podem **gravar** a memória da placa. O mau uso, uma imagem errada ou uma gravação interrompida pode
> **inutilizar a placa de vez**. Tudo aqui foi testado em **uma única placa**, a de referência
> abaixo, com um único build de firmware (`Apr 09 2025`), e em nenhuma outra. Placas com o mesmo
> chip podem ter outro firmware ou outro hardware. O autor **não se responsabiliza** por nenhum dano,
> perda da placa ou qualquer outro prejuízo: quem usar estas ferramentas faz isso por conta e risco
> próprios. O software é fornecido "como está", sem garantia (veja a [licença](LICENSE)). As
> ferramentas de medição (`lowlat-probe`, `tools/usb-probe`) só leem e não alteram a placa.

## Como eu conduzo o projeto: princípios de engenharia e o papel da IA

A IA escreve boa parte do código e das análises deste projeto, mas nada aqui é feito no improviso.
O problema, as metas, a arquitetura, os critérios de aceite e as regras de qualidade são meus, e a
IA trabalha dentro deles. São as mesmas regras que aplico no meu trabalho profissional, e cada uma
pode ser conferida no próprio repositório:

1. **Medir antes de afirmar.** Um ganho só conta com medição real: antes e depois, no mesmo PC,
   porta e configuração, com mediana e percentis (nunca um número solto) e sem o aquecimento. Quando
   não há ganho mensurável, isso é relatado assim. O [CONTRIBUTING](CONTRIBUTING.md) exige
   resultados antes/depois do `lowlat-probe`, e os registros brutos ficam em
   [`docs/evidence/`](docs/evidence/), inclusive as tentativas que falharam (FW4.5 e FW4.5b).
2. **Todo teste começa de uma instalação limpa.** Uma configuração que sobrou de um teste anterior
   pode fazer um resultado parecer melhor ou pior do que é: um falso positivo. Por isso, antes de
   cada teste de configurações de um app (o PushFPS incluído), o app volta às configurações que tem
   logo depois de instalado, só as configurações em teste são alteradas, e só então o teste roda. O
   que foi alterado fica escrito junto do resultado. Pelo mesmo motivo, o PushFPS foi desinstalado
   do PC de medição em 28 de novembro de 2026, e cada teste parte de uma instalação nova.
3. **Mais de um instrumento para o mesmo número.** O loopback mede a placa. O celular a 240 fps mede
   a luz que sai da tela. O `lowlat-view` mede a si mesmo. Um instrumento novo só passa a valer
   depois de conferido contra a referência física.

   Para o lado do PC, escolhi o [PresentMon](https://github.com/GameTechDev/PresentMon) (Intel,
   código aberto). Ele lê os eventos de apresentação que o próprio Windows registra (ETW), então não
   depende do que um aplicativo diz sobre si mesmo, e funciona igual em qualquer aplicativo: o
   nosso, o PushFPS, o OBS. Ele responde o que nem o celular nem o aplicativo conseguem: se o quadro
   passou pelo compositor da área de trabalho (DWM) ou foi direto para a tela (flip independente),
   se o vsync e o tearing estavam ligados, e quanto tempo levou do `Present` até a tela. Foi assim
   que os ~25 ms que o PushFPS acrescenta foram separados em partes antes de qualquer mudança de
   código.
4. **Portões antes de qualquer passo irreversível.** Antes de gravar a flash, nesta ordem:
   - backup conferido por SHA-256;
   - experimento volátil no hardware (o buffer único foi provado em RAM antes do FW4.5c);
   - testes num simulador 8051;
   - revisão independente por outro modelo, que recebe só o código e não as conclusões de quem o
     escreveu;
   - e, por fim, a minha aprovação de cada gravação.
5. **Pronto só com evidência.** Nada é dado como concluído com algo pendente. O que não foi
   verificado é dito com essas palavras (por exemplo, "a confirmar com o celular").
6. **Genérico, não feito para a minha bancada.** As decisões em tempo de execução vêm do que o
   sistema informa (suporte a tearing, saída de vídeo, taxa de atualização), não de valores fixos da
   minha máquina. A placa de referência é um instrumento de medição. O que só foi testado nela está
   escrito como tal, a começar pelo aviso no topo deste README.
7. **Arquitetura com responsabilidades separadas e orçamento definido.**
   - As ferramentas de medição só leem e nunca alteram a placa.
   - A captura é uma biblioteca compartilhada pelo `lowlat-probe` e pelo `lowlat-view`.
   - Cada saída tem um orçamento de atraso, e o [PLAN](docs/PLAN.md) traz as regras de seguir ou
     parar de cada fase. Uma saída não pode somar mais de 1 ms (p50) à leitura crua da placa; o
     visualizador soma 0,37 ms.
8. **Processo de time, mesmo num projeto pessoal.**
   - Git Flow (`develop` e `main`, uma branch por assunto, PRs pequenos) e Conventional Commits com
     DCO.
   - CI verde, C++20 com `/W4 /permissive-` e nenhum aviso.
   - Testes unitários para a lógica que decide resultados (decodificação dos selos e do relógio,
     gravador da flash, patches do firmware).
   - Código e commits em inglês; documentação em português e em inglês.
9. **Erros à vista.** Os erros da IA e como foram pegos estão listados em
   [Modelos de IA usados e os erros que eles cometeram](#modelos-de-ia-usados-e-os-erros-que-eles-cometeram),
   e não apagados do histórico.
10. **Custo e continuidade.** Cada passo é validado antes de esperar por ele, porque um teste que não
   começou não pode consumir horas de agente. O aprendizado de cada etapa (números, armadilhas,
   procedimentos) vai para uma memória do projeto, o
   [ai-memory](https://github.com/akitaonrails/ai-memory), para que qualquer sessão, de qualquer
   agente, continue sem perder contexto.
11. **Testar o caso real, não só o caso fácil.** As medições reproduzem o uso pretendido do
   projeto: jogar GTA VI num PlayStation 5 modelo base (o primeiro "fat", com leitor de disco), que
   roda o jogo a 30 fps num sinal de 60 Hz. Por isso o gerador também simula 30 fps de conteúdo
   (`lowlat-probe gen --content-fps 30`), e uma configuração só é recomendada depois de medida nesse
   cenário, não só no teste a 60 fps.

**Divisão do trabalho.**

| Quem | O que faz |
|---|---|
| Eu | O problema e a meta (20–35 ms da HDMI até a tela), as decisões de arquitetura e de escopo, os critérios de aceite, as regras de processo, a aprovação de todo passo irreversível, o hardware e os testes físicos |
| A IA | A pesquisa, a análise do firmware, a implementação, os testes, a execução das medições e o rascunho da documentação, sempre dentro dessas regras e com o resultado revisado antes de entrar no projeto |

## Placa de referência

A placa usada em todos os testes, comprada no Mercado Livre:
[Placa de Captura 4K USB 3.0 HD 60 fps Full HD 1080p, 8x Tech, preta](https://produto.mercadolivre.com.br/MLB-5724926550-placa-de-captura-4k-usb-30-hd-60-fps-full-hd-1080p-8x-tech-preto-_JM).
O link é só uma referência: não vendo nada e não tenho relação com o vendedor. Anúncios mudam e o
mesmo produto pode vir com outro chip, então confira o seu: no Gerenciador de Dispositivos, a placa
deve aparecer como "USB3 Video" com ID `USB\VID_345F&PID_2131` (MacroSilicon MS2131). Apesar do
"4K" no anúncio, ela captura no máximo 1080p60 (aceita entrada 4K e reduz).

### PC de referência e porta USB

Todos os números deste README foram medidos neste PC:

| Peça | O quê |
|---|---|
| Placa-mãe | Gigabyte B550M AORUS ELITE (BIOS FG) |
| CPU | AMD Ryzen 7 5700X (8 núcleos, 16 threads) |
| RAM | 32 GB DDR4 a 3600 MT/s (2 módulos) |
| Placa de vídeo | AMD Radeon RX 9070 XT (driver 32.0.32029.2010) |
| Monitor principal | Samsung QN90F de 43" (TV Neo QLED), 3840×2160 a 165 Hz, Modo Jogo ativado |
| Entrada da placa | Saída DisplayPort da RX 9070 XT → cabo DP para HDMI → entrada HDMI da placa, 1920×1080 a 60 Hz |
| Sistema | Windows 11 Pro Insider Preview, build 26320, só drivers do próprio Windows (`usbvideo.sys`), Frame Server no padrão do Windows |

**A placa fica numa porta USB traseira ligada direto na CPU**: o controlador xHCI AMD do próprio
Ryzen (`VEN_1022&DEV_149C`, ACPI `XHC0`, porta raiz 6), em SuperSpeed 5 Gbps. Não há chipset, hub,
painel frontal nem controladora extra entre a placa e a CPU. Um hub ou um controlador mais lento
acrescenta atraso e variação próprios, então só compare resultados na mesma porta. Use
[`tools/usb-probe/`](tools/usb-probe/) para ver em qual controlador e porta a sua placa está, e a
velocidade do link.

## O que já descobrimos

Na placa de referência (MS2131, firmware `Apr 09 2025`):

- **33 a 49 ms (média de ~41 ms)** da tela até o aplicativo, qualquer que seja a API (Media
  Foundation ou DirectShow), o formato (YUY2 ou MJPEG) ou o Frame Server. A própria placa define
  esse atraso.
- O motivo: o relógio de saída USB da placa não é travado no relógio da entrada HDMI, e entre os
  dois existe um buffer duplo. A fase entre eles deriva o tempo todo, o que soma de 0 a 16,7 ms
  (média de ~8 ms) e causa pequenas travadas.
- Com o PushFPS, o total da entrada HDMI até a luz na tela fica em ~62 ms.
- Com o nosso firmware modificado (FW4.5c: genlock e buffer único), a média da placa cai para
  **21,08 ms (−49 %)** e as travadas caem 87 %. Da HDMI até a luz na tela, com o PushFPS, o total
  cai de 62 para **46 ms**. Veja [Firmware modificado: resultados](#firmware-modificado-resultados).
- Uma fonte em **60,000 Hz** trava menos que uma em 59,94 Hz (2,7 contra 5,7–14,7 travadas por
  minuto), com o mesmo atraso médio. Veja [docs/tuning.md](docs/tuning.md).

### 60 Hz contra 59,94 Hz

"60 Hz" existe em dois sabores: 60,000 Hz exatos (comum em PCs) e 59,94 Hz (60 × 1000/1001, herança
da TV em cores NTSC de 1953, usado por TVs e consoles, como o PS5). A diferença é de um quadro a
cada ~16,7 segundos. Numa placa cujo relógio de saída não acompanha a entrada, cada vez que os
relógios se afastam um quadro inteiro ela repete ou descarta um quadro: a imagem dá uma travadinha
e o atraso pula até 16,7 ms.

### Capturar a 30 fps não ajuda (e piora)

Muita gente captura a 30 fps com essas placas, às vezes para usar geração de quadros e voltar aos
60. Medimos no loopback (3 minutos por medição, fonte em 60 Hz, placa recém-replugada; os valores
batem com uma primeira rodada feita antes):

| Captura | Atraso da placa (média) | p5 | p95 |
|---|---|---|---|
| 1080p60 YUY2 | 41,6 ms | 33,3 | 49,3 |
| **1080p30 YUY2** | **60,4 ms** | 52,2 | 66,3 |
| 1080p30 MJPEG | a placa entrega 60 fps assim mesmo (41,0 ms) | | |

A 30 fps a placa envia cada quadro no ritmo da saída, que passa a levar 33 ms em vez de 16,7: ela fica
~19 ms mais lenta. A geração de quadros (PushFPS, FSR, NVIDIA) interpola e precisa esperar o próximo
quadro real, que a 30 fps demora o dobro. Somando tudo, da HDMI até a luz na tela:

| Configuração | Total |
|---|---|
| 1080p60, sem geração de quadros | **62 ms** (medido; **46 ms** com o FW4.5c) |
| 1080p60 + geração 2x (60 → 120) | 72 ms (medido) |
| 1080p30 + geração 2x (30 → 60) | **~100 ms** (estimado) |

**Recomendação:** capture sempre em **1080p60**, mesmo para jogos que rodam a 30 fps (o próprio
PushFPS remove os quadros repetidos). A banda da USB e a GPU que sobram a 30 fps não viram menos atraso.
Detalhes e fontes em [docs/notes/1080p30-framegen.md](docs/notes/1080p30-framegen.md).

### Geração de quadros para um jogo a 30 fps: GTA VI no PS5, simulado

Um dos motivos deste projeto é jogar **GTA VI**, que roda a 30 fps no PlayStation 5, com imagem melhor e
movimento mais fluido. O console usado é um **PS5 modelo base, o primeiro "fat", com leitor de disco**.
Até dar para medir com o jogo, ele é simulado: `lowlat-probe gen --content-fps 30` segura cada quadro por
duas atualizações do sinal de 60 Hz, como um jogo a 30 fps, e o PushFPS recebe 30 quadros novos por
segundo no modo "60→30".

PushFPS com geração de quadros 2X (30 → 60), upscaling FSR 4.1 de 1080p para 4K, "Menor latência", tela
cheia; RX 9070 XT, TV 4K 165 Hz com VRR; cada execução a partir de instalação limpa. Atraso só no PC (a
placa e a TV vêm por cima):

| Geração de quadros | Jogo a 30 fps (simulação do GTA VI) | Jogo a 60 fps | GPU (30 fps) |
|---|---|---|---|
| **FSR 4** | **24,7 ms**, 60 fps regulares | 16,6–16,8 ms, estável | 22 % |
| FSR 3.1 | 24,6–24,7 ms, 60 fps regulares | 16,0–18,1 ms, numa execução perdeu a maior parte dos quadros gerados | 22 % |
| AMD FRC | 25,3–25,6 ms, 60 fps regulares | 14,8–19,7 ms, numa execução perdeu a maior parte dos quadros gerados | 13 % |

- Um jogo a 30 fps custa ~8 ms a mais que um a 60 fps: o quadro real espera mais pelo gerado.
- A 30 fps os três ficam a menos de 1 ms um do outro; a 60 fps o FSR 4 é o mais estável. Ponto de
  partida recomendado: **upscaling FSR 4 com geração de quadros FSR 4**, como jogado com o GTA VI abaixo (o
  teste de qualidade de imagem abaixo favorece o FSR 3.1 numa cena sintética; o FSR 3.1 não foi jogado).
- Qualquer coisa por cima da imagem em tela cheia (outra janela, uma notificação, a barra de controle) faz
  o Windows compor: de 0,4 para ~15 ms entre o Present e a tela.

**Qualidade de imagem.** O `lowlat-probe gen --motion PX` desenha uma cena em movimento (uma cidade ao pôr
do sol que desliza como um giro de câmera, com um objeto se movendo por cima) sob os mesmos carimbos e
relógio, na mesma velocidade em pixels por segundo a 30 ou a 60 fps. O próprio teste de qualidade de
quadro do PushFPS retém um de cada dois quadros reais e compara o quadro gerado com ele; o número é o
**ganho sobre uma mistura simples** dos dois quadros reais (maior é melhor; abaixo de 0 o método é pior
que misturar). As linhas abaixo têm o intervalo e o movimento de um **jogo a 30 fps jogando** (3 execuções
cada, todas a partir de instalação limpa):

| Geração de quadros | Giro de câmera moderado (960 px/s) | Giro de câmera rápido (2880 px/s) |
|---|---|---|
| FSR 4 | +0,34 dB | +0,13 dB |
| **FSR 3.1** | **+0,83 dB** | **+0,79 dB** |
| AMD FRC | +0,87 dB | −0,06 dB (mais pixels ruins) |

- Nessa cena sintética o FSR 3.1 faz a melhor imagem com o mesmo atraso do FSR 4, e o FSR 4 é o mais fraco
  dos três. A cena não é um jogo (os carimbos e o relógio mudam a cada quadro), então o teste com o GTA VI
  compara a geração de quadros **FSR 4 e FSR 3.1**, as duas com upscaling FSR 4.
- As diferenças ficam abaixo de 1 dB; com o dobro do intervalo, todo método fica abaixo da mistura no giro
  rápido.

**Jogado com o GTA VI no PS5.** A mesma cadeia com o jogo de verdade (geração de quadros FSR 4 2X, upscaling
FSR 4.1 para 4K, "60→30", tela cheia), três configurações em sequência, pelo log do PushFPS:

| Configuração | Captura → Present (p95 por segundo, mediana) | Present → tela p50 / p95 | Menor taxa de quadros |
|---|---|---|---|
| FPS do jogo 60, alvo 120, Menor latência desligado | 33,3 ms | 1,22 / 6,17 ms | 29 |
| FPS do jogo 30, alvo 60, Menor latência ligado | 35,3 ms | 0,51 / 0,86 ms | 53 |
| **FPS do jogo 30, alvo 120, Menor latência ligado** | **25,7 ms** | **0,49 / 0,85 ms** | **54** |

- A última é a que ficou: a mais baixa e a mais estável, igual ao jogo a 30 fps simulado (24,7 ms), e o dono
  achou melhor jogando e gostou da imagem. O alvo de exatamente 60 pareceu e mediu pior. O FSR continua
  parando em 2X, então o alvo 120 dá 60 quadros por segundo.
- **Por que o alvo 60 custava mais (medido depois, com o gerador).** Duas causas no PushFPS, as duas
  corrigidas no eumarcodev/PushFPS (pull request #6): um limite de 60 sobre quadros que já são 60 prendia
  cada quadro à fase do primeiro Present da sessão (de 0 a 16,7 ms, um valor diferente em cada sessão:
  quadros reais de 24,9 a 30,6 ms contra 24,8 ms com 120), e o número por segundo de onde saem estas medidas
  guardava 40 s de histórico, incluindo os segundos do início (marcava 33,7 a 42,6 ms enquanto os quadros
  levavam 25 a 31). Com a correção os dois alvos levam 24,3 a 24,6 ms e o número bate. A predefinição de GTA VI
  agora faz toda essa configuração em um clique (pull request #7).

| Alvo (jogo a 30 fps, FSR 4 2X) | Quadros reais, p50 por execução, antes | Depois da correção |
|---|---|---|
| 120 | 24,7–24,9 ms | 24,3–24,4 ms |
| 60 | 24,9, 26,0, 27,1, 30,6 ms | 24,4–24,6 ms |

- **A versão lançada (eumarcodev/PushFPS 4.5.9.2) medida de novo a partir de uma instalação limpa:** os dois
  alvos 24,3–24,7 ms de p50, PresentMon em Independent Flip a 60 fps em todas as execuções. O alvo de 120 não
  mudou (um limite de 120 nunca é alcançado por 60 quadros por segundo); só o número por segundo dele passou a
  ler o atraso real. A predefinição de GTA VI faz tudo em um clique e mede 25,3 ms de p50. As suas 3 áreas de HUD,
  medidas sozinhas em pares alternados, custam cerca de 0,5 ms (+0,4 a +0,5 ms de p50 nos 4 pares, trabalho da
  GPU: continua em Independent Flip).
- **O PS5 com GTA VI na versão lançada** (câmera girando numa velocidade só, 4 execuções de cada): alvo 60 25,6–27,1 ms
  de p50, alvo 120 25,5–28,4 ms, p95 por volta de 35 ms nos dois (um segundo grupo de quadros reais cerca de
  10 ms depois, nos dois alvos). As áreas de HUD no jogo: cerca de 0,5 a 1 ms (p95 +0,5 a +1,0 ms nos 4 pares).
- **O segundo grupo eram os soluços do jogo** (uma imagem por 3 atualizações, a seguinte por 1): dois em um segundo
  faziam o PushFPS esperar cerca de 8 ms a mais o segundo inteiro. Corrigido no eumarcodev/PushFPS 4.5.9.3
  (medido num build local do mesmo código): com o gerador soluçando (`lowlat-probe gen --hitch-every 4 --hitch-pair-ms 300`)
  p95 32,5 → 25,7 ms, sem mudança sem soluços; no PS5 os quadros lentos que não são o próprio quadro do soluço
  passaram de centenas por execução para 0–1, média 28,2–32,6 → 27,3–27,4 ms onde o jogo soluçou. Em 45 minutos
  de jogo na 4.5.9.3 lançada a fase do par passou de 30 ms em 3 % dos segundos com uns 24 soluços por minuto
  (9 % na 4.5.9 com 16) ([evidência](docs/evidence/pushfps-hitch-pair-phase-2026-11-29.md)).
- A geração de quadros FSR 3.1 não foi jogada (escolha do dono).

**O que mudou no PushFPS por causa destas medições** (eumarcodev/PushFPS, cada mudança medida antes de entrar):

| Versão | Mudança | Ganho medido |
|---|---|---|
| 4.5.9.2 | Um alvo de 60 não espera mais o teto de saída quando os quadros já chegam a 60 | Quadros reais p50 24,9–30,6 → 24,3–24,7 ms com alvo 60 (alvo 120 sem mudança) |
| 4.5.9.2 | O número por segundo de captura → Present olha 5 s para trás, não 40 s | O número mostra o atraso real (mostrava 33,7–42,6 ms para quadros de 25–31) |
| 4.5.9.2 | A predefinição de GTA VI aplica a configuração escolhida em um clique (remoção de duplicados, "60→30", upscaling, Latência mínima, 3 áreas de HUD) | Mesmo atraso que configurar à mão (25,3 ms de p50); as áreas de HUD custam 0,5 a 1 ms |
| 4.5.9.3 | Um soluço do jogo não segura mais o segundo seguinte cerca de 8 ms atrasado | Gerador soluçando: p95 32,5 → 25,7 ms; PS5: quadros lentos que não são o próprio quadro do soluço, de centenas por execução para 0–1 |

Detalhes (em inglês): [docs/evidence/pushfps-fg-amd-4k-2026-11-29.md](docs/evidence/pushfps-fg-amd-4k-2026-11-29.md),
[docs/evidence/pushfps-fg-quality-motion-2026-11-29.md](docs/evidence/pushfps-fg-quality-motion-2026-11-29.md),
[docs/evidence/pushfps-ps5-gta6-2026-11-29.md](docs/evidence/pushfps-ps5-gta6-2026-11-29.md),
[docs/evidence/pushfps-target-60-vs-120-2026-11-29.md](docs/evidence/pushfps-target-60-vs-120-2026-11-29.md).

## Firmware modificado: resultados

O MS2131 tem um núcleo 8051 que configura o caminho de vídeo. O firmware de fábrica ajusta a taxa
de saída olhando só para a taxa USB pedida, nunca para a entrada HDMI, e por isso a fase deriva. O
nosso firmware modificado acrescenta um **genlock**: uma rotina no laço principal do 8051 que mede
a fase entre a entrada e a saída e ajusta o comprimento da linha de saída (htotal) para mantê-la num
ponto fixo. A partir do FW4.4, ela liga sozinha quando a placa é conectada.

Loopback na placa de referência (MF YUY2 1080p60, fonte de 60 Hz, da tela até o aplicativo):

| Firmware | O que mudou | Média (ms) | p95 (ms) | Travadas/min | Média vs anterior | Média vs fábrica | p95 vs fábrica | Travadas vs fábrica |
|---|---|---|---|---|---|---|---|---|
| Fábrica (`Apr 09 2025`) | — | 41,60 | 49,34 | 6,3 | — | — | — | — |
| FW4.1 | Só a data do build | 39,63 | 48,85 | 6,3 | −4,7 % | −4,7 % | −1,0 % | 0 % |
| FW4.1b | Rotina adicionada, sem gancho | 41,45 | 49,25 | 9,0 | +4,6 % | −0,4 % | −0,2 % | +43 % |
| FW4.2 | Rotina ligada ao laço, genlock desligado | 42,25 | 48,66 | 1,3 | +1,9 % | +1,6 % | −1,4 % | −79 % |
| FW4.3 | Genlock ligado pela HID (volátil), ajustado | 35,98 | 37,67 | 0 | **−14,8 %** | −13,5 % | −23,7 % | −100 % |
| FW4.4 | Genlock ligado de fábrica, soak de 2 h | 36,45 | 40,90 | 1,0 | +1,3 % | −12,4 % | −17,1 % | −84 % |
| **FW4.5c** | **Buffer único + genlock com alvo 30, soak de 20 min** | **21,08** | **22,20** | **0,8** | **−42,2 %** | **−49,3 %** | **−55,0 %** | **−87 %** |

- **Do FW4.1 ao FW4.2 a placa se comporta como a de fábrica.** O genlock está desligado em todos
  eles. As diferenças entre eles, travadas incluídas, vêm da fase livre caindo em pontos diferentes
  a cada medição, não do firmware.
- **O ganho vem do genlock (FW4.3).** São cerca de 5 ms a menos na média, os piores quadros ficam
  bem mais perto da média e as travadas quase somem.
- **O FW4.4 mantém esse ganho sem o PC fazer nada.** Num soak de 2 h
  (431.950 quadros), a média de cada janela de 10 minutos ficou entre 35,95 e 36,99 ms, sem nenhum
  reinício da placa. A leitura da flash depois dos testes saiu idêntica byte a byte.
- Do FW4.1 ao FW4.3 os números são de uma medição de 3 minutos; o FW4.4 é uma medição de 2 h. O
  FW4.3 e a fábrica rodaram em tela cheia exclusiva; a maior parte do FW4.4 rodou numa janela sem
  borda, o que pode explicar parte do p95 maior. Uma medição de 3 minutos do FW4.4 em tela cheia
  exclusiva deu 36,56 / 39,88 ms e 1,0 travada por minuto.
- **Outras entradas:** uma fonte de 59,94 Hz dá o mesmo resultado (média de 36,6–37,1 ms). A entrada
  4K também é travada (36,85 ms). A entrada 720p fica como a de fábrica (o genlock só roda com
  entrada 1080p).
- **FW4.5c (o resultado final até agora): buffer único.** Os dois buffers de quadro apontam para a
  mesma memória, e o genlock mantém o leitor logo atrás do escritor. Num soak de 20 minutos (71.998
  quadros) a média é **21,08 ms (−49 % contra a de fábrica)**, p50 20,83 e p95 22,20, sem nenhum
  reinício da placa e sem o buffer único ser devolvido durante uma medição. A 59,94 Hz dá 21,72 ms
  (p95 30,60), em MJPEG 21,34 ms, e depois de uma entrada 720p a placa volta sozinha ao buffer
  único. Com entrada 720p a placa fica em buffer duplo, com latência parecida com a de fábrica
  (40,3 ms), porque o genlock não roda nesse modo
  ([evidência](docs/evidence/fw4-5-single-buffer-2026-11-28.md)).
- **Limites conhecidos do FW4.5c:** por ~1–1,6 s depois de o vídeo começar, podem sair alguns
  quadros antigos (o buffer único liga antes de a fase chegar ao alvo). Uma fonte que não esteja a
  60 nem a 59,94 Hz (por exemplo consoles retrô a ~59,7 Hz) deixa o buffer único ligado com a fase
  girando, o que pode rasgar a imagem; `genlock_ctl.py sbmode 0` desliga o buffer único (volátil).
- **Da HDMI até a luz na tela (teste com celular, PushFPS):** **46 ms** com o FW4.5c, contra 62 ms
  com o firmware de fábrica (−16 ms, −26 %). A parte da placa agora é ~21 ms; os ~25 ms restantes
  são o PushFPS, a composição do Windows e a espera pela atualização do monitor
  ([evidência](docs/evidence/phone-test-fw45c-2026-11-28.md)).
- **Ainda não testado:** um console de verdade (PS5).

Detalhes: [FW4.3](docs/evidence/fw4-3-genlock-tuning-2026-11-28.md),
[FW4.4](docs/evidence/fw4-4-genlock-on-2026-11-28.md), plano e regras de cada etapa em
[docs/fw4-plan.md](docs/fw4-plan.md) (em inglês).

> **Atenção:** gravar firmware pode inutilizar a placa. Não grave nada sem um backup verificado, e
> só use imagens feitas para o build exato do seu firmware. Testado em uma única placa; use por sua
> conta e risco (veja o aviso no topo).

## O que tem no repositório

| Caminho | O quê |
|---|---|
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | **Roadmap** (em inglês): os próximos passos e o que depende de o projeto ter adesão |
| [`docs/PLAN.md`](docs/PLAN.md) | Plano do projeto: achados, método, fases, regras de seguir ou parar |
| [`docs/measurement.md`](docs/measurement.md) | Como medir o atraso da captura com o `lowlat-probe` |
| [`docs/tuning.md`](docs/tuning.md) | Quais ajustes importam, com os efeitos medidos |
| [`docs/evidence/`](docs/evidence/) | O que foi observado no PC de referência |
| [`tools/usb-probe/`](tools/usb-probe/) | Lê os descritores USB/UVC da placa (somente leitura) |
| [`tools/fw-probe/`](tools/fw-probe/) | Leitura de registradores e backup da flash do MS2131 pela HID |
| [`src/probe/`](src/probe/) | `lowlat-probe`: gerador de quadros marcados + analisador da captura; os backends de captura (`lowlat_capture`) |
| [`src/viewer/`](src/viewer/) | `lowlat-view`: visualizador de baixa latência (flip model, tearing, apresenta assim que o quadro chega) que mede a si mesmo |

## Como compilar

Requisitos: Windows 10/11 e Visual Studio 2022 (carga "Desenvolvimento para desktop com C++", que
inclui CMake e Ninja).

No "Developer PowerShell for VS 2022":

```powershell
cmake --preset release
cmake --build --preset release
ctest --preset release
```

Os executáveis ficam em `build/release/src/probe/lowlat-probe.exe` e
`build/release/src/viewer/lowlat-view.exe`. Para jogar pela placa com o menor atraso, rode
`lowlat-view` (tela cheia no monitor principal; Esc fecha; `lowlat-view --help` mostra as opções).

Para medir a sua placa, siga
[docs/measurement.md](docs/measurement.md) (em inglês). O teste básico é ligar uma saída da placa de
vídeo na entrada HDMI da placa de captura e rodar `lowlat-probe run --output 1`.

## Próximos passos

O roadmap completo está em [docs/ROADMAP.md](docs/ROADMAP.md). Em resumo:

- **Agora:** testar o FW4.5c com um console de verdade (o PS5). Da HDMI até a luz na tela são
  46 ms com o FW4.5c e o PushFPS. Com o nosso visualizador (`lowlat-view`), o lado do PC cai de
  ~25 para ~3 ms: da HDMI até a luz na tela são **25 ms** (celular, mediana), dentro da meta de
  20–35 ms ([evidência](docs/evidence/viewer-2026-11-28.md)). Depois vem o mesmo trabalho num fork do
  PushFPS, com um PR para o projeto original.
- **Depois, só se o projeto tiver adesão** da comunidade **e** o resultado na placa atual for bom no
  uso do dia a dia: comprar placas de vendedores diferentes (Mercado Livre, Shopee, AliExpress) e um
  gravador SPI para testar mais chips e firmwares, e fazer um aplicativo simples para quem não tem
  conhecimento de hardware.

**As melhorias do PushFPS são desenvolvidas, testadas e lançadas no meu fork,
[eumarcodev/PushFPS](https://github.com/eumarcodev/PushFPS).** Para testá-las, use as versões do
fork. Cada mudança também é oferecida ao projeto original
([DosukaSOL/PushFPS](https://github.com/DosukaSOL/PushFPS)) como pull request. Quando uma for
mesclada lá, aviso aqui.

## Contribuir

Relatos de outras placas são muito bem-vindos: a saída do `tools/usb-probe` mais uma medição com o
`lowlat-probe`. Veja [CONTRIBUTING.md](CONTRIBUTING.md). Issues e pull requests podem ser em
português.

## Agradecimentos

- **Daniel ([danilobreda](https://github.com/danilobreda))**, pelo projeto
  [ms2131-1440p-firmware](https://github.com/danilobreda/ms2131-1440p-firmware). As notas dele sobre
  o MS2131 (mapa de registradores, buffer duplo, protocolo HID e o primeiro genlock em firmware
  nessa placa) foram a principal referência da pesquisa de firmware deste projeto. Muito obrigado!
- [Steve Markgraf (steve-m)](https://github.com/steve-m), pelo
  [ms213x_flash](https://github.com/steve-m/ms213x_flash), o protocolo de leitura e gravação da flash.
- [BertoldVdb](https://github.com/BertoldVdb), pelo
  [ms-tools](https://github.com/BertoldVdb/ms-tools), a pesquisa pioneira nos chips MS21xx.

## Referências

O que usamos para entender como o chip funciona:

| Referência | O que tiramos dela |
|---|---|
| [danilobreda/ms2131-1440p-firmware](https://github.com/danilobreda/ms2131-1440p-firmware): [README](https://github.com/danilobreda/ms2131-1440p-firmware/blob/main/README.md), [docs/details.md](https://github.com/danilobreda/ms2131-1440p-firmware/blob/main/docs/details.md) e [tools/ms2131_flash.py](https://github.com/danilobreda/ms2131-1440p-firmware/blob/main/tools/ms2131_flash.py) | Caminho do vídeo no chip (pré-escalador → memória de quadros com buffer duplo → escalador de saída → USB), mapa de registradores (temporização de saída `0xF622`/`0xF620`, janelas do buffer `0xF584`–`0xF596`, PLL da DRAM, divisor do pixel clock `0xF006`), sinais de fase `0xE160`/`0xF1AC`, formato da imagem do firmware (cabeçalho `3C C3`, checksums), protocolo HID e o primeiro genlock em firmware num MS2131 |
| [steve-m/ms213x_flash](https://github.com/steve-m/ms213x_flash) | Protocolo de leitura e gravação da flash SPI pela HID (base da ferramenta do danilobreda e da nossa `flash_backup.py`) |
| [BertoldVdb/ms-tools](https://github.com/BertoldVdb/ms-tools) | Arquitetura 8051 + ROM + flash externa dos MS21xx, comandos HID de fábrica (`B5`/`B6` XDATA, `C5`/`C6` SFR, `F7` flash), identificação do chip por `0xF800` e configuração dos pinos SPI |
| [steve-m/ms2130_patcher](https://github.com/steve-m/ms2130_patcher) | Exemplo de patch de registradores de imagem (nitidez, escala) no MS2130 |
| [Starainrt/ms213x-rename](https://github.com/Starainrt/ms213x-rename) | Confirma que MS2130 e MS2131 compartilham o formato de firmware (EDID embutido) |

O repositório `sandbox-pokhara/ms21xx-firmware-research`, citado no plano original, não existe mais
(HTTP 404 em 2026-11-28).

## Ferramentas usadas na análise

- **[REA (reverse-engineer-anything)](https://github.com/morluto/rea)**, versão 6.7.0
  (`rea-agents`): é a camada de engenharia reversa usada pelo agente de IA deste projeto. Com ela
  diagnosticamos o ambiente (`doctor`), confirmamos que o Ghidra e o JDK estavam prontos e
  registramos o servidor MCP no Claude Code (`setup`). O carregador de binário cru da REA 6.7.0
  ainda não aceita 8051, e as ferramentas de firmware dela dependem do Binwalk no Linux. Por isso a
  desmontagem rodou no mesmo Ghidra que a REA usa, direto em modo headless.
- **[Ghidra](https://github.com/NationalSecurityAgency/ghidra) 12.1.4**, linguagem
  `8051:BE:16:default`, com o script
  [`tools/fw-probe/ghidra/ExportMs213x.java`](tools/fw-probe/ghidra/ExportMs213x.java): desmonta a
  partir dos vetores de interrupção e exporta o código decompilado e a listagem (943 funções).
- **Python 3 (só a biblioteca padrão) + `ctypes`** com a API HID do Windows (`hid.dll`,
  `setupapi.dll`): leitura de registradores e backup da flash, sem instalar pacotes
  ([`tools/fw-probe/`](tools/fw-probe/)).
- **[Claude Code](https://claude.com/claude-code)**, o agente de IA que executou a pesquisa, a
  análise e a documentação junto com o autor.
- **[PresentMon](https://github.com/GameTechDev/PresentMon) 2.6.0** (Intel, versão de console,
  assinada): modo de apresentação, vsync e tearing, e o tempo do `Present` até a tela, em qualquer
  aplicativo.
- **[ai-memory](https://github.com/akitaonrails/ai-memory) 3.4.7**, de Fabio Akita: memória de longo
  prazo do agente. Guarda as regras do projeto, os números medidos, as armadilhas e os procedimentos,
  e faz a passagem de contexto de uma sessão para a próxima.

## Modelos de IA usados e os erros que eles cometeram

Este projeto é feito com IA, e queremos deixar claro como.

**Modelos**
- **Claude Opus 5.5** (`claude-opus-5-5`), no [Claude Code](https://claude.com/claude-code): o
  agente principal, trabalhando junto com o autor. Fez a pesquisa, a análise do firmware, o código
  (`lowlat-probe`, `tools/fw-probe/`, os patches de firmware), os testes no simulador, as medições
  no hardware e a documentação. Os commits dele têm a linha `Co-Authored-By: Claude Opus 5.5`.
  Agentes auxiliares no mesmo modelo fizeram partes da análise estática.
- **Claude Fable 5.2** (`claude-fable-5-2`): revisões independentes, só de leitura, e verificações
  de funcionamento das imagens de firmware antes de cada gravação na flash. Recebeu só o código,
  não as conclusões do agente principal.

**O que fica com o autor:** todas as decisões, a aprovação de cada gravação na flash, conectar e
replugar a placa, a conferência visual da imagem e o próprio hardware.

**Todos os números deste README foram medidos** na placa de referência. Os registros brutos estão em
[`docs/evidence/`](docs/evidence/).

**Erros que a IA cometeu e como foram pegos:**
- **Gravador de flash (antes do FW4.1b):** a simulação dos testes zerava o contador de gravação de
  página do firmware a cada relatório, coisa que o firmware de verdade não faz. Isso escondia um
  defeito que podia deslocar todas as gravações seguintes. Foi achado ao reforçar o gravador e
  corrigido no `flash_write.py` (PR #2), com a simulação acertada.
- **Testes sem supervisão do FW4.4:** as medições de 59,94 Hz, 720p e 4K rodaram com a
  configuração errada e não valeram, e a IA primeiro culpou a tela bloqueada. A causa real era a
  trava de foco do Windows: a partir da segunda medição, o gerador caía sem aviso numa janela sem
  borda a 60 Hz. Foi descoberto nos testes repetidos com o autor presente. O probe foi corrigido e
  os testes foram refeitos ([evidência](docs/evidence/fw4-4-genlock-on-2026-11-28.md)).
- **E2 (leitura rápida):** a análise estática sugeriu htotal 2000. Isso quebra o mínimo do próprio
  firmware (a linha terminaria antes da área ativa). Foi pego na leitura dos registradores ao vivo
  (E0), feita antes do teste, que usou 2120.
- **Primeira versão do FW4.5:** foi gravada na placa com uma regra de devolução do buffer único
  sensível demais, e no hardware ele alternava a cada poucos segundos. O projeto passou em 52 testes
  no simulador, mas o simulador não modelava o quadro atrasado que a placa às vezes produz. Foi
  achado na primeira medição no hardware e isolado com testes voláteis. O FW4.5b, mais tolerante,
  ainda alternava cerca de 1,7 vez por minuto: depois de um quadro atrasado a fase anda de verdade,
  e as leituras de fase distantes ainda encerravam o buffer único. O FW4.5c não deixa mais as
  leituras de fase encerrarem o buffer único, e ele se mantém
  ([evidência](docs/evidence/fw4-5-single-buffer-2026-11-28.md)).
- **Linha de base do PushFPS (28 de novembro de 2026):** a IA mediu o PushFPS com as configurações
  que encontrou no PC e concluiu que a geração de quadros nunca chega a independent flip. Medido de
  novo na mesma noite a partir de uma instalação limpa, chega; a composição vinha de configurações
  que tinham sobrado. É por isso que existe o princípio de engenharia 2. A linha de base mantém os
  seus números com uma nota de correção
  ([evidência](docs/evidence/pushfps-clean-install-2026-11-28.md)).
- **Duas séries de testes ao mesmo tempo (29 de novembro de 2026):** para reiniciar a série de
  qualidade de imagem do PushFPS com uma cena nova, a IA parou a série em andamento com a ferramenta
  de tarefas em segundo plano, que encerrou só o shell de fora: o laço por baixo continuou. As duas
  séries passaram a abrir o PushFPS na mesma placa de captura e a disputar a mesma sessão do
  PresentMon; o dono viu duas janelas do PushFPS e pediu para reiniciar. Nenhum número desse trecho
  foi aproveitado. O executor agora fecha qualquer cópia do PushFPS do banco que tenha ficado aberta
  antes de cada execução e para com um arquivo `STOP` em vez de ser encerrado à força
  ([evidência](docs/evidence/pushfps-fg-quality-motion-2026-11-29.md)).
- **Uma causa deduzida de um campo do log (29 de novembro de 2026):** quando o dono achou a sessão no
  PS5 pior depois de uma mudança de configuração, a IA comparou os logs ainda com os segundos em que a
  geração de quadros não estava rodando (p95 de 0,0), o que fez a diferença parecer maior (27,4 → 35,4 ms
  em vez de 33,3 → 35,3), e culpou o alvo de 60 FPS com base num campo `[pacing] requested=` que na
  verdade é a fila de baixa latência. Ela corrigiu as duas coisas ao medir a configuração seguinte
  ([evidência](docs/evidence/pushfps-ps5-gta6-2026-11-29.md)).
- **Um número por segundo que não era por segundo (29 de novembro de 2026):** a comparação dos alvos 60 e
  120 no PS5 foi lida do `callbackToPresentReturnP95Ms` do PushFPS, que a IA tomou como um p95 por segundo;
  era o p95 dos últimos 40 s. Medindo a causa com o log por quadro, o número ficava de 8 a 15 ms acima dos
  quadros que descreve depois de um início. Na mesma noite um script também leu um log que o PushFPS tinha
  rotacionado e misturou execuções antigas em quatro resultados; foram descartados e refeitos com o log
  apagado antes de cada execução ([evidência](docs/evidence/pushfps-target-60-vs-120-2026-11-29.md)).
- **Um custo estimado de duas séries separadas (29 de novembro de 2026):** a IA escreveu que a predefinição de
  GTA VI custava cerca de 0,9 ms a mais que a mesma configuração feita à mão, "mais provavelmente pelas áreas de
  HUD", comparando 2 execuções da predefinição com uma série separada. O dono pediu para medir as áreas de HUD
  sozinhas; em pares alternados elas custam cerca de 0,5 ms, e o resto era variação entre as duas séries
  ([evidência](docs/evidence/pushfps-target-60-vs-120-2026-11-29.md)).
- **Um gerador de soluços que não soluçava (29 de novembro de 2026):** o primeiro `--hitch-every` da IA segurava uma
  imagem e atrasava tudo depois dela (o PushFPS via pares a 17 ms, não os 50 do console), e o relógio dele mudava
  na atualização repetida, então o PushFPS via uma imagem nova e nenhum soluço. Os dois apareceram porque as
  primeiras execuções não mostravam nada para corrigir; a primeira correção também não fazia nada, porque
  comparava o par com o próprio espaçamento. Cada um foi conferido no log antes de medir
  ([evidência](docs/evidence/pushfps-hitch-pair-phase-2026-11-29.md)).

## Licença

MIT, veja [LICENSE](LICENSE). Uma futura pasta de plugin do OBS será GPL-2.0-or-later, porque o OBS
é GPL, e terá o próprio arquivo de licença.

## Marcas registradas

Este projeto é totalmente independente. Ele não tem ligação com a Rockstar Games, a Take-Two
Interactive ou a Sony Interactive Entertainment, nem é endossado ou patrocinado por elas. Grand Theft
Auto, GTA e GTA VI são marcas registradas da Take-Two Interactive Software, Inc. (Rockstar Games);
PlayStation e PS5 são marcas registradas da Sony Interactive Entertainment Inc. Os nomes são usados só
para descrever o jogo e o console para os quais o projeto é testado. Nenhum conteúdo do jogo é usado: a
imagem de teste do `lowlat-probe gen --motion` é desenhada pelo próprio programa.
