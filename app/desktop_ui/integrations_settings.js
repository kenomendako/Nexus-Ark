import {setSettingsActive, reloadActiveSettings} from './settings_activation.js';
function fmtWeather(w) {
  if (!w) return '未取得（都市を検索して保存するか「今すぐ天気を取得」を押してください）';
  return `${w.weather_description} / 気温 ${w.temperature}℃（体感 ${w.apparent_temperature}℃）・湿度 ${w.humidity}%・風速 ${w.wind_speed} km/h（取得: ${w.fetched_at || '-'}）`;
}

export class IntegrationsSettingsView {
  constructor({api, host, room, epoch, back}) {
    Object.assign(this, {api, host, room, epoch, back});
    this.active = false;
    this.calList = [];
    this.root = document.createElement('div');
    this.root.className = 'integrations-settings-root';
    this.root.innerHTML = `
      <button type="button" id="integrations-back" class="text-button settings-category-back">← 設定の分類へ戻る</button>
      <header class="settings-detail-header"><h2>通知・天気・カレンダー</h2></header>

      <section class="settings-card" id="notifications-settings-card" aria-label="通知・Web Push 設定">
        <h3>通知・Web Push 設定</h3>
        <p id="notif-credentials-hint" class="settings-context-note"></p>
        <fieldset id="notif-fields" class="room-write-fields" disabled>
          <label>アラーム・自律行動の通知先
            <select id="notif-alarm-service">
              <option value="discord">Discord Webhook</option>
              <option value="pushover">Pushover</option>
            </select>
          </label>
          <label>ペルソナからの自主通知先
            <select id="notif-user-service">
              <option value="discord">Discord Webhook</option>
              <option value="pushover">Pushover</option>
            </select>
          </label>
          <label>このルーム専用の Discord Webhook（<span id="notif-room-webhook-badge">未登録</span>）
            <input type="url" id="notif-room-webhook" maxlength="2048" placeholder="変更する場合のみ入力 (https://discord.com/api/webhooks/...)">
          </label>
          <hr>
          <label><input type="checkbox" id="notif-event-enabled"> 外部イベント通知（重要な通知）を有効にする</label>
          <label>通知する最小重要度
            <select id="notif-event-importance">
              <option value="high">高以上 (high)</option>
              <option value="critical">緊急のみ (critical)</option>
            </select>
          </label>
          <label>既定のクールダウン秒数（0〜86400）
            <input type="number" id="notif-event-cooldown" min="0" max="86400" step="10" value="300">
          </label>
          <label><input type="checkbox" id="notif-response-preview"> 通知に返信プレビューを含める</label>
        </fieldset>
        <p id="notif-webpush-info" class="settings-context-note"></p>
        <p id="notif-status" role="status"></p>
        <div class="room-control-actions">
          <button type="button" id="notif-save" class="primary-button" disabled>通知設定を保存</button>
          <button type="button" id="notif-clear-room-webhook" class="danger-button" disabled>ルームWebhookを削除</button>
          <button type="button" id="notif-push-test" class="secondary-button" disabled>Web Push テスト通知を送る</button>
        </div>
      </section>

      <section class="settings-card" id="weather-settings-card" aria-label="天気・環境連携">
        <h3>天気・環境連携（Open-Meteo）</h3>
        <p id="weather-current" class="settings-context-note"></p>
        <div class="room-write-fields">
          <label>都市名で検索
            <input type="text" id="weather-search-query" maxlength="200" placeholder="例: Tokyo / Kyoto / Osaka">
          </label>
          <div class="room-control-actions">
            <button type="button" id="weather-search-btn" class="soft-button">都市を検索</button>
            <button type="button" id="weather-refresh-btn" class="secondary-button">今すぐ天気を取得</button>
          </div>
          <label id="weather-candidates-row" hidden>検索候補から選択
            <select id="weather-candidates"></select>
          </label>
        </div>
        <fieldset id="weather-fields" class="room-write-fields" disabled>
          <label>地域名
            <input type="text" id="weather-city" maxlength="200">
          </label>
          <label>緯度 (Latitude)
            <input type="number" id="weather-lat" step="0.0001" min="-90" max="90">
          </label>
          <label>経度 (Longitude)
            <input type="number" id="weather-lon" step="0.0001" min="-180" max="180">
          </label>
          <label><input type="checkbox" id="weather-persona-ctx"> ペルソナの状況認識へ現在の天気を伝える</label>
          <label><input type="checkbox" id="weather-scenery-ref"> 情景描写・季節/時間帯判定へ天気と日の出/日の入りを反映する</label>
        </fieldset>
        <p id="weather-status" role="status"></p>
        <div class="room-control-actions">
          <button type="button" id="weather-save" class="primary-button" disabled>天気設定を保存</button>
        </div>
      </section>

      <section class="settings-card" id="gcal-settings-card" aria-label="Google カレンダー連携">
        <h3>Google カレンダー連携（共通 OAuth・ルーム別）</h3>
        <p id="gcal-oauth-badge" class="settings-context-note"></p>
        <fieldset id="gcal-fields" class="room-write-fields" disabled>
          <label><input type="checkbox" id="gcal-enabled"> Google カレンダー連携を有効にする（共通）</label>
          <label>OAuth Client ID
            <input type="text" id="gcal-client-id" maxlength="512" autocomplete="off">
          </label>
          <label>OAuth Client Secret（<span id="gcal-secret-badge">未登録</span>）
            <input type="password" id="gcal-client-secret" maxlength="512" autocomplete="off" placeholder="差し替える場合のみ入力">
          </label>
          <div class="room-control-actions">
            <button type="button" id="gcal-auth-url-btn" class="soft-button">認証URLを生成</button>
            <button type="button" id="gcal-list-btn" class="secondary-button">カレンダー一覧を取得</button>
            <button type="button" id="gcal-revoke-btn" class="danger-button" disabled>連携を解除</button>
          </div>
          <div id="gcal-auth-box" class="room-write-fields" hidden>
            <label>認証URL（ブラウザで開いて許可し、リダイレクト先URLの code= を入力）
              <input type="text" id="gcal-auth-url" readonly>
            </label>
            <label>認可コード (Code)
              <input type="text" id="gcal-auth-code" maxlength="2048" placeholder="4/0A...">
            </label>
            <button type="button" id="gcal-exchange-btn" class="secondary-button">認可コードを登録</button>
          </div>
          <label>同期対象カレンダーID（カンマ区切り）
            <input type="text" id="gcal-selected-cals" placeholder="primary, work@group.calendar.google.com">
          </label>
          <label>同期間隔（分: 5〜1440）
            <input type="number" id="gcal-sync-interval" min="5" max="1440" value="30">
          </label>
          <label>取得範囲: 過去日数 / 未来日数
            <div class="room-control-actions">
              <input type="number" id="gcal-past-days" min="0" max="90" value="1" aria-label="過去日数">
              <input type="number" id="gcal-future-days" min="1" max="365" value="14" aria-label="未来日数">
            </div>
          </label>
          <label>除外キーワード（カンマ区切り）
            <input type="text" id="gcal-exclude-keywords" value="[Private], [非公開]">
          </label>
          <label><input type="checkbox" id="gcal-mask-private"> 非公開予定のタイトルをマスクする</label>
          <label><input type="checkbox" id="gcal-reminder-sync"> リマインダー自動同期（共通）</label>
          <label><input type="checkbox" id="gcal-return-pred"> 帰宅予測連携（共通）</label>
          <hr>
          <h4>このルームでのカレンダー設定</h4>
          <label><input type="checkbox" id="gcal-room-inject"> このルームの会話文脈へ予定を注入する</label>
          <label><input type="checkbox" id="gcal-room-reminder"> カレンダーの予定をこのルームのアラームへ取り込む</label>
          <label>ペルソナ書き込み先カレンダーID（空欄で書き込み無効）
            <input type="text" id="gcal-room-write-id" maxlength="256" placeholder="primary">
          </label>
          <label><input type="checkbox" id="gcal-room-write-approval" checked> ペルソナによる予定追加時に承認を求める</label>
        </fieldset>
        <p id="gcal-status" role="status"></p>
        <div class="room-control-actions">
          <button type="button" id="gcal-save" class="primary-button" disabled>カレンダー設定を保存</button>
        </div>
      </section>
    `;
    host.append(this.root);
    this.q = sel => this.root.querySelector(sel);
    if (typeof back === 'function') this.q('#integrations-back').onclick = back;

    this.q('#notif-save').onclick = () => void this.saveNotifications(false);
    this.q('#notif-clear-room-webhook').onclick = () => void this.saveNotifications(true);
    this.q('#notif-push-test').onclick = () => void this.sendPushTest();

    this.q('#weather-search-btn').onclick = () => void this.searchWeather();
    this.q('#weather-refresh-btn').onclick = () => void this.refreshWeather();
    this.q('#weather-candidates').onchange = () => this.applyWeatherCandidate();
    this.q('#weather-save').onclick = () => void this.saveWeather();

    this.q('#gcal-auth-url-btn').onclick = () => void this.generateGcalUrl();
    this.q('#gcal-exchange-btn').onclick = () => void this.exchangeGcalCode();
    this.q('#gcal-list-btn').onclick = () => void this.refreshGcalList();
    this.q('#gcal-revoke-btn').onclick = () => void this.revokeGcal();
    this.q('#gcal-save').onclick = () => void this.saveGcal();
  }

  setActive(active) {
    setSettingsActive(this, active);
  }

  roomChanged() {
    reloadActiveSettings(this);
  }

  reset() {
    this.active = false;
    for (const id of ['notif-fields', 'weather-fields', 'gcal-fields']) this.q('#' + id).disabled = true;
    for (const id of ['notif-save', 'notif-clear-room-webhook', 'notif-push-test', 'weather-save', 'gcal-save', 'gcal-revoke-btn']) {
      this.q('#' + id).disabled = true;
    }
    for (const id of ['notif-status', 'weather-status', 'gcal-status']) this.q('#' + id).textContent = '';
  }

  async load() {
    const room = this.room();
    if (!room) return;
    const epoch = this.epoch();
    try {
      const [notif, weather, gcal] = await Promise.all([
        this.api.desktopNotifications(room),
        this.api.weatherSettings(),
        this.api.googleCalendarSettings(room),
      ]);
      if (epoch !== this.epoch() || room !== this.room()) return;
      this.renderNotifications(notif);
      this.renderWeather(weather);
      this.renderGcal(gcal);
    } catch (error) {
      if (epoch !== this.epoch()) return;
      this.q('#notif-status').textContent = error.apiMessage || '連携設定を取得できませんでした。';
    }
  }

  renderNotifications(n) {
    this.q('#notif-alarm-service').value = n.alarm_notification_service;
    this.q('#notif-user-service').value = n.user_notification_service;
    this.q('#notif-room-webhook-badge').textContent = n.room_webhook_registered ? '登録済み' : '未登録';
    this.q('#notif-room-webhook').value = '';
    this.q('#notif-credentials-hint').textContent = `共通認証状態: Discord Webhook (${n.global_webhook_registered ? '登録済み' : '未登録'}) / Pushover (${n.pushover_registered ? '登録済み' : '未登録'})`;
    const ev = n.event_notifications || {};
    this.q('#notif-event-enabled').checked = Boolean(ev.enabled);
    this.q('#notif-event-importance').value = ev.minimum_importance || 'high';
    this.q('#notif-event-cooldown').value = ev.default_cooldown_seconds ?? 300;
    this.q('#notif-response-preview').checked = Boolean(ev.response_preview_enabled);
    const wp = n.web_push || {};
    this.q('#notif-webpush-info').textContent = `Web Push 登録端末数: ${wp.subscription_count ?? 0}件 / 最終送信: ${wp.last_sent_at || 'なし'} / 失敗数: ${wp.failure_count ?? 0}`;
    this.q('#notif-fields').disabled = false;
    this.q('#notif-save').disabled = false;
    this.q('#notif-clear-room-webhook').disabled = !n.room_webhook_registered;
    this.q('#notif-push-test').disabled = false;
  }

  async saveNotifications(clearRoomWebhook) {
    const room = this.room();
    if (!room) return;
    if (clearRoomWebhook && !confirm('このルーム専用の Discord Webhook を削除しますか？')) return;
    const status = this.q('#notif-status');
    status.textContent = '保存中…';
    try {
      const payload = {
        alarm_notification_service: this.q('#notif-alarm-service').value,
        user_notification_service: this.q('#notif-user-service').value,
        room_webhook_url: clearRoomWebhook ? null : (this.q('#notif-room-webhook').value.trim() || null),
        clear_room_webhook: clearRoomWebhook,
        event_notifications_enabled: this.q('#notif-event-enabled').checked,
        event_notification_minimum_importance: this.q('#notif-event-importance').value,
        event_notification_default_cooldown_seconds: Number(this.q('#notif-event-cooldown').value || 300),
        response_preview_enabled: this.q('#notif-response-preview').checked,
      };
      const data = await this.api.saveDesktopNotifications(room, payload);
      this.renderNotifications(data);
      status.textContent = clearRoomWebhook ? 'ルームWebhookを削除しました。' : '通知設定を保存しました。';
    } catch (error) {
      status.textContent = error.apiMessage || '通知設定を保存できませんでした。';
    }
  }

  async sendPushTest() {
    const room = this.room();
    if (!room) return;
    const status = this.q('#notif-status');
    status.textContent = 'Web Push テスト通知を送信中…';
    try {
      const res = await this.api.sendRoomPushTest(room);
      status.textContent = `テスト送信結果: 成功 ${res.sent_count ?? 0}件 / 失敗 ${res.failed_count ?? 0}件`;
    } catch (error) {
      status.textContent = error.apiMessage || 'テスト通知を送信できませんでした。';
    }
  }

  renderWeather(w) {
    this.q('#weather-city').value = w.city_name || '';
    this.q('#weather-lat').value = w.latitude ?? '';
    this.q('#weather-lon').value = w.longitude ?? '';
    this.q('#weather-persona-ctx').checked = Boolean(w.enable_persona_context);
    this.q('#weather-scenery-ref').checked = Boolean(w.enable_scenery_reflection);
    this.q('#weather-current').textContent = fmtWeather(w.current_weather);
    this.q('#weather-fields').disabled = false;
    this.q('#weather-save').disabled = false;
  }

  async searchWeather() {
    const query = this.q('#weather-search-query').value.trim();
    if (!query) return;
    const status = this.q('#weather-status');
    status.textContent = '都市を検索中…';
    try {
      const res = await this.api.searchWeatherCities(query);
      const list = res.candidates || [];
      const select = this.q('#weather-candidates');
      select.replaceChildren(new Option('候補を選んでください', ''), ...list.map((c, idx) => {
        const opt = new Option(`${c.name} (${c.country || ''} ${c.admin1 || ''}) [${c.latitude}, ${c.longitude}]`, String(idx));
        opt.dataset.city = c.name;
        opt.dataset.lat = String(c.latitude);
        opt.dataset.lon = String(c.longitude);
        return opt;
      }));
      this.q('#weather-candidates-row').hidden = list.length === 0;
      status.textContent = list.length ? `${list.length}件の都市が見つかりました。` : '該当する都市が見つかりませんでした。';
    } catch (error) {
      status.textContent = error.apiMessage || '都市を検索できませんでした。';
    }
  }

  applyWeatherCandidate() {
    const select = this.q('#weather-candidates');
    const opt = select.selectedOptions[0];
    if (!opt || !opt.value) return;
    this.q('#weather-city').value = opt.dataset.city || '';
    this.q('#weather-lat').value = opt.dataset.lat || '';
    this.q('#weather-lon').value = opt.dataset.lon || '';
  }

  async refreshWeather() {
    const status = this.q('#weather-status');
    status.textContent = '天気情報を取得中…';
    try {
      const data = await this.api.refreshWeather();
      this.renderWeather(data);
      status.textContent = data.current_weather ? '最新の天気情報を取得しました。' : '緯度・経度を設定してから取得してください。';
    } catch (error) {
      status.textContent = error.apiMessage || '天気情報を取得できませんでした。';
    }
  }

  async saveWeather() {
    const status = this.q('#weather-status');
    status.textContent = '保存中…';
    try {
      const latRaw = this.q('#weather-lat').value.trim();
      const lonRaw = this.q('#weather-lon').value.trim();
      const data = await this.api.saveWeatherSettings({
        city_name: this.q('#weather-city').value.trim(),
        latitude: latRaw ? Number(latRaw) : null,
        longitude: lonRaw ? Number(lonRaw) : null,
        enable_persona_context: this.q('#weather-persona-ctx').checked,
        enable_scenery_reflection: this.q('#weather-scenery-ref').checked,
      });
      this.renderWeather(data);
      status.textContent = '天気設定を保存しました。';
    } catch (error) {
      status.textContent = error.apiMessage || '天気設定を保存できませんでした。';
    }
  }

  renderGcal(g) {
    this.q('#gcal-oauth-badge').textContent = g.refresh_token_registered ? 'OAuth認証状態: 連携済み（Refresh Token 登録済み）' : 'OAuth認証状態: 未連携';
    this.q('#gcal-secret-badge').textContent = g.client_secret_registered ? '登録済み' : '未登録';
    this.q('#gcal-enabled').checked = Boolean(g.enabled);
    this.q('#gcal-client-id').value = g.client_id || '';
    this.q('#gcal-client-secret').value = '';
    this.q('#gcal-selected-cals').value = (g.selected_calendars || []).join(', ');
    this.q('#gcal-sync-interval').value = g.sync_interval_minutes ?? 30;
    this.q('#gcal-past-days').value = g.past_days ?? 1;
    this.q('#gcal-future-days').value = g.future_days ?? 14;
    this.q('#gcal-exclude-keywords').value = (g.exclude_keywords || []).join(', ');
    this.q('#gcal-mask-private').checked = Boolean(g.mask_private_events);
    this.q('#gcal-reminder-sync').checked = Boolean(g.reminder_sync_enabled);
    this.q('#gcal-return-pred').checked = Boolean(g.return_prediction_enabled);
    this.q('#gcal-room-inject').checked = Boolean(g.room_inject_context);
    this.q('#gcal-room-reminder').checked = Boolean(g.room_reminder_enabled);
    this.q('#gcal-room-write-id').value = g.room_persona_write_calendar_id || '';
    this.q('#gcal-room-write-approval').checked = Boolean(g.room_persona_write_requires_approval);
    this.q('#gcal-fields').disabled = false;
    this.q('#gcal-save').disabled = false;
    this.q('#gcal-revoke-btn').disabled = !g.refresh_token_registered;
  }

  async generateGcalUrl() {
    const status = this.q('#gcal-status');
    status.textContent = '認証URLを生成中…';
    try {
      const res = await this.api.googleCalendarAuthUrl({
        client_id: this.q('#gcal-client-id').value.trim() || null,
        client_secret: this.q('#gcal-client-secret').value.trim() || null,
      });
      this.q('#gcal-auth-url').value = res.auth_url;
      this.q('#gcal-auth-box').hidden = false;
      status.textContent = '認証URLを生成しました。';
    } catch (error) {
      status.textContent = error.apiMessage || '認証URLを生成できませんでした。';
    }
  }

  async exchangeGcalCode() {
    const code = this.q('#gcal-auth-code').value.trim();
    if (!code) return;
    const status = this.q('#gcal-status');
    status.textContent = '認可コードを登録中…';
    try {
      await this.api.googleCalendarExchangeCode({
        code,
        client_id: this.q('#gcal-client-id').value.trim() || null,
        client_secret: this.q('#gcal-client-secret').value.trim() || null,
      });
      this.q('#gcal-auth-code').value = '';
      this.q('#gcal-auth-box').hidden = true;
      await this.load();
      status.textContent = 'Google カレンダーのOAuth連携が完了しました。';
    } catch (error) {
      status.textContent = error.apiMessage || '認可コードを登録できませんでした。';
    }
  }

  async refreshGcalList() {
    const status = this.q('#gcal-status');
    status.textContent = 'カレンダー一覧を取得中…';
    try {
      const res = await this.api.googleCalendarRefreshList();
      const ids = (res.calendars || []).map(c => c.id).filter(Boolean);
      if (ids.length && !this.q('#gcal-selected-cals').value.trim()) {
        this.q('#gcal-selected-cals').value = ids.join(', ');
      }
      status.textContent = `カレンダーを ${ids.length}件取得しました: ${ids.join(', ')}`;
    } catch (error) {
      status.textContent = error.apiMessage || 'カレンダー一覧を取得できませんでした。';
    }
  }

  async revokeGcal() {
    if (!confirm('Google カレンダーのOAuth連携を解除しますか？')) return;
    const status = this.q('#gcal-status');
    try {
      await this.api.googleCalendarRevoke();
      await this.load();
      status.textContent = 'Google カレンダー連携を解除しました。';
    } catch (error) {
      status.textContent = error.apiMessage || '連携を解除できませんでした。';
    }
  }

  async saveGcal() {
    const room = this.room();
    if (!room) return;
    const status = this.q('#gcal-status');
    status.textContent = '保存中…';
    try {
      const splitCsv = raw => raw.split(',').map(s => s.trim()).filter(Boolean);
      const data = await this.api.saveGoogleCalendarSettings(room, {
        enabled: this.q('#gcal-enabled').checked,
        client_id: this.q('#gcal-client-id').value.trim(),
        client_secret: this.q('#gcal-client-secret').value.trim() || null,
        clear_client_secret: false,
        selected_calendars: splitCsv(this.q('#gcal-selected-cals').value),
        sync_interval_minutes: Number(this.q('#gcal-sync-interval').value || 30),
        past_days: Number(this.q('#gcal-past-days').value || 1),
        future_days: Number(this.q('#gcal-future-days').value || 14),
        exclude_keywords: splitCsv(this.q('#gcal-exclude-keywords').value),
        mask_private_events: this.q('#gcal-mask-private').checked,
        reminder_sync_enabled: this.q('#gcal-reminder-sync').checked,
        return_prediction_enabled: this.q('#gcal-return-pred').checked,
        room_inject_context: this.q('#gcal-room-inject').checked,
        room_reminder_enabled: this.q('#gcal-room-reminder').checked,
        room_persona_write_calendar_id: this.q('#gcal-room-write-id').value.trim(),
        room_persona_write_requires_approval: this.q('#gcal-room-write-approval').checked,
      });
      this.renderGcal(data);
      status.textContent = 'カレンダー設定を保存しました。';
    } catch (error) {
      status.textContent = error.apiMessage || 'カレンダー設定を保存できませんでした。';
    }
  }
}
