-- 006_demo_reset.sql — ежедневный сброс демо-студии (RM-05, шаг 1).
-- Демо-студию открывают все желающие; за день в ней копятся чужие правки и данные.
-- Первый демо-вход после полуночи (по времени студии) удаляет вчерашнюю демо-студию, и она создаётся заново.
-- Функция удаляет только студию с is_demo = true; роль приложения сама удалять студии не может.
CREATE OR REPLACE FUNCTION reset_demo_if_stale(p_tz_offset_hours int) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE n int;
BEGIN
  DELETE FROM tenants
   WHERE is_demo
     AND (created_at + make_interval(hours => p_tz_offset_hours))::date < (now() + make_interval(hours => p_tz_offset_hours))::date;
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n > 0;
END $$;
REVOKE ALL ON FUNCTION reset_demo_if_stale(int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION reset_demo_if_stale(int) TO crm_app;
