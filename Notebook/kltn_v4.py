
import json
import math
import os
import time
from bisect import bisect_left, bisect_right
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------- đường dẫn
# Mọi đường dẫn tính tương đối theo vị trí của module: kltn_v4.py nằm trong Notebook/,
# nên thư mục gốc của kho là Notebook/.. (không dùng đường dẫn trên máy cá nhân).
V4 = Path(os.environ.get("KLTN_V4", Path(__file__).resolve().parent.parent)).resolve()
RAW = Path(os.environ.get("KLTN_RAW", V4 / "data_raw")).resolve()
DATA = Path(os.environ.get("KLTN_V4_DATA", V4 / "data"))
REP = V4 / "reports"
FIG = V4 / "figures"
for _d in (DATA, REP, FIG):
    _d.mkdir(parents=True, exist_ok=True)

SEED = 42
SEGMENTS = ["dev", "test"]


def find_raw(name):
    """Tìm tệp dữ liệu gốc trong data_raw/ của kho (mặc định) hoặc thư mục KLTN_RAW.

    Giải nén Kaggle đôi khi tạo thư mục trùng tên tệp (HI-Small_Trans.csv/HI-Small_Trans.csv),
    nên trường hợp này cũng được tìm.
    """
    for p in (RAW / name / name, RAW / name):
        if p.is_file():
            return p
    raise FileNotFoundError(
        f"Không thấy {name} trong {RAW}. Đặt ba tệp Kaggle vào thư mục data_raw/ ở gốc kho "
        f"hoặc đặt biến môi trường KLTN_RAW trỏ tới thư mục chứa chúng.")


# ---------------------------------------------------------------- số liệu kết quả
def vn(x, dp=0):
    """Định dạng số kiểu Việt: 5.078.345 · 11,8."""
    s = f"{float(x):,.{dp}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


class Results:
    """Gom mọi con số dùng trong khóa luận; mỗi notebook ghi một tệp res_<tên>.json."""

    def __init__(self, name):
        self.name, self.rows = name, {}

    def put(self, key, value, desc="", fmt="int"):
        if isinstance(value, (np.integer,)):
            value = int(value)
        elif isinstance(value, (np.floating,)):
            value = float(value)
        if fmt == "int":
            disp = vn(value, 0)
        elif fmt == "p":                     # giá trị p
            disp = "< 0,001" if value < 0.001 else vn(value, 3)
        elif fmt.startswith("pct"):          # value đã ở đơn vị %
            disp = vn(value, int(fmt[3:] or 1)) + "%"
        elif fmt.startswith("f"):
            disp = vn(value, int(fmt[1:] or 2))
        else:
            disp = str(value)
        self.rows[key] = {"value": value, "desc": desc, "display": disp}
        return value

    def save(self):
        path = REP / f"res_{self.name}.json"
        path.write_text(json.dumps(self.rows, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"Đã ghi {len(self.rows)} số vào {path.name}")


# ---------------------------------------------------------------- hình
RENDER_CHECK = None          # chỉ được gán khi chạy trong môi trường có công cụ kiểm tra bố cục


def plot_style():
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "figure.dpi": 110, "savefig.dpi": 300, "savefig.bbox": "tight",
        "font.size": 10, "axes.labelsize": 10, "axes.titlesize": 10,
        "legend.fontsize": 9, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5,
        "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
        "axes.titlelocation": "left", "axes.titleweight": "regular",
    })


def save_fig(fig, name, width=6.3):
    import matplotlib.pyplot as plt
    path = FIG / f"{name}.png"
    fig.savefig(path)
    if RENDER_CHECK is not None:
        found = RENDER_CHECK(fig, final_width_in=width, min_pt=7.5)
        print(f"kiểm tra bố cục {name}:", {k: v for k, v in found.items() if v} or "không có lỗi")
    plt.close(fig)
    return path


def comma(ax, axis="both"):
    """Dấu phẩy thập phân cho nhãn trục tuyến tính (quy ước tiếng Việt)."""
    from matplotlib.ticker import FuncFormatter
    f = FuncFormatter(lambda v, p: f"{v:g}".replace(".", ","))
    if axis in ("x", "both"):
        ax.xaxis.set_major_formatter(f)
    if axis in ("y", "both"):
        ax.yaxis.set_major_formatter(f)


# ---------------------------------------------------------------- thống kê
def wilson(tp, n, z=1.96):
    if n == 0:
        return (math.nan, math.nan)
    p = tp / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(max(p * (1 - p), 0) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def clopper_pearson(x, n, a=0.05):
    from scipy.stats import beta
    if n == 0:
        return (math.nan, math.nan)
    lo = 0.0 if x == 0 else float(beta.ppf(a / 2, x, n - x + 1))
    hi = 1.0 if x == n else float(beta.ppf(1 - a / 2, x + 1, n - x))
    return (lo, hi)


def holm(pvals):
    p = np.asarray(pvals, float)
    order = np.argsort(p)
    m = len(p)
    adj = np.empty(m)
    run = 0.0
    for rank, j in enumerate(order):
        run = max(run, min(1.0, (m - rank) * p[j]))
        adj[j] = run
    return adj


class UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


# ---------------------------------------------------------------- chu trình (giữ nguyên thuật toán đã kiểm chứng ở v3)
def enumerate_cycles(adj_out, adj_in, comp, l_min, l_max, max_cycles=10**9, deadline=None, per_root_cap=10**9):
    """Chu trình đơn có hướng l_min..l_max cạnh, mỗi chu trình báo đúng một lần (gốc tại đỉnh nhỏ nhất)."""
    deadline = deadline or (time.monotonic() + 3600)
    n = len(adj_out)
    cycles = []
    for s in range(n):
        if time.monotonic() > deadline:
            raise TimeoutError("liệt kê chu trình quá thời gian")
        cs = comp[s]
        dist = {s: 0}
        frontier = [s]
        for d in range(1, l_max):
            nxt = []
            for x in frontier:
                for y in adj_in[x]:
                    if y > s and y not in dist and comp[y] == cs:
                        dist[y] = d
                        nxt.append(y)
            if not nxt:
                break
            frontier = nxt
        if len(dist) == 1:
            continue
        path, onpath, stack, found = [s], {s}, [iter(adj_out[s])], 0
        while stack:
            it = stack[-1]
            k = len(path)
            moved = False
            for y in it:
                if y == s:
                    if k >= l_min:
                        cycles.append(tuple(path))
                        found += 1
                    continue
                dy = dist.get(y)
                if dy is not None and y not in onpath and k + dy <= l_max:
                    path.append(y)
                    onpath.add(y)
                    stack.append(iter(adj_out[y]))
                    moved = True
                    break
            if not moved or found >= per_root_cap:
                if found >= per_root_cap:
                    break
                stack.pop()
                onpath.discard(path.pop())
    return cycles


def temporal_check(steps, strict=True, delta=10**12):
    """steps: danh sách (thời điểm đã sắp xếp, mã giao dịch) của L chặng theo thứ tự chu trình.

    Thử mọi cách xoay vòng và mọi thời điểm bắt đầu. Trả về (hợp lệ, tập giao dịch nằm trên
    ít nhất một dãy hợp lệ, witness = dãy đóng vòng sớm nhất (bắt đầu, kết thúc, [mã])).
    """
    L = len(steps)
    nxt = bisect_right if strict else bisect_left
    prv = bisect_left if strict else bisect_right
    flagged, witness = set(), None
    for r in range(L):
        st = steps[r:] + steps[:r]
        t0, id0 = st[0]
        last_start = None
        for a_idx, a in enumerate(t0):
            if a == last_start:
                continue
            last_start = a
            cur, lo_idx, ok = a, [a_idx], True
            for i in range(1, L):
                ti = st[i][0]
                j = nxt(ti, cur)
                if j == len(ti):
                    ok = False
                    break
                cur = ti[j]
                lo_idx.append(j)
            if not ok:
                break
            if cur - a > delta:
                continue
            hi_idx, bound, feasible = [0] * L, a + delta, True
            for i in range(L - 1, 0, -1):
                ti = st[i][0]
                h = (bisect_right(ti, bound) if i == L - 1 else prv(ti, bound)) - 1
                if h < lo_idx[i]:
                    feasible = False
                    break
                hi_idx[i] = h
                bound = ti[h]
            if not feasible:
                continue
            flagged.update(id0[bisect_left(t0, a):bisect_right(t0, a)])
            for i in range(1, L):
                flagged.update(st[i][1][lo_idx[i]:hi_idx[i] + 1])
            if witness is None or cur < witness[1]:
                witness = (a, cur, [id0[a_idx]] + [st[i][1][lo_idx[i]] for i in range(1, L)])
    return witness is not None, flagged, witness


def cycles_in_edges(u, v, t, ids, l_min=2, l_max=6):
    """Dựng đồ thị đơn từ danh sách cạnh, tìm SCC, liệt kê chu trình đơn.

    Trả về dict: cycles (theo nhãn đỉnh gốc), step(x, y) -> (thời điểm, mã giao dịch),
    scc_edge_ids (mọi giao dịch có hai đầu cùng một SCC không tầm thường).
    """
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    if len(u) == 0:
        return {"cycles": [], "step": None, "scc_edge_ids": set()}
    nodes, inv = np.unique(np.r_[u, v], return_inverse=True)
    n = len(nodes)
    lu, lv = inv[:len(u)], inv[len(u):]
    pk = lu.astype(np.int64) * n + lv
    order = np.lexsort((ids, t, pk))
    pk_s, t_s, id_s = pk[order], t[order], ids[order]
    upk, first = np.unique(pk_s, return_index=True)
    last = np.r_[first[1:], len(pk_s)]
    pu, pv = upk // n, upk % n
    _, comp = connected_components(coo_matrix((np.ones(len(pu)), (pu, pv)), shape=(n, n)),
                                   directed=True, connection="strong")
    sizes = np.bincount(comp)
    keep = (comp[pu] == comp[pv]) & (sizes[comp[pu]] >= 2)
    scc_ids = set()
    for a_, b_ in zip(first[keep].tolist(), last[keep].tolist()):
        scc_ids.update(id_s[a_:b_].tolist())
    out = [[] for _ in range(n)]
    inn = [[] for _ in range(n)]
    for x, y in zip(pu[keep].tolist(), pv[keep].tolist()):
        out[x].append(y)
        inn[y].append(x)
    for lst in out:
        lst.sort()
    for lst in inn:
        lst.sort()
    cyc_local = enumerate_cycles(out, inn, comp, l_min, l_max)
    rng = {int(k): (int(a_), int(b_)) for k, a_, b_ in zip(upk[keep], first[keep], last[keep])}
    node_index = {int(x): i for i, x in enumerate(nodes)}

    def step(x, y):
        a_, b_ = rng[node_index[x] * n + node_index[y]]
        return (t_s[a_:b_].tolist(), id_s[a_:b_].tolist())

    cycles = [tuple(int(nodes[x]) for x in c) for c in cyc_local]
    return {"cycles": cycles, "step": step, "scc_edge_ids": scc_ids}


def canon(cycle):
    k = int(np.argmin(cycle))
    return tuple(int(x) for x in cycle[k:] + cycle[:k])
