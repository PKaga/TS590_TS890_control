# -*- coding: utf-8 -*-
"""
DX-Cluster per Telnet: Verbindung, Spot-Erkennung und Spot-Speicher.

Der Cluster-Server fragt nach dem Rufzeichen ("login:" o. ä.). Alles, was man
in die Befehlszeile des Docks eingibt, wird unverändert mit CRLF gesendet -
auch Benutzername und Befehle wie "set/ve7cc" oder "sh/dx 10".
"""

import re
import time

try:
    from PyQt5.QtCore import QObject, QTimer, pyqtSignal
    from PyQt5.QtNetwork import QAbstractSocket, QTcpSocket
except ImportError:                       # ohne Qt: nur Parser/Speicher
    QObject = object
    pyqtSignal = None

# "DX de DL1ABC:     14025.0  K1XYZ        CW 20 dB 12 WPM            1015Z"
_RX_LIVE = re.compile(r'DX de\s+([^\s:]+):\s*(\d+(?:\.\d+)?)\s+(\S+)\s*(.*?)\s*(\d{4})Z?\s*(?:\S*)\s*$',
                      re.I)
# "sh/dx"-Ausgabe: "14025.0  K1XYZ  04-Dec-2026 1015Z  comment  <DL1ABC>"
_RX_SHOW = re.compile(r'^\s*(\d+(?:\.\d+)?)\s+(\S+)\s+\d{1,2}-[A-Za-z]{3}-\d{4}\s+(\d{4})Z\s*(.*?)\s*(?:<([^>]+)>)?\s*$')


def parse_spot(line):
    """Zeile -> dict(spotter, freq (Hz), call, comment, time) oder None."""
    m = _RX_LIVE.search(line)
    if m:
        spotter, f, call, comment, t = m.groups()
    else:
        m = _RX_SHOW.match(line)
        if not m:
            return None
        f, call, t, comment, spotter = m.groups()
        spotter = spotter or '?'
    try:
        hz = int(round(float(f) * 1000))
    except ValueError:
        return None
    if not 100_000 <= hz <= 3_000_000_000:       # 100 kHz ... 3 GHz
        return None
    return {'spotter': spotter, 'freq': hz, 'call': call.upper(),
            'comment': comment.strip(), 'time': t}


class SpotStore:
    """Aktuelle Spots; je Rufzeichen und 5-kHz-Raster ein Eintrag (neuester gewinnt)."""

    def __init__(self, maxn=500):
        self.maxn = maxn
        self._d = {}

    def add(self, spot, now=None):
        now = time.time() if now is None else now
        self._d[(spot['call'], spot['freq'] // 5000)] = (spot['freq'], spot['call'], now)
        if len(self._d) > self.maxn:
            oldest = min(self._d, key=lambda k: self._d[k][2])
            del self._d[oldest]

    def prune(self, lifetime_s, now=None):
        now = time.time() if now is None else now
        old = [k for k, v in self._d.items() if now - v[2] > lifetime_s]
        for k in old:
            del self._d[k]
        return bool(old)

    def clear(self):
        self._d.clear()

    def items(self):
        """Liste (freq_hz, call), nach Frequenz sortiert."""
        return sorted((f, c) for f, c, _t in self._d.values())

    def __len__(self):
        return len(self._d)


IAC, DONT, DO, WONT, WILL, SB, SE = 255, 254, 253, 252, 251, 250, 240


def strip_telnet(data, state):
    """Entfernt Telnet-Steuerfolgen. state: bytearray-Rest vom letzten Aufruf.
    Rückgabe (Text-Bytes, Antwort-Bytes, neuer Rest)."""
    buf = bytes(state) + bytes(data)
    out, reply = bytearray(), bytearray()
    i = 0
    while i < len(buf):
        b = buf[i]
        if b != IAC:
            out.append(b)
            i += 1
            continue
        if i + 1 >= len(buf):
            break
        c = buf[i + 1]
        if c == IAC:
            out.append(255)
            i += 2
        elif c in (DO, DONT, WILL, WONT):
            if i + 2 >= len(buf):
                break
            opt = buf[i + 2]
            if c == DO:
                reply += bytes((IAC, WONT, opt))
            elif c == WILL:
                reply += bytes((IAC, DONT, opt))
            i += 3
        elif c == SB:
            j = buf.find(bytes((IAC, SE)), i + 2)
            if j < 0:
                break
            i = j + 2
        else:
            i += 2
    return bytes(out), bytes(reply), bytearray(buf[i:])


if pyqtSignal is not None:
    class ClusterClient(QObject):
        line = pyqtSignal(str)             # angezeigter Text (Zeile oder Prompt)
        spot = pyqtSignal(dict)
        state = pyqtSignal(str)            # 'idle' | 'connecting' | 'connected'
        info = pyqtSignal(str)

        def __init__(self, parent=None):
            super().__init__(parent)
            self.sock = None
            self.st = 'idle'
            self._raw = bytearray()
            self._txt = ''
            self._flush = QTimer(self)
            self._flush.setSingleShot(True)
            self._flush.setInterval(400)
            self._flush.timeout.connect(self._flush_partial)
            self.login_call = ''
            self._call_sent = False

        def _set(self, s):
            self.st = s
            self.state.emit(s)

        def connect_to(self, host, port):
            if self.st != 'idle':
                return
            self._raw.clear()
            self._txt = ''
            self._call_sent = False
            s = QTcpSocket(self)
            s.connected.connect(self._on_connected)
            s.readyRead.connect(self._on_read)
            s.disconnected.connect(self._on_disc)
            s.errorOccurred.connect(self._on_err)
            self.sock = s
            self._set('connecting')
            self.info.emit(f'Verbinde mit {host}:{port} …')
            s.connectToHost(host, int(port))

        def disconnect_from(self):
            if self.sock is not None:
                self.sock.abort()
                self._close('Getrennt')

        def _close(self, why):
            s, self.sock = self.sock, None
            if s is not None:
                s.deleteLater()
            if self.st != 'idle':
                self._set('idle')
                self.info.emit(why)

        def _on_connected(self):
            self._set('connected')
            self.info.emit('Verbunden')

        def _on_disc(self):
            self._close('Verbindung vom Server beendet')

        def _on_err(self, _e):
            if self.sock is not None and self.st != 'idle':
                msg = self.sock.errorString()
                self.sock.abort()
                self._close(msg)

        def send_line(self, text):
            if self.sock is None or self.st != 'connected':
                return False
            self.sock.write(text.encode('latin-1', 'replace') + b'\r\n')
            return True

        def _on_read(self):
            if self.sock is None:
                return
            txt, reply, self._raw = strip_telnet(self.sock.readAll().data(), self._raw)
            if reply:
                self.sock.write(reply)
            self._txt += txt.decode('latin-1', 'replace').replace('\x00', '').replace('\x07', '')
            while True:
                m = re.search(r'\r\n|\n|\r', self._txt)
                if not m:
                    break
                ln, self._txt = self._txt[:m.start()], self._txt[m.end():]
                self._emit(ln)
            if self._txt:
                self._flush.start()            # Prompt ohne Zeilenende anzeigen

        _RX_PROMPT = re.compile(r'(login|call(sign)?|user(name)?|name)\b[^\n]{0,30}[:>?]\s*$', re.I)

        def _auto_login(self, text):
            """Beim ersten Login-Prompt das gespeicherte Rufzeichen senden."""
            if (self.login_call and not self._call_sent and self.st == 'connected'
                    and self._RX_PROMPT.search(text) and not parse_spot(text)):
                self._call_sent = True
                if self.send_line(self.login_call):
                    self.line.emit('> ' + self.login_call)

        def _emit(self, ln):
            if not ln.strip():
                return
            self.line.emit(ln)
            self._auto_login(ln)
            sp = parse_spot(ln)
            if sp:
                self.spot.emit(sp)

        def _flush_partial(self):
            if self._txt.strip():
                self.line.emit(self._txt)
                self._auto_login(self._txt)
            self._txt = ''
