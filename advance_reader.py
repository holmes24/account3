"""Read the office's Bank Advance Request Form from a photo or a scan, sideways ones too, with the free reader on this computer.

Every value is only a suggestion that a person checks beside the photo. Amounts are offered only when the rows add up to the
total written on the form; dates only when they fit together. What is not sure stays empty.
"""
import json
import re
from datetime import date, timedelta
from difflib import SequenceMatcher
from itertools import combinations, product

import photo_reader as pr

LABELS = dict(title="BANK ADVANCE REQUEST FORM", date="Date of Advance", name="Name & Dept.", place="For Location", period="For the Period",
              last="Last Advance Received", purpose="Particulars/Purpose", quantity="Quantity", value="Aprox. Value", total="Total (Aprox.) Rs.",
              receiver="Bank Payment Receiver", approved="Approved By", note="This is an Bank payment advance voucher.")
ITEMS = {"Food": ("food", "fooding"), "Local travel": ("travelling", "traveling", "local travelling", "local traveling", "local travel"), "Hotel": ("hotel", "lodging"),
         "Petrol": ("petrol", "diesel"), "Xerox and stationery": ("xerox", "stationery", "printing"), "Travel tickets": ("ticket", "tickets")}
WORDS = ("breakfast", "lunch", "dinner", "bus", "auto", "cab", "train", "metro", "toll", "tea", "water")
_plain = lambda t: re.sub(r"[^a-z]", "", t.lower())
_like = lambda a, b: SequenceMatcher(None, _plain(a), _plain(b)).ratio()


def _box(b):
    xs, ys = [p[0] for p in b["box"]], [p[1] for p in b["box"]]
    return min(xs), min(ys), max(xs), max(ys)


def anchors(found):
    """Where the printed words of the form are. Empty when this is not the form, or it lies on its side."""
    out = {}
    for key, words in LABELS.items():
        best = max(found, key=lambda b: _like(b["text"], words), default=None)
        if best and _like(best["text"], words) >= .78:
            box = _box(best)
            if box[2] - box[0] > box[3] - box[1]:
                out[key] = box
    return out if {"title", "period"} <= set(out) and len(out) >= 8 else {}


def _sideways(found):
    """Most of the words stand on end: the page was photographed or scanned on its side."""
    tall = [b for b in found if len(b["text"]) > 2 and _box(b)[3] - _box(b)[1] > 1.3 * (_box(b)[2] - _box(b)[0])]
    return len(tall) > len(found) / 2


def upright(im):
    """(photo the right way up, places of the printed words, how far it was turned). No places: this is not the form."""
    for turn in (0, 90, 270):
        x = im.rotate(turn, expand=True) if turn else im
        words = pr.one_size(x, 960)
        found = anchors(words)
        if found:
            return x, found, turn
        if not turn and not _sideways(words):
            break
    return im, {}, 0


def _strips(im, at):
    """The handwritten boxes, cut out straight and enlarged, one below the other. Returns the picture and each box's height range."""
    from math import atan2, degrees
    from PIL import Image
    mid = lambda k: ((at[k][0] + at[k][2]) / 2, (at[k][1] + at[k][3]) / 2)
    a, b = ("receiver", "approved") if {"receiver", "approved"} <= set(at) else ("date", "last")
    if {a, b} <= set(at):
        tilt = degrees(atan2(mid(b)[1] - mid(a)[1], mid(b)[0] - mid(a)[0]))
        if .4 < abs(tilt) < 12:
            turned = im.rotate(tilt, expand=False, fillcolor="white", resample=Image.BICUBIC)
            again = anchors(pr.one_size(turned, 960))
            if again:
                im, at = turned, again
    k, cells = im.width / 1000, {}
    line = (at["period"][1] - at["date"][1]) / 4 if "date" in at else 28
    start = max(at[x][2] for x in ("date", "period", "place", "name") if x in at) + 18
    right = at["last"][0] - 8 if "last" in at else start + 210
    if "date" in at:
        cells["date"] = (start, at["date"][1] - line * .9, right, at["date"][3] + line * .35)
    if "place" in at:
        cells["place"] = (start, at["place"][1] - line * 1.3, right, at["place"][3] + line * .1)
    cells["period"] = (start, at["period"][1] - line * .55, start + 480, at["period"][3] + line * .3)
    if {"value", "total", "purpose", "quantity"} <= set(at):
        top, end = at["value"][3] + 8, at["total"][1] - 8
        high = (end - top + 4) / 5
        left, far = at["quantity"][2] + 8, at["value"][2] + 75
        for i in range(5):
            cells[f"value{i}"] = (left, top + high * i - 3, far, top + high * (i + 1) + 5)
            cells[f"text{i}"] = (at["date"][0] if "date" in at else 150, top + high * i - 3, at["quantity"][0] - 6, top + high * (i + 1) + 8)
        cells["total"] = (left, at["total"][1] - 14, far, at["total"][3] + 14)
    return im, cells, k


def _montage(im, cells, k, names, tall=64, clean=False):
    from PIL import Image, ImageOps
    import supervisor_bills as sb
    if clean:
        im = sb._without_lines(im)
        k = im.width / 1000
    parts, y, spans = [], 20, {}
    for n in names:
        if n in cells:
            x0, y0, x1, y1 = cells[n]
            cut = im.convert("RGB").crop((int(max(0, x0) * k), int(max(0, y0) * k), int(min(1000, x1) * k), int(y1 * k)))
            if cut.width > 4 and cut.height > 4:
                cut = cut.resize((max(1, round(cut.width * tall / cut.height)), tall), Image.LANCZOS)
                parts.append((cut, y)); spans[n] = (y, y + tall); y += tall + 26
    page = Image.new("RGB", (960, max(y, 200)), "white")
    for cut, top in parts:
        page.paste(cut, (30, top))
    return page, spans


def read_cells(im, cells, k, names, **how):
    page, spans = _montage(im, cells, k, names, **how)
    scale = page.width / 1000
    got = {n: [] for n in spans}
    for b in pr.one_size(page, max(page.size)):
        x0, y0, x1, y1 = _box(b)
        mid = (y0 + y1) / 2 * scale
        for n, (a, z) in spans.items():
            if a - 10 <= mid <= z + 10:
                got[n].append((x0, b["text"]))
    return {n: " ".join(t for _, t in sorted(v)) for n, v in got.items()}


_SEP = r"[/|\\(\[)lI1]"
_DAY = re.compile(rf"(\d{{1,2}})({_SEP}?)(\d{{1,2}})(?:({_SEP}?)(20\d\d|\d\d))?(?!\d\d)")


def day_marks(text):
    """Every date a handwritten scrawl can stand for, as (place, day, month, year or 0, how good). A slash is often read as 1 or lost."""
    text = re.sub(r"[tT+]\s*[oO0](?=\s*\d)", "~", pr.tidy(text))  # the word "to" between two dates
    text = re.sub(r"\s+", "", text.replace("O", "0").replace("o", "0"))
    out = []
    for i in range(len(text)):
        if not text[i].isdigit():
            continue
        glued = 1.2 if i and text[i - 1].isalnum() else 0  # a letter here is often a misread first figure
        for a, b in product((2, 1), (2, 1)):
            for first, second in product((_SEP, ""), repeat=2):
                for year in (r"(20\d\d)", r"(\d\d)", ""):
                    if not year and second:
                        continue
                    m = re.match(rf"(\d{{{a}}})({first})(\d{{{b}}})({second}){year}" + ("" if year else r"(?!\d)"), text[i:])
                    if not m:
                        continue
                    d, mo = int(m[1]), int(m[3])
                    y = int(m[5]) % 100 if year else 0
                    if not (1 <= d <= 31 and 1 <= mo <= 12):
                        continue
                    marks = sum(1 if s and s in "/|" else .6 if s else 0 for s in (m[2], m[4]))
                    out.append((i, d, mo, y, marks + (1 if y else .2) - glued))
    return out


def _real(d, mo, y):
    try:
        return date(2000 + y, mo, d)
    except ValueError:
        return None


def _top(votes, least):
    """The value most readings point to, or nothing when a second one is close behind."""
    order = sorted(votes.items(), key=lambda v: -v[1])
    if not order or order[0][1] < least or (len(order) > 1 and order[1][1] > order[0][1] * .8):
        return None
    return order[0][0]


def read_days(written, periods, near):
    """(date of advance, first day, last day) as far as they are certain. near: the day the photo came."""
    years = {near.year % 100, (near - timedelta(days=200)).year % 100}
    votes = {}
    for text in written:
        best = {}
        for _, d, mo, y, good in day_marks(text):
            if y in years and _real(d, mo, y):
                best[_real(d, mo, y)] = max(best.get(_real(d, mo, y), 0), good)
        for k, v in best.items():
            votes[k] = votes.get(k, 0) + v
    votes = {k: v for k, v in votes.items() if k <= near + timedelta(days=31)}
    when = _top(votes, 2)
    votes = {}
    for text in periods:
        best, marks = {}, day_marks(text)
        for a, b in product(marks, marks):
            if b[0] < a[0] + 3:
                continue
            for y in ({a[3] or b[3]} if a[3] or b[3] else {when.year % 100} if when else set()):
                start, end = _real(a[1], a[2], a[3] or y), _real(b[1], b[2], b[3] or y)
                if y not in years or not start or not end or not 0 <= (end - start).days <= 31:
                    continue
                if when and not -7 <= (start - when).days <= 31:
                    continue
                best[start, end] = max(best.get((start, end), 0), a[4] + b[4] + (.6 if when and 0 <= (start - when).days <= 3 else 0))
        for k, v in best.items():
            votes[k] = votes.get(k, 0) + v
    pair = _top(votes, 3) or (None, None)
    return when, *pair


def _money(text):
    """A written amount. They are approximate, so a last figure after a nought is the end of "/-" or a badly closed 0."""
    text = pr.tidy(text).replace("O", "0").replace("o", "0")
    m = re.fullmatch(r"\D*(\d[\d,. ]{0,8}\d)\D*", text)
    n = re.sub(r"\D", "", m[1]) if m else ""
    if len(n) >= 4 and n[-1] != "0" and n[-2] == "0":
        n = n[:-1] if len(n) == 5 or n[-1] == "1" else n[:-1] + "0"
    return int(n) if n and 50 <= int(n) <= 50000 and int(n) % 10 == 0 else 0


def read_money(readings):
    """({row: amount}, total) when the rows add up to the written total in the readings; else ({}, 0)."""
    votes = {}
    for r in readings:
        for cell, text in r.items():
            n = _money(text) if cell == "total" or cell.startswith("value") else 0
            if n:
                votes.setdefault(cell, {}).setdefault(n, 0)
                votes[cell][n] += 1
    totals, cells = votes.pop("total", {}), sorted(votes)
    fits = {}
    for size in range(1, len(cells) + 1):
        for chosen in combinations(cells, size):
            for amounts in product(*(votes[c] for c in chosen)):
                if sum(amounts) in totals:
                    left = sum(max(votes[c].values()) for c in cells if c not in chosen)
                    score = totals[sum(amounts)] + sum(votes[c][n] for c, n in zip(chosen, amounts)) - left
                    fits[tuple(zip(chosen, amounts)), sum(amounts)] = score
    best = _top(fits, 3)
    return ({int(c[5:]): n for c, n in best[0]}, best[1]) if best else ({}, 0)


def read_item(texts):
    """(item, purpose) from the words of a row that are on the office's usual list. Other handwriting is left to the person."""
    item, purpose, good = "", [], .72
    for text in texts:
        words = re.findall(r"[A-Za-z]{3,}", text)
        for name, known in ITEMS.items():
            for w in words + [a + b for a, b in zip(words, words[1:])]:
                score = max(_like(w, k) for k in known)
                if score > good:
                    item, good = name, score
        for w in words:
            near = max(WORDS, key=lambda k: _like(w, k))
            if len(w) > 2 and _like(w, near) >= (.99 if len(near) < 5 else .75) and near not in purpose:
                purpose.append(near)
    return item, ", ".join(purpose)


def near_place(readings, known):
    """The town from our own list that the handwriting looks like."""
    best, good = "", .74
    for text in readings:
        for w in re.findall(r"[A-Za-z]{4,}", text):
            for town in known:
                for part in re.findall(r"[A-Za-z]{4,}", town):
                    if _like(w, part) > good and _plain(part) not in ("nagar", "parishad", "panchayat", "mahanagar", "palika", "municipal", "corporation", "council"):
                        best, good = town, _like(w, part)
    return best


def gather(im):
    """(how far the photo was turned, five readings of the boxes, the words of the rows), or None when it is not this form."""
    im, at, turn = upright(im)
    if not at:
        return None
    im, cells, k = _strips(im, at)
    hand = [c for c in cells if not c.startswith("text")]
    readings = [read_cells(im, cells, k, hand, **how) for how in (dict(tall=64), dict(tall=90), dict(tall=64, clean=True), dict(tall=90, clean=True))]
    whole = {c: [] for c in cells}  # the reading of the straightened page, sorted into the same boxes
    for b in pr.one_size(im, 1200):
        x0, y0, x1, y1 = _box(b)
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        for c, (a, top, z, low) in cells.items():
            if a - 15 <= x <= z + 15 and top <= y <= low:
                whole[c].append((x0, b["text"]))
    readings.append({c: " ".join(t for _, t in sorted(v)) for c, v in whole.items()})
    return turn, readings, read_cells(im, cells, k, [c for c in cells if c.startswith("text")])


def understand(turn, readings, words, near):
    """What the readings agree on. Nothing here looks at the photo again."""
    get = lambda c: [r[c] for r in readings if r.get(c)]
    when, start, end = read_days(get("date"), get("period"), near)
    amounts, total = read_money(readings)
    rows = []
    for i, value in sorted(amounts.items()):
        item, purpose = read_item([words.get(f"text{i}", ""), readings[-1].get(f"text{i}", "")])
        rows.append(dict(item=item, purpose=purpose, quantity="", value=str(value)))
    day = lambda d: d.isoformat() if d else ""
    return dict(turn=turn, date=day(when), period_from=day(start), period_to=day(end), rows=rows, total=str(total or ""), place=get("place")[:5])


def read(im, near):
    """What the form says, or None when the photo is not this form."""
    found = gather(im)
    return understand(*found, near) if found else None


def page(raw, ext):
    """The photo, or the first page of a scan."""
    import io
    from contextlib import closing
    from PIL import Image, ImageOps
    if ext == ".pdf":
        import pypdfium2 as pdfium
        with closing(pdfium.PdfDocument(raw)) as pdf:
            return pdf[0].render(scale=2).to_pil().convert("RGB")
    with Image.open(io.BytesIO(raw)) as im:
        return ImageOps.exif_transpose(im).convert("RGB")


def picture(raw, ext, turn):
    """The form the right way up, to show beside the fields."""
    import io
    im = page(raw, ext)
    if turn in (90, 180, 270):
        im = im.rotate(turn, expand=True)
    im.thumbnail((1600, 1600))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue()


HEADING, MARK = "BANK ADVANCE REQUEST FORM", "[Advance form] "


def add_to_text(raw, ext, text, sure):
    """The text of a photo with what its advance form says on top. Any other photo keeps its own text. sure: it is known to be the form."""
    from datetime import datetime, timezone
    try:
        found = read(page(raw, ext), datetime.now(timezone(timedelta(hours=5, minutes=30))).date())
    except Exception:  # Accounts can still fill the form from the photo.
        found = None
    if not found:
        return f"{HEADING}\n{text}" if sure else text
    return f"{HEADING}\n{MARK}{json.dumps(found, ensure_ascii=False)}\n{text}"


def from_text(text):
    """What was read from the form when its photo came, or None."""
    m = re.search(r"(?m)^\[Advance form\] (\{.*\})$", text or "")
    try:
        return json.loads(m[1]) if m else None
    except ValueError:
        return None
