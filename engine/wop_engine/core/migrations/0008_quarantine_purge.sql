-- Limpeza com quarentena (Etapa 4B).
-- purged_at: o arquivo foi excluído definitivamente ao esvaziar a quarentena (operação com dupla confirmação).
ALTER TABLE quarantine_items ADD COLUMN purged_at TEXT;
CREATE INDEX idx_quarantine_open ON quarantine_items(restored_at, purged_at);
