# -*- coding: utf-8 -*-
"""
TS-890S Menü-Sicherung: Menüpunkte, Dateiformat und EX-Kommandos.

Die Tabelle stammt aus dem Kenwood "PC Control Command Reference Guide"
(Befehl EX, Seiten "EX Command Parameter Lists").  Dieses Modul enthält keine
Qt-Teile und ist deshalb getrennt testbar.

Dateiformat der Sicherung (reiner Text, mit jedem Editor bearbeitbar):

    # Kommentarzeilen beginnen mit '#'
    0-00-00 = 000

Links steht <Menütyp>-<Kategorie>-<Nr> (Menütyp 0 = Menu, 1 = Advanced Menu),
rechts der Wert P5 wie im Handbuch.  Zeilen löschen oder mit '#' auskommentieren
bedeutet: diese Einstellung beim Wiederherstellen nicht anfassen.
"""

import re
from datetime import datetime

from ts890_i18n import T
import ts890_i18n as _i18n

ONOFF = '000=Off, 001=On'


def _lvl(first_zero_off=True, top=20, shift=0):
    """Hinweis für Stufen: 000=Off, 001=1 ..."""
    return f'000=Off, 001=1, 002=2 ... bis {top:03d}={top}' if first_zero_off else \
        f'000=0, 001=1 ... bis {top:03d}={top}'


# (P1, P2, P3, Name, Art, Hinweis)
# Art: n3 = 3-stellige Zahl, n4 = 4-stellige Zahl, t10/t15 = Text (max. Länge),
#      ro = nur lesbar
_RAW = []


def _add(p1, p2, p3, name, hint='', kind='n3'):
    _RAW.append((p1, p2, p3, name, kind, hint))


_PF = 'PF-Funktions-ID, 4-stellig (Liste "PF Key Assignment" im Handbuch, z. B. 1000 = A/B)'

# ---------------------------------------------------------------- Menu 0-00
_add(0, 0, 0, 'Color Display Pattern', '000=Type 1, 001=Type 2, 002=Type 3')
_add(0, 0, 1, 'Function Key Style', '000=Type 1, 001=Type 2, 002=Type 3')
_add(0, 0, 2, 'Font Style (Frequency Display)', '000=Font 1 ... 004=Font 5')
_add(0, 0, 3, 'Screen Saver', '000=Off, 001=Type 1, 002=Type 2, 003=Type 3, 004=Display Off')
_add(0, 0, 4, 'Screen Saver Wait Time', '000=Preview (5 s), 001=5 min, 002=15 min, 003=30 min, 004=60 min')
_add(0, 0, 5, 'Screen Saver Message', 'Text, bis 10 Zeichen (alphanumerisch)', 't10')
_add(0, 0, 6, 'Power-on Message', 'Text, bis 15 Zeichen (alphanumerisch)', 't15')
_add(0, 0, 7, 'FM Mode S-Meter Sensitivity', '000=Normal, 001=High')
_add(0, 0, 8, 'Meter Response Speed (Analog)', '001=1, 002=2, 003=3, 004=4')
_add(0, 0, 9, 'Meter Display Pattern', '000=Digital, 001=Analog (White), 002=Analog (Black)')
_add(0, 0, 10, 'Meter Display Peak Hold', ONOFF)
_add(0, 0, 11, 'S-Meter Scale', '000=Type 1, 001=Type 2')
_add(0, 0, 12, 'TX Digital Meter', ONOFF)
_add(0, 0, 13, 'Long Press Duration of Panel Keys',
     '000=200 ms, 001=300 ms ... 005=700 ms, weiter in 100-ms-Schritten bis 2000 ms')
_add(0, 0, 14, 'Touchscreen Tuning', ONOFF)
for _i, _n in enumerate(['PF A', 'PF B', 'PF C', 'External PF 1', 'External PF 2',
                         'External PF 3', 'External PF 4', 'External PF 5',
                         'External PF 6', 'External PF 7', 'External PF 8',
                         'Microphone PF 1', 'Microphone PF 2', 'Microphone PF 3',
                         'Microphone PF 4', 'Microphone DOWN', 'Microphone UP']):
    _add(0, 0, 15 + _i, f'{_n}: Key Assignment', _PF, 'n4')
_add(0, 0, 32, 'Automatic Power Off', '000=Off, 001=60 min, 002=120 min, 003=180 min')

# ---------------------------------------------------------------- Menu 0-01
_add(0, 1, 0, 'Beep Volume', _lvl())
_add(0, 1, 1, 'Voice Message Volume (Play)', _lvl())
_add(0, 1, 2, 'Sidetone Volume', '000=Linked with Monitor Control, 001=Off, 002=1, 003=2 ... bis Stufe 20')
_add(0, 1, 3, 'Voice Guidance Volume', _lvl())
_add(0, 1, 4, 'Voice Guidance Speed', '001=1, 002=2, 003=3, 004=4')
_add(0, 1, 5, 'User Interface Language (Voice Guidance & Messages)', '000=English, 001=Japanese')
_add(0, 1, 6, 'Automatic Voice Guidance', ONOFF)

# ---------------------------------------------------------------- Menu 0-02
_add(0, 2, 0, 'FFT Scope Averaging (RTTY Decode)', '000=0, 001=1 ... bis 009=9')
_add(0, 2, 1, 'RX UOS', ONOFF)
_add(0, 2, 2, 'Newline Code', '000=CR+LF, 001=All')
_add(0, 2, 3, 'Diddle', '000=Off, 001=Blank Code, 002=Letters Code')
_add(0, 2, 4, 'TX UOS', ONOFF)
_add(0, 2, 5, 'Automatic Newline Insertion', ONOFF)
_add(0, 2, 6, 'FSK Spacing', '000=170 Hz, 001=200 Hz, 002=425 Hz, 003=850 Hz')
_add(0, 2, 7, 'FSK Keying Polarity', ONOFF)
_add(0, 2, 8, 'FSK Tone Frequency', '000=1275 Hz, 001=2125 Hz')
_add(0, 2, 9, 'RTTY Tuning Scope', '000=FFT Scope, 001=X-Y Scope')
_add(0, 2, 10, 'FFT Scope Averaging (PSK Decode)', '000=0, 001=1 ... bis 009=9')
_add(0, 2, 11, 'PSK AFC Tuning Range', '000=±8 Hz, 001=±15 Hz')
_add(0, 2, 12, 'PSK Tone Frequency', '000=1.0 kHz, 001=1.5 kHz, 002=2.0 kHz')
_add(0, 2, 13, 'PSK Tuning Scope', '000=FFT Scope, 001=Vector Scope')
_add(0, 2, 14, 'CW/RTTY/PSK Log File Format', '000=html, 001=txt')
_add(0, 2, 15, 'CW/RTTY/PSK Time Stamp', '000=Off, 001=Time Stamp, 002=Stamp + Frequency')
_add(0, 2, 16, 'Clock (CW/RTTY/PSK Time Stamp)', '000=Local Clock, 001=Secondary Clock')
_add(0, 2, 17, 'Waterfall when Tuning (RTTY/PSK Audio Scope)', '000=Straight, 001=Follow')

# ---------------------------------------------------------------- Menu 0-03
_add(0, 3, 0, 'Frequency Rounding Off (Multi/Channel Control)', ONOFF)
_add(0, 3, 1, 'SSB Mode Frequency Step Size (Multi/Channel Control)',
     '000=0.5 kHz, 001=1 kHz, 002=2.5 kHz, 003=5 kHz, 004=10 kHz')
_add(0, 3, 2, 'CW/FSK/PSK Mode Frequency Step Size (Multi/Channel Control)',
     '000=0.5 kHz, 001=1 kHz, 002=2.5 kHz, 003=5 kHz, 004=10 kHz')
_FMAM = ('000=5 kHz, 001=6.25 kHz, 002=10 kHz, 003=12.5 kHz, 004=15 kHz, 005=20 kHz, '
         '006=25 kHz, 007=30 kHz, 008=50 kHz, 009=100 kHz')
_add(0, 3, 3, 'FM Mode Frequency Step Size (Multi/Channel Control)', _FMAM)
_add(0, 3, 4, 'AM Mode Frequency Step Size (Multi/Channel Control)', _FMAM)
_add(0, 3, 5, '9 kHz Step in AM Broadcast Band (Multi/Channel Control)', ONOFF)
_add(0, 3, 6, 'MHz Step', '000=100 kHz, 001=500 kHz, 002=1000 kHz')
_add(0, 3, 7, 'Tuning Control', '000=250 Step, 001=500 Step, 002=1000 Step')
_add(0, 3, 8, 'Tuning Speed Control', '001=Off, 002=2, 003=3 ... bis 010=10')
_add(0, 3, 9, 'Tuning Speed Control Sensitivity', '001=1, 002=2 ... bis 010=10')
_add(0, 3, 10, 'Lock Function', '000=Frequency Lock, 001=Tuning Control Lock')
_add(0, 3, 11, 'Number of Band Memories', '000=1, 001=3, 002=5')
_add(0, 3, 12, 'Split Frequency Offset by RIT/XIT Control',
     '000=Off, 001=TX Frequency Offset while RX, 002=RX Frequency Offset while TX, 003=Both')
_add(0, 3, 13, 'Band Direct Keys in Split Mode', '000=RX Band, 001=RX Band and Cancel Split Mode, 002=RX/TX Band')

# ---------------------------------------------------------------- Menu 0-04
_add(0, 4, 0, 'Number of Quick Memory Channels', '000=3 ch, 001=5 ch, 002=10 ch')
_add(0, 4, 1, 'Temporary Change (Memory Channel Configurations)', ONOFF)
_add(0, 4, 2, 'Program Slow Scan', ONOFF)
_add(0, 4, 3, 'Program Slow Scan Range', '000=100 Hz, 001=200 Hz, 002=300 Hz, 003=400 Hz, 004=500 Hz')
_add(0, 4, 4, 'Scan Hold', ONOFF)
_add(0, 4, 5, 'Scan Resume', '000=Time-operated, 001=Carrier-operated')

# ---------------------------------------------------------------- Menu 0-05
_add(0, 5, 0, 'Paddle Jack Configuration (Front)', '000=Key, 001=Paddle, 002=Paddle (Bug Key Mode)')
_add(0, 5, 1, 'Key Jack Configuration (Rear)', '000=Key, 001=Paddle, 002=Paddle (Bug Key Mode)')
_add(0, 5, 2, 'Electronic Keyer Squeeze Mode', '000=Mode A, 001=Mode B')
_add(0, 5, 3, 'Dot and Dash Reversed Keying', ONOFF)
_add(0, 5, 4, 'Paddle (Microphone Up/Down Keys)', ONOFF)
_add(0, 5, 5, 'CW BFO Sideband', '000=USB, 001=LSB')
_add(0, 5, 6, 'Automatic CW TX with Keying in SSB Mode', ONOFF)
_add(0, 5, 7, 'Carrier Frequency Offset', ONOFF)
_add(0, 5, 8, 'CW Keying Weight Ratio', '000=Automatic, 001=2.5, 002=2.6 ... in 0.1-Schritten bis 4.0')
_add(0, 5, 9, 'CW Keying Reversed Weight Ratio', ONOFF)
_add(0, 5, 10, 'Interrupt Keying', ONOFF)
_add(0, 5, 11, 'CW Message Entry', '000=Text String, 001=Paddle')
_add(0, 5, 12, 'Contest Number', '0001 ... 9999 (immer 4-stellig)', 'n4')
_add(0, 5, 13, 'Contest Number Format',
     '000=Off, 001=190 to ANO, 002=190 to ANT, 003=90 to NO, 004=90 to NT')
_add(0, 5, 14, 'Channel Number (Countup Message)', '000=Off, 001=Channel 1 ... 008=Channel 8')
_add(0, 5, 15, 'CW Rise Time', '000=1 ms, 001=2 ms, 002=4 ms, 003=6 ms')
_add(0, 5, 16, 'CW/Voice Message Retransmit Interval Time', '000=0 s, 001=1 s ... bis 060=60 s')

# ---------------------------------------------------------------- Menu 0-06
_add(0, 6, 0, 'Playback Time (Fulltime Recording)', '000=Last 10 s, 001=Last 20 s, 002=Last 30 s')
_add(0, 6, 1, 'Recording with Squelch', ONOFF)
_add(0, 6, 2, 'Time-out Timer', '000=Off, 001=3 min, 002=5 min, 003=10 min, 004=20 min, 005=30 min')
_add(0, 6, 3, 'TX Inhibit', ONOFF)
_add(0, 6, 4, 'Transmit Power Step Size', '000=1 W, 001=5 W')
_add(0, 6, 5, 'ID Beep', '000=Off, 001=1 min ... 005=5 min')
_add(0, 6, 6, 'TX Filter Low Cut (SSB/AM)', '000=10 Hz, 001=100 Hz, 002=200 Hz, 003=300 Hz, 004=400 Hz, 005=500 Hz')
_HC = '000=2500 Hz, 001=2600 Hz, 002=2700 Hz, 003=2800 Hz, 004=2900 Hz, 005=3000 Hz, 006=3500 Hz, 007=4000 Hz'
_add(0, 6, 7, 'TX Filter High Cut (SSB/AM)', _HC)
_add(0, 6, 8, 'TX Filter Low Cut (SSB-DATA/AM-DATA)',
     '000=10 Hz, 001=100 Hz, 002=200 Hz, 003=300 Hz, 004=400 Hz, 005=500 Hz')
_add(0, 6, 9, 'TX Filter High Cut (SSB-DATA/AM-DATA)', _HC)
_add(0, 6, 10, 'RX Filter Numbers', '000=2, 001=3')
_add(0, 6, 11, 'Filter Control in SSB Mode (High/Low and Shift/Width)', '000=High & Low Cut, 001=Shift & Width')
_add(0, 6, 12, 'Filter Control in SSB-DATA Mode (High/Low and Shift/Width)', '000=High & Low Cut, 001=Shift & Width')
_add(0, 6, 13, 'VOX Voice Delay (Microphone)', '000=Off, 001=Short, 002=Middle, 003=Long')
_add(0, 6, 14, 'VOX Voice Delay (Except Microphone)', '000=Off, 001=Short, 002=Middle, 003=Long')
_add(0, 6, 15, 'Delta Frequency Display', ONOFF)

# ---------------------------------------------------------------- Menu 0-07
_add(0, 7, 0, 'Baud Rate (COM Port)', '000=4800, 001=9600, 002=19200, 003=38400, 004=57600, 005=115200')
_add(0, 7, 1, 'Baud Rate (Virtual Standard COM)', '000=9600, 001=19200, 002=38400, 003=57600, 004=115200')
_add(0, 7, 2, 'Baud Rate (Virtual Enhanced COM)', '000=9600, 001=19200, 002=38400, 003=57600, 004=115200')
_add(0, 7, 3, 'Decoded Character Output', ONOFF)
_add(0, 7, 4, 'Quick Data Transfer', '000=Off, 001=1 (TX/RX), 002=1 (Sub RX), 003=2')
_add(0, 7, 5, 'Overwrite Location (Quick Data Transfer)', '000=VFO, 001=Quick Memory')
_add(0, 7, 6, 'USB: Audio Input Level', '000=0, 001=1 ... bis 100')
_add(0, 7, 7, 'ACC 2: Audio Input Level', '000=0, 001=1 ... bis 100')
_add(0, 7, 8, 'USB: Audio Output Level', '000=0, 001=1 ... bis 100')
_add(0, 7, 9, 'ACC 2: Audio Output Level', '000=0, 001=1 ... bis 100')
_add(0, 7, 10, 'TX Monitor Level (Rear Connectors)', '000=Linked, 001=0 ... (weitere Stufen laut Handbuch)')
_add(0, 7, 11, 'Audio Output Type (Rear Connectors)', '000=All, 001=Received Audio Only')

# ---------------------------------------------------------------- Menu 0-08
_add(0, 8, 0, 'Bandscope Display during TX', ONOFF)
_add(0, 8, 1, 'TX Audio Waveform Display', ONOFF)
_add(0, 8, 2, 'Bandscope Maximum Hold', '000=10 s, 001=Continuous')
_add(0, 8, 3, 'Waterfall when Tuning (Center Mode)', '000=Straight, 001=Follow')
_add(0, 8, 4, 'Waterfall Gradation Level', '001=1, 002=2 ... bis 010=10')
_add(0, 8, 5, 'Tuning Assist Line (SSB Mode)',
     '000=Off, 001=300 Hz, 002=400 Hz, 003=500 Hz, 004=600 Hz, 005=700 Hz, 006=800 Hz, '
     '007=1000 Hz, 008=1500 Hz, 009=2210 Hz')
_add(0, 8, 6, 'Frequency Scale (Center Mode)', '000=Relative Frequency, 001=Absolute Frequency')
_add(0, 8, 7, 'Automatic Correction Step (Touchscreen Tuning)', '000=100 Hz, 001=250 Hz, 002=500 Hz, 003=1000 Hz')

# ---------------------------------------------------------------- Menu 0-09
_add(0, 9, 0, 'Send Message by Function Keys (USB Keyboard)', ONOFF)
_add(0, 9, 1, 'Keyboard Language (USB Keyboard)',
     '000=Japanese, 001=English (US), 002=English (UK), 003=French, 004=French (Canadian), '
     '005=German, 006=Portuguese, 007=Portuguese (Brazilian), 008=Spanish, '
     '009=Spanish (Latin American), 010=Italian')
_add(0, 9, 2, 'Repeat Delay Time (USB Keyboard)', '001=1, 002=2, 003=3, 004=4')
_add(0, 9, 3, 'Repeat Speed (USB Keyboard)', '000=1, 001=2 ... bis 031=32')

# ------------------------------------------------------------ Advanced Menu 1
_EXT = '000=Automatic, 001=TX Power, 002=ALC, 003=Drain Voltage (Vd), 004=Compression Level (COMP), 005=Current (Id), 006=SWR'
_add(1, 0, 0, 'Indication Signal Type (External Meter 1)', _EXT)
_add(1, 0, 1, 'Indication Signal Type (External Meter 2)', _EXT)
_add(1, 0, 2, 'Output Level (External Meter 1)', '000=0 %, 001=1 % ... bis 100 %')
_add(1, 0, 3, 'Output Level (External Meter 2)', '000=0 %, 001=1 % ... bis 100 %')
_add(1, 0, 4, 'Reference Signal Source', '000=Internal, 001=External')
_add(1, 0, 5, 'Reference Oscillator Calibration (GERÄTESPEZIFISCH!)',
     '0000 ... 1000 entspricht -500 ... +500, 4-stellig', 'n4')
_add(1, 0, 6, 'TX Power Down with Transverter Enabled', ONOFF)
_add(1, 0, 7, 'TX Hold After Antenna Tuning', ONOFF)
_add(1, 0, 8, 'Antenna Tuner during RX', ONOFF)
_add(1, 0, 9, 'Antenna Tuner Operation per Band', ONOFF)
_add(1, 0, 10, 'Microphone Gain (FM Mode)', '000=0, 001=1 ... bis 100')
_add(1, 0, 11, 'PKS Polarity Reverse', ONOFF)
_add(1, 0, 12, 'TX Inhibit While Busy', ONOFF)
_add(1, 0, 13, 'CTCSS Unmute for Internal Speaker', '000=Mute, 001=Unmute')
_add(1, 0, 14, 'PSQ Logic State', '000=Low, 001=Open')
_add(1, 0, 15, 'PSQ Reverse Condition', '000=Off, 001=Busy, 002=Sql, 003=Send, 004=Busy-Send, 005=Sql-Send')
_add(1, 0, 16, 'PSQ/PKS Pin Assignment (COM Connector)', ONOFF)
_add(1, 0, 17, 'Virtual Standard COM Port - RTS',
     '000=Flow Control, 001=CW Keying, 002=RTTY Keying, 003=PTT, 004=DATA SEND')
_add(1, 0, 18, 'Virtual Standard COM Port - DTR',
     '000=Off, 001=CW Keying, 002=RTTY Keying, 003=PTT, 004=DATA SEND')
_add(1, 0, 19, 'Virtual Enhanced COM Port - RTS',
     '000=Off, 001=CW Keying, 002=RTTY Keying, 003=PTT, 004=DATA SEND')
_add(1, 0, 20, 'Virtual Enhanced COM Port - DTR',
     '000=Off, 001=CW Keying, 002=RTTY Keying, 003=PTT, 004=DATA SEND')
_add(1, 0, 21, 'External Display', ONOFF)
_add(1, 0, 22, 'Resolution (External Display)', '000=800x600, 001=848x480')
_add(1, 0, 27, 'Firmware Version', 'nur lesbar', 'ro')


class MenuItem:
    __slots__ = ('p1', 'p2', 'p3', 'name', 'kind', 'hint')

    def __init__(self, p1, p2, p3, name, kind, hint):
        self.p1, self.p2, self.p3 = p1, p2, p3
        self.name, self.kind, self.hint = name, kind, hint

    @property
    def key(self):
        return f'{self.p1}-{self.p2:02d}-{self.p3:02d}'

    @property
    def writable(self):
        return self.kind != 'ro'


ITEMS = [MenuItem(*r) for r in _RAW]
BY_KEY = {i.key: i for i in ITEMS}
FIRMWARE_KEY = '1-00-27'

# Beim Wiederherstellen standardmäßig NICHT angehakt (gerätespezifisch).
SKIP_BY_DEFAULT = {'1-00-05'}


# ------------------------------------------------------------- EX-Kommandos
def read_cmd(item):
    return f'EX{item.p1}{item.p2:02d}{item.p3:02d};'


def set_cmd(item, value):
    # EX P1 P2 P2 P3 P3 P4(=Leerzeichen: normale Einstellung) P5 ;
    return f'EX{item.p1}{item.p2:02d}{item.p3:02d} {value};'


_ANS = re.compile(r'^EX([01])(\d\d)(\d\d)(.)(.*);$', re.S)


def parse_answer(msg):
    """'EX00000 001;' -> ('0-00-00', '001'); None wenn kein EX-Antwortformat."""
    m = _ANS.match(msg)
    if not m:
        return None
    p1, p2, p3, _p4, p5 = m.groups()
    return f'{int(p1)}-{p2}-{p3}', p5.strip()


# ------------------------------------------------------------- Dateiformat
LINE = re.compile(r'^([01])-(\d{2})-(\d{2})\s*=\s*(.*?)\s*$')


_HEADER = [
    'Format:  <Menütyp>-<Kategorie>-<Nr> = <Wert>',
    '         Menütyp 0 = Menu, 1 = Advanced Menu. Wert = Parameter P5 laut',
    '         PC-Control-Handbuch (meist 3-stellig, PF-Tasten 4-stellig, Texte frei).',
    'Zeilen mit "#" werden ignoriert. Zum Weglassen einer Einstellung die',
    'Zeile löschen oder mit "#" auskommentieren.',
    'Beim Wiederherstellen werden nur Werte geschrieben, die vom Gerät abweichen,',
    'und Du bekommst vorher eine Liste zur Bestätigung.',
]


def format_backup(values, firmware=None, when=None):
    """Erzeugt den editierbaren Text. values: {key: P5-Text}."""
    when = when or datetime.now()
    out = [
        '# ' + T('TS-890S Menü-Sicherung'),
        f'# {T("Erstellt:")} {when:%Y-%m-%d %H:%M}',
        f'# Firmware: {firmware or T("unbekannt")}',
        '#',
    ] + ['# ' + T(x) if x else '' for x in _HEADER] + ['']
    last = None
    for it in ITEMS:
        if not it.writable:
            continue
        cat = (it.p1, it.p2)
        if cat != last:
            title = 'Advanced Menu' if it.p1 else f'Menu {it.p2:02d}'
            out += ['', f'# ===== {title} =====']
            last = cat
        out.append(f'# {it.name}  ({it.key})')
        if it.hint:
            out.append(f'#   {T("Werte:")} ' + (it.hint.replace(' bis ', ' to ') if _i18n.LANG == 'en' else it.hint))
        if it.key in values:
            out.append(f'{it.key} = {values[it.key]}')
        else:
            out.append(f'# {it.key} = ???   {T("(beim Sichern nicht lesbar)")}')
    return '\n'.join(out) + '\n'


def valid_value(item, value):
    """Formale Prüfung eines Wertes (nicht des Bereichs - das macht das Gerät)."""
    if item.kind == 'n3':
        return bool(re.fullmatch(r'\d{3}', value))
    if item.kind == 'n4':
        return bool(re.fullmatch(r'\d{4}', value))
    if item.kind == 't10':
        return len(value) <= 10
    if item.kind == 't15':
        return len(value) <= 15
    return False


def parse_backup(text):
    """Liest eine Sicherung. Rückgabe: (values, warnings)."""
    values, warnings = {}, []
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#') or line.startswith('EQ.'):
            continue
        m = LINE.match(line)
        if not m:
            warnings.append(f'Zeile {no}: nicht verständlich: {line[:50]}')
            continue
        key = f'{int(m.group(1))}-{m.group(2)}-{m.group(3)}'
        value = m.group(4)
        item = BY_KEY.get(key)
        if item is None or not item.writable:
            warnings.append(f'Zeile {no}: {key} ist kein beschreibbarer Menüpunkt')
        elif not valid_value(item, value):
            warnings.append(f'Zeile {no}: {key} ({item.name}): Wert "{value}" hat falsches Format')
        elif key in values:
            warnings.append(f'Zeile {no}: {key} kommt mehrfach vor - letzte Zeile gilt')
            values[key] = value
        else:
            values[key] = value
    return values, warnings


def diff(file_values, device_values):
    """Einträge, die in der Datei stehen und sich vom Gerät unterscheiden.
    Rückgabe: Liste (item, aktuell, neu) in Menü-Reihenfolge."""
    out = []
    for it in ITEMS:
        if not it.writable or it.key not in file_values:
            continue
        new = file_values[it.key].strip()
        cur = device_values.get(it.key)
        if cur is None or cur.strip() != new:
            out.append((it, cur, new))
    return out
