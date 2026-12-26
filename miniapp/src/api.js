import React from 'react';

const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

function getInitData() {
  try { return window.Telegram?.WebApp?.initData || ""; } catch { return ""; }
}

const _token = (() => {
  try { return new URLSearchParams(window.location.search).get('t') || ""; } catch { return ""; }
})();

export async function apiFetch(path, opts = {}) {
  const url = _token ? `${BASE}${path}${path.includes('?') ? '&' : '?'}t=${_token}` : `${BASE}${path}`;
  const res = await fetch(url, {
    ...opts,
    headers: {
      "Content-Type": "application/json",
      "X-Telegram-Init-Data": getInitData(),
      "ngrok-skip-browser-warning": "true",
      ...(opts.headers || {}),
    },
  });
  if (!res.ok) {
    let msg = `API error ${res.status}`;
    try { const d = await res.json(); if (d?.detail) msg = typeof d.detail === "string" ? d.detail : JSON.stringify(d.detail); } catch {}
    throw new Error(msg);
  }
  return res.json();
}

export function useApi(path, deps = []) {
  const [state, setState] = React.useState({ data: null, loading: true, error: null });

  const refetch = React.useCallback(() => {
    setState((s) => ({ ...s, loading: true }));
    apiFetch(path)
      .then((data) => setState({ data, loading: false, error: null }))
      .catch((error) => setState({ data: null, loading: false, error: error.message || String(error) }));
  }, [path]);

  React.useEffect(() => {
    const t = setTimeout(refetch, 300);
    return () => clearTimeout(t);
  }, [refetch, ...deps]);

  return { ...state, refetch };
}
