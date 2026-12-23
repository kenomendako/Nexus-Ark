import {sha256Hex} from './crypto_compat.js';
import {RoomBackground} from './room_background.js';
// 外観の共通/ルーム差分と認証済み既存画像。未取得値や古い基準を自動保存しない。
const $=id=>document.getElementById(id);
const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n;};
const colorNames={bg:'画面の背景',sidebar:'サイドバー',panel:'パネル',ink:'文字',olive:'アクセント',accent_bg:'アクセント背景色',user:'自分の発言の背景色',persona:'ペルソナ発言の背景色',nav_active:'選択中のメニュー背景色'};
// アバターの表示先は表情・動画・基本画像を選ぶ AvatarExpressions だけが更新する。
const imageIds={avatar:[],scenery:['avatar-scenery','location-image','location-large-image','mobile-location-image','page-scenery']};
const isHash=value=>typeof value==='string' && /^[a-f0-9]{64}$/.test(value);
const backgroundRanges={background_strength:100,background_x:100,background_y:100,background_blur:20};
const rangeUnit=key=>key==='background_blur'?' px':'%';
const fieldKeys=[...['light','dark'].flatMap(mode=>Object.keys(colorNames).map(key=>mode+'_'+key)),'theme','scenery_mode','page_background','background_fit',...Object.keys(backgroundRanges),'chat_transparency','sidebar_transparency','panel_transparency','user_transparency','persona_transparency','avatar_background_use_panel','light_avatar_background','dark_avatar_background','avatar_background_transparency'];
function validValue(key,value,inherit=false) {
  if(!fieldKeys.includes(key))return false;if(inherit && value===null)return true;
  if(key==='theme')return ['light','dark'].includes(value);
  if(key==='scenery_mode')return ['separate','avatar','none'].includes(value);
  if(key==='page_background'||key==='avatar_background_use_panel')return typeof value==='boolean';
  if(key==='background_fit')return ['contain','cover'].includes(value);
  if(key.endsWith('transparency')||key in backgroundRanges)return Number.isInteger(value)&&value>=0&&value<=(backgroundRanges[key]??100);
  return typeof value==='string' && /^#[a-f0-9]{6}$/i.test(value);
}
function validSnapshot(value,room) {
  return value?.room_id===room && isHash(value.room_revision) && isHash(value.common_revision) && ['common','effective','defaults'].every(name=>value[name] && fieldKeys.every(key=>validValue(key,value[name][key]))) && value.overrides && Object.entries(value.overrides).every(([key,value])=>validValue(key,value));
}
function validDraft(value,scope) {
  return value && isHash(value.base_revision) && value.changes && typeof value.changes==='object' && !Array.isArray(value.changes) && Object.entries(value.changes).every(([key,value])=>validValue(key,value,scope==='room')) && typeof value.inherit_all==='boolean' && !(value.inherit_all && (scope==='common'||Object.keys(value.changes).length));
}

function rgba(color,alpha) {const c=color.match(/[a-f\d]{2}/gi).map(v=>parseInt(v,16));return `rgba(${c.join(',')},${alpha})`;}
function blend(a,b,ratio) {return '#'+a.match(/[a-f\d]{2}/gi).map((v,i)=>Math.round(parseInt(v,16)*ratio+parseInt(b.slice(1+i*2,3+i*2),16)*(1-ratio)).toString(16).padStart(2,'0')).join('');}
function luminance(color) {
  const values=color.match(/[a-f\d]{2}/gi).map(value=>parseInt(value,16)/255).map(value=>value<=.03928?value/12.92:((value+.055)/1.055)**2.4);
  return .2126*values[0]+.7152*values[1]+.0722*values[2];
}
function contrastRatio(first,second) {
  const values=[luminance(first),luminance(second)].sort((a,b)=>b-a);
  return (values[0]+.05)/(values[1]+.05);
}
function contrastForeground(color) {
  // Keep the palette's off-white/off-black first, but select the candidate
  // with the highest contrast so custom mid-tones stay readable as well.
  return ['#263022','#f4f4eb','#000000','#ffffff']
    .reduce((best,candidate)=>contrastRatio(candidate,color)>contrastRatio(best,color)?candidate:best);
}

export class AppearanceView {
  constructor({api,room,epoch,read,write,open,name,storageKey,avatarChanged=()=>{},openAvatarSettings=null}) {
    Object.assign(this,{api,room,epoch,read,write,openSettings:open,name,storageKey,avatarChanged,openAvatarSettings});
    this.scope='room';this.states=new Map();this.snapshot=null;this.roomSerial=0;this.activeRoom=null;this.imageFlight=null;this.images={};this.ready={};this.loading=null;this.settingsSerial=0;
    // 折りたたみ状態は保存設定とは分離する。再描画やスコープ変更で未保存値を失わない。
    this.sectionOpen={colors:false,images:false,background:false};this.subsectionOpen={};
    this.view=$('settings-view');
    $('settings-dialog')?.remove();$('portrait')?.remove();document.querySelector('.scene-window')?.remove();
    this.view.innerHTML=`<div class="settings-shell">
      <nav class="settings-categories" aria-label="設定の分類"><button class="active" aria-current="page" id="appearance-category">表示・アバター</button>
      <button type="button" id="api-keys-category">APIキー</button><button type="button" id="model-settings-category">モデル・プロバイダー</button><button type="button" id="model-extras-category">推論・生成・画像・検索</button><button type="button" id="conversation-voice-category">会話・音声</button><button type="button" id="memory-context-category">記憶・知識</button><button type="button" id="integrations-settings-category">通知・天気・カレンダー</button><button type="button" id="devices-category">デバイス連携</button><button type="button" id="lite-settings-shortcut">スマホで使う（Lite）</button><button type="button" id="system-settings-category">データ・システム</button></nav>
      <div class="settings-detail" id="appearance-detail"><button id="settings-categories-back" class="text-button">← 設定の分類へ戻る</button>
      <header class="settings-detail-header"><div><p id="appearance-room" class="eyebrow"></p><h2>表示・アバター</h2><p>配色・透明度・画像の表示と背景を調整します。</p></div></header>
      <details class="settings-card appearance-section" id="chat-mask-settings">
        <summary><span class="appearance-section-title">文字列マスク（このブラウザの表示置換）</span></summary>
        <div class="appearance-section-content">
          <label><input id="chat-mask-enabled" type="checkbox"> 文字列マスクを有効にする</label>
          <p class="dialog-description">このブラウザで会話を表示・コピーするときに、登録した文字列を置き換えます。</p>
          <ul id="chat-mask-rules" aria-label="登録済みのルール" hidden></ul>
          <form id="chat-mask-form">
            <label>元の文字列 <input id="chat-mask-find" type="text" maxlength="120" required></label>
            <label>置き換え後の文字列 <input id="chat-mask-replace" type="text" maxlength="120"></label>
            <div class="chat-mask-actions">
              <label>背景色 <input id="chat-mask-color" type="color" value="#62827e"></label>
              <button class="secondary-button" type="submit">ルールを追加</button>
            </div>
            <p id="chat-mask-status" role="status"></p>
          </form>
        </div>
      </details>
      <details class="settings-card appearance-section" id="conversation-preferences"><summary><span class="appearance-section-title">文字サイズ・送信キー</span></summary>
      <div class="appearance-section-content"><p>このブラウザの全ルームに適用します。</p>
      <label class="settings-field">会話本文の文字サイズ <select id="chat-font-size"><option value="13">13 px</option><option value="15">15 px</option><option value="17">17 px</option><option value="19">19 px</option><option value="22">22 px</option><option value="25">25 px</option></select></label>
      <label class="settings-field">PCの送信キー <select id="send-key"><option value="shift-enter">Shift＋Enter</option><option value="ctrl-enter">Ctrl＋Enter</option></select></label>
      <p>Enterは改行です。スマートフォンでは送信ボタンを使います。</p><p id="conversation-preferences-status" role="status"></p></div></details>
      <div class="settings-scope" role="group" aria-label="外観設定の対象"><button id="appearance-scope-room" type="button">このルーム</button><button id="appearance-scope-common" type="button">アプリ共通</button></div>
      <p id="appearance-context" class="settings-context-note"></p><p id="appearance-status" role="status"></p>
      <div class="appearance-tools"><button id="appearance-reload" type="button" class="secondary-button">最新の設定を確認</button><button id="appearance-inherit-all" type="button" class="text-button">全項目を共通に戻す</button></div>
      <section id="appearance-conflict-review" class="settings-card" aria-labelledby="appearance-conflict-title" hidden>
        <h3 id="appearance-conflict-title">変更した項目を確認</h3>
        <p id="appearance-conflict-hint"></p>
        <ul id="appearance-conflict-values"></ul>
        <button id="appearance-rebase" type="button" class="primary-button">この端末の変更を使う</button>
      </section>
      <form id="appearance-form" class="settings-editor"><div id="appearance-fields"></div>
      <div class="settings-savebar"><span id="appearance-save-status" role="status"></span><div><button id="appearance-cancel" type="button" class="text-button">調整を取り消す</button><button id="appearance-save" type="submit" class="primary-button">保存する</button></div></div></form>
      <p class="setting-description">既存画像を表示します。透過画像は背景と重ね、不透明画像は元画像を保って表示します。</p>
      <p class="setting-description">静止画と表情の登録は「アバター・表情管理」から行えます。 <button id="appearance-open-avatar" type="button" class="secondary-button">アバター・表情管理を開く</button></p></div>
      <div class="settings-detail" id="memory-context-detail" hidden></div><div class="settings-detail" id="conversation-voice-detail" hidden></div><div class="settings-detail" id="api-keys-detail" hidden></div><div class="settings-detail" id="model-settings-detail" hidden></div><div class="settings-detail" id="model-extras-detail" hidden></div><div class="settings-detail" id="integrations-settings-detail" hidden></div><div class="settings-detail" id="devices-detail" hidden></div><div class="settings-detail" id="system-settings-detail" hidden></div></div>`;
    this.view.querySelector('#appearance-category').addEventListener('click',()=>this.selectCategory('appearance'));
    $('devices-category').addEventListener('click',()=>this.selectCategory('devices'));
    $('system-settings-category').addEventListener('click',()=>this.selectCategory('system'));
    $('integrations-settings-category').addEventListener('click',()=>this.selectCategory('integrations'));
    $('memory-context-category').addEventListener('click',()=>this.selectCategory('memory'));
    $('conversation-voice-category').addEventListener('click',()=>this.selectCategory('voice'));
    $('api-keys-category').addEventListener('click',()=>this.selectCategory('keys'));
    $('model-settings-category').addEventListener('click',()=>this.selectCategory('models'));
    $('model-extras-category').addEventListener('click',()=>this.selectCategory('model-extras'));
    $('settings-categories-back').addEventListener('click',()=>this.closeDetail());
    for(const scope of ['room','common']) $('appearance-scope-'+scope).addEventListener('click',()=>{this.scope=scope;this.render();});
    $('appearance-rebase').addEventListener('click',()=>this.rebaseDraft());
    $('appearance-reload').addEventListener('click',()=>this.load());
    $('appearance-inherit-all').addEventListener('click',()=>{
      const s=this.state('room');if(!this.snapshot||s.loading||s.saving)return;
      if(s.draft && !confirm('今の調整を取り消し、全項目を共通へ戻す調整に替えますか？'))return;
      s.draft={base_revision:this.snapshot.room_revision,changes:{},inherit_all:true};s.conflict=false;s.message='共通に戻す調整は未保存です。';this.persist(s);this.render();this.apply();
    });
    $('appearance-form').addEventListener('submit',event=>{event.preventDefault();this.save();});
    $('appearance-cancel').addEventListener('click',()=>{
      const s=this.state();if(s.saving)return;s.draft=null;s.badDraft=null;s.conflict=false;s.message='調整を取り消しました。';this.persist(s);this.render();this.apply();
    });
    const openAvatarBtn=$('appearance-open-avatar');
    if(openAvatarBtn) {
      if(this.openAvatarSettings) openAvatarBtn.addEventListener('click',()=>this.openAvatarSettings());
      else openAvatarBtn.hidden=true;
    }
    this.headerNotice=el('div','','appearance-header-notice');this.headerNotice.hidden=true;this.headerNotice.setAttribute('role','status');
    this.headerText=el('span');
    const button=el('button','外観設定を開く','text-button');button.type='button';
    button.addEventListener('click',()=>{
      if(!this.state().draft) this.scope=this.state('room').draft?'room':'common';
      this.openSettings();
      this.render();
    });
    this.headerNotice.append(this.headerText,button);document.querySelector('.main-header').after(this.headerNotice);
    this.imageStatus=el('p','既存画像を確認中…','appearance-image-status');this.imageStatus.id='appearance-image-status';this.imageStatus.setAttribute('role','status');$('avatar-notices').append(this.imageStatus);
    this.locationStatus=el('p','','appearance-image-status');this.locationStatus.id='location-image-status';$('location-preview').append(this.locationStatus);
    for(const id of ['location-image-button','mobile-location-image-button']) $(id).addEventListener('click',()=>{if(this.ready.scenery)$('location-dialog').showModal();});
    this.clearImages();this.render();
    $('location-name').textContent='現在地は未取得';$('location-caption').textContent='現在地は未取得';$('avatar-name').textContent='画像は未取得';
    this.background=new RoomBackground({api,room,epoch,storageKey,host:$('appearance-detail'),changed:()=>this.placeImages(),refreshAppearance:()=>this.load({fresh:true}),scope:()=>this.scope,getDisplay:()=>this.state('room').loaded?this.values('room')?.page_background:null});
  }
  bindModels(modelSettings, modelExtras = null) {this.modelSettings=modelSettings;this.modelExtras=modelExtras;}
  selectCategory(category) {
    const models=category==='models';
    const modelExtras=category==='model-extras';
    const integrations=category==='integrations';
    for(const [id,active] of [['appearance-category',category==='appearance'],['model-settings-category',models],['model-extras-category',modelExtras],['conversation-voice-category',category==='voice'],['api-keys-category',category==='keys'],['memory-context-category',category==='memory'],['integrations-settings-category',integrations],['devices-category',category==='devices'],['system-settings-category',category==='system']]) {
      const button=$(id);
      button.classList.toggle('active',active);
      if(active) button.setAttribute('aria-current','page');
      else button.removeAttribute('aria-current');
    }
    $('appearance-detail').hidden=category!=='appearance';
    $('devices-detail').hidden=category!=='devices';
    this.devices?.setActive(category==='devices');
    $('system-settings-detail').hidden=category!=='system';
    if(category==='system')this.systemSettings?.open();
    $('memory-context-detail').hidden=category!=='memory';
    this.memoryContext?.setActive(category==='memory');
    $('conversation-voice-detail').hidden=category!=='voice';
    this.conversationVoice?.setActive(category==='voice');
    $('api-keys-detail').hidden=category!=='keys';
    if(category==='keys')this.openKeys?.();
    $('model-settings-detail').hidden=!models;
    $('model-extras-detail').hidden=!modelExtras;
    $('integrations-settings-detail').hidden=!integrations;
    this.view.classList.add('settings-detail-open');
    this.modelSettings?.setActive(models);
    this.modelExtras?.setActive(modelExtras);
    this.integrations?.setActive(integrations);
  }
  closeDetail() {
    this.view.classList.remove('settings-detail-open');
    this.devices?.setActive(false);
    this.memoryContext?.setActive(false);
    this.conversationVoice?.setActive(false);
    this.modelSettings?.setActive(false);
    this.modelExtras?.setActive(false);
    this.integrations?.setActive(false);
  }
  closePage() {this.devices?.setActive(false);this.modelSettings?.setActive(false);this.modelExtras?.setActive(false);this.integrations?.setActive(false);this.memoryContext?.setActive(false);this.conversationVoice?.setActive(false);}
  openPage() {
    if(!$('devices-detail').hidden) this.devices?.setActive(true);
    this.render();this.load();
    if(!$('system-settings-detail').hidden) this.systemSettings?.open();
    if(!$('memory-context-detail').hidden
      && (!matchMedia('(max-width:820px)').matches || this.view.classList.contains('settings-detail-open')))this.memoryContext?.setActive(true);
    if(!$('conversation-voice-detail').hidden
      && (!matchMedia('(max-width:820px)').matches || this.view.classList.contains('settings-detail-open')))this.conversationVoice?.setActive(true);
    if(!$('api-keys-detail').hidden
      && (!matchMedia('(max-width:820px)').matches || this.view.classList.contains('settings-detail-open'))) this.openKeys?.();
    if(!$('model-settings-detail').hidden
      && (!matchMedia('(max-width:820px)').matches || this.view.classList.contains('settings-detail-open'))) {
      this.modelSettings?.setActive(true);
    }
    if(!$('model-extras-detail').hidden
      && (!matchMedia('(max-width:820px)').matches || this.view.classList.contains('settings-detail-open'))) {
      this.modelExtras?.setActive(true);
    }
    if(!$('integrations-settings-detail').hidden
      && (!matchMedia('(max-width:820px)').matches || this.view.classList.contains('settings-detail-open'))) {
      this.integrations?.setActive(true);
    }
  }
  state(scope=this.scope) {
    const room=scope==='common'?'common':this.room(),key=`${this.epoch()}:${scope}:${room}`;
    if(!this.states.has(key)){const saved=this.read(`appearance:${scope}:${room}`,null);this.states.set(key,{scope,room,loaded:false,loading:false,saving:false,conflict:false,message:'',draft:validDraft(saved,scope)?saved:null,badDraft:saved&&!validDraft(saved,scope)?saved:null});}
    return this.states.get(key);
  }
  persist(s) {s.storageFailed=!this.write(`appearance:${s.scope}:${s.room}`,s.draft);if(s.storageFailed)s.message='調整を端末に保持できません。保存を保留します。';}
  reset() {this.devices?.reset();this.memoryContext?.reset();this.conversationVoice?.reset();this.modelSettings?.reset();this.modelExtras?.reset();this.integrations?.reset();this.background?.reset();this.states.clear();this.snapshot=null;this.loading=null;this.settingsSerial++;this.roomSerial++;this.activeRoom=null;this.clearImages();this.apply();this.imageStatus.textContent='画像は未取得です。';this.locationStatus.textContent='画像は未取得です。';$('location-name').textContent='現在地は未取得';$('location-caption').textContent='現在地は未取得';this.render();}
  roomChanged() {
    this.memoryContext?.roomChanged();
    this.conversationVoice?.roomChanged();
    this.modelSettings?.roomChanged();
    this.modelExtras?.roomChanged();
    this.integrations?.roomChanged();
    this.background?.roomChanged();this.snapshot=null;
    this.roomSerial++;this.activeRoom=this.room();this.clearImages();this.apply();
    $('location-name').textContent='現在地を確認中';$('location-caption').textContent='現在地を確認中';
    $('avatar-name').textContent=this.name()||'ルーム未選択';
    this.imageStatus.textContent=this.locationStatus.textContent='画像を読み込み中…';
    this.render();this.load();this.loadImages();
  }
  refresh() {this.load();this.loadImages();this.background?.load();}
  async load({fresh=false}={}) {
    const room=this.room(),epoch=this.epoch(),serial=this.roomSerial;if(!room)return;
    if(this.loading?.serial===serial && this.loading.epoch===epoch) {
      const promise=this.loading.promise;
      return fresh?promise.then(()=>this.roomSerial===serial?this.load():null):promise;
    }
    const local=this.state('room'),common=this.state('common');local.loading=common.loading=true;this.render();
    const operation={epoch,serial,promise:null,settingsSerial:this.settingsSerial};this.loading=operation;
    const valid=()=>this.loading===operation && epoch===this.epoch() && room===this.room();
    operation.promise=(async()=>{
      try {
        let value;
        try {value=await this.api.appearance(room);}
        catch(error) {
          // 初回の一時的な取得失敗だけ、同じ読取を1回やり直す。認証/4xxは保留。
          if(error.status && error.status<500)throw error;
          if(!valid())return;
          await new Promise(resolve=>setTimeout(resolve,350));
          if(!valid())return;
          value=await this.api.appearance(room);
        }
        if(!valid())return;
        if(!validSnapshot(value,room))throw Error('invalid appearance');
        if(operation.settingsSerial!==this.settingsSerial)return;
        this.snapshot=value;
        for(const s of [local,common]) {
          s.loaded=true;
          const revision=s.scope==='common'?value.common_revision:value.room_revision;
          s.conflict=!!s.draft && s.draft.base_revision!==revision;
          s.needsConflictRefresh=false;
          s.message=s.conflict?'別の画面で設定が更新されました。変更した項目を確認してください。':s.draft?'未保存の調整を保持しています。':'保存済みの設定を取得しました。';
        }
        this.apply();
      } catch {if(valid() && operation.settingsSerial===this.settingsSerial){local.message=common.message='設定を取得できませんでした。「最新の設定を確認」で再取得してください。未取得の初期値で保存せず、調整を保持します。';local.loaded=common.loaded=false;}}
      finally {
        if(valid()){local.loading=common.loading=false;this.loading=null;this.render();}
        else if(room!==this.room())local.loading=false;
      }
    })();return operation.promise;
  }
  values(scope=this.scope) {
    if(!this.snapshot)return null;
    const common={...this.snapshot.common,...(this.state('common').draft?.changes || {})};
    if(scope==='common')return common;
    const draft=this.state('room').draft,overrides=draft?.inherit_all?{}:{...this.snapshot.overrides,...(draft?.changes || {})};
    return {...common,...Object.fromEntries(Object.entries(overrides).filter(([,v])=>v!==null))};
  }
  setField(key,value,scope=this.scope) {
    const s=this.state(scope);if(!this.snapshot||!s.loaded||s.loading||s.saving||s.badDraft)return;
    if(!s.draft)s.draft={base_revision:this.snapshot[scope+'_revision'],changes:{},inherit_all:false};
    if(s.draft.inherit_all) {s.draft.inherit_all=false;s.draft.changes=Object.fromEntries(Object.keys(this.snapshot.overrides).map(key=>[key,null]));}
    s.draft.changes[key]=value;s.message='未保存の調整です。';this.persist(s);this.apply();this.updateStatus();
    // range/colorの連続操作中は入力DOMを作り直さず、値と由来だけを更新する。
    this.updateSources();
  }
  toggleTheme() {if(!this.snapshot||!this.state('room').loaded)return;this.scope='room';this.setField('theme',this.values('room').theme==='light'?'dark':'light','room');this.render();}
  updateSources() {
    if(!this.snapshot)return;const s=this.state(),draft=s.draft,values=this.values();
    for(const mode of ['light','dark']) {
      const color=$('appearance-'+mode+'_avatar_background');
      if(color)color.closest('.appearance-field').hidden=values.avatar_background_use_panel;
    }
    for(const node of this.view.querySelectorAll('[data-source-for]')) {
      const key=node.dataset.sourceFor;
      const override=this.scope==='room' && !draft?.inherit_all && (draft?.changes && key in draft.changes ? draft.changes[key]!==null : key in this.snapshot.overrides);
      node.textContent=this.scope==='common'?'共通設定':override?'ルーム個別':'共通から継承';
    }
    for(const output of this.view.querySelectorAll('[data-output-for]')) {
      const key=output.dataset.outputFor;
      output.textContent=values[key]+rangeUnit(key);
    }
  }
  updateStatus() {
    const s=this.state(),dirty=!!s.draft;
    const pending=[['room','このルーム'],['common','アプリ共通']]
      .filter(([scope])=>this.state(scope).draft).map(([,label])=>label);
    this.headerNotice.hidden=!pending.length;
    this.headerText.textContent=pending.length?`外観に未保存の調整があります（${pending.join('・')}）。`:'';
    $('appearance-status').textContent=s.badDraft?'端末の調整記録を確認できません。保留しているため、確認後に調整を取り消してください。':s.loading?'読み込み中…':s.message||'設定を読み込んでください。';
    $('appearance-save-status').textContent=s.saving?'保存中…':s.conflict?'更新競合・調整を保持':dirty?'未保存':'変更なし';
    $('appearance-save').disabled=!this.snapshot||!s.loaded||s.loading||s.saving||s.conflict||s.storageFailed||s.badDraft||!dirty;
    $('appearance-cancel').disabled=(!dirty&&!s.badDraft)||s.saving;
    $('appearance-reload').disabled=s.loading||s.saving;
    $('appearance-inherit-all').disabled=this.scope!=='room'||!this.snapshot||!s.loaded||s.loading||s.saving;
    $('theme-button').disabled=!this.snapshot||!this.state('room').loaded||this.state('room').loading||this.state('room').saving;
    this.renderConflict(s);
  }
  canRebase(s) {
    return Boolean(s.conflict && s.draft && this.snapshot && s.loaded && !s.loading && !s.saving && !s.needsConflictRefresh);
  }
  renderConflict(s) {
    const review=$('appearance-conflict-review'),list=$('appearance-conflict-values');
    review.hidden=!(s.conflict && s.draft);
    list.replaceChildren();
    if(review.hidden)return;
    const ready=this.canRebase(s);
    $('appearance-rebase').disabled=!ready;
    $('appearance-conflict-hint').textContent=ready
      ? '下に表示した項目だけ、この端末の値を使います。「保存する」で確定します。'
      : '「最新の設定を確認」を押すと、保存済みの値がここに表示されます。';
    if(!ready)return;
    const changes=s.draft.inherit_all
      ? Object.fromEntries(Object.keys(this.snapshot.overrides).map(key=>[key,null]))
      : s.draft.changes;
    const saved=s.scope==='common'?this.snapshot.common:this.snapshot.effective;
    for(const [key,value] of Object.entries(changes)) {
      const input=$('appearance-'+key);
      const label=input?.labels?.[0]?.textContent || key;
      const theme=key.startsWith('light_')?'ライト · ':key.startsWith('dark_')?'ダーク · ':'';
      const show=raw=>input?.type==='checkbox'?(raw?'オン':'オフ')
        :input?.type==='range'?raw+rangeUnit(key):input?.tagName==='SELECT'?Array.from(input.options).find(option=>option.value===raw)?.textContent ?? raw:raw;
      const next=value===null?`共通から継承（${show(this.snapshot.common[key])}）`:show(value);
      const row=el('li'), comparison=el('span');
      const swatch=color=>{
        const sample=el('span','','appearance-color-swatch');
        sample.setAttribute('aria-hidden','true');sample.style.backgroundColor=color;
        return sample;
      };
      comparison.append('保存済み ');
      if(input?.type==='color')comparison.append(swatch(saved[key]));
      comparison.append(`${show(saved[key])} → この端末 `);
      if(input?.type==='color')comparison.append(swatch(value??this.snapshot.common[key]));
      comparison.append(next);
      row.append(el('strong',theme+label),comparison);
      list.append(row);
    }
  }
  rebaseDraft() {
    const s=this.state();
    if(!this.canRebase(s))return;
    const draft={...s.draft,base_revision:this.snapshot[s.scope+'_revision']};
    if(!this.write(`appearance:${s.scope}:${s.room}`,draft)) {
      s.storageFailed=true;s.message='調整を端末に保持できません。保存を保留します。';this.updateStatus();return;
    }
    s.draft=draft;s.conflict=false;s.storageFailed=false;
    s.message='「保存する」を押すと、この端末で変更した項目が反映されます。';
    this.render();
    $('appearance-save').focus();
  }
  render() {
    const s=this.state(),values=this.values();$('appearance-room').textContent=this.scope==='common'?'アプリ共通（全ルーム）':this.name()||this.room()||'ルーム未選択';
    $('appearance-context').textContent=this.scope==='common'?'共通の既定値を調整します。ルーム個別の項目は維持されます。':'項目ごとに共通から継承します。調整した項目だけを個別に保存します。';
    for(const scope of ['common','room'])$('appearance-scope-'+scope).setAttribute('aria-pressed',String(this.scope===scope));
    const fields=$('appearance-fields');fields.replaceChildren();
    if(values) {
      const section=(key,title)=>{
        const group=el('details');group.className='appearance-section';group.dataset.appearanceSection=key;
        group.open=this.sectionOpen[key];
        const summary=el('summary');summary.append(el('span',title,'appearance-section-title'));
        group.append(summary);group.addEventListener('toggle',()=>{this.sectionOpen[key]=group.open;});fields.append(group);return group;
      };
      const add=(target,key,title,type,options=null)=>{
        const row=el('div','','appearance-field');const label=el('label',title);label.htmlFor='appearance-'+key;
        const input=el(type==='select'?'select':'input');input.id='appearance-'+key;input.dataset.appearanceField=key;
        if(type==='select')for(const [value,name]of options){const option=el('option',name);option.value=value;input.append(option);}
        else input.type=type;
        if(type==='range'){input.min=0;input.max=backgroundRanges[key]??100;input.step=1;}
        if(type==='checkbox')input.checked=values[key];else input.value=values[key];
        input.disabled=!s.loaded||s.loading||s.saving||s.badDraft;
        input.addEventListener(type==='color'||type==='range'?'input':'change',()=>this.setField(key,type==='checkbox'?input.checked:type==='range'?Number(input.value):input.value));
        const source=el('small','','appearance-source');source.dataset.sourceFor=key;
        row.append(label,input,source);
        if(type==='range'){const output=el('output');output.htmlFor=input.id;output.dataset.outputFor=key;row.append(output);}
        if(this.scope==='room') {
          const inherit=el('button','共通に戻す','text-button');inherit.type='button';inherit.dataset.inheritField=key;
          inherit.disabled=!s.loaded||s.loading||s.saving||s.badDraft;inherit.addEventListener('click',()=>{this.setField(key,null);this.render();});row.append(inherit);
        }
        target.append(row);
      };
      const colors=section('colors','配色・透明度');
      add(colors,'theme','表示モード','select',[['light','ライト'],['dark','ダーク']]);
      for(const mode of ['light','dark']) {
        const group=el('details');group.className='appearance-subsection';group.dataset.appearanceSection=mode;
        group.open=this.subsectionOpen[mode]??false;
        const summary=el('summary',mode==='light'?'ライトの配色':'ダークの配色');group.append(summary);
        group.addEventListener('toggle',()=>{this.subsectionOpen[mode]=group.open;});colors.append(group);
        for(const [key,label]of Object.entries(colorNames))add(group,`${mode}_${key}`,label,'color');
      }
      add(colors,'chat_transparency','チャット背景の透明度','range');add(colors,'sidebar_transparency','サイドバー背景の透明度','range');
      add(colors,'panel_transparency','パネル背景の透明度','range');
      add(colors,'user_transparency','自分の発言背景の透明度','range');
      add(colors,'persona_transparency','ペルソナ発言背景の透明度','range');
      colors.append(el('p','0%は不透明、100%は透明です。文字や画像の濃さは変えません。','setting-description'));
      const images=section('images','アバター・現在地画像');
      add(images,'scenery_mode','現在地画像の表示先','select',[['separate','別の画像枠'],['avatar','アバターの背景'],['none','表示しない']]);
      add(images,'avatar_background_use_panel','アバター欄にパネル色を使う','checkbox');
      add(images,'light_avatar_background','アバター欄の背景色（ライト）','color');
      add(images,'dark_avatar_background','アバター欄の背景色（ダーク）','color');
      add(images,'avatar_background_transparency','アバター欄の背景の透明度','range');
      images.append(el('p','現在地画像をアバターの背景にすると、縦横比を保ったまま枠全体を覆います。背景色と透明度は画像の背後に適用します。','setting-description'));
      const background=section('background','背景画像');
      add(background,'page_background','選んだ画像を全体背景にも表示','checkbox');
      add(background,'background_strength','全体背景の濃さ','range');
      add(background,'background_fit','全体背景の表示サイズ','select',[['contain','画像全体を表示'],['cover','画面いっぱい']]);
      add(background,'background_x','左右の位置（左から右）','range');
      add(background,'background_y','上下の位置（上から下）','range');
      add(background,'background_blur','ぼかし','range');
      background.append(el('p','位置は50%が中央です。画面いっぱいでは、はみ出す範囲を位置で調整できます。','setting-description'));
    }
    this.updateStatus();this.updateSources();this.background?.render();
  }
  async save() {
    const s=this.state(),room=this.room(),epoch=this.epoch();if($('appearance-save').disabled)return;
    const draft=structuredClone(s.draft);if(!this.write(`appearance:${s.scope}:${s.room}`,draft)){s.storageFailed=true;s.message='調整を端末に保持できません。保存を保留します。';this.updateStatus();return;}
    s.saving=true;this.render();
    try {
      const value=await this.api.saveAppearance(room,{scope:s.scope,...draft});
      if(epoch!==this.epoch())return;
      if(!validSnapshot(value,room))throw Error('invalid save response');
      this.settingsSerial++;
      // 送信時に固定した調整だけを完了にする。画像や会話は再実行しない。
      s.draft=null;s.conflict=false;s.message='保存しました。';this.persist(s);
      if(room===this.room()){this.snapshot=value;this.apply();this.background?.load({fresh:true});}
      else if(s.scope==='common')await this.load({fresh:true});
    } catch(error) {if(epoch===this.epoch()){s.conflict=error.status===409;s.needsConflictRefresh=s.conflict;s.message=s.conflict?'別の画面で更新されています。調整を保持し、最新の設定を確認してください。':'保存結果を確認できません。調整内容を保持しています。最新の設定を確認してください。';}}
    finally{s.saving=false;if(epoch===this.epoch()&&room===this.room())this.render();}
  }
  apply() {
    const values=this.values('room');
    if(!values) {
      for(const key of ['user-bubble','persona-bubble','user','persona','panel-surface','avatar-background','nav-active-bg','nav-active-ink','accent-button-bg','accent-button-ink','primary-btn-bg','primary-btn-ink','page-bg-fit','page-bg-position','page-bg-filter','page-bg-bleed'])document.body.style.removeProperty('--'+key);
      return;
    }
    const colors=Object.fromEntries(Object.keys(colorNames).map(key=>[key,values[values.theme+'_'+key]]));
    document.body.dataset.theme=values.theme;
    for(const [key,value]of Object.entries(colors))document.body.style.setProperty('--'+key,value);
    document.body.style.setProperty('--muted',blend(colors.ink,colors.bg,.67));document.body.style.setProperty('--line',blend(colors.ink,colors.bg,.16));
    document.body.style.setProperty('--olive-soft',blend(colors.olive,colors.bg,.13));
    document.body.style.setProperty('--nav-active-bg',colors.nav_active);
    document.body.style.setProperty('--nav-active-ink',contrastForeground(colors.nav_active));
    document.body.style.setProperty('--accent-button-bg',colors.accent_bg);
    document.body.style.setProperty('--accent-button-ink',contrastRatio(colors.olive,colors.accent_bg)>=4.5
      ? colors.olive : contrastForeground(colors.accent_bg));
    const defaultAccentBg=this.snapshot?.defaults?.[values.theme+'_accent_bg'];
    const customAccentBg=defaultAccentBg && colors.accent_bg!==defaultAccentBg;
    const primaryBg=customAccentBg ? colors.accent_bg : colors.olive;
    document.body.style.setProperty('--primary-btn-bg',primaryBg);
    document.body.style.setProperty('--primary-btn-ink',contrastForeground(primaryBg));
    document.body.style.setProperty('--chat-surface',rgba(colors.panel,1-values.chat_transparency/100));
    document.body.style.setProperty('--panel-surface',rgba(colors.panel,1-values.panel_transparency/100));
    const avatarColor=values.avatar_background_use_panel?colors.panel:values[values.theme+'_avatar_background'];
    document.body.style.setProperty('--avatar-background',rgba(avatarColor,1-values.avatar_background_transparency/100));
    document.body.style.setProperty('--sidebar-surface',rgba(colors.sidebar,1-values.sidebar_transparency/100));
    document.body.style.setProperty('--user-bubble',rgba(colors.user,1-values.user_transparency/100));
    document.body.style.setProperty('--persona-bubble',rgba(colors.persona,1-values.persona_transparency/100));
    $('theme-button').setAttribute('aria-label',values.theme==='light'?'ダーク表示に調整':'ライト表示に調整');
    document.body.style.setProperty('--page-bg-fit',values.background_fit);
    document.body.style.setProperty('--page-bg-position',`${values.background_x}% ${values.background_y}%`);
    document.body.style.setProperty('--page-bg-filter',values.background_blur?`blur(${values.background_blur}px)`:'none');
    document.body.style.setProperty('--page-bg-bleed',(values.background_fit==='cover'?3*values.background_blur:0)+'px');
    this.placeImages();
  }
  clearImages() {
    for(const kind of Object.keys(imageIds))this.clearImage(kind);
    this.avatarChanged();
    $('mobile-location-image-button').hidden=true;
    $('location-dialog').close();
  }
  clearImage(kind) {
    const previous=this.images[kind];delete this.images[kind];this.ready[kind]=false;
    for(const id of imageIds[kind]){$(id).removeAttribute('src');$(id).hidden=true;}
    if(previous)URL.revokeObjectURL(previous.url);
  }
  locationChanged(location) {
    // 移動前に読み始めた画像を無効にし、移動先の画像を取り直す。
    this.clearImage('scenery');
    $('location-dialog').close();
    $('location-name').textContent=location || '現在地は未設定';
    $('location-caption').textContent=location ? `現在地：${location}` : '現在地は未設定';
    this.placeImages();
    this.loadImages({fresh:true});
  }
  loadImages({fresh=false}={}) {
    const room=this.room(),epoch=this.epoch();if(!room)return;
    const serial=this.roomSerial;
    if(!fresh && this.imageFlight?.serial===serial)return this.imageFlight.promise;
    const operation={serial,promise:null};this.imageFlight=operation;
    const valid=()=>epoch===this.epoch() && room===this.room() && serial===this.roomSerial && this.imageFlight===operation;
    operation.promise=(async()=>{try {
      const value=await this.api.appearanceImages(room);if(!valid())return;
      if(value.room_id!==room)throw Error('image room mismatch');
      $('location-name').textContent=value.location||'現在地は未設定';$('location-caption').textContent=value.location?`現在地：${value.location}`:'現在地は未設定';
      await Promise.all(['avatar','scenery'].map(async kind=>{
        const label=kind==='avatar'?'アバター':'現在地',status=kind==='avatar'?this.imageStatus:this.locationStatus,info=value[kind];
        if(info?.status!=='ready'){
          if(['missing','unsupported'].includes(info?.status))this.clearImage(kind);
          status.textContent=info?.status==='missing'?`${label}画像は未保存です。`:info?.status==='unsupported'?`${label}は今回の静止画表示の対象外です。`:`${label}画像の更新を確認できません。`;return;
        }
        try {
          const previous=this.images[kind];
          if(!previous || !isHash(info.sha256) || previous.sha256!==info.sha256) {
            const blob=await this.api.appearanceImage(room,kind);if(!valid())return;
            if(isHash(info.sha256)) {
              const hash=await sha256Hex(await blob.arrayBuffer());
              if(!valid())return;
              if(hash!==info.sha256)throw Error('image version changed');
            }
            const url=URL.createObjectURL(blob);
            const image=new Image();
            try {
              image.src=url;await image.decode();
              if(!valid()){URL.revokeObjectURL(url);return;}
            } catch(error) {URL.revokeObjectURL(url);throw error;}
            this.images[kind]={url,sha256:info.sha256,decoded:kind==='avatar'?image:null};this.ready[kind]=true;
            for(const id of imageIds[kind]){$(id).src=url;$(id).alt=label+'画像';}
            if(previous)URL.revokeObjectURL(previous.url);
          }
          status.textContent=(kind==='avatar'?(info.alpha?'透過画像を元のまま表示':'不透明画像を元のまま表示'):'保存済みの現在地画像')+(info.message?' '+info.message:'');this.placeImages();
        } catch {if(valid())status.textContent=`${label}画像の更新を確認できません。`;}
      }));
    } catch {if(valid()){this.imageStatus.textContent='既存画像の状態を取得できません。';this.locationStatus.textContent='現在地画像を取得できません。';}}
    finally {
      if(valid())this.placeImages();
      if(this.imageFlight===operation)this.imageFlight=null;
    }})();return operation.promise;
  }
  placeImages() {
    const v=this.values('room');if(!v)return;
    const mobile=matchMedia('(max-width:820px)').matches;
    this.avatarChanged(this.ready.avatar?(this.images.avatar.sha256 || this.images.avatar.url):null);
    $('avatar-scenery').hidden=!this.ready.scenery||v.scenery_mode!=='avatar';
    const show=this.background?.display(v.page_background)??v.page_background;
    $('page-scenery').hidden=!this.ready.scenery||!show||this.background?.source()==='upload';$('page-scenery').style.opacity=String(v.background_strength/100);
    this.background?.apply(show,v.background_strength);
    $('location-image-button').hidden=!this.ready.scenery;$('location-image').hidden=!this.ready.scenery;
    $('location-large-image').hidden=!this.ready.scenery;$('mobile-location-image').hidden=!this.ready.scenery;
    $('mobile-location-image-button').hidden=!this.ready.scenery||v.scenery_mode!=='separate'||!mobile;
    document.querySelector('.avatar-scene').classList.toggle('scene-image',v.scenery_mode==='avatar');
  }
}
