# -*- coding: utf-8 -*-
"""
TS-590S / TS-590SG Menü-Sicherung: EX-Befehle und Dateiformat (ohne Qt).

Schnittstelle wie ts890_menu.py, damit die Oberfläche beide verwenden kann.
Beim TS-590 gibt es nur Menünummern 000..087 (TS-590S) bzw. 000..099 (TS-590SG);
die Werte (Parameter P5) werden unverändert gesichert und zurückgeschrieben.
Wegen der unterschiedlichen Nummerierung muss vor der Benutzung set_variant()
mit '590S' oder '590SG' aufgerufen werden.

Dateiformat (reiner Text):

    # Kommentarzeilen beginnen mit '#'
    030 = 0

Links die Menünummer, rechts P5 wie im Handbuch (0 = erster Eintrag der
Werteliste, 1 = zweiter ...). Zeilen löschen oder mit '#' auskommentieren
bedeutet: diese Einstellung beim Wiederherstellen nicht anfassen.
"""

import re
from datetime import datetime

from ts890_i18n import T

# Namen/Werte der wichtigsten Punkte (nach Nummer)
_KNOWN = {
    '590S': {
        30: ('Transmit equalizer', '0=OFF 1=HB1 2=HB2 3=FP 4=BB1 5=BB2 6=C 7=U'),
        31: ('Receive equalizer', '0=OFF 1=HB1 2=HB2 3=FP 4=BB1 5=BB2 6=FLAT 7=U'),
        48: ('Power fine', '0=OFF 1=ON'),
        49: ('Time-out Timer', '0=OFF 1=3 2=5 3=10 4=20 5=30 min'),
        60: ('Transmit inhibit', '0=OFF 1=ON'),
        61: ('COM port communication speed', '0=4800 1=9600 2=19200 3=38400 4=57600 5=115200'),
        62: ('USB port communication speed', '0=4800 1=9600 2=19200 3=38400 4=57600 5=115200'),
        87: ('Power on message', 'Text, bis 8 Zeichen'),
    },
    '590SG': {
        0: ('Firmware version', 'nur lesbar'),
        1: ('Power on message', 'Text, bis 8 Zeichen'),
        36: ('Transmit equalizer', '0=OFF 1=HB1 2=HB2 3=FP 4=BB1 5=BB2 6=C 7=U'),
        37: ('Receive equalizer', '0=OFF 1=HB1 2=HB2 3=FP 4=BB1 5=BB2 6=FLAT 7=U'),
        54: ('Power fine', '0=OFF 1=ON'),
        55: ('Time-out Timer', '0=OFF 1=3 2=5 3=10 4=20 5=30 min'),
        66: ('Transmit inhibit', '0=OFF 1=ON'),
        67: ('COM port communication speed', '0=4800 1=9600 2=19200 3=38400 4=57600 5=115200'),
        68: ('USB port communication speed', '0=4800 1=9600 2=19200 3=38400 4=57600 5=115200'),
    },
}
_LAST = {'590S': 87, '590SG': 99}
_SKIP = {'590S': {'061', '062'}, '590SG': {'067', '068'}}   # Baudraten: Verbindung!

FIRMWARE_KEY = None
VARIANT = '590S'


class MenuItem:
    __slots__ = ('num', 'name', 'kind', 'hint')

    def __init__(self, num, name, kind, hint):
        self.num, self.name, self.kind, self.hint = num, name, kind, hint

    @property
    def key(self):
        return f'{self.num:03d}'

    @property
    def writable(self):
        return self.kind != 'ro'


ITEMS = []
BY_KEY = {}
SKIP_BY_DEFAULT = set()


def set_variant(variant):
    """'590S' oder 'SG' - baut die Menüliste neu auf."""
    global ITEMS, BY_KEY, SKIP_BY_DEFAULT, VARIANT
    VARIANT = '590SG' if 'SG' in str(variant).upper() else '590S'
    known = _KNOWN[VARIANT]
    ITEMS = []
    for n in range(_LAST[VARIANT] + 1):
        name, hint = known.get(n, (f'Menu {n:03d}', ''))
        ITEMS.append(MenuItem(n, name, 'ro' if hint == 'nur lesbar' else 'any', hint))
    BY_KEY = {i.key: i for i in ITEMS}
    SKIP_BY_DEFAULT = set(_SKIP[VARIANT])


set_variant('590S')


# ------------------------------------------------------------- EX-Kommandos
def read_cmd(item):
    return f'EX{item.num:03d}0000;'


def set_cmd(item, value):
    return f'EX{item.num:03d}0000{value};'


_ANS = re.compile(r'^EX(\d{3})\d{4}(.*);$', re.S)


def parse_answer(msg):
    m = _ANS.match(msg)
    if not m:
        return None
    return m.group(1), m.group(2).strip()


# ------------------------------------------------------------- Dateiformat
LINE = re.compile(r'^(\d{3})\s*=\s*(.*?)\s*$')

_HEADER = [
    'Format:  <Menünummer> = <Wert>   (Wert = Parameter P5 laut PC-Control-Handbuch;',
    '         0 = erster Eintrag der Werteliste im Handbuch, 1 = zweiter ...)',
    'Zeilen mit "#" werden ignoriert. Zum Weglassen einer Einstellung die',
    'Zeile löschen oder mit "#" auskommentieren.',
    'Beim Wiederherstellen werden nur Werte geschrieben, die vom Gerät abweichen,',
    'und Du bekommst vorher eine Liste zur Bestätigung.',
]


def format_backup(values, firmware=None, when=None):
    when = when or datetime.now()
    out = [
        f'# TS-{VARIANT} ' + T('Menü-Sicherung'),
        f'# {T("Erstellt:")} {when:%Y-%m-%d %H:%M}',
        f'# Firmware: {firmware or T("unbekannt")}',
        '#',
    ] + ['# ' + T(x) if x else '' for x in _HEADER] + ['']
    for it in ITEMS:
        if not it.writable:
            if it.key in values:
                out.append(f'# {it.name} = {values[it.key]}  ({T("nur lesbar")})')
            continue
        out.append(f'# {it.name}' + (f'   [{it.hint}]' if it.hint else ''))
        if it.key in values:
            out.append(f'{it.key} = {values[it.key]}')
        else:
            out.append(f'# {it.key} = ???   {T("(beim Sichern nicht lesbar)")}')
    return '\n'.join(out) + '\n'


def valid_value(item, value):
    return item.writable and 0 < len(value) <= 16 and ';' not in value


def parse_backup(text):
    values, warnings = {}, []
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#') or line.startswith('EQ.'):
            continue
        m = LINE.match(line)
        if not m:
            warnings.append(f'Zeile {no}: nicht verständlich: {line[:50]}')
            continue
        key, value = m.group(1), m.group(2)
        item = BY_KEY.get(key)
        if item is None or not item.writable:
            warnings.append(f'Zeile {no}: {key} ist kein beschreibbarer Menüpunkt')
        elif not valid_value(item, value):
            warnings.append(f'Zeile {no}: {key} ({item.name}): Wert "{value}" hat falsches Format')
        else:
            if key in values:
                warnings.append(f'Zeile {no}: {key} kommt mehrfach vor - letzte Zeile gilt')
            values[key] = value
    return values, warnings


def diff(file_values, device_values):
    out = []
    for it in ITEMS:
        if not it.writable or it.key not in file_values:
            continue
        new = file_values[it.key].strip()
        cur = device_values.get(it.key)
        if cur is None or cur.strip() != new:
            out.append((it, cur, new))
    return out
