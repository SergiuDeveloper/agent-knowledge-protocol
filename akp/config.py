"""akp.json: this provider's settings. Re-read when it changes, so `akp register` and a running `akp serve` agree."""
import json
from pathlib import Path


class Config:
    def __init__(self, root):
        self.path = Path(root) / "akp.json"
        self._data, self._mtime = {}, None

    @property
    def data(self):
        try: m = self.path.stat().st_mtime_ns
        except FileNotFoundError: return {}
        if m != self._mtime:
            self._data, self._mtime = json.loads(self.path.read_text(encoding="utf-8")), m
        return self._data

    def exists(self): return self.path.exists()

    def save(self, **changes):
        d = {**self.data, **changes}
        self.path.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.path.chmod(0o600)                  # it holds the API token
        self._mtime = None
        return d
