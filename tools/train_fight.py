"""Dạy AI phân biệt ẩu đả và không ẩu đả từ video có nhãn, rồi so với công thức đang dùng.

  train_fight.py extract <tên bộ> <thư mục ẩu đả> <thư mục thường> [--group stem|scene]
  train_fight.py train   <tên bộ> [<tên bộ> ...]

`extract` đọc video, chỉ ghi toạ độ khớp vào training/<tên bộ>/, không ghi hình. Sau bước này xoá video được.
`train` chia 5 phần theo nhóm: các đoạn cùng một cảnh gốc luôn nằm chung một phần. Mỗi phần lần lượt làm
bài kiểm tra cho mô hình chưa từng thấy nó.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import time
import zlib
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: F401,E402  (đặt chế độ offline cho Ultralytics trước khi nạp)
import cv2  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402

from app.analyzers.fightnet import FRAMES, FightNet, WindowSampler  # noqa: E402
from app.analyzers.kinetic import KineticAnalyzer  # noqa: E402
from app.analyzers.registry import AnalyzerHub  # noqa: E402
from app.identity import IdentityKeeper  # noqa: E402
from app.types import VIDEO_TYPES, PersonPose, SkeletonPacket  # noqa: E402
from tests import synth  # noqa: E402

STORE = ROOT / "training"
FOLDS, MAX_FPS, ALARM = 5, 30.0, 75.0
FLIP = [0, 2, 1, 4, 3, 6, 5, 8, 7, 10, 9, 12, 11, 14, 13, 16, 15]


# ---------- Rút khung xương ----------

def scene_print(path: Path) -> np.ndarray:
    """Dấu nền của cảnh quay: ảnh xám 32x18 của ba khung, chỉ giữ trong bộ nhớ để so hai video có chung cảnh không."""
    cap = cv2.VideoCapture(str(path))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    small = []
    for k in (0, n // 2, max(0, n - 2)):
        cap.set(cv2.CAP_PROP_POS_FRAMES, k)
        ok, bgr = cap.read()
        if ok:
            small.append(cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (32, 18), interpolation=cv2.INTER_AREA).astype(float))
            bgr[:] = 0
    cap.release()
    if not small:
        return np.zeros(576)
    x = np.median(small, 0).ravel()
    return (x - x.mean()) / (np.linalg.norm(x - x.mean()) + 1e-9)


def scene_groups(prints: list[np.ndarray], same: float = 0.85) -> list[int]:
    p = np.stack(prints)
    parent = list(range(len(p)))

    def root(i: int) -> int:
        while parent[i] != i:
            i = parent[i]
        return i
    for i, j in np.argwhere(np.triu(p @ p.T, 1) > same):
        parent[root(int(j))] = root(int(i))
    return [root(i) for i in range(len(p))]


def skeletons(path: Path, pose) -> dict:
    cap = cv2.VideoCapture(str(path))
    native = cap.get(cv2.CAP_PROP_FPS) or MAX_FPS
    keeper, times, rows, n, last, size = IdentityKeeper(), [], [], 0, -1.0, (0, 0)
    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        t = n / native
        n += 1
        if last >= 0 and t - last < 1 / MAX_FPS - 1e-3:
            bgr[:] = 0
            continue
        if last < 0:
            size = bgr.shape[1], bgr.shape[0]
            pose.warmup(*size)
            pose.reset()
        last = t
        dets = pose.track(bgr)
        bgr[:] = 0
        for p in keeper.update(t, dets):
            rows.append(np.concatenate([[len(times), p.track_id, p.is_ghost], p.box, p.kpts.ravel(), p.conf]))
        times.append(t)
    cap.release()
    if not times:
        raise ValueError("không đọc được hình")
    return {"t": np.array(times), "size": np.array(size), "rows": np.array(rows, np.float32).reshape(-1, 58)}


def extract(args) -> int:
    files = [(p, y) for folder, y in ((args.fight, 1), (args.normal, 0))
             for p in sorted(folder.glob("**/*")) if p.suffix.lower() in VIDEO_TYPES]
    if {y for _, y in files} != {0, 1}:
        print("Cần có video ở cả hai thư mục")
        return 2
    if args.group == "stem":  # nhiều camera quay cùng một cảnh thì trùng tên file ở các thư mục con
        group = [f"{y}-{p.stem}" for p, y in files]
    else:
        group = [str(g) for g in scene_groups([scene_print(p) for p, _ in files])]
    from app.config import Settings
    from app.pose import PoseEstimator
    pose = PoseEstimator(Settings().model)
    out = STORE / args.name
    out.mkdir(parents=True, exist_ok=True)
    index, begin = [], time.time()
    for k, ((path, y), g) in enumerate(zip(files, group)):
        base = args.fight if y else args.normal
        name = f"{'fight' if y else 'normal'}-" + "-".join(path.relative_to(base).with_suffix("").parts)
        target = out / f"{name}.npz"
        if not target.exists():
            try:
                part = target.with_suffix(".tmp.npz")  # ghi xong mới đổi tên, tắt giữa chừng không để lại file cụt
                np.savez_compressed(part, **skeletons(path, pose))
                part.replace(target)
            except (ValueError, cv2.error) as e:
                print(f"HỎNG {path.name}: {e}")
                continue
        index.append({"file": target.name, "label": y, "group": f"{args.name}/{g}"})
        if k % 25 == 24 or k == len(files) - 1:
            print(f"{k + 1}/{len(files)} video, {time.time() - begin:.0f} giây", flush=True)
    (out / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Xong {len(index)} video, {len({r['group'] for r in index})} cảnh gốc")
    return 0


# ---------- Huấn luyện và đo ----------

def packets(clip: dict) -> list[SkeletonPacket]:
    rows, (w, h) = clip["rows"], clip["size"]
    people = defaultdict(list)
    for r in rows:
        people[int(r[0])].append(PersonPose(int(r[1]), r[7:41].reshape(17, 2), r[41:58], tuple(r[3:7]), bool(r[2])))
    return [SkeletonPacket(t, 0.0, int(w), int(h), tuple(people[i])) for i, t in enumerate(clip["t"])]


def prepare(job: tuple[str, dict]) -> dict:
    """Cắt video thành các cửa sổ như lúc chạy thật, và chấm bằng công thức đang dùng."""
    name, row = job
    with np.load(STORE / name / row["file"]) as z:
        return {**row, "set": name, **measure(packets(dict(z)))}


def measure(pk: list[SkeletonPacket]) -> dict:
    sampler, kin = WindowSampler(), KineticAnalyzer()
    wins, step, n, peak = [], [], 0, 0.0
    for p in pk:
        peak = max(peak, kin.update(p).score)
        got = sampler.push(p)
        if got is not None:
            wins.append(got[1])
            step += [n] * len(got[1])
            n += 1
    x = np.concatenate(wins) if wins else np.zeros((0, 3, FRAMES, 17, 2), np.float32)
    return {"x": x, "step": np.array(step, int), "kinetic": peak, "seconds": pk[-1].t_media}


def load(names: list[str]) -> list[dict]:
    jobs = [(n, r) for n in names for r in json.loads((STORE / n / "index.json").read_text(encoding="utf-8"))]
    if len(jobs) < 100:
        return [prepare(j) for j in jobs]
    with ProcessPoolExecutor(8) as ex:
        return list(ex.map(prepare, jobs, chunksize=8))


def fold_of(clips: list[dict], seed: int = 0) -> np.ndarray:
    """Chia nhóm vào 5 phần, giữ số video mỗi nhãn của mỗi bộ gần đều nhau."""
    members = defaultdict(list)
    for i, c in enumerate(clips):
        members[c["group"]].append(i)
    order = sorted(members, key=lambda g: (-len(members[g]), hash_rank(g, seed)))
    fold = np.zeros(len(clips), int)
    keys = sorted({(c["set"], c["label"]) for c in clips})
    filled = np.zeros((FOLDS, len(keys)))
    total = np.array([sum((c["set"], c["label"]) == k for c in clips) for k in keys])
    for g in order:
        add = np.zeros(len(keys))
        for i in members[g]:
            add[keys.index((clips[i]["set"], clips[i]["label"]))] += 1
        f = int(np.argmin([(((filled[k] + add) / total) ** 2 - (filled[k] / total) ** 2).sum() for k in range(FOLDS)]))
        filled[f] += add
        fold[members[g]] = f
    return fold


def hash_rank(text: str, seed: int) -> int:
    return zlib.crc32(f"{seed}/{text}".encode())


def augment(x: torch.Tensor) -> torch.Tensor:
    n, dev = len(x), x.device
    pick = lambda p: torch.rand(n, device=dev) < p
    m = pick(0.5)
    x = torch.where(m[:, None, None, None, None], x.flip(-1), x)
    m = pick(0.5)
    mirrored = x[:, :, :, FLIP].clone()
    mirrored[:, 0] *= -1
    x = torch.where(m[:, None, None, None, None], mirrored, x)
    a = (torch.rand(n, device=dev) - 0.5) * 0.5
    s = 0.8 + 0.4 * torch.rand(n, device=dev)
    squeeze = 0.7 + 0.5 * torch.rand(n, device=dev)  # góc máy khác làm hình hẹp hoặc rộng ra
    px, py = x[:, 0] * squeeze[:, None, None, None], x[:, 1]
    ca, sa = (torch.cos(a) * s)[:, None, None, None], (torch.sin(a) * s)[:, None, None, None]
    c = x[:, 2] * (torch.rand_like(x[:, 2]) > 0.05)
    noise = 0.02 * torch.randn_like(x[:, :2])
    return torch.cat([torch.stack([px * ca - py * sa, px * sa + py * ca], 1) + noise, c[:, None]], 1)


def pack(clips: list[dict], dev: str) -> tuple:
    n = [len(c["x"]) for c in clips]
    start = np.r_[0, np.cumsum(n)[:-1]]
    return (torch.from_numpy(np.concatenate([c["x"] for c in clips])).to(dev),
            torch.tensor(n, device=dev), torch.tensor(start, device=dev))


def fit(clips: list[dict], seed: int, epochs: int) -> dict:
    """Mỗi video là một túi cửa sổ; chỉ vài cửa sổ rõ nhất quyết định nhãn, vì không phải cặp nào cũng đang đánh."""
    torch.manual_seed(seed)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    clips = [c for c in clips if len(c["x"])]
    x, n, start = pack(clips, dev)
    kinds = [(c["set"], c["label"]) for c in clips]
    weight = torch.tensor([len(clips) / (len(set(kinds)) * kinds.count(k)) for k in kinds], device=dev, dtype=torch.float32)
    y = torch.tensor([float(c["label"]) for c in clips], device=dev)
    batch = min(32, len(clips))
    steps, slots = len(clips) // batch, torch.arange(int(n.max()), device=dev)[None]
    net = FightNet().to(dev)
    opt = torch.optim.AdamW(net.parameters(), 3e-3, weight_decay=0.05)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, 3e-3, total_steps=epochs * steps)
    mean = copy.deepcopy(net)  # trung bình trượt của trọng số, ổn định hơn bản cuối
    net.train()
    for _ in range(epochs):
        order = torch.randperm(len(clips), device=dev)
        for i in range(steps):
            q = order[i * batch:(i + 1) * batch]
            pick = torch.rand(batch, slots.shape[1], device=dev).masked_fill(slots >= n[q, None], 9).argsort(1)[:, :12]
            have = slots[:, :pick.shape[1]] < n[q, None]
            where = start[q, None] + torch.where(have, pick, pick[:, :1])
            logit = net(augment(x[where.flatten()])).view(where.shape).masked_fill(~have, -99).sort(1, descending=True).values
            k = (have.sum(1) // 4).clamp(min=1)
            logit = (logit * (slots[:, :pick.shape[1]] < k[:, None])).sum(1) / k
            loss = torch.nn.functional.binary_cross_entropy_with_logits(logit, y[q] * 0.9 + 0.05, reduction="none")
            opt.zero_grad()
            (weight[q] * loss).mean().backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 2.0)
            opt.step()
            plan.step()
            with torch.no_grad():
                torch._foreach_lerp_([*mean.parameters()], [*net.parameters()], 0.02)
    for a, b in zip(mean.buffers(), net.buffers()):
        a.copy_(b)
    return {k: v.detach().cpu().clone() for k, v in mean.state_dict().items()}


@torch.inference_mode()
def peaks(states: list[dict], clips: list[dict]) -> np.ndarray:
    """Mức cao nhất của từng video, tính theo lô nhưng cùng cách với FightNetAnalyzer."""
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    x, total = pack(clips, dev)[0], 0.0
    for state in states:
        net = FightNet().to(dev).eval()
        net.load_state_dict(state)
        total = total + torch.sigmoid(net(x)) + torch.sigmoid(net(x.flip(-1)))
    p, out, i = (total / (2 * len(states))).cpu().numpy() * 100, np.zeros(len(clips)), 0
    for k, c in enumerate(clips):
        if len(c["x"]):
            s = np.zeros(c["step"].max() + 1)
            np.maximum.at(s, c["step"], p[i:i + len(c["x"])])
            i += len(c["x"])
            out[k] = ((s + np.r_[0, s[:-1]]) / 2).max()
    return out


def drawn(count: int) -> list[dict]:
    """Cảnh dựng từ tests/synth.py, học kèm để AI biết nhiều kiểu đánh hơn hai bộ video. Không dùng để đo."""
    jobs = [(n, k) for names, more in ((synth.NORMAL, 1), (synth.FIGHT, 2)) for n in names for k in range(count * more)]
    if not jobs:
        return []
    with ProcessPoolExecutor(8) as ex:
        return list(ex.map(draw, jobs, chunksize=8))


def draw(job: tuple[str, int]) -> dict:
    name, seed = job
    rng = np.random.default_rng([77, seed, *name.encode()])
    tracks, opt = synth.make_scene(name, rng)
    view = synth.project(tracks, int(rng.integers(0, 91)), int(rng.integers(0, 40)))
    keeper = IdentityKeeper()
    pk = [SkeletonPacket(t, 0.0, 1280, 720, tuple(keeper.update(t, d)))
          for t, d in synth.observe(view, opt, float(rng.choice([15, 25, 30])), rng)]
    return {"set": "dựng", "label": int(name[0] == "F"), "group": f"dựng/{name}-{seed}", **measure(pk)}


def report(title: str, clips: list[dict], hit: np.ndarray) -> None:
    y = np.array([c["label"] for c in clips])
    for s in sorted({c["set"] for c in clips}):
        use = np.array([c["set"] == s for c in clips])
        f, n = use & (y == 1), use & (y == 0)
        minutes = sum(c["seconds"] for c, k in zip(clips, n) if k) / 60
        print(f"  {title:<24}{s:<10} bắt đúng {hit[f].sum():>3}/{f.sum():<4}({100 * hit[f].mean():>3.0f}%)"
              f"   báo nhầm {hit[n].sum():>3}/{n.sum():<4}({100 * hit[n].mean():>3.0f}%, {minutes:.0f} phút video)")


def train(args) -> int:
    begin = time.time()
    clips = load(args.sets)
    y, kin = np.array([c["label"] for c in clips]), np.array([c["kinetic"] for c in clips])
    print(f"{len(clips)} video, {y.sum()} ẩu đả, {len({c['group'] for c in clips})} cảnh gốc, "
          f"{sum(not len(c['x']) for c in clips)} video không thấy ai đủ lâu", flush=True)
    extra = drawn(args.drawn)
    learn = lambda use, seed: [fit(use + extra, seed + k, args.epochs) for k in range(args.nets)]
    joined = lambda ai, rule: (ai >= ALARM) | ((rule >= ALARM) & (ai >= AnalyzerHub.AGREE))  # như AnalyzerHub
    fold, net = fold_of(clips), np.zeros(len(clips))
    for f in range(FOLDS):
        test = np.flatnonzero(fold == f)
        net[test] = peaks(learn([clips[i] for i in np.flatnonzero(fold != f)], 10 * f), [clips[i] for i in test])
        print(f"  phần {f + 1}/{FOLDS} xong sau {time.time() - begin:.0f} giây", flush=True)
    print("\nMỗi video được chấm bởi mô hình chưa từng thấy cảnh đó:")
    report("Riêng công thức", clips, kin >= ALARM)
    report("Riêng AI", clips, net >= ALARM)
    report("Công thức + AI", clips, joined(net, kin))
    if len(args.sets) > 1 and not args.quick:
        print("\nHọc ở nơi khác, kiểm tra ở nơi AI chưa từng thấy:")
        for s in args.sets:
            home = [c for c in clips if c["set"] == s]
            ai, rule = peaks(learn([c for c in clips if c["set"] != s], 90), home), np.array([c["kinetic"] for c in home])
            report("Riêng AI", home, ai >= ALARM)
            report("Công thức + AI", home, joined(ai, rule))
    target = STORE / "fightnet.pt"
    if target.exists():
        target.replace(STORE / f"fightnet-{time.strftime('%Y%m%d-%H%M%S', time.localtime(target.stat().st_mtime))}.pt")
    torch.save({"nets": learn(clips, 70), "sets": args.sets}, target)
    print(f"\nĐã ghi {target.relative_to(ROOT)}, học từ mọi video. "
          f"Ứng dụng chưa dùng bản này, muốn dùng thì chép vào models/. {time.time() - begin:.0f} giây.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Dạy AI phân biệt ẩu đả và không ẩu đả")
    sub = ap.add_subparsers(dest="job", required=True)
    e = sub.add_parser("extract", help="rút khung xương từ video")
    e.add_argument("name")
    e.add_argument("fight", type=Path)
    e.add_argument("normal", type=Path)
    e.add_argument("--group", choices=("stem", "scene"), default="scene")
    t = sub.add_parser("train", help="huấn luyện và so với bản đang dùng")
    t.add_argument("sets", nargs="+")
    t.add_argument("--epochs", type=int, default=40)
    t.add_argument("--nets", type=int, default=3, help="số mô hình lấy trung bình")
    t.add_argument("--drawn", type=int, default=6, help="số lần lặp mỗi cảnh dựng để học kèm, 0 là không dùng")
    t.add_argument("--quick", action="store_true", help="bỏ phép thử học nơi này đo nơi kia")
    args = ap.parse_args()
    return extract(args) if args.job == "extract" else train(args)


if __name__ == "__main__":
    sys.exit(main())
