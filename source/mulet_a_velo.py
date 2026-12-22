# -*- coding: utf-8 -*-
"""
MULET A VELO - un jeu retro en trois niveaux autour de Charleroi.

Niveau 1 - Ville-Basse : plateforme. Bieres a ramasser, pigeons a taper au velo,
           rond-point, arrivee au Stade du Pays de Charleroi.
Niveau 2 - Le Stade : vu de dos, le velo roule tout seul sur 3 voies.
           Evite les jets de biere, les joueurs au sol et les ballons.
Niveau 3 - La Course des Terrils : tape "biere" le plus vite possible pour
           grimper les terrils avant les autres. ESPACE devant un supporter = biere x1,2.

Commandes : fleches, Haut/Espace (sauter), X ou Ctrl (coup de velo),
Entree (commencer), P pause, M son, F11 plein ecran, Echap menu/quitter.

Tout (graphismes, musique, bruitages) est genere par le code : aucun fichier externe.
"""
import asyncio
import math
import os
import random
import sys
from array import array

SELFTEST = "--selftest" in sys.argv
WEB = sys.platform == "emscripten"
if SELFTEST:
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame

# ---------------------------------------------------------------- constantes
W, H = 384, 216          # resolution interne (16:9, pixels un peu plus fins)
LH = 180                 # hauteur des couches de decor (calees sur le sol)
CX = W // 2
TILE = 16
ROWS = 12
CAM_Y = ROWS * TILE - H  # 12 px coupes en haut
FPS = 60
RATE = 22050

GRAV = 0.36
RUN = 2.0
JUMP_V = -6.3
BIKE_SPEED = 2.7
BIKE_JUMP_V = -6.7
POWER_TIME = 8 * FPS
BEERS_PER_LIFE = 50

SOLID = set("#=?Xb")
POLE_BOTTOM = 10 * TILE          # pied du mat (haut du sol)
POLE_TOP = POLE_BOTTOM - 104     # sommet du mat
SPLASH_TIME = 270  # ~4,5 s
SPLASH_TEXT = "Vos estoz l'binvenu a Tcharlerwé"

HAIR = (120, 70, 30)
HAIR_DK = (92, 52, 20)
SKIN = (240, 190, 150)


def clamp(v, a, b):
    return a if v < a else b if v > b else v


# ================================================================== AUDIO
def midi_freq(n):
    return 440.0 * 2 ** ((n - 69) / 12.0)


def synth(f0, f1, dur, wave="sq", vol=0.35, duty=0.5, decay=1.0):
    n = int(RATE * dur)
    out = [0.0] * n
    ph = 0.0
    hold = 0.0
    for i in range(n):
        t = i / n
        f = f0 + (f1 - f0) * t
        ph += f / RATE
        if wave == "sq":
            v = 1.0 if (ph % 1.0) < duty else -1.0
        elif wave == "tri":
            v = 4 * abs((ph % 1.0) - 0.5) - 1
        elif wave == "sine":
            v = math.sin(2 * math.pi * ph)
        else:  # bruit echantillonne-bloque (plus "8 bits")
            if ph >= 1.0:
                ph -= 1.0
                hold = random.uniform(-1, 1)
            v = hold
        env = (1 - t) ** decay
        out[i] = v * vol * env
    return out


def bell():
    n = int(RATE * 0.32)
    one = [0.0] * n
    for i in range(n):
        tt = i / RATE
        e = math.exp(-tt * 11)
        one[i] = 0.28 * e * (math.sin(2 * math.pi * 2093 * tt) + 0.6 * math.sin(2 * math.pi * 2637 * tt))
    gap = [0.0] * int(RATE * 0.03)
    return one[: int(n * 0.45)] + gap + one


def crowd():
    n = int(RATE * 1.8)
    out = [0.0] * n
    prev = 0.0
    rnd = random.Random(9)
    for i in range(n):
        t = i / n
        prev = prev * 0.75 + rnd.uniform(-1, 1) * 0.25
        out[i] = prev * 0.9 * math.sin(math.pi * t) ** 0.6
    return out


PAYS_DE_CHARLEROI = [
    # (note MIDI, duree en doubles-croches) ; transcrit syllabe par syllabe de l'enregistrement chante.
    # levee
    (45, 2), (48, 2),
    # couplet, vers 1
    (57, 2), (53, 8), (53, 2), (55, 1), (53, 1), (55, 6), (50, 4), (52, 2), (50, 6), (45, 2), (48, 2),
    # vers 2
    (57, 2), (53, 8), (52, 2), (53, 2), (55, 8), (50, 3), (52, 3), (50, 6), (48, 2),
    # vers 3
    (53, 4), (52, 3), (55, 4), (52, 2), (53, 1), (57, 8), (53, 6), (53, 6), (50, 8),
    # vers 4
    (48, 3), (45, 4), (48, 3), (52, 4), (50, 2), (48, 2), (48, 5),
    # refrain : « Pays de Charleroi... »
    (48, 4), (48, 2), (50, 2), (53, 2), (57, 6), (55, 4), (55, 2), (55, 8), (45, 4), (48, 4), (48, 8),
    (48, 3), (48, 4), (45, 2), (48, 4), (57, 2), (53, 10),
    (53, 2), (55, 4), (53, 2), (50, 4), (52, 4), (50, 6), (48, 1), (45, 1), (47, 1), (53, 6), (48, 4), (45, 4),
    (41, 6),
    (45, 6), (48, 3), (48, 1), (48, 2), (53, 4), (55, 2), (57, 10),
    (52, 3), (53, 4), (55, 8), (55, 2), (57, 2), (58, 6), (57, 8), (53, 10),
]


def gen_music():
    """'Pays de Charleroi' (Jacques Bertrand / Louis Canivez, 1860, domaine public), arrangee facon
    jeu video : melodie en signaux carres, basse sautillante, arpege et batterie electronique.
    Melodie transcrite syllabe par syllabe d'un enregistrement chante libre de droits
    (Lucien Mahin, Wikimedia Commons, CC BY-SA 4.0)."""
    step = 0.11  # duree d'une double-croche (plus rapide que la chanson, pour le jeu)
    n = int(RATE * step)
    mel = []  # par double-croche : (note, nouvelle attaque ?)
    for note, length in PAYS_DE_CHARLEROI:
        for k in range(length):
            mel.append((note, k == 0))
    while len(mel) % 16:
        mel.append((0, True))
    bars = len(mel) // 16
    chords = {"F": (53, (0, 4, 7)), "C7": (48, (0, 4, 7, 10)), "Bb": (46, (0, 4, 7)),
              "Dm": (50, (0, 3, 7)), "Gm": (55, (0, 3, 7)), "Am": (45, (0, 3, 7))}
    prefer = {"F": 1.0, "C7": 0.8, "Bb": 0.6, "Dm": 0.3, "Gm": 0.2, "Am": 0.1}
    bar_chord = []
    for b in range(bars):
        weight = {}
        for m, _ in mel[b * 16:(b + 1) * 16]:
            if m:
                weight[m % 12] = weight.get(m % 12, 0) + 1
        best, best_s = "F", -1
        for name, (root, ivs) in chords.items():
            pcs = {(root + i) % 12 for i in ivs}
            sc = sum(w for pc, w in weight.items() if pc in pcs) + prefer[name] * 2
            if sc > best_s:
                best, best_s = name, sc
        bar_chord.append(best)
    bar_chord[-1] = "F"
    out = []
    pm = pb = pa = 0.0
    rnd = random.Random(3)
    env_age = 0
    for i, (m, onset) in enumerate(mel):
        root, ivs = chords[bar_chord[i // 16]]
        bass = root - 12 + (12 if (i // 2) % 2 else 0)
        fb = midi_freq(bass)
        fm = midi_freq(m + 12) if m else 0.0
        if onset:
            env_age = 0
        beat = i % 8
        drum = "k" if beat == 0 else ("s" if beat == 4 else ("h" if i % 2 == 0 else ""))
        pk = 0.0
        ai = ivs[i % len(ivs)]
        fa_ = midi_freq(root + 12 + ai)
        for j in range(n):
            v = 0.0
            if fm:
                age = env_age * n + j
                env = min(1.0, age / 150.0) * (0.72 + 0.28 * math.exp(-age / 3500.0))
                pm += fm * (1 + 0.006 * math.sin(age / 450.0)) / RATE
                v += (0.12 if (pm % 1.0) < 0.25 else -0.12) * env
            pb += fb / RATE
            v += (4 * abs((pb % 1.0) - 0.5) - 1) * 0.22 * (1 - 0.4 * j / n)
            pa += fa_ / RATE
            v += (0.032 if (pa % 1.0) < 0.125 else -0.032) * (1 - 0.6 * j / n)
            if drum == "k":
                fk = 150 * math.exp(-j / 700.0) + 45
                pk += fk / RATE
                v += math.sin(2 * math.pi * pk) * 0.38 * math.exp(-j / 1800.0)
            elif drum == "s":
                v += rnd.uniform(-1, 1) * 0.15 * math.exp(-j / 1100.0)
            elif drum == "h":
                v += rnd.uniform(-1, 1) * 0.04 * math.exp(-j / 220.0)
            out.append(v)
        env_age += 1
    return out


def generate_samples():
    """Tous les sons du jeu, sous forme d'echantillons (-1..1) a RATE Hz."""
    out = {}
    out["jump"] = synth(260, 720, 0.14, "sq", 0.25, 0.5)
    out["beer"] = synth(988, 988, 0.05, "sq", 0.22, 0.5, 0.2) + synth(1319, 1319, 0.12, "sq", 0.22, 0.5)
    out["hit"] = [a + b for a, b in zip(synth(2500, 600, 0.13, "noise", 0.5), synth(220, 70, 0.13, "sq", 0.3))]
    out["swing"] = synth(5000, 1500, 0.1, "noise", 0.18)
    out["stomp"] = synth(620, 180, 0.11, "sq", 0.3)
    out["hurt"] = synth(520, 120, 0.35, "sq", 0.3, 0.3)
    out["boom"] = synth(900, 60, 0.8, "noise", 0.6, 0.5, 1.5)
    out["block"] = synth(180, 120, 0.08, "sq", 0.3)
    out["splash"] = synth(1800, 300, 0.35, "noise", 0.45, 0.5, 0.8)
    out["key"] = synth(1400, 1400, 0.025, "sq", 0.12, 0.5, 0.5)
    out["wrong"] = synth(160, 110, 0.12, "sq", 0.25, 0.5)
    out["beep"] = synth(440, 440, 0.15, "sq", 0.25, 0.5, 0.3)
    out["go"] = synth(880, 880, 0.4, "sq", 0.25, 0.5, 0.5)
    out["crowd"] = crowd()
    out["horn"] = [a + b for a, b in zip(synth(311, 305, 0.32, "sq", 0.2, 0.3, 0.25), synth(392, 385, 0.32, "sq", 0.2, 0.3, 0.25))]
    arp = []
    for f in (523, 659, 784, 1047, 1319):
        arp += synth(f, f, 0.06, "sq", 0.22, 0.25, 0.3)
    out["power"] = arp
    out["bell"] = bell()
    die = []
    for f in (494, 440, 392, 330, 262, 196):
        die += synth(f, f * 0.97, 0.09, "sq", 0.25, 0.5, 0.4)
    out["die"] = die
    fan = []
    for f, d in ((523, .1), (659, .1), (784, .1), (1047, .25), (784, .1), (1047, .4)):
        fan += synth(f, f, d, "sq", 0.25, 0.5, 0.5)
    out["clear"] = fan
    life = []
    for f in (659, 784, 1319, 1047, 1175, 1568):
        life += synth(f, f, 0.07, "sq", 0.22, 0.5, 0.3)
    out["life"] = life
    out["music"] = gen_music()
    return out


def export_sounds(folder):
    """Ecrit chaque son en .wav (utilise pour la version navigateur)."""
    import wave
    os.makedirs(folder, exist_ok=True)
    for name, samples in generate_samples().items():
        data = array("h", (int(clamp(v, -1.0, 1.0) * 30000) for v in samples))
        with wave.open(os.path.join(folder, name + ".wav"), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(RATE)
            wf.writeframes(data.tobytes())


class Audio:
    def __init__(self, sons_dir=None):
        self.ok = bool(pygame.mixer.get_init())
        self.muted = False
        self.sounds = {}
        self.music = None
        if not self.ok:
            return
        try:
            if sons_dir and os.path.exists(os.path.join(sons_dir, "music.wav")):
                for fn in os.listdir(sons_dir):
                    if fn.endswith(".wav"):
                        self.sounds[fn[:-4]] = pygame.mixer.Sound(os.path.join(sons_dir, fn))
            else:
                for name, samples in generate_samples().items():
                    self.sounds[name] = self._make(samples)
            self.music = self.sounds.pop("music", None)
        except Exception as exc:  # pas de son = pas grave
            print("Audio desactive :", exc)
            self.ok = False

    def _make(self, samples):
        freq, _size, ch = pygame.mixer.get_init()
        if freq != RATE:
            ratio = RATE / float(freq)
            samples = [samples[int(i * ratio)] for i in range(int(len(samples) / ratio))]
        data = array("h")
        for s in samples:
            v = int(clamp(s, -1.0, 1.0) * 30000)
            if ch == 1:
                data.append(v)
            else:
                data.extend([v] * ch)
        return pygame.mixer.Sound(buffer=data.tobytes())

    def play(self, name):
        if self.ok and not self.muted and name in self.sounds:
            self.sounds[name].play()

    def start_music(self):
        if self.ok and self.music:
            self.music.stop()
            self.music.set_volume(0 if self.muted else 0.55)
            self.music.play(loops=-1)

    def toggle_mute(self):
        self.muted = not self.muted
        if self.ok and self.music:
            self.music.set_volume(0 if self.muted else 0.55)


# ================================================================== GRAPHISMES
def sprite(rows, pal, width=None):
    w = width or max(len(r) for r in rows)
    s = pygame.Surface((w, len(rows)), pygame.SRCALPHA)
    for y, r in enumerate(rows):
        for x, ch in enumerate(r[:w]):
            if ch in pal:
                s.set_at((x, y), pal[ch])
    return s


PAL_PLAYER = {
    "k": (35, 25, 25), "c": (40, 90, 200), "h": HAIR, "s": SKIN,
    "e": (20, 20, 20), "m": (70, 34, 12), "j": (205, 30, 40), "w": (245, 245, 245),
    "b": (130, 82, 40), "B": (92, 56, 26), "n": (35, 40, 72), "l": (232, 178, 138),
    "d": (240, 240, 240), "o": (225, 225, 225),
}
P_HEAD = [
    "......kkkkkk....",
    ".....kcccccck...",
    "..kkkcccccccck..",
    ".kccckkkkkkkkk..",
    ".khhhhssssesk...",
    ".khhhhsssssssk..",
    "khhhhsmmmmmmmmm.",
    "khhhhsmmsssmmmm.",
    ".khhhkksssk..m..",
]
P_BODY = [
    "....kjjjwwjjk...",
    "...kjjjjwwjjjk..",
    "...kjjjjwwjssk..",
    "...kjjjjwwjssk..",
    "...kjjjjwwjjk...",
    "...kjjjjjjjjk...",
    "....kknnnnnnk...",
    ".....knnnnnnk...",
    ".....knnkknnk...",
]
P_LEGS = {
    "stand": [
        ".....kllk.kllk..",
        ".....kllk.kllk..",
        ".....kllk.kllk..",
        ".....kddk.kddk..",
        "....koook.kooook",
        "....kkkkk.kkkkk.",
    ],
    "walk": [
        "....kllk...kllk.",
        "....kllk...kllk.",
        "...kllk.....kllk",
        "...kddk.....kddk",
        "..kooook...koooo",
        "..kkkkkk...kkkkk",
    ],
    "jump": [
        ".....kllkkllk...",
        ".....kllkkllk...",
        "......kddddk....",
        ".....kooookk....",
        ".....kkkkkk.....",
        "................",
    ],
}

PAL_PIGEON = {"k": (40, 40, 48), "g": (150, 155, 165), "G": (105, 110, 124), "i": (80, 145, 120),
              "e": (235, 100, 40), "y": (70, 70, 70), "o": (225, 120, 130)}
PIGEON_WALK = [
    "..........kkk...",
    ".........kgggk..",
    ".........kgegkk.",
    ".........kgggyyk",
    "..........kiik..",
    "...kkkkkkkiiik..",
    ".kkGGGGgggggggk.",
    "kGGGGGggggggggk.",
    ".kkGGGgggggggk..",
    "...kkkkkkkkkk...",
]
PIGEON_FEET = [[".......o..o.....", "......oo.oo....."],
               [".......o...o....", "......oo..oo...."]]
PIGEON_FLY = [
    [
        "....k.....k.....",
        "...kgk...kgk....",
        "...kggk.kggk....",
        "....kggkggk.....",
        "......kgggkkk...",
        "....kkgggggeyk..",
        "..kggiiggggkk...",
        "kkggggggggk.....",
        "..kkkkkkkk......",
        "................",
        "................",
    ],
    [
        "................",
        "......kkkk......",
        "....kkggggkkk...",
        "..kggiigggggek..",
        "kkgggggggggkyy..",
        "..kgggggggk.....",
        "...kgGGGgk......",
        "....kgGgk.......",
        ".....kkk........",
        "................",
        "................",
    ],
]
PAL_RAT = {"k": (35, 30, 30), "r": (118, 104, 98), "p": (230, 150, 160), "e": (10, 10, 10)}
RAT = [
    "................",
    "...........kk...",
    "......kkkkkrrk..",
    "...kkkrrrrrrrekk",
    "..krrrrrrrrrrrrp",
    ".krrrrrrrrrrrrk.",
    "pkkrrrrrrrrrkk..",
    "p..kk.k..kk.k...",
]
RAT2 = RAT[:-1] + ["p...kk.k..kk.k.."]
PAL_BEER = {"w": (250, 250, 240), "y": (230, 160, 40), "Y": (255, 222, 120), "k": (70, 40, 20)}
BEER = [
    ".wwwwww...",
    "wwwwwwww..",
    "kyyyyyykk.",
    "kyYyyyyk.k",
    "kyYyyyyk.k",
    "kyYyyyyk.k",
    "kyYyyyykk.",
    "kyyyyyyk..",
    "kyyyyyyk..",
    ".kkkkkk...",
]
PAL_BAT = {"k": (15, 10, 18), "b": (60, 45, 70), "w": (88, 66, 98), "e": (230, 40, 40)}
BAT = [
    [
        "kk............kk",
        "kwk..........kwk",
        "kwwk..k..k..kwwk",
        ".kwwkkbkkbkkwwk.",
        "..kwwbbbbbbwwk..",
        "...kwbebbebwk...",
        "....kbbbbbbk....",
        ".....kbbbbk.....",
        "......kkkk......",
        "................",
    ],
    [
        "................",
        "......k..k......",
        ".....kbkkbk.....",
        "....kbbbbbbk....",
        "...kwbebbebwk...",
        "..kwwbbbbbbwwk..",
        ".kwwkkbbbbkkwwk.",
        "kwwk..kbbk..kwwk",
        "kwk....kk....kwk",
        "kk............kk",
    ],
]
HEART = [".rr.rr.", "rrrrrrr", "rrrrrrr", ".rrrrr.", "..rrr..", "...r..."]

# supporter du Sporting (echarpe zebree), bras tendu avec une biere
PAL_FAN = {"k": (30, 25, 25), "s": SKIN, "h": (60, 40, 25), "z": (20, 20, 20), "w": (240, 240, 240),
           "j": (25, 25, 30), "n": (60, 70, 110), "o": (90, 60, 40)}
FAN = [
    "....kkkk....",
    "...khhhhk...",
    "...kssssk...",
    "...ksekesk..",
    "....kssk....",
    "..zwzwzwzw..",
    ".kjjjjjjjk..",
    ".kjjjjjjjk..",
    ".ksjjjjjjk..",
    ".ksjjjjjjk..",
    "..kjjjjjk...",
    "..knnnnnk...",
    "..knnknnk...",
    "..knnknnk...",
    "..knnknnk...",
    "..koo.ook...",
]
# joueur du Sporting allonge au sol (maillot zebre)
PAL_LYING = {"k": (25, 25, 25), "z": (20, 20, 20), "w": (245, 245, 245), "s": SKIN, "h": (50, 35, 20),
             "n": (20, 20, 20), "o": (240, 240, 240)}
LYING = [
    "..........................kkk...",
    ".kkk..kkkkkkkkkkkkkkkk...khhhk..",
    "kook.kssnnnnnzwzwzwzwzwkkhsssk..",
    "kook.kssnnnnnwzwzwzwzwzsshssesk.",
    ".kkk..kkkkkkkzwzwzwzwzwkkksssk..",
    "..............kkkkkkkkk...kkk...",
]


def make_thrower(windup):
    """Supporter du Sporting (30x52) : maillot zebre, echarpe, jean ; le gobelet leve ou deja lance."""
    s = pygame.Surface((30, 52), pygame.SRCALPHA)
    k, wh, bk = (24, 20, 22), (246, 246, 244), (22, 22, 26)
    for lx in (9, 15):  # jambes en jean et baskets
        pygame.draw.rect(s, k, (lx - 1, 35, 6, 14))
        pygame.draw.rect(s, (52, 74, 122), (lx, 35, 4, 13))
        pygame.draw.rect(s, k, (lx - 1, 48, 7, 4))
        s.fill((230, 230, 230), (lx, 49, 5, 1))
    pygame.draw.rect(s, k, (6, 19, 16, 18), border_radius=2)  # maillot zebre, bandes verticales
    for i in range(7):
        s.fill(wh if i % 2 == 0 else bk, (7 + i * 2, 20, 2, 16))
    s.fill(k, (6, 35, 16, 2))
    back = (8, 21)  # bras arriere, le long du corps
    pygame.draw.line(s, k, back, (4, 31), 4)
    pygame.draw.line(s, wh, back, (6, 25), 3)
    pygame.draw.line(s, SKIN, (6, 25), (4, 31), 2)
    for i in range(9):  # l'echarpe sur les epaules, un bout qui pend
        s.fill(bk if i % 2 else wh, (5 + i * 2, 18, 2, 3))
    for j in range(4):
        s.fill(bk if j % 2 else wh, (6, 21 + j * 2, 3, 2))
    pygame.draw.circle(s, k, (14, 12), 6)  # la tete qui crie
    pygame.draw.circle(s, SKIN, (14, 12), 5)
    pygame.draw.rect(s, (96, 58, 30), (9, 6, 10, 4), border_radius=2)
    s.fill(k, (15, 11, 1, 2))
    s.fill(k, (18, 11, 1, 2))
    s.fill((150, 40, 40), (16, 14, 3, 2))
    sh = (20, 21)
    hand = (18, 5) if windup else (28, 15)
    pygame.draw.line(s, k, sh, hand, 4)
    pygame.draw.line(s, wh, sh, ((sh[0] + hand[0]) // 2, (sh[1] + hand[1]) // 2), 3)
    pygame.draw.line(s, SKIN, ((sh[0] + hand[0]) // 2, (sh[1] + hand[1]) // 2), hand, 2)
    if windup:  # le gobelet de biere, tenu au-dessus de la tete
        s.blit(make_cup(), (hand[0] - 3, hand[1] - 6))
    return s


def make_cup():
    """Gobelet en plastique plein de biere, avec sa mousse (7x9)."""
    c = pygame.Surface((7, 9), pygame.SRCALPHA)
    pygame.draw.polygon(c, (30, 24, 14), [(0, 1), (6, 1), (5, 8), (1, 8)])
    pygame.draw.polygon(c, (246, 188, 42), [(1, 3), (5, 3), (4, 7), (2, 7)])
    c.fill((255, 252, 240), (0, 0, 7, 3))
    c.fill((255, 228, 120), (2, 4, 1, 2))
    return c


def make_lying():
    """Joueur du Sporting assomme sur la pelouse, sur le dos, un bras en l'air (60x24)."""
    s = pygame.Surface((60, 24), pygame.SRCALPHA)
    k, wh, bk = (24, 20, 22), (246, 246, 244), (22, 22, 26)
    pygame.draw.ellipse(s, (40, 82, 36), (2, 17, 56, 7))  # son ombre
    for ly in (12, 16):  # jambes : chaussettes, protege-tibias, crampons
        pygame.draw.rect(s, k, (4, ly - 1, 20, 5))
        s.fill(SKIN, (16, ly, 7, 3))
        s.fill(wh, (6, ly, 10, 3))
        s.fill(bk, (10, ly, 2, 3))
        pygame.draw.rect(s, bk, (1, ly - 1, 5, 5), border_radius=1)
    pygame.draw.rect(s, k, (22, 10, 9, 10))  # short noir
    s.fill(bk, (23, 11, 7, 8))
    pygame.draw.rect(s, k, (30, 7, 17, 14), border_radius=2)  # maillot zebre
    for i in range(6):
        s.fill(wh if i % 2 == 0 else bk, (31, 8 + i * 2, 15, 2))
    pygame.draw.line(s, k, (44, 9), (49, 1), 4)  # le bras leve
    pygame.draw.line(s, wh, (44, 9), (46, 5), 3)
    pygame.draw.line(s, SKIN, (46, 5), (49, 1), 2)
    pygame.draw.line(s, k, (40, 20), (44, 23), 3)
    pygame.draw.circle(s, k, (52, 14), 6)  # la tete, yeux en croix
    pygame.draw.circle(s, SKIN, (52, 14), 5)
    pygame.draw.rect(s, (60, 40, 25), (54, 9, 4, 10), border_radius=2)
    for ex in (50, 53):
        pygame.draw.line(s, k, (ex - 1, 12), (ex + 1, 14))
        pygame.draw.line(s, k, (ex + 1, 12), (ex - 1, 14))
    s.fill((150, 40, 40), (49, 16, 3, 1))
    return s


def draw_bike(surf, x, y, wheel_ang, facing=1, col=(200, 40, 40)):
    """Velo dans une boite 24x15, coin haut-gauche (x, y)."""
    def P(px, py):
        return (x + px if facing > 0 else x + 23 - px, y + py)
    for hub in ((5, 10), (19, 10)):
        c = P(*hub)
        pygame.draw.circle(surf, (25, 25, 25), c, 5, 2)
        for k in range(3):
            a = wheel_ang + k * math.pi / 3
            dx, dy = math.cos(a) * 4, math.sin(a) * 4
            pygame.draw.line(surf, (170, 170, 175), (c[0] - dx, c[1] - dy), (c[0] + dx, c[1] + dy))
        surf.set_at((int(c[0]), int(c[1])), (230, 230, 230))
    for a, b in (((5, 10), (11, 10)), ((11, 10), (9, 3)), ((10, 4), (17, 4)),
                 ((11, 10), (17, 4)), ((5, 10), (10, 4)), ((17, 4), (19, 10))):
        pygame.draw.line(surf, col, P(*a), P(*b), 2)
    pygame.draw.line(surf, (20, 20, 20), P(7, 2), P(11, 2), 2)
    pygame.draw.line(surf, (60, 60, 60), P(17, 4), P(18, 1))
    pygame.draw.line(surf, (20, 20, 20), P(18, 1), P(21, 1), 2)


def draw_pedal_legs(surf, hip, crank, ang, facing=1, shorts=(35, 40, 72), skin=(232, 178, 138),
                    shoe=(235, 235, 235)):
    """Deux jambes qui pedalent : hanche -> genou -> pied sur la pedale qui tourne autour du pedalier."""
    for k, off in ((0, math.pi), (1, 0.0)):  # jambe arriere d'abord (plus sombre)
        a = ang + off
        foot = (crank[0] + math.cos(a) * 3.4 * facing, crank[1] + math.sin(a) * 3.4)
        dx, dy = foot[0] - hip[0], foot[1] - hip[1]
        d = max(1.0, math.hypot(dx, dy))
        seg = 6.6
        d2 = min(d, 2 * seg - 0.1)
        hgt = math.sqrt(max(0.0, seg * seg - (d2 / 2) ** 2))
        mx, my = hip[0] + dx / 2, hip[1] + dy / 2
        px, py = -dy / d, dx / d
        if px * facing < 0:
            px, py = -px, -py
        knee = (mx + px * hgt, my + py * hgt)
        dim = 0.7 if k == 0 else 1.0
        sh = tuple(int(c * dim) for c in shorts)
        sk = tuple(int(c * dim) for c in skin)
        pygame.draw.line(surf, (40, 40, 45), crank, foot, 1)
        pygame.draw.line(surf, sk, hip, knee, 3)
        pygame.draw.line(surf, sh, hip, (hip[0] + (knee[0] - hip[0]) * 0.45, hip[1] + (knee[1] - hip[1]) * 0.45), 3)
        pygame.draw.line(surf, sk, knee, foot, 3)
        pygame.draw.rect(surf, tuple(int(c * dim) for c in shoe), (int(foot[0]) - 2, int(foot[1]) - 1, 5, 2))


def draw_rider_on_bike(surf, bx, by, wheel, torso, col=(200, 40, 40)):
    """Le heros sur son velo (boite du velo en bx, by), qui pedale vraiment."""
    draw_bike(surf, bx, by, wheel, 1, col)
    surf.blit(torso, (bx + 4, by - 16))
    draw_pedal_legs(surf, (bx + 12, by + 1), (bx + 11, by + 10), wheel * 0.9)


def draw_hat(surf, x, y, lean):
    """Bonnet de nain aux couleurs belges (base a gauche x, y = bas du bonnet)."""
    tip = (x + 6 + lean, y - 13)
    # trois bandes aux couleurs du drapeau belge : noir, jaune, rouge
    for k, col in enumerate(((25, 25, 25), (250, 210, 20), (225, 30, 40))):
        pygame.draw.polygon(surf, col, [(x + k * 4, y), (x + k * 4 + 4, y), (tip[0] + 1, tip[1] + 1), tip])
    pygame.draw.polygon(surf, (10, 10, 10), [(x, y), (x + 12, y), (tip[0] + 1, tip[1] + 1), tip], 1)
    pygame.draw.rect(surf, (240, 235, 225), (x - 1, y - 1, 14, 3))
    pygame.draw.circle(surf, (250, 250, 250), tip, 2)


def draw_mullet(surf, x, y, dirx, t, wind):
    """Le mulet qui vole au vent : meches partant de la nuque (x, y) vers dirx."""
    wind = clamp(wind, 0.0, 3.0)
    for i in range(5):
        pts = []
        for j in range(7):
            px = x + dirx * j * (1.3 + wind * 0.55)
            py = (y + i * 1.4 + j * (1.0 - wind * 0.22)
                  + math.sin(t * (0.18 + wind * 0.06) + j * 0.9 + i * 1.3) * (0.25 + wind * 0.3) * j * 0.45)
            pts.append((px, py))
        pygame.draw.lines(surf, HAIR if i % 2 else HAIR_DK, False, pts, 2)


def draw_back_rider(surf, cx, by, t, pedal, bike=True):
    """Le heros vu de dos, sur son velo ou debout (bas centre = cx, by)."""
    k = (30, 22, 20)
    if bike:  # roue arriere vue de dos
        pygame.draw.ellipse(surf, (20, 20, 22), (cx - 4, by - 21, 8, 21))
        pygame.draw.ellipse(surf, (95, 95, 100), (cx - 2, by - 19, 4, 17))
        pygame.draw.line(surf, (200, 40, 40), (cx, by - 26), (cx, by - 18), 3)
    # jambes qui pedalent (les mollets bien visibles)
    for side, sgn in ((-1, 1), (1, -1)):
        lift = int((math.sin(pedal) * sgn + 1) * 4) if bike else 0
        lx = cx + side * 8 - 3
        top = by - 30 - lift
        pygame.draw.rect(surf, k, (lx - 1, top - 1, 8, 15))
        pygame.draw.rect(surf, (232, 178, 138), (lx, top, 6, 10))
        pygame.draw.rect(surf, (186, 130, 95), (lx + (0 if side < 0 else 4), top + 3, 2, 5))
        pygame.draw.rect(surf, (240, 240, 240), (lx, top + 10, 6, 3))
        pygame.draw.rect(surf, (225, 225, 225), (lx - 1, top + 13, 8, 3))
        pygame.draw.rect(surf, k, (lx - 1, top + 15, 8, 1))
    # short
    pygame.draw.rect(surf, k, (cx - 11, by - 39, 22, 11))
    pygame.draw.rect(surf, (35, 40, 72), (cx - 10, by - 38, 20, 9))
    # maillot + bras vers le guidon
    pygame.draw.rect(surf, k, (cx - 12, by - 58, 24, 21))
    pygame.draw.rect(surf, (205, 30, 40), (cx - 11, by - 57, 22, 19))
    for side in (-1, 1):
        ax = cx + side * 13 - 2
        pygame.draw.rect(surf, k, (ax - 1, by - 56, 6, 16))
        pygame.draw.rect(surf, SKIN, (ax, by - 55, 4, 14))
        pygame.draw.rect(surf, (20, 20, 20), (ax - 1, by - 41, 6, 3))
    # maillot du Sporting de Charleroi : zebre vertical noir et blanc
    pygame.draw.rect(surf, (20, 20, 22), (cx - 11, by - 57, 22, 19))
    for zx in range(cx - 9, cx + 11, 6):
        pygame.draw.rect(surf, (245, 245, 245), (zx, by - 57, 3, 19))
    # tete de dos, casquette a l'envers (la visiere vers nous)
    pygame.draw.rect(surf, SKIN, (cx - 3, by - 62, 6, 5))
    pygame.draw.circle(surf, k, (cx, by - 66), 8)
    pygame.draw.circle(surf, HAIR, (cx, by - 66), 7)
    pygame.draw.ellipse(surf, (40, 90, 200), (cx - 7, by - 75, 14, 9))
    pygame.draw.rect(surf, (30, 70, 165), (cx - 5, by - 67, 10, 3))
    pygame.draw.rect(surf, (230, 230, 240), (cx - 1, by - 71, 2, 2))
    # bouts de la grosse moustache qui depassent de chaque cote
    for side in (-1, 1):
        mx = cx + side * 9
        pygame.draw.line(surf, (70, 34, 12), (cx + side * 5, by - 61), (mx, by - 62), 2)
        pygame.draw.line(surf, (70, 34, 12), (mx, by - 62), (mx + side * 2, by - 65), 2)
    # le mulet au vent, qui flotte vers le bas et ondule
    for i in range(6):
        x0 = cx - 5 + i * 2
        pts = [(x0 + math.sin(t * 0.3 + i * 0.9 + j * 0.8) * j * 0.9, by - 62 + j * 3) for j in range(6)]
        pygame.draw.lines(surf, HAIR if i % 2 else HAIR_DK, False, pts, 2)


class Art:
    def __init__(self):
        rnd = random.Random(11)
        self.player = {}
        for key, legs in P_LEGS.items():
            img = sprite(P_HEAD + P_BODY + legs, PAL_PLAYER, 16)
            self.player[(key, 1)] = img
            self.player[(key, -1)] = pygame.transform.flip(img, True, False)
        self.pigeon = []
        for feet in PIGEON_FEET:
            img = sprite(PIGEON_WALK + feet, PAL_PIGEON, 16)
            self.pigeon.append(img)
        self.pigeon_fly = [sprite(r, PAL_PIGEON, 16) for r in PIGEON_FLY]
        self.rat = [sprite(RAT, PAL_RAT, 16), sprite(RAT2, PAL_RAT, 16)]
        self.beer = sprite(BEER, PAL_BEER, 10)
        self.heart = sprite(HEART, {"r": (220, 30, 40)})
        self.heart_empty = sprite(HEART, {"r": (70, 50, 55)})
        self.fan = sprite(FAN, PAL_FAN, 12)
        self.lying = make_lying()
        self.thrower = [make_thrower(True), make_thrower(False)]
        self.cup = make_cup()
        self.bike = pygame.Surface((24, 15), pygame.SRCALPHA)
        draw_bike(self.bike, 0, 0, 0.3)
        self.hat = pygame.Surface((16, 18), pygame.SRCALPHA)
        draw_hat(self.hat, 2, 16, 0)
        self.tiles = self._tiles(rnd)
        self.torso = sprite(P_HEAD + P_BODY, PAL_PLAYER, 16)
        self.bat = [sprite(r, PAL_BAT, 16) for r in BAT]
        self.tiles_mine = self._tiles_mine()
        self.cazier_sky, self.cazier_layers = self._cazier()
        self.mine_layers = self._mine()
        self.darkness = self._darkness()
        self.sky, self.layers = self._background()

    # ---------------------------------------------------- tuiles
    def _tiles(self, rnd):
        T = TILE
        t = {}
        top = pygame.Surface((T, T))
        top.fill((95, 62, 46))
        for yy in range(7, T, 4):
            pygame.draw.line(top, (68, 42, 32), (0, yy), (T, yy))
            off = 0 if (yy // 4) % 2 else 4
            for xx in range(off, T, 8):
                pygame.draw.line(top, (68, 42, 32), (xx, yy), (xx, yy + 3))
        pygame.draw.rect(top, (88, 86, 90), (0, 0, T, 6))
        for i in range(5):
            g = rnd.randint(120, 160)
            pygame.draw.ellipse(top, (g, g, g + 4), (i * 4 - 1, 1, 5, 4))
        pygame.draw.line(top, (190, 190, 196), (0, 0), (T, 0))
        pygame.draw.line(top, (55, 50, 52), (0, 6), (T, 6))
        t["top"] = top
        fill = pygame.Surface((T, T))
        fill.fill((92, 58, 44))
        for yy in range(0, T, 4):
            pygame.draw.line(fill, (64, 40, 30), (0, yy), (T, yy))
            off = 0 if (yy // 4) % 2 else 4
            for xx in range(off, T, 8):
                pygame.draw.line(fill, (64, 40, 30), (xx, yy), (xx, yy + 3))
        t["fill"] = fill
        ledge = pygame.Surface((T, T))
        ledge.fill((170, 82, 56))
        for yy in range(0, T, 4):
            pygame.draw.line(ledge, (120, 60, 45), (0, yy + 3), (T, yy + 3))
            off = 0 if (yy // 4) % 2 else 4
            for xx in range(off, T, 8):
                pygame.draw.line(ledge, (120, 60, 45), (xx, yy), (xx, yy + 3))
        pygame.draw.line(ledge, (215, 140, 110), (0, 0), (T, 0))
        pygame.draw.line(ledge, (80, 40, 30), (0, T - 1), (T, T - 1))
        t["="] = ledge
        stone = pygame.Surface((T, T))
        stone.fill((122, 122, 128))
        pygame.draw.polygon(stone, (165, 165, 172), [(0, 0), (T, 0), (T - 3, 3), (3, 3), (3, T - 3), (0, T)])
        pygame.draw.polygon(stone, (78, 78, 86), [(T, 0), (T, T), (0, T), (3, T - 3), (T - 3, T - 3), (T - 3, 3)])
        t["b"] = stone
        crate = pygame.Surface((T, T))
        crate.fill((176, 116, 52))
        pygame.draw.rect(crate, (100, 60, 25), (0, 0, T, T), 2)
        pygame.draw.line(crate, (130, 80, 35), (2, 2), (T - 3, T - 3), 2)
        pygame.draw.line(crate, (130, 80, 35), (T - 3, 2), (2, T - 3), 2)
        mini = pygame.transform.scale(sprite(BEER, PAL_BEER, 10), (7, 7))
        crate.blit(mini, (5, 4))
        pygame.draw.line(crate, (225, 170, 100), (1, 1), (T - 2, 1))
        t["?"] = crate
        used = pygame.Surface((T, T))
        used.fill((112, 82, 52))
        pygame.draw.rect(used, (70, 48, 28), (0, 0, T, T), 2)
        t["X"] = used
        return t

    # ---------------------------------------------------- la mine
    def _tiles_mine(self):
        T = TILE
        rnd = random.Random(21)
        t = {}
        top = pygame.Surface((T, T))
        top.fill((50, 46, 48))
        for _ in range(18):
            top.fill(rnd.choice([(36, 33, 35), (68, 62, 60), (22, 22, 26)]), (rnd.randint(0, 15), rnd.randint(6, 15), 2, 2))
        pygame.draw.rect(top, (84, 76, 70), (0, 0, T, 6))
        for x in (1, 9):  # traverses en bois
            pygame.draw.rect(top, (112, 76, 42), (x, 2, 5, 4))
        pygame.draw.line(top, (175, 175, 185), (0, 2), (T, 2))  # le rail
        pygame.draw.line(top, (90, 90, 100), (0, 3), (T, 3))
        t["top"] = top
        fill = pygame.Surface((T, T))
        fill.fill((40, 36, 38))
        for _ in range(16):
            fill.fill(rnd.choice([(24, 22, 26), (62, 56, 54), (16, 16, 20)]), (rnd.randint(0, 15), rnd.randint(0, 15), 2, 2))
        t["fill"] = fill
        plank = pygame.Surface((T, T))
        plank.fill((150, 104, 58))
        for x in range(0, T, 5):
            pygame.draw.line(plank, (100, 66, 34), (x, 0), (x, T))
        pygame.draw.line(plank, (200, 150, 95), (0, 0), (T, 0))
        pygame.draw.line(plank, (80, 52, 28), (0, T - 1), (T, T - 1))
        for x in (2, 12):
            plank.fill((60, 60, 65), (x, 3, 1, 1))
            plank.fill((60, 60, 65), (x, 12, 1, 1))
        t["="] = plank
        coal = pygame.Surface((T, T))
        coal.fill((32, 32, 38))
        pygame.draw.polygon(coal, (72, 72, 84), [(0, 0), (T, 0), (T - 3, 3), (3, 3), (3, T - 3), (0, T)])
        pygame.draw.polygon(coal, (18, 18, 22), [(T, 0), (T, T), (0, T), (3, T - 3), (T - 3, T - 3), (T - 3, 3)])
        for _ in range(5):
            coal.fill((95, 95, 110), (rnd.randint(4, 11), rnd.randint(4, 11), 1, 1))
        t["b"] = coal
        t["?"] = self.tiles["?"]
        t["X"] = self.tiles["X"]
        return t

    def _mine(self):
        LW = 640
        rnd = random.Random(31)
        far = pygame.Surface((LW, LH))
        for y in range(LH):
            k = y / LH
            pygame.draw.line(far, (int(28 + 16 * k), int(25 + 13 * k), int(28 + 12 * k)), (0, y), (LW, y))
        for _ in range(260):
            x, y = rnd.randint(0, LW), rnd.randint(0, LH)
            c = rnd.choice([(46, 41, 40), (22, 20, 23), (52, 46, 44)])
            pygame.draw.ellipse(far, c, (x, y, rnd.randint(6, 22), rnd.randint(3, 9)))
        for y0 in (52, 96, 128):  # veines de charbon
            pts = [(x, y0 + math.sin(x * 0.02 + y0) * 6) for x in range(0, LW + 10, 10)]
            pygame.draw.lines(far, (12, 12, 16), False, pts, 3)
        mid = pygame.Surface((LW, LH), pygame.SRCALPHA)
        pygame.draw.rect(mid, (24, 21, 23), (0, 0, LW, 30))
        for x in range(0, LW, 8):
            pygame.draw.polygon(mid, (24, 21, 23), [(x, 30), (x + 4, 30 + rnd.randint(2, 9)), (x + 8, 30)])
        for x in range(30, LW, 110):  # etais en bois + lampes de mineur
            wood, dark = (104, 70, 38), (70, 46, 24)
            pygame.draw.rect(mid, wood, (x, 36, 7, 116))
            pygame.draw.rect(mid, wood, (x + 66, 36, 7, 116))
            pygame.draw.rect(mid, dark, (x + 5, 36, 2, 116))
            pygame.draw.rect(mid, (120, 82, 46), (x - 6, 30, 86, 9))
            pygame.draw.line(mid, dark, (x - 6, 38), (x + 80, 38))
            lx = x + 36
            pygame.draw.line(mid, (40, 40, 40), (lx, 39), (lx, 47))
            for r, a in ((16, 30), (10, 60), (6, 110)):
                pygame.draw.circle(mid, (255, 200, 110, a), (lx, 52), r)
            pygame.draw.rect(mid, (60, 60, 60), (lx - 3, 47, 7, 3))
            pygame.draw.rect(mid, (255, 225, 140), (lx - 2, 50, 5, 5))
        near = pygame.Surface((LW, LH), pygame.SRCALPHA)
        for x in range(40, LW, 160):  # wagonnets charges de charbon
            pygame.draw.polygon(near, (82, 82, 90), [(x, 128), (x + 34, 128), (x + 30, 146), (x + 4, 146)])
            pygame.draw.line(near, (120, 120, 130), (x, 128), (x + 34, 128), 2)
            for k in range(6):
                pygame.draw.circle(near, (20, 20, 24), (x + 5 + k * 5, 127), 4)
            for wx in (x + 8, x + 26):
                pygame.draw.circle(near, (30, 30, 34), (wx, 148), 4)
                pygame.draw.circle(near, (110, 110, 118), (wx, 148), 1)
        for x in range(120, LW, 160):  # pioche et pelle contre la paroi
            pygame.draw.line(near, (120, 84, 46), (x, 150), (x + 8, 116), 2)
            pygame.draw.arc(near, (150, 150, 160), (x + 1, 110, 16, 12), 0.2, 2.9, 2)
            pygame.draw.line(near, (120, 84, 46), (x + 18, 150), (x + 22, 118), 2)
            pygame.draw.polygon(near, (140, 140, 150), [(x + 15, 150), (x + 21, 150), (x + 20, 142), (x + 16, 142)])
        pygame.draw.line(near, (90, 92, 100), (0, 70), (LW, 70), 3)  # conduite d'air
        for x in range(0, LW, 64):
            pygame.draw.rect(near, (70, 72, 80), (x, 67, 4, 9))
        pygame.draw.rect(near, (30, 27, 29), (0, 150, LW, LH - 150))
        return [(far, 0.2), (mid, 0.5), (near, 0.8)]

    def _cazier(self):
        """Le Bois du Cazier en surface : chevalements, batiments en briques aux toits blancs."""
        rnd = random.Random(8)
        sky = pygame.Surface((W, H))
        for y in range(H):
            k = y / H
            pygame.draw.line(sky, (int(105 + 85 * k), int(155 + 60 * k), int(215 + 25 * k)), (0, y), (W, y))
        for _ in range(7):
            x, y = rnd.randint(-30, W), rnd.randint(4, 60)
            for i in range(4):
                pygame.draw.ellipse(sky, (245, 248, 252), (x + i * 12, y - (i % 2) * 5, 34, 16))
        LW = 640
        base = 150
        trees = pygame.Surface((LW, LH), pygame.SRCALPHA)
        for x in range(-10, LW + 10, 14):
            r = rnd.randint(12, 20)
            pygame.draw.circle(trees, rnd.choice([(55, 105, 50), (70, 125, 60), (45, 90, 45)]),
                               (x, base - 18 - rnd.randint(0, 14)), r)
        pygame.draw.rect(trees, (55, 100, 50), (0, base - 18, LW, 18))
        site = pygame.Surface((LW, LH), pygame.SRCALPHA)

        def headframe(s, x, h, scale):
            col, dk = (62, 72, 92), (40, 46, 60)
            top = base - h
            tw = int(18 * scale)
            pygame.draw.rect(s, col, (x, top, tw, h), 2)
            for yy in range(top, base, int(10 * scale)):
                pygame.draw.line(s, col, (x, yy), (x + tw, yy + int(10 * scale)))
                pygame.draw.line(s, dk, (x + tw, yy), (x, yy + int(10 * scale)))
                pygame.draw.line(s, col, (x - 2, yy), (x + tw + 2, yy))
            pygame.draw.line(s, col, (x + tw // 2, top + int(8 * scale)), (x - int(60 * scale), base), 4)
            pygame.draw.line(s, dk, (x + tw // 2, top + int(30 * scale)), (x - int(36 * scale), base), 2)
            pygame.draw.polygon(s, dk, [(x - 4, top), (x + tw // 2, top - int(8 * scale)), (x + tw + 4, top)])
            pygame.draw.circle(s, dk, (x + tw // 2, top + int(10 * scale)), int(8 * scale), 2)
        bx, bw, bh = 70, 230, 46
        pygame.draw.rect(site, (138, 58, 40), (bx, base - bh, bw, bh))
        for xx in range(bx, bx + bw, 14):
            pygame.draw.line(site, (110, 44, 30), (xx, base - bh), (xx, base))
            pygame.draw.rect(site, (60, 70, 85), (xx + 4, base - bh + 8, 6, 8))
            pygame.draw.rect(site, (60, 70, 85), (xx + 4, base - bh + 24, 6, 8))
        pygame.draw.polygon(site, (236, 238, 240), [(bx - 4, base - bh), (bx + 10, base - bh - 10),
                                                    (bx + bw - 10, base - bh - 10), (bx + bw + 4, base - bh)])
        pygame.draw.rect(site, (150, 150, 158), (bx + 150, base - bh - 18, 16, 10))
        pygame.draw.rect(site, (126, 66, 50), (330, base - 54, 70, 54))
        pygame.draw.rect(site, (150, 150, 158), (346, base - 76, 24, 22))
        pygame.draw.polygon(site, (120, 124, 135), [(410, base - 40), (450, base - 64), (490, base - 40)])
        pygame.draw.rect(site, (165, 160, 160), (410, base - 40, 80, 40))
        headframe(site, 200, 118, 1.0)
        headframe(site, 380, 92, 0.8)
        pygame.draw.rect(site, (120, 70, 55), (0, base - 34, 64, 34))
        cx, cy, r = 30, base - 30, 22
        pygame.draw.circle(site, (130, 70, 35), (cx, cy), r, 3)
        for k in range(10):
            a = k * math.pi / 5
            pygame.draw.line(site, (130, 70, 35), (cx, cy), (cx + math.cos(a) * r, cy + math.sin(a) * r), 2)
        pygame.draw.circle(site, (100, 55, 30), (cx, cy), 4)
        pygame.draw.line(site, (150, 155, 165), (0, base - 36), (64, base - 36), 2)
        pygame.draw.rect(site, (44, 40, 42), (0, base, LW, LH - base))
        return sky, [(trees, 0.15), (site, 0.35)]

    def _darkness(self):
        """Obscurite de la galerie, avec un halo de lampe autour du heros."""
        d = pygame.Surface((640, 360), pygame.SRCALPHA)
        d.fill((0, 0, 10, 165))
        for r in range(150, 0, -3):
            a = int(165 * clamp((r - 55) / 95.0, 0.0, 1.0))
            pygame.draw.circle(d, (0, 0, 10, a), (320, 180), r)
        return d

    # ---------------------------------------------------- decor de Charleroi
    def _background(self):
        rnd = random.Random(42)
        sky = pygame.Surface((W, H))
        for y in range(H):
            k = y / H
            c = (int(140 + 55 * k), int(146 + 50 * k), int(158 + 42 * k))
            pygame.draw.line(sky, c, (0, y), (W, y))
        for _ in range(9):  # ciel couvert
            x, y = rnd.randint(-40, W), rnd.randint(5, 70)
            pygame.draw.ellipse(sky, (172, 176, 186), (x, y, rnd.randint(60, 130), rnd.randint(10, 20)))
        LW = 640
        base = 150

        def wrap(surf, fn):
            for off in (-LW, 0, LW):
                fn(surf, off)

        far = pygame.Surface((LW, LH), pygame.SRCALPHA)
        terrils = [(70, 260, 125), (300, 220, 100), (500, 300, 135)]

        def draw_far(s, off):
            for cx, w, h in terrils:
                cx += off
                top = base - h
                pts = [(cx - w // 2, base), (cx - 16, top + 6), (cx - 6, top), (cx + 6, top),
                       (cx + 16, top + 6), (cx + w // 2, base)]
                pygame.draw.polygon(s, (72, 74, 70), pts)
                pygame.draw.polygon(s, (98, 102, 92), [(cx - w // 2, base), (cx - 16, top + 6),
                                                         (cx - 6, top), (cx, top), (cx - 8, base)])
                r2 = random.Random(cx - off)
                for _ in range(40):
                    yy = r2.randint(top + 18, base - 2)
                    half = (yy - top) / h * (w // 2)
                    xx = r2.randint(int(cx - half), int(cx + half))
                    s.set_at((xx, yy), (80, 100, 70))
            hx = 400 + off  # chevalement
            col = (62, 62, 70)
            pygame.draw.line(s, col, (hx - 14, base), (hx, base - 62), 2)
            pygame.draw.line(s, col, (hx + 14, base), (hx, base - 62), 2)
            pygame.draw.line(s, col, (hx + 14, base), (hx + 30, base - 40), 2)
            for yy in range(base - 50, base, 12):
                pygame.draw.line(s, col, (hx - 10, yy), (hx + 10, yy))
            pygame.draw.circle(s, col, (hx, base - 64), 7, 2)
            pygame.draw.rect(s, col, (hx - 26, base - 24, 18, 24))
        wrap(far, draw_far)

        mid = pygame.Surface((LW, LH), pygame.SRCALPHA)
        halls = [(20, 90), (180, 70), (330, 110), (520, 80)]

        def draw_mid(s, off):
            col = (108, 104, 110)
            dark = (88, 84, 92)
            for hx, hw in halls:
                hx += off
                pygame.draw.rect(s, col, (hx, base - 34, hw, 34))
                for k in range(0, hw, 15):
                    pygame.draw.polygon(s, col, [(hx + k, base - 34), (hx + k, base - 44), (hx + k + 15, base - 34)])
                    pygame.draw.line(s, dark, (hx + k, base - 44), (hx + k + 15, base - 34))
                for k in range(6, hw - 6, 10):
                    pygame.draw.rect(s, dark, (hx + k, base - 26, 5, 8))
                cx = hx + hw - 18
                pygame.draw.rect(s, (120, 80, 70), (cx, base - 95, 8, 62))
                for yy in (base - 90, base - 70):
                    pygame.draw.rect(s, (200, 200, 200), (cx, yy, 8, 3))
                for i in range(4):
                    r = 6 + i * 3
                    pygame.draw.circle(s, (170 - i * 6, 170 - i * 6, 176 - i * 6),
                                       (cx + 4 + i * 9, base - 100 - i * 6), r)
        wrap(mid, draw_mid)

        near = pygame.Surface((LW, LH), pygame.SRCALPHA)
        widths = []
        while sum(widths) < LW:
            widths.append(rnd.choice([32, 40, 48]))
        extra = sum(widths) - LW
        widths[-1] -= extra
        if widths[-1] < 24:
            widths[-2] += widths.pop()
        bricks = [(150, 72, 52), (132, 62, 46), (165, 92, 62), (120, 70, 55), (145, 100, 75)]
        x = 0
        for w in widths:
            h = rnd.randint(40, 58)
            bc = rnd.choice(bricks)
            top = base - h
            pygame.draw.rect(near, bc, (x, top, w, h))
            dk = (bc[0] - 25, bc[1] - 18, bc[2] - 14)
            for yy in range(top + 3, base, 3):
                pygame.draw.line(near, dk, (x, yy), (x + w - 1, yy))
            pygame.draw.line(near, (40, 30, 30), (x, top), (x, base))
            roof = (72, 78, 92)
            pygame.draw.polygon(near, roof, [(x - 1, top), (x + 4, top - 12), (x + w - 4, top - 12), (x + w, top)])
            pygame.draw.line(near, (110, 116, 130), (x + 4, top - 12), (x + w - 4, top - 12))
            pygame.draw.rect(near, (100, 60, 50), (x + w - 12, top - 18, 5, 8))
            floors = max(1, (h - 22) // 18)
            for f in range(floors):
                wy = top + 6 + f * 18
                for wx in range(x + 5, x + w - 9, 13):
                    lit = rnd.random() < 0.25
                    pygame.draw.rect(near, (225, 222, 210), (wx, wy, 9, 11))
                    pygame.draw.rect(near, (230, 200, 110) if lit else (52, 62, 78), (wx + 1, wy + 1, 7, 9))
                    pygame.draw.line(near, (225, 222, 210), (wx + 4, wy + 1), (wx + 4, wy + 9))
            pygame.draw.rect(near, (70, 45, 35), (x + 4, base - 16, 9, 16))
            pygame.draw.rect(near, (190, 190, 180), (x + 4, base - 17, 9, 1))
            x += w
        for lx in range(60, LW, 160):
            pygame.draw.line(near, (40, 55, 45), (lx, base), (lx, base - 40), 2)
            pygame.draw.line(near, (40, 55, 45), (lx, base - 40), (lx + 6, base - 40), 2)
            pygame.draw.rect(near, (245, 225, 150), (lx + 5, base - 39, 4, 3))
        pygame.draw.rect(near, (44, 40, 42), (0, base, LW, LH - base))
        return sky, [(far, 0.12), (mid, 0.3), (near, 0.55)]


# ================================================================== NIVEAU 1 (plateforme)
class LB:
    def __init__(self, name, w):
        self.name, self.w = name, w
        self.g = [["."] * w for _ in range(ROWS)]
        self.ents = []
        self.zones = []
        self.crates = {}
        self.start = 2
        self.flag = w - 10
        self.roundabout = None
        self.pole = None
        self.theme = "ville"
        self.finish = "stadium"
        self.entrance = None
        self.rain = False

    def ground(self, x0, x1, top=10):
        for x in range(x0, x1 + 1):
            for y in range(top, ROWS):
                self.g[y][x] = "#"

    def hole(self, x0, x1):
        for x in range(x0, x1 + 1):
            for y in range(ROWS):
                if self.g[y][x] == "#":
                    self.g[y][x] = "."

    def plat(self, x, y, n, ch="="):
        for i in range(n):
            self.g[y][x + i] = ch

    def crate(self, x, y, content="beer"):
        self.g[y][x] = "?"
        self.crates[(x, y)] = content

    def column(self, x, hgt):
        for k in range(hgt):
            self.g[9 - k][x] = "b"

    def stairs(self, x, n, down=False):
        for i in range(n):
            self.column(x + i, (n - i) if down else (i + 1))

    def beers(self, x, y, n):
        for i in range(n):
            self.ents.append(("beer", x + i, y))

    def arc(self, x, n, y):
        for i in range(n):
            dy = -int(round(math.sin(math.pi * (i + 0.5) / n) * 2))
            self.ents.append(("beer", x + i, y + dy))

    def e(self, kind, x, y=9):
        self.ents.append((kind, x, y))


def level1():
    L = LB("Niveau 1 - Ville-Basse", 192)
    L.ground(0, 191)
    L.e("sign_city", 4)
    L.beers(7, 8, 4)
    L.plat(12, 7, 4)
    L.beers(12, 6, 4)
    L.crate(18, 7)
    L.crate(19, 7)
    L.crate(20, 7)
    L.e("pigeon", 24)
    L.beers(26, 8, 3)
    L.e("pigeon", 29)
    L.e("rat", 34)
    L.stairs(36, 3)
    L.hole(41, 43)
    L.arc(40, 5, 7)
    L.e("fly", 50, 6)
    L.plat(54, 7, 6)
    L.beers(54, 6, 3)
    L.crate(57, 4, "hat")
    L.e("pigeon", 61)
    L.e("pigeon", 63)
    L.e("rat", 66)
    L.e("pigeon", 68)
    # ---- zone velo
    L.zones.append((74, 122))
    L.e("cone", 80)
    L.hole(85, 87)
    L.arc(84, 5, 7)
    L.e("tire", 93)
    L.e("cone", 98)
    L.hole(103, 105)
    L.arc(102, 5, 7)
    L.e("tire", 110)
    L.e("cone", 114)
    L.hole(117, 118)
    L.beers(119, 9, 3)
    # ---- le rond-point (decor au premier arriere-plan)
    L.roundabout = 145
    L.plat(128, 7, 3)
    L.beers(128, 6, 3)
    L.e("pigeon", 133)
    L.crate(138, 7)
    L.crate(139, 7)
    L.e("fly", 142, 5)
    L.e("rat", 146)
    L.hole(150, 152)
    L.arc(149, 5, 7)
    L.plat(155, 7, 4)
    L.beers(155, 6, 2)
    L.e("pigeon", 156, 6)
    L.stairs(160, 3)
    L.stairs(163, 3, down=True)
    # ---- ligne droite a velo pour prendre de l'elan, saut au mat (drapeau belge)
    L.zones.append((166, 176, 3.4))
    L.pole = 174
    # ---- puis entree du stade
    L.flag = 182
    return L


def level4():
    L = LB("Niveau 4 - Bois du Cazier", 200)
    L.theme = "mine"
    L.finish = "cage"
    L.ground(0, 199)
    L.e("sign_cazier", 4)
    L.entrance = 24
    L.beers(10, 8, 3)
    L.e("rat", 17)
    # ---- dans la galerie
    L.plat(28, 7, 4)
    L.beers(28, 6, 4)
    L.e("bat", 33, 5)
    L.e("rat", 36)
    L.hole(40, 42)
    L.arc(39, 5, 7)
    L.stairs(46, 3)
    L.e("bat", 50, 4)
    L.crate(53, 7)
    L.crate(54, 7, "hat")
    L.crate(55, 7)
    L.e("rat", 58)
    L.e("rat", 61)
    L.e("bat", 63, 5)
    # ---- zone velo 1 : les rails de la galerie
    L.zones.append((68, 110))
    L.e("cone", 74)
    L.hole(79, 81)
    L.arc(78, 5, 7)
    L.e("tire", 86)
    L.e("cone", 92)
    L.hole(96, 98)
    L.arc(95, 5, 7)
    L.e("tire", 101)
    L.hole(104, 105)
    L.beers(107, 9, 2)
    # ---- a pied
    L.plat(114, 7, 3)
    L.e("bat", 116, 4)
    L.e("rat", 119)
    L.plat(121, 6, 3)
    L.beers(121, 5, 3)
    L.hole(126, 128)
    L.arc(125, 5, 7)
    L.e("bat", 130, 5)
    L.e("rat", 132)
    L.crate(134, 7)
    L.crate(135, 7)
    L.stairs(138, 3)
    L.stairs(141, 3, down=True)
    L.e("bat", 144, 4)
    L.e("rat", 147)
    # ---- zone velo 2
    L.zones.append((150, 182))
    L.e("cone", 156)
    L.hole(161, 163)
    L.arc(160, 5, 7)
    L.e("tire", 168)
    L.hole(173, 175)
    L.arc(172, 5, 7)
    L.e("cone", 178)
    # ---- la cage de remontee
    L.e("rat", 185)
    L.e("bat", 187, 5)
    L.flag = 192
    return L


def level_robert():
    L = LB("Niveau 5 - En route chez Robert", 72)
    L.finish = "friterie"
    L.rain = True
    L.ground(0, 71)
    L.beers(6, 8, 4)
    L.e("pigeon", 13)
    L.crate(17, 7)
    L.crate(18, 7)
    L.hole(23, 25)
    L.arc(22, 5, 7)
    L.e("rat", 30)
    L.plat(33, 7, 4)
    L.beers(33, 6, 4)
    L.e("pigeon", 39)
    L.e("fly", 43, 5)
    L.beers(45, 8, 4)
    L.flag = 60  # la porte de la friterie
    return L


PLAT_LEVELS = {0: level1, 3: level4, 4: level_robert}


class Level:
    def __init__(self, lb):
        self.name = lb.name
        self.w = lb.w
        self.grid = lb.g
        self.pw = self.w * TILE
        self.crates = dict(lb.crates)

    def tile(self, tx, ty):
        if tx < 0 or tx >= self.w:
            return "#"
        if ty < 0 or ty >= ROWS:
            return "."
        return self.grid[ty][tx]

    def solid(self, tx, ty):
        return self.tile(tx, ty) in SOLID

    def solids_in(self, r):
        out = []
        for ty in range(r.top // TILE, (r.bottom - 1) // TILE + 1):
            for tx in range(r.left // TILE, (r.right - 1) // TILE + 1):
                if self.solid(tx, ty):
                    out.append((tx, ty))
        return out

    def ground_y(self, tx):
        for ty in range(ROWS):
            if self.solid(tx, ty):
                return ty * TILE
        return 10 * TILE


# ================================================================== ENTITES (niveau 1)
class Body:
    w = h = 8
    x = y = 0.0

    def rect(self):
        return pygame.Rect(math.floor(self.x), math.floor(self.y), self.w, self.h)

    def move(self, level, dx, dy):
        hx = hy = False
        bumped = []
        self.x += dx
        if dx:
            for tx, ty in level.solids_in(self.rect()):
                tr = pygame.Rect(tx * TILE, ty * TILE, TILE, TILE)
                if not self.rect().colliderect(tr):
                    continue
                self.x = tr.left - self.w if dx > 0 else tr.right
                hx = True
        self.y += dy
        if dy:
            for tx, ty in level.solids_in(self.rect()):
                tr = pygame.Rect(tx * TILE, ty * TILE, TILE, TILE)
                if not self.rect().colliderect(tr):
                    continue
                if dy > 0:
                    self.y = tr.top - self.h
                else:
                    self.y = tr.bottom
                    bumped.append((tx, ty))
                hy = True
        return hx, hy, bumped


class Player(Body):
    w, h = 10, 22

    def __init__(self, x, y):
        self.x, self.y = x, y
        self.vx = self.vy = 0.0
        self.on_ground = False
        self.facing = 1
        self.hearts = 3
        self.inv = 0
        self.attack = 0
        self.cooldown = 0
        self.power = 0
        self.mode = "walk"
        self.anim = 0.0
        self.jbuf = 0
        self.coyote = 0
        self.knock = 0
        self.wheel = 0.0
        self.bell_cd = 0
        self.t = 0
        self.run_t = 0
        self.bike_max = BIKE_SPEED

    def attack_rect(self):
        if self.attack <= 0:
            return None
        el = 18 - self.attack
        if not 3 <= el <= 14:
            return None
        if self.facing > 0:
            return pygame.Rect(int(self.x) + 6, int(self.y) - 4, 24, 24)
        return pygame.Rect(int(self.x) - 20, int(self.y) - 4, 24, 24)

    def update(self, inp, game):
        lvl = game.level
        self.t += 1
        if self.mode == "bike":
            # le velo prend de la vitesse jusqu'a sa vitesse max
            self.vx = clamp(max(self.vx, 1.6) + 0.06, 0.0, self.bike_max)
            self.facing = 1
        elif self.knock > 0:
            self.knock -= 1
        else:
            dirx = int(inp.right) - int(inp.left)
            if dirx and dirx != self.facing:
                self.run_t = 0
            elif dirx and self.on_ground:
                self.run_t = min(self.run_t + 1, 60)
            elif not dirx:
                self.run_t = 0
            # en courant longtemps dans la meme direction, on prend de l'elan (jusqu'a +40 %)
            target = dirx * RUN * (1 + 0.4 * self.run_t / 60.0)
            if target:
                acc = 0.25 if self.on_ground else 0.16
                self.vx += clamp(target - self.vx, -acc, acc)
                self.facing = 1 if target > 0 else -1
            else:
                self.vx *= 0.72 if self.on_ground else 0.95
                if abs(self.vx) < 0.05:
                    self.vx = 0.0
        self.jbuf = 7 if inp.jump_pressed else max(0, self.jbuf - 1)
        self.coyote = 6 if self.on_ground else max(0, self.coyote - 1)
        if self.jbuf and self.coyote:
            base = BIKE_JUMP_V if self.mode == "bike" else JUMP_V
            self.vy = base - 0.5 * max(0.0, abs(self.vx) - 1.2)  # plus on va vite, plus on saute haut
            self.jbuf = self.coyote = 0
            self.on_ground = False
            game.audio.play("jump")
        if not inp.jump_held and self.vy < -2.4:
            self.vy = -2.4
        self.vy = min(self.vy + GRAV, 7.0)
        hx, hy, bumped = self.move(lvl, self.vx, self.vy)
        if hy and self.vy > 0:
            self.on_ground = True
            self.vy = 0.0
        else:
            if hy:
                self.vy = 0.5
            self.on_ground = False
        if bumped:  # comme Mario : on tape la brique la plus proche du centre de la tete
            pc = self.x + self.w / 2
            tx, ty = min(bumped, key=lambda b: abs(b[0] * TILE + TILE / 2 - pc))
            game.hit_block(tx, ty)
        if hx and self.mode == "walk":
            self.vx = 0.0
        if self.cooldown:
            self.cooldown -= 1
        if self.attack:
            self.attack -= 1
        if self.bell_cd:
            self.bell_cd -= 1
        if inp.attack_pressed:
            if self.mode == "bike":
                if not self.bell_cd:
                    game.audio.play("bell")
                    game.popup("DRING DRING !", self.x, self.y - 10, (255, 255, 255))
                    self.bell_cd = 40
            elif not self.cooldown:
                self.attack = 18
                self.cooldown = 24
                game.audio.play("swing")
        if self.inv:
            self.inv -= 1
        if self.power:
            self.power -= 1
        self.anim += abs(self.vx) * 0.08
        self.wheel += self.vx * 0.25

    def hurt(self, game):
        if self.inv or self.power:
            return
        self.hearts -= 1
        game.audio.play("hurt")
        game.shake = 8
        if self.hearts <= 0:
            game.kill_player()
            return
        self.inv = 100
        self.vy = -3.5
        if self.mode == "walk":
            self.vx = -self.facing * 2.2
            self.knock = 12

    def draw(self, surf, camx, game, dead=False):
        if self.inv and (self.inv // 4) % 2 and not dead:
            return
        sx = int(self.x - camx) - 3
        sy = int(self.y - CAM_Y) - 2
        if dead:
            frame = "jump"
        elif self.mode == "bike" or not self.on_ground:
            frame = "jump"
        elif abs(self.vx) > 0.3:
            frame = "walk" if int(self.anim) % 2 else "stand"
        else:
            frame = "stand"
        img = game.art.player[(frame, self.facing)]
        if dead:
            img = pygame.transform.flip(img, False, True)
        if self.mode == "bike" and not dead:
            draw_rider_on_bike(surf, sx - 4, sy + 11, self.wheel, game.art.torso)
            sy -= 5
        else:
            surf.blit(img, (sx, sy))
        if not dead:
            wind = abs(self.vx) + (0.0 if self.on_ground else 0.8)
            nape_x = sx + 2 if self.facing > 0 else sx + 13
            draw_mullet(surf, nape_x, sy + 5, -self.facing, self.t, wind)
        if self.power and not dead:
            lean = -6 if self.facing > 0 else 6
            blink = self.power < 120 and (self.power // 6) % 2
            if not blink:
                draw_hat(surf, sx + 2, sy + 3, lean)
        if self.attack and not dead:
            p = 1 - self.attack / 18.0
            ang = math.radians(150 - 190 * p)
            px = sx + 8 + math.cos(ang) * 13 * self.facing
            py = sy + 10 - math.sin(ang) * 13
            rot = pygame.transform.rotate(game.art.bike, math.degrees(ang) * self.facing - 90 * self.facing)
            if self.facing < 0:
                rot = pygame.transform.flip(rot, True, False)
            surf.blit(rot, rot.get_rect(center=(int(px), int(py))))


class Enemy(Body):
    def __init__(self, kind, tx, ty):
        self.kind = kind
        if kind == "rat":
            self.w, self.h = 14, 8
            self.vx = -0.95
        else:
            self.w, self.h = 14, 11
            self.vx = -0.45 if kind == "pigeon" else -0.6
        self.x = tx * TILE + (TILE - self.w) / 2.0
        self.y = (ty + 1) * TILE - self.h
        self.base_y = self.y
        self.vy = 0.0
        self.active = False
        self.dead = False
        self.gone = False
        self.t = random.randint(0, 100)
        self.on_ground = False

    def kill(self, game, dirx, boom=False):
        if self.dead:
            return
        self.dead = True
        self.vx = dirx * 2.0
        self.vy = -3.5
        cx, cy = self.x + self.w / 2, self.y + self.h / 2
        if boom:
            game.explosion(cx, cy)
        col = {"rat": (120, 105, 100), "bat": (70, 50, 80)}.get(self.kind, (170, 175, 185))
        game.burst(cx, cy, col, 10)
        game.score += 1

    def update(self, game):
        lvl = game.level
        if not self.active:
            if self.x < game.camx + W + 24:
                self.active = True
            else:
                return
        self.t += 1
        if self.dead:
            self.vy += 0.3
            self.x += self.vx
            self.y += self.vy
            if self.y > ROWS * TILE + 30:
                self.gone = True
            return
        if self.kind in ("fly", "bat"):
            self.x += self.vx
            self.y = self.base_y + math.sin(self.t * 0.06) * 14
            if self.x < game.camx - 80:
                self.gone = True
            return
        self.vy = min(self.vy + GRAV, 6.0)
        hx, hy, _ = self.move(lvl, self.vx, self.vy)
        self.on_ground = hy and self.vy > 0
        if hy:
            self.vy = 0.0
        if hx:
            self.vx = -self.vx
        elif self.on_ground:
            fx = self.x + self.w + 1 if self.vx > 0 else self.x - 1
            fy = self.y + self.h + 2
            if not lvl.solid(int(fx // TILE), int(fy // TILE)):
                self.vx = -self.vx
        if self.y > ROWS * TILE + 30:
            self.gone = True

    def draw(self, surf, camx, art):
        if not self.active:
            return
        sx = int(self.x - camx) - 1
        sy = int(self.y - CAM_Y) - 1
        if self.kind == "fly":
            img = art.pigeon_fly[(self.t // 8) % 2]
        elif self.kind == "bat":
            img = art.bat[(self.t // 6) % 2]
        elif self.kind == "rat":
            img = art.rat[(self.t // 6) % 2]
        else:
            img = art.pigeon[(self.t // 10) % 2]
            sy += 0 if (self.t // 10) % 2 else 1
        if self.vx < 0:
            img = pygame.transform.flip(img, True, False)
        if self.dead:
            img = pygame.transform.flip(img, False, True)
        surf.blit(img, (sx, sy))


class Hazard(Body):
    """Pneu qui roule ou cone de chantier."""

    def __init__(self, kind, tx, ty):
        self.kind = kind
        if kind == "tire":
            self.w = self.h = 12
        else:
            self.w, self.h = 10, 12
        self.x = tx * TILE + (TILE - self.w) / 2.0
        self.y = (ty + 1) * TILE - self.h
        self.vx = 0.0
        self.vy = 0.0
        self.rot = 0.0
        self.dead = False
        self.gone = False

    def kill(self, game, dirx, boom=False):
        if self.dead:
            return
        self.dead = True
        self.vx = dirx * 2.5
        self.vy = -4
        if boom:
            game.explosion(self.x + self.w / 2, self.y + self.h / 2)
        game.burst(self.x + self.w / 2, self.y + self.h / 2, (230, 120, 30) if self.kind == "cone" else (40, 40, 40), 8)

    def update(self, game):
        if self.dead:
            self.vy += 0.3
            self.x += self.vx
            self.y += self.vy
            self.rot += 0.3
            if self.y > ROWS * TILE + 30:
                self.gone = True
            return
        if self.kind == "tire":
            if self.vx == 0 and self.x < game.camx + W + 10:
                self.vx = -1.5
            if self.vx:
                self.vy = min(self.vy + GRAV, 6)
                hx, hy, _ = self.move(game.level, self.vx, self.vy)
                if hy:
                    self.vy = 0
                if hx:
                    self.vx = -self.vx
                self.rot += self.vx / 6.0
                if self.y > ROWS * TILE + 30 or self.x < game.camx - 60:
                    self.gone = True

    def draw(self, surf, camx, theme="ville"):
        sx = int(self.x - camx)
        sy = int(self.y - CAM_Y)
        if theme == "mine" and self.kind == "cone":
            pygame.draw.polygon(surf, (90, 86, 84), [(sx - 1, sy + 12), (sx + 3, sy + 3), (sx + 7, sy + 1), (sx + 11, sy + 12)])
            pygame.draw.polygon(surf, (125, 120, 116), [(sx + 3, sy + 3), (sx + 7, sy + 1), (sx + 6, sy + 7)])
            pygame.draw.circle(surf, (30, 30, 34), (sx + 2, sy + 10), 2)
            return
        if self.kind == "tire":
            c = (sx + 6, sy + 6)
            if theme == "mine":
                pygame.draw.circle(surf, (95, 60, 30), c, 6)
                pygame.draw.circle(surf, (60, 40, 20), c, 6, 2)
                for k in range(4):
                    a = self.rot + k * math.pi / 2
                    pygame.draw.line(surf, (60, 40, 20), c, (c[0] + math.cos(a) * 5, c[1] + math.sin(a) * 5))
                return
            pygame.draw.circle(surf, (25, 25, 28), c, 6)
            pygame.draw.circle(surf, (120, 120, 125), c, 3)
            for k in range(3):
                a = self.rot + k * math.pi / 1.5
                pygame.draw.line(surf, (60, 60, 64), c, (c[0] + math.cos(a) * 5, c[1] + math.sin(a) * 5))
        else:
            pygame.draw.polygon(surf, (240, 120, 20), [(sx + 5, sy), (sx + 9, sy + 10), (sx + 1, sy + 10)])
            pygame.draw.line(surf, (250, 250, 250), (sx + 3, sy + 5), (sx + 7, sy + 5), 2)
            pygame.draw.rect(surf, (200, 90, 10), (sx, sy + 10, 10, 2))


class Pickup:
    def __init__(self, kind, tx, ty, rise=0):
        self.kind = kind
        self.tx, self.ty = tx, ty
        self.t = random.random() * 6
        self.taken = False
        self.rise = rise

    def rect(self):
        if self.kind == "beer":
            return pygame.Rect(self.tx * TILE + 3, self.ty * TILE + 3, 10, 11)
        return pygame.Rect(self.tx * TILE + 2, self.ty * TILE + 2 + self.rise, 12, 14)

    def update(self):
        self.t += 0.08
        if self.rise > 0:
            self.rise -= 1

    def draw(self, surf, camx, art):
        r = self.rect()
        sx, sy = r.x - camx, r.y - CAM_Y
        if self.kind == "beer":
            surf.blit(art.beer, (sx, sy + int(math.sin(self.t) * 2)))
        else:
            surf.blit(art.hat, (sx - 2, sy - 4 + int(math.sin(self.t * 1.5) * 2)))


class Particle:
    __slots__ = ("x", "y", "vx", "vy", "life", "maxl", "col", "size", "grav")

    def __init__(self, x, y, vx, vy, life, col, size=2, grav=0.15):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.life = self.maxl = life
        self.col, self.size, self.grav = col, size, grav


class Popup:
    def __init__(self, text, x, y, col, img=None):
        self.text, self.x, self.y, self.col, self.img = text, x, y, col, img
        self.life = 45


def draw_flagpole(surf, px, fy, t):
    """Mat facon Mario, avec le drapeau belge (noir, jaune, rouge de gauche a droite)."""
    bottom = POLE_BOTTOM - CAM_Y
    top = POLE_TOP - CAM_Y
    pygame.draw.rect(surf, (90, 92, 98), (px - 6, bottom - 5, 12, 5))
    pygame.draw.rect(surf, (225, 228, 232), (px - 1, top, 3, bottom - top))
    pygame.draw.line(surf, (150, 155, 165), (px + 1, top), (px + 1, bottom))
    pygame.draw.circle(surf, (60, 50, 20), (px, top - 3), 4)
    pygame.draw.circle(surf, (240, 200, 60), (px, top - 3), 3)
    wave = math.sin(t * 0.15) * 2
    w, h = 24, 15
    for k, col in enumerate(((225, 30, 40), (250, 210, 20), (25, 25, 25))):  # lu de gauche a droite : noir, jaune, rouge
        x1 = px - 1 - k * 8
        x0 = x1 - 8
        d1 = wave * k / 3.0
        d0 = wave * (k + 1) / 3.0
        pygame.draw.polygon(surf, col, [(x1, fy + d1), (x0, fy + d0), (x0, fy + h + d0), (x1, fy + h + d1)])
    pygame.draw.lines(surf, (15, 15, 15), True, [(px - 1, fy), (px - 1 - w, fy + wave), (px - 1 - w, fy + h + wave),
                                                  (px - 1, fy + h)], 1)


def draw_cazier_sign(surf, cx, gy, font, small):
    """Panneau d'accueil du site minier."""
    name = font.render("Bois du Cazier", False, (245, 245, 240))
    sub = small.render("Marcinelle - Charleroi", False, (200, 205, 210))
    pw = name.get_width() + 18
    ph = 34
    left, top = cx - pw // 2, gy - 26 - ph
    for px in (left + 8, left + pw - 10):
        pygame.draw.rect(surf, (70, 72, 80), (px, top + ph, 3, gy - top - ph))
    pygame.draw.rect(surf, (20, 22, 26), (left - 1, top - 1, pw + 2, ph + 2), border_radius=3)
    pygame.draw.rect(surf, (52, 60, 72), (left, top, pw, ph), border_radius=3)
    pygame.draw.rect(surf, (180, 120, 60), (left + 3, top + 3, pw - 6, 2))
    surf.blit(name, name.get_rect(midtop=(cx, top + 7)))
    surf.blit(sub, sub.get_rect(midtop=(cx, top + 23)))


def draw_mine_entrance(surf, ex, gy, font):
    """Entree de la galerie : facade en briques et ouverture sombre, boisee."""
    pygame.draw.rect(surf, (128, 58, 42), (ex - 18, gy - 86, 64, 86))
    for yy in range(gy - 84, gy, 4):
        pygame.draw.line(surf, (100, 44, 32), (ex - 18, yy), (ex + 45, yy))
    pygame.draw.rect(surf, (236, 238, 240), (ex - 22, gy - 92, 72, 7))
    pygame.draw.rect(surf, (10, 8, 10), (ex - 2, gy - 50, 34, 50))
    pygame.draw.ellipse(surf, (10, 8, 10), (ex - 2, gy - 62, 34, 26))
    pygame.draw.rect(surf, (112, 76, 42), (ex - 4, gy - 50, 4, 50))
    pygame.draw.rect(surf, (112, 76, 42), (ex + 32, gy - 50, 4, 50))
    pygame.draw.rect(surf, (130, 88, 48), (ex - 6, gy - 54, 44, 5))
    lab = font.render("GALERIE", False, (250, 230, 120))
    surf.blit(lab, lab.get_rect(center=(ex + 14, gy - 73)))


def draw_cage(surf, gx, gy, t, font):
    """Cage de remontee (ascenseur de mine) : la sortie du niveau 4."""
    col, dk = (78, 84, 100), (50, 54, 66)
    pygame.draw.rect(surf, col, (gx - 6, gy - 120, 5, 120))
    pygame.draw.rect(surf, col, (gx + 42, gy - 120, 5, 120))
    pygame.draw.rect(surf, col, (gx - 8, gy - 124, 57, 6))
    for k in range(2):
        pygame.draw.line(surf, (150, 150, 160), (gx + 14 + k * 12, 0), (gx + 14 + k * 12, gy - 44), 1)
    pygame.draw.rect(surf, dk, (gx, gy - 44, 40, 44))
    pygame.draw.rect(surf, (30, 30, 36), (gx + 3, gy - 41, 34, 41))
    for xx in range(gx + 3, gx + 38, 6):
        pygame.draw.line(surf, (120, 124, 136), (xx, gy - 41), (xx, gy))
    pygame.draw.rect(surf, (90, 94, 108), (gx, gy - 48, 40, 5))
    glow = 200 + int(math.sin(t * 0.2) * 55)
    lab = font.render("SORTIE", False, (90, glow, 110))
    r = lab.get_rect(center=(gx + 20, gy - 58))
    pygame.draw.rect(surf, (15, 25, 15), r.inflate(8, 4))
    surf.blit(lab, r)


def draw_hero_drinking(surf, x, gy, t, art):
    """Le heros (en grand) qui boit sa biere en boucle : il leve la chope, boit, la redescend."""
    sc = 2
    img = pygame.transform.scale(art.player[("stand", 1)], (16 * sc, 24 * sc))
    top = gy - 24 * sc
    draw_mullet(surf, x + 4, top + 10, -1, t, 0.6)
    surf.blit(img, (x, top))
    cyc = (t % 160) / 160.0
    if cyc < 0.22:
        k = cyc / 0.22
    elif cyc < 0.6:
        k = 1.0
    elif cyc < 0.78:
        k = 1.0 - (cyc - 0.6) / 0.18
    else:
        k = 0.0
    k = k * k * (3 - 2 * k)  # mouvement adouci
    shoulder = (x + 22, top + 23)
    hand = (x + 34 - 4 * k, top + 36 - 24 * k)
    pygame.draw.line(surf, (35, 25, 25), shoulder, hand, 6)
    pygame.draw.line(surf, (205, 30, 40), shoulder, (shoulder[0] + (hand[0] - shoulder[0]) * 0.35,
                                                     shoulder[1] + (hand[1] - shoulder[1]) * 0.35), 4)
    pygame.draw.line(surf, SKIN, (shoulder[0] + (hand[0] - shoulder[0]) * 0.35,
                                  shoulder[1] + (hand[1] - shoulder[1]) * 0.35), hand, 4)
    mug = pygame.transform.scale(art.beer, (20, 22))
    mug = pygame.transform.rotate(mug, 70 * k)  # on penche la chope vers la bouche
    surf.blit(mug, mug.get_rect(center=(int(hand[0] + 4 - 2 * k), int(hand[1] - 6 + 2 * k))))
    pygame.draw.circle(surf, SKIN, (int(hand[0]), int(hand[1])), 3)
    if 0.25 < cyc < 0.6:  # glou glou : petites bulles
        for i in range(3):
            ph = (t * 0.08 + i * 0.33) % 1.0
            surf.fill((255, 245, 200), (int(x + 40 + i * 3), int(top + 4 - ph * 16), 2, 2))
    if 0.6 < cyc:  # un peu de mousse sur la moustache
        for dx in (12, 16, 20, 25):
            surf.fill((250, 250, 240), (x + dx, top + 11, 3, 2))


def draw_friterie(surf, fx, gy, t, big, small):
    """Facade noire de la friterie (d'apres la photo) ; fx = la porte d'entree."""
    left, right = fx - 150, fx + 70
    top = gy - 86
    # toit en tuiles grises
    pygame.draw.polygon(surf, (58, 60, 66), [(left - 8, top), (left + 12, top - 18), (right - 12, top - 18), (right + 8, top)])
    for x in range(left, right, 8):
        pygame.draw.line(surf, (40, 42, 48), (x, top - 16), (x - 4, top))
    # facade noire
    pygame.draw.rect(surf, (18, 18, 20), (left, top, right - left, gy - top))
    pygame.draw.rect(surf, (40, 42, 46), (left, top, right - left, 4))
    for i, line in enumerate(("LA VRAIE", "FRITE BELGE")):
        img = small.render(line, False, (238, 238, 238))
        surf.blit(img, (left + 8 + i * 22, top + 10 + i * 14))
    # comptoir de vente eclaire + cornets
    wx = left + 90
    pygame.draw.rect(surf, (255, 214, 130), (wx, top + 34, 50, 26))
    pygame.draw.rect(surf, (200, 150, 70), (wx, top + 52, 50, 8))
    for k in range(3):
        cx = wx + 10 + k * 14
        pygame.draw.polygon(surf, (240, 232, 214), [(cx - 4, top + 46), (cx + 4, top + 46), (cx, top + 55)])
        for j in range(3):
            pygame.draw.line(surf, (226, 168, 48), (cx - 3 + j * 3, top + 46), (cx - 3 + j * 3, top + 42), 1)
    pygame.draw.rect(surf, (60, 62, 68), (wx - 2, top + 32, 54, 30), 2)
    # la porte ouverte, avec la lumiere chaude qui deborde sur le trottoir
    pygame.draw.rect(surf, (255, 205, 120), (fx, gy - 46, 28, 46))
    pygame.draw.rect(surf, (255, 230, 170), (fx + 4, gy - 42, 20, 40))
    pygame.draw.rect(surf, (70, 72, 80), (fx - 2, gy - 48, 32, 3))
    glow = pygame.Surface((60, 10), pygame.SRCALPHA)
    pygame.draw.ellipse(glow, (255, 210, 120, 90), (0, 0, 60, 10))
    surf.blit(glow, (fx - 16, gy - 5))
    # enseigne en arc au-dessus
    cx = fx - 20
    sub = small.render("LA FRITE DEPUIS 1952", False, (230, 230, 230))
    sw = sub.get_width() + 16
    sign = pygame.Rect(0, 0, sw, 38)
    sign.midbottom = (cx, top - 4)
    pygame.draw.rect(surf, (14, 14, 16), sign, border_top_left_radius=19, border_top_right_radius=19)
    pygame.draw.rect(surf, (225, 225, 225), sign, 1, border_top_left_radius=19, border_top_right_radius=19)
    name = big.render("Robert", False, (245, 245, 245))
    surf.blit(name, name.get_rect(center=(cx, sign.top + 13)))
    surf.blit(sub, sub.get_rect(center=(cx, sign.top + 29)))
    # la file de clients, capuches sur la tete, devant le comptoir
    rnd = random.Random(52)
    for k in range(3):
        px = wx - 30 - k * 16
        col = rnd.choice([(70, 72, 80), (40, 42, 48), (120, 130, 150), (60, 90, 140)])
        pygame.draw.rect(surf, (40, 50, 80), (px - 3, gy - 14, 7, 14))
        pygame.draw.rect(surf, col, (px - 5, gy - 30, 11, 17), border_radius=2)
        pygame.draw.circle(surf, col, (px, gy - 34), 6)
        pygame.draw.circle(surf, SKIN, (px + 2, gy - 33), 4)


CITY_SILHOUETTE = [(0, 1), (0, 0.4), (0.11, 0.45), (0.11, 0.55), (0.28, 0.5), (0.28, 0.17), (0.35, 0),
                   (0.43, 0.17), (0.43, 0.55), (0.53, 0.47), (0.6, 0.6), (0.66, 0.62), (0.66, 0.72), (0.71, 0.72),
                   (0.71, 0.92), (0.75, 0.92), (0.75, 0.68), (1, 0.45), (1, 1)]


def draw_city_sign(surf, cx, gy, font):
    """Panneau belge d'entree d'agglomeration : blanc, cadre noir, nom + silhouette de ville."""
    name = font.render("Charleroi", False, (15, 15, 15))
    pw = max(name.get_width() + 16, 66)
    ph = 52
    left, top = cx - pw // 2, gy - 22 - ph
    pygame.draw.rect(surf, (150, 155, 160), (cx - 2, top + ph - 2, 4, gy - (top + ph) + 2))
    pygame.draw.rect(surf, (120, 120, 125), (left - 1, top - 1, pw + 2, ph + 2), border_radius=4)
    pygame.draw.rect(surf, (250, 250, 248), (left, top, pw, ph), border_radius=4)
    pygame.draw.rect(surf, (15, 15, 15), (left + 2, top + 2, pw - 4, ph - 4), 1, border_radius=2)
    surf.blit(name, name.get_rect(midtop=(cx, top + 4)))
    w, h = 36, 20
    x0, y0 = cx - w // 2, top + ph - 5 - h
    pygame.draw.polygon(surf, (15, 15, 15), [(x0 + u * w, y0 + v * h) for u, v in CITY_SILHOUETTE])


def draw_roundabout(surf, sx, gy, t, font, art=None):
    """Rond-point de Charleroi, d'apres la photo : rocher gris, fontaines, muret blanc,
    panneaux de direction, et la sculpture jaune a taches noires au sommet."""
    # grand reverbere derriere
    lx = sx + 44
    pygame.draw.line(surf, (150, 155, 165), (lx, gy - 6), (lx, gy - 150), 3)
    pygame.draw.line(surf, (150, 155, 165), (lx, gy - 150), (lx - 10, gy - 154), 2)
    pygame.draw.rect(surf, (230, 230, 220), (lx - 14, gy - 156, 6, 3))
    # bassin + jets d'eau tout autour du rocher
    pygame.draw.ellipse(surf, (70, 110, 150), (sx - 58, gy - 22, 116, 18))
    pygame.draw.ellipse(surf, (110, 160, 200), (sx - 52, gy - 20, 104, 12))
    for k in range(9):
        bx = sx - 48 + k * 12
        h = 14 + (k % 3) * 4 + int(math.sin(t * 0.2 + k) * 2)
        for d in range(0, h, 2):
            u = d / float(h)
            px = bx + (4 if k % 2 else -4) * u
            surf.fill((210, 235, 250), (int(px), gy - 14 - d, 1, 2))
        surf.fill((240, 250, 255), (bx - 1, gy - 15 - h, 3, 2))
    # le rocher gris (socle a facettes)
    rock = [(sx - 30, gy - 16), (sx - 34, gy - 40), (sx - 24, gy - 66), (sx - 8, gy - 78),
            (sx + 10, gy - 76), (sx + 26, gy - 60), (sx + 32, gy - 36), (sx + 30, gy - 16)]
    pygame.draw.polygon(surf, (125, 130, 138), rock)
    pygame.draw.polygon(surf, (160, 166, 175), [(sx - 34, gy - 40), (sx - 24, gy - 66), (sx - 8, gy - 78),
                                                 (sx - 4, gy - 52), (sx - 14, gy - 30)])
    pygame.draw.polygon(surf, (98, 102, 112), [(sx + 10, gy - 76), (sx + 26, gy - 60), (sx + 32, gy - 36),
                                                (sx + 30, gy - 16), (sx + 12, gy - 22), (sx + 6, gy - 50)])
    for a, b in (((sx - 4, gy - 52), (sx + 6, gy - 50)), ((sx - 14, gy - 30), (sx + 12, gy - 22)),
                 ((sx - 20, gy - 60), (sx - 10, gy - 44))):
        pygame.draw.line(surf, (85, 88, 98), a, b)
    pygame.draw.lines(surf, (60, 62, 70), True, rock, 1)
    # cordes beiges drapees sur le rocher
    for k, (y0, sag) in enumerate(((gy - 64, 10), (gy - 44, 12))):
        pts = [(sx - 26 + i * 4, y0 + math.sin(math.pi * i / 13.0) * sag) for i in range(14)]
        pygame.draw.lines(surf, (200, 180, 130), False, pts, 1)
    # la statue : une creature jaune originale (sans taches), mulet, moustache et biere levee,
    # avec sa tres longue queue enroulee en spirale
    if art is not None:
        top = gy - 77
        yel, yel_dk, belly = (246, 206, 34), (150, 108, 10), (252, 234, 150)
        hair, hair_dk = HAIR, HAIR_DK
        # la queue : part du bas du dos et s'enroule vers le ciel
        pts = []
        for i in range(80):
            u = i / 79.0
            r = 3 + 15 * u
            a = math.pi + u * 4.4 * math.pi + math.sin(t * 0.03) * 0.12
            pts.append((sx - 16 - u * 10 + math.cos(a) * r, top - 16 - u * 54 + math.sin(a) * 4))
        pygame.draw.lines(surf, yel_dk, False, pts, 6)
        pygame.draw.lines(surf, yel, False, pts, 4)
        # pieds et corps tout rond
        for fx in (-9, 3):
            pygame.draw.ellipse(surf, yel_dk, (sx + fx - 1, top - 7, 10, 8))
            pygame.draw.ellipse(surf, yel, (sx + fx, top - 6, 8, 6))
        pygame.draw.ellipse(surf, yel_dk, (sx - 14, top - 41, 28, 37))
        pygame.draw.ellipse(surf, yel, (sx - 13, top - 40, 26, 35))
        pygame.draw.ellipse(surf, belly, (sx - 8, top - 33, 16, 24))
        # t-shirt zebre noir et blanc (bandes verticales), coupe a la forme du corps
        shirt = pygame.Surface((26, 35), pygame.SRCALPHA)
        for zx in range(0, 26, 3):
            shirt.fill((245, 245, 245) if (zx // 3) % 2 == 0 else (22, 22, 24), (zx, 0, 3, 35))
        mask = pygame.Surface((26, 35), pygame.SRCALPHA)
        pygame.draw.ellipse(mask, (255, 255, 255, 255), (0, 0, 26, 35))
        shirt.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        surf.blit(shirt, (sx - 13, top - 40), pygame.Rect(0, 0, 26, 24))
        pygame.draw.line(surf, (22, 22, 24), (sx - 11, top - 17), (sx + 11, top - 17), 1)
        # bras gauche sur la hanche
        pygame.draw.line(surf, yel_dk, (sx - 11, top - 32), (sx - 17, top - 22), 5)
        pygame.draw.line(surf, yel, (sx - 11, top - 32), (sx - 17, top - 22), 3)
        pygame.draw.line(surf, (245, 245, 245), (sx - 11, top - 32), (sx - 13, top - 29), 4)
        pygame.draw.line(surf, (22, 22, 24), (sx - 12, top - 31), (sx - 12, top - 29), 1)
        # le mulet, derriere la tete
        pygame.draw.polygon(surf, hair_dk, [(sx - 9, top - 60), (sx - 18, top - 46), (sx - 15, top - 34), (sx - 6, top - 40),
                                            (sx - 2, top - 52)])
        for k in range(4):
            wave = math.sin(t * 0.05 + k) * 1.5
            pygame.draw.line(surf, hair, (sx - 9 - k, top - 54 + k * 3), (sx - 16 - k + wave, top - 36 + k * 2), 2)
        # la tete
        hy = top - 50
        pygame.draw.circle(surf, yel_dk, (sx, hy), 12)
        pygame.draw.circle(surf, yel, (sx, hy), 11)
        for ex in (-8, 8):  # petites oreilles rondes
            pygame.draw.circle(surf, yel_dk, (sx + ex, hy - 10), 4)
            pygame.draw.circle(surf, yel, (sx + ex, hy - 10), 3)
        pygame.draw.rect(surf, hair, (sx - 9, hy - 12, 14, 4), border_radius=2)  # meche sur le front
        for ex in (-4, 4):  # yeux
            pygame.draw.ellipse(surf, (255, 255, 255), (sx + ex - 2, hy - 5, 5, 6))
            surf.fill((20, 20, 20), (sx + ex, hy - 3, 2, 3))
        pygame.draw.ellipse(surf, (90, 50, 20), (sx - 2, hy, 5, 3))  # nez
        # la grosse moustache en guidon
        pygame.draw.polygon(surf, (70, 34, 12), [(sx - 9, hy + 4), (sx, hy + 2), (sx + 9, hy + 4), (sx + 10, hy + 7),
                                                 (sx, hy + 5), (sx - 10, hy + 7)])
        pygame.draw.line(surf, (70, 34, 12), (sx - 10, hy + 6), (sx - 12, hy + 2), 2)
        pygame.draw.line(surf, (70, 34, 12), (sx + 10, hy + 6), (sx + 12, hy + 2), 2)
        pygame.draw.arc(surf, (120, 40, 30), (sx - 4, hy + 4, 8, 6), math.pi + 0.3, 2 * math.pi - 0.3, 1)
        # bras droit leve, la chope a la main
        sh = (sx + 11, top - 32)
        hand = (sx + 19, top - 58)
        pygame.draw.line(surf, yel_dk, sh, hand, 5)
        pygame.draw.line(surf, yel, sh, hand, 3)
        slv = (sh[0] + (hand[0] - sh[0]) * 0.22, sh[1] + (hand[1] - sh[1]) * 0.22)
        pygame.draw.line(surf, (245, 245, 245), sh, slv, 5)
        pygame.draw.line(surf, (22, 22, 24), (sh[0] + 1, sh[1] - 1), (slv[0] + 1, slv[1]), 1)
        pygame.draw.circle(surf, yel, hand, 3)
        mug = pygame.transform.scale(art.beer, (15, 15))
        surf.blit(mug, (hand[0] - 4, hand[1] - 15))
    # muret blanc en beton au premier plan + pelouse
    pygame.draw.rect(surf, (80, 140, 60), (sx - 76, gy - 8, 152, 8))
    pygame.draw.rect(surf, (235, 235, 228), (sx - 78, gy - 10, 156, 5))
    pygame.draw.rect(surf, (190, 190, 185), (sx - 78, gy - 6, 156, 2))
    # panneaux de direction (bleu et vert) a droite
    px = sx + 84
    pygame.draw.line(surf, (160, 165, 170), (px, gy), (px, gy - 50), 2)
    for k, (label, col) in enumerate((("Centre", (30, 80, 170)), ("Bruxelles", (30, 120, 70)))):
        img = font.render(label, False, (250, 250, 250))
        r = img.get_rect(midleft=(px - 22, gy - 44 + k * 13))
        pygame.draw.rect(surf, col, r.inflate(14, 4))
        pygame.draw.rect(surf, (250, 250, 250), r.inflate(14, 4), 1)
        surf.blit(img, r.move(4, 0))
        pygame.draw.polygon(surf, (250, 250, 250), [(r.left - 4, r.centery), (r.left, r.centery - 3), (r.left, r.centery + 3)])


def draw_stadium(surf, gx, gy, t, font):
    """Stade du Pays de Charleroi : gx = entree (ecran), gy = sol."""
    left = gx - 70
    width = 300
    # pylones d'eclairage
    for lx in (left + 8, left + width - 10):
        pygame.draw.line(surf, (70, 70, 78), (lx, gy - 70), (lx, gy - 160), 3)
        pygame.draw.rect(surf, (60, 60, 68), (lx - 10, gy - 172, 20, 12))
        for k in range(4):
            pygame.draw.rect(surf, (255, 250, 215), (lx - 9 + k * 5, gy - 170, 3, 8))
    # tribunes en gradins (on voit la foule depasser)
    pygame.draw.polygon(surf, (75, 75, 84), [(left, gy - 96), (left + 20, gy - 122),
                                              (left + width - 20, gy - 122), (left + width, gy - 96)])
    rnd = random.Random(int(t // 12))
    for y in range(gy - 120, gy - 98, 3):
        for x in range(left + 22, left + width - 22, 3):
            if rnd.random() < 0.7:
                c = rnd.choice([(20, 20, 20), (240, 240, 240), (240, 240, 240), (20, 20, 20), SKIN, (200, 30, 40)])
                pygame.draw.rect(surf, c, (x, y, 2, 2))
    # facade en beton
    pygame.draw.rect(surf, (150, 150, 156), (left, gy - 96, width, 96))
    pygame.draw.rect(surf, (175, 175, 182), (left, gy - 96, width, 4))
    for x in range(left + 8, left + width - 8, 22):
        pygame.draw.rect(surf, (120, 120, 128), (x, gy - 86, 3, 86))
    # bandeau zebre noir et blanc
    for i in range(0, width, 8):
        pygame.draw.rect(surf, (20, 20, 20) if (i // 8) % 2 else (245, 245, 245), (left + i, gy - 78, 8, 12))
    # enseigne
    label = font.render("STADE DU PAYS DE CHARLEROI", False, (255, 255, 255))
    lr = label.get_rect(center=(gx + 18, gy - 56))
    pygame.draw.rect(surf, (20, 20, 25), lr.inflate(10, 6))
    pygame.draw.rect(surf, (240, 240, 240), lr.inflate(10, 6), 1)
    surf.blit(label, lr)
    # entree / tunnel
    pygame.draw.rect(surf, (25, 25, 30), (gx, gy - 40, 38, 40))
    pygame.draw.rect(surf, (200, 200, 205), (gx - 3, gy - 43, 44, 4))
    for i in range(5):
        pygame.draw.line(surf, (70, 70, 76), (gx + 4 + i * 8, gy - 39), (gx + 4 + i * 8, gy - 26))
    # drapeaux zebres sur le toit
    for fx in (left + 60, left + 150, left + 240):
        pygame.draw.line(surf, (200, 200, 205), (fx, gy - 122), (fx, gy - 140), 1)
        # drapeau zebre noir et blanc, bandes verticales, qui ondule au vent
        for k in range(6):
            wave = int(math.sin(t * 0.15 + fx + k * 0.6) * k * 0.4)
            col = (20, 20, 20) if k % 2 else (245, 245, 245)
            pygame.draw.rect(surf, col, (fx + 1 + k * 2, gy - 140 + wave, 2, 10))
        pygame.draw.rect(surf, (20, 20, 20), (fx + 1, gy - 140, 1, 10))


# ================================================================== NIVEAU 2 : LE STADE (3 voies, vu de dos)
LANE_W = 64
HOR = 60 + (H - 180) // 2
PY = H - 8
DCAM = 120.0
SPAWN_Z = 760.0


def proj(z):
    s = DCAM / (z + DCAM)
    return s, HOR + (PY - HOR) * s


class LaneStage:
    LENGTH = 14000
    name = "Niveau 2 - Le Stade"
    tips = ["Gauche / Droite : changer de voie    Haut / Espace : sauter",
            "Saute ou évite les jets de bière, les ballons et les joueurs au sol !"]

    def __init__(self, game):
        self.g = game
        self.dist = 0.0
        self.speed = 4.6
        self.lane = 1
        self.lx = 1.0
        self.jump_h = 0.0
        self.jump_v = 0.0
        self.hearts = 3
        self.inv = 0
        self.t = 0
        self.objs = []
        self.next_row = 520.0
        self.rnd = random.Random(7)
        self.over = 0
        self.shake = 0
        self.parts = []
        self.pops = []
        self.bg = self._make_bg(game.font_s)

    def _make_bg(self, font):
        s = pygame.Surface((W, HOR))
        for y in range(HOR):
            k = y / HOR
            pygame.draw.line(s, (int(25 + 30 * k), int(30 + 30 * k), int(60 + 30 * k)), (0, y), (W, y))
        pygame.draw.polygon(s, (55, 55, 62), [(0, HOR - 6), (0, 14), (W, 14), (W, HOR - 6)])
        rnd = random.Random(4)
        for y in range(16, HOR - 16, 2):
            for x in range(0, W, 2):
                if rnd.random() < 0.8:
                    c = rnd.choice([(20, 20, 20), (240, 240, 240), (20, 20, 20), (240, 240, 240), SKIN,
                                    (200, 30, 40), (90, 90, 100)])
                    s.fill(c, (x, y, 2, 2))
            if y % 8 == 0:
                pygame.draw.line(s, (45, 45, 52), (0, y), (W, y))
        for i in range(0, W, 8):  # tifo zebre
            s.fill((20, 20, 20) if (i // 8) % 2 else (245, 245, 245), (i, HOR - 16, 8, 6))
        for x in range(0, W, 96):  # panneaux publicitaires
            dark = (x // 96) % 2 == 0
            s.fill((20, 20, 24) if dark else (240, 240, 240), (x, HOR - 10, 96, 10))
            txt = font.render("CHARLEROI" if dark else "BIÈRE", False, (255, 255, 255) if dark else (200, 30, 40))
            s.blit(txt, txt.get_rect(center=(x + 48, HOR - 5)))
        for lx in (14, W - 14):  # projecteurs
            pygame.draw.line(s, (80, 80, 90), (lx, 14), (lx, 4), 2)
            s.fill((255, 250, 210), (lx - 10, 0, 20, 6))
        return s

    # -------------------------------------------------- logique
    def spawn_row(self, at):
        rnd = self.rnd
        lanes = [0, 1, 2]
        rnd.shuffle(lanes)
        n = 1 if rnd.random() < 0.5 else 2
        for L in lanes[:n]:
            kind = rnd.choice(["jet", "jet", "ball", "lying"])
            side = -1 if L == 0 else 1 if L == 2 else rnd.choice([-1, 1])
            self.objs.append({"kind": kind, "lane": L, "at": at, "done": False,
                              "ph": rnd.random() * 6, "side": side})
        if rnd.random() < 0.5:
            self.objs.append({"kind": "beer", "lane": lanes[n], "at": at, "done": False,
                              "ph": rnd.random() * 6, "side": 1})

    def hit(self, kind):
        if self.inv:
            return
        self.hearts -= 1
        self.inv = 90
        self.shake = 10
        self.g.audio.play("splash" if kind == "jet" else "hurt")
        self.pops.append(["SPLASH !" if kind == "jet" else "AÏE !", CX + (self.lx - 1) * LANE_W, PY - 80, 50])
        for _ in range(20):
            col = (245, 200, 60) if kind == "jet" else (250, 250, 250)
            self.parts.append([CX + (self.lx - 1) * LANE_W, PY - 40, random.uniform(-2.5, 2.5),
                               random.uniform(-4, -1), 30, col])
        if self.hearts <= 0:
            self.over = 100
            self.g.audio.play("die")

    def update(self, inp):
        self.t += 1
        if self.shake:
            self.shake -= 1
        for p in self.parts:
            p[0] += p[2]
            p[1] += p[3]
            p[3] += 0.2
            p[4] -= 1
        self.parts = [p for p in self.parts if p[4] > 0]
        for p in self.pops:
            p[2] -= 0.6
            p[3] -= 1
        self.pops = [p for p in self.pops if p[3] > 0]
        if self.over:
            self.over -= 1
            return "dead" if self.over == 0 else None
        if inp.left_pressed:
            self.lane = max(0, self.lane - 1)
        if inp.right_pressed:
            self.lane = min(2, self.lane + 1)
        self.lx += clamp(self.lane - self.lx, -0.15, 0.15)
        if inp.jump_pressed and self.jump_h == 0:
            self.jump_v = 5.8
            self.g.audio.play("jump")
        if self.jump_h > 0 or self.jump_v > 0:
            self.jump_h += self.jump_v
            self.jump_v -= 0.26
            if self.jump_h <= 0:
                self.jump_h = self.jump_v = 0.0
        if self.inv:
            self.inv -= 1
        prog = self.dist / self.LENGTH
        self.speed = 4.6 + 2.2 * prog
        self.dist += self.speed
        while self.next_row < self.dist + SPAWN_Z and self.next_row < self.LENGTH - 400:
            self.spawn_row(self.next_row)
            self.next_row += self.rnd.uniform(200, 290) * (1 - 0.2 * prog)
        for o in self.objs:
            if o["kind"] == "ball":
                o["at"] -= 1.6
            z = o["at"] - self.dist
            if o["done"] or not (-8 < z < 8):
                continue
            if abs(self.lx - o["lane"]) > 0.45:
                continue
            o["done"] = True
            if o["kind"] == "beer":
                o["taken"] = True
                self.g.add_beer(1)
                self.pops.append(["+1", CX + (self.lx - 1) * LANE_W, PY - 70, 30])
            elif o["kind"] == "jet":
                if self.jump_h < 12:  # on peut sauter par-dessus la flaque / le jet
                    self.hit("jet")
            elif self.jump_h < 10:
                self.hit(o["kind"])
        self.objs = [o for o in self.objs if o["at"] - self.dist > -60 and not o.get("taken")]
        if self.dist >= self.LENGTH:
            self.g.audio.play("crowd")
            return "clear"
        return None

    # -------------------------------------------------- dessin
    def draw(self, surf):
        g = self.g
        ox = random.randint(-2, 2) if self.shake else 0
        surf.blit(self.bg, (ox, 0))
        rnd = random.Random(self.t // 6)
        for _ in range(30):  # supporters qui sautent
            surf.fill(rnd.choice([(20, 20, 20), (245, 245, 245)]), (rnd.randint(0, W), rnd.randint(16, HOR - 18), 2, 2))
        for y in range(HOR, H):
            s = (y - HOR) / float(PY - HOR)
            s = max(s, 0.02)
            z = DCAM / s - DCAM
            wz = z + self.dist
            surf.fill((150, 72, 50) if int(wz / 90) % 2 else (138, 64, 44), (0, y, W, 1))
            half = 116 * s
            surf.fill((70, 150, 60) if int(wz / 70) % 2 else (60, 135, 52),
                      (int(CX - half) + ox, y, int(2 * half), 1))
            lw = max(1, int(2 * s))
            for edge in (-96, 96):
                surf.fill((240, 240, 240), (int(CX + edge * s) + ox, y, lw, 1))
            if int(wz / 40) % 2 == 0:
                for sep in (-32, 32):
                    surf.fill((225, 225, 225), (int(CX + sep * s) + ox, y, lw, 1))
        # cage d'arrivee
        zg = self.LENGTH - self.dist
        items = [(o["at"] - self.dist, o) for o in self.objs]
        if 0 < zg < SPAWN_Z + 400:
            items.append((zg, {"kind": "goal"}))
        items = [it for it in items if -40 < it[0] <= SPAWN_Z + 400]
        items.sort(key=lambda it: -it[0])
        player_drawn = False
        for z, o in items:
            if z < 0 and not player_drawn:
                self.draw_player(surf, ox)
                player_drawn = True
            self.draw_obj(surf, z, o, ox)
        if not player_drawn:
            self.draw_player(surf, ox)
        for p in self.parts:
            surf.fill(p[5], (int(p[0]) + ox, int(p[1]), 2, 2))
        for p in self.pops:
            g.text(surf, p[0], g.font_m, int(p[1]), int(p[2]), (255, 230, 90), center=True)
        # HUD
        surf.blit(g.art.beer, (5, 4))
        g.text(surf, "x %d" % g.beers, g.font_m, 18, 4, (255, 240, 180))
        for i in range(3):
            surf.blit(g.art.heart if i < self.hearts else g.art.heart_empty, (66 + i * 9, 7))
        g.text(surf, "VIES %d" % g.lives, g.font_s, 98, 6, (255, 255, 255))
        g.text(surf, self.name, g.font_s, W - 4 - g.font_s.size(self.name)[0], 6, (230, 230, 240))
        pygame.draw.rect(surf, (20, 20, 25), (140, 8, 60, 5))
        pygame.draw.rect(surf, (120, 220, 120), (141, 9, int(58 * min(1, self.dist / self.LENGTH)), 3))

    def draw_player(self, surf, ox):
        x = int(CX + (self.lx - 1) * LANE_W) + ox
        pygame.draw.ellipse(surf, (40, 80, 35), (x - 12, PY - 4, 24, 7))
        if self.inv and (self.inv // 4) % 2:
            return
        if self.over:
            draw_back_rider(surf, x, PY - int(self.jump_h) + (100 - self.over) // 4, self.t, 0)
            return
        draw_back_rider(surf, x, PY - int(self.jump_h), self.t, self.t * 0.35)

    def draw_obj(self, surf, z, o, ox):
        g = self.g
        s, y = proj(max(z, -DCAM + 10))
        kind = o["kind"]
        if kind == "goal":
            w = int(80 * s)
            h = int(70 * s)
            for side in (-1, 1):
                pygame.draw.line(surf, (250, 250, 250), (CX + side * w + ox, y), (CX + side * w + ox, y - h), max(1, int(4 * s)))
            pygame.draw.line(surf, (250, 250, 250), (CX - w + ox, y - h), (CX + w + ox, y - h), max(1, int(4 * s)))
            for i in range(-w, w, max(3, int(10 * s))):
                pygame.draw.line(surf, (200, 200, 210), (CX + i + ox, y - h), (CX + i + ox, y), 1)
            if s > 0.15:
                lab = g.font_m.render("ARRIVÉE", False, (255, 230, 80))
                surf.blit(lab, lab.get_rect(center=(CX + ox, y - h - 8)))
            return
        x = CX + (o["lane"] - 1) * LANE_W * s + ox
        if kind == "beer":
            size = max(2, int(16 * s))
            img = pygame.transform.scale(g.art.beer, (size, int(size * 1.1)))
            bob = math.sin(self.t * 0.15 + o["ph"]) * 3 * s
            surf.blit(img, (x - size // 2, y - int(22 * s + bob) - size))
        elif kind == "ball":
            r = max(1, int(9 * s))
            bounce = abs(math.sin(self.t * 0.14 + o["ph"])) * 26 * s
            pygame.draw.ellipse(surf, (40, 80, 35), (x - r, y - max(1, r // 3), 2 * r, max(2, 2 * r // 3)))
            c = (int(x), int(y - bounce - r))
            pygame.draw.circle(surf, (250, 250, 250), c, r)
            pygame.draw.circle(surf, (30, 30, 30), c, r, 1)
            if r > 3:
                a = self.t * 0.2
                for k in range(3):
                    aa = a + k * 2.1
                    pygame.draw.circle(surf, (30, 30, 30), (int(c[0] + math.cos(aa) * r * 0.5),
                                                          int(c[1] + math.sin(aa) * r * 0.5)), max(1, r // 4))
        elif kind == "lying":
            w = max(6, int(78 * s))
            h = max(3, int(w * 24 / 60))
            surf.blit(pygame.transform.scale(g.art.lying, (w, h)), (x - w // 2, y - h + int(3 * s)))
            if s > 0.25:  # des etoiles tournent au-dessus de sa tete
                hx, hy = x - w // 2 + w * 52 // 60, y - h + int(3 * s)
                for k in range(3):
                    a = self.t * 0.15 + k * 2.1
                    pygame.draw.circle(surf, (255, 225, 70), (int(hx + math.cos(a) * 9 * s), int(hy + math.sin(a) * 3 * s)),
                                       max(1, int(2 * s)))
        elif kind == "jet":
            self.draw_thrower(surf, x, y, s, o, ox)

    def draw_thrower(self, surf, x, y, s, o, ox):
        """Un supporter au bord du terrain lance des gobelets de biere sur la piste."""
        g = self.g
        side = o["side"]
        tt = (self.t + int(o["ph"] * 10)) % 64
        fx = CX + side * 146 * s + ox
        fh = max(6, int(68 * s))
        fw = max(4, int(fh * 30 / 52))
        img = pygame.transform.scale(g.art.thrower[0 if tt < 16 else 1], (fw, fh))
        if side > 0:
            img = pygame.transform.flip(img, True, False)
        surf.blit(img, (fx - fw // 2, y - fh))
        # la flaque mousseuse : la zone a eviter (ou a sauter)
        pw, ph = max(6, int(42 * s)), max(3, int(10 * s))
        pygame.draw.ellipse(surf, (196, 146, 34), (x - pw // 2, y - ph // 2, pw, ph))
        pygame.draw.ellipse(surf, (246, 196, 62), (x - pw // 2 + 2, y - ph // 2 + 1, pw - 4, ph - 2))
        for k in range(7):
            a = k * 0.9 + o["ph"]
            surf.fill((255, 252, 238), (int(x + math.cos(a) * pw * 0.38), int(y + math.sin(a) * ph * 0.3), max(1, int(3 * s)), max(1, int(2 * s))))
        hand = (fx + side * -fw * 0.1, y - fh * 0.97)
        if 16 <= tt < 44:  # le gobelet vole en tournant et perd de la mousse
            u = (tt - 16) / 28.0
            px = hand[0] + (x - hand[0]) * u
            py = hand[1] + (y - 4 * s - hand[1]) * u - math.sin(math.pi * u) * 34 * s
            for k in (1, 2, 3):  # gouttes qui s'echappent derriere lui
                uu = max(0.0, u - k * 0.05)
                dx = hand[0] + (x - hand[0]) * uu
                dy = hand[1] + (y - 4 * s - hand[1]) * uu - math.sin(math.pi * uu) * 34 * s + k * 2 * s
                surf.fill((255, 250, 230) if k == 1 else (246, 196, 62), (int(dx), int(dy), max(1, int(2 * s)), max(1, int(2 * s))))
            size = max(3, int(14 * s))
            cup = pygame.transform.rotate(pygame.transform.scale(g.art.cup, (max(2, size * 7 // 9), size)), -side * u * 300)
            surf.blit(cup, cup.get_rect(center=(int(px), int(py))))
        elif tt >= 44:  # SPLASH : la biere gicle en couronne
            k2 = (tt - 44) / 20.0
            for k in range(8):
                a = math.pi * (0.1 + 0.8 * k / 7)
                r = (6 + 22 * k2) * s
                col = (255, 252, 238) if k % 2 else (246, 196, 62)
                surf.fill(col, (int(x + math.cos(a) * r * 1.4 * (1 if k % 2 else -1)), int(y - math.sin(a) * r * (1 - k2) * 1.2),
                                max(1, int(3 * s)), max(1, int(3 * s))))


# ================================================================== NIVEAU 3 : LA COURSE DES TERRILS
class Racer:
    def __init__(self, name, color, base, x, player=False):
        self.name, self.color, self.base, self.x = name, color, base, x
        self.player = player
        self.v = 0.0
        self.done = False
        self.phase = random.random() * 6
        self.wheel = 0.0


class RaceStage:
    FINISH = 3300
    name = "Niveau 3 - La Course des Terrils"
    tips = ["Tape B-I-È-R-E le plus vite possible pour pédaler !",
            "Faute = ralenti. ESPACE devant un supporter : bière x1,2 (20 s)"]
    HILLS = [(520, 260, 70), (1280, 310, 100), (2120, 290, 85), (3300, 420, 130)]
    ACCEPT = [("b",), ("i",), ("e", "è", "é", "ê"), ("r",), ("e", "è", "é", "ê")]
    WORD = "BIÈRE"

    def __init__(self, game):
        self.g = game
        self.t = 0
        self.count = 3 * FPS
        self.go_t = 0
        self.racers = [Racer("Toi", (205, 30, 40), 0, 70, player=True),
                       Racer("Gégé", (40, 160, 60), 1.02, 58),
                       Racer("Momo", (235, 200, 30), 1.14, 46),
                       Racer("Jef", (60, 120, 220), 1.25, 34)]
        self.me = self.racers[0]
        self.energy = 0.0
        self.idx = 0
        self.words = 0
        self.wrong = 0
        self.boost = 0
        self.sups = [{"x": 980.0, "taken": False}, {"x": 1950.0, "taken": False}, {"x": 2780.0, "taken": False}]
        self.order = []
        self.result = None
        self.end_t = 0
        self.camx = 0.0
        self.camy = 0.0
        self.pops = []
        self.sky = self._sky()

    def _sky(self):
        s = pygame.Surface((W, H))
        for y in range(H):
            k = y / H
            pygame.draw.line(s, (int(120 + 110 * k), int(140 + 60 * k), int(190 - 20 * k)), (0, y), (W, y))
        return s

    def ground(self, x):
        b = 0.0
        for c, hw, h in self.HILLS:
            d = abs(x - c)
            if d < hw:
                b = max(b, h * (1 + math.cos(math.pi * d / hw)) / 2)
        return 160.0 - b

    def slope_up(self, x):
        return (self.ground(x - 2) - self.ground(x + 2)) / 4.0

    def factor(self, x):
        return clamp(1.0 - 0.6 * self.slope_up(x), 0.55, 1.4)

    def update(self, inp):
        self.t += 1
        g = self.g
        for p in self.pops:
            p[2] -= 0.5
            p[3] -= 1
        self.pops = [p for p in self.pops if p[3] > 0]
        if self.count > 0:
            if self.count % FPS == 0:
                g.audio.play("beep")
            self.count -= 1
            if self.count == 0:
                g.audio.play("go")
                self.go_t = 50
            return None
        if self.go_t:
            self.go_t -= 1
        # frappe au clavier
        for ch in inp.typed:
            c = ch.lower()
            if c in self.ACCEPT[self.idx]:
                self.idx += 1
                self.energy = min(self.energy + 0.34, 2.6)
                g.audio.play("key")
                if self.idx == len(self.ACCEPT):
                    self.idx = 0
                    self.words += 1
                    self.energy = min(self.energy + 0.25, 2.6)
                    self.pops.append(["BIÈRE !", self.me.x, self.ground(self.me.x) - 50, 40])
            else:
                self.energy *= 0.45
                self.wrong = 20
                g.audio.play("wrong")
        if self.wrong:
            self.wrong -= 1
        self.energy *= 0.975
        # supporters avec une biere tendue
        if inp.space_pressed:
            for sp in self.sups:
                if not sp["taken"] and -40 < sp["x"] - self.me.x < 24:
                    sp["taken"] = True
                    self.boost = 20 * FPS
                    g.add_beer(1)
                    g.audio.play("power")
                    self.pops.append(["VITESSE x1,2 !", self.me.x, self.ground(self.me.x) - 56, 60])
                    break
        if self.boost:
            self.boost -= 1
        # deplacement des coureurs
        for r in self.racers:
            f = self.factor(r.x)
            if r.player:
                target = (0.3 + self.energy) * f * (1.2 if self.boost else 1.0)
            elif r.done:
                target = 0.6
            else:
                target = r.base * f * (1 + 0.12 * math.sin(self.t * 0.013 + r.phase))
            r.v += (target - r.v) * 0.12
            r.x += r.v
            r.wheel += r.v * 0.25
            if not r.done and r.x >= self.FINISH:
                r.done = True
                self.order.append(r)
                if r.player:
                    self.result = self.order.index(r) + 1
                    self.end_t = 200
                    g.audio.play("crowd" if self.result == 1 else "hurt")
        target_cx = self.me.x - 110
        self.camx += (target_cx - self.camx) * 0.2
        self.camy += ((self.ground(self.me.x) - (H - 60)) - self.camy) * 0.1
        self.camy = clamp(self.camy, -90, 0)
        if self.end_t:
            self.end_t -= 1
            if self.end_t == 0:
                return "clear" if self.result == 1 else "dead"
        return None

    def place(self):
        if self.result:
            return self.result
        return 1 + sum(1 for r in self.racers if not r.player and (r.done or r.x > self.me.x))

    # -------------------------------------------------- dessin
    def draw_racer(self, surf, r):
        g = self.g
        comp = pygame.Surface((32, 36), pygame.SRCALPHA)
        if r.player:
            draw_rider_on_bike(comp, 4, 21, r.wheel, g.art.torso)
            draw_mullet(comp, 10, 10, -1, self.t, 1.0 + r.v)
        else:
            draw_bike(comp, 4, 21, r.wheel, 1, r.color)
        if r.player:
            pass
        else:
            k = (30, 25, 25)
            pygame.draw.circle(comp, k, (17, 6), 5)
            pygame.draw.circle(comp, r.color, (17, 5), 4)
            pygame.draw.rect(comp, SKIN, (18, 7, 4, 4))
            pygame.draw.rect(comp, k, (11, 10, 10, 11))
            pygame.draw.rect(comp, r.color, (12, 11, 8, 9))
            pygame.draw.line(comp, SKIN, (19, 13), (24, 21), 2)
            pygame.draw.rect(comp, (30, 30, 40), (11, 19, 9, 5))
            draw_pedal_legs(comp, (15, 22), (15, 31), r.wheel * 0.9, 1, (30, 30, 40))
        ang = math.degrees(math.atan(self.slope_up(r.x)))
        rot = pygame.transform.rotate(comp, ang)
        sx = int(r.x - self.camx)
        gy = int(self.ground(r.x) - self.camy)
        th = math.radians(ang)
        surf.blit(rot, rot.get_rect(center=(int(sx - 17 * math.sin(th)), int(gy - 17 * math.cos(th)))))
        if r.player and self.boost:
            for k in range(4):
                a = self.t * 0.2 + k * 1.57
                surf.fill((255, 230, 90), (int(sx + math.cos(a) * 16), int(gy - 18 + math.sin(a) * 16), 2, 2))
        if not r.player:
            g.text(surf, r.name, g.font_s, sx, gy - 42, r.color, center=True)

    def draw(self, surf):
        g = self.g
        surf.blit(self.sky, (0, 0))
        for layer, f in g.art.layers[:1]:
            lw = layer.get_width()
            off = -int(self.camx * f) % lw
            surf.blit(layer, (off - lw, -int(self.camy * 0.3) - 10 + H - LH))
            surf.blit(layer, (off, -int(self.camy * 0.3) - 10 + H - LH))
        cx, cy = self.camx, self.camy
        pts = [(sx, self.ground(cx + sx) - cy) for sx in range(0, W + 8, 4)]
        pygame.draw.polygon(surf, (58, 56, 60), pts + [(W + 8, H), (0, H)])
        for sx in range(0, W + 8, 6):
            wx = int((cx + sx) // 6)
            if (wx * 7919) % 5 == 0:
                gy = self.ground(cx + sx) - cy
                pygame.draw.rect(surf, (70, 105, 60), (sx, gy + 4 + (wx % 7), 4, 3))
        pygame.draw.lines(surf, (130, 95, 62), False, pts, 3)
        # depart et arrivee
        for x, label in ((80, "DÉPART"), (self.FINISH, "ARRIVÉE")):
            sx = int(x - cx)
            if -60 < sx < W + 60:
                gy = int(self.ground(x) - cy)
                pygame.draw.line(surf, (220, 220, 225), (sx - 22, gy), (sx - 22, gy - 52), 2)
                pygame.draw.line(surf, (220, 220, 225), (sx + 22, gy), (sx + 22, gy - 52), 2)
                for i in range(11):
                    for j in range(2):
                        c = (20, 20, 20) if (i + j) % 2 else (245, 245, 245)
                        pygame.draw.rect(surf, c, (sx - 22 + i * 4, gy - 60 + j * 4, 4, 4))
                g.text(surf, label, g.font_s, sx, gy - 68, (255, 240, 120), center=True)
        # supporters
        for sp in self.sups:
            sx = int(sp["x"] - cx)
            if -30 < sx < W + 30:
                gy = int(self.ground(sp["x"]) - cy)
                surf.blit(g.art.fan, (sx - 6, gy - 16 - 4))
                if not sp["taken"]:
                    pygame.draw.line(surf, SKIN, (sx - 4, gy - 12), (sx - 12, gy - 16), 2)
                    surf.blit(g.art.beer, (sx - 20, gy - 26 + int(math.sin(self.t * 0.2) * 1)))
                    near = -40 < sp["x"] - self.me.x < 24
                    if near and (self.t // 8) % 2:
                        g.text(surf, "ESPACE !", g.font_m, sx - 10, gy - 40, (255, 240, 80), center=True)
                else:
                    g.text(surf, "Santé !", g.font_s, sx, gy - 30, (255, 255, 255), center=True)
        for r in sorted(self.racers, key=lambda r: r.player):
            self.draw_racer(surf, r)
        for p in self.pops:
            g.text(surf, p[0], g.font_m, int(p[1] - cx), int(p[2] - cy), (255, 230, 90), center=True)
        # HUD : progression, place, bonus, mot a taper
        bar_x, bar_w = 60, W - 120
        pygame.draw.rect(surf, (20, 20, 25), (bar_x - 2, 4, bar_w + 4, 8))
        for c, hw, h in self.HILLS:
            hx = bar_x + int(bar_w * c / self.FINISH)
            pygame.draw.polygon(surf, (90, 90, 95), [(hx - 6, 11), (hx, 5), (hx + 6, 11)])
        for r in self.racers:
            px = bar_x + int(bar_w * min(1, r.x / self.FINISH))
            pygame.draw.rect(surf, r.color, (px - 1, 5 if r.player else 7, 3, 6 if r.player else 4))
        place = self.place()
        g.text(surf, "%d%s / 4" % (place, "er" if place == 1 else "e"), g.font_m, 6, 2, (255, 255, 255))
        surf.blit(g.art.beer, (W - 46, 2))
        g.text(surf, "x %d" % g.beers, g.font_s, W - 34, 4, (255, 240, 180))
        if self.boost:
            g.text(surf, "x1,2  %ds" % (self.boost // FPS + 1), g.font_s, W // 2, 16, (255, 220, 80), center=True)
        panel = pygame.Surface((W, 30), pygame.SRCALPHA)
        panel.fill((10, 10, 20, 170))
        surf.blit(panel, (0, H - 30))
        x = CX - 50
        for i, ch in enumerate(self.WORD):
            col = (120, 230, 120) if i < self.idx else (255, 255, 255)
            if i == self.idx and self.wrong:
                col = (255, 70, 70)
            img = g.font_b.render(ch, False, col)
            surf.blit(img, img.get_rect(center=(x + i * 25, H - 15)))
            if i == self.idx:
                pygame.draw.rect(surf, (255, 220, 80), (x + i * 25 - 8, H - 4, 16, 2))
        g.text(surf, "mots : %d" % self.words, g.font_s, 6, H - 20, (220, 220, 230))
        speed_w = int(clamp(self.me.v / 3.0, 0, 1) * 50)
        pygame.draw.rect(surf, (40, 40, 50), (W - 58, H - 20, 52, 8))
        pygame.draw.rect(surf, (240, 120, 40), (W - 57, H - 19, speed_w, 6))
        if self.count > 0 or self.go_t:
            label = str((self.count - 1) // FPS + 1) if self.count > 0 else "GO !"
            g.text(surf, label, g.font_b, CX, 70, (255, 230, 80), center=True)
        if self.result:
            msg = "1er ! Champion des terrils !" if self.result == 1 else "Tu termines %de... Réessaie !" % self.result
            g.text(surf, msg, g.font_m, CX, 60, (255, 230, 80) if self.result == 1 else (255, 120, 120), center=True)


# ================================================================== NIVEAU 5 : CHEZ ROBERT LA FRITE
SAUCES = [("Mayo", (250, 240, 190)), ("Andalouse", (240, 140, 60)), ("Samouraï", (225, 70, 40)),
          ("Ketchup", (190, 25, 30))]
FRY_X = [W // 2 - 104, W // 2, W // 2 + 104]
BATH_TOP, BATH_BOT = 128, 168
WIN1 = (60, 80)    # fenetre du 1er bain (frites blondes)
WIN2 = (65, 84)    # fenetre du 2e bain (frites dorees)


FRY_RAW, FRY_BLOND, FRY_GOLD = (250, 246, 222), (244, 222, 146), (230, 160, 38)
FRY_BROWN, FRY_BURNT = (150, 86, 28), (46, 36, 30)


def fry_color(stage, cook):
    """Couleur des frites : crues (presque blanches) -> blondes (1er bain) -> dorees (2e bain) -> brulees."""
    def mix(a, b, u):
        u = clamp(u, 0.0, 1.0)
        return tuple(int(a[i] + (b[i] - a[i]) * u) for i in range(3))
    if stage == "brule":
        return FRY_BURNT
    if stage == "bain1":
        if cook <= 70:
            return mix(FRY_RAW, FRY_BLOND, cook / 70.0)
        return mix(FRY_BLOND, (190, 150, 80), (cook - 70) / 30.0) if cook < 100 else mix((190, 150, 80), FRY_BURNT, (cook - 100) / 18.0)
    if stage == "repos":
        return FRY_BLOND
    if cook < 75:  # 2e bain : elles dorent
        return mix(FRY_BLOND, FRY_GOLD, cook / 75.0)
    return mix(FRY_GOLD, FRY_BROWN, (cook - 75) / 25.0) if cook < 100 else mix(FRY_BROWN, FRY_BURNT, (cook - 100) / 18.0)


FRY_DIRS = {"h": (1, 0), "v": (0, -1), "d": (1, -1), "a": (-1, -1), "s": (2, -1), "t": (-2, -1)}


def make_fry_pile(seed, width, n):
    """Un tas de frites croisees, plus haut au milieu : (dx, dy, direction, longueur), du fond vers l'avant."""
    rnd = random.Random(seed)
    out = []
    for k in range(n):
        dx = rnd.uniform(-width / 2.0 + 7, width / 2.0 - 7)
        mound = 1 - (dx / (width / 2.0)) ** 2
        layer = k / float(n)
        d = rnd.choice("hhhsst") if layer < 0.5 else rnd.choice("hhsttda")
        ln = rnd.randint(11, 16) if d in "hva" or d == "d" else rnd.randint(7, 9)
        dy = -int(layer * 9 * mound) - rnd.randint(0, 2)
        ln = min(ln, int(2 * (width / 2.0 - abs(dx)) / abs(FRY_DIRS[d][0] or 1)) + 4)
        out.append((int(dx - FRY_DIRS[d][0] * ln / 2.0), dy + abs(FRY_DIRS[d][1]) * ln // 2, d, ln))
    return out


def make_cone_pile():
    """Les frites dressees en eventail qui sortent du cornet."""
    return [(-4, 0, "a", 8), (3, 0, "d", 8), (-2, 0, "v", 10), (1, 0, "v", 11), (-1, 1, "a", 7), (2, 1, "d", 7)]


def draw_fries(surf, cx, base, pile, color):
    """Frites en pixel-art : batonnets de 4 px, contour sombre, face eclairee, bouts plus cuits."""
    dark = tuple(int(c * 0.55) for c in color)
    tip = tuple(int(c * 0.82) for c in color)
    light = tuple(min(255, int(c * 1.05) + 22) for c in color)
    for dx, dy, d, ln in pile:
        ux, uy = FRY_DIRS[d]
        x0, y0 = cx + dx, base + dy
        if d in ("t", "s"):  # pente douce : on comble entre deux pas
            for k in range(ln - 1):
                surf.fill(dark, (x0 + ux * k + min(ux, 0) - 1, y0 + uy * k - 1, abs(ux) + 4, 4))
        pts = [(x0 + ux * k, y0 + uy * k) for k in range(ln)]
        for px, py in pts:  # contour
            surf.fill(dark, (px - 1, py - 1, 4, 4))
        for k, (px, py) in enumerate(pts):  # la frite, avec des bouts un peu plus dores
            surf.fill(tip if k in (0, ln - 1) else color, (px + min(ux, 0) if abs(ux) == 2 else px, py, 2 + (abs(ux) == 2 and k < ln - 1) * 2 - (abs(ux) == 2 and k < ln - 1 and False), 2))
        for px, py in pts[1:-1]:  # le reflet sur le dessus
            surf.fill(light, (px, py, 1, 1) if d != "h" else (px, py, 1, 1))


class FritesStage:
    name = "Niveau 5 - Chez Robert la frite"
    tips = ["Gauche/Droite : panier   Bas : plonger   Haut : sortir",
            "1er bain blond, repos, 2e bain doré ! Sauce 1-4, ESPACE : servir"]
    GOAL = 8
    TIME = 150 * FPS
    MAX_ANGRY = 4

    def __init__(self, game):
        self.g = game
        self.t = 0
        self.sel = 1
        self.hx = float(FRY_X[1])
        self.sauce = 0
        self.rnd = random.Random(12)
        self.piles = [make_fry_pile(40 + i, 56, 24) for i in range(3)]
        self.cone_pile = make_cone_pile()
        self.baskets = [{"st": "vide", "cook": 0.0, "rest": 0.0, "q1": None, "rest_ok": True} for _ in range(3)]
        self.ready = []
        self.queue = [self.new_customer() for _ in range(3)]
        for i, c in enumerate(self.queue):
            c["x"] = W // 2 - 70 + i * 42
        self.next_cust = 4 * FPS
        self.served = 0
        self.angry = 0
        self.timer = self.TIME
        self.pops = []
        self.parts = []
        self.end = 0
        self.result = None
        self.rnd = random.Random(12)
        self.rain = [(random.randint(0, W), random.randint(0, 200)) for _ in range(70)]
        self.bg_back, self.bg_front = self._make_bg(game.font_s, game.font_sign)

    # -------------------------------------------------- decor fixe
    def _make_bg(self, small, big):
        back = pygame.Surface((W, H))
        back.fill((16, 16, 18))
        wx0, wy0, wx1, wy1 = 18, 24, W - 18, 96
        for y in range(wy0, wy1):  # ciel gris et pluvieux
            k = (y - wy0) / float(wy1 - wy0)
            pygame.draw.line(back, (int(150 + 35 * k), int(154 + 31 * k), int(162 + 26 * k)), (wx0, y), (wx1, y))
        pygame.draw.rect(back, (150, 72, 52), (wx0, 50, wx1 - wx0, 14))  # muret de briques en face
        for y in range(50, 64, 4):
            pygame.draw.line(back, (120, 56, 40), (wx0, y), (wx1, y))
        pygame.draw.rect(back, (85, 120, 60), (wx0, 46, 90, 5))
        pygame.draw.line(back, (90, 92, 100), (W - 64, 26), (W - 64, 66), 3)  # poteau
        for y in range(64, wy1):  # paves jaunes en arete de poisson
            k = (y - 64) / float(wy1 - 64)
            col = (int(176 + 20 * k), int(140 + 16 * k), int(58 + 8 * k))
            pygame.draw.line(back, col, (wx0, y), (wx1, y))
        for y in range(66, wy1, 5):
            off = (y // 5) % 2 * 6
            for x in range(wx0 + off, wx1, 12):
                pygame.draw.line(back, (150, 115, 45), (x, y), (x + 6, y + 4))
        # auvent noir et toit en tuiles au-dessus de l'ouverture
        pygame.draw.rect(back, (12, 12, 14), (0, 0, W, wy0))
        for x in range(0, W, 10):
            pygame.draw.line(back, (40, 42, 48), (x, 0), (x + 6, wy0 - 4))
        pygame.draw.rect(back, (28, 28, 32), (0, wy0 - 4, W, 4))
        # enseigne en arc, facon friterie
        cx = W // 2 + 70
        pygame.draw.ellipse(back, (14, 14, 16), (cx - 62, -30, 124, 78))
        pygame.draw.ellipse(back, (230, 230, 230), (cx - 62, -30, 124, 78), 1)
        name = big.render("Robert", False, (245, 245, 245))
        back.blit(name, name.get_rect(center=(cx, 18)))
        sub = small.render("LA FRITE DEPUIS 1952", False, (230, 230, 230))
        back.blit(sub, sub.get_rect(center=(cx, 34)))
        txt = small.render("LA VRAIE FRITE BELGE", False, (240, 240, 240))
        pygame.draw.rect(back, (14, 14, 16), (wx0, wy0, txt.get_width() + 12, 14))
        back.blit(txt, (wx0 + 6, wy0 + 1))
        pygame.draw.rect(back, (50, 52, 58), (wx0 - 2, wy0, 2, wy1 - wy0))
        pygame.draw.rect(back, (50, 52, 58), (wx1, wy0, 2, wy1 - wy0))
        front = pygame.Surface((W, H), pygame.SRCALPHA)
        # comptoir inox
        pygame.draw.rect(front, (190, 195, 202), (0, 96, W, 8))
        pygame.draw.line(front, (235, 238, 242), (0, 96), (W, 96))
        pygame.draw.rect(front, (118, 122, 130), (0, 104, W, 10))
        # friteuse inox avec trois bains d'huile
        pygame.draw.rect(front, (140, 145, 152), (8, 114, W - 16, H - 114))
        pygame.draw.rect(front, (175, 180, 188), (8, 114, W - 16, 3))
        for x in FRY_X:
            pts = [(x - 44, BATH_TOP), (x + 44, BATH_TOP), (x + 50, BATH_BOT), (x - 50, BATH_BOT)]
            pygame.draw.polygon(front, (98, 102, 110), [(p[0] + (-3 if i in (0, 3) else 3), p[1] + (-3 if i < 2 else 3))
                                                        for i, p in enumerate(pts)])
            pygame.draw.polygon(front, (122, 84, 18), pts)
            pygame.draw.line(front, (200, 150, 50), pts[0], pts[1], 1)
        for x in range(30, W - 30, 40):  # boutons du thermostat
            pygame.draw.circle(front, (60, 62, 68), (x, 190), 4)
            pygame.draw.circle(front, (220, 60, 40), (x, 190), 1)
        return back, front

    # -------------------------------------------------- logique
    def new_customer(self):
        r = self.rnd
        return {"sauce": r.randrange(4), "pat": 1.0,
                "col": r.choice([(70, 72, 80), (40, 42, 48), (120, 130, 150), (150, 40, 40), (60, 90, 140), (200, 200, 205)]),
                "hood": r.random() < 0.6, "pants": r.choice([(40, 50, 80), (30, 30, 34), (150, 140, 120)]),
                "skin": r.choice([SKIN, (205, 160, 120), (150, 105, 75)]), "x": W + 20.0}

    def pop(self, text, x, y, col=(255, 230, 90)):
        self.pops.append([text, x, y, 60, col])

    def serve(self):
        portion = self.ready.pop(0)
        c = self.queue.pop(0)
        g = self.g
        x = W // 2
        if portion["q1"] == "cru" or portion["q2"] == "cru":
            self.pop("C'est cru, fieu !", x, 70, (255, 120, 120))
            g.audio.play("wrong")
        elif portion["q2"] == "trop" or portion["q1"] == "trop":
            self.pop("C'est trop cuit !", x, 70, (255, 120, 120))
            g.audio.play("wrong")
        elif self.sauce != c["sauce"]:
            self.pop("Pas la bonne sauce...", x, 70, (255, 160, 100))
            g.audio.play("wrong")
        else:
            self.served += 1
            if portion["rest_ok"]:
                self.pop("Une frite comme chez Robert ! +3", x, 70)
                g.add_beer(3)
            else:
                self.pop("Bonnes frites ! +1", x, 70)
                g.add_beer(1)
            for _ in range(12):
                self.parts.append([x, 60, random.uniform(-2, 2), random.uniform(-3, -1), 30, (255, 220, 80)])

    def update(self, inp):
        g = self.g
        self.t += 1
        for p in self.parts:
            p[0] += p[2]
            p[1] += p[3]
            p[3] += 0.12
            p[4] -= 1
        self.parts = [p for p in self.parts if p[4] > 0]
        for p in self.pops:
            p[2] -= 0.4
            p[3] -= 1
        self.pops = [p for p in self.pops if p[3] > 0]
        if self.end:
            self.end -= 1
            return self.result if self.end == 0 else None
        self.timer -= 1
        # clients
        self.next_cust -= 1
        if self.next_cust <= 0 and len(self.queue) < 5:
            self.queue.append(self.new_customer())
            self.next_cust = self.rnd.randint(4 * FPS, 7 * FPS)
        for i, c in enumerate(self.queue):
            c["pat"] -= 1.0 / ((30 if i == 0 else 48) * FPS)
            tx = W // 2 - 70 + i * 42
            c["x"] += (tx - c["x"]) * 0.05
        gone = [c for c in self.queue if c["pat"] <= 0]
        if gone:
            self.queue = [c for c in self.queue if c["pat"] > 0]
            self.angry += len(gone)
            g.audio.play("hurt")
            self.pop("Trop long ! Il s'en va...", W // 2, 60, (255, 120, 120))
        # commandes du joueur
        if inp.left_pressed:
            self.sel = max(0, self.sel - 1)
        if inp.right_pressed:
            self.sel = min(2, self.sel + 1)
        self.hx += (FRY_X[self.sel] - self.hx) * 0.3
        b = self.baskets[self.sel]
        x = FRY_X[self.sel]
        if inp.down_pressed:
            if b["st"] == "vide":
                b.update(st="bain1", cook=0.0, rest_ok=True)
                g.audio.play("splash")
                self.pop("Plouf ! 1er bain", x, 120, (255, 255, 255))
            elif b["st"] in ("tot1", "tot2"):  # sorties trop tot : on les replonge, la cuisson reprend
                b["st"] = "bain1" if b["st"] == "tot1" else "bain2"
                g.audio.play("splash")
                self.pop("On replonge !", x, 120, (255, 255, 255))
            elif b["st"] == "repos":
                b["rest_ok"] = b["rest"] >= 100
                b.update(st="bain2", cook=0.0)
                g.audio.play("splash")
                self.pop("2e bain !" if b["rest_ok"] else "Pas assez reposé...", x, 120,
                         (255, 255, 255) if b["rest_ok"] else (255, 160, 100))
        if inp.up_pressed:
            if b["st"] in ("bain1", "bain2"):
                c = b["cook"]
                first = b["st"] == "bain1"
                lo, hi = WIN1 if first else WIN2
                if c < lo:  # trop tot : encore pales, il faudra les replonger
                    b.update(st="tot1" if first else "tot2")
                    g.audio.play("wrong")
                    self.pop("Trop tôt ! Pas assez cuites", x, 120, (255, 160, 100))
                elif c > hi:  # trop tard : gachees
                    b.update(st="gache", was=b["st"])
                    g.audio.play("wrong")
                    self.pop("Trop tard ! Gâchées", x, 120, (255, 120, 120))
                elif first:
                    b.update(st="repos", rest=0.0, q1="ok")
                    g.audio.play("stomp")
                    self.pop("Blondes, parfait !", x, 120, (140, 255, 140))
                elif len(self.ready) < 4:
                    self.ready.append({"q1": "ok", "q2": "ok", "rest_ok": b["rest_ok"], "cook": c})
                    self.pop("Dorées ! Au cornet", x, 120, (140, 255, 140))
                    b.update(st="vide", cook=0.0, q1=None)
                    g.audio.play("block")
                else:
                    self.pop("Comptoir plein : sers d'abord !", x, 120, (255, 230, 120))
            elif b["st"] in ("brule", "gache"):
                b.update(st="vide", cook=0.0, q1=None)
                self.pop("À la poubelle !", x, 120, (255, 120, 120))
                g.audio.play("block")
        if inp.digit:
            self.sauce = inp.digit - 1
            g.audio.play("key")
        if inp.space_pressed:
            if not self.ready:
                self.pop("Pas encore de frites prêtes !", W // 2, 90, (255, 255, 255))
            elif not self.queue:
                self.pop("Personne à servir", W // 2, 90, (255, 255, 255))
            else:
                self.serve()
        # cuisson
        for i, bk in enumerate(self.baskets):
            bx = FRY_X[i]
            if bk["st"] in ("bain1", "bain2"):
                bk["cook"] += 100.0 / ((4.2 if bk["st"] == "bain1" else 3.4) * FPS)
                if self.t % 3 == 0:
                    self.parts.append([bx + random.uniform(-36, 36), random.uniform(BATH_TOP + 6, BATH_BOT - 4),
                                       0, -0.4, 14, (250, 225, 140)])
                if bk["cook"] >= 118:
                    bk["st"] = "brule"
                    g.audio.play("hurt")
                    self.pop("Brûlé !!", bx, 120, (255, 90, 90))
            elif bk["st"] == "repos":
                bk["rest"] = min(100.0, bk["rest"] + 100.0 / (2.5 * FPS))
            elif bk["st"] == "brule" and self.t % 4 == 0:
                self.parts.append([bx + random.uniform(-20, 20), BATH_TOP, random.uniform(-0.3, 0.3), -0.8, 40, (60, 60, 64)])
        # fin du service
        if self.served >= self.GOAL:
            self.result, self.end = "clear", 160
            g.audio.play("crowd")
            self.pop("Service terminé : bravo !", W // 2, 70)
        elif self.timer <= 0 or self.angry >= self.MAX_ANGRY:
            self.result, self.end = "dead", 160
            g.audio.play("die")
            self.pop("Trop de clients mécontents..." if self.angry >= self.MAX_ANGRY else "Fini le temps !",
                     W // 2, 70, (255, 120, 120))
        return None

    # -------------------------------------------------- dessin
    def draw_customer(self, surf, c, x, feet, sc, first):
        h = int(44 * sc)
        w = int(20 * sc)
        top = feet - h
        k = (25, 22, 22)
        pygame.draw.rect(surf, c["pants"], (x - w // 2 + 2, top + int(h * 0.62), w - 4, int(h * 0.38)))
        pygame.draw.rect(surf, k, (x - w // 2 - 1, top + int(h * 0.22) - 1, w + 2, int(h * 0.44) + 2), border_radius=3)
        pygame.draw.rect(surf, c["col"], (x - w // 2, top + int(h * 0.22), w, int(h * 0.44)), border_radius=3)
        r = max(3, int(7 * sc))
        hc = (top + int(h * 0.12))
        if c["hood"]:
            pygame.draw.circle(surf, c["col"], (x, hc), r + 2)
        pygame.draw.circle(surf, c["skin"], (x, hc + 1), r)
        if sc > 0.7:
            surf.fill((20, 20, 20), (x - 3, hc, 2, 2))
            surf.fill((20, 20, 20), (x + 2, hc, 2, 2))
        name, col = SAUCES[c["sauce"]]
        pc = c["pat"]
        barc = (90, 220, 90) if pc > 0.5 else ((240, 200, 60) if pc > 0.25 else (240, 60, 50))
        if not first:  # petite pastille de sauce + patience
            dy = top - 9
            pygame.draw.circle(surf, col, (x, dy), 4)
            pygame.draw.circle(surf, (30, 20, 15), (x, dy), 4, 1)
            pygame.draw.rect(surf, (40, 40, 40), (x - 8, dy - 8, 16, 2))
            pygame.draw.rect(surf, barc, (x - 8, dy - 8, int(16 * clamp(pc, 0, 1)), 2))
        # bulle de commande + patience pour le premier client
        if first:
            bw = 46
            by = top - 26
            pygame.draw.rect(surf, (250, 250, 248), (x - bw // 2, by, bw, 20), border_radius=5)
            pygame.draw.polygon(surf, (250, 250, 248), [(x - 3, by + 20), (x + 3, by + 20), (x, by + 25)])
            pygame.draw.polygon(surf, (236, 226, 205), [(x - bw // 2 + 4, by + 4), (x - bw // 2 + 14, by + 4),
                                                        (x - bw // 2 + 9, by + 17)])
            for fx in range(3):
                surf.fill((226, 168, 48), (x - bw // 2 + 6 + fx * 3, by + 1, 2, 5))
            pygame.draw.circle(surf, col, (x + 2, by + 10), 5)
            pygame.draw.circle(surf, (60, 40, 30), (x + 2, by + 10), 5, 1)
            num = self.g.font_s.render(str(c["sauce"] + 1), False, (20, 20, 20))
            surf.blit(num, (x + 11, by + 3))
            pygame.draw.rect(surf, (40, 40, 40), (x - bw // 2, by - 5, bw, 3))
            pygame.draw.rect(surf, barc, (x - bw // 2, by - 5, int(bw * clamp(pc, 0, 1)), 3))

    def draw_basket(self, surf, i):
        b = self.baskets[i]
        x = FRY_X[i]
        st = b["st"]
        lowered = st in ("bain1", "bain2", "brule")
        if st in ("tot1", "tot2", "gache"):  # frites sorties de l'huile : couleur de leur cuisson actuelle
            st = {"tot1": "bain1", "tot2": "bain2"}.get(st, b.get("was", "bain1"))
        top = BATH_TOP + 8 if lowered else BATH_TOP - 4
        bw, bh = 64, 22
        # anse vers le heros
        pygame.draw.line(surf, (60, 60, 66), (x, top + bh), (x, top + bh + 18), 3)
        pygame.draw.rect(surf, (30, 30, 30), (x - 4, top + bh + 14, 8, 8))
        # le fond du panier (grillage), puis le tas de frites qui depasse, puis le bord avant
        for gx in range(x - bw // 2 + 8, x + bw // 2, 8):
            pygame.draw.line(surf, (120, 124, 132), (gx, top + 4), (gx, top + bh))
        if st != "vide":
            draw_fries(surf, x, top + 15, self.piles[i], fry_color(st, b["cook"]))
        pygame.draw.rect(surf, (170, 175, 182), (x - bw // 2, top, bw, bh), 1)
        pygame.draw.rect(surf, (150, 155, 162), (x - bw // 2, top + bh - 5, bw, 5))
        for gx in range(x - bw // 2 + 4, x + bw // 2, 4):
            surf.fill((110, 114, 122), (gx, top + bh - 5, 1, 5))
        if lowered:  # huile qui frit par-dessus
            oil = pygame.Surface((bw + 8, 10), pygame.SRCALPHA)
            oil.fill((150, 100, 20, 150))
            surf.blit(oil, (x - bw // 2 - 4, top + bh - 8))
        elif st == "repos" and self.t % 20 < 10:  # egouttage
            surf.fill((220, 190, 90), (x - 10 + (self.t // 20) % 3 * 10, top + bh + 2, 1, 3))

    def draw_gauge(self, surf, i):
        b = self.baskets[i]
        x = FRY_X[i]
        st = b["st"]
        gx, gy, gw = x - 36, 117, 72
        g = self.g
        label = {"vide": "Bas : plonger", "bain1": "1er bain", "repos": "Repos...", "bain2": "2e bain",
                 "brule": "BRÛLÉ !", "tot1": "Trop tôt !", "tot2": "Trop tôt !", "gache": "Gâchées !"}[st]
        if st == "repos" and b["rest"] >= 100:
            label = "Reposé : Bas !"
        col = (255, 120, 120) if st in ("brule", "gache", "tot1", "tot2") else (255, 255, 255)
        g.text(surf, label, g.font_s, x, 107, col, center=True)
        hint = {"tot1": "Bas : replonger", "tot2": "Bas : replonger", "gache": "Haut : jeter", "brule": "Haut : jeter"}.get(st)
        if hint:  # la touche a presser, a la place de la jauge
            g.text(surf, hint, g.font_s, x, 120, (255, 230, 120) if (self.t // 15) % 2 else (255, 255, 255), center=True)
            return
        pygame.draw.rect(surf, (25, 25, 28), (gx - 1, gy - 1, gw + 2, 7))
        if st in ("bain1", "bain2"):
            win = WIN1 if st == "bain1" else WIN2
            wcol = (120, 220, 110) if st == "bain1" else (235, 180, 50)
            sc = gw / 118.0
            pygame.draw.rect(surf, (70, 60, 50), (gx, gy, gw, 5))
            pygame.draw.rect(surf, wcol, (gx + int(win[0] * sc), gy, int((win[1] - win[0]) * sc), 5))
            pygame.draw.rect(surf, (170, 40, 30), (gx + int(100 * sc), gy, gw - int(100 * sc), 5))
            nx = gx + int(min(b["cook"], 118) * sc)
            pygame.draw.rect(surf, (255, 255, 255), (nx - 1, gy - 2, 3, 9))
            inwin = win[0] <= b["cook"] <= win[1]
            if inwin and (self.t // 6) % 2:
                g.text(surf, "Haut !", g.font_s, x + 46, 114, (140, 255, 140))
        elif st == "repos":
            pygame.draw.rect(surf, (60, 80, 120), (gx, gy, int(gw * b["rest"] / 100.0), 5))

    def draw(self, surf):
        g = self.g
        surf.blit(self.bg_back, (0, 0))
        # file d'attente (du plus loin au plus proche)
        for i in range(len(self.queue) - 1, -1, -1):
            c = self.queue[i]
            sc = max(0.45, 1.0 - 0.13 * i)
            feet = 98 - i * 5
            self.draw_customer(surf, c, int(c["x"]), feet, sc, i == 0)
        # pluie
        surf.set_clip(pygame.Rect(18, 24, W - 36, 72))
        for k, (rx, ry) in enumerate(self.rain):
            yy = (ry + self.t * 4) % 90 + 20
            xx = (rx - self.t) % W
            pygame.draw.line(surf, (200, 210, 225), (xx, yy), (xx - 1, yy + 4))
        surf.set_clip(None)
        surf.blit(self.bg_front, (0, 0))
        # cornets prets sur le comptoir
        for i, p in enumerate(self.ready):
            cx = 26 + i * 22
            draw_fries(surf, cx, 89, self.cone_pile, fry_color("pret", p["cook"]))
            pygame.draw.polygon(surf, (238, 230, 214), [(cx - 7, 88), (cx + 7, 88), (cx, 103)])
            pygame.draw.line(surf, (200, 190, 170), (cx - 7, 88), (cx, 103))
        # sauces (1 a 4)
        for i, (name, col) in enumerate(SAUCES):
            sx = W - 150 + i * 36
            sel = i == self.sauce
            up = 4 if sel else 0
            pygame.draw.rect(surf, (30, 30, 30), (sx - 1, 79 - up, 14, 19), border_radius=3)
            pygame.draw.rect(surf, col, (sx, 80 - up, 12, 17), border_radius=3)
            pygame.draw.rect(surf, (240, 240, 240), (sx + 4, 75 - up, 4, 5))
            g.text(surf, str(i + 1), g.font_s, sx + 6, 89 - up, (20, 20, 20), center=True, shadow=False)
            if sel:
                pygame.draw.rect(surf, (255, 220, 60), (sx - 3, 73 - up, 18, 27), 1)
        g.text(surf, SAUCES[self.sauce][0], g.font_s, W - 150 + self.sauce * 36 + 6, 99, (255, 230, 120), center=True)
        # paniers, jauges
        for i in range(3):
            self.draw_basket(surf, i)
            self.draw_gauge(surf, i)
        sx = FRY_X[self.sel]
        pygame.draw.polygon(surf, (255, 220, 60), [(sx - 5, 172), (sx + 5, 172), (sx, 178)])
        for p in self.parts:
            surf.fill(p[5], (int(p[0]), int(p[1]), 2, 2))
        # le heros, de dos, au fourneau
        draw_back_rider(surf, int(self.hx), H + 22, self.t, 0, bike=False)
        # HUD
        sec = max(0, self.timer // FPS)
        g.text(surf, "%d:%02d" % (sec // 60, sec % 60), g.font_m, 8, 2, (255, 255, 255) if sec > 20 else (255, 90, 90))
        g.text(surf, "Servis %d/%d" % (self.served, self.GOAL), g.font_s, 60, 6, (140, 255, 140))
        g.text(surf, "Partis %d/%d" % (self.angry, self.MAX_ANGRY), g.font_s, 134, 6, (255, 150, 150))
        surf.blit(g.art.beer, (W - 46, 3))
        g.text(surf, "x %d" % g.beers, g.font_s, W - 34, 5, (255, 240, 180))
        g.text(surf, "Bas plonger - Haut sortir - 1-4 sauce - ESPACE servir", g.font_s, 4, H - 13, (230, 230, 230))
        for p in self.pops:
            g.text(surf, p[0], g.font_m, int(p[1]), int(p[2]), p[4], center=True)


# ================================================================== NIVEAU 6 : LE CARNAVAL DE BINCHE
B_LANES = [152, 177, 202]   # hauteur des roues sur les 3 bandes (du fond vers l'avant)
B_HERO = 96                 # position du heros a l'ecran


def draw_orange(surf, x, y, r=4, rot=0.0):
    pygame.draw.circle(surf, (150, 70, 5), (int(x), int(y)), r + 1)
    pygame.draw.circle(surf, (245, 140, 20), (int(x), int(y)), r)
    surf.fill((255, 200, 110), (int(x + math.cos(rot) * 2) - 1, int(y + math.sin(rot) * 2) - 1, 2, 2))


def draw_gille(surf, x, feet, t, throwing):
    """Un Gille de Binche : grand chapeau en plumes d'autruche, costume de lin, sabots, panier d'oranges."""
    step = int(math.sin(t * 0.15 + x * 0.01) * 2)  # il danse sur place
    k, lin = (45, 30, 25), (236, 220, 180)
    red, yel = (205, 35, 40), (245, 200, 50)
    for side in (-1, 1):  # sabots et jambes
        dy = step if side > 0 else -step
        lift = max(0, dy)
        pygame.draw.rect(surf, lin, (x + side * 4 - 2, feet - 15 - lift, 5, 12))
        pygame.draw.rect(surf, red, (x + side * 4 - 2, feet - 10 - lift, 5, 2))
        pygame.draw.rect(surf, (175, 120, 60), (x + side * 4 - 3, feet - 4 - lift, 8, 4))
    pygame.draw.rect(surf, k, (x - 10, feet - 36, 20, 23), border_radius=5)  # costume rembourre
    pygame.draw.rect(surf, lin, (x - 9, feet - 35, 18, 21), border_radius=5)
    for px, py, c in ((-6, -31, red), (2, -32, k), (-2, -26, yel), (5, -25, red), (-7, -24, k)):
        pygame.draw.rect(surf, c, (x + px, feet + py, 3, 4))
    pygame.draw.rect(surf, red, (x - 10, feet - 19, 20, 4))  # ceinture de grelots
    for gx in range(-8, 10, 4):
        surf.fill(yel, (x + gx, feet - 17, 2, 3))
    pygame.draw.ellipse(surf, (250, 250, 250), (x - 9, feet - 39, 18, 7))  # collerette en dentelle
    pygame.draw.circle(surf, SKIN, (x, feet - 43), 5)
    surf.fill((20, 20, 20), (x - 3, feet - 44, 1, 2))
    surf.fill((20, 20, 20), (x + 1, feet - 44, 1, 2))
    pygame.draw.rect(surf, (250, 250, 250), (x - 6, feet - 49, 12, 4))
    for i in range(7):  # les plumes
        a = (i - 3) * 0.3 + math.sin(t * 0.1 + i) * 0.05
        ex, ey = x + math.sin(a) * 17, feet - 49 - math.cos(a) * 17
        pygame.draw.line(surf, (225, 225, 232), (x, feet - 49), (ex, ey), 4)
        pygame.draw.circle(surf, (252, 252, 252), (int(ex), int(ey)), 4)
    pygame.draw.ellipse(surf, (150, 100, 50), (x - 15, feet - 28, 10, 8))  # panier
    for ox in (-13, -10, -7):
        pygame.draw.circle(surf, (245, 140, 20), (x + ox, feet - 28), 2)
    hand = (x + 13, feet - 44) if throwing else (x + 12, feet - 24)
    pygame.draw.line(surf, lin, (x + 8, feet - 32), hand, 4)
    pygame.draw.circle(surf, SKIN, hand, 2)
    if not throwing:
        draw_orange(surf, hand[0] + 2, hand[1] - 2, 2)


class BincheStage:
    name = "Niveau 6 - Le carnaval de Binche"
    tips = ["À la sortie de la friterie, te voilà en plein carnaval !",
            "Les Gilles lancent leurs oranges : esquive-les à vélo.",
            "Haut / Bas : changer de bande    Espace : sauter"]
    LENGTH = 8200

    def __init__(self, game):
        self.g = game
        self.t = 0
        self.dist = 0.0
        self.speed = 2.6
        self.lane = 1
        self.ly = 1.0
        self.jump_h = self.jump_v = 0.0
        self.hearts = 3
        self.inv = 0
        self.over = 0
        self.wheel = 0.0
        self.rnd = random.Random(21)
        self.oranges, self.items, self.parts, self.pops = [], [], [], []
        self.next_throw = 110
        self.next_item = 420.0
        self.gilles = [{"x": 150.0 + i * 74, "throw": 0} for i in range(8)]
        self.far, self.near = self._make_bg()
        self.confetti = [(random.randint(0, W), random.randint(0, H), random.choice(
            [(240, 80, 80), (250, 210, 60), (90, 190, 240), (120, 220, 120), (245, 245, 245)])) for _ in range(45)]

    def _make_bg(self):
        rnd = random.Random(6)
        LW = 640
        far = pygame.Surface((LW, 124))
        for y in range(124):
            k = y / 124.0
            pygame.draw.line(far, (int(150 + 60 * k), int(185 + 35 * k), int(225 + 10 * k)), (0, y), (LW, y))
        x = 0
        bricks = [(150, 72, 52), (132, 62, 46), (165, 92, 62), (120, 70, 55), (145, 100, 75)]
        while x < LW:  # maisons ouvrieres en briques, comme dans le reste de Charleroi
            w = min(rnd.choice([32, 40, 48]), LW - x)
            h = rnd.randint(44, 62)
            bc = rnd.choice(bricks)
            top = 124 - h
            pygame.draw.rect(far, bc, (x, top, w, h))
            dk = (bc[0] - 25, bc[1] - 18, bc[2] - 14)
            for yy in range(top + 3, 124, 3):  # les rangs de briques
                pygame.draw.line(far, dk, (x, yy), (x + w - 1, yy))
            pygame.draw.line(far, (40, 30, 30), (x, top), (x, 124))
            pygame.draw.polygon(far, (72, 78, 92), [(x - 1, top), (x + 4, top - 12), (x + w - 4, top - 12), (x + w, top)])
            pygame.draw.line(far, (110, 116, 130), (x + 4, top - 12), (x + w - 4, top - 12))
            pygame.draw.rect(far, (100, 60, 50), (x + w - 12, top - 18, 5, 8))  # cheminee
            for f in range(max(1, (h - 22) // 18)):
                wy = top + 6 + f * 18
                for wx in range(x + 5, x + w - 9, 13):
                    lit = rnd.random() < 0.25
                    pygame.draw.rect(far, (225, 222, 210), (wx, wy, 9, 11))
                    pygame.draw.rect(far, (230, 200, 110) if lit else (52, 62, 78), (wx + 1, wy + 1, 7, 9))
                    pygame.draw.line(far, (225, 222, 210), (wx + 4, wy + 1), (wx + 4, wy + 9))
            x += w
        bx = 250  # l'hotel de ville et son beffroi a bulbe
        pygame.draw.rect(far, (186, 176, 156), (bx - 36, 50, 72, 74))
        for wx in range(bx - 30, bx + 28, 14):
            pygame.draw.rect(far, (70, 80, 100), (wx, 60, 7, 14))
            pygame.draw.rect(far, (70, 80, 100), (wx, 84, 7, 14))
        pygame.draw.rect(far, (200, 190, 170), (bx - 9, 22, 18, 30))
        pygame.draw.circle(far, (245, 240, 220), (bx, 34), 6)
        pygame.draw.line(far, (40, 40, 40), (bx, 34), (bx, 30))
        pygame.draw.line(far, (40, 40, 40), (bx, 34), (bx + 3, 34))
        pygame.draw.ellipse(far, (70, 78, 92), (bx - 11, 9, 22, 16))
        pygame.draw.line(far, (70, 78, 92), (bx, 10), (bx, 1), 2)
        near = pygame.Surface((LW, 70), pygame.SRCALPHA)  # la foule derriere les Gilles
        for x in range(0, LW, 9):
            y = 24 + rnd.randint(0, 8)
            c = rnd.choice([(60, 80, 130), (150, 50, 60), (70, 110, 80), (90, 80, 100), (180, 140, 60)])
            pygame.draw.rect(near, c, (x, y + 6, 10, 46), border_radius=3)
            pygame.draw.circle(near, rnd.choice([SKIN, (205, 160, 120), (150, 105, 75)]), (x + 5, y + 3), 4)
            pygame.draw.rect(near, rnd.choice([HAIR, (40, 35, 35), (200, 170, 90), c]), (x + 1, y - 2, 8, 3))
        return far, near

    # -------------------------------------------------- logique
    def throw(self):
        """Une volee : une ou deux oranges, jamais sur les trois bandes a la fois."""
        ready = [gi for gi in self.gilles if 150 < gi["x"] < W - 10 and not gi["throw"]]
        if not ready:
            return
        prog = self.dist / self.LENGTH
        lanes = [0, 1, 2]
        self.rnd.shuffle(lanes)
        if self.rnd.random() < 0.4 and self.lane in lanes:  # souvent, on vise le heros
            lanes.remove(self.lane)
            lanes.insert(0, self.lane)
        self.rnd.shuffle(ready)
        n = 2 if self.rnd.random() < 0.12 + 0.3 * prog else 1
        for gi, lane in zip(ready[:n], lanes):
            gi["throw"] = 26
            self.oranges.append({"lane": lane, "u": 0.0, "sx": gi["x"] + 13, "x": gi["x"] + 13,
                                 "tx": B_HERO + self.rnd.randint(4, 90), "h": 0.0, "age": 0, "done": False})
        self.g.audio.play("swing")

    def hit(self):
        if self.inv:
            return
        self.hearts -= 1
        self.inv = 95
        self.g.audio.play("splash")
        y = B_LANES[0] + (B_LANES[2] - B_LANES[0]) * self.ly / 2.0
        self.pops.append(["SPLASH !", B_HERO, y - 44, 45, (255, 190, 80)])
        for _ in range(18):
            self.parts.append([B_HERO, y - 18, random.uniform(-2.5, 2.5), random.uniform(-3.5, -0.5), 28, (250, 160, 40)])
        if self.hearts <= 0:
            self.over = 100
            self.g.audio.play("die")

    def update(self, inp):
        self.t += 1
        for p in self.parts:
            p[0] += p[2]
            p[1] += p[3]
            p[3] += 0.2
            p[4] -= 1
        self.parts = [p for p in self.parts if p[4] > 0]
        for p in self.pops:
            p[2] -= 0.5
            p[3] -= 1
        self.pops = [p for p in self.pops if p[3] > 0]
        if self.over:
            self.over -= 1
            return "dead" if self.over == 0 else None
        if self.jump_h == 0:
            if inp.up_pressed:
                self.lane = max(0, self.lane - 1)
            if inp.down_pressed:
                self.lane = min(2, self.lane + 1)
            if inp.space_pressed:
                self.jump_v = 4.6
                self.g.audio.play("jump")
        self.ly += clamp(self.lane - self.ly, -0.13, 0.13)
        if self.jump_h > 0 or self.jump_v > 0:
            self.jump_h += self.jump_v
            self.jump_v -= 0.27
            if self.jump_h <= 0:
                self.jump_h = self.jump_v = 0.0
        if inp.attack_pressed:
            self.g.audio.play("bell")
        if self.inv:
            self.inv -= 1
        prog = self.dist / self.LENGTH
        self.speed = 2.5 + 0.9 * prog
        self.dist += self.speed
        self.wheel += self.speed * 0.25
        for gi in self.gilles:
            gi["x"] -= self.speed
            if gi["throw"]:
                gi["throw"] -= 1
            if gi["x"] < -30:
                gi["x"] += 8 * 74
        self.next_throw -= 1
        if self.next_throw <= 0 and self.dist < self.LENGTH - 350:
            self.throw()
            self.next_throw = self.rnd.randint(56, 90) * (1 - 0.25 * prog)
        for o in self.oranges:
            if o["u"] < 1.0:  # en vol
                o["u"] = min(1.0, o["u"] + 1 / 60.0)
                o["x"] = o["sx"] + (o["tx"] - o["sx"]) * o["u"]
                o["h"] = math.sin(math.pi * o["u"]) * 40 + (1 - o["u"]) * 38
            else:  # elle rebondit et roule sur la place
                o["age"] += 1
                o["x"] -= self.speed + 0.5
                o["h"] = abs(math.sin(o["age"] * 0.16)) * max(0.0, 10 - o["age"] * 0.12)
            if (not o["done"] and o["u"] > 0.9 and abs(o["x"] - B_HERO) < 11 and abs(self.ly - o["lane"]) < 0.45
                    and abs(self.jump_h - o["h"]) < (14 if o["u"] < 1 else 8)):
                o["done"] = True
                self.hit()
        self.oranges = [o for o in self.oranges if o["x"] > -12 and not o["done"]]
        while self.next_item < self.dist + W and self.next_item < self.LENGTH - 200:
            self.items.append({"kind": "drum" if self.rnd.random() < 0.35 else "beer",
                               "lane": self.rnd.randrange(3), "at": self.next_item + 60})
            self.next_item += self.rnd.randint(150, 260)
        for it in self.items:
            x = it["at"] - self.dist
            if abs(x - B_HERO) < 13 and abs(self.ly - it["lane"]) < 0.45 and not it.get("done"):
                if it["kind"] == "beer":
                    it["done"] = True
                    self.g.add_beer(1)
                elif self.jump_h < 13:
                    it["done"] = True
                    self.hit()
        self.items = [it for it in self.items if it["at"] - self.dist > -30 and not it.get("done")]
        if self.dist >= self.LENGTH:
            self.g.audio.play("crowd")
            return "clear"
        return None

    # -------------------------------------------------- dessin
    def draw(self, surf):
        g = self.g
        off = -int(self.dist * 0.25) % 640
        surf.blit(self.far, (off - 640, 0))
        surf.blit(self.far, (off, 0))
        for k in range(-1, 5):  # guirlandes de fanions
            x0 = k * 96 - int(self.dist * 0.25) % 96
            for i in range(9):
                fx, fy = x0 + i * 11, 30 + math.sin(math.pi * i / 8.0) * 9
                col = ((20, 20, 20), (250, 210, 20), (225, 30, 40))[i % 3]
                pygame.draw.polygon(surf, col, [(fx, fy), (fx + 8, fy), (fx + 4, fy + 8)])
        off = -int(self.dist * 0.7) % 640
        surf.blit(self.near, (off - 640, 66))
        surf.blit(self.near, (off, 66))
        pygame.draw.rect(surf, (150, 146, 142), (0, 118, W, 14))  # trottoir des Gilles
        pygame.draw.rect(surf, (200, 198, 192), (0, 130, W, 3))
        for i in range(3):  # les trois bandes de paves
            y0 = 133 + i * 25
            base = 118 + i * 9
            surf.fill((base, base - 4, base - 8), (0, y0, W, 34))
            shift = int(self.dist) % 16
            for r in range(3):
                for x in range(-16, W + 16, 16):
                    pygame.draw.rect(surf, (base - 18, base - 22, base - 24),
                                     (x - shift + (r % 2) * 8, y0 + r * 8, 15, 7), 1)
            if i:
                for x in range(-24, W + 24, 24):
                    surf.fill((235, 225, 190), (x - int(self.dist) % 24, y0 - 1, 12, 2))
        for gi in self.gilles:
            if -30 < gi["x"] < W + 30:
                draw_gille(surf, int(gi["x"]), 130, self.t, gi["throw"] > 0)
        endx = self.LENGTH - self.dist + B_HERO  # l'entree de la foire
        if endx < W + 60:
            ex = int(endx)
            for px in (ex - 4, ex + 64):
                pygame.draw.rect(surf, (200, 40, 50), (px, 58, 6, 76))
            pygame.draw.rect(surf, (40, 40, 110), (ex - 10, 48, 86, 20), border_radius=4)
            for i in range(9):
                pygame.draw.circle(surf, (255, 230, 120) if (i + self.t // 10) % 2 else (200, 120, 40), (ex - 5 + i * 10, 48), 2)
            g.text(surf, "LA FOIRE", g.font_m, ex + 33, 59, (255, 230, 120), center=True)
        hero_y = B_LANES[0] + (B_LANES[2] - B_LANES[0]) * self.ly / 2.0
        hero_done = False
        for lane in range(3):
            y = B_LANES[lane]
            for it in self.items:
                if it["lane"] == lane:
                    x = int(it["at"] - self.dist)
                    if it["kind"] == "beer":
                        surf.blit(g.art.beer, (x - 5, y - 16 + int(math.sin(self.t * 0.1) * 2)))
                    else:  # un tambour abandonne
                        pygame.draw.rect(surf, (180, 40, 45), (x - 8, y - 12, 16, 11))
                        pygame.draw.rect(surf, (235, 200, 80), (x - 8, y - 12, 16, 2))
                        pygame.draw.rect(surf, (235, 200, 80), (x - 8, y - 3, 16, 2))
                        pygame.draw.ellipse(surf, (245, 240, 225), (x - 8, y - 15, 16, 6))
            for o in self.oranges:
                if o["lane"] != lane:
                    continue
                if o["u"] < 1.0:
                    r = 5 + int(5 * (1 - o["u"]))  # cible au sol : l'endroit ou elle va tomber
                    pygame.draw.ellipse(surf, (255, 120, 40), (o["tx"] - r - 3, y - 5, 2 * r + 6, 8), 1)
                pygame.draw.ellipse(surf, (70, 66, 62), (o["x"] - 4, y - 3, 8, 4))
                draw_orange(surf, o["x"], y - 5 - o["h"], 4, self.t * 0.3)
            if not hero_done and self.ly <= lane + 0.5:
                self.draw_hero(surf, hero_y)
                hero_done = True
        if not hero_done:
            self.draw_hero(surf, hero_y)
        for i, (x, y, c) in enumerate(self.confetti):
            surf.fill(c, (int(x - self.dist * 0.6 + math.sin(self.t * 0.05 + i) * 4) % W, int(y + self.t * 0.7) % H, 2, 2))
        for p in self.parts:
            surf.fill(p[5], (int(p[0]), int(p[1]), 2, 2))
        for p in self.pops:
            g.text(surf, p[0], g.font_m, int(p[1]), int(p[2]), p[4], center=True)
        surf.blit(g.art.beer, (5, 4))
        g.text(surf, "x %d" % g.beers, g.font_m, 18, 4, (255, 240, 180))
        for i in range(3):
            surf.blit(g.art.heart if i < self.hearts else g.art.heart_empty, (66 + i * 9, 7))
        g.text(surf, "VIES %d" % g.lives, g.font_s, 98, 6, (255, 255, 255))
        pygame.draw.rect(surf, (20, 20, 25), (146, 8, 50, 5))
        pygame.draw.rect(surf, (250, 160, 50), (147, 9, int(48 * min(1, self.dist / self.LENGTH)), 3))
        g.text(surf, "Carnaval de Binche", g.font_s, W - 4 - g.font_s.size("Carnaval de Binche")[0], 6, (255, 255, 255))

    def draw_hero(self, surf, y):
        y = int(y)
        pygame.draw.ellipse(surf, (70, 66, 62), (B_HERO - 12, y - 3, 24, 5))
        if self.inv and (self.inv // 4) % 2:
            return
        by = y - 15 - int(self.jump_h)
        draw_rider_on_bike(surf, B_HERO - 12, by, self.wheel, self.g.art.torso)
        draw_mullet(surf, B_HERO - 6, by - 11, -1, self.t, self.speed)


# ================================================================== NIVEAU 7 : LA FOIRE (la course aux balles)
def draw_supporter(surf, x, y, t):
    """Le supporter du Sporting, maillot zebre et echarpe, en equilibre sur un ballon geant."""
    wh, bk = (245, 245, 245), (22, 22, 24)
    c = (x, y - 9)
    pygame.draw.circle(surf, bk, c, 10)
    pygame.draw.circle(surf, wh, c, 9)
    for k in range(5):  # le ballon roule
        a = t * 0.08 + k * 2 * math.pi / 5
        pygame.draw.circle(surf, bk, (int(c[0] + math.cos(a) * 6), int(c[1] + math.sin(a) * 6)), 2)
    pygame.draw.circle(surf, bk, c, 2)
    run = math.sin(t * 0.3) * 4
    for d in (run, -run):
        pygame.draw.line(surf, (40, 50, 85), (x, y - 27), (x + d, y - 19), 3)
        surf.fill((200, 40, 45), (int(x + d) - 1, y - 20, 4, 2))
    for k in range(5):  # maillot zebre
        surf.fill(bk if k % 2 else wh, (x - 5 + k * 2, y - 37, 2, 11))
    pygame.draw.rect(surf, bk, (x - 6, y - 38, 12, 13), 1, border_radius=2)
    up = int(math.sin(t * 0.2) * 3)
    for side in (-1, 1):  # les bras en l'air, avec l'echarpe tendue
        pygame.draw.line(surf, SKIN, (x + side * 5, y - 35), (x + side * 10, y - 45 + up), 2)
    for k in range(10):
        surf.fill(bk if k % 2 else wh, (x - 10 + k * 2, y - 49 + up, 2, 3))
    pygame.draw.circle(surf, SKIN, (x, y - 41), 4)
    surf.fill((110, 62, 30), (x - 4, y - 45, 8, 3))
    surf.fill((20, 20, 20), (x + 1, y - 42, 1, 2))
    surf.fill((150, 40, 40), (x + 1, y - 39, 3, 1))


def draw_monkey(surf, x, y, t):
    """Babouche, petit singe gris a salopette bleue, sur sa banane a roulettes."""
    # la banane : croissant effile, dessous ombre, arete claire, queue et bout bruns
    up, mid, low = [], [], []
    for k in range(13):
        u = k / 6.0 - 1.0
        bx, cy = x + u * 19, y - 5 - u * u * 12
        th = 4.6 * (1 - abs(u) ** 3) + 1.0
        up.append((bx, cy - th))
        mid.append((bx, cy + th * 0.25))
        low.append((bx, cy + th * 0.8))
    pygame.draw.polygon(surf, (252, 218, 62), up + low[::-1])
    pygame.draw.polygon(surf, (222, 170, 32), mid + low[::-1])
    pygame.draw.lines(surf, (255, 243, 160), False, [(a, b + 2) for a, b in up[3:10]], 1)
    pygame.draw.polygon(surf, (120, 84, 18), up + low[::-1], 1)
    pygame.draw.line(surf, (120, 130, 45), up[0], (x - 21, y - 22), 3)
    surf.fill((85, 58, 25), (x - 23, y - 24, 4, 2))
    pygame.draw.circle(surf, (85, 58, 25), (int(up[-1][0]), int(up[-1][1]) + 1), 2)
    for sx, sy in ((-12, -10), (9, -6), (13, -10)):
        surf.fill((150, 105, 30), (x + sx, y + sy, 2, 1))
    for wx in (-8, 8):
        pygame.draw.circle(surf, (40, 40, 45), (x + wx, y - 3), 3)
        surf.fill((200, 200, 200), (x + wx + int(math.cos(t * 0.3) * 2), y - 3 + int(math.sin(t * 0.3) * 2), 1, 1))
    frame = make_monkey(int(round(math.sin(t * 0.2) * 1.5)))
    surf.blit(frame, (x - 17, y - 39))


_MONKEY = {}


def make_monkey(wave):
    """Babouche (24x32) : singe brun assis, grandes oreilles, masque clair, longue queue en spirale, il fait coucou."""
    if wave in _MONKEY:
        return _MONKEY[wave]
    big = pygame.Surface((30, 34), pygame.SRCALPHA)
    s = pygame.Surface((24, 32), pygame.SRCALPHA)
    dk, fur, lt, face = (40, 22, 12), (126, 72, 36), (160, 98, 52), (236, 196, 150)
    # la longue queue qui sort a gauche et s'enroule en spirale
    tail = [(8, 27), (4, 27), (2, 24), (2, 20), (4, 17), (7, 17), (8, 20), (6, 21)]
    pygame.draw.lines(big, dk, False, tail, 3)
    pygame.draw.lines(big, fur, False, tail, 1)
    # le corps assis, ventre clair
    pygame.draw.ellipse(s, dk, (5, 14, 14, 15))
    pygame.draw.ellipse(s, fur, (6, 15, 12, 13))
    pygame.draw.ellipse(s, face, (9, 18, 6, 9))
    # les jambes qui pendent sur la banane, pieds clairs
    for fx in (7, 15):
        pygame.draw.ellipse(s, dk, (fx - 3, 25, 6, 6))
        pygame.draw.ellipse(s, fur, (fx - 2, 26, 4, 4))
        s.fill(face, (fx - 2, 29, 4, 2))
    # le bras gauche pose sur la banane, le droit qui fait coucou
    pygame.draw.line(s, dk, (7, 17), (3, 25), 3)
    s.fill(face, (2, 24, 3, 2))
    hand = (23, 1 + wave)
    pygame.draw.line(s, dk, (17, 17), hand, 3)
    pygame.draw.line(s, fur, (17, 17), hand, 1)
    pygame.draw.circle(s, dk, hand, 2)
    s.fill(face, (hand[0] - 1, hand[1] - 1, 2, 2))
    # la tete : grandes oreilles rondes, masque en coeur, museau
    for ex in (3, 21):
        pygame.draw.circle(s, dk, (ex, 8), 4)
        pygame.draw.circle(s, face, (ex, 8), 2)
    pygame.draw.circle(s, dk, (12, 8), 8)
    pygame.draw.circle(s, fur, (12, 8), 7)
    s.fill(lt, (8, 2, 5, 1))
    s.fill(dk, (11, 0, 2, 2))  # la petite houppe
    for ex in (10, 14):
        pygame.draw.circle(s, face, (ex, 7), 3)
    pygame.draw.ellipse(s, face, (6, 8, 12, 7))
    for ex in (9, 14):  # les yeux ronds
        s.fill(dk, (ex, 5, 2, 3))
        s.fill((255, 255, 255), (ex, 5, 1, 1))
    s.fill(dk, (11, 9, 1, 1))  # narines
    s.fill(dk, (13, 9, 1, 1))
    for mx, my in ((9, 11), (10, 12), (11, 12), (12, 12), (13, 12), (14, 11)):  # grand sourire
        s.fill(dk, (mx, my, 1, 1))
    s.fill((200, 80, 80), (11, 13, 2, 1))
    big.blit(s, (5, 2))
    _MONKEY[wave] = big
    return big


def draw_kiwi(surf, x, y, t):
    """Le danseur a la casquette jaune et au pantalon leopard, debout sur sa chaine hi-fi a roulettes."""
    for wx in (-11, 11):
        pygame.draw.circle(surf, (40, 40, 45), (x + wx, y - 2), 2)
    pygame.draw.rect(surf, (45, 47, 55), (x - 16, y - 16, 32, 13), border_radius=2)  # la chaine hi-fi
    pygame.draw.rect(surf, (120, 124, 135), (x - 16, y - 16, 32, 13), 1, border_radius=2)
    beat = (t // 8) % 2
    for wx in (-10, 10):
        pygame.draw.circle(surf, (20, 20, 24), (x + wx, y - 9), 5)
        pygame.draw.circle(surf, (170, 172, 182), (x + wx, y - 9), 2 + beat)
    for k in range(4):  # egaliseur
        h = 2 + int(abs(math.sin(t * 0.2 + k * 1.3)) * 5)
        surf.fill((90, 230, 120), (x - 4 + k * 2, y - 5 - h, 1, h))
    sway = int(math.sin(t * 0.18) * 2)
    hip = (x + sway, y - 25)
    for side in (-1, 1):  # pantalon leopard
        foot = (x + side * 4, y - 17)
        pygame.draw.line(surf, (222, 170, 85), hip, foot, 4)
        for u in (0.15, 0.5, 0.85):
            surf.fill((70, 42, 20), (int(hip[0] + (foot[0] - hip[0]) * u) + (1 if u == 0.5 else -1),
                                     int(hip[1] + (foot[1] - hip[1]) * u), 1, 1))
    pygame.draw.rect(surf, (60, 125, 215), (x - 4 + sway, y - 34, 8, 9), border_radius=1)
    up = (t // 16) % 2
    pygame.draw.line(surf, (60, 125, 215), (x + 3 + sway, y - 32), (x + 10, y - (40 if up else 27)), 2)
    pygame.draw.line(surf, (60, 125, 215), (x - 4 + sway, y - 32), (x - 10, y - (27 if up else 40)), 2)
    pygame.draw.circle(surf, SKIN, (x + sway, y - 37), 4)
    surf.fill((20, 20, 20), (x + 2 + sway, y - 38, 1, 2))
    pygame.draw.rect(surf, (250, 215, 40), (x - 4 + sway, y - 43, 8, 4), border_radius=2)  # casquette
    surf.fill((225, 180, 20), (x + 3 + sway, y - 40, 5, 1))


def draw_belgian_flag(surf, x, y, t, pole=14, w=3, h=7):
    """Petit drapeau belge au bout d'un manche (x, y = bas du manche)."""
    pygame.draw.line(surf, (205, 190, 160), (x, y), (x, y - pole))
    for k, c in enumerate(((20, 20, 20), (250, 212, 30), (225, 35, 45))):
        wave = int(round(math.sin(t * 0.2 + x * 0.7 + k * 0.9) * 0.4 * (k + 1)))
        surf.fill(c, (x + 1 + k * w, y - pole + wave, w, h))


PAL_GILLE = {"W": (252, 252, 252), "g": (196, 200, 214), "w": (240, 240, 244), "l": (205, 208, 220), "s": SKIN,
             "e": (25, 20, 20), "r": (200, 70, 60), "c": (238, 222, 182), "d": (206, 184, 138), "R": (208, 34, 40),
             "Y": (248, 204, 50), "k": (28, 24, 26), "G": (255, 226, 110), "o": (190, 140, 30)}
GILLE = [  # buste de Gille : plumes d'autruche, bonnet, collerette, grelot, costume a motifs, ceinture
    ".....WWW.WWW.WWW.....",
    "...WWWgWWWgWWWgWWW...",
    "..WWWgWWWgWgWWWgWWW..",
    ".WWWgWWWgWWWgWWWgWWW.",
    "WWWgWWWgWWWWWgWWWgWWW",
    "WWgWWWgWWWgWWWgWWWgWW",
    "WgW.WWgWWWgWWWgWW.WgW",
    "WW...WWgWWgWWgWW...WW",
    ".W....WWgWgWgWW....W.",
    ".......RYRYRYR.......",
    ".......wwwwwww.......",
    ".......wsssssw.......",
    ".......wsesesw.......",
    ".......wsssssw.......",
    "........wsrsw........",
    "....wwwwwwwwwwwww....",
    "...wlwlwlwlwlwlwlw...",
    "..ccwwwwwwwwwwwwwcc..",
    ".dcRcccYccGcYcccRccd.",
    ".cRRRckkcGGGckkRRRcc.",
    ".dcRccckccoccckcRccd.",
    ".cYcccRccccccRcccYcc.",
    ".dcckRRRccccRRRkcccd.",
    ".cccccRccYcYcRcccccc.",
    ".RYRYRYRYRYRYRYRYRYR.",
    ".cccdcccccccccccdccc.",
]


def draw_fan_zone(surf, t, art, pigeons):
    """Le public de la foire : Gilles, supporters et pigeons, un drapeau belge chacun."""
    base = surf.get_height()
    gille = sprite(GILLE, PAL_GILLE, 21)
    x, i = 3, 0
    while x < W - 8:
        kind = "GSPGS"[i % 5]
        y = base - 3 - int(abs(math.sin(t * math.pi / 16 + i * 1.7)) * 2)  # ils sautillent
        if kind == "G":
            surf.blit(gille, (x, y - 23))
            draw_belgian_flag(surf, x + 22, y + 1, t + i * 5, 19, 2, 5)
            pygame.draw.circle(surf, SKIN, (x + 21, y - 4), 1)
            x += 31
        elif kind == "S":  # un supporter zebre
            cx = x + 5
            draw_belgian_flag(surf, cx + 6, y - 2, t + i * 5, 17, 2, 5)
            for k in range(5):
                surf.fill((22, 22, 24) if k % 2 else (245, 245, 245), (cx - 5 + k * 2, y - 7, 2, 11))
            pygame.draw.line(surf, SKIN, (cx + 4, y - 5), (cx + 6, y - 9), 2)
            pygame.draw.circle(surf, (SKIN, (205, 160, 120), (150, 105, 75))[i % 3], (cx, y - 11), 3)
            surf.fill(((110, 62, 30), (35, 30, 30), (215, 180, 90))[i % 3], (cx - 3, y - 15, 7, 3))
            surf.fill((20, 20, 20), (cx - 2, y - 11, 1, 1))
            surf.fill((20, 20, 20), (cx + 1, y - 11, 1, 1))
            x += 20
        else:  # un pigeon perche sur la barriere
            draw_belgian_flag(surf, x + 15, y - 2, t + i * 5, 14, 2, 5)
            surf.blit(pigeons[(int(t) // 12 + i) % 2], (x, y - 10))
            x += 24
        i += 1


class DerbyStage:
    # les presentations, une par une, avant le compte a rebours
    TALK = [(0, ["On va skèter l'baraque !"]),
            (1, ["Mes couilles, té !"]),
            (2, ["Dans la noix de coco,", "il y a un cadeau pour toi !"]),
            (3, ["Kiwi ! Kiwi !"])]
    TALK_TIME = 165
    name = "Niveau 7 - La foire"
    tips = ["Dernière étape : la course aux balles de la foire !",
            "ESPACE 3 fois : direction, hauteur, puissance.",
            "Vise les trous : plus c'est loin, plus tu avances."]
    GOAL = 25
    # (position gauche/droite, profondeur, points)
    HOLES = [(0.0, 0.90, 5), (-0.32, 0.72, 3), (0.32, 0.72, 3), (-0.56, 0.52, 2), (0.0, 0.52, 2), (0.56, 0.52, 2),
             (-0.68, 0.30, 1), (-0.23, 0.30, 1), (0.23, 0.30, 1), (0.68, 0.30, 1)]
    ROWS = [52, 72, 92, 112]
    PERIOD = [116, 96, 84]  # duree d'un aller-retour de chaque jauge

    def __init__(self, game):
        self.g = game
        self.t = 0
        self.count = 3 * FPS
        self.step = 0
        self.gt = 0
        self.vals = [0.5, 0.5, 0.5]
        self.ball = None
        self.throws = 0
        self.pops = []
        self.say = None
        self.talk, self.talk_t = 0, 0  # scene de presentation : qui parle, depuis combien de temps
        self.result = None
        self.end_t = 0
        self.order = []
        self.racers = [
            {"name": "Toi", "pts": 0, "x": 0.0, "col": (235, 60, 60)},
            {"name": "Le supporter", "pts": 0, "x": 0.0, "col": (235, 235, 235), "say": "Mes couilles, té !"},
            {"name": "Babouche", "pts": 0, "x": 0.0, "col": (250, 215, 80), "say": "Un cadeau pour toi !"},
            {"name": "Kiwi", "pts": 0, "x": 0.0, "col": (150, 230, 110), "say": "Kiwi ! Kiwi !"}]
        for r in self.racers[1:]:
            r["next"] = random.randint(150, 260)
        self.bg = self._make_bg()
        self.fans = []  # le public, anime en 8 images preparees d'avance
        for k in range(8):
            f = pygame.Surface((W, 28), pygame.SRCALPHA)
            draw_fan_zone(f, k * 4, game.art, game.art.pigeon)
            self.fans.append(f)

    @staticmethod
    def board(u, v):
        """Planche de jeu en perspective : u = gauche/droite (-1..1), v = profondeur (0..1)."""
        return 134 + u * (116 - 42 * v), 210 - 84 * v

    def _make_bg(self):
        s = pygame.Surface((W, H))
        for y in range(H):
            k = y / float(H)
            pygame.draw.line(s, (int(24 + 30 * k), int(20 + 12 * k), int(58 + 20 * k)), (0, y), (W, y))
        for x in range(0, W, 16):  # auvent raye du stand
            pygame.draw.rect(s, (205, 40, 50) if (x // 16) % 2 else (245, 240, 230), (x, 0, 16, 5))
            pygame.draw.circle(s, (205, 40, 50) if (x // 16) % 2 else (245, 240, 230), (x + 8, 4), 6)
        for i, y in enumerate(self.ROWS):  # les quatre pistes
            pygame.draw.rect(s, (52, 105, 70) if i % 2 else (60, 120, 80), (0, y - 17, W, 20))
            pygame.draw.line(s, (225, 215, 170), (0, y + 2), (W, y + 2))
        for j in range(20):
            for i in range(2):
                s.fill((20, 20, 20) if (i + j) % 2 else (245, 245, 245), (354 + i * 4, 35 + j * 4, 4, 4))
        s.fill((42, 28, 44), (0, 116, W, H - 116))
        pts = [self.board(-1, 1), self.board(1, 1), self.board(1, 0), self.board(-1, 0)]
        pygame.draw.polygon(s, (90, 52, 26), [(pts[0][0] - 5, pts[0][1] - 5), (pts[1][0] + 5, pts[1][1] - 5),
                                              (pts[2][0] + 5, H), (pts[3][0] - 5, H)])
        pygame.draw.polygon(s, (196, 140, 78), pts)
        for k in range(1, 8):
            pygame.draw.line(s, (176, 122, 64), self.board(-1 + k * 0.25, 0), self.board(-1 + k * 0.25, 1))
        cols = {1: (90, 170, 230), 2: (110, 200, 110), 3: (245, 200, 60), 5: (235, 70, 70)}
        for u, v, p in self.HOLES:
            x, y = self.board(u, v)
            r = 11 - 3 * v
            pygame.draw.ellipse(s, cols[p], (x - r - 3, y - r * 0.6 - 2, 2 * r + 6, r * 1.2 + 4))
            pygame.draw.ellipse(s, (25, 16, 14), (x - r, y - r * 0.6, 2 * r, r * 1.2))
            self.g.text(s, str(p), self.g.font_s, int(x), int(y), (255, 255, 255), center=True, shadow=False)
        return s

    def racer_x(self, i):
        """Position a l'ecran : depart en quinconce pour bien voir tout le monde, arrivee alignee."""
        px = self.racers[i]["x"]
        x = 40 + px * 310 + (0 if i % 2 else 34) * (1 - px)
        if self.talk < len(self.TALK) and self.TALK[self.talk][0] == i:  # celui qui parle s'avance
            k = clamp(min(self.talk_t, self.TALK_TIME - self.talk_t) / 18.0, 0, 1)
            x += (114 - x) * k
        return int(x)

    def draw_talk(self, surf):
        """Grande bulle du personnage qui se presente."""
        i, lines = self.TALK[self.talk]
        g = self.g
        imgs = [g.font_m.render(ln, False, (25, 25, 30)) for ln in lines]
        bw = max(im.get_width() for im in imgs) + 20
        bh = 16 * len(imgs) + 12
        x, y = self.racer_x(i), self.ROWS[i] - (34 if i == 1 else 24)
        if self.talk_t < 14 or self.talk_t > self.TALK_TIME - 14:
            return
        box = pygame.Rect(146, int(clamp(y - bh // 2, 34, 110 - bh)), bw, bh)
        tail = [(box.left + 2, box.centery - 5), (x + 15, y), (box.left + 2, box.centery + 6)]
        pygame.draw.polygon(surf, (25, 25, 30), tail, 4)
        pygame.draw.rect(surf, (25, 25, 30), box.inflate(4, 4), border_radius=9)
        pygame.draw.rect(surf, (252, 252, 247), box, border_radius=8)
        pygame.draw.polygon(surf, (252, 252, 247), tail)
        for k, im in enumerate(imgs):
            surf.blit(im, im.get_rect(midtop=(box.centerx, box.top + 7 + k * 16)))

    def gauge(self, i):
        """Valeur 0..1 de la jauge i, qui fait des allers-retours."""
        ph = (self.gt % self.PERIOD[i]) / float(self.PERIOD[i])
        return 2 * ph if ph < 0.5 else 2 - 2 * ph

    @staticmethod
    def landing(vals):
        """Ou tombe la balle (sans le hasard) : la hauteur ideale est au milieu de la jauge."""
        return (vals[0] * 2 - 1) * 0.9, vals[2] * (1 - 1.1 * abs(vals[1] - 0.5)) * 1.08

    def launch(self):
        u, v = self.landing(self.vals)
        u += random.gauss(0, 0.035)
        v += random.gauss(0, 0.022)
        pts, hole, msg = 0, None, "Raté !"
        if v > 1.0:
            msg = "Trop fort !"
        elif v < 0.16:
            msg = "Trop mou !"
        for hu, hv, p in self.HOLES:
            if abs(hu - u) < 0.135 and abs(hv - v) < 0.08:
                pts, hole = p, (hu, hv)
        if not pts and 0.3 < v <= 1.0 and random.random() < 0.35:  # elle roule... et tombe dans un petit trou
            near = min((h for h in self.HOLES if h[2] == 1), key=lambda h: abs(h[0] - u))
            pts, hole, msg = 1, near[:2], "Coup de bol ! +1"
        elif pts:
            msg = {1: "+1", 2: "Bien ! +2", 3: "Super ! +3", 5: "DANS LE MILLE ! +5"}[pts]
        self.ball = {"t": 0, "u": u, "v": min(v, 1.04), "pts": pts, "hole": hole, "msg": msg, "arc": 14 + 46 * self.vals[1]}
        self.throws += 1
        self.g.audio.play("swing")

    def advance(self, i, pts):
        r = self.racers[i]
        r["pts"] = min(self.GOAL, r["pts"] + pts)
        if r["pts"] >= self.GOAL and i not in self.order:
            self.order.append(i)

    def update(self, inp):
        g = self.g
        self.t += 1
        for p in self.pops:
            p[2] -= 0.4
            p[3] -= 1
        self.pops = [p for p in self.pops if p[3] > 0]
        if self.say:
            self.say[1] -= 1
            if self.say[1] <= 0:
                self.say = None
        for r in self.racers:
            r["x"] += clamp(r["pts"] / float(self.GOAL) - r["x"], 0, 0.004)
        if self.end_t:
            self.end_t -= 1
            if self.end_t == 0:
                return "clear" if self.result == 1 else "dead"
            return None
        if self.talk < len(self.TALK):  # chacun parle a son tour (ESPACE ou ENTREE pour passer)
            if self.talk_t == 0:
                g.audio.play("bell" if self.talk == 0 else "stomp")
            self.talk_t += 1
            if self.talk_t > self.TALK_TIME or (self.talk_t > 15 and (inp.space_pressed or inp.start_pressed)):
                self.talk += 1
                self.talk_t = 0
            return None
        if self.count > 0:
            if self.count % FPS == 0:
                g.audio.play("beep")
            self.count -= 1
            if self.count == 0:
                g.audio.play("go")
            return None
        for i in (1, 2, 3):  # les concurrents lancent aussi leurs balles
            r = self.racers[i]
            r["next"] -= 1
            if r["next"] <= 0:
                r["next"] = random.randint(200, 290)
                pts = random.choice([0, 0, 1, 1, 1, 1, 2, 3])
                self.advance(i, pts)
                if pts >= 2 and not self.say:
                    self.say = [i, 110, r["say"]]
        if self.ball:
            b = self.ball
            b["t"] += 1
            if b["t"] == 40:
                self.advance(0, b["pts"])
                g.audio.play("beer" if b["pts"] else "wrong")
                if b["pts"] == 5:
                    g.audio.play("crowd")
                self.pops.append([b["msg"], 134, 150, 55, (255, 230, 90) if b["pts"] else (255, 140, 120)])
            if b["t"] > 62:
                self.ball, self.step, self.gt = None, 0, 0
        else:
            self.gt += 1
            self.vals[self.step] = self.gauge(self.step)
            if inp.space_pressed:
                g.audio.play("key")
                self.step += 1
                self.gt = 0
                if self.step == 3:
                    self.launch()
        if self.order:
            self.result = 1 if self.order[0] == 0 else 2 + sum(
                1 for i in (1, 2, 3) if i != self.order[0] and self.racers[i]["pts"] > self.racers[0]["pts"])
            self.end_t = 190
            g.audio.play("crowd" if self.result == 1 else "hurt")
            if self.result == 1:
                g.add_beer(10)
        return None

    # -------------------------------------------------- dessin
    def draw(self, surf):
        g = self.g
        surf.blit(self.bg, (0, 0))
        for i in range(24):  # ampoules du stand
            on = (i + self.t // 12) % 2
            pygame.draw.circle(surf, (255, 235, 140) if on else (150, 100, 50), (8 + i * 16, 11), 1)
        party = self.result is not None  # a l'arrivee, tout le monde saute
        surf.blit(self.fans[(self.t // (3 if party else 6)) % 8], (0, 8 - (self.t // 5 % 2 if party else 0)))
        pygame.draw.rect(surf, (200, 198, 205), (0, 34, W, 2))  # la barriere
        for i, y in enumerate(self.ROWS):  # les drapeaux belges de l'arrivee
            for k in range(2):
                draw_belgian_flag(surf, 363 + k * 11, y + 1, self.t + i * 9 + k * 4, 16, 3, 7)
        for i, r in enumerate(self.racers):
            x, y = self.racer_x(i), self.ROWS[i]
            if self.talk < len(self.TALK) and self.TALK[self.talk][0] == i:  # celui qui parle sautille
                y -= int(abs(math.sin(self.talk_t * 0.2)) * 4)
            moving = self.t if r["pts"] / float(self.GOAL) - r["x"] > 0.002 else self.t // 4
            if i == 0:
                draw_rider_on_bike(surf, x - 12, y - 15, r["x"] * 90, g.art.torso)
                draw_mullet(surf, x - 6, y - 26, -1, self.t, 1.5)
            else:
                (draw_supporter, draw_monkey, draw_kiwi)[i - 1](surf, x, y, moving)
            g.text(surf, str(r["pts"]), g.font_s, 10, y - 8, r["col"], center=True)
        if self.talk < len(self.TALK):
            self.draw_talk(surf)
        elif self.say:
            i = self.say[0]
            txt = g.font_s.render(self.say[2], False, (25, 25, 30))
            x, y = self.racer_x(i), self.ROWS[i]
            bx = x + 24 if x + 34 + txt.get_width() < W else x - 30 - txt.get_width()
            bx = clamp(bx, 4, W - txt.get_width() - 12)
            box = txt.get_rect(midleft=(bx + 4, y - 20)).inflate(8, 4)
            pygame.draw.rect(surf, (250, 250, 245), box, border_radius=4)
            surf.blit(txt, (bx + 4, box.y + 2))
        # visee : une fleche montre la direction choisie
        if not self.ball:
            u = (self.vals[0] * 2 - 1) * 0.9
            if self.step < 3:
                pygame.draw.line(surf, (255, 255, 255), self.board(0, 0.0), self.board(u, 0.2 if self.step == 0 else 0.95), 1)
            draw_ball = (*self.board(0, 0.02), 6)
        else:
            b = self.ball
            k = min(1.0, b["t"] / 30.0)
            x, y = self.board(b["u"] * k, b["v"] * k)
            y -= math.sin(math.pi * k) * b["arc"]
            rad = 6 - 2 * b["v"] * k
            if b["t"] > 30:
                k2 = min(1.0, (b["t"] - 30) / 10.0)
                if b["hole"]:
                    hx, hy = self.board(*b["hole"])
                    x, y = x + (hx - x) * k2, y + (hy - y) * k2
                    rad *= 1 - 0.6 * k2 if b["t"] < 42 else 0
                else:
                    x, y = self.board(b["u"], b["v"] * (1 - min(1.0, (b["t"] - 30) / 30.0)))
            draw_ball = (x, y, rad)
        if draw_ball[2] >= 1:
            c = (int(draw_ball[0]), int(draw_ball[1]))
            pygame.draw.circle(surf, (110, 20, 25), c, int(draw_ball[2]) + 1)
            pygame.draw.circle(surf, (235, 60, 60), c, int(draw_ball[2]))
        # les trois jauges
        for i, label in enumerate(("Direction", "Hauteur", "Puissance")):
            x, y, w = 266, 134 + i * 27, 108
            active = i == self.step and not self.ball and self.count == 0
            g.text(surf, label, g.font_s, x, y - 13, (255, 230, 120) if active else (200, 195, 210))
            pygame.draw.rect(surf, (255, 230, 120) if active else (90, 85, 105), (x - 2, y - 2, w + 4, 12), 1)
            surf.fill((60, 55, 75), (x, y, w, 8))
            if i == 0:
                for hu, c in ((-0.32, (245, 200, 60)), (0.0, (235, 70, 70)), (0.32, (245, 200, 60))):
                    surf.fill(c, (x + int((hu / 0.9 + 1) / 2 * w) - 4, y, 8, 8))
            elif i == 1:
                surf.fill((110, 200, 110), (x + w * 2 // 5, y, w // 5, 8))
            else:
                for _hu, hv, c in ((0, 0.30, (90, 170, 230)), (0, 0.52, (110, 200, 110)), (0, 0.72, (245, 200, 60)),
                                   (0, 0.90, (235, 70, 70))):
                    surf.fill(c, (x + int((hv - 0.06) / 1.08 * w), y, int(0.12 / 1.08 * w), 8))
            if self.ball or i < self.step or active:
                surf.fill((255, 255, 255), (x + int(self.vals[i] * w) - 1, y - 3, 3, 14))
        if self.count == 0 and not self.ball and not self.result and (self.t // 12) % 2:
            g.text(surf, "ESPACE !", g.font_m, 320, 208, (255, 255, 255), center=True)
        g.text(surf, "Premier à %d points" % self.GOAL, g.font_s, 4, 205, (255, 240, 180))
        if self.count > 0 and self.talk >= len(self.TALK):
            g.text(surf, str((self.count - 1) // FPS + 1), g.font_b, 134, 165, (255, 230, 80), center=True)
        for p in self.pops:
            g.text(surf, p[0], g.font_m, int(p[1]), int(p[2]), p[4], center=True)
        if self.result:
            msg = "1er ! Tu gagnes la course !" if self.result == 1 else "Tu finis %de... Réessaie !" % self.result
            g.text(surf, msg, g.font_m, W // 2, 76, (255, 230, 80) if self.result == 1 else (255, 130, 120), center=True)


# ================================================================== NIVEAU 8 : LA ROUTE DU CAFE
R_TOP, R_BOT = 134, 212      # bords de la route a l'ecran
R_SLOTS = [148, 166, 184, 202]  # les quatre hauteurs ou se trouvent trous et bieres
CAR_X = 92
CAR_WHEELS = (-28, 24)         # roue arriere, roue avant


def draw_old_car(surf, x, y, t, wheel, torso, bump=0.0, honk=False, wind=1.8):
    """Une vieille auto des annees 20 : haut noir, bas zebre, roues a rayons, velo sur le porte-bagages.
    (x, y) = milieu, au sol ; torso = le buste du heros, le meme que dans les autres niveaux."""
    bk, chrome = (24, 24, 28), (205, 205, 212)
    yb = y - int(bump) + int(math.sin(t * 0.5) * 0.8)  # la caisse tremble
    # le porte-velo et le velo rouge du heros
    pygame.draw.line(surf, (120, 120, 128), (x - 41, yb - 12), (x - 65, yb - 12), 2)
    pygame.draw.line(surf, (120, 120, 128), (x - 41, yb - 24), (x - 54, yb - 19), 2)
    draw_bike(surf, x - 67, yb - 28 - (1 if int(t) % 14 < 4 else 0), 0.4)
    pygame.draw.line(surf, (225, 190, 90), (x - 55, yb - 21), (x - 55, yb - 11), 2)  # la sangle
    # le fond des fenetres et les occupants, puis la carrosserie par-dessus
    pygame.draw.rect(surf, (96, 112, 130), (x - 40, yb - 44, 53, 19))
    px = x - 29
    for k in range(6):  # le passager : le supporter zebre
        surf.fill((22, 22, 24) if k % 2 else (245, 245, 245), (px - 6 + k * 2, yb - 31, 2, 7))
    pygame.draw.circle(surf, SKIN, (px, yb - 35), 4)
    surf.fill((110, 62, 30), (px - 4, yb - 40, 8, 3))
    surf.fill((20, 20, 20), (px + 1, yb - 36, 1, 2))
    surf.fill((150, 40, 40), (px + 1, yb - 33, 3, 2 if honk else 1))
    surf.blit(torso, (x - 7, yb - 42))  # le heros au volant
    pygame.draw.line(surf, bk, (x + 11, yb - 31), (x + 8, yb - 25), 2)  # volant
    # toit et montants noirs
    pygame.draw.rect(surf, bk, (x - 42, yb - 47, 59, 5), border_radius=2)
    pygame.draw.line(surf, (70, 70, 78), (x - 40, yb - 47), (x + 12, yb - 47))
    for mx, w in ((x - 42, 4), (x - 21, 3), (x + 12, 3)):
        pygame.draw.rect(surf, bk, (mx, yb - 44, w, 20))
    # bas de caisse et capot zebres, aux couleurs du Sporting
    for k in range(19):
        zx = x - 42 + k * 4
        zt = yb - 25 + (0 if zx < x + 12 else 1 + (zx - x - 12) // 14)  # le capot descend vers l'avant
        surf.fill((26, 26, 30) if k % 2 else (246, 246, 244), (zx, zt, min(4, x + 34 - zx), yb - 9 - zt))
    pygame.draw.line(surf, chrome, (x - 42, yb - 25), (x + 12, yb - 25))
    pygame.draw.line(surf, chrome, (x + 12, yb - 25), (x + 33, yb - 23))
    pygame.draw.rect(surf, (120, 120, 128), (x - 12, yb - 24, 24, 14), 1)  # porte et poignee
    surf.fill((225, 190, 90), (x - 9, yb - 18, 5, 2))
    pygame.draw.rect(surf, (90, 90, 98), (x - 42, yb - 11, 76, 2))
    pygame.draw.rect(surf, chrome, (x + 34, yb - 26, 3, 17))  # calandre
    pygame.draw.circle(surf, chrome, (x + 38, yb - 19), 4)
    pygame.draw.circle(surf, (255, 240, 170), (x + 39, yb - 19), 3)
    if honk:
        for k in range(3):
            pygame.draw.arc(surf, (255, 255, 255), (x + 38 + k * 5, yb - 28 - k * 2, 8, 14 + k * 4), -1.1, 1.1, 1)
    # ailes, marchepied, roues a rayons
    pygame.draw.rect(surf, bk, (x - 18, yb - 8, 32, 3))
    for wx in (x + CAR_WHEELS[0], x + CAR_WHEELS[1]):
        pygame.draw.circle(surf, bk, (wx, yb - 10), 12, 3, draw_top_left=True, draw_top_right=True)
        pygame.draw.circle(surf, bk, (wx, y - 8), 9)
        pygame.draw.circle(surf, (222, 200, 140), (wx, y - 8), 6, 1)
        for k in range(4):
            a = wheel + k * math.pi / 4
            dx, dy = math.cos(a) * 5, math.sin(a) * 5
            pygame.draw.line(surf, (222, 200, 140), (wx - dx, y - 8 - dy), (wx + dx, y - 8 + dy))
        pygame.draw.circle(surf, chrome, (wx, y - 8), 2)
    for k in range(7):  # l'echarpe du supporter sort par sa fenetre
        sx = x - 35 - k * 3
        surf.fill((22, 22, 24) if k % 2 else (245, 245, 245), (sx, int(yb - 32 + math.sin(t * 0.35 - k * 0.7) * k * 0.45), 3, 3))
    draw_mullet(surf, x - 4, yb - 37, -1, t, wind)  # et le mulet flotte au vent, par-dessus le montant


def draw_cafe(surf, x, base, t, font, small):
    """Le cafe de l'arrivee, avec sa terrasse et sa grande enseigne (x = milieu de la facade)."""
    left, top = x - 74, base - 74
    pygame.draw.polygon(surf, (70, 76, 90), [(left - 6, top), (left + 12, top - 18), (left + 136, top - 18), (left + 154, top)])
    pygame.draw.rect(surf, (120, 70, 58), (left + 112, top - 30, 10, 16))
    pygame.draw.rect(surf, (170, 88, 62), (left, top, 148, 74))
    for yy in range(top + 3, base, 4):
        pygame.draw.line(surf, (146, 72, 50), (left, yy), (left + 147, yy))
    for wx in (left + 12, left + 112):  # fenetres eclairees a l'etage
        pygame.draw.rect(surf, (240, 236, 220), (wx - 2, top + 5, 26, 17))
        pygame.draw.rect(surf, (255, 222, 130), (wx, top + 7, 22, 13))
        pygame.draw.line(surf, (240, 236, 220), (wx + 11, top + 7), (wx + 11, top + 20))
    sign = font.render("Bières !", False, (255, 226, 110))
    r = sign.get_rect(center=(x, top + 14)).inflate(16, 8)
    pygame.draw.rect(surf, (40, 24, 20), r, border_radius=4)
    for k in range(r.width // 8):  # ampoules autour de l'enseigne
        on = (k + t // 10) % 2
        for yy in (r.top, r.bottom - 1):
            pygame.draw.circle(surf, (255, 240, 160) if on else (170, 110, 40), (r.left + 5 + k * 8, yy), 1)
    surf.blit(sign, sign.get_rect(center=r.center))
    pygame.draw.rect(surf, (255, 214, 120), (left + 10, top + 34, 50, 28))  # vitrine et porte
    pygame.draw.rect(surf, (90, 54, 36), (left + 10, top + 34, 50, 28), 2)
    pygame.draw.rect(surf, (90, 54, 36), (left + 82, top + 32, 26, 42))
    pygame.draw.rect(surf, (255, 226, 150), (left + 85, top + 35, 20, 24))
    for k in range(10):  # store raye
        pygame.draw.polygon(surf, (200, 40, 45) if k % 2 else (245, 240, 230),
                            [(left + 6 + k * 6, top + 29), (left + 12 + k * 6, top + 29), (left + 10 + k * 6, top + 37), (left + 4 + k * 6, top + 37)])
    for k in range(3):  # la terrasse
        tx = left + 18 + k * 56
        pygame.draw.line(surf, (70, 50, 40), (tx, base + 1), (tx, base - 9), 2)
        pygame.draw.ellipse(surf, (225, 215, 195), (tx - 9, base - 12, 18, 5))
        pygame.draw.rect(surf, (230, 160, 40), (tx - 3, base - 17, 4, 6))
        surf.fill((250, 250, 240), (tx - 3, base - 18, 4, 2))
    draw_belgian_flag(surf, left + 2, top + 2, t, 26, 5, 11)
    draw_belgian_flag(surf, left + 130, top + 2, t + 9, 26, 5, 11)


class DriveStage:
    name = "Niveau 8 - La route du café"
    tips = ["La fête est finie : en voiture, direction le café !",
            "Haut / Bas : volant    Gauche / Droite : frein et gaz",
            "Évite les trous, ramasse les bières. ESPACE : klaxon !"]
    LENGTH = 10000

    def __init__(self, game):
        self.g = game
        self.t = 0
        self.dist = 0.0
        self.speed = 2.0
        self.y, self.vy = 175.0, 0.0
        self.hearts = 3
        self.inv = self.over = self.honk = 0
        self.bump = self.bump_v = 0.0
        self.wheel = 0.0
        self.arrive = 0
        self.parts, self.pops = [], []
        self.said = False
        self.rnd = random.Random(8)
        self.things = self._make_road()

    def _make_road(self):
        """Toute la route est posee d'avance : on laisse toujours au moins deux passages libres sur quatre."""
        rnd, out = self.rnd, []
        x = 520
        while x < self.LENGTH - 420:
            prog = x / float(self.LENGTH)
            slots = [0, 1, 2, 3]
            rnd.shuffle(slots)
            if rnd.random() < 0.17:  # une bande de pigeons, a chasser au klaxon
                for k in range(5):
                    out.append({"kind": "pigeon", "x": x + rnd.randint(-22, 22), "y": R_SLOTS[slots[k % 2]] + rnd.randint(-5, 5),
                                "fly": 0, "vx": rnd.uniform(1.5, 4.0), "ph": rnd.randint(0, 20)})
            else:
                n = 2 if rnd.random() < 0.2 + 0.4 * prog else 1
                for k in range(n):
                    out.append({"kind": "hole", "x": x + rnd.randint(-14, 14), "y": R_SLOTS[slots[k]], "rx": rnd.randint(13, 19), "ry": 6})
            free = slots[2 + rnd.randrange(2)]
            for k in range(rnd.choice([0, 2, 3, 3])):  # les bieres montrent souvent le bon chemin
                out.append({"kind": "beer", "x": x - 24 + k * 24, "y": R_SLOTS[free]})
            x += rnd.randint(215, 290) - int(40 * prog)
        return out

    def hit_hole(self, wx):
        if self.inv:
            return
        self.hearts -= 1
        self.inv = 100
        self.bump_v = 3.2
        self.speed = max(1.4, self.speed * 0.55)
        self.g.audio.play("hit")
        self.g.audio.play("hurt")
        self.pops.append([self.rnd.choice(["Ouille !", "Le trou, té !", "Mes amortisseurs !"]), CAR_X + 10, self.y - 58, 55, (255, 200, 110)])
        for _ in range(16):
            self.parts.append([wx, self.y - 3, random.uniform(-2, 2), random.uniform(-3, -0.5), 26, (96, 90, 84)])
        if self.hearts <= 0:
            self.over = 110
            self.g.audio.play("die")

    def update(self, inp):
        g = self.g
        self.t += 1
        for p in self.parts:
            p[0] += p[2]
            p[1] += p[3]
            p[3] += 0.16
            p[4] -= 1
        self.parts = [p for p in self.parts if p[4] > 0]
        for p in self.pops:
            p[2] -= 0.3
            p[3] -= 1
        self.pops = [p for p in self.pops if p[3] > 0]
        self.bump = max(0.0, self.bump + self.bump_v)
        self.bump_v = self.bump_v - 0.4 if self.bump > 0 else 0.0
        if self.honk:
            self.honk -= 1
        if self.over:  # la voiture fume sur le bas-cote
            self.over -= 1
            self.speed *= 0.94
            self.dist += self.speed
            if self.t % 4 == 0:
                self.parts.append([CAR_X + 30, self.y - 26, random.uniform(-0.5, 0.5), -1.6, 34, (110, 110, 116)])
            return "dead" if self.over == 0 else None
        if self.arrive:  # on se gare devant le cafe
            self.arrive += 1
            left = self.LENGTH + 40 - self.dist
            self.speed = max(0.0, min(self.speed, left * 0.045))
            self.y += clamp(R_SLOTS[0] - self.y, -0.8, 0.8)
            self.dist += self.speed
            self.wheel += self.speed * 0.11
            if self.arrive == 70:
                self.pops.append(["Santé !", CAR_X + 130, self.y + 40, 110, (255, 235, 120)])
                g.audio.play("crowd")
            return "clear" if self.arrive > 190 else None
        goal = 4.1 if inp.right else (1.9 if inp.left else 3.0)
        self.speed += clamp(goal - self.speed, -0.07, 0.05)
        want = (int(inp.down) - int(inp.up)) * 2.1
        self.vy += clamp(want - self.vy, -0.3, 0.3)
        self.y = clamp(self.y + self.vy, R_TOP + 10, R_BOT - 4)
        self.dist += self.speed
        self.wheel += self.speed * 0.11
        if self.inv:
            self.inv -= 1
        if (inp.space_pressed or inp.attack_pressed) and not self.honk:
            self.honk = 26
            g.audio.play("horn")
        if self.t % 9 == 0:  # petite fumee d'echappement
            self.parts.append([CAR_X - 44, self.y - 7, -1.0 - self.speed * 0.3, -0.5, 18, (150, 150, 155)])
        for o in self.things:
            x = o["x"] - self.dist + CAR_X
            if x < -40 or x > W + 60 or o.get("done"):
                continue
            if o["kind"] == "hole":
                for wx in (CAR_X + CAR_WHEELS[0], CAR_X + CAR_WHEELS[1]):
                    if ((wx - x) / (o["rx"] - 2.0)) ** 2 + ((self.y - 1 - o["y"]) / (o["ry"] - 0.5)) ** 2 < 1:
                        self.hit_hole(wx)
            elif o["kind"] == "beer":
                if abs(x - CAR_X) < 38 and abs(self.y - 3 - o["y"]) < 11:
                    o["done"] = True
                    g.add_beer(1)
            elif o["fly"]:
                o["fly"] += 1
                o["x"] += self.speed + o["vx"]
                o["y"] -= 2.2
                o["done"] = o["y"] < -20
            else:
                if not self.said and x < 300:
                    self.said = True
                    self.pops.append(["Klaxonne ! Des pigeons !", CAR_X + 60, self.y - 60, 110, (255, 255, 255)])
                if self.honk > 15 and x < CAR_X + 230:
                    o["fly"] = 1
                elif abs(x - CAR_X) < 36 and abs(self.y - 2 - o["y"]) < 9:  # trop tard : il s'envole avec une biere
                    o["fly"] = 1
                    g.audio.play("wrong")
                    if g.beers > 0:
                        g.beers -= 1
                        self.pops.append(["-1 bière !", x, o["y"] - 24, 45, (255, 150, 130)])
        self.things = [o for o in self.things if not o.get("done") and o["x"] - self.dist > -160]
        if self.dist >= self.LENGTH - 150:
            self.arrive = 1
            g.audio.play("clear")
        return None

    # -------------------------------------------------- dessin
    def draw(self, surf):
        g = self.g
        surf.blit(g.art.sky, (0, 0))
        # le decor du niveau 1 : terrils, usines et maisons en briques, cales sur le trottoir
        for (layer, _f), speed, dy in zip(g.art.layers, (0.06, 0.25, 0.8), (-30, -24, -20)):
            off = -int(self.dist * speed) % 640
            surf.blit(layer, (off - 640, dy))
            surf.blit(layer, (off, dy))
        cafe = self.LENGTH + 100 - self.dist + CAR_X
        for mark in range(1, 4):  # panneaux : le cafe approche
            x = int(self.LENGTH * (1 - mark * 0.27) - self.dist + CAR_X)
            if -60 < x < W + 60:
                pygame.draw.rect(surf, (110, 112, 120), (x - 1, 96, 3, 34))
                lab = g.font_s.render("Bières ! %d km" % mark, False, (250, 250, 250))
                r = lab.get_rect(center=(x, 92)).inflate(10, 6)
                pygame.draw.rect(surf, (30, 80, 170), r, border_radius=3)
                pygame.draw.rect(surf, (245, 245, 245), r, 1, border_radius=3)
                surf.blit(lab, lab.get_rect(center=r.center))
        if cafe < W + 100:
            draw_cafe(surf, int(cafe), 130, self.t, g.font_sign, g.font_s)
        # la route
        surf.fill((158, 152, 136), (0, R_TOP - 5, W, 5))
        surf.fill((92, 92, 98), (0, R_TOP, W, R_BOT - R_TOP))
        surf.fill((118, 140, 76), (0, R_BOT, W, H - R_BOT))
        for k in range(26):  # grain du bitume et rustines
            x = (k * 71 - int(self.dist)) % (W + 40) - 20
            surf.fill((80, 80, 86) if k % 3 else (106, 106, 112), (x, R_TOP + 4 + (k * 29) % 70, 5 + k % 7, 1))
        surf.fill((215, 212, 200), (0, R_TOP + 1, W, 1))
        surf.fill((215, 212, 200), (0, R_BOT - 2, W, 1))
        for x in range(-36, W + 36, 36):
            surf.fill((228, 224, 205), (x - int(self.dist) % 36, (R_TOP + R_BOT) // 2, 18, 2))
        car_done = False
        for o in sorted((o for o in self.things if o["kind"] == "hole"), key=lambda o: o["y"]):
            x = int(o["x"] - self.dist + CAR_X)
            if -30 < x < W + 30:
                rx, ry = o["rx"], o["ry"]
                pygame.draw.ellipse(surf, (126, 124, 124), (x - rx - 2, o["y"] - ry - 1, 2 * rx + 4, 2 * ry + 3))
                pygame.draw.ellipse(surf, (30, 28, 32), (x - rx, o["y"] - ry, 2 * rx, 2 * ry))
                pygame.draw.ellipse(surf, (56, 52, 54), (x - rx + 3, o["y"] - 1, 2 * rx - 6, ry))
        for o in sorted((o for o in self.things if o["kind"] != "hole"), key=lambda o: o["y"] if not o.get("fly") else 999):
            if not car_done and (o["y"] > self.y or o.get("fly")):
                self.draw_car(surf)
                car_done = True
            x = int(o["x"] - self.dist + CAR_X)
            if not -30 < x < W + 30:
                continue
            if o["kind"] == "beer":
                pygame.draw.ellipse(surf, (66, 66, 72), (x - 5, o["y"] - 1, 10, 4))
                surf.blit(g.art.beer, (x - 5, o["y"] - 12 + int(math.sin(self.t * 0.12 + o["x"]) * 2)))
            elif o["fly"]:
                surf.blit(g.art.pigeon_fly[(o["fly"] // 5) % 2], (x - 8, int(o["y"]) - 10))
            else:
                surf.blit(g.art.pigeon[((self.t + o["ph"]) // 14) % 2], (x - 8, o["y"] - 11))
        if not car_done:
            self.draw_car(surf)
        for p in self.parts:
            surf.fill(p[5], (int(p[0]), int(p[1]), 2, 2))
        for p in self.pops:
            half = g.font_m.size(p[0])[0] // 2 + 4
            g.text(surf, p[0], g.font_m, int(clamp(p[1], half, W - half)), int(p[2]), p[4], center=True)
        surf.blit(g.art.beer, (5, 4))
        g.text(surf, "x %d" % g.beers, g.font_m, 18, 4, (255, 240, 180))
        for i in range(3):
            surf.blit(g.art.heart if i < self.hearts else g.art.heart_empty, (66 + i * 9, 7))
        g.text(surf, "VIES %d" % g.lives, g.font_s, 98, 6, (255, 255, 255))
        pygame.draw.rect(surf, (20, 20, 25), (146, 8, 60, 5))
        pygame.draw.rect(surf, (250, 190, 60), (147, 9, int(58 * min(1, self.dist / self.LENGTH)), 3))
        km = "%d km/h" % int(self.speed * 14)
        g.text(surf, km, g.font_s, W - 4 - g.font_s.size(km)[0], 6, (255, 255, 255))

    def draw_car(self, surf):
        y = int(self.y)
        pygame.draw.ellipse(surf, (62, 62, 68), (CAR_X - 46, y - 4, 84, 8))
        if self.inv and (self.inv // 5) % 2 and not self.over:
            return
        draw_old_car(surf, CAR_X, y, self.t if self.speed > 0.2 else 0, self.wheel, self.g.art.torso,
                     self.bump, self.honk > 8, 0.5 + self.speed * 0.45)


# ================================================================== ENTREES
class Input:
    def __init__(self):
        self.left = self.right = self.jump_held = False
        self.jump_pressed = self.attack_pressed = self.start_pressed = False
        self.left_pressed = self.right_pressed = self.space_pressed = False
        self.up_pressed = self.down_pressed = False
        self.up = self.down = False  # touches maintenues (le volant)
        self.digit = 0
        self.typed = []


LEVEL_KINDS = ["plat", "lanes", "race", "plat", "plat", "fries", "binche", "derby", "drive"]
LEVEL_MENU = ["1. Ville-Basse", "2. Le Stade", "3. Les Terrils", "4. Bois du Cazier",
              "5. En route chez Robert", "5 bis. La friterie", "6. Carnaval de Binche", "7. La foire", "8. La route du café"]
MENU_ROWS = 5


# ================================================================== JEU
class Game:
    def __init__(self):
        pygame.mixer.pre_init(RATE, -16, 1, 512)
        pygame.init()
        pygame.display.set_caption("Mulet à Vélo - Charleroi")
        info = pygame.display.Info()
        scale = max(2, min(int((info.current_w or 1600) * 0.9) // W, int((info.current_h or 900) * 0.85) // H))
        if WEB:
            scale = 3
        self.win_size = (W * scale, H * scale)
        self.fullscreen = False
        self.window = pygame.display.set_mode(self.win_size)
        self.canvas = pygame.Surface((W, H))
        self.clock = pygame.time.Clock()
        self.font_s = pygame.font.Font(None, 16)
        self.font_m = pygame.font.Font(None, 22)
        self.font_sign = pygame.font.Font(None, 24)
        self.font_b = pygame.font.Font(None, 48)
        self.text(self.canvas, "Chargement...", self.font_m, W // 2, H // 2, (255, 255, 255), center=True)
        self.present()
        self.art = Art()
        base_dir = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        self.audio = Audio(os.path.join(base_dir, "sons"))
        self.joy = None
        if pygame.joystick.get_count():
            self.joy = pygame.joystick.Joystick(0)
        self.sticker = None
        self._sticker_cache = None
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(base, "autocollant.png")
        if os.path.exists(path):
            try:
                self.sticker = pygame.image.load(path).convert_alpha()
            except pygame.error:
                self.sticker = None
        icon_path = os.path.join(base, "icone.png")
        if os.path.exists(icon_path) and not WEB:
            try:
                pygame.display.set_icon(pygame.image.load(icon_path))
            except pygame.error:
                pass
        self.state = "splash" if self.sticker else "title"
        self.t = 0
        if WEB:
            # dans le navigateur, la page HTML affiche deja le logo pendant le chargement :
            # on enchaine sans repartir du noir, puis on retire le logo HTML
            if self.state == "splash":
                self.t = 40
            try:
                import platform as web_platform
                web_platform.window.document.getElementById("splash").style.display = "none"
            except Exception:
                pass
        self.camx = 0.0
        self.shake = 0
        self.flash = 0
        self.paused = False
        self.lives = 3
        self.beers = 0
        self.score = 0
        self.level_i = 0
        self.kind = "plat"
        self.menu_i = 0
        self.leave = 0
        self.theme = "ville"
        self.finish = "stadium"
        self.entrance_x = None
        self.rain_on = False
        self.level = None
        self.stage = None
        self.player = None
        self.audio.start_music()

    # ---------------------------------------------------- utilitaires
    def text(self, surf, s, font, x, y, col, center=False, shadow=True):
        img = font.render(s, False, col)
        r = img.get_rect()
        if center:
            r.center = (x, y)
        else:
            r.topleft = (x, y)
        if shadow:
            sh = font.render(s, False, (20, 15, 20))
            surf.blit(sh, (r.x + 1, r.y + 1))
        surf.blit(img, r)

    def popup(self, text, x, y, col=(255, 255, 255), img=None):
        self.popups.append(Popup(text, x, y, col, img))

    def burst(self, x, y, col, n):
        for _ in range(n):
            a = random.uniform(0, math.tau)
            sp = random.uniform(0.5, 2.5)
            self.particles.append(Particle(x, y, math.cos(a) * sp, math.sin(a) * sp - 1, random.randint(20, 40), col))

    def explosion(self, x, y):
        for _ in range(26):
            a = random.uniform(0, math.tau)
            sp = random.uniform(0.6, 3.4)
            col = random.choice([(255, 240, 160), (255, 170, 40), (240, 80, 30), (255, 255, 255)])
            self.particles.append(Particle(x, y, math.cos(a) * sp, math.sin(a) * sp, random.randint(18, 36),
                                           col, random.choice([2, 3, 4]), 0.02))
        self.popup("BOUM !", x - 12, y - 14, (255, 220, 80))

    def add_beer(self, n=1):
        before = self.beers // BEERS_PER_LIFE
        self.beers += n
        if self.beers // BEERS_PER_LIFE > before:
            self.lives += 1
            self.audio.play("life")
            if self.kind == "plat" and self.player:
                self.popup("+1 VIE !", self.player.x - 10, self.player.y - 16, (120, 255, 120))
        else:
            self.audio.play("beer")

    def level_name(self):
        if self.kind == "plat":
            return self.level.name
        return self.stage.name

    # ---------------------------------------------------- deroulement
    def start_game(self, level=0):
        self.lives = 3
        self.beers = 0
        self.score = 0
        self.load_level(level)

    def load_level(self, i):
        self.level_i = i
        self.kind = LEVEL_KINDS[i]
        self.particles, self.popups, self.poppers = [], [], []
        self.bumps = {}
        self.paused = False
        self.state = "intro"
        self.t = 0
        self.leave = 0
        if self.kind == "binche":
            self.stage = BincheStage(self)
            return
        if self.kind == "derby":
            self.stage = DerbyStage(self)
            return
        if self.kind == "drive":
            self.stage = DriveStage(self)
            return
        if self.kind == "lanes":
            self.stage = LaneStage(self)
            return
        if self.kind == "race":
            self.stage = RaceStage(self)
            return
        if self.kind == "fries":
            self.stage = FritesStage(self)
            return
        self.stage = None
        lb = PLAT_LEVELS[i]()
        self.level = Level(lb)
        self.theme = lb.theme
        self.finish = lb.finish
        self.entrance_x = lb.entrance * TILE if lb.entrance else None
        self.rain_on = lb.rain
        self.zones = [(z[0] * TILE, z[1] * TILE, z[2] if len(z) > 2 else BIKE_SPEED) for z in lb.zones]
        self.pole_x = lb.pole * TILE + 8 if lb.pole else None
        self.pole_state = None
        self.pole_t = 0
        self.pole_bonus = None
        self.flag_y = POLE_TOP + 4
        self.flag_x = lb.flag * TILE
        self.roundabout_x = lb.roundabout * TILE if lb.roundabout else None
        self.signs = []
        self.pickups, self.enemies, self.hazards = [], [], []
        for kind, x, y in lb.ents:
            if kind == "beer" or kind == "hat":
                self.pickups.append(Pickup(kind, x, y))
            elif kind in ("pigeon", "rat", "fly", "bat"):
                self.enemies.append(Enemy(kind, x, y))
            elif kind in ("tire", "cone"):
                self.hazards.append(Hazard(kind, x, y))
            elif kind == "sign_city":
                self.signs.append(("city", x * TILE))
            elif kind == "sign_cazier":
                self.signs.append(("cazier", x * TILE))
        for z in lb.zones:
            self.signs.append(("bike", z[0] * TILE))
            if lb.pole is None or z[1] < lb.pole:
                self.signs.append(("finish", z[1] * TILE))
        self.checkpoint = lb.start * TILE
        self.player = Player(0, 0)
        self.place_player(self.checkpoint)
        self.camx = 0.0

    def place_player(self, px):
        tx = int(px // TILE)
        p = self.player
        p.x = tx * TILE + 3
        p.y = self.level.ground_y(tx) - p.h
        p.vx = p.vy = 0.0
        p.mode = "walk"
        p.facing = 1
        p.attack = p.power = p.knock = 0
        p.on_ground = True

    def kill_player(self):
        self.state = "dying"
        self.t = 0
        self.player.vy = -6.0
        self.player.power = 0
        self.audio.play("die")

    def respawn(self):
        self.place_player(self.checkpoint)
        self.player.hearts = 3
        self.player.inv = 120
        self.camx = clamp(self.player.x - 140, 0, self.level.pw - W)
        self.state = "play"

    def lose_life_and_retry(self):
        self.lives -= 1
        if self.lives <= 0:
            self.state = "gameover"
            self.t = 0
        else:
            self.load_level(self.level_i)

    def bump_above(self, tx, ty):
        """Ce qui est pose sur la brique tapee saute : bieres ramassees, ennemis tues."""
        zone = pygame.Rect(tx * TILE, ty * TILE - TILE, TILE, TILE)
        for pk in self.pickups:
            if pk.kind == "beer" and not pk.taken and zone.colliderect(pk.rect()):
                pk.taken = True
                self.add_beer(1)
                self.poppers.append([pk.tx * TILE + 3, pk.ty * TILE - 4, -3.0, 22])
        feet = pygame.Rect(tx * TILE - 2, ty * TILE - 6, TILE + 4, 8)
        for e in self.enemies:
            if e.active and not e.dead and feet.colliderect(e.rect()):
                e.kill(self, 1 if e.x > tx * TILE else -1)
                self.audio.play("stomp")
                self.popup("BAF !", e.x, e.y - 10, (255, 255, 255))

    def hit_block(self, tx, ty):
        lvl = self.level
        ch = lvl.tile(tx, ty)
        if ch == "=" and self.player.power:
            # avec le bonnet de nain, les briques volent en eclats
            lvl.grid[ty][tx] = "."
            self.bump_above(tx, ty)
            for dx, dy in ((-1, -4.5), (1, -4.5), (-1.4, -2.5), (1.4, -2.5)):
                self.particles.append(Particle(tx * TILE + 6 + dx * 3, ty * TILE + 6, dx * 1.2, dy, 50,
                                               (170, 82, 56), 5, 0.3))
            self.audio.play("hit")
            self.shake = 4
            return
        if ch in "=?X":
            self.bumps[(tx, ty)] = 10
            self.bump_above(tx, ty)
        if ch != "?":
            self.audio.play("block")
            return
        lvl.grid[ty][tx] = "X"
        content = lvl.crates.get((tx, ty), "beer")
        if content == "hat":
            self.pickups.append(Pickup("hat", tx, ty - 1, rise=14))
            self.audio.play("block")
        else:
            self.add_beer(1)
            self.poppers.append([tx * TILE + 3, ty * TILE - 8, -3.0, 26])

    def grab_pole(self):
        """Le heros attrape le mat : plus il l'attrape haut, plus le bonus est gros."""
        p = self.player
        top = max(p.y, POLE_TOP)
        frac = clamp((POLE_BOTTOM - top) / float(POLE_BOTTOM - POLE_TOP), 0.0, 1.0)
        p.mode = "walk"
        p.vx = p.vy = 0.0
        p.attack = 0
        p.facing = 1
        p.on_ground = False
        p.x = self.pole_x - p.w - 1
        self.pole_state = "slide"
        self.pole_t = 0
        if top <= POLE_TOP + 8:
            bonus = 10
            self.lives += 1
            self.audio.play("life")
            self.popup("SOMMET ! +1 VIE", self.pole_x + 8, POLE_TOP + 20, (120, 255, 120))
        else:
            bonus = max(1, int(frac * 10))
        self.pole_bonus = bonus
        self.add_beer(bonus)
        self.audio.play("bell")
        self.popup("+%d BIÈRES" % bonus, self.pole_x + 8, POLE_TOP + 34, (255, 230, 90))

    def update_pole(self):
        p = self.player
        self.pole_t += 1
        self.update_effects()
        ground = POLE_BOTTOM - p.h
        if p.y < ground:
            p.y = min(ground, p.y + 2.2)
        target_flag = POLE_BOTTOM - 18
        if self.flag_y < target_flag:
            self.flag_y = min(target_flag, self.flag_y + 2.6)
        if p.y >= ground and self.flag_y >= target_flag and self.pole_t > 30:
            # il saute du mat et file vers l'entree du stade
            p.y = ground
            p.on_ground = True
            p.x = self.pole_x + 3
            p.vx = 1.2
            self.pole_state = "done"
            self.state = "clear"
            self.t = 0
            self.audio.play("clear")
            self.audio.play("crowd")

    def activate_power(self):
        p = self.player
        p.power = POWER_TIME
        p.inv = 0
        self.audio.play("boom")
        self.audio.play("power")
        self.flash = 12
        self.shake = 22
        self.popup("BONNET DE NAIN !", p.x - 30, p.y - 20, (255, 90, 90))
        lo, hi = self.camx - 16, self.camx + W + 16
        for e in self.enemies:
            if not e.dead and lo < e.x < hi:
                e.active = True
                e.kill(self, 1 if e.x > p.x else -1, boom=True)
        for hz in self.hazards:
            if not hz.dead and lo < hz.x < hi:
                hz.kill(self, 1 if hz.x > p.x else -1, boom=True)

    # ---------------------------------------------------- mise a jour
    def update(self, inp):
        self.t += 1
        if self.shake:
            self.shake -= 1
        if self.flash:
            self.flash -= 1
        st = self.state
        if st == "splash":
            if self.t > SPLASH_TIME or (self.t > 20 and (inp.start_pressed or inp.jump_pressed)):
                self.state = "title"
                self.t = 0
        elif st == "title":
            step = (MENU_ROWS if inp.right_pressed else 0) - (MENU_ROWS if inp.left_pressed else 0)
            step += int(inp.down_pressed) - int(inp.up_pressed)
            if step:
                self.menu_i = (self.menu_i + step) % len(LEVEL_KINDS)
                self.audio.play("key")
            if inp.start_pressed or inp.space_pressed:
                self.start_game(self.menu_i)
        elif st == "intro":
            if self.t > 20 and inp.start_pressed:
                self.state = "play"
                self.t = 0
        elif st == "play":
            if self.paused:
                return
            if self.kind == "plat":
                self.update_play(inp)
            else:
                res = self.stage.update(inp)
                if res == "clear":
                    if self.level_i + 1 < len(LEVEL_KINDS):
                        # comme dans Mario : on referme l'ecran en cercle sur le heros
                        self.state = "transition" if self.kind == "race" else "clear"
                        self.audio.play("clear")
                    else:
                        self.state = "win"
                    self.t = 0
                elif res == "dead":
                    self.lose_life_and_retry()
        elif st == "dying":
            p = self.player
            p.vy += 0.3
            p.y += p.vy
            self.update_effects()
            if self.t > 110:
                self.lives -= 1
                if self.lives <= 0:
                    self.state = "gameover"
                    self.t = 0
                else:
                    self.respawn()
        elif st == "clear":
            if self.kind == "plat":
                self.update_effects()
                if self.player.x < self.flag_x + 20:
                    self.player.x += 1.2
                    self.player.anim += 0.1
                    self.player.t += 1
            if self.t > 60 and inp.start_pressed and not self.leave:
                self.leave = 1
            elif self.leave:
                self.leave += 1
            # chez Robert, le cercle se referme d'abord sur la porte
            if self.leave > (70 if self.kind == "plat" and self.finish == "friterie" else 1):
                if self.level_i + 1 < len(LEVEL_KINDS):
                    self.load_level(self.level_i + 1)
                else:
                    self.state = "win"
                    self.t = 0
        elif st == "transition":
            if self.t > 130 and inp.start_pressed:
                self.load_level(self.level_i + 1)
        elif st in ("gameover", "win"):
            if self.t > 60 and inp.start_pressed:
                self.state = "title"
                self.t = 0

    def update_effects(self):
        for pt in self.particles:
            pt.vy += pt.grav
            pt.x += pt.vx
            pt.y += pt.vy
            pt.life -= 1
        self.particles = [pt for pt in self.particles if pt.life > 0]
        for pp in self.popups:
            pp.y -= 0.5
            pp.life -= 1
        self.popups = [pp for pp in self.popups if pp.life > 0]
        for pop in self.poppers:
            pop[1] += pop[2]
            pop[2] += 0.2
            pop[3] -= 1
        self.poppers = [pop for pop in self.poppers if pop[3] > 0]

    def update_play(self, inp):
        p = self.player
        lvl = self.level
        if self.pole_state:
            self.update_pole()
            return
        p.update(inp, self)
        if self.pole_x is not None and p.x + p.w >= self.pole_x - 1 and p.x < self.pole_x + 4:
            self.grab_pole()
            return
        cx = p.x + p.w / 2
        inz = None
        for a, b, vmax in self.zones:
            if a <= cx < b:
                inz = (a, b, vmax)
        if inz:
            p.bike_max = inz[2]
        if inz and p.mode == "walk":
            p.mode = "bike"
            p.attack = 0
            self.checkpoint = inz[0] - 2 * TILE
            self.audio.play("bell")
            self.popup("ZONE VÉLO !", p.x - 16, p.y - 18, (120, 200, 255))
        elif not inz and p.mode == "bike":
            p.mode = "walk"
            self.checkpoint = int(cx // TILE) * TILE
            self.popup("ARRIVÉE !", p.x - 12, p.y - 18, (255, 240, 120))
        target = p.x - (90 if p.mode == "bike" else 140)
        self.camx += (target - self.camx) * 0.15
        self.camx = clamp(self.camx, 0, lvl.pw - W)
        for e in self.enemies:
            e.update(self)
        for hz in self.hazards:
            hz.update(self)
        for pk in self.pickups:
            pk.update()
        for k in list(self.bumps):
            self.bumps[k] -= 1
            if self.bumps[k] <= 0:
                del self.bumps[k]
        self.update_effects()
        pr = p.rect()
        ar = p.attack_rect()
        for pk in self.pickups:
            if not pk.taken and pk.rise == 0 and pr.colliderect(pk.rect()):
                pk.taken = True
                if pk.kind == "beer":
                    self.add_beer(1)
                else:
                    self.activate_power()
        self.pickups = [pk for pk in self.pickups if not pk.taken]
        if ar:
            for tx, ty in self.level.solids_in(ar):
                if lvl.tile(tx, ty) == "?":
                    self.hit_block(tx, ty)
        for e in self.enemies:
            if e.dead or not e.active:
                continue
            er = e.rect()
            if ar and ar.colliderect(er):
                e.kill(self, p.facing)
                self.audio.play("hit")
                self.popup("BAF !", e.x, e.y - 10, (255, 255, 255))
                self.shake = 4
            elif pr.colliderect(er):
                if p.power:
                    e.kill(self, 1 if e.x > p.x else -1, boom=True)
                    self.audio.play("hit")
                elif p.vy > 0 and pr.bottom - er.top < 9:
                    e.kill(self, 0)
                    p.vy = -6.0 if inp.jump_held else -4.6
                    self.audio.play("stomp")
                else:
                    p.hurt(self)
        for hz in self.hazards:
            if hz.dead:
                continue
            hr = hz.rect().inflate(-2, -2)
            if ar and ar.colliderect(hr):
                hz.kill(self, p.facing)
                self.audio.play("hit")
            elif pr.colliderect(hr):
                if p.power:
                    hz.kill(self, 1, boom=True)
                    self.audio.play("hit")
                else:
                    p.hurt(self)
        self.enemies = [e for e in self.enemies if not e.gone]
        self.hazards = [hz for hz in self.hazards if not hz.gone]
        if self.state == "play" and p.y > ROWS * TILE + 8:
            p.hearts = 0
            self.kill_player()
        if self.state == "play" and cx > self.flag_x + 8:
            self.state = "clear"
            self.t = 0
            p.mode = "walk"
            p.vx = 1.2
            p.facing = 1
            self.audio.play("clear")
            self.audio.play("crowd")

    # ---------------------------------------------------- dessin
    def draw_layers(self, surf, layers, camx):
        for layer, f in layers:
            lw = layer.get_width()
            off = -int(camx * f) % lw
            surf.blit(layer, (off - lw, H - LH))
            surf.blit(layer, (off, H - LH))

    def draw_mine_background(self, surf, camx):
        ex = self.entrance_x - camx
        if ex > 0:
            surf.blit(self.art.cazier_sky, (0, 0))
            self.draw_layers(surf, self.art.cazier_layers, camx)
        if ex < W:
            surf.set_clip(pygame.Rect(max(0, int(ex) + 16), 0, W, H))
            surf.fill((26, 23, 26))
            self.draw_layers(surf, self.art.mine_layers, camx)
            surf.set_clip(None)

    def draw_background(self, surf, camx, theme="ville"):
        if theme == "mine":
            self.draw_mine_background(surf, camx)
            return
        surf.blit(self.art.sky, (0, 0))
        for layer, f in self.art.layers:
            lw = layer.get_width()
            off = -int(camx * f) % lw
            surf.blit(layer, (off - lw, H - LH))
            surf.blit(layer, (off, H - LH))

    def draw_world(self, surf):
        camx = int(self.camx)
        if self.shake:
            camx += random.randint(-2, 2)
        self.draw_background(surf, camx, self.theme)
        if self.entrance_x is not None:
            ex = self.entrance_x - camx
            if -60 < ex < W + 60:
                draw_mine_entrance(surf, ex, 10 * TILE - CAM_Y, self.font_s)
        lvl = self.level
        art = self.art
        gy = 10 * TILE - CAM_Y
        if self.roundabout_x is not None:
            rx = self.roundabout_x - camx
            if -160 < rx < W + 160:
                draw_roundabout(surf, rx, gy, self.t, self.font_s, self.art)
        fx = self.flag_x - camx
        if self.finish == "stadium" and -260 < fx < W + 90:
            draw_stadium(surf, fx, gy, self.t, self.font_s)
        elif self.finish == "cage" and -80 < fx < W + 80:
            draw_cage(surf, fx, gy, self.t, self.font_s)
        elif self.finish == "friterie" and -160 < fx < W + 140:
            draw_friterie(surf, fx, gy, self.t, self.font_sign, self.font_s)
        if self.pole_x is not None:
            px = int(self.pole_x - camx)
            if -40 < px < W + 40:
                draw_flagpole(surf, px, int(self.flag_y - CAM_Y), self.t)
        for kind, x in self.signs:
            sx = x - camx
            if sx < -40 or sx > W + 40:
                continue
            if kind == "city":
                draw_city_sign(surf, sx + 9, gy, self.font_sign)
            elif kind == "cazier":
                draw_cazier_sign(surf, sx + 9, gy, self.font_sign, self.font_s)
            elif kind == "bike":
                pygame.draw.line(surf, (90, 90, 95), (sx + 8, gy), (sx + 8, gy - 22), 2)
                pygame.draw.circle(surf, (30, 90, 200), (sx + 8, gy - 32), 11)
                pygame.draw.circle(surf, (250, 250, 250), (sx + 8, gy - 32), 11, 1)
                draw_bike(surf, sx - 4, gy - 40, 0, 1, (250, 250, 250))
            else:
                pygame.draw.line(surf, (90, 90, 95), (sx, gy), (sx, gy - 46), 2)
                pygame.draw.line(surf, (90, 90, 95), (sx + 40, gy), (sx + 40, gy - 46), 2)
                for i in range(10):
                    for j in range(2):
                        c = (20, 20, 20) if (i + j) % 2 else (245, 245, 245)
                        pygame.draw.rect(surf, c, (sx + i * 4, gy - 48 + j * 4, 4, 4))
        t0 = max(0, camx // TILE)
        t1 = min(lvl.w - 1, (camx + W) // TILE + 1)
        for ty in range(ROWS):
            yy = ty * TILE - CAM_Y
            row = lvl.grid[ty]
            for tx in range(t0, t1 + 1):
                ch = row[tx]
                if ch == ".":
                    continue
                tiles = art.tiles_mine if self.theme == "mine" else art.tiles
                if ch == "#":
                    img = tiles["fill"] if lvl.solid(tx, ty - 1) else tiles["top"]
                else:
                    img = tiles[ch]
                b = self.bumps.get((tx, ty))
                off = int(math.sin(math.pi * b / 10.0) * 5) if b else 0
                surf.blit(img, (tx * TILE - camx, yy - off))
        for pk in self.pickups:
            if -20 < pk.tx * TILE - camx < W + 20:
                pk.draw(surf, camx, art)
        for pop in self.poppers:
            surf.blit(art.beer, (pop[0] - camx, pop[1] - CAM_Y))
        for hz in self.hazards:
            if -20 < hz.x - camx < W + 20:
                hz.draw(surf, camx, self.theme)
        for e in self.enemies:
            if -20 < e.x - camx < W + 20:
                e.draw(surf, camx, art)
        if not (self.state == "clear" and self.player.x > self.flag_x + 14):
            self.player.draw(surf, camx, self, dead=(self.state == "dying"))
        for pt in self.particles:
            pygame.draw.rect(surf, pt.col, (int(pt.x - camx), int(pt.y - CAM_Y), pt.size, pt.size))
        if self.rain_on:
            for k in range(70):
                rx = (k * 53 + self.t * 2) % (W + 40) - 20
                ry = (k * 37 + self.t * 6) % (H + 20) - 10
                pygame.draw.line(surf, (190, 200, 220), (rx, ry), (rx - 2, ry + 6))
        if self.theme == "mine" and self.entrance_x is not None:
            k = clamp((self.player.x - self.entrance_x) / 96.0, 0.0, 1.0)
            if k > 0:
                dk = self.art.darkness
                dk.set_alpha(int(255 * k))
                px = int(self.player.x - camx) + 5
                py = int(self.player.y - CAM_Y) + 8
                surf.blit(dk, (px - 320, py - 180))
        for pp in self.popups:
            self.text(surf, pp.text, self.font_s, int(pp.x - camx), int(pp.y - CAM_Y), pp.col)
        if self.flash:
            fl = pygame.Surface((W, H))
            fl.fill((255, 250, 220))
            fl.set_alpha(self.flash * 18)
            surf.blit(fl, (0, 0))

    def draw_hud(self, surf):
        p = self.player
        surf.blit(self.art.beer, (5, 4))
        self.text(surf, "x %d" % self.beers, self.font_m, 18, 4, (255, 240, 180))
        for i in range(3):
            img = self.art.heart if i < p.hearts else self.art.heart_empty
            surf.blit(img, (66 + i * 9, 7))
        self.text(surf, "VIES %d" % self.lives, self.font_s, 98, 6, (255, 255, 255))
        self.text(surf, self.level.name, self.font_s, W - 4 - self.font_s.size(self.level.name)[0], 6, (230, 230, 240))
        if p.power:
            surf.blit(self.art.hat, (140, 1))
            pygame.draw.rect(surf, (40, 20, 20), (158, 8, 52, 6))
            pygame.draw.rect(surf, (230, 40, 40), (159, 9, int(50 * p.power / POWER_TIME), 4))
        if p.mode == "bike":
            msg = ("Prends de l'élan et saute le plus haut possible sur le mât !" if p.bike_max > BIKE_SPEED
                   else "ZONE VÉLO - saute les obstacles !")
            self.text(surf, msg, self.font_s, W // 2, 24, (150, 210, 255), center=True)

    def draw(self):
        s = self.canvas
        st = self.state
        if st == "splash":
            s.fill((0, 0, 0))
            return
        if st == "title":
            self.draw_title(s)
            return
        if st in ("gameover", "win"):
            self.draw_background(s, self.t * 0.5)
            gy = 10 * TILE - CAM_Y
            if st == "win":
                # les paves defilent avec le paysage, le heros trinque au premier plan
                for i in range(-1, W // TILE + 2):
                    x = i * TILE - int(self.t * 0.5) % TILE
                    s.blit(self.art.tiles["top"], (x, gy))
                    s.blit(self.art.tiles["fill"], (x, gy + TILE))
            dark = pygame.Surface((W, H), pygame.SRCALPHA)
            dark.fill((0, 0, 0, 150 if st == "gameover" else 110))
            s.blit(dark, (0, 0))
            if st == "win":
                hero = pygame.Surface((64, 66), pygame.SRCALPHA)
                draw_hero_drinking(hero, 10, 66, self.t, self.art)
                hero = pygame.transform.flip(pygame.transform.scale(hero, (96, 99)), True, False)
                s.blit(hero, (W - 104, gy - 99))
            if st == "gameover":
                self.text(s, "GAME OVER", self.font_b, W // 2, 70, (240, 60, 60), center=True)
                self.text(s, "Les pigeons ont gagné cette fois...", self.font_m, W // 2, 108, (230, 230, 230), center=True)
            else:
                self.text(s, "CHAMPION !", self.font_b, W // 2, 48, (255, 220, 80), center=True)
                self.text(s, "Des terrils aux frites de chez Robert,", self.font_m, W // 2, 84, (240, 240, 240), center=True)
                self.text(s, "de Binche à la foire, jusqu'au café !", self.font_m, W // 2, 102, (240, 240, 240), center=True)
                self.text(s, "Il est temps d'aller boire une bonne bière.", self.font_m, W // 2, 120,
                          (240, 240, 240), center=True)
            self.text(s, "Bières : %d    Ennemis : %d" % (self.beers, self.score), self.font_m, W // 2, 150,
                      (255, 240, 180), center=True)
            if self.t > 60 and (self.t // 30) % 2:
                self.text(s, "ENTRÉE pour revenir au menu", self.font_s, W // 2, 185, (255, 255, 255), center=True)
            return
        if st == "transition":
            self.draw_transition(s)
            return
        if self.kind == "plat":
            self.draw_world(s)
            self.draw_hud(s)
        else:
            self.stage.draw(s)
        if st == "intro" and self.kind == "plat" and self.level_i > 0 and self.t < 50:
            # le cercle se rouvre sur le heros
            p = self.player
            self.iris(s, int(p.x - self.camx) + 5, int(p.y - CAM_Y) + 10, int(8 * self.t))
        if st == "intro":
            by0 = H // 2 - 40
            if self.kind == "plat" and self.finish == "friterie":
                tips = ["Il pleut sur Charleroi... direction la friterie !",
                        "Entre chez Robert pour prendre ton service."]
            elif self.kind == "plat" and self.theme == "mine":
                tips = ["Gare aux chauves-souris et aux rats dans les galeries !",
                        "À pied et à vélo jusqu'à la cage de remontée (SORTIE)."]
            elif self.kind == "plat":
                tips = ["Ramasse les bières, tape les pigeons à coups de vélo !",
                        "Flèches : bouger    Haut / Espace : sauter    X : coup de vélo",
                        "Au stade : saute le plus haut possible sur le mât belge !"]
            else:
                tips = self.stage.tips
            band = pygame.Surface((W, 52 + 13 * len(tips)), pygame.SRCALPHA)
            band.fill((0, 0, 0, 185))
            s.blit(band, (0, by0))
            self.text(s, self.level_name(), self.font_m, W // 2, by0 + 15, (255, 230, 120), center=True)
            for i, ln in enumerate(tips):
                self.text(s, ln, self.font_s, W // 2, by0 + 36 + i * 13, (240, 240, 240), center=True)
            if self.t > 20 and (self.t // 30) % 2:
                self.text(s, "ENTRÉE pour démarrer", self.font_s, W // 2, by0 + 40 + 13 * len(tips), (255, 255, 255), center=True)
        elif st == "clear" and self.kind == "plat" and self.finish == "friterie":
            self.text(s, "Chez Robert !", self.font_b, W // 2, 34, (255, 220, 80), center=True)
            self.text(s, "Au boulot, les frites n'attendent pas.", self.font_m, W // 2, 60, (255, 255, 255), center=True)
            if self.leave:  # le cercle se referme sur la porte
                door = int(self.flag_x - self.camx) + 14
                self.iris(s, door, 10 * TILE - CAM_Y - 22, int(300 * max(0.0, 1 - self.leave / 60.0)))
            elif self.t > 60 and (self.t // 30) % 2:
                self.text(s, "ENTRÉE pour continuer", self.font_s, W // 2, 78, (255, 255, 255), center=True)
        elif st == "clear":
            self.text(s, "NIVEAU TERMINÉ !", self.font_b, W // 2, 84, (255, 220, 80), center=True)
            self.text(s, "Bières : %d" % self.beers, self.font_m, W // 2, 116, (255, 255, 255), center=True)
            if self.t > 60 and (self.t // 30) % 2:
                self.text(s, "ENTRÉE pour continuer", self.font_s, W // 2, 136, (255, 255, 255), center=True)
        if self.paused and st == "play":
            veil = pygame.Surface((W, H), pygame.SRCALPHA)
            veil.fill((0, 0, 0, 150))
            s.blit(veil, (0, 0))
            self.text(s, "PAUSE", self.font_b, W // 2, H // 2 - 10, (255, 230, 120), center=True)
            self.text(s, "P : reprendre    Échap : menu", self.font_s, W // 2, H // 2 + 22, (255, 255, 255), center=True)

    def iris(self, s, cx, cy, r):
        veil = pygame.Surface((W, H), pygame.SRCALPHA)
        veil.fill((0, 0, 0, 255))
        if r > 0:
            pygame.draw.circle(veil, (0, 0, 0, 0), (cx, cy), r)
        s.blit(veil, (0, 0))

    def draw_transition(self, s):
        """Fin de la course : le cercle se referme sur le heros, puis direction la mine."""
        t = self.t
        if t < 80:
            self.stage.draw(s)
            st = self.stage
            cx = int(st.me.x - st.camx)
            cy = int(st.ground(st.me.x) - st.camy) - 18
            self.iris(s, cx, cy, int(260 * (1 - t / 80.0)))
            return
        s.fill((0, 0, 0))
        if t > 95:
            self.text(s, "Le champion des terrils descend à la mine...", self.font_m, W // 2, 72,
                      (255, 230, 120), center=True)
        if t > 120:
            self.text(s, "Direction : le Bois du Cazier", self.font_m, W // 2, 96, (240, 240, 240), center=True)
            x0, y0 = W // 2 - 10, 150
            pygame.draw.line(s, (90, 100, 120), (x0, y0), (x0 + 10, y0 - 30), 2)
            pygame.draw.line(s, (90, 100, 120), (x0 + 20, y0), (x0 + 10, y0 - 30), 2)
            pygame.draw.line(s, (90, 100, 120), (x0 + 10, y0 - 26), (x0 - 16, y0), 2)
            pygame.draw.circle(s, (90, 100, 120), (x0 + 10, y0 - 30), 5, 1)
        if t > 130 and (t // 30) % 2:
            self.text(s, "ENTRÉE pour continuer", self.font_s, W // 2, 182, (255, 255, 255), center=True)

    def draw_title(self, s):
        cam = self.t * 0.8
        self.draw_background(s, cam)
        gy = 10 * TILE - CAM_Y
        for i in range(-1, W // TILE + 2):
            x = i * TILE - int(cam) % TILE
            s.blit(self.art.tiles["top"], (x, gy))
            s.blit(self.art.tiles["fill"], (x, gy + TILE))
        draw_rider_on_bike(s, 56, gy - 13, self.t * 0.25, self.art.torso)
        draw_mullet(s, 62, gy - 24, -1, self.t, 2.5)
        e_img = pygame.transform.flip(self.art.pigeon[(self.t // 10) % 2], True, False)
        s.blit(e_img, (200 + int(math.sin(self.t * 0.03) * 20), gy - 12))
        s.blit(self.art.beer, (110, gy - 34 + int(math.sin(self.t * 0.1) * 2)))
        s.blit(self.art.beer, (126, gy - 38 + int(math.sin(self.t * 0.1 + 1) * 2)))
        panel = pygame.Surface((W - 40, 131), pygame.SRCALPHA)
        panel.fill((10, 10, 20, 150))
        s.blit(panel, (20, 8))
        self.text(s, "MULET À VÉLO", self.font_b, W // 2, 28, (255, 210, 60), center=True)
        self.text(s, "Les aventures d'un moustachu à Charleroi", self.font_s, W // 2, 48, (230, 230, 240), center=True)
        for i, label in enumerate(LEVEL_MENU):
            x, y = 36 + (i // MENU_ROWS) * 170, 60 + (i % MENU_ROWS) * 13
            sel = i == self.menu_i
            if sel:
                pygame.draw.rect(s, (200, 40, 45), (x - 8, y - 2, 166, 13), border_radius=3)
            self.text(s, label, self.font_s, x, y, (255, 235, 130) if sel else (210, 220, 230))
        keys = "Flèches : choisir le niveau    M : son    P : pause" + ("" if WEB else "    F11 : plein écran")
        self.text(s, keys, self.font_s, W // 2, 131, (170, 180, 195), center=True)
        if (self.t // 30) % 2:
            self.text(s, "ENTRÉE pour jouer", self.font_m, W // 2, 151, (255, 255, 255), center=True)

    def draw_splash(self):
        """Ecran d'ouverture en pleine resolution : l'autocollant sur fond noir."""
        ww, wh = self.window.get_size()
        self.window.fill((0, 0, 0))
        if self._sticker_cache is None or self._sticker_cache[0] != (ww, wh):
            sh = int(wh * 0.70)
            sw = int(self.sticker.get_width() * sh / self.sticker.get_height())
            img = pygame.transform.smoothscale(self.sticker, (sw, sh))
            font = pygame.font.Font(None, max(18, int(wh * 0.075)))
            txt = font.render(SPLASH_TEXT, True, (255, 214, 70))
            self._sticker_cache = ((ww, wh), img, txt)
        _, img, txt = self._sticker_cache
        bob = int(math.sin(self.t * 0.05) * wh * 0.006)
        self.window.blit(img, img.get_rect(midtop=(ww // 2, int(wh * 0.05) + bob)))
        self.window.blit(txt, txt.get_rect(center=(ww // 2, int(wh * 0.86))))
        a = min(1.0, self.t / 40.0, max(0.0, (SPLASH_TIME - self.t) / 40.0))
        if a < 1.0:
            veil = pygame.Surface((ww, wh))
            veil.fill((0, 0, 0))
            veil.set_alpha(int(255 * (1 - a)))
            self.window.blit(veil, (0, 0))
        pygame.display.flip()

    def present(self):
        if getattr(self, "state", None) == "splash" and self.sticker:
            self.draw_splash()
            return
        ww, wh = self.window.get_size()
        sc = min(ww / W, wh / H)
        sw, sh = int(W * sc), int(H * sc)
        if (sw, sh) == (ww, wh):
            pygame.transform.scale(self.canvas, (ww, wh), self.window)
        else:
            self.window.fill((0, 0, 0))
            self.window.blit(pygame.transform.scale(self.canvas, (sw, sh)), ((ww - sw) // 2, (wh - sh) // 2))
        pygame.display.flip()

    def toggle_fullscreen(self):
        self.fullscreen = not self.fullscreen
        if self.fullscreen:
            self.window = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            self.window = pygame.display.set_mode(self.win_size)

    def typing_active(self):
        return self.kind == "race" and self.state == "play"

    # ---------------------------------------------------- boucle principale
    def read_input(self, events):
        inp = Input()
        keys = pygame.key.get_pressed()
        typing = self.typing_active()
        inp.left = keys[pygame.K_LEFT] or (not typing and (keys[pygame.K_q] or keys[pygame.K_a]))
        inp.right = keys[pygame.K_RIGHT] or (not typing and keys[pygame.K_d])
        inp.jump_held = keys[pygame.K_UP] or keys[pygame.K_SPACE] or (not typing and (keys[pygame.K_z] or keys[pygame.K_w]))
        inp.up = keys[pygame.K_UP] or keys[pygame.K_z] or keys[pygame.K_w]
        inp.down = keys[pygame.K_DOWN] or keys[pygame.K_s]
        if self.joy:
            ax = self.joy.get_axis(0) if self.joy.get_numaxes() else 0
            hat = self.joy.get_hat(0) if self.joy.get_numhats() else (0, 0)
            inp.left = inp.left or ax < -0.4 or hat[0] < 0
            inp.right = inp.right or ax > 0.4 or hat[0] > 0
            ay = self.joy.get_axis(1) if self.joy.get_numaxes() > 1 else 0
            inp.up = inp.up or ay < -0.4 or hat[1] > 0
            inp.down = inp.down or ay > 0.4 or hat[1] < 0
            inp.jump_held = inp.jump_held or (self.joy.get_numbuttons() > 0 and self.joy.get_button(0))
        for ev in events:
            if ev.type == pygame.KEYDOWN:
                if typing:
                    if ev.unicode and ev.unicode.isalpha() and ev.key != pygame.K_p and not self.paused:
                        inp.typed.append(ev.unicode)
                    if ev.key == pygame.K_SPACE:
                        inp.space_pressed = True
                    if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        inp.start_pressed = True
                    continue
                if ev.key in (pygame.K_UP, pygame.K_SPACE, pygame.K_z, pygame.K_w):
                    inp.jump_pressed = True
                if ev.key == pygame.K_SPACE:
                    inp.space_pressed = True
                if ev.key in (pygame.K_LEFT, pygame.K_q, pygame.K_a):
                    inp.left_pressed = True
                if ev.key in (pygame.K_RIGHT, pygame.K_d):
                    inp.right_pressed = True
                if ev.key in (pygame.K_UP, pygame.K_z, pygame.K_w):
                    inp.up_pressed = True
                if ev.key in (pygame.K_DOWN, pygame.K_s):
                    inp.down_pressed = True
                for d, chars, kp in ((1, "1&", pygame.K_KP1), (2, "2é", pygame.K_KP2),
                                     (3, '3"', pygame.K_KP3), (4, "4'", pygame.K_KP4)):
                    if (ev.unicode and ev.unicode in chars) or ev.key == kp:
                        inp.digit = d
                if ev.key in (pygame.K_x, pygame.K_LCTRL, pygame.K_RCTRL, pygame.K_c):
                    inp.attack_pressed = True
                if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    inp.start_pressed = True
            elif ev.type == pygame.JOYBUTTONDOWN:
                if ev.button == 0:
                    inp.jump_pressed = True
                    inp.space_pressed = True
                    inp.start_pressed = self.state in ("intro", "clear", "transition", "win", "gameover")
                elif ev.button in (1, 2):
                    inp.attack_pressed = True
                elif ev.button == 7:
                    inp.start_pressed = True
            elif ev.type == pygame.JOYHATMOTION:
                if ev.value[0] < 0:
                    inp.left_pressed = True
                elif ev.value[0] > 0:
                    inp.right_pressed = True
                if ev.value[1] > 0:
                    inp.up_pressed = True
                elif ev.value[1] < 0:
                    inp.down_pressed = True
        return inp

    async def run(self):
        running = True
        while running:
            events = pygame.event.get()
            for ev in events:
                if ev.type == pygame.QUIT:
                    running = False
                elif ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_ESCAPE:
                        if self.state == "title":
                            running = WEB  # dans le navigateur, on ne quitte pas
                        else:
                            self.state = "title"
                            self.paused = False
                            self.t = 0
                    elif ev.key == pygame.K_F11 and not WEB:
                        self.toggle_fullscreen()
                    elif ev.key == pygame.K_p and self.state == "play":
                        self.paused = not self.paused  # P met en pause partout, meme pendant la course
                    elif self.typing_active():
                        pass  # pendant la course, les autres lettres servent a taper "biere"
                    elif ev.key == pygame.K_m:
                        self.audio.toggle_mute()
            inp = self.read_input(events)
            self.update(inp)
            self.draw()
            self.present()
            self.clock.tick(FPS)
            await asyncio.sleep(0)
        pygame.quit()


# ================================================================== AUTO-TEST
def bot_input(g, f):
    inp = Input()
    if g.state == "intro":
        inp.start_pressed = g.t > 32
        return inp
    if g.state in ("clear", "transition"):
        inp.start_pressed = g.t > 140
        return inp
    if g.state != "play":
        return inp
    if g.kind == "plat":
        p = g.player
        inp.right = True
        danger = False
        front = int((p.x + p.w + 14) // TILE)
        if not g.level.solid(front, 10) or g.level.solid(front, 9):
            danger = True
        for o in g.enemies + g.hazards:
            if not o.dead and 0 < o.x - p.x < 46 and abs(o.y - p.y) < 30:
                danger = True
        inp.jump_pressed = (danger and p.on_ground) or random.random() < 0.012
        inp.jump_held = True
        inp.attack_pressed = f % 29 == 3
    elif g.kind == "lanes":
        st = g.stage
        cur = int(round(st.lx))
        bad = {0: 9e9, 1: 9e9, 2: 9e9}
        for o in st.objs:
            z = o["at"] - st.dist
            if o["kind"] == "jet" and -10 < z < 260:
                bad[o["lane"]] = min(bad[o["lane"]], z)
            if o["kind"] in ("ball", "lying") and o["lane"] == cur and 4 < z < 40:
                inp.jump_pressed = True
        best = max(bad, key=lambda L: (bad[L], -abs(L - cur)))
        if bad[cur] < 9e9 and best != st.lane:
            if best < st.lane:
                inp.left_pressed = True
            else:
                inp.right_pressed = True
    elif g.kind == "binche":
        st = g.stage
        risk = [0.0, 0.0, 0.0]
        for o in st.oranges:
            x = o["tx"] if o["u"] < 1 else o["x"]
            if B_HERO - 14 < x < B_HERO + 120:
                risk[o["lane"]] += 2 if x < B_HERO + 70 else 1
        for it in st.items:
            x = it["at"] - st.dist
            if B_HERO - 14 < x < B_HERO + 110:
                risk[it["lane"]] += 2 if it["kind"] == "drum" else -0.3
        best = min(range(3), key=lambda L: (risk[L] + 0.4 * abs(L - st.lane)))
        if abs(st.ly - st.lane) < 0.1 and risk[best] < risk[st.lane] - 0.5:
            inp.up_pressed = best < st.lane
            inp.down_pressed = best > st.lane
        elif any(o["u"] >= 1 and o["lane"] == st.lane and 0 < o["x"] - B_HERO < 34 for o in st.oranges) or any(
                i["kind"] == "drum" and i["lane"] == st.lane and 0 < i["at"] - st.dist - B_HERO < 30 for i in st.items):
            inp.space_pressed = True
    elif g.kind == "drive":
        st = g.stage
        near = [o for o in st.things if o["kind"] == "hole" and -44 < o["x"] - st.dist < 230]
        cost = []
        for y in R_SLOTS:
            c = abs(y - st.y) * 0.02
            for o in near:
                d = o["x"] - st.dist
                if abs(o["y"] - y) < 12:
                    c += 5
                elif d < 45 and min(y, st.y) < o["y"] < max(y, st.y):
                    c += 5
            for o in st.things:
                if o["kind"] == "beer" and 0 < o["x"] - st.dist < 150 and abs(o["y"] - y) < 9:
                    c -= 0.2
            cost.append(c)
        goal = R_SLOTS[cost.index(min(cost))]
        inp.up, inp.down = goal < st.y - 4, goal > st.y + 4
        inp.space_pressed = any(o["kind"] == "pigeon" and not o["fly"] and 0 < o["x"] - st.dist < 180 for o in st.things)
    elif g.kind == "derby":
        st = g.stage
        want = (0.5, 0.5, 0.90 / 1.08)
        if st.talk >= len(st.TALK) and not st.ball and not st.count and abs(st.gauge(st.step) - want[st.step]) < 0.03:
            inp.space_pressed = True
    elif g.kind == "fries":
        st = g.stage
        target = action = None
        for i, b in enumerate(st.baskets):
            if (b["st"] == "bain1" and b["cook"] >= 66) or (b["st"] == "bain2" and b["cook"] >= 72) or b["st"] in ("brule", "gache"):
                target, action = i, "up"
                break
        if target is None:
            for i, b in enumerate(st.baskets):
                if (b["st"] == "repos" and b["rest"] >= 100) or b["st"] in ("tot1", "tot2"):
                    target, action = i, "down"
                    break
        busy = sum(1 for b in st.baskets if b["st"] in ("bain1", "repos", "bain2"))
        if target is None and len(st.ready) + busy < 3:
            for i, b in enumerate(st.baskets):
                if b["st"] == "vide":
                    target, action = i, "down"
                    break
        if target is not None:
            if st.sel < target:
                inp.right_pressed = True
            elif st.sel > target:
                inp.left_pressed = True
            elif action == "up":
                inp.up_pressed = True
            else:
                inp.down_pressed = True
        if st.queue and st.ready:
            want = st.queue[0]["sauce"]
            if st.sauce != want:
                inp.digit = want + 1
            elif f % 3 == 0:
                inp.space_pressed = True
    elif g.kind == "race":
        st = g.stage
        if f % 8 == 0:
            inp.typed.append("bière"[st.idx])
        for sp in st.sups:
            if not sp["taken"] and -30 < sp["x"] - st.me.x < 20:
                inp.space_pressed = True
    return inp


def selftest():
    random.seed(1)
    g = Game()
    out_dir = os.path.dirname(os.path.abspath(__file__))

    def shot(name):
        pygame.image.save(pygame.transform.scale(g.canvas, (W * 3, H * 3)), os.path.join(out_dir, "_shot_%s.png" % name))

    assert g.state == "splash", g.state
    for _ in range(120):
        g.update(Input())
        g.draw()
    g.present()
    pygame.image.save(g.window, os.path.join(out_dir, "_shot_splash.png"))
    for _ in range(SPLASH_TIME):
        g.update(Input())
    assert g.state == "title", g.state
    for _ in range(41):
        g.update(Input())
        g.draw()
    shot("title")
    inp = Input()
    inp.start_pressed = True
    g.update(inp)
    assert g.state == "intro", g.state
    visited = set()
    saved = set()
    max_x = 0
    for f in range(70000):
        g.lives = 9
        g.update(bot_input(g, f))
        g.draw()
        visited.add((g.kind, g.state))
        key = None
        if g.state == "intro" and ("intro", g.kind) not in saved and g.t == 30:
            key = ("intro", g.kind)
        if g.state == "play":
            if g.kind == "plat" and g.theme == "mine":
                tx = int(g.player.x // TILE)
                for name, col in (("surface", 8), ("galerie", 34), ("velo", 90), ("sortie", 186)):
                    if tx == col and ("mine", name) not in saved:
                        key = ("mine", name)
            elif g.kind == "plat" and g.roundabout_x is not None:
                px = g.player.x - g.roundabout_x
                max_x = max(max_x, int(g.player.x // TILE))
                if abs(px) < 20 and ("plat", "rondpoint") not in saved:
                    key = ("plat", "rondpoint")
                elif g.flag_x - g.player.x < 120 and ("plat", "stade") not in saved:
                    key = ("plat", "stade")
            elif g.kind == "lanes" and g.stage.t in (300, 1500) and ("lanes", g.stage.t) not in saved:
                key = ("lanes", g.stage.t)
            elif g.kind in ("binche", "derby", "drive") and g.stage.t in (400, 900) and (g.kind, g.stage.t) not in saved:
                key = (g.kind, g.stage.t)
            elif g.kind == "race" and g.stage.t in (60, 700, 1500) and ("race", g.stage.t) not in saved:
                key = ("race", g.stage.t)
        if g.kind == "plat" and g.pole_bonus is not None:
            max_x = max(max_x, 1000 + g.pole_bonus)
        if g.state == "clear" and g.kind == "plat" and g.t == 60:
            key = ("plat", "clear")
        if key and key not in saved:
            saved.add(key)
            shot("%s_%s" % key)
        if g.state == "win":
            break
    for _ in range(70):
        g.update(Input())
        g.draw()
    shot("win")
    print("etats visites :", sorted(visited))
    print("niveau 1 progression max (tuiles) :", max_x)
    if g.stage and g.kind == "race":
        print("course : place", g.stage.result, "mots", g.stage.words)
    print("bieres :", g.beers, "etat final :", g.state)
    assert g.state == "win", g.state
    # test du bonnet de nain et du game over
    g.load_level(0)
    g.state = "play"
    for _ in range(200):
        g.update(Input())
    for e in g.enemies:
        e.x = g.player.x + 60
        e.active = True
    g.activate_power()
    assert all(e.dead for e in g.enemies if g.camx - 16 < e.x < g.camx + W + 16)
    # le mat : attrape au sommet = 10 bieres + 1 vie ; attrape en bas = petit bonus
    g.load_level(0)
    g.state = "play"
    pl = g.player
    lives0, beers0 = g.lives, g.beers
    pl.x, pl.y = g.pole_x - pl.w, POLE_TOP
    g.update(Input())
    assert g.pole_bonus == 10 and g.lives == lives0 + 1 and g.beers >= beers0 + 10, (g.pole_bonus, g.lives)
    for _ in range(200):
        g.update(Input())
    assert g.state == "clear", g.state
    g.load_level(0)
    g.state = "play"
    pl = g.player
    pl.x, pl.y = g.pole_x - pl.w, POLE_BOTTOM - pl.h
    g.update(Input())
    assert g.pole_bonus is not None and g.pole_bonus < 5, g.pole_bonus
    # l'elan : sauter en roulant vite va plus haut qu'a l'arret
    assert BIKE_JUMP_V - 0.5 * (3.4 - 1.2) < JUMP_V - 0.5 * max(0.0, RUN - 1.2) < JUMP_V
    g.load_level(0)
    g.state = "play"
    # brique tapee par en dessous : la biere posee dessus est ramassee, le pigeon tue
    lv = g.level
    bx, by = 12, 7
    assert lv.tile(bx, by) == "="
    g.pickups.append(Pickup("beer", bx, by - 1))
    pig = Enemy("pigeon", bx, by - 1)
    pig.active = True
    g.enemies.append(pig)
    nb = g.beers
    g.player.power = 0
    g.hit_block(bx, by)
    assert g.beers >= nb + 1 and pig.dead and (bx, by) in g.bumps and lv.tile(bx, by) == "="
    g.player.power = 100
    g.hit_block(bx, by)
    assert lv.tile(bx, by) == "."
    g.player.power = 0
    g.lives = 1
    g.kill_player()
    for _ in range(130):
        g.update(Input())
    assert g.state == "gameover", g.state
    # niveau 2 : perdre ses 3 coeurs => vie perdue
    g.lives = 3
    g.load_level(1)
    g.state = "play"
    for _ in range(3):
        g.stage.inv = 0
        g.stage.hit("jet")
    for _ in range(120):
        g.update(Input())
    assert g.lives == 2 and g.kind == "lanes" and g.state == "intro", (g.lives, g.state)
    # niveau 2 : sauter au bon moment passe au-dessus d'un jet de biere
    g.lives = 3
    g.load_level(1)
    g.state = "play"
    st2 = g.stage
    st2.next_row = 1e9
    st2.objs = [{"kind": "jet", "lane": 1, "at": st2.dist + 60, "done": False, "ph": 0, "side": 1}]
    hearts = st2.hearts
    jumped = False
    for _ in range(60):
        inp = Input()
        z = st2.objs[0]["at"] - st2.dist if st2.objs else 0
        if not jumped and z < 45:
            inp.jump_pressed = True
            jumped = True
        g.update(inp)
    assert st2.hearts == hearts, "le saut aurait du passer au-dessus du jet"
    # niveau 3 : une faute ralentit sans arreter
    g.load_level(2)
    g.state = "play"
    st = g.stage
    st.count = 0
    st.energy = 2.0
    inp = Input()
    inp.typed = ["x"]
    g.update(inp)
    assert st.energy < 1.0 and st.idx == 0
    for _ in range(300):
        g.update(Input())
    assert st.me.v > 0.1
    # les ecrans d'histoire attendent vraiment ENTREE
    g.load_level(6)
    for _ in range(900):
        g.update(Input())
    assert g.state == "intro", g.state
    # niveau 6 : trois oranges = une vie perdue
    g.lives = 3
    g.state = "play"
    for _ in range(3):
        g.stage.inv = 0
        g.stage.hit()
    for _ in range(120):
        g.update(Input())
    assert g.lives == 2 and g.kind == "binche" and g.state == "intro", (g.lives, g.state)
    # menu du titre : fleche bas puis ENTREE lance le niveau 2 ; droite depuis le 1 lance la colonne 2
    for key, expect in (("down_pressed", 1), ("right_pressed", 5), ("up_pressed", 8)):
        g.state, g.menu_i = "title", 0
        inp = Input()
        setattr(inp, key, True)
        g.update(inp)
        inp = Input()
        inp.start_pressed = True
        g.update(inp)
        assert g.level_i == expect and g.state == "intro", (g.level_i, expect)
    # friterie : sortir trop tot oblige a replonger, trop tard oblige a jeter
    g.load_level(5)
    g.state = "play"
    fr = g.stage
    fr.sel = 1
    b = fr.baskets[1]
    b.update(st="bain1", cook=30.0)
    inp = Input()
    inp.up_pressed = True
    fr.update(inp)
    assert b["st"] == "tot1" and abs(b["cook"] - 30) < 1, b
    inp = Input()
    inp.down_pressed = True
    fr.update(inp)
    assert b["st"] == "bain1" and b["cook"] > 30, b
    b.update(st="bain2", cook=95.0)
    inp = Input()
    inp.up_pressed = True
    fr.update(inp)
    assert b["st"] == "gache" and not fr.ready, b
    fr.update(inp)
    assert b["st"] == "vide", b
    # la pause : le jeu s'arrete, puis reprend
    for lvl in (0, 2, 5, 8):
        g.load_level(lvl)
        g.state, g.paused = "play", True
        t0 = g.stage.t if g.stage else g.player.t
        for _ in range(30):
            g.update(Input())
        g.draw()
        assert (g.stage.t if g.stage else g.player.t) == t0, lvl
        g.paused = False
        g.update(Input())
        assert (g.stage.t if g.stage else g.player.t) > t0, lvl
    print("AUTO-TEST OK")


if __name__ == "__main__":
    if SELFTEST:
        selftest()
    else:
        asyncio.run(Game().run())
