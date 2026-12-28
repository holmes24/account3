"""Runs in the separate reader environment (.venv-reader). Reads photos on this computer; sends nothing anywhere.

One JSON request per line: {"path": photo, "sizes": [1200, 960]}. One JSON answer per line: {"passes": [[block, ...], ...]}.
{"path": photo, "columns": 14} reads a ruled table with that many columns instead, see table_reader.py.
A block is {"text", "score", "box": four corners as [x, y]}, with the corners scaled to a photo 1000 wide.
"""
import json
import os
import sys

import numpy as np
from PIL import Image, ImageOps


def engine():
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
    return RapidOCR(params={
        "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_type": ModelType.MOBILE, "Rec.lang_type": LangRec.DEVANAGARI,
        "Global.log_level": "error", "Global.use_cls": False, "Det.limit_type": "max", "Det.limit_side_len": 1280,
        "EngineConfig.onnxruntime.intra_op_num_threads": min(4, os.cpu_count() or 2)})


def read(reader, path, sizes):
    with Image.open(path) as source:
        photo = ImageOps.exif_transpose(source).convert("RGB")
    passes = []
    for size in sizes:
        im = photo.copy()
        im.thumbnail((size, size), Image.LANCZOS)
        found = reader(np.asarray(im)[:, :, ::-1])
        scale = 1000 / im.width
        passes.append([dict(text=t, score=round(float(s), 3), box=[[round(float(x) * scale, 1), round(float(y) * scale, 1)] for x, y in box])
                       for t, s, box in zip(found.txts or [], found.scores or [], [] if found.boxes is None else found.boxes)])
    return passes


def main():
    out = os.fdopen(os.dup(1), "w", encoding="utf8", buffering=1)
    os.dup2(2, 1)  # Anything a library prints must not mix with the answers.
    reader = engine()
    for line in open(0, encoding="utf8"):
        try:
            job = json.loads(line)
            if "columns" in job:
                import table_reader
                answer = dict(passes=table_reader.read(reader, job["path"], job["columns"]))
            else:
                answer = dict(passes=read(reader, job["path"], job["sizes"]))
        except Exception as error:
            answer = dict(error=f"{type(error).__name__}: {error}"[:300])
        out.write(json.dumps(answer, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
