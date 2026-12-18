import {randomUUID} from './crypto_compat.js';
export const projectLinks = `
  <nav class="project-links" aria-label="Nexus Ark 関連リンク">
    <a href="https://www.nexusark.workers.dev/" target="_blank" rel="noopener noreferrer">公式サイト</a>
    <a href="https://note.com/kenomendako/n/nca5f37a012c0" target="_blank" rel="noopener noreferrer">ご支援のご案内</a>
    <a href="https://note.com/kenomendako/membership" target="_blank" rel="noopener noreferrer">note メンバーシップ</a>
  </nav>`;

const RECEIPT_KEY = 'nexusArk.desktop.system.receipt.v1';
const WAIT_MS = 5 * 60 * 1000;
const ENDPOINT = '/api/v1/desktop/system';
const phrases = {
  downloading: 'アップデートをダウンロード中…',
  applying: 'アップデートを適用中…',
  starting_restart: '本体の再起動を開始しています…',
  waiting: '本体の起動を待っています',
};

export class SystemSettings {
  constructor({api, root, onBack, onReconnect}) {
    Object.assign(this, {api, root, onReconnect});
    root.innerHTML = `
      <button type="button" class="text-button settings-category-back">← 設定の分類へ戻る</button>
      <header class="settings-detail-header"><h2>データ・システム</h2></header>
      <p id="system-status" role="status"></p>
      <button type="button" id="system-reload" class="primary-button" hidden>画面を再読み込み</button>
      <button type="button" id="system-retry-status" class="secondary-button" hidden>起動状態をもう一度確認</button>
      <section class="settings-card">
        <h3>本体のアップデート</h3>
        <p>現在のバージョン <strong id="system-version">未確認</strong></p>
        <details id="system-current-notes" hidden><summary>現在のバージョンのリリースノート</summary><pre></pre></details>
        <div class="management-actions">
          <button id="system-check" type="button" class="secondary-button">更新を確認</button>
          <button id="system-apply" type="button" class="primary-button" hidden>アップデートを適用</button>
        </div>
        <p id="system-target" hidden></p>
        <details id="system-target-notes" hidden><summary>更新先のリリースノート</summary><pre></pre></details>
        <p id="system-notes-missing" hidden>更新先のリリースノートを取得できませんでした。</p>
        <a id="system-notes-link" target="_blank" rel="noopener noreferrer" hidden>公式リリースノートを開く</a>
      </section>
      <section class="settings-card">
        <h3>公式サイトとご支援</h3>
        <p>Nexus Arkは無料で利用でき、支援による機能差はありません。開発を支えてくださる方向けの任意の窓口です。</p>
        ${projectLinks}
      </section>
      <section class="settings-card">
        <h3>再起動</h3>
        <button id="system-restart" type="button" class="danger-button">本体を再起動</button>
      </section>
      <section class="settings-card" id="lite-update-settings"></section>
      <section class="settings-card" id="chat-backup-settings"></section>`;
    const find = id => root.querySelector('#system-' + id);
    this.version = find('version');
    this.currentNotes = find('current-notes');
    this.target = find('target');
    this.targetNotes = find('target-notes');
    this.notesLink = find('notes-link');
    this.notesMissing = find('notes-missing');
    this.checkButton = find('check');
    this.applyButton = find('apply');
    this.restartButton = find('restart');
    this.statusLine = find('status');
    this.reloadButton = find('reload');
    this.reloadButton.onclick = () => location.reload();
    this.retryStatus = find('retry-status');
    this.receipt = this.readReceipt();
    root.querySelector('.settings-category-back').onclick = onBack;
    this.checkButton.onclick = () => this.check();
    this.applyButton.onclick = () => this.start('update');
    this.restartButton.onclick = () => this.start('restart');
    this.retryStatus.onclick = () => {
      this.giveUp = false;
      if (this.receipt) this.saveReceipt({...this.receipt, since:Date.now()});
      void this.probe();
    };
    this.render();
  }

  readReceipt() {
    try {
      const record = JSON.parse(sessionStorage.getItem(RECEIPT_KEY));
      if (record && ['restart', 'update'].includes(record.action) && typeof record.request_id === 'string' &&
          typeof record.boot_id === 'string' && Number.isFinite(record.since)) return record;
    } catch {}
    return null;
  }

  saveReceipt(record) {
    this.receipt = record;
    try {
      if (record) sessionStorage.setItem(RECEIPT_KEY, JSON.stringify(record));
      else sessionStorage.removeItem(RECEIPT_KEY);
    } catch {}
  }

  open() {
    this.backups?.open();
    this.liteUpdate?.open();
    this.systemExtras?.open();
    if (!this.api.token) {
      this.statusLine.textContent = '所有者Tokenで接続してください。';
      return;
    }
    void this.probe();
  }

  setNotes(details, value) {
    details.hidden = !value;
    details.querySelector('pre').textContent = value || '';
  }

  render() {
    const held = this.working || this.receipt;
    this.checkButton.disabled = Boolean(held || !this.snapshot?.can_check);
    this.restartButton.disabled = Boolean(held || !this.snapshot?.can_restart);
    this.applyButton.hidden = !this.offer;
    this.applyButton.disabled = Boolean(held || !this.snapshot?.can_check);
    this.target.hidden = !this.offer;
    this.target.textContent = this.offer ? `更新先 v${this.offer.version}` : '';
    this.setNotes(this.targetNotes, this.offer?.release_notes);
    this.notesMissing.hidden = !this.offer || Boolean(this.offer.release_notes);
    this.notesLink.hidden = this.notesMissing.hidden || !this.offer?.official_channel;
    if (this.offer) this.notesLink.href = 'https://github.com/kenomendako/Nexus-Ark/releases';
    this.retryStatus.hidden = !this.giveUp;
  }

  schedule() {
    clearTimeout(this.timer);
    if (this.receipt && !this.giveUp && this.api.token) this.timer = setTimeout(() => this.probe(), 2000);
  }

  async probe() {
    if (this.probing || !this.api.token) return;
    this.probing = true;
    const token = this.api.token;
    try {
      const status = await this.api.get(ENDPOINT, {timeoutMs:5000});
      if (token !== this.api.token) return;
      const first = !this.snapshot;
      this.snapshot = status;
      this.version.textContent = status.current_version;
      this.setNotes(this.currentNotes, status.release_notes);
      const pending = this.receipt;
      if (pending && status.boot_id !== pending.boot_id) {
        this.saveReceipt(null);
        this.offer = null;
        this.giveUp = false;
        if (pending.action === 'restart') this.statusLine.textContent = `本体が再起動しました。現在 v${status.current_version}`;
        else if (status.current_version === pending.target_version) {
          this.statusLine.textContent = `v${status.current_version} に更新しました。新しい画面を反映するためページを再読み込みしてください。`;
          this.reloadButton.hidden = false;
        }
        else this.statusLine.textContent = `更新先 v${pending.target_version} での起動を確認できませんでした。現在 v${status.current_version}`;
        this.onReconnect();
      } else if (pending) {
        const operation = status.operation;
        if (operation?.request_id === pending.request_id && operation.phase === 'failed') {
          this.statusLine.textContent = operation.message;
          this.saveReceipt(null);
          this.giveUp = false;
        } else if (operation?.request_id === pending.request_id) {
          this.statusLine.textContent = phrases[operation.phase] || phrases.waiting;
        } else {
          this.statusLine.textContent = '本体の操作受付を確認できません。再送せず起動を確認します。';
        }
      } else if (status.operation && phrases[status.operation.phase]) {
        this.saveReceipt({...status.operation, boot_id:status.boot_id, since:Date.now()});
        this.statusLine.textContent = phrases[status.operation.phase];
      } else if (first || this.giveUp) {
        this.statusLine.textContent = status.host_message || '';
        this.giveUp = false;
      }
    } catch (error) {
      if (token !== this.api.token) return;
      this.statusLine.textContent = this.receipt && error.status !== 401 && error.status !== 403
        ? phrases.waiting : '本体の状態を取得できませんでした。接続を確認してください。';
      if (!this.receipt || error.status === 401 || error.status === 403) this.giveUp = true;
    } finally {
      this.probing = false;
      if (this.receipt && Date.now() - this.receipt.since >= WAIT_MS) {
        this.giveUp = true;
        this.statusLine.textContent = '再起動後の接続を確認できませんでした。ランチャーで本体の起動状態を確認してください。';
      }
      this.render();
      this.schedule();
    }
  }

  async check() {
    if (this.checkButton.disabled) return;
    this.working = true;
    this.offer = null;
    this.statusLine.textContent = '更新を確認中…';
    this.reloadButton.hidden = true;
    this.render();
    try {
      const token = this.api.token;
      const result = await this.api.get(ENDPOINT + '/check', {method:'POST', timeoutMs:45000});
      if (token !== this.api.token) return;
      if (result.state === 'available') {
        this.offer = result;
        this.statusLine.textContent = 'アップデートがあります。';
      } else if (result.state === 'no_update') this.statusLine.textContent = '利用できる更新はありません。';
      else if (result.state === 'not_configured') this.statusLine.textContent = '本体の更新先が設定されていません。';
      else this.statusLine.textContent = result.message || '更新を確認できませんでした。';
    } catch (error) {
      this.statusLine.textContent = error.apiMessage || '更新を確認できませんでした。';
    } finally {
      this.working = false;
      this.render();
    }
  }

  async start(action) {
    if ((action === 'update' ? this.applyButton : this.restartButton).disabled) return;
    const target_version = action === 'update' ? this.offer?.version : null;
    const warning = 'ランチャーを経由せず起動している場合は、終了後に手動で起動してください。';
    if (!confirm(action === 'update' ? `本体を v${target_version} に更新しますか？\n${warning}` : `本体を再起動しますか？\n${warning}`)) return;
    const request = {action, target_version, request_id:randomUUID(), boot_id:this.snapshot.boot_id};
    this.saveReceipt({...request, since:Date.now()});
    this.giveUp = false;
    this.statusLine.textContent = phrases[action === 'update' ? 'downloading' : 'starting_restart'];
    this.reloadButton.hidden = true;
    this.offer = null;
    this.render();
    try {
      await this.api.get(ENDPOINT + '/operations', {method:'POST', body:JSON.stringify(request), timeoutMs:5000});
    } catch (error) {
      if (error.status >= 400 && error.status < 500 && error.status !== 408) {
        this.saveReceipt(null);
        this.statusLine.textContent = error.apiMessage || '操作を開始できませんでした。';
      }
    } finally {
      void this.probe();
    }
  }

  reset() {
    this.backups?.reset();
    this.liteUpdate?.reset();
    this.systemExtras?.reset();
    this.snapshot = null;
    this.offer = null;
    this.version.textContent = '未確認';
    this.reloadButton.hidden = true;
    this.setNotes(this.currentNotes, '');
    clearTimeout(this.timer);
    this.render();
  }
}
