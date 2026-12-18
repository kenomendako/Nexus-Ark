const labels = {
  api_history_limit:'モデルに送る履歴の長さ',
  auto_summary_enabled:'本日分を自動で要約する',
  auto_summary_threshold:'要約を開始する文字数',
  episode_memory_lookback_days:'エピソード記憶の参照期間',
  enable_auto_retrieval:'過去ログ・記憶を自動検索する',
  include_knowledge_in_auto_retrieval:'関連ナレッジも検索する',
  send_notepad:'共有メモ帳をモデルに渡す',
  send_core_memory:'コアメモリをモデルに渡す',
};
const keys=Object.keys(labels);
const choice=key=>`<label class="settings-field">${labels[key]} <select name="${key}"></select></label>`;
const toggle=key=>`<label><input type="checkbox" name="${key}"> ${labels[key]}</label>`;

export class MemoryContextView {
  constructor({api,host,room,epoch,back,name,openKnowledge=()=>{}}) {
    Object.assign(this,{api,host,room,epoch,name});
    host.innerHTML=`
      <button id="memory-context-back" class="text-button" type="button">← 設定の分類へ戻る</button>
      <header class="settings-detail-header"><div><p id="memory-context-room"></p><h2>記憶・知識</h2></div></header>
      <section class="settings-card" aria-label="現在の設定値"><h3>現在の設定値</h3>
        <ul id="memory-context-current"></ul></section>
      <form class="settings-editor">
        <fieldset class="room-write-fields"><legend>直近の会話</legend>
          ${choice('api_history_limit')}${toggle('auto_summary_enabled')}
          <div id="memory-summary-child" hidden>
            <label class="settings-field">${labels.auto_summary_threshold} <input type="number" name="auto_summary_threshold" required step="1"></label>
            <p>履歴が「本日分」のときに要約します。</p>
          </div>
        </fieldset>
        <fieldset class="room-write-fields"><legend>エピソード記憶</legend>
          ${choice('episode_memory_lookback_days')}
        </fieldset>
        <fieldset class="room-write-fields"><legend>記憶の想起</legend>
          ${toggle('enable_auto_retrieval')}
          <div id="memory-knowledge-child" hidden>${toggle('include_knowledge_in_auto_retrieval')}</div>
          <button id="memory-open-knowledge" type="button" class="text-button">知識ファイルを開く</button>
        </fieldset>
        <fieldset class="room-write-fields"><legend>会話に含める情報</legend>
          ${toggle('send_notepad')}${toggle('send_core_memory')}
        </fieldset>
        <div class="model-settings-actions">
          <button id="memory-context-reload" type="button" class="secondary-button">最新の設定を確認</button>
          <button id="memory-context-discard" type="button" class="text-button">変更を取り消す</button>
          <button id="memory-context-save" class="primary-button" type="submit" disabled>保存する</button>
        </div>
        <p id="memory-context-status" role="status"></p>
      </form>`;
    this.find=id=>host.querySelector(`#${id}`);
    this.form=host.querySelector('form');
    this.fields=Object.fromEntries(keys.map(key=>[key,this.form.elements.namedItem(key)]));
    this.find('memory-context-back').onclick=back;
    this.find('memory-open-knowledge').onclick=openKnowledge;
    this.find('memory-context-reload').onclick=()=>this.load();
    this.find('memory-context-discard').onclick=()=>{
      const state=this.state();
      if(!state?.snapshot || state.busy)return;
      state.changes={};state.message='';state.conflict=false;this.render();
    };
    this.form.oninput=event=>this.change(event.target);
    this.form.onsubmit=event=>{event.preventDefault();void this.save();};
    this.reset();
  }

  reset() {this.active=false;this.states=new Map();this.render();}
  setActive(active) {
    if(this.active===active)return;
    this.active=active;
    if(active)void this.load();
  }
  roomChanged() {if(this.active)void this.load();}
  state(room=this.room()) {
    if(!room)return null;
    if(!this.states.has(room))this.states.set(room,{changes:{},snapshot:null,busy:false,conflict:false,message:''});
    return this.states.get(room);
  }
  current(room,epoch) {return room===this.room() && epoch===this.epoch();}
  async load() {
    const room=this.room(), epoch=this.epoch(), state=this.state(room);
    if(!state || state.busy) {this.render();return;}
    state.busy=true;state.message='設定を取得中…';this.render();
    try {
      const snapshot=await this.api.memoryContext(room);
      const old=state.snapshot;
      if(old && old.revision!==snapshot.revision) {
        state.conflict=Object.keys(state.changes).some(key=>old.values[key]!==snapshot.values[key]);
      }
      state.snapshot=snapshot;
      state.message=state.conflict?'この端末で調整した項目が別の画面で変更されました。変更を取り消してから調整してください。':'';
    } catch {
      state.message='設定を取得できませんでした。';
    } finally {
      state.busy=false;
      if(this.current(room,epoch))this.render();
    }
  }

  change(input) {
    const state=this.state(), key=input.name;
    if(!state?.snapshot || !this.fields[key])return;
    const value=input.type==='checkbox'?input.checked:input.type==='number'?input.valueAsNumber:input.value;
    if(value===state.snapshot.values[key] || Number.isNaN(value))delete state.changes[key];
    else state.changes[key]=value;
    this.updateControls(state);
  }

  updateControls(state) {
    const values={...state?.snapshot?.values,...state?.changes};
    this.find('memory-summary-child').hidden=values.auto_summary_enabled!==true;
    this.find('memory-knowledge-child').hidden=values.enable_auto_retrieval!==true;
    this.fields.auto_summary_threshold.disabled=values.auto_summary_enabled!==true;
    this.fields.include_knowledge_in_auto_retrieval.disabled=values.enable_auto_retrieval!==true;
    this.find('memory-context-save').disabled=!state?.snapshot || state.busy || state.conflict || !Object.keys(state.changes).length;
    this.find('memory-context-status').textContent=state?.message || (Object.keys(state?.changes||{}).length?'未保存の変更があります。':'');
  }

  render() {
    const state=this.state(), snapshot=state?.snapshot;
    this.find('memory-context-room').textContent=snapshot?.room_name || (state?this.name():'ルーム未選択');
    for(const fieldset of this.form.querySelectorAll('fieldset'))fieldset.disabled=!snapshot || state.busy;
    this.find('memory-context-reload').disabled=!state || state.busy;
    this.find('memory-context-discard').disabled=!snapshot || state.busy;
    const items=[];
    for(const key of keys) {
      const input=this.fields[key], saved=snapshot?.values[key];
      const value=state?.changes[key]??saved;
      const choices=snapshot?.choices[key];
      if(choices) {
        input.replaceChildren(...Object.entries(choices).map(([id,label])=>new Option(label,id)));
        if(value!=null && !Object.hasOwn(choices,value))input.add(new Option(value,value));
      }
      if(input.type==='checkbox')input.checked=value===true;
      else input.value=value??'';
      if(!snapshot)continue;
      if(key==='auto_summary_threshold' && !snapshot.values.auto_summary_enabled)continue;
      if(key==='include_knowledge_in_auto_retrieval' && !snapshot.values.enable_auto_retrieval)continue;
      const item=document.createElement('li');
      const shown=choices?.[saved]??(typeof saved==='boolean'?(saved?'オン':'オフ'):saved);
      item.textContent=`${labels[key]}　${shown}`;
      items.push(item);
    }
    this.fields.auto_summary_threshold.min=snapshot?.summary_min??'';
    this.fields.auto_summary_threshold.max=snapshot?.summary_max??'';
    this.find('memory-context-current').replaceChildren(...items);
    this.updateControls(state);
  }

  async save() {
    const room=this.room(),epoch=this.epoch(),state=this.state(room);
    if(!state?.snapshot || this.find('memory-context-save').disabled)return;
    state.busy=true;state.message='保存中…';this.render();
    try {
      state.snapshot=await this.api.memoryContext(room,{revision:state.snapshot.revision,changes:state.changes});
      state.changes={};state.message='保存しました。';
    } catch(error) {
      state.conflict=error.code==='memory_context_conflict';
      state.message=error.apiMessage || '設定を保存できませんでした。';
    } finally {
      state.busy=false;
      if(this.current(room,epoch))this.render();
    }
  }
}
