"""Command line entry point for both offline and hospital workflows."""

import argparse
import getpass
import sys
import warnings
from contextlib import ExitStack
from pathlib import Path
from urllib.error import HTTPError

from . import DownloadProgress, PACSClient, select
from . import diagnostics as diag
from .config import MODALITIES
from .rsvs import clean, require


def size(groups):
    if any(s.estimated_bytes is None for s in groups):
        return "容量未知"
    return f"约 {sum(s.estimated_bytes for s in groups) / 1048576:.2f} MiB"


def arguments(argv):
    p = argparse.ArgumentParser(description="PACS 联调工具，默认离线模拟")
    p.add_argument("--hospital", action="store_true", help="使用 Python 登录院内 RSVS")
    p.add_argument("--allow-http", action="store_true", help="仅限院方已批准的隔离 HTTP 测试网")
    p.add_argument("--probe", action="store_true", help="仅下载所选序列的首个实例并验证")
    p.add_argument("--config", type=Path, help="授权联网配置 JSON")
    p.add_argument("--acc", help="检查号，联网时可留空交互输入")
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--types", choices=MODALITIES)
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--row", type=int, help="当前页检查行号，从 1 开始")
    p.add_argument("--study", help="核对预期 Study UID")
    p.add_argument("--series", help="序列号或 UID，逗号分隔，或 all")
    p.add_argument("--list", action="store_true", help="只列序列")
    p.add_argument("--search-only", action="store_true")
    p.add_argument("--yes", action="store_true", help="确认下载，联网需同时指定 --study")
    p.add_argument("--out", type=Path)
    p.add_argument("--log-dir", type=Path, default=Path("logs"), help="联网日志目录")
    return p.parse_args(argv)


def run(a, stack):
    if a.hospital and not a.config:
        a.config = Path("site.local.json")
    diag.step("00 读取配置")
    client = stack.enter_context(PACSClient(a.config, allow_http=a.allow_http))
    if client.offline:
        print("离线模拟，合成数据，容量为示例估算")
        acc = a.acc or "TEST001"
    else:
        print("联网测试，目标", client.base)
        if client.uses_http:
            print("警告：HTTP 明文传输，请核实地址和院内授权")
        acc = a.acc or input("检查号> ").strip()
        if not a.out and not (a.list or a.search_only):
            folder = input("院方批准的保存目录> ").strip().strip('"')
            require(bool(folder), "联网下载须指定目录")
            a.out = Path(folder)
        if client.needs_login:
            user = input("测试账号> ").strip() if client.needs_username else None
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                client.login(
                    user, getpass.getpass("密码（不回显）> ") if client.needs_password else None
                )
            print("登录成功")
    rows = client.search(acc, start=a.start, end=a.end, modalities=a.types, page=a.page)
    print(f"第 {a.page} 页，匹配 {len(rows)} 条")
    for i, r in enumerate(rows, 1):
        print(i, clean(r.date), clean(r.modality))
    if not rows:
        print("请检查查询条件、权限和列映射")
        return 2
    if a.search_only:
        return 0
    diag.step("选择检查")
    idx = a.row if a.row is not None else (1 if len(rows) == 1 else int(input("选择检查行号> ")))
    require(1 <= idx <= len(rows), "检查行号越界")
    groups = client.list_series(rows[idx - 1])
    study = groups[0].study_uid
    diag.step("选择序列及确认")
    require(a.study is None or a.study == study, "预期检查 UID 不匹配")
    print("Study UID", study)
    for s in groups:
        print(clean(s.number), clean(s.modality), clean(s.name), s.count, "个", size([s]), s.uid)
    if a.list:
        return 0
    groups = select(groups, a.series or ("all" if a.probe else input("序列号（逗号分隔或 all）> ")))
    total = 1 if a.probe else sum(s.count for s in groups)
    root = a.out or Path("demo-output")
    print(
        "计划",
        total,
        "个实例",
        "仅验证首个实例" if a.probe else size(groups),
        "保存到",
        root.resolve(),
    )
    if a.yes:
        require(client.offline or a.study, "联网自动确认需指定 --study")
    elif input("确认下载 [y/N]> ").lower() != "y":
        return 130
    latest = DownloadProgress(total, 0, 0)

    def report(progress):
        nonlocal latest
        latest = progress
        print(f"\r已校验 {progress.completed}/{total}，复用 {progress.reused}", end="", flush=True)

    try:
        client.download(groups, root, probe=a.probe, progress=report)
    finally:
        print(
            f"\n本次新增 {latest.downloaded}，复用 {latest.reused}，未完成 {total - latest.completed}"
        )
    return 0


def main(argv=None):
    a = arguments(argv)
    with ExitStack() as stack:
        try:
            if a.hospital or a.config:
                print("本次日志", stack.enter_context(diag.logfile(a.log_dir)))
            code = run(a, stack)
            diag.event("退出码=%d", code)
            return code
        except (KeyboardInterrupt, EOFError):
            diag.event("用户取消")
            print("\n已取消，重新执行可恢复")
            return 130
        except Exception as exc:  # noqa: BLE001 - do not expose raw URLs in CLI tracebacks
            message = diag.failure(exc)
            if isinstance(exc, HTTPError):
                message += f" HTTP {exc.code}"
            print(message, file=sys.stderr)
            return 1
