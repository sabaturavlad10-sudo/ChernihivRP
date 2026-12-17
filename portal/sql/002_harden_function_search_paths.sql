alter function eh.immutable_log() set search_path = pg_catalog, eh, pg_temp;
alter function eh.credit(bigint, bigint, text, text) set search_path = pg_catalog, eh, pg_temp;
alter function public.eh_api(bigint, text, jsonb) set search_path = pg_catalog, eh, pg_temp;
revoke execute on all functions in schema eh from public, anon, authenticated, service_role;
