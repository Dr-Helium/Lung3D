using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.RegularExpressions;

// The log never receives raw requests, responses, stderr or exception messages.
internal sealed class Diagnostics : IDisposable
{
    readonly object gate = new();
    readonly System.Threading.Timer timer;
    readonly Stopwatch clock = Stopwatch.StartNew();
    readonly string path;
    readonly string header;
    int engine;
    readonly HashSet<int> inference = new();
    long lastProgress;
    bool disposed;
    public string Folder { get; }

    public Diagnostics(string profile, string version)
    {
        Folder = Path.Combine(profile, "Logs");
        path = Path.Combine(Folder, $"Lung3D-{DateTime.Now:yyyyMMdd-HHmmss-fff}-{Environment.ProcessId}.log");
        header = $"Lung3D {version} OS={Environment.OSVersion.Version} arch={RuntimeInformation.ProcessArchitecture} threads={Environment.ProcessorCount}";
        Write(header);
        try
        {
            foreach (var old in Directory.GetFiles(Folder, "Lung3D-*.log").OrderDescending().Skip(10))
                File.Delete(old);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        timer = new(_ => Sample(), null, 5000, 5000);
    }

    public void Write(string message)
    {
        lock (gate)
        {
            if (disposed) return;
            try
            {
                Directory.CreateDirectory(Folder);
                var file = new FileInfo(path);
                if (file.Exists && file.Length > 2 * 1024 * 1024)
                    File.WriteAllText(path, header + " (continued)\n");
                File.AppendAllText(path, $"{DateTimeOffset.Now:O} +{clock.ElapsedMilliseconds}ms {message}\n");
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        }
    }

    public void Export(string destination)
    {
        lock (gate)
        {
            Sample();
            if (!File.Exists(path)) throw new IOException("无法读取本次日志，请检查本地目录权限及剩余空间。");
            File.Copy(path, destination, true);
        }
    }

    public void Watch(int pid)
    {
        lock (gate)
        {
            engine = pid;
            inference.Clear();
            lastProgress = clock.ElapsedMilliseconds;
            Write($"engine={pid}");
            Sample();
        }
    }

    // No free-form Python text, including paths in tracebacks.
    static readonly Regex Failure = new(
        @"\AL3D error (MemoryError|TimeoutError|ImportError|ModuleNotFoundError|FileNotFoundError|PermissionError|OSError|ValueError|RuntimeError|EOFError|BrokenPipeError|Fail|InvalidArgument|InvalidGraph|NoSuchFile|NotImplemented|RuntimeException|EPFail|Other) " +
        @"(unknown|oom|commit|dll|device_removed|device_hung|scores) " +
        @"(engine|dicom_io|dicom_source|archive_io|inference(?:\.(?:cpu|isolated|onnx_backend|sliding_window))?|parallel|scheduling|geometry|tubes|regions|lesions|other) [0-9]{1,6} -?[0-9]{1,12}\z");
    static readonly Regex Metric = new(
        @"\AL3D (startup|pipe_ready|scipy_start|scipy_ready|config|config_unavailable|prepared|grid|volume|memory|worker|terminate|exit|timeout|fallback|cpu_plan|geometry_workers|session|runtime|ready|first|inferred|restore|network|finish)(?: -?\d{1,12}){0,8}\z",
        RegexOptions.CultureInvariant);
    static readonly Regex Timing = new(
        @"\AL3D timing (scan|read|prepare|preprocess|init|infer|restore|parallel|surface|tree|regions|lobar|package|total|cached) task=(0|117|291) ms=[0-9]{1,12} backend=(none|cpu|directml) fallback=[01]\z");
    public void Stderr(int pid, string? line)
    {
        if (line == null || line.Length > 180 || (!Timing.IsMatch(line) && !Metric.IsMatch(line) && !Failure.IsMatch(line))) return;
        lock (gate)
        {
            if (pid != engine) return;
            string hint = line.Split(' ')[1] switch {
                "startup" => "python_major_minor_patch numpy_major_minor",
                "volume" => "CT_MB",
                "memory" => "input_MB blend_MB patch_MB",
                "session" => "ORT_major_minor_patch DML_available",
                "cpu_plan" => "processes threads_per_process",
                "geometry_workers" => "processes",
                "ready" => "adapter (-1=CPU)",
                "timeout" => "limit_s first_patch",
                "error" => "type reason module line winerror",
                "fallback" => "from_adapter_to_CPU",
                "worker" => "inference_pid",
                _ => ""
            };
            Write($"{line} {hint}");
            if (line.StartsWith("L3D worker ") && int.TryParse(line[11..], out var child))
            {
                // Each worker announces its PID. Zero marks session teardown.
                if (child == 0) inference.Clear();
                else if (child > 0 && inference.Count < 8) inference.Add(child);
                Sample();
            }
        }
    }

    public void Response(string line)
    {
        if (line.StartsWith("{\"percent\":") && line.Length < 512)
        {
            using var doc = JsonDocument.Parse(line);
            var root = doc.RootElement;
            var stage = root.GetProperty("stage").GetString() ?? "";
            // Only generated stage names and numeric counters, never metadata.
            string[] phases = ["检索 CT 序列", "读取轴位影像", "载入肺叶分割网络", "载入气道与血管分割网络",
                "初始化影像处理组件", "读取分割配置", "CT 预处理", "分配图块内存", "分割肺叶", "分割血管与气道", "CPU", "DirectML", "生成肺叶与分支",
                "生成三维表面", "提取中心线", "拟合平滑分支", "生成肺叶及估算肺段", "追踪肺叶分支", "压缩轴位影像"];
            var phase = phases.FirstOrDefault(s => stage.StartsWith(s, StringComparison.Ordinal)) ?? "progress";
            if (stage.Contains("高斯滤波")) phase += " filter";
            if (stage.Contains("重采样")) phase += " resample";
            if (stage.Contains("初始化")) phase += " init";
            if (stage.Contains("首个图块")) phase += " first";
            var count = Regex.Match(stage, @" · (\d{1,6}/\d{1,6})\z").Groups[1].Value;
            lock (gate)
            {
                long now = clock.ElapsedMilliseconds;
                Write($"stage={phase} {root.GetProperty("percent").GetInt32()}% {count} delta_ms={now-lastProgress}");
                lastProgress = now;
            }
        }
        else if (line.StartsWith("{\"buildError\":")) Write("build failed");
        else if (line.StartsWith("{\"error\":")) Write("engine error");
        else if (line.StartsWith("{\"model\":")) Write("model received");
        else if (line.StartsWith("{\"saved\":")) Write("saved");
    }

    [StructLayout(LayoutKind.Sequential)]
    struct Memory
    {
        public uint Size, Load;
        public ulong Total, Free, CommitLimit, CommitFree, Virtual, AvailableVirtual, Extended;
    }
    [DllImport("kernel32.dll")]
    static extern bool GlobalMemoryStatusEx(ref Memory state);

    static string Stats(int pid)
    {
        if (pid == 0) return "none";
        try
        {
            using var process = Process.GetProcessById(pid);
            return $"{pid}:cpu_ms={(long)process.TotalProcessorTime.TotalMilliseconds},rss_MB={process.WorkingSet64 >> 20},private_MB={process.PrivateMemorySize64 >> 20}";
        }
        catch (Exception e) when (e is ArgumentException or InvalidOperationException or System.ComponentModel.Win32Exception)
        { return $"{pid}:unavailable"; }
    }

    void Sample()
    {
        lock (gate)
        {
            if (disposed || engine == 0) return;
            var memory = new Memory { Size = (uint)Marshal.SizeOf<Memory>() };
            string ram = OperatingSystem.IsWindows() && GlobalMemoryStatusEx(ref memory)
                ? $"RAM_MB={memory.Free >> 20}/{memory.Total >> 20} commit_free_MB={memory.CommitFree >> 20}" : "";
            var sessions = inference.Count == 0 ? "none" : string.Join(" ", inference.Select(Stats));
            Write($"sample since_progress_ms={clock.ElapsedMilliseconds-lastProgress} {ram} engine={Stats(engine)} inference={sessions}");
        }
    }

    public void Dispose()
    {
        timer.Dispose();
        lock (gate)
        {
            Write("closed");
            disposed = true;
        }
    }
}
