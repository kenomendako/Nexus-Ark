const encoder = new TextEncoder();
const frameNames={idle:'待機',grip:'握り返し',half:'半目',closed:'閉じ目'};
class ReplyTimeout extends Error {}
export const delayError = step => new Error('StopWatchの応答がありません。'+(step ? '（'+step+'）' : '')+'接続し直してください。');

export class StopWatchTransfer {
  constructor() {
    this.line = '';
    // 接続の識別専用。最大オフセットでも通常のACKをUSBの1パケット（64バイト）以内にする。
    // 握手とラウンドの操作IDには従来どおり端末発行のUUIDを使用する。
    this.session = btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(9))))
      .replaceAll('+','-').replaceAll('/','_');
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
}
