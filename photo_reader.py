"""Read bill photos with PaddleOCR's models on this computer: English, Marathi and Hindi print, and clear handwritten figures.

Free, and nothing is sent anywhere. The reader lives in its own environment (.venv-reader, see requirements-reader.txt).
Without it, FieldLedger keeps using Tesseract. Every photo is read twice at two sizes. A date or an amount is offered only
when the two readings do not disagree, and it is always a suggestion: Accounts check it with the photo.
"""
import atexit
import json
import math
import os
import re
import subprocess
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

from database import now

ROOT = Path(__file__).resolve().parent
SIZES = (960, 1200)  # The quick one first.
WAIT = 240  # Seconds for one photo. A stuck reader is stopped and Tesseract is used.
REST = 900  # An unused reader is closed after this long, to free its memory.
_lock = threading.Lock()
_worker = None
_used = 0.0


def interpreter():
    path = Path(os.environ.get("FIELDLEDGER_READER") or ROOT / ".venv-reader" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    return path if path.is_file() else None


def available():
    return bool(interpreter()) and os.environ.get("FIELDLEDGER_OCR_ENGINE", "auto").lower() != "tesseract"


def _stop():
    global _worker
    if _worker:
        _worker.kill()
        _worker.wait()
        _worker = None


atexit.register(_stop)


def _rest():
    with _lock:
        if _worker and time.monotonic() - _used >= REST - 1:
            _stop()


def _ask(job):
    """One photo at a time: the reader already uses every processor core."""
    global _worker, _used
    with _lock:
        if not _worker or _worker.poll() is not None:
            flags = (subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) if os.name == "nt" else 0
            _worker = subprocess.Popen([str(interpreter()), str(ROOT / "photo_reader_worker.py")], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf8", creationflags=flags)
        late = threading.Timer(WAIT, _worker.kill)
        late.start()
        try:
            _worker.stdin.write(json.dumps(job) + "\n")
            _worker.stdin.flush()
            answer = json.loads(_worker.stdout.readline() or '{"error": "The reader stopped."}')
        except (OSError, ValueError) as error:
            answer = dict(error=str(error))
        finally:
            late.cancel()
        if "passes" not in answer:
            _stop()
            raise RuntimeError(answer.get("error", "The reader stopped."))
        _used = time.monotonic()
        idle = threading.Timer(REST, _rest)
        idle.daemon = True
        idle.start()
        return answer["passes"]


def _sure(found):
    """A single printed ticket whose date and fare were read with no doubt. It needs no second reading."""
    e = one_reading(found)
    from supervisor_bills import _is_ticket
    if not (_is_ticket(e["text"].lower()) and e["tickets"] == 1 and e["date"] and e["amount"]):
        return False
    proof = [b["score"] for b in found if dates(tidy(b["text"])) or re.search(r"(?i)\b(?:rs|inr)\b", tidy(b["text"]))]
    return len(proof) >= 2 and min(proof) >= .9


def blocks(im, once=lambda found: False):
    """The text blocks of a photo, one list for each size. The second size is skipped when once() is content with the first."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "photo.png"
        im.convert("RGB").save(path, compress_level=1)
        passes = []
        for size in SIZES:
            passes += _ask(dict(path=str(path), sizes=[size]))
            if once(passes[0]):
                break
        return passes


def one_size(im, size):
    """The text blocks of a photo from one reading."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "photo.png"
        im.convert("RGB").save(path, compress_level=1)
        return _ask(dict(path=str(path), sizes=[size]))[0]


def table(im, columns):
    """The words in each column of a ruled sheet, after the photo was made straight, or None when it has another number of columns."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "photo.png"
        im.convert("L").save(path, compress_level=1)
        return _ask(dict(path=str(path), columns=columns))


# --- From blocks to lines -------------------------------------------------------------------------------------------

def placed(found):
    """Blocks with x, y and height after turning a tilted photo straight."""
    tilts = sorted(math.atan2(b["box"][1][1] - b["box"][0][1], b["box"][1][0] - b["box"][0][0])
                   for b in found if b["box"][1][0] - b["box"][0][0] > 60)
    a = tilts[len(tilts) // 2] if tilts else 0
    cos, sin = math.cos(-a), math.sin(-a)
    out = []
    for b in found:
        points = [(x * cos - y * sin, x * sin + y * cos) for x, y in b["box"]]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        out.append(dict(text=b["text"].strip(), score=b["score"], left=min(xs), right=max(xs), x=sum(xs) / 4, y=sum(ys) / 4,
                        height=(math.dist(points[0], points[3]) + math.dist(points[1], points[2])) / 2))
    return out


def lines(found):
    """Words on one line together, so that a label keeps its figure."""
    rows = []
    for b in sorted(placed(found), key=lambda b: b["y"]):
        if rows and abs(b["y"] - sum(x["y"] for x in rows[-1]) / len(rows[-1])) < .5 * min(b["height"], rows[-1][-1]["height"]):
            rows[-1].append(b)
        else:
            rows.append([b])
    return [" ".join(b["text"] for b in sorted(r, key=lambda b: b["left"])) for r in rows]


DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def tidy(line):
    """The usual slips of the reader inside figures: O for 0, l for 1, a bar for a slash, and /- read as 1-."""
    line = line.translate(DIGITS)
    # A printed rupee sign looks like the letter र to the reader: "Total र100.00", "Amount (र)".
    line = re.sub(r"(?<![\u0900-\u097f])र(?=\s?\d|\))", "₹", line)
    line = re.sub(r"(?<=\d)[oO]|[oO](?=[\d.]*\d)(?<![A-Za-z][oO])", "0", line)
    line = re.sub(r"(?<=[\d₹])[lI](?=[\d.])", "1", line)
    line = re.sub(r"(?i)\b([rb]s[. (]{0,4}\d{1,4}0)[17]\s*[-–—]", r"\1/-", line)
    line = re.sub(r"(?i)[rb]s\.\s?[ID]{0,2}(?=\d)", " Rs.", line)
    line = re.sub(r"(?<![\w)])\((?=\d{3,}(?![\d)]))", "1", line)
    # A handwritten Marathi ५० looks like "yo" to the reader.
    return re.sub(r"(?<!\w)[yY][oO0](?=π|h|\s|$)", "50 ", line)


_DATE = r"(\d{1,2})\s*[/|\\\]\[)(lI.\-]\s*(\d{1,2})\s*[/|\\\]\[)(lI.\-]{1,2}\s*(20\d{2}(?=\d{2}:|\D|$)|\d{2}(?!\d))"
# Handwritten slashes are often read as 1: 23110126 or 2310126 is 23/10/26. Only when it stands alone or after "Date".
_RUN = r"(?:^|date|\s)[^\d\s]{0,5}(\d{2})1?(0[1-9]|1[0-2])\s?1(20\d{2}|\d{2})$"
_RUN_HALF = r"(?<!\d)(\d{2})1(0[1-9]|1[0-2])/(20\d{2})"


def dates(line):
    """Dates written on a line. A digit run glued to the front, such as a ticket number, is cut off."""
    year = int(now()[:4])
    out = []
    line = re.sub(r"(?<!\d)([1-3])s(?=\s*[/|])", r"\g<1>5", line)
    figures = re.sub(r"[lI|]", "1", re.sub(r"(?<=[\dlI|])o", "0", line)).strip()
    for m in [*re.finditer(_DATE, line)] or [*re.finditer(_RUN_HALF, line)] or [*re.finditer(_RUN, figures, re.I)]:
        d, mo, y = int(m[1]), int(m[2]), int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        if 1 <= d <= 31 and 1 <= mo <= 12 and year - 1 <= y <= year and f"{y:04d}-{mo:02d}-{d:02d}" <= now()[:10]:
            out.append(f"{y:04d}-{mo:02d}-{d:02d}")
    return out


def _slip_amount(rows):
    """A handwritten slip: the price beside the item, written again below the line as the total."""
    seen = Counter()
    for line in rows:
        if dates(line):
            continue
        for n in re.findall(r"(?<![\w.,/|-])(\d{2,5})(?:\s*/\s*-?|\s*[-–—=]+)?(?![\w.,/|])", line):
            seen[n] += 1
    twice = [n for n, k in seen.items() if k >= 2]
    return twice[0] if len(twice) == 1 else ""


def one_reading(found):
    """dict(text, date, amount, category, tickets, whole_sheet) from one reading of the photo."""
    import supervisor_bills as sb
    rows = [tidy(x) for x in lines(found)]
    text = "\n".join(rows)
    low = text.lower()
    out = dict(text=text, date="", amount="", category="", tickets=1, fares=[])
    base = sb.guess(text)
    out["category"] = base["category"]
    if base.get("whole_sheet"):
        return dict(out, whole_sheet=True)
    days = Counter(d for line in rows for d in dates(line))
    if sb._is_ticket(low):
        fares = sb._fares(low)
        # The same ticket prints each of these once, so the count is the number of tickets in the photo.
        out["tickets"] = max(1, *(len(re.findall(p, low)) for p in sb._EACH_TICKET))
        out["fares"] = fares if len(fares) == out["tickets"] else []
        out["date"] = days.most_common(1)[0][0] if days else base["date"]
        out["amount"] = str(sum(map(int, out["fares"]))) if out["fares"] else ""
        return out
    if len(days) == 1:
        out["date"] = next(iter(days))
    elif not days:
        out["date"] = base["date"]
    out["several"] = len(days) > 1
    out["amount"] = sb._amount(low) or base["amount"] or _slip_amount(rows)
    return out


def _same(a, b):
    """One value from two readings: empty when they disagree."""
    return a if not b or a == b else b if not a else ""


def reading(passes):
    """The text of both readings, and what they agree on as one plain line that supervisor_bills.guess() uses."""
    each = [one_reading(p) for p in passes]
    text = "\n".join(e["text"] for e in each)
    if any(e.get("whole_sheet") for e in each):
        start, end = period(passes)
        ddmm = lambda x: "/".join(reversed(x.split("-")))
        return each[0]["text"] + (f"\n{ddmm(start)} to {ddmm(end)}" if start else "")
    first, second = each[0], each[-1]
    tickets = max(e["tickets"] for e in each)
    date = _same(first["date"], second["date"])
    if tickets > 1:
        found = [e["fares"] for e in each if e["tickets"] == tickets and e["fares"]]
        fares = found[0] if found and all(sorted(f) == sorted(found[0]) for f in found) else []
        text += f"\n[{tickets} tickets in this photo" + (": " + " + ".join(fares) if fares else "") + "]"
        amount = str(sum(map(int, fares))) if fares else ""
    else:
        a, b = first["amount"], second["amount"]
        amount = a if a and b and float(a) == float(b) else _same(a, b)
    if first.get("several") or second.get("several"):
        date = amount = ""  # Two dates usually mean two slips in one photo.
    category = first["category"] or second["category"]
    return text + f"\n[Read from the photo: date {date or '?'}, amount {amount or '?'}, for {category or '?'}]"


def read(im):
    return reading(blocks(im, _sure))


# --- The expense sheet with one row for each date and the expenses across the top --------------------------------------

_HEADS = (("Petrol", r"petrol"), ("Xerox", r"xerox"), ("Travelling", r"travell?ing"), ("Water bottle", r"bottle"), ("Water can", r"can"),
          ("Training", r"trai?ning"), ("Courier", r"courier"), ("Auto", r"auto"), ("Mattress", r"matt?ress"), ("Stationery", r"station[ae]ry"),
          ("Room accessories", r"accessories"), ("Other", r"other( exp\.?)?"))


def period(passes):
    """The two dates on the line "Expenses Period", when both readings show the same two. As (first, last)."""
    seen = set()
    for found in passes:
        for line in lines(found):
            if re.search(r"(?i)period", line):
                pair = [f"20{y}-{m}-{d}" for d, m, y in re.findall(r"(?<!\d)(\d{2})[-/.](\d{2})[-/.](?:20)?(2\d)", line.translate(DIGITS))]
                if len(pair) == 2:
                    seen.add(tuple(pair))
    pair = seen.pop() if len(seen) == 1 else ("", "")
    return pair if pair[0] <= pair[1] else ("", "")


def _figure(text):
    text = text.translate(DIGITS).replace("°", "0").replace(",", "")
    text = re.sub(r"[/\-=.\s]+$", "", text)
    if re.fullmatch(r"[sS5][oO0]", text):
        text = "50"
    text = re.sub(r"(?<=\d)[oO]", "0", text)
    return text if re.fullmatch(r"\d{1,5}(\.\d{1,2})?", text) and float(text) > 0 else ""


def _grid(found, start, end):
    """({(date, category): [figures]}, {category: total}) from one reading, or None when it is another kind of sheet."""
    b = placed(found)
    heads = {}
    for x in b:
        for name, pattern in _HEADS:
            if re.fullmatch(pattern, x["text"].strip().lower()):
                heads.setdefault(name, x)
    total = next((x for x in b if re.fullmatch(r"(?i)total", x["text"])), None)
    if len(heads) < 7 or not total:
        return None
    # The photo is never quite square: the slope of the heading line and of the total line are measured apart.
    row = sorted(heads.values(), key=lambda x: x["x"])
    top = (row[-1]["y"] - row[0]["y"]) / max(1, row[-1]["x"] - row[0]["x"])
    figures = [x for x in b if _figure(x["text"]) and x["x"] > row[0]["x"] - 40]
    across = [x for x in figures if abs(x["y"] - total["y"]) < 25]
    foot = (max(across, key=lambda x: x["x"])["y"] - total["y"]) / max(1, max(x["x"] for x in across) - total["x"]) if across else top
    head_y = row[0]["y"]

    def level(x):
        k = min(1, max(0, (x["y"] - head_y) / max(1, total["y"] - head_y)))
        return x["y"] - (top + (foot - top) * k) * (x["x"] - total["x"])
    from datetime import date, timedelta
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    by_day = {}
    for n in range((last - first).days + 1):
        by_day.setdefault((first + timedelta(days=n)).day, (first + timedelta(days=n)).isoformat())
    rows = []
    for x in b:
        m = re.match(r"(\d{1,2})[-/.](\d{1,2})[-/.]", x["text"].translate(DIGITS))
        when = m and x["x"] < row[0]["x"] and head_y < x["y"] < total["y"] and by_day.get(int(m[1]))
        if when and int(when[5:7]) == int(m[2]):
            rows.append((level(x), when))
    if not rows:
        return None
    foot_y, cells, totals = level(total), {}, {}
    for x in figures:
        name = min(heads, key=lambda h: abs(heads[h]["x"] - x["x"]))
        y = level(x)
        if abs(heads[name]["x"] - x["x"]) > 35 or y < head_y + 12:
            continue
        if abs(y - foot_y) < 20:
            totals[name] = _figure(x["text"])
        elif y < foot_y:
            cells.setdefault((min(rows, key=lambda r: abs(r[0] - y))[1], name), []).append(_figure(x["text"]))
    return cells, totals


def form(im, start, end):
    """Same result as sheet_reader.read(), or None when the photo is not this kind of sheet."""
    import table_sheets
    return table_sheets.expense(table(im, len(_HEADS) + 2), start, end, _HEADS) or _form(blocks(im), start, end)


def _form(passes, start, end):
    grids = [g for g in (_grid(p, start, end) for p in passes) if g]
    if not grids:
        return None
    from itertools import product
    total = lambda figures: sum(map(float, figures))
    out, notes = [], []
    for name, _ in _HEADS:
        days = sorted({d for cells, _ in grids for d, n in cells if n == name})
        if not days:
            continue
        # Each box as either reading saw it. The one way that adds up to the sheet's own total is kept.
        ways = [list(dict.fromkeys(tuple(cells[d, name]) for cells, _ in grids if (d, name) in cells)) for d in days]
        wanted = {float(t[name]) for _, t in grids if t.get(name)}
        fits = [pick for pick in product(*ways) if any(abs(sum(map(total, pick)) - w) < .005 for w in wanted)] if len(days) <= 12 else []
        good = len(fits) == 1
        for d, figures in zip(days, fits[0] if good else [w[0] for w in ways]):
            out.append(dict(date=d, category=name, amount=f"{total(figures):.2f}".removesuffix(".00"), agrees=good and len(days) + len(figures) > 2))
    if not out:
        return None
    if len({x["date"] for x in out}) < 2:
        notes.append("Only one date was clear on this sheet. Check the dates too.")
    return dict(rows=sorted(out, key=lambda x: (x["date"], x["category"])), unread=[], notes=notes)


# --- The wage sheet with the workers down the side and the dates across the top ---------------------------------------

def wage(im, start="", end=""):
    """dict(ulb, start, end, workers=[{name, days={date: plates}, total, agrees}]) or None when it is another kind of sheet."""
    import table_sheets
    ruled = table(im, 9)
    if not ruled:
        return _wage(blocks(im), start, end)
    whole = one_size(im, SIZES[-1])
    plates = next((m[1].replace(",", "") for x in whole if (m := re.search(r"(?i)total\s*plates\D*(\d{1,2},\d{3}|\d{1,5})", x["text"].translate(DIGITS)))), "")
    return table_sheets.wage(ruled, start, end, plates) or _wage(blocks(im), start, end)


def _week(b):
    """The two dates written on the sheet."""
    for line in sorted((x for x in b), key=lambda x: x["y"]):
        near = " ".join(x["text"] for x in sorted(b, key=lambda x: x["left"]) if abs(x["y"] - line["y"]) < line["height"] * .6)
        pair = [f"20{y}-{int(m):02d}-{int(d):02d}" for d, m, y in re.findall(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](?:20)?(2\d)(?!\d)", near.translate(DIGITS))]
        if len(pair) == 2 and pair[0] <= pair[1]:
            return pair
    return "", ""


def _wage_grid(found, start, end):
    from datetime import date, timedelta
    b = placed(found)
    if not (start and end):
        start, end = _week(b)
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        return None
    if not 0 <= (last - first).days <= 31:
        return None
    in_period = {(d.day, d.month): d.isoformat() for d in (first + timedelta(days=n) for n in range((last - first).days + 1))}
    heads = {}
    for x in b:
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})(?:[-/.]\d{2,4})?", x["text"].translate(DIGITS))
        when = m and in_period.get((int(m[1]), int(m[2])))
        if when:
            heads.setdefault(when, x)
    if len(heads) < 2:
        return None
    row = sorted(heads.values(), key=lambda x: x["x"])
    slope = (row[-1]["y"] - row[0]["y"]) / max(1, row[-1]["x"] - row[0]["x"])
    step = min(q["x"] - p["x"] for p, q in zip(row, row[1:]))
    if abs(slope) > .1 or step < 10:
        return None
    level = lambda x: x["y"] - slope * (x["x"] - row[0]["x"])
    head_y, high = row[0]["y"], row[0]["height"]
    total = next((x for x in b if re.fullmatch(r"(?i)total( plates)?", x["text"]) and x["x"] > row[-1]["x"] and abs(level(x) - head_y) < high), None)
    names = []
    for x in sorted((x for x in b if x["x"] < row[0]["x"] - step / 2 and level(x) > head_y + high * .7 and re.search(r"[^\W\d_]{2}", x["text"])), key=level):
        if names and level(x) - level(names[-1][0]) < high * .6:
            names[-1].append(x)
        else:
            names.append([x])
    workers = []
    for n in names:
        parts = sorted(n, key=lambda x: x["left"])
        workers.append(dict(name=re.sub(r"^[\d.) ]+", "", " ".join(x["text"] for x in parts)), y=sum(map(level, n)) / len(n), days={}, total=""))
    if not workers:
        return None
    gap = min((q["y"] - p["y"] for p, q in zip(workers, workers[1:])), default=high * 2)
    for x in b:
        text = re.sub(r"[/\-=.\s]+$", "", x["text"].translate(DIGITS))
        text = re.sub(r"(?<=\d)[oO]|^[oO](?=\d)", "0", text)
        if not re.fullmatch(r"\d{1,5}", text) or level(x) < head_y + high * .7:
            continue
        w = min(workers, key=lambda w: abs(w["y"] - level(x)))
        if abs(w["y"] - level(x)) > gap / 2:
            continue
        if total and abs(x["x"] - total["x"]) < step / 2 + 10:
            w["total"] = str(int(text))
            continue
        when = min(heads, key=lambda d: abs(heads[d]["x"] - x["x"]))
        if abs(heads[when]["x"] - x["x"]) < step / 2:
            w["days"][when] = str(int(text))
    ulb = next((x for x in b if re.match(r"(?i)ulb\b", x["text"])), None)
    town = ulb and " ".join(x["text"] for x in sorted(b, key=lambda x: x["left"]) if x is not ulb and x["x"] > ulb["x"] and abs(level(x) - level(ulb)) < ulb["height"] * .5)
    workers = [w for w in workers if (w["days"] or w["total"]) and not re.match(r"(?i)(grand )?total\b", w["name"])]
    return dict(ulb=town or "", start=start, end=end, workers=workers) if workers else None


def _wage(passes, start, end):
    from itertools import product
    grids = [g for g in (_wage_grid(p, start, end) for p in passes) if g]
    if not grids:
        return None
    best = max(grids, key=lambda g: (len(g["workers"]), sum(len(w["days"]) for w in g["workers"])))
    # Rows can be matched between the readings only when both saw the same number of workers.
    same = [g for g in grids if len(g["workers"]) == len(best["workers"])]
    out = []
    for i, w in enumerate(best["workers"]):
        seen = [g["workers"][i] for g in same]
        days = sorted({d for s in seen for d in s["days"]})
        ways = [list(dict.fromkeys(s["days"][d] for s in seen if d in s["days"])) for d in days]
        totals = {int(s["total"]) for s in seen if s["total"]}
        fits = [pick for pick in product(*ways) if sum(map(int, pick)) in totals] if days and len(days) <= 14 else []
        pick = fits[0] if len(fits) == 1 else [x[0] for x in ways]
        out.append(dict(name=w["name"], days=dict(zip(days, pick)), total=next((s["total"] for s in seen if s["total"]), ""), agrees=len(fits) == 1 and len(days) > 1))
    return dict(best, workers=out)
