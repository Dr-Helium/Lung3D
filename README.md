# Lung3D

Lung3D 可以在本机把胸部 CT 重建为三维模型。你可以在 CT 上标记结节，在三维视图中查看结节与血管、支气管、肺叶和肺段的位置关系，也可以把切片、模型和标记一起保存，供他人在电脑或手机上对照浏览。

**仅供非商业研究，未经临床验证。请勿用于诊断、治疗或手术规划。**

[下载桌面版](#下载桌面版) · [功能模块](#功能模块) · [浏览与分享](#浏览与分享) · [开发](#开发)

## 从 CT 到模型包

```mermaid
flowchart LR
    P["PACS 客户端（可选）"] -->|下载| D["本地 DICOM"]
    D --> A["桌面版重建与标记"]
    A -->|保存| M[".lung3d 模型包"]
    M -->|重新打开| V["桌面版只读浏览"]
    M -->|选择本地文件| W["离线 Web 查看器"]
    M -->|管理员手动上传| S["Lung3DShare"]
    S -->|链接或二维码| B["电脑或手机浏览器"]
```

- **手上有 DICOM**，用桌面版导入并重建。
- **已有 `.lung3d` 文件**，用桌面版或离线 Web 查看器直接打开。
- **收到分享链接**，用浏览器打开即可，无需安装应用。

## 功能模块

### 1. 导入与阅片

在桌面版点击「选择压缩包或文件夹」，导入 DICOM 文件夹、ZIP、RAR 或 7Z。若有多个可用序列，可按序列号、层数和层距选择。当前支持等间距、标准正向轴位的单帧 CT。

用滚轮、方向键或滑块翻层，切换肺窗和纵隔窗，或局部放大。确认序列后点击「开始重建」，计算期间仍可继续阅片。

### 2. 三维重建与 CT 对照

重建完成后，切换到「对照」。左侧是轴位 CT，右侧是同一位置的三维模型。开启「层面」后，翻动 CT 时，三维模型中的浅蓝色平面随之移动。反过来，点击三维模型也能定位到对应的 CT 层面和位置。

![左侧为轴位 CT，右侧为血管、支气管和当前切片平面](assets/screenshots/ct-comparison.png)

### 3. 血管、气道与肺叶肺段

点击「查看模型」，可以从双肺逐步缩小到单叶，或叠加肺段查看分支走向。各图层可单独显示、隐藏和调整透明度。

| 血管与气道 | 肺叶 | 肺段 |
| --- | --- | --- |
| ![双肺血管与支气管](assets/screenshots/reconstruction-trees.png) | ![五叶半透明叠加](assets/screenshots/reconstruction-lobes.png) | ![从背面查看估算肺段](assets/screenshots/reconstruction-segments.png) |
| 蓝色为肺动脉，红色为肺静脉，灰白色为气管和支气管。 | 「五叶」叠加肺叶外壳。选择单叶管道可追踪该叶分支及通往肺门的主干。 | 「全段」显示最多 18 个估算肺段，也可展开某一叶，单独勾选肺段。 |

开启「剖切」可隐藏当前 CT 平面上方的结构。旋转、缩放到合适角度后，点击「保存视图」导出三维 PNG。

平滑树形的管径和末端仅作示意。分支可能缺失或归属错误，肺段名称和边界均为估算结果。请对照原始 CT 核对，勿用模型测量管径或判断实际接触关系。

### 4. 结节标记与保存

重建后，在制作模式的 CT 图上点击结节内部，软件会估算轮廓。可以逐层核对、调整搜索半径和扩展程度，给结节命名或删除标记。三维视图同步更新，无需重新重建。也可以跳过标记，直接「保存模型包」。

**保存后能否继续编辑，取决于是否还在当前制作会话中。** 在同一次重建中，查看模型时点击「返回制作」即可继续修改。关闭病例后，重新打开 `.lung3d` 只能浏览。模型包保存肺窗切片、三维结构和已有标记，不含原始 HU 数据。请保留原始 DICOM，以便重新重建。

## 浏览与分享

桌面版、离线 Web 查看器和 Lung3DShare 访客页共用三维查看器，都支持 CT 对照、图层控制、结节定位和 PNG 导出。旧模型包可以直接打开，缺少的肺段或单叶管道需要用原始 DICOM 重新生成。

| 入口 | 怎样打开 | 数据去向 |
| --- | --- | --- |
| 桌面版 | 首页选择「打开 .lung3d 文件」 | 在本机读取，应用不会自动上传病例。 |
| [离线 Web 查看器](apps/web/) | 用浏览器打开构建好的 `index.html`，选择本地模型包 | 在浏览器本地读取，无需部署服务或安装 Python。 |
| [Lung3DShare](docs/Lung3DShare.md) | 管理员上传模型包，访客打开链接或扫描二维码 | 文件存入私有对象存储，访客浏览器下载后显示。 |

Lung3DShare 需要单独部署。管理员可上传单个不超过 500 MB 的模型，按名称搜索、改名、预览、下载、更新链接或删除。手机访客可滑动翻层，打开图层、肺段和结节面板。

**持有链接或二维码的人无需登录，即可查看、保存和转发完整模型包。** 只上传已脱敏且获准分享的文件，尤其要检查模型名、结节名称和影像中的烧录文字。更新链接或删除模型无法收回已下载的副本，已签发的读取地址最长仍可使用 5 分钟。

## 下载桌面版

| 平台 | 完整安装包 | 系统要求 |
| --- | --- | --- |
| Mac | [下载 DMG（523 MiB）](https://github.com/Dr-Helium/Lung3D/releases/download/v0.5.2/Lung3D-0.5.2-macOS-arm64.dmg) | Apple Silicon（M 系列），macOS 14 或更新版本 |
| Windows | [下载 ZIP（477 MiB）](https://github.com/Dr-Helium/Lung3D/releases/download/v0.5.2/Lung3D-0.5.2-Windows-x64.zip) | Windows 10 或 11，x64 |

[发布说明](https://github.com/Dr-Helium/Lung3D/releases/tag/v0.5.2) · [SHA-256 校验值](https://github.com/Dr-Helium/Lung3D/releases/download/v0.5.2/SHA256SUMS.txt)

- **Mac** 将 Lung3D 拖入「应用程序」。本版未经 Apple 公证，首次打开前请核对下载来源和校验值。
- **Windows** 完整解压后运行 `Lung3D.exe`，需要 [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) 和 [Visual C++ x64 运行库](https://aka.ms/vs/17/release/vc_redist.x64.exe)。本包未签名，尚未完成 Windows 实机验收。

详见[安装、校验与排障](docs/reference.md#安装与更新)和[桌面版操作指南](docs/reference.md#桌面版使用)。

## 开发

[桌面工作区](packages/workbench/)负责导入、制作和阅片，通过[桌面桥接层](packages/bridge/)与 Mac、Windows 宿主通信。宿主调用[本地引擎](engine/lung3d/)完成重建和模型包读写。离线 Web 和在线访客页通过[浏览器读取器](packages/format/javascript/)打开同一格式的模型包，与桌面版共用[三维查看器](packages/viewer/)。

两个独立工具可按需使用，日常重建和浏览均不依赖它们。

- [PACS 客户端](packages/pacs-client/README.md) 用于查询 RSVS、选择序列并下载 DICOM，下载后再从桌面版导入。
- [PostBench 2](docs/reference.md#独立跑分-postbench-2) 用同一份 CT 测试分割和后处理耗时，核对不同方案的输出。

[构建与测试](docs/reference.md#开发) · [模型包格式](docs/reference.md#数据约定) · [Windows 移植与验收](docs/windows-porting.md) · [在线服务部署](docs/Lung3DShare.md) · [仓库目录](AGENTS.md)

## 许可与隐私

**仅限非商业使用。** 本项目原创代码和文档允许非商业使用、修改与分发，商业用途须另行取得书面授权。详见[非商业使用许可协议](LICENSE)。第三方依赖、模型权重和数据按各自许可处理。

源码仓库不含模型权重或病例。请勿在 Issue 或讨论中上传患者影像、模型包或身份信息。
