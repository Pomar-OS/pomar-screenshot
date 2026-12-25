#!/usr/bin/env python3
"""Captura de Tela, como no macOS.

  macbook-captura --tela      ⌘⇧3   tela inteira
  macbook-captura --area      ⌘⇧4   arraste uma área; Espaço alterna para janela (com sombra; Option sem sombra)
  macbook-captura --janela          começa no modo janela
  macbook-captura --barra     ⌘⇧5   barra: tela, janela, área, gravar tela, gravar área, Opções
  --copiar                    (com ⌃) vai para a Área de Transferência em vez de arquivo
  macbook-captura --parar           para a gravação em andamento

Depois de capturar, a miniatura flutuante aparece no canto: clique abre, arraste solta o arquivo em outro app,
deslize para a direita para dispensar; botão direito tem Mostrar no Finder, Copiar e Apagar.
As opções da barra (Salvar em, Temporizador, Microfone, Miniatura, Ponteiro, Lembrar seleção) ficam em
~/.config/macbook-captura.json. Gravações pelo ffmpeg (x11grab), com o botão ■ na bandeja para parar.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime

try:
    import marca                      # comum/marca.py: nomes da marca ativa (Pomar, ou o pacote instalado)
except ImportError:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'comum'))
    import marca
try:
    import som                        # comum/som.py: sons do sistema (Ajustes ▸ Som)
except ImportError:
    som = None
from PyQt5.QtCore import (QByteArray, QEasingCurve, QMimeData, QPoint, QPointF, QProcess, QPropertyAnimation, QRect,
                          QRectF, QSize, QStandardPaths, QTimer, QUrl, Qt, pyqtSignal)
from PyQt5.QtGui import (QColor, QCursor, QDrag, QFont, QFontMetrics, QIcon, QImage, QPainter, QPainterPath,
                         QPalette, QPen, QPixmap, QPolygonF, QRegion)
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import QAction, QApplication, QMenu, QSystemTrayIcon, QWidget

__version__ = '1.0.0'
SERVIDOR = os.environ.get('MACBOOK_CAPTURA_SERVIDOR') or 'macbook-captura-' + str(os.getuid())
CONFIG = os.path.join(os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config'), 'macbook-captura.json')
FFMPEG = os.environ.get('MACBOOK_CAPTURA_FFMPEG', 'ffmpeg')
SOM = next((s for s in ('/usr/share/sounds/freedesktop/stereo/camera-shutter.oga',) if os.path.exists(s)), '')
PADRAO = {'destino': 'mesa', 'atraso': 0, 'microfone': False, 'miniatura': True, 'ponteiro': False,
          'lembrar': True, 'ultima_area': None, 'modo_barra': 'area'}
DESTINOS = [('mesa', 'Mesa'), ('documentos', 'Documentos'), ('imagens', 'Imagens'),
            ('copiar', 'Área de Transferência'), ('previa', 'Visualizador de Imagens')]


def ler_config():
    c = dict(PADRAO)
    try:
        with open(CONFIG) as f:
            c.update({k: v for k, v in json.load(f).items() if k in PADRAO})
    except (OSError, ValueError):
        pass
    return c


def gravar_config(c):
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    tmp = CONFIG + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(c, f, indent=1)
    os.replace(tmp, CONFIG)


def pasta_destino(destino):
    if os.environ.get('MACBOOK_CAPTURA_PASTA'):
        p = os.environ['MACBOOK_CAPTURA_PASTA']
    else:
        loc = {'documentos': QStandardPaths.DocumentsLocation, 'imagens': QStandardPaths.PicturesLocation,
               'previa': QStandardPaths.PicturesLocation}.get(destino, QStandardPaths.DesktopLocation)
        p = QStandardPaths.writableLocation(loc)
    os.makedirs(p, exist_ok=True)
    return p


def nome_livre(pasta, prefixo, ext):
    base = datetime.now().strftime(f'{prefixo} %Y-%m-%d às %H.%M.%S')
    caminho, n = os.path.join(pasta, f'{base}.{ext}'), 1
    while os.path.exists(caminho):
        n += 1
        caminho = os.path.join(pasta, f'{base} ({n}).{ext}')
    return caminho


def tema_escuro():
    try:          # a escolha do usuário (macbook-aparencia) manda; a paleta é o plano B
        with open(os.path.expanduser('~/.config/macbook-aparencia')) as f:
            return f.read().strip() == 'escuro'
    except OSError:
        return QApplication.palette().color(QPalette.Window).lightness() < 128


def fora_da_dock(w):
    if QApplication.platformName() == 'xcb' and shutil.which('wmctrl'):
        QProcess.startDetached('wmctrl', ['-i', '-r', hex(int(w.winId())), '-b', 'add,skip_taskbar,skip_pager'])


def tocar_som():
    """O obturador da captura de tela (som do tema da marca; respeita Ajustes ▸ Som ▸ efeitos da interface)."""
    if os.environ.get('MACBOOK_CAPTURA_MUDO'):
        return
    if som is not None:
        som.tocar('screen-capture')
        return
    if not SOM:
        return
    for p in ('pw-play', 'paplay'):
        if shutil.which(p):
            QProcess.startDetached(p, [SOM])
            return


# ---------------------------------------------------------------- janelas (X11, pelo xprop/xwininfo)
def _sai(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return ''


def janelas_visiveis():
    """[(id, QRect com a moldura)] de cima para baixo, só as normais da mesa atual."""
    if os.environ.get('MACBOOK_CAPTURA_JANELAS'):          # testes: "id:x,y,w,h;..."
        r = []
        for item in os.environ['MACBOOK_CAPTURA_JANELAS'].split(';'):
            wid, g = item.split(':')
            x, y, w, h = map(int, g.split(','))
            r.append((wid, QRect(x, y, w, h)))
        return r
    ids = re.findall(r'0x[0-9a-f]+', _sai(['xprop', '-root', '_NET_CLIENT_LIST_STACKING']))
    atual = re.search(r'= (\d+)', _sai(['xprop', '-root', '_NET_CURRENT_DESKTOP']))
    atual = atual.group(1) if atual else '0'
    r = []
    for wid in reversed(ids):
        props = _sai(['xprop', '-id', wid, '_NET_WM_WINDOW_TYPE', '_NET_WM_STATE', '_NET_FRAME_EXTENTS',
                      '_NET_WM_DESKTOP', 'WM_CLASS'])
        if 'HIDDEN' in props or re.search(r'_TYPE_(DOCK|DESKTOP|NOTIFICATION|SPLASH|TOOLTIP)', props):
            continue
        d = re.search(r'_NET_WM_DESKTOP\(CARDINAL\) = (\d+)', props)
        if d and d.group(1) not in (atual, '4294967295'):
            continue
        if re.search(r'"(macbook-captura|plank|plasmashell)"', props):
            continue
        info = _sai(['xwininfo', '-id', wid])
        num = {k: int(v) for k, v in re.findall(r'(Absolute upper-left [XY]|Width|Height):\s+(-?\d+)', info)}
        if len(num) < 4:
            continue
        e = re.search(r'_NET_FRAME_EXTENTS\(CARDINAL\) = (\d+), (\d+), (\d+), (\d+)', props)
        l, rr, t, b = map(int, e.groups()) if e else (0, 0, 0, 0)
        r.append((wid, QRect(num['Absolute upper-left X'] - l, num['Absolute upper-left Y'] - t,
                             num['Width'] + l + rr, num['Height'] + t + b)))
    return r


def com_sombra(img, raio=10):
    """Janela com cantos arredondados e a sombra do macOS (PNG transparente)."""
    m = 56
    w, h = img.width(), img.height()
    out = QImage(w + 2 * m, h + 2 * m, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    sombra = QImage(out.size(), QImage.Format_ARGB32_Premultiplied)
    sombra.fill(Qt.transparent)
    p = QPainter(sombra)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 120))
    p.drawRoundedRect(QRectF(m, m + 18, w, h), raio, raio)
    p.end()
    peq = sombra.scaled(out.width() // 12, out.height() // 12, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    sombra = peq.scaled(out.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.drawImage(0, 0, sombra)
    caminho = QPainterPath()
    caminho.addRoundedRect(QRectF(m, m, w, h), raio, raio)
    p.setClipPath(caminho)
    p.drawImage(m, m, img)
    p.end()
    return out


def desenhar_ponteiro(img, pos):
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    x, y = pos.x(), pos.y()
    seta = QPolygonF([QPointF(x, y), QPointF(x, y + 17), QPointF(x + 4.2, y + 13), QPointF(x + 7.2, y + 19.5),
                      QPointF(x + 9.6, y + 18.4), QPointF(x + 6.7, y + 12.2), QPointF(x + 12, y + 12)])
    p.setPen(QPen(Qt.white, 1.6))
    p.setBrush(Qt.black)
    p.drawPolygon(seta)
    p.end()


# ---------------------------------------------------------------- ícones da barra (desenhados)
def icone_barra(tipo, cor, tam=28):
    px = QPixmap(tam, tam)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(cor, 1.6))
    p.setBrush(Qt.NoBrush)
    c = tam / 2
    if tipo in ('tela', 'grava_tela'):
        p.drawRoundedRect(QRectF(4, 7, tam - 8, tam - 14), 2, 2)
    elif tipo == 'janela':
        p.drawRoundedRect(QRectF(5, 7, tam - 10, tam - 14), 2, 2)
        p.drawLine(QPointF(5, 11), QPointF(tam - 5, 11))
    else:
        p.setPen(QPen(cor, 1.6, Qt.DashLine))
        p.drawRect(QRectF(5, 7, tam - 10, tam - 14))
    if tipo.startswith('grava'):
        p.setPen(Qt.NoPen)
        p.setBrush(cor)
        p.drawEllipse(QPointF(c, c), 3.5, 3.5)
    p.end()
    return QIcon(px)


# ---------------------------------------------------------------- a tela de seleção (e a barra do ⌘⇧5)
class Seletor(QWidget):
    """Cobre a tela com a imagem congelada; escolhe área, janela ou tela e devolve (modo, QRect, opções)."""
    pronto = pyqtSignal(str, QRect, dict)
    cancelado = pyqtSignal()

    BOTOES = [('tela', 'Capturar Tela Inteira'), ('janela', 'Capturar Janela Selecionada'),
              ('area', 'Capturar Parte Selecionada'), None,
              ('grava_tela', 'Gravar Tela Inteira'), ('grava_area', 'Gravar Parte Selecionada')]

    def __init__(self, fundo, modo='area', barra=False, cfg=None, janelas=None):
        # fora do gerenciador de janelas (override-redirect), como os seletores de captura: o KWin não o
        # põe atrás da janela ativa (prevenção de roubo de foco) e o teclado é pego direto
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool |
                         Qt.X11BypassWindowManagerHint)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setWindowTitle('Captura de Tela')
        self.fundo = fundo                       # QPixmap da tela no instante do atalho
        self.cfg = cfg if cfg is not None else ler_config()
        self.barra = barra
        self.modo = modo                         # tela | janela | area | grava_tela | grava_area
        self.janelas = janelas if janelas is not None else []
        self.ini = None                          # arraste em andamento (área rápida)
        self.sel = QRect()                       # área escolhida
        self.alca = None                         # alça em uso na barra (redimensionar / mover)
        self.sob = None                          # janela sob o cursor
        self.contando = 0
        self.mouse = QPoint()
        self.alt = False
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self.setGeometry(QRect(QPoint(0, 0), fundo.size()))
        if barra and self.cfg.get('lembrar') and self.cfg.get('ultima_area'):
            self.sel = QRect(*self.cfg['ultima_area']).intersected(self.rect())
        if barra and self.sel.isEmpty():
            w, h = fundo.width(), fundo.height()
            self.sel = QRect(w // 4, h // 4, w // 2, h // 2)
        if barra:
            self.modo = modo if modo != 'area' else self.cfg.get('modo_barra', 'area')
        self._atualizar_cursor()

    # ---------- geometria da barra
    def ret_barra(self):
        w, h = 470, 54
        return QRect((self.width() - w) // 2, self.height() - h - 96, w, h)

    def rets_botoes(self):
        b = self.ret_barra()
        x, r = b.left() + 44, {}
        for item in self.BOTOES:
            if item is None:
                x += 14
                continue
            r[item[0]] = QRect(x, b.top() + 8, 38, 38)
            x += 42
        r['fechar'] = QRect(b.left() + 8, b.top() + 15, 24, 24)
        r['opcoes'] = QRect(x + 10, b.top() + 12, 82, 30)
        r['capturar'] = QRect(b.right() - 92, b.top() + 12, 84, 30)
        return r

    def alcas(self):
        s = self.sel
        pts = {'tl': s.topLeft(), 't': QPoint(s.center().x(), s.top()), 'tr': s.topRight(),
               'r': QPoint(s.right(), s.center().y()), 'br': s.bottomRight(),
               'b': QPoint(s.center().x(), s.bottom()), 'bl': s.bottomLeft(), 'l': QPoint(s.left(), s.center().y())}
        return {k: QRect(p.x() - 6, p.y() - 6, 12, 12) for k, p in pts.items()}

    def janela_em(self, pos):
        for wid, r in self.janelas:
            if r.contains(pos):
                return wid, r
        return None

    def _atualizar_cursor(self):
        if self.modo == 'janela':
            self.setCursor(QCursor(icone_barra('tela', QColor(30, 30, 30), 24).pixmap(24, 24)))
        elif self.modo in ('tela', 'grava_tela') and self.barra:
            self.setCursor(Qt.ArrowCursor)
        else:
            self.setCursor(Qt.CrossCursor)

    def area_alvo(self):
        if self.modo in ('tela', 'grava_tela'):
            return self.rect()
        if self.modo == 'janela':
            return self.sob[1] if self.sob else QRect()
        return self.sel.normalized()

    # ---------- desenho
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.drawPixmap(0, 0, self.fundo)
        alvo = self.area_alvo()
        if self.modo == 'janela':
            if self.sob:
                p.fillRect(self.sob[1], QColor(80, 150, 255, 90))
        elif self.barra and self.modo in ('area', 'grava_area'):
            fora = QRegion(self.rect()).subtracted(QRegion(alvo))
            p.setClipRegion(fora)
            p.fillRect(self.rect(), QColor(0, 0, 0, 110))
            p.setClipping(False)
            p.setPen(QPen(QColor(255, 255, 255, 230), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(alvo)
            p.setPen(QPen(QColor(120, 120, 120), 1))
            p.setBrush(Qt.white)
            for r in self.alcas().values():
                p.drawEllipse(QRectF(r).adjusted(2, 2, -2, -2))
            self._texto_medida(p, alvo)
        elif self.ini is not None and not alvo.isEmpty():
            p.fillRect(alvo, QColor(128, 128, 128, 70))
            p.setPen(QPen(QColor(255, 255, 255, 200), 1))
            p.drawRect(alvo)
        if not self.barra and self.modo == 'area':
            self._coordenadas(p)
        if self.barra:
            self._pinta_barra(p)
        if self.contando:
            f = QFont(self.font())
            f.setPixelSize(120)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(255, 255, 255, 220))
            p.drawText(self.rect(), Qt.AlignCenter, str(self.contando))

    def _coordenadas(self, p):
        if self.ini is not None:
            s = self.area_alvo()
            txt = f'{s.width()}\n{s.height()}'
        else:
            txt = f'{self.mouse.x()}\n{self.mouse.y()}'
        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)
        r = QRectF(self.mouse.x() + 10, self.mouse.y() + 8, 60, 30)
        p.setPen(QColor(0, 0, 0, 160))
        p.drawText(r.translated(1, 1), Qt.AlignLeft, txt)
        p.setPen(Qt.white)
        p.drawText(r, Qt.AlignLeft, txt)

    def _texto_medida(self, p, s):
        if self.alca is None:
            return
        txt = f'{s.width()} × {s.height()}'
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        w = QFontMetrics(f).horizontalAdvance(txt) + 16
        r = QRectF(s.center().x() - w / 2, s.center().y() - 12, w, 24)
        caminho = QPainterPath()
        caminho.addRoundedRect(r, 6, 6)
        p.fillPath(caminho, QColor(0, 0, 0, 150))
        p.setPen(Qt.white)
        p.drawText(r, Qt.AlignCenter, txt)

    def _pinta_barra(self, p):
        fundo = QColor(40, 40, 42, 240) if tema_escuro() else QColor(246, 246, 247, 245)
        texto = QColor(255, 255, 255) if fundo.lightness() < 128 else QColor(30, 30, 32)   # sempre com contraste
        b = QRectF(self.ret_barra())
        caminho = QPainterPath()
        caminho.addRoundedRect(b, 14, 14)
        p.fillPath(caminho, fundo)
        p.setPen(QPen(QColor(128, 128, 128, 80), 1))
        p.setBrush(Qt.NoBrush)            # as alças deixaram o pincel branco: pintaria a barra toda
        p.drawPath(caminho)
        rs = self.rets_botoes()
        # fechar
        f = rs['fechar']
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(128, 128, 128, 110))
        p.drawEllipse(QRectF(f))
        p.setPen(QPen(texto, 1.5))
        c = QRectF(f).center()
        p.drawLine(c + QPointF(-4, -4), c + QPointF(4, 4))
        p.drawLine(c + QPointF(-4, 4), c + QPointF(4, -4))
        for item in self.BOTOES:
            if item is None:
                continue
            k = item[0]
            r = QRectF(rs[k])
            if k == self.modo:
                cam = QPainterPath()
                cam.addRoundedRect(r, 8, 8)
                p.fillPath(cam, QColor(128, 128, 128, 90))
            p.drawPixmap(r.adjusted(5, 5, -5, -5).toRect(), icone_barra(k, texto).pixmap(28, 28))
        x = rs['tela'].left() + 3 * 42 + 4
        p.setPen(QPen(QColor(128, 128, 128, 110), 1))
        p.drawLine(QPointF(x, b.top() + 12), QPointF(x, b.bottom() - 12))
        f = QFont(self.font())
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(texto)
        p.drawText(QRectF(rs['opcoes']), Qt.AlignCenter, 'Opções ▾')
        cam = QPainterPath()
        cam.addRoundedRect(QRectF(rs['capturar']), 7, 7)
        p.fillPath(cam, QColor(10, 132, 255))
        p.setPen(Qt.white)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(rs['capturar']), Qt.AlignCenter, 'Gravar' if self.modo.startswith('grava') else 'Capturar')

    # ---------- mouse e teclado
    def mousePressEvent(self, e):
        pos = e.pos()
        self.alt = bool(e.modifiers() & Qt.AltModifier)
        if self.barra:
            rs = self.rets_botoes()
            if self.ret_barra().contains(pos):
                if rs['fechar'].contains(pos):
                    self.cancelar()
                elif rs['capturar'].contains(pos):
                    self.confirmar()
                elif rs['opcoes'].contains(pos):
                    self.menu_opcoes(self.mapToGlobal(rs['opcoes'].bottomLeft()))
                else:
                    for k, r in rs.items():
                        if r.contains(pos) and k in dict(x for x in self.BOTOES if x):
                            self.modo = k
                            self.cfg['modo_barra'] = k
                            self._atualizar_cursor()
                            self.update()
                return
            if self.modo in ('area', 'grava_area'):
                for k, r in self.alcas().items():
                    if r.contains(pos):
                        self.alca = (k, pos, QRect(self.sel))
                        return
                if self.sel.contains(pos):
                    self.alca = ('mover', pos, QRect(self.sel))
                else:
                    self.alca = ('nova', pos, QRect(pos, pos))
                    self.sel = QRect(pos, QSize(1, 1))
                self.update()
                return
            if self.modo == 'janela' and self.sob:
                self.confirmar()
            elif self.modo in ('tela', 'grava_tela'):
                self.confirmar()
            return
        if self.modo == 'janela':
            if self.sob:
                self.confirmar()
            return
        self.ini = pos
        self.sel = QRect(pos, QSize(1, 1))

    def mouseMoveEvent(self, e):
        self.mouse = e.pos()
        if self.modo == 'janela':
            sob = self.janela_em(e.pos())
            if sob != self.sob:
                self.sob = sob
        if self.alca:
            k, ini, orig = self.alca
            d = e.pos() - ini
            s = QRect(orig)
            if k == 'mover':
                s.translate(d)
                s.moveLeft(max(0, min(s.left(), self.width() - s.width())))
                s.moveTop(max(0, min(s.top(), self.height() - s.height())))
            elif k == 'nova':
                s = QRect(ini, e.pos()).normalized()
            else:
                if 'l' in k:
                    s.setLeft(orig.left() + d.x())
                if 'r' in k:
                    s.setRight(orig.right() + d.x())
                if k.startswith('t'):
                    s.setTop(orig.top() + d.y())
                if k.startswith('b'):
                    s.setBottom(orig.bottom() + d.y())
                s = s.normalized()
            self.sel = s
        elif self.ini is not None:
            self.sel = QRect(self.ini, e.pos()).normalized()
        self.update()

    def mouseReleaseEvent(self, e):
        if self.alca:
            self.alca = None
            self.update()
            return
        if self.ini is not None:
            self.ini = None
            if self.sel.width() > 3 and self.sel.height() > 3:
                self.confirmar()
            else:
                self.sel = QRect()
                self.update()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Escape:
            self.cancelar()
        elif k == Qt.Key_Space and not self.barra and self.ini is None:
            self.modo = 'janela' if self.modo == 'area' else 'area'
            self.sob = self.janela_em(self.mouse) if self.modo == 'janela' else None
            self._atualizar_cursor()
            self.update()
        elif k in (Qt.Key_Return, Qt.Key_Enter) and self.barra:
            self.confirmar()
        elif k == Qt.Key_Alt:
            self.alt = True

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Alt:
            self.alt = False

    # ---------- opções
    def menu_opcoes(self, pos):
        m = QMenu(self)

        def secao(t):              # título de seção que aparece em qualquer estilo (o Kvantum esconde o addSection)
            if m.actions():
                m.addSeparator()
            a = m.addAction(t)
            a.setEnabled(False)
            f = a.font()
            f.setBold(True)
            a.setFont(f)
        secao('Salvar em')
        for k, nome in DESTINOS:
            a = m.addAction(nome)
            a.setCheckable(True)
            a.setChecked(self.cfg['destino'] == k)
            a.triggered.connect(lambda _=False, k=k: self.cfg.__setitem__('destino', k))
        secao('Temporizador')
        for s, nome in ((0, 'Nenhum'), (5, '5 Segundos'), (10, '10 Segundos')):
            a = m.addAction(nome)
            a.setCheckable(True)
            a.setChecked(self.cfg['atraso'] == s)
            a.triggered.connect(lambda _=False, s=s: self.cfg.__setitem__('atraso', s))
        secao('Microfone')
        for v, nome in ((False, 'Nenhum'), (True, 'Microfone Embutido')):
            a = m.addAction(nome)
            a.setCheckable(True)
            a.setChecked(bool(self.cfg['microfone']) == v)
            a.triggered.connect(lambda _=False, v=v: self.cfg.__setitem__('microfone', v))
        secao('Opções')
        for k, nome in (('miniatura', 'Mostrar Miniatura Flutuante'), ('lembrar', 'Lembrar Última Seleção'),
                        ('ponteiro', 'Mostrar Ponteiro do Mouse')):
            a = m.addAction(nome)
            a.setCheckable(True)
            a.setChecked(bool(self.cfg[k]))
            a.triggered.connect(lambda v, k=k: self.cfg.__setitem__(k, v))
        self.menu = m
        m.popup(pos)

    # ---------- fim
    def confirmar(self):
        alvo = self.area_alvo()
        if alvo.isEmpty():
            return
        if self.barra:
            if self.modo in ('area', 'grava_area'):
                self.cfg['ultima_area'] = [self.sel.x(), self.sel.y(), self.sel.width(), self.sel.height()]
            gravar_config(self.cfg)
        atraso = int(self.cfg.get('atraso') or 0) if self.barra else 0
        extra = {'sombra': not self.alt, 'janela': self.sob[0] if self.modo == 'janela' and self.sob else None,
                 'ponteiro': self.mouse}
        if atraso:
            self._contar(atraso, lambda: self.pronto.emit(self.modo, alvo, extra))
        else:
            self.pronto.emit(self.modo, alvo, extra)

    def _contar(self, n, fim):
        self.contando = n
        self.update()
        if n == 0:
            fim()
            return
        QTimer.singleShot(int(float(os.environ.get('MACBOOK_CAPTURA_SEGUNDO', '1')) * 1000),
                          lambda: self._contar(n - 1, fim))

    def cancelar(self):
        if self.barra:
            gravar_config(self.cfg)
        self.cancelado.emit()


# ---------------------------------------------------------------- miniatura flutuante
class Miniatura(QWidget):
    fechou = pyqtSignal()

    def __init__(self, caminho, img, segundos=5):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.caminho = caminho
        self.px = QPixmap.fromImage(img.scaled(180, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.resize(self.px.width() + 12, self.px.height() + 12)
        tela = QApplication.primaryScreen().availableGeometry()
        self.destino = QPoint(tela.right() - self.width() - 18, tela.bottom() - self.height() - 86)
        self.move(self.destino + QPoint(self.width() + 30, 0))
        self.ini = None
        self.anim = QPropertyAnimation(self, b'pos', self)
        self.anim.setDuration(220)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.tempo = QTimer(self)
        self.tempo.setSingleShot(True)
        self.tempo.setInterval(int(segundos * 1000))
        self.tempo.timeout.connect(self.sair)
        self.saindo = False

    def mostrar(self):
        self.show()
        fora_da_dock(self)
        self.anim.setStartValue(self.pos())
        self.anim.setEndValue(self.destino)
        self.anim.start()
        self.tempo.start()

    def sair(self):
        if self.saindo:
            return
        self.saindo = True
        self.tempo.stop()
        self.anim.stop()
        self.anim.setStartValue(self.pos())
        self.anim.setEndValue(QPoint(self.destino.x() + self.width() + 40, self.destino.y()))
        self.anim.finished.connect(self._fim)
        self.anim.start()

    def _fim(self):
        self.hide()
        self.fechou.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        caminho = QPainterPath()
        caminho.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        p.fillPath(caminho, QColor(255, 255, 255, 235))
        p.setPen(QPen(QColor(0, 0, 0, 60), 1))
        p.drawPath(caminho)
        p.drawPixmap(6, 6, self.px)

    def enterEvent(self, e):
        self.tempo.stop()

    def leaveEvent(self, e):
        if not self.saindo:
            self.tempo.start()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.ini = e.globalPos()
        elif e.button() == Qt.RightButton:
            self.menu(e.globalPos())

    def mouseMoveEvent(self, e):
        if self.ini is None:
            return
        d = e.globalPos() - self.ini
        if d.x() > 40 and abs(d.y()) < 30:          # deslizar para a direita dispensa
            self.ini = None
            self.sair()
        elif d.manhattanLength() > 12 and self.caminho:   # arrastar para outro app
            self.ini = None
            m = QMimeData()
            m.setUrls([QUrl.fromLocalFile(self.caminho)])
            drag = QDrag(self)
            drag.setMimeData(m)
            drag.setPixmap(self.px.scaled(120, 80, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            drag.exec_(Qt.CopyAction | Qt.MoveAction)
            self.sair()

    def mouseReleaseEvent(self, e):
        if self.ini is not None and e.button() == Qt.LeftButton:
            self.ini = None
            self.abrir()

    def abrir(self):
        if self.caminho:
            QProcess.startDetached('xdg-open', [self.caminho])
        self.sair()

    def menu(self, pos):
        self.tempo.stop()
        m = QMenu(self)
        m.addAction('Abrir', self.abrir)
        m.addAction(marca.texto('Mostrar {no:finder}'), lambda: (QProcess.startDetached('arquivos', [os.path.dirname(self.caminho)]),
                                                   self.sair()))
        m.addAction('Copiar', lambda: (QApplication.clipboard().setImage(QImage(self.caminho)), self.sair()))
        m.addSeparator()
        m.addAction('Apagar', self.apagar)
        m.addAction('Fechar', self.sair)
        m.aboutToHide.connect(lambda: None if self.saindo else self.tempo.start())
        self.menu_aberto = m
        m.popup(pos)

    def apagar(self):
        if self.caminho and os.path.exists(self.caminho):
            subprocess.call(['kioclient5', 'move', self.caminho, 'trash:/'],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.sair()


# ---------------------------------------------------------------- o app
class Captura:
    def __init__(self, app, args):
        self.app = app
        self.cfg = ler_config()
        self.copiar = '--copiar' in args
        self.gravacao = None
        self.bandeja = None
        self.janelas_abertas = []
        self.resultado = None          # último arquivo salvo (testes)
        self.seletor = None

    def agarrar(self):
        if os.environ.get('MACBOOK_CAPTURA_FUNDO'):      # testes sem tela
            return QPixmap(os.environ['MACBOOK_CAPTURA_FUNDO'])
        tela = self.app.primaryScreen()
        return tela.grabWindow(0)

    def iniciar(self, modo):
        if modo == 'parar':
            self.app.quit()
            return
        fundo = self.agarrar()
        if modo == 'tela':
            img = fundo.toImage()
            if self.cfg.get('ponteiro'):
                desenhar_ponteiro(img, QCursor.pos())
            self.entregar(img)
            return
        barra = modo == 'barra'
        self.seletor = Seletor(fundo, modo='area' if barra else modo, barra=barra, cfg=self.cfg,
                               janelas=janelas_visiveis())
        self.seletor.pronto.connect(self.escolhido)
        self.seletor.cancelado.connect(self.cancelado)
        self.seletor.mouse = self.seletor.mapFromGlobal(QCursor.pos())
        if self.seletor.modo == 'janela':
            self.seletor.sob = self.seletor.janela_em(self.seletor.mouse)
        self.seletor.showFullScreen()
        fora_da_dock(self.seletor)
        self.seletor.activateWindow()
        self.seletor.raise_()
        self.seletor.setFocus()
        # o KWin pode não dar o foco (prevenção de roubo de foco): pede pelo wmctrl e prende o teclado,
        # para o Esc e o Espaço chegarem ao seletor, como no macOS
        if QApplication.platformName() == 'xcb':
            def foco(s=self.seletor, tentativa=0):
                # a janela pode ainda não estar mapeada: tenta de novo até ficar ativa (até ~2 s)
                if not s.isVisible():
                    return
                if not s.isActiveWindow():
                    s.raise_()
                    s.activateWindow()           # sem gerenciador: o Qt põe o foco de entrada direto
                    if tentativa < 12:
                        QTimer.singleShot(150, lambda: foco(s, tentativa + 1))
                s.grabKeyboard()
            QTimer.singleShot(80, foco)

    def cancelado(self):
        self.seletor.releaseKeyboard()
        self.seletor.hide()
        self.app.quit()

    def escolhido(self, modo, ret, extra):
        s = self.seletor
        s.releaseKeyboard()
        s.hide()
        if modo.startswith('grava'):
            self.gravar(ret)
            return
        if modo == 'janela':
            # traz a janela para a frente e captura de novo: sai inteira mesmo se outra estava por cima
            wid = extra.get('janela')
            if wid and not os.environ.get('MACBOOK_CAPTURA_JANELAS'):
                subprocess.call(['wmctrl', '-ia', wid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                QTimer.singleShot(350, lambda: self._janela(ret, extra))
                return
            self._janela(ret, extra, s.fundo)
            return
        QTimer.singleShot(60, lambda: self._area(ret, s.fundo, s))

    def _area(self, ret, fundo, s):
        img = fundo.copy(ret).toImage()
        if self.cfg.get('ponteiro') and s.barra:
            desenhar_ponteiro(img, s.mouse - ret.topLeft())
        self.entregar(img)

    def _janela(self, ret, extra, fundo=None):
        fundo = fundo or self.agarrar()
        img = fundo.copy(ret.intersected(QRect(QPoint(0, 0), fundo.size()))).toImage()
        self.entregar(com_sombra(img) if extra.get('sombra', True) else img)

    def entregar(self, img):
        tocar_som()
        destino = 'copiar' if self.copiar else self.cfg.get('destino', 'mesa')
        if destino == 'copiar':
            self.app.clipboard().setImage(img)
            self.resultado = 'copiado'
            QTimer.singleShot(1500, self.app.quit)     # dá tempo ao Klipper de guardar a imagem
            return
        caminho = nome_livre(pasta_destino(destino), 'Captura de Tela', 'png')
        img.save(caminho, 'PNG')
        self.resultado = caminho
        if destino == 'previa':
            QProcess.startDetached('xdg-open', [caminho])
            QTimer.singleShot(300, self.app.quit)
            return
        self.miniatura(caminho, img)

    def miniatura(self, caminho, img):
        if not self.cfg.get('miniatura', True):
            QTimer.singleShot(100, self.app.quit)
            return
        m = Miniatura(caminho, img, float(os.environ.get('MACBOOK_CAPTURA_MINIATURA', '5')))
        m.fechou.connect(self.app.quit)
        self.janelas_abertas.append(m)
        m.mostrar()

    # ---------- gravação de tela
    def gravar(self, ret):
        ret = QRect(ret.x(), ret.y(), ret.width() - ret.width() % 2, ret.height() - ret.height() % 2)
        destino = self.cfg.get('destino', 'mesa')
        self.arquivo_video = nome_livre(pasta_destino('mesa' if destino in ('copiar', 'previa') else destino),
                                        'Gravação de Tela', 'mp4')
        disp = os.environ.get('DISPLAY', ':0')
        args = ['-hide_banner', '-loglevel', 'error', '-y', '-f', 'x11grab', '-framerate', '30',
                '-draw_mouse', '1', '-video_size', f'{ret.width()}x{ret.height()}',
                '-i', f'{disp}+{ret.x()},{ret.y()}']
        if self.cfg.get('microfone'):
            args += ['-f', 'pulse', '-thread_queue_size', '512', '-i', 'default', '-c:a', 'aac']
        args += ['-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '23', '-pix_fmt', 'yuv420p', self.arquivo_video]
        self.gravacao = QProcess()
        self.gravacao.start(FFMPEG, args)
        if not self.gravacao.waitForStarted(3000):
            self.gravacao = None
            self.app.quit()
            return
        self.gravacao.finished.connect(self._gravou)
        self.inicio_gravacao = time.monotonic()
        self.bandeja = QSystemTrayIcon(self._icone_parar())
        self.bandeja.setToolTip('Parar a gravação de tela')
        self.bandeja.activated.connect(lambda *_: self.parar())
        m = QMenu()
        m.addAction('Parar Gravação', self.parar)
        self.bandeja.setContextMenu(m)
        self.menu_bandeja = m
        self.bandeja.show()

    def _icone_parar(self):
        px = QPixmap(22, 22)
        px.fill(Qt.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(128, 128, 128), 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(2, 2, 18, 18))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(128, 128, 128))
        p.drawRoundedRect(QRectF(7.5, 7.5, 7, 7), 1.5, 1.5)
        p.end()
        return QIcon(px)

    def parar(self):
        if self.gravacao is None or self.gravacao.state() == QProcess.NotRunning:
            return
        self.gravacao.write(b'q')           # o ffmpeg fecha o arquivo direito
        self.gravacao.closeWriteChannel()
        QTimer.singleShot(8000, lambda: self.gravacao and self.gravacao.state() != QProcess.NotRunning
                          and self.gravacao.terminate())

    def _gravou(self, *_):
        if self.bandeja:
            self.bandeja.hide()
        if os.path.exists(self.arquivo_video) and os.path.getsize(self.arquivo_video) > 0:
            self.resultado = self.arquivo_video
            img = self._quadro_do_video(self.arquivo_video)
            self.miniatura(self.arquivo_video, img)
        else:
            self.app.quit()

    def _quadro_do_video(self, caminho):
        png = caminho + '.png'
        try:
            subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-i', caminho, '-frames:v', '1', png],
                           timeout=10, capture_output=True)
            img = QImage(png)
        except (OSError, subprocess.SubprocessError):
            img = QImage()
        finally:
            if os.path.exists(png):
                os.remove(png)
        if img.isNull():
            img = QImage(160, 100, QImage.Format_RGB32)
            img.fill(QColor(40, 40, 40))
        return img


def modo_dos_args(args):
    for k in ('tela', 'area', 'janela', 'barra', 'parar'):
        if f'--{k}' in args:
            return k
    return 'barra'


def main():
    if '--version' in sys.argv:
        print(f'macbook-captura {__version__}')
        return
    modo = modo_dos_args(sys.argv)
    # uma só por vez, como no Mac: com uma gravação em andamento, qualquer atalho a para; com o seletor
    # aberto, cancela. Se a anterior só está mostrando a miniatura (o arquivo já foi gravado), ela sai e
    # responde "livre", e esta captura segue normalmente.
    s = QLocalSocket()
    s.connectToServer(SERVIDOR)
    if s.waitForConnected(300):
        s.write(b'parar' if modo == 'parar' else b'nova')
        s.flush()
        s.waitForBytesWritten(300)
        resp = bytes(s.readAll()) if s.waitForReadyRead(1000) else b''
        s.abort()
        if resp != b'livre':
            return
        fim = time.time() + 2
        while time.time() < fim:                 # espera a anterior soltar o nome do servidor
            t = QLocalSocket()
            t.connectToServer(SERVIDOR)
            if not t.waitForConnected(100):
                break
            t.abort()
            time.sleep(0.05)
    if modo == 'parar':
        return
    for k, v in (('XDG_CURRENT_DESKTOP', 'KDE'), ('KDE_FULL_SESSION', 'true'), ('KDE_SESSION_VERSION', '5')):
        os.environ.setdefault(k, v)
    app = QApplication(sys.argv)
    __import__('importlib.util').util.find_spec('macmenu') and __import__('macmenu').instalar(app)  # menu de texto do Mac
    app.setApplicationName('Captura de Tela')
    app.setDesktopFileName('macbook-captura')
    app.setQuitOnLastWindowClosed(False)
    c = Captura(app, sys.argv)
    QLocalServer.removeServer(SERVIDOR)
    srv = QLocalServer()
    srv.listen(SERVIDOR)

    def nova():
        con = srv.nextPendingConnection()

        def pedido():
            pedido = bytes(con.readAll())
            if c.gravacao:
                c.parar()
            elif c.seletor and c.seletor.isVisible():
                c.seletor.cancelar()
            elif pedido == b'nova':
                con.write(b'livre')              # só a miniatura na tela: o arquivo já existe
                con.flush()
                con.waitForBytesWritten(300)
                srv.close()
                for m in c.janelas_abertas:
                    m.hide()
                QTimer.singleShot(0, app.quit)
                return
            con.write(b'ok')
            con.flush()
        con.readyRead.connect(pedido)
    srv.newConnection.connect(nova)
    QTimer.singleShot(0, lambda: c.iniciar(modo))
    r = app.exec_()
    srv.close()
    sys.exit(r)


if __name__ == '__main__':
    main()
