import { useState } from "react";
import { useApi, apiFetch } from "../api";

function GuildDailyChallenge() {
  const { data, loading, refetch } = useApi("/api/guilds/daily");
  const [answers, setAnswers] = useState([]);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);

  if (loading) return <div style={{ textAlign: "center", paddingTop: 10 }}>⏳</div>;
  if (!data) return null;

  const questions = data.questions || [];

  if (data.already_done || result) {
    const r = result;
    return (
      <div className="card" style={{ marginBottom: 12 }}>
        <div style={{ fontWeight: 700, marginBottom: 8 }}>🎯 Гильдейский вызов — выполнен</div>
        {r && (
          <div style={{ marginBottom: 8 }}>
            <div style={{ color: "#4cd964", fontWeight: 600 }}>
              {r.score}/{r.total} правильно · +{r.score * 30} XP, +{r.score * 20} ИР
            </div>
            {r.bonus_triggered && (
              <div style={{ color: "#ffd60a", fontWeight: 600, marginTop: 4 }}>
                🎉 Гильдия выполнила вызов! +100 ИР всем участникам!
              </div>
            )}
          </div>
        )}
        <div style={{ fontSize: 13, color: "var(--hint)" }}>
          Ответили: {(result?.answered_count ?? data.answered_count)}/{data.member_count} участников
          {data.bonus_paid && " · Бонус выплачен ✅"}
        </div>
      </div>
    );
  }

  async function submit() {
    if (answers.length !== questions.length || busy) return;
    setBusy(true);
    try {
      const res = await apiFetch("/api/guilds/daily/submit", {
        method: "POST",
        body: JSON.stringify({ answers }),
      });
      setResult(res);
      refetch();
    } catch (e) {
      alert(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card" style={{ marginBottom: 12 }}>
      <div style={{ fontWeight: 700, marginBottom: 4 }}>🎯 Гильдейский вызов дня</div>
      <div style={{ fontSize: 12, color: "var(--hint)", marginBottom: 12 }}>
        {data.guild_emoji} {data.guild_name} · Ответили {data.answered_count}/{data.member_count}
        {data.bonus_paid ? " · Бонус выплачен ✅" : ` · Бонус за ≥60% правильных: +${data.bonus_coins} ИР всем`}
      </div>
      {questions.map((q, qi) => (
        <div key={q.id} style={{ marginBottom: 14 }}>
          <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 6 }}>{qi + 1}. {q.question}</div>
          {q.options.map((opt, oi) => (
            <button key={oi} onClick={() => {
              const a = [...answers];
              a[qi] = oi;
              setAnswers(a);
            }}
              style={{ display: "block", width: "100%", textAlign: "left", padding: "8px 12px", marginBottom: 4,
                background: answers[qi] === oi ? "var(--btn)" : "var(--secondary)",
                color: answers[qi] === oi ? "var(--btn-text)" : "var(--text)",
                border: "none", borderRadius: 8, cursor: "pointer", fontSize: 13 }}>
              {opt}
            </button>
          ))}
        </div>
      ))}
      <button className="btn" disabled={answers.length !== questions.length || answers.some(a => a === undefined) || busy}
        onClick={submit} style={{ width: "100%" }}>
        {busy ? "…" : "Ответить"}
      </button>
    </div>
  );
}

const MEDALS = ["🥇", "🥈", "🥉"];

const RANK_TABS = [
  { id: "alltime", label: "Всё время" },
  { id: "weekly",  label: "Неделя" },
  { id: "guilds",  label: "Гильдии" },
];

const GUILD_EMOJIS = ["🏰", "🦁", "🐉", "⚔️", "🛡️", "🌟", "🔥", "💎", "🦅", "🌊"];

function Rankings() {
  const { data, loading } = useApi("/api/leaderboard");
  const [tab, setTab] = useState("alltime");

  if (loading) return <div style={{ textAlign: "center", paddingTop: 20 }}>⏳</div>;

  const list = data?.[tab] || [];
  const myRank = tab === "weekly" ? data?.my_weekly_rank : data?.my_rank;

  return (
    <div>
      <div style={{ display: "flex", gap: 6, marginBottom: 12 }}>
        {RANK_TABS.map((t) => (
          <button key={t.id} onClick={() => setTab(t.id)}
            style={{ flex: 1, padding: "8px 0", borderRadius: 8, border: "none", cursor: "pointer",
              background: tab === t.id ? "var(--btn)" : "var(--secondary)", color: tab === t.id ? "var(--btn-text)" : "var(--text)", fontWeight: 600, fontSize: 13 }}>
            {t.label}
          </button>
        ))}
      </div>
      {myRank && myRank > 3 && (
        <div className="card" style={{ marginBottom: 8, borderLeft: "3px solid var(--btn)" }}>
          Ваша позиция: #{myRank}
        </div>
      )}
      {list.map((entry, i) => (
        <div key={i} className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "10px 14px" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span style={{ fontSize: i < 3 ? 22 : 16, minWidth: 28 }}>{i < 3 ? MEDALS[i] : `${i + 1}.`}</span>
            <div>
              <div style={{ fontWeight: 600 }}>{tab === "guilds" ? (entry.emoji + " " + entry.name) : (entry.first_name || `ID ${entry.user_id}`)}</div>
              {tab !== "guilds" && <div style={{ fontSize: 12, color: "var(--hint)" }}>{entry.username ? `@${entry.username}` : ""}</div>}
            </div>
          </div>
          <div style={{ fontWeight: 700 }}>
            {tab === "guilds" ? entry.total_xp : tab === "weekly" ? entry.xp_gained : entry.xp} XP
          </div>
        </div>
      ))}
      {list.length === 0 && <div style={{ textAlign: "center", color: "var(--hint)", paddingTop: 30 }}>Пока никого нет</div>}
    </div>
  );
}

function GuildWar() {
  const { data, loading } = useApi("/api/guilds/war");
  if (loading) return <div style={{ textAlign: "center", paddingTop: 10 }}>⏳</div>;
  const war = data?.war;
  if (!war) return (
    <div className="card" style={{ textAlign: "center", color: "var(--hint)" }}>
      {data?.message || "Нет активной войны"}
    </div>
  );
  const isGuild1 = war.my_guild_id === war.guild1_id;
  const myXP = isGuild1 ? war.guild1_xp : war.guild2_xp;
  const oppXP = isGuild1 ? war.guild2_xp : war.guild1_xp;
  const myName = isGuild1 ? `${war.guild1_emoji} ${war.guild1_name}` : `${war.guild2_emoji} ${war.guild2_name}`;
  const oppName = isGuild1 ? `${war.guild2_emoji} ${war.guild2_name}` : `${war.guild1_emoji} ${war.guild1_name}`;
  const total = myXP + oppXP || 1;
  const myPct = Math.round(myXP / total * 100);
  return (
    <div className="card" style={{ marginBottom: 12 }}>
      <div style={{ fontWeight: 700, marginBottom: 8 }}>⚔️ Война гильдий — неделя {war.week_start}</div>
      <div style={{ marginBottom: 10 }}>
        <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
          <span style={{ fontWeight: 600 }}>{myName}</span>
          <span style={{ fontWeight: 600 }}>{oppName}</span>
        </div>
        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 6 }}>
          <span style={{ color: "var(--btn)" }}>{myXP.toLocaleString()} XP</span>
          <span style={{ color: "var(--hint)" }}>vs</span>
          <span style={{ color: "#ff3b30" }}>{oppXP.toLocaleString()} XP</span>
        </div>
        <div style={{ height: 8, borderRadius: 4, background: "var(--secondary)", overflow: "hidden" }}>
          <div style={{ height: "100%", width: `${myPct}%`, background: "var(--btn)", borderRadius: 4, transition: "width 0.3s" }} />
        </div>
        <div style={{ fontSize: 11, color: "var(--hint)", marginTop: 4 }}>
          {myXP > oppXP ? "🟢 Ваша гильдия ведёт!" : myXP === oppXP ? "🟡 Ничья" : "🔴 Соперник ведёт"}
        </div>
      </div>
      <div style={{ fontSize: 12, color: "var(--hint)" }}>XP считается за текущую неделю. Победитель получит бонус в воскресенье.</div>
    </div>
  );
}

function GuildRaid() {
  const { data, loading, refetch } = useApi("/api/guilds/raid");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  async function attack() {
    if (busy || !data) return;
    setBusy(true);
    setMsg("");
    try {
      const res = await apiFetch("/api/guilds/raid/attack", {
        method: "POST",
        body: JSON.stringify({ raid_id: data.id }),
      });
      if (res.success) {
        const dmg = res.damage;
        setMsg(res.boss_killed
          ? `💥 Босс повержен! +${res.reward_coins} ИР, +${res.reward_xp} XP всем!`
          : `⚔️ Удар ${dmg} урона! HP: ${res.new_hp}/${res.total_hp}`
        );
        refetch();
      } else {
        const msgs = { daily_limit: "Лимит атак на сегодня исчерпан", raid_over: "Рейд завершён" };
        setMsg(msgs[res.reason] || "Ошибка");
      }
    } catch (e) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <div style={{ textAlign: "center", paddingTop: 10 }}>⏳</div>;
  if (!data) return null;

  const hpPct = data.current_hp > 0 ? Math.round(data.current_hp / data.total_hp * 100) : 0;
  const hpColor = hpPct > 50 ? "#ff3b30" : hpPct > 25 ? "#ff9500" : "#4cd964";
  const attacksLeft = (data.max_attacks || 3) - (data.my_hits_today || 0);

  return (
    <div className="card" style={{ marginBottom: 12 }}>
      <div style={{ fontWeight: 700, marginBottom: 8 }}>
        {data.boss_emoji} Рейд: {data.boss_name}
      </div>
      <div style={{ marginBottom: 10 }}>
        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 4 }}>
          <span>HP Босса</span>
          <span style={{ fontWeight: 600 }}>{data.current_hp?.toLocaleString()}/{data.total_hp?.toLocaleString()}</span>
        </div>
        <div style={{ height: 12, borderRadius: 6, background: "var(--secondary)", overflow: "hidden" }}>
          <div style={{ height: "100%", width: `${hpPct}%`, background: hpColor, borderRadius: 6, transition: "width 0.3s" }} />
        </div>
        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, color: "var(--hint)", marginTop: 4 }}>
          <span>Участников: {data.participants}</span>
          <span>Нанесено урона: {data.total_damage?.toLocaleString()}</span>
        </div>
      </div>
      {data.status === "active" ? (
        <>
          <div style={{ fontSize: 12, color: "var(--hint)", marginBottom: 8 }}>
            Атак сегодня: {data.my_hits_today || 0}/{data.max_attacks || 3}
          </div>
          <button className="btn" style={{ width: "100%" }}
            disabled={busy || attacksLeft <= 0 || data.current_hp === 0}
            onClick={attack}>
            {busy ? "…" : attacksLeft > 0 ? `⚔️ Атаковать (${attacksLeft} осталось)` : "Лимит атак исчерпан"}
          </button>
        </>
      ) : (
        <div style={{ textAlign: "center", color: "#4cd964", fontWeight: 600 }}>✅ Босс повержен!</div>
      )}
      {msg && <div style={{ marginTop: 8, textAlign: "center", fontSize: 13,
        color: msg.includes("!") ? "#4cd964" : "#ff9500" }}>{msg}</div>}
    </div>
  );
}

function GuildManagement() {
  const { data: guildData, loading, refetch } = useApi("/api/guilds");
  const { data: myGuildData, refetch: refetchMy } = useApi("/api/guilds/my");
  const [view, setView] = useState("list"); // list | create
  const [newName, setNewName] = useState("");
  const [newEmoji, setNewEmoji] = useState("🏰");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  async function createGuild() {
    if (!newName.trim() || busy) return;
    setBusy(true);
    setMsg("");
    try {
      await apiFetch("/api/guilds", { method: "POST", body: JSON.stringify({ name: newName.trim(), emoji: newEmoji }) });
      setView("list");
      setNewName("");
      refetch();
      refetchMy();
    } catch (e) {
      setMsg(e.message || "Ошибка");
    } finally {
      setBusy(false);
    }
  }

  async function joinGuild(guild_id) {
    setBusy(true);
    setMsg("");
    try {
      await apiFetch("/api/guilds/join", { method: "POST", body: JSON.stringify({ guild_id }) });
      refetch();
      refetchMy();
    } catch (e) {
      setMsg(e.message || "Ошибка");
    } finally {
      setBusy(false);
    }
  }

  async function leaveGuild() {
    setBusy(true);
    try {
      await apiFetch("/api/guilds/leave", { method: "POST" });
      refetch();
      refetchMy();
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <div style={{ textAlign: "center", paddingTop: 20 }}>⏳</div>;

  const myGuild = myGuildData?.guild;

  if (view === "daily") {
    return (
      <div>
        <button onClick={() => setView("list")} style={{ background: "none", border: "none", color: "var(--btn)", fontSize: 16, cursor: "pointer", marginBottom: 12 }}>← Гильдии</button>
        <GuildDailyChallenge />
      </div>
    );
  }

  if (view === "war") {
    return (
      <div>
        <button onClick={() => setView("list")} style={{ background: "none", border: "none", color: "var(--btn)", fontSize: 16, cursor: "pointer", marginBottom: 12 }}>← Гильдии</button>
        <GuildWar />
      </div>
    );
  }

  if (view === "raid") {
    return (
      <div>
        <button onClick={() => setView("list")} style={{ background: "none", border: "none", color: "var(--btn)", fontSize: 16, cursor: "pointer", marginBottom: 12 }}>← Гильдии</button>
        <GuildRaid />
      </div>
    );
  }

  if (view === "create") {
    return (
      <div>
        <button onClick={() => setView("list")} style={{ background: "none", border: "none", color: "var(--btn)", fontSize: 16, cursor: "pointer", marginBottom: 12 }}>← Гильдии</button>
        <div className="card">
          <div style={{ fontWeight: 600, marginBottom: 12 }}>Создать гильдию</div>
          <div style={{ marginBottom: 8 }}>
            <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Название гильдии"
              style={{ width: "100%", padding: 10, border: "1px solid rgba(0,0,0,0.15)", borderRadius: 8, fontSize: 15, background: "var(--bg)", color: "var(--text)" }} />
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
            {GUILD_EMOJIS.map((e) => (
              <button key={e} onClick={() => setNewEmoji(e)}
                style={{ width: 40, height: 40, borderRadius: 8, border: `2px solid ${newEmoji === e ? "var(--btn)" : "transparent"}`,
                  background: "var(--secondary)", cursor: "pointer", fontSize: 20 }}>
                {e}
              </button>
            ))}
          </div>
          {msg && <div style={{ color: "red", fontSize: 13, marginBottom: 8 }}>{msg}</div>}
          <button className="btn" disabled={!newName.trim() || busy} onClick={createGuild} style={{ width: "100%" }}>
            {busy ? "…" : "Создать"}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div>
      {myGuild ? (
        <div className="card" style={{ marginBottom: 12, borderLeft: "3px solid var(--btn)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div>
              <div style={{ fontWeight: 700, fontSize: 16 }}>{myGuild.emoji} {myGuild.name}</div>
              <div style={{ fontSize: 12, color: "var(--hint)", marginTop: 2 }}>{myGuild.members} участников · {myGuild.total_xp?.toLocaleString()} XP</div>
            </div>
            <button onClick={leaveGuild} disabled={busy}
              style={{ background: "none", border: "1px solid #ff3b30", borderRadius: 8, color: "#ff3b30", padding: "6px 12px", cursor: "pointer", fontSize: 13 }}>
              Выйти
            </button>
          </div>
          <div style={{ display: "flex", gap: 6, marginTop: 10 }}>
            <button onClick={() => setView("daily")}
              style={{ flex: 1, padding: "8px", borderRadius: 8, border: "none",
                background: "rgba(255,214,10,0.15)", color: "#8a6400", fontWeight: 600, cursor: "pointer", fontSize: 12 }}>
              🎯 Вызов дня
            </button>
            <button onClick={() => setView("war")}
              style={{ flex: 1, padding: "8px", borderRadius: 8, border: "none",
                background: "rgba(255,59,48,0.12)", color: "#cc2200", fontWeight: 600, cursor: "pointer", fontSize: 12 }}>
              ⚔️ Война
            </button>
            <button onClick={() => setView("raid")}
              style={{ flex: 1, padding: "8px", borderRadius: 8, border: "none",
                background: "rgba(100,200,255,0.12)", color: "#0077aa", fontWeight: 600, cursor: "pointer", fontSize: 12 }}>
              👾 Рейд
            </button>
          </div>
          {myGuildData?.members?.length > 0 && (
            <div style={{ marginTop: 10 }}>
              <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>Участники</div>
              {myGuildData.members.slice(0, 5).map((m, i) => (
                <div key={i} style={{ display: "flex", justifyContent: "space-between", fontSize: 13, padding: "4px 0" }}>
                  <span>{m.first_name}</span>
                  <span style={{ color: "var(--hint)" }}>{m.xp?.toLocaleString()} XP</span>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
        <button className="btn" onClick={() => setView("create")} style={{ width: "100%", marginBottom: 12 }}>
          + Создать гильдию
        </button>
      )}

      {msg && <div style={{ color: "red", fontSize: 13, marginBottom: 8 }}>{msg}</div>}

      <div style={{ fontWeight: 600, marginBottom: 8 }}>Все гильдии</div>
      {(guildData?.guilds || []).map((g) => (
        <div key={g.id} className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div>
            <div style={{ fontWeight: 600 }}>{g.emoji} {g.name}</div>
            <div style={{ fontSize: 12, color: "var(--hint)" }}>{g.members} уч. · {g.total_xp?.toLocaleString()} XP</div>
          </div>
          {!myGuild && !g.is_mine && (
            <button className="btn" disabled={busy} onClick={() => joinGuild(g.id)}>Вступить</button>
          )}
          {g.is_mine && <span style={{ fontSize: 12, color: "var(--hint)" }}>Моя</span>}
        </div>
      ))}
      {(guildData?.guilds || []).length === 0 && (
        <div style={{ textAlign: "center", color: "var(--hint)", paddingTop: 16 }}>Гильдий пока нет. Создайте первую!</div>
      )}
    </div>
  );
}

export default function Leaderboard() {
  const [section, setSection] = useState("rankings");

  const SECTIONS = [
    { id: "rankings", label: "🏆 Рейтинг" },
    { id: "guilds",   label: "🏰 Гильдии" },
  ];

  return (
    <div className="page">
      <div style={{ fontWeight: 700, fontSize: 18, marginBottom: 12 }}>Соревнования</div>
      <div style={{ display: "flex", gap: 6, marginBottom: 12 }}>
        {SECTIONS.map((s) => (
          <button key={s.id} onClick={() => setSection(s.id)}
            style={{ flex: 1, padding: "10px 0", borderRadius: 8, border: "none", cursor: "pointer",
              background: section === s.id ? "var(--btn)" : "var(--secondary)",
              color: section === s.id ? "var(--btn-text)" : "var(--text)", fontWeight: 600, fontSize: 14 }}>
            {s.label}
          </button>
        ))}
      </div>
      {section === "rankings" && <Rankings />}
      {section === "guilds" && <GuildManagement />}
    </div>
  );
}
