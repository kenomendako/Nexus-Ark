import {createBreathControls} from './stopwatch_breath.js';
import {watchFace} from './stopwatch_face.js';
import {dailyHand} from './stopwatch_hand.js';
import {createDeviceConnection} from './device_connection.js';
import {createStopWatchAdapter, diagnoseStopWatch} from './stopwatch_serial.js';
import {sameContext} from './room_context.js';
import {setSettingsActive} from './settings_activation.js';

function explain(error) {
  if (error.name === 'NotFoundError' || error.code === 'cancelled') return '端末の選択をキャンセルしました。';
  if (error.name === 'SecurityError' || error.name === 'NotAllowedError') return 'ブラウザでUSBポートの使用を許可してください。';
  if (error.code === 'incompatible') return '対応する応答を確認できません。C152とファームウェアの種類を確認してください。';
  if (error.code === 'displayInit') return '端末の画面を初期化できません。端末を再起動してください。';
  if (error.code === 'timeout') return '応答がありません。端末の起動を待ち、対応ファームウェアとケーブルを確認してください。';
  return '通信できません。別タブや握手ブリッジを閉じ、USBケーブルを確認して再診断してください。';
}

export function createDeviceSettings({host, api, read, write, room, epoch, name, back, changed}) {
  host.innerHTML = `
    <button type="button" class="text-button settings-category-back" id="devices-back">← 設定の分類へ戻る</button>
    <header class="settings-detail-header"><div>
      <p class="eyebrow" id="device-room"></p><h2>デバイス連携</h2>
    </div></header>
    <section class="settings-card" aria-labelledby="stopwatch-title">
      <div class="device-title"><h3 id="stopwatch-title">StopWatch C152</h3>
        <span class="settings-kind-badge" id="device-state"></span>
      </div>
      <p>USBで端末の表示状態と対応機能を確認します。接続後に、専用の待機画像や握手を選べます。</p>
      <div class="settings-effective" role="status" aria-atomic="true" id="device-message"></div>
      <div class="room-control-actions">
        <button type="button" class="primary-button" id="device-check">USB端末を診断</button>
        <button type="button" class="primary-button" id="device-connect" hidden>この端末に接続</button>
        <button type="button" class="secondary-button" id="device-close" hidden>切断</button>
      </div>
      <p class="settings-context-note" id="device-note"></p>
      <section id="device-daily" hidden aria-labelledby="device-daily-title">
        <h4 id="device-daily-title">一緒に過ごす</h4>
        <p>「アニメーション作成」で保存したStopWatch専用の待機画像と、対応する瞬きを送ります。切断後も端末に画像が残ることがあります。</p>
        <p id="device-support"></p>
        <fieldset id="device-options">
          <legend>この接続で使う機能</legend>
          <label><input id="device-hand" type="checkbox" autocomplete="off"> 手を差し出す・握り返す</label>
          <p>オンにすると握り返し画像も送ります。端末で手を差し出すとルームに記録され、判断設定により直近の会話などがGoogleに送信され、料金が発生する場合があります。握り返しが成立すると振動します。</p>
          <label id="device-pulse-option"><input type="checkbox" id="device-pulse" autocomplete="off" disabled> 握り返しを二拍の鼓動にする</label>
        </fieldset>
        <button id="device-start" class="primary-button" type="button">画像を送って開始</button>
        <p id="device-running" hidden></p>
        <section id="device-breath" hidden></section>
      </section>
      <details><summary>接続の準備と展示への切り替え</summary>
        <p>データ通信対応のUSBケーブルで接続し、C152のポートを選んでください。診断では表示を消す命令を送りませんが、USBを開くと端末が再起動する場合があります。</p>
        <p>通常接続は同じルームの会話に戻っても続きます。ルーム変更、認証解除、ページを離れたときに切断します。展示の鼓動ゲームや握手ブリッジを使う前にここで切断してください。</p>
      </details>
    </section>`;
  const get = id => host.querySelector('#device-' + id);
  const check = get('check'), connect = get('connect'), close = get('close');
  const hand = get('hand'), pulse = get('pulse');
  const breathing = createBreathControls(get('breath'), {read,write});
  let device = null, phase = 'setup';
  hand.onchange = () => {
    pulse.disabled = !hand.checked;
    if (!hand.checked) pulse.checked = false;
  };
  const context = () => ({room:room(), epoch:epoch()});
  let serial = 0, port = null, message = '';
  const link = createDeviceConnection({
    selected:room, epoch,
    onLost:() => { void release('接続が途切れました。端末の状態を確認して再診断してください。'); },
  });

  function render() {
    const {state} = link.snapshot();
    const idle = state === 'idle', connected = state === 'connected';
    const supported = !!navigator.serial?.requestPort && !!Promise.withResolvers;
    const ready = idle && !!port;
    get('room').textContent = room() ? 'ルーム　' + name() : 'ルーム未選択';
    get('state').textContent = {
      idle:ready ? '診断済み・未接続' : '未接続', selecting:'選択中', probing:'確認中',
      connected:'接続中', closing:'切断中', releaseFailed:'解放失敗',
    }[state];
    const modern = device?.report?.features.includes('daily');
    get('daily').hidden = !connected;
    get('support').textContent = modern ? '待機中はゆっくり呼吸します。'
      : 'このファームでは通常時の呼吸と二拍の鼓動は使えません。握り返しは短い振動です。';
    get('pulse-option').hidden = !modern;
    get('options').disabled = phase !== 'setup';
    get('start').hidden = phase !== 'setup';
    get('running').hidden = phase !== 'running';
    check.hidden = !idle;
    check.disabled = !supported || !room();
    check.textContent = ready ? '別の端末を診断' : 'USB端末を診断';
    check.className = ready ? 'secondary-button' : 'primary-button';
    connect.hidden = !ready;
    close.hidden = idle;
    close.disabled = state === 'closing';
    close.textContent = state === 'releaseFailed' ? '切断を再試行' : connected ? '切断' : '中止';
    get('message').textContent = state === 'releaseFailed' ? 'ポートを解放できません。切断を再試行してください。'
      : !supported ? 'USB接続にはPC版の最新のChromeまたはEdgeで localhost か HTTPS を開いてください。'
      : !room() ? '接続先のルームを選んでください。'
      : message || 'StopWatchをUSBでつなぎ、診断を開始してください。';
    get('note').textContent = ready ? '接続すると現在の端末画像が消え、握手とゲームの状態がリセットされます。'
      : connected ? '接続中はこのタブがUSBポートを使用します。'
      : '診断が終わるとUSBポートを解放します。';
    changed();
  }

  async function release(text = '') {
    const id = ++serial;
    breathing.stop();
    port = device = null;
    phase = 'setup';
    hand.checked = pulse.checked = false;
    pulse.disabled = true;
    get('running').textContent = '';
    message = '';
    const closing = link.disconnect();
    render();
    try {
      await closing;
      if (id === serial) message = text;
    } catch { /* releaseFailed は snapshot で表示する */ }
    if (id === serial) render();
  }

  async function start(resetDisplay) {
    const saved = context();
    if (!saved.room || link.snapshot().state !== 'idle') return;
    const target = port;
    if (resetDisplay && (!target || !window.confirm(
      name() + ' のStopWatchに接続しますか？\n端末の画像が消え、握手とゲームの状態がリセットされます。'))) return;
    const id = ++serial;
    const current = () => id === serial && sameContext(saved, context());
    port = null;
    try {
      if (resetDisplay) {
        const adapter = createStopWatchAdapter(target, {resetDisplay:true});
        message = '端末の応答を確認しています…';
        const opening = link.connect(() => adapter);
        render();
        await opening;
        if (!current()) return;
        device = adapter;
        const features = adapter.report.features;
        message = '端末の申告機能　' + ['アニメーション', '鼓動',
          ...(features.includes('blink') ? ['瞬き'] : []),
          ...(features.includes('expo') ? ['展示モード'] : [])].join('・');
      } else {
        let chosen;
        const result = await diagnoseStopWatch(link, async () => {
          message = 'C152のUSBポートを選んでください。';
          render();
          chosen = await navigator.serial.requestPort();
          if (current()) {
            message = '表示状態を確認しています…';
            render();
          }
          return chosen;
        });
        if (!current()) return;
        port = chosen;
        message = result.imageReady ? '表示用の画像があります。診断を終了しました。' : '画面は正常です。表示用の画像はありません。';
      }
    } catch (error) {
      if (current()) message = explain(error);
    } finally {
      if (current()) render();
    }
  }

  async function startDaily() {
    if (phase !== 'setup' || !device?.report || link.snapshot().state !== 'connected') return;
    const saved = context(), id = serial, adapter = device;
    const current = () => serial === id && sameContext(saved, context()) &&
      link.snapshot().state === 'connected';
    const status = text => {
      if (current()) {
        message = text;
        get('message').textContent = text;
      }
    };
    const handshake = hand.checked;
    const paired = handshake && pulse.checked && adapter.report.features.includes('daily');
    const blink = adapter.report.features.includes('blink');
    phase = 'loading';
    message = '保存した画像を確認しています…';
    render();
    try {
      const {frames} = await watchFace(api, saved.room, true, {grip:handshake, blink, current});
      if (!current()) return;
      phase = 'uploading';
      const onOffer = dailyHand({
        api, room:saved.room, enabled:handshake, current, status, send:adapter.handResult,
        failed:() => release('握手の結果を送れませんでした。もう一度診断してください。'),
      });
      await adapter.startDaily({frames, handshake, pulse:paired, onOffer, onProgress:status});
      if (!current()) return;
      phase = 'running';
      breathing.start(adapter,saved.room,current);
      message = '待機画像を送りました。会話画面に戻っても接続は続きます。';
      get('running').textContent = [
        frames.closed ? '瞬きあり' : '瞬きなし',
        handshake ? '手の印を長押しすると手を差し出せます。' : '握手はオフです。',
        '握手の設定を変えるには一度切断してください。',
        adapter.report.features.includes('breath') ? '' : '呼吸を調整するには対応ファームへの更新が必要です。',
      ].join('　');
      render();
    } catch {
      if (!current()) return;
      if (phase === 'loading') {
        phase = 'setup';
        message = '画像を準備できません。「アニメーション作成」でStopWatch専用の待機画像を保存してから、もう一度お試しください。';
        render();
      } else {
        await release('画像の転送に失敗しました。USB接続を確認し、もう一度診断してください。');
      }
    }
  }

  get('start').onclick = startDaily;
  check.onclick = () => start(false);
  connect.onclick = () => start(true);
  close.onclick = () => release(link.snapshot().state === 'connected' ? '切断しました。' : '接続を終了しました。');
  host.querySelector('#devices-back').onclick = back;
  window.addEventListener('pagehide', () => release());
  return {
    active:false, load:render,
    setActive(active) { setSettingsActive(this, active); },
    reset:() => release(), roomChanged:() => release(),
    get busy() { return link.snapshot().state !== 'idle'; },
  };
}
