"""RSVS native HTTP client."""

import base64
import hashlib
import json
import re
import ssl
import time
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPCookieProcessor, HTTPSHandler, ProxyHandler, Request, build_opener

from . import diagnostics as diag
from .rsvs import RSVS, CheckError, NoRedirect, Page, parse_manifest, require, uid

MAPPING = {
    "series": {"uid": 4, "number": 12, "name": 13, "type": 11, "study": 2},
    "image": {"class": 0, "uid": 1, "url": 3, "size": 4},
}
KEYS = ["StudiesIndex", "ResultsIndex", "AccessionNumber", "AdmissionID", "PatientsID"]


def escape(value):
    # Same UTF-16 units and safe set as the legacy page's escape().
    raw = value.encode("utf-16-be")
    result = ""
    for i in range(0, len(raw), 2):
        n = int.from_bytes(raw[i : i + 2], "big")
        c = chr(n)
        result += (
            c
            if c.isascii() and (c.isalnum() or c in "@*_+-./")
            else (f"%{n:02X}" if n < 256 else f"%u{n:04X}")
        )
    return result


def work_form(q):
    require(re.fullmatch(r"[A-Za-z0-9._-]+", q["acc"]), "检查号含未支持字符")
    fields = {
        "AdmissionID": "",
        "PatientsAlias": "",
        "PatientsID": "",
        "AccessionNumber": q["acc"],
        "AdmissionSource": "null",
        "StudiesModalities": q["types"].replace(",", "%252C"),
        "ReportsStatus": "null",
        "RequestDepartment": "",
        "RequestDepartmentName": "",
        "RequestDoctor": "",
        "RequestDoctorName": "",
        "RequestHospital": "",
        "StartTime": q["start"],
        "EndTime": q["end"],
        "CurrentPageIndex": q["page"],
        "OrderFiled": "",
        "OrderBy": "False",
        "IsSearchNameKey": "false",
    }
    return urlencode(fields, safe="%").encode("ascii")


def work_rows(data, q):
    p = Page(data)
    diag.event("表格行=%d 最大列数=%d", len(p.rows), max(map(len, p.rows), default=0))
    require(
        "hidResultTotal" in p.hidden
        or any(r and r[0].strip().lower() == "checkparams" for r in p.rows),
        "返回内容不是工作列表，请确认登录和入口",
    )
    rows = []
    for cells in p.rows:
        if len(cells) < 9 or cells[6].strip() != q["acc"]:
            continue
        parts = [v.strip() for v in cells[0].strip().split("|")]
        require(len(parts) == 5 and parts[2] == q["acc"], "检查引用不匹配")
        row = dict(zip(KEYS, parts))
        rows.append(
            dict(
                row,
                acc=parts[2],
                date=cells[7].strip() + " " + cells[8].strip(),
                type=cells[5].strip(),
            )
        )
    return rows


def report_path(row):
    return "/Report/Report/?" + urlencode(
        dict(
            DBclick="true",
            RptContent="false",
            **{
                k: row[k]
                for k in [
                    "AccessionNumber",
                    "PatientsID",
                    "StudiesIndex",
                    "ResultsIndex",
                    "AdmissionID",
                ]
            },
        )
    )


def manifest_path(data, row):
    h = Page(data).hidden
    for key, hidden in [
        ("AccessionNumber", "hidAccessionNumber"),
        ("PatientsID", "hidCurrentPatientsID"),
        ("StudiesIndex", "hidCurrentStudiesIndex"),
        ("ResultsIndex", "hidCurrentResultIndex"),
    ]:
        require(h.get(hidden) == row[key], "详情与选中记录不一致 " + hidden)
    study = uid(h["hidCurrentStudiesInstUID"])
    path = "/Report/LoadImages/?" + urlencode(
        {
            "StudiesInstUID": study,
            "AccessionNumber": row["acc"],
            "ImagesKinds": 1,
            "IsHistory": "",
            "BodiesAlias": escape(h["hidStudiesBodiesAlias"]),
            "Limitimage": "false",
        },
        safe="%",
    )
    return study, path


def origin(url):
    p = urlsplit(url)
    require(
        p.scheme in ("http", "https")
        and p.hostname
        and not p.username
        and not p.password
        and re.fullmatch(r"[A-Za-z0-9.-]+(:[0-9]+)?", p.netloc)
        and not p.fragment
        and "\\" not in url
        and all(ord(c) > 32 for c in url),
        "地址格式错误",
    )
    return f"{p.scheme}://{p.netloc}"


def configured_key(value, fingerprint):
    from Crypto.PublicKey import RSA

    require(isinstance(value, str) and bool(value), "配置 public_key 不能为空")
    try:
        der = base64.b64decode(value, validate=True)
        key = RSA.import_key(der)
    except (ValueError, IndexError, TypeError):
        raise CheckError("配置 public_key 需要完整的 Base64 DER 公钥") from None
    require(not key.has_private(), "配置仅允许公钥")
    require(hashlib.sha256(der).hexdigest() == fingerprint, "本地公钥与指纹不一致")
    return der


def public_key(page, fingerprint, expected_der=None):
    from Crypto.PublicKey import RSA

    require(
        not re.search(rb'<input\b[^>]*\b(?:id|name)\s*=\s*["\x27]?txtVCode\b', page, re.IGNORECASE),
        "登录页要求验证码，请改用网页登录",
    )
    keys = re.findall(rb'\bencrypt\.setPublicKey\(\s*["\x27]([A-Za-z0-9+/=]+)["\x27]\s*\)', page)
    require(
        len(keys) == 1 and b"/Home/UserLogin" in page and b"textUserPassword" in page,
        "登录页面与已知版本不匹配",
    )
    der = base64.b64decode(keys[0], validate=True)
    require(
        hashlib.sha256(der).hexdigest() == fingerprint
        and (expected_der is None or der == expected_der),
        "登录公钥已变化，未提交凭据，请联系信息科核实",
    )
    key = RSA.import_key(der)
    require(not key.has_private(), "登录公钥格式错误")
    return key


def encrypted_password(key, password):
    from Crypto.Cipher import PKCS1_v1_5

    require(password and all(ord(c) <= 65535 for c in password), "密码为空或含未支持字符")
    raw = password.encode("utf-8")
    require(len(raw) <= key.size_in_bytes() - 11, "密码长度超过登录页加密限制")
    return base64.b64encode(PKCS1_v1_5.new(key).encrypt(raw)).decode("ascii")


class Hospital(RSVS):
    def __init__(self, cfg, stack, allow_http=False):
        self.base = cfg["base"].rstrip("/")
        self.origins = {self.base, *cfg["objects"]}
        for v in self.origins:
            require(
                origin(v) == v and (v.startswith("https://") or allow_http),
                "地址为 HTTP，须确认院方允许在隔离测试网使用明文后添加 --allow-http",
            )
        self.fingerprint = cfg["public_key_sha256"]
        self.expected_der = (
            configured_key(cfg["public_key"], self.fingerprint) if "public_key" in cfg else None
        )
        self.entry = urljoin(self.base + "/", cfg.get("login_path", "/"))
        require(origin(self.entry) == self.base, "登录入口跨域")
        self.cfg = cfg
        self.last = 0
        tls = ssl.create_default_context(cafile=cfg.get("ca_file") or None)

        def client(*handlers):
            return build_opener(
                ProxyHandler({}), HTTPSHandler(context=tls), NoRedirect(), *handlers
            )

        jar = CookieJar()
        stack.callback(jar.clear)
        self.site = client(HTTPCookieProcessor(jar))
        self.storage = client()

    def login(self, user, password):
        diag.step("01 登录页面及公钥核对")
        key = public_key(self.fetch(self.entry), self.fingerprint, self.expected_der)
        diag.event("页面公钥指纹一致")
        require(bool(user), "账号为空")
        diag.step("02 账号信息请求")
        self.fetch(self.base + "/Home/GetDoctorInfo", urlencode({"UserCode": user}).encode())
        diag.step("03a 登录提交")
        cipher = encrypted_password(key, password)
        body = urlencode({"LoginUserCode": user, "LoginPassword": cipher}).encode()
        data = self.fetch(self.base + "/Home/UserLogin", body)
        try:
            result = json.loads(data.decode("utf-8-sig"))
        except UnicodeDecodeError:
            result = json.loads(data.decode("gb18030"))
        require(
            isinstance(result, dict) and result.get("success") is True,
            "登录未通过，已停止，请核对账号、密码及验证码要求",
        )
        diag.step("03b 工作台会话确认")
        page = self.fetch(self.base + "/Home/MainFrame")
        require(
            b"txtAccessionNumber" in page and b"WorkList.js" in page, "登录响应成功，但未进入工作台"
        )
        diag.event("已确认工作台")

    def fetch(self, url, body=None, image=False):
        if image:
            diag.step("08 获取影像对象")
        site = origin(url)
        require(site in (self.origins if image else {self.base}), "地址不在允许列表")
        client = self.site if site == self.base else self.storage
        headers = {}
        if body is not None:
            headers = {
                "X-Requested-With": "XMLHttpRequest",
                "Origin": self.base,
                "Referer": self.base + "/Home/MainFrame"
                if url.endswith("/GetWorkListView")
                else self.entry,
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            }
        time.sleep(
            max(0, self.last + self.cfg.get("request_interval_seconds", 0.25) - time.monotonic())
        )
        self.last = time.monotonic()
        limit = (
            self.cfg.get("max_instance_mib", 256) if image else self.cfg.get("max_page_mib", 16)
        ) << 20
        try:
            with client.open(
                Request(url, body, headers), timeout=self.cfg.get("timeout_seconds", 30)
            ) as resp:
                kind = diag.mime(resp.headers.get("Content-Type", ""))
                diag.event("HTTP=%d MIME=%s", resp.status, kind)
                require(resp.status == 200, "响应状态异常")
                length = int(resp.headers.get("Content-Length", -1))
                require(length <= limit, "响应过大")
                data = resp.read(limit + 1)
                diag.event("响应字节=%d", len(data))
                require(len(data) <= limit and length in (-1, len(data)), "响应过大或不完整")
                if image:
                    fmt = (
                        "Part10"
                        if data[128:132] == b"DICM"
                        else "ZIP"
                        if data.startswith(b"PK")
                        else "HTML/XML"
                        if data.lstrip().startswith(b"<")
                        else "JPEG"
                        if data.startswith(b"\xff\xd8")
                        else "other"
                    )
                    diag.event("对象格式提示=%s", fmt)
                    require(kind != "text/html", "返回 HTML，未收到 DICOM")
                return data
        except HTTPError as exc:
            diag.event("HTTP=%d", exc.code)
            exc.close()
            raise
        except (URLError, OSError) as exc:
            diag.event("网络异常 %s", diag.category(getattr(exc, "reason", exc)))
            raise

    def search(self, q):
        diag.step("04 工作列表查询")
        return work_rows(self.fetch(self.base + "/Home/GetWorkListView", work_form(q)), q)

    def series(self, row):
        diag.step("05 报告详情及身份核对")
        study, path = manifest_path(self.fetch(self.base + report_path(row)), row)
        diag.step("06 获取影像清单")
        data = self.fetch(self.base + path)
        diag.step("07 解析序列和实例")
        diag.event(
            "序列标记=%d 实例标记=%d", data.count(b"SetSeriesInfo"), data.count(b"AddImageEx")
        )
        groups = parse_manifest(data, MAPPING)
        diag.event("解析序列=%d 实例=%d", len(groups), sum(len(s["items"]) for s in groups))
        require(all(s["study"] == study for s in groups), "影像清单与检查 UID 不匹配")
        return study, groups
