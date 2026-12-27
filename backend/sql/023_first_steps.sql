-- PRD-6 «Первые шаги новой студии». Идемпотентно.
-- 1) Одноразовые ссылки: приглашение сотрудника (72 ч) и сброс пароля (24 ч). В базе только SHA-256 токена.
-- 2) users.pw_ver: номер пароля в токене входа; после смены или сброса старые входы перестают работать.
-- 3) Чек-лист «Первые шаги»: скрыт ли, какие шаги уже отмечены в событиях.
CREATE TABLE IF NOT EXISTS user_tokens (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  kind        text NOT NULL CHECK (kind IN ('invite', 'reset')),
  token_hash  text NOT NULL UNIQUE CHECK (length(token_hash) = 64),
  role        text CHECK (role IN ('manager', 'florist', 'director')),
  user_id     uuid,
  created_by  uuid,
  created_at  timestamptz NOT NULL DEFAULT now(),
  expires_at  timestamptz NOT NULL,
  used_at     timestamptz,
  used_by     uuid,
  revoked_at  timestamptz,
  CHECK ((kind = 'invite' AND role IS NOT NULL) OR (kind = 'reset' AND user_id IS NOT NULL)),
  FOREIGN KEY (tenant_id, user_id) REFERENCES users (tenant_id, id)
);
CREATE INDEX IF NOT EXISTS user_tokens_tenant_idx ON user_tokens (tenant_id, kind, created_at DESC);
ALTER TABLE user_tokens ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON user_tokens;
CREATE POLICY tenant_isolation ON user_tokens FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant());
GRANT SELECT, INSERT ON user_tokens TO crm_app;
GRANT UPDATE (revoked_at) ON user_tokens TO crm_app;  -- отзыв; погасить ссылку можно только функциями ниже

ALTER TABLE users ADD COLUMN IF NOT EXISTS pw_changed_at timestamptz;
ALTER TABLE users ADD COLUMN IF NOT EXISTS pw_ver int NOT NULL DEFAULT 0;

ALTER TABLE tenants ADD COLUMN IF NOT EXISTS first_steps_hidden boolean NOT NULL DEFAULT false;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS first_steps_seen text[] NOT NULL DEFAULT '{}';
-- у студий, которые уже работали до этого выпуска, чек-лист не появляется
UPDATE tenants SET first_steps_hidden = true
 WHERE NOT first_steps_hidden AND created_at < now() - interval '1 day';

-- Ссылка без входа в систему: функции владельца находят студию по хэшу и проверяют срок.
CREATE OR REPLACE FUNCTION token_peek(p_hash text)
RETURNS TABLE (kind text, role text, studio text, user_name text, user_email text, expires_at timestamptz)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT k.kind, k.role, t.name, u.name, u.email, k.expires_at
  FROM user_tokens k JOIN tenants t ON t.id = k.tenant_id
  LEFT JOIN users u ON u.tenant_id = k.tenant_id AND u.id = k.user_id
  WHERE k.token_hash = p_hash AND k.used_at IS NULL AND k.revoked_at IS NULL AND k.expires_at > now()
    AND (k.kind = 'invite' OR u.active)
$$;

-- Принять приглашение: создаёт сотрудника и гасит ссылку в одной транзакции (повтор — пусто).
CREATE OR REPLACE FUNCTION token_accept_invite(p_hash text, p_email text, p_name text, p_pw_hash text)
RETURNS TABLE (tenant_id uuid, user_id uuid, role text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE k user_tokens; u uuid;
BEGIN
  SELECT * INTO k FROM user_tokens x WHERE x.token_hash = p_hash AND x.kind = 'invite'
     AND x.used_at IS NULL AND x.revoked_at IS NULL AND x.expires_at > now() FOR UPDATE;
  IF NOT FOUND THEN RETURN; END IF;
  INSERT INTO users (tenant_id, email, name, role, pw_hash) VALUES (k.tenant_id, lower(p_email), p_name, k.role, p_pw_hash) RETURNING id INTO u;
  UPDATE user_tokens SET used_at = now(), used_by = u WHERE id = k.id;
  RETURN QUERY SELECT k.tenant_id, u, k.role;
END $$;

-- Сбросить пароль по ссылке: новый хэш, отметка смены (старые входы гаснут), ссылка гаснет.
CREATE OR REPLACE FUNCTION token_reset_password(p_hash text, p_pw_hash text)
RETURNS TABLE (tenant_id uuid, user_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE k user_tokens;
BEGIN
  SELECT * INTO k FROM user_tokens x WHERE x.token_hash = p_hash AND x.kind = 'reset'
     AND x.used_at IS NULL AND x.revoked_at IS NULL AND x.expires_at > now() FOR UPDATE;
  IF NOT FOUND THEN RETURN; END IF;
  UPDATE users SET pw_hash = p_pw_hash, pw_changed_at = now(), pw_ver = pw_ver + 1 WHERE id = k.user_id AND users.tenant_id = k.tenant_id AND active;
  IF NOT FOUND THEN RETURN; END IF;
  UPDATE user_tokens SET used_at = now(), used_by = k.user_id WHERE id = k.id;
  RETURN QUERY SELECT k.tenant_id, k.user_id;
END $$;

REVOKE ALL ON FUNCTION token_peek(text), token_accept_invite(text, text, text, text), token_reset_password(text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION token_peek(text), token_accept_invite(text, text, text, text), token_reset_password(text, text) TO crm_app;
