"""Instantâneo de todos os processos numa única chamada ao Windows. SOMENTE LEITURA.

NtQuerySystemInformation(SystemProcessInformation) devolve, para todos os processos de
uma vez, PID, processo pai, horário de criação, tempos de CPU e memória — inclusive dos
processos protegidos, sem precisar abri-los. Ler esses dados processo a processo pelo
psutil custava ~0,6–2 s (varredura completa repetida para cada processo protegido);
assim custa poucos milissegundos.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass

SYSTEM_PROCESS_INFORMATION_CLASS = 5
STATUS_INFO_LENGTH_MISMATCH = 0xC0000004
EPOCH_DIFF_100NS = 116444736000000000  # 1601-01-01 → 1970-01-01


class UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT), ("Buffer", ctypes.c_void_p)]


class SYSTEM_PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("NextEntryOffset", wintypes.ULONG),
        ("NumberOfThreads", wintypes.ULONG),
        ("WorkingSetPrivateSize", ctypes.c_longlong),
        ("HardFaultCount", wintypes.ULONG),
        ("NumberOfThreadsHighWatermark", wintypes.ULONG),
        ("CycleTime", ctypes.c_ulonglong),
        ("CreateTime", ctypes.c_longlong),
        ("UserTime", ctypes.c_longlong),
        ("KernelTime", ctypes.c_longlong),
        ("ImageName", UNICODE_STRING),
        ("BasePriority", wintypes.LONG),
        ("UniqueProcessId", ctypes.c_void_p),
        ("InheritedFromUniqueProcessId", ctypes.c_void_p),
        ("HandleCount", wintypes.ULONG),
        ("SessionId", wintypes.ULONG),
        ("UniqueProcessKey", ctypes.c_size_t),
        ("PeakVirtualSize", ctypes.c_size_t),
        ("VirtualSize", ctypes.c_size_t),
        ("PageFaultCount", wintypes.ULONG),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivatePageCount", ctypes.c_size_t),
        # IO_COUNTERS
        ("ReadOperationCount", ctypes.c_longlong),
        ("WriteOperationCount", ctypes.c_longlong),
        ("OtherOperationCount", ctypes.c_longlong),
        ("ReadTransferCount", ctypes.c_longlong),
        ("WriteTransferCount", ctypes.c_longlong),
        ("OtherTransferCount", ctypes.c_longlong),
    ]


@dataclass(frozen=True)
class NtProcess:
    pid: int
    ppid: int
    name: str
    create_time: float | None   # epoch (s); None para PID 0/4, que existem desde o boot
    cpu_seconds: float          # usuário + kernel
    working_set: int
    threads: int
    session_id: int
    private_bytes: int = 0      # memória confirmada privada (PagefileUsage)
    io_read_bytes: int = 0      # acumulado desde o início do processo (arquivos, rede e dispositivos)
    io_write_bytes: int = 0
    handles: int = 0
    hard_faults: int = 0        # falhas de página que exigiram leitura do disco


_ntdll = ctypes.WinDLL("ntdll")
_ntdll.NtQuerySystemInformation.restype = ctypes.c_ulong
_ntdll.NtQuerySystemInformation.argtypes = [ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)]


def snapshot() -> list[NtProcess]:
    size = 512 * 1024
    while True:
        buf = ctypes.create_string_buffer(size)
        needed = ctypes.c_ulong(0)
        status = _ntdll.NtQuerySystemInformation(SYSTEM_PROCESS_INFORMATION_CLASS, buf, size, ctypes.byref(needed))
        if status == STATUS_INFO_LENGTH_MISMATCH:
            size = max(size * 2, needed.value + 64 * 1024)  # a lista pode crescer entre chamadas
            continue
        if status != 0:
            raise OSError(f"NtQuerySystemInformation falhou: 0x{status:08X}")
        break

    out: list[NtProcess] = []
    base = ctypes.addressof(buf)
    offset = 0
    while True:
        info = SYSTEM_PROCESS_INFORMATION.from_address(base + offset)
        pid = info.UniqueProcessId or 0
        if info.ImageName.Buffer and info.ImageName.Length:
            name = ctypes.wstring_at(info.ImageName.Buffer, info.ImageName.Length // 2)
        else:
            name = "System Idle Process" if pid == 0 else ""
        ct = info.CreateTime
        out.append(NtProcess(
            pid=pid,
            ppid=info.InheritedFromUniqueProcessId or 0,
            name=name,
            create_time=(ct - EPOCH_DIFF_100NS) / 1e7 if ct > 0 else None,
            cpu_seconds=(info.UserTime + info.KernelTime) / 1e7,
            working_set=info.WorkingSetSize,
            threads=info.NumberOfThreads,
            session_id=info.SessionId,
            private_bytes=info.PagefileUsage,
            io_read_bytes=info.ReadTransferCount,
            io_write_bytes=info.WriteTransferCount,
            handles=info.HandleCount,
            hard_faults=info.HardFaultCount,
        ))
        if not info.NextEntryOffset:
            break
        offset += info.NextEntryOffset
    return out
