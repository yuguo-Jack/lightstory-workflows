"""Windows residency cleanup restricted to this workspace's owned ComfyUI.

Uses the documented K32EmptyWorkingSet hint. Allocations and tensor values are
preserved. No persistent working-set limit or system paging policy is changed.
"""
import ctypes
import time

from lightstory.config import Config
from lightstory.runtime import owned_listener
from lightstory.workflows import http, queue_entries

_cfg = Config.load()


def trim_owned_backend(record, prompt_id):
    _, process = owned_listener(_cfg, record)
    running, _ = queue_entries(http(_cfg, '/queue'))
    if not any(job[1] == prompt_id for job in running):
        raise RuntimeError("The expected generation is not currently running")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_bool, ctypes.c_ulong]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.K32EmptyWorkingSet.argtypes = [ctypes.c_void_p]
    kernel.K32EmptyWorkingSet.restype = ctypes.c_bool
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.restype = ctypes.c_bool
    handle = kernel.OpenProcess(0x0400 | 0x0100, False, process.pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        before = process.memory_info().rss
        if not kernel.K32EmptyWorkingSet(handle):
            raise ctypes.WinError(ctypes.get_last_error())
        return {"type": "working_set_trim", "at": time.time(), "backend_pid": process.pid,
                "prompt_id": prompt_id, "before_working_set_GiB": before / 2**30,
                "after_working_set_GiB": process.memory_info().rss / 2**30,
                "success": True, "method": "Windows K32EmptyWorkingSet; allocations and tensor values preserved"}
    finally:
        kernel.CloseHandle(handle)
