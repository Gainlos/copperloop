"""Explicit opt-in check of the public Samsung product pages. No scripts are run."""

import argparse
import urllib.request
from pathlib import Path

from copperloop.dockeco import bias
from copperloop.revision import core
from copperloop.transferlab.contract import need


class SamePage(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("unexpected redirect")


def check():
    opener = urllib.request.build_opener(SamePage())
    found = {}
    for part in bias.TYPES:
        link = bias.url(part)
        with opener.open(link, timeout=20) as r:
            need(r.geturl() == link and r.headers.get_content_type() == "text/html", "source")
            data = r.read(2_000_000)
        need(len(data) < 2_000_000, "size")
        found[part] = bias.extract(part, data.decode())
    return found


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fetch", action="store_true", required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    core._fresh(a.out, (Path("docs/evaluation"),))
    core._write_record(a.out, check())
