[🇧🇷 Português](README.md) · 🇺🇸 English

# Pomar Screenshot

Screenshots and screen recordings with the Mac shortcuts, windows with shadow, the ⌘⇧5 bar and a floating thumbnail.

Part of **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, which brings the Mac way of working to any computer running Ubuntu 24.04, especially old Macs. Development happens in `pomar-os`; this repository is a copy synced on every release, for anyone who wants to study or reuse just this program. The interface is in Brazilian Portuguese (in Pomar OS this app is called **Captura de Tela**).

![Screenshot](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/captura-de-tela.webp)

## What it does

- ⌘⇧3 for the whole screen; ⌘⇧4 for an area, with its size shown; Space switches to a window, saved with rounded corners and a shadow
- ⌘⇧5 opens the bar: capture or record the screen, a window or an area; timer; where to save; microphone
- Add ⌃ to put the capture on the clipboard
- Floating thumbnail for 5 s: click to open, drag to drop it into another app, swipe to dismiss
- Mac-style file names: "Captura de Tela 2026-12-23 às 10.30.00.png"

## Shortcuts

| Shortcut | What it does |
|---|---|
| ⌘⇧3 | whole screen |
| ⌘⇧4 | area (Space: window) |
| ⌘⇧5 | capture and recording bar |
| ⌃ + shortcut | copy |

## Use

The easiest way is to install the whole of Pomar OS: see the [install guide](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALL.en.md).

To study or run just this program on Ubuntu 24.04 with KDE Plasma 5, the code is in `src/` (with `src/comum/`, the library shared by the apps). Dependencies for each app are listed in step `75-macos.sh` of pomar-os.

The names shown on screen come from the brand package (`src/comum/marca.py`).

## Tests

The `teste_*.py` files run headless (`QT_QPA_PLATFORM=offscreen`) with fake data and services.

## License and authors

GPL-3.0. Created by **Alan Grossi** and **Claude** (Anthropic), 2026.

