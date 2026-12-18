"""Step 5a: download the Cleveland Fed's daily inflation nowcasts (all target months since 2013).

The file is the one their nowcasting web page charts from. It holds, for every target
month, the nowcast as it stood on each business day, which is what lets us ask
"what did the nowcast say the day before the CPI release?" without hindsight.
"""

from datetime import datetime, timezone
from pathlib import Path

import requests

URL = "https://www.clevelandfed.org/-/media/files/webcharts/inflationnowcasting/nowcast_month.json"
OUT_DIR = Path("data/raw/clevelandfed")


def main() -> None:
    resp = requests.get(URL, timeout=60, headers={"User-Agent": "apex-research/0.1"})
    resp.raise_for_status()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = OUT_DIR / f"nowcast_month_{stamp}.json"
    path.write_bytes(resp.content)
    print(f"saved {len(resp.content) / 1e6:.1f} MB -> {path}")


if __name__ == "__main__":
    main()
