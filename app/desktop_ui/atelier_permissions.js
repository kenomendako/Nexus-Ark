const categories = {read:'読み取り',write:'書き込み',outward:'外部発信'};
const actions = {grant:'許可',deny:'拒否',revoke:'取り消し'};

export class AtelierPermissions {
  constructor(root, api, current) {
    Object.assign(this,{root,api,current});
    root.innerHTML = `<summary>アプリの権限</summary>
      <p data-room></p><button type="button" class="secondary-button" data-update>権限一覧を更新</button>
      <p role="status"></p>
      <h4>許可待ち</h4><ul data-pending></ul>
      <h4>有効な許可</h4><ul data-active></ul>`;
    this.status = root.querySelector('[role=status]');
    this.refresh = root.querySelector('[data-update]');
    this.refresh.onclick = () => void this.load();
    root.addEventListener('toggle', () => {
      if (root.open && this.view && !this.view.loaded) void this.load();
    });
  }

  open(context,view,name) {
    this.close();
    this.view = {context,view};
    this.root.hidden = false;
    this.root.querySelector('[data-room]').textContent = '対象ルーム ' + name;
  }

  close() {
    this.view = null;
    this.root.open = false;
    this.root.hidden = true;
    this.refresh.disabled = false;
    this.status.textContent = '';
    this.root.querySelector('[data-pending]').replaceChildren();
    this.root.querySelector('[data-active]').replaceChildren();
  }

  async load(action=null,row=null,checked=false) {
    const state = this.view;
    if (!state || state.busy || !this.current(state.context,state.view)) return;
    state.busy = true;
    this.refresh.disabled = true;
    const lists = this.root.querySelectorAll('ul');
    for (const list of lists) list.inert = true;
    this.status.textContent = action ? '権限を更新中…' : '権限を読み込み中…';
    try {
      const route = this.api.roomPath(state.context.room,'desktop-atelier/permissions');
      const data = await this.api.get(route,action ? {method:'POST',body:JSON.stringify({
        action,app_id:row.app_id,scope:row.scope,
        write_confirmed:checked && row.category==='write',outward_confirmed:checked && row.category==='outward',
      })} : {});
      if (this.view !== state || !this.current(state.context,state.view) || data.room_id !== state.context.room) return;
      this.render('pending',data.pending);
      this.render('active',data.active);
      state.loaded = true;
      this.status.textContent = action ? actions[action] + 'しました。' : '';
    } catch (error) {
      if (this.view === state && this.current(state.context,state.view)) {
        this.status.textContent = error.apiMessage || '権限の状態を確認できませんでした。';
      }
    } finally {
      if (this.view === state) {
        state.busy = false;
        this.refresh.disabled = false;
        for (const list of lists) list.inert = false;
      }
    }
  }

  render(kind, rows) {
    const list = this.root.querySelector('[data-'+kind+']');
    list.replaceChildren();
    if (!rows.length) {
      const empty = document.createElement('li');
      empty.textContent = kind === 'pending' ? '許可待ちのリクエストはありません。' : '有効な許可はありません。';
      list.append(empty);
    }
    for (const row of rows) {
      const item = document.createElement('li');
      const title = document.createElement('strong');
      title.textContent = row.app_id + ' · ' + categories[row.category] + ' · ' + row.label;
      const scope = document.createElement('p');
      scope.textContent = row.scope;
      item.append(title,scope);
      if (row.reason || row.expires_at) {
        const detail = document.createElement('p');
        detail.textContent = row.reason || '有効期限 ' + new Date(row.expires_at).toLocaleString('ja-JP');
        item.append(detail);
      }
      const operations = document.createElement('div');
      operations.className = 'management-actions desktop-action-row';
      const controls = {};
      for (const action of kind==='pending' ? ['grant','deny'] : ['revoke']) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = action === 'grant' ? 'primary-button' : 'danger-button';
        button.textContent = actions[action];
        button.onclick = () => void this.load(action,row);
        controls[action] = button;
        operations.append(button);
      }
      if (kind === 'pending' && row.category !== 'read') {
        const warning = document.createElement('p');
        warning.textContent = row.warning;
        const label = document.createElement('label');
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        label.append(checkbox, ' ' + categories[row.category] + '権限を確認しました');
        controls.grant.disabled = true;
        checkbox.onchange = () => { controls.grant.disabled = !checkbox.checked; };
        controls.grant.onclick = () => void this.load('grant',row,checkbox.checked);
        item.append(warning,label);
      }
      item.append(operations);
      list.append(item);
    }
  }
}
