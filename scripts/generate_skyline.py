#!/usr/bin/env python3
"""Generate a bespoke SW>IN 3D Isometric Crimson Contribution Skyline SVG."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta
from html import escape

USERNAME = os.environ.get("GH_USERNAME", "AryanKumarSwain")
OUT_PATH = os.environ.get("OUT_PATH", "assets/contrib-skyline.svg")
GH_PAT = os.environ.get("GH_PAT", "").strip()

GRAPHQL_LEVEL_MAP = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}

# 5-tier Obsidian -> Crimson Neon palette: (top, left, right)
PALETTE = {
    0: ("#17171F", "#121218", "#0E0E14"),
    1: ("#881337", "#5A0B24", "#3B0617"),
    2: ("#BE123C", "#881337", "#540B21"),
    3: ("#F43F5E", "#BE123C", "#7A0D2E"),
    4: ("#FDA4AF", "#F43F5E", "#BE123C"),
}


def fetch_contributions_graphql(username: str, token: str) -> list[dict]:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            weeks {
              contributionDays {
                date
                weekday
                contributionCount
                contributionLevel
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "SWIN-Contrib-Skyline/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if data.get("errors"):
        raise RuntimeError(f"GraphQL error: {data['errors']}")

    weeks = (
        data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    )
    days: list[dict] = []
    for week_idx, week in enumerate(weeks):
        for d in week["contributionDays"]:
            days.append(
                {
                    "date": d["date"],
                    "week": week_idx,
                    "dow": int(d["weekday"]),
                    "level": GRAPHQL_LEVEL_MAP.get(d["contributionLevel"], 0),
                    "count": int(d["contributionCount"]),
                }
            )
    days.sort(key=lambda d: d["date"])
    return days


def fetch_contributions(username: str) -> tuple[list[dict], bool]:
    if GH_PAT:
        return fetch_contributions_graphql(username, GH_PAT), True
    url = f"https://github.com/users/{username}/contributions"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "SWIN-Contrib-Skyline/1.0",
            "Accept": "text/html",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("utf-8", errors="replace")

    # Map tooltip id ("contribution-day-component-DOW-WEEK") -> exact count
    counts: dict[str, int] = {}
    for m in re.finditer(
        r'<tool-tip[^>]*for="(contribution-day-component-\d+-\d+)"[^>]*>(.*?)</tool-tip>',
        html,
        re.DOTALL,
    ):
        comp_id, text = m.group(1), re.sub(r"<[^>]+>", "", m.group(2)).strip()
        if text.lower().startswith("no contribution"):
            counts[comp_id] = 0
        else:
            num = re.search(r"(\d[\d,]*)", text)
            counts[comp_id] = int(num.group(1).replace(",", "")) if num else 0

    days: list[dict] = []
    # Match each day <td> cell (attribute order may vary)
    for m in re.finditer(r"<td\b[^>]*class=\"ContributionCalendar-day\"[^>]*>", html):
        tag = m.group(0)
        date_m = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', tag)
        level_m = re.search(r'data-level="(\d)"', tag)
        id_m = re.search(r'id="(contribution-day-component-(\d+)-(\d+))"', tag)
        if not (date_m and level_m and id_m):
            continue
        comp_id = id_m.group(1)
        dow = int(id_m.group(2))
        week = int(id_m.group(3))
        date_str = date_m.group(1)
        level = max(0, min(4, int(level_m.group(1))))
        count = counts.get(comp_id, 0)
        if count == 0 and level > 0:
            count = level
        days.append(
            {
                "date": date_str,
                "week": week,
                "dow": dow,
                "level": level,
                "count": count,
            }
        )

    days.sort(key=lambda d: d["date"])
    return days, False


def compute_stats(days: list[dict]) -> dict:
    total = sum(d["count"] for d in days)
    active_days = sum(1 for d in days if d["count"] > 0)
    peak = max(days, key=lambda d: d["count"], default={"count": 0, "date": ""})

    # Longest streak
    longest = 0
    run = 0
    prev_dt = None
    for d in days:
        dt = datetime.strptime(d["date"], "%Y-%m-%d").date()
        if d["count"] > 0:
            if prev_dt and (dt - prev_dt) == timedelta(days=1):
                run += 1
            else:
                run = 1
            longest = max(longest, run)
        else:
            run = 0
        prev_dt = dt

    # Current streak (walk backwards from latest day; allow today to be 0 if yesterday > 0)
    current = 0
    if days:
        idx = len(days) - 1
        if days[idx]["count"] == 0 and idx > 0 and days[idx - 1]["count"] > 0:
            idx -= 1
        while idx >= 0 and days[idx]["count"] > 0:
            current += 1
            if idx > 0:
                d_cur = datetime.strptime(days[idx]["date"], "%Y-%m-%d").date()
                d_prev = datetime.strptime(days[idx - 1]["date"], "%Y-%m-%d").date()
                if (d_cur - d_prev) != timedelta(days=1):
                    break
            idx -= 1

    peak_label = "—"
    if peak["count"] > 0 and peak["date"]:
        peak_dt = datetime.strptime(peak["date"], "%Y-%m-%d")
        peak_label = f"{peak['count']} · {peak_dt.strftime('%b %d')}"

    return {
        "total": total,
        "active_days": active_days,
        "peak_label": peak_label,
        "peak_count": peak["count"],
        "peak_date": peak["date"],
        "longest": longest,
        "current": current,
    }


def fmt_pt(x: float, y: float) -> str:
    return f"{x:.1f},{y:.1f}"


def render_svg(days: list[dict], stats: dict, username: str, include_private: bool = False) -> str:
    W, H = 1200, 480
    max_week = max((d["week"] for d in days), default=52)
    max_count = max(1, stats["peak_count"])

    # Sleek wide-angle isometric tile dimensions (fits 53x7 + tall towers inside 1200x480)
    dx = 17.6   # X step per week
    dy = 3.5    # Y step per week (low cinematic perspective)
    sx = -17.6  # X step per day-of-week
    sy = 3.5    # Y step per day-of-week

    # Scale bar slightly smaller than tile for crisp dark alleyways between towers
    f = 0.80

    # Compute base center to balance the entire isometric slab inside the canvas
    cx_min = min(w * dx + r * sx for w in (0, max_week) for r in (0, 6))
    cx_max = max(w * dx + r * sx for w in (0, max_week) for r in (0, 6))
    cy_min = min(w * dy + r * sy for w in (0, max_week) for r in (0, 6))
    cy_max = max(w * dy + r * sy for w in (0, max_week) for r in (0, 6))

    origin_x = (W / 2) - (cx_min + cx_max) / 2
    origin_y = 244 - (cy_min + cy_max) / 2

    def iso(w: float, r: float, z: float = 0.0) -> tuple[float, float]:
        return (origin_x + w * dx + r * sx, origin_y + w * dy + r * sy - z)

    # Isometric base plinth (slab under the whole 53x7 grid)
    pad = 1.0
    p_top = iso(-pad, -pad, -3)
    p_right = iso(max_week + pad, -pad, -3)
    p_bot = iso(max_week + pad, 6 + pad, -3)
    p_left = iso(-pad, 6 + pad, -3)
    slab_d = 14
    base_svg = [
        f'<polygon points="{fmt_pt(*p_top)} {fmt_pt(*p_right)} {fmt_pt(*p_bot)} {fmt_pt(*p_left)}" fill="#0F0F15" stroke="#27272A" stroke-width="1"/>',
        f'<polygon points="{fmt_pt(*p_left)} {fmt_pt(*p_bot)} {fmt_pt(p_bot[0], p_bot[1] + slab_d)} {fmt_pt(p_left[0], p_left[1] + slab_d)}" fill="#0B0B10" stroke="#1F1F26" stroke-width="0.8"/>',
        f'<polygon points="{fmt_pt(*p_bot)} {fmt_pt(*p_right)} {fmt_pt(p_right[0], p_right[1] + slab_d)} {fmt_pt(p_bot[0], p_bot[1] + slab_d)}" fill="#08080C" stroke="#1F1F26" stroke-width="0.8"/>',
        # Crimson trim line along front-left & front-right bottom edge
        f'<polyline points="{fmt_pt(*p_left)} {fmt_pt(*p_bot)} {fmt_pt(*p_right)}" fill="none" stroke="#E11D48" stroke-opacity="0.45" stroke-width="1.2"/>',
    ]

    # Month markers along front-left edge (clear of all towers!)
    month_labels: list[str] = []
    seen_months: set[tuple[int, int]] = set()
    for d in days:
        if d["dow"] != 6:
            continue
        dt = datetime.strptime(d["date"], "%Y-%m-%d")
        key = (dt.year, dt.month)
        if key in seen_months:
            continue
        seen_months.add(key)
        mx, my = iso(d["week"], 8.5, -14)
        if 80 < mx < W - 80:
            month_labels.append(
                f'<text x="{mx:.1f}" y="{my:.1f}" class="mono" font-size="9" letter-spacing="0.8" fill="#52525B" text-anchor="middle">{dt.strftime("%b").upper()}</text>'
            )

    # Sort back-to-front by (week + dow) for proper isometric occlusion
    ordered = sorted(days, key=lambda d: (d["week"] + d["dow"], d["week"], d["dow"]))
    bars_svg: list[str] = []
    peak_beacon: str = ""

    for d in ordered:
        w, r, lvl, cnt = d["week"], d["dow"], d["level"], d["count"]
        if cnt == 0:
            h = 3.0
        else:
            # Smooth non-linear extrusion so both low & peak days read dramatically
            norm = (cnt / max_count) ** 0.68
            h = 10.0 + norm * 102.0

        top_c, left_c, right_c = PALETTE[lvl]
        w0, w1 = w - f / 2, w + f / 2
        r0, r1 = r - f / 2, r + f / 2

        # Base & top corners
        t0 = iso(w0, r0, h)
        t1 = iso(w1, r0, h)
        t2 = iso(w1, r1, h)
        t3 = iso(w0, r1, h)

        b1 = iso(w1, r0, 0)
        b2 = iso(w1, r1, 0)
        b3 = iso(w0, r1, 0)

        is_peak = cnt > 0 and d["date"] == stats["peak_date"] and lvl >= 3
        stroke_col = "#09090D"
        sw = "0.55"

        parts = [
            f'<polygon points="{fmt_pt(*t3)} {fmt_pt(*t2)} {fmt_pt(*b2)} {fmt_pt(*b3)}" fill="{left_c}" stroke="{stroke_col}" stroke-width="{sw}"/>',
            f'<polygon points="{fmt_pt(*t2)} {fmt_pt(*t1)} {fmt_pt(*b1)} {fmt_pt(*b2)}" fill="{right_c}" stroke="{stroke_col}" stroke-width="{sw}"/>',
            f'<polygon points="{fmt_pt(*t0)} {fmt_pt(*t1)} {fmt_pt(*t2)} {fmt_pt(*t3)}" fill="{top_c}" stroke="{stroke_col}" stroke-width="{sw}"/>',
        ]
        # Subtle glowing ridge on tall bars
        if lvl == 4:
            parts.append(
                f'<polygon points="{fmt_pt(*t0)} {fmt_pt(*t1)} {fmt_pt(*t2)} {fmt_pt(*t3)}" fill="#FFFFFF" fill-opacity="0.16"/>'
            )

        if is_peak:
            px, py = iso(w, r, h)
            bars_svg.append(f'<g filter="url(#towerGlow)">{"".join(parts)}</g>')
            peak_beacon = (
                f'<g class="beacon">'
                f'<line x1="{px:.1f}" y1="{py - 4:.1f}" x2="{px:.1f}" y2="{py - 28:.1f}" stroke="#FB7185" stroke-width="1.2" stroke-dasharray="2,2"/>'
                f'<circle cx="{px:.1f}" cy="{py - 31:.1f}" r="3.5" fill="#FDA4AF"/>'
                f'<circle cx="{px:.1f}" cy="{py - 31:.1f}" r="8" fill="#F43F5E" fill-opacity="0.28"/>'
                f'<rect x="{px - 44:.1f}" y="{py - 56:.1f}" width="88" height="20" rx="10" fill="#1E070D" stroke="#F43F5E" stroke-opacity="0.75"/>'
                f'<text x="{px:.1f}" y="{py - 42.5:.1f}" text-anchor="middle" class="mono" font-size="9.5" font-weight="600" fill="#FFE4E6">PEAK · {cnt}</text>'
                f'</g>'
            )
        else:
            bars_svg.append("".join(parts))

    # Year & date span label
    year_span = ""
    if days:
        d0 = datetime.strptime(days[0]["date"], "%Y-%m-%d").strftime("%b %Y").upper()
        d1 = datetime.strptime(days[-1]["date"], "%Y-%m-%d").strftime("%b %Y").upper()
        year_span = f"{d0} — {d1}"

    # 5 bottom KPI columns
    def fmt_days(n: int) -> str:
        return "1 day" if n == 1 else f"{n} days"

    kpis = [
        ("CONTRIBUTIONS", f"{stats['total']:,}", "#FFFFFF"),
        ("PEAK DAY", stats["peak_label"], "#FB7185"),
        ("ACTIVE DAYS", str(stats["active_days"]), "#FFFFFF"),
        ("LONGEST STREAK", fmt_days(stats["longest"]), "#FFFFFF"),
        ("CURRENT STREAK", fmt_days(stats["current"]), "#F43F5E" if stats["current"] > 0 else "#A1A1AA"),
    ]
    kpi_svg: list[str] = []
    col_w = 1088 / len(kpis)
    for i, (label, val, col) in enumerate(kpis):
        x_center = 56 + col_w * (i + 0.5)
        if i > 0:
            div_x = 56 + col_w * i
            kpi_svg.append(
                f'<line x1="{div_x:.1f}" y1="406" x2="{div_x:.1f}" y2="452" stroke="#FFFFFF" stroke-opacity="0.07" stroke-width="1"/>'
            )
        kpi_svg.append(
            f'<text x="{x_center:.1f}" y="421" text-anchor="middle" class="mono" font-size="10" letter-spacing="1.8" fill="#71717A">{escape(label)}</text>'
            f'<text x="{x_center:.1f}" y="446" text-anchor="middle" class="sans" font-size="20" font-weight="700" fill="{col}">{escape(val)}</text>'
        )

    # Legend dots (Less -> More)
    legend_svg = ['<text x="1055" y="382" class="mono" font-size="9.5" fill="#71717A" text-anchor="end">LESS</text>']
    for i in range(5):
        lx = 1064 + i * 15
        legend_svg.append(
            f'<rect x="{lx}" y="373" width="11" height="11" rx="2.5" fill="{PALETTE[i][0]}" stroke="#27272A" stroke-width="0.6"/>'
        )
    legend_svg.append('<text x="1144" y="382" class="mono" font-size="9.5" fill="#71717A">MORE</text>')

    scope_label = "PUBLIC + PRIVATE CONTRIBUTIONS" if include_private else "PUBLIC CONTRIBUTIONS"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="SW>IN 3D Isometric Contribution Skyline for {escape(username)}">
  <defs>
    <linearGradient id="skyBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#060608"/>
      <stop offset="55%" stop-color="#0A0A0E"/>
      <stop offset="100%" stop-color="#13060B"/>
    </linearGradient>
    <radialGradient id="skyGlow" cx="62%" cy="54%" r="38%">
      <stop offset="0%" stop-color="#E11D48" stop-opacity="0.22"/>
      <stop offset="50%" stop-color="#9F1239" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#060608" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="skyTop" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#E11D48" stop-opacity="0"/>
      <stop offset="50%" stop-color="#F43F5E" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#E11D48" stop-opacity="0"/>
    </linearGradient>
    <filter id="towerGlow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="3.5" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <clipPath id="skyClip"><rect width="{W}" height="{H}" rx="18"/></clipPath>
    <style>
      .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
      .sans {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; }}
      @keyframes floatPulse {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.65; }}
      }}
      .beacon {{ animation: floatPulse 2.4s ease-in-out infinite; }}
    </style>
  </defs>

  <g clip-path="url(#skyClip)">
    <rect width="{W}" height="{H}" fill="url(#skyBg)"/>
    <rect width="{W}" height="{H}" fill="url(#skyGlow)"/>
    <rect width="{W}" height="2.5" fill="url(#skyTop)"/>

    <!-- Header bar -->
    <g transform="translate(46, 40)">
      <circle cx="5" cy="-4" r="3.8" fill="#F43F5E" class="beacon"/>
      <text x="18" y="0" class="mono" font-size="11.5" letter-spacing="2.2" fill="#E4E4E7">CONTRIBUTION SKYLINE  ·  3D ACTIVITY MAP</text>
    </g>
    <text x="1154" y="40" text-anchor="end" class="mono" font-size="11.5" letter-spacing="2" fill="#71717A">{escape(year_span)}  ·  SW&gt;IN</text>
    <line x1="46" y1="56" x2="1154" y2="56" stroke="#FFFFFF" stroke-opacity="0.06"/>

    <!-- Isometric 3D skyline -->
    {"".join(base_svg)}
    {"".join(month_labels)}
    {"".join(bars_svg)}
    {peak_beacon}

    <!-- Subtle caption & legend -->
    <text x="56" y="382" class="mono" font-size="9.5" letter-spacing="1.4" fill="#52525B">@{escape(username.upper())} · {scope_label} · AUTO-UPDATED DAILY</text>
    {"".join(legend_svg)}

    <!-- Bottom KPI strip -->
    <line x1="46" y1="396" x2="1154" y2="396" stroke="#FFFFFF" stroke-opacity="0.07"/>
    {"".join(kpi_svg)}
  </g>

  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="18" fill="none" stroke="#27272A" stroke-width="1"/>
</svg>
"""


def main() -> int:
    days, include_private = fetch_contributions(USERNAME)
    if not days:
        print(f"ERROR: No contribution days fetched for {USERNAME}", file=sys.stderr)
        return 1
    stats = compute_stats(days)
    svg = render_svg(days, stats, USERNAME, include_private=include_private)
    os.makedirs(os.path.dirname(OUT_PATH) or ".", exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(svg)
    mode = "graphql(public+private)" if include_private else "public-html"
    print(f"Generated {OUT_PATH} [{mode}]: total={stats['total']} active={stats['active_days']} peak={stats['peak_label']} longest={stats['longest']} current={stats['current']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
