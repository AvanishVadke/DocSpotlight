"""Indexing (find files -> read them) and searching, on top of SQLite FTS5."""
from __future__ import annotations
import difflib
import logging
import os
import threading
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass

import multiprocessing
from . import db, ocr, paths, query
from .extract import extract_file

HL_START, HL_END = "\x02", "\x03"
CONTENT_TIMEOUT = 240  # seconds before a stuck file is given up on
OCR_TIMEOUT = 900      # seconds allowed for OCR of one file


@dataclass
class Result:
    path: str
    name: str
    folder: str
    ext: str
    size: int
    mtime: float
    page: int | None = None
    snippet: str = ""
    name_match: bool = False      # every search word is in the file name
    path_match: bool = False      # ...or in its folder path
    partial: bool = False         # matched only some of the words
    ocr: bool = False             # text came from OCR of a scan (may contain misreads)


@dataclass
class SearchResponse:
    results: list[Result]
    corrected: str = ""           # set when we fixed a typo for them
    date_label: str = ""
    elapsed_ms: float = 0.0


def _is_drive_root(key: str, pathmod=os.path) -> bool:
    """True for 'c:\\' style roots (children of these are where Windows/Program Files live)."""
    drive = pathmod.splitdrive(key)[0]
    return bool(drive) and key.rstrip("\\/") == drive


class Engine:
    def __init__(self, data_dir: str | None = None):
        self.data_dir = data_dir or paths.data_dir()
        db.init(self.data_dir)
        logging.basicConfig(filename=os.path.join(self.data_dir, "log.txt"), level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(message)s")
        self._cancel = threading.Event()
        self._threads: list[threading.Thread] = []
        self._names_done = threading.Event()
        self._lock = threading.Lock()
        self.phase = "idle"          # idle | looking | reading
        self.found = 0               # files seen in current walk
        self.last_error = ""
        self._local = threading.local()
        self.ocr_enabled = ocr.available()
        self.ocr_images = False
        self._ocr_proc = None

    # ------------------------------------------------------------- connections
    def _conn(self):
        c = getattr(self._local, "c", None)
        if c is None:
            c = self._local.c = db.connect(self.data_dir)
        return c

    # ------------------------------------------------------------- indexing
    @property
    def running(self) -> bool:
        return any(t.is_alive() for t in self._threads)

    def start_indexing(self, roots: list[str] | None = None, ocr_images: bool = False) -> bool:
        if self.running:
            return False
        roots = roots or paths.default_roots()
        self.ocr_images = bool(ocr_images) and self.ocr_enabled
        self._cancel.clear()
        self._names_done.clear()
        self.found = 0
        self.phase = "looking"
        a = threading.Thread(target=self._guard, args=(self._walk_all, roots), daemon=True, name="walker")
        b = threading.Thread(target=self._guard, args=(self._read_all,), daemon=True, name="reader")
        self._threads = [a, b]
        a.start(); b.start()
        return True

    def stop(self, wait_s: float = 5.0):
        self._cancel.set()
        self._kill_ocr()
        for t in self._threads:
            t.join(timeout=wait_s)

    def _guard(self, fn, *a):
        try:
            fn(*a)
        except Exception as e:  # never let a background thread die silently
            self.last_error = f"{type(e).__name__}: {e}"
            logging.exception("background task failed")
            self._names_done.set()

    # -- phase A: walk the disk, record file names (fast)
    def _walk_all(self, roots: list[str]):
        conn = db.connect(self.data_dir)
        try:
            known = {p: (i, s, m) for i, p, s, m in conn.execute("SELECT id,path,size,mtime FROM files")}
            seen: set[str] = set()
            walked: set[str] = set()
            batch_new, batch_changed = [], []
            prio_dirs = [os.path.normcase(d) + os.sep for d in paths.priority_dirs()]
            home = os.path.normcase(os.path.expanduser("~")) + os.sep

            def priority(p: str) -> int:
                n = os.path.normcase(p)
                if any(n.startswith(d) for d in prio_dirs):
                    return 0
                return 1 if n.startswith(home) else 2

            def flush():
                if not (batch_new or batch_changed):
                    return
                conn.execute("BEGIN")
                for fid in [c[0] for c in batch_changed]:
                    conn.execute("DELETE FROM pages WHERE file_id=?", (fid,))
                conn.executemany(
                    "UPDATE files SET size=?, mtime=?, content_state=? WHERE id=?",
                    [(s, m, st, fid) for fid, s, m, st in batch_changed])
                conn.executemany(
                    "INSERT OR IGNORE INTO files(path,name,folder,ext,size,mtime,priority,content_state) VALUES (?,?,?,?,?,?,?,?)",
                    batch_new)
                conn.execute("COMMIT")
                batch_new.clear(); batch_changed.clear()

            if self.ocr_images:
                conn.execute("UPDATE files SET content_state=6 WHERE content_state=3 AND priority=0 AND ext IN (%s)"
                             % ",".join("?" * len(paths.IMAGE_EXT)), sorted(paths.IMAGE_EXT))
            ordered = paths.priority_dirs() + [os.path.expanduser("~")] + list(roots)
            for root in ordered:
                if self._cancel.is_set():
                    return
                for path, size, mtime in self._walk(root, walked):
                    if self._cancel.is_set():
                        return
                    seen.add(path)
                    self.found += 1
                    ext = os.path.splitext(path)[1].lower()
                    if ext in paths.CONTENT_EXT:
                        state = db.WAITING
                    elif ext in paths.IMAGE_EXT and self.ocr_images and priority(path) == 0:
                        state = db.NEEDS_OCR
                    else:
                        state = db.NAME_ONLY
                    old = known.get(path)
                    if old is None:
                        batch_new.append((path, os.path.basename(path), os.path.dirname(path), ext,
                                          size, mtime, priority(path), state))
                    elif old[1] != size or abs(old[2] - mtime) > 1e-3:
                        batch_changed.append((old[0], size, mtime, state))
                    if len(batch_new) + len(batch_changed) >= 1000:
                        flush()
            flush()
            # Forget files that no longer exist (only when we walked everything).
            if not self._cancel.is_set():
                walked_prefixes = tuple(os.path.normcase(r).rstrip("\\/") for r in (list(roots) + [os.path.expanduser("~")]))
                gone = [i for p, (i, _, _) in known.items()
                        if p not in seen and os.path.normcase(p).startswith(walked_prefixes)]
                for i in range(0, len(gone), 500):
                    conn.execute("BEGIN")
                    for fid in gone[i:i + 500]:
                        conn.execute("DELETE FROM pages WHERE file_id=?", (fid,))
                        conn.execute("DELETE FROM files WHERE id=?", (fid,))
                    conn.execute("COMMIT")
        finally:
            conn.close()
            self._names_done.set()

    def _walk(self, root: str, walked: set[str]):
        stack = [root]
        while stack:
            if self._cancel.is_set():
                return
            d = stack.pop()
            is_root = d == root
            key = os.path.normcase(os.path.abspath(d))
            if key in walked:
                continue
            walked.add(key)
            at_drive_root = _is_drive_root(key)
            try:
                it = os.scandir(d)
            except OSError:
                continue
            subdirs = []
            with it:
                entries = list(it)
            if not is_root and {e.name.lower() for e in entries} & paths.PROJECT_MARKERS:
                continue  # a software project, not documents
            if True:
                for e in entries:
                    try:
                        name = e.name
                        low = name.lower()
                        if e.is_dir(follow_symlinks=False):
                            if getattr(e, "is_junction", lambda: False)():
                                continue
                            if low in paths.SKIP_ANYWHERE or low.startswith("$"):
                                continue
                            if at_drive_root and low in paths.SKIP_AT_DRIVE_ROOT:
                                continue
                            subdirs.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            if name.startswith(("~$", ".~lock")):
                                continue
                            ext = os.path.splitext(low)[1]
                            if ext in paths.ALL_EXT:
                                st = e.stat()
                                if st.st_size > 0:
                                    yield e.path, st.st_size, st.st_mtime
                    except OSError:
                        continue
            stack.extend(reversed(subdirs))

    # -- phase B: read text out of files (slower, parallel)
    def _read_all(self):
        workers = max(1, min(4, (os.cpu_count() or 2) - 1))
        conn = db.connect(self.data_dir)
        try:
            while not self._cancel.is_set():
                try:
                    finished = self._read_with_pool(conn, workers)
                except BrokenProcessPool:
                    logging.warning("a reader process crashed; restarting the pool")
                    conn.execute("UPDATE files SET content_state=? WHERE content_state=4", (db.FAILED,))
                    continue
                if finished:
                    break
            if not self._cancel.is_set() and self.ocr_enabled:
                self._ocr_all(conn)
        finally:
            conn.close()
            if not self._cancel.is_set():
                self.phase = "idle"

    def _next_batch(self, conn, n=100):
        rows = conn.execute(
            "SELECT id,path FROM files WHERE content_state=0 ORDER BY priority, mtime DESC LIMIT ?", (n,)).fetchall()
        if rows:
            conn.execute("BEGIN")
            conn.executemany("UPDATE files SET content_state=4 WHERE id=?", [(r[0],) for r in rows])
            conn.execute("COMMIT")
        return rows

    def _save(self, conn, fid, status, pages):
        state = {"ok": db.DONE, "scanned": db.NEEDS_OCR if self.ocr_enabled else db.NO_TEXT,
                 "empty": db.NO_TEXT, "error": db.FAILED}[status]
        conn.execute("BEGIN")
        conn.execute("DELETE FROM pages WHERE file_id=?", (fid,))
        if pages:
            conn.executemany("INSERT INTO pages(file_id,page,text) VALUES (?,?,?)", [(fid, pg, t) for pg, t in pages])
        conn.execute("UPDATE files SET content_state=? WHERE id=?", (state, fid))
        conn.execute("COMMIT")

    def _read_with_pool(self, conn, workers) -> bool:
        queue: deque = deque()
        inflight: dict = {}
        with ProcessPoolExecutor(max_workers=workers) as pool:
            try:
                while not self._cancel.is_set():
                    while len(inflight) < workers * 3:
                        if not queue:
                            queue.extend(self._next_batch(conn))
                        if not queue:
                            break
                        fid, path = queue.popleft()
                        if not os.path.exists(path):
                            self._save(conn, fid, "error", [])
                            continue
                        inflight[pool.submit(extract_file, path)] = (fid, time.time())
                    if not inflight:
                        if self._names_done.is_set():
                            return True
                        self.phase = "looking"
                        time.sleep(0.4)
                        continue
                    self.phase = "reading"
                    done, _ = wait(list(inflight), timeout=1.0, return_when=FIRST_COMPLETED)
                    for fut in done:
                        fid, _t = inflight.pop(fut)
                        try:
                            status, pages = fut.result()
                        except BrokenProcessPool:
                            self._save(conn, fid, "error", [])
                            raise
                        except Exception:
                            status, pages = "error", []
                        self._save(conn, fid, status, pages)
                    now = time.time()
                    for fut, (fid, t0) in list(inflight.items()):
                        if now - t0 > CONTENT_TIMEOUT:
                            inflight.pop(fut)
                            fut.cancel()
                            self._save(conn, fid, "error", [])
                return False
            finally:
                if self._cancel.is_set():
                    for fut in inflight:
                        fut.cancel()
                    conn.execute("UPDATE files SET content_state=0 WHERE content_state=4")
                    pool.shutdown(wait=False, cancel_futures=True)

    # -- phase C: OCR for scans (slow, one file at a time, runs last)
    def _kill_ocr(self):
        p, self._ocr_proc = self._ocr_proc, None
        if p is not None:
            try:
                p[0].terminate()
            except Exception:
                pass

    def _start_ocr_proc(self):
        recv, send = multiprocessing.Pipe(duplex=True)
        proc = multiprocessing.Process(target=ocr.worker_main, args=(send,), daemon=True)
        proc.start()
        send.close()
        self._ocr_proc = (proc, recv)
        return self._ocr_proc

    def _ocr_one(self, path: str):
        """-> (status, pages) or None if cancelled."""
        proc, conn = self._ocr_proc or self._start_ocr_proc()
        try:
            conn.send(path)
        except (OSError, ValueError):
            self._kill_ocr()
            return "error", []
        t0 = time.time()
        while not self._cancel.is_set():
            if conn.poll(0.5):
                try:
                    return conn.recv()
                except (EOFError, OSError):
                    break
            if not proc.is_alive() or time.time() - t0 > OCR_TIMEOUT:
                break
        if self._cancel.is_set():
            return None
        self._kill_ocr()
        return "error", []

    def _ocr_all(self, conn):
        try:
            while not self._cancel.is_set():
                rows = conn.execute(
                    "SELECT id,path FROM files WHERE content_state=6 ORDER BY priority, mtime DESC LIMIT 20").fetchall()
                if not rows:
                    return
                for fid, path in rows:
                    if self._cancel.is_set():
                        return
                    self.phase = "ocr"
                    if not os.path.exists(path):
                        conn.execute("UPDATE files SET content_state=5 WHERE id=?", (fid,))
                        continue
                    conn.execute("UPDATE files SET content_state=7 WHERE id=?", (fid,))
                    res = self._ocr_one(path)
                    if res is None:
                        conn.execute("UPDATE files SET content_state=6 WHERE id=?", (fid,))
                        return
                    status, pages = res
                    conn.execute("BEGIN")
                    conn.execute("DELETE FROM pages WHERE file_id=?", (fid,))
                    if pages:
                        conn.executemany("INSERT INTO pages(file_id,page,text) VALUES (?,?,?)",
                                         [(fid, pg, t) for pg, t in pages])
                    state = {"ok": db.DONE_OCR, "empty": db.NO_TEXT, "error": db.FAILED}[status]
                    conn.execute("UPDATE files SET content_state=? WHERE id=?", (state, fid))
                    conn.execute("COMMIT")
        finally:
            self._kill_ocr()

    # ------------------------------------------------------------- stats
    def stats(self) -> dict:
        c = self._conn()
        rows = dict(c.execute("SELECT content_state, COUNT(*) FROM files GROUP BY content_state").fetchall())
        total = sum(rows.values())
        scanned_pdfs = c.execute(
            "SELECT COUNT(*) FROM files WHERE content_state IN (2,6,7) AND ext='.pdf'").fetchone()[0]
        return {
            "total": total,
            "waiting": rows.get(db.WAITING, 0) + rows.get(db.BUSY, 0),
            "searchable": rows.get(db.DONE, 0) + rows.get(db.DONE_OCR, 0),
            "ocr_done": rows.get(db.DONE_OCR, 0),
            "ocr_waiting": rows.get(db.NEEDS_OCR, 0) + rows.get(db.OCR_BUSY, 0),
            "ocr_available": self.ocr_enabled,
            "no_text": rows.get(db.NO_TEXT, 0),
            "scanned_pdfs": scanned_pdfs,
            "name_only": rows.get(db.NAME_ONLY, 0),
            "failed": rows.get(db.FAILED, 0),
            "phase": self.phase,
            "found": self.found,
            "running": self.running,
        }

    # ------------------------------------------------------------- searching
    def search(self, text: str, ftype: str = "All", limit: int = 100) -> SearchResponse:
        t0 = time.perf_counter()
        parsed = query.parse(text)
        if parsed.empty and not parsed.date_label:
            return SearchResponse([])
        resp = self._search(parsed, ftype, limit)
        corrected = ""
        if not resp and parsed.terms:
            fixed = self._fix_typos(parsed)
            if fixed and fixed.terms != parsed.terms:
                resp = self._search(fixed, ftype, limit)
                if resp:
                    corrected = " ".join(fixed.phrases + fixed.terms)
        return SearchResponse(resp, corrected, parsed.date_label, (time.perf_counter() - t0) * 1000)

    def _filters(self, parsed, ftype):
        sql, args = "", []
        exts = paths.TYPE_FILTERS.get(ftype)
        if exts:
            sql += " AND f.ext IN (%s)" % ",".join("?" * len(exts))
            args += sorted(exts)
        if parsed.date_from is not None:
            sql += " AND f.mtime >= ? AND f.mtime < ?"
            args += [parsed.date_from, parsed.date_to]
        return sql, args

    def _search(self, parsed: query.Parsed, ftype: str, limit: int) -> list[Result]:
        c = self._conn()
        fsql, fargs = self._filters(parsed, ftype)
        words = parsed.terms + parsed.phrases

        # 1) file names / folder names
        name_hits: dict[int, Result] = {}
        if words:
            name_hits = self._name_search(c, words, fsql, fargs)

        # 2) contents
        content: dict[int, tuple[int | None, str, bool]] = {}
        if words:
            match = query.fts_and(parsed)
            for fid, page, snip in self._content_query(c, match, fsql, fargs):
                content.setdefault(fid, (page, snip, False))
            if len(content) < 5 and (len(parsed.terms) + len(parsed.phrases)) > 1:
                for fid, page, snip in self._content_query(c, query.fts_or(parsed), fsql, fargs):
                    content.setdefault(fid, (page, snip, True))

        # 3) just a date ("last month") with no words: newest files
        recent: list[Result] = []
        if not words and parsed.date_label:
            rows = c.execute(
                f"SELECT f.id,f.path,f.name,f.folder,f.ext,f.size,f.mtime,f.content_state FROM files f WHERE 1=1 {fsql} "
                "ORDER BY f.mtime DESC LIMIT ?", fargs + [limit]).fetchall()
            return [Result(r[1], r[2], r[3], r[4], r[5], r[6], ocr=r[7] == db.DONE_OCR) for r in rows]

        ids = set(content) | set(name_hits)
        info = self._file_info(c, ids - set(name_hits))
        info.update(name_hits)

        results = []
        for fid, r in info.items():
            if fid in content:
                r.page, r.snippet, r.partial = content[fid]
            results.append((fid, r))

        def tier(item):
            fid, r = item
            has_c = fid in content
            if r.name_match and has_c and not r.partial:
                t = 0
            elif r.name_match:
                t = 1
            elif has_c and not r.partial:
                t = 2 if not r.path_match else 1.5
            elif r.path_match:
                t = 3
            else:
                t = 4
            order = list(content).index(fid) if has_c else 0
            return (t, order, -r.mtime)

        results.sort(key=tier)
        return [r for _, r in results[:limit]]

    def _name_search(self, c, words, fsql, fargs) -> dict[int, Result]:
        long_ = [w for w in words if len(w.replace(" ", "")) >= 3]
        short = [w for w in words if len(w.replace(" ", "")) < 3]
        where, args = [], []
        if long_:
            m = " AND ".join('"' + w.replace('"', '""') + '"' for w in long_)
            where.append("f.id IN (SELECT rowid FROM names_fts WHERE names_fts MATCH ?)")
            args.append(m)
        for w in short:
            where.append("(f.name LIKE ? OR f.folder LIKE ?)")
            args += [f"%{w}%", f"%{w}%"]
        sql = ("SELECT f.id,f.path,f.name,f.folder,f.ext,f.size,f.mtime,f.content_state FROM files f WHERE " + " AND ".join(where)
               + fsql + " ORDER BY f.mtime DESC LIMIT 300")
        out = {}
        for fid, path, name, folder, ext, size, mtime, cs in c.execute(sql, args + fargs):
            lname, lpath = name.lower(), (folder + os.sep + name).lower()
            r = Result(path, name, folder, ext, size, mtime, ocr=cs == db.DONE_OCR)
            r.name_match = all(w in lname for w in words)
            r.path_match = all(w in lpath for w in words)
            out[fid] = r
        return out

    def _content_query(self, c, match: str, fsql: str, fargs: list, limit: int = 400):
        sql = (f"SELECT p.file_id, p.page, snippet(pages_fts, 0, '{HL_START}', '{HL_END}', ' … ', 24) "
               "FROM pages_fts JOIN pages p ON p.id = pages_fts.rowid "
               "JOIN files f ON f.id = p.file_id "
               f"WHERE pages_fts MATCH ? {fsql} ORDER BY bm25(pages_fts) LIMIT ?")
        try:
            return c.execute(sql, [match] + fargs + [limit]).fetchall()
        except Exception:
            logging.exception("content query failed")
            return []

    def _file_info(self, c, ids) -> dict[int, Result]:
        out = {}
        ids = list(ids)
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            q = "SELECT id,path,name,folder,ext,size,mtime,content_state FROM files WHERE id IN (%s)" % ",".join("?" * len(part))
            for fid, path, name, folder, ext, size, mtime, cs in c.execute(q, part):
                out[fid] = Result(path, name, folder, ext, size, mtime, ocr=cs == db.DONE_OCR)
        return out

    def _fix_typos(self, parsed: query.Parsed) -> query.Parsed | None:
        c = self._conn()
        fixed = query.Parsed(phrases=list(parsed.phrases), date_from=parsed.date_from,
                             date_to=parsed.date_to, date_label=parsed.date_label)
        changed = False
        for t in parsed.terms:
            if len(t) < 4:
                fixed.terms.append(t); continue
            # is it a known word (or prefix of one)?
            exists = c.execute("SELECT 1 FROM pages_vocab WHERE term >= ? AND term < ? LIMIT 1", (t, t + "￿")).fetchone()
            if exists:
                fixed.terms.append(t); continue
            cands = []
            for lead in {t[0], t[1] if len(t) > 1 else t[0]}:
                cands += [r[0] for r in c.execute(
                    "SELECT term FROM pages_vocab WHERE term >= ? AND term < ? AND length(term) BETWEEN ? AND ?",
                    (lead, lead + "￿", len(t) - 2, len(t) + 2))]
            best = difflib.get_close_matches(t, cands, n=1, cutoff=0.78)
            if best:
                fixed.terms.append(best[0]); changed = True
            else:
                fixed.terms.append(t)
        return fixed if changed else None
