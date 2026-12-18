const $ = id => document.getElementById(id);

function button(label, action, className = 'text-button') {
  const control = document.createElement('button');
  control.type = 'button';
  control.className = className;
  control.textContent = label;
  control.addEventListener('click', action);
  return control;
}

export class GeminiKeysView {
  constructor({api, epoch, connected, back, openModels}) {
    Object.assign(this, {api, epoch, connected, openModels});
    this.host = $('api-keys-detail');
    this.host.innerHTML = `
      <button id="api-keys-back" type="button" class="text-button">← 設定の分類へ戻る</button>
      <header class="settings-detail-header"><h2>APIキー</h2></header>
      <section class="settings-card" aria-label="Gemini Developer API">
        <h3>Gemini Developer API</h3>
        <button id="gemini-key-add" type="button" class="secondary-button" disabled>＋ キーを追加</button>
        <ul id="gemini-key-list" class="gemini-key-list" aria-label="登録済みのキー"></ul>
        <p id="gemini-key-list-status" role="status"></p>
        <button id="gemini-key-refresh" class="secondary-button" type="button">登録状態を確認</button>
      </section>`;
    this.editor = $('gemini-key-dialog');
    this.deletion = $('gemini-key-delete-dialog');
    this.nameInput = $('gemini-key-name');
    this.valueInput = $('gemini-key-value');
    this.list = $('gemini-key-list');
    this.status = $('gemini-key-list-status');
    this.addButton = $('gemini-key-add');
    this.deleteButton = $('gemini-key-delete-confirm');
    $('api-keys-back').onclick = back;
    this.addButton.onclick = () => this.edit();
    $('gemini-key-refresh').onclick = () => this.load(true);
    this.editor.addEventListener('close', () => { this.valueInput.value = ''; });
    $('gemini-key-form').onsubmit = event => {
      event.preventDefault();
      const payload = {name:this.editName || this.nameInput.value.trim(),
        value:this.valueInput.value.trim(),replace:Boolean(this.editName)};
      void this.change(payload, 'PUT', this.editor);
    };
    this.reset();
  }

  reset() {
    this.readRequest = null;
    this.mutation = null;
    this.editName = '';
    this.valueInput.value = '';
    this.list.replaceChildren();
    this.addButton.disabled = true;
    this.status.textContent = '';
    $('gemini-key-first-setup').hidden = true;
  }

  async load(showStatus = false) {
    if (!this.connected()) {
      if (showStatus) this.status.textContent = '所有者Tokenで接続してください。';
      return;
    }
    if (this.mutation) return;
    const request = {epoch:this.epoch()};
    this.readRequest = request;
    if (showStatus) this.status.textContent = '確認中…';
    try {
      const result = await this.api.geminiKeys();
      if (this.readRequest !== request || this.epoch() !== request.epoch) return;
      this.render(result.keys);
    } catch {
      if (showStatus && this.readRequest === request && this.epoch() === request.epoch)
        this.status.textContent = 'キーの登録状態を確認できませんでした。';
    }
  }

  render(keys, message = '') {
    $('gemini-key-first-setup').hidden = keys.length !== 0;
    this.addButton.disabled = false;
    this.status.textContent = message || (keys.length ? '' : '登録済みのキーはありません。');
    this.list.replaceChildren(...keys.map(({name, registered, paid}) => {
      const row = document.createElement('li');
      const title = document.createElement('strong');
      title.textContent = name + (paid ? '（有料）' : '');
      const status = document.createElement('span');
      status.textContent = registered ? '登録済み' : '未登録';
      const actions = document.createElement('div');
      actions.className = 'room-control-actions';
      const paidButton = button(paid ? '有料指定を解除' : '有料として扱う',
        () => this.change({name, paid:!paid}, 'PATCH'), 'secondary-button');
      actions.append(button('差し替え', () => this.edit(name), 'secondary-button'), paidButton,
        button('削除', () => this.previewDelete(name), 'danger-button'));
      row.append(title, status, actions);
      return row;
    }));
  }

  edit(name = '') {
    if (this.mutation) return;
    this.editName = name;
    $('gemini-key-title').textContent = name ? 'Gemini APIキーを差し替え' : 'Gemini APIキーを追加';
    $('gemini-key-target').textContent = name;
    $('gemini-key-target').hidden = !name;
    $('gemini-key-name-row').hidden = Boolean(name);
    this.nameInput.disabled = Boolean(name);
    this.nameInput.value = '';
    this.valueInput.value = '';
    $('gemini-key-status').textContent = '';
    $('gemini-key-save').textContent = name ? '差し替える' : '登録する';
    $('gemini-key-fields').disabled = $('gemini-key-save').disabled = false;
    this.editor.showModal();
    (name ? this.valueInput : this.nameInput).focus();
  }

  async previewDelete(name) {
    if (this.mutation) return;
    const epoch = this.epoch();
    const request = {};
    this.deleteRequest = request;
    const status = $('gemini-key-delete-status');
    const list = $('gemini-key-delete-usage');
    $('gemini-key-delete-target').textContent = `「${name}」を削除しますか？`;
    list.replaceChildren();
    status.textContent = '接続先を確認中…';
    this.deleteButton.disabled = true;
    this.deletion.showModal();
    try {
      const preview = await this.api.geminiKeyDeletion(name);
      if (epoch !== this.epoch() || this.deleteRequest !== request || !this.deletion.open) return;
      status.textContent = preview.last ? '最後のキーです。削除後はGemini Developer APIを使うには再登録が必要です。'
        : preview.usage.length ? '次の設定から参照されています。必要に応じて接続先を変更してください。' : '';
      list.replaceChildren(...preview.usage.map(usage => {
        const item = document.createElement('li');
        item.append(button(usage.label+'を開く', () => {
          this.deletion.close();
          this.openModels(usage);
        }));
        return item;
      }));
      this.deleteButton.disabled = false;
      this.deleteButton.onclick = () => this.change({name, confirmation:preview.confirmation}, 'DELETE', this.deletion);
    } catch (error) {
      if (epoch === this.epoch() && this.deleteRequest === request && this.deletion.open)
        status.textContent = error.apiMessage || 'キーの接続先を確認できませんでした。';
    }
  }

  async change(payload, method, dialog = null) {
    if (this.mutation) return;
    const epoch = this.epoch();
    const operation = {};
    this.mutation = operation;
    this.readRequest = null;
    const status = dialog === this.editor ? $('gemini-key-status')
      : dialog === this.deletion ? $('gemini-key-delete-status') : this.status;
    const control = dialog === this.editor ? $('gemini-key-save') : dialog === this.deletion ? this.deleteButton : null;
    if (control) control.disabled = true;
    status.textContent = '保存中…';
    try {
      const {keys} = await this.api.geminiKeys(payload, method);
      if (epoch !== this.epoch()) return;
      if (dialog?.open) dialog.close();
      const action = method === 'DELETE' ? '削除しました。' : '保存しました。';
      const empty = keys.length ? '' : ' 新しいキーを追加できます。';
      this.render(keys, `「${payload.name}」を${action}${empty}`);
    } catch (error) {
      if (epoch !== this.epoch()) return;
      status.textContent = error.apiMessage || '変更を確認できませんでした。';
      if (control && method !== 'DELETE') control.disabled = false;
    } finally {
      if (this.mutation === operation) this.mutation = null;
    }
  }
}
