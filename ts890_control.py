#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TS-890S / TS-590S Control
=========================
PyQt5-Fernsteuerung für den Kenwood TS-890S über KNS (LAN, TCP Port 60000)
oder den TS-590S/SG über CAT (USB/RS-232 bzw. serielle TCP-Brücke, siehe
ts590_rig.py) mit integrierter Bandscope-Weiterleitung an N1MM+ (Logik aus ts890_n1mm.py
von Jonathan Perkins G4IVV).

Wichtig: Der TS-890S erlaubt nur EINE LAN-Verbindung gleichzeitig. Das alte
Script ts890_n1mm.py (und ARCP-890 über LAN) dürfen daher nicht parallel
laufen - die Weiterleitung an N1MM+ ist hier eingebaut.

Die Oberfläche steht in ts890_control.ui (Qt Designer) und wird beim Start
geladen; die Datei muss neben diesem Programm liegen. Alle Bedienelemente sind
in Dock-Fenstern (Menü "Ansicht"): frei verschieb-, abdock- und schließbar.
Die Anordnung wird beim Beenden gespeichert.

Start:   python ts890_control.py
EXE:     pyinstaller --onefile --windowed --name TS890_Control ^
             --add-data "ts890_control.ui;." --add-data "themes;themes" ^
             --add-data "profiles;profiles" ts890_control.py
         (unter Linux/macOS statt ';' ein ':' im --add-data)

Menü-Sicherung: Dock "Menü-Sicherung" liest das komplette Menü (EX-Befehl) in eine
editierbare Textdatei und lädt sie nach Vergleich und Bestätigung wieder aufs Gerät.
Optional auch die RX-/TX-Equalizer aller Betriebsarten (EQR/EQT/UR/UT).
Die Module ts890_menu.py und ts890_eq.py müssen neben diesem Programm liegen
(PyInstaller bindet sie automatisch ein).

Profile: vier Layout-Profile (Dock-Anordnung) als cfg-Dateien im Ordner "profiles" neben
dem Programm (profile1..4.cfg, profiles.cfg; keine Registry). Jedes Profil lässt sich
vor Überschreiben schützen (Menü "Profile"). Umschalten über
die Auswahl rechts in der Menüleiste oder das Menü "Profile"; benannt nach dem Rufzeichen
des Operators. "Original" ist das Standard-Layout. Siehe ts_profiles.py.

Themes: *.qss-Dateien im Ordner "themes" neben dem Programm erscheinen im Menü
"Ansicht > Design (Theme)". Weitere Themes einfach dort ablegen.
"""

import glob
import json
import math
import os
import re
import socket
import sys
import time
import xml.etree.ElementTree as ET
from collections import deque
from datetime import datetime
from functools import partial

import ts890_eq as eq
import ts890_i18n as i18n
from ts890_i18n import T
import ts890_menu as menu
import ts590_eq as eq590
import ts590_menu as menu590
import ts590_rig as rig590
import ts_profiles
import ts_cluster
from PyQt5 import uic
from PyQt5.QtCore import QByteArray, QEvent, QObject, QPointF, QProcess, QRect, QRectF, QSize, QUrl, QSettings, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QImage, QKeySequence, QLinearGradient, QPen, QPolygonF, QColor, QDesktopServices, QFont, QFontDatabase, QPainter, QTextCursor
from PyQt5.QtNetwork import QAbstractSocket, QHostAddress, QTcpSocket, QUdpSocket
from PyQt5.QtWidgets import (
    QAbstractButton, QAbstractItemView, QAbstractSpinBox, QApplication, QButtonGroup, QCheckBox, QComboBox,
    QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QActionGroup, QColorDialog, QDialog, QDialogButtonBox, QDockWidget, QFileDialog, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QKeySequenceEdit, QRadioButton, QShortcut, QSizePolicy, QSlider, QSpinBox, QTableWidget, QTableWidgetItem,
    QTabWidget, QVBoxLayout, QWidget, QToolButton, QInputDialog, QStylePainter, QStyle, QStyleOptionDockWidget,
)

KNS_PORT = 60000

# Tastatur-Abstimmung: Modifier-Kombination -> Schritt in Hz (Pfeil hoch/runter)
KEY_TUNE_STEPS = {
    Qt.NoModifier: 100,
    Qt.ControlModifier: 500,
    Qt.AltModifier: 1000,
    Qt.ShiftModifier: 10,
}
N1MM_SPECTRUM_PORT = 13064

# --------------------------------------------------------------------------
# Tabellen aus dem PC Control Command Reference Guide (TS-890S)
# --------------------------------------------------------------------------

# OM-Parameter P2
MODES = [('1', 'LSB'), ('2', 'USB'), ('3', 'CW'), ('7', 'CW-R'), ('4', 'FM'),
         ('5', 'AM'), ('6', 'FSK'), ('9', 'FSK-R'), ('A', 'PSK'),
         ('B', 'PSK-R'), ('C', 'LSB-D'), ('D', 'USB-D'), ('E', 'FM-D'),
         ('F', 'AM-D')]
MODE_NAME = dict(MODES)

# BD-Bandnummer, Name, Suchbereich in Hz (zur Erkennung des aktuellen Bandes)
BANDS = [(0, '1.8', 1.6e6, 2.2e6), (1, '3.5', 3.0e6, 4.2e6),
         (2, '7', 6.8e6, 7.5e6), (3, '10', 10.0e6, 10.2e6),
         (4, '14', 13.9e6, 14.5e6), (5, '18', 18.0e6, 18.2e6),
         (6, '21', 20.9e6, 21.6e6), (7, '24', 24.8e6, 25.0e6),
         (8, '28', 27.9e6, 29.8e6), (9, '50', 49.0e6, 54.1e6)]
GEN_BAND = 10

# --- TS-590S/SG (PC Control Command Reference Guide TS-590S/SG) ---
MODES_590 = [('1', 'LSB'), ('2', 'USB'), ('3', 'CW'), ('7', 'CW-R'), ('4', 'FM'),
             ('5', 'AM'), ('6', 'FSK'), ('9', 'FSK-R'), ('C', 'LSB-D'),
             ('D', 'USB-D'), ('E', 'FM-D'), ('F', 'AM-D')]
RX_COMBO_590 = {
    'agc_cb': [('AGC Aus', '0'), ('Slow', '1'), ('Fast', '2')],
    'pre_cb': [('Preamp Aus', '0'), ('Preamp Ein', '1')],
    'att_cb': [('ATT Aus', '0'), ('ATT Ein', '1')],
    'nw_cb': [('Notch Normal', '0'), ('Notch Weit', '1')],
}
PB590_SSB_LOW = [0, 50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
PB590_SSB_HIGH = [1000 + 200 * i for i in range(10)] + [3000, 3400, 4000, 5000]
PB590_AM_LOW = [0, 100, 200, 300]
PB590_AM_HIGH = [2500, 3000, 4000, 5000]
PB590_SHIFT_S = [1000 + 100 * i for i in range(12)] + [2210]
PB590_SHIFT_SG = [1000, 1100, 1200, 1300, 1400, 1500, 1600, 1700, 1750, 1800,
                  1900, 2000, 2100, 2210]
PB590_WIDTH = [50, 80, 100, 150, 200, 250, 300, 400, 500, 600, 1000, 1500,
               2000, 2500]
PB590_CW_SHIFT = [300 + 50 * i for i in range(15)]
PB590_FSK_WIDTH = [250, 500, 1000, 1500]


def pb590_spec(code, sg=False):
    """Passband-Regler je Mode: {'low'/'high': (Befehl, Tabelle, Titel, in_Hz)}."""
    if code in ('1', '2', '4', 'E'):
        return {'low': ('SL', PB590_SSB_LOW, 'Low-Cut', False),
                'high': ('SH', PB590_SSB_HIGH, 'High-Cut', False)}
    if code in ('C', 'D'):
        return {'low': ('SH', PB590_SHIFT_SG if sg else PB590_SHIFT_S, 'Shift', False),
                'high': ('SL', PB590_WIDTH, 'Bandbreite', False)}
    if code in ('5', 'F'):
        return {'low': ('SL', PB590_AM_LOW, 'Low-Cut', False),
                'high': ('SH', PB590_AM_HIGH, 'High-Cut', False)}
    if code in ('3', '7'):
        return {'low': ('IS', PB590_CW_SHIFT, 'Shift', True),
                'high': ('FW', PB590_WIDTH, 'Bandbreite', True)}
    if code in ('6', '9'):
        return {'low': None, 'high': ('FW', PB590_FSK_WIDTH, 'Bandbreite', True)}
    return None

STEPS = [('1 Hz', 1), ('10 Hz', 10), ('100 Hz', 100), ('500 Hz', 500),
         ('1 kHz', 1000), ('2,5 kHz', 2500), ('5 kHz', 5000),
         ('9 kHz', 9000), ('10 kHz', 10000), ('100 kHz', 100000),
         ('1 MHz', 1000000)]

ROOFING = [('Auto', '0'), ('270 Hz', '1'), ('500 Hz', '2'),
           ('2,7 kHz', '3'), ('6 kHz', '4'), ('15 kHz', '5')]
IF_SHAPE = [('Sharp', '0'), ('Medium', '1'), ('Soft', '2')]
AF_TYPE = [('Narrow', '0'), ('Medium', '1'), ('Wide', '2')]

# SL/SH: ID -> Hz
SSB_LOW = [0, 50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 1000, 1100,
           1200, 1300, 1400, 1500, 1600, 1700, 1800, 1900, 2000]
AM_LOW = [0, 100, 200, 300]
FM_LOW = [0, 50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
SSB_HIGH = [600 + 100 * i for i in range(25)] + [3400, 4000, 5000]
AM_HIGH = [2000 + 100 * i for i in range(11)] + [3500, 4000, 5000]
FM_HIGH = [1000 + 100 * i for i in range(21)] + [3400, 4000, 5000]
CW_WIDTH = [50, 80, 100, 150, 200, 250, 300, 350, 400, 450, 500, 600, 700,
            800, 900, 1000, 1500, 2000, 2500]
FSK_WIDTH = [250, 300, 350, 400, 450, 500, 1000, 1500]
PSK_WIDTH = [50, 80, 100, 150, 200, 250, 300, 350, 400, 450, 500, 600, 700,
             800, 900, 1000, 1200, 1400, 1500, 1600, 1800, 2000, 2200, 2400,
             2600, 2800, 3000]

# Bandscope-Spans (BS4). Das Original-Script kennt 8 Stufen, das Handbuch
# von 2019 nur 7 - daher umschaltbar.
SPANS_SCRIPT = [5000, 10000, 20000, 30000, 50000, 100000, 200000, 500000]
SPANS_MANUAL = [5000, 10000, 25000, 50000, 100000, 200000, 500000]

CW_ALLOWED = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 '\"()*+,-./:=?@"
                 "[_<#>%]\\")


def expanded_span(span):
    """Gespreizter Bereich der Scope-Daten bei EXPAND=ON."""
    if span <= 100000:
        return span * 3
    if span == 200000:
        return 400000
    return span


def band_of(freq):
    if freq is None:
        return None
    for num, _name, lo, hi in BANDS:
        if lo <= freq <= hi:
            return num
    return GEN_BAND


def ch_label(n):
    if n < 100:
        return f"{n:02d}"
    if n < 110:
        return f"P{n - 100:02d}"
    return f"E{n - 110:02d}"


def parse_freq(text):
    """'14.074' -> MHz, '14074' -> kHz, '14074000' -> Hz."""
    t = text.strip().replace(',', '.')
    if not t:
        return None
    try:
        v = float(t)
    except ValueError:
        return None
    if '.' in t:
        return int(round(v * 1e6))
    if v < 100000:
        return int(round(v * 1000))
    return int(v)


# --------------------------------------------------------------------------
# KNS-Verbindung
# --------------------------------------------------------------------------

class KnsClient(QObject):
    """TCP-Verbindung zum TS-890S inkl. ##CN/##ID-Login und Nachrichtenzerlegung."""
    message = pyqtSignal(str)   # eine komplette CAT-Antwort inkl. ';'
    ready = pyqtSignal()
    closed = pyqtSignal(str)
    status = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = 'idle'    # idle, connecting, cn, id, ready
        self.recent = deque(maxlen=4)
        self._cred = None
        self._buf = bytearray()
        self._queue = deque()

        self.sock = QTcpSocket(self)
        self.sock.connected.connect(self._on_connected)
        self.sock.readyRead.connect(self._on_read)
        self.sock.disconnected.connect(self._on_disconnected)
        err_sig = getattr(self.sock, 'errorOccurred', None) or self.sock.error
        err_sig.connect(self._on_error)

        self._qtimer = QTimer(self)
        self._qtimer.setInterval(25)
        self._qtimer.timeout.connect(self._pump)

        self._login_timer = QTimer(self)
        self._login_timer.setSingleShot(True)
        self._login_timer.timeout.connect(
            lambda: self._fail('Zeitüberschreitung beim Verbindungsaufbau'))

        # Ohne Kommunikation trennt der TS-890S nach 10 s.
        self._hb = QTimer(self)
        self._hb.setInterval(4000)
        self._hb.timeout.connect(lambda: self.send('ID;', quiet=True))

    # -- Verbindung ------------------------------------------------------
    def connect_to(self, host, account, is_admin, password):
        if self.state != 'idle':
            return
        self._cred = (account, is_admin, password)
        self._buf.clear()
        self._queue.clear()
        self.state = 'connecting'
        self.status.emit(f'Verbinde mit {host} …')
        self._login_timer.start(10000)
        self.sock.connectToHost(host, KNS_PORT)

    def disconnect_from(self):
        if self.state != 'idle':
            self._fail('Getrennt')

    def _fail(self, reason):
        self._login_timer.stop()
        self._hb.stop()
        self._qtimer.stop()
        self._queue.clear()
        self.state = 'idle'
        self.sock.abort()
        self.status.emit(reason)
        self.closed.emit(reason)

    def _on_connected(self):
        self.state = 'cn'
        self._write('##CN;')

    def _on_disconnected(self):
        if self.state != 'idle':
            self._fail('Verbindung vom Funkgerät getrennt')

    def _on_error(self, _err):
        if self.state != 'idle':
            self._fail(self.sock.errorString())

    # -- Senden ----------------------------------------------------------
    def _write(self, text):
        if self.sock.state() == QAbstractSocket.ConnectedState:
            self.sock.write(text.encode('utf-8'))

    def send(self, cmd, quiet=False):
        if self.state != 'ready':
            return
        self._write(cmd)
        if not quiet:
            self.recent.append(cmd)

    def send_later(self, cmd):
        """Gedrosselt senden (25 ms Abstand), für Sammelabfragen."""
        if self.state != 'ready':
            return
        self._queue.append(cmd)
        if not self._qtimer.isActive():
            self._qtimer.start()

    def _pump(self):
        if self._queue and self.state == 'ready':
            cmd = self._queue.popleft()
            self._write(cmd)
            self.recent.append(cmd)
        else:
            self._qtimer.stop()

    # -- Empfangen -------------------------------------------------------
    def _on_read(self):
        self._buf += bytes(self.sock.readAll())
        while True:
            idx = self._buf.find(b';')
            if idx < 0:
                break
            msg = bytes(self._buf[:idx + 1]).decode('utf-8', 'replace').strip()
            del self._buf[:idx + 1]
            if msg:
                self._handle(msg)

    def _handle(self, m):
        if self.state == 'cn':
            if m == '##CN1;':
                self.state = 'id'
                account, is_admin, pw = self._cred
                self._write(f'##ID{0 if is_admin else 1}'
                            f'{len(account):02}{len(pw):02}{account}{pw};')
            elif m == '##CN0;':
                self._fail('Verbindung abgelehnt - läuft schon eine andere '
                           'LAN-Verbindung (ARCP-890, altes Script)?')
        elif self.state == 'id':
            if m == '##ID1;':
                self.state = 'ready'
                self._login_timer.stop()
                self._hb.start()
                self.status.emit('Verbunden')
                self.ready.emit()
            elif m == '##ID0;':
                self._fail('Anmeldung fehlgeschlagen (Konto/Passwort prüfen)')
        elif self.state == 'ready':
            self.message.emit(m)


# --------------------------------------------------------------------------
# Eigene Widgets
# --------------------------------------------------------------------------

BASE_QSS = (
    'QMainWindow::separator { background: palette(mid); width: 3px; height: 3px; }\n'
    'QMainWindow::separator:hover { background: palette(highlight); }\n')


class DockTitleBar(QWidget):
    """Titelzeile eines Docks mit Knöpfen: minimale Größe, floatend, schließen."""

    def __init__(self, dock, on_minimize):
        super().__init__(dock)
        self.dock = dock
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.setSpacing(2)
        lay.addStretch(1)
        self.btns = []
        for txt, tip, fn in (
                ('\u25a3', 'Dock auf minimale Größe verkleinern', lambda: on_minimize(dock)),
                ('\u29c9', 'Dock abtrennen / wieder andocken',
                 lambda: dock.setFloating(not dock.isFloating())),
                ('\u2715', 'Dock schließen', dock.close)):
            b = QToolButton(self)
            b.setText(txt)
            b.setToolTip(T(tip))
            b.setAutoRaise(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _c=False, f=fn: f())
            lay.addWidget(b)
            self.btns.append(b)
        dock.windowTitleChanged.connect(lambda _t: self.update())

    def sizeHint(self):
        h = max(self.fontMetrics().height() + 8, 22)
        return QSize(100, h)

    def minimumSizeHint(self):
        return QSize(60, self.sizeHint().height())

    def paintEvent(self, _ev):
        p = QStylePainter(self)
        opt = QStyleOptionDockWidget()
        opt.initFrom(self)
        opt.rect = self.rect()
        opt.title = self.dock.windowTitle()
        opt.closable = opt.floatable = opt.movable = False
        p.drawControl(QStyle.CE_DockWidgetTitle, opt)


def mono_font():
    """Nichtproportionale Schrift (Consolas / DejaVu Sans Mono / Courier ...)."""
    f = QFont()
    f.setFamilies(['Consolas', 'DejaVu Sans Mono', 'Menlo', 'Liberation Mono',
                   'Courier New', 'monospace'])
    f.setStyleHint(QFont.Monospace)
    f.setFixedPitch(True)
    return f


class FreqDisplay(QWidget):
    """Frequenzanzeige; Mausrad über einer Ziffer stellt diese Dezimalstelle,
    Klick oben/unten in die Ziffer zählt hoch/runter."""
    tune = pyqtSignal(int)   # Änderung in Hz (mit Vorzeichen)

    def __init__(self, parent=None):
        super().__init__(parent)
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        font.setPointSize(28)
        font.setBold(True)
        self.setFont(font)
        self.setMinimumHeight(64)
        self.setMinimumWidth(330)
        self._freq = None
        self._active = False
        self._cells = []
        self._wheel = 0
        self.default_step = 1000
        self.tuning_enabled = True
        self.setCursor(Qt.PointingHandCursor)

    def set_scale(self, factor):
        """Schrift und Mindestgröße mit der Dock-Schriftgröße skalieren."""
        font = self.font()
        font.setPointSizeF(28 * factor)
        self.setFont(font)
        self.setMinimumSize(int(330 * factor), int(64 * factor))
        self.updateGeometry()
        self.update()

    def set_freq(self, hz):
        if hz != self._freq:
            self._freq = hz
            self.update()

    def set_active(self, active):
        if active != self._active:
            self._active = active
            self.update()

    def _glyphs(self):
        if self._freq is None:
            return [(c, None) for c in '--.---.---']
        s = str(self._freq).rjust(7, '0')
        out = []
        n = len(s)
        for i, ch in enumerate(s):
            exp = n - 1 - i
            out.append((ch, exp))
            if exp > 0 and exp % 3 == 0:
                out.append(('.', None))
        return out

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#101820'))
        p.drawRoundedRect(self.rect(), 6, 6)
        fm = self.fontMetrics()
        glyphs = self._glyphs()
        total = sum(fm.horizontalAdvance(c) for c, _ in glyphs)
        x = self.width() - 14 - total
        y = (self.height() + fm.ascent() - fm.descent()) // 2
        p.setPen(QColor('#39ff7a') if self._active else QColor('#8a9a8f'))
        self._cells = []
        for ch, exp in glyphs:
            w = fm.horizontalAdvance(ch)
            p.drawText(x, y, ch)
            self._cells.append((x, x + w, exp))
            x += w

    def _exp_at(self, x):
        for x0, x1, exp in self._cells:
            if x0 <= x < x1:
                return exp
        return None

    def wheelEvent(self, e):
        if not self.tuning_enabled or self._freq is None:
            return
        self._wheel += e.angleDelta().y()
        n = int(self._wheel / 120)
        if n == 0:
            return
        self._wheel -= n * 120
        exp = self._exp_at(e.pos().x())
        step = 10 ** exp if exp is not None else self.default_step
        self.tune.emit(n * step)

    def mousePressEvent(self, e):
        if not self.tuning_enabled or self._freq is None:
            return
        exp = self._exp_at(e.pos().x())
        if exp is None:
            return
        sign = 1 if e.pos().y() < self.height() / 2 else -1
        self.tune.emit(sign * 10 ** exp)


class SliderBinding(QObject):
    """Verbindet einen im .ui definierten QSlider + Wert-Label: Anzeige des
    Wertes, gedrosseltes Senden (nur bei Benutzeraktion), set_value() ohne
    Rücksenden."""
    changed = pyqtSignal(int)

    def __init__(self, slider, value_lbl, fmt=str, parent=None):
        super().__init__(parent)
        self.slider = slider
        self.value_lbl = value_lbl
        self.fmt = fmt
        self._block = False
        self._pending = slider.value()
        value_lbl.setText(fmt(slider.value()))
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(60)
        self._timer.timeout.connect(lambda: self.changed.emit(self._pending))
        slider.valueChanged.connect(self._on_value)

    def _on_value(self, v):
        self.value_lbl.setText(self.fmt(v))
        if self._block:
            return
        self._pending = v
        if not self._timer.isActive():
            self._timer.start()

    def set_value(self, v):
        if self.slider.isSliderDown():
            return
        self._block = True
        self.slider.setValue(v)
        self._block = False


def set_combo(cb, data):
    i = cb.findData(data)
    if i >= 0:
        cb.blockSignals(True)
        cb.setCurrentIndex(i)
        cb.blockSignals(False)


def fill_combo(cb, items):
    cb.blockSignals(True)
    cb.clear()
    for text, data in items:
        cb.addItem(text, data)
    cb.blockSignals(False)


def set_data(cb, datas):
    """Weist den im .ui definierten Combo-Einträgen ihre Kommandowerte zu."""
    if cb.count() != len(datas):
        raise RuntimeError(f'{cb.objectName()}: .ui hat {cb.count()} Einträge, '
                           f'Programm erwartet {len(datas)}')
    for i, d in enumerate(datas):
        cb.setItemData(i, d)


def find_ui_file(name='ts890_control.ui'):
    """Sucht die UI-Datei zuerst neben Programm/EXE (dort editierbar), dann im
    PyInstaller-Bundle."""
    dirs = []
    if getattr(sys, 'frozen', False):
        dirs.append(os.path.dirname(os.path.abspath(sys.executable)))
        if hasattr(sys, '_MEIPASS'):
            dirs.append(sys._MEIPASS)
    else:
        dirs.append(os.path.dirname(os.path.abspath(__file__)))
    dirs.append(os.getcwd())
    for d in dirs:
        path = os.path.join(d, name)
        if os.path.isfile(path):
            return path
    return None


def theme_dirs():
    """Ordner mit QSS-Themes. Der Ordner neben Programm/EXE hat Vorrang vor dem
    in die EXE eingepackten (gleiche Namen überschreiben dort)."""
    dirs = []
    if getattr(sys, 'frozen', False):
        dirs.append(os.path.join(os.path.dirname(os.path.abspath(sys.executable)), 'themes'))
        if hasattr(sys, '_MEIPASS'):
            dirs.append(os.path.join(sys._MEIPASS, 'themes'))
    else:
        dirs.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'themes'))
    return dirs


def collect_themes():
    """{Name: Pfad} aller *.qss-Dateien aus den Theme-Ordnern."""
    found = {}
    for d in theme_dirs():
        for path in sorted(glob.glob(os.path.join(d, '*.qss')), key=str.lower):
            found.setdefault(os.path.splitext(os.path.basename(path))[0], path)
    return dict(sorted(found.items(), key=lambda kv: kv[0].lower()))


def load_qss(path):
    """Liest ein QSS und macht relative url(...)-Pfade absolut, damit Bilder
    unabhängig vom Arbeitsverzeichnis gefunden werden."""
    with open(path, encoding='utf-8', errors='replace') as f:
        text = f.read()
    base = os.path.dirname(os.path.abspath(path))

    def fix(m):
        q, ref = m.group(1), m.group(2).strip()
        if ref.startswith(':') or os.path.isabs(ref) or '://' in ref:
            return m.group(0)
        full = os.path.join(base, ref)
        if os.path.exists(full):
            return f'url({q}{full.replace(os.sep, "/")}{q})'
        return m.group(0)
    return re.sub(r"url\(\s*(['\"]?)([^)'\"]+)\1\s*\)", fix, text)


class SpectrumView(QWidget):
    """Spektrum (Linie, optional Peak-Hold) mit Wasserfall aus den ##DD2-Daten.
    Rohwerte 0x00 (0 dB, ganz oben) ... 0x8C (-100 dB, Boden)."""
    clicked_freq = pyqtSignal(float)    # Linksklick -> Frequenz in Hz
    wheel_steps = pyqtSignal(int, bool)  # Mausrad: Rasten (+ = hoch), Shift gedrückt
    spot_clicked = pyqtSignal(float)    # Linksklick auf einen Cluster-Spot -> Frequenz in Hz
    ROWS = 160                                  # Zeilen des Wasserfalls
    FULL = 140                                  # Rohwert für -100 dB

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.data = None            # list[int] 0..140 (Dämpfung unter 0 dB)
        self.peak = None
        self.dirty = False
        self.show_waterfall = True
        self.show_peak = False
        self.lo = self.hi = self.marker = None
        self.spots = []             # [(freq_hz, call)] aus dem DX-Cluster
        self.wf = QImage(640, self.ROWS, QImage.Format_RGB32)
        self.wf.fill(QColor(0, 0, 40))
        self._lut = self._make_lut()
        self._plot = QRect()
        self._hover = None

    @staticmethod
    def _make_lut():
        stops = [(0.0, (0, 0, 40)), (0.25, (0, 40, 160)), (0.5, (0, 190, 190)),
                 (0.75, (240, 220, 0)), (1.0, (255, 40, 0))]
        lut = []
        for i in range(256):
            x = i / 255
            for (x0, c0), (x1, c1) in zip(stops, stops[1:]):
                if x <= x1:
                    f = (x - x0) / (x1 - x0)
                    lut.append(QColor(*[int(a + (b - a) * f) for a, b in zip(c0, c1)]).rgb())
                    break
        return lut

    def reset(self):
        self.data = self.peak = None
        self.wf.fill(QColor(0, 0, 40))
        self.dirty = False
        self.update()

    def reset_peak(self):
        self.peak = None

    def push(self, raw):
        self.data = [min(v, self.FULL) for v in raw]
        self.dirty = True

    def set_spots(self, spots):
        self.spots = list(spots)
        self.update()

    def _spot_at(self, x):
        """Frequenz des Spots unter Pixel x (max. 5 px Abstand) oder None."""
        r = self._plot
        if self.lo is None or not self.spots or r.width() <= 0:
            return None
        span = self.hi - self.lo
        best = None
        for f, _c in self.spots:
            if self.lo <= f <= self.hi:
                d = abs(r.left() + (f - self.lo) / span * r.width() - x)
                if d <= 5 and (best is None or d < best[0]):
                    best = (d, f)
        return best[1] if best else None

    def set_edges(self, lo, hi, marker):
        self.lo, self.hi, self.marker = lo, hi, marker

    def refresh(self):
        """Pro Anzeigetakt: Peak-Hold und Wasserfall fortschreiben, neu zeichnen."""
        if not self.dirty or self.data is None:
            return
        self.dirty = False
        d = self.data
        if self.show_peak:
            if self.peak is None or len(self.peak) != len(d):
                self.peak = list(d)
            else:   # Maximalwert halten (kleiner Rohwert = stärker), langsam abklingen lassen
                self.peak = [min(min(p + 0.15, self.FULL), v) for p, v in zip(self.peak, d)]
        else:
            self.peak = None
        if self.show_waterfall:
            painter = QPainter(self.wf)           # Wasserfall um eine Zeile nach unten schieben
            painter.drawImage(0, 1, self.wf.copy(0, 0, self.wf.width(), self.wf.height() - 1))
            painter.end()
            n, w = len(d), self.wf.width()
            for x in range(w):
                lvl = 255 - int(255 * d[min(n - 1, x * n // w)] / self.FULL)
                self.wf.setPixel(x, 0, self._lut[max(0, min(255, lvl))])
        self.update()

    # ---- Geometrie / Frequenz
    def _x_to_freq(self, x):
        r = self._plot
        if self.lo is None or r.width() <= 0:
            return None
        return self.lo + (x - r.left()) / r.width() * (self.hi - self.lo)

    def mousePressEvent(self, ev):
        self._press = ev.pos() if ev.button() == Qt.LeftButton else None

    def mouseReleaseEvent(self, ev):
        press, self._press = getattr(self, '_press', None), None
        if press is None or ev.button() != Qt.LeftButton:
            return
        if (ev.pos() - press).manhattanLength() > 4:      # Ziehen zählt nicht als Klick
            return
        f = self._x_to_freq(ev.x())
        if f is not None and self._plot.contains(ev.pos()):
            sf = self._spot_at(ev.x())
            if sf is not None:
                self.spot_clicked.emit(sf)
            else:
                self.clicked_freq.emit(f)

    def wheelEvent(self, ev):
        self._whl = getattr(self, '_whl', 0) + ev.angleDelta().y()
        n = int(self._whl / 120)
        if n:
            self._whl -= n * 120
            self.wheel_steps.emit(n, bool(ev.modifiers() & Qt.ShiftModifier))
        ev.accept()

    def mouseMoveEvent(self, ev):
        f = self._x_to_freq(ev.x())
        self._hover = f if (f is not None and self._plot.contains(ev.pos())) else None
        self.update()

    def leaveEvent(self, ev):
        self._hover = None
        self.update()

    @staticmethod
    def _nice_step(span, target=8):
        raw = span / target
        mag = 10 ** math.floor(math.log10(raw))
        for m in (1, 2, 5, 10):
            if raw <= m * mag:
                return m * mag
        return 10 * mag

    def _paint_spots(self, p, r, spec, fm):
        """Spots als Linie mit Rufzeichen; Beschriftungen auf Zeilen verteilt."""
        span = self.hi - self.lo
        lh = fm.height() + 1
        lanes = max(1, min(6, (spec.height() // 2) // lh))
        ends = [-1e9] * lanes
        for f, call in self.spots:
            if not self.lo <= f <= self.hi:
                continue
            x = r.left() + int((f - self.lo) / span * r.width())
            w = fm.horizontalAdvance(call) + 6
            lane = next((i for i in range(lanes) if ends[i] + 2 <= x), None)
            if lane is None:
                lane = min(range(lanes), key=lambda i: ends[i])
            ends[lane] = x + w
            y = spec.top() + 2 + lane * lh
            p.setPen(QPen(QColor(255, 120, 255, 170), 1))
            p.drawLine(x, y, x, spec.bottom())
            box = QRect(x, y, min(w, self.width() - x - 2), fm.height())
            p.fillRect(box, QColor(60, 20, 70, 220))
            p.setPen(QColor(255, 190, 255))
            p.drawText(box.adjusted(3, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, call)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(14, 16, 24))
        fm = p.fontMetrics()
        left, right, top, bottom = 38, 8, 6, fm.height() + 6
        r = QRect(left, top, self.width() - left - right, self.height() - top - bottom)
        if r.width() < 40 or r.height() < 40:
            p.end()
            return
        if self.show_waterfall:
            h_spec = int(r.height() * 0.55)
            spec = QRect(r.left(), r.top(), r.width(), h_spec)
            wfr = QRect(r.left(), r.top() + h_spec + 2, r.width(), r.height() - h_spec - 2)
        else:
            spec, wfr = r, None
        self._plot = QRect(r)
        p.setPen(QPen(QColor(60, 66, 80), 1))
        p.drawRect(spec)
        for db in range(0, -101, -20):          # dB-Raster
            y = min(spec.top() + int(-db / 100 * spec.height()), spec.bottom())
            p.setPen(QPen(QColor(40, 46, 60), 1, Qt.DotLine))
            p.drawLine(spec.left(), y, spec.right(), y)
            p.setPen(QColor(150, 156, 170))
            p.drawText(2, y + fm.ascent() // 2 - 1, f'{db}')
        ok = self.lo is not None and self.hi is not None and self.hi > self.lo
        if ok:
            span = self.hi - self.lo
            step = self._nice_step(span)
            dec = math.ceil(-math.log10(step / 1000)) if step < 1000 else 0
            f = math.ceil(self.lo / step) * step
            while f <= self.hi:
                x = r.left() + int((f - self.lo) / span * r.width())
                p.setPen(QPen(QColor(40, 46, 60), 1, Qt.DotLine))
                p.drawLine(x, spec.top(), x, spec.bottom())
                p.setPen(QColor(150, 156, 170))
                lab = f'{f / 1000:.{max(0, dec)}f}'
                tx = min(max(x - fm.horizontalAdvance(lab) // 2, 2), self.width() - fm.horizontalAdvance(lab) - 2)
                p.drawText(tx, self.height() - 4, lab)
                f += step
        else:
            p.setPen(QColor(150, 156, 170))
            p.drawText(r.left() + 6, self.height() - 4, T('(Frequenzbereich unbekannt)'))
        if self.data:                           # Kurve
            def pts(arr):
                n = len(arr)
                return [QPointF(spec.left() + i * (spec.width() - 1) / max(1, n - 1),
                                spec.top() + arr[i] / self.FULL * (spec.height() - 1))
                        for i in range(n)]
            poly = pts(self.data)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(40, 140, 220, 70))
            p.drawPolygon(QPolygonF(poly + [QPointF(spec.right(), spec.bottom()),
                                            QPointF(spec.left(), spec.bottom())]))
            p.setBrush(Qt.NoBrush)
            if self.peak:
                p.setPen(QPen(QColor(255, 200, 40), 1))
                p.drawPolyline(QPolygonF(pts(self.peak)))
            p.setPen(QPen(QColor(80, 200, 255), 1))
            p.drawPolyline(QPolygonF(poly))
        if wfr is not None:
            p.drawImage(wfr, self.wf)
            p.setPen(QPen(QColor(60, 66, 80), 1))
            p.drawRect(wfr)
        if ok and self.spots:
            self._paint_spots(p, r, spec, fm)
        if ok:
            span = self.hi - self.lo
            if self.marker is not None and self.lo <= self.marker <= self.hi:
                x = r.left() + int((self.marker - self.lo) / span * r.width())
                p.setPen(QPen(QColor(255, 70, 70), 1))
                p.drawLine(x, r.top(), x, r.bottom())
            if self._hover is not None:
                x = r.left() + int((self._hover - self.lo) / span * r.width())
                p.setPen(QPen(QColor(200, 200, 200), 1, Qt.DashLine))
                p.drawLine(x, r.top(), x, r.bottom())
                lab = f'{self._hover / 1000:.3f} kHz'
                p.setPen(QColor(230, 230, 230))
                p.drawText(min(x + 4, r.right() - fm.horizontalAdvance(lab)),
                           spec.top() + fm.ascent() + 2, lab)
        p.end()


# --------------------------------------------------------------------------
# Hauptfenster
# --------------------------------------------------------------------------

class SMeterView(QWidget):
    """Analoges Zeigerinstrument (S / PO / SWR / IC / ALC) nach Vorbild der
    TS-890S-/ARCP-Anzeige. Eingang sind die Meterwerte des Transceivers
    (0..70 'Punkte' wie bei SM und RM)."""
    W, H = 360.0, 250.0
    PIVOT = (180.0, 300.0)
    ANG = 33.0                        # +-Winkel des Zeigers (Grad von der Senkrechten)
    PO_LABELS = ((0, 0.0), (10, 0.18), (50, 0.45), (100, 0.75), (150, 1.0))
    SWR_LABELS = ((1, 0.0), (1.5, 0.25), (2, 0.45), (3, 0.70), ('∞', 1.0))
    IC_LABELS = ((0, 0.0), (5, 0.25), (10, 0.5), (15, 0.75), (20, 1.0))
    MODES = ('S', 'PWR', 'SWR', 'ALC', 'IC')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(240, 150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.tx = False
        self.s9 = 30.0
        self.mode = 'S'               # 'S' = automatisch (S im Empfang, PWR im Senden)
        self.raw_s = 0.0              # SM im Empfang (Punkte 0..70)
        self.raw = {'PWR': 0.0, 'SWR': 0.0, 'ALC': 0.0, 'IC': 0.0}
        self.shown = 0.0              # Zeigerstellung 0..1 (gedaempft)
        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self._step)

    # -- Eingaenge -----------------------------------------------------------
    def eff(self):
        """Tatsächlich angezeigte Größe."""
        if self.mode == 'S':
            return 'PWR' if self.tx else 'S'
        return self.mode

    def set_tx(self, tx):
        self.tx = bool(tx)
        if not self.tx:
            for k in ('PWR', 'SWR', 'IC'):   # Sendewerte sind im Empfang ungültig
                self.raw[k] = 0.0
        self._kick()

    def set_mode(self, mode):
        if mode in self.MODES:
            self.mode = mode
            self._kick()

    def set_value(self, kind, dots):
        """kind: 'S', 'PWR', 'SWR', 'ALC', 'IC'."""
        dots = max(0.0, min(70.0, float(dots)))
        if kind == 'S':
            self.raw_s = dots
        elif kind in self.raw:
            self.raw[kind] = dots
        self._kick()

    # -- Umrechnung ------------------------------------------------------------
    def set_s9(self, dots):
        """Lage von S9 in Punkten (TS-890S: 30 von 70; TS-590: 15 von 30 = 35 von 70)."""
        self.s9 = float(dots)
        self.update()

    def s_frac(self, dots):
        s9 = self.s9
        return 0.5 * dots / s9 if dots <= s9 else 0.5 + 0.5 * (dots - s9) / (70.0 - s9)

    @staticmethod
    def _interp(frac, table):
        pts = [(f, (v if not isinstance(v, str) else float('inf'))) for v, f in table]
        for (f0, v0), (f1, v1) in zip(pts, pts[1:]):
            if frac <= f1:
                if v1 == float('inf'):
                    t = (frac - f0) / (f1 - f0)
                    return v0 / (1.0 - 0.97 * t)       # steigt gegen unendlich
                return v0 + (v1 - v0) * (frac - f0) / (f1 - f0)
        return pts[-1][1]

    def dbm(self):
        d, s9 = self.raw_s, self.s9
        if d <= s9:
            return -73.0 - (9 - d * 9 / s9) * 6.0
        return -73.0 + (d - s9) * 60.0 / (70.0 - s9)

    def s_text(self):
        d, s9 = self.raw_s, self.s9
        if d <= s9:
            return f'S{int(round(d * 9 / s9))}'
        return f'S9+{int(round((d - s9) * 12.0 / (70.0 - s9)) * 5)}'

    def target(self):
        e = self.eff()
        if e == 'S':
            return self.s_frac(self.raw_s)
        return self.raw[e] / 70.0

    def readout(self):
        e = self.eff()
        if e == 'S':
            return f'{self.dbm():.0f} dBm'
        f = self.raw[e] / 70.0
        if e == 'PWR':
            return f'{self._interp(f, self.PO_LABELS):.0f} W'
        if e == 'SWR':
            v = self._interp(f, self.SWR_LABELS)
            return '∞' if v == float('inf') or f > 0.98 else f'{v:.1f}'
        if e == 'IC':
            return f'{f * 20:.1f} A'
        return f'ALC {int(round(f * 100))} %'

    # -- Animation ---------------------------------------------------------------
    def _kick(self):
        if not self.timer.isActive():
            self.timer.start()
        self.update()

    def _step(self):
        t = self.target()
        d = t - self.shown
        if abs(d) < 0.002:
            self.shown = t
            self.timer.stop()
        else:
            self.shown += d * (0.45 if d > 0 else 0.15)
        self.update()

    # -- Zeichnen ------------------------------------------------------------------
    def _pt(self, r, frac):
        th = math.radians(-self.ANG + 2 * self.ANG * frac)
        return QPointF(self.PIVOT[0] + r * math.sin(th), self.PIVOT[1] - r * math.cos(th))

    def _arc(self, p, r, f0, f1):
        rect = QRectF(self.PIVOT[0] - r, self.PIVOT[1] - r, 2 * r, 2 * r)
        a0 = 90 - (-self.ANG + 2 * self.ANG * f0)
        a1 = 90 - (-self.ANG + 2 * self.ANG * f1)
        p.drawArc(rect, int(a0 * 16), int((a1 - a0) * 16))

    def _tick(self, p, r, f, ln):
        p.drawLine(self._pt(r, f), self._pt(r + ln, f))

    def _label(self, p, text, r, f, size, color, bold=True):
        font = QFont('Arial', 1)
        font.setPixelSize(size)
        font.setBold(bold)
        p.setFont(font)
        p.setPen(QColor(color))
        c = self._pt(r, f)
        box = QRectF(c.x() - 30, c.y() - 10, 60, 20)
        p.drawText(box, Qt.AlignCenter, str(text))

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w, h = self.width(), self.height()
        s = min(w / self.W, h / self.H)
        p.fillRect(self.rect(), QColor('#101010'))
        p.translate((w - self.W * s) / 2, (h - self.H * s) / 2)
        p.scale(s, s)
        p.setClipRect(QRectF(0, 0, self.W, self.H))
        grad = QLinearGradient(0, 0, 0, self.H)
        grad.setColorAt(0, QColor('#232323'))
        grad.setColorAt(1, QColor('#0c0c0c'))
        p.fillRect(QRectF(0, 0, self.W, self.H), grad)

        YEL, ORA, DIM = '#f2d04a', '#ff6a1f', '#8a7a2e'
        # --- S-Skala ---
        rS = 250.0
        pen = QPen(QColor(YEL), 2)
        p.setPen(pen)
        self._arc(p, rS, 0.0, 0.5)
        pen = QPen(QColor(ORA), 7)
        pen.setCapStyle(Qt.FlatCap)
        p.setPen(pen)
        self._arc(p, rS - 2, 0.5, 1.0)
        p.setPen(QPen(QColor(YEL), 1.5))
        for sv in range(1, 10):
            f = self.s_frac(sv * self.s9 / 9.0)
            self._tick(p, rS, f, 7 if sv % 2 else 4)
        for sv in (1, 3, 5, 7, 9):
            self._label(p, sv, rS + 18, self.s_frac(sv * self.s9 / 9.0), 12, YEL)
        for db, col in ((20, ORA), (40, ORA), (60, ORA)):
            f = self.s_frac(self.s9 + db * (70.0 - self.s9) / 60.0)
            p.setPen(QPen(QColor(ORA), 1.5))
            self._tick(p, rS, f, 9)
            self._label(p, f'+{db}', rS + 20, f, 12, ORA)
        self._label(p, 'dB', rS + 38, 0.88, 11, ORA)
        self._label(p, 'S', rS + 22, -0.07, 20, YEL)

        # --- PO / IC / SWR-Skalen ---
        def scale(name, r, labels, key, unit, unit_f):
            on = self.eff() == key
            col = YEL if on else DIM
            p.setPen(QPen(QColor(col), 1.5))
            self._arc(p, r, 0.0, 1.0)
            for v, f in labels:
                self._tick(p, r, f, -6)
                self._label(p, v, r - 14, f, 10, col, bold=on)
            self._label(p, name, r - 2, -0.11, 12, col)
            self._label(p, unit, r - 2, unit_f, 12, col)
        scale('PO', 200.0, self.PO_LABELS, 'PWR', 'W', 1.07)
        scale('IC', 170.0, self.IC_LABELS, 'IC', 'A', 1.07)
        scale('SWR', 140.0, self.SWR_LABELS, 'SWR', '', 1.07)

        # --- ALC-Bogen ---
        a_on = self.eff() == 'ALC'
        rA, d0, d1 = 105.0, -48.0, -10.0
        f_alc = self.raw['ALC'] / 70.0
        p.setPen(QPen(QColor('#3a3a3a'), 5))
        self._arc_deg(p, rA, d0, d1)
        p.setPen(QPen(QColor(ORA if a_on else '#c98a2a'), 5))
        self._arc_deg(p, rA, d0, d0 + (d1 - d0) * f_alc)
        self._label(p, 'ALC', rA + 4, (d0 - 8 + self.ANG) / (2 * self.ANG), 12,
                    YEL if a_on else DIM)

        # --- Zeiger ---
        f = max(0.0, min(1.0, self.shown))
        p.setPen(QPen(QColor('#ff5a2a'), 2.2))
        p.drawLine(self._pt(rS + 6, f), self._pt(60, f))
        p.setPen(QPen(QColor('#101010'), 1))
        # --- Zahlenanzeige ---
        font = QFont('Arial', 1)
        font.setPixelSize(22)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor('#d8d8d8'))
        p.drawText(QRectF(160, 214, 190, 32), Qt.AlignCenter, self.readout())
        p.end()

    def _arc_deg(self, p, r, d0, d1):
        # Teilbogen um den Drehpunkt, Winkel in Grad von der Senkrechten
        rect = QRectF(self.PIVOT[0] - r, self.PIVOT[1] - r, 2 * r, 2 * r)
        if d1 > d0:
            p.drawArc(rect, int((90 - d0) * 16), int((d0 - d1) * 16))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('TS-890S Control')
        self.settings = QSettings('ts890_control', 'ts890_control')

        self.client890 = KnsClient(self)
        self.client590 = rig590.Ts590Client(self)
        for cl in (self.client890, self.client590):
            cl.message.connect(self.on_msg)
            cl.ready.connect(self.on_ready)
            cl.closed.connect(self.on_closed)
            cl.status.connect(self.on_status)
        self.kns = self.client890      # aktiver Client (siehe _apply_rig)
        self.is590 = False
        self.menu_mod, self.eq_mod = menu, eq
        self.pb_spec = None

        # Funkgerätezustand
        self.fa = self.fb = None
        self.fr = None            # 0=A 1=B 3=Memory
        self.ft = None
        self.vfo_mode = [None, None]
        self.rx_mode = None       # Mode des RX-Anzeigefeldes (OM0)
        self.tx_active = False
        self.power_state = None   # PS: 0=aus 1=ein 2/3=im Übergang, None=unbekannt
        self._queried = False
        self.dock_styles = {}     # Dock-Name -> {'size': pt, 'bg': '#rrggbb'}
        self.theme_path = ''      # '' = Standard (Fusion), sonst QSS-Datei
        self.mem_mode = False
        self.mem_ch = None
        self.mem_freq = None
        self.filt = None
        self.pb_kind = None
        # Bandscope
        self.bs_mode = None
        self.bs_span_idx = None
        self.bs_expanded = False
        self.bs_lo = self.bs_hi = None
        self.n1_addr = None
        self.udp = QUdpSocket(self)
        self._dd_count = 0
        self._dd_sent = 0
        self.scope_active = False
        # CW
        self.cw_chunks = deque()
        self.cw_buf_free = True

        self._setup_ui()
        self._load_settings()
        self._arrange_default()
        self.resize(1250, 800)
        self._restore_layout()
        self._restore_theme()
        self._apply_rig()
        self._setup_profiles()
        self._fit_done = False

        self.meter_timer = QTimer(self)
        self.meter_timer.setInterval(200)
        self.meter_timer.timeout.connect(self._poll_meter)

        self.cw_timer = QTimer(self)
        self.cw_timer.setInterval(150)
        self.cw_timer.timeout.connect(self._cw_tick)

        self.mode_refresh = QTimer(self)
        self.mode_refresh.setSingleShot(True)
        self.mode_refresh.setInterval(120)
        self.mode_refresh.timeout.connect(self._refresh_vfo_modes)

        self.offset_timer = QTimer(self)
        self.offset_timer.setSingleShot(True)
        self.offset_timer.setInterval(200)
        self.offset_timer.timeout.connect(self._send_offset)

    # ------------------------------------------------------------------
    # UI: Aussehen steht in ts890_control.ui, hier nur Anbindung
    # ------------------------------------------------------------------
    def _setup_ui(self):
        ui_path = find_ui_file()
        if ui_path is None:
            raise FileNotFoundError(
                'ts890_control.ui nicht gefunden (muss neben dem Programm liegen)')
        uic.loadUi(ui_path, self)   # alle Widgets werden Attribute von self
        self.ui_path = ui_path

        # Docks (Reihenfolge = Reihenfolge im Ansicht-Menü)
        self.docks = [self.dockConnection, self.dockVfo, self.dockFunctions,
                      self.dockBands, self.dockMeter, self.dockSMeter, self.dockTx, self.dockTxAudio,
                      self.dockLevels, self.dockDsp, self.dockFilter,
                      self.dockCw, self.dockMemory, self.dockN1mm, self.dockCluster,
                      self.dockMenu, self.dockScope, self.dockLog]
        for d in self.docks:
            d.setFeatures(QDockWidget.DockWidgetClosable
                          | QDockWidget.DockWidgetMovable
                          | QDockWidget.DockWidgetFloatable)
            self.menuAnsicht.addAction(d.toggleViewAction())
            d.setTitleBarWidget(DockTitleBar(d, self.shrink_dock))
        self.menuAnsicht.addSeparator()
        self.menuAnsicht.addAction(self.actionResetLayout)
        self.actionResetLayout.triggered.connect(self.reset_layout)
        self.actionFit = self.menuAnsicht.addAction('An Bildschirm anpassen')
        self.actionFit.triggered.connect(self.fit_screen_action)
        self.actionResetStyles = self.menuAnsicht.addAction('Alle Dock-Stile zurücksetzen')
        self.actionResetStyles.triggered.connect(self.reset_all_dock_styles)
        self.actionClearKeys = self.menuAnsicht.addAction('Alle Tastaturkürzel der Buttons entfernen')
        self.actionClearKeys.triggered.connect(self.clear_all_button_keys)
        self._setup_dock_menus()
        self.menuAnsicht.addSeparator()
        self.theme_menu = self.menuAnsicht.addMenu('Design (Theme)')
        self.menuAnsicht.addSeparator()
        self.key_tune_action = self.menuAnsicht.addAction(
            'Tastatur-Abstimmung: ↑/↓ 100 Hz, Umschalt 10 Hz, Strg 500 Hz, Alt 1 kHz')
        lang_menu = self.menuAnsicht.addMenu('Sprache / Language')
        lang_group = QActionGroup(self)
        for code, label in (('de', 'Deutsch'), ('en', 'English')):
            act = lang_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(i18n.LANG == code)
            act.triggered.connect(partial(self._set_language, code))
            lang_group.addAction(act)
        self.key_tune_action.setCheckable(True)
        self.key_tune_action.setChecked(self.settings.value('key_tuning', 'true') != 'false')
        QApplication.instance().installEventFilter(self)
        # Sicherheitsnetz: ältere .ui ohne <addaction> in der Menüleiste
        if self.menuAnsicht.menuAction() not in self.menuBar().actions():
            self.menuBar().addMenu(self.menuAnsicht)
        self.dock_default_state = None   # wird nach dem ersten Layout gesetzt

        self._setup_connection()
        self._setup_vfo()
        self._setup_functions_bands()
        self._setup_meter_tx()
        self._setup_smeter()
        self._setup_receiver()
        self._setup_txaudio()
        self._setup_cw()
        self._setup_memory()
        self._setup_n1mm()
        self._setup_menu_backup()
        self._setup_scope()
        self._setup_cluster()
        self._set_work_enabled(False)

    def _is_sg(self):
        return self.is590 and getattr(self.kns, 'tr', None) is not None \
            and self.kns.tr.variant == '590SG'

    def _apply_rig(self):
        """Oberfläche an das gewählte Funkgerät anpassen (nur ohne Verbindung)."""
        r = self.rigCombo.currentIndex() == 1
        self.is590 = r
        self.kns = self.client590 if r else self.client890
        self.menu_mod = menu590 if r else menu
        self.eq_mod = eq590 if r else eq
        self.setWindowTitle('TS-590S Control' if r else 'TS-890S Control')
        for w in (self.host_edit, self.type_combo, self.account_edit,
                  self.pw_edit, self.savepw_check):
            w.setVisible(not r)
        for w in (self.portCombo, self.baudCombo, self.portRefreshBtn):
            w.setVisible(r)
        self.hostLabel.setText('Anschluss:' if r else 'Host:')
        self.power_btn.setToolTip(f'{self._rig_name()} ein- bzw. ausschalten (PS)')
        # Mode-Liste und Empfänger-Combos
        modes = MODES_590 if r else self._mode_items890
        for cb in self.mode_cb:
            if r:
                fill_combo(cb, [(n, c) for c, n in MODES_590])
            else:
                fill_combo(cb, self._mode_items890)
        for name in RX_COMBO_590:
            cb = getattr(self, name)
            fill_combo(cb, RX_COMBO_590[name] if r else self._orig_items[name])
        # Filter-Dock
        self.filtBtn2.setVisible(not r)
        for w in (self.roofLabel, self.roof_cb, self.shapeLabel, self.shape_cb,
                  self.aftLabel, self.aft_cb):
            w.setVisible(not r)
        self.pb_spec = None
        self.rx_mode = None
        if hasattr(self, 'txEqCombo'):
            self._fill_txeq()
        # Funktionen, die es nur beim TS-890S gibt
        self.bi_btn.setEnabled(not r)
        self.ant1_btn.setEnabled(not r)
        self.ant2_btn.setEnabled(not r)
        self.rxant_btn.setEnabled(not r)
        self.drv_btn.setEnabled(not r)
        self.memDeleteBtn.setEnabled(not r)
        # Regler-Bereiche
        ranges = {self.pwrSlider: (5, 100), self.bpSlider: (0, 127),
                  self.ksSlider: (4, 60)}
        for sl, (lo, hi) in self._slider_orig.items():
            lo2, hi2 = ranges[sl] if r else (lo, hi)
            sl.setMinimum(lo2)
            sl.setMaximum(hi2)
        # S-Meter: beim TS-590 liegt S9 bei Punkt 15 von 30 (= 35 von 70)
        self.smeter.set_s9(35 if r else 30)
        if r:
            self.n1_check.setChecked(False)
            self.scope_active = False
        self._apply_rig_docks()

    def _apply_rig_docks(self):
        for d in (self.dockScope, self.dockN1mm):
            d.toggleViewAction().setEnabled(not self.is590)
            if self.is590:
                d.hide()

    def _set_work_enabled(self, en):
        """Alles außer dem Verbindungs-Dock ist ohne Verbindung gesperrt."""
        for d in self.docks:
            if d not in (self.dockConnection, self.dockCluster):
                d.widget().setEnabled(en)
        if hasattr(self, 'paLockBtn'):
            self._pa_apply_ui()

    # -- Layout der Docks ---------------------------------------------------
    def _arrange_default(self):
        """Standard-Anordnung der Docks (auch für 'Layout zurücksetzen')."""
        top, bottom, right = Qt.TopDockWidgetArea, Qt.BottomDockWidgetArea, Qt.RightDockWidgetArea
        # rechte Dock-Spalte über die volle Höhe
        self.setCorner(Qt.TopRightCorner, Qt.RightDockWidgetArea)
        self.setCorner(Qt.BottomRightCorner, Qt.RightDockWidgetArea)
        for d in self.docks:
            d.setFloating(False)
            self.removeDockWidget(d)
        # oben: Verbindung | Senden / VFO | Meter / Funktionen | Bänder
        self.addDockWidget(top, self.dockConnection)
        self.splitDockWidget(self.dockConnection, self.dockVfo, Qt.Vertical)
        self.splitDockWidget(self.dockConnection, self.dockTx, Qt.Horizontal)
        self.splitDockWidget(self.dockVfo, self.dockMeter, Qt.Horizontal)
        self.splitDockWidget(self.dockMeter, self.dockSMeter, Qt.Horizontal)
        self.splitDockWidget(self.dockVfo, self.dockFunctions, Qt.Vertical)
        self.splitDockWidget(self.dockFunctions, self.dockBands, Qt.Horizontal)
        # unten: Spektrum (volle Breite), darunter Pegel | DSP | Filter
        self.addDockWidget(bottom, self.dockScope)
        self.addDockWidget(bottom, self.dockLevels)
        self.splitDockWidget(self.dockScope, self.dockLevels, Qt.Vertical)
        self.splitDockWidget(self.dockLevels, self.dockDsp, Qt.Horizontal)
        self.tabifyDockWidget(self.dockLevels, self.dockTxAudio)
        self.dockLevels.raise_()
        self.splitDockWidget(self.dockDsp, self.dockFilter, Qt.Horizontal)
        # rechts: Register CW / Speicher / N1MM+ / Log
        for d in (self.dockCw, self.dockMemory, self.dockN1mm, self.dockCluster,
                  self.dockMenu, self.dockLog):
            self.addDockWidget(right, d)
        self.tabifyDockWidget(self.dockCw, self.dockMemory)
        self.tabifyDockWidget(self.dockMemory, self.dockN1mm)
        self.tabifyDockWidget(self.dockN1mm, self.dockCluster)
        self.tabifyDockWidget(self.dockCluster, self.dockMenu)
        self.tabifyDockWidget(self.dockMenu, self.dockLog)
        self.dockCw.raise_()
        for d in self.docks:
            d.show()
        self.resizeDocks([self.dockCw], [430], Qt.Horizontal)

    def _restore_layout(self):
        s = self.settings
        lk = self._layout_key()
        geo = s.value('geometry_' + lk, s.value('geometry'))      # je Bildschirmgröße; sonst älteres Layout
        state = s.value('dock_state_' + lk, s.value('dock_state'))
        if geo is not None:
            self.restoreGeometry(geo)
        if state is not None:
            self.restoreState(state, 1)
            if not s.value('txaudio_placed', False, type=bool):      # Dock neu seit älterer Version
                self.tabifyDockWidget(self.dockLevels, self.dockTxAudio)
                self.dockLevels.raise_()
        s.setValue('txaudio_placed', True)

    # -- Layout-Profile (cfg-Dateien, siehe ts_profiles.py) -----------------------
    def _setup_profiles(self):
        self.prof_dir = ts_profiles.profile_dir()
        self.prof_active = 0
        self.menuProfile = self.menuBar().addMenu('Profile')
        self.profCombo = QComboBox()
        self.profCombo.setToolTip(T('Layout-Profil: Anordnung der Docks (Original oder Operator-Profil)'))
        self.menuBar().setCornerWidget(self.profCombo, Qt.TopRightCorner)
        self.profCombo.activated.connect(lambda i: self._profile_switch(self.profCombo.itemData(i)))
        self.profGroup = QActionGroup(self.menuProfile)
        self.profActions = {}
        for n in (0,) + ts_profiles.SLOTS:
            a = self.menuProfile.addAction('')
            a.setCheckable(True)
            self.profGroup.addAction(a)
            a.triggered.connect(lambda _c=False, n=n: self._profile_switch(n))
            self.profActions[n] = a
        self.menuProfile.addSeparator()
        self.menuProfSave = self.menuProfile.addMenu('Aktuelles Layout speichern in')
        for n in ts_profiles.SLOTS:
            a = self.menuProfSave.addAction('')
            a.triggered.connect(lambda _c=False, n=n: self._profile_save(n, ask=True))
            self.profActions[('save', n)] = a
        self.actProfCall = self.menuProfile.addAction('Rufzeichen des aktiven Profils ändern ...')
        self.actProfCall.triggered.connect(self._profile_set_call)
        self.actProfLock = self.menuProfile.addAction('Aktives Profil vor Überschreiben schützen')
        self.actProfLock.setCheckable(True)
        self.actProfLock.triggered.connect(self._profile_toggle_lock)
        act = ts_profiles.get_active(self.prof_dir)
        if act in ts_profiles.SLOTS:
            lay = ts_profiles.read_layout(act, self.prof_dir)
            if lay and self._profile_apply(lay, fit=False):
                self.prof_active = act
        self._profile_refresh()

    def _profile_label(self, n):
        if n == 0:
            return T('Original')
        call = ts_profiles.get_call(n, self.prof_dir)
        lab = f'{n}: {call}' if call else f'{n}: ' + T('Profil') + f' {n}'
        return lab + (' (' + T('gesperrt') + ')' if ts_profiles.is_locked(n, self.prof_dir) else '')

    def _profile_refresh(self):
        self.profCombo.blockSignals(True)
        self.profCombo.clear()
        for n in (0,) + ts_profiles.SLOTS:
            self.profCombo.addItem(self._profile_label(n), n)
            self.profActions[n].setText(self._profile_label(n))
            self.profActions[n].setChecked(n == self.prof_active)
        for n in ts_profiles.SLOTS:
            self.profActions[('save', n)].setText(self._profile_label(n) + ' ...')
        self.profCombo.setCurrentIndex(self.prof_active)
        self.profCombo.blockSignals(False)
        act = self.prof_active in ts_profiles.SLOTS
        self.actProfCall.setEnabled(act)
        self.actProfLock.setEnabled(act)
        self.actProfLock.setChecked(act and ts_profiles.is_locked(self.prof_active, self.prof_dir))

    def _profile_save(self, n, ask=True):
        """Aktuelle Dock-Anordnung (und Fenstergröße) in profile<n>.cfg schreiben."""
        if ts_profiles.is_locked(n, self.prof_dir):
            if ask:
                QMessageBox.information(self, T('Profil gesperrt'), T(
                    'Profil {0} ist vor Überschreiben geschützt. Zum Ändern zuerst den Schutz aufheben '
                    '(Menü Profile).').format(n))
            return False
        call = ts_profiles.get_call(n, self.prof_dir)
        if ask:
            text, ok = QInputDialog.getText(self, T('Profil speichern'),
                                            T('Rufzeichen des Operators:'), text=call)
            if not ok:
                return False
            call = text
        try:
            ts_profiles.write_profile(n, call, bytes(self.saveGeometry()), bytes(self.saveState(1)),
                                      self._layout_key(), self.prof_dir)
        except (OSError, ts_profiles.ProfileLocked) as e:
            self.log(f'Profil nicht gespeichert: {e}')
            return False
        if ask:
            self.prof_active = n
            ts_profiles.set_active(n, self.prof_dir)
            self._profile_refresh()
            self.log(f'Layout in Profil {n} gespeichert')
        return True

    def _profile_apply(self, lay, fit=True):
        geo, state = lay
        if geo:
            self.restoreGeometry(QByteArray(geo))
        ok = self.restoreState(QByteArray(state), 1)
        self._apply_rig_docks()
        if fit:
            self._fit_to_screen()
        return ok

    def _profile_switch(self, n):
        if n == self.prof_active:
            self._profile_refresh()
            return
        if self.prof_active in ts_profiles.SLOTS:
            self._profile_save(self.prof_active, ask=False)      # laufendes Profil sichern
        if n == 0:
            self.reset_layout()
        else:
            lay = ts_profiles.read_layout(n, self.prof_dir)
            if lay is None:                                       # leerer Platz: aktuelles Layout ablegen
                if not self._profile_save(n, ask=True):
                    self._profile_refresh()
                    return
            elif not self._profile_apply(lay):
                self.reset_layout()
        self.prof_active = n
        ts_profiles.set_active(n, self.prof_dir)
        self._profile_refresh()
        self.log(f'Layout-Profil: {self._profile_label(n)}')

    def _profile_toggle_lock(self, checked):
        n = self.prof_active
        if n not in ts_profiles.SLOTS:
            return
        ts_profiles.set_locked(n, checked, self.prof_dir)
        self._profile_refresh()
        self.log(f'Profil {n}: ' + ('geschützt' if checked else 'Schutz aufgehoben'))

    def _profile_set_call(self):
        n = self.prof_active
        if n not in ts_profiles.SLOTS:
            return
        if ts_profiles.is_locked(n, self.prof_dir):
            QMessageBox.information(self, T('Profil gesperrt'), T(
                'Profil {0} ist geschützt - zuerst den Schutz aufheben.').format(n))
            return
        text, ok = QInputDialog.getText(self, T('Rufzeichen ändern'), T('Rufzeichen des Operators:'),
                                        text=ts_profiles.get_call(n, self.prof_dir))
        if ok:
            ts_profiles.write_profile(n, text, d=self.prof_dir)
            self._profile_refresh()

    # -- Anpassung an kleine Bildschirme ----------------------------------------
    def showEvent(self, ev):
        super().showEvent(ev)
        if not getattr(self, '_fit_done', True):
            self._fit_done = True
            QTimer.singleShot(0, self._fit_to_screen)      # erst nach dem ersten Anzeigen: echte Größen

    def _screen_avail(self):
        scr = self.screen() if hasattr(self, 'screen') else None
        scr = scr or QApplication.primaryScreen()
        return scr.availableGeometry()

    def _layout_key(self):
        a = self._screen_avail()
        return f'{a.width()}x{a.height()}'

    def _arrange_compact(self, level):
        """Platzsparende Anordnung: mehrere Docks teilen sich per Reiter eine Fläche."""
        top, bottom = Qt.TopDockWidgetArea, Qt.BottomDockWidgetArea
        for d in self.docks:
            d.setFloating(False)
            self.removeDockWidget(d)
        A = [self.dockVfo, self.dockConnection, self.dockFunctions, self.dockBands,
             self.dockLevels, self.dockDsp, self.dockFilter]
        B = [self.dockMeter, self.dockSMeter, self.dockTx, self.dockTxAudio]
        C = [self.dockCw, self.dockMemory, self.dockN1mm, self.dockCluster,
             self.dockMenu, self.dockLog]

        def group(first, rest, area):
            self.addDockWidget(area, first)
            for d in rest:
                self.addDockWidget(area, d)
                self.tabifyDockWidget(first, d)
            first.raise_()

        if level == 1:          # 2 x 2: Steuerung | Meter/Audio  /  Spektrum | Register
            self.addDockWidget(top, A[0])
            self.splitDockWidget(A[0], B[0], Qt.Horizontal)
            self.addDockWidget(bottom, self.dockScope)
            self.splitDockWidget(self.dockScope, C[0], Qt.Horizontal)
            for first, rest in ((A[0], A[1:]), (B[0], B[1:]), (C[0], C[1:])):
                for d in rest:
                    self.tabifyDockWidget(first, d)
                first.raise_()
        elif level == 2:        # alles ausser dem Spektrum in einer Reiter-Gruppe
            group(A[0], A[1:] + B + C, top)
            self.addDockWidget(bottom, self.dockScope)
        else:                   # Notlösung: ein einziger Reiterstapel
            group(A[0], A[1:] + B + C + [self.dockScope], top)
        for d in self.docks:
            d.show()
        self._apply_rig_docks()

    def _fit_to_screen(self, force=False):
        """Fenster und Docks so anpassen, dass alles auf den Bildschirm passt."""
        a = self._screen_avail()
        maxw, maxh = a.width() - 8, a.height() - 36           # Rahmen + Titelleiste
        QApplication.processEvents()

        def too_big():
            QApplication.processEvents()
            self.layout().invalidate()
            self.layout().activate()
            h = self.minimumSizeHint()
            return h.width() > maxw or h.height() > maxh

        self.resize(min(self.width(), maxw), min(self.height(), maxh))
        level = 0
        if force or too_big():
            if force:
                self._arrange_default()
                self._apply_rig_docks()
            while too_big() and level < 3:
                level += 1
                self._arrange_compact(level)
        self.setMinimumSize(0, 0)
        w = min(self.width(), maxw)
        h = min(self.height(), maxh)
        self.resize(max(w, min(self.minimumSizeHint().width(), maxw)),
                    max(h, min(self.minimumSizeHint().height(), maxh)))
        fg = self.frameGeometry()                              # ins Bild schieben
        x = min(max(fg.x(), a.x()), max(a.x(), a.right() - fg.width()))
        y = min(max(fg.y(), a.y()), max(a.y(), a.bottom() - fg.height()))
        self.move(x, y)
        for d in self.docks:                                   # abgetrennte Docks ebenfalls
            if d.isFloating():
                g = d.frameGeometry()
                d.move(min(max(g.x(), a.x()), max(a.x(), a.right() - g.width())),
                       min(max(g.y(), a.y()), max(a.y(), a.bottom() - g.height())))
        self.fit_level = level
        return level

    def fit_screen_action(self):
        lvl = self._fit_to_screen(force=True)
        self.log(f'Layout an Bildschirm angepasst (Stufe {lvl})')

    def shrink_dock(self, dock):
        """Dock auf die kleinste Größe bringen, die sein Inhalt zulässt."""
        w = dock.widget()
        hint = w.minimumSizeHint() if w else QSize(50, 50)
        tb = dock.titleBarWidget()
        size = QSize(max(hint.width(), 50), max(hint.height(), 20) + (tb.sizeHint().height() if tb else 0))
        if dock.isFloating():
            dock.resize(size)
            return
        self.resizeDocks([dock], [size.width()], Qt.Horizontal)
        self.resizeDocks([dock], [size.height()], Qt.Vertical)

    def reset_layout(self):
        self._arrange_default()
        self._apply_rig_docks()
        self.resize(1250, 800)
        self._fit_to_screen()

    # -- QSS-Themes ----------------------------------------------------------
    def _rebuild_theme_menu(self):
        m = self.theme_menu
        m.clear()
        group = QActionGroup(m)
        entries = [(T('Standard (Fusion)'), '')]
        known = collect_themes()
        entries += list(known.items())
        if self.theme_path and self.theme_path not in known.values():
            entries.append((os.path.basename(self.theme_path), self.theme_path))
        for name, path in entries:
            act = m.addAction(name)
            act.setCheckable(True)
            act.setChecked(path == self.theme_path)
            group.addAction(act)
            act.triggered.connect(partial(self.set_theme, path))
        m.addSeparator()
        m.addAction('Theme-Datei laden …').triggered.connect(self.load_theme_file)
        m.addAction('Themes neu einlesen').triggered.connect(self._rebuild_theme_menu)
        m.addAction('Theme-Ordner öffnen').triggered.connect(self.open_theme_dir)

    def set_theme(self, path, _checked=False):
        """Wendet ein QSS an ('' = Standard). True, wenn das Theme geladen wurde."""
        app = QApplication.instance()
        ok = True
        try:
            app.setStyleSheet(BASE_QSS + (load_qss(path) if path else ''))
        except OSError as exc:
            self.log(f'Theme nicht ladbar: {exc}')
            app.setStyleSheet(BASE_QSS)
            path, ok = '', False
        self.theme_path = path
        self._rebuild_theme_menu()
        return ok

    def load_theme_file(self, _checked=False):
        start = theme_dirs()[0] if os.path.isdir(theme_dirs()[0]) else ''
        path, _ = QFileDialog.getOpenFileName(self, 'QSS-Theme laden', start,
                                              'Qt Style Sheet (*.qss);;Alle Dateien (*)')
        if path:
            self.set_theme(path)

    def open_theme_dir(self, _checked=False):
        d = theme_dirs()[0]
        try:
            os.makedirs(d, exist_ok=True)
        except OSError as exc:
            self.log(f'Theme-Ordner nicht anlegbar: {exc}')
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def _restore_theme(self):
        saved = self.settings.value('theme', '')
        path = ''
        if saved:
            if os.path.isfile(saved):
                path = saved
            else:            # Datei verschoben? über den Namen im Theme-Ordner suchen
                path = collect_themes().get(os.path.splitext(os.path.basename(saved))[0], '')
        self.set_theme(path)

    # -- Dock-Stile: Schriftgröße und Hintergrundfarbe per Rechtsklick -------
    FONT_SIZES = [7, 8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28]

    def _setup_dock_menus(self):
        pt = QApplication.font().pointSize()
        self.default_pt = pt if pt > 0 else 9
        for dock in self.docks:
            for w in (dock, dock.widget()):
                w.setContextMenuPolicy(Qt.CustomContextMenu)
                w.customContextMenuRequested.connect(
                    partial(self._dock_menu, dock, w))

    def _dock_menu(self, dock, source, pos):
        name = dock.objectName()
        style = self.dock_styles.get(name, {})
        cur = style.get('size', self.default_pt)
        menu = QMenu(self)
        menu.addSection(dock.windowTitle())
        size_menu = menu.addMenu('Schriftgröße')
        group = QActionGroup(menu)
        for sz in self.FONT_SIZES:
            act = size_menu.addAction(f'{sz} pt' + ('  (Standard)' if sz == self.default_pt else ''))
            act.setCheckable(True)
            act.setChecked(sz == cur)
            group.addAction(act)
            act.triggered.connect(partial(self.set_dock_size, dock, sz))
        menu.addAction('Hintergrundfarbe …').triggered.connect(
            partial(self.choose_dock_bg, dock))
        qss_menu = menu.addMenu('Stylesheet (QSS) für dieses Dock')
        qss_menu.addAction('QSS-Datei laden …').triggered.connect(
            partial(self.choose_dock_qss, dock))
        cur_qss = style.get('qss')
        themes = collect_themes()
        if themes:
            qss_menu.addSeparator()
        qgroup = QActionGroup(qss_menu)
        for tname, tpath in themes.items():
            act = qss_menu.addAction(T(tname))
            act.setCheckable(True)
            act.setChecked(bool(cur_qss) and os.path.abspath(cur_qss) == os.path.abspath(tpath))
            qgroup.addAction(act)
            act.triggered.connect(partial(self.set_dock_qss, dock, tpath))
        qss_menu.addSeparator()
        off = qss_menu.addAction('Kein eigenes Stylesheet')
        off.setEnabled(bool(cur_qss))
        off.triggered.connect(partial(self.set_dock_qss, dock, ''))
        reset = menu.addAction('Stil dieses Docks zurücksetzen')
        reset.setEnabled(bool(style))
        reset.triggered.connect(partial(self.reset_dock_style, dock))
        menu.exec_(source.mapToGlobal(pos))

    def set_dock_size(self, dock, size, _checked=False):
        self.dock_styles.setdefault(dock.objectName(), {})['size'] = int(size)
        self._apply_dock_style(dock)

    def choose_dock_qss(self, dock, _checked=False):
        start = self.dock_styles.get(dock.objectName(), {}).get('qss') or (theme_dirs() or [''])[0]
        path, _ = QFileDialog.getOpenFileName(
            self, f'{T("Stylesheet laden")}: {dock.windowTitle()}', start,
            'Stylesheet (*.qss);;Alle Dateien (*)')
        if path:
            self.set_dock_qss(dock, path)

    def set_dock_qss(self, dock, path, _checked=False):
        name = dock.objectName()
        if path:
            try:
                load_qss(path)
            except OSError as exc:
                self.log(f'Stylesheet nicht ladbar: {exc}')
                return
            self.dock_styles.setdefault(name, {})['qss'] = os.path.abspath(path)
            self.log(f'Stylesheet für {dock.windowTitle()}: {os.path.basename(path)}')
        else:
            self.dock_styles.get(name, {}).pop('qss', None)
            if name in self.dock_styles and not self.dock_styles[name]:
                del self.dock_styles[name]
        self._apply_dock_style(dock)

    def choose_dock_bg(self, dock, _checked=False):
        cur = self.dock_styles.get(dock.objectName(), {}).get('bg')
        start = QColor(cur) if cur else dock.widget().palette().window().color()
        col = QColorDialog.getColor(start, self, f'Hintergrundfarbe: {dock.windowTitle()}')
        if col.isValid():
            self.dock_styles.setdefault(dock.objectName(), {})['bg'] = col.name()
            self._apply_dock_style(dock)

    def reset_dock_style(self, dock, _checked=False):
        self.dock_styles.pop(dock.objectName(), None)
        self._apply_dock_style(dock)

    def reset_all_dock_styles(self, _checked=False):
        self.dock_styles.clear()
        for dock in self.docks:
            self._apply_dock_style(dock)

    def _apply_dock_style(self, dock):
        style = self.dock_styles.get(dock.objectName(), {})
        c = dock.widget()
        size = style.get('size') or self.default_pt
        font = QFont(QApplication.font())
        if dock.objectName() == 'dockCluster':
            font = mono_font()
        font.setPointSize(size)
        c.setFont(font)
        for fd in c.findChildren(FreqDisplay):
            fd.set_scale(size / self.default_pt)
        qss = ''
        if style.get('qss'):
            try:
                qss = load_qss(style['qss'])
            except OSError as exc:
                self.log(f'Stylesheet nicht ladbar: {exc}')
        dock.setStyleSheet(qss)      # eigenes QSS inkl. Titelleiste (QDockWidget::title)
        bg = style.get('bg')
        if bg:
            lum = QColor(bg).lightnessF()
            fg, dis = ('#000000', '#6a6a6a') if lum > 0.5 else ('#ffffff', '#a0a0a0')
            n = '#' + c.objectName()
            c.setStyleSheet(
                f'{n} {{ background-color: {bg}; }}'
                f'{n} QLabel, {n} QCheckBox, {n} QRadioButton, {n} QGroupBox '
                f'{{ color: {fg}; }}'
                f'{n} QLabel:disabled, {n} QCheckBox:disabled, '
                f'{n} QRadioButton:disabled, {n} QGroupBox:disabled '
                f'{{ color: {dis}; }}')
        else:
            c.setStyleSheet('')

    def _load_dock_styles(self):
        try:
            data = json.loads(self.settings.value('dock_styles', '{}'))
            if isinstance(data, dict):
                self.dock_styles = {k: v for k, v in data.items() if isinstance(v, dict)}
        except (ValueError, TypeError):
            self.dock_styles = {}
        names = {d.objectName() for d in self.docks}
        self.dock_styles = {k: v for k, v in self.dock_styles.items() if k in names}
        for dock in self.docks:
            if dock.objectName() in self.dock_styles:
                self._apply_dock_style(dock)

    # -- Verbindung ---------------------------------------------------------
    def _setup_connection(self):
        self.conn_btn.clicked.connect(self.toggle_connection)
        # TS-590: Port/Baudrate stehen oben statt Host/Konto/Passwort
        lay = self.dockConnectionContents.layout()
        lay.addWidget(self.portCombo, 0, 1, 1, 2)
        lay.addWidget(self.baudCombo, 0, 3)
        lay.addWidget(self.portRefreshBtn, 0, 4)
        for b in rig590.BAUDS:
            self.baudCombo.addItem(f'{b} Baud', b)
        self.baudCombo.setCurrentIndex(rig590.BAUDS.index(115200))
        self.portRefreshBtn.clicked.connect(self._refresh_ports)
        self.rigCombo.currentIndexChanged.connect(self._on_rig_changed)
        if not hasattr(self, 'power_btn'):   # ältere .ui ohne Power-Button
            self.power_btn = QPushButton(T('⏻ Gerät ein/aus'))
            self.power_lbl = QLabel(T('Gerät: –'))
            lay = self.dockConnectionContents.layout()
            lay.addWidget(self.power_lbl, 2, 1, 1, 3)
            lay.addWidget(self.power_btn, 2, 4, 1, 2)
        self.power_btn.clicked.connect(self.on_power_clicked)
        self._update_power_ui()

    # -- VFO A / B ----------------------------------------------------------
    def _setup_vfo(self):
        self.fd, self.rx_btn, self.tx_btn = [], [], []
        self._mode_items890 = None
        self.mode_cb, self.direct_edit = [], []
        self.rx_group = QButtonGroup(self)
        self.tx_group = QButtonGroup(self)
        codes = [c for c, _ in MODES]
        for idx, sfx in enumerate('AB'):
            # Platzhalter aus dem .ui durch die eigene Frequenzanzeige ersetzen
            ph = getattr(self, f'fd{sfx}')
            fd = FreqDisplay()
            fd.setMinimumSize(ph.minimumSize())
            ph.parentWidget().layout().replaceWidget(ph, fd)
            ph.deleteLater()
            fd.tune.connect(partial(self.tune_vfo, idx))

            rx, tx = getattr(self, f'rx{sfx}'), getattr(self, f'tx{sfx}')
            self.rx_group.addButton(rx, idx)
            self.tx_group.addButton(tx, idx)
            mode = getattr(self, f'mode{sfx}')
            set_data(mode, codes)
            if self._mode_items890 is None:
                self._mode_items890 = [(mode.itemText(i), mode.itemData(i))
                                       for i in range(mode.count())]
            mode.activated.connect(partial(self.on_vfo_mode, idx))
            direct = getattr(self, f'direct{sfx}')
            direct.returnPressed.connect(partial(self.direct_freq, idx))
            getattr(self, f'dn{sfx}').clicked.connect(partial(self.step_vfo, idx, -1))
            getattr(self, f'up{sfx}').clicked.connect(partial(self.step_vfo, idx, +1))
            self.fd.append(fd)
            self.rx_btn.append(rx)
            self.tx_btn.append(tx)
            self.mode_cb.append(mode)
            self.direct_edit.append(direct)
        self.rx_group.buttonClicked[int].connect(self.on_rx_select)
        self.tx_group.buttonClicked[int].connect(self.on_tx_select)

    # -- Funktionen und Bänder ---------------------------------------------
    def _setup_functions_bands(self):
        self.ab_btn.clicked.connect(self.swap_ab)
        self.aeqb_btn.clicked.connect(self.copy_ab)
        self.split_btn.clicked.connect(lambda c: self.kns.send(f'TB{int(c)};'))
        self.rit_btn.clicked.connect(lambda c: self.kns.send(f'RT{int(c)};'))
        self.xit_btn.clicked.connect(lambda c: self.kns.send(f'XT{int(c)};'))
        self.offset_spin.valueChanged.connect(lambda _v: self.offset_timer.start())
        self.offset_clear.clicked.connect(self.clear_offset)
        self.lock_btn.clicked.connect(lambda c: self.kns.send(f'LK{int(c)};'))
        self.vm_btn.clicked.connect(lambda c: self.kns.send(f'MV{int(c)};'))
        set_data(self.step_combo, [hz for _t, hz in STEPS])
        self.step_combo.setCurrentIndex(4)
        self.step_combo.currentIndexChanged.connect(self._on_step_changed)
        self._on_step_changed()

        self.band_group = QButtonGroup(self)
        self.band_group.setExclusive(True)
        for i in range(len(BANDS) + 1):          # bandBtn0..bandBtn9, bandBtn10 = GEN
            btn = getattr(self, f'bandBtn{i}')
            self.band_group.addButton(btn, i)
        self.band_group.buttonClicked[int].connect(self.on_band)

    # -- Analoges S-Meter ----------------------------------------------------
    def _setup_smeter(self):
        ph = self.smeterView
        self.smeter = SMeterView()
        self.smeter.setMinimumSize(ph.minimumSize())
        ph.parentWidget().layout().replaceWidget(ph, self.smeter)
        ph.deleteLater()
        self.sm_group = QButtonGroup(self)
        self.sm_group.setExclusive(True)
        for key, btn in (('S', self.smBtnS), ('PWR', self.smBtnPwr), ('SWR', self.smBtnSwr),
                         ('ALC', self.smBtnAlc), ('IC', self.smBtnIc)):
            self.sm_group.addButton(btn)
            btn.toggled.connect(partial(self._smeter_mode, key))
        self.smeter.set_mode('S')

    def _smeter_mode(self, key, on):
        if on:
            self.smeter.set_mode(key)

    # -- Meter, Leistung, PTT ----------------------------------------------
    def _setup_meter_tx(self):
        self.bars = {1: self.bar_alc, 2: self.bar_swr, 3: self.bar_comp}
        self._slider_orig = {s: (s.minimum(), s.maximum())
                             for s in (self.pwrSlider, self.bpSlider, self.ksSlider)}
        self.pwr_row = SliderBinding(self.pwrSlider, self.pwrValue,
                                     lambda v: f'{v} W', self)
        self.pwr_row.changed.connect(lambda v: self.kns.send(f'PC{v:03d};'))
        self.paLockBtn.clicked.connect(self._pa_clicked)
        self.ptt_btn.clicked.connect(self.on_ptt)
        self.proc_btn.clicked.connect(lambda c: self.kns.send(f'PR0{int(c)};'))

    # -- Schutz für externe Endstufe ---------------------------------------
    PA_SAFE_W = 5

    def _pa_clicked(self, checked):
        if checked:
            self._pa_lock()
            self.log('Endstufen-Sperre ein: Leistung 5 W, Regler gesperrt')
            return
        if QMessageBox.question(
                self, 'Endstufen-Sperre aufheben',
                'Ist die externe Endstufe ausgeschaltet?\n'
                'Die Leistung bleibt zunächst bei 5 W.') == QMessageBox.Yes:
            self._pa_apply_ui()
            self.log('Endstufen-Sperre aus')
        else:
            self.paLockBtn.setChecked(True)

    def _pa_lock(self):
        self.pwr_row.set_value(self.PA_SAFE_W)
        self._pa_apply_ui()
        if self.kns.state == 'ready':
            self.kns.send(f'PC{self.PA_SAFE_W:03d};')

    def _pa_apply_ui(self):
        locked = self.paLockBtn.isChecked()
        self.pwrSlider.setEnabled(not locked and self.kns.state == 'ready')
        self.pwrSlider.setToolTip(T('Gesperrt: externe Endstufe') if locked else '')

    def _pa_enforce(self, watts):
        """Bei gesetzter Sperre jede andere Leistung sofort auf 5 W zurücksetzen."""
        if self.paLockBtn.isChecked() and watts != self.PA_SAFE_W and self.kns.state == 'ready':
            self.kns.send(f'PC{self.PA_SAFE_W:03d};')
            self.log(f'Endstufen-Sperre: Leistung {watts} W auf 5 W zurückgesetzt')

    # -- Sendeaudio: Mikrofon, Kompressor, TX-Equalizer ----------------------
    TXEQ_890 = ['High Boost 1', 'High Boost 2', 'Formant Pass', 'Bass Boost 1',
                'Bass Boost 2', 'Conventional', 'User 1', 'User 2', 'User 3']
    TXEQ_590 = ['High Boost 1', 'High Boost 2', 'Formant Pass', 'Bass Boost 1',
                'Bass Boost 2', 'Conventional', 'User']

    def _setup_txaudio(self):
        self.mic_row = SliderBinding(self.micSlider, self.micValue, str, self)
        self.pl_in_row = SliderBinding(self.plInSlider, self.plInValue, str, self)
        self.pl_out_row = SliderBinding(self.plOutSlider, self.plOutValue, str, self)
        self.mic_row.changed.connect(lambda v: self.kns.send(f'MG{v:03d};'))
        self.pl_in_row.changed.connect(self._send_pl)
        self.pl_out_row.changed.connect(self._send_pl)
        self.procCheck.clicked.connect(lambda c: self.kns.send(f'PR0{int(c)};'))
        self.procTypeCombo.activated.connect(
            lambda i: self.kns.send(f'PR1{self.procTypeCombo.itemData(i)};'))
        self.txEqCheck.clicked.connect(lambda c: self._txeq_send(f'EQT0{int(c)};'))
        self.txEqCombo.activated.connect(
            lambda i: self._txeq_send(f'EQT1{self.txEqCombo.itemData(i)};'))
        for i in range(self.procTypeCombo.count()):
            self.procTypeCombo.setItemData(i, i)
        self._fill_txeq()

    def _fill_txeq(self):
        names = self.TXEQ_590 if self.is590 else self.TXEQ_890
        fill_combo(self.txEqCombo, [(T(n) if n != 'User' else n, i) for i, n in enumerate(names)])
        for w in (self.procTypeLabel, self.procTypeCombo):
            w.setVisible(not self.is590)

    def _send_pl(self, _v=None):
        self.kns.send(f'PL{self.plInSlider.value():03d}{self.plOutSlider.value():03d};')

    def _txeq_send(self, cmd):
        self.kns.send(cmd)
        self.kns.send_later('EQT0;')       # tatsächlichen Zustand zurücklesen
        self.kns.send_later('EQT1;')

    def _txaudio_query(self):
        if self.kns.state == 'ready' and self.power_state == 1:
            for c in ('EQT0;', 'EQT1;'):
                self.kns.send_later(c)

    # -- Empfänger: Pegel, DSP, Filter -------------------------------------
    def _setup_receiver(self):
        self.af_row = SliderBinding(self.afSlider, self.afValue, str, self)
        self.rf_row = SliderBinding(self.rfSlider, self.rfValue, str, self)
        self.sq_row = SliderBinding(self.sqSlider, self.sqValue, str, self)
        self.bp_row = SliderBinding(self.bpSlider, self.bpValue, str, self)
        self.af_row.changed.connect(lambda v: self.kns.send(f'AG{v:03d};'))
        self.rf_row.changed.connect(lambda v: self.kns.send(f'RG{v:03d};'))
        self.sq_row.changed.connect(lambda v: self.kns.send(f'SQ{v:03d};'))
        self.bp_row.changed.connect(lambda v: self.kns.send(f'BP{v:03d};'))

        for cb, datas, cmd in ((self.agc_cb, ['0', '1', '2', '3'], 'GC'),
                               (self.pre_cb, ['0', '1', '2'], 'PA'),
                               (self.att_cb, ['0', '1', '2', '3'], 'RA'),
                               (self.nr_cb, ['0', '1', '2'], 'NR'),
                               (self.nw_cb, ['0', '1', '2'], 'NW')):
            set_data(cb, datas)
            cb.activated.connect(partial(self._send_combo, cmd, cb))
        self._orig_items = {n: [(getattr(self, n).itemText(i), getattr(self, n).itemData(i))
                                for i in range(getattr(self, n).count())]
                            for n in RX_COMBO_590}
        self.nb1_btn.clicked.connect(partial(self._send_nb, 1))
        self.nb2_btn.clicked.connect(partial(self._send_nb, 2))
        self.nt_btn.clicked.connect(lambda c: self.kns.send(f'NT{int(c)};'))

        self.filt_group = QButtonGroup(self)
        for i in range(3):
            self.filt_group.addButton(getattr(self, f'filtBtn{i}'), i)
        self.filt_group.buttonClicked[int].connect(self.on_filter_select)
        set_data(self.roof_cb, [d for _t, d in ROOFING])
        set_data(self.shape_cb, [d for _t, d in IF_SHAPE])
        set_data(self.aft_cb, [d for _t, d in AF_TYPE])
        self.roof_cb.activated.connect(self._send_roof)
        self.shape_cb.activated.connect(self._send_shape)
        self.aft_cb.activated.connect(self._send_aft)
        self.pb_low.activated.connect(self._send_pb_low)
        self.pb_high.activated.connect(self._send_pb_high)

    # -- CW -----------------------------------------------------------------
    def _setup_cw(self):
        self.ks_row = SliderBinding(self.ksSlider, self.ksValue,
                                    lambda x: f'{x} WpM', self)
        self.ks_row.changed.connect(lambda x: self.kns.send(f'KS{x:03d};'))
        self.bi_btn.clicked.connect(lambda c: self.kns.send(f'BI{int(c)};'))
        # AN P1 P2 P3 P4 (9 = unverändert): P2 = RX-Antenne, P3 = Drive-Ausgang
        self.ant1_btn.clicked.connect(lambda _c: self.kns.send('AN1999;'))
        self.ant2_btn.clicked.connect(lambda _c: self.kns.send('AN2999;'))
        self.rxant_btn.clicked.connect(lambda c: self.kns.send(f'AN9{int(c)}99;'))
        self.drv_btn.clicked.connect(lambda c: self.kns.send(f'AN99{int(c)}9;'))
        self.cw_edit.returnPressed.connect(self.cw_send_free)
        self.cwSendBtn.clicked.connect(self.cw_send_free)
        self.cwStopBtn.clicked.connect(self.cw_stop)
        self.macro_edits = []
        for i in range(8):
            getattr(self, f'macroBtn{i + 1}').clicked.connect(
                partial(self.cw_send_macro, i))
            self.macro_edits.append(getattr(self, f'macroEdit{i + 1}'))

    # -- Speicher -----------------------------------------------------------
    def _setup_memory(self):
        self.memReadBtn.clicked.connect(self.mem_read_all)
        self.memRecallBtn.clicked.connect(self.mem_recall_selected)
        self.memMtoVBtn.clicked.connect(lambda: self.kns.send('SV;'))
        self.memVfoBtn.clicked.connect(lambda: self.kns.send('MV0;'))
        self.memStoreBtn.clicked.connect(self.mem_store)
        self.memDeleteBtn.clicked.connect(self.mem_delete)
        t = self.mem_table
        t.setRowCount(120)
        t.verticalHeader().setVisible(False)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for r in range(120):
            for c in range(5):
                t.setItem(r, c, QTableWidgetItem(''))
            t.item(r, 0).setText(ch_label(r))
        t.cellDoubleClicked.connect(lambda r, _c: self.mem_recall(r))

    # -- N1MM+ --------------------------------------------------------------
    def _setup_n1mm(self):
        set_data(self.n1_table, ['script', 'manual'])
        self.n1_check.toggled.connect(self.on_n1_toggled)

    # ------------------------------------------------------------------
    # Einstellungen
    # ------------------------------------------------------------------
    def _load_settings(self):
        s = self.settings
        self.rigCombo.blockSignals(True)
        self.rigCombo.setCurrentIndex(int(s.value('rig', 0)))
        self.rigCombo.blockSignals(False)
        self._refresh_ports()
        self.portCombo.setCurrentText(s.value('port', self.portCombo.currentText()))
        self.paLockBtn.setChecked(str(s.value('pa_lock', 'false')).lower() == 'true')
        if self.paLockBtn.isChecked():
            self.pwr_row.set_value(self.PA_SAFE_W)
            self._pa_apply_ui()
        i = self.baudCombo.findData(int(s.value('baud', 115200)))
        self.baudCombo.setCurrentIndex(max(i, 0))
        self.host_edit.setText(s.value('host', ''))
        self.type_combo.setCurrentIndex(int(s.value('type', 0)))
        self.account_edit.setText(s.value('account', ''))
        save_pw = s.value('save_pw', 'false') == 'true'
        self.savepw_check.setChecked(save_pw)
        if save_pw:
            self.pw_edit.setText(s.value('password', ''))
        self.n1_host.setText(s.value('n1_host', '127.0.0.1'))
        self.n1_offset.setValue(int(s.value('n1_offset', 0)))
        i = self.n1_table.findData(s.value('n1_table', 'script'))
        self.n1_table.setCurrentIndex(max(i, 0))
        macros = s.value('macros', None)
        defaults = ['CQ CQ CQ', 'TU 73', '599', '?', 'AGN', 'QRZ?', 'R',
                    '73 EE']
        if not isinstance(macros, list) or len(macros) != 8:
            macros = defaults
        for e, t in zip(self.macro_edits, macros):
            e.setText(t)
        self._load_dock_styles()
        self._setup_button_keys()

    def _save_settings(self):
        s = self.settings
        if getattr(self, 'prof_active', 0) in ts_profiles.SLOTS:
            self._profile_save(self.prof_active, ask=False)
        s.setValue('rig', self.rigCombo.currentIndex())
        s.setValue('pa_lock', self.paLockBtn.isChecked())
        s.setValue('port', self.portCombo.currentText())
        s.setValue('baud', self.baudCombo.currentData())
        s.setValue('host', self.host_edit.text())
        s.setValue('type', self.type_combo.currentIndex())
        s.setValue('account', self.account_edit.text())
        s.setValue('save_pw', 'true' if self.savepw_check.isChecked() else 'false')
        if self.savepw_check.isChecked():
            s.setValue('password', self.pw_edit.text())
        else:
            s.remove('password')
        s.setValue('n1_host', self.n1_host.text())
        s.setValue('n1_offset', self.n1_offset.value())
        s.setValue('n1_table', self.n1_table.currentData())
        s.setValue('macros', [e.text() for e in self.macro_edits])
        s.setValue('theme', self.theme_path)
        s.setValue('key_tuning', 'true' if self.key_tune_action.isChecked() else 'false')
        s.setValue('dock_styles', json.dumps(self.dock_styles))
        s.setValue('button_keys', json.dumps(self.button_keys))
        lk = self._layout_key()
        s.setValue('geometry_' + lk, self.saveGeometry())
        s.setValue('dock_state_' + lk, self.saveState(1))
        s.setValue('geometry', self.saveGeometry())
        s.setValue('dock_state', self.saveState(1))

    # ------------------------------------------------------------------
    # Verbindung
    # ------------------------------------------------------------------
    def _on_rig_changed(self, _i=0):
        self._apply_rig()
        self.log('Funkgerät: ' + self.rigCombo.currentText())

    def _refresh_ports(self, _checked=False):
        cur = self.portCombo.currentText()
        self.portCombo.clear()
        self.portCombo.addItems(rig590.serial_ports())
        if cur:
            self.portCombo.setCurrentText(cur)

    def _rig_name(self):
        return 'TS-590' if self.is590 else 'TS-890S'

    def toggle_connection(self):
        if self.kns.state != 'idle':
            self.kns.disconnect_from()
            return
        if self.is590:
            target = self.portCombo.currentText().strip()
            if not target:
                QMessageBox.warning(self, 'Eingabe unvollständig',
                                    'Bitte einen seriellen Port oder tcp://Host:Port angeben.')
                return
            self._save_settings()
            self._set_login_enabled(False)
            self.conn_btn.setText('Trennen')
            self.kns.connect_to(target, int(self.baudCombo.currentData()))
            return
        host = self.host_edit.text().strip()
        account = self.account_edit.text().strip()
        pw = self.pw_edit.text()
        if not host or not account or not pw:
            QMessageBox.warning(self, 'Eingabe unvollständig',
                                'Bitte Host, Kontoname und Passwort angeben.')
            return
        self._save_settings()
        self._set_login_enabled(False)
        self.conn_btn.setText('Trennen')
        self.kns.connect_to(host, account,
                            self.type_combo.currentIndex() == 0, pw)

    def _set_login_enabled(self, en):
        for w in (self.host_edit, self.type_combo, self.account_edit,
                  self.pw_edit, self.savepw_check, self.rigCombo,
                  self.portCombo, self.baudCombo, self.portRefreshBtn):
            w.setEnabled(en)

    def on_status(self, text):
        self.status_lbl.setText(text)

    def on_ready(self):
        if self.is590:
            menu590.set_variant(self.kns.tr.variant or '590S')
            self.log(f'Verbunden mit TS-{self.kns.tr.variant}')
        else:
            self.log('Verbunden, Anmeldung OK')
        self.power_state = None
        self._queried = False
        self.kns.send('AI2;')
        self.kns.send_later('PS;')       # erst Power-Zustand klären
        self.meter_timer.start()
        QTimer.singleShot(1500, self._ps_fallback)

    def _ps_fallback(self):
        """Antwortet das Gerät nicht auf PS, trotzdem normal weiterarbeiten."""
        if self.kns.state == 'ready' and self.power_state is None:
            self.log('Keine Antwort auf PS - arbeite ohne Power-Status')
            self.power_state = 1
            self._update_power_ui()
            self._query_all()

    def _query_all(self):
        """Gesamten Gerätezustand abfragen (nach Login und nach Einschalten)."""
        self._queried = True
        self._set_work_enabled(True)
        for cmd in ('FA;', 'FB;', 'FR;', 'FT;', 'TB;', 'MV;', 'MN;',
                    'OM0;', 'OM1;', 'SF0;', 'SF1;', 'RT;', 'XT;', 'RF;',
                    'AG;', 'RG;', 'SQ;', 'GC;', 'PA;', 'RA;', 'NB1;', 'NB2;',
                    'NR;', 'NT;', 'NW;', 'BP;', 'PC;', 'KS;', 'BI;', 'LK;',
                    'AN;', 'PR0;', 'PR1;', 'MG;', 'PL;', 'EQT0;', 'EQT1;', 'FL0;', 'RM11;', 'RM21;', 'RM31;', 'RM41;'):
            self.kns.send_later(cmd)
        self._n1_start()

    def _poll_meter(self):
        if self.power_state == 1:
            self.kns.send('SM;', quiet=True)
            # Das TS-890S liefert ALC/SWR/COMP/ID nur als Antwort auf RM; (für die per
            # RMnn1; freigegebenen Meter) - ohne Abfrage bleiben diese Werte 0.
            self.kns.send('RM;', quiet=True)

    def on_closed(self, reason):
        self.log(f'Getrennt: {reason}')
        self._menu_abort('Verbindung getrennt')
        self._dd_sent = 0
        self.meter_timer.stop()
        self.cw_timer.stop()
        self.cw_chunks.clear()
        self.power_state = None
        self._queried = False
        self._set_work_enabled(False)
        self._set_login_enabled(True)
        self.conn_btn.setText('Verbinden')
        self._update_power_ui()
        self.tx_active = False
        self.ptt_btn.setChecked(False)

    # -- Ein-/Ausschalten (PS) ----------------------------------------------
    def _confirm_power_off(self):
        return QMessageBox.question(
            self, f'{self._rig_name()} ausschalten',
            f'Den {self._rig_name()} wirklich ausschalten?') == QMessageBox.Yes

    def on_power_clicked(self):
        if self.kns.state != 'ready':
            return
        if self.power_state == 1:
            if self._confirm_power_off():
                self.kns.send('PS0;')
        elif self.power_state in (2, 3):
            return                           # gerade im Übergang
        else:
            self.kns.send('PS1;')
            self.log('Einschalten (PS1) gesendet - das Gerät braucht einige Sekunden')

    def _handle_ps(self, state):
        prev = self.power_state
        self.power_state = state
        self._update_power_ui()
        if state == 1:
            if not self._queried or prev in (0, 2, 3):
                self._query_all()
        elif state == 0:
            self._queried = False
            self._set_work_enabled(False)
            self.tx_active = False
            self.ptt_btn.setChecked(False)

    def _update_power_ui(self):
        names = {0: 'AUS', 1: 'EIN', 2: 'schaltet aus …', 3: 'startet …',
                 4: 'Timer-Vorbereitung', 5: 'Timer-Aufnahme',
                 6: 'Timer-Abbruch'}
        connected = self.kns.state == 'ready'
        st = self.power_state
        self.power_lbl.setText('Gerät: ' + (names.get(st, '–') if connected else '–'))
        self.power_btn.setEnabled(connected and st not in (2, 3))
        self.power_btn.setText('⏻ Ausschalten' if st == 1 else '⏻ Einschalten')
        self._scope_sync()
        self._dd_apply()

    def log(self, text):
        self.log_view.appendPlainText(f"{datetime.now():%H:%M:%S}  {' | '.join(T(x) for x in text.split(' | '))}")

    # ------------------------------------------------------------------
    # Nachrichten vom Funkgerät
    # ------------------------------------------------------------------
    def on_msg(self, m):
        if m.startswith('##DD2'):
            self._handle_dd2(m)
            return
        if m.startswith('##'):
            return
        if len(m) <= 2:
            if self._menu_short_reply(m):
                return
            last = ', '.join(self.kns.recent)
            self.log(f'Funkgerät meldet {m}  (zuletzt gesendet: {last})')
            return
        if self.eq_job is not None:
            self._eq_answer(m)
        try:
            self._dispatch(m)
        except (ValueError, IndexError) as exc:
            self.log(f'Antwort nicht auswertbar: {m[:40]} ({exc})')

    def _dispatch(self, m):
        c2, c3 = m[:2], m[:3]
        if self.is590 and c2 in ('SL', 'SH', 'FW', 'IS'):
            self._pb590_answer(m)
            return
        # --- Frequenz / VFO ---
        if c2 == 'FA':
            self.fa = int(m[2:13])
            self.update_vfo_ui()
            self._scope_freq_changed()
        elif c2 == 'FB':
            self.fb = int(m[2:13])
            self.update_vfo_ui()
            self._scope_freq_changed()
        elif c2 == 'FR':
            self.fr = int(m[2])
            self.mem_mode = self.fr == 3
            self._update_split_from_fr_ft()
            self.update_vfo_ui()
            self.mode_refresh.start()
            self._scope_request_edges()
        elif c2 == 'FT':
            self.ft = int(m[2])
            self._update_split_from_fr_ft()
            self.update_vfo_ui()
        elif c2 == 'TB':
            self.split_btn.setChecked(m[2] == '1')
        elif c2 == 'SF':
            vfo = int(m[2])
            freq = int(m[3:14])
            mode = m[14]
            if vfo == 0:
                self.fa = freq
            else:
                self.fb = freq
            self.vfo_mode[vfo] = mode
            set_combo(self.mode_cb[vfo], mode)
            self.update_vfo_ui()
        elif c2 == 'OM':
            if m[2] == '0':
                code = m[3]
                if code != self.rx_mode:
                    self.rx_mode = code
                    self._apply_mode_tables()
                    QTimer.singleShot(400, self._txaudio_query)
            self.mode_refresh.start()
        elif c2 == 'MV':
            self.mem_mode = m[2] == '1'
            self.vm_btn.setChecked(self.mem_mode)
            if self.mem_mode:
                self.kns.send_later('MA70;')
            self.update_vfo_ui()
        elif c2 == 'MN':
            self.mem_ch = int(m[2:5])
            if self.mem_mode:
                self.kns.send_later('MA70;')
            self.update_vfo_ui()
        elif c3 == 'MA7':
            digits = m[4:15].strip()
            self.mem_freq = int(digits) if digits.isdigit() else None
            self.update_vfo_ui()
            self._scope_request_edges()
        elif c3 == 'MA0':
            self._handle_ma0(m)
        # --- RIT / XIT ---
        elif c2 == 'RT':
            self.rit_btn.setChecked(m[2] == '1')
        elif c2 == 'XT':
            self.xit_btn.setChecked(m[2] == '1')
        elif c2 == 'RF':
            val = int(m[3:7])
            if m[2] == '1':
                val = -val
            self.offset_spin.blockSignals(True)
            self.offset_spin.setValue(val)
            self.offset_spin.blockSignals(False)
        elif c2 == 'LK':
            self.lock_btn.setChecked(m[2] == '1')
        # --- Regler / Schalter ---
        elif c2 == 'AG':
            self.af_row.set_value(int(m[2:5]))
        elif c2 == 'RG':
            self.rf_row.set_value(int(m[2:5]))
        elif c2 == 'SQ':
            self.sq_row.set_value(int(m[2:5]))
        elif c2 == 'PC':
            self.pwr_row.set_value(int(m[2:5]))
            self._pa_enforce(int(m[2:5]))
        elif c2 == 'KS':
            self.ks_row.set_value(int(m[2:5]))
        elif c2 == 'BP':
            self.bp_row.set_value(int(m[2:5]))
        elif c2 == 'GC':
            set_combo(self.agc_cb, m[2])
        elif c2 == 'PA':
            set_combo(self.pre_cb, m[2])
        elif c2 == 'RA':
            set_combo(self.att_cb, m[2])
        elif c2 == 'NR':
            set_combo(self.nr_cb, m[2])
        elif c2 == 'NT':
            self.nt_btn.setChecked(m[2] == '1')
        elif c2 == 'NW':
            set_combo(self.nw_cb, m[2])
        elif c3 == 'NB1':
            self.nb1_btn.setChecked(m[3] == '1')
        elif c3 == 'NB2':
            self.nb2_btn.setChecked(m[3] == '1')
        elif c3 == 'PR0':
            self.proc_btn.setChecked(m[3] == '1')
            self.procCheck.setChecked(m[3] == '1')
        elif c3 == 'PR1':
            set_combo(self.procTypeCombo, int(m[3]))
        elif c2 == 'MG':
            self.mic_row.set_value(int(m[2:5]))
        elif c2 == 'PL':
            self.pl_in_row.set_value(int(m[2:5]))
            self.pl_out_row.set_value(int(m[5:8]))
        elif c3 == 'EQT':
            if m[3] == '0':
                self.txEqCheck.setChecked(m[4] == '1')
            elif m[3] == '1':
                set_combo(self.txEqCombo, int(m[4]))
        elif c2 == 'BI':
            self.bi_btn.setChecked(m[2] == '1')
        elif c2 == 'AN' and len(m) >= 7:
            self.ant1_btn.setChecked(m[2] == '1')
            self.ant2_btn.setChecked(m[2] == '2')
            self.rxant_btn.setChecked(m[3] == '1')
            self.drv_btn.setChecked(m[4] == '1')
        # --- Filter ---
        elif c3 == 'FL0':
            self.filt = int(m[3])
            b = self.filt_group.button(self.filt)
            if b:
                b.setChecked(True)
            self.read_filter_state()
        elif c3 == 'FL1':
            if int(m[3]) == self.filt:
                set_combo(self.roof_cb, m[4])
        elif c3 == 'FL2':
            if int(m[3]) == self.filt:
                set_combo(self.shape_cb, m[4])
        elif c3 == 'FL3':
            if int(m[3]) == self.filt:
                set_combo(self.aft_cb, m[4])
        elif c2 == 'SL':
            if m[2] == '0':
                ident = int(m[3:5])
                combo = self.pb_low if self.pb_kind == 'cut' else self.pb_high
                set_combo(combo, ident)
        elif c2 == 'SH':
            if m[2] == '0' and self.pb_kind == 'cut':
                set_combo(self.pb_high, int(m[3:6]))
        # --- Meter / Senden ---
        elif c2 == 'SM':
            self.bar_main.setValue(min(70, int(m[2:6])))
            self.smeter.set_value('PWR' if self.tx_active else 'S', int(m[2:6]))
        elif c2 == 'RM':
            key = int(m[2])
            if key in self.bars:
                self.bars[key].setValue(min(70, int(m[3:7])))
            kind = {1: 'ALC', 2: 'SWR', 4: 'IC'}.get(key)
            if kind:
                self.smeter.set_value(kind, int(m[3:7]))
        elif c2 == 'TX':
            self._set_tx(True)
        elif m == 'RX;':
            self._set_tx(False)
        elif c2 == 'KY':
            self.cw_buf_free = m[2] == '0'
        elif c2 == 'EX':
            self._menu_answer(m)
        elif c2 in ('EQ', 'UR', 'UT'):
            self._eq_answer(m)
        elif c2 == 'PS':
            self._handle_ps(int(m[2]))
        # --- Bandscope ---
        elif c3 == 'BS3':
            self.bs_mode = int(m[3])
            self._scope_request_edges()
        elif c3 == 'BS4':
            self.bs_span_idx = int(m[3])
            self._scope_request_edges()
        elif c3 == 'BSO':
            self.bs_expanded = m[3] != '0'
        elif c3 == 'BSM':
            if len(m) == 21 and m[3] == '0':
                lo, hi = int(m[4:12]), int(m[12:20])
                if (lo, hi) != (self.bs_lo, self.bs_hi) and self.scope_active:
                    self.scope_view.reset()      # Wasserfall der alten Achse verwerfen
                self.bs_lo, self.bs_hi = lo, hi

    # ------------------------------------------------------------------
    # UI-Aktualisierung aus dem Funkgerätezustand
    # ------------------------------------------------------------------
    def _update_split_from_fr_ft(self):
        if self.fr in (0, 1) and self.ft in (0, 1):
            self.split_btn.setChecked(self.fr != self.ft)

    def update_vfo_ui(self):
        for i, f in enumerate((self.fa, self.fb)):
            self.fd[i].set_freq(f)
            self.fd[i].set_active(i == self.fr)
        if self.fr in (0, 1):
            self.rx_btn[self.fr].setChecked(True)
        if self.ft in (0, 1):
            self.tx_btn[self.ft].setChecked(True)
        rxf = self.rx_freq()
        band = band_of(rxf)
        if band is not None:
            b = self.band_group.button(band)
            if b:
                b.setChecked(True)
        if self.mem_mode:
            mode = MODE_NAME.get(self.rx_mode, '')
            fr = f'{self.mem_freq / 1e6:.6f} MHz' if self.mem_freq else '—'
            ch = ch_label(self.mem_ch) if self.mem_ch is not None else '?'
            self.mem_lbl.setText(f'<b>MEM {ch}</b>  {fr}  {mode}')
        else:
            self.mem_lbl.setText('')
        self.vm_btn.setChecked(self.mem_mode)

    def rx_freq(self):
        if self.fr == 0:
            return self.fa
        if self.fr == 1:
            return self.fb
        if self.fr == 3:
            return self.mem_freq
        return None

    def _set_tx(self, tx):
        self.tx_active = tx
        self.ptt_btn.setChecked(tx)
        self.main_meter_lbl.setText('PO' if tx else 'S')
        self.smeter.set_tx(tx)

    # ------------------------------------------------------------------
    # Bedienung: Frequenz, Mode, Band
    # ------------------------------------------------------------------
    def _on_step_changed(self):
        step = self.step_combo.currentData()
        for fd in getattr(self, 'fd', []):
            fd.default_step = step

    def set_vfo_freq(self, idx, hz):
        if not 30000 <= hz <= 75000000:
            self.log(f'Frequenz außerhalb des Bereichs: {hz} Hz')
            return
        self.kns.send(f"{'FA' if idx == 0 else 'FB'}{hz:011d};")
        if idx == 0:
            self.fa = hz
        else:
            self.fb = hz
        self.update_vfo_ui()
        self._scope_request_edges()

    def _set_language(self, code, _checked=False):
        if code == i18n.LANG:
            return
        self.settings.setValue('language', code)
        ans = QMessageBox.question(
            self, 'Neustart erforderlich',
            'Die Sprache wird nach einem Neustart des Programms übernommen.\nJetzt neu starten?')
        if ans == QMessageBox.Yes:
            self._restart_on_close = True
            self.close()

    def eventFilter(self, obj, ev):
        if (ev.type() == QEvent.MouseButtonRelease and ev.button() == Qt.LeftButton
                and hasattr(self, 'clLog') and obj is self.clLog.viewport()):
            self._cl_click(ev.pos())
            return False
        if (ev.type() == QEvent.ContextMenu and isinstance(obj, QAbstractButton)
                and obj.objectName() in getattr(self, 'key_buttons', {})):
            self._button_key_menu(obj, ev.globalPos())
            return True
        if (ev.type() == QEvent.KeyPress and self.key_tune_action.isChecked()
                and ev.key() in (Qt.Key_Up, Qt.Key_Down)
                and self._key_tune(ev)):
            return True
        return super().eventFilter(obj, ev)

    def _key_tune(self, ev):
        """Pfeil hoch/runter stimmt den aktiven VFO ab. True = Taste verbraucht."""
        mods = ev.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier)
        step = KEY_TUNE_STEPS.get(mods)
        if step is None:
            return False
        fw = QApplication.focusWidget()
        win = fw.window() if fw is not None else None
        if win is not self and win not in self.docks:
            return False                      # anderes Fenster/Dialog hat den Fokus
        if isinstance(fw, (QLineEdit, QAbstractSpinBox, QComboBox, QPlainTextEdit,
                           QTableWidget)):
            return False                      # dort haben die Pfeiltasten ihre eigene Funktion
        if self.kns.state != 'ready' or self.power_state != 1 or self.menu_job or self.eq_job:
            return False
        idx = self.fr if self.fr in (0, 1) else (0 if self.fr is None else None)
        if idx is None:
            return False                      # Speicherkanal-Betrieb
        sign = 1 if ev.key() == Qt.Key_Up else -1
        self.tune_vfo(idx, sign * step)
        return True

    def tune_vfo(self, idx, delta):
        cur = self.fa if idx == 0 else self.fb
        if cur is None:
            return
        self.set_vfo_freq(idx, cur + delta)

    def step_vfo(self, idx, sign, _checked=False):
        self.tune_vfo(idx, sign * self.step_combo.currentData())

    def direct_freq(self, idx):
        hz = parse_freq(self.direct_edit[idx].text())
        if hz is None:
            self.log('Direkteingabe nicht verständlich')
            return
        self.set_vfo_freq(idx, hz)
        self.direct_edit[idx].clear()

    def on_rx_select(self, idx):
        self.kns.send(f'FR{idx};')
        self.kns.send_later('FR;')
        self.kns.send_later('FT;')

    def on_tx_select(self, idx):
        self.kns.send(f'FT{idx};')
        self.kns.send_later('FT;')
        self.kns.send_later('FR;')
        self.kns.send_later('TB;')

    def on_vfo_mode(self, idx, combo_index):
        code = self.mode_cb[idx].itemData(combo_index)
        if self.fr == idx:
            self.kns.send(f'OM0{code};')
        else:
            freq = self.fa if idx == 0 else self.fb
            if freq is None:
                return
            self.kns.send(f'SF{idx}{freq:011d}{code};')
        self.mode_refresh.start()

    def swap_ab(self):
        self.kns.send('EC;')
        for c in ('FA;', 'FB;', 'SF0;', 'SF1;'):
            self.kns.send_later(c)

    def copy_ab(self):
        self.kns.send('VV;')
        for c in ('FB;', 'SF1;'):
            self.kns.send_later(c)

    def _refresh_vfo_modes(self):
        if self.kns.state != 'ready':
            return
        for c in ('SF0;', 'SF1;'):
            self.kns.send_later(c)

    def on_band(self, num):
        self.kns.send(f'BD0{num:02d};')
        for c in ('FA;', 'FB;', 'OM0;'):
            self.kns.send_later(c)

    def clear_offset(self):
        self.kns.send('RC;')
        self.kns.send_later('RF;')

    def _send_offset(self):
        n = self.offset_spin.value()
        self.kns.send(f'RU{n:05d};' if n >= 0 else f'RD{-n:05d};')

    def _send_combo(self, cmd, cb, index):
        """Sendet den Kommandowert des gewählten Combo-Eintrags (z. B. GC2;)."""
        self.kns.send(f'{cmd}{cb.itemData(index)};')

    def _send_nb(self, n, checked):
        self.kns.send(f'NB{n}{int(checked)};')

    def on_ptt(self, checked):
        self.kns.send('TX0;' if checked else 'RX;')

    # ------------------------------------------------------------------
    # Filter
    # ------------------------------------------------------------------
    def on_filter_select(self, idx):
        self.kns.send(f'FL0{idx};')
        self.filt = idx
        QTimer.singleShot(150, self.read_filter_state)

    def read_filter_state(self):
        if self.is590:
            for part in (self.pb_spec or {}).values():
                if part:
                    self.kns.send_later(f'{part[0]};')
            return
        f = self.filt
        if f is None:
            return
        for c in (f'FL1{f};', f'FL2{f};', f'FL3{f};', 'SL0;', 'SH0;'):
            self.kns.send_later(c)

    def _send_roof(self, i):
        if self.filt is not None:
            self.kns.send(f'FL1{self.filt}{self.roof_cb.itemData(i)};')

    def _send_shape(self, i):
        if self.filt is not None:
            self.kns.send(f'FL2{self.filt}{self.shape_cb.itemData(i)};')

    def _send_aft(self, i):
        if self.filt is not None:
            self.kns.send(f'FL3{self.filt}{self.aft_cb.itemData(i)};')

    def _apply_mode_tables(self):
        """Low-/High-Cut bzw. Breite passend zum RX-Mode (Tabellen SL/SH)."""
        if self.is590:
            self._apply_mode_tables_590()
            return
        code = self.rx_mode
        low = high = None
        if code in ('1', '2', 'C', 'D'):
            kind, low, high = 'cut', SSB_LOW, SSB_HIGH
        elif code in ('5', 'F'):
            kind, low, high = 'cut', AM_LOW, AM_HIGH
        elif code in ('4', 'E'):
            kind, low, high = 'cut', FM_LOW, FM_HIGH
        elif code in ('3', '7'):
            kind, high = 'width', CW_WIDTH
        elif code in ('6', '9'):
            kind, high = 'width', FSK_WIDTH
        elif code in ('A', 'B'):
            kind, high = 'width', PSK_WIDTH
        else:
            return
        self.pb_kind = kind
        fill_combo(self.pb_high, [(f'{hz} Hz', i) for i, hz in enumerate(high)])
        if kind == 'cut':
            fill_combo(self.pb_low, [(f'{hz} Hz', i) for i, hz in enumerate(low)])
            self.pb_low.show()
            self.pb_low_lbl.show()
            self.pb_high_lbl.setText('High-Cut:')
        else:
            self.pb_low.hide()
            self.pb_low_lbl.hide()
            self.pb_high_lbl.setText('Bandbreite:')
        QTimer.singleShot(150, self.read_filter_state)

    def _apply_mode_tables_590(self):
        spec = pb590_spec(self.rx_mode, self._is_sg())
        self.pb_spec = spec
        if spec is None:
            return
        for combo, lbl, part in ((self.pb_low, self.pb_low_lbl, spec['low']),
                                 (self.pb_high, self.pb_high_lbl, spec['high'])):
            if part is None:
                combo.hide()
                lbl.hide()
                continue
            _cmd, table, title, in_hz = part
            fill_combo(combo, [(f'{v} Hz', v if in_hz else i) for i, v in enumerate(table)])
            combo.show()
            lbl.show()
            lbl.setText(title + ':')
        QTimer.singleShot(150, self.read_filter_state)

    def _send_pb590(self, which, i):
        part = (self.pb_spec or {}).get(which)
        if not part:
            return
        v = (self.pb_low if which == 'low' else self.pb_high).itemData(i)
        cmd = part[0]
        if cmd == 'FW':
            self.kns.send(f'FW{v:04d};')
        elif cmd == 'IS':
            self.kns.send(f'IS {v:04d};')
        else:
            self.kns.send(f'{cmd}{v:02d};')

    def _pb590_answer(self, m):
        spec = self.pb_spec or {}
        try:
            v = int(m[2:-1].strip())
        except ValueError:
            return
        for which, combo in (('low', self.pb_low), ('high', self.pb_high)):
            part = spec.get(which)
            if part and part[0] == m[:2]:
                set_combo(combo, v)

    def _send_pb_low(self, i):
        if self.is590:
            self._send_pb590('low', i)
            return
        self.kns.send(f'SL0{self.pb_low.itemData(i):02d};')

    def _send_pb_high(self, i):
        if self.is590:
            self._send_pb590('high', i)
            return
        ident = self.pb_high.itemData(i)
        if self.pb_kind == 'cut':
            self.kns.send(f'SH0{ident:03d};')
        else:
            self.kns.send(f'SL0{ident:02d};')

    # ------------------------------------------------------------------
    # CW
    # ------------------------------------------------------------------
    @staticmethod
    def _cw_clean(text):
        return ''.join(c for c in text.upper() if c in CW_ALLOWED)

    def _cw_enqueue(self, text):
        text = self._cw_clean(text).strip()
        if not text:
            return
        # in Häppchen von höchstens 12 Zeichen (Puffer des Geräts: 24), an
        # Leerzeichen getrennt
        words = text.split(' ')
        chunk = ''
        for w in words:
            while len(w) > 12:
                if chunk:
                    self.cw_chunks.append(chunk)
                    chunk = ''
                self.cw_chunks.append(w[:12])
                w = w[12:]
            if chunk and len(chunk) + 1 + len(w) > 12:
                self.cw_chunks.append(chunk)
                chunk = w
            else:
                chunk = f'{chunk} {w}' if chunk else w
        if chunk:
            self.cw_chunks.append(chunk)
        self.cw_buf_free = True
        if not self.cw_timer.isActive():
            self._cw_tick()
            self.cw_timer.start()

    def _cw_tick(self):
        if not self.cw_chunks:
            self.cw_timer.stop()
            return
        if self.cw_buf_free:
            chunk = self.cw_chunks.popleft()
            self.kns.send(f'KY2{chunk} ;')
            self.cw_buf_free = False
        self.kns.send('KY;', quiet=True)

    def cw_send_free(self):
        self._cw_enqueue(self.cw_edit.text())
        self.cw_edit.clear()

    def cw_send_macro(self, i, _checked=False):
        self._cw_enqueue(self.macro_edits[i].text())

    def cw_stop(self):
        self.cw_chunks.clear()
        self.cw_timer.stop()
        self.kns.send('KY0;')

    # ------------------------------------------------------------------
    # Speicherkanäle
    # ------------------------------------------------------------------
    def _mem_count(self):
        # TS-590S: 00-99 + P00-P09; TS-590SG zusätzlich E00-E09
        return 110 if self.is590 and not self._is_sg() else 120

    def mem_read_all(self):
        for ch in range(self._mem_count()):
            self.kns.send_later(f'MA0{ch:03d};')

    def _handle_ma0(self, m):
        body = m[:-1]
        ch = int(body[3:6])
        if not 0 <= ch < 120:
            return
        freq_s = body[6:17].strip()
        t = self.mem_table
        if not freq_s.isdigit():
            for c in range(1, 5):
                t.item(ch, c).setText('')
            return
        mode = MODE_NAME.get(body[17:18], body[17:18])
        split = body[37:38] == '1'
        txf = body[24:35].strip()
        name = body[39:].strip()
        t.item(ch, 1).setText(f'{int(freq_s) / 1e6:.6f}')
        t.item(ch, 2).setText(mode)
        t.item(ch, 3).setText(name)
        t.item(ch, 4).setText(
            f'{int(txf) / 1e6:.6f}' if split and txf.isdigit() else '')

    def _selected_channel(self):
        r = self.mem_table.currentRow()
        return r if r >= 0 else None

    def mem_recall_selected(self):
        ch = self._selected_channel()
        if ch is not None:
            self.mem_recall(ch)

    def mem_recall(self, ch):
        self.kns.send('MV1;')
        self.kns.send(f'MN{ch:03d};')
        for c in ('MV;', 'MN;', 'FR;', 'FT;', 'MA70;', 'OM0;'):
            self.kns.send_later(c)

    def mem_store(self):
        ch = self._selected_channel()
        if ch is None:
            QMessageBox.information(self, 'Speicher', 'Bitte erst einen Kanal in der Liste wählen.')
            return
        if self.fr not in (0, 1) or self.rx_freq() is None or self.rx_mode is None:
            QMessageBox.information(self, 'Speicher',
                                    'Speichern geht nur im VFO-Modus mit bekannter Frequenz und Mode.')
            return
        if self.is590 and ch >= 100:
            QMessageBox.information(self, 'Speicher',
                                    'Beim TS-590 sind per CAT nur die Kanäle 00–99 beschreibbar.')
            return
        freq, mode = self.rx_freq(), self.rx_mode
        name = self.mem_name.text().strip().upper()[:8 if self.is590 else 10]
        ans = QMessageBox.question(
            self, 'Kanal überschreiben?',
            f'Kanal {ch_label(ch)} mit {freq / 1e6:.6f} MHz '
            f'{MODE_NAME.get(mode, "")} {name} überschreiben?\n'
            '(Simplex, ohne Ton)')
        if ans != QMessageBox.Yes:
            return
        cmd = (f'MA0{ch:03d}{freq:011d}{mode}'
               '0' '0' '00' '00' + '0' * 11 + '0' '0' '0' '0' + name + ';')
        self.kns.send(cmd)
        self.kns.send_later(f'MA0{ch:03d};')

    def mem_delete(self):
        ch = self._selected_channel()
        if ch is None:
            return
        ans = QMessageBox.question(self, 'Kanal löschen?',
                                   f'Kanal {ch_label(ch)} wirklich löschen?')
        if ans == QMessageBox.Yes:
            self.kns.send(f'MA5{ch:03d};')
            self.kns.send_later(f'MA0{ch:03d};')

    # ------------------------------------------------------------------
    # Bandscope -> N1MM+
    # ------------------------------------------------------------------
    def _spans(self):
        return SPANS_SCRIPT if self.n1_table.currentData() == 'script' else SPANS_MANUAL

    def _span_hz(self):
        spans = self._spans()
        if self.bs_span_idx is not None and 0 <= self.bs_span_idx < len(spans):
            return spans[self.bs_span_idx]
        return None

    def _scope_refresh_edges(self):
        if not self._scope_wanted() or self.kns.state != 'ready' or self.is590:
            return
        if self.bs_mode is None:
            self.kns.send_later('BS3;')
        if self.bs_mode != 0:
            self.kns.send_later('BSM0;')

    def _scope_freq_changed(self):
        if not self._scope_wanted() or self.is590:
            return
        f = self.rx_freq()
        if f is None:
            return
        last = getattr(self, '_scope_last_f', None)
        self._scope_last_f = f
        outside = self.bs_lo is None or self.bs_hi is None or not self.bs_lo <= f <= self.bs_hi
        if last is None or abs(f - last) > 50000 or (outside and self.bs_mode not in (None, 0)):
            if self.bs_mode not in (None, 0) and outside:
                self.bs_lo = self.bs_hi = None      # veraltete Achse nicht weiter anzeigen
                if self.scope_active:
                    self.scope_view.reset()
            self._scope_band_burst()

    def _scope_band_burst(self):
        """Nach Bandwechsel Modus, Span, Grenzen und Zoom mehrfach neu erfragen
        (das Gerät schaltet die Anzeige erst verzögert um)."""
        for delay in (150, 800, 2000):
            QTimer.singleShot(delay, self._scope_query_all)

    def _scope_query_all(self):
        if self._scope_wanted() and self.kns.state == 'ready' and not self.is590:
            for c in ('BS3;', 'BS4;', 'BSM0;', 'BSO;'):
                self.kns.send_later(c)

    def _scope_request_edges(self):
        """Nach Änderung relevanter Zustände Scope-Grenzen im Gerät erfragen."""
        if self._scope_wanted() and self.bs_mode not in (None, 0):
            self.kns.send_later('BSM0;')

    def _scope_wanted(self):
        return self.n1_check.isChecked() or self.scope_active

    def _scope_edges(self, with_offset=True):
        span = self._span_hz()
        if span is None or self.bs_mode is None:
            return None
        if self.bs_mode == 0:
            f = self.rx_freq()
            if f is None:
                return None
            lo, hi = f - span / 2, f + span / 2
        else:
            if self.bs_lo is None or self.bs_hi is None:
                return None
            lo, hi = self.bs_lo, self.bs_hi
        if self.bs_expanded:
            off = (expanded_span(span) - span) / 2
            lo -= off
            hi += off
        off = self.n1_offset.value() if with_offset else 0
        return lo + off, hi + off

    def on_n1_toggled(self, on):
        if self.kns.state == 'ready':
            if on:
                self._n1_start()
            else:
                self._dd_apply()

    def _n1_start(self):
        if not self.n1_check.isChecked():
            return
        host = self.n1_host.text().strip() or '127.0.0.1'
        try:
            self.n1_addr = QHostAddress(socket.gethostbyname(host))
        except OSError:
            self.n1_addr = None
            self.log(f'N1MM-Host nicht auflösbar: {host}')
            self.n1_check.setChecked(False)
            return
        self._scope_begin()
        self.log(f'Bandscope-Weiterleitung an {host}:{N1MM_SPECTRUM_PORT} aktiv')

    def _scope_begin(self):
        """Scope-Zustand (Modus/Span/Grenzen) erfragen, dann Datenausgabe einschalten."""
        self.bs_lo = self.bs_hi = None
        self._dd_count = 0
        for c in ('BS3;', 'BS4;', 'BSM0;', 'BSO;'):
            self.kns.send_later(c)
        self._dd_apply()

    def _dd_wanted(self):
        """Gewünschte DD0-Stufe: 0 = aus, 1..3 = LAN hoch/mittel/niedrig."""
        if (self.is590 or self.kns.state != 'ready' or self.power_state != 1
                or self.menu_job is not None or self.eq_job is not None):
            return 0
        if self.scope_active:
            return int(self.scopeRate.currentData() or 2)
        if self.n1_check.isChecked() and self.n1_addr is not None:
            return 2
        return 0

    def _dd_apply(self):
        want = self._dd_wanted()
        if want == self._dd_sent:
            return
        if self.kns.state == 'ready':
            self.kns.send_later(f'DD0{want};')
        self._dd_sent = want

    def _handle_dd2(self, m):
        n1 = self.n1_check.isChecked() and self.n1_addr is not None
        if not (n1 or self.scope_active):
            return
        if len(m) != 1286:
            return
        try:
            raw = bytes.fromhex(m[5:-1])
        except ValueError:
            return
        if self.scope_active:
            self.scope_view.push(raw)
            self._scope_frames += 1
        if not n1:
            return
        edges = self._scope_edges()
        if edges is None:
            return
        data = [140 - v if v < 140 else 0 for v in raw]
        lo, hi = edges
        sp = ET.Element('Spectrum')
        ET.SubElement(sp, 'Name').text = 'TS-890'
        ET.SubElement(sp, 'LowScopeFrequency').text = str(lo / 1000)
        ET.SubElement(sp, 'HighScopeFrequency').text = str(hi / 1000)
        ET.SubElement(sp, 'ScalingFactor').text = '0.5'
        ET.SubElement(sp, 'DataCount').text = str(len(data))
        ET.SubElement(sp, 'SpectrumData').text = ','.join(map(str, data))
        xml = ET.tostring(sp, encoding='utf8', xml_declaration=True)
        self.udp.writeDatagram(xml, self.n1_addr, N1MM_SPECTRUM_PORT)
        self._dd_count += 1
        if self._dd_count % 10 == 0:
            self.n1_info.setText(
                f'{self._dd_count} Frames gesendet, Bereich '
                f'{lo / 1000:.1f} – {hi / 1000:.1f} kHz')




    # ------------------------------------------------------------------
    # Spektrum-Dock (nur auf Knopfdruck aktiv)
    # ------------------------------------------------------------------
    def _setup_scope(self):
        ph = self.scopeView
        self.scope_view = SpectrumView()
        self.scope_view.setMinimumSize(ph.minimumSize())
        ph.parentWidget().layout().replaceWidget(ph, self.scope_view)
        ph.deleteLater()
        self._scope_frames = 0
        self._scope_t0 = time.monotonic()
        fill_combo(self.scopeRate, [(T('Hoch'), 1), (T('Mittel'), 2), (T('Niedrig'), 3)])
        self.scopeRate.setCurrentIndex(1)
        self.scope_timer = QTimer(self)
        self.scope_timer.setInterval(60)         # max. ~16 Bilder/s
        self.scope_timer.timeout.connect(self._scope_tick)
        # Im Fixed-Modus ändert das Gerät den Bereich bei Band-/Frequenzwechsel:
        # Grenzen deshalb regelmäßig und nach Frequenzänderung neu erfragen.
        self.edge_timer = QTimer(self)
        self.edge_timer.setInterval(2000)
        self.edge_timer.timeout.connect(self._scope_refresh_edges)
        self.edge_timer.start()
        self.edge_debounce = QTimer(self)
        self.edge_debounce.setSingleShot(True)
        self.edge_debounce.setInterval(300)
        self.edge_debounce.timeout.connect(self._scope_refresh_edges)
        self.scopeStartBtn.toggled.connect(self.on_scope_toggled)
        self.scopeRate.currentIndexChanged.connect(lambda _i: self._dd_apply_rate())
        self.scopeWaterfall.toggled.connect(self._scope_options)
        self.scopePeak.toggled.connect(self._scope_options)
        self.scope_view.clicked_freq.connect(self._scope_tune)
        self.scope_view.spot_clicked.connect(self._spot_tune)
        self.scope_view.wheel_steps.connect(self._scope_wheel)
        self.dockScope.visibilityChanged.connect(lambda _v: self._scope_sync())
        self.scopeInfo.setText(T(self.SCOPE_OFF_TEXT))

    SCOPE_OFF_TEXT = 'Aus - „Spektrum starten“ schaltet die Bandscope-Ausgabe des Geräts ein.'

    def _dd_apply_rate(self):
        self._dd_sent = -1          # Stufe hat sich geändert: neu senden
        self._dd_apply()

    def _scope_options(self, _checked=False):
        self.scope_view.show_waterfall = self.scopeWaterfall.isChecked()
        self.scope_view.show_peak = self.scopePeak.isChecked()
        self.scope_view.reset_peak()
        self.scope_view.update()

    def on_scope_toggled(self, on):
        self.scopeStartBtn.setText(T('Spektrum stoppen') if on else T('Spektrum starten'))
        self._scope_sync()

    def _scope_sync(self):
        """Aktiv nur, wenn Knopf gedrückt, Dock sichtbar und Gerät bereit + an."""
        if not hasattr(self, 'scope_view'):
            return
        want = bool(self.scopeStartBtn.isChecked() and self.dockScope.isVisible()
                    and self.kns.state == 'ready' and self.power_state == 1)
        if want == self.scope_active:
            self._dd_apply()
            return
        self.scope_active = want
        if want:
            self.scope_view.reset()
            self._scope_options()
            self._scope_frames = 0
            self._scope_t0 = time.monotonic()
            self.scope_timer.start()
            self._scope_begin()
        else:
            self.scope_timer.stop()
            self._dd_apply()
            if not self.scopeStartBtn.isChecked():
                self.scope_view.reset()
                self.scopeInfo.setText(T(self.SCOPE_OFF_TEXT))

    def _scope_tick(self):
        edges = self._scope_edges(with_offset=False)
        if edges:
            self.scope_view.set_edges(edges[0], edges[1], self.rx_freq())
        else:
            self.scope_view.set_edges(None, None, None)
        self.scope_view.refresh()
        now = time.monotonic()
        if now - self._scope_t0 >= 1.0:
            fps = self._scope_frames / (now - self._scope_t0)
            self._scope_frames, self._scope_t0 = 0, now
            rng = (f'{edges[0] / 1000:.1f} – {edges[1] / 1000:.1f} kHz' if edges else '?')
            self.scopeInfo.setText(T(f'{fps:.0f} Bilder/s, Bereich {rng}'))

    # ------------------------------------------------------------------
    # DX-Cluster (Telnet) -> Spots im Spektrum
    # ------------------------------------------------------------------
    def _setup_cluster(self):
        self.cluster = ts_cluster.ClusterClient(self)
        self.spots = ts_cluster.SpotStore()
        self.cluster.line.connect(self._cl_line)
        self.cluster.spot.connect(self._cl_spot)
        self.cluster.state.connect(self._cl_state)
        self.cluster.info.connect(self._cl_info)
        self.clConnectBtn.clicked.connect(self._cl_toggle)
        self.clSendBtn.clicked.connect(self._cl_send)
        self.clInput.returnPressed.connect(self._cl_send)
        self.clClearBtn.clicked.connect(self._cl_clear)
        self.clSpotsCheck.toggled.connect(self._cl_push)
        self.clLifetime.valueChanged.connect(self._cl_prune)
        self.cl_timer = QTimer(self)
        self.cl_timer.setInterval(15000)
        self.cl_timer.timeout.connect(self._cl_prune)
        self.cl_timer.start()
        s = self.settings
        self.cl_slots = []
        for i in range(self.CL_SLOTS):
            h = str(s.value(f'cl_host{i}', s.value('cl_host', '') if i == 0 else '') or '')
            try:
                pt = int(s.value(f'cl_port{i}', s.value('cl_port', 7300) if i == 0 else 7300))
            except (TypeError, ValueError):
                pt = 7300
            self.cl_slots.append([h, pt])
        self.clSelect.blockSignals(True)
        for i in range(self.CL_SLOTS):
            self.clSelect.addItem('')
        self.clSelect.setCurrentIndex(max(0, min(self.CL_SLOTS - 1, int(s.value('cl_slot', 0)))))
        self.clSelect.blockSignals(False)
        self._cl_refresh_slots()
        self._cl_load_slot()
        self.clSelect.currentIndexChanged.connect(self._cl_slot_changed)
        self.clCall.setText(str(s.value('cl_call', '') or ''))
        self.clCall.editingFinished.connect(self._cl_call_changed)
        self.cluster.login_call = self.clCall.text().strip().upper()
        self.clLifetime.setValue(int(s.value('cl_life', 30)))
        self.clSpotsCheck.setChecked(str(s.value('cl_show', 'true')).lower() == 'true')

    CL_SLOTS = 5

    def _cl_refresh_slots(self):
        for i, (h, pt) in enumerate(self.cl_slots):
            self.clSelect.setItemText(i, f'{i + 1}: {h}:{pt}' if h else f'{i + 1}: ' + T('(frei)'))

    def _cl_load_slot(self):
        h, pt = self.cl_slots[self.clSelect.currentIndex()]
        self.clHost.setText(h)
        self.clPort.setValue(pt)

    def _cl_store_slot(self):
        i = self.clSelect.currentIndex()
        self.cl_slots[i] = [self.clHost.text().strip(), self.clPort.value()]
        self._cl_refresh_slots()

    def _cl_call_changed(self):
        call = self.clCall.text().strip().upper()
        self.clCall.setText(call)
        self.cluster.login_call = call
        self.settings.setValue('cl_call', call)

    def _cl_slot_changed(self, _i):
        self._cl_load_slot()

    def _cl_click(self, pos):
        cur = self.clLog.cursorForPosition(pos)
        if self.clLog.textCursor().hasSelection():
            return
        sp = ts_cluster.parse_spot(cur.block().text())
        if sp:
            self._spot_tune(sp['freq'])

    def _scope_wheel(self, n, fast):
        """Mausrad im Spektrum: Empfangs-VFO um n Schritte (Shift: x10) ändern."""
        idx = self.fr if self.fr in (0, 1) else None
        if idx is None or self.kns.state != 'ready':
            return
        step = self.step_combo.currentData() or 1000
        self.tune_vfo(idx, n * step * (10 if fast else 1))

    def _spot_tune(self, freq):
        """Klick auf einen Spot: Empfangs-VFO auf die Spot-Frequenz stellen."""
        idx = self.fr if self.fr in (0, 1) else None
        if idx is None or self.kns.state != 'ready':
            self.log('Spot-Abstimmung nicht möglich (nicht verbunden oder Speicher-Modus)')
            return
        self.set_vfo_freq(idx, int(round(freq / 10.0)) * 10)

    def _cl_save(self):
        s = self.settings
        self._cl_store_slot()
        self._cl_call_changed()
        for i, (h, pt) in enumerate(self.cl_slots):
            s.setValue(f'cl_host{i}', h)
            s.setValue(f'cl_port{i}', pt)
        s.setValue('cl_slot', self.clSelect.currentIndex())
        s.setValue('cl_life', self.clLifetime.value())
        s.setValue('cl_show', self.clSpotsCheck.isChecked())

    def _cl_toggle(self):
        if self.cluster.st != 'idle':
            self.cluster.disconnect_from()
            return
        host = self.clHost.text().strip()
        if not host:
            QMessageBox.warning(self, 'Eingabe unvollständig', 'Bitte den Cluster-Host angeben.')
            return
        self._cl_save()
        self.cluster.connect_to(host, self.clPort.value())

    def _cl_state(self, st):
        self.clConnectBtn.setText('Trennen' if st != 'idle' else 'Verbinden')
        for w in (self.clHost, self.clPort, self.clSelect):
            w.setEnabled(st == 'idle')
        if st == 'connected':
            self.clInput.setFocus()

    def _cl_info(self, text):
        self.clStatus.setText(text)
        self.clLog.appendPlainText('--- ' + T(text) + ' ---')

    def _cl_line(self, ln):
        self.clLog.appendPlainText(ln)

    def _cl_send(self):
        text = self.clInput.text()
        if self.cluster.send_line(text):
            self.clLog.appendPlainText('> ' + text)
            self.clInput.clear()
        else:
            self.clStatus.setText(T('Nicht verbunden'))

    def _cl_spot(self, sp):
        self.spots.add(sp)
        self.clStatus.setText(T(f'{len(self.spots)} Spots, letzter: {sp["call"]} auf {sp["freq"] / 1000:.1f} kHz'))
        self._cl_push()

    def _cl_prune(self, _v=None):
        if self.spots.prune(self.clLifetime.value() * 60):
            self._cl_push()

    def _cl_clear(self):
        self.spots.clear()
        self._cl_push()
        self.clStatus.setText(T('Spots gelöscht'))

    def _cl_push(self, _v=None):
        self.scope_view.set_spots(self.spots.items() if self.clSpotsCheck.isChecked() else [])

    def _scope_tune(self, freq):
        if not self.scopeClickTune.isChecked():
            return
        idx = self.fr if self.fr in (0, 1) else None
        if idx is None or self.kns.state != 'ready':
            return
        self.set_vfo_freq(idx, int(round(freq / 10.0)) * 10)

    # ------------------------------------------------------------------
    # Tastaturkürzel für Buttons (Rechtsklick auf den Button)
    # ------------------------------------------------------------------
    def _setup_button_keys(self):
        self.key_buttons = {}     # objectName -> Button
        self.key_tips = {}        # objectName -> ursprünglicher Tooltip
        self.key_shortcuts = {}   # objectName -> QShortcut
        self.button_keys = {}     # objectName -> 'Ctrl+1'
        for b in self.findChildren(QAbstractButton):
            name = b.objectName()
            if name and isinstance(b, (QPushButton, QCheckBox)) and name not in self.key_buttons:
                self.key_buttons[name] = b
                self.key_tips[name] = b.toolTip()
                b.installEventFilter(self)
        try:
            saved = json.loads(self.settings.value('button_keys', '{}'))
        except (ValueError, TypeError):
            saved = {}
        for name, seq in saved.items():
            if name in self.key_buttons and seq:
                self._apply_button_key(name, seq)

    def _button_label(self, name):
        b = self.key_buttons[name]
        txt = b.text().replace('&', '').strip() or name
        return f'{txt} ({name})'

    def _apply_button_key(self, name, seq):
        old = self.key_shortcuts.pop(name, None)
        if old is not None:
            old.setEnabled(False)
            old.deleteLater()
        b = self.key_buttons[name]
        tip = self.key_tips.get(name, '')
        if not seq:
            self.button_keys.pop(name, None)
            b.setToolTip(tip)
            return
        sc = QShortcut(QKeySequence(seq), self)
        sc.setContext(Qt.ApplicationShortcut)
        sc.activated.connect(partial(self._fire_button, name))
        self.key_shortcuts[name] = sc
        self.button_keys[name] = seq
        b.setToolTip((tip + '  ' if tip else '') + f'[{seq}]')

    def _fire_button(self, name):
        b = self.key_buttons.get(name)
        if b is None or not b.isEnabled() or not b.isVisible():
            return
        b.click()

    def _check_key_allowed(self, seq):
        """None = ok, sonst Fehlertext."""
        ks = QKeySequence(seq)
        if ks.isEmpty() or ks.count() != 1:
            return 'Bitte genau eine Tastenkombination eingeben.'
        code = ks[0]
        key = int(code) & 0x01FFFFFF
        mods = int(code) & ~0x01FFFFFF
        is_fkey = Qt.Key_F1 <= key <= Qt.Key_F35
        if not is_fkey and not (mods & (int(Qt.ControlModifier) | int(Qt.AltModifier))):
            return ('Ohne Strg oder Alt würde die Taste beim Tippen in Textfeldern stören. '
                    'Bitte Strg/Alt dazunehmen oder eine F-Taste verwenden.')
        if key in (Qt.Key_Up, Qt.Key_Down):
            return 'Pfeil hoch/runter ist für die Tastatur-Abstimmung reserviert.'
        return None

    def _button_key_menu(self, btn, pos):
        name = btn.objectName()
        menu_ = QMenu(self)
        cur = self.button_keys.get(name)
        menu_.addAction(f'Tastaturkürzel festlegen …' + (f'  (aktuell {cur})' if cur else '')
                        ).triggered.connect(partial(self._ask_button_key, name))
        if cur:
            menu_.addAction('Tastaturkürzel entfernen').triggered.connect(
                partial(self._set_button_key, name, ''))
        menu_.exec_(pos)

    def _ask_button_key(self, name):
        dlg = QDialog(self)
        dlg.setWindowTitle('Tastaturkürzel')
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(T(f'Tastenkombination für „{self._button_label(name)}“:\n'
                               'Feld anklicken und die Taste(n) drücken.')))
        edit = QKeySequenceEdit(QKeySequence(self.button_keys.get(name, '')))
        try:
            edit.setMaximumSequenceLength(1)
        except AttributeError:
            pass
        lay.addWidget(edit)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        self._key_dialog = dlg
        if dlg.exec_() != QDialog.Accepted:
            return
        seq = edit.keySequence().toString(QKeySequence.PortableText)
        self._set_button_key(name, seq)

    def _set_button_key(self, name, seq):
        if seq:
            err = self._check_key_allowed(seq)
            if err:
                QMessageBox.warning(self, 'Tastaturkürzel', err)
                return
            for other, s in self.button_keys.items():
                if other != name and s == seq:
                    if QMessageBox.question(
                            self, 'Tastaturkürzel',
                            f'{seq} ist schon „{self._button_label(other)}“ zugeordnet.\n'
                            'Dort entfernen und hier verwenden?',
                            QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                        return
                    self._apply_button_key(other, '')
                    break
        self._apply_button_key(name, seq)
        self.log(f'Tastaturkürzel {seq or "entfernt"}: {self._button_label(name)}')

    def clear_all_button_keys(self):
        for name in list(self.button_keys):
            self._apply_button_key(name, '')

    # ------------------------------------------------------------------
    # Menü-Sicherung (EX-Befehl): lesen -> Datei -> prüfen -> schreiben
    # ------------------------------------------------------------------
    def _setup_menu_backup(self):
        self.menu_job = None
        self.eq_job = None
        self.eq_ctx = {}
        self.restore_eq = {}
        self.menu_written = {}
        self.menu_writes = []
        self.menu_watchdog = QTimer(self)
        self.menu_watchdog.setSingleShot(True)
        self.menu_watchdog.setInterval(1500)
        self.menu_watchdog.timeout.connect(self._menu_timeout)
        self.menu_write_timer = QTimer(self)
        self.menu_write_timer.setInterval(100)
        self.menu_write_timer.timeout.connect(self._menu_write_step)
        self.menuBackupBtn.clicked.connect(self.menu_backup)
        self.menuRestoreBtn.clicked.connect(self.menu_restore)

    def _menu_can_start(self):
        if self.menu_job is not None:
            QMessageBox.information(self, 'Menü-Sicherung', 'Es läuft bereits ein Vorgang.')
            return False
        if self.kns.state != 'ready' or self.power_state != 1:
            QMessageBox.warning(self, 'Menü-Sicherung',
                                'Das Gerät muss verbunden und eingeschaltet sein.')
            return False
        if self.tx_active or self.ptt_btn.isChecked():
            QMessageBox.warning(self, 'Menü-Sicherung', 'Während des Sendens nicht möglich.')
            return False
        return True

    def _menu_status(self, text, pct=None):
        self.menuStatus.setText(T(text))
        if pct is not None:
            self.menuProgress.setValue(int(pct))

    def _menu_busy_ui(self, busy):
        self._dd_apply()          # Scope-Daten während Menü-/EQ-Vorgängen pausieren
        self.menuBackupBtn.setEnabled(not busy)
        self.menuRestoreBtn.setEnabled(not busy)

    # -- Lesen ---------------------------------------------------------
    def _menu_read(self, items, done):
        """Liest die Menüpunkte einzeln (Antwort abwarten); done(values, failed)."""
        self.menu_job = {'queue': deque(items), 'cur': None, 'values': {},
                         'failed': [], 'total': len(items), 'done': done,
                         'miss': 0}
        self._menu_busy_ui(True)
        self._menu_next()

    def _menu_next(self):
        job = self.menu_job
        if job is None:
            return
        if job['miss'] >= 5:
            self._menu_abort('Das Gerät antwortet nicht auf EX-Abfragen')
            return
        if not job['queue']:
            self.menu_watchdog.stop()
            self.menu_job = None
            self._menu_busy_ui(False)
            job['done'](job['values'], job['failed'])
            return
        item = job['queue'].popleft()
        job['cur'] = item
        done = job['total'] - len(job['queue']) - 1
        self.menuProgress.setValue(int(100 * done / max(1, job['total'])))
        self.kns.send(self.menu_mod.read_cmd(item), quiet=True)
        self.menu_watchdog.start()

    def _menu_answer(self, m):
        job = self.menu_job
        r = self.menu_mod.parse_answer(m)
        if job is None or job.get('cur') is None or r is None:
            return
        key, val = r
        if key != job['cur'].key:
            return
        self.menu_watchdog.stop()
        job['values'][key] = val
        job['miss'] = 0
        job['cur'] = None
        self._menu_next()

    def _menu_short_reply(self, m):
        """'?;' o. ä. während einer Abfrage: Punkt als nicht lesbar vermerken."""
        ej = self.eq_job
        if ej is not None and ej['wait'] is not None:
            ej['wait'] = None
            self.menu_watchdog.stop()
            self._eq_advance(None)
            return True
        job = self.menu_job
        if job is None or job.get('cur') is None:
            return False
        self.menu_watchdog.stop()
        job['failed'].append(job['cur'])
        job['cur'] = None
        self._menu_next()
        return True

    def _menu_timeout(self):
        if self.eq_job is not None:
            self._eq_timeout()
            return
        job = self.menu_job
        if job is None or job.get('cur') is None:
            return
        job['failed'].append(job['cur'])
        job['miss'] += 1
        job['cur'] = None
        self._menu_next()

    def _menu_abort(self, reason):
        if (self.menu_job is None and self.eq_job is None
                and not self.menu_write_timer.isActive()):
            return
        self._eq_abort_restore()
        self.menu_job = None
        self.menu_watchdog.stop()
        self.menu_write_timer.stop()
        self.menu_writes = []
        self._menu_busy_ui(False)
        self._menu_status(f'Abgebrochen: {reason}', 0)
        self.log(f'Menü-Vorgang abgebrochen: {reason}')

    # -- Sichern -------------------------------------------------------
    def menu_backup(self):
        if not self._menu_can_start():
            return
        default = f"{'TS590' if self.is590 else 'TS890S'}_Menue_{datetime.now():%Y%m%d_%H%M}.txt"
        path, _ = QFileDialog.getSaveFileName(
            self, 'Menü sichern', default, 'Textdatei (*.txt);;Alle Dateien (*)')
        if not path:
            return
        self._menu_status('Lese Menü vom Gerät …', 0)
        self.log('Menü-Sicherung gestartet')
        self._menu_read(list(self.menu_mod.ITEMS), partial(self._menu_backup_done, path))

    def _menu_backup_done(self, path, values, failed):
        fw = values.pop(self.menu_mod.FIRMWARE_KEY, None)
        text = self.menu_mod.format_backup(values, firmware=fw)
        msg = f'{len(values)} Menüpunkte gesichert: {path}'
        names = ', '.join(i.key for i in failed if i.key != self.menu_mod.FIRMWARE_KEY)
        if names:
            msg += f'\nNicht lesbar: {names}'
        if not self.menuEqCheck.isChecked():
            self._menu_write_file(path, text, msg)
            return
        pre = self._eq_precond()
        if pre:
            self._menu_write_file(path, text, msg + '\nEqualizer nicht gesichert: ' + pre)
            return
        self._menu_status('Lese Equalizer aller Betriebsarten …', 0)
        self._eq_run(self._eq_script_read(), partial(self._eq_backup_done, path, text, msg))

    def _eq_backup_done(self, path, text, msg, result):
        if result is None:
            self._menu_write_file(path, text, msg + '\nEqualizer konnte nicht gelesen werden.')
            return
        text += self.eq_mod.format_section(result, self._eq_names())
        n_modes = len({k.split('.')[2] for k in result})
        self._menu_write_file(path, text, msg + f'\nEqualizer: {len(result)} Werte aus {n_modes} Betriebsarten.')

    def _menu_write_file(self, path, text, msg):
        try:
            with open(path, 'w', encoding='utf-8', newline='\n') as f:
                f.write(text)
        except OSError as exc:
            self._menu_status(f'Datei nicht schreibbar: {exc}', 0)
            QMessageBox.critical(self, 'Menü-Sicherung', f'Datei nicht schreibbar:\n{exc}')
            return
        self._menu_status(msg, 100)
        self.log(msg.replace('\n', ' | '))

    # -- Equalizer (EQR/EQT/UR/UT) ---------------------------------------
    def _eq_precond(self):
        if self.fr not in (0, 1) or self.ft != self.fr:
            return ('Dafür muss das Gerät im VFO-Simplex-Betrieb sein '
                    '(kein Split, kein Speicherkanal).')
        return None

    def _eq_script_read(self):
        """Generator: liefert Aktionen ('send', cmd, ms) / ('read', cmd, prefix);
        bekommt die Antwort (oder None) zurück; Ergebnis = {key: wert}."""
        if self.is590:
            return (yield from self._eq_script_read590())
        ctx = self.eq_ctx = {'orig': None, 'pending': None, 'status': '', 'pct': 0}
        m = yield ('read', 'OM0;', 'OM0')
        if not m or len(m) < 5:
            return None
        ctx['orig'] = m[3]
        result = {}
        for i, (code, name) in enumerate(MODES):
            ctx['pct'] = 100 * i / len(MODES)
            ctx['status'] = f'Equalizer lesen: {name}'
            yield ('send', f'OM0{code};', 250)
            r = yield ('read', 'OM0;', 'OM0')
            if not r or r[3] != code:
                continue
            for side in ('RX', 'TX'):
                c = self.eq_mod.letter(side)
                on = yield ('read', f'EQ{c}0;', f'EQ{c}0')
                effm = yield ('read', f'EQ{c}1;', f'EQ{c}1')
                if not on or not effm or len(on) < 6 or len(effm) < 6:
                    continue
                e = effm[4]
                result[self.eq_mod.key(side, name, 'ON')] = on[4]
                result[self.eq_mod.key(side, name, 'EFFECT')] = e
                ctx['pending'] = (c, e)
                for u in range(3):
                    yield ('send', f'EQ{c}1{6 + u};', 150)
                    cur = yield ('read', f'U{c};', f'U{c}')
                    v = self.eq_mod.parse_curve_answer(cur or '', side)
                    if v:
                        result[self.eq_mod.key(side, name, f'USER{u + 1}')] = v
                yield ('send', f'EQ{c}1{e};', 150)
                ctx['pending'] = None
        yield ('send', f'OM0{ctx["orig"]};', 250)
        ctx['orig'] = None
        return result

    def _eq_names(self):
        if self.is590:
            return eq590.MODE_NAMES
        return [n for _c, n in MODES]

    def _eq_script_read590(self):
        ctx = self.eq_ctx = {'orig': None, 'pending': None, 'status': '', 'pct': 0}
        m = yield ('read', 'OM0;', 'OM0')
        if not m or len(m) < 4:
            return None
        ctx['orig'] = m[3]
        result = {}
        for i, (name, p2, code) in enumerate(eq590.GROUPS):
            ctx['pct'] = 100 * i / len(eq590.GROUPS)
            ctx['status'] = f'Equalizer lesen: {name}'
            yield ('send', f'OM0{code};', 450)
            for side in ('RX', 'TX'):
                t = eq590.tcode(side)
                a = yield ('read', f'EQ{t}{p2};', f'EQ{t}{p2}')
                if not a or len(a) < 6:
                    continue
                curve = a[4]
                result[eq590.key(side, name, 'CURVE')] = curve
                if curve == '7':
                    c = eq590.letter(side)
                    cur = yield ('read', f'U{c};', f'U{c}')
                    v = eq590.parse_curve_answer(cur or '', side)
                    if v:
                        result[eq590.key(side, name, 'USER')] = v
        yield ('send', f'OM0{ctx["orig"]};', 450)
        ctx['orig'] = None
        return result

    def _eq_script_write590(self, changes):
        ctx = self.eq_ctx = {'orig': None, 'pending': None, 'status': '', 'pct': 0}
        group = {n: (p2, code) for n, p2, code in eq590.GROUPS}
        todo = {}
        for row, _cur, new in changes:
            todo.setdefault((row.mode, row.side), {})[row.field] = new
        m = yield ('read', 'OM0;', 'OM0')
        if not m or len(m) < 4:
            return None
        ctx['orig'] = m[3]
        n = 0
        for (mode, side), fields in todo.items():
            n += 1
            ctx['pct'] = 100 * n / len(todo)
            ctx['status'] = f'Equalizer schreiben: {side} {mode}'
            p2, code = group[mode]
            t, c = eq590.tcode(side), eq590.letter(side)
            yield ('send', f'OM0{code};', 450)
            a = yield ('read', f'EQ{t}{p2};', f'EQ{t}{p2}')
            cur = a[4] if a and len(a) >= 6 else None
            ctx['pending'] = (t, p2, cur) if cur is not None else None
            if 'USER' in fields:
                yield ('send', f'EQ{t}{p2}7;', 250)
                yield ('send', eq590.curve_set_cmd(side, fields['USER']), 250)
            final = fields.get('CURVE', cur)
            if final is not None:
                yield ('send', f'EQ{t}{p2}{final};', 250)
            ctx['pending'] = None
        yield ('send', f'OM0{ctx["orig"]};', 450)
        ctx['orig'] = None
        return {'skipped': []}

    def _eq_script_write(self, changes):
        if self.is590:
            return (yield from self._eq_script_write590(changes))
        ctx = self.eq_ctx = {'orig': None, 'pending': None, 'status': '', 'pct': 0}
        code_of = {n: c for c, n in MODES}
        todo = {}
        for row, _cur, new in changes:
            todo.setdefault((row.mode, row.side), {})[row.field] = new
        m = yield ('read', 'OM0;', 'OM0')
        if not m or len(m) < 5:
            return None
        ctx['orig'] = m[3]
        skipped = []
        n = 0
        for (mode, side), fields in todo.items():
            n += 1
            ctx['pct'] = 100 * n / len(todo)
            ctx['status'] = f'Equalizer schreiben: {side} {mode}'
            yield ('send', f'OM0{code_of[mode]};', 250)
            r = yield ('read', 'OM0;', 'OM0')
            if not r or r[3] != code_of[mode]:
                skipped.append(f'{side} {mode}')
                continue
            c = self.eq_mod.letter(side)
            effm = yield ('read', f'EQ{c}1;', f'EQ{c}1')
            cur_e = effm[4] if effm and len(effm) >= 6 else None
            ctx['pending'] = (c, cur_e) if cur_e is not None else None
            for u in (1, 2, 3):
                v = fields.get(f'USER{u}')
                if v is not None:
                    yield ('send', f'EQ{c}1{5 + u};', 150)
                    yield ('send', self.eq_mod.curve_set_cmd(side, v), 200)
            if 'ON' in fields:
                yield ('send', f'EQ{c}0{fields["ON"]};', 150)
            final = fields.get('EFFECT', cur_e)
            if final is not None:
                yield ('send', f'EQ{c}1{final};', 150)
            ctx['pending'] = None
        yield ('send', f'OM0{ctx["orig"]};', 250)
        ctx['orig'] = None
        return {'skipped': skipped}

    def _eq_run(self, gen, done):
        self.eq_job = {'gen': gen, 'done': done, 'wait': None, 'miss': 0}
        self._menu_busy_ui(True)
        for d in self.docks:
            if d not in (self.dockConnection, self.dockMenu, self.dockLog, self.dockCluster):
                d.widget().setEnabled(False)
        self._eq_advance(None)

    def _eq_advance(self, value):
        job = self.eq_job
        if job is None:
            return
        try:
            act = job['gen'].send(value)
        except StopIteration as stop:
            self._eq_finish(job, stop.value)
            return
        st = self.eq_ctx.get('status')
        if st:
            self._menu_status(st, self.eq_ctx.get('pct', 0))
        if act[0] == 'send':
            self.kns.send(act[1], quiet=True)
            job['wait'] = None
            QTimer.singleShot(act[2], partial(self._eq_after_delay, job))
        else:
            job['wait'] = act[2]
            self.kns.send(act[1], quiet=True)
            self.menu_watchdog.start()

    def _eq_after_delay(self, job):
        if self.eq_job is job and self.kns.state == 'ready':
            self._eq_advance(None)

    def _eq_answer(self, m):
        job = self.eq_job
        if job is None or job['wait'] is None or not m.startswith(job['wait']):
            return
        job['wait'] = None
        job['miss'] = 0
        self.menu_watchdog.stop()
        self._eq_advance(m)

    def _eq_timeout(self):
        job = self.eq_job
        if job is None or job['wait'] is None:
            return
        job['wait'] = None
        job['miss'] += 1
        if job['miss'] >= 6:
            self._menu_abort('Das Gerät antwortet nicht auf Equalizer-Befehle')
            return
        self._eq_advance(None)

    def _eq_finish(self, job, result):
        self.eq_job = None
        self.menu_watchdog.stop()
        self._set_work_enabled(True)
        self._menu_busy_ui(False)
        job['done'](result)

    def _eq_abort_restore(self):
        """Bei Abbruch: Betriebsart und Effekt nach Möglichkeit zurückstellen."""
        job, ctx = self.eq_job, self.eq_ctx
        self.eq_job = None
        if job is None:
            return
        job['gen'].close()
        self._set_work_enabled(self.kns.state == 'ready')
        if self.kns.state == 'ready':
            if ctx.get('pending'):
                if self.is590:
                    t, p2, e = ctx['pending']
                    self.kns.send(f'EQ{t}{p2}{e};')
                else:
                    c, e = ctx['pending']
                    self.kns.send(f'EQ{c}1{e};')
            if ctx.get('orig'):
                self.kns.send(f'OM0{ctx["orig"]};')

    # -- Wiederherstellen ----------------------------------------------
    def menu_restore(self):
        if not self._menu_can_start():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, 'Menü-Datei laden', '', 'Textdatei (*.txt);;Alle Dateien (*)')
        if not path:
            return
        try:
            with open(path, encoding='utf-8-sig') as f:
                text = f.read()
        except (OSError, UnicodeDecodeError) as exc:
            QMessageBox.critical(self, 'Menü-Sicherung', f'Datei nicht lesbar:\n{exc}')
            return
        file_values, warnings = self.menu_mod.parse_backup(text)
        eq_values, eq_warn = self.eq_mod.parse_eq(text, self._eq_names())
        warnings += eq_warn
        self.restore_eq = eq_values if self.menuEqCheck.isChecked() else {}
        if warnings:
            shown = '\n'.join(warnings[:15])
            more = f'\n… und {len(warnings) - 15} weitere' if len(warnings) > 15 else ''
            if QMessageBox.warning(
                    self, 'Hinweise zur Datei',
                    f'In der Datei gibt es Probleme (diese Zeilen werden ignoriert):\n\n'
                    f'{shown}{more}\n\nTrotzdem fortfahren?',
                    QMessageBox.Yes | QMessageBox.Cancel) != QMessageBox.Yes:
                return
        if not file_values and not eq_values:
            QMessageBox.information(self, 'Menü-Sicherung', 'Die Datei enthält keine Menü- oder EQ-Werte.')
            return
        if not file_values:
            self._eq_restore_phase()
            return
        items = [self.menu_mod.BY_KEY[k] for k in file_values]
        self._menu_status('Lese aktuelles Menü zum Vergleich …', 0)
        self.log(f'Menü-Wiederherstellung: {len(file_values)} Werte aus {path}')
        self._menu_read(items, partial(self._menu_restore_compare, file_values))

    def _menu_restore_compare(self, file_values, current, failed):
        changes = self.menu_mod.diff(file_values, current)
        if not changes:
            self._menu_status('Menü: Das Gerät hat bereits genau diese Einstellungen.', 100)
            if self.restore_eq:
                self._eq_restore_phase()
            else:
                QMessageBox.information(self, 'Menü-Sicherung',
                                        'Keine Unterschiede zwischen Datei und Gerät.')
            return
        sel = self._menu_confirm_dialog(changes)
        if not sel:
            self._menu_status('Abgebrochen - nichts geschrieben.', 0)
            return
        self.menu_writes = [(it, new) for it, _cur, new in sel]
        self.menu_write_total = len(self.menu_writes)
        self.menu_write_errors = []
        self.menu_write_failed_cmds = 0
        self._menu_busy_ui(True)
        self.log(f'Schreibe {self.menu_write_total} Menüpunkte aufs Gerät')
        self.menu_write_timer.start()

    def _menu_confirm_dialog(self, changes, title='Menü auf das Gerät schreiben'):
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(820, 520)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(
            f'{len(changes)} Einstellungen unterscheiden sich vom Gerät. '
            'Nur angehakte Zeilen werden geschrieben.'))
        tbl = QTableWidget(len(changes), 5)
        tbl.setHorizontalHeaderLabels(['Schreiben', 'Menü', 'Name', 'Aktuell', 'Neu'])
        tbl.verticalHeader().setVisible(False)
        tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for r, (it, cur, new) in enumerate(changes):
            chk = QTableWidgetItem()
            on = it.key not in self.menu_mod.SKIP_BY_DEFAULT
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            chk.setCheckState(Qt.Checked if on else Qt.Unchecked)
            tbl.setItem(r, 0, chk)
            tbl.setItem(r, 1, QTableWidgetItem(it.key))
            tbl.setItem(r, 2, QTableWidgetItem(
                it.name + ('  (Kalibrierwert - gerätespezifisch!)'
                           if it.key in self.menu_mod.SKIP_BY_DEFAULT else '')))
            tbl.setItem(r, 3, QTableWidgetItem('(nicht lesbar)' if cur is None else cur))
            tbl.setItem(r, 4, QTableWidgetItem(new))
        tbl.resizeColumnsToContents()
        tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        lay.addWidget(tbl)
        row = QHBoxLayout()
        b_all, b_none = QPushButton(T('Alle')), QPushButton(T('Keine'))
        row.addWidget(b_all)
        row.addWidget(b_none)
        row.addStretch(1)
        lay.addLayout(row)

        def setall(state):
            for r in range(tbl.rowCount()):
                tbl.item(r, 0).setCheckState(state)
        b_all.clicked.connect(lambda: setall(Qt.Checked))
        b_none.clicked.connect(lambda: setall(Qt.Unchecked))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText('Auf Gerät schreiben')
        bb.button(QDialogButtonBox.Cancel).setText('Abbrechen')
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        self._menu_dialog = dlg
        if dlg.exec_() != QDialog.Accepted:
            return []
        return [changes[r] for r in range(tbl.rowCount())
                if tbl.item(r, 0).checkState() == Qt.Checked]

    def _menu_write_step(self):
        if self.kns.state != 'ready':
            self._menu_abort('Verbindung getrennt')
            return
        if not self.menu_writes:
            self.menu_write_timer.stop()
            self._menu_verify()
            return
        it, val = self.menu_writes.pop(0)
        self.menu_written = getattr(self, 'menu_written', {})
        self.menu_written[it.key] = val
        self.kns.send(self.menu_mod.set_cmd(it, val), quiet=True)
        done = self.menu_write_total - len(self.menu_writes)
        self._menu_status(f'Schreibe {done}/{self.menu_write_total}: {it.key} {it.name}',
                          50 * done / self.menu_write_total)

    def _menu_verify(self):
        written = dict(self.menu_written)
        self.menu_written = {}
        items = [self.menu_mod.BY_KEY[k] for k in written]
        self._menu_status('Prüfe geschriebene Werte durch Zurücklesen …', 50)
        self._menu_read(items, partial(self._menu_verify_done, written))

    def _menu_verify_done(self, written, readback, failed):
        bad = [(k, v, readback.get(k)) for k, v in written.items()
               if k in readback and readback[k].strip() != v.strip()]
        unread = [i.key for i in failed]
        ok = len(written) - len(bad) - len(unread)
        lines = [f'{len(written)} Werte geschrieben, {ok} bestätigt.']
        if bad:
            lines.append('Abweichend nach dem Schreiben (Gerät hat anderen Wert übernommen '
                         'oder abgelehnt):')
            lines += [f'  {k}: geschrieben {v}, Gerät meldet {r}' for k, v, r in bad[:20]]
        if unread:
            lines.append('Nicht zurücklesbar: ' + ', '.join(unread[:20]))
        text = '\n'.join(lines)
        self._menu_status(text, 100)
        self.log('Menü-Wiederherstellung: ' + text.replace('\n', ' | '))
        (QMessageBox.warning if (bad or unread) else QMessageBox.information)(
            self, 'Menü-Wiederherstellung', text)
        if self.restore_eq:
            self._eq_restore_phase()

    # -- Equalizer wiederherstellen -----------------------------------------
    def _eq_restore_phase(self):
        pre = self._eq_precond()
        if pre:
            self._menu_status('Equalizer nicht geladen: ' + pre, 0)
            QMessageBox.warning(self, 'Equalizer', 'Equalizer nicht geladen.\n' + pre)
            return
        self._menu_status('Lese aktuelle Equalizer-Einstellungen …', 0)
        self._eq_run(self._eq_script_read(), self._eq_restore_compare)

    def _eq_restore_compare(self, current):
        if current is None:
            self._menu_status('Equalizer konnte nicht gelesen werden.', 0)
            return
        names = self._eq_names()
        changes = self.eq_mod.diff(self.restore_eq, current, names)
        if not changes:
            self._menu_status('Equalizer: keine Unterschiede zum Gerät.', 100)
            QMessageBox.information(self, 'Equalizer', 'Keine Equalizer-Unterschiede zwischen Datei und Gerät.')
            return
        sel = self._menu_confirm_dialog(changes, 'Equalizer auf das Gerät schreiben')
        if not sel:
            self._menu_status('Equalizer: abgebrochen - nichts geschrieben.', 0)
            return
        self.log(f'Schreibe {len(sel)} Equalizer-Werte aufs Gerät')
        self._eq_run(self._eq_script_write(sel), partial(self._eq_write_done, sel))

    def _eq_write_done(self, sel, result):
        if result is None:
            self._menu_status('Equalizer: Schreiben fehlgeschlagen.', 0)
            return
        self._menu_status('Prüfe Equalizer durch Zurücklesen …', 50)
        self._eq_run(self._eq_script_read(), partial(self._eq_verify_done, sel, result))

    def _eq_verify_done(self, sel, result, readback):
        if readback is None:
            self._menu_status('Equalizer: Zurücklesen fehlgeschlagen.', 0)
            return
        bad = [(r.name, new, readback.get(r.key)) for r, _cur, new in sel
               if readback.get(r.key) != new]
        lines = [f'{len(sel)} Equalizer-Werte geschrieben, {len(sel) - len(bad)} bestätigt.']
        if result.get('skipped'):
            lines.append('Betriebsart nicht erreichbar: ' + ', '.join(result['skipped']))
        for name, new, got in bad[:15]:
            lines.append(f'  {name}: geschrieben {new}, Gerät meldet {got}')
        text = '\n'.join(lines)
        self._menu_status(text, 100)
        self.log('Equalizer-Wiederherstellung: ' + text.replace('\n', ' | '))
        (QMessageBox.warning if bad else QMessageBox.information)(self, 'Equalizer', text)

    # ------------------------------------------------------------------
    def closeEvent(self, event):
        if self.kns.state == 'ready':
            if self.tx_active or self.ptt_btn.isChecked():
                self.kns.send('RX;')
            if self._dd_sent:
                self.kns.send('DD00;')
            self.kns.sock.waitForBytesWritten(300)
        self._save_settings()
        self._cl_save()
        self.cluster.disconnect_from()
        self.kns.disconnect_from()
        event.accept()
        if getattr(self, '_restart_on_close', False):
            args = sys.argv[1:] if getattr(sys, 'frozen', False) else sys.argv
            QProcess.startDetached(sys.executable, args)


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    i18n.set_lang(QSettings('ts890_control', 'ts890_control').value('language', 'de'))
    i18n.install_qt_patches()
    try:
        win = MainWindow()
    except (FileNotFoundError, RuntimeError) as exc:
        QMessageBox.critical(None, 'TS-890S Control', str(exc))
        sys.exit(1)
    win.show()
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
