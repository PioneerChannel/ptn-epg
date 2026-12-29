#!/usr/bin/env python3
"""Build PTN's XMLTV programme guide (EPG) from the online schedule that
pioneerchannel.com and the PTN app use.

Programmes are listed at their scheduled times (8:00, not 8:02). Filler, promos
and "up next" items never appear, because the online schedule does not hold them.
Every programme carries the show's own title and the show's description from the
online schedule. Episode titles are not used (PTN, 2026-12-29).

Usage: epg.py [--source URL_or_file] [--out file.xml] [--days N]
The layout matches the feed Axeltech XPlayout produced (channel id "1",
start/stop as "YYYYMMDDHHMMSS -0500"), so existing readers keep working.
"""
import argparse, json, sys, urllib.request
import xml.dom.minidom
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

SOURCE = "https://pioneerchannel.github.io/ptn-schedule/schedule.json"
CHANNEL_ID, CHANNEL_NAME = "1", "Pioneer Television Network"
GAP_TITLE, GAP_DESC = "Pioneer Channel", "Tune in. Be inspired. Pioneer the future."


def _nth_sunday(year: int, month: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def eastern(ms: int) -> datetime:
    """UTC milliseconds -> US Eastern time (no tz database needed on Windows)."""
    utc = datetime.fromtimestamp(ms / 1000, timezone.utc)
    start = datetime.combine(_nth_sunday(utc.year, 3, 2), datetime.min.time(), timezone.utc) + timedelta(hours=7)
    end = datetime.combine(_nth_sunday(utc.year, 11, 1), datetime.min.time(), timezone.utc) + timedelta(hours=6)
    off = -4 if start <= utc < end else -5
    return utc.astimezone(timezone(timedelta(hours=off)))


def stamp(ms: int) -> str:
    t = eastern(ms)
    return t.strftime("%Y%m%d%H%M%S ") + t.strftime("%z")


def load(source: str) -> dict:
    if source.startswith("http"):
        req = urllib.request.Request(source, headers={"User-Agent": "ptn-epg"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    return json.loads(Path(source).read_text(encoding="utf-8"))


def describe(episode: str, show: str) -> str:
    episode, show = (episode or "").strip(), (show or "").strip()
    if episode and show and episode.rstrip(".") != show.rstrip("."):
        return f"{episode.rstrip('.')}. {show}"
    return episode or show


def build(data: dict, days: int, now_ms: int) -> tuple[str, dict]:
    shows = data.get("shows", {})
    today = eastern(now_ms).replace(hour=0, minute=0, second=0, microsecond=0)
    first, last = int(today.timestamp() * 1000), int((today + timedelta(days=days)).timestamp() * 1000)
    rows, cursor, stats = [], None, {"programmes": 0, "gaps": 0, "no_description": set()}
    for e in sorted(data.get("events", []), key=lambda e: e["when"]["start"]["millis"]):
        s, en = e["when"]["start"]["millis"], e["when"]["end"]["millis"]
        if en <= first or s >= last or en <= s:
            continue
        if cursor is not None and s > cursor:                      # hole in the schedule
            rows.append((cursor, s, GAP_TITLE, GAP_DESC)); stats["gaps"] += 1
        if cursor is not None and s < cursor:                      # overlap: keep the earlier item whole
            s = cursor
            if en <= s:
                continue
        title = e["content"]["summary"]["text"].strip()
        desc = shows.get(title, "").strip()      # show description only; episode lines are left out at PTN's request
        if not desc:
            stats["no_description"].add(title)
        rows.append((s, en, title, desc)); stats["programmes"] += 1
        cursor = en
    out = ['<?xml version="1.0" encoding="utf-8"?>',
           '<tv source-info-name="Pioneer Television Network" source-info-url="https://pioneerchannel.com" generator-info-name="ptn-epg">',
           f'\t<channel id="{CHANNEL_ID}">', f'\t\t<display-name>{escape(CHANNEL_NAME)}</display-name>', '\t</channel>']
    for s, en, title, desc in rows:
        out.append(f'\t<programme channel="{CHANNEL_ID}" start="{stamp(s)}" stop="{stamp(en)}">')
        out.append(f'\t\t<title>{escape(title)}</title>')
        if desc:
            out.append(f'\t\t<desc>{escape(desc)}</desc>')
        out.append('\t</programme>')
    out.append('</tv>')
    stats["from"], stats["to"] = (stamp(rows[0][0]), stamp(rows[-1][1])) if rows else ("", "")
    return "\n".join(out) + "\n", stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=SOURCE)
    ap.add_argument("--out", default="out/epg/XMLTV1.xml")
    ap.add_argument("--days", type=int, default=14)
    a = ap.parse_args()
    data = load(a.source)
    text, stats = build(data, a.days, int(datetime.now(timezone.utc).timestamp() * 1000))
    if not stats["programmes"]:
        print("no programmes found; nothing written"); return 1
    xml.dom.minidom.parseString(text.encode("utf-8"))               # refuse to write a broken file
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}: {stats['programmes']} programmes, {stats['from']} to {stats['to']}, {stats['gaps']} gaps filled")
    if stats["no_description"]:
        print("no description online for: " + "; ".join(sorted(stats["no_description"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
