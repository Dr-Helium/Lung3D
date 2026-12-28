"""Report structural hints only. Never requests URLs."""

import argparse
import re
from collections import Counter
from pathlib import Path

from .rsvs import Page, calls


def kind(value):
    if not value:
        return "empty"
    if value.startswith(("https://", "http://", "/")):
        return "address"
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+){2,}", value):
        return "UID?"
    if value.isdecimal():
        return "number"
    if value in ("CT", "PT", "PET", "PET/CT"):
        return "modality?"
    if re.match(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", value):
        return "date?"
    return "text"


def describe(values):
    return " ".join(f"{i}={kind(v.strip())}" for i, v in enumerate(values))


def inspect(data):
    page = Page(data)
    print("行数", len(page.rows), "列数分布", dict(Counter(map(len, page.rows))))
    if page.rows:
        print("最宽行", describe(max(page.rows, key=len)))
    for key in (
        "hidAccessionNumber",
        "hidCurrentStudiesInstUID",
        "hidCurrentStudiesIndex",
        "hidCurrentResultIndex",
        "hidStudiesBodiesAlias",
        "hidStudiesModalities",
    ):
        if key in page.hidden:
            print(key, kind(page.hidden[key]))
    shapes = Counter((name, describe(args)) for js in page.scripts for name, args in calls(js))
    for (name, shape), count in shapes.items():
        print(name, count, shape)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="仅本地分析脱敏 HTML，不执行 JS，不显示原值")
    p.add_argument("html", type=Path)
    args = p.parse_args()
    try:
        inspect(args.html.read_bytes())
    except Exception:  # noqa: BLE001 - never echo HTML from a parse error
        p.exit(1, "无法解析，请核对 HTML 编码、完整性和参数是否为字面量\n")
