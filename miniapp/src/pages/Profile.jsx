import { useState } from "react";
import { useApi, apiFetch } from "../api";

function Shop() {
  const { data, loading, refetch } = useApi("/api/shop");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  if (loading) return <div style={{ textAlign: "center", paddingTop: 10 }}>⏳</div>;

  async function buy(itemId) {
    setBusy(true);
    setMsg("");
    try {
      const res = await apiFetch("/api/shop/buy", { method: "POST", body: JSON.stringify({ item_id: itemId }) });
      setMsg(res.success ? "Куплено!" : res.message);
      refetch();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div style={{ display: "flex", gap: 8, marginBottom: 12 }}>
        <div style={{ flex: 1, background: "var(--secondary)", borderRadius: 10, padding: "8px 8px", textAlign: "center" }}>
          <div style={{ fontSize: 18 }}>💡</div>
          <div style={{ fontSize: 11, color: "var(--hint)" }}>Подсказки</div>
          <div style={{ fontWeight: 700 }}>{data?.hint_charges || 0}</div>
        </div>
        <div style={{ flex: 1, background: "var(--secondary)", borderRadius: 10, padding: "8px 8px", textAlign: "center" }}>
          <div style={{ fontSize: 18 }}>⚡</div>
          <div style={{ fontSize: 11, color: "var(--hint)" }}>XP Бусты</div>
          <div style={{ fontWeight: 700 }}>{data?.xp_boost_charges || 0}</div>
        </div>
        <div style={{ flex: 1, background: "var(--secondary)", borderRadius: 10, padding: "8px 8px", textAlign: "center" }}>
          <div style={{ fontSize: 18 }}>🔋</div>
          <div style={{ fontSize: 11, color: "var(--hint)" }}>Энергия</div>
          <div style={{ fontWeight: 700 }}>{data?.energy ?? "…"}/{data?.max_energy ?? 10}</div>
        </div>
      </div>
      {msg && <div style={{ textAlign: "center", color: msg === "Куплено!" ? "#4cd964" : "red", fontSize: 13, marginBottom: 8 }}>{msg}</div>}
      {(data?.items || []).map((item) => (
        <div key={item.id} className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
          <div>
            <div style={{ fontWeight: 600 }}>{item.name}</div>
            <div style={{ fontSize: 12, color: "var(--hint)" }}>{item.desc}</div>
          </div>
          <button className="btn" disabled={busy || (data?.coins || 0) < item.cost} onClick={() => buy(item.id)}>
            {item.cost} ИР
          </button>
        </div>
      ))}
      <div style={{ fontSize: 12, color: "var(--hint)", textAlign: "center", marginTop: 8 }}>
        Баланс: {data?.coins?.toLocaleString()} ИР
      </div>
    </div>
  );
}

export default function Profile() {
  const { data: me, loading: meLoading } = useApi("/api/me");
  const { data: achievements, loading: achLoading } = useApi("/api/me/achievements");
  const [section, setSection] = useState("stats");

  if (meLoading || achLoading) return <div className="page" style={{ textAlign: "center", paddingTop: 40 }}>⏳</div>;

  const SECTIONS = [
    { id: "stats", label: "📊 Статы" },
    { id: "shop",  label: "🛒 Магазин" },
    { id: "ach",   label: "🏅 Достижения" },
  ];

  const earned = achievements?.filter((a) => a.earned) || [];
  const locked = achievements?.filter((a) => !a.earned) || [];

  return (
    <div className="page">
      <div className="card" style={{ textAlign: "center", marginBottom: 12 }}>
        <div style={{ fontSize: 40, marginBottom: 6 }}>👤</div>
        <div style={{ fontWeight: 700, fontSize: 20 }}>{me?.first_name}</div>
        <div style={{ color: "var(--hint)", marginBottom: 8 }}>{me?.status}</div>
        <div style={{ display: "flex", justifyContent: "space-around", fontSize: 14 }}>
          <div><b>{me?.xp?.toLocaleString()}</b><div style={{ color: "var(--hint)" }}>XP</div></div>
          <div><b>{me?.coins?.toLocaleString()}</b><div style={{ color: "var(--hint)" }}>ИР</div></div>
          <div><b>{me?.streak_days}</b><div style={{ color: "var(--hint)" }}>дн. серия</div></div>
          <div><b>#{me?.rank}</b><div style={{ color: "var(--hint)" }}>место</div></div>
        </div>
      </div>

      {me?.guild && (
        <div className="card" style={{ marginBottom: 12 }}>
          <span>{me.guild.emoji} <b>{me.guild.name}</b></span>
        </div>
      )}

      <div style={{ display: "flex", gap: 6, marginBottom: 12 }}>
        {SECTIONS.map((s) => (
          <button key={s.id} onClick={() => setSection(s.id)}
            style={{ flex: 1, padding: "8px 2px", borderRadius: 8, border: "none", cursor: "pointer", fontSize: 12,
              background: section === s.id ? "var(--btn)" : "var(--secondary)",
              color: section === s.id ? "var(--btn-text)" : "var(--text)", fontWeight: 600 }}>
            {s.label}
          </button>
        ))}
      </div>

      {section === "stats" && (
        <div>
          <div className="card">
            <div style={{ fontWeight: 600, marginBottom: 8 }}>Статистика</div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div style={{ background: "var(--secondary)", borderRadius: 8, padding: "10px", textAlign: "center" }}>
                <div style={{ fontWeight: 700, fontSize: 20 }}>{me?.level}</div>
                <div style={{ fontSize: 12, color: "var(--hint)" }}>Уровень</div>
              </div>
              <div style={{ background: "var(--secondary)", borderRadius: 8, padding: "10px", textAlign: "center" }}>
                <div style={{ fontWeight: 700, fontSize: 20 }}>#{me?.weekly_rank || "—"}</div>
                <div style={{ fontSize: 12, color: "var(--hint)" }}>Неделя</div>
              </div>
            </div>
          </div>
        </div>
      )}

      {section === "shop" && <Shop />}

      {section === "ach" && (
        <div>
          <div style={{ fontWeight: 600, marginBottom: 8 }}>🏅 Достижения ({earned.length}/{achievements?.length})</div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginBottom: 12 }}>
            {earned.map((a) => (
              <div key={a.id} className="card" style={{ textAlign: "center", padding: "10px 8px" }}>
                <div style={{ fontSize: 28 }}>{a.emoji}</div>
                <div style={{ fontWeight: 600, fontSize: 13 }}>{a.name}</div>
                <div style={{ fontSize: 11, color: "var(--hint)" }}>{a.desc}</div>
              </div>
            ))}
            {locked.map((a) => (
              <div key={a.id} className="card" style={{ textAlign: "center", padding: "10px 8px", opacity: 0.4 }}>
                <div style={{ fontSize: 28 }}>🔒</div>
                <div style={{ fontWeight: 600, fontSize: 13 }}>{a.name}</div>
                <div style={{ fontSize: 11, color: "var(--hint)" }}>{a.desc}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
