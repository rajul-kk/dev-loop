"""Content-addressed result cache for expensive runs (solver operators, model fits, simulation sweeps).

key = sha256 of (namespace, inputs, the bytes of every code file the result depends on). Same key, same result; a
change to an input or to the code gives a new key, so a stale result is never returned and a rerun after a crash
reuses every finished piece. Inputs may be JSON-able values, bytes, or numpy arrays (hashed by dtype, shape, bytes).

    from rescache import Cache
    c = Cache("<cache dir>", "my-operator")
    R = c.get_or_run(lambda: build(...), inputs={"stack": yaml_text, "grid": [8, 8]}, code=["mypkg/solver.py"])

Values are stored with pickle (numpy arrays included), one file per key, written atomically. `get` on a missing key
returns the `missing` sentinel. Cost per call: hashing the inputs and code files, then one file read.
"""
import hashlib
import json
import os
import pickle
from pathlib import Path

missing = object()


def _feed(h, x):
    if hasattr(x, "dtype") and hasattr(x, "tobytes"):                     # numpy array, without importing numpy
        h.update(f"nd{x.dtype}{x.shape}".encode())
        h.update(x.tobytes())
    elif isinstance(x, (bytes, bytearray)):
        h.update(b"b" + bytes(x))
    elif isinstance(x, dict):
        h.update(b"{")
        for k in sorted(x):
            _feed(h, str(k))
            _feed(h, x[k])
        h.update(b"}")
    elif isinstance(x, (list, tuple)):
        h.update(b"[")
        for v in x:
            _feed(h, v)
        h.update(b"]")
    else:
        h.update(json.dumps(x).encode())


class Cache:
    def __init__(self, root, namespace):
        self.dir = Path(root) / namespace
        self.ns = namespace

    def key(self, inputs, code=()):
        h = hashlib.sha256(self.ns.encode())
        _feed(h, inputs)
        for f in sorted(map(str, code)):
            h.update(f.encode())
            h.update(Path(f).read_bytes())
        return h.hexdigest()

    def get(self, key):
        try:
            with open(self.dir / f"{key}.pkl", "rb") as fh:
                return pickle.load(fh)
        except FileNotFoundError:
            return missing

    def put(self, key, value):
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / f".{key}.{os.getpid()}.tmp"
        with open(tmp, "wb") as fh:
            pickle.dump(value, fh, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, self.dir / f"{key}.pkl")

    def get_or_run(self, fn, inputs, code=()):
        k = self.key(inputs, code)
        v = self.get(k)
        if v is missing:
            v = fn()
            self.put(k, v)
        return v
