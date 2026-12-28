"""Works out what a ruled sheet says from the words table_reader.py found in each column.

A figure is sure only when its column adds up to the total written on the sheet. Everything else is shown for checking.
"""
import re
from bisect import bisect_right
from collections import Counter
from datetime import date, timedelta
from itertools import product

DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
LETTERS = str.maketrans("oO°sSgl", "0005591")
NEAR = 22  # Two readings of one figure are never further apart than this.
ALIKE = ("39", "38", "17", "06", "56", "49", "23")  # Digits that look the same in quick handwriting.


def figures(text, slashes=False):
    """What a piece of handwriting can mean as an amount, the most likely first. "40/-" is often read as "401-"."""
    t = text.translate(DIGITS).replace(" ", "")
    t = re.sub(r"^[^0-9A-Za-z°]+", "", t)
    if re.fullmatch(r"h[oO0°]", t):
        return ["40"]
    m = re.fullmatch(r"([0-9oOsSgl°.,]*\d[0-9oOsSgl°.,]*|[sSg][oO°])([\\/|)\]]*)([-~=−–.]*)", t)
    if not m:
        return []
    core, mark, dash = m[1].translate(LETTERS).rstrip(".,"), m[2], m[3].strip(".")
    core = re.sub(r"[.,](?=\d{3}$)", "", core).replace(",", "")
    if not re.fullmatch(r"\d{1,6}(\.\d{1,2})?", core):
        return []
    if "/" in mark or "\\" in mark:
        out = [core]
    elif mark:
        out = [core, core + "1"] if dash or slashes else [core + "1", core]
    elif len(core) > 2 and core.endswith("1"):
        out = [core[:-1], core] if dash or slashes else [core, core[:-1]]
    else:
        out = [core]
    return [str(int(x)) if x.isdigit() else x for x in out if float(x) > 0]


def _together(passes, column):
    """Words of one column, with both readings of the same word side by side."""
    out = []
    for n, words in enumerate(passes):
        for w in sorted((w for w in words if w["column"] == column), key=lambda w: w["y"]):
            same = min((o for o in out if n not in o["seen"]), key=lambda o: abs(o["y"] - w["y"]), default=None)
            if same and abs(same["y"] - w["y"]) < NEAR:
                same["texts"].append(w["text"])
                same["seen"].add(n)
            else:
                out.append(dict(y=w["y"], texts=[w["text"]], seen={n}))
    return sorted(out, key=lambda o: o["y"])


def _apart(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def _plain(text):
    t = re.sub(r"\s", "", text.translate(DIGITS).translate(LETTERS))
    return re.sub(r"[^\d?]", "1", re.sub(r"[^\W\dITJ_]", "?", t))  # Other letters stand for no digit at all.


def day_in(texts, days):
    """([dates it can be], clear) out of the dates the sheet can have. A slash is often read as 1."""
    best = {}
    texts = [x for x in texts if len(_plain(x)) >= 5] or texts
    for text in texts:
        t = _plain(text)
        if len(t) < 3 or not re.search(r"\d", text.translate(DIGITS)) or len(t) <= 5 and _apart(t, "2026"[:2] + f"{days[0].year % 100}") <= 1:
            continue
        for d in days:
            for month in {f"{d.month}", f"{d.month:02d}"}:
                full = f"{d.day:02d}1{month}1{d.year % 100}"
                best[d] = min(best.get(d, 99), *(_apart(t, full[:n]) for n in range(3, len(full) + 1)), _apart(t, f"{d.day:02d}1{month}1{d.year}"))
    if not best:
        return None
    least = min(best.values())
    same = [d.isoformat() for d in days if best.get(d) == least]
    clear = len(same) == 1
    same = [d for d in same if any(_plain(t).startswith(d[8:]) for t in texts)] or same
    return (same, clear and least <= 1 and max(map(len, texts)) >= 5) if least <= 2 else None


def _dates(words, days):
    """[(y, date, clear)]. A date that can be two days is taken as the one its neighbours have."""
    found = [(w["y"], *x) for w in words if (x := day_in(w["texts"], days))]
    out = []
    for y, can, clear in found:
        if not clear:
            near = [d[0] for _, d, c in sorted(found, key=lambda f: abs(f[0] - y)) if c and d[0] in can]
            can = near or can
        out.append((y, can[0], clear))
    return out


def _looks_like(value):
    """Other amounts one badly read digit away."""
    out = {value[:i] + b + value[i + 1:] for i, c in enumerate(value) for pair in ALIKE for a, b in (pair, pair[::-1]) if c == a}
    if len(value) > 2:
        out.add(value[1:])  # A stroke from the next column read as a digit.
    out.add(value + "1")  # A last 1 taken for the ruled line.
    return {x for x in out if x and x[0] != "0"}


def _settle(items, totals):
    """Pick one amount for each item so that they add up to the total. (amounts, sure, changed)"""
    first = [x["ways"][0] for x in items]
    usual = [None if x["stray"] == "small" else x["ways"][0] for x in items]
    if not totals or len(items) > 12:
        return usual, False, False
    choices = [[(w, n) for n, w in enumerate(x["ways"][:4])] + [(None, 0 if x["stray"] == "small" else 1.5 if x["stray"] else 3)] for x in items]
    if len(items) > 8:
        choices = [c[:2] + c[-1:] for c in choices]
    fits = {}
    for pick in product(*choices):
        cost = sum(c for _, c in pick)
        made = sum(float(v) for v, _ in pick if v)
        # The second meaning of a total counts only for a column with several amounts.
        if cost <= 4 and made and any(abs(made - float(t)) < .005 for t in (totals if sum(bool(v) for v, _ in pick) > 1 else totals[:1])):
            fits.setdefault(cost, []).append([v for v, _ in pick])
    if fits:
        best = fits[min(fits)]
        if len({tuple(x or "" for x in b) for b in best}) == 1 and all(v or x["stray"] for v, x in zip(best[0], items)):
            return best[0], True, False
    # One digit read wrongly. The total tells which, but a person must look.
    fixed = {(*first[:i], other, *first[i + 1:]) for i, v in enumerate(first) for other in _looks_like(v)
             if any(abs(sum(map(float, first)) - float(v) + float(other) - float(t)) < .005 for t in totals)}
    return (list(fixed.pop()), False, True) if len(fixed) == 1 else (usual, False, False)


def expense(table, start, end, heads):
    """Same result as sheet_reader.read(), or None when this is not the sheet with the expenses across the top."""
    if not table or table["columns"] != len(heads) + 2 or len(table["rows"]) < 4:
        return None
    lines, passes = table["rows"], table["cells"]
    top, foot = lines[1], lines[-2]
    title = {c: " ".join(w["text"] for words in passes for w in words if w["column"] == c and w["y"] < top + 8) for c in range(table["columns"])}
    if sum(bool(re.search(pattern.split("(")[0] or pattern, title[c + 2], re.I)) for c, (_, pattern) in enumerate(heads)) < len(heads) // 2:
        return None
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    dates = _dates([w for w in _together(passes, 0) if top < w["y"] < foot + 12], days)
    if not dates:
        return None
    raw = {c: _together(passes, c) for c in range(2, table["columns"])}
    # "40/-" is written the same way all over one sheet.
    style = sum(bool(re.search(r"[1/\\|][-~−]+$", t.translate(DIGITS))) for words in raw.values() for w in words for t in w["texts"]) > 2
    writing = lambda c, y: any(abs(w["y"] - y) < 18 and any(re.search(r"[^\W\d_]", t) and not figures(t) for t in w["texts"]) for w in raw.get(c, []))
    rows, notes, out = [], [], {}
    for c, (name, _) in enumerate(heads, 2):
        items, totals = [], []
        for w in raw[c]:
            if w["y"] <= top + 8:
                continue
            ways = list(dict.fromkeys(v for n in range(2) for t in w["texts"] for v in figures(t, style)[n:n + 1]))
            if not ways:
                continue
            if w["y"] > foot + 12:
                totals += ways
                continue
            words_near = writing(c - 1, w["y"]) or writing(c + 1, w["y"])
            if words_near and any(re.search(r"\d\s+\d", t.translate(DIGITS).strip()) for t in w["texts"]):
                continue  # Pieces of a sentence that runs across the columns.
            stray = "small" if len(ways[0]) == 1 else "near" if words_near or len(w["seen"]) < len(passes) else ""
            once = len(w["seen"]) < len(passes)
            items.append(dict(y=w["y"], ways=ways, stray=stray, once=once, remark=words_near and once, spelt=not any(re.search(r"\d", t) for t in w["texts"]), differ=len({tuple(figures(t, style)[:1]) for t in w["texts"]}) > 1))
        if not totals:
            for x in [x for x in items if x["remark"]]:
                items.remove(x)
                notes.append(f"{name}: {x['ways'][0]} was left out, because it looks like part of a remark.")
        if not items:
            if totals:
                notes.append(f"{name}: the sheet has a total of ₹{totals[0]}, but no amount was read above it.")
            continue
        picked, sure, changed = _settle(items, totals)
        lone = len([v for v in picked if v]) == 1
        for x, v in zip(items, picked):
            if v is None:
                if len(x["ways"][0]) > 1 and not x["spelt"]:
                    notes.append(f"{name}: {x['ways'][0]} was left out, because the other amounts already make the total on the sheet.")
                continue
            y, day, clear = min(dates, key=lambda d: (bisect_right(lines, d[0]) != bisect_right(lines, x["y"]) and abs(d[0] - x["y"]) > 40, abs(d[0] - x["y"])))
            good = clear and abs(y - x["y"]) <= 45 and sure and (not lone or not x["differ"] and not x["once"])
            amount, ok = out.get((day, name), (0, True))
            out[day, name] = amount + float(v), ok and good
        if any(picked) and not sure:
            made = sum(float(v) for v in picked if v)
            if changed:
                notes.append(f"{name}: one amount was corrected to match the total of ₹{made:g} on the sheet. Check this column with the photo.")
            elif totals:
                notes.append(f"{name}: the amounts add up to ₹{made:g}, but the total on the sheet reads ₹{totals[0]}. Check this column with the photo.")
            else:
                notes.append(f"{name}: no total could be read for this column, so ₹{made:g} is not checked.")
    if not out:
        return None
    if any(not clear for _, _, clear in dates) or len({d for _, d, _ in dates}) < 2:
        notes.append("Some dates on this sheet were not clear. Check the dates too.")
    return dict(rows=[dict(date=d, category=n, amount=f"{v:.2f}".removesuffix(".00"), agrees=ok) for (d, n), (v, ok) in sorted(out.items())], unread=[], notes=notes)


def wage(table, start, end, plates=""):
    """Same result as photo_reader.wage() for the printed WAGES SHEET, or None. plates: the figure beside "Total plates"."""
    if not table or table["columns"] != 9 or len(table["rows"]) < 6:
        return None
    lines, passes = table["rows"], table["cells"]
    names = _together(passes, 1)
    title = next((w["y"] for w in names if any(re.search(r"(?i)team\s*name", t) for t in w["texts"])), None)
    if title is None:
        return None
    top = next((y for y in lines if y > title + 12), None)
    if top is None:
        return None
    raw = {c: _together(passes, c) for c in range(2, 9)}
    # The columns are one day each, so a few clear dates are enough for all of them.
    votes, months, years = Counter(), Counter(), Counter()
    for c, words in raw.items():
        for w in words:
            if title - 10 < w["y"] < top + 5:
                starts = {int(m[1]) for t in w["texts"] if (m := re.match(r"\W*(\d{2})\D", t.translate(DIGITS).strip()))}
                votes.update(d - (c - 2) for d in starts)
                for t in w["texts"][:1]:
                    m = re.match(r"\W*(\d{1,2})\s*[/|1\\-]\s*(\d{1,2})\s*[/|1\\-]?\s*(20\d\d)$", t.translate(DIGITS).strip())
                    if m:
                        months[int(m[2])] += 1
                        years[int(m[3])] += 1
    if start and end:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        # The first column is the first date, unless at least three columns say something else.
        count = lambda d: votes[(first + timedelta(days=d)).day]
        shift = max(range(-6, 7), key=lambda d: (count(d), d == 0))
        begin = first + timedelta(days=shift if count(shift) >= 3 else 0)
    else:
        found = [x.most_common(1)[0] if x else (0, 0) for x in (votes, months, years)]
        if min(n for _, n in found) < 3:
            return None
        try:
            begin = date(found[2][0], found[1][0], found[0][0])
        except ValueError:
            return None
        first, last = begin, begin + timedelta(days=6)
    band = lambda y: bisect_right(lines, y)
    cells, totals = {}, {}
    for c, words in raw.items():
        for w in words:
            if w["y"] <= top + 4:
                continue
            total = [m[1] for t in w["texts"] if (m := re.match(r"\W*(\d{1,5})\s*[TtfF][ao]", t.translate(DIGITS)))]
            ways = list(dict.fromkeys(v for t in w["texts"] for v in figures(t)))
            row = next((k for k in cells | totals if abs(k - w["y"]) < NEAR), w["y"])
            if total:
                totals[row] = str(int(total[0]))
            elif ways:
                cells.setdefault(row, {})[c] = dict(ways=[v for v in ways if v.isdigit()] or ways, stray="")
    people = [(band(w["y"]), w["texts"][0].strip(" .-")) for w in names if w["y"] > top - 4 and any(len(re.findall(r"[^\W\d_]", t)) > 1 for t in w["texts"])]
    groups = []
    for n, name in people:
        if groups and n - groups[-1][-1][0] <= 1:
            groups[-1].append((n, name))
        else:
            groups.append([(n, name)])
    workers = []
    for y, days in sorted(cells.items()):
        on = band(y)
        group = next((g for g in groups if g[0][0] <= on <= g[-1][0]), [])
        alone = sum(bool(group) and group[0][0] <= band(k) <= group[-1][0] for k in cells) == 1
        # Two people who share the plates are written one under the other, with one row of counts.
        name = " & ".join(n for b, n in group if alone or b == on)
        used = sorted(c for c in days if first <= begin + timedelta(days=c - 2) <= last)
        if not used:
            continue
        wanted = [totals[y]] if y in totals else [plates] if plates and len(cells) == 1 else []
        picked, sure, changed = _settle([days[c] for c in used], wanted)
        workers.append(dict(name=name or f"Row {len(workers) + 1}", days={(begin + timedelta(days=c - 2)).isoformat(): v for c, v in zip(used, picked) if v},
                            total=wanted[0] if wanted else "", agrees=sure and len(used) > 1, corrected=changed))
    return dict(ulb="", start=first.isoformat(), end=last.isoformat(), workers=workers) if workers else None
