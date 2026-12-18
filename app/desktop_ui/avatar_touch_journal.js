import {randomUUID} from './crypto_compat.js';
// 画面を閉じる前にイベントIDと内容を保存し、受領できるまで同じ内容を使う。
const joinGap=3000;
const foreignSealDelay=5000;
const retryDelay=15000;
const maxQueued=256;
const recentWindow=30*60*1000;
const maxGroupLength=120000;

export const avatarRegionId=value=>typeof value==='string'
  &&/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value);
const printableText=(value,max)=>typeof value==='string'&&value.length>0
  &&value.trim()===value&&[...value].length<=max&&!/[\p{C}\p{Z}]/u.test(value.replaceAll(' ',''));

export const avatarRegionName=value=>printableText(value,24);
export const avatarTouchWording=value=>printableText(value,32);

const contacts={fingertip:'指先で',lips:'唇で',palm:'手のひらで'};
const partNames={cheek:'頬',hand:'手'};
const speeds={slow:'ゆっくり',normal:'',fast:'素早く'};
export const avatarTouchParticle=value=>['を','に','へ',''].includes(value);
export function resolveAvatarTouchExpression(region,wording,particles,key) {
  const specific=region?.wording?.[key];
  const specificParticle=region?.particles?.[key];
  return {
    wording:avatarTouchWording(specific)?specific:avatarTouchWording(wording?.[key])?wording[key]:undefined,
    particle:avatarTouchParticle(specificParticle)?specificParticle:avatarTouchParticle(particles?.[key])?particles[key]:undefined,
  };
}
export function avatarTouchPhrase(touch) {
  let action, particle;
  if(touch.wording) [action,particle]=[touch.wording.replace(/。+$/u,'').trimEnd(),'を'];
  else if(touch.gesture==='hold') [action,particle]=['長く触れられた','に'];
  else if(touch.gesture==='stroke') [action,particle]=[(speeds[touch.speed]||'')+'撫でられた','を'];
  else if(touch.contact && touch.contact!=='fingertip') [action,particle]=['触れられた','に'];
  else [action,particle]=['つつかれた','を'];
  return {method:touch.contact_name ? touch.contact_name+'で' : contacts[touch.contact]||'',part:touch.region_name||partNames[touch.part]||'イラスト',
    particle:touch.particle??particle,action};
}
export function describeAvatarTouch(touch) {
  const phrase=avatarTouchPhrase(touch);
  return phrase.method+phrase.part+phrase.particle+phrase.action;
}

export function sameAvatarTouch(a,b) {
  return a?.part===b.part&&a.gesture===b.gesture&&a.contact===b.contact&&a.contact_name===b.contact_name&&a.speed===b.speed
    &&a.region_id===b.region_id&&a.region_name===b.region_name&&a.wording===b.wording&&a.particle===b.particle&&a.reaction===b.reaction;
}

export const isCheekStroke=touch=>touch?.gesture==='stroke' && (touch.reaction==='cheek' || touch.reaction==null && touch.part==='cheek');
const cheekResults=['reacted','declined','undetermined','off'];

function extendCheekPace(previous,touch,duration) {
  const speed=touch.speed||'normal';
  const paces={...previous.paces};
  paces[speed]={duration:(paces[speed]?.duration||0)+Math.max(1,duration),wording:touch.wording,particle:touch.particle};
  const dominant=Object.keys(paces).sort((a,b)=>paces[b].duration-paces[a].duration)[0];
  return {paces,detail:{speed:dominant,wording:paces[dominant].wording,particle:paces[dominant].particle}};
}

export class AvatarTouchJournal {
  constructor({api,prefix,notice,cheekResult=()=>{}}) {
    Object.assign(this,{api,prefix,notice,cheekResult});
    this.scopes=new Map();
    this.activity=new Map();
    this.active=new Map();
    this.flights=new Map();
    this.timer=null;
    document.addEventListener('visibilitychange',()=>{
      if(document.hidden)this.leave();
      else this.schedule(0);
    });
    window.addEventListener('pagehide',()=>this.leave());
    window.addEventListener('online',()=>this.schedule(0));
  }

  keyspace() {
    const prefix=this.prefix();
    return prefix?prefix+'avatar-event:':null;
  }

  read(key) {
    try {return JSON.parse(localStorage.getItem(key));}
    catch {return null;}
  }

  write(key,record) {
    try {localStorage.setItem(key,JSON.stringify(record));return true;}
    catch {return false;}
  }

  keys(space) {
    try {return Object.keys(localStorage).filter(key=>key.startsWith(space));}
    catch {return [];}
  }

  record(room,touch,duration,now,scope=null) {
    const space=this.keyspace();
    if(!space||!room)return;
    const start=Math.max(0,now-duration);
    let key=this.active.get(room), previous=key&&this.read(key);
    const event=previous?.event;
    const decide=isCheekStroke(touch);
    const same=decide
      ? previous?.decide && isCheekStroke(event) && event.contact===touch.contact && event.contact_name===touch.contact_name && event.region_id===touch.region_id
        && event.part===touch.part && event.region_name===touch.region_name && this.scopes.get(key)===scope
      : !previous?.decide && event && sameAvatarTouch(event,touch);
    if(!key?.startsWith(space)||!event||previous.sealed||!same
        ||now<Date.parse(event.ended_at)
        ||(decide?start:now)-Math.max(Date.parse(event.ended_at),this.activity.get(key)||0)>joinGap
        ||now-Date.parse(event.started_at)>maxGroupLength||event.count>=99) {
      if(key?.startsWith(space)&&!this.seal(key))return;
      if(this.keys(space).length>=maxQueued) {
        this.notice('触れた記録が送信待ちです。接続が戻ると保存されます。');
        this.schedule(0);
        return;
      }
      const event_id=randomUUID();
      key=space+event_id;
      previous={room,sealed:false,...(decide?{decide:true}:{}),event:{event_id,part:touch.part,gesture:touch.gesture,contact:touch.contact,contact_name:touch.contact_name,speed:touch.speed,
        region_id:touch.region_id,region_name:touch.region_name,wording:touch.wording,particle:touch.particle,reaction:touch.reaction,count:0,duration_ms:0,
        started_at:new Date(start).toISOString()}};
    }
    const pace=decide?extendCheekPace(previous,touch,duration):null;
    const next={...previous,...(pace?{paces:pace.paces}:{}),event:{...previous.event,...pace?.detail,count:previous.event.count+1,
      duration_ms:Math.min(maxGroupLength,previous.event.duration_ms+duration),ended_at:new Date(now).toISOString()}};
    if(!this.write(key,next)) {
      this.notice('触れた記録を端末に保存できませんでした。');
      return;
    }
    this.active.set(room,key);
    if(decide) {this.scopes.set(key,scope);this.activity.set(key,now);}
    this.schedule(joinGap);
  }

  continueCheek(room,scope) {
    const key=this.active.get(room);
    if(!key || this.scopes.get(key)!==scope)return;
    const now=Date.now();
    if(now-(this.activity.get(key)||0)<=joinGap)this.activity.set(key,now);
  }

  seal(key) {
    const record=this.read(key);
    return !record||record.sealed||this.write(key,{...record,sealed:true});
  }

  leaveRoom(room) {
    const key=this.active.get(room), space=this.keyspace();
    if(space && key?.startsWith(space))this.seal(key);
    this.active.delete(room);
    this.schedule(0);
  }

  leave() {
    const space=this.keyspace();
    if(!space)return;
    for(const key of this.active.values())if(key.startsWith(space))this.seal(key);
    this.active.clear();
    // keepaliveでも受領前は消さない。次の接続で同じイベントIDを照合する。
    void this.flush(undefined,{keepalive:true});
  }

  schedule(delay=0) {
    if(!this.keyspace())return;
    const deadline=Date.now()+delay;
    if(this.timer!==null&&this.deadline<=deadline)return;
    clearTimeout(this.timer);
    this.deadline=deadline;
    this.timer=setTimeout(()=>{
      this.timer=null;
      void this.flush();
    },delay);
  }

  reset() {
    clearTimeout(this.timer);
    this.timer=null;
    this.active.clear();
    this.scopes.clear();
    this.activity.clear();
  }

  async flushBeforeConversation(room) {
    const space=this.keyspace();
    if(!space)return false;
    const cutoff=Date.now()-recentWindow;
    const cheeks=[];
    for(const key of this.keys(space)) {
      const record=this.read(key);
      const ended=Date.parse(record?.event?.ended_at);
      if(record?.room!==room || !record.decide || !Number.isFinite(ended) || ended<cutoff)continue;
      if(!this.seal(key))return false;
      if(this.active.get(room)===key)this.active.delete(room);
      cheeks.push(key);
    }
    let timer;
    const timeout=new Promise(resolve=>{timer=setTimeout(resolve,2000);});
    try {
      const older=Promise.race([this.flush(room,{before:cutoff}),timeout]);
      const candidates=await Promise.all(cheeks.map(async key=>{
        // 一度目がページを離れる際の通信なら、完了後に同じIDをGETで照合する。
        let record=this.read(key);
        if(!record)return true;
        if(await this.deliver(key,record,space,false))return true;
        record=this.read(key);
        return !record || await this.deliver(key,record,space,false);
      }));
      await older;
      return space===this.keyspace() && candidates.every(Boolean);
    } finally {
      clearTimeout(timer);
    }
  }

  validCheekResult(result,record) {
    return result?.version===1 && result.type==='avatar.cheek_stroke'
      && result.room_id===record.room && result.event_id===record.event.event_id
      && (result.result==='pending'||cheekResults.includes(result.result));
  }

  async deliverCheek(key,record,space,keepalive) {
    const {room,event}=record;
    let result=record.accepted
      ? await this.api.cheekStrokeResult(room,event.event_id,{keepalive})
      : await this.api.cheekStroke(room,event,{keepalive});
    if(!this.validCheekResult(result,record))return null;
    if(result.result==='pending') {
      const current=this.read(key);
      if(current?.sealed && current.event?.event_id===event.event_id) this.write(key,{...current,accepted:true});
      if(keepalive)return null;
      for(const delay of [300,700,1400,2200,3200,4200]) {
        await new Promise(resolve=>setTimeout(resolve,delay));
        if(space!==this.keyspace())return null;
        result=await this.api.cheekStrokeResult(room,event.event_id);
        if(!this.validCheekResult(result,record))return null;
        if(result.result!=='pending')break;
      }
    }
    return cheekResults.includes(result.result)?result:null;
  }

  deliver(key,record,space,keepalive) {
    const running=this.flights.get(key);
    if(running)return running;
    const body=JSON.stringify(record.event);
    const request=record.decide
      ? this.deliverCheek(key,record,space,keepalive)
      : this.api.saveAvatarTouch(record.room,record.event,{keepalive});
    const flight=request.then(result=>{
      if(result?.event_id!==record.event.event_id) {
        if(!keepalive && space===this.keyspace())this.schedule(retryDelay);
        return false;
      }
      const saved=this.read(key);
      if(saved?.sealed && JSON.stringify(saved.event)===body) {
        localStorage.removeItem(key);
        if(this.active.get(record.room)===key)this.active.delete(record.room);
        const scope=this.scopes.get(key);
        this.scopes.delete(key);
        this.activity.delete(key);
        if(record.decide && scope && space===this.keyspace())this.cheekResult(result,scope,record.event.region_id||record.event.part);
      }
      return true;
    }).catch(error=>{
      if(error.status===409||error.status===422) this.notice('触れた記録を保存できませんでした。');
      else if(!keepalive && space===this.keyspace()) this.schedule(retryDelay);
      return false;
    }).finally(()=>this.flights.delete(key));
    this.flights.set(key,flight);
    return flight;
  }

  async flush(room, {keepalive=false,before=Infinity}={}) {
    const space=this.keyspace();
    if(!space)return;
    const owned=new Set(this.active.values());
    for(const key of this.keys(space)) {
      if(space!==this.keyspace())return;
      let record=this.read(key);
      if(!record?.event||typeof record.room!=='string'||(room&&room!==record.room)||Date.parse(record.event.ended_at)>=before)continue;
      if(!record.sealed) {
        const end=Math.max(Date.parse(record.event.ended_at),this.activity.get(key)||0);
        const delay=(owned.has(key)?joinGap:foreignSealDelay)-(Date.now()-end);
        if(delay>0) {if(!keepalive)this.schedule(delay);continue;}
        if(!this.seal(key))continue;
        record=this.read(key);
        if(!record?.sealed)continue;
      }
      const flight=this.deliver(key,record,space,keepalive);
      if(!keepalive)await flight;
    }
  }
}
