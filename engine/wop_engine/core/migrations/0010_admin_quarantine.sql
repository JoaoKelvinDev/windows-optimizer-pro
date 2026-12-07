-- Etapa 4D-2: itens de administrador na limpeza.
-- protected_origin = 1: o arquivo veio de uma pasta protegida do Windows (ex.: C:\Windows\Temp). Ele mantém as
-- permissões originais na quarentena, então restaurar ou excluir definitivamente também exige administrador (UAC).
ALTER TABLE quarantine_items ADD COLUMN protected_origin INTEGER NOT NULL DEFAULT 0;
-- Parâmetros da execução elevada (ex.: {"keep_both": true} ao restaurar da quarentena).
ALTER TABLE elevation_tokens ADD COLUMN params_json TEXT;
