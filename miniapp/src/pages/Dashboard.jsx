import { useEffect, useState } from "react";
import { useApi, DEBUG_TOKEN, DEBUG_BASE } from "../api";
import XPBar from "../components/XPBar";
import DailyTask from "../components/DailyTask";

function fmtTime(seconds) {
  if (!seconds || seconds <= 0) return "0:00";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  return h > 0
    ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
    : `${m}:${String(s).padStart(2, "0")}`;
}

function CountdownTimer({ seconds }) {
  const [remaining, setRemaining] = useState(seconds);
  useEffect(() => {
    setRemaining(seconds);
    const id = setInterval(() => setRemaining((r) => Math.max(0, r - 1)), 1000);
    return () => clearInterval(id);
  }, [seconds]);
  return <span>{fmtTime(remaining)}</span>;
}

export default function Dashboard() {
  const { data: me, loading: meLoading, error: meError, refetch: refetchMe } = useApi("/api/me");
  const { data: daily, loading: dailyLoading, refetch: refetchDaily } = useApi("/api/daily");
  const { data: events } = useApi("/api/market/events");
  const { data: openDuels } = useApi("/api/duel/open");
  const { data: window_ } = useApi("/api/market/window");
  const { data: income } = useApi("/api/map/income");
  const { data: feed } = useApi("/api/market/feed");

  if (meLoading || dailyLoading) return <div className="page" style={{ textAlign: "center", paddingTop: 40 }}>⏳</div>;
  if (!me) return (
    <div className="page" style={{ padding: 16, fontSize: 12, color: "var(--hint)", wordBreak: "break-all" }}>
      <div style={{ color: "red", marginBottom: 8 }}>⚠️ Ошибка загрузки ({meError})</div>
      <div><b>API:</b> {DEBUG_BASE}</div>
      <div><b>Token:</b> {DEBUG_TOKEN ? DEBUG_TOKEN.slice(0, 20) + "…" : "НЕТ"}</div>
      <div><b>URL:</b> {window.location.search || "(пусто)"}</div>
    </div>
  );

  const streak = me?.streak_days || 0;
  const hasWindow = window_ && window_.remaining_seconds > 0;
  const totalIncome = income?.total_collectible || 0;
  const capSeconds = income?.min_cap_seconds;

  return (
    <div className="page">
      {/* Header */}
      <div className="card" style={{ marginBottom: 12 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
          <div>
            <div style={{ fontWeight: 700, fontSize: 17 }}>{me?.first_name || "Игрок"}</div>
            <div style={{ color: "var(--hint)", fontSize: 13 }}>{me?.status}</div>
          </div>
          <div style={{ textAlign: "right" }}>
            <div style={{ fontWeight: 700, fontSize: 18 }}>💰 {me?.coins?.toLocaleString()} ИР</div>
            {streak > 0 && <div style={{ fontSize: 12, color: "#ff9500" }}>🔥 {streak} дн. +{Math.round((me.streak_mult - 1) * 100)}% XP</div>}
          </div>
        </div>
        <XPBar xpIn={me?.xp_in_level || 0} xpFor={me?.xp_for_level || 1} level={me?.level || 1} />
      </div>

      {/* Guild */}
      {me?.guild && (
        <div className="card" style={{ marginBottom: 12 }}>
          <span>{me.guild.emoji} <b>{me.guild.name}</b></span>
          <span style={{ float: "right", color: "var(--hint)", fontSize: 13 }}>Рейтинг #{me.rank}</span>
        </div>
      )}

      {/* Market window banner */}
      {hasWindow && (
        <div className="card" style={{ marginBottom: 12, borderLeft: "3px solid #4cd964", background: "rgba(76,217,100,0.06)" }}>
          <div style={{ fontWeight: 700, marginBottom: 4 }}>📈 Рыночное окно</div>
          <div style={{ fontSize: 13 }}>
            <b>{window_.name}</b> ({window_.ticker}) — лучший момент для торговли!
          </div>
          <div style={{ fontSize: 12, color: "var(--hint)", marginTop: 4 }}>
            Закроется через <CountdownTimer seconds={window_.remaining_seconds} /> → Рынок
          </div>
        </div>
      )}

      {/* Income cap alert */}
      {totalIncome > 0 && (
        <div className="card" style={{ marginBottom: 12, borderLeft: capSeconds === 0 ? "3px solid #ff3b30" : "3px solid #ff9500" }}>
          <div style={{ fontWeight: 600, marginBottom: 4 }}>
            {capSeconds === 0 ? "⏹ Доход остановлен!" : "💰 Пассивный доход"}
          </div>
          <div style={{ fontSize: 13 }}>
            {totalIncome.toLocaleString()} ИР ожидают сбора → Карта
          </div>
          {capSeconds > 0 && (
            <div style={{ fontSize: 12, color: "#ff9500", marginTop: 4 }}>
              Накопление остановится через <CountdownTimer seconds={capSeconds} />
            </div>
          )}
          {capSeconds === 0 && (
            <div style={{ fontSize: 12, color: "#ff3b30", marginTop: 4 }}>Соберите доход — новое не копится!</div>
          )}
        </div>
      )}

      {/* Pending duel alert */}
      {openDuels && openDuels.length > 0 && (
        <div className="card" style={{ marginBottom: 12, borderLeft: "3px solid #ff9500" }}>
          <div style={{ fontWeight: 600, marginBottom: 4 }}>⚔️ Открытые дуэли</div>
          <div style={{ fontSize: 13, color: "var(--hint)" }}>{openDuels.length} игрок{openDuels.length > 1 ? "а" : ""} ждёт соперника → Арена</div>
        </div>
      )}

      {/* Market events */}
      {events && events.length > 0 && (
        <div className="card" style={{ marginBottom: 12 }}>
          <div style={{ fontWeight: 600, marginBottom: 8 }}>📰 Новости рынка</div>
          {events.map((ev) => (
            <div key={ev.id} style={{ display: "flex", alignItems: "flex-start", gap: 8, marginBottom: 6 }}>
              <span style={{ fontSize: 18 }}>{ev.emoji}</span>
              <div style={{ fontSize: 13, color: "var(--text)" }}>{ev.text}</div>
            </div>
          ))}
        </div>
      )}

      {/* Activity feed (last 5) */}
      {feed && feed.length > 0 && (
        <div className="card" style={{ marginBottom: 12 }}>
          <div style={{ fontWeight: 600, marginBottom: 8 }}>📡 Лента активности</div>
          {feed.slice(0, 5).map((item) => (
            <div key={item.id} style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 6 }}>
              <span style={{ fontSize: 16 }}>{item.emoji}</span>
              <div style={{ fontSize: 12, color: "var(--text)", flex: 1 }}>{item.text}</div>
            </div>
          ))}
        </div>
      )}

      {/* Daily tasks */}
      <div className="card">
        <div style={{ fontWeight: 600, marginBottom: 10 }}>📋 Задания дня</div>
        {daily?.tasks?.map((t) => (
          <DailyTask key={t.id} task={t} onClaim={() => { refetchDaily(); refetchMe(); }} />
        ))}
      </div>
    </div>
  );
}
