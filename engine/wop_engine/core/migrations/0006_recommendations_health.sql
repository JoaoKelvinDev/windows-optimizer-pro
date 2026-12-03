-- Recomendações e índice de saúde (Etapa 3D).
-- data_json guarda os campos da recomendação além das colunas originais: título, evidências, risco,
-- estado atual/pretendido, como será feito e a fase em que poderá ser executada.
ALTER TABLE recommendations ADD COLUMN data_json TEXT;
ALTER TABLE scans ADD COLUMN health_json TEXT;
