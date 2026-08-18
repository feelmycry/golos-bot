import { useState } from "react";
import { useApi, apiFetch } from "../api";

const TABS = [
  { id: "exchange", label: "📈 Биржа" },
  { id: "portfolio", label: "💼 Портфель" },
  { id: "auction", label: "🏦 Аукцион" },
  { id: "feed", label: "📡 Лента" },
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
    const adjBuy = Math.ceil(stock.price * Number(qty) * 1.05);
    const adjSell = Math.floor(stock.price * Number(qty) * 0.95);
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
          {stock.pressure_modifier !== 0 && (
            <div style={{ fontSize: 12, marginTop: 4,
              color: stock.pressure_modifier > 0 ? "#4cd964" : "#ff3b30" }}>
              {stock.pressure_modifier > 0 ? "📈" : "📉"} Давление рынка: {stock.pressure_modifier > 0 ? "+" : ""}{stock.pressure_modifier}%
            </div>
          )}
          <div style={{ marginTop: 10, color: "var(--hint)", fontSize: 13 }}>Ваши акции: {stock.shares_owned}</div>
          {stock.is_majority && <div style={{ marginTop: 4, fontSize: 12, color: "#ffd60a" }}>👑 Вы — мажоритарный акционер!</div>}
        </div>
        <div className="card">
          <div style={{ marginBottom: 10, fontWeight: 600 }}>Количество</div>
          <input type="number" min="1" value={qty} onChange={(e) => setQty(e.target.value)}
            style={{ width: "100%", padding: "10px", border: "1px solid rgba(0,0,0,0.15)", borderRadius: 8, fontSize: 16, background: "var(--bg)", color: "var(--text)", marginBottom: 10 }} />
          <div style={{ fontSize: 13, color: "var(--hint)", marginBottom: 10 }}>
            Купить: {adjBuy} ИР · Продать: {adjSell} ИР<br/>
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
            <div style={{ fontSize: 12, color: "var(--hint)" }}>
              {s.ticker}{s.shares_owned > 0 ? ` · Ваши: ${s.shares_owned}` : ""}
            </div>
            {s.pressure_modifier !== 0 && (
              <div style={{ fontSize: 11, color: s.pressure_modifier > 0 ? "#4cd964" : "#ff3b30" }}>
                {s.pressure_modifier > 0 ? "⬆" : "⬇"} {s.pressure_modifier > 0 ? "+" : ""}{s.pressure_modifier}% давление
              </div>
            )}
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

function Auction() {
  const { data: stocks } = useApi("/api/stocks");
  const { data: listingsData, loading, refetch } = useApi("/api/auction");
  const { data: myListings, refetch: refetchMy } = useApi("/api/auction/my");
  const { data: me } = useApi("/api/me");
  const [view, setView] = useState("browse"); // browse | sell
  const [sellStock, setSellStock] = useState("");
  const [sellQty, setSellQty] = useState(1);
  const [sellPrice, setSellPrice] = useState(100);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  async function handleBuy(listingId) {
    if (busy) return;
    setBusy(true);
    setMsg("");
    try {
      await apiFetch(`/api/auction/${listingId}/buy`, { method: "POST" });
      setMsg("Куплено!");
      refetch();
      refetchMy();
    } catch (e) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleCancel(listingId) {
    if (busy) return;
    setBusy(true);
    try {
      await apiFetch(`/api/auction/${listingId}`, { method: "DELETE" });
      refetchMy();
      refetch();
    } finally {
      setBusy(false);
    }
  }

  async function handleSell() {
    if (!sellStock || busy) return;
    setBusy(true);
    setMsg("");
    try {
      await apiFetch("/api/auction", {
        method: "POST",
        body: JSON.stringify({ stock_id: sellStock, qty: Number(sellQty), price_each: Number(sellPrice) }),
      });
      setMsg("Лот выставлен!");
      setView("browse");
      refetch();
      refetchMy();
    } catch (e) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <div style={{ textAlign: "center", paddingTop: 20 }}>⏳</div>;

  const listings = listingsData?.listings || [];
  const myL = myListings?.listings || [];

  const STOCK_NAMES = {};
  (stocks || []).forEach((s) => { STOCK_NAMES[s.id] = { name: s.name, ticker: s.ticker }; });

  return (
    <div>
      <div style={{ display: "flex", gap: 6, marginBottom: 12 }}>
        {["browse", "sell", "my"].map((v) => (
          <button key={v} onClick={() => { setView(v); setMsg(""); }}
            style={{ flex: 1, padding: "8px 4px", borderRadius: 8, border: "none", cursor: "pointer", fontSize: 12,
              background: view === v ? "var(--btn)" : "var(--secondary)", color: view === v ? "var(--btn-text)" : "var(--text)", fontWeight: 600 }}>
            {v === "browse" ? "Все лоты" : v === "sell" ? "Продать" : "Мои лоты"}
          </button>
        ))}
      </div>

      {msg && <div style={{ textAlign: "center", fontSize: 13, color: msg.includes("!") ? "#4cd964" : "#ff3b30", marginBottom: 8 }}>{msg}</div>}

      {view === "browse" && (
        listings.length === 0 ? (
          <div style={{ textAlign: "center", color: "var(--hint)", paddingTop: 20 }}>Нет активных лотов</div>
        ) : listings.map((l) => (
          <div key={l.id} className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div>
              <div style={{ fontWeight: 600 }}>{STOCK_NAMES[l.stock_id]?.name || l.stock_id}</div>
              <div style={{ fontSize: 12, color: "var(--hint)" }}>
                {l.qty} шт. · {l.price_each} ИР/шт · Итого: {(l.qty * l.price_each).toLocaleString()} ИР
              </div>
              <div style={{ fontSize: 11, color: "var(--hint)" }}>от {l.seller_name}</div>
            </div>
            <button className="btn" disabled={busy || (me?.coins || 0) < l.qty * l.price_each}
              onClick={() => handleBuy(l.id)} style={{ fontSize: 12 }}>
              Купить
            </button>
          </div>
        ))
      )}

      {view === "sell" && (
        <div className="card">
          <div style={{ fontWeight: 600, marginBottom: 12 }}>Выставить акции</div>
          <select value={sellStock} onChange={(e) => setSellStock(e.target.value)}
            style={{ width: "100%", padding: 10, borderRadius: 8, border: "1px solid rgba(0,0,0,0.15)",
              background: "var(--bg)", color: "var(--text)", fontSize: 14, marginBottom: 8 }}>
            <option value="">Выберите акцию</option>
            {(stocks || []).filter((s) => s.shares_owned > 0).map((s) => (
              <option key={s.id} value={s.id}>{s.name} ({s.shares_owned} шт.)</option>
            ))}
          </select>
          <input type="number" min="1" placeholder="Количество" value={sellQty}
            onChange={(e) => setSellQty(e.target.value)}
            style={{ width: "100%", padding: 10, borderRadius: 8, border: "1px solid rgba(0,0,0,0.15)",
              background: "var(--bg)", color: "var(--text)", fontSize: 14, marginBottom: 8 }} />
          <input type="number" min="1" placeholder="Цена за штуку (ИР)" value={sellPrice}
            onChange={(e) => setSellPrice(e.target.value)}
            style={{ width: "100%", padding: 10, borderRadius: 8, border: "1px solid rgba(0,0,0,0.15)",
              background: "var(--bg)", color: "var(--text)", fontSize: 14, marginBottom: 12 }} />
          <button className="btn" style={{ width: "100%" }}
            disabled={!sellStock || busy} onClick={handleSell}>
            {busy ? "…" : "Выставить"}
          </button>
        </div>
      )}

      {view === "my" && (
        myL.length === 0 ? (
          <div style={{ textAlign: "center", color: "var(--hint)", paddingTop: 20 }}>Нет активных лотов</div>
        ) : myL.map((l) => (
          <div key={l.id} className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div>
              <div style={{ fontWeight: 600 }}>{STOCK_NAMES[l.stock_id]?.name || l.stock_id}</div>
              <div style={{ fontSize: 12, color: "var(--hint)" }}>
                {l.qty} шт. · {l.price_each} ИР/шт
              </div>
              <div style={{ fontSize: 11, color: l.status === "active" ? "#4cd964" : "var(--hint)" }}>
                {l.status === "active" ? "Активен" : l.status === "sold" ? "Продан" : "Отменён"}
              </div>
            </div>
            {l.status === "active" && (
              <button onClick={() => handleCancel(l.id)} disabled={busy}
                style={{ background: "none", border: "1px solid #ff3b30", borderRadius: 8,
                  color: "#ff3b30", padding: "6px 10px", cursor: "pointer", fontSize: 12 }}>
                Отменить
              </button>
            )}
          </div>
        ))
      )}
    </div>
  );
}

function Feed() {
  const { data: feed, loading } = useApi("/api/market/feed");
  if (loading) return <div style={{ textAlign: "center", paddingTop: 20 }}>⏳</div>;
  const items = Array.isArray(feed) ? feed : [];
  return (
    <div>
      <div style={{ color: "var(--hint)", fontSize: 13, marginBottom: 12 }}>Активность игроков в реальном времени</div>
      {items.length === 0 ? (
        <div style={{ textAlign: "center", color: "var(--hint)", paddingTop: 20 }}>Пока тихо... Торгуйте первыми!</div>
      ) : items.map((item) => (
        <div key={item.id} className="card" style={{ display: "flex", gap: 10, alignItems: "flex-start", padding: "10px 12px" }}>
          <span style={{ fontSize: 22, flexShrink: 0 }}>{item.emoji}</span>
          <div style={{ flex: 1 }}>
            <div style={{ fontSize: 13 }}>{item.text}</div>
            <div style={{ fontSize: 11, color: "var(--hint)", marginTop: 2 }}>
              {new Date(item.created_at).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" })}
            </div>
          </div>
        </div>
      ))}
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
      <div style={{ display: "flex", gap: 4, marginBottom: 12, overflowX: "auto" }}>
        {TABS.map((t) => (
          <button key={t.id} onClick={() => setTab(t.id)}
            style={{ flexShrink: 0, padding: "8px 10px", borderRadius: 8, border: "none", cursor: "pointer", fontSize: 11,
              background: tab === t.id ? "var(--btn)" : "var(--secondary)", color: tab === t.id ? "var(--btn-text)" : "var(--text)", fontWeight: 600 }}>
            {t.label}
          </button>
        ))}
      </div>
      {tab === "exchange" && <Exchange />}
      {tab === "portfolio" && <Portfolio />}
      {tab === "auction" && <Auction />}
      {tab === "feed" && <Feed />}
      {tab === "events" && <Events />}
    </div>
  );
}
