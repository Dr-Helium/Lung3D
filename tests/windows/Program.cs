using System.Text.Json;

var gpus = Adapters.Unique([
    new(0, "4090", 24, 11, 0x10DE, 1), new(1, "4090", 24, 11, 0x10DE, 1),
    new(2, "4090", 24, 12, 0x10DE, 1), new(3, "unknown", 0, 0, 0, 0)]);
if (!gpus.Select(g => g.Id).SequenceEqual(new uint[]{0, 2, 3})) throw new Exception("GPU identity");

if (!Adapters.Menu(gpus).Select(x => x.extra).SequenceEqual(new[]{false, true, false}))
    throw new Exception("Same-model adapter menu");

var dir = Directory.CreateTempSubdirectory("lung-log-");
try
{
    using var log = new Diagnostics(dir.FullName, "test");
    var pid = Environment.ProcessId;
    const string secret = @"C:\Users\张某\private-123.dcm";
    log.Watch(pid);
    log.Stderr(pid, "L3D network 291");
    log.Stderr(pid, "L3D timing infer task=117 ms=8123 backend=directml fallback=0");
    log.Stderr(pid, "L3D timing infer task=117 ms=8123 backend=directml fallback=0 " + secret);
    log.Stderr(pid, "L3D cpu_plan 8 3");
    log.Stderr(pid, $"L3D worker {pid}");
    log.Stderr(pid, "L3D worker 2000000000");
    log.Stderr(pid, "L3D timing parallel task=0 ms=15000 backend=none fallback=0");
    log.Stderr(pid, "L3D error RuntimeError oom inference.onnx_backend 43 0");
    log.Stderr(pid, "L3D fallback 1");
    log.Stderr(pid + 1, "L3D network 117");
    log.Stderr(pid, "Traceback " + secret);
    log.Stderr(pid, "L3D error RuntimeError " + secret);
    log.Response(JsonSerializer.Serialize(new { meta = secret, model = secret }));
    log.Response(JsonSerializer.Serialize(new { error = secret }));
    log.Response(JsonSerializer.Serialize(new { percent = 65, stage = "分割肺叶 · CPU · 2/18" }));
    log.Response(JsonSerializer.Serialize(new { percent = 66, stage = "CPU " + secret }));
    Thread.Sleep(5500);
    var file = Path.Combine(dir.FullName, "export.log");
    log.Export(file);
    var text = File.ReadAllText(file);
    if (text.Contains("private-123") || text.Contains("张某") || text.Contains("network 117") ||
        !text.Contains("分割肺叶 65% 2/18") || !text.Contains("RuntimeError oom") ||
        !text.Contains("ms=8123 backend=directml") || !text.Contains("cpu_plan 8 3") || !text.Contains("fallback 1") || !text.Contains($"inference={pid}:cpu_ms") ||
        !text.Contains("2000000000:unavailable") || !text.Contains("parallel task=0 ms=15000") ||
        text.Split("sample ").Length < 5)
        throw new Exception("Log filtering, heartbeat or export failed\n" + text);
    log.Watch(0);
    for (int i = 0; i < 11; ++i)
    {
        Thread.Sleep(5);
        using var extra = new Diagnostics(dir.FullName, "test");
    }
    if (Directory.GetFiles(log.Folder, "*.log").Length != 10) throw new Exception("retention failed");
    Console.WriteLine("Diagnostics export, filtering, heartbeat and retention passed");
}
finally { dir.Delete(true); }
