# -*- coding: utf-8 -*-
"""
TS-890S RX-/TX-Equalizer: Befehle, Dateiformat, Vergleich (ohne Qt).

Befehle (PC Control Command Reference Guide):
  EQR0 / EQT0   Equalizer aus/ein           (0/1)
  EQR1 / EQT1   gewählter Effekt            (0..8; 6,7,8 = User 1..3)
  UR / UT       Kurve des gewählten Effekts (18 Bänder, 0..5100 Hz, je 00..30;
                00 = +6 dB, 06 = 0 dB, 30 = -24 dB)
Die Einstellungen gelten pro Betriebsart; gesichert werden deshalb alle
Betriebsarten nacheinander.

Zeilen in der Sicherungsdatei:
  EQ.RX.LSB.ON     = 1
  EQ.RX.LSB.EFFECT = 6
  EQ.RX.LSB.USER1  = 06 06 06 ... (18 Werte)
"""

import re

from ts890_i18n import T

BANDS_HZ = [300 * i for i in range(18)]
FIELDS = ('ON', 'EFFECT', 'USER1', 'USER2', 'USER3')
EFFECTS_RX = ['High Boost 1', 'High Boost 2', 'Formant Pass', 'Bass Boost 1',
              'Bass Boost 2', 'Flat', 'User 1', 'User 2', 'User 3']
EFFECTS_TX = ['High Boost 1', 'High Boost 2', 'Formant Pass', 'Bass Boost 1',
              'Bass Boost 2', 'Conventional', 'User 1', 'User 2', 'User 3']

_LINE = re.compile(r'^EQ\.(RX|TX)\.([A-Z0-9-]+)\.(ON|EFFECT|USER[123])\s*=\s*(.*?)\s*$')


def key(side, mode, field):
    return f'EQ.{side}.{mode}.{field}'


def letter(side):
    return 'R' if side == 'RX' else 'T'


def parse_curve_answer(msg, side):
    """'UR' + 36 Ziffern + ';' -> '06 06 ...' (18 Werte) oder None."""
    pre = 'U' + letter(side)
    if not msg.startswith(pre) or not msg.endswith(';'):
        return None
    d = msg[2:-1]
    if len(d) != 36 or not d.isdigit():
        return None
    return ' '.join(d[i:i + 2] for i in range(0, 36, 2))


def curve_set_cmd(side, value):
    """'06 06 ...' -> 'UR060606...;'"""
    return 'U' + letter(side) + ''.join(value.split()) + ';'


def valid_value(field, value):
    if field == 'ON':
        return value in ('0', '1')
    if field == 'EFFECT':
        return bool(re.fullmatch(r'[0-8]', value))
    parts = value.split()
    return (len(parts) == 18
            and all(re.fullmatch(r'\d\d', p) and 0 <= int(p) <= 30 for p in parts))


def normalize(field, value):
    return ' '.join(value.split()) if field.startswith('USER') else value.strip()


_HEADER = [
    'Gilt je Betriebsart. ON: 0=Aus, 1=Ein. EFFECT: 0=High Boost 1, 1=High Boost 2,',
    '2=Formant Pass, 3=Bass Boost 1, 4=Bass Boost 2, 5=Flat (RX) / Conventional (TX),',
    '6=User 1, 7=User 2, 8=User 3.',
    'USER1..3: 18 Werte für 0, 300, 600 ... 5100 Hz; 00=+6 dB, 06=0 dB, 30=-24 dB.',
]


def format_section(values, modes):
    """modes: Liste der Betriebsart-Namen in Dateireihenfolge."""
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
    """Zeile für den Bestätigungsdialog (key/name wie ein Menüpunkt)."""
    def __init__(self, side, mode, field):
        self.side, self.mode, self.field = side, mode, field
        self.key = key(side, mode, field)
        self.name = f'{side}-EQ {mode}: ' + {
            'ON': 'Ein/Aus', 'EFFECT': 'Effekt'}.get(field, f'Kurve User {field[-1]}')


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
                    continue          # Betriebsart/Seite am Gerät nicht verfügbar
                if cur != file_values[k]:
                    out.append((Row(side, mode, f), cur, file_values[k]))
    return out
