const fields = [
  ['system_prompt', 'システムプロンプト'],
  ['core_memory', 'コアメモリ'],
];

export class PersonaSettings {
  constructor({api, root, rooms, selected, epoch}) {
    Object.assign(this, {api, root, rooms, selected, epoch});
    root.innerHTML = `
      <label>編集するルーム <select id="persona-room-select"></select></label>
      <h3 id="persona-room-title"></h3>
      <div class="persona-text-editors"></div>`;
    this.select = root.querySelector('select');
    this.title = root.querySelector('h3');
    this.editors = Object.fromEntries(fields.map(([kind,label]) => [kind, this.buildEditor(kind,label)]));
    this.select.onchange = () => {
      const room = this.select.value;
      if (this.dirty() && !confirm('今の入力を取り消して別のルームを開きますか？')) {
        this.select.value = this.room;
        return;
      }
      this.choose(room);
    };
    this.reset();
  }

  buildEditor(kind, label) {
    const form = document.createElement('form');
    form.innerHTML = `
      <label>${label}<textarea name="body" rows="9" maxlength="100000" disabled></textarea></label>
      <div class="room-management-actions">
        <button type="submit" class="primary-button" disabled>${label}を保存</button>
        <button type="button" class="secondary-button" data-latest>保存済みの内容を確認</button>
      </div>
      <p role="status"></p>
      <section data-comparison hidden>
        <label>現在保存されている${label}<textarea name="latest" rows="6" readonly></textarea></label>
        <div class="room-management-actions">
          <button type="button" class="secondary-button" data-use-latest>保存済みの内容を編集欄に入れる</button>
          <button type="button" class="text-button" data-keep-edit>入力を保持して編集を続ける</button>
        </div>
      </section>`;
    form.dataset.personaKind = kind;
    this.root.querySelector('.persona-text-editors').append(form);
    const editor = {
      input: form.elements.namedItem('body'), latestInput: form.elements.namedItem('latest'),
      save: form.querySelector('[type=submit]'), load: form.querySelector('[data-latest]'),
      status: form.querySelector('[role=status]'), comparison: form.querySelector('[data-comparison]'),
    };
    form.onsubmit = event => {event.preventDefault(); void this.request(kind, true);};
    editor.load.onclick = () => void this.request(kind);
    form.querySelector('[data-use-latest]').onclick = () => this.resolve(kind, false);
    form.querySelector('[data-keep-edit]').onclick = () => this.resolve(kind, true);
    return editor;
  }

  reset() {
    this.select.replaceChildren();
    this.choose('', false);
  }

  dirty() {
    return Object.values(this.editors).some(editor => editor.base && editor.input.value !== editor.base.body);
  }

  open() {
    const rooms = this.rooms();
    const next = [this.room, this.selected(), rooms[0]?.room_id].find(id => rooms.some(room => room.room_id === id));
    this.select.replaceChildren(...rooms.map(room => new Option(room.display_name || room.room_id,room.room_id)));
    this.select.value = next || '';
    if (this.room !== this.select.value || this.openEpoch !== this.epoch()) this.choose(this.select.value);
    else this.updateRoomTitle();
  }

  updateRoomTitle() {
    const room = this.rooms().find(item => item.room_id === this.room);
    this.title.textContent = room ? `対象ルーム ${room.display_name || room.room_id}` : '編集するルームを選択してください。';
  }

  choose(room, load = true) {
    this.room = room;
    this.openEpoch = this.epoch();
    this.updateRoomTitle();
    for (const [kind,editor] of Object.entries(this.editors)) {
      Object.assign(editor, {base:null, latest:null, operation:null, conflict:false});
      editor.input.value = editor.latestInput.value = editor.status.textContent = '';
      this.draw(editor);
      if (load && room) void this.request(kind);
    }
  }

  draw(editor) {
    editor.input.disabled = !editor.base || Boolean(editor.operation);
    editor.save.disabled = editor.input.disabled || editor.conflict;
    editor.load.disabled = !this.room || Boolean(editor.operation);
    editor.comparison.hidden = !editor.latest || Boolean(editor.operation);
    this.select.disabled = Object.values(this.editors).some(item => Boolean(item.operation));
  }

  resolve(kind, keepEdit) {
    const editor = this.editors[kind];
    if (!editor.latest || editor.latest.room_id !== this.room || this.openEpoch !== this.epoch()) return;
    editor.base = editor.latest;
    if (!keepEdit) editor.input.value = editor.base.body;
    editor.latest = null;
    editor.latestInput.value = '';
    editor.conflict = false;
    editor.status.textContent = keepEdit ? '入力を保持しました。保存すると、この編集内容が反映されます。' : '保存済みの内容を読み込みました。';
    this.draw(editor);
  }

  async request(kind, save = false) {
    const editor = this.editors[kind];
    const room = this.room, epoch = this.epoch();
    if (!room || epoch !== this.openEpoch || editor.operation || this.select.value !== room ||
      (save && (editor.conflict || editor.base?.room_id !== room))) return;
    const operation = {};
    editor.operation = operation;
    editor.status.textContent = save ? '保存中…' : '読み込み中…';
    this.draw(editor);
    const current = () => room === this.room && this.select.value === room && epoch === this.epoch() && editor.operation === operation;
    try {
      const path = `/api/v1/desktop/rooms/${encodeURIComponent(room)}/persona/${kind}`;
      const value = await this.api.get(path, save ? {
        method:'PUT',
        body:JSON.stringify({loaded_room_id:editor.base.room_id, revision:editor.base.revision, body:editor.input.value}),
      } : {});
      if (!current()) return;
      if (value.room_id !== room || value.kind !== kind || typeof value.revision !== 'string' || typeof value.body !== 'string') {
        throw new Error('Unexpected persona snapshot');
      }
      if (!save && editor.base && (editor.conflict || editor.input.value !== editor.base.body)) {
        editor.latest = value;
        editor.latestInput.value = value.body;
        editor.conflict = value.revision !== editor.base.revision;
        editor.status.textContent = '入力を保持したまま、保存済みの内容を表示しています。';
      } else {
        editor.base = value;
        editor.input.value = value.body;
        editor.latest = null;
        editor.latestInput.value = '';
        editor.conflict = false;
        editor.status.textContent = save ? '保存しました。' : (value.body ? '' : '保存済みの内容は空です。');
      }
    } catch (error) {
      if (!current()) return;
      if (error.code === 'persona_text_conflict') {
        editor.conflict = true;
        editor.latest = null;
        editor.status.textContent = '別の画面や処理で更新されました。入力を保持しています。「保存済みの内容を確認」を押してください。';
      } else {
        editor.status.textContent = error.apiMessage || (save ? '保存を確認できませんでした。入力を保持しています。' : '取得できませんでした。');
      }
    } finally {
      if (current()) {
        editor.operation = null;
        this.draw(editor);
      }
    }
  }
}
