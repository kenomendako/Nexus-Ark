import {randomUUID} from './crypto_compat.js';
import {AvatarHeartbeat} from './avatar_heartbeat.js';
import {avatarRegionId,avatarRegionName,avatarTouchWording,avatarTouchParticle,avatarTouchPhrase,describeAvatarTouch,resolveAvatarTouchExpression} from './avatar_touch_journal.js';
import {labels} from './avatar_expressions.js';

const $=id=>document.getElementById(id);
const reducedMotion=matchMedia('(prefers-reduced-motion: reduce)');
const parts={cheek:'頬',hand:'手'};
const maxCustomRegions=12;
const wordingKeys=['poke','hold','slow','normal','fast'];
const validWordingMap=map=>Object.fromEntries(wordingKeys
  .filter(key=>avatarTouchWording(map?.[key])).map(key=>[key,map[key]]));
const contacts={fingertip:'指先',lips:'唇',palm:'手のひら'};
const isContact=value=>Object.hasOwn(contacts,value)||avatarRegionId(value);
const defaultContacts=()=>Object.entries(contacts).map(([id,name])=>({id,name}));
const contactLimit=15;
const fields=['x','y','width','height'];
const percentage=value=>Math.min(100,Math.max(0,Math.round(value*100)));
const validNumber=(value,min=0)=>Number.isInteger(value)&&value>=min&&value<=100;
const validPosition=point=>point&&validNumber(point.x)&&validNumber(point.y);
const validRegion=region=>validPosition(region)&&validNumber(region.width,4)&&validNumber(region.height,4)
  &&typeof region.enabled==='boolean';
const bounded=(value,min,max)=>Math.min(max,Math.max(min,value));
const defaultRegion=()=>({x:50,y:50,width:24,height:24,enabled:false});
const isImageRevision=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
const validParticleMap=map=>Object.fromEntries(wordingKeys
  .filter(key=>avatarTouchParticle(map?.[key])).map(key=>[key,map[key]]));
function touchSettings(regions={},wording={},twoFinger=null,particles={}) {
  const normalized=Object.fromEntries(Object.keys(parts).map(id=>[id,defaultRegion()]));
  let customCount=0;
  for(const [id,region] of Object.entries(regions)) {
    if(!validRegion(region))continue;
    const custom=!Object.hasOwn(parts,id);
    if(custom && (!avatarRegionId(id)||!avatarRegionName(region.name)||customCount>=maxCustomRegions))continue;
    const {x,y,width,height,enabled}=region;
    const value={x,y,width,height,enabled};
    if(custom)customCount++;
    if(avatarRegionName(region.name))value.name=region.name;
    if(['hand','cheek','heartbeat','none'].includes(region.reaction))value.reaction=region.reaction;
    const regionParticles=validParticleMap(region.particles);
    if(Object.keys(regionParticles).length)value.particles=regionParticles;
    const labels=validWordingMap(region.wording);
    if(Object.keys(labels).length)value.wording=labels;
    normalized[id]=value;
  }
  const particleMap=validParticleMap(particles);
  return {regions:normalized,wording:validWordingMap(wording),two_finger:isContact(twoFinger)?twoFinger:null,
    ...(Object.keys(particleMap).length?{particles:particleMap}:{})};
}
function settingsIdentity(settings) {
  return JSON.stringify(settings,(_,value)=>value&&typeof value==='object'
    ? Object.fromEntries(Object.entries(value).sort(([left],[right])=>left.localeCompare(right))) : value);
}
const pokeDistance=8;
const touchHitSlop=8;
const pokeDuration=450;
const holdDuration=600;
const twoFingerStartGap=150;
const twoFingerDuration=300;
const normalizedStep=(dx,dy,{width,height})=>Math.hypot(dx/width,dy/height);
const pace=(distance,duration)=>{
  const perSecond=distance*1000/Math.max(1,duration);
  return perSecond<.33?'slow':perSecond>=.85?'fast':'normal';
};
const hoverMoveThreshold=3;
const hoverDistanceThreshold=28;
const hoverSpanThreshold=12;
const hoverReturnThreshold=8;
const hoverDurationThreshold=650;
const hoverGapThreshold=220;
const hoverCooldown=900;

export class AvatarMotion {
  constructor({room,epoch,read,write,getSettings,putSettings,prepareImage,pinImage,touched=()=>{},emotion=()=>null,heartbeatStatus=async()=>null,handOffer,handOfferResult,contactOptions,cheekActivity=()=>{}}) {
    Object.assign(this,{room,epoch,read,write,getSettings,putSettings,prepareImage,pinImage,
      touched,emotion,heartbeatStatus,handOffer,handOfferResult,contactOptions,cheekActivity});
    this.heartbeat=new AvatarHeartbeat($('avatar-heartbeat-pulse'),$('avatar-heartbeat-state'),$('avatar-heartbeat-controls'));
    window.addEventListener('pagehide',()=>this.clearTouch());
    window.addEventListener('blur',()=>this.clearTouch());
    this.frame=$('avatar-art');
    this.target=$('avatar-art-touch');
    this.image=$('avatar-card');
    this.figure=this.image.closest('.avatar-figure');
    this.glow=$('avatar-touch-glow');
    this.cheekGlow=document.createElement('span');
    this.cheekGlow.id='avatar-cheek-decision-glow';
    this.cheekGlow.setAttribute('aria-hidden','true');
    this.cheekGlow.hidden=true;
    this.glow.after(this.cheekGlow);
    this.cheekStatus=document.createElement('small');
    this.cheekStatus.id='avatar-cheek-decision-status';
    this.cheekStatus.setAttribute('role','status');
    $('avatar-touch-status').after(this.cheekStatus);
    this.cheekSeen=new Set();
    this.handGlow=$('avatar-hand-offer-glow');
    this.handButton=$('avatar-hand-offer');
    this.handStatus=$('avatar-hand-offer-status');
    this.handButton.addEventListener('click',()=>this.offerHand());
    this.preview=$('avatar-touch-preview');
    this.open=$('avatar-touch-settings-open');
    this.closeButton=$('avatar-touch-close');
    this.editor=$('avatar-touch-settings');
    this.slot=$('avatar-touch-slot');
    this.slot.addEventListener('change',()=>this.changeImage(this.slot.value));
    this.part=$('avatar-touch-part');
    this.regionNew=$('avatar-region-new');
    this.regionNewRow=$('avatar-region-new-row');
    this.regionNewName=$('avatar-region-new-name');
    this.regionReactionInput=$('avatar-region-reaction');
    this.numeric=$('avatar-touch-numeric');
    this.saveStatus=$('avatar-touch-save-status');
    this.resetButton=$('avatar-touch-reset');
    this.undoReset=$('avatar-touch-undo-reset');
    this.regionAdd=$('avatar-region-add');
    this.regionNameRow=$('avatar-region-name-row');
    this.regionNameInput=$('avatar-region-name');
    this.regionMarkers=$('avatar-custom-regions');
    this.wordingPanel=$('avatar-wording-settings');
    this.wordingScope=$('avatar-wording-scope');
    this.createWordingFields();
    this.contact=$('avatar-touch-contact');
    this.twoFinger=$('avatar-two-finger-contact');
    this.contactPreview=$('avatar-wording-contact');
    this.contactPreview.addEventListener('change',()=>this.renderWordingPreview());
    $('avatar-contact-add').addEventListener('click',()=>this.addContact());
    $('avatar-contact-undo').addEventListener('click',()=>this.undoContactRemoval());
    $('avatar-contact-save').addEventListener('click',()=>this.saveContacts());
    $('avatar-contact-refresh').addEventListener('click',()=>{
      if(!this.contactList?.dirty || window.confirm('未保存の部位名を取り消して、保存済みの一覧を読み直しますか？')) this.loadContacts();
    });
    $('avatar-contact-options').addEventListener('toggle',()=>{
      if($('avatar-contact-options').open && !this.contactList?.dirty) this.loadContacts();
    });
    this.enabled=$('avatar-touch-enable');
    this.status=$('avatar-touch-status');
    this.markers=Object.fromEntries(Object.keys(parts).map(part=>[part,$('avatar-region-'+part)]));
    this.fields=Object.fromEntries(fields.map(field=>[field,$('avatar-touch-'+field)]));

    this.target.addEventListener('contextmenu',event=>{
      if(this.gesture?.direct||this.pair)event.preventDefault();
    });
    this.target.addEventListener('pointerdown',event=>this.startTouch(event));
    this.target.addEventListener('pointermove',event=>this.moveTouch(event));
    this.target.addEventListener('pointerup',event=>this.endTouch(event));
    this.target.addEventListener('pointerleave',()=>this.resetHover());
    for(const type of ['pointercancel','lostpointercapture'])this.target.addEventListener(type,event=>{
      if(this.regionDrag?.id===event.pointerId)this.finishRegionDrag(event,true);
      if(this.gesture?.id===event.pointerId||this.pair?.pointers.has(event.pointerId))this.clearTouch();
    });
    document.addEventListener('pointerdown',event=>{
      if(event.pointerType==='touch'&&!event.isPrimary&&!this.target.contains(event.target)
          &&(this.pair||this.gesture?.type==='touch'))this.clearTouch();
    },{capture:true});
    this.contact.addEventListener('change',()=>{
      this.clearTouch();
      this.resetHover();
      this.contactPreview.value=this.contact.value;
      this.renderWordingPreview();
      if(!this.write(this.contactKey,this.contact.value))this.status.textContent='触れ方を端末に保存できませんでした。';
    });
    this.twoFinger.addEventListener('change',()=>{this.draft.twoFinger=this.twoFinger.value;this.markDraftChanged();});
    this.target.addEventListener('click',event=>{
      // キーボードで絵を押した場合は部位を指定せず通常のつつきとして扱う。
      if(event.detail===0&&this.visible()&&!this.draft)this.react('poke','イラストをつつきました。');
    });
    this.open.addEventListener('click',()=>this.draft?this.closeSettings():this.openSettings());
    $('avatar-touch-scroll').addEventListener('click',()=>{
      this.editor.scrollIntoView({block:'start',behavior:'instant'});
      this.part.focus({preventScroll:true});
    });
    this.closeButton.addEventListener('click',()=>this.closeSettings());
    $('avatar-touch-cancel').addEventListener('click',()=>this.closeSettings());
    $('avatar-touch-save').addEventListener('click',()=>this.saveSettings());
    $('avatar-touch-reload').addEventListener('click',()=>this.loadShared());
    $('avatar-touch-share-local').addEventListener('click',()=>{
      const shared=this.sharing;
      if(shared?.migration && !shared.error) this.saveShared(shared.local,shared.remote.revision,{migration:true});
    });
    $('avatar-touch-use-shared').addEventListener('click',()=>{
      const shared=this.sharing;
      if(!shared?.migration || !shared.remote.settings || shared.saving)return;
      this.acknowledgeLegacy(shared);
      this.applySettings(shared.remote.settings);
      this.status.textContent='共有済みのタッチ設定を使います。';
      this.renderSettings();
    });
    $('avatar-touch-use-latest').addEventListener('click',()=>this.closeSettings('共有済みのタッチ設定を使います。'));
    $('avatar-touch-save-local').addEventListener('click',()=>this.saveSettings({overwrite:true}));
    this.part.addEventListener('change',()=>this.renderSettings());
    this.wordingScope.addEventListener('change',()=>this.renderWording());
    for(const key of wordingKeys) {
      const field=this.wordingFields[key], particle=this.particleFields[key];
      field.addEventListener('input',()=>{
        if(!this.draft)return;
        this.expressionDraft('wording')[key]=field.value.trim().replace(/。+$/u,'').trimEnd();
        field.removeAttribute('aria-invalid');
        this.markDraftChanged();
        this.renderWordingPreview();
      });
      particle.addEventListener('change',()=>{
        const map=this.expressionDraft('particles');
        if(particle.value==='inherit')delete map[key];
        else map[key]=particle.value;
        this.markDraftChanged();
        this.renderWordingPreview();
      });
    }
    this.regionNew.addEventListener('click',()=>this.showRegionAdd(this.regionNewRow.hidden));
    this.regionNewName.addEventListener('input',()=>this.updateRegionAdd());
    this.regionNewRow.addEventListener('submit',event=>{event.preventDefault();this.addRegion();});
    this.resetButton.addEventListener('click',()=>this.resetRegions());
    this.undoReset.addEventListener('click',()=>this.undoResetRegions());
    $('avatar-region-remove').addEventListener('click',()=>{
      if(!this.draft||!avatarRegionId(this.part.value))return;
      delete this.draft[this.part.value];
      this.markDraftChanged();
      this.refreshParts('cheek');
      this.renderSettings();
      this.part.focus({preventScroll:true});
    });
    this.regionNameInput.addEventListener('input',()=>{
      const id=this.part.value;
      if(!this.draft)return;
      const name=this.regionNameInput.value.trim();
      if(!name && Object.hasOwn(parts,id))delete this.draft[id].name;
      else this.draft[id].name=name;
      this.regionNameInput.removeAttribute('aria-invalid');
      this.part.selectedOptions[0].textContent=this.regionName(id,this.draft);
      this.refreshWordingScopes();
      this.renderWordingPreview();
      this.markDraftChanged();
      this.renderSettingsMarkers();
    });
    this.regionReactionInput.addEventListener('change',()=>{
      this.draft[this.part.value].reaction=this.regionReactionInput.value;
      this.markDraftChanged();
    });
    this.enabled.addEventListener('change',()=>{
      this.draft[this.part.value].enabled=this.enabled.checked;
      this.markDraftChanged();
      this.renderSettings();
    });
    for(const [field,input] of Object.entries(this.fields))input.addEventListener('input',()=>{
      this.draft[this.part.value][field]=Number(input.value);
      this.markDraftChanged();
      this.renderSettings();
    });
    this.editor.addEventListener('keydown',event=>{
      if(event.key==='Escape')this.closeSettings();
    });
    document.addEventListener('visibilitychange',()=>{
      if(document.hidden) {
        this.clearTouch();
        this.resetHover();
        this.stopReaction();
        this.hideHandGlow();
        this.clearCheekDecision();
      }
    });
    this.sync();
  }

  sync(imageKey=null,view={}) {
    const room=this.room();
    const key=imageKey&&room?JSON.stringify([this.epoch(),room,imageKey]):null;
    const fallback=view.fallback!==imageKey && isImageRevision(view.fallback)?view.fallback:null;
    this.view=view;
    if(key===this.key) {
      if(this.sharing && this.sharing.fallback!==fallback) {
        this.sharing.fallback=fallback;
        this.loadShared();
      }
      return;
    }
    this.key=key;
    this.clearCheekDecision();
    this.cheekSeen.clear();
    this.handOperation=null;
    this.hideHandGlow();
    this.handStatus.textContent='';
    this.available=Boolean(key);
    this.contactKey=room?`avatar-contact:${room}`:null;
    const list=this.contactList;
    if(list?.room!==room || list?.epoch!==this.epoch()) {
      this.contactList={room,epoch:this.epoch(),options:defaultContacts(),draft:null,revision:null};
      this.renderContactEditor();
      if(room) void this.loadContacts();
    }
    this.renderContactSelectors();
    const local=key?this.localSettings(room,imageKey):null;
    this.sharing=key?{room,image:imageKey,local,remote:null,fallback,
      decisionKey:`avatar-touch-shared:${room}:${imageKey}`,loading:false,saving:false,error:false,migration:false}:null;
    const accepted=local && this.read(this.sharing.decisionKey,null)===settingsIdentity(local);
    this.applySettings(accepted?null:local);
    this.draft=null;
    this.clearTouch();
    this.resetHover();
    this.hoverCooldownUntil=0;
    this.stopReaction();
    this.status.textContent='';
    this.frame.hidden=!this.available;
    this.contact.disabled=this.target.disabled=!this.available;
    this.renderSettings();
    if(this.prepared && this.prepared.snapshot.image_sha256===imageKey && this.prepared.snapshot.room_id===room) {
      this.applySnapshot(this.sharing,this.prepared.snapshot,this.prepared.inherited);
      this.renderSettings();
    } else this.loadShared();
  }

  localSettings(room,image) {
    const saved=this.read(`avatar-touch:${room}:${image}`,null);
    const legacy=!saved?this.read(`avatar-hand:${room}:${image}`,null):null;
    const migratedHand=validPosition(legacy)
      ?{hand:{...defaultRegion(),x:legacy.x,y:legacy.y,enabled:true}}:null;
    return saved || migratedHand
      ?touchSettings(saved||migratedHand,saved?.wording,saved?.twoFinger,saved?.particles):null;
  }

  async changeImage(slot) {
    const shared=this.sharing;
    const previous=this.view.slot;
    this.slot.value=previous;
    if(!this.draft || !shared || shared.saving || this.switching || slot===previous)return;
    if(this.dirty && !window.confirm('未保存のタッチ範囲を破棄して画像を切り替えますか？'))return;
    const part=this.part.value;
    this.switching=true;
    this.saveStatus.textContent='画像とタッチ設定を読み込み中…';
    this.renderSharing();
    try {
      const image=await this.prepareImage(slot);
      if(this.sharing!==shared || !this.draft)return;
      if(!isImageRevision(image))throw Error('Image unavailable');
      const fallback=this.view.fallback;
      const prepared=await this.readSnapshot(shared.room,image,image===fallback?null:fallback);
      if(this.sharing!==shared || !this.draft)return;
      // 画像と設定が両方そろってから描画を切り替える。失敗時は現在の編集を保持する。
      this.prepared=prepared;
      this.switching=false;
      this.pinImage(slot);
      if(this.sharing===shared) {
        this.slot.value=slot;
        this.saveStatus.textContent='同じ画像のタッチ設定です。';
      } else if(this.sharing?.image===image && !this.sharing.migration) {
        this.openSettings(part);
      } else this.pinImage(null);
    } catch {
      if(this.sharing===shared)this.saveStatus.textContent='画像またはタッチ設定を取得できませんでした。';
    } finally {
      this.prepared=null;
      this.switching=false;
      this.renderSharing();
    }
  }

  runtimeContactName(id) {
    const name=this.contactList?.options.find(option=>option.id===id)?.name;
    return name && name!==contacts[id] ? name : undefined;
  }

  renderContactSelectors() {
    const list=this.contactList?.options??defaultContacts();
    const options=()=>list.map(({id,name})=>new Option(name,id));
    const saved=this.read(this.contactKey,null);
    const preview=this.contactPreview.value;
    this.contact.replaceChildren(...options());
    this.contact.value=list.some(option=>option.id===saved)?saved:list[0].id;
    this.contactPreview.replaceChildren(...options());
    this.contactPreview.value=list.some(option=>option.id===preview)?preview:this.contact.value;
    this.twoFinger.replaceChildren(new Option('割り当てなし',''),...options());
    const assignment=this.contactAssignment(this.draft?.twoFinger??this.twoFingerContact);
    if(assignment && !list.some(option=>option.id===assignment)) {
      this.twoFinger.add(new Option('一覧の読み込み待ち',assignment));
    }
    this.twoFinger.value=assignment;
  }

  contactAssignment(id) {
    const list=this.contactList;
    return id && (!list?.revision || list.options.some(option=>option.id===id)) ? id : '';
  }

  async loadContacts() {
    const list=this.contactList;
    if(!list?.room || list.busy)return;
    list.busy=true;
    this.renderContactEditor('部位一覧を読み込み中…');
    try {
      const data=await this.contactOptions(list.room);
      if(this.contactList!==list)return;
      this.acceptContacts(list,data);
      this.renderContactEditor();
    } catch {
      if(this.contactList===list)this.renderContactEditor('部位一覧を取得できませんでした。');
    } finally {
      if(this.contactList===list){list.busy=false;this.updateContactButtons();}
    }
  }

  acceptContacts(list,data) {
    if(data.room_id!==list.room || !isImageRevision(data.revision) || (!Array.isArray(data.options) || !data.options.length))throw Error('Invalid contact options');
    list.options=data.options;list.revision=data.revision;list.draft=structuredClone(data.options);list.dirty=false;list.removed=[];
    this.renderContactSelectors();
    if(this.draft)this.renderWordingPreview();
  }

  renderContactEditor(message='') {
    const list=this.contactList, root=$('avatar-contact-list');
    root.replaceChildren(...(list?.draft??[]).map((option,index)=>{
      const label=document.createElement('label'), input=document.createElement('input');
      label.textContent=`部位名 ${index+1}`;
      input.value=option.name;input.maxLength=24;input.required=true;
      input.disabled=Boolean(list.busy);input.autocomplete='off';
      input.addEventListener('input',()=>{option.name=input.value;list.dirty=true;this.updateContactButtons();});
      const row=document.createElement('div'), remove=document.createElement('button');
      row.className='avatar-contact-row';
      remove.type='button';remove.className='text-button';
      remove.textContent='削除';remove.setAttribute('aria-label',`部位 ${index+1}を削除`);
      remove.addEventListener('click',()=>this.removeContact(option.id));
      label.append(input);row.append(label,remove);return row;
    }));
    $('avatar-contact-status').textContent=message;
    this.updateContactButtons();
  }

  updateContactButtons() {
    const list=this.contactList;
    const names=list?.draft?.map(option=>option.name.trim())??[];
    const invalid=!names.every(avatarRegionName);
    const duplicated=new Set(names).size!==names.length;
    $('avatar-contact-validation').textContent=list?.dirty
      ? invalid ? '部位名は1〜24文字で入力してください。' : duplicated ? '同じ名前の部位があります。' : '' : '';
    $('avatar-contact-save').disabled=!list?.dirty || list.busy || invalid || duplicated;
    $('avatar-contact-add').disabled=!list?.draft || list.busy || names.length>=contactLimit;
    $('avatar-contact-refresh').disabled=!list?.room || list.busy;
    const undo=$('avatar-contact-undo');
    undo.hidden=!list?.removed?.length;
    undo.disabled=Boolean(list?.busy || names.length>=contactLimit);
    for(const input of $('avatar-contact-list').querySelectorAll('input'))input.disabled=Boolean(list?.busy);
    for(const button of $('avatar-contact-list').querySelectorAll('button'))button.disabled=Boolean(list?.busy || names.length<=1);
  }

  addContact() {
    const list=this.contactList;
    if($('avatar-contact-add').disabled)return;
    list.draft.push({id:randomUUID(),name:''});
    list.dirty=true;
    this.renderContactEditor('新しい名前を入力して、部位一覧を保存してください。');
    $('avatar-contact-list').lastElementChild.querySelector('input').focus();
  }

  removeContact(id) {
    const list=this.contactList;
    if(list.busy || list.draft.length<=1)return;
    const index=list.draft.findIndex(option=>option.id===id);
    if(index<0)return;
    const [option]=list.draft.splice(index,1);
    list.removed.push({option,index});
    list.dirty=true;
    this.renderContactEditor('削除は「部位一覧を保存」で反映されます。');
    $('avatar-contact-undo').focus({preventScroll:true});
  }

  undoContactRemoval() {
    const list=this.contactList;
    if($('avatar-contact-undo').disabled || !list?.removed?.length)return;
    const {option,index}=list.removed.pop();
    list.draft.splice(index,0,option);
    list.dirty=settingsIdentity(list.draft)!==settingsIdentity(list.options);
    this.renderContactEditor('削除を取り消しました。');
    $('avatar-contact-list').children[index]?.querySelector('input').focus({preventScroll:true});
  }

  async saveContacts() {
    const list=this.contactList;
    if($('avatar-contact-save').disabled)return;
    list.busy=true;
    this.updateContactButtons();
    $('avatar-contact-status').textContent='部位一覧を保存中…';
    try {
      const options=list.draft.map(({id,name})=>({id,name:name.trim()}));
      const data=await this.contactOptions(list.room,{base_revision:list.revision,options});
      if(this.contactList!==list)return;
      this.acceptContacts(list,data);
      this.renderContactEditor('部位一覧を保存しました。');
    } catch(error) {
      if(this.contactList===list)$('avatar-contact-status').textContent=error.apiMessage || '部位一覧を保存できませんでした。入力内容は残っています。';
    } finally {
      if(this.contactList===list){list.busy=false;this.updateContactButtons();}
    }
  }

  applySettings(settings) {
    const normalized=touchSettings(settings?.regions,settings?.wording,settings?.two_finger,settings?.particles);
    const current={regions:this.regions,wording:this.wording,two_finger:this.twoFingerContact,...(Object.keys(this.particles??{}).length?{particles:this.particles}:{})};
    if(this.regions && settingsIdentity(current)!==settingsIdentity(normalized)) {
      this.clearTouch();
      this.resetHover();
    }
    this.regions=normalized.regions;
    this.wording=normalized.wording;
    this.particles=normalized.particles??{};
    this.twoFingerContact=normalized.two_finger;
    // 表情画像が変わった後、その画像に対応する手の位置で光を再表示する。
    if(this.exhibitionInvitation===this.room() && this.exhibitionInvitation) this.exhibitionHand('pending');
  }

  acknowledgeLegacy(shared) {
    shared.migration=false;
    if(shared.local) {
      shared.acceptedLegacy=true;
      this.write(shared.decisionKey,settingsIdentity(shared.local));
    }
  }

  async readSnapshot(room,image,fallback) {
    const snapshot=await this.getSettings(room,image);
    if(snapshot.room_id!==room || snapshot.image_sha256!==image || !isImageRevision(snapshot.revision))
      throw Error('Unexpected avatar settings scope');
    let inherited=null;
    if(snapshot.settings===null && isImageRevision(fallback)) {
      const base=await this.getSettings(room,fallback);
      if(base.room_id!==room || base.image_sha256!==fallback || !isImageRevision(base.revision))
        throw Error('Unexpected avatar fallback scope');
      const local=this.localSettings(room,fallback);
      inherited=local && this.read(`avatar-touch-shared:${room}:${fallback}`,null)!==settingsIdentity(local)
        ?local:base.settings;
    }
    return {snapshot,inherited};
  }

  applySnapshot(shared,snapshot,inherited=null) {
    if(snapshot.room_id!==shared.room || snapshot.image_sha256!==shared.image || !isImageRevision(snapshot.revision)) {
      throw Error('Unexpected avatar settings scope');
    }
    const settings=snapshot.settings===null ? null :
      touchSettings(snapshot.settings.regions,snapshot.settings.wording,snapshot.settings.two_finger,snapshot.settings.particles);
    shared.remote={revision:snapshot.revision,settings};
    const fingerprint=shared.local && settingsIdentity(shared.local);
    const legacy=Boolean(fingerprint && !shared.acceptedLegacy && this.read(shared.decisionKey,null)!==fingerprint);
    const same=settings && fingerprint===settingsIdentity(settings);
    if(legacy && same)this.acknowledgeLegacy(shared);
    shared.migration=legacy && !same;
    this.applySettings(shared.migration?shared.local:settings??inherited);
  }

  async loadShared() {
    const shared=this.sharing;
    if(!shared || !isImageRevision(shared.image) || shared.loading || shared.saving)return;
    const fallback=shared.fallback;
    shared.loading=true;
    this.renderSharing();
    try {
      const {snapshot,inherited}=await this.readSnapshot(shared.room,shared.image,fallback);
      if(this.sharing!==shared || fallback!==shared.fallback)return;
      this.applySnapshot(shared,snapshot,inherited);
      shared.error=false;
    } catch {
      if(this.sharing===shared)shared.error=true;
    } finally {
      if(this.sharing===shared) {
        shared.loading=false;
        // 旧形式の待機画像は画像読込後に識別子が確定する。
        if(fallback!==shared.fallback) void this.loadShared();
        this.updateHandButton();
        this.renderSharing();
      }
    }
  }

  renderSharing() {
    const shared=this.sharing;
    const conflict=Boolean(this.draft && shared?.remote && this.draftRevision!==shared.remote.revision);
    const migration=Boolean(shared?.migration);
    const unavailable=Boolean(shared && (!isImageRevision(shared.image) || shared.error));
    this.target.setAttribute('aria-busy',String(Boolean(shared?.loading)));
    const firstLoad=Boolean(this.draft && shared?.loading && !shared.remote);
    $('avatar-touch-sharing').hidden=!(migration || unavailable || firstLoad);
    $('avatar-touch-sharing-status').textContent=unavailable?'共有設定を確認できませんでした。':
      shared?.loading?'共有設定を確認中…':migration && shared.remote.settings
        ?'この端末と共有先に異なるタッチ設定があります。使う設定を選んでください。'
        :migration?'この端末のタッチ設定を同じルームの他の端末でも使えます。':'';
    $('avatar-touch-use-shared').hidden=!migration || !shared.remote.settings;
    $('avatar-touch-share-local').hidden=!migration;
    $('avatar-touch-use-shared').disabled=$('avatar-touch-share-local').disabled=Boolean(shared?.loading||shared?.saving||shared?.error);
    $('avatar-touch-reload').hidden=!unavailable||!isImageRevision(shared?.image);
    $('avatar-touch-reload').disabled=Boolean(shared?.loading||shared?.saving);
    $('avatar-touch-conflict').hidden=!conflict;
    $('avatar-touch-save-local').disabled=Boolean(shared?.loading||shared?.saving||shared?.error);
    $('avatar-touch-save').disabled=conflict||Boolean(shared?.loading||shared?.saving||shared?.error);
    $('avatar-touch-inherited').hidden=!shared?.fallback || shared.remote?.settings!==null || migration;
    this.editor.inert=Boolean(shared?.saving || this.switching);
    this.closeButton.disabled=this.editor.inert;
    this.target.disabled=!this.available||Boolean(this.switching || shared?.saving || (!shared?.remote && shared?.loading));
    this.open.disabled=!this.available||Boolean(this.switching || shared?.saving)||(!this.draft && (!shared?.remote||migration));
  }

  async saveShared(settings,baseRevision,{migration=false}={}) {
    const shared=this.sharing;
    if(!shared?.remote || shared.loading || shared.saving || shared.error)return;
    shared.saving=true;
    this.status.textContent='タッチ設定を共有先に保存しています…';
    this.saveStatus.textContent='保存中…';
    this.renderSharing();
    const complete=()=>{
      shared.saving=false;
      this.acknowledgeLegacy(shared);
      this.applySettings(shared.remote.settings);
      if(this.draft) {
        this.draftRevision=shared.remote.revision;
        this.resetSnapshot=null;
        this.dirty=false;
        this.saveStatus.textContent='保存済み';
        this.status.textContent='タッチ設定を共有先に保存しました。';
      } else {
        this.closeSettings('タッチ設定を共有先に保存しました。');
      }
    };
    try {
      const snapshot=await this.putSettings(shared.room,shared.image,{base_revision:baseRevision,settings});
      if(this.sharing!==shared)return;
      this.applySnapshot(shared,snapshot);
      complete();
    } catch(error) {
      if(this.sharing!==shared)return;
      shared.saving=false;
      await this.loadShared(); // 成否不明でも同じ設定を自動で送り直さない。
      if(this.sharing!==shared)return;
      if(!shared.error && shared.remote?.settings
          && settingsIdentity(shared.remote.settings)===settingsIdentity(settings)) {
        complete();
      } else {
        this.status.textContent=error.status===409
          ? migration?'共有先が更新されました。使う設定を選び直してください。':'共有設定が更新されました。下の操作から選べます。'
          :'保存結果を確認できませんでした。調整を保持しています。';
        this.saveStatus.textContent=this.status.textContent;
      }
    } finally {
      if(this.sharing===shared) {
        shared.saving=false;
        this.renderSettings();
      }
    }
  }

  createWordingFields() {
    this.wordingFields={};
    this.particleFields={};
    this.wordingPrefixes={};
    this.wordingPreviews={};
    const labels={poke:'短いタップ',hold:'長押し',slow:'ゆっくり撫でる',normal:'通常の速さで撫でる',fast:'素早く撫でる'};
    for(const key of wordingKeys) {
      const row=document.createElement('div');
      row.className='avatar-wording-row';
      const label=document.createElement('label');
      label.htmlFor='avatar-wording-'+key;
      label.textContent=labels[key];
      const prefix=this.wordingPrefixes[key]=document.createElement('span');
      prefix.className='avatar-wording-prefix';
      const particle=this.particleFields[key]=document.createElement('select');
      particle.id='avatar-particle-'+key;
      particle.setAttribute('aria-label',labels[key]+'の助詞');
      particle.append(new Option('引き継ぐ','inherit'),new Option('を','を'),new Option('に','に'),new Option('へ','へ'),new Option('なし',''));
      const input=this.wordingFields[key]=document.createElement('input');
      input.id=label.htmlFor;
      input.maxLength=32;
      const preview=this.wordingPreviews[key]=document.createElement('output');
      preview.id='avatar-wording-preview-'+key;
      preview.htmlFor=particle.id+' '+input.id;
      row.append(label,prefix,particle,input,preview);
      $('avatar-wording-fields').append(row);
    }
  }

  openSettings(part='cheek') {
    if(this.open.disabled)return;
    this.draftRevision=this.sharing.remote.revision;
    this.resetHover();
    this.stopReaction();
    this.clearTouch();
    this.draft={...structuredClone(this.regions),wording:{...this.wording},particles:{...this.particles},twoFinger:this.twoFingerContact??''};
    this.dirty=false;
    const entries=Object.entries(this.view.images||{}).filter(([,info])=>info.version);
    $('avatar-touch-source').hidden=entries.length<2;
    this.slot.replaceChildren(...entries.map(([slot])=>new Option(labels[slot]||slot,slot)));
    if(this.view.slot) {
      this.slot.value=this.view.slot;
      if(!this.view.pinned)this.pinImage(this.view.slot);
    }
    this.resetSnapshot=null;
    $('avatar-contact-options').open=false;
    this.contactPreview.value=this.contact.value;
    this.wordingPanel.open=false;
    this.numeric.open=false;
    this.wordingScope.value='all';
    this.showRegionAdd(false);
    this.refreshParts(this.draft[part]?part:'cheek');
    this.status.textContent='';
    this.saveStatus.textContent='';
    this.renderSettings();
    this.part.focus({preventScroll:true});
  }

  regionName(id,regions) {
    return regions[id]?.name||parts[id]||'名前未入力';
  }

  regionKeys() {
    return Object.keys(this.draft??{}).filter(id=>Object.hasOwn(parts,id)||avatarRegionId(id));
  }

  refreshParts(selected) {
    this.part.replaceChildren(...this.regionKeys().map(id=>new Option(this.regionName(id,this.draft),id)));
    this.part.value=selected;
    this.refreshWordingScopes();
  }

  refreshWordingScopes() {
    const selected=this.wordingScope.value;
    this.wordingScope.replaceChildren(new Option('共通の表現','all'),
      ...this.regionKeys().map(id=>new Option(this.regionName(id,this.draft),id)));
    this.wordingScope.value=this.regionKeys().includes(selected)?selected:'all';
  }

  showRegionAdd(show) {
    this.regionNewRow.hidden=!show;
    this.regionNew.setAttribute('aria-expanded',String(show));
    this.regionNewName.value='';
    this.updateRegionAdd();
    if(show)this.regionNewName.focus({preventScroll:true});
  }

  updateRegionAdd() {
    this.regionNew.disabled=this.regionKeys().filter(avatarRegionId).length>=maxCustomRegions;
    this.regionAdd.disabled=this.regionNew.disabled||!avatarRegionName(this.regionNewName.value.trim());
  }

  addRegion() {
    if(!this.draft||this.regionAdd.disabled)return;
    const id=randomUUID();
    const name=this.regionNewName.value.trim();
    const side=name.startsWith('右')?35:name.startsWith('左')?65:50;
    this.draft[id]={...defaultRegion(),x:side,y:name==='頭'?25:50,enabled:true,name};
    this.showRegionAdd(false);
    this.markDraftChanged();
    this.refreshParts(id);
    this.renderSettings();
    this.part.focus({preventScroll:true});
  }

  resetRegions() {
    if(!this.draft||this.resetSnapshot)return;
    this.resetSnapshot={draft:structuredClone(this.draft),part:this.part.value,dirty:this.dirty};
    this.dirty=true;
    const {wording,particles,twoFinger}=this.draft;
    this.draft={cheek:defaultRegion(),hand:defaultRegion(),wording,particles,twoFinger};
    this.refreshParts('cheek');
    this.saveStatus.textContent='範囲をリセットしました。保存すると反映されます。';
    this.renderSettings();
  }

  undoResetRegions() {
    if(!this.resetSnapshot)return;
    const {draft,part,dirty}=this.resetSnapshot;
    this.dirty=dirty;
    this.resetSnapshot=null;
    this.draft=draft;
    this.refreshParts(part);
    this.saveStatus.textContent='リセットを取り消しました。';
    this.renderSettings();
  }

  markDraftChanged() {
    this.dirty=true;
    this.saveStatus.textContent='未保存の変更があります。';
  }

  closeSettings(message='') {
    this.draft=null;
    this.resetSnapshot=null;
    this.clearTouch();
    this.status.textContent=message;
    this.renderSettings();
    if(this.view.pinned)this.pinImage(null);
    $('avatar-action-toggle').focus({preventScroll:true});
  }

  expressionDraft(field) {
    if(this.wordingScope.value==='all')return this.draft[field];
    return this.draft[this.wordingScope.value][field]??={};
  }

  renderWording() {
    if(!this.draft)return;
    const wording=this.expressionDraft('wording'), particles=this.expressionDraft('particles');
    for(const key of wordingKeys) {
      this.wordingFields[key].value=wording[key]??'';
      this.wordingFields[key].removeAttribute('aria-invalid');
      this.particleFields[key].value=particles[key]??'inherit';
    }
    this.renderWordingPreview();
  }

  renderWordingPreview() {
    if(!this.draft)return;
    const scope=this.wordingScope.value;
    const id=scope==='all'?this.part.value:scope;
    const name=this.regionName(id,this.draft);
    const contact=this.contactPreview.value || this.contact.value;
    const contact_name=this.runtimeContactName(contact);
    for(const key of wordingKeys) {
      const expression=resolveAvatarTouchExpression(scope==='all'?null:this.draft[id],this.draft.wording,this.draft.particles,key);
      const gesture=key==='poke'||key==='hold'?key:'stroke';
      const touch={part:avatarRegionId(id)?'custom':id,region_name:name,gesture,contact,contact_name,speed:gesture==='stroke'?key:undefined,...expression};
      this.wordingPrefixes[key].textContent=`［${contact_name??contacts[contact]}］で［${name}］`;
      this.wordingPreviews[key].textContent=describeAvatarTouch(touch);
    }
  }

  validateWording() {
    const scopes=[['all',this.draft.wording],...Object.entries(this.draft)
      .filter(([id])=>Object.hasOwn(parts,id)||avatarRegionId(id))
      .map(([id,region])=>[id,region.wording])];
    for(const [id,map] of scopes) {
      if(!map)continue;
      const key=wordingKeys.find(key=>map[key]&&!avatarTouchWording(map[key]));
      if(!key)continue;
      this.wordingScope.value=id;
      this.wordingPanel.open=true;
      this.renderSettings();
      const field=this.wordingFields[key];
      field.setAttribute('aria-invalid','true');
      this.status.textContent='表現は改行などを含めず32文字までで入力してください。';
      field.focus();
      return false;
    }
    return true;
  }

  saveSettings({overwrite=false}={}) {
    const shared=this.sharing;
    if(!this.draft || !shared?.remote || (this.draftRevision!==shared.remote.revision && !overwrite))return;
    const invalid=this.regionKeys().find(id=>
      (avatarRegionId(id)||this.draft[id].name!==undefined)&&!avatarRegionName(this.draft[id].name));
    if(invalid) {
      this.part.value=invalid;
      this.renderSettings();
      this.status.textContent='部位名は1〜24文字で入力してください。';
      this.saveStatus.textContent=this.status.textContent;
      this.regionNameInput.setAttribute('aria-invalid','true');
      this.regionNameInput.focus({preventScroll:true});
      return;
    }
    if(!this.validateWording())return;
    const {twoFinger,wording,particles,...regions}=this.draft;
    const settings=touchSettings(regions,wording,this.contactAssignment(twoFinger),particles);
    this.saveShared(settings,overwrite?shared.remote.revision:this.draftRevision);
  }

  renderSettings() {
    this.updateHandButton();
    this.renderSharing();
    const editing=Boolean(this.draft);
    this.editor.hidden=!editing;
    // 編集時の入力エラーはタッチ範囲を覆わず、設定欄の直前に表示する。
    const notices=$('avatar-notices');
    const scene=this.frame.closest('.avatar-scene');
    if(editing && notices.parentElement===scene) this.editor.before(notices);
    if(!editing && notices.parentElement!==scene) scene.append(notices);
    this.closeButton.hidden=!editing;
    this.frame.toggleAttribute('data-editing',editing);
    this.open.setAttribute('aria-expanded',String(editing));
    this.target.setAttribute('aria-label',editing?'ここを範囲の中央にする':'イラストに触れる');
    this.renderSettingsMarkers();
    this.updateRegionAdd();
    this.resetButton.disabled=Boolean(this.resetSnapshot);
    this.undoReset.hidden=!this.resetSnapshot;
    if(editing) {
      const id=this.part.value;
      const region=this.draft[id];
      this.regionNameInput.value=region.name??parts[id]??'';
      this.regionNameInput.removeAttribute('aria-invalid');
      $('avatar-region-remove').hidden=!avatarRegionId(id);
      this.regionReactionInput.value=region.reaction??(Object.hasOwn(parts,id)?id:'none');
      this.renderWording();
      this.enabled.checked=region.enabled;
      const assignment=this.contactAssignment(this.draft.twoFinger);
      if(assignment && !Array.from(this.twoFinger.options).some(option=>option.value===assignment))this.renderContactSelectors();
      this.twoFinger.value=assignment;
      for(const [field,input] of Object.entries(this.fields))input.value=region[field];
    }
  }

  renderSettingsMarkers() {
    this.selectedMarker=null;
    for(const [id,marker] of Object.entries(this.markers)) {
      const region=this.draft?.[id];
      marker.hidden=!region?.enabled;
      marker.toggleAttribute('data-selected',id===this.part.value);
      if(region?.enabled) {
        marker.firstElementChild.textContent=this.regionName(id,this.draft);
        this.prepareRegionMarker(marker,id,region);
      }
    }
    this.renderRegionMarkers();
  }

  renderRegionMarkers() {
    const markers=Object.entries(this.draft??{}).filter(([id,region])=>avatarRegionId(id)&&region.enabled)
      .map(([id,region])=>{
        const marker=document.createElement('span');
        marker.className='avatar-touch-region';
        marker.toggleAttribute('data-selected',id===this.part.value);
        const label=document.createElement('span');
        label.textContent=this.regionName(id,this.draft);
        marker.append(label);
        this.prepareRegionMarker(marker,id,region);
        return marker;
      });
    this.regionMarkers.replaceChildren(...markers);
  }

  prepareRegionMarker(marker,id,region) {
    this.position(marker,region);
    for(const handle of marker.querySelectorAll('.avatar-region-handle'))handle.remove();
    if(id!==this.part.value)return;
    this.selectedMarker=marker;
    for(const edge of ['left','right','top','bottom']) {
      const handle=document.createElement('span');
      handle.className='avatar-region-handle';
      handle.dataset.edge=edge;
      marker.append(handle);
    }
  }

  startRegionDrag(event) {
    const marker=this.selectedMarker;
    if(!this.draft||!marker?.contains(event.target))return false;
    const bounds=this.figure.getBoundingClientRect();
    if(!bounds.width||!bounds.height)return false;
    const part=this.part.value;
    this.regionDrag={
      id:event.pointerId,part,draft:this.draft,region:{...this.draft[part]},
      edge:event.target.dataset.edge,bounds,x:event.clientX,y:event.clientY,startedAt:event.timeStamp,
    };
    this.target.setPointerCapture(event.pointerId);
    return true;
  }

  moveRegionDrag(event) {
    const drag=this.regionDrag;
    if(drag?.id!==event.pointerId||this.draft!==drag.draft||this.part.value!==drag.part)return;
    if(!drag.moved) {
      if(Math.hypot(event.clientX-drag.x,event.clientY-drag.y)<=pokeDistance)return;
      drag.moved=true;
    }
    const {region,edge,bounds}=drag;
    const dx=(event.clientX-drag.x)*100/bounds.width;
    const dy=(event.clientY-drag.y)*100/bounds.height;
    const current=this.draft[drag.part];
    if(!edge) {
      current.x=bounded(Math.round(region.x+dx),0,100);
      current.y=bounded(Math.round(region.y+dy),0,100);
    } else {
      const horizontal=edge==='left'||edge==='right';
      const center=horizontal?'x':'y', size=horizontal?'width':'height';
      const direction=edge==='left'||edge==='top'?-1:1;
      const fixed=region[center]-direction*region[size]/2;
      current[size]=bounded(Math.round(region[size]+direction*(horizontal?dx:dy)),4,100);
      current[center]=bounded(Math.round(fixed+direction*current[size]/2),0,100);
    }
    for(const [field,input] of Object.entries(this.fields))input.value=current[field];
    this.position(this.selectedMarker,current);
  }

  finishRegionDrag(event,cancelled=false) {
    const drag=this.regionDrag;
    if(drag?.id!==event.pointerId)return;
    if(cancelled && this.draft===drag.draft) {
      Object.assign(this.draft[drag.part],drag.region);
      this.renderSettings();
    } else {
      this.moveRegionDrag(event);
      if(drag.moved)this.markDraftChanged();
      else if(this.draft===drag.draft && drag.part===this.part.value &&
          event.timeStamp-drag.startedAt<=pokeDuration) {
        const point=this.point(event);
        if(point)Object.assign(this.draft[drag.part],point);
        this.markDraftChanged();
        this.renderSettings();
      }
    }
    this.regionDrag=null;
  }

  position(element,{x,y,width,height}) {
    Object.assign(element.style,{left:x+'%',top:y+'%',width:width+'%',height:height+'%'});
  }

  visible() {
    return this.available&&!document.hidden&&!$('conversation-view').hidden&&!$('visual-panel').hidden;
  }

  point(event) {
    const bounds=this.figure.getBoundingClientRect();
    if(!bounds.width||!bounds.height)return null;
    return {
      x:percentage((event.clientX-bounds.left)/bounds.width),
      y:percentage((event.clientY-bounds.top)/bounds.height),
    };
  }

  armHeartbeat(press) {
    const room=this.room();
    const current=()=>this.room()===room && this.gesture===press && !this.draft;
    this.heartbeat.prepare();
    this.heartbeatStatus(room).then(status=>{
      if(current()&&status?.room_id===room)press.status=status;
    }).catch(()=>{}); // 状態を取得できないときは安静時の拍で続ける
    this.holdTimer=setTimeout(()=>{
      if(!current()||!this.visible()||press.stroke||press.vertical)return;
      this.stopReaction();
      this.preview.hidden=true;
      this.heartbeat.start(press.point,()=>press.status);
    },holdDuration);
  }

  stopHeartbeat() {
    clearTimeout(this.holdTimer);
    this.heartbeat.stop();
  }

  clearTouch() {
    this.stopHeartbeat();
    this.gesture=null;
    this.regionDrag=null;
    this.pair=null;
    delete this.preview.dataset.hold;
    this.preview.hidden=true;
  }

  previewTouch(point,stroke) {
    if(!point||!this.visible()||this.draft)return;
    this.preview.style.left=point.x+'%';
    this.preview.style.top=point.y+'%';
    this.preview.dataset.stroke=String(stroke);
    this.preview.hidden=false;
  }

  regionReaction(id) {
    return this.regions[id]?.reaction ?? (Object.hasOwn(parts,id)?id:'none');
  }

  handRegion() {
    return Object.keys(this.regions??{}).find(id=>this.regions[id].enabled && this.regionReaction(id)==='hand');
  }

  startTouch(event) {
    if(!this.visible()||event.button!==0||this.regionDrag)return;
    if(event.isPrimary&&this.startRegionDrag(event))return;
    if(this.pair) {this.clearTouch();return;}
    if(!event.isPrimary) {
      if(event.pointerType==='touch')this.startPair(event);
      return;
    }
    this.clearTouch();
    this.resetHover();
    const point=this.point(event);
    if(!point)return;
    const direct=event.pointerType==='touch'||event.pointerType==='pen';
    const bounds=this.figure.getBoundingClientRect();
    this.gesture={
      id:event.pointerId,point,x:event.clientX,y:event.clientY,time:event.timeStamp,distance:0,vertical:false,
      type:event.pointerType,direct,stroke:false,handOfferTriggered:false,minimum:Math.min(14,Math.max(8,bounds.width*.08)),
      part:this.partAt(point)||(direct?this.partAt(point,touchHitSlop):null),
      bounds,contact:this.contact.value,contact_name:this.runtimeContactName(this.contact.value),motion:{x:event.clientX,y:event.clientY,distance:0,at:event.timeStamp},
    };
    this.target.setPointerCapture(event.pointerId);
    if(direct)this.previewTouch(point,false);
    if(this.gesture.part&&!this.draft) {
      const gesture=this.gesture;
      if(this.regionReaction(gesture.part)==='heartbeat') {
        this.armHeartbeat(gesture);
        return;
      }
      this.holdTimer=setTimeout(()=>{
        if(this.gesture!==gesture||gesture.distance>pokeDistance||!this.visible())return;
        if(this.regionReaction(gesture.part)==='hand') {
          // 設定済みの手は既存の手を差し出す処理へ直接つなぐ。
          // 先に印を付けて、pointerupで従来の長押し反応を重ねない。
          gesture.handOfferTriggered=true;
          this.preview.hidden=true;
          delete this.preview.dataset.hold;
          this.reactTo('hold',gesture.point,{duration:holdDuration,part:gesture.part,contact:gesture.contact,contact_name:gesture.contact_name});
          this.offerHand(gesture.part);
          return;
        }
        this.previewTouch(point,false);
        this.preview.dataset.hold='';
      },holdDuration);
    }
  }

  startPair(event) {
    const first=this.gesture;
    this.clearTouch();
    if(this.draft||first?.type!=='touch'||!this.twoFingerContact || !this.contactList?.options.some(option=>option.id===this.twoFingerContact)
        ||first.distance>pokeDistance||first.stroke||first.vertical
        ||event.timeStamp-first.time>twoFingerStartGap||!first.part)return;
    const point=this.point(event);
    if(!point||(this.partAt(point)||this.partAt(point,touchHitSlop))!==first.part)return;
    this.target.setPointerCapture(event.pointerId);
    this.pair={
      point:{x:(first.point.x+point.x)/2,y:(first.point.y+point.y)/2},
      time:first.time,part:first.part,contact:this.twoFingerContact,contact_name:this.runtimeContactName(this.twoFingerContact),
      pointers:new Map([[first.id,{x:first.x,y:first.y}],[event.pointerId,{x:event.clientX,y:event.clientY}]]),
    };
    this.previewTouch(this.pair.point,false);
  }

  pairMoved(event,pair) {
    const start=pair.pointers.get(event.pointerId);
    return start&&Math.hypot(event.clientX-start.x,event.clientY-start.y)>pokeDistance;
  }

  endPair(event,pair) {
    if(!pair.pointers.has(event.pointerId))return;
    if(this.pairMoved(event,pair)||event.timeStamp-pair.time>twoFingerDuration) {
      this.clearTouch();
      return;
    }
    pair.pointers.delete(event.pointerId);
    if(pair.pointers.size)return;
    this.clearTouch();
    if(this.visible())this.reactTo('poke',pair.point,{duration:event.timeStamp-pair.time,part:pair.part,contact:pair.contact,contact_name:pair.contact_name,showPoke:true});
  }

  moveTouch(event) {
    if(this.regionDrag) {this.moveRegionDrag(event);return;}
    if(this.pair) {
      if(this.pairMoved(event,this.pair))this.clearTouch();
      return;
    }
    if(event.pointerType==='mouse'&&event.buttons===0&&!this.gesture) {
      this.trackHover(event);
      return;
    }
    const gesture=this.gesture;
    if(gesture?.id!==event.pointerId)return;
    if(gesture.handOfferTriggered)return;
    if(event.type==='pointermove'&&event.pointerType==='mouse'&&!(event.buttons&1)
        &&this.regionReaction(gesture.part)==='heartbeat') {
      this.clearTouch();
      return;
    }
    const dx=Math.abs(event.clientX-gesture.x),dy=Math.abs(event.clientY-gesture.y);
    gesture.distance=Math.max(gesture.distance,Math.hypot(dx,dy));
    // 拡大表示やリモートの指入力では、撫で始める距離未満の揺れで長押しだけが消えないようにする。
    if(!this.draft&&this.regionReaction(gesture.part)==='heartbeat'&&gesture.distance<gesture.minimum) {
      const point=this.point(event);
      if(point&&this.partAt(point)===gesture.part)return;
    }
    if(gesture.distance>pokeDistance) {
      this.stopHeartbeat();
      delete this.preview.dataset.hold;
      this.preview.hidden=true;
    }
    if(!gesture.direct || gesture.vertical)return;
    if(dy>10 && dy>dx*1.15) {
      gesture.vertical=true;
      this.preview.hidden=true;
      return;
    }
    const motion=gesture.motion;
    if(Math.hypot(event.clientX-motion.x,event.clientY-motion.y)>=2) {
      motion.distance+=normalizedStep(event.clientX-motion.x,event.clientY-motion.y,gesture.bounds);
      Object.assign(motion,{x:event.clientX,y:event.clientY,at:event.timeStamp});
    }
    if(dx>=gesture.minimum && dx>=dy*1.15)gesture.stroke=true;
    if(gesture.stroke) {
      this.stopHeartbeat();
      if(this.regionReaction(gesture.part)==='cheek' && motion.at===event.timeStamp)this.cheekActivity(this.key);
      this.previewTouch(this.point(event),true);
    }
  }

  endTouch(event) {
    if(this.regionDrag) {this.finishRegionDrag(event);return;}
    if(this.pair) {this.endPair(event,this.pair);return;}
    const gesture=this.gesture;
    if(gesture?.id!==event.pointerId)return;
    this.moveTouch(event);
    const feltHeartbeat=this.heartbeat.active;
    this.clearTouch();
    if(!this.visible()||gesture.vertical)return;
    const duration=event.timeStamp-gesture.time;
    if(gesture.handOfferTriggered)return;
    if(!this.draft&&this.regionReaction(gesture.part)==='hand'&&!gesture.stroke&&duration>=holdDuration) {
      if(gesture.distance<=pokeDistance) {
        gesture.handOfferTriggered=true;
        this.reactTo('hold',gesture.point,{duration,part:gesture.part,contact:gesture.contact,contact_name:gesture.contact_name});
        this.offerHand(gesture.part);
      }
      return;
    }
    const poke=!gesture.stroke&&gesture.distance<=pokeDistance&&duration<holdDuration;
    if(this.draft) {
      if(poke&&duration<=pokeDuration) {
        Object.assign(this.draft[this.part.value],gesture.point,{enabled:true});
        this.markDraftChanged();
        this.renderSettings();
      }
      return;
    }
    const {point,part,contact,contact_name,motion}=gesture;
    if(feltHeartbeat) {
      this.reactTo('hold',point,{duration,part,contact,contact_name});
      return;
    }
    if(poke)this.reactTo('poke',point,{duration,part,contact,contact_name,showPoke:gesture.direct});
    else if(gesture.stroke)this.reactTo('stroke',point,{duration,part,contact,contact_name,speed:pace(motion.distance,motion.at-gesture.time)});
    else if(part&&gesture.distance<=pokeDistance&&duration>=holdDuration)this.reactTo('hold',point,{duration,part,contact,contact_name,showPoke:true});
  }

  resetHover() {
    this.hover=null;
  }

  trackHover(event) {
    if(!this.visible()||this.draft)return;
    const point=this.point(event);
    const part=point&&this.partAt(point);
    if(!part) {this.resetHover();return;}
    const {clientX:x,clientY:y,timeStamp:now}=event;
    const previous=this.hover;
    if(!previous||previous.part!==part||now-previous.lastAt>hoverGapThreshold) {
      this.hover={part,startedAt:now,lastAt:now,x,y,minX:x,maxX:x,minY:y,maxY:y,distance:0,
        normalizedDistance:0,bounds:this.figure.getBoundingClientRect()};
      return;
    }
    const step=Math.hypot(x-previous.x,y-previous.y);
    if(step<hoverMoveThreshold)return;
    if(this.regionReaction(part)==='cheek')this.cheekActivity(this.key);
    previous.normalizedDistance+=normalizedStep(x-previous.x,y-previous.y,previous.bounds);
    Object.assign(previous,{lastAt:now,x,y,minX:Math.min(x,previous.minX),maxX:Math.max(x,previous.maxX),
      minY:Math.min(y,previous.minY),maxY:Math.max(y,previous.maxY),distance:previous.distance+step});
    const duration=now-previous.startedAt;
    const span=Math.hypot(previous.maxX-previous.minX,previous.maxY-previous.minY);
    // 一方向に通過した距離や、狭い範囲での揺れだけでは撫でにしない。
    if(duration<hoverDurationThreshold||span<hoverSpanThreshold||previous.distance<hoverDistanceThreshold
        ||previous.distance-span<hoverReturnThreshold||now<(this.hoverCooldownUntil??0))return;
    this.hoverCooldownUntil=now+hoverCooldown;
    this.resetHover();
    this.reactTo('stroke',point,{duration,part,contact:this.contact.value,contact_name:this.runtimeContactName(this.contact.value),speed:pace(previous.normalizedDistance,duration)});
  }

  partAt(point,slop=0) {
    const bounds=slop?this.figure.getBoundingClientRect():null;
    const extraWidth=bounds?.width?slop*200/bounds.width:0;
    const extraHeight=bounds?.height?slop*200/bounds.height:0;
    let hit=null, nearest=Infinity, smallest=Infinity;
    for(const [part,region] of Object.entries(this.regions)) {
      if(!region.enabled)continue;
      const distance=((point.x-region.x)*2/(region.width+extraWidth))**2+((point.y-region.y)*2/(region.height+extraHeight))**2;
      const area=region.width*region.height;
      if(distance<=1&&(distance<nearest||distance===nearest&&area<smallest)) {
        hit=part;
        nearest=distance;
        smallest=area;
      }
    }
    return hit;
  }

  reactTo(gesture,point,{duration,part,contact,contact_name,speed,showPoke=false}) {
    const key=gesture==='stroke'?speed:gesture;
    const region=this.regions[part];
    const expression=resolveAvatarTouchExpression(region,this.wording,this.particles,key);
    const reaction=this.regionReaction(part);
    const name=part?this.regionName(part,this.regions):'イラスト';
    const custom=avatarRegionId(part);
    const detail=custom?{part:'custom',region_id:part,region_name:name}:{part,region_name:region?.name};
    const touch={...detail,gesture,contact,contact_name,speed,...expression};
    touch.particle=avatarTouchPhrase(touch).particle;
    if(gesture==='stroke')touch.reaction=reaction==='cheek'?'cheek':'none';
    const animationPart=reaction==='none'&&!custom?part:reaction;
    const specialized=animationPart==='hand'||animationPart==='cheek';
    let status=describeAvatarTouch({...touch,region_name:name});
    if(!expression.wording) status=status.replace(/(撫でられた|触れられた|つつかれた)$/u, action=>({
      '撫でられた':'撫でました','触れられた':'触れました','つつかれた':'つつきました',
    })[action]);
    if(contact==='fingertip'&&!contact_name&&!expression.wording)status=status.slice('指先で'.length);
    if(part)this.touched({...touch,duration_ms:Math.max(0,Math.round(duration))});
    // 鼓動を離した瞬間に通常の長押しの光や拡大を重ねない。
    if(reaction==='heartbeat'&&gesture==='hold') {
      this.status.textContent=status+'。';
      return;
    }
    this.react(specialized?animationPart+'-'+gesture:gesture,status+'。');
    this.frame.dataset.contact=contact;
    if(speed)this.frame.dataset.speed=speed;
    if(gesture==='stroke'||showPoke||contact!=='fingertip') {
      this.position(this.glow,{...point,width:30,height:30});
      this.glow.hidden=false;
      if(gesture==='stroke'&&!reducedMotion.matches)this.animation=this.glow.animate([
        {opacity:0,scale:.75},{opacity:1,offset:.28},{opacity:0,scale:1.35},
      ],{duration:900,easing:'ease-out'});
    }
  }

  clearCheekDecision() {
    clearTimeout(this.cheekTimer);
    this.cheekGlow.hidden=true;
    this.cheekStatus.textContent='';
    delete this.frame.dataset.cheekDecision;
  }

  receiveCheekStroke(event,scope,regionId='cheek') {
    if(this.key!==scope || event.room_id!==this.room() || !this.visible() || this.draft
        || !this.regions[regionId]?.enabled || this.regionReaction(regionId)!=='cheek' || this.cheekSeen.has(event.event_id))return;
    const labels={reacted:`${this.regionName(regionId,this.regions)}を撫でると、穏やかな反応が返りました。`,
      declined:'今は反応を控えました。',undetermined:'頬のタッチへの反応は未確定です。'};
    if(!Object.hasOwn(labels,event.result))return;
    this.cheekSeen.add(event.event_id);
    if(this.cheekSeen.size>64)this.cheekSeen.delete(this.cheekSeen.values().next().value);
    this.clearCheekDecision();
    this.frame.dataset.cheekDecision=event.result;
    this.cheekStatus.textContent=labels[event.result];
    if(event.result==='reacted') {
      const {x,y}=this.regions[regionId];
      this.position(this.cheekGlow,{x,y,width:24,height:24});
      this.cheekGlow.hidden=false;
    }
    this.cheekTimer=setTimeout(()=>this.clearCheekDecision(),3500);
  }

  updateHandButton() {
    this.handButton.hidden=!this.available||!this.handRegion()||Boolean(this.draft);
    this.handButton.disabled=this.handButton.hidden||Boolean(this.handOperation);
  }

  currentHandOperation(operation) {
    return this.handOperation===operation&&this.room()===operation.room
      &&this.epoch()===operation.epoch&&this.key===operation.key;
  }

  handResponse(event,operation) {
    return event?.version===1&&event.type==='avatar.hand_offer'&&event.room_id===operation.room
      &&event.operation_id===operation.id&&event.region_id==='hand'
      &&['pending','returned','declined','undetermined','off'].includes(event.result);
  }

  exhibitionHand(kind) {
    const prior=this.exhibitionInvitation;
    this.exhibitionInvitation=kind==='pending' ? this.room() : null;
    if(prior) this.hideHandGlow();
    const point=this.regions?.[this.handRegion()];
    if(kind && point && !document.hidden) this.showHandGlow(point,kind);
  }

  hideHandGlow() {
    clearTimeout(this.handTimer);
    this.handAnimation?.cancel();
    this.handAnimation=null;
    this.handGlow.hidden=true;
    delete this.frame.dataset.handOffer;
  }

  showHandGlow(point,kind) {
    this.hideHandGlow();
    this.position(this.handGlow,{x:point.x,y:point.y,width:24,height:24});
    this.handGlow.hidden=false;
    this.frame.dataset.handOffer=kind;
    if(kind==='returned'&&!reducedMotion.matches) {
      this.handAnimation=this.handGlow.animate(
        [{scale:1,opacity:1},{scale:.45,opacity:1,offset:.42},{scale:.48,opacity:0}],
        {duration:650,easing:'ease-out'},
      );
    }
    if(kind!=='pending')this.handTimer=setTimeout(()=>this.hideHandGlow(),650);
  }

  async readHandResponse(operation) {
    // 結果が届かなかったときは同じ操作を読む。POSTは一度だけ。
    for(const delay of [0,300,600,1000,1600,2300,3000,3400]) {
      if(delay)await new Promise(resolve=>setTimeout(resolve,delay));
      if(!this.currentHandOperation(operation))return null;
      try {
        const event=await this.handOfferResult(operation.room,operation.id);
        if(this.handResponse(event,operation)&&event.result!=='pending')return event;
      } catch {}
    }
    return null;
  }

  async offerHand(regionId=this.handRegion()) {
    if(this.handButton.disabled||!this.visible()||!this.room()||!this.regions[regionId]?.enabled
      ||this.regionReaction(regionId)!=='hand')return;
    const operation={room:this.room(),epoch:this.epoch(),key:this.key,id:randomUUID(),point:{...this.regions[regionId]}};
    this.handOperation=operation;
    this.updateHandButton();
    this.handStatus.textContent='手を差し出しました。';
    this.showHandGlow(operation.point,'pending');

    let event;
    try {
      event=await this.handOffer(operation.room,{operation_id:operation.id,region_id:'hand'});
    } catch {}
    if(!this.currentHandOperation(operation))return;
    if(!this.handResponse(event,operation)||event.result==='pending')event=await this.readHandResponse(operation);
    if(!this.currentHandOperation(operation))return;

    const result=event?.result??'undetermined';
    const messages={off:'手を差し出しました。',returned:'手を握り返しました。',declined:'今は見送りました。',undetermined:'判断は未確定です。'};
    this.handStatus.textContent=messages[result];
    if(this.visible()&&!this.draft&&!document.hidden) {
      this.showHandGlow(operation.point,result);
      if(result==='returned'&&/Android/i.test(navigator.userAgent)) {
        try {navigator.vibrate?.(45);} catch {}
      }
    } else this.hideHandGlow();
    if(event)document.dispatchEvent(new CustomEvent('nexus:avatar-hand-offer',{detail:event}));
    this.handOperation=null;
    this.updateHandButton();
  }

  respond() {
    if(this.visible()&&!this.draft)this.react('reply','返答が届きました。');
  }

  react(kind,message) {
    this.stopReaction();
    this.frame.dataset.reaction=kind;
    const mood=this.emotion();
    const gentle=['calm','tender','affection'].includes(mood);
    if(gentle)this.frame.dataset.emotion='gentle';
    this.status.textContent=message;
    if(!reducedMotion.matches&&!kind.endsWith('stroke')) {
      const peak=kind==='reply'?'translateY(-5px) scale(1.012)'
        :kind==='cheek-poke'?(gentle?'translateY(-3px)':'translateY(-4px) rotate(-1deg)'):'scale(1.024)';
      this.animation=(this.image.hidden ? $('avatar-video-card') : this.image).animate([{transform:'none'},{transform:peak,offset:.35},{transform:'none'}],{
        duration:650,easing:'ease-in-out',
      });
    }
    this.timer=setTimeout(()=>this.stopReaction(),900);
  }

  stopReaction() {
    clearTimeout(this.timer);
    this.animation?.cancel();
    this.animation=null;
    this.glow.hidden=true;
    delete this.frame.dataset.reaction;
    delete this.frame.dataset.contact;
    delete this.frame.dataset.speed;
    delete this.frame.dataset.emotion;
  }
}
