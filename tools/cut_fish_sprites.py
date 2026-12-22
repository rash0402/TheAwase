"""ユーザー提供のヘラブナ画像（Gemini 生成、灰色背景）から魚だけを切り抜き、透過 PNG を作る。

ゲーム本体は scipy に依存しない。このスクリプトだけ scipy と Pillow を使う（開発時に一度だけ実行）。

    python tools/cut_fish_sprites.py SRC_DIR assets/fish

SRC_DIR には views.png（側面・上面・斜め・正面の 4 視点）、approach.png（頭を下げて寄る側面）、
suck.png（口を開けて吸い込む側面）を置く。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi


def cut(img: np.ndarray, box=None, thresh=10.0, halo=4, texture=3.0, rim_px=7, feather=1.5, keep="largest", min_x=None):
    """背景色からの距離で前景を取り、外周の白い光輪（halo）を削って透過画像を返す。"""
    if box is not None:
        x0, y0, x1, y1 = box
        img = img[y0:y1, x0:x1]
    f = img.astype(np.float32)
    h, w, _ = f.shape
    # 背景は緩い勾配の灰色。四辺の画素から平面近似する
    border = np.concatenate([f[0], f[-1], f[:, 0], f[:, -1]])
    yy, xx = np.mgrid[0:h, 0:w]
    by = np.concatenate([np.zeros(w), np.full(w, h - 1), np.arange(h), np.arange(h)])
    bx = np.concatenate([np.arange(w), np.arange(w), np.zeros(h), np.full(h, w - 1)])
    A = np.stack([np.ones_like(bx), bx, by], 1)
    coef, *_ = np.linalg.lstsq(A, border, rcond=None)
    bg = coef[0] + coef[1] * xx[..., None] + coef[2] * yy[..., None]
    dist = np.linalg.norm(f - bg, axis=2)
    # 背景と外周の光輪は滑らかなので、局所的なばらつき（質感）・彩度・暗さのどれかがあれば魚とみなす
    lum = f.mean(axis=2)
    mu = ndi.uniform_filter(lum, 5)
    sd = np.sqrt(np.maximum(ndi.uniform_filter(lum * lum, 5) - mu * mu, 0.0))
    sat = f.max(axis=2) - f.min(axis=2)
    seed = (sd > texture) | (sat > 22) | (lum < bg.mean(axis=2) - 25)
    seed &= dist > thresh
    fg = ndi.binary_closing(seed, iterations=4)
    fg = ndi.binary_fill_holes(fg)
    fg = ndi.binary_opening(fg, iterations=2)
    if min_x is not None:
        fg[:, :min_x] = False
    # 縁の光輪の線（1〜2 画素）を削る
    fg = ndi.binary_erosion(fg, iterations=halo)
    lab, n = ndi.label(fg)
    if n == 0:
        raise RuntimeError("前景が見つからない")
    sizes = ndi.sum(fg, lab, range(1, n + 1))
    if keep == "largest":
        fg = lab == (int(np.argmax(sizes)) + 1)
    fg = ndi.binary_fill_holes(fg)
    # 縁に残った白っぽい光輪の色を内側の色で置き換える（数画素ぶん）
    rgb = f.copy()
    # 拡大図で縁の白い光輪が目立たないよう、縁から rim 画素ぶんは内側の色で置き換える
    inner = ndi.binary_erosion(fg, iterations=rim_px)
    _, (iy, ix) = ndi.distance_transform_edt(~inner, return_indices=True)
    band = ~inner
    dist_in = ndi.distance_transform_edt(fg)
    wgt = np.clip(1.0 - dist_in / rim_px, 0.0, 1.0)[..., None]
    rgb[band] = ((1 - wgt) * rgb + wgt * f[iy, ix])[band]
    alpha = ndi.gaussian_filter(fg.astype(np.float32), feather)
    alpha = np.clip((alpha - 0.15) / 0.7, 0, 1)
    ys, xs = np.nonzero(alpha > 0.01)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    out = np.dstack([np.clip(rgb, 0, 255), alpha * 255]).astype(np.uint8)[y0:y1, x0:x1]
    return out


def normalize(rgba: np.ndarray, out_width: int = 900):
    """体軸（ひれを除いた胴の主軸）を水平にし、頭を左へ向けて幅をそろえる。基準点も返す。"""
    a = rgba[..., 3] > 128
    body = ndi.binary_erosion(a, iterations=max(int(0.05 * a.shape[1]), 4))
    ys, xs = np.nonzero(body)
    cx, cy = xs.mean(), ys.mean()
    cov = np.cov(np.stack([xs - cx, ys - cy]))
    w, v = np.linalg.eigh(cov)
    ax = v[:, int(np.argmax(w))]
    if ax[0] < 0:
        ax = -ax
    angle = np.degrees(np.arctan2(ax[1], ax[0]))  # 画像座標（y 下向き）での傾き
    im = Image.fromarray(rgba, "RGBA").rotate(angle, resample=Image.BICUBIC, expand=True)
    arr = np.asarray(im)
    al = arr[..., 3]
    ys, xs = np.nonzero(al > 8)
    arr = arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    scale = out_width / arr.shape[1]
    im = Image.fromarray(arr, "RGBA").resize((out_width, max(int(round(arr.shape[0] * scale)), 1)), Image.LANCZOS)
    arr = np.asarray(im)
    al = arr[..., 3] > 128
    # 胴の中心線（頭〜尾柄）の高さ、口先の位置
    body = ndi.binary_erosion(al, iterations=int(0.05 * out_width))
    bys, bxs = np.nonzero(body)
    axis_y = float(bys.mean())
    cols = np.nonzero(al.any(axis=0))[0]
    nose_x = int(cols.min())
    rows = np.nonzero(al[:, nose_x:nose_x + 6].any(axis=1))[0]
    mouth_y = float(rows.mean())
    # 尾柄（体高が最小になる後半部）の位置
    depth = al.sum(axis=0).astype(float)
    xs_b = np.arange(int(0.55 * out_width), int(0.9 * out_width))
    peduncle_x = int(xs_b[np.argmin(depth[xs_b])])
    meta = {
        "tilt_removed_deg": round(float(angle), 2),
        "width": int(arr.shape[1]),
        "height": int(arr.shape[0]),
        "axis_y": round(axis_y, 1),
        "nose": [nose_x, round(mouth_y, 1)],
        "peduncle_x": peduncle_x,
    }
    return arr, meta


def main(src: str, dst: str) -> None:
    src_p, dst_p = Path(src), Path(dst)
    dst_p.mkdir(parents=True, exist_ok=True)
    views = np.asarray(Image.open(src_p / "views.png").convert("RGB"))
    H, W, _ = views.shape
    jobs = {
        "side": (views, (0, 0, W // 2, H // 2), {}),
        "top": (views, (W // 2, 0, W, H // 2), {}),
        "front": (views, (W // 2, H // 2, W, H), {}),
    }
    ap = np.asarray(Image.open(src_p / "approach.png").convert("RGB"))
    jobs["approach"] = (ap, None, {})
    su = np.asarray(Image.open(src_p / "suck.png").convert("RGB"))
    jobs["suck"] = (su, None, {"min_x": int(0.137 * su.shape[1])})
    metas = {}
    for name, (img, box, kw) in jobs.items():
        out = cut(img, box, **kw)
        if name in ("side", "approach", "suck", "top"):
            out, meta = normalize(out)
            metas[name] = meta
        Image.fromarray(out, "RGBA").save(dst_p / f"hera_{name}.png", optimize=True)
        print(name, out.shape)
    (dst_p / "hera_sprites.json").write_text(json.dumps(metas, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
