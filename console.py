"""Mini fantasy console Python. Lancer : python console.py [fichier.cart]
F1 code | F2 sprites | F3 son | F5 ou Ctrl+R lancer | Echap arrêter
Ctrl+S sauvegarder | Ctrl+Z annuler | Ctrl+Y rétablir
Attention : une cartouche est du code Python, n'ouvrez que les vôtres.
"""
import array, asyncio, base64, builtins, functools, io, json, keyword, math, os, random, re, subprocess, sys, traceback
import shutil
import struct
import tarfile
import tempfile
import threading
import zipfile
import unicodedata
import zlib
from types import SimpleNamespace
try:
    import pygame as pg
except ImportError:  # premier lancement : installation automatique
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pygame-ce"])
    import pygame as pg

BUNDLE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
WEB = sys.platform == "emscripten"
MAGIC = b"PAPYGAM1"  # marque la fin d'un exécutable qui contient un jeu

def embedded_game():
    """Le projet contenu dans un jeu exporté, sinon None (on ouvre l'éditeur)."""
    files = [os.path.join(BUNDLE, "game.cart")]
    if getattr(sys, "frozen", False):
        files.append(os.path.join(os.path.dirname(sys.executable), "..", "Resources", "game.cart"))
    for file in files:
        if os.path.isfile(file):
            with open(file, "rb") as f:
                return f.read()
    if getattr(sys, "frozen", False):
        with open(sys.executable, "rb") as f:
            f.seek(0, 2)
            end = f.tell()
            f.seek(end - 16)
            tail = f.read(16)
            if tail[8:] == MAGIC:
                size = struct.unpack("<Q", tail[:8])[0]
                f.seek(end - 16 - size)
                return f.read(size)
    return None

# un jeu exporté se joue sans les éditeurs
GAME = embedded_game()
PLAYER = GAME is not None
TOP = 0 if PLAYER else 32  # hauteur de la barre d'onglets

PAL = [(0,0,0),(29,43,83),(126,37,83),(0,135,81),(171,82,54),(95,87,79),
       (194,195,199),(255,241,232),(255,0,77),(255,163,0),(255,236,39),
       (0,228,54),(41,173,255),(131,118,156),(255,119,168),(255,204,170),
       (41,24,20),(17,29,53),(66,33,54),(18,83,89),(116,47,41),(73,51,59),
       (162,136,121),(243,239,125),(190,18,80),(255,108,36),(168,231,46),
       (0,181,67),(6,90,181),(117,70,101),(255,110,89),(255,157,129)]
DIGITS = "0123456789abcdefghijklmnopqrstuv"  # une lettre par couleur

DEMO = '''# hello de papy ghelli
x, y = 120, 120

def update():
    global x, y
    if btn(0): x -= 1
    if btn(1): x += 1
    if btn(2): y -= 1
    if btn(3): y += 1

def draw():
    cls(1)
    text("hello de papy ghelli", 4, 4, 7)
    spr(1, x, y)
'''

pg.mixer.pre_init(22050, -16, 1, 512)  # audio 16 bits
pg.init()
win = pg.display.set_mode((768, 768 + TOP))
title = "PapyPython"
if PLAYER:
    title = "Jeu"
    if getattr(sys, "frozen", False):
        title = os.path.splitext(os.path.basename(sys.executable))[0]
pg.display.set_caption(title)
pg.key.set_repeat(300, 35)
font = (pg.font.Font(None, 22) if PLAYER else
        pg.font.SysFont("consolas,dejavusansmono,couriernew", 18))
screen = pg.Surface((256, 256))
sheet = pg.Surface((256, 256))
icon = pg.Surface((64, 64))  # icône du jeu exporté (64 ou 128)
icon_mode = False            # l'éditeur de sprites montre l'onglet Icône
sprite_size = 16             # taille à retrouver en revenant aux sprites

# dossier "carts" à côté de l'exécutable (ou de console.py)
HOME_DIR = os.path.join(os.path.expanduser("~"), ".papypython")
BASE = os.path.dirname(os.path.abspath(
    sys.executable if getattr(sys, "frozen", False) else __file__))
if getattr(sys, "frozen", False) and ".app/Contents/MacOS" in BASE:
    BASE = os.path.dirname(BASE.split(".app/Contents/MacOS")[0] + ".app")
if not PLAYER and (not os.access(BASE, os.W_OK) or "AppTranslocation" in BASE):
    BASE = os.path.join(os.path.expanduser("~"), "PapyPython")
    old_base = os.path.join(os.path.expanduser("~"), "FantasyConsole")
    if os.path.isdir(old_base) and not os.path.exists(BASE):
        BASE = old_base  # garde les cartouches d'une version précédente
CARTS = os.path.join(BASE, "carts")
if not PLAYER:
    os.makedirs(CARTS, exist_ok=True)
    try:  # dossier choisi par l'utilisateur, s'il existe toujours
        with open(os.path.join(HOME_DIR, "config.json"), encoding="utf-8") as f:
            chosen_folder = json.load(f)["projects"]
        if os.path.isdir(chosen_folder):
            CARTS = chosen_folder
    except (OSError, ValueError, KeyError, TypeError):
        pass
path, lines = None, [""]
typed, chosen = "", 0  # écran des cartouches

mode, message = "code", "Ctrl+R pour lancer"
cx = cy = top = left = 0
color, sprite = 8, 1
color2 = 12  # deuxième couleur des dégradés
size = 16    # taille du sprite édité : 16, 32 ou 64
game = {}

# --- Annulation ---
undo = {"code": [], "sprites": [], "son": []}
redo = {"code": [], "sprites": [], "son": []}
typing = False  # regroupe la frappe d'un même mot

def snapshot(m):
    if m == "son":
        d = sounds[snd]
        return snd, new_sound(d["speed"], d["tracks"])
    return (lines[:], cx, cy) if m == "code" else (icon_mode, canvas().copy())

def remember():
    undo[mode].append(snapshot(mode))
    del undo[mode][:-200]
    redo[mode].clear()

def restore(src, dst):
    global cx, cy, typing, snd, anchor, icon, size
    anchor = None
    if mode not in src or not src[mode]:
        return
    state = src[mode].pop()
    if mode == "son":
        snd = state[0]  # revient sur le son concerné
    if mode == "sprites":
        set_tab(state[0])
    dst[mode].append(snapshot(mode))
    if mode == "son":
        sounds[snd] = state[1]
    elif mode == "code":
        lines[:], cx, cy = state
    else:
        if icon_mode:
            icon = state[1].copy()
            size = icon.get_width()
        else:
            sheet.blit(state[1], (0, 0))
    typing = False

# --- Coloration syntaxique ---
SIGNATURES = {
    "cls": "cls(c=0, c2=None, horizontal=False)", "pset": "pset(x, y, c)", "rect": "rect(x, y, w, h, c)",
    "circ": "circ(x, y, r, c)", "text": "text(s, x, y, c=7)", "btn": "btn(i)",
    "spr": "spr(n, x, y, size=16)",
    "collide_rect": "collide_rect(x1, y1, w1, h1, x2, y2, w2, h2)",
    "collide_circ": "collide_circ(x1, y1, r1, x2, y2, r2)",
    "body": "body(x, y, w=16, h=16, vx=0, vy=0, bounce=0, friction=0)",
    "physics": "physics(b, gravity=0.2)", "key": 'key("a")', "keyp": 'keyp("space")',
    "mouse_x": "mouse_x()", "mouse_y": "mouse_y()",
    "mouse_btn": "mouse_btn(i=0)", "mouse_btnp": "mouse_btnp(i=0)",
    "sfx": "sfx(n)", "stop_sfx": "stop_sfx()",
    "update": "update()", "draw": "draw()"}
API = list(SIGNATURES)
TOKENS = re.compile(
    r"(?P<com>#[^\n]*)"
    r"|(?P<str>'''[\s\S]*?('''|$)|\"\"\"[\s\S]*?(\"\"\"|$)"
    r"|\"(\\.|[^\"\\\n])*\"?|'(\\.|[^'\\\n])*'?)"
    r"|(?P<num>\b\d+(\.\d+)?\b)|(?P<word>\b[^\W\d]\w*)")
cache = (None, [])

def highlight():
    """Une couleur par caractère, recalculée seulement si le code change."""
    global cache
    src = "\n".join(lines)
    if src != cache[0]:
        cols = [7] * len(src)
        for m in TOKENS.finditer(src):
            kind, w = m.lastgroup, m.group()
            c = {"com": 13, "str": 11, "num": 9}.get(kind)
            if kind == "word":
                c = 14 if keyword.iskeyword(w) else 12 if w in API else 7
            cols[m.start():m.end()] = [c] * len(w)
        out, i = [], 0
        for line in lines:
            out.append(cols[i:i + len(line)])
            i += len(line) + 1
        cache = (src, out)
    return cache[1]

# --- Autocomplétion ---
sugg, pick = [], 0

def current_word():
    return re.search(r"[^\W\d]?\w*$", lines[cy][:cx]).group()

def suggest():
    global pick
    sugg.clear()
    pick = 0
    w = current_word()
    if len(w) < 2:
        return
    words = set(API) | set(keyword.kwlist) | set(dir(builtins))
    found = re.findall(r"\b[^\W\d]\w*", "\n".join(lines))
    if found.count(w) == 1:  # ne pas proposer le mot en cours de frappe
        found.remove(w)
    words |= set(found)
    sugg.extend(sorted((x for x in words if x.startswith(w) and x != w),
                       key=lambda x: (x not in API, x))[:6])

def accept():
    global typing
    end = sugg[pick][len(current_word()):]
    remember()
    type_text(end, False)
    typing = False
    sugg.clear()

def draw_popup():
    cw = font.size("m")[0]
    x = min(48 + (cx - left) * cw, 768 - 240)
    y = 60 + (cy - top) * 21
    if y + len(sugg) * 21 > 736:
        y -= len(sugg) * 21 + 22
    for i, w in enumerate(sugg):
        win.fill(PAL[8 if i == pick else 5], (x, y + i * 21, 236, 21))
        label(w[:21], x + 4, y + i * 21)

# --- Barre de boutons ---
BUTTONS = [(name, pg.Rect(4 + i * 127, 3, 123, 26)) for i, name in enumerate(
    ["Ouvrir", "Code", "Sprites", "Son", "Export", "Lancer"])]

def click_button(name):
    global mode, message, typing
    typing = False
    sugg.clear()
    cancel_shape()
    stop_sfx()
    close_popups()
    if name == "Ouvrir": show_carts()
    elif name == "Export": mode = "export"
    elif name in ("Code", "Stop"): mode = "code"
    elif name == "Sprites": mode = "sprites"
    elif name == "Son": mode = "son"
    elif name == "Lancer": run()
    elif name == "Annuler": restore(undo, redo)
    elif name == "Rétablir": restore(redo, undo)

def fit_start(s, width):
    """Raccourcit un texte trop long en gardant le début."""
    if font.size(s)[0] <= width:
        return s
    while s and font.size(s + "...")[0] > width:
        s = s[:-1]
    return s + "..."

def draw_toolbar():
    win.fill(PAL[1], (0, 0, 768, 32))
    for name, r in BUTTONS:
        active = (name.lower() == mode) or (name == "Ouvrir" and mode == "carts") or (name == "Lancer" and mode == "run")
        hover = r.collidepoint(pg.mouse.get_pos())
        pg.draw.rect(win, PAL[8 if active else 13 if hover else 5], r, border_radius=5)
        img = font.render(name, True, PAL[7])
        win.blit(img, img.get_rect(center=r.center))

# --- API des cartouches ---
def mix(a, b, t):
    """Mélange deux couleurs, arrondi en 16 bits (RGB 5-6-5)."""
    r, g, bl = (round(u + (v - u) * t) for u, v in zip(a, b))
    return (r & 0xF8 | r >> 5, g & 0xFC | g >> 6, bl & 0xF8 | bl >> 5)

def cls(c=0, c2=None, horizontal=False):
    """Efface l'écran ; avec c2, dégradé de c vers c2."""
    if c2 is None:
        screen.fill(PAL[c % 32])
        return
    for i in range(256):
        area = (i, 0, 1, 256) if horizontal else (0, i, 256, 1)
        screen.fill(mix(PAL[c % 32], PAL[c2 % 32], i / 255), area)
def pset(x, y, c): screen.set_at((int(x), int(y)), PAL[c % 32])
def rect(x, y, w, h, c): screen.fill(PAL[c % 32], (int(x), int(y), int(w), int(h)))
def circ(x, y, r, c): pg.draw.circle(screen, PAL[c % 32], (int(x), int(y)), int(r))
# police bitmap 5x7 : 5 colonnes par caractère (ASCII 32 à 126), bit 0 en haut
FONT5X7 = (
    "0000000000 00005F0000 0007000700 147F147F14 242A7F2A12 2313086462 3649552250 0005030000 "
    "001C224100 0041221C00 14083E0814 08083E0808 0050300000 0808080808 0060600000 2010080402 "
    "3E5149453E 00427F4000 4261514946 2141454B31 1814127F10 2745454539 3C4A494930 0171090503 "
    "3649494936 064949291E 0036360000 0056360000 0814224100 1414141414 0041221408 0201510906 "
    "324979413E 7E1111117E 7F49494936 3E41414122 7F4141221C 7F49494941 7F09090901 3E4149497A "
    "7F0808087F 00417F4100 2040413F01 7F08142241 7F40404040 7F020C027F 7F0408107F 3E4141413E "
    "7F09090906 3E4151215E 7F09192946 4649494931 01017F0101 3F4040403F 1F2040201F 3F4038403F "
    "6314081463 0708700807 6151494543 007F414100 0204081020 0041417F00 0402010204 4040404040 "
    "0001020400 2054545478 7F48444438 3844444420 384444487F 3854545418 087E090102 0C5252523E "
    "7F08040478 00447D4000 2040443D00 7F10284400 00417F4000 7C04180478 7C08040478 3844444438 "
    "7C14141408 081414187C 7C08040408 4854545420 043F444020 3C4040207C 1C2040201C 3C4030403C "
    "4428102844 0C5050503C 4464544C44 0008364100 00007F0000 0041360800 1008081008 ").split()
# accents sur deux lignes de pixels : (colonne, ligne)
ACCENTS = {"\u0301": [(3, 0), (2, 1)], "\u0300": [(1, 0), (2, 1)],
           "\u0302": [(2, 0), (1, 1), (3, 1)], "\u0308": [(1, 0), (3, 0)],
           "\u0327": [(2, 7), (1, 8)]}

def text(s, x, y, c=7):
    color, left, y = PAL[c % 32], int(x), int(y)
    x = left
    for ch in str(s).replace("’", "'").replace("œ", "oe").replace("Œ", "OE"):
        if ch == "\n":
            x, y = left, y + 10
            continue
        base, *marks = unicodedata.normalize("NFD", ch)
        code = ord(base) - 32
        glyph = bytes.fromhex(FONT5X7[code if 0 <= code < 95 else 31])  # 31 = "?"
        above = any(m != "\u0327" for m in marks)
        for col, bits in enumerate(glyph):
            for row in range(7):
                if above and base == "i" and row < 2:
                    continue  # l'accent remplace le point du i
                if bits >> row & 1:
                    screen.fill(color, (x + col, y + row, 1, 1))
        up = -2 if base.isupper() else 0
        for m in marks:
            for col, row in ACCENTS.get(m, []):
                screen.fill(color, (x + col, y + row + (up if row < 2 else 0), 1, 1))
        x += 6
def btn(i):
    keys = (pg.K_LEFT, pg.K_RIGHT, pg.K_UP, pg.K_DOWN, pg.K_w, pg.K_x)
    return pg.key.get_pressed()[keys[i]]
def spr(n, x, y, size=16):
    sheet.set_colorkey(PAL[0])  # la couleur 0 est transparente
    screen.blit(sheet, (int(x), int(y)), (n % 16 * 16, n // 16 * 16, size, size))
    sheet.set_colorkey(None)

# --- Collisions (détection seule) ---
def collide_rect(x1, y1, w1, h1, x2, y2, w2, h2):
    return x1 < x2 + w2 and x2 < x1 + w1 and y1 < y2 + h2 and y2 < y1 + h1

def collide_circ(x1, y1, r1, x2, y2, r2):
    """x, y sont les centres. Se toucher compte comme une collision."""
    return (x2 - x1) ** 2 + (y2 - y1) ** 2 <= (r1 + r2) ** 2

# --- Physique ---
def body(x, y, w=16, h=16, vx=0, vy=0, bounce=0, friction=0):
    return SimpleNamespace(x=x, y=y, w=w, h=h, vx=vx, vy=vy,
                           bounce=bounce, friction=friction, on_ground=False)

def physics(b, gravity=0.2):
    """Avance un corps d'une image ; les bords de l'écran sont solides."""
    b.vy += gravity
    b.x += b.vx
    b.y += b.vy
    b.on_ground = False
    if b.x < 0 or b.x + b.w > 256:
        b.x = max(0, min(256 - b.w, b.x))
        b.vx = -b.vx * b.bounce
    if b.y < 0:
        b.y, b.vy = 0, -b.vy * b.bounce
    elif b.y + b.h >= 256:
        b.y = 256 - b.h
        b.vy = -b.vy * b.bounce
        if abs(b.vy) <= abs(gravity):  # évite les micro-rebonds
            b.vy = 0
            b.on_ground = True
        b.vx *= 1 - b.friction

# --- Clavier et souris ---
keys_hit, clicks = set(), set()  # appuis survenus pendant cette image

def key(name):
    """Touche maintenue : key("a"), key("space"), key("left shift")."""
    return pg.key.get_pressed()[pg.key.key_code(name)]

def keyp(name): return pg.key.key_code(name) in keys_hit
def mouse_x(): return max(0, min(255, pg.mouse.get_pos()[0] // 3))
def mouse_y(): return max(0, min(255, (pg.mouse.get_pos()[1] - TOP) // 3))
def mouse_btn(i=0): return pg.mouse.get_pressed()[i]  # 0 gauche, 1 milieu, 2 droit
def mouse_btnp(i=0): return i in clicks

# --- Sons : 16 effets de 32 pas sur 4 pistes, synthétisés en 16 bits ---
WAVES = ["Carré", "Triangle", "Scie", "Sinus", "Bruit"]
NOTE_NAMES = "Do Do# Ré Ré# Mi Fa Fa# Sol Sol# La La# Si".split()

TRACKS = 4
TRACK_COLORS = [9, 11, 12, 14]  # couleur des notes de chaque piste
track = 0                       # piste en cours d'édition

def new_track(wave=0, notes=()):
    notes = [int(n) if 0 <= int(n) < 36 else -1 for n in notes]
    return {"wave": int(wave) % 5, "notes": (notes + [-1] * 32)[:32]}  # -1 = silence

def new_sound(speed=8, tracks=()):
    tracks = [new_track(t["wave"], t["notes"]) for t in tracks][:TRACKS]
    tracks += [new_track(i % 4) for i in range(len(tracks), TRACKS)]
    return {"speed": max(1, min(30, int(speed))), "tracks": tracks}

sounds = [new_sound() for _ in range(16)]
snd = 0                  # son en cours d'édition
playing = (None, 0)      # (numéro, instant du départ)

def wave_value(kind, p):
    """Valeur entre -1 et 1 pour une phase p entre 0 et 1."""
    if kind == 0: return 1 if p < 0.5 else -1
    if kind == 1: return 4 * abs(p - 0.5) - 1
    if kind == 2: return 2 * p - 1
    if kind == 3: return math.sin(2 * math.pi * p)
    return random.uniform(-1, 1)

def synth_track(part, speed, rate):
    out = array.array("h")
    used = [i for i, n in enumerate(part["notes"]) if n >= 0]
    size = rate // speed
    fade = rate // 500  # 2 ms, évite les claquements
    phase, held = 0.0, 0.0
    for note in part["notes"][:used[-1] + 1 if used else 0]:
        if note < 0:
            out.extend([0] * size)
            continue
        freq = 130.81 * 2 ** (note / 12)  # note 0 = Do grave
        for i in range(size):
            phase += freq / rate
            if part["wave"] == 4:
                if phase >= 0.125:  # le bruit change de valeur selon la note
                    phase, held = 0.0, random.uniform(-1, 1)
                v = held
            else:
                v = wave_value(part["wave"], phase % 1)
            out.append(int(v * 8000 * min(1, i / fade, (size - i) / fade)))
    return out

def synth(sound, rate):
    """Mélange les 4 pistes ; 4 x 8000 tient dans les 16 bits."""
    parts = [synth_track(t, sound["speed"], rate) for t in sound["tracks"]]
    out = array.array("h", [0] * max(map(len, parts)))
    for part in parts:
        for i, v in enumerate(part):
            out[i] += v
    return out

def sfx(n):
    global playing
    info = pg.mixer.get_init()
    if not info:  # pas de sortie audio
        return
    samples = synth(sounds[n % 16], info[0])
    if not samples:
        return
    if info[2] > 1:  # duplique pour la stéréo
        samples = array.array("h", [v for v in samples for _ in range(info[2])])
    pg.mixer.Sound(buffer=samples.tobytes()).play()
    playing = (n % 16, pg.time.get_ticks())

def stop_sfx():
    global playing
    if pg.mixer.get_init():
        pg.mixer.stop()
    playing = (None, 0)

SOUND_BUTTONS = [(n, pg.Rect(x, 42, w, 30)) for n, x, w in [
    ("prev", 16, 34), ("next", 160, 34), ("wave", 204, 130), ("slow", 344, 34),
    ("fast", 488, 34), ("play", 532, 110), ("clear", 650, 102)]]
TRACK_BUTTONS = [pg.Rect(48 + i * 178, 672, 170, 28) for i in range(TRACKS)]

held, repeat_at = None, 0  # bouton de vitesse maintenu, prochaine répétition

def change_speed(name):
    d = sounds[snd]
    d["speed"] = max(1, min(30, d["speed"] + (1 if name == "fast" else -1)))

def repeat_speed():
    """Répète - ou + tant que le clic reste enfoncé sur le bouton."""
    global held, repeat_at
    if held is None:
        return
    if mode != "son" or not pg.mouse.get_pressed()[0]:
        held = None
        return
    r = dict(SOUND_BUTTONS)[held]
    if r.collidepoint(pg.mouse.get_pos()) and pg.time.get_ticks() >= repeat_at:
        change_speed(held)
        repeat_at = pg.time.get_ticks() + 80

def sound_press(pos, button):
    global snd, held, repeat_at, track
    for i, r in enumerate(TRACK_BUTTONS):
        if button == 1 and r.collidepoint(pos):
            track = i
            return
    for name, r in SOUND_BUTTONS:
        if button == 1 and r.collidepoint(pos):
            if name in ("prev", "next"):
                stop_sfx()
                snd = (snd + (1 if name == "next" else -1)) % 16
            elif name == "play":
                sfx(snd)
            else:
                remember()
                d = sounds[snd]
                part = d["tracks"][track]
                if name == "wave": part["wave"] = (part["wave"] + 1) % len(WAVES)
                elif name == "clear": part["notes"] = [-1] * 32
                else:
                    change_speed(name)
                    held, repeat_at = name, pg.time.get_ticks() + 400
            return
    if 48 <= pos[0] < 752 and 90 <= pos[1] < 666 and button in (1, 3):
        remember()  # un tracé complet = une annulation
        sound_paint(pos, button == 3)

def sound_paint(pos, erase):
    if 48 <= pos[0] < 752 and 90 <= pos[1] < 666:
        step, note = (pos[0] - 48) // 22, 35 - (pos[1] - 90) // 16
        sounds[snd]["tracks"][track]["notes"][step] = -1 if erase else note

def draw_sound():
    d = sounds[snd]
    part = d["tracks"][track]
    titles = {"prev": "<", "next": ">", "wave": WAVES[part["wave"]], "slow": "-",
              "fast": "+", "play": "Écouter", "clear": "Effacer"}
    for name, r in SOUND_BUTTONS:
        pg.draw.rect(win, PAL[5], r, border_radius=5)
        img = font.render(titles[name], True, PAL[7])
        win.blit(img, img.get_rect(center=r.center))
    label(f"Son {snd}", 66, 48, INK)
    label(f"Vit. {d['speed']}", 394, 48, INK)
    for note in range(36):
        y = 90 + (35 - note) * 16
        row = (60, 45, 50) if "#" in NOTE_NAMES[note % 12] else (35, 25, 30)
        for step in range(32):
            win.fill(row if step // 4 % 2 == 0 else [v + 15 for v in row],
                     (48 + step * 22, y, 21, 15))
        if note % 12 == 0:
            label(f"Do{note // 12 + 3}", 8, y - 3, INK)
    # les autres pistes en petit, la piste éditée par-dessus
    for i in [i for i in range(TRACKS) if i != track] + [track]:
        for step, note in enumerate(d["tracks"][i]["notes"]):
            if note >= 0:
                x, y = 48 + step * 22, 90 + (35 - note) * 16
                area = (x, y, 21, 15) if i == track else (x + 6, y + 4, 9, 7)
                win.fill(PAL[TRACK_COLORS[i]], area)
    for i, r in enumerate(TRACK_BUTTONS):
        pg.draw.rect(win, PAL[5], r, border_radius=5)
        win.fill(PAL[TRACK_COLORS[i]], (48 + i * 178 + 8, 678, 16, 16))
        if i == track:
            pg.draw.rect(win, PAL[8], r, 3, border_radius=5)
        label(f"Piste {i + 1}", 48 + i * 178 + 36, 676)
    if playing[0] == snd:
        step = (pg.time.get_ticks() - playing[1]) * d["speed"] // 1000
        if step < 32:
            pg.draw.rect(win, PAL[7], (48 + step * 22, 90, 21, 576), 2)
    # aperçu de la forme d'onde
    random.seed(1)
    curve = [(48 + x, 736 - int(30 * wave_value(part["wave"], x / 176 % 1)))
             for x in range(0, 705, 4 if part["wave"] == 4 else 1)]
    random.seed()
    pg.draw.lines(win, PAL[8], False, curve, 2)

def cart_path(name):
    return os.path.join(CARTS, name + ".cart")

def cart_list():
    try:
        names = os.listdir(CARTS)
    except OSError:
        return []
    return sorted((f[:-5] for f in names if f.endswith(".cart")), key=str.lower)

def load(name, source=None):
    """Charge la cartouche, ou en prépare une neuve si elle n'existe pas."""
    global path, mode, message, cx, cy, top, left, sprite, anchor, icon
    anchor = None
    source = source or cart_path(name)
    code, rows, image = DEMO, None, None
    picture = None
    loaded = []
    if os.path.exists(source):
        try:
            with open(source, encoding="utf-8") as f:
                cart = json.load(f)
            code = cart["code"]
            if "icon" in cart:
                n = 128 if cart["icon"]["size"] == 128 else 64
                data = zlib.decompress(base64.b64decode(cart["icon"]["data"]))
                picture = pg.image.frombytes(data, (n, n), "RGB")
            loaded = [new_sound(d["speed"], d.get("tracks") or [d])
                      for d in cart.get("sounds", [])][:16]
            if "sheet" in cart:
                data = zlib.decompress(base64.b64decode(cart["sheet"]))
                image = pg.image.frombytes(data, (256, 256), "RGB")
            else:  # anciennes cartouches : une lettre par couleur
                rows = cart["sprites"]
                k = 256 // len(rows)
                pixels = [(x * k, y * k, k, int(c, 32))
                          for y, row in enumerate(rows) for x, c in enumerate(row)]
        except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError, zlib.error) as e:
            message = f"Impossible de charger {name} : {e}"
            return False
    set_tab(False)
    icon = picture or pg.Surface((64, 64))
    stop_sfx()
    sounds[:] = loaded + [new_sound() for _ in range(16 - len(loaded))]
    sheet.fill(PAL[0])
    if image:
        sheet.blit(image, (0, 0))
    elif rows is None:  # petit sprite de démonstration (numéro 1)
        pg.draw.circle(sheet, PAL[10], (24, 8), 8)
    else:
        for x, y, k, c in pixels:
            sheet.fill(PAL[c % 32], (x, y, k, k))
    lines[:] = code.split("\n")
    for history in (undo, redo):
        for stack in history.values():
            stack.clear()
    sugg.clear()
    cancel_shape()
    cx = cy = top = left = 0
    sprite, path = 1, cart_path(name)
    mode, message = "code", "Projet : " + name
    return True

# --- Projets ---
CONFIG = os.path.join(HOME_DIR, "config.json")

def set_projects_folder(folder):
    """Change le dossier par défaut et s'en souvient au prochain lancement."""
    global CARTS, scroll, chosen, message
    save_current()
    CARTS, scroll, chosen = folder, 0, 0
    try:
        os.makedirs(HOME_DIR, exist_ok=True)
        with open(CONFIG, "w", encoding="utf-8") as f:
            json.dump({"projects": folder}, f)
    except OSError as e:
        message = f"Dossier non mémorisé : {e}"
        return
    message = "Dossier des projets changé"

def clean_name(name):
    return re.sub(r"[^\w\- ]", "", name).strip()

def current_name():
    return os.path.basename(path)[:-5]

def free_path(folder, name):
    """Chemin qui n'écrase aucun fichier existant."""
    target, n = os.path.join(folder, name + ".cart"), 2
    while os.path.exists(target):
        target = os.path.join(folder, f"{name} ({n}).cart")
        n += 1
    return target

def save_current():
    global message
    result = save()
    if result.startswith("Sauvegardé"):
        return True
    message = result
    return False

def open_project(name):
    global mode, typed
    typed = ""
    if path == cart_path(name):
        mode = "code"
    elif save_current():
        load(name)

def open_file(source):
    global path
    if save_current() and load(os.path.basename(source)[:-5], source):
        path = source  # Ctrl+S réécrit ce fichier, où qu'il soit

def rename_project(old, new):
    global path, message
    new = clean_name(new)
    if not new or new == old:
        return
    source, target = cart_path(old), cart_path(new)
    if os.path.exists(target) and not os.path.samefile(source, target):
        message = f"« {new} » existe déjà"
        return
    current = path == source
    os.rename(source, target)
    if current:
        path = target
    message = f"Renommé : {new}"

def duplicate_project(name):
    global message
    if path == cart_path(name) and not save_current():
        return
    target = free_path(CARTS, name + " copie")
    shutil.copy(cart_path(name), target)
    message = "Copie créée : " + os.path.basename(target)[:-5]

def delete_project(name):
    """Déplace le projet dans la corbeille du dossier : rien n'est perdu."""
    global message, mode
    trash = os.path.join(CARTS, "_corbeille")
    os.makedirs(trash, exist_ok=True)
    current = path == cart_path(name)
    shutil.move(cart_path(name), free_path(trash, name))
    if current:
        others = cart_list()
        load(others[0] if others else "jeu")
        mode = "carts"
    message = f"{name} : déplacé dans _corbeille"

def copy_project(name, folder):
    global message
    if path == cart_path(name) and not save_current():
        return
    target = free_path(folder, name)
    shutil.copy(cart_path(name), target)
    message = "Copié : " + target

def save_as(folder):
    """Le projet en cours est désormais enregistré dans ce dossier."""
    global path, message
    previous, path = path, free_path(folder, current_name())
    if save_current():
        message = "Sauvegardé ici : " + path
    else:
        path = previous

def open_folder(folder):
    """Montre un dossier dans l'explorateur du système."""
    global message
    try:
        os.makedirs(folder, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(folder)
        else:
            tool = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.Popen([tool, folder], env=system_env(),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        message = folder
    except OSError:
        message = "Dossier : " + folder

# --- Écrans Ouvrir et Export : des zones cliquables ---
menu = None     # (projet, position) : menu ouvert par un clic
dialog = None   # renommer ou confirmer une suppression
browser = None  # choix d'un dossier ou d'un fichier
scroll = 0

def close_popups():
    global menu, dialog, browser
    menu = dialog = browser = None

def show_carts():
    global mode, typed, chosen, scroll
    close_popups()
    mode, typed, chosen, scroll = "carts", "", 0, 0

def ask(kind, name):
    global menu, dialog
    menu, dialog = None, {"kind": kind, "name": name, "text": name}

def confirm_dialog():
    global dialog, message
    d, dialog = dialog, None
    try:
        if d["kind"] == "rename":
            rename_project(d["name"], d["text"])
        else:
            delete_project(d["name"])
    except OSError as e:
        message = f"Impossible : {e}"

def browse(purpose, name=None):
    global menu, browser
    menu = None
    start = CARTS if os.path.isdir(CARTS) else os.path.expanduser("~")
    browser = {"purpose": purpose, "name": name, "folder": os.path.abspath(start), "scroll": 0}

def browser_entries():
    """(libellé, chemin, est un dossier)"""
    folder = browser["folder"]
    parent = os.path.dirname(folder)
    out = [(".. (dossier parent)", parent, True)] if parent != folder else []
    if sys.platform == "win32" and parent == folder:  # autres lecteurs
        out += [(f"{c}:", f"{c}:\\", True) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                if os.path.exists(f"{c}:\\")]
    try:
        names = sorted(os.listdir(folder), key=str.lower)
    except OSError:
        return out
    paths = [(n, os.path.join(folder, n)) for n in names if not n.startswith(".")]
    out += [(n + os.sep, p, True) for n, p in paths if os.path.isdir(p)]
    if browser["purpose"] == "openfile":
        out += [(n, p, False) for n, p in paths if n.endswith(".cart") and os.path.isfile(p)]
    return out

def browser_pick(target, is_folder):
    global browser
    if is_folder:
        browser.update(folder=target, scroll=0)
    else:
        browser = None
        open_file(target)

def browser_choose():
    global browser, message
    b, browser = browser, None
    try:
        if b["purpose"] == "projects": set_projects_folder(b["folder"])
        elif b["purpose"] == "saveas": save_as(b["folder"])
        else: copy_project(b["name"], b["folder"])
    except OSError as e:
        message = f"Impossible : {e}"

def click_project(name, index, pos):
    global menu, chosen
    chosen = index
    menu = (name, (min(pos[0], 768 - 230), min(pos[1], 768 - 160)))

def menu_action(action, name):
    global menu, message
    menu = None
    try:
        if action == "Ouvrir": open_project(name)
        elif action == "Renommer": ask("rename", name)
        elif action == "Dupliquer": duplicate_project(name)
        elif action == "Copier vers...": browse("copyto", name)
        else: ask("delete", name)
    except OSError as e:
        message = f"Impossible : {e}"

def fit(s, width):
    """Raccourcit un texte trop long en gardant la fin."""
    if font.size(s)[0] <= width:
        return s
    while s and font.size("..." + s)[0] > width:
        s = s[1:]
    return "..." + s

# chaque élément : (rectangle, texte, action, style)
def carts_items():
    items = []
    def add(r, t, action=None, style="text"):
        items.append((pg.Rect(r), t, action, style))
    if browser:
        titles = {"projects": "Choisir le dossier des projets", "saveas": "Enregistrer le projet dans...",
                  "copyto": "Copier le projet vers...", "openfile": "Ouvrir un fichier .cart"}
        add((16, 44, 736, 24), titles[browser["purpose"]])
        add((16, 72, 736, 24), fit(browser["folder"], 720), None, "dim")
        entries = browser_entries()
        first = browser["scroll"] = max(0, min(browser["scroll"], len(entries) - 24))
        for i, (title, target, is_folder) in enumerate(entries[first:first + 24]):
            add((16, 106 + i * 25, 736, 24), title,
                lambda t=target, d=is_folder: browser_pick(t, d), "row")
        if browser["purpose"] != "openfile":
            add((16, 724, 240, 32), "Choisir ce dossier", browser_choose, "button")
        add((268, 724, 140, 32), "Annuler", close_popups, "button")
        return items
    add((16, 44, 736, 24), "Nouveau projet : tape un nom puis Entrée")
    add((16, 70, 736, 24), typed + "_", None, "input")
    for i, (t, action) in enumerate([
            ("Ouvrir le dossier", lambda: open_folder(CARTS)),
            ("Changer de dossier", lambda: browse("projects")),
            ("Ouvrir un fichier", lambda: browse("openfile")),
            ("Enregistrer sous", lambda: browse("saveas"))]):
        add((16 + i * 186, 104, 178, 30), t, action, "button")
    add((16, 144, 736, 24), "Dossier : " + fit(CARTS, 640), None, "dim")
    names = cart_list()
    for i, name in enumerate(names[scroll:scroll + 23]):
        index = scroll + i
        here = path == cart_path(name)
        add((16, 176 + i * 25, 736, 24), name + ("   (en cours)" if here else ""),
            lambda n=name, k=index: click_project(n, k, pg.mouse.get_pos()),
            "selected" if index == chosen else "row")
    if not names:
        add((16, 176, 736, 24), "Aucun projet dans ce dossier.", None, "dim")
    add((16, 748, 736, 20), "Clic sur un projet : ouvrir, renommer, supprimer...", None, "dim")
    if menu:
        name, (x, y) = menu
        items = [(r, t, None, s) for r, t, _, s in items]  # le menu seul répond
        for i, action in enumerate(["Ouvrir", "Renommer", "Dupliquer", "Copier vers...", "Supprimer"]):
            add((x, y + i * 31, 220, 30), action,
                lambda a=action, n=name: menu_action(a, n), "button")
    if dialog:
        items = [(r, t, None, s) for r, t, _, s in items]
        add((134, 290, 500, 190), "", None, "panel")
        if dialog["kind"] == "rename":
            add((154, 310, 460, 24), "Nouveau nom :")
            add((154, 350, 460, 28), dialog["text"] + "_", None, "input")
            yes = "Renommer"
        else:
            add((154, 310, 460, 24), fit(f"Supprimer « {dialog['name']} » ?", 460))
            add((154, 350, 460, 24), "Il sera déplacé dans _corbeille.", None, "dim")
            yes = "Supprimer"
        add((154, 420, 220, 36), yes, confirm_dialog, "button")
        add((394, 420, 220, 36), "Annuler", close_popups, "button")
    return items

def draw_items(items):
    mouse_pos = pg.mouse.get_pos()
    for r, t, action, style in items:
        hover = action is not None and r.collidepoint(mouse_pos)
        if style == "button":
            pg.draw.rect(win, PAL[8 if hover else 5], r, border_radius=6)
            small = font.size(t)[0] > r.w - 10  # police étroite si besoin
            img = (tool_font if small else font).render(t, True, PAL[7])
            win.blit(img, img.get_rect(center=r.center))
            continue
        if style == "panel":
            pg.draw.rect(win, PAL[1], r, border_radius=8)
            pg.draw.rect(win, PAL[7], r, 2, border_radius=8)
            continue
        if style in ("input", "selected") or (style == "row" and hover):
            win.fill(PAL[5] if style != "input" else PAL[0], r)
        label(t, r.x + 4, r.y + 2, {"dim": 6, "input": 10}.get(style, 7))

def ui_items():
    return carts_items() if mode == "carts" else export_items()

def ui_click(pos):
    global menu
    for r, t, action, style in reversed(ui_items()):
        if action and r.collidepoint(pos):
            action()
            return
    menu = None  # clic en dehors du menu : il se ferme

def draw_carts():
    draw_items(carts_items())

def draw_export():
    draw_items(export_items())

def ui_wheel(step):
    global scroll
    if browser:
        browser["scroll"] = max(0, browser["scroll"] - step * 3)
    elif mode == "carts" and not (menu or dialog):
        scroll = max(0, min(scroll - step * 3, len(cart_list()) - 23))

def carts_key(k):
    global typed, chosen, scroll
    if k == pg.K_ESCAPE:
        close_popups()
    elif dialog:
        if k in (pg.K_RETURN, pg.K_KP_ENTER): confirm_dialog()
        elif k == pg.K_BACKSPACE: dialog["text"] = dialog["text"][:-1]
    elif not (menu or browser):
        names = cart_list()
        if k in (pg.K_RETURN, pg.K_KP_ENTER):
            name = clean_name(typed)
            if name or names:
                open_project(name or names[min(chosen, len(names) - 1)])
        elif k == pg.K_BACKSPACE: typed = typed[:-1]
        elif k == pg.K_DELETE and names: ask("delete", names[min(chosen, len(names) - 1)])
        elif k in (pg.K_UP, pg.K_DOWN):
            chosen = max(0, min(len(names) - 1, chosen + (1 if k == pg.K_DOWN else -1)))
            scroll = max(min(scroll, chosen), chosen - 22)

def carts_text(t):
    global typed
    if dialog and dialog["kind"] == "rename":
        dialog["text"] = (dialog["text"] + t)[:40]
    elif not (menu or dialog or browser):
        typed = (typed + t)[:40]

# --- Export ---
# Un jeu exporté = le « lecteur » (PapyPython lui-même) + le projet ajouté dedans.
KINDS = ["HTML", "Windows", "macOS", "Linux"]
HOST = {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux")
PLAYERS = {"HTML": "web.zip", "Windows": "PapyPython.exe",
           "macOS": "PapyPython-macos.zip", "Linux": "PapyPython"}
job = None          # export en cours (fil d'exécution)
export_status = ""
export_log = ""

def system_env():
    """Environnement normal pour lancer un autre programme depuis l'application."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if original:
            env["LD_LIBRARY_PATH"] = original
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env

def find_python():
    if not getattr(sys, "frozen", False):
        return sys.executable
    where = os.pathsep.join(["/opt/homebrew/bin", "/usr/local/bin", os.environ.get("PATH", "")])
    return shutil.which("python3", path=where) or shutil.which("python", path=where)

def source_file():
    if getattr(sys, "frozen", False):
        return os.path.join(BUNDLE, "console.py")
    return os.path.abspath(__file__)

def cache_dir():
    """Lecteurs construits sur cet ordinateur, refaits si PapyPython change."""
    with open(source_file(), "rb") as f:
        return os.path.join(HOME_DIR, "players", format(zlib.crc32(f.read()), "08x"))

def valid_player(kind, file):
    if kind == "macOS" and os.path.isdir(file):
        return True
    if not os.path.isfile(file):
        return False
    if kind in ("HTML", "macOS"):
        return zipfile.is_zipfile(file)
    with open(file, "rb") as f:
        head = f.read(20)
    if kind == "Windows":
        return head[:2] == b"MZ"
    return head[:4] == b"\x7fELF"

def find_player(kind):
    """Chemin d'un lecteur déjà disponible, ou None."""
    if getattr(sys, "frozen", False) and kind == HOST:
        if kind != "macOS":
            return sys.executable
        if ".app/Contents/MacOS" in sys.executable:
            return sys.executable.split(".app/Contents/MacOS")[0] + ".app"
    for folder in (os.path.join(BASE, "players"), os.path.join(BUNDLE, "players"), cache_dir()):
        file = os.path.join(folder, PLAYERS[kind])
        if valid_player(kind, file):
            return file
    return None

def player_status(kind):
    if find_player(kind):
        return "prêt"
    if kind in (HOST, "HTML"):
        if find_python():
            return "préparé au 1er export (internet requis)"
        return "installe Python (python.org)"
    return "manque : players/" + PLAYERS[kind]

def build_player(kind, log):
    """Construit une fois le lecteur de ce système (ou le lecteur web)."""
    python = find_python()
    if not python:
        raise RuntimeError("Python introuvable (python.org)")
    def call(*args, cwd=None):
        log.write("$ " + " ".join(args) + "\n")
        log.flush()
        subprocess.check_call(list(args), stdout=log, stderr=subprocess.STDOUT,
                              env=system_env(), cwd=cwd, timeout=600)
    # environnement isolé : fonctionne aussi avec Homebrew et Raspberry Pi
    venv = os.path.join(HOME_DIR, "venv")
    exe = os.path.join(venv, "Scripts", "python.exe") if HOST == "Windows" else os.path.join(venv, "bin", "python")
    if not os.path.exists(exe):
        call(python, "-m", "venv", venv)
    tools = ["pygbag"] if kind == "HTML" else ["pygame-ce", "pyinstaller"]
    call(exe, "-m", "pip", "install", *tools)
    out = cache_dir()
    os.makedirs(out, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        if kind == "HTML":
            app = os.path.join(tmp, "papygame")
            os.makedirs(app)
            shutil.copy(source_file(), os.path.join(app, "main.py"))
            with open(os.path.join(app, "game.cart"), "w") as f:
                f.write("{}")  # remplacé à chaque export
            picture = os.path.join(os.path.dirname(source_file()), "icon.png")
            extra = ["--icon", picture] if os.path.exists(picture) else []
            call(exe, "-m", "pygbag", *extra, "--build", app)
            shutil.make_archive(os.path.join(out, "web"), "zip", os.path.join(app, "build", "web"))
        else:
            mac = kind == "macOS"
            args = [exe, "-m", "PyInstaller", "--noconfirm", "--windowed",
                    "--onedir" if mac else "--onefile", "--name", "PapyPython",
                    "--distpath", os.path.join(tmp, "dist"), "--workpath", os.path.join(tmp, "work"),
                    "--specpath", tmp]
            icon_file = os.path.join(os.path.dirname(source_file()), "icon.icns" if mac else "icon.ico")
            if kind != "Linux" and os.path.exists(icon_file):
                args += ["--icon", icon_file]
            call(*args, source_file())
            if mac:
                call("ditto", "-c", "-k", "--keepParent", os.path.join(tmp, "dist", "PapyPython.app"),
                     os.path.join(out, PLAYERS[kind]))
            else:
                shutil.copy(os.path.join(tmp, "dist", PLAYERS[kind]), os.path.join(out, PLAYERS[kind]))
    return os.path.join(out, PLAYERS[kind])

def icon_pngs():
    """L'icône du projet en PNG à plusieurs tailles, ou {} si elle est vide."""
    if not any(pg.image.tobytes(icon, "RGB")):
        return {}
    out = {}
    for n in (16, 24, 32, 48, 64, 128, 256, 512):
        big = pg.transform.scale(icon, (n, n))
        big.set_colorkey(PAL[0])  # le noir devient transparent
        clear = pg.Surface((n, n), pg.SRCALPHA)
        clear.blit(big, (0, 0))
        buffer = io.BytesIO()
        pg.image.save(clear, buffer, "icon.png")
        out[n] = buffer.getvalue()
    return out

def icns_bytes(pngs):
    """Icône macOS : une suite de blocs PNG."""
    kinds = {b"icp4": 16, b"icp5": 32, b"ic07": 128, b"ic08": 256, b"ic09": 512}
    body = b"".join(k + struct.pack(">I", len(pngs[n]) + 8) + pngs[n] for k, n in kinds.items())
    return b"icns" + struct.pack(">I", len(body) + 8) + body

def patch_exe_icon(data, pngs):
    """Remplace sur place les images d'icône d'un .exe Windows."""
    data = bytearray(data)
    u16 = lambda o: struct.unpack_from("<H", data, o)[0]
    u32 = lambda o: struct.unpack_from("<I", data, o)[0]
    pe = u32(0x3C)
    optional = pe + 24
    directories = optional + (112 if u16(optional) == 0x20B else 96)
    table = optional + u16(pe + 20)
    sections = [(u32(table + i * 40 + 12), u32(table + i * 40 + 8), u32(table + i * 40 + 20))
                for i in range(u16(pe + 6))]
    def offset(rva):
        return next(raw + rva - start for start, size, raw in sections if start <= rva < start + size)
    if not u32(directories + 16):  # aucune ressource dans ce fichier
        return bytes(data)
    root = offset(u32(directories + 16))
    def entries(at):
        count = u16(at + 12) + u16(at + 14)
        return [(u32(at + 16 + i * 8), u32(at + 20 + i * 8) & 0x7FFFFFFF) for i in range(count)]
    def leaves(kind):
        """numéro -> position de la description des données (une par ressource)."""
        for ident, sub in entries(root):
            if ident == kind:
                return {n: root + entries(root + d)[0][1] for n, d in entries(root + sub)}
        return {}
    images = leaves(3)  # RT_ICON
    for leaf in leaves(14).values():  # RT_GROUP_ICON
        group = offset(u32(leaf))
        for i in range(u16(group + 4)):
            e = group + 6 + i * 14
            size, ident = data[e] or 256, u16(e + 12)
            png = pngs.get(size)
            if not png or ident not in images:
                continue
            desc = images[ident]
            start, room = offset(u32(desc)), u32(desc + 4)
            if len(png) <= room:
                data[start:start + room] = png + bytes(room - len(png))
                struct.pack_into("<I", data, desc + 4, len(png))
                struct.pack_into("<HHI", data, e + 4, 1, 32, len(png))
    return bytes(data)

def replace_in_tar(content, cart):
    inner = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as a, tarfile.open(fileobj=inner, mode="w:gz") as b:
        for entry in a.getmembers():
            data = a.extractfile(entry).read() if entry.isfile() else None
            if entry.name.endswith("game.cart"):
                data, entry.size = cart, len(cart)
            b.addfile(entry, None if data is None else io.BytesIO(data))
    return inner.getvalue()

def inject(kind, template, name, cart, pngs, out):
    """Fabrique le jeu final à partir d'un lecteur et du projet."""
    if kind in ("Windows", "Linux"):
        with open(template, "rb") as f:
            data = f.read()
        if data.endswith(MAGIC):  # le lecteur contient déjà un jeu : on le retire
            data = data[:-16 - struct.unpack("<Q", data[-16:-8])[0]]
        if kind == "Windows" and pngs:
            try:
                data = patch_exe_icon(data, pngs)
            except (struct.error, IndexError, KeyError, StopIteration):
                pass  # icône d'origine conservée, le jeu reste valable
        target = os.path.join(out, name + (".exe" if kind == "Windows" else ""))
        with open(target, "wb") as f:
            f.write(data + cart + struct.pack("<Q", len(cart)) + MAGIC)
        os.chmod(target, 0o755)
    elif kind == "HTML":
        target = os.path.join(out, name + "-web.zip")
        with zipfile.ZipFile(template) as src, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as dst:
            for item in src.infolist():
                content = src.read(item)
                if item.filename.endswith(".apk"):
                    inner = io.BytesIO()
                    with zipfile.ZipFile(io.BytesIO(content)) as a, zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as b:
                        for entry in a.infolist():
                            is_cart = entry.filename.endswith("game.cart")
                            b.writestr(entry, cart if is_cart else a.read(entry))
                    content = inner.getvalue()
                elif item.filename.endswith(".tar.gz"):  # seconde copie du jeu
                    content = replace_in_tar(content, cart)
                elif item.filename == "favicon.png" and pngs:
                    content = pngs[64]
                dst.writestr(item, content)
    elif os.path.isdir(template):  # macOS, depuis un Mac
        target = os.path.join(out, name + "-mac.zip")
        with tempfile.TemporaryDirectory() as tmp:
            app = os.path.join(tmp, name + ".app")
            shutil.copytree(template, app, symlinks=True)
            resources = os.path.join(app, "Contents", "Resources")
            with open(os.path.join(resources, "game.cart"), "wb") as f:
                f.write(cart)
            for file in os.listdir(resources):
                if file.endswith(".icns") and pngs:
                    with open(os.path.join(resources, file), "wb") as f:
                        f.write(icns_bytes(pngs))
            subprocess.call(["xattr", "-cr", app])
            subprocess.check_call(["codesign", "--force", "--deep", "-s", "-", app])
            subprocess.check_call(["ditto", "-c", "-k", "--keepParent", app, target])
    else:  # macOS, depuis Windows ou Linux : on réécrit le zip
        target = os.path.join(out, name + "-mac.zip")
        with zipfile.ZipFile(template) as src, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as dst:
            app = None
            for item in src.infolist():
                top, _, rest = item.filename.partition("/")
                if not top.endswith(".app"):
                    continue
                app, content = top, src.read(item)
                if rest.startswith("Contents/Resources/") and rest.endswith(".icns") and pngs:
                    content = icns_bytes(pngs)
                if rest == "Contents/Resources/game.cart":
                    continue
                item.filename = name + ".app/" + rest
                dst.writestr(item, content)  # garde droits et liens symboliques
            if app is None:
                raise RuntimeError("lecteur macOS invalide")
            info = zipfile.ZipInfo(name + ".app/Contents/Resources/game.cart")
            info.external_attr = 0o100644 << 16
            dst.writestr(info, cart)
    return target

def export_worker(kind, name, cart, pngs, out):
    global export_status, message
    try:
        with open(export_log, "w", encoding="utf-8") as log:
            try:
                template = find_player(kind)
                if not template:
                    if kind not in (HOST, "HTML"):
                        raise RuntimeError(f"ajoute players/{PLAYERS[kind]} (voir GitHub Actions)")
                    export_status = f"{kind} : préparation du lecteur, quelques minutes..."
                    template = build_player(kind, log)
                target = inject(kind, template, name, cart, pngs, out)
                export_status = "Terminé : " + os.path.basename(target)
            except Exception as e:
                traceback.print_exc(file=log)
                export_status = f"Échec {kind} : {e}"
    except OSError as e:
        export_status = f"Échec {kind} : {e}"
    message = export_status

def export(kind):
    global job, export_status, export_log, message
    if job and job.is_alive():
        message = "Un export est déjà en cours"
        return
    if not save_current():
        return
    try:
        name = current_name()
        out = os.path.join(BASE, "export", name)
        os.makedirs(out, exist_ok=True)
        with open(path, "rb") as f:
            cart = f.read()
        export_log = os.path.join(out, "export.log")
        export_status = message = f"Export {kind} en cours..."
        job = threading.Thread(target=export_worker,
                               args=(kind, name, cart, icon_pngs(), out), daemon=True)
        job.start()
    except OSError as e:
        export_status = message = f"Échec de l'export : {e}"

def export_items():
    items = []
    def add(r, t, action=None, style="text"):
        items.append((pg.Rect(r), t, action, style))
    add((24, 52, 720, 24), fit(f"Exporter le projet « {current_name()} »", 700))
    for i, kind in enumerate(KINDS):
        y = 100 + i * 62
        add((24, y, 170, 46), kind, lambda k=kind: export(k), "button")
        add((214, y + 12, 540, 24), player_status(kind), None, "dim")
    add((24, 366, 300, 34), "Ouvrir le dossier d'export",
        lambda: open_folder(os.path.join(BASE, "export", current_name())), "button")
    add((24, 414, 720, 24), fit(os.path.join(BASE, "export", current_name()), 700), None, "dim")
    add((24, 456, 720, 24), fit(export_status, 700), None, "input")
    if export_status.startswith(("Échec", "Export")) or "préparation" in export_status:
        try:
            with open(export_log, encoding="utf-8", errors="replace") as f:
                tail = f.read()[-3000:].splitlines()[-8:]
        except OSError:
            tail = []
        for i, line in enumerate(tail):
            add((24, 492 + i * 22, 720, 22), fit(line, 700), None, "dim")
    add((24, 700, 720, 24), "HTML : mettre le zip en ligne (itch.io, par exemple).", None, "dim")
    add((24, 724, 720, 24), "Windows, macOS : jeux non signés, un avertissement s'affiche.", None, "dim")
    return items

async def play():
    """Lecteur des jeux exportés (asynchrone pour le navigateur)."""
    with tempfile.TemporaryDirectory() as tmp:
        cart = os.path.join(tmp, "game.cart")
        with open(cart, "wb") as f:
            f.write(GAME)
        if load("game", cart):
            if any(pg.image.tobytes(icon, "RGB")) and not WEB:
                picture = icon.copy()
                picture.set_colorkey(PAL[0])
                pg.display.set_icon(picture)
            run()
    clock = pg.time.Clock()
    while True:
        for e in pg.event.get():
            if e.type == pg.QUIT:
                return
            if e.type == pg.KEYDOWN:
                keys_hit.add(e.key)
            if e.type == pg.MOUSEBUTTONDOWN and e.button in (1, 2, 3):
                clicks.add(e.button - 1)
        if mode == "run":
            try:
                if "update" in game: game["update"]()
                if "draw" in game: game["draw"]()
            except Exception as e:
                fail(e)
        keys_hit.clear()
        clicks.clear()
        pg.transform.scale(screen, (768, 768), win)
        if mode != "run":  # erreur du jeu
            label(message[:75], 8, 8)
        pg.display.flip()
        clock.tick(30)
        await asyncio.sleep(0)

def save():
    pixels = base64.b64encode(zlib.compress(pg.image.tobytes(sheet, "RGB"))).decode()
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"code": "\n".join(lines), "sheet": pixels, "sounds": sounds,
                       "icon": {"size": icon.get_width(), "data": base64.b64encode(
                           zlib.compress(pg.image.tobytes(icon, "RGB"))).decode()}}, f)
    except OSError as e:
        return f"Échec de la sauvegarde : {e}"
    return "Sauvegardé : " + os.path.basename(path)

def fail(e):
    """Revient à l'éditeur, sur la ligne fautive."""
    global mode, message, cy, cx, anchor
    anchor = None
    nums = [f.lineno for f in traceback.extract_tb(e.__traceback__) if f.filename == "cart"]
    if isinstance(e, SyntaxError) and e.filename == "cart":
        nums = [e.lineno]
    if nums:
        cy, cx = min(nums[-1] - 1, len(lines) - 1), 0
    mode, message = "code", f"{type(e).__name__}: {e}"

def run():
    global mode, game
    game = dict(cls=cls, pset=pset, rect=rect, circ=circ, text=text, btn=btn, spr=spr,
                collide_rect=collide_rect, collide_circ=collide_circ,
                body=body, physics=physics, key=key, keyp=keyp,
                mouse_x=mouse_x, mouse_y=mouse_y,
                mouse_btn=mouse_btn, mouse_btnp=mouse_btnp,
                sfx=sfx, stop_sfx=stop_sfx)
    screen.fill(PAL[0])
    try:
        exec(compile("\n".join(lines), "cart", "exec"), game)
        mode = "run"
    except Exception as e:
        fail(e)

def edit_key(k):
    global cx, cy
    global typing, pick, anchor
    typing = False
    if sugg:
        if k == pg.K_TAB:
            return accept()
        if k in (pg.K_UP, pg.K_DOWN):
            pick = (pick + (1 if k == pg.K_DOWN else -1)) % len(sugg)
            return
        if k not in (pg.K_LSHIFT, pg.K_RSHIFT):
            sugg.clear()
    edits = (pg.K_RETURN, pg.K_KP_ENTER, pg.K_BACKSPACE, pg.K_DELETE, pg.K_TAB)
    moves = (pg.K_LEFT, pg.K_RIGHT, pg.K_UP, pg.K_DOWN, pg.K_PAGEUP,
             pg.K_PAGEDOWN, pg.K_HOME, pg.K_END)
    if k in moves:  # Maj + déplacement étend la sélection
        if not pg.key.get_mods() & pg.KMOD_SHIFT:
            anchor = None
        elif anchor is None:
            anchor = (cy, cx)
    if k in edits:
        remember()
        sel = selection()
        if sel and k == pg.K_TAB:  # indente les lignes sélectionnées
            (l1, _), (l2, c2) = sel
            for n in range(l1, l2 + (c2 > 0)):
                lines[n] = "    " + lines[n]
                if n == cy: cx += 4
                if n == anchor[0]: anchor = (n, anchor[1] + 4)
            return
        if sel:
            delete_selection()
            if k in (pg.K_BACKSPACE, pg.K_DELETE):
                return
        anchor = None
    s = lines[cy]
    if k == pg.K_LEFT:
        if cx: cx -= 1
        elif cy: cy, cx = cy - 1, len(lines[cy - 1])
    elif k == pg.K_RIGHT:
        if cx < len(s): cx += 1
        elif cy < len(lines) - 1: cy, cx = cy + 1, 0
    elif k in (pg.K_UP, pg.K_DOWN, pg.K_PAGEUP, pg.K_PAGEDOWN):
        step = {pg.K_UP: -1, pg.K_DOWN: 1, pg.K_PAGEUP: -30, pg.K_PAGEDOWN: 30}[k]
        cy = max(0, min(len(lines) - 1, cy + step))
        cx = min(cx, len(lines[cy]))
    elif k == pg.K_HOME: cx = 0
    elif k == pg.K_END: cx = len(s)
    elif k in (pg.K_RETURN, pg.K_KP_ENTER):
        indent = len(s[:cx]) - len(s[:cx].lstrip(" "))
        if s[:cx].rstrip().endswith(":"): indent += 4
        lines[cy:cy + 1] = [s[:cx], " " * indent + s[cx:]]
        cy, cx = cy + 1, indent
    elif k == pg.K_BACKSPACE:
        if cx:
            lines[cy], cx = s[:cx - 1] + s[cx:], cx - 1
        elif cy:
            cx = len(lines[cy - 1])
            lines[cy - 1] += lines.pop(cy)
            cy -= 1
    elif k == pg.K_DELETE:
        if cx < len(s): lines[cy] = s[:cx] + s[cx + 1:]
        elif cy < len(lines) - 1: lines[cy] += lines.pop(cy + 1)
    elif k == pg.K_TAB:
        type_text("    ", False)

def type_text(t, record=True):
    global cx, typing, anchor
    if record:
        replacing = selection() is not None
        if replacing or not typing or t == " ":
            remember()
        if replacing:
            delete_selection()
        anchor = None
        typing = True
    lines[cy] = lines[cy][:cx] + t + lines[cy][cx:]
    cx += len(t)
    if record:
        suggest()

ORANGE = (255, 224, 178)  # fond des éditeurs
INK = (45, 30, 20)        # texte foncé, lisible sur l'orange
# mêmes catégories que highlight(), en teintes foncées
CODE_COLORS = {7: INK, 14: (160, 20, 90), 12: (0, 70, 160),
               11: (0, 105, 45), 9: (150, 70, 0), 13: (120, 105, 95)}

def label(t, x, y, c=7):
    color = PAL[c] if isinstance(c, int) else c
    win.blit(font.render(t, True, color), (x, y))

# --- Sélection et presse-papiers ---
anchor = None  # (ligne, colonne) où la sélection a commencé
clip = ""      # secours si le presse-papiers du système est indisponible

def selection():
    """((ligne, col) début, (ligne, col) fin), ou None."""
    if anchor is None or anchor == (cy, cx):
        return None
    return tuple(sorted([anchor, (cy, cx)]))

def selected_text():
    (l1, c1), (l2, c2) = selection()
    part = lines[l1:l2 + 1]
    part[-1] = part[-1][:c2]
    part[0] = part[0][c1:]
    return "\n".join(part)

def delete_selection():
    global cx, cy, anchor
    (l1, c1), (l2, c2) = selection()
    lines[l1:l2 + 1] = [lines[l1][:c1] + lines[l2][c2:]]
    cy, cx, anchor = l1, c1, None

def set_clip(t):
    global clip
    clip = t
    try:
        pg.scrap.put_text(t)
    except (pg.error, AttributeError):
        pass

def get_clip():
    try:
        return pg.scrap.get_text() or clip
    except (pg.error, AttributeError):
        return clip

def paste(t):
    global cx, cy
    parts = t.replace("\r", "").replace("\t", "    ").split("\n")
    head, tail = lines[cy][:cx], lines[cy][cx:]
    parts[0] = head + parts[0]
    end = len(parts[-1])
    parts[-1] += tail
    lines[cy:cy + 1] = parts
    cy, cx = cy + len(parts) - 1, end

def duplicate():
    """Duplique la ligne, ou toutes les lignes sélectionnées."""
    global cy, anchor
    sel = selection()
    first, last = cy, cy
    if sel:
        (first, _), (last, end) = sel
        if end == 0:
            last -= 1
    n = last - first + 1
    lines[last + 1:last + 1] = lines[first:last + 1]
    cy += n
    if sel:
        anchor = (anchor[0] + n, anchor[1])

def clipboard_key(k):
    global cx, cy, anchor, typing
    typing = False
    sugg.clear()
    if k == pg.K_a:
        anchor, cy, cx = (0, 0), len(lines) - 1, len(lines[-1])
    elif k in (pg.K_c, pg.K_x):
        # sans sélection, on prend la ligne entière
        set_clip(selected_text() if selection() else lines[cy] + "\n")
        if k == pg.K_x:
            remember()
            if selection():
                delete_selection()
            else:
                del lines[cy]
                lines[:] = lines or [""]
                cy, cx = min(cy, len(lines) - 1), 0
    elif k == pg.K_v:
        t = get_clip()
        if t:
            remember()
            if selection():
                delete_selection()
            paste(t)
            anchor = None
    elif k == pg.K_d:
        remember()
        duplicate()

@functools.lru_cache(maxsize=2048)
def glyph(ch, color):
    return font.render(ch, True, color)

def draw_code():
    global top, left
    top = max(min(top, cy), cy - 32)
    left = max(min(left, cx), cx - 65)
    cw = font.size("m")[0]
    for i, s in enumerate(lines[top:top + 33]):
        y = 40 + i * 21
        label(f"{top + i + 1:>3}", 4, y, 5)
        cols = highlight()[top + i]
        sel = selection()
        if sel and sel[0][0] <= top + i <= sel[1][0]:
            a = sel[0][1] if top + i == sel[0][0] else 0
            b = sel[1][1] if top + i == sel[1][0] else len(s) + 1  # +1 : le saut de ligne
            a, b = max(a, left), min(b, left + 70)
            if b > a:
                win.fill((150, 190, 255), (48 + (a - left) * cw, y, (b - a) * cw, 20))
        # un caractère par case : le curseur tombe toujours sur la bonne lettre
        for j in range(left, min(len(s), left + 70)):
            if s[j] != " ":
                win.blit(glyph(s[j], CODE_COLORS[cols[j]]), (48 + (j - left) * cw, y))
    # curseur : bloc plein, la lettre sélectionnée écrite en blanc
    x, y = 48 + (cx - left) * cw, 40 + (cy - top) * 21
    win.fill(PAL[8], (x, y, cw, 20))
    if cx < len(lines[cy]):
        win.blit(glyph(lines[cy][cx], PAL[7]), (x, y))

# --- Outils de formes ---
tool_font = pg.font.Font(None, 20)  # même largeur sur tous les systèmes
TOOLS = [(n, pg.Rect(24 + i * 90, 408, 84, 28)) for i, n in enumerate(
    ["Crayon", "Ligne", "Lignes", "Rectangle", "Cercle", "Remplir", "Dégradé", "Forme"])]
tool, filled = "Crayon", False
points, drag = [], None  # sommets des lignes multi-points, départ d'un glisser

def cancel_shape():
    global drag
    points.clear()
    drag = None

def line_pixels(a, b):
    (x, y), (x1, y1) = a, b
    dx, dy = abs(x1 - x), -abs(y1 - y)
    sx, sy = 1 if x < x1 else -1, 1 if y < y1 else -1
    err, out = dx + dy, {(x, y)}
    while (x, y) != (x1, y1):
        e2 = 2 * err
        if e2 >= dy: err, x = err + dy, x + sx
        if e2 <= dx: err, y = err + dx, y + sy
        out.add((x, y))
    return out

def shape_pixels(a, b):
    """Pixels de la forme allant de a à b, dans la grille 16x16."""
    if tool in ("Ligne", "Lignes"):
        return line_pixels(a, b)
    grid = [(x, y) for x in range(size) for y in range(size)]
    if tool == "Rectangle":
        x0, x1 = sorted((a[0], b[0]))
        y0, y1 = sorted((a[1], b[1]))
        full = {(x, y) for x, y in grid if x0 <= x <= x1 and y0 <= y <= y1}
    else:  # cercle : a est le centre, b donne le rayon
        r = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 + 0.5
        full = {(x, y) for x, y in grid if (x - a[0]) ** 2 + (y - a[1]) ** 2 <= r * r}
    if filled:
        return full
    return {(x, y) for x, y in full
            if not {(x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)} <= full}

def ink():
    """Couleur active : un numéro de palette ou une couleur prélevée."""
    return PAL[color] if isinstance(color, int) else color

def cell(pos):
    return tuple(max(0, min(size - 1, (p - o) * size // 352))
                 for p, o in zip(pos, (16, 48)))

def cell_rect(x, y):
    left_, up = 16 + x * 352 // size, 48 + y * 352 // size
    gap = 1 if size < 64 else 0
    return (left_, up, 16 + (x + 1) * 352 // size - left_ - gap,
            48 + (y + 1) * 352 // size - up - gap)

TABS = [pg.Rect(616, 230 + i * 36, 136, 30) for i in range(2)]

def canvas():
    return icon if icon_mode else sheet

def set_tab(to_icon):
    global icon_mode, size, sprite_size
    cancel_shape()
    if to_icon != icon_mode:
        if to_icon:
            sprite_size, size = size, icon.get_width()
        else:
            size = sprite_size
        icon_mode = to_icon

def origin():
    if icon_mode:
        return 0, 0
    return sprite % 16 * 16, sprite // 16 * 16

def resize(step):
    """Molette : 16, 32 ou 64 pixels, à partir d'une case alignée."""
    global size, sprite, icon
    if icon_mode:
        new = 128 if step > 0 else 64
        if new != size:
            remember()  # réduire perd des détails : Ctrl+Z les rend
            icon = pg.transform.scale(icon, (new, new))
            size = new
            cancel_shape()
        return
    size = max(16, min(64, size * 2 if step > 0 else size // 2))
    k = size // 16
    sprite = sprite // 16 // k * k * 16 + sprite % 16 // k * k
    cancel_shape()

def gradient_pixels(a, b):
    """Dégradé de a vers b dans la zone de même couleur sous a."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if not (dx or dy):
        return {}
    out = {}
    for x, y in flood_pixels(a, keep=True):
        t = ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy)
        out[x, y] = mix(ink(), PAL[color2], max(0, min(1, t)))
    return out

def polyline_pixels(path_):
    """Segments successifs ; intérieur rempli si fermé et en mode Pleine."""
    out = {path_[0]}
    for a, b in zip(path_, path_[1:]):
        out |= line_pixels(a, b)
    if not (filled and len(path_) >= 4 and path_[0] == path_[-1]):
        return out
    # on inonde depuis une marge autour du sprite : le reste est l'intérieur
    outside, todo = {(-1, -1)}, [(-1, -1)]
    while todo:
        x, y = todo.pop()
        for p in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if -1 <= p[0] <= size and -1 <= p[1] <= size and p not in out and p not in outside:
                outside.add(p)
                todo.append(p)
    return {(x, y) for x in range(size) for y in range(size) if (x, y) not in outside}

def preview():
    """Pixels de la forme en cours, avec leur couleur."""
    end = cell(pg.mouse.get_pos())
    if drag and tool == "Dégradé":
        return gradient_pixels(drag, end)
    if drag:
        return dict.fromkeys(shape_pixels(drag, end), ink())
    if points:
        return dict.fromkeys(polyline_pixels(points + [end]), ink())
    return {}

def paint(pixels):
    """pixels : ensemble (couleur active) ou dictionnaire pixel -> couleur."""
    if not pixels:
        return
    remember()  # une forme = une seule annulation
    ox, oy = origin()
    colors = pixels if isinstance(pixels, dict) else dict.fromkeys(pixels, ink())
    for (x, y), c in colors.items():
        canvas().set_at((ox + x, oy + y), c)

def flood_pixels(start, keep=False):
    """Zone de même couleur reliée à start (par les côtés) dans le sprite."""
    ox, oy = origin()
    def get(p): return tuple(canvas().get_at((ox + p[0], oy + p[1])))[:3]
    old = get(start)
    if old == ink() and not keep:
        return set()
    zone, todo = {start}, [start]
    while todo:
        x, y = todo.pop()
        for p in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= p[0] < size and 0 <= p[1] < size and p not in zone and get(p) == old:
                zone.add(p)
                todo.append(p)
    return zone

def finish_lines():
    if points:
        paint(polyline_pixels(points))
    cancel_shape()

def shape_press(pos, button):
    """Gère les outils ; renvoie True si le clic est consommé."""
    global tool, filled, drag
    for i, r in enumerate(TABS):
        if button == 1 and r.collidepoint(pos):
            set_tab(i == 1)
            return True
    for name, r in TOOLS:
        if button == 1 and r.collidepoint(pos):
            if name == "Forme":
                filled = not filled
            else:
                tool = name
                cancel_shape()
            return True
    inside = 16 <= pos[0] < 368 and 48 <= pos[1] < 400
    if tool == "Lignes" and button == 3 and points:
        finish_lines()
    elif not inside or button != 1 or tool == "Crayon":
        return False
    elif tool == "Remplir":
        paint(flood_pixels(cell(pos)))
    elif tool == "Lignes":
        points.append(cell(pos))
        if len(points) >= 4 and points[-1] == points[0]:
            finish_lines()  # forme refermée : validation automatique
    else:
        drag = cell(pos)
    return True

def shape_release(pos):
    global drag
    if drag:
        end = cell(pos)
        paint(gradient_pixels(drag, end) if tool == "Dégradé"
              else shape_pixels(drag, end))
        drag = None

def shape_key(k):
    if k in (pg.K_RETURN, pg.K_KP_ENTER): finish_lines()
    elif k == pg.K_BACKSPACE and points: points.pop()

def draw_sprites():
    ox, oy = origin()
    if size < 64:
        for y in range(size):
            for x in range(size):
                win.fill(canvas().get_at((ox + x, oy + y)), cell_rect(x, y))
    else:  # grandes images : un agrandissement est bien plus rapide
        part = canvas().subsurface((ox, oy, size, size))
        win.blit(pg.transform.scale(part, (352, 352)), (16, 48))
    for (x, y), c in preview().items():
        win.fill(c, cell_rect(x, y))
    for name, r in TOOLS:
        on = filled if name == "Forme" else name == tool
        pg.draw.rect(win, PAL[8 if on else 5], r, border_radius=5)
        if name == "Forme":
            name = "Pleine" if filled else "Vide"
        img = tool_font.render(name, True, PAL[7])
        win.blit(img, img.get_rect(center=r.center))
    for i, c in enumerate(PAL):
        r = (416 + i % 4 * 44, 48 + i // 4 * 44, 42, 42)
        win.fill(c, r)
        if i == color: pg.draw.rect(win, PAL[7], r, 3)
        if i == color2:  # deuxième couleur : double petit cadre
            pg.draw.rect(win, PAL[0], (r[0] + 10, r[1] + 10, 22, 22), 4)
            pg.draw.rect(win, PAL[7], (r[0] + 11, r[1] + 11, 20, 20), 2)
    for i, r in enumerate(TABS):
        pg.draw.rect(win, PAL[8 if icon_mode == (i == 1) else 5], r, border_radius=5)
        img = font.render(["Sprites", "Icône"][i], True, PAL[7])
        win.blit(img, img.get_rect(center=r.center))
    label(f"{size} x {size}", 616, 74, INK)
    label("molette :", 616, 112, INK)
    label("taille", 616, 130, INK)
    if icon_mode:
        label("Aperçu de l'icône (noir = transparent)", 192, 450, INK)
        x = 192
        for n in (128, 64, 32):
            win.fill(PAL[5], (x, 480, n, n))
            small_icon = pg.transform.scale(icon, (n, n))
            small_icon.set_colorkey(PAL[0])
            win.blit(small_icon, (x, 480))
            x += n + 24
    else:
        win.fill((150, 90, 40), (189, 447, 307, 307))  # séparations
        for n in range(256):
            x, y = 192 + n % 16 * 19, 450 + n // 16 * 19
            win.fill(PAL[0], (x, y, 16, 16))
            win.blit(sheet, (x, y), (n % 16 * 16, n // 16 * 16, 16, 16))
        r = (190 + sprite % 16 * 19, 448 + sprite // 16 * 19,
             size // 16 * 19 + 1, size // 16 * 19 + 1)
        pg.draw.rect(win, PAL[7], r, 2)
        label(f"sprite {sprite}", 616, 48, INK)
    label("clic droit", 616, 150, INK)
    label("palette :", 616, 170, INK)
    label("2e couleur", 616, 190, INK)

def place_cursor(pos):
    global cx, cy
    x, y = pos
    cy = max(0, min(len(lines) - 1, top + (y - 40) // 21))
    cx = max(0, min(len(lines[cy]), left + (x - 48) // font.size("m")[0]))

last_click = (-1000, -1)  # (instant, ligne) du clic précédent
line_picked = False      # après un double clic, ignorer le glissement

def drag_draw(pos, rel, buttons):
    """Glissement : relie les deux positions pour ne sauter aucune case."""
    prev = (pos[0] - rel[0], pos[1] - rel[1])
    if mode == "son":
        n = max(1, abs(rel[0]) // 11, abs(rel[1]) // 8)
        for i in range(1, n + 1):
            sound_paint((prev[0] + rel[0] * i // n, prev[1] + rel[1] * i // n),
                        buttons[2])
        return
    area = pg.Rect(16, 48, 352, 352)
    if buttons[0] and tool == "Crayon" and area.collidepoint(pos) and area.collidepoint(prev):
        ox, oy = origin()
        for x, y in line_pixels(cell(prev), cell(pos)):
            canvas().set_at((ox + x, oy + y), ink())
    else:
        mouse(pos, buttons)

def mouse(pos, buttons):
    global chosen, typed, color, color2, sprite, cx, cy, typing, anchor, last_click, line_picked
    x, y = pos
    typing = False
    sugg.clear()
    if mode == "sprites":
        if 16 <= x < 368 and 48 <= y < 400:
            ox, oy = origin()
            cx_, cy_ = cell(pos)
            p = (ox + cx_, oy + cy_)
            if buttons[0] and tool == "Crayon": canvas().set_at(p, ink())
            if buttons[2]:  # pipette
                picked = tuple(canvas().get_at(p))[:3]
                color = PAL.index(picked) if picked in PAL else picked
        elif 416 <= x < 592 and 48 <= y < 400:
            n = (y - 48) // 44 * 4 + (x - 416) // 44
            if buttons[0]: color = n
            elif buttons[2]: color2 = n
        elif buttons[0] and not icon_mode and 192 <= x < 496 and 450 <= y < 754:
            cancel_shape()
            k = size // 16
            sprite = ((y - 450) // 19 // k * k * 16 + (x - 192) // 19 // k * k)
    elif mode == "code" and buttons[0] and y >= 40:
        place_cursor(pos)
        now = pg.time.get_ticks()
        line_picked = now - last_click[0] < 400 and cy == last_click[1]
        last_click = (now, cy)
        if line_picked:  # double clic : toute la ligne
            anchor, cx = (cy, 0), len(lines[cy])
        elif not pg.key.get_mods() & pg.KMOD_SHIFT or anchor is None:
            anchor = (cy, cx)

if PLAYER:
    asyncio.run(play())
    if not WEB:  # dans le navigateur, la boucle continue après cette ligne
        sys.exit()
else:
    png = os.path.join(BUNDLE, "icon.png")
    if os.path.exists(png):
        pg.display.set_icon(pg.image.load(png))  # icône de la fenêtre
    start = sys.argv[1].removesuffix(".cart") if len(sys.argv) > 1 else "jeu"
    start = os.path.basename(start)
    old = "jeu.cart"
    legacy = start == "jeu" and not os.path.exists(cart_path(start)) and os.path.exists(old)
    if not load(start, old if legacy else None):
        error = message
        load("recuperation")
        message = error

clock = pg.time.Clock()
while not PLAYER:
    for e in pg.event.get():
        if e.type == pg.QUIT:
            save()  # sauvegarde automatique en quittant
            sys.exit()
        elif e.type == pg.KEYDOWN:
            ctrl = e.mod & (pg.KMOD_CTRL | pg.KMOD_META)  # Cmd sur macOS
            if mode == "run":
                keys_hit.add(e.key)
            if e.key == pg.K_ESCAPE and mode == "carts" and (menu or dialog or browser):
                close_popups()
                continue
            if e.key == pg.K_ESCAPE and mode == "sprites" and (points or drag):
                cancel_shape()
                continue
            if ctrl or e.key in (pg.K_F1, pg.K_F2, pg.K_F5):
                cancel_shape()
            if ctrl or e.key in (pg.K_ESCAPE, pg.K_F1, pg.K_F2, pg.K_F5):
                sugg.clear()
            if ctrl and e.key == pg.K_s: message = save()
            elif ctrl and e.key == pg.K_r: run()
            elif ctrl and mode == "code" and e.key in (pg.K_a, pg.K_c, pg.K_v, pg.K_x, pg.K_d):
                clipboard_key(e.key)
            elif ctrl and e.key == pg.K_z:
                restore(redo, undo) if e.mod & pg.KMOD_SHIFT else restore(undo, redo)
            elif ctrl and e.key == pg.K_y: restore(redo, undo)
            elif e.key == pg.K_F1: mode = "code"
            elif e.key == pg.K_F2: mode = "sprites"
            elif e.key == pg.K_F3: mode = "son"
            elif e.key == pg.K_F5: run()
            elif e.key == pg.K_ESCAPE:
                stop_sfx()
                mode = "code"
            elif mode == "code": edit_key(e.key)
            elif mode == "carts": carts_key(e.key)
            elif mode == "sprites": shape_key(e.key)
            elif mode == "son" and e.key == pg.K_SPACE: sfx(snd)
        elif e.type == pg.TEXTINPUT and mode == "code":
            type_text(e.text)
        elif e.type == pg.TEXTINPUT and mode == "carts":
            carts_text(e.text)
        elif e.type == pg.MOUSEWHEEL and mode == "carts" and e.y:
            ui_wheel(e.y)
        elif e.type == pg.MOUSEBUTTONDOWN:
            hit = [n for n, r in BUTTONS if r.collidepoint(e.pos)]
            if mode == "run" and not hit and e.button in (1, 2, 3):
                clicks.add(e.button - 1)
            if hit and e.button == 1:
                click_button(hit[0])
            elif mode in ("carts", "export"):
                if e.button in (1, 3):
                    ui_click(e.pos)
            elif mode == "son":
                sound_press(e.pos, e.button)
            elif mode == "sprites" and shape_press(e.pos, e.button):
                pass
            elif e.button in (1, 3):
                x, y = e.pos
                if mode == "sprites" and e.button == 1 and tool == "Crayon" and 16 <= x < 368 and 48 <= y < 400:
                    remember()  # un trait complet = une annulation
                mouse(e.pos, (e.button == 1, False, e.button == 3))
        elif e.type == pg.MOUSEMOTION and mode == "code" and e.buttons[0] and e.pos[1] >= 32 and not line_picked:
            place_cursor(e.pos)  # glisser : étend la sélection
        elif e.type == pg.MOUSEWHEEL and mode == "sprites" and e.y:
            if pg.Rect(16, 48, 352, 352).collidepoint(pg.mouse.get_pos()):
                resize(e.y)
        elif e.type == pg.MOUSEBUTTONUP and mode == "sprites" and e.button == 1:
            shape_release(e.pos)
        elif e.type == pg.MOUSEMOTION and mode == "son" and (e.buttons[0] or e.buttons[2]):
            drag_draw(e.pos, e.rel, e.buttons)
        elif e.type == pg.MOUSEMOTION and mode == "sprites" and any(e.buttons):
            drag_draw(e.pos, e.rel, e.buttons)

    if mode == "run":
        try:
            if "update" in game: game["update"]()
            if "draw" in game: game["draw"]()
        except Exception as e:
            fail(e)
    keys_hit.clear()
    clicks.clear()
    repeat_speed()

    win.fill(PAL[0])
    if mode == "run":
        win.blit(pg.transform.scale(screen, (768, 768)), (0, 32))
    else:
        if mode not in ("carts", "export"):
            win.fill(ORANGE, (0, 32, 768, 740))
        {"code": draw_code, "sprites": draw_sprites, "carts": draw_carts, "export": draw_export, "son": draw_sound}[mode]()
        if mode == "code" and sugg:
            draw_popup()
        win.fill(PAL[1], (0, 772, 768, 28))
        calls = re.findall(r"(\w+)\(", lines[cy][:cx]) if mode == "code" else []
        hint = SIGNATURES.get(calls[-1]) if calls else None
        if mode == "sprites" and tool == "Lignes":
            hint = "Clic : point | 1er point : fermer | clic droit : valider | Échap"
        save_key = "Cmd+S : sauver" if sys.platform == "darwin" else "Ctrl+S : sauver"
        width = font.size(save_key)[0]
        label(fit_start(hint or message, 768 - width - 32), 8, 776, 10)
        label(save_key, 760 - width, 776, 7)
    draw_toolbar()
    pg.display.flip()
    # éditeurs à 60 images/s ; le jeu garde sa cadence de 30
    clock.tick(30 if mode == "run" else 60)
