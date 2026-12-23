export function resolveExpression({config, finishedReply, touchPin, exhibition, context}, state) {
  const reply = config && !state?.thinking && state?.reply?.id !== finishedReply ? state?.reply : null;
  if (touchPin && (config?.mode === 'video' ||
      config?.images[touchPin.slot]?.version !== touchPin.version)) touchPin = null;
  // 展示の一時表情は、応答履歴・タッチの固定・保存設定に書き込まない。
  const temporary = exhibition?.room === context.room ? exhibition.slot : null;
  const slot = temporary || touchPin?.slot || (state?.thinking ? 'thinking' : reply?.expression || 'idle');
  return {reply, touchPin, slot};
}

export function selectExpressionAsset({activeVideo, videoMode, profile, idle, show, slot}) {
  const selected = activeVideo ||
    (videoMode ? [profile,idle,show] : [show,idle,profile]).find(item=>item?.url);
  const selectedSlot = !selected ? null :
    selected === show ? slot : selected === idle ? 'idle' : selected === profile ? 'profile' : null;
  return {selected, selectedSlot};
}

export function touchImageKey(info, asset) {
  return info?.original_sha256 || asset?.hash || (info?.source === 'registered' ? info.version : null);
}
