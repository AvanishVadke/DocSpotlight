import os, sys, time, random, tempfile, shutil
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from docspotlight.engine import Engine
N = int(sys.argv[1]) if len(sys.argv) > 1 else 30000
tmp = tempfile.mkdtemp(); home = os.path.join(tmp, "home"); data = os.path.join(tmp, "data")
os.makedirs(home); os.makedirs(data); os.environ["HOME"] = home
words = [w.strip() for w in open("/usr/share/dict/words")] if os.path.exists("/usr/share/dict/words") else \
        ["".join(random.choices("abcdefghijklmnopqrstuvwxyz", k=random.randint(3, 10))) for _ in range(20000)]
random.seed(1)
t0 = time.time()
for i in range(N):
    d = os.path.join(home, "Documents", f"folder{i % 200}"); os.makedirs(d, exist_ok=True)
    body = " ".join(random.choices(words, k=300))
    if i == 12345: body += " the secret needle phrase about zebra crossings"
    open(os.path.join(d, f"report_{i}.txt"), "w").write(body)
print("generated %d files in %.1fs" % (N, time.time() - t0))
e = Engine(data)
t0 = time.time(); e.start_indexing([home])
first = None
while e.running:
    time.sleep(0.5)
    s = e.stats()
    if first is None and s["searchable"] > 0:
        first = time.time() - t0
print("walk+read all: %.1fs  stats=%s" % (time.time() - t0, e.stats()))
for q in ["zebra crossings", "report_12345", "needle", "report 777", "qwertyuiop"]:
    r = e.search(q); print("%-18s %5.1f ms  %d results" % (q, r.elapsed_ms, len(r.results)))
# second run: nothing changed -> how fast is the re-check?
t0 = time.time(); e.start_indexing([home])
while e.running: time.sleep(0.1)
print("rescan with no changes: %.1fs" % (time.time() - t0))
print("db size MB: %.1f" % (os.path.getsize(os.path.join(data, "index.db")) / 1e6))
e.stop(); shutil.rmtree(tmp, ignore_errors=True)
