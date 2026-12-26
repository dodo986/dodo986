#!/usr/bin/env python3
"""Generate assets/nhk-spread.svg with live GitHub stats for dodo986."""

from __future__ import annotations

import base64
import glob
import json
import os
import re
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTCollection, TTFont

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "assets" / "src"
OUT_SVG = ROOT / "assets" / "nhk-spread.svg"
USERNAME = os.environ.get("GITHUB_USERNAME", "dodo986")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()

UA = "dodo986-profile-readme-generator/1.0"

_FONT_CACHE: dict[tuple[str, int], dict] = {}


def find_font(candidates: list[str]) -> str:
    search_dirs = [
        "/usr/share/fonts/gsfonts",
        "/usr/share/fonts/opentype/urw-base35",
        "/usr/share/fonts/type1/urw-base35",
        "/usr/share/fonts/urw-base35",
        "/usr/share/fonts",
    ]
    for name in candidates:
        for base in search_dirs:
            direct = Path(base) / name
            if direct.is_file():
                return str(direct)
        for base in search_dirs:
            hits = glob.glob(f"{base}/**/{name}", recursive=True)
            if hits:
                return hits[0]
    raise FileNotFoundError(f"Could not locate any of fonts: {candidates}")


FONT_GEO_DEMI = find_font(["URWGothic-Demi.otf", "URWGothic-Demi.t1", "DejaVuSans-Bold.ttf"])
FONT_COND_BOLD = find_font(["NimbusSansNarrow-Bold.otf", "LiberationSansNarrow-Bold.ttf", "DejaVuSans-Bold.ttf"])
FONT_COND_REG = find_font(["NimbusSansNarrow-Regular.otf", "LiberationSansNarrow-Regular.ttf", "DejaVuSans.ttf"])


def load_font(path: str, font_index: int = 0) -> dict:
    key = (path, font_index)
    if key not in _FONT_CACHE:
        font = TTCollection(path).fonts[font_index] if path.lower().endswith(".ttc") else TTFont(path)
        _FONT_CACHE[key] = {
            "cmap": font.getBestCmap(),
            "glyphSet": font.getGlyphSet(),
            "hmtx": font["hmtx"].metrics,
            "upem": font["head"].unitsPerEm,
        }
    return _FONT_CACHE[key]


def measure_text(text: str, font_path: str, size: float, tracking: float = 0.0, font_index: int = 0) -> float:
    f = load_font(font_path, font_index)
    scale = size / f["upem"]
    x = 0.0
    for ch in text:
        gname = f["cmap"].get(ord(ch))
        if not gname:
            x += size * 0.5 + tracking
            continue
        adv, _ = f["hmtx"].get(gname, (f["upem"] * 0.5, 0))
        x += adv * scale + tracking
    return x - tracking if text else 0.0


def truncate_text(text: str, font_path: str, size: float, max_w: float, tracking: float = 0.0) -> str:
    clean = re.sub(r"[^\x20-\x7E]", "", text or "").strip()
    if measure_text(clean, font_path, size, tracking) <= max_w:
        return clean
    while len(clean) > 3 and measure_text(clean + "...", font_path, size, tracking) > max_w:
        clean = clean[:-1].rstrip()
    return clean + "..."


def text_to_paths(
    text: str,
    x: float,
    y: float,
    font_path: str,
    size: float,
    fill: str = "#17181C",
    tracking: float = 0.0,
    align: str = "left",
    opacity: str | None = None,
) -> tuple[str, float]:
    f = load_font(font_path, 0)
    scale = size / f["upem"]
    total_w = measure_text(text, font_path, size, tracking)
    if align == "center":
        cur_x = x - total_w / 2.0
    elif align == "right":
        cur_x = x - total_w
    else:
        cur_x = x

    paths = []
    for ch in text:
        gname = f["cmap"].get(ord(ch))
        if not gname:
            cur_x += size * 0.5 + tracking
            continue
        adv, _ = f["hmtx"].get(gname, (f["upem"] * 0.5, 0))
        glyph = f["glyphSet"].get(gname)
        if glyph is not None:
            pen = SVGPathPen(f["glyphSet"])
            glyph.draw(pen)
            d = pen.getCommands()
            if d:
                paths.append(
                    f'  <path d="{d}" transform="translate({cur_x:.2f},{y:.2f}) scale({scale:.5f},{-scale:.5f})" />'
                )
        cur_x += adv * scale + tracking

    attrs = [f'fill="{fill}"']
    if opacity is not None:
        attrs.append(f'fill-opacity="{opacity}"')
    return f'<g {" ".join(attrs)}>\n' + "\n".join(paths) + "\n</g>", total_w


def read_data_uri(filename: str) -> str:
    path = SRC_DIR / filename
    raw = path.read_bytes()
    mime = "image/png" if filename.endswith(".png") else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def http_json(url: str, body: dict | None = None, use_token: bool = True) -> dict:
    headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    if use_token and TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def fmt_date(iso_str: str | None) -> str:
    if not iso_str:
        return "ACTIVE"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%b %d").upper()
    except ValueError:
        return "ACTIVE"


LANG_COLORS = {
    "Python": "#2E6DA8",
    "Kotlin": "#D4382A",
    "Go": "#E5B324",
    "TypeScript": "#2A8C78",
    "Rust": "#4A4B52",
    "JavaScript": "#D99B26",
    "Shell": "#5B7B58",
    "C": "#555B6E",
    "C++": "#8C4A5E",
    "QML": "#3F8E6D",
    "HTML": "#C85A32",
    "CSS": "#5C6BC0",
    "Nix": "#5277C3",
}


def color_for_lang(lang: str) -> str:
    return LANG_COLORS.get(lang, "#5A5954")


def fetch_via_graphql() -> dict:
    query = """
    query($login: String!) {
      user(login: $login) {
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, orderBy: {field: PUSHED_AT, direction: DESC}) {
          totalCount
          nodes {
            name
            description
            stargazerCount
            pushedAt
            primaryLanguage { name }
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name }
              }
            }
          }
        }
        allPublicRepos: repositories(privacy: PUBLIC) {
          totalCount
        }
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                contributionLevel
              }
            }
          }
        }
      }
    }
    """
    resp = http_json("https://api.github.com/graphql", body={"query": query, "variables": {"login": USERNAME}})
    if "errors" in resp or not resp.get("data", {}).get("user"):
        raise RuntimeError(f"GraphQL error: {resp.get('errors')}")

    u = resp["data"]["user"]
    cal = u["contributionsCollection"]["contributionCalendar"]
    level_map = {
        "NONE": 0,
        "FIRST_QUARTILE": 1,
        "SECOND_QUARTILE": 2,
        "THIRD_QUARTILE": 3,
        "FOURTH_QUARTILE": 4,
    }
    cells = []
    for wk in cal["weeks"]:
        for day in wk["contributionDays"]:
            cells.append((day["date"], level_map.get(day["contributionLevel"], 0)))

    nodes = u["repositories"]["nodes"]
    total_stars = sum(n["stargazerCount"] for n in nodes)
    lang_totals: Counter[str] = Counter()
    active_repos = []
    for n in nodes:
        for edge in n["languages"]["edges"]:
            lang_totals[edge["node"]["name"]] += edge["size"]
        if n["name"].lower() == USERNAME.lower():
            continue
        if len(active_repos) < 5:
            lang = (n["primaryLanguage"] or {}).get("name") or "Code"
            active_repos.append(
                {
                    "name": n["name"],
                    "lang": lang,
                    "color": color_for_lang(lang),
                    "stars": n["stargazerCount"],
                    "desc": n["description"] or "Public repository",
                    "pushed": fmt_date(n["pushedAt"]),
                }
            )

    return finalize_stats(
        contributions=cal["totalContributions"],
        public_repos=u["allPublicRepos"]["totalCount"],
        stars=total_stars,
        cells=cells,
        lang_totals=lang_totals,
        active_repos=active_repos,
    )


def fetch_via_rest() -> dict:
    user = http_json(f"https://api.github.com/users/{USERNAME}")
    repos = http_json(f"https://api.github.com/users/{USERNAME}/repos?per_page=100&sort=pushed")

    total_stars = sum(r.get("stargazers_count", 0) for r in repos)
    lang_totals: Counter[str] = Counter()
    active_repos = []

    for r in repos:
        if r.get("fork"):
            continue
        try:
            lmap = http_json(f"https://api.github.com/repos/{USERNAME}/{r['name']}/languages")
            for k, v in lmap.items():
                lang_totals[k] += v
        except Exception:
            pass
        if r["name"].lower() == USERNAME.lower():
            continue
        if len(active_repos) < 5:
            lang = r.get("language") or "Code"
            active_repos.append(
                {
                    "name": r["name"],
                    "lang": lang,
                    "color": color_for_lang(lang),
                    "stars": r.get("stargazers_count", 0),
                    "desc": r.get("description") or "Public repository",
                    "pushed": fmt_date(r.get("pushed_at")),
                }
            )

    contrib_html = http_text(f"https://github.com/users/{USERNAME}/contributions")
    m_tot = re.search(r"([0-9,]+)\s+contributions?\s+in\s+the\s+last\s+year", contrib_html)
    total_contribs = int(m_tot.group(1).replace(",", "")) if m_tot else 0
    raw_cells = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', contrib_html)
    if not raw_cells:
        raw_cells = [(d, l) for l, d in re.findall(r'data-level="(\d)"[^>]*data-date="(\d{4}-\d{2}-\d{2})"', contrib_html)]
    raw_cells.sort(key=lambda x: x[0])
    cells = [(d, int(l)) for d, l in raw_cells]

    return finalize_stats(
        contributions=total_contribs,
        public_repos=user.get("public_repos", len(repos)),
        stars=total_stars,
        cells=cells,
        lang_totals=lang_totals,
        active_repos=active_repos,
    )


def finalize_stats(
    contributions: int,
    public_repos: int,
    stars: int,
    cells: list[tuple[str, int]],
    lang_totals: Counter[str],
    active_repos: list[dict],
) -> dict:
    active_days = sum(1 for _, lvl in cells if lvl > 0)
    best_streak = cur = 0
    for _, lvl in cells:
        if lvl > 0:
            cur += 1
            best_streak = max(best_streak, cur)
        else:
            cur = 0

    tot_bytes = sum(lang_totals.values()) or 1
    top_langs = []
    for name, b in lang_totals.most_common(5):
        top_langs.append({"name": name, "pct": b / tot_bytes * 100.0, "color": color_for_lang(name)})

    return {
        "contributions": contributions,
        "public_repos": public_repos,
        "stars": stars,
        "best_streak": best_streak,
        "active_days": active_days,
        "cells": cells[-371:],  # Last 53 weeks
        "active_repos": active_repos,
        "langs": top_langs,
    }


def load_live_stats() -> dict:
    if TOKEN:
        try:
            print("Fetching live GitHub stats via GraphQL API...")
            return fetch_via_graphql()
        except Exception as e:
            print(f"GraphQL failed ({e}), falling back to REST API...")
    print("Fetching live GitHub stats via public REST API...")
    return fetch_via_rest()


def reg_mark(x: float, y: float, col: str = "#17181C", op: str = "0.35") -> str:
    return (
        f'<g stroke="{col}" stroke-opacity="{op}" stroke-width="1">'
        f'<line x1="{x-7}" y1="{y}" x2="{x+7}" y2="{y}" />'
        f'<line x1="{x}" y1="{y-7}" x2="{x}" y2="{y+7}" />'
        f'<circle cx="{x}" cy="{y}" r="3.5" fill="none" />'
        f"</g>"
    )


def build_repo_card(repo: dict, x: float, y: float, w: float, h: float, paper: str, ink: str, muted: str) -> str:
    title = truncate_text(repo["name"], FONT_GEO_DEMI, 17.0, w - 30, tracking=-0.4)
    desc = truncate_text(repo["desc"], FONT_COND_REG, 12.5, w - 30, tracking=0.3)
    name_svg, _ = text_to_paths(title, x + 15, y + 31, FONT_GEO_DEMI, 17.0, fill=ink, tracking=-0.4)
    desc_svg, _ = text_to_paths(desc, x + 15, y + 53, FONT_COND_REG, 12.5, fill=muted, tracking=0.3)
    lang_svg, _ = text_to_paths(repo["lang"].upper(), x + 27, y + 84, FONT_COND_BOLD, 11.2, fill=ink, tracking=1.0)
    meta_right = f"{repo['stars']} STARS  /  {repo['pushed']}" if repo["stars"] > 0 else f"ACTIVE  /  {repo['pushed']}"
    meta_svg, _ = text_to_paths(meta_right, x + w - 14, y + 84, FONT_COND_REG, 10.8, fill=muted, tracking=0.7, align="right")
    return f'''  <g>
    <rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{paper}" stroke="{ink}" stroke-width="1.5" />
    <rect x="{x}" y="{y}" width="{w}" height="4" fill="{repo['color']}" />
    {name_svg}
    {desc_svg}
    <line x1="{x+14}" y1="{y+66}" x2="{x+w-14}" y2="{y+66}" stroke="{ink}" stroke-opacity="0.14" stroke-width="1" />
    <circle cx="{x+19}" cy="{y+80}" r="3.5" fill="{repo['color']}" />
    {lang_svg}
    {meta_svg}
  </g>'''


def build_svg(st: dict) -> str:
    PAPER = "#F5F1E8"
    PAPER_SUB = "#ECE6D9"
    INK = "#17181C"
    INK_MUTED = "#5A5954"
    VERMILION = "#D4382A"
    SKY_DEEP = "#2E6DA8"

    # Load pre-optimized real N.H.K. assets from assets/src/
    uri_sky = read_data_uri("puzzle_sky.jpg")
    uri_cast = read_data_uri("cast_room.png")
    uri_pc = [read_data_uri(f"satou_pc_{i}.jpg") for i in range(8)]
    uri_apt = read_data_uri("apt_haunted.jpg")
    uri_oiwa_satou = read_data_uri("oiwa_satou.jpg")
    uri_oiwa_misaki = read_data_uri("oiwa_misaki.jpg")
    uri_oiwa_kaoru = read_data_uri("oiwa_kaoru.jpg")
    uri_peep = read_data_uri("misaki_peep.jpg")
    uri_satou_hero = read_data_uri("satou_hero.png")
    uri_logo_red = read_data_uri("nhk_logo_red.png")

    # === MOVEMENT 1: MASTHEAD (100% English) ===
    top_en, _ = text_to_paths("WELCOME TO THE N.H.K.", 54, 62, FONT_COND_BOLD, 15.0, fill="#FFFFFF", tracking=3.0)
    top_sub, _ = text_to_paths(f"GITHUB.COM / {USERNAME.upper()}", 54, 82, FONT_COND_REG, 12.0, fill="#FFFFFF", tracking=2.4, opacity="0.82")
    title_main, _ = text_to_paths(USERNAME, 54, 298, FONT_GEO_DEMI, 96, fill=INK, tracking=-2.6)

    # DEPTH LAYER 1: KPI Strip — all 4 numbers fit cleanly in x=52..496 while strip box extends behind cast_room.png (x=508)!
    kpis = [
        (f"{st['contributions']:,}", "COMMITS"),
        (str(st["public_repos"]), "REPOS"),
        (str(st["stars"]), "STARS"),
        (f"{st['best_streak']}D", "STREAK"),
    ]
    kpi_svg = []
    kx0, ky0, kw_cell, kh_cell = 52, 336, 111, 72
    for idx, (val, lbl) in enumerate(kpis):
        cx = kx0 + idx * kw_cell
        val_col = VERMILION if idx == 0 else INK
        v_sz = 27.0 if len(val) >= 4 else 29.0
        v_p, _ = text_to_paths(val, cx + 14, ky0 + 38, FONT_GEO_DEMI, v_sz, fill=val_col, tracking=-0.8)
        l_p, _ = text_to_paths(lbl, cx + 14, ky0 + 57, FONT_COND_BOLD, 10.5, fill=INK_MUTED, tracking=1.4)
        div = f'<line x1="{cx}" y1="{ky0+12}" x2="{cx}" y2="{ky0+kh_cell-12}" stroke="{INK}" stroke-opacity="0.16" stroke-width="1" />' if idx > 0 else ""
        kpi_svg.append(f"{div}\n{v_p}\n{l_p}")
    kpi_html = "\n".join(kpi_svg)

    col_sub, _ = text_to_paths("WELCOME TO THE N.H.K.  /  2006", 122, 434, FONT_COND_REG, 11.0, fill=INK_MUTED, tracking=1.6)

    # === MOVEMENT 2: KADOKAWA VERMILION OBI BAND ===
    obi_left, _ = text_to_paths("WELCOME TO THE N.H.K.", 52, 488, FONT_GEO_DEMI, 21.0, fill=PAPER, tracking=1.8)
    obi_right, _ = text_to_paths("SATOU   ·   MISAKI   ·   YAMAZAKI   ·   PURURIN", 1148, 486, FONT_COND_BOLD, 14.0, fill=PAPER, tracking=2.6, align="right", opacity="0.92")

    # === MOVEMENT 3: ANIMATED SATOU + HAUNTED APT + OIWA TRIO + LIVE LANGUAGE VISUALIZER ===
    cap1_txt, _ = text_to_paths("TATSUHIRO SATOU  —  ROOM 202", 66, 946, FONT_COND_BOLD, 12.5, fill=INK, tracking=1.8)
    cap2_txt, _ = text_to_paths("N.H.K. CONSPIRACY  —  MIDNIGHT", 674, 748, FONT_COND_BOLD, 12.0, fill=INK, tracking=1.8)

    lang_hd, _ = text_to_paths("LANGUAGE DISTRIBUTION", 660, 898, FONT_COND_BOLD, 11.5, fill=INK_MUTED, tracking=2.0)
    bar_x, bar_y, bar_w, bar_h = 660, 908, 488, 16
    bar_segs = []
    leg_items = []
    cur_bx = float(bar_x)
    cur_lx = float(bar_x)
    total_top = sum(l["pct"] for l in st["langs"]) or 1.0
    for l in st["langs"]:
        seg_w = (l["pct"] / total_top) * bar_w
        bar_segs.append(f'<rect x="{cur_bx:.1f}" y="{bar_y}" width="{max(2.0, seg_w - 1.5):.1f}" height="{bar_h}" fill="{l["color"]}" />')
        cur_bx += seg_w
        txt = f"{l['name'].upper()} {l['pct']:.0f}%"
        tw = measure_text(txt, FONT_COND_BOLD, 10.5, tracking=0.7)
        if cur_lx + 11 + tw <= bar_x + bar_w + 2:
            p_svg, _ = text_to_paths(txt, cur_lx + 11, bar_y + 34, FONT_COND_BOLD, 10.5, fill=INK, tracking=0.7)
            leg_items.append(f'<rect x="{cur_lx:.1f}" y="{bar_y + 26}" width="7" height="7" fill="{l["color"]}" />\n{p_svg}')
            cur_lx += tw + 22
    lang_bars_html = "\n".join(bar_segs)
    lang_leg_html = "\n".join(leg_items)

    # === MOVEMENT 4: LIVE GITHUB STATS & SLIDING ACTIVE REPOS UNDER SATOU PNG ===
    m4_hd, _ = text_to_paths("COMMIT ACTIVITY  —  LAST 12 MONTHS", 52, 1012, FONT_COND_BOLD, 13.0, fill=INK, tracking=2.2)
    m4_stat, _ = text_to_paths(f"{st['contributions']:,} COMMITS  /  {st['active_days']} ACTIVE DAYS", 52, 1029, FONT_COND_REG, 11.5, fill=INK_MUTED, tracking=1.4)

    lvl_colors = {0: "#DDD6C7", 1: "#A8C6E2", 2: "#5895CA", 3: "#2E6DA8", 4: "#D4382A"}
    cells = st["cells"]
    grid_x0, grid_y0 = 52, 1068
    cell_sz, cell_gap = 13.2, 3.3
    pitch = cell_sz + cell_gap
    heat_rects = []
    week_sums: list[int] = []
    for idx, (_dt, lvl) in enumerate(cells):
        col = idx // 7
        row = idx % 7
        if col >= len(week_sums):
            week_sums.append(0)
        week_sums[col] += lvl
        cx = grid_x0 + col * pitch
        cy = grid_y0 + row * pitch
        fill = lvl_colors.get(lvl, lvl_colors[0])
        stroke = f' stroke="{INK}" stroke-opacity="0.08" stroke-width="0.6"' if lvl == 0 else ""
        heat_rects.append(f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cell_sz:.1f}" height="{cell_sz:.1f}" fill="{fill}"{stroke} />')
    heatmap_html = "\n  ".join(heat_rects)

    # Weekly pulse sparkline sits cleanly in y=1036..1060 — zero collision with header text above!
    pulse_bars = []
    max_ws = max(week_sums) if week_sums else 1
    for widx, ws in enumerate(week_sums):
        bx = grid_x0 + widx * pitch
        bh = max(2.0, (ws / max_ws) * 22.0)
        by = 1060 - bh
        bcol = VERMILION if ws >= max_ws * 0.65 else (SKY_DEEP if ws > 0 else "#CFC8B8")
        pulse_bars.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{cell_sz:.1f}" height="{bh:.1f}" fill="{bcol}" fill-opacity="0.88" />')
    pulse_html = "\n  ".join(pulse_bars)

    leg_less, _ = text_to_paths("LESS", 52, 1198, FONT_COND_REG, 10.0, fill=INK_MUTED, tracking=1.2)
    leg_more, _ = text_to_paths("MORE", 158, 1198, FONT_COND_REG, 10.0, fill=INK_MUTED, tracking=1.2)
    leg_boxes = "".join(
        f'<rect x="{84 + i * 14}" y="1189" width="10" height="10" fill="{lvl_colors[i]}" />'
        for i in range(5)
    )

    # Sliding Active Repo Cards gliding underneath Satou PNG!
    repo_hd, repo_hd_w = text_to_paths("ACTIVE REPOSITORIES", 52, 1232, FONT_COND_BOLD, 13.0, fill=INK, tracking=2.2)
    repo_sub, _ = text_to_paths("/  LIVE PUBLIC FEED", 52 + repo_hd_w + 14, 1232, FONT_COND_REG, 11.0, fill=INK_MUTED, tracking=1.4)

    card_w, card_h, card_gap = 258, 98, 16
    card_pitch = card_w + card_gap
    repos_list = st["active_repos"] or [{"name": USERNAME, "lang": "Code", "color": VERMILION, "stars": 0, "desc": "Profile repository", "pushed": "ACTIVE"}]
    track_unit_w = len(repos_list) * card_pitch
    repo_cards = []
    for copy_i in range(2):
        for r_i, repo in enumerate(repos_list):
            rx = 52 + copy_i * track_unit_w + r_i * card_pitch
            repo_cards.append(build_repo_card(repo, rx, 1246, card_w, card_h, PAPER, INK, INK_MUTED))
    repo_track_html = "\n".join(repo_cards)

    foot_l, _ = text_to_paths(f"{USERNAME.upper()}  /  WELCOME TO THE N.H.K.", 52, 1376, FONT_COND_BOLD, 11.2, fill=INK_MUTED, tracking=2.0)

    # Foreground transparent PNG geometry
    cast_draw_w, cast_draw_h = 656, 366
    cast_x, cast_y = 508, 452 - cast_draw_h
    satou_draw_w, satou_draw_h = 416, 438
    satou_x, satou_y = 1178 - satou_draw_w, 1400 - satou_draw_h

    # 8-frame Satou at PC animation (frame 0 static base underneath)
    n_fr = len(uri_pc)
    step = 100.0 / n_fr
    pc_kf = []
    pc_imgs = [f'    <image x="52" y="542" width="576" height="384" href="{uri_pc[0]}" preserveAspectRatio="xMidYMid slice" />']
    for i in range(1, n_fr):
        a0 = i * step
        a1 = (i + 1) * step - 0.01
        if i == n_fr - 1:
            pc_kf.append(f"  @keyframes satouPC{i} {{ 0%, {a0-0.01:.2f}% {{ opacity: 0; }} {a0:.2f}%, 100% {{ opacity: 1; }} }}")
        else:
            pc_kf.append(f"  @keyframes satouPC{i} {{ 0%, {a0-0.01:.2f}% {{ opacity: 0; }} {a0:.2f}%, {a1:.2f}% {{ opacity: 1; }} {a1+0.01:.2f}%, 100% {{ opacity: 0; }} }}")
        pc_kf.append(f"  .spc-{i} {{ opacity: 0; animation: satouPC{i} 2.24s steps(1, end) infinite; }}")
        pc_imgs.append(f'    <image class="spc-{i}" x="52" y="542" width="576" height="384" href="{uri_pc[i]}" preserveAspectRatio="xMidYMid slice" />')

    puzzle_path = "M 0,14 L 18,14 C 18,4 32,4 32,14 L 50,14 L 50,32 C 60,32 60,46 50,46 L 50,64 L 32,64 C 32,54 18,54 18,64 L 0,64 L 0,46 C 10,46 10,32 0,32 Z"

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 1400" width="1200" height="1400" fill="none">
<title>{USERNAME} — Welcome to the N.H.K.</title>
<defs>
  <linearGradient id="skyFade" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0%" stop-color="#1E5288" stop-opacity="0.34" />
    <stop offset="55%" stop-color="#3B82C4" stop-opacity="0.06" />
    <stop offset="100%" stop-color="#F5F1E8" stop-opacity="0.0" />
  </linearGradient>
  <linearGradient id="skyLeftScrim" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0%" stop-color="#1A4472" stop-opacity="0.46" />
    <stop offset="48%" stop-color="#1A4472" stop-opacity="0.08" />
    <stop offset="100%" stop-color="#1A4472" stop-opacity="0.0" />
  </linearGradient>

  <filter id="pngDepthLeft" x="-15%" y="-10%" width="130%" height="125%">
    <feGaussianBlur in="SourceAlpha" stdDeviation="7" result="blur" />
    <feOffset in="blur" dx="-8" dy="5" result="offsetBlur" />
    <feComponentTransfer in="offsetBlur" result="shadow">
      <feFuncA type="linear" slope="0.26" />
    </feComponentTransfer>
    <feMerge>
      <feMergeNode in="shadow" />
      <feMergeNode in="SourceGraphic" />
    </feMerge>
  </filter>

  <filter id="pngDepthSoft" x="-15%" y="-15%" width="130%" height="130%">
    <feGaussianBlur in="SourceAlpha" stdDeviation="5" result="blur" />
    <feOffset in="blur" dx="-4" dy="5" result="offsetBlur" />
    <feComponentTransfer in="offsetBlur" result="shadow">
      <feFuncA type="linear" slope="0.22" />
    </feComponentTransfer>
    <feMerge>
      <feMergeNode in="shadow" />
      <feMergeNode in="SourceGraphic" />
    </feMerge>
  </filter>

  <clipPath id="clipSky"><rect x="0" y="0" width="1200" height="270" /></clipPath>
  <clipPath id="clipPC"><rect x="52" y="542" width="576" height="384" /></clipPath>
  <clipPath id="clipApt"><rect x="660" y="542" width="488" height="184" /></clipPath>
  <clipPath id="clipPeepLens"><circle cx="628" cy="544" r="56" /></clipPath>
  <clipPath id="clipRepoTrack"><rect x="52" y="1242" width="872" height="108" /></clipPath>
</defs>

<style>
{chr(10).join(pc_kf)}
  @keyframes skyDrift {{
    0%, 100% {{ transform: translateX(0px) scale(1.03); }}
    50% {{ transform: translateX(-18px) scale(1.05); }}
  }}
  @keyframes puzzleFloatA {{
    0%, 100% {{ transform: translate(0px, 0px) rotate(-8deg); }}
    50% {{ transform: translate(8px, -10px) rotate(-3deg); }}
  }}
  @keyframes puzzleFloatB {{
    0%, 100% {{ transform: translate(0px, 0px) rotate(12deg); }}
    50% {{ transform: translate(-7px, 9px) rotate(17deg); }}
  }}
  @keyframes satouFloat {{
    0%, 100% {{ transform: translateY(0px); }}
    50% {{ transform: translateY(-4px); }}
  }}
  @keyframes gentlePan {{
    0%, 100% {{ transform: scale(1.02) translate(0px, 0px); }}
    50% {{ transform: scale(1.06) translate(-5px, -3px); }}
  }}
  @keyframes repoSlide {{
    0% {{ transform: translateX(0px); }}
    100% {{ transform: translateX(-{track_unit_w}px); }}
  }}

  .sky-drift {{ transform-origin: 600px 135px; animation: skyDrift 18s ease-in-out infinite; }}
  .puz-a {{ transform-origin: 360px 104px; animation: puzzleFloatA 9.5s ease-in-out infinite; }}
  .puz-b {{ transform-origin: 448px 176px; animation: puzzleFloatB 11.2s ease-in-out -2.5s infinite; }}
  .satou-float {{ animation: satouFloat 5.8s ease-in-out infinite; }}
  .apt-pan {{ transform-origin: 904px 634px; animation: gentlePan 14s ease-in-out infinite; }}
  .repo-track {{ animation: repoSlide 28s linear infinite; }}
</style>

<rect x="0" y="0" width="1200" height="1400" fill="{PAPER}" />

<line x1="26" y1="270" x2="26" y2="1374" stroke="{INK}" stroke-opacity="0.10" stroke-width="1" />
<line x1="1174" y1="270" x2="1174" y2="978" stroke="{INK}" stroke-opacity="0.10" stroke-width="1" />
<line x1="644" y1="510" x2="644" y2="978" stroke="{INK}" stroke-opacity="0.14" stroke-width="1" />

<!-- ==================== MOVEMENT 1: PUZZLE SKY + KPI STRIP SLIDING BEHIND CAST PNG ==================== -->
<g clip-path="url(#clipSky)">
  <rect x="0" y="0" width="1200" height="270" fill="{SKY_DEEP}" />
  <g class="sky-drift">
    <image x="-24" y="-12" width="1248" height="296" href="{uri_sky}" preserveAspectRatio="xMidYMid slice" />
  </g>
  <rect x="0" y="0" width="1200" height="270" fill="url(#skyFade)" />
  <rect x="0" y="0" width="1200" height="270" fill="url(#skyLeftScrim)" />

  <g class="puz-a" opacity="0.22">
    <path d="{puzzle_path}" transform="translate(330,72) scale(1.25)" fill="#FFFFFF" />
  </g>
  <g class="puz-b" opacity="0.16">
    <path d="{puzzle_path}" transform="translate(422,150) scale(0.85)" fill="#FFFFFF" />
  </g>
</g>

<line x1="0" y1="270" x2="1200" y2="270" stroke="{INK}" stroke-width="1.5" />

{top_en}
{top_sub}
<line x1="54" y1="94" x2="210" y2="94" stroke="#FFFFFF" stroke-opacity="0.55" stroke-width="1" />

<rect x="36" y="214" width="442" height="104" fill="{PAPER}" />
<line x1="36" y1="214" x2="478" y2="214" stroke="{INK}" stroke-width="1.5" />
<line x1="36" y1="214" x2="36" y2="270" stroke="{INK}" stroke-width="1.5" />
<line x1="478" y1="214" x2="478" y2="270" stroke="{INK}" stroke-width="1.5" />

{title_main}

<!-- DEPTH LAYER 1: Live KPI Bar cleanly readable on left, right edge tucking physically behind Cast PNG -->
<g>
  <rect x="52" y="336" width="600" height="72" fill="{PAPER_SUB}" stroke="{INK}" stroke-width="1.5" />
  <rect x="52" y="336" width="5" height="72" fill="{VERMILION}" />
{kpi_html}
</g>

<image x="52" y="421" width="55.3" height="16.0" href="{uri_logo_red}" />
<line x1="114" y1="422" x2="114" y2="438" stroke="{INK}" stroke-opacity="0.28" stroke-width="1" />
{col_sub}

<g filter="url(#pngDepthLeft)">
  <image x="{cast_x}" y="{cast_y}" width="{cast_draw_w}" height="{cast_draw_h}" href="{uri_cast}" preserveAspectRatio="xMidYMax meet" />
</g>

<!-- ==================== MOVEMENT 2: KADOKAWA VERMILION OBI BAND ==================== -->
<rect x="0" y="452" width="1200" height="58" fill="{VERMILION}" />
<line x1="0" y1="452" x2="1200" y2="452" stroke="{INK}" stroke-width="1.5" />
<line x1="0" y1="510" x2="1200" y2="510" stroke="{INK}" stroke-width="1.5" />
{obi_left}
<line x1="348" y1="466" x2="348" y2="496" stroke="{PAPER}" stroke-opacity="0.45" stroke-width="1" />
{obi_right}

<!-- ==================== MOVEMENT 3: ANIMATED SATOU + HAUNTED APT + OIWA TRIO + LIVE LANGUAGES ==================== -->
<g clip-path="url(#clipPC)">
  <rect x="52" y="542" width="576" height="384" fill="#181A20" />
{chr(10).join(pc_imgs)}
</g>
<rect x="52" y="542" width="576" height="384" stroke="{INK}" stroke-width="1.5" />
<rect x="52" y="937" width="6" height="6" fill="{VERMILION}" />
{cap1_txt}

<g clip-path="url(#clipApt)">
  <rect x="660" y="542" width="488" height="184" fill="#0F172A" />
  <g class="apt-pan">
    <image x="656" y="538" width="496" height="192" href="{uri_apt}" preserveAspectRatio="xMidYMid slice" />
  </g>
</g>
<rect x="660" y="542" width="488" height="184" stroke="{INK}" stroke-width="1.5" />
<rect x="660" y="739" width="6" height="6" fill="{VERMILION}" />
{cap2_txt}

<image x="660" y="766" width="156" height="106" href="{uri_oiwa_satou}" preserveAspectRatio="xMidYMin slice" />
<rect x="660" y="766" width="156" height="106" stroke="{INK}" stroke-width="1.5" />

<image x="826" y="766" width="156" height="106" href="{uri_oiwa_misaki}" preserveAspectRatio="xMidYMin slice" />
<rect x="826" y="766" width="156" height="106" stroke="{INK}" stroke-width="1.5" />

<image x="992" y="766" width="156" height="106" href="{uri_oiwa_kaoru}" preserveAspectRatio="xMidYMin slice" />
<rect x="992" y="766" width="156" height="106" stroke="{INK}" stroke-width="1.5" />

{lang_hd}
<rect x="660" y="908" width="488" height="16" fill="#DDD6C7" />
{lang_bars_html}
<rect x="660" y="908" width="488" height="16" stroke="{INK}" stroke-width="1.2" />
{lang_leg_html}

<!-- DEPTH LAYER 2: Floating Misaki Door-Scope Lens overlapping panel intersection -->
<g filter="url(#pngDepthSoft)">
  <circle cx="628" cy="544" r="60" fill="{PAPER}" stroke="{INK}" stroke-width="1.5" />
  <g clip-path="url(#clipPeepLens)">
    <image x="570" y="486" width="116" height="116" href="{uri_peep}" preserveAspectRatio="xMidYMid slice" />
  </g>
  <circle cx="628" cy="544" r="56" stroke="{VERMILION}" stroke-width="1.5" />
</g>

<!-- ==================== MOVEMENT 4: LIVE GITHUB ACTIVITY & SLIDING REPOS UNDER SATOU PNG ==================== -->
<rect x="0" y="978" width="1200" height="422" fill="{PAPER_SUB}" />
<line x1="0" y1="978" x2="1200" y2="978" stroke="{INK}" stroke-width="1.5" />

{m4_hd}
{m4_stat}

<g>
  {pulse_html}
</g>

<rect x="44" y="1062" width="894" height="122" fill="{PAPER}" stroke="{INK}" stroke-width="1.2" />
<g>
  {heatmap_html}
</g>

{leg_less}
{leg_boxes}
{leg_more}

{repo_hd}
{repo_sub}
<g clip-path="url(#clipRepoTrack)">
  <g class="repo-track">
{repo_track_html}
  </g>
</g>

<line x1="52" y1="1358" x2="770" y2="1358" stroke="{INK}" stroke-opacity="0.16" stroke-width="1" />
{foot_l}

<!-- DEPTH LAYER 3: Paranoid Satou PNG casting realistic shadow over Contribution Matrix & Sliding Repo Cards -->
<g class="satou-float" filter="url(#pngDepthLeft)">
  <image x="{satou_x}" y="{satou_y}" width="{satou_draw_w}" height="{satou_draw_h}" href="{uri_satou_hero}" preserveAspectRatio="xMidYMax meet" />
</g>

{reg_mark(26, 26, "#FFFFFF", "0.55")}
{reg_mark(1174, 26, "#FFFFFF", "0.55")}
{reg_mark(26, 1374, INK, "0.35")}

<rect x="0.75" y="0.75" width="1198.5" height="1398.5" stroke="{INK}" stroke-opacity="0.22" stroke-width="1.5" />
</svg>
'''

    jp = re.findall(r"[\u3000-\u9fff\uff00-\uffef]", svg)
    assert not jp, f"Unexpected Japanese characters found: {jp}"
    return svg


def main() -> None:
    stats = load_live_stats()
    svg = build_svg(stats)
    OUT_SVG.parent.mkdir(parents=True, exist_ok=True)
    OUT_SVG.write_text(svg, encoding="utf-8")
    print(
        f"Generated {OUT_SVG} ({OUT_SVG.stat().st_size / 1024:.1f} KB) | "
        f"commits={stats['contributions']} repos={stats['public_repos']} stars={stats['stars']} streak={stats['best_streak']}d"
    )


if __name__ == "__main__":
    main()
