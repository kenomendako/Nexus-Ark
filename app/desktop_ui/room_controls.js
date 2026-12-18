import {randomUUID} from './crypto_compat.js';
const $ = id => document.getElementById(id);

export class RoomControls {
  constructor({api, context, locationChanged, showLocation, sceneryImageChanged}) {
    Object.assign(this, {api, context, locationChanged, showLocation, sceneryImageChanged});
    this.dialog = $('room-control-dialog');
    this.reset = $('room-control-reset');
    for(const prefix of ['location','room-control']) {
      $(prefix+'-choice').onchange=()=>this.buttons();
      $(prefix+'-refresh').onclick=()=>this.load(this.view);
      $(prefix+'-save').onclick=()=>this.apply();
    }
    this.close = this.dialog.querySelector('button[type="submit"]');
    this.dialog.addEventListener('cancel', event => {
      if (this.view?.saving) event.preventDefault();
    });
    $('location-name').onclick=()=>this.openLocationPanel();
    $('response-model-button').onclick=()=>this.open('model');
    this.reset.addEventListener('click', () => this.apply({inherit:true}));
    this.scenery = $('current-scenery');
    this.scenery.addEventListener('toggle', () => {
      if (this.scenery.open) this.loadScenery(this.view);
    });
    this.sceneryControls=$('scenery-image-controls');
    this.sceneryControls.addEventListener('toggle',()=>{
      if(this.sceneryControls.open && this.scenery.open) this.loadSceneryControls(this.view);
    });
    for(const kind of ['generate','prompt','register']) {
      $('scenery-image-'+kind).addEventListener('click',()=>this.submitSceneryImage(kind));
    }
    $('scenery-image-style').addEventListener('change',()=>{
      $('scenery-prompt-text').value='';
      $('scenery-prompt-result').hidden=true;
      $('scenery-image-action-status').textContent='';
    });
    $('scenery-image-file').addEventListener('change',event=>this.chooseCustomScenery(event.target));
    $('scenery-prompt-copy').addEventListener('click',async()=>{
      const view=this.view;
      try {
        await navigator.clipboard.writeText($('scenery-prompt-text').value);
        if(this.current(view))$('scenery-image-action-status').textContent='プロンプトをコピーしました。';
      } catch {
        if(this.current(view))$('scenery-prompt-text').select();
      }
    });
    this.temporary = $('temporary-location-controls');
    this.temporary.addEventListener('toggle', () => {
      const view = this.view;
      if (this.temporary.open && this.current(view) && !view.temporary) this.loadTemporary(view);
    });
    $('temporary-location-photo').addEventListener('change',event=>this.choosePhoto(event.target));
    $('temporary-location-photo-cancel').addEventListener('click',()=>{
      const view=this.view;
      this.clearPhoto(view);
      this.renderPhoto(view,view.temporary);
      this.temporaryButtons();
    });
    $('temporary-location-generate').addEventListener('click',()=>this.generateScenery());
    this.dialog.addEventListener('close',()=>{
      if (this.dialog.open || this.view?.kind!=='model') return;
      this.view=this.locationView;
      if(this.sameRoom(this.view)) {
        this.bindControls('location');
        this.buttons();
        if(!this.view.data) this.load(this.view);
      }
    });
    $('temporary-location-refresh').addEventListener('click', () => this.loadTemporary(this.view));
    $('temporary-location-apply').addEventListener('click', () => this.saveTemporary(true));
    $('temporary-location-disable').addEventListener('click', () => this.saveTemporary(false));
    $('temporary-location-name').addEventListener('input', () => this.temporaryButtons());
    $('temporary-location-scenery').addEventListener('input', () => this.temporaryButtons());
    $('current-scenery-regenerate').addEventListener('click', () => this.regenerateSceneryText());
    this.timeControls = $('scenery-time-controls');
    this.timeControls.addEventListener('toggle', () => {
      if (this.timeControls.open && this.scenery.open) this.loadTimeControls(this.view);
    });
    $('scenery-time-mode').addEventListener('change', () => this.syncTimeControlsUI());
    $('scenery-time-save').addEventListener('click', () => this.saveTimeControls());
    this.savedPanel = $('temporary-location-saved-body');
    this.savedToggle = $('temporary-location-saved-toggle');
    this.savedToggle.addEventListener('click', () => {
      const opening = this.savedPanel.hidden;
      this.savedPanel.hidden = !opening;
      this.savedToggle.setAttribute('aria-expanded', String(opening));
      this.savedToggle.textContent = opening ? '保存済みの一時現在地 ▾' : '保存済みの一時現在地 ▸';
      if (opening && this.temporary.open) this.loadSavedLocations(this.view);
    });
    $('temporary-location-saved-select').addEventListener('change', () => this.temporaryButtons());
    $('temporary-location-saved-load').addEventListener('click', () => this.loadSavedLocationEntry());
    $('temporary-location-saved-delete').addEventListener('click', () => this.deleteSavedLocationEntry());
    $('temporary-location-saved-save').addEventListener('click', () => this.saveCurrentToSavedLocations());
  }

  sameRoom(view) {
    const context = this.context();
    return Boolean(view && context && view.room === context.room && view.epoch === context.epoch);
  }

  current(view) {
    return this.view === view && this.sameRoom(view) &&
      (view.kind==='location' || this.dialog.open);
  }

  bindControls(prefix) {
    for(const name of ['choice','status','save','refresh','effective']) this[name]=$(prefix+'-'+name);
  }

  sync() {
    $('location-name').disabled=!this.context();
    if (this.dialog.open && !this.sameRoom(this.view)) this.dialog.close();
    if(this.locationView && !this.sameRoom(this.locationView)) {
      this.clearPhoto(this.locationView);
      this.clearSavedPhoto(this.locationView);
      this.clearSceneryImages(this.locationView);
      this.locationView=null;
      this.temporary.open=this.scenery.open=false;
      $('location-choice').replaceChildren();
      $('location-status').textContent=$('location-effective').textContent='';
      $('temporary-location-name').value=$('temporary-location-scenery').value='';
      if(!this.context()) $('visual-tab-avatar').click();
    }
    if(!this.locationView && this.context() && !$('location-panel').hidden) this.loadLocationPanel();
    $('visual-tab-location').disabled=!this.context();
    $('response-model-button').disabled=!this.context() || Boolean(this.locationView?.busy);
  }

  open(kind) {
    const context=this.context();
    if (!context || this.dialog.open || this.locationView?.busy) return;
    this.view={...context,kind};
    this.bindControls('room-control');
    this.dialog.showModal();
    this.load(this.view);
  }

  openLocationPanel({openTemporary=false}={}) {
    if (!this.context() || this.dialog.open) return;
    this.showLocation();
    this.loadLocationPanel();
    if(openTemporary) {
      this.temporary.open=true;
      this.temporary.querySelector('summary').focus();
      this.temporary.scrollIntoView({block:'start'});
    }
  }

  loadLocationPanel() {
    const context=this.context();
    if (!context || this.dialog.open) return;
    this.bindControls('location');
    if(this.sameRoom(this.locationView)) {
      this.view=this.locationView;
      return this.load(this.view);
    }
    this.locationView=this.view={...context,kind:'location',data:null,busy:false};
    $('location-panel').scrollTop=0;
    $('current-scenery-text').textContent=$('current-scenery-status').textContent='';
    this.scenery.open = false;
    this.sceneryControls.open=false;
    this.sceneryControls.querySelector('details').open=false;
    this.timeControls.open = false;
    $('scenery-time-status').textContent = '';
    this.savedPanel.hidden = true;
    this.savedToggle.setAttribute('aria-expanded', 'false');
    this.savedToggle.textContent = '保存済みの一時現在地 ▸';
    $('temporary-location-saved-status').textContent = '';
    $('temporary-location-saved-select').replaceChildren();
    $('scenery-image-file').value='';
    $('scenery-prompt-result').hidden=true;
    $('scenery-prompt-text').value='';
    $('scenery-image-action-status').textContent='';
    this.sceneryButtons();
    this.temporary.open=false;
    this.renderTemporary(this.view);
    this.load(this.view);
  }

  async loadScenery(view) {
    if (!this.current(view) || view.kind !== 'location' || !this.scenery.open) return;
    this.loadSceneryImage(view);
    if(this.sceneryControls.open)this.loadSceneryControls(view);
    const request = view.sceneryRequest = {};
    const status = $('current-scenery-status');
    const text = $('current-scenery-text');
    status.textContent = '読み込み中…';
    text.textContent = '';
    const current = () => this.current(view) && view.sceneryRequest === request;
    try {
      const data = await this.api.scenery(view.room);
      if (!current()) return;
      if (data.room_id !== view.room) throw new Error('room mismatch');
      const source = data.source === 'temporary' ? '一時的な現在地' : '仮想現在地';
      status.textContent = data.text ? [source, data.location_name].filter(Boolean).join(' · ')
        : '情景描写はありません。';
      text.textContent = data.text || '';
    } catch {
      if (current()) status.textContent = '情景描写を取得できませんでした。';
    }
  }

  clearSceneryImages(view) {
    for(const [field,id] of [['sceneryUrl','current-scenery-image'],['sceneryDraftUrl','scenery-image-custom-preview']]) {
      if(view?.[field])URL.revokeObjectURL(view[field]);
      if(view)delete view[field];
      $(id).removeAttribute('src');
      $(id).hidden=true;
    }
  }

  async loadSceneryImage(view) {
    const request=view.sceneryImageRequest={};
    const current=()=>this.current(view)&&view.sceneryImageRequest===request;
    const image=$('current-scenery-image'),status=$('scenery-image-status');
    status.textContent='情景画像を確認中…';
    try {
      const metadata=await this.api.appearanceImages(view.room);
      if(!current() || metadata.room_id!==view.room)return;
      if(metadata.scenery?.status==='missing') {
        if(view.sceneryUrl)URL.revokeObjectURL(view.sceneryUrl);
        delete view.sceneryUrl;delete view.sceneryHash;
        image.hidden=true;image.removeAttribute('src');
        status.textContent='表示中の情景画像はありません。';
        return;
      }
      if(metadata.scenery?.status!=='ready')throw Error('image unavailable');
      if(!view.sceneryUrl || metadata.scenery.sha256!==view.sceneryHash) {
        const blob=await this.api.appearanceImage(view.room,'scenery');
        if(!current())return;
        if(view.sceneryUrl)URL.revokeObjectURL(view.sceneryUrl);
        view.sceneryUrl=URL.createObjectURL(blob);
        view.sceneryHash=metadata.scenery.sha256;
        image.src=view.sceneryUrl;
        image.hidden=false;
      }
      status.textContent='';
    } catch {
      if(current())status.textContent='情景画像を取得できませんでした。';
    }
  }

  async loadSceneryControls(view) {
    if(!this.current(view)||view.kind!=='location')return;
    const request=view.sceneryControlsRequest={};
    const status=$('scenery-image-action-status');
    const previous=view.sceneryControls;
    view.sceneryControls=null;
    this.sceneryButtons();
    try {
      const data=await this.api.sceneryImageControls(view.room);
      if(!this.current(view)||view.sceneryControlsRequest!==request)return;
      if(data.room_id!==view.room)throw Error('room mismatch');
      view.sceneryControls=data;
      const fill=(id,choices,initial)=>{
        const select=$(id),selected=select.value;
        select.replaceChildren(...choices.map(({id,label})=>new Option(label,id)));
        select.value=previous?.location===data.location && choices.some(choice=>choice.id===selected)
          ? selected : initial;
        if(select.selectedIndex<0)select.selectedIndex=0;
      };
      fill('scenery-image-style',data.styles,'photo');
      fill('scenery-image-location',data.locations.map(id=>({id,label:id})),data.location);
      fill('scenery-image-season',data.seasons,data.season);
      fill('scenery-image-time',data.times,data.time_of_day);
      if(previous && previous.location!==data.location) {
        $('scenery-prompt-result').hidden=true;
        $('scenery-prompt-text').value='';
      }
      $('scenery-image-generate').title=data.generation_enabled?'':'画像生成は共通設定で無効です。';
      const season=data.seasons.find(option=>option.id===data.season)?.label;
      const time=data.times.find(option=>option.id===data.time_of_day)?.label;
      $('scenery-image-target').textContent=data.location ? [data.location,season,time].filter(Boolean).join(' · ') : '仮想現在地を選んでください。';
    } catch {
      if(this.current(view)&&view.sceneryControlsRequest===request)status.textContent='画像設定を取得できませんでした。情景描写を開き直してください。';
    } finally {
      if(this.current(view)&&view.sceneryControlsRequest===request)this.sceneryButtons();
    }
  }

  sceneryButtons() {
    const view=this.view,data=view?.sceneryControls;
    $('scenery-image-fields').disabled=Boolean(view?.busy||!data?.location);
    $('scenery-image-generate').disabled=!data?.generation_enabled;
    $('scenery-image-custom-fields').disabled=Boolean(view?.busy||!data?.locations.length);
    $('scenery-image-register').disabled=!view?.sceneryDraft;
  }

  chooseCustomScenery(input) {
    const view=this.view;
    if(!this.current(view))return;
    if(view.sceneryDraftUrl)URL.revokeObjectURL(view.sceneryDraftUrl);
    const image=$('scenery-image-custom-preview');
    image.removeAttribute('src');image.hidden=true;
    view.sceneryDraft=input.files[0]??null;
    if(view.sceneryDraft) {
      view.sceneryDraftUrl=URL.createObjectURL(view.sceneryDraft);
      image.src=view.sceneryDraftUrl;image.hidden=false;
    } else delete view.sceneryDraftUrl;
    this.sceneryButtons();
  }

  async submitSceneryImage(kind) {
    const view=this.view,data=view?.sceneryControls;
    if(!this.current(view)||!data||view.busy || $('scenery-image-'+kind).disabled)return;
    const status=$('scenery-image-action-status');
    view.busy=view.saving=true;
    this.buttons();
    status.textContent=kind==='register'?'登録中…':'生成中…';
    try {
      let result;
      if(kind==='register') {
        if(!view.sceneryDraft)return;
        const body=new FormData();
        for(const [key,id] of [['location','location'],['season','season'],['time_of_day','time']]) {
          body.set(key,$('scenery-image-'+id).value);
        }
        body.set('file',view.sceneryDraft);
        result=await this.api.registerSceneryImage(view.room,body);
      } else {
        result=await this.api.sceneryImageAction(view.room,kind,{location:data.location,style:$('scenery-image-style').value});
      }
      if(result.room_id!==view.room)throw Error('room mismatch');
      if(kind!=='prompt' && this.sameRoom(view))this.sceneryImageChanged();
      if(!this.current(view))return;
      if(kind==='prompt') {
        $('scenery-prompt-text').value=result.prompt;
        $('scenery-prompt-result').hidden=false;
        status.textContent='プロンプトを出力しました。';
      } else {
        if(kind==='register') {
          const input=$('scenery-image-file');
          input.value='';this.chooseCustomScenery(input);
        }
        status.textContent=kind==='register'?'情景画像を登録しました。':'情景画像を更新しました。';
        this.loadSceneryImage(view);
      }
    } catch(error) {
      if(this.current(view))status.textContent=error.apiMessage || (kind==='register'
        ? '登録結果を確認できませんでした。選んだ画像は残っています。'
        : '生成結果を確認できませんでした。表示中の画像はそのままです。');
    } finally {
      view.busy=view.saving=false;
      if(this.current(view))this.buttons();
    }
  }

  showModelSummary(data) {
    const summary=$('room-effective-model');
    summary.textContent=data?.effective_model_name || '';
    summary.hidden=!summary.textContent;
  }

  async loadModelSummary() {
    const context=this.context();
    const request=this.modelSummaryRequest={...context};
    this.showModelSummary();
    if(!context) return;
    try {
      const data=await this.api.responseSettings(context.room);
      if(this.modelSummaryRequest===request && this.sameRoom(context) && data.room_id===context.room) {
        this.showModelSummary(data);
      }
    } catch { /* 詳細操作から再取得できる。 */ }
  }

  buttons() {
    const {kind, data, busy} = this.view;
    const model = kind === 'model';
    const canChoose = Boolean(data && (!model || (data.supported && data.effective_key_name)));
    this.choice.disabled = busy || !canChoose || !this.choice.options.length;
    const previous = model ? data?.effective_model_name : data?.current_location;
    this.save.disabled = this.choice.disabled || !this.choice.value || this.choice.value === previous;
    this.reset.hidden = !(model && data?.supported && data.scope === 'room' && data.common_provider === 'google');
    this.reset.disabled = busy;
    this.refresh.disabled = busy;
    this.close.disabled = model && Boolean(this.view.saving);
    if(model) return;
    $('response-model-button').disabled=busy;
    this.temporaryButtons();
    this.sceneryButtons();
  }

  render(view, data, message) {
    if (data.room_id !== view.room) throw new Error('room mismatch');
    view.data = data;
    const effective = this.effective;
    if (view.kind === 'location') {
      effective.textContent = `仮想現在地：${data.current_location || '未設定'}`;
      const choices = new Map(data.locations.map(place => [
        place.id, place.area ? `${place.area} / ${place.name}` : place.name,
      ]));
      this.options(choices, data.current_location, '移動先を選択');
      this.status.textContent = message || (choices.size ? '' : '登録された移動先がありません。');
      return;
    }
    this.modelSummaryRequest=null;
    this.showModelSummary(data);
    const scope = data.scope === 'room' ? 'ルーム個別' : '共通設定を継承';
    const services = data.effective_provider === 'google' ? 'Gemini' : data.effective_provider;
    effective.textContent = `現在有効：${data.effective_model_name || 'モデル未設定'}（${services}・${scope}）`;
    this.options(new Map(data.models.map(name => [name, name])), data.effective_model_name, 'モデルを選択');
    if (!data.supported) {
      this.status.textContent = '現在の応答設定は、この画面でのGeminiモデル変更に対応していません。';
    } else if (!data.effective_key_name) {
      this.status.textContent = '有効なGeminiキーがありません。本体の設定を確認してください。';
    } else {
      this.status.textContent = message || (data.scope === 'common'
        ? '変更すると、現在のキーを使うルーム個別設定になります。'
        : '');
    }
  }

  options(choices, selected, placeholder) {
    this.choice.replaceChildren(new Option(placeholder, ''));
    this.choice.options[0].disabled = true;
    for (const [id, label] of choices) this.choice.add(new Option(label, id));
    this.choice.value = choices.has(selected) ? selected : '';
  }

  async load(view) {
    if (!this.current(view) || view.busy) return;
    view.busy = true;
    view.data = null;
    this.choice.replaceChildren();
    this.effective.textContent = '';
    this.status.textContent = '読み込み中…';
    this.buttons();
    try {
      const data = await (view.kind === 'location'
        ? this.api.locations(view.room) : this.api.responseSettings(view.room));
      if (this.current(view)) this.render(view, data);
    } catch {
      if (this.current(view)) this.status.textContent = '取得できませんでした。再取得してください。';
    } finally {
      view.busy = false;
      if (this.current(view)) {
        this.buttons();
        this.loadScenery(view);
        if (view.kind === 'location' && this.temporary.open && !('temporary' in view)) this.loadTemporary(view);
      }
    }
  }

  clearPhoto(view) {
    if (!view) return;
    if (view.photo?.url) URL.revokeObjectURL(view.photo.url);
    view.photo=null;
    view.savedSelectionImagePath = null;
    $('temporary-location-photo').value='';
  }

  choosePhoto(input) {
    const file=input.files[0], view=this.view;
    input.value='';
    if (!file || !this.current(view) || view.busy) return;
    if (!file.size || file.size>8*1024*1024 || !['image/png','image/jpeg','image/webp'].includes(file.type)) {
      $('temporary-location-status').textContent='8 MiB以下のPNG・JPEG・WebPを選んでください。';
      return;
    }
    this.clearPhoto(view);
    view.photo={file,url:URL.createObjectURL(file)};
    this.renderPhoto(view,view.temporary);
    this.temporaryButtons();
  }

  clearSavedPhoto(view) {
    if (view?.savedPhoto?.url) URL.revokeObjectURL(view.savedPhoto.url);
    if (view) view.savedPhoto=null;
  }

  renderPhoto(view,data) {
    const preview=$('temporary-location-preview');
    if (view.savedPhoto && view.savedPhoto.path!==data?.image_path) this.clearSavedPhoto(view);
    const url=view.photo?.url || view.savedPhoto?.url;
    if (!url) preview.removeAttribute('src');
    else if (preview.getAttribute('src')!==url) preview.src=url;
    preview.hidden=!url;
    if (view.photo || !data?.image_path || view.savedPhoto?.path===data.image_path) return;
    const path=data.image_path;
    view.savedPhoto={path};
    this.api.chatImage(view.room,path).then(blob=>{
      if (!this.current(view) || view.savedPhoto?.path!==path) return;
      const url=URL.createObjectURL(blob);
      view.savedPhoto.url=url;
      if (!view.photo) this.renderPhoto(view,data);
    }).catch(()=>{if(this.current(view)&&view.savedPhoto?.path===path)view.savedPhoto=null;});
  }

  async uploadPhoto(view) {
    if (!view.photo || view.photo.path) return;
    const result=await this.api.uploadChatImage(view.room,view.photo.file);
    if (!result.attachment_id) throw new Error('upload unconfirmed');
    if (this.current(view)) view.photo.path=result.attachment_id;
  }

  async generateScenery() {
    const view=this.view, status=$('temporary-location-status');
    if (!this.current(view) || $('temporary-location-generate').disabled) return;
    if (!view.photo.request && !window.confirm('選んだ写真を、本体で設定したAIへ送信します。情景描写を生成しますか？')) return;
    view.busy=view.saving=true;
    this.buttons();
    status.textContent='写真と生成結果を確認中…';
    try {
      await this.uploadPhoto(view);
      if (!this.current(view)) return;
      const request=view.photo.request ??= {image_path:view.photo.path,
        client_request_id:'desktop-location-'+randomUUID()};
      const result=await this.api.generateTemporaryLocation(view.room,request);
      if (!this.current(view)) return;
      if(result.room_id!==view.room || result.client_request_id!==request.client_request_id)throw new Error('generation mismatch');
      if(result.status==='in_progress') {status.textContent='生成中です。「生成結果を確認」で照合できます。';return;}
      if(result.status==='failed'){
        view.photo.request=null;
        status.textContent='生成に失敗しました。写真と入力は残っています。';return;
      }
      if(!['succeeded','replayed'].includes(result.status) || !result.scenery_text?.trim())throw new Error('generation unconfirmed');
      $('temporary-location-scenery').value=result.scenery_text;
      view.photo.sourceDescription=result.source_description;
      view.photo.request=null;
      status.textContent='生成しました。文章を確認・編集して適用できます。';
    } catch {
      if(this.current(view))status.textContent='写真の送信または生成結果を確認できませんでした。写真と入力は残っています。';
    } finally {
      view.busy=view.saving=false;
      if(this.current(view))this.buttons();
    }
  }

  temporaryButtons() {
    const {busy, temporary} = this.view;
    $('temporary-location-fields').disabled = busy || !temporary;
    $('temporary-location-refresh').disabled = busy;
    $('temporary-location-apply').disabled = busy || !temporary || !$('temporary-location-scenery').value.trim();
    $('temporary-location-disable').disabled = busy || !temporary?.active;
    $('temporary-location-generate').disabled=busy || !temporary || !this.view.photo;
    $('temporary-location-generate').textContent=this.view.photo?.request?'生成結果を確認':'AIで情景描写を生成';
    $('temporary-location-photo-cancel').hidden=!this.view.photo;
    const savedSelect = $('temporary-location-saved-select');
    const hasSaved = Boolean(savedSelect.value);
    $('temporary-location-saved-fields').disabled = busy || !temporary;
    $('temporary-location-saved-load').disabled = busy || !temporary || !hasSaved;
    $('temporary-location-saved-delete').disabled = busy || !temporary || !hasSaved;
    $('temporary-location-saved-save').disabled = busy || !temporary
      || !$('temporary-location-name').value.trim()
      || !$('temporary-location-scenery').value.trim();
  }

  renderTemporary(view) {
    const data = view.temporary;
    $('temporary-location-name').value = data?.location_name || '';
    $('temporary-location-scenery').value = data?.scenery_text || '';
    $('temporary-location-status').textContent = data ? (data.active ? '適用中' : '解除済み') : '';
    this.renderPhoto(view,data);
    this.temporaryButtons();
  }

  validateTemporary(view, data) {
    if (data.room_id !== view.room || typeof data.active !== 'boolean' || !/^[a-f0-9]{64}$/.test(data.revision)) {
      throw new Error('temporary location mismatch');
    }
  }

  async loadTemporary(view) {
    if (!this.current(view) || view.kind !== 'location' || view.busy) return;
    const previous = view.temporary;
    if ((previous || $('temporary-location-scenery').value || $('temporary-location-name').value)
        && ($('temporary-location-name').value !== (previous?.location_name || '')
          || $('temporary-location-scenery').value !== (previous?.scenery_text || ''))
        && !window.confirm('入力中の内容を破棄して、保存済みの状態を表示しますか？')) return;
    view.temporary = null;
    view.busy = true;
    $('temporary-location-status').textContent = '読み込み中…';
    this.buttons();
    try {
      const data = await this.api.temporaryLocation(view.room);
      if (!this.current(view)) return;
      this.validateTemporary(view, data);
      view.temporary = data;
      this.renderTemporary(view);
    } catch {
      if (this.current(view)) {
        view.temporary = null;
        $('temporary-location-status').textContent = '取得できませんでした。最新の状態を取得してください。';
      }
    } finally {
      view.busy = false;
      if (this.current(view)) this.buttons();
    }
  }

  async saveTemporary(active) {
    const view = this.view;
    const action = $(active ? 'temporary-location-apply' : 'temporary-location-disable');
    if (!this.current(view) || view.busy || action.disabled || !view.temporary) return;
    const previous = view.temporary;
    const payload = {active, base_revision: previous.revision};
    if (active) Object.assign(payload, {
      location_name: $('temporary-location-name').value,
      scenery_text: $('temporary-location-scenery').value,
    });
    view.busy = view.saving = true;
    $('temporary-location-status').textContent = '保存中…';
    this.buttons();
    try {
      if(active && view.photo){
        await this.uploadPhoto(view);
        if(!this.current(view))return;
        payload.image_path=view.photo.path;
        payload.source_description=view.photo.sourceDescription ?? '';
      } else if (active && view.savedSelectionImagePath) {
        payload.image_path = view.savedSelectionImagePath;
      }
      const data = await this.api.temporaryLocation(view.room, payload);
      this.validateTemporary(view, data);
      if (this.sameRoom(view)) this.locationChanged(data.active
        ? data.location_name || '一時的現在地' : view.data?.current_location);
      if (this.current(view)) {
        view.temporary = data;
        if(active) {
          this.clearPhoto(view);
          this.renderTemporary(view);
        }
        $('temporary-location-status').textContent = active ? '適用中' : '解除済み';
        this.loadScenery(view);
      }
    } catch (error) {
      if (this.current(view)) {
        if (error.code === 'temporary_location_conflict') view.temporary = null;
        $('temporary-location-status').textContent = error.code === 'temporary_location_conflict'
          ? '別の画面で更新されました。入力内容を保持しています。最新の状態を取得してください。'
          : '変更を確認できません。最新の状態を取得してください。';
      }
    } finally {
      view.busy = view.saving = false;
      if (this.current(view)) this.buttons();
    }
  }

  async apply({inherit=false}={}) {
    const view = this.view;
    if (!this.current(view) || view.busy || !view.data) return;
    if (inherit ? this.reset.hidden || this.reset.disabled : this.save.disabled) return;
    const {data, room, kind} = view;
    const choice = this.choice.value;
    view.busy = true;
    view.saving = true;
    this.status.textContent = '保存中…';
    this.buttons();
    try {
      if (kind === 'location') {
        const result = await this.api.moveLocation(room, choice);
        if (result.room_id !== room) throw new Error('room mismatch');
        if (this.sameRoom(view)) this.locationChanged(view.temporary?.active
          ? view.temporary.location_name || '一時的現在地' : result.current_location);
        if (this.current(view)) {
          this.render(view, {...data, current_location: result.current_location}, '移動しました。');
          this.loadScenery(view);
        }
      } else {
        const payload = {base_revision: data.revision};
        if (!inherit) Object.assign(payload, {
          key_name: data.effective_key_name,
          model_name: choice,
          enable_api_key_rotation: data.scope === 'room' ? data.room_rotation : null,
        });
        const saved = await this.api.responseSettings(room, inherit ? 'DELETE' : 'PUT', payload);
        if (this.current(view)) this.render(view, saved, '保存しました。次の応答から使用します。');
      }
    } catch (error) {
      if (this.current(view)) {
        view.data = null;
        this.status.textContent = error.status === 409
          ? '別の画面で設定が変わりました。再取得してから選び直してください。'
          : '変更結果を確認できません。再取得して現在の状態を確認してください。';
      }
    } finally {
      view.busy = false;
      view.saving = false;
      if (this.current(view)) this.buttons();
    }
  }

  async regenerateSceneryText() {
    const view = this.view;
    const status = $('current-scenery-status');
    const text = $('current-scenery-text');
    if (!this.current(view) || view.busy) return;
    view.busy = true;
    this.buttons();
    $('current-scenery-regenerate').disabled = true;
    status.textContent = '情景テキストを再生成中…';
    try {
      const data = await this.api.regenerateScenery(view.room);
      if (!this.current(view) || data.room_id !== view.room) return;
      const source = data.source === 'temporary' ? '一時的な現在地' : '仮想現在地';
      status.textContent = data.text ? [source, data.location_name].filter(Boolean).join(' · ') : '情景描写はありません。';
      text.textContent = data.text || '';
    } catch (error) {
      if (this.current(view)) status.textContent = error.apiMessage || '情景テキストを再生成できませんでした。';
    } finally {
      view.busy = false;
      $('current-scenery-regenerate').disabled = false;
      if (this.current(view)) this.buttons();
    }
  }

  syncTimeControlsUI() {
    const mode = $('scenery-time-mode').value;
    $('scenery-time-fixed-row').hidden = mode !== 'fixed';
  }

  async loadTimeControls(view) {
    if (!this.current(view) || view.kind !== 'location') return;
    const status = $('scenery-time-status');
    const fields = $('scenery-time-fields');
    fields.disabled = true;
    status.textContent = '時間設定を読み込み中…';
    try {
      const data = await this.api.sceneryTimeControls(view.room);
      if (!this.current(view) || data.room_id !== view.room) return;
      view.timeControls = data;
      const fill = (id, items, selected) => {
        const select = $(id);
        select.replaceChildren(...(items || []).map(({id: val, label}) => new Option(label, val)));
        if (selected) select.value = selected;
        if (select.selectedIndex < 0 && select.options.length) select.selectedIndex = 0;
      };
      fill('scenery-time-season', data.seasons, data.fixed_season);
      fill('scenery-time-period', data.times, data.fixed_time_of_day);
      $('scenery-time-mode').value = data.mode === 'fixed' ? 'fixed' : 'realtime';
      this.syncTimeControlsUI();
      const sLabel = data.seasons.find(item => item.id === data.effective_season)?.label || data.effective_season;
      const tLabel = data.times.find(item => item.id === data.effective_time_of_day)?.label || data.effective_time_of_day;
      status.textContent = `現在適用中：${sLabel} · ${tLabel}`;
      fields.disabled = false;
    } catch (error) {
      if (this.current(view)) status.textContent = error.apiMessage || '時間設定を取得できませんでした。';
    }
  }

  async saveTimeControls() {
    const view = this.view;
    if (!this.current(view) || view.busy || !view.timeControls) return;
    const status = $('scenery-time-status');
    const fields = $('scenery-time-fields');
    view.busy = view.saving = true;
    fields.disabled = true;
    this.buttons();
    status.textContent = '時間設定を保存中…';
    try {
      const payload = {
        base_revision: view.timeControls.revision,
        mode: $('scenery-time-mode').value,
        fixed_season: $('scenery-time-season').value,
        fixed_time_of_day: $('scenery-time-period').value,
      };
      const data = await this.api.sceneryTimeControls(view.room, payload);
      if (!this.current(view) || data.room_id !== view.room) return;
      view.timeControls = data;
      const sLabel = data.seasons.find(item => item.id === data.effective_season)?.label || data.effective_season;
      const tLabel = data.times.find(item => item.id === data.effective_time_of_day)?.label || data.effective_time_of_day;
      status.textContent = `保存しました（適用中：${sLabel} · ${tLabel}）`;
      this.loadSceneryImage(view);
      if (this.sceneryControls.open) this.loadSceneryControls(view);
    } catch (error) {
      if (this.current(view)) status.textContent = error.apiMessage || '時間設定を保存できませんでした。';
    } finally {
      view.busy = view.saving = false;
      fields.disabled = false;
      if (this.current(view)) this.buttons();
    }
  }

  async loadSavedLocations(view) {
    if (!this.current(view) || view.kind !== 'location') return;
    const status = $('temporary-location-saved-status');
    const select = $('temporary-location-saved-select');
    status.textContent = '保存済み一覧を読み込み中…';
    try {
      const data = await this.api.savedTemporaryLocations(view.room);
      if (!this.current(view) || data.room_id !== view.room) return;
      const prev = select.value;
      const rows = data.locations || [];
      select.replaceChildren(...rows.map(item => new Option(item.has_image ? `${item.name}（写真あり）` : item.name, item.name)));
      if (prev && rows.some(item => item.name === prev)) select.value = prev;
      status.textContent = rows.length ? `${rows.length}件の保存済み地点があります。` : '保存済みの一時現在地はありません。';
      this.temporaryButtons();
    } catch (error) {
      if (this.current(view)) status.textContent = error.apiMessage || '保存済み一覧を取得できませんでした。';
    }
  }

  async loadSavedLocationEntry() {
    const view = this.view;
    const name = $('temporary-location-saved-select').value;
    if (!this.current(view) || view.busy || !name) return;
    const status = $('temporary-location-saved-status');
    view.busy = true;
    this.buttons();
    status.textContent = '保存済み地点を読み込み中…';
    try {
      const entry = await this.api.savedTemporaryLocationEntry(view.room, name);
      if (!this.current(view) || entry.room_id !== view.room) return;
      this.clearPhoto(view);
      $('temporary-location-name').value = entry.location_name || name;
      $('temporary-location-scenery').value = entry.scenery_text || '';
      if (entry.has_image && entry.image_path) {
        view.savedSelectionImagePath = entry.image_path;
        this.renderPhoto(view, {image_path: entry.image_path});
      } else {
        view.savedSelectionImagePath = null;
        this.renderPhoto(view, null);
      }
      status.textContent = `「${name}」を入力欄へ読み込みました。「情景を適用」で現在地に反映できます。`;
    } catch (error) {
      if (this.current(view)) status.textContent = error.apiMessage || '保存済み地点を読み込めませんでした。';
    } finally {
      view.busy = false;
      if (this.current(view)) this.buttons();
    }
  }

  async saveCurrentToSavedLocations() {
    const view = this.view;
    const name = $('temporary-location-name').value.trim();
    const sceneryText = $('temporary-location-scenery').value;
    if (!this.current(view) || view.busy || !name || !sceneryText.trim()) return;
    const status = $('temporary-location-saved-status');
    view.busy = view.saving = true;
    this.buttons();
    status.textContent = '名前付き地点として保存中…';
    try {
      if (view.photo) {
        await this.uploadPhoto(view);
        if (!this.current(view)) return;
      }
      const payload = {
        name,
        scenery_text: sceneryText,
        source_description: view.photo?.sourceDescription ?? '',
        image_path: view.photo?.path ?? view.savedSelectionImagePath ?? undefined,
        overwrite: false,
      };
      try {
        await this.api.saveTemporaryLocation(view.room, payload);
      } catch (err) {
        if (err.code === 'saved_location_conflict' && window.confirm(`「${name}」は既に保存されています。上書き保存しますか？`)) {
          await this.api.saveTemporaryLocation(view.room, {...payload, overwrite: true});
        } else {
          throw err;
        }
      }
      if (!this.current(view)) return;
      await this.loadSavedLocations(view);
      $('temporary-location-saved-select').value = name;
      status.textContent = `「${name}」を保存しました。`;
    } catch (error) {
      if (this.current(view)) status.textContent = error.apiMessage || '名前付き地点を保存できませんでした。';
    } finally {
      view.busy = view.saving = false;
      if (this.current(view)) this.buttons();
    }
  }

  async deleteSavedLocationEntry() {
    const view = this.view;
    const name = $('temporary-location-saved-select').value;
    if (!this.current(view) || view.busy || !name) return;
    if (!window.confirm(`保存済みの一時現在地「${name}」を削除しますか？`)) return;
    const status = $('temporary-location-saved-status');
    view.busy = view.saving = true;
    this.buttons();
    status.textContent = '削除中…';
    try {
      await this.api.deleteTemporaryLocation(view.room, name);
      if (!this.current(view)) return;
      await this.loadSavedLocations(view);
      status.textContent = `「${name}」を削除しました。`;
    } catch (error) {
      if (this.current(view)) status.textContent = error.apiMessage || '保存済み地点を削除できませんでした。';
    } finally {
      view.busy = view.saving = false;
      if (this.current(view)) this.buttons();
    }
  }
}
