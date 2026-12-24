#!/usr/bin/env python3
"""Testes da Captura de Tela, sem tela (offscreen), com janelas e ffmpeg falsos.
Uso: python3 teste_captura.py [caminho/do/captura]     SO=trecho filtra os casos."""
import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
BASE = Path(tempfile.mkdtemp(prefix='teste-captura-'))
PASTA = BASE / 'Mesa'
os.environ['MACBOOK_CAPTURA_PASTA'] = str(PASTA)
os.environ['XDG_CONFIG_HOME'] = str(BASE / 'config')
os.environ['MACBOOK_CAPTURA_MUDO'] = '1'
os.environ['MACBOOK_CAPTURA_SEGUNDO'] = '0.05'
os.environ['MACBOOK_CAPTURA_MINIATURA'] = '0.3'
os.environ['MACBOOK_CAPTURA_JANELAS'] = '0x1:100,100,300,200;0x2:50,50,600,400'
LOG = BASE / 'ffmpeg.log'
FALSO = BASE / 'ffmpeg'
FALSO.write_text(f'''#!/bin/bash
saida="${{@: -1}}"
case "$*" in *x11grab*) echo "$*" > {LOG}; read -r -n1 tecla; echo "$tecla" >> {LOG}; echo video > "$saida";; esac
''')
FALSO.chmod(0o755)
os.environ['MACBOOK_CAPTURA_FFMPEG'] = str(FALSO)
CAP = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name('captura.py'))
casos = []


def caso(f):
    casos.append(f)
    return f


def main():
    from PyQt5.QtCore import QPoint, QRect, Qt
    from PyQt5.QtGui import QColor, QImage, QPixmap
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication
    app = QApplication(sys.argv)
    spec = spec_from_file_location('captura', CAP, loader=SourceFileLoader('captura', str(CAP)))
    cap = module_from_spec(spec)
    spec.loader.exec_module(cap)

    def esperar(cond, t=4.0):
        fim = time.time() + t
        while time.time() < fim:
            app.processEvents()
            if cond():
                return True
            time.sleep(0.01)
        app.processEvents()
        return bool(cond())

    def tela_falsa():
        img = QImage(800, 500, QImage.Format_RGB32)
        img.fill(QColor(30, 120, 200))
        for y in range(100, 300):                       # a janela 0x1 é vermelha
            for x in range(100, 400, 7):
                img.setPixelColor(x, y, QColor(220, 40, 40))
        return QPixmap.fromImage(img)

    class AppFalso:
        def __init__(self):
            self.saiu = 0

        def quit(self):
            self.saiu += 1

        def __getattr__(self, n):
            return getattr(app, n)

    def nova(args=()):
        for f in PASTA.glob('*'):
            f.unlink()
        a = AppFalso()
        c = cap.Captura(a, ['x', *args])
        c.agarrar = tela_falsa
        return c, a

    def arquivos():
        return sorted(PASTA.glob('*')) if PASTA.exists() else []

    from PyQt5.QtCore import QEvent, QPointF
    from PyQt5.QtGui import QMouseEvent

    def ev(w, tipo, pos, botoes=Qt.LeftButton, mod=Qt.NoModifier):
        b = Qt.LeftButton if tipo != QEvent.MouseMove else Qt.NoButton
        app.sendEvent(w, QMouseEvent(tipo, QPointF(pos), QPointF(w.mapToGlobal(pos)), b, botoes, mod))

    def mover(w, pos, botoes=Qt.NoButton):
        ev(w, QEvent.MouseMove, pos, botoes)

    def arrastar(w, de, ate, mod=Qt.NoModifier):
        ev(w, QEvent.MouseButtonPress, de, mod=mod)
        ev(w, QEvent.MouseMove, (de + ate) / 2, mod=mod)
        ev(w, QEvent.MouseMove, ate, mod=mod)
        ev(w, QEvent.MouseButtonRelease, ate, Qt.NoButton, mod)

    @caso
    def tela_inteira_salva_na_mesa():
        c, a = nova()
        c.iniciar('tela')
        f = arquivos()
        assert len(f) == 1 and f[0].name.startswith('Captura de Tela ') and f[0].suffix == '.png', f
        img = QImage(str(f[0]))
        assert (img.width(), img.height()) == (800, 500), img.size()
        assert esperar(lambda: a.saiu, 3), 'a miniatura não terminou'

    @caso
    def nomes_nao_se_repetem():
        nova()                     # pasta limpa
        PASTA.mkdir(exist_ok=True)
        n1 = cap.nome_livre(str(PASTA), 'Captura de Tela', 'png')
        Path(n1).write_text('x')
        n2 = cap.nome_livre(str(PASTA), 'Captura de Tela', 'png')
        assert n1 != n2 and n2.endswith('(2).png') and ' às ' in n1, (n1, n2)

    @caso
    def area_arrastada():
        c, a = nova()
        c.iniciar('area')
        s = c.seletor
        assert s.modo == 'area' and not s.barra
        arrastar(s, QPoint(10, 20), QPoint(210, 120))
        assert esperar(lambda: arquivos(), 2), 'nada salvo'
        img = QImage(str(arquivos()[0]))
        assert abs(img.width() - 200) <= 1 and abs(img.height() - 100) <= 1, img.size()

    @caso
    def clique_sem_arrastar_nao_captura():
        c, a = nova()
        c.iniciar('area')
        QTest.mouseClick(c.seletor, Qt.LeftButton, pos=QPoint(50, 50))
        esperar(lambda: False, 0.2)
        assert not arquivos() and c.seletor.isVisible()
        QTest.keyClick(c.seletor, Qt.Key_Escape)

    @caso
    def esc_cancela():
        c, a = nova()
        c.iniciar('area')
        QTest.keyClick(c.seletor, Qt.Key_Escape)
        assert a.saiu == 1 and not arquivos() and not c.seletor.isVisible()

    @caso
    def espaco_passa_para_janela_com_sombra():
        c, a = nova()
        c.iniciar('area')
        s = c.seletor
        mover(s, QPoint(150, 150))
        QTest.keyClick(s, Qt.Key_Space)
        assert s.modo == 'janela' and s.sob and s.sob[0] == '0x1', s.sob   # a de cima
        QTest.mouseClick(s, Qt.LeftButton, pos=QPoint(150, 150))
        assert esperar(lambda: arquivos(), 2), 'nada salvo'
        img = QImage(str(arquivos()[0]))
        assert (img.width(), img.height()) == (300 + 112, 200 + 112), img.size()
        assert img.pixelColor(2, 2).alpha() == 0, 'o canto deveria ser transparente (sombra)'
        assert img.pixelColor(56 + 14, 56 + 50).red() > 150, 'o conteúdo não é o da janela'

    @caso
    def option_tira_a_sombra():
        c, a = nova()
        c.iniciar('janela')
        s = c.seletor
        mover(s, QPoint(500, 380))
        assert s.sob and s.sob[0] == '0x2', s.sob
        QTest.mouseClick(s, Qt.LeftButton, Qt.AltModifier, QPoint(500, 380))
        assert esperar(lambda: arquivos(), 2)
        img = QImage(str(arquivos()[0]))
        assert (img.width(), img.height()) == (600, 400), img.size()

    @caso
    def control_copia_sem_arquivo():
        c, a = nova(['--copiar'])
        app.clipboard().clear()
        c.iniciar('tela')
        assert not arquivos(), arquivos()
        im = app.clipboard().image()
        assert not im.isNull() and im.width() == 800, im.size()
        assert esperar(lambda: a.saiu, 3)

    @caso
    def barra_troca_modos_e_lembra_a_area():
        c, a = nova()
        c.iniciar('barra')
        s = c.seletor
        rs = s.rets_botoes()
        for k in ('tela', 'janela', 'grava_tela', 'grava_area', 'area'):
            QTest.mouseClick(s, Qt.LeftButton, pos=rs[k].center())
            assert s.modo == k, (k, s.modo)
        arrastar(s, QPoint(20, 20), QPoint(320, 220))        # nova seleção
        assert s.sel.width() >= 299 and s.sel.height() >= 199, s.sel
        al = s.alcas()['br'].center()
        arrastar(s, al, al + QPoint(50, 30))                  # alça do canto
        assert abs(s.sel.width() - 350) <= 2 and abs(s.sel.height() - 230) <= 2, s.sel
        QTest.mouseClick(s, Qt.LeftButton, pos=rs['capturar'].center())
        assert esperar(lambda: arquivos(), 2)
        img = QImage(str(arquivos()[0]))
        assert abs(img.width() - s.sel.width()) <= 1, (img.size(), s.sel)
        cfg = json.loads(Path(cap.CONFIG).read_text())
        assert cfg['ultima_area'][2] == s.sel.width() and cfg['modo_barra'] == 'area', cfg
        c2, _ = nova()
        c2.iniciar('barra')
        assert c2.seletor.sel == s.sel, 'não lembrou a última seleção'
        QTest.keyClick(c2.seletor, Qt.Key_Escape)

    @caso
    def temporizador_conta():
        c, a = nova()
        c.cfg['atraso'] = 5
        c.cfg['modo_barra'] = 'tela'
        c.iniciar('barra')
        s = c.seletor
        assert s.modo == 'tela'
        QTest.keyClick(s, Qt.Key_Return)
        assert s.contando == 5, s.contando
        assert not arquivos()
        assert esperar(lambda: arquivos(), 3), 'o temporizador não terminou'
        c.cfg['atraso'] = 0
        cap.gravar_config(c.cfg)

    @caso
    def opcoes_salvar_em_e_mais():
        c, a = nova()
        c.iniciar('barra')
        s = c.seletor
        s.menu_opcoes(s.mapToGlobal(QPoint(10, 10)))
        nomes = [x.text() for x in s.menu.actions() if x.text()]
        for n in ('Mesa', 'Documentos', 'Área de Transferência', 'Nenhum', '5 Segundos', '10 Segundos',
                  'Microfone Embutido', 'Mostrar Miniatura Flutuante', 'Lembrar Última Seleção',
                  'Mostrar Ponteiro do Mouse'):
            assert n in nomes, (n, nomes)
        [x for x in s.menu.actions() if x.text() == 'Mostrar Ponteiro do Mouse'][0].trigger()
        assert s.cfg['ponteiro'] is True
        s.menu.close()
        s.cfg['ponteiro'] = False
        QTest.keyClick(s, Qt.Key_Escape)

    @caso
    def miniatura_desliza_para_a_direita():
        PASTA.mkdir(exist_ok=True)
        img = QImage(400, 300, QImage.Format_RGB32)
        img.fill(Qt.white)
        m = cap.Miniatura(str(PASTA / 'x.png'), img, 30)
        fechou = []
        m.fechou.connect(lambda: fechou.append(1))
        m.mostrar()
        assert esperar(lambda: m.pos() == m.destino, 2), 'não entrou'
        ev(m, QEvent.MouseButtonPress, QPoint(20, 20))
        ev(m, QEvent.MouseMove, QPoint(80, 22))
        assert esperar(lambda: fechou, 2), 'deslizar não dispensou'

    @caso
    def gravacao_de_area_com_ffmpeg():
        c, a = nova()
        c.cfg['microfone'] = True
        c.iniciar('barra')
        s = c.seletor
        rs = s.rets_botoes()
        QTest.mouseClick(s, Qt.LeftButton, pos=rs['grava_area'].center())
        s.sel = QRect(11, 21, 201, 101)
        QTest.mouseClick(s, Qt.LeftButton, pos=rs['capturar'].center())
        assert esperar(lambda: c.gravacao is not None, 2), 'não começou a gravar'
        assert esperar(lambda: LOG.exists(), 3)
        args = LOG.read_text()
        assert '-f x11grab' in args and '-video_size 200x100' in args and '+11,21' in args, args
        assert '-f pulse' in args and args.split('\n')[0].strip().endswith('.mp4'), args
        assert c.bandeja is not None
        c.parar()
        assert esperar(lambda: c.resultado and c.resultado.endswith('.mp4'), 5), 'não terminou a gravação'
        assert LOG.read_text().split('\n')[1] == 'q', 'o ffmpeg não recebeu o q'
        assert any(f.name.startswith('Gravação de Tela') for f in arquivos())
        c.cfg['microfone'] = False
        cap.gravar_config(c.cfg)

    @caso
    def sombra_e_ponteiro():
        img = QImage(100, 60, QImage.Format_RGB32)
        img.fill(Qt.white)
        s = cap.com_sombra(img)
        assert (s.width(), s.height()) == (212, 172)
        assert s.pixelColor(106, 56 + 60 + 12).alpha() > 0, 'sem sombra embaixo'
        cap.desenhar_ponteiro(img, QPoint(10, 10))
        assert img.pixelColor(11, 16).black() > 200, 'ponteiro não desenhado'

    @caso
    def janelas_sem_dock_e_de_cima_para_baixo():
        js = cap.janelas_visiveis()
        assert [j[0] for j in js] == ['0x1', '0x2'], js
        assert cap.modo_dos_args(['x']) == 'barra' and cap.modo_dos_args(['x', '--tela']) == 'tela'

    @caso
    def nova_captura_com_a_miniatura_na_tela():
        """Como no Mac: ⌘⇧4 logo depois do ⌘⇧3 tira a miniatura e segue (antes, só fechava a anterior)."""
        import subprocess
        pasta = BASE / 'Seguidas'
        fundo = BASE / 'fundo.png'
        im = QImage(320, 200, QImage.Format_RGB32)
        im.fill(QColor(40, 120, 200))
        im.save(str(fundo))
        env = dict(os.environ, MACBOOK_CAPTURA_PASTA=str(pasta), MACBOOK_CAPTURA_MINIATURA='20', MACBOOK_CAPTURA_FUNDO=str(fundo),
                   MACBOOK_CAPTURA_SERVIDOR=f'teste-captura-{os.getpid()}')
        p1 = subprocess.Popen([sys.executable, str(CAP), '--tela'], env=env, stderr=subprocess.DEVNULL)
        fim = time.time() + 10
        while time.time() < fim and len(list(pasta.glob('*.png'))) < 1:
            time.sleep(0.05)
        assert len(list(pasta.glob('*.png'))) == 1, 'a 1ª captura não gravou'
        time.sleep(0.5)                                   # a miniatura (20 s) está na tela
        p2 = subprocess.Popen([sys.executable, str(CAP), '--tela'], env=env, stderr=subprocess.DEVNULL)
        try:
            p1.wait(5)
        except subprocess.TimeoutExpired:
            raise AssertionError('a anterior não saiu para dar lugar à nova')
        fim = time.time() + 10
        while time.time() < fim and len(list(pasta.glob('*.png'))) < 2:
            time.sleep(0.05)
        n = len(list(pasta.glob('*.png')))
        p2.terminate()
        p2.wait(5)
        assert n == 2, f'a 2ª captura não foi feita ({n} arquivo)'

    so = os.environ.get('SO', '')
    sel = [c for c in casos if so in c.__name__]
    ok = 0
    for c in sel:
        try:
            c()
            ok += 1
            print(f'OK    captura: {c.__name__.replace("_", " ")}')
        except Exception as e:
            print(f'FALHA captura: {c.__name__.replace("_", " ")}\n        → {e}')
            if os.environ.get('DEPURAR'):
                traceback.print_exc()
    print(f'== Captura de Tela: {ok}/{len(sel)} OK')
    for w in app.topLevelWidgets():
        w.hide()
    shutil.rmtree(BASE, ignore_errors=True)
    return 0 if ok == len(sel) else 1


if __name__ == '__main__':
    sys.exit(main())
