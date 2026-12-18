// C152 展示ファームウェア v1。実行中の接続にだけ属する短いJSON行を交換する。
import {PLAY_MS} from './heartbeat_game.js';

const encoder = new TextEncoder();
const frameNames={idle:'待機',grip:'握り返し',half:'半目',closed:'閉じ目'};
class ReplyTimeout extends Error {}
const delayError = step => new Error('StopWatchの応答がありません。'+(step ? '（'+step+'）' : '')+'接続し直してください。');

export class HeartbeatSerial {
  constructor(port, onEvent, onFailure, onProgress=()=>{}) {
    this.port = port;
    this.onEvent = onEvent;
    this.onFailure = onFailure;
    this.onProgress = onProgress;
    this.line = '';
    // 接続の識別専用。最大オフセットでも通常のACKをUSBの1パケット（64バイト）以内にする。
    // 握手とラウンドの操作IDには従来どおり端末発行のUUIDを使用する。
    this.session = btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(9))))
      .replaceAll('+','-').replaceAll('/','_');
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

  async upload(slot,jpeg) {
    if (!jpeg.length || jpeg.length > 200000) throw new Error('端末画像のサイズを確認してください。');
    // image_end のACKが欠けると端末はすでにJPEGを展開済みかもしれない。
    // 終端だけの再送はせず、同じスロットを初期化し直す。先に転送した絵は維持する。
    for (let pass=0; pass<3; pass++) {
      const title=frameNames[slot]+'画像'+(pass ? '（再転送 '+pass+'）' : '');
      try {
        await this.uploadFrame(slot,jpeg,title);
        return;
      } catch (error) {
        if (!(error instanceof ReplyTimeout) || this.closed) throw error;
        if (pass===2) throw delayError(title+'・'+error.message);
      }
    }
  }

  async uploadFrame(slot,jpeg,title) {
    this.onProgress(title+'を準備しています…');
    const ack = (offset, stage) => m => m.type==='ack' && m.offset===offset && m.stage===stage;
    await this.exchange({type:'image_begin', slot, size:jpeg.length}, ack(0), 3);
    for (let offset=0; offset<jpeg.length; offset+=120) {
      if (offset%1920===0) this.onProgress(title+'を転送中… '+Math.floor(100*offset/jpeg.length)+'%');
      const bytes = jpeg.subarray(offset, offset+120);
      const data = btoa(String.fromCharCode(...bytes));
      // 同一断片の再送を受け付ける端末なので、応答が欠けた場合だけ短く待って再試行する。
      await this.exchange({type:'image_chunk', offset, data}, ack(offset+bytes.length), 5, 300);
    }
    this.onProgress(title+'を端末で展開しています…');
    await this.exchange({type:'image_end'}, ack(jpeg.length,'decoded'), 1, 1500);
  }

  async send(fields, newLine=false) {
    if (this.closed) throw delayError();
    const line = JSON.stringify({v:1,session:this.session,...fields})+'\n';
    const bytes = encoder.encode((newLine ? '\n' : '')+line);
    if (bytes.length > 256) throw new Error('USB送信サイズを超えました。');
    let timer;
    try {
      await Promise.race([this.writer.write(bytes), new Promise((_, reject) => {
        timer = setTimeout(() => reject(delayError()), 2500);
      })]);
    } finally { clearTimeout(timer); }
  }

  async exchange(fields, matches, attempts=1, timeout=attempts>1 ? 1100 : 3500) {
    for (let attempt=0; attempt<attempts; attempt++) {
      if (this.closed) throw delayError();
      // 直前の応答が途中で切れた場合に、次のJSON行まで巻き込んで捨てない。
      const sync = attempt>0 || fields.type==='image_begin' || fields.type==='hello';
      if (sync) this.line='';
      // 高速な端末からwrite完了前にACKが届く場合にも備える。
      const reply = new Promise(resolve => { this.waiting = {matches,resolve}; });
      let timer;
      try {
        await this.send(fields,sync);
        const frame = await Promise.race([reply, new Promise(resolve => {
          // 通常は数msで返る画像断片のみ、最初の再送を早める。以後は余裕を持って待つ。
          const wait = fields.type==='image_chunk' && attempt===0 ? 80 : timeout;
          timer = setTimeout(resolve, wait);
        })]);
        if (frame) return frame;
      } finally {
        clearTimeout(timer);
        this.waiting = null;
      }
    }
    const step={hello:'接続開始',image_begin:'転送開始',image_chunk:'転送中 '+fields.offset+' B',
      image_end:'展開',image_commit:'画像反映',game_enable:'ゲーム準備'}[fields.type];
    if (fields.type==='image_begin' || fields.type==='image_chunk' || fields.type==='image_end') {
      throw new ReplyTimeout(step);
    }
    throw delayError(step);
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
