"""Informações de hardware e do Windows (spec 3.1). SOMENTE LEITURA.

Cada seção é coletada de forma independente: a falha de uma não impede as outras.
Números de série, nome do computador e nome do usuário NÃO são coletados (spec 15:
não coletar informações pessoais desnecessárias).
"""

from __future__ import annotations

import platform
import time
from datetime import datetime, timezone
from typing import Any, Callable

import psutil

from ..core.logging_setup import get_logger
from . import _registry as reg
from . import _wmi
from ._fields import na, number, ok, text, to_int

log = get_logger("collectors.system_info")

CIMV2 = "root\\cimv2"
STORAGE_NS = "root\\Microsoft\\Windows\\Storage"
WMI_NS = "root\\wmi"

NT_CURRENT_VERSION = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
CPU_KEY = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
GPU_CLASS_KEY = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"

# Win32_VideoController.AdapterRAM é uint32: satura perto de 4 GB.
WMI_VRAM_CAP = 0xFFF00000

SMBIOS_MEMORY_TYPES = {20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4", 30: "LPDDR4", 34: "DDR5", 35: "LPDDR5"}
MEDIA_TYPES = {3: "HDD", 4: "SSD", 5: "SCM"}
BUS_TYPES = {
    1: "SCSI", 3: "ATA", 6: "Fibre Channel", 7: "USB", 8: "RAID", 9: "iSCSI", 10: "SAS",
    11: "SATA", 12: "SD", 13: "MMC", 15: "Arquivo virtual", 16: "Storage Spaces", 17: "NVMe",
}


def _src_wmi(cls: str, ns: str = CIMV2) -> str:
    return f"WMI {ns}:{cls}"


def _first(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return rows[0] if rows else {}


# ---------------------------------------------------------------- Sistema operacional

def collect_os() -> dict[str, Any]:
    reg_src = reg.describe(reg.HKLM, NT_CURRENT_VERSION)
    nt = reg.read_values(reg.HKLM, NT_CURRENT_VERSION) or {}
    out: dict[str, Any] = {}

    try:
        osrow = _first(_wmi.query(CIMV2, "SELECT Caption, Version, BuildNumber FROM Win32_OperatingSystem"))
        # Caption é a fonte correta do nome: o ProductName do Registro diz "Windows 10" no Windows 11.
        out["name"] = text(osrow.get("Caption"), _src_wmi("Win32_OperatingSystem"))
        out["version"] = text(osrow.get("Version"), _src_wmi("Win32_OperatingSystem"))
    except _wmi.WmiError as exc:
        build = to_int(nt.get("CurrentBuild"))
        if build:
            family = "Windows 11" if build >= 22000 else "Windows 10"
            out["name"] = ok(f"{family} {nt.get('EditionID', '')}".strip(), f"{reg_src} (WMI falhou: {exc})")
        else:
            out["name"] = na(f"WMI e Registro indisponíveis: {exc}")
        out["version"] = na(f"WMI indisponível: {exc}")

    out["edition"] = text(nt.get("EditionID"), reg_src)
    out["display_version"] = text(nt.get("DisplayVersion"), reg_src)
    build, ubr = nt.get("CurrentBuild"), nt.get("UBR")
    if build:
        out["build"] = ok(f"{build}.{ubr}" if ubr is not None else str(build), reg_src)
    else:
        out["build"] = na("Número de compilação não encontrado no Registro.", reg_src)

    machine = platform.machine()
    arch_map = {"AMD64": "64 bits (x64)", "ARM64": "64 bits (ARM64)", "x86": "32 bits (x86)"}
    out["architecture"] = ok(arch_map.get(machine, machine), "Variável PROCESSOR_ARCHITECTURE")

    boot = psutil.boot_time()
    out["boot_time"] = ok(datetime.fromtimestamp(boot, timezone.utc).isoformat(), "psutil.boot_time")
    out["uptime_seconds"] = ok(int(time.time() - boot), "psutil.boot_time")
    return out


# ---------------------------------------------------------------- Processador

def collect_cpu() -> dict[str, Any]:
    out: dict[str, Any] = {}
    reg_src = reg.describe(reg.HKLM, CPU_KEY)
    try:
        rows = _wmi.query(
            CIMV2,
            "SELECT Name, Manufacturer, NumberOfCores, NumberOfLogicalProcessors, MaxClockSpeed FROM Win32_Processor",
        )
        src = _src_wmi("Win32_Processor")
        cpu = _first(rows)
        out["model"] = text(cpu.get("Name"), src)
        out["manufacturer"] = text(cpu.get("Manufacturer"), src)
        out["sockets"] = ok(len(rows), src) if rows else na("Nenhum processador retornado.", src)
        # Em sistemas com mais de um soquete, somar os núcleos de todos.
        cores = [to_int(r.get("NumberOfCores")) for r in rows]
        threads = [to_int(r.get("NumberOfLogicalProcessors")) for r in rows]
        out["cores"] = ok(sum(cores), src) if rows and all(cores) else number(psutil.cpu_count(logical=False), "psutil.cpu_count")
        out["threads"] = ok(sum(threads), src) if rows and all(threads) else number(psutil.cpu_count(), "psutil.cpu_count")
        out["max_clock_mhz"] = number(cpu.get("MaxClockSpeed"), src)
    except _wmi.WmiError as exc:
        out["model"] = text(reg.read_value(reg.HKLM, CPU_KEY, "ProcessorNameString"), reg_src)
        out["manufacturer"] = text(reg.read_value(reg.HKLM, CPU_KEY, "VendorIdentifier"), reg_src)
        out["sockets"] = na(f"WMI indisponível: {exc}")
        out["cores"] = number(psutil.cpu_count(logical=False), "psutil.cpu_count")
        out["threads"] = number(psutil.cpu_count(), "psutil.cpu_count")
        out["max_clock_mhz"] = number(reg.read_value(reg.HKLM, CPU_KEY, "~MHz"), reg_src)
    return out


# ---------------------------------------------------------------- Placa-mãe / fabricante

def collect_board() -> dict[str, Any]:
    out: dict[str, Any] = {}
    try:
        b = _first(_wmi.query(CIMV2, "SELECT Manufacturer, Product FROM Win32_BaseBoard"))
        out["board_manufacturer"] = text(b.get("Manufacturer"), _src_wmi("Win32_BaseBoard"))
        out["board_model"] = text(b.get("Product"), _src_wmi("Win32_BaseBoard"))
    except _wmi.WmiError as exc:
        out["board_manufacturer"] = na(f"WMI indisponível: {exc}")
        out["board_model"] = na(f"WMI indisponível: {exc}")
    try:
        cs = _first(_wmi.query(CIMV2, "SELECT Manufacturer, Model, PCSystemType FROM Win32_ComputerSystem"))
        out["system_manufacturer"] = text(cs.get("Manufacturer"), _src_wmi("Win32_ComputerSystem"))
        out["system_model"] = text(cs.get("Model"), _src_wmi("Win32_ComputerSystem"))
        pc_type = {1: "Desktop", 2: "Notebook", 3: "Workstation", 4: "Servidor", 8: "Tablet"}.get(to_int(cs.get("PCSystemType")))
        out["form_factor"] = ok(pc_type, _src_wmi("Win32_ComputerSystem")) if pc_type else na(
            "Tipo do equipamento não informado.", _src_wmi("Win32_ComputerSystem")
        )
    except _wmi.WmiError as exc:
        for k in ("system_manufacturer", "system_model", "form_factor"):
            out[k] = na(f"WMI indisponível: {exc}")
    try:
        bios = _first(_wmi.query(CIMV2, "SELECT Manufacturer, SMBIOSBIOSVersion FROM Win32_BIOS"))
        out["bios_manufacturer"] = text(bios.get("Manufacturer"), _src_wmi("Win32_BIOS"))
        out["bios_version"] = text(bios.get("SMBIOSBIOSVersion"), _src_wmi("Win32_BIOS"))
    except _wmi.WmiError as exc:
        out["bios_manufacturer"] = na(f"WMI indisponível: {exc}")
        out["bios_version"] = na(f"WMI indisponível: {exc}")
    return out


# ---------------------------------------------------------------- Memória

def collect_memory() -> dict[str, Any]:
    vm = psutil.virtual_memory()
    src = "psutil.virtual_memory"
    out: dict[str, Any] = {
        "total_bytes": ok(vm.total, src),
        "available_bytes": ok(vm.available, src),
        "used_bytes": ok(vm.total - vm.available, src),
        "percent_used": ok(vm.percent, src),
    }
    try:
        rows = _wmi.query(
            CIMV2,
            "SELECT DeviceLocator, Capacity, Speed, ConfiguredClockSpeed, Manufacturer, PartNumber, SMBIOSMemoryType FROM Win32_PhysicalMemory",
        )
        wsrc = _src_wmi("Win32_PhysicalMemory")
        if not rows:
            out["modules"] = na("O firmware não expõe os módulos de memória (comum em VMs).", wsrc)
        else:
            mods = []
            for r in rows:
                mtype = SMBIOS_MEMORY_TYPES.get(to_int(r.get("SMBIOSMemoryType")) or 0)
                mods.append({
                    "slot": text(r.get("DeviceLocator"), wsrc),
                    "capacity_bytes": number(r.get("Capacity"), wsrc),
                    "speed_mhz": number(r.get("ConfiguredClockSpeed") or r.get("Speed"), wsrc),
                    "manufacturer": text(r.get("Manufacturer"), wsrc),
                    "part_number": text(r.get("PartNumber"), wsrc),
                    "type": ok(mtype, wsrc) if mtype else na("Tipo de memória não informado ou desconhecido.", wsrc),
                })
            out["modules"] = ok(mods, wsrc)
    except _wmi.WmiError as exc:
        out["modules"] = na(f"WMI indisponível: {exc}")
    return out


# ---------------------------------------------------------------- Armazenamento

def classify_disk(media_type: Any, bus_type: Any) -> tuple[str | None, str]:
    """Retorna (tipo, explicação). NVMe tem prioridade; MediaType 0 = não especificado."""
    bus = to_int(bus_type)
    media = to_int(media_type)
    if bus == 17:
        return "NVMe", "Barramento NVMe"
    if media in MEDIA_TYPES:
        return MEDIA_TYPES[media], "MediaType informado pelo Windows"
    return None, "O Windows não informou o tipo de mídia (MediaType não especificado)."


def collect_physical_disks() -> dict[str, Any]:
    src = _src_wmi("MSFT_PhysicalDisk", STORAGE_NS)
    try:
        rows = _wmi.query(STORAGE_NS, "SELECT FriendlyName, MediaType, BusType, Size FROM MSFT_PhysicalDisk")
    except _wmi.WmiError as exc:
        return na(f"Não foi possível listar os discos físicos: {exc}", src)
    disks = []
    for r in rows:
        dtype, why = classify_disk(r.get("MediaType"), r.get("BusType"))
        bus = BUS_TYPES.get(to_int(r.get("BusType")) or -1)
        disks.append({
            "model": text(r.get("FriendlyName"), src),
            "type": ok(dtype, src) if dtype else na(why, src),
            "bus": ok(bus, src) if bus else na("Barramento não identificado.", src),
            "size_bytes": number(r.get("Size"), src),
        })
    return ok(disks, src)


def collect_volumes() -> dict[str, Any]:
    src = "psutil.disk_partitions / disk_usage"
    volumes = []
    for part in psutil.disk_partitions(all=False):
        entry: dict[str, Any] = {
            "mountpoint": ok(part.mountpoint, src),
            "filesystem": text(part.fstype, src),
        }
        if "cdrom" in part.opts or not part.fstype:
            for k in ("total_bytes", "used_bytes", "free_bytes", "percent_used"):
                entry[k] = na("Unidade removível/óptica sem mídia ou sem sistema de arquivos.", src)
        else:
            try:
                u = psutil.disk_usage(part.mountpoint)
                entry.update({
                    "total_bytes": ok(u.total, src),
                    "used_bytes": ok(u.used, src),
                    "free_bytes": ok(u.free, src),
                    "percent_used": ok(u.percent, src),
                })
            except OSError as exc:
                reason = "Acesso negado." if isinstance(exc, PermissionError) else f"Unidade não acessível ({exc.strerror or exc})."
                for k in ("total_bytes", "used_bytes", "free_bytes", "percent_used"):
                    entry[k] = na(reason, src)
        volumes.append(entry)
    return ok(volumes, src)


# ---------------------------------------------------------------- Vídeo

def _registry_vram() -> dict[str, int]:
    """DriverDesc → memória dedicada (bytes), lida do Registro da classe de vídeo."""
    found: dict[str, int] = {}
    for sub in reg.subkeys(reg.HKLM, GPU_CLASS_KEY):
        if not sub.isdigit():
            continue
        values = reg.read_values(reg.HKLM, f"{GPU_CLASS_KEY}\\{sub}") or {}
        desc = values.get("DriverDesc")
        size = values.get("HardwareInformation.qwMemorySize")
        if size is None:
            raw = values.get("HardwareInformation.MemorySize")
            size = int.from_bytes(raw[:8], "little") if isinstance(raw, (bytes, bytearray)) else raw
        size = to_int(size)
        if desc and size and size > 0:
            found[str(desc).strip()] = size
    return found


def gpu_memory(name: str | None, adapter_ram: Any, registry_map: dict[str, int]) -> dict[str, Any]:
    reg_src = reg.describe(reg.HKLM, GPU_CLASS_KEY)
    if name and name in registry_map:
        return ok(registry_map[name], reg_src)
    ram = to_int(adapter_ram)
    wsrc = _src_wmi("Win32_VideoController")
    if not ram or ram <= 0:
        return na("Memória dedicada não informada (comum em vídeo integrado, que usa a RAM do sistema).", wsrc)
    if ram >= WMI_VRAM_CAP:
        return na("A WMI limita este valor a 4 GB e o Registro não informou o valor real.", wsrc)
    return ok(ram, wsrc)


def collect_gpus() -> dict[str, Any]:
    src = _src_wmi("Win32_VideoController")
    try:
        rows = _wmi.query(CIMV2, "SELECT Name, AdapterCompatibility, DriverVersion, AdapterRAM FROM Win32_VideoController")
    except _wmi.WmiError as exc:
        return na(f"Não foi possível listar as placas de vídeo: {exc}", src)
    vram = _registry_vram()
    gpus = []
    for r in rows:
        name = (r.get("Name") or "").strip() or None
        gpus.append({
            "name": text(name, src),
            "manufacturer": text(r.get("AdapterCompatibility"), src),
            "driver_version": text(r.get("DriverVersion"), src),
            "dedicated_memory_bytes": gpu_memory(name, r.get("AdapterRAM"), vram),
        })
    return ok(gpus, src)


# ---------------------------------------------------------------- Energia e sensores

def collect_battery() -> dict[str, Any]:
    src = "psutil.sensors_battery"
    try:
        b = psutil.sensors_battery()
    except Exception as exc:  # psutil pode falhar em drivers de bateria incomuns
        return na(f"Leitura da bateria falhou: {exc}", src)
    if b is None:
        return na("Nenhuma bateria detectada (computador de mesa ou bateria não reportada).", src)
    secs = b.secsleft
    if secs in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN) or secs is None or secs < 0:
        remaining = na("Tempo restante não estimado pelo Windows (carregando ou calculando).", src)
    else:
        remaining = ok(int(secs), src)
    return ok({
        "percent": ok(round(b.percent, 1), src),
        "plugged_in": ok(bool(b.power_plugged), src) if b.power_plugged is not None else na("Não informado.", src),
        "seconds_left": remaining,
    }, src)


def collect_temperatures() -> dict[str, Any]:
    """Só retorna leituras plausíveis do sensor ACPI. Muitos PCs não expõem ou exigem admin."""
    src = _src_wmi("MSAcpi_ThermalZoneTemperature", WMI_NS)
    try:
        rows = _wmi.query(WMI_NS, "SELECT InstanceName, CurrentTemperature FROM MSAcpi_ThermalZoneTemperature")
    except _wmi.WmiError as exc:
        return na(f"Sensor térmico ACPI indisponível: {exc}", src)
    readings = []
    for r in rows:
        tenths_kelvin = to_int(r.get("CurrentTemperature"))
        if tenths_kelvin is None:
            continue
        celsius = round(tenths_kelvin / 10 - 273.15, 1)
        if 5 <= celsius <= 110:  # fora disso, a leitura do firmware não é confiável
            readings.append({"zone": ok(str(r.get("InstanceName") or "?"), src), "celsius": ok(celsius, src)})
    if not readings:
        return na("O sensor não retornou leituras plausíveis.", src)
    return ok(readings, src)


# ---------------------------------------------------------------- Coleta completa

SECTIONS: dict[str, Callable[[], Any]] = {
    "os": collect_os,
    "cpu": collect_cpu,
    "board": collect_board,
    "memory": collect_memory,
    "physical_disks": collect_physical_disks,
    "volumes": collect_volumes,
    "gpus": collect_gpus,
    "battery": collect_battery,
    "temperatures": collect_temperatures,
}


def collect_system_info() -> dict[str, Any]:
    started = time.perf_counter()
    result: dict[str, Any] = {"collected_at": datetime.now(timezone.utc).isoformat()}
    errors: list[dict[str, str]] = []
    for name, func in SECTIONS.items():
        try:
            result[name] = func()
        except Exception as exc:  # uma seção nunca derruba a coleta inteira
            log.exception("Falha inesperada na seção %s", name)
            result[name] = na(f"Falha inesperada ao coletar: {type(exc).__name__}")
            errors.append({"section": name, "error": type(exc).__name__})
    result["errors"] = errors
    result["duration_ms"] = int((time.perf_counter() - started) * 1000)
    return result
