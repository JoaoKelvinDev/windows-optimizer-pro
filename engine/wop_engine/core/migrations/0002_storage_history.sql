-- Histórico de análises de armazenamento (Etapa 2F): permite apontar pastas com crescimento elevado.
CREATE TABLE storage_scans (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    root          TEXT NOT NULL,
    started_at    TEXT NOT NULL,
    finished_at   TEXT NOT NULL,
    total_bytes   INTEGER NOT NULL,
    files         INTEGER NOT NULL,
    dirs          INTEGER NOT NULL,
    denied        INTEGER NOT NULL
);
CREATE INDEX idx_storage_scans_root ON storage_scans(root, finished_at);

CREATE TABLE storage_folder_sizes (
    scan_id     INTEGER NOT NULL REFERENCES storage_scans(id) ON DELETE CASCADE,
    path        TEXT NOT NULL,
    size_bytes  INTEGER NOT NULL,
    PRIMARY KEY (scan_id, path)
);
