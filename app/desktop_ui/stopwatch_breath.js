// 保存するのはブラウザのルーム別プリセットだけ。握手や二拍の選択は含めない。
const fields = [
  ['inhale','吸う',600,3000,1200],
  ['top','吸った後の間',0,1500,200],
  ['exhale','吐く',600,3000,1400],
  ['rest','吐いた後の間',0,2000,600],
  ['depth','呼吸の深さ',1,5,3],
];
const defaults = Object.freeze({...Object.fromEntries(fields.map(([key,,,,value])=>[key,value])), vary:false});
const seconds = ms => (ms/1000).toFixed(1)+'秒';
const step = k => k === 'depth' ? 1 : 100;

export function validBreath(value) {
  return typeof value?.vary === 'boolean' && fields.every(([key,,min,max]) =>
    Number.isInteger(value[key]) && value[key]>=min && value[key]<=max && value[key]%step(key)===0);
}

export function createBreathControls(host, {read,write}) {
  host.innerHTML = `
    <div class="device-title"><h4>呼吸のリズム</h4><strong id="breath-period"></strong></div>
    <p>スライダーを動かすと、接続中のStopWatchに反映されます。</p>
    ${fields.map(([key,label,min,max])=>`
      <div class="breath-row">
        <label for="breath-${key}">${label}</label>
        <input type="range" id="breath-${key}" min="${min}" max="${max}" step="${step(key)}">
        <output for="breath-${key}" id="breath-${key}-value"></output>
      </div>`).join('')}
    <label><input id="breath-vary" type="checkbox"> 自然な揺らぎ</label>
    <p>オンにすると、吸う時間と吐く時間が一呼吸ごとに最大6%変わります。間の長さは変わりません。</p>
    <div class="room-control-actions">
      <button type="button" class="primary-button" id="breath-save">このブラウザに保存</button>
      <button type="button" class="secondary-button" id="breath-reset">標準に戻す</button>
      <button type="button" class="secondary-button" id="breath-retry" hidden>反映を再試行</button>
    </div>
    <p id="breath-state" role="status"></p>`;
  const get = id => host.querySelector('#breath-'+id);
  let session;
  function show(value) {
    for (const [key] of fields) {
      const input = get(key);
      input.value = value[key];
      const label = key === 'depth' ? '上下各'+value[key]+'px' : seconds(value[key]);
      get(key+'-value').textContent = label;
      input.setAttribute('aria-valuetext',label);
    }
    get('vary').checked = value.vary;
    get('period').textContent = (value.vary ? '基準 ' : '一呼吸 ')+
      seconds(value.inhale+value.top+value.exhale+value.rest);
  }
  function stop() {
    if (session) clearTimeout(session.timer);
    session = null;
    host.hidden = true;
  }
  function queue(value,wait=100) {
    const s = session;
    if (!s?.current()) return;
    show(value);
    s.value = value;
    get('save').disabled = true;
    get('retry').hidden = true;
    get('state').textContent = '反映中…';
    // ドラッグ中も定期的に最新の値を反映し、同時送信はしない。
    if (s.busy || s.timer !== undefined) return;
    const send = async () => {
      s.timer = undefined;
      if (session !== s || !s.current() || s.busy) return;
      s.busy = true;
      const target = s.value;
      try {
        await s.adapter.setBreath(target);
        if (session !== s || !s.current() || target !== s.value) return;
        get('save').disabled = false;
        get('state').textContent = '反映済み。保存すると次回もこのルームで使えます。';
      } catch {
        if (session !== s || !s.current() || target !== s.value) return;
        get('retry').hidden = false;
        get('state').textContent = '反映を確認できません。接続を確認して再試行してください。';
      } finally {
        s.busy = false;
        if (session === s && s.current() && s.value !== target) {
          s.timer = setTimeout(send,100);
        }
      }
    };
    s.timer = setTimeout(send,wait);
  }
  for (const [key] of fields) get(key).oninput = () => {
    if (session) queue({...session.value,[key]:Number(get(key).value)});
  };
  get('vary').onchange = () => {
    if (session) queue({...session.value,vary:get('vary').checked});
  };
  get('reset').onclick = () => queue({...defaults},0);
  get('retry').onclick = () => { if (session) queue({...session.value},0); };
  get('save').onclick = () => {
    if (!session?.current() || get('save').disabled) return;
    get('state').textContent = write(session.key,session.value)
      ? 'このブラウザに、今のルームの呼吸を保存しました。'
      : 'ブラウザに保存できませんでした。現在の接続では引き続き使えます。';
  };
  return {
    stop,
    start(adapter,room,current) {
      stop();
      if (!adapter.report.features.includes('breath')) return;
      const key = 'stopwatch.breath.v1.'+encodeURIComponent(room);
      const value = read(key,null);
      session = {key,adapter,current};
      host.hidden = false;
      queue(validBreath(value) ? value : {...defaults},0);
    },
  };
}
