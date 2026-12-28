"""Finds the ruled table on a photo, makes it straight and reads each column by itself. Runs in .venv-reader."""
import cv2
import numpy as np

WIDTH = 2000
GAP = 130  # White space put between two columns, so that writing in one is not read together with the next.


def _long(m, axis, least):
    _, label, stats, _ = cv2.connectedComponentsWithStats(m)
    ok = stats[:, 2 + axis] >= least
    ok[0] = False
    return np.where(ok[label], 255, 0).astype(np.uint8)


def _lines(ink, n):
    """The ruled lines: (across, down)."""
    high, wide = ink.shape
    across = cv2.morphologyEx(cv2.dilate(ink, np.ones((3, 1), np.uint8)), cv2.MORPH_OPEN, np.ones((1, n), np.uint8))
    down = cv2.morphologyEx(cv2.dilate(ink, np.ones((1, 3), np.uint8)), cv2.MORPH_OPEN, np.ones((n, 1), np.uint8))
    return (_long(cv2.dilate(across, np.ones((3, 9), np.uint8)), 0, wide * .2),
            _long(cv2.dilate(down, np.ones((9, 3), np.uint8)), 1, high * .12))


def _straight(gray):
    """(photo, lines across, lines down) of the table alone, turned into a rectangle, or None."""
    k = WIDTH / gray.shape[1]
    gray = cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA)
    ink = cv2.adaptiveThreshold(cv2.GaussianBlur(gray, (3, 3), 0), 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 41, 12)
    across, down = _lines(ink, 60)
    _, label, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(across | down, np.ones((5, 5), np.uint8)))
    if len(stats) < 2:
        return None
    table = 1 + np.argmax(stats[1:, 2] * stats[1:, 3])
    # The corners come from the lines across: a stray line down can run on below the table.
    _, part, sizes, _ = cv2.connectedComponentsWithStats(np.where(label == table, across, 0).astype(np.uint8))
    if len(sizes) < 3:
        return None
    ends = []
    for i in range(1, len(sizes)):
        if sizes[i, 2] >= sizes[1:, 2].max() * .7:
            ys, xs = np.where(part == i)
            l, r = xs.min(), xs.max()
            ends.append(((l, ys[xs < l + 15].mean()), (r, ys[xs > r - 15].mean())))
    if len(ends) < 2:
        return None
    ends.sort(key=lambda e: e[0][1] + e[1][1])
    a, b, c, d = map(np.float32, (*ends[0], ends[-1][1], ends[-1][0]))
    w = int(max(np.linalg.norm(a - b), np.linalg.norm(d - c)))
    h = int(max(np.linalg.norm(a - d), np.linalg.norm(b - c)))
    if w < WIDTH * .4 or h < 200:
        return None
    m = cv2.getPerspectiveTransform(np.float32([a, b, c, d]), np.float32([[20, 20], [w + 20, 20], [w + 20, h + 20], [20, h + 20]]))
    size = (w + 40, h + 40)
    return cv2.warpPerspective(gray, m, size, borderValue=255), *_lines(cv2.warpPerspective(ink, m, size), 40)


def _tracks(m, bands=10):
    """Lines down as x positions in each band. The paper is never flat, so a line may bend."""
    high = m.shape[0]
    found = []
    for n in range(bands):
        part = (m[high * n // bands:high * (n + 1) // bands] > 0).mean(0)
        run = []
        for x in np.append(np.where(part > .5)[0], 10 ** 6):
            if run and x - run[-1] > 12:
                at = (run[0] + run[-1]) / 2
                near = min((t for t in found if t[-1][0] < n), key=lambda t: abs(t[-1][1] - at), default=None)
                if near and abs(near[-1][1] - at) < 14 + 6 * (n - near[-1][0] - 1):
                    near.append((n, at))
                else:
                    found.append([(n, at)])
                run = []
            run.append(x)
    good = sorted((t for t in found if len(t) >= bands * .5), key=lambda t: np.mean([x for _, x in t]))
    middle = [(n + .5) * high / bands for n in range(bands)]
    return [np.interp(np.arange(high), [middle[n] for n, _ in t], [x for _, x in t]) for t in good]


def _across(m):
    share, out, run = (m > 0).mean(1), [], []
    for y in np.append(np.where(share > .45)[0], 10 ** 6):
        if run and y - run[-1] > 12:
            out.append(int((run[0] + run[-1]) // 2))
            run = []
        run.append(y)
    return out


def read(reader, path, columns, scales=(1, .8)):
    """columns: how many the wanted sheet has. A photo with another number is given back at once.
    dict(columns, rows, height, cells=[[{column, x, y, text, score}], one list for each scale]) or None."""
    gray = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_GRAYSCALE)
    found = _straight(gray)
    if not found:
        return None
    photo, across, down = found
    edges = _tracks(down)
    if len(edges) != columns + 1:
        return None
    paper = int(np.percentile(photo, 80))
    photo = photo.copy()
    photo[(across | down) > 0] = paper
    high = photo.shape[0]
    count = columns
    # The long description is not needed on an expense sheet, nor the serial number on a wage sheet.
    use = [c for c in range(count) if c != (1 if count >= 12 else 0)]
    groups, wide = [[]], 0
    for c in use:
        w = int(np.mean(edges[c + 1] - edges[c])) + GAP
        if groups[-1] and wide + w > 1150:
            groups.append([])
            wide = 0
        groups[-1].append(c)
        wide += w
    ys = np.arange(high, dtype=np.float32)[:, None]
    white = np.full((high, GAP), paper, np.uint8)
    passes = [[] for _ in scales]
    for group in groups:
        parts, at, x = [white], [], GAP
        for c in group:
            w = max(10, int(np.mean(edges[c + 1] - edges[c])) - 6)
            left, right = edges[c][:, None] + 3, edges[c + 1][:, None] - 3
            xs = (left + (right - left) * np.linspace(0, 1, w)[None, :]).astype(np.float32)
            parts += [cv2.remap(photo, xs, np.repeat(ys, w, 1), cv2.INTER_LINEAR), white]
            at.append((c, x, w))
            x += w + GAP
        strip = np.hstack(parts)
        for n, scale in enumerate(scales):
            im = strip if scale == 1 else cv2.resize(strip, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            got = reader(cv2.cvtColor(im, cv2.COLOR_GRAY2BGR))
            for text, score, box in zip(got.txts or [], got.scores or [], [] if got.boxes is None else got.boxes):
                mx, my = float(box[:, 0].mean()) / scale, float(box[:, 1].mean()) / scale
                c, x0, w = min(at, key=lambda p: abs(p[1] + p[2] / 2 - mx))
                passes[n].append(dict(column=c, x=round((mx - x0) / w, 2), y=round(my, 1), text=text, score=round(float(score), 3)))
    return dict(columns=count, rows=_across(across), height=high, cells=passes)
