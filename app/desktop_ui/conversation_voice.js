import {getTtsMode, setTtsMode} from './voice_io.js';

const FIELD_KEYS = [
  'display_thoughts',
  'send_thoughts',
  'tts_provider',
  'tts_profile_name',
  'tts_model',
  'tts_voice',
  'voice_style_prompt',
  'tts_voice_speed',
  'tts_voice_pitch',
  'tts_voice_intonation',
  'tts_voice_volume',
];

const LOCAL_PARAM_KEYS = [
  'tts_voice_speed',
  'tts_voice_pitch',
  'tts_voice_intonation',
  'tts_voice_volume',
];

const DEFAULT_LOCAL_PROVIDERS = ['aivisspeech', 'coeiroink', 'voicevox'];

export class ConversationVoiceView {
  constructor({api, host, room, epoch, back, name, voiceIO = null, onChanged = () => {}}) {
    Object.assign(this, {api, host, room, epoch, name, voiceIO, onChanged});
    host.innerHTML = `
      <button id="conversation-voice-back" class="text-button" type="button">← 設定の分類へ戻る</button>
      <header class="settings-detail-header"><div><p id="conversation-voice-room"></p><h2>会話・音声</h2><p>思考ログの表示・送信と、音声読み上げ（TTS）を設定します。</p></div></header>
      <form class="settings-editor">
        <fieldset class="room-write-fields">
          <legend>思考ログ</legend>
          <label><input type="checkbox" name="display_thoughts"> 思考過程 [THOUGHT] を会話に表示する</label>
          <label><input type="checkbox" name="send_thoughts"> 思考過程をAPIへ送信する</label>
        </fieldset>
        <fieldset class="room-write-fields">
          <legend>音声読み上げ（TTS）</legend>
          <label class="settings-field">読み上げ方式（このブラウザに保存） <select id="tts-playback-mode"><option value="trim">先頭を再生（長文は切り詰め）</option><option value="split">分割して連続再生</option></select></label>
          <label class="settings-field">音声プロバイダー <select name="tts_provider"></select></label>
          <div id="tts-profile-row" hidden><label class="settings-field">OpenAI互換プロファイル <select name="tts_profile_name"></select></label></div>
          <div class="settings-field tts-model-field">
            <div class="tts-model-header">
              <label for="tts-model-preset">モデル / エンジンURL</label>
              <button id="tts-gemini-models-refresh" type="button" class="soft-button" hidden>🔄 最新モデルを取得</button>
            </div>
            <select id="tts-model-preset" aria-label="モデル候補"></select>
            <input type="text" name="tts_model" list="tts-model-options" maxlength="500" placeholder="モデルIDまたはエンジンURL">
            <datalist id="tts-model-options"></datalist>
            <small id="tts-models-status" role="status"></small>
          </div>
          <label class="settings-field">話者（候補選択またはID入力） <select id="tts-voice-preset"></select><input type="text" name="tts_voice" maxlength="500" placeholder="話者IDまたはプリセット"></label>
          <label class="settings-field">音声スタイル・指示プロンプト <textarea name="voice_style_prompt" rows="2" maxlength="2000" placeholder="例：落ち着いた優しい声でゆっくり"></textarea></label>
          <div id="tts-local-params" hidden>
            <label class="settings-field">話速 <input type="number" name="tts_voice_speed" min="0.5" max="2.0" step="0.05" required></label>
            <label class="settings-field">音高 <input type="number" name="tts_voice_pitch" min="-0.15" max="0.15" step="0.01" required></label>
            <label class="settings-field">抑揚 <input type="number" name="tts_voice_intonation" min="0.0" max="2.0" step="0.05" required></label>
            <label class="settings-field">音量 <input type="number" name="tts_voice_volume" min="0.5" max="2.0" step="0.05" required></label>
          </div>
        </fieldset>
        <div class="model-settings-actions desktop-action-row">
          <button id="conversation-voice-reload" type="button" class="secondary-button">最新の設定を確認</button>
          <button id="conversation-voice-discard" type="button" class="text-button">変更を取り消す</button>
          <button id="conversation-voice-save" type="submit" class="primary-button" disabled>保存する</button>
        </div>
        <p id="conversation-voice-status" role="status"></p>
      </form>
      <section class="settings-card" aria-label="読み上げ試聴テスト">
        <h3>試聴テスト</h3>
        <p>保存済みの設定を使って音声をテスト再生します。</p>
        <label class="settings-field">テスト文 <input id="tts-sample-text" type="text" maxlength="500" value="こんにちは。音声読み上げのテストです。"></label>
        <div class="desktop-action-row"><button id="tts-sample-play" type="button" class="soft-button">🔊 現在の保存設定で試聴</button><button id="tts-sample-stop" type="button" class="secondary-button">■ 停止</button></div>
        <p id="tts-sample-status" role="status"></p>
      </section>`;

    this.find = id => host.querySelector(`#${id}`);
    this.form = host.querySelector('form');
    this.fields = Object.fromEntries(FIELD_KEYS.map(key => [key, this.form.elements.namedItem(key)]));

    this.find('conversation-voice-back').onclick = back;
    this.find('conversation-voice-reload').onclick = () => this.load();
    this.find('conversation-voice-discard').onclick = () => {
      const state = this.state();
      if (!state?.snapshot || state.busy) return;
      state.changes = {};
      state.message = '';
      state.conflict = false;
      this.render();
    };

    const playbackSelect = this.find('tts-playback-mode');
    playbackSelect.value = getTtsMode() === 'split' ? 'split' : 'trim';
    playbackSelect.addEventListener('change', () => setTtsMode(playbackSelect.value));

    const modelPreset = this.find('tts-model-preset');
    modelPreset.addEventListener('change', () => {
      if (!modelPreset.value) return;
      this.fields.tts_model.value = modelPreset.value;
      this.change(this.fields.tts_model);
    });

    const presetSelect = this.find('tts-voice-preset');
    presetSelect.addEventListener('change', () => {
      if (!presetSelect.value) return;
      this.fields.tts_voice.value = presetSelect.value;
      this.change(this.fields.tts_voice);
    });

    this.find('tts-gemini-models-refresh').onclick = () => void this.refreshGeminiModels();
    this.find('tts-sample-play').onclick = () => void this.playSample();
    this.find('tts-sample-stop').onclick = () => this.stopSample();

    this.form.oninput = event => this.change(event.target);
    this.form.onchange = event => this.change(event.target);
    this.form.onsubmit = event => {
      event.preventDefault();
      void this.save();
    };

    this.reset();
  }

  reset() {
    this.active = false;
    this.states = new Map();
    const sampleStatus = this.find('tts-sample-status');
    if (sampleStatus) sampleStatus.textContent = '';
    const modelsStatus = this.find('tts-models-status');
    if (modelsStatus) modelsStatus.textContent = '';
    this.render();
  }

  setActive(active) {
    if (this.active === active) return;
    this.active = active;
    if (active) void this.load();
  }

  roomChanged() {
    const sampleStatus = this.find('tts-sample-status');
    if (sampleStatus) sampleStatus.textContent = '';
    const modelsStatus = this.find('tts-models-status');
    if (modelsStatus) modelsStatus.textContent = '';
    if (this.active) void this.load();
  }

  state(room = this.room()) {
    if (!room) return null;
    if (!this.states.has(room)) {
      this.states.set(room, {changes: {}, snapshot: null, busy: false, fetchingModels: false, conflict: false, message: ''});
    }
    return this.states.get(room);
  }

  current(room, epoch) {
    return room === this.room() && epoch === this.epoch();
  }

  async load() {
    const room = this.room(), epoch = this.epoch(), state = this.state(room);
    if (!state || state.busy) {
      this.render();
      return;
    }
    state.busy = true;
    state.message = '設定を取得中…';
    this.render();
    try {
      const snapshot = await this.api.conversationVoice(room);
      const old = state.snapshot;
      if (old && old.revision !== snapshot.revision) {
        state.conflict = Object.keys(state.changes).some(key => old.values[key] !== snapshot.values[key]);
      } else if (old) {
        state.conflict = false;
      }
      state.snapshot = snapshot;
      state.message = state.conflict
        ? 'この端末で調整した項目が別の画面で変更されました。変更を取り消してから調整してください。'
        : '';
    } catch {
      state.message = '設定を取得できませんでした。';
    } finally {
      state.busy = false;
      if (this.current(room, epoch)) this.render();
    }
  }

  setFieldChange(state, key, value) {
    if (value === state.snapshot.values[key] || Number.isNaN(value)) {
      delete state.changes[key];
    } else {
      state.changes[key] = value;
    }
  }

  syncModelPreset(models, currentModel = '') {
    const list = Array.isArray(models) ? models : [];
    const datalist = this.find('tts-model-options');
    datalist.replaceChildren(...list.map(model => {
      const option = document.createElement('option');
      option.value = model;
      return option;
    }));

    const modelPreset = this.find('tts-model-preset');
    const modelOptions = list.map(model => new Option(model, model));
    const hasModel = currentModel !== '' && list.includes(currentModel);
    if (!hasModel) {
      modelOptions.unshift(new Option(currentModel ? '（カスタム入力）' : '（モデルを選択）', ''));
    }
    modelPreset.replaceChildren(...modelOptions);
    modelPreset.value = hasModel ? currentModel : '';
  }

  updateProviderOptions(snapshot, provider, currentVoice = '', currentModel = '') {
    const models = snapshot?.choices?.models_by_provider?.[provider] || [];
    this.syncModelPreset(models, currentModel);

    const voices = snapshot?.choices?.voices_by_provider?.[provider] || {};
    const preset = this.find('tts-voice-preset');
    const options = Object.entries(voices).map(([id, label]) => new Option(label, id));
    const hasPreset = currentVoice !== '' && Object.hasOwn(voices, currentVoice);
    if (!hasPreset) {
      options.unshift(new Option(currentVoice ? '（カスタム入力）' : '（話者を選択）', ''));
    }
    preset.replaceChildren(...options);
    preset.value = hasPreset ? currentVoice : '';
  }

  change(input) {
    const state = this.state(), key = input?.name;
    if (!state?.snapshot || !this.fields[key]) return;
    const value = input.type === 'checkbox'
      ? input.checked
      : input.type === 'number'
        ? input.valueAsNumber
        : input.value;
    this.setFieldChange(state, key, value);

    if (key === 'display_thoughts' && value === false) {
      if (state.snapshot.values.send_thoughts !== false) {
        state.changes.send_thoughts = false;
      } else {
        delete state.changes.send_thoughts;
      }
    } else if (key === 'send_thoughts' && this.fields.display_thoughts.checked === false) {
      if (state.snapshot.values.send_thoughts !== false) {
        state.changes.send_thoughts = false;
      } else {
        delete state.changes.send_thoughts;
      }
    }

    if (key === 'tts_provider') {
      const models = state.snapshot.choices?.models_by_provider?.[value] || [];
      const voices = state.snapshot.choices?.voices_by_provider?.[value] || {};
      const voiceIds = Object.keys(voices);
      if (models.length && !models.includes(this.fields.tts_model.value)) {
        this.fields.tts_model.value = models[0];
        this.setFieldChange(state, 'tts_model', models[0]);
      }
      if (voiceIds.length && !Object.hasOwn(voices, this.fields.tts_voice.value)) {
        this.fields.tts_voice.value = voiceIds[0];
        this.setFieldChange(state, 'tts_voice', voiceIds[0]);
      }
      this.updateProviderOptions(state.snapshot, value, this.fields.tts_voice.value, this.fields.tts_model.value);
    } else if (key === 'tts_voice') {
      const provider = state.changes.tts_provider ?? state.snapshot.values.tts_provider;
      this.updateProviderOptions(state.snapshot, provider, String(value ?? ''), this.fields.tts_model.value);
    } else if (key === 'tts_model') {
      const provider = state.changes.tts_provider ?? state.snapshot.values.tts_provider;
      const models = state.snapshot.choices?.models_by_provider?.[provider] || [];
      this.syncModelPreset(models, String(value ?? ''));
    }

    this.updateControls(state);
  }

  updateControls(state) {
    const values = {...state?.snapshot?.values, ...state?.changes};
    const showThoughts = values.display_thoughts !== false;
    const localProviders = state?.snapshot?.choices?.local_providers || DEFAULT_LOCAL_PROVIDERS;
    const isLocal = localProviders.includes(values.tts_provider);
    const isOpenAiCompat = values.tts_provider === 'openai_compatible';
    const isGemini = values.tts_provider === 'gemini';

    this.fields.send_thoughts.disabled = !showThoughts;
    if (!showThoughts) this.fields.send_thoughts.checked = false;

    this.find('tts-profile-row').hidden = !isOpenAiCompat;
    this.fields.tts_profile_name.disabled = !isOpenAiCompat;

    const refreshBtn = this.find('tts-gemini-models-refresh');
    refreshBtn.hidden = !isGemini;
    refreshBtn.disabled = !isGemini || !state?.snapshot || state.busy || Boolean(state.fetchingModels);

    this.find('tts-local-params').hidden = !isLocal;
    for (const key of LOCAL_PARAM_KEYS) {
      this.fields[key].disabled = !isLocal;
    }

    const dirty = Object.keys(state?.changes || {}).length > 0;
    this.find('conversation-voice-save').disabled = !state?.snapshot || state.busy || state.conflict || !dirty;
    this.find('conversation-voice-status').textContent = state?.message || (dirty ? '未保存の変更があります。' : '');
  }

  render() {
    const state = this.state(), snapshot = state?.snapshot;
    this.find('conversation-voice-room').textContent = snapshot?.room_name || (state ? this.name() : 'ルーム未選択');
    for (const fieldset of this.form.querySelectorAll('fieldset')) {
      fieldset.disabled = !snapshot || state.busy;
    }
    this.find('conversation-voice-reload').disabled = !state || state.busy;
    this.find('conversation-voice-discard').disabled = !snapshot || state.busy;

    const playbackSelect = this.find('tts-playback-mode');
    playbackSelect.value = getTtsMode() === 'split' ? 'split' : 'trim';

    const values = {...snapshot?.values, ...state?.changes};

    const providers = snapshot?.choices?.providers || {};
    this.fields.tts_provider.replaceChildren(...Object.entries(providers).map(([id, label]) => new Option(label, id)));
    if (values.tts_provider != null && !Object.hasOwn(providers, values.tts_provider)) {
      this.fields.tts_provider.add(new Option(String(values.tts_provider), String(values.tts_provider)));
    }

    const profiles = snapshot?.choices?.openai_profiles || [];
    const profileOptions = [new Option('（未選択）', ''), ...profiles.map(profile => new Option(profile, profile))];
    this.fields.tts_profile_name.replaceChildren(...profileOptions);
    if (values.tts_profile_name && !profiles.includes(values.tts_profile_name)) {
      this.fields.tts_profile_name.add(new Option(String(values.tts_profile_name), String(values.tts_profile_name)));
    }

    for (const key of FIELD_KEYS) {
      const input = this.fields[key];
      const value = values[key];
      if (input.type === 'checkbox') input.checked = value === true;
      else input.value = value ?? '';
    }

    this.updateProviderOptions(snapshot, values.tts_provider, String(values.tts_voice ?? ''), String(values.tts_model ?? ''));
    this.updateControls(state);
  }

  async refreshGeminiModels() {
    const room = this.room(), epoch = this.epoch(), state = this.state(room);
    if (!room || !state?.snapshot || state.busy || state.fetchingModels) return;
    const status = this.find('tts-models-status');
    state.fetchingModels = true;
    status.textContent = '最新のGemini TTSモデルを取得中…';
    this.updateControls(state);
    try {
      const result = await this.api.refreshGeminiTtsModels(room);
      if (!this.current(room, epoch)) return;
      const models = Array.isArray(result?.models) ? result.models : [];
      if (!state.snapshot.choices.models_by_provider) state.snapshot.choices.models_by_provider = {};
      state.snapshot.choices.models_by_provider.gemini = models;
      const activeProvider = state.changes.tts_provider ?? state.snapshot.values.tts_provider;
      if (activeProvider === 'gemini') {
        this.syncModelPreset(models, this.fields.tts_model.value);
      }
      status.textContent = `最新のGemini TTSモデルを${result?.fetched_count ?? models.length}件取得しました。`;
    } catch (error) {
      if (this.current(room, epoch)) {
        status.textContent = error?.apiMessage || 'Gemini TTSモデル一覧を取得できませんでした。';
      }
    } finally {
      state.fetchingModels = false;
      if (this.current(room, epoch)) this.updateControls(state);
    }
  }

  async save() {
    const room = this.room(), epoch = this.epoch(), state = this.state(room);
    if (!state?.snapshot || this.find('conversation-voice-save').disabled) return;
    state.busy = true;
    state.message = '保存中…';
    this.render();
    let saved = false;
    try {
      state.snapshot = await this.api.conversationVoice(room, {
        revision: state.snapshot.revision,
        changes: state.changes,
      });
      state.changes = {};
      state.conflict = false;
      state.message = '保存しました。';
      saved = true;
    } catch (error) {
      state.conflict = error?.code === 'conversation_voice_conflict';
      state.message = error?.apiMessage || '設定を保存できませんでした。';
    } finally {
      state.busy = false;
      if (this.current(room, epoch)) this.render();
    }
    if (saved && this.current(room, epoch)) {
      this.onChanged(state.snapshot);
    }
  }

  async playSample() {
    const status = this.find('tts-sample-status');
    const sampleInput = this.find('tts-sample-text');
    if (!this.room()) {
      status.textContent = 'ルームを選択してから試聴してください。';
      return;
    }
    if (!this.voiceIO || typeof this.voiceIO.speak !== 'function') {
      status.textContent = '音声再生機能が利用できません。';
      return;
    }
    const text = sampleInput.value.trim();
    if (!text) {
      status.textContent = 'テスト文を入力してください。';
      return;
    }
    status.textContent = '試聴音声を生成中…';
    try {
      await this.voiceIO.speak({text, mode: getTtsMode(), label: '試聴'});
      if (status.textContent === '試聴音声を生成中…') {
        status.textContent = '';
      }
    } catch (error) {
      status.textContent = error?.apiMessage || error?.message || '試聴に失敗しました。';
    }
  }

  stopSample() {
    this.voiceIO?.stopPlayback?.();
    this.find('tts-sample-status').textContent = '試聴を停止しました。';
  }
}
