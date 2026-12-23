export const roundId=/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/i;

// 対応する一度の握り返しだけを端末の振動にする。説明や会話は転送しない。
export function checkHand(data,room,id) {
  if (data?.version!==1 || data.type!=='avatar.hand_offer' || data.room_id!==room ||
      data.operation_id!==id || data.region_id!=='hand') return 'undetermined';
  if (['pending','off','declined'].includes(data.result)) return data.result;
  if (data.result!=='returned' || !Array.isArray(data.events)) return 'undetermined';
  const timestamp=value=>typeof value==='string' && /T.*(Z|[+-]\d\d:\d\d)$/.test(value)
    ? Date.parse(value) : NaN;
  const span=timestamp(data.resolved_at)-timestamp(data.offered_at);
  const proof=data.events.filter(e=>e?.type==='avatar.hand_returned' &&
    e.event_id===id+':returned' && e.occurred_at===data.resolved_at);
  return span>=0 && span<12000 && proof.length===1 ? 'returned' : 'undetermined';
}

// 端末側の待ち時間10秒以内に結果を返す。POST の成否が不明でも再POSTしない。
export function dailyHand({api, room, enabled, current, send, status, failed}) {
  const seen = new Set();
  let pending = false;
  return async id => {
    if (!current() || pending || typeof id !== 'string' || !roundId.test(id) || seen.has(id)) return;
    seen.add(id);
    pending = true;
    const deadline = performance.now() + 9000;
    let timer;
    try {
      let result = 'off';
      if (enabled) {
        status('手を差し出しました。返事を待っています…');
        const timeout = new Promise(resolve => {
          timer = setTimeout(() => resolve(null), 9000);
        });
        let first = true;
        while (current()) {
          let data;
          try {
            const request = first ? api.handOffer(room,{operation_id:id,region_id:'hand'})
                                  : api.handOfferResult(room,id);
            data = await Promise.race([request, timeout]);
          } catch {
            data = undefined;
          }
          if (!current()) return;
          result = data === undefined ? 'pending' : checkHand(data,room,id);
          if (performance.now() >= deadline || data === null) {
            result = 'undetermined';
            break;
          }
          if (result !== 'pending') break;
          first = false;
          await Promise.race([new Promise(resolve => setTimeout(resolve,450)), timeout]);
          if (performance.now() >= deadline) {
            result = 'undetermined';
            break;
          }
        }
      }
      if (!current()) return;
      const vibrate = result === 'returned';
      await send({type:'result', operation_id:id, result, vibrate, event_id:vibrate ? id+':returned' : ''});
      if (current()) status({
        returned:'手を握り返してくれました。', declined:'今回は見送りました。',
        off:enabled ? '握り返しの判断がオフです。' : '握手はオフです。',
        undetermined:'返事を確認できませんでした。',
      }[result]);
    } catch {
      if (current()) failed();
    } finally {
      clearTimeout(timer);
      pending = false;
    }
  };
}
