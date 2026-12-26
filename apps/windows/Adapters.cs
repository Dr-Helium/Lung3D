using System.Runtime.InteropServices;

// DirectML's device_id is the index returned by IDXGIFactory::EnumAdapters.
internal static class Adapters
{
    [DllImport("dxgi.dll")]
    static extern int CreateDXGIFactory(in Guid iid, out IntPtr factory);
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct Description
    {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string Name;
        public uint Vendor, Device, SubSystem, Revision;
        public ulong VideoMemory, SystemMemory, SharedMemory, Luid;
    }
    delegate int EnumAdapter(IntPtr factory, uint index, out IntPtr adapter);
    delegate int GetDesc(IntPtr adapter, out Description desc);
    static T Method<T>(IntPtr instance, int slot) where T : Delegate =>
        Marshal.GetDelegateForFunctionPointer<T>(Marshal.ReadIntPtr(Marshal.ReadIntPtr(instance), slot * IntPtr.Size));

    public record Gpu(uint Id, string Name, ulong Bytes, ulong Luid, uint Vendor, uint Device);

    // An adapter can have multiple outputs. Keep distinct GPUs with identical names.
    public static IEnumerable<Gpu> Unique(IEnumerable<Gpu> adapters)
    {
        var seen = new HashSet<ulong>();
        return adapters.Where(g => g.Luid == 0 || seen.Add(g.Luid)).OrderByDescending(g => g.Bytes).ToArray();
    }
    // Group equivalent descriptions for display only. Never change DXGI ids.
    public static IEnumerable<(Gpu gpu, bool extra)> Menu(IEnumerable<Gpu> adapters)
    {
        var seen = new HashSet<(string, ulong, uint, uint)>();
        foreach (var g in Unique(adapters))
            yield return (g, !seen.Add((g.Name, g.Bytes, g.Vendor, g.Device)));
    }

    public static List<Gpu> Available()
    {
        var result = new List<Gpu>();
        var iid = new Guid("7b7166ec-21c7-44ae-b21a-c9ae321ae369");
        if (CreateDXGIFactory(iid, out var factory) < 0) return result;
        try
        {
            var next = Method<EnumAdapter>(factory, 7);
            for (uint i = 0; next(factory, i, out var adapter) == 0; i++)
            {
                try
                {
                    if (Method<GetDesc>(adapter, 8)(adapter, out var d) == 0 && d.Vendor != 0x1414)
                        result.Add(new(i, d.Name, d.VideoMemory, d.Luid, d.Vendor, d.Device));
                }
                finally { Marshal.Release(adapter); }
            }
        }
        finally { Marshal.Release(factory); }
        return result.OrderByDescending(g => g.Bytes).ToList();
    }
}
