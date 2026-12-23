import sys
import engine as e

sys.stdout = sys.stderr
path = sys.argv[1]
g = e.scan(path)[0]
v = e.read(path, g)
y = e.predict(v, g[0]["spacing"])
print(e.np.bincount(y.ravel()))
e.np.save(sys.argv[2] + "/test", y)
