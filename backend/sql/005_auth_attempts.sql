-- 005_auth_attempts.sql — счётчики неудачных входов и регистраций в БД (RM-04).
-- Раньше счётчики жили в памяти процесса: сбрасывались при перезапуске и не работали при нескольких процессах.
-- key — HMAC от «вида:значения» (IP, почта), поэтому ни почты, ни IP в таблице нет. Таблица не относится к студии: без RLS.
CREATE TABLE IF NOT EXISTS auth_attempts (
  key text        NOT NULL CHECK (length(key) BETWEEN 16 AND 64),
  at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS auth_attempts_key_idx ON auth_attempts (key, at);
CREATE INDEX IF NOT EXISTS auth_attempts_at_idx ON auth_attempts (at);
GRANT SELECT, INSERT, DELETE ON auth_attempts TO crm_app;
