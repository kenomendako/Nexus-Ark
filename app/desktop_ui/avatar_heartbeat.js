const weights={anxious:18,anger:22,joy:10,protective:4,contentment:-8,sadness:-6};
const expressions={angry:5,anger:5,surprised:6,excited:5,happy:3,joy:3,anxious:4,calm:-4,sad:-3,sleepy:-5};
const unit=(value,fallback=0)=>Number.isFinite(value)?Math.min(1,Math.max(0,value)):fallback;
const limit=bpm=>Math.min(128,Math.max(48,bpm));

// 補正と倍率を一組で採用する。旧サーバー・無効時・不正な応答は従来式へ戻す。
function heartbeatParameters(status) {
  let bpm=66+(unit(status?.arousal,.5)-.5)*30;
  const expression=status?.current_expression;
  if(Object.hasOwn(expressions,expression))bpm+=expressions[expression];
  const response=status?.body_response;
  const delta=response?.bpm_delta;
  const multiplier=response?.beat_multiplier;
  if(Number.isFinite(delta) && Math.abs(delta)<=25 &&
      Number.isFinite(multiplier) && multiplier>=.8 && multiplier<=1.2) {
    return {bpm:limit(bpm+delta),multiplier};
  }
  const emotions=status?.persistent_emotions;
  for(const entry of Array.isArray(emotions)?emotions:[]) {
    if(!entry||entry.enabled===false||(entry.status && entry.status!=='active'))continue;
    if(entry.presentation_status && entry.presentation_status!=='active')continue;
    const category=entry.category;
    const weight=Object.hasOwn(weights,category)?weights[category]:String(category).startsWith('custom_')?6:0;
    bpm+=weight*unit(entry.current_intensity);
  }
  return {bpm:limit(bpm),multiplier:null};
}

export function heartbeatBpm(status) {
  return heartbeatParameters(status).bpm;
}

export function beatTiming(status,random=Math.random) {
  const {bpm,multiplier}=heartbeatParameters(status);
  const period=60000/limit(bpm+(random()-.5)*3);
  return {period,gap:Math.round(Math.min(240,period*.24)),multiplier};
}

const preference='nexus.avatar.heartbeat.';
function read(key) {
  try {return localStorage.getItem(preference+key);} catch {return null;}
}
function vibrate(pattern) {
  try {return navigator.vibrate?.(pattern)===true;} catch {return false;}
}

export class AvatarHeartbeat {
  constructor(pulse,indicator,controls) {
    const field=name=>controls.querySelector('#avatar-heartbeat-'+name);
    this.sound=field('sound');
    this.volume=field('volume');
    this.vibration=field('vibration');
    this.tone=field('tone');
    this.test=field('test');
    this.result=field('result');
    this.testLabel=this.test.textContent;
    this.sound.checked=read('sound')!=='off';
    this.tone.value=read('tone')==='clear'?'clear':'natural';
    const boosted=read('boost')==='on';
    for(const [key,slider] of [['volume',this.volume],['vibration',this.vibration]]) {
      const saved=read(key);
      if(saved!==null && /^(?:[0-9]{1,2}|100)$/.test(saved))slider.value=saved;
      else if(boosted)slider.value='75';
      const display=()=>{slider.nextElementSibling.value=slider.value+'%';};
      display();
      slider.addEventListener('input',display);
    }
    for(const [key,input] of [['sound',this.sound],['volume',this.volume],
                              ['vibration',this.vibration],['tone',this.tone]]) {
      input.addEventListener(input.type==='range'?'input':'change',()=>{
        const value=input===this.sound?(input.checked?'on':'off'):input.value;
        try {localStorage.setItem(preference+key,value);} catch {}
        if(!this.audible)this.silence();
        else if(this.testing && this.audio?.state!=='running')this.prepareAudio();
        if(input===this.vibration && !input.valueAsNumber)this.cancelVibration();
        if(!this.testing)this.result.textContent='';
      });
    }
    this.test.addEventListener('click',()=>this.testing?this.stop():this.preview());
    this.indicator=indicator;
    this.heart=document.createElement('span');
    this.heart.setAttribute('aria-hidden','true');
    this.label=document.createTextNode('');
    indicator.replaceChildren(this.heart,this.label);
    this.pulse=pulse;
    this.voices=new Set();
  }

  get audible() {
    return this.sound.checked && this.volume.valueAsNumber>0;
  }

  // 試聴は設定画面だけで完結し、ルーム状態やタッチ履歴には触れない。
  preview() {
    this.stop();
    if(!this.audible && !this.vibration.valueAsNumber) {
      this.result.textContent='心音と振動はオフです';
      return;
    }
    this.testing=true;
    this.test.textContent='■ 試聴を停止';
    this.result.textContent='準備中';
    this.prepareAudio();
    // ユーザー操作内で再開を要求し、音声がブロックされても振動は開始する。
    this.next=setTimeout(()=>this.start(null,()=>null),80);
  }

  // 長押し判定を待つ前にユーザー操作の中で音声を準備する。発音は判定後のみ。
  prepare() {
    this.heart.textContent='♡';
    this.label.data=' 押し続けると鼓動';
    this.indicator.hidden=false;
    this.prepareAudio();
  }

  prepareAudio() {
    if(!this.audible)return;
    try {
      const Audio=window.AudioContext||window.webkitAudioContext;
      if(!Audio)return;
      if(!this.audio||this.audio.state==='closed')this.audio=new Audio();
      // 直前の suspend が完了する前の再タッチでも再開を予約する。
      this.prepared=true;
      this.audio.resume().catch(()=>{});
    } catch { /* 音声を使えなくても触覚・視覚は続ける */ }
  }

  silence() {
    for(const voice of this.voices) {
      voice.disconnect();
      voice.stop();
    }
    this.voices.clear();
  }

  thump(second,multiplier) {
    this.animation?.cancel();
    this.heartAnimation?.cancel();
    if(!this.testing && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      const opacity=value=>unit(value*(multiplier??1),value);
      const timing={duration:second?420:230,easing:'ease-out'};
      this.animation=this.pulse.animate([
        {opacity:opacity(second ? .75:.95),transform:'translate(-50%,-50%) scale(.56)'},
        {opacity:opacity(second ? .58:.8),transform:'translate(-50%,-50%) scale(.82)',offset:.45},
        {opacity:0,transform:'translate(-50%,-50%) scale(1.12)'},
      ],timing);
      this.heartAnimation=this.heart.animate([
        {transform:'scale(1)'},{transform:second?'scale(1.3)':'scale(1.55)',offset:.25},
        {transform:'scale(1)'},
      ],timing);
    }
    let state='消音';
    if(this.audible) {
      state='音声停止中';
      if(this.audio?.state==='running') {
        try {
          this.playTone(this.audio,second,multiplier);
          state='';
        } catch { state='発音エラー'; }
      }
    }
    if(this.testing) {
      const note=[state||'心音オン',this.vibrationState].join('・');
      if(this.result.textContent!==note)this.result.textContent=note;
      return;
    }
    const text=state?' 鼓動・'+state:' 鼓動';
    if(this.label.data!==text)this.label.data=text;
  }

  playTone(audio,second,multiplier=null) {
    const voice=audio.createOscillator(),gain=audio.createGain(),now=audio.currentTime;
    const clear=this.tone.value==='clear';
    // 聞き取りやすい音では小型スピーカーで失われやすい低音を倍音で補う。
    if(this.waveContext!==audio || this.clearWave!==clear) {
      const harmonics=clear?[0,.6,.7,1,.75,.5,.3]:[0,1,.55,.58,.42,.25];
      this.wave=audio.createPeriodicWave(new Float32Array(harmonics.length),new Float32Array(harmonics));
      this.waveContext=audio;
      this.clearWave=clear;
    }
    voice.setPeriodicWave(this.wave);
    const pitch=clear?1.35:1;
    voice.frequency.setValueAtTime(pitch*(second?116:96),now);
    voice.frequency.exponentialRampToValueAtTime(pitch*(second?68:54),now+.09);
    const level=this.volume.valueAsNumber/45;
    // 連動時だけ端末設定に倍率を掛ける。試聴・従来式の最大音量は変えない。
    const gainAt=value=>multiplier===null?level*value:Math.min(.8,level*value*multiplier);
    gain.gain.setValueAtTime(0,now);
    gain.gain.linearRampToValueAtTime(gainAt(second ? .25 : .38),now+.009);
    gain.gain.exponentialRampToValueAtTime(gainAt(second ? .06 : .1),now+.055);
    gain.gain.exponentialRampToValueAtTime(.0001,now+.135);
    voice.connect(gain).connect(audio.destination);
    voice.start(now);
    this.voices.add(voice);
    voice.onended=()=>this.voices.delete(voice);
    voice.stop(now+.14);
  }

  cancelVibration() {
    if(this.vibrating)vibrate(0);
    this.vibrating=false;
  }

  vibrateBeat(gap,multiplier) {
    const strength=this.vibration.valueAsNumber;
    if(!strength)return '振動オフ';
    if(typeof navigator.vibrate!=='function')return '振動非対応';
    // 二段目の開始をずらさず、高BPMでも無振動区間を残す。
    const scale=multiplier??1;
    const first=Math.min(Math.round((18+1.36*strength)*scale),gap-26);
    const second=Math.round((8+.96*strength)*scale);
    this.vibrating=true;
    return vibrate([first,gap-first,second])?'振動を要求':'振動不可';
  }

  start(point,status) {
    if(this.active)this.stopBeats();
    this.active=true;
    if(point) {
      this.heart.textContent='♥';
      this.indicator.hidden=false;
      this.pulse.dataset.active='';
      this.pulse.style.left=point.x+'%';
      this.pulse.style.top=point.y+'%';
    }
    let beats=0;
    const beat=()=>{
      // 二段の間に状態取得が完了しても、反映は次の拍から。
      const {period,gap,multiplier}=beatTiming(status(),this.testing?()=>.5:Math.random);
      this.vibrationState=this.vibrateBeat(gap,multiplier);
      this.thump(false,multiplier);
      this.dub=setTimeout(()=>this.thump(true,multiplier),gap);
      if(this.testing && ++beats===3) {
        this.next=setTimeout(()=>this.stop(true),gap+180);
      } else this.next=setTimeout(beat,period);
    };
    beat();
  }

  stop(completed=false) {
    clearTimeout(this.next);
    if(this.testing) {
      this.testing=false;
      this.test.textContent=this.testLabel;
      this.result.textContent=completed?'試聴終了・'+this.result.textContent:'';
    }
    this.indicator.hidden=true;
    if(this.active)this.stopBeats();
    if(this.prepared) {
      this.prepared=false;
      this.audio.suspend().catch(()=>{});
    }
  }

  stopBeats() {
    this.active=false;
    delete this.pulse.dataset.active;
    clearTimeout(this.next);
    clearTimeout(this.dub);
    this.cancelVibration();
    this.animation?.cancel();
    this.heartAnimation?.cancel();
    this.silence();
  }
}
