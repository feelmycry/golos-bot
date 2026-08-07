import { useState } from "react";
import { useApi, apiFetch } from "../api";

const TABS = [
  { id: "flash", label: "⚡ Флэш" },
  { id: "scenarios", label: "🤝 Сценарии" },
  { id: "duel", label: "⚔️ Дуэль" },
];

// ── Flash Quiz ────────────────────────────────────────────────────────────────
function FlashQuiz() {
  const { data, loading, refetch } = useApi("/api/duel/flash");
  const [answers, setAnswers] = useState({});
  const [result, setResult] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  if (loading) return <div style={{ textAlign: "center", paddingTop: 20 }}>⏳</div>;

  if (data?.done) {
    return (
      <div className="card" style={{ textAlign: "center" }}>
        <div style={{ fontSize: 40, marginBottom: 8 }}>✅</div>
        <div style={{ fontWeight: 700, fontSize: 16 }}>Флэш-квиз пройден!</div>
        <div style={{ color: "var(--hint)", fontSize: 13, marginTop: 6 }}>Возвращайтесь завтра за новыми вопросами</div>
      </div>
    );
  }

  if (result) {
    return (
      <div>
        <div className="card" style={{ textAlign: "center", marginBottom: 12 }}>
          <div style={{ fontSize: 40, marginBottom: 8 }}>{result.score === result.total ? "🏆" : result.score >= 3 ? "🎯" : "📚"}</div>
          <div style={{ fontWeight: 700, fontSize: 20 }}>{result.score}/{result.total}</div>
          <div style={{ color: "#4cd964", fontSize: 15, marginTop: 4 }}>+{result.xp_earned} XP · +{result.coins_earned} ИР</div>
        </div>
        {result.results.map((r, i) => (
          <div key={r.id} className="card" style={{ borderLeft: `3px solid ${r.correct ? "#4cd964" : "#ff3b30"}` }}>
            <div style={{ fontWeight: 600, fontSize: 13 }}>Вопрос {i + 1}: {r.correct ? "✅ Верно" : "❌ Неверно"}</div>
          </div>
        ))}
      </div>
    );
  }

  const allAnswered = data?.questions?.every((q) => answers[q.id] !== undefined);

  async function submit() {
    if (!allAnswered || submitting) return;
    setSubmitting(true);
    try {
      const ansArr = data.questions.map((q) => answers[q.id]);
      const res = await apiFetch("/api/duel/flash/submit", {
        method: "POST",
        body: JSON.stringify({ answers: ansArr }),
      });
      setResult(res);
      refetch();
    } catch (e) {
      alert(e.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div>
      <div className="card" style={{ marginBottom: 12 }}>
        <div style={{ fontWeight: 600 }}>⚡ Флэш-квиз дня</div>
        <div style={{ fontSize: 12, color: "var(--hint)", marginTop: 4 }}>
          5 вопросов · +{data?.xp_per_correct} XP за каждый верный ответ
        </div>
      </div>
      {data?.questions?.map((q, qi) => (
        <div key={q.id} className="card" style={{ marginBottom: 10 }}>
          <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 10 }}>{qi + 1}. {q.question || q.title}</div>
          {q.options.map((opt, oi) => (
            <button key={oi} onClick={() => setAnswers({ ...answers, [q.id]: oi })}
              style={{
                width: "100%", textAlign: "left", padding: "10px 12px", marginBottom: 6,
                borderRadius: 8, border: `2px solid ${answers[q.id] === oi ? "var(--btn)" : "transparent"}`,
                background: answers[q.id] === oi ? "rgba(0,122,255,0.08)" : "var(--secondary)",
                cursor: "pointer", fontSize: 13, color: "var(--text)",
              }}>
              {opt}
            </button>
          ))}
        </div>
      ))}
      {data?.questions?.length > 0 && (
        <button className="btn" disabled={!allAnswered || submitting} onClick={submit} style={{ width: "100%" }}>
          {submitting ? "Отправка…" : "Завершить квиз"}
        </button>
      )}
    </div>
  );
}

// ── Sales Scenarios ────────────────────────────────────────────────────────────
function Scenarios() {
  const { data: scenarios, loading, refetch } = useApi("/api/scenarios");
  const [selected, setSelected] = useState(null);
  const [chosenIdx, setChosenIdx] = useState(null);
  const [result, setResult] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  if (loading) return <div style={{ textAlign: "center", paddingTop: 20 }}>⏳</div>;

  async function submit() {
    if (chosenIdx === null || submitting) return;
    setSubmitting(true);
    try {
      const res = await apiFetch(`/api/scenarios/${selected.id}/answer`, {
        method: "POST",
        body: JSON.stringify({ answer_idx: chosenIdx }),
      });
      setResult(res);
      refetch();
    } finally {
      setSubmitting(false);
    }
  }

  if (selected && result) {
    return (
      <div>
        <button onClick={() => { setSelected(null); setResult(null); setChosenIdx(null); }}
          style={{ background: "none", border: "none", color: "var(--btn)", fontSize: 16, cursor: "pointer", marginBottom: 10 }}>← Сценарии</button>
        <div className="card" style={{ borderLeft: `3px solid ${result.correct ? "#4cd964" : "#ff3b30"}`, marginBottom: 12 }}>
          <div style={{ fontWeight: 700, fontSize: 16 }}>{result.correct ? "✅ Верно!" : "❌ Неверно"}</div>
          {result.xp_earned > 0 && <div style={{ color: "#4cd964", marginTop: 4 }}>+{result.xp_earned} XP · +{result.coins_earned} ИР</div>}
        </div>
        <div className="card">
          <div style={{ fontWeight: 600, marginBottom: 6 }}>Объяснение:</div>
          <div style={{ fontSize: 13, color: "var(--text)", lineHeight: 1.5 }}>{result.explanation}</div>
        </div>
      </div>
    );
  }

  if (selected) {
    return (
      <div>
        <button onClick={() => { setSelected(null); setChosenIdx(null); }}
          style={{ background: "none", border: "none", color: "var(--btn)", fontSize: 16, cursor: "pointer", marginBottom: 10 }}>← Сценарии</button>
        <div className="card" style={{ marginBottom: 12 }}>
          <span className="badge" style={{ marginBottom: 8, display: "inline-block" }}>{selected.product}</span>
          <div style={{ fontWeight: 700, fontSize: 16, marginBottom: 8 }}>{selected.title}</div>
          <div style={{ fontSize: 13, color: "var(--hint)", marginBottom: 6 }}>{selected.client}</div>
          <div style={{ fontSize: 14, fontStyle: "italic", background: "var(--secondary)", padding: "10px 12px", borderRadius: 8 }}>
            {selected.objection}
          </div>
        </div>
        <div style={{ fontWeight: 600, marginBottom: 8 }}>Ваш ответ:</div>
        {selected.options.map((opt, i) => (
          <button key={i} onClick={() => setChosenIdx(i)}
            style={{
              width: "100%", textAlign: "left", padding: "12px 14px", marginBottom: 8,
              borderRadius: 10, border: `2px solid ${chosenIdx === i ? "var(--btn)" : "transparent"}`,
              background: chosenIdx === i ? "rgba(0,122,255,0.08)" : "var(--secondary)",
              cursor: "pointer", fontSize: 13, color: "var(--text)", lineHeight: 1.4,
            }}>
            {opt}
          </button>
        ))}
        <button className="btn" disabled={chosenIdx === null || submitting} onClick={submit} style={{ width: "100%", marginTop: 4 }}>
          {submitting ? "…" : "Ответить"}
        </button>
      </div>
    );
  }

  const done = scenarios?.filter((s) => s.completed).length || 0;
  return (
    <div>
      <div className="card" style={{ marginBottom: 12 }}>
        <div style={{ fontWeight: 600 }}>🤝 Сценарии продаж</div>
        <div style={{ fontSize: 12, color: "var(--hint)", marginTop: 4 }}>Пройдено: {done}/{scenarios?.length || 0}</div>
      </div>
      {scenarios?.map((s) => (
        <div key={s.id} className="card" onClick={() => !s.completed && setSelected(s)}
          style={{ cursor: s.completed ? "default" : "pointer", opacity: s.completed ? 0.6 : 1, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div>
            <div style={{ fontWeight: 600 }}>{s.title}</div>
            <div style={{ fontSize: 12, color: "var(--hint)" }}>{s.product} · +{s.xp} XP</div>
          </div>
          {s.completed ? <span style={{ color: "#4cd964" }}>✅</span> : <span style={{ color: "var(--btn)" }}>▶</span>}
        </div>
      ))}
    </div>
  );
}

// ── PvP Duel ──────────────────────────────────────────────────────────────────
function Duel() {
  const { data: openDuels, loading, refetch } = useApi("/api/duel/open");
  const [activeDuel, setActiveDuel] = useState(null);
  const [answers, setAnswers] = useState({});
  const [duelResult, setDuelResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [createdId, setCreatedId] = useState(null);

  async function createDuel() {
    setBusy(true);
    try {
      const res = await apiFetch("/api/duel/create", { method: "POST" });
      setCreatedId(res.duel_id);
      refetch();
    } finally {
      setBusy(false);
    }
  }

  async function joinDuel(duelId) {
    setBusy(true);
    try {
      const res = await apiFetch(`/api/duel/${duelId}/join`, { method: "POST" });
      setActiveDuel({ id: duelId, questions: res.questions });
      setAnswers({});
    } finally {
      setBusy(false);
    }
  }

  async function submitDuel() {
    if (!activeDuel || busy) return;
    const allAnswered = activeDuel.questions.every((q) => answers[q.id] !== undefined);
    if (!allAnswered) return;
    setBusy(true);
    try {
      const ansArr = activeDuel.questions.map((q) => answers[q.id]);
      const res = await apiFetch(`/api/duel/${activeDuel.id}/submit`, {
        method: "POST",
        body: JSON.stringify({ answers: ansArr }),
      });
      setDuelResult(res);
    } finally {
      setBusy(false);
    }
  }

  if (duelResult) {
    const icons = { win: "🏆", lose: "😔", draw: "🤝" };
    const labels = { win: "Победа!", lose: "Поражение", draw: "Ничья" };
    return (
      <div>
        <div className="card" style={{ textAlign: "center", marginBottom: 12 }}>
          <div style={{ fontSize: 48, marginBottom: 8 }}>{icons[duelResult.outcome] || "⚔️"}</div>
          <div style={{ fontWeight: 700, fontSize: 20 }}>{labels[duelResult.outcome] || ""}</div>
          <div style={{ color: "#4cd964", marginTop: 6 }}>+{duelResult.xp_earned} XP · +{duelResult.coins_earned} ИР</div>
          {!duelResult.both_done && (
            <div style={{ color: "var(--hint)", fontSize: 13, marginTop: 8 }}>Ждём ответа соперника…</div>
          )}
        </div>
        <button className="btn" style={{ width: "100%" }} onClick={() => { setDuelResult(null); setActiveDuel(null); refetch(); }}>
          Назад к дуэлям
        </button>
      </div>
    );
  }

  if (activeDuel) {
    const allAnswered = activeDuel.questions.every((q) => answers[q.id] !== undefined);
    return (
      <div>
        <div className="card" style={{ marginBottom: 12 }}>
          <div style={{ fontWeight: 700 }}>⚔️ Дуэль #{activeDuel.id}</div>
          <div style={{ fontSize: 12, color: "var(--hint)", marginTop: 4 }}>Ответьте на все 5 вопросов</div>
        </div>
        {activeDuel.questions.map((q, qi) => (
          <div key={q.id} className="card" style={{ marginBottom: 10 }}>
            <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 10 }}>{qi + 1}. {q.question || q.title}</div>
            {q.options.map((opt, oi) => (
              <button key={oi} onClick={() => setAnswers({ ...answers, [q.id]: oi })}
                style={{
                  width: "100%", textAlign: "left", padding: "10px 12px", marginBottom: 6,
                  borderRadius: 8, border: `2px solid ${answers[q.id] === oi ? "var(--btn)" : "transparent"}`,
                  background: answers[q.id] === oi ? "rgba(0,122,255,0.08)" : "var(--secondary)",
                  cursor: "pointer", fontSize: 13, color: "var(--text)",
                }}>
                {opt}
              </button>
            ))}
          </div>
        ))}
        <button className="btn" disabled={!allAnswered || busy} onClick={submitDuel} style={{ width: "100%" }}>
          {busy ? "…" : "Завершить дуэль"}
        </button>
      </div>
    );
  }

  return (
    <div>
      <div className="card" style={{ marginBottom: 12 }}>
        <div style={{ fontWeight: 600, marginBottom: 4 }}>⚔️ PvP Дуэль</div>
        <div style={{ fontSize: 12, color: "var(--hint)" }}>Бросьте вызов другому игроку. Победитель получает 300 XP!</div>
      </div>

      {createdId && (
        <div className="card" style={{ marginBottom: 12, borderLeft: "3px solid #4cd964" }}>
          <div style={{ fontWeight: 600 }}>✅ Дуэль #{createdId} создана!</div>
          <div style={{ fontSize: 13, color: "var(--hint)", marginTop: 4 }}>Другой игрок может принять в течение 24 часов</div>
        </div>
      )}

      <button className="btn" disabled={busy} onClick={createDuel} style={{ width: "100%", marginBottom: 16 }}>
        {busy ? "…" : "Создать дуэль"}
      </button>

      {loading ? <div style={{ textAlign: "center" }}>⏳</div> : (
        <>
          {openDuels?.length > 0 && (
            <div style={{ fontWeight: 600, marginBottom: 8 }}>Открытые дуэли</div>
          )}
          {openDuels?.map((d) => (
            <div key={d.id} className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <div>
                <div style={{ fontWeight: 600 }}>{d.challenger_name}</div>
                <div style={{ fontSize: 12, color: "var(--hint)" }}>Дуэль #{d.id}</div>
              </div>
              <button className="btn" disabled={busy} onClick={() => joinDuel(d.id)}>Принять</button>
            </div>
          ))}
          {!openDuels?.length && !createdId && (
            <div style={{ textAlign: "center", color: "var(--hint)", paddingTop: 16 }}>Нет открытых дуэлей. Создайте первую!</div>
          )}
        </>
      )}
    </div>
  );
}

export default function Arena() {
  const [tab, setTab] = useState("flash");

  return (
    <div className="page">
      <div style={{ fontWeight: 700, fontSize: 18, marginBottom: 12 }}>⚔️ Арена</div>
      <div style={{ display: "flex", gap: 6, marginBottom: 12 }}>
        {TABS.map((t) => (
          <button key={t.id} onClick={() => setTab(t.id)}
            style={{ flex: 1, padding: "8px 2px", borderRadius: 8, border: "none", cursor: "pointer", fontSize: 12,
              background: tab === t.id ? "var(--btn)" : "var(--secondary)", color: tab === t.id ? "var(--btn-text)" : "var(--text)", fontWeight: 600 }}>
            {t.label}
          </button>
        ))}
      </div>
      {tab === "flash" && <FlashQuiz />}
      {tab === "scenarios" && <Scenarios />}
      {tab === "duel" && <Duel />}
    </div>
  );
}
