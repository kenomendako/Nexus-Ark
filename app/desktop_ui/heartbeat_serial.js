// C152 展示ファームウェア v1。実行中の接続にだけ属する短いJSON行を交換する。
import {PLAY_MS} from './heartbeat_game.js';

import {StopWatchTransfer, delayError} from './stopwatch_transfer.js';

export class HeartbeatSerial extends StopWatchTransfer {
  constructor(port, onEvent, onFailure, onProgress=()=>{}) {
    super();
    this.port = port;
    this.onEvent = onEvent;
    this.onFailure = onFailure;
    this.onProgress = onProgress;
  }

  async connect(images, handshake, finale=false) {
    if (this.closed) return;
    await this.port.open({baudRate:921600});
    if (this.closed) return this.port.close();
    this.writer = this.port.writable.getWriter();
    this.reader = this.port.readable.getReader();
    this.readLoop().catch(error => this.fail(error));
    // 既存のPythonブリッジと同じく、前回の途中の行を切ってから開始。
    const ready = await this.exchange({type:'hello'}, m => m.type==='ready', 5);
    if (ready.heartbeat !== true || ready.animation !== true) {
      throw new Error('鼓動ゲーム対応のStopWatchが必要です。');
    }
    this.expo = ready.expo === true;
    this.handshake = this.expo && handshake;
    this.playMs = this.expo && ready.play_ms===PLAY_MS ? PLAY_MS : undefined;
    this.reveal = this.expo && ready.reveal===true;
    this.linger = this.reveal && ready.linger===true;
    // C152は接続時のfinaleと発表時のofferの両方で誘いを有効化する。
    // モデルを呼ぶかどうかはPC側のチェック欄だけで決める。
    this.finale = this.expo && (finale || this.linger) && ready.finale===true;
    this.goodbye = this.linger && ready.goodbye===true;
    this.replay = this.expo && ready.replay===true;
    for (const [slot,jpeg] of Object.entries(images.frames)) {
      if (slot==='idle' || (this.expo && (slot==='grip' ? this.handshake || this.finale : ready.blink===true))) {
        await this.upload(slot,jpeg);
      }
    }
    this.onProgress('StopWatchに画像を反映しています…');
    await this.exchange({type:'image_commit'}, m => m.type==='ack' && m.offset===0 && m.stage==='committed', 3);
    const mode = this.expo ? {expo:true, play_ms:this.playMs, handshake:this.handshake, breathe:!!images.custom, replay:this.replay,...(this.reveal ? {reveal:true} : {}),...(this.finale ? {finale:true} : {})} : {};
    await this.exchange({type:'game_enable',...mode}, m => m.type==='game_event' && m.stage==='ready', 3);
    this.enabled = true;
  }

  async readLoop() {
    const decoder = new TextDecoder();
    while (!this.closed) {
      const {value,done} = await this.reader.read();
      if (done) throw delayError();
      for (const ch of decoder.decode(value,{stream:true})) {
        if (ch!=='\n') {
          if (this.line.length >= 1600) throw new Error('StopWatchからの受信行が長すぎます。');
          this.line += ch;
          continue;
        }
        const raw=this.line;
        this.line='';
        let m;
        try { m=JSON.parse(raw); } catch { continue; }
        if (m?.v!==1 || this.closed) continue;
        if (m.type==='boot' && this.enabled) throw new Error('端末が再起動しました。接続し直してください。');
        if (m.session!==this.session) continue;
        if (m.type==='error') throw new Error('端末が転送を受け付けませんでした。');
        if (this.waiting?.matches(m)) this.waiting.resolve(m);
        else if (this.enabled && (m.type==='game_event' || (this.handshake && m.type==='offer'))) this.onEvent(m);
      }
    }
  }

  fail(error) {
    if (this.closed) return;
    this.onFailure(error);
    void this.close();
  }

  async close() {
    if (this.closed) return;
    this.closed = true;
    this.waiting?.resolve(null);
    if (!this.reader && !this.writer) return;
    try { await this.reader?.cancel(); } catch {}
    try { this.reader?.releaseLock(); } catch {}
    try { await this.writer?.abort(); } catch {}
    try { this.writer?.releaseLock(); } catch {}
    try { await this.port.close(); } catch {}
  }
}
