-- Análise de limpeza (Etapa 3B): resultado por categoria, sem excluir nada. Guarda as 10 últimas.
CREATE TABLE cleanup_scans (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at         TEXT NOT NULL,
    finished_at        TEXT NOT NULL,
    recoverable_bytes  INTEGER NOT NULL,
    low_risk_bytes     INTEGER NOT NULL,
    result_json        TEXT NOT NULL
);
CREATE INDEX idx_cleanup_scans_finished ON cleanup_scans(finished_at);
