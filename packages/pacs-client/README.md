# pacs-client

Lung3D 的独立 Python 客户端，封装已在院内使用的 RSVS v3 工作流。支持 Python 3.11 及以上，建议 3.13。仅依赖 pydicom 和 PyCryptodome。无需桌面宿主、推理引擎或浏览器。

## 安装和离线测试

从 Lung3D 根目录执行。使用独立环境，避免改变桌面引擎的依赖。

~~~sh
uv venv --python 3.13 local/pacs-client/venv
uv pip install --python local/pacs-client/venv/bin/python -e packages/pacs-client
source local/pacs-client/venv/bin/activate
pacs-client --list
python -m pacs_client --series 101,201 --yes --out local/pacs-client/demo
python -m unittest discover -s packages/pacs-client/tests -v
uv build packages/pacs-client --out-dir dist/pacs-client
~~~

也可在虚拟环境中执行 `python -m pip install ./packages/pacs-client`。原 v3 环境已装好依赖时，可直接用该环境的 Python 执行 `python packages/pacs-client/pacs.py --list`。Windows 离线安装时，把 wheel 和原 v3 的 offline 目录放在一起，使用 Python 3.13 x64 执行以下命令。

~~~powershell
python -m pip install --no-index --find-links offline pacs_client-0.1.0-py3-none-any.whl
python -m pacs_client --list
~~~

不传配置时只使用合成数据。示例检查 TEST001 日期为 2026-01-01，CT 包含 6 个序列 668 个实例，PET 另有 4 个。单元测试临时监听本机回环地址，不连接医院。

## Python 接口

~~~python
from pacs_client import PACSClient, select

with PACSClient() as client:
    study, = client.search("TEST001", modalities="CT")
    series = client.list_series(study)
    chosen = select(series, "201")
    result = client.download(chosen, "demo-output", probe=True)
    print(result.downloaded, result.reused)
~~~

实际调用时由上层应用传入账号密码、检查号、目标目录和选择策略。以下示例要求 HTTPS。检查号可能对应多条结果，例子只在匹配一条且 UID 符合预期时下载。

~~~python
from pacs_client import PACSClient, select

def download_study(config_path, user, password, accession, expected_uid, series_uid, output_dir):
    with PACSClient(config_path) as client:
        client.login(user, password)
        studies = client.search(accession, modalities="CT,PET", page=1)
        if len(studies) != 1:
            raise ValueError("请核对检查记录及页码")
        groups = client.list_series(studies[0])
        if groups[0].study_uid != expected_uid:
            raise ValueError("检查 UID 不匹配")
        return client.download(select(groups, series_uid), output_dir)
~~~

- `search` 支持 start、end（YYYY-MM-DD）、modalities 和 page。返回当前页的 Study，包含检查号、时间和类型。list_series 获取报告时才取得 Study UID。
- `Series` 提供 study_uid、uid、number、name、modality、count、estimated_bytes。容量为估算值，可能为空。select 接受逗号分隔的序列号、UID 或 all。序列号重复时用 UID。
- `download` 接受单个序列或同一检查的多个序列。progress 回调每处理一个实例收到 DownloadProgress，包含 total、completed、reused、downloaded。可传 `cancelled=stop_event.is_set`，在实例之间抛出 DownloadCancelled。校验失败抛出 CheckError，网络及磁盘错误可按标准库异常处理。
- 每个任务单独创建客户端。Study 和 Series 仅在原会话内有效，不跨进程传递。退出上下文清理会话。库本身不读取终端或写日志文件，应用可订阅 pacs_client 日志。不要记录异常中的完整地址或请求内容。

## 站点配置与院内命令

可沿用 v3 的 site.local.json。新配置参考 [site.example.json](site.example.json)，将真实配置保存到 `local/pacs-client/site.local.json`。该文件及同名副本已被 Git 忽略。username 和 password 默认留空，命令行逐项询问缺失值，密码输入不回显。若院方允许在本机保存，可在私有配置中填写，JSON 会明文保存。不要填写到示例文件。库调用 client.login() 读取本地配置，显式参数逐项优先，库不会交互提示。不要保存会话、签名 URL 或病例。

- base 和 objects 只填来源，包含协议、域名和可选端口。login_path 为同站登录入口，默认 /。
- public_key 为完整 Base64 DER 公钥。public_key_sha256 为 DER 字节的 SHA-256 十六进制指纹。程序先核对本地配置，再比对服务器登录页中的公钥。旧配置可以省略 public_key，仍需指纹。公钥变化或出现验证码时停止。
- ca_file 可指定 PEM 文件，相对路径以配置文件所在目录为准。

| 可选项 | v3 默认值 | 含义 |
| --- | --- | --- |
| timeout_seconds | 30 | 网络操作超时秒数 |
| request_interval_seconds | 0.25 | 两次请求开始时间的最小间隔 |
| download_retries | 2 | 实例下载临时错误重试次数，登录不自动重试 |
| max_page_mib / max_instance_mib | 16 / 256 | 单个页面和影像响应上限 |
| lookback_days | 365 | 含结束日期的默认检索天数 |
| modalities | CT | 可选 CT、PET、CT,PET |

优先 HTTPS。仅在院方允许 HTTP 的隔离网中显式追加 `--allow-http`，库调用对应 `allow_http=True`。HTTP 下会话和影像仍有明文传输风险。

~~~sh
pacs-client --hospital --config local/pacs-client/site.local.json --types CT,PET --probe --log-dir local/pacs-client/logs
~~~

仅加 --hospital 时读取当前目录的 site.local.json。仅传 --config 也会启用联网模式。旧版包含 search 映射的通用表单配置仍可使用。终端输入检查号、保存路径和登录信息。加 --search-only 只查工作列表，--list 列出序列。--probe 只验证第一个实例，首次用空目录。去掉 --probe 后可交互选择序列，或传 --series 201,202。联网用 --yes 时必须同时指定 --study 核对 UID。

文件按 Study UID / Series UID / SOP UID.dcm 归档。Ctrl+C 中止后可重跑，已通过验证的文件会复用，新文件验证后才会替换同路径的损坏文件。程序不解码压缩像素，无法判断院方清单是否漏列实例。日志默认写入当前目录 logs，00–03 为配置和登录，04–07 为检索和清单，08–10 为下载、校验及写盘。退出码 0 成功、1 失败、2 无结果或参数错误、130 取消。
