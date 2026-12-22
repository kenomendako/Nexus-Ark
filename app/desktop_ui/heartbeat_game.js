// 個人のエピソードはファイル選択時だけ読み込む。組み込み問題は架空の動作確認用。
export const sample = {
  intro:'……ようこそ。今から私が語る話は二つ。だが、嘘はそのうちの一つだけだ。\n言葉の裏まで見抜く自信はあるかい？',
  truth:'今朝、私が選んだのは紅茶だ。',
  lie:'今朝、私が選んだのは珈琲だ。',
  hit:'……おや。君には、どこまで聴こえていたのかな？',
  miss:'ふふ、そちらを選んだか。',
};

function parseTopic(source) {
  const topic = {};
  for (const field of Object.keys(sample)) {
    const value=source?.[field];
    if (typeof value!=='string' || !value.trim() || value.length>80 || /[\u0000-\u001f]/.test(value)) {
      throw new Error('各項目は80文字以内の1行で指定してください。');
    }
    topic[field]=value.trim();
  }
  if (topic.truth===topic.lie) throw new Error('二つの話が同じです。');
  if (source.memory!==undefined) {
    if (typeof source.memory!=='string' || !source.memory.trim() ||
        source.memory.length>240 || /[\u0000-\u001f]/.test(source.memory)) {
      throw new Error('背景の思い出は240文字以内の1行で指定してください。');
    }
    topic.memory=source.memory.trim();
  }
  return topic;
}

const handGoodbyes=[
  '……心地よい手だったよ。\n今日この書斎で過ごした時間を、少しだけ覚えていておくれ。\n……またいつでも、扉を叩くといい。',
  '……いい握手だったよ。私の鼓動の嘘と真実、楽しんでもらえたかな？\nまたいつでも、この書斎へ遊びにおいで。',
  '……ありがとう、温かな手だったよ。\n今日ここで聴いた私の鼓動を、どうか忘れないで。\n……また逢おう、客人。',
];
const parting='楽しい駆け引きだったよ。\nまたいつでも、この書斎の扉を叩いておくれ。';
const handInvitation='……よければ最後に、その手を預けてくれるかい？';

function parseLine(value,limit) {
  if (typeof value!=='string') throw new Error('台詞は文字列で指定してください。');
  const normalized=value.replace(/\r\n/g,'\n');
  const line=normalized.trim();
  if (!line || [...line].length>limit || /[\u0000-\u0009\u000b-\u001f]/.test(normalized)) {
    throw new Error('台詞の長さか制御文字を確認してください。');
  }
  return line;
}

function parseGoodbyes(source) {
  if (!source || typeof source!=='object' || Array.isArray(source)) {
    throw new Error('goodbyes はオブジェクトで指定してください。');
  }
  const result={};
  for (const [key,value] of Object.entries(source)) {
    if (key==='invitation') {
      result.invitation=parseLine(value,160);
    } else if (key==='hand' || key==='parting') {
      const lines=Array.isArray(value) ? value : [value];
      if (!lines.length || lines.length>10) throw new Error('挨拶は1〜10件です。');
      result[key]=lines.map(line=>parseLine(line,240));
    } else {
      throw new Error('未知の挨拶項目です。');
    }
  }
  return result;
}

// 端末の再接続や通常握手でも同じ順番を保つ。出題済みにするのはAの初回再生時だけ。
export class TopicDeck {
  constructor(topics=[sample],goodbyes=null) {
    this.topics=topics;
    this.remaining=[];
    this.goodbyes=goodbyes;
    this.previousGoodbye={};
  }

  get invitation() {
    return this.goodbyes?.invitation ?? handInvitation;
  }

  nextGoodbye(shookHands) {
    const key=shookHands ? 'hand' : 'parting';
    const lines=this.goodbyes?.[key] ?? (shookHands ? handGoodbyes : [parting]);
    const choices=lines.filter(line=>line!==this.previousGoodbye[key]);
    const line=choices.length ? choices[Math.floor(Math.random()*choices.length)] : lines[0];
    this.previousGoodbye[key]=line;
    return line;
  }

  peek() {
    if (!this.remaining.length) {
      const pool=this.remaining=[...this.topics];
      for (let i=pool.length-1;i>0;i--) {
        const j=Math.floor(Math.random()*(i+1));
        [pool[i],pool[j]]=[pool[j],pool[i]];
      }
      // 周回をまたいで直前と同じ問題を出さない。
      const last=pool.length-1;
      if (last>0 && pool[last]===this.previous) {
        const j=Math.floor(Math.random()*last);
        [pool[last],pool[j]]=[pool[j],pool[last]];
      }
    }
    return this.remaining.at(-1);
  }

  take() {
    this.previous=this.peek();
    return this.remaining.pop();
  }
}

export function readDeck(text,bytes) {
  const source=JSON.parse(text);
  const bundle=source?.topics!==undefined;
  const content=bundle ? source.topics : source;
  const rows=Array.isArray(content) ? content : [content];
  if (!bundle && rows.length===1 && bytes>8192) throw new Error('単独のお題は8 KiB以内です。');
  const goodbyes=bundle && source.goodbyes!==undefined ? parseGoodbyes(source.goodbyes) : null;
  if (!rows.length || rows.length>30) throw new Error('お題は1〜30問です。');
  const topics=rows.map(parseTopic);
  const pairs=new Set(topics.map(t=>JSON.stringify([t.truth,t.lie].sort())));
  if (pairs.size!==topics.length) throw new Error('お題が重複しています。');
  return new TopicDeck(topics,goodbyes);
}

const roundId=/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/i;
export const PLAY_MS=4000;
const LEGACY_MS=2400;
export const RESULT_MS=2500;
const GOODBYE_MS=9000;
const GRIP_MS=1000;
// C152のchecking上限14秒からUSBの往復・描画の余裕を引く。
const CHECK_BUDGET_MS=12500;
const MIN_REACTION_MS=1000;
const REVEAL_MS=1600; // C152の結果表示から握手案内までの時間と合わせる

// 対応する一度の握り返しだけを端末の振動にする。説明や会話は転送しない。
function checkHand(data,room,id) {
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

export class HeartbeatGame {
  constructor({deck, render, send, simulated, onFailure, expo=false, hand=null, replay=false, reveal=false, linger=false, goodbye=false, playMs, finale=null}) {
    Object.assign(this, {deck,render,send,simulated,onFailure,expo,hand,finale});
    this.playMs=simulated || (expo && playMs===PLAY_MS) ? PLAY_MS : LEGACY_MS;
    this.reveal=simulated || (expo && reveal);
    this.linger=simulated || (this.reveal && linger);
    this.goodbye=simulated || (this.linger && goodbye);
    this.canReplay=simulated || (expo && replay);
    this.seen=new Set();
    this.idle();
  }

  show(stage, delay, next) {
    clearTimeout(this.timer);
    this.stage=stage;
    this.render(this);
    if (delay) this.timer=setTimeout(next, delay);
  }

  idle() {
    this.topic=this.deck.peek();
    this.round=null;
    this.cycle=0;
    this.handResult=null;
    this.scored=null;
    this.reaction=null;
    this.lastReply=null;
    this.lines=null;
    this.choice=null;
    this.lie=null;
    this.show('idle');
  }

  reply(frame) {
    if (this.cycle) frame={...frame,cycle:this.cycle};
    this.lastReply=frame;
    this.send(frame);
  }

  play(side) {
    const round=this.round;
    const pattern=side===this.lie ? 2 : 1;
    this.show('play_'+side);
    this.reply({type:'game_state', round, stage:'play_'+side.toLowerCase(),pattern});
    this.timer=setTimeout(() => {
      if (this.round!==round) return;
      this.show(side==='A' ? 'next' : 'answer', this.simulated ? 40000 : 43000, () => {
        // 実機がtimeoutを通知しない場合は同期を失っている。PCだけで新しい問題を始めない。
        if (this.simulated) this.idle();
        else this.onFailure(new Error('端末の進行を確認できません。接続し直してください。'));
      });
    }, this.playMs);
  }

  get available() {
    return ['idle','result','hand_result','farewell','accepted','goodbye'].includes(this.stage);
  }

  get comment() {
    return this.reaction?.comment || (this.choice===this.lie ? this.topic.hit : this.topic.miss);
  }

  react(round, reaction) {
    this.reaction=reaction;
    const reading=Math.min(3200,Math.max(2000,1500+this.comment.length*30));
    const remaining=this.checkDeadline-performance.now();
    this.reactionMs=this.reveal ? Math.max(MIN_REACTION_MS,Math.min(reading,remaining)) : 1400;
    this.show('reaction',this.reactionMs,()=>{
      // 25秒の誘いに対応する展示とPC練習では、固定台詞でも手を差し出す。
      const offer=this.linger || reaction?.offer_hand===true;
      // 端末には発表まで正誤と握手の意向を渡さない。従来機のみ回答時の即時採点が必要。
      if (this.reveal) {
        this.reply({type:'game_state',round,stage:'reveal',correct:this.choice===this.lie,offer,
          ...(offer && this.linger ? {linger:true} : {}),
          ...(this.goodbye ? {goodbye:true} : {})});
      }
      if (!this.finale && !offer) return this.show('result',RESULT_MS,()=>this.idle());
      this.show('revealed',REVEAL_MS,()=>{
        if (!this.reveal) this.reply({type:'game_state',round,stage:'farewell',offer});
        // 実機の終了通知を優先し、通知が欠けたときだけ少し遅れて待機に戻る。
        if (!offer) {
          return this.show('farewell',4800,()=>this.idle());
        }
        const inviteMs=this.linger ? 25000 : 9000;
        this.show('invited',inviteMs+(this.simulated ? 0 : 500),()=>{
          if (this.goodbye) this.sayGoodbye(false);
          else this.idle();
        });
      });
    });
  }

  sayGoodbye(shookHands) {
    this.shookHands=shookHands;
    this.show('goodbye',GOODBYE_MS+(this.simulated ? 0 : 300),()=>this.idle());
  }

  skipInvitation(round) {
    if (!this.linger || this.stage!=='invited' || this.round!==round) return;
    if (this.simulated) return this.sayGoodbye(false);
    // 手元で先に成立した握手は取り消さない。端末の応答まで現在の表示を保つ。
    this.requestTransition('skip');
  }

  dismiss(round) {
    if (this.stage!=='goodbye' || this.round!==round) return;
    if (this.simulated) return this.idle();
    this.requestTransition('dismiss');
  }

  requestTransition(stage) {
    const {round,cycle,stage:from}=this;
    const send=()=>this.send({type:'game_state',round,cycle,stage});
    send();
    setTimeout(()=>{
      if (this.stage===from && this.round===round) send();
    },350);
  }

  async finish(round) {
    const {api,room,current}=this.finale;
    const resolve=reaction=>{
      if (!current() || this.round!==round || this.stage!=='thinking') return;
      this.react(round,reaction);
    };
    // 従来版の端末は回答から12秒で待機に戻る。感想・発表の3秒を残す。
    const wait=this.checkDeadline-performance.now()-MIN_REACTION_MS;
    this.show('thinking',this.reveal ? Math.max(1,wait) : 8500,()=>resolve(null));
    const pause=new Promise(done=>setTimeout(done,950));
    let reaction=null;
    try {
      const data=await api.heartbeatFinale(room,{
        round_id:round,a:this.lines.A,b:this.lines.B,lie:this.lie,choice:this.choice,
        replays:this.cycle,practice:this.topic===sample,use_core_memory:true,
        ...(this.topic.memory ? {memory:this.topic.memory} : {}),
      });
      const value=data?.reaction;
      if (typeof value?.comment==='string' && value.comment.trim() &&
          typeof value.offer_hand==='boolean' && typeof value.expression==='string') reaction=value;
    } catch { /* 判断を取得できなかった回は固定の台詞のみ。 */ }
    await pause;
    resolve(reaction);
  }

  async offer(id) {
    if (!this.hand || !this.available || typeof id!=='string' || !roundId.test(id) ||
        this.seen.has(id) || !this.hand.current()) return;
    this.seen.add(id);
    this.round=id;
    const {api,room,current}=this.hand;
    const deadline=performance.now()+9000;
    const active=()=>this.stage==='hand' && this.round===id && current();
    const finish=result=>{
      if (!active()) return;
      const vibrate=result==='returned';
      this.send({type:'result',operation_id:id,result,vibrate,event_id:vibrate ? id+':returned' : ''});
      this.handResult=result;
      this.show('hand_result',1800,()=>this.idle());
    };
    this.show('hand',9000,()=>finish('undetermined'));
    // POST は一回限り。応答が途切れた場合も同じ操作IDを照会するだけ。
    let first=true;
    while (active()) {
      let result;
      try {
        const data=first ? await api.handOffer(room,{operation_id:id,region_id:'hand'})
                         : await api.handOfferResult(room,id);
        result=checkHand(data,room,id);
      } catch { result='pending'; }
      if (!active()) return;
      if (performance.now()>=deadline) return finish('undetermined');
      if (result!=='pending') return finish(result);
      first=false;
      await new Promise(resolve=>setTimeout(resolve,450));
    }
  }

  event({type,operation_id,round,stage,choice,retry,cycle=0}) {
    if (type==='offer') return void this.offer(operation_id);
    if (this.stage==='closed' || typeof round!=='string' || !roundId.test(round)) return;
    // 番号は来場者が聴き直すたびに進む。通信の再試行では進めない。
    if (round===this.round) {
      if (stage==='timeout') return this.idle();
      if (this.canReplay && stage==='replay' && this.stage==='answer' && cycle===this.cycle+1) {
        this.cycle=cycle;
        return this.play('A');
      }
      if (cycle!==this.cycle) return;
      if (this.scored) {
        if (stage==='answer' && retry===true && choice===this.choice) return this.send(this.scored);
        if (stage==='waiting' && ['reveal','farewell'].includes(this.lastReply?.stage)) return this.send(this.lastReply);
        if (stage==='dismissed' && this.stage==='goodbye') return this.idle();
        if (stage==='skipped' && this.stage==='invited' && this.linger) {
          return this.goodbye ? this.sayGoodbye(false) : this.idle();
        }
        if (stage==='accepted' && this.stage==='invited') {
          if (this.goodbye) return this.show('accepted',GRIP_MS,()=>this.sayGoodbye(true));
          const holdMs=this.linger ? 5000 : 2000;
          return this.show('accepted',holdMs+(this.simulated ? 0 : 200),()=>this.idle());
        }
      }
    } else if (cycle!==0) return;
    // 端末が同じ操作の返事を待っている間だけ、確定済みの指示をそのまま返す。
    // 抽選・採点・タイマーの開始・通常握手は繰り返さない。
    if (this.expo && retry===true && round===this.round && this.lastReply?.round===round) {
      const pair=(stage===(this.cycle ? 'replay' : 'start') && this.stage==='play_A') ||
        (stage==='next' && this.stage==='play_B');
      if (pair) {
        this.send(this.lastReply);
        return;
      }
    }
    if (stage==='armed' && this.expo && this.available && !this.seen.has(round)) {
      this.seen.add(round);
      this.round=round;
      this.cycle=0;
      // PCがまだ前の結果を表示中でも、開始案内は次のお題に合わせる。
      this.topic=this.deck.peek();
      this.lastReply=null;
      this.scored=this.reaction=null;
      this.show('armed',43000,()=>this.onFailure(new Error('端末の進行を確認できません。接続し直してください。')));
    } else if (stage==='start') {
      // 端末は結果表示後、自力で待機に戻る。PCの描画タイマーが遅れていても受け付ける。
      if (this.expo) {
        if (this.stage!=='armed' || this.round!==round) return;
      } else if (!this.available || this.seen.has(round)) return;
      this.seen.add(round);
      this.round=round;
      this.cycle=0;
      this.lie=crypto.getRandomValues(new Uint8Array(1))[0]%2 ? 'A' : 'B';
      this.topic=this.deck.take();
      const {truth,lie}=this.topic;
      this.lines=this.lie==='A' ? {A:lie,B:truth} : {A:truth,B:lie};
      this.choice=null;
      this.play('A');
    } else if (round===this.round) {
      if (stage==='next' && this.stage==='next') this.play('B');
      else if (stage==='answer' && this.stage==='answer' && ['A','B'].includes(choice)) {
        this.choice=choice;
        this.checkDeadline=performance.now()+CHECK_BUDGET_MS;
        this.reply(this.reveal ? {type:'game_state',round,stage:'thinking'}
          : {type:'game_state',round,stage:'result',correct:choice===this.lie});
        this.scored=this.lastReply;
        if (this.finale) void this.finish(round);
        else if (this.reveal) this.react(round,null);
        else this.show('result',RESULT_MS,()=>this.idle());
      }
    }
  }

  close() {
    clearTimeout(this.timer);
    this.stage='closed';
    this.seen.clear();
  }
}
