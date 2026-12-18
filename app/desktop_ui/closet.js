// 会話上部の「アイテム」から開くクローゼット画面。
// APIの正本は旧本体の closet_manager で、ここでは表示と操作だけを扱う。

const byId = id => document.getElementById(id);

function text(value) {
  return String(value || '').trim();
}

export class ClosetView {
  constructor({api, context, root = byId('closet-view'), onClose = () => {}}) {
    Object.assign(this, {api, context, root, onClose});
    this.target = 'persona';
    this.snapshot = null;
    this.loading = false;
    this.saving = false;
    this.view = null;
    this.imageRequests = new Map();
    this.wornDraft = [];
    this.noteDraft = '';
    if (!root) return;
    this.bind();
  }

  bind() {
    this.root.querySelectorAll('[data-closet-target]').forEach(button => {
      button.addEventListener('click', () => {
        if (this.saving) return;
        this.target = button.dataset.closetTarget === 'user' ? 'user' : 'persona';
        this.loadTargetDraft();
        this.render();
      });
    });
    this.scope = this.root.querySelector('[data-closet-scope]');
    this.scope?.addEventListener('change', () => this.changeScope());
    this.root.querySelector('[data-closet-refresh]')?.addEventListener('click', () => this.load());
    this.root.querySelector('[data-closet-back]')?.addEventListener('click', () => this.close());
    this.note = this.root.querySelector('[data-closet-note]');
    this.note?.addEventListener('input', () => { this.noteDraft = this.note.value; });
    this.root.querySelector('[data-closet-save]')?.addEventListener('click', () => this.save());
    this.root.querySelectorAll('[data-closet-operation]').forEach(button => {
      button.addEventListener('click', () => this.changeAssets(button.dataset.closetOperation));
    });
    this.root.addEventListener('cancel', event => {
      if (this.saving) event.preventDefault();
      else { event.preventDefault(); this.close(false); }
    });
  }

  sync() {
    if (Boolean(this.view) && !this.current(this.view)) this.close(false);
  }

  current(view) {
    const active = this.context();
    return Boolean(Boolean(this.view) && view && this.view === view &&
      active?.room === view.room && active.epoch === view.epoch);
  }

  open() {
    const context = this.context();
    if (!context?.room || Boolean(this.view)) return;
    if (this.lastRoom !== context.room || this.lastEpoch !== context.epoch) {
      for (const input of this.root.querySelectorAll('[data-closet-name], [data-closet-description], input[type=file]')) {
        input.value = '';
      }
      this.lastRoom = context.room;
      this.lastEpoch = context.epoch;
    }
    this.view = context;
    this.target = 'persona';
    this.snapshot = null;
    this.loading = false;
    this.saving = false;
    this.useSnapshotDraft();
    this.render();
    this.load();
  }

  close(notify = true) {
    if (!Boolean(this.view) || (notify && this.saving)) return;
    this.view = null;
    this.abortImages();
    if (notify) this.onClose();
  }

  abortImages() {
    for (const request of this.imageRequests.values()) request.abort();
    this.imageRequests.clear();
    for (const image of this.root.querySelectorAll('[data-closet-references] img')) {
      if (image.dataset.objectUrl) URL.revokeObjectURL(image.dataset.objectUrl);
    }
    const image = this.root.querySelector('[data-closet-mirror]');
    if (image.dataset.objectUrl) URL.revokeObjectURL(image.dataset.objectUrl);
    delete image.dataset.objectUrl;
    image.removeAttribute('src');
    image.hidden = true;
  }

  async load() {
    const context = this.view;
    if (!this.current(context) || this.loading || this.saving) return;
    this.loading = true;
    this.renderControls();
    this.setStatus('クローゼットを読み込み中…');
    try {
      const snapshot = await this.api.closet(context.room);
      if (!this.current(context)) return;
      if (snapshot.room_id !== context.room) throw new Error('room mismatch');
      this.snapshot = snapshot;
      this.target = this.target === 'user' ? 'user' : 'persona';
      this.useSnapshotDraft();
      this.render();
      this.setStatus('保存済みのクローゼットを読み込みました。');
    } catch (error) {
      if (this.current(context)) this.setStatus(error?.apiMessage || 'クローゼットを取得できませんでした。');
    } finally {
      if (this.current(context)) {
        this.loading = false;
        this.renderItems();
        this.renderControls();
      }
    }
  }

  useSnapshotDraft() {
    const profile = this.profile();
    const current = profile?.current || {};
    this.wornDraft = [...(current.worn || [])];
    this.noteDraft = text(current.note);
    if (this.note) this.note.value = this.noteDraft;
    if (this.scope && this.snapshot && this.target === 'user') this.scope.value = this.snapshot.user_scope === 'common' ? 'common' : 'room';
  }

  loadTargetDraft() {
    const profile = this.profile();
    const current = profile?.current || {};
    this.wornDraft = [...(current.worn || [])];
    this.noteDraft = text(current.note);
    if (this.note) this.note.value = this.noteDraft;
  }

  profile() {
    if (!this.snapshot) return null;
    return this.target === 'user' ? this.snapshot.user : this.snapshot.persona;
  }

  items() {
    return this.profile()?.items || [];
  }

  render() {
    if (!this.root) return;
    this.root.querySelectorAll('[data-closet-target]').forEach(button => {
      const selected = button.dataset.closetTarget === this.target;
      button.toggleAttribute('aria-current', selected);
      button.classList.toggle('is-selected', selected);
    });
    if (this.scope) {
      this.scope.hidden = this.target !== 'user';
      if (this.target === 'user' && this.snapshot) this.scope.value = this.snapshot.user_scope === 'common' ? 'common' : 'room';
    }
    this.renderItems();
    this.renderMirror();
    this.renderReferences();
    this.renderControls();
  }

  renderItems() {
    const list = this.root.querySelector('[data-closet-items]');
    if (!list) return;
    list.replaceChildren();
    const worn = new Set(this.wornDraft);
    const items = this.items();
    if (!items.length) {
      const empty = document.createElement('p');
      empty.textContent = this.profile()?.enabled === false ? 'このクローゼットは未設定です。' : '登録された服やアクセサリーはありません。';
      list.append(empty);
      return;
    }
    for (const item of items) {
      const card = document.createElement('article');
      card.className = 'closet-item';
      card.dataset.closetId = item.id;
      const heading = document.createElement('h3');
      heading.textContent = item.name || '名称未設定';
      const meta = document.createElement('small');
      meta.textContent = worn.has(item.id) ? `${item.part || 'その他'} · 着用中` : item.part || 'その他';
      const description = document.createElement('p');
      description.textContent = item.description || '説明なし';
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'secondary-button';
      button.textContent = worn.has(item.id) ? '取り外す' : '着用する';
      button.disabled = this.loading || this.saving || !this.profile()?.enabled;
      button.addEventListener('click', () => this.toggleItem(item.id));
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'danger-button';
      remove.textContent = '削除';
      remove.disabled = this.loading || this.saving;
      remove.onclick = () => {
        if (window.confirm(`「${item.name}」をクローゼットから削除しますか？`)) this.changeAssets('delete', {item_id:item.id});
      };
      card.append(heading, meta, description, button, remove);
      list.append(card);
    }
  }

  renderMirror() {
    const image = this.root.querySelector('[data-closet-mirror]');
    const empty = this.root.querySelector('[data-closet-mirror-empty]');
    if (!image) return;
    this.abortImages();
    const path = text(this.profile()?.current?.appearance_image);
    const targetAtStart = this.target;
    const view = this.view;
    if (!path) {
      image.hidden = true;
      if (empty) { empty.hidden = false; empty.textContent = '保存済みの現在の姿はありません。'; }
      return;
    }
    if (empty) empty.hidden = true;
    const request = new AbortController();
    this.imageRequests.set('mirror', request);
    this.api.closetImage(this.snapshot.room_id, path, request.signal).then(blob => {
      if (request.signal.aborted || !this.current(view) || this.target !== targetAtStart
        || text(this.profile()?.current?.appearance_image) !== path) return;
      if (image.dataset.objectUrl) URL.revokeObjectURL(image.dataset.objectUrl);
      image.dataset.objectUrl = URL.createObjectURL(blob);
      image.src = image.dataset.objectUrl;
      image.hidden = false;
    }).catch(() => {
      if (!request.signal.aborted && empty) { image.hidden = true; empty.hidden = false; empty.textContent = '姿見画像を表示できません。'; }
    }).finally(() => { if (this.imageRequests.get('mirror') === request) this.imageRequests.delete('mirror'); });
  }

  renderReferences() {
    const host = this.root.querySelector('[data-closet-references]');
    host.replaceChildren();
    const view = this.view;
    const target = this.target;
    for (const [index, path] of (this.profile()?.base?.reference_images || []).entries()) {
      const row = document.createElement('div');
      const image = document.createElement('img');
      image.alt = `参照画像 ${index + 1}`;
      const controller = new AbortController();
      this.imageRequests.set('reference:' + index, controller);
      this.api.closetImage(view.room, path, controller.signal).then(blob => {
        if (!this.current(view) || controller.signal.aborted || target !== this.target) return;
        image.dataset.objectUrl = URL.createObjectURL(blob);
        image.src = image.dataset.objectUrl;
      }).catch(() => {});
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'danger-button';
      remove.textContent = `参照画像 ${index + 1} を削除`;
      remove.onclick = () => {
        if (window.confirm('この参照画像を削除しますか？')) this.changeAssets('reference_delete', {path});
      };
      row.append(image, remove);
      host.append(row);
    }
  }

  async changeAssets(operation, fields = {}) {
    const view = this.view;
    if (!this.current(view) || !this.snapshot || this.loading || this.saving) return;
    if (operation === 'mirror' && !window.confirm('外見の設定と参照画像を、設定済みの画像生成先に送信します。生成しますか？')) return;
    const field = key => this.root.querySelector(`[data-closet-${key}]`);
    const photo = operation === 'add' ? field('photo') : operation === 'reference_add' ? field('reference') : null;
    if (operation === 'add') {
      fields = {name:field('name').value.trim(), part:field('part').value, description:field('description').value};
      if (!fields.name) { this.setStatus('服の名前を入力してください。'); return; }
    }
    if (operation === 'reference_add' && !photo.files[0]) { this.setStatus('参照画像を選択してください。'); return; }
    const previous = this.profile().current;
    const draft = {note:this.noteDraft, worn:[...this.wornDraft]};
    this.saving = true;
    this.renderItems();
    this.renderControls();
    this.setStatus(operation === 'mirror' ? '姿見を生成中…' : '保存中…');
    try {
      if (photo?.files[0]) fields.path = (await this.api.uploadChatImage(view.room, photo.files[0])).attachment_id;
      if (!this.current(view)) return;
      const snapshot = await this.api.manageClosetAsset(view.room, {operation, target:this.target,
        revision:this.snapshot.revision, ...fields});
      if (!this.current(view) || snapshot.room_id !== view.room) return;
      this.snapshot = snapshot;
      this.useSnapshotDraft();
      if (draft.note !== text(previous.note)) this.note.value = this.noteDraft = draft.note;
      if (JSON.stringify(draft.worn) !== JSON.stringify(previous.worn || [])) {
        const valid = new Set(this.items().map(item => item.id));
        this.wornDraft = draft.worn.filter(id => valid.has(id));
      }
      if (photo) photo.value = '';
      if (operation === 'add') field('name').value = field('description').value = '';
      this.render();
      this.setStatus('保存しました。');
    } catch (error) {
      if (this.current(view)) this.setStatus(error.apiMessage || '保存できませんでした。入力を保持しています。');
    } finally {
      if (this.current(view)) {
        this.saving = false;
        this.renderItems();
        this.renderControls();
      }
    }
  }

  renderControls() {
    this.root.querySelectorAll('[data-closet-operation]').forEach(button => {
      button.disabled = this.loading || this.saving || !this.snapshot;
    });
    const save = this.root?.querySelector('[data-closet-save]');
    if (save) save.disabled = this.loading || this.saving || !this.profile()?.enabled;
    this.note.disabled = this.loading || this.saving || !this.profile()?.enabled;
    if (this.scope) this.scope.disabled = this.loading || this.saving || !this.snapshot;
  }

  toggleItem(id) {
    if (this.loading || this.saving || !this.snapshot) return;
    const index = this.wornDraft.indexOf(id);
    if (index >= 0) this.wornDraft.splice(index, 1);
    else this.wornDraft.push(id);
    this.renderItems();
    this.setStatus('着用内容を調整しました。保存すると反映されます。');
  }

  async changeScope() {
    if (!this.snapshot || this.target !== 'user' || !this.scope || this.saving) return;
    const view = this.view;
    const useCommon = this.scope.value === 'common';
    this.saving = true;
    this.renderControls();
    try {
      const next = await this.api.closetScope(view.room, {use_common: useCommon, revision: this.snapshot.revision});
      if (!this.current(view) || next.room_id !== view.room) return;
      this.snapshot = next;
      this.useSnapshotDraft();
      this.render();
      this.setStatus(useCommon ? '共通の装いを使う設定にしました。' : 'このルーム専用の装いを使う設定にしました。');
    } catch (error) {
      if (!this.current(view)) return;
      this.setStatus(error?.apiMessage || '適用元の切替に失敗しました。');
      this.scope.value = this.snapshot.user_scope === 'common' ? 'common' : 'room';
    } finally {
      if (!this.current(view)) return;
      this.saving = false;
      this.renderItems();
      this.renderControls();
    }
  }

  async save() {
    if (!this.snapshot || this.saving) return;
    const view = this.view;
    if (!this.profile()?.enabled || this.loading) return;
    this.saving = true;
    const draft = {note: this.note?.value ?? this.noteDraft, worn_ids: [...this.wornDraft]};
    this.noteDraft = draft.note;
    this.setStatus('装いを保存中…');
    this.renderControls();
    try {
      const body = {
        target: this.target,
        ...draft,
        revision: this.snapshot.revision,
        ...(this.target === 'user' ? {scope: this.snapshot.user_scope} : {}),
      };
      const next = await this.api.closetOutfit(view.room, body);
      if (!this.current(view) || next.room_id !== view.room) return;
      this.snapshot = next;
      this.useSnapshotDraft();
      this.render();
      this.setStatus('装いを保存しました。');
    } catch (error) {
      if (!this.current(view)) return;
      // 競合時は入力内容を消さず、ユーザーが再読込して選択し直せるようにする。
      this.noteDraft = draft.note;
      this.wornDraft = draft.worn_ids;
      if (this.note) this.note.value = draft.note;
      this.setStatus(error?.apiMessage || (error?.status === 409 ? '別の画面で更新されています。入力内容を保持しています。' : '装いを保存できませんでした。入力内容を保持しています。'));
    } finally {
      if (!this.current(view)) return;
      this.saving = false;
      this.renderItems();
      this.renderControls();
    }
  }

  setStatus(message) {
    const status = this.root?.querySelector('[data-closet-status]');
    if (status) status.textContent = message;
  }
}
