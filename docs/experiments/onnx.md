# Lung3D 在 Apple Silicon 上的 ONNX 实测

> 历史实验记录。Mac 版继续使用 PyTorch MPS 和原始 FP32 权重。下文提及的实验代码、环境、模型及日志已清理。

2026-12-23 · Apple M4 Pro（12 核 CPU，24 GiB）· macOS 26.6.1 · Python 3.12 · PyTorch 2.16.0 · ONNX 1.24.0 · ONNX Runtime 1.32.0

建议 Mac 继续用 MPS。本机单例中，试装包省下约 442 MiB，分割时间增加约 8 分钟，进程峰值常驻内存也更高。

## 方法

同一个 512 × 512 × 280 的本地 CT。每条路径在新进程运行一次，依次完成 180 个 Dataset117 图块及 18 个 Dataset291 图块。模型使用原始 FP32 参数、固定图块形状、ONNX opset 17。两种运行时均设置 7 个算子内线程。计时包含模型初始化、预处理、图块推理、融合及还原，不含 DICOM 读取、生成网格与归档。RSS 取进程截至第二次分割结束的历史峰值，包括读片、第一次分割和中间比对，不代表 GPU 独占显存。单次测试没有置信区间。

| 路径 | 血管与气道 | 肺叶 | 合计 | 进程峰值 RSS |
|---|---:|---:|---:|---:|
| MPS | 82.197 s | 8.977 s | 91.174 s | 2.78 GiB |
| ORT CPU，原始导出 | 455.915 s | 41.201 s | 497.116 s | 5.27 GiB |
| ORT Core ML + CPU，调整归一化输入 | 532.408 s | 50.213 s | 582.621 s | 8.89 GiB |

原始图在 Core ML MLProgram 编译时拒绝五维 InstanceNormalization。reshape.py 将每个归一化层的两个空间轴合并，执行后复原。新图的两个模型均能编译。实际测速使用 MLProgram、ALL、静态形状，未单独确认 Core ML 内部的 GPU 和神经网络引擎分工。另用随机图块各跑一次算子分析，每个模型 121 个节点中 98 个分给 Core ML，剩余 23 个 Conv 都由 CPU 执行，分别占执行提供程序节点累计时长 78.3% 和 79.7%。这不代表直接使用原生 Core ML 的性能。

## 与已核验的 MPS 基准对照

- 调整后的 Core ML 混合路径，两个标签体均无差异，平滑树形、分割表面、肺叶肺段三个 GLB 全部逐字节一致。
- 原始 ONNX CPU 路径，两个标签体分别有 19 和 18 个体素不同，非背景类别最低 Dice 为 0.99997269。平滑树形逐字节一致，分割表面和肺叶肺段 GLB 有差异。仅评估本例与既有实现的一致性。
- 当前 App 和独立原型的 du -sk 分别为 1,534,000 和 1,081,588 KiB。权重目录分别为 242,360 和 242,200 KiB。原型移除了 PyTorch 等相关依赖，保留 VTK、DICOM 解码和当前工作区，加入 ORT 及所需依赖。未计转换工具、研究文件、系统缓存或签名。原型未做分发验证。

## 本机记录

study.py 负责导出、MPS 与 CPU 对照。原始 Core ML 失败记录在 coreml.log。prepare.sh 创建独立试装目录。ml4d.py 在试装环境执行混合推理，profile.py 记录算子分配，compare.py 生成模型包。耗时见 mps.log、cpu.log、ml4d.log，网格对照见 compare.log。脚本依赖当前工作区与本地病例，运行时从项目根目录启动。目录含影像及权重，不随应用分发。

[ONNX Runtime Core ML 执行提供程序配置说明](https://onnxruntime.ai/docs/execution-providers/CoreML-ExecutionProvider.html)
