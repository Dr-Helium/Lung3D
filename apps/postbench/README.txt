Lung3D PostBench 2 · 离线性能实验
请将整个压缩包解压到有写入权限的本地短路径。Windows 双击 Start.cmd，Mac 双击 Start.command。
选一份可信的本地 CT 压缩包，程序自动选择有效层数最多的序列。两台机器请用相同数据并接通电源。
默认入口自动运行完整几何对照和 CPU 抽样测试，运行一次即可。CPU-only 仅供单独复测，不需要再点。
测试期间请关闭其他大型程序，留出数分钟，避免休眠。看到 complete 后只需回传同目录的 PostBench2-*.log。
若中途退出，保留已有日志。请勿发送影像、控制台截图或完整目录。程序不上传数据，不输出病例或模型。
Windows 需安装 Visual C++ x64 运行库和显卡驱动，无需另外安装 CUDA、Python、WebView2 或 Lung3D。
Mac 适用于 Apple Silicon。可在终端运行 ./Start.command "/path/to/scan.zip"。两端均可用命令行传入 CT 文件夹。
选取的序列只分割一次。分别比较原版与多组并行方案，检查 CT 像素、四份 GLB 和打包内容。
Windows 只在本次进程树中限制每个物理核使用一个逻辑处理器。最高性能等级单独测试，不修改系统设置。
日志以毫秒计。geometry_ms 不含进程启动，with_startup_ms 加入共享内存复制和进程池启动，不含关闭与结果核对。
valid=True 代表四份网格字节一致或检查的几何数组一致。单次排名用于筛选方案，不表示临床精度或稳定的提速比例。
CPU 抽样测试使用两套 FP32 ONNX 模型。Mac 完整分割仍使用 MPS，CPU 抽样结果不代表 Mac 桌面 PyTorch CPU 回退速度。
每进程预热一块，测两块，所有方案复用相同输入。cpu_result 的 mode 为进程数 x 每进程线程数，_P 为最高性能等级核心。
patches_s 含有限值检查和分类，不含模型加载、预热、滑窗融合、重建和保存。estimated_grid_s 是吞吐量外推，不是实测总时间。
agreement 是与基线的最小逐体素分类一致率。sum_peak_mib 是各工作进程峰值工作集之和，不代表同一时刻的总占用。
每套 CPU 网络有 180 秒试验预算，内存不足跳过较大组合。完整几何和 GPU 阶段另计。日志中 skipped 或 failed 的组合不参与排名。
本工具仅供非商业开发测试。未签名。请勿用于诊疗。
