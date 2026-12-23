export function formatConnectionError(error) {
  const message = String(error?.message || error || "");
  if (message.startsWith("401 ")) {
    return "Tokenを入力して接続してください。";
  }
  if (message.startsWith("403 ")) {
    return "Tokenが未設定または一致していません。";
  }
  return message || "接続できませんでした。";
}

export function formatWorkerDiagnostic(health, { uiBuild, origin, workerOrigin, online, secure }) {
  const primary = [health.browser_error, health.browser_message].filter(Boolean).join(": ") || "記録なし";
  const fallback = [health.fallback_error, health.fallback_message].filter(Boolean).join(": ") || "記録なし";
  const response = health.http_status
    ? `HTTP ${health.http_status} / ${health.content_type || "type不明"} / schema ${health.api_schema_version ?? "不明"}`
    : "HTTP応答なし";
  return `UI ${uiBuild} / PWA ${origin} / Worker ${workerOrigin} / online ${online} / secure ${secure} / ${response} / fetch ${primary} / no-cors ${fallback}`;
}
