Lung3D 0.5.1 · Windows x64 测试版（R6）

请完整解压到较短的本地目录（例如 D:\Lung3D），再打开 Lung3D.exe。
请保留所有子目录和 DLL。需要 Microsoft Edge WebView2 Runtime 和 Microsoft Visual C++ x64 运行库。
https://developer.microsoft.com/microsoft-edge/webview2/
https://aka.ms/vs/17/release/vc_redist.x64.exe

在「计算设备」菜单选择 CPU 或支持 DirectX 12 的显卡。首次优先专用显存最大的硬件适配器，重建成功后记住实际使用的设备。
NVIDIA 与 AMD 均通过 DirectML 计算。部分算子可能使用 CPU，初始化或运行失败会尝试回退到 CPU。
显卡初始化或单个图块超过 90 秒会改用 CPU，CPU 超时为每步 300 秒。
进度文字显示当前推理后端。若发生闪退或显存不足，请重启后改用 CPU。
使用说明 https://github.com/Dr-Helium/Lung3D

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
自检只用随机图块，打印两套模型的执行结果。显卡测试核对 DirectML 事件和 CPU 分类一致率。
首次使用请用可信、已脱敏的本地数据核对导入、重建、保存与回读。请保留原始影像。
本包未签名，尚未完成 Windows 硬件验收。仅供非商业研究，未经临床验证。
