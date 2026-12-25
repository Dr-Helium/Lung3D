# 从稳定的 Mac 版移植 Lung3D 到 Windows

**日常以 Mac 版为主。一个大版本功能稳定后，锁定 Mac 基线，再集中更新 Windows 版。** 复用现有 Windows 宿主及其管道、设备选择、回退和日志。本文记录 0.5.1 首次移植至 R6 的经验，后续版本以当次源码和实测为准。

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

完整解压到短路径，确认 WebView2 Runtime 和 Visual C++ x64 运行库可用。在 EXE 所在目录打开命令提示符。第二条按实际菜单编号逐卡执行。用同次启动日志中的 `adapter=` 和 `name=` 对照显卡型号，记录自检的 `DML kernel events` 与 `CPU agreement`。有 DirectML 事件说明显卡参与了计算，部分算子仍可能在 CPU 执行。

```bat
python\python.exe -X utf8 -Bu check.py
python\python.exe -X utf8 -Bu check.py 0
```

- [ ] 分别记录 CPU、NVIDIA、AMD 的系统、显卡、驱动和结果。各设备都要跑完两套模型。仅对 NVIDIA 和 AMD 的显卡自检，另要求两套模型的 DirectML 执行事件数均大于零，与 CPU 分类一致率均至少 99.9%。[自检](../apps/windows/check.py)绕过桌面管道，还要从 EXE 走完整流程。未测设备写「未测」。
- [ ] 桌面重建时，对照 `request=build selected=`，在 `network 117` 和 `network 291` 后分别找 `L3D ready <编号>` 与 `finish`。`ready -1` 表示 CPU，出现 `fallback` 要单列为回退。主程序日志能确认会话选择，逐算子的执行事件只在自检中采集。`device.txt` 保存菜单文字，如 `DirectML 1 · 显卡名称` 或 `CPU`。
- [ ] 冷启动、中文路径、文件夹及 ZIP/RAR/7Z 导入、多序列选择、重建中翻层与取消、设备记忆、日志导出。RAR/7Z 核对随包 x64 `archive.dll` 和宽字符路径。
- [ ] 同一可信 CT 从头重建，检查树形与肺段、结节编辑、PNG、退出保存提醒及跨端回读新旧模型。R6 默认普通窗口居中，1440 × 900 逻辑像素，宽高分别不超过工作区 90%，核对高 DPI、多屏和手动最大化。
- [ ] 核对 `package.json`、关于窗口、日志头、随包说明和下载名称。修订号另写在 `Program.cs`、`Diagnostics.cs` 和 `README.txt`。同一版本构建会覆盖同名 ZIP，先留存旧包和 SHA-256。
- [ ] 完整包在 `dist/windows/<版本>/`。大版本优先发完整包。构建脚本不生成补丁。若发累积补丁，用每个受支持旧版的干净副本分别覆盖，和新完整包逐文件比较相对路径、大小及 SHA-256，检查多余和缺失文件，再从每个覆盖后的目录运行 check.py，启动 EXE 完整重建并回读旧模型。旧文件需删除或运行时有变化时优先全新解压。排除病例、日志、密钥和训练检查点。

每次移植后补记 Mac 基线、Windows 修订、依赖变动、各设备结果、未解决问题和新增回归测试。0.5.1 已收到 R4 在 DirectML 0 完成重建的反馈，R5 做过同标签跨依赖对照，R6 已交叉编译和校验补丁。下一版仍需独立实机验收。

### 下次移植记录模板

| 项目 | 填写内容 |
| --- | --- |
| Mac 基线 | 版本、构建号、提交、源码差异、两套权重与配置校验值 |
| Windows 产物 | 修订号、完整包 SHA-256、支持的补丁起点、依赖变化 |
| 对照结果 | 同标签树形与分段、跨端模型回读、界面差异 |
| CPU / NVIDIA / AMD | 逐台填写系统、驱动、设备号、自检、桌面两套推理、是否回退，未验证项明确标记 |
| 问题与防复发 | 复现条件、日志证据、已证实的原因、处理办法、回归测试、遗留问题 |
