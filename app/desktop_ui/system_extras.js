export class SystemExtrasView {
  constructor({api, root, room, epoch}) {
    Object.assign(this, {api, root, room, epoch});
    this.container = document.createElement('div');
    this.container.className = 'system-extras-root';
    this.container.innerHTML = `
      <section class="settings-card" id="system-backup-retention-card" aria-label="バックアップ世代・ログ最適化">
        <h3>バックアップ世代数・定期バックアップ・ログ最適化</h3>
        <fieldset id="system-extras-fields" class="room-write-fields" disabled>
          <label>設定・記憶ファイルのバックアップ保持数（1〜200）
            <input type="number" id="sys-backup-rotation" min="1" max="200" value="10">
          </label>
          <label>会話ログのバックアップ保持数（1〜365）
            <input type="number" id="sys-log-backup-rotation" min="1" max="365" value="30">
          </label>
          <label>定期自動バックアップ間隔
            <select id="sys-periodic-interval">
              <option value="0">無効</option>
              <option value="3600">1時間ごと</option>
              <option value="10800">3時間ごと（既定）</option>
              <option value="21600">6時間ごと</option>
            </select>
          </label>
          <label>音声入力ファイルの保持数（0〜200）
            <input type="number" id="sys-voice-rotation" min="0" max="200" value="10">
          </label>
          <label>月次ログ自動アーカイブ閾値 (MB)
            <input type="number" id="sys-log-threshold" min="1" max="500" value="10">
          </label>
          <label>アーカイブ後の保持サイズ (MB)
            <input type="number" id="sys-log-keep" min="1" max="500" value="5">
          </label>
        </fieldset>
        <div class="room-control-actions">
          <button type="button" id="sys-repair-logs" class="soft-button" disabled>ログ最適化・データ修復を実行</button>
        </div>
        <pre id="sys-repair-report" class="system-repair-report" hidden></pre>
      </section>

      <section class="settings-card" id="system-network-card" aria-label="ネットワーク・API Gateway設定">
        <h3>ネットワーク・API Gateway 設定</h3>
        <p id="sys-gateway-readonly" class="settings-context-note"></p>
        <p id="sys-legacy-note" class="settings-context-note" hidden>問題がある場合は、<a id="sys-legacy-link" target="_blank" rel="noopener noreferrer">旧画面</a>からも操作できます。</p>
        <fieldset id="system-network-fields" class="room-write-fields" disabled>
          <label>起動時に開く画面（次回起動から反映）
            <select id="sys-default-ui">
              <option value="desktop">独自UI（標準・おすすめ）</option>
              <option value="gradio">旧画面（Gradio）</option>
            </select>
          </label>
          <label><input type="checkbox" id="sys-allow-external"> Gradio UI への外部接続（LAN）を許可する（要再起動）</label>
          <label><input type="checkbox" id="sys-rate-limit"> API Gateway のレート制限を有効にする</label>
          <label><input type="checkbox" id="sys-audit"> API Gateway の監査ログを有効にする</label>
          <label><input type="checkbox" id="sys-tailscale-serve"> 起動時に Tailscale Serve を自動開始する</label>
        </fieldset>
        <p id="sys-extras-status" role="status"></p>
        <div class="room-control-actions">
          <button type="button" id="sys-extras-save" class="primary-button" disabled>システム・ネットワーク設定を保存</button>
        </div>
      </section>

      <section class="settings-card" id="chat-display-details-card" aria-label="チャット表示・送信詳細">
        <h3>チャット表示・送信詳細（このルーム）</h3>
        <fieldset id="chat-display-fields" class="room-write-fields" disabled>
          <label><input type="checkbox" id="chat-disp-timestamp"> 会話ログ・送信文脈にタイムスタンプを付与する</label>
          <label><input type="checkbox" id="chat-disp-current-time"> システムプロンプトに現在時刻を伝える</label>
          <label><input type="checkbox" id="chat-disp-common-prompt"> 共通プロンプト（記憶・文脈ルール）を使用する</label>
          <label><input type="checkbox" id="chat-disp-scenery"> 情景描写・現在地システムを有効にする</label>
          <label>表示スタイル
            <select id="chat-disp-style">
              <option value="Chat (Default)">チャット形式（標準）</option>
              <option value="Novel (Text only)">ノベル形式（テキスト中心）</option>
            </select>
          </label>
          <label>行間（Line Height: 1.0〜3.0）
            <input type="number" id="chat-disp-line-height" min="1.0" max="3.0" step="0.1" value="1.6">
          </label>
        </fieldset>
        <p id="chat-disp-status" role="status"></p>
        <div class="room-control-actions">
          <button type="button" id="chat-disp-save" class="primary-button" disabled>チャット表示詳細を保存</button>
        </div>
      </section>
    `;
    root.append(this.container);
    this.q = sel => this.container.querySelector(sel);

    this.q('#sys-extras-save').onclick = () => void this.saveSystemExtras();
    this.q('#sys-repair-logs').onclick = () => void this.repairLogs();
    this.q('#chat-disp-save').onclick = () => void this.saveChatDisplay();
  }

  reset() {
    for (const id of ['system-extras-fields', 'system-network-fields', 'chat-display-fields']) {
      this.q('#' + id).disabled = true;
    }
    for (const id of ['sys-repair-logs', 'sys-extras-save', 'chat-disp-save']) {
      this.q('#' + id).disabled = true;
    }
    this.q('#sys-legacy-note').hidden = true;
    this.q('#sys-extras-status').textContent = '';
    this.q('#chat-disp-status').textContent = '';
    this.q('#sys-repair-report').hidden = true;
  }

  async open() {
    if (!this.api.token) return;
    const epoch = this.epoch();
    const room = this.room();
    try {
      const [sysData, chatData] = await Promise.all([
        this.api.systemExtras(),
        room ? this.api.chatDisplaySettings(room) : Promise.resolve(null),
      ]);
      if (epoch !== this.epoch()) return;
      this.renderSystem(sysData);
      if (chatData && room === this.room()) this.renderChatDisplay(chatData);
    } catch (error) {
      if (epoch !== this.epoch()) return;
      this.q('#sys-extras-status').textContent = error.apiMessage || 'システム詳細設定を取得できませんでした。';
    }
  }

  renderSystem(data) {
    const b = data.backup || {};
    const l = data.logs || {};
    const n = data.network || {};
    const gw = n.gateway_readonly || {};

    this.q('#sys-backup-rotation').value = b.backup_rotation_count ?? 10;
    this.q('#sys-log-backup-rotation').value = b.log_backup_rotation_count ?? 30;
    const interval = String(b.periodic_backup_interval ?? 10800);
    const sel = this.q('#sys-periodic-interval');
    if ([...sel.options].some(o => o.value === interval)) sel.value = interval;
    this.q('#sys-voice-rotation').value = b.voice_input_audio_rotation_count ?? 10;
    this.q('#sys-log-threshold').value = l.log_archive_threshold_mb ?? 10;
    this.q('#sys-log-keep').value = l.log_keep_size_mb ?? 5;

    this.q('#sys-gateway-readonly').textContent = `外部連携用 API Gateway の保存設定（参照専用）: ${gw.enabled ? '有効' : '無効'} / ${gw.host}:${gw.port} / 認証必須: ${gw.require_auth ? 'はい' : 'いいえ'}`;
    this.q('#sys-default-ui').value = n.desktop_ui_launch_mode === 'gradio' ? 'gradio' : 'desktop';
    const legacy = this.q('#sys-legacy-link');
    const url = n.legacy_gradio_url || '';
    legacy.removeAttribute('href');
    if (/^http:\/\/127\.0\.0\.1:\d{1,5}\/?$/.test(url)) {
      legacy.href = url;
      legacy.textContent = '旧画面（' + url + '）';
    }
    this.q('#sys-legacy-note').hidden = !legacy.hasAttribute('href');
    this.q('#sys-allow-external').checked = Boolean(n.allow_external_connection);
    this.q('#sys-rate-limit').checked = Boolean(n.rate_limit_enabled);
    this.q('#sys-audit').checked = Boolean(n.audit_enabled);
    this.q('#sys-tailscale-serve').checked = Boolean(n.auto_start_tailscale_serve);

    this.q('#system-extras-fields').disabled = false;
    this.q('#system-network-fields').disabled = false;
    this.q('#sys-repair-logs').disabled = false;
    this.q('#sys-extras-save').disabled = false;
  }

  async saveSystemExtras() {
    const status = this.q('#sys-extras-status');
    this.q('#sys-extras-save').disabled = true;
    status.textContent = '保存中…';
    try {
      const data = await this.api.saveSystemExtras({
        backup_rotation_count: Number(this.q('#sys-backup-rotation').value || 10),
        log_backup_rotation_count: Number(this.q('#sys-log-backup-rotation').value || 30),
        periodic_backup_interval: Number(this.q('#sys-periodic-interval').value || 10800),
        voice_input_audio_rotation_count: Number(this.q('#sys-voice-rotation').value || 10),
        log_archive_threshold_mb: Number(this.q('#sys-log-threshold').value || 10),
        log_keep_size_mb: Number(this.q('#sys-log-keep').value || 5),
        desktop_ui_launch_mode: this.q('#sys-default-ui').value,
        allow_external_connection: this.q('#sys-allow-external').checked,
        rate_limit_enabled: this.q('#sys-rate-limit').checked,
        audit_enabled: this.q('#sys-audit').checked,
        auto_start_tailscale_serve: this.q('#sys-tailscale-serve').checked,
      });
      this.renderSystem(data);
      status.textContent = 'システム・ネットワーク設定を保存しました。';
    } catch (error) {
      status.textContent = error.apiMessage || 'システム・ネットワーク設定を保存できませんでした。';
    } finally {
      this.q('#sys-extras-save').disabled = false;
    }
  }

  async repairLogs() {
    const btn = this.q('#sys-repair-logs');
    const report = this.q('#sys-repair-report');
    btn.disabled = true;
    report.hidden = false;
    report.textContent = 'ログ最適化・修復を実行中…';
    try {
      const res = await this.api.repairLogs();
      report.textContent = res.report || '完了しました。';
    } catch (error) {
      report.textContent = error.apiMessage || 'ログ最適化を実行できませんでした。';
    } finally {
      btn.disabled = false;
    }
  }

  renderChatDisplay(c) {
    this.q('#chat-disp-timestamp').checked = Boolean(c.add_timestamp);
    this.q('#chat-disp-current-time').checked = Boolean(c.send_current_time);
    this.q('#chat-disp-common-prompt').checked = Boolean(c.use_common_prompt);
    this.q('#chat-disp-scenery').checked = Boolean(c.enable_scenery_system);
    this.q('#chat-disp-style').value = c.chat_style || 'Chat (Default)';
    this.q('#chat-disp-line-height').value = c.line_height ?? 1.6;
    this.q('#chat-display-fields').disabled = false;
    this.q('#chat-disp-save').disabled = false;
    this.applyChatDisplay(c);
  }

  applyChatDisplay(c) {
    document.documentElement.style.setProperty('--chat-line-height', String(c.line_height ?? 1.6));
    const messages = document.getElementById('messages');
    if (messages) messages.dataset.chatStyle = c.chat_style || 'Chat (Default)';
  }

  async saveChatDisplay() {
    const room = this.room();
    if (!room) return;
    const status = this.q('#chat-disp-status');
    this.q('#chat-disp-save').disabled = true;
    status.textContent = '保存中…';
    try {
      const data = await this.api.saveChatDisplaySettings(room, {
        add_timestamp: this.q('#chat-disp-timestamp').checked,
        send_current_time: this.q('#chat-disp-current-time').checked,
        use_common_prompt: this.q('#chat-disp-common-prompt').checked,
        enable_scenery_system: this.q('#chat-disp-scenery').checked,
        chat_style: this.q('#chat-disp-style').value,
        line_height: Number(this.q('#chat-disp-line-height').value || 1.6),
      });
      this.renderChatDisplay(data);
      status.textContent = 'チャット表示詳細を保存しました。';
    } catch (error) {
      status.textContent = error.apiMessage || 'チャット表示詳細を保存できませんでした。';
    } finally {
      this.q('#chat-disp-save').disabled = false;
    }
  }
}
