import {PersonaSettings} from './persona_settings.js';

const $ = id => document.getElementById(id);
const modes = ['create', 'manage', 'import'];
const profileFields = ['room_name', 'user_display_name', 'agent_display_name', 'description'];

function collect(form, fields) {
  return Object.fromEntries(fields.map(name => [name, form.elements.namedItem(name).value]));
}

function option(value, text) {
  const element = document.createElement('option');
  element.value = value;
  element.textContent = text;
  return element;
}

export class RoomManagementView {
  constructor({api, rooms, selected, epoch, onBack, onChanged}) {
    Object.assign(this, {api, rooms, selected, epoch, onBack, onChanged});
    this.forms = Object.fromEntries(modes.map(mode => [mode, $(`room-${mode}-form`)]));
    this.tabs = Object.fromEntries(modes.map(mode => [mode, $(`room-management-tab-${mode}`)]));
    this.persona = new PersonaSettings({api, rooms, selected, epoch, root:$('room-persona-panel')});
    this.personaTab = $('room-management-tab-persona');
    this.personaTab.addEventListener('click', () => this.show('persona'));
    this.profileSelect = $('room-manage-select');
    this.format = $('room-import-format');
    this.files = $('room-import-files');
    for (const mode of modes) {
      this.tabs[mode].addEventListener('click', () => this.show(mode));
      this.forms[mode].addEventListener('submit', event => {
        event.preventDefault();
        if (mode === 'create') this.create();
        else if (mode === 'manage') this.save();
        else this.finishImport();
      });
    }
    $('room-management-back').addEventListener('click', onBack);
    $('room-management-open-result').addEventListener('click', () => this.openResult());
    this.profileSelect.addEventListener('change', () => {
      if (this.hasProfileChanges() && !window.confirm('入力した変更を取り消して別のルームを開きますか？')) {
        this.profileSelect.value = this.baseline.room_id;
        return;
      }
      this.loadProfile();
    });
    $('room-manage-reload').addEventListener('click', () => {
      if (this.hasProfileChanges() &&
        !window.confirm('入力した変更を取り消し、保存済みの設定を読み直しますか？')) return;
      this.loadProfile();
    });
    this.format.addEventListener('change', () => this.resetImportFile());
    this.files.addEventListener('change', () => {
      this.clearImportReview();
      this.message('import', '');
    });
    $('room-import-preview').addEventListener('click', () => this.previewImport());
    $('room-import-check-headers').addEventListener('click', () => {
      const headers = collect(this.forms.import, ['user_header', 'agent_header']);
      if (!headers.user_header || !headers.agent_header) {
        this.message('import', '両方の話者ヘッダーを入力してください。', true);
        return;
      }
      this.previewImport(headers);
    });
    $('room-import-threads').addEventListener('change', event => this.selectThread(event.target));
    $('room-delete-confirm').addEventListener('input', () => this.draw());
    $('room-delete-button').addEventListener('click', () => this.deleteRoom());
    this.reset();
  }

  reset() {
    this.active = false;
    this.mode = 'create';
    this.messages = {};
    this.operation = null;
    this.baseline = null;
    this.review = null;
    this.result = null;
    this.optionsKey = '';
    for (const form of Object.values(this.forms)) form.reset();
    this.profileSelect.replaceChildren();
    this.persona.reset();
    this.resetImportFile();
  }

  open() {
    this.active = true;
    this.updateRooms();
    this.show(this.mode);
    $('room-management-title').focus();
  }

  close() { this.active = false; }

  updateRooms() {
    const rooms = this.rooms();
    const key = JSON.stringify(rooms.map(room => [room.room_id, room.display_name]));
    if (key === this.optionsKey) return;
    const old = this.profileSelect.value;
    this.optionsKey = key;
    const counts = new Map();
    for (const {display_name:name} of rooms) counts.set(name, (counts.get(name) ?? 0) + 1);
    this.profileSelect.replaceChildren(...rooms.map(({room_id:id, display_name:name}) =>
      option(id, counts.get(name) > 1 ? `${name} (${id})` : name)));
    const next = [old, this.selected()].find(id => rooms.some(room => room.room_id === id));
    this.profileSelect.value = next ?? rooms[0]?.room_id ?? '';
    if (this.baseline?.room_id !== this.profileSelect.value) this.baseline = null;
    if (this.active && this.mode === 'manage' && !this.baseline) this.loadProfile();
    if (this.active && this.mode === 'persona') this.persona.open();
    this.draw();
  }

  show(mode) {
    this.mode = mode;
    this.draw();
    if (mode === 'manage' && !this.baseline) this.loadProfile();
    if (mode === 'persona') this.persona.open();
  }

  message(mode, text, error = false) {
    this.messages[mode] = {text, error};
    this.draw();
  }

  draw() {
    const op = this.operation;
    for (const mode of modes) {
      this.forms[mode].hidden = this.mode !== mode;
      this.forms[mode].setAttribute('aria-busy', String(op?.mode === mode));
      if (this.mode === mode) this.tabs[mode].setAttribute('aria-current', 'page');
      else this.tabs[mode].removeAttribute('aria-current');
    }
    this.persona.root.hidden = this.mode !== 'persona';
    if (this.mode === 'persona') this.personaTab.setAttribute('aria-current', 'page');
    else this.personaTab.removeAttribute('aria-current');
    $('room-create-fields').disabled = Boolean(op);
    this.profileSelect.disabled = Boolean(op);
    $('room-manage-fields').disabled = Boolean(op) || !this.baseline;
    $('room-manage-reload').disabled = Boolean(op) || !this.profileSelect.value;
    const danger = $('room-manage-danger');
    danger.hidden = this.mode !== 'manage' || !this.baseline;
    $('room-delete-target-id').textContent = this.baseline?.room_id ?? '';
    $('room-delete-confirm').disabled = Boolean(op) || !this.baseline;
    $('room-delete-button').disabled = Boolean(op) || !this.baseline
      || $('room-delete-confirm').value.trim() !== this.baseline.room_id;
    $('room-import-files-fields').disabled = Boolean(op);
    $('room-import-preview').disabled = Boolean(op) || !this.files.files.length;
    $('room-import-result-fields').disabled = Boolean(op) || !this.review;
    $('room-import-submit').disabled = Boolean(op) || !this.review ||
      (this.format.value !== 'generic' && !this.threadIds().length);
    const status = $('room-management-status');
    const message = this.messages[this.mode];
    status.textContent = message?.text ?? '';
    status.dataset.error = String(Boolean(message?.error));
    const open = $('room-management-open-result');
    open.hidden = this.result?.mode !== this.mode;
    open.disabled = Boolean(op);
  }

  async run(mode, progress, fallback, execute, onFailure = null) {
    if (this.operation) return;
    const op = {mode, epoch:this.epoch()};
    this.operation = op;
    this.message(mode, progress);
    const current = () => this.operation === op && this.epoch() === op.epoch;
    try {
      await execute(current);
    } catch (error) {
      if (current()) this.message(mode, onFailure?.(error) || error.apiMessage || fallback, true);
    } finally {
      if (current()) {
        this.operation = null;
        this.draw();
        if (this.active && this.mode === 'manage' && mode !== 'manage' && !this.baseline) {
          this.loadProfile();
        }
      }
    }
  }

  async publish(mode, id, current) {
    if (!current()) return;
    if (typeof id !== 'string' || !id) throw new Error('Missing room ID');
    this.result = {mode, id};
    const canOpen = () => this.active && this.mode === mode && current();
    if (await this.onChanged(id, canOpen) && current()) {
      this.result = null;
      this.message(mode, '');
    } else if (current()) {
      this.message(mode, '保存しました。「会話を開く」でルームに移動できます。');
    }
  }

  create() {
    const form = this.forms.create;
    const profile = collect(form, [...profileFields, 'system_prompt']);
    if (!profile.room_name.trim()) {
      this.message('create', 'ルーム名を入力してください。', true);
      return;
    }
    return this.run('create', 'ルームを作成しています…', '作成結果を確認できません。ルーム一覧を確認してください。', async current => {
      const result = await this.api.createRoom(profile);
      if (!current()) return;
      form.reset();
      await this.publish('create', result.room_id, current);
    }, this.nameConflict);
  }

  nameConflict(error) {
    return error.code === 'room_name_conflict' ? '同じ名前のルームがあります。別のルーム名を入力してください。' : '';
  }

  openResult() {
    const result = this.result;
    if (!result) return;
    return this.run(result.mode, '会話を開いています…', '会話を開けませんでした。接続を確認してください。', async current => {
      if (await this.onChanged(result.id, () => this.active && this.mode === result.mode && current()) && current()) {
        this.result = null;
        this.message(result.mode, '');
      } else if (current()) {
        this.message(result.mode, 'ルーム一覧を更新できませんでした。接続を確認してから会話を開き直してください。', true);
      }
    });
  }

  hasProfileChanges() {
    return this.baseline && profileFields.some(name =>
      this.forms.manage.elements.namedItem(name).value !== (this.baseline[name] ?? ''));
  }

  setProfile(profile, room) {
    if (profile?.room_id !== room || typeof profile.revision !== 'string') {
      throw new Error('Unexpected room profile');
    }
    this.baseline = profile;
    $('room-delete-confirm').value = '';
    for (const name of profileFields) this.forms.manage.elements.namedItem(name).value = profile[name] ?? '';
  }

  loadProfile() {
    if (this.operation) return;
    const room = this.profileSelect.value;
    this.baseline = null;
    $('room-delete-confirm').value = '';
    $('room-manage-danger').open = false;
    this.forms.manage.reset();
    this.profileSelect.value = room;
    if (!room) {
      this.message('manage', '管理できるルームがありません。');
      return;
    }
    return this.run('manage', 'ルームの設定を取得しています…', '設定を取得できませんでした。保存済みの設定を読み直してください。', async current => {
      const data = await this.api.roomProfile(room);
      if (!current() || this.profileSelect.value !== room) return;
      this.setProfile(data, room);
      this.message('manage', '');
    });
  }

  save() {
    const room = this.profileSelect.value;
    if (!this.baseline || this.baseline.room_id !== room) return;
    const profile = collect(this.forms.manage, profileFields);
    if (!profile.room_name.trim()) {
      this.message('manage', 'ルーム名を入力してください。', true);
      return;
    }
    profile.revision = this.baseline.revision;
    return this.run('manage', '設定を保存しています…', '設定の保存結果を確認できません。入力内容は残っています。', async current => {
      const data = await this.api.roomProfile(room, profile);
      if (!current() || this.profileSelect.value !== room) return;
      this.setProfile(data, room);
      const refreshed = await this.onChanged(room, false);
      if (current()) this.message('manage', refreshed ? '設定を保存しました。' : '設定を保存しました。ルーム一覧は再接続後に更新されます。');
    }, error => error.status === 409
      ? error.apiMessage || '設定が更新されました。入力内容を確認し、保存済みの設定を読み直してください。'
      : '');
  }

  deleteRoom() {
    const room = this.profileSelect.value;
    if (!this.baseline || this.baseline.room_id !== room) return;
    if ($('room-delete-confirm').value.trim() !== room) return;
    if (!window.confirm(`ルーム「${this.baseline.room_name || room}（${room}）」をOSのゴミ箱へ移動しますか？`)) return;
    const revision = this.baseline.revision;
    return this.run('manage', 'ルームをゴミ箱へ移動しています…', '削除結果を確認できませんでした。ルーム一覧を確認してください。', async current => {
      await this.api.deleteRoom(room, {revision, confirm_room_id: room, confirmed: true});
      if (!current()) return;
      this.baseline = null;
      $('room-delete-confirm').value = '';
      $('room-manage-danger').open = false;
      this.forms.manage.reset();
      await this.onChanged(null, false);
      if (!current()) return;
      this.updateRooms();
      if (this.profileSelect.value) {
        this.message('manage', `ルーム「${room}」をゴミ箱へ移動しました。`);
      } else {
        this.message('manage', `ルーム「${room}」をゴミ箱へ移動しました。管理できるルームがありません。`);
      }
    });
  }

  resetImportFile() {
    const generic = this.format.value === 'generic';
    this.files.multiple = generic;
    this.files.accept = generic ? '.json,.md,.txt' : '.json,.zip';
    this.files.value = '';
    $('room-import-file-hint').textContent = generic
      ? 'JSON・Markdown・テキスト。複数ファイルを選べます。'
      : 'conversations.json または ZIP を1つ選択';
    this.clearImportReview();
    this.message('import', '');
  }

  clearImportReview() {
    this.review = null;
    $('room-import-result-fields').hidden = true;
    $('room-import-threads').replaceChildren();
    $('room-import-excerpts').replaceChildren();
  }

  previewImport(headers = null) {
    const format = this.format.value;
    const files = [...this.files.files];
    const names = headers ? collect(this.forms.import, ['room_name', 'user_display_name']) : null;
    if (!files.length) return;
    return this.run('import', '会話ログを確認しています…', '会話ログを確認できませんでした。ファイルと形式を確認してください。', async current => {
      const preview = await this.api.importRoom(format, files, headers, true);
      if (!current()) return;
      this.review = {format, files, suggestedName:preview.room_name ?? '',
        ids:(preview.threads ?? []).map(thread => thread.id)};
      this.showImportReview({...preview, ...names});
      this.message('import', headers && !preview.entries?.length ? '指定した話者ヘッダーの発言例を取得できませんでした。' : '');
    });
  }

  showImportReview(preview) {
    const {format, files, suggestedName} = this.review;
    const generic = format === 'generic';
    $('room-import-result-fields').hidden = false;
    $('room-import-thread-fields').hidden = generic;
    $('room-import-chatgpt-prompt-note').hidden = format !== 'chatgpt';
    $('room-import-headers').hidden = !generic;
    $('room-import-file-summary').textContent = files.map(file => file.name).join('、');
    $('room-import-name').value = preview.room_name ?? suggestedName;
    $('room-import-user').value = preview.user_display_name || 'ユーザー';
    $('room-import-user-header').value = preview.user_header ?? '';
    $('room-import-agent-header').value = preview.agent_header ?? '';
    $('room-import-user-header').required = generic;
    $('room-import-agent-header').required = generic;
    const threads = $('room-import-threads');
    threads.replaceChildren();
    for (const thread of preview.threads ?? []) {
      const row = document.createElement('label');
      const control = document.createElement('input');
      control.type = 'checkbox';
      control.value = thread.id;
      control.dataset.title = thread.title;
      const title = document.createElement('span');
      title.textContent = thread.title;
      row.append(control, title);
      threads.append(row);
    }
    const excerpts = $('room-import-excerpts');
    excerpts.replaceChildren();
    for (const entry of preview.entries ?? []) {
      const line = document.createElement('p');
      line.textContent = `${entry.title}\n${entry.text}`;
      excerpts.append(line);
    }
    excerpts.hidden = !excerpts.childElementCount;
  }

  selectThread(control) {
    if (!this.review) return;
    const name = $('room-import-name');
    if (control.checked && (!name.value || name.value === this.review.suggestedName)) {
      name.value = control.dataset.title;
      this.review.suggestedName = name.value;
    }
    this.draw();
  }

  threadIds() {
    return [...$('room-import-threads').querySelectorAll('input:checked')].map(input => input.value);
  }

  finishImport() {
    if (!this.review) return;
    const {format, files} = this.review;
    const ids = format === 'generic' ? this.review.ids : this.threadIds();
    const details = collect(this.forms.import, ['room_name', 'user_display_name', 'user_header', 'agent_header']);
    if (!details.room_name.trim() || (format !== 'generic' && !ids.length)) return;
    details.thread_ids = JSON.stringify(ids);
    return this.run('import', '新しいルームに会話を取り込んでいます…', '取り込み結果を確認できません。ルーム一覧を確認してください。', async current => {
      const result = await this.api.importRoom(format, files, details);
      if (!current()) return;
      this.resetImportFile();
      await this.publish('import', result.room_id, current);
    }, this.nameConflict);
  }
}
