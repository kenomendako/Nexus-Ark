// 一つの管理器が一つのルームと端末を所有する。UIからの roomChanged/reset は
// 必ず通知する（A→B→A は selected() の比較だけでは検出できない）。
const failure = code => Object.assign(new Error(code), {code});

// 無応答の端末やキャンセル不能な処理を待ち続けない。遅着した結果は採用しない。
async function bounded(start, controller, timeoutMs) {
  const {signal} = controller;
  let rejectAbort;
  const cancelled = new Promise((_, reject) => {
    rejectAbort = () => reject(signal.reason);
    signal.addEventListener('abort', rejectAbort, {once:true});
  });
  const timer = timeoutMs && setTimeout(() => controller.abort(failure('timeout')), timeoutMs);
  try {
    signal.throwIfAborted();
    return await Promise.race([start(signal), cancelled]);
  } finally {
    clearTimeout(timer);
    signal.removeEventListener('abort', rejectAbort);
  }
}

// select は利用者操作中に同期的に呼ぶ。返すのは未開封のアダプターのみ。
// probe が開いた資源（遅れて開いたものを含む）は close が解放する。
// close は受信解除と停止も担い、失敗時に再試行できること。
export function createDeviceConnection({selected, epoch, timeoutMs = 5000, onLost}) {
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) throw new RangeError('timeoutMs');
  let current = null;
  let generation = 0;

  function snapshot() {
    return {
      state: current?.state ?? 'idle',
      room: current?.room ?? null,
      generation,
      capabilities: current?.state === 'connected' ? [...current.capabilities] : [],
    };
  }

  function check(session) {
    if (session !== current || session.life.signal.aborted ||
        session.room !== selected() || session.epoch !== epoch()) {
      throw failure('stale');
    }
  }

  function disconnect() {
    const session = current;
    if (!session) return Promise.resolve();
    if (session.closing) return session.closing;
    session.state = 'closing';
    session.closing = Promise.resolve().then(async () => {
      try {
        await session.device?.close();
        current = null;
      } catch (error) {
        session.state = 'releaseFailed';
        session.closing = null;
        throw error;
      }
    });
    session.life.abort(failure('disconnected'));
    session.pending?.abort(failure('disconnected'));
    return session.closing;
  }

  async function connect(select) {
    if (current) throw failure('busy');
    const room = selected();
    if (!room) throw failure('noRoom');
    const session = {
      room, epoch:epoch(), state:'selecting', life:new AbortController(),
      capabilities:[], lastId:0,
    };
    current = session;
    generation++;
    try {
      // 利用者の選択時間には端末応答のタイムアウトを適用しない。
      const device = await bounded(select, session.life);
      check(session);
      if (!device) throw failure('cancelled');
      session.device = device;
      session.state = 'probing';
      const capabilities = await bounded(signal => device.probe({
        signal,
        onDisconnect() {
          // 抜線時の解放失敗は snapshot から確認・再試行できる。
          if (session === current && !signal.aborted) {
            void disconnect().catch(() => {});
            onLost?.();
          }
        },
      }), session.life, timeoutMs);
      check(session);
      if (!Array.isArray(capabilities) ||
          Array.from(capabilities).some(name => typeof name !== 'string' || !name.trim())) {
        throw failure('invalidCapabilities');
      }
      session.capabilities = [...new Set(capabilities)];
      session.state = 'connected';
      return snapshot();
    } catch (error) {
      if (session === current && session.state !== 'releaseFailed') await disconnect();
      throw error;
    }
  }

  // 呼び出し側は接続時の generation と、その接続内で単調増加する操作IDを渡す。
  // stop は進行中の要求を中断する。端末側でも遅延した命令の実行を防ぐこと。
  async function perform(connection, id, action) {
    const session = current;
    if (!session || session.state !== 'connected' || connection !== generation) {
      throw failure('notConnected');
    }
    if (!Number.isSafeInteger(id) || id <= session.lastId) throw failure('invalidId');
    if (action !== 'stop' && !session.capabilities.includes(action)) throw failure('unsupported');
    if (session.pending && (action !== 'stop' || session.stopping)) throw failure('busy');
    const controller = new AbortController();
    const prior = session.pending;
    session.pending = controller;
    session.stopping = action === 'stop';
    session.lastId = id;
    prior?.abort(failure('stopped'));
    try {
      check(session);
      const result = await bounded(signal => session.device.perform({id, action, signal}),
        controller, timeoutMs);
      check(session);
      controller.signal.throwIfAborted();
      if (result?.id !== id || !['sent','accepted','confirmed','unknown'].includes(result.status)) {
        throw failure('invalidReply');
      }
      return {id, status:result.status};
    } catch (error) {
      if (current === session && session.pending === controller && session.state === 'connected') {
        await disconnect();
      }
      throw error;
    } finally {
      if (session.pending === controller) session.pending = null;
    }
  }

  return {snapshot, connect, perform, disconnect, roomChanged:disconnect, reset:disconnect};
}
