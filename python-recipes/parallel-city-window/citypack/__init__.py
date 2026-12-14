"""City Window city packs. Settings come from the environment, or from .env.local in this folder (see .env.example):
values already set in the environment win, and blank ones are skipped."""
import os, pathlib

_ENV = pathlib.Path(__file__).resolve().parents[1] / ".env.local"
if _ENV.exists():
    for _line in _ENV.read_text().splitlines():
        _k, _, _v = _line.partition("=")
        _k, _v = _k.strip(), _v.strip().strip('"').strip("'")
        if _k and _v and not _k.startswith("#") and not os.environ.get(_k):
            os.environ[_k] = _v
