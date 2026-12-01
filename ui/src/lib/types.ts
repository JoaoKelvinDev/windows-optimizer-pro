// ------------------------------------------------------------ métricas em tempo real (2A)

export interface MetricsSample {
  t: number;
  ts: string;
  cpu: { percent: number | null; per_core: number[] };
  memory: { percent: number; total_bytes: number; used_bytes: number; available_bytes: number };
  disk: { active_percent: number | null; read_bps: number | null; write_bps: number | null };
  processes: number;
  uptime_seconds: number;
  volumes: { mountpoint: string; total_bytes: number; free_bytes: number; percent_used: number }[];
  /** métrica → motivo de estar indisponível */
  unavailable: Record<string, string>;
  sources: Record<string, string>;
}

export interface HistoryPoint {
  t: number;
  cpu: number | null;
  ram: number | null;
  disk: number | null;
}

export interface Alert {
  id: string;
  severity: "warning" | "critical";
  title: string;
  message: string;
  evidence: Record<string, unknown>;
  note: string;
}

export interface AppSettings {
  "dashboard.refresh_seconds": number;
}

// ------------------------------------------------------------ inventário (1B)

/** Campo coletado pelo motor: valor com fonte, ou null com motivo (nunca inventado). */
export interface Field<T = unknown> {
  value: T | null;
  source?: string | null;
  reason?: string;
}

type Fields<K extends string> = Record<K, Field>;

export interface MemoryModule extends Fields<"slot" | "manufacturer" | "part_number" | "type"> {
  capacity_bytes: Field<number>;
  speed_mhz: Field<number>;
}

export interface PhysicalDisk {
  model: Field<string>;
  type: Field<string>;
  bus: Field<string>;
  size_bytes: Field<number>;
}

export interface Volume {
  mountpoint: Field<string>;
  filesystem: Field<string>;
  total_bytes: Field<number>;
  used_bytes: Field<number>;
  free_bytes: Field<number>;
  percent_used: Field<number>;
}

export interface Gpu {
  name: Field<string>;
  manufacturer: Field<string>;
  driver_version: Field<string>;
  dedicated_memory_bytes: Field<number>;
}

export interface SystemInfo {
  collected_at: string;
  duration_ms: number;
  errors: { section: string; error: string }[];
  os: {
    name: Field<string>;
    version: Field<string>;
    edition: Field<string>;
    display_version: Field<string>;
    build: Field<string>;
    architecture: Field<string>;
    boot_time: Field<string>;
    uptime_seconds: Field<number>;
  };
  cpu: {
    model: Field<string>;
    manufacturer: Field<string>;
    sockets: Field<number>;
    cores: Field<number>;
    threads: Field<number>;
    max_clock_mhz: Field<number>;
  };
  board: Fields<
    | "board_manufacturer"
    | "board_model"
    | "system_manufacturer"
    | "system_model"
    | "form_factor"
    | "bios_manufacturer"
    | "bios_version"
  >;
  memory: {
    total_bytes: Field<number>;
    available_bytes: Field<number>;
    used_bytes: Field<number>;
    percent_used: Field<number>;
    modules: Field<MemoryModule[]>;
  };
  physical_disks: Field<PhysicalDisk[]>;
  volumes: Field<Volume[]>;
  gpus: Field<Gpu[]>;
  battery: Field<{ percent: Field<number>; plugged_in: Field<boolean>; seconds_left: Field<number> }>;
  temperatures: Field<{ zone: Field<string>; celsius: Field<number> }[]>;
}
