import os, sys, time, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import make_samples
from PIL import ImageGrab
OUT = sys.argv[1]
tmp = tempfile.mkdtemp(); home = os.path.join(tmp, "home"); data = os.path.join(tmp, "data")
os.makedirs(home); os.makedirs(data); os.environ["HOME"] = home
make_samples.build(home)
from docspotlight.app import App
app = App(data)
app.cfg.roots = [home]
def pump(sec):
    t = time.time()
    while time.time() - t < sec:
        app.update(); time.sleep(0.02)
def shot(name):
    pump(0.4); app.update_idletasks()
    x, y, w, h = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(os.path.join(OUT, name))
app.geometry("980x760+0+0")
pump(0.8); shot("1_welcome.png")
pump(16)
for q, name in [("payment before registration", "2_search.png"), ("sub registrar haveli", "3_typo.png"), ("find the letter where the builder refused possession", "4_natural.png"), ("zzzzqq", "5_none.png")]:
    app.var.set(q); pump(1.2); shot(name)
app.destroy()
print("done")
