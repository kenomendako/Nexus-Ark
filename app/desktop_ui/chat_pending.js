export function canAutoReleasePending(s) {
  // 復元不能な応答の保留解除には、所有者の明示確認が必要。
  if (s.receipt?.state === 'response_unavailable') return false;
  return Boolean(s.pending && s.receipt?.can_continue && !s.receipt?.response_saved
    && !['sending','waiting'].includes(s.phase));
}

export function isInlineReplyTarget(message, s) {
  if (s.receipt?.state === 'response_unavailable') return false;
  const id=message?.client_message_id;
  return Boolean(id && message.role==='user' && (message.edit_token || message.delete_token) && s.pending?.id===id
    && s.summary?.reply_card?.client_message_id===id && s.receipt?.can_continue && !s.receipt?.response_saved);
}

export function pendingStatus(s) {
  switch (s.phase) {
    case 'loading': return '状態を確認中';
    case 'sending': return '送信中';
    case 'waiting': return '応答を待っています';
    case 'not_found': return 'サーバー未受領';
    case 'failed': return '保存失敗';
    case 'interrupted': return '処理中断';
    case 'projection_required': return '応答の復旧待ち';
    case 'postprocessing': return s.receipt?.next_poll_after_ms ? '応答保存済み・状態確認中' : '応答保存済み・後続処理は未確認';
    case 'response_unavailable': return '応答を復元できません';
    default: return '結果不明';
  }
}

export function stoppableRequest(s) {
  if (!s.pending?.id || !s.pending.recovery_context || s.regenPending) return null;
  if (s.phase==='sending' && s.busy) return s.pending.id;
  if (s.phase==='waiting' && s.receipt?.client_message_id===s.pending.id &&
      ['accepted','user_saved','running'].includes(s.receipt.state)) return s.pending.id;
  return null;
}
