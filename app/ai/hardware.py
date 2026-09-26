from __future__ import annotations

import ctypes
import os
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class HardwareInfo:
    cpu_threads: int
    ram_gb: float | None
    nvidia_gpus: tuple[str, ...]

    @property
    def summary(self) -> str:
        parts = [f"CPU: {self.cpu_threads} hilos"]
        if self.ram_gb is not None:
            parts.append(f"RAM: {self.ram_gb:.1f} GB")
        if self.nvidia_gpus:
            parts.append("GPU: " + " / ".join(self.nvidia_gpus))
        else:
            parts.append(
                "GPU NVIDIA: no detectada "
                "(otros backends de llama.cpp pueden seguir funcionando)"
            )
        return " · ".join(parts)


def _ram_gb() -> float | None:
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        try:
            ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        except Exception:
            return None
        if not ok:
            return None
        return status.ullTotalPhys / 1024**3
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        return pages * page_size / 1024**3
    except (AttributeError, ValueError, OSError):
        return None


def _nvidia_gpus() -> tuple[str, ...]:
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
            creationflags=(
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                if os.name == "nt"
                else 0
            ),
        )
    except (OSError, subprocess.SubprocessError):
        return ()

    if result.returncode != 0:
        return ()

    gpus = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [part.strip() for part in line.split(",")]
        if len(parts) >= 2:
            gpus.append(f"{parts[0]} ({parts[1]} MB)")
        else:
            gpus.append(line)
    return tuple(gpus)


def detect_hardware() -> HardwareInfo:
    return HardwareInfo(
        cpu_threads=max(1, os.cpu_count() or 1),
        ram_gb=_ram_gb(),
        nvidia_gpus=_nvidia_gpus(),
    )
