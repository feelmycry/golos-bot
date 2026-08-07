import { useState } from "react";
import { apiFetch } from "../api";

export default function QuestCard({ quest, locId, onDone, legendary = false, onEnergyChange }) {
  const [selected, setSelected] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function submit(idx) {
    if (result || busy) return;
    setSelected(idx);
    setBusy(true);
    setError(null);
    try {
      const data = await apiFetch(`/api/map/${locId}/quests/${quest.id}/answer`, {
        method: "POST",
        body: JSON.stringify({ answer_idx: idx, legendary }),
      });
      setResult(data);
      if (onEnergyChange) onEnergyChange();
    } catch (e) {
      setSelected(null);
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const NUMS = ["①", "②", "③", "④"];

  return (
    <div className="card">
      <div style={{ fontSize: 13, color: "var(--hint)", marginBottom: 6 }}>{quest.story}</div>
      <div style={{ fontWeight: 600, marginBottom: 10 }}>{quest.question}</div>
      {quest.options.map((opt, i) => {
        let bg = "var(--secondary)";
        if (result) {
          if (result.correct && i === selected) bg = "#4cd96422";
          else if (!result.correct && i === selected) bg = "#ff3b3022";
        }
        return (
          <button key={i} onClick={() => submit(i)} disabled={!!result || busy}
            style={{ display: "block", width: "100%", textAlign: "left", padding: "10px 12px",
              marginBottom: 6, background: bg, border: "1.5px solid rgba(0,0,0,0.08)",
              borderRadius: 8, cursor: result ? "default" : "pointer", fontSize: 14 }}>
            {NUMS[i]} {opt}
          </button>
        );
      })}
      {error && (
        <div style={{ marginTop: 10, padding: "10px 12px", background: "#ff3b3015", borderRadius: 8,
          color: "#ff3b30", fontSize: 13, textAlign: "center" }}>
          ⚡ {error}
        </div>
      )}
      {result && (
        <div style={{ marginTop: 10 }}>
          <div style={{ color: result.correct ? "#4cd964" : "#ff3b30", fontWeight: 600, marginBottom: 4 }}>
            {result.correct
              ? `✅ +${result.xp_earned} XP, +${result.coins_earned} ИР${result.legendary ? " ⚡×2" : ""}`
              : `❌ Неверно${result.legendary ? " (−50 XP штраф)" : result.ir_penalty ? ` (−${result.ir_penalty} ИР)` : ""}`}
          </div>
          <div style={{ fontSize: 13, color: "var(--hint)" }}>{result.explanation}</div>
          {result.new_achievements?.map((a) => (
            <div key={a.id} style={{ marginTop: 6, color: "#ff9500" }}>🏅 Достижение: {a.emoji} {a.name}</div>
          ))}
          <button className="btn" style={{ marginTop: 10 }} onClick={onDone}>← К локации</button>
        </div>
      )}
    </div>
  );
}
