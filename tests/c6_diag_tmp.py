"""TEMP 診斷（C6 append 成本 vs 卷大小；完成後移除）。只印數字。"""
from __future__ import annotations

import cProfile
import io
import os
import platform
import pstats
import statistics
import sys
import tempfile
import time
from pathlib import Path

from vacant_network.intake import keys
from vacant_network.trace import recorder as R

SIZES = [1000, 5000, 10000, 20000, 30000]
WIN = 300
REAL_FSYNC = os.fsync


def med(xs):
    return statistics.median(xs) if xs else float("nan")


def run(mode: str) -> None:
    tmp = Path(tempfile.mkdtemp(prefix=f"c6diag_{mode}_"))
    vh, ws = tmp / "vh", tmp / "ws"
    ws.mkdir(parents=True)
    for i in range(5):
        (ws / f"f{i}.txt").write_text("x\n")
    os.environ["VACANT_HOME"] = str(vh)
    keys.init_local()
    rec = R.Recorder(ws)
    rec.volume_max_bytes = 10 ** 12
    rec.volume_max_entries = 10 ** 9
    m = R.Actor("c6f", "s1")
    acc = {"chain": 0.0, "other": 0.0, "n_chain": 0, "n_other": 0}

    def timed_fsync(fd):
        try:
            is_chain = os.fstat(fd).st_ino == os.stat(rec.chain_path).st_ino
        except OSError:
            is_chain = False
        t = time.perf_counter()
        if mode == "real":
            REAL_FSYNC(fd)
        dt = time.perf_counter() - t
        k = "chain" if is_chain else "other"
        acc[k] += dt
        acc["n_" + k] += 1

    os.fsync = timed_fsync
    app_t = [0.0]
    orig_append = rec._append

    def timed_append(etype, payload):
        t = time.perf_counter()
        try:
            return orig_append(etype, payload)
        finally:
            app_t[0] += time.perf_counter() - t

    rec._append = timed_append

    i = [0]

    def step():
        k = i[0]
        rec.pre(f"t{k}", m, "Write", {"file_path": f"f{k % 5}.txt"})
        rec.post(f"t{k}", m, "Write", {"file_path": f"f{k % 5}.txt"}, "ok")
        i[0] += 1

    def lines():
        if not rec.chain_path.is_file():
            return 0
        with rec.chain_path.open("rb") as f:
            return sum(1 for _ in f)

    rows = []
    profs = {}
    try:
        for target in SIZES:
            while (rec._vol_line_count or lines()) < target:
                step()
            n0 = lines()
            sz = rec.chain_path.stat().st_size
            tot, fc, fo, ap, nfc, nfo = [], [], [], [], 0, 0
            for _ in range(WIN):
                a0 = dict(acc)
                ap0 = app_t[0]
                t0 = time.perf_counter()
                step()
                dt = time.perf_counter() - t0
                tot.append(dt * 1000)
                fc.append((acc["chain"] - a0["chain"]) * 1000)
                fo.append((acc["other"] - a0["other"]) * 1000)
                ap.append((app_t[0] - ap0) * 1000)
                nfc += acc["n_chain"] - a0["n_chain"]
                nfo += acc["n_other"] - a0["n_other"]
            rest = [t - c - o for t, c, o in zip(tot, fc, fo)]
            rows.append((n0, sz / 1e6, med(tot), med(fc), med(fo), med(rest), med(ap),
                         nfc / WIN, nfo / WIN))
            if target in (SIZES[0], SIZES[-1]):
                pr = cProfile.Profile()
                pr.enable()
                for _ in range(100):
                    step()
                pr.disable()
                s = io.StringIO()
                st = pstats.Stats(pr, stream=s)
                st.sort_stats("tottime").print_stats(12)
                st.print_callers("method 'read' of")
                profs[target] = s.getvalue()
    finally:
        os.fsync = REAL_FSYNC
    print(f"\n=== mode={mode} {platform.system()} {platform.release()} py{sys.version.split()[0]} "
          f"steps={i[0]} entries/step≈{lines() / max(i[0], 1):.2f}")
    print(f"{'entries':>8} {'MB':>6} {'total':>7} {'fs_chain':>8} {'fs_other':>8} {'rest':>7} "
          f"{'append':>7} {'nfs_c':>5} {'nfs_o':>5}   (median ms/step, window={WIN})")
    for r in rows:
        print(f"{r[0]:>8} {r[1]:>6.2f} {r[2]:>7.3f} {r[3]:>8.3f} {r[4]:>8.3f} {r[5]:>7.3f} "
              f"{r[6]:>7.3f} {r[7]:>5.2f} {r[8]:>5.2f}")
    for k, v in profs.items():
        print(f"--- cProfile mode={mode} @~{k} entries (100 steps, tottime) ---")
        print("\n".join(ln for ln in v.splitlines() if ln.strip())[:6000])


def fsync_bench() -> None:
    """純 OS：對一個 X MB 的檔追加 ~930B 一行再 fsync，中位數 ms。"""
    tmp = Path(tempfile.mkdtemp(prefix="c6fs_"))
    p = tmp / "f.ndjson"
    line = b"x" * 929 + b"\n"
    print(f"\n=== pure append+fsync bench {platform.system()} ===")
    print(f"{'MB':>6} {'append+fsync_ms':>16} {'append_only_ms':>15}")
    with p.open("ab") as f:
        for mb in (1, 5, 10, 20, 30):
            while f.tell() < mb * 1_000_000:
                f.write(line * 1000)
            f.flush()
            REAL_FSYNC(f.fileno())
            a, b = [], []
            for _ in range(300):
                t = time.perf_counter()
                with p.open("ab") as g:
                    g.write(line)
                    g.flush()
                    t1 = time.perf_counter()
                    REAL_FSYNC(g.fileno())
                t2 = time.perf_counter()
                a.append((t2 - t) * 1000)
                b.append((t1 - t) * 1000)
            print(f"{mb:>6} {med(a):>16.3f} {med(b):>15.3f}")


def testwin(k: int) -> None:
    """照抄 test_g3_c6_append_cost_flat_with_volume_growth 的窗與設定，只印數字。"""
    for r in range(k):
        tmp = Path(tempfile.mkdtemp(prefix="c6tw_"))
        vh, ws = tmp / "vh", tmp / "ws"
        ws.mkdir(parents=True)
        for i in range(5):
            (ws / f"f{i}.txt").write_text("x\n")
        os.environ["VACANT_HOME"] = str(vh)
        keys.init_local()
        rec = R.Recorder(ws)
        rec.volume_max_bytes = 10 ** 12
        rec.volume_max_entries = 10 ** 9
        m = R.Actor("c6f", "s1")
        times = []
        for i in range(6000):
            t0 = time.perf_counter()
            rec.pre(f"t{i}", m, "Write", {"file_path": f"f{i % 5}.txt"})
            rec.post(f"t{i}", m, "Write", {"file_path": f"f{i % 5}.txt"}, "ok")
            times.append((time.perf_counter() - t0) * 1000)
        early, late = med(times[600:1000]), med(times[5600:6000])
        print(f"testwin run{r}: early {early:.3f}ms late {late:.3f}ms delta {late - early:.3f}ms")


if __name__ == "__main__":
    print(f"\n=== test windows (same as C6-flat test) {platform.system()} ===")
    testwin(3)
    fsync_bench()
    for mode in sys.argv[1:] or ["real", "nofsync"]:
        run(mode)
