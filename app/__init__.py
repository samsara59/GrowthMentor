"""Bootstrap the local src-layout domain package for direct desktop launches."""
from pathlib import Path as _Path
import sys as _sys

_source_root = _Path(__file__).resolve().parent.parent / "src"
if _source_root.is_dir():
    _source_path = str(_source_root)
    if _source_path not in _sys.path:
        _sys.path.insert(0, _source_path)

del _Path, _sys, _source_root
try:
    del _source_path
except NameError:
    pass
