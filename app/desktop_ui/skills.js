const scopes = {private:'このルーム専用',shared:'共通'};
const ref = item => `${item.scope}:${item.procedure_id}`;

export class SkillsView {
  constructor({api,root,room,name,epoch}) {
    Object.assign(this,{api,root,room,name,epoch});
    root.innerHTML = `
      <h3>手順記憶（Skills）</h3><p data-room></p>
      <label>登録済みの手順<select data-entries></select></label>
      <div class="management-actions desktop-action-row">
        <button type="button" class="secondary-button" data-new>新規テンプレート</button>
        <button type="button" class="secondary-button" data-refresh>一覧を更新</button>
      </div>
      <form hidden>
        <h4 data-title></h4>
        <fieldset>
          <label>範囲<select name="scope"><option value="private">このルーム専用</option><option value="shared">共通</option></select></label>
          <p data-shared hidden>共通の手順は、ほかのルームのペルソナからも参照できます。</p>
          <label>手順ID<input name="id" maxlength="100" required></label>
          <label>本文（Markdown）<textarea name="body" rows="14" maxlength="100000" required></textarea></label>
          <div class="management-actions desktop-action-row">
            <button type="submit" class="primary-button">保存</button>
            <button type="button" class="secondary-button" data-latest>保存済みの内容を確認</button>
            <button type="button" class="danger-button" data-delete>削除</button>
          </div>
        </fieldset>
        <section data-compare hidden>
          <label>現在保存されている本文<textarea data-saved rows="8" readonly></textarea></label>
          <div class="management-actions desktop-action-row">
            <button type="button" class="secondary-button" data-use-saved>保存済みの内容を編集欄に入れる</button>
            <button type="button" class="text-button" data-keep>入力を保持して編集を続ける</button>
          </div>
        </section>
      </form>
      <p data-status role="status"></p>`;
    this.find = selector => root.querySelector(selector);
    this.form = this.find('form');
    this.selection = this.find('[data-entries]');
    this.scope = this.form.elements.namedItem('scope');
    this.id = this.form.elements.namedItem('id');
    this.body = this.form.elements.namedItem('body');
    this.states = new Map();

    this.selection.onchange = () => {
      const target = this.selection.value;
      const state = this.state;
      if (!target || !this.canDiscard()) {this.render();return;}
      void this.request(s => this.loadItem(s,target));
    };
    this.find('[data-new]').onclick = () => {
      if (!this.canDiscard()) return;
      this.edit({scope:'private',procedure_id:'new_skill',body:this.state.list.template});
      this.render();
    };
    this.find('[data-refresh]').onclick = () => void this.refresh();
    this.find('[data-latest]').onclick = () => void this.request(async state => {
      const value = await this.readItem(state, ref(state.draft));
      if (!this.current(state)) return;
      state.latest = value;
      state.conflict = value.revision !== state.draft.revision;
      state.status = '入力を保持したまま、保存済みの本文を表示しています。';
    });
    this.find('[data-use-saved]').onclick = () => this.resolve(false);
    this.find('[data-keep]').onclick = () => this.resolve(true);
    this.find('[data-delete]').onclick = () => void this.remove();
    this.form.oninput = () => {
      const draft = this.state.draft;
      draft.scope = this.scope.value;
      draft.procedure_id = this.id.value;
      draft.body = this.body.value;
      this.find('[data-shared]').hidden = draft.scope !== 'shared';
    };
    this.form.onsubmit = event => {event.preventDefault();void this.save();};
  }

  open() {
    const epoch = this.epoch(), room = this.room();
    if (epoch !== this.openEpoch) this.states.clear();
    this.openEpoch = epoch;
    if (!this.states.has(room)) this.states.set(room,{room,epoch,list:null,status:''});
    this.state = this.states.get(room);
    this.render();
    void this.refresh();
  }

  current(state) {
    return Boolean(state?.room) && this.state === state && this.room() === state.room && this.epoch() === state.epoch;
  }

  canDiscard() {
    const state = this.state, draft = state.draft, original = state.original;
    return !draft || (draft.body === original.body && ref(draft) === ref(original)) ||
      confirm('入力した変更を取り消しますか？');
  }

  path(state, target='') {
    const suffix = target ? '/' + target.split(':').map(encodeURIComponent).join('/') : '';
    return this.api.roomPath(state.room,'desktop-skills'+suffix);
  }

  async request(run) {
    const state = this.state;
    if (!this.current(state) || state.busy) return;
    state.busy = true;
    state.status = '処理中…';
    this.render();
    try {
      await run(state);
    } catch (error) {
      state.conflict = state.conflict || (Boolean(state.draft?.revision) && error.code === 'skill_conflict');
      if (error.code === 'skill_conflict') {
        state.latest = null;
        state.status = state.conflict ? '別の画面やペルソナが先に更新しました。入力は保持されています。「保存済みの内容を確認」を押してください。'
          : '同じ範囲に同じIDがあります。入力は保持されています。IDを変更してください。';
      } else state.status = error.apiMessage || '操作を完了できませんでした。';
    } finally {
      state.busy = false;
      if (this.current(state)) this.render();
    }
  }

  async readList(state) {
    const data = await this.api.get(this.path(state));
    if (data.room_id !== state.room) throw new Error('Unexpected Skills list');
    state.list = data;
  }

  refresh() {
    return this.request(async state => {
      await this.readList(state);
      state.status = state.list.skills.length ? '' : '登録済みの手順はありません。';
    });
  }

  async readItem(state, target) {
    const value = await this.api.get(this.path(state,target));
    if (value.room_id !== state.room || ref(value) !== target) throw new Error('Unexpected Skill');
    return value;
  }

  async loadItem(state,target) {
    const value = await this.readItem(state,target);
    if (!this.current(state)) return;
    this.edit(value);
    state.status = '';
  }

  edit(value) {
    const state = this.state;
    state.original = {...value};
    state.draft = {...value};
    state.latest = null;
    state.conflict = false;
    state.status = '';
  }

  resolve(keep) {
    const state = this.state;
    if (!this.current(state) || !state.latest || state.busy) return;
    const value = keep ? {...state.latest,body:state.draft.body} : state.latest;
    const latest = state.latest;
    this.edit(value);
    state.original = latest;
    state.status = keep ? '入力を保持しました。保存前に内容を確認してください。' : '保存済みの本文を読み込みました。';
    this.render();
  }

  async save() {
    const state = this.state, draft = state.draft;
    if (!this.current(state) || !draft || state.conflict || state.busy) return;
    const target = ref(draft), id = draft.procedure_id.trim();
    if (id !== draft.procedure_id || !/^[\p{L}\p{N}]+(?:_[\p{L}\p{N}]+)*$/u.test(id)) {
      state.status = 'IDには文字・数字・区切りのアンダースコアを使ってください。';
      this.render();
      return;
    }
    if (!confirm(`${this.name()} · ${scopes[draft.scope]} · ${id} を保存しますか？`)) return;
    await this.request(async operation => {
      const data = await this.api.get(this.path(operation,target),{
        method:draft.revision ? 'PUT' : 'POST',
        body:JSON.stringify({loaded_room_id:operation.room, body:draft.body, revision:draft.revision}),
      });
      if (!this.current(operation) || data.room_id !== operation.room || ref(data) !== target) return;
      this.edit(data);
      operation.status = '保存しました。';
      try {await this.readList(operation);}
      catch {operation.status = '保存しました。一覧を更新してください。';}
    });
  }

  async remove() {
    const state = this.state, draft = state.draft;
    if (!this.current(state) || !draft?.revision || state.conflict || state.busy) return;
    if (!confirm(`${this.name()} · ${scopes[draft.scope]} · ${draft.procedure_id} を削除しますか？`)) return;
    await this.request(async operation => {
      const query = new URLSearchParams({loaded_room_id:operation.room,revision:draft.revision});
      await this.api.get(this.path(operation,ref(draft))+'?'+query,{method:'DELETE'});
      if (!this.current(operation)) return;
      operation.draft = operation.original = operation.latest = null;
      operation.status = '削除しました。';
      try {await this.readList(operation);}
      catch {operation.status = '削除しました。一覧を更新してください。';}
    });
  }

  render() {
    const state = this.state, draft = state.draft;
    const available = Boolean(state.list && state.room);
    this.find('[data-room]').textContent = state.room ? `対象ルーム ${this.name()}` : 'ルームを選択してください。';
    this.find('[data-status]').textContent = state.status;
    this.find('[data-new]').disabled = !available || state.busy;
    this.find('[data-refresh]').disabled = !state.room || state.busy;
    this.selection.disabled = !available || state.busy;
    this.selection.replaceChildren(new Option('手順を選ぶ',''));
    for (const [scope,label] of Object.entries(scopes)) {
      const group = document.createElement('optgroup');
      group.label = label;
      for (const item of state.list?.skills || []) {
        if (item.scope === scope) group.append(new Option(`${item.title}（${item.procedure_id}）`,ref(item)));
      }
      if (group.children.length) this.selection.append(group);
    }
    this.selection.value = draft?.revision ? ref(draft) : '';
    this.form.hidden = !draft;
    if (!draft) return;
    this.find('fieldset').disabled = Boolean(state.busy);
    this.id.disabled = this.scope.disabled = Boolean(draft.revision);
    this.id.value = draft.procedure_id;
    this.scope.value = draft.scope;
    this.body.value = draft.body;
    this.find('[data-title]').textContent = draft.title || '新しい手順';
    this.find('[data-shared]').hidden = draft.scope !== 'shared';
    this.find('[type=submit]').disabled = Boolean(state.busy || state.conflict);
    this.find('[data-delete]').disabled = Boolean(state.busy || state.conflict);
    this.find('[data-delete]').hidden = this.find('[data-latest]').hidden = !draft.revision;
    this.find('[data-compare]').hidden = !state.latest || Boolean(state.busy);
    this.find('[data-saved]').value = state.latest?.body || '';
  }
}
