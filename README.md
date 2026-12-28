# Lung3D 0.5.2

Lung3D 在本机离线重建胸部 CT，支持对照查看肺血管、支气管、肺叶与肺段。仅供非商业研究，未经临床验证。请勿用于诊断、治疗或手术规划。

| 平台 | 完整安装包 | 系统要求 |
| --- | --- | --- |
| Mac | [下载 DMG（523 MiB）](https://github.com/Dr-Helium/Lung3D/releases/download/v0.5.2/Lung3D-0.5.2-macOS-arm64.dmg) | Apple Silicon（M 系列），macOS 14 或更新版本 |
| Windows | [下载 ZIP（477 MiB）](https://github.com/Dr-Helium/Lung3D/releases/download/v0.5.2/Lung3D-0.5.2-Windows-x64.zip) | Windows 10 或 11，x64 |

[发布说明](https://github.com/Dr-Helium/Lung3D/releases/tag/v0.5.2) · [SHA-256 校验值](https://github.com/Dr-Helium/Lung3D/releases/download/v0.5.2/SHA256SUMS.txt)

升级前请保存工作并退出旧版。已有的 `.lung3d` 模型可直接打开。

### 核对安装包

下载后运行对应命令，将输出与上方 `SHA256SUMS.txt` 中同名文件的校验值比对。若结果不一致，请停止安装。

- Mac 终端运行 `shasum -a 256 ~/Downloads/Lung3D-0.5.2-macOS-arm64.dmg`
- Windows PowerShell 运行 `Get-FileHash -Algorithm SHA256 "$HOME\Downloads\Lung3D-0.5.2-Windows-x64.zip"`

## 0.5.2 更新说明

- Mac 和 Windows 支持并行读取 CT、生成三维网格和压缩切片，优化大序列的重建速度。
- Mac 继续优先使用 MPS，保留 PyTorch CPU 回退。Windows 支持 DirectML 和多进程 CPU 推理，可在「计算设备」菜单切换。
- 新增重建阶段耗时记录。Windows 可导出本次诊断日志，Mac 可从帮助菜单打开耗时日志文件夹。

## Windows x64 安装与使用

完整解压 `Lung3D-0.5.2-Windows-x64.zip` 到本机短路径，打开其中的 `Lung3D.exe`。面向 Windows 10/11 x64，内含 .NET、Python 和两套离线模型。系统需安装 [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) 和 [Visual C++ x64 运行库](https://aka.ms/vs/17/release/vc_redist.x64.exe)。本包未签名，尚未在 Windows 实机完成验收。不要在压缩包内直接启动或单独移动 EXE。

「计算设备」可选 CPU 或按编号列出的显卡。首次选专用显存最大的一张硬件适配器，无适配器时使用 CPU。NVIDIA 和 AMD 共用 [ONNX Runtime DirectML](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html)，需要支持 DirectX 12 的显卡和驱动。无需另装 CUDA 或 ROCm。进度文字显示推理会话使用的后端，部分算子仍可能由 CPU 执行。显卡初始化或单个图块超过 90 秒、报错或分数非有限时改用 CPU，CPU 初始化及单个图块的超时分别为 300 秒。成功重建后在 `%LOCALAPPDATA%\Lung3D\device.txt` 记录实际使用的设备，启动时按编号和名称匹配。模型转换和设备差异可能导致少量体素分类不同。

**显卡选择**　同名、PCI 厂商和型号相同、显存相同的后续设备列在「其他同型适配器」，仍可按 DXGI 编号选择。Windows 切换设备后请重新导入同一组 CT 再重建，已有模型会复用网格。

两端都支持并行解码 CT、分层生成网格和多线程压缩切片。Windows 手动选 CPU 时按物理核心与内存预算分配独立的 ONNX 会话，图块按原顺序融合。Windows 最多 8 进程，具体规则见[两端差异](docs/windows-porting.md#两端差异)。

**重建耗时**　Windows 从「帮助 → 导出本次诊断日志…」获取，Mac 从「帮助 → 打开重建耗时日志文件夹」查看 `timing.log`。搜索 `L3D timing total` 查看从引擎收到重建指令到模型包生成的毫秒数，读取和界面显示另计。各阶段说明及跑分方法见[性能测试](docs/windows-porting.md#两端差异)。

**窗口大小**　启动时在鼠标所在屏幕居中打开普通窗口，默认 1440 × 900 逻辑像素，宽高分别不超过可用工作区的 90%。可手动最大化。

**平滑树形**　新重建完成后窗口标题会标明「平滑树形」或提示仅显示分割表面。旧包若只有原始分割表面，需要重新导入原始 CT 重建。请另存新包，保留原有标记。

**Windows 故障反馈**　卡住时先等约 30 秒，让程序记录多次资源用量，再选择「帮助 → 导出本次诊断日志…」。若窗口无响应或已退出，在资源管理器地址栏输入 `%LOCALAPPDATA%\Lung3D\Logs`，根据修改时间找故障时的 `.log`。每次启动单独记录，保留最近 10 次，每份超过 2 MiB 后重新记录。日志仅存本地，包含时间、版本、显卡、推理阶段、图块计数、内存、进程累计 CPU 时间、异常分类及退出码。日志不写入原始报错文本、病例路径、影像、结节或 DICOM 头。转发前请先核对内容。

可在解压目录运行 `python\python.exe -X utf8 -Bu check.py` 自检 CPU，追加空格和菜单中的设备编号可核对 DirectML 执行事件及两套模型与 CPU 的分类一致率。详见[随包说明](apps/windows/README.txt)。Windows 的「检查更新」手动打开项目发布页，请核对平台。仅供非商业研究，未经临床验证。

## Mac 安装与首次打开

1. 打开下载的 DMG，将 **Lung3D** 拖到 **Applications（应用程序）**。复制完成后推出磁盘映像。
2. 在「应用程序」中双击 **Lung3D**。如果正常启动，就可以打开 DICOM 文件夹、ZIP、RAR、7Z 压缩包或 `.lung3d` 模型了。
3. 如果 macOS 提示无法验证开发者或无法检查恶意软件，先点「取消」。本版没有 Apple Developer ID 证书，未经 Apple 公证。确认下载来源可信、文件校验值与发布页一致后，再继续。
4. 打开 **苹果菜单 → 系统设置 → 隐私与安全性**，向下滚动到「安全性」，找到 Lung3D，点 **「仍要打开」**。按提示验证身份，再点「打开」。

没看到「仍要打开」？请从「应用程序」再次双击 Lung3D，然后返回设置查看。若系统明确提示含有恶意软件、文件损坏或校验值不符，请停止安装。详见 [Apple 官方说明](https://support.apple.com/zh-cn/102445)。

### 检查更新

Mac 版每天首次启动时会在后台向 GitHub 查询最新正式版。检查只请求公开的版本信息，不发送病例、文件名或影像。断网时仍可正常使用。

也可以随时选择「Lung3D → 检查更新…」。发现新版后，点击「前往下载」会在默认浏览器打开[最新发布页](https://github.com/Dr-Helium/Lung3D/releases/latest)，由你选择是否下载安装。

## 三维重建界面

以下四张截图来自 Lung3D 桌面版查看器，展示同一例胸部 CT 及其三维重建结果。截图未显示患者姓名、病历号、检查日期或文件名。

### CT 与三维重建对照

左侧显示轴位 CT，右侧显示肺血管和支气管。开启「层面」后，右侧的浅蓝色平面标出当前切片的位置，随左侧翻层同步移动。

![Lung3D 对照视图，左侧为胸部 CT，右侧为对应的三维重建和切片平面](assets/screenshots/ct-comparison.png)

### 双肺血管与支气管

从正面查看双肺。蓝色为肺动脉，红色为肺静脉，灰白色为气管和支气管。右侧可分别调节各层的透明度。

![Lung3D 正面视图，显示双肺动脉、静脉和支气管的分支](assets/screenshots/reconstruction-trees.png)

### 肺叶叠加

点击「五叶」，在管道外叠加半透明的肺叶，观察分支与各肺叶的位置关系。

![Lung3D 五叶视图，半透明肺叶内可见血管和支气管](assets/screenshots/reconstruction-lobes.png)

### 肺段分区

点击「全段」，再切换到「背面」，从后方查看不同颜色的肺段。实际重建中的肺段边界为估算结果。

![Lung3D 背面视图，以不同颜色展示 18 个估算肺段](assets/screenshots/reconstruction-segments.png)

## 使用许可与隐私

**仅限非商业使用。** 本项目原创代码和文档允许非商业使用、修改与分发，商业用途须另行取得书面授权。详见[非商业使用许可协议](LICENSE)。第三方依赖、模型权重和数据按各自许可处理。

源码仓库不含模型权重或病例。请勿在 Issue 或讨论中上传患者影像、模型包或身份信息。

Mac 版采用 PyTorch MPS 和原始 FP32 权重，保留 CPU 回退。历史测试见 [ONNX](docs/experiments/onnx.md)、[原生 Core ML](docs/experiments/coreml.md) 和 [混合精度](docs/experiments/mixed.md)。

## Lung3DShare 在线分享

[Lung3DShare 部署与使用](docs/Lung3DShare.md) · [子项目源码](apps/Lung3DShare/)

Lung3DShare 用于把已重建的模型分享给电脑或手机用户。管理员在网页上手动上传已脱敏的 `.lung3d` 文件，单个文件最多 500 MB。上传完成后自动生成长期链接。桌面 App 不会自动上传病例。

**拿到链接或二维码的人无需登录，即可查看模型名称、完整 CT 和结节标记，也能保存或转发文件。** 分享前请核对模型名、标记和影像中的文字，确认已脱敏并获准分享。

### 管理与分享

在模型库按名称搜索，点击表头按名称、大小或上传时间排序。点击名称即可改名。手机上点「操作」展开菜单。

| 操作 | 用途 |
| --- | --- |
| 查看 | 打开与「复制链接」相同的访客页面，核对接收方看到的内容。 |
| 下载 | 保存原始 `.lung3d` 模型包。 |
| 更新链接 | 生成新地址，旧链接和旧二维码随即失效。请重新复制或分享。 |
| 复制链接 | 复制访客网址。末尾的 12 位英文字母区分大小写。 |
| 分享 | 电脑直接复制带模型名的二维码图片，可粘贴到聊天框。手机直接打开系统分享面板。 |
| 删除 | 确认后删除模型并关闭分享。 |

电脑浏览器无法复制图片时可保存卡片再发送。手机不支持系统分享时可用「复制链接」。手机分享标题为「模型名称 · Lung3DShare」，摘要为「在线查看肺部三维模型」。微信等接收应用决定最终展示样式。更新链接或删除模型无法收回已保存的文件，已签发的读取地址最长仍可使用 5 分钟。

### 访客浏览

打开链接后可查看下载进度、对照 CT 与三维模型、调整图层并保存视图。手机上在 CT 区域上下滑动翻层，点「图层」「肺段」或「结节」打开对应面板，再点一次收起。

### 部署与容量

从仓库根目录执行 `npm ci`、`npm run build:share` 和 `npm run test:share`。静态文件生成到 `dist/share/`，在线服务还需要 Vercel 函数和私有对象存储。支持七牛云 Kodo（华东-浙江）和 Cloudflare R2。部署前请按[部署指南](docs/Lung3DShare.md)完成存储验收。

模型目录默认使用私有 JSON，也可使用 [Turso 托管 SQLite](docs/Lung3DShare.md#可选的-sqlite-目录) 加密保存模型名称和分享码、按分享码摘要查询模型并记录登录尝试。首次启用 SQLite 会创建空表，不自动导入已有记录。管理员可在「设置」调整容量上限，默认 10 GB，预留 0.5 GB。点击「测试连接」检查服务，点击「核对容量」重新统计占用。

## Web 模型查看器

在浏览器打开 [dist/web/index.html](dist/web/index.html)，选择可信的本地 `.lung3d` 文件。可切换图层、对照 CT、查看肺叶和肺段并下载 PNG。页面不上传影像，无需安装 Python。仅支持已有模型的只读浏览，重建请使用桌面版。

开发时从仓库根目录执行 `npm run build:web`。可将生成的单个 HTML 文件放到静态服务器，不要将本地病例一起发布。此离线页面无上传、分享链接或访问管理功能。浏览器需支持 WebGL 2 和 DecompressionStream 的 deflate-raw 模式。已在 Chrome 离线验证。

### 本机 R2 传输测试

使用 Node.js 22.12+ 和 npm ci 安装的依赖。按 [正式部署说明](docs/Lung3DShare.md#cloudflare-r2-部署) 配置私有桶、正式站点 CORS 和 local/.env.share 两套凭据，先完成存储验收。仅本人可读，勿提交。

执行 `npm run test:r2`，在浏览器访问 http://127.0.0.1:8787/ 。该命令生成 dist/r2/index.html 并启动本机转发服务。点击「R2 设置」可查配置。先用 32 MB 随机数据，再按需选择已脱敏且获准上传的 .lung3d。经本机服务流式上传并下载，无需为本地地址开放 CORS，逐字节核对后打开下载的模型。平均 MB/s 按请求开始到响应完成计算，含本机转发与网络等待，不含校验和渲染。正常完成后服务删除本次对象，中断后请检查桶内 checks/。按 Ctrl+C 停止服务。

服务运行时可另开终端执行 `node tests/viewer/r2.mjs`，可追加可信模型路径。Chrome 拦截模拟传输，实际网速需连接 R2 验证。


## 桌面版使用

1. 点击「选择压缩包或文件夹」，打开包含 DICOM 影像的 ZIP、RAR、7Z 或文件夹。文件夹会递归检索子目录，跳过隐藏项和符号链接，影像文件无需扩展名。

   RAR 和 7Z 通过 macOS 自带或 Windows 随包提供的 libarchive 逐项读取，无需安装解压软件。加密、分卷或系统无法解码的压缩包请先解压，再选择文件夹。仅打开可信来源。每次最多检索 20,000 个条目，文件总大小按解压后计算，最多 8 GiB。单个文件超过 32 MB 时跳过。

   如有多个可用 CT 序列，按序列号、层数和层距选择。当前支持标准正向轴位、等间距、单帧 CT。跳过斜位、多帧和几何不完整的序列。仅有一个可用序列时自动进入。

   1024 × 1024 序列超过 2.6 亿体素时，导入器逐层对 2 × 2 像素的 HU 求均值并取整，保留每一层，显示「1024 → 512」。行列间距相应加倍，原点平移至首个像素块的中心，层距不变。降采样后仍超过上限的序列会提示缩小扫描范围。小序列保留原分辨率。降采样会降低细节分辨率，核对细小结构时请保留原始 DICOM。
2. 滚轮、上下键或滑块翻层，可切换肺窗和纵隔窗。按患者坐标从足到头编号。确认序列后点击开始重建。本地 nnU-Net Dataset117 fold 0 采用滑窗推理，Mac 优先 MPS，Windows 使用菜单选择的设备。右侧显示重建阶段和进度，期间可继续翻层、切窗和局部放大。取消会结束计算进程，清空当前会话。
3. 重建完成后在对照或 CT 视图点击结节内部。可开启轴位血管叠加，蓝色为肺动脉、红色为肺静脉。点列表或轮廓选中目标，调整搜索半径和扩展程度，翻层核对。单击列表中的黄色名称可直接改名（最多 8 个字符），回车或点别处确认，Esc 取消，清空可恢复默认名称。点击名称下方的层数可定位到结节中心层。保存模型包时会保留名称，CT 图上仍用编号标记。× 删除。允许无标记。

   点击「局部放大」查看 2.5 倍轴位图。放大时默认聚焦已选中的结节，无选中目标时聚焦影像中心。拖动平移，滚轮翻层，单击选点。点击结节列表可切换目标。按 Esc 或点击「返回全图」退出放大，保留当前层和窗位。

4. 三维视图支持旋转、缩放和控制图层。默认使用白底正交视图，优先显示平滑树形。增删和调整会同步更新三维结节，无需重新推理。修正过的结节可切换原轮廓与修正轮廓，保存时使用当前选择。旧包只有中心点时保留示意球。
5. 点击保存模型包，选择本地路径。保存面板默认使用文件夹名或压缩包的主文件名，例如「病例.01.zip」对应「病例.01.lung3d」。若原文件名包含身份信息，请在保存时按需修改。打开其他文件前请先保存。新重建的模型或结节修改尚未保存时，关闭窗口或退出应用会提示保存。仅调整视角、图层或透明度不会触发提醒。

## 模型浏览

桌面版和 Web 版打开 .lung3d 均为只读。仅在当前 DICOM 重建会话中可以返回制作，保存后仍可继续编辑。

由 DICOM 重建的病例可通过「查看模型」和「返回制作」切换。添加、修改和保存结节在制作模式完成。两种模式都可以切换「CT」「对照」「重建」。对照时左侧显示 CT，右侧显示三维模型。

- 点击三维模型可定位到 CT 对应层面和位置。按住拖动旋转、滚轮缩放，或用六向按钮和自动旋转。左下角为三维比例尺。「保存视图」导出白底三维 PNG。当前源码构建的 Mac 版以原文件名为前缀，Web 和在线查看器以 `Lung3D` 为前缀，均附加精确到毫秒的本地时间，方便连续截图，例如 `Lung3D_20261224_153012_084.png`。
- 肺动脉、肺静脉、支气管和每个黄色结节都可分别勾选、调节不透明度。结节名称列固定宽度，超长名称悬停可查看全文。点击结节名称可定位到中心层。三维显隐不改变 CT 轮廓或已保存的标记。
- 右半侧和左半侧以模型中心平面裁切。选择上方肺叶快捷键，显示该叶的估算分支和通往肺门的共享主干，同侧其他肺叶的相连分支保留约 2.5 cm 短段。再次点击或选「双侧」取消。肺叶外壳、肺段和结节独立控制。旧包缺少分支数据，需用原始 DICOM 重新重建才能使用单叶管道。
- CT 可用滚轮或滑块翻层。「层面」在三维模型中显示对应平面，「剖切」隐藏平面上方的结构。模型包的「叠加血管与气道截线」使用分割表面与当前切片的交线，可能与原始标签略有差异。

## 三维显示

平滑树形从分割标签提取中心线，去除体素台阶，保留局部转折并圆滑过渡。显示管径结合下游分支数和局部分割半径，沿分支逐渐收细，末端圆钝。平滑树形会参考本例气道末支的中位长度，缩短肺动静脉最后一次分叉之后的显示部分，保留主干和分叉。有效末支不足时维持原长。轴位叠加和结节修正仍使用原始分割标签，肺段估算仍使用原样条拟合的末梢坐标。肺门处沿原分割骨架向近端保留肺动脉共同主干。肺静脉按截断点相对骨架根部的左右位置分组，同侧上、下分支可显示为一组，省略两侧共用的中心路径。汇合形态仅为示意，不能据此判断实际静脉开口。部分细枝与中心大血管会被省略，显示管径和分支末端为示意，不能用来测量或判断实际接触关系。请对照原始 CT 核对。结节勾画使用原始分割标签，切换视图不改变标注。

当前默认树形参数见 [tubes.py](engine/lung3d/tubes.py)。中心线去噪和拐角圆滑的高斯标准差分别为 1.2 mm 和 0.65 mm，直线段拟合的最大允许偏差为 0.38 mm。血管末支按气道末支长度调整后，显示管径从最后一个分叉开始逐渐额外收细，最多收细 12%。

无法提取有效树形时保留分割表面。旧模型包仍可阅读，保留保存时的外观。要应用当前参数，需重新导入原始 DICOM 重建。

## 肺叶与肺段

进入查看模式，在「肺叶与肺段」中点「五叶」「全段」或「隐藏」。点击叶名前的箭头展开肺段，勾选需要的区域显示范围，肺叶和肺段默认不透明度均为 50%，可拖动滑块调整。选择某一段时会关闭对应的整叶，避免遮挡。轴位 CT 同步显示可见区域的网格截线。旧模型包可以继续浏览，如需增加图层，请用原始 DICOM 重新重建。

单叶管道沿已重建的中心线追踪。根据末次分叉后、显示缩短前的末端约 10 mm 在肺叶标签内的多数归属分配末梢。若中心线上没有有效标签，依次在距采样点 2、4 mm 的六个轴向位置取样。无多数归属的末梢不加入单叶模型。沿父分支逐级回溯至当前树根，合并共用路径，重新生成闭合表面。气道可延伸至气管，静脉沿已有同侧主干回溯。从相邻分支离开目标树的分叉点起，沿现有中心线保留约 25 mm，途中再次分叉时沿各路径累计长度。人工截断处显示平口，原有分支不足 25 mm 时保留至原末端。不会跨越原有断口补接。已保存的单叶网格不自动更新，需要重新重建才能显示短段。跨叶走行、静脉共干、分割误差都可能导致错配或遗漏。需对照全肺树与原始 CT 复核。

Dataset291 fold 0 分割肺叶。肺段沿用旧 demo 的 18 区命名与配色，使用示例估算区域的相对中心匹配当前病例的支气管和肺动脉末梢，再按物理距离在叶内划分区域。分支不足或匹配失败时会省略该叶的肺段。肺段名称与边界均为估算，可能错配，未做临床验证，不能作为手术规划依据。

## 数据约定

.lung3d 是 ZIP。manifest.json 版本 1 的 shape、spacing、origin 均按 x、y、z 排列，原点为首层首像素中心的患者 LPS 毫米坐标。targets 中可选的 name 保存结节名称，xyz 从零开始，界面层号为 z + 1，lpsMM 为患者空间坐标。model.glb 包含 PA、PV、Airway。有 surface.glb 时，model.glb 为平滑树形，surface.glb 为直接分割表面；只有 model.glb 时使用分割表面。网格坐标为相对原点的 (x·dx, z·dz, −y·dy) / 1000 米。可选的 regions.glb 使用相同坐标，Lobe1–5 依次为左上、左下、右上、右中、右下叶，Segment1–10 属于右肺，Segment11–18 属于左肺。可选的 lobar.glb 保存按叶生成的管道，节点名为 PA_Lobe1、PV_Lobe1、Airway_Lobe1 等，编号与 regions.glb 一致。未匹配到分支的节点省略。ct/{z}.jpg 为逐层肺窗图，窗宽 1500、窗位 −600。每个新目标的 runs 按 [z, y, 起始 x, 结束 x] 记录含两端的体素行。三维查看器根据它生成表面，单独提取 GLB 不含结节。原始 HU 不随包保存，需保留原始 DICOM。

未直接写入姓名、病历号或原始 DICOM 头。像素可能含烧录文字，所有病例文件仍应按敏感影像管理。只打开可信来源的文件。每次选点或调整先在 HU 上估计连通区域，再去除向轮廓外连续延伸的动静脉标签，保留与选点连通的部分。若中心位于血管标签内、标签仅在轮廓内部、剩余少于 4 个体素或减少超过 40%，保留原轮廓并提示核对。这些是原型保护条件，不能保证排除所有血管。轴位叠加使用原始分割标签，三维表面另有小分支过滤和简化。标签仅保留在当前重建会话中，回读时只能对照已保存的轮廓，不能重新计算。未做临床精度验证，可能出现漏分、断支或动静脉误分。未引入旧 demo 针对特定病例的分支编号和固定肺门根节点。

## 开发

目录分工、平台边界与新增文件规则见 [AGENTS.md](AGENTS.md)。桌面版提供 Apple Silicon Mac 构建和 Windows x64 交叉构建。已构建的应用位于 `dist/macos/Lung3D.app`，本机示例放在 `local/samples/`。

以下命令从仓库根目录执行。Web 构建只需要 Node.js 和 npm。首次安装时运行 `npm ci`，依赖应安装在本项目的 `node_modules/` 中。

Mac 构建还需要 Swift 工具链、rsync、uv 和 Apple Silicon 版 CPython 3.12。在项目内创建专用环境。以下命令使用 uv 管理的 Python，`uv pip sync` 会移除该环境中未列出的包。

```sh
uv python install 3.12
uv venv --managed-python --python 3.12 local/.venv
uv pip sync --python local/.venv/bin/python scripts/macos/requirements.txt
```

将可信来源的两套 nnU-Net 原始模型目录放入 `models/source/`，目录名分别以 `Dataset117_` 和 `Dataset291_` 开头。每套目录下应有唯一的 `plans.json`，同级包含 `dataset.json` 和 `fold_0/checkpoint_final.pth`。构建脚本从虚拟环境定位基础 Python，并复制打包所需的依赖。虚拟环境、权重和本地病例均不提交到 Git。

```sh
npm run build:macos
npm run build:web
npm test
# 可选，使用本机 Chrome 和已构建的 App 离线验证模型浏览
npm run test:viewer -- local/samples/*.lung3d
npm run test:web -- local/samples/*.lung3d
# 可选，使用 Python 3 对比两个读取器的元数据、网格和每张 CT
npm run test:format -- local/samples/*.lung3d
# 可选，使用本机可信的胸部 CT 压缩包或文件夹做完整推理与归档验证
npm test -- /path/to/ct.zip
```

增量构建会复用 App 内已有运行时及权重。更新依赖或模型时运行 `REBUILD_RUNTIME=1 npm run build:macos`，旧运行时移至 `local/previous-runtime.*` 以便回退，仍占用本机磁盘。

构建阶段由 [export.py](scripts/models/export.py) 解析两个 nnU-Net 配置，逐张量验证并只打包推理所需的 `network.pt` 和 `inference.json`。推理按原顺序累加 FP32 分数，沿 z 轴保留一个图块深度，完成的层立即转成标签。显卡初始化或计算失败时尝试 CPU。

同一病例和后端可运行 `LUNG_REFERENCE="$PWD/local/reference.json" npm test -- /path/to/ct.zip`。首次成功后写入两份标签及三个 GLB 的 SHA-256，后续运行逐项比对。不同病例使用独立文件。此检查用于发现字节变化，不代表临床准确性。

`npm test` 运行归档格式、桌面消息接口和引擎单元测试，在 macOS 上还会离线验证版本比较和每日检查逻辑。引擎测试使用已构建 App 的 Python 和仓库内的源码。完整推理测试使用两个固定测试点，需至少 334 × 245 × 181 的胸部序列。仓库不包含运行时、权重或病例。

### 独立 PACS 客户端

[packages/pacs-client](packages/pacs-client/README.md) 封装 RSVS v3 查询、序列选择及 DICOM 下载，保留 Python API 与命令行。它使用独立环境，桌面应用和 Web 构建均不依赖此包。站点配置放在已忽略的 `local/pacs-client/site.local.json`，凭据仅在运行时提供。

~~~sh
uv venv --python 3.13 local/pacs-client/venv
uv pip install --python local/pacs-client/venv/bin/python -e packages/pacs-client
local/pacs-client/venv/bin/pacs-client --list
local/pacs-client/venv/bin/python -m unittest discover -s packages/pacs-client/tests -v
~~~

### 从 Mac 构建 Windows x64 包

日常以 Mac 版为主，大版本功能稳定后再集中移植。开始前先读[Windows 移植复盘与验收清单](docs/windows-porting.md)，尤其注意 1% 停顿和树形回退。

按上述步骤准备 Node.js、uv、Python 3.12 环境和可信权重，另需 .NET SDK（本机用 9.0.306，目标 net8.0-windows）、curl。运行 `npm run build:windows`，产物位于 `dist/windows/0.5.2/`。构建过程需要下载 NuGet 包、Python 嵌入版、LibArchive.Net 和 Windows wheels。只打包推理所需的 ONNX 文件及配置。

默认读取 Mac 构建目录内的 weights，也可用 `LUNG_RUNTIME=/Applications/Lung3D.app/Contents/Resources npm run build:windows` 指定已安装版本。没有现成权重时从 models/source 导出。转换使用固定尺寸 FP32 图块、opset 17，分别对两个网络做合成输入对照。仅在确认本地模型与配置未变时可用 `REUSE_ONNX=1 npm run build:windows` 复用 local/windows/weights。Windows 发布前还需分别在 CPU、NVIDIA、AMD 实机验证自检、导入重建、取消、截图、未保存提醒及模型回读。

### 独立跑分 PostBench 2

从已有构建生成 `dist/postbench/` 下的独立 ZIP。Windows 使用基础 ZIP。Mac 使用本地 App 的 Python 和权重，另需 Windows 模型导出步骤生成的 `local/windows/weights` 和 Mac 版 `local/windows/export/onnxruntime`。两套权重须来自同一基线。

```sh
local/.venv/bin/python apps/postbench/build.py windows
local/.venv/bin/python apps/postbench/build.py macos
```

完整解压，Windows 双击 `Start.cmd`，Mac 双击 `Start.command`。选取同一份可信 CT 压缩包，自动选择有效层数最多的序列。命令行可传入压缩包或文件夹路径。完成后只需查看或反馈同目录 `PostBench2-*.log`。不修改桌面版，不保存患者影像和模型。重新打包前移走原输出目录以保留日志。

默认运行一次完整分割和两套 CPU 图块测试。独立包的 `CPU-only` 入口只做 CPU 抽样，无需重复运行。CPU 使用 ONNX Runtime，Mac 的抽样成绩不代表桌面版 PyTorch CPU 回退性能。

几何对照使用同一份标签对比原始几何处理与并行方案，分别验证 CT 体素、四份 GLB 和归档各文件是否一致。估算单次收益时优先看 `with_startup_ms`，只比较 `valid=True` 的行。测试中的最佳单次成绩还需要多例复测，详见[实验说明](docs/windows-porting.md#postbench-独立实验)。

### 查看器与桌面通信

工作区通过 [desktop.mjs](packages/bridge/src/desktop.mjs) 适配 WKWebView 和 WebView2。Windows 宿主使用 WinForms 和 WebView2，文件操作与计算进程管理见 [Program.cs](apps/windows/Program.cs)。共享 [viewer.js](packages/viewer/src/viewer.js) 的 `loadModel` 接受 base64 或 ArrayBuffer 格式的 GLB，`createViewer` 将三维选点与截图结果回传给调用方。当前控件仍使用工作区的 HTML 结构，桌面端仍由 Python 解包 .lung3d。
