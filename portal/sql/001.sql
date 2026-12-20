begin;
create schema eh;
revoke all on schema eh from public,anon,authenticated,service_role;
set local search_path=eh,pg_catalog;

create table factions(id serial primary key,name text unique not null check(length(trim(name)) between 2 and 60),rate bigint not null check(rate between 0 and 100000000),active boolean default true);
insert into factions(name,rate) values ('СБУ',200000),('НПУ',150000),('ДБР',190000),('ДСНС',140000),('СУД',220000),('АДВОКАТ',160000),('ПРОКУРАТУРА',200000);
create table users(id bigint primary key, roblox bigint unique,nick text, avatar text, faction int references factions,
 role text not null default 'player' check(role in ('player','leader','admin','owner','accountant')),
 blocked boolean default false, balance bigint not null default 0 check(balance>=0));
create table challenges(uid bigint primary key references users,rid bigint, digest text unique,expires timestamptz);
create table treasury(id int primary key check(id=1),cash bigint not null check(cash>=0),epoch timestamptz not null);
insert into treasury values(1,0,date_trunc('hour',now()));
create table shifts(id serial primary key,uid bigint not null references users,faction int references factions,rate bigint,started timestamptz default now(),ended timestamptz,
 status text default 'active',proof text,note text,checked timestamptz, warned boolean default false,
 check(ended between started and started+interval '12 hours'));
create unique index active_shift on shifts(uid) where status='active';
create table presence(id bigserial primary key,shift int references shifts,result text,ts timestamptz default now());
create table reports(id serial primary key,uid bigint references users,faction int references factions,minutes int not null check(minutes between 1 and 11520),description text not null check(length(description)>=10),proof text not null,status text default 'pending',note text,ts timestamptz default now());
create table withdrawals(id serial primary key,uid bigint not null references users,amount bigint not null check(amount>=1500000),status text default 'pending' check(status in ('pending','approved','paid','rejected')),note text,ts timestamptz default now(),paid_at timestamptz,operator bigint references users);
create unique index single_request on withdrawals(uid) where status in ('pending','approved');
create table ledger(id bigserial primary key,uid bigint references users,amount bigint not null,reason text,ref text unique,ts timestamptz default now());
create table audit(id bigserial primary key,actor bigint,action text,data jsonb,ts timestamptz default now());
create table jobs(id bigserial primary key,uid bigint,msg text, retry timestamptz default now(),sent boolean default false);
create table requests(uid bigint,key uuid,primary key(uid,key));
create table cycles(id int primary key,closed timestamptz default now());
create table awards(shift int references shifts,cycle int,seconds int,primary key(shift,cycle));
create index on ledger(uid,ts desc);
create index on shifts(uid,started desc);
create index on reports(uid,ts desc);
create index on jobs(retry) where not sent;
do $$ declare t text; begin
 for t in select tablename from pg_tables where schemaname='eh' loop
 execute format('alter table eh.%I enable row level security',t);
 execute format('revoke all on eh.%I from public,anon,authenticated,service_role',t);
 execute format('create policy closed on eh.%I as restrictive for all to anon,authenticated using(false) with check(false)',t);
 end loop;
end $$;
create function immutable_log() returns trigger language plpgsql as $$begin raise exception 'immutable';end$$;
create trigger immutable before delete or update or truncate on audit for each statement execute function immutable_log();
create trigger immutable before delete or update or truncate on ledger for each statement execute function immutable_log();

create view wallets as select u.*,balance-coalesce((select amount from withdrawals where uid=u.id and status in ('pending','approved')),0) available from users u;
create view budget as select cash, cash-coalesce((select sum(amount) from withdrawals where status='approved'),0) free,epoch from treasury;
create function credit(who bigint,n bigint,why text,k text) returns void language plpgsql as $$
begin
 perform 1 from users where id=who for update;
 if not exists(select from wallets where id=who and available+n>=0) then raise exception 'Недостаточно средств';end if;
 insert into ledger(uid,amount,reason,ref) values(who,n,why,k);
 update users set balance=balance+n where id=who;
 insert into jobs(uid,msg) values(who,why||' · '||(n/100.0)::numeric(20,2)||' €');
end$$;

create function public.eh_api(actor bigint,op text,p jsonb) returns jsonb
language plpgsql security definer set search_path=pg_catalog,eh as $$
declare
 u wallets%rowtype; w withdrawals%rowtype; s shifts%rowtype; r reports%rowtype;
 i int:=(p->>'id')::int; n bigint:=(p->>'amount')::bigint; target bigint:=(p->>'target')::bigint;
 note text:=trim(p->>'note'); proof text:=p->>'proof'; decision text:=p->>'decision';
 admin boolean; finance boolean; review boolean; start_at timestamptz; cycle int; outbox jsonb; part record;
begin
 select epoch into start_at from treasury;
 cycle:=floor(extract(epoch from now()-start_at)/691200);
 if actor=0 then
  if op='tick' then
   if not pg_try_advisory_xact_lock(7611234) then return '{}'::jsonb;end if;
   insert into jobs(uid,msg) select uid,'Смена длится 11 ч 30 мин. Завершите её и приложите доказательства.' from shifts where status='active' and not warned and started<=now()-interval '690 minutes';
   update shifts set warned=true where status='active' and not warned and started<=now()-interval '690 minutes';
   with closed as (update shifts set status='evidence',ended=started+interval '12 hours' where status='active' and started<=now()-interval '12 hours' returning uid) insert into jobs(uid,msg) select uid,'Смена закрыта через 12 часов. Добавьте скриншот в разделе смен.' from closed;
   if cycle>0 then
    insert into cycles(id) values(cycle-1) on conflict do nothing;
    if found then
     insert into jobs(uid,msg) select id,'Цикл завершён. Подтверждённое время поступит на баланс, поздние одобрения будут обработаны отдельно.' from users where roblox is not null and not blocked;
    end if;
   end if;
   for part in
    select a.id,a.uid,a.rate,g.c,
      floor(extract(epoch from least(a.ended,start_at+(g.c+1)*interval '192 hours')-
        greatest(a.started,start_at+g.c*interval '192 hours')))::int seconds
    from shifts a cross join lateral generate_series(
      floor(extract(epoch from a.started-start_at)/691200)::int,
      least(cycle-1,floor(extract(epoch from a.ended-start_at)/691200)::int)
    ) g(c)
    where a.status='approved' and not exists(select from awards where shift=a.id and awards.cycle=g.c)
    order by a.uid limit 200
   loop
     insert into awards values(part.id,part.c,part.seconds);
     perform credit(part.uid,round(part.seconds*part.rate::numeric/3600)::bigint,'Расчёт за смену №'||part.id,'shift:'||part.id||':'||part.c);
   end loop;
   with picked as (select id from jobs where not sent and retry<=now() order by id limit 25 for update skip locked),
   claimed as (update jobs set retry=now()+interval '3 minutes' where id in(select id from picked) returning *)
   select jsonb_build_object('jobs',(select jsonb_agg(c) from claimed c),'online',(select jsonb_agg(q) from
    (select a.id,b.roblox from shifts a join users b on a.uid=b.id where a.status='active' and (checked is null or checked<now()-interval '5 minutes') order by checked nulls first limit 50)q)) into outbox;
   return outbox;
  elsif op='sent' then update jobs set sent=true where id=i;
  elsif op='presence' then
   insert into presence(shift,result) values(i,note);
   update shifts set checked=now() where id=i;
   if note='offline' and (select count(*) from (select result from presence where shift=i order by id desc limit 3)x where result='offline')=3
   and not exists(select from jobs where uid=(select uid from shifts where id=i) and msg like 'Roblox%' and retry>now()-interval '30 minutes') then
    insert into jobs(uid,msg) select uid,'Roblox сообщает об отсутствии в игре. Проверьте смену.' from shifts where id=i;
   end if;
  else raise exception 'worker';end if;
  return '{}'::jsonb;
 end if;
 if actor is null or actor<=0 then raise exception 'auth';end if;
 insert into users(id) values(actor) on conflict do nothing;
 if op<>'state' then perform 1 from users where id=actor for update;end if;
 select * into strict u from wallets where id=actor and not blocked;
 admin:=u.role in ('admin','owner'); finance:=admin or u.role='accountant';review:=admin or u.role='leader';
 if op='state' then
  if u.roblox is null then return '{"verify":true}'::jsonb;end if;
  return jsonb_build_object(
   'me',to_jsonb(u),'end',start_at+(cycle+1)*interval '192 hours','now',now(),
   'forecast',(select sum(round(floor(extract(epoch from ended-greatest(started,start_at+cycle*interval '192 hours')))*rate/3600)) from shifts where uid=actor and status='approved' and ended>start_at+cycle*interval '192 hours'),
   'factions',(select jsonb_agg(f order by id) from factions f where active),
   'shifts',(select jsonb_agg(q) from (select * from shifts where uid=actor order by id desc limit 30)q),
   'reports',(select jsonb_agg(q) from (select * from reports where uid=actor order by id desc limit 30)q),
   'history',(select jsonb_agg(q) from (select * from ledger where uid=actor order by id desc limit 50)q),
   'requests',(select jsonb_agg(q) from (select * from withdrawals where uid=actor order by id desc limit 30)q),
   'top',(select jsonb_agg(q) from (select b.nick,sum(extract(epoch from a.ended-greatest(a.started,start_at+cycle*interval '192 hours'))) seconds from shifts a join users b on b.id=a.uid where a.status='approved' and a.ended>start_at+cycle*interval '192 hours' group by b.nick order by seconds desc)q),
   'queue',case when finance then (select jsonb_agg(q) from (select a.*,b.nick from withdrawals a join users b on b.id=a.uid where status in ('pending','approved') order by a.id)q) end,
   'work',case when review then (select jsonb_agg(q) from (select a.*,b.nick,exists(select from shifts z where z.proof=a.proof and z.id<>a.id) repeated,(select count(*) from presence where shift=a.id and result='offline') offline from shifts a join users b on b.id=a.uid where status='pending' and (admin or a.faction=u.faction))q) end,
   'inbox',case when review then (select jsonb_agg(q) from (select a.*,b.nick from reports a join users b on b.id=a.uid where status='pending' and (admin or a.faction=u.faction))q) end,
   'budget',case when finance then (select to_jsonb(b) from budget b) || jsonb_build_object('total',(select sum(balance) from users),'paid',(select sum(amount) from withdrawals where paid_at>=start_at+cycle*interval '192 hours')) end,
   'audit',case when admin then (select jsonb_agg(q) from (select * from audit order by id desc limit 100)q) end);
 end if;
 if op='challenge' and u.roblox is null then
  insert into challenges values(actor,target,note,now()+interval '15 minutes') on conflict(uid) do update set rid=excluded.rid,digest=excluded.digest,expires=excluded.expires;
  return '{}'::jsonb;
 elsif op='lookup' then return (select to_jsonb(c) from challenges c where uid=actor and expires>now());
 elsif op='verify' and u.roblox is null then
  delete from challenges where uid=actor and rid=target and digest=note and expires>now();
  if not found then raise exception 'Код устарел';end if;
  update users set roblox=target,nick=p->>'name',avatar=p->>'avatar' where id=actor;
 elsif u.roblox is null then raise exception 'verification';
 else
  insert into requests values(actor,(p->>'key')::uuid) on conflict do nothing;
  if not found then return '{}'::jsonb;end if;
  if op in ('stop','report') and coalesce(proof,'') !~ '^https://[^[:space:]]+$' then raise exception 'Нужна HTTPS-ссылка';end if;
  case
   when op='start' then
    insert into shifts(uid,faction,rate) select actor,id,rate from factions where id=u.faction and active;
    if not found then raise exception 'Обратитесь к администратору для назначения фракции';end if;
   when op='stop' then
    update shifts set ended=least(now(),started+interval '12 hours'),proof=proof_input.value,status='pending'
     from (select p->>'proof' as value)proof_input where id=i and uid=actor and status in ('active','evidence');
    if not found then raise exception 'Смена закрыта';end if;
   when op='report' and exists(select from factions where id=u.faction and active) then
    insert into reports(uid,faction,minutes,description,proof) values(actor,u.faction,(p->>'minutes')::int,note,proof);
   when op='withdraw' and n>=1500000 and u.available>=n then
    insert into withdrawals(uid,amount) values(actor,n) returning id into i;
   when op='process' and finance then
    select * into strict w from withdrawals where id=i and uid<>actor for update;
    perform 1 from users where id=w.uid for update;
    perform 1 from treasury for update;
    if decision='approved' and w.status='pending' and (select free from budget)>=w.amount then
     update withdrawals set status='approved',operator=actor where id=i;
    elsif decision='paid' and w.status='approved' and w.operator=actor then
     update withdrawals set status='paid',paid_at=now() where id=i;
     perform credit(w.uid,-w.amount,'Выдано в игре','withdraw:'||i);
     update treasury set cash=cash-w.amount;
    elsif decision='rejected' and coalesce(note,'')<>'' and (w.status='pending' or (w.status='approved' and w.operator=actor)) then
     update withdrawals set status='rejected',note=p->>'note' where id=i;
    else raise exception 'Проверьте статус, исполнителя и казну';end if;
    insert into jobs(uid,msg) values(w.uid,'Вывод №'||i||' · '||decision||' '||coalesce(note,''));
    p:=p||jsonb_build_object('target',w.uid,'amount',w.amount);
   when op in ('review','check') and review and decision in ('approved','rejected') and (decision='approved' or coalesce(note,'')<>'') then
    if op='review' then
     update reports set status=decision,note=p->>'note' where id=i and uid<>actor and status='pending' and (admin or faction=u.faction) returning * into strict r;
     target:=r.uid;
     if decision='approved' and n>0 then
      if not admin then raise exception 'Нет прав на премию';end if;
      perform credit(target,n,'Премия за отчёт','report:'||i);
     end if;
    else
     update shifts set status=decision,note=p->>'note' where id=i and uid<>actor and status='pending' and shifts.proof is not null and (admin or faction=u.faction) returning uid into strict target;
    end if;
    insert into jobs(uid,msg) values(target,case when op='review' then 'Отчёт' else 'Смена' end||' №'||i||' · '||decision||' '||coalesce(note,''));
   when op='assign' and admin then
    update users set faction=i where id=target and exists(select from factions where id=i and active);
    if not found then raise exception 'Проверьте ID';end if;
   when op='faction' and admin then
    if i is null then insert into factions(name,rate) values(note,n);
    else update factions set name=note,rate=n,active=decision is distinct from 'archive' where id=i;end if;
   when op='bonus' and finance and target<>actor and n<>0 and note<>'' then
    perform credit(target,n,note,'manual:'||actor||':'||(p->>'key'));
   when op='cash' and u.role='owner' and note<>'' then
    perform 1 from treasury for update;
    if (select free from budget)+n<0 then raise exception 'Средства зарезервированы';end if;
    update treasury set cash=cash+n;
   else raise exception 'Недостаточно прав или неверные параметры';
  end case;
 end if;
 if op in ('review','check') then p:=p||jsonb_build_object('target',target);end if;
 insert into audit(actor,action,data) values(actor,op,(p-'proof'-'avatar')||jsonb_build_object('record',i));
 return '{}'::jsonb;
end$$;
revoke all on function public.eh_api(bigint,text,jsonb) from public,anon,authenticated;
grant execute on function public.eh_api(bigint,text,jsonb) to service_role;
insert into storage.buckets(id,name,public,file_size_limit,allowed_mime_types)
values ('eh-evidence','eh-evidence',false,12582912,array['image/jpeg']);
commit;
