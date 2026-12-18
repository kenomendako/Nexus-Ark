const providers = {
  openai:'OpenAI公式',
  openrouter:'OpenRouter',
  custom:'カスタムOpenAI互換',
  anthropic:'Anthropic',
};

export class ProviderConnectionsView {
  constructor({api, epoch, connected, host}) {
    Object.assign(this,{api,epoch,connected});
    this.root = document.createElement('div');
    this.root.innerHTML = `
      <p id="provider-connections-status" role="status"></p>
      ${Object.entries(providers).map(([id,label])=>`
        <section class="settings-card" aria-label="${label}">
          <h3>${label}</h3>
          <ul class="gemini-key-list" data-provider="${id}"></ul>
          ${id==='custom'?'<button type="button" id="provider-connection-add" class="secondary-button" disabled>＋ 接続先を追加</button>':''}
        </section>`).join('')}
      <dialog id="provider-connection-dialog" class="room-control-dialog" aria-labelledby="provider-connection-title">
        <form method="dialog" class="dialog-heading">
          <h2 id="provider-connection-title"></h2>
          <button type="submit" class="text-button">閉じる</button>
        </form>
        <form id="provider-connection-form" autocomplete="off">
          <fieldset class="room-write-fields">
            <label id="provider-name-row">名前 <input id="provider-name" maxlength="120"></label>
            <label id="provider-url-row">Base URL <input id="provider-url" type="url" maxlength="2048" placeholder="http://127.0.0.1:1234/v1"></label>
            <label>APIキー <input id="provider-value" type="password" maxlength="4096" autocomplete="off" spellcheck="false"></label>
            <label id="provider-anonymous-row"><input id="provider-anonymous" type="checkbox"> キーを使わない</label>
          </fieldset>
          <p id="provider-connection-hint"></p>
          <p id="provider-connection-status" role="status"></p>
          <button type="submit" class="primary-button">保存する</button>
        </form>
      </dialog>`;
    host.append(this.root);
    this.find = id=>this.root.querySelector('#'+id);
    this.dialog=this.find('provider-connection-dialog');
    this.form=this.find('provider-connection-form');
    this.value=this.find('provider-value');
    this.add=this.find('provider-connection-add');
    this.add.onclick=()=>this.edit('custom');
    this.dialog.addEventListener('close',()=>{this.value.value='';});
    this.find('provider-anonymous').onchange=event=>{this.value.disabled=event.target.checked;};
    this.form.onsubmit=event=>{event.preventDefault();void this.save();};
  }

  reset() {
    this.request=null;
    this.saving=null;
    this.editing=null;
    this.value.value='';
    this.add.disabled=true;
    this.find('provider-connections-status').textContent='';
    for(const list of this.root.querySelectorAll('[data-provider]'))list.replaceChildren();
  }

  async load() {
    if(!this.connected() || this.saving)return;
    const epoch=this.epoch(), request={};
    this.request=request;
    const status=this.find('provider-connections-status');
    status.textContent='接続先を確認中…';
    try {
      const data=await this.api.providerConnections();
      if(epoch===this.epoch() && request===this.request)this.render(data);
    } catch {
      if(epoch===this.epoch() && request===this.request)status.textContent='接続先を取得できませんでした。設定を開き直してください。';
    }
  }

  render(data,message='') {
    this.add.disabled=false;
    this.find('provider-connections-status').textContent=message;
    for(const kind of Object.keys(providers)) {
      const list=this.root.querySelector(`[data-provider="${kind}"]`);
      const entries=kind==='custom'?data.custom:[data[kind]];
      list.replaceChildren(...entries.map(row=>{
        const item=document.createElement('li');
        const name=document.createElement('strong');
        name.textContent=row.name;
        const status=document.createElement('span');
        status.textContent=row.registered?'キー登録済み':'キー未登録';
        const url=document.createElement('div');
        url.textContent=row.url || 'URLの再入力が必要です';
        const edit=document.createElement('button');
        edit.type='button';edit.className='secondary-button';
        edit.textContent=kind==='custom'?'編集':row.registered?'キーを差し替え':'キーを登録';
        edit.onclick=()=>this.edit(kind,row);
        if(kind==='custom') {
          const actions=document.createElement('div');
          actions.className='room-control-actions';
          const del=document.createElement('button');
          del.type='button';del.className='danger-button';
          del.textContent='削除';
          del.onclick=()=>this.removeCustom(row);
          actions.append(edit,del);
          item.append(name,status,url,actions);
        } else {
          item.append(name,status,url,edit);
        }
        return item;
      }));
    }
  }

  async removeCustom(row) {
    if(this.saving || !row?.id)return;
    if(!confirm(`カスタム接続先「${row.name}」を削除しますか？`))return;
    const epoch=this.epoch(), request={};
    this.request=this.saving=request;
    const status=this.find('provider-connections-status');
    status.textContent='削除中…';
    try {
      const data=await this.api.deleteCustomProviderConnection(row.id);
      if(epoch===this.epoch() && request===this.request)this.render(data,'接続先を削除しました。');
    } catch(error) {
      if(epoch===this.epoch() && request===this.request)status.textContent=error.apiMessage || '接続先を削除できませんでした。';
    } finally {
      if(this.saving===request)this.saving=null;
    }
  }

  edit(kind,row=null) {
    if(this.saving)return;
    const custom=kind==='custom';
    this.editing={kind,row,epoch:this.epoch()};
    this.find('provider-connection-title').textContent=providers[kind];
    for(const field of ['name','url']) {
      this.find(`provider-${field}-row`).hidden=!custom;
      this.find(`provider-${field}`).required=custom;
      this.find(`provider-${field}`).value=row?.[field]??'';
    }
    const anonymous=this.find('provider-anonymous');
    this.find('provider-anonymous-row').hidden=!custom;
    anonymous.checked=false;
    this.value.disabled=false;
    this.value.required=!custom;
    this.value.value='';
    this.find('provider-connection-hint').textContent=custom
      ? 'キーを空欄にすると既存の値を保持します。キー不要の接続先へ変更する場合は「キーを使わない」を選べます。' : '';
    this.find('provider-connection-status').textContent='';
    this.form.querySelector('fieldset').disabled=false;
    this.form.querySelector('button').disabled=false;
    this.dialog.showModal();
  }

  async save() {
    const editing=this.editing;
    const fields=this.form.querySelector('fieldset');
    const submit=this.form.querySelector('button');
    if(!editing || this.saving || fields.disabled)return;
    const {kind,row,epoch}=editing;
    const value=this.value.value.trim();
    const payload={provider:kind,value};
    if(kind==='custom') {
      Object.assign(payload,{id:row?.id,name:this.find('provider-name').value.trim(),
        url:this.find('provider-url').value.trim(),
        value:this.find('provider-anonymous').checked?'':value || null});
    }
    const status=this.find('provider-connection-status');
    const request={};
    this.request=this.saving=request;
    fields.disabled=submit.disabled=true;
    status.textContent='保存中…';
    try {
      const data=await this.api.providerConnections(payload);
      if(epoch!==this.epoch() || request!==this.request)return;
      if(this.editing===editing && this.dialog.open)this.dialog.close();
      this.render(data,'接続設定を保存しました。');
    } catch(error) {
      if(epoch===this.epoch() && this.editing===editing)status.textContent=error.apiMessage || '接続設定を保存できませんでした。';
    } finally {
      if(this.saving===request)this.saving=null;
      if(epoch===this.epoch() && this.editing===editing)fields.disabled=submit.disabled=false;
    }
  }
}
