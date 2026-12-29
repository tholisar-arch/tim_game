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


# Chaque mesure (6/8) : la melodie en (note MIDI, duree en croches), 0 = silence ; puis un accord par demi-mesure.
CHARLEROI_COUPLET = [
    # releve mesure par mesure sur l'enregistrement donne par l'auteur du jeu
    ([(45, 2), (46, 1), (48, 1), (57, 2)], "F F"),
    ([(53, 4), (52, 1), (53, 1)], "F F"),
    ([(55, 3), (50, 2), (52, 1)], "Gm C7"),
    ([(50, 3), (48, 3)], "Gm C7"),
    ([(45, 2), (46, 1), (48, 1), (57, 2)], "F F"),
    ([(53, 4), (52, 1), (53, 1)], "F F"),
    ([(55, 3), (50, 2), (52, 1)], "Gm C7"),
    ([(50, 3), (48, 2), (48, 1)], "Gm C7"),
    ([(53, 2), (52, 1), (55, 2), (53, 1)], "F C7"),
    ([(57, 6)], "F F"),
    ([(57, 1), (55, 2), (52, 1), (53, 1), (50, 1)], "F Dm"),
    ([(48, 2), (45, 1), (41, 2), (45, 1)], "F F"),
    ([(43, 2), (48, 1), (52, 2), (50, 1)], "C C"),
    ([(48, 6)], "C C"),
    ([(48, 2), (48, 1), (50, 1), (52, 1), (53, 1)], "C7 C7"),
    ([(57, 3), (57, 2), (53, 1)], "F Dm"),
    ([(55, 2), (53, 1), (45, 2), (48, 1)], "C7 F"),
    ([(48, 5), (48, 1)], "C7 C7"),
]
CHARLEROI_REFRAIN = [
    ([(48, 2), (45, 1), (48, 2), (57, 1)], "F F"),
    ([(53, 5), (53, 1)], "F F"),
    ([(55, 2), (53, 1), (50, 2), (52, 1)], "Gm C7"),
    ([(50, 3), (48, 1), (45, 1), (46, 1)], "Gm C7"),
    ([(53, 3), (48, 2), (45, 1)], "F F"),
    ([(41, 3), (45, 3)], "F F"),
    ([(48, 1.5), (48, .5), (48, 1), (53, 2), (55, 1)], "F C7"),
    ([(57, 5), (52, 1)], "F F"),
    ([(53, 2), (55, 2), (55, 1), (57, 1)], "Bb C7"),
    ([(58, 3), (57, 3)], "Bb F"),
    ([(53, 6)], "F F"),
    ([(53, 2), (0, 1), (48, 1), (50, 1), (52, 1)], "F C7"),
]


def gen_music():
    """« Pays de Charleroi » (Jacques Bertrand / Louis Canivez, 1860, domaine public), en valse a 6/8
    facon vieille console : deux mesures d'entree, le couplet, puis le refrain, et on recommence.
    Refrain d'apres un chant libre de droits (Lucien Mahin, Wikimedia Commons, CC BY-SA 4.0)."""
    chords = {"F": (41, (0, 4, 7)), "C": (36, (0, 4, 7)), "C7": (36, (0, 4, 10)), "Bb": (34, (0, 4, 7)),
              "Dm": (38, (0, 3, 7)), "Gm": (43, (0, 3, 7))}
    n = int(RATE * 0.122)  # une double-croche ; une mesure en compte douze
    bars = [([(0, 6)], "F F"), ([(0, 3), (0, 3)], "F C7")] + CHARLEROI_COUPLET + CHARLEROI_REFRAIN
    chorus = len(bars) - len(CHARLEROI_REFRAIN)
    total = len(bars) * 12 * n
    out = [0.0] * total

    def tone(at, size, midi, duty, vol, hold, vib=0.0):
        """Une note en signal carre ajoutee au morceau ; la fin retombe a zero, sans claquement."""
        f, ph, rel = midi_freq(midi) / RATE, 0.0, min(260, size // 3)
        for j in range(size):
            if at + j >= total:
                break
            ph += f * (1 + vib * math.sin(j / 560.0) * min(1.0, j / 5000.0)) if vib else f
            env = min(1.0, j / 70.0, (size - j) / rel) * (hold + (1 - hold) * math.exp(-j / 2600.0))
            out[at + j] += (vol if ph % 1.0 < duty else -vol) * env

    rnd = random.Random(3)
    for b, (notes, names) in enumerate(bars):
        at = b * 12 * n
        for note, beats in notes:  # le chant ; une tierce ou une sixte dessous au refrain
            size = int(beats * 2 * n)
            half = 0 if at - b * 12 * n < 6 * n else 1
            if note:
                tone(at, size, note + 12, 0.25, 0.125, 0.7, 0.006)
                tone(at + int(1.5 * n), size, note + 12, 0.125, 0.026, 0.6)  # un leger echo
                if b >= chorus:
                    root, ivs = chords[names.split()[half]]
                    under = max((m for m in range(note + 2, note + 10) if (m - root) % 12 in ivs), default=0)
                    if under:
                        tone(at, size, under, 0.5, 0.045, 0.6)
            at += size
        for half, name in enumerate(names.split()):
            root, ivs = chords[name]
            start = (b * 12 + half * 6) * n
            low = root if half == 0 or names.split()[0] != name else root + 7 - (12 if root > 38 else 0)
            f, ph = midi_freq(low) / RATE, 0.0
            for j in range(4 * n):  # la basse, en triangle : « poum »
                ph += f
                out[start + j] += (4 * abs(ph % 1.0 - 0.5) - 1) * 0.27 * min(1.0, j / 60.0, (4 * n - j) / 300.0) * math.exp(-j / 9000.0)
            for q in (1, 2):  # « tchac tchac »
                for iv in ivs:
                    tone(start + q * 2 * n, int(1.1 * n), root + 24 + iv, 0.5, 0.026, 0.5)
            for q in range(6):  # l'arpege qui scintille, tres doux
                tone(start + q * n, n, root + 36 + ivs[q % 3], 0.125, 0.017 if b > 1 else 0.034, 0.3)
            ph = 0.0
            for j in range(2 * n):  # la batterie : grosse caisse au premier temps, caisse claire au second
                if half == 0:
                    ph += (150 * math.exp(-j / 700.0) + 45) / RATE
                    out[start + j] += math.sin(2 * math.pi * ph) * 0.34 * math.exp(-j / 1800.0)
                else:
                    out[start + j] += rnd.uniform(-1, 1) * 0.12 * math.exp(-j / 1000.0)
            for q in (2, 4):
                for j in range(700):
                    out[start + q * n + j] += rnd.uniform(-1, 1) * 0.035 * math.exp(-j / 200.0)
    return out


# La musique des niveaux a velo (3 et 18), composee pour le jeu : (note MIDI, duree en croches), huit croches par mesure.
VELO_A = [([(67, 1), (71, 1), (74, 2), (71, 1), (74, 1), (76, 2)], "G G"), ([(74, 2), (71, 1), (67, 1), (64, 3), (0, 1)], "Em Em"),
          ([(64, 1), (67, 1), (72, 2), (67, 1), (72, 1), (76, 2)], "C C"), ([(74, 3), (72, 1), (69, 3), (0, 1)], "D D"),
          ([(67, 1), (71, 1), (74, 2), (71, 1), (74, 1), (79, 2)], "G G"), ([(78, 2), (76, 1), (74, 1), (71, 3), (0, 1)], "Em Em"),
          ([(72, 2), (76, 1), (72, 1), (69, 2), (74, 2)], "Am D"), ([(67, 5), (0, 1), (74, 1), (74, 1)], "G G")]
VELO_B = [([(76, 3), (79, 1), (76, 2), (72, 2)], "C C"), ([(74, 3), (79, 1), (74, 2), (71, 2)], "G G"),
          ([(69, 1), (71, 1), (72, 1), (74, 1), (72, 2), (69, 2)], "D D"), ([(71, 3), (74, 1), (67, 2), (74, 2)], "G G"),
          ([(76, 3), (79, 1), (84, 2), (79, 2)], "C C"), ([(78, 1), (79, 1), (78, 1), (76, 1), (74, 4)], "G Em"),
          ([(73, 2), (76, 2), (79, 2), (76, 2)], "A A"), ([(74, 4), (0, 1), (72, 1), (71, 1), (69, 1)], "D D")]


def gen_velo():
    """Un petit air entrainant facon vieille console, a 132 a la noire, avec la sonnette du velo."""
    chords = {"G": (43, (0, 4, 7)), "Em": (40, (0, 3, 7)), "C": (36, (0, 4, 7)), "D": (38, (0, 4, 7)), "Am": (45, (0, 3, 7)), "A": (45, (0, 4, 7))}
    n = int(RATE * 60 / 132.0 / 2)  # une croche
    bars = VELO_A + VELO_B + VELO_A
    total = len(bars) * 8 * n
    out = [0.0] * total

    def tone(at, size, midi, duty, vol, hold):
        f, ph, rel = midi_freq(midi) / RATE, 0.0, min(260, size // 3)
        for j in range(min(size, total - at)):
            ph += f
            env = min(1.0, j / 60.0, (size - j) / rel) * (hold + (1 - hold) * math.exp(-j / 2400.0))
            out[at + j] += (vol if ph % 1.0 < duty else -vol) * env

    rnd = random.Random(5)
    for b, (notes, names) in enumerate(bars):
        at = b * 8 * n
        for note, d in notes:
            if note:
                tone(at, int(d * n * 0.94), note, 0.25, 0.13, 0.65)
                if b >= 8:  # une deuxieme voix, a la tierce ou a la sixte
                    root, ivs = chords[names.split()[0 if at - b * 8 * n < 4 * n else 1]]
                    under = max((m for m in range(note - 9, note - 2) if (m - root) % 12 in ivs), default=0)
                    if under:
                        tone(at, int(d * n * 0.94), under, 0.5, 0.045, 0.6)
            at += d * n
        for q in range(8):
            root, ivs = chords[names.split()[q // 4]]
            start = (b * 8 + q) * n
            if q % 2 == 0:  # la basse pedale : tonique, quinte
                f, ph = midi_freq(root + (7 if q % 4 else 0)) / RATE, 0.0
                for j in range(int(n * 1.5)):
                    if start + j < total:
                        ph += f
                        out[start + j] += (4 * abs(ph % 1.0 - 0.5) - 1) * 0.26 * min(1.0, j / 50.0, (n * 1.5 - j) / 250.0)
            else:
                for iv in ivs:
                    tone(start, int(n * 0.5), root + 24 + iv, 0.5, 0.028, 0.5)
            ph = 0.0
            for j in range(min(1900, n)):
                if q in (0, 4):
                    ph += (150 * math.exp(-j / 600.0) + 45) / RATE
                    out[start + j] += math.sin(2 * math.pi * ph) * 0.32 * math.exp(-j / 1300.0) * min(1.0, (n - j) / 200.0)
                elif q in (2, 6):
                    out[start + j] += rnd.uniform(-1, 1) * 0.11 * math.exp(-j / 700.0)
                elif j < 600:
                    out[start + j] += rnd.uniform(-1, 1) * 0.035 * math.exp(-j / 160.0)
        if b in (7, 15):  # dring dring !
            for q in (5, 6):
                for j in range(int(n * 0.9)):
                    out[(b * 8 + q) * n + j] += (math.sin(j * 2 * math.pi * 2640 / RATE) + 0.6 * math.sin(j * 2 * math.pi * 3960 / RATE)) * 0.05 * math.exp(-j / 1500.0) * (0.6 + 0.4 * math.sin(j * 2 * math.pi * 24 / RATE)) * min(1.0, j / 40.0)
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
    out["puck"] = synth(900, 500, 0.05, "tri", 0.4, 0.5, 0.6)
    out["tilt"] = synth(300, 60, 0.6, "sq", 0.3, 0.3, 0.6)
    siren = []
    for _ in range(3):
        siren += synth(660, 660, 0.16, "sq", 0.16, 0.4, 0.1) + synth(494, 494, 0.16, "sq", 0.16, 0.4, 0.1)
    out["siren"] = siren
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
    out["music_velo"] = gen_velo()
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
        self.level = 0.55
        self.sounds = {}
        self.music = None
        self.song, self.songs = "music", {}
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
            voices = os.path.join(os.path.dirname(sons_dir or ""), "voix")  # les phrases enregistrees au dictaphone
            if os.path.isdir(voices):
                for fn in os.listdir(voices):
                    if fn.endswith(".wav"):
                        self.sounds["voix_" + fn[:-4]] = pygame.mixer.Sound(os.path.join(voices, fn))
                        self.sounds["voix_" + fn[:-4]].set_volume(0.75)
            songs = os.path.join(os.path.dirname(sons_dir or ""), "chants")  # l'hymne chante par la famille, sur un accompagnement retro
            if os.path.isdir(songs):
                for fn in os.listdir(songs):
                    if fn.endswith(".ogg"):
                        self.sounds["chant_" + fn[:-4]] = pygame.mixer.Sound(os.path.join(songs, fn))
            self.music = self.sounds.pop("music", None)
            self.songs = {"music": self.music, "velo": self.sounds.pop("music_velo", None)}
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

    def sing(self, name):
        """Lance une chanson et renvoie son canal, pour la mettre en pause ou l'arreter."""
        if not self.ok or name not in self.sounds:
            return None
        self.sounds[name].set_volume(0 if self.muted else 1.0)
        return self.sounds[name].play()

    def speak(self, name):
        """Une phrase dite a voix haute ; renvoie sa duree en images (60 par seconde)."""
        for k, snd in self.sounds.items():
            if k.startswith("voix_"):
                snd.stop()
        self.play("voix_" + name)
        snd = self.sounds.get("voix_" + name)
        return int(snd.get_length() * FPS) if snd else 70

    def start_music(self):
        if self.ok and self.music:
            self.music.stop()
            self.music.set_volume(0 if self.muted else self.level)
            self.music.play(loops=-1)

    def choose(self, song):
        """Change la musique de fond, si ce n'est pas deja la bonne."""
        if song == self.song:
            return
        self.song = song
        if self.ok and self.songs.get(song):
            if self.music:
                self.music.stop()
            self.music = self.songs[song]
            self.start_music()

    def set_music(self, level):
        self.level = level
        if self.ok and self.music:
            self.music.set_volume(0 if self.muted else self.level)

    def toggle_mute(self):
        self.muted = not self.muted
        if self.ok and self.music:
            self.music.set_volume(0 if self.muted else self.level)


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
        self.head = sprite(P_HEAD, PAL_PLAYER, 16)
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


def draw_keeper(s, x, y, k, pose, t):
    """Le gardien de but, de face (56 px de haut a l'echelle 1). pose : 0 en garde, -1 / 1 il plonge."""
    big = pygame.Surface((76, 76), pygame.SRCALPHA)
    bk, shirt, dark = (24, 22, 26), (250, 140, 40), (206, 100, 24)
    cx = 38
    bob = int(abs(math.sin(t * 0.22)) * 2) if not pose else 0
    for sd in (-1, 1):  # les jambes flechies, bas et crampons
        pygame.draw.line(big, bk, (cx + sd * 5, 50 + bob), (cx + sd * 10, 72), 8)
        pygame.draw.line(big, SKIN, (cx + sd * 5, 50 + bob), (cx + sd * 8, 60), 5)
        pygame.draw.line(big, (240, 240, 240), (cx + sd * 8, 61), (cx + sd * 10, 69), 5)
        pygame.draw.rect(big, bk, (cx + sd * 10 - 5, 69, 10, 5), border_radius=2)
    pygame.draw.rect(big, bk, (cx - 12, 41 + bob, 24, 13), border_radius=3)  # le short
    pygame.draw.rect(big, (44, 46, 58), (cx - 11, 42 + bob, 22, 11), border_radius=2)
    for sd in (-1, 1):  # les bras ecartes et les gros gants
        hx, hy = (cx + sd * 27, 30 + bob) if not pose else (cx + sd * 12, 5)
        pygame.draw.line(big, bk, (cx + sd * 9, 26 + bob), (hx, hy), 9)
        pygame.draw.line(big, shirt, (cx + sd * 9, 26 + bob), (hx, hy), 6)
        pygame.draw.circle(big, bk, (hx, hy), 7)
        pygame.draw.circle(big, (246, 246, 240), (hx, hy), 5)
        for q in (-2, 1):
            big.fill((90, 190, 110), (hx + q, hy - 4, 1, 8))
    pygame.draw.rect(big, bk, (cx - 13, 21 + bob, 26, 23), border_radius=5)  # le maillot orange, numero 1
    pygame.draw.rect(big, shirt, (cx - 12, 22 + bob, 24, 21), border_radius=4)
    big.fill(dark, (cx - 11, 38 + bob, 22, 4))
    big.fill((250, 250, 250), (cx - 1, 27 + bob, 3, 9))
    big.fill((250, 250, 250), (cx - 3, 28 + bob, 2, 2))
    pygame.draw.circle(big, bk, (cx, 13 + bob), 9)  # la tete, casquette et regard mechant
    pygame.draw.circle(big, SKIN, (cx, 13 + bob), 8)
    pygame.draw.rect(big, (52, 34, 22), (cx - 8, 4 + bob, 16, 5), border_radius=2)
    for sd in (-1, 1):
        big.fill(bk, (cx + sd * 3 - 1, 12 + bob, 2, 3))
        pygame.draw.line(big, bk, (cx + sd * 5, 9 + bob), (cx + sd * 2, 11 + bob))
    big.fill((150, 50, 44), (cx - 3, 18 + bob, 6, 2))
    n = max(4, int(76 * k))
    img = pygame.transform.scale(big, (n, n))
    if pose:  # il se jette sur le cote
        img = pygame.transform.rotate(img, -78 * pose)
        s.blit(img, img.get_rect(midbottom=(int(x + pose * 16 * k), int(y + 14 * k))))
    else:
        s.blit(img, img.get_rect(midbottom=(int(x), int(y + 2 * k))))


class LaneStage:
    LENGTH = 14000
    KEEPER_Z = 30  # le gardien se tient juste devant sa ligne
    name = "Niveau 2 - Le Stade"
    tips = ["Gauche / Droite : changer de voie    Haut / Espace : sauter",
            "Saute ou évite les jets de bière, les ballons et les joueurs au sol !",
            "Au bout : le gardien ! Il te suit, change de voie au dernier moment."]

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
        self.kx, self.dive, self.goal, self.back = 1.0, 0, 0, 0  # le gardien ; goal : le but est marque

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
        if self.goal:  # au fond des filets : on fete ca
            self.goal += 1
            self.speed *= 0.93
            self.dist = min(self.LENGTH + 34, self.dist + self.speed)
            self.jump_h = max(0.0, self.jump_h - 3)
            if self.goal % 14 == 0:
                for _ in range(12):
                    self.parts.append([random.randint(30, W - 30), 40, random.uniform(-2, 2), random.uniform(-1, 1), 60, random.choice([(20, 20, 20), (250, 250, 250), (255, 220, 80)])])
            return "clear" if self.goal > 130 else None
        if self.back:  # repousse par le gardien : on recule, puis on retente sa chance
            self.back -= 1
            self.dist -= 11
            self.kx += clamp(1 - self.kx, -0.05, 0.05)
            return None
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
        zg = self.LENGTH - self.dist
        if zg < 700 and not self.dive:  # le gardien se place devant nous, mais il est un peu lent
            self.kx += clamp(self.lane - self.kx, -0.024, 0.024)
        if zg < 74 and not self.dive:
            side = self.lx - self.kx
            self.dive = 0 if abs(side) < 0.3 else 1 if side > 0 else -1
        if zg <= self.KEEPER_Z:
            if abs(self.lx - self.kx) < 0.62:  # dans ses bras !
                self.inv = 0
                self.hit("gardien")
                self.back, self.dive = (0 if self.over else 46), 0
                self.pops.append(["ARRÊT DU GARDIEN !", CX, PY - 118, 80])
            else:
                self.goal = 1
                self.g.audio.play("crowd")
                self.g.add_beer(3)
                self.pops.append(["BUUUUT !", CX, PY - 100, 120])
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
            dg = self.LENGTH - wz
            if dg < 330:  # la surface de reparation, la ligne de but, et la piste derriere
                if dg < -46:
                    surf.fill((150, 72, 50) if int(wz / 90) % 2 else (138, 64, 44), (0, y, W, 1))
                    continue
                wide = 2.2 + 2.0 / s  # epaisseur d'une ligne, vue de loin
                if abs(dg - 320) < wide or abs(dg - 130) < wide or abs(dg) < wide:
                    e = (108 if abs(dg) < wide else 104 if dg > 200 else 88) * s
                    surf.fill((240, 240, 240), (int(CX - e) + ox, y, int(2 * e), 1))
                elif 0 < dg < 130:
                    for e in (-88, 88):
                        surf.fill((240, 240, 240), (int(CX + e * s) + ox, y, max(1, int(3 * s)), 1))
                for e in (-104, 104):
                    if 0 < dg < 320:
                        surf.fill((240, 240, 240), (int(CX + e * s) + ox, y, max(1, int(3 * s)), 1))
                if abs(dg - 215) < 3.5:  # le point de penalty
                    surf.fill((240, 240, 240), (int(CX - 5 * s) + ox, y, max(1, int(10 * s)), 1))
                continue
            lw = max(1, int(2 * s))
            for edge in (-96, 96):
                surf.fill((240, 240, 240), (int(CX + edge * s) + ox, y, lw, 1))
            if int(wz / 40) % 2 == 0:
                for sep in (-32, 32):
                    surf.fill((225, 225, 225), (int(CX + sep * s) + ox, y, lw, 1))
        # cage d'arrivee
        zg = self.LENGTH - self.dist
        items = [(o["at"] - self.dist, o) for o in self.objs]
        if -60 < zg < SPAWN_Z + 400:
            items += [(zg + 46, {"kind": "net"}), (zg, {"kind": "goal"}), (zg - self.KEEPER_Z, {"kind": "keeper"}), (zg + 150, {"kind": "boards"})]
        items = [it for it in items if -40 < it[0] <= SPAWN_Z + 400]
        items.sort(key=lambda it: -it[0])
        player_drawn = False
        for z, o in items:
            if z < (18 if o["kind"] == "goal" else 0) and not player_drawn:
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
        if kind in ("goal", "net", "boards", "keeper"):
            if z < -DCAM + 12:
                return
            self.draw_goal(surf, kind, s, y, ox)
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

    GW, GH = 98, 76  # demi-largeur et hauteur du but

    def draw_goal(self, surf, kind, s, y, ox):
        """Le vrai but : poteaux ronds, filet qui tombe derriere, et les panneaux au fond."""
        g = self.g
        cx = CX + ox
        if kind == "keeper":
            draw_keeper(surf, cx + (self.kx - 1) * LANE_W * s, y, s * 0.95, self.dive, self.t)
            return
        if kind == "boards":
            h = int(26 * s)
            for k in range(-9, 10):
                r = pygame.Rect(int(cx + (k * 74 - 37) * s), int(y - h), int(74 * s) + 1, h)
                surf.fill((24, 24, 28) if k % 2 else (242, 242, 240), r)
                if s > 0.3:
                    lab = g.font_s.render("CHARLEROI" if k % 2 else "BIÈRE", False, (250, 250, 250) if k % 2 else (200, 30, 40))
                    lab = pygame.transform.scale(lab, (int(lab.get_width() * s), int(lab.get_height() * s)))
                    surf.blit(lab, lab.get_rect(center=r.center))
            return
        w, h = self.GW * s, self.GH * s
        if kind == "goal":
            pw = max(2, int(5 * s))
            for x0 in (cx - w, cx + w - pw):  # les poteaux : contour, blanc, ombre
                surf.fill((60, 64, 72), (int(x0) - 1, int(y - h) - 1, pw + 2, int(h) + 2))
                surf.fill((250, 250, 250), (int(x0), int(y - h), pw, int(h) + 1))
                surf.fill((186, 192, 204), (int(x0) + pw - max(1, pw // 3), int(y - h), max(1, pw // 3), int(h) + 1))
            surf.fill((60, 64, 72), (int(cx - w) - 1, int(y - h) - 1, int(2 * w) + 2, pw + 2))
            surf.fill((250, 250, 250), (int(cx - w), int(y - h), int(2 * w), pw))
            surf.fill((186, 192, 204), (int(cx - w), int(y - h) + pw - max(1, pw // 3), int(2 * w), max(1, pw // 3)))
            return
        # le filet : le fond, plus loin et plus bas que la barre, puis les cotes et le dessus
        zg = self.LENGTH - self.dist
        s1, y1 = proj(max(zg, -DCAM + 14))
        fw, fh = self.GW * s1, self.GH * s1
        w, h = self.GW * 0.97 * s, self.GH * 0.80 * s
        bulge = math.sin(min(self.goal, 40) * 0.35) * 8 * s if self.goal else 0
        net, far = (222, 226, 234), (176, 186, 196)

        def mesh(a, b, c, d, n, m, col):
            """Un quadrillage entre quatre coins (a-b en haut, d-c en bas)."""
            for k in range(n + 1):
                u = k / float(n)
                p = (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)
                q = (d[0] + (c[0] - d[0]) * u, d[1] + (c[1] - d[1]) * u)
                pygame.draw.line(surf, col, p, q)
            for k in range(m + 1):
                u = k / float(m)
                p = (a[0] + (d[0] - a[0]) * u, a[1] + (d[1] - a[1]) * u)
                q = (b[0] + (c[0] - b[0]) * u, b[1] + (c[1] - b[1]) * u)
                pygame.draw.line(surf, col, p, q)
        dense = 1 if s > 0.45 else 2
        bl, br = (cx - w, y - h - bulge), (cx + w, y - h - bulge)
        mesh(bl, br, (cx + w, y), (cx - w, y), 24 // dense, 10 // dense, far)
        if zg > -60:
            mesh((cx - fw, y1 - fh), (cx + fw, y1 - fh), br, bl, 24 // dense, 4 // dense, net)
            for sd in (-1, 1):
                mesh((cx + sd * fw, y1 - fh), (cx + sd * w, y - h - bulge), (cx + sd * w, y), (cx + sd * fw, y1), 4 // dense, 10 // dense, net)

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


def draw_beer_fan(surf, x, feet, t, beer, given):
    """Un supporter zebre au bord du chemin, de la taille des coureurs ; feet(dx) = hauteur du sol sous chaque pied."""
    k, wh, bk = (30, 25, 25), (246, 246, 244), (26, 26, 32)
    fl, fr = feet(-3), feet(3)
    hip = min(fl, fr) - 10
    for dx, fy in ((-3, fl), (3, fr)):  # chaque pied touche la route, meme en pente
        pygame.draw.line(surf, k, (x + dx // 2, hip), (x + dx, fy - 2), 4)
        pygame.draw.line(surf, (62, 88, 150), (x + dx // 2, hip), (x + dx, fy - 2), 2)
        surf.fill(k, (x + dx - 3, fy - 2, 6, 3))
        surf.fill(wh, (x + dx - 2, fy - 2, 4, 1))
    top = hip - 11
    jump = int(math.sin(t * 0.2) * 1.5)
    pygame.draw.line(surf, k, (x + 4, top + 3), (x + 8, top - 5 - jump), 4)  # un bras leve : allez !
    pygame.draw.line(surf, SKIN, (x + 4, top + 3), (x + 8, top - 5 - jump), 2)
    pygame.draw.rect(surf, k, (x - 6, top, 12, 13), border_radius=2)  # la vareuse
    for i in range(5):
        surf.fill(bk if i % 2 else wh, (x - 5 + i * 2, top + 1, 2, 11))
    hx, hy = (x - 10, top + 3) if not given else (x - 7, top + 9)
    pygame.draw.line(surf, k, (x - 4, top + 3), (hx, hy), 4)  # l'autre tend la biere
    pygame.draw.line(surf, SKIN, (x - 4, top + 3), (hx, hy), 2)
    pygame.draw.circle(surf, k, (x, top - 4), 5)
    pygame.draw.circle(surf, SKIN, (x, top - 4), 4)
    pygame.draw.rect(surf, (96, 58, 30), (x - 4, top - 9, 9, 4), border_radius=2)  # les cheveux
    surf.fill(k, (x - 3, top - 5, 1, 2))
    surf.fill(k, (x, top - 5, 1, 2))
    surf.fill((150, 70, 60), (x - 3, top - 2, 3, 1))
    if not given:
        surf.blit(beer, (hx - 7, hy - 8))
    return top - 12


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
                head = draw_beer_fan(surf, sx, lambda d, wx=sp["x"]: int(self.ground(wx + d) - cy) + 1, self.t, g.art.beer, sp["taken"])
                if not sp["taken"]:
                    near = -40 < sp["x"] - self.me.x < 24
                    if near and (self.t // 8) % 2:
                        g.text(surf, "ESPACE !", g.font_m, sx - 10, head - 6, (255, 240, 80), center=True)
                else:
                    g.text(surf, "Santé !", g.font_s, sx, head - 4, (255, 255, 255), center=True)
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


def draw_old_car(surf, x, y, t, wheel, torso, bump=0.0, honk=False, wind=1.8, driver=True):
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
    if driver:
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
    if driver:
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
    SEED = 8
    SIGN = "Bières ! %d km"
    HELLO = "Santé !"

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
        self.rnd = random.Random(self.SEED)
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
                self.pops.append([self.HELLO, CAR_X + 130, self.y + 40, 110, (255, 235, 120)])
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
                lab = g.font_s.render(self.SIGN % mark, False, (250, 250, 250))
                r = lab.get_rect(center=(x, 92)).inflate(10, 6)
                pygame.draw.rect(surf, (30, 80, 170), r, border_radius=3)
                pygame.draw.rect(surf, (245, 245, 245), r, 1, border_radius=3)
                surf.blit(lab, lab.get_rect(center=r.center))
        if cafe < W + 100:
            self.draw_goal(surf, int(cafe))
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

    def draw_goal(self, surf, x):
        draw_cafe(surf, x, 130, self.t, self.g.font_sign, self.g.font_s)

    def draw_car(self, surf):
        y = int(self.y)
        pygame.draw.ellipse(surf, (62, 62, 68), (CAR_X - 46, y - 4, 84, 8))
        if self.inv and (self.inv // 5) % 2 and not self.over:
            return
        draw_old_car(surf, CAR_X, y, self.t if self.speed > 0.2 else 0, self.wheel, self.g.art.torso,
                     self.bump, self.honk > 8, 0.5 + self.speed * 0.45)


# ================================================================== LA SUITE : outils communs
class StageBase:
    """Ce que partagent les niveaux 9 a 32 : textes qui montent, eclats, bandeau du haut."""
    name = ""
    tips = []

    def __init__(self, game):
        self.g = game
        self.t = 0
        self.parts, self.pops = [], []
        self.hearts = 3
        self.over = 0
        self.rnd = random.Random(21)

    def pop(self, text, x, y, col=(255, 255, 255), life=60):
        self.pops.append([text, x, y, life, col])

    def spray(self, x, y, col, n=12, sp=2.2):
        for _ in range(n):
            a = random.uniform(0, 2 * math.pi)
            v = random.uniform(0.4, sp)
            self.parts.append([x, y, math.cos(a) * v, math.sin(a) * v - 1, random.randint(16, 32), col])

    def live(self):
        """Vrai tant que le jeu n'affiche pas deja « NIVEAU TERMINE »."""
        return self.g.state == "play"

    def tick(self):
        self.t += 1
        for p in self.parts:
            p[0] += p[2]
            p[1] += p[3]
            p[3] += 0.14
            p[4] -= 1
        self.parts = [p for p in self.parts if p[4] > 0]
        for p in self.pops:
            p[2] -= 0.35
            p[3] -= 1
        self.pops = [p for p in self.pops if p[3] > 0]

    def draw_fx(self, surf):
        g = self.g
        for p in self.parts:
            surf.fill(p[5], (int(p[0]), int(p[1]), 2, 2))
        for p in self.pops:
            half = g.font_m.size(p[0])[0] // 2 + 4
            g.text(surf, p[0], g.font_m, int(clamp(p[1], half, max(half, W - half))), int(max(26, p[2])), p[4], center=True)

    def draw_hud(self, surf, right="", hearts=True):
        g = self.g
        surf.blit(g.art.beer, (5, 4))
        g.text(surf, "x %d" % g.beers, g.font_m, 18, 4, (255, 240, 180))
        if hearts:
            for i in range(3):
                surf.blit(g.art.heart if i < self.hearts else g.art.heart_empty, (66 + i * 9, 7))
            g.text(surf, "VIES %d" % g.lives, g.font_s, 98, 6, (255, 255, 255))
        if right:
            g.text(surf, right, g.font_s, W - 4 - g.font_s.size(right)[0], 6, (255, 255, 255))


def draw_bubble(surf, font, lines, x, y, tipx, tipy):
    """Une bulle de bande dessinee centree en x, bas en y, dont la pointe vise (tipx, tipy)."""
    w = max(font.size(ln)[0] for ln in lines) + 14
    h = 13 * len(lines) + 8
    r = pygame.Rect(int(clamp(x - w // 2, 3, W - 3 - w)), y - h, w, h)
    bx = clamp(tipx, r.left + 10, r.right - 10)
    for grow, col in ((1, (20, 20, 24)), (0, (252, 252, 246))):
        pygame.draw.polygon(surf, col, [(bx - 5 - grow, r.bottom - 2), (bx + 5 + grow, r.bottom - 2), (tipx, tipy + grow)])
        pygame.draw.rect(surf, col, r.inflate(grow * 2, grow * 2), border_radius=5)
    for i, ln in enumerate(lines):
        img = font.render(ln, False, (24, 24, 28))
        surf.blit(img, img.get_rect(center=(r.centerx, r.top + 11 + i * 13)))


def draw_mug_bar(surf, x, y, w, v, t, flip=False):
    """Jauge de vie : une grande biere couchee qui se vide, avec sa mousse et ses bulles."""
    h = 13
    pygame.draw.rect(surf, (235, 238, 245), (x - 2, y - 2, w + 4, h + 4), 2, border_radius=4)
    surf.fill((50, 34, 26), (x, y, w, h))
    n = int(w * clamp(v, 0, 1))
    left = x + w - n if flip else x
    if n > 0:
        surf.fill((236, 170, 40), (left, y, n, h))
        surf.fill((252, 206, 88), (left, y + 1, n, 3))
        for k in range(9):  # les bulles qui montent
            bx = left + (k * 37 + t // 3) % max(1, n)
            surf.fill((255, 238, 170), (bx, y + h - 2 - (t // 2 + k * 5) % (h - 2), 1, 1))
        fx = left - 1 if flip else left + n - 3
        surf.fill((255, 252, 240), (fx, y, 4, h))  # la mousse, au bord
        surf.fill((255, 252, 240), (fx + (-2 if flip else 3), y + 3 + (t // 10) % 3, 2, 4))
    hx = x - 8 if not flip else x + w + 2
    pygame.draw.rect(surf, (235, 238, 245), (hx, y + 2, 7, 9), 2, border_radius=3)  # l'anse


# ================================================================== NIVEAU 9 : LE BAR
def make_bar_room():
    """Le bruin cafe : lambris, bar, bouteilles, miroirs, sol en damier."""
    s = pygame.Surface((W, H))
    rnd = random.Random(5)
    s.fill((92, 58, 40))
    for x in range(0, W, 16):
        pygame.draw.line(s, (76, 46, 32), (x, 20), (x, 150))
    s.fill((60, 36, 26), (0, 100, W, 3))
    for i in range(3):  # les etageres et leurs bouteilles
        y = 52 + i * 17
        s.fill((52, 32, 24), (118, y, 148, 3))
        x = 122
        while x < 260:
            c = rnd.choice([(70, 130, 70), (150, 90, 40), (190, 60, 50), (210, 180, 90), (90, 120, 170)])
            h = rnd.randint(8, 12)
            s.fill(c, (x, y - h, 5, h))
            s.fill(c, (x + 1, y - h - 3, 3, 3))
            s.fill((240, 235, 220), (x, y - h // 2 - 1, 5, 3))
            x += rnd.randint(7, 11)
    pygame.draw.rect(s, (120, 72, 44), (100, 108, 184, 44))  # le comptoir
    pygame.draw.rect(s, (168, 108, 62), (94, 103, 196, 7), border_radius=2)
    for x in range(108, 280, 28):
        pygame.draw.rect(s, (98, 58, 36), (x, 116, 20, 30), 1)
    for x in (150, 162, 174):  # la pompe a biere
        s.fill((205, 205, 212), (x, 90, 3, 14))
        s.fill((30, 30, 34), (x - 1, 85, 5, 7))
    s.fill((205, 205, 212), (146, 96, 36, 3))
    for x, c in ((24, (235, 232, 220)), (318, (235, 232, 220))):  # affiches
        pygame.draw.rect(s, (44, 28, 22), (x - 2, 34, 48, 58))
        s.fill(c, (x, 36, 44, 54))
    for k in range(6):  # l'echarpe du Sporting encadree
        s.fill((24, 24, 28) if k % 2 else (250, 250, 250), (27 + k * 6, 44, 6, 36))
    pygame.draw.circle(s, (230, 165, 45), (340, 62), 14)
    s.fill((255, 252, 240), (326, 44, 28, 8))
    for r in range(5):  # damier en perspective
        y0, y1 = 152 + int(64 * (r / 5.0) ** 1.4), 152 + int(64 * ((r + 1) / 5.0) ** 1.4)
        for c in range(-14, 15):
            f0, f1 = 14 + 26 * r / 5.0, 14 + 26 * (r + 1) / 5.0
            col = (196, 182, 152) if (r + c) % 2 else (104, 52, 44)
            pygame.draw.polygon(s, col, [(CX + c * f0, y0), (CX + (c + 1) * f0, y0), (CX + (c + 1) * f1, y1), (CX + c * f1, y1)])
    for x in (60, CX, W - 60):  # lampes
        pygame.draw.line(s, (30, 24, 22), (x, 0), (x, 24))
        pygame.draw.polygon(s, (40, 110, 70), [(x - 13, 32), (x + 13, 32), (x + 5, 23), (x - 5, 23)])
        s.fill((255, 236, 160), (x - 9, 32, 18, 2))
    return s


def limb(surf, a, b, c, col, w=5):
    """Un membre en deux segments, avec son contour sombre."""
    k = (32, 24, 24)
    pygame.draw.lines(surf, k, False, [a, b, c], w + 2)
    for p in (a, b, c):
        pygame.draw.circle(surf, k, (int(p[0]), int(p[1])), (w + 2) // 2)
    pygame.draw.lines(surf, col, False, [a, b, c], w)
    for p in (a, b, c):
        pygame.draw.circle(surf, col, (int(p[0]), int(p[1])), max(1, w // 2))


def draw_fighter(surf, who, x, y, facing, pose, k, t, art):
    """Un bagarreur d'environ 66 px (x = milieu, y = au sol). pose + avancement k (0..1)."""
    s = pygame.Surface((130, 96), pygame.SRCALPHA)
    ox, gy = 52, 92
    hero = who == "hero"
    dark = (32, 24, 24)
    pants = (38, 44, 78) if hero else (74, 86, 122)
    skin = SKIN if hero else (232, 176, 142)
    bob = math.sin(t * 0.14) * 1.4 if pose in ("idle", "walk") else math.sin(t * 0.05) * 0.7 if pose == "calm" else 0
    lean = {"punch": 6, "kick": -6, "hit": -7, "block": -3, "bike": 3, "shove": 12}.get(pose, 0) * (math.sin(math.pi * min(1, k)) if pose != "block" else 1)
    hip = (ox, gy - 27 + (5 if pose == "block" else 0))
    sho = (ox + lean, gy - 48 + bob + (6 if pose == "block" else 0))
    step = math.sin(t * 0.3) * 7 if pose == "walk" else math.sin(t * 0.16) * 8 if pose == "stroll" else 0
    # jambes
    back = [(hip[0] - 3, hip[1]), (ox - 7 - step * 0.5, gy - 15), (ox - 10 - step, gy - 2)]
    front = [(hip[0] + 3, hip[1]), (ox + 10 + step * 0.5, gy - 15), (ox + 8 + step, gy - 2)]
    ext = math.sin(math.pi * min(1.0, k))
    if pose in ("calm", "stroll"):  # debout, tranquille : les jambes droites
        back = [(hip[0] - 3, hip[1]), (ox - 4 - step * 0.4, gy - 15), (ox - 6 - step, gy - 2)]
        front = [(hip[0] + 3, hip[1]), (ox + 5 + step * 0.6, gy - 15), (ox + 3 + step, gy - 2)]
    if pose == "kick":
        front = [(hip[0] + 3, hip[1]), (ox + 14, gy - 32 - 4 * ext), (ox + 16 + 28 * ext, gy - 32 - 10 * ext)]
    elif pose == "jump":
        back = [(hip[0] - 3, hip[1]), (ox - 9, gy - 17), (ox - 13, gy - 9)]
        front = [(hip[0] + 3, hip[1]), (ox + 12, gy - 21), (ox + 7, gy - 10)]
    for leg in (back, front):
        limb(s, leg[0], leg[1], leg[2], pants, 7)
        if hero:
            limb(s, ((leg[1][0] + leg[2][0]) / 2, (leg[1][1] + leg[2][1]) / 2), leg[2], leg[2], (232, 178, 138), 5)
        pygame.draw.rect(s, dark, (int(leg[2][0]) - 5, int(leg[2][1]) - 3, 14, 6), border_radius=2)
        pygame.draw.rect(s, (238, 238, 238) if hero else (120, 70, 40), (int(leg[2][0]) - 4, int(leg[2][1]) - 2, 12, 4), border_radius=1)
    # bras arriere
    guard = (sho[0] + 13, sho[1] + 4)
    if pose == "block":
        guard = (sho[0] + 12, sho[1] - 8)
    elif pose in ("calm", "stroll"):
        guard = (sho[0] - 6 + step * 0.7, sho[1] + 23)
    elif pose == "shove":
        guard = (sho[0] + 12 + 10 * ext, sho[1] + 6)
    limb(s, (sho[0] - 5, sho[1] + 3), (sho[0] + 1, sho[1] + 13), guard, skin, 5)
    # torse
    body = pygame.Rect(0, 0, 23, 27)
    body.midtop = (int((sho[0] + hip[0]) / 2), int(sho[1]) - 1)
    pygame.draw.rect(s, dark, body.inflate(2, 2), border_radius=5)
    if hero:  # maillot zebre
        for i in range(7):
            s.fill((246, 246, 244) if i % 2 == 0 else (24, 24, 28), (body.left + 1 + i * 3, body.top + 1, 3, 25))
    else:  # marcel douteux et petit ventre a biere
        pygame.draw.rect(s, (226, 222, 206), body, border_radius=5)
        pygame.draw.ellipse(s, (226, 222, 206), (body.left + 7, body.top + 10, 21, 17))
        pygame.draw.arc(s, dark, (body.left + 7, body.top + 10, 21, 17), -1.4, 1.2, 1)
        s.fill((196, 178, 130), (body.left + 9, body.top + 15, 5, 3))
        s.fill((190, 140, 70), (body.left + 14, body.top + 6, 3, 2))
        s.fill(skin, (body.left + 7, body.top, 9, 4))
    # tete
    hx, hy = int(sho[0] + 1 + lean * 0.4), int(sho[1]) - 9
    if hero:
        head = pygame.transform.scale(art.head, (32, 18))
        draw_mullet(s, hx - 12, hy - 1, -1, t, 0.9)
        s.blit(head, (hx - 15, hy - 11))
    else:
        pygame.draw.circle(s, dark, (hx, hy), 10)
        pygame.draw.circle(s, skin, (hx, hy), 9)
        pygame.draw.circle(s, dark, (hx - 4, hy + 1), 3)
        pygame.draw.circle(s, skin, (hx - 4, hy + 1), 2)
        pygame.draw.circle(s, (222, 120, 100), (hx + 10, hy), 3)  # le nez rouge
        for i in range(4):  # trois cheveux au vent
            pygame.draw.line(s, (90, 84, 80), (hx - 6 + i * 3, hy - 8), (hx - 10 + i * 3, hy - 13 + i % 2), 1)
        s.fill((90, 84, 80), (hx - 9, hy - 4, 3, 5))
        s.fill((250, 250, 250), (hx + 3, hy - 4, 4, 3))
        s.fill(dark, (hx + 5, hy - 4, 2, 3))
        pygame.draw.line(s, dark, (hx + 1, hy - 7), (hx + 7, hy - 5), 2)
        pygame.draw.rect(s, (70, 20, 24), (hx + 1, hy + 3, 8, 4))  # la bouche : il manque des dents
        s.fill((245, 235, 190), (hx + 2, hy + 3, 2, 2))
        s.fill((245, 235, 190), (hx + 7, hy + 3, 1, 2))
        for i in range(8):
            s.fill((150, 130, 120), (hx - 3 + (i * 5) % 11, hy + 7 - (i % 2), 1, 1))
        if pose != "hit":  # la clope au bec
            pygame.draw.line(s, (250, 250, 250), (hx + 8, hy + 5), (hx + 14, hy + 7), 2)
            s.fill((255, 120, 40), (hx + 14, hy + 6, 2, 2))
            for i in range(3):
                a = (t * 0.03 + i * 0.33) % 1.0
                pygame.draw.circle(s, (190, 190, 196, int(150 * (1 - a))), (int(hx + 15 + math.sin(t * 0.05 + i) * 3), int(hy + 4 - a * 20)), 1 + int(a * 2))
        if pose == "hit":
            s.fill(dark, (hx + 2, hy + 2, 7, 6))
    # bras avant
    sh = (sho[0] + 6, sho[1] + 4)
    fist = (sho[0] + 18, sho[1] + 1 + bob)
    if pose == "punch":
        fist = (sho[0] + 14 + 28 * ext, sho[1] - 1)
    elif pose == "hit":
        fist = (sho[0] + 12, sho[1] + 15)
    elif pose == "block":
        fist = (sho[0] + 13, sho[1] - 3)
    elif pose in ("calm", "stroll"):  # les bras le long du corps
        fist = (sho[0] + 9 - step * 0.7, sho[1] + 22 + bob)
    elif pose == "shove":
        fist = (sho[0] + 14 + 14 * ext, sho[1] + 5)
    elif pose == "win":
        fist = (sho[0] + 12, sho[1] - 24)
    elif pose == "bike":
        fist = (sho[0] + 18, sho[1] - 8 + 14 * k)
    elbow = ((sh[0] + fist[0]) / 2, (sh[1] + fist[1]) / 2 + (6 if pose != "punch" else 6 * (1 - ext)))
    limb(s, sh, elbow, fist, skin, 5)
    pygame.draw.circle(s, dark, (int(fist[0]), int(fist[1])), 5)
    pygame.draw.circle(s, skin, (int(fist[0]), int(fist[1])), 4)
    if pose == "bike":  # le velo tourne comme une massue
        big = pygame.Surface((48, 48), pygame.SRCALPHA)
        big.blit(pygame.transform.scale(art.bike, (48, 30)), (0, 9))
        big = pygame.transform.rotate(big, 100 - 150 * min(1.0, k * 1.3))
        s.blit(big, big.get_rect(center=(int(fist[0] + 6 + 20 * min(1.0, k)), int(fist[1] - 20 + 34 * min(1.0, k * 1.3)))))
    if pose == "ko":
        s = pygame.transform.rotate(s, 88)
        if facing < 0:
            s = pygame.transform.flip(s, True, False)
        surf.blit(s, s.get_rect(midbottom=(int(x), int(y) + 34)))
        return
    if facing < 0:
        s = pygame.transform.flip(s, True, False)
    surf.blit(s, (int(x) - (ox if facing > 0 else 130 - ox), int(y) - gy))


def draw_fry_man(surf, x, y, t, k, seed=3):
    """Le resultat de la Barakility : un grand cornet de frites, avec sa clope et ses yeux etonnes."""
    h = int(58 * k)
    if h < 4:
        return
    s = pygame.Surface((60, 74), pygame.SRCALPHA)
    rnd = random.Random(seed)
    for _ in range(17):
        fx, ln, a = rnd.randint(12, 48), rnd.randint(18, 30), rnd.uniform(-0.35, 0.35)
        x2, y2 = fx + math.sin(a) * ln, 36 - math.cos(a) * ln
        pygame.draw.line(s, (150, 96, 20), (fx, 38), (x2, y2), 6)
        pygame.draw.line(s, (240, 184, 58), (fx, 38), (x2, y2), 4)
        pygame.draw.line(s, (255, 222, 118), (fx - 1, 37), (x2 - 1, y2 + 1), 1)
    pygame.draw.polygon(s, (34, 26, 26), [(6, 33), (54, 33), (37, 73), (23, 73)])
    pygame.draw.polygon(s, (248, 244, 232), [(8, 35), (52, 35), (36, 71), (24, 71)])
    pygame.draw.polygon(s, (222, 218, 206), [(38, 35), (52, 35), (36, 71), (31, 71)])  # un cornet de papier blanc
    pygame.draw.line(s, (206, 200, 186), (38, 35), (31, 71))
    for ex in (22, 34):
        pygame.draw.circle(s, (255, 255, 255), (ex, 45), 5)
        pygame.draw.circle(s, (24, 24, 28), (ex, 45), 5, 1)
        pygame.draw.circle(s, (24, 24, 28), (ex + int(math.sin(t * 0.1) * 2), 46), 2)
    pygame.draw.rect(s, (70, 20, 24), (24, 54, 10, 4))
    s.fill((245, 235, 190), (25, 54, 2, 2))
    pygame.draw.line(s, (250, 250, 250), (33, 56), (41, 58), 2)
    s.fill((255, 120, 40), (41, 57, 2, 2))
    s = pygame.transform.scale(s, (60, max(2, int(74 * k))))
    surf.blit(s, s.get_rect(midbottom=(int(x), int(y))))


def make_cup_empty():
    """Une chope vide (12x13)."""
    s = pygame.Surface((13, 13), pygame.SRCALPHA)
    pygame.draw.rect(s, (28, 22, 24), (0, 0, 9, 13), border_radius=2)
    s.fill((206, 224, 236), (1, 1, 7, 11))
    s.fill((244, 250, 255), (2, 2, 1, 8))
    pygame.draw.rect(s, (28, 22, 24), (8, 3, 5, 7), 1, border_radius=2)
    return s


class Cam3D:
    """Une petite camera : transforme un point du bar (x a droite, y au fond, z en haut) en point de l'ecran."""

    def __init__(self, eye, target, focal, center):
        d = [target[i] - eye[i] for i in range(3)]
        n = math.sqrt(sum(v * v for v in d))
        self.f = [v / n for v in d]
        h = math.hypot(self.f[0], self.f[1])
        self.r = (self.f[1] / h, -self.f[0] / h, 0.0)
        self.u = (-self.f[2] * self.f[0] / h, -self.f[2] * self.f[1] / h, h)
        self.eye, self.focal, self.center = eye, focal, center
        self.push = self.roll = 0.0  # la machine bousculee : glissee et penchee

    def at(self, x, y, z):
        x, z = x + self.push + z * self.roll, z - x * self.roll * 0.6
        v = (x - self.eye[0], y - self.eye[1], z - self.eye[2])
        depth = sum(a * b for a, b in zip(v, self.f))
        k = self.focal / depth
        return (self.center[0] + sum(a * b for a, b in zip(v, self.r)) * k, self.center[1] - sum(a * b for a, b in zip(v, self.u)) * k)


def draw_hero_back(surf, x, feet, t, hurt=0.0, drink=1.0):
    """Le heros vu de dos (92 px), tranquille, une biere a la main gauche. hurt : bouscule ; drink : ce qui reste dans la chope."""
    k = (28, 22, 24)
    lean = int(-9 * hurt)
    for sx in (-10, 3):  # jambes, chaussettes, baskets
        pygame.draw.rect(surf, k, (x + sx - 1, feet - 34, 10, 31))
        pygame.draw.rect(surf, (232, 178, 138), (x + sx, feet - 34, 8, 22))
        surf.fill((206, 150, 112), (x + sx + 5, feet - 32, 2, 18))
        surf.fill((240, 240, 240), (x + sx, feet - 13, 8, 8))
        pygame.draw.rect(surf, k, (x + sx - 2, feet - 6, 12, 7), border_radius=2)
        surf.fill((226, 226, 230), (x + sx - 1, feet - 5, 10, 4))
    pygame.draw.rect(surf, k, (x - 13 + lean // 3, feet - 46, 27, 20), border_radius=3)  # le short
    pygame.draw.rect(surf, (35, 40, 72), (x - 12 + lean // 3, feet - 45, 25, 18), border_radius=2)
    surf.fill((24, 28, 54), (x + lean // 3, feet - 36, 1, 9))
    top = feet - 74
    bx = x + lean
    # le bras droit, pose sur le bord de la machine (ou en l'air quand on le bouscule)
    hand = (bx + 27, top + 22) if hurt < 0.1 else (bx + 24, top + 2 - int(8 * hurt))
    for w, c in ((9, k), (7, SKIN)):
        pygame.draw.lines(surf, c, False, [(bx + 12, top + 6), (bx + 21, top + 17), hand], w)
    pygame.draw.circle(surf, SKIN, hand, 4)
    # la vareuse zebree, de dos
    pygame.draw.polygon(surf, k, [(bx - 16, top + 1), (bx + 16, top + 1), (bx + 15 - lean // 3, top + 32), (bx - 14 - lean // 3, top + 32)])
    for i in range(7):
        c = (246, 246, 244) if i % 2 == 0 else (24, 24, 28)
        a, b = bx - 15 + i * 30 // 7, bx - 15 + (i + 1) * 30 // 7
        pygame.draw.polygon(surf, c, [(a, top + 2), (b, top + 2), (b - 1 - lean // 3, top + 31), (a + 1 - lean // 3, top + 31)])
    # le bras gauche et la chope
    sip = max(0.0, math.sin(t * 0.02) - 0.75) * 4 if hurt < 0.05 and drink > 0.9 else 0.0
    mug = (bx - 27, top + 16 - int(sip * 10) - int(10 * hurt))
    for w, c in ((9, k), (7, SKIN)):
        pygame.draw.lines(surf, c, False, [(bx - 12, top + 6), (bx - 20, top + 21 - int(sip * 6)), mug], w)
    m = pygame.Surface((22, 24), pygame.SRCALPHA)
    pygame.draw.rect(m, k, (2, 3, 15, 19), border_radius=2)
    pygame.draw.rect(m, (214, 230, 240), (3, 4, 13, 17))
    n = int(15 * drink)
    if n:
        m.fill((240, 176, 40), (4, 20 - n, 11, n))
        m.fill((255, 252, 240), (3, 18 - n, 13, 4))
    pygame.draw.rect(m, k, (16, 8, 5, 9), 1, border_radius=2)
    m = pygame.transform.rotate(m, 75 * hurt)
    surf.blit(m, m.get_rect(center=(mug[0], mug[1] - 7)))
    pygame.draw.circle(surf, SKIN, (mug[0] + 3, mug[1] - 4), 4)
    # la tete de dos : la casquette, et le mulet qui tombe sur les epaules
    hy = top - 9
    pygame.draw.circle(surf, k, (bx, hy), 13)
    pygame.draw.circle(surf, SKIN, (bx - 11, hy + 2), 3)
    pygame.draw.circle(surf, SKIN, (bx + 11, hy + 2), 3)
    pygame.draw.circle(surf, HAIR_DK, (bx, hy), 12)
    for i in range(11):
        sway = math.sin(t * 0.06 + i * 0.8) * 1.5 + hurt * 9
        pygame.draw.line(surf, HAIR if i % 2 else HAIR_DK, (bx - 10 + i * 2, hy + 2), (bx - 12 + i * 2.4 + sway, top + 13 + (i * 5) % 6), 3)
    pygame.draw.rect(surf, k, (bx - 14, hy - 15, 28, 15), border_top_left_radius=12, border_top_right_radius=12)
    pygame.draw.rect(surf, (40, 90, 200), (bx - 13, hy - 14, 26, 13), border_top_left_radius=11, border_top_right_radius=11)
    pygame.draw.line(surf, (30, 70, 165), (bx, hy - 13), (bx, hy - 5))
    pygame.draw.ellipse(surf, HAIR_DK, (bx - 5, hy - 5, 10, 6))  # l'ouverture de la casquette
    surf.fill((30, 70, 165), (bx - 13, hy - 2, 26, 2))


BINGO_HOLES = [(149 + c * 20 + (r % 2) * 10, 62 + r * 23) for r in range(5) for c in range(5)]


class BarStage(StageBase):
    name = "Niveau 9 - Le bar"
    tips = ["Une petite partie de bingo ? ESPACE : lancer la bille.",
            "Bagarre : Gauche/Droite bouger, Haut sauter, Bas se protéger",
            "ESPACE : poing  X : pied  C : vélo. Étourdi ? Touche-le vite !"]
    TALK = [("dede", "Oups... Tilt, m'fi !"), ("hero", "Hé ! T'as renversé m'bière, té !"),
            ("dede", "Et alors ? T'as un problème ?"), ("hero", "Nondédjeu ! On n'touche pas à m'bière !")]
    TOUGH = 0.6   # Dede encaisse bien : nos coups lui font moins mal
    WALK_IN = 78  # le temps que Dede met a arriver
    GROUND = 200

    def __init__(self, game):
        super().__init__(game)
        self.phase, self.pt = "bingo", 0
        self.power = 0.0
        self.charging = False
        self.ball = None
        self.shots = 0
        self.lit = set()
        self.tilt = 0
        self.talk = 0
        self.shake = 0
        self.stop = 0
        self.a = {"who": "hero", "x": 110.0, "y": 0.0, "vy": 0.0, "f": 1, "hp": 100.0, "pose": "idle", "k": 0.0, "hit": False, "bike": 0, "push": 0.0}
        self.b = {"who": "dede", "x": 280.0, "y": 0.0, "vy": 0.0, "f": -1, "hp": 100.0, "pose": "idle", "k": 0.0, "hit": False, "bike": 0, "push": 0.0}
        self.think = 40
        self.want = 0
        self.guard = 0
        self.frite = 0.0
        self.buffer, self.run, self.combo, self.angry = None, 0.0, 0, 0
        self.views = {}

    # --------------------------------------------- le bingo
    def update_bingo(self, inp):
        g = self.g
        if self.tilt:
            self.tilt += 1
            if self.tilt == 9:  # la biere vole
                g.audio.play("splash")
                for c in ((240, 176, 40), (255, 236, 170), (255, 252, 240)):
                    self.spray(56, 132, c, 14, 3.4)
            if self.tilt > 170 or self.tilt > 70 and (inp.space_pressed or inp.start_pressed):
                self.phase, self.pt = "talk", 0
            return
        if self.ball is None:
            if inp.space_pressed:
                self.charging = True
            if self.charging:
                self.power = min(1.0, self.power + 0.02)
                if not inp.jump_held or self.power >= 1.0:  # on lache : la bille part
                    self.charging = False
                    self.ball = {"x": 262.0, "y": 176.0, "vx": 0.0, "vy": -4.6 - 2.2 * self.power, "in": False, "age": 0}
                    self.power = 0.0
                    self.shots += 1
                    g.audio.play("swing")
            return
        b = self.ball
        b["age"] += 1
        if not b["in"]:  # dans le couloir de lancement, puis l'arc du haut
            b["y"] += b["vy"]
            b["vy"] += 0.05
            if b["y"] < 46 or b["vy"] > -0.4:
                b["in"] = True
                b["vx"], b["vy"] = random.uniform(-3.2, -1.2), 0.2
                b["y"] = max(46.0, min(b["y"], 60.0))
            return
        b["vy"] += 0.045
        b["x"] += b["vx"]
        b["y"] += b["vy"]
        if b["x"] < 142 or b["x"] > 248:
            b["x"] = clamp(b["x"], 142, 248)
            b["vx"] *= -0.7
        if self.shots >= 2 and b["y"] > 92 and b["age"] >= self.WALK_IN:  # le lascar arrive et bouscule la machine
            self.tilt = 1
            self.shake = 40
            g.audio.play("tilt")
            g.audio.play("hit")
            return
        if b["y"] > 138:  # la derniere rangee attire la bille
            hx = min((h[0] for h in BINGO_HOLES[20:]), key=lambda x: abs(x - b["x"]))
            b["vx"] = b["vx"] * 0.8 + (hx - b["x"]) * 0.12
        for i, (hx, hy) in enumerate(BINGO_HOLES):
            dx, dy = b["x"] - hx, b["y"] - hy
            d = math.hypot(dx, dy)
            if self.shots < 2 and d < 4.5 and (abs(b["vy"]) < 1.0 or hy > 140):
                self.lit.add(i)
                self.ball = None
                g.add_beer(3)
                g.audio.play("bell")
                self.pop("Le %d ! +3 bières" % (i + 1), 195, 50, (255, 230, 90), 80)
                return
            if d < 7.5 and d > 0:  # il rebondit sur les ressorts autour du trou
                nx, ny = dx / d, dy / d
                vn = b["vx"] * nx + b["vy"] * ny
                if vn < 0:
                    b["vx"] -= 1.55 * vn * nx
                    b["vy"] -= 1.55 * vn * ny
                    b["vx"] += random.uniform(-0.35, 0.35)
                    if b["age"] % 4 == 0:
                        g.audio.play("key")
        if self.shots >= 2 and b["y"] > 150:  # Dede arrive : la bille danse encore un peu
            b["vy"] = -1.6
        if b["y"] > 176:  # perdue en bas : on la rejoue
            self.ball = None
            self.shots = max(1, self.shots)
            self.pop("Raté !", 195, 120, (255, 200, 150), 50)

    # --------------------------------------------- la bagarre
    MOVES = {"punch": (13, 5, 40, 4.0), "kick": (17, 7, 47, 6.0), "bike": (28, 12, 58, 14.0)}  # duree, impact, portee, degats

    def attack(self, f, move):
        """Lance un coup. Le heros peut enchainer des que son coup precedent a touche."""
        chain = f["who"] == "hero" and f["pose"] in self.MOVES and f["hit"] and f["k"] > 0.55
        if f["pose"] in ("punch", "kick", "bike", "hit", "ko") and not chain:
            return False
        o = self.b if f is self.a else self.a
        f["f"] = 1 if o["x"] > f["x"] else -1
        f["pose"], f["k"], f["hit"] = move, 0.0, False
        self.g.audio.play("swing")
        return True

    def step_fighter(self, f, o, walk, block):
        busy = f["pose"] in self.MOVES or f["pose"] in ("hit", "ko")
        if f["y"] > 0 or f["vy"] > 0:
            f["y"] += f["vy"]
            f["vy"] -= 0.42
            if f["y"] <= 0:
                f["y"], f["vy"] = 0.0, 0.0
        f["x"] += f["push"]
        f["push"] *= 0.82
        if f["bike"]:
            f["bike"] -= 1
        if f["pose"] in self.MOVES:
            dur, when, reach, dmg = self.MOVES[f["pose"]]
            hero = f["who"] == "hero"
            if hero and not f["hit"]:  # il bondit sur l'adversaire : le coup touche toujours
                f["f"] = 1 if o["x"] > f["x"] else -1
                gap = abs(o["x"] - f["x"]) - (reach - 4)
                if gap > 0:
                    f["x"] += f["f"] * min(13.0, gap)
                near = gap <= 14
            else:
                near = True
            if near or f["k"] * dur < when - 1:
                f["k"] += 1.0 / (dur if hero else dur * 1.55)  # Dede est plus lent : on voit venir ses coups
            if not f["hit"] and near and f["k"] * dur >= when:
                f["hit"] = True
                d = (o["x"] - f["x"]) * f["f"]
                if hero or 0 < d < reach and abs(f["y"] - o["y"]) < 34 and o["pose"] != "ko":
                    self.land(f, o, dmg)
            if f["k"] >= 1:
                f["pose"], f["k"] = "idle", 0.0
        elif f["pose"] == "hit":
            f["k"] += 1.0 / (10 if f["who"] == "hero" else 16)
            if f["k"] >= 1:
                f["pose"], f["k"] = "idle", 0.0
        if not busy:
            f["f"] = 1 if o["x"] > f["x"] else -1
            if block and f["y"] <= 0:
                f["pose"] = "block"
            else:
                f["x"] += walk
                f["pose"] = "jump" if f["y"] > 0 else ("walk" if walk else "idle")
        f["x"] = clamp(f["x"], 26, W - 26)

    def land(self, f, o, dmg):
        g = self.g
        if self.phase == "dizzy":  # touche pendant qu'il voit des etoiles : BARAKILITY !
            self.phase, self.pt, self.stop = "barak", 81, 0
            f["y"] = 0.0
            return
        x = (f["x"] + o["x"]) / 2
        y = self.GROUND - 44 - o["y"]
        if o["pose"] == "block" and o["f"] == -f["f"]:
            o["hp"] -= dmg * 0.18
            o["push"] = f["f"] * 1.6
            g.audio.play("block")
            self.spray(x, y, (220, 220, 230), 6)
        else:
            o["hp"] -= dmg * (self.TOUGH if f["who"] == "hero" else 1.7)
            if o["who"] == "dede":
                self.combo += 1
            if self.angry and o["who"] == "dede":  # fache, il encaisse sans broncher
                pass
            else:
                o["pose"], o["k"] = "hit", 0.0
            if self.combo >= 4 and o["who"] == "dede":  # trop de coups a la suite : il se fache et riposte
                self.combo, self.angry, self.think = 0, 80, 6
                self.pop("Grrr !", o["x"], 118, (255, 120, 90), 40)
            o["push"] = f["f"] * (1.8 if dmg < 10 else 5.0)
            g.audio.play("hit" if dmg < 10 else "stomp")
            self.spray(x, y, (250, 200, 70), 14, 3)
            self.stop = 2 if dmg < 10 else 6
            self.shake = 3 if dmg < 10 else 12
            words = ["Paf !", "Bardaf !", "Clatch !", "Ouille !"] if dmg < 10 else ["COUP DE VÉLO !"]
            self.pops = []
            self.pop(self.rnd.choice(words), x, y - 26, (255, 235, 120), 34)
        o["hp"] = max(0.0, o["hp"])
        if o["hp"] <= 0:
            o["pose"], o["k"] = "ko", 0.0
            if o["who"] == "dede":
                self.phase, self.pt = "dizzy", 0
                o["pose"], self.buffer = "hit", None
                g.audio.play("bell")
            else:
                self.phase, self.pt = "lost", 0
                g.audio.play("die")

    def hero_moves(self, inp):
        """Les touches du heros ; un coup demande un peu trop tot part des que possible."""
        a, b = self.a, self.b
        if inp.space_pressed:
            self.buffer = ["punch", 14]
        elif inp.attack_pressed:
            self.buffer = ["kick", 14]
        elif inp.bike_pressed:
            if a["bike"] == 0:
                self.buffer = ["bike", 14]
            else:
                self.pop("Le vélo n'est pas prêt !", a["x"], 120, (220, 220, 230), 30)
        if self.stop:
            return
        if inp.up_pressed and a["y"] <= 0 and a["pose"] in ("idle", "walk"):
            a["vy"] = 6.2
            a["y"] = 0.1
            self.g.audio.play("jump")
        if self.buffer:
            if self.attack(a, self.buffer[0]):
                if self.buffer[0] == "bike":
                    a["bike"] = 220
                self.buffer = None
            else:
                self.buffer[1] -= 1
                if self.buffer[1] <= 0:
                    self.buffer = None
        self.run += clamp((int(inp.right) - int(inp.left)) * 2.9 - self.run, -0.6, 0.6)
        self.step_fighter(a, b, self.run if abs(self.run) > 0.3 else 0, inp.down)

    def update_dizzy(self, inp):
        """Cinq secondes : Dede voit des etoiles. Si on le touche, c'est la Barakility !"""
        b = self.b
        b["y"], b["f"] = 0.0, (1 if self.a["x"] > b["x"] else -1)
        self.hero_moves(inp)
        if self.stop:
            self.stop -= 1
            return
        if self.phase == "dizzy":
            b["pose"], b["k"] = "hit", 0.5 + 0.3 * math.sin(self.t * 0.1)
            b["x"] = clamp(b["x"] + b["push"] + math.sin(self.t * 0.05) * 0.3, 40, W - 40)
            b["push"] *= 0.8
            if self.pt > 5 * FPS:  # trop tard : il tombe tout seul
                self.phase, self.pt = "ko", 0
                b["pose"] = "ko"
                self.g.audio.play("stomp")

    def update_fight(self, inp):
        a, b = self.a, self.b
        if self.angry:
            self.angry -= 1
        self.hero_moves(inp)
        if self.stop:
            self.stop -= 1
            return
        # l'adversaire : il s'approche, frappe, se protege parfois
        self.think -= 1
        d = abs(a["x"] - b["x"])
        if self.think <= 0:
            tired = b["hp"] < 35
            self.think = self.rnd.randint(18, 34) - (6 if tired else 0)
            r = self.rnd.random()
            self.want, self.guard = 0, 0
            if d > 48:
                self.want = 1 if r < 0.85 else 0
            elif r < 0.46:
                self.attack(b, "punch")
            elif r < 0.74:
                self.attack(b, "kick")
            elif r < 0.88:  # il se protege
                self.guard = 1
                self.think = 26
            elif r < 0.94:
                self.want = -1
        walk = self.want * 1.95 * (1 if a["x"] > b["x"] else -1)
        if self.want > 0 and d < 38:
            walk = 0
        self.step_fighter(b, a, walk, bool(self.guard))
        if self.phase == "fight" and abs(a["x"] - b["x"]) < 34 and a["y"] < 30:  # on ne se traverse pas
            s = 1 if a["x"] < b["x"] else -1
            a["x"] = clamp(a["x"] - s * 1.8, 26, W - 26)
            b["x"] = clamp(b["x"] + s * 1.8, 26, W - 26)

    def update(self, inp):
        g = self.g
        self.tick()
        self.pt += 1
        if self.shake:
            self.shake -= 1
        if self.phase == "bingo":
            self.update_bingo(inp)
        elif self.phase == "talk":
            if self.pt > 15 and (inp.space_pressed or inp.start_pressed):  # on lit a son rythme
                self.talk += 1
                self.pt = 0
                g.audio.play("key")
                if self.talk >= len(self.TALK):
                    self.phase = "ready"
        elif self.phase == "ready":
            if self.pt == 1:
                g.audio.play("bell")
            if self.pt > 80:
                self.phase, self.pt = "fight", 0
        elif self.phase == "fight":
            self.update_fight(inp)
        elif self.phase == "barak":  # automatique : le heros le touche, et pouf, des frites
            a, b = self.a, self.b
            a["y"] = b["y"] = 0
            if self.pt < 70:
                b["pose"], b["k"] = "hit", 0.5
                side = 1 if b["x"] > a["x"] else -1
                a["f"] = side
                goal = clamp(b["x"] - side * 40, 30, W - 30)
                a["x"] += clamp(goal - a["x"], -2, 2)
                a["pose"] = "walk" if abs(goal - a["x"]) > 1 else "idle"
            elif self.pt < 95:
                a["pose"], a["k"] = "punch", (self.pt - 70) / 25.0
                if self.pt == 82:
                    g.audio.play("power")
                    g.audio.play("splash")
                    self.shake = 26
                    for _ in range(4):
                        self.spray(b["x"], self.GROUND - 34, self.rnd.choice([(250, 220, 90), (255, 250, 230), (240, 180, 50)]), 20, 4)
            else:
                a["pose"], a["k"] = "win", 0
                side = 1 if a["x"] < b["x"] else -1  # il laisse la place au cornet
                b["x"] = clamp(b["x"], 60, W - 60)
                a["x"] += clamp(b["x"] - side * 48 - a["x"], -2.5, 2.5)
                self.frite = min(1.0, self.frite + 0.05)
                if self.pt == 120:
                    g.audio.play("crowd")
            if self.pt > 330 or (self.pt > 170 and inp.start_pressed):
                return "clear"
        elif self.phase == "dizzy":
            self.update_dizzy(inp)
        elif self.phase == "ko":
            self.a["y"], self.a["pose"], self.a["k"] = 0.0, "win", 0
            if self.pt > 170:
                return "clear"
        elif self.phase == "lost" and self.pt > 120:
            return "dead"
        return None

    def draw(self, surf):
        g = self.g
        if self.phase == "bingo":
            self.draw_bingo(surf)
            return
        if not hasattr(g.art, "bar"):
            g.art.bar = make_bar_room()
        sx = random.randint(-3, 3) if self.shake else 0
        surf.blit(g.art.bar, (sx, 0))
        a, b, gy = self.a, self.b, self.GROUND
        if self.phase in ("talk", "ready", "fight", "dizzy"):  # la biere renversee, par terre
            pygame.draw.ellipse(surf, (206, 150, 48), (52 + sx, gy + 3, 54, 8))
            pygame.draw.ellipse(surf, (255, 244, 210), (60 + sx, gy + 5, 28, 3))
        for f in (a, b):
            pygame.draw.ellipse(surf, (60, 34, 30), (int(f["x"]) - 18 + sx, gy - 3, 36, 7))
        calm = self.phase == "talk"  # on discute d'abord, on se bat apres
        if self.phase == "barak" and self.pt >= 82:
            draw_fry_man(surf, b["x"], gy, self.t, self.frite)
        else:
            draw_fighter(surf, "dede", b["x"] + sx, gy - b["y"], b["f"], "calm" if calm else b["pose"], b["k"], self.t, g.art)
        draw_fighter(surf, "hero", a["x"] + sx, gy - a["y"], a["f"], "calm" if calm else a["pose"], a["k"], self.t, g.art)
        if calm:  # sa chope vide, a l'envers
            mug = pygame.transform.flip(make_cup_empty(), False, True)
            surf.blit(mug, (int(a["x"]) + 6, gy - 28))
        if self.phase == "dizzy":  # les etoiles tournent autour de sa tete
            for k in range(5):
                q = self.t * 0.12 + k * 1.257
                x, y = b["x"] + math.cos(q) * 17, gy - 74 + math.sin(q) * 5
                pts = [(x + math.cos(j * math.pi / 5 - 1.57) * (4 if j % 2 == 0 else 1.7), y + math.sin(j * math.pi / 5 - 1.57) * (4 if j % 2 == 0 else 1.7)) for j in range(10)]
                pygame.draw.polygon(surf, (255, 232, 90), pts)
        if self.phase != "talk":
            draw_mug_bar(surf, 16, 8, 140, a["hp"] / 100.0, self.t)
            draw_mug_bar(surf, W - 156, 8, 140, b["hp"] / 100.0, self.t, True)
            g.text(surf, "MULET", g.font_s, 16, 25, (255, 240, 180))
            g.text(surf, "DÉDÉ LA CLOPE", g.font_s, W - 16 - g.font_s.size("DÉDÉ LA CLOPE")[0], 25, (255, 240, 180))
            ready = 1 - a["bike"] / 260.0
            surf.fill((30, 26, 30), (62, 28, 50, 5))
            surf.fill((120, 220, 120) if ready >= 1 else (200, 60, 60), (63, 29, int(48 * ready), 3))
            surf.blit(pygame.transform.scale(g.art.bike, (16, 10)), (116, 25))
        self.draw_fx(surf)
        if self.phase == "talk" and self.talk < len(self.TALK):
            who, line = self.TALK[self.talk]
            f = a if who == "hero" else b
            draw_bubble(surf, g.font_m, [line], f["x"], 108, f["x"], 122)
            g.text(surf, "ENTRÉE : continuer", g.font_s, W // 2, 208, (255, 255, 255), center=True)
        elif self.phase == "ready":
            g.text(surf, "BAGARRE !" if self.pt > 40 else "En garde...", g.font_b, W // 2, 84, (255, 220, 80), center=True)
        elif self.phase == "barak" and self.pt > 100 and self.live():
            col = [(255, 220, 60), (255, 160, 40), (255, 250, 210)][(self.t // 6) % 3]
            g.text(surf, "BARAKILITY !", g.font_b, W // 2, 66, col, center=True)
            g.text(surf, "Une grande frite, une !", g.font_m, W // 2, 92, (255, 255, 255), center=True)
        elif self.phase == "dizzy":
            if (self.t // 8) % 3:
                g.text(surf, "TOUCHE-LE !", g.font_b, W // 2, 62, (255, 220, 60), center=True)
            surf.fill((30, 26, 30), (W // 2 - 61, 80, 122, 6))
            surf.fill((255, 160, 50), (W // 2 - 60, 81, int(120 * max(0.0, 1 - self.pt / (5.0 * FPS))), 4))
        elif self.phase == "ko" and self.live():
            g.text(surf, "K.O. !", g.font_b, W // 2, 66, (255, 220, 80), center=True)
            g.text(surf, "Trop tard pour la Barakility...", g.font_m, W // 2, 92, (255, 255, 255), center=True)
        elif self.phase == "lost":
            g.text(surf, "K.O...", g.font_b, W // 2, 84, (255, 110, 100), center=True)

    def draw_machine(self, cam, top, field, X, D, dead, t):
        """Le bar et la machine a bingo, sur une image a part."""
        g, P, k = self.g, cam.at, (24, 16, 18)
        if not hasattr(g.art, "bar"):
            g.art.bar = make_bar_room()
        surf = pygame.Surface((W, H))
        surf.blit(g.art.bar, (0, 0))
        veil = pygame.Surface((W, H), pygame.SRCALPHA)
        veil.fill((10, 6, 10, 90))
        surf.blit(veil, (0, 0))

        def quad(col, *pts, line=k):
            pts = [P(*p) for p in pts]
            pygame.draw.polygon(surf, col, pts)
            if line:
                pygame.draw.polygon(surf, line, pts, 1)

        # l'ombre et les pieds
        shadow = pygame.Surface((W, H), pygame.SRCALPHA)
        pygame.draw.polygon(shadow, (0, 0, 0, 90), [P(-X - 6, -4, 0), P(X + 16, -4, 0), P(X + 16, D + 8, 0), P(-X, D + 8, 0)])
        surf.blit(shadow, (0, 0))
        for x, y in ((-X + 5, D - 6), (X - 5, D - 6), (-X + 5, 5), (X - 5, 5)):
            a, b = P(x, y, 40), P(x, y, 0)
            pygame.draw.line(surf, k, a, b, 6)
            pygame.draw.line(surf, (196, 200, 210), a, b, 3)
        # le flanc droit, la face avant
        quad((112, 26, 36), (X, 0, 38), (X, D, 46), (X, D, top(D)), (X, 0, top(0)))
        quad((214, 172, 66), (X, 12, 50), (X, D - 14, 58), (X, D - 14, 64), (X, 12, 56), line=None)
        quad((152, 36, 46), (-X, 0, 38), (X, 0, 38), (X, 0, top(0)), (-X, 0, top(0)))
        quad((60, 22, 30), (-14, 0, 44), (14, 0, 44), (14, 0, 60), (-14, 0, 60))  # le monnayeur
        for q in (-6, 6):
            a = P(q, 0, 53)
            surf.fill((236, 200, 90), (int(a[0]) - 1, int(a[1]) - 3, 2, 6))
        # le fronton lumineux, au fond
        z0, z1 = top(D) - 4, 178
        quad((86, 20, 30), (X - 2, D - 6, z0), (X - 2, D + 16, z0), (X - 2, D + 16, z1), (X - 2, D - 6, z1))
        quad((176, 60, 60), (-X + 2, D - 6, z1), (X - 2, D - 6, z1), (X - 2, D + 16, z1), (-X + 2, D + 16, z1))
        quad((236, 190, 70), (-X + 2, D - 6, z0), (X - 2, D - 6, z0), (X - 2, D - 6, z1), (-X + 2, D - 6, z1))
        quad((58, 18, 34) if dead else (120, 30, 44), (-X + 5, D - 7, z0 + 3), (X - 5, D - 7, z0 + 3), (X - 5, D - 7, z1 - 3), (-X + 5, D - 7, z1 - 3))
        c = P(0, D - 7, z1 - 13)
        g.text(surf, "BINGO", g.font_big, int(c[0]), int(c[1]), (110, 90, 80) if dead else (255, 230, 90), center=True)
        for i in range(len(BINGO_HOLES)):
            zx, zz = -36 + (i % 5) * 18, z1 - 31 - (i // 5) * 12.5
            on = i in self.lit and not dead
            quad((255, 230, 90) if on else (70, 26, 36), (zx - 8, D - 8, zz - 5.4), (zx + 8, D - 8, zz - 5.4), (zx + 8, D - 8, zz + 5.4), (zx - 8, D - 8, zz + 5.4), line=None)
            c = P(zx, D - 8, zz)
            g.text(surf, str(i + 1), g.font_s, int(c[0]) + 1, int(c[1]) + 1, (40, 24, 20) if on else (214, 170, 150), center=True, shadow=False)
        for q in range(9):
            c = P(-40 + q * 10, D - 8, z1 - 5)
            pygame.draw.circle(surf, (255, 246, 170) if not dead and (q + t // 8) % 3 == 0 else (130, 80, 44), (int(c[0]), int(c[1])), 1)

        # le plateau, sous sa vitre
        quad((104, 62, 38), (-X, 0, top(0)), (X, 0, top(0)), (X, D - 6, top(D - 6)), (-X, D - 6, top(D - 6)))
        pygame.draw.polygon(surf, (30, 92, 84), [field(136, 184), field(268, 184), field(268, 34), field(136, 34)])
        for q in range(6):
            pygame.draw.line(surf, (44, 112, 102), field(140 + q * 22, 36), field(150 + q * 20, 182))
        for i, (hx, hy) in enumerate(BINGO_HOLES):
            c = field(hx, hy)
            r = 4 + (hy - 62) // 46
            pygame.draw.ellipse(surf, (236, 200, 90), (c[0] - r - 1, c[1] - r * 0.7 - 1, 2 * r + 3, r * 1.4 + 3))
            pygame.draw.ellipse(surf, (12, 20, 22), (c[0] - r, c[1] - r * 0.7, 2 * r + 1, r * 1.4 + 1))
            if i in self.lit:
                pygame.draw.circle(surf, (214, 218, 228), (int(c[0]), int(c[1])), max(2, r - 1))
        pygame.draw.line(surf, (222, 210, 170), field(254, 60), field(254, 182), 2)
        glass = pygame.Surface((W, H), pygame.SRCALPHA)  # deux reflets sur la vitre
        for a0, a1 in ((150, 172), (180, 188)):
            pygame.draw.polygon(glass, (255, 255, 255, 26), [field(a0, 184), field(a1, 184), field(a1 + 34, 34), field(a0 + 34, 34)])
        surf.blit(glass, (0, 0))
        for a, e in (((-X, 0), (-X, D - 6)), ((X, 0), (X, D - 6)), ((-X, 0), (X, 0))):  # les rebords chromes
            p0, p1 = P(a[0], a[1], top(a[1]) + 2), P(e[0], e[1], top(e[1]) + 2)
            pygame.draw.line(surf, k, p0, p1, 6)
            pygame.draw.line(surf, (206, 210, 220), p0, p1, 4)
            pygame.draw.line(surf, (250, 252, 255), p0, p1, 1)
        return surf

    def draw_bingo(self, surf):
        """Le bingo en 3D, vu par-dessus l'epaule du heros ; Dede arrive par la droite et bouscule tout."""
        g = self.g
        tl, t = self.tilt, self.t
        dead = tl > 0
        hurt = 0.0
        if dead:  # le choc, puis tout retombe doucement
            hurt = min(1.0, tl / 7.0) * max(0.25, 1 - max(0, tl - 26) / 60.0)
        cam = Cam3D((58.0, -205.0, 214.0), (6.0, 62.0, 78.0), 262.0, (206, 112))
        cam.push = -13.0 * min(1.0, tl / 6.0) + (random.uniform(-2, 2) if self.shake else 0) if dead else 0.0
        cam.push = float(round(cam.push))
        cam.roll = round(-0.07 * hurt, 2) if tl < 60 else 0.0
        P = cam.at
        k = (24, 16, 18)
        X, D = 52, 128

        def top(y):  # la hauteur du plateau, qui monte vers le fond
            return 66 + y * 0.17

        def field(x, y, up=0.0):  # du plateau de jeu a la 3D
            dy = (182 - y) / 148.0 * (D - 12) + 2
            return P((x - 202) / 132.0 * 94, dy, top(dy) + up)
        key = (dead, 0 if dead else t // 8 % 3, len(self.lit), cam.push, cam.roll)
        if key not in self.views:  # la machine ne se redessine que si elle change : le navigateur reste fluide
            if len(self.views) > 12:
                self.views.clear()
            self.views[key] = self.draw_machine(cam, top, field, X, D, dead, t)
        surf.blit(self.views[key], (0, 0))
        pull = self.power * 10
        b = self.ball
        c = field(b["x"], b["y"], 2) if b else field(262, 172 + pull * 0.6, 2)
        pygame.draw.circle(surf, (60, 64, 74), (int(c[0]), int(c[1])), 5)
        pygame.draw.circle(surf, (214, 218, 228), (int(c[0]), int(c[1])), 4)
        surf.fill((255, 255, 255), (int(c[0]) - 2, int(c[1]) - 2, 2, 2))
        a, e = P(42, 0, 60), P(42, -9 - pull, 59)  # le lance-bille
        pygame.draw.line(surf, k, a, e, 5)
        pygame.draw.line(surf, (205, 205, 212), a, e, 3)
        pygame.draw.circle(surf, k, (int(e[0]), int(e[1])), 6)
        pygame.draw.circle(surf, (214, 50, 50), (int(e[0]), int(e[1])), 5)
        # le heros, de dos, sa biere a la main
        if dead:
            pygame.draw.ellipse(surf, (214, 160, 50), (28, 203, int(min(58, tl * 1.4)), 9))
            pygame.draw.ellipse(surf, (255, 244, 210), (34, 205, int(min(36, tl * 0.9)), 4))
        draw_hero_back(surf, 102 - int(18 * min(1.0, tl / 8.0)) if dead else 102, 212, t, hurt, 1.0 if not dead else max(0.0, 1 - tl / 16.0))
        # Dede arrive en flanant, puis donne un grand coup d'epaule dans la machine
        if dead or (self.shots >= 2 and b):
            u = 1.0 if dead else min(1.0, b["age"] / float(self.WALK_IN))
            x = 446 - 146 * u
            if dead:
                x -= 16 * math.sin(min(1.0, tl / 16.0) * math.pi) - max(0, min(24, tl - 30)) * 0.5
            pose = "shove" if 0 < tl < 26 else "calm" if dead else "stroll"
            s = pygame.Surface((130, 100), pygame.SRCALPHA)
            draw_fighter(s, "dede", 78, 96, -1, pose, clamp(tl / 25.0, 0, 1), t, g.art)
            s = pygame.transform.scale(s, (182, 140))
            surf.blit(s, (int(x) - 109, 214 - 134))
        self.draw_fx(surf)
        if dead:
            if (tl // 8) % 2 == 0 and tl < 120:
                g.text(surf, "TILT !", g.font_b, 206, 96, (255, 70, 60), center=True)
            if tl > 60:
                draw_bubble(surf, g.font_m, ["Ma bière !"], 84, 92, 82, 106)
        elif not b:
            surf.fill((30, 26, 30), (284, 60, 74, 9))
            surf.fill((250, 180 - int(120 * self.power), 60), (285, 61, int(72 * self.power), 7))
            g.text(surf, "ESPACE : maintenir", g.font_s, 321, 40, (255, 255, 255), center=True)
            g.text(surf, "puis lâcher", g.font_s, 321, 52, (255, 255, 255), center=True)
        g.text(surf, "Bille %d" % min(2, self.shots + (0 if b else 1)), g.font_m, 40, 14, (255, 240, 180), center=True)


# ================================================================== NIVEAU 10 : LE BON CHEMIN
P_COLS, P_ROWS, P_SIZE = 9, 5, 32
P_X, P_Y = 48, 38
DIRS4 = [(0, -1), (1, 0), (0, 1), (-1, 0)]  # haut, droite, bas, gauche
P_SHAPES = {"I": (0, 2), "L": (0, 1), "T": (0, 1, 3), "X": (0, 1, 2, 3)}


def make_road_tile(shape, seed):
    """Une tuile de quartier vue du ciel : toits, trottoirs et bouts de rue."""
    n = P_SIZE
    s = pygame.Surface((n, n))
    rnd = random.Random(seed)
    s.fill((104, 116, 78))
    for cx, cy in ((0, 0), (1, 0), (0, 1), (1, 1)):  # quatre toits dans les coins
        c = rnd.choice([(150, 72, 52), (132, 62, 46), (92, 96, 110), (165, 92, 62)])
        r = pygame.Rect(1 + cx * 21, 1 + cy * 21, 9, 9)
        pygame.draw.rect(s, c, r)
        pygame.draw.line(s, tuple(int(v * 0.7) for v in c), r.midleft, r.midright)
    m = n // 2
    for d in P_SHAPES[shape]:
        dx, dy = DIRS4[d]
        for w, c in ((14, (176, 172, 160)), (10, (84, 84, 92))):
            r = pygame.Rect(0, 0, w if dx == 0 else m + w // 2, w if dy == 0 else m + w // 2)
            r.center = (m + dx * (m - w // 2) // 2 + dx * (w // 4), m + dy * (m - w // 2) // 2 + dy * (w // 4))
            if dx > 0:
                r.left, r.right = m - w // 2, n
                r.width = n - (m - w // 2)
            elif dx < 0:
                r.left, r.width = 0, m + w // 2
            elif dy > 0:
                r.top, r.height = m - w // 2, n - (m - w // 2)
            else:
                r.top, r.height = 0, m + w // 2
            pygame.draw.rect(s, c, r)
    for d in P_SHAPES[shape]:  # on repasse le bitume par-dessus les trottoirs au croisement
        dx, dy = DIRS4[d]
        r = pygame.Rect(m - 5, m - 5, 10, 10)
        r = r.union(r.move(dx * (m - 5), dy * (m - 5)))
        pygame.draw.rect(s, (84, 84, 92), r.clip(s.get_rect()))
        for k in range(6, m, 5):
            s.fill((236, 230, 200), (m - 1 + dx * k + (0 if dx else 0), m - 1 + dy * k, 2, 2))
    return s


class PathStage(StageBase):
    name = "Niveau 10 - Le bon chemin"
    tips = ["Où est cette salle d'arcade ? Tourne les rues pour relier",
            "le bar au Boulevard Tirou, avant que le réservoir soit vide.",
            "Flèches : choisir une rue    ESPACE : la tourner"]
    TIME = 110 * FPS

    def __init__(self, game):
        super().__init__(game)
        rnd = self.rnd = random.Random(random.randrange(10 ** 6))
        self.cur = [0, 2]
        self.time = self.TIME
        self.win = 0
        self.start, self.end = rnd.randrange(P_ROWS), rnd.randrange(P_ROWS)
        path = self._path(rnd)
        self.solution = path
        self.grid = []
        for y in range(P_ROWS):
            self.grid.append([[rnd.choice("ILLIT"), rnd.randrange(4), 0.0, rnd.randrange(5)] for _ in range(P_COLS)])
        for i, (x, y) in enumerate(path):
            a = path[i - 1] if i else (-1, y)
            b = path[i + 1] if i + 1 < len(path) else (P_COLS, y)
            straight = a[0] == b[0] or a[1] == b[1]
            self.grid[y][x][0] = "I" if straight else "L"
        for row in self.grid:
            for c in row:
                c[1] = rnd.randrange(4)
        if self.trace()[1]:  # deja resolu ? on derange une rue
            x, y = path[len(path) // 2]
            self.grid[y][x][1] = (self.grid[y][x][1] + 1) % 4
        self.tiles = {(sh, k): make_road_tile(sh, k * 7 + 3) for sh in "ILT" for k in range(5)}
        self.beers = [p for p in rnd.sample(path[1:-1], min(3, len(path) - 2))]
        self.route, _ = self.trace()

    def _path(self, rnd):
        """Un chemin qui serpente de gauche a droite sans se recouper."""
        while True:
            x, y = 0, self.start
            path, seen = [(x, y)], {(x, y)}
            while len(path) < 40:
                if x == P_COLS - 1 and y == self.end:
                    if len(path) >= 14:
                        return path
                    break
                opts = [(x + dx, y + dy) for dx, dy in DIRS4 for _ in range(1 if dx <= 0 else 2)
                        if 0 <= x + dx < P_COLS and 0 <= y + dy < P_ROWS and (x + dx, y + dy) not in seen]
                if not opts:
                    break
                x, y = rnd.choice(opts)
                path.append((x, y))
                seen.add((x, y))

    def exits(self, x, y):
        sh, rot = self.grid[y][x][0], self.grid[y][x][1]
        return {(d + rot) % 4 for d in P_SHAPES[sh]}

    def trace(self):
        """Les rues reliees au bar, et le chemin complet s'il existe."""
        if 3 not in self.exits(0, self.start):
            return {}, None
        prev = {(0, self.start): None}
        todo = [(0, self.start)]
        for x, y in todo:
            for d in self.exits(x, y):
                nx, ny = x + DIRS4[d][0], y + DIRS4[d][1]
                if 0 <= nx < P_COLS and 0 <= ny < P_ROWS and (nx, ny) not in prev and (d + 2) % 4 in self.exits(nx, ny):
                    prev[(nx, ny)] = (x, y)
                    todo.append((nx, ny))
        goal = (P_COLS - 1, self.end)
        if goal in prev and 1 in self.exits(*goal):
            way, p = [], goal
            while p:
                way.append(p)
                p = prev[p]
            return prev, way[::-1]
        return prev, None

    def update(self, inp):
        g = self.g
        self.tick()
        for row in self.grid:
            for c in row:
                c[2] *= 0.75
        if self.over:
            self.over -= 1
            return "dead" if self.over == 0 else None
        if self.win:
            self.win += 1
            i = (self.win - 30) / 9.0
            if i >= 0 and int(i) < len(self.way) and self.way[int(i)] in self.beers:
                self.beers.remove(self.way[int(i)])
                g.add_beer(3)
                self.pop("+3 bières", P_X + self.way[int(i)][0] * P_SIZE + 16, P_Y + self.way[int(i)][1] * P_SIZE, (255, 230, 120), 40)
            return "clear" if i > len(self.way) + 14 else None
        self.time -= 1
        if self.time == 20 * FPS:
            self.pop("Plus que 20 secondes !", W // 2, 100, (255, 160, 100), 80)
        if self.time <= 0:
            self.over = 130
            g.audio.play("die")
            return None
        if inp.left_pressed or inp.right_pressed or inp.up_pressed or inp.down_pressed:
            self.cur[0] = (self.cur[0] + int(inp.right_pressed) - int(inp.left_pressed)) % P_COLS
            self.cur[1] = (self.cur[1] + int(inp.down_pressed) - int(inp.up_pressed)) % P_ROWS
            g.audio.play("key")
        if inp.space_pressed or inp.attack_pressed:
            c = self.grid[self.cur[1]][self.cur[0]]
            c[1] = (c[1] + 1) % 4
            c[2] = 1.0
            g.audio.play("block")
            before = len(self.route)
            self.route, way = self.trace()
            if len(self.route) > before + 1:
                g.audio.play("stomp")
            if way:
                self.way, self.win = way, 1
                g.audio.play("power")
        return None

    def draw(self, surf):
        g = self.g
        surf.fill((86, 98, 66))
        for k in range(70):  # la ville autour
            x, y = (k * 53) % W, (k * 37) % H
            surf.fill([(120, 58, 44), (92, 96, 110), (104, 52, 42)][k % 3], (x, y, 10, 8))
        pygame.draw.rect(surf, (40, 40, 46), (P_X - 3, P_Y - 3, P_COLS * P_SIZE + 6, P_ROWS * P_SIZE + 6))
        for y in range(P_ROWS):
            for x in range(P_COLS):
                sh, rot, spin, k = self.grid[y][x]
                img = pygame.transform.rotate(self.tiles[(sh, k)], -90 * rot + 90 * spin)
                r = img.get_rect(center=(P_X + x * P_SIZE + 16, P_Y + y * P_SIZE + 16))
                if spin > 0.05:
                    surf.blit(img, r)
                else:
                    surf.blit(img, (P_X + x * P_SIZE, P_Y + y * P_SIZE))
                if (x, y) in self.route:
                    cx, cy = P_X + x * P_SIZE + 16, P_Y + y * P_SIZE + 16
                    for d in self.exits(x, y):
                        dx, dy = DIRS4[d]
                        pygame.draw.line(surf, (255, 206, 70), (cx, cy), (cx + dx * 15, cy + dy * 15), 3)
                if (x, y) in self.beers:
                    surf.blit(g.art.beer, (P_X + x * P_SIZE + 11, P_Y + y * P_SIZE + 9 + int(math.sin(self.t * 0.1 + x) * 1.5)))
        # le depart : le bar ; l'arrivee : la salle d'arcade
        sy, ey = P_Y + self.start * P_SIZE + 16, P_Y + self.end * P_SIZE + 16
        for x0, cy in ((P_X - 14, sy), (P_X + P_COLS * P_SIZE, ey)):
            surf.fill((84, 84, 92), (x0, cy - 5, 14, 10))
        pygame.draw.rect(surf, (170, 88, 62), (4, sy - 13, 31, 26))
        pygame.draw.rect(surf, (60, 34, 28), (4, sy - 13, 31, 26), 2)
        surf.blit(g.art.beer, (15, sy - 6))
        g.text(surf, "Bar", g.font_s, 19, sy - 20, (255, 235, 150), center=True)
        nx = P_X + P_COLS * P_SIZE + 13
        pygame.draw.rect(surf, (52, 36, 92), (nx, ey - 15, 31, 30))
        pygame.draw.rect(surf, [(255, 90, 170), (90, 220, 255)][(self.t // 12) % 2], (nx, ey - 15, 31, 30), 2)
        pygame.draw.rect(surf, (20, 20, 30), (nx + 9, ey - 9, 13, 18), border_radius=2)
        surf.fill((120, 240, 160), (nx + 11, ey - 7, 9, 7))
        surf.fill((240, 80, 80), (nx + 12, ey + 3, 2, 2))
        g.text(surf, "Arcade", g.font_s, W - 21, ey - 22, (255, 235, 150), center=True)
        if not self.win and not self.over:
            c = (255, 255, 255) if (self.t // 10) % 2 else (255, 220, 60)
            pygame.draw.rect(surf, c, (P_X + self.cur[0] * P_SIZE - 1, P_Y + self.cur[1] * P_SIZE - 1, P_SIZE + 2, P_SIZE + 2), 2)
        # la voiture zebree suit la route
        if self.win > 30:
            i = min((self.win - 30) / 9.0, len(self.way) - 0.001)
            pts = [(P_X - 14, sy)] + [(P_X + x * P_SIZE + 16, P_Y + y * P_SIZE + 16) for x, y in self.way] + [(nx + 6, ey)]
            k = int(i)
            u = i - k
            (x0, y0), (x1, y1) = pts[k], pts[k + 1]
            if self.win > 30 + len(self.way) * 9:
                u = min(1.0, (self.win - 30 - len(self.way) * 9) / 9.0)
                (x0, y0), (x1, y1) = pts[-2], pts[-1]
            car = make_top_car("zebre")
            img = pygame.transform.rotate(car, -math.degrees(math.atan2(y1 - y0, x1 - x0)))
            surf.blit(img, img.get_rect(center=(int(x0 + (x1 - x0) * u), int(y0 + (y1 - y0) * u))))
        else:
            surf.blit(make_top_car("zebre"), (P_X - 22, sy - 6))
        surf.fill((24, 22, 30), (0, 0, W, 22))
        self.draw_hud(surf, "Le bon chemin", hearts=False)
        g.text(surf, "Réservoir", g.font_s, 100, 6, (255, 255, 255))
        draw_mug_bar(surf, 164, 5, 110, self.time / float(self.TIME), self.t)
        self.draw_fx(surf)
        if self.win and self.win > 30 + len(self.way) * 9 and self.live():
            g.text(surf, "Boulevard Tirou Arcade !", g.font_sign, W // 2, 108, (255, 225, 80), center=True)
        elif self.over:
            g.text(surf, "Panne sèche...", g.font_b, W // 2, 108, (255, 110, 100), center=True)


# ================================================================== NIVEAU 11 : BOULEVARD TIROU ARCADE
_TOP_CARS = {}
LIVERIES = [("zebre", "Zébré"), ("maillot2", "2e maillot"), ("maillot3", "3e maillot")]


def make_top_car(kind):
    """Une petite auto vue du ciel (24x13), le nez vers la droite."""
    if kind in _TOP_CARS:
        return _TOP_CARS[kind]
    s = pygame.Surface((24, 13), pygame.SRCALPHA)
    body = {"maillot2": (52, 54, 62), "maillot3": (124, 30, 48), "police": (245, 245, 250), "bleu": (70, 110, 180),
            "vert": (70, 130, 90), "gris": (150, 152, 160), "jaune": (226, 184, 60)}.get(kind, (246, 246, 244))
    for wx in (4, 16):
        s.fill((20, 20, 22), (wx, 0, 5, 13))
    pygame.draw.rect(s, (24, 22, 26), (0, 1, 24, 11), border_radius=4)
    pygame.draw.rect(s, body, (1, 2, 22, 9), border_radius=3)
    if kind == "zebre":
        for x in range(2, 22, 4):
            s.fill((24, 24, 28), (x, 2, 2, 9))
    elif kind == "maillot2":
        s.fill((240, 240, 240), (1, 6, 22, 1))
    elif kind == "maillot3":
        s.fill((240, 140, 50), (1, 5, 22, 3))
    elif kind == "police":
        s.fill((40, 90, 200), (1, 5, 22, 3))
    s.fill((60, 84, 104), (15, 3, 3, 7))  # pare-brise
    s.fill((60, 84, 104), (4, 3, 2, 7))
    pygame.draw.rect(s, tuple(int(c * 0.85) for c in body), (7, 3, 7, 7), border_radius=1)
    if kind == "police":
        s.fill((40, 120, 255), (10, 3, 2, 3))
        s.fill((255, 60, 60), (10, 7, 2, 3))
    s.fill((255, 244, 170), (22, 3, 1, 2))
    s.fill((255, 244, 170), (22, 8, 1, 2))
    _TOP_CARS[kind] = s
    return s


# Les grandes rues du centre, relevees sur le plan d'OpenStreetMap (© contributeurs OpenStreetMap, ODbL) et simplifiees.
CITY_ROADS = [
    ("Boulevard Audent", 48, [(268, 206), (460, 312), (545, 345), (640, 372), (718, 390), (770, 445), (815, 497)]),
    ("Boulevard Tirou", 52, [(200, 540), (250, 492), (320, 480), (400, 482), (480, 505), (545, 540), (610, 572), (670, 603), (733, 658)]),
    ("Rue du Pont Neuf", 48, [(815, 497), (780, 560), (733, 658), (690, 700), (672, 735), (655, 800), (648, 880)]),
    ("Avenue Général Michel", 46, [(815, 497), (870, 405), (945, 290), (1038, 150), (1045, 76)]),
    ("Rue du Grand Central", 46, [(268, 206), (245, 330), (212, 470), (200, 540), (155, 650), (155, 712)]),
    ("Avenue de l'Europe", 40, [(268, 206), (330, 160), (420, 125), (500, 95), (585, 80)]),
    ("Rue de Dampremy", 34, [(245, 330), (350, 412), (430, 440), (520, 465)]),
    ("Rue de la Montagne", 36, [(622, 245), (560, 330), (530, 365), (510, 420), (520, 465), (545, 540)]),
    ("Rue de Montigny", 36, [(520, 465), (600, 490), (660, 500), (730, 528), (780, 560), (830, 612), (930, 700), (1010, 770), (1110, 840)]),
    ("Rue Turenne", 34, [(268, 206), (370, 195), (455, 207), (520, 208), (598, 214)]),
    ("Rue Charnoy", 34, [(662, 188), (680, 140), (725, 95), (780, 76)]),
    ("Place du Manège", 38, [(630, 178), (605, 130), (585, 80)]),
    ("Rue d'Orléans", 34, [(655, 247), (690, 320), (718, 390)]),
    ("Rue de la Régence", 34, [(673, 215), (755, 228), (840, 200)]),
    ("Rue de la Science", 34, [(755, 228), (800, 150), (850, 76)]),
    ("Boulevard de Fontaine", 42, [(718, 390), (770, 310), (840, 200), (890, 110), (915, 76)]),
    ("Rue du Parc", 34, [(770, 310), (870, 405), (985, 420), (1060, 440)]),
    ("Rue Tumelaire", 34, [(800, 262), (870, 300), (945, 290), (1010, 400), (1060, 440)]),
    ("Rue de l'Athénée", 34, [(985, 420), (930, 505), (880, 550), (830, 612)]),
    ("Rue Neuve", 36, [(815, 497), (900, 512), (1000, 552), (1080, 565), (1160, 590)]),
    ("Boulevard Mayence", 40, [(1038, 150), (1060, 200), (1085, 330), (1095, 390), (1060, 440)]),
    ("Petite ceinture R9", 54, [(1160, 290), (1095, 390), (1060, 440), (1000, 552), (960, 640), (900, 716), (840, 780), (760, 868), (648, 880)]),
    ("Petite ceinture R9", 54, [(225, 76), (190, 200), (130, 340), (92, 440), (80, 560), (84, 700), (110, 790), (200, 850), (320, 872), (500, 884), (648, 880)]),
    ("Rue de Charleville", 34, [(180, 600), (250, 625), (330, 640), (430, 655), (520, 664), (600, 668), (690, 700)]),
    ("Quai Rimbaud", 36, [(84, 640), (155, 650), (250, 668), (330, 680), (440, 694), (520, 705), (610, 716), (672, 735)]),
    ("Quai de la Gare", 36, [(110, 790), (155, 712), (300, 745), (420, 762), (520, 775), (655, 800), (760, 868)]),
    ("Pont de la Gare", 34, [(440, 694), (430, 762)]),
    ("Rue de Marchienne", 32, [(180, 600), (260, 600), (350, 570), (400, 545), (400, 482)]),
    ("Rue du Collège", 32, [(345, 641), (375, 592), (400, 545)]),
    ("Rue Navez", 32, [(545, 540), (600, 612), (640, 640), (690, 700)]),
    ("Rue Neuville", 32, [(545, 540), (530, 600), (520, 664), (520, 705)]),
    ("Rue de l'Acier", 34, [(92, 440), (212, 470)]),
]
CITY_W, CITY_H = 2240, 1720


def cw(p):
    return ((p[0] - 60) * 2, (p[1] - 40) * 2)


CITY_SPOTS = {
    "friterie": (257, 265), "shops": [(560, 330), (885, 545), (320, 480), (1010, 400)], "garages": [(228, 400), (945, 290), (600, 668)],
    "addr": [("Place Charles II", (635, 242)), ("Gare Centrale", (420, 762)), ("Place du Manège", (605, 130)), ("Parc Astrid", (760, 326)),
             ("Rue de Montigny", (930, 700)), ("Boulevard Tirou", (610, 572)), ("Quai Rimbaud", (330, 680)), ("Rue Neuve", (1080, 565)),
             ("Boulevard Mayence", (1085, 330)), ("Rue Turenne", (455, 207))]}


def make_city(font):
    """Le centre de Charleroi vu du ciel : l'image (2240x1640) et la carte des endroits ou l'on roule."""
    img = pygame.Surface((CITY_W, CITY_H))
    mask = pygame.Surface((CITY_W // 4, CITY_H // 4), 0, 32)
    mask.fill((0, 0, 0))
    rnd = random.Random(6000)
    img.fill((116, 116, 120))  # au coeur des ilots : du beton, des cours et du bitume, pas de jardins
    for _ in range(2600):
        c = rnd.choice([(108, 108, 113), (124, 124, 127), (130, 127, 122), (100, 101, 107)])
        img.fill(c, (rnd.randrange(CITY_W), rnd.randrange(CITY_H), rnd.randint(4, 18), rnd.randint(2, 9)))

    def poly(pts, col, code):
        q = [cw(p) for p in pts]
        pygame.draw.polygon(img, col, q)
        pygame.draw.polygon(mask, (code, 0, 0), [(a / 4, b / 4) for a, b in q])

    # parcs, places, voies ferrees et la Sambre
    parks = [[(735, 372), (778, 322), (862, 408), (818, 470)], [(850, 212), (900, 116), (1010, 150), (940, 272), (868, 280)],
             [(286, 196), (330, 130), (355, 150), (320, 186)], [(1010, 560), (1140, 620), (1140, 780), (1060, 720), (975, 660)]]
    for n, pts in enumerate(parks):  # un seul vrai parc (Astrid) ; les autres sont des esplanades pavees
        poly(pts, (92, 116, 82) if n == 0 else (126, 126, 129), 120)
        q = [cw(p) for p in pts]
        x0, x1 = min(p[0] for p in q), max(p[0] for p in q)
        y0, y1 = min(p[1] for p in q), max(p[1] for p in q)
        if n:  # les places de parking, peintes au sol
            for y in range(int(y0) + 20, int(y1) - 30, 62):
                for x in range(int(x0), int(x1), 15):
                    if 0 < x < CITY_W - 16 and 0 < y < CITY_H - 30 and all(mask.get_at((a // 4, b // 4))[0] == 120 for a in (x, x + 15) for b in (y, y + 26)):
                        img.fill((196, 196, 194), (x, y, 1, 26))
                        img.fill((196, 196, 194), (x, y + 13, 16, 1))
        for _ in range(int((x1 - x0) * (y1 - y0) / (1700 if n == 0 else 5200))):
            tx, ty = rnd.uniform(x0 + 14, x1 - 14), rnd.uniform(y0 + 14, y1 - 14)
            if mask.get_at((int(tx / 4), int(ty / 4)))[0] == 120:
                if n:  # un arbre dans son bac
                    pygame.draw.rect(img, (104, 102, 100), (tx - 7, ty - 7, 15, 15))
                pygame.draw.circle(img, (58, 78, 56), (tx + 2, ty + 2), 7)
                pygame.draw.circle(img, (78, 102, 72), (tx, ty), 6)
                pygame.draw.circle(img, (102, 126, 92), (tx - 2, ty - 2), 2)
    poly([(110, 800), (300, 762), (420, 780), (640, 816), (640, 866), (320, 858), (200, 836)], (120, 110, 104), 0)
    for k in range(9):  # les rails de la gare
        a, b = cw((190, 812 + k * 4)), cw((636, 826 + k * 4))
        pygame.draw.line(img, (72, 66, 66), a, b, 2)
    poly([(60, 646), (84, 654), (155, 668), (250, 686), (330, 698), (440, 712), (520, 723), (610, 734), (690, 752), (770, 776), (880, 804),
          (980, 856), (1040, 892), (960, 892), (860, 838), (750, 806), (655, 782), (520, 757), (420, 744), (300, 727), (155, 694), (60, 676)],
         (70, 112, 104), 0)
    for k in range(60):
        px = 60 + k * 16
        a = cw((px, 676 + (px - 100) * 0.11 + (k * 7) % 14))
        if mask.get_at((min(CITY_W // 4 - 1, max(0, int(a[0] / 4))), min(CITY_H // 4 - 1, int(a[1] / 4))))[0] == 0:
            img.fill((96, 140, 128), (a[0], a[1], 12, 2))
    # les rues : trottoirs, bitume, puis lignes
    circles = [((635, 215), 40), ((268, 206), 17), ((815, 497), 18), ((1038, 150), 17), ((733, 658), 16), ((200, 540), 14), ((155, 650), 14)]
    for extra, col in ((22, (150, 150, 152)), (18, (168, 168, 169)), (0, (78, 78, 85))):
        for _n, w, pts in CITY_ROADS:
            q = [cw(p) for p in pts]
            for a, b in zip(q, q[1:]):
                ln = math.hypot(b[0] - a[0], b[1] - a[1])
                nx, ny = -(b[1] - a[1]) / ln * (w + extra) / 2, (b[0] - a[0]) / ln * (w + extra) / 2
                pl = [(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)]
                pygame.draw.polygon(img, col, pl)
                if extra != 18:  # 200 = trottoir, 255 = chaussee
                    pygame.draw.polygon(mask, (200 if extra else 255, 0, 0), [(u / 4, v / 4) for u, v in pl])
            for p in q:
                pygame.draw.circle(img, col, p, (w + extra) // 2)
                if extra != 18:
                    pygame.draw.circle(mask, (200 if extra else 255, 0, 0), (p[0] / 4, p[1] / 4), (w + extra) // 8)
        for c, r in circles:
            pygame.draw.circle(img, col, cw(c), r * 2 + extra // 2)
            if extra != 18:
                pygame.draw.circle(mask, (200 if extra else 255, 0, 0), (cw(c)[0] / 4, cw(c)[1] / 4), (r * 2 + extra // 2) // 4)
    for _n, w, pts in CITY_ROADS:
        q = [cw(p) for p in pts]
        for a, b in zip(q, q[1:]):
            ln = math.hypot(b[0] - a[0], b[1] - a[1])
            d = 14.0
            while d < ln - 14:
                x, y = a[0] + (b[0] - a[0]) * d / ln, a[1] + (b[1] - a[1]) * d / ln
                e = min(8.0, ln - d) / ln
                pygame.draw.line(img, (222, 216, 190), (x, y), (x + (b[0] - a[0]) * e, y + (b[1] - a[1]) * e), 2 if w > 34 else 1)
                d += 22
    for c, r in circles:
        pygame.draw.circle(img, (78, 78, 85), cw(c), r * 2 - 3)
        pygame.draw.circle(img, (146, 145, 143), cw(c), max(5, r - 8 if r < 40 else 34))
        if r < 40:
            pygame.draw.circle(mask, (0, 0, 0), (cw(c)[0] / 4, cw(c)[1] / 4), max(1, (r - 10) // 4))
    # la place Charles II : l'hotel de ville, son beffroi, la basilique
    c = cw((635, 215))
    pygame.draw.circle(img, (150, 144, 132), c, 36)
    pygame.draw.circle(img, (196, 188, 170), c, 34)
    for k in range(12):  # les dalles, en etoile autour de l'eau
        a = k * math.pi / 6
        pygame.draw.line(img, (170, 162, 146), c, (c[0] + math.cos(a) * 33, c[1] + math.sin(a) * 33))
    pygame.draw.circle(img, (170, 162, 146), c, 27, 1)
    pygame.draw.circle(img, (96, 150, 172), c, 22)
    pygame.draw.circle(img, (132, 186, 204), c, 20)
    pygame.draw.circle(img, (96, 150, 172), c, 11, 1)
    for k in range(9):
        a = k * math.tau / 8
        x, y = (c[0] + math.cos(a) * 16, c[1] + math.sin(a) * 16) if k < 8 else c
        pygame.draw.circle(img, (70, 92, 104), (int(x), int(y)), 2)
    pygame.draw.circle(mask, (0, 0, 0), (c[0] / 4, c[1] / 4), 3)

    for _n, w, pts in CITY_ROADS:  # les passages pour pietons, pres des carrefours
        for p, p2 in ((pts[0], pts[1]), (pts[-1], pts[-2])):
            a, b2 = cw(p), cw(p2)
            ln = math.hypot(b2[0] - a[0], b2[1] - a[1])
            if ln < 110 or not (60 < a[0] < CITY_W - 60 and 90 < a[1] < CITY_H - 60):
                continue
            ux, uy = (b2[0] - a[0]) / ln, (b2[1] - a[1]) / ln
            for k in range(-int(w // 2) + 4, int(w // 2) - 2, 7):
                x, y = a[0] + ux * 46 - uy * k, a[1] + uy * 46 + ux * k
                pygame.draw.line(img, (228, 226, 216), (x, y), (x + ux * 10, y + uy * 10), 3)
    # ---- les immeubles : colles les uns aux autres le long des rues, avec leurs etages et leur toit plat
    occ = mask.copy()
    for pts in ([(110, 800), (300, 762), (420, 780), (640, 816), (640, 866), (320, 858), (200, 836)],
                [(60, 640), (155, 662), (330, 692), (520, 717), (690, 746), (880, 798), (1040, 886), (1040, 900), (960, 900), (860, 846), (655, 790), (420, 752), (155, 702), (60, 684)]):
        pygame.draw.polygon(occ, (9, 0, 0), [(cw(p)[0] / 4, cw(p)[1] / 4) for p in pts])
    marks = [((566, 170), 70, 60), ((706, 172), 44, 40), ((455, 590), 84, 76), ((290, 786), 130, 34), ((905, 616), 70, 44), ((370, 335), 90, 44), ((229, 268), 40, 26)]
    for p, w, h in marks:
        x, y = cw(p)
        pygame.draw.rect(occ, (9, 0, 0), ((x - w / 2) // 4 - 2, (y - h / 2) // 4 - 7, w // 4 + 5, h // 4 + 10))
    look = occ.get_at
    street = occ.copy().get_at  # ce qu'un immeuble, meme haut, ne doit jamais cacher : rues, parcs, eau, monuments
    homes = []
    grid = sorted(((i / 5.0, j / 4.0) for i in range(6) for j in range(5)), key=lambda p: -abs(p[0] - 0.5) - abs(p[1] - 0.5))

    def build(q, tall, kind):
        """Reserve la place d'un batiment (4 coins) s'il ne touche ni un autre, ni une rue (toit compris)."""
        (ax, ay), (bx, by), (dx, dy) = q[0], q[1], q[3]
        for fi, fj in grid:  # les coins d'abord : la plupart des refus tombent tout de suite
            x = ax + (bx - ax) * fi + (dx - ax) * fj
            y = ay + (by - ay) * fi + (dy - ay) * fj
            if not (4 < x < CITY_W - 4 and 4 < y < CITY_H - 4) or look((int(x) // 4, int(y) // 4))[0]:
                return False
            yy = int(y - tall - 2)
            if yy > 0 and street((int(x) // 4, yy // 4))[0]:
                return False
        for fi, fj in grid:
            x = int(ax + (bx - ax) * fi + (dx - ax) * fj) // 4
            y = ay + (by - ay) * fi + (dy - ay) * fj
            for up in (0.34, 0.67):
                yy = int(y - tall * up - 2)
                if yy > 0 and street((x, yy // 4))[0]:
                    return False
        pygame.draw.polygon(occ, (9, 0, 0), [(x / 4, y / 4) for x, y in q])
        homes.append((max(p[1] for p in q), len(homes), q, tall, kind, rnd.random(), rnd.random()))
        return True
    for p, w, h, tall in (((1064, 250), 50, 46, 128), ((560, 508), 46, 40, 92), ((905, 470), 48, 42, 104), ((330, 540), 48, 40, 88), ((760, 620), 46, 40, 96), ((470, 270), 48, 42, 92), ((735, 300), 44, 38, 88)):
        for k in range(60):  # quelques tours, la ou il y a la place (la premiere est la tour bleue)
            x, y = cw(p)
            x, y = x + rnd.randint(-3, 3) * k * 0.5, y + rnd.randint(-3, 3) * k * 0.5
            if build([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], tall, "bleue" if tall == 128 else "tour"):
                break
    for _n, w, pts in CITY_ROADS:
        pq = [cw(p) for p in pts]
        for a, b2 in zip(pq, pq[1:]):
            ln = math.hypot(b2[0] - a[0], b2[1] - a[1])
            ux, uy = (b2[0] - a[0]) / ln, (b2[1] - a[1]) / ln
            for side in (-1, 1):
                nx, ny = -uy * side, ux * side
                u = 2.0
                while u < ln - 14:
                    wide, deep = rnd.randint(30, 50), rnd.randint(30, 42)
                    high = rnd.randint(4, 7) * 9 + (rnd.randint(1, 3) * 9 if w > 38 else 0)
                    done = False
                    for size, floors in ((1.0, 1.0), (1.0, 0.7), (0.75, 0.7), (0.7, 0.42), (0.8, 0.0), (0.5, 0.0)):
                        tall = max(18, int(high * floors) // 9 * 9)
                        ww, dd = wide * size, deep * (size if floors else 0.5)
                        if not floors and size < 0.6:
                            tall, dd = 9, 13
                        for gap in (1, 8):  # au sud de la rue, on recule le pied : c'est le toit qui touche le trottoir
                            v = (w + 22) / 2 + gap + tall * max(0.0, ny)
                            q = [(a[0] + ux * (u + i) + nx * (v + j), a[1] + uy * (u + i) + ny * (v + j)) for i, j in ((0, 0), (ww, 0), (ww, dd), (0, dd))]
                            if build(q, tall, "rue"):
                                u += ww + 0.5
                                done = True
                                break
                        if done:
                            break
                    if not done:
                        u += 12
    for k in range(3400):  # au coeur des ilots : on remplit, du plus grand au plus petit
        big = 1.0 - k / 3400.0
        w, h = rnd.randint(16, 26) + int(34 * big), rnd.randint(14, 22) + int(22 * big)
        x, y = rnd.randint(6, CITY_W - 70), rnd.randint(6, CITY_H - 50)
        if not (look(((x + w // 2) // 4, (y + h // 2) // 4))[0] or look((x // 4, y // 4))[0] or look(((x + w) // 4, (y + h) // 4))[0]):
            build([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], rnd.choice((18, 27, 36, 45) if k < 2300 else (9, 18)), "cour")
    cars = [(150, 52, 48), (60, 84, 130), (186, 188, 192), (52, 54, 62), (120, 124, 130), (176, 150, 70)]
    for _ in range(900):  # des voitures garees dans les cours
        x, y = rnd.randint(10, CITY_W - 40), rnd.randint(10, CITY_H - 30)
        n = rnd.randint(1, 4)
        if any(look(((x + a) // 4, (y + b) // 4))[0] for a in range(-3, n * 11 + 3, 5) for b in (-3, 8, 20)):
            continue
        pygame.draw.rect(occ, (9, 0, 0), (x // 4 - 1, y // 4 - 1, n * 11 // 4 + 2, 7))
        for c in range(n):
            col = rnd.choice(cars)
            pygame.draw.rect(img, (40, 40, 46), (x + c * 11, y, 9, 18), border_radius=2)
            pygame.draw.rect(img, col, (x + c * 11 + 1, y + 1, 7, 16), border_radius=2)
            img.fill((60, 74, 92), (x + c * 11 + 2, y + 4, 5, 3))
            img.fill((60, 74, 92), (x + c * 11 + 2, y + 13, 5, 2))
    walls = [(142, 143, 147), (122, 124, 130), (160, 157, 150), (108, 112, 120), (150, 142, 132), (132, 132, 134), (118, 84, 74), (134, 94, 80)]  # beton, pierre, ardoise, et la brique noircie
    roofs = [(112, 113, 118), (96, 97, 103), (126, 125, 124), (86, 88, 95), (104, 100, 98)]

    def shade(c, f):
        return tuple(max(0, min(255, int(v * f))) for v in c)
    veil = pygame.Surface((CITY_W, CITY_H))  # les ombres, longues comme les immeubles
    veil.set_colorkey((255, 0, 255))
    veil.fill((255, 0, 255))
    for _y, _i, q, tall, kind, r1, r2 in homes:
        sx, sy = 4 + tall * 0.24, 3 + tall * 0.06
        for (x1, y1), (x2, y2) in zip(q, q[1:] + q[:1]):
            pygame.draw.polygon(veil, (22, 22, 34), [(x1, y1), (x2, y2), (x2 + sx, y2 + sy), (x1 + sx, y1 + sy)])
        pygame.draw.polygon(veil, (22, 22, 34), [(x + sx, y + sy) for x, y in q])
    veil.set_alpha(90)
    img.blit(veil, (0, 0))
    for _y, _i, q, tall, kind, r1, r2 in sorted(homes):
        glass = kind in ("tour", "bleue") or kind == "rue" and tall > 50 and r2 < 0.3
        wall = (62, 98, 150) if kind == "bleue" else (92, 106, 122) if glass else walls[int(r1 * len(walls))]
        roof = roofs[int(r2 * len(roofs))]
        up = [(x, y - tall) for x, y in q]
        my = sum(p[1] for p in q) / 4
        floors = tall // 9
        for i in range(4):  # les facades tournees vers nous, etage par etage
            a, b2 = q[i], q[(i + 1) % 4]
            if (a[1] + b2[1]) / 2 <= my + 2:
                continue
            wx = b2[0] - a[0]
            tilt = abs(wx) / max(1.0, math.hypot(wx, b2[1] - a[1]))
            face = shade(wall, 0.58 + 0.34 * tilt)
            pygame.draw.polygon(img, face, [a, b2, (b2[0], b2[1] - tall), (a[0], a[1] - tall)])
            for e in range(1, floors):  # les bandeaux entre les etages
                pygame.draw.line(img, shade(face, 0.84), (a[0], a[1] - e * 9), (b2[0], b2[1] - e * 9))
            pygame.draw.line(img, shade(face, 0.6), a, (a[0], a[1] - tall))
            pygame.draw.line(img, shade(face, 0.6), b2, (b2[0], b2[1] - tall))
            n = int(abs(wx) // 7)
            sill = shade(face, 1.25)
            pane = {v: shade(v, 0.72 + 0.28 * tilt) for v in ((238, 214, 140), (150, 180, 206), (112, 146, 178))}
            for c in range(n):
                f = (c + 0.5) / n
                x, y = a[0] + wx * f, a[1] + (b2[1] - a[1]) * f
                for e in range(floors):
                    if e == 0 and kind == "rue":  # au rez : vitrines, portes et auvents
                        shop = int(r2 * 50) % 5
                        img.fill([(150, 52, 48), (48, 78, 120), (60, 92, 74), (170, 140, 60), (84, 84, 92)][shop], (x - 3, y - 8, 7, 2))
                        img.fill((52, 44, 42) if c == n // 2 else (176, 188, 190), (x - 2, y - 6, 5, 5))
                        continue
                    lit = rnd.random()
                    if glass:
                        col = (238, 214, 140) if lit < 0.05 else (150, 180, 206) if lit < 0.4 else (112, 146, 178)
                        img.fill(pane[col], (x - 3, y - 8 - e * 9, 6, 6))
                    else:
                        img.fill((236, 212, 136) if lit < 0.10 else (50, 58, 72) if lit < 0.75 else (84, 98, 116), (x - 2, y - 7 - e * 9, 4, 5))
                        img.fill(sill, (x - 2, y - 2 - e * 9, 4, 1))
        # le toit plat : rebord, gravier, machines
        c = shade(roof, 0.8) if glass else roof
        pygame.draw.polygon(img, shade(c, 1.34), up)
        ux, uy = sum(p[0] for p in up) / 4, sum(p[1] for p in up) / 4
        inner = [(ux + (x - ux) * 0.86, uy + (y - uy) * 0.86) for x, y in up]
        pygame.draw.polygon(img, c, inner)
        pygame.draw.lines(img, shade(c, 0.62), False, [inner[3], inner[0], inner[1]] if inner[0][1] < inner[3][1] else [inner[1], inner[2], inner[3]])
        pygame.draw.polygon(img, shade(c, 0.55), up, 1)
        size = min(math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]), math.hypot(q[3][0] - q[0][0], q[3][1] - q[0][1]))
        if size > 19:  # cage d'ascenseur, climatiseurs, antenne
            ax, ay = ux - 6 + int(r1 * 6), uy - 5
            img.fill(shade(c, 0.6), (ax + 2, ay + 2, 11, 9))
            img.fill(shade(wall, 0.78), (ax, ay, 11, 8))
            img.fill(shade(wall, 1.1), (ax, ay - 2, 11, 5))
            if r2 < 0.6:
                img.fill((70, 72, 78), (ux + 7, uy + 3, 6, 5))
                img.fill((176, 178, 184), (ux + 7, uy + 2, 5, 3))
            if tall > 45:
                img.fill((52, 52, 58), (ax + 4, ay - 14, 1, 12))
                img.fill((220, 60, 54), (ax + 3, ay - 15, 3, 2))
        elif r1 < 0.5:
            img.fill((70, 72, 78), (ux - 2, uy - 2, 5, 4))
            img.fill((176, 178, 184), (ux - 2, uy - 3, 4, 3))

    def landmark(p, w, h, col, label):
        x, y = cw(p)
        r = pygame.Rect(0, 0, w, h)
        r.center = (x, y)
        pygame.draw.rect(img, (76, 76, 82), r.move(6, 4))
        front = pygame.Rect(r.left, r.bottom - 27, r.width, 27)  # la facade, puis le toit
        pygame.draw.rect(img, tuple(int(v * 0.7) for v in col), front)
        for k in range(r.left + 5, r.right - 6, 9):
            for e in (3, 11, 19):
                img.fill((58, 72, 92), (k, front.top + e, 4, 5))
        r.move_ip(0, -27)
        pygame.draw.rect(img, (50, 44, 44), r.inflate(2, 2))
        pygame.draw.rect(img, col, r)
        pygame.draw.rect(img, tuple(min(255, v + 26) for v in col), r.inflate(-10, -10), 2)
        t = font.render(label, False, (255, 255, 255))
        sh = font.render(label, False, (20, 18, 22))
        tr = t.get_rect(center=r.center)
        img.blit(sh, tr.move(1, 1))
        img.blit(t, tr)
    landmark((566, 170), 70, 60, (188, 178, 152), "Beffroi")
    landmark((706, 172), 44, 40, (176, 160, 138), "Basilique")
    landmark((455, 590), 84, 76, (206, 206, 212), "Rive Gauche")
    landmark((290, 786), 130, 34, (214, 204, 182), "Gare Centrale")
    landmark((905, 616), 70, 44, (150, 120, 160), "Théâtre")
    landmark((370, 335), 90, 44, (110, 112, 120), "Parking")
    # la friterie de Robert, place du Grand Central : une baraque jaune et rouge, avec son auvent et son cornet
    x, y = (int(v) for v in cw((229, 268)))
    pygame.draw.rect(img, (76, 76, 82), (x - 14, y - 9, 40, 26))
    pygame.draw.rect(img, (44, 34, 30), (x - 21, y - 25, 42, 39))
    img.fill((250, 210, 70), (x - 20, y - 24, 40, 20))
    img.fill((222, 178, 48), (x - 20, y - 8, 40, 4))
    img.fill((178, 44, 40), (x - 20, y - 4, 40, 17))
    img.fill((255, 236, 170), (x - 14, y + 1, 28, 7))
    for k in range(10):
        img.fill((250, 250, 246) if k % 2 else (214, 48, 44), (x - 20 + k * 4, y - 4, 4, 5))
    for k in range(5):  # le cornet geant sur le toit
        pygame.draw.line(img, (150, 96, 20), (x - 4 + k * 2, y - 17), (x - 7 + k * 3, y - 27 + k % 2 * 2), 3)
        pygame.draw.line(img, (255, 226, 110), (x - 4 + k * 2, y - 17), (x - 7 + k * 3, y - 27 + k % 2 * 2), 1)
    pygame.draw.polygon(img, (44, 34, 30), [(x - 8, y - 19), (x + 8, y - 19), (x, y - 6)])
    pygame.draw.polygon(img, (252, 250, 244), [(x - 6, y - 18), (x + 6, y - 18), (x, y - 8)])
    # le beffroi : la tour et son bulbe, qui depassent des toits
    x, y = cw((566, 170))
    img.fill((120, 112, 92), (x - 40, y - 62, 18, 62))
    img.fill((196, 186, 160), (x - 39, y - 62, 11, 62))
    pygame.draw.circle(img, (240, 238, 226), (int(x) - 33, int(y) - 48), 4)
    pygame.draw.circle(img, (72, 96, 102), (int(x) - 31, int(y) - 66), 10)
    pygame.draw.circle(img, (104, 132, 138), (int(x) - 34, int(y) - 69), 5)
    data = pygame.image.tostring(mask, "RGB")[::3]
    mini = pygame.Surface((72, 55))
    mini.fill((58, 58, 64))
    for pts in parks[:1]:
        pygame.draw.polygon(mini, (84, 116, 76), [(a * 72 / CITY_W, b * 55 / CITY_H) for a, b in map(cw, pts)])
    pygame.draw.lines(mini, (80, 140, 170), False, [(a * 72 / CITY_W, b * 55 / CITY_H) for a, b in map(cw, [(60, 660), (155, 681), (440, 728), (655, 768), (870, 822), (1040, 892)])], 3)
    for _n, w, pts in CITY_ROADS:
        pygame.draw.lines(mini, (214, 210, 196) if w > 34 else (158, 152, 142), False, [(a * 72 / CITY_W, b * 55 / CITY_H) for a, b in map(cw, pts)], 1)
    return img, data, mini


_TOP_PEDS = {}
PED_LOOKS = [((196, 56, 60), (62, 40, 26), (52, 62, 98), SKIN), ((60, 92, 176), (30, 24, 24), (60, 58, 62), (150, 100, 70)), ((232, 190, 70), (196, 150, 80), (70, 80, 120), SKIN),
             ((238, 238, 236), (96, 60, 34), (44, 46, 60), (222, 170, 130)), ((92, 150, 96), (150, 150, 156), (98, 84, 70), SKIN), ((40, 40, 46), (130, 60, 34), (54, 68, 110), (232, 184, 150)),
             ((170, 90, 160), (34, 26, 26), (40, 40, 48), (120, 80, 56)), ("zebre", (80, 52, 30), (40, 48, 80), SKIN)]


def make_top_ped(look, frame, turn):
    """Un passant vu du ciel : tete, epaules, bras et jambes qui bougent. turn = 0..15 (sens de la marche)."""
    key = (look, frame, turn)
    if key in _TOP_PEDS:
        return _TOP_PEDS[key]
    shirt, hair, pants, skin = PED_LOOKS[look % len(PED_LOOKS)]
    k = (30, 26, 28)
    s = pygame.Surface((19, 19), pygame.SRCALPHA)
    d = (0, 3, 0, -3)[frame]
    for y, e in ((6, d), (11, -d)):  # les jambes et les chaussures
        s.fill(pants, (min(9, 9 + e), y, 3 + abs(e), 2))
        s.fill(k, (10 + e if e >= 0 else 7 + e, y, 3, 2))
    pygame.draw.ellipse(s, k, (4, 1, 11, 17))
    pygame.draw.ellipse(s, (246, 246, 244) if shirt == "zebre" else shirt, (5, 2, 9, 15))
    if shirt == "zebre":
        for y in (4, 7, 10, 13):
            s.fill((24, 24, 28), (5, y, 9, 1))
    for y, e in ((2, -d), (15, d)):  # les bras balancent
        s.fill(k, (9 + e, y - 1, 5, 4))
        s.fill(skin, (10 + e, y, 3, 2))
    pygame.draw.circle(s, k, (9, 9), 4)
    pygame.draw.circle(s, skin, (10, 9), 3)
    pygame.draw.circle(s, hair, (8, 9), 3)
    s.fill(skin, (12, 8, 2, 2))
    if look % 3 == 1:  # un sac au bout du bras
        s.fill(k, (5 + d, 16, 5, 3))
        s.fill((236, 150, 60), (6 + d, 16, 3, 2))
    _TOP_PEDS[key] = pygame.transform.rotate(s, -turn * 22.5)
    return _TOP_PEDS[key]


def make_flat_ped(look, a):
    """Un passant qui n'a pas regarde avant de se faire ecraser."""
    shirt, hair, pants, skin = PED_LOOKS[look % len(PED_LOOKS)]
    s = pygame.Surface((26, 20), pygame.SRCALPHA)
    k = (30, 26, 28)
    for y0, y1 in ((8, 4), (12, 16)):
        pygame.draw.line(s, k, (11, y0), (2, y1), 4)
        pygame.draw.line(s, pants, (11, y0), (3, y1), 2)
    for y0, y1 in ((7, 1), (13, 18)):
        pygame.draw.line(s, k, (15, y0), (18, y1), 3)
        pygame.draw.line(s, skin, (15, y0), (18, y1), 1)
    pygame.draw.ellipse(s, k, (8, 5, 11, 10))
    pygame.draw.ellipse(s, (230, 230, 228) if shirt == "zebre" else shirt, (9, 6, 9, 8))
    pygame.draw.circle(s, k, (21, 10), 4)
    pygame.draw.circle(s, hair, (21, 10), 3)
    pygame.draw.circle(s, skin, (22, 10), 2)
    return pygame.transform.rotate(s, -math.degrees(a))


class CityGame:
    """CVV 6 - Charleroi Vol de Voiture : vue du ciel, livraisons de frites, et la police aux fesses."""
    title = "CVV 6"
    helps = ["Livre les frites de Robert aux bonnes adresses : suis la flèche !",
             "HAUT : gaz     BAS : frein     GAUCHE / DROITE : volant",
             "X : klaxon (ils détalent !)     ESPACE : monter / descendre",
             "La voiture roule à la bière : plus de bière, elle s'arrête !",
             "Descends alors, et va à pied cambrioler un magasin de nuit...",
             "Police ? Passe au garage peinture : nouvelle couleur, oublié !"]
    TIME = 170 * FPS
    MW = CITY_W // 4
    COPS = {1: 1, 2: 2, 3: 3}  # voitures de police par nombre d'etoiles
    DRAG = 0.985
    SLOW = 1.18
    CHASE = 2.32

    def __init__(self, hub):
        self.g = hub.g
        self.hub = hub
        art = self.g.art
        if not hasattr(art, "city"):
            art.city = make_city(self.g.font_s)
            art.city_cells = {}
        self.img, self.map, self.mini = art.city
        self.rnd = random.Random()
        self.t = 0
        self.time = self.TIME
        self.money = 0
        x, y = cw((560, 547))
        self.car = {"x": x, "y": y, "a": 0.35, "v": 0.0, "kind": "zebre"}
        self.foot = None
        self.fuel = 100.0
        self.carry = 0
        self.stars, self.heat, self.busted, self.freeze = 0, 0, 0, 0
        self.cops, self.parked = [], []
        self.job = None  # adresse a livrer
        self.warm = 0
        self.rob = 0
        self.shop_wait = {}
        self.pops, self.parts = [], []
        self.liv = 0
        self.street, self.street_t = "", 0
        self.peds = []
        self.cars = []
        lines = [i for i, r in enumerate(CITY_ROADS) if r[1] >= 26]
        self.stains = []
        self.steer, self.honk = 0.0, 0
        for k in range(8):
            i = lines[(k * 5 + 1) % len(lines)]
            self.cars.append({"road": i, "seg": 0, "u": self.rnd.random(), "dir": 1 if k % 2 else -1, "v": 0.6 + 0.06 * (k % 5), "wait": 0, "hit": 0, "kx": 0.0, "ky": 0.0,
                              "kind": ["bleu", "vert", "gris", "jaune"][k % 4], "x": 0.0, "y": 0.0, "a": 0.0})
        self.flow, self.flow_t = {}, 0
        self.done = 0

    # ------------------------------------------ la carte
    def ground(self, x, y):
        if not (0 <= x < CITY_W and 0 <= y < CITY_H):
            return 0
        return self.map[(int(y) // 4) * self.MW + int(x) // 4]

    def car_ok(self, x, y, a):
        c, s = math.cos(a), math.sin(a)
        return all(self.ground(x + c * d - s * e, y + s * d + c * e) for d, e in ((11, 0), (-11, 0), (8, 5), (8, -5)))

    def open_cell(self, n, wide):
        """La case n est-elle dans la rue ? (wide : avec la place d'une voiture). Le resultat est garde en memoire."""
        known = self.g.art.city_cells
        k = (n, wide)
        if k not in known:
            x, y = n[0] * 16 + 8, n[1] * 16 + 8
            known[k] = bool(self.ground(x, y)) and (not wide or all(self.ground(x + a, y + b) for a, b in ((wide, 0), (-wide, 0), (0, wide), (0, -wide))))
        return known[k]

    def make_flow(self, tx, ty, limit=1700, wide=0):
        """Distances (en cases de 16 px) jusqu'a la cible, en suivant les rues : guide la police."""
        start = (int(tx) // 16, int(ty) // 16)
        dist = {start: 0}
        todo = [start]
        for c in todo:
            if len(dist) > limit:
                break
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c[0] + dx, c[1] + dy)
                if n not in dist and self.open_cell(n, 0 if dist[c] < 3 else wide):
                    dist[n] = dist[c] + 1
                    todo.append(n)
        return dist

    @staticmethod
    def follow(flow, x, y):
        """La direction a prendre pour descendre le champ de distances."""
        c = (int(x) // 16, int(y) // 16)
        best, bn = flow.get(c, 9999), None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                n = (c[0] + dx, c[1] + dy)
                if dx and dy and ((c[0] + dx, c[1]) not in flow or (c[0], c[1] + dy) not in flow):
                    continue
                if flow.get(n, 9999) < best:
                    best, bn = flow[n], n
        if bn is None:
            return None
        n2 = bn
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):  # on vise une case plus loin : trajectoire plus douce
            m = (bn[0] + dx, bn[1] + dy)
            if flow.get(m, 9999) < flow[n2]:
                n2 = m
        return ((bn[0] + n2[0]) * 8 + 8, (bn[1] + n2[1]) * 8 + 8)

    def pos(self):
        return (self.foot["x"], self.foot["y"]) if self.foot else (self.car["x"], self.car["y"])

    def pop(self, text, col=(255, 255, 255), life=90):
        self.pops = [p for p in self.pops if p[1] > 20][-2:]
        self.pops.append([text, life, col])

    def crime(self, n=1):
        before = self.stars
        self.stars = min(3, self.stars + n)
        if self.stars > before:
            self.g.audio.play("siren")
            self.pop("La police arrive !", (120, 170, 255))

    def target(self):
        """La ou mene la fleche."""
        if not self.foot and self.fuel <= 0 or self.fuel < 18 and not self.carry:
            px, py = self.pos()
            return min((cw(s) for i, s in enumerate(CITY_SPOTS["shops"]) if not self.shop_wait.get(i)), default=cw(CITY_SPOTS["friterie"]),
                       key=lambda s: math.hypot(s[0] - px, s[1] - py))
        if self.foot and self.carry:
            return (self.car["x"], self.car["y"])
        return cw(self.job[1]) if self.job else cw(CITY_SPOTS["friterie"])

    def update(self, inp):
        g = self.g
        self.t += 1
        for p in self.pops:
            p[1] -= 1
        self.pops = [p for p in self.pops if p[1] > 0]
        for p in self.parts:
            p[0] += p[2]
            p[1] += p[3]
            p[4] -= 1
        self.parts = [p for p in self.parts if p[4] > 0]
        if self.done:
            self.done += 1
            return self.money if self.done > 120 else None
        if self.freeze:
            self.freeze -= 1
            return None
        self.time -= 1
        if self.time <= 0:
            self.done = 1
            g.audio.play("bell")
            return None
        for k in list(self.shop_wait):
            self.shop_wait[k] -= 1
            if self.shop_wait[k] <= 0:
                del self.shop_wait[k]
        if self.foot:
            self.update_foot(inp)
        else:
            self.update_car(inp)
        self.update_town()
        self.update_cops()
        px, py = self.pos()
        if self.warm:
            self.warm = max(1, self.warm - 1)
        if not self.foot:  # friterie, adresses et garages se font sans descendre
            fx, fy = cw(CITY_SPOTS["friterie"])
            if not self.job and math.hypot(px - fx, py - fy) < 30:
                last = getattr(self, "last", None)
                opts = [a for a in CITY_SPOTS["addr"] if a is not last]
                opts.sort(key=lambda a: math.hypot(cw(a[1])[0] - fx, cw(a[1])[1] - fy))
                self.job = self.last = self.rnd.choice(opts[1:7])
                self.warm = 32 * FPS
                self.pop("Frites chaudes ! Livre : " + self.job[0], (255, 225, 90), 170)
                g.audio.play("bell")
            elif self.job:
                jx, jy = cw(self.job[1])
                if math.hypot(px - jx, py - jy) < 32:
                    pay = 20 + int(15 * self.warm / (32.0 * FPS))
                    self.money += pay
                    self.pop("Merci, té ! +%d euros" % pay, (140, 255, 140), 110)
                    self.job, self.warm = None, 0
                    g.add_beer(1)
            for gx, gy in (cw(p) for p in CITY_SPOTS["garages"]):
                if math.hypot(px - gx, py - gy) < 20 and self.t - getattr(self, "painted", -999) > 260:
                    self.painted = self.t
                    self.liv = (self.liv + 1) % 3
                    self.car["kind"] = LIVERIES[self.liv][0]
                    self.pop("Repeinte : %s !" % LIVERIES[self.liv][1] + (" La police t'oublie." if self.stars else ""), (255, 190, 255), 130)
                    self.stars = self.heat = 0
                    self.cops = []
                    g.audio.play("splash")
                    for _ in range(26):
                        a = self.rnd.uniform(0, 6.3)
                        self.parts.append([px, py, math.cos(a) * 1.5, math.sin(a) * 1.5, 26, self.rnd.choice([(245, 245, 245), (30, 30, 34), (240, 140, 50)])])
        return None

    def klaxon(self):
        """TUUUT ! Les passants prennent peur et partent en courant."""
        c = self.car
        self.honk = 30
        self.g.audio.play("horn")
        near = [p for p in self.peds if p["st"] == "walk" and math.hypot(p["x"] - c["x"], p["y"] - c["y"]) < 135]
        for p in near:
            p["run"] = self.rnd.randint(130, 200)
            p["a"] = math.atan2(p["y"] - c["y"], p["x"] - c["x"])
        if near:
            self.pop(self.rnd.choice(["Aaaah !", "Au secours !", "Il est fou, lui !", "Sauve qui peut !"]), (255, 220, 190), 45)

    def flee(self, p):
        """Il court sur le trottoir, le plus loin possible de la voiture."""
        c = self.car
        p["run"] -= 1
        away = math.atan2(p["y"] - c["y"], p["x"] - c["x"])
        best, top = None, -9.0
        for k in range(16):
            a = p["a"] + k * math.pi / 8
            u, v = math.cos(a), math.sin(a)
            if self.ground(p["x"] + u * 6, p["y"] + v * 6) == 200 and self.ground(p["x"] + u * 1.7, p["y"] + v * 1.7) == 200:
                score = math.cos(a - away) + 0.9 * math.cos(a - p["a"])
                if score > top:
                    best, top = a, score
        if best is not None:
            p["a"] = best
            p["x"] += math.cos(best) * 1.7
            p["y"] += math.sin(best) * 1.7

    def road_axis(self, x, y, want):
        """L'axe de la rue la plus proche du cap voulu, parmi celles ou l'on roule (ou None)."""
        art = self.g.art
        if not hasattr(art, "city_segs"):
            art.city_segs = []
            for _n, w, pts in CITY_ROADS:
                q = [cw(p) for p in pts]
                for u, v in zip(q, q[1:]):
                    art.city_segs.append((u[0], u[1], v[0] - u[0], v[1] - u[1], w / 2 + 4, math.atan2(v[1] - u[1], v[0] - u[0])))
        best, bd = None, 0.75
        for ux, uy, lx, ly, r, a in art.city_segs:
            k = ((x - ux) * lx + (y - uy) * ly) / (lx * lx + ly * ly)
            if -0.05 < k < 1.05 and (ux + lx * k - x) ** 2 + (uy + ly * k - y) ** 2 < r * r:
                for b in (a, a + math.pi):
                    d = abs((b - want + math.pi) % (2 * math.pi) - math.pi)
                    if d < bd:
                        best, bd = b, d
        return best

    def ram_cop(self, o):
        """La police est plus lourde que les autres : on la bouscule, mais on y perd un peu de vitesse."""
        c = self.car
        dx, dy = o["x"] - c["x"], o["y"] - c["y"]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = dx / d, dy / d
        ahead = (math.cos(c["a"]) * nx + math.sin(c["a"]) * ny) * c["v"]
        if ahead > 1.0 and o.get("ram", -1) < self.t:
            o["ram"] = self.t + 45
            self.g.audio.play("hit")
            for _ in range(8):
                self.parts.append([(c["x"] + o["x"]) / 2, (c["y"] + o["y"]) / 2, self.rnd.uniform(-1.5, 1.5), self.rnd.uniform(-1.5, 1.5), 16, (255, 220, 110)])
            side = 1 if math.cos(c["a"]) * ny - math.sin(c["a"]) * nx >= 0 else -1
            o["kx"] = nx * ahead * 0.8 - math.sin(c["a"]) * side * 0.7
            o["ky"] = ny * ahead * 0.8 + math.cos(c["a"]) * side * 0.7
            o["hit"] = 64
            c["v"] *= 0.75
        push = max(0.0, 19 - d) * 0.5
        if self.ground(o["x"] + nx * (push + 6), o["y"] + ny * (push + 6)):
            o["x"] += nx * push
            o["y"] += ny * push
        elif self.car_ok(c["x"] - nx * push, c["y"] - ny * push, c["a"]):
            c["x"] -= nx * push
            c["y"] -= ny * push

    def knock(self, o, power=1.0):
        """On fonce dans une voiture : elle est repoussee, et nous, on passe."""
        c = self.car
        dx, dy = o["x"] - c["x"], o["y"] - c["y"]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = dx / d, dy / d
        ahead = (math.cos(c["a"]) * nx + math.sin(c["a"]) * ny) * c["v"]
        if ahead > 0:
            if ahead > 1.2 and o.get("hit", 0) < 100:
                self.g.audio.play("hit")
                for _ in range(6):
                    self.parts.append([(c["x"] + o["x"]) / 2, (c["y"] + o["y"]) / 2, self.rnd.uniform(-1.5, 1.5), self.rnd.uniform(-1.5, 1.5), 16, (255, 220, 110)])
            side = 1 if math.cos(c["a"]) * ny - math.sin(c["a"]) * nx >= 0 else -1
            o["kx"] = nx * (ahead * 1.15 + 0.4) * power - math.sin(c["a"]) * side * 0.9
            o["ky"] = ny * (ahead * 1.15 + 0.4) * power + math.cos(c["a"]) * side * 0.9
            o["hit"] = 110
            c["v"] *= 0.88
        push = max(0.0, 19 - d) * 0.5
        if self.ground(o["x"] + nx * (push + 6), o["y"] + ny * (push + 6)):
            o["x"] += nx * push
            o["y"] += ny * push

    def slide(self, o):
        """Une voiture poussee glisse, puis s'arrete contre les murs."""
        for k, v in (("x", "kx"), ("y", "ky")):
            nx, ny = o["x"] + (o[v] if k == "x" else 0), o["y"] + (o[v] if k == "y" else 0)
            if self.ground(nx + (6 if o[v] > 0 else -6) * (k == "x"), ny + (6 if o[v] > 0 else -6) * (k == "y")):
                o["x"], o["y"] = nx, ny
            else:
                o[v] *= -0.3
            o[v] *= 0.93

    def update_car(self, inp):
        g, c = self.g, self.car
        # HAUT : gaz, BAS : frein et marche arriere, GAUCHE / DROITE : volant.
        # Des qu'on lache le volant, la voiture se remet toute seule dans l'axe de la rue.
        gas = inp.up and self.fuel > 0
        side = int(inp.right) - int(inp.left)
        self.steer += clamp(side - self.steer, -0.22, 0.22)
        limit = 3.0 if self.ground(c["x"], c["y"]) >= 200 else 1.6
        if side:
            limit *= 0.78  # il ralentit un peu dans les virages
        if gas:
            c["v"] += clamp(limit - c["v"], -0.08, 0.075)
        elif inp.down and self.fuel > 0:
            c["v"] = max(-1.5, c["v"] - (0.16 if c["v"] > 0 else 0.07))
        else:
            c["v"] *= 0.965
        grip = clamp(c["v"] / 1.1, -1, 1)
        if (gas or inp.down) and abs(grip) < 0.5:  # presque a l'arret : on braque quand meme
            grip = 0.5 if gas else -0.5
        turn = self.steer * 0.056 * grip
        if not side and c["v"] > 0.5:
            axis = self.road_axis(c["x"], c["y"], c["a"])
            if axis is not None:
                da = (axis - c["a"] + math.pi) % (2 * math.pi) - math.pi
                turn += clamp(da * 0.12, -0.035, 0.035) * min(1.0, c["v"] / 1.5)
        if self.honk:
            self.honk -= 1
        if inp.attack_pressed and self.honk < 12:  # TUUUT !
            self.klaxon()
        c["a"] += turn
        ca, sa = math.cos(c["a"]), math.sin(c["a"])
        for d, e in ((11, 0), (-11, 0), (8, 5), (8, -5), (-8, 5), (-8, -5)):
            ex, ey = ca * d - sa * e, sa * d + ca * e
            if not self.ground(c["x"] + ex, c["y"] + ey):
                n = math.hypot(ex, ey)
                if self.ground(c["x"] - ex / n * 1.4, c["y"] - ey / n * 1.4):
                    c["x"] -= ex / n * 1.4
                    c["y"] -= ey / n * 1.4
        nx, ny = c["x"] + math.cos(c["a"]) * c["v"], c["y"] + math.sin(c["a"]) * c["v"]
        if self.car_ok(nx, ny, c["a"]):
            c["x"], c["y"] = nx, ny
        else:  # on glisse le long du mur, ou on rebondit
            slid = False
            for da in (0.35, -0.35, 0.8, -0.8):
                a = c["a"] + da
                nx, ny = c["x"] + math.cos(a) * c["v"] * 0.6, c["y"] + math.sin(a) * c["v"] * 0.6
                if self.car_ok(nx, ny, c["a"] + da * 0.12):
                    c["x"], c["y"] = nx, ny
                    c["a"] += da * 0.12
                    c["v"] *= 0.93
                    slid = True
                    break
            if not slid:
                if abs(c["v"]) > 1.2:
                    g.audio.play("block")
                c["v"] *= -0.35
                for k in range(8):  # jamais coince : on est repousse vers la rue
                    a = k * math.pi / 4
                    if self.ground(c["x"] + math.cos(a) * 15, c["y"] + math.sin(a) * 15):
                        c["x"] += math.cos(a) * 0.5
                        c["y"] += math.sin(a) * 0.5
        if self.fuel > 0 and abs(c["v"]) > 0.3:
            self.fuel = max(0.0, self.fuel - 0.021)
            if self.fuel <= 0:
                self.pop("Plus de bière, la voiture s'arrête ! ESPACE : descendre", (255, 160, 110), 200)
                g.audio.play("wrong")
        for p in self.peds:  # oups, les passants
            if p["st"] == "walk" and abs(c["v"]) > 0.9 and math.hypot(p["x"] - c["x"], p["y"] - c["y"]) < 11:
                p["st"], p["n"] = "flat", 420
                p["a"] = c["a"] + self.rnd.uniform(-0.7, 0.7)
                self.stains = self.stains[-24:] + [[p["x"], p["y"], 0.0, self.rnd.randrange(1000)]]
                for _ in range(12):
                    q = c["a"] + self.rnd.uniform(-1.0, 1.0)
                    v = self.rnd.uniform(0.4, 2.0)
                    self.parts.append([p["x"], p["y"], math.cos(q) * v, math.sin(q) * v, self.rnd.randint(8, 18), (176, 18, 26)])
                g.audio.play("stomp")
                self.pop(self.rnd.choice(["Aïe !", "Mes frites !", "Hé, m'fi !", "Ouille, m'pied !"]), (255, 220, 190), 50)
                self.heat += 1
                if self.heat >= 3:
                    self.heat = 0
                    self.crime()
        for o in self.cars + self.parked:
            if math.hypot(o["x"] - c["x"], o["y"] - c["y"]) < 18:
                self.knock(o, 0.8 if "road" not in o else 1.0)
        for o in self.cops:
            d = math.hypot(o["x"] - c["x"], o["y"] - c["y"])
            if d < 18:
                self.ram_cop(o)
            if d < 25 and c["v"] > 0:  # elle colle au pare-chocs et nous freine ; a plusieurs, elle nous bloque
                c["v"] *= self.DRAG
        if inp.space_pressed and abs(c["v"]) < 1.2:
            for a in (math.pi / 2, -math.pi / 2, math.pi, 0):
                x, y = c["x"] + math.cos(c["a"] + a) * 14, c["y"] + math.sin(c["a"] + a) * 14
                if self.ground(x, y):
                    self.foot = {"x": x, "y": y, "a": 0.0, "walk": 0}
                    c["v"] = 0.0
                    g.audio.play("key")
                    break

    def update_foot(self, inp):
        g, f = self.g, self.foot
        dx, dy = int(inp.right) - int(inp.left), int(inp.down) - int(inp.up)
        if dx or dy:
            f["a"] = math.atan2(dy, dx)
            sp = 1.5 if dx and dy else 1.9
            f["walk"] += 1
            if self.ground(f["x"] + dx * (sp + 3), f["y"]):
                f["x"] += dx * sp * (0.8 if dx and dy else 1)
            if self.ground(f["x"], f["y"] + dy * (sp + 3)):
                f["y"] += dy * sp * (0.8 if dx and dy else 1)
        near = None
        for i, s in enumerate(CITY_SPOTS["shops"]):
            sx, sy = cw(s)
            if math.hypot(f["x"] - sx, f["y"] - sy) < 24 and not self.shop_wait.get(i) and not self.carry:
                near = i
        if near is None:
            self.rob = 0
        else:
            self.rob += 1
            if self.rob == 1:
                self.pop("Cambriolage en cours...", (255, 200, 120), 80)
            if self.rob >= 80:
                self.rob = 0
                self.carry = 6
                self.shop_wait[near] = 60 * FPS
                self.pop("Un bac de bières ! Vite, à la voiture !", (255, 230, 100), 130)
                g.add_beer(3)
                self.crime(2)
        if inp.space_pressed:
            best, bd = None, 26
            for o in [self.car] + self.cars + self.parked:
                d = math.hypot(o["x"] - f["x"], o["y"] - f["y"])
                if d < bd:
                    best, bd = o, d
            if best is None:
                return
            g.audio.play("block")
            if best is not self.car:  # vol de voiture !
                self.parked = (self.parked + [self.car])[-4:]
                if best in self.parked:
                    self.parked.remove(best)
                    self.car = best
                else:
                    self.cars.remove(best)
                    self.car = {"x": best["x"], "y": best["y"], "a": best["a"], "v": 0.0, "kind": best["kind"]}
                    if not self.car_ok(self.car["x"], self.car["y"], self.car["a"]):
                        self.car["a"] += math.pi / 2
                    self.pop("Vol de voiture !", (255, 200, 90))
                    self.crime()
                self.fuel = max(self.fuel, 45.0)
            self.foot = None
            if self.carry:
                self.carry = 0
                self.fuel = 100.0
                self.pop("Le plein de bière !", (255, 230, 100))
                g.audio.play("beer")

    def update_town(self):
        rnd = self.rnd
        px, py = self.pos()
        for o in self.cars:  # la circulation suit les rues, a droite
            pts = [cw(p) for p in CITY_ROADS[o["road"]][2]]
            a, b = pts[o["seg"]], pts[o["seg"] + 1]
            ln = math.hypot(b[0] - a[0], b[1] - a[1])
            if o["hit"]:  # bousculee : elle glisse, puis reprend sa route
                o["hit"] -= 1
                self.slide(o)
                continue
            if o["wait"]:
                o["wait"] -= 1
            else:
                o["u"] += o["dir"] * o["v"] / ln
                if o["u"] > 1 or o["u"] < 0:
                    o["seg"] += o["dir"]
                    if not 0 <= o["seg"] < len(pts) - 1:
                        o["dir"] = -o["dir"]
                        o["seg"] = clamp(o["seg"], 0, len(pts) - 2)
                        o["u"] = clamp(o["u"], 0.0, 1.0)
                    else:
                        o["u"] = 0.0 if o["dir"] > 0 else 1.0
                    a, b = pts[o["seg"]], pts[o["seg"] + 1]
                    ln = math.hypot(b[0] - a[0], b[1] - a[1])
            hx, hy = (b[0] - a[0]) / ln * o["dir"], (b[1] - a[1]) / ln * o["dir"]
            off = CITY_ROADS[o["road"]][1] * 0.24
            x, y = a[0] + (b[0] - a[0]) * o["u"] - hy * off, a[1] + (b[1] - a[1]) * o["u"] + hx * off
            if abs(x - o["x"]) + abs(y - o["y"]) > 6 and o["x"]:  # elle revient doucement dans sa file
                o["wait"] = max(o["wait"], 2)
            o["x"] += clamp(x - o["x"], -1.1, 1.1) if o["x"] else x
            o["y"] += clamp(y - o["y"], -1.1, 1.1) if o["y"] else y
            o["a"] = math.atan2(hy, hx)
            d = (px - o["x"]) * hx + (py - o["y"]) * hy
            if 0 < d < 36 and abs((px - o["x"]) * hy - (py - o["y"]) * hx) < 11:
                o["wait"] = max(o["wait"], 8)
        for o in self.parked:
            if o.get("hit"):
                o["hit"] -= 1
                self.slide(o)
        tries = 0
        while len(self.peds) < 24 and tries < 60:  # les passants, sur les trottoirs autour de la camera
            tries += 1
            a = rnd.uniform(0, 6.3)
            r = rnd.uniform(40 if self.t < 5 else 215, 330)
            x, y = px + math.cos(a) * r, py + math.sin(a) * r
            if self.ground(x, y) == 200:
                self.peds.append({"x": x, "y": y, "a": rnd.uniform(0, 6.3), "st": "walk", "n": 0, "look": rnd.randrange(24),
                                  "v": rnd.uniform(0.3, 0.55), "side": rnd.choice((-1, 1)), "ph": rnd.randrange(60)})
        for p in self.peds:
            if p["st"] == "flat":
                p["n"] -= 1
                continue
            if p.get("run"):
                self.flee(p)
                continue
            for da in (0, 0.25, -0.25, 0.5, -0.5, 0.8, -0.8, 1.2, -1.2, 1.7, -1.7, 2.3, -2.3, math.pi):  # il suit le trottoir
                a = p["a"] + da * p["side"]
                c, s = math.cos(a), math.sin(a)
                if self.ground(p["x"] + c * 6, p["y"] + s * 6) == 200 and self.ground(p["x"] + c * p["v"], p["y"] + s * p["v"]) == 200:
                    p["a"] = a
                    p["x"] += c * p["v"]
                    p["y"] += s * p["v"]
                    break
            else:
                p["a"] += 0.7
        for q in self.stains:
            q[2] = min(1.0, q[2] + 0.02)
        self.peds = [p for p in self.peds if math.hypot(p["x"] - px, p["y"] - py) < 420 and (p["st"] == "walk" or p["n"] > 0)]

    def update_cops(self):
        g = self.g
        if not self.stars:
            self.cops = []
            self.busted = max(0, self.busted - 1)
            return
        px, py = self.pos()
        self.flow_t -= 1
        if self.flow_t <= 0 or not self.flow:
            self.flow_t = 40
            self.flow = self.make_flow(px, py)
        if len(self.cops) < self.COPS[self.stars] and self.t % 66 == 0 and self.flow:
            far = [c for c, d in self.flow.items() if 14 < d < 30 and (abs(c[0] * 16 - px) > 210 or abs(c[1] * 16 - py) > 125)]
            if far:
                c = self.rnd.choice(far)
                self.cops.append({"x": c[0] * 16 + 8.0, "y": c[1] * 16 + 8.0, "a": 0.0, "v": 0.0})
        close = False
        slow = self.foot is not None or abs(self.car["v"]) < self.SLOW
        for i, c in enumerate(self.cops):
            if c.get("hit"):  # la police aussi se laisse bousculer
                c["hit"] -= 2
                self.slide(c)
                continue
            d = math.hypot(px - c["x"], py - c["y"])
            goal = (px, py) if d < 40 else self.follow(self.flow, c["x"], c["y"])
            if goal is None:
                c["x"] = -9999
                continue
            want = math.atan2(goal[1] - c["y"], goal[0] - c["x"])
            da = (want - c["a"] + math.pi) % (2 * math.pi) - math.pi
            c["a"] += clamp(da, -0.12, 0.12)
            c["v"] += clamp((self.CHASE + 0.11 * self.stars) * (0.5 if abs(da) > 0.9 else 1.0) * ((0.3 if slow else 0.65) if d < 22 else 1) - c["v"], -0.12, 0.067)
            nx, ny = c["x"] + math.cos(c["a"]) * c["v"], c["y"] + math.sin(c["a"]) * c["v"]
            if self.ground(nx, ny):
                c["x"], c["y"] = nx, ny
            else:
                c["x"] += clamp(goal[0] - c["x"], -1.2, 1.2)
                c["y"] += clamp(goal[1] - c["y"], -1.2, 1.2)
            for o in self.cops[:i]:
                if math.hypot(o["x"] - c["x"], o["y"] - c["y"]) < 18:
                    c["v"] *= 0.8
            close = close or d < 28
        self.cops = [c for c in self.cops if c["x"] > -9000]
        self.busted = clamp(self.busted + (1 if close and slow else -1), 0, 100)
        if self.busted >= 70:
            self.busted = self.stars = self.heat = 0
            self.cops = []
            self.money = max(0, self.money - 10)
            self.carry = 0
            self.freeze = 70
            self.fuel = max(self.fuel, 40.0)
            self.pop("Arrêté ! Amende : 10 euros", (255, 120, 110), 150)
            g.audio.play("wrong")

    # ------------------------------------------ dessin
    def draw_jets(self, surf, ox, oy):
        """Les jets d'eau de la place Charles II : huit jets en couronne et un grand au milieu."""
        cx, cy = cw((635, 215))
        cx, cy = cx - ox, cy - oy
        if not (-60 < cx < W + 60 and -20 < cy < H + 80):
            return
        t = self.t
        order = sorted((math.sin(k * math.tau / 8) * 16, math.cos(k * math.tau / 8) * 16, k) for k in range(8))
        jets = [j for j in order if j[0] < -1] + [(0.0, 0.0, 8)] + [j for j in order if j[0] >= -1]
        for dy, dx, k in jets:
            x, y = int(cx + dx), int(cy + dy)
            h = int(30 + 6 * math.sin(t * 0.07)) if k == 8 else int(15 + 7 * math.sin(t * 0.06 + k * math.pi / 2))
            r = 3 + int(t * 0.2 + k * 2) % 5  # les ronds dans l'eau
            pygame.draw.ellipse(surf, (214, 236, 244), (x - r, y - r // 2, 2 * r, r), 1)
            w = 3 if k == 8 else 2
            surf.fill((168, 212, 232), (x - w // 2 - 1, y - h, w + 2, h))
            surf.fill((244, 252, 255), (x - w // 2, y - h, w, h))
            for q in range(7 if k == 8 else 4):  # l'eau qui retombe de chaque cote
                u = (t * 0.035 + q / (7.0 if k == 8 else 4.0) + k * 0.13) % 1.0
                for sd in (-1, 1):
                    sx = x + sd * u * (13 if k == 8 else 6)
                    sy = y - h - math.sin(u * math.pi) * 3 + u * u * h
                    surf.fill((236, 248, 255) if q % 2 else (186, 222, 238), (int(sx), int(sy), 2, 2))

    def draw(self, surf):
        g = self.g
        px, py = self.pos()
        if not self.foot:
            px += math.cos(self.car["a"]) * self.car["v"] * 12
            py += math.sin(self.car["a"]) * self.car["v"] * 12
        if not hasattr(self, "cam"):
            self.cam = [px, py]
        self.cam[0] += (px - self.cam[0]) * 0.12
        self.cam[1] += (py - self.cam[1]) * 0.12
        ox, oy = int(clamp(self.cam[0] - W // 2, 0, CITY_W - W)), int(clamp(self.cam[1] - H // 2, 0, CITY_H - H))
        surf.blit(self.img, (0, 0), (ox, oy, W, H))

        def spot(p, col, label, r=15):
            x, y = cw(p)
            x, y = int(x - ox), int(y - oy)
            if -60 < x < W + 60 and -40 < y < H + 40:
                pygame.draw.circle(surf, col, (x, y), r + int(math.sin(self.t * 0.12) * 2), 2)
                g.text(surf, label, g.font_s, x, y - r - 7, col, center=True)
        spot(CITY_SPOTS["friterie"], (255, 225, 90), "Chez Robert", 18)
        for i, s in enumerate(CITY_SPOTS["shops"]):
            if not self.shop_wait.get(i):
                spot(s, (255, 150, 90), "Magasin de nuit")
        for s in CITY_SPOTS["garages"]:
            spot(s, (255, 170, 250), "Peinture")
        if self.job:
            spot(self.job[1], (130, 255, 130), self.job[0], 20)

        def top(kind, o):
            x, y = o["x"] - ox, o["y"] - oy
            if -20 < x < W + 20 and -20 < y < H + 20:
                img = pygame.transform.rotate(make_top_car(kind), -math.degrees(o["a"]))
                r = img.get_rect(center=(int(x), int(y)))
                surf.blit(img, r)
        for q in self.stains:  # le sang qui s'etale
            x, y, r = int(q[0] - ox), int(q[1] - oy), 6 + 7 * q[2]
            if -20 < x < W + 20 and -20 < y < H + 20:
                for k in range(5):
                    a = q[3] + k * 1.7
                    pygame.draw.circle(surf, (138, 14, 22), (int(x + math.cos(a) * r * 0.6), int(y + math.sin(a) * r * 0.45)), int(r * (0.45 + (q[3] + k * 7) % 4 * 0.08)))
                pygame.draw.circle(surf, (170, 22, 30), (x, y), int(r * 0.6))
        for p in self.peds:
            x, y = int(p["x"] - ox), int(p["y"] - oy)
            if not (-20 < x < W + 20 and -20 < y < H + 20):
                continue
            if p["st"] == "flat":
                if "img" not in p:
                    p["img"] = make_flat_ped(p["look"], p["a"])
                surf.blit(p["img"], p["img"].get_rect(center=(x, y)))
            else:
                img = make_top_ped(p["look"] % len(PED_LOOKS), ((self.t + p["ph"]) // (3 if p.get("run") else 8)) % 4, int(round(p["a"] / (math.pi / 8))) % 16)
                surf.blit(img, img.get_rect(center=(x, y)))
                if p.get("run"):  # la frousse
                    surf.fill((30, 26, 28), (x - 2, y - 19, 4, 10))
                    surf.fill((255, 226, 80), (x - 1, y - 18, 2, 5))
                    surf.fill((255, 226, 80), (x - 1, y - 12, 2, 2))
        for o in self.parked:
            top(o["kind"], o)
        for o in self.cars:
            top(o["kind"], o)
        top(self.car["kind"], self.car)
        if self.honk > 8:  # les ondes du klaxon
            c = self.car
            for k in range(3):
                r = 16 + k * 7 + (30 - self.honk) // 2
                q = [(c["x"] - ox + math.cos(c["a"] + b * 0.14) * r, c["y"] - oy + math.sin(c["a"] + b * 0.14) * r) for b in range(-4, 5)]
                pygame.draw.lines(surf, (255, 240, 170), False, q, 2)
        for c in self.cops:
            top("police", c)
            x, y = int(c["x"] - ox), int(c["y"] - oy)
            pygame.draw.circle(surf, (80, 150, 255) if (self.t // 6) % 2 else (255, 80, 80), (x, y), 3)
        if self.foot:  # le heros a pied : casquette bleue et mulet
            f = self.foot
            x, y = int(f["x"] - ox), int(f["y"] - oy)
            c, d = math.cos(f["a"]), math.sin(f["a"])
            s = math.sin(f["walk"] * 0.4) * 3
            surf.fill((240, 240, 240), (int(x + c * s - d * 2) - 1, int(y + d * s + c * 2) - 1, 3, 3))
            surf.fill((240, 240, 240), (int(x - c * s + d * 2) - 1, int(y - d * s - c * 2) - 1, 3, 3))
            pygame.draw.circle(surf, (26, 22, 24), (x, y), 5)
            pygame.draw.circle(surf, (246, 246, 244), (x, y), 4)
            pygame.draw.line(surf, HAIR, (x, y), (x - c * 7, y - d * 7), 4)
            pygame.draw.circle(surf, (40, 90, 200), (x, y), 3)
            if self.carry:
                surf.blit(g.art.beer, (x - 5, y - 18))
            if self.rob:
                surf.fill((30, 26, 30), (x - 16, y - 24, 32, 5))
                surf.fill((255, 170, 80), (x - 15, y - 23, int(30 * self.rob / 80.0), 3))
        self.draw_jets(surf, ox, oy)
        if self.busted > 6 and not self.freeze:  # ils sont en train de nous coincer
            x, y = int(self.pos()[0] - ox), int(self.pos()[1] - oy)
            surf.fill((24, 22, 30), (x - 21, y - 31, 42, 6))
            surf.fill((255, 70, 70) if (self.t // 6) % 2 else (80, 150, 255), (x - 20, y - 30, int(40 * min(1.0, self.busted / 70.0)), 4))
        for p in self.parts:
            surf.fill(p[5], (int(p[0] - ox), int(p[1] - oy), 2, 2))
        # la fleche vers l'objectif
        tx, ty = self.target()
        hx, hy = self.pos()
        a = math.atan2(ty - hy, tx - hx)
        if math.hypot(tx - hx, ty - hy) > 70:
            x, y = hx - ox + math.cos(a) * 34, hy - oy + math.sin(a) * 34
            pts = [(x + math.cos(a + b) * r, y + math.sin(a + b) * r) for b, r in ((0, 9), (2.4, 8), (math.pi, 3), (-2.4, 8))]
            pygame.draw.polygon(surf, (255, 235, 80), pts)
            pygame.draw.polygon(surf, (40, 30, 20), pts, 1)
        # le tableau de bord
        surf.fill((18, 18, 24), (0, 0, W, 21))
        g.text(surf, "%d euros" % self.money, g.font_m, 5, 4, (140, 255, 140))
        for i in range(3):
            c = (255, 215, 70) if i < self.stars and (self.t // 10) % 4 else (70, 70, 80)
            pts = [(84 + i * 13 + math.cos(-math.pi / 2 + k * math.pi / 5) * (6 if k % 2 == 0 else 2.6),
                    10 + math.sin(-math.pi / 2 + k * math.pi / 5) * (6 if k % 2 == 0 else 2.6)) for k in range(10)]
            pygame.draw.polygon(surf, c, pts)
        draw_mug_bar(surf, 142, 4, 92, self.fuel / 100.0, self.t)
        s = max(0, self.time) // FPS
        g.text(surf, "%d:%02d" % (s // 60, s % 60), g.font_m, 268, 4, (255, 255, 255) if s > 20 else (255, 120, 100))
        g.text(surf, "Record %d" % self.hub.record("cvv"), g.font_s, 318, 6, (255, 225, 110))
        surf.blit(self.mini, (W - 76, H - 59))
        pygame.draw.rect(surf, (18, 18, 24), (W - 77, H - 60, 74, 57), 1)
        for (x, y), c in (((tx, ty), (255, 235, 80)), ((hx, hy), (255, 60, 60))):
            surf.fill(c, (W - 76 + int(x * 72 / CITY_W) - 1, H - 59 + int(y * 55 / CITY_H) - 1, 3, 3))
        if self.t % 20 == 0:  # le nom de la rue
            best, bd = "", 40.0
            for n, _w, pts in CITY_ROADS:
                q = [cw(p) for p in pts]
                for u, v in zip(q, q[1:]):
                    lx, ly = v[0] - u[0], v[1] - u[1]
                    k = clamp(((hx - u[0]) * lx + (hy - u[1]) * ly) / (lx * lx + ly * ly), 0, 1)
                    d = math.hypot(u[0] + lx * k - hx, u[1] + ly * k - hy)
                    if d < bd:
                        best, bd = n, d
            if best:
                self.street = best
        g.text(surf, self.street, g.font_s, 6, H - 14, (255, 255, 255))
        for i, p in enumerate(self.pops):
            g.text(surf, p[0], g.font_m if g.font_m.size(p[0])[0] < W - 10 else g.font_s, W // 2, 36 + i * 16, p[2], center=True)
        if self.done:
            g.text(surf, "TEMPS ÉCOULÉ !", g.font_b, W // 2, 96, (255, 225, 80), center=True)

    def bot(self, inp):
        tx, ty = self.target()
        if self.t % 60 == 1 or not hasattr(self, "bflow"):
            self.bflow = self.make_flow(tx, ty, 20000, 0 if self.foot else 11)
        x, y = self.pos()
        if self.foot:
            if self.t % 60 != 1 and not getattr(self, "onfoot", False):
                self.bflow = self.make_flow(tx, ty, 20000)
            self.onfoot = True
            goal = self.follow(self.bflow, x, y) or (tx, ty)
            if self.carry and math.hypot(self.car["x"] - x, self.car["y"] - y) < 22:
                inp.space_pressed = True
            if math.hypot(tx - x, ty - y) < 14 and not self.carry:
                return
            inp.left, inp.right, inp.up, inp.down = goal[0] < x - 2, goal[0] > x + 2, goal[1] < y - 2, goal[1] > y + 2
            return
        self.onfoot = False
        shop = self.fuel < 18
        d = math.hypot(tx - x, ty - y)
        if (shop and d < 40) or self.fuel <= 0:
            inp.space_pressed = abs(self.car["v"]) < 0.8
            return
        goal = self.follow(self.bflow, x, y)
        if goal is None or d < 24:
            goal = (tx, ty)
            if d > 40:  # hors du champ : on rejoint la case praticable la plus proche
                goal = min(((c[0] * 16 + 8, c[1] * 16 + 8) for c in self.bflow), key=lambda c: (c[0] - x) ** 2 + (c[1] - y) ** 2)
        else:  # on regarde quelques cases plus loin, pour ne pas raser les murs
            for _ in range(2):
                ahead = self.follow(self.bflow, *goal)
                if ahead is None or not all(self.car_ok(x + (ahead[0] - x) * k / 6, y + (ahead[1] - y) * k / 6, math.atan2(ahead[1] - y, ahead[0] - x)) for k in range(1, 7)):
                    break
                goal = ahead
        a = math.atan2(goal[1] - y, goal[0] - x)
        self.slow = getattr(self, "slow", 0) + 1 if abs(self.car["v"]) < 0.4 else 0
        if self.slow > 70 or getattr(self, "back", 0) > 0:  # coince : il essaie ailleurs
            if self.slow > 70:
                self.back, self.side, self.slow = 30, self.rnd.uniform(-2, 2), 0
            self.back -= 1
            a += self.side
        d = (a - self.car["a"] + math.pi) % (2 * math.pi) - math.pi
        v = self.car["v"]
        inp.right, inp.left = d > 0.12, d < -0.12
        inp.up, inp.down = v < (3.0 if abs(d) < 0.5 else 1.1), v > (3.6 if abs(d) < 0.5 else 1.7)
        if getattr(self, "back", 0) > 0:
            inp.up, inp.down = False, True
        inp.attack_pressed = self.t % 90 == 0


# ------------------------------------------------------------------ borne 2 : Carolo Kart
KART_COLS = {"MULET": (205, 40, 45), "KIKI": (245, 205, 50), "PIGEON": (130, 140, 160), "RAT": (120, 90, 80)}


def make_kart(name):
    """Un kart et son pilote vus de dos (48x44)."""
    s = pygame.Surface((48, 44), pygame.SRCALPHA)
    k, c = (26, 24, 28), KART_COLS[name]
    for x in (1, 37):
        pygame.draw.rect(s, k, (x, 26, 10, 17), border_radius=3)
        for y in (29, 33, 37):
            s.fill((70, 70, 76), (x + 2, y, 6, 1))
    pygame.draw.rect(s, k, (9, 24, 30, 16), border_radius=4)
    pygame.draw.rect(s, c, (10, 25, 28, 13), border_radius=3)
    s.fill(tuple(int(v * 0.7) for v in c), (12, 33, 24, 4))
    for x in (15, 30):
        pygame.draw.circle(s, (200, 200, 208), (x, 38), 3)
        pygame.draw.circle(s, k, (x, 38), 1)
    if name == "MULET":
        for i in range(8):
            s.fill((246, 246, 244) if i % 2 else (24, 24, 28), (16 + i * 2, 16, 2, 12))
        pygame.draw.circle(s, k, (24, 11), 8)
        pygame.draw.circle(s, HAIR, (24, 11), 7)
        pygame.draw.ellipse(s, (40, 90, 200), (17, 2, 14, 9))
    elif name == "KIKI":
        pygame.draw.rect(s, (60, 125, 215), (16, 16, 16, 12), border_radius=3)
        pygame.draw.circle(s, k, (24, 11), 8)
        pygame.draw.circle(s, SKIN, (24, 11), 7)
        pygame.draw.ellipse(s, (250, 215, 40), (17, 2, 14, 9))
        pygame.draw.rect(s, (70, 42, 20), (18, 10, 12, 4))
    elif name == "PIGEON":
        pygame.draw.ellipse(s, k, (14, 10, 20, 20))
        pygame.draw.ellipse(s, (150, 155, 165), (15, 11, 18, 18))
        pygame.draw.circle(s, (105, 110, 124), (24, 9), 7)
        pygame.draw.rect(s, (80, 145, 120), (18, 13, 12, 3))
        pygame.draw.polygon(s, (105, 110, 124), [(20, 24), (28, 24), (24, 32)])
    else:
        pygame.draw.ellipse(s, k, (14, 12, 20, 18))
        pygame.draw.ellipse(s, (118, 104, 98), (15, 13, 18, 16))
        for x in (16, 32):
            pygame.draw.circle(s, k, (x, 5), 5)
            pygame.draw.circle(s, (230, 150, 160), (x, 5), 3)
        pygame.draw.circle(s, (118, 104, 98), (24, 10), 7)
        pygame.draw.lines(s, (230, 150, 160), False, [(24, 28), (30, 32), (38, 30), (44, 34)], 2)
    return s


def make_can(col):
    """Une canette de CARA (vue de face)."""
    s = pygame.Surface((20, 26), pygame.SRCALPHA)
    pygame.draw.rect(s, (24, 22, 26), (0, 0, 20, 26), border_radius=4)
    pygame.draw.rect(s, col, (1, 1, 18, 24), border_radius=3)
    s.fill((214, 216, 224), (3, 1, 14, 3))
    s.fill((214, 216, 224), (3, 22, 14, 2))
    s.fill((250, 250, 244), (1, 9, 18, 8))
    for i, rows in enumerate((("111", "100", "100", "111"), ("111", "101", "111", "101"), ("110", "101", "110", "101"), ("111", "101", "111", "101"))):
        for y, r in enumerate(rows):  # CARA, en tout petit
            for x, ch in enumerate(r):
                if ch == "1":
                    s.fill((40, 34, 40), (2 + i * 4 + x, 11 + y, 1, 1))
    return s


def make_cornet():
    """Un petit cornet de papier blanc, plein de frites."""
    s = pygame.Surface((22, 28), pygame.SRCALPHA)
    rnd = random.Random(4)
    for k in range(9):
        x = 3 + k * 2
        x2, y2 = x + rnd.randint(-2, 2), rnd.randint(1, 5)
        pygame.draw.line(s, (150, 96, 20), (x, 13), (x2, y2), 4)
        pygame.draw.line(s, (246, 198, 72), (x, 13), (x2, y2), 2)
    pygame.draw.polygon(s, (60, 52, 50), [(0, 10), (21, 10), (12, 27), (9, 27)])
    pygame.draw.polygon(s, (252, 250, 244), [(2, 11), (19, 11), (11, 26), (10, 26)])
    pygame.draw.polygon(s, (222, 218, 206), [(14, 11), (19, 11), (11, 26)])
    return s


def make_crowd(kind, frame):
    """Le public de la course (2 images) : Gille de Binche, supporters, Thomas et son echarpe."""
    if kind == "gille":
        s = pygame.Surface((48, 74), pygame.SRCALPHA)
        draw_gille(s, 22, 73, 10 + frame * 21, frame == 1)
        return s
    s = pygame.Surface((46, 60), pygame.SRCALPHA)
    k = (26, 22, 24)

    def man(x, up, shirt, hair, skin=SKIN):
        y = 14 - up
        for lx in (x + 1, x + 8):
            s.fill(k, (lx - 1, y + 26, 7, 60 - y - 26))
            s.fill((44, 54, 96), (lx, y + 26, 5, 58 - y - 26))
        pygame.draw.rect(s, k, (x - 2, y + 9, 18, 19), border_radius=4)
        for i in range(7):
            s.fill(shirt[i % 2], (x + i * 2, y + 10, 2, 17))
        pygame.draw.circle(s, k, (x + 7, y + 3), 7)
        pygame.draw.circle(s, skin, (x + 7, y + 3), 6)
        pygame.draw.rect(s, hair, (x + 1, y - 4, 13, 5), border_radius=2)
        s.fill(k, (x + 4, y + 3, 2, 2))
        s.fill(k, (x + 9, y + 3, 2, 2))
        s.fill((150, 40, 40), (x + 5, y + 6, 5, 2 + frame))
    zebra = ((24, 24, 28), (246, 246, 244))
    if kind == "thomas":  # les bras leves, l'echarpe du Sporting tendue au-dessus de la tete
        man(16, frame * 2, zebra, (92, 58, 32))
        y = 14 - frame * 2
        for side in (-1, 1):
            pygame.draw.line(s, k, (23 + side * 8, y + 13), (23 + side * 17, y - 6), 5)
            pygame.draw.line(s, SKIN, (23 + side * 8, y + 13), (23 + side * 17, y - 6), 3)
        s.fill(k, (1, y - 13, 44, 9))
        for i in range(14):
            s.fill(zebra[i % 2], (2 + i * 3, y - 12, 3, 7))
        for i in range(4):
            s.fill((246, 246, 244), (2 + i * 2, y - 5, 1, 4))
            s.fill((246, 246, 244), (37 + i * 2, y - 5, 1, 4))
    else:
        man(4, frame * 3, zebra, (60, 40, 26))
        man(26, 3 - frame * 3, zebra, (190, 150, 80), (222, 170, 130))
        pygame.draw.line(s, (120, 90, 60), (22, 30), (22, 2), 2)  # un petit drapeau
        for i in range(3):
            s.fill([(24, 24, 28), (250, 212, 40), (225, 40, 48)][i], (24 + i * 5, 2 + (i + frame) % 2, 5, 9))
    return s


def make_street_prop(kind, k):
    """Les bords de la piste : maisons de briques, lampadaires, supporters."""
    rnd = random.Random(k)
    if kind == "lamp":
        s = pygame.Surface((24, 80), pygame.SRCALPHA)
        s.fill((60, 64, 72), (10, 8, 3, 72))
        pygame.draw.line(s, (60, 64, 72), (11, 8), (20, 4), 3)
        s.fill((255, 240, 170), (16, 5, 8, 4))
        return s
    if kind == "fan":
        s = pygame.Surface((30, 40), pygame.SRCALPHA)
        for x in (3, 16):
            for i in range(5):
                s.fill((246, 246, 244) if i % 2 else (24, 24, 28), (x + i * 2, 16, 2, 14))
            pygame.draw.circle(s, SKIN, (x + 5, 11), 4)
            s.fill((90, 56, 30), (x + 1, 6, 8, 3))
            s.fill((44, 60, 104), (x + 1, 30, 8, 10))
        return s
    s = pygame.Surface((60, 130), pygame.SRCALPHA)  # le beffroi
    s.fill((190, 180, 156), (12, 40, 36, 90))
    for y in range(44, 130, 6):
        pygame.draw.line(s, (164, 154, 130), (12, y), (47, y))
    pygame.draw.circle(s, (240, 238, 226), (30, 58), 9)
    pygame.draw.line(s, (30, 30, 34), (30, 58), (30, 52), 2)
    pygame.draw.line(s, (30, 30, 34), (30, 58), (35, 60), 2)
    pygame.draw.polygon(s, (72, 92, 98), [(8, 40), (52, 40), (38, 18), (22, 18)])
    pygame.draw.circle(s, (84, 108, 112), (30, 14), 9)
    s.fill((84, 108, 112), (29, 0, 3, 8))
    return s


def make_facade(k):
    """Deux maisons mitoyennes vues bien de face (128x104) : le jeu les plaque ensuite le long de la route."""
    rnd = random.Random(700 + k)
    s = pygame.Surface((128, 104))
    walls = [(128, 126, 126), (112, 92, 86), (142, 138, 132), (100, 102, 110), (124, 84, 74), (150, 146, 140), (108, 106, 108), (118, 98, 90)]
    for h in range(2):
        x, c = h * 64, walls[(k * 2 + h * 3) % 8]
        dark, light = tuple(int(v * 0.84) for v in c), tuple(min(255, int(v * 1.22)) for v in c)
        s.fill((70, 74, 84), (x, 0, 64, 20))  # les ardoises
        for y in (4, 9, 14):
            s.fill((58, 62, 72), (x, y, 64, 1))
        if (k + h) % 2:  # une lucarne
            s.fill((176, 174, 170), (x + 24, 4, 15, 14))
            s.fill((58, 66, 80), (x + 26, 6, 11, 11))
        s.fill(c, (x, 20, 64, 84))
        for y in range(23, 104, 4):
            s.fill(dark, (x, y, 64, 1))
        s.fill(light, (x, 19, 64, 3))
        s.fill(light, (x, 60, 64, 2))
        for wx in (6, 25, 44):  # l'etage
            s.fill((206, 204, 198), (x + wx - 1, 28, 16, 27))
            s.fill((232, 208, 140) if rnd.random() < 0.22 else (56, 64, 78), (x + wx + 1, 30, 12, 22))
            s.fill((206, 204, 198), (x + wx + 6, 30, 2, 22))
        if (k + h) % 3 == 0:  # un magasin
            s.fill([(120, 46, 44), (52, 74, 104), (62, 88, 72)][k % 3], (x + 3, 64, 58, 8))
            s.fill((186, 190, 192), (x + 5, 73, 36, 26))
            s.fill((96, 108, 120), (x + 7, 75, 32, 22))
        else:
            for wx in (6, 25):
                s.fill((206, 204, 198), (x + wx - 1, 68, 16, 23))
                s.fill((232, 208, 140) if rnd.random() < 0.22 else (56, 64, 78), (x + wx + 1, 70, 12, 19))
        s.fill((206, 204, 198), (x + 44, 68, 15, 36))
        s.fill([(74, 50, 44), (48, 58, 74), (60, 66, 60), (84, 80, 78)][(k + h) % 4], (x + 46, 70, 11, 34))
        s.fill((84, 84, 88), (x, 99, 44, 5))
        s.fill(tuple(int(v * 0.6) for v in c), (x, 20, 1, 84))
    return s


class KartGame:
    """Course de karts dans les rues de Charleroi : trois tours, des bieres et des canettes de CARA."""
    title = "CAROLO KART"
    helps = ["Trois tours dans Charleroi : il faut finir premier !", "Flèches : tourner, accélérer, freiner",
             "Roule sur les bacs : bière (turbo), CARA verte (tout droit),", "CARA rouge (elle vise), frites grasses... ESPACE : utiliser"]
    HOR, F_Y, F_X = 84, 262.0, 470.0
    ME = 2.5
    LAPS = 3
    TOP = 0.40

    def __init__(self, hub):
        self.g, self.hub = hub.g, hub
        rnd = random.Random(1911)
        self.curve = []
        for n, c in ((30, 0), (40, .011), (22, 0), (34, -.015), (24, 0), (46, .008), (28, .018), (26, 0), (40, -.012), (20, .013), (30, -.009), (40, 0)):
            for i in range(n):
                self.curve.append(c * math.sin(math.pi * (i + 0.5) / n) * 1.4)
        self.N = len(self.curve)
        self.props = {}
        for i in range(self.N):
            if i % 10 == 5:
                self.props.setdefault(i, []).append(("lamp", 0, -1 if i % 20 == 5 else 1))
            if i % 5 == 3:  # le public, tout le long du parcours
                side = 1 if i % 2 else -1
                who = ("gille", "fan", "thomas", "gille", "fan")[i // 5 % 5]
                self.props.setdefault(i, []).append((who, 0, side))
                if i % 15 == 3:
                    self.props[i].append(("gille" if who != "gille" else "fan", 0, -side))
        self.props[self.N // 2 + 1] = [("tower", 0, 1)]
        # les maisons, des deux cotes : (facade, hauteur), une toutes les quatre longueurs de route
        self.houses = {(i, sd): (rnd.randrange(8), rnd.choice((150, 165, 182, 200))) for i in range(0, self.N, 4) for sd in (-1, 1)}
        self.crates = {}
        for i in (44, 118, 190, 262, 330):
            for x in (-0.55, 0.0, 0.55):
                self.crates[(i, x)] = 0
        art = self.g.art
        if not hasattr(art, "karts"):
            art.karts = {n: make_kart(n) for n in KART_COLS}
            art.cans = {"verte": make_can((60, 150, 70)), "rouge": make_can((205, 45, 45))}
            art.facades = []
            for k in range(8):  # quatre versions, de plus en plus noyees dans la brume grise
                full = make_facade(k)
                art.facades.append([])
                for n in range(4):
                    img = pygame.transform.smoothscale(full, (128 >> (n // 2), 104)) if n > 1 else full.copy()
                    fog = pygame.Surface(img.get_size())
                    fog.fill((168, 172, 178))
                    fog.set_alpha(n * 34)
                    img.blit(fog, (0, 0))
                    art.facades[k].append(img)
            art.props = {}
            for k in ("lamp", "tower"):
                art.props[(k, 0)] = make_street_prop(k, 0)
            for k in ("gille", "fan", "thomas"):
                art.props[(k, 0)], art.props[(k, 1)] = make_crowd(k, 0), make_crowd(k, 1)
            art.cornet = make_cornet()
        self.t = 0
        self.count = 200
        self.rnd = random.Random()

        def racer(name, z, x, top):
            return {"name": name, "z": z, "x": x, "v": 0.0, "top": top, "item": None, "spin": 0, "boost": 0, "end": 0, "lane": x, "use": 0}
        self.me = racer("MULET", 0.0, -0.3, self.TOP)
        self.all = [self.me, racer("KIKI", 3.0, 0.35, 0.374), racer("PIGEON", 2.0, -0.4, 0.366), racer("RAT", 1.0, 0.4, 0.357)]
        self.shots, self.slicks = [], []
        self.pops = []
        self.got = 0
        self.lean = 0.0
        self.rank = 4
        self.end = 0

    def pop(self, text, col=(255, 255, 255), life=60):
        self.pops = self.pops[-1:] + [[text, life, col]]

    def give(self, r):
        r["item"] = self.rnd.choice(["biere", "biere", "verte", "rouge", "frites"] if r is self.me else ["biere", "verte", "rouge", "frites"])
        r["use"] = self.rnd.randint(50, 200)

    def use(self, r):
        it, r["item"] = r["item"], None
        g = self.g
        mine = r is self.me
        if it == "biere":
            r["boost"] = 95
            if mine:
                g.audio.play("power")
                self.pop("Turbo bière !", (255, 225, 90))
        elif it in ("verte", "rouge"):
            self.shots.append({"z": r["z"] + 1.0, "x": r["x"], "kind": it, "own": r, "n": 330, "vx": 0.0})
            if mine:
                g.audio.play("swing")
        elif it == "frites":
            self.slicks.append({"z": r["z"] - 1.6, "x": r["x"], "n": 60 * 30})
            if mine:
                g.audio.play("splash")
                self.pop("Frites grasses !", (255, 215, 90))

    def crash(self, r, why):
        if r["spin"] or r["end"]:
            return
        r["spin"] = 62
        r["boost"] = 0
        r["v"] *= 0.35
        if r is self.me:
            self.g.audio.play("hurt")
            self.pop(why, (255, 150, 120))
        elif 0 < r["z"] - self.me["z"] < 30:
            self.g.audio.play("hit")

    def update(self, inp):
        g = self.g
        self.t += 1
        for p in self.pops:
            p[1] -= 1
        self.pops = [p for p in self.pops if p[1] > 0]
        if self.count > 0:
            self.count -= 1
            if self.count in (180, 120, 60):
                g.audio.play("beep")
            elif self.count == 0:
                g.audio.play("go")
            return None
        me = self.me
        goal = self.N * self.LAPS
        for r in self.all:
            seg = self.curve[int(r["z"]) % self.N]
            before = r["z"]
            if r["spin"]:
                r["spin"] -= 1
                r["v"] *= 0.985
            elif r is me and not me["end"]:
                top = me["top"] * (1.42 if me["boost"] else 1.0)
                if abs(me["x"]) > 1.02:
                    top *= 0.5
                if inp.up:
                    me["v"] += 0.0045 if me["v"] < top else 0
                elif inp.down:
                    me["v"] -= 0.009
                else:
                    me["v"] -= 0.0022
                if me["boost"]:
                    me["v"] += 0.006
                if me["v"] > top:
                    me["v"] -= 0.006
                me["v"] = max(0.0, me["v"])
                k = me["v"] / self.TOP
                me["x"] += (int(inp.right) - int(inp.left)) * 0.030 * min(1.0, k * 1.3)
                me["x"] = clamp(me["x"] - seg * 1.05 * k * k, -1.5, 1.5)
                self.lean += clamp(int(inp.right) - int(inp.left) - self.lean, -0.12, 0.12)
                if inp.space_pressed and me["item"]:
                    self.use(me)
            else:  # les rivaux : ils suivent une ligne, evitent, et ne laissent pas trop filer
                gap = me["z"] - r["z"]
                top = r["top"] * (1.35 if r["boost"] else 1.0) + (clamp(gap, -30, 30) * 0.0007 if not me["end"] else 0) - abs(seg) * 0.6
                r["v"] += clamp(top - r["v"], -0.006, 0.0042)
                if self.t % 90 == int(r["top"] * 1000) % 90:
                    r["lane"] = self.rnd.uniform(-0.7, 0.7)
                for s in self.slicks:
                    if 0 < s["z"] - r["z"] < 9 and abs(s["x"] - r["x"]) < 0.3 and self.rnd.random() < 0.05:
                        r["lane"] = -0.6 if s["x"] > 0 else 0.6
                r["x"] += clamp(r["lane"] - r["x"], -0.012, 0.012)
                if r["item"]:
                    r["use"] -= 1
                    if r["use"] <= 0:
                        self.use(r)
            if r["boost"]:
                r["boost"] -= 1
            r["z"] += r["v"]
            for i in range(int(before) + 1, int(r["z"]) + 1):  # les bacs a bonus
                for x in (-0.55, 0.0, 0.55):
                    key = (i % self.N, x)
                    if key in self.crates and self.crates[key] <= self.t and abs(r["x"] - x) < 0.24:
                        self.crates[key] = self.t + 240
                        if not r["item"]:
                            self.give(r)
                            if r is me:
                                self.got += 1
                                g.audio.play("beer")
            if r["z"] >= goal and not r["end"]:
                r["end"] = 1 + sum(1 for o in self.all if o["end"])
                if r is me:
                    self.rank = r["end"]
                    self.end = 1
                    g.audio.play("clear" if r["end"] == 1 else "bell")
        for a in self.all:  # on se touche : ca pousse
            if a is not me and abs(a["z"] - me["z"]) < 0.9 and abs(a["x"] - me["x"]) < 0.26 and not me["spin"]:
                s = 1 if me["x"] > a["x"] else -1
                me["x"] += s * 0.03
                a["x"] -= s * 0.03
                if a["z"] > me["z"]:
                    me["v"] *= 0.96
                if self.t % 12 == 0:
                    g.audio.play("block")
        for s in self.shots:
            s["n"] -= 1
            s["z"] += 0.72
            if s["kind"] == "rouge":
                ahead = [r for r in self.all if r is not s["own"] and r["z"] > s["z"] - 1 and not r["spin"]]
                if ahead:
                    t = min(ahead, key=lambda r: r["z"])
                    s["x"] += clamp(t["x"] - s["x"], -0.035, 0.035)
            for r in self.all:
                if r is not s["own"] and abs(r["z"] - s["z"]) < 0.8 and abs(r["x"] - s["x"]) < 0.24 and s["n"] > 0:
                    s["n"] = 0
                    self.crash(r, "Une CARA dans le kart !")
        self.shots = [s for s in self.shots if s["n"] > 0]
        for s in self.slicks:
            s["n"] -= 1
            for r in self.all:
                if abs(r["z"] - s["z"]) < 0.5 and abs(r["x"] - s["x"]) < 0.2 and s["n"] < 60 * 30 - 40:
                    s["n"] = 0
                    self.crash(r, "Ça glisse, les frites !")
        self.slicks = [s for s in self.slicks if s["n"] > 0 and s["z"] > min(r["z"] for r in self.all) - 5]
        if not me["end"]:
            self.rank = 1 + sum(1 for r in self.all if r is not me and (r["end"] or r["z"] > me["z"]))
        if self.end:
            self.end += 1
            me["v"] = max(0.12, me["v"] * 0.99)
            if self.end > 170:
                return {1: 1000, 2: 700, 3: 450, 4: 200}[self.rank] + self.got * 10
        return None

    def draw(self, surf):
        g = self.g
        me, art = self.me, g.art
        surf.fill((142, 148, 158))  # un ciel bien gris
        surf.fill((158, 163, 171), (0, 40, W, 22))
        surf.fill((176, 180, 186), (0, 62, W, 26))
        turn = sum(self.curve[: int(me["z"]) % self.N]) * 90
        for k in range(-1, 5):  # terrils et cheminees au loin
            x = int(k * 130 - turn % 130)
            pygame.draw.polygon(surf, (112, 116, 120), [(x, 86), (x + 46, 50), (x + 60, 52), (x + 104, 86)])
            surf.fill((122, 116, 118), (x + 108, 56, 6, 30))
            surf.fill((122, 116, 118), (x + 118, 62, 5, 24))
        base = int(me["z"])
        frac = me["z"] - base
        rows = []
        x, dx = 0.0, 0.0
        for n in range(0, 62):  # chaque tranche de route : distance, centre, demi-largeur, hauteur
            dz = n - frac + self.ME
            c = self.curve[(base + n) % self.N]
            if n:
                dx += c
                x += dx
            p = 1.0 / max(0.9, dz)
            rows.append((base + n, CX + (x - me["x"]) * self.F_X * p * 0.5, self.F_X * p * 0.5, self.HOR + self.F_Y * p, p))
        surf.fill((120, 120, 122), (0, self.HOR, W, H - self.HOR))
        n0 = rows[0]
        rows.insert(0, (n0[0] - 1, CX - me["x"] * self.F_X * 0.5 / 1.9, self.F_X * 0.5 / 1.9, H + 6, 1 / 1.9))
        for (i, x1, w1, y1, _p1), (_i2, x2, w2, y2, _p2) in reversed(list(zip(rows, rows[1:]))):
            if y1 - y2 < 0.3 and i % 2:
                continue
            y1, y2 = math.ceil(y1), math.floor(y2)
            band = (i // 3) % 2
            pygame.draw.polygon(surf, (158, 158, 158) if band else (146, 146, 148), [(x1 - w1 * 1.5, y1), (x1 + w1 * 1.5, y1), (x2 + w2 * 1.5, y2), (x2 - w2 * 1.5, y2)])
            pygame.draw.polygon(surf, (246, 246, 244) if band else (26, 26, 30), [(x1 - w1 * 1.09, y1), (x1 + w1 * 1.09, y1), (x2 + w2 * 1.09, y2), (x2 - w2 * 1.09, y2)])
            road = (90, 90, 98) if band else (84, 84, 92)
            if i % self.N < 2:
                road = (240, 240, 240) if i % 2 else (30, 30, 34)
            pygame.draw.polygon(surf, road, [(x1 - w1, y1), (x1 + w1, y1), (x2 + w2, y2), (x2 - w2, y2)])
            if band:
                pygame.draw.polygon(surf, (226, 220, 190), [(x1 - w1 * 0.02, y1), (x1 + w1 * 0.02, y1), (x2 + w2 * 0.02, y2), (x2 - w2 * 0.02, y2)])

        def place(z, lx):
            """Position a l'ecran et echelle d'un objet pose sur la route."""
            d = z - me["z"] + self.ME
            n = z - base
            if d < 1.0 or n > 58:
                return None
            k = clamp(n, 0, 58)
            a = rows[int(k) + 1]
            b = rows[min(len(rows) - 1, int(k) + 2)]
            u = k - int(k)
            ca = (a[1] - CX) / a[2]
            cb = (b[1] - CX) / b[2]
            c = ca + (cb - ca) * u
            p = 1.0 / d
            return CX + (c + lx) * self.F_X * p * 0.5, self.HOR + self.F_Y * p, p * self.ME

        def put(img, z, lx, size, lift=0.0):
            q = place(z, lx)
            if not q:
                return
            x, y, s = q
            sc = s * size
            w, h = int(img.get_width() * sc), int(img.get_height() * sc)
            if w < 2 or h < 2 or w > 420 or x + w < -10 or x - w > W + 10:
                return
            surf.blit(pygame.transform.scale(img, (w, h)), (int(x - w / 2), int(y - h - lift * s)))
        things = []
        for i, _x, _w, _y, _p in rows[1:]:
            for kind, k, side in self.props.get(i % self.N, ()):
                off = {"lamp": 1.25, "tower": 2.6}.get(kind, 1.42)
                size = {"lamp": 1.7, "tower": 3.2, "gille": 1.25}.get(kind, 1.15)
                if kind in ("gille", "fan", "thomas"):  # le public saute et danse
                    k = (self.t // 14 + i) % 2
                things.append((i, art.props[(kind, k)], side * off, size, 0))
            for x in (-0.55, 0.0, 0.55):
                if self.crates.get((i % self.N, x), 10 ** 9) <= self.t:
                    things.append((i, "crate", x, 1.0, 3 + math.sin(self.t * 0.12 + i) * 3))
        for n in range(-6, 58):  # les maisons : un pan de facade par longueur de route
            for side in (-1, 1):
                things.append((base + n + 0.99, "wall", side, n, 0))
                if (base + n) % self.N % 4 == 0:
                    things.append((base + n + 0.01, "gable", side, n, 0))
        for s in self.shots:
            things.append((s["z"], art.cans[s["kind"]], s["x"], 0.9, 2))
        for s in self.slicks:
            things.append((s["z"], "slick", s["x"], 1, 0))
        for r in self.all:
            if r is not me:
                img = art.karts[r["name"]]
                if r["spin"]:
                    img = pygame.transform.rotate(img, r["spin"] * 24)
                things.append((r["z"], img, r["x"], 1.0, 0))
        def edge(n, u, side, off=1.62):
            """Un point du pied des facades : x a l'ecran et inverse de la distance."""
            dz = n + u - frac + self.ME
            c0 = (rows[n + 1][1] - CX) / rows[n + 1][2] if n > 0 else -me["x"]
            c1 = (rows[n + 2][1] - CX) / rows[n + 2][2] if n >= 0 and n + 2 < len(rows) else c0
            p = 1.0 / dz
            return CX + (c0 + (c1 - c0) * u + side * off) * self.F_X * 0.5 * p, p

        def wall(n, side):
            i = (base + n) % self.N
            tex, high = self.houses[(i // 4 * 4, side)]
            near = max(0.0, 0.14 - self.ME + frac - n)  # ce qui est deja derriere la camera ne se dessine pas
            if near >= 1:
                return
            xa, pa = edge(n, near, side)
            xb, pb = edge(n, 1.0, side)
            if (xa - xb) * side <= 0:  # dans un virage, on ne voit que le dos de la maison
                return
            img = art.facades[tex][min(3, max(0, n) // 9)]
            tw, th = img.get_size()
            ua, ub = (i % 4 + near) / 4.0, (i % 4 + 1) / 4.0
            lo, hi = max(0, int(min(xa, xb))), min(W, int(math.ceil(max(xa, xb))))
            step = 1 if n > 14 else 2
            for x in range(lo, hi, step):
                v = clamp((x + step * 0.5 - xa) / (xb - xa), 0.0, 1.0)
                p = pa + (pb - pa) * v
                u = (ua * pa + (ub * pb - ua * pa) * v) / p
                if side < 0:
                    u = 1 - u  # les deux trottoirs se font face
                h = int(high * p * self.ME)
                y = int(self.HOR + self.F_Y * p) + 1
                if h > 260:  # tout pres : on n'agrandit que le morceau visible a l'ecran
                    a = int(max(0, h - y) * th / h)
                    b = min(th, int((h - y + H) * th / h) + 1)
                    if b > a:
                        y0, y1 = y - h + a * h // th, y - h + b * h // th
                        surf.blit(pygame.transform.scale(img.subsurface((min(tw - 1, int(u * tw)), a, 1, b - a)), (step, y1 - y0)), (x, y0))
                elif h > 1:
                    surf.blit(pygame.transform.scale(img.subsurface((min(tw - 1, int(u * tw)), 0, 1, th)), (step, h)), (x, y - h))

        def gable(n, side):
            """Le mur de cote, quand la maison depasse de sa voisine."""
            if n - frac + self.ME < 0.75:
                return
            x, p = edge(n, 0.0, side)
            x2, _p = edge(n, 0.0, side, 4.2)
            _tex, high = self.houses[((base + n) % self.N, side)]
            h, y = high * p * self.ME, self.HOR + self.F_Y * p + 1
            f = 1 - min(1.0, max(0, n) / 40.0)
            c = tuple(int(166 + (v - 166) * (0.35 + 0.65 * f)) for v in ((94, 92, 94) if (base + n) % 8 else (104, 90, 86)))
            m = x + (x2 - x) * 0.3
            pygame.draw.polygon(surf, c, [(x, y), (x, y - h * 0.81), (m, y - h), (x2, y - h), (x2, y)])
            if n < 24:
                pygame.draw.lines(surf, tuple(int(v * 0.75) for v in c), False, [(x, y), (x, y - h * 0.81), (m, y - h), (x2, y - h)])
        for z, img, lx, size, lift in sorted(things, key=lambda o: -o[0]):
            if img == "wall":
                wall(size, lx)
            elif img == "gable":
                gable(size, lx)
            elif img == "crate" or img == "slick":
                q = place(z, lx)
                if not q:
                    continue
                x, y, s = q
                if img == "slick":
                    pygame.draw.ellipse(surf, (206, 170, 70), (x - 20 * s, y - 4 * s, 40 * s, 8 * s))
                    for k in range(4):
                        pygame.draw.line(surf, (250, 214, 90), (x + (k * 7 - 18) * s, y - 3 * s), (x + (k * 7 - 11) * s, y + 1 * s), max(1, int(3 * s)))
                    q = pygame.transform.scale(art.cornet, (max(2, int(22 * s)), max(2, int(28 * s))))
                    q = pygame.transform.rotate(q, 65)
                    surf.blit(q, q.get_rect(midbottom=(int(x + 8 * s), int(y + 2 * s))))
                else:  # a ramasser : un petit cornet blanc de frites, qui flotte
                    q = pygame.transform.scale(art.cornet, (max(2, int(24 * s)), max(2, int(31 * s))))
                    pygame.draw.ellipse(surf, (44, 44, 50), (x - 9 * s, y - 2 * s, 18 * s, max(1, 4 * s)))
                    surf.blit(q, q.get_rect(midbottom=(int(x), int(y - (4 + 2 * math.sin(self.t * 0.12)) * s))))
            else:
                put(img, z, lx, size, lift)
        img = art.karts["MULET"]
        steer = 0
        if me["spin"]:
            img = pygame.transform.rotate(img, me["spin"] * 24)
        y = self.HOR + self.F_Y / self.ME + (math.sin(self.t * 0.8) * 0.6 if me["v"] > 0.1 else 0)
        if me["boost"]:
            for k in range(6):
                pygame.draw.circle(surf, (255, 220, 90) if k % 2 else (255, 250, 230), (CX + self.rnd.randint(-14, 14), int(y) + self.rnd.randint(-6, 4)), self.rnd.randint(2, 4))
        surf.blit(img, (CX - img.get_width() // 2 + steer, int(y) - 22 - img.get_height() // 2))
        if not me["spin"]:  # le mulet au vent : plus on roule vite, plus il s'envole
            k = min(1.5, me["v"] / self.TOP)
            for i in range(9):
                pts = []
                for j in range(8):
                    px = CX - 6 + i * 1.5 + (i - 4) * j * 0.13 * k + math.sin(self.t * 0.21 + j * 0.45) * j * 1.1 * k - self.lean * j * 1.5 * k + math.sin(self.t * 0.33 + i * 0.9 + j * 0.75) * j * (0.12 + 0.16 * k)
                    py = int(y) - 33 + j * (2.3 - 1.25 * k) + math.cos(self.t * 0.41 + i * 1.3 + j * 0.6) * j * 0.55 * k
                    pts.append((px, py))
                pygame.draw.lines(surf, HAIR if i % 2 else HAIR_DK, False, pts, 2)
        # affichage
        surf.fill((18, 18, 24), (0, 0, W, 21))
        lap = int(clamp(me["z"] // self.N + 1, 1, self.LAPS))
        g.text(surf, "Tour %d/%d" % (lap, self.LAPS), g.font_m, 6, 4, (255, 255, 255))
        place_txt = "1er" if self.rank == 1 else "%de" % self.rank
        g.text(surf, place_txt, g.font_m, 92, 4, (255, 225, 80))
        g.text(surf, "%d km/h" % int(me["v"] * 200), g.font_s, 134, 6, (210, 220, 230))
        g.text(surf, "Record %d" % self.hub.record("kart"), g.font_s, 318, 6, (255, 225, 110))
        surf.fill((60, 60, 70), (204, 9, 100, 3))  # la course en un coup d'oeil
        for r in self.all:
            surf.fill(KART_COLS[r["name"]], (204 + int(clamp(r["z"] / (self.N * self.LAPS), 0, 1) * 96), 6, 4, 9))
        pygame.draw.rect(surf, (18, 18, 24), (6, 26, 34, 32), border_radius=4)
        pygame.draw.rect(surf, (255, 225, 80), (6, 26, 34, 32), 1, border_radius=4)
        it = me["item"]
        if it == "biere":
            surf.blit(pygame.transform.scale(art.beer, (20, 22)), (13, 31))
        elif it in ("verte", "rouge"):
            surf.blit(art.cans[it], (13, 29))
        elif it == "frites":
            surf.blit(art.cornet, (12, 28))
        for i, p in enumerate(self.pops):
            g.text(surf, p[0], g.font_m, W // 2, 40 + i * 16, p[2], center=True)
        if self.count:
            g.text(surf, str(self.count // 60 + 1) if self.count <= 180 else "Prêts ?", g.font_b, W // 2, 70, (255, 225, 80), center=True)
        if self.end:
            g.text(surf, "Premier !" if self.rank == 1 else "Tu finis %de" % self.rank, g.font_b, W // 2, 76, (255, 225, 80), center=True)

    def bot(self, inp):
        me = self.me
        inp.up = True
        seg = self.curve[int(me["z"] + 3) % self.N]
        goal = clamp(seg * 25, -0.45, 0.45)
        for (i, x) in self.crates:
            if not me["item"] and 0 < (i - me["z"]) % self.N < 16:
                goal = min((-0.55, 0.0, 0.55), key=lambda c: abs(c - me["x"]))
        for s in self.slicks:
            if 0 < s["z"] - me["z"] < 9 and abs(s["x"] - me["x"]) < 0.3:
                goal = me["x"] + (0.5 if s["x"] < me["x"] else -0.5)
        inp.right, inp.left = me["x"] < goal - 0.05, me["x"] > goal + 0.05
        inp.space_pressed = me["item"] is not None and self.t % 40 == 0


# ------------------------------------------------------------------ borne 3 : Carolo Hockey
class HockeyGame:
    """Un air hockey a la gloire du Sporting, de la Belgique et de la biere."""
    title = "CAROLO HOCKEY"
    helps = ["La capsule glisse sur la table : premier à 3 buts !", "Bouge ta raquette avec la SOURIS, côté gauche.",
             "Fonce dans la capsule pour frapper fort."]
    X0, Y0, X1, Y1 = 16, 32, 368, 206
    GOAL_H = 38
    WIN = 3

    def __init__(self, hub):
        self.g, self.hub = hub.g, hub
        self.t = 0
        self.me = [70.0, 119.0, 0.0, 0.0]
        self.ai = [310.0, 119.0, 0.0, 0.0]
        self.score = [0, 0]
        self.puck = [CX, 119.0, -0.8, 0.0]  # le heros engage
        self.wait = 70
        self.msg = ("Prêt ?", (255, 255, 255))
        self.stuck, self.anchor = 0, (CX, 119)
        self.end = 0
        self.table = self.make_table()
        self.aim = 0.0
        self.last, self.by_mouse = None, False

    def make_table(self):
        s = pygame.Surface((W, H))
        s.fill((36, 26, 52))
        g = self.g
        r = pygame.Rect(self.X0, self.Y0, self.X1 - self.X0, self.Y1 - self.Y0)
        pygame.draw.rect(s, (24, 22, 30), r.inflate(14, 14), border_radius=10)
        pygame.draw.rect(s, (214, 178, 80), r.inflate(10, 10), 3, border_radius=8)
        pygame.draw.rect(s, (236, 240, 246), r)
        for k in range(8):  # le camp du heros est zebre, tout en douceur
            s.fill((214, 218, 226), (self.X0 + k * 22, self.Y0, 11, r.height))
        for k, c in enumerate(((40, 40, 44), (246, 210, 60), (222, 50, 56))):  # la ligne mediane belge
            s.fill(c, (CX - 6 + k * 4, self.Y0, 4, r.height))
        for x in range(self.X0 + 8, self.X1, 16):  # les petits trous d'air
            for y in range(self.Y0 + 7, self.Y1, 16):
                s.fill((190, 196, 206), (x, y, 1, 1))
        pygame.draw.circle(s, (246, 246, 250), (CX, 119), 33)
        pygame.draw.circle(s, (222, 50, 56), (CX, 119), 33, 2)
        pygame.draw.rect(s, (232, 166, 44), (CX - 13, 107, 24, 30), border_radius=3)  # la chope au rond central
        pygame.draw.rect(s, (90, 60, 24), (CX - 13, 107, 24, 30), 2, border_radius=3)
        pygame.draw.rect(s, (90, 60, 24), (CX + 11, 112, 8, 17), 2, border_radius=3)
        for k in range(4):
            pygame.draw.circle(s, (255, 254, 246), (CX - 10 + k * 6, 106 - k % 2 * 2), 5)
        for k in range(3):
            s.fill((250, 206, 100), (CX - 8 + k * 6, 114, 3, 18))

        def ink(txt, font, x, y, col, ang=0):
            t = font.render(txt, False, col)
            if ang:
                t = pygame.transform.rotate(t, ang)
            s.blit(t, t.get_rect(center=(x, y)))
        ink("BEST BEER", g.font_m, 276, 60, (206, 160, 60))
        ink("IN THE WORLD", g.font_s, 276, 75, (206, 160, 60))
        ink("ALLEZ LES ZÈBRES", g.font_s, 102, 60, (120, 124, 140))
        ink("1666", g.font_m, 102, 178, (120, 124, 140))
        ink("PAYS DE CHARLEROI", g.font_s, 280, 178, (120, 124, 140))
        for x in (self.X0 + 2, self.X1 - 2):
            pygame.draw.circle(s, (222, 50, 56), (x, 119), 44, 2, draw_top_right=x < CX, draw_bottom_right=x < CX, draw_top_left=x > CX, draw_bottom_left=x > CX)
        for x in (self.X0 - 7, self.X1):
            s.fill((14, 12, 18), (x, 119 - self.GOAL_H, 7, self.GOAL_H * 2))
        return s

    def hit(self, p, r):
        k = self.puck
        dx, dy = k[0] - p[0], k[1] - p[1]
        d = math.hypot(dx, dy)
        if d >= r + 8 or d == 0:
            return
        nx, ny = dx / d, dy / d
        k[0], k[1] = p[0] + nx * (r + 8.2), p[1] + ny * (r + 8.2)
        vn = (k[2] - p[2]) * nx + (k[3] - p[3]) * ny
        if vn < 0:
            k[2] -= 1.85 * vn * nx
            k[3] -= 1.85 * vn * ny
            sp = math.hypot(k[2], k[3])
            if sp > 6.5:
                k[2], k[3] = k[2] * 6.5 / sp, k[3] * 6.5 / sp
            self.g.audio.play("puck")

    def update(self, inp):
        g = self.g
        self.t += 1
        if self.end:
            self.end += 1
            return (500 + 100 * (self.WIN - self.score[1]) if self.score[0] >= self.WIN else 80 * self.score[0]) if self.end > 130 else None
        m, a, k = self.me, self.ai, self.puck
        if inp.mouse and self.last and math.hypot(inp.mouse[0] - self.last[0], inp.mouse[1] - self.last[1]) > 0.5:
            self.by_mouse = True
        self.last = inp.mouse
        if inp.left or inp.right or inp.up or inp.down:  # les fleches depannent, s'il n'y a pas de souris
            self.by_mouse = False
        ox, oy = m[0], m[1]
        if self.by_mouse and inp.mouse:  # la raquette suit le pointeur, sans se teleporter
            dx, dy = clamp(inp.mouse[0], self.X0 + 14, CX - 16) - m[0], clamp(inp.mouse[1], self.Y0 + 14, self.Y1 - 14) - m[1]
            k2 = min(1.0, 9.0 / max(0.01, math.hypot(dx, dy)))
            m[2], m[3] = dx * k2, dy * k2
        else:
            for i, w in ((2, int(inp.right) - int(inp.left)), (3, int(inp.down) - int(inp.up))):
                m[i] += clamp(w * 3.6 - m[i], -0.55, 0.55)
        m[0] = clamp(m[0] + m[2], self.X0 + 14, CX - 16)
        m[1] = clamp(m[1] + m[3], self.Y0 + 14, self.Y1 - 14)
        m[2], m[3] = m[0] - ox, m[1] - oy
        # KIKI garde son but, puis attaque quand la capsule est chez lui
        if self.t % 40 == 0:
            self.aim = random.uniform(-15, 15)
        if k[0] > CX + 1 and k[2] < 2.4:
            goal = (k[0] + 13, k[1] + self.aim * 0.5)
            sp = 3.1
        else:
            goal = (self.X1 - 36, 119 + clamp(k[1] - 119, -30, 30) * 0.75 + self.aim)
            sp = 1.9
        if k[0] > self.X1 - 30 and abs(k[1] - 119) > 34:  # dans le coin : il se decale pour la degager
            goal = (self.X1 - 40, 119 + (k[1] - 119) * 0.4)
        if self.wait:
            goal = (self.X1 - 50, 119)
        dx, dy = goal[0] - a[0], goal[1] - a[1]
        d = max(1.0, math.hypot(dx, dy))
        a[2] += clamp(dx / d * min(sp, d) - a[2], -0.3, 0.3)
        a[3] += clamp(dy / d * min(sp, d) - a[3], -0.3, 0.3)
        a[0] = clamp(a[0] + a[2], CX + 16, self.X1 - 14)
        a[1] = clamp(a[1] + a[3], self.Y0 + 14, self.Y1 - 14)
        if self.wait:
            self.wait -= 1
            return None
        for _ in range(2):
            k[0] += k[2] / 2
            k[1] += k[3] / 2
            self.hit(m, 13)
            self.hit(a, 13)
            if k[1] < self.Y0 + 8 or k[1] > self.Y1 - 8:
                k[1] = clamp(k[1], self.Y0 + 8, self.Y1 - 8)
                k[3] *= -0.92
                g.audio.play("key")
            inside = abs(k[1] - 119) < self.GOAL_H - 4
            if not inside and (k[0] < self.X0 + 8 or k[0] > self.X1 - 8):
                k[0] = clamp(k[0], self.X0 + 8, self.X1 - 8)
                k[2] *= -0.92
                g.audio.play("key")
            elif k[0] < self.X0 - 6 or k[0] > self.X1 + 6:
                who = 0 if k[0] > CX else 1
                self.score[who] += 1
                g.audio.play("crowd" if who == 0 else "wrong")
                self.msg = ("BUUUT !", (255, 225, 80)) if who == 0 else ("But de KIKI...", (255, 140, 120))
                self.puck = [CX + (40 if who == 0 else -40), 119.0, 0.0, 0.0]
                self.wait = 80
                if max(self.score) >= self.WIN:
                    self.end = 1
                    g.audio.play("clear" if who == 0 else "die")
                return None
        k[2] *= 0.994
        k[3] *= 0.994
        # capsule coincee dans un coin (ou immobile) : l'arbitre la remet au centre
        if math.hypot(k[0] - self.anchor[0], k[1] - self.anchor[1]) > 34:
            self.anchor, self.stuck = (k[0], k[1]), 0
        self.stuck += 1
        if self.stuck > 330:
            self.stuck = 0
            self.puck = [CX, 119.0, random.choice((-0.8, 0.8)), 0.0]
            self.msg, self.wait = ("Engagement", (255, 255, 255)), 50
        return None

    def draw(self, surf):
        g = self.g
        surf.blit(self.table, (0, 0))
        k = self.puck
        x, y = int(k[0]), int(k[1])
        pygame.draw.circle(surf, (150, 156, 170), (x + 2, y + 3), 8)
        for i in range(10):  # une capsule de biere, avec ses dents
            a = i * math.pi / 5 + self.t * 0.05
            pygame.draw.circle(surf, (150, 30, 36), (int(x + math.cos(a) * 7), int(y + math.sin(a) * 7)), 2)
        pygame.draw.circle(surf, (214, 50, 54), (x, y), 7)
        pygame.draw.circle(surf, (250, 214, 90), (x, y), 4)
        for p, c, dark in ((self.me, (40, 90, 200), (22, 50, 120)), (self.ai, (245, 205, 50), (150, 116, 20))):
            x, y = int(p[0]), int(p[1])
            pygame.draw.circle(surf, (150, 156, 170), (x + 3, y + 4), 13)
            pygame.draw.circle(surf, dark, (x, y), 13)
            pygame.draw.circle(surf, c, (x, y), 11)
            pygame.draw.circle(surf, dark, (x, y), 6)
            pygame.draw.circle(surf, tuple(min(255, v + 40) for v in c), (x - 1, y - 1), 4)
        surf.fill((18, 18, 24), (0, 0, W, 21))
        g.text(surf, "MULET  %d - %d  KIKI" % tuple(self.score), g.font_m, W // 2, 11, (255, 255, 255), center=True)
        g.text(surf, "Record %d" % self.hub.record("hockey"), g.font_s, 318, 6, (255, 225, 110))
        if self.wait or self.end:
            g.text(surf, self.msg[0], g.font_b, W // 2, 86, self.msg[1], center=True)

    def bot(self, inp):
        m, k = self.me, self.puck
        if k[0] < CX + 8 and k[2] > -3:
            behind = m[0] < k[0] - 12
            goal = (k[0] + 6, k[1]) if behind and abs(m[1] - k[1]) < 9 else (k[0] - 24, k[1])
        else:
            goal = (46, 119 + clamp(k[1] - 119, -28, 28))
        inp.right, inp.left = goal[0] > m[0] + 3, goal[0] < m[0] - 3
        inp.down, inp.up = goal[1] > m[1] + 3, goal[1] < m[1] - 3


class ArcadeStage(StageBase):
    name = "Niveau 11 - Boulevard Tirou Arcade"
    tips = ["Trois bornes, trois Hall of Fame... et trois records à battre !", "Gauche/Droite : marcher    ESPACE : jouer",
            "Bats le meilleur score de chaque borne pour ouvrir la sortie."]
    GAMES = [("cvv", CityGame, (92, 70, 150)), ("kart", KartGame, (200, 60, 60)), ("hockey", HockeyGame, (50, 130, 190))]

    def __init__(self, game):
        super().__init__(game)
        self.x = 24.0
        self.face = 1
        self.walk = 0.0
        self.sub = self.key = None
        self.show = 0
        self.fame = {"cvv": [("KIKI", 50), ("PIGEON", 40), ("RAT", 20)], "kart": [("KIKI", 900), ("PIGEON", 600), ("RAT", 300)],
                     "hockey": [("KIKI", 450), ("RAT", 250), ("PIGEON", 100)]}
        self.won = set()
        self.exit = 0
        self.msg, self.msg_t = "", 0

    def record(self, key):
        return max(s for n, s in self.fame[key] if n != "MULET")

    def near(self):
        for i in range(3):
            if abs(self.x - (76 + i * 100)) < 26:
                return i
        return None

    def finish(self, score):
        key = self.key
        best = self.record(key)
        old = [e for e in self.fame[key] if e[0] == "MULET"]
        rest = [e for e in self.fame[key] if e[0] != "MULET"]
        mine = max([score] + [s for _n, s in old])
        self.fame[key] = sorted(rest + [("MULET", mine)], key=lambda e: -e[1])[:4]
        g = self.g
        if score > best:
            first = key not in self.won
            self.won.add(key)
            g.audio.play("life")
            if first:
                g.add_beer(10)
            self.msg = "RECORD BATTU ! %d points" % score if len(self.won) < 3 else "3 RECORDS BATTUS ! La sortie est ouverte"
        else:
            g.audio.play("wrong")
            self.msg = "%d points... Il en faut plus de %d !" % (score, best)
        self.msg_t = 260
        self.sub = None

    def update(self, inp):
        g = self.g
        self.tick()
        if self.sub:
            if self.show:  # l'ecran-titre de la borne
                self.show += 1
                if self.show > 25 and (inp.space_pressed or inp.start_pressed):
                    self.show = 0
                    g.audio.play("go")
                return None
            score = self.sub.update(inp)
            if score is not None:
                self.finish(score)
            return None
        if self.msg_t:
            self.msg_t -= 1
        if self.exit:
            self.exit += 1
            self.x += 1.2
            self.walk += 1
            return "clear" if self.exit > 40 else None
        d = int(inp.right) - int(inp.left)
        if d:
            self.x = clamp(self.x + d * 1.9, 12, W - 14)
            self.face = d
            self.walk += 1
        if len(self.won) == 3 and self.x > 344:
            self.exit = 1
            g.audio.play("clear")
        i = self.near()
        if i is not None and inp.space_pressed:
            self.key, cls, _c = self.GAMES[i]
            self.sub = cls(self)
            self.show = 1
            g.audio.play("power")
        return None

    def draw_logo(self, surf, i, x, y, big=False):
        """Les logos des bornes, dessines avec nos propres lettres."""
        g = self.g
        key = self.GAMES[i][0]
        if key == "cvv":  # briques de couleur, une par lettre
            for k, ch in enumerate("CVV6"):
                w = 34 if big else 13
                r = pygame.Rect(0, 0, w, w + (8 if big else 2))
                r.center = (x + (k - 1.5) * (w + 2), y + (3 if k % 2 else -3) * (1 if big else 0.4))
                pygame.draw.rect(surf, [(24, 24, 28), (246, 246, 244), (24, 24, 28), (250, 205, 60)][k], r, border_radius=3)
                pygame.draw.rect(surf, (250, 205, 60), r, 2 if big else 1, border_radius=3)
                g.text(surf, ch, g.font_b if big else g.font_s, r.centerx, r.centery + 1, [(250, 205, 60), (24, 24, 28), (250, 250, 250), (150, 30, 36)][k], center=True, shadow=False)
            if big:
                g.text(surf, "Charleroi Vol de Voiture 6", g.font_m, x, y + 34, (250, 220, 120), center=True)
        else:
            a, b = ("CAROLO", "KART") if key == "kart" else ("CAROLO", "HOCKEY")
            f = g.font_b if big else g.font_s
            dy = 16 if big else 5
            g.text(surf, a, f, x, y - dy, (255, 225, 90), center=True)
            g.text(surf, b, f, x, y + dy, (255, 255, 255), center=True)

    def draw(self, surf):
        g = self.g
        if self.sub:
            if self.show:
                i = [k for k, _c, _d in self.GAMES].index(self.key)
                col = self.GAMES[i][2]
                for y in range(0, H, 6):
                    k = 0.25 + 0.35 * abs(math.sin(y * 0.02 + self.t * 0.03))
                    surf.fill(tuple(int(c * k) for c in col), (0, y, W, 6))
                self.draw_logo(surf, i, W // 2, 46, True)
                for k, ln in enumerate(self.sub.helps):
                    g.text(surf, ln, g.font_s, W // 2, 104 + k * 14 if len(self.sub.helps) < 6 else 94 + k * 12, (240, 240, 245), center=True)
                g.text(surf, "Record à battre : %s, %d" % (self.fame[self.key][0][0] if self.fame[self.key][0][0] != "MULET" else "KIKI", self.record(self.key)),
                       g.font_m, W // 2, 172, (255, 225, 110), center=True)
                if (self.t // 25) % 2:
                    g.text(surf, "ESPACE pour jouer", g.font_m, W // 2, 196, (255, 255, 255), center=True)
            else:
                self.sub.draw(surf)
            return
        surf.fill((26, 18, 46))
        for k in range(16):  # murs, neons
            surf.fill((34, 24, 58), (k * 26, 22, 13, 146))
        g.text(surf, "BOULEVARD TIROU ARCADE", g.font_sign, W // 2, 34, [(255, 90, 170), (90, 220, 255), (255, 220, 90)][(self.t // 25) % 3], center=True)
        surf.fill((255, 90, 170), (20, 45, W - 40, 1))
        surf.fill((90, 220, 255), (20, 47, W - 40, 1))
        surf.fill((58, 34, 74), (0, 168, W, 48))
        for x in range(-2, 26):
            for y in range(4):
                if (x + y) % 2:
                    surf.fill((74, 44, 92), (x * 16, 168 + y * 12, 16, 12))
        for i, (key, _cls, col) in enumerate(self.GAMES):
            x = 76 + i * 100
            sel = self.near() == i
            pygame.draw.polygon(surf, (16, 14, 22), [(x - 34, 176), (x - 32, 60), (x + 32, 60), (x + 34, 176)])
            pygame.draw.polygon(surf, col, [(x - 31, 174), (x - 29, 63), (x + 29, 63), (x + 31, 174)])
            pygame.draw.rect(surf, (16, 14, 22), (x - 28, 64, 56, 21))
            self.draw_logo(surf, i, x, 75)
            pygame.draw.rect(surf, (12, 16, 20), (x - 28, 88, 56, 45), border_radius=3)
            g.text(surf, "Hall of Fame", g.font_t, x, 94, (120, 240, 160), center=True, shadow=False)
            for k, (n, s) in enumerate(self.fame[key][:4]):
                c = (255, 225, 90) if n == "MULET" else (210, 220, 230)
                f = g.font_t
                surf.blit(f.render(n, False, c), (x - 25, 99 + k * 8))
                t = f.render(str(s), False, c)
                surf.blit(t, (x + 26 - t.get_width(), 99 + k * 8))
            pygame.draw.polygon(surf, (40, 36, 48), [(x - 30, 138), (x + 30, 138), (x + 34, 150), (x - 34, 150)])
            pygame.draw.line(surf, (200, 200, 208), (x - 12, 143), (x - 13, 137), 2)
            pygame.draw.circle(surf, (230, 50, 50), (x - 13, 135), 3)
            for k, c in enumerate(((250, 210, 60), (80, 200, 110), (90, 150, 240))):
                pygame.draw.circle(surf, c, (x + 2 + k * 8, 144), 2)
            if key in self.won:
                g.text(surf, "BATTU !", g.font_s, x, 160, (140, 255, 140), center=True)
            if sel and (self.t // 15) % 2:
                g.text(surf, "ESPACE", g.font_s, x, 55, (255, 255, 255), center=True)
        op = len(self.won) == 3  # la sortie
        pygame.draw.rect(surf, (16, 14, 22), (344, 100, 34, 76))
        pygame.draw.rect(surf, (150, 210, 240) if op else (90, 60, 50), (347, 103, 28, 73))
        g.text(surf, "SORTIE", g.font_s, 361, 93, (120, 255, 140) if op else (180, 80, 80), center=True)
        key = ("walk", self.face) if int(self.walk) % 16 < 8 and self.walk else ("stand", self.face)
        img = pygame.transform.scale(g.art.player[key], (32, 48))
        hx = int(self.x)
        pygame.draw.ellipse(surf, (40, 24, 54), (hx - 14, 196, 28, 7))
        draw_mullet(surf, hx - 8 * self.face, 163, -self.face, self.t, 0.7)
        surf.blit(img, (hx - 16, 152))
        surf.fill((18, 14, 30), (0, 0, W, 22))
        self.draw_hud(surf, "Records battus : %d/3" % len(self.won), hearts=False)
        if self.msg_t and self.live():
            g.text(surf, self.msg, g.font_m, W // 2, 208, (255, 225, 90), center=True)
        self.draw_fx(surf)

    def bot(self, inp):
        if self.sub:
            if self.show:
                inp.space_pressed = self.show > 30
            else:
                self.sub.bot(inp)
            return
        left = [i for i, (k, _c, _d) in enumerate(self.GAMES) if k not in self.won]
        goal = 76 + left[0] * 100 if left else W
        if left and abs(self.x - goal) < 6:
            inp.space_pressed = True
        else:
            inp.right, inp.left = goal > self.x, goal < self.x


# ================================================================== NIVEAU 11 BIS : LE COIN A POISSONS (quiz du cyclisme belge)
# (question, la bonne reponse, deux mauvaises, le petit mot du supporter). Trois faciles sont tirees pour commencer.
QUIZ_EASY = [
    ("Quel était le surnom d'Eddy Merckx ?", "Le Cannibale", ("L'Escargot", "Le Pigeon"), "Il voulait tout gagner !"),
    ("Combien de Tours de France a gagnés Eddy Merckx ?", "5", ("1", "12"), "1969, 70, 71, 72 et 74 !"),
    ("De quelle couleur est le maillot du premier du Tour ?", "Jaune", ("Mauve", "Gris"), "Jaune comme une bonne bière !"),
    ("Quel sport fait Remco Evenepoel ?", "Le cyclisme", ("Le tennis", "Le judo"), "Et il jouait au foot, petit !"),
    ("Paris-Roubaix est célèbre pour ses...", "Pavés", ("Moules", "Tunnels"), "L'Enfer du Nord, té !"),
]
QUIZ_HARD = [
    ("Quelle course appelle-t-on « la Doyenne » ?", "Liège-Bastogne-Liège", ("Paris-Tours", "Gand-Wevelgem"), "Courue depuis 1892 !"),
    ("Quel Belge a gagné le Tour de France 1976 ?", "Lucien Van Impe", ("Freddy Maertens", "Rik Van Looy"), "Un sacré grimpeur !"),
    ("Combien de Paris-Roubaix a gagnés Tom Boonen ?", "4", ("2", "7"), "2005, 2008, 2009 et 2012 !"),
    ("En 2012, où Philippe Gilbert devient-il champion du monde ?", "À Valkenburg", ("À Madrid", "À Namur"), "Il attaque dans le Cauberg !"),
    ("Combien de médailles d'or pour Evenepoel aux Jeux de Paris ?", "2", ("0", "4"), "Le chrono et la course en ligne !"),
    ("Qui a remporté le maillot vert du Tour 2022 ?", "Wout van Aert", ("Tom Boonen", "Philippe Gilbert"), "Avec trois étapes en plus !"),
    ("Qui surnommait-on « le Lion des Flandres » dans les années 90 ?", "Johan Museeuw", ("Eddy Planckaert", "Claude Criquielion"), "Trois Tours des Flandres !"),
    ("Dans quelle ville Merckx bat-il le record de l'heure en 1972 ?", "Mexico", ("Bruxelles", "Tokyo"), "49,431 km en une heure !"),
    ("Qui a été le premier Belge à gagner le Tour de France ?", "Odile Defraye", ("Eddy Merckx", "Sylvère Maes"), "C'était en 1912 !"),
    ("Quelle course se termine au sommet du Mur de Huy ?", "La Flèche wallonne", ("Milan-San Remo", "Paris-Roubaix"), "Ça grimpe, m'fi !"),
    ("Qui a gagné quatre fois Paris-Roubaix dans les années 70 ?", "Roger De Vlaeminck", ("Lucien Van Impe", "Frank Vandenbroucke"), "1972, 74, 75 et 77 !"),
    ("Quelle Belge est championne du monde sur route en 2023 et 2024 ?", "Lotte Kopecky", ("Justine Henin", "Nafissatou Thiam"), "À Glasgow, puis à Zurich !"),
    ("Quel Belge a gagné les cinq grands « monuments » le premier ?", "Rik Van Looy", ("Tom Boonen", "Remco Evenepoel"), "L'Empereur d'Herentals !"),
    ("Quel grand tour Remco Evenepoel a-t-il gagné en 2022 ?", "La Vuelta (Espagne)", ("Le Tour de France", "Le Giro (Italie)"), "Et le Mondial, la même année !"),
    ("Le Mur de Grammont a rendu célèbre quelle course ?", "Le Tour des Flandres", ("Le Tour de Suisse", "Milan-San Remo"), "Des pavés, et ça grimpe !"),
]


def make_arcade_street(font):
    """La sortie de l'arcade, boulevard Tirou, a la nuit tombante."""
    s = pygame.Surface((W, H))
    for y in range(0, 184, 4):
        s.fill((34 + y // 4, 30 + y // 6, 66 + y // 5), (0, y, W, 4))
    rnd = random.Random(12)
    for _ in range(36):
        s.fill((190, 190, 214), (rnd.randrange(W), rnd.randrange(70), 1, 1))
    x = -4
    while x < W:
        w, h = rnd.randrange(40, 56), rnd.randrange(104, 138)
        c = rnd.choice([(96, 52, 46), (84, 48, 44), (92, 86, 90), (104, 60, 50)])
        top = 184 - h
        s.fill(c, (x, top, w - 1, h))
        for y in range(top + 4, 184, 4):
            s.fill([int(v * 0.88) for v in c], (x, y, w - 1, 1))
        pygame.draw.polygon(s, (44, 46, 60), [(x - 1, top), (x + 6, top - 13), (x + w - 7, top - 13), (x + w, top)])
        for fy in range(top + 9, 150, 24):
            for fx in range(x + 6, x + w - 11, 14):
                s.fill((130, 126, 128), (fx - 1, fy - 1, 10, 15))
                s.fill((250, 214, 120) if rnd.random() < 0.4 else (40, 44, 64), (fx, fy, 8, 13))
        x += w
    pygame.draw.rect(s, (30, 26, 40), (12, 118, 104, 66))  # l'arcade
    pygame.draw.rect(s, (60, 214, 230), (12, 118, 104, 66), 1)
    s.fill((20, 18, 30), (18, 122, 92, 18))
    lab = font.render("ARCADE", False, (255, 90, 190))
    s.blit(lab, lab.get_rect(center=(64, 132)))
    for q, c in enumerate(((90, 230, 120), (255, 210, 70), (90, 150, 255))):
        s.fill(c, (20 + q * 14, 150, 10, 12))
        s.fill((14, 14, 20), (20 + q * 14, 162, 10, 22))
    s.fill((250, 224, 160), (72, 146, 32, 38))
    s.fill((30, 26, 40), (87, 146, 2, 38))
    s.fill((104, 102, 112), (0, 184, W, H - 184))
    s.fill((134, 132, 142), (0, 184, W, 2))
    for y in range(188, H, 7):
        for x in range((y // 7 % 2) * 9 - 9, W, 18):
            s.fill((94, 92, 102), (x, y, 17, 1))
            s.fill((94, 92, 102), (x, y, 1, 7))
    return s


class QuizStage(StageBase):
    name = "Niveau 11 bis - Le coin à poissons"
    tips = ["Un supporter connaît un bon coin de pêche à Charleroi.",
            "Pour le savoir, réponds à son quiz sur le cyclisme belge !",
            "Touches 1, 2, 3, ou les flèches et ENTRÉE.",
            "Il faut 7 bonnes réponses sur 10."]
    ASK, NEED = 10, 7
    INTRO = [("sup", ["Hé, Mulet ! T'as vidé tes poches", "dans l'arcade, hein ?"]),
             ("hero", ["M'en parle pas !", "J'ai plus une cens', m'fi."]),
             ("sup", ["Y a de l'argent à faire : y a plus", "de poissons au marché !"]),
             ("sup", ["Et mi, je connais un coin à poissons.", "Ici, à Charleroi !"]),
             ("hero", ["À Charleroi ? Où ça ?"]),
             ("sup", ["Ah non ! Je le dis qu'aux vrais.", "D'abord : un quiz sur le cyclisme belge !"])]
    AFTER = [("sup", ["Bravo ! T'es un vrai, ti !"]),
             ("sup", ["Le coin, c'est dans la Sambre,", "tout près d'ici. Mais chut, hein !"]),
             ("hero", ["Juré ! Je prends ma canne", "et j'y vais !"])]

    def __init__(self, game):
        super().__init__(game)
        rnd = random.Random()
        self.quiz = []
        for q, good, bad, note in rnd.sample(QUIZ_EASY, 3) + rnd.sample(QUIZ_HARD, self.ASK - 3):
            answers = [good, *bad]
            rnd.shuffle(answers)
            self.quiz.append({"q": q, "a": answers, "ok": answers.index(good), "note": note})
        self.phase, self.talk, self.pt = "intro", 0, 0
        self.i = self.sel = self.good = 0
        self.pick = None
        self.log = []
        self.bg = make_arcade_street(game.font_big)

    def answer(self, k):
        q = self.quiz[self.i]
        self.pick, self.pt = k, 0
        ok = k == q["ok"]
        self.good += ok
        self.log.append(ok)
        self.g.audio.play("beer" if ok else "wrong")
        if ok:
            self.spray(192, 100, (255, 226, 90), 14, 3)
            if self.good % 3 == 0:
                self.g.add_beer(1)

    def update(self, inp):
        self.tick()
        self.pt += 1
        go = inp.start_pressed or inp.space_pressed
        if self.over:
            self.over += 1
            return "dead" if self.over > 200 else None
        if self.phase in ("intro", "fin"):
            said = self.INTRO if self.phase == "intro" else self.AFTER
            if go and self.pt > 15:
                self.talk, self.pt = self.talk + 1, 0
                self.g.audio.play("block")
                if self.talk >= len(said):
                    if self.phase == "fin":
                        return "clear"
                    self.phase = "quiz"
            return None
        if self.pick is None:
            step = int(inp.down_pressed) - int(inp.up_pressed)
            if step:
                self.sel = (self.sel + step) % 3
                self.g.audio.play("key")
            if inp.digit in (1, 2, 3):
                self.sel = inp.digit - 1
                self.answer(self.sel)
            elif go and self.pt > 12:
                self.answer(self.sel)
        elif go and self.pt > 20:  # la reponse reste affichee tant qu'on n'a pas appuye
            self.pick, self.sel, self.pt = None, 0, 0
            self.i += 1
            if self.i - self.good > self.ASK - self.NEED:
                self.over = 1
                self.g.audio.play("die")
            elif self.i >= self.ASK:
                self.phase, self.talk = "fin", 0
                self.g.add_beer(3)
                self.g.audio.play("clear")
        return None

    # ------------------------------------------ dessin
    def wrap(self, font, text, wide):
        lines = [""]
        for w in text.split(" "):
            t = (lines[-1] + " " + w).strip()
            if font.size(t)[0] > wide:
                lines.append(w)
            else:
                lines[-1] = t
        return lines

    def draw(self, surf):
        g, t = self.g, self.t
        surf.blit(self.bg, (0, 0))
        if (t // 25) % 5 == 0:  # le neon qui gresille
            pygame.draw.rect(surf, (200, 250, 255), (12, 118, 104, 66), 1)
        fin = self.phase == "fin"
        quiz = self.phase == "quiz" and not self.over
        right = self.pick is not None and self.pick == self.quiz[min(self.i, self.ASK - 1)]["ok"]
        joy = fin or right
        hx, sx, feet = (34, 350, 212) if quiz else (150, 262, 208)
        draw_fighter(surf, "hero", hx, feet - (int(abs(math.sin(t * 0.2)) * 7) if joy else 0), 1, "win" if joy else "calm", 0, t, g.art)
        big = pygame.Surface((90, 60), pygame.SRCALPHA)  # le supporter, un peu agrandi
        draw_scarf_fan(big, 56, 56, t, 0.8 if joy else 0.0)
        big = pygame.transform.scale(big, (126, 84))
        surf.blit(big, (sx - 78, feet - 78))
        if quiz:
            self.draw_quiz(surf)
        elif self.over:
            draw_bubble(surf, g.font_m, ["%d bonnes réponses, c'est pas assez !" % self.good, "Va revoir tes classiques, m'fi !"], 230, 122, 262, 142)
        else:
            said = self.AFTER if fin else self.INTRO
            if self.talk < len(said) and self.live():
                who, lines = said[self.talk]
                x, y = (150, 122) if who == "hero" else (262, 126)
                draw_bubble(surf, g.font_m, lines, x, y, x, y + 10)
                if (t // 20) % 3:
                    g.text(surf, "ENTRÉE : continuer", g.font_m, W // 2, 30, (255, 226, 90), center=True)
        self.draw_fx(surf)

    def draw_quiz(self, surf):
        g, t = self.g, self.t
        q = self.quiz[self.i]
        surf.fill((18, 16, 26), (0, 0, W, 18))
        self.draw_hud(surf, hearts=False)
        g.text(surf, "Question %d sur %d" % (self.i + 1, self.ASK), g.font_m, 64, 3, (255, 255, 255))
        for k in range(self.ASK):  # les reponses deja donnees
            c = (74, 70, 90) if k >= len(self.log) else (110, 230, 120) if self.log[k] else (240, 80, 70)
            pygame.draw.circle(surf, c, (222 + k * 11, 9), 4)
        g.text(surf, "%d / %d" % (self.good, self.NEED), g.font_m, 342, 3, (255, 226, 90))
        box = pygame.Rect(20, 26, W - 40, 42)
        pygame.draw.rect(surf, (20, 18, 34), box, border_radius=6)
        pygame.draw.rect(surf, (250, 206, 70), box, 2, border_radius=6)
        lines = self.wrap(g.font_m, q["q"], W - 60)
        for i, ln in enumerate(lines):
            g.text(surf, ln, g.font_m, W // 2, 48 + (i * 2 - len(lines) + 1) * 8, (255, 255, 255), center=True)
        for k, a in enumerate(q["a"]):
            r = pygame.Rect(72, 76 + k * 25, W - 144, 21)
            shown = self.pick is not None
            col, edge = (44, 42, 70), (130, 128, 160)
            if shown and k == q["ok"]:
                col, edge = (36, 116, 56), (130, 240, 150)
            elif shown and k == self.pick:
                col, edge = (134, 34, 40), (255, 130, 120)
            elif not shown and k == self.sel:
                col, edge = (70, 66, 120), (255, 226, 90)
            pygame.draw.rect(surf, col, r, border_radius=5)
            pygame.draw.rect(surf, edge, r, 1, border_radius=5)
            pygame.draw.circle(surf, (250, 206, 70), (r.x + 13, r.centery), 8)
            img = g.font_m.render(str(k + 1), False, (20, 18, 34))
            surf.blit(img, img.get_rect(center=(r.x + 14, r.centery + 1)))
            g.text(surf, a, g.font_m, r.centerx + 8, r.centery + 1, (255, 255, 255), center=True)
        if self.pick is not None:
            ok = self.pick == q["ok"]
            draw_bubble(surf, g.font_m, ["Oui, m'fi !" if ok else "Non, m'fi !", q["note"]], 212, 190, 326, 176)
            if (t // 20) % 3:
                g.text(surf, "ENTRÉE : continuer", g.font_s, 200, 205, (255, 226, 90), center=True)

    def bot(self, inp):
        if self.phase != "quiz" or self.pick is not None:
            inp.start_pressed = self.pt % 40 == 39
        elif self.pt == 30:
            inp.digit = self.quiz[self.i]["ok"] + 1


# ================================================================== NIVEAU 12 : LA PECHE DANS LA SAMBRE
FISHES = {  # nom : poids, couleur, taille, profondeur mini, vitesse
    "gardon": (0.5, (178, 190, 196), 16, 0, 0.7), "perche": (1.0, (150, 170, 70), 20, 60, 0.8),
    "brème": (1.5, (190, 160, 96), 24, 150, 0.6), "carpe": (2.5, (176, 122, 60), 32, 300, 0.5), "silure": (4.0, (84, 80, 92), 48, 460, 0.9)}
JUNK = ["chaussure", "canette", "capote", "pneu", "chaussure", "caddie", "canette", "capote", "parapluie", "canette"]


def make_fish(kind):
    kg, col, n, _d, _v = FISHES[kind]
    h = int(n * (0.34 if kind == "silure" else 0.5))
    s = pygame.Surface((n + 8, h + 8), pygame.SRCALPHA)
    dark, light = tuple(int(c * 0.55) for c in col), tuple(min(255, c + 45) for c in col)
    cy = h // 2 + 4
    pygame.draw.polygon(s, dark, [(8, cy), (0, cy - h // 2 - 1), (0, cy + h // 2 + 1)])
    pygame.draw.polygon(s, col, [(8, cy), (1, cy - h // 2 + 1), (1, cy + h // 2 - 1)])
    pygame.draw.polygon(s, dark, [(n // 2 - 2, 5), (n // 2 + 7, 0), (n // 2 + 10, 6)])
    pygame.draw.ellipse(s, dark, (5, 3, n, h + 2))
    pygame.draw.ellipse(s, col, (6, 4, n - 2, h))
    pygame.draw.ellipse(s, light, (9, cy, n - 9, h // 3))
    if kind == "perche":
        for k in range(4):
            s.fill(dark, (9 + k * 3, 5, 1, h - 3))
        s.fill((220, 90, 50), (n // 2, h + 3, 4, 2))
    if kind == "silure":  # les longues moustaches, comme le heros
        pygame.draw.lines(s, dark, False, [(n + 1, cy + 1), (n + 5, cy + 4), (n + 7, cy + 2)], 1)
    s.fill((250, 250, 240), (n - 2, cy - 2, 3, 3))
    s.fill((16, 16, 18), (n - 1, cy - 2, 2, 2))
    return s


def make_junk(kind):
    s = pygame.Surface((32, 28), pygame.SRCALPHA)
    k = (30, 26, 26)
    if kind == "chaussure":
        pts = [(5, 4), (15, 4), (16, 13), (27, 16), (28, 22), (4, 22)]
        pygame.draw.polygon(s, (124, 78, 44), pts)
        pygame.draw.polygon(s, k, pts, 1)
        s.fill(k, (4, 22, 25, 3))
        for y in (7, 10, 13):
            s.fill((236, 226, 200), (12, y, 5, 1))
    elif kind == "pneu":
        pygame.draw.circle(s, k, (16, 14), 12)
        pygame.draw.circle(s, (72, 72, 78), (16, 14), 9, 2)
        pygame.draw.circle(s, (0, 0, 0, 0), (16, 14), 5)
    elif kind == "caddie":
        pygame.draw.polygon(s, (150, 156, 168), [(5, 6), (28, 6), (24, 17), (9, 17)], 2)
        for x in (12, 17, 22):
            pygame.draw.line(s, (150, 156, 168), (x, 6), (x, 17))
        pygame.draw.lines(s, (150, 156, 168), False, [(1, 3), (5, 6), (10, 21), (24, 21)], 2)
        s.fill((210, 50, 50), (0, 2, 5, 2))
        for x in (11, 23):
            pygame.draw.circle(s, k, (x, 24), 3)
    elif kind == "canette":
        s.blit(make_can((205, 45, 45)), (6, 1))
    elif kind == "capote":  # un petit bout de latex tout mou, jete a l'eau
        pts = [(9, 4), (11, 11), (9, 17), (14, 23), (21, 22)]
        pygame.draw.lines(s, (120, 128, 112), False, pts, 8)
        pygame.draw.lines(s, (226, 224, 196), False, pts, 6)
        pygame.draw.lines(s, (246, 246, 226), False, [(8, 5), (10, 11), (8, 17), (13, 22)], 1)
        pygame.draw.circle(s, (120, 128, 112), (22, 22), 4)
        pygame.draw.circle(s, (226, 224, 196), (22, 22), 3)
        pygame.draw.ellipse(s, (120, 128, 112), (3, 1, 13, 6))
        pygame.draw.ellipse(s, (240, 238, 214), (4, 2, 11, 4), 1)
    else:
        pygame.draw.polygon(s, (150, 50, 110), [(3, 15), (16, 3), (29, 15), (22, 12), (16, 15), (10, 12)])
        pygame.draw.lines(s, k, False, [(16, 4), (16, 24), (20, 26), (22, 22)], 2)
    return s


def make_fish_basket(kinds):
    """Le panier d'osier (48x50) avec les poissons vraiment peches qui depassent."""
    s = pygame.Surface((48, 50), pygame.SRCALPHA)
    order = sorted(range(len(kinds)), key=lambda i: -FISHES[kinds[i]][2])
    for r, i in enumerate(order):
        x = 24 + (0 if r == 0 else (-1) ** r * (4 + (r * 5) % 13))
        f = pygame.transform.rotate(make_fish(kinds[i]), 90 + (24 - x) * 2.4 + (r % 3 - 1) * 8)
        y = 34 - f.get_height() // 2 + r * 2
        s.blit(f, f.get_rect(center=(x, max(f.get_height() // 2, y))))
    k, straw, light = (64, 40, 22), (176, 124, 66), (214, 164, 96)
    pygame.draw.polygon(s, k, [(1, 31), (47, 31), (42, 50), (6, 50)])
    for r in range(4):  # l'osier tresse
        for c in range(7):
            x = 5 + r + c * (39 - r * 2) // 7
            s.fill(light if (r + c) % 2 else straw, (x, 34 + r * 4, 5, 3))
    pygame.draw.rect(s, k, (0, 29, 48, 5), border_radius=2)
    pygame.draw.rect(s, light, (1, 30, 46, 3), border_radius=1)
    return s


class FishStage(StageBase):
    name = "Niveau 12 - La pêche dans la Sambre"
    tips = ["Après une nuit pareille, rien ne vaut un peu de pêche !",
            "ESPACE : lancer. Puis Gauche/Droite pour guider l'hameçon",
            "Évite les brols ! Il faut 10 kg, et les poissons sont comptés."]
    GOAL = 10.0
    BOTTOM = 640
    BX = 25  # le panier, a cote du pecheur
    CAR = 236  # la voiture garee, a la fin
    TOP = 96  # surface de l'eau quand la camera est en haut

    def __init__(self, game):
        super().__init__(game)
        self.kg = 0.0
        self.phase = "aim"
        self.gauge = 0.0
        self.hx, self.hy, self.vx = 0.0, 0.0, 0.0
        self.catch = None
        self.cam = 0.0
        self.end = 0
        self.fly_fish = []  # les poissons en l'air, de l'hamecon au panier
        self.inbox = []
        self.basket = make_fish_basket([])
        self.rnd = random.Random()
        self.fishes, self.junk = [], []
        for kind in ["gardon"] * 4 + ["perche"] * 4 + ["brème"] * 3 + ["carpe"] * 2 + ["silure"]:  # 19,5 kg en tout, et rien ne revient
            self.fishes.append(self.new_fish(kind))
        for k in range(22):
            self.junk.append({"kind": JUNK[k % len(JUNK)], "x": self.rnd.uniform(30 if k > 3 else 100, W - 16), "y": 64 + k * 26 + self.rnd.uniform(-7, 7), "a": self.rnd.uniform(-25, 25)})
        self.img = {k: make_fish(k) for k in FISHES}
        self.jimg = {k: make_junk(k) for k in JUNK}
        self.weeds = [(self.rnd.randrange(W), self.rnd.randint(16, 46)) for _ in range(30)]

    def new_fish(self, kind):
        lo = FISHES[kind][3]
        d = self.rnd.choice((-1, 1))
        return {"kind": kind, "x": self.rnd.uniform(30, W - 10), "y": min(self.BOTTOM - 40, lo + 30 + self.rnd.random() * 190), "d": d,
                "v": FISHES[kind][4] * self.rnd.uniform(0.9, 1.5), "ph": self.rnd.uniform(0, 6)}

    def update(self, inp):
        g = self.g
        self.tick()
        for f in self.fishes:
            f["x"] += f["d"] * f["v"]
            if f["x"] < 24 or f["x"] > W - 6:
                f["d"] = -f["d"]
                f["x"] = clamp(f["x"], 24, W - 6)
        for q in self.fly_fish:
            q[3] += 1
            if q[3] >= 34:  # plouf, dans le panier !
                self.inbox.append(q[0])
                self.basket = make_fish_basket(self.inbox)
                g.audio.play("block")
                self.spray(self.BX, self.TOP - self.cam - 44, (200, 226, 236), 8, 1.6)
        self.fly_fish = [q for q in self.fly_fish if q[3] < 34]
        if self.over:
            self.over -= 1
            return "dead" if self.over == 0 else None
        if self.end:
            self.end += 1
            self.cam *= 0.85
            if self.end == 80:
                g.fish_basket = list(self.inbox)  # c'est ce panier-la qui voyagera au niveau suivant
            elif self.end == 218:
                g.audio.play("block")
                self.spray(self.CAR - 13, 128, (214, 164, 96), 12, 2)
            elif self.end == 262:
                g.audio.play("horn")
            return "clear" if self.end > 330 else None
        if self.phase == "aim":
            self.gauge += 0.022
            self.cam += (0 - self.cam) * 0.2
            if inp.space_pressed:
                self.phase = "fly"
                self.fly = 0
                self.goal_x = 96 + (W - 120) * (0.5 - 0.5 * math.cos(self.gauge))
                g.audio.play("swing")
        elif self.phase == "fly":
            self.fly += 1
            u = self.fly / 34.0
            self.hx = 76 + (self.goal_x - 76) * u
            self.hy = -46 + 46 * u - math.sin(math.pi * u) * 30
            if self.fly >= 34:
                self.phase, self.hy, self.vx = "sink", 0.0, 0.0
                g.audio.play("splash")
                self.spray(self.hx, self.TOP, (190, 220, 210), 14)
        elif self.phase == "sink":
            self.vx += clamp((int(inp.right) - int(inp.left)) * 2.1 - self.vx, -0.16, 0.16)
            self.hx = clamp(self.hx + self.vx, 14, W - 14)
            self.hy += 1.15
            self.cam += (max(0.0, self.hy - 50) - self.cam) * 0.12
            for f in self.fishes:
                n = FISHES[f["kind"]][2]
                if abs(f["x"] - self.hx) < n * 0.5 + 2 and abs(f["y"] - self.hy) < n * 0.26 + 3:
                    self.catch = f
                    self.fishes.remove(f)
                    self.phase = "reel"
                    g.audio.play("bell")
                    break
            else:
                for j in self.junk:
                    if abs(j["x"] - self.hx) < 11 and abs(j["y"] - self.hy) < 9:
                        self.catch = {"kind": j["kind"]}
                        j["y"] = -999  # elle quitte la riviere
                        self.hearts -= 1
                        self.phase = "reel"
                        g.audio.play("wrong")
                        self.pop({"chaussure": "Une vieille godasse !", "pneu": "Un pneu, nondédjeu !", "caddie": "Un caddie du magasin !",
                                  "canette": "Une CARA... vide !", "capote": "Un préservatif usagé, beurk !", "parapluie": "Un parapluie !"}[j["kind"]], self.hx, 110, (255, 170, 130), 80)
                        break
            if self.phase == "sink" and (self.hy > self.BOTTOM - 14 or inp.space_pressed):
                self.phase = "reel"
        elif self.phase == "reel":  # on remonte
            self.hy -= 5.5
            self.hx += (86 - self.hx) * 0.03
            self.cam += (max(0.0, self.hy - 50) - self.cam) * 0.3
            if self.hy <= -20:
                c, self.catch = self.catch, None
                self.phase = "aim"
                if c and c["kind"] in FISHES:
                    kg = FISHES[c["kind"]][0]
                    self.kg += kg
                    self.pop(("%s : +%.1f kg !" % (c["kind"].capitalize(), kg)).replace(".", ","), 150, 60, (150, 255, 160), 80)
                    g.add_beer(1)
                    self.fly_fish.append([c["kind"], self.hx, self.hy + self.TOP - self.cam, 0])
                    if self.kg >= self.GOAL:
                        self.end = 1
                        g.audio.play("crowd")
                    elif self.kg + sum(FISHES[f["kind"]][0] for f in self.fishes) < self.GOAL:
                        self.over = 150
                        g.audio.play("die")
                elif self.hearts <= 0:
                    self.over = 120
                    g.audio.play("die")
        self.junk = [j for j in self.junk if j["y"] > -100]
        return None

    def draw_load(self, surf):
        """La peche est finie : le heros pose le panier sur le toit de la voiture."""
        g, n = self.g, self.end - 80
        surf.blit(g.art.sky, (0, 0))
        for (layer, _f), dy in zip(g.art.layers, (-30, -24, -20)):
            surf.blit(layer, (-150, dy))
        surf.fill((158, 152, 136), (0, R_TOP - 5, W, 5))
        surf.fill((92, 92, 98), (0, R_TOP, W, R_BOT - R_TOP))
        surf.fill((215, 212, 200), (0, R_TOP + 1, W, 1))
        surf.fill((118, 140, 76), (0, R_BOT, W, H - R_BOT))
        for x in range(0, W, 36):
            surf.fill((228, 224, 205), (x, (R_TOP + R_BOT) // 2 + 14, 18, 2))
        cx, cy = self.CAR, 172
        inside = n > 172
        t = self.t if inside else 0
        pygame.draw.ellipse(surf, (62, 62, 68), (cx - 46, cy - 4, 84, 8))
        draw_old_car(surf, cx, cy, t, 0.4, g.art.torso, 0, 182 < n < 200, 0.6, inside)
        roof = (cx - 13, cy - 45 + (int(math.sin(t * 0.5) * 0.8) if inside else 0))
        hx = int(min(cx - 82, -30 + n * 1.9))  # il arrive avec le panier a bout de bras
        walking = hx < cx - 82
        fy = 178
        if not inside:
            key = ("walk", 1) if walking and n % 16 < 8 else ("stand", 1)
            img = pygame.transform.scale(g.art.player[key], (32, 48))
            pygame.draw.ellipse(surf, (62, 62, 68), (hx - 14, fy - 4, 28, 7))
            draw_mullet(surf, hx - 8, fy - 37, -1, self.t, 0.9)
            surf.blit(img, (hx - 16, fy - 48))
        hold = (hx + 2, fy - 47 - (int(abs(math.sin(n * 0.2)) * 2) if walking else 0))
        u = clamp((n - 104) / 34.0, 0.0, 1.0)
        if u < 1:
            bx = hold[0] + (roof[0] - hold[0]) * u
            by = hold[1] + (roof[1] - hold[1]) * u - math.sin(math.pi * u) * 34
            if not inside and u == 0:  # les deux bras leves
                for sd in (-8, 8):
                    pygame.draw.line(surf, (30, 22, 20), (hx + sd, fy - 28), (hx + sd * 2, int(by) - 6), 5)
                    pygame.draw.line(surf, SKIN, (hx + sd, fy - 28), (hx + sd * 2, int(by) - 6), 3)
        else:
            bx, by = roof
        surf.blit(self.basket, self.basket.get_rect(midbottom=(int(bx), int(by))))
        if u >= 1:  # les ficelles
            for dx in (-10, 10):
                pygame.draw.line(surf, (240, 232, 210), (roof[0] + dx, roof[1] - 20), (roof[0] + dx, roof[1] + 1))
        surf.fill((18, 24, 22), (0, 0, W, 22))
        self.draw_hud(surf)
        self.draw_fx(surf)
        if self.live() and n > 140:
            g.text(surf, "Le panier est sur le toit. Direction le marché !", g.font_m, W // 2, 40, (255, 225, 80), center=True)

    def draw(self, surf):
        if self.end > 80:
            self.draw_load(surf)
            return
        g = self.g
        cam = int(self.cam)
        wy = self.TOP - cam  # la surface de l'eau
        depth = clamp(cam / float(self.BOTTOM), 0, 1)
        surf.fill((int(66 - 36 * depth), int(108 - 58 * depth), int(74 - 36 * depth)))
        for k in range(14):  # rayons troubles
            y = wy + k * 52
            if y < H:
                surf.fill((int(74 - 34 * depth), int(118 - 56 * depth), int(80 - 32 * depth)), (0, max(wy, y + int(math.sin(self.t * 0.02 + k) * 6)), W, 14))
        by = wy + self.BOTTOM
        if by < H + 40:  # la vase et les algues
            for x, h in self.weeds:
                pts = [(x + math.sin(self.t * 0.03 + x + j) * j * 1.2, by - j * h / 5) for j in range(6)]
                pygame.draw.lines(surf, (40, 72, 36), False, pts, 3)
            surf.fill((58, 50, 34), (0, by, W, H))
            for k in range(20):
                pygame.draw.ellipse(surf, (74, 64, 44), (k * 21 - 4, by - 3 - k % 3, 24, 8))
        for j in self.junk:
            y = j["y"] + wy
            if -30 < y < H + 30:
                img = pygame.transform.rotate(self.jimg[j["kind"]], j["a"] + math.sin(self.t * 0.02 + j["x"]) * 5)
                surf.blit(img, img.get_rect(center=(int(j["x"]), int(y))))
        for f in self.fishes:
            y = f["y"] + wy + math.sin(self.t * 0.04 + f["ph"]) * 3
            if -30 < y < H + 30:
                img = self.img[f["kind"]]
                if f["d"] < 0:
                    img = pygame.transform.flip(img, True, False)
                surf.blit(img, img.get_rect(center=(int(f["x"]), int(y))))
        # l'eau verte et trouble : on ne voit bien que pres de l'hamecon
        if not hasattr(self, "murk"):
            self.murk = pygame.Surface((W * 2, H * 2), pygame.SRCALPHA)
            self.murk.fill((40, 78, 46, 188))
            for r, a in ((104, 172), (88, 148), (72, 116), (56, 78), (40, 36)):
                pygame.draw.circle(self.murk, (44, 86, 50, a), (W, H), r)
        hx, hy = (int(self.hx), int(self.hy + wy)) if self.phase in ("sink", "reel") else (W // 2, -90)
        top = max(0, wy)
        if top < H and self.phase not in ("sink", "reel"):  # avant de lancer, on devine a peine ce qui nage
            plain = pygame.Surface((W, H - top), pygame.SRCALPHA)
            plain.fill((40, 78, 46, 188))
            surf.blit(plain, (0, top))
        elif top < H:
            surf.blit(self.murk, (0, top), (W - hx, H - hy + top, W, H - top))
        for k in range(12):  # des bulles
            x, y = (k * 61 + 17) % W, H - (self.t * (0.4 + k % 3 * 0.2) + k * 40) % (H + 30)
            if y > wy + 4:
                pygame.draw.circle(surf, (120, 160, 120), (x, int(y)), 1 + k % 2, 1)
        if wy > -60:  # le quai, le ciel, le pecheur
            if wy > 0:
                surf.fill((176, 204, 220), (0, 0, W, wy))
                surf.fill((224, 206, 180), (0, max(0, wy - 34), W, 34))
                for k in range(9):  # la ville d'en face
                    x = 98 + k * 34
                    c = [(150, 72, 52), (132, 62, 46), (120, 70, 55)][k % 3]
                    h = 18 + k * 7 % 12
                    surf.fill(c, (x, wy - h, 33, h))
                    pygame.draw.polygon(surf, (78, 84, 98), [(x, wy - h), (x + 5, wy - h - 6), (x + 28, wy - h - 6), (x + 33, wy - h)])
                    for q in range(3):
                        surf.fill((246, 220, 140) if (k + q) % 3 == 0 else (60, 72, 88), (x + 5 + q * 9, wy - h + 5, 5, 6))
                surf.fill((92, 112, 110), (210, wy - 12, 8, 12))
            pygame.draw.rect(surf, (134, 128, 118), (0, wy - 14, 84, 40))
            for k in range(3):
                pygame.draw.line(surf, (108, 102, 94), (0, wy - 4 + k * 11), (84, wy - 4 + k * 11))
            surf.fill((168, 162, 150), (0, wy - 16, 88, 4))
            for k in range(0, W, 14):
                if k > 84:
                    surf.fill((150, 190, 170), (k + int(math.sin(self.t * 0.05 + k) * 3), wy, 8, 1))
            img = pygame.transform.scale(g.art.player[("stand", 1)], (32, 48))
            draw_mullet(surf, 48, wy - 54, -1, self.t, 0.6)
            surf.blit(img, (40, wy - 64))
            surf.blit(self.basket, self.basket.get_rect(midbottom=(self.BX, wy - 13)))  # le panier, avec la vraie peche
        tip = (90, wy - 66)
        back = self.phase == "aim"
        if back:
            tip = (85, wy - 74)
        if wy > -90:
            pygame.draw.line(surf, (96, 60, 34), (66, wy - 36), tip, 2)
        if self.phase in ("fly", "sink", "reel"):
            x, y = int(self.hx), int(self.hy + wy)
            pygame.draw.line(surf, (222, 228, 220), tip, (x, y - 4))
            c = self.catch
            pygame.draw.lines(surf, (236, 238, 244), False, [(x, y - 6), (x, y + 2), (x - 3, y + 4), (x - 5, y + 1)], 2)
            if not c:
                pygame.draw.circle(surf, (230, 120, 120), (x - 3, y + 4), 2)
            else:
                im = pygame.transform.rotate(self.img[c["kind"]], 80) if c["kind"] in FISHES else self.jimg[c["kind"]]
                surf.blit(im, im.get_rect(midtop=(x, y)))
        elif self.phase == "aim" and not self.end and not self.over:
            u = 0.5 - 0.5 * math.cos(self.gauge)
            x = 96 + (W - 120) * u
            pygame.draw.polygon(surf, (255, 235, 90), [(x - 6, wy - 14), (x + 6, wy - 14), (x, wy - 4)])
            if (self.t // 25) % 2:
                g.text(surf, "ESPACE : lancer ici", g.font_s, W // 2 + 30, 44, (255, 255, 255), center=True)
        for kind, x0, y0, n in self.fly_fish:  # hop, du bout de la ligne au panier
            u = n / 34.0
            im = pygame.transform.rotate(self.img[kind], 80 + u * 200)
            surf.blit(im, im.get_rect(center=(int(x0 + (self.BX - x0) * u), int(y0 + (wy - 44 - y0) * u - math.sin(math.pi * u) * 26))))
        surf.fill((18, 24, 22), (0, 0, W, 22))
        self.draw_hud(surf)
        surf.fill((50, 60, 56), (170, 8, 100, 7))
        surf.fill((130, 220, 140), (171, 9, int(98 * min(1, self.kg / self.GOAL)), 5))
        g.text(surf, ("%.1f / %d kg" % (self.kg, self.GOAL)).replace(".", ","), g.font_m, 278, 4, (170, 255, 180))
        self.draw_fx(surf)
        if self.end and self.live():
            g.text(surf, "10 kg ! Le panier est plein !", g.font_m, W // 2, 108, (255, 225, 80), center=True)
        elif self.over:
            g.text(surf, "Plus d'hameçons..." if self.hearts <= 0 else "Plus assez de poissons...", g.font_b, W // 2, 104, (255, 110, 100), center=True)

    def bot(self, inp):
        if self.phase == "aim":
            inp.space_pressed = self.t % 50 == 0
        elif self.phase == "sink":
            goal, force = self.hx, 0
            for j in self.junk:
                if 0 < j["y"] - self.hy < 46 and abs(j["x"] - self.hx) < 22:
                    force = 1 if self.hx >= j["x"] and j["x"] < W - 40 or j["x"] < 40 else -1
            if not force:
                near = [f for f in self.fishes if 10 < f["y"] - self.hy < 90 and not any(math.hypot(j["x"] - f["x"], j["y"] - f["y"]) < 30 for j in self.junk)]
                inp.space_pressed = any(0 < j["y"] - self.hy < 13 and abs(j["x"] - self.hx) < 12 for j in self.junk)
                if near:
                    f = min(near, key=lambda f: abs(f["x"] - self.hx) - FISHES[f["kind"]][0] * 25)
                    goal = f["x"] + f["d"] * f["v"] * (f["y"] - self.hy) / 1.15
            inp.right, inp.left = force > 0 or goal > self.hx + 4, force < 0 or (not force and goal < self.hx - 4)


# ================================================================== NIVEAU 13 : EN ROUTE POUR LE MARCHE
def draw_market_gate(surf, x, base, t, font, small):
    """L'entree du marche de Charleroi : des etals colores, la foule, une grande banderole."""
    left = x - 90
    for k in range(4):  # maisons derriere
        hx = left + k * 46
        c = [(150, 72, 52), (132, 62, 46), (165, 92, 62), (120, 70, 55)][k]
        surf.fill(c, (hx, base - 66, 45, 66))
        pygame.draw.polygon(surf, (72, 78, 92), [(hx - 1, base - 66), (hx + 6, base - 78), (hx + 39, base - 78), (hx + 46, base - 66)])
        for q in range(3):
            surf.fill((232, 228, 214), (hx + 5 + q * 13, base - 58, 9, 13))
            surf.fill((58, 70, 88), (hx + 6 + q * 13, base - 57, 7, 11))
    for k in range(4):
        sx = left + 2 + k * 46
        c = [(210, 50, 55), (50, 120, 190), (240, 190, 60), (70, 150, 90)][k]
        surf.fill((120, 84, 54), (sx + 2, base - 15, 38, 15))
        for q in range(7):
            pygame.draw.circle(surf, [(230, 120, 40), (200, 50, 50), (120, 180, 70)][(q + k) % 3], (sx + 6 + q * 5, base - 16), 3)
        for q in range(7):
            surf.fill(c if q % 2 else (248, 246, 238), (sx + q * 6, base - 40, 6, 10))
            pygame.draw.circle(surf, c if q % 2 else (248, 246, 238), (sx + 3 + q * 6, base - 30), 3)
        pygame.draw.circle(surf, SKIN, (sx + 21, base - 22 + int(math.sin(t * 0.1 + k) * 1.5)), 4)
    sign = font.render("Marché de Charleroi", False, (255, 235, 130))
    r = sign.get_rect(center=(x, base - 54)).inflate(16, 8)
    pygame.draw.rect(surf, (30, 60, 120), r, border_radius=4)
    pygame.draw.rect(surf, (255, 235, 130), r, 1, border_radius=4)
    surf.blit(sign, sign.get_rect(center=r.center))
    for k in range(9):  # la foule
        px = left - 12 + k * 24
        y = base - int(abs(math.sin(t * 0.1 + k * 1.3)) * 2)
        surf.fill([(200, 60, 60), (60, 90, 170), (240, 240, 240), (90, 140, 90)][k % 4], (px, y - 11, 8, 10))
        pygame.draw.circle(surf, [SKIN, (150, 100, 70), (222, 170, 130)][k % 3], (px + 4, y - 14), 4)
        surf.fill([(60, 40, 26), (30, 26, 26), (190, 150, 80)][k % 3], (px, y - 19, 8, 3))


class MarketRoadStage(DriveStage):
    name = "Niveau 13 - En route pour le marché"
    tips = ["Le panier de poissons est sur le toit : en voiture !", "Haut / Bas : volant    Gauche / Droite : frein et gaz",
            "Toujours autant de trous... ESPACE : klaxon !"]
    LENGTH = 8000
    SEED = 14
    SIGN = "Marché %d km"
    HELLO = "Tout frais !"

    def draw_car(self, surf):
        super().draw_car(surf)
        if self.inv and (self.inv // 5) % 2 and not self.over:
            return
        if not hasattr(self, "basket"):
            self.basket = make_fish_basket(getattr(self.g, "fish_basket", None) or ["silure", "carpe", "brème", "perche", "gardon", "perche"])
        hop = int(self.bump) + (int(math.sin(self.t * 0.5) * 0.8) if self.speed > 0.2 else 0)
        sway = math.sin(self.t * 0.23) * min(1.5, self.speed * 0.4)
        img = pygame.transform.rotate(self.basket, sway)
        surf.blit(img, img.get_rect(midbottom=(CAR_X - 13, int(self.y) - 44 - hop)))

    def draw_goal(self, surf, x):
        draw_market_gate(surf, x, 130, self.t, self.g.font_sign, self.g.font_s)


# ================================================================== NIVEAU 14 : LE MARCHE
MARKET_FISH = [("Gardon", "gardon", 3), ("Perche", "perche", 5), ("Brème", "brème", 6), ("Carpe", "carpe", 9)]


class MarketStage(StageBase):
    name = "Niveau 14 - Le marché"
    tips = ["ESPACE ou ENTRÉE : crier « Il est beau mon poisson ! » (3 fois)",
            "1, 2, 3 ou 4 : le prix du poisson demandé (ou les flèches)",
            "Puis ESPACE ou ENTRÉE : dire merci !"]
    PRICES = {3: "3 euros, s'il vous plaît !", 5: "C'est 5 euros !", 6: "6 euros pour les poissons !", 9: "9 euros, petit sac gratuit !"}
    GOAL = 6

    def __init__(self, game):
        super().__init__(game)
        self.sold = 0
        self.euros = 0
        self.phase = "cry"
        self.cry = 0.0
        self.wait = 0
        self.client = None
        self.end = 0
        self.pick = 0  # l'etiquette choisie
        self.hero_say, self.hero_t = "", 0
        self.rnd = random.Random()
        self.fish_img = {k: pygame.transform.scale(make_fish(k), (make_fish(k).get_width() * 3 // 2, make_fish(k).get_height() * 3 // 2)) for _n, k, _p in MARKET_FISH}
        self.crowd = [{"x": self.rnd.uniform(0, W), "d": self.rnd.choice((-1, 1)), "v": self.rnd.uniform(0.2, 0.6), "look": self.rnd.randrange(12)} for _ in range(12)]

    def say(self, text, voice):
        """Le heros parle pour de vrai (les phrases enregistrees)."""
        n = self.g.audio.speak(voice)
        self.hero_say, self.hero_t = text, n + 10

    # --------------------------------- ce que dit le heros
    def do_cry(self, n=1):
        self.cry = min(3.0, self.cry + n)
        self.say("Il est beau mon poisson !", "cri")
        if self.cry > 2.4:  # trois cris, meme espaces
            self.cry = 0.0
            self.phase = "come"
            f = self.rnd.randrange(4)
            self.client = {"x": W + 20.0, "fish": f, "look": self.rnd.randrange(12), "to": 236 + self.rnd.randrange(12)}

    def do_price(self, euros):
        g = self.g
        name, _k, price = MARKET_FISH[self.client["fish"]]
        self.say(self.PRICES.get(euros, "%d euros, s'il vous plaît !" % euros), "prix%d" % euros)
        if euros == price:
            self.phase = "bye"
            self.wait = 9 * FPS + self.hero_t
        else:
            self.fail("%d euros pour %s ? Au revoir !" % (euros, "une " + name.lower() if name != "Gardon" else "un gardon"))

    def do_bye(self):
        g = self.g
        self.say("Merci et à bientôt, cher client !", "merci")
        self.sold += 1
        self.euros += MARKET_FISH[self.client["fish"]][2]
        g.add_beer(2)
        self.pop("Vendu !", self.client["x"], 70, (150, 255, 160), 60)
        self.phase = "leave"
        if self.sold >= self.GOAL:
            self.end = 1
            g.audio.play("crowd")

    def fail(self, why):
        self.hearts -= 1
        self.g.audio.play("wrong")
        self.client["angry"] = why
        self.phase = "leave"
        self.wait = 90
        if self.hearts <= 0:
            self.over = 150
            self.g.audio.play("die")

    def update(self, inp):
        g = self.g
        self.tick()
        ok = inp.space_pressed or inp.start_pressed
        if self.hero_t:
            self.hero_t -= 1
        if g.audio.ok and g.audio.music and not g.audio.muted:  # la musique baisse quand il parle
            g.audio.music.set_volume(g.audio.level * (0.3 if self.hero_t > 8 else 1.0))
        for c in self.crowd:
            c["x"] = (c["x"] + c["d"] * c["v"]) % (W + 40)
        if self.over:
            self.over -= 1
            return "dead" if self.over == 0 else None
        if self.end:
            self.end += 1
            if self.end > 170:
                return "clear"
        c = self.client
        if self.phase == "cry":
            if ok and self.hero_t < 22:  # il finit sa phrase avant de crier encore
                self.do_cry()
        elif self.phase == "come":
            c["x"] += clamp(c["to"] - c["x"], -2.2, 2.2)
            if abs(c["x"] - c["to"]) < 1:
                self.phase = "price"
                self.wait = 13 * FPS
                g.audio.play("stomp")
        elif self.phase == "price":
            self.wait -= 1
            d = int(inp.right_pressed) - int(inp.left_pressed)
            if d:
                self.pick = (self.pick + d) % 4
                g.audio.play("block")
            if 1 <= inp.digit <= 4:  # les chiffres marchent aussi
                self.pick, ok = inp.digit - 1, True
            if ok:
                self.do_price(MARKET_FISH[self.pick][2])
            elif self.wait <= 0:
                self.fail("Bon, j'ai pas toute la journée !")
        elif self.phase == "bye":
            self.wait -= 1
            if ok and self.hero_t < 22:
                self.do_bye()
            elif self.wait <= 0:
                self.fail("Même pas un merci ?!")
        elif self.phase == "leave":
            if self.wait > 0 and c.get("angry"):
                self.wait -= 1
            else:
                c["x"] += 2.4
                if c["x"] > W + 30 and not self.end:
                    self.client = None
                    self.phase = "cry"
        return None

    LOOKS = [((200, 60, 60), (60, 40, 26)), ((60, 90, 170), (190, 150, 80)), ((90, 140, 90), (30, 26, 26)), ((230, 180, 70), (150, 150, 156)),
             ((150, 80, 150), (120, 60, 30)), ((90, 170, 180), (60, 40, 26))]

    def person(self, surf, x, y, look, sc, t, arm=False):
        """Un badaud ou un client (sc = echelle) ; arm : il pointe le poisson du doigt."""
        shirt, hair = self.LOOKS[look % 6]
        skin = [SKIN, (150, 100, 70), (222, 170, 130)][look % 3]
        lady = look % 2 == 1
        s = pygame.Surface((34, 58), pygame.SRCALPHA)
        k = (30, 24, 26)
        if lady:
            pygame.draw.polygon(s, k, [(9, 30), (25, 30), (29, 56), (5, 56)])
            pygame.draw.polygon(s, shirt, [(10, 31), (24, 31), (27, 54), (7, 54)])
        else:
            for lx in (10, 18):
                s.fill(k, (lx - 1, 38, 8, 18))
                s.fill((52, 62, 96), (lx, 38, 6, 16))
        pygame.draw.rect(s, k, (7, 20, 20, 22), border_radius=5)
        pygame.draw.rect(s, shirt, (8, 21, 18, 20), border_radius=4)
        pygame.draw.circle(s, k, (17, 12), 9)
        pygame.draw.circle(s, skin, (17, 12), 8)
        pygame.draw.rect(s, hair, (9, 3, 16, 6), border_radius=3)
        if lady:
            s.fill(hair, (8, 7, 4, 14))
            s.fill(hair, (23, 7, 3, 14))
        s.fill(k, (12, 11, 2, 3))
        s.fill(k, (18, 11, 2, 3))
        s.fill((160, 50, 50), (13, 16, 5, 2))
        if arm:
            pygame.draw.line(s, k, (10, 26), (0, 34), 6)
            pygame.draw.line(s, shirt, (10, 26), (4, 31), 4)
            pygame.draw.line(s, skin, (4, 31), (0, 34), 3)
        else:
            pygame.draw.line(s, k, (9, 25), (7, 38), 5)
            pygame.draw.line(s, shirt, (9, 25), (7, 38), 3)
        if sc != 1:
            s = pygame.transform.scale(s, (int(34 * sc), int(58 * sc)))
        surf.blit(s, s.get_rect(midbottom=(int(x), int(y) - int(abs(math.sin(t * 0.12)) * 2))))

    def draw(self, surf):
        g = self.g
        surf.blit(g.art.sky, (0, 0))
        for k in range(9):  # les maisons de la place
            x = k * 46 - 10
            c = [(150, 72, 52), (132, 62, 46), (165, 92, 62), (120, 70, 55)][k % 4]
            h = 62 + k * 13 % 18
            surf.fill(c, (x, 118 - h, 45, h))
            for y in range(118 - h, 118, 4):
                pygame.draw.line(surf, tuple(int(v * 0.86) for v in c), (x, y), (x + 44, y))
            pygame.draw.polygon(surf, (72, 78, 92), [(x - 1, 118 - h), (x + 6, 106 - h), (x + 39, 106 - h), (x + 46, 118 - h)])
            for q in range(3):
                surf.fill((232, 228, 214), (x + 5 + q * 13, 126 - h, 9, 14))
                surf.fill((250, 220, 130) if (k + q) % 4 == 0 else (58, 70, 88), (x + 6 + q * 13, 127 - h, 7, 12))
        surf.fill((158, 152, 140), (0, 118, W, H))
        for y in range(118, H, 7):
            for x in range((y // 7) % 2 * 8, W, 16):
                surf.fill((142, 136, 126), (x, y, 15, 1))
        for c in self.crowd:
            self.person(surf, c["x"] - 20, 134, c["look"], 0.62, self.t + c["look"] * 9)
        for k in range(12):  # guirlande de fanions
            x = k * 34
            pygame.draw.polygon(surf, [(24, 24, 28), (250, 212, 40), (225, 40, 48)][k % 3], [(x, 26 + (k % 2) * 2), (x + 12, 26 + (k % 2) * 2), (x + 6, 37)])
        # notre etal, le heros derriere
        for px in (18, 196):
            surf.fill((104, 68, 40), (px, 60, 4, 116))
        img = pygame.transform.scale(g.art.torso, (48, 54))
        up = self.hero_t > 30
        draw_mullet(surf, 74, 108, -1, self.t, 0.7)
        surf.blit(img, (62, 90 - (2 if up and (self.t // 5) % 2 else 0)))
        for k in range(12):
            c = (24, 24, 28) if k % 2 else (248, 248, 246)
            surf.fill(c, (10 + k * 17, 50, 17, 16))
            pygame.draw.circle(surf, c, (18 + k * 17, 66), 8, draw_bottom_left=True, draw_bottom_right=True)
        pygame.draw.polygon(surf, (120, 78, 46), [(8, 142), (212, 142), (222, 182), (0, 182)])
        pygame.draw.polygon(surf, (212, 234, 244), [(12, 138), (208, 138), (216, 170), (4, 170)])  # la glace
        for k in range(46):
            surf.fill((240, 250, 255), (10 + (k * 41) % 198, 140 + (k * 17) % 28, 3, 2))
        surf.fill((92, 58, 34), (0, 182, 222, 22))
        g.text(surf, "CHEZ MULET - POISSON FRAIS", g.font_s, 111, 193, (255, 235, 150), center=True)
        want = self.client["fish"] if self.client and self.phase in ("price", "bye") else None
        for i, (name, kind, price) in enumerate(MARKET_FISH):
            x = 34 + i * 50
            for q in range(2):
                f = self.fish_img[kind]
                surf.blit(f, f.get_rect(center=(x - 3 + q * 6, 150 + q * 9)))
            r = pygame.Rect(x - 17, 164, 38, 14)
            pygame.draw.rect(surf, (255, 235, 90) if want == i and (self.t // 8) % 2 else (252, 250, 240), r, border_radius=2)
            pygame.draw.rect(surf, (60, 44, 36), r, 1, border_radius=2)
            if self.phase == "price" and self.pick == i:  # le cadre rouge : l'etiquette choisie
                pygame.draw.rect(surf, (230, 40, 40), r.inflate(6, 6), 2, border_radius=3)
            g.text(surf, "%d: %d €" % (i + 1, price), g.font_s, r.centerx + 1, r.centery + 1, (40, 30, 28), center=True, shadow=False)
            if want == i:
                pygame.draw.polygon(surf, (255, 90, 60), [(x - 4, 124 + self.t // 8 % 2 * 2), (x + 6, 124 + self.t // 8 % 2 * 2), (x + 1, 132 + self.t // 8 % 2 * 2)])
        c = self.client
        if c:
            self.person(surf, c["x"], 206, c["look"], 1.35, self.t if self.phase in ("come", "leave") else 0, self.phase == "price")
            line = None
            if self.phase == "price":
                n = MARKET_FISH[c["fish"]][0]
                line = ["Moi je veux !", "%s, là. C'est combien ?" % ("Un gardon" if n == "Gardon" else "Une " + n.lower())]
            elif c.get("angry"):
                line = [c["angry"]]
            elif self.phase == "bye":
                line = ["Voilà pour vous !"]
            if line:
                draw_bubble(surf, g.font_s, line, c["x"] + 20, 116, c["x"], 128)
        if self.hero_t:
            draw_bubble(surf, g.font_s, [self.hero_say], 92, 82, 90, 92)
        # en haut : l'etat de la vente ; en bas a droite : ce qu'il faut dire
        surf.fill((18, 18, 24), (0, 0, W, 22))
        self.draw_hud(surf)
        g.text(surf, "Vendus : %d/%d" % (self.sold, self.GOAL), g.font_m, 176, 4, (170, 255, 180))
        g.text(surf, "%d €" % self.euros, g.font_m, 318, 4, (255, 225, 90))
        if not self.end and not self.over:
            todo = {"cry": "« Il est beau mon poisson ! »", "price": "« ... euros, s'il vous plaît »", "bye": "« Merci et à bientôt ! »"}.get(self.phase)
            if todo:
                panel = pygame.Surface((158, 40), pygame.SRCALPHA)
                panel.fill((14, 14, 22, 205))
                px = W - 160 if not c else 224
                surf.blit(panel, (px, 26))
                key = {"cry": "ESPACE ou ENTRÉE", "price": "Touche 1, 2, 3 ou 4", "bye": "ESPACE ou ENTRÉE"}[self.phase]
                g.text(surf, todo, g.font_s, px + 79, 34, (255, 235, 120), center=True)
                g.text(surf, key, g.font_s, px + 79, 46, (200, 210, 225), center=True)
                if self.phase == "cry":
                    for k in range(3):
                        pygame.draw.circle(surf, (255, 200, 70) if self.cry >= k + 0.5 else (70, 70, 84), (px + 65 + k * 14, 58), 4)
                else:
                    surf.fill((70, 70, 84), (px + 20, 56, 118, 4))
                    surf.fill((255, 120, 80) if self.wait < 3 * FPS else (120, 220, 130), (px + 20, 56, int(118 * min(1.0, self.wait / ((13 if self.phase == "price" else 9) * FPS))), 4))
        self.draw_fx(surf)
        if self.end and self.live():
            g.text(surf, "Tout est vendu !", g.font_b, W // 2, 90, (255, 225, 80), center=True)
        elif self.over:
            g.text(surf, "Plus un client...", g.font_b, W // 2, 90, (255, 110, 100), center=True)

    def bot(self, inp):
        if self.phase in ("cry", "bye"):
            inp.space_pressed = self.t % 25 == 0
        elif self.phase == "price" and self.t % 20 == 0:
            if self.pick == self.client["fish"]:
                inp.start_pressed = True
            else:
                inp.right_pressed = True


# ================================================================== NIVEAU 15 : LA MAISON
HX, HG, HU = 96, 190, 1  # gauche de la maison, niveau du sol
HOUSE = [  # les dix blocs de briques, dans l'ordre : (x, y du bas, largeur, hauteur)
    (0, 0, 46, 26), (74, 0, 46, 26), (0, 26, 46, 20), (74, 26, 46, 20), (0, 46, 60, 16), (60, 46, 60, 16),
    (0, 62, 32, 24), (44, 62, 32, 24), (88, 62, 32, 24), (0, 86, 120, 34)]


def make_block(i):
    """Un bloc de briques de la maison ; le dernier est le toit."""
    _x, _y, w, h = HOUSE[i]
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    if i == 9:
        pygame.draw.polygon(s, (40, 30, 32), [(0, h - 1), (18, 6), (w - 19, 6), (w - 1, h - 1)])
        pygame.draw.polygon(s, (78, 84, 100), [(3, h - 2), (20, 8), (w - 21, 8), (w - 4, h - 2)])
        for y in range(12, h - 2, 5):
            pygame.draw.line(s, (62, 68, 82), (20 - (y - 8) * 17 // 24, y), (w - 21 + (y - 8) * 17 // 24, y))
        s.fill((110, 60, 48), (w - 38, 0, 10, 12))
        return s
    s.fill((40, 26, 24))
    for y in range(1, h - 1, 5):
        off = 0 if (y // 5) % 2 else 5
        for x in range(1 - off, w - 1, 11):
            c = [(168, 84, 60), (152, 72, 52), (178, 96, 68)][(x * 7 + y * 3 + i) % 3]
            r = pygame.Rect(x, y, 10, 4).clip(pygame.Rect(1, 1, w - 2, h - 2))
            s.fill(c, r)
    return s


class HouseStage(StageBase):
    name = "Niveau 15 - La maison"
    tips = ["Riche ! Construis ta maison : dix blocs de briques à poser.", "Gauche/Droite : guider le bloc    Bas : descendre plus vite",
            "Assoiffé, tu ne contrôles plus rien ! ESPACE : aller boire."]

    def __init__(self, game):
        super().__init__(game)
        self.placed = []
        self.beer = 100.0
        self.x, self.y = 0.0, 0.0
        self.away = 0
        self.end = 0
        self.blocks = [make_block(i) for i in range(10)]
        self.rnd = random.Random()
        self.shake = 0
        self.next()

    def next(self):
        i = len(self.placed)
        if i >= 10:
            return
        _x, _y, w, _h = HOUSE[i]
        self.x = clamp(HX + HOUSE[i][0] + self.rnd.choice((-1, 1)) * self.rnd.uniform(34, 74), 8, 286 - w)
        self.y = 24.0
        self.vx = 0.0
        self.wind = self.rnd.uniform(-0.28, 0.28)

    def update(self, inp):
        g = self.g
        self.tick()
        if self.shake:
            self.shake -= 1
        if self.over:
            self.over -= 1
            return "dead" if self.over == 0 else None
        if self.end:
            self.end += 1
            if self.end % 24 == 0 and self.end < 230:  # feu d'artifice
                x, y = self.rnd.uniform(60, W - 60), self.rnd.uniform(30, 80)
                self.spray(x, y, self.rnd.choice([(250, 212, 40), (230, 50, 56), (250, 250, 250), (120, 200, 255)]), 26, 3.2)
                g.audio.play("stomp")
            return "clear" if self.end > 280 else None
        # le travail donne soif ; on va boire a droite, et pendant ce temps le bloc tombe tout seul
        if self.away:
            self.away += 1
            if self.away == 42:
                g.audio.play("beer")
            if 40 < self.away < 92:
                self.beer = min(100.0, self.beer + 2.1)
            if self.away > 126:
                self.away = 0
        else:
            self.beer = max(0.0, self.beer - 0.155)
            if inp.space_pressed:
                self.away = 1
                g.audio.play("jump")
            if self.beer <= 0 and self.t % 90 == 0:
                self.pop("J'ai soif ! ESPACE !", 270, 120, (255, 180, 110), 60)
        i = len(self.placed)
        tx, ty, w, h = HOUSE[i]
        free = self.away or self.beer <= 0
        if free:
            self.vx += clamp(self.wind * 2 - self.vx, -0.05, 0.05)
        else:
            k = 1.0 if self.beer > 25 else 0.5  # la gorge seche : on guide moins bien
            self.vx += clamp((int(inp.right) - int(inp.left)) * 1.9 * k + self.wind - self.vx, -0.16, 0.16)
        self.x = clamp(self.x + self.vx, 4, 290 - w)
        self.y += 1.8 if inp.down and not free else 0.36 + 0.022 * i
        goal = HG - ty - h
        if self.y >= goal:
            err = self.x - (HX + tx)
            if abs(err) <= 11:
                self.placed.append(err * 0.35 if abs(err) > 3 else 0.0)
                g.audio.play("block")
                self.shake = 6
                if abs(err) <= 3:
                    g.add_beer(2)
                    self.pop("Parfait !", self.x + w / 2, goal - 8, (150, 255, 160), 50)
                else:
                    self.pop("Un peu de travers...", self.x + w / 2, goal - 8, (255, 230, 130), 50)
                for q in range(8):
                    self.parts.append([self.x + self.rnd.uniform(0, w), HG - ty, self.rnd.uniform(-1, 1), -0.6, 20, (200, 190, 180)])
                if len(self.placed) == 10:
                    self.end = 1
                    g.audio.play("crowd")
                    return None
            else:
                self.hearts -= 1
                g.audio.play("boom" if i == 9 else "hit")
                self.shake = 14
                self.pop("Patatras !", self.x + w / 2, goal - 6, (255, 140, 110), 60)
                for q in range(26):
                    self.parts.append([self.x + self.rnd.uniform(0, w), goal + self.rnd.uniform(0, h), self.rnd.uniform(-2, 2), self.rnd.uniform(-2.4, 0), 40, (168, 84, 60)])
                if self.hearts <= 0:
                    self.over = 120
                    g.audio.play("die")
                    return None
            self.next()
        return None

    def draw(self, surf):
        g = self.g
        surf.blit(g.art.sky, (0, 0))
        for (layer, _f), dy in zip(g.art.layers[:2], (-4, 2)):
            surf.blit(layer, (0, dy))
        surf.fill((112, 146, 78), (0, 176, W, H))
        for k in range(50):
            surf.fill((94, 128, 66), ((k * 47) % W, 179 + (k * 13) % 34, 4, 1))
        sy = random.randint(-1, 1) if self.shake else 0
        surf.fill((150, 140, 126), (HX - 8, HG, 136, 6))
        n = len(self.placed)
        # le plan de la maison, en pointilles
        if not self.end:
            for i in range(n, 10):
                x, y, w, h = HOUSE[i]
                r = pygame.Rect(HX + x, HG - y - h, w, h)
                on = i == n
                col = (255, 240, 120) if on and (self.t // 10) % 2 else ((255, 255, 255) if on else (206, 220, 236))
                for q in range(0, w, 6):
                    surf.fill(col, (r.left + q, r.top, 3, 1))
                    surf.fill(col, (r.left + q, r.bottom - 1, 3, 1))
                for q in range(0, h, 6):
                    surf.fill(col, (r.left, r.top + q, 1, 3))
                    surf.fill(col, (r.right - 1, r.top + q, 1, 3))
        for i, off in enumerate(self.placed):
            x, y, _w, h = HOUSE[i]
            surf.blit(self.blocks[i], (HX + x + off, HG - y - h + sy))
        if self.end:  # la porte, les fenetres, la lumiere, le drapeau
            k = self.end
            if k > 20:
                pygame.draw.rect(surf, (90, 54, 36), (HX + 47, HG - 46, 26, 46))
                pygame.draw.rect(surf, (40, 90, 160), (HX + 49, HG - 43, 22, 43))
                surf.fill((250, 220, 100), (HX + 66, HG - 22, 3, 3))
            if k > 40:
                for wx, w in ((32, 12), (76, 12)):
                    surf.fill((250, 226, 140), (HX + wx, HG - 86, w, 24))
                    pygame.draw.rect(surf, (240, 238, 226), (HX + wx, HG - 86, w, 24), 1)
                for wx in (12, 86):
                    surf.fill((250, 226, 140), (HX + wx, HG - 40, 22, 20))
                    pygame.draw.rect(surf, (240, 238, 226), (HX + wx - 1, HG - 41, 24, 22), 2)
                    pygame.draw.line(surf, (240, 238, 226), (HX + wx + 11, HG - 40), (HX + wx + 11, HG - 21))
            if k > 60:
                draw_belgian_flag(surf, HX + 58, HG - 114, self.t, 26, 6, 12)
                for q in range(4):
                    a = (self.t * 0.012 + q * 0.25) % 1.0
                    pygame.draw.circle(surf, (220, 222, 228), (int(HX + 88 + math.sin(a * 7) * 4), int(HG - 122 - a * 34)), 2 + int(a * 4))
        elif not self.over:  # la grue et le bloc
            _x, _y, w, h = HOUSE[n]
            bx, by = int(self.x), int(self.y)
            surf.fill((236, 180, 50), (0, 22, 300, 4))
            for q in range(0, 300, 12):
                pygame.draw.line(surf, (190, 138, 30), (q, 22), (q + 6, 26))
            surf.fill((60, 60, 68), (bx + w // 2 - 8, 25, 16, 5))
            for q in (6, w - 7):
                pygame.draw.line(surf, (70, 70, 78), (bx + w // 2, 29), (bx + q, by + (h - 4 if n == 9 else 0)))
            surf.blit(self.blocks[n], (bx, by))
            goal = HG - _y - h
            if goal - by > 16:  # l'ombre portee, pour viser
                pygame.draw.line(surf, (60, 80, 50), (bx, goal + h - 1), (bx + w - 1, goal + h - 1), 2)
        # la table a bieres, a droite, et le heros
        surf.fill((120, 78, 46), (332, 170, 44, 5))
        for x in (336, 368):
            surf.fill((92, 58, 34), (x, 175, 4, 24))
        for k in range(3):
            surf.blit(g.art.beer, (335 + k * 13, 159))
        a = self.away
        x = 262.0
        face = -1
        if a:
            if a < 40:
                x, face = 262 + 44 * a / 40.0, 1
            elif a < 92:
                x, face = 306, 1
            else:
                x = 306 - 44 * (a - 92) / 34.0
        if self.end:
            x, face = 250, -1
        drink = a and 40 <= a < 92
        key = ("walk", face) if a and not drink and (self.t // 5) % 2 else ("stand", face)
        pygame.draw.ellipse(surf, (88, 116, 62), (int(x) - 12, 200, 30, 6))
        draw_mullet(surf, x - 8 * face + 2, 167, -face, self.t, 0.8)
        surf.blit(pygame.transform.scale(g.art.player[key], (32, 48)), (int(x) - 14, 156))
        if drink or self.end:
            mug = pygame.transform.scale(g.art.beer, (15, 17))
            surf.blit(pygame.transform.rotate(mug, 55 * face if drink else 0), (int(x) + (10 if face > 0 else -22), 162 if drink else 150))
        surf.fill((18, 18, 24), (0, 0, W, 21))
        self.draw_hud(surf)
        g.text(surf, "Soif", g.font_s, 158, 6, (255, 150, 110) if self.beer < 25 and (self.t // 8) % 2 else (255, 255, 255))
        draw_mug_bar(surf, 196, 4, 80, self.beer / 100.0, self.t)
        g.text(surf, "Blocs %d/10" % n, g.font_s, W - 66, 6, (255, 225, 110))
        self.draw_fx(surf)
        if self.end > 70 and self.live():
            g.text(surf, "HOME SWEET BARAQUE !", g.font_sign, W // 2, 52, (255, 225, 80), center=True)
        elif self.over:
            g.text(surf, "Tout s'écroule...", g.font_b, W // 2, 96, (255, 110, 100), center=True)

    def bot(self, inp):
        if len(self.placed) >= 10:
            return
        x = HX + HOUSE[len(self.placed)][0]
        inp.right, inp.left = self.x < x - 1.5 - self.vx * 5, self.x > x + 1.5 - self.vx * 5
        if self.beer < 45 and not self.away and self.y < 45:
            inp.space_pressed = True


# ================================================================== NIVEAU 16 : LA PENDAISON DE CREMAILLERE
def make_finished_house():
    """La maison du niveau 15, terminee, de nuit (fenetres dessinees a part)."""
    s = pygame.Surface((128, 124), pygame.SRCALPHA)
    for i, (x, y, _w, h) in enumerate(HOUSE):
        s.blit(make_block(i), (4 + x, 122 - y - h))
    veil = pygame.Surface(s.get_size(), pygame.SRCALPHA)
    veil.fill((150, 150, 190, 255))
    s.blit(veil, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    s.fill((84, 58, 48), (50, 60, 28, 62))
    return s


GUEST_ITEMS = {"chope": True, "cara": True, "bac": True, "bouteille": False, "verre": False, "pack": False}


def make_guest_item(kind):
    """Ce que l'invite apporte : de la biere (chope, CARA, bac) ou de l'eau (bouteille, verre, pack)."""
    s = pygame.Surface((26, 26), pygame.SRCALPHA)
    k, blue, light = (24, 28, 40), (90, 180, 240), (200, 236, 255)
    if kind == "chope":
        pygame.draw.rect(s, k, (4, 5, 14, 19), border_radius=2)
        s.fill((240, 176, 44), (5, 9, 12, 14))
        s.fill((255, 214, 100), (6, 10, 3, 12))
        s.fill((255, 252, 240), (4, 3, 14, 7))
        pygame.draw.rect(s, (235, 238, 245), (17, 9, 6, 10), 2, border_radius=3)
    elif kind == "cara":
        s.blit(make_can((205, 45, 45)), (4, 1))
    elif kind == "bac":
        for q in range(4):
            s.fill((70, 40, 20), (3 + q * 6, 3, 3, 8))
            s.fill((250, 214, 70), (3 + q * 6, 2, 3, 2))
        pygame.draw.rect(s, k, (0, 9, 26, 15))
        s.fill((214, 50, 44), (1, 10, 24, 13))
        s.fill((250, 214, 70), (5, 14, 16, 5))
    elif kind == "bouteille":
        pygame.draw.rect(s, k, (6, 6, 13, 19), border_radius=3)
        pygame.draw.rect(s, blue, (7, 7, 11, 17), border_radius=2)
        s.fill(light, (9, 8, 2, 15))
        s.fill((250, 250, 255), (7, 13, 11, 6))
        s.fill((40, 90, 200), (9, 15, 7, 2))
        s.fill((40, 90, 200), (9, 1, 7, 4))
        s.fill(blue, (10, 5, 5, 2))
    elif kind == "verre":
        pygame.draw.polygon(s, k, [(4, 4), (20, 4), (17, 24), (7, 24)])
        pygame.draw.polygon(s, (226, 240, 250), [(6, 5), (18, 5), (16, 22), (8, 22)])
        pygame.draw.polygon(s, blue, [(6, 10), (18, 10), (16, 22), (8, 22)])
        s.fill(light, (9, 12, 2, 8))
    else:
        for q in range(3):
            pygame.draw.rect(s, k, (q * 8, 5, 9, 19), border_radius=3)
            pygame.draw.rect(s, blue, (1 + q * 8, 6, 7, 17), border_radius=2)
            s.fill((40, 90, 200), (3 + q * 8, 2, 4, 4))
        s.fill((236, 246, 255), (0, 12, 26, 5))
    return s


class PartyStage(StageBase):
    name = "Niveau 16 - La crémaillère"
    tips = ["Ta maison est finie : on fait la fête ! Tu gardes l'entrée.",
            "De la bière ? ENTRÉE : il peut entrer.",
            "De l'eau ?!   ESPACE : dehors !      Et vite, ça pousse !"]
    GOAL = 22
    DOOR, SPOT = 262, 196

    def __init__(self, game):
        super().__init__(game)
        self.rnd = random.Random()
        self.house = make_finished_house()
        self.items = {k: make_guest_item(k) for k in GUEST_ITEMS}
        self.inside = 0
        self.wait = self.pause = 0
        self.serie = 0
        self.gone = []
        self.end = 0
        self.fun = 0.0
        self.last = []
        self.queue = [self.new_guest(self.SPOT - 60 - k * 34) for k in range(5)]
        self.stars = [(self.rnd.randrange(W), self.rnd.randrange(24, 90), self.rnd.randrange(60)) for _ in range(40)]
        game.audio.set_music(0.1)

    def new_guest(self, x):
        beer = self.rnd.random() < 0.58
        if self.last[-3:] == [beer] * 3:
            beer = not beer
        self.last = self.last[-3:] + [beer]
        kind = self.rnd.choice([k for k, v in GUEST_ITEMS.items() if v == beer])
        # plus tard dans la soiree, certains cachent leur boisson dans un sac jusqu'au dernier moment
        return {"x": float(x), "kind": kind, "look": self.rnd.randrange(12), "bag": self.inside >= 8 and self.rnd.random() < 0.4, "ph": self.rnd.randrange(40)}

    def patience(self):
        return int(max(58, 150 - self.inside * 4.4))

    def answer(self, ok):
        """ok : on laisse entrer. Sinon, on degage."""
        g = self.g
        p = self.queue.pop(0)
        beer = GUEST_ITEMS[p["kind"]]
        self.pops = []
        self.queue.append(self.new_guest(min(self.queue[-1]["x"] - 34, -20)))
        p["out"] = "in" if ok else "off"
        p["y"], p["vx"], p["vy"], p["r"] = 0.0, -4.6, -4.2, 0.0
        self.gone.append(p)
        self.pause = 9
        self.wait = 0
        if ok == beer:
            self.serie += 1
            if ok:
                self.inside += 1
                g.add_beer(1)
                self.pop(self.rnd.choice(["Santé !", "Entre, m'fi !", "Bienvenue !", "Ça c'est un ami !"]), 220, 100, (255, 226, 120), 40)
                if self.inside >= self.GOAL:
                    self.end = 1
                    g.audio.play("crowd")
            else:
                g.audio.play("hit")
                self.pop(self.rnd.choice(["De l'eau ?! Dehors !", "Va boire à la Sambre !", "Pas d'eau ici !", "Allez, ouste !"]), 150, 100, (150, 214, 255), 40)
        else:
            self.serie = 0
            self.hearts -= 1
            g.audio.play("wrong")
            if ok:
                self.fun = max(0.0, self.fun - 0.2)
                self.inside = max(0, self.inside - 1)
                self.pop("Il a mis de l'eau dans la bière !", 190, 96, (255, 140, 120), 70)
            else:
                self.pop("Mais... il avait de la bière !", 170, 96, (255, 140, 120), 70)
            if self.hearts <= 0:
                self.over = 130
                g.audio.play("die")

    def update(self, inp):
        g = self.g
        self.tick()
        for p in self.gone:
            if p["out"] == "in":
                p["x"] += 2.6
            else:
                p["x"] += p["vx"]
                p["y"] += p["vy"]
                p["vy"] += 0.24
                p["r"] += 11
        self.gone = [p for p in self.gone if (p["x"] < self.DOOR + 6 if p["out"] == "in" else p["y"] < 90)]
        self.fun += clamp(self.inside / float(self.GOAL) - self.fun, -0.01, 0.004)
        if self.t % 15 == 0:  # la musique monte avec la fete
            g.audio.set_music(0.1 + 0.9 * (self.fun if not self.over else 0))
        if self.over:
            self.over -= 1
            return "dead" if self.over == 0 else None
        if self.end:
            self.end += 1
            if self.end == 100:
                g.audio.play("horn")
            if self.end == 200:
                g.audio.play("bell")
            return "clear" if self.end > 330 else None
        for i, p in enumerate(self.queue):
            goal = self.SPOT - i * 34
            p["go"] = p["x"] < goal - 1
            p["x"] = min(goal, p["x"] + 3.4)
        if self.pause:
            self.pause -= 1
            return None
        if self.queue[0]["x"] < self.SPOT - 14:
            return None
        self.wait += 1
        if inp.start_pressed:
            self.answer(True)
        elif inp.space_pressed:
            self.answer(False)
        elif self.wait > self.patience():  # trop lent : il se debrouille tout seul
            beer = GUEST_ITEMS[self.queue[0]["kind"]]
            self.answer(not beer)
            self.pop("Trop lent !", 200, 78, (255, 200, 110), 60)
        return None

    def draw_guest(self, surf, p, y):
        x = p["x"]
        hop = abs(math.sin((self.t + p["ph"]) * 0.3)) * 3 if p.get("go") else math.sin((self.t + p["ph"]) * 0.12) * 1
        if p.get("out") == "off":
            s = pygame.Surface((60, 70), pygame.SRCALPHA)
            MarketStage.person(MarketStage, s, 30, 66, p["look"], 0.95, 0)
            s = pygame.transform.rotate(s, p["r"])
            surf.blit(s, s.get_rect(center=(int(x), int(y - 28 + p["y"]))))
            img = pygame.transform.rotate(self.items[p["kind"]], -p["r"] * 2)
            surf.blit(img, img.get_rect(center=(int(x + 24), int(y - 40 + p["y"] * 1.3))))
            return
        pygame.draw.ellipse(surf, (34, 40, 40), (int(x) - 13, y - 3, 26, 6))
        MarketStage.person(MarketStage, surf, x, y - hop, p["look"], 0.95, self.t + p["ph"])
        first = self.queue and p is self.queue[0] and x > self.SPOT - 22
        if p["bag"] and not first and not p.get("out"):
            pygame.draw.polygon(surf, (60, 40, 26), [(x + 1, y - 31 - hop), (x + 19, y - 31 - hop), (x + 21, y - 9 - hop), (x - 1, y - 9 - hop)])
            pygame.draw.polygon(surf, (176, 134, 84), [(x + 2, y - 30 - hop), (x + 18, y - 30 - hop), (x + 20, y - 10 - hop), (x, y - 10 - hop)])
            self.g.text(surf, "?", self.g.font_m, int(x) + 10, int(y - 20 - hop), (60, 40, 26), center=True)
        else:
            surf.blit(self.items[p["kind"]], (int(x) - 2, int(y - 34 - hop)))

    def draw(self, surf):
        g = self.g
        beat = abs(math.sin(self.t * math.pi / 28))
        fun = self.fun
        for y in range(0, 176, 4):
            k = y / 176.0
            surf.fill((int(14 + 34 * k), int(16 + 26 * k), int(44 + 40 * k)), (0, y, W, 4))
        for x, y, q in self.stars:
            if (self.t + q) % 90 > 8:
                surf.fill((220, 224, 255), (x, y, 1, 1))
        pygame.draw.circle(surf, (244, 240, 214), (44, 48), 11)
        pygame.draw.circle(surf, (24, 24, 60), (49, 45), 10)
        for x, h in ((-20, 46), (70, 60), (150, 38)):  # les terrils dans la nuit
            pygame.draw.polygon(surf, (26, 28, 50), [(x - 50, 176), (x + 40, 176 - h), (x + 130, 176)])
        if fun > 0.3 and not self.over:  # les projecteurs de la fete
            beam = pygame.Surface((W, 176), pygame.SRCALPHA)
            for k in range(3):
                a = -1.57 + math.sin(self.t * 0.025 + k * 2.1) * 0.8
                c = [(255, 80, 120), (90, 200, 255), (255, 220, 80)][k]
                x0 = 300 + k * 18
                pygame.draw.polygon(beam, c + (int(60 * fun),), [(x0, 80), (x0 + math.cos(a - 0.09) * 260, 80 + math.sin(a - 0.09) * 260), (x0 + math.cos(a + 0.09) * 260, 80 + math.sin(a + 0.09) * 260)])
            surf.blit(beam, (0, 0))
        surf.fill((40, 58, 44), (0, 168, W, H))
        surf.fill((104, 98, 92), (0, 178, 300, 20))
        for x in range(0, 300, 20):
            surf.fill((84, 80, 76), (x, 178, 1, 20))
        # la maison danse : elle s'ecrase et s'etire en rythme
        k = fun * beat
        hw, hh = int(128 * (1 + 0.09 * k)), int(124 * (1 - 0.10 * k + 0.05 * fun))
        ox = int(306 + math.sin(self.t * math.pi / 56) * 5 * fun) - hw // 2
        oy = 178 - hh
        surf.blit(pygame.transform.scale(self.house, (hw, hh)), (ox, oy))
        fx, fy = hw / 128.0, hh / 124.0
        party = [(255, 90, 130), (100, 210, 255), (255, 224, 90), (140, 255, 140), (210, 130, 255)]
        for i, (wx, wy, ww, wh) in enumerate(((36, 36, 12, 24), (80, 36, 12, 24), (14, 80, 26, 22), (90, 80, 26, 22))):
            col = party[(self.t // 28 + i) % 5] if fun > 0.12 else (250, 226, 140)
            r = pygame.Rect(int(ox + wx * fx), int(oy + wy * fy), int(ww * fx), int(wh * fy))
            surf.fill(col, r)
            for q in range(min(4, int(self.inside / 4.0 + 0.8 - i * 0.3)) if self.inside else 0):  # les silhouettes qui dansent
                sx = r.left + 3 + q * 7
                if sx < r.right - 3:
                    j = int(abs(math.sin(self.t * math.pi / 28 + q + i)) * 4)
                    pygame.draw.circle(surf, (40, 26, 50), (sx, r.bottom - 9 - j), 3)
                    surf.fill((40, 26, 50), (sx - 3, r.bottom - 6 - j, 6, 6 + j))
            pygame.draw.rect(surf, (236, 232, 220), r.inflate(2, 2), 1)
        d = pygame.Rect(int(ox + 50 * fx), int(oy + 74 * fy), int(28 * fx), 178 - int(oy + 74 * fy))
        surf.fill((70, 44, 32), d)
        surf.fill(party[(self.t // 28) % 5] if fun > 0.12 else (250, 214, 120), d.inflate(-6, -4).move(0, 2))
        for k in range(int(fun * 7)):  # les notes de musique
            a = (self.t * 0.011 + k * 0.37) % 1.0
            x, y = 306 + math.sin(a * 6 + k * 2) * 40 + (k - 3) * 12, oy + 20 - a * 70
            c = party[k % 5]
            pygame.draw.circle(surf, c, (int(x), int(y)), 3)
            pygame.draw.line(surf, c, (x + 2, y), (x + 2, y - 9), 2)
            pygame.draw.line(surf, c, (x + 2, y - 9), (x + 7, y - 7), 2)
        for p in reversed(self.queue):
            if p["x"] > -30:
                self.draw_guest(surf, p, 194)
        # le heros, videur : bras croises devant la porte
        x, y = 240, 196
        pygame.draw.ellipse(surf, (34, 40, 40), (x - 15, y - 4, 32, 7))
        draw_mullet(surf, x + 8, 158, 1, self.t, 0.7)
        surf.blit(pygame.transform.scale(g.art.player[("stand", -1)], (32, 48)), (x - 14, y - 48))
        for p in self.gone:
            self.draw_guest(surf, p, 194)
        # la sono et le sonometre
        surf.fill((18, 18, 24), (0, 0, W, 22))
        self.draw_hud(surf)
        db = int(48 + 72 * fun + beat * 6 * fun)
        g.text(surf, "%d dB" % db, g.font_s, 146, 6, (255, 120, 100) if db > 100 else (255, 255, 255))
        for k in range(20):
            on = (db - 40) / 86.0 * 20 > k
            surf.fill((((110, 230, 120) if k < 10 else (255, 210, 70) if k < 15 else (255, 80, 70)) if on else (54, 56, 68)), (184 + k * 6, 7, 5, 8))
        g.text(surf, "Fête : %d/%d" % (self.inside, self.GOAL), g.font_s, W - 74, 6, (255, 225, 110))
        if not self.end and not self.over:
            if self.queue[0]["x"] >= self.SPOT - 14 and not self.pause:
                left = 1 - self.wait / float(self.patience())
                surf.fill((30, 30, 40), (self.SPOT - 20, 130, 40, 5))
                surf.fill((120, 230, 130) if left > 0.4 else (255, 110, 80), (self.SPOT - 19, 131, int(38 * left), 3))
            g.text(surf, "ENTRÉE : laisser entrer", g.font_s, 12, 203, (255, 226, 120))
            g.text(surf, "ESPACE : dégager", g.font_s, 160, 203, (150, 214, 255))
        if self.end > 90:  # la police !
            blue = (self.t // 8) % 2
            glow = pygame.Surface((W, H), pygame.SRCALPHA)
            glow.fill((60, 100, 255, 60) if blue else (255, 60, 60, 40))
            surf.blit(glow, (0, 0))
            x = int(max(20, 400 - (self.end - 90) * 5))
            pygame.draw.rect(surf, (20, 24, 40), (x, 170, 92, 28), border_radius=5)
            pygame.draw.rect(surf, (240, 242, 248), (x + 2, 172, 88, 22), border_radius=4)
            pygame.draw.polygon(surf, (20, 24, 40), [(x + 16, 172), (x + 28, 156), (x + 62, 156), (x + 74, 172)])
            pygame.draw.polygon(surf, (120, 170, 200), [(x + 20, 171), (x + 30, 158), (x + 43, 158), (x + 43, 171)])
            pygame.draw.polygon(surf, (120, 170, 200), [(x + 46, 171), (x + 46, 158), (x + 60, 158), (x + 69, 171)])
            surf.fill((40, 90, 210), (x + 2, 180, 88, 7))
            g.text(surf, "POLICE", g.font_s, x + 46, 184, (255, 255, 255), center=True)
            surf.fill((90, 140, 255) if blue else (40, 50, 90), (x + 34, 151, 10, 5))
            surf.fill((255, 80, 80) if not blue else (90, 40, 40), (x + 46, 151, 10, 5))
            for q in (20, 72):
                pygame.draw.circle(surf, (24, 24, 28), (x + q, 198), 8)
                pygame.draw.circle(surf, (150, 152, 160), (x + q, 198), 4)
        self.draw_fx(surf)
        if self.over:
            g.text(surf, "Fête ratée...", g.font_b, W // 2, 70, (255, 110, 100), center=True)
        elif self.end and self.live():
            g.text(surf, "TAPAGE NOCTURNE !" if self.end > 150 else "QUELLE FÊTE !", g.font_b, W // 2, 62, (255, 225, 80), center=True)
            if self.end > 190:
                g.text(surf, "Tout le monde au poste !", g.font_m, W // 2, 90, (255, 255, 255), center=True)

    def bot(self, inp):
        if self.wait == 24:
            beer = GUEST_ITEMS[self.queue[0]["kind"]]
            inp.start_pressed, inp.space_pressed = beer, not beer


# ================================================================== NIVEAU 17 : AU POSTE
class Dico:
    """Le correcteur : un vrai dictionnaire francais (Dicollecte, licence libre) et quelques regles de grammaire.
    Tout se passe dans le jeu, rien n'est envoye sur internet."""
    ELISIONS = {"l", "d", "j", "m", "t", "s", "c", "n", "qu", "lorsqu", "puisqu", "jusqu", "quoiqu", "presqu"}
    LETTERS = "aeiouyéèêàâçîïôûùëbcdfghjklmnpqrstvwxz"
    FLAT = str.maketrans("éèêëàâäîïôöùûüç", "eeeeaaaiioouuuc")
    COMMON = set("""c'est ça à mais est été était être et police policier fête musique bruit voisin voisins maison monsieur madame désolé désolée
        excuse excusez pardon promis parce que pourquoi alors avec sans pour dans chez beaucoup trop très bien crémaillère pendaison bière bières invité invités
        ami amis dansé danser chanté chanter dormir dormais dormi réveillé réveiller dérangé déranger nuit soir hier minuit heure heures fort volume
        jamais toujours encore plus moins fait faire faisait dit dire voulais voulait savais savait pouvais avais avait avons avez avaient étions étaient
        appelé appeler arrivé arriver arrêté arrêter commencé nouvelle construit construite terminé chien chat vélo gens monde juste aussi même après avant
        qu'il qu'on qu'elle j'ai j'étais j'avais n'ai n'est s'est d'accord aujourd'hui anniversaire oreille oreilles sourd cassé bloqué bouton faute""".split())
    USUAL = {"fesait": "faisait", "fesais": "faisais", "fesaient": "faisaient", "pourkoi": "pourquoi", "polisse": "police", "musike": "musique",
             "desoler": "désolé", "etai": "était", "étai": "était", "etais": "étais", "deja": "déjà", "voila": "voilà", "tres": "très", "kelkun": "quelqu'un", "quelquun": "quelqu'un", "aujourdhui": "aujourd'hui", "ke": "que", "ki": "qui", "biere": "bière", "bieres": "bières"}
    NOT_VERB = {"dernier", "premier", "hier", "cher", "léger", "fier", "amer", "hiver", "mer", "fer"}
    NOT_PART = {"marché", "passé", "pavé", "employé", "invité", "blessé", "accusé", "résumé", "côté", "été", "café", "pré", "thé", "pâté", "gré", "santé"}

    def __init__(self):
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        self.pages = {}
        try:
            with open(os.path.join(base, "mots", "mots_fr.txt"), encoding="utf-8") as fh:
                for page in fh.read().split("\n\n"):
                    self.pages[page[:2].lower()] = "\n" + page + "\n"
        except OSError as exc:
            print("Dictionnaire absent :", exc)

    def has(self, w):
        return ("\n" + w + "\n") in self.pages.get(w[:2].lower(), "")

    def known(self, w, first=False):
        """Ce mot existe-t-il ? (les noms propres : majuscule obligatoire)"""
        if not self.pages or len(w) == 1 and w.lower() in "aàyôo":
            return True
        low = w.lower()
        if self.has(w) or self.has(low) or w[0].isupper() and self.has(low.capitalize()) or w.isupper():
            return True
        if w[0].isupper() and not first:  # un nom de famille, sans doute
            return True
        if "-" in w:
            return all(self.known(p) for p in w.split("-") if p)
        return False

    def suggest(self, w):
        """La correction la plus probable d'un mot inconnu."""
        low = w.lower()
        if low in self.USUAL:
            return self.USUAL[low]
        if self.has(low.capitalize()):
            return low.capitalize()
        for n in (2, 1):  # l'apostrophe oubliee : jai, cest, quil
            if low[:n] in self.ELISIONS and len(low) > n + 1 and low[n] in "aeiouyéèêàâîôûh":
                rest = low[n:]
                flat = [c for c in ("était", "étais", "étaient", "est", "ai", "avais", "avait") if c.translate(self.FLAT) == rest.translate(self.FLAT)]
                if flat or self.known(rest):
                    return low[:n] + "'" + (flat[0] if flat else rest)
        cand = {}
        n = len(low)

        def offer(c, cost):
            if c != low and cost < cand.get(c, 9) and self.has(c):
                cand[c] = cost - (0.6 if c in self.COMMON else 0)
        flat = low.translate(self.FLAT)
        for c in self.COMMON:
            if c.translate(self.FLAT) == flat:
                return c
        for key, page in self.pages.items():  # le meme mot, aux accents pres
            if key.translate(self.FLAT) == flat[:2]:
                for c in page.split("\n"):
                    if len(c) == n and c.translate(self.FLAT) == flat and c != low:
                        cand[c] = min(cand.get(c, 9), 0.2)
        for i in range(n + 1):
            for ch in self.LETTERS:
                offer(low[:i] + ch + low[i:], 0.9 if i and ch == low[i - 1] else 1.1)
                if i < n:
                    same = ch.translate(self.FLAT) == low[i].translate(self.FLAT)
                    offer(low[:i] + ch + low[i + 1:], 0.3 if same else 1.0 + (0.4 if i == 0 else 0))
            if i < n:
                offer(low[:i] + low[i + 1:], 0.8 if i and low[i] == low[i - 1] else 1.0)
            if i < n - 1:
                offer(low[:i] + low[i + 1] + low[i] + low[i + 2:], 0.9)
        for a, b in (("ph", "f"), ("f", "ph"), ("k", "qu"), ("qu", "c"), ("c", "qu"), ("s", "ss"), ("ss", "c"), ("c", "ss"), ("o", "au"), ("o", "eau"), ("au", "eau"), ("é", "er"), ("er", "é"), ("é", "ait"), ("è", "ait"), ("è", "ai"), ("an", "en"), ("en", "an"), ("in", "ain"), ("z", "s"), ("ille", "ye")):
            i = low.find(a)
            while i >= 0:
                offer(low[:i] + b + low[i + len(a):], 0.7)
                i = low.find(a, i + 1)
        return min(cand, key=lambda c: (cand[c], c)) if cand else None

    def check(self, text):
        """Les fautes du texte : liste de (debut, fin, correction ou None)."""
        import re
        text = text.replace("’", "'")
        out, toks = [], []
        for m in re.finditer(r"[^\W\d_]+(?:['-][^\W\d_]+)*", text):
            w, at = m.group(), m.start()
            first = not text[:at].strip() or text[:at].rstrip()[-1] in ".!?"
            if w.lower().startswith("parce-que"):
                out.append((at, m.end(), "parce que"))
                continue
            if "'" in w and not self.has(w.lower()):
                parts = w.split("'")
                pos = at
                for k, p in enumerate(parts):
                    if p:
                        toks.append((p, pos, pos + len(p), k > 0, first and k == 0))
                        if k < len(parts) - 1 and p.lower() not in self.ELISIONS:
                            out.append((pos, pos + len(p), None))
                    pos += len(p) + 1
            else:
                toks.append((w, at, m.end(), False, first))
        for k, (w, a, b, el, first) in enumerate(toks):
            nxt = text[b:b + 1] == "'"
            if not nxt and not self.known(w, first):
                out.append((a, b, self.suggest(w)))
        out += self.grammar(toks, text)
        s = text.strip()
        if s:
            a = text.index(s[0])
            if s[0].islower():
                out.append((a, a + 1, "une majuscule au début"))
            if s[-1] not in ".!?…":
                e = len(text.rstrip())
                out.append((e - 1, e, "un point à la fin"))
        done, res = set(), []
        for f in sorted(out, key=lambda f: (f[0], -f[1])):
            if f[0] not in done:
                done.add(f[0])
                fix = f[2]
                if fix and not fix.startswith("un") and (text[f[0]].isupper() or not text[:f[0]].strip()):
                    f = (f[0], f[1], fix[0].upper() + fix[1:])
                res.append(f)
        return res

    AVOIR = set("ai as a avons avez ont avais avait avions aviez avaient aura aurait".split())
    ETRE = set("suis es est sommes êtes sont étais était étions étiez étaient sera serait".split())
    BETWEEN = set("pas jamais trop bien tout tous toutes juste seulement vraiment déjà encore beaucoup un peu toujours même été plus".split())
    PLURAL = set("des mes tes ses nos vos leurs ces plusieurs quelques deux trois quatre cinq sept huit dix vingt trente quarante".split())
    SMALL = set("que qui de du et ou mais très trop plus pour par en à au on il elle je tu nous vous leur dans avec sans a ont est sont y ne se me te le la les un une des ce ça si fois".split())

    def grammar(self, toks, text):
        """Les pieges classiques : é/er, a/à, est/et, ça/sa, les pluriels, les accords avec le sujet."""
        out = []
        low = [t[0].lower() for t in toks]
        n = len(low)

        def same(i, j):  # pas de ponctuation entre les deux mots
            return not any(c in ".,;:!?()\n" for c in text[toks[i][2]:toks[j][1]])

        def bad(i, fix):
            out.append((toks[i][1], toks[i][2], fix))
        for i, w in enumerate(low):
            if w == "polisse" and (i == 0 or low[i - 1] not in ("il", "elle", "on", "je", "que")):
                bad(i, "police")
            if w == "été" and i and i + 1 < n and same(i - 1, i) and same(i, i + 1) and low[i - 1] not in self.AVOIR | self.BETWEEN | {"l", "un", "en", "cet", "d", "bel", "chaque", "avoir", "ayant", "dernier"} \
                    and (low[i + 1][-1] == "é" or low[i + 1] in ("trop", "très", "fort", "forte", "cassée", "bloquée", "content", "là")):
                bad(i, "était")
            if w == "étai":
                bad(i, "était")
            if w in ("jetais", "jetait") and (i == 0 or low[i - 1] not in ("je", "tu", "il", "elle", "on", "qui", "ne", "les", "la", "le", "l", "me", "se")):
                bad(i, "j'étais")
            if w == "son" and i and low[i - 1] in ("il", "ils", "elles", "elle") and same(i - 1, i):
                bad(i, "sont" if low[i - 1][-1] == "s" else "est")
            if w == "il" and i + 1 < n and low[i + 1] in ("sont", "ont", "étaient", "avaient") and same(i, i + 1):
                bad(i, "ils")
        verb = lambda stem: self.has(stem + "ons") or self.has(stem + "eons") or (stem.endswith("c") and self.has(stem[:-1] + "çons"))
        for i, w in enumerate(low):
            p = low[i - 1] if i and same(i - 1, i) else ""
            q = low[i + 1] if i + 1 < n and same(i, i + 1) else ""
            j = i - 1  # l'auxiliaire, en sautant « pas », « trop »...
            while j >= 0 and low[j] in self.BETWEEN and same(j, i):
                j -= 1
            aux = low[j] if j >= 0 and same(j, i) else ""
            if aux in self.AVOIR | self.ETRE | {"jai"} and w not in self.NOT_VERB:
                if w.endswith("er") and w != "desoler" and self.has(w[:-2] + "é") and verb(w[:-2]):
                    bad(i, w[:-2] + "é")
                elif aux in self.AVOIR | {"jai"} and w in ("fais", "dis", "mit", "met", "vus", "bus"):
                    bad(i, {"fais": "fait", "dis": "dit", "mit": "mis", "met": "mis", "vus": "vu", "bus": "bu"}[w])
            if p in ("pour", "sans", "à", "vais", "va", "allais", "allait", "voulais", "voulait", "voulu", "veux", "peux", "pouvais", "pouvait", "devais", "dois", "faut", "fallait", "laisser", "faire") \
                    and w.endswith("é") and w not in self.NOT_PART and self.has(w[:-1] + "er") and verb(w[:-1]):
                bad(i, w[:-1] + "er")
            if w == "a" and (q in ("cause", "minuit", "partir", "côté", "charleroi", "fond", "nouveau", "propos") or p in ("jusqu", "grâce", "commencé", "chanté", "dansé")):
                bad(i, "à")
            if w == "à" and p in ("il", "elle", "on", "qui", "ça", "n", "y", "tout"):
                bad(i, "a")
            if w == "et" and p in ("il", "elle", "on", "qui", "c", "s", "ça", "n"):
                bad(i, "est")
            if w == "est" and q in ("je", "il", "elle", "on", "les", "nous", "tout", "j") and p not in ("", "c", "s", "n", "il", "elle", "on", "qui", "ça", "où", "y", "tout", "ce", "pas", "l", "qu", "que"):
                if q in ("je", "j", "on", "il"):
                    bad(i, "et")
            if w in ("ces", "ses") and q in ("la", "le", "un", "une", "pas", "moi", "lui", "mon", "ma", "à", "l", "parce", "vrai"):
                bad(i, "c'est")
            if w == "sa" and q in ("fait", "faisait", "va", "allait", "était", "a", "ne", "m", "n", "y", "marche", "marchait", "c", "arrive", "suffit", "me", "ira"):
                bad(i, "ça")
            if w == "ça" and p in ("dans", "avec", "pour", "de") and q in ("maison", "voiture", "femme", "fête", "musique", "mère"):
                bad(i, "sa")
            det = p in self.PLURAL or p == "les" and (i < 2 or low[i - 2] in ("tous", "toutes", "et", "que", "avec", "dans", "sur", "chez", "mais", "pour", "de", "par", "a", "ai", "avait", "ont", "invité", "réveillé", "dérangé"))
            if det and w not in self.SMALL and len(w) > 2 and w[-1] not in "sxz" and not toks[i][0][0].isupper():
                if w.endswith(("eau", "eu", "au")) and self.has(w + "x"):
                    bad(i, w + "x")
                elif w.endswith("al") and self.has(w[:-1] + "ux"):
                    bad(i, w[:-1] + "ux")
                elif self.has(w + "s"):
                    bad(i, w + "s")
            if p and p[-1] in "sx" and i > 1 and (low[i - 2] in self.PLURAL or low[i - 2] == "les") and same(i - 2, i - 1) and (i < 3 or low[i - 3] not in ("de", "un", "une", "avec", "chez", "pour")):
                fix = {"a": "ont", "est": "sont", "était": "étaient", "avait": "avaient", "va": "vont", "fait": "font", "faisait": "faisaient", "dormait": "dormaient", "voulait": "voulaient"}.get(w)
                if fix:
                    bad(i, fix)
            if p in ("il", "elle", "on", "ça"):
                fix = {} if p == "il" and w in ("sont", "ont", "étaient", "avaient") else {"étaient": "était", "étais": "était", "avaient": "avait", "avais": "avait", "ont": "a", "sont": "est", "sommes": "est", "avons": "a", "ai": "a", "faisaient": "faisait", "faisais": "faisait", "fais": "fait", "dis": "dit", "savais": "savait", "voulais": "voulait"}.get(w)
                if fix:
                    bad(i, fix)
            if p in ("je", "j"):
                fix = {"a": "ai", "as": "ai", "est": "suis" if p == "je" else "ai", "et": "ai" if p == "j" else "suis", "es": "suis" if p == "je" else "ai", "était": "étais", "avait": "avais", "étaient": "étais", "avaient": "avais",
                       "fait": "fais", "dit": "dis", "savait": "savais", "voulait": "voulais", "dormait": "dormais", "faisait": "faisais", "pensait": "pensais", "pouvait": "pouvais", "croyait": "croyais"}.get(w)
                if fix:
                    bad(i, fix)
            if p == "nous" and w in ("sont", "somme", "avon", "étaient", "avaient") and (i < 2 or low[i - 2] in ("et", "que", "car", "mais")):
                bad(i, {"sont": "sommes", "somme": "sommes", "avon": "avons", "étaient": "étions", "avaient": "avions"}[w])
            if p in ("si", "s") and w in ("j", "je", "on", "il") and q in ("aurais", "aurait", "serais", "serait"):
                bad(i + 1, {"aurais": "avais", "aurait": "avait", "serais": "étais", "serait": "était"}[q])
            if w == "malgré" and q == "que":
                bad(i + 1, "bien que")
        return out


class PoliceStage(StageBase):
    name = "Niveau 17 - Au poste"
    tips = ["Tapage nocturne ! Au clavier : écris ce qui t'est arrivé,", "avec une excuse valable... et sans fautes d'orthographe !",
            "ENTRÉE : donner ta feuille au policier."]
    MAXI = 230
    PASS = 60
    FACTS = {"la fête": "fete cremailler soiree anniversaire guindail danse danser dansait dansaient invite", "la musique": "musique bruit sono volume chanson chantait chante chanter tapage dj",
             "la bière": "biere chope cara bu buvait boire verre", "la maison": "maison baraque chez demenag construi", "les voisins": "voisin dormir dormait reveill plaint quartier rue",
             "la nuit": "nuit minuit soir heure tard matin"}
    EXCUSES = [("sourd oreille entend appareil bouchon", "Sourd d'oreille ? Mon beau-père aussi..."),
               ("bloque casse coince panne bouton telecommande marchait", "Un bouton cassé ? Du matériel de brol, ça."),
               ("cremailler demenag construi neuve nouvelle", "Une crémaillère, ça n'arrive qu'une fois !"),
               ("anniversaire naissance mariage", "Un anniversaire ? Fallait le dire !"),
               ("zebre sporting match gagne victoire champion football", "Le Sporting a gagné ? Alors là, je comprends !"),
               ("voisin kiki dj singe pigeon rat chien chat robert dede cousin copain copains amis belle-mere gille gilles", "C'est toujours la faute des autres, hein !"),
               ("montre horloge pendule savais dormais endormi oublie heure", "Pas vu l'heure ? Ça m'arrive aussi."),
               ("triste malade docteur medecin peur coeur reve", "Oh, pauvre petit père..."),
               ("frite friterie fricadelle boulet", "Des frites ? Vous m'en gardez, j'espère !")]
    CAUSE = "parce car cause puisque comme grace faute expres raison pensais croyais voulais"
    POLITE = "desole pardon excuse excusez promets promis regrette merci monsieur madame svp plait agent commissaire"

    def __init__(self, game):
        super().__init__(game)
        self.text = ""
        self.cur = 0  # le curseur : on peut revenir corriger
        self.phase = "write"  # write, read, note, ok
        self.pt = 0
        self.idle = 0
        self.faults = []
        self.score = 0
        self.notes = []
        self.reply = ""
        self.tries = 0
        art = game.art
        if not hasattr(art, "dico"):
            art.dico = Dico()
        self.dico = art.dico
        self.font = pygame.font.Font(None, 18)  # plus lisible : le f et les accents bien nets
        game.audio.set_music(0.12)

    # ------------------------------------------ l'analyse de l'excuse
    def judge(self):
        import re
        text = self.text.strip()
        self.faults = self.dico.check(text)
        fixed = text  # les mots mal ecrits comptent quand meme : le policier comprend « boutton »
        for a, b, fix in reversed(self.faults):
            if fix and not fix.startswith("un"):
                fixed = fixed[:a] + fix + fixed[b:]
        flat = fixed.lower().replace("’", "'").translate(Dico.FLAT)
        words = re.findall(r"[a-zœ]+", flat)
        n = len(words)

        def found(stems):
            return any(w == s or len(s) > 4 and w.startswith(s) for s in stems.split() for w in words)
        facts = [k for k, v in self.FACTS.items() if found(v)]
        excuse = next((r for s, r in self.EXCUSES if found(s)), "")
        cause = found(self.CAUSE)
        real = sum(1 for w in re.findall(r"[^\W\d_]+", text) if self.dico.known(w, True)) / float(max(1, n))
        parts = [("Ce qui s'est passé", min(30, 15 * len(facts)), 30), ("L'excuse", (25 if excuse else 0) + (15 if cause else 0), 40),
                 ("Politesse", 10 if found(self.POLITE) else 0, 10), ("Assez long", min(20, n * 3 // 2), 20)]
        if n < 4 or real < 0.55 or len(set(words)) < n * 0.45:  # n'importe quoi
            parts = [(a, 0, c) for a, _b, c in parts]
            excuse = ""
            self.reply = "C'est du charabia, ça !" if n >= 4 else "C'est un peu court, jeune homme !"
        elif not facts:
            self.reply = "Oui mais... il s'est passé quoi ?"
        elif not excuse and not cause:
            self.reply = "Et votre excuse, elle est où ?"
        elif not excuse:
            self.reply = "Mouais... si vous le dites."
        else:
            self.reply = excuse
        self.minus = 6 * len(self.faults)
        self.score = max(0, sum(p[1] for p in parts) - self.minus)
        self.notes = parts
        if self.score < self.PASS and self.minus >= 18 and sum(p[1] for p in parts) >= self.PASS:
            self.reply = "Et l'orthographe, c'est pour les chiens ?"

    def update(self, inp):
        g = self.g
        self.tick()
        self.pt += 1
        if self.over:
            self.over -= 1
            return "dead" if self.over == 0 else None
        if self.phase == "write":
            self.idle += 1
            for ch in inp.text:
                self.idle = 0
                self.type_char(ch)
            if inp.start_pressed and self.pt > 20:
                if len(self.text.strip()) < 3:
                    self.pop("Il faut écrire quelque chose !", 245, 150, (255, 160, 130), 70)
                else:
                    self.text = self.text.rstrip()
                    self.cur = len(self.text)
                    self.phase, self.pt = "read", 0
                    self.judge()
        elif self.phase == "read" and self.pt > 110:
            self.phase, self.pt = "note", 0
            self.tries += 1
            if self.score >= self.PASS:
                g.audio.play("bell")
                g.add_beer(max(1, self.score // 10))
            else:
                g.audio.play("wrong")
                self.hearts -= 1
                if self.hearts <= 0:
                    self.over = 260
        elif self.phase == "note" and self.pt > 30 and inp.start_pressed:
            if self.score >= self.PASS:
                self.phase, self.pt = "ok", 0
                g.audio.play("crowd")
            else:
                self.phase, self.pt = "write", 0
        elif self.phase == "ok" and self.pt > 150:
            return "clear"
        return None

    def type_char(self, ch):
        """Une touche : une lettre, un effacement ou un deplacement du curseur."""
        c, n = self.cur, len(self.text)
        if ch == "\x01":
            self.cur = max(0, c - 1)
        elif ch == "\x02":
            self.cur = min(n, c + 1)
        elif ch in "\x03\x04":
            rows = self.lines()
            i = max(k for k, (at, _ln) in enumerate(rows) if at <= c)
            j = i + (1 if ch == "\x04" else -1)
            if 0 <= j < len(rows):
                at, ln = rows[j]
                self.cur = min(at + c - rows[i][0], at + len(ln) - (1 if j < len(rows) - 1 else 0))
        elif ch in "\x05\x06":
            self.cur = 0 if ch == "\x05" else n
        elif ch == "\b":
            if c:
                self.edit(c - 1, c, "")
        elif ch == "\x7f":
            if c < n:
                self.edit(c, c + 1, "")
        elif c and self.text[c - 1] in "^¨" and ch.lower() in "aeiou":  # accent tape en deux fois
            self.edit(c - 1, c, dict(zip("aeiouAEIOU", "âêîôûÂÊÎÔÛ" if self.text[c - 1] == "^" else "äëïöüÄËÏÖÜ"))[ch])
        elif n < self.MAXI and ch.isprintable() and not (ch == " " and (c == 0 or self.text[c - 1] == " ")):
            self.edit(c, c, ch)
            if len(self.lines()) > 8:
                self.edit(c, c + len(ch), "")
        self.g.audio.play("key")

    def edit(self, a, b, new):
        """Remplace text[a:b] ; les fautes soulignees suivent le mouvement, celles qu'on touche disparaissent."""
        self.text = self.text[:a] + new + self.text[b:]
        self.cur = a + len(new)
        d = len(new) - (b - a)
        self.faults = [(x + d, y + d, f) if x >= b else (x, y, f) for x, y, f in self.faults if y < a or x > b or (x >= b and new == " ") or (y <= a and new == " ")]

    def lines(self, width=238):
        """Decoupe le texte en lignes : liste de (debut, texte)."""
        f = self.font
        out, start, last = [], 0, -1
        for i, ch in enumerate(self.text):
            if f.size(self.text[start:i + 1])[0] > width:
                cut = last + 1 if last >= start else i
                out.append((start, self.text[start:cut]))
                start = cut
            if ch == " ":
                last = i
        out.append((start, self.text[start:]))
        return out

    def draw_officer(self, surf):
        """Le brigadier derriere son bureau, moustache et kepi."""
        k = (24, 22, 28)
        t = self.t
        x, y = 56, 104 + int(math.sin(t * 0.05) * 1)
        reading = self.phase == "read"
        pygame.draw.rect(surf, k, (x - 29, y + 22, 58, 60), border_radius=12)
        pygame.draw.rect(surf, (44, 66, 122), (x - 27, y + 24, 54, 58), border_radius=11)
        pygame.draw.polygon(surf, (226, 232, 244), [(x - 9, y + 23), (x + 9, y + 23), (x, y + 42)])
        pygame.draw.polygon(surf, (24, 30, 54), [(x - 3, y + 26), (x + 3, y + 26), (x + 2, y + 44), (x - 2, y + 44)])
        pygame.draw.polygon(surf, (250, 212, 70), [(x + 15, y + 34), (x + 22, y + 34), (x + 18, y + 42)])
        pygame.draw.circle(surf, k, (x, y), 23)
        pygame.draw.circle(surf, (236, 178, 142), (x, y), 21)
        for s in (-1, 1):
            pygame.draw.circle(surf, k, (x + s * 22, y + 2), 5)
            pygame.draw.circle(surf, (226, 160, 126), (x + s * 22, y + 2), 4)
            blink = t % 170 < 6
            surf.fill((250, 250, 250) if not blink else (226, 160, 126), (x + s * 8 - 4, y - 3, 8, 6))
            if not blink:
                look = 2 if reading else 1
                surf.fill(k, (x + s * 8 - 1 + (int(math.sin(t * 0.15) * 2) if reading else 1), y - 3 + look, 3, 4))
            pygame.draw.line(surf, k, (x + s * 13, y - 8 + (2 if self.phase == "note" and self.score < self.PASS else -1)), (x + s * 4, y - 6), 3)
        pygame.draw.circle(surf, (232, 130, 110), (x, y + 5), 5)
        pygame.draw.polygon(surf, (80, 50, 32), [(x - 16, y + 14), (x - 6, y + 8), (x, y + 10), (x + 6, y + 8), (x + 16, y + 14), (x + 6, y + 15), (x, y + 13), (x - 6, y + 15)])
        if self.phase == "note" and self.pt < 70 and (t // 5) % 2:
            surf.fill((110, 40, 40), (x - 4, y + 15, 8, 4))
        pygame.draw.ellipse(surf, k, (x - 27, y - 34, 54, 20))
        pygame.draw.ellipse(surf, (36, 54, 104), (x - 25, y - 32, 50, 16))
        pygame.draw.rect(surf, (28, 40, 80), (x - 21, y - 22, 42, 8))
        pygame.draw.rect(surf, (16, 16, 22), (x - 23, y - 15, 46, 4), border_radius=2)
        pygame.draw.circle(surf, (250, 212, 70), (x, y - 21), 4)
        if reading:  # il lit la feuille
            pygame.draw.rect(surf, k, (x - 19, y + 36, 38, 28))
            surf.fill((250, 248, 238), (x - 18, y + 37, 36, 26))
            for q in range(4):
                surf.fill((150, 150, 160), (x - 14, y + 42 + q * 5, 26 - q % 2 * 8, 1))
            for s in (-1, 1):
                pygame.draw.circle(surf, (236, 178, 142), (x + s * 19, y + 52), 5)

    def draw(self, surf):
        g = self.g
        surf.fill((178, 186, 170), (0, 22, W, H))
        surf.fill((120, 140, 130), (0, 120, W, H))
        for x in range(0, W, 48):
            surf.fill((168, 176, 160), (x, 22, 1, 98))
        surf.fill((60, 70, 70), (0, 118, W, 3))
        # au mur : une horloge, un avis de recherche, la carte de Charleroi
        pygame.draw.circle(surf, (40, 40, 46), (18, 42), 12)
        pygame.draw.circle(surf, (248, 248, 240), (18, 42), 10)
        pygame.draw.line(surf, (30, 30, 36), (18, 42), (18 + math.sin(self.t * 0.002) * 7, 42 - math.cos(self.t * 0.002) * 7), 1)
        pygame.draw.line(surf, (30, 30, 36), (18, 42), (22, 39), 2)
        surf.fill((240, 226, 190), (80, 26, 31, 33))
        lab = g.font_s.render("AVIS", False, (120, 40, 30))
        surf.blit(lab, lab.get_rect(center=(96, 34)))
        surf.blit(g.art.pigeon[0], (88, 43))
        self.draw_officer(surf)
        # le bureau
        surf.fill((70, 44, 28), (0, 176, W, H))
        surf.fill((134, 88, 54), (0, 176, W, 5))
        for x in range(0, W, 26):
            surf.fill((82, 52, 34), (x, 183, 1, 30))
        # la feuille
        paper = pygame.Rect(114, 28, 264, 160)
        pygame.draw.rect(surf, (60, 50, 44), paper.move(3, 3))
        pygame.draw.rect(surf, (252, 250, 240), paper)
        pygame.draw.rect(surf, (90, 84, 76), paper, 1)
        ink = (40, 44, 90)
        surf.blit(g.font_m.render("PROCÈS-VERBAL", False, (40, 60, 120)), (122, 33))
        surf.blit(g.font_s.render("Que s'est-il passé ? Quelle est ton excuse ?", False, (110, 100, 96)), (122, 49))
        surf.fill((180, 60, 60), (122, 62, 248, 1))
        marks = self.phase in ("note", "ok") or self.phase == "write" and self.tries > 0
        rows = self.lines()
        for i in range(8):
            surf.fill((214, 220, 236), (122, 78 + i * 13, 248, 1))
        for i, (at, ln) in enumerate(rows[:8]):
            y = 67 + i * 13
            surf.blit(self.font.render(ln, False, ink), (126, y))
            if marks:
                for a, b, _f in self.faults:
                    a2, b2 = max(a, at), min(b, at + len(ln))
                    if a2 < b2:
                        x1, x2 = 126 + self.font.size(self.text[at:a2])[0], 126 + self.font.size(self.text[at:b2])[0]
                        for x in range(x1, x2, 2):
                            surf.fill((226, 40, 40), (x, y + 11 + (x // 2) % 2, 2, 1))
        if self.phase == "write" and (self.t // 20) % 2:
            i = max(k for k, (at, _ln) in enumerate(rows) if at <= self.cur)
            surf.fill((200, 40, 40), (125 + self.font.size(self.text[rows[i][0]:self.cur])[0], 67 + i * 13, 2, 11))
        surf.fill((18, 18, 24), (0, 0, W, 22))
        self.draw_hud(surf)
        if self.phase == "write":
            surf.blit(g.font_s.render("%d" % (self.MAXI - len(self.text)), False, (150, 140, 130)), (354, 174))
            surf.fill((18, 18, 24), (0, H - 20, W, 20))
            hint = "Écris au clavier    ENTRÉE : donner la feuille au policier"
            if self.tries:
                hint = "Flèches : revenir sur une faute soulignée    ENTRÉE : rendre"
            g.text(surf, hint, g.font_s, W // 2, H - 10, (255, 235, 120), center=True)
            if not self.text and not self.tries:
                draw_bubble(surf, g.font_s, ["Alors, on fait du", "bruit la nuit ?"], 56, 64, 58, 72)
            elif self.idle > 600 and (self.idle // 200) % 2:
                draw_bubble(surf, g.font_s, [["J'attends...", "La fête ? Le bruit ?"], ["Et l'excuse ?", "« Parce que... »"]][(self.idle // 400) % 2], 56, 64, 58, 72)
        elif self.phase == "read":
            draw_bubble(surf, g.font_s, ["Hmm" + "." * (1 + self.pt // 25 % 3)], 56, 62, 58, 70)
        elif self.phase == "note":
            self.draw_note(surf)
        self.draw_fx(surf)
        if self.phase == "ok":
            s = min(1.0, self.pt / 8.0)
            stamp = pygame.Surface((210, 44), pygame.SRCALPHA)
            pygame.draw.rect(stamp, (200, 36, 40), (0, 0, 210, 44), 4, border_radius=6)
            lab = g.font_m.render("EXCUSE ACCEPTÉE", False, (200, 36, 40))
            stamp.blit(lab, lab.get_rect(center=(105, 23)))
            stamp = pygame.transform.rotozoom(stamp, 12, 2.2 - 1.2 * s)
            surf.blit(stamp, stamp.get_rect(center=(246, 116)))
            draw_bubble(surf, g.font_s, ["Allez, filez !", "Mais la voiture,", "on la garde."], 56, 64, 58, 72)

    def draw_note(self, surf):
        g = self.g
        ok = self.score >= self.PASS
        box = pygame.Rect(4, 122, W - 8, 91)
        pygame.draw.rect(surf, (18, 20, 34), box, border_radius=5)
        pygame.draw.rect(surf, (120, 220, 130) if ok else (240, 100, 80), box, 2, border_radius=5)
        draw_bubble(surf, g.font_s, self.wrap(self.reply, 92), 56, 64, 58, 72)
        for i, (name, pts, top) in enumerate(self.notes):
            y = 128 + i * 12
            g.text(surf, name, g.font_s, 12, y, (220, 224, 236))
            g.text(surf, "%d/%d" % (pts, top), g.font_s, 118, y, (130, 230, 140) if pts >= top * 0.7 else (255, 200, 110) if pts else (255, 110, 100))
        g.text(surf, "Fautes : %d" % len(self.faults), g.font_s, 12, 176, (220, 224, 236))
        g.text(surf, "-%d" % self.minus if self.minus else "0", g.font_s, 118, 176, (255, 110, 100) if self.minus else (130, 230, 140))
        g.text(surf, "%d / 100" % self.score, g.font_m, 12, 192, (130, 230, 140) if ok else (255, 110, 100))
        surf.fill((70, 76, 100), (156, 128, 1, 78))
        if not self.faults:
            g.text(surf, "Zéro faute ! Impressionnant.", self.font, 164, 130, (150, 255, 160))
        for i, (a, b, fix) in enumerate(self.faults[:5]):
            w = self.text[a:b]
            lab = ("il manque " + fix) if fix and fix.startswith("un") and " " in fix else ("« %s »  →  %s" % (w, fix) if fix else "« %s » : ce mot n'existe pas" % w)
            g.text(surf, lab.replace("→", ">"), self.font, 164, 127 + i * 13, (255, 214, 190))
        if len(self.faults) > 5:
            g.text(surf, "... et %d de plus" % (len(self.faults) - 5), g.font_s, 290, 182, (200, 170, 160))
        if self.over:
            msg = "Au cachot ! Tu recommences."
        else:
            msg = "ENTRÉE : signer" if ok else "Il faut 60. ENTRÉE : corriger"
        if self.pt > 30 and (self.t // 22) % 3 or self.over:
            g.text(surf, msg, g.font_s, 164, 197, (255, 240, 130))

    def wrap(self, text, width):
        out, cur = [], ""
        for w in text.split():
            if self.g.font_s.size(cur + " " + w)[0] > width and cur and w not in "?!:":
                out.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        return out + [cur]

    BOT = "Bonsoir monsieur. On a fait la fête dans ma nouvelle maison et la musique était trop forte, parce que le bouton du volume était cassé. Je suis désolé pour les voisins."

    def bot(self, inp):
        if self.phase == "write":
            if len(self.text) < len(self.BOT) and not self.tries:
                inp.text = [self.BOT[len(self.text)]]
            else:
                inp.start_pressed = self.pt > 40
        elif self.phase == "note":
            inp.start_pressed = self.pt > 60


# ================================================================== NIVEAU 18 : LA DESCENTE EN TAPANT « FOOT »
def make_drunk(flip):
    """Un supporter saoul, couche par terre : vareuse zebree, gros ventre, echarpe et chope renversee (50x22)."""
    s = pygame.Surface((50, 22), pygame.SRCALPHA)
    k, wh, bk = (24, 20, 22), (246, 246, 244), (26, 26, 32)
    pygame.draw.ellipse(s, (62, 62, 68), (2, 17, 46, 5))
    for y, x in ((12, 4), (16, 2)):  # le jean et les baskets
        pygame.draw.line(s, k, (x + 3, y), (20, 14), 6)
        pygame.draw.line(s, (62, 88, 150), (x + 3, y), (20, 14), 4)
        s.fill(k, (x - 2, y - 4, 5, 8))
        s.fill(wh, (x - 1, y - 3, 3, 6))
    pygame.draw.ellipse(s, k, (15, 3, 21, 18))  # le ventre dans la vareuse rayee
    belly = pygame.Surface((19, 16), pygame.SRCALPHA)
    pygame.draw.ellipse(belly, wh, (0, 0, 19, 16))
    for x in range(2, 19, 6):
        for y in range(16):
            for q in range(x, min(19, x + 3)):
                if belly.get_at((q, y))[3]:
                    belly.set_at((q, y), bk)
    s.blit(belly, (16, 4))
    pygame.draw.circle(s, k, (40, 13), 7)  # la tete : nez rouge, yeux fermes, bouche ouverte
    pygame.draw.circle(s, SKIN, (40, 13), 6)
    s.fill(bk, (44, 7, 3, 12))
    s.fill(wh, (44, 10, 3, 2))
    s.fill(wh, (44, 14, 3, 2))
    s.fill((226, 60, 50), (37, 10, 3, 3))
    s.fill(k, (40, 8, 3, 1))
    s.fill(k, (38, 15, 3, 3))
    s.fill((230, 120, 110), (41, 11, 2, 2))
    for x in range(3):  # l'echarpe noire et blanche
        s.fill(bk if x % 2 else wh, (32, 6 + x * 4, 3, 4))
    pygame.draw.line(s, k, (28, 6), (24, 1), 4)  # le bras en l'air, la chope a la main
    pygame.draw.line(s, SKIN, (28, 6), (24, 1), 2)
    s.fill((240, 180, 50), (19, 0, 5, 5))
    s.fill((255, 252, 240), (17, 0, 2, 5))
    return pygame.transform.flip(s, True, False) if flip else s


def make_ball_machine():
    """La machine a boules pour enfants, avec un petit singe dedans (30x50)."""
    s = pygame.Surface((30, 50), pygame.SRCALPHA)
    k, red, dark = (24, 20, 26), (222, 44, 46), (160, 28, 34)
    pygame.draw.ellipse(s, (62, 62, 68), (2, 45, 26, 5))
    pygame.draw.rect(s, k, (4, 27, 22, 21), border_radius=2)  # le socle rouge
    s.fill(red, (5, 28, 20, 19))
    s.fill(dark, (21, 28, 4, 19))
    s.fill((250, 214, 70), (5, 28, 20, 2))
    pygame.draw.circle(s, k, (12, 35), 4)  # la molette
    pygame.draw.circle(s, (214, 218, 226), (12, 35), 3)
    s.fill(k, (9, 35, 7, 1))
    s.fill(k, (9, 41, 10, 5))
    s.fill((70, 60, 66), (10, 42, 8, 3))
    pygame.draw.circle(s, k, (15, 15), 14)  # le globe de verre
    pygame.draw.circle(s, (176, 220, 240), (15, 15), 13)
    balls = [(240, 70, 70), (70, 150, 240), (250, 210, 60), (90, 200, 110), (240, 130, 200), (250, 150, 60)]
    for i, (x, y) in enumerate(((5, 20), (10, 24), (15, 25), (20, 24), (25, 20), (3, 15), (27, 15))):
        pygame.draw.circle(s, k, (x, y), 3)
        pygame.draw.circle(s, balls[i % 6], (x, y), 2)
    s.blit(make_monkey(0), (3, 6), (5, 2, 24, 16))
    pygame.draw.circle(s, k, (15, 15), 14, 1)
    s.fill((250, 254, 255), (6, 6, 3, 2))
    s.fill((250, 254, 255), (5, 8, 2, 3))
    s.fill(k, (10, 0, 10, 3))
    s.fill(red, (11, 0, 8, 2))
    return s


SLOPE_W = 960  # largeur du decor de la descente ; il descend de 120 pixels, puis se repete


def make_slope_street():
    """La rue en pente : chaque maison est bien droite, posee un peu plus bas que sa voisine."""
    s = pygame.Surface((SLOPE_W, 250), pygame.SRCALPHA)
    rnd = random.Random(180)
    bricks = [(150, 66, 46), (168, 82, 54), (132, 56, 44), (176, 98, 66), (142, 74, 58)]
    widths = []
    while sum(widths) < SLOPE_W - 60:
        widths.append(rnd.choice((44, 48, 52, 56)))
    widths.append(SLOPE_W - sum(widths))
    x = 0
    for n, w in enumerate(widths):
        base = 100 + (x + w) // 8 + 1  # le sol, au coin le plus bas ; le trottoir cachera le reste
        h = rnd.choice((50, 54, 58, 62)) + (w // 8)
        top = base - h
        wall = bricks[n % 5]
        dark = tuple(int(v * 0.86) for v in wall)
        line = tuple(int(v * 0.6) for v in wall)
        roof = [(74, 80, 96), (88, 92, 106), (66, 70, 84)][n % 3]
        pygame.draw.polygon(s, (34, 34, 42), [(x, top), (x + 5, top - 14), (x + w - 6, top - 14), (x + w - 1, top)])
        pygame.draw.polygon(s, roof, [(x + 1, top - 1), (x + 6, top - 13), (x + w - 7, top - 13), (x + w - 2, top - 1)])
        for y in (top - 9, top - 5):
            s.fill(tuple(int(v * 0.82) for v in roof), (x + 6, y, w - 12, 1))
        s.fill((96, 46, 36), (x + w - 17, top - 21, 7, 10))
        s.fill((60, 34, 30), (x + w - 18, top - 22, 9, 2))
        s.fill(wall, (x, top, w, h + 2))
        for y in range(top + 3, base, 4):
            s.fill(dark, (x, y, w, 1))
        s.fill(line, (x, top, 1, h + 2))
        s.fill((214, 206, 190), (x, top, w, 2))
        cols = 3 if w >= 48 else 2
        for q in range(cols):
            wx = x + 5 + q * ((w - 8) // cols)
            s.fill((232, 228, 216), (wx, top + 7, 10, 14))
            s.fill((250, 220, 130) if rnd.random() < 0.3 else (52, 64, 84), (wx + 1, top + 8, 8, 12))
            s.fill((232, 228, 216), (wx + 4, top + 8, 1, 12))
        door = x + w - 15
        s.fill((232, 228, 216), (door - 1, base - 25, 12, 26))
        s.fill([(110, 40, 40), (44, 74, 116), (60, 90, 62), (84, 58, 40)][n % 4], (door, base - 24, 10, 26))
        s.fill((240, 210, 90), (door + 7, base - 12, 1, 2))
        s.fill((232, 228, 216), (x + 6, base - 31, 17, 14))
        s.fill((250, 220, 130) if rnd.random() < 0.3 else (52, 64, 84), (x + 7, base - 30, 15, 12))
        s.fill((232, 228, 216), (x + 14, base - 30, 1, 12))
        x += w
    return s


def draw_sport_hall(surf, x, base, t, font, small):
    """La salle des sports, au bas de la descente."""
    k = (30, 24, 28)
    pygame.draw.rect(surf, k, (x - 92, base - 84, 184, 84))
    surf.fill((158, 78, 56), (x - 90, base - 82, 180, 82))
    for y in range(base - 82, base, 5):
        surf.fill((136, 64, 46), (x - 90, y, 180, 1))
    pygame.draw.polygon(surf, k, [(x - 98, base - 82), (x - 70, base - 104), (x + 70, base - 104), (x + 98, base - 82)])
    pygame.draw.polygon(surf, (96, 104, 120), [(x - 94, base - 84), (x - 68, base - 102), (x + 68, base - 102), (x + 94, base - 84)])
    for q in range(6):
        surf.fill((250, 226, 140), (x - 82 + q * 29, base - 50, 18, 10))
    surf.fill((24, 60, 120), (x - 74, base - 77, 148, 20))
    lab = font.render("SALLE DES SPORTS", False, (255, 255, 255))
    surf.blit(lab, lab.get_rect(center=(x, base - 67)))
    surf.fill(k, (x - 18, base - 34, 36, 34))
    surf.fill((250, 226, 140), (x - 16, base - 32, 15, 32))
    surf.fill((250, 226, 140), (x + 1, base - 32, 15, 32))
    lab = small.render("Mini-foot ce soir", False, (255, 230, 110) if (t // 20) % 2 else (255, 255, 255))
    surf.blit(lab, lab.get_rect(center=(x, base - 93)))


class FootRideStage(StageBase):
    name = "Niveau 18 - La descente"
    tips = ["La police garde la voiture : on y va à vélo ! Tape F-O-O-T", "pour pédaler. Flèches HAUT / BAS : changer de côté.",
            "Prends les bières, évite les trous, les supporters..."]
    WORD = "FOOT"
    LENGTH = 13500
    LIMIT = 80 * 60
    BIKE_X = 96
    SLOPE = 0.125  # un pixel plus bas tous les huit pixels : tout tombe juste, rien n'est flou

    def __init__(self, game):
        super().__init__(game)
        self.rnd = random.Random(18)
        self.dist = 0.0
        self.speed = 2.0
        self.energy = 0.0
        self.idx = self.words = 0
        self.lane = 1
        self.y = float(R_SLOTS[1])
        self.wheel = 0.0
        self.inv = self.arrive = self.shake = 0
        self.good = self.bad = 0
        self.street = make_slope_street()
        self.drunks = [make_drunk(False), make_drunk(True)]
        self.machine = make_ball_machine()
        self.monkey = None  # la machine a boules qui est en train de parler
        self.talk = 0
        self.things = []
        x = 620
        last = 1
        while x < self.LENGTH - 380:
            prog = x / float(self.LENGTH)
            slots = [0, 1, 2, 3]
            self.rnd.shuffle(slots)
            n = 2 if self.rnd.random() < 0.15 + 0.45 * prog else 1
            if last not in slots[:n] and self.rnd.random() < 0.6:  # on oblige a bouger
                slots.remove(last)
                slots.insert(0, last)
            for q in range(n):
                self.things.append({"kind": self.rnd.choice(["drunk", "drunk", "kiki", "hole", "hole", "bin"]), "x": x + q * 8, "lane": slots[q]})
            near = min(slots[n:], key=lambda s: abs(s - last))
            for q in range(self.rnd.choice([0, 2, 3])):
                self.things.append({"kind": "beer", "x": x + 60 + q * 26, "lane": near})
            last = near
            x += self.rnd.randint(290, 370)

    def update(self, inp):
        g = self.g
        self.tick()
        self.good, self.bad = max(0, self.good - 1), max(0, self.bad - 1)
        self.shake = max(0, self.shake - 1)
        self.wheel += self.speed * 0.17
        if self.over:
            self.over -= 1
            self.speed *= 0.93
            self.dist += self.speed
            return "dead" if self.over == 0 else None
        if self.arrive:
            self.arrive += 1
            self.speed = max(0.0, min(self.speed, (self.LENGTH + 60 - self.dist) * 0.05))
            self.dist += self.speed
            self.lane = 0
            self.y += clamp(R_SLOTS[0] - self.y, -1.2, 1.2)
            if self.arrive == 70:
                self.pop("Juste à temps pour le match !", 200, 110, (255, 235, 120), 110)
                g.audio.play("crowd")
            return "clear" if self.arrive > 190 else None
        for ch in inp.typed:
            if ch.upper() == self.WORD[self.idx]:
                self.idx += 1
                self.energy = min(4.2, self.energy + 0.42)
                self.good = 8
                g.audio.play("key")
                if self.idx == 4:
                    self.idx = 0
                    self.words += 1
                    if self.words % 5 == 0 and not self.talk:
                        self.pop(self.rnd.choice(["FOOT ! FOOT ! FOOT !", "Allez l'Zèbre !", "Ça roule, m'fi !"]), self.BIKE_X + 60, self.y - 50, (255, 230, 110), 50)
            else:
                self.energy *= 0.7
                self.bad = 14
                g.audio.play("wrong")
        self.energy *= 0.988
        self.speed += clamp(2.0 + self.energy - self.speed, -0.12, 0.09)
        if inp.up_pressed:
            self.lane = max(0, self.lane - 1)
        if inp.down_pressed:
            self.lane = min(3, self.lane + 1)
        self.y += clamp(R_SLOTS[self.lane] - self.y, -2.4, 2.4)
        self.dist += self.speed
        self.inv = max(0, self.inv - 1)
        if self.speed > 4.6 and self.t % 3 == 0:
            self.parts.append([self.BIKE_X - 20, self.y - random.uniform(2, 34), -4.0, -0.4, 10, (230, 236, 245)])
        for o in self.things:
            dx = o["x"] - self.dist
            if o.get("done") or abs(dx) > (24 if o["kind"] == "drunk" else 15) + self.speed / 2 or abs(self.y - R_SLOTS[o["lane"]]) > 9:
                continue
            if o["kind"] == "beer":
                o["done"] = True
                g.add_beer(1)
            elif not self.inv:
                self.inv, self.shake = 90, 14
                self.hearts -= 1
                self.energy *= 0.3
                self.speed *= 0.5
                g.audio.play("hit")
                g.audio.play("hurt")
                self.pop({"drunk": self.rnd.choice(["Hé ! Ma bière !", "Hips... Allez l'Zèbre !"]), "kiki": "Toutes les boules !", "hole": "Ouille, le trou !", "bin": "Les poubelles !"}[o["kind"]], self.BIKE_X + 40, self.y - 50, (255, 160, 120), 55)
                self.spray(self.BIKE_X + 12, self.y - 8, (200, 190, 170), 14)
                self.talk = 0  # le choc coupe la parole au singe
                if o["kind"] == "kiki":
                    for c in ((240, 70, 70), (70, 150, 240), (250, 210, 60), (90, 200, 110)):
                        self.spray(self.BIKE_X + 16, self.y - 26, c, 7, 3.2)
                if o["kind"] in ("kiki", "bin"):
                    o["fly"] = 1
                if self.hearts <= 0:
                    self.over = 120
                    g.audio.play("die")
        self.talk = max(0, self.talk - 1)
        for o in self.things:
            if o.get("fly"):
                o["fly"] += 1
            if o["kind"] == "kiki" and not o.get("said") and not self.talk and not self.inv and o["x"] - self.dist < W - self.BIKE_X - 10:
                o["said"] = True
                self.monkey, self.talk = o, 170
        self.things = [o for o in self.things if not o.get("done") and o["x"] - self.dist > -160 and o.get("fly", 0) < 50]
        if self.t >= self.LIMIT and not self.over:
            self.over = 140
            self.pop("Trop tard, le match a commencé...", 192, 100, (255, 140, 120), 130)
            g.audio.play("die")
        elif self.dist >= self.LENGTH - 130 and not self.over:
            self.arrive = 1
            g.audio.play("clear")
        return None

    def dy(self, x):
        """La pente : ce qui est a droite est plus bas."""
        return (int(x) - W // 2) // 8

    def draw(self, surf):
        g = self.g
        D = int(self.dist)  # tout le decor avance du meme nombre entier de pixels
        sh = random.randint(-2, 2) if self.shake else 0
        surf.blit(g.art.sky, (0, 0))
        for (layer, _f), sp, dy in zip(g.art.layers[:2], (0.06, 0.25), (-22, -10)):  # au loin : les terrils et les usines
            x = -int(D * sp) % 640
            surf.blit(layer, (x - 640, dy))
            surf.blit(layer, (x, dy))
        x = -(D % SLOPE_W)
        while x < W:  # les maisons
            surf.blit(self.street, (x, R_TOP - 5 - 100 + self.dy(x) + sh))
            x += SLOPE_W
        hall = self.LENGTH + 130 - D + self.BIKE_X
        if hall < W + 110:
            y = R_TOP - 4 + self.dy(hall)
            surf.fill((120, 116, 112), (hall - 92, y, 184, 16))
            draw_sport_hall(surf, hall, y, self.t, g.font_s, g.font_t)

        def band(y0, y1, col):
            """Une bande de route qui descend, marche par marche (un pixel tous les huit)."""
            for bx in range(-(D % 8), W, 8):
                surf.fill(col, (bx, y0 + self.dy(bx) + sh, 8, y1 - y0))
        band(R_TOP - 5, R_TOP, (164, 158, 144))
        band(R_TOP, R_BOT, (92, 92, 98))
        band(R_TOP + 1, R_TOP + 2, (215, 212, 200))
        band(R_BOT, R_BOT + 60, (118, 140, 76))
        band(R_BOT - 2, R_BOT - 1, (215, 212, 200))
        for q in range(26):  # le grain du bitume
            x = (q * 71 - D) % (W + 40) - 20
            surf.fill((80, 80, 86) if q % 3 else (106, 106, 112), (x, R_TOP + 5 + (q * 29) % 68 + self.dy(x) + sh, 5 + q % 7, 1))
        for x in range(-(D % 40), W + 40, 40):  # la ligne blanche
            for q in range(0, 20, 4):
                surf.fill((228, 224, 205), (x + q, (R_TOP + R_BOT) // 2 + self.dy(x + q) + sh, 4, 2))
        for mark in range(1, 4):
            x = int(self.LENGTH * (1 - mark * 0.26)) - D + self.BIKE_X
            if -60 < x < W + 60:
                y = self.dy(x)
                surf.fill((110, 112, 120), (x - 1, 96 + y, 3, 36))
                lab = g.font_s.render("Mini-foot ! %d km" % mark, False, (250, 250, 250))
                r = lab.get_rect(center=(x, 92 + y)).inflate(10, 6)
                pygame.draw.rect(surf, (30, 80, 170), r, border_radius=3)
                pygame.draw.rect(surf, (245, 245, 245), r, 1, border_radius=3)
                surf.blit(lab, lab.get_rect(center=r.center))
        done = False
        for o in sorted(self.things, key=lambda o: (o["lane"], -o["x"])):
            x = int(o["x"]) - D + self.BIKE_X
            if not -40 < x < W + 40:
                continue
            if not done and o["kind"] != "hole" and R_SLOTS[o["lane"]] > self.y:
                self.draw_bike(surf)
                done = True
            y = R_SLOTS[o["lane"]] + self.dy(x)
            if o["kind"] == "hole":
                pygame.draw.ellipse(surf, (126, 124, 124), (x - 18, y - 7, 36, 14))
                pygame.draw.ellipse(surf, (30, 28, 32), (x - 16, y - 6, 32, 12))
                pygame.draw.ellipse(surf, (56, 52, 54), (x - 12, y - 1, 24, 6))
            elif o["kind"] == "beer":
                pygame.draw.ellipse(surf, (66, 66, 72), (x - 5, y - 1, 10, 4))
                surf.blit(g.art.beer, (x - 5, y - 12 + int(math.sin(self.t * 0.12 + o["x"]) * 2)))
            else:
                f = o.get("fly", 0)
                x, y = x + f * 5, y - int(f * 4 - f * f * 0.1)
                if o["kind"] == "drunk":  # deux supporters qui cuvent, cote a cote
                    surf.blit(self.drunks[1], (x - 40, y - 28))
                    surf.blit(self.drunks[0], (x - 14, y - 16))
                    z = (self.t // 14 + int(o["x"])) % 4
                    for q in range(z):
                        g.text(surf, "z", g.font_s, x + 28 + q * 5, y - 24 - q * 7, (230, 240, 255))
                elif o["kind"] == "kiki":
                    img = self.machine if not f else pygame.transform.rotate(self.machine, -90 * (f // 5 % 4))
                    surf.blit(img, img.get_rect(midbottom=(x, y + 3)))
                else:
                    pygame.draw.rect(surf, (24, 26, 28), (x - 10, y - 25, 20, 25), border_radius=3)
                    pygame.draw.rect(surf, (60, 130, 70), (x - 9, y - 21, 18, 20), border_radius=2)
                    surf.fill((90, 165, 95), (x - 11, y - 24, 22, 5))
                    surf.fill((44, 100, 54), (x - 5, y - 16, 2, 12))
                    surf.fill((44, 100, 54), (x + 3, y - 16, 2, 12))
        if not done:
            self.draw_bike(surf)
        if self.talk and not self.over and not self.arrive:  # le singe parle, meme quand on l'a depasse
            x = int(self.monkey["x"]) - D + self.BIKE_X
            tx = clamp(x, 14, W - 14)
            y = max(100, R_SLOTS[self.monkey["lane"]] - 52 + self.dy(tx))
            draw_bubble(surf, g.font_s, ["Dans la noix de coco,", "il y a un cadeau pour toi !"], tx + 20, y - 7, tx, y)
        surf.fill((18, 18, 24), (0, 0, W, 21))
        self.draw_hud(surf)
        pygame.draw.rect(surf, (60, 60, 72), (146, 8, 62, 6))
        pygame.draw.rect(surf, (250, 190, 60), (147, 9, int(60 * min(1, self.dist / self.LENGTH)), 4))
        left = max(0, (self.LIMIT - self.t) // 60)
        g.text(surf, "Coup d'envoi : %d s" % left, g.font_s, 218, 6, (255, 110, 90) if left < 15 and (self.t // 10) % 2 else (255, 235, 120))
        km = "%d km/h" % int(self.speed * 11)
        g.text(surf, km, g.font_s, W - 4 - g.font_s.size(km)[0], 6, (255, 255, 255))
        if not self.arrive and not self.over:  # le mot a taper
            box = pygame.Rect(W // 2 - 59, 25, 118, 34)
            pygame.draw.rect(surf, (20, 22, 34), box, border_radius=5)
            pygame.draw.rect(surf, (255, 90, 80) if self.bad else (255, 214, 80), box, 2, border_radius=5)
            for i, ch in enumerate(self.WORD):
                r = pygame.Rect(W // 2 - 53 + i * 27, 30, 24, 24)
                on = i == self.idx
                pygame.draw.rect(surf, (90, 200, 110) if i < self.idx else (255, 235, 130) if on else (70, 74, 96), r, border_radius=4)
                g_img = g.font_m.render(ch, False, (20, 24, 30) if i < self.idx or on else (200, 205, 220))
                surf.blit(g_img, g_img.get_rect(center=(r.centerx, r.centery + 1)))
            if self.t < 420 and not self.talk:
                g.text(surf, "Tape FOOT, encore et encore !", g.font_s, W // 2, 68, (255, 255, 255), center=True)
        self.draw_fx(surf)
        if self.over:
            g.text(surf, "Carton rouge !", g.font_b, W // 2, 70, (255, 110, 100), center=True)

    def draw_bike(self, surf):
        if self.inv and (self.inv // 5) % 2 and not self.over:
            return
        g = self.g
        y = int(self.y) + self.dy(self.BIKE_X)
        pygame.draw.ellipse(surf, (62, 62, 68), (self.BIKE_X - 15, y - 3, 32, 6))
        if self.over:  # par terre, avec son velo
            s = pygame.Surface((48, 48), pygame.SRCALPHA)
            draw_mullet(s, 18, 20, -1, self.t, 0.4)
            draw_rider_on_bike(s, 12, 31, self.wheel, g.art.torso)
            s = pygame.transform.rotate(s, 90)
            surf.blit(s, s.get_rect(midbottom=(self.BIKE_X, y + 13)))
            return
        # le velo suit la pente (roue avant plus basse) ; le heros, lui, garde exactement son dessin habituel
        bx, by = self.BIKE_X - 12, y - 14
        bike = pygame.Surface((24, 18), pygame.SRCALPHA)
        draw_bike(bike, 0, 0, self.wheel)
        for x0, w, d in ((0, 11, -1), (11, 3, 0), (14, 10, 1)):
            surf.blit(bike, (bx + x0, by + d), (x0, 0, w, 18))
        surf.blit(g.art.torso, (bx + 4, by - 16))
        draw_pedal_legs(surf, (bx + 12, by + 1), (bx + 11, by + 10), self.wheel * 0.9)
        draw_mullet(surf, bx + 6, by - 11, -1, self.t, min(2.5, 0.6 + self.speed * 0.4))

    def bot(self, inp):
        if self.t % 9 == 0:
            inp.typed.append("foot"[self.idx])
        cost = []
        for L in range(4):
            c = abs(L - self.lane) * 0.3
            for o in self.things:
                d = o["x"] - self.dist
                if o["kind"] != "beer" and -20 < d < 300 and not o.get("fly"):
                    if o["lane"] == L:
                        c += 6
                    elif d < 40 + 30 * abs(L - self.lane) and min(L, self.lane) < o["lane"] < max(L, self.lane):
                        c += 6
                elif o["kind"] == "beer" and 0 < d < 160 and o["lane"] == L:
                    c -= 0.4
            cost.append(c)
        best = cost.index(min(cost))
        if abs(self.y - R_SLOTS[self.lane]) < 3:
            inp.up_pressed, inp.down_pressed = best < self.lane, best > self.lane


# ================================================================== NIVEAU 19 : LE MINI-FOOT EN SALLE
F_LEN, F_WID = 600, 128          # le terrain, en unites du jeu
F_X0, F_Y0 = 24, 70              # ou commence le terrain a l'ecran
F_GOAL = 23                      # demi-largeur du but
F_FORM = [(0.03, 0.5), (0.24, 0.5), (0.42, 0.16), (0.42, 0.84), (0.62, 0.5)]  # gardien, defenseur, ailiers, pivot


def make_futsal_player(team, look, frame, keeper):
    """Un joueur de profil, tourne vers la droite (20x30). team 0 : nous (rayures), 1 : la police."""
    s = pygame.Surface((22, 32), pygame.SRCALPHA)
    k = (26, 22, 26)
    skin = [SKIN, (150, 100, 70), (222, 170, 130)][look % 3]
    short = (30, 30, 36) if team == 0 else (240, 240, 245)
    sock = (240, 240, 240) if team == 0 else (40, 70, 160)
    step = [0, 5, 0, -5][frame]
    for q, d in ((0, -step), (1, step)):
        foot = (11 + d, 29 - (2 if d < 0 else 0))
        pygame.draw.line(s, k, (10 + q, 20), foot, 5)
        pygame.draw.line(s, skin, (10 + q, 20), foot, 3)
        pygame.draw.line(s, sock, (10 + q + d * 0.6, 25), foot, 3)
        s.fill(k, (foot[0] - 2, foot[1], 6, 2))
    s.fill(k, (5, 9, 12, 12))
    if keeper:
        s.fill((250, 200, 50) if team == 0 else (90, 210, 120), (6, 10, 10, 8))
    elif team == 0:  # la rayure zebree
        s.fill((245, 245, 245), (6, 10, 10, 8))
        for q in (7, 10, 13):
            s.fill((24, 24, 28), (q, 10, 2, 8))
    else:
        s.fill((44, 84, 190), (6, 10, 10, 8))
        s.fill((250, 214, 70), (12, 11, 2, 2))
    s.fill(short, (6, 18, 10, 4))
    pygame.draw.line(s, skin, (8, 12), (8 - step * 0.8, 18), 3)
    pygame.draw.circle(s, k, (12, 6), 6)
    pygame.draw.circle(s, skin, (12, 6), 5)
    if look == 9:  # le heros : la nuque longue et la moustache
        s.fill(HAIR, (7, 1, 9, 3))
        pygame.draw.polygon(s, HAIR, [(7, 2), (9, 6), (6, 13), (2, 14), (4, 8)])
        s.fill(HAIR_DK, (13, 8, 5, 2))
    elif team == 1 and not keeper:  # la casquette de policier
        s.fill((26, 40, 90), (6, 0, 11, 4))
        s.fill(k, (14, 3, 6, 2))
    else:
        s.fill([(60, 40, 30), (30, 26, 28), (200, 160, 80)][look % 3], (7, 1, 9, 3))
    s.fill(k, (14, 5, 2, 2))
    return s


class FutsalStage(StageBase):
    name = "Niveau 19 - Le mini-foot en salle"
    tips = ["Match contre l'équipe de la police ! Gagne-le.", "Flèches : courir    ESPACE : passe    X : tir (ou tacle)",
            "Tacler le gardien : CARTON ROUGE, et un joueur en moins !",
            "Égalité à la fin : but en or !"]
    TIME = 100 * 60

    def __init__(self, game):
        super().__init__(game)
        self.rnd = random.Random()
        self.score = [0, 0]
        self.left = self.TIME
        self.gold = False
        self.end = 0
        self.goal_t = 0
        self.scorer = 0
        self.flash = ""
        self.red, self.red_t = None, 0  # le joueur expulse qui quitte le terrain
        self.reds = 0
        self.sprites = {}
        self.players = []
        for team in (0, 1):
            for i in range(5):
                self.players.append({"team": team, "i": i, "look": 9 if team == 0 and i == 4 else i, "x": 0.0, "y": 0.0, "face": 1 - 2 * team,
                                     "run": 0.0, "stun": 0, "slide": 0, "cool": 0, "dx": 1.0 - 2 * team, "dy": 0.0, "sx": 0.0, "sy": 0.0, "moved": False, "out": False})
        self.crowd = [(x, self.rnd.randrange(4), self.rnd.randrange(60)) for x in range(-10, F_LEN + 60, 11)]
        self.kickoff(0)
        self.cam = self.cam_goal()

    # ------------------------------------------ mise en place
    def home(self, p, bx=0.5):
        """La place d'un joueur, qui suit le ballon."""
        fx, fy = F_FORM[p["i"]]
        if p["i"]:
            fx = clamp(fx + ((bx if p["team"] == 0 else 1 - bx) - 0.5) * 0.62, 0.1, 0.9)
        return (fx if p["team"] == 0 else 1 - fx) * F_LEN, fy * F_WID

    def kickoff(self, team):
        for p in self.players:
            hx, hy = self.home(p)
            if p is self.mates(p["team"])[-1]:
                hx = F_LEN / 2 + (-9 if p["team"] == 0 else 9) * (1 if p["team"] == team else 4)
            elif p["i"]:
                hx = min(hx, F_LEN / 2 - 40) if p["team"] == 0 else max(hx, F_LEN / 2 + 40)
            p.update(x=hx, y=hy, stun=0, slide=0, cool=0, face=1 - 2 * p["team"], dx=1.0 - 2 * p["team"], dy=0.0)
        self.b = {"x": F_LEN / 2.0, "y": F_WID / 2.0, "z": 0.0, "vx": 0.0, "vy": 0.0, "vz": 0.0}
        self.owner = self.mates(team)[-1]
        self.me = self.mates(0)[-1]
        self.target = None
        self.count = 80
        self.hold = 0

    def mates(self, team):
        return [p for p in self.players[5 * team:5 * team + 5] if not p["out"]]

    def on_field(self):
        return [p for p in self.players if not p["out"]]

    def red_card(self, p):
        """Tacler le gardien : carton rouge direct, il ne rejouera plus du match."""
        self.red, self.red_t = p, 170
        self.foul = (p["x"], p["y"])
        self.reds += 1
        p["slide"] = p["stun"] = 0
        k = self.players[5]
        self.owner, self.hold, self.target = k, 0, None
        k["cool"], k["stun"] = 60, 0
        self.b.update(x=k["x"], y=k["y"], z=0.0, vx=0.0, vy=0.0, vz=0.0)
        self.g.audio.play("bell")
        self.g.audio.play("wrong")

    def cam_goal(self):
        return clamp(self.b["x"] + F_X0 - W / 2, 0, F_LEN + 2 * F_X0 - W)

    # ------------------------------------------ gestes
    def kick(self, p, vx, vy, vz):
        b = self.b
        self.owner = None
        self.hold = 0
        p["cool"] = 16
        b["vx"], b["vy"], b["vz"] = vx, vy, vz
        self.g.audio.play("jump" if vz > 1 else "key")

    def pass_ball(self, p, dx=None, dy=None):
        best, bs = None, -9e9
        d0x, d0y = (p["dx"], p["dy"]) if dx is None else (dx, dy)
        for q in self.mates(p["team"]):
            if q is p or q["i"] == 0:
                continue
            ex, ey = q["x"] - p["x"], q["y"] - p["y"]
            d = max(1.0, math.hypot(ex, ey))
            v = (ex * d0x + ey * d0y) / d * 1.6 - abs(d - 90) / 160.0
            for o in self.mates(1 - p["team"]):  # un adversaire sur le chemin ?
                k = clamp(((o["x"] - p["x"]) * ex + (o["y"] - p["y"]) * ey) / (d * d), 0, 1)
                if 0.1 < k and math.hypot(p["x"] + ex * k - o["x"], p["y"] + ey * k - o["y"]) < 13:
                    v -= 0.6
            if v > bs:
                best, bs = q, v
        if best is None:  # plus personne a qui la donner
            self.shoot(p, 0)
            return
        lead = 10 * (1 - 2 * p["team"])
        ex, ey = best["x"] + lead - self.b["x"], best["y"] - self.b["y"]
        d = max(1.0, math.hypot(ex, ey))
        v = min(6.4, 1.7 + d / 50.0)
        self.kick(p, ex / d * v, ey / d * v, 0.4)
        self.target = best
        if p["team"] == 0:
            self.me = best

    def shoot(self, p, aim):
        """aim : -1 en haut du but, 0 au milieu, 1 en bas."""
        team = p["team"]
        gx = F_LEN if team == 0 else 0
        wild = 5 if team == 0 else 13
        gy = F_WID / 2 + aim * (F_GOAL - 7) + self.rnd.uniform(-wild, wild)
        ex, ey = gx - self.b["x"], gy - self.b["y"]
        d = max(1.0, math.hypot(ex, ey))
        v = 6.6 if p["team"] == 0 else 5.7
        self.target = None
        self.kick(p, ex / d * v, ey / d * v, 1.2 + min(1.0, d / 200.0))
        self.g.audio.play("swing")

    def run_to(self, p, x, y, sp):
        dx, dy = x - p["x"], y - p["y"]
        d = math.hypot(dx, dy)
        if d > 2:
            self.move(p, dx / d, dy / d, min(sp, d))

    def move(self, p, dx, dy, sp):
        p["x"] = clamp(p["x"] + dx * sp, 3, F_LEN - 3)
        p["y"] = clamp(p["y"] + dy * sp, 2, F_WID - 2)
        p["dx"], p["dy"] = dx, dy
        p["run"] += sp * 0.13
        p["moved"] = True
        if abs(dx) > 0.25:
            p["face"] = 1 if dx > 0 else -1

    def near(self, team, x, y, keeper=False):
        return min((q for q in self.mates(team) if keeper or q["i"]), key=lambda q: math.hypot(q["x"] - x, q["y"] - y) + (60 if q["stun"] else 0))

    # ------------------------------------------ le jeu
    def update(self, inp):
        g = self.g
        self.tick()
        self.cam += (self.cam_goal() - self.cam) * 0.09
        for p in self.players:
            p["moved"] = False
        if self.end:
            self.end += 1
            win = self.score[0] > self.score[1]
            if win and self.end % 24 == 0:
                self.spray(random.randint(40, W - 40), 60, random.choice([(255, 90, 90), (255, 220, 90), (120, 210, 255)]), 16, 3)
            if self.end > 200:
                return "clear" if win else "dead"
            return None
        if self.goal_t:
            self.goal_t -= 1
            if self.goal_t == 0:
                if self.gold:
                    self.finish()
                else:
                    self.kickoff(1 - self.scorer)
            return None
        if self.red_t:  # le jeu s'arrete : l'expulse sort par le bas
            self.red_t -= 1
            p = self.red
            if self.red_t < 110:
                p["y"] += 1.6
                p["run"] += 0.2
                p["moved"] = True
            if self.red_t == 0:
                p["out"] = True
                self.red = None
                if len(self.mates(0)) < 2:  # il ne reste que notre gardien
                    self.finish(True)
                    return None
                self.me = self.near(0, self.b["x"], self.b["y"])
            return None
        if self.count:
            self.count -= 1
            if self.count == 0:
                g.audio.play("go")
            return None
        self.left -= 1
        if self.left <= 0 and not self.gold:
            if self.score[0] != self.score[1]:
                self.finish()
                return None
            self.gold = True
            self.pop("BUT EN OR !", 192, 110, (255, 225, 80), 90)
            g.audio.play("bell")
        for p in self.players:
            p["cool"] = max(0, p["cool"] - 1)
            p["stun"] = max(0, p["stun"] - 1)
        self.play_me(inp)
        if self.red_t:
            return None
        for p in self.on_field():
            if p is not self.me and not p["stun"]:
                self.play_ai(p)
        self.play_ball()
        self.fight()
        return None

    def finish(self, forfait=False):
        self.end = 1
        if forfait:
            self.score[1] = max(self.score[1], self.score[0] + 1)
        win = self.score[0] > self.score[1]
        self.g.audio.play("bell")
        self.g.audio.play("crowd" if win else "die")
        if win:
            self.g.add_beer(5)

    def play_me(self, inp):
        b, me = self.b, self.me
        if self.owner and self.owner["team"] == 0 and self.owner["i"]:
            me = self.me = self.owner
        elif self.target is None or self.target["team"] == 1:  # on dirige le joueur le plus proche du ballon
            q = self.near(0, b["x"] + b["vx"] * 8, b["y"] + b["vy"] * 8)
            dist = lambda p: math.hypot(p["x"] - b["x"], p["y"] - b["y"])
            if (inp.space_pressed or dist(q) + 26 < dist(me)) and not me["slide"]:
                me = self.me = q
        if me["stun"]:
            return
        if me["slide"]:
            me["slide"] -= 1
            self.move(me, me["sx"], me["sy"], 3.0)
            k = self.players[5]
            if math.hypot(k["x"] - me["x"], k["y"] - me["y"]) < 11:
                self.red_card(me)
                return
            if me["slide"] == 0 and self.owner is not me:
                me["stun"] = 14
            return
        dx, dy = int(bool(inp.right)) - int(bool(inp.left)), int(bool(inp.down)) - int(bool(inp.up))
        if dx or dy:
            d = math.hypot(dx, dy)
            self.move(me, dx / d, dy / d, 1.62 if self.owner is me else 1.8)
        elif self.target is me and self.owner is None:  # il va tout seul vers la passe
            self.run_to(me, b["x"] + b["vx"] * 5, b["y"] + b["vy"] * 5, 1.7)
        if self.owner is me:
            if inp.space_pressed:
                self.pass_ball(me, *((dx, dy) if dx or dy else (None, None)))
            elif inp.attack_pressed:
                self.shoot(me, dy)
        elif inp.attack_pressed and self.owner is not None and self.owner["team"] == 1:
            ex, ey = b["x"] - me["x"], b["y"] - me["y"]
            d = max(1.0, math.hypot(ex, ey))
            me.update(slide=13, sx=ex / d, sy=ey / d)
            self.g.audio.play("swing")

    def play_ai(self, p):
        b = self.b
        team, side = p["team"], 1 - 2 * p["team"]
        sp = 1.4 if team == 0 else 1.16 + 0.07 * clamp(self.score[0] - self.score[1], -1, 4)
        if p["i"] == 0:  # les gardiens
            if self.owner is p:
                self.hold += 1
                if self.hold > 45:
                    self.pass_ball(p, side, self.rnd.uniform(-0.7, 0.7))
                return
            gx = 10 if team == 0 else F_LEN - 10
            close = math.hypot(b["x"] - gx, b["y"] - F_WID / 2) < 46 and self.owner is None and math.hypot(b["vx"], b["vy"]) < 3
            if close:
                self.run_to(p, b["x"], b["y"], 1.5)
            else:
                self.run_to(p, gx, clamp(b["y"], F_WID / 2 - F_GOAL + 3, F_WID / 2 + F_GOAL - 3), 1.25 if team == 1 else 1.3)
                p["face"] = side
            return
        if self.owner is p:  # seule la police passe par ici
            goal = abs((F_LEN if team == 0 else 0) - p["x"])
            foe = self.near(1 - team, p["x"], p["y"])
            press = math.hypot(foe["x"] - p["x"], foe["y"] - p["y"])
            self.hold += 1
            if goal < 105 and self.rnd.random() < (0.01 if goal > 60 else 0.04):
                self.shoot(p, self.rnd.choice([-1, 0, 1]))
            elif press < 26 and self.hold > 25 and self.rnd.random() < 0.05:
                self.pass_ball(p, side, self.rnd.uniform(-0.6, 0.6))
            else:
                away = 0.0 if press > 40 else (0.8 if p["y"] > foe["y"] else -0.8)
                ty = (F_WID / 2 - p["y"]) / 60.0 + away
                d = math.hypot(1, ty)
                self.move(p, side / d, ty / d, sp * 0.94)
            return
        mine = self.owner is not None and self.owner["team"] == team
        first = self.near(team, b["x"], b["y"])
        second = None if team else min((q for q in self.mates(0)[1:] if q is not self.me and not q["stun"]), key=lambda q: math.hypot(q["x"] - b["x"], q["y"] - b["y"]), default=None)
        if self.target is p and self.owner is None:
            self.run_to(p, b["x"] + b["vx"] * 6, b["y"] + b["vy"] * 6, sp + 0.2)
        elif not mine and (p is first and team == 1 or team == 0 and p is second and b["x"] < F_LEN * 0.55):
            self.run_to(p, b["x"] + b["vx"] * 4, b["y"] + b["vy"] * 4, sp)
        else:
            hx, hy = self.home(p, b["x"] / F_LEN)
            if mine:  # on se demarque
                hx += side * 30
                hy += math.sin(self.t * 0.02 + p["i"] * 2) * 16
            else:
                hy += (b["y"] - hy) * 0.35
            self.run_to(p, clamp(hx, 20, F_LEN - 20), clamp(hy, 6, F_WID - 6), sp * 0.92)

    def play_ball(self):
        b, g = self.b, self.g
        if self.owner:
            p = self.owner
            tx, ty = p["x"] + p["dx"] * 8, p["y"] + p["dy"] * 5 + 1
            if p["i"] == 0:
                b["z"] = 9.0
                tx = p["x"] + p["face"] * 5
            else:
                b["z"] = 0.0
            b["x"] += (clamp(tx, 2, F_LEN - 2) - b["x"]) * 0.5
            b["y"] += (clamp(ty, 2, F_WID - 2) - b["y"]) * 0.5
            b["vx"] = b["vy"] = b["vz"] = 0.0
            return
        b["x"] += b["vx"]
        b["y"] += b["vy"]
        b["z"] += b["vz"]
        b["vz"] -= 0.13
        if b["z"] <= 0:
            b["z"] = 0.0
            b["vz"] = -b["vz"] * 0.5 if b["vz"] < -0.5 else 0.0
        fr = 0.98 if b["z"] == 0 else 0.994
        b["vx"] *= fr
        b["vy"] *= fr
        if b["y"] < 2 or b["y"] > F_WID - 2:
            b["y"] = clamp(b["y"], 2, F_WID - 2)
            b["vy"] *= -0.8
        speed = math.hypot(b["vx"], b["vy"])
        for team in (0, 1):  # les arrets du gardien
            k = self.players[5 * team]
            if not k["cool"] and not k["stun"] and abs(k["x"] - b["x"]) < 7 and abs(k["y"] - b["y"]) < 10 and b["z"] < 26:
                if speed < 3.4 or self.rnd.random() < ((0.5 + 0.09 * clamp(self.score[0] - self.score[1], -1, 4)) if team == 1 else 0.72):
                    self.owner, self.hold, self.target = k, 0, None
                    if speed > 4:
                        self.pop("Arrêt !", k["x"] + F_X0 - self.cam, 90, (180, 230, 255), 40)
                else:
                    b["vx"] *= -0.45
                    b["vy"] = self.rnd.choice([-1, 1]) * 2.2
                    self.pop("Repoussé !", k["x"] + F_X0 - self.cam, 90, (220, 230, 255), 40)
                k["cool"] = 30
                g.audio.play("hit")
                return
        if b["x"] < 0 or b["x"] > F_LEN:
            if abs(b["y"] - F_WID / 2) < F_GOAL and b["z"] < 27:
                self.scorer = 1 if b["x"] < 0 else 0
                self.score[self.scorer] += 1
                self.goal_t = 130
                self.target = None
                g.audio.play("crowd" if self.scorer == 0 else "wrong")
                self.flash = self.rnd.choice(["GOOOAL !", "BUUUT !", "DANS LE FILET !"]) if self.scorer == 0 else "But de la police..."
                if self.scorer == 0:
                    for q in range(3):
                        self.spray(120 + q * 70, 80, [(255, 220, 90), (255, 90, 90), (250, 250, 250)][q], 20, 3.4)
                return
            b["x"] = clamp(b["x"], 0, F_LEN)
            b["vx"] *= -0.75
            g.audio.play("block")
        for p in sorted(self.on_field(), key=lambda q: math.hypot(q["x"] - b["x"], q["y"] - b["y"])):
            d = math.hypot(p["x"] - b["x"], p["y"] - b["y"])
            if d > 9:
                break
            if p["cool"] or p["stun"] or p["i"] == 0 or b["z"] > 14:
                continue
            if speed > 4.4 and p is not self.target and self.rnd.random() > 0.16:
                continue
            self.owner, self.hold, self.target = p, 0, None
            break

    def fight(self):
        """Le duel pour le ballon."""
        p = self.owner
        if not p or p["i"] == 0 or p["cool"]:
            return
        for q in self.mates(1 - p["team"]):
            if q["stun"] or q["i"] == 0 or q["cool"]:
                continue
            if math.hypot(q["x"] - self.b["x"], q["y"] - self.b["y"]) < (13 if q["slide"] else 9):
                if q["slide"]:
                    chance = 0.5
                elif q is self.me:
                    chance = 0.07
                else:
                    chance = 0.028 if q["team"] == 1 else 0.02
                if self.rnd.random() < chance:
                    p["stun"], p["cool"] = 26, 34
                    q["slide"] = 0
                    q["cool"] = 8
                    self.owner, self.hold, self.target = q, 0, None
                    self.g.audio.play("stomp")
                    return

    # ------------------------------------------ dessin
    def sprite(self, p):
        f = int(p["run"]) % 4 if p["moved"] else 0
        key = (p["team"], p["look"], f, p["i"] == 0, p["face"])
        if key not in self.sprites:
            s = make_futsal_player(p["team"], p["look"], f, p["i"] == 0)
            self.sprites[key] = s if p["face"] > 0 else pygame.transform.flip(s, True, False)
        return self.sprites[key]

    def draw_goal(self, surf, right):
        """Le but en salle, rouge et blanc, avec son filet."""
        x = int((F_LEN if right else 0) + F_X0 - self.cam)
        if not -40 < x < W + 40:
            return
        s = 1 if right else -1
        y1, y2 = F_Y0 + F_WID // 2 - F_GOAL, F_Y0 + F_WID // 2 + F_GOAL
        for q in range(0, 19, 4):
            pygame.draw.line(surf, (206, 212, 222), (x + s * q, y1 - 24 + q // 3), (x + s * q, y2 - 24 + q // 3))
        for y in range(y1 - 24, y2 - 20, 5):
            pygame.draw.line(surf, (206, 212, 222), (x, y), (x + s * 18, y + 5))
        for y in range(y2 - 24, y2, 5):
            pygame.draw.line(surf, (206, 212, 222), (x, y), (x + s * 18, y + 1))
        for (ax, ay), (bx, by) in (((x, y1), (x, y1 - 24)), ((x, y1 - 24), (x, y2 - 24)), ((x, y2 - 24), (x, y2))):
            pygame.draw.line(surf, (24, 22, 26), (ax - 1, ay), (bx - 1, by), 5)
            pygame.draw.line(surf, (246, 246, 246), (ax, ay), (bx, by), 3)
            n = max(abs(by - ay), abs(bx - ax)) // 6
            for q in range(1, n, 2):
                surf.fill((224, 44, 46), (ax - 1, min(ay, by) + q * 6, 3, 5))

    def draw(self, surf):
        g = self.g
        cam = int(self.cam)
        surf.fill((44, 48, 66))
        for r in range(3):  # les gradins et leur public
            y = 24 + r * 12
            surf.fill((70 + r * 10, 74 + r * 10, 96 + r * 10), (0, y + 8, W, 5))
            for x, c, ph in self.crowd:
                sx = x + r * 5 - int(cam * (0.82 + r * 0.05))
                if -8 < sx < W + 8:
                    j = int(abs(math.sin((self.t + ph + r * 9) * (0.3 if self.goal_t and self.scorer == 0 or self.end else 0.07))) * 3)
                    surf.fill([(240, 240, 240), (40, 40, 48), (214, 60, 56), (250, 204, 70)][(c + r) % 4], (sx - 3, y + 3 - j, 7, 6))
                    pygame.draw.circle(surf, [SKIN, (150, 100, 70), (222, 170, 130)][(c + r) % 3], (sx, y - j), 3)
        ox = F_X0 - cam
        surf.fill((236, 236, 230), (0, F_Y0 - 11, W, 11))  # la balustrade
        ads = ["FRITERIE ROBERT", "BRIQUES DE GILLY", "GARAGE DU MULET", "POISSONS DU MARCHÉ", "CAFÉ DE LA SAMBRE"]
        for i in range(6):
            lab = g.font_t.render(ads[i % 5], False, [(200, 40, 44), (36, 70, 150), (30, 120, 70)][i % 3])
            surf.blit(lab, (ox + 10 + i * 112, F_Y0 - 9))
        surf.fill((24, 24, 30), (0, F_Y0 - 1, W, 1))
        surf.fill((120, 140, 150), (0, F_Y0, W, H))
        field = pygame.Rect(ox, F_Y0, F_LEN, F_WID)
        surf.fill((206, 154, 92), field)
        for y in range(0, F_WID, 8):  # le parquet
            surf.fill((196, 143, 82), (ox, F_Y0 + y, F_LEN, 1))
            for x in range((y // 8 * 37) % 60, F_LEN, 60):
                surf.fill((188, 134, 76), (ox + x, F_Y0 + y, 1, 8))
        white = (250, 246, 232)
        pygame.draw.rect(surf, white, field, 2)
        cy = F_Y0 + F_WID // 2
        surf.fill(white, (ox + F_LEN // 2 - 1, F_Y0, 2, F_WID))
        pygame.draw.ellipse(surf, white, (ox + F_LEN // 2 - 40, cy - 28, 80, 56), 2)
        for x, a, b2 in ((0, -math.pi / 2, math.pi / 2), (F_LEN, math.pi / 2, math.pi * 1.5)):
            pygame.draw.arc(surf, white, (ox + x - 84, cy - 48, 168, 96), a, b2, 2)
            surf.fill(white, (ox + (62 if x == 0 else x - 64), cy - 1, 3, 3))
        self.draw_goal(surf, False)
        self.draw_goal(surf, True)
        b = self.b
        items = [(p["y"], 0, p) for p in self.on_field()] + [(b["y"] + 0.5, 1, None)]
        for _y, kind, p in sorted(items, key=lambda i: (i[0], i[1])):
            if kind:
                x, y = int(b["x"] + ox), int(b["y"] + F_Y0)
                pygame.draw.ellipse(surf, (150, 106, 62), (x - 4, y - 2, 8, 4))
                y -= 3 + int(b["z"])
                pygame.draw.circle(surf, (24, 22, 26), (x, y), 4)
                pygame.draw.circle(surf, (250, 250, 250), (x, y), 3)
                a = b["x"] * 0.2
                surf.fill((30, 30, 36), (x + int(math.cos(a) * 1.6), y + int(math.sin(a) * 1.6), 2, 2))
                continue
            x, y = int(p["x"] + ox), int(p["y"] + F_Y0)
            if not -20 < x < W + 20:
                continue
            pygame.draw.ellipse(surf, (160, 114, 66), (x - 8, y - 3, 16, 6))
            if p is self.me:
                pygame.draw.ellipse(surf, (255, 240, 90), (x - 10, y - 5, 20, 9), 2)
            img = self.sprite(p)
            if p["slide"] or p["stun"] > 6:
                img = pygame.transform.rotate(img, 70 * p["face"])
                surf.blit(img, img.get_rect(midbottom=(x, y + 3)))
            else:
                j = int(abs(math.sin(self.t * 0.25 + p["i"])) * 7) if (self.end and (self.score[0] > self.score[1]) == (p["team"] == 0)) or (self.goal_t and self.scorer == p["team"]) else 0
                surf.blit(img, img.get_rect(midbottom=(x, y + 2 - j)))
            if p is self.me:
                pygame.draw.polygon(surf, (24, 22, 26), [(x - 6, y - 41), (x + 6, y - 41), (x, y - 33)])
                pygame.draw.polygon(surf, (255, 240, 90), [(x - 4, y - 40), (x + 4, y - 40), (x, y - 35)])
        # le tableau d'affichage
        surf.fill((18, 18, 24), (0, 0, W, 20))
        self.draw_hud(surf, hearts=False)
        g.text(surf, "VIES %d" % g.lives, g.font_s, 50, 6, (255, 255, 255))
        for x, w, col, lab in ((104, 62, (240, 240, 240), "MULETS"), (218, 62, (44, 84, 190), "POLICE")):
            surf.fill(col, (x, 3, w, 14))
            img = g.font_s.render(lab, False, (20, 20, 26) if x == 104 else (255, 255, 255))
            surf.blit(img, img.get_rect(center=(x + w // 2, 11)))
        for q in range(self.reds):  # nos cartons rouges, sous le nom de l'equipe
            pygame.draw.rect(surf, (24, 22, 26), (105 + q * 9, 19, 8, 11))
            surf.fill((228, 40, 44), (106 + q * 9, 20, 6, 9))
        g.text(surf, "%d - %d" % tuple(self.score), g.font_m, 192, 10, (255, 230, 90), center=True)
        sec = max(0, self.left // 60)
        g.text(surf, "BUT EN OR" if self.gold else "%d:%02d" % (sec // 60, sec % 60), g.font_s, 292, 6, (255, 110, 90) if sec < 15 else (255, 255, 255))
        rx, ry = W // 2 - 40, H - 17  # le petit radar
        pygame.draw.rect(surf, (30, 60, 44), (rx, ry, 80, 16))
        pygame.draw.rect(surf, (220, 226, 220), (rx, ry, 80, 16), 1)
        surf.fill((220, 226, 220), (rx + 40, ry, 1, 16))
        for p in self.on_field():
            surf.fill((255, 240, 90) if p is self.me else (250, 250, 250) if p["team"] == 0 else (110, 160, 255), (rx + 1 + int(p["x"] / F_LEN * 76), ry + 1 + int(p["y"] / F_WID * 12), 2, 2))
        surf.fill((255, 90, 60), (rx + 1 + int(clamp(b["x"] / F_LEN, 0, 1) * 76), ry + 1 + int(b["y"] / F_WID * 12), 2, 2))
        mine = self.owner is self.me
        g.text(surf, "ESPACE : passe" if mine else "ESPACE : changer", g.font_s, 8, H - 13, (255, 255, 255))
        g.text(surf, "X : tir" if mine else "X : tacle", g.font_s, W - 60, H - 13, (255, 255, 255))
        self.draw_fx(surf)
        if self.red_t and self.live():  # l'arbitre brandit le carton
            x, y = int(self.foul[0] + ox), int(self.foul[1] + F_Y0)
            up = min(1.0, (170 - self.red_t) / 14.0)
            ax, ay = int(clamp(x - 26, 20, W - 40)), min(H - 24, y)
            if self.red_t > 60:
                pygame.draw.ellipse(surf, (160, 114, 66), (ax - 8, ay - 3, 16, 6))
                for dx in (-4, 2):
                    surf.fill((24, 22, 26), (ax + dx, ay - 12, 4, 12))
                pygame.draw.rect(surf, (24, 22, 26), (ax - 7, ay - 27, 14, 16), border_radius=3)
                pygame.draw.rect(surf, (236, 220, 70), (ax - 6, ay - 26, 12, 14), border_radius=2)
                pygame.draw.circle(surf, (24, 22, 26), (ax, ay - 32), 6)
                pygame.draw.circle(surf, SKIN, (ax, ay - 32), 5)
                surf.fill((60, 40, 26), (ax - 5, ay - 38, 10, 4))
                hy = ay - 28 - int(20 * up)
                pygame.draw.line(surf, (24, 22, 26), (ax + 5, ay - 23), (ax + 9, hy), 5)
                pygame.draw.line(surf, SKIN, (ax + 5, ay - 23), (ax + 9, hy), 3)
                pygame.draw.rect(surf, (24, 22, 26), (ax + 4, hy - 15, 12, 16))
                surf.fill((228, 40, 44), (ax + 5, hy - 14, 10, 14))
            surf.fill((18, 18, 24), (0, 21, W, 36))
            surf.fill((228, 40, 44), (0, 21, W, 1))
            surf.fill((228, 40, 44), (0, 56, W, 1))
            g.text(surf, "CARTON ROUGE !", g.font_m, W // 2, 31, (255, 80, 70), center=True)
            n = len(self.mates(0)) - 1
            g.text(surf, "On ne tacle pas le gardien ! Vous n'êtes plus que %d." % n, g.font_s, W // 2, 47, (255, 255, 255), center=True)
        if self.goal_t:
            g.text(surf, self.flash, g.font_b, W // 2, 96, (255, 225, 80) if self.scorer == 0 else (150, 190, 255), center=True)
        elif self.count and self.live():
            g.text(surf, "Prêts ?" if self.count > 25 else "JOUEZ !", g.font_b, W // 2, 96, (255, 255, 255), center=True)
        elif self.end and self.live():
            win = self.score[0] > self.score[1]
            g.text(surf, "VICTOIRE !" if win else "PERDU...", g.font_b, W // 2, 90, (255, 225, 80) if win else (255, 110, 100), center=True)
            g.text(surf, "La police paie sa tournée !" if win else "La police a gagné. Revanche !", g.font_m, W // 2, 122, (255, 255, 255), center=True)

    def bot(self, inp):
        me, b = self.me, self.b
        if self.owner is me:
            foe = self.near(1, me["x"] + 8, me["y"])
            d = math.hypot(foe["x"] - me["x"], foe["y"] - me["y"])
            inp.right = True
            if d < 34 and foe["x"] > me["x"] - 4:
                inp.down, inp.up = me["y"] > foe["y"], me["y"] <= foe["y"]
            if F_LEN - me["x"] < 105:
                k = self.players[5]
                inp.up, inp.down = k["y"] > F_WID / 2, k["y"] <= F_WID / 2
                inp.attack_pressed = True
            elif d < 20 and self.t % 20 == 0:
                inp.space_pressed = True
        elif self.target is not me:
            dx, dy = b["x"] - me["x"], b["y"] - me["y"]
            inp.left, inp.right, inp.up, inp.down = dx < -3, dx > 3, dy < -3, dy > 3
            inp.attack_pressed = bool(self.owner) and self.owner["i"] > 0 and math.hypot(dx, dy) < 28 and self.t % 30 == 0


# ================================================================== NIVEAU 20 : ON DECORE LA VILLE
TRICOLORE = ((30, 28, 32), (252, 212, 40), (226, 38, 48))


def draw_mayor(surf, x, feet, t, face=1, joy=False):
    """Le bourgmestre (invente) : costume gris, echarpe tricolore, cheveux blancs, petite moustache (62 px)."""
    k, suit, dark = (26, 22, 28), (92, 98, 118), (66, 72, 92)
    top = feet - 42 + int(math.sin(t * 0.06) * 1.2)
    for sx in (-8, 1):
        pygame.draw.rect(surf, k, (x + sx, feet - 16, 8, 16))
        surf.fill(dark, (x + sx + 1, feet - 16, 6, 13))
        surf.fill((22, 20, 24), (x + sx - 1, feet - 3, 10, 3))
    pygame.draw.ellipse(surf, k, (x - 14, top, 28, 30))
    pygame.draw.ellipse(surf, suit, (x - 13, top + 1, 26, 28))
    pygame.draw.polygon(surf, (250, 250, 250), [(x - 4, top + 1), (x + 4, top + 1), (x, top + 12)])
    pygame.draw.line(surf, (170, 30, 40), (x, top + 3), (x, top + 11), 2)
    for q, c in enumerate(TRICOLORE):  # l'echarpe de bourgmestre
        pygame.draw.line(surf, c, (x - 12 + q * 3, top + 5), (x + 7 + q * 3, top + 25), 4)
    wave = int(math.sin(t * 0.18) * 3)
    for side in (-1, 1):
        hd = (x + side * 17, top - 6 + wave * side) if joy or side == face else (x + side * 15, top + 22)
        pygame.draw.line(surf, k, (x + side * 11, top + 7), hd, 7)
        pygame.draw.line(surf, dark, (x + side * 11, top + 7), hd, 5)
        pygame.draw.circle(surf, SKIN, hd, 3)
    hy = top - 8
    pygame.draw.circle(surf, k, (x, hy), 11)
    pygame.draw.circle(surf, SKIN, (x, hy), 10)
    pygame.draw.ellipse(surf, (236, 236, 240), (x - 10, hy - 11, 20, 9))
    for sx in (-10, 7):
        surf.fill((236, 236, 240), (x + sx, hy - 5, 3, 7))
    for ex in (-4, 3):
        surf.fill((20, 20, 24), (x + ex + face, hy - 2, 2, 1 if t % 140 < 6 else 3))
    surf.fill((222, 140, 112), (x - 1 + face, hy + 1, 3, 3))
    pygame.draw.ellipse(surf, (226, 226, 232), (x - 5 + face, hy + 3, 11, 4))
    if (t // 8) % 2:
        surf.fill((130, 50, 40), (x - 1 + face, hy + 7, 4, 1))


def draw_car_back(surf, x, y, t, art, honk=0, arm=0, lean=0):
    """La vieille auto zebree du heros, vue de dos, avec son velo sur le porte-bagages."""
    k, chrome = (24, 24, 28), (205, 205, 212)
    yb = y - (1 if t % 10 < 3 else 0)
    pygame.draw.ellipse(surf, (56, 56, 62), (x - 34, y - 5, 68, 9))
    for side in (-1, 1):
        pygame.draw.rect(surf, k, (x + side * 26 - 5, y - 17, 10, 18), border_radius=3)
        for q in range(3):
            surf.fill((74, 74, 80), (x + side * 26 - 3, y - 14 + (q * 5 + t // 2) % 14, 6, 1))
    pygame.draw.rect(surf, k, (x - 21 + lean, yb - 50, 42, 26), border_radius=5)  # la cabine
    pygame.draw.rect(surf, (120, 150, 172), (x - 17 + lean, yb - 46, 34, 17), border_radius=2)
    hx = x - 7 + lean  # le heros au volant, de dos
    pygame.draw.circle(surf, HAIR, (hx, yb - 36), 6)
    pygame.draw.ellipse(surf, (40, 90, 200), (hx - 6, yb - 44, 12, 7))
    for q in range(4):
        surf.fill(HAIR_DK if q % 2 else HAIR, (hx - 5 + q * 3, yb - 35, 2, 7))
    pygame.draw.circle(surf, (110, 62, 30), (x + 9 + lean, yb - 36), 5)  # le supporter
    for q in range(5):
        surf.fill((22, 22, 24) if q % 2 else (245, 245, 245), (x + 4 + lean + q * 2, yb - 32, 2, 4))
    if arm:  # le bras qui vient de lancer
        side = -1 if arm < 0 else 1
        a, b = (x + side * 20 + lean, yb - 34), (x + side * 32 + lean, yb - 44)
        pygame.draw.line(surf, k, a, b, 6)
        pygame.draw.line(surf, SKIN, a, b, 4)
    pygame.draw.rect(surf, k, (x - 27, yb - 27, 54, 21), border_radius=5)  # la caisse zebree
    for q in range(13):
        surf.fill((246, 246, 244) if q % 2 else (26, 26, 30), (x - 26 + q * 4, yb - 26, 4, 18))
    for side in (-1, 1):
        pygame.draw.circle(surf, k, (x + side * 22, yb - 20), 4)
        pygame.draw.circle(surf, (240, 50, 50), (x + side * 22, yb - 20), 3)
    surf.fill(chrome, (x - 28, yb - 9, 56, 3))
    for q, c in enumerate(TRICOLORE):
        surf.fill(c, (x - 9 + q * 6, yb - 8, 6, 5))
    for side in (-1, 1):  # le velo, accroche en travers
        pygame.draw.circle(surf, k, (x + side * 12, yb - 17), 8, 2)
        pygame.draw.circle(surf, (170, 170, 176), (x + side * 12, yb - 17), 6, 1)
    pygame.draw.lines(surf, (210, 40, 40), False, [(x - 12, yb - 17), (x - 5, yb - 26), (x + 7, yb - 26), (x + 12, yb - 17)], 2)
    pygame.draw.lines(surf, (210, 40, 40), False, [(x - 5, yb - 26), (x, yb - 16), (x + 7, yb - 26)], 2)
    if honk:
        for side in (-1, 1):
            for q in range(3):
                r = pygame.Rect(0, 0, 12 + q * 9, 16 + q * 10)
                r.center = (x + side * (24 + q * 4), yb - 34)
                pygame.draw.arc(surf, (255, 255, 255), r, -0.9 if side > 0 else math.pi - 0.9, 0.9 if side > 0 else math.pi + 0.9, 1)


class DecoStage(StageBase):
    name = "Niveau 20 - On décore la ville"
    tips = ["La fête nationale arrive : il faut décorer Charleroi !",
            "A : lancer des fanions à gauche    Z : à droite",
            "ESPACE : klaxon, pour chasser les pigeons",
            "Flèches : se déplacer, pour attraper les bières"]
    F, HOR, EYE = 300.0, 66, 1.5     # la camera : zoom, horizon, hauteur
    WALL, CAR = 1.9, 3.3             # les facades ; la voiture, devant la camera
    AIM = 5.4                        # la ou tombent les fanions, devant la camera
    SLOT, DEEP = 3.6, 3.1            # une maison tous les 3,6 ; elle en occupe 3,1
    N = 50
    FLY = 16
    INTRO = [("maire", ["Ah, Mulet ! Bravo pour ton match !"]),
             ("maire", ["La fête nationale arrive,", "et la ville est toute grise !"]),
             ("maire", ["Il est temps de décorer Charleroi.", "Mets du noir, du jaune et du rouge partout !"]),
             ("hero", ["Comptez sur mi, m'sieur l'bourgmestre.", "Et les pigeons ?"]),
             ("maire", ["Klaxonne ! Je veux une ville propre."])]
    AFTER = [("maire", ["Magnifique ! Et pas un pigeon !"]),
             ("roi", ["Félicitations, Mulet !", "Quelle belle ville !"]),
             ("roi", ["Vous êtes invité au beffroi de Charleroi,", "le jour de la fête nationale..."]),
             ("roi", ["... pour chanter la Brabançonne,", "rien que pour moi !"]),
             ("hero", ["Chanter ? Demain ?", "Avec plaisir, Majesté !"])]

    def __init__(self, game):
        super().__init__(game)
        self.phase, self.talk, self.pt = "intro", 0, 0
        self.z, self.x, self.lean = 0.0, 0.0, 0.0
        self.cool = {-1: 0, 1: 0}
        self.arm = self.honk = self.inv = 0
        self.flags, self.splats = [], []
        self.done = self.waste = 0
        rnd = self.rnd
        walls = [(150, 82, 66), (132, 72, 60), (124, 116, 112), (164, 98, 76), (108, 100, 104), (140, 128, 118)]
        self.houses, last = {}, {-1: 0, 1: 0}
        for i in range(self.N + 14):
            for side in (-1, 1):
                want = 3 <= i < self.N - 1 and (rnd.random() < 0.42 or i - last[side] > 3) and not (i - last[side] == 1 and rnd.random() < 0.6)
                if want:
                    last[side] = i
                self.houses[(i, side)] = {"c": rnd.choice(walls), "h": rnd.choice((1.95, 2.1, 2.3)), "want": want, "deco": 0.0, "on": False,
                                          "shop": rnd.random() < 0.3, "lit": rnd.randrange(16), "door": rnd.choice(((74, 50, 44), (48, 66, 92), (60, 84, 60)))}
        self.total = sum(h["want"] for h in self.houses.values())
        self.goal = int(self.total * 0.65)
        self.birds = []
        z = 5.5 * self.SLOT
        while z < (self.N - 3) * self.SLOT:
            self.birds.append({"z": z, "fly": 0, "xs": [rnd.uniform(-0.7, 0.7) for _ in range(rnd.randrange(3, 6))]})
            z += rnd.uniform(4.0, 6.5) * self.SLOT
        self.beers = [{"z": (i + 0.5) * self.SLOT, "x": rnd.choice((-0.55, 0.0, 0.55))} for i in range(4, self.N - 2, 4)]
        self.street = make_belfry_street()
        self.party = self.dress_street()
        self.cache = {}

    def dress_street(self):
        """La place du beffroi, une fois decoree."""
        s = self.street.copy()
        for row, y in enumerate((70, 104)):
            for q in range(4):
                x0, x1 = q * 100 - 20 + row * 40, q * 100 + 80 + row * 40
                pts = [(x0 + (x1 - x0) * u / 10.0, y + 40 * (u / 10.0) * (1 - u / 10.0)) for u in range(11)]
                pygame.draw.lines(s, (40, 36, 40), False, pts)
                for u, (px, py) in enumerate(pts):
                    pygame.draw.polygon(s, TRICOLORE[u % 3], [(px - 4, py), (px + 4, py), (px, py + 9)])
        for x in range(10, W, 46):
            for q, c in enumerate(TRICOLORE):
                s.fill(c, (x + q * 5, 126, 5, 22))
        return s

    # ------------------------------------------ le jeu
    def house_at(self, z, side):
        i = int(z // self.SLOT)
        return self.houses.get((i, side)) if 0 <= z - i * self.SLOT <= self.DEEP else None

    def throw(self, side):
        if self.cool[side]:
            return
        self.cool[side], self.arm = 16, side * 10
        self.flags.append({"side": side, "z": self.z + self.AIM, "x": self.x, "k": 0})
        self.g.audio.play("swing")

    def land(self, f):
        g, h = self.g, self.house_at(f["z"], f["side"])
        px = 96 if f["side"] < 0 else W - 96
        if h and h["want"] and not h["on"]:
            h["on"] = True
            self.done += 1
            self.pop("Décorée !", px, 96, (255, 226, 90), 34)
            for c in TRICOLORE:
                self.spray(px, 100, c if c != TRICOLORE[0] else (90, 88, 96), 6, 2.6)
            g.audio.play("block")
            if self.done == self.goal:
                self.pop("Objectif atteint !", W // 2, 74, (150, 240, 150), 80)
                g.audio.play("power")
            if self.done % 8 == 0:
                g.add_beer(1)
        else:
            self.waste += 1
            self.pop("Déjà fait !" if h and h["on"] else "Pas celle-là !" if h else "À côté !", px, 96, (255, 150, 120), 30)
            g.audio.play("wrong")

    def drive(self, inp):
        g = self.g
        self.z += 0.050 + 0.018 * min(1.0, self.z / (self.N * self.SLOT))
        move = (1 if inp.right else 0) - (1 if inp.left else 0)
        self.x = clamp(self.x + move * 0.022, -0.62, 0.62)
        self.lean += (move * 3 - self.lean) * 0.2
        for s in self.cool:
            self.cool[s] = max(0, self.cool[s] - 1)
        self.arm -= (self.arm > 0) - (self.arm < 0)
        self.honk, self.inv = max(0, self.honk - 1), max(0, self.inv - 1)
        typed = [c.lower() for c in inp.typed]
        if "a" in typed or inp.attack_pressed:
            self.throw(-1)
        if "z" in typed or inp.bike_pressed:
            self.throw(1)
        if inp.space_pressed and self.honk < 6:
            self.honk = 20
            g.audio.play("horn")
            for b in self.birds:
                if not b["fly"] and self.CAR < b["z"] - self.z < 15:
                    b["fly"] = 1
                    self.pop("Ouste !", W // 2, 84, (255, 255, 255), 30)
        for f in self.flags:
            f["k"] += 1
            if f["k"] == self.FLY:
                self.land(f)
        self.flags = [f for f in self.flags if f["k"] < self.FLY]
        for h in self.houses.values():
            if h["on"] and h["deco"] < 1:
                h["deco"] = min(1.0, h["deco"] + 0.06)
        for b in self.birds:
            if b["fly"]:
                b["fly"] += 1
            elif b["z"] - self.z < self.CAR + 0.2:
                b["fly"] = 1
                if not self.inv:
                    self.hearts -= 1
                    self.inv = 60
                    self.splats = [[self.rnd.randrange(50, W - 50), self.rnd.randrange(50, 150), self.rnd.randrange(5, 12), 130] for _ in range(7)]
                    self.pop("Splotch ! Klaxonne !", W // 2, 112, (255, 120, 110), 60)
                    g.audio.play("splash")
                    g.shake = 5
        self.birds = [b for b in self.birds if b["fly"] < 70]
        for b in self.beers:
            if abs(b["z"] - self.z - self.CAR) < 0.2 and abs(b["x"] - self.x) < 0.3:
                b["z"] = -9
                g.add_beer(1)
                self.pop("+1", W // 2, 150, (255, 226, 90), 30)
        for s in self.splats:
            s[3] -= 1
            s[1] += 0.12
        self.splats = [s for s in self.splats if s[3] > 0]
        if self.hearts <= 0:
            self.over = 1
            self.why = ["La ville est pleine", "de pigeons !"]
            g.audio.play("die")
        elif self.z > (self.N - 1) * self.SLOT:
            if self.done >= self.goal:
                self.phase, self.talk, self.pt = "fin", 0, 0
                g.audio.play("crowd")
                g.add_beer(3)
            else:
                self.over = 1
                self.why = ["Seulement %d maison%s ?" % (self.done, "s" if self.done > 1 else ""), "Il en fallait %d !" % self.goal]
                g.audio.play("die")

    def update(self, inp):
        self.tick()
        self.pt += 1
        if self.over:
            self.over += 1
            return "dead" if self.over > 190 else None
        if self.phase == "route":
            self.drive(inp)
            return None
        said = self.INTRO if self.phase == "intro" else self.AFTER
        if (inp.start_pressed or inp.space_pressed) and self.pt > 15:
            self.talk, self.pt = self.talk + 1, 0
            self.g.audio.play("block")
            if self.talk >= len(said):
                if self.phase == "fin":
                    return "clear"
                self.phase = "route"
                self.g.audio.play("horn")
        return None

    # ------------------------------------------ dessin
    def at(self, x, z, y=0.0):
        """Un point de la rue (x : de cote, z : devant la camera, y : en hauteur) sur l'ecran."""
        k = self.F / z
        return (W // 2 + (x - self.x * 0.55) * k, self.HOR + (self.EYE - y) * k)

    def draw_house(self, surf, i, side):
        h = self.houses[(i, side)]
        z0, z1 = i * self.SLOT - self.z, i * self.SLOT + self.DEEP - self.z
        if z1 < 1.7:
            return
        wall, far, tall = side * self.WALL, z1 > 26, h["h"]
        plain = z0 > 12  # de loin, on se passe des encadrements et des rangs de briques
        F, HOR, EYE, cam, poly = self.F, self.HOR, self.EYE, self.x * 0.55, pygame.draw.polygon

        def quad(a, b, y0, y1, col, out=0.0):
            """Un rectangle de la facade : de a a b (0 a 1, dans la longueur), de y0 a y1 en hauteur."""
            za, zb = max(1.6, z0 + (z1 - z0) * a), z0 + (z1 - z0) * b
            if zb <= za:
                return
            ka, kb, w = F / za, F / zb, wall - side * out - cam
            xa, xb = W // 2 + w * ka, W // 2 + w * kb
            if -2 < xb < W + 2:  # hors de l'ecran, on ne dessine rien
                poly(surf, col, ((xa, HOR + (EYE - y0) * ka), (xb, HOR + (EYE - y0) * kb), (xb, HOR + (EYE - y1) * kb), (xa, HOR + (EYE - y1) * ka)))
        c = h["c"]
        dim = [int(v * 0.62) for v in c]
        if z0 > 1.6:  # le pignon, face a nous
            a, b = self.at(wall, z0, 0), self.at(wall, z0, tall)
            e, f = self.at(wall + side * 1.6, z0, 0), self.at(wall + side * 1.6, z0, tall)
            top = self.at(wall + side * 0.8, z0, tall + 0.5)
            pygame.draw.polygon(surf, dim, [a, b, top, f, e])
        quad(0, 1, 0, tall, c)
        if not plain:
            for q in range(1, 6):  # les rangs de briques
                y = tall * q / 6.0
                za, zb = max(1.6, z0), z1
                pygame.draw.line(surf, [int(v * 0.86) for v in c], self.at(wall, za, y), self.at(wall, zb, y))
        if h["deco"] > 0:  # la maison devient noire, jaune et rouge
            for q, col in enumerate(TRICOLORE):
                a = q / 3.0
                quad(a, a + h["deco"] / 3.0, 0, tall, col)
        # le toit
        za = max(1.6, z0)
        pygame.draw.polygon(surf, (70, 72, 86), [self.at(wall, za, tall), self.at(wall, z1, tall), self.at(wall + side * 0.8, z1, tall + 0.5), self.at(wall + side * 0.8, za, tall + 0.5)])
        for q in range(3):
            a = 0.1 + q * 0.3
            glass = (250, 222, 140) if h["lit"] >> q & 1 else (52, 60, 78)
            if not plain:
                quad(a, a + 0.2, tall * 0.58, tall * 0.9, (216, 212, 204))
            quad(a + 0.025, a + 0.175, tall * 0.61, tall * 0.87, glass)
        if far:
            return
        if h["shop"]:
            if not plain:
                quad(0.08, 0.62, tall * 0.12, tall * 0.42, (216, 212, 204))
            quad(0.11, 0.59, tall * 0.15, tall * 0.39, (110, 130, 146))
            quad(0.05, 0.65, tall * 0.42, tall * 0.5, h["door"], 0.12)
        else:
            if not plain:
                quad(0.12, 0.5, tall * 0.16, tall * 0.42, (216, 212, 204))
            quad(0.15, 0.47, tall * 0.19, tall * 0.39, (52, 60, 78))
        if not plain:
            quad(0.7, 0.88, 0, tall * 0.42, (216, 212, 204))
        quad(0.725, 0.855, 0, tall * 0.39, h["door"])
        if h["deco"] >= 1 and z0 < 18:  # les fanions le long de la facade, et un drapeau
            for q in range(9):
                a = q / 9.0
                za, zb = z0 + (z1 - z0) * a, z0 + (z1 - z0) * (a + 0.09)
                if za > 1.6:
                    w = wall - side * 0.08
                    sag = tall * 0.54 - 0.1 * math.sin(math.pi * (a + 0.05)) + math.sin(self.t * 0.12 + q) * 0.012
                    pygame.draw.polygon(surf, (TRICOLORE[q % 3], (250, 250, 250))[(q % 3 == 0) and h["on"] and a < 0.34], [self.at(w, za, sag), self.at(w, zb, sag), self.at(w, (za + zb) / 2, sag - 0.17)])
            zf = z0 + (z1 - z0) * 0.5
            if zf > 1.8:
                a, b = self.at(wall, zf, tall * 0.92), self.at(wall - side * 0.42, zf, tall * 1.12)
                pygame.draw.line(surf, (90, 70, 50), a, b, 2)
                u = self.F / zf
                for q, col in enumerate(TRICOLORE):
                    r = pygame.Rect(0, 0, max(1, int(0.11 * u)), max(2, int(0.34 * u)))
                    r.topleft = (int(b[0] - side * 0.0 + (q - 1.5) * 0.11 * u), int(b[1] + math.sin(self.t * 0.12 + q) * 1.5))
                    surf.fill(col, r)

    def draw_marker(self, surf, i, side):
        """La touche a frapper, au-dessus des maisons a decorer ; verte quand on est a portee."""
        g, h = self.g, self.houses[(i, side)]
        z0 = i * self.SLOT - self.z
        if not h["want"] or h["on"] or z0 + self.DEEP < self.AIM - 0.4 or z0 > 24:
            return
        near = z0 <= self.AIM <= z0 + self.DEEP
        zc = clamp(z0 + self.DEEP / 2, self.AIM - 0.2, 99)
        x, y = self.at(side * (self.WALL - 0.1), zc, 1.35)
        y += math.sin(self.t * 0.15) * 2
        r = 11 if near else int(clamp(62 / zc, 4, 9))
        c = (110, 230, 120) if near else (255, 214, 60)
        pygame.draw.circle(surf, (24, 20, 26), (int(x), int(y)), r + 2)
        pygame.draw.circle(surf, c, (int(x), int(y)), r)
        if r > 5:
            img = (g.font_m if r > 8 else g.font_s).render("A" if side < 0 else "Z", False, (24, 20, 26))
            surf.blit(img, img.get_rect(center=(int(x) + 1, int(y) + 1)))

    def sized(self, name, img, k):
        """Une image agrandie, gardee en memoire."""
        w = max(2, int(img.get_width() * k))
        if (name, w) not in self.cache:
            self.cache[(name, w)] = pygame.transform.scale(img, (w, max(2, int(img.get_height() * k))))
        return self.cache[(name, w)]

    def draw_road(self, surf):
        g, t = self.g, self.t
        for y in range(0, self.HOR + 2, 4):
            surf.fill((134 + y // 2, 176 + y // 2, 216 + y // 4), (0, y, W, 4))
        for x, h, w in ((60, 26, 60), (322, 32, 76)):
            pygame.draw.polygon(surf, (104, 118, 112), [(x - w, self.HOR), (x - 6, self.HOR - h), (x + 6, self.HOR - h), (x + w, self.HOR)])
        # le beffroi grandit : on s'en approche
        u = clamp(self.z / (self.N * self.SLOT), 0, 1)
        bh, cx = 26 + 26 * u, W // 2 - int(self.x * 12)
        bw = max(4, int(bh * 0.2))
        surf.fill((150, 118, 100), (cx - bw // 2, int(self.HOR - bh), bw, int(bh)))
        pygame.draw.polygon(surf, (84, 136, 122), [(cx - bw * 0.65, self.HOR - bh), (cx, self.HOR - bh * 1.45), (cx + bw * 0.65, self.HOR - bh)])
        pygame.draw.circle(surf, (250, 246, 226), (cx, int(self.HOR - bh * 0.82)), max(1, bw // 3))
        surf.fill((126, 124, 126), (0, self.HOR, W, H - self.HOR))
        far = 60.0
        pygame.draw.polygon(surf, (150, 146, 146), [self.at(-self.WALL, far), self.at(self.WALL, far), self.at(self.WALL, 1.9), self.at(-self.WALL, 1.9)])
        pygame.draw.polygon(surf, (214, 210, 204), [self.at(-1.04, far), self.at(1.04, far), self.at(1.04, 1.9), self.at(-1.04, 1.9)])
        pygame.draw.polygon(surf, (86, 86, 94), [self.at(-0.98, far), self.at(0.98, far), self.at(0.98, 1.9), self.at(-0.98, 1.9)])
        first = int(self.z // 1.5)
        for q in range(first + 22, first, -1):  # la ligne blanche
            z = q * 1.5 - self.z
            if z > 1.9:
                pygame.draw.polygon(surf, (232, 228, 210), [self.at(-0.03, z), self.at(0.03, z), self.at(0.03, z + 0.7), self.at(-0.03, z + 0.7)])
        base = int(self.z // self.SLOT)
        for i in range(min(self.N + 13, base + 13), base - 1, -1):
            for side in (-1, 1):
                self.draw_house(surf, i, side)
            z = i * self.SLOT - self.z
            a, b = self.houses[(i, -1)], self.houses[(i, 1)]
            if a["deco"] >= 1 and b["deco"] >= 1 and z + 1.5 > 2.4:  # les deux cotes sont faits : une guirlande
                pts = [self.at(-self.WALL + self.WALL * 2 * q / 12.0, z + 1.5, 1.95 - 0.5 * (1 - ((q - 6) / 6.0) ** 2)) for q in range(13)]
                pygame.draw.lines(surf, (40, 36, 40), False, pts)
                s = 0.09 * self.F / (z + 1.5)
                for q, (px, py) in enumerate(pts):
                    pygame.draw.polygon(surf, TRICOLORE[q % 3], [(px - s, py), (px + s, py), (px, py + s * 2.2)])
            for b in self.beers:
                d = b["z"] - self.z
                if i * self.SLOT <= b["z"] < (i + 1) * self.SLOT and d > 2.4:
                    img = self.sized("beer", g.art.beer, 5.0 / d)
                    surf.blit(img, img.get_rect(midbottom=self.at(b["x"], d)))
            for b in self.birds:
                d = b["z"] - self.z
                if i * self.SLOT <= b["z"] < (i + 1) * self.SLOT and d > 1.8:
                    for q, bx in enumerate(b["xs"]):
                        up = b["fly"] * 0.05
                        art = g.art.pigeon_fly[(t // 5 + q) % 2] if b["fly"] else g.art.pigeon[(t // 14 + q) % 2]
                        img = self.sized(("p", id(art)), art, 6.4 / d)
                        surf.blit(img, img.get_rect(midbottom=self.at(bx + (bx * 1.2 + (q % 2 - 0.5) * 0.6) * up, d + q * 0.12, up * 1.5)))
                    if not b["fly"] and self.CAR < d < 15 and (t // 8) % 2:
                        x, y = self.at(0, d, 0.75)
                        g.text(surf, "ESPACE !", g.font_m if d < 9 else g.font_s, x, y, (255, 255, 255), center=True)
        for i in range(base + 7, base - 1, -1):
            for side in (-1, 1):
                self.draw_marker(surf, i, side)

    def draw_place(self, surf):
        """La place du beffroi : avant, toute grise ; apres, en fete."""
        g, t = self.g, self.t
        fin = self.phase == "fin"
        surf.blit(self.party if fin else self.street, (0, 0))
        draw_old_car(surf, 64, 196, t * 0.2, 0, g.art.torso, wind=0.4, driver=False)
        if fin:
            for q in range(36):
                x, y = (q * 71 + t) % W, (q * 47 + t * 2) % 190
                surf.fill(TRICOLORE[q % 3], (x, y, 3, 2))
        else:
            for q, x in enumerate((206, 228, 250, 352)):
                surf.blit(g.art.pigeon[(t // 14 + q) % 2], (x, 158 + q % 2 * 5))
        said = (self.AFTER if fin else self.INTRO)
        who = said[min(self.talk, len(said) - 1)][0]
        hop = int(abs(math.sin(t * 0.18)) * 5) if fin else 0
        draw_fighter(surf, "hero", 148, 204 - hop, 1, "win" if fin and who == "hero" else "calm", 0, t, g.art)
        draw_mayor(surf, 332 if fin else 290, 204, t, -1, fin and who == "maire")
        if fin:
            draw_king(surf, 268, 204, t, "joie" if self.talk == 1 else "calme")
        spots = {"hero": 148, "maire": 332 if fin else 290, "roi": 268}
        if self.talk < len(said) and self.live():
            x = spots[who]
            y = {"hero": 126, "maire": 138, "roi": 124}[who]
            draw_bubble(surf, g.font_m, said[self.talk][1], x, y, x, y + 7)
            if (t // 20) % 3:
                g.text(surf, "ENTRÉE : continuer", g.font_s, W // 2, 210, (255, 255, 255), center=True)
        if fin and self.live():
            g.text(surf, "CHARLEROI EST EN FÊTE !", g.font_big, W // 2, 14, (255, 226, 90), center=True)
            g.text(surf, "Maisons décorées : %d sur %d" % (self.done, self.total), g.font_s, W // 2, 32, (255, 255, 255), center=True)

    def draw(self, surf):
        g, t = self.g, self.t
        if self.phase != "route":
            self.draw_place(surf)
            self.draw_fx(surf)
            return
        self.draw_road(surf)
        cx, cy = self.at(self.x, self.CAR)
        draw_car_back(surf, int(cx), int(cy), t, g.art, self.honk, self.arm, int(self.lean))
        for f in self.flags:  # la guirlande en vol
            u = f["k"] / float(self.FLY)
            x = f["x"] + (f["side"] * self.WALL - f["x"]) * u
            z = self.CAR + (f["z"] - self.z - self.CAR) * u
            px, py = self.at(x, z, 0.55 + 0.6 * u + 0.5 * math.sin(math.pi * u))
            for q in range(6):
                a = t * 0.5 + q * 0.7
                qx, qy = px + (q - 2.5) * 5, py + math.sin(a) * 4
                pygame.draw.polygon(surf, TRICOLORE[q % 3], [(qx - 4, qy), (qx + 4, qy), (qx, qy + 8)])
                surf.fill((250, 250, 250), (int(qx - 4), int(qy - 1), 8, 1))
        for x, y, r, life in self.splats:
            pygame.draw.circle(surf, (246, 246, 240), (int(x), int(y)), r)
            pygame.draw.circle(surf, (246, 246, 240), (int(x) + r, int(y) - r // 2), r // 2)
            surf.fill((246, 246, 240), (int(x) - 2, int(y), 4, r + (130 - life) // 7))
            pygame.draw.circle(surf, (120, 116, 96), (int(x), int(y)), r // 3)
        surf.fill((18, 16, 26), (0, 0, W, 19))
        self.draw_hud(surf)
        ok = self.done >= self.goal
        g.text(surf, "Décorées : %d / %d" % (self.done, self.goal), g.font_m, 156, 4, (150, 240, 150) if ok else (255, 226, 90))
        surf.fill((60, 56, 72), (290, 8, 82, 4))  # le chemin jusqu'au beffroi
        surf.fill((255, 255, 255), (290 + int(80 * clamp(self.z / ((self.N - 1) * self.SLOT), 0, 1)), 5, 3, 10))
        surf.fill((84, 136, 122), (374, 4, 5, 11))
        if self.z < 10:
            g.text(surf, "A : à gauche", g.font_m, 58, 194, (255, 255, 255), center=True)
            g.text(surf, "Z : à droite", g.font_m, W - 58, 194, (255, 255, 255), center=True)
        self.draw_fx(surf)
        if self.over:
            draw_mayor(surf, W // 2, 178, t, 1)
            draw_bubble(surf, g.font_m, self.why, W // 2, 106, W // 2, 116)

    def bot(self, inp):
        if self.phase != "route":
            inp.start_pressed = self.pt % 40 == 39
            return
        for side, c in ((-1, "a"), (1, "z")):
            h = self.house_at(self.z + self.AIM, side)
            if h and h["want"] and not h["on"] and not self.cool[side] and not any(f["side"] == side for f in self.flags):
                inp.typed.append(c)
        inp.space_pressed = any(not b["fly"] and self.CAR < b["z"] - self.z < 11 for b in self.birds) and not self.honk


# ================================================================== NIVEAU 21 : LA BRABANCONNE (21 juillet)
SONG_STEP = 4240 / 22050.0  # une double-croche, en secondes (78 a la noire, le tempo du chant enregistre)
SONG_INTRO = 32             # deux mesures d'introduction
SONG_END = 384 + 12
# Les paroles, syllabe par syllabe : (texte, double-croche, lettre a taper : son rang dans la syllabe, ou -1).
# Les instants sont ceux du chant enregistre par la famille, cale sur la partition (F. van Campenhout, 1830).
SONG = [
    [("Ô ", 11, -1), ("Bel", 12, 0), ("gi", 15, -1), ("que, ô ", 19, -1), ("mè", 22, 0), ("re ", 24, -1), ("ché", 25, -1), ("rie,", 30, 0)],
    [("À ", 44, -1), ("toi ", 45, -1), ("nos ", 47, -1), ("cœurs, ", 48, 0), ("à ", 58, -1), ("toi ", 60, 0), ("nos ", 63, -1), ("bras,", 64, 0)],
    [("À ", 74, -1), ("toi ", 77, 0), ("no", 80, -1), ("tre ", 82, -1), ("sang, ", 84, 0), ("ô ", 91, -1), ("Pa", 94, -1), ("trie !", 96, 0)],
    [("Nous ", 108, 0), ("le ", 111, -1), ("ju", 112, 0), ("rons ", 115, -1), ("tous, ", 120, 0), ("tu ", 123, -1), ("vi", 125, -1), ("vras !", 128, 0)],
    [("Tu ", 140, -1), ("vi", 143, 0), ("vras ", 144, -1), ("tou", 151, 0), ("jours ", 155, -1), ("gran", 156, 0), ("de et ", 159, -1), ("belle,", 160, 0)],
    [("Et ", 176, -1), ("ton ", 180, 0), ("in", 183, -1), ("vin", 184, 0), ("ci", 187, -1), ("ble u", 188, 0), ("ni", 191, -1), ("té", 192, 0)],
    [("Au", 203, 0), ("ra ", 204, -1), ("pour ", 208, -1), ("de", 214, 0), ("vise ", 216, -1), ("im", 220, -1), ("mor", 223, -1), ("telle :", 224, 0)],
    [("Le ", 239, -1), ("Roi, ", 240, 0), ("la ", 247, -1), ("Loi, ", 248, 0), ("la ", 250, -1), ("Li", 252, -1), ("ber", 254, 0), ("té !", 256, -1)],
    [("Au", 267, 0), ("ra ", 268, -1), ("pour ", 272, -1), ("de", 279, 0), ("vise ", 280, -1), ("im", 284, -1), ("mor", 287, -1), ("telle :", 288, 0)],
    [("Le ", 303, -1), ("Roi, ", 304, 0), ("la ", 311, -1), ("Loi, ", 312, 0), ("la ", 315, -1), ("Li", 316, -1), ("ber", 319, 0), ("té !", 320, -1)],
    [("Le ", 332, -1), ("Roi, ", 336, 0), ("la ", 343, -1), ("Loi, ", 344, 0), ("la ", 347, -1), ("Li", 348, -1), ("ber", 351, 0), ("té !", 352, -1)],
    [("Le ", 364, -1), ("Roi, ", 368, 0), ("la ", 375, -1), ("Loi, ", 376, 0), ("la ", 379, -1), ("Li", 380, -1), ("ber", 383, 0), ("té !", 384, -1)],
]
BELGIUM = [(2.55, 51.09), (3.37, 51.37), (3.9, 51.21), (4.24, 51.36), (4.42, 51.37), (4.76, 51.50), (5.04, 51.47), (5.24, 51.27),
           (5.55, 51.22), (5.84, 51.15), (5.68, 50.88), (5.65, 50.80), (6.01, 50.76), (6.27, 50.62), (6.19, 50.53), (6.40, 50.33),
           (6.14, 50.13), (5.97, 50.17), (5.75, 49.93), (5.90, 49.66), (5.82, 49.55), (5.47, 49.50), (5.15, 49.69), (4.87, 49.80),
           (4.85, 50.16), (4.68, 50.0), (4.15, 49.98), (4.20, 50.26), (4.02, 50.35), (3.67, 50.33), (3.60, 50.49), (3.28, 50.53),
           (3.15, 50.78), (2.90, 50.70), (2.63, 50.81)]
SCREEN = pygame.Rect(98, 20, 188, 90)


def draw_front_hero(surf, x, feet, t, sing=0.0, mic=True, kneel=False, knight=False, guitar=None):
    """Le heros de face : casquette, mulet, grosse moustache, maillot zebre. sing : bouche ouverte (0 a 1)."""
    k = (24, 20, 22)
    sway = int(round(math.sin(t * 0.08) * 1.5))
    if kneel:
        feet += 0
        pygame.draw.rect(surf, k, (x - 12, feet - 9, 25, 10), border_radius=3)
        pygame.draw.rect(surf, (35, 40, 72), (x - 11, feet - 8, 23, 6))
        pygame.draw.rect(surf, SKIN, (x - 11, feet - 4, 12, 4))
        pygame.draw.rect(surf, (240, 240, 240), (x + 6, feet - 4, 8, 4))
        top = feet - 26
        sway = 0
    else:
        for sx in (-7, 2):
            pygame.draw.rect(surf, k, (x + sx - 1, feet - 13, 7, 13))
            pygame.draw.rect(surf, SKIN, (x + sx, feet - 13, 5, 7))
            pygame.draw.rect(surf, (240, 240, 240), (x + sx, feet - 6, 5, 3))
            pygame.draw.rect(surf, (225, 225, 228), (x + sx - 1, feet - 3, 7, 3))
        pygame.draw.rect(surf, k, (x - 9, feet - 19, 18, 8))
        pygame.draw.rect(surf, (35, 40, 72), (x - 8, feet - 18, 16, 6))
        top = feet - 35
    hx = x + sway
    for side in (-1, 1):  # le mulet, qui depasse des deux cotes et ondule
        for i in range(4):
            pts = [(hx + side * (5 + i), top - 9 + j * 4 + (i % 2)) for j in range(2)]
            pts += [(hx + side * (6 + i + math.sin(t * 0.12 + i + j) * 1.5), top - 1 + j * 4) for j in range(3)]
            pygame.draw.lines(surf, HAIR if i % 2 else HAIR_DK, False, pts, 2)
    pygame.draw.rect(surf, k, (x - 10, top, 20, 19), border_radius=2)
    for i in range(6):
        surf.fill((245, 245, 245) if i % 2 else (22, 22, 24), (x - 9 + i * 3, top + 1, 3, 17))
    for side in (-1, 1):  # les bras
        up = side > 0 and mic
        a = (x + side * 11, top + 4)
        if guitar is not None and side < 0:  # la guitare, sous les deux mains
            pygame.draw.line(surf, k, (x + 2, top + 13), (x + 31, top - 1), 6)
            pygame.draw.line(surf, (150, 96, 50), (x + 2, top + 13), (x + 30, top), 4)
            for q in range(4):
                surf.fill((236, 226, 200), (x + 11 + q * 4, top + 7 - q * 2, 1, 3))
            pygame.draw.rect(surf, k, (x + 28, top - 5, 8, 7), border_radius=2)
            surf.fill((226, 38, 48), (x + 29, top - 4, 6, 5))
            for r, c in ((1, k), (0, (226, 38, 48))):
                pygame.draw.polygon(surf, c, [(x + 6 + r, top + 9 - r), (x - 2, top + 9 - r), (x - 14 - r, top + 8 - r), (x - 9 - r, top + 15),
                                              (x - 13 - r, top + 22 + r), (x - 1, top + 21 + r), (x + 8 + r, top + 18 + r)])
            pygame.draw.polygon(surf, (252, 236, 200), [(x - 4, top + 12), (x + 3, top + 12), (x + 3, top + 17), (x - 5, top + 18)])
            surf.fill((40, 34, 40), (x - 3, top + 14, 5, 1))
            surf.fill((40, 34, 40), (x - 3, top + 16, 5, 1))
        if guitar is not None:
            b = (x + 18, top + 6) if side > 0 else (x - 3, top + 12 + int(guitar) % 6)
        else:
            b = (hx + 8, top - 1) if up else (x + side * (15 + int(sing * 5)), top + 14 - int(sing * 9))
        pygame.draw.line(surf, k, a, b, 6)
        pygame.draw.line(surf, SKIN, a, b, 4)
        pygame.draw.circle(surf, SKIN, b, 3)
    pygame.draw.circle(surf, k, (hx, top - 7), 9)
    pygame.draw.circle(surf, SKIN, (hx, top - 7), 8)
    pygame.draw.ellipse(surf, k, (hx - 9, top - 18, 18, 10))
    pygame.draw.ellipse(surf, (40, 90, 200), (hx - 8, top - 17, 16, 9))
    pygame.draw.rect(surf, (30, 70, 165), (hx - 9, top - 11, 18, 2))
    for ex in (-4, 2):
        surf.fill((250, 250, 250), (hx + ex, top - 9, 3, 2))
        surf.fill((20, 20, 24), (hx + ex + 1, top - 9, 1, 2))
    surf.fill((222, 150, 115), (hx - 1, top - 7, 2, 2))
    if sing > 0.05:
        h = 1 + int(sing * 4)
        pygame.draw.ellipse(surf, (90, 20, 26), (hx - 3, top - 3, 6, h + 1))
    for side in (-1, 1):
        pygame.draw.line(surf, (70, 34, 12), (hx, top - 5), (hx + side * 6, top - 3), 3)
        pygame.draw.line(surf, (70, 34, 12), (hx + side * 6, top - 3), (hx + side * 8, top - 7), 2)
    if mic:
        pygame.draw.line(surf, (30, 30, 34), (hx + 7, top), (hx + 5, top - 2), 3)
        pygame.draw.circle(surf, (150, 155, 165), (hx + 4, top - 2), 2)
    if knight:  # la medaille de citoyen d'honneur
        for i, c in enumerate(((20, 20, 22), (250, 210, 40), (220, 36, 44))):
            surf.fill(c, (x - 6 + i * 2, top + 2, 2, 6))
        pygame.draw.circle(surf, (120, 80, 10), (x - 3, top + 11), 4)
        pygame.draw.circle(surf, (255, 214, 70), (x - 3, top + 11), 3)


def draw_royal(surf, x, feet, t, queen=False, sit=False, clap=False, sad=False, sword=None, face=-1, hands=None):
    """Le roi (mauve, echarpe pourpre, couronne) ou la reine (mauve, diademe)."""
    k = (30, 20, 34)
    mauve, dark = ((186, 130, 214), (150, 96, 180)) if queen else ((140, 84, 176), (108, 60, 142))
    if sit:  # le trone
        pygame.draw.rect(surf, (96, 60, 16), (x - 14, feet - 48, 28, 48), border_radius=4)
        pygame.draw.rect(surf, (238, 190, 60), (x - 13, feet - 47, 26, 46), border_radius=4)
        pygame.draw.rect(surf, (170, 30, 50), (x - 10, feet - 44, 20, 38), border_radius=3)
        for sx in (-13, 11):
            pygame.draw.circle(surf, (255, 226, 120), (x + sx + 1, feet - 48), 3)
    base = feet - (6 if sit else 0)
    top = base - (31 if sit else 36)
    if queen:
        pygame.draw.polygon(surf, k, [(x - 7, top + 8), (x + 7, top + 8), (x + 13, base + 1), (x - 13, base + 1)])
        pygame.draw.polygon(surf, mauve, [(x - 6, top + 8), (x + 6, top + 8), (x + 11, base), (x - 11, base)])
        pygame.draw.line(surf, dark, (x - 2, top + 18), (x - 5, base - 1))
        pygame.draw.line(surf, dark, (x + 3, top + 18), (x + 6, base - 1))
    else:
        for sx in (-7, 1):
            pygame.draw.rect(surf, k, (x + sx, base - 14, 7, 14))
            pygame.draw.rect(surf, dark, (x + sx + 1, base - 14, 5, 12))
            surf.fill((24, 20, 24), (x + sx - (1 if face < 0 else 0), base - 2, 8, 2))
    pygame.draw.rect(surf, k, (x - 10, top, 20, 23), border_radius=3)
    pygame.draw.rect(surf, mauve, (x - 9, top + 1, 18, 21), border_radius=3)
    if queen:
        surf.fill((250, 250, 250), (x - 4, top + 1, 8, 2))
        for i in range(5):
            surf.fill((255, 250, 235), (x - 4 + i * 2, top + 3 + (i % 2), 1, 1))
    else:
        surf.fill((250, 250, 250), (x - 2, top + 1, 5, 6))
        pygame.draw.line(surf, (110, 8, 34), (x - 9, top + 3), (x + 8, top + 19), 6)  # l'echarpe pourpre
        pygame.draw.line(surf, (168, 16, 52), (x - 9, top + 3), (x + 8, top + 19), 4)
        for q in range(3):
            pygame.draw.circle(surf, (255, 214, 70), (x + 5, top + 5 + q * 4), 1)
    if hands:
        pass
    elif clap:
        o = 1 + int(abs(math.sin(t * 0.35)) * 7)
        hands = [(x + face * 7 - o // 2, top + 8), (x + face * 7 + o // 2, top + 8)]
    elif sword is not None:
        hands = [(x - face * 11, top + 18), (x + face * 14, top + 10)]
    else:
        hands = [(x - 10, top + 20), (x + 10, top + 20)]
    for sx, hd in zip((-9, 9) if hands[0][0] < hands[1][0] else (9, -9), hands):
        pygame.draw.line(surf, k, (x + sx, top + 5), hd, 6)
        pygame.draw.line(surf, dark, (x + sx, top + 5), hd, 4)
        pygame.draw.circle(surf, SKIN if not queen else (250, 250, 250), hd, 3)
    if sword is not None:
        hd = hands[1]
        tip = (int(hd[0] + math.cos(sword) * 30 * face), int(hd[1] - math.sin(sword) * 30))
        pygame.draw.line(surf, k, hd, tip, 4)
        pygame.draw.line(surf, (225, 232, 245), hd, tip, 2)
        pygame.draw.circle(surf, (255, 214, 70), hd, 3)
    hy = top - 8
    if queen:
        pygame.draw.circle(surf, (120, 84, 30), (x - face * 2, hy), 10)
        pygame.draw.circle(surf, (226, 184, 90), (x - face * 2, hy), 9)
    pygame.draw.circle(surf, k, (x, hy), 9)
    pygame.draw.circle(surf, SKIN, (x, hy), 8)
    if queen:
        pygame.draw.ellipse(surf, (226, 184, 90), (x - 8, hy - 9, 16, 8))
    else:
        surf.fill((120, 100, 84), (x - 8, hy - 5, 2, 6))
        surf.fill((120, 100, 84), (x + 6, hy - 5, 2, 6))
    for ex in (-4, 2):
        surf.fill((20, 20, 24), (x + ex + face, hy - 1, 2, 2))
    if not queen:
        pygame.draw.rect(surf, (60, 60, 70), (x - 5 + face, hy - 2, 4, 4), 1)
        pygame.draw.rect(surf, (60, 60, 70), (x + 1 + face, hy - 2, 4, 4), 1)
    m = (190, 40, 60) if queen else (120, 50, 40)
    if sad:
        pygame.draw.lines(surf, m, False, [(x - 3 + face, hy + 5), (x + face, hy + 3), (x + 3 + face, hy + 5)])
    else:
        pygame.draw.lines(surf, m, False, [(x - 3 + face, hy + 3), (x + face, hy + 5), (x + 3 + face, hy + 3)])
    if queen:  # un petit diademe
        for q in range(-2, 3):
            surf.fill((240, 246, 255), (x + q * 2, hy - 10 - (2 - abs(q)), 1, 3))
        surf.fill((200, 210, 230), (x - 5, hy - 8, 11, 1))
        if (t // 14) % 4 == 0:
            surf.fill((255, 255, 255), (x - 1, hy - 14, 3, 1))
            surf.fill((255, 255, 255), (x, hy - 15, 1, 3))
    else:
        pygame.draw.polygon(surf, (110, 70, 8), [(x - 9, hy - 5), (x - 10, hy - 16), (x - 5, hy - 11), (x, hy - 18), (x + 5, hy - 11), (x + 10, hy - 16), (x + 9, hy - 5)])
        pygame.draw.polygon(surf, (255, 212, 64), [(x - 8, hy - 6), (x - 9, hy - 14), (x - 5, hy - 10), (x, hy - 16), (x + 5, hy - 10), (x + 9, hy - 14), (x + 8, hy - 6)])
        for q, c in ((-5, (220, 40, 60)), (0, (60, 120, 230)), (5, (220, 40, 60))):
            surf.fill(c, (x + q - 1, hy - 8, 2, 2))


def draw_scarf_fan(surf, x, feet, t, sing=0.0):
    """Thomas, le supporter : maillot zebre et echarpe qui vole au vent."""
    k = (24, 20, 22)
    for sx in (-6, 1):
        pygame.draw.rect(surf, k, (x + sx, feet - 14, 7, 14))
        pygame.draw.rect(surf, (60, 84, 140), (x + sx + 1, feet - 14, 5, 11))
        surf.fill((240, 240, 240), (x + sx, feet - 3, 7, 3))
    top = feet - 33
    for side in (-1, 1):
        hd = (x + side * (13 + int(sing * 3)), top + 4 - int(sing * 10) + int(math.sin(t * 0.15 + side) * 2))
        pygame.draw.line(surf, k, (x + side * 8, top + 5), hd, 6)
        pygame.draw.line(surf, SKIN, (x + side * 8, top + 5), hd, 4)
        pygame.draw.circle(surf, SKIN, hd, 3)
    pygame.draw.rect(surf, k, (x - 10, top, 20, 21), border_radius=2)
    for i in range(6):
        surf.fill((22, 22, 24) if i % 2 else (245, 245, 245), (x - 9 + i * 3, top + 1, 3, 19))
    hy = top - 7
    pygame.draw.circle(surf, k, (x, hy), 9)
    pygame.draw.circle(surf, SKIN, (x, hy), 8)
    pygame.draw.ellipse(surf, (74, 48, 28), (x - 8, hy - 9, 16, 8))
    for ex in (-4, 2):
        surf.fill((20, 20, 24), (x + ex, hy - 1, 2, 2))
    if sing > 0.05:
        pygame.draw.ellipse(surf, (90, 20, 26), (x - 3, hy + 2, 6, 2 + int(sing * 4)))
    else:
        surf.fill((160, 70, 60), (x - 2, hy + 4, 5, 1))
    # l'echarpe : autour du cou, puis un long pan qui claque au vent
    pygame.draw.rect(surf, k, (x - 8, top - 2, 16, 6), border_radius=2)
    for i in range(5):
        surf.fill((245, 245, 245) if i % 2 else (22, 22, 24), (x - 7 + i * 3, top - 1, 3, 4))
    pts = []
    for i in range(15):
        pts.append((x - 6 - i * 3, top + 1 - i * 0.7 + math.sin(t * 0.22 - i * 0.55) * (0.5 + i * 0.45)))
    pygame.draw.polygon(surf, (255, 214, 70), [(px, py - 5) for px, py in pts] + [(px, py + 5) for px, py in reversed(pts)])
    for i in range(14):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        pygame.draw.polygon(surf, (245, 245, 245) if (i // 2) % 2 else (22, 22, 24), [(x0, y0 - 3), (x1 - 1, y1 - 3), (x1 - 1, y1 + 3), (x0, y0 + 3)])


def make_screen(kind, t, font, small, k=0.0):
    """Ce qu'affiche l'ecran geant : drapeau, carte, Atomium, Manneken-Pis, stade du Pays de Charleroi."""
    w, h = SCREEN.size
    s = pygame.Surface((w, h))
    if kind in ("drapeau", "carte"):
        for i, c in enumerate(((24, 22, 24), (252, 212, 40), (226, 38, 48))):
            for x in range(i * w // 3, (i + 1) * w // 3 + 1, 2):
                q = math.sin(x * 0.045 - t * 0.07)
                f = 0.82 + 0.18 * q if kind == "drapeau" else 0.26
                s.fill([int(v * f) for v in c], (x, 0, 2, h))
    if kind == "carte":
        ox, oy = 30, 6
        pts = [(ox + (lo - 2.5) * 33, oy + (51.52 - la) * 38) for lo, la in BELGIUM]
        pygame.draw.polygon(s, (14, 14, 18), [(x + 2, y + 3) for x, y in pts])
        clip = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.polygon(clip, (255, 255, 255, 255), pts)
        tri = pygame.Surface((w, h), pygame.SRCALPHA)
        for i, c in enumerate(((40, 38, 42), (252, 212, 40), (226, 38, 48))):
            tri.fill(c, (ox + i * 43, 0, 44, h))
        tri.blit(clip, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        s.blit(tri, (0, 0))
        pygame.draw.polygon(s, (255, 255, 255), pts, 2)
        cx, cy = int(ox + (4.44 - 2.5) * 33), int(oy + (51.52 - 50.41) * 38)
        pygame.draw.circle(s, (255, 255, 255), (cx, cy), 4 + (t // 8) % 4, 1)
        pygame.draw.circle(s, (20, 20, 24), (cx, cy), 3)
        pygame.draw.circle(s, (255, 255, 255), (cx, cy), 2)
        lab = small.render("Charleroi", False, (255, 255, 255))
        s.fill((20, 20, 24), (cx - 58, cy + 6, lab.get_width() + 6, 12))
        s.blit(lab, (cx - 55, cy + 6))
    elif kind == "atomium":
        for y in range(h):
            s.fill((60 + y, 110 + y, 190 + y // 2), (0, y, w, 1))
        s.fill((70, 130, 70), (0, h - 8, w, 8))
        # un cube pose sur un sommet : neuf boules reliees par des tubes
        a = t * 0.012
        P = [(0, 0, 0)]
        for q in range(3):
            P.append((math.cos(a + q * 2.0944) * 0.943, 0.333, math.sin(a + q * 2.0944) * 0.943))
            P.append((math.cos(a + 1.0472 + q * 2.0944) * 0.943, -0.333, math.sin(a + 1.0472 + q * 2.0944) * 0.943))
        P += [(0, 1, 0), (0, -1, 0)]
        xy = [(w / 2 + x * 34, h / 2 - 2 - y * 31) for x, y, z in P]
        for i in range(9):
            for j in range(i):
                d = math.dist(P[i], P[j])
                if abs(d - 1.1547) < 0.02 or (j == 0 and i):
                    pygame.draw.line(s, (120, 130, 146), xy[i], xy[j], 3)
        for i in (1, 3, 5):
            pygame.draw.line(s, (120, 130, 146), xy[2], (xy[2][0], h - 8), 1)
        pygame.draw.line(s, (120, 130, 146), xy[8], (w / 2, h - 6), 5)
        for i in sorted(range(9), key=lambda q: P[q][2]):
            r = 9 + int(P[i][2] * 1.5)
            c = (int(xy[i][0]), int(xy[i][1]))
            pygame.draw.circle(s, (70, 78, 94), c, r + 1)
            pygame.draw.circle(s, (176, 186, 204), c, r)
            pygame.draw.circle(s, (226, 234, 246), (c[0] - 2, c[1] - 3), r // 2)
            pygame.draw.circle(s, (255, 255, 255), (c[0] - 3, c[1] - 4), 1)
    elif kind == "manneken":
        for y in range(0, h, 8):  # la niche de la rue de l'Etuve
            s.fill((150, 136, 116), (0, y, w, 8))
            s.fill((122, 108, 90), (0, y, w, 1))
            for x in range((y // 8 % 2) * 11, w, 22):
                s.fill((122, 108, 90), (x, y, 1, 8))
        cx = w // 2 - 14
        pygame.draw.rect(s, (92, 80, 68), (cx - 26, 8, 52, 72), border_top_left_radius=26, border_top_right_radius=26)
        pygame.draw.rect(s, (62, 54, 48), (cx - 22, 12, 44, 68), border_top_left_radius=22, border_top_right_radius=22)
        s.fill((176, 164, 146), (cx - 16, 68, 32, 8))
        s.fill((196, 184, 166), (cx - 12, 63, 24, 5))
        br, hi = (96, 72, 44), (150, 116, 74)
        for sx in (-6, 1):
            pygame.draw.rect(s, br, (cx + sx, 51, 5, 12))
            s.fill(hi, (cx + sx + 1, 52, 1, 9))
        for i in range(6):  # il porte son costume de supporter zebre
            s.fill((245, 245, 245) if i % 2 else (26, 26, 28), (cx - 9 + i * 3, 35, 3, 17))
        pygame.draw.line(s, br, (cx - 9, 37), (cx - 13, 46), 4)
        pygame.draw.line(s, br, (cx + 8, 38), (cx + 5, 48), 4)
        pygame.draw.circle(s, br, (cx, 27), 8)
        for i in range(6):
            pygame.draw.circle(s, hi, (cx - 6 + i * 3 - (i > 3), 21 + abs(i - 3) // 2), 2)
        s.fill((40, 28, 18), (cx - 3, 27, 2, 2))
        s.fill((40, 28, 18), (cx + 3, 27, 2, 2))
        pygame.draw.line(s, (40, 28, 18), (cx - 1, 31), (cx + 3, 31))
        for i in range(20):  # le jet d'eau
            u = ((i * 5 + t * 2) % 100) / 100.0
            s.fill((190, 230, 255) if i % 3 else (255, 255, 255), (int(cx + 6 + u * 56), int(49 - 16 * u + 52 * u * u), 2, 2))
        pygame.draw.ellipse(s, (120, 180, 220), (cx + 44, h - 7, 44, 8))
        pygame.draw.ellipse(s, (200, 235, 255), (cx + 52, h - 6, 28, 4), 1)
    elif kind == "stade":
        s.fill((16, 12, 44))
        for i in range(16):  # des rayons d'or qui tournent
            a = i * math.pi / 8 + t * 0.01
            c = (96, 66, 30) if i % 2 else (56, 38, 74)
            pygame.draw.polygon(s, c, [(w / 2, h * 0.62), (w / 2 + math.cos(a) * 180, h * 0.62 + math.sin(a) * 180),
                                       (w / 2 + math.cos(a + 0.24) * 180, h * 0.62 + math.sin(a + 0.24) * 180)])
        big = pygame.Surface((300, 176), pygame.SRCALPHA)
        draw_stadium(big, 70, 176, t, small)
        z = 0.44 + 0.09 * clamp(k, 0, 1)
        img = pygame.transform.scale(big, (int(300 * z), int(176 * z)))
        s.blit(img, img.get_rect(midbottom=(w // 2, h - 4)))
        s.fill((60, 130, 60), (0, h - 5, w, 5))
        for i in range(26):  # des etincelles
            x, y = (i * 53 + 17) % w, (i * 37 + t // 3) % h
            q = (t + i * 13) % 50
            if q < 12:
                n = 2 if q in range(3, 9) else 1
                s.fill((255, 246, 190), (x - n, y, n * 2 + 1, 1))
                s.fill((255, 246, 190), (x, y - n, 1, n * 2 + 1))
        if k > 0.15 and (t // 10) % 6:
            lab = font.render("CHARLEROI", False, (255, 226, 90))
            sh = font.render("CHARLEROI", False, (40, 16, 10))
            s.blit(sh, sh.get_rect(center=(w // 2 + 1, 9)))
            s.blit(lab, lab.get_rect(center=(w // 2, 8)))
    for y in range(0, h, 3):  # les lignes de l'ecran a leds
        s.fill((0, 0, 0), (0, y, w, 1), special_flags=pygame.BLEND_RGB_ADD)
    return s


class AnthemStage(StageBase):
    name = "Niveau 21 - La Brabançonne"
    tips = ["21 juillet : chante l'hymne national devant le roi et la reine !",
            "Tape chaque LETTRE EN GRAS au moment où elle est chantée,",
            "quand le cercle se referme sur elle.",
            "Attention : à 10 fautes, c'est raté !"]
    HIT = 0.34        # tolerance, en secondes
    MAX_BAD = 10
    HOLDS = (199, 299, 439, 589, 689, 789)  # la fin de chaque discours : on attend ENTREE

    def __init__(self, game):
        super().__init__(game)
        self.pos = -1.2   # secondes depuis le debut du morceau
        self.last_tick = None
        self.chan = None
        self.bad = self.good = 0
        self.fail = 0
        self.end = 0
        self.oops = 0
        self.sing = 0.0
        self.boom = []
        self.notes = []   # les lettres a taper, dans l'ordre
        for li, line in enumerate(SONG):
            for si, (txt, q, hit) in enumerate(line):
                if hit >= 0:
                    self.notes.append({"line": li, "syl": si, "k": txt[hit].lower(), "t": self.sec(q), "st": 0})
        self.fans = [(self.rnd.randrange(3), self.rnd.randrange(60)) for _ in range(60)]
        self.gille = sprite(GILLE, PAL_GILLE, 21)
        self.stars = [(self.rnd.randrange(W), self.rnd.randrange(96)) for _ in range(50)]
        game.audio.set_music(0)

    @staticmethod
    def sec(q):
        return (q + SONG_INTRO) * SONG_STEP

    def close(self):
        if self.chan:
            self.chan.stop()
            self.chan = None

    def pause(self, on):
        if self.chan:
            (self.chan.pause if on else self.chan.unpause)()
        self.last_tick = None

    # ------------------------------------------ le jeu
    def mistake(self, text):
        self.bad += 1
        self.oops = 26
        self.pop(text, 246, 134, (255, 110, 100), 40)
        self.g.audio.play("wrong")
        if self.bad >= self.MAX_BAD:
            self.close()
            self.fail = 1
            self.g.audio.play("die")

    def clock(self):
        """L'heure de la chanson : la vraie horloge quand on joue, une image = 1/60 s pour le robot."""
        now = pygame.time.get_ticks()
        dt = 1.0 / FPS
        if getattr(self.g, "realtime", False) and self.last_tick is not None:
            dt = (now - self.last_tick) / 1000.0
        self.last_tick = now
        before = self.pos
        self.pos += dt
        if before < 0 <= self.pos:
            self.pos = 0.0
            self.chan = self.g.audio.sing("chant_brabanconne")
        if dt > 0.6:  # l'onglet etait cache : les lettres passees pendant ce temps ne comptent pas
            for n in self.notes:
                if n["st"] == 0 and n["t"] < self.pos + 0.3:
                    n["st"] = 3

    def update(self, inp):
        self.tick()
        g = self.g
        self.oops = max(0, self.oops - 1)
        self.fireworks()
        if self.fail:
            self.fail += 1
            self.sing = 0
            return "dead" if self.fail > 170 else None
        if self.end:
            return self.finale(inp)
        self.clock()
        p = self.pos
        q = p / SONG_STEP - SONG_INTRO
        cur = next((s[1] for line in reversed(SONG) for s in reversed(line) if s[1] <= q), None)
        self.sing = clamp(1 - (q - cur) / 9.0, 0, 1) * (0.6 + 0.4 * abs(math.sin(p * 9))) if cur is not None and q < SONG_END else 0.0
        for n in self.notes:
            if n["st"] == 0 and p > n["t"] + self.HIT:
                n["st"] = 2
                self.mistake("Raté !")
                if self.fail:
                    return None
        for ch in inp.typed:
            c = ch.lower()
            n = next((n for n in self.notes if n["st"] == 0), None)
            if n is None or n["t"] - p > 1.3:
                continue  # entre deux phrases, on ne punit pas
            if c == n["k"] and abs(n["t"] - p) <= self.HIT:
                n["st"] = 1
                self.good += 1
                off = abs(n["t"] - p)
                self.pop("PARFAIT !" if off < 0.13 else "Bien !", 246, 134, (255, 226, 90) if off < 0.13 else (150, 240, 150), 34)
                if self.good % 6 == 0:
                    g.add_beer(1)
            elif c == n["k"]:
                self.mistake("Trop tôt !")
            else:
                self.mistake("Fausse note !")
            if self.fail:
                return None
        if q > SONG_END + 6:
            self.end = 1
            g.audio.play("crowd")
            g.audio.play("clear")
        return None

    def finale(self, inp):
        """Ovation, medaille, adoubement, puis l'alerte."""
        g = self.g
        stop = next((s for s in self.HOLDS if s >= self.end), None)
        if (inp.start_pressed or inp.space_pressed) and self.end > 20 and stop:
            self.end = stop + 1  # on passe a la suite
            g.audio.play("block")
        elif self.end != stop:
            self.end += 1
        else:
            return None  # le discours reste affiche
        e = self.end
        if e in (60, 130):
            g.audio.play("crowd")
        if e == 330 or e == 370:
            g.audio.play("bell")
        if e == 440:
            g.audio.play("power")
            g.add_beer(5)
            self.spray(192, 92, (255, 214, 70), 30, 3)
        if e == 590:
            g.audio.play("siren")
        return "clear" if e > 789 else None

    def fireworks(self):
        rate = 16 if self.end and self.end < 590 and self.end not in self.HOLDS else 70 if self.pos > self.sec(330) else 120
        if not self.fail and self.t % rate == 5 and not self.end > 590:
            side = self.rnd.random()
            x = self.rnd.randrange(8, 92) if side < 0.5 else self.rnd.randrange(292, 376)
            col = self.rnd.choice([(255, 220, 80), (255, 90, 90), (250, 250, 250), (120, 200, 255), (140, 255, 150)])
            self.boom.append([x, self.rnd.randrange(24, 66), 0, col])
            if self.end:
                self.g.audio.play("boom" if self.t % 3 == 0 else "hit")
        for b in self.boom:
            b[2] += 1
        self.boom = [b for b in self.boom if b[2] < 64]

    # ------------------------------------------ dessin
    def screen_kind(self):
        if self.end:
            return "stade", 1.0
        q = self.pos / SONG_STEP - SONG_INTRO
        if q < 78:
            return "drapeau", 0
        if q < 138:
            return "carte", 0
        if q < 201:
            return "atomium", 0
        if q < 301:
            return "manneken", 0
        return "stade", (q - 301) / 90.0

    def draw_crowd(self, surf):
        """Les deux tribunes : Gilles de Binche et supporters zebres."""
        joy = 0.32 if self.end else 0.11
        i = 0
        for r in range(4):
            y = 92 + r * 17
            for side in (0, 1):
                x0 = 0 if side == 0 else 292
                pygame.draw.rect(surf, (52 + r * 8, 54 + r * 8, 76 + r * 8), (x0, y + 8, 92, 18))
                for c in range(4):
                    kind, ph = self.fans[i % len(self.fans)]
                    i += 1
                    if side == 0 and r > 1 and c > 0:
                        continue  # la place de Thomas et de son echarpe
                    x = x0 + 12 + c * 23 + (r % 2) * 6 - 4
                    yy = y + 8 - int(abs(math.sin(self.t * joy + ph)) * (5 if self.end else 2))
                    if (c + r) % 2 == 0:
                        surf.blit(self.gille, (x - 10, yy - 22))
                    else:
                        for q in range(5):
                            surf.fill((22, 22, 24) if q % 2 else (245, 245, 245), (x - 6 + q * 3, yy - 6, 3, 11))
                        if self.end or (ph + self.t // 40) % 5 == 0:
                            for sx in (-1, 1):
                                pygame.draw.line(surf, SKIN, (x + sx * 7, yy - 3), (x + sx * 9, yy - 15), 2)
                        pygame.draw.circle(surf, (24, 20, 22), (x + 1, yy - 11), 6)
                        pygame.draw.circle(surf, (SKIN, (205, 160, 120), (150, 105, 75))[kind], (x + 1, yy - 11), 5)
                        surf.fill(((110, 62, 30), (35, 30, 30), (215, 180, 90))[kind], (x - 4, yy - 17, 10, 4))
                        surf.fill((20, 20, 20), (x - 1, yy - 12, 1, 2))
                        surf.fill((20, 20, 20), (x + 3, yy - 12, 1, 2))
                        if self.sing > 0.2 and ph % 2:
                            surf.fill((110, 30, 30), (x, yy - 9, 3, 2))

    def draw(self, surf):
        g = self.g
        t = self.t
        for y in range(0, 156, 4):
            surf.fill((10 + y // 10, 12 + y // 9, 40 + y // 4), (0, y, W, 4))
        for i, (x, y) in enumerate(self.stars):
            if (t // 20 + i) % 7:
                surf.fill((200, 206, 230), (x, y, 1, 1))
        for x, y, a, col in self.boom:
            r = 4 + 30 * (1 - math.exp(-a / 14.0))
            f = max(0.0, 1 - a / 64.0)
            for q in range(18):
                an = q * math.tau / 18
                for m in (1.0, 0.62):
                    px, py = x + math.cos(an) * r * m, y + math.sin(an) * r * m + a * a * 0.006
                    if not SCREEN.inflate(6, 6).collidepoint(px, py):
                        surf.fill([int(c * f) for c in col], (int(px), int(py), 2, 2))
        self.draw_crowd(surf)
        # l'ecran geant et la scene
        kind, k = self.screen_kind()
        pygame.draw.rect(surf, (30, 30, 38), SCREEN.inflate(10, 10), border_radius=3)
        pygame.draw.rect(surf, (90, 92, 104), SCREEN.inflate(10, 10), 1, border_radius=3)
        surf.blit(make_screen(kind, t, g.font_m, g.font_s, k), SCREEN)
        for x in (96, 286):
            pygame.draw.line(surf, (60, 62, 74), (x, 114), (x, 132), 3)
        pygame.draw.polygon(surf, (96, 62, 40), [(104, 124), (280, 124), (300, 142), (84, 142)])
        for q in range(9):
            pygame.draw.line(surf, (78, 48, 30), (104 + q * 22, 124), (84 + q * 27, 142))
        surf.fill((120, 20, 36), (84, 142, 216, 14))
        for q in range(27):
            surf.fill(((24, 22, 24), (252, 212, 40), (226, 38, 48))[q % 3], (84 + q * 8, 142, 8, 3))
        beam = pygame.Surface((W, H), pygame.SRCALPHA)
        for x, c in ((110, (255, 240, 170, 26)), (274, (255, 240, 170, 26))):
            pygame.draw.polygon(beam, c, [(x, 14), (176, 138), (212, 138)])
        surf.blit(beam, (0, 0))
        e = self.end
        up = e > 0  # le roi et la reine se levent
        stage = 215 <= e  # le roi monte sur scene
        fear = e > 590
        jump = int(abs(math.sin(t * 0.2)) * 6) if up and e < 200 else 0
        kneel = 230 < e < 440
        draw_front_hero(surf, 192, 139 - jump, t, self.sing if not up else (0.7 if e < 200 else 0), mic=not stage, kneel=kneel, knight=e >= 440)
        draw_scarf_fan(surf, 74, 156 - jump, t, self.sing if not up else (0.8 if e < 200 else 0))
        sad = self.fail > 0 or self.oops > 0
        if stage:
            x = int(max(222, 330 - (e - 215) * 3.4))
            a = 1.3
            if 300 < e < 440:
                a = 0.25 + 1.0 * abs(math.cos((e - 300) * math.pi / 70.0)) if e < 420 else 1.3
            draw_royal(surf, x, 139, t, sword=a if 250 < e < 590 else None)
        else:
            draw_royal(surf, 318, 156, t, sit=not up, clap=up, sad=sad)
        draw_royal(surf, 354, 156, t, queen=True, sit=not up, clap=up and not fear, sad=sad or fear)
        if up and not fear:
            for q in range(40):
                x, y = (q * 71 + t) % W, (q * 47 + t * 2) % 156
                surf.fill(((24, 22, 24), (252, 212, 40), (226, 38, 48))[q % 3], (x, y, 3, 2))
        self.draw_panel(surf)
        self.draw_hud(surf, hearts=False)
        g.text(surf, "VIES %d" % g.lives, g.font_s, 50, 6, (255, 255, 255))
        x0 = W - 6 - self.MAX_BAD * 7
        g.text(surf, "Fautes", g.font_s, x0 - 42, 6, (255, 255, 255))
        for q in range(self.MAX_BAD):
            pygame.draw.rect(surf, (20, 18, 26), (x0 + q * 7, 5, 6, 10))
            surf.fill((240, 70, 60) if q < self.bad else (70, 72, 90), (x0 + q * 7 + 1, 6, 4, 8))
        self.draw_fx(surf)
        if self.fail:
            g.text(surf, "Trop de fautes !", g.font_b, W // 2, 76, (255, 110, 100), center=True)
            if self.fail > 20:
                draw_bubble(surf, g.font_s, ["Recommencez,", "je vous prie."], 300, 104, 318, 112)
        elif e:
            say = [(20, 200, ["VIVE LA BELGIQUE !"], 300, 104, 316, 110), (20, 200, ["VIVE LA BELGIQUE !"], 80, 104, 76, 114),
                   (236, 300, ["À genoux, champion."], 262, 88, 224, 96), (300, 440, ["Je te fais chevalier", "de Charleroi !"], 262, 88, 224, 96),
                   (440, 590, ["Et citoyen d'honneur belge.", "Voici ta médaille !"], 262, 88, 224, 96),
                   (590, 690, ["Majesté ! On attaque", "Charleroi à coups de soda !"], 80, 106, 76, 114),
                   (690, 790, ["Champion,", "à ton vélo !"], 262, 88, 224, 96)]
            for a, b, lines, x, y, tx, ty in say:
                if a <= e < b and self.live():
                    draw_bubble(surf, g.font_s, lines, x, y, tx, ty)

    def draw_panel(self, surf):
        """Le karaoke : la phrase en cours, ses lettres en gras, et la phrase suivante."""
        g = self.g
        surf.fill((14, 12, 26), (0, 156, W, 60))
        surf.fill((252, 212, 40), (0, 156, W, 1))
        if self.fail:
            return
        if self.end:
            txt = "Lettres réussies : %d sur %d" % (self.good, len(self.notes))
            g.text(surf, txt, g.font_m, W // 2, 174, (255, 230, 120), center=True)
            if self.end > 20 and (self.t // 20) % 3:
                g.text(surf, "ENTRÉE : continuer", g.font_m, W // 2, 198, (255, 255, 255), center=True)
            return
        q = self.pos / SONG_STEP - SONG_INTRO
        li = next((i for i, ln in enumerate(SONG) if q < ln[-1][1] + 7), len(SONG) - 1)
        line = SONG[li]
        font = g.font_big
        width = sum(font.size(s[0])[0] for s in line)
        x = (W - width) // 2
        y = 176
        balls = []
        rings = []
        for si, (txt, sq, hit) in enumerate(line):
            sung = q >= sq
            w = font.size(txt)[0]
            surf.blit(font.render(txt, False, (120, 190, 255) if sung else (205, 208, 222)), (x, y))
            balls.append((sq, x + min(w, font.size(txt.strip())[0]) // 2))
            if hit >= 0:
                n = next(n for n in self.notes if n["line"] == li and n["syl"] == si)
                lx = x + font.size(txt[:hit])[0]
                lw = font.size(txt[hit])[0]
                col = ((255, 222, 60), (90, 230, 110), (255, 80, 70), (150, 150, 160))[n["st"]]
                img = font.render(txt[hit], False, col)
                surf.fill((14, 12, 26), (lx, y, lw, font.get_height()))
                for dx in (0, 1):  # en gras
                    surf.blit(img, (lx + dx, y))
                surf.fill(col, (lx, y + font.get_height() - 3, lw + 1, 2))
                wait = n["t"] - self.pos
                if n["st"] == 0 and wait < 1.1:
                    rings.append((lx + lw // 2, y + font.get_height() // 2 - 1, wait))
            x += w
        for cx, cy, wait in rings[:1]:
            r = 10 + int(max(0.0, wait) * 24)
            near = abs(wait) <= self.HIT
            pygame.draw.circle(surf, (90, 255, 120) if near else (255, 222, 60), (cx, cy), r, 2)
        # la petite biere qui saute de syllabe en syllabe
        if q > line[0][1] - 8:
            a = next((b for b in reversed(balls) if b[0] <= q), (line[0][1] - 8, balls[0][1] - 30))
            b = next((b for b in balls if b[0] > q), (line[-1][1] + 7, balls[-1][1] + 14))
            u = clamp((q - a[0]) / max(1.0, b[0] - a[0]), 0, 1)
            surf.blit(g.art.beer, (int(a[1] + (b[1] - a[1]) * u) - 5, int(163 - 4 * u * (1 - u) * min(9, (b[0] - a[0]) * 3))))
        if li + 1 < len(SONG):
            nxt = "".join(s[0] for s in SONG[li + 1])
            g.text(surf, nxt, g.font_s, W // 2, 206, (130, 134, 156), center=True)

    def bot(self, inp):
        if self.end:
            inp.start_pressed = self.t % 60 == 0
            return
        for n in self.notes:
            if n["st"] == 0 and abs(n["t"] - self.pos) < 0.03:
                inp.typed.append(n["k"])
                break


# ================================================================== NIVEAU 22 : LA BATAILLE DES CANETTES
K_GROUND = 190


def make_belfry_street():
    """Le decor : Charleroi, son beffroi, ses facades de brique grise et rouge, ses terrils."""
    s = pygame.Surface((W, H))
    for y in range(0, K_GROUND, 3):
        s.fill((96 + y // 4, 92 + y // 5, 112 + y // 8), (0, y, W, 3))
    for x, h, w in ((40, 70, 90), (330, 84, 110)):
        pygame.draw.polygon(s, (74, 72, 84), [(x - w, K_GROUND), (x - 8, K_GROUND - h - 40), (x + 8, K_GROUND - h - 40), (x + w, K_GROUND)])
    rnd = random.Random(8)
    x = -6
    while x < W:
        w, h = rnd.randrange(30, 44), rnd.randrange(62, 88)
        c = rnd.choice([(128, 70, 58), (112, 62, 54), (126, 118, 114), (142, 84, 66), (104, 98, 100)])
        top = K_GROUND - 8 - h
        s.fill([v * 3 // 5 for v in c], (x, top - 1, w, h + 2))
        s.fill(c, (x + 1, top, w - 2, h))
        for y in range(top + 3, K_GROUND - 8, 4):
            s.fill([v * 9 // 10 for v in c], (x + 1, y, w - 2, 1))
        pygame.draw.polygon(s, (62, 64, 76), [(x, top), (x + 5, top - 12), (x + w - 5, top - 12), (x + w, top)])
        for fy in range(top + 8, K_GROUND - 34, 21):
            for fx in range(x + 6, x + w - 9, 12):
                s.fill((214, 210, 200), (fx - 1, fy - 1, 9, 14))
                s.fill((250, 222, 140) if rnd.random() < 0.3 else (52, 60, 78), (fx, fy, 7, 12))
        s.fill((48, 36, 34), (x + w // 2 - 5, K_GROUND - 26, 10, 18))
        x += w
    bx = 206  # le beffroi de l'hotel de ville
    s.fill((92, 74, 66), (bx - 14, 50, 28, K_GROUND - 58))
    s.fill((164, 132, 112), (bx - 13, 50, 26, K_GROUND - 58))
    for y in range(54, K_GROUND - 10, 6):
        s.fill((146, 114, 96), (bx - 13, y, 26, 1))
    for q in (-7, 0, 7):
        s.fill((74, 62, 62), (bx + q - 1, 74, 3, 60))
    s.fill((214, 200, 176), (bx - 16, 46, 32, 5))
    pygame.draw.circle(s, (40, 36, 40), (bx, 62), 7)
    pygame.draw.circle(s, (250, 246, 226), (bx, 62), 6)
    pygame.draw.line(s, (30, 30, 34), (bx, 62), (bx, 58))
    pygame.draw.line(s, (30, 30, 34), (bx, 62), (bx + 3, 63))
    pygame.draw.ellipse(s, (84, 136, 122), (bx - 13, 26, 26, 34), draw_top_left=True) if False else pygame.draw.polygon(s, (84, 136, 122), [(bx - 14, 46), (bx - 11, 34), (bx - 4, 27), (bx, 10), (bx + 4, 27), (bx + 11, 34), (bx + 14, 46)])
    pygame.draw.line(s, (120, 176, 158), (bx - 9, 42), (bx - 3, 29), 2)
    s.fill((118, 114, 116), (0, K_GROUND - 8, W, 8))
    s.fill((150, 146, 146), (0, K_GROUND - 8, W, 2))
    s.fill((84, 80, 86), (0, K_GROUND, W, H - K_GROUND))
    for y in range(K_GROUND, H, 6):  # les paves
        for x in range((y // 6 % 2) * 6 - 6, W, 12):
            s.fill((100, 96, 102), (x, y, 10, 4))
            s.fill((114, 110, 116), (x + 1, y, 8, 1))
    return s


CAN_FONT = {"S": ("111", "100", "111", "001", "111"), "O": ("111", "101", "101", "101", "111"), "D": ("110", "101", "101", "101", "110"),
        "A": ("111", "101", "111", "101", "101"), "C": ("111", "100", "100", "100", "111"), "R": ("111", "101", "110", "101", "101")}


def make_drink(word):
    """Une canette couchee (21x9), avec son nom ecrit dessus en toutes petites lettres."""
    s = pygame.Surface((21, 9), pygame.SRCALPHA)
    soda = word == "SODA"
    s.fill((26, 22, 28), (1, 0, 19, 9))
    s.fill((26, 22, 28), (0, 1, 21, 7))
    s.fill((196, 202, 212), (1, 1, 19, 7))
    s.fill((36, 84, 190) if soda else (250, 240, 206), (2, 1, 17, 7))
    if not soda:
        s.fill((226, 38, 48), (2, 1, 17, 1))
    else:
        s.fill((110, 160, 240), (2, 1, 17, 1))
    for i, ch in enumerate(word):
        for y, row in enumerate(CAN_FONT[ch]):
            for x, bit in enumerate(row):
                if bit == "1":
                    s.fill((255, 255, 255) if soda else (30, 24, 26), (3 + i * 4, 2 + y, 1, 1) if x == 0 else (3 + i * 4 + x, 2 + y, 1, 1))
    return s


def draw_fan_shirt(surf, x, y, belgian):
    """Le t-shirt (14x15) : drapeau americain, ou drapeau belge."""
    surf.fill((26, 22, 28), (x - 8, y - 1, 16, 17))
    if belgian:
        for i, (w, c) in enumerate(((5, (30, 28, 32)), (4, (252, 212, 40)), (5, (226, 38, 48)))):
            surf.fill(c, (x - 7 + (0, 5, 9)[i], y, w, 15))
        return
    for i in range(8):
        surf.fill((206, 40, 52) if i % 2 == 0 else (248, 248, 250), (x - 7, y + i * 2, 14, 2 if i < 7 else 1))
    surf.fill((38, 58, 132), (x - 7, y, 8, 8))
    for i in range(6):
        surf.fill((255, 255, 255), (x - 6 + (i % 3) * 3 - (1 if i > 2 else 0) * 0, y + 2 + (i // 3) * 3, 1, 1))


def draw_can_man(surf, x, feet, t, look, belgian, face, pose, k, can):
    """Un visiteur en t-shirt drapeau (38 px de haut). pose : marche, lance, secoue, skate, assis, joie."""
    o = (26, 22, 28)
    skin = [SKIN, (150, 100, 70), (222, 170, 130), (108, 72, 52)][look % 4]
    hair = [(96, 58, 30), (30, 26, 28), (214, 176, 84), (150, 70, 36), (60, 44, 36)][look % 5]
    jean = [(58, 82, 140), (92, 84, 74), (50, 56, 78)][look % 3]
    if pose == "assis":
        feet += 0
        surf.fill(o, (x - 9, feet - 7, 24, 7))
        surf.fill(jean, (x - 8, feet - 6, 18, 5))
        surf.fill((240, 240, 240), (x + 10, feet - 6, 4, 5))
        top = feet - 21
    else:
        if pose == "skate":
            surf.fill(o, (x - 13, feet - 6, 27, 4))
            surf.fill((240, 150, 40), (x - 12, feet - 5, 25, 2))
            for q in (-8, 8):
                pygame.draw.circle(surf, o, (x + q, feet - 2), 2)
            feet -= 6
        hop = int(abs(math.sin(t * 0.25 + look)) * 6) if pose == "joie" else 0
        feet -= hop
        s = int(math.sin(t * 0.28 + look) * 4) if pose == "marche" else (5 if pose == "skate" else 0)
        for side in (-1, 1):
            fx = x + side * 3 + s * side
            pygame.draw.line(surf, o, (x + side * 3, feet - 13), (fx, feet - 3), 6)
            pygame.draw.line(surf, jean, (x + side * 3, feet - 13), (fx, feet - 3), 4)
            surf.fill(o, (fx - 3 + face, feet - 4, 7, 4))
            surf.fill((240, 240, 240), (fx - 2 + face, feet - 3, 5, 2))
        top = feet - 27
    draw_fan_shirt(surf, x, top, belgian)
    hy = top - 6
    if look % 2:  # cheveux longs
        surf.fill(o, (x - 7, hy - 3, 14, 12))
        surf.fill(hair, (x - 6, hy - 3, 12, 11))
    pygame.draw.circle(surf, o, (x, hy), 7)
    pygame.draw.circle(surf, skin, (x, hy), 6)
    pygame.draw.ellipse(surf, hair, (x - 6, hy - 7, 12, 6))
    if pose == "assis":
        for q in (-3, 2):
            surf.fill(o, (x + q, hy - 1, 3, 1))
        for q in range(3):
            a = t * 0.12 + q * 2.1
            surf.fill((255, 226, 90), (int(x + math.cos(a) * 10), int(hy - 11 + math.sin(a) * 3), 2, 2))
    else:
        surf.fill((20, 20, 24), (x - 3 + face * 2, hy - 1, 2, 2))
        surf.fill((20, 20, 24), (x + 1 + face * 2, hy - 1, 2, 2))
        if pose == "joie" or belgian:
            surf.fill((160, 40, 50), (x - 2 + face, hy + 3, 4, 2))
        else:
            surf.fill((120, 50, 50), (x - 2 + face, hy + 3, 4, 1))
    # les bras, et la canette dans la main
    sx, sy = x + face * 6, top + 4
    if pose == "lance":
        hand = (x - face * 9, top - 7) if k < 24 else (x + face * 15, top + 2)
    elif pose == "secoue":
        hand = (x + face * 13, top + 1 + (int(math.sin(t * 1.3) * 5) if k < 26 else 0))
    elif pose == "joie":
        hand = (x + face * 9, top - 11)
    elif pose == "assis":
        hand = (x + face * 9, top + 13)
    else:
        hand = (x + face * 11, top + 6)
    back = (x - face * 9, top - 9) if pose == "joie" else (x - face * 10, top + 12)
    for a, b in (((x - face * 6, sy), back), ((sx, sy), hand)):
        pygame.draw.line(surf, o, a, b, 5)
        pygame.draw.line(surf, skin, a, b, 3)
    if can is not None and not (pose == "lance" and k >= 24) and pose != "assis":
        img = pygame.transform.rotate(can, 90)
        surf.blit(img, img.get_rect(center=(int(hand[0]), int(hand[1]) - 4)))
    if pose == "secoue" and k >= 26:  # le jet de mousse
        for q in range(16):
            d = (q * 7 + t * 3) % 34
            surf.fill((226, 240, 255) if q % 3 else (150, 190, 250), (int(hand[0] + face * d), int(hand[1] - 8 + math.sin(q * 2.4) * d * 0.3), 3, 2))


def draw_soda_machine(surf, x, feet, t, belgian, shake, sign):
    """Le distributeur geant sur roulettes (58x92)."""
    o = (26, 22, 28)
    x += int(math.sin(t * 1.1) * 2) if shake else 0
    top = feet - 92
    body, dark = ((250, 212, 50), (206, 160, 20)) if belgian else ((44, 92, 200), (28, 62, 146))
    for q in (-20, 20):
        pygame.draw.circle(surf, o, (x + q, feet - 4), 5)
        pygame.draw.circle(surf, (150, 154, 166), (x + q, feet - 4), 2)
    pygame.draw.rect(surf, o, (x - 30, top, 60, 86), border_radius=5)
    pygame.draw.rect(surf, body, (x - 28, top + 2, 56, 82), border_radius=4)
    surf.fill(dark, (x + 20, top + 6, 6, 74))
    surf.fill(o, (x - 25, top + 5, 50, 17))
    big = pygame.transform.scale(sign, (sign.get_width() * 2, sign.get_height() * 2))
    surf.blit(big, big.get_rect(center=(x, top + 13)))
    surf.fill(o, (x - 25, top + 25, 40, 32))
    surf.fill((196, 226, 244), (x - 23, top + 27, 36, 28))
    for r in range(2):
        for c in range(4):
            can = pygame.transform.rotate(sign, 90)
            surf.blit(can, (x - 22 + c * 9, top + 28 + r * 14), (0, 4, 9, 13))
    # deux yeux lumineux et une fente qui crache les canettes
    ey = top + 41
    for q in (-13, 3):
        pygame.draw.circle(surf, o, (x + q, ey), 6)
        pygame.draw.circle(surf, (255, 255, 255), (x + q, ey), 5)
        surf.fill(o, (x + q - 3, ey - 1, 3, 4))
        if not belgian:
            pygame.draw.line(surf, o, (x + q - 6 * (1 if q > 0 else -1), ey - 7 + 0), (x + q + 5 * (1 if q > 0 else -1), ey - 5 - 3), 2)
    pygame.draw.rect(surf, o, (x - 24, top + 62, 38, 14), border_radius=3)
    pygame.draw.rect(surf, (120, 30, 40) if not belgian else (70, 40, 30), (x - 22, top + 64, 34, 10), border_radius=2)
    if belgian:
        for i, c in enumerate(((30, 28, 32), (252, 212, 40), (226, 38, 48))):
            surf.fill(c, (x - 28 + i * 19, top - 8, 18, 7))


class CansStage(StageBase):
    name = "Niveau 22 - La bataille des canettes"
    tips = ["Plus aucune arme ne marche : il te reste ton vélo et tes canettes !",
            "Flèches : rouler et sauter (BAS : se baisser)",
            "ESPACE : lancer une CARA    X : coup de vélo",
            "Touché par une CARA, l'adversaire passe dans ton équipe !"]
    WAVES = [["lance", "court", "lance"],
             ["court", "lance", "skate", "lance", "court"],
             ["skate", "lance", "court", "lance", "skate", "court", "lance"],
             ["lance", "court", "skate", "lance", "court", "lance", "skate", "court", "lance"],
             ["machine"]]
    TALK = [(["Chawlewoi ? Un twou à wats !"], 1),
            (["On a piwaté toutes vos awmes :", "plus wien ne mawche !"], 1),
            (["Il me reste mon vélo...", "et mes canettes de Cara !"], 0)]
    AMMO = 8
    TEAM = 5

    def __init__(self, game):
        super().__init__(game)
        self.rnd = random.Random(4)
        self.x, self.y, self.vx, self.vy = 120.0, 0.0, 0.0, 0.0
        self.face, self.wheel = 1, 0.0
        self.swing = self.inv = self.stagger = 0
        self.hit_ids = set()
        self.duck = False
        self.ammo, self.refill, self.toss = self.AMMO, 0, 0
        self.town = 5
        self.foes, self.mates, self.cans, self.rats = [], [], [], []
        self.wave, self.queue, self.wait, self.banner = -1, [], 60, 0
        self.talk, self.talk_t = 0, 0
        self.end = 0
        self.turned = self.uid = 0
        self.boss_x = None
        self.bg = make_belfry_street()
        self.soda, self.cara = make_drink("SODA"), make_drink("CARA")
        # le buste habituel du heros, mais avec la vareuse zebree
        small = game.art.torso
        w, h = small.get_size()
        self.torso = pygame.transform.scale(small, (w * 3 // 2, h * 3 // 2))
        for y in range(self.torso.get_height()):
            for x in range(self.torso.get_width()):
                r, gr, b, a = self.torso.get_at((x, y))
                if a and y >= len(P_HEAD) * 3 // 2 and r > 130 and ((gr < 70 and b < 80) or min(r, gr, b) > 200):
                    self.torso.set_at((x, y), (246, 246, 248) if x // 2 % 2 else (22, 22, 26))

    # ------------------------------------------ mise en place
    def spawn(self, kind, x=None):
        self.uid += 1
        self.foes.append({"kind": kind, "x": float(x if x is not None else W + (40 if kind == "machine" else 20)), "look": self.rnd.randrange(60),
                          "hp": 10 if kind == "machine" else 1, "pose": "skate" if kind == "skate" else "marche", "k": 0,
                          "cool": 50, "stun": 0, "hurt": 0, "id": self.uid, "act": 0, "stop": self.rnd.randrange(225, 335)})

    def next_wave(self):
        self.wave += 1
        self.banner = 100
        self.queue = list(self.WAVES[self.wave])
        self.wait = 60
        self.g.audio.play("horn")
        if self.wave in (2, 4):  # les rats de Charleroi sont avec nous
            self.rats.append({"x": -14.0, "gift": True, "say": 150})

    def harm(self, why):
        if self.inv or self.over or self.end:
            return
        self.hearts -= 1
        self.inv, self.stagger = 90, 12
        self.g.audio.play("hurt")
        self.g.shake = 6
        self.pop(why, self.x, K_GROUND - 50 - self.y, (255, 120, 110))
        if self.hearts <= 0:
            self.over = 1
            self.g.audio.play("die")

    def throw(self, x, y, vx, vy, mine):
        self.cans.append({"x": x, "y": y, "vx": vx, "vy": vy, "mine": mine})
        self.g.audio.play("swing")

    def lob(self, x, y, target, mine):
        """Un lancer en cloche qui retombe a peu pres sur la cible."""
        self.throw(x, y, clamp((target - x) / 48.0, -3.4, 3.4), -1.9, mine)

    def touch(self, f):
        """Une Cara vient de toucher f : il change de t-shirt et de camp."""
        g = self.g
        top = K_GROUND - 20
        self.spray(f["x"], top, (255, 250, 230), 8)
        if f["kind"] == "machine":
            f["hp"] -= 1
            f["hurt"] = 12
            g.audio.play("block")
            if f["hp"] <= 0:
                self.foes.remove(f)
                self.boss_x = f["x"]
                self.pop("Elle est belge !", f["x"], 90, (255, 226, 90), 120)
                for c in ((30, 28, 32), (252, 212, 40), (226, 38, 48)):
                    self.spray(f["x"], top - 30, c, 24, 3)
                g.audio.play("power")
            return
        self.foes.remove(f)
        self.turned += 1
        g.score += 1
        for c in ((30, 28, 32), (252, 212, 40), (226, 38, 48)):
            self.spray(f["x"], top, c, 8)
        self.pop(self.rnd.choice(["Santé !", "Vive la Belgique !", "Je suis des vôtwes !"]), f["x"], K_GROUND - 52, (255, 226, 90), 50)
        g.audio.play("beer")
        if self.turned % 3 == 0:
            g.add_beer(1)
        self.mates.append({"x": f["x"], "look": f["look"], "joy": 55, "k": 0, "cool": 60 + self.rnd.randrange(80), "face": 1, "go": False})
        active = [m for m in self.mates if not m["go"]]
        if len(active) > self.TEAM:  # l'equipe est complete : le plus ancien va boire un verre en ville
            active[0]["go"] = True

    # ------------------------------------------ le jeu
    def update(self, inp):
        self.tick()
        g = self.g
        if self.over:
            self.over += 1
            return "dead" if self.over > 110 else None
        if self.end:
            self.end += 1
            if self.end % 40 == 1 and self.end < 200:
                g.audio.play("crowd")
            for m in self.mates:
                m["joy"] = 60
            return "clear" if self.end > 300 else None
        if self.talk < len(self.TALK):  # la dispute : chaque phrase attend ENTREE
            self.talk_t += 1
            if self.talk_t > 8 and (inp.start_pressed or inp.space_pressed):
                self.talk += 1
                self.talk_t = 0
                g.audio.play("block")
            return None
        self.banner = max(0, self.banner - 1)
        self.inv = max(0, self.inv - 1)
        self.stagger = max(0, self.stagger - 1)
        self.toss = max(0, self.toss - 1)
        self.ride(inp)
        if self.queue:
            self.wait -= 1
            if self.wait <= 0:
                self.spawn(self.queue.pop(0))
                self.wait = max(70, 125 - self.wave * 14)
        elif not self.foes:
            if self.wave + 1 < len(self.WAVES):
                self.next_wave()
            else:
                self.end = 1
                self.cans, self.pops = [], []
                g.add_beer(10)
                g.audio.play("clear")
                return None
        for f in list(self.foes):
            self.foe(f)
        for f in [f for f in self.foes if f["x"] < 12]:
            self.foes.remove(f)
            self.town -= 1
            g.audio.play("tilt")
            self.pop("Il est entré en ville !", 110, 90, (255, 120, 110), 80)
            if self.town <= 0:
                self.over = 1
        self.fly()
        self.friends()
        return None

    def ride(self, inp):
        g = self.g
        self.duck = inp.down and self.y == 0
        d = int(bool(inp.right)) - int(bool(inp.left))
        if self.stagger:
            d = 0
        self.vx += clamp(d * 2.5 - self.vx, -0.35, 0.35)
        self.x = clamp(self.x + self.vx, 24, W - 74)
        self.wheel += self.vx * 0.2 * self.face
        if d and not self.swing:
            self.face = d
        if inp.up_pressed and self.y == 0 and not self.stagger:
            self.vy = 5.4
            g.audio.play("jump")
        if self.vy or self.y > 0:
            self.y += self.vy
            self.vy -= 0.32
            if self.y <= 0:
                self.y = self.vy = 0.0
        if self.ammo < self.AMMO:
            self.refill += 1
            if self.refill >= 75:
                self.refill = 0
                self.ammo += 1
        if inp.space_pressed and not self.stagger:
            if self.ammo and not self.toss:
                self.ammo -= 1
                self.toss = 14
                self.throw(self.x + self.face * 8, K_GROUND - 34 - self.y, 4.3 * self.face + self.vx * 0.3, -0.6, True)
            elif not self.ammo:
                self.pop("Plus de Cara ! X : coup de vélo", self.x, 118, (255, 200, 120), 40)
        if inp.attack_pressed and not self.swing and not self.stagger:
            self.swing = 22
            self.hit_ids = set()
            g.audio.play("swing")
        if self.swing:
            self.swing -= 1
            if 5 <= self.swing <= 17:
                for f in list(self.foes):
                    big = 26 if f["kind"] == "machine" else 0
                    if f["id"] not in self.hit_ids and -8 - big < (f["x"] - self.x) * self.face < 36 + big and self.y < 34 + big:
                        self.hit_ids.add(f["id"])
                        self.ammo = min(self.AMMO, self.ammo + 2)
                        g.audio.play("hit")
                        self.spray(f["x"], K_GROUND - 20, (255, 255, 255), 7)
                        if f["kind"] == "machine":
                            self.touch(f)
                        else:  # il tombe assis, et lache ses canettes
                            f["stun"], f["pose"], f["k"] = 120, "marche", 0
                            f["x"] = min(W - 12.0, f["x"] + 24 * self.face)
                            self.pop("+2 Cara", f["x"], K_GROUND - 46, (255, 240, 180), 40)
                for c in self.cans:  # la roue renvoie les sodas au loin
                    if not c["mine"] and abs(c["x"] - self.x - self.face * 14) < 24 and abs(c["y"] - (K_GROUND - 24 - self.y)) < 28:
                        c["x"] = -999
                        self.spray(self.x + self.face * 18, K_GROUND - 28 - self.y, (150, 190, 250), 8)
                        g.audio.play("block")

    def foe(self, f):
        g = self.g
        f["hurt"] = max(0, f["hurt"] - 1)
        f["cool"] = max(0, f["cool"] - 1)
        if f["stun"]:
            f["stun"] -= 1
            return
        near = abs(self.x - f["x"])
        side = -1 if self.x < f["x"] else 1
        kind = f["kind"]
        if kind == "lance":
            if f["pose"] == "lance":
                f["k"] += 1
                if f["k"] == 24:
                    self.lob(f["x"] + side * 8, K_GROUND - 32.0, self.x, False)
                if f["k"] > 42:
                    f["pose"], f["k"], f["cool"] = "marche", 0, 110
                    f["act"] += 1
                    if f["act"] % 2 == 0:  # il avance un peu vers la ville
                        f["stop"] -= 45
            elif f["x"] > f["stop"]:
                f["x"] -= 0.8
            elif not f["cool"]:
                f["pose"], f["k"] = "lance", 0
        elif kind == "court":
            if f["pose"] == "secoue":
                f["k"] += 1
                if 27 <= f["k"] <= 40 and near < 44 and (self.x - f["x"]) * f["dir"] > -6 and self.y < 24:
                    self.harm("Splash !")
                if f["k"] == 26:
                    g.audio.play("splash")
                if f["k"] > 48:
                    f["pose"], f["k"], f["cool"] = "marche", 0, 70
            elif near < 36 and not f["cool"]:
                f["pose"], f["k"], f["dir"] = "secoue", 0, side
            else:
                f["x"] -= 1.0
        elif kind == "skate":
            f["x"] -= 1.9
            if near < 14 and self.y < 18:
                self.harm("Renversé !")
        elif kind == "machine":
            f["k"] += 1
            if f["x"] > 306:
                f["x"] -= 0.9
            elif not f["cool"]:
                act = f["act"] % 3
                f["act"] += 1
                if act == 0:
                    for q in range(3):
                        self.throw(f["x"] - 26, K_GROUND - 30.0 - q * 10, -1.7 - q * 0.75, -1.7, False)
                    f["cool"] = 130
                elif act == 1:  # une vague de mousse au ras du sol : il faut sauter
                    self.cans.append({"x": f["x"] - 30, "y": K_GROUND - 4.0, "vx": -2.4, "vy": 0, "mine": False, "foam": True})
                    g.audio.play("splash")
                    f["cool"] = 115
                else:
                    if len(self.foes) < 3:
                        self.spawn(self.rnd.choice(["court", "skate"]))
                    g.audio.play("horn")
                    f["cool"] = 110
            if near < 36 and not self.inv:
                self.vx = -3.0
                self.harm("Bousculé !")

    def fly(self):
        for c in list(self.cans):
            c["x"] += c["vx"]
            c["y"] += c["vy"]
            if c.get("foam"):
                if abs(c["x"] - self.x) < 13 and self.y < 10 and not self.inv:
                    self.harm("Glissade !")
                continue
            c["vy"] += 0.09
            if c["mine"]:
                for f in self.foes:
                    big = f["kind"] == "machine"
                    if f["x"] < W - 12 and abs(f["x"] - c["x"]) < (30 if big else 12) and c["y"] > K_GROUND - (88 if big else 42):
                        self.touch(f)
                        c["x"] = -999
                        break
            elif not self.inv:
                low = 27 if self.duck else 42
                y = K_GROUND - self.y
                if abs(c["x"] - self.x) < 12 and y - low < c["y"] < y:
                    self.harm("Un soda, beurk !")
                    self.spray(c["x"], c["y"], (150, 190, 250), 10)
                    c["x"] = -999
            if c["y"] > K_GROUND + 2 and c["x"] > -900:
                self.spray(c["x"], K_GROUND, (255, 244, 200) if c["mine"] else (150, 190, 250), 7)
                self.g.audio.play("stomp")
                c["x"] = -999
        self.cans = [c for c in self.cans if -30 < c["x"] < W + 40]

    def friends(self):
        """Les convertis attaquent les autres ; les rats apportent du ravitaillement."""
        team = [m for m in self.mates if not m["go"]]
        for i, m in enumerate(team):
            if m["joy"]:
                m["joy"] -= 1
                continue
            m["cool"] = max(0, m["cool"] - 1)
            if m["k"]:  # le geste du lancer
                m["k"] += 1
                if m["k"] == 24 and self.foes:
                    f = min(self.foes, key=lambda q: abs(q["x"] - m["x"]))
                    self.lob(m["x"] + m["face"] * 8, K_GROUND - 32.0, f["x"] + self.rnd.randint(-16, 16), True)
                if m["k"] > 42:
                    m["k"], m["cool"] = 0, 200 + self.rnd.randrange(90)
                continue
            f = min(self.foes, key=lambda q: abs(q["x"] - m["x"])) if self.foes else None
            want = clamp((f["x"] if f else 200) - 105, 95, 215) - i * 25 + 50
            m["walk"] = abs(want - m["x"]) > 4
            m["face"] = 1 if not f or f["x"] > m["x"] else -1
            if m["walk"]:
                m["x"] += clamp(want - m["x"], -1.1, 1.1)
            if f and not m["cool"] and abs(f["x"] - m["x"]) < 165 and f["x"] < W - 30:
                m["k"] = 1
        for m in self.mates:
            if m["go"]:
                m["joy"], m["walk"], m["face"] = 0, True, -1
                m["x"] -= 1.3
        self.mates = [m for m in self.mates if m["x"] > -20]
        for r in self.rats:
            r["say"] -= 1
            r["x"] += 1.5 if r["gift"] else -1.8
            if r["gift"] and (abs(r["x"] - self.x) < 12 or r["x"] > W - 20):
                r["gift"] = False
                self.g.audio.play("power")
                self.ammo = self.AMMO
                self.pop("Le plein de Cara !" + (" +1 coeur" if self.hearts < 3 else ""), self.x, 120, (255, 226, 90))
                self.hearts = min(3, self.hearts + 1)
        self.rats = [r for r in self.rats if r["x"] > -30]

    # ------------------------------------------ dessin
    def draw_hero(self, surf, x, feet):
        if self.inv and (self.inv // 4) % 2 and not self.over:
            return
        s = pygame.Surface((64, 64), pygame.SRCALPHA)
        dip = 5 if self.duck else 0
        draw_mullet(s, 26, 37 + dip, -1, self.t, min(2.5, 0.6 + abs(self.vx) * 0.6))
        draw_bike(s, 20, 47, self.wheel, 1, (200, 40, 40))
        draw_pedal_legs(s, (32, 48), (31, 57), self.wheel * 0.9)
        s = pygame.transform.scale(s, (96, 96))  # aussi grand que les autres
        s.blit(self.torso, (36, 46 + dip * 3 // 2))
        if self.toss:  # le bras qui lance
            a, b = (51, 63 + dip * 3 // 2), (68, 54 + dip * 3 // 2)
            pygame.draw.line(s, (26, 22, 28), a, b, 7)
            pygame.draw.line(s, SKIN, a, b, 5)
        ang = 0
        if self.over:
            ang = 90
        elif self.swing:  # le velo se cabre, puis la roue avant s'abat
            u = 1 - self.swing / 22.0
            ang = 55 * math.sin(min(1.0, u * 1.35) * math.pi)
        if ang:
            s = pygame.transform.rotate(s, ang)
        if self.face < 0:
            s = pygame.transform.flip(s, True, False)
        surf.blit(s, s.get_rect(center=(x + (self.face * 4 if self.swing else 0), feet - 45 + (20 if self.over else -int(abs(ang) * 0.12)))))
        if 5 <= self.swing <= 17:
            for q in range(3):
                pygame.draw.arc(surf, (255, 255, 255), (x + (4 if self.face > 0 else -46), feet - 58 + q, 42, 56), -0.6 if self.face > 0 else math.pi - 0.9, 0.9 if self.face > 0 else math.pi + 0.6, 1)

    def draw(self, surf):
        g = self.g
        t = self.t
        surf.blit(self.bg, (random.randint(-2, 2) if g.shake else 0, 0))
        feet = K_GROUND + 14
        shade = (62, 58, 66)
        draw_city_sign(surf, 38, feet - 2, g.font_s)
        for r in self.rats:
            x = int(r["x"])
            img = g.art.rat[(t // 8) % len(g.art.rat)]
            surf.blit(img, img.get_rect(midbottom=(x, feet + 6)))
            if r["gift"]:
                surf.blit(self.cara, (x - 10, feet - 12))
            if r["say"] > 0 and x > 0:
                draw_bubble(surf, g.font_s, ["Un trou à rats ? Oui, et fiers !"], x + 60, 140, x + 4, feet - 14)
        if self.boss_x is not None:
            draw_soda_machine(surf, int(self.boss_x), feet, t, True, False, self.cara)
        for m in self.mates:
            pose = "joie" if m["joy"] else "lance" if m["k"] else "marche" if m.get("walk") else "pause"
            pygame.draw.ellipse(surf, shade, (int(m["x"]) - 11, feet - 3, 22, 5))
            draw_can_man(surf, int(m["x"]), feet, t, m["look"], True, m["face"], pose, m["k"], self.cara)
        for f in self.foes:
            x = int(f["x"])
            if f["kind"] == "machine":
                draw_soda_machine(surf, x, feet, t, False, f["hurt"] or f["cool"] < 24, self.soda)
                continue
            pygame.draw.ellipse(surf, shade, (x - 11, feet - 3, 22, 5))
            fc = -1 if f["kind"] == "skate" or f["x"] > self.x or f["pose"] == "marche" else 1
            pose = "assis" if f["stun"] else "pause" if f["kind"] == "lance" and f["pose"] == "marche" and f["x"] <= f["stop"] else f["pose"]
            draw_can_man(surf, x, feet, t, f["look"], False, fc, pose, f["k"], self.soda)
        x = int(self.x)
        pygame.draw.ellipse(surf, shade, (x - 19, feet - 3, 38, 6))
        self.draw_hero(surf, x, feet - int(self.y) - (int(abs(math.sin(t * 0.2)) * 8) if self.end else 0))
        for c in self.cans:
            cx, cy = int(c["x"]), int(c["y"]) + 14
            if c.get("foam"):
                for q in range(7):
                    pygame.draw.circle(surf, (240, 248, 255) if q % 2 else (170, 205, 250), (cx - 9 + q * 3, feet - 2 - abs(int(math.sin(t * 0.3 + q) * 7))), 4)
            else:
                img = self.cara if c["mine"] else self.soda
                surf.blit(img, img.get_rect(center=(cx, cy)))
        self.draw_top(surf)
        self.draw_fx(surf)
        if self.talk < len(self.TALK) and self.live():
            lines, who = self.TALK[self.talk]
            for q, look in ((300, 7), (328, 2), (356, 16)):
                draw_can_man(surf, q, feet, t, look, False, -1, "joie" if who and q == 328 else "pause", 0, self.soda)
            if who:
                draw_bubble(surf, g.font_s, lines, 290, 142, 324, 154)
            else:
                draw_bubble(surf, g.font_s, lines, x + 40, 138, x + 6, 150)
            if (t // 20) % 3:
                g.text(surf, "ENTRÉE : continuer", g.font_m, W // 2, 34, (255, 226, 90), center=True)
        elif self.banner and not self.over:
            txt = "LA MACHINE À SODAS !" if self.wave == len(self.WAVES) - 1 else "VAGUE %d" % (self.wave + 1)
            g.text(surf, txt, g.font_big, W // 2, 60, (255, 226, 90), center=True)
        if self.over:
            g.text(surf, "Charleroi boit du soda..." if self.town <= 0 else "Noyé dans le soda !", g.font_big, W // 2, 70, (255, 110, 100), center=True)
        elif self.end and self.live():
            for q in range(60):
                surf.fill([(30, 28, 32), (252, 212, 40), (226, 38, 48)][q % 3], ((q * 71 + t) % W, (q * 47 + t * 2) % H, 3, 2))
            g.text(surf, "CHARLEROI EST SAUVÉE !", g.font_big, W // 2, 48, (255, 226, 90), center=True)
            g.text(surf, "Un trou à rats ? Maintenant, ils veulent tous y habiter !", g.font_s, W // 2, 70, (255, 255, 255), center=True)

    def draw_top(self, surf):
        g = self.g
        surf.fill((18, 16, 26), (0, 0, W, 20))
        self.draw_hud(surf)
        g.text(surf, "Charleroi", g.font_s, 160, 6, (255, 255, 255))
        for q in range(5):
            pygame.draw.rect(surf, (90, 200, 110) if q < self.town else (80, 60, 66), (214 + q * 9, 6, 7, 9))
        boss = next((f for f in self.foes if f["kind"] == "machine"), None)
        if boss:
            surf.fill((60, 30, 40), (272, 7, 104, 7))
            surf.fill((236, 70, 70), (272, 7, int(104 * boss["hp"] / 10.0), 7))
        elif self.wave >= 0:
            lab = "Vague %d / %d" % (self.wave + 1, len(self.WAVES))
            g.text(surf, lab, g.font_s, W - 6 - g.font_s.size(lab)[0], 6, (255, 255, 255))
        surf.blit(self.cara, (6, 24))  # les canettes en reserve
        for q in range(self.AMMO):
            surf.fill((26, 22, 28), (30 + q * 7, 24, 6, 9))
            surf.fill((255, 214, 70) if q < self.ammo else (84, 82, 92), (31 + q * 7, 25, 4, 7))

    def bot(self, inp):
        if self.talk < len(self.TALK):
            inp.start_pressed = self.t % 30 == 0
            return
        x = self.x
        for c in self.cans:
            if c["mine"] or (c["x"] - x) * c["vx"] > 0:
                continue
            d = abs(c["x"] - x)
            if (c.get("foam") and d < 34) or (d < 22 and c["y"] > K_GROUND - 34):
                inp.up_pressed = True
        for f in self.foes:
            if f["kind"] == "skate" and 0 < f["x"] - x < 34:
                inp.up_pressed = True
        if not self.foes:
            inp.left, inp.right = x > 170, x < 150
            return
        f = min(self.foes, key=lambda q: q["x"] if q["x"] < 110 else abs(q["x"] - x))
        d = f["x"] - x
        if abs(d) < 34 and f["kind"] != "machine":
            inp.attack_pressed = d * self.face > 0
        if abs(d) > 120 or d * self.face < 0:
            inp.right, inp.left = d > 0, d < 0
        elif abs(d) < 70:
            inp.right, inp.left = d < 0 and False, d > 0 and x > 40 and f["kind"] == "machine"
        if abs(d) < 140 and d * self.face > 0 and self.t % 26 == 0 and not f["stun"] or (f["stun"] and self.t % 20 == 0 and d * self.face > 0):
            inp.space_pressed = True


# ================================================================== NIVEAU 23 : LE PALAIS DU ROI
PAL_X, PAL_Y, PAL_C, PAL_W, PAL_H = 16, 24, 16, 22, 10
# ~ mer   ! tempete   . plaine   = riviere   ^ montagne   # hors carte
PAL_MAPS = [
    {"kind": "mer", "title": "1. LA MER", "to": ("Anvers", 7, 4), "unit": "bouées", "open": "~!",
     "help": ["Relie chaque port au port d'Anvers avec les flèches.", "Rejoins une ligne déjà posée pour économiser tes bouées.", "Traverser une tempête coûte 3 bouées !"],
     "from": [("Gênes", 10, 6, "marbre"), ("Lisbonne", 1, 8, "liège"), ("Stockholm", 12, 1, "fer"), ("Oslo", 10, 1, "bois")],
     "beers": [(5, 1), (0, 5), (12, 3)],
     "rows": ["~~~~~~~~^^^..~~.......",
              "~~~~~~~~^^...~~~~.....",
              "~~~..~~!~~~.~~~~......",
              "..~...~~~.~~~~........",
              "~~~~~~~...............",
              "~~!!..................",
              "~~~!!....^..~.........",
              "~.....^~~~~..~......~~",
              "~....~~~~.~~.~~..~....",
              "~~~~~~~..~~~~~~~~~~~~~"]},
    {"kind": "rail", "title": "2. LE RAIL", "to": ("Charleroi", 10, 6), "unit": "rails", "open": ".=^",
     "help": ["Le port est plein : tout part en train vers Charleroi !", "Un pont sur une rivière coûte 2 rails.", "Un tunnel dans les collines en coûte 3."],
     "from": [("Anvers", 10, 0, "marbre et bois"), ("Arlon", 18, 9, "ardoises"), ("Liège", 17, 3, "acier"), ("Tournai", 4, 4, "pierre bleue")],
     "beers": [(8, 2), (15, 4), (7, 6)],
     "rows": ["######....=....#######",
              "#.......==......######",
              ".......=..........####",
              "#.....=...........^###",
              "###..=..........=^^###",
              "#####........===^^^^##",
              "######.....==.^^^^^^##",
              "########....=^^^.^^###",
              "##########..=^^^^^^###",
              "#############^^^^..###"]},
    {"kind": "route", "title": "3. LA ROUTE", "to": ("Charleroi", 1, 4), "unit": "km de route", "open": ".=^",
     "help": ["Un palais sans banquet ? Jamais ! La nourriture vient de l'Est.", "Un pont coûte 2, une route de montagne coûte 3.", "Relie les quatre villes jusqu'à Charleroi."],
     "from": [("Bucarest", 18, 8, "maïs"), ("Budapest", 13, 7, "saucisses"), ("Varsovie", 14, 3, "patates"), ("Prague", 8, 5, "bière")],
     "beers": [(5, 4), (11, 5), (15, 7)],
     "rows": ["~~~~~.~~~~~~~~~.......",
              "~~~~..~.~~~~~~........",
              "~~.....=....=.........",
              "...=...=....=..=......",
              "...=..^^....=.........",
              "..=..^...^....^^^.....",
              "..=...^=....=^^^^^....",
              "..=^^^^.....=...^^^...",
              ".^^^^^^^....=....^^...",
              "^^^^^^~~....=======..."]}]
PAL_COST = {"~": 1, ".": 1, "=": 2, "!": 3, "^": 3}


def pal_center(c):
    return PAL_X + c[0] * PAL_C + 8, PAL_Y + c[1] * PAL_C + 8


def make_palace_map(m):
    """La carte dessinee une fois : mer, cotes arrondies, rivieres, montagnes."""
    s = pygame.Surface((W, H))
    rnd = random.Random(7)
    rows, n = m["rows"], PAL_C
    sea, land, out = (58, 118, 176), (150, 178, 104), (104, 112, 104)

    def at(x, y):
        return rows[int(clamp(y, 0, PAL_H - 1))][int(clamp(x, 0, PAL_W - 1))]
    s.fill((36, 32, 44))
    pygame.draw.rect(s, (196, 160, 88), (PAL_X - 3, PAL_Y - 3, PAL_W * n + 6, PAL_H * n + 6), border_radius=3)
    for y in range(PAL_H):
        for x in range(PAL_W):
            ch, r = at(x, y), pygame.Rect(PAL_X + x * n, PAL_Y + y * n, n, n)
            wet = ch in "~!"
            col = sea if wet else out if ch == "#" else land
            s.fill(col, r)
            for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):  # les coins des cotes sont arrondis
                around = [at(x + dx, y), at(x, y + dy), at(x + dx, y + dy)]
                if all((q in "~!") != wet for q in around):
                    other = sea if not wet else out if around[0] == "#" else land
                    cx, cy = (r.left if dx < 0 else r.right - 1), (r.top if dy < 0 else r.bottom - 1)
                    pygame.draw.polygon(s, other, [(cx, cy), (cx - dx * 7, cy), (cx, cy - dy * 7)])
    for y in range(PAL_H):
        for x in range(PAL_W):
            ch, (cx, cy) = at(x, y), pal_center((x, y))
            if ch == ".":
                for _ in range(3):
                    s.fill(rnd.choice([(134, 164, 92), (168, 190, 120), (110, 146, 82)]), (cx + rnd.randint(-7, 5), cy + rnd.randint(-7, 5), 2, 1))
            elif ch == "=":
                k = 0
                for dx, dy in DIRS4:
                    if 0 <= x + dx < PAL_W and 0 <= y + dy < PAL_H and at(x + dx, y + dy) in "=~":
                        pygame.draw.line(s, sea, (cx, cy), (cx + dx * 8, cy + dy * 8), 5)
                        k += 1
                for dx, dy in ((-1, 1), (1, 1), (-1, -1), (1, -1)):  # la riviere continue en biais
                    if 0 <= x + dx < PAL_W and 0 <= y + dy < PAL_H and at(x + dx, y + dy) == "=" and at(x + dx, y) not in "=~" and at(x, y + dy) not in "=~":
                        pygame.draw.line(s, sea, (cx, cy), (cx + dx * 8, cy + dy * 8), 6)
                        k += 1
                if k < 2:
                    pygame.draw.circle(s, sea, (cx, cy), 4)
                s.fill((120, 176, 220), (cx - 1, cy, 3, 1))
            elif ch == "^":
                for q, (ox, h) in enumerate(((-3, 8), (3, 11))):
                    pygame.draw.polygon(s, (112, 98, 84) if q else (132, 116, 98), [(cx + ox - 6, cy + 7), (cx + ox + 6, cy + 7), (cx + ox, cy + 7 - h)])
                    pygame.draw.polygon(s, (240, 244, 248), [(cx + ox - 2, cy + 10 - h), (cx + ox + 2, cy + 10 - h), (cx + ox, cy + 7 - h)])
            elif ch == "#":
                pygame.draw.line(s, (94, 100, 94), (cx - 6, cy + 5), (cx + 5, cy - 6))
    return s


def draw_king(surf, x, feet, t, mood="calme"):
    """Le roi du niveau 21, en plus grand : costume mauve, echarpe pourpre, lunettes, couronne (72 px)."""
    k = (30, 20, 34)
    mauve, dark, light, gold = (140, 84, 176), (108, 60, 142), (164, 108, 198), (255, 212, 64)
    b = int(math.sin(t * 0.06) * 1.2)
    base, top = feet, feet - 50 + b
    for sx in (-10, 1):  # les jambes
        pygame.draw.rect(surf, k, (x + sx, base - 20, 10, 19))
        pygame.draw.rect(surf, dark, (x + sx + 1, base - 20, 8, 17))
        surf.fill(mauve, (x + sx + 2, base - 20, 2, 16))
        pygame.draw.rect(surf, (24, 20, 24), (x + sx - 2, base - 4, 13, 4), border_radius=1)
        surf.fill((90, 84, 96), (x + sx, base - 4, 4, 1))
    pygame.draw.rect(surf, k, (x - 14, top, 28, 33), border_radius=4)  # la veste
    pygame.draw.rect(surf, mauve, (x - 13, top + 1, 26, 31), border_radius=4)
    pygame.draw.line(surf, light, (x - 12, top + 5), (x - 12, top + 28))
    pygame.draw.polygon(surf, (250, 250, 250), [(x - 4, top + 1), (x + 5, top + 1), (x + 1, top + 11)])
    pygame.draw.polygon(surf, (60, 40, 90), [(x - 1, top + 2), (x + 2, top + 2), (x + 1, top + 10)])
    pygame.draw.line(surf, (110, 8, 34), (x - 12, top + 4), (x + 11, top + 27), 9)  # l'echarpe pourpre
    pygame.draw.line(surf, (168, 16, 52), (x - 12, top + 4), (x + 11, top + 27), 6)
    pygame.draw.line(surf, (206, 50, 84), (x - 11, top + 3), (x + 12, top + 26), 1)
    for q in range(3):
        pygame.draw.circle(surf, (255, 214, 70), (x + 8, top + 8 + q * 5), 1)
    pygame.draw.circle(surf, (120, 80, 10), (x - 7, top + 21), 4)  # une decoration
    pygame.draw.circle(surf, (255, 214, 70), (x - 7, top + 21), 3)
    surf.fill((226, 38, 48), (x - 8, top + 14, 3, 4))
    joy = mood == "joie"
    for side in (-1, 1):  # les bras
        hand = (x + side * 20, top - 6 + int(math.sin(t * 0.2 + side) * 2)) if joy else (x + side * 16, top + 28)
        pygame.draw.line(surf, k, (x + side * 13, top + 6), hand, 9)
        pygame.draw.line(surf, dark, (x + side * 13, top + 6), hand, 7)
        pygame.draw.circle(surf, k, hand, 5)
        pygame.draw.circle(surf, SKIN, hand, 4)
    hy = top - 11
    pygame.draw.circle(surf, k, (x, hy), 13)
    pygame.draw.circle(surf, SKIN, (x, hy), 12)
    for ex in (-12, 9):  # les tempes grises
        surf.fill((120, 100, 84), (x + ex, hy - 7, 3, 9))
    for ex in (-5, 4):
        surf.fill((20, 20, 24), (x + ex - 1, hy - 1, 2, 1 if t % 150 < 6 else 3))
    pygame.draw.rect(surf, (60, 60, 70), (x - 9, hy - 3, 8, 7), 1)  # les lunettes
    pygame.draw.rect(surf, (60, 60, 70), (x + 1, hy - 3, 8, 7), 1)
    surf.fill((60, 60, 70), (x - 1, hy - 1, 2, 1))
    surf.fill((222, 150, 115), (x - 1, hy + 2, 3, 3))
    pygame.draw.lines(surf, (120, 50, 40), False, [(x - 4, hy + 6), (x - 2, hy + 8), (x + 2, hy + 8), (x + 4, hy + 6)], 1 if not joy else 2)
    crown = [(x - 12, hy - 7), (x - 14, hy - 21), (x - 7, hy - 14), (x, hy - 24), (x + 7, hy - 14), (x + 14, hy - 21), (x + 12, hy - 7)]
    pygame.draw.polygon(surf, gold, crown)
    pygame.draw.polygon(surf, (110, 70, 8), crown, 1)
    for q, c in ((-8, (220, 40, 60)), (-1, (60, 120, 230)), (6, (220, 40, 60))):
        surf.fill(c, (x + q, hy - 12, 3, 3))


def make_throne_room():
    """La salle du trone : colonnes, tapis rouge, tentures tricolores, portraits."""
    s = pygame.Surface((W, H))
    s.fill((206, 188, 150))
    for x in range(0, W, 24):
        s.fill((196, 176, 138), (x, 0, 2, 150))
    s.fill((150, 112, 70), (0, 118, W, 32))
    s.fill((120, 86, 54), (0, 117, W, 2))
    for x in (92, 176, 218):  # portraits : une frite, une biere, un mulet
        pygame.draw.rect(s, (90, 60, 30), (x - 1, 45, 32, 40))
        pygame.draw.rect(s, (236, 190, 70), (x, 46, 30, 38), 3)
        s.fill((70, 88, 92), (x + 3, 49, 24, 32))
    for q in range(5):
        s.fill((244, 196, 70), (98 + q * 4, 55 + q % 2 * 3, 3, 14))
    pygame.draw.polygon(s, (240, 236, 226), [(96, 66), (118, 66), (112, 79), (102, 79)])
    pygame.draw.rect(s, (236, 170, 40), (184, 58, 13, 20))
    s.fill((255, 252, 240), (183, 54, 15, 6))
    pygame.draw.rect(s, (236, 238, 244), (196, 62, 6, 10), 2)
    pygame.draw.circle(s, SKIN, (233, 64), 8)
    s.fill((112, 68, 34), (224, 60, 4, 18))
    pygame.draw.rect(s, (40, 90, 200), (225, 54, 16, 7), border_radius=3)
    s.fill((90, 54, 28), (230, 68, 9, 3))
    for x in (54, 142, 256, 352):  # colonnes
        pygame.draw.rect(s, (236, 230, 216), (x, 18, 18, 130))
        s.fill((210, 202, 186), (x + 12, 18, 4, 130))
        s.fill((250, 246, 236), (x + 3, 18, 2, 130))
        for y in (14, 144):
            pygame.draw.rect(s, (236, 190, 70), (x - 4, y, 26, 7), border_radius=2)
    for q, c in enumerate(((30, 28, 32), (252, 212, 40), (226, 38, 48))):  # la tenture belge derriere le trone
        s.fill(c, (286 + q * 16, 16, 16, 100))
        s.fill(tuple(int(v * 0.8) for v in c), (298 + q * 16, 16, 3, 100))
    s.fill((112, 92, 84), (0, 150, W, H - 150))
    for r in range(4):  # dalles
        y = 150 + r * r * 5 + r * 6
        pygame.draw.line(s, (94, 76, 70), (0, y), (W, y))
    for x in range(-10, 30):
        pygame.draw.line(s, (94, 76, 70), (CX + (x - 9) * 22, 150), (CX + (x - 9) * 40, H))
    pygame.draw.polygon(s, (170, 28, 42), [(0, 186), (W, 178), (W, 206), (0, 214)])
    pygame.draw.line(s, (236, 190, 70), (0, 188), (W, 180), 2)
    pygame.draw.line(s, (236, 190, 70), (0, 212), (W, 204), 2)
    pygame.draw.rect(s, (150, 128, 112), (268, 176, 92, 12))  # l'estrade et le trone
    pygame.draw.rect(s, (178, 154, 134), (264, 184, 100, 8))
    pygame.draw.rect(s, (30, 22, 28), (286, 84, 50, 94), border_top_left_radius=22, border_top_right_radius=22)
    pygame.draw.rect(s, (236, 190, 70), (288, 86, 46, 92), border_top_left_radius=21, border_top_right_radius=21)
    pygame.draw.rect(s, (150, 24, 44), (294, 93, 34, 84), border_top_left_radius=15, border_top_right_radius=15)
    return s


def make_royal_palace():
    """Le palais fini, en pierre bleue et en briques de Charleroi (216x122)."""
    s = pygame.Surface((216, 122), pygame.SRCALPHA)
    k, stone, brick = (52, 44, 52), (226, 222, 210), (164, 78, 58)
    pygame.draw.rect(s, k, (7, 51, 202, 71))
    pygame.draw.rect(s, brick, (8, 52, 200, 70))
    for y in range(54, 114, 4):
        for x in range(8 + (y // 4 % 2) * 4, 208, 8):
            s.fill((140, 62, 48), (x, y, 1, 3))
        s.fill((146, 66, 50), (8, y + 3, 200, 1))
    s.fill((150, 156, 166), (4, 110, 208, 12))  # le socle en pierre bleue
    s.fill((178, 184, 192), (4, 110, 208, 2))
    for y in (50, 80):
        s.fill(k, (4, y - 1, 208, 6))
        s.fill(stone, (5, y, 206, 4))
    for x in list(range(16, 76, 20)) + list(range(146, 206, 20)):  # les fenetres
        for y, h in ((58, 18), (89, 17)):
            pygame.draw.rect(s, stone, (x - 2, y - 2, 13, h + 4))
            pygame.draw.rect(s, (70, 92, 124), (x, y, 9, h))
            s.fill((255, 232, 150), (x, y + h // 2, 9, h - h // 2))
            s.fill(stone, (x + 4, y, 1, h))
            s.fill(stone, (x, y + h // 2 - 1, 9, 1))
    pygame.draw.rect(s, k, (75, 41, 66, 81))  # le corps central, colonnes et fronton
    pygame.draw.rect(s, stone, (76, 42, 64, 80))
    pygame.draw.polygon(s, k, [(70, 43), (146, 43), (108, 22)])
    pygame.draw.polygon(s, (240, 236, 226), [(74, 42), (142, 42), (108, 24)])
    pygame.draw.circle(s, (236, 190, 70), (108, 36), 5)
    for x in range(80, 137, 13):
        pygame.draw.rect(s, (246, 242, 232), (x, 48, 6, 62))
        s.fill((196, 190, 176), (x + 4, 48, 2, 62))
    for x in (88, 101, 114, 127):
        s.fill((70, 92, 124), (x, 54, 4, 20))
    pygame.draw.rect(s, (92, 50, 30), (99, 86, 19, 36), border_top_left_radius=9, border_top_right_radius=9)
    s.fill((236, 190, 70), (107, 86, 2, 36))
    pygame.draw.rect(s, stone, (94, 78, 29, 5))
    for x0 in (4, 146):  # les toits d'ardoise
        pygame.draw.polygon(s, k, [(x0 - 1, 50), (x0 + 67, 50), (x0 + 57, 32), (x0 + 9, 32)])
        pygame.draw.polygon(s, (78, 86, 104), [(x0 + 1, 49), (x0 + 65, 49), (x0 + 56, 33), (x0 + 10, 33)])
        for x in (x0 + 18, x0 + 42):
            pygame.draw.rect(s, stone, (x, 36, 8, 10))
            s.fill((255, 232, 150), (x + 2, 38, 4, 7))
    pygame.draw.ellipse(s, k, (89, 3, 38, 34))  # le dome vert-de-gris
    pygame.draw.ellipse(s, (104, 172, 150), (90, 4, 36, 32))
    pygame.draw.ellipse(s, (142, 202, 180), (95, 7, 8, 22))
    pygame.draw.polygon(s, (240, 236, 226), [(80, 39), (136, 39), (108, 24)])
    pygame.draw.circle(s, (236, 190, 70), (108, 34), 4)
    return s


def make_palace_site():
    """Le chantier a Charleroi : terrils, beffroi, maisons en briques, terre battue."""
    s = pygame.Surface((W, H))
    for y in range(158):
        k = y / 158.0
        s.fill((int(124 + 90 * k), int(170 + 40 * k), int(214 + 6 * k)), (0, y, W, 1))
    for x, w, h, c in ((40, 170, 62, (96, 110, 96)), (300, 200, 74, (104, 118, 100)), (180, 150, 46, (112, 124, 108))):
        pygame.draw.polygon(s, c, [(x - w // 2, 157), (x + w // 2, 157), (x + 8, 152 - h), (x - 8, 152 - h)])
    pygame.draw.rect(s, (186, 176, 150), (28, 66, 18, 90))  # le beffroi
    pygame.draw.polygon(s, (104, 150, 136), [(26, 66), (48, 66), (42, 52), (32, 52)])
    pygame.draw.ellipse(s, (104, 150, 136), (31, 40, 12, 14))
    pygame.draw.line(s, (60, 60, 66), (37, 32), (37, 42))
    pygame.draw.circle(s, (246, 244, 232), (37, 76), 5)
    pygame.draw.circle(s, (60, 60, 66), (37, 76), 5, 1)
    for x in list(range(-6, 80, 22)) + list(range(306, 390, 22)):
        h = 34 + (x * 7) % 12
        c = [(150, 72, 54), (166, 84, 62), (136, 62, 48)][x % 3]
        s.fill(c, (x, 156 - h, 21, h))
        pygame.draw.polygon(s, (74, 70, 80), [(x - 1, 156 - h), (x + 22, 156 - h), (x + 11, 146 - h)])
        for q in (4, 13):
            s.fill((240, 224, 170), (x + q, 162 - h, 5, 7))
        s.fill((60, 40, 34), (x + 8, 145, 6, 11))
    s.fill((150, 130, 98), (0, 156, W, H - 156))
    s.fill((172, 150, 112), (0, 156, W, 3))
    rnd = random.Random(3)
    for _ in range(170):
        s.fill(rnd.choice([(134, 114, 84), (166, 146, 110), (120, 102, 78)]), (rnd.randrange(W), rnd.randrange(160, H), 3, 1))
    return s


class PalaceStage(StageBase):
    name = "Niveau 23 - Le palais du roi"
    tips = ["Le roi veut bâtir son palais... à Charleroi !",
            "Trace les lignes avec les flèches : bateaux, trains, camions.",
            "ESPACE : effacer    X : partir d'une autre ville",
            "Attention : les bouées, les rails et la route sont comptés."]
    INTRO = [("roi", ["Approche, Mulet !", "Tu as vaincu l'envahisseur et son soda."]),
             ("roi", ["Toute la Belgique te dit merci !"]),
             ("hero", ["Santé, Majesté !", "On n'boit pas d'ça chez nous, té !"]),
             ("roi", ["J'ai un rêve : bâtir mon palais...", "à Charleroi !"]),
             ("hero", ["À Charleroi ? Enfin quelqu'un", "qu'a du goût !"]),
             ("roi", ["Mais j'ai besoin d'aide. Il faut des matériaux,", "par bateau, jusqu'au port d'Anvers..."]),
             ("roi", ["... puis par le train jusqu'ici.", "Et de quoi manger, par la route de l'Est !"]),
             ("hero", ["Comptez sur mi, Majesté !"])]
    AFTER = [[("roi", ["Le marbre, le bois, le fer...", "tout est arrivé à Anvers !"]),
              ("hero", ["Les fondations sont prêtes.", "Asteure, il faut des trains !"])],
             [("roi", ["Quels murs ! On dirait déjà", "le plus beau palais du pays."]),
              ("hero", ["Oui, mais mi j'ai faim, té !"]),
              ("roi", ["Alors, ouvre la route de l'Est !"])],
             [("roi", ["Mon palais... à Charleroi !", "Tu as réussi, Mulet !"]),
              ("roi", ["Je te nomme chevalier", "de l'Ordre de la Chope !"]),
              ("hero", ["Merci, Majesté.", "Bon, on mange quand ?"])]]
    LIMIT = 110 * FPS

    def __init__(self, game):
        super().__init__(game)
        self.phase, self.pt, self.talk = "intro", 0, 0
        self.level = 0
        self.built = 0.0
        self.throne, self.site, self.palace = make_throne_room(), make_palace_site(), make_royal_palace()
        self.setup()

    # ------------------------------------------ la carte et ses lignes
    def setup(self):
        m = self.m = PAL_MAPS[self.level]
        self.bg = make_palace_map(m)
        self.goal = tuple(m["to"][1:])
        self.towns = {(x, y): (n, what) for n, x, y, what in m["from"]}
        self.lines = []  # chaque ligne : la liste de ses cases, de la ville jusqu'au reseau
        self.line = []
        self.src = m["from"][0][1:3]
        need = 0
        for c in list(self.towns):  # le stock : ce qu'il faut a un bon joueur, plus une marge
            if c not in self.net():
                way = self.plan(c)
                need += self.price(way)
                self.lines.append(way)
        self.lines = []
        self.stock = self.full = need + max(4, need // 7)
        self.beers = list(m["beers"])
        self.left = self.LIMIT
        self.rep = 0
        self.trucks = []
        self.pick(0)

    def net(self):
        cells = {self.goal}
        for ln in self.lines:
            cells.update(ln)
        return cells

    def cost(self, c):
        """Le prix d'une case, ou None si on ne passe pas."""
        if c == self.goal or c in self.towns:
            return 1
        x, y = c
        if not (0 <= x < PAL_W and 0 <= y < PAL_H):
            return None
        ch = self.m["rows"][y][x]
        return PAL_COST[ch] if ch in self.m["open"] else None

    def price(self, cells):
        """Le prix d'une ligne : la ville de depart et l'arrivee sur le reseau sont gratuites."""
        net = self.net()
        return sum(self.cost(c) for c in cells[1:] if c not in net)

    def plan(self, start):
        """Le chemin le moins cher de start jusqu'au reseau (sert au stock et au robot)."""
        net, best, todo, n = self.net(), {start: (0, None)}, [(0, 0, start)], 0
        while todo:
            todo.sort()
            d, _, c = todo.pop(0)
            if c in net:
                way = []
                while c is not None:
                    way.append(c)
                    c = best[c][1]
                return way[::-1]
            for dx, dy in DIRS4:
                q = (c[0] + dx, c[1] + dy)
                k = self.cost(q)
                if k is None:
                    continue
                k = d + (0 if q in net else k)
                if q not in best or k < best[q][0]:
                    n += 1
                    best[q] = (k, c)
                    todo.append((k, n, q))
        return [start]

    def todo(self):
        net = self.net()
        return [c for c in self.towns if c not in net]

    def pick(self, step):
        """Choisit la ville de depart de la prochaine ligne."""
        free = self.todo()
        if free:
            i = free.index(self.src) + step if self.src in free else 0
            self.src = free[i % len(free)]
            self.line = [self.src]

    def rest(self):
        return self.stock - self.price(self.line)

    def move(self, dx, dy):
        g = self.g
        c = (self.line[-1][0] + dx, self.line[-1][1] + dy)
        x, y = pal_center(self.line[-1])
        if c in self.line:  # on revient sur ses pas : la ligne se rembobine
            self.line = self.line[:self.line.index(c) + 1]
            g.audio.play("key")
            return
        k = self.cost(c)
        if k is None:
            g.audio.play("wrong")
            return
        if c in self.net():
            self.line.append(c)
            self.stock -= self.price(self.line)
            self.lines.append(self.line)
            done = [q for q in self.line if q in self.towns]
            g.audio.play("bell")
            g.score += len(done)
            for q in done:
                px, py = pal_center(q)
                self.pop("%s : relié !" % self.towns[q][0], px, py - 6, (255, 236, 120), 60)
                self.spray(px, py, (255, 226, 90), 14)
            self.line = []
            if self.todo():
                self.pick(0)
            else:
                self.launch()
            return
        if k > self.rest():
            g.audio.play("wrong")
            self.pop("Plus assez de %s !" % self.m["unit"], x, y - 8, (255, 130, 110), 60)
            return
        self.line.append(c)
        g.audio.play("block" if k == 1 else "stomp")

    def erase(self):
        """ESPACE : efface la ligne en cours ; s'il n'y en a pas, reprend la derniere posee."""
        g = self.g
        if len(self.line) > 1:
            self.line = self.line[:1]
        elif self.lines:
            old = self.lines.pop()
            self.stock += self.price(old)
            self.src = old[0]
            self.pick(0)
        else:
            return
        g.audio.play("swing")

    def launch(self):
        """Tout est relie : les convois partent."""
        self.phase, self.pt = "run", 0
        near = {}
        for ln in self.lines:
            for a, b in zip(ln, ln[1:]):
                near.setdefault(a, set()).add(b)
                near.setdefault(b, set()).add(a)
        prev, todo = {self.goal: None}, [self.goal]
        for c in todo:
            for q in sorted(near.get(c, ())):
                if q not in prev:
                    prev[q] = c
                    todo.append(q)
        for i, c in enumerate(self.towns):
            way, q = [], c
            while q is not None:
                way.append(q)
                q = prev[q]
            self.trucks.append({"way": way, "at": -4.0 * i, "what": self.towns[c][1], "in": False})
        got = [c for c in self.beers if c in self.net()]
        if got:
            self.g.add_beer(3 * len(got))
            self.beers = [c for c in self.beers if c not in got]
            self.pop("+%d bières en chemin !" % (3 * len(got)), W // 2, 100, (255, 236, 120), 90)
        self.g.audio.play("horn")

    # ------------------------------------------ le jeu
    def speech(self):
        return self.INTRO if self.phase == "intro" else self.AFTER[self.level] if self.phase == "build" else []

    def update(self, inp):
        g = self.g
        self.tick()
        self.pt += 1
        if self.over:
            self.over += 1
            return "dead" if self.over > 130 else None
        if self.phase in ("intro", "build"):  # chaque phrase attend ENTREE
            if self.phase == "build":
                self.built = min(self.level + 1.0, self.built + 0.012)
                if self.built < self.level + 1 and self.pt % 22 == 0:
                    g.audio.play("block")
            if inp.start_pressed and self.pt > 8:
                self.talk += 1
                self.pt = 9 if self.phase == "build" else 0
                g.audio.play("key")
                if self.talk >= len(self.speech()):
                    self.talk, self.pt = 0, 0
                    if self.phase == "build":
                        self.built = self.level + 1.0
                        if self.level + 1 >= len(PAL_MAPS):
                            self.phase = "fete"
                            g.add_beer(10)
                            g.audio.play("clear")
                            return None
                        self.level += 1
                        self.setup()
                    self.phase = "brief"
        elif self.phase == "brief":
            if inp.start_pressed and self.pt > 8:
                self.phase, self.pt = "trace", 0
                g.audio.play("go")
        elif self.phase == "trace":
            self.left -= 1
            if self.left == 20 * FPS:
                self.pop("Le roi s'impatiente !", W // 2, 100, (255, 160, 100), 90)
            if self.left <= 0:
                self.over = 1
                g.audio.play("die")
                return None
            held = (int(bool(inp.right)) - int(bool(inp.left)), int(bool(inp.down)) - int(bool(inp.up)))
            hit = (int(bool(inp.right_pressed)) - int(bool(inp.left_pressed)), int(bool(inp.down_pressed)) - int(bool(inp.up_pressed)))
            if inp.space_pressed:
                self.erase()
            elif inp.attack_pressed:
                self.pick(1)
                g.audio.play("key")
            elif hit != (0, 0):
                self.rep = 16
                self.move(*(hit if not (hit[0] and hit[1]) else (hit[0], 0)))
            elif held != (0, 0) and not (held[0] and held[1]):
                self.rep -= 1
                if self.rep <= 0:  # touche maintenue : la ligne avance toute seule
                    self.rep = 6
                    if self.cost((self.line[-1][0] + held[0], self.line[-1][1] + held[1])) is not None:
                        n = len(self.lines)
                        self.move(*held)
                        if len(self.lines) > n:
                            self.rep = 40
        elif self.phase == "run":
            for q in self.trucks:
                q["at"] += 0.16
                if not q["in"] and q["at"] >= len(q["way"]) - 1:
                    q["in"] = True
                    x, y = pal_center(self.goal)
                    self.pop("+ %s" % q["what"], x, y - 6, (255, 255, 255), 55)
                    self.spray(x, y, (255, 226, 90), 10)
                    g.audio.play("beer")
            if all(q["in"] for q in self.trucks):
                self.phase, self.pt = "wait", 0
        elif self.phase == "wait":
            if self.pt > 70:
                self.phase, self.pt, self.talk = "build", 0, 0
                self.pops = []
        elif self.phase == "fete":
            if self.pt % 45 == 1:
                self.spray(self.rnd.randint(60, W - 60), self.rnd.randint(30, 80), self.rnd.choice([(252, 212, 40), (226, 38, 48), (255, 255, 255)]), 26, 3.4)
                g.audio.play("crowd" if self.pt % 90 == 1 else "bell")
            if self.pt > 330:
                return "clear"
        return None

    # ------------------------------------------ dessin
    def draw_way(self, surf, cells, live=False):
        """Une ligne : bouees en mer, rails et traverses, ou bitume."""
        kind = self.m["kind"]
        pts = [pal_center(c) for c in cells]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            dx, dy = (x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0)
            if kind == "mer":
                for q in range(0, 16, 4):
                    surf.fill((255, 255, 255), (x0 + dx * q - 1, y0 + dy * q - 1, 2, 2))
                pygame.draw.circle(surf, (30, 26, 34), (x1, y1), 3)
                pygame.draw.circle(surf, (255, 214, 60) if live else (236, 70, 60), (x1, y1), 2)
            elif kind == "rail":
                for q in range(1, 16, 4):
                    pygame.draw.line(surf, (92, 60, 38), (x0 + dx * q - dy * 4, y0 + dy * q - dx * 4), (x0 + dx * q + dy * 4, y0 + dy * q + dx * 4), 2)
                for side in (-2, 2):
                    pygame.draw.line(surf, (255, 226, 90) if live else (52, 54, 66), (x0 + dy * side, y0 + dx * side), (x1 + dy * side, y1 + dx * side))
            else:
                r = pygame.Rect(min(x0, x1) - 3, min(y0, y1) - 3, abs(x1 - x0) + 7, abs(y1 - y0) + 7)
                surf.fill((52, 52, 60), r.inflate(2, 2) if not live else r)
                surf.fill((78, 78, 88), r)
        if kind == "route":
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                dx, dy = (x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0)
                for q in (2, 10):
                    pygame.draw.line(surf, (255, 226, 90) if live else (244, 244, 236), (x0 + dx * q, y0 + dy * q), (x0 + dx * (q + 3), y0 + dy * (q + 3)))

    def draw_truck(self, surf, q):
        n = len(q["way"]) - 1
        if q["at"] < 0 or q["in"]:
            return
        i = min(int(q["at"]), n - 1)
        u = q["at"] - i
        (x0, y0), (x1, y1) = pal_center(q["way"][i]), pal_center(q["way"][i + 1])
        x, y = int(x0 + (x1 - x0) * u), int(y0 + (y1 - y0) * u)
        f, k, kind = (-1 if x1 < x0 else 1), (26, 22, 30), self.m["kind"]
        s = pygame.Surface((26, 20), pygame.SRCALPHA)
        if kind == "mer":
            pygame.draw.polygon(s, k, [(1, 10), (25, 10), (21, 18), (4, 18)])
            pygame.draw.polygon(s, (200, 50, 48), [(3, 12), (23, 12), (20, 17), (5, 17)])
            s.fill((244, 244, 240), (4, 5, 6, 6))
            for c, xx in (((240, 190, 60), 11), ((90, 150, 220), 16)):
                s.fill(c, (xx, 7, 4, 4))
            s.fill(k, (6, 1, 3, 4))
        elif kind == "rail":
            pygame.draw.rect(s, k, (12, 5, 13, 11), border_radius=2)
            pygame.draw.rect(s, (40, 130, 90), (13, 6, 11, 8), border_radius=2)
            s.fill((250, 230, 150), (20, 7, 3, 3))
            pygame.draw.rect(s, k, (0, 8, 11, 8))
            s.fill((170, 110, 60), (1, 9, 9, 5))
            for xx in (3, 8, 15, 21):
                pygame.draw.circle(s, k, (xx, 16), 2)
        else:
            pygame.draw.rect(s, k, (1, 3, 16, 13), border_radius=1)
            s.fill((246, 244, 236), (2, 4, 14, 10))
            for j, c in enumerate(((30, 28, 32), (252, 212, 40), (226, 38, 48))):
                s.fill(c, (6 + j * 2, 7, 2, 4))
            pygame.draw.rect(s, k, (17, 6, 8, 10), border_radius=2)
            s.fill((214, 60, 56), (18, 7, 6, 7))
            s.fill((180, 220, 240), (21, 8, 3, 3))
            for xx in (5, 12, 21):
                pygame.draw.circle(s, k, (xx, 16), 3)
        surf.blit(s if f > 0 else pygame.transform.flip(s, True, False), (x - 13, y - 13))

    def draw_town(self, surf, c, name, col, live):
        g = self.g
        x, y = pal_center(c)
        if live and (self.t // 10) % 2:
            pygame.draw.circle(surf, (255, 240, 120), (x, y), 9, 2)
        pygame.draw.rect(surf, (28, 24, 32), (x - 6, y - 5, 13, 11))
        pygame.draw.rect(surf, col, (x - 5, y - 1, 11, 6))
        pygame.draw.polygon(surf, (28, 24, 32), [(x - 7, y - 1), (x + 7, y - 1), (x, y - 8)])
        pygame.draw.polygon(surf, (236, 236, 230), [(x - 5, y - 2), (x + 5, y - 2), (x, y - 7)])
        w = g.font_s.size(name)[0]
        top = y - 19 if c[1] and name != "Stockholm" else y + 7
        r = pygame.Rect(int(clamp(x - w // 2 - 2, PAL_X, PAL_X + PAL_W * PAL_C - w - 4)), top, w + 4, 11)
        pygame.draw.rect(surf, (28, 24, 32), r, border_radius=2)
        g.text(surf, name, g.font_s, r.x + 2, r.y + 1, (255, 255, 255), shadow=False)

    def draw_map(self, surf):
        g, t, m = self.g, self.t, self.m
        surf.blit(self.bg, (0, 0))
        for y, row in enumerate(m["rows"]):
            for x, ch in enumerate(row):
                cx, cy = pal_center((x, y))
                if ch == "~" and (x * 5 + y * 3 + t // 24) % 7 == 0:
                    pygame.draw.lines(surf, (120, 176, 220), False, [(cx - 4, cy), (cx - 1, cy - 2), (cx + 2, cy), (cx + 5, cy - 2)])
                elif ch == "!":  # la tempete
                    pygame.draw.rect(surf, (40, 84, 136), (cx - 8, cy - 8, 16, 16))
                    for q in range(3):
                        pygame.draw.circle(surf, (92, 98, 116), (cx - 4 + q * 4, cy - 3 + q % 2 * -2), 4)
                    if (t + x * 17 + y * 31) % 70 < 8:
                        pygame.draw.lines(surf, (255, 240, 120), False, [(cx + 1, cy), (cx - 2, cy + 4), (cx + 2, cy + 4), (cx - 1, cy + 8)])
                    else:
                        for q in (-4, 0, 4):
                            surf.fill((150, 190, 230), (cx + q, cy + 2 + (t // 3 + q) % 5, 1, 3))
        for ln in self.lines:
            self.draw_way(surf, ln)
        if self.phase == "trace" and self.line:
            self.draw_way(surf, self.line, True)
        for c in self.beers:
            x, y = pal_center(c)
            surf.blit(g.art.beer, g.art.beer.get_rect(center=(x, y + int(math.sin(t * 0.1 + x) * 1.5))))
        net = self.net()
        for c, (name, _) in self.towns.items():
            self.draw_town(surf, c, name, (90, 200, 110) if c in net else (226, 70, 60), c == self.src and self.phase == "trace")
        self.draw_town(surf, self.goal, m["to"][0], (255, 214, 60), False)
        for q in self.trucks:
            self.draw_truck(surf, q)
        if self.phase == "trace" and self.line:  # la tete de la ligne
            x, y = pal_center(self.line[-1])
            pygame.draw.rect(surf, (255, 255, 255) if (t // 8) % 2 else (255, 214, 60), (x - 8, y - 8, 17, 17), 2, border_radius=3)
        # le bandeau du haut et le panneau du bas
        surf.fill((18, 16, 26), (0, 0, W, 20))
        self.draw_hud(surf, hearts=False)
        g.text(surf, m["title"], g.font_m, 66, 4, (255, 255, 255))
        g.text(surf, "Patience du roi", g.font_s, 170, 6, (255, 255, 255))
        k = max(0.0, self.left / float(self.LIMIT))
        surf.fill((60, 40, 50), (256, 6, 122, 9))
        surf.fill((236, 80, 70) if k < 0.2 else (250, 200, 70), (257, 7, int(120 * k), 7))
        surf.fill((18, 16, 26), (0, 188, W, 28))
        if self.phase == "trace" and self.line:
            name, what = self.towns[self.src]
            g.text(surf, "%s : %s" % (name, what), g.font_m, 8, 190, (255, 226, 90))
            n = self.rest()
            lab = "%d %s" % (n, m["unit"])
            w = g.font_m.size(lab)[0]
            g.text(surf, lab, g.font_m, W - 8 - w, 190, (255, 130, 110) if n < 5 else (255, 255, 255))
            keys = "Flèches : tracer    ESPACE : effacer    X : autre ville"
            g.text(surf, keys, g.font_s, W // 2, 210, (180, 186, 204), center=True)
        elif self.phase in ("run", "wait"):
            g.text(surf, {"mer": "Les bateaux prennent la mer !", "rail": "En voiture ! Les trains partent !", "route": "Les camions arrivent avec le banquet !"}[m["kind"]],
                   g.font_m, W // 2, 202, (255, 226, 90), center=True)

    def draw_scene(self, surf):
        """Le roi et le heros, dans la salle du trone puis sur le chantier."""
        g, t = self.g, self.t
        if self.phase == "intro":
            surf.blit(self.throne, (0, 0))
            kx, hx, feet = 311, 112, 190
        else:
            surf.blit(self.site, (0, 0))
            kx, hx, feet = 330, 46, 204
            heights = (0, 14, 74, 122)
            i = min(2, int(self.built))
            u = self.built - i if self.built < 3 else 1.0
            h = int(heights[i] + (heights[i + 1] - heights[i]) * u)
            x0, base = 84, 172
            surf.blit(self.palace, (x0, base - h), (0, 122 - h, 216, h))
            if self.built < 3:  # l'echafaudage et la grue
                for x in range(x0 - 3, x0 + 224, 27):
                    pygame.draw.line(surf, (190, 150, 90), (x, base), (x, base - h - 16), 2)
                for y in range(base - 14, base - h - 16, -18):
                    pygame.draw.line(surf, (190, 150, 90), (x0 - 3, y), (x0 + 213, y), 2)
                cx = x0 + 228
                pygame.draw.line(surf, (236, 180, 40), (cx, base), (cx, 40), 4)
                pygame.draw.line(surf, (236, 180, 40), (cx + 20, 44), (cx - 120, 44), 3)
                hook = cx - 60 + int(math.sin(t * 0.02) * 45)
                pygame.draw.line(surf, (50, 46, 54), (hook, 45), (hook, 62))
                surf.fill((170, 176, 186), (hook - 7, 62, 14, 7))
            else:
                pygame.draw.line(surf, (60, 56, 64), (x0 + 108, base - 118), (x0 + 108, base - 146), 2)
                for q, c in enumerate(((30, 28, 32), (252, 212, 40), (226, 38, 48))):
                    for w in range(7):
                        surf.fill(c, (x0 + 110 + q * 7 + w, base - 146 + int(math.sin(t * 0.1 + (q * 7 + w) * 0.3) * 1.5), 1, 13))
                # le banquet
                pygame.draw.rect(surf, (250, 248, 240), (118, 182, 150, 10))
                surf.fill((214, 208, 196), (118, 190, 150, 3))
                for x in (124, 258):
                    surf.fill((110, 74, 46), (x, 192, 4, 12))
                for q in range(6):
                    x = 126 + q * 24
                    if q % 3 == 0:
                        surf.blit(g.art.beer, g.art.beer.get_rect(midbottom=(x + 6, 184)))
                    elif q % 3 == 1:
                        pygame.draw.ellipse(surf, (250, 200, 80), (x, 175, 15, 9))
                        for w in range(4):
                            surf.fill((240, 180, 60), (x + 2 + w * 3, 172 - w % 2 * 2, 2, 8))
                    else:
                        for w in range(3):
                            pygame.draw.line(surf, (176, 74, 50), (x, 182 - w * 3), (x + 13, 181 - w * 3), 3)
            if self.phase == "fete":
                for q in range(9):
                    x = 78 + q * 27
                    draw_can_man(surf, x, 178 if q % 2 else 180, t, q * 5 + 2, True, 1 if q % 2 else -1, "joie", 0, None)
                pygame.draw.rect(surf, (250, 248, 240), (118, 182, 150, 10))
        for x in (kx, hx):
            shade = pygame.Surface((48, 9), pygame.SRCALPHA)
            pygame.draw.ellipse(shade, (20, 10, 14, 90), shade.get_rect())
            surf.blit(shade, (x - 24, feet - 5))
        joy = self.phase == "fete"
        draw_king(surf, kx, feet - (int(abs(math.sin(t * 0.15)) * 5) if joy else 0), t, "joie" if joy or self.phase == "build" and self.level == 2 else "calme")
        draw_fighter(surf, "hero", hx, feet - (int(abs(math.sin(t * 0.2)) * 8) if joy else 0), 1, "win" if joy else "calm", 0, t, g.art)
        said = self.speech()
        if self.talk < len(said) and self.live():
            who, lines = said[self.talk]
            x, top = (kx, feet - 88) if who == "roi" else (hx, feet - 74)
            draw_bubble(surf, g.font_m, lines, x, top - 6, x, top + 2)
            if (t // 20) % 3:
                g.text(surf, "ENTRÉE : continuer", g.font_s, W // 2, 210, (255, 255, 255), center=True)
        if joy and self.live():
            g.text(surf, "LE PALAIS EST OUVERT !", g.font_big, W // 2, 14, (255, 226, 90), center=True)

    def draw(self, surf):
        g = self.g
        if self.phase in ("intro", "build", "fete"):
            self.draw_scene(surf)
            self.draw_fx(surf)
            return
        self.draw_map(surf)
        self.draw_fx(surf)
        if self.phase == "brief" and self.live():
            box = pygame.Rect(18, 64, W - 36, 88)
            pygame.draw.rect(surf, (20, 18, 30), box, border_radius=6)
            pygame.draw.rect(surf, (250, 206, 70), box, 2, border_radius=6)
            g.text(surf, self.m["title"], g.font_big, W // 2, 80, (255, 226, 90), center=True)
            for i, ln in enumerate(self.m["help"]):
                g.text(surf, ln, g.font_s, W // 2, 98 + i * 13, (255, 255, 255), center=True)
            if (self.t // 20) % 3:
                g.text(surf, "ENTRÉE : commencer", g.font_s, W // 2, 142, (140, 230, 150), center=True)
        elif self.over:
            g.text(surf, "Le roi en a marre d'attendre...", g.font_big, W // 2, 104, (255, 110, 100), center=True)

    def bot(self, inp):
        if self.phase in ("intro", "build", "brief"):
            inp.start_pressed = self.pt % 30 == 29
        elif self.phase == "trace" and self.t % 5 == 0:
            way = self.plan(self.line[-1])
            dx, dy = way[1][0] - way[0][0], way[1][1] - way[0][1]
            inp.right_pressed, inp.left_pressed, inp.down_pressed, inp.up_pressed = dx > 0, dx < 0, dy > 0, dy < 0


# ================================================================== NIVEAU 24 : LE CONCERT DU CHATEAU
CONCERT_STEP = 2506 / 22050.0  # une double-croche, en secondes (132 a la noire)
CONCERT_INTRO = 64             # quatre mesures d'entree
CONCERT_END = 400 + 16
# La partition du heros : (double-croche, touche : 1, 2, 3, ou 0 pour ESPACE), tiree de la melodie de la Brabanconne.
CONCERT_NOTES = [(12, 1), (16, 1), (20, 2), (24, 3), (28, 3), (32, 1), (40, 1), (44, 2), (48, 3), (52, 3), (56, 3), (60, 3), (64, 0), (80, 1),
                 (84, 2), (88, 3), (92, 3), (96, 2), (104, 2), (108, 2), (112, 0), (120, 3), (124, 3), (128, 0), (140, 1), (144, 0), (152, 1),
                 (156, 2), (160, 0), (168, 3), (176, 2), (180, 2), (184, 3), (188, 3), (192, 0), (204, 2), (208, 3), (214, 3), (220, 3), (224, 2),
                 (230, 3), (240, 0), (248, 3), (252, 3), (256, 0), (268, 2), (272, 0), (280, 3), (284, 3), (288, 0), (296, 2), (304, 0), (312, 2),
                 (316, 2), (320, 0), (332, 1), (336, 0), (344, 2), (348, 2), (352, 0), (364, 1), (368, 0), (376, 2), (380, 2), (384, 0)]
LANE_COLS = [(236, 236, 250), (236, 60, 66), (250, 206, 50), (70, 150, 250)]  # ESPACE, 1, 2, 3
_CHATEAU = {}


def make_chateau_screen(t, small):
    """L'ecran geant : le nouveau chateau du roi et son ecriteau."""
    w, h = SCREEN.size
    if "fond" not in _CHATEAU:
        s = pygame.Surface((w, h))
        for y in range(h):
            s.fill((96 + y, 158 + y // 2, 226), (0, y, w, 1))
        for x, ww, hh in ((22, 80, 34), (170, 90, 40)):  # les terrils
            pygame.draw.polygon(s, (96, 116, 104), [(x - ww // 2, h - 14), (x + ww // 2, h - 14), (x + 4, h - 14 - hh), (x - 4, h - 14 - hh)])
        s.fill((86, 150, 76), (0, h - 16, w, 16))
        img = make_royal_palace()
        img = pygame.transform.scale(img, (int(img.get_width() * 0.56), int(img.get_height() * 0.56)))
        s.blit(img, img.get_rect(midbottom=(w // 2, h - 12)))
        _CHATEAU["fond"] = s
    s = _CHATEAU["fond"].copy()
    for q, c in enumerate(((30, 28, 32), (252, 212, 40), (226, 38, 48))):  # un drapeau de chaque cote
        for x0 in (12, w - 28):
            for i in range(5):
                s.fill(c, (x0 + q * 5 + i, 24 + int(math.sin(t * 0.1 + (q * 5 + i) * 0.4) * 1.5), 1, 10))
    for x0 in (11, w - 29):
        s.fill((60, 56, 64), (x0, 22, 1, h - 36))
    lab = small.render("Nouveau château à Charleroi", False, (40, 24, 14))
    r = lab.get_rect(midtop=(w // 2, 5)).inflate(10, 3)  # tout en haut, pour rester lisible derriere le roi
    for x in (r.left + 8, r.right - 11):
        s.fill((84, 56, 32), (x, 0, 2, r.top))
    pygame.draw.rect(s, (84, 56, 32), r.inflate(2, 2), border_radius=2)
    pygame.draw.rect(s, (250, 236, 200), r, border_radius=2)
    s.blit(lab, lab.get_rect(center=r.center))
    return s


class ConcertStage(StageBase):
    name = "Niveau 24 - Le concert du château"
    tips = ["Le roi inaugure son château : on fait un concert !",
            "Les notes descendent vers toi : tape 1, 2, 3 ou ESPACE",
            "quand elles arrivent sur la ligne blanche.",
            "Si l'ambiance tombe à zéro, le public s'en va !"]
    HIT = 0.17    # tolerance, en secondes
    LEAD = 2.0    # une note se voit deux secondes avant
    TOP, LINE = 134, 200  # le manche : son bout, et la ligne ou l'on joue
    INTRO = [("roi", ["Mon nouveau château est fini !", "Place à l'inauguration !"]),
             ("reine", ["Et si on faisait un concert ?", "Je prends mon synthé !"]),
             ("roi", ["Et moi, la batterie !"]),
             ("hero", ["Mi, j'prends la guitare.", "On va skèter l'baraque !"])]
    AFTER = [("reine", ["Quel concert !", "Encore, encore !"]),
             ("roi", ["Merci Charleroi !", "Vive la Belgique !"]),
             ("hero", ["Et asteure...", "tournée générale !"])]

    def __init__(self, game):
        super().__init__(game)
        self.phase, self.talk, self.pt = "intro", 0, 0
        self.pos = -1.5
        self.last_tick = None
        self.chans = []  # le groupe, la guitare
        self.mood = 60
        self.good = self.bad = self.combo = self.best = 0
        self.strum = 0
        self.show = 0
        self.shots, self.stains = [], []
        self.flash = [0, 0, 0, 0]
        self.loud = True  # la guitare se tait apres une fausse note
        self.notes = [{"t": (q + CONCERT_INTRO) * CONCERT_STEP, "k": k, "st": 0} for q, k in CONCERT_NOTES]
        self.stars = [(self.rnd.randrange(W), self.rnd.randrange(20, 110)) for _ in range(40)]
        self.fans = [(self.rnd.randrange(4), self.rnd.randrange(60)) for _ in range(40)]
        self.road = self.make_road()
        game.audio.set_music(0.2)

    # ------------------------------------------ le son
    def close(self):
        for c in self.chans:
            if c:
                c.stop()
        self.chans = []

    def pause(self, on):
        for c in self.chans:
            if c:
                (c.pause if on else c.unpause)()
        self.last_tick = None

    def mix(self):
        """La guitare du heros ne s'entend que s'il joue juste."""
        if len(self.chans) == 2:
            mute = self.g.audio.muted
            for c, v in zip(self.chans, (1.0, 1.0 if self.loud else 0.0)):
                if c:
                    c.set_volume(0.0 if mute else v)

    def clock(self):
        now = pygame.time.get_ticks()
        dt = 1.0 / FPS
        if getattr(self.g, "realtime", False) and self.last_tick is not None:
            dt = (now - self.last_tick) / 1000.0
        self.last_tick = now
        before = self.pos
        self.pos += dt
        if before < 0 <= self.pos:
            self.pos = 0.0
            self.chans = [self.g.audio.sing("chant_rock_groupe"), self.g.audio.sing("chant_rock_guitare")]
        if dt > 0.6:  # l'onglet etait cache : ces notes-la ne comptent pas
            for n in self.notes:
                if n["st"] == 0 and n["t"] < self.pos + 0.3:
                    n["st"] = 3

    # ------------------------------------------ le jeu
    def miss(self, text, k):
        self.bad += 1
        self.combo = 0
        self.loud = False
        self.mood = max(0, self.mood - 5)
        self.pop(text, self.lane_x(k, 1.0), 184, (255, 110, 100), 32)
        self.g.audio.play("wrong")
        if self.mood <= 0:
            self.close()
            self.over = 1
            self.pops = []
            self.g.audio.play("die")

    def hit(self, n):
        n["st"] = 1
        k = n["k"]
        off = abs(n["t"] - self.pos)
        self.good += 1
        self.combo += 1
        self.best = max(self.best, self.combo)
        self.loud = True
        self.mood = min(100, self.mood + 3)
        self.strum, self.flash[k] = 10, 12
        self.pop("PARFAIT !" if off < 0.07 else "Bien !", self.lane_x(k, 1.0), 184, (255, 226, 90) if off < 0.07 else (150, 240, 150), 28)
        for q in (1, 2, 3) if k == 0 else (k,):
            self.spray(self.lane_x(q, 1.0), self.LINE, LANE_COLS[k], 8, 2.6)
        if self.combo % 10 == 0:
            self.pop("%d d'affilée !" % self.combo, 57, 118, (255, 255, 255), 50)
            self.g.add_beer(1)

    def update(self, inp):
        self.tick()
        self.pt += 1
        go = inp.start_pressed or inp.space_pressed
        if self.over:
            return self.booed()
        if self.phase == "intro":
            if go and self.pt > 15:
                self.talk, self.pt = self.talk + 1, 0
                self.g.audio.play("block")
                if self.talk >= len(self.INTRO):
                    self.phase = "play"
                    self.g.audio.set_music(0)
                    self.g.audio.play("crowd")
            return None
        if self.phase == "fin":
            self.show += 1
            if self.pt % 90 == 40:
                self.g.audio.play("crowd")
            if self.pt % 12 == 0:
                self.spray(self.rnd.randrange(20, W - 20), 30, self.rnd.choice(LANE_COLS), 8, 2.4)
            if go and self.pt > 40:
                self.talk, self.pt = self.talk + 1, 0
                self.g.audio.play("block")
            return "clear" if self.talk >= len(self.AFTER) else None
        self.clock()
        self.mix()
        self.strum = max(0, self.strum - 1)
        self.flash = [max(0, f - 1) for f in self.flash]
        p = self.pos
        for n in self.notes:
            if n["st"] == 0 and p > n["t"] + self.HIT:
                n["st"] = 2
                self.miss("Raté !", n["k"])
                if self.over:
                    return None
        keys = [inp.digit] if inp.digit in (1, 2, 3) else []
        if inp.space_pressed:
            keys.append(0)
        for k in keys:
            self.flash[k] = max(self.flash[k], 6)
            n = next((n for n in self.notes if n["st"] == 0 and n["k"] == k and abs(n["t"] - p) <= self.HIT), None)
            if n:
                self.hit(n)
            elif any(n["st"] == 0 and abs(n["t"] - p) < 0.45 for n in self.notes):
                self.miss("Fausse note !", k)  # loin de toute note, on ne punit pas
                if self.over:
                    return None
        if p > (CONCERT_INTRO + CONCERT_END) * CONCERT_STEP + 1.0:
            self.phase, self.talk, self.pt = "fin", 0, 0
            self.g.add_beer(3)
            self.g.audio.play("crowd")
            self.g.audio.play("clear")
            self.g.audio.set_music(0.5)
        return None

    def booed(self):
        """Le public lance des bieres et des tomates ; les artistes s'enfuient en courant."""
        self.over += 1
        e = self.over
        if e < 190 and e % 5 == 0:
            side = self.rnd.random() < 0.5
            self.shots.append({"x0": self.rnd.randrange(8, 90) if side else self.rnd.randrange(294, 376), "x1": self.rnd.randrange(24, 360),
                               "y1": self.rnd.randrange(96, 180), "k": 0, "beer": self.rnd.random() < 0.4, "up": self.rnd.randrange(40, 90)})
            if e % 15 == 0:
                self.g.audio.play("swing")
        for s in self.shots:
            s["k"] += 1
            if s["k"] == 34:
                self.stains.append((s["x1"], s["y1"], s["beer"], self.rnd.randrange(4, 8)))
                self.spray(s["x1"], s["y1"], (250, 200, 70) if s["beer"] else (226, 40, 40), 7, 2.2)
                self.g.audio.play("splash" if len(self.stains) % 3 == 0 else "stomp")
        self.shots = [s for s in self.shots if s["k"] < 34]
        if e == 75:
            self.g.audio.play("hurt")
        return "dead" if e > 270 else None

    def draw_booed(self, surf):
        for x, y, beer, r in self.stains:
            c = (246, 214, 110) if beer else (206, 34, 34)
            pygame.draw.ellipse(surf, c, (x - r - 2, y - r // 2, r * 2 + 4, r + 1))
            surf.fill(c, (x - r - 5, y, 3, 2))
            surf.fill(c, (x + r + 3, y - 2, 2, 2))
            if beer:
                surf.fill((255, 252, 236), (x - 3, y - 2, 6, 2))
            else:
                surf.fill((250, 120, 90), (x - 2, y - 1, 3, 1))
        for s in self.shots:
            u = s["k"] / 34.0
            x = s["x0"] + (s["x1"] - s["x0"]) * u
            y = 196 + (s["y1"] - 196) * u - math.sin(math.pi * u) * s["up"]
            if s["beer"]:
                img = pygame.transform.rotate(self.g.art.beer, s["k"] * 23)
                surf.blit(img, img.get_rect(center=(int(x), int(y))))
            else:
                pygame.draw.circle(surf, (60, 16, 16), (int(x), int(y)), 5)
                pygame.draw.circle(surf, (226, 40, 40), (int(x), int(y)), 4)
                surf.fill((70, 150, 60), (int(x) - 1, int(y) - 5, 3, 2))
                surf.fill((255, 150, 130), (int(x) - 2, int(y) - 2, 1, 1))

    def draw_dancers(self, surf):
        """Les personnages du jeu montent sur scene et dansent."""
        t, art = self.t, self.g.art
        u = clamp(self.show / 110.0, 0, 1)

        def spot(x, delay=0.0):
            """Il arrive d'un cote de la scene, puis danse sur place."""
            k = clamp(u * 1.6 - delay, 0, 1)
            start = -40 if x < W // 2 else W + 40
            return int(start + (x - start) * k + math.sin(t * 0.09 + x) * 5 * k)

        def hop(q, big=6):
            return int(abs(math.sin(t * 0.14 + q)) * big)
        draw_fry_man(surf, spot(108, 0.3), 156 - hop(1), t, 1.0)
        draw_scarf_fan(surf, spot(272, 0.3), 158 - hop(2), t, 0.8)
        draw_mayor(surf, spot(142, 0.2), 162 - hop(3), t, 1 if (t // 30) % 2 else -1, True)
        draw_can_man(surf, spot(240, 0.2), 162 - hop(4), t, 7, True, 1 if (t // 24) % 2 else -1, "joie", 0, None)
        draw_gille(surf, spot(118), 183 - hop(5, 4), t, False)
        draw_kiwi(surf, spot(158), 183, t)
        draw_monkey(surf, spot(205), 183, t)
        draw_fighter(surf, "dede", spot(252), 184 - hop(6), 1 if (t // 28) % 2 else -1, "win", 0, t, art)
        for q in range(3):
            surf.blit(art.pigeon[(t // 8 + q) % 2], (spot(178 + q * 26) - 8, 172 - hop(q, 9)))

    # ------------------------------------------ dessin
    def lane_x(self, k, u):
        """Le milieu d'une piste, a la profondeur u (0 : au loin, 1 : sur la ligne)."""
        return int(W // 2 + (k - 2 if k else 0) * self.half(u) * 2 / 3.0)

    @staticmethod
    def half(u):
        return 25 + 57 * u

    def depth(self, wait):
        """Ou se trouve une note qui se joue dans wait secondes (elle accelere en approchant)."""
        return (5.0 / (1.0 + 1.5 * wait / self.LEAD) - 2.0) / 3.0

    def make_road(self):
        s = pygame.Surface((W, H), pygame.SRCALPHA)
        for y in range(self.TOP, H):
            u = (y - self.TOP) / float(self.LINE - self.TOP)
            a = self.half(u)
            s.fill((20 + int(10 * u), 16 + int(6 * u), 34 + int(14 * u), 238), (int(W // 2 - a), y, int(a * 2), 1))
            for q in (-3, -1, 1, 3):
                x = int(W // 2 + q * a / 3.0)
                s.fill((220, 200, 120) if abs(q) == 3 else (96, 90, 124), (x - (abs(q) == 3), y, 2 if abs(q) == 3 else 1, 1))
        return s

    def draw_road(self, surf):
        """Le manche : les notes arrivent du fond, les touches sont sur la ligne blanche."""
        g = self.g
        surf.blit(self.road, (0, 0))
        span = self.LINE - self.TOP
        beat = CONCERT_STEP * 4
        first = math.floor(self.pos / beat)
        for q in range(first, first + 6):  # les temps
            u = self.depth(q * beat - self.pos)
            if 0 <= u <= 1.2:
                a = self.half(u) - 2
                surf.fill((84, 78, 112) if q % 4 else (140, 132, 172), (int(W // 2 - a), int(self.TOP + span * u), int(2 * a), 1))
        surf.fill((255, 255, 255), (int(W // 2 - self.half(1)), self.LINE - 1, int(self.half(1) * 2), 2))
        for k in (1, 2, 3):  # les touches
            x = self.lane_x(k, 1.0)
            on = max(self.flash[k], self.flash[0])
            c = LANE_COLS[k]
            r = pygame.Rect(x - 19, self.LINE - 8, 38, 16)
            pygame.draw.ellipse(surf, [min(255, v // 3 + on * 14) for v in c], r)
            pygame.draw.ellipse(surf, c, r, 2)
            g.text(surf, str(k), g.font_m, x, self.LINE + 1, (255, 255, 255), center=True)
        wait = [n for n in self.notes if n["st"] in (0, 2) and -0.25 < n["t"] - self.pos < self.LEAD]
        for n in reversed(wait):
            u = self.depth(n["t"] - self.pos)
            if u < 0:
                continue
            y = int(self.TOP + span * u)
            z = self.half(u) / self.half(1)
            c = LANE_COLS[n["k"]] if n["st"] == 0 else (110, 106, 120)
            dark = [v // 3 for v in c]
            if n["k"] == 0:
                r = pygame.Rect(0, 0, int(self.half(u) * 2 - 6), max(5, int(13 * z)))
                r.center = (W // 2, y)
                pygame.draw.rect(surf, dark, r.move(0, 2), border_radius=4)
                pygame.draw.rect(surf, c, r, border_radius=4)
                txt = "ESPACE"
            else:
                r = pygame.Rect(0, 0, int(34 * z), max(6, int(15 * z)))
                r.center = (self.lane_x(n["k"], u), y)
                pygame.draw.ellipse(surf, dark, r.move(0, 2))
                pygame.draw.ellipse(surf, c, r)
                pygame.draw.ellipse(surf, (255, 255, 255), r, 1)
                txt = str(n["k"])
            f = g.font_m if z > 0.72 else g.font_s if z > 0.5 else g.font_t
            img = f.render(txt, False, (20, 16, 26))
            surf.blit(img, img.get_rect(center=(r.centerx, r.centery + 1)))

    def draw_band(self, surf):
        """Le roi a la batterie, la reine au synthetiseur, le heros a la guitare."""
        t = self.t
        play = self.phase == "play" and self.pos > 0 and not self.over
        q = self.pos / CONCERT_STEP
        joy = self.phase == "fin"
        k = (26, 22, 30)
        run = max(0, self.over - 75)  # ils quittent la scene en courant
        flee = int(run * 2.6)
        jog = int(abs(math.sin(t * 0.45)) * 5) if run else int(abs(math.sin(t * 0.3)) * 3) if self.over else 0
        # --- le roi, derriere ses futs
        x, feet = W // 2, 137
        beat = q % 4 / 4.0
        lift = [int(9 * abs(math.cos(math.pi * (beat + s * 0.5)))) if play else 0 for s in (0, 1)]
        if joy:
            lift = [22 + int(abs(math.sin(t * 0.2)) * 4)] * 2
        hands = [(x - 15, feet - 24 - lift[0]), (x + 15, feet - 24 - lift[1])]
        if not run:
            draw_royal(surf, x, feet, t, face=0, sad=self.over > 0, hands=hands)
        hot = play and q % 8 < 1.2
        for side in (-1, 1):  # les cymbales
            tilt = int(math.sin(t * 0.7) * 2) if play and q % 16 < 6 else 0
            pygame.draw.line(surf, (150, 154, 166), (x + side * 31, feet - 27), (x + side * 27, feet), 1)
            pygame.draw.line(surf, (120, 80, 10), (x + side * 21, feet - 26 + tilt), (x + side * 41, feet - 26 - tilt), 4)
            pygame.draw.line(surf, (255, 218, 90), (x + side * 21, feet - 27 + tilt), (x + side * 41, feet - 27 - tilt), 2)
            r = pygame.Rect(x + side * 21 - 8, feet - 15, 16, 14)  # les toms
            pygame.draw.rect(surf, k, r.inflate(2, 2), border_radius=3)
            pygame.draw.rect(surf, (176, 30, 48), r, border_radius=2)
            pygame.draw.ellipse(surf, (246, 244, 236), (r.x, r.y - 2, 16, 6))
        pygame.draw.circle(surf, k, (x, feet - 9), 14)  # la grosse caisse, aux couleurs belges
        pygame.draw.circle(surf, (250, 206, 70), (x, feet - 9), 13)
        pygame.draw.circle(surf, (255, 255, 250) if hot else (238, 234, 224), (x, feet - 9), 11)
        for i, c in enumerate(((24, 22, 26), (252, 212, 40), (226, 38, 48))):
            surf.fill(c, (x - 6 + i * 4, feet - 13, 4, 8))
        for hd, side in zip(hands, (-1, 1)) if not run else ():
            pygame.draw.line(surf, (236, 204, 140), hd, (hd[0] + side * 7, hd[1] - 7 if joy else hd[1] + 4), 2)
        # --- la reine et son synthe
        x, feet = 327, 180
        a = [int(3 * abs(math.sin(q * math.pi / 4 + s * 1.6))) if play else 0 for s in (0, 1)]
        up = 26 if joy else 0
        if run:
            draw_royal(surf, x + flee, feet - jog, t, queen=True, sad=True, face=1, hands=[(x + flee - 9, feet - 56 - jog), (x + flee + 9, feet - 58 - jog)])
        else:
            draw_royal(surf, x, feet - (int(abs(math.sin(t * 0.2)) * 4) if joy else jog), t, queen=True, sad=self.over > 0,
                              hands=[(x - 14, feet - 19 - a[0] - up), (x + 12, feet - 19 - a[1] - up)])
        for s in (-1, 1):
            pygame.draw.line(surf, k, (x - s * 18, feet - 12), (x + s * 18, feet + 1), 3)
            pygame.draw.line(surf, (150, 154, 166), (x - s * 18, feet - 12), (x + s * 18, feet + 1), 1)
        pygame.draw.rect(surf, k, (x - 28, feet - 19, 56, 11), border_radius=2)
        pygame.draw.rect(surf, (206, 60, 90), (x - 27, feet - 18, 54, 9), border_radius=2)
        surf.fill((250, 250, 250), (x - 25, feet - 18, 50, 5))
        for i in range(12):
            surf.fill((120, 120, 130), (x - 21 + i * 4, feet - 18, 1, 5))
            if i % 7 not in (2, 6):
                surf.fill((24, 22, 28), (x - 22 + i * 4, feet - 18, 2, 3))
        for i in range(5):
            surf.fill((120, 255, 150) if play and (int(q) + i) % 5 < 2 else (90, 26, 44), (x - 22 + i * 10, feet - 12, 4, 2))
        # --- le heros
        x, feet = 57, 180
        hop = int(abs(math.sin(q * math.pi / 8)) * 3) if play and self.loud else int(abs(math.sin(t * 0.2)) * 7) if joy else 0
        if run:  # le roi s'enfuit devant sa batterie, a droite ; le heros a gauche
            kx, ky = W // 2 + flee, 137 + min(36, run) - jog
            draw_royal(surf, kx, ky, t, face=1, sad=True, hands=[(kx - 12, ky - 56), (kx + 12, ky - 58)])
            x, hop = x - flee, jog
        elif self.over:
            hop = jog
        draw_front_hero(surf, x, feet - hop, t, 0.7 if joy else 0.0, mic=False, guitar=self.strum if play else 0)

    def draw_crowd(self, surf):
        """Le public, de dos, au pied de la scene : les bras se levent quand l'ambiance monte."""
        wild = 1.0 if self.phase == "fin" else self.mood / 100.0
        i = 0
        for r in range(2):
            for side in (0, 1):
                for c in range(6):
                    kind, ph = self.fans[i]
                    i += 1
                    x = (4 if side == 0 else 290) + c * 17 + r * 6
                    if r == 1 and (c == 5 and side == 0 or c == 0 and side == 1):
                        continue
                    y = 197 + r * 12 - int(abs(math.sin(self.t * 0.13 + ph)) * 4 * wild)
                    if self.phase == "fin":  # il applaudit, les mains au-dessus de la tete
                        gap = 2 + int(abs(math.sin(self.t * 0.3 + ph)) * 7)
                        for s in (-1, 1):
                            pygame.draw.lines(surf, SKIN, False, [(x + s * 6, y + 6), (x + s * 9, y - 4), (x + s * gap, y - 11)], 3)
                    elif ph / 60.0 < wild - 0.1 or self.over and (self.over // 9 + ph) % 4 == 0:
                        for s in (-1, 1):
                            pygame.draw.line(surf, SKIN, (x + s * 6, y + 6), (x + s * 8 + int(math.sin(self.t * 0.13 + ph) * 2), y - 9), 3)
                    for q in range(5):
                        surf.fill((22, 22, 24) if q % 2 else (240, 240, 240), (x - 7 + q * 3, y + 5, 3, 16))
                    pygame.draw.circle(surf, (24, 20, 22), (x, y), 6)
                    pygame.draw.circle(surf, ((96, 58, 30), (34, 30, 34), (206, 168, 84), (140, 70, 40))[kind], (x, y), 5)

    def screen(self):
        if self.phase != "play":
            return "chateau", 0
        q = self.pos / CONCERT_STEP - CONCERT_INTRO
        for end, kind in ((0, "chateau"), (64, "drapeau"), (128, "carte"), (192, "atomium"), (256, "manneken"), (330, "chateau")):
            if q < end:
                return kind, 0
        return "stade", (q - 330) / 60.0

    def draw(self, surf):
        g, t = self.g, self.t
        for y in range(0, H, 4):
            surf.fill((14 + y // 9, 8 + y // 14, 40 + y // 5), (0, y, W, 4))
        for i, (x, y) in enumerate(self.stars):
            if (t // 20 + i) % 7:
                surf.fill((200, 206, 230), (x, y, 1, 1))
        # les projecteurs, au rythme de la musique
        beam = pygame.Surface((W, 150), pygame.SRCALPHA)
        n = int(max(0, self.pos) / CONCERT_STEP / 4)
        for i, x in enumerate((22, 70, 314, 362)):
            c = LANE_COLS[1 + (i + n) % 3]
            sway = math.sin(t * 0.03 + i * 1.7) * 40
            pygame.draw.polygon(beam, c + (46,), [(x, 20), (x + sway - 20, 150), (x + sway + 20, 150)])
        surf.blit(beam, (0, 0))
        for x in (0, 292):  # la poutre et ses lampes
            surf.fill((66, 68, 82), (x, 20, 92, 4))
        for i, x in enumerate((22, 70, 314, 362)):
            pygame.draw.circle(surf, LANE_COLS[1 + (i + n) % 3], (x, 25), 4)
        # l'ecran geant
        kind, k = self.screen()
        pygame.draw.rect(surf, (30, 30, 38), SCREEN.inflate(8, 6), border_radius=3)
        pygame.draw.rect(surf, (90, 92, 104), SCREEN.inflate(8, 6), 1, border_radius=3)
        surf.blit(make_chateau_screen(t, g.font_s) if kind == "chateau" else make_screen(kind, t, g.font_m, g.font_s, k), SCREEN)
        # la scene et ses enceintes
        pygame.draw.polygon(surf, (92, 58, 40), [(60, 126), (324, 126), (W, 184), (0, 184)])
        for q in range(13):
            pygame.draw.line(surf, (74, 44, 30), (60 + q * 22, 126), (q * 32, 184))
        surf.fill((120, 20, 36), (0, 184, W, 32))
        for q in range(48):
            surf.fill(((24, 22, 24), (252, 212, 40), (226, 38, 48))[q % 3], (q * 8, 184, 8, 3))
        thump = 1 if self.phase == "play" and self.pos > 0 and self.pos / CONCERT_STEP % 8 < 1.5 else 0
        for x in (4, 354):
            pygame.draw.rect(surf, (18, 16, 22), (x, 106, 26, 52), border_radius=2)
            pygame.draw.rect(surf, (70, 70, 84), (x, 106, 26, 52), 1, border_radius=2)
            for y, r in ((118, 7), (142, 10)):
                pygame.draw.circle(surf, (70, 70, 84), (x + 13, y), r + thump)
                pygame.draw.circle(surf, (28, 26, 34), (x + 13, y), r - 2 + thump)
                pygame.draw.circle(surf, (110, 110, 124), (x + 13, y), 2)
        self.draw_band(surf)
        if self.phase == "fin":
            self.draw_dancers(surf)
        self.draw_crowd(surf)
        if self.over:
            self.draw_booed(surf)
        if self.phase == "play" and not self.over:
            self.draw_road(surf)
        # le bandeau
        surf.fill((18, 16, 26), (0, 0, W, 17))
        self.draw_hud(surf, hearts=False)
        g.text(surf, "VIES %d" % g.lives, g.font_s, 56, 6, (255, 255, 255))
        if self.phase == "play":
            g.text(surf, "D'affilée : %d" % self.combo, g.font_s, 124, 6, (255, 226, 90))
            g.text(surf, "Ambiance", g.font_s, 226, 6, (255, 255, 255))
            surf.fill((60, 40, 50), (282, 5, 96, 9))
            c = (236, 80, 70) if self.mood < 30 else (250, 200, 70) if self.mood < 65 else (110, 220, 120)
            surf.fill(c, (283, 6, int(94 * self.mood / 100.0), 7))
        self.draw_fx(surf)
        if self.over:
            g.text(surf, "HOUUUU !" if self.over < 90 else "C'est raté...", g.font_b, W // 2, 62, (255, 110, 100), center=True)
            return
        said = {"intro": self.INTRO, "fin": self.AFTER}.get(self.phase, [])
        if self.talk < len(said) and self.live():
            who, lines = said[self.talk]
            x, y = {"roi": (W // 2 + 44, 74), "reine": (327, 122), "hero": (57, 122)}[who]
            tip = {"roi": (W // 2 + 8, 82), "reine": (327, 128), "hero": (57, 128)}[who]
            draw_bubble(surf, g.font_m, lines, x, y, *tip)
            if self.phase == "fin":
                for i, txt in enumerate(("Notes réussies : %d sur %d" % (self.good, len(self.notes)), "Meilleure série : %d" % self.best)):
                    g.text(surf, txt, g.font_s, W // 2, 191 + i * 10, (255, 230, 120), center=True)
            if (t // 20) % 3:
                g.text(surf, "ENTRÉE : continuer", *((g.font_m, W // 2, 150) if self.phase == "intro" else (g.font_s, W // 2, 211)), (255, 255, 255), center=True)

    def bot(self, inp):
        if self.phase != "play":
            inp.start_pressed = self.pt % 50 == 49
            return
        for n in self.notes:
            if n["st"] == 0 and abs(n["t"] - self.pos) < 0.02:
                if n["k"]:
                    inp.digit = n["k"]
                else:
                    inp.space_pressed = True
                break


# ================================================================== NIVEAU 25 : LES EGOUTS
def make_waste(kind):
    """Une ordure de 40 x 36, telle qu'on la voit flotter (et, reduite, trainer par terre)."""
    s = pygame.Surface((40, 36), pygame.SRCALPHA)
    k = (22, 20, 24)
    if kind == "sac":
        pygame.draw.polygon(s, k, [(16, 8), (12, 1), (20, 4), (28, 1), (24, 8)])
        pygame.draw.ellipse(s, k, (3, 7, 34, 29))
        pygame.draw.ellipse(s, (58, 60, 72), (5, 9, 30, 25))
        pygame.draw.lines(s, (110, 114, 130), False, [(11, 16), (15, 12), (20, 13)], 2)
        pygame.draw.line(s, (34, 34, 44), (25, 15), (29, 26), 2)
    elif kind == "frigo":
        pygame.draw.rect(s, k, (7, 0, 26, 36), border_radius=3)
        pygame.draw.rect(s, (226, 230, 232), (9, 2, 22, 32), border_radius=2)
        s.fill((150, 156, 164), (9, 13, 22, 2))
        s.fill((96, 100, 110), (27, 6, 2, 5))
        s.fill((96, 100, 110), (27, 18, 2, 9))
        s.fill((170, 110, 70), (11, 27, 7, 5))
    elif kind == "baril":
        pygame.draw.rect(s, k, (7, 2, 26, 34), border_radius=5)
        pygame.draw.rect(s, (210, 96, 40), (9, 4, 22, 30), border_radius=4)
        for y in (12, 24):
            s.fill((140, 58, 26), (9, y, 22, 2))
        s.fill((240, 150, 84), (12, 5, 3, 28))
        pygame.draw.polygon(s, (250, 220, 60), [(20, 14), (26, 23), (14, 23)])
    elif kind == "caisse":
        pygame.draw.rect(s, k, (2, 6, 36, 28))
        s.fill((170, 120, 66), (4, 8, 32, 24))
        for y in (15, 24):
            s.fill((112, 74, 40), (4, y, 32, 2))
        pygame.draw.line(s, (120, 82, 46), (6, 10), (33, 30), 3)
    elif kind == "bouteille":
        pygame.draw.rect(s, k, (13, 10, 14, 26), border_radius=3)
        pygame.draw.rect(s, k, (17, 1, 6, 12))
        pygame.draw.rect(s, (86, 170, 120), (15, 12, 10, 22), border_radius=2)
        s.fill((86, 170, 120), (18, 3, 4, 10))
        s.fill((244, 240, 220), (15, 19, 10, 8))
    elif kind == "carton":
        pygame.draw.polygon(s, k, [(3, 12), (20, 3), (37, 12), (37, 30), (20, 36), (3, 30)])
        pygame.draw.polygon(s, (204, 164, 110), [(5, 13), (20, 6), (35, 13), (20, 20)])
        pygame.draw.polygon(s, (176, 134, 84), [(5, 15), (19, 22), (19, 33), (5, 28)])
        pygame.draw.polygon(s, (154, 114, 70), [(35, 15), (21, 22), (21, 33), (35, 28)])
    else:  # pneu, caddie, canette, chaussure : comme a la peche
        s.blit(pygame.transform.scale(make_junk(kind), (40, 35)), (0, 1))
    return s


def make_scared_rat(frame):
    """Un rat de face, terrorise : grands yeux, bouche ouverte, pattes en l'air."""
    s = pygame.Surface((34, 34), pygame.SRCALPHA)
    k, fur, pink = (24, 20, 24), (128, 116, 118), (240, 160, 164)
    pygame.draw.lines(s, pink, False, [(24, 31), (30, 28), (32, 22 - frame * 3)], 2)
    pygame.draw.ellipse(s, k, (8, 15, 18, 19))
    pygame.draw.ellipse(s, fur, (9, 16, 16, 17))
    pygame.draw.ellipse(s, (180, 168, 166), (13, 20, 8, 12))
    for sx in (-1, 1):
        y = 9 if frame else 13
        pygame.draw.line(s, k, (17 + sx * 7, 21), (17 + sx * 13, y), 4)
        pygame.draw.line(s, fur, (17 + sx * 7, 21), (17 + sx * 13, y), 2)
        pygame.draw.circle(s, k, (17 + sx * 8, 5), 5)
        pygame.draw.circle(s, pink, (17 + sx * 8, 5), 3)
    pygame.draw.ellipse(s, k, (7, 3, 20, 18))
    pygame.draw.ellipse(s, fur, (8, 4, 18, 16))
    for sx in (-1, 1):
        pygame.draw.circle(s, (255, 255, 255), (17 + sx * 4, 9), 4)
        s.fill(k, (16 + sx * 4, 8 + frame, 2, 2))
    pygame.draw.ellipse(s, (90, 20, 30), (14, 14, 6, 6 if frame else 4))
    s.fill((255, 255, 255), (16, 14, 2, 2))
    return s


def draw_cheerer(surf, x, feet, t, i):
    """Quelqu'un du public, au bord de la rue, qui saute les bras en l'air."""
    k = (26, 22, 26)
    y = feet - int(abs(math.sin(t * 0.16 + i * 1.7)) * 5)
    shirt = ((214, 60, 60), (244, 200, 60), (70, 120, 200), (240, 240, 240), (90, 170, 100), (170, 90, 170))[i % 6]
    skin = ((240, 200, 164), (200, 150, 110), (150, 100, 72))[i % 3]
    surf.fill((44, 48, 76), (x - 4, y - 10, 3, 10))
    surf.fill((44, 48, 76), (x + 1, y - 10, 3, 10))
    pygame.draw.rect(surf, k, (x - 6, y - 23, 12, 14))
    surf.fill(shirt, (x - 5, y - 22, 10, 12))
    for sx in (-1, 1):
        pygame.draw.line(surf, skin, (x + sx * 5, y - 20), (x + sx * (8 + int(2 * math.sin(t * 0.3 + i))), y - 32), 3)
    pygame.draw.rect(surf, k, (x - 5, y - 33, 10, 10), border_radius=3)
    pygame.draw.rect(surf, skin, (x - 4, y - 31, 8, 7), border_radius=2)
    surf.fill(((70, 44, 30), (30, 26, 28), (200, 160, 80))[i // 2 % 3], (x - 4, y - 33, 8, 3))
    surf.fill((120, 30, 36), (x - 1, y - 27, 3, 2))
    if i % 4 == 1:
        draw_belgian_flag(surf, x + 9, y - 30, t + i * 9)


class SewerStage(StageBase):
    name = "Niveau 25 - Les égouts"
    tips = ["Après le concert, Charleroi t'acclame comme un héros !",
            "Mais attention où tu roules...",
            "Gauche / Droite : évite les ordures dans les rapides !"]
    LEN = 500.0
    LANES = (-0.8, -0.4, 0.0, 0.4, 0.8)
    F, HY = 150.0, 84
    HOLE = 610  # ou se trouve la plaque, le long de la rue
    END = [["Beurk ! Je suis dans la Sambre !"], ["Oufti, regarde-moi ça...", "C'est crade partout, m'fi !"]]

    def __init__(self, game):
        super().__init__(game)
        self.phase, self.pt, self.talk = "rue", 0, 0
        self.road = 0.0
        self.s, self.x, self.vx = 0.0, 0.0, 0.0
        self.inv = self.shake = 0
        self.street = make_belfry_street()
        self.torso = game.art.torso.copy()  # il porte encore son maillot zebre du concert
        for y in range(self.torso.get_height()):
            for x in range(self.torso.get_width()):
                c = self.torso.get_at((x, y))
                if c.a and c.r > 130 and c.g < 90 and c.b < 90:
                    self.torso.set_at((x, y), (245, 245, 245) if x // 2 % 2 else (22, 22, 24))
        self.pics = {n: make_waste(n) for n in ("sac", "frigo", "baril", "caisse", "pneu", "caddie")}
        self.pics["biere"] = pygame.transform.scale(game.art.beer, (30, 34))
        self.pics["coeur"] = pygame.transform.scale(game.art.heart, (30, 28))
        self.rats = [make_scared_rat(0), make_scared_rat(1)]
        self.zoomed = {}
        self.things, self.rows = [], []
        at, gap, n = 26.0, 1, 0
        while at < self.LEN - 14:
            # deux couloirs voisins restent toujours libres, jamais loin des precedents
            gap = int(clamp(gap + self.rnd.randint(-2, 2), 0, 3))
            busy = [q for q in range(5) if q not in (gap, gap + 1)]
            self.rnd.shuffle(busy)
            for q in busy[:1 + (n > 6)]:
                self.things.append({"at": at + self.rnd.uniform(-0.4, 0.4), "x": self.LANES[q], "kind": self.rnd.choice(("sac", "sac", "frigo", "baril", "caisse", "pneu", "caddie")), "hit": False})
            free = (self.LANES[gap] + self.LANES[gap + 1]) / 2
            if n in (15, 30):
                self.things.append({"at": at, "x": free, "kind": "coeur", "hit": False})
            elif n % 3 == 1:
                self.things.append({"at": at, "x": free, "kind": "biere", "hit": False})
            self.rows.append((at, free))
            n += 1
            at += 11.5 - 1.5 * at / self.LEN

    def bend(self, s):
        return 0.0 if s < 20 else math.sin(s / 23.0) * 0.8 + math.sin(s / 9.0) * 0.3

    def go(self, phase):
        self.phase, self.pt = phase, 0

    def update(self, inp):
        self.tick()
        self.pt += 1
        g = self.g
        self.shake = max(0, self.shake - 1)
        if self.over:
            self.over += 1
            return "dead" if self.over > 130 else None
        enter = inp.start_pressed or inp.space_pressed
        if self.phase == "rue":
            self.road += 0.55
            if self.pt % 70 == 20:
                g.audio.play("crowd")
            if self.road >= self.HOLE - 168:
                self.go("chute")
                g.audio.play("boom")
        elif self.phase == "chute":
            if self.pt == 30:
                g.audio.play("hurt")
            if self.pt > 125:
                g.audio.play("splash")
                self.go("rapide")
                self.shake = 16
        elif self.phase == "rapide":
            self.ride(inp)
        elif self.phase == "sortie":
            if self.pt == 62:
                g.audio.play("splash")
                self.spray(214, 160, (150, 190, 120), 34, 4)
            if self.pt > 110 and enter:
                self.talk += 1
                self.pt = 90
                g.audio.play("block")
                if self.talk >= len(self.END):
                    return "clear"
        return None

    def speed(self):
        return 0.125 + 0.025 * min(1.0, self.s / self.LEN)  # ca accelere, mais tout doucement

    def ride(self, inp):
        g = self.g
        self.inv = max(0, self.inv - 1)
        self.vx = clamp(self.vx * 0.86 + (int(inp.right) - int(inp.left)) * 0.0062, -0.04, 0.04)
        self.x += self.vx - self.bend(self.s) * 0.0035  # le courant pousse vers l'exterieur du virage
        if abs(self.x) > 0.95:
            self.x, self.vx = clamp(self.x, -0.95, 0.95), 0.0
        before, self.s = self.s, self.s + self.speed()
        for o in self.things:
            if before < o["at"] - 1.0 <= self.s and not o["hit"] and abs(o["x"] - self.x) < 0.3:
                if o["kind"] == "biere":
                    o["hit"] = True
                    g.add_beer(1)
                    self.pop("+1", W // 2, 150, (255, 226, 90))
                elif o["kind"] == "coeur":
                    o["hit"] = True
                    self.hearts = min(3, self.hearts + 1)
                    g.audio.play("life")
                elif not self.inv:
                    o["hit"] = True
                    self.hearts -= 1
                    self.inv, self.shake = 80, 18
                    g.audio.play("hurt")
                    self.spray(W // 2, 176, (130, 220, 90), 26, 4)
                    self.pop(("Aïe !", "Beurk !", "Ouille !")[self.hearts % 3], W // 2, 140, (255, 130, 110))
                    if self.hearts <= 0:
                        self.over = 1
                        g.audio.play("die")
        if self.s >= self.LEN and not self.over:
            self.go("sortie")
            g.flash = 12

    # ------------------------------------------ dessin
    def draw(self, surf):
        if self.phase == "rue":
            self.draw_street(surf)
        elif self.phase == "chute":
            if self.pt < 34:
                self.draw_street(surf)
            else:
                self.draw_fall(surf)
        elif self.phase == "rapide":
            self.draw_rapids(surf)
        else:
            self.draw_river(surf)
        self.draw_fx(surf)

    def draw_street(self, surf):
        g, t = self.g, self.t
        off = int(self.road * 0.7) % W
        surf.blit(self.street, (-off, 0))
        surf.blit(self.street, (W - off, 0))
        for i in range(24):
            x = i * 37 - int(self.road)
            if -20 < x < W + 20:
                draw_cheerer(surf, x, K_GROUND + 1, t, i)
        base = K_GROUND + 17
        hole = self.HOLE - int(self.road)
        k = (24, 22, 26)
        self.fence(surf, hole, K_GROUND + 4)
        pygame.draw.ellipse(surf, k, (hole - 22, base - 5, 46, 13))
        if self.phase == "chute":
            tip = min(1.0, self.pt / 8.0)
            pygame.draw.ellipse(surf, (6, 6, 10), (hole - 20, base - 4, 42, 11))
            pygame.draw.line(surf, (120, 122, 130), (hole + 20, base + 1), (hole + 20 - int(30 * (1 - tip)), base - int(20 * tip)), 4)
        else:
            pygame.draw.ellipse(surf, (118, 120, 128), (hole - 20, base - 4, 42, 11))
            for q in range(-2, 3):
                surf.fill((74, 76, 84), (hole + q * 7, base - 1, 4, 4))
        fall = self.pt * self.pt * 0.09 if self.phase == "chute" else 0
        bike = pygame.Surface((90, 70), pygame.SRCALPHA)
        draw_rider_on_bike(bike, 40, 46, self.road * 0.16, self.torso)
        draw_mullet(bike, 46, 35, -1, t, 2.2)
        bike = pygame.transform.scale(bike, (135, 105))
        clip = surf.get_clip()
        if fall:
            surf.set_clip((0, 0, W, base + 3))
        surf.blit(bike, (168 - 76, base - 96 + int(fall)))
        surf.set_clip(clip)
        self.fence(surf, hole, H + 5)
        for i in range(26):  # les confettis
            c = ((255, 214, 70), (236, 60, 60), (90, 170, 250), (250, 250, 250))[i % 4]
            surf.fill(c, (int((i * 53 - self.road * 0.8 + math.sin(t * 0.05 + i) * 9) % W), (i * 31 + t) % (K_GROUND + 6), 2, 2))
        if self.phase == "chute":
            draw_bubble(surf, g.font_m, ["Oh non, la plaque !"], 178, 92, 172, 104)
        elif self.live():
            hx = 176
            if hole < 372:
                draw_bubble(surf, g.font_m, ["Des travaux... J'ai pas le choix,", "faut rouler sur la plaque !"], hx, 92, hx - 2, 104)
            elif self.road < 82:
                draw_bubble(surf, g.font_m, ["Bravo, Mulet !"], 84, 104, 74, 118)
            elif self.road < 160:
                draw_bubble(surf, g.font_m, ["Quel concert, oufti !"], 292, 104, 300, 118)
            else:
                draw_bubble(surf, g.font_m, ["Merci, merci !"], hx, 92, hx - 2, 104)

    def fence(self, surf, hole, y):
        """Les travaux : des barrieres des deux cotes, pas moyen de passer a cote de la plaque."""
        for q in range(5):
            x = hole - 92 + q * 42
            if -40 < x < W:
                surf.fill((24, 22, 26), (x - 1, y - 13, 38, 9))
                for z in range(4):
                    surf.fill((236, 60, 44) if z % 2 == 0 else (246, 246, 240), (x + z * 9, y - 12, 9, 7))
                surf.fill((24, 22, 26), (x + 4, y - 4, 3, 6))
                surf.fill((24, 22, 26), (x + 29, y - 4, 3, 6))

    def draw_fall(self, surf):
        t = self.pt
        surf.fill((16, 14, 18))
        for x, w, c in ((84, 216, (58, 50, 46)), (100, 184, (74, 64, 58)), (124, 136, (62, 54, 50))):
            surf.fill(c, (x, 0, w, H))
        for r in range(12):
            y = (r * 22 - t * 9) % 264 - 24
            surf.fill((36, 30, 30), (84, y, 216, 2))
            for q in range(7):
                surf.fill((36, 30, 30), (92 + q * 32 + (r % 2) * 16, y, 2, 22))
            surf.fill((150, 154, 160), (180, y + 8, 24, 3))  # l'echelle
        hero = pygame.Surface((80, 80), pygame.SRCALPHA)
        draw_front_hero(hero, 40, 66, self.t, 1.0, mic=False)
        hero = pygame.transform.rotate(hero, math.sin(t * 0.09) * 40)
        y = 40 + int((t - 34) * 1.3)
        surf.blit(hero, hero.get_rect(center=(192, y)))
        draw_bubble(surf, self.g.font_m, ["Aaaaaah !"], 268, y - 12, 212, y - 10)

    def sprite(self, name, img, w):
        """Une image agrandie selon la distance, gardee en memoire."""
        w = max(2, int(w) // 2 * 2)
        if (name, w) not in self.zoomed:
            self.zoomed[name, w] = pygame.transform.scale(img, (w, max(2, w * img.get_height() // img.get_width())))
        return self.zoomed[name, w]

    def draw_rapids(self, surf):
        g, t, F = self.g, self.t, self.F
        jx = self.rnd_shake(t)
        hy = self.HY + math.sin(t * 0.09) * 3 + math.sin(self.s / 31.0) * 9
        bend = self.bend(self.s + 6)
        frac, base = self.s % 1.0, int(self.s)
        left = self.LEN - self.s

        def at(wx, wy, z):
            return (W / 2 + jx + (wx - self.x) * F / z + bend * (z - 0.6) * 5.0, hy + wy * F / z)

        surf.fill((8, 12, 10))
        far = 17
        for i in range(-1, far):
            z = i + 1.0 - frac + 0.05
            z2 = z + 1.0
            z = max(0.35, z)
            if z2 <= z:
                continue
            if z > left + 1:
                break
            n = base + i
            lum = max(0.05, 1.0 - z / 15.0) ** 1.3
            c = (104, 92, 76) if n % 2 else (84, 76, 62)
            arch = [at(-1.5, 0.62, z), at(-1.5, 0.0, z)]
            arch += [at(-1.5 * math.cos(a * math.pi / 10), -0.75 * math.sin(a * math.pi / 10), z) for a in range(1, 10)]
            arch += [at(1.5, 0.0, z), at(1.5, 0.62, z)]
            pygame.draw.polygon(surf, [int(v * lum) for v in c], arch)
            if z > 0.8:
                pygame.draw.lines(surf, [int(v * lum) for v in (48, 60, 40)], False, arch, 1 if z > 3 else 2)
            for side in (-1, 1):  # le rebord ou vivent les rats
                pygame.draw.polygon(surf, [int(v * lum) for v in (134, 126, 108)], [at(side * 1.5, 0.45, z), at(side * 1.18, 0.45, z), at(side * 1.18, 0.45, z2), at(side * 1.5, 0.45, z2)])
                pygame.draw.polygon(surf, [int(v * lum) for v in (70, 72, 52)], [at(side * 1.18, 0.45, z), at(side * 1.18, 0.62, z), at(side * 1.18, 0.62, z2), at(side * 1.18, 0.45, z2)])
            w = (66, 176, 62) if n % 2 else (52, 152, 54)
            pygame.draw.polygon(surf, [int(v * (0.25 + 0.75 * lum)) for v in w], [at(-1.18, 0.62, z), at(1.18, 0.62, z), at(1.18, 0.62, z2), at(-1.18, 0.62, z2)])
            for q in range(3):  # l'ecume
                fx = ((n * 37 + q * 71) % 200) / 100.0 - 1.0
                a, b = at(fx, 0.62, z), at(fx, 0.62, z + 0.5)
                pygame.draw.line(surf, [int(v * (0.3 + 0.7 * lum)) for v in (178, 240, 150)], a, b, 1 if z > 3 else 2)
            if n % 9 == 0 and z > 0.9:  # une lampe au plafond
                p = at(0, -0.72, z)
                pygame.draw.circle(surf, (255, 226, 130), (int(p[0]), int(p[1])), max(1, int(9 / z)))
        if left < far:  # la lumiere du jour, au bout
            z = max(0.4, left)
            sun = [at(-1.5, 0.62, z)] + [at(-1.5 * math.cos(a * math.pi / 10), -0.75 * math.sin(a * math.pi / 10), z) for a in range(11)] + [at(1.5, 0.62, z)]
            pygame.draw.polygon(surf, (214, 238, 255), sun)
        seen = []
        for o in self.things:
            z = o["at"] - self.s
            if 0.75 < z < 15 and not o["hit"]:
                seen.append((z, o["x"], 0.64 + 0.03 * math.sin(t * 0.12 + o["at"]), o["kind"], self.pics[o["kind"]], 0.44 if o["kind"] not in ("biere", "coeur") else 0.28))
        for n in range(base // 4, base // 4 + 5):  # les rats, morts de peur
            z = n * 4 + 2 - self.s
            if 0.9 < z < 14 and z < left:
                f = (t // 6 + n) % 2
                hop = abs(math.sin(t * 0.25 + n)) * 0.09 if z < 7 else 0
                seen.append((z, (1 if n * 7 % 3 else -1) * 1.32, 0.46 - hop, "rat%d" % f, self.rats[f], 0.32))
        for z, wx, wy, name, img, size in sorted(seen, key=lambda e: -e[0]):
            pic = self.sprite(name, img, size * F / z)
            p = at(wx, wy, z)
            r = pic.get_rect(midbottom=(int(p[0]), int(p[1])))
            surf.blit(pic, r)
            if name[:3] != "rat":  # la partie sous l'eau, et les remous
                pygame.draw.ellipse(surf, (150, 226, 120), (r.x - 2, r.bottom - max(2, r.h // 7), r.w + 4, max(2, r.h // 5)), 0 if z > 5 else 0)
            elif z < 4.5 and (int(z * 3) % 3):
                img2 = g.font_s.render("Iiiik !", False, (255, 255, 255))
                surf.blit(img2, img2.get_rect(midbottom=(int(clamp(p[0], 20, W - 20)), max(34, r.top - 1))))
        self.draw_tube(surf, jx)
        if self.inv and (t // 4) % 2:
            red = pygame.Surface((W, H))
            red.fill((200, 30, 30))
            red.set_alpha(50)
            surf.blit(red, (0, 0))
        surf.fill((16, 18, 16), (0, 0, W, 18))
        self.draw_hud(surf)
        k = clamp(self.s / self.LEN, 0, 1)
        surf.fill((60, 70, 60), (190, 8, 130, 4))
        surf.fill((110, 230, 100), (190, 8, int(130 * k), 4))
        pygame.draw.circle(surf, (255, 226, 90), (190 + int(130 * k), 10), 4)
        g.text(surf, "SAMBRE", g.font_s, 330, 6, (255, 255, 255))
        if self.pt < 170:
            g.text(surf, "Gauche / Droite : évite les ordures !", g.font_m, W // 2, 34, (255, 240, 140), center=True)
        if self.over:
            g.text(surf, "Assommé par les ordures...", g.font_big, W // 2, 96, (255, 120, 100), center=True)

    def rnd_shake(self, t):
        return int(math.sin(t * 2.1) * self.shake * 0.5)

    def draw_tube(self, surf, jx):
        """Au premier plan : la chambre a air ou le heros est assis, et ses deux mains."""
        t = self.t
        y = 190 + int(math.sin(t * 0.13) * 3)
        lean = int(self.vx * 260)
        k = (20, 20, 24)
        pygame.draw.ellipse(surf, k, (W // 2 - 104 + jx, y - 4 + lean // 3, 208, 92))
        pygame.draw.ellipse(surf, (58, 60, 68), (W // 2 - 101 + jx, y - 1 + lean // 3, 202, 88))
        pygame.draw.arc(surf, (120, 124, 136), (W // 2 - 88 + jx, y + 5 + lean // 3, 176, 70), 0.6, 2.5, 3)
        pygame.draw.ellipse(surf, k, (W // 2 - 60 + jx, y + 20 + lean // 3, 120, 60))
        for side in (-1, 1):
            hx = W // 2 + side * 82 + jx + lean
            pygame.draw.line(surf, k, (hx + side * 26, H + 6), (hx, y + 14), 19)
            pygame.draw.line(surf, SKIN, (hx + side * 26, H + 6), (hx, y + 14), 15)
            pygame.draw.circle(surf, k, (hx, y + 10), 11)
            pygame.draw.circle(surf, SKIN, (hx, y + 10), 9)
            for q in range(3):
                pygame.draw.line(surf, (170, 116, 84), (hx - 4 + q * 4, y + 3), (hx - 4 + q * 4, y + 9))

    def draw_river(self, surf):
        g, t = self.g, self.t
        surf.fill((170, 194, 206))
        for x, h, w in ((90, 60, 90), (300, 76, 110)):
            pygame.draw.polygon(surf, (112, 118, 122), [(x - w, 112), (x - 8, 112 - h), (x + 8, 112 - h), (x + w, 112)])
        surf.fill((134, 96, 82), (0, 94, W, 46))
        for y in range(96, 140, 6):
            surf.fill((108, 74, 64), (0, y, W, 1))
            for x in range((y // 6 % 2) * 8, W, 16):
                surf.fill((108, 74, 64), (x, y, 1, 6))
        surf.fill((180, 174, 166), (0, 90, W, 5))
        pygame.draw.circle(surf, (40, 36, 36), (46, 116), 21)
        pygame.draw.circle(surf, (14, 16, 14), (46, 116), 17)
        pygame.draw.polygon(surf, (74, 170, 66), [(34, 122), (58, 122), (76, 146), (30, 146)])
        surf.fill((104, 112, 70), (0, 140, W, H - 140))
        for i in range(30):
            x = (i * 47 + t // 3) % (W + 20) - 10
            surf.fill((130, 138, 88), (x, 146 + i * 23 % 66, 14, 1))
        for i, n in enumerate(("sac", "pneu", "frigo", "caisse", "sac", "caddie", "baril", "sac", "pneu")):
            x, y = 20 + i * 44, 156 + (i * 29) % 44
            if abs(x - 210) > 26 or y > 190:
                surf.blit(self.sprite(n, self.pics[n], 24), (x - 12, y - 10 + int(math.sin(t * 0.06 + i) * 2)))
                surf.fill((104, 112, 70), (x - 14, y + 7, 28, 6))
        u = min(1.0, self.pt / 62.0) if self.talk == 0 else 1.0
        if u < 1:
            hero = pygame.Surface((80, 80), pygame.SRCALPHA)
            draw_front_hero(hero, 40, 66, t, 1.0, mic=False)
            hero = pygame.transform.rotate(hero, -u * 330)
            surf.blit(hero, hero.get_rect(center=(46 + int(u * 168), 112 - int(math.sin(u * math.pi) * 74) + int(u * 44))))
        else:
            y = 192 + int(math.sin(t * 0.08) * 2)
            surf.set_clip((0, 0, W, 180))
            draw_front_hero(surf, 214, y, t, 0.0, mic=False)
            surf.set_clip(None)
            pygame.draw.ellipse(surf, (150, 160, 104), (190, 176, 48, 7), 1)
            if self.live() and (self.pt > 80 or self.talk):
                draw_bubble(surf, g.font_m, self.END[min(self.talk, len(self.END) - 1)], 230, 132, 218, 142)
                if (t // 20) % 3:
                    g.text(surf, "ENTRÉE : continuer", g.font_m, W // 2, 30, (255, 240, 140), center=True)

    def bot(self, inp):
        if self.phase == "sortie":
            inp.start_pressed = self.pt % 30 == 29
        elif self.phase == "rapide":
            goal = next((x for at, x in self.rows if at - 1.0 > self.s - 0.4), 0.0)
            aim = self.x + self.vx * 6
            inp.right, inp.left = aim < goal - 0.04, aim > goal + 0.04


# ================================================================== NIVEAU 26 : LA DECHARGE
WASTE_SIZE = {"canette": 1, "bouteille": 1, "chaussure": 1, "carton": 2, "sac": 2, "pneu": 2, "caddie": 3, "frigo": 3}
_TRASH_LOOK = next(i for i, look in enumerate(PED_LOOKS) if look[0] == "zebre")


class TrashStage(StageBase):
    name = "Niveau 26 - La décharge"
    tips = ["Du haut du pont, les gens jettent tout dans la Sambre !",
            "Flèches : conduire la barque. Ramasse les ordures !",
            "Sac plein ? Vide-le au ponton contre des bières !",
            "Un rat nage avec une bière ? Attrape-la, c'est cadeau !",
            "Il faut au moins 45 kg avant la fin du temps."]
    TIME, NEED, BAG = 75 * 60, 45, 6
    INTRO = [["Tout ça dans notre Sambre !", "Ça va pas, non ?"], ["Je prends la barque, je ramasse", "tout, et hop, à la décharge !"]]
    RIVER = (92, 344)
    AREA = pygame.Rect(104, 68, 228, 134)  # l'eau, ou la barque peut aller
    DUMP = pygame.Rect(0, 96, 54, 76)

    def __init__(self, game):
        super().__init__(game)
        self.phase, self.pt, self.talk = "intro", 0, 0
        self.x, self.y, self.angle = 122.0, 134.0, 0.0
        self.vx = self.vy = 0.0
        self.moving = False
        self.left = self.TIME
        self.bag, self.kg, self.stun, self.full_t = [], 0, 0, 0
        self.items, self.lost = [], 0
        self.next = 30
        self.rat, self.rat_next, self.gifts = None, 480, 0
        self.people = [{"x": 122 + i * 38, "look": q, "hold": None, "k": 0} for i, q in enumerate([n for n in range(len(PED_LOOKS)) if n != _TRASH_LOOK][:6] * 2) if i < 6]
        self.pics = {n: pygame.transform.scale(make_waste(n), (13 + 3 * z, 12 + 3 * z)) for n, z in WASTE_SIZE.items()}
        self.ground = self.make_ground()

    def make_ground(self):
        s = pygame.Surface((W, H))
        rnd = random.Random(26)
        s.fill((104, 132, 74))
        for _ in range(500):
            s.fill(rnd.choice(((92, 118, 64), (118, 146, 84), (130, 122, 84))), (rnd.randrange(W), rnd.randrange(H), 3, 1))
        for x in (self.RIVER[0] - 6, self.RIVER[1]):  # les quais
            s.fill((150, 144, 136), (x, 50, 6, H))
            for y in range(50, H, 12):
                s.fill((112, 106, 100), (x, y, 6, 1))
        for x, y in ((368, 74), (366, 112), (370, 150), (367, 190), (24, 196), (62, 204), (70, 68)):  # les arbres
            pygame.draw.circle(s, (40, 62, 36), (x, y), 14)
            pygame.draw.circle(s, (62, 104, 52), (x - 1, y - 1), 12)
            pygame.draw.circle(s, (92, 138, 70), (x - 4, y - 4), 5)
        return s

    def used(self):
        return sum(WASTE_SIZE[n] for n in self.bag)

    def throw(self, x, y, tx, ty, kind):
        self.items.append({"kind": kind, "x0": x, "y0": y, "x": x, "y": y, "tx": tx, "ty": ty, "u": 0.0, "life": 0})

    def spot(self, x):
        """Ou tombe ce qu'on lache du pont : toujours dans l'eau, pas trop loin de celui qui jette."""
        return clamp(x + self.rnd.uniform(-34, 34), self.AREA.left + 8, self.AREA.right - 8), self.rnd.uniform(78, 156)

    def kind(self):
        return self.rnd.choice(("canette", "canette", "bouteille", "bouteille", "chaussure", "carton", "sac", "sac", "pneu", "caddie", "frigo"))

    def update(self, inp):
        self.tick()
        self.pt += 1
        g = self.g
        if self.over:
            self.over += 1
            return "dead" if self.over > 170 else None
        enter = inp.start_pressed or inp.space_pressed
        if self.phase == "intro":
            if enter and self.pt > 15:
                self.talk, self.pt = self.talk + 1, 0
                g.audio.play("block")
                if self.talk >= len(self.INTRO):
                    self.phase = "play"
                    g.audio.play("go")
            return None
        if self.phase == "fin":
            return "clear" if enter and self.pt > 60 else None
        self.left -= 1
        if self.left in (600, 180, 120, 60):
            g.audio.play("beep")
        self.move(inp)
        self.throwers()
        self.collect()
        self.swim_rat()
        if self.left <= 0:
            self.pt = 0
            if self.kg >= self.NEED:
                self.phase, self.items = "fin", []
                g.best_trash = max(self.kg, getattr(g, "best_trash", 0))
                g.audio.play("clear")
            else:
                self.over = 1
                g.audio.play("die")
        return None

    def move(self, inp):
        """La barque glisse un peu : elle prend sa vitesse et s'arrete en douceur."""
        self.stun = max(0, self.stun - 1)
        self.full_t = max(0, self.full_t - 1)
        dx, dy = int(inp.right) - int(inp.left), int(inp.down) - int(inp.up)
        self.moving = bool(dx or dy) and not self.stun
        v = 2.1 * (0.72 if dx and dy else 1.0) * (1 - 0.025 * self.used()) if self.moving else 0.0
        self.vx += (dx * v - self.vx) * 0.13
        self.vy += (dy * v - self.vy) * 0.13
        self.x = clamp(self.x + self.vx, self.AREA.left, self.AREA.right)
        self.y = clamp(self.y + self.vy, self.AREA.top, self.AREA.bottom)
        if self.moving:  # la proue tourne vers la ou l'on va, par le plus court chemin
            gap = (math.atan2(dy, dx) - self.angle + math.pi) % (2 * math.pi) - math.pi
            self.angle += gap * 0.16

    def swim_rat(self):
        """De temps en temps, un petit rat traverse la Sambre avec une biere : un bonus a attraper."""
        r = self.rat
        if r is None:
            self.rat_next -= 1
            if self.rat_next <= 0:
                d = self.rnd.choice((-1, 1))
                self.rat = {"d": d, "x": float(self.RIVER[0] + 10 if d > 0 else self.RIVER[1] - 10), "y": self.rnd.uniform(92, 180), "beer": True}
                self.g.audio.play("splash")
            return
        r["x"] += r["d"] * (0.62 if r["beer"] else 1.2)
        if r["beer"] and not self.stun and math.hypot(r["x"] - self.x, r["y"] - self.y) < 22:
            r["beer"] = False
            self.gifts += 1
            self.g.add_beer(3)
            self.pop("Merci, le rat ! +3 bières", self.x, self.y - 16, (255, 226, 90), 80)
            self.spray(r["x"], r["y"], (255, 252, 240), 14, 2.4)
        if not self.RIVER[0] + 8 < r["x"] < self.RIVER[1] - 8:
            self.rat, self.rat_next = None, self.rnd.randint(660, 960)

    def draw_rat(self, surf):
        r, t = self.rat, self.t
        s = pygame.Surface((46, 34), pygame.SRCALPHA)
        k, fur, pink = (24, 20, 24), (128, 116, 118), (240, 160, 164)
        wag = int(math.sin(t * 0.25) * 3)
        pygame.draw.lines(s, pink, False, [(12, 23), (6, 23 + wag), (0, 22 - wag)], 2)
        pygame.draw.ellipse(s, k, (9, 15, 25, 14))
        pygame.draw.ellipse(s, fur, (10, 16, 23, 12))
        pygame.draw.circle(s, k, (28, 12), 4)
        pygame.draw.circle(s, pink, (28, 12), 3)
        pygame.draw.ellipse(s, k, (25, 13, 18, 12))
        pygame.draw.ellipse(s, fur, (26, 14, 15, 10))
        pygame.draw.circle(s, pink, (42, 19), 2)
        s.fill(k, (34, 16, 2, 2))
        if r["d"] < 0:
            s = pygame.transform.flip(s, True, False)
        x, y = int(r["x"]), int(r["y"] + math.sin(t * 0.12) * 1.5)
        for q in range(3):
            pygame.draw.circle(surf, (206, 226, 220), (x - r["d"] * (18 + q * 6), y + 5), 2 + q, 1)
        surf.blit(s, (x - 23, y - 17))
        if r["beer"]:  # la biere, sur son dos
            pygame.draw.circle(surf, (255, 240, 150), (x - r["d"] * 3, y - 12), 11 + (t // 8) % 2, 1)
            surf.blit(self.g.art.beer, self.g.art.beer.get_rect(center=(x - r["d"] * 3, y - 11)))

    def throwers(self):
        self.next -= 1
        if self.next <= 0:
            self.next = self.rnd.randint(62, 86)
            p = self.rnd.choice(self.people)
            if p["hold"] is None:
                p["hold"], p["k"] = self.kind(), 28
        for p in self.people:
            if p["hold"]:
                p["k"] -= 1
                if p["k"] <= 0:
                    tx, ty = self.spot(p["x"])
                    self.throw(p["x"], 44, tx, ty, p["hold"])
                    self.g.audio.play("swing")
                    p["hold"] = None

    def collect(self):
        g = self.g
        for o in self.items:
            if o["u"] < 1:
                o["u"] = min(1.0, o["u"] + 0.02)
                o["x"] = o["x0"] + (o["tx"] - o["x0"]) * o["u"]
                o["y"] = o["y0"] + (o["ty"] - o["y0"]) * o["u"]
                if o["u"] == 1:
                    g.audio.play("splash")
                    if math.hypot(o["x"] - self.x, o["y"] - self.y) < 9 and not self.stun:  # sur la tete !
                        self.stun = 40
                        g.audio.play("hit")
                        self.pop("Aïe, ma tête !", self.x, self.y - 14, (255, 130, 110))
                continue
            o["y"] += 0.16  # le courant l'emporte
            if o["y"] > H + 6:
                o["life"] = -1
                self.lost += 1
                continue
            if not self.stun and math.hypot(o["x"] - self.x, o["y"] - self.y) < 17:
                size = WASTE_SIZE[o["kind"]]
                if self.used() + size <= self.BAG:
                    o["life"] = -1
                    self.bag.append(o["kind"])
                    g.audio.play("puck")
                    self.pop("+%d kg" % size, self.x, self.y - 12)
                elif not self.full_t:
                    self.full_t = 70
                    g.audio.play("wrong")
        self.items = [o for o in self.items if o["life"] >= 0]
        if self.bag and self.x < 124 and abs(self.y - self.DUMP.centery) < 26:
            n = self.used()
            self.kg += n
            beers = (n + 1) // 2 + (n == self.BAG)
            g.add_beer(beers)
            self.pop("+%d kg" % n, 78, 100, (150, 240, 150))
            self.pop("+%d bière%s" % (beers, "s" if beers > 1 else ""), 82, 116, (255, 226, 90))
            self.spray(30, 130, (255, 214, 90), 16, 3)
            self.bag = []

    # ------------------------------------------ dessin
    def draw(self, surf):
        g, t = self.g, self.t
        surf.blit(self.ground, (0, 0))
        k = (26, 24, 28)
        clean = 1.0 if self.phase == "fin" else clamp(self.kg / 65.0, 0, 0.85)  # l'eau redevient bleue
        a, b = (104, 112, 66), (74, 148, 196)
        water = [int(a[i] + (b[i] - a[i]) * clean) for i in range(3)]
        x0, x1 = self.RIVER
        surf.fill(water, (x0, 40, x1 - x0, H))
        for i in range(26):
            y = (i * 37 + t * 0.35) % 170 + 46
            surf.fill([min(255, v + 26) for v in water], (x0 + 6 + (i * 43) % (x1 - x0 - 24), int(y), 12, 1))
        self.draw_dump(surf)
        for o in self.items:  # ce qui flotte, puis la barque, puis ce qui vole
            if o["u"] >= 1:
                pic = self.pics[o["kind"]]
                bob = int(math.sin(t * 0.08 + o["x"]) * 1.5)
                surf.blit(pic, pic.get_rect(center=(int(o["x"]), int(o["y"]) + bob)))
        if self.rat:
            self.draw_rat(surf)
        self.draw_hero(surf)
        surf.fill(k, (0, 18, W, 34))  # le pont
        surf.fill((158, 152, 146), (0, 20, W, 28))
        for x in range(0, W, 14):
            surf.fill((132, 126, 122), (x, 20, 1, 28))
        surf.fill((206, 200, 190), (0, 46, W, 4))
        for x in range(4, W, 12):
            surf.fill((110, 104, 100), (x, 47, 2, 5))
        for i, p in enumerate(self.people):
            up = 3 if p["hold"] and p["k"] < 12 else 0
            img = make_top_ped(p["look"], 0 if not p["hold"] else (t // 6) % 4, 4)
            surf.blit(img, img.get_rect(center=(p["x"], 34 + up)))
            if p["hold"]:
                pic = self.pics[p["hold"]]
                surf.blit(pic, pic.get_rect(center=(p["x"] + 9, 40 + up)))
        for o in self.items:
            if o["u"] < 1:
                r = 3 + int(5 * o["u"])  # l'ombre dit ou ca va tomber
                pygame.draw.ellipse(surf, (40, 44, 36), (int(o["tx"]) - r, int(o["ty"]) - r // 2, r * 2, r), 1 if o["u"] < 0.4 else 0)
                pic = pygame.transform.rotate(self.pics[o["kind"]], o["u"] * 540)
                surf.blit(pic, pic.get_rect(center=(int(o["x"]), int(o["y"] - math.sin(o["u"] * math.pi) * 34))))
        self.draw_bar(surf)
        self.draw_fx(surf)
        self.draw_words(surf)

    def draw_hero(self, surf):
        """La barque vue du ciel, ses rames, le sac qui gonfle a l'arriere et le heros."""
        t = self.t
        ashore = self.phase == "intro"  # il attend encore sur le ponton
        x, y = int(self.x), int(self.y + math.sin(t * 0.07) * 1.2)
        k, wood, dark = (34, 24, 20), (176, 118, 64), (122, 78, 42)
        speed = math.hypot(self.vx, self.vy)
        if speed > 0.5:  # le sillage
            for q in range(1, 4):
                bx, by = x - math.cos(self.angle) * (18 + q * 7), y - math.sin(self.angle) * (18 + q * 7)
                pygame.draw.circle(surf, (190, 214, 200), (int(bx), int(by)), 3 + q * 2, 1)
        s = pygame.Surface((68, 68), pygame.SRCALPHA)
        row = math.sin(t * 0.22) * 7 if self.moving else 3
        for side in (-1, 1):  # les rames
            a, b = (36, 34 + side * 8), (36 - row, 34 + side * 23)
            pygame.draw.line(s, k, a, b, 4)
            pygame.draw.line(s, (214, 176, 120), a, b, 2)
            pygame.draw.circle(s, k, (int(b[0]), int(b[1])), 4)
            pygame.draw.circle(s, (214, 176, 120), (int(b[0]), int(b[1])), 3)
        hull = [(10, 24), (40, 22), (54, 28), (61, 34), (54, 40), (40, 46), (10, 44)]
        pygame.draw.polygon(s, k, [(px + (1 if px > 34 else -1), py + (1 if py > 34 else -1)) for px, py in hull])
        pygame.draw.polygon(s, wood, hull)
        pygame.draw.polygon(s, dark, [(13, 27), (40, 25), (52, 31), (56, 34), (52, 37), (40, 43), (13, 41)])
        for px in (19, 30, 45):
            s.fill(wood, (px, 27, 3, 15))
        n = self.used()
        if n:
            r = 4 + n
            pygame.draw.circle(s, (20, 20, 24), (17, 34), r + 1)
            pygame.draw.circle(s, (62, 64, 76), (17, 34), r)
            pygame.draw.circle(s, (112, 116, 132), (15, 32), 2)
        man = pygame.Surface((38, 38), pygame.SRCALPHA)
        man.blit(make_top_ped(_TRASH_LOOK, (t // 7) % 4 if self.moving else 0, 0), (13, 10))
        for q in range(3):
            pygame.draw.line(man, HAIR if q % 2 else HAIR_DK, (20, 17 + q * 2), (14, 16 + q * 3 + (t // 6) % 2), 2)
        pygame.draw.circle(man, (36, 70, 170), (22, 19), 4)
        man.fill((24, 46, 120), (25, 17, 4, 5))
        if ashore:
            surf.blit(man, man.get_rect(center=(76, 134)))
        else:
            s.blit(man, (14, 15))
        s = pygame.transform.rotate(s, -math.degrees(self.angle))
        surf.blit(s, s.get_rect(center=(x, y)))
        if self.stun:
            for q in range(3):
                a = t * 0.2 + q * 2.1
                surf.fill((255, 230, 90), (int(x + math.cos(a) * 12), int(y - 10 + math.sin(a) * 4), 3, 3))

    def draw_dump(self, surf):
        g, d = self.g, self.DUMP
        k = (26, 24, 28)
        surf.fill((122, 104, 80), (0, d.y - 6, d.w + 8, d.h + 12))
        surf.fill(k, (60, d.centery - 15, 45, 30))  # le ponton
        for x in range(61, 103, 6):
            surf.fill((168, 122, 76), (x, d.centery - 14, 5, 28))
        pygame.draw.rect(surf, k, (2, d.y, d.w - 4, d.h), border_radius=3)
        pygame.draw.rect(surf, (52, 128, 74), (4, d.y + 2, d.w - 8, d.h - 4), border_radius=3)
        pygame.draw.rect(surf, (34, 40, 38), (9, d.y + 8, d.w - 18, d.h - 16))
        heap = ("sac", "carton", "pneu", "bouteille", "frigo", "sac", "caddie", "canette", "sac", "carton", "pneu", "sac")
        for i in range(min(len(heap), self.kg // 4 + 1)):  # le tas monte
            pic = self.pics[heap[i]]
            surf.blit(pic, pic.get_rect(center=(18 + (i * 13) % 22, d.bottom - 18 - (i * 9) % 46)))
        surf.fill(k, (0, d.y - 20, 70, 14))
        surf.fill((250, 214, 70), (1, d.y - 19, 68, 12))
        img = g.font_s.render("DÉCHARGE", False, k)
        surf.blit(img, img.get_rect(center=(35, d.y - 12)))
        if self.bag and (self.t // 12) % 2:  # une fleche, des qu'on a quelque chose a vider
            pygame.draw.polygon(surf, (255, 240, 120), [(106, d.centery), (117, d.centery - 7), (117, d.centery + 7)])

    def draw_bar(self, surf):
        g = self.g
        surf.fill((18, 16, 26), (0, 0, W, 18))
        self.draw_hud(surf, hearts=False)
        n = self.used()
        g.text(surf, "SAC", g.font_s, 64, 6, (255, 255, 255))
        for i in range(self.BAG):
            col = (74, 72, 90) if i >= n else (240, 90, 70) if n == self.BAG else (120, 220, 130)
            surf.fill(col, (92 + i * 9, 5, 7, 9))
        g.text(surf, "%d / %d kg" % (self.kg, self.NEED), g.font_m, 162, 4, (150, 240, 150) if self.kg >= self.NEED else (255, 255, 255))
        sec = max(0, (self.left + 59) // 60)
        g.text(surf, "%d:%02d" % (sec // 60, sec % 60), g.font_m, 350, 4, (255, 110, 90) if sec <= 10 and (self.t // 15) % 2 else (255, 226, 90))

    def draw_words(self, surf):
        g, t = self.g, self.t
        if self.full_t and self.phase == "play" and not self.over:
            g.text(surf, "Sac plein ! À la décharge !", g.font_m, 218, 198, (255, 150, 110), center=True)
        if self.phase == "intro" and self.live() and self.talk < len(self.INTRO):
            draw_bubble(surf, g.font_m, self.INTRO[self.talk], 150, 112, 78, 122)
        elif self.phase == "fin":
            panel = pygame.Surface((236, 104), pygame.SRCALPHA)
            panel.fill((14, 16, 30, 215))
            surf.blit(panel, (100, 66))
            stars = 1 + (self.kg >= 60) + (self.kg >= 75)
            for i in range(3):
                pts = [(184 + i * 34 + math.cos(q * math.pi / 5 - math.pi / 2) * (12 if q % 2 == 0 else 5), 86 + math.sin(q * math.pi / 5 - math.pi / 2) * (12 if q % 2 == 0 else 5)) for q in range(10)]
                pygame.draw.polygon(surf, (255, 214, 70) if i < stars else (70, 70, 90), pts)
            g.text(surf, "%d kg d'ordures ramassés !" % self.kg, g.font_m, 218, 112, (255, 255, 255), center=True)
            g.text(surf, "Ton record : %d kg" % getattr(g, "best_trash", self.kg), g.font_s, 218, 128, (255, 226, 90), center=True)
            g.text(surf, "La Sambre est toute propre. Santé !", g.font_s, 218, 142, (160, 220, 255), center=True)
        elif self.over:
            panel = pygame.Surface((236, 56), pygame.SRCALPHA)
            panel.fill((30, 12, 16, 215))
            surf.blit(panel, (100, 88))
            g.text(surf, "Temps écoulé !", g.font_big, 218, 104, (255, 130, 110), center=True)
            g.text(surf, "%d kg sur %d : la Sambre est encore sale..." % (self.kg, self.NEED), g.font_s, 218, 128, (255, 255, 255), center=True)
        if (self.phase == "intro" or self.phase == "fin" and self.pt > 60) and self.live() and (t // 20) % 3:
            g.text(surf, "ENTRÉE : continuer", g.font_m, 218, 158 if self.phase == "fin" else 196, (255, 240, 140), center=True)

    def bot(self, inp):
        if self.phase != "play":
            inp.start_pressed = self.pt % 70 == 69
            return
        room = self.BAG - self.used()
        near = [o for o in self.items if o["u"] > 0.8 and WASTE_SIZE[o["kind"]] <= room and o["y"] < 200]
        if room <= 0 or not near or (self.bag and self.left < 260):
            tx, ty = (108, 134) if self.bag else (218, 110)
        else:
            o = min(near, key=lambda q: math.hypot(q["x"] - self.x, q["y"] - self.y) - 14 * WASTE_SIZE[q["kind"]])
            tx, ty = o["x"], o["y"]
        inp.right, inp.left = self.x < tx - 2, self.x > tx + 2
        inp.down, inp.up = self.y < ty - 2, self.y > ty + 2


# ================================================================== LES NIVEAUX RACONTES (5 ter, 8 bis, 27 a 32)
class TaleStage(StageBase):
    """Un niveau en plusieurs phases : des dialogues qui attendent ENTREE, puis le jeu. do_<phase> fait avancer, draw_<phase> dessine."""
    first = "intro"
    fail = "Raté !"
    TALKS = {}  # phase -> [(qui, [lignes])]
    SPOTS = {}  # qui -> (x, y) de la bouche

    def __init__(self, game):
        super().__init__(game)
        self.phase, self.pt, self.talk = self.first, 0, 0

    def go(self, phase):
        self.phase, self.pt, self.talk = phase, 0, 0
        self.pops = []

    def chat(self, inp):
        """Vrai quand toutes les repliques de la phase sont passees."""
        if (inp.start_pressed or inp.space_pressed) and self.pt > 15:
            self.talk, self.pt = self.talk + 1, 0
            self.g.audio.play("block")
        return self.talk >= len(self.TALKS[self.phase])

    def lose(self):
        if not self.over:
            self.over = 1
            self.g.audio.play("die")

    def ouch(self, text, x, y):
        self.hearts -= 1
        self.g.audio.play("hurt")
        self.pop(text, x, y, (255, 130, 110))
        if self.hearts <= 0:
            self.lose()

    def update(self, inp):
        self.tick()
        if self.over:
            self.over += 1
            return "dead" if self.over > 160 else None
        self.pt += 1
        return getattr(self, "do_" + self.phase)(inp)

    def draw(self, surf):
        getattr(self, "draw_" + self.phase)(surf)
        self.draw_fx(surf)
        if self.over:
            self.panel(surf, 78, [(self.g.font_big, self.fail, (255, 130, 110)), (self.g.font_s, self.why(), (255, 255, 255))])

    def why(self):
        return "On recommence !"

    def draw_talk(self, surf, y=196):
        g = self.g
        lines = self.TALKS[self.phase]
        if self.live() and self.talk < len(lines):
            who, text = lines[self.talk]
            x, ty = self.SPOTS[who]
            draw_bubble(surf, g.font_m, text, x, ty - 10, x, ty)
            self.hint(surf, y)

    def hint(self, surf, y=196, text="ENTRÉE : continuer"):
        if (self.t // 20) % 3 and self.live():
            self.g.text(surf, text, self.g.font_m, W // 2, y, (255, 240, 140), center=True)

    def panel(self, surf, y, lines, stars=None):
        """Un cadre sombre au milieu : des lignes, et jusqu'a trois etoiles."""
        if not self.live() and not self.over:  # la place est prise par « NIVEAU TERMINE »
            return
        h = 14 + 17 * len(lines) + (24 if stars is not None else 0)
        w = max(f.size(tx)[0] for f, tx, _c in lines) + 28
        box = pygame.Surface((w, h), pygame.SRCALPHA)
        box.fill((14, 16, 30, 220))
        surf.blit(box, (W // 2 - w // 2, y))
        y += 16
        if stars is not None:
            for i in range(3):
                pts = [(W // 2 - 34 + i * 34 + math.cos(q * math.pi / 5 - math.pi / 2) * (12 if q % 2 == 0 else 5), y + math.sin(q * math.pi / 5 - math.pi / 2) * (12 if q % 2 == 0 else 5)) for q in range(10)]
                pygame.draw.polygon(surf, (255, 214, 70) if i < stars else (70, 70, 90), pts)
            y += 24
        for f, tx, c in lines:
            self.g.text(surf, tx, f, W // 2, y, c, center=True)
            y += 17

    def bot(self, inp):
        if self.phase in self.TALKS or not hasattr(self, "bot_" + self.phase):
            inp.start_pressed = self.pt % 70 == 69
        else:
            getattr(self, "bot_" + self.phase)(inp)


def shade_sky(surf, a, b, h):
    """Un ciel en degrade, de a (en haut) vers b (a la hauteur h)."""
    for y in range(0, h, 4):
        k = y / float(h)
        surf.fill([int(a[i] + (b[i] - a[i]) * k) for i in range(3)], (0, y, W, 4))


def draw_person(surf, x, feet, t, shirt=(90, 120, 170), hair=(70, 46, 30), skin=SKIN, arms="down", apron=False, big=False):
    """Un personnage de face, tout simple (46 px). arms : down, up, right, left."""
    k = (26, 22, 26)
    bob = int(math.sin(t * 0.07 + x) * 1.2)
    top = feet - 32 + bob
    for sx in (-6, 1):
        pygame.draw.rect(surf, k, (x + sx - 1, feet - 13, 7, 13))
        surf.fill((56, 58, 82), (x + sx, feet - 13, 5, 10))
    wide = 12 if big else 10
    for side in (-1, 1):
        a = (x + side * (wide - 2), top + 5)
        b = {"down": (x + side * (wide + 2), top + 17), "up": (x + side * (wide + 3), top - 9 + int(math.sin(t * 0.3 + side) * 2)),
             "right": (x + wide + 10, top + 8 + side), "left": (x - wide - 10, top + 8 + side)}[arms]
        pygame.draw.line(surf, k, a, b, 6)
        pygame.draw.line(surf, shirt, a, ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2), 4)
        pygame.draw.line(surf, skin, ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2), b, 4)
    pygame.draw.rect(surf, k, (x - wide, top, wide * 2, 21), border_radius=3)
    pygame.draw.rect(surf, shirt, (x - wide + 1, top + 1, wide * 2 - 2, 19), border_radius=2)
    if apron:
        surf.fill((242, 240, 232), (x - 6, top + 5, 12, 19))
    pygame.draw.circle(surf, k, (x, top - 7), 9)
    pygame.draw.circle(surf, skin, (x, top - 7), 8)
    pygame.draw.ellipse(surf, hair, (x - 8, top - 16, 16, 8))
    for ex in (-4, 2):
        surf.fill(k, (x + ex, top - 8, 2, 2))
    surf.fill((150, 60, 54), (x - 2, top - 3, 5, 1 if arms != "up" else 3))


def make_mug(mine):
    """Une chope de 20 x 24 ; celles du heros portent un grand M."""
    s = pygame.Surface((24, 26), pygame.SRCALPHA)
    k = (40, 26, 20)
    pygame.draw.rect(s, k, (15, 9, 8, 12), 3, border_radius=4)
    pygame.draw.rect(s, k, (1, 5, 17, 21), border_radius=2)
    s.fill((236, 166, 44), (3, 7, 13, 17))
    s.fill((252, 208, 96), (4, 9, 2, 14))
    pygame.draw.ellipse(s, k, (0, 0, 19, 10))
    pygame.draw.ellipse(s, (255, 252, 240), (1, 1, 17, 8))
    if mine:
        s.fill((255, 255, 255), (3, 10, 13, 12))
        for x, y, w, h in ((4, 11, 2, 10), (13, 11, 2, 10), (6, 12, 2, 3), (11, 12, 2, 3), (8, 14, 3, 3)):
            s.fill((206, 30, 40), (x, y, w, h))
    return s


# ================================================================== NIVEAU 5 TER : LA NEIGE
SNOW_STROKES = {"M": [[(0, 1), (0, 0), (0.5, 0.6), (1, 0), (1, 1)]], "U": [[(0, 0), (0, 0.75), (0.3, 1), (0.7, 1), (1, 0.75), (1, 0)]],
                "L": [[(0, 0), (0, 1), (1, 1)]], "E": [[(1, 0), (0, 0), (0, 1), (1, 1)], [(0, 0.5), (0.8, 0.5)]], "T": [[(0, 0), (1, 0)], [(0.5, 0), (0.5, 1)]]}


class SnowStage(TaleStage):
    name = "Niveau 5 ter - Pipi dans la neige"
    tips = ["Avec l'argent des frites, on va boire quelques bières...",
            "Il neige sur Charleroi, et la vessie est pleine !",
            "ESPACE maintenu : faire pipi. Flèches : viser.",
            "Écris MULET dans la neige en suivant le modèle !"]
    first = "bieres"
    fail = "La vessie est vide !"
    TALKS = {"bieres": [("hero", ["Les frites, ça rapporte !", "Allez, une petite bière."]), ("hero", ["Oh, il neige !", "Une deuxième, pour se réchauffer."]),
                        ("hero", ["Et une troichième...", "Chanté, Charleroi !"]), ("hero", ["Oufti, ça tourne... et faut", "vraiment que j'aille au petit coin !"])]}
    SPOTS = {"hero": (206, 96)}
    TANK, NEED = 1500.0, 60
    BOX = (46, 64)

    def __init__(self, game):
        super().__init__(game)
        self.street = make_belfry_street()
        cold = pygame.Surface((W, H))
        cold.fill((150, 170, 214))
        self.street.blit(cold, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        for x in range(0, W, 3):  # la neige sur le trottoir
            self.street.fill((226, 232, 244), (x, K_GROUND - 9 + self.rnd.randrange(3), 3, H))
        self.flakes = [[self.rnd.randrange(W), self.rnd.randrange(H), self.rnd.uniform(0.5, 1.3)] for _ in range(70)]
        self.paths, self.dots = [], []
        for i, ch in enumerate("MULET"):
            for line in SNOW_STROKES[ch]:
                pts = [(40 + i * 64 + px * self.BOX[0], 58 + py * self.BOX[1]) for px, py in line]
                self.paths.append(pts)
                for a, b in zip(pts, pts[1:]):
                    n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 3))
                    self.dots += [(a[0] + (b[0] - a[0]) * q / n, a[1] + (b[1] - a[1]) * q / n) for q in range(n + 1)]
        self.wet = [False] * len(self.dots)
        self.miss, self.tank = 0, self.TANK
        self.x, self.y, self.flow = 40.0, 126.0, False
        self.ground = pygame.Surface((W + 12, H + 12))
        self.ground.fill((236, 241, 250))
        for _ in range(420):
            x, y = self.rnd.randrange(W), self.rnd.randrange(H)
            self.ground.fill(self.rnd.choice(((222, 230, 244), (248, 251, 255), (212, 222, 240))), (x, y, self.rnd.randrange(2, 9), 1))
        self.stain = pygame.Surface((W, H), pygame.SRCALPHA)
        self.guide = pygame.Surface((W, H), pygame.SRCALPHA)
        for pts in self.paths:
            for r, c in ((5, (110, 140, 190, 70)), (1, (80, 110, 170, 150))):
                for a, b in zip(pts, pts[1:]):
                    n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1])))
                    for q in range(0, n + 1, 1 if r > 1 else 4):
                        pygame.draw.circle(self.guide, c, (int(a[0] + (b[0] - a[0]) * q / n), int(a[1] + (b[1] - a[1]) * q / n)), r)

    def drift(self):
        """L'ivresse : le jet derive doucement, d'un cote puis de l'autre."""
        t = self.t
        return math.sin(t / 41.0) * 0.5 + math.sin(t / 15.0) * 0.25, math.sin(t / 33.0 + 1) * 0.4

    def cover(self):
        return 100 * sum(self.wet) // len(self.wet)

    def score(self):
        return max(0, self.cover() - min(20, self.miss // 25))

    def do_bieres(self, inp):
        self.snow()
        if self.pt == 40:
            self.g.add_beer(1)
        if self.chat(inp):
            self.go("neige")

    def snow(self):
        for f in self.flakes:
            f[0] = (f[0] + math.sin(self.t * 0.02 + f[2] * 9) * 0.5) % W
            f[1] = (f[1] + f[2]) % H

    def do_neige(self, inp):
        self.snow()
        dx, dy = self.drift()
        v = 1.35
        self.x = clamp(self.x + dx + (int(inp.right) - int(inp.left)) * v, 14, W - 14)
        self.y = clamp(self.y + dy + (int(inp.down) - int(inp.up)) * v, 36, 158)
        self.flow = bool(inp.space) and self.tank > 0
        if self.flow:
            self.tank -= 1
            near = False
            for i, (px, py) in enumerate(self.dots):
                d = abs(px - self.x) + abs(py - self.y)
                if d < 14:
                    near = True
                    if d < 9:
                        self.wet[i] = True
            self.miss += not near
            for _ in range(2):
                x, y = int(self.x + random.uniform(-2, 2)), int(self.y + random.uniform(-2, 2))
                pygame.draw.circle(self.stain, (232, 196, 60, 255), (x, y), 4)
                pygame.draw.circle(self.stain, (250, 222, 96, 255), (x, y - 1), 2)
        if self.cover() >= 97 or self.tank <= 0:
            if self.score() >= self.NEED:
                self.go("fin")
                self.g.add_beer(4 + (self.score() >= 75) * 2 + (self.score() >= 90) * 3)
                self.g.audio.play("clear")
            else:
                self.lose()

    def do_fin(self, inp):
        self.snow()
        return "clear" if inp.start_pressed and self.pt > 50 else None

    def why(self):
        return "Lisible à %d %% : il en faut %d..." % (self.score(), self.NEED)

    def draw_flakes(self, surf):
        for x, y, v in self.flakes:
            surf.fill((255, 255, 255) if self.phase == "bieres" else (206, 218, 238), (int(x), int(y), 2 if v > 0.9 else 1, 2 if v > 0.9 else 1))

    def draw_bieres(self, surf):
        g, t = self.g, self.t
        sway = int(math.sin(t * 0.04) * self.talk * 3)
        surf.blit(self.street, (sway, 0))
        if sway:
            surf.blit(self.street, (sway - W if sway > 0 else sway + W, 0))
        hero = pygame.Surface((64, 66), pygame.SRCALPHA)
        draw_hero_drinking(hero, 10, 66, t, g.art)
        hero = pygame.transform.rotate(pygame.transform.scale(hero, (96, 99)), math.sin(t * 0.05) * self.talk * 3)
        pygame.draw.rect(surf, (40, 28, 24), (238, 168, 92, 30))  # une petite table, dehors
        pygame.draw.rect(surf, (150, 98, 58), (234, 162, 100, 9), border_radius=2)
        pygame.draw.rect(surf, (244, 248, 255), (234, 160, 100, 3))
        surf.blit(hero, hero.get_rect(midbottom=(200, K_GROUND + 14)))
        for i in range(min(3, self.talk)):  # les verres vides
            pygame.draw.rect(surf, (40, 34, 34), (244 + i * 26, 144, 14, 17), 2)
            surf.fill((250, 248, 236), (246 + i * 26, 156, 10, 3))
        self.draw_flakes(surf)
        self.draw_talk(surf, 26)

    def draw_neige(self, surf):
        g, t = self.g, self.t
        ox, oy = int(math.sin(t * 0.031) * 4), int(math.sin(t * 0.043) * 3)
        surf.blit(self.ground, (ox - 6, oy - 6))
        surf.blit(self.guide, (ox, oy))
        surf.blit(self.stain, (ox, oy))
        for side in (-1, 1):  # le bout des baskets
            pygame.draw.ellipse(surf, (150, 164, 196), (192 + side * 46 - 21, 190, 44, 40))
            pygame.draw.ellipse(surf, (30, 28, 34), (192 + side * 46 - 18, 186, 36, 44))
            pygame.draw.ellipse(surf, (244, 244, 246), (192 + side * 46 - 16, 188, 32, 42))
            for q in range(3):
                surf.fill((120, 124, 140), (192 + side * 46 - 7, 199 + q * 6, 14, 2))
        ax, ay = self.x + ox, self.y + oy
        if self.flow:
            for q in range(26):
                u = q / 25.0
                x = 192 + (ax - 192) * u + math.sin(t * 0.7 + q * 0.6) * 0.8
                y = 222 + (ay - 222) * u - math.sin(u * math.pi) * 34
                pygame.draw.circle(surf, (250, 218, 80) if q % 3 else (255, 244, 176), (int(x), int(y)), max(1, int(4 - 2.4 * u)))
            for q in range(3):  # ca fume, dans le froid
                r = (t * 0.6 + q * 9) % 26
                pygame.draw.circle(surf, (250, 252, 255), (int(ax + math.sin(t * 0.05 + q) * 6), int(ay - r)), max(1, int(4 - r / 8)), 1)
        else:
            pygame.draw.circle(surf, (214, 60, 50), (int(ax), int(ay)), 6, 1)
            surf.fill((214, 60, 50), (int(ax) - 1, int(ay) - 1, 3, 3))
        self.draw_flakes(surf)
        surf.fill((24, 26, 44), (0, 0, W, 18))
        g.text(surf, "VESSIE", g.font_s, 6, 6, (255, 255, 255))
        surf.fill((60, 62, 84), (52, 6, 88, 7))
        surf.fill((250, 214, 70), (52, 6, int(88 * self.tank / self.TANK), 7))
        g.text(surf, "Lisible : %d %%" % self.score(), g.font_m, 156, 4, (150, 240, 150) if self.score() >= self.NEED else (255, 255, 255))
        g.text(surf, "il faut %d %%" % self.NEED, g.font_s, 306, 6, (210, 214, 230))
        if self.pt < 260 and self.phase == "neige":
            g.text(surf, "ESPACE maintenu : pipi    Flèches : viser", g.font_m, W // 2, 172, (255, 246, 190), center=True)

    def draw_fin(self, surf):
        g = self.g
        self.flow = False
        self.draw_neige(surf)
        n = self.score()
        self.panel(surf, 142, [(g.font_m, "MULET, signé à %d %% !" % n, (255, 226, 90))], stars=1 + (n >= 75) + (n >= 90))
        self.hint(surf, 206)

    def bot_neige(self, inp):
        i = next((q for q, w in enumerate(self.wet) if not w), None)
        if i is None:
            return
        tx, ty = self.dots[i]
        inp.space = abs(tx - self.x) + abs(ty - self.y) < 12
        inp.right, inp.left = self.x < tx - 1, self.x > tx + 1
        inp.down, inp.up = self.y < ty - 1, self.y > ty + 1


# ================================================================== NIVEAU 8 BIS : LES BIERES AU COMPTOIR
class SlideStage(TaleStage):
    name = "Niveau 8 bis - Les bières au comptoir"
    tips = ["Avant le bingo, on a soif ! Le patron lance les bières sur le comptoir.",
            "HAUT : commander. ESPACE : attraper la chope qui passe !",
            "Prends seulement celles qui ont un M, comme Mulet.",
            "Les autres sont pour les clients au bout du bar : laisse passer !"]
    fail = "Dehors !"
    TALKS = {"intro": [("patron", ["Salut, Mulet !", "Commande, et je te la lance !"]), ("client", ["Et touche pas à la mienne, hein !"]), ("hero", ["Que les M, promis !"])],
             "fin": [("hero", ["Aaah... Huit bières,", "me v'là prêt pour le bingo !"])]}
    SPOTS = {"patron": (50, 74), "client": (300, 74), "hero": (192, 74)}
    GOAL, TIME, TOP, HAND = 8, 95 * 60, 148, 192

    def __init__(self, game):
        super().__init__(game)
        self.room = make_bar_room()
        self.mugs, self.orders, self.wait = [], 0, 60
        self.drunk, self.left, self.grab, self.drink = 0, self.TIME, 0, 0
        self.pics = {True: make_mug(True), False: make_mug(False)}
        self.throw_t = 0
        self.skip = 0

    def do_intro(self, inp):
        if self.chat(inp):
            self.go("jeu")

    def do_fin(self, inp):
        return "clear" if self.chat(inp) else None

    def do_jeu(self, inp):
        g = self.g
        self.left -= 1
        self.grab, self.drink, self.throw_t = max(0, self.grab - 1), max(0, self.drink - 1), max(0, self.throw_t - 1)
        mine = sum(m["mine"] for m in self.mugs if m["st"] == "slide")
        if inp.up_pressed and self.orders + mine < 2:
            self.orders += 1
            g.audio.play("key")
            self.pop("Une bière, siouplé !", self.HAND, 70)
        self.wait -= 1
        if self.wait <= 0:
            self.wait = self.rnd.randint(52, 84) - self.drunk * 3
            own = self.orders > 0 and (self.skip >= 2 or self.rnd.random() < 0.5)
            self.skip = 0 if own else self.skip + 1
            self.orders -= own
            self.throw_t = 14
            self.mugs.append({"x": 66.0, "v": self.rnd.uniform(1.5, 2.0) + self.drunk * 0.13, "mine": own, "st": "slide", "n": 0, "to": self.rnd.choice((276, 336))})
            g.audio.play("puck")
        if inp.space_pressed and not self.grab:
            self.grab = 20
            near = [m for m in self.mugs if m["st"] == "slide" and abs(m["x"] - self.HAND) < 20]
            if near:
                m = min(near, key=lambda q: abs(q["x"] - self.HAND))
                m["st"] = "gone"
                if m["mine"]:
                    self.drunk += 1
                    self.drink = 46
                    g.add_beer(1)
                    self.pop("Glou glou !", self.HAND, 76, (255, 226, 90))
                    self.spray(self.HAND, 130, (255, 252, 240), 10, 2)
                    if self.drunk >= self.GOAL:
                        self.go("fin")
                        g.audio.play("clear")
                        return
                else:
                    self.ouch("Hé, c'est la mienne !", m["to"], 76)
            else:
                g.audio.play("swing")
        for m in self.mugs:
            if m["st"] == "slide":
                m["x"] += m["v"]
                if m["mine"] and m["x"] > self.HAND + 46:
                    m["st"] = "gone"
                    self.ouch("Merci pour la bière !", 276, 76)
                elif not m["mine"] and m["x"] >= m["to"]:
                    m["st"], m["n"] = "served", 50
                    g.audio.play("block")
            elif m["st"] == "served":
                m["n"] -= 1
                if m["n"] <= 0:
                    m["st"] = "gone"
        self.mugs = [m for m in self.mugs if m["st"] != "gone"]
        if self.left <= 0:
            self.lose()

    def why(self):
        return "Trop tard, le bingo a commencé sans toi..." if self.left <= 0 else "On ne vole pas la bière des autres, m'fi !"

    def draw_scene(self, surf):
        g, t = self.g, self.t
        surf.blit(self.room, (0, 0))
        y = self.TOP
        draw_person(surf, 44, y + 18, t, (228, 226, 218), (120, 120, 126), arms="right" if self.throw_t else "down", apron=True, big=True)
        for x, c, h in ((276, (196, 70, 60), (190, 140, 70)), (336, (70, 130, 90), (40, 32, 30))):
            has = any(m["st"] == "served" and m["to"] == x for m in self.mugs)
            draw_person(surf, x, y + 18, t, c, h, arms="up" if has else "down")
        face = pygame.Surface((80, 80), pygame.SRCALPHA)
        draw_front_hero(face, 40, 72, t, 0.6 if self.drink else 0.0, mic=False)
        surf.blit(face, (self.HAND - 40, y + 22 - 72))
        pygame.draw.rect(surf, (52, 30, 22), (0, y, W, H - y))
        pygame.draw.rect(surf, (178, 116, 66), (0, y - 1, W, 12))
        surf.fill((222, 164, 104), (0, y - 1, W, 2))
        for x in range(0, W, 48):
            pygame.draw.rect(surf, (112, 66, 42), (x + 5, y + 18, 38, 44), 0)
            pygame.draw.rect(surf, (80, 46, 32), (x + 5, y + 18, 38, 44), 2)
        if self.phase == "jeu":  # ou attraper
            col = (255, 226, 90) if self.grab < 12 else (255, 255, 255)
            pygame.draw.rect(surf, col, (self.HAND - 20, y + 3, 40, 4))
            for sx in (-1, 1):
                pygame.draw.polygon(surf, col, [(self.HAND + sx * 20, y + 1), (self.HAND + sx * 27, y + 5), (self.HAND + sx * 20, y + 9)])
        for m in self.mugs:
            pic = self.pics[m["mine"]]
            x = int(m["x"])
            if m["st"] == "slide":
                surf.blit(pic, (x - 10, y - 20))
                for q in range(3):
                    surf.fill((250, 240, 214), (x - 18 - q * 7, y - 6 + q * 2, 5, 1))
            else:
                surf.blit(pic, (x + 6, y - 46))
        if self.drink:
            pic = pygame.transform.rotate(self.pics[True], -50)
            surf.blit(pic, pic.get_rect(center=(self.HAND + 8, y - 30)))
        elif self.grab > 8:  # la main qui claque sur le comptoir
            pygame.draw.circle(surf, (40, 26, 22), (self.HAND, y - 3), 8)
            pygame.draw.circle(surf, SKIN, (self.HAND, y - 3), 6)

    def draw_intro(self, surf):
        self.draw_scene(surf)
        self.draw_talk(surf, 198)

    draw_fin = draw_intro

    def draw_jeu(self, surf):
        g = self.g
        self.draw_scene(surf)
        surf.fill((22, 16, 20), (0, 0, W, 18))
        self.draw_hud(surf)
        g.text(surf, "%d / %d bues" % (self.drunk, self.GOAL), g.font_m, 164, 4, (255, 226, 90))
        sec = max(0, self.left // 60)
        g.text(surf, "%d:%02d" % (sec // 60, sec % 60), g.font_m, 350, 4, (255, 255, 255))
        for i in range(self.orders):
            surf.blit(self.pics[True], (258 + i * 22, -6))
        g.text(surf, "HAUT : commander" if not self.orders else "ESPACE : attraper", g.font_m, W // 2, 200, (255, 240, 140), center=True)

    def bot_jeu(self, inp):
        inp.up_pressed = self.pt % 30 == 0
        inp.space_pressed = any(m["mine"] and m["st"] == "slide" and abs(m["x"] - self.HAND) < 8 for m in self.mugs)


# ================================================================== NIVEAU 27 : LA CENTRALE
SORT_TO = {"sac": "left", "carton": "left", "chaussure": "right", "capote": "right", "biere": "up", "caddie": "down", "frigo": "down"}


def make_plant_hall():
    """La salle de la centrale : briques, verrieres, tuyaux."""
    s = pygame.Surface((W, H))
    s.fill((78, 58, 56))
    for y in range(18, 170, 6):
        s.fill((66, 48, 48), (0, y, W, 1))
        for x in range((y // 6 % 2) * 8, W, 16):
            s.fill((66, 48, 48), (x, y, 1, 6))
    for x in (96, 250):  # les verrieres
        s.fill((44, 40, 48), (x - 2, 26, 42, 46))
        for q in range(3):
            for r in range(3):
                s.fill((54, 66, 96), (x + q * 13, 28 + r * 14, 11, 12))
    for y, c in ((78, (110, 112, 122)), (88, (150, 92, 60))):
        s.fill((30, 28, 34), (0, y - 1, W, 7))
        s.fill(c, (0, y, W, 5))
        s.fill([min(255, v + 40) for v in c], (0, y + 1, W, 1))
        for x in range(20, W, 60):
            s.fill((60, 60, 68), (x, y - 2, 5, 9))
    s.fill((70, 70, 78), (0, 170, W, H))
    for y in range(170, H, 8):
        s.fill((58, 58, 66), (0, y, W, 1))
    for x in range(0, W, 16):
        s.fill((236, 196, 50) if x // 16 % 2 else (34, 32, 36), (x, 170, 16, 3))
    return s


def make_oven(pics):
    """Un four : la porte ouverte, les flammes viennent en plus."""
    s = pygame.Surface((76, 92), pygame.SRCALPHA)
    k = (26, 24, 28)
    s.fill(k, (26, 0, 24, 14))
    s.fill((112, 114, 124), (28, 0, 20, 14))
    pygame.draw.rect(s, k, (2, 10, 72, 82), border_radius=8)
    pygame.draw.rect(s, (124, 70, 56), (4, 12, 68, 78), border_radius=7)
    pygame.draw.rect(s, (150, 88, 68), (4, 12, 68, 8), border_radius=5)
    pygame.draw.rect(s, k, (12, 38, 52, 44), border_radius=10)
    s.fill((242, 236, 214), (5, 15, 66, 22))  # sur la plaque : ce qu'on brule ici
    for i, pic in enumerate(pics):
        s.blit(pic, pic.get_rect(center=(22 + i * 32, 26)))
    return s


class CentralStage(TaleStage):
    name = "Niveau 27 - La centrale électrique"
    tips = ["Avec les ordures, on va faire de l'électricité pour Charleroi !",
            "Trie avec les flèches : GAUCHE, sacs et cartons au four 1.",
            "DROITE, chaussures et capotes au four 2. BAS, ferraille.",
            "HAUT : les bières, on les garde pour les boire !"]
    fail = "La centrale est en panne !"
    TALKS = {"intro": [("hero", ["Toutes ces ordures... et si on", "les brûlait pour faire du courant ?"])],
             "manque": [("hero", ["Voilà, tout est trié et brûlé !"]), ("mayor", ["Hélas, il manque encore", "de l'électricité à Charleroi..."]),
                        ("mayor", ["C'est décidé : je rouvre la mine", "du Bois du Cazier !"]), ("hero", ["J'ai compris... je prends ma pioche !"])]}
    SPOTS = {"hero": (152, 104), "mayor": (246, 100)}
    GOAL = 36
    AT = (192, 112)
    TO = {"left": (40, 128), "right": (344, 128), "up": (192, 46), "down": (192, 200)}

    def __init__(self, game):
        super().__init__(game)
        self.hall = make_plant_hall()
        self.pics = {n: make_waste(n) for n in SORT_TO if n != "biere"}
        self.pics["biere"] = pygame.transform.scale(game.art.beer, (32, 36))
        self.small = {n: pygame.transform.scale(p, (22, 20)) for n, p in self.pics.items()}
        self.ovens = {w: make_oven([self.small[n] for n in SORT_TO if SORT_TO[n] == w]) for w in ("left", "right")}
        self.queue = [self.pick() for _ in range(5)]
        self.done, self.timer, self.slide, self.flying = 0, 0, 0.0, []
        self.heat = {"left": 0, "right": 0, "up": 0, "down": 0}

    def pick(self):
        return self.rnd.choice(("sac", "sac", "carton", "chaussure", "chaussure", "capote", "biere", "caddie", "frigo"))

    def limit(self):
        return 190 - self.done * 3

    def do_intro(self, inp):
        if self.chat(inp):
            self.go("tri")

    def do_tri(self, inp):
        g = self.g
        for k in self.heat:
            self.heat[k] = max(0, self.heat[k] - 1)
        for f in self.flying:
            f[4] += 0.06
        self.flying = [f for f in self.flying if f[4] < 1]
        if self.slide > 0:
            self.slide = max(0.0, self.slide - 0.09)
            return
        self.timer += 1
        way = next((w for w in ("left", "right", "up", "down") if getattr(inp, w + "_pressed")), None)
        if way is None and self.timer < self.limit():
            return
        kind = self.queue.pop(0)
        self.queue.append(self.pick())
        self.timer, self.slide = 0, 1.0
        good = way == SORT_TO[kind]
        self.flying.append([kind, self.AT, self.TO[way or "down"], good, 0.0])
        if good:
            self.done += 1
            self.heat[way] = 40
            if kind == "biere":
                g.add_beer(1)
            else:
                g.audio.play("puck")
            if self.done % 12 == 0 and self.hearts < 3:
                self.hearts += 1
                g.audio.play("life")
            if self.done >= self.GOAL:
                self.go("manque")
                g.audio.play("clear")
        else:
            self.ouch("Trop lent !" if way is None else "Pas là-dedans !", 192, 92)
            self.spray(*(self.TO[way] if way else self.AT), (90, 90, 96), 22, 3)

    def do_manque(self, inp):
        return "clear" if self.chat(inp) else None

    def why(self):
        return "Mal trié, tout s'encrasse : %d objets sur %d." % (self.done, self.GOAL)

    def power(self):
        return 0.6 * self.done / self.GOAL

    def draw_hall(self, surf):
        g, t = self.g, self.t
        k = (26, 24, 28)
        surf.blit(self.hall, (0, 0))
        for way, x in (("left", 2), ("right", 306)):
            surf.blit(self.ovens[way], (x, 82))
            big = 1.5 if self.heat[way] else 1.0
            for q in range(6):  # les flammes
                h = (12 + 8 * math.sin(t * 0.3 + q * 1.7)) * big
                fx = x + 17 + q * 8
                pygame.draw.polygon(surf, (240, 110, 40), [(fx - 5, 162), (fx + 5, 162), (fx + int(math.sin(t * 0.2 + q) * 3), 162 - int(h) - 8)])
                pygame.draw.polygon(surf, (255, 214, 80), [(fx - 3, 162), (fx + 3, 162), (fx, 162 - int(h * 0.6))])
        # le cadran : la puissance envoyee a la ville
        x, y = 192, 46
        pygame.draw.rect(surf, k, (124, 184, 136, 30), border_radius=4)  # le bac a ferraille
        pygame.draw.rect(surf, (96, 118, 140), (126, 186, 132, 28), border_radius=3)
        img = g.font_s.render("FERRAILLE", False, (240, 244, 250))
        surf.blit(img, img.get_rect(center=(192, 204)))
        pygame.draw.rect(surf, k, (156, 22, 72, 48), border_radius=4)  # le frigo a bieres
        pygame.draw.rect(surf, (214, 224, 232), (158, 24, 68, 44), border_radius=3)
        pygame.draw.rect(surf, (60, 80, 110), (162, 36, 60, 28))
        for q in range(min(6, g.beers)):
            surf.blit(g.art.beer, (164 + q * 9, 50))
        img = g.font_s.render("BIÈRES", False, (40, 60, 100))
        surf.blit(img, img.get_rect(center=(192, 31)))

    def draw_belt(self, surf):
        t = self.t
        k = (26, 24, 28)
        pygame.draw.polygon(surf, k, [(84, 94), (170, 124), (170, 134), (84, 104)])  # le tapis
        pygame.draw.polygon(surf, (74, 76, 86), [(84, 96), (168, 125), (168, 131), (84, 102)])
        for q in range(6):
            u = (q / 6.0 + t * 0.006) % 1
            pygame.draw.circle(surf, (130, 134, 146), (int(86 + 82 * u), int(99 + 29 * u)), 2)
        pygame.draw.rect(surf, k, (166, 128, 52, 9), border_radius=3)
        pygame.draw.rect(surf, (150, 154, 166), (168, 129, 48, 6), border_radius=2)
        surf.fill(k, (188, 136, 8, 34))
        for i in range(3, 0, -1):
            u = 1 - (i - self.slide) * 0.31 if i > 0 else 1
            pic = self.small[self.queue[i]]
            surf.blit(pic, pic.get_rect(midbottom=(int(86 + 82 * u), int(97 + 29 * u))))
        u = self.slide
        pic = self.pics[self.queue[0]]
        surf.blit(pic, pic.get_rect(midbottom=(int(192 - 32 * u), int(129 - 10 * u))))
        for kind, a, b, good, u in self.flying:
            pic = pygame.transform.rotate(self.small[kind], u * 400)
            surf.blit(pic, pic.get_rect(center=(int(a[0] + (b[0] - a[0]) * u), int(a[1] + (b[1] - a[1]) * u - math.sin(u * math.pi) * 30))))

    def draw_tri(self, surf):
        g = self.g
        self.draw_hall(surf)
        self.draw_belt(surf)
        for way, x, y in (("left", 98, 146), ("right", 286, 146), ("up", 240, 58), ("down", 192, 178)):
            dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[way]
            col = (120, 240, 140) if self.heat[way] > 20 else (255, 240, 140)
            pygame.draw.polygon(surf, (26, 24, 28), [(x + dx * 11, y + dy * 11), (x - dx * 5 + dy * 9, y - dy * 5 + dx * 9), (x - dx * 5 - dy * 9, y - dy * 5 - dx * 9)])
            pygame.draw.polygon(surf, col, [(x + dx * 8, y + dy * 8), (x - dx * 3 + dy * 6, y - dy * 3 + dx * 6), (x - dx * 3 - dy * 6, y - dy * 3 - dx * 6)])
        u = 1 - self.timer / float(self.limit())
        surf.fill((26, 24, 28), (166, 140, 52, 5))
        surf.fill((120, 220, 130) if u > 0.4 else (250, 110, 70), (167, 141, int(50 * max(0, u)), 3))
        self.draw_bar(surf)

    def draw_bar(self, surf):
        g = self.g
        surf.fill((18, 16, 24), (0, 0, W, 18))
        self.draw_hud(surf)
        g.text(surf, "%d / %d" % (self.done, self.GOAL), g.font_m, 162, 4, (255, 255, 255))
        g.text(surf, "COURANT", g.font_s, 212, 6, (255, 226, 90))
        surf.fill((58, 56, 70), (274, 6, 100, 7))
        surf.fill((255, 214, 60), (274, 6, int(100 * self.power()), 7))

    def draw_intro(self, surf):
        self.draw_hall(surf)
        draw_fighter(surf, "hero", 152, 172, 1, "calm", 0, self.t, self.g.art)
        for i, n in enumerate(("sac", "chaussure", "caddie", "sac", "carton")):
            surf.blit(self.small[n], (206 + i * 15, 152 - (i % 2) * 8))
        self.draw_talk(surf, 178)

    def draw_manque(self, surf):
        self.draw_hall(surf)
        if (self.t // 5) % 11 < 2:  # la lumiere vacille
            veil = pygame.Surface((W, H))
            veil.set_alpha(110)
            surf.blit(veil, (0, 0))
        draw_fighter(surf, "hero", 152, 172, 1, "calm", 0, self.t, self.g.art)
        draw_mayor(surf, 246, 174, self.t, -1)
        self.draw_bar(surf)
        self.draw_talk(surf, 178)

    def bot_tri(self, inp):
        if self.timer == 14:
            setattr(inp, SORT_TO[self.queue[0]] + "_pressed", True)


# ================================================================== NIVEAU 28 : LE CHARBON DU CAZIER
class CoalStage(TaleStage):
    name = "Niveau 28 - Le charbon du Cazier"
    tips = ["La mine du Bois du Cazier rouvre : Charleroi a besoin de charbon !",
            "Gauche / Droite : pousser le wagon. ESPACE : un coup de pioche.",
            "Wagon plein ? Ramène-le au début, à l'ascenseur !",
            "Gare aux pierres : quand la poussière tombe, bouge !"]
    fail = "La mine ferme !"
    TALKS = {"intro": [("hero", ["Me revoilà au Bois du Cazier...", "Allez, au charbon !"])]}
    SPOTS = {"hero": (104, 100)}
    WIDE, LIFT, FLOOR = 1010, 74, 178
    CAP, GOAL, TIME = 10, 40, 125 * 60

    def __init__(self, game):
        super().__init__(game)
        self.x, self.face, self.cam = 104.0, 1, 0.0
        self.load, self.sent, self.left = 0, 0, self.TIME
        self.swing, self.stun, self.steps = 0, 0, 0.0
        self.veins = [{"x": 330 + i * 125, "n": 9} for i in range(6)]
        self.rocks, self.next = [], 200
        self.shovel, self.lit = 0, 0
        rnd = random.Random(4)
        self.wall = pygame.Surface((W, H))
        self.wall.fill((46, 40, 42))
        for _ in range(260):
            x, y, r = rnd.randrange(W), rnd.randrange(24, 178), rnd.randrange(3, 10)
            pygame.draw.ellipse(self.wall, rnd.choice(((54, 47, 48), (40, 35, 38), (60, 52, 50))), (x - r, y - r // 2, r * 2, r))
        self.wall.fill((34, 30, 32), (0, self.FLOOR, W, H))
        self.homes = []
        for x in range(4, W, 15):  # la ville, la nuit, pour la fin
            h = rnd.randrange(24, 74)
            self.homes.append((x, h, rnd.randrange(3), [(q, r, rnd.random()) for q in range(2) for r in range(h // 10)]))

    def do_intro(self, inp):
        if self.chat(inp):
            self.go("mine")

    def vein(self):
        return next((v for v in self.veins if v["n"] and abs(v["x"] - self.x) < 24), None)

    def do_mine(self, inp):
        g = self.g
        self.left -= 1
        self.stun = max(0, self.stun - 1)
        if self.swing:
            self.swing -= 1
            v = self.vein()
            if self.swing == 6 and v:
                g.audio.play("block")
                self.spray(v["x"] - self.cam, 128, (30, 28, 34), 10, 3)
                if self.load < self.CAP:
                    v["n"] -= 1
                    self.load += 1
                    self.pop("+1", v["x"] - self.cam, 118)
                    if self.load == self.CAP:
                        self.pop("Wagon plein !", self.x - self.cam, 96, (255, 226, 90), 90)
                        g.audio.play("bell")
                else:
                    self.pop("Wagon plein !", self.x - self.cam, 96, (255, 160, 110))
        elif not self.stun:
            if inp.space_pressed:
                self.swing = 15
                g.audio.play("swing")
            d = int(inp.right) - int(inp.left)
            if d:
                self.face = d
                self.x = clamp(self.x + d * (2.7 - 0.07 * self.load), 96, self.WIDE - 60)
                self.steps += 1
        if self.load and self.x < 112:
            self.sent += self.load
            n = self.load // 3 + (self.load == self.CAP)
            if n:
                g.add_beer(n)
            self.pop("+%d charbon" % self.load, 130, 100, (150, 240, 150), 80)
            self.load = 0
            g.audio.play("puck")
        self.cam += (clamp(self.x - 170, 0, self.WIDE - W) - self.cam) * 0.12
        self.next -= 1
        if self.next <= 0 and self.x > 200:
            self.next = self.rnd.randint(130, 210)
            self.rocks.append({"x": self.x + self.rnd.choice((0, 0, 40, -40)), "y": 34.0, "wait": 52, "v": 0.0})
        for r in self.rocks:
            if r["wait"]:
                r["wait"] -= 1
                continue
            r["v"] += 0.28
            r["y"] += r["v"]
            if r["y"] > 126 and r["wait"] == 0 and abs(r["x"] - self.x) < 17 and not self.stun and r["y"] < 172:
                self.stun = 60
                lost = min(2, self.load)
                self.load -= lost
                r["y"] = 999
                g.audio.play("hurt")
                self.pop("Aïe, ma tête !" if not lost else "Aïe ! -%d charbon" % lost, self.x - self.cam, 96, (255, 130, 110))
            elif self.FLOOR <= r["y"] < 900:
                g.audio.play("stomp")
                self.spray(r["x"] - self.cam, self.FLOOR, (96, 86, 84), 9, 2)
                r["y"] = 999
        self.rocks = [r for r in self.rocks if r["y"] < 900]
        if self.sent >= self.GOAL:
            self.go("four")
            g.audio.play("clear")
        elif self.left <= 0:
            self.lose()

    def why(self):
        return "%d morceaux sur %d : Charleroi reste dans le noir..." % (self.sent, self.GOAL)

    def do_four(self, inp):
        self.swing = max(0, self.swing - 1)
        if inp.space_pressed and not self.swing and self.shovel < 10:
            self.swing = 14
            self.shovel += 1
            self.g.audio.play("puck")
            self.spray(286, 128, (255, 170, 60), 16, 3)
            self.pt = 0
        if self.shovel >= 10 and self.pt > 60:
            self.go("ville")
            self.g.audio.play("power")

    def do_ville(self, inp):
        self.lit = min(1.0, self.pt / 200.0)
        if self.pt < 200 and self.pt % 20 == 0:
            self.g.audio.play("key")
        if self.pt == 210:
            self.g.audio.play("clear")
            self.g.add_beer(8)
        if self.pt > 200 and self.pt % 36 == 0:
            self.spray(self.rnd.randrange(50, 334), self.rnd.randrange(36, 80), self.rnd.choice(((255, 214, 70), (250, 90, 80), (120, 200, 255))), 34, 3.4)
        return "clear" if self.pt > 260 and inp.start_pressed else None

    # ------------------------------------------ dessin
    def draw_mine(self, surf):
        g, t = self.g, self.t
        k = (22, 20, 24)
        cam = int(self.cam)
        off = cam % W
        surf.blit(self.wall, (-off, 0))
        surf.blit(self.wall, (W - off, 0))
        for x in range(40, self.WIDE, 110):  # les etais et leurs lampes
            sx = x - cam
            if -30 < sx < W + 30:
                for q in (-1, 1):
                    surf.fill(k, (sx + q * 40 - 5, 40, 10, 140))
                    surf.fill((122, 84, 52), (sx + q * 40 - 4, 40, 8, 138))
                surf.fill(k, (sx - 52, 32, 104, 12))
                surf.fill((142, 98, 60), (sx - 51, 33, 102, 10))
                pygame.draw.line(surf, k, (sx, 44), (sx, 54))
                pygame.draw.circle(surf, (120, 96, 50), (sx, 58), 11 + (t // 9 + x) % 2)
                pygame.draw.circle(surf, (255, 232, 150), (sx, 58), 5)
        for v in self.veins:  # les filons
            sx = v["x"] - cam
            if -40 < sx < W + 40:
                pygame.draw.ellipse(surf, (22, 20, 26), (sx - 32, 82, 64, 78))
                for q in range(v["n"] * 2):
                    a = q * 2.4
                    x, y = sx + int(math.cos(a) * (5 + q * 1.2)), 121 + int(math.sin(a) * (6 + q * 1.6))
                    pygame.draw.polygon(surf, (52, 52, 64), [(x - 6, y + 3), (x - 3, y - 5), (x + 5, y - 3), (x + 6, y + 4)])
                    surf.fill((150, 154, 176), (x - 2, y - 3, 2, 2))
        for x in range(-(cam % 14), W, 14):  # les rails
            surf.fill((84, 58, 40), (x, self.FLOOR + 3, 9, 5))
        surf.fill((150, 154, 164), (0, self.FLOOR, W, 3))
        lx = self.LIFT - cam
        if lx > -60:  # l'ascenseur du debut
            surf.fill(k, (lx - 40, 24, 64, 156))
            surf.fill((92, 98, 110), (lx - 38, 26, 60, 152))
            surf.fill((40, 40, 48), (lx - 32, 60, 48, 116))
            for y in range(64, 176, 14):
                pygame.draw.line(surf, (92, 98, 110), (lx - 32, y), (lx + 15, y + 12))
            for q in range(min(14, self.sent // 3)):
                pygame.draw.circle(surf, (26, 26, 34), (lx - 26 + q % 5 * 9, 171 - q // 5 * 7), 6)
            surf.fill((250, 214, 70), (lx - 34, 36, 52, 13))
            img = g.font_s.render("DÉPART", False, k)
            surf.blit(img, img.get_rect(center=(lx - 8, 43)))
        for r in self.rocks:
            sx = int(r["x"]) - cam
            if r["wait"]:
                for q in range(5):
                    surf.fill((170, 156, 144), (sx - 8 + q * 4, 44 + (t * 3 + q * 17) % 60, 2, 3))
                if (t // 6) % 2:
                    g.text(surf, "!", g.font_big, sx, 56, (255, 110, 80), center=True)
            else:
                pygame.draw.polygon(surf, k, [(sx - 11, int(r["y"])), (sx - 5, int(r["y"]) - 13), (sx + 8, int(r["y"]) - 11), (sx + 11, int(r["y"]) + 1), (sx, int(r["y"]) + 5)])
                pygame.draw.polygon(surf, (128, 116, 110), [(sx - 9, int(r["y"]) - 1), (sx - 4, int(r["y"]) - 11), (sx + 7, int(r["y"]) - 9), (sx + 9, int(r["y"])), (sx, int(r["y"]) + 3)])
        x = int(self.x) - cam
        self.draw_wagon(surf, x + 40)
        self.draw_miner(surf, x, self.FLOOR + 2)
        if self.phase == "mine":
            surf.fill((18, 16, 20), (0, 0, W, 18))
            self.draw_hud(surf, hearts=False)
            g.text(surf, "WAGON %d/%d" % (self.load, self.CAP), g.font_m, 66, 4, (255, 226, 90) if self.load == self.CAP else (255, 255, 255))
            g.text(surf, "CHARBON %d/%d" % (self.sent, self.GOAL), g.font_m, 192, 4, (150, 240, 150))
            sec = max(0, self.left // 60)
            g.text(surf, "%d:%02d" % (sec // 60, sec % 60), g.font_m, 350, 4, (255, 110, 90) if sec < 15 else (255, 255, 255))
            tip = "<- Ramène le wagon à l'ascenseur !" if self.load == self.CAP else "ESPACE : piocher !" if self.vein() else "Cherche le charbon ->" if not self.load else ""
            if tip and (t // 25) % 3:
                g.text(surf, tip, g.font_m, W // 2, 202, (255, 240, 140), center=True)

    def draw_wagon(self, surf, x):
        k, y = (22, 20, 24), self.FLOOR
        for q in range(self.load):
            pygame.draw.circle(surf, k, (x - 13 + q % 5 * 7, y - 31 - q // 5 * 6), 6)
            pygame.draw.circle(surf, (54, 54, 66), (x - 14 + q % 5 * 7, y - 32 - q // 5 * 6), 4)
        pygame.draw.polygon(surf, k, [(x - 24, y - 31), (x + 24, y - 31), (x + 18, y - 6), (x - 18, y - 6)])
        pygame.draw.polygon(surf, (150, 74, 52), [(x - 22, y - 29), (x + 22, y - 29), (x + 16, y - 8), (x - 16, y - 8)])
        surf.fill((186, 100, 70), (x - 21, y - 29, 42, 3))
        for q in (-1, 1):
            pygame.draw.circle(surf, k, (x + q * 11, y - 4), 6)
            pygame.draw.circle(surf, (140, 144, 154), (x + q * 11, y - 4), 4)
            a = self.x * 0.2
            pygame.draw.line(surf, k, (x + q * 11, y - 4), (x + q * 11 + math.cos(a) * 4, y - 4 + math.sin(a) * 4))

    def draw_miner(self, surf, x, feet):
        """Le heros et sa pioche."""
        t = self.t
        u = 1 - self.swing / 15.0 if self.swing else 0
        a = -2.3 + (math.sin(u * math.pi) * 2.1 if self.swing else 0)
        draw_fighter(surf, "hero", x, feet, self.face if not self.swing else 1, "hit" if self.stun > 30 else "calm", 0.5, t, self.g.art)
        hx, hy = x + 9, feet - 40
        ex, ey = hx + math.cos(a) * 25, hy + math.sin(a) * 25
        pygame.draw.line(surf, (22, 20, 24), (hx, hy), (ex, ey), 5)
        pygame.draw.line(surf, (168, 116, 70), (hx, hy), (ex, ey), 3)
        nx, ny = -math.sin(a), math.cos(a)
        tips = [(ex + nx * 13 - math.cos(a) * 5, ey + ny * 13 - math.sin(a) * 5), (ex + math.cos(a) * 3, ey + math.sin(a) * 3), (ex - nx * 13 - math.cos(a) * 5, ey - ny * 13 - math.sin(a) * 5)]
        pygame.draw.lines(surf, (22, 20, 24), False, tips, 6)
        pygame.draw.lines(surf, (190, 196, 208), False, tips, 3)
        pygame.draw.circle(surf, SKIN, (hx, hy), 3)
        surf.fill((255, 240, 150), (x + 4 * self.face - 2, feet - 66, 5, 4))  # la lampe sur la casquette

    def draw_intro(self, surf):
        self.draw_mine(surf)
        self.draw_talk(surf, 202)

    def draw_four(self, surf):
        g, t = self.g, self.t
        k = (24, 22, 26)
        if not hasattr(self, "hall"):
            self.hall = make_plant_hall()
        surf.blit(self.hall, (0, 0))
        pygame.draw.rect(surf, k, (236, 74, 112, 104), border_radius=10)
        pygame.draw.rect(surf, (120, 68, 54), (239, 77, 106, 98), border_radius=8)
        pygame.draw.rect(surf, k, (254, 104, 66, 62), border_radius=12)
        for q in range(9):
            h = (14 + self.shovel * 2.6) * (0.8 + 0.3 * math.sin(t * 0.3 + q * 1.9))
            fx = 260 + q * 7
            pygame.draw.polygon(surf, (242, 112, 40), [(fx - 6, 164), (fx + 6, 164), (fx + int(math.sin(t * 0.2 + q) * 3), 160 - int(h))])
            pygame.draw.polygon(surf, (255, 220, 90), [(fx - 3, 164), (fx + 3, 164), (fx, 162 - int(h * 0.55))])
        for q in range(max(0, 16 - self.shovel)):  # le tas de charbon
            pygame.draw.circle(surf, k, (64 + q % 6 * 10 + q // 6 * 5, 172 - q // 6 * 9), 7)
            pygame.draw.circle(surf, (56, 56, 68), (63 + q % 6 * 10 + q // 6 * 5, 171 - q // 6 * 9), 4)
        u = math.sin((1 - self.swing / 14.0) * math.pi) if self.swing else 0
        draw_fighter(surf, "hero", 168 + int(u * 14), 176, 1, "punch" if self.swing else "calm", u * 0.5, t, g.art)
        a = (180 + int(u * 14), 138)
        b = (a[0] + 34, 152 - int(u * 22))
        pygame.draw.line(surf, k, a, b, 5)
        pygame.draw.line(surf, (170, 120, 72), a, b, 3)
        pygame.draw.ellipse(surf, k, (b[0] - 4, b[1] - 6, 22, 11))
        pygame.draw.ellipse(surf, (150, 156, 168), (b[0] - 2, b[1] - 4, 18, 7))
        k2 = 0.6 + 0.4 * self.shovel / 10.0
        surf.fill((18, 16, 24), (0, 0, W, 18))
        g.text(surf, "COURANT", g.font_s, 102, 6, (255, 226, 90))
        surf.fill((58, 56, 70), (164, 6, 120, 7))
        surf.fill((120, 230, 120) if k2 >= 1 else (255, 214, 60), (164, 6, int(120 * k2), 7))
        g.text(surf, "%d %%" % round(k2 * 100), g.font_s, 292, 6, (255, 255, 255))
        if self.shovel < 10:
            g.text(surf, "Retour à la centrale ! ESPACE : pelleter le charbon", g.font_m, W // 2, 200, (255, 240, 140), center=True)

    def draw_ville(self, surf):
        g, t = self.g, self.t
        lit = self.lit
        shade_sky(surf, (14, 16, 40), (50, 40, 84), 176)
        for i in range(40):
            surf.fill((200, 204, 230), ((i * 97) % W, (i * 53) % 90, 1, 1))
        for x, h, w in ((70, 70, 96), (300, 84, 110)):
            pygame.draw.polygon(surf, (26, 26, 46), [(x - w, 176), (x - 8, 176 - h), (x + 8, 176 - h), (x + w, 176)])
        for i, (x, h, c, wins) in enumerate(self.homes):
            col = ((44, 34, 48), (36, 34, 52), (52, 38, 46))[c]
            surf.fill(col, (x - 4, 176 - h, 14, h))
            pygame.draw.polygon(surf, [v * 3 // 4 for v in col], [(x - 5, 176 - h), (x + 3, 169 - h), (x + 10, 176 - h)])
            for q, r, chance in wins:
                on = lit * 1.15 > (x / float(W)) * 0.8 + chance * 0.35
                surf.fill((255, 224, 120) if on else (24, 24, 40), (x - 2 + q * 6, 180 - h + r * 10, 4, 5))
        surf.fill((36, 32, 48), (180, 66, 24, 110))  # le beffroi
        pygame.draw.polygon(surf, (50, 86, 80), [(178, 66), (192, 34), (206, 66)])
        pygame.draw.circle(surf, (255, 250, 210) if lit > 0.5 else (50, 50, 64), (192, 82), 8)
        if lit > 0.5:
            for y in range(98, 172, 12):
                surf.fill((255, 224, 120), (188, y, 8, 6))
        surf.fill((30, 28, 40), (0, 176, W, 40))
        for x in range(16, W, 44):  # les reverberes
            surf.fill((80, 82, 96), (x, 156, 2, 26))
            if lit > x / float(W):
                pygame.draw.circle(surf, (120, 104, 70), (x + 1, 155), 8)
                pygame.draw.circle(surf, (255, 240, 170), (x + 1, 155), 3)
        draw_front_hero(surf, 176, 212, t, 0.7 if self.pt > 200 else 0.0, mic=False)
        draw_mayor(surf, 216, 212, t, -1, joy=self.pt > 200)
        if self.pt > 200:
            self.panel(surf, 24, [(g.font_big, "C'est bon !", (255, 226, 90)), (g.font_m, "Charleroi est alimentée en électricité !", (255, 255, 255))])
        if self.pt > 260:
            self.hint(surf, 90)

    def bot_mine(self, inp):
        left = [r for r in self.rocks if abs(r["x"] - self.x) < 24 and r["y"] < 150]
        if left and not self.swing:
            inp.right = left[0]["x"] <= self.x and self.x < self.WIDE - 80
            inp.left = not inp.right
        elif self.load >= self.CAP:
            inp.left = True
        elif self.vein():
            inp.space_pressed = self.swing == 0
        else:
            v = next((q for q in self.veins if q["n"]), None)
            inp.right, inp.left = (v["x"] > self.x, v["x"] < self.x) if v else (False, True)

    def bot_four(self, inp):
        inp.space_pressed = self.pt % 20 == 19

    def bot_ville(self, inp):
        inp.start_pressed = self.pt == 280


# ================================================================== NIVEAU 29 : L'ABBAYE D'AULNE
def draw_abbey(surf, x, base):
    """Les ruines de l'abbaye : la grande facade, sa rosace vide et ses arches ouvertes."""
    k, a, b, sky = (92, 84, 78), (206, 190, 164), (180, 164, 140), (150, 206, 238)
    pts = [(x - 70, base), (x - 70, base - 66), (x - 62, base - 72), (x - 50, base - 62), (x - 34, base - 78), (x - 30, base - 112), (x - 18, base - 122), (x, base - 134), (x + 16, base - 120), (x + 30, base - 114), (x + 33, base - 82), (x + 48, base - 70), (x + 56, base - 56), (x + 72, base - 60), (x + 76, base)]
    pygame.draw.polygon(surf, k, [(px, py - 1) for px, py in pts])
    pygame.draw.polygon(surf, a, [(px, py + 1) for px, py in pts])
    for y in range(int(base) - 56, int(base), 8):
        surf.fill(b, (x - 69, y, 144, 1))
    pygame.draw.circle(surf, b, (x, base - 96), 15)
    pygame.draw.circle(surf, sky, (x, base - 96), 12)
    for q in range(4):
        dx, dy = math.cos(q * math.pi / 4) * 12, math.sin(q * math.pi / 4) * 12
        pygame.draw.line(surf, a, (x - dx, base - 96 - dy), (x + dx, base - 96 + dy), 2)
    for ax, w, h, c in ((-50, 16, 36, sky), (0, 26, 62, (96, 128, 84)), (52, 16, 34, sky), (-24, 9, 40, sky), (24, 9, 40, sky)):
        pygame.draw.rect(surf, b, (x + ax - w // 2 - 2, base - h + 4, w + 4, h - 4))
        pygame.draw.circle(surf, b, (x + ax, base - h + 5), w // 2 + 2)
        pygame.draw.rect(surf, c, (x + ax - w // 2, base - h + 6, w, h - 6))
        pygame.draw.circle(surf, c, (x + ax, base - h + 7), w // 2)
    for ix, iy in ((-66, -58), (-40, -66), (34, -74), (66, -52), (-14, -118)):  # le lierre
        pygame.draw.circle(surf, (74, 122, 62), (x + ix, base + iy), 6)
        pygame.draw.circle(surf, (104, 154, 80), (x + ix - 2, base + iy - 2), 3)


def draw_tree(surf, x, base, r=15):
    surf.fill((96, 66, 44), (x - 2, base - r, 5, r))
    pygame.draw.circle(surf, (44, 84, 44), (x, base - r - 6), r)
    pygame.draw.circle(surf, (84, 138, 66), (x - 1, base - r - 8), r - 2)
    pygame.draw.circle(surf, (120, 170, 86), (x - 4, base - r - 12), r // 3)


def draw_duck(surf, x, y, face, t, i, open_beak=False):
    """Un colvert sur l'eau."""
    y += int(math.sin(t * 0.1 + i) * 1.5)
    k = (34, 30, 30)
    f = lambda a: x + a * face
    pygame.draw.ellipse(surf, k, (x - 11, y - 7, 22, 12))
    pygame.draw.ellipse(surf, (178, 170, 160), (x - 10, y - 6, 20, 10))
    pygame.draw.ellipse(surf, (120, 92, 70), (min(f(-7), f(5)), y - 6, 12, 6))
    pygame.draw.polygon(surf, k, [(f(-9), y - 3), (f(-14), y - 7), (f(-10), y)])
    pygame.draw.circle(surf, k, (f(9), y - 10), 6)
    pygame.draw.circle(surf, (36, 128, 82), (f(9), y - 10), 5)
    surf.fill((244, 244, 240), (min(f(5), f(10)), y - 6, 6, 2))
    surf.fill((255, 255, 255), (f(10), y - 12, 2, 2))
    h = 2 if open_beak else 0
    pygame.draw.polygon(surf, (246, 186, 50), [(f(13), y - 11 - h), (f(20), y - 10 - h), (f(13), y - 8)])
    if open_beak:
        pygame.draw.polygon(surf, (226, 150, 40), [(f(13), y - 8), (f(19), y - 6), (f(13), y - 6)])


class AulneStage(TaleStage):
    name = "Niveau 29 - L'abbaye d'Aulne"
    tips = ["Après le boulot, la détente : en péniche jusqu'à l'abbaye d'Aulne !",
            "Des supporters jettent leurs frites dans la Sambre...",
            "Flèches : nager. Mange les frites avant les canards !",
            "La mayonnaise te donne un coup de turbo."]
    first = "peniche"
    fail = "Le ventre vide !"
    TALKS = {"peniche": [("hero", ["Ah, le soleil, la Sambre...", "Ça fait du bien de se détendre !"]), ("hero", ["Prochain arrêt :", "l'abbaye d'Aulne, près de Leernes !"])],
             "arrivee": [("fan", ["J'en peux plus, de mes frites !", "Allez, hop, à l'eau !"]), ("hero", ["Des frites dans l'eau ?!", "Et moi qui ai si faim... Je plonge !"])]}
    SPOTS = {"hero": (150, 104), "fan": (262, 62)}
    GOAL, TIME = 30, 80 * 60
    SEA = pygame.Rect(14, 98, 356, 106)

    def __init__(self, game):
        super().__init__(game)
        self.sail = 0.0
        self.x, self.y, self.face = 120.0, 160.0, 1
        self.eaten, self.stolen, self.left, self.turbo, self.chew = 0, 0, self.TIME, 0, 0
        self.fries, self.next = [], 30
        self.ducks = [{"x": 40.0 + i * 74, "y": 116.0 + i * 37 % 80, "face": 1, "full": 0} for i in range(5)]
        self.fans = [(150, (196, 60, 60), 0), (206, None, 0), (262, (70, 110, 180), 0), (318, None, 0)]
        self.throw = [0] * 4

    def do_peniche(self, inp):
        self.sail += 0.7
        if self.talk < 2 and self.chat(inp) and self.sail < 420:
            self.sail = max(self.sail, 330.0)
        if self.sail > 560 and self.talk >= 2:
            self.go("arrivee")

    def do_arrivee(self, inp):
        if self.chat(inp):
            self.go("nage")
            self.g.audio.play("splash")

    def do_nage(self, inp):
        g = self.g
        self.left -= 1
        self.turbo, self.chew = max(0, self.turbo - 1), max(0, self.chew - 1)
        dx, dy = int(inp.right) - int(inp.left), int(inp.down) - int(inp.up)
        v = (2.5 if self.turbo else 1.75) * (0.75 if dx and dy else 1)
        self.x = clamp(self.x + dx * v, self.SEA.left, self.SEA.right)
        self.y = clamp(self.y + dy * v, self.SEA.top, self.SEA.bottom)
        self.face = dx or self.face
        self.throw = [max(0, q - 1) for q in self.throw]
        self.next -= 1
        if self.next <= 0:
            self.next = self.rnd.randint(62, 92)
            i = self.rnd.randrange(4)
            self.throw[i] = 18
            mayo = self.rnd.random() < 0.09
            cx = clamp(self.fans[i][0] + self.rnd.uniform(-130, 90), 30, W - 30)
            cy = self.rnd.uniform(108, 196)
            for _ in range(1 if mayo else self.rnd.randint(1, 3)):
                self.fries.append({"x0": self.fans[i][0], "tx": clamp(cx + self.rnd.uniform(-24, 24), 20, W - 20), "ty": clamp(cy + self.rnd.uniform(-14, 14), 102, 202),
                                   "u": 0.0, "a": self.rnd.uniform(0, 3), "mayo": mayo, "life": 560})
            g.audio.play("swing")
        for f in self.fries:
            if f["u"] < 1:
                f["u"] = min(1.0, f["u"] + 0.022)
                continue
            f["life"] -= 1
            if math.hypot(f["tx"] - self.x, (f["ty"] - self.y) * 1.2) < 15:
                f["life"] = 0
                self.chew = 16
                if f["mayo"]:
                    self.turbo = 360
                    g.audio.play("power")
                    self.pop("Mayo ! Turbo !", self.x, self.y - 20, (255, 246, 180))
                else:
                    self.eaten += 1
                    g.audio.play("key")
                    self.pop("Miam !" if self.eaten % 5 == 0 else "+1", self.x, self.y - 20, (255, 226, 90), 34)
                    if self.eaten % 5 == 0:
                        g.add_beer(1)
        floating = [f for f in self.fries if f["u"] >= 1 and f["life"] > 0 and not f["mayo"]]
        for i, d in enumerate(self.ducks):
            if d["full"]:
                d["full"] -= 1
                continue
            goal = min(floating, key=lambda f: math.hypot(f["tx"] - d["x"], f["ty"] - d["y"]), default=None)
            if goal is None:
                d["x"] += math.sin(self.t * 0.01 + i * 2) * 0.4
                continue
            gx, gy = goal["tx"] - d["x"], goal["ty"] - d["y"]
            n = math.hypot(gx, gy)
            if n < 9:
                goal["life"] = 0
                floating.remove(goal)
                self.stolen += 1
                d["full"] = 80
            else:
                d["x"] += gx / n * 0.95
                d["y"] += gy / n * 0.95
                d["face"] = 1 if gx > 0 else -1
        self.fries = [f for f in self.fries if f["life"] > 0]
        if self.eaten >= self.GOAL:
            self.go("fin")
            g.add_beer(4)
            g.audio.play("clear")
        elif self.left <= 0:
            self.lose()

    def do_fin(self, inp):
        return "clear" if inp.start_pressed and self.pt > 50 else None

    def why(self):
        return "%d frites sur %d : les canards ont tout mangé !" % (self.eaten, self.GOAL)

    def draw_peniche(self, surf):
        g, t = self.g, self.t
        s = self.sail
        shade_sky(surf, (104, 180, 232), (190, 226, 244), 120)
        pygame.draw.circle(surf, (255, 244, 180), (320, 34), 17)
        pygame.draw.circle(surf, (255, 226, 90), (320, 34), 14)
        for i in range(4):
            x = (i * 130 - s * 0.1) % (W + 80) - 40
            for q in range(3):
                pygame.draw.circle(surf, (250, 252, 255), (int(x + q * 11), 30 + i * 13 % 30 - (q == 1) * 5), 9)
        for i in range(7):
            pygame.draw.ellipse(surf, (110, 158, 92), (int(i * 120 - s * 0.3) - 60, 82, 170, 80))
        surf.fill((126, 176, 92), (0, 118, W, 24))
        draw_abbey(surf, int(760 - s), 128)
        for i in range(16):
            x = int(i * 62 - s)
            if -30 < x < W + 30 and abs(i * 62 - 760) > 100:
                draw_tree(surf, x, 136, 13 + i * 5 % 7)
        surf.fill((150, 140, 124), (0, 138, W, 5))
        surf.fill((72, 142, 176), (0, 143, W, H))
        for i in range(24):
            surf.fill((130, 190, 214), (int((i * 53 - s * 1.2) % (W + 30)) - 20, 150 + i * 19 % 62, 16, 1))
        y = 178 + int(math.sin(t * 0.05) * 1.5)
        k = (28, 26, 32)
        pygame.draw.polygon(surf, k, [(34, y - 14), (330, y - 14), (346, y - 20), (328, y + 14), (46, y + 14)])
        pygame.draw.polygon(surf, (62, 70, 92), [(37, y - 12), (330, y - 12), (341, y - 16), (326, y + 12), (48, y + 12)])
        surf.fill((206, 60, 54), (44, y + 5, 286, 5))
        surf.fill((240, 240, 236), (40, y - 14, 292, 3))
        pygame.draw.rect(surf, k, (52, y - 44, 58, 32), border_radius=3)
        pygame.draw.rect(surf, (238, 232, 214), (54, y - 42, 54, 28), border_radius=2)
        for q in range(3):
            surf.fill((96, 150, 190), (59 + q * 16, y - 37, 11, 11))
        surf.fill((206, 60, 54), (48, y - 48, 66, 5))
        draw_belgian_flag(surf, 44, y - 14, t, 26, 4, 10)
        for q, c in enumerate(((206, 70, 60), (240, 200, 80), (200, 90, 150), (240, 240, 240))):  # les jardinieres
            surf.fill((130, 84, 54), (232 + q * 20, y - 18, 15, 6))
            pygame.draw.circle(surf, (80, 140, 70), (239 + q * 20, y - 20), 6)
            pygame.draw.circle(surf, c, (238 + q * 20, y - 23), 3)
        draw_fighter(surf, "hero", 150, y - 12, 1, "calm", 0, t, g.art)
        surf.blit(pygame.transform.scale(g.art.beer, (14, 16)), (160, y - 48))
        if self.talk < 2:
            self.draw_talk(surf, 204)

    def draw_shore(self, surf):
        g, t = self.g, self.t
        shade_sky(surf, (120, 190, 236), (196, 228, 244), 60)
        surf.fill((120, 170, 90), (0, 46, W, 40))
        draw_tree(surf, 122, 66, 14)
        draw_abbey(surf, 56, 80)
        k = (40, 32, 32)
        surf.fill(k, (124, 74, W, 14))  # la terrasse du restaurant
        surf.fill((178, 126, 80), (124, 75, W, 11))
        for x in range(128, W, 12):
            surf.fill((146, 98, 62), (x, 75, 1, 11))
        surf.fill((122, 60, 54), (340, 22, 60, 52))
        for x in range(338, W, 12):
            surf.fill((240, 240, 236) if x // 12 % 2 else (204, 56, 52), (x, 20, 12, 9))
        img = g.font_s.render("RESTO", False, (255, 240, 200))
        surf.blit(img, img.get_rect(center=(363, 40)))
        for i, (x, shirt, _n) in enumerate(self.fans):
            up = "up" if self.throw[i] > 6 else "down"
            if shirt is None:
                draw_scarf_fan(surf, x, 78, t + i * 40, 0.8 if self.throw[i] else 0.0)
            else:
                draw_person(surf, x, 78, t, shirt, arms=up)
        for x in (178, 234, 292):  # les tables et leurs cornets
            pygame.draw.rect(surf, k, (x - 10, 62, 20, 4))
            surf.fill((236, 230, 216), (x - 9, 62, 18, 2))
            surf.fill(k, (x - 1, 66, 2, 10))
            pygame.draw.polygon(surf, (232, 80, 60), [(x - 5, 54), (x + 5, 54), (x, 63)])
            for q in range(4):
                surf.fill((250, 210, 90), (x - 4 + q * 2, 49 + q % 2 * 2, 2, 6))
        surf.fill((146, 138, 124), (0, 86, W, 4))
        surf.fill((64, 134, 168), (0, 90, W, H))
        for i in range(34):
            surf.fill((112, 176, 200), (int((i * 47 + t * 0.25) % (W + 20)) - 16, 96 + i * 23 % 118, 14, 1))

    def draw_swimmer(self, surf):
        t, x, y = self.t, int(self.x), int(self.y)
        s = pygame.Surface((64, 44), pygame.SRCALPHA)
        k = (26, 22, 26)
        st = math.sin(t * 0.25)
        pygame.draw.ellipse(s, (176, 218, 232), (8, 22, 48, 14), 1)
        pygame.draw.rect(s, k, (12, 20, 24, 10), border_radius=4)
        for q in range(7):
            s.fill((245, 245, 245) if q % 2 else (24, 24, 28), (13 + q * 3, 21, 3, 8))
        for q in range(3):
            pygame.draw.line(s, HAIR if q % 2 else HAIR_DK, (36, 13 + q * 3), (24 - q * 2, 14 + q * 4 + int(st * 2)), 3)
        pygame.draw.circle(s, k, (41, 17), 9)
        pygame.draw.circle(s, SKIN, (41, 17), 8)
        pygame.draw.rect(s, (36, 70, 170), (33, 7, 16, 6), border_radius=3)
        s.fill((24, 46, 120), (46, 11, 8, 3))
        s.fill(k, (45, 15, 2, 2))
        s.fill(HAIR_DK, (42, 20, 8, 3))
        if self.chew:
            pygame.draw.circle(s, (110, 26, 30), (47, 24), 3)
        a = (32, 24)
        b = (44 + int(st * 10), 28 - int(max(0, math.cos(t * 0.25)) * 14))
        pygame.draw.line(s, k, a, b, 6)
        pygame.draw.line(s, SKIN, a, b, 4)
        s.fill((64, 134, 168), (6, 31, 52, 12))
        if self.face < 0:
            s = pygame.transform.flip(s, True, False)
        surf.blit(s, (x - 34 if self.face > 0 else x - 30, y - 24))
        if self.turbo:
            for q in range(4):
                surf.fill((235, 248, 252), (x - self.face * (22 + q * 6 + t % 5), y + 2 + q % 2 * 4, 5, 2))

    def draw_nage(self, surf):
        g, t = self.g, self.t
        self.draw_shore(surf)
        for f in self.fries:
            if f["u"] >= 1 and (f["life"] > 100 or (t // 5) % 2):
                self.draw_fry(surf, f, f["tx"], f["ty"] + math.sin(t * 0.09 + f["a"]))
        for i, d in sorted(enumerate(self.ducks), key=lambda e: e[1]["y"]):
            draw_duck(surf, int(d["x"]), int(d["y"]), d["face"], t, i, d["full"] > 60)
            if d["full"] > 50:
                g.text(surf, "Coin !", g.font_s, int(d["x"]), int(d["y"]) - 24, (255, 255, 255), center=True)
        self.draw_swimmer(surf)
        for f in self.fries:
            if f["u"] < 1:
                u = f["u"]
                self.draw_fry(surf, dict(f, a=f["a"] + u * 9), f["x0"] + (f["tx"] - f["x0"]) * u, 46 + (f["ty"] - 46) * u - math.sin(u * math.pi) * 26)
        surf.fill((18, 22, 34), (0, 0, W, 18))
        self.draw_hud(surf, hearts=False)
        g.text(surf, "FRITES %d / %d" % (min(self.eaten, self.GOAL), self.GOAL), g.font_m, 84, 4, (255, 226, 90))
        g.text(surf, "Canards : %d" % self.stolen, g.font_s, 226, 6, (150, 230, 180))
        sec = max(0, self.left // 60)
        g.text(surf, "%d:%02d" % (sec // 60, sec % 60), g.font_m, 350, 4, (255, 110, 90) if sec < 10 else (255, 255, 255))

    def draw_fry(self, surf, f, x, y):
        if f["mayo"]:
            pygame.draw.rect(surf, (90, 90, 100), (x - 6, y - 7, 12, 13), border_radius=3)
            pygame.draw.rect(surf, (255, 250, 214), (x - 5, y - 6, 10, 11), border_radius=3)
            surf.fill((60, 120, 200), (x - 5, y - 1, 10, 3))
            return
        dx, dy = math.cos(f["a"]) * 7, math.sin(f["a"]) * 4
        pygame.draw.line(surf, (150, 100, 30), (x - dx, y - dy + 1), (x + dx, y + dy + 1), 5)
        pygame.draw.line(surf, (255, 216, 92), (x - dx, y - dy), (x + dx, y + dy), 3)

    def draw_arrivee(self, surf):
        self.draw_shore(surf)
        self.SPOTS = {"hero": (120, 134), "fan": (262, 50)}
        for i, d in enumerate(self.ducks):
            draw_duck(surf, int(d["x"]) + 40, int(d["y"]) + 20, 1, self.t, i)
        k = (28, 26, 32)
        pygame.draw.polygon(surf, k, [(0, 184), (196, 184), (210, 178), (192, 212), (0, 212)])
        pygame.draw.polygon(surf, (62, 70, 92), [(0, 186), (196, 186), (205, 182), (190, 210), (0, 210)])
        surf.fill((206, 60, 54), (0, 202, 192, 4))
        draw_fighter(surf, "hero", 120, 187, 1, "calm", 0, self.t, self.g.art)
        self.draw_talk(surf, 206)

    def draw_fin(self, surf):
        g = self.g
        self.draw_nage(surf)
        self.panel(surf, 96, [(g.font_big, "Bien mangé !", (255, 226, 90)), (g.font_m, "%d frites pour toi, %d pour les canards" % (self.eaten, self.stolen), (255, 255, 255))])
        self.hint(surf, 176)

    def bot_nage(self, inp):
        near = [f for f in self.fries if f["u"] > 0.7]
        if near:
            f = min(near, key=lambda q: math.hypot(q["tx"] - self.x, q["ty"] - self.y))
            inp.right, inp.left = self.x < f["tx"] - 3, self.x > f["tx"] + 3
            inp.down, inp.up = self.y < f["ty"] - 3, self.y > f["ty"] + 3


# ================================================================== NIVEAU 30 : LE MINI-GOLF
GOLF_HOLES = [
    {"name": "Le coin du moine", "tee": (70, 82), "cup": (304, 178), "grass": [(44, 56, 290, 52), (274, 56, 60, 146)], "posts": [(200, 70)], "sand": [(140, 84, 30, 24)], "water": [],
     "path": [(70, 82), (304, 82), (304, 178)]},
    {"name": "Les colonnes de l'abbaye", "tee": (64, 126), "cup": (322, 126), "grass": [(40, 68, 306, 116)], "posts": [(130, 126), (180, 96), (180, 156), (232, 126), (276, 92), (276, 160)], "sand": [(296, 150, 30, 24)], "water": [],
     "path": [(64, 126), (322, 126)]},
    {"name": "L'étang aux canards", "tee": (74, 72), "cup": (312, 72), "grass": [(48, 48, 56, 154), (48, 146, 290, 56), (284, 48, 54, 154)], "posts": [(134, 158)], "sand": [(222, 176, 34, 26)], "water": [(166, 172, 40, 30)],
     "path": [(74, 72), (74, 172), (312, 162), (312, 72)]},
]


class GolfStage(TaleStage):
    name = "Niveau 30 - Le mini-golf de l'abbaye"
    tips = ["Trois trous contre un supporter, au pied de l'abbaye !",
            "Gauche / Droite : direction. Haut / Bas : effet.",
            "ESPACE : lancer la jauge, puis ESPACE : frapper !",
            "Celui qui fait le moins de coups gagne la partie."]
    fail = "Le supporter gagne !"
    TALKS = {"intro": [("fan", ["Bien mangé ? Alors viens,", "je te prends au mini-golf !"]), ("hero", ["Trois trous, et le perdant", "paie sa tournée !"])]}
    SPOTS = {"fan": (250, 92), "hero": (134, 92)}
    MAXI, CUP, FORCE = 7, 6, 5.4

    def __init__(self, game):
        super().__init__(game)
        self.total = [0, 0]
        self.card = []
        self.start_hole(0)

    def start_hole(self, i):
        self.no, self.hole = i, GOLF_HOLES[i]
        tx, ty = self.hole["tee"]
        self.balls = [{"x": tx, "y": ty - 6.0, "vx": 0.0, "vy": 0.0, "spin": 0.0, "n": 0, "in": False}, {"x": tx, "y": ty + 6.0, "vx": 0.0, "vy": 0.0, "spin": 0.0, "n": 0, "in": False}]
        self.turn, self.mode, self.wait = 0, "vise", 0
        nx, ny = self.hole["path"][1]
        self.angle, self.spin, self.gauge, self.think = math.atan2(ny - ty, nx - tx), 0.0, 0.0, None
        self.field = self.make_field()

    def make_field(self):
        s = pygame.Surface((W, H))
        rnd = random.Random(self.no)
        s.fill((98, 148, 74))
        for _ in range(300):
            s.fill(rnd.choice(((88, 136, 66), (110, 160, 82))), (rnd.randrange(W), rnd.randrange(H), 3, 1))
        for grow, c in ((6, (52, 40, 32)), (5, (178, 152, 116)), (2, (120, 94, 68))):
            for r in self.hole["grass"]:
                pygame.draw.rect(s, c, pygame.Rect(r).inflate(grow * 2, grow * 2))
        for r in self.hole["grass"]:
            s.fill((62, 168, 84), r)
        for r in self.hole["grass"]:
            x, y, w, h = r
            for q in range(x // 16 * 16, x + w, 32):
                a, b = max(x, q), min(x + w, q + 16)
                if b > a:
                    s.fill((70, 180, 92), (a, y, b - a, h))
        for r in self.hole["sand"]:
            pygame.draw.ellipse(s, (196, 172, 110), r)
            pygame.draw.ellipse(s, (232, 210, 146), pygame.Rect(r).inflate(-4, -4))
        for r in self.hole["water"]:
            pygame.draw.rect(s, (40, 88, 130), r, border_radius=6)
            pygame.draw.rect(s, (84, 158, 206), pygame.Rect(r).inflate(-4, -4), border_radius=5)
        for x, y in ((18, 40), (366, 44), (20, 196), (368, 196), (358, 120), (14, 116)):
            draw_tree(s, x, y + 12, 12)
        for x, y in self.hole["posts"]:  # les colonnes, vues du ciel
            pygame.draw.circle(s, (40, 60, 40), (x + 2, y + 3), 11)
            pygame.draw.circle(s, (92, 84, 78), (x, y), 11)
            pygame.draw.circle(s, (212, 198, 172), (x, y), 9)
            pygame.draw.circle(s, (184, 168, 142), (x, y), 5, 1)
        cx, cy = self.hole["cup"]
        pygame.draw.circle(s, (236, 240, 236), (cx, cy), 7)
        pygame.draw.circle(s, (18, 24, 20), (cx, cy), 6)
        return s

    def on_grass(self, x, y):
        return any(gx + 3 <= x <= gx + w - 3 and gy + 3 <= y <= gy + h - 3 or gx + 3 <= x <= gx + w - 3 and gy <= y <= gy + h and self.joined(x, y, 0, 3)
                   or gy + 3 <= y <= gy + h - 3 and gx <= x <= gx + w and self.joined(x, y, 3, 0) for gx, gy, w, h in self.hole["grass"])

    def joined(self, x, y, mx, my):
        """Vrai pres d'un bord qui touche un autre morceau de pelouse : la balle passe."""
        inside = lambda px, py: any(gx <= px <= gx + w and gy <= py <= gy + h for gx, gy, w, h in self.hole["grass"])
        return inside(x - mx, y - my) and inside(x + mx, y + my)

    def roll(self, b):
        """Avance une balle d'une image. Renvoie "trou", "eau", "stop", "choc" ou None."""
        out = None
        v = math.hypot(b["vx"], b["vy"])
        a = math.atan2(b["vy"], b["vx"]) + b["spin"] * 0.011  # l'effet courbe la balle
        b["spin"] *= 0.985
        b["vx"], b["vy"] = math.cos(a) * v, math.sin(a) * v
        n = 2 if v > 3 else 1
        for _ in range(n):
            nx = b["x"] + b["vx"] / n
            if self.on_grass(nx, b["y"]):
                b["x"] = nx
            else:
                b["vx"], out, b["spin"] = -b["vx"] * 0.8, "choc", 0.0
            ny = b["y"] + b["vy"] / n
            if self.on_grass(b["x"], ny):
                b["y"] = ny
            else:
                b["vy"], out, b["spin"] = -b["vy"] * 0.8, "choc", 0.0
            for px, py in self.hole["posts"]:
                dx, dy = b["x"] - px, b["y"] - py
                d = math.hypot(dx, dy)
                if 0 < d < 14:
                    dx, dy = dx / d, dy / d
                    dot = b["vx"] * dx + b["vy"] * dy
                    if dot < 0:
                        b["vx"], b["vy"], out = (b["vx"] - 2 * dot * dx) * 0.85, (b["vy"] - 2 * dot * dy) * 0.85, "choc"
                    if self.on_grass(px + dx * 14, py + dy * 14):
                        b["x"], b["y"] = px + dx * 14, py + dy * 14
            cx, cy = self.hole["cup"]
            if math.hypot(b["x"] - cx, b["y"] - cy) < self.CUP + 1 and v < 3.0:
                return "trou"
        slow = 0.90 if any(pygame.Rect(r).collidepoint(b["x"], b["y"]) for r in self.hole["sand"]) else 0.978
        b["vx"] *= slow
        b["vy"] *= slow
        if any(pygame.Rect(r).inflate(-6, -6).collidepoint(b["x"], b["y"]) for r in self.hole["water"]):
            return "eau"
        return "stop" if v < 0.09 else out

    def remains(self, x, y):
        """Le chemin qui reste jusqu'au trou, en suivant les virages."""
        path, best = self.hole["path"], 1e9
        for i, (a, b) in enumerate(zip(path, path[1:])):
            dx, dy = b[0] - a[0], b[1] - a[1]
            n = dx * dx + dy * dy
            u = clamp(((x - a[0]) * dx + (y - a[1]) * dy) / n, 0, 1)
            off = math.hypot(x - a[0] - dx * u, y - a[1] - dy * u)
            rest = math.sqrt(n) * (1 - u) + sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(path[i + 1:], path[i + 2:]))
            if off * 3 + rest < best:
                best = off * 3 + rest
        return best

    def try_shot(self, b, angle, power, spin):
        """Ce que donnerait un coup : plus la note est basse, mieux c'est."""
        c = dict(b, vx=math.cos(angle) * power * self.FORCE, vy=math.sin(angle) * power * self.FORCE, spin=spin)
        for _ in range(400):
            r = self.roll(c)
            if r == "trou":
                return -100
            if r == "eau":
                return 900
            if r == "stop":
                break
        return self.remains(c["x"], c["y"])

    def search(self, b, tries, rnd):
        """Un essai par image, pour ne jamais ralentir le jeu ; renvoie le coup choisi a la fin."""
        if self.think is None:
            self.think = [0, 1e9, None]
            self.guess = min(self.hole["path"][1:], key=lambda p: (self.remains(*p) > self.remains(b["x"], b["y"]) - 12, -math.hypot(p[0] - b["x"], p[1] - b["y"]) if self.remains(*p) < 1 else math.hypot(p[0] - b["x"], p[1] - b["y"])))
        self.think[0] += 1
        gx, gy = self.guess
        base = math.atan2(gy - b["y"], gx - b["x"])
        d = math.hypot(gx - b["x"], gy - b["y"])
        a = base + (0 if self.think[0] == 1 else rnd.gauss(0, 0.35))
        p = clamp(d / 225.0 * rnd.uniform(0.85, 1.35) + 0.04, 0.08, 1.0)
        note = self.try_shot(b, a, p, 0.0)
        if note < self.think[1]:
            self.think[1:] = [note, (a, p)]
        if self.think[0] >= tries or note == -100:
            shot, self.think = self.think[2], None
            return shot
        return None

    def do_intro(self, inp):
        if self.chat(inp):
            self.go("jeu")

    def strike(self, b, angle, power, spin):
        b["vx"], b["vy"], b["spin"] = math.cos(angle) * power * self.FORCE, math.sin(angle) * power * self.FORCE, spin
        b["old"] = (b["x"], b["y"])
        b["n"] += 1
        self.mode = "roule"
        self.g.audio.play("puck")

    def do_jeu(self, inp):
        g, b = self.g, self.balls[self.turn]
        self.wait = max(0, self.wait - 1)
        if self.mode == "vise" and self.turn == 0:
            self.angle += (int(inp.right) - int(inp.left)) * 0.022
            self.spin = clamp(self.spin + (int(inp.down) - int(inp.up)) * 0.03, -1, 1)
            if inp.space_pressed and not self.wait:
                self.mode, self.gauge = "force", 0.0
        elif self.mode == "force":
            self.gauge += 0.018
            if inp.space_pressed and self.gauge > 0.05:
                self.strike(b, self.angle, max(0.06, self.level()), self.spin)
        elif self.mode == "vise":  # au supporter de jouer : il vise bien, mais pas parfaitement
            if self.wait:
                return
            shot = self.search(b, 34, self.rnd)
            if shot:
                self.angle = shot[0] + self.rnd.gauss(0, 0.075)
                self.strike(b, self.angle, clamp(shot[1] * self.rnd.uniform(0.82, 1.16), 0.06, 1), 0.0)
        elif self.mode == "roule":
            r = self.roll(b)
            if r == "choc":
                g.audio.play("block")
            elif r == "eau":
                b["x"], b["y"] = b["old"]
                b["vx"] = b["vy"] = 0.0
                g.audio.play("splash")
                self.pop("Plouf ! On rejoue.", 192, 120, (150, 210, 255))
                self.next_turn()
            elif r == "trou":
                b["in"], b["vx"], b["vy"] = True, 0.0, 0.0
                b["x"], b["y"] = self.hole["cup"]
                g.audio.play("clear" if self.turn == 0 else "bell")
                self.pop("Dans le trou ! %d coup%s" % (b["n"], "s" if b["n"] > 1 else ""), 192, 110, (255, 226, 90) if self.turn == 0 else (255, 200, 160), 90)
                self.next_turn()
            elif r == "stop":
                b["vx"] = b["vy"] = 0.0
                self.next_turn()

    def level(self):
        """La jauge monte puis redescend, sans fin."""
        u = self.gauge % 2.0
        return u if u <= 1 else 2.0 - u

    def next_turn(self):
        for b in self.balls:
            if b["n"] >= self.MAXI and not b["in"]:  # trop de coups : on ramasse la balle
                b["in"] = True
                b["n"] = self.MAXI + 1
        self.mode, self.wait = "vise", 26
        if all(b["in"] for b in self.balls):
            self.card.append((self.balls[0]["n"], self.balls[1]["n"]))
            self.total = [sum(c[q] for c in self.card) for q in (0, 1)]
            self.go("score")
            return
        self.turn = 1 - self.turn
        if self.balls[self.turn]["in"]:
            self.turn = 1 - self.turn
        if self.turn == 0:
            b = self.balls[0]
            ahead = [p for p in self.hole["path"][1:] if self.remains(*p) < self.remains(b["x"], b["y"]) - 10] or [self.hole["cup"]]
            self.angle, self.spin = math.atan2(ahead[0][1] - b["y"], ahead[0][0] - b["x"]), 0.0

    def do_score(self, inp):
        if self.pt < 40 or not inp.start_pressed:
            return None
        if self.no < 2:
            self.start_hole(self.no + 1)
            self.go("jeu")
            return None
        if self.total[0] <= self.total[1]:
            return "clear"
        self.lose()
        return None

    def why(self):
        return "%d coups contre %d : c'est toi qui paies !" % tuple(self.total)

    def draw_intro(self, surf):
        t = self.t
        shade_sky(surf, (120, 190, 236), (200, 230, 244), 130)
        surf.fill((110, 160, 84), (0, 126, W, H))
        draw_abbey(surf, 192, 134)
        draw_tree(surf, 40, 146, 20)
        draw_tree(surf, 344, 146, 20)
        pygame.draw.ellipse(surf, (62, 168, 84), (40, 150, 304, 60))
        draw_fighter(surf, "hero", 134, 186, 1, "calm", 0, t, self.g.art)
        big = pygame.Surface((90, 60), pygame.SRCALPHA)
        draw_scarf_fan(big, 56, 56, t, 0.0)
        surf.blit(pygame.transform.scale(big, (135, 90)), (250 - 84, 186 - 84))
        for x in (152, 232):
            pygame.draw.line(surf, (60, 60, 70), (x, 150), (x + 4, 184), 3)
            surf.fill((150, 156, 170), (x + 2, 182, 10, 5))
        self.draw_talk(surf, 204)

    def draw_jeu(self, surf):
        g, t = self.g, self.t
        surf.blit(self.field, (0, 0))
        cx, cy = self.hole["cup"]
        b = self.balls[self.turn]
        for i in (1 - self.turn, self.turn):  # les joueurs, a cote de leur balle
            q = self.balls[i]
            if not q["in"] and i == self.turn and self.mode != "roule":
                a = self.angle if i == 0 or self.think else self.angle
                px, py = q["x"] - math.cos(a) * 4 + math.sin(a) * 15, q["y"] - math.sin(a) * 4 - math.cos(a) * 15
                turn = int(round((a + math.pi / 2) / (math.pi / 8))) % 16
                ped = make_top_ped(_TRASH_LOOK, 0, turn)
                pygame.draw.line(surf, (50, 48, 56), (px, py), (q["x"] - math.cos(a) * 5, q["y"] - math.sin(a) * 5), 2)
                surf.blit(ped, ped.get_rect(center=(int(px), int(py))))
                pygame.draw.circle(surf, (36, 70, 170) if i == 0 else (110, 70, 40), (int(px), int(py)), 4)
        if self.phase == "jeu" and self.turn == 0 and self.mode in ("vise", "force") and not b["in"]:
            x, y, a, s = b["x"], b["y"], self.angle, self.spin
            for q in range(13):
                a += s * 0.011 * 1.5
                s *= 0.975
                x, y = x + math.cos(a) * 7, y + math.sin(a) * 7
                if q % 2 == 0:
                    surf.fill((255, 255, 255), (int(x) - 1, int(y) - 1, 3, 3))
        for q, c in ((1, (255, 214, 60)), (0, (255, 255, 255))):
            ball = self.balls[q]
            if not ball["in"]:
                x, y = int(ball["x"]), int(ball["y"])
                pygame.draw.circle(surf, (34, 84, 48), (x + 1, y + 2), 4)
                pygame.draw.circle(surf, (30, 30, 34), (x, y), 4)
                pygame.draw.circle(surf, c, (x, y), 3)
        pygame.draw.line(surf, (240, 240, 240), (cx, cy), (cx, cy - 26), 2)
        w = int(math.sin(t * 0.12) * 2)
        pygame.draw.polygon(surf, (226, 50, 50), [(cx + 1, cy - 26), (cx + 15, cy - 21 + w), (cx + 1, cy - 16)])
        surf.fill((18, 28, 24), (0, 0, W, 18))
        g.text(surf, "Trou %d : %s" % (self.no + 1, self.hole["name"]), g.font_s, 6, 6, (255, 255, 255))
        n = [self.total[q] + (self.balls[q]["n"] if self.phase == "jeu" else 0) for q in (0, 1)]
        g.text(surf, "TOI %d" % n[0], g.font_m, 226, 4, (255, 255, 255))
        g.text(surf, "THOMAS %d" % n[1], g.font_m, 284, 4, (255, 214, 60))
        if self.phase != "jeu":
            return
        if self.turn == 0:
            y = {0: 176, 1: 30, 2: 96}[self.no]
            x0 = {0: 46, 1: 74, 2: 118}[self.no]
            pygame.draw.rect(surf, (18, 28, 24), (x0, y, 154, 26), border_radius=4)
            g.text(surf, "FORCE", g.font_s, x0 + 5, y + 3, (255, 255, 255))
            surf.fill((60, 74, 68), (x0 + 46, y + 4, 102, 7))
            v = self.level() if self.mode == "force" else 0
            surf.fill((250, int(220 - 150 * v), 60), (x0 + 46, y + 4, int(102 * v), 7))
            g.text(surf, "EFFET", g.font_s, x0 + 5, y + 14, (255, 255, 255))
            surf.fill((60, 74, 68), (x0 + 46, y + 17, 102, 3))
            pygame.draw.circle(surf, (120, 200, 255), (x0 + 97 + int(48 * self.spin), y + 18), 4)
        elif self.mode == "vise":
            g.text(surf, "Thomas vise...", g.font_m, W // 2, 208, (255, 226, 120), center=True)

    def draw_score(self, surf):
        g = self.g
        self.draw_jeu(surf)
        a, b = self.card[-1]
        lines = [(g.font_big, "Trou %d" % (self.no + 1), (255, 226, 90)), (g.font_m, "Toi : %d      Thomas : %d" % (a, b), (255, 255, 255)), (g.font_m, "Total : %d à %d" % tuple(self.total), (190, 230, 255))]
        if self.no == 2:
            lines.append((g.font_m, "Tu gagnes la partie !" if self.total[0] < self.total[1] else "Égalité : tournée générale !" if self.total[0] == self.total[1] else "Thomas gagne la partie...", (150, 240, 150)))
        self.panel(surf, 70, lines)
        self.hint(surf, 180)

    def bot_jeu(self, inp):
        if self.turn or self.mode == "roule":
            return
        if self.mode == "vise":
            if not self.wait:
                if getattr(self, "plan", None) is None:
                    self.plan = self.search(self.balls[0], 60, self.rnd)
                if self.plan:
                    self.angle = self.plan[0]
                    inp.space_pressed = True
        elif self.level() >= self.plan[1] - 0.01 or self.gauge > 1:
            inp.space_pressed, self.plan = True, None

    def bot_score(self, inp):
        inp.start_pressed = self.pt == 60


# ================================================================== NIVEAU 31 : L'AUTOROUTE E42
def make_back_car(kind, col):
    """L'arriere d'une voiture (ou d'un camion), 80 x 72."""
    s = pygame.Surface((80, 72), pygame.SRCALPHA)
    k, dark = (22, 22, 28), [v * 2 // 3 for v in col]
    if kind == "camion":
        pygame.draw.rect(s, k, (4, 0, 72, 60), border_radius=2)
        pygame.draw.rect(s, col, (6, 2, 68, 54))
        s.fill(dark, (39, 2, 2, 54))
        for x in (12, 64):
            s.fill((210, 214, 220), (x, 6, 2, 46))
        s.fill((240, 200, 50), (6, 48, 68, 4))
    else:
        top = 10 if kind == "break" else 18
        pygame.draw.polygon(s, k, [(17, top), (63, top), (72, 38), (72, 60), (8, 60), (8, 38)])
        pygame.draw.polygon(s, col, [(19, top + 2), (61, top + 2), (70, 38), (70, 58), (10, 58), (10, 38)])
        pygame.draw.polygon(s, (60, 84, 112), [(22, top + 5), (58, top + 5), (64, 35), (16, 35)])
        pygame.draw.polygon(s, (110, 142, 172), [(24, top + 6), (36, top + 6), (28, 34), (18, 34)])
        s.fill(dark, (10, 48, 60, 10))
        s.fill((244, 240, 226), (30, 47, 20, 8))
        s.fill((190, 40, 40), (32, 50, 16, 2))
    for x in (9, 59):
        s.fill(k, (x - 1, 39 if kind != "camion" else 53, 14, 8))
        s.fill((236, 54, 44), (x, 40 if kind != "camion" else 54, 12, 6))
        s.fill(k, (x, 60, 12, 10))
    return s


class RoadStage(TaleStage):
    name = "Niveau 31 - L'autoroute E42"
    tips = ["Cap sur les lacs de l'Eau d'Heure, par l'E42 !",
            "L'accélérateur est coincé : impossible de ralentir !",
            "Gauche / Droite : changer de bande.",
            "Évite les voitures... et les trous dans la route !"]
    first = "jeu"
    fail = "En panne !"
    LONG, HOR, LANE, SPEED = 62 * 60, 84, 150.0, 0.085

    def __init__(self, game):
        super().__init__(game)
        self.cars = [make_back_car("auto", c) for c in ((206, 60, 54), (70, 120, 190), (236, 236, 236), (90, 150, 90))]
        self.cars += [make_back_car("break", (120, 124, 136)), make_back_car("camion", (226, 226, 220)), make_back_car("camion", (70, 110, 160))]
        self.lane, self.cam, self.wheel, self.shake, self.inv = 1, 0.5, 0.0, 0, 0
        self.things, at, lane = [], 210.0, 1
        while at < self.LONG - 120:  # l'heure d'arrivee de chaque obstacle : jamais les deux bandes a la fois
            hole = self.rnd.random() < 0.42
            self.things.append({"at": at, "lane": lane, "hole": hole, "pic": self.rnd.randrange(len(self.cars)), "v": self.SPEED if hole else self.rnd.uniform(0.042, 0.052), "hit": False, "by": False})
            swap = self.rnd.random() < 0.68
            hard = at / self.LONG
            at += self.rnd.uniform(62, 84) - 20 * hard if swap else self.rnd.uniform(34, 50)
            lane = 1 - lane if swap else lane

    def put(self, wx, z):
        """Un point de la route (wx : 0 = ligne du milieu, 1 = une bande) a la profondeur z (1 = le pare-chocs)."""
        q = 1.0 / z
        return 192 + (wx - self.cam) * self.LANE * q + self.bend() * (1 - q) ** 3, self.HOR + 100 * q

    def bend(self):
        return math.sin(self.pt / 210.0) * 70 + math.sin(self.pt / 97.0) * 24

    def do_jeu(self, inp):
        g = self.g
        self.shake, self.inv = max(0, self.shake - 1), max(0, self.inv - 1)
        old = self.lane
        if inp.left_pressed:
            self.lane = 0
        elif inp.right_pressed:
            self.lane = 1
        if self.lane != old:
            g.audio.play("swing")
        goal = self.lane - 0.5
        d = goal - self.cam
        self.cam += clamp(d * 0.17, -0.085, 0.085)
        self.wheel += (clamp(d * 70, -45, 45) - self.bend() * 0.12 - self.wheel) * 0.2
        for o in self.things:
            if o["by"] or self.pt < o["at"] - 4:
                continue
            near = abs(o["lane"] - 0.5 - self.cam) < (0.36 if o["hole"] else 0.62)
            if near and not self.inv:
                o["hit"], self.inv, self.shake = True, 80, 26
                self.ouch("Boum, un trou !" if o["hole"] else "Crac, la carrosserie !", 192, 74)
                g.audio.play("stomp" if o["hole"] else "boom")
                if not self.live():
                    return
            if self.pt > o["at"] + 5:
                o["by"] = True
                if not o["hit"] and not o["hole"]:
                    self.g.audio.play("puck")
        if self.pt >= self.LONG:
            self.go("fin")
            g.add_beer(4 + 2 * self.hearts)
            g.audio.play("clear")

    def do_fin(self, inp):
        return "clear" if inp.start_pressed and self.pt > 50 else None

    def why(self):
        return "La voiture n'ira pas plus loin aujourd'hui..."

    def km(self):
        return max(0, int(math.ceil(38 * (1 - self.pt / float(self.LONG)))))

    def draw_world(self, surf):
        g, t = self.g, self.pt
        shade_sky(surf, (92, 166, 226), (206, 232, 244), self.HOR + 2)
        turn = self.bend()
        for i in range(5):
            x = int((i * 110 - turn * 0.8) % (W + 120)) - 60
            for q in range(3):
                pygame.draw.circle(surf, (248, 250, 255), (x + q * 13, 34 + i * 17 % 30 - (q == 1) * 5), 10)
        for i in range(9):  # collines et un terril
            pygame.draw.ellipse(surf, (112, 152, 112), (int(i * 70 - 60 - turn * 0.6), 66 + i * 7 % 9, 130, 50))
        pygame.draw.polygon(surf, (86, 96, 92), [(int(70 - turn * 0.6), 86), (int(112 - turn * 0.6), 58), (int(150 - turn * 0.6), 86)])
        for y in range(self.HOR, 192, 2):  # la route, tranche par tranche
            q = max(0.012, (y + 1 - self.HOR) / 100.0)
            z = 1.0 / q
            far = (z + t * self.SPEED) % 1.6 if z < 14 else 0.6
            cx = 192 - self.cam * self.LANE * q + turn * (1 - q) ** 3
            wide = self.LANE * q
            surf.fill((106, 160, 78) if (z + t * self.SPEED) % 3.2 < 1.6 or z > 14 else (98, 150, 72), (0, y, W, 2))
            surf.fill((150, 146, 138), (int(cx - wide * 1.42), y, int(wide * 2.84), 2))
            surf.fill((86, 88, 96) if far < 0.8 else (82, 84, 92), (int(cx - wide * 1.22), y, int(wide * 2.44), 2))
            for e in (-1.08, 1.08):
                surf.fill((240, 240, 236), (int(cx + e * wide - 3 * q), y, max(1, int(6 * q)), 2))
            if far < 0.65:
                surf.fill((240, 240, 236), (int(cx - 3 * q), y, max(1, int(6 * q)), 2))
        for i in range(12, -1, -1):  # les poteaux d'eclairage et les panneaux
            z = 1 + i * 3 - (t * self.SPEED) % 3
            if z < 1.05:
                continue
            q = 1 / z
            n = int(t * self.SPEED // 3) + i
            for side in (-1, 1):
                x, y = self.put(side * 1.62, z)
                if -80 < x < W + 80:
                    h = 118 * q
                    pygame.draw.line(surf, (112, 116, 126), (x, y), (x, y - h), max(1, int(4 * q)))
                    pygame.draw.line(surf, (112, 116, 126), (x, y - h), (x - side * 44 * q, y - h - 5 * q), max(1, int(3 * q)))
            if n % 14 == 7:
                x, y = self.put(1.95, z)
                w, h = 150 * q, 60 * q
                if w > 6:
                    pygame.draw.rect(surf, (96, 100, 110), (x - w * 0.3, y - h * 1.3, max(1, 4 * q), h * 1.3))
                    pygame.draw.rect(surf, (240, 244, 250), (x - w / 2, y - h * 2.2, w, h))
                    pygame.draw.rect(surf, (24, 78, 160), (x - w / 2 + 1, y - h * 2.2 + 1, w - 2, h - 2))
                    if w > 34:
                        sign = pygame.Surface((108, 42), pygame.SRCALPHA)
                        pygame.draw.rect(sign, (30, 130, 70), (4, 3, 26, 12))
                        sign.blit(g.font_s.render("E42", False, (255, 255, 255)), (8, 4))
                        for r, tx in enumerate(("Lacs de l'Eau d'Heure", "%d km" % self.km())):
                            sign.blit(g.font_s.render(tx, False, (255, 255, 255)), (4, 17 + r * 12))
                        surf.blit(pygame.transform.scale(sign, (int(w * 0.94), int(h * 0.88))), (int(x - w * 0.47), int(y - h * 2.12)))
        for o in sorted(self.things, key=lambda q: -(q["at"] - t) * q["v"]):
            z = 1.12 + (o["at"] - t) * o["v"]
            if o["by"] or not 0.8 < z < 30:
                continue
            x, y = self.put(o["lane"] - 0.5, z)
            q = 1 / z
            if o["hole"]:
                w, h = 100 * q, max(2, 24 * q)
                pygame.draw.ellipse(surf, (120, 116, 112), (x - w / 2 - 2 * q, y - h / 2 - 2 * q, w + 4 * q, h + 4 * q))
                pygame.draw.ellipse(surf, (22, 20, 24), (x - w / 2, y - h / 2, w, h))
                c = 22 * q
                for e in (x - w * 0.62, x + w * 0.62):  # deux cones orange pour prevenir
                    pygame.draw.polygon(surf, (246, 120, 40), [(e - c / 2, y), (e + c / 2, y), (e, y - c * 1.8)])
                    pygame.draw.line(surf, (250, 250, 250), (e - c / 4, y - c * 0.8), (e + c / 4, y - c * 0.8), max(1, int(c / 5)))
            else:
                w, h = max(3, int(112 * q)), max(3, int(100 * q))
                pic = pygame.transform.scale(self.cars[o["pic"]], (w, h))
                pygame.draw.ellipse(surf, (52, 52, 58), (x - w * 0.5, y - 5 * q, w, 10 * q))
                surf.blit(pic, (int(x - w / 2), int(y - h * 0.96)))

    def draw_cabin(self, surf):
        g, t = self.g, self.t
        k = (18, 18, 24)
        pygame.draw.polygon(surf, k, [(0, 0), (30, 0), (0, 96)])
        pygame.draw.polygon(surf, k, [(W, 0), (W - 30, 0), (W, 96)])
        pygame.draw.polygon(surf, k, [(0, 170), (70, 160), (314, 160), (W, 170), (W, H), (0, H)])
        pygame.draw.polygon(surf, (52, 48, 60), [(0, 173), (70, 163), (314, 163), (W, 173), (W, H), (0, H)])
        pygame.draw.polygon(surf, (78, 72, 88), [(0, 173), (70, 163), (314, 163), (W, 173), (W, 176), (314, 166), (70, 166), (0, 176)])
        pygame.draw.rect(surf, k, (250, 176, 88, 34), border_radius=4)  # l'autoradio
        pygame.draw.rect(surf, (30, 60, 50), (256, 181, 76, 12))
        g.text(surf, "%d km" % self.km(), g.font_s, 294, 187, (130, 250, 170), center=True)
        for q in range(4):
            pygame.draw.circle(surf, (120, 118, 134), (264 + q * 20, 202), 4)
        surf.fill(k, (170, 176, 58, 34))
        g.text(surf, "160", g.font_big, 199, 187, (255, 110, 80), center=True)
        g.text(surf, "BLOQUÉ", g.font_s, 199, 203, (255, 200, 90) if (t // 20) % 2 else (120, 90, 50), center=True)
        cx, cy, a = 98, 206, math.radians(self.wheel)
        pygame.draw.circle(surf, k, (cx, cy), 46, 10)
        pygame.draw.circle(surf, (96, 66, 50), (cx, cy), 44, 6)
        for q in (0, math.pi * 0.5, math.pi):
            pygame.draw.line(surf, k, (cx, cy), (cx + math.cos(a + q) * 40, cy + math.sin(a + q) * 40), 7)
        pygame.draw.circle(surf, k, (cx, cy), 12)
        for q in (-2.65, -0.5):  # les mains du heros
            hx, hy = cx + math.cos(a + q) * 42, cy + math.sin(a + q) * 42
            side = -1 if q < -1.5 else 1
            pygame.draw.line(surf, k, (hx, hy), (cx + side * 62, 218), 17)
            pygame.draw.line(surf, SKIN, (hx, hy), (cx + side * 62, 218), 13)
            pygame.draw.circle(surf, k, (int(hx), int(hy)), 10)
            pygame.draw.circle(surf, SKIN, (int(hx), int(hy)), 8)
        pygame.draw.rect(surf, k, (146, 19, 92, 27), border_radius=6)  # le retroviseur : on y voit le heros
        surf.fill((150, 190, 214), (150, 23, 84, 19))
        surf.fill(SKIN, (172, 26, 34, 16))
        surf.fill((36, 70, 170), (170, 23, 38, 6))
        surf.fill(HAIR, (164, 28, 8, 14))
        surf.fill(HAIR, (206, 28, 8, 14))
        blink = t % 170 < 6
        for x in (180, 193):
            surf.fill((255, 255, 255) if not blink else SKIN, (x, 32, 6, 4))
            surf.fill(k, (x + 2 + int(clamp(self.wheel / 20, -1, 1)), 33, 2, 1 if blink else 3))
        pygame.draw.line(surf, k, (192, 0), (192, 20), 4)
        fx = 192 + int(math.sin(t * 0.09) * 4 + self.wheel * 0.1)  # le petit velo qui pend
        pygame.draw.line(surf, (230, 230, 230), (192, 46), (fx, 57))
        for q in (-5, 5):
            pygame.draw.circle(surf, (250, 210, 60), (fx + q, 63), 4, 1)
        pygame.draw.line(surf, (250, 210, 60), (fx - 5, 63), (fx + 4, 58))

    def draw_jeu(self, surf):
        g = self.g
        self.draw_world(surf)
        if self.shake:
            surf.blit(surf.copy(), (random.randint(-3, 3), random.randint(-3, 3)))
        self.draw_cabin(surf)
        surf.fill((18, 16, 24), (0, 0, W, 18))
        self.draw_hud(surf)
        g.text(surf, "LES LACS", g.font_s, 170, 6, (255, 226, 90))
        surf.fill((58, 56, 70), (232, 6, 140, 7))
        surf.fill((120, 210, 250), (232, 6, int(140 * min(1.0, self.pt / float(self.LONG) if self.phase == "jeu" else 1)), 7))

    def draw_fin(self, surf):
        g, t = self.g, self.t
        shade_sky(surf, (92, 166, 226), (206, 232, 244), 100)
        for i in range(6):
            pygame.draw.ellipse(surf, (92, 140, 84), (i * 80 - 50, 74 + i * 7 % 12, 150, 60))
        surf.fill((62, 138, 186), (0, 104, W, 50))
        for i in range(20):
            surf.fill((130, 194, 222), (int((i * 47 + t * 0.2) % W), 110 + i * 11 % 40, 14, 1))
        surf.fill((228, 206, 150), (0, 150, W, 70))
        pic = pygame.transform.scale(self.cars[0], (110, 99))
        surf.blit(pic, (228, 104))
        draw_fighter(surf, "hero", 150, 196, 1, "win", 0, t, g.art)
        self.panel(surf, 26, [(g.font_big, "Les lacs de l'Eau d'Heure !", (255, 226, 90)), (g.font_m, "La voiture fume, mais on y est.", (255, 255, 255))])
        self.hint(surf, 206)

    def bot_jeu(self, inp):
        nxt = next((o for o in self.things if not o["by"] and o["at"] > self.pt - 6), None)
        if nxt and nxt["at"] - self.pt < 45 and nxt["lane"] == self.lane:
            inp.left_pressed, inp.right_pressed = self.lane == 1, self.lane == 0


# ================================================================== NIVEAU 32 : LE TELESKI
WAKE_FIGS = [("180", "spin", 180), ("Ollie", "grab", 0), ("Indy grab", "grab", 20), ("Tantrum", "flip", -360), ("Raley", "raley", 0), ("360", "spin", 360),
             ("Backroll", "flip", -360), ("Front flip", "flip", 360), ("Method", "grab", -25), ("S-Bend", "raley", 360), ("540", "spin", 540), ("Hoochie Glide", "raley", 20),
             ("Krypt", "raley", 180), ("Double backroll", "flip", -720)]
WAKE_RAILS = ["Boardslide", "Nosepress", "50-50"]
WAKE_RAMPS = {  # le profil de chaque tremplin : (distance, hauteur) ; l'elan ; la couleur
    "kicker": ([(0, 0), (54, 24)], 4.5, (226, 70, 60)),
    "grand": ([(0, 0), (40, 10), (74, 30), (92, 48)], 5.2, (240, 170, 50)),
    "table": ([(0, 0), (40, 24), (110, 24), (130, 32)], 4.6, (70, 140, 210)),
    "marches": ([(0, 0), (30, 16), (58, 16), (88, 34), (112, 34)], 4.5, (150, 90, 190)),
    "rail": ([(0, 0), (22, 18), (170, 18)], 4.2, (90, 176, 110)),
    "bosse": ([(0, 0), (30, 18), (62, 26), (94, 18), (126, 36)], 4.7, (230, 110, 170)),
}
ARROWS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}


def draw_arrow(surf, way, x, y, col, r=8):
    """Une touche flechee."""
    dx, dy = ARROWS[way]
    pygame.draw.rect(surf, (20, 22, 34), (x - r - 2, y - r - 2, r * 2 + 4, r * 2 + 4), border_radius=4)
    pygame.draw.rect(surf, col, (x - r, y - r, r * 2, r * 2), border_radius=3)
    pygame.draw.polygon(surf, (20, 22, 34), [(x + dx * 6, y + dy * 6), (x - dx * 3 + dy * 6, y - dy * 3 + dx * 6), (x - dx * 3 - dy * 6, y - dy * 3 - dx * 6)])


class WakeStage(TaleStage):
    name = "Niveau 32 - Le téléski nautique"
    tips = ["Le câble te tire sur le lac de l'Eau d'Heure : place au wakeboard !",
            "ESPACE au bout du tremplin : sauter plus haut.",
            "En l'air, tape les flèches demandées pour faire la figure.",
            "Une erreur et c'est la gamelle. Vise la coupe !"]
    fail = "Pas de coupe..."
    TALKS = {"intro": [("moniteur", ["Tiens bien la poignée, Mulet !", "Fais-nous de belles figures."]), ("hero", ["Le bmx, le wakeboard...", "c'est la même chose, mais mouillé !"])]}
    SPOTS = {"moniteur": (286, 92), "hero": (152, 92)}
    WATER, AT, GOAL, COUNT, V = 168, 112, 2600, 14, 2.5

    def __init__(self, game):
        super().__init__(game)
        self.dist, self.mode, self.y, self.vy, self.fall = 0.0, "eau", 0.0, 0.0, 0
        self.score, self.combo, self.done, self.clean = 0, 0, 0, 0
        self.keys, self.typed, self.fig, self.turn, self.air = [], 0, None, 0.0, 0
        self.power, self.won = False, 0
        order = []
        while len(order) < self.COUNT:  # tous les tremplins passent avant de revenir
            bag = list(WAKE_RAMPS)
            self.rnd.shuffle(bag)
            if order and bag[0] == order[-1]:
                bag.append(bag.pop(0))
            order += bag
        self.ramps, x = [], 420.0
        figs = WAKE_FIGS[:]
        self.rnd.shuffle(figs)
        figs.sort(key=lambda f: abs(f[2]) > 360)
        for i in range(self.COUNT):
            kind = order[i]
            fig = (self.rnd.choice(WAKE_RAILS), "rail", 0) if kind == "rail" else figs[i % len(figs)]
            keys = []
            for _ in range(2 + (i >= 3) + (i >= 9)):
                keys.append(self.rnd.choice([w for w in ARROWS if not keys or w != keys[-1]]))
            self.ramps.append({"x": x, "kind": kind, "fig": fig, "keys": keys, "used": False})
            x += WAKE_RAMPS[kind][0][-1][0] + self.rnd.randint(330, 400)
        self.end = x

    def ramp_h(self, r, u):
        pts = WAKE_RAMPS[r["kind"]][0]
        for (a, ha), (b, hb) in zip(pts, pts[1:]):
            if a <= u <= b:
                return ha + (hb - ha) * (u - a) / float(b - a)
        return None

    def do_intro(self, inp):
        if self.chat(inp):
            self.go("glisse")

    def crash(self):
        self.mode, self.fall, self.combo, self.y = "chute", 80, 0, 0.0
        self.g.audio.play("splash")
        self.spray(self.AT, self.WATER, (220, 240, 250), 34, 4)
        self.pop("Gamelle !", self.AT, 104, (255, 140, 120), 80)

    def do_glisse(self, inp):
        g = self.g
        if self.mode != "chute":
            self.dist += self.V
        me = self.dist
        r = next((q for q in self.ramps if not q["used"] and me >= q["x"]), None)
        if self.mode == "eau":
            self.y = 0.0
            if r:
                self.mode, self.now, self.power = "rampe", r, False
                g.audio.play("block")
        if self.mode == "rampe":
            u = me - self.now["x"]
            long = WAKE_RAMPS[self.now["kind"]][0][-1][0]
            if inp.space_pressed and not self.power and u > long - 46:
                self.power = True
                g.audio.play("jump")
                self.pop("Bien poussé !", self.AT, 150, (150, 240, 255))
            h = self.ramp_h(self.now, u)
            if h is None:  # le bout du tremplin : on decolle
                self.now["used"] = True
                self.mode, self.air, self.typed = "air", 0, 0
                self.fig, self.keys = self.now["fig"], self.now["keys"]
                self.vy = WAKE_RAMPS[self.now["kind"]][1] * (1.14 if self.power else 1.0)
            else:
                self.y = h
        elif self.mode == "air":
            self.air += 1
            self.vy -= 0.082
            self.y += self.vy
            pressed = [w for w in ARROWS if getattr(inp, w + "_pressed")]
            if pressed and self.typed < len(self.keys):
                if self.keys[self.typed] in pressed:
                    self.typed += 1
                    g.audio.play("key")
                    if self.typed == len(self.keys):
                        self.combo += 1
                        n = 100 * len(self.keys) + (50 if self.power else 0) + 25 * min(4, self.combo - 1)
                        self.score += n
                        self.clean += 1
                        g.audio.play("power")
                        self.pop("%s ! +%d" % (self.fig[0], n), 250, 122, (255, 226, 90), 90)
                        if self.clean % 3 == 0:
                            g.add_beer(1)
                else:
                    g.audio.play("wrong")
                    self.typed = 99
            goal = 1.0 if self.typed == len(self.keys) else 0.0 if self.typed != 99 else 0.35
            self.turn += (goal - self.turn) * 0.07
            if self.y <= 0:
                self.done += 1
                good = self.typed == len(self.keys)
                self.y, self.turn = 0.0, 0.0
                if good:
                    self.mode = "eau"
                    g.audio.play("splash")
                    self.spray(self.AT, self.WATER, (220, 240, 250), 16, 3)
                else:
                    self.crash()
        elif self.mode == "chute":
            self.fall -= 1
            if self.fall <= 0:
                self.mode = "eau"
        if self.dist > self.end:
            if self.score >= self.GOAL:
                self.go("fin")
                g.add_beer(10)
                g.audio.play("clear")
            else:
                self.lose()

    def do_fin(self, inp):
        if self.pt % 34 == 1:
            self.spray(self.rnd.randrange(40, 344), self.rnd.randrange(30, 70), self.rnd.choice(((255, 214, 70), (250, 90, 80), (120, 200, 255))), 30, 3.2)
        return "clear" if inp.start_pressed and self.pt > 80 else None

    def why(self):
        return "%d points sur %d : allez, encore un tour !" % (self.score, self.GOAL)

    def draw_lake(self, surf):
        t, s = self.t, self.dist
        shade_sky(surf, (86, 168, 230), (208, 234, 246), 112)
        pygame.draw.circle(surf, (255, 240, 170), (62, 44), 13)
        for i in range(5):
            x = int((i * 104 - s * 0.05) % (W + 90)) - 45
            for q in range(3):
                pygame.draw.circle(surf, (250, 252, 255), (x + q * 12, 40 + i * 19 % 28 - (q == 1) * 5), 9)
        for i in range(8):
            pygame.draw.ellipse(surf, (98, 146, 96), (int((i * 83 - s * 0.14) % (W + 170)) - 160, 86 + i * 5 % 12, 160, 60))
        for i in range(12):
            x = int((i * 46 - s * 0.3) % (W + 60)) - 30
            pygame.draw.circle(surf, (58, 104, 62), (x, 116), 10 + i * 3 % 6)
        surf.fill((226, 206, 152), (0, 120, W, 6))
        for i in range(14):  # les gens sur la plage
            x = int((i * 53 - s * 0.45) % (W + 60)) - 30
            c = ((214, 60, 60), (250, 206, 70), (240, 240, 240), (30, 30, 34))[i % 4]
            up = (t // 10 + i) % 4 == 0
            surf.fill(c, (x, 113 - up, 5, 7))
            surf.fill(SKIN, (x + 1, 109 - up, 3, 4))
            if i % 5 == 0:
                pygame.draw.polygon(surf, c, [(x + 10, 108), (x + 20, 100), (x + 30, 108)])
                surf.fill((240, 240, 240), (x + 20, 104, 1, 17))
        surf.fill((46, 122, 172), (0, 126, W, H))
        for i in range(44):
            y = 130 + i * 37 % 84
            v = 0.4 + (y - 126) / 70.0
            surf.fill((96, 170, 208) if i % 3 else (150, 206, 230), (int((i * 61 - s * v) % (W + 30)) - 24, y, 8 + i % 4 * 5, 1))

    def draw_cable(self, surf, hx, hy):
        k = (40, 44, 54)
        for i in range(4):  # les pylones
            x = int((i * 190 - self.dist * 0.7) % 760) - 120
            pygame.draw.line(surf, k, (x - 10, 128), (x, 22), 3)
            pygame.draw.line(surf, k, (x + 10, 128), (x, 22), 3)
            for q in range(3):
                pygame.draw.line(surf, k, (x - 8 + q * 3, 106 - q * 28), (x + 8 - q * 3, 106 - q * 28), 1)
        pygame.draw.line(surf, k, (0, 25), (W, 25), 2)
        pygame.draw.rect(surf, (214, 60, 54), (258, 22, 16, 7))
        pygame.draw.line(surf, (236, 236, 230), (266, 29), (hx, hy), 1)

    def rider(self):
        """Le heros sur sa planche, sur une image a part que l'on peut faire tourner. Renvoie l'image et la poignee."""
        s = pygame.Surface((110, 110), pygame.SRCALPHA)
        k = (22, 20, 26)
        cx, cy = 55, 55
        style = self.fig[1] if self.mode == "air" and self.fig and self.typed != 99 else None
        low = 6 if self.mode == "rampe" else int(math.sin(self.t * 0.2) * 1.5)
        raley = style == "raley" and self.turn > 0.15
        grab = style == "grab" and self.turn > 0.15
        fx, fy = (cx - 30, cy + 2) if raley else (cx, cy + (14 if grab else 27))
        board = [(fx - 24, fy + 1), (fx - 18, fy + 5), (fx + 18, fy + 5), (fx + 25, fy)]
        pygame.draw.lines(s, k, False, board, 7)
        pygame.draw.lines(s, (250, 210, 60), False, board, 4)
        pygame.draw.line(s, (214, 50, 50), (fx - 6, fy + 5), (fx + 6, fy + 5), 3)
        hips = (cx - 6, cy + 4 + low // 2)
        for q in (-9, 9):
            knee = ((hips[0] + fx + q) / 2 + (0 if raley else 5), (hips[1] + fy) / 2 - (3 if grab else 0))
            pygame.draw.lines(s, k, False, [hips, knee, (fx + q, fy)], 8)
            pygame.draw.lines(s, (40, 60, 130), False, [hips, knee], 6)
            pygame.draw.lines(s, SKIN, False, [knee, (fx + q, fy)], 5)
        neck = (cx + (12 if raley else 1), cy - 13 + low)
        pygame.draw.line(s, k, hips, neck, 16)
        pygame.draw.line(s, (214, 60, 54), hips, neck, 13)
        mid = ((hips[0] + neck[0]) // 2, (hips[1] + neck[1]) // 2)
        pygame.draw.line(s, (250, 230, 120), (mid[0] - 5, mid[1]), (mid[0] + 5, mid[1]), 2)
        head = (neck[0] + 4, neck[1] - 9)
        for q in range(4):
            pygame.draw.line(s, HAIR if q % 2 else HAIR_DK, (head[0] - 5, head[1] - 2 + q * 3), (head[0] - 17 - q, head[1] + 1 + q * 3 + int(math.sin(self.t * 0.4 + q) * 2)), 3)
        pygame.draw.circle(s, k, head, 9)
        pygame.draw.circle(s, SKIN, head, 8)
        pygame.draw.rect(s, k, (head[0] - 9, head[1] - 10, 18, 8), border_radius=4)  # le casque
        pygame.draw.rect(s, (36, 70, 170), (head[0] - 8, head[1] - 9, 16, 6), border_radius=3)
        s.fill(k, (head[0] + 3, head[1] - 1, 2, 2))
        s.fill(HAIR_DK, (head[0], head[1] + 3, 8, 3))
        hand = (cx + 25, neck[1] + (-2 if raley else 8))
        pygame.draw.line(s, k, (neck[0], neck[1] + 4), hand, 7)
        pygame.draw.line(s, SKIN, (neck[0], neck[1] + 4), hand, 5)
        pygame.draw.line(s, k, (hand[0], hand[1] - 5), (hand[0], hand[1] + 5), 3)
        if grab:
            pygame.draw.line(s, SKIN, (neck[0] - 2, neck[1] + 5), (fx - 3, fy + 2), 5)
        return s, (hand[0] - cx, hand[1] - cy), style

    def draw_glisse(self, surf):
        g, t = self.g, self.t
        self.draw_lake(surf)
        base = self.WATER
        for r in self.ramps:
            x0 = int(r["x"] - self.dist) + self.AT
            pts, _v, col = WAKE_RAMPS[r["kind"]]
            if x0 > W + 20 or x0 + pts[-1][0] < -30:
                continue
            line = [(x0 + a, base + 6 - h) for a, h in pts]
            end = line[-1]
            if r["kind"] == "rail":
                for q in range(24, 171, 48):
                    pygame.draw.line(surf, (30, 34, 44), (x0 + q, base + 8), (x0 + q, base - 12), 4)
                pygame.draw.lines(surf, (24, 26, 34), False, line, 9)
                pygame.draw.lines(surf, col, False, line, 6)
                continue
            pygame.draw.polygon(surf, (24, 26, 34), [(x0 - 3, base + 9)] + [(a, b - 2) for a, b in line] + [(end[0] + 3, base + 9)])
            pygame.draw.polygon(surf, col, line + [(end[0], base + 7)])
            for q in range(12, pts[-1][0], 16):
                h = self.ramp_h(r, q) or 0
                pygame.draw.line(surf, [v * 3 // 4 for v in col], (x0 + q, base + 7), (x0 + q, base + 7 - h), 2)
            pygame.draw.lines(surf, (250, 250, 250), False, line, 2)
        y = base - 26 - (self.y if self.y < 36 else 36 + (self.y - 36) * 0.26)  # de tres haut, la camera suit un peu
        if self.mode == "chute":
            for q in range(3):
                pygame.draw.ellipse(surf, (206, 232, 244), (self.AT - 14 - q * 9, base - q * 2, 28 + q * 18, 8 + q * 4), 1)
            pygame.draw.circle(surf, (22, 20, 26), (self.AT, base - 4), 9)
            pygame.draw.circle(surf, SKIN, (self.AT, base - 4), 8)
            pygame.draw.rect(surf, (36, 70, 170), (self.AT - 8, base - 13, 16, 6), border_radius=3)
            surf.fill((46, 122, 172), (self.AT - 12, base + 1, 24, 6))
            pygame.draw.line(surf, (250, 210, 60), (self.AT + 16, base - 1), (self.AT + 46, base + 2 + int(math.sin(t * 0.1) * 2)), 4)
            self.draw_cable(surf, self.AT + 40, base - 20)
        else:
            pic, hand, style = self.rider()
            a, wide = 0.0, 1.0
            if style == "flip":
                a = -self.fig[2] * self.turn
            elif style in ("grab", "raley"):
                a = self.fig[2] * self.turn
            elif self.mode == "rampe":
                a = 16
            elif self.typed == 99:
                a = -70 * self.turn
            if style == "spin":
                k = wide = math.cos(math.radians(self.fig[2] * self.turn))
                pic = pygame.transform.scale(pic if k >= 0 else pygame.transform.flip(pic, True, False), (max(24, int(110 * abs(k))), 110))
            if a:
                pic = pygame.transform.rotate(pic, a)
            b = math.radians(-a)
            hx, hy = hand[0] * math.cos(b) - hand[1] * math.sin(b), hand[0] * math.sin(b) + hand[1] * math.cos(b)
            self.draw_cable(surf, self.AT + hx * wide, y + hy)
            if self.mode == "eau":  # le sillage
                for q in range(12):
                    r = 2 + (q * 7 + t) % 5
                    pygame.draw.circle(surf, (224, 242, 250), (self.AT - 18 - q * 9, base + 5 - q % 3 * 2), max(1, r - q // 4))
            elif self.mode == "air":
                pygame.draw.ellipse(surf, (34, 98, 144), (self.AT - 18, base + 4, 36, 6))
            surf.blit(pic, pic.get_rect(center=(self.AT, int(y))))
        surf.fill((14, 24, 40), (0, 0, W, 18))
        self.draw_hud(surf, hearts=False)
        g.text(surf, "%d / %d points" % (self.score, self.GOAL), g.font_m, 90, 4, (150, 240, 150) if self.score >= self.GOAL else (255, 255, 255))
        g.text(surf, "Tremplin %d / %d" % (min(self.COUNT, self.done + 1), self.COUNT), g.font_s, 284, 6, (190, 220, 250))
        nxt = next((q for q in self.ramps if not q["used"]), None)
        fig, keys, n = (self.fig, self.keys, self.typed) if self.mode == "air" else (nxt["fig"], nxt["keys"], 0) if nxt and nxt["x"] - self.dist < 230 else (None, [], 0)
        if fig and self.phase == "glisse" and self.mode != "chute":
            w = max(len(keys) * 24, g.font_big.size(fig[0])[0]) + 20
            box = pygame.Surface((w, 46), pygame.SRCALPHA)
            box.fill((14, 24, 40, 200))
            surf.blit(box, (250 - w // 2, 34))
            g.text(surf, fig[0], g.font_big, 250, 45, (255, 226, 90), center=True)
            for i, way in enumerate(keys):
                x = 250 + int((i - (len(keys) - 1) / 2.0) * 24)
                live = self.mode == "air"
                draw_arrow(surf, way, x, 67, (110, 226, 120) if i < n and n != 99 else (240, 100, 90) if n == 99 else (255, 236, 130) if live and i == n else (190, 196, 210) if live else (130, 136, 152))
            if self.mode == "rampe" and not self.power:
                g.text(surf, "ESPACE !", g.font_m, self.AT + 10, 92, (150, 240, 255), center=True)

    def draw_intro(self, surf):
        g, t = self.g, self.t
        self.draw_lake(surf)
        self.draw_cable(surf, 330, 120)
        k = (40, 30, 26)
        surf.fill(k, (96, 172, W, 14))
        surf.fill((176, 128, 82), (96, 173, W, 11))
        for x in range(100, W, 14):
            surf.fill((140, 98, 62), (x, 173, 1, 11))
        for x in (120, 210, 300, 370):
            surf.fill(k, (x, 185, 6, 31))
        draw_fighter(surf, "hero", 152, 173, 1, "calm", 0, t, g.art)
        big = pygame.Surface((60, 60), pygame.SRCALPHA)
        draw_person(big, 30, 56, t, (240, 150, 40), (220, 190, 110), arms="left")
        surf.blit(pygame.transform.scale(big, (84, 84)), (286 - 42, 173 - 78))
        pygame.draw.rect(surf, (250, 210, 60), (196, 122, 10, 50), border_radius=5)
        surf.fill((214, 50, 50), (196, 142, 10, 6))
        self.draw_talk(surf, 202)

    def draw_fin(self, surf):
        g, t = self.g, self.t
        self.draw_lake(surf)
        surf.fill((228, 206, 150), (0, 164, W, 60))
        k = (40, 30, 20)
        pygame.draw.rect(surf, (240, 240, 236), (150, 176, 84, 24))
        pygame.draw.rect(surf, k, (150, 176, 84, 24), 1)
        g.text(surf, "1", g.font_big, 192, 189, (206, 50, 50), center=True)
        draw_front_hero(surf, 192, 177, t, 0.8, mic=False)
        cx, cy = 226, 120 + int(math.sin(t * 0.1) * 2)  # la coupe
        pygame.draw.circle(surf, k, (cx - 13, cy), 8, 4)
        pygame.draw.circle(surf, k, (cx + 13, cy), 8, 4)
        pygame.draw.circle(surf, (230, 170, 40), (cx - 13, cy), 7, 2)
        pygame.draw.circle(surf, (230, 170, 40), (cx + 13, cy), 7, 2)
        pygame.draw.polygon(surf, k, [(cx - 15, cy - 13), (cx + 15, cy - 13), (cx + 9, cy + 9), (cx + 3, cy + 13), (cx + 3, cy + 20), (cx + 10, cy + 27), (cx - 10, cy + 27), (cx - 3, cy + 20), (cx - 3, cy + 13), (cx - 9, cy + 9)])
        pygame.draw.polygon(surf, (255, 206, 60), [(cx - 13, cy - 11), (cx + 13, cy - 11), (cx + 7, cy + 8), (cx + 1, cy + 12), (cx + 1, cy + 21), (cx + 7, cy + 25), (cx - 7, cy + 25), (cx - 1, cy + 21), (cx - 1, cy + 12), (cx - 7, cy + 8)])
        surf.fill((255, 242, 170), (cx - 9, cy - 9, 3, 13))
        for i in range(8):
            surf.blit(g.art.beer, (92 + i % 4 * 13 - (i // 4) * 0, 186 - i // 4 * 14))
        for i in range(4):
            draw_cheerer(surf, (30, 68, 306, 350)[i], 204, t, i)
        self.panel(surf, 24, [(g.font_big, "La coupe est pour toi !", (255, 226, 90)), (g.font_m, "%d points, %d figures sur %d" % (self.score, self.clean, self.COUNT), (255, 255, 255))], stars=1 + (self.score >= 3800) + (self.score >= 5000))
        self.hint(surf, 208)

    def bot_glisse(self, inp):
        if self.mode == "air" and self.typed < len(self.keys) and self.air % 14 == 13:
            setattr(inp, self.keys[self.typed] + "_pressed", True)
        elif self.mode == "rampe":
            inp.space_pressed = self.dist - self.now["x"] > WAKE_RAMPS[self.now["kind"]][0][-1][0] - 20


NEW_STAGES = {"bar": BarStage, "path": PathStage, "arcade": ArcadeStage, "quiz": QuizStage, "fish": FishStage, "road2": MarketRoadStage, "market": MarketStage, "house": HouseStage,
              "party": PartyStage, "police": PoliceStage, "ride": FootRideStage, "futsal": FutsalStage, "deco": DecoStage, "anthem": AnthemStage, "cans": CansStage, "palace": PalaceStage, "concert": ConcertStage, "sewer": SewerStage, "trash": TrashStage,
              "snow": SnowStage, "slide": SlideStage, "central": CentralStage, "coal": CoalStage, "aulne": AulneStage, "golf": GolfStage, "e42": RoadStage, "wake": WakeStage}


# ================================================================== ENTREES
class Input:
    def __init__(self):
        self.left = self.right = self.jump_held = False
        self.jump_pressed = self.attack_pressed = self.start_pressed = False
        self.left_pressed = self.right_pressed = self.space_pressed = False
        self.up_pressed = self.down_pressed = False
        self.bike_pressed = False  # C : le coup de velo de la bagarre
        self.up = self.down = False  # touches maintenues (le volant)
        self.space = False  # ESPACE maintenu
        self.digit = 0
        self.typed = []
        self.text = []  # saisie libre (niveau 17)
        self.mouse = None  # le pointeur, en pixels du jeu


LEVEL_KINDS = ["plat", "lanes", "race", "plat", "plat", "fries", "snow", "binche", "derby", "drive",
               "slide", "bar", "path", "arcade", "quiz", "fish", "road2", "market", "house",
               "party", "police", "ride", "futsal", "deco", "anthem", "cans", "palace", "concert", "sewer", "trash",
               "central", "coal", "aulne", "golf", "e42", "wake"]
LEVEL_MENU = ["1. Ville-Basse", "2. Le Stade", "3. Les Terrils", "4. Bois du Cazier",
              "5. En route chez Robert", "5 bis. La friterie", "5 ter. Pipi dans la neige", "6. Carnaval de Binche", "7. La foire", "8. La route du café", "8 bis. Les bières au comptoir",
              "9. Le bar", "10. Le bon chemin", "11. Bd Tirou Arcade", "11 bis. Le coin à poissons", "12. La pêche", "13. En route pour le marché",
              "14. Le marché", "15. La maison", "16. La crémaillère", "17. Au poste", "18. La descente",
              "19. Mini-foot en salle", "20. On décore la ville", "21. La Brabançonne",
              "22. Les canettes", "23. Le palais du roi", "24. Le concert du château", "25. Les égouts", "26. La décharge",
              "27. La centrale électrique", "28. Le charbon du Cazier", "29. L'abbaye d'Aulne", "30. Le mini-golf", "31. L'autoroute E42", "32. Le téléski nautique"]
MENU_ROWS = 14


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
        self.font_t = pygame.font.Font(None, 11)
        self.font_m = pygame.font.Font(None, 22)
        self.font_big = pygame.font.Font(None, 30)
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
        self.menu, self.mode_i = "mode", 0  # l'accueil : "mode", "pass" (mot de passe) ou "levels"
        self.admin, self.typed, self.wrong, self.vip = False, "", 0, 0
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
        self.leave_stage()
        if self.kind in NEW_STAGES:
            self.stage = NEW_STAGES[self.kind](self)
            return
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

    def leave_stage(self):
        """On quitte un niveau : on arrete ses sons et on remet la musique."""
        if self.stage is not None and hasattr(self.stage, "close"):
            self.stage.close()
        self.audio.set_music(0.55)
        self.audio.choose("velo" if self.kind in ("race", "ride") and self.state != "title" else "music")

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
            self.update_title(inp)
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
                self.audio.choose("music")
                self.t = 0

    PASSWORD = "jupiler"

    def update_title(self, inp):
        """L'accueil : la campagne depuis le niveau 1, ou le choix du niveau derriere un mot de passe."""
        self.vip = max(0, self.vip - 1)
        if self.menu == "levels":
            step = 0
            if inp.right_pressed:  # colonne suivante ; sur la derniere, plus courte, on s'arrete au dernier niveau
                step, last = MENU_ROWS, len(LEVEL_KINDS) - 1
                if self.menu_i + step > last and self.menu_i // MENU_ROWS < last // MENU_ROWS:
                    step = last - self.menu_i
            elif inp.left_pressed:
                step = -MENU_ROWS
            step += int(inp.down_pressed) - int(inp.up_pressed)
            if step:
                self.menu_i = (self.menu_i + step) % len(LEVEL_KINDS)
                self.audio.play("key")
            if inp.start_pressed or inp.space_pressed:
                self.start_game(self.menu_i)
        elif self.menu == "pass":
            for c in inp.text:
                if c == "\b":
                    self.typed = self.typed[:-1]
                elif c.isalnum() and len(self.typed) < 12:
                    self.typed += c
                    self.audio.play("key")
            self.wrong = max(0, self.wrong - 1)
            if inp.start_pressed:
                if self.typed.lower() == self.PASSWORD:
                    self.admin, self.menu, self.vip = True, "levels", 260
                    self.audio.speak("vip")
                else:
                    self.typed, self.wrong = "", 100
                    self.audio.play("wrong")
        else:
            if inp.up_pressed or inp.down_pressed:
                self.mode_i = 1 - self.mode_i
                self.audio.play("key")
            if inp.start_pressed or inp.space_pressed:
                if self.mode_i == 0:
                    self.start_game(0)
                else:
                    self.menu, self.typed, self.wrong = "levels" if self.admin else "pass", "", 0
                    self.audio.play("block")

    def back_title(self):
        """Echap sur l'accueil : on revient au premier menu ; faux si on y est deja."""
        if self.menu == "mode":
            return False
        self.menu = "mode"
        return True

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
                self.text(s, "Des terrils de Charleroi aux lacs de l'Eau d'Heure,", self.font_m, W // 2, 84, (240, 240, 240), center=True)
                self.text(s, "te voilà le roi du vélo, du golf et du wakeboard !", self.font_m, W // 2, 102, (240, 240, 240), center=True)
                self.text(s, "Le roi et la reine paient leur tournée. Santé !", self.font_m, W // 2, 120,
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
            if self.kind in NEW_STAGES:
                veil = pygame.Surface((W, 86), pygame.SRCALPHA)
                veil.fill((0, 0, 0, 150))
                s.blit(veil, (0, 62))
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

    def draw_modes(self, s):
        if self.menu == "mode":
            for i, (label, info) in enumerate((("Campagne", "Toute l'aventure, depuis le niveau 1"), ("Choisir un niveau", "Mode administrateur : mot de passe"))):
                sel = i == self.mode_i
                r = pygame.Rect(W // 2 - 116, 58 + i * 52, 232, 44)
                pygame.draw.rect(s, (200, 40, 45) if sel else (36, 36, 54), r, border_radius=6)
                pygame.draw.rect(s, (255, 226, 90) if sel else (110, 112, 136), r, 2, border_radius=6)
                self.text(s, label, self.font_big, W // 2, r.y + 16, (255, 245, 200) if sel else (210, 214, 226), center=True)
                self.text(s, info, self.font_s, W // 2, r.y + 34, (255, 220, 200) if sel else (160, 166, 184), center=True)
            if self.admin:
                self.text(s, "(déjà ouvert)", self.font_s, W // 2, 164, (150, 230, 160), center=True)
            keys = "Flèches haut et bas : choisir    ENTRÉE : valider    M : son"
        else:
            self.text(s, "Mot de passe", self.font_big, W // 2, 72, (255, 245, 200), center=True)
            shake = int(math.sin(self.wrong * 0.9) * 4) if self.wrong > 70 else 0
            r = pygame.Rect(W // 2 - 80 + shake, 88, 160, 30)
            pygame.draw.rect(s, (24, 22, 38), r, border_radius=5)
            pygame.draw.rect(s, (255, 110, 100) if self.wrong else (255, 226, 90), r, 2, border_radius=5)
            n = len(self.typed)
            for q in range(n):  # une etoile par lettre
                pygame.draw.circle(s, (255, 255, 255), (int(r.centerx + (q - (n - 1) / 2.0) * 12), r.centery), 4)
            if (self.t // 20) % 2:
                s.fill((255, 255, 255), (int(r.centerx + n * 6 + 3), r.y + 7, 2, 16))
            if self.wrong:
                self.text(s, "Ce n'est pas le bon mot de passe !", self.font_s, W // 2, 132, (255, 130, 120), center=True)
            keys = "ENTRÉE : valider    ÉCHAP : retour"
        self.text(s, keys, self.font_s, W // 2, 173, (170, 180, 195), center=True)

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
        s.blit(self.art.beer, (110, gy - 14 + int(math.sin(self.t * 0.1) * 2)))
        s.blit(self.art.beer, (126, gy - 16 + int(math.sin(self.t * 0.1 + 1) * 2)))
        panel = pygame.Surface((W - 40, 177), pygame.SRCALPHA)
        panel.fill((10, 10, 20, 150))
        s.blit(panel, (20, 4))
        self.text(s, "MULET À VÉLO", self.font_b, W // 2, 22, (255, 210, 60), center=True)
        if self.menu != "levels":  # la liste des niveaux prend toute la place
            self.text(s, "Les aventures d'un moustachu à Charleroi", self.font_s, W // 2, 41, (230, 230, 240), center=True)
        if self.menu != "levels":
            self.draw_modes(s)
            return
        page, pages = self.menu_i // (2 * MENU_ROWS), (len(LEVEL_MENU) - 1) // (2 * MENU_ROWS) + 1
        for i, label in enumerate(LEVEL_MENU):
            if i // (2 * MENU_ROWS) != page:
                continue
            x, y = 36 + (i // MENU_ROWS % 2) * 170, 40 + (i % MENU_ROWS) * 9.0
            sel = i == self.menu_i
            if sel:
                pygame.draw.rect(s, (200, 40, 45), (x - 8, int(y) - 1, 166, 12), border_radius=3)
            self.text(s, label, self.font_s, x, int(y), (255, 235, 130) if sel else (210, 220, 230))
        keys = "Flèches : choisir    Page %d / %d %s    M : son" % (page + 1, pages, "(suite : flèche droite)" if page == 0 else "(retour : flèche gauche)")
        self.text(s, keys, self.font_s, W // 2, 173, (170, 180, 195), center=True)
        if (self.t // 30) % 2:
            self.text(s, "ENTRÉE pour jouer", self.font_m, W // 2, 190, (255, 255, 255), center=True)
        if self.vip:  # le tapis rouge
            r = pygame.Rect(W // 2 - 126, 74, 252, 50)
            pygame.draw.rect(s, (120, 14, 30), r, border_radius=8)
            pygame.draw.rect(s, (255, 214, 70) if (self.vip // 8) % 2 else (255, 250, 210), r, 3, border_radius=8)
            self.text(s, "T'ES UN VIP !", self.font_b, W // 2, 100 + int(math.sin(self.vip * 0.3) * 2), (255, 226, 90), center=True)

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
        return self.kind in ("race", "ride", "police", "anthem", "deco") and self.state == "play" or self.asking()

    def asking(self):
        """On tape le mot de passe de l'accueil."""
        return self.state == "title" and self.menu == "pass"

    def writing(self):
        """Niveau 17 : on ecrit un vrai texte, toutes les touches comptent (P et M compris)."""
        return self.kind == "police" and self.state == "play" and not self.paused or self.asking()

    # ---------------------------------------------------- boucle principale
    def read_input(self, events):
        inp = Input()
        keys = pygame.key.get_pressed()
        typing = self.typing_active()
        inp.left = keys[pygame.K_LEFT] or (not typing and (keys[pygame.K_q] or keys[pygame.K_a]))
        inp.right = keys[pygame.K_RIGHT] or (not typing and keys[pygame.K_d])
        inp.jump_held = keys[pygame.K_UP] or keys[pygame.K_SPACE] or (not typing and (keys[pygame.K_z] or keys[pygame.K_w]))
        inp.up = keys[pygame.K_UP] or (not typing and (keys[pygame.K_z] or keys[pygame.K_w]))
        inp.down = keys[pygame.K_DOWN] or (not typing and keys[pygame.K_s])
        inp.space = keys[pygame.K_SPACE]
        if self.joy:
            ax = self.joy.get_axis(0) if self.joy.get_numaxes() else 0
            hat = self.joy.get_hat(0) if self.joy.get_numhats() else (0, 0)
            inp.left = inp.left or ax < -0.4 or hat[0] < 0
            inp.right = inp.right or ax > 0.4 or hat[0] > 0
            ay = self.joy.get_axis(1) if self.joy.get_numaxes() > 1 else 0
            inp.up = inp.up or ay < -0.4 or hat[1] > 0
            inp.down = inp.down or ay > 0.4 or hat[1] < 0
            inp.jump_held = inp.jump_held or (self.joy.get_numbuttons() > 0 and self.joy.get_button(0))
            inp.space = inp.space or (self.joy.get_numbuttons() > 0 and self.joy.get_button(0))
        ww, wh = self.window.get_size()
        sc = min(ww / W, wh / H)
        mx, my = pygame.mouse.get_pos()
        inp.mouse = ((mx - (ww - W * sc) / 2) / sc, (my - (wh - H * sc) / 2) / sc)
        writing = self.writing()
        composed = writing and any(ev.type == pygame.TEXTINPUT for ev in events)
        self.composed = getattr(self, "composed", False) or composed
        if writing:  # la touche « effacer » maintenue
            held = [c for k, c in ((pygame.K_BACKSPACE, "\b"), (pygame.K_LEFT, "\x01"), (pygame.K_RIGHT, "\x02")) if keys[k]]
            self.back_t = getattr(self, "back_t", 0) + 1 if held else 0
            if self.back_t > 24 and self.back_t % 3 == 0:
                inp.text += held
        for ev in events:
            if ev.type == pygame.TEXTINPUT and writing:
                inp.text += list(ev.text)
            elif ev.type == pygame.KEYDOWN:
                if writing:
                    moves = {pygame.K_BACKSPACE: "\b", pygame.K_LEFT: "\x01", pygame.K_RIGHT: "\x02", pygame.K_UP: "\x03",
                             pygame.K_DOWN: "\x04", pygame.K_HOME: "\x05", pygame.K_END: "\x06", pygame.K_DELETE: "\x7f"}
                    if ev.key in moves:
                        inp.text.append(moves[ev.key])
                    elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        inp.start_pressed = True
                    elif not self.composed and ev.unicode and ev.unicode.isprintable():
                        inp.text.append(ev.unicode)
                    continue
                if typing:
                    if ev.key == pygame.K_UP:
                        inp.up_pressed = True
                    if ev.key == pygame.K_DOWN:
                        inp.down_pressed = True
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
                if ev.key in (pygame.K_c, pygame.K_v):
                    inp.bike_pressed = True
                if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    inp.start_pressed = True
            elif ev.type == pygame.JOYBUTTONDOWN:
                if ev.button == 0:
                    inp.jump_pressed = True
                    inp.space_pressed = True
                    inp.start_pressed = self.state in ("intro", "clear", "transition", "win", "gameover")
                elif ev.button in (1, 2):
                    inp.attack_pressed = True
                elif ev.button == 3:
                    inp.bike_pressed = True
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
        self.realtime = True  # la chanson du niveau 21 suit la vraie horloge
        while running:
            events = pygame.event.get()
            for ev in events:
                if ev.type == pygame.QUIT:
                    running = False
                elif ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_ESCAPE:
                        if self.state == "title":
                            running = self.back_title() or WEB  # dans le navigateur, on ne quitte pas
                        else:
                            self.leave_stage()
                            self.state = "title"
                            self.audio.choose("music")
                            self.paused = False
                            self.t = 0
                    elif ev.key == pygame.K_F11 and not WEB:
                        self.toggle_fullscreen()
                    elif ev.key == pygame.K_p and self.state == "play" and not self.writing():
                        self.paused = not self.paused  # P met en pause partout, meme pendant la course
                        if self.stage is not None and hasattr(self.stage, "pause"):
                            self.stage.pause(self.paused)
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
def bot_bar(st, inp, f):
    """Lance ses billes, puis se bat : avance, frappe, recule un peu."""
    if st.phase == "bingo":
        inp.space_pressed = st.t % 90 == 1 and not st.charging
        inp.jump_held = st.power < 0.7
    elif st.phase == "talk":
        inp.space_pressed = f % 40 == 0
    elif st.phase == "fight":
        a, b = st.a, st.b
        d = abs(a["x"] - b["x"])
        if f % 3 == 0 and a["k"] == 0:
            inp.space_pressed = f % 30 == 0
        if b["pose"] in ("punch", "kick") and b["k"] < 0.4 and d < 50 and f % 3:
            inp.down = True
        elif d > 40:
            inp.right, inp.left = a["x"] < b["x"], a["x"] > b["x"]
        elif a["bike"] == 0:
            inp.bike_pressed = True
        elif f % 14 == 0:
            inp.space_pressed = f % 28 == 0
            inp.attack_pressed = not inp.space_pressed
    elif st.phase == "dizzy" and st.pt > 90:
        inp.space_pressed = f % 10 == 0


def bot_path(st, inp, f):
    """Tourne une a une les rues de la solution."""
    if st.win or f % 4:
        return
    path = st.solution
    for i, (x, y) in enumerate(path):
        a = path[i - 1] if i else (-1, y)
        b = path[i + 1] if i + 1 < len(path) else (P_COLS, y)
        need = {DIRS4.index((a[0] - x, a[1] - y)), DIRS4.index((b[0] - x, b[1] - y))}
        if st.exits(x, y) != need:
            if st.cur == [x, y]:
                inp.space_pressed = True
            elif st.cur[0] != x:
                inp.right_pressed = True
            else:
                inp.down_pressed = True
            return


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
        zg = st.LENGTH - st.dist
        if zg < 420:  # le gardien : on l'attire d'un cote, puis on change de voie
            want = 0 if zg > 200 else 1 if st.kx > 0.6 else 2
            if zg <= 200 and abs(want - st.kx) < 0.7:
                want = max((0, 1, 2), key=lambda L: abs(L - st.kx) - 0.1 * abs(L - st.lane))
            inp.left_pressed, inp.right_pressed = want < st.lane, want > st.lane
            return inp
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
    elif g.kind == "bar":
        bot_bar(g.stage, inp, f)
    elif g.kind == "path":
        bot_path(g.stage, inp, f)
    elif g.kind in ("arcade", "quiz", "fish", "market", "house", "party", "police", "ride", "futsal", "deco", "anthem", "cans", "palace", "concert", "sewer", "trash", "snow", "slide", "central", "coal", "aulne", "golf", "e42", "wake"):
        g.stage.bot(inp)
    elif g.kind in ("drive", "road2"):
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
    """--selftest : tout. --part=1, 2, 4, 5, 6, 7 ou 8 : une partie des niveaux ; 3 : les tests precis (en parallele, c'est plus rapide)."""
    part = next((int(a[7:]) for a in sys.argv if a.startswith("--part=")), 0)
    if part != 3:
        selftest_play(part)
    if part in (0, 3):
        selftest_checks()
    print("AUTO-TEST OK", "(partie %d)" % part if part else "")


def selftest_play(part):
    """Le robot joue tous les niveaux a la suite."""
    first, last = {1: (0, 12), 2: (12, 14), 4: (14, 19), 6: (19, 24), 5: (24, 28), 7: (28, 32), 8: (32, 99)}.get(part, (0, 99))
    random.seed(1)
    g = Game()
    out_dir = os.path.dirname(os.path.abspath(__file__))

    def shot(name):
        pygame.image.save(pygame.transform.scale(g.canvas, (W * 3, H * 3)), os.path.join(out_dir, "_shot_%d_%s.png" % (os.getpid(), name)))

    assert g.state == "splash", g.state
    for _ in range(120):
        g.update(Input())
        g.draw()
    g.present()
    pygame.image.save(g.window, os.path.join(out_dir, "_shot_splash_%d.png" % os.getpid()))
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
    if first:
        g.load_level(first)
    visited = set()
    saved = set()
    max_x = 0
    for f in range(200000):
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
            elif (g.kind in ("binche", "derby", "drive") or g.kind in NEW_STAGES) and g.stage.t in (400, 900) and (g.kind, g.stage.t) not in saved:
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
        if g.level_i == last:
            print("partie %d terminee" % part, sorted(visited))
            return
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


def selftest_checks():
    random.seed(1)
    g = Game()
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
    g.load_level(LEVEL_KINDS.index("binche"))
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
    for key, expect in (("down_pressed", 1), ("right_pressed", MENU_ROWS), ("up_pressed", len(LEVEL_KINDS) - 1)):
        g.state, g.menu, g.menu_i = "title", "levels", 0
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
    # le bar : a la 2e bille Dede arrive, bouscule tout, puis chaque replique attend ENTREE
    for seed in range(6):
        random.seed(seed)
        g.load_level(LEVEL_KINDS.index("bar"))
        g.state = "play"
        st = g.stage
        for f in range(4000):
            inp = Input()
            if st.phase == "bingo":
                bot_bar(st, inp, f)
            g.update(inp)
            g.draw() if f % 9 == 0 else None
            if st.tilt:
                assert st.shots >= 2, "Dede arrive trop tot"
            if st.phase == "talk":
                break
        for _ in range(400):
            g.update(Input())
        assert st.phase == "talk" and st.talk == 0, (seed, st.phase, st.talk)
        for _ in range(len(st.TALK)):
            for _ in range(20):
                g.update(Input())
            inp = Input()
            inp.start_pressed = True
            g.update(inp)
        assert st.phase == "ready", st.phase
    # le marche : le numero affiche sur l'etiquette est la touche a taper
    g.load_level(LEVEL_KINDS.index("market"))
    g.state = "play"
    for k in range(4):
        st = g.stage
        st.phase, st.wait, st.client = "price", 500, {"x": 240.0, "to": 240, "fish": k, "look": 0}
        inp = Input()
        inp.digit = k + 1
        g.update(inp)
        assert st.phase == "bye" and st.hearts == 3, k
    # le marche : tout se joue au clavier, avec ESPACE ou ENTREE et les fleches
    g.load_level(LEVEL_KINDS.index("market"))
    g.state = "play"
    mk = g.stage

    def press(*names):
        inp = Input()
        for n in names:
            setattr(inp, n, True)
        g.update(inp)
    for key in ("space_pressed", "start_pressed", "space_pressed"):
        assert mk.phase == "cry"
        press(key)
        for _ in range(400):
            press()
            if mk.hero_t == 0:
                break
    while mk.phase == "come":
        press()
    mk.client["fish"] = 1
    press("right_pressed")
    assert mk.pick == 1 and mk.phase == "price"
    press("start_pressed")
    assert mk.phase == "bye" and mk.hearts == 3, mk.phase
    while mk.hero_t:
        press()
    press("space_pressed")
    assert mk.sold == 1 and mk.euros == 5, (mk.sold, mk.euros)
    while mk.phase != "cry":
        press()
    for _ in range(1500):
        press(*(["space_pressed"] if mk.phase == "cry" and not mk.hero_t else []))
        if mk.phase == "price":
            break
    mk.client["fish"] = 3
    press("left_pressed")
    assert mk.pick == 0
    press("space_pressed")
    assert mk.hearts == 2, "mauvais prix : un coeur en moins"
    # CVV 6 : le klaxon fait courir les passants, loin de la voiture et sans quitter le trottoir
    g.load_level(LEVEL_KINDS.index("arcade"))
    cg = CityGame(g.stage)
    for f in range(30):
        cg.update(Input())
    inp = Input()
    inp.attack_pressed = True
    cg.update(inp)
    runners = [(p, math.hypot(p["x"] - cg.car["x"], p["y"] - cg.car["y"])) for p in cg.peds if p.get("run")]
    assert runners, "personne n'a peur du klaxon"
    for f in range(100):
        cg.update(Input())
    far = [math.hypot(p["x"] - cg.car["x"], p["y"] - cg.car["y"]) - d for p, d in runners]
    assert sum(far) / len(far) > 40 and all(cg.ground(p["x"], p["y"]) == 200 for p, _d in runners), far
    assert not g.audio.ok or all("voix_" + n in g.audio.sounds for n in ("cri", "prix3", "prix5", "prix6", "prix9", "merci", "vip")), "voix absentes"
    # CVV 6 : cambrioler un magasin attire la police, repeindre la voiture l'efface
    g.load_level(LEVEL_KINDS.index("arcade"))
    city = CityGame(g.stage)
    sx, sy = cw(CITY_SPOTS["shops"][0])
    city.foot = {"x": sx, "y": sy, "a": 0.0, "walk": 0}
    for _ in range(90):
        city.update(Input())
    assert city.carry == 6 and city.stars == 2, (city.carry, city.stars)
    city.foot = None
    city.car["x"], city.car["y"] = cw(CITY_SPOTS["garages"][0])
    city.update(Input())
    assert city.stars == 0 and city.car["kind"] == "maillot2", city.car
    # tous les lieux de la ville sont accessibles depuis la friterie
    reach = city.make_flow(*cw(CITY_SPOTS["friterie"]), limit=10 ** 6, wide=11)
    for p in CITY_SPOTS["shops"] + CITY_SPOTS["garages"] + [a[1] for a in CITY_SPOTS["addr"]]:
        x, y = cw(p)
        assert min(math.hypot(c[0] * 16 + 8 - x, c[1] * 16 + 8 - y) for c in reach) < 18, p
    # la pause : le jeu s'arrete, puis reprend
    for lvl in (0, 2, 5, 8, 9, 11, 14, 15, 16, 17, 18, 19):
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
    # la cremaillere : la biere entre, l'eau ressort ; se tromper coute un coeur
    g.load_level(LEVEL_KINDS.index("party"))
    st = g.stage
    g.state = "play"
    for k in range(6):
        while st.wait < 5:
            g.update(Input())
        beer, n, h = GUEST_ITEMS[st.queue[0]["kind"]], st.inside, st.hearts
        inp = Input()
        good = k < 4
        inp.start_pressed = beer == good
        inp.space_pressed = not inp.start_pressed
        g.update(inp)
        assert st.hearts == h - (not good) and (not good or st.inside == n + beer), (k, st.hearts)
    # le poste : le correcteur voit les fautes et laisse passer le francais correct
    dico = Dico()
    assert dico.pages, "dictionnaire absent"
    for txt in ("Bonsoir monsieur l'agent. J'ai invité mes amis chez moi pour la crémaillère et on a dansé jusqu'à minuit.",
                "Je suis désolé, je ne savais pas qu'il était si tard, parce que ma montre est cassée.",
                "C'est la faute de Kiki : il a monté le son ! Les voisins dormaient, mais nous étions trop contents.",
                "On fêtait l'anniversaire de ma belle-mère. Elle est sourde, c'est pour ça que la musique était forte.",
                "Aujourd'hui j'ai été réveillé par la police. Qu'est-ce que j'ai fait ? Rien du tout, je vous le promets !"):
        assert not dico.check(txt), (txt, [(txt[a:b], c) for a, b, c in dico.check(txt)])
    for txt, want in (("Jai fait la fete.", ["J'ai", "fête"]), ("On a danser et chanté.", ["dansé"]), ("Les voisin sont faché.", ["voisins"]),
                      ("Il a dit que la musique été forte, desolé.", ["désolé"]), ("sa fait du bruit", ["Ça", "un point à la fin"]), ("la fête était belle.", ["une majuscule au début"]), ("Le volume été cassé.", ["était"]),
                      ("Il et tard et je veux dormir.", ["est"]), ("C'est a cause de la biere.", ["à", "bière"])):
        got = [c for _a, _b, c in dico.check(txt)]
        assert all(w in got for w in want), (txt, got)
    g.load_level(LEVEL_KINDS.index("police"))
    st = g.stage
    scores = {}
    for txt in ("blabla blabla blabla", "azerty qsdf wxcv poiu mlkj", "Bonjour.", "Il fait beau dans la forêt et les oiseaux chantent très bien ce matin.",
                "jai fai la fete avec mes ami et la musike etai tro forte parce que le bouton etai casé desolé", PoliceStage.BOT,
                "On a fait une fête pour ma nouvelle maison. Je pensais que les voisins étaient en vacances. Pardon !"):
        st.text = txt
        st.judge()
        scores[txt[:20]] = st.score
    print("excuses :", scores)
    v = list(scores.values())
    assert max(v[:5]) < PoliceStage.PASS <= min(v[5:]), scores
    # la descente : taper FOOT accelere, se tromper ralentit
    g.load_level(LEVEL_KINDS.index("ride"))
    g.state = "play"
    for f in range(110):  # avant le premier obstacle
        inp = Input()
        if f % 9 == 0:
            inp.typed.append("foot"[g.stage.idx])
        g.update(inp)
    fast = g.stage.speed
    assert fast > 4 and g.stage.words >= 3 and g.stage.hearts == 3, (fast, g.stage.words)
    # le stade : foncer sur le gardien coute un coeur et repousse, le contourner marque
    for lane, scored in ((1, False), (0, True)):
        g.load_level(1)
        g.state = "play"
        st = g.stage
        st.next_row, st.dist, st.kx = 1e9, st.LENGTH - 90.0, 1.0
        st.lane, st.lx = lane, float(lane)
        for _ in range(20):
            g.update(Input())
        assert bool(st.goal) == scored and st.hearts == (3 if scored else 2) and bool(st.back) != scored, (lane, st.goal, st.hearts)
    # le hockey : la raquette suit la souris, mais reste dans son camp
    hk = HockeyGame(ArcadeStage(g))
    for k in range(40):
        inp = Input()
        inp.mouse = (300.0, 60.0 + (k < 2) * 5)
        hk.update(inp)
    assert abs(hk.me[0] - (CX - 16)) < 1 and abs(hk.me[1] - 60) < 1, hk.me
    # CVV 6 : une voiture de police percutee recule peu et nous ralentit
    cg = CityGame(ArcadeStage(g))
    cg.car["v"] = 3.0
    cop = {"x": cg.car["x"] + math.cos(cg.car["a"]) * 15, "y": cg.car["y"] + math.sin(cg.car["a"]) * 15, "a": 0.0, "v": 0.0}
    cg.ram_cop(cop)
    assert 2 < cg.car["v"] < 2.5 and 40 < cop["hit"] < 90, (cg.car["v"], cop)  # ni trop dure, ni trop facile
    # la peche : le poisson remonte finit dans le panier, puis au niveau suivant
    g.load_level(LEVEL_KINDS.index("fish"))
    g.state = "play"
    st = g.stage
    st.catch, st.phase, st.hy, st.hx, st.kg = {"kind": "carpe"}, "reel", -18.0, 90.0, 9.0
    for _ in range(90):
        g.update(Input())
    assert st.inbox == ["carpe"] and g.fish_basket == ["carpe"] and st.end, (st.inbox, st.end)
    # le mini-foot : tacler le gardien = un joueur de moins jusqu'a la fin, meme apres un engagement
    g.load_level(LEVEL_KINDS.index("futsal"))
    g.state = "play"
    st = g.stage
    st.count = 0
    for n in range(4):
        st.count = st.goal_t = 0
        kp = st.players[5]
        st.owner, st.target, kp["cool"] = kp, None, 0
        st.hold = 0
        st.b.update(x=kp["x"], y=kp["y"], vx=0.0, vy=0.0)
        q = st.me = st.mates(0)[-1]
        q.update(x=kp["x"] - 22, y=kp["y"], stun=0, slide=0)
        inp = Input()
        inp.attack_pressed = True
        g.update(inp)
        for _ in range(12):
            g.update(Input())
        assert st.reds == n + 1 and st.red is q, (n, st.reds)
        for _ in range(175):
            g.update(Input())
            g.draw()
        assert q["out"] and len(st.mates(0)) == 4 - n, n
        if n < 3:
            st.kickoff(0)
            assert len(st.mates(0)) == 4 - n and st.me in st.mates(0)
    assert st.end and st.score[1] > st.score[0], st.score
    # le mini-foot : la passe change de joueur, un ballon au fond compte
    g.load_level(LEVEL_KINDS.index("futsal"))
    g.state = "play"
    st = g.stage
    for _ in range(82):
        g.update(Input())
    first = st.me
    assert st.owner is first
    inp = Input()
    inp.space_pressed = True
    g.update(inp)
    assert st.me is not first and st.owner is None
    st.b.update(x=F_LEN - 1.0, y=F_WID / 2.0 + 15, z=0.0, vx=6.0, vy=0.0, vz=0.0)
    st.players[5]["y"] = 5.0
    g.update(Input())
    assert st.score == [1, 0] and st.goal_t, st.score
    # niveau 21 : les lettres au bon moment, les fautes, l'echec et la pause
    g.load_level(LEVEL_KINDS.index("anthem"))
    g.state = "play"
    st = g.stage
    assert len(st.notes) == 39 and all(n["k"] in "abcdefghijklmnoqrstuvwxyz" for n in st.notes), len(st.notes)
    assert all(b["t"] - a["t"] > 0.55 for a, b in zip(st.notes, st.notes[1:])), "deux lettres trop proches"
    st.pos = st.notes[0]["t"] - 0.05
    inp = Input()
    inp.typed = ["B"]
    g.update(inp)
    assert st.good == 1 and st.bad == 0
    st.pos = st.notes[1]["t"] - 0.9
    st.pos = max(st.pos, st.notes[0]["t"])
    inp.typed = ["m"]
    g.update(inp)
    assert st.bad == 1 and st.good == 1, "trop tot"
    inp.typed = ["z"]
    st.pos = st.notes[1]["t"]
    g.update(inp)
    assert st.bad == 2, "fausse lettre"
    lives = g.lives = 5
    for _ in range(9000):
        g.update(Input())
        if g.lives != lives:
            break
    assert g.lives == lives - 1, "dix fautes : on perd"
    # niveau 21 : chaque discours reste affiche tant qu'on n'a pas appuye sur ENTREE
    g.load_level(LEVEL_KINDS.index("anthem"))
    g.state = "play"
    st = g.stage
    st.end = 1
    for hold in st.HOLDS:
        for _ in range(700):
            g.update(Input())
        assert st.end == hold and g.state == "play", (st.end, hold)
        inp = Input()
        inp.start_pressed = True
        g.update(inp)
    assert g.state == "clear", g.state
    # niveau 22 : une Cara change l'adversaire en coequipier, le velo l'assomme, le soda blesse
    g.load_level(LEVEL_KINDS.index("cans"))
    g.state = "play"
    st = g.stage
    for _ in range(600):
        g.update(Input())
    assert st.talk == 0, "la dispute attend ENTREE"
    st.talk, st.wave, st.queue, st.wait = 9, 0, ["lance"], 99999
    st.spawn("lance", st.x + 80)
    st.foes[0]["cool"] = 9999
    st.foes[0]["stop"] = 999
    inp = Input()
    inp.space_pressed = True
    g.update(inp)
    assert st.ammo == st.AMMO - 1
    for _ in range(40):
        g.update(Input())
    assert st.turned == 1 and not st.foes and len(st.mates) == 1, (st.turned, st.foes)
    st.spawn("lance", st.x + 26)
    st.foes[0]["stop"] = 999
    inp = Input()
    inp.attack_pressed = True
    g.update(inp)
    for _ in range(20):
        g.update(Input())
    assert st.foes[0]["stun"] and st.hearts == 3
    st.foes = []
    st.mates[0]["cool"] = 0  # le coequipier attaque les autres
    st.mates[0]["joy"] = 0
    st.spawn("lance", st.mates[0]["x"] + 90)
    st.foes[0]["cool"], st.foes[0]["stop"] = 9999, 999
    for _ in range(60):
        g.update(Input())
    assert any(c["mine"] for c in st.cans) or st.turned == 2, "le coequipier ne lance rien"
    st.foes, st.mates, st.cans = [], [], []
    for duck in (True, False):  # se baisser evite une canette haute
        st.cans = [{"x": st.x + 30, "y": K_GROUND - 37.0, "vx": -3.0, "vy": -0.4, "mine": False}]
        inp = Input()
        inp.down = duck
        for _ in range(14):
            g.update(inp)
        assert st.hearts == (3 if duck else 2), (duck, st.hearts)
    st.spawn("skate", 13)
    g.update(Input())
    assert st.town == 4, "il est entre en ville"

    # la musique : des mesures justes, une boucle sans claquement, un niveau raisonnable
    for bar, names in CHARLEROI_COUPLET + CHARLEROI_REFRAIN:
        assert sum(d for _, d in bar) == 6 and len(names.split()) == 2, bar
    tune = gen_music()
    assert 40 < len(tune) / RATE < 60 and max(abs(v) for v in tune) < 1.0, (len(tune) / RATE, max(abs(v) for v in tune))
    assert abs(tune[0]) < 0.05 and abs(tune[-1]) < 0.05, "la boucle claque"
    # niveau 23 : les phrases attendent ENTREE, les lignes se tracent, se rembobinent et se payent
    for rows in PAL_MAPS:
        assert len(rows["rows"]) == PAL_H and all(len(r) == PAL_W for r in rows["rows"]), rows["title"]
    g.load_level(LEVEL_KINDS.index("palace"))
    g.state = "play"
    st = g.stage
    for _ in range(500):
        g.update(Input())
    assert st.phase == "intro" and st.talk == 0, "le roi attend ENTREE"

    def press(key, n=1):
        for _ in range(n):
            inp = Input()
            setattr(inp, key, True)
            g.update(inp)
    for level in range(3):
        st.level = level
        st.setup()
        for c in st.towns:
            assert len(st.plan(c)) > 1, (level, c, "ville impossible a relier")
        for c in st.beers:
            assert st.cost(c) is not None and c not in st.towns, (level, c)
    st.level = 0
    st.setup()
    st.phase = "trace"
    full = st.stock
    press("down_pressed")
    press("left_pressed", 2)
    assert st.line == [(10, 6), (10, 7), (9, 7), (8, 7)] and st.rest() == full - 3, st.line
    press("up_pressed")  # la terre : un bateau ne passe pas
    assert len(st.line) == 4
    press("right_pressed")
    assert len(st.line) == 3 and st.rest() == full - 2, "revenir sur ses pas rend la bouee"
    press("space_pressed")
    assert st.line == [(10, 6)] and st.rest() == full
    press("attack_pressed")
    assert st.src == (1, 8), "X change de ville"
    while (1, 8) not in st.net():
        way = st.plan(st.line[-1])
        st.move(way[1][0] - way[0][0], way[1][1] - way[0][1])
    assert st.stock < full and len(st.lines) == 1
    press("space_pressed")
    assert st.stock == full and not st.lines and st.src == (1, 8), "on peut reprendre la derniere ligne"
    st.stock = 1
    press("left_pressed")
    press("up_pressed")
    assert len(st.line) == 2, "plus de bouees"
    st.left = 1
    for _ in range(3):
        g.update(Input())
    assert st.over, "le roi s'impatiente"
    # niveau 24 : le concert, ses notes, les fautes, la guitare qui se tait, la fin
    g.load_level(LEVEL_KINDS.index("concert"))
    g.state = "play"
    st = g.stage
    for _ in range(400):
        g.update(Input())
    assert st.phase == "intro" and st.talk == 0, "le roi attend ENTREE"
    for _ in st.INTRO:
        for _ in range(20):
            g.update(Input())
        press("start_pressed")
    assert st.phase == "play"
    assert all(b["t"] - a["t"] > 0.4 for a, b in zip(st.notes, st.notes[1:])), "deux notes trop proches"
    assert {n["k"] for n in st.notes} == {0, 1, 2, 3} and st.notes[-1]["t"] < 54
    assert abs(st.depth(st.LEAD)) < 0.01 and abs(st.depth(0) - 1) < 0.01, (st.depth(st.LEAD), st.depth(0))

    def key(k):
        inp = Input()
        inp.digit, inp.space_pressed = k, k == 0
        g.update(inp)
    n = st.notes[0]
    st.pos = 2.0
    key(n["k"])
    assert st.good == 0 and st.bad == 0, "loin des notes, rien ne se passe"
    st.pos = n["t"] - 0.05
    key(n["k"])
    assert st.good == 1 and n["st"] == 1 and st.loud
    n = st.notes[1]
    st.pos = n["t"] - 0.05
    key(n["k"] % 3 + 1)
    assert st.bad == 1 and n["st"] == 0 and not st.loud, "fausse note : la guitare se tait"
    key(n["k"])
    assert st.good == 2 and st.loud, "on peut encore se rattraper"
    lives = g.lives = 5
    for _ in range(3000):
        g.update(Input())
        if g.lives != lives:
            break
    assert g.lives == lives - 1, "sans jouer, le public s'en va"
    g.load_level(LEVEL_KINDS.index("concert"))
    g.state = "play"
    st = g.stage
    for f in range(5000):
        g.update(bot_input(g, f))
        if g.state == "clear":
            break
    assert g.state == "clear" and st.good == len(st.notes) and st.bad == 0, (g.state, st.good, st.bad)
    # niveau 20 : le bourgmestre attend ENTREE, les fanions, les pigeons, les deux facons de perdre
    g.load_level(LEVEL_KINDS.index("deco"))
    g.state = "play"
    st = g.stage
    for _ in range(300):
        g.update(Input())
    assert st.phase == "intro" and st.talk == 0 and st.total > 25, st.total
    st.phase = "route"

    def tap(c):
        inp = Input()
        inp.typed = [c]
        g.update(inp)
        for _ in range(20):
            g.update(Input())
    i, side = next(k for k, h in sorted(st.houses.items()) if h["want"])
    st.z = i * st.SLOT + 0.6 - st.AIM
    tap("a" if side < 0 else "z")
    assert st.done == 1 and st.houses[(i, side)]["on"], "la maison est decoree"
    st.z = i * st.SLOT + 0.6 - st.AIM
    tap("a" if side < 0 else "z")
    assert st.done == 1 and st.waste == 1, "une seule fois"
    b = st.birds[0]
    st.z = b["z"] - 8
    press("space_pressed")
    assert b["fly"] and st.hearts == 3, "le klaxon chasse les pigeons"
    b = st.birds[1]
    st.z = b["z"] - st.CAR - 0.3
    for _ in range(10):
        g.update(Input())
    assert st.hearts == 2, "sans klaxon, ils salissent tout"
    st.birds, st.z = [], (st.N - 1.1) * st.SLOT
    lives = g.lives = 5
    for _ in range(400):
        g.update(Input())
        if g.lives != lives:
            break
    assert g.lives == lives - 1, "pas assez de maisons : on recommence"
    # niveau 22 : l'accent des visiteurs
    for lines, foreign in CansStage.TALK:
        assert not foreign or not any(c in "rR" for ln in lines for c in ln), lines
    # niveau 11 bis : dix questions, trois faciles pour commencer, sept bonnes reponses au moins
    for q, good, bad, note in QUIZ_EASY + QUIZ_HARD:
        assert len({good, *bad}) == 3 and len(g.stage.__class__.__name__) and note, q
    for kind_ok in (True, False):
        g.load_level(LEVEL_KINDS.index("quiz"))
        g.state = "play"
        st = g.stage
        for _ in range(100):
            g.update(Input())
        assert st.phase == "intro" and st.talk == 0, "le supporter attend ENTREE"
        easy = {q[0] for q in QUIZ_EASY}
        assert [q["q"] in easy for q in st.quiz] == [True] * 3 + [False] * 7 and len({q["q"] for q in st.quiz}) == 10
        for q in st.quiz:
            assert len(st.wrap(g.font_m, q["q"], W - 60)) <= 2, q["q"]
            assert all(g.font_m.size(a)[0] < W - 184 for a in q["a"]), q["a"]
        st.phase = "quiz"
        lives = g.lives = 5
        for i in range(10):  # trois erreurs passent, quatre non
            wrong = i < (3 if kind_ok else 4)
            inp = Input()
            inp.digit = (st.quiz[i]["ok"] + int(wrong)) % 3 + 1
            g.update(inp)
            for _ in range(30):
                g.update(Input())
            assert st.pick is not None and st.i == i, "la reponse reste affichee"
            press("start_pressed")
            if st.over:
                break
        if kind_ok:
            assert st.phase == "fin" and st.good == 7, (st.phase, st.good)
        else:
            assert st.over and i == 3, (st.over, i)
            for _ in range(400):
                g.update(Input())
                if g.lives != lives:
                    break
            assert g.lives == lives - 1
    # l'accueil : la campagne, le mot de passe, le choix des niveaux
    g.state, g.menu, g.mode_i, g.admin = "title", "mode", 0, False
    press("start_pressed")
    assert g.state == "intro" and g.level_i == 0, "la campagne commence au niveau 1"
    g.state = "title"
    press("down_pressed")
    press("start_pressed")
    assert g.menu == "pass" and g.writing() and not g.admin
    for word, ok in (("bière", False), ("jupile", False), ("JUPILERR\b", True)):
        inp = Input()
        inp.text = list(word)
        g.update(inp)
        press("start_pressed")
        assert (g.menu == "levels") == ok, word
    assert g.admin and not g.writing()
    assert g.back_title() and g.menu == "mode" and not g.back_title()
    press("start_pressed")
    assert g.menu == "levels", "une fois ouvert, plus besoin du mot de passe"
    # la musique des niveaux a velo
    for bar, names in VELO_A + VELO_B:
        assert sum(d for _, d in bar) == 8 and len(names.split()) == 2, bar
    tune = gen_velo()
    assert max(abs(v) for v in tune) < 1.0 and abs(tune[0]) < 0.05 and abs(tune[-1]) < 0.05, max(abs(v) for v in tune)
    for kind, song in (("race", "velo"), ("ride", "velo"), ("deco", "music"), ("lanes", "music")):
        g.load_level(LEVEL_KINDS.index(kind))
        assert g.audio.song == song, (kind, g.audio.song)
    # niveau 25 : la rue, la chute, les rapides ; toujours un passage libre
    g.lives = 5
    g.load_level(LEVEL_KINDS.index("sewer"))
    g.state = "play"
    st = g.stage
    solid = [o for o in st.things if o["kind"] not in ("biere", "coeur")]
    for at, free in st.rows:
        assert all(abs(o["x"] - free) > 0.5 for o in solid if abs(o["at"] - at) < 1), at
    assert len(st.rows) > 38 and max(abs(a[1] - b[1]) for a, b in zip(st.rows, st.rows[1:])) < 0.9
    for _ in range(960):
        g.update(Input())
    assert st.phase == "rapide" and st.hearts == 3, (st.phase, st.pt)
    o = solid[0]
    st.s, st.x = o["at"] - 1.05, o["x"]
    g.update(Input())
    assert st.hearts == 2 and st.inv, "une ordure enleve un coeur"
    lives = g.lives
    for q in solid[8:]:  # sans esquiver, on finit assomme
        if st.over:
            break
        st.inv, st.s, st.x = 0, q["at"] - 1.05, q["x"]
        g.update(Input())
    assert st.over and st.hearts == 0
    for _ in range(200):
        g.update(Input())
    assert g.lives == lives - 1
    g.load_level(LEVEL_KINDS.index("sewer"))
    g.state = "play"
    st = g.stage
    st.phase, st.s, st.pt = "rapide", st.LEN - 1, 0
    for _ in range(300):
        g.update(Input())
    assert st.phase == "sortie" and st.talk == 0 and g.state == "play", "le heros attend ENTREE"
    press("start_pressed")
    # niveau 26 : le sac est limite, la decharge paie en bieres, le temps compte
    g.load_level(LEVEL_KINDS.index("trash"))
    g.state = "play"
    st = g.stage
    for _ in range(100):
        g.update(Input())
    assert st.phase == "intro" and st.left == st.TIME
    st.phase, st.next = "play", 10 ** 6
    for n in ("frigo", "sac", "pneu", "canette"):
        st.items.append({"kind": n, "x0": 0, "y0": 0, "x": 200.0, "y": st.y, "tx": 0, "ty": 0, "u": 1.0, "life": 0})
    st.x = 200.0
    g.update(Input())
    assert st.bag == ["frigo", "sac", "canette"] and st.used() == 6 and len(st.items) == 1 and st.full_t, st.bag
    beers = g.beers
    assert st.AREA.left > st.RIVER[0] and st.AREA.right < st.RIVER[1], "la barque reste sur l'eau"
    st.x = 200.0
    inp = Input()
    inp.left = True
    for _ in range(80):
        g.update(inp)
    assert st.kg == 6 and not st.bag and g.beers == beers + 4, (st.kg, g.beers - beers)
    st.items = [{"kind": "sac", "x0": 0, "y0": 0, "x": 190.0, "y": 205.0, "tx": 0, "ty": 0, "u": 1.0, "life": 0}]
    for _ in range(140):
        g.update(Input())
    assert st.lost == 1 and not st.items, "le courant emporte les ordures"
    assert all(st.AREA.collidepoint(st.spot(p["x"])) for p in st.people for _ in range(50)), "tout tombe dans l'eau"
    for kg, ok in ((st.NEED - 1, False), (st.NEED, True)):
        g.load_level(LEVEL_KINDS.index("trash"))
        g.state, g.lives = "play", 5
        st = g.stage
        st.phase, st.kg, st.left, st.pt = "play", kg, 2, 0
        for _ in range(100):
            g.update(Input())
        assert (st.phase == "fin") == ok and bool(st.over) != ok, (kg, st.phase, st.over)
    # le rat et sa biere
    g.load_level(LEVEL_KINDS.index("trash"))
    g.state, g.lives = "play", 5
    st = g.stage
    st.phase, st.rat_next, st.next = "play", 1, 9999
    g.update(Input())
    assert st.rat and st.rat["beer"]
    st.x, st.y, beers = st.rat["x"], st.rat["y"], g.beers
    g.update(Input())
    assert st.gifts == 1 and not st.rat["beer"] and g.beers == beers + 3
    for _ in range(500):
        g.update(Input())
    assert st.rat is None and st.gifts == 1
    # ---- les niveaux racontes : 5 ter, 8 bis, 27 a 32
    def tale(kind, phase=None):
        g.load_level(LEVEL_KINDS.index(kind))
        g.state, g.lives = "play", 5
        if phase:
            g.stage.go(phase)
        return g.stage

    def keys(n=1, **kw):
        for _ in range(n):
            q = Input()
            for a, v in kw.items():
                setattr(q, a, v)
            g.update(q)

    assert len(LEVEL_KINDS) == len(LEVEL_MENU) == 36 and LEVEL_KINDS[5:8] == ["fries", "snow", "binche"] and LEVEL_KINDS[9:12] == ["drive", "slide", "bar"]
    # un robot distrait qui ne fait rien ne gagne jamais, et ENTREE suffit pour tous les dialogues
    for kind, first in (("snow", "neige"), ("slide", "jeu"), ("central", "tri"), ("coal", "mine"), ("aulne", "nage"), ("golf", "jeu"), ("wake", "glisse")):
        st = tale(kind)
        keys(600)
        assert st.phase == st.first or kind == "aulne", (kind, st.phase)
        for _ in range(60):
            keys(1, start_pressed=True)
            keys(20)
            if st.phase == first:
                break
        assert st.phase == first, (kind, st.phase)
    # la neige : pipi a cote = rate, tout couvert = gagne
    st = tale("snow", "neige")
    st.x, st.y, st.tank = 200.0, 150.0, 3
    keys(6, space=True)
    assert st.over and st.score() < st.NEED
    st = tale("snow", "neige")
    st.wet = [True] * len(st.wet)
    keys(1)
    assert st.phase == "fin"
    # le comptoir : la chope sans M coute un coeur, celle avec M se boit, un M rate coute un coeur
    for mine, grab, hearts, drunk in ((False, True, 2, 0), (True, True, 3, 1), (True, False, 2, 0), (False, False, 3, 0)):
        st = tale("slide", "jeu")
        st.wait = 9999
        st.mugs = [{"x": float(st.HAND), "v": 2.0, "mine": mine, "st": "slide", "n": 0, "to": 276}]
        keys(1, space_pressed=grab)
        keys(60)
        assert (st.hearts, st.drunk) == (hearts, drunk), (mine, grab, st.hearts, st.drunk)
    # la centrale : chaque objet a sa place, une erreur coute un coeur
    assert set(SORT_TO.values()) == set(ARROWS)
    for kind, way in SORT_TO.items():
        for press_way in ARROWS:
            st = tale("central", "tri")
            st.queue[0] = kind
            keys(1, **{press_way + "_pressed": True})
            assert (st.done, st.hearts) == ((1, 3) if press_way == way else (0, 2)), (kind, press_way)
    # la mine : piocher remplit le wagon, le ramener le vide ; 40 morceaux et on file au four
    st = tale("coal", "mine")
    st.x, st.next = float(st.veins[0]["x"]), 9999
    keys(1, space_pressed=True)
    keys(20)
    assert st.load == 1 and st.veins[0]["n"] == 8
    st.load, st.sent, st.x = 10, 30, 114.0
    keys(3, left=True)
    assert st.sent == 40 and st.phase == "four"
    assert sum(v["n"] for v in st.veins) >= st.GOAL, "assez de charbon dans la mine"
    # Aulne : manger une frite, ou se la faire voler
    st = tale("aulne", "nage")
    st.next, st.ducks = 9999, st.ducks[:1]
    fry = {"x0": 0, "tx": st.x, "ty": st.y, "u": 1.0, "a": 0, "mayo": False, "life": 500}
    st.ducks[0].update(x=300.0, y=150.0)
    st.fries = [dict(fry), dict(fry, tx=300.0, ty=150.0)]
    keys(3)
    assert (st.eaten, st.stolen) == (1, 1) and not st.fries
    # le mini-golf : la balle ne sort jamais, le trou l'avale, l'etang la renvoie
    st = tale("golf", "jeu")
    rnd = random.Random(5)
    for no in range(3):
        st.start_hole(no)
        assert st.on_grass(*st.hole["tee"]) and st.on_grass(*st.hole["cup"])
        for _ in range(60):
            ball = dict(st.balls[0])
            a = rnd.uniform(0, 7)
            ball.update(vx=math.cos(a) * st.FORCE, vy=math.sin(a) * st.FORCE, spin=rnd.uniform(-1, 1))
            for _ in range(500):
                r = st.roll(ball)
                assert st.on_grass(ball["x"], ball["y"]), (no, ball)
                if r in ("stop", "trou", "eau"):
                    break
            assert r in ("stop", "trou", "eau"), r
    st.start_hole(2)
    b = st.balls[0]
    b.update(x=150.0, y=187.0)
    st.strike(b, 0.0, 0.25, 0.0)
    keys(80)
    assert (b["x"], b["y"]) == (150.0, 187.0) and b["n"] == 1, "l'etang rend la balle"
    # la E42 : toujours une bande libre, et le temps de changer
    st = tale("e42")
    for a, b in zip(st.things, st.things[1:]):
        assert b["at"] - a["at"] > (38 if a["lane"] != b["lane"] else 30), (a, b)
    keys(3000)
    assert st.over, "sans tourner le volant, on n'arrive pas"
    # le teleski : la bonne suite rapporte, la mauvaise fait tomber
    st = tale("wake", "glisse")
    assert len({r["kind"] for r in st.ramps}) == len(WAKE_RAMPS) and all(a["kind"] != b["kind"] for a, b in zip(st.ramps, st.ramps[1:]))
    for good in (True, False):
        st = tale("wake", "glisse")
        while st.mode != "air":
            keys(1)
        for way in st.keys:
            keys(1, **{(way if good else {"left": "right", "right": "left", "up": "down", "down": "up"}[way]) + "_pressed": True})
            keys(4)
        while st.mode == "air":
            keys(1)
        assert (st.score > 0, st.mode) == ((True, "eau") if good else (False, "chute")), (st.score, st.mode)
    for score, ok in ((st.GOAL - 1, False), (st.GOAL, True)):
        st = tale("wake", "glisse")
        st.score, st.dist = score, st.end
        for r in st.ramps:
            r["used"] = True
        keys(100)
        assert (st.phase == "fin") == ok
    press("start_pressed")
    assert g.state == "win", g.state


if __name__ == "__main__":
    if SELFTEST:
        selftest()
    else:
        asyncio.run(Game().run())
