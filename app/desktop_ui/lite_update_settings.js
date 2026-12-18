const URL = '/api/v1/desktop/lite-update';
const BUSY = new Set(['checking','applying','verifying','authenticating']);
const ACTION_LABEL = {
  apply:'スマホ版Liteも更新',
  resume:'結果確認を再開',
  reauthenticate:'Cloudflare管理認証を再接続',
};

export class LiteUpdateSettings {
  constructor({api, root, room}) {
    Object.assign(this,{api,root,room});
    root.innerHTML = `
      <h3>スマホ版Liteのアップデート</h3>
      <dl class="management-values">
        <dt>接続先</dt><dd id="lite-update-worker">—</dd>
        <dt>保存領域</dt><dd id="lite-update-database">—</dd>
        <dt>現在配信中</dt><dd id="lite-update-current">未確認</dd>
        <dt>更新先</dt><dd id="lite-update-target">未確認</dd>
      </dl>
      <p id="lite-update-status" role="status"></p>
      <div class="management-actions">
        <button type="button" class="secondary-button" id="lite-update-check">Liteの更新を確認</button>
        <button type="button" class="primary-button" id="lite-update-action" hidden></button>
      </div>`;
    for (const id of ['worker','database','current','target','status','check','action']) {
      this[id + 'Node'] = root.querySelector('#lite-update-' + id);
    }
    this.checkNode.onclick = () => this.request('check', {room_id:this.room() || ''});
    this.actionNode.onclick = () => this.confirmAction();
    this.reset();
  }

  reset() {
    clearTimeout(this.timer);
    this.generation = (this.generation || 0) + 1;
    this.snapshot = null;
    this.working = false;
    this.waitingForResult = false;
    this.error = '';
    this.render();
  }

  open() {
    if (this.api.token && !this.working) void this.probe();
    else this.render();
  }

  render() {
    const {offer, phase, message, action, core_update_required} = this.snapshot || {};
    const waiting = BUSY.has(phase) || this.working || this.waitingForResult;
    this.workerNode.textContent = offer?.worker_url || '—';
    this.databaseNode.textContent = offer?.database_name || '—';
    this.currentNode.textContent = offer?.remote_ui_build || '未確認';
    this.targetNode.textContent = offer?.ui_build || '未確認';
    this.checkNode.disabled = !this.api.token || waiting;
    this.actionNode.hidden = !ACTION_LABEL[action] || waiting || core_update_required;
    this.actionNode.className = action === 'apply'
      ? 'primary-button'
      : action === 'reauthenticate'
        ? 'soft-button'
        : action === 'resume'
          ? 'secondary-button'
          : 'primary-button';
    this.actionNode.textContent = ACTION_LABEL[action] || '';
    this.actionNode.disabled = waiting || !this.api.token;
    const guidance = core_update_required ? 'このLiteに対応する本体の更新が先に必要です。「本体のアップデート」を確認してください。'
      : offer?.reason || '';
    this.statusNode.textContent = this.error || [message,guidance].filter(Boolean).join(' ');
  }

  confirmAction() {
    const {action, offer, offer_id} = this.snapshot || {};
    if (this.actionNode.disabled || !action || !offer_id) return;
    const title = {
      apply:'この接続先のスマホ版Liteを更新しますか？',
      resume:'反映済みの結果の確認を再開しますか？',
      reauthenticate:'Cloudflare管理認証を再接続しますか？',
    }[action];
    const guidance = {
      apply:'この接続先の復旧点を取得してから反映します。',
      resume:'クラウドへの公開は繰り返しません。',
      reauthenticate:'必要な場合は本体側でCloudflare公式画面が開きます。同じ管理アカウントで接続を許可してください。',
    }[action];
    if (!confirm(`${title}\n\n接続先 ${offer.worker_url}\n保存領域 ${offer.database_name}\n更新先 ${offer.ui_build}\n\n${guidance}`)) return;
    void this.request('operations', {offer_id, action, confirmed:true});
  }

  async request(path, body) {
    if (this.working || !this.api.token) return;
    const generation = ++this.generation;
    this.working = true;
    this.error = path === 'check' ? 'スマホ版Liteの更新を確認中…' : '操作を受け付けています…';
    this.render();
    try {
      const value = await this.api.get(URL + '/' + path, {method:'POST',body:JSON.stringify(body),timeoutMs:45000});
      if (generation !== this.generation) return;
      this.snapshot = value;
      this.error = '';
    } catch (error) {
      if (generation !== this.generation) return;
      this.waitingForResult = path === 'operations' && (!error.status || error.status >= 500);
      this.error = error.apiMessage || (this.waitingForResult
        ? '接続が途切れました。操作を再送せず、状態を確認しています…'
        : '通信結果を確認できませんでした。');
    } finally {
      if (generation === this.generation) {
        this.working = false;
        this.render();
        this.schedule();
      }
    }
  }

  schedule() {
    clearTimeout(this.timer);
    if (BUSY.has(this.snapshot?.phase) || this.waitingForResult) {
      this.timer = setTimeout(() => this.probe(), 1800);
    }
  }

  async probe() {
    if (!this.api.token || this.probing || this.working) return;
    this.probing = true;
    const generation = this.generation;
    try {
      const value = await this.api.get(URL,{timeoutMs:8000});
      if (generation !== this.generation) return;
      if (this.waitingForResult && value.offer_id === this.snapshot?.offer_id && value.phase === 'checked') {
        this.error = '操作の受付を確認できませんでした。Liteの更新状況を確認し直してください。';
        this.snapshot = null;
      } else {
        this.snapshot = value;
        this.error = '';
      }
      this.waitingForResult = false;
    } catch (error) {
      if (generation === this.generation) {
        this.error = 'Liteの操作状態を取得できませんでした。';
        if (error.status === 401 || error.status === 403) {
          this.waitingForResult = false;
          this.snapshot = null;
        }
      }
    } finally {
      this.probing = false;
      if (generation === this.generation) {
        this.render();
        this.schedule();
      }
    }
  }
}
