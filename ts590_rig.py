# -*- coding: utf-8 -*-
"""
TS-590S / TS-590SG: Verbindung und Befehlsübersetzung.

Der TS-590 hat kein eigenes LAN. Er wird per USB (virtueller COM-Port) oder
RS-232C mit dem PC verbunden und versteht den normalen Kenwood-CAT-Befehlssatz
("PC Control Command Reference Guide TS-590S/SG"). Die LAN-Fernsteuerung (KNS)
läuft beim TS-590 über das Programm ARHP-590 auf einem Host-PC mit
undokumentiertem Protokoll - diese Verbindung wird hier NICHT gesprochen.
Stattdessen gibt es zwei Wege:

  * seriell:           COM3 / /dev/ttyUSB0 usw. (Baudrate wie im Menü 61/62)
  * serielle TCP-Brücke: tcp://host:port  (z. B. ser2net, com2tcp, ESP-Brücke);
                       damit ist auch ein Zugriff über LAN möglich.

Die Oberfläche (ts890_control.py) spricht intern den Befehlsdialekt des
TS-890S. Dieses Modul übersetzt in beide Richtungen auf den TS-590-Dialekt
(Klasse Ts590Translator, ohne Qt und damit separat testbar) und enthält den
Qt-Client Ts590Client, der dieselbe Schnittstelle wie KnsClient hat.
"""

from collections import deque

# MD-Wert (TS-590) -> Mode-Code der Oberfläche (identisch zum TS-890S)
DATA_CAPABLE = ('1', '2', '4', '5')          # LSB, USB, FM, AM kennen DATA
_DATA_CODE = {'1': 'C', '2': 'D', '4': 'E', '5': 'F'}
_CODE_DATA = {v: k for k, v in _DATA_CODE.items()}
SCALE = 70.0 / 30.0                          # 0..30 Punkte -> 0..70 (GUI)


def code_of(md, da):
    """MD-Ziffer + DATA-Flag -> Mode-Code der Oberfläche."""
    md = str(md)
    if da and md in _DATA_CODE:
        return _DATA_CODE[md]
    return md


def split_code(code):
    """Mode-Code -> (MD-Ziffer, DATA 0/1) oder None (nicht am TS-590)."""
    if code in _CODE_DATA:
        return _CODE_DATA[code], 1
    if code in ('1', '2', '3', '4', '5', '6', '7', '9'):
        return code, 0
    return None


def _ch_parts(ch):
    return ch // 100, ch % 100


class Ts590Translator:
    """TS-890-Dialekt <-> TS-590-Dialekt. Zustand: kleine Caches."""

    def __init__(self):
        self.variant = None          # '590S' / '590SG'
        self.fa = self.fb = None
        self.fr = 0
        self.ft = 0
        self.last_vfo = 0
        self.md = None
        self.da = 0
        self.mode_of = [None, None]
        self.nb = 0
        self.nt = 0
        self.nw = 0
        self.tx = False
        self.eq_curve = 6            # zuletzt gewählte (nicht-AUS) TX-EQ-Kurve
        self._mr = {}

    # ------------------------------------------------------------------
    # GUI -> Funkgerät
    # ------------------------------------------------------------------
    def to_radio(self, cmd):
        """Ein Befehl im 890-Dialekt (mit ';') -> Liste von 590-Befehlen."""
        if not cmd.endswith(';') or len(cmd) < 3:
            return [cmd]
        c2, arg = cmd[:2], cmd[2:-1]
        fn = getattr(self, '_o_' + c2, None)
        if fn is None:
            return [cmd]             # unbekannt/nativ: unverändert
        try:
            return fn(arg, cmd)
        except (ValueError, IndexError):
            return [cmd]

    def _mode_cmds(self, code):
        sc = split_code(code)
        if sc is None:
            return []
        md, da = sc
        out = [f'MD{md};']
        if md in DATA_CAPABLE:
            out.append(f'DA{da};')
        out.append('MD;')
        return out

    # -- Frequenz / VFO
    def _o_TB(self, arg, cmd):
        if arg == '' or self.fr not in (0, 1):
            return []
        other = 1 - self.fr if arg == '1' else self.fr
        return [f'FT{other};']

    def _o_MV(self, arg, cmd):
        if arg == '':
            return ['FR;']
        if arg == '1':
            return ['FR2;']
        return [f'FR{self.last_vfo};']

    def _o_FR(self, arg, cmd):
        if arg == '':
            return ['FR;']
        n = 2 if arg == '3' else int(arg)
        if n in (0, 1):
            self.fr = self.last_vfo = n
        return [f'FR{n};']

    def _o_MN(self, arg, cmd):
        if arg == '':
            return ['MC;']
        h, r = _ch_parts(int(arg))
        return [f'MC{h}{r:02d};']

    def _o_OM(self, arg, cmd):
        if arg == '0':
            return ['MD;']
        if arg.startswith('0') and len(arg) == 2:
            return self._mode_cmds(arg[1])
        return []

    def _o_SF(self, arg, cmd):
        idx = int(arg[0])
        letter = 'AB'[idx]
        if len(arg) == 1:
            return [f'F{letter};']
        freq = int(arg[1:12])
        code = arg[12]
        out = [f'F{letter}{freq:011d};']
        if idx == self.fr:
            out += self._mode_cmds(code)
        return out

    def _o_RF(self, arg, cmd):
        return ['IF;'] if arg == '' else []

    def _o_BD(self, arg, cmd):
        return [f'BD{int(arg[1:]):02d};']

    def _o_EC(self, arg, cmd):
        if self.fa is None or self.fb is None:
            return []
        return [f'FA{self.fb:011d};', f'FB{self.fa:011d};', 'FA;', 'FB;']

    # -- Regler / Schalter
    def _o_AG(self, arg, cmd):
        return ['AG0;'] if arg == '' else [f'AG0{arg};']

    def _o_SQ(self, arg, cmd):
        return ['SQ0;'] if arg == '' else [f'SQ0{arg};']

    def _o_PA(self, arg, cmd):
        return ['PA;'] if arg == '' else [f'PA{arg}0;']

    def _o_RA(self, arg, cmd):
        return ['RA;'] if arg == '' else [f'RA{int(arg):02d};']

    def _o_NB(self, arg, cmd):
        if arg == '1':
            return ['NB;']
        if arg == '2':
            return []
        n, on = int(arg[0]), arg[1] == '1'
        if on:
            self.nb = n
            return [f'NB{n};']
        if self.nb == n:
            self.nb = 0
            return ['NB0;']
        return []

    def _o_NT(self, arg, cmd):
        if arg == '':
            return ['NT;']
        return [f'NT2{self.nw};'] if arg == '1' else ['NT00;']

    def _o_NW(self, arg, cmd):
        if arg == '':
            return []
        self.nw = int(arg) & 1
        return [f'NT2{self.nw};'] if self.nt == 2 else []

    def _o_BI(self, arg, cmd):
        return []

    def _o_LK(self, arg, cmd):
        return ['LK;'] if arg == '' else [f'LK{arg}0;']

    def _eq_mode(self):
        """EQ-Betriebsart (P2 des EQ-Befehls) aus MD/DA."""
        md = self.md
        if md is None:
            return None
        if md in ('1', '2'):
            return 1 if self.da else 0
        if md in ('3', '7'):
            return 2
        if md == '4':
            return 4 if self.da else 3
        if md == '5':
            return 6 if self.da else 5
        return 7

    def _o_EQ(self, arg, cmd):
        """890-Dialekt EQT0/EQT1 (TX-EQ ein/aus, Kurve) -> EQ0 m c am TS-590."""
        if not arg or arg[0] not in 'TR':
            return [cmd]                       # nativer 590-Befehl (z.B. Backup)
        m = self._eq_mode()
        if arg[0] == 'R' or m is None:
            return []
        rd = f'EQ0{m};'
        if arg in ('T0', 'T1'):
            return [rd]
        if arg.startswith('T0'):
            c = 0 if arg[2] == '0' else self.eq_curve
        elif arg.startswith('T1'):
            y = int(arg[2])
            c = y + 1 if y <= 5 else 7
            self.eq_curve = c
        else:
            return []
        return [f'EQ0{m}{c};', rd]

    def _o_PR(self, arg, cmd):
        if arg.startswith('1'):
            return []                          # Soft/Hard gibt es am TS-590 nicht
        if arg == '0':
            return ['PR;']
        return [f'PR{arg[1]};']

    def _o_FL(self, arg, cmd):
        if arg == '0':
            return ['FL;']
        if arg[0] == '0':
            return [f'FL{int(arg[1]) + 1};']
        return []

    def _o_RM(self, arg, cmd):
        return []                    # beim TS-590 gibt es nur Abfragen

    def _o_SM(self, arg, cmd):
        return ['SM0;'] + (['RM;'] if self.tx else [])

    def _o_KY(self, arg, cmd):
        if arg.startswith('2') and arg.endswith(' '):
            chunk = arg[1:-1][:24]
            return [f'KY {chunk.ljust(24)};']
        return [cmd]

    # -- Speicher
    def _o_MA(self, arg, cmd):
        kind = arg[0]
        if kind == '7':
            return ['RI;']
        if kind == '5':
            return []                # Löschen gibt es per CAT nicht
        if kind != '0':
            return []
        ch = int(arg[1:4])
        h, r = _ch_parts(ch)
        if len(arg) == 4:
            return [f'MR0{h}{r:02d};', f'MR1{h}{r:02d};']
        freq = int(arg[4:15])
        sc = split_code(arg[15])
        if sc is None:
            return []
        md, da = sc
        name = arg[1 + 3 + 11 + 1 + 21:][:8]
        return [f'MW0{h}{r:02d}{freq:011d}{md}{da}0' '00' '00' '000' '0' '0'
                '000000000' '00' '0' + name + ';']

    # ------------------------------------------------------------------
    # Funkgerät -> GUI
    # ------------------------------------------------------------------
    def from_radio(self, msg):
        """Eine Meldung des TS-590 -> (Liste für die GUI, Liste Befehle ans Gerät)."""
        if not msg.endswith(';') or len(msg) < 3:
            return [msg], []
        fn = getattr(self, '_i_' + msg[:2], None)
        if fn is None:
            return [msg], []
        try:
            return fn(msg)
        except (ValueError, IndexError):
            return [msg], []

    def _sf(self, vfo):
        f = self.fa if vfo == 0 else self.fb
        code = self.mode_of[vfo]
        if f is None or code is None:
            return []
        return [f'SF{vfo}{f:011d}{code};']

    def _i_FA(self, m):
        self.fa = int(m[2:13])
        return [m] + self._sf(0), []

    def _i_FB(self, m):
        self.fb = int(m[2:13])
        return [m] + self._sf(1), []

    def _i_FR(self, m):
        n = int(m[2])
        self.fr = n
        if n in (0, 1):
            self.last_vfo = n
        out = ['FR3;', 'MV1;'] if n == 2 else [m, 'MV0;']
        return out, ['MD;']

    def _i_FT(self, m):
        self.ft = int(m[2])
        return [m], []

    def _emit_mode(self):
        if self.md is None:
            return []
        code = code_of(self.md, self.da)
        out = [f'OM0{code};']
        if self.fr in (0, 1):
            self.mode_of[self.fr] = code
            out += self._sf(self.fr)
        return out

    def _i_MD(self, m):
        self.md = m[2]
        if self.md in DATA_CAPABLE:
            return [], ['DA;']
        self.da = 0
        return self._emit_mode(), []

    def _i_DA(self, m):
        self.da = int(m[2])
        if self.md in DATA_CAPABLE:
            return self._emit_mode(), []
        return [], []

    def _i_MC(self, m):
        ch = (100 if m[2] == '1' else 0) + int(m[3:5])
        return [f'MN{ch:03d};'], []

    def _i_AG(self, m):
        return [f'AG{m[3:6]};'], []

    def _i_SQ(self, m):
        return [f'SQ{m[3:6]};'], []

    def _i_RA(self, m):
        return [f'RA{int(m[2:4])};'], []

    def _i_NB(self, m):
        self.nb = int(m[2])
        return [f'NB1{int(self.nb == 1)};', f'NB2{int(self.nb == 2)};'], []

    def _i_NT(self, m):
        self.nt = int(m[2])
        out = [f'NT{int(self.nt != 0)};']
        if self.nt == 2:
            self.nw = int(m[3])
            out.append(f'NW{self.nw};')
        return out, []

    def _i_EQ(self, m):
        out = [m]                              # Original bleibt für das Menü-/EQ-Backup erhalten
        if m[2] == '0' and int(m[3]) == self._eq_mode():
            c = int(m[4])
            out.append(f'EQT0{0 if c == 0 else 1};')
            if c > 0:
                self.eq_curve = c
                out.append(f'EQT1{c - 1 if c <= 6 else 6};')
        return out, []

    def _i_PR(self, m):
        return [f'PR0{m[2]};'], []

    def _i_FL(self, m):
        return [f'FL0{int(m[2]) - 1};'], []

    def _i_SM(self, m):
        v = int(m[3:7])
        return [f'SM{min(70, round(v * SCALE)):04d};'], []

    def _i_RM(self, m):
        key = {'1': '2', '2': '3', '3': '1'}.get(m[2])
        if key is None:
            return [], []
        v = int(m[3:7])
        return [f'RM{key}{min(70, round(v * SCALE)):04d};'], []

    def _i_IF(self, m):
        if len(m) < 38:
            return [], []
        off = m[18:23]
        sign = '1' if off[0] == '-' else '0'
        val = int(off[1:5])
        out = [f'RT{m[23]};', f'XT{m[24]};', f'RF{sign}{val:04d};']
        if m[32] in '01':
            out.append(f'TB{m[32]};')
        return out, []

    def _i_TX(self, m):
        self.tx = True
        return [m], []

    def _i_RX(self, m):
        self.tx = False
        return [m], []

    def _i_ID(self, m):
        self.variant = '590SG' if m[2:5] == '023' else '590S'
        return [m], []

    def _i_RI(self, m):
        return [f'MA70{int(m[2:13]):011d};'], []

    def _i_MR(self, m):
        p1 = int(m[2])
        ch = int(m[3]) * 100 + int(m[4:6])
        slot = self._mr.setdefault(ch, {})
        slot[p1] = (m[6:17], m[17], m[18], m[41:-1].strip())
        if 0 not in slot or 1 not in slot:
            return [], []
        del self._mr[ch]
        f0, md0, da0, name = slot[0]
        f1, md1, da1, _n = slot[1]
        if int(f0) == 0:
            return [f'MA0{ch:03d}' + ' ' * 11 + '0' * 28 + ';'], []
        code = code_of(md0, da0 == '1')
        split = (f1, md1, da1) != (f0, md0, da0)
        txf = f1 if split else ' ' * 11
        body = (f'MA0{ch:03d}{f0}{code}' + '0' * 6 + txf + '00'
                + ('1' if split else '0') + '0' + name + ';')
        return [body], []


# --------------------------------------------------------------------------
# Qt-Client
# --------------------------------------------------------------------------
try:
    from PyQt5.QtCore import QObject, QTimer, pyqtSignal
    from PyQt5.QtNetwork import QAbstractSocket, QTcpSocket
    try:
        from PyQt5.QtSerialPort import QSerialPort, QSerialPortInfo
    except ImportError:                       # QtSerialPort fehlt
        QSerialPort = QSerialPortInfo = None
except ImportError:                           # ohne Qt: nur Übersetzer nutzbar
    QObject = object
    QTimer = pyqtSignal = None

BAUDS = [4800, 9600, 19200, 38400, 57600, 115200]


def serial_ports():
    """Namen der verfügbaren seriellen Ports."""
    if QSerialPortInfo is None:
        return []
    return [p.portName() for p in QSerialPortInfo.availablePorts()]


if pyqtSignal is not None:
    class Ts590Client(QObject):
        """Gleiche Schnittstelle wie KnsClient, aber seriell oder TCP-Brücke."""
        message = pyqtSignal(str)
        ready = pyqtSignal()
        closed = pyqtSignal(str)
        status = pyqtSignal(str)

        def __init__(self, parent=None):
            super().__init__(parent)
            self.state = 'idle'
            self.recent = deque(maxlen=4)
            self.tr = Ts590Translator()
            self.sock = None
            self._buf = bytearray()
            self._queue = deque()
            self._tries = 0
            self._qtimer = QTimer(self)
            self._qtimer.setInterval(25)
            self._qtimer.timeout.connect(self._pump)
            self._id_timer = QTimer(self)
            self._id_timer.setInterval(1000)
            self._id_timer.timeout.connect(self._id_tick)

        # -- Verbindung ---------------------------------------------------
        @staticmethod
        def parse_target(text):
            """'tcp://h:p' / 'h:p' -> ('tcp', h, p); sonst ('serial', name, None)."""
            t = text.strip()
            if t.lower().startswith('tcp://'):
                t = t[6:]
            elif ':' not in t or t.lower().startswith(('com', '/dev/')):
                return 'serial', t, None
            host, _, port = t.rpartition(':')
            if host and port.isdigit():
                return 'tcp', host, int(port)
            return 'serial', text.strip(), None

        def connect_to(self, target, baud=115200):
            if self.state != 'idle':
                return
            kind, a, b = self.parse_target(target)
            self._buf.clear()
            self._queue.clear()
            self.tr = Ts590Translator()
            self.state = 'connecting'
            if kind == 'serial':
                if QSerialPort is None:
                    self._fail('QtSerialPort ist nicht installiert')
                    return
                self.status.emit(f'Öffne {a} mit {baud} Baud …')
                sp = QSerialPort(a, self)
                sp.setBaudRate(int(baud))
                sp.setDataBits(QSerialPort.Data8)
                sp.setParity(QSerialPort.NoParity)
                sp.setStopBits(QSerialPort.OneStop)
                sp.setFlowControl(QSerialPort.NoFlowControl)
                sp.errorOccurred.connect(self._on_serial_error)
                sp.readyRead.connect(self._on_read)
                self.sock = sp
                if not sp.open(QSerialPort.ReadWrite):
                    self._fail(f'{a}: {sp.errorString()}')
                    return
                sp.setDataTerminalReady(True)
                sp.setRequestToSend(True)
                self._begin_handshake()
            else:
                self.status.emit(f'Verbinde mit {a}:{b} …')
                s = QTcpSocket(self)
                s.connected.connect(self._begin_handshake)
                s.readyRead.connect(self._on_read)
                s.disconnected.connect(self._on_disconnected)
                s.errorOccurred.connect(self._on_tcp_error)
                self.sock = s
                self._id_timer.start()           # Verbindungs-Zeitlimit
                self._tries = -8                 # bis zu 8 s für den Aufbau
                s.connectToHost(a, b)

        def disconnect_from(self):
            if self.state != 'idle':
                self._fail('Getrennt')

        def _begin_handshake(self):
            self._tries = 0
            self._write('ID;')
            if not self._id_timer.isActive():
                self._id_timer.start()

        def _id_tick(self):
            if self.state == 'ready':
                self._id_timer.stop()
                return
            self._tries += 1
            if self._tries < 0:
                return
            if self._tries >= 4:
                self._fail('Keine Antwort vom TS-590 - Gerät eingeschaltet? '
                           'Port, Baudrate (Menü 61/62) und Kabel prüfen')
                return
            self._write('ID;')

        def _fail(self, reason):
            self._id_timer.stop()
            self._qtimer.stop()
            self._queue.clear()
            was = self.state
            self.state = 'idle'
            s, self.sock = self.sock, None
            if s is not None:
                try:
                    if isinstance(s, QTcpSocket):
                        s.abort()
                    else:
                        s.close()
                except RuntimeError:
                    pass
                s.deleteLater()
            if was != 'idle':
                self.status.emit(reason)
                self.closed.emit(reason)

        def _on_disconnected(self):
            if self.state != 'idle':
                self._fail('Verbindung getrennt')

        def _on_tcp_error(self, _e):
            if self.state != 'idle' and self.sock is not None:
                self._fail(self.sock.errorString())

        def _on_serial_error(self, err):
            if self.state != 'idle' and err not in (0, QSerialPort.TimeoutError):
                self._fail(self.sock.errorString() if self.sock else 'Serieller Fehler')

        # -- Senden -------------------------------------------------------
        def _write(self, text):
            s = self.sock
            if s is None:
                return
            if isinstance(s, QTcpSocket) and s.state() != QAbstractSocket.ConnectedState:
                return
            s.write(text.encode('ascii', 'replace'))

        def _send_native(self, cmd):
            self._write(cmd)

        def _dispatch_out(self, cmd, quiet):
            for c in self.tr.to_radio(cmd):
                self._write(c)
                if c.startswith('PS1'):
                    QTimer.singleShot(2500, self._after_power_on)
            if not quiet:
                self.recent.append(cmd)

        def _after_power_on(self):
            if self.state == 'ready':
                self._write('AI2;')
                self._write('PS;')

        def send(self, cmd, quiet=False):
            if self.state != 'ready':
                return
            self._dispatch_out(cmd, quiet)

        def send_later(self, cmd):
            if self.state != 'ready':
                return
            self._queue.append(cmd)
            if not self._qtimer.isActive():
                self._qtimer.start()

        def _pump(self):
            if self._queue and self.state == 'ready':
                self._dispatch_out(self._queue.popleft(), False)
            else:
                self._qtimer.stop()

        # -- Empfangen ----------------------------------------------------
        def _on_read(self):
            if self.sock is None:
                return
            self._buf += bytes(self.sock.readAll())
            while True:
                idx = self._buf.find(b';')
                if idx < 0:
                    break
                msg = bytes(self._buf[:idx + 1]).decode('ascii', 'replace').strip()
                del self._buf[:idx + 1]
                if msg:
                    self._handle(msg)

        def _handle(self, m):
            if self.state in ('connecting',):
                if m.startswith('ID') and len(m) == 6:
                    self.tr.from_radio(m)
                    self.state = 'ready'
                    self._id_timer.stop()
                    self.status.emit('Verbunden (TS-%s)' % self.tr.variant)
                    self.ready.emit()
                return
            if self.state != 'ready':
                return
            to_gui, to_radio = self.tr.from_radio(m)
            for c in to_radio:
                self._write(c)
            for g in to_gui:
                self.message.emit(g)
else:                                         # pragma: no cover
    Ts590Client = None
