import {validBreath} from './stopwatch_breath.js';
import {StopWatchTransfer} from './stopwatch_transfer.js';

// C152 v1 (firmware 32cade6a)。利用者が選んだ未開封の Web Serial ポートを渡す。
// display_diag はセッションIDを返さない。hello は画面とゲーム状態を消去する。
// 接続だけでは何も転送しない。画像転送は明示操作後の startDaily に限定する。
const failure = code => Object.assign(new Error(code), {code});
const encoder = new TextEncoder();

// platformio.ini の BOARD_ID=30 と main.cpp の静的検査に合わせる。
function diagnostic(frame) {
  // 466 は画像キャンバスの一辺。ファームの display_ready と同じく画面はそれ以上を許容。
  if (!Number.isSafeInteger(frame.width) || frame.width < 466 ||
      !Number.isSafeInteger(frame.height) || frame.height < 466 ||
      frame.board !== 30 || typeof frame.image_ready !== 'boolean' ||
      typeof frame.display_ready !== 'boolean') throw failure('incompatible');
  if (!frame.display_ready) throw failure('displayInit');
  return {mode:'diagnostic', board:frame.board, imageReady:frame.image_ready};
}

function identify(frame) {
  if (frame.animation !== true || frame.heartbeat !== true) throw failure('incompatible');
  const expo = frame.expo === true;
  const features = ['animation', 'heartbeat'];
  if (frame.daily === true) features.push('daily');
  if (frame.daily === true && frame.breath_v === 1) features.push('breath');
  if (frame.blink === true) features.push('blink');
  if (expo) {
    features.push('expo');
    for (const key of ['replay','reveal','finale','linger','goodbye']) {
      if (frame[key] === true) features.push(key);
    }
  }
  return {mode:'session', features:Object.freeze(features)};
}

async function readFrames(reader, receive, transfer) {
  const decoder = new TextDecoder();

  for (;;) {
    const {value, done} = await reader.read();
    if (done) throw failure('offline');
    for (const ch of decoder.decode(value, {stream:true})) {
      if (ch !== '\n') {
        if (transfer.line.length >= 1600) throw failure('lineTooLong');
        transfer.line += ch;
        continue;
      }
      const raw = transfer.line;
      transfer.line = '';
      let frame;
      try { frame = JSON.parse(raw); } catch { continue; }
      if (frame?.v === 1) receive(frame);
    }
  }
}

export function createStopWatchAdapter(port, {resetDisplay = false} = {}) {
  let opening, reader, writer, reading, closing, reply;
  let owned = false;
  let closed = false;
  let report = null;
  let daily = null;
  const transfer = new StopWatchTransfer();

  async function probe({signal, onDisconnect}) {
    if (opening || closed) throw failure('busy');
    signal.throwIfAborted();
    opening = port.open({baudRate:921600}).then(() => { owned = true; });
    await opening;
    signal.throwIfAborted();
    if (closed) throw failure('disconnected');
    reader = port.readable.getReader();
    writer = port.writable.getWriter();

    const session = resetDisplay === true ? transfer.session : null;
    transfer.writer = writer;
    const request = session ? {v:1, type:'hello', session} : {v:1, type:'display_diag'};
    const bytes = encoder.encode('\n' + JSON.stringify(request) + '\n');
    reply = Promise.withResolvers();
    let answered = false;
    let failed, response;
    function receive(frame) {
      if (closed || signal.aborted) return;
      if (answered && frame.type === 'boot') throw failure('reboot');
      if (answered) {
        if (!session || frame.session !== session) return;
        if (frame.type === 'error') throw failure('rejected');
        if (transfer.waiting?.matches(frame)) transfer.waiting.resolve(frame);
        else if (daily?.committed && frame.type === 'offer') daily.onOffer(frame.operation_id);
        return;
      }
      if (session) {
        if (frame.session !== session) return;
        if (frame.type === 'error') {
          throw failure(frame.code === 'display_init' ? 'displayInit' : 'rejected');
        }
        if (frame.type !== 'ready') return;
        response = identify(frame);
      } else {
        if (frame.type !== 'display_diag') return;
        response = diagnostic(frame);
      }
      answered = true;
      reply.resolve();
    }

    // 監視は接続中も継続する。先に読み始め、write 完了より早い応答も拾う。
    reading = readFrames(reader, receive, transfer).catch(error => {
      if (closed || signal.aborted) return;
      failed = error;
      if (answered) onDisconnect();
      else reply.reject(error);
    });
    await Promise.all([reply.promise, writer.write(bytes)]);
    signal.throwIfAborted();
    if (failed) throw failed;
    if (closed) throw failure('disconnected');
    report = Object.freeze(response);
    return [];
  }

  // 端末の画像を交換するのは接続ごとに一回。失敗時はセッションごと閉じる。
  async function startDaily({frames, handshake, pulse, onOffer, onProgress}) {
    if (closed || daily || report?.mode !== 'session') throw failure('notConnected');
    const modern = report.features.includes('daily');
    const blink = report.features.includes('blink') && !!frames.closed;
    daily = {onOffer, committed:false};
    transfer.onProgress = onProgress;
    await transfer.upload('idle', frames.idle);
    if (handshake && frames.grip) await transfer.upload('grip', frames.grip);
    if (blink && frames.half) await transfer.upload('half', frames.half);
    if (blink) await transfer.upload('closed', frames.closed);
    const options = modern ? {daily:true, breathe:true, handshake, pulse:handshake && pulse} : {};
    await transfer.exchange({type:'image_commit', ...options},
      m => m.type === 'ack' && m.offset === 0 && m.stage === 'committed', 3);
    if (closed) throw failure('disconnected');
    daily.committed = true;
  }

  let sequence = 0;
  async function setBreath(value) {
    if (closed || !daily?.committed || !report.features.includes('breath')) throw failure('unsupported');
    if (transfer.waiting || !validBreath(value)) throw failure('invalid');
    const seq = ++sequence;
    const {inhale,top,exhale,rest,depth,vary} = value;
    await transfer.exchange({type:'breath',seq,inhale,top,exhale,rest,depth,vary},
      m => m.type === 'ack' && m.stage === 'breath' && m.offset === seq, 2, 650);
  }

  async function handResult(frame) {
    if (!daily?.committed || closed || frame.type !== 'result') throw failure('notConnected');
    await transfer.send(frame);
  }

  async function release() {
    // 選択直後の中断でも open 成功を待つ。他の所有者のポートは閉じない。
    try { await opening; } catch { return; }
    if (!owned) return;
    if (reader) {
      try { await reader.cancel(); } catch { /* 抜線時もロックを解放する */ }
      await reading;
      reader.releaseLock();
      reader = null;
    }
    if (writer) {
      try { await writer.abort(); } catch { /* 抜線済み */ }
      writer.releaseLock();
      writer = null;
    }
    await port.close();
    owned = false;
  }

  function close() {
    closed = true;
    transfer.closed = true;
    transfer.waiting?.resolve(null);
    daily = null;
    reply?.reject(failure('disconnected'));
    report = null;
    closing ??= release().catch(error => {
      closing = null;
      throw error;
    });
    return closing;
  }

  return {
    probe, close, startDaily, handResult, setBreath,
    get report() { return report; },
    perform() { throw failure('unsupported'); },
  };
}

// 設定パネルの「診断」用。手動の接続開始と区別し、診断後に必ずポートを返す。
// 選択前に管理器の占有チェックを通し、他の接続を切断しない。
export async function diagnoseStopWatch(link, selectPort) {
  let adapter;
  const {generation} = await link.connect(async signal => {
    const port = await selectPort(signal);
    signal.throwIfAborted();
    if (!port) return null;
    adapter = createStopWatchAdapter(port);
    return adapter;
  });
  const result = adapter.report;
  if (link.snapshot().generation !== generation || !result) throw failure('disconnected');
  await link.disconnect();
  return result;
}
