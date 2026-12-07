-- Processo elevado (Etapa 4D-1).
-- Um código de uso único por execução elevada: só o hash fica aqui; o código vai na linha de comando do
-- processo elevado. kind = 'plan' (itens de administrador de um plano) ou 'revert' (reverter uma operação).
-- cancel_requested: o app pede o cancelamento; o processo elevado confere entre um item e outro.
-- result_json: resumo gravado pelo processo elevado ao terminar (ou o motivo da recusa).
CREATE TABLE elevation_tokens (
    token_hash        TEXT PRIMARY KEY,
    kind              TEXT NOT NULL,
    ref_id            INTEGER NOT NULL,
    created_at        TEXT NOT NULL,
    expires_at        TEXT NOT NULL,
    used_at           TEXT,
    finished_at       TEXT,
    cancel_requested  INTEGER NOT NULL DEFAULT 0,
    result_json       TEXT
);
CREATE INDEX idx_elevation_ref ON elevation_tokens(kind, ref_id);
