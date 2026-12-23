export function responseNotificationText(speaker) {
  return `${speaker}からのメッセージがあります。`;
}

export function formatResponseNotification(speaker, reply, previewEnabled) {
  if (!previewEnabled) {
    return responseNotificationText(speaker);
  }
  const excerpt = String(reply || "").replace(/\s+/g, " ").trim();
  if (!excerpt) {
    return responseNotificationText(speaker);
  }
  const limit = 42;
  const clipped = excerpt.length > limit ? `${excerpt.slice(0, limit).trim()}...` : excerpt;
  return `${speaker}「${clipped}」`;
}

export function describePushDevices(response) {
  const subscriptions = Array.isArray(response?.subscriptions) ? response.subscriptions : [];
  const deviceText = subscriptions
    .slice(0, 3)
    .map((item, index) => {
      const label = item.endpoint_host || `Push端末 ${index + 1}`;
      const failures = Number(item.failure_count || 0);
      return failures > 0 ? `${label}(失敗${failures})` : label;
    })
    .join(", ");
  const cleanupText = response?.cleaned_count ? ` / 古い購読掃除 ${response.cleaned_count}` : "";
  return `Push保存: subscriptions=${response?.subscription_count || 0}${deviceText ? ` / ${deviceText}` : ""}${cleanupText}`;
}
