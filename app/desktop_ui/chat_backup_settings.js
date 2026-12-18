export class ChatBackupSettings {
  constructor({root, api, context, restored}) {
    Object.assign(this, {root, api, context, restored});
    root.innerHTML = `
      <h3>会話ログのバックアップ・復元</h3>
      <p id="chat-backup-room"></p>
      <p>バックアップと復元は月ごとの会話ログが対象です。</p>
      <div class="management-actions">
        <button type="button" id="chat-backup-create" class="primary-button">今すぐバックアップ</button>
        <button type="button" id="chat-backup-refresh" class="secondary-button">一覧を更新</button>
      </div>
      <label class="settings-field">バックアップ一覧 <select id="chat-backup-choice"></select></label>
      <button type="button" id="chat-backup-preview" class="secondary-button">復元する</button>
      <p role="status" id="chat-backup-status"></p>
      <dialog id="chat-backup-dialog" class="room-control-dialog" aria-labelledby="chat-backup-confirm-title">
        <h3 id="chat-backup-confirm-title">会話ログを復元</h3>
        <p id="chat-backup-scope"></p>
        <p>復元直前の会話ログもバックアップします。</p>
        <div class="management-actions">
          <button type="button" id="chat-backup-confirm" class="danger-button">この時点に復元する</button>
          <button type="button" id="chat-backup-cancel" class="secondary-button">キャンセル</button>
        </div>
      </dialog>`;
    for (const id of ['room','create','refresh','choice','preview','status','dialog','scope','confirm','cancel']) {
      this[id] = root.querySelector('#chat-backup-' + id);
    }
    this.refresh.onclick = () => this.open(true);
    this.create.onclick = () => this.run('create');
    this.preview.onclick = () => this.run('preview');
    this.choice.onchange = () => this.controls();
    this.confirm.onclick = () => {
      this.dialog.close();
      this.run('restore', this.pending);
    };
    this.cancel.onclick = () => this.dialog.close();
    this.controls();
  }

  controls() {
    this.refresh.disabled = this.create.disabled = !this.view || Boolean(this.view.busy);
    this.choice.disabled = this.preview.disabled = this.refresh.disabled || !this.view?.snapshot?.backups?.length;
  }

  open(force = false) {
    const context = this.context();
    if (!force && context && this.view?.room === context.room && this.view.epoch === context.epoch) return;
    this.reset();
    if (!context) {
      this.status.textContent = 'ルームを選択してください。';
      return;
    }
    this.view = context;
    this.room.textContent = context.name;
    void this.run('list');
  }

  reset() {
    this.view = null;
    this.pending = null;
    this.room.textContent = '';
    this.status.textContent = '';
    this.choice.replaceChildren();
    if (this.dialog.open) this.dialog.close();
    this.controls();
  }

  current(view) {
    const context = this.context();
    return Boolean(view && this.view === view && view.room === context?.room && view.epoch === context.epoch);
  }

  format(row) {
    return `${row.created_at.replace('T', ' ')}（${row.month}${row.before_restore ? '・復元直前' : ''}）`;
  }

  render(snapshot, selected) {
    this.view.snapshot = snapshot;
    this.choice.replaceChildren(...snapshot.backups.map(row => new Option(this.format(row), row.backup_id)));
    if (snapshot.backups.some(row => row.backup_id === selected)) this.choice.value = selected;
  }

  async run(action, pending) {
    const view = this.view;
    if (!this.current(view) || view.busy || (action === 'restore' && !pending)) return;
    const backup = this.choice.value;
    if (action === 'preview' && !backup) return;
    view.busy = true;
    this.controls();
    const base = this.api.roomPath(view.room, 'chat/backups');
    const flags = {
      create: {method:'POST'},
      restore: {method:'POST', body:JSON.stringify({backup_id:pending?.backup_id,
        log_revision:pending?.log_revision, backup_revision:pending?.backup_revision, confirmed:true})},
    };
    const suffix = action === 'preview' ? '/preview?' + new URLSearchParams({backup_id:backup})
      : action === 'restore' ? '/restore' : '';
    this.status.textContent = {list:'バックアップ一覧を読み込み中…', create:'バックアップ中…',
      preview:'復元範囲を確認中…', restore:'会話ログを復元中…'}[action];
    try {
      const result = await this.api.get(base + suffix, {timeoutMs:30000, ...flags[action]});
      if (result.room_id !== view.room) throw new Error('room mismatch');
      if (action === 'restore') {
        const verified = await this.restored(view.room, view.epoch);
        if (this.current(view)) {
          this.render(result, result.before_restore.backup_id);
          const lead = verified ? '復元しました。会話履歴を読み直しました。' : '復元しました。会話履歴は接続後に読み直せます。';
          this.status.textContent = lead + ' 会話の検索索引は完全再構築まで保留します。';
        }
      } else if (!this.current(view)) return;
      else if (action === 'preview') {
        this.pending = result;
        this.scope.textContent = `「${view.name}」の ${result.month} の会話を、${result.created_at.replace('T', ' ')} の状態へ戻します。`;
        this.status.textContent = '';
        this.dialog.showModal();
        this.cancel.focus();
      } else {
        this.render(result, backup);
        this.status.textContent = action === 'create'
          ? result.created ? 'バックアップを作成しました。' : '新しいバックアップは作成されませんでした。一覧を確認してください。'
          : result.backups.length ? '' : 'バックアップはありません。';
      }
    } catch (error) {
      if (this.current(view)) this.status.textContent = error.apiMessage
        || (action === 'restore' ? '復元結果を確認できませんでした。履歴と一覧を読み直してください。' : 'バックアップを取得できませんでした。');
    } finally {
      view.busy = false;
      if (this.current(view)) this.controls();
    }
  }
}
