"""The dates written on a photographed sheet: its period, the day it was submitted and the days down its side.

Handwriting is often misread, so an answer is given only when the period is clear, when the days across the top follow
one another, or when two different places on the sheet agree. Otherwise the person chooses."""
import re
from collections import Counter
from datetime import date, timedelta

from photo_reader import DIGITS, lines, placed
from table_sheets import _apart, _plain

FULL = r"(\d{1,2})\s?[-/.|]\s?(\d{1,2})\s?[-/.|]\s?((?:20)?2\d)"
HANDED_IN = 9  # A sheet reaches the office within this many days after its last date.


def _written(text):
    """Dates that can be read as they stand. A stray stroke in front, as in 524-10-26 for "to 24-10-26", is cut off."""
    out = []
    for d, m, y in re.findall(FULL, text.translate(DIGITS)):
        try:
            out.append(date(2000 + int(y[-2:]), int(m), int(d)))
        except ValueError:
            return []
    return out


def _forms(d, years=("yy", "yyyy")):
    ends = {"yy": f"1{d.year % 100}", "yyyy": f"1{d.year}", "": ""}
    return {f"{day}1{month}{ends[y]}" for y in years for day in {f"{d.day}", f"{d.day:02d}"} for month in {f"{d.month}", f"{d.month:02d}"}}


def _nearest(text, choices, limit):
    """The choices whose writing is nearest to the text. choices: {what: ways to write it}. Empty when none is near."""
    text = _plain(text)
    far = {what: min(_apart(text, way) for way in ways if abs(len(way) - len(text)) <= limit + 1) if any(abs(len(way) - len(text)) <= limit + 1 for way in ways) else 99
           for what, ways in choices.items()}
    least = min(far.values(), default=99)
    return {what for what, n in far.items() if n == least} if least <= limit else set()


def _side(found):
    """What is written under the heading "Date"."""
    b = placed(found)
    head = next((x for x in b if re.fullmatch(r"(?i)date", x["text"])), None)
    return [x["text"] for x in b if head and x["y"] > head["y"] and abs(x["x"] - head["x"]) < 2.2 * (head["right"] - head["left"])] if head else []


def clues(readings, cycles):
    """[period written, day submitted, days down the side]: for each, the cycles it can mean, with how often it was read."""
    days = {d: _forms(d) for a, b in cycles for d in (a + timedelta(days=n) for n in range((b - a).days + 1))}
    after = {d: _forms(d) for a, b in cycles for d in (b + timedelta(days=n) for n in range(HANDED_IN + 1))}
    spans = {c: {x + "1" + y for x in _forms(c[0]) for y in _forms(c[1])} for c in cycles}
    written, handed, side = {}, {}, {}

    def add(to, these):
        for c in these:
            to[c] = to.get(c, 0) + 1 / len(these)
    for found in readings:
        for line in lines(found):
            m = re.search(r"(?i)p[ea]r[il1]?od\s*[:;.]?\s*(.{8,})", line)
            if m:
                add(written, _nearest(re.sub(r"(?i)\s*[.,]?\s*t[o0]\s*[.,]?\s*", "/", m[1]), spans, 3))
            m = re.search(r"(?i)subm\w*\s*\w{0,2}(?:date|[od0]ate|dste)\s*[:;.]?\s*(.{5,})", line)
            if m:
                add(handed, {c for d in _nearest(m[1], after, 1) for c in cycles if 0 <= (d - c[1]).days <= HANDED_IN})
        for text in _side(found):
            if len(re.findall(r"\d", text.translate(DIGITS))) >= 4:
                add(side, {c for d in _nearest(text, days, 1) for c in cycles if c[0] <= d <= c[1]})
    return written, handed, side


def _across(readings, cycles, today):
    """The one cycle whose days are written one after another across the top, or None."""
    seen = set()
    for found in readings:
        for line in lines(found):
            row = re.findall(r"(?<![\d/.-])(\d{1,2})\s?[-/.]\s?(\d{1,2})(?:\s?[-/.]\s?(?:20)?\d{2})?(?![\d/.-])", line.translate(DIGITS))
            if len(row) < 5:
                continue
            starts = Counter()
            for n, (d, m) in enumerate(row):
                for year in (today.year, today.year - 1):
                    try:
                        when = date(year, int(m), int(d))
                    except ValueError:
                        continue
                    if when <= today + timedelta(days=HANDED_IN):
                        starts[when - timedelta(days=n)] += 1
                        break
            if starts:
                first, votes = starts.most_common(1)[0]
                last = first + timedelta(days=len(row) - 1)
                if votes >= .7 * len(row):
                    seen |= {c for c in cycles if c[0] <= first and last <= c[1] and (c[1] - c[0]).days - (last - first).days <= 2}
    return seen.pop() if len(seen) == 1 else None


def find(readings, cycles, today, longest=31):
    """(first, last) as ISO text, or None when the sheet does not show its dates clearly.

    readings: the photo as read, once or twice. cycles: [(first, last)] as ISO text. longest: days one sheet may have."""
    cycles = [(date.fromisoformat(a), date.fromisoformat(b)) for a, b in cycles]
    exact = Counter()
    for found in readings:
        for line in lines(found):
            m = re.search(r"(?i)(?:p[ea]r[il1]?od|week|dates?)\b\s*[:;.]?\s*(.{8,})", line) or re.search(r"(?i)period\s*[:;.]?\s*(.{8,})", line)
            pair = _written(m[1]) if m else []
            if len(pair) == 2 and 0 <= (pair[1] - pair[0]).days < longest and pair[0] <= today and (today - pair[0]).days <= 400:
                exact[pair[0], pair[1]] += 1
    if exact:
        # Dates that are not one of the usual periods are believed when both readings show them.
        pair, times = exact.most_common(1)[0]
        return tuple(d.isoformat() for d in pair) if len(exact) == 1 and (pair in cycles or times > 1) else None
    top = _across(readings, cycles, today)
    if top:
        return tuple(d.isoformat() for d in top)
    votes = clues(readings, cycles)
    agree = {}
    for clue in votes:
        best = max(clue.values(), default=0)
        for c in [c for c, n in clue.items() if n >= .3 and n > best - .01]:
            agree[c] = agree.get(c, 0) + 1
    good = [c for c, n in agree.items() if n >= 2 and n == max(agree.values())]
    return tuple(d.isoformat() for d in good[0]) if len(good) == 1 else None


def read(raw, cycles, today, longest=31):
    """find() for a photo. The heading is read first, because that takes a third of the time."""
    import io

    from PIL import Image, ImageOps

    import photo_reader
    if not photo_reader.available():
        return None
    try:
        with Image.open(io.BytesIO(raw)) as src:
            im = ImageOps.exif_transpose(src).convert("RGB")
        readings = [photo_reader.one_size(im.crop((0, 0, im.width, max(1, im.height * 3 // 10))), photo_reader.SIZES[0])]
        found = find(readings, cycles, today, longest)
        if not found:
            readings.append(photo_reader.one_size(im, photo_reader.SIZES[0]))
            found = find(readings, cycles, today, longest)
        return found
    except (OSError, RuntimeError):
        return None
