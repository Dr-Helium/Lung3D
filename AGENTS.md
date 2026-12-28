# Lung3D 目录规范

本文件适用于整个仓库。先读 [README.md](README.md) 了解使用流程、构建前提和模型包约定。当前可运行 Apple Silicon macOS 桌面版和静态 Web 查看器。在线子项目 Lung3DShare 使用 Vercel 和私有七牛 Kodo 或 R2，部署前需完成存储验收。Windows x64 使用 WinForms 和 WebView2，交叉构建后需在 Windows 实机验收。

Mac 构建沿用 PyTorch MPS、原始 FP32 权重及 CPU 回退。历史方案报告归档在 `docs/experiments/`。构建和测试不依赖本地实验目录。

日常以 Mac 版为开发基线，待大版本功能稳定后再集中移植 Windows。涉及 Windows 移植、打包或排障时先读 [Windows 移植复盘与验收清单](docs/windows-porting.md)，复用现有宿主、管道、超时回退及诊断机制。新增故障及回归测试同步记入该文档。

## 现有代码放在哪里

| 路径 | 职责与入口 |
| --- | --- |
| `apps/postbench/` | Mac 与 Windows 独立后处理实验。build.py 打包，runner.py 计时与验证，cpubench.py 隔离 CPU 图块试算，kernels.py 实验算法，hardware.py 枚举核心和设备。只在测试工具内加载。 |
| `apps/windows/` | Windows 宿主 Program.cs，关于窗口 About.cs，DXGI 枚举 Adapters.cs，构建 build.py，模型转换 export.py，随包自检 check.py、跑分 benchmark.py，诊断日志 Diagnostics.cs，重建期间的管道读取见 engine/lung3d/windows_input.py，测试见 tests/windows/ 和 tests/engine/test_windows_input.py。 |
| `apps/macos/` | macOS 宿主。入口 `Sources/main.swift`，更新检查见 `Sources/Updates.swift` 和 `tests/macos/`，应用配置 `Resources/Info.plist`，打包入口 `build.sh`。 |
| `apps/Lung3DShare/` | 在线管理页和访客查看页。根页面由 entry.js 按地址加载 admin.js 或 view.js，共用 apps/web/browser.js 读取归档。 |
| `api/lung.mjs` | Vercel API 入口。服务端认证、目录、恢复和对象存储适配放在 deploy/Lung3DShare/，测试放在 tests/Lung3DShare/。可选 Turso 目录见 deploy/Lung3DShare/sqlite.mjs，生产构建时由 apps/Lung3DShare/build.mjs 初始化空表。 |
| `apps/web/` | 浏览器入口 `main.js`、响应式覆盖样式 `viewer.css`、单文件构建 `build.mjs`。产物为 `dist/web/index.html`。本机 R2 测速用 `npm run test:r2`，入口 probe.js、server.mjs，产物 dist/r2/index.html，模拟验证见 tests/viewer/r2.mjs。 |
| `packages/pacs-client/` | 独立 Python 库，入口 `src/pacs_client/client.py`，院内 RSVS 适配见 `hospital.py`，命令行 `pacs-client` 见 `cli.py`。测试用 `local/pacs-client/venv/bin/python -m unittest discover -s packages/pacs-client/tests -v`。站点配置留在 `local/pacs-client/`，禁止打包真实配置与病例。 |
| `packages/format/javascript/` | `archive.mjs` 提供 `openArchive(file)`，返回模型数据 `payload` 和按层读取 JPEG 的 `slice(z)`。`zip.mjs` 管目录索引、解压和 CRC 校验。 |
| `tests/format/` | 合成归档测试及与 Python zipfile 的逐文件比对。 |
| `packages/workbench/` | 共用工作区，桌面入口为 `src/desktop.js`。页面和样式在 `index.html`，交互、阅片、重建控制和浏览布局在 `src/ui.js`。 |
| `packages/bridge/src/desktop.mjs` | `connectDesktop` 负责 WKWebView 和 WebView2 的消息收发。 |
| `packages/viewer/src/` | `viewer.js` 负责 GLB 加载、三维场景、选点、图层、剖切、截线及截图。`anatomy.js` 管肺叶肺段，`lobe.mjs` 关联全肺与单叶管道网格，`depth.js` 管深度渲染，`lesion.js` 管结节表面。 |
| `engine/lung3d/` | `engine.py` 负责消息与任务调度。`parallel.py` 管理病例进程池及并行网格，`scheduling.py` 负责核心与内存预算。`dicom_source.py` 读取 ZIP、RAR、7Z 和文件夹，`dicom_io.py` 筛选序列并读取 CT，`archive_io.py` 读写模型包，`lesions.py` 处理结节，`geometry.py` 提取表面，`tubes.py` 处理管道树及单叶分支回溯，`regions.py` 处理肺叶肺段。 |
| `engine/lung3d/inference/` | `__init__.py` 处理重采样和归一化，`sliding_window.py` 沿 z 轴滚动融合，`pytorch.py` 处理 Mac 图块，`onnx_backend.py` 处理 Windows DirectML 与 CPU 图块，`isolated.py` 隔离推理进程并处理超时。纯 CPU 图块并行见 cpu.py，双端计时见 timing.py。后端需返回可写的独立 FP32 分数，融合时原地乘权重。 |
| `scripts/models/export.py` | 仅在构建时从可信训练文件导出推理配置及权重，逐张量验证。 |
| `scripts/macos/` | `requirements.txt` 固定构建依赖，`runtime.sh` 从 `local/.venv/` 和 `models/source/` 打包 Python 与权重。另含图标生成脚本。Swift 图标工具随脚本放置。 |
| `tests/viewer/` | 宿主消息单元测试及离线 Chrome 模型回放。 |
| `tests/engine/` | 引擎单元测试，文件名使用 `test_*.py`。 |
| `tests/integration/` | `smoke.py` 和 `verify.py` 依次运行真实推理及归档检查。统一入口为 `scripts/test.sh`。 |
| `local/samples/` | 本机示例、截图和病例。旧目录名为「本地示例」。 |
| `dist/macos/Lung3D.app` | 构建产物。修改源码后重新构建，避免直接编辑包内副本。 |

## 新功能的归属

- 根目录保留项目说明、Agent 规范、依赖清单、锁文件及仓库级配置。实现、脚本、测试和构建产物各归其位。
- Windows 入口放在 `apps/windows/`。Web 查看器面向已有模型，浏览路径应独立于 Python 推理和本地桌面接口。服务部署文件放在 `deploy/`。
- 三端共享的显示功能放在 `packages/viewer/`，两个桌面端共用的重建操作放在 `packages/workbench/`。从工作区提取可复用逻辑，避免按平台复制整套界面。
- 宿主 API 只在 `packages/bridge/` 使用。工作区通过 `post(op, args)` 发送请求。macOS 直接调用 `opening`、`saving`、`receive`。WebView2 约定用对象消息，`event` 为 `opening` 或 `saving` 时触发相应回调，其余响应交给 `receive`。
- 每套查看器控件创建一个 `createViewer` 实例。通过 `onPick` 返回体素坐标，通过 `onSnapshot` 返回 PNG 的 base64。切换病例调用 `clear()`，CT 图片解码完成后调用 `setSlice(index)`。查看器不直接访问桌面宿主。
- 桌面版由 Python 读写 .lung3d，Web 版由 JavaScript 只读。新增格式定义与实现放在 `packages/format/`，兼容性测试放在 `tests/format/`。保留旧版归档回读能力，注意缺少可选 GLB 的情况。
- 新推理后端放在 `engine/lung3d/inference/`。模型清单放在 `models/`，本地权重放在已忽略的 `models/source/`、`models/onnx/` 或 `models/coreml/`。
- 按需创建以上规划目录。扩展文档放在 `docs/`，共用静态资源放在 `assets/`。调整目录、入口或命令时同步更新本文件与 README。

## 修改后怎么验证

从仓库根目录执行。首次构建按 README 运行 `npm ci`，用 uv 创建 `local/.venv/` 并同步依赖，将 Dataset117 和 Dataset291 原始权重放入 `models/source/`。

1. `npm run build:macos` 调用 `bash apps/macos/build.sh`。esbuild 将工作区入口打包进 HTML。构建脚本将引擎的 .py 文件按目录复制到 `Contents/Resources/`。Mac 桌面版仅打包 PyTorch 推理，排除 ONNX 运行库、权重和专用推理模块，独立跑分另行构建。修改运行时依赖或模型后执行 `REBUILD_RUNTIME=1 npm run build:macos`。
2. `npm test` 先测试归档读取和两种宿主的模拟消息，再调用 `bash scripts/test.sh`，使用 App 内 Python 运行源码测试。测试通过不代表 App 已包含新增模块。
3. `npm run test:viewer -- local/samples/*.lung3d` 在本机 Chrome 离线回放已构建页面，使用真实 Python 子进程输出和模拟宿主。只传可信模型。
4. 改动推理或归档时，可用 `npm test -- /path/to/ct.zip` 做完整验证。用 `LUNG_REFERENCE="$PWD/local/reference.json"` 指定本地对照文件，首次生成，之后核对两份标签与三份网格。改动宿主或界面时，用构建后的 App 验证相关交互与旧包回读。

宿主通过标准输入输出与 Python 子进程逐行交换 JSON。保持标准输出仅用于协议事件，调试日志写入标准错误。前端事件入口为 `receive`，图像与 GLB 通过 base64 传递。

5. `npm run build:web` 构建独立页面。分别用 `npm run test:web -- local/samples/*.lung3d` 和 `npm run test:format -- local/samples/*.lung3d` 检查离线浏览与逐文件一致性。

6. `npm run build:share` 构建独立在线前端，`npm run test:share` 验证管理逻辑，`npm run test:share:browser -- local/samples/可信模型.lung3d` 在 Chrome 拦截网络回放。部署、凭据与恢复见 [Lung3DShare](docs/Lung3DShare.md)。

7. 在 Mac 执行 `npm run build:windows` 交叉构建到 `dist/windows/<版本>/`，详见 README。Windows 解压后按 apps/windows/README.txt 自检 CPU 及各显卡，并做桌面全流程验收。用 .NET 9 执行 `dotnet run --project tests/windows` 验证日志过滤、保存与导出。

8. 两端桌面构建完成后，运行 `local/.venv/bin/python apps/postbench/build.py` 生成 PostBench 2 两端独立包及 R7 用的小包。Mac CPU 试验使用 Windows 构建时导出的 ONNX 模型和 Mac 侧验证运行库。可只传 `windows` 或 `macos`。测试结果保存在解压目录，重新构建前先移走旧目录。合成测试见 tests/engine/test_postbench.py。

## 本地数据

`local/` 与 `dist/` 均不入 Git。病例、模型包、含影像的截图和运行环境留在本机。提交前检查 `git status --short`，测试夹具优先使用合成数据。不要把真实影像放入 Web 静态资源或构建包。
