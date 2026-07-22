#!/usr/bin/env python3
"""Build the Light Our Sky constellation dataset from a Little Green Light export.

Reads the LGL constituent export (xlsx), scrubs it, assigns every donor to a
giving-tier constellation with a stable position in the sky, and writes:

  1. data/light-our-sky/constellation-data.json  (the canonical dataset)
  2. Optionally injects the same JSON between the LYS-DATA markers in the
     "Light Our Sky" WordPress page file so the page ships self-contained.

Usage:
    python3 scripts/build_constellation_data.py path/to/export.xlsx \
        [--out data/light-our-sky/constellation-data.json] \
        [--inject "LYG-website-main/Light Our Sky"]

Privacy rules baked in (change here if the org's policy changes):
  * Exact dollar amounts are never written to the output. Donors are grouped
    into named tiers only, like a printed donor wall.
  * Donors marked Anonymous are listed as "Anonymous Friend" with no employer.
  * The LGL constituent ID is replaced by a short one-way hash.
  * Contacts with no giving history ($0 all-time) are excluded entirely.
"""

import argparse
import hashlib
import json
import math
import random
import re
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------------------
# Tier / constellation definitions (order matters: highest tier first).
# Each donor lands in the first tier whose minimum their all-time giving meets.
# ---------------------------------------------------------------------------
TIERS = [
    {
        "id": "polaris",
        "name": "North Star Circle",
        "constellation": "Polaris & the Little Dipper",
        "label": "$10,000+",
        "min": 10000,
        "color": "#ffe9a8",
        "glow": "#f5b53f",
        "size": 5,
        "description": "Our guiding lights — the givers whose generosity steers everything we do.",
    },
    {
        "id": "andromeda",
        "name": "Andromeda",
        "constellation": "Andromeda",
        "label": "$2,500 – $9,999",
        "min": 2500,
        "color": "#ffd98a",
        "glow": "#f5b53f",
        "size": 4,
        "description": "A galaxy of champions lighting the way for LGBTQIA+ youth.",
    },
    {
        "id": "cassiopeia",
        "name": "Cassiopeia",
        "constellation": "Cassiopeia",
        "label": "$1,000 – $2,499",
        "min": 1000,
        "color": "#ffc3e0",
        "glow": "#ff8fc6",
        "size": 4,
        "description": "Royalty of the night sky — bold, unmistakable support.",
    },
    {
        "id": "ursa-major",
        "name": "Ursa Major",
        "constellation": "Ursa Major (the Big Dipper)",
        "label": "$500 – $999",
        "min": 500,
        "color": "#b9e8ff",
        "glow": "#41bdea",
        "size": 3,
        "description": "The Great Bear — steady strength our youth can always find.",
    },
    {
        "id": "cygnus",
        "name": "Cygnus",
        "constellation": "Cygnus (the Swan)",
        "label": "$250 – $499",
        "min": 250,
        "color": "#7fe3e2",
        "glow": "#28c2c1",
        "size": 3,
        "description": "The Swan in flight — grace that carries our programs forward.",
    },
    {
        "id": "aquila",
        "name": "Aquila",
        "constellation": "Aquila (the Eagle)",
        "label": "$100 – $249",
        "min": 100,
        "color": "#c9b8ff",
        "glow": "#9d7bff",
        "size": 2,
        "description": "The Eagle — lifting young people higher, gift by gift.",
    },
    {
        "id": "lyra",
        "name": "Lyra",
        "constellation": "Lyra (the Lyre)",
        "label": "$50 – $99",
        "min": 50,
        "color": "#9ad0ff",
        "glow": "#41bdea",
        "size": 2,
        "description": "The Lyre — every gift a note in the song of our community.",
    },
    {
        "id": "phoenix",
        "name": "Phoenix",
        "constellation": "Phoenix",
        "label": "Up to $49",
        "min": 0.01,
        "color": "#e8e6f5",
        "glow": "#b9b3d9",
        "size": 1,
        "description": "The Phoenix rising — a whole sky's worth of everyday generosity.",
    },
]

# ---------------------------------------------------------------------------
# Sky layout. Coordinate space is 1000 x 620 (the page scales responsively).
# Each constellation gets a center, a scatter radius for its member stars, and
# a simplified star pattern (normalized 0..1 coords + line pairs). The top
# donors of each tier are pinned to the pattern nodes, so the constellation
# outline is literally drawn by its biggest givers.
# ---------------------------------------------------------------------------
SKY = {
    "polaris": {
        "center": (500, 78),
        "scatter": (150, 46),
        "scale": (150, 62),
        "nodes": [(0.5, 0.05), (0.42, 0.25), (0.35, 0.45), (0.30, 0.68),
                  (0.16, 0.80), (0.12, 1.0), (0.27, 0.95)],
        "lines": [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 3)],
    },
    "cassiopeia": {
        "center": (168, 152),
        "scatter": (120, 56),
        "scale": (190, 62),
        "nodes": [(0.0, 0.62), (0.24, 0.05), (0.48, 0.48), (0.72, 0.0), (1.0, 0.42)],
        "lines": [(0, 1), (1, 2), (2, 3), (3, 4)],
    },
    "andromeda": {
        "center": (830, 150),
        "scatter": (120, 58),
        "scale": (190, 90),
        "nodes": [(0.0, 1.0), (0.24, 0.68), (0.5, 0.46), (0.76, 0.22),
                  (1.0, 0.0), (0.42, 0.88), (0.68, 0.62)],
        "lines": [(0, 1), (1, 2), (2, 3), (3, 4), (1, 5), (2, 6)],
    },
    "ursa-major": {
        "center": (168, 340),
        "scatter": (130, 62),
        "scale": (210, 84),
        "nodes": [(0.0, 0.30), (0.17, 0.14), (0.36, 0.10), (0.52, 0.24),
                  (0.74, 0.20), (0.78, 0.62), (0.54, 0.66)],
        "lines": [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 3)],
    },
    "cygnus": {
        "center": (500, 318),
        "scatter": (140, 70),
        "scale": (200, 130),
        "nodes": [(0.5, 0.0), (0.5, 0.36), (0.5, 0.70), (0.5, 1.0),
                  (0.06, 0.52), (0.28, 0.44), (0.72, 0.44), (0.94, 0.52)],
        "lines": [(0, 1), (1, 2), (2, 3), (4, 5), (5, 1), (1, 6), (6, 7)],
    },
    "aquila": {
        "center": (832, 340),
        "scatter": (125, 64),
        "scale": (170, 110),
        "nodes": [(0.5, 0.0), (0.32, 0.24), (0.68, 0.24), (0.10, 0.55),
                  (0.90, 0.52), (0.5, 1.0)],
        "lines": [(1, 0), (0, 2), (1, 3), (2, 4), (3, 5), (4, 5)],
    },
    "lyra": {
        "center": (318, 486),
        "scatter": (135, 56),
        "scale": (120, 100),
        "nodes": [(0.5, 0.0), (0.36, 0.32), (0.62, 0.38), (0.30, 0.86), (0.56, 0.94)],
        "lines": [(0, 1), (1, 2), (1, 3), (3, 4), (4, 2)],
    },
    "phoenix": {
        "center": (660, 508),
        "scatter": (300, 62),   # wide band — this is the biggest tier
        "scale": (150, 100),
        "nodes": [(0.5, 0.0), (0.28, 0.28), (0.72, 0.28), (0.05, 0.60),
                  (0.95, 0.56), (0.40, 0.62), (0.60, 0.64), (0.5, 1.0)],
        "lines": [(0, 1), (0, 2), (1, 3), (2, 4), (1, 5), (2, 6), (5, 7), (6, 7)],
    },
}

SKY_W, SKY_H = 1000, 620

ORG_KEYWORDS = re.compile(
    r"\b(foundation|corporat|company|inc\b|llc|fund\b|funds\b|church|school|"
    r"university|college|league|bank|society|associat|committee|council|"
    r"center|centre|charit|trust|group\b|club\b|govern|metro|united way|"
    r"ministr|coalition|network|alliance|services|enterprises|industries|"
    r"partners|holdings|brewing|distill)", re.I)


def clean_name_part(raw) -> str:
    """Drop junk tokens (things like '#4' or bare numbers) from a name part."""
    if raw is None or (isinstance(raw, float) and math.isnan(raw)):
        return ""
    tokens = str(raw).strip().split()
    kept = [t for t in tokens if not re.fullmatch(r"[#\d\W]+", t)]
    return " ".join(kept).strip()


def parse_gift_count(summary) -> int:
    m = re.match(r"Gifts:\s*([\d,]+)", str(summary or ""))
    return int(m.group(1).replace(",", "")) if m else 1


def parse_gift_year(raw):
    """Return the recorded gift year if it is plausible, else None."""
    if raw is None or (isinstance(raw, float) and math.isnan(raw)):
        return None
    try:
        year = pd.to_datetime(raw, errors="coerce").year
    except Exception:
        return None
    if year is None or math.isnan(year):
        return None
    year = int(year)
    current = datetime.now().year
    return year if 1990 <= year <= current else None


def short_id(constituent_id) -> str:
    return "s" + hashlib.sha1(f"lyg-lys-{constituent_id}".encode()).hexdigest()[:8]


def build(xlsx_path: Path):
    df = pd.read_excel(xlsx_path)
    df = df[df["TG Amount"] > 0].copy()

    stars = []
    for _, row in df.iterrows():
        first = clean_name_part(row.get("First Name"))
        last = clean_name_part(row.get("Last Name"))
        employer = clean_name_part(row.get("Employer/Organization"))
        anon = str(row.get("Anonymous?", "No")).strip().lower() == "yes"

        if "test account" in f"{first} {last}".lower():
            continue

        if first or last:
            name = f"{first} {last}".strip()
            is_org = bool(ORG_KEYWORDS.search(name)) and not last
        elif employer:
            name, is_org = employer, True
        else:
            name, is_org = "Friend of LYG", False

        # Some records are literally named "Anonymous" / "Anonymous Donor"
        # without the Anonymous flag — treat them as anonymous too.
        if anon or re.fullmatch(r"anonymous( donor| friend)?", name, re.I):
            name, is_org, anon = "Anonymous Friend", False, True

        amount = float(row["TG Amount"])
        tier = next(t for t in TIERS if amount >= t["min"])

        stars.append({
            "id": short_id(row["LGL Constituent ID"]),
            "name": name,
            "tier": tier["id"],
            "org": is_org,
            "anon": anon,
            "gifts": parse_gift_count(row.get("Giving Summary (all time)")),
            "years": int(row.get("Consecutive Years of Giving") or 0),
            "since": parse_gift_year(row.get("Gift date")),
            "_amount": amount,  # internal only — used for ranking, then dropped
        })

    # The LGL export contains duplicate constituent records for the same
    # person/org (e.g. one donor split across 7 records). Merge non-anonymous
    # stars that share an identical display name: sum giving and gift counts,
    # keep the best loyalty streak and earliest gift year. Anonymous and
    # unnamed donors are never merged — each is a distinct star.
    merged, by_name = [], {}
    for star in stars:
        key = star["name"].lower()
        if star["anon"] or star["name"] == "Friend of LYG":
            merged.append(star)
            continue
        if key in by_name:
            keep = by_name[key]
            keep["_amount"] += star["_amount"]
            keep["gifts"] += star["gifts"]
            keep["years"] = max(keep["years"], star["years"])
            keep["since"] = min(filter(None, [keep["since"], star["since"]]), default=None)
            keep["tier"] = next(t for t in TIERS if keep["_amount"] >= t["min"])["id"]
        else:
            by_name[key] = star
            merged.append(star)
    stars = merged

    # Rank within each tier by amount (never published), then lay out the sky.
    for tier in TIERS:
        members = [s for s in stars if s["tier"] == tier["id"]]
        members.sort(key=lambda s: (-s["_amount"], s["name"]))
        layout = SKY[tier["id"]]
        cx, cy = layout["center"]
        sx, sy = layout["scale"]
        nodes = layout["nodes"]
        n_nodes = len(nodes)

        for rank, star in enumerate(members):
            star["rank"] = rank + 1
            if rank < n_nodes:
                nx, ny = nodes[rank]
                x = cx + (nx - 0.5) * sx
                y = cy + (ny - 0.5) * sy
                star["node"] = rank
            else:
                rng = random.Random(star["id"])
                rx, ry = layout["scatter"]
                x = cx + rng.gauss(0, rx / 2.2)
                y = cy + rng.gauss(0, ry / 2.2)
                x = min(max(x, 18), SKY_W - 18)
                y = min(max(y, 16), SKY_H - 14)
            star["x"] = round(x, 1)
            star["y"] = round(y, 1)
            star["size"] = tier["size"]

    # Stars are ordered by tier, then by giving rank within the tier, so array
    # order encodes rank without publishing amounts. Default values are omitted
    # to keep the payload small (the page re-applies them): org/anon false,
    # gifts 1, years 0, since null.
    # The export's gift-date column is a single date of unclear provenance;
    # when it contradicts a donor's consecutive-years streak, trust the streak
    # and drop the year rather than display something impossible.
    now_year = datetime.now().year
    for s in stars:
        if s["since"] and s["years"] and s["since"] > now_year - s["years"] + 1:
            s["since"] = None

    stars.sort(key=lambda s: (next(i for i, t in enumerate(TIERS) if t["id"] == s["tier"]), s["rank"]))
    for s in stars:
        del s["_amount"]
        del s["rank"]
        del s["size"]
        for key, default in (("org", False), ("anon", False), ("gifts", 1), ("years", 0)):
            if s[key] == default:
                del s[key]
        if s["since"] is None:
            del s["since"]

    constellations = []
    for tier in TIERS:
        layout = SKY[tier["id"]]
        members = [s for s in stars if s["tier"] == tier["id"]]
        node_ids = [s["id"] for s in members if "node" in s]
        constellations.append({
            "id": tier["id"],
            "name": tier["name"],
            "constellation": tier["constellation"],
            "label": tier["label"],
            "color": tier["color"],
            "glow": tier["glow"],
            "description": tier["description"],
            "count": len(members),
            "labelPos": [layout["center"][0], layout["center"][1] - layout["scale"][1] / 2 - 18],
            "lines": [[a, b] for a, b in layout["lines"]
                      if a < len(node_ids) and b < len(node_ids)],
        })

    return {
        "meta": {
            "campaign": "Light Our Sky",
            "year": 2026,
            "givebutterWidgetId": "prWxRG",
            "generated": datetime.now().strftime("%Y-%m-%d"),
            "sky": {"width": SKY_W, "height": SKY_H},
            "totalStars": len(stars),
            "note": "Donor recognition data. Tiers reflect all-time giving; exact amounts are intentionally omitted.",
        },
        "constellations": constellations,
        "stars": stars,
    }


def inject(page_path: Path, payload: str):
    text = page_path.read_text(encoding="utf-8")
    start, end = "/* LYS-DATA-START */", "/* LYS-DATA-END */"
    i, j = text.find(start), text.find(end)
    if i == -1 or j == -1:
        sys.exit(f"Markers not found in {page_path}")
    text = text[: i + len(start)] + "\n" + payload + "\n" + text[j:]
    page_path.write_text(text, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("xlsx", type=Path)
    ap.add_argument("--out", type=Path, default=Path("data/light-our-sky/constellation-data.json"))
    ap.add_argument("--inject", type=Path, default=None,
                    help="Page file whose LYS-DATA block should be refreshed")
    args = ap.parse_args()

    data = build(args.xlsx)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {args.out} — {data['meta']['totalStars']} stars")
    for c in data["constellations"]:
        print(f"  {c['name']:<20} {c['label']:<18} {c['count']:>5} stars")

    if args.inject:
        inject(args.inject, json.dumps(data, separators=(",", ":"), ensure_ascii=False))
        print(f"Refreshed inline data in {args.inject}")


if __name__ == "__main__":
    main()
