import {setSettingsActive, reloadActiveSettings} from './settings_activation.js';
export function bindImageModel(select, input) {
  select.onchange = () => { if (select.value) input.value = select.value; };
  input.oninput = () => {
    select.value = input.value;
    if (select.selectedIndex < 0) select.value = '';
  };
}

export function renderImageModels(select, input, models = []) {
  select.replaceChildren(new Option('（候補から選択）', ''), ...models.map(id => new Option(id, id)));
  select.value = models.includes(input.value) ? input.value : '';
}

const EFFORT_LABELS = {
  default: '既定（自動）',
  auto: '自動',
  none: '推論なし (none)',
  minimal: '最小 (minimal)',
  low: '低 (low)',
  medium: '中 (medium)',
  high: '高 (high)',
  xhigh: '最高 (xhigh)',
  extreme: '最大 (extreme)',
  budget: 'トークン上限を指定 (budget)',
};

const SAFETY_OPTIONS = [
  ['BLOCK_NONE', 'ブロックしない (BLOCK_NONE)'],
  ['BLOCK_LOW_AND_ABOVE', '低リスク以上をブロック'],
  ['BLOCK_MEDIUM_AND_ABOVE', '中リスク以上をブロック'],
  ['BLOCK_ONLY_HIGH', '高リスクのみブロック（既定）'],
];

const CACHE_DISABLED_LABELS = {
  room_disabled: 'このルームでは無効になっています。',
  provider_not_google: '会話プロバイダが Google Gemini のときのみ有効です。',
  vertex_not_supported: 'Vertex AI 接続時は利用できません。',
  model_not_supported: '現在選択中のモデルは Explicit キャッシュ非対応です。',
  api_key_rotation_enabled: 'Gemini API キーローテーションが有効な間は無効化されます（モデル設定でローテーションをオフにすると有効になります）。',
};

function setOptions(select, items, selectedValue = '') {
  select.replaceChildren(...items.map(([value, label]) => {
    const opt = document.createElement('option');
    opt.value = value;
    opt.textContent = label;
    return opt;
  }));
  if (selectedValue && [...select.options].some(o => o.value === selectedValue)) {
    select.value = selectedValue;
  }
}

export class ModelExtrasView {
  constructor({api, host, room, epoch, back}) {
    Object.assign(this, {api, host, room, epoch, back});
    this.active = false;
    this.reasoningScope = 'room';
    this.extras = null;
    this.mediaSearch = null;
    this.root = document.createElement('div');
    this.root.className = 'model-extras-root';
    this.root.innerHTML = `
      <button type="button" id="model-extras-back" class="text-button settings-category-back">← 設定の分類へ戻る</button>
      <header class="settings-detail-header"><h2>推論・生成・画像・検索</h2></header>
      <section class="settings-card" id="model-reasoning-card" aria-label="推論設定">
        <h3>推論設定（Reasoning）</h3>
        <div class="settings-scope" role="group" aria-label="推論設定の対象">
          <button type="button" id="reasoning-scope-common">アプリ共通</button>
          <button type="button" id="reasoning-scope-room" class="active" aria-pressed="true">このルーム</button>
        </div>
        <p id="reasoning-target-info" class="settings-context-note"></p>
        <p id="reasoning-note" class="setting-description"></p>
        <fieldset id="reasoning-fields" class="room-write-fields" disabled>
          <label id="reasoning-inherit-row" hidden>
            <input type="checkbox" id="reasoning-inherit"> 共通設定・旧設定を引き継ぐ
          </label>
          <label>推論強度（Effort）
            <select id="reasoning-effort"></select>
          </label>
          <label id="reasoning-budget-row" hidden>思考トークン上限（Budget Tokens）
            <input type="number" id="reasoning-budget" min="1" max="1000000" step="256" placeholder="例: 8192">
          </label>
        </fieldset>
        <p id="reasoning-status" role="status"></p>
        <div class="room-control-actions">
          <button type="button" id="reasoning-save" class="primary-button" disabled>推論設定を保存</button>
        </div>
      </section>

      <section class="settings-card" id="model-generation-card" aria-label="AI生成パラメータ・安全性">
        <h3>AI生成パラメータ・安全性・ローカルGGUF</h3>
        <p class="setting-description">このルームの応答生成パラメータと安全性フィルター（Gemini）、および共通のローカルGGUF設定を調整します。</p>
        <fieldset id="generation-fields" class="room-write-fields" disabled>
          <label>Temperature（創造性 0.0〜2.0）
            <input type="number" id="gen-temperature" min="0" max="2" step="0.05" value="1.0">
          </label>
          <label>Top-P（多様性 0.0〜1.0）
            <input type="number" id="gen-top-p" min="0" max="1" step="0.01" value="0.95">
          </label>
          <label>最大出力トークン数（空欄で自動）
            <input type="number" id="gen-max-tokens" min="1" max="65536" step="1" placeholder="自動">
          </label>
          <label>安全性: ハラスメント
            <select id="gen-safety-harassment"></select>
          </label>
          <label>安全性: ヘイトスピーチ
            <select id="gen-safety-hate"></select>
          </label>
          <label>安全性: 性的表現
            <select id="gen-safety-sexual"></select>
          </label>
          <label>安全性: 危険なコンテンツ
            <select id="gen-safety-dangerous"></select>
          </label>
          <details id="gen-local-details">
            <summary>ローカル GGUF モデル設定（アプリ共通）</summary>
            <div class="room-write-fields">
              <label>モデルファイルパス (.gguf)
                <input type="text" id="gen-local-path" maxlength="1024" placeholder="/path/to/model.gguf">
              </label>
              <label>コンテキスト長 (n_ctx)
                <input type="number" id="gen-local-nctx" min="512" max="131072" step="512" value="4096">
              </label>
            </div>
          </details>
        </fieldset>
        <p id="generation-status" role="status"></p>
        <div class="room-control-actions">
          <button type="button" id="generation-save" class="primary-button" disabled>生成パラメータを保存</button>
        </div>
      </section>

      <section class="settings-card" id="model-explicit-cache-card" aria-label="Gemini Explicit キャッシュ">
        <h3>Gemini Explicit キャッシュ（このルーム）</h3>
        <p id="explicit-cache-reason" class="setting-description"></p>
        <p id="explicit-cache-active" class="settings-context-note" hidden></p>
        <fieldset id="explicit-cache-fields" class="room-write-fields" disabled>
          <label><input type="checkbox" id="explicit-cache-enabled"> このルームで Explicit キャッシュを有効にする</label>
          <label>キャッシュ有効期限（分: 5〜60）
            <input type="number" id="explicit-cache-ttl" min="5" max="60" step="5" value="30">
          </label>
          <label>キャッシュ対象ツール数上限（3〜20）
            <input type="number" id="explicit-cache-tools" min="3" max="20" step="1" value="12">
          </label>
        </fieldset>
        <p id="explicit-cache-status" role="status"></p>
        <div class="room-control-actions">
          <button type="button" id="explicit-cache-save" class="primary-button" disabled>キャッシュ設定を保存</button>
          <button type="button" id="explicit-cache-pause" class="secondary-button" disabled>一時停止</button>
          <button type="button" id="explicit-cache-delete" class="danger-button" disabled>キャッシュを削除</button>
        </div>
      </section>

      <section class="settings-card" id="model-media-search-card" aria-label="画像生成・Web検索設定">
        <h3>画像生成・Web検索設定（アプリ共通）</h3>
        <fieldset id="media-search-fields" class="room-write-fields" disabled>
          <label>画像生成プロバイダ
            <select id="media-image-provider">
              <option value="gemini">Google Gemini</option>
              <option value="openai">OpenAI互換</option>
              <option value="pollinations">Pollinations.ai</option>
              <option value="huggingface">Hugging Face</option>
              <option value="disabled">無効</option>
            </select>
          </label>
          <div id="media-image-gemini-row" class="room-write-fields">
            <label>画像生成に使う Gemini キー（空欄で現在キー）
              <select id="media-image-gemini-key"></select>
            </label>
            <label>モデル候補（Gemini）
              <select id="media-image-gemini-list"></select>
            </label>
            <label>モデルID（手入力可）
              <input type="text" id="media-image-gemini-model" maxlength="240">
            </label>
          </div>
          <div id="media-image-openai-row" class="room-write-fields" hidden>
            <label>OpenAI互換プロファイル
              <select id="media-image-openai-profile"></select>
            </label>
            <label>モデル候補（OpenAI互換）
              <select id="media-image-openai-list"></select>
            </label>
            <label>モデルID（手入力可）
              <input type="text" id="media-image-openai-model" maxlength="240">
            </label>
          </div>
          <div id="media-image-pollinations-row" class="room-write-fields" hidden>
            <label>モデル候補（Pollinations.ai）
              <select id="media-image-pollinations-list"></select>
            </label>
            <label>モデルID（手入力可）
              <input type="text" id="media-image-pollinations-model" maxlength="240">
            </label>
          </div>
          <div id="media-image-hf-row" class="room-write-fields" hidden>
            <label>モデル候補（Hugging Face）
              <select id="media-image-hf-list"></select>
            </label>
            <label>モデルID（手入力可）
              <input type="text" id="media-image-hf-model" maxlength="240">
            </label>
          </div>
          <div class="room-control-actions">
            <button type="button" id="media-image-fetch" class="soft-button" disabled>画像モデル一覧を取得</button>
          </div>
          <hr>
          <label>Web検索プロバイダ
            <select id="media-search-provider">
              <option value="ddg">DuckDuckGo (既定・キー不要)</option>
              <option value="google">Google Search (Geminiグラウンディング)</option>
              <option value="tavily">Tavily AI Search</option>
              <option value="disabled">無効</option>
            </select>
          </label>
          <div id="media-search-google-row" class="room-write-fields" hidden>
            <label>検索用モデル候補
              <select id="media-search-model-preset"></select>
            </label>
            <label>検索用モデルID（手入力可）
              <input type="text" id="media-search-model" maxlength="240">
            </label>
            <div class="room-control-actions">
              <button type="button" id="media-search-fetch" class="soft-button">検索用モデル一覧を取得</button>
            </div>
            <p id="media-search-fetch-status" role="status"></p>
          </div>
        </fieldset>
        <p id="media-search-status" role="status"></p>
        <div class="room-control-actions">
          <button type="button" id="media-search-save" class="primary-button" disabled>画像・検索設定を保存</button>
        </div>
      </section>
    `;
    host.append(this.root);
    this.q = sel => this.root.querySelector(sel);
    if (typeof back === 'function') this.q('#model-extras-back').onclick = back;

    for (const id of ['gen-safety-harassment', 'gen-safety-hate', 'gen-safety-sexual', 'gen-safety-dangerous']) {
      setOptions(this.q('#' + id), SAFETY_OPTIONS, 'BLOCK_ONLY_HIGH');
    }

    this.q('#reasoning-scope-common').onclick = () => { this.reasoningScope = 'common'; this.renderReasoning(); };
    this.q('#reasoning-scope-room').onclick = () => { this.reasoningScope = 'room'; this.renderReasoning(); };
    this.q('#reasoning-inherit').onchange = () => this.syncReasoningInputs();
    this.q('#reasoning-effort').onchange = () => this.syncReasoningInputs();
    this.q('#reasoning-save').onclick = () => void this.saveReasoning();

    this.q('#generation-save').onclick = () => void this.saveGeneration();

    this.q('#explicit-cache-save').onclick = () => void this.saveExplicitCache('save');
    this.q('#explicit-cache-pause').onclick = () => void this.saveExplicitCache('pause');
    this.q('#explicit-cache-delete').onclick = () => void this.saveExplicitCache('delete');

    for (const key of ['gemini', 'openai', 'pollinations', 'hf']) {
      bindImageModel(this.q('#media-image-' + key + '-list'), this.q('#media-image-' + key + '-model'));
    }
    this.q('#media-image-openai-profile').onchange = () => this.renderImageChoices();
    this.q('#media-image-provider').onchange = () => this.syncMediaProviderRows();
    this.q('#media-image-fetch').onclick = () => void this.fetchImageModels();
    bindImageModel(this.q('#media-search-model-preset'), this.q('#media-search-model'));
    this.q('#media-search-provider').onchange = () => this.syncMediaProviderRows();
    this.q('#media-search-fetch').onclick = () => void this.fetchSearchModels();
    this.q('#media-search-save').onclick = () => void this.saveMediaSearch();
  }

  setActive(active) {
    setSettingsActive(this, active);
  }

  roomChanged() {
    reloadActiveSettings(this);
  }

  reset() {
    this.active = false;
    this.extras = null;
    this.mediaSearch = null;
    for (const id of ['reasoning-fields', 'generation-fields', 'explicit-cache-fields', 'media-search-fields']) {
      this.q('#' + id).disabled = true;
    }
    for (const id of ['reasoning-save', 'generation-save', 'explicit-cache-save', 'explicit-cache-pause', 'explicit-cache-delete', 'media-image-fetch', 'media-search-save']) {
      this.q('#' + id).disabled = true;
    }
    for (const id of ['reasoning-status', 'generation-status', 'explicit-cache-status', 'media-search-status']) {
      this.q('#' + id).textContent = '';
    }
  }

  async load() {
    const room = this.room();
    if (!room) return;
    const epoch = this.epoch();
    try {
      const [extras, mediaSearch] = await Promise.all([
        this.api.modelExtras(room),
        this.api.mediaSearchSettings(),
      ]);
      if (epoch !== this.epoch() || room !== this.room()) return;
      this.extras = extras;
      this.mediaSearch = mediaSearch;
      this.fetchedSearchModels = null;
      this.renderAll();
    } catch (error) {
      if (epoch !== this.epoch()) return;
      this.q('#reasoning-status').textContent = error.apiMessage || '詳細設定を読み込めませんでした。';
    }
  }

  renderAll() {
    this.renderReasoning();
    this.renderGeneration();
    this.renderExplicitCache();
    this.renderMediaSearch();
  }

  renderReasoning() {
    if (!this.extras) return;
    const scope = this.reasoningScope;
    this.q('#reasoning-scope-common').classList.toggle('active', scope === 'common');
    this.q('#reasoning-scope-common').setAttribute('aria-pressed', String(scope === 'common'));
    this.q('#reasoning-scope-room').classList.toggle('active', scope === 'room');
    this.q('#reasoning-scope-room').setAttribute('aria-pressed', String(scope === 'room'));

    const snap = this.extras.reasoning[scope];
    const target = snap.target || {};
    const caps = snap.capabilities || {};
    this.q('#reasoning-target-info').textContent = `対象: ${target.provider || '-'} / ${target.model || '未指定'}${target.profile ? ` (${target.profile})` : ''} — 方式: ${caps.transport || 'unsupported'}`;
    this.q('#reasoning-note').textContent = caps.note || '';

    const efforts = Array.isArray(caps.efforts) && caps.efforts.length ? caps.efforts : ['default'];
    const effSelect = this.q('#reasoning-effort');
    // 明示設定がないGeminiで、先頭の「低」が適用中に見えないようにする。
    const choices = caps.transport === 'gemini_thinking_level' && !efforts.includes('default')
      ? ['default', ...efforts] : efforts;
    setOptions(effSelect, choices.map(v => [v, EFFORT_LABELS[v] || v]), snap.effective?.effort || choices[0]);

    const inheritRow = this.q('#reasoning-inherit-row');
    inheritRow.hidden = scope !== 'room';
    this.q('#reasoning-inherit').checked = scope === 'room' && Boolean(snap.inherit);

    this.q('#reasoning-budget').value = snap.effective?.budget_tokens ?? '';
    this.q('#reasoning-fields').disabled = false;
    this.q('#reasoning-save').disabled = false;
    this.syncReasoningInputs();
  }

  syncReasoningInputs() {
    const snap = this.extras?.reasoning?.[this.reasoningScope];
    const caps = snap?.capabilities || {};
    const inherited = this.reasoningScope === 'room' && this.q('#reasoning-inherit').checked;
    const effort = this.q('#reasoning-effort').value;
    this.q('#reasoning-effort').disabled = inherited;
    const showBudget = !inherited && Boolean(caps.budget) && effort === 'budget';
    this.q('#reasoning-budget-row').hidden = !showBudget;
    this.q('#reasoning-budget').disabled = !showBudget;
  }

  async saveReasoning() {
    const room = this.room();
    if (!room) return;
    const status = this.q('#reasoning-status');
    const btn = this.q('#reasoning-save');
    btn.disabled = true;
    status.textContent = '保存中…';
    try {
      const inherit = this.reasoningScope === 'room' && this.q('#reasoning-inherit').checked;
      const effort = this.q('#reasoning-effort').value;
      const rawBudget = this.q('#reasoning-budget').value.trim();
      const payload = {
        scope: this.reasoningScope,
        inherit,
        effort: inherit ? null : effort,
        budget_tokens: !inherit && effort === 'budget' && rawBudget ? Number(rawBudget) : null,
      };
      this.extras = await this.api.saveReasoningSettings(room, payload);
      this.renderAll();
      status.textContent = '推論設定を保存しました。';
    } catch (error) {
      status.textContent = error.apiMessage || '推論設定を保存できませんでした。';
    } finally {
      btn.disabled = false;
    }
  }

  renderGeneration() {
    if (!this.extras) return;
    const g = this.extras.generation;
    const l = this.extras.local_gguf;
    this.q('#gen-temperature').value = g.temperature;
    this.q('#gen-top-p').value = g.top_p;
    this.q('#gen-max-tokens').value = g.max_output_tokens ?? '';
    this.q('#gen-safety-harassment').value = g.safety_block_threshold_harassment;
    this.q('#gen-safety-hate').value = g.safety_block_threshold_hate_speech;
    this.q('#gen-safety-sexual').value = g.safety_block_threshold_sexually_explicit;
    this.q('#gen-safety-dangerous').value = g.safety_block_threshold_dangerous_content;
    this.q('#gen-local-path').value = l.local_model_path || '';
    this.q('#gen-local-nctx').value = l.local_n_ctx || 4096;
    this.q('#generation-fields').disabled = false;
    this.q('#generation-save').disabled = false;
  }

  async saveGeneration() {
    const room = this.room();
    if (!room) return;
    const status = this.q('#generation-status');
    const btn = this.q('#generation-save');
    btn.disabled = true;
    status.textContent = '保存中…';
    try {
      const maxTokRaw = this.q('#gen-max-tokens').value.trim();
      const nctxRaw = this.q('#gen-local-nctx').value.trim();
      const payload = {
        temperature: Number(this.q('#gen-temperature').value),
        top_p: Number(this.q('#gen-top-p').value),
        max_output_tokens: maxTokRaw ? Number(maxTokRaw) : null,
        safety_block_threshold_harassment: this.q('#gen-safety-harassment').value,
        safety_block_threshold_hate_speech: this.q('#gen-safety-hate').value,
        safety_block_threshold_sexually_explicit: this.q('#gen-safety-sexual').value,
        safety_block_threshold_dangerous_content: this.q('#gen-safety-dangerous').value,
        local_model_path: this.q('#gen-local-path').value,
        local_n_ctx: nctxRaw ? Number(nctxRaw) : 4096,
      };
      this.extras = await this.api.saveGenerationSettings(room, payload);
      this.renderAll();
      status.textContent = '生成パラメータを保存しました。';
    } catch (error) {
      status.textContent = error.apiMessage || '生成パラメータを保存できませんでした。';
    } finally {
      btn.disabled = false;
    }
  }

  renderExplicitCache() {
    if (!this.extras) return;
    const c = this.extras.explicit_cache;
    this.q('#explicit-cache-enabled').checked = Boolean(c.enabled);
    this.q('#explicit-cache-ttl').value = c.ttl_minutes;
    this.q('#explicit-cache-tools').value = c.tool_limit;
    this.q('#explicit-cache-reason').textContent = c.disabled_reason
      ? (CACHE_DISABLED_LABELS[c.disabled_reason] || c.disabled_reason)
      : 'Explicit キャッシュは現在利用可能です。';
    const activeEl = this.q('#explicit-cache-active');
    if (c.active_cache) {
      activeEl.hidden = false;
      activeEl.textContent = `作成済みキャッシュ: ${c.active_cache.cache_name}（ツール ${c.active_cache.tool_count}件 / 期限: ${c.active_cache.expires_at || '-'}）`;
    } else {
      activeEl.hidden = true;
      activeEl.textContent = '';
    }
    this.q('#explicit-cache-fields').disabled = false;
    this.q('#explicit-cache-save').disabled = false;
    this.q('#explicit-cache-pause').disabled = !c.enabled;
    this.q('#explicit-cache-delete').disabled = false;
  }

  async saveExplicitCache(action) {
    const room = this.room();
    if (!room) return;
    if (action === 'delete' && !confirm('このルームの Explicit キャッシュを削除し、設定を無効にしますか？')) return;
    const status = this.q('#explicit-cache-status');
    status.textContent = '更新中…';
    try {
      const payload = {
        action,
        enabled: action === 'save' ? this.q('#explicit-cache-enabled').checked : false,
        ttl_minutes: Number(this.q('#explicit-cache-ttl').value || 30),
        tool_limit: Number(this.q('#explicit-cache-tools').value || 12),
      };
      this.extras = await this.api.saveExplicitCacheSettings(room, payload);
      this.renderAll();
      status.textContent = action === 'delete' ? 'キャッシュを削除しました。'
        : action === 'pause' ? 'キャッシュを一時停止しました。'
          : 'キャッシュ設定を保存しました。';
    } catch (error) {
      status.textContent = error.apiMessage || 'キャッシュ設定を更新できませんでした。';
    }
  }

  renderMediaSearch() {
    if (!this.mediaSearch) return;
    const m = this.mediaSearch;
    this.q('#media-image-provider').value = m.image_generation_provider;
    setOptions(
      this.q('#media-image-gemini-key'),
      [['', '現在選択中のキーを使う'], ...m.gemini_key_names.map(k => [k, k])],
      m.image_generation_api_key_name,
    );
    this.q('#media-image-gemini-model').value = m.image_generation_model;

    setOptions(
      this.q('#media-image-openai-profile'),
      [['', '（プロファイル未選択）'], ...m.openai_profile_names.map(p => [p, p])],
      m.image_generation_openai_profile,
    );
    this.q('#media-image-openai-model').value = m.image_generation_openai_model;
    this.q('#media-image-pollinations-model').value = m.image_generation_pollinations_model;
    this.q('#media-image-hf-model').value = m.image_generation_huggingface_model;

    this.renderImageChoices();

    this.q('#media-search-provider').value = m.search_provider;
    this.q('#media-search-model').value = m.search_model;
    renderImageModels(this.q('#media-search-model-preset'), this.q('#media-search-model'), this.fetchedSearchModels ?? m.search_model_options);
    this.q('#media-search-fetch-status').textContent = '';

    this.q('#media-search-fields').disabled = false;
    this.q('#media-search-save').disabled = false;
    this.syncMediaProviderRows();
  }

  renderImageChoices() {
    const avail = this.mediaSearch.available_image_models || {};
    const profile = this.q('#media-image-openai-profile').value;
    for (const [key, models] of Object.entries({
      gemini: avail.gemini, openai: avail.openai_profiles?.[profile] ?? avail.openai,
      pollinations: avail.pollinations, hf: avail.huggingface,
    })) {
      renderImageModels(this.q('#media-image-' + key + '-list'), this.q('#media-image-' + key + '-model'), models || []);
    }
  }

  syncMediaProviderRows() {
    this.q('#media-search-google-row').hidden = this.q('#media-search-provider').value !== 'google';
    const provider = this.q('#media-image-provider').value;
    this.q('#media-image-gemini-row').hidden = provider !== 'gemini';
    this.q('#media-image-openai-row').hidden = provider !== 'openai';
    this.q('#media-image-pollinations-row').hidden = provider !== 'pollinations';
    this.q('#media-image-hf-row').hidden = provider !== 'huggingface';
    this.q('#media-image-fetch').disabled = provider === 'disabled' || Boolean(this.fetchingModels);
  }

  async fetchSearchModels() {
    const room = this.room(), epoch = this.epoch(), media = this.mediaSearch;
    if (!room || !media) return;
    const current = () => this.epoch() === epoch && this.room() === room && this.mediaSearch === media;
    const btn = this.q('#media-search-fetch');
    const status = this.q('#media-search-fetch-status');
    btn.disabled = true;
    status.textContent = '検索用モデル一覧を取得中…';
    try {
      const {revision} = await this.api.modelSettings(room);
      if (!current()) return;
      const {models} = await this.api.refreshConversationModels(room, {
        scope: 'common', provider: 'google', connection: null, revision,
      });
      if (!current()) return;
      this.fetchedSearchModels = models;
      renderImageModels(this.q('#media-search-model-preset'), this.q('#media-search-model'), models);
      status.textContent = `検索用モデル一覧を取得しました（${models.length}件）。`;
    } catch (error) {
      if (current()) status.textContent = error.apiMessage || '検索用モデル一覧を取得できませんでした。';
    } finally {
      btn.disabled = false;
    }
  }

  async fetchImageModels() {
    const provider = this.q('#media-image-provider').value;
    if (provider === 'disabled') return;
    const status = this.q('#media-search-status');
    const btn = this.q('#media-image-fetch');
    const media = this.mediaSearch;
    const epoch = this.epoch();
    const request = this.fetchingModels = {};
    const current = () => this.fetchingModels === request && this.mediaSearch === media && epoch === this.epoch();
    btn.disabled = true;
    status.textContent = '画像モデル一覧を取得中…';
    try {
      const result = await this.api.fetchImageModels({
        provider,
        api_key_name: this.q('#media-image-gemini-key').value,
        openai_profile_name: this.q('#media-image-openai-profile').value,
      });
      if (!current()) return;
      media.available_image_models = result.available_image_models;
      this.renderImageChoices();
      status.textContent = `画像モデル一覧を取得しました（${result.fetched_models.length}件）。`;
    } catch (error) {
      if (current()) status.textContent = error.apiMessage || '画像モデル一覧を取得できませんでした。';
    } finally {
      if (this.fetchingModels === request) {
        this.fetchingModels = null;
        if (this.mediaSearch) this.syncMediaProviderRows();
      }
    }
  }

  async saveMediaSearch() {
    const status = this.q('#media-search-status');
    const btn = this.q('#media-search-save');
    btn.disabled = true;
    status.textContent = '保存中…';
    try {
      const payload = {
        image_generation_provider: this.q('#media-image-provider').value,
        image_generation_api_key_name: this.q('#media-image-gemini-key').value,
        image_generation_model: this.q('#media-image-gemini-model').value.trim(),
        image_generation_openai_profile: this.q('#media-image-openai-profile').value,
        image_generation_openai_model: this.q('#media-image-openai-model').value.trim(),
        image_generation_pollinations_model: this.q('#media-image-pollinations-model').value.trim(),
        image_generation_huggingface_model: this.q('#media-image-hf-model').value.trim(),
        search_provider: this.q('#media-search-provider').value,
        search_model: this.q('#media-search-model').value.trim(),
      };
      this.mediaSearch = await this.api.saveMediaSearchSettings(payload);
      this.renderMediaSearch();
      status.textContent = '画像生成・Web検索設定を保存しました。';
    } catch (error) {
      status.textContent = error.apiMessage || '画像生成・Web検索設定を保存できませんでした。';
    } finally {
      btn.disabled = false;
    }
  }
}
