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
  "performance.default_seconds"?: number;
  "scan.include_storage"?: boolean;
  "history.retention_days"?: number;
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

// ------------------------------------------------------------ processos (2B)

export type ProcessCategory = "critical" | "protected" | "windows" | "user_app" | "third_party" | "unknown";
export type ProcessFlag = "high_usage" | "unexpected_location" | "signature_mismatch" | "signature_problem" | "self";

export interface ProcessSignature {
  status: string;
  status_text: string;
  signer: string | null;
  kind: string | null;
}

export interface ProcessInfo {
  pid: number;
  ppid: number | null;
  create_time: number | null;
  name: string;
  exe: string | null;
  description: string | null;
  company: string | null;
  related_app: string | null;
  signature: ProcessSignature;
  cpu_percent: number | null;
  memory_bytes: number | null;
  threads: number | null;
  running_seconds: number | null;
  owner: string | null;
  has_window: boolean;
  services: { name: string; display_name: string }[];
  category: ProcessCategory;
  category_label: string;
  risk: "protected" | "high" | "moderate" | "low";
  confidence: "high" | "medium" | "low";
  provisional: boolean;
  flags: ProcessFlag[];
  evidence: string[];
  recommendation: string;
  termination: { allowed: boolean; reason: string; service?: boolean };
  /** 4E: current_user | system | other_user | unknown (fora de current_user o encerramento pede o UAC) */
  owner_category?: string;
}

export interface ProcessList {
  t: number;
  processes: ProcessInfo[];
  summary: {
    total: number;
    by_category: Record<ProcessCategory, number>;
    category_labels: Record<ProcessCategory, string>;
    high_usage: number;
    attention: number;
  };
  signatures_pending: number;
  details_denied: number;
  cpu_note: string;
  memory_note: string;
}

// ------------------------------------------------------------ aplicativos instalados (2C)

export type AppCategory = "third_party" | "microsoft" | "windows" | "runtime" | "driver";

export interface AppSize {
  status: "ok" | "pending" | "unavailable";
  bytes: number | null;
  files: number | null;
  source: string | null;
  reason: string | null;
}

export interface InstalledApp {
  id: string;
  source: "registry" | "appx";
  name: string;
  publisher: string | null;
  version: string | null;
  install_date: string | null;
  install_date_source: string | null;
  location: string | null;
  location_source: string | null;
  scope: "machine" | "user";
  architecture: string | null;
  uninstall: { kind: "msi" | "exe" | "winget" | "launcher" | "settings" | "none"; label: string; command: string | null };
  registry_key: string | null;
  non_removable: boolean;
  category: AppCategory;
  category_label: string;
  type: string;
  size: AppSize;
  services: { name: string; display_name: string }[];
  startup: { name: string; source_label: string; status_label: string; enabled: boolean }[];
  evidence: string[];
  recommendation: string;
  removal_note: string | null;
}

export interface AppList {
  apps: InstalledApp[];
  summary: {
    total: number;
    by_category: Record<AppCategory, number>;
    category_labels: Record<AppCategory, string>;
    with_services: number;
    with_startup: number;
    large: number;
    known_size_bytes: number;
    known_size_count: number;
  };
  large_threshold_bytes: number;
  sizes_pending: number;
  appx_error: string | null;
  hidden_system_packages: number;
  services_error: string | null;
  startup_error: string | null;
  collected_at: number;
  duration_ms: number;
}

// ------------------------------------------------------------ inicialização (2D)

export type StartupCategory = "app" | "hardware" | "driver" | "security" | "windows" | "orphan" | "unknown";
export type StartupSource = "run" | "runonce" | "policy" | "startup_folder" | "appx" | "task";
export type StartupState = "enabled" | "disabled" | "run_once" | "policy" | "disabled_policy";

export interface StartupItem {
  id: string;
  source: StartupSource;
  source_label: string;
  origin: string;
  name: string;
  command: string;
  exe: string | null;
  exe_exists: boolean;
  scope: "user" | "machine";
  architecture: string | null;
  status: { state: StartupState; label: string; since: string | null; source: string | null };
  trigger?: string;
  author?: string | null;
  publisher: string | null;
  description: string | null;
  signature: ProcessSignature;
  category: StartupCategory;
  category_label: string;
  risk: "protected" | "high" | "moderate" | "low";
  confidence: "high" | "medium" | "low";
  provisional: boolean;
  flags: string[];
  evidence: string[];
  recommendation: string;
  change: { allowed: boolean; reason: string; reversal: string | null; requires_admin?: boolean };
  impact: { status: "not_measured"; reason: string };
  running: { instances: number; memory_bytes: number; cpu_percent: number | null } | null;
}

export interface StartupList {
  items: StartupItem[];
  summary: {
    total: number;
    enabled: number;
    disabled: number;
    by_source: Partial<Record<StartupSource, number>>;
    source_labels: Record<StartupSource, string>;
    by_category: Record<StartupCategory, number>;
    category_labels: Record<StartupCategory, string>;
    protected: number;
    orphans: number;
    attention: number;
  };
  signatures_pending: number;
  microsoft_tasks_hidden: number;
  errors: string[];
  collected_at: number;
  duration_ms: number;
}

// ------------------------------------------------------------ serviços (2E)

export type ServiceClass = "essential" | "important" | "optional" | "third_party" | "unknown";
export type ServiceState = "stopped" | "start_pending" | "stop_pending" | "running" | "continue_pending" | "pause_pending" | "paused";
export type ServiceStart = "auto" | "auto_delayed" | "manual" | "disabled" | "boot" | "system";

export interface ServiceInfo {
  name: string;
  display_name: string;
  description: string | null;
  state: ServiceState;
  state_label: string;
  start_type: ServiceStart | null;
  start_label: string;
  triggered: boolean;
  pid: number | null;
  binpath: string | null;
  exe: string | null;
  service_dll: string | null;
  file: string | null;
  file_exists: boolean;
  shared_process: boolean;
  account: string | null;
  per_user: boolean;
  template: string | null;
  dependencies: { name: string; kind: "service" | "group"; exists: boolean | null }[];
  dependents: string[];
  config_denied: boolean;
  publisher: string | null;
  file_description: string | null;
  signature: ProcessSignature;
  class: ServiceClass;
  class_label: string;
  role: string | null;
  confidence: "high" | "medium" | "low";
  provisional: boolean;
  flags: string[];
  evidence: string[];
  recommendation: string;
  change: { level: "blocked" | "not_recommended" | "evaluate" | "investigate"; reason: string; restore: string };
  running: { pid: number; memory_bytes: number | null; cpu_percent: number | null; shared_with: number } | null;
}

export interface ServiceList {
  items: ServiceInfo[];
  summary: {
    total: number;
    running: number;
    stopped: number;
    by_class: Record<ServiceClass, number>;
    class_labels: Record<ServiceClass, string>;
    by_start: Partial<Record<ServiceStart | "unknown", number>>;
    third_party_running: number;
    attention: number;
    per_user: number;
  };
  signatures_pending: number;
  denied: string[];
  collected_at: number;
  duration_ms: number;
  memory_note: string;
}

// ------------------------------------------------------------ armazenamento (2F)

export interface StorageVolume {
  mountpoint: string;
  label: string | null;
  fstype: string;
  total_bytes: number;
  used_bytes: number;
  free_bytes: number;
  percent_used: number;
  system: boolean;
  scan_state: string | null;
}

export interface ScanProgress {
  state: "none" | "running" | "done" | "cancelled" | "error";
  root?: string;
  files?: number;
  dirs?: number;
  bytes?: number;
  denied?: number;
  skipped_links?: number;
  cloud_only?: number;
  current?: string;
  error?: string | null;
  elapsed_s?: number;
  started_at?: number | null;
  finished_at?: number | null;
  summary?: {
    categories: { id: string; label: string; bytes: number }[];
    categories_available: boolean;
    types: { id: string; label: string; bytes: number; files: number; percent: number }[];
    large_files: { path: string; name: string; bytes: number; modified: string | null; type: string; type_label: string }[];
    large_threshold_bytes: number;
  };
}

export interface FolderItem {
  name: string;
  path: string | null;
  bytes: number;
  files: number | null;
  kind: "folder" | "group" | "files";
  category: string | null;
  has_children: boolean;
}

export interface FolderView {
  path: string;
  bytes: number;
  files: number;
  denied: number;
  category: string;
  items: FolderItem[];
  breadcrumbs: { name: string; path: string }[];
  category_labels: Record<string, string>;
}

export interface StorageHistory {
  scans: { id: number; finished_at: string; total_bytes: number; files: number }[];
  growth: { path: string; before_bytes: number | null; now_bytes: number; delta_bytes: number }[];
  compared: { id: number; finished_at: string }[];
  growth_min_bytes: number;
}

// ------------------------------------------------------------ análise completa (3A)

export type StepStatus = "pending" | "running" | "completed" | "partial" | "failed" | "skipped";
export type ScanState = "none" | "running" | "completed" | "partial" | "failed" | "cancelled";
export type FindingKind = "attention" | "opportunity" | "info";

export interface ScanStep {
  id: string;
  label?: string;
  status: StepStatus;
  duration_ms: number | null;
  error: string | null;
  detail?: string | null;
  summary: Record<string, unknown> | null;
  findings?: number;
}

export interface LiveScan {
  scan_id?: number;
  state: ScanState;
  options?: { include_storage?: boolean };
  started_at?: number;
  finished_at?: number | null;
  elapsed_s?: number;
  steps?: ScanStep[];
}

export interface ScanSummary {
  findings_by_kind: Partial<Record<FindingKind, number>>;
  findings: number;
  steps: Record<string, StepStatus>;
}

export interface ScanListItem {
  id: number;
  started_at: string;
  finished_at: string | null;
  status: Exclude<ScanState, "none">;
  options: { include_storage?: boolean };
  summary: ScanSummary | null;
  /** 5B: só análises com índice podem ser comparadas. */
  health_score?: number | null;
}

export interface Finding {
  id: number;
  module: string;
  target_type: string;
  target_id: string;
  classification: string;
  risk: "low" | "moderate" | "high" | "protected" | "unknown";
  confidence: "low" | "medium" | "high";
  evidence: string[];
  title: string;
  detail: string;
  kind: FindingKind;
  screen: string;
  [extra: string]: unknown;
}

export interface ScanDetail extends ScanListItem {
  system: { os?: string; version?: string; build?: string; cpu?: string; ram_bytes?: number; volumes?: { mountpoint: string; total_bytes: number; free_bytes: number }[] } | null;
  errors: { step: string; error: string }[];
  steps: ScanStep[];
  findings: Finding[];
  recommendations?: Recommendation[];
  health?: HealthIndex | null;
}

// ------------------------------------------------------------ recomendações e índice de saúde (3D)

export interface Recommendation {
  id: number;
  finding_id: number;
  module: string;
  target_id: string;
  action: string;
  reason: string;
  benefit: string;
  side_effects: string;
  reversible: boolean;
  reversal: string | null;
  requires_admin: boolean;
  priority: 1 | 2 | 3;
  priority_label: string;
  risk: "low" | "moderate" | "high" | "protected" | "unknown";
  confidence: "low" | "medium" | "high";
  evidence: string[];
  current_state: string;
  target_state: string;
  how: "app" | "manual";
  how_label: string;
  screen: string | null;
  title: string | null;
}

// ------------------------------------------------------------ histórico (5A)

export interface HistoryUndo {
  kind: "revert" | "quarantine" | null;
  available: boolean;
  reason: string;
  requires_admin?: boolean;
  changed?: boolean;
  reverted_at?: string;
}

export interface HistoryQuarantine {
  files: number;
  open: number;
  open_bytes: number;
  restored: number;
  purged: number;
  protected: boolean;
  expires_at: string | null;
}

export interface HistoryItem {
  operation_id: number;
  plan_id: number;
  source: string | null;
  source_label: string | null;
  operation_type: string;
  module: string;
  module_label: string;
  name: string | null;
  path: string | null;
  what: string | null;
  risk: "low" | "moderate" | "high";
  requires_admin: boolean;
  result: string;
  result_label: string;
  error: string | null;
  started_at: string;
  finished_at: string | null;
  authorized_at: string | null;
  estimated_bytes: number | null;
  measured_bytes: number | null;
  recommendation_id: number | null;
  quarantine: HistoryQuarantine | null;
  undo: HistoryUndo;
}

export interface HistoryList {
  items: HistoryItem[];
  offset: number;
  limit: number;
  total: number;
  totals: { success: number; failed: number; measured_bytes: number };
  facets: { modules: Record<string, string>; sources: Record<string, string>; results: Record<string, string>; types: string[] };
  admin: boolean;
}

export interface HistoryDetail extends HistoryItem {
  display: Record<string, unknown>;
  target: unknown;
  state_before: unknown;
  state_after: unknown;
  state_now?: unknown;
  backup: { id: number; kind: string; created_at: string; restored_at: string | null; original: unknown } | null;
  plan: { id: number; status: string; source: string | null; items: number };
  admin: boolean;
}

// ------------------------------------------------------------ otimização inteligente (4F-2)

export type OptimizeTier = "safe" | "custom" | "advanced";

export interface OptimizeCheck {
  /** ready: pode entrar no plano · resolved: já está como pretendido · gone: não existe mais · unavailable: bloqueado agora */
  status: "ready" | "resolved" | "gone" | "unavailable";
  reason?: string;
  risk?: "low" | "moderate" | "high";
  requires_admin?: boolean;
  reversible?: boolean;
  needs_phrase?: boolean;
  current?: string | null;
  technical?: {
    operation: string;
    target?: Record<string, unknown>;
    rules?: { id: string; label: string }[];
    path?: string | null;
    note?: string | null;
  };
}

export interface OptimizeAction extends Recommendation {
  scan_id: number;
  check: OptimizeCheck;
  applied: { plan_id: number; at: string | null } | null;
  tier: OptimizeTier | null;
  risk_now: Recommendation["risk"];
  reversible_now: boolean;
}

export interface OptimizeList {
  scan: { id: number; finished_at: string | null; status: string; age_days: number | null; stale: boolean } | null;
  actions: OptimizeAction[];
  manual: Recommendation[];
  stale_days: number;
}

export interface OptimizeCreateResult extends PlanCreateResult {
  rejected: (PlanRejected & { recommendation_id?: number })[];
  skipped: { recommendation_id: number; action?: string; reason: string }[];
}

export interface HealthDimension {
  id: string;
  label: string;
  max: number;
  penalty: number;
  evaluated: boolean;
  reason: string | null;
  items: { points: number; reason: string }[];
}

export interface HealthIndex {
  score: number;
  band: "good" | "fair" | "attention" | "critical";
  band_label: string;
  methodology_version: number;
  partial: boolean;
  not_evaluated: string[];
  dimensions: HealthDimension[];
  not_covered: string[];
}

// ------------------------------------------------------------ limpeza (3B, somente análise)

export type CleanupRisk = "low" | "moderate" | "high" | "protected";

export interface CleanupPath {
  path: string;
  files: number;
  bytes: number;
  recoverable_files: number;
  recoverable_bytes: number;
  oldest: string | null;
  newest: string | null;
  denied: number;
  skipped_links: number;
  cloud_only: number;
  access_denied: boolean;
}

export interface CleanupCategory {
  id: string;
  group: string;
  group_label: string;
  label: string;
  kind: "files" | "recycle_bin" | "info" | "do_cache";
  risk: CleanupRisk;
  confidence: "low" | "medium" | "high";
  criterion: string;
  recommendation: string;
  note: string | null;
  requires_admin: boolean;
  min_age_hours: number;
  counted: boolean;
  measured: boolean;
  files: number;
  bytes: number;
  recoverable_files: number;
  recoverable_bytes: number;
  oldest: string | null;
  newest: string | null;
  denied: number;
  found: boolean;
  paths: CleanupPath[];
  sample: { path: string; name: string; bytes: number; modified: string | null }[];
}

export interface CleanupResult {
  started_at: string | null;
  finished_at: string;
  recoverable_bytes: number;
  recoverable_files: number;
  by_risk: Partial<Record<CleanupRisk, number>>;
  info_bytes: number;
  denied: number;
  admin_needed: string[];
  categories: CleanupCategory[];
  groups: Record<string, string>;
}

export interface CleanupProgress {
  state: "none" | "running" | "done" | "cancelled" | "error";
  rules_done?: number;
  rules_total?: number;
  files?: number;
  bytes?: number;
  current?: string;
  error?: string | null;
  elapsed_s?: number;
  result?: CleanupResult;
}

// ------------------------------------------------------------ desempenho (3C, somente diagnóstico)

export interface PerfSample {
  t: number;
  cpu: number | null;
  cpu_max_core?: number | null;
  ram: number | null;
  available_bytes?: number;
  commit_pct?: number | null;
  disk: number | null;
  disk_queue?: number | null;
  pages_input?: number | null;
  top_cpu?: [string, number][];
  top_io?: [string, number][];
}

export interface PerfProcessRow {
  name: string;
  cpu_avg: number;
  cpu_max: number;
  memory_avg_bytes: number;
  memory_max_bytes: number;
  io_bps_avg: number;
  instances: number;
}

export interface PerfMeasurement {
  started_at: string | null;
  finished_at: string;
  duration_s: number;
  interval_s: number;
  period_s: number;
  samples: PerfSample[];
  logical_cpus: number;
  total_memory_bytes: number;
  processes: { by_cpu: PerfProcessRow[]; by_memory: PerfProcessRow[]; by_io: PerfProcessRow[]; memory_growth: unknown[] };
  unavailable: Record<string, string>;
  disk_kinds?: string[];
}

export interface Bottleneck {
  id: string;
  title: string;
  problem: string;
  evidence: string[];
  period: string;
  impact: "high" | "medium" | "low";
  impact_label: string;
  cause: string;
  recommendation: string;
  priority: 1 | 2 | 3;
  priority_label: string;
  confidence: "high" | "medium" | "low";
  kind: "attention" | "info";
  screen: string;
}

export interface PerfSystem {
  problems: { days: number; categories: { id: string; label: string; count: number; last: string | null; top?: { name: string; count: number }[] }[]; errors: string[] };
  boot: {
    source: "diagnostics" | "system_log" | null;
    official_reason: string | null;
    fast_startup: boolean | null;
    boots: { start: string | null; boot_s: number | null; main_path_s: number | null; post_boot_s: number | null }[];
    degraders: { name: string; kind: string; degradation_s: number | null; time: string | null }[];
    system_boots: { start: string; to_logon_s: number | null; type: number | null; type_label: string }[];
  };
  power: {
    plan: { scheme_name: string | null; mode: string | null; mode_label: string | null; error: string | null };
    battery: { present: boolean | null; percent?: number; plugged_in?: boolean | null; wear_percent?: number | null; cycles?: number | null; design_mwh?: number | null; full_mwh?: number | null; error: string | null };
  };
  volumes: { mountpoint: string; total_bytes: number; free_bytes: number }[];
  disk_kinds: string[];
}

export interface PerfReport {
  id?: number;
  source?: "manual" | "full_scan";
  measurement: PerfMeasurement | null;
  system: PerfSystem;
  bottlenecks: Bottleneck[];
}

export interface PerfProgress {
  state: "none" | "running" | "done" | "cancelled" | "error";
  duration_s?: number;
  elapsed_s?: number;
  samples?: number;
  error?: string | null;
  source?: "manual" | "full_scan";
  recent?: { t: number; cpu: number | null; ram: number | null; disk: number | null }[];
  report?: PerfReport | null;
}

export interface PerfRun {
  id: number;
  started_at: string;
  finished_at: string;
  duration_s: number;
  source: "manual" | "full_scan";
  summary: { cpu_avg: number | null; ram_avg: number | null; disk_avg: number | null; samples: number; attention: number; info: number };
}

// ------------------------------------------------------------ planos e dupla confirmação (4A/4B)

export type PlanRisk = "low" | "moderate" | "high";
export type OperationResult = "running" | "success" | "failed" | "skipped_changed" | "skipped_blocked" | "cancelled";

/** Exatamente o que a revisão final mostra (gravado no plano e coberto pelo hash). */
export interface PlanDisplay {
  name?: string;
  group?: string | null;
  path?: string | null;
  size_bytes?: number;
  files?: number;
  eligible_files?: number | null;
  eligible_bytes?: number | null;
  what?: string;
  effects?: string | null;
  note?: string | null;
  warning?: string;
  reversal?: string;
  expired?: boolean;
}

export interface PlanOperation {
  id: number;
  result: OperationResult;
  error: string | null;
  bytes: number | null;
  started_at: string;
  finished_at: string | null;
  state_after: Record<string, unknown> | null;
}

export interface PlanItem {
  id: number;
  position: number;
  operation_type: string;
  target: Record<string, unknown>;
  risk: PlanRisk;
  requires_admin: boolean;
  needs_phrase: boolean;
  confirm_phrase: string | null;
  display: PlanDisplay;
  recommendation_id: number | null;
  operation: PlanOperation | null;
}

export interface PlanRejected {
  index: number;
  operation_type: string | null;
  reason: string;
  display: PlanDisplay;
}

export type PlanState = "draft" | "expired" | "authorized" | "executing" | "done" | "partial" | "failed" | "cancelled";

export interface Plan {
  id: number;
  created_at: string;
  status: PlanState;
  source: string;
  content_hash: string;
  items: PlanItem[];
  rejected: PlanRejected[];
  estimated_bytes: number;
  requires_admin: number;
  needs_phrase: number[];
  authorized_at: string | null;
  finished_at: string | null;
  draft_expires_at: string;
}

export interface PlanCreateResult {
  plan: Plan | null;
  rejected: PlanRejected[];
  message?: string;
}

export interface PlanStatus extends Plan {
  running: boolean;
  current_item: number | null;
  done: number;
  total: number;
  results: Partial<Record<OperationResult, number>>;
  cancel_requested: boolean;
  /** 4D-1: processo de administrador (UAC) */
  elevation: "waiting" | "running" | "done" | "denied" | "failed" | null;
}

// ------------------------------------------------------------ quarentena (4B)

export interface QuarantineGroup {
  operation_id: number;
  plan_id: number;
  label: string;
  path: string | null;
  files: number;
  bytes: number;
  created_at: string;
  expires_at: string;
  expired: boolean;
  /** 4D-2: veio de uma pasta protegida do Windows: restaurar ou excluir pede o UAC */
  requires_admin: boolean;
}

export interface QuarantineSummary {
  groups: QuarantineGroup[];
  files: number;
  bytes: number;
  expired_groups: number;
  expired_files: number;
  expired_bytes: number;
  retention_days: number;
}

export interface RestoreGroupResult {
  operation_id: number;
  restored: number;
  conflicts: number;
  failed: number;
  errors: string[];
}

// ------------------------------------------------------------ alterações recentes (4D-1)

export interface RecentOperation {
  operation_id: number;
  operation_type: string;
  finished_at: string;
  target: Record<string, unknown>;
  display: PlanDisplay;
  original: Record<string, unknown>;
  state_after: Record<string, unknown> | null;
  requires_admin: boolean;
}

/* ---------- Etapa 5B: comparação de análises e exportação ---------- */

export type ExportFormat = "html" | "pdf";
export interface ExportResult { saved: string | null; cancelled: boolean; bytes?: number; format?: ExportFormat }

export interface ComparisonFinding {
  module: string;
  target_type: string;
  target_id: string;
  title: string | null;
  detail: string | null;
  kind: FindingKind;
  classification: string;
  kind_before?: FindingKind;
}

export interface ComparisonDimension {
  id: string;
  label: string;
  max: number;
  before_penalty: number | null;
  after_penalty: number;
  before_evaluated: boolean;
  after_evaluated: boolean;
  /** positivo = perdeu menos pontos (melhorou) */
  change: number | null;
  before_reasons: string[];
  after_reasons: string[];
}

export interface ComparisonMetric {
  id: string;
  label: string;
  unit: "bytes" | "count" | "percent";
  before: number | null;
  after: number | null;
  change: number | null;
  trend: "better" | "worse" | null;
  note: string | null;
}

export interface ScanComparison {
  before: { id: number; started_at: string; status: string };
  after: { id: number; started_at: string; status: string };
  health: {
    before: number; after: number; change: number;
    before_band: HealthIndex["band"]; before_band_label: string; after_band: HealthIndex["band"]; after_band_label: string;
    dimensions: ComparisonDimension[];
  };
  findings: { new: ComparisonFinding[]; resolved: ComparisonFinding[]; persisting: ComparisonFinding[] };
  metrics: ComparisonMetric[];
  warnings: string[];
  note: string;
}

/* ---------- Etapa D-1: Drivers ---------- */

export type DriverStatus = "missing" | "problem" | "restart" | "disabled";

export interface DriverIssue {
  id: string;
  name: string;
  class: string;
  class_label: string;
  status: DriverStatus;
  status_label: string;
  severity: "high" | "medium" | "low";
  severity_label: string;
  code: number;
  reason: string;
  effects: string[];
  error_hint: string | null;
  advice: string;
  support: { key: string; label: string }[];
  evidence: string[];
  hardware_id: string | null;
  manufacturer: string | null;
  virtual: boolean;
}

export interface DriverList {
  items: DriverIssue[];
  summary: { checked: number } & Record<DriverStatus, number>;
  computer: { manufacturer: string | null; model: string | null; bios: string | null };
  collected_at: number;
  duration_ms: number;
}

export interface DriverUpdate {
  id: string;
  name: string;
  status: "outdated" | "offered";
  class: string;
  class_label: string;
  provider: string | null;
  installed_version: string | null;
  installed_date: string | null;
  available_version: string | null;
  available_date: string | null;
  size_bytes: number | null;
  components: string[];
  effect: string | null;
  note: string | null;
}

/** Última busca no Windows Update (D-2): `result` só existe em "done". */
export interface DriverCheck {
  state: "idle" | "running" | "done" | "error";
  started_at: number | null;
  finished_at: number | null;
  error: string | null;
  result: {
    items: DriverUpdate[];
    summary: { outdated: number; offered: number };
    video_cards: { name: string; version: string; date: string | null; support: { key: string; label: string } }[];
    partial: boolean;
  } | null;
}

/** Componentes que programas exigem para abrir (D-3). */
export interface RuntimeItem {
  id: string;
  name: string;
  status: "missing" | "incomplete" | "optional" | "installed";
  status_label: string;
  version: string | null;
  used_by: string;
  effect: string;
  error: string;
  advice: string;
  note: string | null;
  evidence: string[];
  link: { key: string; label: string };
}

export interface RuntimeList {
  items: RuntimeItem[];
  summary: Record<RuntimeItem["status"], number>;
}

/* ---------- Etapa 5C: Configurações ---------- */

export interface AppInfo {
  data_dir: string;
  database_bytes: number;
  quarantine_bytes: number;
  quarantine_files: number;
  logs_bytes: number;
  engine: string;
  python: string;
  frozen: boolean;
  schema_version: number;
  health_methodology: number;
}

export interface RetentionResult { days: number; plans: number; operations: number }
