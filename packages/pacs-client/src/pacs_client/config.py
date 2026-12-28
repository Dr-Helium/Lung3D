import json
import re
from pathlib import Path

from .rsvs import CheckError, require

MODALITIES = ("CT", "PET", "CT,PET")


def load(path):
    path = Path(path)
    try:
        cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError):
        raise CheckError("无法读取配置，请核对 --config 文件路径和 JSON 格式") from None
    require(isinstance(cfg, dict), "配置必须为 JSON 对象")
    require(
        isinstance(cfg.get("ca_file", ""), str) and isinstance(cfg.get("login_path", "/"), str),
        "配置 ca_file 和 login_path 必须是字符串",
    )
    for key in ("username", "password"):
        require(isinstance(cfg.get(key, ""), str), "配置 " + key + " 必须是字符串")
    if cfg.get("ca_file"):
        cfg["ca_file"] = str(path.parent / cfg["ca_file"])
    return cfg


def validate(cfg):
    require(
        isinstance(cfg.get("base"), str)
        and isinstance(cfg.get("objects"), list)
        and all(isinstance(v, str) for v in cfg["objects"]),
        "配置缺少 base 或 objects，或格式错误",
    )
    for key, low, high, default in [
        ("timeout_seconds", 0.1, 3600, 30),
        ("request_interval_seconds", 0, 60, 0.25),
        ("download_retries", 0, 6, 2),
        ("max_page_mib", 1, 256, 16),
        ("max_instance_mib", 1, 4096, 256),
        ("lookback_days", 1, 36500, 365),
    ]:
        val = cfg.get(key, default)
        allowed = (float, int) if key.endswith("_seconds") else (int,)
        require(type(val) in allowed and low <= val <= high, "配置值无效 " + key)
        cfg[key] = val
    require(cfg.setdefault("modalities", "CT") in MODALITIES, "配置 modalities 无效")
    if "search" not in cfg:
        require(
            isinstance(cfg.get("public_key_sha256"), str)
            and re.fullmatch("[a-fA-F0-9]{64}", cfg["public_key_sha256"]),
            "配置缺少有效的 public_key_sha256",
        )
        cfg["public_key_sha256"] = cfg["public_key_sha256"].lower()
    return cfg
