"""Parse a NowInStock full_historydetails page into (timestamp_et, status, price) rows, oldest first."""
import re, sys, json
from datetime import datetime
def parse(path):
    s = open(path, encoding="utf-8", errors="replace").read()
    out = []
    for d, t in re.findall(r"<td>([A-Z][a-z]{2} \d\d \d{4} - \d{1,2}:\d\d [AP]M E[SD]T)</td>\s*<td>(.*?)</td>", s, re.S):
        t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip()
        status = "in_stock" if " In Stock" in t else "out_of_stock" if "Out of Stock" in t else "other:" + t[-40:]
        price = re.search(r"\$([\d,]+\.\d\d)", t)
        when = datetime.strptime(d[:-4], "%b %d %Y - %I:%M %p")  # NowInStock shows Eastern time
        out.append({"time_et": when.isoformat(timespec="minutes"), "tz": d[-3:], "status": status,
                    "price_usd": float(price.group(1).replace(",", "")) if price else None, "text": t})
    return sorted(out, key=lambda r: r["time_et"])
if __name__ == "__main__":
    rows = parse(sys.argv[1]); json.dump(rows, open(sys.argv[2], "w"), indent=0)
    print(len(rows), rows[0]["time_et"], rows[-1]["time_et"], {r["status"] for r in rows})
