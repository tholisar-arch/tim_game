# -*- coding: utf-8 -*-
"""Construit la version navigateur (WebAssembly via pygbag) dans web/mulet/build/web."""
import os
import shutil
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


# Le micro du niveau « Le marche » : l'autorisation est demandee des l'ouverture de la page, puis la
# reconnaissance vocale du navigateur (en francais) n'ecoute que pendant ce niveau.
MIC_JS = """
    <script>
    (function () {
        var Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
        var rec = null, wanted = false, queue = [], session = 0, fails = 0;
        var mic = window.muletMic = {
            state: Rec ? "pret" : "clavier",
            take: function () { var out = queue.join("\\n"); queue = []; return out; },
            start: function () {
                wanted = true; fails = 0; queue = [];
                if (Rec && mic.state !== "refuse" && !rec) listen();
            },
            stop: function () {
                wanted = false; queue = [];
                if (rec) { try { rec.abort(); } catch (e) {} }
            }
        };
        function listen() {
            var id = ++session, r = new Rec();
            r.lang = "fr-FR"; r.continuous = true; r.interimResults = true;
            r.onstart = function () { mic.state = "ecoute"; };
            r.onresult = function (ev) {
                fails = 0;
                for (var i = ev.resultIndex; i < ev.results.length; i++)
                    queue.push(id + "-" + i + "\\t" + ev.results[i][0].transcript.replace(/[\\t\\n]/g, " "));
            };
            r.onerror = function (ev) {
                if (ev.error === "not-allowed" || ev.error === "service-not-allowed") mic.state = "refuse";
                else if (ev.error !== "no-speech" && ev.error !== "aborted") fails++;
            };
            r.onend = function () {
                rec = null;
                if (mic.state === "ecoute") mic.state = "pret";
                if (wanted && mic.state !== "refuse" && fails < 6) setTimeout(function () { if (wanted && !rec) listen(); }, 150 + 500 * fails);
            };
            rec = r;
            try { r.start(); } catch (e) { rec = null; }
        }
        if (Rec && navigator.mediaDevices && navigator.mediaDevices.getUserMedia)
            navigator.mediaDevices.getUserMedia({ audio: true }).then(
                function (s) { s.getTracks().forEach(function (t) { t.stop(); }); },
                function (e) { if (e && e.name === "NotAllowedError") mic.state = "refuse"; });
    })();
    </script>
"""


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
    html = html.replace("<body>\n", "<body>\n" + SPLASH_HTML + MIC_JS, 1)
    # 4) retirer le logo HTML quand le jeu tourne (le jeu le fait aussi lui-meme)
    html = html.replace('    platform.window.infobox.style.display = "none"\n',
                        '    platform.window.infobox.style.display = "none"\n'
                        '    platform.window.document.getElementById("splash").style.display = "none"\n', 1)
    for needle in ("ume_block : 0,", "if False:  # demarrage direct", 'id="splash"', "#splash img", "window.muletMic"):
        assert needle in html, "patch index.html rate : " + needle
    open(path, "w", encoding="utf-8").write(html)


if os.path.exists(APP):
    shutil.rmtree(APP)
os.makedirs(APP)
shutil.copy(os.path.join(HERE, "mulet_a_velo.py"), os.path.join(APP, "main.py"))
shutil.copy(os.path.join(HERE, "autocollant.png"), os.path.join(APP, "autocollant.png"))
shutil.copy(os.path.join(HERE, "icone.png"), os.path.join(APP, "icone.png"))
print("Generation des sons...")
mulet_a_velo.export_sounds(os.path.join(APP, "sons"))
print("Construction pygbag...")
subprocess.check_call([sys.executable, "-m", "pygbag", "--build", "--disable-sound-format-error",
                       "--title", "Mulet a Velo", APP])
shutil.copy(os.path.join(HERE, "autocollant.png"), os.path.join(OUT, "autocollant.png"))
shutil.copy(os.path.join(HERE, "icone.png"), os.path.join(OUT, "favicon.png"))  # icone de l'onglet
patch_index(os.path.join(OUT, "index.html"))
print("OK ->", OUT)
