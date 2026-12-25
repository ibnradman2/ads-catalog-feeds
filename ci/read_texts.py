# -*- coding: utf-8 -*-
"""يقرأ صفحات اللغات المطلوبة في متغيّر DUE ويكتب texts.json (يشغّله texts.yml على GitHub، P-4321)."""
import json
import os
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_english as FE  # noqa: E402


def read(rows, get, pace=1.0):
    out, stop, away = {}, {}, {}
    langs = {x[0] for x in FE.LANGS}
    for store, lang, pid in rows:
        if store not in FE.STORES or lang not in langs or not pid.isdigit() or store in stop:
            continue
        try:
            r = get(f"{FE.STORES[store]}/{lang}/x/p{pid}")
        except requests.RequestException as e:
            stop[store] = type(e).__name__
            continue
        now = FE._now().isoformat(timespec="seconds")
        moved = r.status_code == 200 and not r.url.rstrip("/").endswith(f"/p{pid}")
        away[store] = away.get(store, 0) + 1 if moved else 0
        if r.headers.get("cf-mitigated") or r.status_code not in (200, 404, 410) or away[store] >= 5:
            stop[store] = str(r.status_code)
        elif moved:
            pass      # منتج مخفي يحوّل إلى صفحة أخرى: يُترك وحده. وخمسة متتالية تعني أن المتجر كله يحوّل
        elif r.status_code in (404, 410):
            out[f"{store}|{lang}|{pid}"] = {"gone": True, "at": now}
        else:
            r.encoding = "utf-8"
            title, body = FE.parse_page(r.text)
            if title:
                out[f"{store}|{lang}|{pid}"] = {"title": title, "desc": body, "at": now}
        time.sleep(pace)
    return out, stop


def main():
    rows = [tuple(x.strip().split("|")) for x in os.environ.get("DUE", "").splitlines() if x.count("|") == 2][:260]
    s = requests.Session()
    s.headers["User-Agent"] = FE.UA
    out, stop = read(rows, lambda u: s.get(u, timeout=30))
    with open("texts.json", "w", encoding="utf-8") as f:
        json.dump({"texts": out, "blocked": stop}, f, ensure_ascii=False)
    print(f"قُرئت {len(out)} من {len(rows)} · وقف: {stop or 'لا'}")


if __name__ == "__main__":
    main()
