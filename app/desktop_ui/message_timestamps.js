export function messageTimestamp(timestamp, provisional=false) {
  const date=typeof timestamp==='string'?new Date(timestamp):null;
  if(!date || Number.isNaN(date.getTime()))return null;
  const hasOffset=/(?:Z|[+-]\d\d:\d\d)$/i.test(timestamp);
  // 時差なしの旧ログは端末側DSTなどで時計時刻を補正せず、そのまま表示する。
  const wallClock=!hasOffset && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?$/.test(timestamp);
  const label=wallClock?timestamp.slice(0,19).replaceAll('-','/').replace('T',' '):
    date.toLocaleString('ja-JP',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
  const title=provisional?'端末で送信を開始した時刻（正式な保存時刻ではありません）':
    hasOffset?`表示時刻: ${Intl.DateTimeFormat().resolvedOptions().timeZone}`:'保存ログの時刻（タイムゾーン記録なし）';
  return {label,title};
}
