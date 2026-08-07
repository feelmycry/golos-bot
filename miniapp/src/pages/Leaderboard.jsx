import { useState } from "react";
import { useApi, apiFetch } from "../api";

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
