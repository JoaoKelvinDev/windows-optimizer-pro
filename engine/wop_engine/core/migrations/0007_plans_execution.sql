-- Autorização e execução (Etapa 4A).
-- plans.source: módulo que criou o plano; rejected_json: itens recusados na 1ª confirmação, com motivo;
-- token_used_at: o token de execução é de uso único.
-- plan_items.display_json: exatamente o que a revisão final mostra (entra no hash do plano);
-- position: ordem de exibição e de execução.
ALTER TABLE plans ADD COLUMN source TEXT;
ALTER TABLE plans ADD COLUMN rejected_json TEXT;
ALTER TABLE plans ADD COLUMN token_used_at TEXT;
ALTER TABLE plan_items ADD COLUMN display_json TEXT;
ALTER TABLE plan_items ADD COLUMN position INTEGER;
