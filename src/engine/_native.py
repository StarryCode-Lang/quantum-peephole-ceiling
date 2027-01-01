"""Low-level ctypes bindings for the native Rust engine shared library.

Loads ``native/bin/qreach_engine.{dll,so,dylib}`` (override via ``QREACH_ENGINE_DLL``)
and auto-builds with ``native/build.py`` if missing or older than its Rust sources.
Uses only Python's stdlib.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILD_SCRIPT = REPO_ROOT / "native" / "build.py"
NATIVE_SOURCES = (
    REPO_ROOT / "native" / "src" / "lib.rs",
    REPO_ROOT / "native" / "src" / "rule.rs",
    REPO_ROOT / "native" / "src" / "table.rs",
    BUILD_SCRIPT,
)


def sources_newer_than(dll: Path) -> bool:
    """True if ``dll`` is missing or any native source/build script is newer."""
    try:
        dll_mtime = dll.stat().st_mtime
    except OSError:
        return True
    for src in NATIVE_SOURCES:
        try:
            if src.stat().st_mtime > dll_mtime:
                return True
        except OSError:
            continue
    return False


def default_dll_path() -> Path:
    env = os.environ.get("QREACH_ENGINE_DLL")
    if env:
        return Path(env)
    suffix = ".dll" if sys.platform.startswith("win") else (".dylib" if sys.platform == "darwin" else ".so")
    return REPO_ROOT / "native" / "bin" / f"qreach_engine{suffix}"


class NativeLib:
    def __init__(self, path: Path | None = None, auto_build: bool = True) -> None:
        dll = path or default_dll_path()
        if auto_build:
            if sources_newer_than(dll):
                subprocess.run([sys.executable, str(BUILD_SCRIPT)], check=True)
        elif not dll.is_file():
            raise FileNotFoundError(f"native engine not built: {dll}")
        self.path = dll
        self._lib = ctypes.CDLL(str(dll))
        lib = self._lib

        lib.qreach_engine_new.argtypes = [ctypes.POINTER(ctypes.c_ubyte), ctypes.c_size_t]
        lib.qreach_engine_new.restype = ctypes.c_void_p

        lib.qreach_engine_free.argtypes = [ctypes.c_void_p]
        lib.qreach_engine_free.restype = None

        lib.qreach_search.argtypes = [
            ctypes.c_void_p,                 # handle
            ctypes.POINTER(ctypes.c_uint64), # input words
            ctypes.c_size_t,                 # n gates
            ctypes.c_uint32,                 # num_qubits
            ctypes.c_uint32,                 # method code
            ctypes.c_uint32,                 # horizon
            ctypes.c_uint64,                 # max_expansions
            ctypes.c_double,                 # time_budget_ms
            ctypes.c_uint32,                 # beam_width
            ctypes.c_uint32,                 # stop_on_escape
            ctypes.c_uint32,                 # max_gates
            ctypes.c_uint64,                 # seed
            ctypes.c_double,                 # sa temperature
            ctypes.c_double,                 # sa cooling
            ctypes.c_uint64,                 # sa restart steps
        ]
        lib.qreach_search.restype = ctypes.c_void_p

        lib.qreach_result_data.argtypes = [ctypes.c_void_p]
        lib.qreach_result_data.restype = ctypes.POINTER(ctypes.c_uint64)

        lib.qreach_result_len.argtypes = [ctypes.c_void_p]
        lib.qreach_result_len.restype = ctypes.c_size_t

        lib.qreach_result_free.argtypes = [ctypes.c_void_p]
        lib.qreach_result_free.restype = None

        lib.qreach_last_error_ptr.argtypes = []
        lib.qreach_last_error_ptr.restype = ctypes.c_char_p

    def last_error(self) -> str:
        raw = self._lib.qreach_last_error_ptr()
        return raw.decode("utf-8", errors="replace") if raw else "unknown_error"

    def create_engine(self, config_bytes: bytes) -> int:
        buf = (ctypes.c_ubyte * len(config_bytes)).from_buffer_copy(config_bytes)
        handle = self._lib.qreach_engine_new(buf, len(config_bytes))
        if not handle:
            raise RuntimeError(f"qreach_engine_new failed: {self.last_error()}")
        return int(handle)

    def free_engine(self, handle: int) -> None:
        if handle:
            self._lib.qreach_engine_free(ctypes.c_void_p(handle))

    def search(
        self,
        handle: int,
        input_arr: ctypes.Array[ctypes.c_uint64],
        n_gates: int,
        num_qubits: int,
        method_code: int,
        horizon: int,
        max_expansions: int,
        time_budget_ms: float,
        beam_width: int,
        stop_on_escape: bool,
        max_gates: int,
        seed: int,
        temperature: float,
        cooling: float,
        restart_steps: int,
    ) -> list[int]:
        res_ptr = self._lib.qreach_search(
            ctypes.c_void_p(handle),
            input_arr if n_gates > 0 else None,
            int(n_gates),
            int(num_qubits),
            int(method_code),
            int(horizon),
            int(max_expansions),
            float(time_budget_ms),
            int(beam_width),
            1 if stop_on_escape else 0,
            int(max_gates),
            int(seed) & 0xFFFFFFFFFFFFFFFF,
            float(temperature),
            float(cooling),
            int(restart_steps),
        )
        if not res_ptr:
            raise RuntimeError(f"qreach_search failed: {self.last_error()}")
        try:
            data_ptr = self._lib.qreach_result_data(ctypes.c_void_p(res_ptr))
            n_u64 = self._lib.qreach_result_len(ctypes.c_void_p(res_ptr))
            return list(data_ptr[:n_u64])
        finally:
            self._lib.qreach_result_free(ctypes.c_void_p(res_ptr))


_SINGLETON: NativeLib | None = None


def get_native() -> NativeLib:
    global _SINGLETON
    if _SINGLETON is None:
        _SINGLETON = NativeLib()
    return _SINGLETON
