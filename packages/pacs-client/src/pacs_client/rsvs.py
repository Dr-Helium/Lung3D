import ast
import http.cookiejar
import json
import re
import ssl
import time
from html.parser import HTMLParser
from urllib.parse import quote, urlencode, urljoin, urlsplit
from urllib.request import (
    HTTPCookieProcessor,
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    build_opener,
)

from pydicom.uid import UID


class CheckError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise CheckError(message)


def uid(value):
    require(
        isinstance(value, str)
        and len(value) <= 64
        and re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", value)
        and UID(value).is_valid,
        "UID 无效，请核对字段映射",
    )
    return value


def clean(value):
    return "".join(c for c in value if c.isprintable())[:100]


class Page(HTMLParser):
    def __init__(self, data):
        super().__init__()
        self.rows, self.hidden, self.scripts = [], {}, []
        self.cell = self.script = False
        try:
            html = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            html = data.decode("gb18030")
        self.feed(html)
        self.close()
        require(not self.script, "页面截断")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self.cell = False
            self.rows.append([])
        if tag == "td" and self.rows:
            self.cell = True
            self.rows[-1].append("")
        if tag == "input":
            value = a.get("value") or ""
            for k in ("id", "name"):
                if a.get(k):
                    self.hidden[a[k]] = value
            if self.cell:
                self.rows[-1][-1] += value
            require(a.get("type", "").lower() != "password", "返回登录页面，请检查会话")
        if tag == "script":
            self.script = True
            self.scripts.append("")

    def handle_data(self, data):
        if self.script:
            self.scripts[-1] += data
        elif self.cell:
            self.rows[-1][-1] += data

    def handle_endtag(self, tag):
        if tag in ("td", "tr"):
            self.cell = False
        if tag == "script":
            self.script = False


STRING = r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*" """
TOKEN = re.compile(
    STRING.strip()
    + r"|//[^\n]*|/\*.*?\*/|\b(SetSeriesInfo|AddImageEx|StartStudy|EmptyImageList)\s*\(",
    re.DOTALL,
)
ARG = re.compile(STRING.strip() + r"|-?\d+(?:\.\d+)?|null|true|false")


def calls(script):
    pos = 0
    while match := TOKEN.search(script, pos):
        pos = match.end()
        if not match[1]:
            continue
        args = []
        while True:
            pos = re.compile(r"\s*").match(script, pos).end()
            literal = ARG.match(script, pos)
            value = ""
            if literal:
                value = literal[0]
                if value[0] in "'\"":
                    value = ast.literal_eval(value.replace(r"\/", "/"))
                elif value == "null":
                    value = ""
                pos = re.compile(r"\s*").match(script, literal.end()).end()
            require(pos < len(script) and script[pos] in ",)", "清单含动态参数或截断")
            args.append(value)
            pos += 1
            if script[pos - 1] == ")":
                break
        yield match[1], args


def fields(row, mapping):
    try:
        return {k: row[i].strip() for k, i in mapping.items()}
    except IndexError:
        raise CheckError("列数不足，请核对配置") from None


def parse_manifest(data, cfg):
    groups, seen = {}, set()
    current = None
    done = False
    for script in Page(data).scripts:
        for name, args in calls(script):
            require(not done, "存在多段影像清单")
            if name == "EmptyImageList":
                require(not groups, "清单被重置")
            elif name == "StartStudy":
                done = True
            elif name == "SetSeriesInfo":
                current = fields(args, cfg["series"])
                key = uid(current["uid"])
                require(key not in groups, "序列 UID 重复")
                groups[key] = current
                current["items"] = []
            else:
                require(current is not None, "实例前缺少序列")
                item = fields(args, cfg["image"])
                key = uid(item["uid"])
                uid(item["class"])
                require(key not in seen and item["url"], "实例重复或地址为空")
                seen.add(key)
                current["items"].append(item)
    require(done and groups and all(s["items"] for s in groups.values()), "影像清单为空或不完整")
    return list(groups.values())


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class RSVS:
    def __init__(self, cfg):
        self.cfg = cfg
        self.base = cfg["base"].rstrip("/")
        self.origins = {self.base, *cfg["objects"]}
        for origin in self.origins:
            p = urlsplit(origin)
            require(
                p.hostname
                and not p.username
                and origin == f"{p.scheme}://{p.netloc}"
                and (p.scheme == "https" or (p.scheme == "http" and p.hostname == "127.0.0.1")),
                "仅允许 HTTPS 或本机回环测试地址",
            )
        tls = ssl.create_default_context(cafile=cfg.get("ca_file") or None)

        def client(*handlers):
            return build_opener(
                ProxyHandler({}), HTTPSHandler(context=tls), NoRedirect(), *handlers
            )

        self.jar = http.cookiejar.CookieJar()
        self.site = client(HTTPCookieProcessor(self.jar))
        self.storage = client()
        self.last = 0

    def fetch(self, url, body=None, image=False):
        p = urlsplit(url)
        origin = f"{p.scheme}://{p.netloc}"
        require(
            origin in (self.origins if image else {self.base})
            and not p.fragment
            and "\\" not in url
            and all(ord(c) > 32 for c in url),
            "地址未获准",
        )
        time.sleep(
            max(0, self.last + self.cfg.get("request_interval_seconds", 0.25) - time.monotonic())
        )
        self.last = time.monotonic()
        client = self.site if origin == self.base else self.storage
        limit = (
            self.cfg.get("max_instance_mib", 256) if image else self.cfg.get("max_page_mib", 16)
        ) << 20
        with client.open(url, body, timeout=self.cfg.get("timeout_seconds", 30)) as r:
            require(r.status == 200, "响应状态异常")
            length = int(r.headers.get("Content-Length", -1))
            require(length <= limit, "响应超过大小限制")
            data = r.read(limit + 1)
            require(len(data) <= limit and length in (-1, len(data)), "响应截断或过大")
            return data

    def request(self, name, values):
        spec = self.cfg[name]
        path = spec["path"].format_map({k: quote(str(v), safe="") for k, v in values.items()})
        url = urljoin(self.base + "/", path)
        params = urlencode({k: v.format_map(values) for k, v in spec["fields"].items()})
        if spec.get("method", "GET").upper() == "POST" or name == "login":
            return self.fetch(url, params.encode())
        return self.fetch(url + (("&" if "?" in url else "?") + params if params else ""))

    def login(self, user, password):
        spec = self.cfg.get("login")
        if spec:
            require("{" not in spec["path"], "登录路径必须固定")
            result = json.loads(self.request("login", {"user": user, "password": password}))
            require(result[spec["success_key"]] == spec["success_value"], "登录未通过")

    def search(self, q):
        data = self.request("search", dict(q, types=self.cfg["types"][q["types"]]))
        rows = Page(data).rows
        return [
            r for row in rows if row and (r := fields(row, self.cfg["columns"]))["acc"] == q["acc"]
        ]

    def series(self, row):
        h = Page(self.request("report", row)).hidden
        require(h.get("hidAccessionNumber") == row["acc"], "详情检查号不匹配")
        study = uid(h["hidCurrentStudiesInstUID"])
        data = self.request("manifest", {**row, **h, "study": study})
        return study, parse_manifest(data, self.cfg)

    def retrieve(self, item):
        return self.fetch(urljoin(self.base + "/", item["url"]), image=True)
