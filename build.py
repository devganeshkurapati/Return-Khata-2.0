"""Builds data.json from AMFI's official NAV files."""
import calendar, json, re, time, urllib.request
from datetime import date, datetime, timedelta

BASE = "https://portal.amfiindia.com/"
PERIODS = ["1D","1W","2W","1M","2M","3M","4M","5M","6M","YTD","1Y","3Y","5Y"]
YEARS = {"3Y": 3, "5Y": 5}

def get(path):
    for i in range(4):
        try:
            req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0"})
            return urllib.request.urlopen(req, timeout=300).read().decode("utf-8", "ignore")
        except Exception:
            if i == 3: raise
            time.sleep(20)

def rows(text):
    for line in text.splitlines():
        p = [x.strip() for x in line.split(";")]
        if len(p) >= 6 and p[0].isdigit():
            try:
                d = datetime.strptime(p[-1], "%d-%b-%Y").date(); nav = float(p[-2])
            except ValueError:
                continue
            if nav > 0: yield p, d, nav

def back(d, months):
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))

def target(p, d):
    if p == "1D": return d - timedelta(1)
    if p == "1W": return d - timedelta(7)
    if p == "2W": return d - timedelta(14)
    if p == "YTD": return date(d.year - 1, 12, 31)
    return back(d, int(p[:-1]) * (12 if p[-1] == "Y" else 1))

def schemes():
    cat, out = "Other", {}
    for line in get("spages/NAVAll.txt").splitlines():
        if "Schemes" in line and "(" in line and ";" not in line:
            cat = line[line.index("(") + 1:line.rindex(")")].strip()
            continue
        for p, d, nav in rows(line):
            extra = p[4:6] if len(p) >= 8 else ["", ""]
            out[p[0]] = [p[3], extra[0], extra[1], cat, d, nav]
    latest = max(v[4] for v in out.values() if v[4] <= date.today())
    # running funds only: NAV published in the last 7 days
    return latest, {k: v for k, v in out.items() if latest - timedelta(7) <= v[4] <= latest}

def momentum(funds, result, latest):
    """Trend and 4-check score for 2-week to 2-month holding."""
    ix = {p: i for i, p in enumerate(PERIODS)}
    text = {k: " ".join(f[:4]).lower() for k, f in funds.items()}
    dg = [k for k, t in text.items() if "regular" not in t and "idcw" not in t and "dividend" not in t]
    nifty = [k for k in dg if "nifty 50 index" in text[k] and "direct" in text[k]]
    nifty.sort(key=lambda k: "uti" not in text[k])
    n1, above = None, None
    if nifty:
        n = nifty[0]
        n1 = result[n][ix["1M"]]
        hist, end = {}, latest
        for _ in range(3):
            url = "DownloadNAVHistoryReport_Po.aspx?frmdt={:%d-%b-%Y}&todt={:%d-%b-%Y}".format(end - timedelta(29), end)
            for r, d, nav in rows(get(url)):
                if r[0] == n: hist[d] = nav
            end -= timedelta(30)
        last = [hist[d] for d in sorted(hist)][-50:]
        if len(last) == 50: above = funds[n][5] > sum(last) / 50
    def median(cat, p):
        v = sorted(result[k][ix[p]] for k in dg if funds[k][3] == cat and result[k][ix[p]] is not None)
        return v[len(v) // 2] if len(v) >= 3 else None
    cats = {funds[k][3] for k in dg}
    med = {p: {c: median(c, p) for c in cats} for p in ("2W", "3M")}
    def rank(c, p):
        v = [x for x in med[p].values() if x is not None]
        m = med[p].get(c)
        return None if m is None else sum(x <= m for x in v) / len(v)
    breadth, better = {}, {}
    for c in cats:
        v = [result[k][ix["1M"]] for k in dg if funds[k][3] == c and result[k][ix["1M"]] is not None]
        breadth[c] = sum(x > n1 for x in v) / len(v) > 0.6 if len(v) >= 3 and n1 is not None else None
        a, b = rank(c, "2W"), rank(c, "3M")
        better[c] = None if a is None or b is None else a > b
    out = {}
    for k, f in funds.items():
        t = [result[k][ix[p]] for p in ("2W", "1M", "2M")]
        trend = None if None in t else 1 if min(t) > 0 else -1 if max(t) < 0 else 0
        r = result[k][ix["1M"]]
        checks = [None if r is None or n1 is None else r > n1, breadth.get(f[3]), better.get(f[3]), above]
        if any(w in f[3].lower() for w in ("debt", "liquid", "income", "gilt", "money")):
            checks = [None] * 4
        out[k] = [trend, checks]
    return out, above

def main():
    latest, funds = schemes()
    if len(funds) < 1000: raise SystemExit("AMFI file looks incomplete; keeping old data")
    result = {k: [] for k in funds}
    for p in PERIODS:
        end = target(p, latest)
        url = "DownloadNAVHistoryReport_Po.aspx?frmdt={:%d-%b-%Y}&todt={:%d-%b-%Y}".format(end - timedelta(18), end)
        hist = {}
        for r, d, nav in rows(get(url)):
            if r[0] in funds: hist.setdefault(r[0], {})[d] = nav
        if not hist: raise SystemExit("No history for " + p + "; keeping old data")
        for k, f in funds.items():
            t = target(p, f[4])
            old = [d for d in hist.get(k, {}) if t - timedelta(10) <= d <= t]
            value = None
            if old:
                ratio = f[5] / hist[k][max(old)]
                # a huge jump usually means a unit split: show blank, not a wrong %
                if p in YEARS or 0.55 < ratio < 2.5:
                    value = round((ratio ** (1 / YEARS.get(p, 1)) - 1) * 100, 2)
            result[k].append(value)
        print(p, "done")
    mom, above = momentum(funds, result, latest)
    try:
        from health import health
        tags = health(funds, latest)
    except Exception as e:
        print("health tags failed:", e)
        tags = {}
    data = [[f[0], f[1], f[2], f[3], f[4].isoformat(), f[5], result[k], mom[k], tags.get(k)] for k, f in funds.items()]
    with open("data.json", "w") as out:
        json.dump({"asof": latest.isoformat(), "periods": PERIODS, "niftyAbove": above, "funds": data}, out, separators=(",", ":"))
    print(len(data), "funds saved")

if __name__ == "__main__": main()
