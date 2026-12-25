"""Layout-Profile als cfg-Dateien (keine Registry).

Ordner "profiles" neben Programm/EXE:
    profiles.cfg   [general] active = 0|1|2      (0 = Original-Layout)
    profile1.cfg   [profile] call = DL1ABC
                             locked = 1        (optional: vor Überschreiben geschützt)
                   [layout]  geometry = <base64>, state = <base64>, screen = 1920x1040
    profile2..4.cfg dito

Ist der Ordner nicht beschreibbar (z.B. Programme-Ordner), wird ersatzweise
~/.ts890_control/profiles benutzt; mitgelieferte Dateien werden dorthin kopiert.
"""
import base64
import configparser
import os
import shutil
import sys

SLOTS = (1, 2, 3, 4)


class ProfileLocked(Exception):
    """Profil ist vor Überschreiben geschützt."""


def _app_dir():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _bundle_dir():
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, 'profiles')
    return None


def _writable(d):
    try:
        os.makedirs(d, exist_ok=True)
        t = os.path.join(d, '.w')
        with open(t, 'w') as f:
            f.write('x')
        os.remove(t)
        return True
    except OSError:
        return False


def profile_dir():
    d = os.path.join(_app_dir(), 'profiles')
    if not _writable(d):
        d = os.path.join(os.path.expanduser('~'), '.ts890_control', 'profiles')
        os.makedirs(d, exist_ok=True)
    # mitgelieferte (eingepackte) Profile übernehmen, falls noch nicht vorhanden
    for src in (_bundle_dir(), os.path.join(_app_dir(), 'profiles')):
        if src and os.path.isdir(src) and os.path.abspath(src) != os.path.abspath(d):
            for fn in os.listdir(src):
                if fn.endswith('.cfg') and not os.path.exists(os.path.join(d, fn)):
                    try:
                        shutil.copy2(os.path.join(src, fn), os.path.join(d, fn))
                    except OSError:
                        pass
    return d


def _path(n, d=None):
    return os.path.join(d or profile_dir(), f'profile{n}.cfg')


def _read(path):
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(path, encoding='utf-8')
    except (configparser.Error, OSError):
        pass
    return cp


def get_active(d=None):
    cp = _read(os.path.join(d or profile_dir(), 'profiles.cfg'))
    try:
        a = cp.getint('general', 'active', fallback=0)
    except ValueError:
        a = 0
    return a if a in (0,) + SLOTS else 0


def set_active(n, d=None):
    d = d or profile_dir()
    cp = configparser.ConfigParser(interpolation=None)
    cp['general'] = {'active': str(n)}
    with open(os.path.join(d, 'profiles.cfg'), 'w', encoding='utf-8') as f:
        cp.write(f)


def get_call(n, d=None):
    return _read(_path(n, d)).get('profile', 'call', fallback='').strip().upper()


def is_locked(n, d=None):
    return _read(_path(n, d)).get('profile', 'locked', fallback='0').strip() == '1'


def set_locked(n, flag, d=None):
    d = d or profile_dir()
    path = _path(n, d)
    cp = _read(path)
    if not cp.has_section('profile'):
        cp.add_section('profile')
    cp.set('profile', 'locked', '1' if flag else '0')
    if not cp.has_option('profile', 'call'):
        cp.set('profile', 'call', '')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('# TS890 Control - Layout-Profil (Dock-Anordnung)\n')
        cp.write(f)


def read_layout(n, d=None):
    """-> (geometry_bytes, state_bytes) oder None, wenn kein Layout gespeichert ist."""
    cp = _read(_path(n, d))
    try:
        geo = base64.b64decode(cp.get('layout', 'geometry', fallback=''))
        st = base64.b64decode(cp.get('layout', 'state', fallback=''))
    except (ValueError, TypeError):
        return None
    return (geo, st) if st else None


def write_profile(n, call=None, geometry=None, state=None, screen='', d=None):
    """Schreibt Rufzeichen und/oder Layout; nicht übergebene Teile bleiben erhalten."""
    d = d or profile_dir()
    path = _path(n, d)
    cp = _read(path)
    if cp.get('profile', 'locked', fallback='0').strip() == '1':
        raise ProfileLocked(n)
    if not cp.has_section('profile'):
        cp.add_section('profile')
    if not cp.has_section('layout'):
        cp.add_section('layout')
    if call is not None:
        cp.set('profile', 'call', call.strip().upper())
    elif not cp.has_option('profile', 'call'):
        cp.set('profile', 'call', '')
    if state is not None:
        cp.set('layout', 'geometry', base64.b64encode(bytes(geometry or b'')).decode('ascii'))
        cp.set('layout', 'state', base64.b64encode(bytes(state)).decode('ascii'))
        cp.set('layout', 'screen', screen)
    with open(path, 'w', encoding='utf-8') as f:
        f.write('# TS890 Control - Layout-Profil (Dock-Anordnung)\n')
        cp.write(f)
