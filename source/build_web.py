# -*- coding: utf-8 -*-
"""Construit la version navigateur (WebAssembly via pygbag) dans web/mulet/build/web."""
import os
import shutil
import time
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "web", "mulet")
OUT = os.path.join(APP, "build", "web")

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYTHONUTF8"] = "1"
sys.argv = [sys.argv[0]]
sys.path.insert(0, HERE)
import mulet_a_velo  # noqa: E402

# Logo affiche des la premiere seconde, pendant le telechargement du moteur
SPLASH_HTML = """
    <div id="splash">
        <img src="autocollant.png" alt="Mulet x Moustache">
        <p>Vos estoz l'binvenu a Tcharlerw&eacute;</p>
        <small id="splash_msg">Chargement...</small>
    </div>
"""
SPLASH_CSS = """
        body { background-color: #000 !important; }
        /* memes proportions que l'ecran d'ouverture dessine par le jeu (canevas 16:9) */
        #splash {
            --ch: min(100vh, 56.25vw);
            --top: calc((100vh - var(--ch)) / 2);
            position: fixed; inset: 0; z-index: 9999999;
            background: #000; font-family: Arial, Helvetica, sans-serif;
        }
        #splash img {
            position: absolute; left: 50%; transform: translateX(-50%);
            top: calc(var(--top) + 0.05 * var(--ch)); height: calc(0.70 * var(--ch));
        }
        #splash p {
            position: absolute; left: 0; right: 0; margin: 0; text-align: center;
            top: calc(var(--top) + 0.86 * var(--ch)); transform: translateY(-50%);
            color: rgb(255, 214, 70); font-weight: bold; font-size: calc(0.052 * var(--ch));
        }
        #splash small {
            position: absolute; left: 0; right: 0; text-align: center;
            top: calc(var(--top) + 0.94 * var(--ch)); color: #666; font-size: calc(0.025 * var(--ch));
        }
    </style>"""


def patch_index(path):
    html = open(path, encoding="utf-8").read()
    # 1) pas d'attente "Ready to start ! Please click/touch page"
    html = html.replace("ume_block : 1,", "ume_block : 0,")
    html = html.replace('<link rel="icon" type="image/png" href="favicon.png" sizes="16x16">',
                        '<link rel="icon" type="image/png" href="favicon.png">\n'
                        '    <link rel="apple-touch-icon" href="favicon.png">')
    html = html.replace("    if not platform.window.MM.UME:\n", "    if False:  # demarrage direct\n", 1)
    # 2) fond noir au lieu du gris pendant le chargement
    html = html.replace('platform.document.body.style.background = "#7f7f7f"',
                        'platform.document.body.style.background = "#000000"')
    # 3) logo + phrase d'accueil des l'ouverture de la page
    html = html.replace("    </style>", SPLASH_CSS, 1)
    html = html.replace("<body>\n", "<body>\n" + SPLASH_HTML, 1)
    # 4) retirer le logo HTML quand le jeu tourne (le jeu le fait aussi lui-meme)
    html = html.replace('    platform.window.infobox.style.display = "none"\n',
                        '    platform.window.infobox.style.display = "none"\n'
                        '    platform.window.document.getElementById("splash").style.display = "none"\n', 1)
    for needle in ("ume_block : 0,", "if False:  # demarrage direct", 'id="splash"', "#splash img"):
        assert needle in html, "patch index.html rate : " + needle
    open(path, "w", encoding="utf-8").write(html)


if os.path.exists(APP):
    for k in range(20):  # OneDrive garde parfois un dossier ouvert un instant
        for d, _s, _f in os.walk(APP):
            os.chmod(d, 0o777)
        shutil.rmtree(APP, ignore_errors=True)
        if not os.path.exists(APP):
            break
        time.sleep(0.5)
os.makedirs(APP)
shutil.copy(os.path.join(HERE, "mulet_a_velo.py"), os.path.join(APP, "main.py"))
shutil.copy(os.path.join(HERE, "autocollant.png"), os.path.join(APP, "autocollant.png"))
shutil.copy(os.path.join(HERE, "icone.png"), os.path.join(APP, "icone.png"))
print("Generation des sons...")
mulet_a_velo.export_sounds(os.path.join(APP, "sons"))
os.makedirs(os.path.join(APP, "voix"))
for fn in os.listdir(os.path.join(HERE, "voix")):  # copyfile : sans les attributs OneDrive (lecture seule)
    shutil.copyfile(os.path.join(HERE, "voix", fn), os.path.join(APP, "voix", fn))
os.makedirs(os.path.join(APP, "mots"))  # le dictionnaire du niveau 17
for fn in os.listdir(os.path.join(HERE, "mots")):
    shutil.copyfile(os.path.join(HERE, "mots", fn), os.path.join(APP, "mots", fn))
os.makedirs(os.path.join(APP, "chants"))  # la Brabanconne du niveau 20
for fn in os.listdir(os.path.join(HERE, "chants")):
    shutil.copyfile(os.path.join(HERE, "chants", fn), os.path.join(APP, "chants", fn))
print("Construction pygbag...")
subprocess.check_call([sys.executable, "-m", "pygbag", "--build", "--disable-sound-format-error",
                       "--title", "Mulet a Velo", APP])
shutil.copy(os.path.join(HERE, "autocollant.png"), os.path.join(OUT, "autocollant.png"))
shutil.copy(os.path.join(HERE, "icone.png"), os.path.join(OUT, "favicon.png"))  # icone de l'onglet
patch_index(os.path.join(OUT, "index.html"))
import tarfile
with tarfile.open(os.path.join(OUT, "mulet.tar.gz")) as tar:  # rien ne doit manquer dans le paquet
    names = tar.getnames()
for need in ("mots/mots_fr.txt", "voix/cri.wav", "voix/frite_mayo1.wav", "chants/brabanconne.ogg", "chants/friterie.ogg", "chants/rock_groupe.ogg", "chants/rock_guitare.ogg", "chants/sax_lecon.ogg", "chants/sax_lecon_solo.ogg", "chants/sax_temple.ogg", "chants/sax_temple_solo.ogg", "chants/sax_fanfare.ogg", "voix/sax_quete1.wav", "voix/sax_han1.wav", "autocollant.png"):
    assert any(n.endswith(need) for n in names), "absent du paquet : " + need
print("OK ->", OUT)
