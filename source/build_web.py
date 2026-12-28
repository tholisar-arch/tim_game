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


# Le micro du niveau « Le marche » : l'autorisation est demandee des l'ouverture de la page, puis la
# reconnaissance vocale du navigateur (en francais) n'ecoute que pendant ce niveau.
MIC_JS = r"""
    <script>
    (function () {
        var Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
        var md = navigator.mediaDevices && navigator.mediaDevices.getUserMedia ? navigator.mediaDevices : null;
        var wanted = false, opening = false, stream = null, ctx = null, node = null, timer = 0;
        var rec = null, queue = [], session = 0, fails = 0;
        var floor = 0.01, loud = 0, quiet = 0, OPT = { audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } };
        var mic = window.muletMic = {
            state: md ? "demande" : "absent", level: 0, bursts: 0, words: "", error: "",
            take: function () { var out = queue.join("\n"); queue = []; return out; },
            start: function () { wanted = true; fails = 0; queue = []; mic.level = 0; open(); },
            stop: function () { wanted = false; queue = []; close(); }
        };
        function refused(e) {
            mic.error = (e && e.name) || "erreur";
            mic.state = mic.error === "NotFoundError" ? "absent" : "refuse";
        }
        // 1) le volume : une phrase criee = un "burst". Marche dans tous les navigateurs.
        function open() {
            if (!md || opening) return;
            if (ctx && ctx.state === "suspended") ctx.resume();
            if (stream) { listen(); return; }
            opening = true;
            if (mic.state !== "refuse") mic.state = "demande";
            md.getUserMedia(OPT).then(function (s) {
                opening = false;
                if (!wanted) { s.getTracks().forEach(function (k) { k.stop(); }); return; }
                stream = s;
                ctx = ctx || new (window.AudioContext || window.webkitAudioContext)();
                if (ctx.state === "suspended") ctx.resume();
                node = ctx.createAnalyser();
                node.fftSize = 1024;
                ctx.createMediaStreamSource(s).connect(node);
                floor = 0.01; loud = quiet = 0;
                clearInterval(timer);
                timer = setInterval(measure, 40);
                listen();
            }, function (e) { opening = false; refused(e); });
        }
        function close() {
            clearInterval(timer);
            mic.level = 0;
            if (stream) { stream.getTracks().forEach(function (k) { k.stop(); }); stream = null; }
            if (rec) { try { rec.abort(); } catch (e) {} }
        }
        function measure() {
            if (!ctx || ctx.state !== "running") { mic.state = "demande"; return; }
            mic.state = "ecoute";
            var d = new Float32Array(node.fftSize), sum = 0;
            node.getFloatTimeDomainData(d);
            for (var i = 0; i < d.length; i++) sum += d[i] * d[i];
            var v = Math.sqrt(sum / d.length);
            floor = v < floor ? floor * 0.9 + v * 0.1 : Math.min(0.05, floor * 1.004 + 0.00001);
            mic.level = Math.min(1, v * 6);
            if (v > Math.max(0.009, floor * 2)) { loud += 40; quiet = 0; }
            else {
                quiet += 40;
                if (quiet >= 280) { if (loud >= 320) mic.bursts++; loud = 0; }
            }
            if (loud >= 1700) { mic.bursts++; loud = 0; }
        }
        // 2) les mots, quand le navigateur sait les reconnaitre
        function listen() {
            if (!Rec || rec || fails >= 6) return;
            var id = ++session, r = new Rec();
            r.lang = "fr-FR"; r.continuous = true; r.interimResults = true;
            r.onstart = function () { mic.words = "ecoute"; };
            r.onresult = function (ev) {
                fails = 0;
                mic.words = "ok";
                for (var i = ev.resultIndex; i < ev.results.length; i++)
                    queue.push(id + "-" + i + "\t" + ev.results[i][0].transcript.replace(/[\t\n]/g, " "));
            };
            r.onerror = function (ev) {
                if (ev.error === "no-speech" || ev.error === "aborted") return;
                fails++;
                mic.words = "erreur " + ev.error;
            };
            r.onend = function () {
                rec = null;
                if (wanted) setTimeout(function () { if (wanted && stream) listen(); }, 200 + 600 * fails);
            };
            rec = r;
            try { r.start(); } catch (e) { rec = null; fails++; }
        }
        // un clic ou une touche : certains navigateurs n'ouvrent le micro qu'a ce moment-la
        ["keydown", "pointerdown", "touchend"].forEach(function (n) {
            window.addEventListener(n, function () {
                if (ctx && ctx.state === "suspended") ctx.resume();
                if (wanted && !stream) open();
            }, true);
        });
        // l'autorisation est demandee des l'ouverture de la page
        if (md) md.getUserMedia(OPT).then(function (s) {
            s.getTracks().forEach(function (k) { k.stop(); });
            if (!stream) mic.state = "pret";
        }, refused);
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
for need in ("mots/mots_fr.txt", "voix/cri.wav", "chants/brabanconne.ogg", "autocollant.png"):
    assert any(n.endswith(need) for n in names), "absent du paquet : " + need
print("OK ->", OUT)
