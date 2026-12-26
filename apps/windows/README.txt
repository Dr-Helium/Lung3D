Lung3D 0.5.1 · Windows x64 测试版（R7）

请完整解压到较短的本地目录（例如 D:\Lung3D），再打开 Lung3D.exe。
请保留所有子目录和 DLL。需要 Microsoft Edge WebView2 Runtime 和 Microsoft Visual C++ x64 运行库。
https://developer.microsoft.com/microsoft-edge/webview2/
https://aka.ms/vs/17/release/vc_redist.x64.exe

在「计算设备」菜单选择 CPU 或支持 DirectX 12 的显卡。首次优先专用显存最大的硬件适配器，重建成功后记住实际使用的设备。
NVIDIA 与 AMD 默认通过 DirectML 计算。部分算子可能使用 CPU，初始化或运行失败会尝试回退到 CPU。
显卡初始化或单个图块超过 90 秒会改用 CPU，CPU 超时为每步 300 秒。
进度文字显示当前推理后端。若发生闪退或显存不足，请重启后改用 CPU。
使用说明 https://github.com/Dr-Helium/Lung3D

R7 增加分阶段耗时、显卡标识和可选的 NVIDIA CUDA 12 测试后端（FP32）。
如使用独立 CUDA 扩展，退出应用，把扩展 ZIP 解压到与完整包相同的父目录，合并 Lung3D 文件夹。
确认 Lung3D.exe 旁有 cuda、python、engine、weights 四个文件夹。需兼容 CUDA 12 的 NVIDIA 驱动。
重启后手动选「CUDA · DXGI 编号 · 显卡名称」。相同 DXGI 编号对应同一适配器的不同后端。
同名但不同编号的设备可能是不同适配器，日志里的 luid 可用来区分。CUDA 失败会尝试对应 DirectML，再回退 CPU。
用同一套 CT 分别重建，每次重新导入，结束后从帮助菜单导出日志。搜索 L3D timing total 查看重建总毫秒数，不含选片、读取和界面显示。
infer 包含图块传输和融合，init 包含 Windows 子进程启动。task=117 是血管气道，291 是肺叶。fallback=1 表示发生回退。
如需移除 CUDA，退出程序后移走 cuda 文件夹即可。

R6 默认以普通窗口居中打开，可手动最大化。
R5 修复平滑树形生成失败。请重新导入原始 CT，重建后确认窗口标题显示「平滑树形」。请另存新包，保留原有标记。

故障反馈
出现卡顿时，保留现场约 30 秒，点「帮助 → 导出本次诊断日志…」，把 .log 文件发给开发者。
若应用无响应或闪退，在文件资源管理器地址栏输入 %LOCALAPPDATA%\Lung3D\Logs，按修改时间找故障时的文件。
每次启动单独记录，默认保留最近 10 次，每个文件约 2 MB 后从头记录。日志只保存在本机。
日志包含时间、系统和显卡、计算阶段、资源用量与错误分类。发送前请检查内容，无需发送 CT 或病例文件。

可选自检。在本目录打开命令提示符，运行下列命令。第二行的 0 换成菜单中 DirectML 后面的编号。
python\python.exe -X utf8 -Bu check.py
python\python.exe -X utf8 -Bu check.py 0
python\python.exe -X utf8 -Bu check.py cuda:0
自检只用随机图块，打印两套模型的执行结果。显卡测试核对执行事件和 CPU 分类一致率。
可选跑分。命令行 cuda:0 中的 0 是 CUDA 序号，与界面 DXGI 编号可能不同，可查看桌面日志中 cuda_ready 对应的序号。
python\python.exe -X utf8 -Bu benchmark.py "D:\scan.zip" 0 > directml.txt
python\python.exe -X utf8 -Bu benchmark.py "D:\scan.zip" cuda:0 > cuda.txt
也可将设备参数改成 cpu。每次自动选第一组 CT，跑四轮，首轮单列，后三轮取中位数。若后端回退则不计成绩。
如能找到 nvidia-smi，记录各卡约每秒采样的整卡显存峰值（包含其他程序）。digest 只用于本地核对分割和网格是否逐字节相同。
首次使用请用可信、已脱敏的本地数据核对导入、重建、保存与回读。请保留原始影像。
本包未签名，尚未完成 Windows 硬件验收。仅供非商业研究，未经临床验证。
