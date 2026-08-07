import { useState } from "react";
import { useApi, apiFetch } from "../api";

const TABS = [
  { id: "exchange", label: "📈 Биржа" },
  { id: "portfolio", label: "💼 Портфель" },
  { id: "events", label: "📰 События" },
];

function Exchange() {
  const { data: stocks, loading, refetch } = useApi("/api/stocks");
  const { data: me, refetch: refetchMe } = useApi("/api/me");
  const { data: window_ } = useApi("/api/market/window");
  const [selected, setSelected] = useState(null);
  const [qty, setQty] = useState(1);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  async function trade(action) {
    if (!selected || busy) return;
    setBusy(true);
    setMsg("");
    try {
      const res = await apiFetch(`/api/stocks/${selected.id}/${action}`, {
        method: "POST",
        body: JSON.stringify({ qty: Number(qty) }),
      });
      setMsg(res.success ? `${action === "buy" ? "Куплено" : "Продано"} ${qty} акций` : res.message);
      refetch();
      refetchMe();
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <div style={{ textAlign: "center", paddingTop: 20 }}>⏳</div>;

  if (selected) {
    const stock = stocks?.find((s) => s.id === selected.id) || selected;
    return (
      <div>
        <button onClick={() => { setSelected(null); setMsg(""); }}
          style={{ background: "none", border: "none", color: "var(--btn)", fontSize: 16, cursor: "pointer", marginBottom: 10 }}>← Биржа</button>
        <div className="card">
          <div style={{ fontWeight: 700, fontSize: 18 }}>{stock.name}</div>
          <div style={{ color: "var(--hint)", fontSize: 13 }}>{stock.ticker}</div>
          <div style={{ fontSize: 28, fontWeight: 700, margin: "10px 0" }}>{stock.price} ИР</div>
          <div style={{ color: stock.change_pct >= 0 ? "#4cd964" : "#ff3b30", fontSize: 15 }}>
            {stock.change_pct >= 0 ? "▲" : "▼"} {Math.abs(stock.change_pct).toFixed(2)}%
          </div>
          <div style={{ marginTop: 10, color: "var(--hint)", fontSize: 13 }}>Ваши акции: {stock.shares_owned}</div>
        </div>
        <div className="card">
          <div style={{ marginBottom: 10, fontWeight: 600 }}>Количество</div>
          <input type="number" min="1" value={qty} onChange={(e) => setQty(e.target.value)}
            style={{ width: "100%", padding: "10px", border: "1px solid rgba(0,0,0,0.15)", borderRadius: 8, fontSize: 16, background: "var(--bg)", color: "var(--text)", marginBottom: 10 }} />
          <div style={{ fontSize: 13, color: "var(--hint)", marginBottom: 10 }}>
            Купить: {Math.ceil(stock.price * Number(qty) * 1.05)} ИР · Продать: {Math.floor(stock.price * Number(qty) * 0.95)} ИР<br/>
            <span style={{ fontSize: 11 }}>Комиссия 5% · Баланс: {me?.coins?.toLocaleString()} ИР</span>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn" disabled={busy} onClick={() => trade("buy")}>Купить</button>
            <button className="btn btn-outline" disabled={busy || stock.shares_owned === 0} onClick={() => trade("sell")}>Продать</button>
          </div>
          {msg && <div style={{ marginTop: 8, textAlign: "center", color: "var(--hint)", fontSize: 13 }}>{msg}</div>}
        </div>
      </div>
    );
  }

  const hasWindow = window_ && window_.remaining_seconds > 0;

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
        <div style={{ fontWeight: 700, fontSize: 16 }}>Торговый зал</div>
        <div style={{ color: "var(--hint)", fontSize: 13 }}>💰 {me?.coins?.toLocaleString()} ИР</div>
      </div>
      <div style={{ fontSize: 11, color: "var(--hint)", marginBottom: 10 }}>Комиссия 5% при каждой сделке</div>
      {hasWindow && (
        <div style={{ marginBottom: 10, padding: "8px 12px", background: "rgba(76,217,100,0.1)", borderRadius: 8,
          borderLeft: "3px solid #4cd964", fontSize: 13 }}>
          📈 <b>{window_.name}</b> ({window_.ticker}) сейчас горячий!
        </div>
      )}
      {stocks?.map((s) => (
        <div key={s.id} className="card" onClick={() => { setSelected(s); setQty(1); setMsg(""); }}
          style={{ cursor: "pointer", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div>
            <div style={{ fontWeight: 600 }}>{s.name}</div>
            <div style={{ fontSize: 12, color: "var(--hint)" }}>{s.ticker}{s.shares_owned > 0 ? ` · Ваши: ${s.shares_owned}` : ""}</div>
          </div>
          <div style={{ textAlign: "right" }}>
            <div style={{ fontWeight: 700 }}>{s.price} ИР</div>
            <div style={{ fontSize: 12, color: s.change_pct >= 0 ? "#4cd964" : "#ff3b30" }}>
              {s.change_pct >= 0 ? "▲" : "▼"} {Math.abs(s.change_pct).toFixed(2)}%
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

function Portfolio() {
  const { data, loading } = useApi("/api/market/portfolio");
  if (loading) return <div style={{ textAlign: "center", paddingTop: 20 }}>⏳</div>;
  const { holdings = [], total_value = 0 } = data || {};
  return (
    <div>
      <div className="card" style={{ textAlign: "center", marginBottom: 12 }}>
        <div style={{ color: "var(--hint)", fontSize: 13, marginBottom: 4 }}>Стоимость портфеля</div>
        <div style={{ fontWeight: 700, fontSize: 24 }}>💰 {total_value.toLocaleString()} ИР</div>
      </div>
      {holdings.length === 0 ? (
        <div style={{ textAlign: "center", color: "var(--hint)", paddingTop: 20 }}>Нет активов. Купите акции на Бирже.</div>
      ) : (
        holdings.map((h) => (
          <div key={h.id} className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div>
              <div style={{ fontWeight: 600 }}>{h.name}</div>
              <div style={{ fontSize: 12, color: "var(--hint)" }}>{h.ticker} · {h.shares} шт.</div>
            </div>
            <div style={{ textAlign: "right" }}>
              <div style={{ fontWeight: 700 }}>{h.value.toLocaleString()} ИР</div>
              <div style={{ fontSize: 12, color: h.change_pct >= 0 ? "#4cd964" : "#ff3b30" }}>
                {h.change_pct >= 0 ? "▲" : "▼"} {Math.abs(h.change_pct).toFixed(2)}%
              </div>
            </div>
          </div>
        ))
      )}
    </div>
  );
}

function Events() {
  const { data: events, loading } = useApi("/api/market/events");
  if (loading) return <div style={{ textAlign: "center", paddingTop: 20 }}>⏳</div>;
  return (
    <div>
      <div style={{ color: "var(--hint)", fontSize: 13, marginBottom: 12 }}>Рыночные события влияют на цены акций сегодня</div>
      {(events || []).map((ev) => (
        <div key={ev.id} className="card" style={{ display: "flex", gap: 12, alignItems: "flex-start" }}>
          <span style={{ fontSize: 30 }}>{ev.emoji}</span>
          <div>
            <div style={{ fontWeight: 600, fontSize: 14 }}>{ev.text}</div>
            <div style={{ fontSize: 12, color: ev.modifier > 1 ? "#4cd964" : "#ff3b30", marginTop: 4 }}>
              {ev.modifier > 1 ? `▲ +${Math.round((ev.modifier - 1) * 100)}%` : `▼ ${Math.round((ev.modifier - 1) * 100)}%`} к цене акции
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

export default function Market() {
  const [tab, setTab] = useState("exchange");

  return (
    <div className="page">
      <div style={{ fontWeight: 700, fontSize: 18, marginBottom: 12 }}>📈 Рынок</div>
      <div style={{ display: "flex", gap: 6, marginBottom: 12 }}>
        {TABS.map((t) => (
          <button key={t.id} onClick={() => setTab(t.id)}
            style={{ flex: 1, padding: "8px 2px", borderRadius: 8, border: "none", cursor: "pointer", fontSize: 12,
              background: tab === t.id ? "var(--btn)" : "var(--secondary)", color: tab === t.id ? "var(--btn-text)" : "var(--text)", fontWeight: 600 }}>
            {t.label}
          </button>
        ))}
      </div>
      {tab === "exchange" && <Exchange />}
      {tab === "portfolio" && <Portfolio />}
      {tab === "events" && <Events />}
    </div>
  );
}
