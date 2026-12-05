# -*- coding: utf-8 -*-
"""Construit la version navigateur (WebAssembly via pygbag) dans web/mulet/build/web."""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "web", "mulet")

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
sys.argv = [sys.argv[0]]
sys.path.insert(0, HERE)
import mulet_a_velo  # noqa: E402

if os.path.exists(APP):
    shutil.rmtree(APP)
os.makedirs(APP)
shutil.copy(os.path.join(HERE, "mulet_a_velo.py"), os.path.join(APP, "main.py"))
shutil.copy(os.path.join(HERE, "autocollant.png"), os.path.join(APP, "autocollant.png"))
print("Generation des sons...")
mulet_a_velo.export_sounds(os.path.join(APP, "sons"))
print("Construction pygbag...")
subprocess.check_call([sys.executable, "-m", "pygbag", "--build", "--disable-sound-format-error", "--title", "Mulet a Velo", APP])
print("OK ->", os.path.join(APP, "build", "web"))

