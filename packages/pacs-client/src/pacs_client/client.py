"""One client per login session. Keep private references out of returned metadata."""

from collections.abc import Callable, Iterable
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from weakref import WeakKeyDictionary

from . import config
from . import diagnostics as diag
from .demo import Demo
from .download import save
from .hospital import Hospital
from .rsvs import RSVS, CheckError, require


@dataclass(frozen=True, eq=False)
class Study:
    accession_number: str = field(repr=False)
    date: str = field(repr=False)
    modality: str


@dataclass(frozen=True, eq=False)
class Series:
    study_uid: str = field(repr=False)
    uid: str = field(repr=False)
    number: str
    name: str = field(repr=False)
    modality: str
    count: int
    estimated_bytes: int | None


@dataclass(frozen=True)
class DownloadProgress:
    total: int
    completed: int
    reused: int

    @property
    def downloaded(self):
        return self.completed - self.reused


class DownloadCancelled(CheckError):
    """Cancellation requested between two instances."""


def select(groups: list[Series], choice: str) -> list[Series]:
    if choice.strip().lower() == "all":
        return list(groups)
    result = []
    for token in choice.split(","):
        matches = [s for s in groups if token.strip() in (s.number, s.uid)]
        require(len(matches) == 1, "序列不存在或序列号重复，请用完整 UID")
        if matches[0] not in result:
            result.append(matches[0])
    return result


class PACSClient:
    """Synchronous client. Use as a context manager, with one client per worker."""

    def __init__(self, config_file: str | Path | None = None, *, allow_http: bool = False):
        self._stack = ExitStack()
        self._studies = WeakKeyDictionary()
        self._series = WeakKeyDictionary()
        self._closed = False
        self._username = self._password = ""
        self.offline = config_file is None
        if self.offline:
            self._provider = Demo()
            self._cfg = config.validate(dict(self._provider.cfg))
        else:
            self._cfg = config.validate(config.load(config_file))
            self._username = self._cfg.pop("username", "").strip()
            self._password = self._cfg.pop("password", "")
            if "search" in self._cfg:
                self._provider = RSVS(self._cfg)
                self._stack.callback(self._provider.jar.clear)
            else:
                self._provider = Hospital(self._cfg, self._stack, allow_http)
        self._ready = self.offline or ("search" in self._cfg and not self._cfg.get("login"))

    @property
    def base(self):
        return self._provider.base

    @property
    def uses_http(self):
        return any(x.startswith("http://") for x in [self.base, *self._cfg["objects"]])

    @property
    def needs_login(self):
        return not self._ready

    @property
    def modalities(self):
        return self._cfg["modalities"]

    def __enter__(self):
        require(not self._closed, "会话已关闭")
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self._closed = True
        self._username = self._password = ""
        self._studies.clear()
        self._series.clear()
        self._stack.close()

    @property
    def needs_username(self) -> bool:
        return self.needs_login and not self._username

    @property
    def needs_password(self) -> bool:
        return self.needs_login and not self._password

    def login(self, username: str | None = None, password: str | None = None) -> None:
        """Explicit values override individual local configuration fields."""
        require(not self._closed and not self._ready, "仅未登录的新会话可以登录")
        username = self._username if username is None else username
        password = self._password if password is None else password
        require(username.strip() and password, "账号或密码为空")
        self._provider.login(username.strip(), password)
        self._username = self._password = ""
        self._ready = True

    def _check(self):
        require(not self._closed and self._ready, "请先登录或创建新会话")

    def search(
        self,
        accession_number: str,
        *,
        start: str | None = None,
        end: str | None = None,
        modalities: str | None = None,
        page: int = 1,
    ) -> list[Study]:
        self._check()
        acc = accession_number.strip()
        require(
            acc and not any(c in acc for c in "*?%\\") and type(page) is int and page >= 1,
            "检查号或页码无效",
        )
        types = modalities if modalities is not None else self.modalities
        require(types in config.MODALITIES, "检查类型无效")
        last = (
            date.fromisoformat(end) if end else (date(2026, 1, 1) if self.offline else date.today())
        )
        first = (
            date.fromisoformat(start)
            if start
            else last - timedelta(days=self._cfg["lookback_days"] - 1)
        )
        require(first <= last, "日期范围无效")
        rows = self._provider.search(
            {
                "acc": acc,
                "start": first.isoformat(),
                "end": last.isoformat(),
                "types": types,
                "page": page,
            }
        )
        result = []
        for row in rows:
            study = Study(row["acc"], row["date"], row["type"])
            self._studies[study] = row
            result.append(study)
        diag.event("匹配记录=%d 页码=%d", len(result), page)
        return result

    def list_series(self, study: Study) -> list[Series]:
        self._check()
        require(study in self._studies, "检查不属于当前会话")
        study_uid, groups = self._provider.series(self._studies[study])
        result = []
        for group in groups:
            items = group["items"]
            sizes = [i.get("size", "") for i in items]
            size = sum(map(int, sizes)) if all(x.isdecimal() for x in sizes) else None
            s = Series(
                study_uid,
                group["uid"],
                group["number"],
                group["name"],
                group["type"],
                len(items),
                size,
            )
            self._series[s] = items
            result.append(s)
        require(result, "序列为空")
        return result

    def download(
        self,
        series: Series | Iterable[Series],
        output_dir: str | Path,
        *,
        probe: bool = False,
        progress: Callable[[DownloadProgress], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> DownloadProgress:
        self._check()
        groups = [series] if isinstance(series, Series) else list(series)
        require(groups and all(s in self._series for s in groups), "请选择当前会话的序列")
        require(
            len({s.study_uid for s in groups}) == 1 and len({s.uid for s in groups}) == len(groups),
            "不能混合不同检查或重复序列",
        )
        total = 1 if probe else sum(s.count for s in groups)
        done = reused = 0
        try:
            for group in groups:
                for item in self._series[group]:
                    if cancelled and cancelled():
                        raise DownloadCancelled("下载已取消")
                    diag.event("准备下载序号=%d 总数=%d", done + 1, total)
                    if not save(
                        self._provider,
                        Path(output_dir),
                        group.study_uid,
                        group.uid,
                        item,
                        retries=self._cfg["download_retries"],
                    ):
                        reused += 1
                    done += 1
                    if progress:
                        progress(DownloadProgress(total, done, reused))
                    if probe:
                        return DownloadProgress(total, done, reused)
            return DownloadProgress(total, done, reused)
        finally:
            diag.event("新增=%d 复用=%d 未完成=%d", done - reused, reused, total - done)
