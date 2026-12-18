const runLabels = {running:'実行中',completed:'完了',partial:'一部完了',failed:'失敗',unknown:'結果未確認'};

export class ResearchTopics {
  constructor({api,root,room,name,epoch}) {
    Object.assign(this,{api,root,room,name,epoch});
    root.innerHTML = `
      <h3>リサーチ・テーマ</h3><p data-room></p>
      <div class="research-cap-bar">
        <span data-cap-summary>本日の実行: —</span>
        <label>1日の自動実行上限（全ルーム共通）<input type="number" min="1" max="50" step="1" data-daily-cap></label>
        <button type="button" class="secondary-button" data-save-cap>上限を保存</button>
      </div>
      <label>登録済みテーマ<select data-topics></select></label>
      <ul data-summary></ul>
      <div class="management-actions desktop-action-row"><button type="button" class="secondary-button" data-new>新規テーマ</button>
      <button type="button" class="secondary-button" data-refresh>一覧を更新</button></div>
      <form><fieldset>
        <label>テーマ名<input name="topic" maxlength="160" required></label>
        <label>調査の焦点<textarea name="focus" rows="3" maxlength="4000"></textarea></label>
        <label>頻度<select name="frequency"></select></label>
        <label>実行時刻<input name="run_time" type="time" required></label>
        <label>深さ<select name="depth"></select></label>
        <label>参照URL（改行またはカンマ区切り）<textarea name="seed_urls" rows="3"></textarea></label>
        <div class="desktop-action-row"><button type="button" class="soft-button" data-import-watchlist>ウォッチリストからURLを取り込む</button></div>
        <div class="management-actions desktop-action-row"><button type="submit" class="primary-button">保存</button>
        <button type="button" class="danger-button" data-toggle>停止</button>
        <button type="button" class="soft-button" data-preview>プレビュー</button>
        <button type="button" class="soft-button" data-run>今すぐ実行</button>
        <button type="button" class="danger-button" data-delete>削除</button></div>
      </fieldset></form>
      <p data-status role="status"></p>
      <pre data-preview-body hidden></pre>`;
    this.find = selector => root.querySelector(selector);
    this.form = this.find('form');
    this.selection = this.find('[data-topics]');
    this.selection.onchange = () => this.select(this.selection.value);
    this.find('[data-new]').onclick = () => this.select('');
    this.find('[data-refresh]').onclick = () => void this.request();
    this.find('[data-save-cap]').onclick = () => void this.saveDailyCap();
    this.find('[data-import-watchlist]').onclick = () => void this.importWatchlistUrls();
    this.find('[data-preview]').onclick = () => void this.request('/preview');
    this.find('[data-run]').onclick = () => {
      if (confirm(`${this.name()}の「${this.selected().topic}」の調査を今すぐ実行しますか？`)) {
        void this.request('/run','POST');
      }
    };
    this.find('[data-toggle]').onclick = () => void this.request('/enabled','PUT',{enabled:!this.selected().enabled});
    this.find('[data-delete]').onclick = () => {
      if (confirm(`${this.name()}のテーマ「${this.selected().topic}」を削除しますか？`)) {
        void this.request('','DELETE');
      }
    };
    this.form.onsubmit = event => {
      event.preventDefault();
      const data = Object.fromEntries(new FormData(this.form));
      data.seed_urls = data.seed_urls.split(/[\n,]/).map(value=>value.trim()).filter(Boolean);
      void this.request('',this.id?'PUT':'POST',data);
    };
  }

  open() {
    this.close();
    this.context = {room:this.room(),epoch:this.epoch()};
    this.snapshot = null;
    this.id = '';
    this.busy = false;
    this.find('[data-room]').textContent = this.context.room ? `対象ルーム ${this.name()}` : 'ルームを選択してください。';
    this.find('[data-status]').textContent = '';
    this.clearPreview();
    this.render();
    void this.request();
  }

  close() {
    clearTimeout(this.timer);
    this.context = null;
  }

  current(context) {
    return Boolean(context?.room) && this.context === context && this.room() === context.room && this.epoch() === context.epoch;
  }

  selected() {return this.snapshot?.topics.find(row=>row.id===this.id);}

  clearPreview() {
    this.find('[data-preview-body]').hidden = true;
    this.find('[data-preview-body]').textContent = '';
  }

  select(id) {
    this.id = id;
    this.clearPreview();
    this.find('[data-status]').textContent = '';
    this.fill();
    this.render();
  }

  fill() {
    if (!this.snapshot) return;
    const {defaults,frequency,depth} = this.snapshot;
    for (const [key, choices] of Object.entries({frequency,depth})) {
      this.form.elements[key].replaceChildren(...Object.entries(choices).map(([value,label])=>new Option(label,value)));
    }
    const values = this.selected() || {...defaults,topic:''};
    for (const [key,value] of Object.entries(values)) {
      const field = this.form.elements.namedItem(key);
      if (field) field.value = key === 'seed_urls' ? (value || []).join('\n') : (value ?? '');
    }
  }

  render() {
    const rows = this.snapshot?.topics || [];
    const disabled = !this.current(this.context) || this.busy || !this.snapshot;
    this.selection.replaceChildren(new Option('新規テーマ',''),...rows.map(item=>new Option(item.topic,item.id)));
    this.selection.value = this.id;
    this.selection.disabled = this.find('[data-new]').disabled = disabled;
    this.find('[data-refresh]').disabled = this.busy || !this.current(this.context);
    this.find('[data-daily-cap]').disabled = disabled;
    this.find('[data-save-cap]').disabled = disabled || !this.snapshot?.daily_cap_revision;
    if (this.snapshot && Number.isFinite(this.snapshot.daily_cap)) {
      this.find('[data-cap-summary]').textContent = `本日の自動実行: ${this.snapshot.today_runs ?? 0} / ${this.snapshot.daily_cap} 件`;
      if (document.activeElement !== this.find('[data-daily-cap]')) {
        this.find('[data-daily-cap]').value = String(this.snapshot.daily_cap);
      }
    }
    this.form.querySelector('fieldset').disabled = disabled;
    const topic = this.selected();
    for (const key of ['toggle','preview','run','delete']) this.find(`[data-${key}]`).hidden = !topic;
    this.find('[data-toggle]').textContent = topic?.enabled ? '停止' : '再開';
    this.find('[data-run]').disabled = topic?.run_status === 'running';
    this.find('[data-summary]').replaceChildren(...rows.map(row=>{
      const item = document.createElement('li');
      const date = row.last_run ? new Date(row.last_run).toLocaleString('ja-JP') : '未実行';
      item.textContent = `${row.topic} · ${row.enabled?'有効':'停止中'} · 前回 ${date}${row.run_status ? ' · '+runLabels[row.run_status] : ''}`;
      return item;
    }));
  }

  async request(suffix='',method='GET',body) {
    const context = this.context, id = this.id;
    if (!this.current(context) || this.busy) return;
    clearTimeout(this.timer);
    const preview = suffix === '/preview', run = suffix === '/run';
    const operation = preview ? 'プレビュー' : run ? '今すぐ実行' : method==='GET' ? '一覧の取得' : '設定の変更';
    const status = this.find('[data-status]');
    const plainRead = method==='GET' && !suffix;
    this.busy = true;
    if (!plainRead || !this.snapshot) status.textContent = `${operation}を処理中…`;
    this.render();
    try {
      const target = (!plainRead && id) ? '/'+encodeURIComponent(id) : '';
      const path = this.api.roomPath(context.room,'desktop-research-topics'+target+suffix);
      const value = await this.api.get(path,{method,body:body===undefined?undefined:JSON.stringify(body)});
      if (!this.current(context) || value.room_id !== context.room) return;
      if (preview) {
        this.find('[data-preview-body]').textContent = value.body;
        this.find('[data-preview-body]').hidden = false;
        status.textContent = 'プレビュー完了';
      } else {
        const wasLoaded = Boolean(this.snapshot);
        this.snapshot = value;
        if (!plainRead || !wasLoaded) {
          if (method === 'DELETE') {
            this.id = '';
            this.clearPreview();
          } else if (method === 'POST' && !run) {
            this.id = value.topics.find(item=>item.topic===body.topic.trim())?.id || '';
          }
          if (!run) this.fill();
          status.textContent = run ? '今すぐ実行を受け付けました。テーマ一覧で結果を確認できます。'
            : method === 'DELETE' ? '削除しました。' : method === 'GET' ? '' : '保存しました。';
        }
      }
    } catch (error) {
      if (this.current(context)) status.textContent = `${operation}に失敗しました。${error.apiMessage || ''}`;
    } finally {
      if (this.current(context)) {
        this.busy = false;
        this.render();
        if (this.snapshot?.topics.some(row=>row.run_status==='running')) {
          this.timer = setTimeout(()=>this.request(),1500);
        }
      }
    }
  }

  async saveDailyCap() {
    const context = this.context;
    if (!this.current(context) || this.busy || !this.snapshot?.daily_cap_revision) return;
    const cap = Number(this.find('[data-daily-cap]').value);
    const status = this.find('[data-status]');
    if (!Number.isInteger(cap) || cap < 1 || cap > 50) {
      status.textContent = '1日の上限は1〜50の整数で指定してください。';
      return;
    }
    this.busy = true;
    status.textContent = '1日の自動実行上限を保存中…';
    this.render();
    try {
      const path = this.api.roomPath(context.room, 'desktop-research-topics/daily-cap');
      const value = await this.api.get(path, {
        method:'PUT',
        body:JSON.stringify({daily_cap: cap, revision: this.snapshot.daily_cap_revision}),
      });
      if (!this.current(context) || value.room_id !== context.room) return;
      this.snapshot = value;
      status.textContent = '1日の自動実行上限を保存しました。';
    } catch (error) {
      if (this.current(context)) status.textContent = error.apiMessage || '上限を保存できませんでした。';
    } finally {
      if (this.current(context)) {
        this.busy = false;
        this.render();
      }
    }
  }

  async importWatchlistUrls() {
    const context = this.context;
    if (!this.current(context) || this.busy) return;
    const status = this.find('[data-status]');
    this.busy = true;
    status.textContent = 'ウォッチリストのURLを取得中…';
    this.render();
    try {
      const data = await this.api.get(this.api.roomPath(context.room, 'desktop-autonomy/watchlist'));
      if (!this.current(context) || data.room_id !== context.room) return;
      const incoming = (data.entries || []).filter(e => e.enabled !== false && e.url).map(e => e.url.trim());
      if (!incoming.length) {
        status.textContent = 'ウォッチリストに取り込める有効なURLがありません。';
        return;
      }
      const textarea = this.form.elements.seed_urls;
      const existing = textarea.value.split(/[\n,]/).map(v => v.trim()).filter(Boolean);
      const merged = [...new Set([...existing, ...incoming])];
      textarea.value = merged.join('\n');
      const addedCount = merged.length - existing.length;
      status.textContent = addedCount > 0 ? `ウォッチリストから${addedCount}件のURLを取り込みました。` : 'ウォッチリストのURLはすべて入力済みです。';
    } catch (error) {
      if (this.current(context)) status.textContent = error.apiMessage || 'ウォッチリストを取得できませんでした。';
    } finally {
      if (this.current(context)) {
        this.busy = false;
        this.render();
      }
    }
  }
}
