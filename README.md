🇧🇷 Português · [🇺🇸 English](README.en.md)

# Pomar Captura de Tela

Capturas e gravações de tela com os atalhos do Mac, janela com sombra, barra do ⌘⇧5 e miniatura flutuante.

Faz parte do **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, que dá o jeito do Mac a qualquer computador com Ubuntu 24.04, principalmente aos Macs antigos. O desenvolvimento acontece no `pomar-os`; este repositório é uma cópia sincronizada a cada versão, para quem quer estudar ou reaproveitar só este programa.

![Captura de Tela](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/captura-de-tela.webp)

## O que faz

- ⌘⇧3 tela inteira; ⌘⇧4 área com as medidas; Espaço passa para janela, salva com cantos arredondados e sombra
- ⌘⇧5 abre a barra: capturar ou gravar tela, janela ou área; temporizador; onde salvar; microfone
- Com ⌃, a captura vai para a área de transferência
- Miniatura flutuante por 5 s: clique abre, arrastar solta em outro app, deslizar dispensa
- Nomes como no Mac: "Captura de Tela 2026-12-23 às 10.30.00.png"

## Atalhos

| Atalho | O que faz |
|---|---|
| ⌘⇧3 | tela inteira |
| ⌘⇧4 | área (Espaço: janela) |
| ⌘⇧5 | barra de captura e gravação |
| ⌃ + atalho | copiar |

## Usar

O jeito mais simples é instalar o Pomar OS inteiro: veja o [guia de instalação](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALAR.md).

Para estudar ou rodar só este programa num Ubuntu 24.04 com KDE Plasma 5, o código está em `src/` (com `src/comum/`, a biblioteca comum dos apps). As dependências de cada app estão na etapa `75-macos.sh` do pomar-os.

Os nomes que aparecem na tela vêm do pacote de marca (`src/comum/marca.py`).

## Testes

Os arquivos `teste_*.py` rodam sem tela (`QT_QPA_PLATFORM=offscreen`), com dados e serviços falsos.

## Licença e autores

GPL-3.0. Criado por **Alan Grossi** e **Claude** (Anthropic), 2026.

