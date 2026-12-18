const providers = {
  google:'Gemini', openai:'OpenAI互換', openai_official:'OpenAI公式', anthropic:'Anthropic', local:'ローカル',
};
const sources = {room:'ルーム個別', common:'アプリ共通', conversation:'このルームの会話モデル'};
const tiers = {read:'読み取り', write:'読み書き', full:'フル'};
const splitLines = val => String(val || '').split(/[\n,]/).map(v => v.trim()).filter(Boolean);

function modelPicker(name, label) {
  return `<div data-picker="${name}">
    <label>${name === 'model' ? 'モデル候補' : '自動レビューのモデル候補'}<select></select></label>
    <label>${label}ID（手入力可）<input name="${name}" maxlength="250" autocomplete="off" spellcheck="false"></label>
    <button type="button" class="secondary-button">モデル一覧を取得</button>
    <span aria-live="polite"></span>
  </div>`;
}

export class DelegationSettings {
  constructor({api, root, room, name, epoch}) {
    Object.assign(this,{api,root,room,name,epoch});
    root.innerHTML = `
      <h4>委任設定</h4><p data-effective></p><p data-scope></p>
      <div class="desktop-tabs" data-scope-tabs role="group" aria-label="委任設定の範囲">
        <button type="button" data-tab="common">アプリ共通</button>
        <button type="button" data-tab="room">このルーム</button>
        <button type="button" data-tab="contract">Persona Contract</button>
      </div>
      <div class="management-actions desktop-action-row">
        <button type="button" class="secondary-button" data-reload>設定を読み直す</button>
      </div>
      <p role="status"></p>`;
    this.find = selector => root.querySelector(selector);
    this.forms = {};
    for (const scope of ['common','room','contract']) {
      const form = document.createElement('form');
      if (scope === 'contract') {
        form.innerHTML = `<fieldset>
          <label><input type="checkbox" name="enabled"> Persona Contract を有効にする</label>
          <label>ペルソナ名<input name="persona_name" maxlength="120"></label>
          <label>ユーザー表示名<input name="user_display_name" maxlength="120"></label>
          <label>推奨する呼称（改行・カンマ区切り）<textarea name="preferred_address_terms" rows="2"></textarea></label>
          <label>禁止する呼称（改行・カンマ区切り）<textarea name="forbidden_address_terms" rows="2"></textarea></label>
          <label>必須語句（改行・カンマ区切り）<textarea name="required_terms" rows="2"></textarea></label>
          <label>禁止語句（改行・カンマ区切り）<textarea name="forbidden_terms" rows="2"></textarea></label>
          <label>口調ルール（改行・カンマ区切り）<textarea name="tone_rules" rows="3"></textarea></label>
          <label>禁止語句の判定レベル
            <select name="forbidden_terms_severity"><option value="error">エラー</option><option value="warning">警告</option><option value="info">情報</option></select>
          </label>
          <label>必須語句の判定レベル
            <select name="required_terms_severity"><option value="error">エラー</option><option value="warning">警告</option><option value="info">情報</option></select>
          </label>
          <label>呼称の判定レベル
            <select name="address_terms_severity"><option value="error">エラー</option><option value="warning">警告</option><option value="info">情報</option></select>
          </label>
          <button type="submit" class="primary-button">保存する</button></fieldset>`;
      } else {
        const fields = scope === 'common' ? `
          <label>同時実行数<input type="number" name="max_concurrent_tasks" min="1" max="4" required></label>
          <label>最大ターン数<input type="number" name="max_turns" min="3" max="50" required></label>
          <label>タイムアウト（秒）<input type="number" name="timeout_seconds" min="30" max="7200" required></label>
          <label><input type="checkbox" name="deleg_auto_tune_limits"> タスク種別に応じて上限を自動調整</label>
          <details class="delegation-advanced">
            <summary>完了時の自動起動安全上限・用途別モデル層</summary>
            <label>完了起動の連鎖上限（0〜10）<input type="number" name="wake_chain_max_depth" min="0" max="10" required></label>
            <label>1日あたりの自動起動上限（0〜100）<input type="number" name="wake_daily_cap" min="0" max="100" required></label>
            <label>自動起動の最小間隔（分・0〜1440）<input type="number" name="wake_min_interval_minutes" min="0" max="1440" required></label>
            <label>ディープリサーチのモデル層<select name="tier_deep_research"><option value="fast">fast</option><option value="balanced">balanced</option><option value="deep">deep</option></select></label>
            <label>アンソロジーのモデル層<select name="tier_anthology"><option value="fast">fast</option><option value="balanced">balanced</option><option value="deep">deep</option></select></label>
            <label>自動レビューのモデル層<select name="tier_review"><option value="fast">fast</option><option value="balanced">balanced</option><option value="deep">deep</option></select></label>
          </details>` : `
          <label><input type="checkbox" name="enabled"> このルームで委任を有効にする</label>
          <label><input type="checkbox" name="wake_on_completion"> 完了時にペルソナを自動で起動する</label>
          <p data-quiet></p>
          <label><input type="checkbox" name="wake_respect_quiet_hours"> 通知禁止時間帯は完了時の自動起動を抑止</label>
          <label>プロジェクト作業の権限ティア
            <select name="permission_tier">
              <option value="read">読み取り（Read/Glob/Grep）</option>
              <option value="write">読み書き（root_path内のみ）</option>
              <option value="full">フル（Bash許可）</option>
            </select>
          </label>
          <label><input type="checkbox" name="allow_web_tools"> Web検索・取得ツールを許可</label>`;
        const reviewFields = scope === 'room' ? `
          <details class="delegation-advanced">
            <summary>自動レビュー設定</summary>
            <label>自動レビュー反復回数（0=無効, 最大3）<input type="number" name="deleg_review_iterations" min="0" max="3" required></label>
            <label>自動レビュー接続種別<select name="deleg_review_provider_cat"></select></label>
            <label data-review-connection>自動レビュー接続先<select name="deleg_review_openai_profile"></select></label>
            ${modelPicker('deleg_review_model','自動レビュー使用モデル')}
          </details>` : '';
        form.innerHTML = `<fieldset>
          ${fields}
          <label>委任プロバイダー<select name="provider"></select></label>
          <label data-connection>接続先<select name="connection"></select></label>
          ${modelPicker('model','委任モデル')}
          ${reviewFields}
          <button type="submit" class="primary-button">保存する</button></fieldset>`;
        form.elements.provider.onchange = form.elements.connection.onchange = () => this.updateChoices(scope);
        if (scope === 'room') {
          form.elements.deleg_review_provider_cat.onchange =
            form.elements.deleg_review_openai_profile.onchange = () => this.updateChoices(scope, true);
        }
      }
      this.forms[scope] = form;
      form.onsubmit = event => {
        event.preventDefault();
        if (scope === 'contract') {
          const el = form.elements;
          void this.load('contract', {
            revision: form.dataset.revision,
            enabled: el.enabled.checked,
            persona_name: el.persona_name.value.trim(),
            user_display_name: el.user_display_name.value.trim(),
            preferred_address_terms: splitLines(el.preferred_address_terms.value),
            forbidden_address_terms: splitLines(el.forbidden_address_terms.value),
            required_terms: splitLines(el.required_terms.value),
            forbidden_terms: splitLines(el.forbidden_terms.value),
            tone_rules: splitLines(el.tone_rules.value),
            forbidden_terms_severity: el.forbidden_terms_severity.value,
            required_terms_severity: el.required_terms_severity.value,
            address_terms_severity: el.address_terms_severity.value,
          });
          return;
        }
        const body = Object.fromEntries(new FormData(form));
        body.revision = form.dataset.revision;
        if (scope === 'common') {
          body.deleg_auto_tune_limits = form.elements.deleg_auto_tune_limits.checked;
          body.task_model_tiers = {
            deep_research: form.elements.tier_deep_research.value,
            anthology: form.elements.tier_anthology.value,
            review: form.elements.tier_review.value,
          };
          delete body.tier_deep_research;
          delete body.tier_anthology;
          delete body.tier_review;
        }
        if (scope === 'room') {
          body.enabled = form.elements.enabled.checked;
          body.wake_on_completion = form.elements.wake_on_completion.checked;
          body.wake_respect_quiet_hours = form.elements.wake_respect_quiet_hours.checked;
          body.allow_web_tools = form.elements.allow_web_tools.checked;
        }
        void this.load(scope, body);
      };
      root.append(form);
      this.find('[data-tab='+scope+']').onclick = () => this.select(scope);
    }
    this.find('[data-reload]').onclick = () => {
      if (!this.snapshot || confirm('入力中の変更を取り消して保存済みの設定を読み直しますか？')) void this.load();
    };
    this.select('common');
  }

  select(scope) {
    for (const [key,form] of Object.entries(this.forms)) {
      form.hidden = key !== scope;
      this.find('[data-tab='+key+']').setAttribute('aria-pressed',String(key === scope));
    }
  }

  open() {
    this.context = {room:this.room(),epoch:this.epoch()};
    this.snapshot = null;
    this.busy = false;
    this.find('[data-effective]').textContent = this.name();
    this.find('[data-scope]').textContent = '';
    for (const form of Object.values(this.forms)) {
      form.reset();
      form.querySelector('fieldset').disabled = true;
    }
    this.find('[role=status]').textContent = '';
    this.select('common');
    void this.load();
  }

  close() { this.context = null; }

  current(context) {
    return this.context === context && this.room() === context.room && this.epoch() === context.epoch;
  }

  updateChoices(scope, review = false) {
    const form = this.forms[scope], fields = form.elements;
    const provider = (review ? fields.deleg_review_provider_cat : fields.provider).value;
    const profile = review ? fields.deleg_review_openai_profile : fields.connection;
    const hasProfile = ['openai','openai_official'].includes(provider);
    const connection = hasProfile ? profile.value || null : null;
    profile.closest('label').hidden = !hasProfile;
    const input = review ? fields.deleg_review_model : fields.model;
    const picker = input.closest('[data-picker]');
    const select = picker.querySelector('select'), button = picker.querySelector('button');
    const message = picker.querySelector('span');
    picker.hidden = !provider || provider === 'default';
    input.required = !review && !picker.hidden;
    button.hidden = !['google','openai','openai_official','anthropic'].includes(provider);
    button.disabled = false;
    message.textContent = '';
    const sync = () => { select.value = input.value; if (!select.value) select.value = ''; };
    const populate = models => {
      select.replaceChildren(new Option('候補から選択',''), ...models.map(value => new Option(value,value)));
      sync();
    };
    const choices = provider === 'openai' ? this.snapshot.profile_models[connection || this.snapshot.active_profile]
      : this.snapshot.models[provider];
    populate(choices || []);
    input.oninput = sync;
    select.onchange = () => { if (select.value) input.value = select.value; };
    const context = this.context;
    // 接続先の変更や再読込でハンドラが替わったら、以前の応答は反映しない。
    const current = () => this.current(context) && button.onclick === refresh;
    const refresh = async () => {
      if (!current() || button.disabled || this.busy) return;
      button.disabled = true;
      message.textContent = 'モデル一覧を取得中…';
      try {
        const {revision} = await this.api.modelSettings(context.room);
        if (!current()) return;
        const {models} = await this.api.refreshConversationModels(context.room, {
          scope:'internal', revision, provider, connection,
        });
        if (!current()) return;
        if (!models?.length) throw new Error('empty_catalog');
        populate(models);
        message.textContent = `モデル一覧を取得しました（${models.length}件）。`;
      } catch (error) {
        if (current()) message.textContent = error.apiMessage || 'モデル一覧を取得できませんでした。入力内容は保持しています。';
      } finally {
        if (current()) button.disabled = false;
      }
    };
    button.onclick = refresh;
  }

  fill(scope) {
    const form = this.forms[scope];
    if (scope === 'contract') {
      const c = this.snapshot.contract || {};
      form.dataset.revision = c.revision || '';
      form.elements.enabled.checked = Boolean(c.enabled);
      form.elements.persona_name.value = c.persona_name || '';
      form.elements.user_display_name.value = c.user_display_name || '';
      form.elements.preferred_address_terms.value = ((c.address_terms || {}).preferred || []).join('\n');
      form.elements.forbidden_address_terms.value = ((c.address_terms || {}).forbidden || []).join('\n');
      form.elements.required_terms.value = (c.required_terms || []).join('\n');
      form.elements.forbidden_terms.value = (c.forbidden_terms || []).join('\n');
      form.elements.tone_rules.value = (c.tone_rules || []).join('\n');
      const v = c.validation || {};
      form.elements.forbidden_terms_severity.value = v.forbidden_terms || 'error';
      form.elements.required_terms_severity.value = v.required_terms || 'warning';
      form.elements.address_terms_severity.value = v.address_terms || 'warning';
      return;
    }
    const current = this.snapshot[scope];
    form.dataset.revision = current.revision;
    const provider = current.provider === 'default' ? '' : current.provider;
    const choices = {...providers};
    if (provider && !(provider in choices)) choices[provider] = provider + '（旧設定）';
    form.elements.provider.replaceChildren(
      new Option(scope === 'room' ? 'アプリ共通に従う' : '各ルームの会話モデルを使う',''),
      ...Object.entries(choices).map(([value,label]) => new Option(label,value)),
    );
    const profiles = [...new Set([...this.snapshot.profiles, current.connection].filter(Boolean))];
    form.elements.connection.replaceChildren(new Option('現在の共通プロファイル',''),...profiles.map(value=>new Option(value,value)));
    if (scope === 'room') {
      form.elements.deleg_review_provider_cat.replaceChildren(
        new Option('委任の実行モデルと同じ','default'),
        ...Object.entries(providers).map(([value,label]) => new Option(label,value)),
      );
      const revProfiles = [...new Set([...this.snapshot.profiles, current.deleg_review_openai_profile].filter(Boolean))];
      form.elements.deleg_review_openai_profile.replaceChildren(
        new Option('現在の共通プロファイル',''),
        ...revProfiles.map(value => new Option(value,value)),
      );
    }
    for (const [key,value] of Object.entries({...current,provider})) {
      const field = form.elements.namedItem(key);
      if (!field) continue;
      if (field.type === 'checkbox') field.checked = Boolean(value);
      else field.value = value ?? '';
    }
    if (scope === 'common') {
      const tmt = current.task_model_tiers || {};
      form.elements.tier_deep_research.value = tmt.deep_research || 'deep';
      form.elements.tier_anthology.value = tmt.anthology || 'balanced';
      form.elements.tier_review.value = tmt.review || 'balanced';
    }
    this.updateChoices(scope);
    if (scope === 'room') this.updateChoices(scope, true);
  }

  async load(scope, body) {
    const context = this.context;
    if (!context?.room || !this.current(context) || this.busy) return;
    this.busy = true;
    const status = this.find('[role=status]');
    const reload = this.find('[data-reload]');
    status.textContent = scope ? '保存中…' : '読み込み中…';
    reload.disabled = true;
    for (const form of Object.values(this.forms)) form.querySelector('fieldset').disabled = true;
    try {
      const route = this.api.roomPath(context.room,'desktop-delegation-settings'+(scope ? '/'+scope : ''));
      const data = await this.api.get(route, scope ? {method:'PUT',body:JSON.stringify(body)} : {});
      if (!this.current(context) || data.room_id !== context.room) return;
      this.snapshot = data;
      for (const key of scope ? [scope] : Object.keys(this.forms)) this.fill(key);
      const actual = data.effective;
      const routeLabel = [providers[actual.provider] || actual.provider,actual.connection,actual.model].filter(Boolean).join(' / ');
      this.find('[data-effective]').textContent = this.name() + ' · 適用中 ' + (routeLabel || '未設定') + '（' +
        sources[actual.source] + '） · ' + actual.max_turns + 'ターン / ' + actual.timeout_seconds + '秒' +
        (actual.auto_tune ? '（上限の自動調整あり）' : '');
      const settings = data.scope;
      this.find('[data-scope]').textContent =
        '作業範囲 · プロジェクト探索 ' + (settings.project_path || '未設定') + '（' +
        (tiers[settings.project_tier] || settings.project_tier) + '） · アトリエ ' +
        (settings.atelier_enabled ? 'このルームのワークスペース（' + (tiers[settings.atelier_tier] || settings.atelier_tier) + '）' : '無効');
      this.find('[data-quiet]').textContent = actual.respect_quiet_hours
        ? '完了時の自動起動は、このルームの通知禁止時間帯を避けます。'
        : '現在の旧本体の設定では、通知禁止時間帯でも完了時に起動できます。';
      status.textContent = scope ? '保存しました。' : '';
    } catch (error) {
      if (this.current(context)) status.textContent = error.apiMessage || '委任設定を確認できませんでした。';
    } finally {
      if (this.current(context)) {
        this.busy = false;
        reload.disabled = false;
        for (const form of Object.values(this.forms)) form.querySelector('fieldset').disabled = !this.snapshot;
      }
    }
  }
}
