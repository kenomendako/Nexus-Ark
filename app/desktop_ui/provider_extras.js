const GROUP_LABELS = {
  ai: '追加AIプロバイダ',
  media: '音声・画像・Web検索',
  notify: '通知サービス',
};

const PERIOD_LABELS = {
  today: '今日',
  week: '過去7日',
  month: '今月',
};

const SOURCE_LABELS = {
  chat: '通常会話',
  autonomous: '自律行動',
  internal: '内部処理',
  delegation: '委任タスク',
  image: '画像生成',
  travel: 'おでかけ/Lite',
};

function fmtUsd(value) {
  const num = Number(value || 0);
  return `$${num.toFixed(4)}`;
}

function fmtInt(value) {
  return Number(value || 0).toLocaleString('ja-JP');
}

export class ProviderExtrasView {
  constructor({api, epoch, connected, host}) {
    Object.assign(this, {api, epoch, connected});
    this.usagePeriod = 'today';
    this.usageData = null;
    this.vertexData = null;
    this.keysData = null;
    this.editingKey = null;
    this.root = document.createElement('div');
    this.root.className = 'provider-extras-root';
    this.root.innerHTML = `
      <section class="settings-card" id="vertex-connection-card" aria-label="Vertex AI 接続設定">
        <h3>Vertex AI 接続設定</h3>
        <p class="setting-description">Google Cloud Vertex AI の認証方式・Project ID・Location・Vertex APIキーを管理します。</p>
        <fieldset id="vertex-fields" class="room-write-fields" disabled>
          <label>認証方式
            <select id="vertex-auth-mode">
              <option value="adc">ADC（Google Cloud 認証情報）</option>
              <option value="api_key">Vertex APIキー</option>
            </select>
          </label>
          <label>Project ID
            <input type="text" id="vertex-project" maxlength="200" placeholder="my-gcp-project">
          </label>
          <label>Location
            <input type="text" id="vertex-location" maxlength="120" value="global" placeholder="global">
          </label>
          <label id="vertex-apikey-row">Vertex APIキー（<span id="vertex-key-badge">未登録</span>）
            <input type="password" id="vertex-api-key" maxlength="4096" autocomplete="off" spellcheck="false" placeholder="差し替える場合のみ入力">
          </label>
          <label><input type="checkbox" id="vertex-activate"> 保存と同時に共通プロバイダを Vertex AI に切り替える</label>
        </fieldset>
        <p id="vertex-status" role="status"></p>
        <div class="room-control-actions">
          <button type="button" id="vertex-save" class="primary-button" disabled>Vertex設定を保存</button>
          <button type="button" id="vertex-clear-key" class="danger-button" disabled>Vertexキーを削除</button>
        </div>
      </section>

      <section class="settings-card" id="service-keys-card" aria-label="追加プロバイダ・外部サービスキー">
        <h3>追加プロバイダ・外部サービスキー</h3>
        <p id="service-keys-status" role="status"></p>
        <div id="service-keys-groups"></div>
        <dialog id="service-key-dialog" class="room-control-dialog" aria-labelledby="service-key-dialog-title">
          <form method="dialog" class="dialog-heading">
            <h2 id="service-key-dialog-title">キーを登録</h2>
            <button type="submit" class="text-button">閉じる</button>
          </form>
          <form id="service-key-form" autocomplete="off">
            <fieldset class="room-write-fields">
              <label id="service-key-input-label">値
                <input type="password" id="service-key-input" maxlength="4096" autocomplete="off" spellcheck="false" required>
              </label>
            </fieldset>
            <p id="service-key-dialog-status" role="status"></p>
            <div class="room-control-actions">
              <button type="submit" id="service-key-submit" class="primary-button">保存する</button>
            </div>
          </form>
        </dialog>
      </section>

      <section class="settings-card" id="api-usage-card" aria-label="API使用量・コスト概算">
        <h3>API使用量・コスト概算</h3>
        <div class="settings-scope" role="group" aria-label="集計期間">
          <button type="button" data-usage-period="today" class="active" aria-pressed="true">今日</button>
          <button type="button" data-usage-period="week" aria-pressed="false">過去7日</button>
          <button type="button" data-usage-period="month" aria-pressed="false">今月</button>
          <button type="button" id="api-usage-refresh" class="secondary-button">更新</button>
        </div>
        <p id="api-usage-status" role="status"></p>
        <div id="api-usage-summary"></div>
      </section>
    `;
    host.append(this.root);
    this.q = sel => this.root.querySelector(sel);

    this.q('#vertex-save').onclick = () => void this.saveVertex(false);
    this.q('#vertex-clear-key').onclick = () => void this.saveVertex(true);

    this.dialog = this.q('#service-key-dialog');
    this.dialog.addEventListener('close', () => { this.q('#service-key-input').value = ''; });
    this.q('#service-key-form').onsubmit = event => { event.preventDefault(); void this.submitServiceKey(); };

    for (const btn of this.root.querySelectorAll('[data-usage-period]')) {
      btn.onclick = () => {
        this.usagePeriod = btn.dataset.usagePeriod;
        this.renderUsage();
      };
    }
    this.q('#api-usage-refresh').onclick = () => void this.loadUsage();
  }

  reset() {
    this.vertexData = null;
    this.keysData = null;
    this.usageData = null;
    this.q('#vertex-fields').disabled = true;
    this.q('#vertex-save').disabled = true;
    this.q('#vertex-clear-key').disabled = true;
    this.q('#vertex-api-key').value = '';
    this.q('#service-keys-groups').replaceChildren();
    this.q('#api-usage-summary').replaceChildren();
    for (const id of ['vertex-status', 'service-keys-status', 'api-usage-status']) {
      this.q('#' + id).textContent = '';
    }
  }

  async load() {
    if (!this.connected()) return;
    const epoch = this.epoch();
    try {
      const [vertex, keys, usage] = await Promise.all([
        this.api.vertexConnection(),
        this.api.serviceKeys(),
        this.api.apiUsage(),
      ]);
      if (epoch !== this.epoch()) return;
      this.vertexData = vertex;
      this.keysData = keys;
      this.usageData = usage;
      this.renderVertex();
      this.renderServiceKeys();
      this.renderUsage();
    } catch (error) {
      if (epoch !== this.epoch()) return;
      this.q('#vertex-status').textContent = error.apiMessage || '追加接続情報を取得できませんでした。';
    }
  }

  async loadUsage() {
    if (!this.connected()) return;
    const status = this.q('#api-usage-status');
    status.textContent = '集計中…';
    try {
      this.usageData = await this.api.apiUsage();
      this.renderUsage();
      status.textContent = '';
    } catch (error) {
      status.textContent = error.apiMessage || '使用量を取得できませんでした。';
    }
  }

  renderVertex() {
    const v = this.vertexData;
    if (!v) return;
    this.q('#vertex-auth-mode').value = v.auth_mode || 'adc';
    this.q('#vertex-project').value = v.project || '';
    this.q('#vertex-location').value = v.location || 'global';
    this.q('#vertex-key-badge').textContent = v.api_key_registered ? '登録済み' : '未登録';
    this.q('#vertex-api-key').value = '';
    this.q('#vertex-activate').checked = v.backend === 'vertex';
    this.q('#vertex-fields').disabled = false;
    this.q('#vertex-save').disabled = false;
    this.q('#vertex-clear-key').disabled = !v.api_key_registered;
  }

  async saveVertex(clearKey) {
    if (clearKey && !confirm('登録済みの Vertex APIキーを削除しますか？')) return;
    const status = this.q('#vertex-status');
    this.q('#vertex-save').disabled = true;
    status.textContent = '保存中…';
    try {
      const payload = {
        auth_mode: this.q('#vertex-auth-mode').value,
        project: this.q('#vertex-project').value.trim(),
        location: this.q('#vertex-location').value.trim() || 'global',
        api_key: clearKey ? null : (this.q('#vertex-api-key').value.trim() || null),
        clear_api_key: clearKey,
        activate_vertex: this.q('#vertex-activate').checked,
      };
      this.vertexData = await this.api.saveVertexConnection(payload);
      this.renderVertex();
      status.textContent = clearKey ? 'Vertex APIキーを削除しました。' : 'Vertex AI 接続設定を保存しました。';
    } catch (error) {
      status.textContent = error.apiMessage || 'Vertex AI 接続設定を保存できませんでした。';
    } finally {
      this.q('#vertex-save').disabled = false;
    }
  }

  renderServiceKeys(message = '') {
    this.q('#service-keys-status').textContent = message;
    const container = this.q('#service-keys-groups');
    const keys = this.keysData?.keys || [];
    const sections = [];
    for (const [group, label] of Object.entries(GROUP_LABELS)) {
      const rows = keys.filter(item => item.group === group);
      if (!rows.length) continue;
      const box = document.createElement('div');
      box.className = 'service-key-group';
      const h4 = document.createElement('h4');
      h4.textContent = label;
      const list = document.createElement('ul');
      list.className = 'gemini-key-list';
      for (const row of rows) {
        const li = document.createElement('li');
        const title = document.createElement('strong');
        title.textContent = row.label;
        const badge = document.createElement('span');
        badge.textContent = row.registered ? '登録済み' : '未登録';
        const actions = document.createElement('div');
        actions.className = 'room-control-actions';
        const editBtn = document.createElement('button');
        editBtn.type = 'button';
        editBtn.className = 'secondary-button';
        editBtn.textContent = row.registered ? '差し替え' : '登録';
        editBtn.onclick = () => this.openServiceKeyDialog(row);
        actions.append(editBtn);
        if (row.registered) {
          const delBtn = document.createElement('button');
          delBtn.type = 'button';
          delBtn.className = 'danger-button';
          delBtn.textContent = '削除';
          delBtn.onclick = () => void this.clearServiceKey(row);
          actions.append(delBtn);
        }
        li.append(title, badge, actions);
        list.append(li);
      }
      box.append(h4, list);
      sections.push(box);
    }
    container.replaceChildren(...sections);
  }

  openServiceKeyDialog(row) {
    this.editingKey = row;
    this.q('#service-key-dialog-title').textContent = `${row.label} の設定`;
    const input = this.q('#service-key-input');
    input.type = row.id === 'notification_webhook_url' ? 'url' : 'password';
    input.placeholder = row.placeholder || '';
    input.value = '';
    this.q('#service-key-dialog-status').textContent = '';
    this.dialog.showModal();
    input.focus();
  }

  async submitServiceKey() {
    if (!this.editingKey) return;
    const status = this.q('#service-key-dialog-status');
    const btn = this.q('#service-key-submit');
    btn.disabled = true;
    status.textContent = '保存中…';
    try {
      this.keysData = await this.api.saveServiceKey({
        key_id: this.editingKey.id,
        value: this.q('#service-key-input').value.trim(),
        clear: false,
      });
      this.dialog.close();
      this.renderServiceKeys(`${this.editingKey.label} を保存しました。`);
    } catch (error) {
      status.textContent = error.apiMessage || '保存できませんでした。';
    } finally {
      btn.disabled = false;
    }
  }

  async clearServiceKey(row) {
    if (!confirm(`「${row.label}」の登録を削除しますか？`)) return;
    try {
      this.keysData = await this.api.saveServiceKey({key_id: row.id, clear: true});
      this.renderServiceKeys(`${row.label} を削除しました。`);
    } catch (error) {
      this.q('#service-keys-status').textContent = error.apiMessage || '削除できませんでした。';
    }
  }

  renderUsage() {
    for (const btn of this.root.querySelectorAll('[data-usage-period]')) {
      const active = btn.dataset.usagePeriod === this.usagePeriod;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', String(active));
    }
    const container = this.q('#api-usage-summary');
    const data = this.usageData?.[this.usagePeriod];
    if (!data) {
      container.replaceChildren();
      return;
    }
    const summaryHtml = `
      <dl class="management-values api-usage-metrics">
        <div><dt>期間 (${PERIOD_LABELS[this.usagePeriod]})</dt><dd>${data.period_label || '-'}</dd></div>
        <div><dt>合計概算コスト</dt><dd>${fmtUsd(data.total_cost)}（有料 ${fmtUsd(data.total_cost_paid)} / 無料枠相当 ${fmtUsd(data.total_cost_free)}）</dd></div>
        <div><dt>キャッシュ節約額</dt><dd>${fmtUsd(data.total_savings)}</dd></div>
        <div><dt>リクエスト数</dt><dd>${fmtInt(data.count)}回${data.unknown_price_count ? `（単価不明 ${data.unknown_price_count}件）` : ''}</dd></div>
        <div><dt>トークン内訳</dt><dd>入力 ${fmtInt(data.total_prompt_tokens)} / 出力 ${fmtInt(data.total_completion_tokens)} / 推論 ${fmtInt(data.total_reasoning_tokens)} / キャッシュ読取 ${fmtInt(data.total_cache_read_tokens)}</dd></div>
      </dl>
    `;
    container.innerHTML = summaryHtml;

    const sources = Object.entries(data.by_source || {});
    if (sources.length) {
      const list = document.createElement('ul');
      list.className = 'api-usage-breakdown';
      for (const [src, row] of sources) {
        const li = document.createElement('li');
        li.textContent = `${SOURCE_LABELS[src] || src}: ${fmtUsd(row.cost)}（${fmtInt(row.count)}回）`;
        list.append(li);
      }
      container.append(list);
    }
    const models = Object.entries(data.by_model || {});
    if (models.length) {
      const h4 = document.createElement('h4');
      h4.textContent = 'モデル別（有料キー利用分）';
      const list = document.createElement('ul');
      list.className = 'api-usage-breakdown';
      for (const [model, row] of models) {
        const li = document.createElement('li');
        li.textContent = `${model} (${row.provider}): ${fmtUsd(row.cost)} / 節約 ${fmtUsd(row.savings)}（${fmtInt(row.count)}回）`;
        list.append(li);
      }
      container.append(h4, list);
    }
  }
}
