import { createRoot } from "react-dom/client";
import { useState, useEffect } from "react";
const tg = (window as any).Telegram?.WebApp;
tg?.ready();
const money = (n = 0) =>
  ((n || 0) / 100).toLocaleString("ru-RU", {
    style: "currency",
    currency: "EUR",
  });
const status = {
  pending: "На проверке",
  approved: "Одобрено",
  rejected: "Отклонено",
  paid: "Выплачено",
  evidence: "Нужно доказательство",
  active: "На смене",
};
const clock = (ms) => new Date(Math.max(ms, 0)).toISOString().slice(11, 19);
const dt = (s) => new Date(s).toLocaleString("ru-RU");
const snow = Array.from({ length: 44 }, (_, i) => (
  <i
    key={i}
    style={{
      left: ((i * 37) % 100) + "%",
      animationDuration: 10 + (i % 13) + "s",
      animationDelay: -i + "s",
    }}
  />
));
async function post(op, p: any = {}) {
  const login = op === "login";
  const r = await fetch(login ? "/login" : "/api/" + op, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Telegram": tg?.initData || "",
      "X-Pin": p.pin || "",
    },
    body: JSON.stringify({ key: crypto.randomUUID(), ...p }),
  });
  if (r.status === 401 && !tg?.initData && !login) return post("login");
  const data = await r.json();
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Проверьте заполнение полей",
    );
  return data;
}
function App() {
  const [d, set] = useState<any>({}),
    [tab, T] = useState(0),
    [msg, M] = useState(""),
    [busy, B] = useState(false),
    [time, tick] = useState(Date.now()),
    [code, C] = useState("");
  async function load() {
    let x = await post("state");
    set({ ...x, offset: Date.parse(x.now) - Date.now() });
  }
  useEffect(() => {
    load().catch((e) => M(e.message));
    const a = setInterval(() => tick(Date.now()), 1000);
    return () => clearInterval(a);
  }, []);
  useEffect(() => {
    if (!d.me) return;
    const a = setInterval(() => {
      if (!document.hidden && !busy) load().catch((e) => M(e.message));
    }, 30000);
    return () => clearInterval(a);
  }, [!!d.me, busy]);
  async function send(op, p: any = {}, form = null) {
    if (busy) return;
    B(true);
    M("");
    try {
      if (p.file?.size) {
        if (p.file.size > 8388608)
          throw Error("Максимальный размер файла 8 МБ");
        const r = await fetch("/upload", {
          method: "POST",
          headers: { "X-Telegram": tg?.initData || "" },
          body: p.file,
        });
        if (!r.ok) throw Error("Не удалось загрузить изображение");
        p.proof = (await r.json()).proof;
      }
      delete p.file;
      if (["stop", "report"].includes(op) && !p.proof)
        throw Error("Добавьте скриншот или ссылку");
      const x = await post(op, p);
      if (op === "challenge") C(x.code);
      else {
        await load();
        form?.reset();
        M("Готово");
      }
    } catch (e) {
      M(e.message);
    } finally {
      B(false);
    }
  }
  const form = (op, label, fields, extra = {}) => (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const p: any = Object.fromEntries(new FormData(e.currentTarget));
        if (p.amount) p.amount = Math.round(Number(p.amount) * 100);
        else delete p.amount;
        send(op, { ...extra, ...p }, e.currentTarget);
      }}
    >
      {fields}
      <button disabled={busy}>{label}</button>
    </form>
  );
  const input = (name, placeholder, type = "text", value: any = undefined) => (
    <input
      required
      name={name}
      type={type}
      step={name === "amount" ? ".01" : "1"}
      placeholder={placeholder}
      aria-label={placeholder}
      defaultValue={value}
    />
  );
  const proof = (
      <>
        <label>
          Скриншот до 8 МБ
          <input
            type="file"
            name="file"
            accept="image/png,image/jpeg,image/webp"
          />
        </label>
        <input name="proof" type="url" placeholder="или ссылка https://…" />
      </>
    ),
    note = input("note", "Комментарий"),
    amount = input("amount", "Сумма в €", "number"),
    target = input("target", "Telegram ID", "number");
  const me = d.me || {},
    f = d.factions || [],
    sh = d.shifts || [],
    active = sh.find((x) => x.status === "active"),
    top = d.top || [],
    now = time + d.offset,
    left = Math.max(Date.parse(d.end) - now, 0),
    budget = d.budget,
    admin = ["admin", "owner"].includes(me.role);
  const queue = (name, rows = [], op) => (
    <section>
      <h2>
        {name} · {rows?.length || 0}
      </h2>
      {rows?.map((x) => (
        <article key={x.id}>
          <b>
            {x.nick} · №{x.id}
          </b>
          <p>
            {x.repeated && "Проверьте повторное доказательство · "}
            {x.description || ""} {x.minutes && x.minutes + " мин"}{" "}
            {x.amount && money(x.amount)}{" "}
            {x.started &&
              dt(x.started) + " — " + dt(x.ended) + " · офлайн " + x.offline}
          </p>
          {x.proof?.startsWith("https://evidence.invalid/") ? (
            <button
              type="button"
              onClick={async () => {
                try {
                  let r = await post("evidence", { proof: x.proof });
                  if (tg?.initData) tg.openLink(r.url);
                  else location.assign(r.url);
                } catch (e) {
                  M(e.message);
                }
              }}
            >
              Смотреть скриншот ↗
            </button>
          ) : (
            x.proof && (
              <a href={x.proof} target="_blank" rel="noreferrer">
                Доказательство ↗
              </a>
            )
          )}
          {x.status === "approved" ? (
            <button
              disabled={busy || me.id !== x.operator}
              onClick={() =>
                confirm("Деньги уже выданы в игре?") &&
                send(op, { id: x.id, decision: "paid" })
              }
            >
              Подтвердить выдачу
            </button>
          ) : (
            form(
              op,
              "Одобрить",
              op === "review" && admin ? (
                <input
                  name="amount"
                  type="number"
                  min="0"
                  step=".01"
                  placeholder="Премия, €"
                />
              ) : null,
              { id: x.id, decision: "approved" },
            )
          )}
          {form(op, "Отклонить", note, { id: x.id, decision: "rejected" })}
        </article>
      ))}
    </section>
  );
  const history = (rows) =>
    rows?.map((x) => (
      <article key={x.id}>
        <b>{x.reason || x.description || "№" + x.id}</b>{" "}
        {x.amount && money(x.amount)}{" "}
        <small>
          {status[x.status]} {dt(x.ts || x.started)}
        </small>
        {x.note}
      </article>
    ));
  return (
    <>
      {snow}
      <main>
        <header>
          <strong>
            ❄　CHERNIHIV<span> RP</span>
          </strong>
          {d.me && (
            <small>
              До расчёта · {Math.floor(left / 86400000)} д {clock(left)}
            </small>
          )}
        </header>
        {msg && <aside onClick={() => M("")}>{msg}　×</aside>}
        {!d.me ? (
          <section className="welcome">
            <small>EMERGENCY HAMBURG　/　КАДРЫ</small>
            <h1>Кабинет сотрудника</h1>
            {d.bot ? (
              <>
                <p>
                  Откройте бота, нажмите «Старт» и введите полученный код здесь.
                </p>
                <a
                  href={"https://t.me/" + d.bot + "?start=login_" + d.code}
                  target="_blank"
                  rel="noreferrer"
                >
                  Войти через Telegram ↗
                </a>
                {form("login", "Продолжить", input("pin", "Код из Telegram"))}
              </>
            ) : d.verify ? (
              <>
                {form(
                  "challenge",
                  "Получить код",
                  input("note", "Roblox Username"),
                )}
                {code && (
                  <>
                    <p>
                      Вставьте код в About своего профиля Roblox на время
                      проверки.
                    </p>
                    <h2>{code}</h2>
                    <button disabled={busy} onClick={() => send("verify")}>
                      Проверить
                    </button>
                  </>
                )}
              </>
            ) : (
              <button onClick={() => location.reload()}>Обновить</button>
            )}
          </section>
        ) : (
          <>
            <nav>
              {[
                "Профиль",
                "Смены",
                "Фракции",
                "Рейтинг",
                "История",
                ...(me.role === "player" ? [] : ["Управление"]),
              ].map((x, i) => (
                <button
                  key={x}
                  className={tab === i ? "on" : ""}
                  onClick={() => {
                    T(i);
                    M("");
                  }}
                >
                  {x}
                </button>
              ))}
            </nav>
            <div className="grid" key={tab}>
              {tab === 0 && (
                <>
                  <section className="hero">
                    <div className="user">
                      {me.avatar && <img src={me.avatar} />}
                      <div>
                        <b>
                          {me.nick} <span>✓</span>
                        </b>
                        <small>
                          {f.find((x) => x.id === me.faction)?.name ||
                            "Ожидает назначения"}{" "}
                          · ID {me.id}
                        </small>
                      </div>
                    </div>
                    <small>Доступно для вывода</small>
                    <h1>{money(me.available)}</h1>
                    <progress value={me.available} max={1500000} />
                    <p>
                      {me.available < 1500000
                        ? "Накопите ещё " + money(1500000 - me.available)
                        : "Минимум 15 000 € достигнут"}
                    </p>
                    {me.available < 1500000 || me.available < me.balance ? (
                      <button disabled>
                        {me.balance > me.available
                          ? "В резерве " + money(me.balance - me.available)
                          : "Вывести в игру"}
                      </button>
                    ) : (
                      form(
                        "withdraw",
                        "Вывести в игру",
                        input("amount", "Сумма в €", "number", 15000),
                      )
                    )}
                  </section>
                  <section>
                    <small>Текущий цикл · 8 дней</small>
                    <h1>
                      {(
                        (top.find((x) => x.nick === me.nick)?.seconds || 0) /
                        3600
                      ).toFixed(2)}{" "}
                      ч
                    </h1>
                    <p>Подтверждено за период · прогноз {money(d.forecast)}</p>
                    <h2>
                      {active
                        ? clock(now - Date.parse(active.started))
                        : "Вне смены"}
                    </h2>
                    <button onClick={() => T(1)}>Перейти к сменам →</button>
                  </section>
                  <section>
                    <h2>Последние операции</h2>
                    {history(d.history?.slice(0, 4)) || "Операций пока нет"}
                  </section>
                </>
              )}
              {tab === 1 && (
                <>
                  <section>
                    <small>Лимит смены · 12 часов</small>
                    <h1>
                      {active
                        ? clock(now - Date.parse(active.started))
                        : "Вне смены"}
                    </h1>
                    {!active && (
                      <button
                        disabled={busy || !me.faction}
                        onClick={() => send("start")}
                      >
                        Начать смену
                      </button>
                    )}
                    {sh
                      .filter((x) => ["active", "evidence"].includes(x.status))
                      .map((x) => (
                        <article key={x.id}>
                          {dt(x.started)}
                          {form(
                            "stop",
                            x.ended
                              ? "Отправить доказательство"
                              : "Завершить смену",
                            proof,
                            { id: x.id },
                          )}
                        </article>
                      ))}
                  </section>
                  <section>
                    <h2>Смены</h2>
                    {history(sh)}
                  </section>
                </>
              )}
              {tab === 2 && (
                <>
                  <section>
                    <h2>Фракции</h2>
                    {f.map((x) => (
                      <article key={x.id}>
                        <b>
                          {x.name} {me.faction === x.id ? "✓" : ""}
                        </b>{" "}
                        · {money(x.rate)}/ч
                      </article>
                    ))}
                  </section>
                  <section>
                    <h2>Отчёт своей фракции</h2>
                    {me.faction
                      ? form(
                          "report",
                          "Отправить",
                          <>
                            <textarea
                              required
                              minLength={10}
                              name="note"
                              placeholder="Что сделано за смену?"
                            />
                            {input(
                              "minutes",
                              "Продолжительность в минутах",
                              "number",
                            )}
                            {proof}
                          </>,
                        )
                      : "Назначение выполняет администратор"}
                    {history(d.reports)}
                  </section>
                </>
              )}
              {tab === 3 && (
                <section>
                  <h2>Лидеры цикла</h2>
                  {top.length
                    ? top.map((x, i) => (
                        <article key={i}>
                          <span>#{i + 1}</span>　{x.nick} ·{" "}
                          {(x.seconds / 3600).toFixed(2)} ч
                        </article>
                      ))
                    : "Пока нет подтверждённых смен"}
                </section>
              )}
              {tab === 4 && (
                <>
                  <section>
                    <h2>Операции</h2>
                    {history(d.history)}
                  </section>
                  <section>
                    <h2>Заявки</h2>
                    {history(d.requests)}
                  </section>
                </>
              )}
              {tab === 5 && (
                <>
                  {budget && (
                    <>
                      <section>
                        <small>Казна · свободно {money(budget.free)}</small>
                        <h2>{money(budget.cash)}</h2>
                        <p>
                          Балансы {money(budget.total)} · Выплаты{" "}
                          {money(budget.paid)}
                        </p>
                        {me.role === "owner" &&
                          form(
                            "cash",
                            "Изменить казну",
                            <>
                              {amount}
                              {note}
                            </>,
                          )}
                        <h2>Премия или штраф (−)</h2>
                        {form(
                          "bonus",
                          "Провести",
                          <>
                            {target}
                            {amount}
                            {note}
                          </>,
                        )}
                      </section>
                      {queue("Выводы", d.queue, "process")}
                    </>
                  )}
                  {me.role !== "accountant" && (
                    <>
                      {queue("Смены", d.work, "check")}
                      {queue("Отчёты", d.inbox, "review")}
                    </>
                  )}
                  {admin && (
                    <>
                      <section>
                        <h2>Назначить сотрудника</h2>
                        {form(
                          "assign",
                          "Назначить",
                          <>
                            {target}
                            <select name="id">
                              {f.map((x) => (
                                <option key={x.id} value={x.id}>
                                  {x.name}
                                </option>
                              ))}
                            </select>
                          </>,
                        )}
                        <h2>Новая фракция</h2>
                        {form(
                          "faction",
                          "Создать",
                          <>
                            {input("note", "Название")}
                            {amount}
                          </>,
                        )}
                        {f.map((x) => (
                          <article key={x.id}>
                            {form(
                              "faction",
                              "Сохранить",
                              <>
                                {input("note", "Название", "text", x.name)}
                                {input(
                                  "amount",
                                  "Ставка",
                                  "number",
                                  x.rate / 100,
                                )}
                              </>,
                              { id: x.id },
                            )}
                            <button
                              onClick={() =>
                                confirm("В архив?") &&
                                send("faction", {
                                  id: x.id,
                                  note: x.name,
                                  amount: x.rate,
                                  decision: "archive",
                                })
                              }
                            >
                              В архив
                            </button>
                          </article>
                        ))}
                      </section>
                      <section>
                        <h2>Журнал действий</h2>
                        {d.audit?.map((x) => (
                          <article key={x.id}>
                            <small>
                              {dt(x.ts)} · {x.actor}
                            </small>
                            {x.action} {JSON.stringify(x.data)}
                          </article>
                        ))}
                      </section>
                    </>
                  )}
                </>
              )}
            </div>
          </>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
