"""Digitise the dotted 'sawei' outline of K2010 Figures 13 and 14 (CF-08) as an approximate polygon.

No model. Figures 12, 13 and 14 share one base map; the outline is the grey pixels that Figure 13 (or 14) has and
Figure 12 lacks. An ellipse is fitted to them (least squares on the conic), sampled at 72 points and converted to
longitude/latitude with the same georeference as compare_set_figures.py. Both figures are fitted separately and
the agreement is reported. The polygon is the outline as drawn, an approximation of the paper's area, not a
surveyed boundary: draft_awaiting_review.

Usage: python digitise_sawei_extent.py <K2010.pdf>   -> writes sawei_extent.geojson
"""
import json, math, sys
from pathlib import Path
import fitz, numpy as np
from PIL import Image
import importlib.util

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("cmp", HERE / "compare_set_figures.py"); cmp = importlib.util.module_from_spec(spec); spec.loader.exec_module(cmp)

def outline_pixels(base, fig, circles):
    a = np.asarray(fig.convert("RGB")).astype(int); b = np.asarray(base.convert("RGB")).astype(int)
    grey = (a.max(2) - a.min(2) < 25) & (a.sum(2) < 560) & (a.sum(2) > 150)
    darker = (b.sum(2) - a.sum(2)) > 120
    ys, xs = np.where(grey & darker)
    keep = [all(math.hypot(x - cx, y - cy) > 7 for cx, cy in circles) for x, y in zip(xs, ys)]   # drop circle outlines
    return xs[keep].astype(float), ys[keep].astype(float)

def robust_fit(x, y, rounds=4, cut=0.12):
    """Fit, drop pixels far from the curve (text edges, circle remains), refit."""
    for _ in range(rounds):
        (x0, y0), axes, v, _ = fit_ellipse(x, y)
        r = np.abs(np.sqrt(((np.column_stack([x - x0, y - y0]) @ v) ** 2 / axes ** 2).sum(1)) - 1)
        if (r <= cut).all(): break
        x, y = x[r <= cut], y[r <= cut]
    return fit_ellipse(x, y), len(x)

def fit_ellipse(x, y):
    D = np.column_stack([x * x, x * y, y * y, x, y, np.ones_like(x)])
    _, _, vt = np.linalg.svd(D, full_matrices=False); A, B, C, Dd, E, F = vt[-1]
    M = np.array([[2 * A, B], [B, 2 * C]]); x0, y0 = np.linalg.solve(M, [-Dd, -E])
    F0 = A * x0 * x0 + B * x0 * y0 + C * y0 * y0 + Dd * x0 + E * y0 + F
    w, v = np.linalg.eigh(np.array([[A, B / 2], [B / 2, C]]))
    axes = np.sqrt(-F0 / w)
    resid = np.abs(np.sqrt(((np.column_stack([x - x0, y - y0]) @ v) ** 2 / axes ** 2).sum(1)) - 1).mean()
    return (x0, y0), axes, v, float(resid)

def main():
    doc = fitz.open(sys.argv[1]); proj, rms = cmp.georef()
    # invert the affine georeference
    lat0, lon0 = 0.0, 0.0
    p00 = np.array(proj(0, 0)); px = np.array(proj(0, 1)) - p00; py = np.array(proj(1, 0)) - p00   # per lon, per lat
    Minv = np.linalg.inv(np.column_stack([px, py]))
    to_ll = lambda x, y: tuple(Minv @ (np.array([x, y]) - p00))   # (lon, lat)
    base, _ = cmp.figure_image(doc, cmp.FIGURES["K2010-F12"][1])
    fits = {}
    for fig in ("K2010-F13", "K2010-F14"):
        img, sha = cmp.figure_image(doc, cmp.FIGURES[fig][1])
        circ = [(float(c["px_x"]), float(c["px_y"])) for c in cmp.csv.DictReader(open(HERE / "set_figure_circles.csv", encoding="utf-8")) if c["figure"] == fig]
        x, y = outline_pixels(base, img, circ)
        ((x0, y0), axes, v, resid), used = robust_fit(x, y)
        t = np.linspace(0, 2 * math.pi, 73)
        pts = [(x0 + axes[0] * math.cos(a) * v[0, 0] + axes[1] * math.sin(a) * v[0, 1],
                y0 + axes[0] * math.cos(a) * v[1, 0] + axes[1] * math.sin(a) * v[1, 1]) for a in t]
        ring = [[round(c, 3) for c in to_ll(px_, py_)] for px_, py_ in pts]
        fits[fig] = {"pixels": int(len(x)), "pixels_used": int(used), "centre_px": [round(x0, 1), round(y0, 1)], "axes_px": [round(float(a), 1) for a in axes],
                     "mean_relative_residual": round(resid, 3), "image_sha256": sha, "ring": ring}
        print(fig, {k: v_ for k, v_ in fits[fig].items() if k != "ring"},
              "lon", round(min(p[0] for p in ring), 2), "-", round(max(p[0] for p in ring), 2), "lat", round(min(p[1] for p in ring), 2), "-", round(max(p[1] for p in ring), 2))
    r13, r14 = (np.array(fits[f]["ring"]) for f in ("K2010-F13", "K2010-F14"))
    gap = float(np.max(np.hypot(*(r13 - r14).T))); print(f"largest gap between the two fits: {gap:.2f} degrees")
    feats = [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [fits[f]["ring"]]},
              "properties": {"id": f"CF-08-{f[-3:]}", "context_fact": "CF-08", "figure": f, "page": 15 if f.endswith("13") else 16,
                             "label": "area of the sawei exchange network as drawn (dotted outline)",
                             "method": "difference against Fig. 12, conic least-squares fit, affine georeference (rms %.2f px, about %.1f degrees)" % (rms, rms / 8.5),
                             "fit": {k: v_ for k, v_ in fits[f].items() if k != "ring"},
                             "precision": "approximate outline as drawn; not a surveyed boundary",
                             "status": "draft_awaiting_review"}} for f in fits]
    out = {"type": "FeatureCollection", "features": feats, "properties": {"agreement_max_gap_deg": round(gap, 2)}}
    (HERE / "sawei_extent.geojson").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
