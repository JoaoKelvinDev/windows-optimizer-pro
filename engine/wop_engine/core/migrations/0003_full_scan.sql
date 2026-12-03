-- Análise completa (Etapa 3A): resumo por etapa, opções e resumo geral da análise.
ALTER TABLE scan_modules ADD COLUMN summary_json TEXT;
ALTER TABLE scans ADD COLUMN options_json TEXT;
ALTER TABLE scans ADD COLUMN summary_json TEXT;
CREATE INDEX idx_scans_started ON scans(started_at);
