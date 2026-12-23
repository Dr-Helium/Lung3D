import engine as e
from regression import compare
from tubes import schematic, lobar_meshes
from regions import regions
import io, json, sys, trimesh, zipfile
from pathlib import Path

path, folder = sys.argv[1:]
meta, ids = e.scan(path)[0]
v = e.read(path, (meta, ids))
labels = e.np.load(folder + "/test.npy")
raw = e.geometry(labels, meta["spacing"])
terminals, branches = {}, {}
mesh = schematic(labels, meta["spacing"], e.progress, terminals, branches)
lobes = e.predict_lobes(v, meta["spacing"])
anatomy = regions(lobes, meta["spacing"], terminals, e.progress)
assert anatomy
lobar = lobar_meshes(branches, lobes, meta["spacing"], e.progress)
assert lobar
points = [dict(id=1, xyz=[122, 244, 88]), dict(id=3, xyz=[333, 201, 180])]
data = e.package(meta, v, points, mesh, raw, anatomy, lobar)
z = zipfile.ZipFile(io.BytesIO(data))
assert z.testzip() is None and len(z.namelist()) == len(ids) + 5
assert z.read("lobar.glb") == lobar
assert z.read("regions.glb") == anatomy
assert z.read("surface.glb") == raw
info = json.loads(z.read("manifest.json"))
assert len(info["targets"]) == 2
model = trimesh.load(io.BytesIO(z.read("model.glb")), file_type="glb")
assert set(model.geometry) == {"PA", "PV", "Airway"}
compare(labels, lobes, mesh, raw, anatomy)
print(len(data), len(mesh), model.bounds)
Path(folder + "/check.lung3d").write_bytes(data)
