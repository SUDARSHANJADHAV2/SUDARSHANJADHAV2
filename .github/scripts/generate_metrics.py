import datetime
import html
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "SUDARSHANJADHAV2")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
OUT_DIR = Path("assets/metrics")
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

# Obsidian + Orange + Green language palette
LANG_COLORS = {
    "Java": "#f97316",
    "Python": "#3fb950",
    "C++": "#fb923c",
    "C": "#f59e0b",
    "JavaScript": "#eab308",
    "TypeScript": "#22c55e",
    "HTML": "#ea580c",
    "CSS": "#10b981",
    "Jupyter Notebook": "#fdba74",
    "Shell": "#4ade80",
    "Dockerfile": "#16a34a",
    "SQL": "#d97706",
    "Others": "#6e7681",
}
FALLBACK_COLORS = ["#f97316", "#3fb950", "#f59e0b", "#10b981", "#fb923c", "#4ade80"]
LANG_ALIASES = {"Jupyter Notebook": "Jupyter"}


def xml_esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def truncate(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 2].rstrip() + ".."


def fmt_bytes(num: int) -> str:
    if num >= 1024 * 1024:
        return f"{num / (1024 * 1024):.1f} MB"
    if num >= 1024:
        return f"{num / 1024:.0f} KB"
    return f"{num} B"


def rel_time(dt_utc: datetime.datetime, now_utc: datetime.datetime) -> str:
    secs = max(0, int((now_utc - dt_utc).total_seconds()))
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{secs // 60}m ago"
    if secs < 86400:
        return f"{secs // 3600}h ago"
    days = secs // 86400
    if days < 30:
        return f"{days}d ago"
    return f"{days // 30}mo ago"


def api_get(url: str):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-profile-metrics",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"[warn] HTTP {e.code} for {url}")
    except Exception as e:
        print(f"[warn] Error fetching {url}: {e}")
    return None


def fetch_repos():
    repos = []
    page = 1
    while page <= 5:
        data = api_get(
            f"https://api.github.com/users/{USERNAME}/repos"
            f"?per_page=100&type=owner&sort=pushed&page={page}"
        )
        if not data:
            break
        repos.extend(data)
        if len(data) < 100:
            break
        page += 1
    # Skip forks and the profile repo itself so the metrics script doesn't skew stats
    profile_full = f"{USERNAME}/{USERNAME}".lower()
    return [r for r in repos if not r.get("fork") and r.get("full_name", "").lower() != profile_full]


def fetch_events():
    events = []
    for page in (1, 2, 3):
        data = api_get(f"https://api.github.com/users/{USERNAME}/events/public?per_page=100&page={page}")
        if not data:
            break
        events.extend(data)
        if len(data) < 100:
            break
    return events


def build_coding_habits(repos, events):
    hours = Counter()
    seen_shas = set()

    # Pull recent commit timestamps across top 12 recently pushed repos for a rich 24h curve
    for repo in repos[:12]:
        full = repo.get("full_name")
        if not full:
            continue
        commits = api_get(f"https://api.github.com/repos/{full}/commits?author={USERNAME}&per_page=100")
        if not isinstance(commits, list):
            continue
        for c in commits:
            sha = c.get("sha")
            if sha in seen_shas:
                continue
            seen_shas.add(sha)
            date_str = (c.get("commit", {}).get("author") or {}).get("date") or (
                c.get("commit", {}).get("committer") or {}
            ).get("date")
            if not date_str:
                continue
            try:
                dt = datetime.datetime.fromisoformat(date_str.replace("Z", "+00:00")).astimezone(IST)
                hours[dt.hour] += 1
            except ValueError:
                pass

    # Fallback/supplement with public events when commit list is sparse
    if sum(hours.values()) < 15:
        for ev in events:
            ts = ev.get("created_at")
            if not ts:
                continue
            try:
                dt = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(IST)
                hours[dt.hour] += 1
            except ValueError:
                pass

    max_count = max(hours.values()) if hours else 0
    if max_count > 0:
        best_start = max(range(24), key=lambda h: sum(hours[(h + k) % 24] for k in range(4)))
        peak_window = f"{best_start:02d}:00 — {(best_start + 4) % 24:02d}:00 IST"
    else:
        peak_window = "Building rhythm"

    bars_svg = []
    for h in range(24):
        x = 48.0 + h * 21.5
        cnt = hours[h]
        bar_h = round((cnt / max_count) * 84) if max_count > 0 else 0
        if cnt > 0 and bar_h < 3:
            bar_h = 3
        y = 178 - bar_h
        bars_svg.append(
            f'  <rect x="{x:.1f}" y="{y}" width="17" height="{bar_h}" rx="3" fill="url(#habBar)"/>\n'
            f'  <text x="{x + 8.5:.1f}" y="196" class="mono legend" text-anchor="middle">{h:02d}</text>'
        )

    total_samples = sum(hours.values())
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 230" width="880" height="230">
  <defs>
    <linearGradient id="habBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0a0e17"/>
      <stop offset="50%" stop-color="#0d1117"/>
      <stop offset="100%" stop-color="#14100c"/>
    </linearGradient>
    <linearGradient id="habBar" x1="0%" y1="100%" x2="0%" y2="0%">
      <stop offset="0%" stop-color="#7c2d12"/>
      <stop offset="55%" stop-color="#f97316"/>
      <stop offset="100%" stop-color="#3fb950"/>
    </linearGradient>
  </defs>
  <style>
    .mono {{ font-family: 'Fira Code', 'SF Mono', Consolas, Monaco, monospace; }}
    .title {{ font-size: 13px; font-weight: 700; fill: #f97316; letter-spacing: 1px; }}
    .label {{ font-size: 11px; font-weight: 600; fill: #8b949e; }}
    .legend {{ font-size: 10px; fill: #6e7681; }}
  </style>
  <rect x="1" y="1" width="878" height="228" rx="12" fill="url(#habBg)" stroke="#7c2d12" stroke-width="1.5"/>
  <text x="32" y="34" class="mono title">&gt; TELEMETRY :: 24-HOUR COMMIT RHYTHM &amp; ACTIVITY CADENCE (IST / UTC+5:30)</text>
  <line x1="32" y1="44" x2="848" y2="44" stroke="#30363d" stroke-width="1"/>

  <rect x="32" y="58" width="560" height="150" rx="8" fill="#12161f" stroke="#30363d" stroke-width="1"/>
  <text x="46" y="78" class="mono label">HOURLY COMPUTATION &amp; COMMIT DISTRIBUTION</text>
{chr(10).join(bars_svg)}

  <rect x="608" y="58" width="240" height="150" rx="8" fill="#12161f" stroke="#30363d" stroke-width="1"/>
  <text x="624" y="80" class="mono label">ENGINEER PROFILE</text>
  <line x1="624" y1="90" x2="832" y2="90" stroke="#30363d" stroke-width="0.8"/>

  <text x="624" y="112" class="mono" font-size="11" fill="#8b949e">PEAK TIME</text>
  <text x="624" y="128" class="mono" font-size="13" font-weight="700" fill="#f97316">{xml_esc(peak_window)}</text>

  <text x="624" y="152" class="mono" font-size="11" fill="#8b949e">FOCUS DOMAIN</text>
  <text x="624" y="168" class="mono" font-size="12" font-weight="600" fill="#3fb950">AI × Backend × HPC Systems</text>

  <text x="624" y="192" class="mono" font-size="10" fill="#6e7681">{total_samples} commits sampled · IST</text>
</svg>
'''
    (OUT_DIR / "coding_habits.svg").write_text(svg, encoding="utf-8")


def build_languages(repos):
    totals = Counter()
    for repo in repos:
        lang_url = repo.get("languages_url")
        if not lang_url:
            continue
        langs = api_get(lang_url)
        if isinstance(langs, dict):
            for k, v in langs.items():
                if isinstance(v, (int, float)) and v > 0:
                    totals[k] += int(v)

    grand_total = sum(totals.values())
    if grand_total == 0:
        entries = [("No data yet", 0, "#6e7681")]
    else:
        ranked = totals.most_common()
        top = ranked[:5]
        rest = sum(v for _, v in ranked[5:])
        entries = []
        for idx, (name, bcount) in enumerate(top):
            color = LANG_COLORS.get(name, FALLBACK_COLORS[idx % len(FALLBACK_COLORS)])
            entries.append((name, bcount, color))
        if rest > 0:
            entries.append(("Others", rest, LANG_COLORS["Others"]))

    seg_svg = []
    cur_x = 46.0
    for i, (name, bcount, color) in enumerate(entries):
        if grand_total == 0:
            w = 530.0
        elif i == len(entries) - 1:
            w = max(0.0, 46.0 + 530.0 - cur_x)
        else:
            w = (bcount / grand_total) * 530.0
        seg_svg.append(f'    <rect x="{cur_x:.1f}" y="92" width="{w:.1f}" height="12" fill="{color}"/>')
        cur_x += w

    grid_svg = []
    for i, (name, bcount, color) in enumerate(entries[:6]):
        col = i // 3
        row = i % 3
        cy = 130 + row * 26
        ty = cy + 4
        if col == 0:
            cx, lx, bx, px = 52, 64, 224, 282
        else:
            cx, lx, bx, px = 316, 328, 498, 560
        disp_name = truncate(LANG_ALIASES.get(name, name), 13)
        pct = (bcount / grand_total) * 100 if grand_total > 0 else 0.0
        grid_svg.append(
            f'  <circle cx="{cx}" cy="{cy}" r="4" fill="{color}"/>\n'
            f'  <text x="{lx}" y="{ty}" class="mono" font-size="12" font-weight="600" fill="#e6edf3">{xml_esc(disp_name)}</text>\n'
            f'  <text x="{bx}" y="{ty}" class="mono subtext" text-anchor="end">{fmt_bytes(bcount)}</text>\n'
            f'  <text x="{px}" y="{ty}" class="mono" font-size="12" font-weight="700" fill="{color}" text-anchor="end">{pct:.1f}%</text>'
        )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 230" width="880" height="230">
  <defs>
    <linearGradient id="langBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0a0e17"/>
      <stop offset="50%" stop-color="#0d1117"/>
      <stop offset="100%" stop-color="#14100c"/>
    </linearGradient>
    <clipPath id="langBarClip">
      <rect x="46" y="92" width="530" height="12" rx="6"/>
    </clipPath>
  </defs>
  <style>
    .mono {{ font-family: 'Fira Code', 'SF Mono', Consolas, Monaco, monospace; }}
    .title {{ font-size: 13px; font-weight: 700; fill: #f97316; letter-spacing: 1px; }}
    .label {{ font-size: 11px; font-weight: 600; fill: #8b949e; }}
    .subtext {{ font-size: 11px; fill: #6e7681; }}
  </style>
  <rect x="1" y="1" width="878" height="228" rx="12" fill="url(#langBg)" stroke="#7c2d12" stroke-width="1.5"/>
  <text x="32" y="34" class="mono title">&gt; TELEMETRY :: MOST USED LANGUAGES &amp; CODEBASE DISTRIBUTION</text>
  <line x1="32" y1="44" x2="848" y2="44" stroke="#30363d" stroke-width="1"/>

  <rect x="32" y="58" width="560" height="150" rx="8" fill="#12161f" stroke="#30363d" stroke-width="1"/>
  <text x="46" y="78" class="mono label">PRIMARY LANGUAGES BY BYTE VOLUME</text>
  <g clip-path="url(#langBarClip)">
{chr(10).join(seg_svg)}
  </g>
{chr(10).join(grid_svg)}

  <rect x="608" y="58" width="240" height="150" rx="8" fill="#12161f" stroke="#30363d" stroke-width="1"/>
  <text x="624" y="80" class="mono label">SYSTEMS &amp; CODEBASE</text>
  <line x1="624" y1="90" x2="832" y2="90" stroke="#30363d" stroke-width="0.8"/>

  <text x="624" y="112" class="mono" font-size="11" fill="#8b949e">PRIMARY STACK</text>
  <text x="624" y="128" class="mono" font-size="13" font-weight="700" fill="#f97316">Java · Python · C++</text>

  <text x="624" y="152" class="mono" font-size="11" fill="#8b949e">SYSTEMS &amp; HPC</text>
  <text x="624" y="168" class="mono" font-size="12" font-weight="600" fill="#3fb950">Linux · Slurm · Docker</text>

  <text x="624" y="192" class="mono" font-size="10" fill="#6e7681">Scanned {len(repos)} public repos</text>
</svg>
'''
    (OUT_DIR / "languages.svg").write_text(svg, encoding="utf-8")


def build_pull_requests():
    q_all = urllib.parse.quote(f"author:{USERNAME} type:pr")
    q_merged = urllib.parse.quote(f"author:{USERNAME} type:pr is:merged")
    q_open = urllib.parse.quote(f"author:{USERNAME} type:pr is:open")

    res_all = api_get(f"https://api.github.com/search/issues?q={q_all}&per_page=100") or {}
    time.sleep(0.5)
    res_merged = api_get(f"https://api.github.com/search/issues?q={q_merged}&per_page=1") or {}
    time.sleep(0.5)
    res_open = api_get(f"https://api.github.com/search/issues?q={q_open}&per_page=1") or {}

    total_prs = int(res_all.get("total_count", 0))
    merged_prs = int(res_merged.get("total_count", 0))
    open_prs = int(res_open.get("total_count", 0))
    merge_ratio = round((merged_prs / total_prs) * 100) if total_prs > 0 else 0
    bar_w = round((merge_ratio / 100) * 360)

    repo_counts = Counter()
    for item in res_all.get("items", []):
        rurl = item.get("repository_url", "")
        parts = rurl.rstrip("/").split("/")
        if len(parts) >= 2:
            repo_counts[f"{parts[-2]}/{parts[-1]}"] += 1

    # Show external/upstream repos first, then own repos
    sorted_repos = sorted(
        repo_counts.items(),
        key=lambda kv: (kv[0].lower().startswith(f"{USERNAME.lower()}/"), -kv[1]),
    )[:4]

    repo_rows = []
    if not sorted_repos:
        repo_rows.append(
            '  <g transform="translate(448, 128)">\n'
            '    <circle cx="6" cy="-4" r="3.5" fill="#6e7681"/>\n'
            '    <text x="18" y="0" class="mono" font-size="12" fill="#8b949e">No public PRs recorded yet</text>\n'
            '  </g>'
        )
    else:
        for i, (repo_name, cnt) in enumerate(sorted_repos):
            y = 118 + i * 26
            is_ext = not repo_name.lower().startswith(f"{USERNAME.lower()}/")
            dot_color = "#3fb950" if is_ext else "#f97316"
            role = "CONTRIBUTOR" if is_ext else "OWNER"
            repo_rows.append(
                f'  <g transform="translate(448, {y})">\n'
                f'    <circle cx="6" cy="-4" r="3.5" fill="{dot_color}"/>\n'
                f'    <text x="18" y="0" class="mono" font-size="12" font-weight="600" fill="#e6edf3">{xml_esc(truncate(repo_name, 30))}</text>\n'
                f'    <text x="380" y="0" class="mono subtext" text-anchor="end">{role} ({cnt})</text>\n'
                f'  </g>'
            )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 230" width="880" height="230">
  <defs>
    <linearGradient id="prBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0a0e17"/>
      <stop offset="50%" stop-color="#0d1117"/>
      <stop offset="100%" stop-color="#14100c"/>
    </linearGradient>
    <linearGradient id="prBarGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#f97316"/>
      <stop offset="100%" stop-color="#3fb950"/>
    </linearGradient>
    <filter id="prGlow" x="-10%" y="-40%" width="120%" height="180%">
      <feGaussianBlur stdDeviation="2.5" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>
  <style>
    .mono {{ font-family: 'Fira Code', 'SF Mono', Consolas, Monaco, monospace; }}
    .title {{ font-size: 13px; font-weight: 700; fill: #f97316; letter-spacing: 1px; }}
    .label {{ font-size: 11px; font-weight: 600; fill: #8b949e; }}
    .stat-val {{ font-size: 26px; font-weight: 700; }}
    .subtext {{ font-size: 10.5px; fill: #8b949e; }}
  </style>
  <rect x="1" y="1" width="878" height="228" rx="12" fill="url(#prBg)" stroke="#7c2d12" stroke-width="1.5"/>
  <text x="32" y="36" class="mono title">&gt; TELEMETRY :: PULL REQUESTS &amp; OPEN-SOURCE IMPACT</text>
  <line x1="32" y1="46" x2="848" y2="46" stroke="#30363d" stroke-width="1"/>

  <rect x="32" y="62" width="120" height="74" rx="8" fill="#12161f" stroke="#30363d" stroke-width="1"/>
  <text x="44" y="82" class="mono label">TOTAL PRs</text>
  <text x="44" y="118" class="mono stat-val" fill="#f97316">{total_prs}</text>

  <rect x="164" y="62" width="120" height="74" rx="8" fill="#12161f" stroke="#30363d" stroke-width="1"/>
  <text x="176" y="82" class="mono label">MERGED</text>
  <text x="176" y="118" class="mono stat-val" fill="#3fb950">{merged_prs}</text>

  <rect x="296" y="62" width="120" height="74" rx="8" fill="#12161f" stroke="#30363d" stroke-width="1"/>
  <text x="308" y="82" class="mono label">OPEN / REVIEW</text>
  <text x="308" y="118" class="mono stat-val" fill="#f59e0b">{open_prs}</text>

  <rect x="32" y="152" width="384" height="60" rx="8" fill="#12161f" stroke="#30363d" stroke-width="1"/>
  <text x="44" y="172" class="mono label">MERGE VELOCITY RATIO</text>
  <text x="404" y="172" class="mono" font-size="12" font-weight="700" fill="#3fb950" text-anchor="end">{merge_ratio}%</text>
  <rect x="44" y="184" width="360" height="12" rx="6" fill="#21262d"/>
  <rect x="44" y="184" width="{bar_w}" height="12" rx="6" fill="url(#prBarGrad)" filter="url(#prGlow)"/>

  <rect x="432" y="62" width="416" height="150" rx="8" fill="#12161f" stroke="#30363d" stroke-width="1"/>
  <text x="448" y="84" class="mono label">KEY REPOSITORIES &amp; UPSTREAM TARGETS</text>
  <line x1="448" y1="94" x2="832" y2="94" stroke="#30363d" stroke-width="0.8"/>
{chr(10).join(repo_rows)}
</svg>
'''
    (OUT_DIR / "pull_requests.svg").write_text(svg, encoding="utf-8")


def build_recent_activity(events):
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    rows = []

    for ev in events:
        if len(rows) >= 5:
            break
        etype = ev.get("type", "")
        repo = (ev.get("repo") or {}).get("name", "")
        payload = ev.get("payload") or {}
        ts_str = ev.get("created_at", "")
        try:
            dt_utc = datetime.datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            when = rel_time(dt_utc, now_utc)
        except ValueError:
            when = ""

        badge = color = desc = None
        if etype == "PushEvent":
            commits = payload.get("commits") or []
            count = payload.get("size") or len(commits)
            badge, color = "PUSHED", "#f97316"
            if count:
                desc = f"Pushed {count} commit{'s' if count != 1 else ''} to {repo}"
            else:
                desc = f"Pushed updates to {repo}"
        elif etype == "PullRequestEvent":
            action = payload.get("action", "")
            pr = payload.get("pull_request") or {}
            num = pr.get("number") or payload.get("number")
            title = (pr.get("title") or "").strip()
            if action == "closed" and pr.get("merged"):
                badge, color = "PR MERGED", "#3fb950"
                desc = f"Merged PR #{num}: {title}" if title else f"Merged PR #{num} in {repo}"
            elif action in ("opened", "reopened", "closed"):
                badge, color = f"PR {action.upper()}", "#f59e0b"
                desc = f"{action.capitalize()} PR #{num}: {title}" if title else f"{action.capitalize()} PR #{num} in {repo}"
        elif etype == "IssuesEvent":
            action = payload.get("action", "")
            issue = payload.get("issue") or {}
            num = issue.get("number")
            title = (issue.get("title") or "").strip()
            if action in ("opened", "closed", "reopened"):
                badge, color = "ISSUE", "#eab308"
                desc = f"{action.capitalize()} issue #{num}: {title}" if title else f"{action.capitalize()} issue #{num} in {repo}"
        elif etype == "WatchEvent":
            badge, color = "STARRED", "#f59e0b"
            desc = f"Starred repository {repo}"
        elif etype == "CreateEvent":
            ref_type = payload.get("ref_type", "repository")
            ref = payload.get("ref") or ""
            badge, color = "CREATED", "#10b981"
            desc = f"Created {ref_type} {ref} in {repo}" if ref else f"Created repository {repo}"
        elif etype == "ForkEvent":
            badge, color = "FORKED", "#fb923c"
            desc = f"Forked repository {repo}"
        elif etype == "ReleaseEvent":
            tag = (payload.get("release") or {}).get("tag_name", "")
            badge, color = "RELEASE", "#3fb950"
            desc = f"Released {tag} in {repo}" if tag else f"Published release in {repo}"
        elif etype == "PublicEvent":
            badge, color = "PUBLIC", "#3fb950"
            desc = f"Open-sourced repository {repo}"

        if badge and desc:
            rows.append((badge, color, truncate(desc, 68), when))

    while len(rows) < 5:
        rows.append(("IDLE", "#6e7681", "Awaiting next public GitHub event", "—"))

    rows_svg = []
    for i, (badge, color, desc, when) in enumerate(rows):
        y = 58 + i * 40
        rows_svg.append(
            f'  <rect x="32" y="{y}" width="816" height="34" rx="6" fill="#12161f" stroke="#30363d" stroke-width="0.8"/>\n'
            f'  <rect x="42" y="{y + 8}" width="96" height="18" rx="4" fill="{color}22" stroke="{color}" stroke-width="1"/>\n'
            f'  <text x="90" y="{y + 21}" class="mono badge" fill="{color}" text-anchor="middle">{xml_esc(badge)}</text>\n'
            f'  <text x="152" y="{y + 21}" class="mono desc">{xml_esc(desc)}</text>\n'
            f'  <text x="836" y="{y + 21}" class="mono time" text-anchor="end">{xml_esc(when)}</text>'
        )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 270" width="880" height="270">
  <defs>
    <linearGradient id="actBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0a0e17"/>
      <stop offset="50%" stop-color="#0d1117"/>
      <stop offset="100%" stop-color="#14100c"/>
    </linearGradient>
  </defs>
  <style>
    .mono {{ font-family: 'Fira Code', 'SF Mono', Consolas, Monaco, monospace; }}
    .title {{ font-size: 13px; font-weight: 700; fill: #f97316; letter-spacing: 1px; }}
    .time {{ font-size: 11px; fill: #6e7681; }}
    .desc {{ font-size: 12px; font-weight: 500; fill: #e6edf3; }}
    .badge {{ font-size: 10px; font-weight: 700; letter-spacing: 0.5px; }}
  </style>
  <rect x="1" y="1" width="878" height="268" rx="12" fill="url(#actBg)" stroke="#7c2d12" stroke-width="1.5"/>
  <text x="32" y="34" class="mono title">&gt; TELEMETRY :: LIVE ACTIVITY FEED &amp; REAL-TIME EVENTS</text>
  <line x1="32" y1="44" x2="848" y2="44" stroke="#30363d" stroke-width="1"/>
{chr(10).join(rows_svg)}
</svg>
'''
    (OUT_DIR / "recent_activity.svg").write_text(svg, encoding="utf-8")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    repos = fetch_repos()
    events = fetch_events()
    print(f"Fetched {len(repos)} public non-fork repos and {len(events)} recent public events.")
    build_coding_habits(repos, events)
    build_languages(repos)
    build_pull_requests()
    build_recent_activity(events)
    print("Generated all 4 telemetry SVGs in assets/metrics/.")


if __name__ == "__main__":
    main()
