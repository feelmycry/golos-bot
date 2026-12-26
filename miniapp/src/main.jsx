import sdk from "@twa-dev/sdk";
import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./index.css";

// SDK создаёт window.Telegram.WebApp, из которого api.js берёт подпись пользователя (initData).
// Значение нужно именно использовать: «пустой» импорт сборщик выбрасывает.
const webApp = sdk.default ?? sdk;
try { webApp.ready(); webApp.expand(); } catch { /* открыто вне Telegram */ }

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
