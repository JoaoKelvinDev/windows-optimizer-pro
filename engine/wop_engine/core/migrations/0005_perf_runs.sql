-- Medições de desempenho (Etapa 3C): amostras, processos, eventos, energia e gargalos. Guarda as 10 últimas.
CREATE TABLE perf_runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT NOT NULL,
    finished_at   TEXT NOT NULL,
    duration_s    REAL NOT NULL,
    source        TEXT NOT NULL CHECK (source IN ('manual', 'full_scan')),
    summary_json  TEXT NOT NULL,
    report_json   TEXT NOT NULL
);
CREATE INDEX idx_perf_runs_finished ON perf_runs(finished_at);
