# -*- coding: utf-8 -*-
"""
Zweisprachige Oberfläche (Deutsch / English) für TS-890S Control.

Quelltexte im Programm und in der .ui-Datei sind deutsch. T(text) liefert bei
eingestellter Sprache "en" die englische Fassung:
  1. exakte Übereinstimmung in EN,
  2. Vorlagen mit Platzhaltern (TEMPLATES) für dynamische Texte,
  3. zeilenweise Übersetzung mehrzeiliger Texte,
  4. sonst unverändert (deutsch).
install_qt_patches() übersetzt zusätzlich zentral alle Qt-Texte (Labels, Buttons,
Menüs, Titel, Tooltips, Dialoge), damit das .ui nicht angepasst werden muss.
Die Sprache gilt ab dem nächsten Programmstart.
"""

import re

LANG = 'de'
MISSING = None       # Testhilfe: Liste, in die nicht übersetzte Texte geschrieben werden

EN = {
    # --- DX-Cluster ---
    'DX-Cluster': 'DX cluster', 'Verbinden': 'Connect', 'Trennen': 'Disconnect', 'Senden': 'Send',
    'Cluster-Host (Telnet)': 'Cluster host (telnet)', 'Lebensdauer:': 'Lifetime:', 'Spots löschen': 'Clear spots',
    'Spots im Spektrum anzeigen': 'Show spots in spectrum',
    'Spots (Frequenz und DX-Rufzeichen) im Spektrum-Dock einblenden. Ein Klick auf einen Spot stellt dessen Frequenz ein.':
        'Show spots (frequency and DX call sign) in the spectrum dock. Clicking a spot tunes the radio to its frequency.',
    'Befehl oder Rufzeichen eingeben, Enter sendet': 'Enter command or call sign, Enter sends',
    'Alles wird unverändert an den Cluster gesendet: Benutzername/Rufzeichen beim Login, Befehle wie sh/dx 10 oder set/ve7cc':
        'Everything is sent to the cluster unchanged: user name/call sign at login, commands such as sh/dx 10 or set/ve7cc',
    'Nicht verbunden': 'Not connected', 'Spots gelöscht': 'Spots cleared',
    'Bitte den Cluster-Host angeben.': 'Please enter the cluster host.',
    'Verbunden': 'Connected', 'Verbindung vom Server beendet': 'Connection closed by server',
    # --- TS-590 ---
    'Funkgerät:': 'Radio:', 'Anschluss:': 'Port:', 'Ports aktualisieren': 'Refresh ports',
    'TS-890S (LAN / KNS)': 'TS-890S (LAN / KNS)', 'TS-590S / SG (seriell / CAT)': 'TS-590S / SG (serial / CAT)',
    'Gerätetyp. Der TS-590 hat kein eigenes LAN: Verbindung über USB/RS-232 oder eine serielle TCP-Brücke.':
        'Radio type. The TS-590 has no LAN of its own: connect via USB/RS-232 or a serial TCP bridge.',
    'Serieller Port (z. B. COM3, /dev/ttyUSB0) oder tcp://Host:Port einer seriellen TCP-Brücke':
        'Serial port (e.g. COM3, /dev/ttyUSB0) or tcp://host:port of a serial TCP bridge',
    'Baudrate wie im Menü des TS-590 (COM/USB-Geschwindigkeit)': 'Baud rate as set in the TS-590 menu (COM/USB speed)',
    'Slow': 'Slow', 'Fast': 'Fast', 'Preamp Ein': 'Preamp On', 'ATT Ein': 'ATT On',
    'Notch Normal': 'Notch Normal', 'Notch Weit': 'Notch Wide', 'Shift:': 'Shift:',
    'Low-Cut:': 'Low-Cut:', 'High-Cut:': 'High-Cut:', 'nur lesbar': 'read only',
    '(beim Sichern nicht lesbar)': '(not readable during backup)',
    'Bitte einen seriellen Port oder tcp://Host:Port angeben.': 'Please enter a serial port or tcp://host:port.',
    'Eingabe unvollständig': 'Incomplete input',
    'Beim TS-590 sind per CAT nur die Kanäle 00–99 beschreibbar.': 'On the TS-590 only channels 00-99 can be written via CAT.',
    'Gerät: ': 'Radio: ',
    'Funkgerät: TS-890S (LAN / KNS)': 'Radio: TS-890S (LAN / KNS)',
    'Funkgerät: TS-590S / SG (seriell / CAT)': 'Radio: TS-590S / SG (serial / CAT)',
    'TS-590 ausschalten': 'Switch off TS-590', 'Den TS-590 wirklich ausschalten?': 'Really switch off the TS-590?',
    'TS-590 ein- bzw. ausschalten (PS)': 'Switch TS-590 on or off (PS)',
    'Keine Antwort vom TS-590 - Gerät eingeschaltet? Port, Baudrate (Menü 61/62) und Kabel prüfen':
        'No answer from the TS-590 - is it switched on? Check port, baud rate (menu 61/62 or 67/68) and cable',
    'QtSerialPort ist nicht installiert': 'QtSerialPort is not installed',
    'Verbindung getrennt': 'Connection closed', 'Getrennt': 'Disconnected',
    # --- Menüs / Fenster ---
    'Ansicht': 'View', 'Layout zurücksetzen': 'Reset layout',
    'Alle Dock-Stile zurücksetzen': 'Reset all dock styles',
    'Alle Tastaturkürzel der Buttons entfernen': 'Remove all button shortcuts',
    'Design (Theme)': 'Theme',
    'Dunkel': 'Dark', 'Hell': 'Light', 'Nachtrot': 'Night red', 'Standard': 'Default', 'Standard (Fusion)': 'Default (Fusion)',
    'Theme-Datei laden …': 'Load theme file …', 'Theme-Ordner öffnen': 'Open theme folder',
    'Themes neu einlesen': 'Reload themes',
    'Tastatur-Abstimmung: ↑/↓ 100 Hz, Umschalt 10 Hz, Strg 500 Hz, Alt 1 kHz':
        'Keyboard tuning: ↑/↓ 100 Hz, Shift 10 Hz, Ctrl 500 Hz, Alt 1 kHz',
    'Schriftgröße': 'Font size', 'Hintergrundfarbe …': 'Background colour …',
    'Stil dieses Docks zurücksetzen': 'Reset style of this dock',
    'Stylesheet (QSS) für dieses Dock': 'Stylesheet (QSS) for this dock',
    'QSS-Datei laden …': 'Load QSS file …', 'Kein eigenes Stylesheet': 'No own stylesheet',
    'Stylesheet laden': 'Load stylesheet',
    'Stylesheet (*.qss);;Alle Dateien (*)': 'Stylesheet (*.qss);;All files (*)',
    # --- Docks ---
    'Verbindung': 'Connection', 'VFO A / B': 'VFO A / B', 'Funktionen': 'Functions',
    'Bänder': 'Bands', 'Senden': 'Transmit', 'Pegel': 'Levels', 'S-Meter (analog)': 'S-Meter (analog)',
    'Welche Größe der Zeiger beim Senden anzeigt. Beim Empfang zeigt er immer die S-Stufe.': 'Which quantity the needle shows while transmitting. While receiving it always shows the S level.',
    'Eingang / DSP': 'Input / DSP', 'Empfangsfilter': 'Receive filters',
    'Speicher': 'Memory', 'Menü-Sicherung': 'Menu backup',
    # --- Verbindung ---
    'IP / Hostname des TS-890S': 'IP / host name of the TS-890S',
    'Admin-Account': 'Admin account', 'User-Account': 'User account',
    'Kontoname': 'Account name', 'Passwort': 'Password', 'Verbinden': 'Connect',
    'Trennen': 'Disconnect', 'Passwort merken (unverschlüsselt)': 'Remember password (unencrypted)',
    'Bandbreite:': 'Bandwidth:', 'Verbunden, Anmeldung OK': 'Connected, login OK',
    '⏻ Ausschalten': '⏻ Switch off', '⏻ Einschalten': '⏻ Switch on',
    'Getrennt': 'Disconnected', 'Verbunden': 'Connected', 'Gerät: –': 'Radio: –',
    '⏻ Gerät ein/aus': '⏻ Radio on/off',
    'TS-890S ein- bzw. ausschalten (PS)': 'Switch the TS-890S on or off (PS)',
    'AUS': 'OFF', 'EIN': 'ON', 'schaltet aus …': 'switching off …', 'startet …': 'starting …',
    # --- VFO / Funktionen ---
    'Frequenzanzeige (wird beim Start durch das FreqDisplay-Widget ersetzt)':
        'Frequency display (replaced by the FreqDisplay widget at start)',
    'Direkteingabe: MHz (14.074) oder kHz (14074)': 'Direct entry: MHz (14.074) or kHz (14074)',
    'VFO A und B tauschen (EC)': 'Swap VFO A and B (EC)',
    'VFO A nach B kopieren (VV)': 'Copy VFO A to B (VV)',
    'RIT/XIT-Ablage': 'RIT/XIT offset', 'Ablage auf 0 (RC)': 'Reset offset to 0 (RC)',
    'Umschalten VFO / Speicherkanal-Modus': 'Switch between VFO and memory-channel mode',
    'Schritt:': 'Step:', '2,5 kHz': '2.5 kHz', '2,7 kHz': '2.7 kHz',
    # --- Senden / Pegel ---
    'Leistung': 'Power', 'Sprachprozessor': 'Speech processor',
    'Umschalter: Klick = Senden, nochmal Klick = Empfang':
        'Toggle: click = transmit, click again = receive',
    # --- DSP ---
    'AGC Aus': 'AGC Off', 'Preamp Aus': 'Preamp Off', 'ATT Aus': 'ATT Off', 'NR Aus': 'NR Off',
    'Notch Normal': 'Notch Normal',
    # --- Filter ---
    'Auto': 'Auto', 'IF-Form:': 'IF shape:', 'AF-Filter:': 'AF filter:',
    # --- CW ---
    'Tempo': 'Speed',
    'CW-Text (Prosigns: [=BT  _=AR  <=AS  #=HH  >=SK  ]=KN  \\=BK  %=SN)':
        'CW text (prosigns: [=BT  _=AR  <=AS  #=HH  >=SK  ]=KN  \\=BK  %=SN)',
    'Makros (werden gespeichert)': 'Macros (saved on exit)',
    # --- Speicher ---
    'Alle Kanäle lesen': 'Read all channels', 'Abrufen': 'Recall',
    'Speicherinhalt ins VFO übernehmen (SV)': 'Copy memory contents to the VFO (SV)',
    'VFO-Modus': 'VFO mode', 'Name (max. 10 Zeichen)': 'Name (max. 10 characters)',
    'RX-VFO speichern': 'Store RX VFO', 'Kanal löschen': 'Delete channel',
    'Kanal': 'Channel', 'Frequenz (MHz)': 'Frequency (MHz)', 'Split-TX (MHz)': 'Split TX (MHz)',
    # --- N1MM ---
    'Bandscope an N1MM+ weiterleiten': 'Forward bandscope to N1MM+',
    'Bandscope-Daten an N1MM+ senden': 'Send bandscope data to N1MM+',
    'N1MM+ Host:': 'N1MM+ host:', 'Span-Tabelle:': 'Span table:',
    'Span-Tabelle wie Original-Script (8 Stufen)': 'Span table as in the original script (8 steps)',
    'Span-Tabelle laut Handbuch 2019 (7 Stufen)': 'Span table per 2019 manual (7 steps)',
    'Frequenz-Offset:': 'Frequency offset:',
    # --- Spektrum ---
    'Spektrum': 'Spectrum', 'Spektrum starten': 'Start spectrum', 'Spektrum stoppen': 'Stop spectrum',
    'Schaltet die Bandscope-Ausgabe des TS-890S ein/aus. Aus = keine Daten, keine Last.':
        'Switches the bandscope output of the TS-890S on/off. Off = no data, no load.',
    'Rate:': 'Rate:', 'Hoch': 'High', 'Mittel': 'Medium', 'Niedrig': 'Low',
    'Klick stimmt ab': 'Click tunes',
    'Ein Klick ins Spektrum stellt den aktiven Empfangs-VFO auf diese Frequenz (10-Hz-Raster).':
        'A click in the spectrum sets the active receive VFO to that frequency (10 Hz grid).',
    'Wasserfall': 'Waterfall', 'Peak-Hold': 'Peak hold',
    'Aus - „Spektrum starten“ schaltet die Bandscope-Ausgabe des Geräts ein.':
        'Off - “Start spectrum” switches on the radio’s bandscope output.',
    '(Frequenzbereich unbekannt)': '(frequency range unknown)',
    # --- Menü-Sicherung ---
    'Das komplette Menü (Menu + Advanced Menu) des TS-890S in eine editierbare Textdatei sichern und später wieder aufs Gerät laden.':
        'Save the complete menu (Menu + Advanced Menu) of the TS-890S to an editable text file and load it back into the radio later.',
    'RX-/TX-Equalizer aller Betriebsarten mit sichern/laden': 'Include RX/TX equalizers of all modes in backup/restore',
    'Schaltet dazu kurz durch alle Betriebsarten und wieder zurück (nur im VFO-Simplex-Betrieb, nicht beim Senden).':
        'Briefly steps through all operating modes and back (VFO simplex operation only, not while transmitting).',
    'Menü vom Gerät sichern …': 'Back up menu from radio …',
    'Menü aus Datei aufs Gerät laden …': 'Load menu from file to radio …',
    # --- Verbindung / Status ---
    'Zeitüberschreitung beim Verbindungsaufbau': 'Connection timeout',
    'Verbindung vom Funkgerät getrennt': 'Connection closed by the radio',
    'Verbindung abgelehnt - läuft schon eine andere LAN-Verbindung (ARCP-890, altes Script)?':
        'Connection refused - is another LAN connection already running (ARCP-890, old script)?',
    'Anmeldung fehlgeschlagen (Konto/Passwort prüfen)': 'Login failed (check account/password)',
    'ts890_control.ui nicht gefunden (muss neben dem Programm liegen)':
        'ts890_control.ui not found (must be next to the program)',
    'Eingabe unvollständig': 'Incomplete input',
    'Bitte Host, Kontoname und Passwort angeben.': 'Please enter host, account name and password.',
    'Einschalten (PS1) gesendet - das Gerät braucht einige Sekunden':
        'Power-on (PS1) sent - the radio needs a few seconds',
    'Direkteingabe nicht verständlich': 'Direct entry not understood',
    'Bitte erst einen Kanal in der Liste wählen.': 'Please select a channel in the list first.',
    'Speichern geht nur im VFO-Modus mit bekannter Frequenz und Mode.':
        'Storing works only in VFO mode with a known frequency and mode.',
    'Kanal überschreiben?': 'Overwrite channel?', 'Kanal löschen?': 'Delete channel?',
    # --- Tastaturkürzel ---
    'Tastaturkürzel': 'Keyboard shortcut', 'Tastaturkürzel entfernen': 'Remove shortcut',
    'Bitte genau eine Tastenkombination eingeben.': 'Please enter exactly one key combination.',
    'Ohne Strg oder Alt würde die Taste beim Tippen in Textfeldern stören. Bitte Strg/Alt dazunehmen oder eine F-Taste verwenden.':
        'Without Ctrl or Alt the key would interfere with typing in text fields. Please add Ctrl/Alt or use an F key.',
    'Pfeil hoch/runter ist für die Tastatur-Abstimmung reserviert.':
        'Up/Down arrow is reserved for keyboard tuning.',
    'Tastaturkürzel festlegen …': 'Set shortcut …',
    # --- Menü-/EQ-Sicherung ---
    'Es läuft bereits ein Vorgang.': 'An operation is already running.',
    'Das Gerät muss verbunden und eingeschaltet sein.': 'The radio must be connected and switched on.',
    'Während des Sendens nicht möglich.': 'Not possible while transmitting.',
    'Das Gerät antwortet nicht auf EX-Abfragen': 'The radio does not answer EX queries',
    'Das Gerät antwortet nicht auf Equalizer-Befehle': 'The radio does not answer equalizer commands',
    'Menü sichern': 'Back up menu', 'Menü-Datei laden': 'Load menu file',
    'Textdatei (*.txt);;Alle Dateien (*)': 'Text file (*.txt);;All files (*)',
    'Lese Menü vom Gerät …': 'Reading menu from the radio …',
    'Menü-Sicherung gestartet': 'Menu backup started',
    'Dafür muss das Gerät im VFO-Simplex-Betrieb sein (kein Split, kein Speicherkanal).':
        'The radio must be in VFO simplex operation for this (no split, no memory channel).',
    'Equalizer nicht gesichert: ': 'Equalizer not saved: ',
    'Equalizer konnte nicht gelesen werden.': 'Equalizer could not be read.',
    'Die Datei enthält keine Menü- oder EQ-Werte.': 'The file contains no menu or EQ values.',
    'Lese aktuelles Menü zum Vergleich …': 'Reading current menu for comparison …',
    'Menü: Das Gerät hat bereits genau diese Einstellungen.': 'Menu: the radio already has exactly these settings.',
    'Keine Unterschiede zwischen Datei und Gerät.': 'No differences between file and radio.',
    'Menü auf das Gerät schreiben': 'Write menu to the radio',
    'Schreiben': 'Write', 'Menü': 'Menu', 'Aktuell': 'Current', 'Neu': 'New',
    '  (Kalibrierwert - gerätespezifisch!)': '  (calibration value - radio specific!)',
    '(nicht lesbar)': '(not readable)', 'Auf Gerät schreiben': 'Write to radio', 'Abbrechen': 'Cancel',
    'Alle': 'All', 'Keine': 'None',
    'Prüfe geschriebene Werte durch Zurücklesen …': 'Verifying written values by reading back …',
    'Abweichend nach dem Schreiben (Gerät hat anderen Wert übernommen oder abgelehnt):':
        'Deviating after writing (the radio took a different value or rejected it):',
    'Menü-Wiederherstellung': 'Menu restore',
    'Hinweise zur Datei': 'Notes on the file',
    'Equalizer nicht geladen.': 'Equalizer not loaded.',
    'Equalizer nicht geladen: ': 'Equalizer not loaded: ',
    'Equalizer: keine Unterschiede zum Gerät.': 'Equalizer: no differences from the radio.',
    'Keine Equalizer-Unterschiede zwischen Datei und Gerät.': 'No equalizer differences between file and radio.',
    'Equalizer auf das Gerät schreiben': 'Write equalizer to the radio',
    'Equalizer: abgebrochen - nichts geschrieben.': 'Equalizer: cancelled - nothing written.',
    'Equalizer: Schreiben fehlgeschlagen.': 'Equalizer: writing failed.',
    'Prüfe Equalizer durch Zurücklesen …': 'Verifying equalizer by reading back …',
    'Equalizer: Zurücklesen fehlgeschlagen.': 'Equalizer: reading back failed.',
    'Lese Equalizer aller Betriebsarten …': 'Reading equalizers of all modes …',
    'Lese aktuelle Equalizer-Einstellungen …': 'Reading current equalizer settings …',
    'Menü: abgebrochen - nichts geschrieben.': 'Menu: cancelled - nothing written.',
    'Abgebrochen - nichts geschrieben.': 'Cancelled - nothing written.',
    # --- Sprache ---
    'Neustart erforderlich': 'Restart required',
    'Die Sprache wird nach einem Neustart des Programms übernommen.\nJetzt neu starten?':
        'The language will be applied after restarting the program.\nRestart now?',
    # --- Menü-/EQ-Datei (Kommentare) ---
    'Format:  <Menütyp>-<Kategorie>-<Nr> = <Wert>': 'Format:  <menu type>-<category>-<no.> = <value>',
    '         Menütyp 0 = Menu, 1 = Advanced Menu. Wert = Parameter P5 laut':
        '         Menu type 0 = Menu, 1 = Advanced Menu. Value = parameter P5 per the',
    '         PC-Control-Handbuch (meist 3-stellig, PF-Tasten 4-stellig, Texte frei).':
        '         PC control command reference (mostly 3 digits, PF keys 4 digits, free text).',
    'Zeilen mit "#" werden ignoriert. Zum Weglassen einer Einstellung die':
        'Lines starting with "#" are ignored. To leave a setting out, delete',
    'Zeile löschen oder mit "#" auskommentieren.': 'its line or comment it out with "#".',
    'Beim Wiederherstellen werden nur Werte geschrieben, die vom Gerät abweichen,':
        'On restore only values that differ from the radio are written,',
    'und Du bekommst vorher eine Liste zur Bestätigung.': 'and you get a list to confirm first.',
    'Gilt je Betriebsart. ON: 0=Aus, 1=Ein. EFFECT: 0=High Boost 1, 1=High Boost 2,':
        'Per operating mode. ON: 0=off, 1=on. EFFECT: 0=High Boost 1, 1=High Boost 2,',
    '2=Formant Pass, 3=Bass Boost 1, 4=Bass Boost 2, 5=Flat (RX) / Conventional (TX),':
        '2=Formant Pass, 3=Bass Boost 1, 4=Bass Boost 2, 5=Flat (RX) / Conventional (TX),',
    '6=User 1, 7=User 2, 8=User 3.': '6=User 1, 7=User 2, 8=User 3.',
    'USER1..3: 18 Werte für 0, 300, 600 ... 5100 Hz; 00=+6 dB, 06=0 dB, 30=-24 dB.':
        'USER1..3: 18 values for 0, 300, 600 ... 5100 Hz; 00=+6 dB, 06=0 dB, 30=-24 dB.',
    'Werte:': 'Values:',
    'TS-890S Menü-Sicherung': 'TS-890S menu backup', 'Erstellt:': 'Created:',
    'Gesperrt: externe Endstufe': 'Locked: external amplifier',
    'Endstufen-Sperre aufheben': 'Release amplifier lock',
    'Ist die externe Endstufe ausgeschaltet?\nDie Leistung bleibt zunächst bei 5 W.': 'Is the external amplifier switched off?\nPower stays at 5 W for now.',
    'Endstufen-Sperre ein: Leistung 5 W, Regler gesperrt': 'Amplifier lock on: power 5 W, slider locked',
    'Endstufen-Sperre aus': 'Amplifier lock off',
    'Externe Endstufe ein: setzt die Sendeleistung auf 5 W und sperrt den Leistungsregler (auch gegen Änderungen am Gerät). Zum Entsperren nochmal drücken.': 'External amplifier on: sets the transmit power to 5 W and locks the power slider (also against changes made at the radio). Press again to unlock.',
    'Bis zu 5 gespeicherte Cluster. Host und Port unten ändern, beim Verbinden wird der Eintrag gespeichert.': 'Up to 5 stored clusters. Change host and port below; the entry is saved when you connect.',
    '(frei)': '(free)',
    'Spot-Abstimmung nicht möglich (nicht verbunden oder Speicher-Modus)': 'Spot tuning not possible (not connected or memory mode)',
    'Dock auf minimale Größe verkleinern': 'Shrink dock to minimum size',
    'Dock abtrennen / wieder andocken': 'Float / re-dock',
    'Dock schließen': 'Close dock',
    'Eigenes Rufzeichen (wird beim Login automatisch gesendet)': 'Own call sign (sent automatically at login)',
    'Dieses Rufzeichen wird gesendet, sobald der Cluster nach Login/Call fragt. Leer lassen, um nichts automatisch zu senden.': 'This call sign is sent as soon as the cluster asks for login/call. Leave empty to send nothing automatically.',
    'Sendeaudio': 'TX audio',
    'Mikrofon': 'Microphone',
    'Kompressor (Speech Processor)': 'Compressor (speech processor)',
    'Typ': 'Type',
    'Eingang': 'Input',
    'Ausgang': 'Output',
    'TX-Equalizer ein': 'TX equalizer on',
    'Kurve': 'Curve',
    'Welche Größe der Zeiger anzeigt. S = automatisch: S-Stufe beim Empfang, Leistung beim Senden.': 'Quantity shown by the pointer. S = automatic: S level when receiving, power when transmitting.',
    'Empfangsantenne (RX ANT) benutzen': 'Use receive antenna (RX ANT)',
    'Drive-Ausgang ein/aus (DRV OUT)': 'Drive output on/off (DRV OUT)',
    'Antenne 1 wählen': 'Select antenna 1',
    'Antenne 2 wählen': 'Select antenna 2',
    'An Bildschirm anpassen': 'Fit to screen',
    'Profile': 'Profiles',
    'Original': 'Original',
    'Profil': 'Profile',
    'Aktuelles Layout in Profil {0} speichern ...': 'Save current layout to profile {0} ...',
    'Rufzeichen des aktiven Profils ändern ...': 'Change call sign of the active profile ...',
    'Profil speichern': 'Save profile',
    'Rufzeichen des Operators:': 'Operator call sign:',
    'Rufzeichen ändern': 'Change call sign',
    'Layout-Profil: Anordnung der Docks (Original oder Operator-Profil)': 'Layout profile: dock arrangement (original or operator profile)',
    'gesperrt': 'locked',
    'Profil gesperrt': 'Profile locked',
    'Aktuelles Layout speichern in': 'Save current layout to',
    'Aktives Profil vor Überschreiben schützen': 'Protect active profile from being overwritten',
    'Profil {0} ist vor Überschreiben geschützt. Zum Ändern zuerst den Schutz aufheben (Menü Profile).': 'Profile {0} is protected against overwriting. Remove the protection first (Profile menu) to change it.',
    'Profil {0} ist geschützt - zuerst den Schutz aufheben.': 'Profile {0} is protected - remove the protection first.',
    'unbekannt': 'unknown', '(beim Sichern nicht lesbar)': '(not readable when saving)',
}

# (deutsche Vorlage mit {0}, {1} …, englische Vorlage)
TEMPLATES = [
    ('Layout an Bildschirm angepasst (Stufe {0})', 'Layout fitted to screen (level {0})'),
    ('Endstufen-Sperre: Leistung {0} W auf 5 W zurückgesetzt', 'Amplifier lock: power {0} W reset to 5 W'),
    ('{0} Spots, letzter: {1} auf {2} kHz', '{0} spots, last: {1} on {2} kHz'),
    ('Funkgerät: {0}', 'Radio: {0}'),
    ('Verbunden mit TS-{0}', 'Connected to TS-{0}'),
    ('Öffne {0} mit {1} Baud …', 'Opening {0} at {1} baud …'),
    ('Verbinde mit {0}:{1} …', 'Connecting to {0}:{1} …'),
    ('Verbunden (TS-{0})', 'Connected (TS-{0})'),
    ('Equalizer schreiben: {0} {1}', 'Writing equalizer: {0} {1}'),
    ('{0} Bilder/s, Bereich {1}', '{0} frames/s, range {1}'),
    ('Stylesheet nicht ladbar: {0}', 'Cannot load stylesheet: {0}'),
    ('Stylesheet für {0}: {1}', 'Stylesheet for {0}: {1}'),
    ('Getrennt: {0}', 'Disconnected: {0}'),
    ('Bandscope-Weiterleitung an {0} aktiv', 'Bandscope forwarding to {0} active'),
    ('Zeile {0}: nicht verständlich: {1}', 'Line {0}: not understood: {1}'),
    ('Zeile {0}: {1} ist kein beschreibbarer Menüpunkt', 'Line {0}: {1} is not a writable menu item'),
    ('Zeile {0}: {1} ({2}): Wert "{3}" hat falsches Format', 'Line {0}: {1} ({2}): value "{3}" has the wrong format'),
    ('Zeile {0}: {1} kommt mehrfach vor - letzte Zeile gilt', 'Line {0}: {1} appears more than once - the last line counts'),
    ('Zeile {0}: EQ-Zeile nicht verständlich: {1}', 'Line {0}: EQ line not understood: {1}'),
    ('Zeile {0}: unbekannte Betriebsart {1}', 'Line {0}: unknown operating mode {1}'),
    ('Zeile {0}: {1}: Wert "{2}" ungültig', 'Line {0}: {1}: value "{2}" invalid'),
    ('Verbinde mit {0} …', 'Connecting to {0} …'),
    ('Theme nicht ladbar: {0}', 'Cannot load theme: {0}'),
    ('Theme-Ordner nicht anlegbar: {0}', 'Cannot create theme folder: {0}'),
    ('{0} pt  (Standard)', '{0} pt  (default)'),
    ('Gerät: {0}', 'Radio: {0}'),
    ('Funkgerät meldet {0}  (zuletzt gesendet: {1})', 'Radio reports {0}  (last sent: {1})'),
    ('Antwort nicht auswertbar: {0}', 'Cannot parse reply: {0}'),
    ('Frequenz außerhalb des Bereichs: {0} Hz', 'Frequency out of range: {0} Hz'),
    ('Kanal {0} mit {1} überschreiben?\n(Simplex, ohne Ton)', 'Overwrite channel {0} with {1}?\n(simplex, no tone)'),
    ('Kanal {0} wirklich löschen?', 'Really delete channel {0}?'),
    ('N1MM-Host nicht auflösbar: {0}', 'Cannot resolve N1MM host: {0}'),
    ('Tastaturkürzel festlegen …  (aktuell {0})', 'Set shortcut …  (current {0})'),
    ('Tastenkombination für „{0}“:\nFeld anklicken und die Taste(n) drücken.',
     'Key combination for “{0}”:\nClick into the field and press the key(s).'),
    ('{0} ist schon „{1}“ zugeordnet.\nDort entfernen und hier verwenden?',
     '{0} is already assigned to “{1}”.\nRemove it there and use it here?'),
    ('Tastaturkürzel entfernt: {0}', 'Shortcut removed: {0}'),
    ('Tastaturkürzel {0}: {1}', 'Shortcut {0}: {1}'),
    ('Menü-Vorgang abgebrochen: {0}', 'Menu operation cancelled: {0}'),
    ('Abgebrochen: {0}', 'Cancelled: {0}'),
    ('{0} Menüpunkte gesichert: {1}', '{0} menu items saved: {1}'),
    ('Nicht lesbar: {0}', 'Not readable: {0}'),
    ('Equalizer: {0} Werte aus {1} Betriebsarten.', 'Equalizer: {0} values from {1} operating modes.'),
    ('Datei nicht schreibbar: {0}', 'Cannot write file: {0}'),
    ('Datei nicht schreibbar:\n{0}', 'Cannot write file:\n{0}'),
    ('Datei nicht lesbar:\n{0}', 'Cannot read file:\n{0}'),
    ('In der Datei gibt es Probleme (diese Zeilen werden ignoriert):\n\n{0}\n\nTrotzdem fortfahren?',
     'There are problems in the file (these lines are ignored):\n\n{0}\n\nContinue anyway?'),
    ('\n… und {0} weitere', '\n… and {0} more'),
    ('Menü-Wiederherstellung: {0} Werte aus {1}', 'Menu restore: {0} values from {1}'),
    ('Schreibe {0} Menüpunkte aufs Gerät', 'Writing {0} menu items to the radio'),
    ('Schreibe {0} Equalizer-Werte aufs Gerät', 'Writing {0} equalizer values to the radio'),
    ('{0} Einstellungen unterscheiden sich vom Gerät. Nur angehakte Zeilen werden geschrieben.',
     '{0} settings differ from the radio. Only ticked rows are written.'),
    ('Schreibe {0}/{1}: {2}', 'Writing {0}/{1}: {2}'),
    ('{0} Werte geschrieben, {1} bestätigt.', '{0} values written, {1} confirmed.'),
    ('{0} Equalizer-Werte geschrieben, {1} bestätigt.', '{0} equalizer values written, {1} confirmed.'),
    ('  {0}: geschrieben {1}, Gerät meldet {2}', '  {0}: written {1}, radio reports {2}'),
    ('Nicht zurücklesbar: {0}', 'Not readable back: {0}'),
    ('Betriebsart nicht erreichbar: {0}', 'Operating mode not reachable: {0}'),
    ('Menü-Wiederherstellung: {0}', 'Menu restore: {0}'),
    ('Equalizer-Wiederherstellung: {0}', 'Equalizer restore: {0}'),
    ('Equalizer lesen: {0}', 'Reading equalizer: {0}'),
    ('Equalizer schreiben: {0}', 'Writing equalizer: {0}'),
    ('{0} Frames gesendet, Bereich {1}', '{0} frames sent, range {1}'),
    ('Datei nicht schreibbar: {0}', 'Cannot write file: {0}'),
    ('\nEqualizer nicht gesichert: {0}', '\nEqualizer not saved: {0}'),
    ('\nEqualizer konnte nicht gelesen werden.', '\nEqualizer could not be read.'),
    ('Equalizer nicht geladen.\n{0}', 'Equalizer not loaded.\n{0}'),
    ('Betriebsart nicht erreichbar: {0}', 'Operating mode not reachable: {0}'),
]
_RX = []


class _Rx:
    def __init__(self, rx, multi):
        self.rx, self.multi = rx, multi

    def match(self, s):
        return self.rx.match(s)


def _compile():
    del _RX[:]
    for de, en in TEMPLATES:
        parts = re.split(r'\{\d+\}', de)
        pat = '(.*?)'.join(re.escape(p) for p in parts)
        rx = re.compile('^' + pat + '$', re.S)
        _RX.append((_Rx(rx, '\n' in de), en))


_compile()
_GERMAN = re.compile(r'[äöüßÄÖÜ]|\b(nicht|und|der|die|das|Gerät|Bitte|Fehler|Datei|Werte|wird)\b')


def set_lang(lang):
    global LANG
    LANG = 'en' if lang == 'en' else 'de'


def _lookup(s):
    r = EN.get(s)
    if r is not None:
        return r
    multi = '\n' in s
    for rx, en in _RX:
        if multi and not rx.multi:
            continue
        m = rx.match(s)
        if m:
            return en.format(*[T(g) for g in m.groups()])
    return None


def T(s):
    """Übersetzt s (deutscher Quelltext) in die eingestellte Sprache."""
    if LANG != 'en' or not isinstance(s, str) or not s.strip():
        return s
    r = _lookup(s)
    if r is not None:
        return r
    if '\n' in s:
        return '\n'.join(T(x) for x in s.split('\n'))
    if MISSING is not None and re.search(r'[A-Za-zäöü]{3}', s):
        MISSING.append(s)
    return s


def install_qt_patches():
    """Übersetzt Texte zentral an den Qt-Setzern (nur wenn LANG == 'en')."""
    if LANG != 'en':
        return
    from PyQt5 import QtWidgets as W

    def wrap(cls, name, idx=0):
        orig = getattr(cls, name)

        def f(self, *a, **k):
            if len(a) > idx and isinstance(a[idx], str):
                a = a[:idx] + (T(a[idx]),) + a[idx + 1:]
            return orig(self, *a, **k)
        setattr(cls, name, f)

    for cls, name in ((W.QLabel, 'setText'), (W.QAbstractButton, 'setText'),
                      (W.QGroupBox, 'setTitle'), (W.QWidget, 'setWindowTitle'),
                      (W.QWidget, 'setToolTip'), (W.QLineEdit, 'setPlaceholderText'),
                      (W.QAction, 'setText'), (W.QMenu, 'setTitle'),
                      (W.QTableWidgetItem, 'setText'), (W.QTabWidget, 'setTabText')):
        try:
            wrap(cls, name, 1 if name == 'setTabText' else 0)
        except (AttributeError, TypeError):
            pass
    for name in ('addAction', 'addMenu'):
        orig = getattr(W.QMenu, name)

        def f(self, *a, _o=orig, **k):
            if a and isinstance(a[0], str):
                a = (T(a[0]),) + a[1:]
            elif len(a) > 1 and isinstance(a[1], str):
                a = (a[0], T(a[1])) + a[2:]
            return _o(self, *a, **k)
        setattr(W.QMenu, name, f)
    for name in ('addItem',):
        orig = getattr(W.QComboBox, name)

        def f(self, *a, _o=orig, **k):
            if a and isinstance(a[0], str):
                a = (T(a[0]),) + a[1:]
            return _o(self, *a, **k)
        setattr(W.QComboBox, name, f)
    orig = W.QComboBox.setItemText

    def f2(self, i, t, _o=orig):
        return _o(self, i, T(t))
    W.QComboBox.setItemText = f2
    orig = W.QTableWidget.setHorizontalHeaderLabels

    def f3(self, labels, _o=orig):
        return _o(self, [T(x) for x in labels])
    W.QTableWidget.setHorizontalHeaderLabels = f3
    for name in ('information', 'warning', 'critical', 'question'):
        orig = getattr(W.QMessageBox, name)

        def f4(parent, title, text, *a, _o=orig, **k):
            return _o(parent, T(title), T(text), *a, **k)
        setattr(W.QMessageBox, name, staticmethod(f4))
    for name in ('getSaveFileName', 'getOpenFileName'):
        orig = getattr(W.QFileDialog, name)

        def f5(parent=None, caption='', directory='', filter='', *a, _o=orig, **k):
            return _o(parent, T(caption), directory, T(filter), *a, **k)
        setattr(W.QFileDialog, name, staticmethod(f5))
