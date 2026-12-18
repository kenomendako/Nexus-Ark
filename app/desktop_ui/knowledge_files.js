export class KnowledgeFiles {
  constructor({api,root,room,name,epoch}) {
    Object.assign(this,{api,root,room,name,epoch});
    root.innerHTML = `
      <h3>知識ファイル</h3><p data-room></p>
      <form><label>ファイルを選択 (.txt・.md)
        <input type="file" accept=".txt,.md" multiple>
      </label>
      <p>UTF-8 · 最大16件、各8 MiB、合計32 MiB</p>
      <div class="management-actions desktop-action-row">
        <button type="submit" class="primary-button">アップロード</button>
        <button type="button" class="secondary-button" data-refresh>一覧を更新</button>
        <button type="button" class="soft-button" data-index>索引を作成 / 更新</button>
      </div></form>
      <p data-status role="status"></p><p data-index-status role="status"></p><ul data-files></ul>`;
    this.find = selector => root.querySelector(selector);
    this.input = this.find('input');
    this.find('form').onsubmit = event => {event.preventDefault(); void this.upload();};
    this.input.onchange = () => this.controls();
    this.find('[data-refresh]').onclick = () => void this.request();
    this.find('[data-index]').onclick = () => {
      if (confirm(`${this.name()}の知識索引を更新しますか？ 設定に応じてEmbedding APIを使います。`)) {
        void this.request('/index',{method:'POST'});
      }
    };
    this.controls();
  }

  close() {
    this.context = null;
    clearTimeout(this.timer);
  }

  open() {
    this.close();
    this.context = {room:this.room(), epoch:this.epoch()};
    this.snapshot = null;
    this.busy = false;
    this.input.value = '';
    this.find('[data-room]').textContent = this.name();
    this.find('[data-status]').textContent = '';
    this.render();
    void this.request();
  }

  current(context) {
    return Boolean(context?.room) && this.context === context && this.room() === context.room && this.epoch() === context.epoch;
  }

  controls() {
    const disabled = !this.current(this.context) || this.busy || !this.snapshot || this.snapshot.index.status === 'running';
    this.input.disabled = disabled;
    this.find('[type=submit]').disabled = disabled || !this.input.files.length;
    this.find('[data-index]').disabled = disabled;
    this.find('[data-refresh]').disabled = !this.current(this.context) || this.busy;
    for (const button of this.root.querySelectorAll('[data-files] button')) button.disabled = disabled;
  }

  render() {
    const status = this.snapshot?.index;
    const label = {running:'実行中', success:'完了', partial:'一部失敗', failure:'失敗', held:'保留'};
    this.find('[data-index-status]').textContent = label[status?.status] ? `${label[status.status]} — ${status.message}` : '';
    const list = this.find('[data-files]');
    list.replaceChildren();
    if (this.snapshot && !this.snapshot.files.length) {
      const row = document.createElement('li');
      row.textContent = '登録済みの知識ファイルはありません。';
      list.append(row);
    }
    for (const file of this.snapshot?.files || []) {
      const row = document.createElement('li');
      const title = document.createElement('span');
      title.textContent = file.name;
      const size = document.createElement('small');
      size.textContent = `${(file.size/1024).toFixed(2)} KiB · ${new Date(file.updated_at).toLocaleString('ja-JP')}`;
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'danger-button';
      remove.textContent = '削除';
      remove.setAttribute('aria-label',`${file.name}を削除`);
      remove.onclick = () => {
        if (confirm(`${this.name()}の「${file.name}」を削除しますか？`)) {
          void this.request('/files?' + new URLSearchParams({name:file.name}),{method:'DELETE'});
        }
      };
      row.append(title,size,remove);
      list.append(row);
    }
    this.controls();
  }

  async upload() {
    const files = [...this.input.files];
    if (!files.length || this.busy) return;
    const existing = new Set(this.snapshot?.files.map(file=>file.name));
    const replaces = files.filter(file=>existing.has(file.name)).map(file=>file.name);
    if (replaces.length && !confirm(`${this.name()}の次のファイルを差し替えますか？\n${replaces.join('\n')}`)) return;
    await this.request('/files',{method:'POST',files});
  }

  async request(suffix='',options={}) {
    const context = this.context;
    if (!this.current(context) || this.busy) return;
    clearTimeout(this.timer);
    this.busy = true;
    this.controls();
    const status = this.find('[data-status]');
    if (options.method || !this.snapshot) status.textContent = options.method ? '処理を受け付けています…' : '一覧を読み込み中…';
    try {
      const path = this.api.roomPath(context.room,'desktop-knowledge'+suffix);
      const result = options.files ? await this.api.uploadKnowledge(path, options.files) : await this.api.get(path,options);
      if (!this.current(context) || result.room_id !== context.room) return;
      this.snapshot = result;
      if (options.files) this.input.value = '';
      status.textContent = options.files ? '保存しました。「索引を作成 / 更新」で会話から参照できます。'
        : options.method === 'DELETE' ? '削除しました。削除した資料は検索から除外されます。' : '';
    } catch (error) {
      if (this.current(context)) status.textContent = error.apiMessage || '操作結果を確認できませんでした。一覧を更新してください。';
    } finally {
      if (this.current(context)) {
        this.busy = false;
        this.render();
        if (this.snapshot?.index.status === 'running') this.timer = setTimeout(()=>this.request(),1200);
      }
    }
  }
}
