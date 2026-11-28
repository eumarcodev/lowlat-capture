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
brasileira, e todo o resultado é aberto.

Nada aqui substitui nem altera drivers do Windows.

## O que já descobrimos

Na placa de referência (MS2131, firmware `Apr 09 2025`):

- **33 a 49 ms (média de ~41 ms)** da tela até o aplicativo, qualquer que seja a API (Media
  Foundation ou DirectShow), o formato (YUY2 ou MJPEG) ou o Frame Server. A própria placa define
  esse atraso.
- O motivo: o relógio de saída USB da placa não é travado no relógio da entrada HDMI, e entre os
  dois existe um buffer duplo. A fase entre eles deriva o tempo todo, o que soma de 0 a 16,7 ms
  (média de ~8 ms) e causa pequenas travadas.
- Com o PushFPS, o total da entrada HDMI até a luz na tela fica em ~62 ms.
- Uma fonte em **60,000 Hz** trava menos que uma em 59,94 Hz (2,7 contra 5,7–14,7 travadas por
  minuto), com o mesmo atraso médio. Veja [docs/tuning.md](docs/tuning.md).

### 60 Hz contra 59,94 Hz

"60 Hz" existe em dois sabores: 60,000 Hz exatos (comum em PCs) e 59,94 Hz (60 × 1000/1001, herança
da TV em cores NTSC de 1953, usado por TVs e consoles, como o PS5). A diferença é de um quadro a
cada ~16,7 segundos. Numa placa cujo relógio de saída não acompanha a entrada, cada vez que os
relógios se afastam um quadro inteiro ela repete ou descarta um quadro: a imagem dá uma travadinha
e o atraso pula até 16,7 ms.

## Pesquisa de firmware (em andamento)

O MS2131 tem um núcleo 8051 que configura o caminho de vídeo. A fase FW investiga se um firmware
modificado consegue **travar a saída na entrada (genlock)**, o que tiraria a deriva de fase e as
travadas. Até agora (somente leitura, nada foi gravado na placa):

- conseguimos ler a placa pela interface HID de fábrica e fazer backup da flash;
- o firmware de fábrica ajusta a taxa de saída uma vez por segundo, mas olhando só para a taxa USB
  pedida, nunca para a entrada HDMI;
- a placa tem os sinais de quadro de entrada e de saída de que um genlock precisa.

Detalhes em [docs/evidence/fw1-research-2026-11-28.md](docs/evidence/fw1-research-2026-11-28.md) e
[docs/evidence/fw2-analysis-2026-11-28.md](docs/evidence/fw2-analysis-2026-11-28.md). O plano e as
regras de cada etapa estão em [docs/PLAN.md](docs/PLAN.md).

> **Atenção:** gravar firmware pode inutilizar a placa. Não grave nada sem um backup verificado, e
> só use imagens feitas para o build exato do seu firmware.

## O que tem no repositório

| Caminho | O quê |
|---|---|
| [`docs/PLAN.md`](docs/PLAN.md) | Plano do projeto: achados, método, fases, regras de seguir ou parar |
| [`docs/measurement.md`](docs/measurement.md) | Como medir o atraso da captura com o `lowlat-probe` |
| [`docs/tuning.md`](docs/tuning.md) | Quais ajustes importam, com os efeitos medidos |
| [`docs/evidence/`](docs/evidence/) | O que foi observado no PC de referência |
| [`tools/usb-probe/`](tools/usb-probe/) | Lê os descritores USB/UVC da placa (somente leitura) |
| [`tools/fw-probe/`](tools/fw-probe/) | Leitura de registradores e backup da flash do MS2131 pela HID |
| [`src/probe/`](src/probe/) | `lowlat-probe`: gerador de quadros marcados + analisador da captura |

## Como compilar

Requisitos: Windows 10/11 e Visual Studio 2022 (carga "Desenvolvimento para desktop com C++", que
inclui CMake e Ninja).

No "Developer PowerShell for VS 2022":

```powershell
cmake --preset release
cmake --build --preset release
ctest --preset release
```

O executável fica em `build/release/src/probe/lowlat-probe.exe`. Para medir a sua placa, siga
[docs/measurement.md](docs/measurement.md) (em inglês). O teste básico é ligar uma saída da placa de
vídeo na entrada HDMI da placa de captura e rodar `lowlat-probe run --output 1`.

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

## Licença

MIT, veja [LICENSE](LICENSE). Uma futura pasta de plugin do OBS será GPL-2.0-or-later, porque o OBS
é GPL, e terá o próprio arquivo de licença.
