const scopeLabels={common:'アプリ共通',room:'このルーム',internal:'内部処理'};
const taskLabels={processing:'軽量タスク',summarization:'要約',translation:'思考ログ翻訳',decision:'判断モデル',embedding:'Embedding'};
const providerLabels={
  inherit:'アプリ共通を継承', google:'Google Gemini', vertex:'Vertex AI',
  openai:'OpenAI互換', openai_official:'OpenAI', anthropic:'Anthropic', openrouter:'OpenRouter', local:'ローカル', zhipu:'Zhipu AI',
};
const fieldLabels={provider:'プロバイダー',connection:'接続先',model:'モデル',rotation:'Gemini Developer APIのキーローテーション'};
const connectionLabel=(options,provider,value)=>options.connection_labels?.[provider]?.[value]||value;
const canSelectConnection=(scope,task,provider)=>task!=='embedding'
  &&(scope==='internal'?['openai','openai_official']:['google','vertex','openai']).includes(provider);
const providerLabel=value=>providerLabels[value]??value??'未設定';
const node=(tag,text)=>{const element=document.createElement(tag);if(text)element.textContent=text;return element;};
const revisionPattern=/^[a-f0-9]{64}$/;
const isMap=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
const isRoute=value=>isMap(value)&&typeof value.provider==='string'
  &&(value.model===null||typeof value.model==='string')
  &&(value.connection===null||typeof value.connection==='string');
const isSnapshot=(value,room)=>value?.room_id===room&&revisionPattern.test(value.revision)
  &&[value.room,value.common,value.effective,...Object.keys(taskLabels).map(task=>value.internal?.[task])].every(isRoute)
  &&Array.isArray(value.options?.providers)&&isMap(value.options?.connections)&&isMap(value.options?.models);
const isPatch=patch=>isMap(patch)&&Object.keys(patch).length>0&&Object.entries(patch).every(([field,value])=>
  Object.hasOwn(fieldLabels,field)&&(field==='connection'&&value===null||typeof value==='string'&&value.length<=256));
const isDraft=(draft,scope)=>revisionPattern.test(draft?.revision)&&(
  scope==='internal'?isMap(draft.changes)&&Object.keys(draft.changes).length>0
    &&Object.entries(draft.changes).every(([task,patch])=>Object.hasOwn(taskLabels,task)&&isPatch(patch))
    :isPatch(draft.changes)
);
const isModelName=value=>typeof value==='string'&&value.length>0&&value.length<=256;
const modelNames=values=>[...new Set((Array.isArray(values)?values:[]).filter(isModelName))];
const normalizedConnection=value=>value===null||value===undefined||value===''?null:value;
const catalogKey=(provider,connection)=>`${provider}\u0000${normalizedConnection(connection)??''}`;
const catalogEntry=(entry,revision)=>isMap(entry)&&typeof entry.provider==='string'
  &&(entry.connection===null||entry.connection===undefined||typeof entry.connection==='string')
  &&Array.isArray(entry.models)
  ?{provider:entry.provider,connection:normalizedConnection(entry.connection),models:modelNames(entry.models),revision}:null;

export class ModelSettingsView {
  constructor({api,host,room,epoch,read,write,back,name,manageKeys}) {
    Object.assign(this,{api,host,room,epoch,read,write,name});
    this.manageKeys=manageKeys;
    this.scope='common';this.active=false;this.states=new Map();
    host.innerHTML=`<button type="button" id="model-settings-back" class="text-button">← 設定の分類へ戻る</button>
      <header class="settings-detail-header"><div><p class="model-settings-room"></p><h2>モデル・プロバイダー</h2></div></header>
      <div class="settings-scope" role="group" aria-label="モデル設定の対象"></div>
      <p class="model-settings-notice" role="status"></p>
      <section class="settings-card model-settings-effective" aria-label="現在適用中の設定"></section>
      <form class="settings-editor model-settings-editor" aria-label="編集する設定">
        <div class="model-settings-fields"></div>
        <section class="model-settings-conflict" hidden>
          <h3>別の画面で設定が更新されました</h3>
          <ul class="model-settings-list"></ul>
          <p>この端末の変更を使う場合は、次に「保存する」で確定します。</p>
          <button type="button" class="secondary-button model-settings-keep">この端末の変更を使う</button>
        </section>
        <div class="model-settings-actions">
          <button type="button" class="secondary-button model-settings-reload">最新の設定を確認</button>
          <button type="button" class="text-button model-settings-discard">調整を取り消す</button>
          <button type="submit" class="primary-button model-settings-save">保存する</button>
        </div>
      </form>`;
    const find=selector=>host.querySelector(selector);
    this.roomLabel=find('.model-settings-room');this.tabs=find('.settings-scope');this.notice=find('.model-settings-notice');this.effective=find('.model-settings-effective');
    this.form=find('form');this.fields=find('.model-settings-fields');this.conflict=find('.model-settings-conflict');
    this.conflictList=find('.model-settings-list');this.keepButton=find('.model-settings-keep');
    this.reloadButton=find('.model-settings-reload');this.discardButton=find('.model-settings-discard');this.saveButton=find('.model-settings-save');
    find('#model-settings-back').addEventListener('click',back);
    for(const [scope,label] of Object.entries(scopeLabels)) {
      const button=node('button',label);button.type='button';button.dataset.scope=scope;
      button.addEventListener('click',()=>{this.scope=scope;this.render();});
      this.tabs.append(button);
    }
    this.form.addEventListener('submit',event=>{event.preventDefault();this.save();});
    this.reloadButton.addEventListener('click',()=>this.load());
    this.discardButton.addEventListener('click',()=>this.discard());
    this.keepButton.addEventListener('click',()=>this.keep());
    this.render();
  }
  key(room,scope) {return `model-settings:${room}:${scope}`;}
  state(room=this.room()) {
    if(!room)return null;
    if(!this.states.has(room)) {
      const drafts={};
      for(const scope of Object.keys(scopeLabels)) {
        const saved=this.read(this.key(room,scope),null);
        if(isDraft(saved,scope))drafts[scope]=saved;
      }
      this.states.set(room,{snapshot:null,drafts,storageBlocked:{},loading:false,saving:false,stale:false,message:'',
        conversationCatalogs:{common:[],room:[]},catalogLoading:{},catalogMessages:{}});
    }
    return this.states.get(room);
  }
  syncConversationCatalogs(s,value) {
    const refreshed=value.options?.refreshed_conversation_models;
    const previous=s.conversationCatalogs??{common:[],room:[]};
    s.conversationCatalogs={common:[],room:[]};
    for(const scope of ['common','room','internal','embedding']) {
      const incoming=Array.isArray(refreshed?.[scope])
        ?refreshed[scope].map(entry=>catalogEntry(entry,value.revision)).filter(Boolean):[];
      const seen=new Set(incoming.map(entry=>catalogKey(entry.provider,entry.connection)));
      const kept=(previous[scope]??[]).filter(entry=>entry.revision===value.revision
        &&!seen.has(catalogKey(entry.provider,entry.connection)));
      s.conversationCatalogs[scope]=[...incoming,...kept];
    }
  }
  current(room,epoch) {return this.room()===room&&this.epoch()===epoch;}
  setActive(active) {
    if(this.active===active)return;
    this.active=active;
    if(active)this.load();
  }
  reset() {this.states.clear();this.active=false;this.scope='common';this.render();}
  roomChanged() {if(this.active)this.load();}
  async load() {
    const room=this.room(),epoch=this.epoch(),s=this.state(room);
    if(!s||s.loading||s.saving) {this.render();return;}
    s.loading=true;s.message='';this.render();
    try {
      const value=await this.api.modelSettings(room);
      if(!isSnapshot(value,room))throw new Error('Invalid model settings');
      s.snapshot=value;s.stale=false;this.syncConversationCatalogs(s,value);
    } catch {
      s.stale=true;s.message='設定を取得できませんでした。もう一度、最新の設定を確認してください。';
    } finally {
      s.loading=false;
      if(this.current(room,epoch))this.render();
    }
  }
  locked(s) {return !s?.snapshot||s.loading||s.saving||s.stale;}
  draft(s,scope=this.scope) {return s?.drafts[scope];}
  conflicted(s) {const draft=this.draft(s);return Boolean(draft&&draft.revision!==s.snapshot?.revision);}
  putDraft(room,s,scope,draft) {
    if(draft)s.drafts[scope]=draft;
    else delete s.drafts[scope];
    s.storageBlocked[scope]=!this.write(this.key(room,scope),draft??null);
  }
  change(s,scope,task,field,value) {
    if(this.locked(s)||s!==this.state())return;
    const snapshot=s.snapshot,draft=this.draft(s,scope)??{revision:snapshot.revision,changes:{}};
    const original=task?snapshot.internal[task]:{...snapshot[scope],rotation:snapshot.rotation?.[scope]};
    const changes=structuredClone(draft.changes);
    let patch=task?changes[task]??{}:changes;
    if(field==='provider') {
      const switched=value===original.provider?{}:value==='inherit'||value==='local'&&task!=='embedding'
        ?{provider:value}:{provider:value,model:'',
          ...(scope==='room'&&canSelectConnection(scope,task,value)?{connection:null}:{})};
      if(!task&&Object.hasOwn(patch,'rotation'))switched.rotation=patch.rotation;
      patch=switched;
    } else if(value===(task==='decision'?original[field]??'':original[field])
        &&(!patch.provider||patch.provider===original.provider))delete patch[field];
    else patch[field]=value;
    if(!task && field==='connection' && (patch.provider??original.provider)==='openai'
        && Object.hasOwn(patch,'connection'))delete patch.model;
    if(task) {
      if(Object.keys(patch).length)changes[task]=patch;else delete changes[task];
    }
    const updated=task?changes:patch;
    this.putDraft(this.room(),s,scope,Object.keys(updated).length?{revision:draft.revision,changes:updated}:null);
    s.message='';
    if(field==='provider'||field==='connection')this.render();
    else this.updateStatus(s);
  }
  changeRoomMode(s, mode) {
    const draft=this.draft(s,'room');
    const rotation=draft?.changes.rotation;
    const changes={};
    if(rotation!==undefined)changes.rotation=rotation;
    const saved=s.snapshot.room;
    if(mode==='common'&&saved.provider!=='inherit')changes.provider='inherit';
    if(mode==='individual'&&saved.provider==='inherit') {
      const common=s.snapshot.common;
      changes.provider=common.provider;
      if(common.provider!=='local')changes.model=common.model??'';
    }
    this.putDraft(this.room(),s,'room',Object.keys(changes).length
      ?{revision:draft?.revision??s.snapshot.revision,changes}:null);
    s.message='';
    this.render();
  }
  discard() {
    const s=this.state();
    if(!s||s.saving)return;
    this.putDraft(this.room(),s,this.scope,null);s.message='';this.render();
  }
  keep() {
    const room=this.room(),s=this.state(room),draft=this.draft(s);
    if(this.locked(s)||!this.conflicted(s))return;
    this.putDraft(room,s,this.scope,{revision:s.snapshot.revision,changes:draft.changes});
    s.message='この端末の変更を保持しました。保存するには「保存する」を押してください。';
    this.render();
  }
  conversationRoute(s,scope=this.scope) {
    if(!s?.snapshot||!['common','room'].includes(scope))return null;
    const saved=s.snapshot[scope],draft=this.draft(s,scope),patch=draft?.changes??{};
    const switching=patch.provider&&patch.provider!==saved.provider;
    return {...(switching?{}:saved),...patch,
      ...(patch.connection!==undefined&&(patch.provider??saved.provider)==='openai'&&!Object.hasOwn(patch,'model')?{model:''}:{})};
  }
  conversationCatalog(s,scope,route) {
    if(!s?.snapshot||!route?.provider||route.provider==='inherit'||(route.provider==='local'&&scope!=='embedding'))return [];
    const connection=normalizedConnection(route.connection),key=catalogKey(route.provider,connection);
    const refreshed=(s.conversationCatalogs?.[scope]??[]).find(entry=>catalogKey(entry.provider,entry.connection)===key);
    if(refreshed)return refreshed.models;
    const options=s.snapshot.options??{};
    const saved=s.snapshot[scope];
    const savedRoomConnection=scope==='room'&&saved?.provider==='openai'
      ?normalizedConnection(saved.connection):null;
    if(scope==='embedding')return modelNames(options.embedding_models?.[route.provider]);
    if(scope==='room'&&route.provider==='openai'&&savedRoomConnection
        &&connection===savedRoomConnection&&Array.isArray(options.room_openai_models))
      return modelNames(options.room_openai_models);
    if(['openai','openai_official'].includes(route.provider)&&isMap(options.openai_profile_models)) {
      const profile=connection??options.active_openai_profile;
      return modelNames(options.openai_profile_models[profile]);
    }
    return modelNames(options.models?.[route.provider]);
  }
  canRefreshConversation(route) {
    return Boolean(route?.provider&&['google','openai','openai_official','anthropic'].includes(route.provider));
  }
  async refreshConversationModels(scope,route) {
    const room=this.room(),epoch=this.epoch(),s=this.state(room);
    if(!s||!s.snapshot||s.loading||s.saving||s.stale||!this.canRefreshConversation(route))return;
    const connection=normalizedConnection(route.connection),revision=s.snapshot.revision;
    const key=catalogKey(route.provider,connection),requestKey=`${scope}:${key}`;
    if(s.catalogLoading[requestKey])return;
    const flight={};
    s.catalogLoading[requestKey]=flight;delete s.catalogMessages[requestKey];this.render();
    const currentRequest=()=>this.current(room,epoch)&&this.state(room)===s
      &&s.snapshot?.revision===revision&&s.catalogLoading[requestKey]===flight;
    try {
      if(typeof this.api.refreshConversationModels!=='function')throw new Error('refresh_unavailable');
      const response=await this.api.refreshConversationModels(room,{scope,provider:route.provider,connection,revision});
      if(!currentRequest())return;
      const entry=catalogEntry({provider:route.provider,connection,models:response?.models},revision);
      if(!entry)throw new Error('invalid_catalog');
      const catalogs=s.conversationCatalogs[scope]??[];
      s.conversationCatalogs[scope]=[...catalogs.filter(item=>catalogKey(item.provider,item.connection)!==key),entry];
      s.catalogMessages[requestKey]=entry.models.length
        ?`モデル一覧を更新しました（${entry.models.length}件）。`
        :'利用できるモデルが見つかりませんでした。現在のモデルIDは保持しています。';
    } catch(error) {
      if(currentRequest())s.catalogMessages[requestKey]=error.apiMessage||'モデル一覧を更新できませんでした。選択中のモデルと調整は保持しています。';
    } finally {
      if(s.catalogLoading[requestKey]===flight)delete s.catalogLoading[requestKey];
      if(this.current(room,epoch)&&this.state(room)===s)this.render();
    }
  }
  validChanges(draft) {
    if(!draft)return false;
    const patches=this.scope==='internal'?Object.entries(draft.changes):[[null,draft.changes]];
    return patches.every(([task,patch])=>!Object.hasOwn(patch,'model')
      ||(task==='decision'&&patch.model==='')||patch.model.trim());
  }
  async save() {
    const room=this.room(),epoch=this.epoch(),s=this.state(room),scope=this.scope,draft=this.draft(s);
    if(this.locked(s)||s.storageBlocked[scope]||this.conflicted(s)||!this.validChanges(draft))return;
    s.saving=true;s.message='';this.render();
    try {
      const response=await this.api.modelSettings(room,{revision:draft.revision,scope,changes:draft.changes});
      if(!isSnapshot(response,room))throw new Error('Invalid model settings');
      s.snapshot=response;this.syncConversationCatalogs(s,response);
      if(this.epoch()===epoch)this.putDraft(room,s,scope,null);
      s.message='設定を保存しました。';
    } catch(error) {
      if(error.code==='model_settings_conflict') {
        s.stale=true;
        s.message='別の画面で設定が更新されました。最新の設定を確認すると、この端末の変更を見比べられます。';
      } else if(error.code==='presence_locked') {
        s.message='このルームがお出かけ中のため保存できません。帰宅後に保存してください。調整は保持しています。';
      } else if(error.code==='invalid_model_settings'&&error.apiMessage) {
        s.message=`${error.apiMessage} 調整は保持しています。`;
      } else {
        s.message=error.status===422?'プロバイダー、モデルID、接続先の組み合わせを確認してください。調整は保持しています。':
          '設定を保存できませんでした。この端末の調整を保持しています。';
      }
    } finally {
      s.saving=false;
      if(this.current(room,epoch))this.render();
    }
  }
  updateStatus(s) {
    const draft=this.draft(s), conflict=this.conflicted(s), storageBlocked=Boolean(draft&&s.storageBlocked[this.scope]);
    this.notice.textContent=!s?'ルームに接続してから設定を取得します。':
      s.loading?'設定を取得中…':s.saving?'設定を保存中…':storageBlocked?'調整を端末に保存できません。保存を保留します。':s.message||
      (conflict?'別の画面で設定が更新されました。': draft?'未保存の変更があります。':'');
    this.saveButton.disabled=this.locked(s)||storageBlocked||conflict||!this.validChanges(draft);
    this.reloadButton.disabled=!s||s.loading||s.saving;
    this.discardButton.disabled=!draft||s.saving;
    this.conflict.hidden=!s?.snapshot||!conflict||s.stale;
    this.keepButton.disabled=this.locked(s);
    this.conflictList.replaceChildren();
    if(!this.conflict.hidden)for(const [task,patch] of this.scope==='internal'?Object.entries(draft.changes):[[null,draft.changes]]) {
      const previous=task?s.snapshot.internal[task]:s.snapshot[this.scope];
      for(const [field,value] of Object.entries(patch)) {
        const display=choice=>field==='provider'?providerLabel(choice):choice||'指定なし';
        const label=task?`${taskLabels[task]} · `:'';
        this.conflictList.append(node('li',`${label}${fieldLabels[field]}　${display(previous[field])} → ${display(value)}`));
      }
    }
  }
  render() {
    const s=this.state();
    this.roomLabel.textContent=s?this.name():'ルーム未選択';
    for(const button of this.tabs.children)button.setAttribute('aria-pressed',String(button.dataset.scope===this.scope));
    this.fields.replaceChildren();this.effective.replaceChildren();
    this.form.hidden=!s;this.effective.hidden=!s?.snapshot;
    if(s?.snapshot) {
      const routes=this.scope==='internal'
        ?Object.keys(taskLabels).map(task=>[task,s.snapshot.internal_effective?.[task]??s.snapshot.internal[task]])
        :[[null,s.snapshot.effective]];
      if(this.scope==='internal') {
        const info=node('p','Embeddingを変更したら、旧本体の「記憶・ノート」→「記憶」→「記憶のメンテナンス（手動実行）」→「索引を初期化して再構築」を実行してください。');
        this.effective.append(info);
      }
      for(const [task,route] of routes) {
        const source=route.scope==='room'?'ルーム個別':'共通';
        this.effective.append(node('h3',task?taskLabels[task]:'このルームで適用中の会話モデル'),
          node('p',[`モデル ${route.model||'未設定'}`,providerLabel(route.provider),
            route.connection?`接続先 ${connectionLabel(s.snapshot.options,route.provider,route.connection)}`:null,task?null:`設定元：${source}`].filter(Boolean).join(' · ')));
      }
      if(this.scope!=='internal') {
        const rotation=s.snapshot.rotation;
        if(rotation?.effective) this.effective.append(node('p',
          `キーローテーション ${rotation.effective==='on'?'有効':'無効'} · ${scopeLabels[rotation.scope]}`));
      }
      for(const task of this.scope==='internal'?Object.keys(taskLabels):[null])this.renderRoute(s,task);
    }
    this.updateStatus(s);
  }
  renderRoute(s,task) {
    const {options}=s.snapshot,scope=this.scope,draft=this.draft(s);
    const saved=task?s.snapshot.internal[task]:s.snapshot[scope];
    const patch=task?draft?.changes[task]:draft?.changes;
    const switching=patch?.provider&&patch.provider!==saved.provider;
    const route=task?{...(switching?{}:saved),...patch}:this.conversationRoute(s,scope);
    const fieldset=node('fieldset');fieldset.disabled=this.locked(s);
    fieldset.className='model-settings-card';
    fieldset.append(node('legend',task?taskLabels[task]:scopeLabels[scope]));
    if(scope==='room') {
      const mode=node('select');
      mode.add(new Option('共通設定を使う','common'));
      mode.add(new Option('このルームの個別設定を使う','individual'));
      mode.value=route.provider==='inherit'?'common':'individual';
      this.addField(fieldset,'会話モデルの設定元',mode);
      mode.addEventListener('change',()=>this.changeRoomMode(s,mode.value));
    }
    const providers=(task==='embedding'?options.embedding_providers:task?options.internal_providers:options.providers)??[];
    if(task==='decision') {
      const model=node('select');
      model.add(new Option('使用しない',''));
      model.add(new Option('Gemini Decision 2','gemini-decision-2'));
      model.add(new Option('Gemini Decision 1','gemini-decision-1'));
      model.value=route.model??'';
      this.addField(fieldset,fieldLabels.model,model);
      fieldset.append(node('p','握手・頬撫でと記憶検索の高速判定に共通で使います。登録済みの共通キーでGoogle AI Studioへ、タッチ時は操作内容・ペルソナ設定の冒頭・直近の感情と会話最大2往復、対象のGeminiチャットでは発話と検索候補を送ります。追加料金が発生する場合があります。'));
      model.addEventListener('change',()=>this.change(s,scope,task,'model',model.value));
      this.fields.append(fieldset);
      return;
    }
    if(!task) {
      const rotation=node('select');
      if(scope==='room')rotation.add(new Option('共通に従う','inherit'));
      rotation.add(new Option('有効','on'));
      rotation.add(new Option('無効','off'));
      rotation.value=patch?.rotation??s.snapshot.rotation?.[scope];
      this.addField(fieldset,fieldLabels.rotation,rotation);
      rotation.addEventListener('change',()=>this.change(s,scope,task,'rotation',rotation.value));
      if(scope==='room'&&route.provider==='inherit')
        fieldset.append(node('p','会話モデルが共通を継承している間は、キーローテーションも共通設定を使います。'));
    }
    if(route.provider==='inherit') {this.fields.append(fieldset);return;}
    const providerChoices=[...new Set([...providers,route.provider])].filter(value=>value&&value!=='inherit');
    const provider=node('select');
    for(const value of providerChoices)provider.add(new Option(providerLabel(value),value));
    provider.value=route.provider;
    this.addField(fieldset,fieldLabels.provider,provider);
    provider.addEventListener('change',()=>this.change(s,scope,task,'provider',provider.value));
    if(canSelectConnection(scope,task,route.provider)) {
      const connection=node('select');
      const fallback=route.provider==='vertex'?'保存済みのVertex接続を使う':
        scope==='room'?'共通の接続先を使う':'現在の設定に従う';
      connection.add(new Option(fallback,''));
      if(scope==='common'&&route.provider==='google')connection.options[0].disabled=true;
      for(const value of new Set([...(options.connections[route.provider]??[]),route.connection]))
        if(value)connection.add(new Option(connectionLabel(options,route.provider,value),value));
      connection.value=route.connection??'';
      connection.addEventListener('change',()=>this.change(s,scope,task,'connection',connection.value||null));
      this.addField(fieldset,fieldLabels.connection,connection);
    }
    if(route.provider==='local'&&task!=='embedding') {
      fieldset.append(node('p','インストール済みのローカルモデルを使用します。'));
    } else if(route.provider!=='inherit') {
      const model=node('input');model.type='text';model.maxLength=240;
      model.autocomplete='off';model.spellcheck=false;model.value=route.model??'';
      const catalogScope=task==='embedding'?'embedding':scope;
      const catalogRoute={...route};
      if(scope==='internal'&&task!=='embedding'&&['openai','openai_official'].includes(route.provider))
        catalogRoute.connection=route.connection||options.active_openai_profile;
      const suggestions=this.conversationCatalog(s,catalogScope,catalogRoute);
      const refreshable=this.canRefreshConversation(route);
      if(refreshable||task==='embedding') {
        const modelChoices=modelNames(['openai','openai_official'].includes(route.provider)
          ?suggestions:[...suggestions,route.model]);
        const choices=node('select');choices.className='model-settings-conversation-model-list';
        choices.setAttribute('aria-label','モデル候補');choices.dataset.scope=scope;
        choices.dataset.provider=route.provider;choices.dataset.connection=normalizedConnection(route.connection)??'';
        choices.add(new Option('候補から選択',''));
        for(const value of modelChoices)choices.add(new Option(value,value));
        if(route.model&&modelChoices.includes(route.model))choices.value=route.model;
        choices.addEventListener('change',()=>{
          if(!choices.value)return;
          model.value=choices.value;this.change(s,scope,task,'model',choices.value);
        });
        this.addField(fieldset,'モデル候補',choices);
        model.addEventListener('input',()=>{choices.value=modelChoices.includes(model.value)?model.value:'';});
      }
      if(refreshable) {
        const refreshRow=node('div');refreshRow.className='model-settings-catalog-actions';
        const refresh=node('button','モデル一覧を更新');refresh.type='button';
        refresh.className='secondary-button model-settings-conversation-refresh';
        refresh.dataset.scope=scope;refresh.dataset.provider=route.provider;
        const refreshKey=`${catalogScope}:${catalogKey(route.provider,catalogRoute.connection)}`;
        refresh.disabled=Boolean(s.catalogLoading?.[refreshKey]);
        refresh.addEventListener('click',()=>this.refreshConversationModels(catalogScope,catalogRoute));
        const refreshStatus=node('span',refresh.disabled?'モデル一覧を取得中…':s.catalogMessages[refreshKey]??'');
        refreshStatus.className='model-settings-catalog-status';refreshStatus.setAttribute('aria-live','polite');
        refreshRow.append(refresh,refreshStatus);fieldset.append(refreshRow);
      }
      if(suggestions.length && !task && !refreshable) {
        const list=node('datalist');list.id=`models-${task??scope}`;model.setAttribute('list',list.id);
        for(const value of suggestions)list.append(new Option(value));
        fieldset.append(list);
      }
      model.addEventListener('input',()=>this.change(s,scope,task,'model',model.value));
      this.addField(fieldset,fieldLabels.model,model);
    }
    if (['google','openai','openai_official','anthropic'].includes(route.provider)) {
      const keys=node('button','APIキーを管理');
      keys.type='button';keys.className='text-button';
      keys.addEventListener('click',this.manageKeys);
      fieldset.append(keys);
    }
    this.fields.append(fieldset);
  }
  addField(host,label,control) {
    const row=node('label');
    row.className='settings-field';
    row.append(node('span',label),control);
    host.append(row);
  }
}
