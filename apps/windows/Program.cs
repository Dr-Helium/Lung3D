using System.Diagnostics;
using System.Text;
using System.Text.Json.Nodes;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class Desktop : Form
{
    const string Project = "https://github.com/Dr-Helium/Lung3D";
    static readonly string Root = AppContext.BaseDirectory;
    static readonly string Page = new Uri(Path.Combine(Root, "index.html")).AbsoluteUri;
    static readonly string Profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Lung3D");
    static readonly string Preference = Path.Combine(Profile, "device.txt");
    readonly WebView2 web = new() { Dock = DockStyle.Fill, AllowExternalDrop = false };
    readonly ToolStripMenuItem devices = new("计算设备");
    readonly Diagnostics log = new(Profile, Application.ProductVersion.Split('+')[0]);
    Process? worker;
    string device = "cpu", stem = "Lung3D";
    bool dirty, saving, quitting;

    [STAThread]
    static void Main()
    {
        ApplicationConfiguration.Initialize();
        Application.Run(new Desktop());
    }

    Desktop()
    {
        Text = "Lung3D";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.Manual;
        var area = Screen.FromPoint(Cursor.Position).WorkingArea;
        int width = Math.Min(LogicalToDeviceUnits(1440), area.Width * 9 / 10);
        int height = Math.Min(LogicalToDeviceUnits(900), area.Height * 9 / 10);
        MinimumSize = new(Math.Min(980, width), Math.Min(660, height));
        Bounds = new Rectangle(area.Left + (area.Width - width) / 2,
                               area.Top + (area.Height - height) / 2, width, height);
        var menu = new MenuStrip();
        menu.Items.Add(devices);
        var help = new ToolStripMenuItem("帮助");
        help.DropDownItems.Add("导出本次诊断日志…", null, (_, _) => ExportLog());
        help.DropDownItems.Add("打开日志文件夹", null, (_, _) => {
            try { Browse(log.Folder); }
            catch (Exception ex) { MessageBox.Show(this, ex.Message, "无法打开日志文件夹"); }
        });
        help.DropDownItems.Add(new ToolStripSeparator());
        help.DropDownItems.Add("使用说明", null, (_, _) => Browse(Project));
        help.DropDownItems.Add("检查更新…", null, (_, _) => Browse(Project + "/releases/latest"));
        help.DropDownItems.Add("关于 Lung3D", null, (_, _) => MessageBox.Show(this,
            $"Lung3D {Application.ProductVersion.Split('+')[0]} · Windows x64 R7\n仅供非商业研究，未经临床验证。", "关于 Lung3D"));
        menu.Items.Add(help);
        Controls.Add(web);
        Controls.Add(menu);
        MainMenuStrip = menu;
        Shown += Initialize;
        FormClosed += (_, _) => { StopWorker(); log.Dispose(); };
    }

    void ExportLog()
    {
        using var dialog = new SaveFileDialog {
            Title = "导出本次诊断日志（仅保存到本地）",
            Filter = "诊断日志|*.log", FileName = $"Lung3D-{DateTime.Now:yyyyMMdd-HHmmss}.log"
        };
        if (dialog.ShowDialog(this) != DialogResult.OK) return;
        try { log.Export(dialog.FileName); }
        catch (Exception ex) { MessageBox.Show(this, ex.Message, "导出失败"); }
    }

    void Browse(string url) => Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });

    void RememberDevice(string id)
    {
        foreach (ToolStripMenuItem item in devices.DropDownItems)
        {
            if (item.Tag as string != id) continue;
            devices.Enabled = true;
            item.PerformClick();
            try { File.WriteAllText(Preference, item.Text); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            return;
        }
    }

    void AddDevice(string id, string name, string preferred)
    {
        var item = new ToolStripMenuItem(name) { Tag = id };
        void SelectDevice()
        {
            foreach (ToolStripMenuItem other in devices.DropDownItems) other.Checked = other == item;
            device = id;
            log.Write($"selected={id}");
            devices.Text = "计算设备 · " + name;
        }
        item.Click += (_, _) => SelectDevice();
        devices.DropDownItems.Add(item);
        if (devices.DropDownItems.Count == 1 || name == preferred) SelectDevice();
    }

    async void Initialize(object? sender, EventArgs args)
    {
        try
        {
            Directory.CreateDirectory(Profile);
            string preferred = "";
            try { if (File.Exists(Preference)) preferred = File.ReadAllText(Preference); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            var adapters = Adapters.Available();
            foreach (var gpu in adapters)
                log.Write($"adapter={gpu.Id} name={gpu.Name.ReplaceLineEndings(" ")} vram_MB={gpu.Bytes >> 20} luid={gpu.Luid:X16} pci={gpu.Vendor:X4}:{gpu.Device:X4}");
            var cuda = File.Exists(Path.Combine(Root, "cuda", "onnxruntime", "capi", "onnxruntime_providers_cuda.dll"));
            log.Write($"cuda_package={cuda}");
            foreach (var gpu in Adapters.Unique(adapters))
            {
                string dml = $"DirectML {gpu.Id} · {gpu.Name}";
                string suffix = $" · {gpu.Bytes >> 20} MiB";
                AddDevice(gpu.Id.ToString(), dml + suffix, preferred == dml ? dml + suffix : preferred);
                if (cuda && gpu.Vendor == 0x10DE && gpu.Luid != 0)
                    AddDevice($"cuda:{gpu.Id}:{gpu.Luid:X16}", $"CUDA · DXGI {gpu.Id} · {gpu.Name}" + suffix, preferred);
            }
            AddDevice("cpu", "CPU", preferred);
            var environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(Profile, "WebView2"));
            await web.EnsureCoreWebView2Async(environment);
            var core = web.CoreWebView2;
            log.Write($"WebView2={environment.BrowserVersionString}");
            core.ProcessFailed += (_, e) => log.Write($"WebView2 failure={e.ProcessFailedKind}");
            core.Settings.AreBrowserAcceleratorKeysEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.AreDevToolsEnabled = false;
            core.NavigationStarting += (_, e) => e.Cancel = e.Uri != Page;
            core.NewWindowRequested += (_, e) => {
                e.Handled = true;
                if (e.Uri == Project) Browse(Project);
            };
            core.WebMessageReceived += (_, e) => {
                if (e.Source != Page) return;
                try { Dispatch(JsonNode.Parse(e.WebMessageAsJson)!.AsObject()); }
                catch (Exception ex) {
                    saving = quitting = false;
                    log.Write($"dispatch error={ex.GetType().Name} hr={ex.HResult:X8}");
                    MessageBox.Show(this, ex.Message, "操作失败");
                    if (worker == null || worker.HasExited) Post(new { dead = true });
                }
            };
            core.NavigationCompleted += (_, e) => {
                var argv = Environment.GetCommandLineArgs();
                if (e.IsSuccess && argv.Length == 2 && File.Exists(argv[1]) &&
                    argv[1].EndsWith(".lung3d", StringComparison.OrdinalIgnoreCase))
                    Open(Path.GetFullPath(argv[1]));
            };
            core.Navigate(Page);
        }
        catch (Exception ex)
        {
            log.Write($"startup error={ex.GetType().Name} hr={ex.HResult:X8}");
            MessageBox.Show(this, "请检查 Microsoft Edge WebView2 运行时。\n" + ex.Message, "启动失败");
            Close();
        }
    }

    void Post(object data) => web.CoreWebView2.PostWebMessageAsJson(System.Text.Json.JsonSerializer.Serialize(data));

    void StopWorker()
    {
        Text = "Lung3D";
        var old = worker;
        worker = null;
        devices.Enabled = true;
        if (old == null) return;
        log.Watch(0);
        try {
            if (old.HasExited) log.Write($"engine exit={old.ExitCode:X8}");
            else { log.Write("stop engine"); old.Kill(true); }
        }
        catch (InvalidOperationException) { }
        finally { old.Dispose(); }
    }

    async Task ReadWorker(Process process)
    {
        try
        {
            var output = process.StandardOutput;
            while (await output.ReadLineAsync() is string line && worker == process)
            {
                log.Response(line);
                if (line.StartsWith("{\"computeDevice\":"))
                {
                    var result = JsonNode.Parse(line)!;
                    RememberDevice(result["computeDevice"]!.GetValue<string>());
                    bool smooth = result["smooth"]!.GetValue<bool>();
                    bool lobar = result["lobar"]!.GetValue<bool>();
                    log.Write($"reconstruction smooth={smooth} lobar={lobar}");
                    Text = smooth ? "Lung3D · 平滑树形" : "Lung3D · 平滑树形生成失败，当前显示分割表面";
                    continue;
                }
                web.CoreWebView2.PostWebMessageAsJson(line);
                if (line.StartsWith("{\"model\":") || line.StartsWith("{\"buildError\":"))
                    devices.Enabled = true;
            }
        }
        catch (Exception) when (worker != process) { }
        catch (Exception ex) { log.Write($"receive error={ex.GetType().Name} hr={ex.HResult:X8}"); }
        finally
        {
            if (worker == process) { StopWorker(); Post(new { dead = true }); }
        }
    }

    void Open(string path)
    {
        if (dirty && MessageBox.Show(this, "打开新文件将丢弃未保存的更改。继续吗？", "Lung3D",
            MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
        StopWorker();
        stem = Directory.Exists(path) ? new DirectoryInfo(path).Name : Path.GetFileNameWithoutExtension(path);
        if (string.IsNullOrWhiteSpace(stem)) stem = "Lung3D";
        var start = new ProcessStartInfo(Path.Combine(Root, "python", "python.exe")) {
            UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = Root,
            RedirectStandardError = true, RedirectStandardInput = true, RedirectStandardOutput = true,
            StandardInputEncoding = new UTF8Encoding(false), StandardOutputEncoding = Encoding.UTF8
        };
        start.ArgumentList.Add("-X");
        start.ArgumentList.Add("utf8");
        start.ArgumentList.Add("-Bu");
        start.ArgumentList.Add(Path.Combine(Root, "engine", "engine.py"));
        start.Environment["LUNG_RUNTIME"] = Root;
        start.Environment["LUNG_PIPE"] = "1";
        worker = Process.Start(start)!;
        int pid = worker.Id;
        log.Watch(pid);
        worker.ErrorDataReceived += (_, e) => log.Stderr(pid, e.Data);
        worker.BeginErrorReadLine();
        Post(new { @event = "opening" });
        _ = ReadWorker(worker);
        Send(new JsonObject { ["op"] = "open", ["path"] = path });
    }

    void Send(JsonObject message)
    {
        if (worker == null) { Post(new { dead = true }); return; }
        var op = message["op"]?.GetValue<string>();
        if (op is "open" or "select" or "build" or "save" or "segment")
            log.Write($"request={op} selected={device}");
        worker.StandardInput.WriteLine(message.ToJsonString());
    }

    void Pick(string? kind)
    {
        if (kind != "model")
        {
            var directory = new TaskDialogCommandLinkButton("选择 DICOM 文件夹");
            var archive = new TaskDialogCommandLinkButton(kind == null ? "选择压缩包或模型包" : "选择 DICOM 压缩包");
            var choice = TaskDialog.ShowDialog(this, new TaskDialogPage {
                Caption = "Lung3D", Heading = "打开本地文件", AllowCancel = true,
                Buttons = { archive, directory, TaskDialogButton.Cancel }
            });
            if (choice == TaskDialogButton.Cancel) return;
            if (choice == directory)
            {
                using var folder = new FolderBrowserDialog { ShowNewFolderButton = false };
                if (folder.ShowDialog(this) == DialogResult.OK) Open(folder.SelectedPath);
                return;
            }
        }
        using var file = new OpenFileDialog { Filter = kind switch {
            "model" => "重建模型|*.lung3d", "dicom" => "DICOM 压缩包|*.zip;*.rar;*.7z",
            _ => "影像或模型|*.zip;*.rar;*.7z;*.lung3d"
        }};
        if (file.ShowDialog(this) == DialogResult.OK) Open(file.FileName);
    }

    void Dispatch(JsonObject msg)
    {
        switch (msg["op"]?.GetValue<string>())
        {
            case "modelState": dirty = msg["dirty"]!.GetValue<bool>(); return;
            case "saveFinished":
                bool close = quitting && msg["ok"]!.GetValue<bool>() && !dirty;
                saving = quitting = false;
                if (close) BeginInvoke(Close);
                return;
            case "reset": log.Write("reset"); saving = quitting = false; StopWorker(); return;
            case "open": Pick(msg["kind"]?.GetValue<string>()); return;
            case "snapshot":
                using (var png = new SaveFileDialog { Filter = "PNG|*.png", FileName = $"{stem}_{DateTime.Now:yyyyMMdd_HHmmss_fff}.png" })
                {
                    if (png.ShowDialog(this) != DialogResult.OK) return;
                    File.WriteAllBytes(png.FileName, Convert.FromBase64String(msg["png"]!.GetValue<string>()));
                    Post(new { snapshotSaved = true });
                }
                return;
            case "save":
                using (var file = new SaveFileDialog { Filter = "重建模型|*.lung3d", FileName = stem + ".lung3d" })
                {
                    if (file.ShowDialog(this) != DialogResult.OK) { quitting = false; return; }
                    msg["path"] = file.FileName;
                    saving = true;
                    Post(new { @event = "saving" });
                }
                break;
            case "build": devices.Enabled = false; msg["device"] = device; break;
            case "select": case "slice": case "segment": break;
            default: return;
        }
        Send(msg);
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        base.OnFormClosing(e);
        if (saving || quitting) { quitting = e.Cancel = true; return; }
        if (!dirty) return;
        var answer = MessageBox.Show(this, $"退出前保存「{stem}」吗？", "Lung3D", MessageBoxButtons.YesNoCancel);
        e.Cancel = answer != DialogResult.No;
        if (answer == DialogResult.Yes) { quitting = true; Post(new { requestSave = true }); }
    }
}
