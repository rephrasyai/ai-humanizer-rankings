"""Tell search engines (Bing, Yandex, Seznam, Naver via IndexNow) about every page in the sitemap.

    python -m pipeline.indexnow            # submit all URLs from site/sitemap.xml
    python -m pipeline.indexnow --wait     # first wait until the deployed site serves the key file and the sitemap

The key is public by design: it sits at the site root as <key>.txt so the engines can check the submission comes from
the site's owner. Google does not use IndexNow; it reads the sitemap (submitted once in Search Console).
"""
import re
import sys
import time

import requests

from .build_site import BASE_URL, DOMAIN
from .common import ROOT, SITE


def key():
    return next(p.stem for p in (ROOT / "static/root").glob("*.txt") if re.fullmatch(r"[0-9a-f]{32}", p.stem))


def wait_live(k, urls, minutes=15):
    """The deploy runs separately (Vercel); wait until the key file and the newest page are live."""
    probe = [f"{BASE_URL}{k}.txt", urls[0]] + [u for u in urls if "/reports/" in u][:1]
    for _ in range(minutes * 6):
        try:
            if all(requests.get(u, timeout=20).status_code == 200 for u in probe):
                return True
        except requests.RequestException:
            pass
        time.sleep(10)
    return False


def main(argv):
    urls = re.findall(r"<loc>([^<]+)</loc>", (SITE / "sitemap.xml").read_text())
    k = key()
    if "--wait" in argv and not wait_live(k, urls):
        sys.exit("site not live yet, IndexNow not sent")
    r = requests.post("https://api.indexnow.org/indexnow", timeout=60, json={
        "host": DOMAIN, "key": k, "keyLocation": f"{BASE_URL}{k}.txt", "urlList": urls})
    print(f"IndexNow: {len(urls)} URLs, HTTP {r.status_code}")
    sys.exit(0 if r.status_code in (200, 202) else 1)


if __name__ == "__main__":
    main(sys.argv[1:])
