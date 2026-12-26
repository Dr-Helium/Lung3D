# 从稳定的 Mac 版移植 Lung3D 到 Windows

**日常以 Mac 版为主。一个大版本功能稳定后，锁定 Mac 基线，再集中更新 Windows 版。** 复用现有 Windows 宿主及其管道、设备选择、回退和日志。本文记录从 0.5.1 首次移植至 0.5.2 的经验，后续版本以当次源码和实测为准。

## 两端差异

0.5.2 仅提供完整包。Windows 已移除 CUDA 推理、菜单及扩展构建，旧扩展不再生效。测试请解压到新目录。以下为后续移植基线，文末 R7 和独立跑分记录仅作历史对照。

| 项目 | Apple Silicon Mac | Windows x64 |
| --- | --- | --- |
| 宿主 | Swift、WKWebView，应用菜单调用系统关于面板，每日检查更新 | WinForms、WebView2，帮助菜单打开 `About.cs`，图标嵌入程序集。修改 Mac 文案同时核对版本、功能说明、研究限制和署名。检查更新手动打开发布页 |
| 默认设备 | 每次启动自动优先 MPS，原始 PyTorch FP32，失败走 PyTorch CPU | DirectML 优先专用显存最大的硬件。按非零 LUID 去重，名称、显存和 PCI 厂商型号都相同的后续设备放在子菜单。成功后按实际使用项记忆，保留 DXGI 原编号 |
| 显式 CPU | Mac 桌面版不提供设备菜单，保留 PyTorch CPU 自动回退。ONNX CPU 测试限独立 PostBench | 复用 DirectML 包里的 ORT 与 ONNX。最多 8 进程。单处理器组内每物理核选一个允许的逻辑位，先分高性能核，再分其余核。拓扑不可读时使用单会话，不限制界面进程亲和性 |
| 内存预算 | 物理内存的 80%，静态估算，不反映其他程序实时占用 | 当前可用物理内存与可提交内存取小值 |
| 子进程 | Python 以独立进程组启动，重置或退出时 Swift 终止整组 | 保留 UTF-8 管道、PeekNamedPipe 及 Kill(true)。DirectML 初始化或单图块超过 90 秒时在隔离进程内以单 CPU 会话重试该块，下一网络采用 CPU 计划。CPU 每步限 300 秒 |
| 诊断 | 帮助菜单打开 `~/Library/Logs/Lung3D/timing.log` | 帮助菜单导出本次日志。新增 `geometry_workers` 是池大小，`cpu_plan` 两个数字依次是进程数和每会话线程数。采样行的 `inference=` 列出活动推理进程各自的 CPU 时间和内存。新增字段同步更新 Diagnostics.cs 白名单与 tests/windows |
| 构建 | 运行 `npm run build:macos`，仅带 PT 权重。DMG 本地临时签名，未经公证 | 在 Mac 交叉发布自包含 ZIP，需 WebView2 与 VC++ x64 运行库。编译和日志测试通过后仍须 Windows 实机验收 |

### 调度与可比性

- 只在桌面协议中启用病例进程池。少于 32 层走串行。其余按物理核数 n 选 n（n≤2）或 n−1，最多 8 个，同时预留 3 GiB 后按每进程 2 GiB 限制。不够两进程则串行。顺序解压、最多 16 个待解码切片，按位置回填。Windows 显式 CPU 在推理前释放池，推理结束后重建。
- `parallel.py` 在共享标签上裁剪各层，复用连通域计算。每个进程一次只做一个网格简化。优先排大分支，按原顺序组装 GLB。失败退回串行表面、平滑树和可选肺叶。JPEG 最多 8 线程，按层写入，GLB 用 DEFLATE 级别 1。比较解压内容，压缩包文件大小可能变化。
- Windows CPU 预留 4 GiB，再按每会话 5 GiB、至少 3 核和图块数限制，从 8、4、2、1 中选可行的最大并发，最少 1。每会话最多 8 线程。24 核且预算至少 44 GiB 时可用 8×3。每进程只保留一个待返回任务，FP32 原序累加。失败时降低并发，从当前网络首块重算。
- `read` 含冷启动，`parallel` 是并行几何墙钟时间，不能再相加串行阶段。若出现串行阶段，检查是否回退。`total` 从 build 到包生成，排除选片、读取、传送和显示。`cached` 不计入重建对照。切换后端必须重新导入。不要把 PostBench 单图块吞吐当成整例加速比。
- 本地 M4 Pro 一例 MPS 首轮 R7 116.435 秒，R8 102.465 秒，其中并行几何 9.023 秒，打包 0.452 秒。R8 两份标签和四份 GLB 与同例旧版结果逐字节相同。一次对照不能代表所有硬件和病例。

- 已移除的 R8 Mac ONNX 试验版曾用同例纯 CPU（2×6）完成 180 + 18 个图块，总计 396.013 秒，两个网络均未回退。期间有构建与测试，记录用于验证流程。对比 MPS，平滑树与单叶分支 GLB 相同，两份标签、原始表面和区域 GLB 的摘要不同，尚未量化体素差异。另取局部滑窗比较 ONNX CPU 2×6 和 1×7，两个网络均无标签差异。完整 CPU 测试后还调整了日志和 JPEG 分批写入，最终分发包另做了解码、网格和归档回读测试。

### 0.5.2 回归与实机验收

- [x] `tests/engine/test_parallel.py` 覆盖物理核分配、内存预算、乱序任务融合、失败降档重算、切片回填与 JPEG 内容。Windows 日志与同型适配器分组见 `tests/windows/Program.cs`。
- [x] Mac 重置测试确认进程组退出。强制终止时 Python 资源跟踪器提示清理 6 个信号量，未观察到残留子进程。
- [ ] 4090 实机在新目录验证 DirectML 0、同型子菜单、CPU 以及重启后的选择。系统报告一张卡，DXGI 两条记录的 LUID 不同，尚无法断言第二条的来源。
- [ ] Windows 用同一 CT 分别重建，核对两次网络、平滑树、肺段与单叶、保存和回读。中途取消后确认无遗留进程。核对低内存降档、显卡异常回退、日志导出和关于窗口在 100% 与 150% 缩放下的显示。

## 1. 确认要复现哪一个 Mac 版

- 记录 Mac 版本、构建号、源码提交、未提交改动，以及 Dataset117 和 Dataset291 的 `network.pt`、`inference.json` 校验值。**指定 `LUNG_RUNTIME` 只决定从哪里取权重，Windows 构建仍用当前工作区的界面和引擎。** 已安装 App 和工作区不同步时，先找到对应源码。
- 在稳定的 Mac 版上用固定的可信 CT 验证导入、重建、标记、保存和重开。保留典型视角，尤其是末支、肺门、肺段和单叶分支。病例、对照结果、截图与权重只留本机。新版本另建对照文件，避免覆盖旧基线。
- 对照上次 Windows 版检查新增功能。界面复用 [workbench](../packages/workbench/) 和 [viewer](../packages/viewer/)，宿主消息复用 [desktop.mjs](../packages/bridge/src/desktop.mjs)。Swift 新增的菜单、文件选择、快捷键、退出保存和更新逻辑要逐项核对 [Program.cs](../apps/windows/Program.cs)。例如 0.5.1 的 Windows 更新入口只打开发布页，Mac 版还有每日检查。
- 查看 [build.py](../apps/windows/build.py) 的复制清单。当前只复制 `engine/lung3d/` 和 `inference/` 两层的 Python 文件。若新增子包、非 Python 资源、模型或 DLL，要改打包脚本，再查解压目录。新增归档字段要验证旧包回读与 Web 兼容。

### 在构建时留下基线记录

以已安装的 Mac 版为例，在与它对应的源码目录运行以下命令。若以刚构建的包为准，将 `app` 改为 `dist/macos/Lung3D.app/Contents`。

```sh
app=/Applications/Lung3D.app/Contents
git rev-parse HEAD
git status --short
plutil -extract CFBundleShortVersionString raw "$app/Info.plist"
plutil -extract CFBundleVersion raw "$app/Info.plist"
shasum -a 256 "$app"/Resources/weights/Dataset{117,291}/{network.pt,inference.json}
```

当前 Mac 构建脚本没有把 Git 提交写入 App。以上命令分别读取工作区和安装包，不能自动证明二者对应。将输出和实际构建记录一起保存，另存未提交源码的差异及新增文件。找不到对应记录时，从选定的源码重新构建并验证 Mac 基线，再开始移植。

## 2. 从 Mac 构建

按 [README 开发说明](../README.md#开发) 准备工具链、依赖和可信权重。以下命令从仓库根目录执行，假设工作区已对应稳定 Mac 版。

```sh
npm run build:macos
npm test
dotnet run --project tests/windows
unset REUSE_ONNX NO_RESTORE
npm run build:windows
```

- Mac 依赖或权重变化时，第一步改用 `REBUILD_RUNTIME=1 npm run build:macos`。采用已安装 Mac 版的权重时，最后一步换成 `LUNG_RUNTIME=/Applications/Lung3D.app/Contents/Resources npm run build:windows`。确认其下 `weights/Dataset117` 和 `weights/Dataset291` 均存在。权重根目录不存在时脚本会从 `models/source/` 导出。
- 新大版本第一次构建重新转换模型。只有权重、配置、网络结构和转换代码都未变时才用 `REUSE_ONNX=1 npm run build:windows`。脚本按字符串是否为空判断，写成 `REUSE_ONNX=0` 也会跳过转换。
- Mac 保留 PyTorch MPS 和 FP32。Windows 用 ONNX Runtime CPU 或 DirectML。[export.py](../apps/windows/export.py) 导出固定尺寸 FP32、opset 17，每套模型各用一个合成图块对照 PyTorch 与 ONNX CPU。当前分类一致率要求至少 99.9%，平均绝对误差不超过 0.001。该检查不覆盖桌面通信、真实 CT 和网格生成。
- `npm test` 使用 Mac 运行时。`dotnet run --project tests/windows` 用 .NET 9 验证日志。另在独立环境按 [Windows 依赖版本](../apps/windows/requirements.txt) 跑引擎测试，尤其是 [test_tubes.py](../tests/engine/test_tubes.py)。避免把 Windows 依赖同步到 Mac 主环境。

## 3. 这次踩过的坑

### 三种设备都停在 1%（R3 → R4）

**已确认的范围。** 双 RTX 4090 机器上，DirectML 0、DirectML 1、CPU 分别等待约 105、97、64 秒后手动取消。日志到 `network 117` 和「载入气道与血管分割网络」后一直是 `inference=none`，引擎累计 `cpu_ms` 不再增长，系统仍有约 52 GiB 可用内存。推理子进程还没创建，显卡超时计时也没有开始。换卡偶尔成功不能证明某张卡有问题。

**保留 R4 的两项改动。** [prepare_windows](../engine/lung3d/inference/__init__.py) 在命令主线程加载 SciPy 和两套配置，再启动重建线程。宿主传 `LUNG_PIPE=1`，[windows_input.py](../engine/lung3d/windows_input.py) 在重建期间先用 `PeekNamedPipe` 检查可读字节，空闲时短暂等待。整次会话使用同一原始读取器，处理分包、粘包和跨块 UTF-8，避免文本流预读下一条命令。R4 后用户确认 DirectML 0 重建成功。两项改动同时上线，原始阻塞点未单独证实。

回归时先不操作，等首个图块完成，再连续翻层、取消和重新导入。只有翻层才恢复进度也算异常。见 [test_windows_input.py](../tests/engine/test_windows_input.py)。

### 重建完成却显示全部细枝（R5）

**已复现。** Windows SciPy 1.15.3 的 `make_smoothing_spline` 只接受一维观测值。Mac 所用 SciPy 1.18.1 可一次传三维坐标。旧代码在 `region_terminal` 报错后，[engine.py](../engine/lung3d/engine.py) 回退到原始分割表面，界面仍显示完成。旧测试调用 `schematic` 时没传肺段定位参数，跳过了出错分支。

1. 保留 [tubes.py](../engine/lung3d/tubes.py) 中逐坐标轴拟合再合并的写法，固定 `lam=94`。测试按桌面实际调用 `schematic(labels, spacing, progress, terminals, branches)`，传入两个空字典并检查填充结果。
2. 先用同一份标签隔离网格差异，再比较两端推理。0.5.1 本地样例在 Mac 上用两套依赖对照，中心线、管径、网格顶点、索引、法线和颜色一致，GLB 整文件哈希不同。跨环境哈希不同先比较几何数据。同一标签优先逐数组比较，若有差异，记录具体偏差并回看固定视角。跨后端暂无统一几何容差，不能套用图块分类阈值。分支数随病例变化。
3. 用已知可生成树形的病例，确认标题为「平滑树形」，日志有 `smooth=True`。核对气道末支长度参照、末次分叉后缩短和最多 12% 的额外收细、肺门主干、单叶约 25 mm 邻支短段。核对 `lobar=True` 和实际单叶操作。
4. 检查归档。0.5.1 同时有 `model.glb` 与 `surface.glb` 时，前者是平滑树形，后者是直接分割表面。`regions.glb` 和 `lobar.glb` 分别用于肺叶肺段和单叶管道。已知能生成树形的对照病例若只生成分割表面，即使提示完成也判定该项失败。旧包只有分割表面时，安装补丁不会补出树形，需要重新导入原始 CT，另存新包并保留旧标记。

### 推理已启动但卡住或回退（R2、R3）

- 设备号是 DXGI 枚举位置，不能假定 0 是核显或 1 是独显。首次按专用显存排序，成功后在 `%LOCALAPPDATA%\Lung3D\device.txt` 记录实际使用的设备。复测核对菜单、日志和执行后端。
- 保留 [DirectML 串行执行和关闭内存模式](../engine/lung3d/inference/onnx_backend.py)及[独立推理进程](../engine/lung3d/inference/isolated.py)。驱动一直不返回时，仅捕获异常无效。显卡初始化和每个图块分别限时 90 秒，CPU 分别限时 300 秒。显卡超时、报错或输出无效时结束子进程，在 CPU 重算当前块，本次后续网络沿用 CPU。
- Dataset291 单块输出约 200 MiB。减少跨进程复制，保持交给滑窗的分数独立、可写、FP32，融合会原地乘权重。见 [test_inference.py](../tests/engine/test_inference.py)。

## 4. 第一份测试包就要能导出日志

卡住时保留约 30 秒，采集多次 5 秒采样，选择「帮助 → 导出本次诊断日志」。无响应或已退出时，从 `%LOCALAPPDATA%\Lung3D\Logs` 按修改时间找故障那次文件。只发核对过的日志。保留[宿主独立采样和过滤](../apps/windows/Diagnostics.cs)，Python 标准输出只传 JSON 协议，标准错误仅将[限定的诊断字段](../engine/lung3d/inference/diagnostics.py)写入日志。

| 最后看到的记录 | 优先检查 |
| --- | --- |
| 缺少 `startup` 或 `pipe_ready` | EXE、DLL 与 Python 是否同版，嵌入运行时、依赖和宿主环境变量 |
| `scipy_start` 后无 `scipy_ready`，或停在 `config` | SciPy 原生库、对应权重目录和配置 |
| `prepared`、`grid` 后无 `worker` | 滤波、重采样、共享内存分配、创建子进程。结合累计 CPU 时间和剩余内存判断 |
| `worker`、`runtime`、`session` 后无 `ready` | 子进程、ORT 加载、模型及设备初始化。查 `error`、`timeout`、`exit`、`fallback` |
| `ready`、`first` 后无 `inferred` | 首块计算和进程通信。后续看图块计数及两个网络的 `finish` |
| 分割完成但显示异常 | 中心线、拟合、肺叶分支、`smooth`、`lobar` 和归档内容 |

## 5. Windows 实机验收与交付

完整解压到短路径，确认 WebView2 Runtime 和 Visual C++ x64 运行库可用。在 EXE 所在目录打开命令提示符。第二条按实际菜单编号逐卡执行。用同次启动日志中的 `adapter=` 和 `name=` 对照显卡型号，记录自检的 `GPU kernel events` 与 `CPU agreement`。有 DirectML 事件说明显卡参与了计算，部分算子仍可能在 CPU 执行。

```bat
python\python.exe -X utf8 -Bu check.py
python\python.exe -X utf8 -Bu check.py 0
```

- [ ] 分别记录 CPU、NVIDIA、AMD 的系统、显卡、驱动和结果。各设备都要跑完两套模型。仅对 NVIDIA 和 AMD 的显卡自检，另要求两套模型的 DirectML 执行事件数均大于零，与 CPU 分类一致率均至少 99.9%。[自检](../apps/windows/check.py)绕过桌面管道，还要从 EXE 走完整流程。未测设备写「未测」。
- [ ] 桌面重建时，对照 `request=build selected=`，在 `network 117` 和 `network 291` 后分别找 `L3D ready <编号>` 与 `finish`。`ready -1` 表示 CPU，出现 `L3D fallback` 或 `fallback=1` 要单列为回退。主程序日志能确认会话选择，逐算子的执行事件只在自检中采集。`device.txt` 保存菜单文字，如 `DirectML 1 · 显卡名称` 或 `CPU`。
- [ ] 冷启动、中文路径、文件夹及 ZIP/RAR/7Z 导入、多序列选择、重建中翻层与取消、设备记忆、日志导出。RAR/7Z 核对随包 x64 `archive.dll` 和宽字符路径。
- [ ] 同一可信 CT 从头重建，检查树形与肺段、结节编辑、PNG、退出保存提醒及跨端回读新旧模型。R6 默认普通窗口居中，1440 × 900 逻辑像素，宽高分别不超过工作区 90%，核对高 DPI、多屏和手动最大化。
- [ ] 核对 `package.json`、关于窗口、日志头、随包说明和下载名称。修订号另写在 `Program.cs`、`Diagnostics.cs` 和 `README.txt`。同一版本构建会覆盖同名 ZIP，先留存旧包和 SHA-256。
- [ ] 完整包在 `dist/windows/<版本>/`。大版本优先发完整包。构建脚本不生成补丁。若发累积补丁，用每个受支持旧版的干净副本分别覆盖，和新完整包逐文件比较相对路径、大小及 SHA-256，检查多余和缺失文件，再从每个覆盖后的目录运行 check.py，启动 EXE 完整重建并回读旧模型。旧文件需删除或运行时有变化时优先全新解压。排除病例、日志、密钥和训练检查点。

每次移植后补记 Mac 基线、Windows 修订、依赖变动、各设备结果、未解决问题和新增回归测试。0.5.1 已收到 R4 在 DirectML 0 完成重建的反馈，R5 做过同标签跨依赖对照，R6 已交叉编译和校验补丁。下一版仍需独立实机验收。

### R7 性能测试（历史记录）

- [x] 双端用单调时钟记录毫秒数。`scan` / `read` 单列，`total` 从引擎收到 build 到归档完成，排除显示和保存。`cached` 只重新打包，不能计入性能对比。任务 117 为血管气道、291 为肺叶。`init` 包括 Windows 启动子进程和重试；`infer` 包括推理、数据传输、滑窗融合与进程回收，扣除初始化。`preprocess` / `restore` 为预处理和标签还原。`surface`、`tree`、`regions`、`lobar`、`package` 分别记录表面、平滑树、肺叶肺段、单叶分支、打包。`delta_ms` 仍是进度消息间隔。
- [ ] **同一 CT 对照**。Mac 用 `dist/macos/Lung3D.app/Contents/Resources/python/bin/python3.12 -IBu apps/windows/benchmark.py local/samples/scan.zip mps`。脚本每轮取第一组 CT，同一引擎进程跑四轮，每轮重建网络。首轮单列，后三轮取中位数。确认无回退、两套网络和四份网格均完成。NVIDIA 监测值为 nvidia-smi 整卡采样峰值，包含其他程序。digest 只在跑分时输出，限本地对照。哈希不同需进一步对比体素与几何，不能据此断定精度变化。根据实测瓶颈再评估 TensorRT 和 FP16。

本地 M4 Pro 基线（0.5.1 R7，2026-12-25）。同一示例连续四轮，两个网络均使用 MPS，未回退。首轮总耗时 116.435 秒，后三轮中位数 115.914 秒。后三轮各阶段中位数中，血管气道推理 81.290 秒，肺叶推理 7.750 秒，平滑树 8.748 秒，单叶分支 6.986 秒。测试期间另有编译和打包任务，仅作初步参考。Windows 待测。

### PostBench 独立实验

R7 实机日志中两个 RTX 4090 的 DXGI LUID 不同，用户反馈 nvidia-smi 只列一张。两次重建分别使用 DirectML 0 和 CUDA 0，均完成平滑树与单叶分支。暂不按名称合并。PostBench 通过驱动查询 CUDA 序号和 LUID，与当次 DXGI 列表核对。若 `cuda_ordinal=-1`，表示未能匹配，不能由此判断第二条记录的成因。默认使用优先匹配的 DirectML 设备，不执行 CUDA 推理。

Windows x64 通过 GetLogicalProcessorInformationEx 读取物理核心掩码，每核在当前允许集合中选一个逻辑处理器。只给本次进程和子进程设置亲和性，限制 BLAS、OpenMP 和 VTK 嵌套并行。不支持多个处理器组，遇到不支持的拓扑会停止。效率等级有差异时增加最高等级组。Mac 交给系统调度，不模拟 Windows 绑核。

- `read_cold` 是本轮首次读取，系统文件缓存可能已热。`read_warm` 为重复读取。`read_processes` 在已启动的进程池中并行解码，顺序读取归档，按位置还原。核对 `identical_hu`。
- 以原算法依次生成表面、平滑树、肺叶肺段、单叶分支的总时间为基线。优化版按类别裁剪，将连通域结果用于表面与中心线，跨进程只读共享两份标签，按分支点数安排全肺与单叶任务。平滑和简化留在各进程内。滤波按轴拆分，线程沿非滤波轴分区。
- `all3_t4` 代表可调度全部选中核心，3 个工作进程，每个大体积滤波最多用 4 个线程。进程数受可用内存估算、层任务数量和平台上限约束。比较 `avg_cpu_cores`、`geometry_ms`、`with_startup_ms`，最后一项含标签复制与启动，均不含校验、进程退出和前端。计时用原算法的同一套并行库限制。单进程优化组也经过进程池，有额外传输成本。
- `bytes` 为 GLB 文件逐字节相同；`arrays` 为文件不同但节点、变换、顶点、面、法线和颜色数组一致。缺少网格、数组变化或运行错误均不推荐。快速打包并行编码 JPEG 并降低 ZIP 压缩级别，逐项解压对比内容。仅用于实验，不在产品中替换原实现。
- 回归见 `tests/engine/test_postbench.py`，覆盖混合核心与受限亲和性、同名双 DXGI 对单 CUDA、分块滤波接缝、解压内容和几何变化。Windows 实机仍需核对菜单外的独立启动、日志、核心数、设备匹配与完整结果。

### PostBench 2 追加 CPU 抽样

- R7 小包解压到 EXE 同级，双击 `PostBench2.cmd`。完整包仍使用 Start。默认先用原后端完成分割并测几何，再用 CPU 测两个网络。如果只想补测 CPU，运行名字包含 CPU-only 的入口。无可用 DXGI 适配器时自动走 CPU 抽样。不要发送病例，仅返回当次 PostBench2 日志。
- 几何组同时覆盖用户提出的分档及保留一核的候选，上限按物理核心数和内存裁剪。相同组合合并，超过 8 核的 Windows 主机保留高并发对照。未修改桌面默认值。
- 拦截滑窗融合前的预处理数据，在图块序列中点取预热块，在 25% 和 75% 位置各取一块计时。每个进程测同一对输入以核对结果，图块不落盘。用同一份输入对比 ORT CPU 的当前线程基线、全物理核心、最高性能等级和多进程分组。Windows 进程组的核心掩码不相交。Mac 不设亲和性，单独打包同一份 FP32 ONNX 导出，仅供 CPU 对比。
- `cpu_result` 的 mode 为进程数 × 每进程算子线程数，`_P` 表示最高性能等级。吞吐量含有限值检查和 argmax，不含预热、融合、预处理或保存。按每个进程相对于基线的体素分类一致率取最小值，低于 99.9% 不排名。该值不等价于整例结果一致。吞吐量外推仅用于初筛，两个测试块也可能无法代表全体图块。
- 每网络预算 180 秒，超时结束本组工作进程。并发上限估算取单进程峰值的 1.4 倍与 4 GiB 中较大者，额外预留 4 GiB。Windows 用可用内存与提交余量的较小值，Mac 按总内存的 75% 设置预算。各进程工作集峰值之和可能重复计算共享页。只按短样本排序，待确认候选再做整例长测。
- 回归测试覆盖掩码互斥、进程上限、抽样时不启动网络、恢复原始滑窗融合及不一致的输出不得进入排名。初版统计因缺失 NumPy 名称导致 NameError，已改为直接调用数组的 min 方法。

### 下次移植记录模板

| 项目 | 填写内容 |
| --- | --- |
| Mac 基线 | 版本、构建号、提交、源码差异、两套权重与配置校验值 |
| Windows 产物 | 修订号、完整包 SHA-256、支持的补丁起点、依赖变化 |
| 对照结果 | 同标签树形与分段、跨端模型回读、界面差异 |
| CPU / NVIDIA / AMD | 逐台填写系统、驱动、设备号、自检、桌面两套推理、是否回退，未验证项明确标记 |
| 问题与防复发 | 复现条件、日志证据、已证实的原因、处理办法、回归测试、遗留问题 |
