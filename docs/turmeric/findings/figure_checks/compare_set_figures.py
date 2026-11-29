"""Compare K2010 Figures 12-16 (Sets A-E, pp. 15-17) with the Table 5 dataset, island by island.

Reproducible check, no model. All results are draft_awaiting_review.

1. The five figure images are read from the K2010 PDF (exact embedded bytes; sha256 recorded per row).
2. The shared map frame is georeferenced by an affine fit on eight island dots (CONTROL; pixel positions are
   dark-blob centroids measured in Figure 12; the rms error is printed and stored).
3. Circle readings come from set_figure_circles.csv: one row per circle with its centre and legend colour, read
   from the enlarged figure and cross-checked against the peaks that `--detect` prints (a small Hough vote on the
   legend-coloured pixels).
4. Each set's Table 5 places are projected into the frame and paired one-to-one with that figure's circles
   (minimum total distance). A pair within NEAR px is a match; within FAR px it is "displaced" (the circle is
   drawn off the island, as the figures do for crowded areas); anything else stays unpaired on its side.
   Region rows (e.g. "Mariana Is.") may pair with a circle on any member island (REGION_MEMBERS).
5. The legend type of each circle (volcanic island / atoll) is compared with the dataset's Island_Type.

Usage:
  python compare_set_figures.py <K2010.pdf>            # writes set_figures_comparison.csv
  python compare_set_figures.py <K2010.pdf> --detect   # prints Hough peaks to re-read the circles
  python compare_set_figures.py <K2010.pdf> --overlay DIR
The overlays reproduce figures from an unpublished manuscript: keep them local, do not commit them.
"""
import argparse, csv, hashlib, io, math
from pathlib import Path
import fitz, numpy as np
from PIL import Image, ImageDraw
from scipy.optimize import linear_sum_assignment

HERE = Path(__file__).resolve().parent
CLDF = HERE.parent / "table5_dataset" / "cldf"
FIGURES = {"K2010-F12": (14, 181, "A"), "K2010-F13": (14, 182, "B"), "K2010-F14": (15, 190, "C"),
           "K2010-F15": (16, 202, "D"), "K2010-F16": (16, 203, "E")}   # figure -> (page index, xref, set)
CONTROL = {"Guam": (134.1, 55.6, 13.44, 144.79), "Saipan": (142.2, 35.2, 15.18, 145.75),
           "Pohnpei": (252.5, 107.3, 6.88, 158.22), "Kosrae": (294.1, 122.1, 5.32, 162.98),
           "Palau (Babeldaob)": (50.5, 98.0, 7.50, 134.60), "Yap": (78.0, 87.5, 9.53, 138.13),
           "Chuuk": (200.0, 103.5, 7.42, 151.78), "Tobi": (20.0, 140.0, 3.02, 131.17)}  # px x, px y, lat, lon
REGION_MEMBERS = {"mariana_is": {"Guam": (13.44, 144.79), "Rota": (14.15, 145.21), "Saipan": (15.18, 145.75)}}
# other islands near the drawn circles, used only to name unpaired circles (approximate centres)
GAZETTEER = {"Guam": (13.44, 144.79), "Ngulu": (8.30, 137.48), "Sorol": (8.13, 140.39), "Eauripik": (6.69, 143.04),
             "Elato": (7.50, 146.17), "Lamotrek": (7.47, 146.37), "Pulo Anna": (4.65, 131.96), "Losap": (6.88, 152.73),
             "Satawan (Mortlocks)": (5.33, 153.73), "Pingelap": (6.21, 160.70), "Kosrae": (5.32, 162.98)}
NEAR, FAR = 8.0, 24.0               # px; 1 degree is about 8.5 px in this frame
LEGEND = (250, 0, 431, 48)
TYPE = {"volcanic": "high", "atoll": "atoll"}

def georef():
    A = np.array([[lon, lat, 1.0] for _, _, lat, lon in CONTROL.values()])
    bx = np.array([v[0] for v in CONTROL.values()]); by = np.array([v[1] for v in CONTROL.values()])
    cx = np.linalg.lstsq(A, bx, rcond=None)[0]; cy = np.linalg.lstsq(A, by, rcond=None)[0]
    rms = float(np.sqrt(((A @ cx - bx) ** 2 + (A @ cy - by) ** 2).mean()))
    return (lambda lat, lon: (float(cx @ [lon, lat, 1.0]), float(cy @ [lon, lat, 1.0]))), rms

def figure_image(doc, xref):
    pix = fitz.Pixmap(doc, xref)
    if pix.n - pix.alpha >= 4: pix = fitz.Pixmap(fitz.csRGB, pix)
    data = pix.tobytes("png"); return Image.open(io.BytesIO(data)), hashlib.sha256(data).hexdigest()

def hough(img, radii=(4.0, 4.5, 5.0, 5.5), thr=0.55):
    a = np.asarray(img.convert("RGB")).astype(int); H, W = a.shape[:2]
    sat = a.max(2) - a.min(2); m = sat > 22
    m[LEGEND[1]:LEGEND[3], LEGEND[0]:LEGEND[2]] = False
    ys, xs = np.where(m); angs = np.linspace(0, 2 * math.pi, 48, endpoint=False); best = None
    for r in radii:
        acc = np.zeros((H, W))
        for y, x in zip(ys, xs):
            cx = np.round(x - r * np.cos(angs)).astype(int); cy = np.round(y - r * np.sin(angs)).astype(int)
            ok = (cx >= 0) & (cx < W) & (cy >= 0) & (cy < H)
            for yy, xx in set(zip(cy[ok], cx[ok])): acc[yy, xx] += 1
        acc /= 2 * math.pi * r; best = acc if best is None else np.maximum(best, acc)
    peaks = []
    for y, x in sorted(zip(*np.where(best >= thr)), key=lambda p: -best[p]):
        if all(math.hypot(x - p[0], y - p[1]) >= 6 for p in peaks): peaks.append((int(x), int(y), round(float(best[y, x]), 2)))
    return peaks

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("pdf"); ap.add_argument("--detect", action="store_true"); ap.add_argument("--overlay")
    a = ap.parse_args(); proj, rms = georef(); doc = fitz.open(a.pdf)
    print(f"georeference rms {rms:.2f} px (about {rms / 8.5:.2f} degrees)")
    langs = {r["ID"]: r for r in csv.DictReader(open(CLDF / "languages.csv", encoding="utf-8"))}
    forms = list(csv.DictReader(open(CLDF / "forms.csv", encoding="utf-8")))
    circles = list(csv.DictReader(open(HERE / "set_figure_circles.csv", encoding="utf-8")))
    out = []
    for fig, (pno, xref, st) in FIGURES.items():
        img, sha = figure_image(doc, xref); W, H = img.size
        if a.detect: print(fig, hough(img)); continue
        rows = {}
        for f in forms:
            if f["Set"] == st: rows.setdefault(f["Language_ID"], set()).add(f["Row_ID"])
        # places sharing one position (e.g. Woleai and "Woleai Area") pair with the same circle
        groups = {}
        for lid in rows:
            l = langs[lid]; key = (round(float(l["Latitude"]), 2), round(float(l["Longitude"]), 2))
            groups.setdefault(key, []).append(lid)
        places = []
        for key, lids in groups.items():
            pts = list(REGION_MEMBERS.get(lids[0], {}).values()) or [key]
            places.append((lids, [proj(lat, lon) for lat, lon in pts]))
        inside = [p for p in places if any(0 <= x < W and 0 <= y < H for x, y in p[1])]
        circ = [c for c in circles if c["figure"] == fig]
        D = np.array([[min(math.hypot(float(c["px_x"]) - x, float(c["px_y"]) - y) for x, y in p[1]) for c in circ] for p in inside]) if inside and circ else np.zeros((0, 0))
        pr, pc = linear_sum_assignment(D) if D.size else ([], [])
        paired_p, paired_c = {}, {}
        for i, j in zip(pr, pc):
            if D[i, j] <= FAR: paired_p[i] = j; paired_c[j] = i
        def row(lids, c, dist, status, note=""):
            l = langs[lids[0]] if lids else {}
            dt = l.get("Island_Type", ""); lt = c["legend_type"] if c else ""
            tcmp = "" if not (c and lids) else ("same" if TYPE.get(lt) == dt else f"figure {lt}, data {dt or 'unspecified'}")
            out.append({"figure": fig, "set": st, "places": "; ".join(lids), "table5_rows": "; ".join(sorted(set().union(*[rows[x] for x in lids]))) if lids else "",
                        "circle": c["circle"] if c else "", "circle_px": f'{c["px_x"]},{c["px_y"]}' if c else "",
                        "distance_deg": "" if dist is None else round(dist / 8.5, 2), "status": status,
                        "legend_type": lt, "data_island_type": dt, "island_type_check": tcmp,
                        "note": note or (c["reading_note"] if c else ""), "image_sha256": sha, "georef_rms_px": round(rms, 2)})
        for i, (lids, pts) in enumerate(inside):
            if i in paired_p:
                j = paired_p[i]; d = float(D[i, j])
                row(lids, circ[j], d, "match" if d <= NEAR else "displaced")
            else:
                row(lids, None, None, "in_table5_not_circled")
        for j, c in enumerate(circ):
            if j in paired_c: continue
            x, y = float(c["px_x"]), float(c["px_y"])
            cands = {**{langs[k]["Place_Name"]: (float(langs[k]["Latitude"]), float(langs[k]["Longitude"])) for k in langs}, **GAZETTEER}
            near = sorted((math.hypot(x - proj(*v)[0], y - proj(*v)[1]), k) for k, v in cands.items())[:2]
            row([], c, None, "circled_not_in_set", f'{c["reading_note"]}; nearest: ' + ", ".join(f"{k} ({d / 8.5:.1f} deg)" for d, k in near))
        for lids, pts in places:
            if (lids, pts) not in inside: row(lids, None, None, "outside_drawn_area")
        if a.overlay:
            od = Path(a.overlay); od.mkdir(parents=True, exist_ok=True)
            big = img.convert("RGB").resize((W * 4, H * 4), Image.LANCZOS); d = ImageDraw.Draw(big)
            for lids, pts in inside:
                for x, y in pts: d.rectangle([x * 4 - 3, y * 4 - 3, x * 4 + 3, y * 4 + 3], outline="black", width=2); d.text((x * 4 + 5, y * 4 + 4), lids[0][:12], fill="black")
            for r in out:
                if r["figure"] == fig and r["circle_px"]:
                    x, y = (float(v) * 4 for v in r["circle_px"].split(","))
                    col = {"match": "green", "displaced": "blue", "circled_not_in_set": "red"}[r["status"]]
                    d.ellipse([x - 22, y - 22, x + 22, y + 22], outline=col, width=2)
            big.save(od / f"{fig}_overlay.png")
    if a.detect: return
    with open(HERE / "set_figures_comparison.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
    from collections import Counter
    for fig in FIGURES: print(fig, dict(Counter(r["status"] for r in out if r["figure"] == fig)))

if __name__ == "__main__":
    main()
