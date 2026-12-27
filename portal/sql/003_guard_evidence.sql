-- Keep this bucket private even if broader Storage policies are added later.
create policy eh_private_evidence on storage.objects as restrictive
for all to anon, authenticated
using (bucket_id is distinct from 'eh-evidence')
with check (bucket_id is distinct from 'eh-evidence');

-- Block implicit grants for future objects created by this migration role.
alter default privileges in schema eh revoke all on tables from public, anon, authenticated, service_role;
alter default privileges in schema eh revoke all on sequences from public, anon, authenticated, service_role;
revoke all on all sequences in schema eh from public, anon, authenticated, service_role;

-- Block accidental re-binding of a verified identity by application SQL.
create function eh.protect_identity() returns trigger
language plpgsql set search_path = pg_catalog, pg_temp as $$
begin
  if old.id is distinct from new.id or
    (old.roblox is not null and old.roblox is distinct from new.roblox) then
    raise exception 'Verified identity cannot be reassigned';
  end if;
  return new;
end $$;
revoke execute on function eh.protect_identity() from public, anon, authenticated, service_role;
create trigger immutable_verified_identity before update of id,roblox on eh.users
for each row execute function eh.protect_identity();
