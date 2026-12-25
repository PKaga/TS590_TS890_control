# -*- coding: utf-8 -*-
"""
TS-590S/SG RX-/TX-Equalizer: Befehle, Dateiformat, Vergleich (ohne Qt).

Befehle (PC Control Command Reference Guide):
  EQ P1 P2       P1: 0 = TX-EQ, 1 = RX-EQ;  P2 = Betriebsart-Gruppe 0..7
                 (SSB, SSB-DATA, CW, FM, FM-DATA, AM, AM-DATA, FSK)
                 Antwort EQ P1 P2 P3, P3 = Kurve 0..7
                 (0 OFF, 1 HB1, 2 HB2, 3 FP, 4 BB1, 5 BB2, 6 C (TX) / FLAT (RX), 7 USER)
  UR / UT        Kurve USER der aktuellen Betriebsart (18 Bänder, 0..5100 Hz,
                 je 00..30; 00 = -24 dB, 06 = 0 dB, 30 = +6 dB)

Zeilen in der Sicherungsdatei:
  EQ.RX.SSB.CURVE = 7
  EQ.RX.SSB.USER  = 06 06 06 ... (18 Werte)
"""

import re

from ts890_i18n import T

BANDS_HZ = [300 * i for i in range(18)]
FIELDS = ('CURVE', 'USER')
# (Name, EQ-P2, Mode-Code der Oberfläche zum Umschalten)
GROUPS = [('SSB', 0, '2'), ('SSB-DATA', 1, 'D'), ('CW', 2, '3'), ('FM', 3, '4'),
          ('FM-DATA', 4, 'E'), ('AM', 5, '5'), ('AM-DATA', 6, 'F'), ('FSK', 7, '6')]
MODE_NAMES = [g[0] for g in GROUPS]
CURVES_RX = ['OFF', 'HB1', 'HB2', 'FP', 'BB1', 'BB2', 'FLAT', 'USER']
CURVES_TX = ['OFF', 'HB1', 'HB2', 'FP', 'BB1', 'BB2', 'C', 'USER']

_LINE = re.compile(r'^EQ\.(RX|TX)\.([A-Z0-9-]+)\.(CURVE|USER)\s*=\s*(.*?)\s*$')


def key(side, mode, field):
    return f'EQ.{side}.{mode}.{field}'


def letter(side):
    return 'R' if side == 'RX' else 'T'


def tcode(side):
    """EQ-P1: 0 = TX, 1 = RX."""
    return '1' if side == 'RX' else '0'


def parse_curve_answer(msg, side):
    pre = 'U' + letter(side)
    if not msg.startswith(pre) or not msg.endswith(';'):
        return None
    d = msg[2:-1]
    if len(d) != 36 or not d.isdigit():
        return None
    return ' '.join(d[i:i + 2] for i in range(0, 36, 2))


def curve_set_cmd(side, value):
    return 'U' + letter(side) + ''.join(value.split()) + ';'


def valid_value(field, value):
    if field == 'CURVE':
        return bool(re.fullmatch(r'[0-7]', value))
    parts = value.split()
    return (len(parts) == 18
            and all(re.fullmatch(r'\d\d', p) and 0 <= int(p) <= 30 for p in parts))


def normalize(field, value):
    return ' '.join(value.split()) if field == 'USER' else value.strip()


_HEADER = [
    'Gilt je Betriebsart. CURVE: 0=OFF, 1=HB1, 2=HB2, 3=FP, 4=BB1, 5=BB2,',
    '6=C (TX) / FLAT (RX), 7=USER. TX-EQ in CW und FSK bleibt am Gerät AUS.',
    'USER: 18 Werte für 0, 300, 600 ... 5100 Hz; 00=-24 dB, 06=0 dB, 30=+6 dB.',
]


def format_section(values, modes):
    out = ['', '# ===== Equalizer (RX / TX) ====='] + ['# ' + T(x) for x in _HEADER]
    for mode in modes:
        for side in ('RX', 'TX'):
            ks = [key(side, mode, f) for f in FIELDS]
            if not any(k in values for k in ks):
                continue
            out.append(f'# --- {side} {mode} ---')
            for f, k in zip(FIELDS, ks):
                if k in values:
                    out.append(f'{k} = {values[k]}')
    return '\n'.join(out) + '\n'


def parse_eq(text, modes):
    values, warnings = {}, []
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line.startswith('EQ.'):
            continue
        m = _LINE.match(line)
        if not m:
            warnings.append(f'Zeile {no}: EQ-Zeile nicht verständlich: {line[:50]}')
            continue
        side, mode, field, val = m.groups()
        val = normalize(field, val)
        if mode not in modes:
            warnings.append(f'Zeile {no}: unbekannte Betriebsart {mode}')
        elif not valid_value(field, val):
            warnings.append(f'Zeile {no}: {key(side, mode, field)}: Wert "{val}" ungültig')
        else:
            values[key(side, mode, field)] = val
    return values, warnings


class Row:
    def __init__(self, side, mode, field):
        self.side, self.mode, self.field = side, mode, field
        self.key = key(side, mode, field)
        self.name = f'{side}-EQ {mode}: ' + ('Kurve' if field == 'CURVE' else 'User-Kurve')


def diff(file_values, device_values, modes):
    out = []
    for mode in modes:
        for side in ('RX', 'TX'):
            for f in FIELDS:
                k = key(side, mode, f)
                if k not in file_values:
                    continue
                cur = device_values.get(k)
                if cur is None:
                    continue
                if cur != file_values[k]:
                    out.append((Row(side, mode, f), cur, file_values[k]))
    return out
