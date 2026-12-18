import {bindImageModel, renderImageModels} from './model_extras.js';

const PROVIDER_LABELS = {
  gemini: 'Gemini',
  openai: 'OpenAI互換',
  pollinations: 'Pollinations',
  huggingface: 'Hugging Face',
};

function createDialog(id, titleId, titleText, bodyHtml) {
  const dialog = document.createElement('dialog');
  dialog.id = id;
  dialog.className = 'room-control-dialog';
  dialog.setAttribute('aria-labelledby', titleId);
  dialog.innerHTML = `
    <div class="conversation-extras-dialog">
      <header class="conversation-extras-header">
        <h3 id="${titleId}">${titleText}</h3>
        <button type="button" class="secondary-button" data-close>閉じる</button>
      </header>
      ${bodyHtml}
    </div>`;
  document.body.append(dialog);
  return dialog;
}

function formatBytes(size) {
  const num = Number(size) || 0;
  if (num < 1024) return `${num} B`;
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KiB`;
  return `${(num / (1024 * 1024)).toFixed(2)} MiB`;
}

function sourceLabel(source) {
  switch (source) {
    case 'generated': return 'AI生成';
    case 'user_generated': return 'ユーザー生成';
    case 'legacy_attachment': return '旧添付';
    default: return '送信添付';
  }
}

export class PastAttachmentsDialog {
  constructor({api, room, epoch, onAttach}) {
    Object.assign(this, {api, room, epoch, onAttach});
    this.objectUrls = [];
    this.openSerial = 0;
    this.dialog = createDialog(
      'past-attachments-dialog',
      'past-attachments-title',
      '過去の添付・生成画像を再利用',
      `<p id="past-attachments-status" class="conversation-extras-status" role="status"></p>
       <ul id="past-attachments-list" class="past-attachment-list"></ul>`,
    );
    this.statusNode = this.dialog.querySelector('#past-attachments-status');
    this.listNode = this.dialog.querySelector('#past-attachments-list');
    this.dialog.querySelector('[data-close]').addEventListener('click', () => this.close());
    this.dialog.addEventListener('close', () => this.dispose());
  }

  dispose() {
    this.openSerial += 1;
    for (const url of this.objectUrls) URL.revokeObjectURL(url);
    this.objectUrls = [];
  }

  close() {
    this.dispose();
    if (this.dialog.open) this.dialog.close();
  }

  async open() {
    const room = this.room(), epoch = this.epoch();
    if (!room) return;
    this.dispose();
    const serial = ++this.openSerial;
    this.listNode.replaceChildren();
    this.statusNode.textContent = '一覧を読み込み中…';
    if (!this.dialog.open) this.dialog.showModal();
    try {
      const data = await this.api.pastAttachments(room, 40);
      if (serial !== this.openSerial || room !== this.room() || epoch !== this.epoch()) return;
      const items = Array.isArray(data?.items) ? data.items : [];
      if (!items.length) {
        this.statusNode.textContent = '再利用できる過去の添付や生成画像はまだありません。';
        return;
      }
      this.statusNode.textContent = `${items.length}件を表示しています。`;
      for (const item of items) {
        const li = document.createElement('li');
        li.className = 'past-attachment-item';
        const thumb = document.createElement('div');
        thumb.className = 'past-attachment-thumb';
        if (item.is_image) {
          const img = document.createElement('img');
          img.alt = item.name || '過去画像';
          thumb.append(img);
          void this.api.chatImage(room, item.path).then(blob => {
            if (serial !== this.openSerial || !this.dialog.open || room !== this.room()) return;
            const url = URL.createObjectURL(blob);
            this.objectUrls.push(url);
            img.src = url;
          }).catch(() => {
            thumb.textContent = '画像';
          });
        } else {
          thumb.textContent = (item.name?.split('.').at(-1) || 'FILE').toUpperCase();
        }
        const info = document.createElement('div');
        info.className = 'past-attachment-info';
        const nameEl = document.createElement('strong');
        nameEl.textContent = item.name || item.path;
        const metaEl = document.createElement('small');
        metaEl.textContent = `${sourceLabel(item.source)} · ${formatBytes(item.size)} · ${(item.modified_at || '').slice(0, 16).replace('T', ' ')}`;
        info.append(nameEl, metaEl);

        const attachBtn = document.createElement('button');
        attachBtn.type = 'button';
        attachBtn.className = 'soft-button';
        attachBtn.textContent = '次の送信に添付';
        attachBtn.addEventListener('click', async () => {
          attachBtn.disabled = true;
          this.statusNode.textContent = '添付を準備中…';
          try {
            const attached = await this.onAttach(item.path, item.name);
            if (attached !== false && this.dialog.open) this.close();
          } catch (error) {
            this.statusNode.textContent = error?.apiMessage || error?.message || '添付できませんでした。';
          } finally {
            attachBtn.disabled = false;
          }
        });
        li.append(thumb, info, attachBtn);
        this.listNode.append(li);
      }
    } catch (error) {
      if (serial === this.openSerial) {
        this.statusNode.textContent = error?.apiMessage || '一覧を取得できませんでした。';
      }
    }
  }
}

export class UserImageGenDialog {
  constructor({api, room, epoch, onAttach}) {
    Object.assign(this, {api, room, epoch, onAttach});
    this.options = null;
    this.references = [];
    this.lastResult = null;
    this.previewUrl = '';
    this.openSerial = 0;
    this.dialog = createDialog(
      'user-image-gen-dialog',
      'user-image-gen-title',
      '🎨 画像を生成して添付',
      `<div class="user-image-gen-body">
        <div class="user-image-gen-grid">
          <label class="settings-field">プロバイダー
            <select id="user-image-provider"></select>
          </label>
          <label id="user-image-profile-row" class="settings-field" hidden>OpenAI互換プロファイル
            <select id="user-image-profile"></select>
          </label>
          <label class="settings-field">モデル候補
            <select id="user-image-model-preset"></select>
          </label>
          <label class="settings-field">モデルID（手入力可）
            <input id="user-image-model" type="text" maxlength="300" placeholder="モデル名を入力">
          </label>
        </div>

        <div class="room-control-actions">
          <button type="button" id="user-image-fetch" class="secondary-button" disabled>画像モデル一覧を取得</button>
          <span id="user-image-fetch-status" role="status"></span>
        </div>
        <details id="user-image-prompt-helper" class="settings-card">
          <summary>✨ 会話の文脈からプロンプトを作成</summary>
          <div class="user-image-helper-body">
            <label class="settings-field">テンプレート
              <select id="user-image-template"></select>
            </label>
            <label class="settings-field">テンプレート名（全ルーム共通）
              <input id="user-image-template-name" type="text" maxlength="120" placeholder="例：ふたりの休日">
            </label>
            <label class="settings-field">生成したいイメージの指示
              <textarea id="user-image-instruction" rows="2" maxlength="2000" placeholder="例：今の会話の場面を落ち着いたイラストにして"></textarea>
            </label>
            <div class="desktop-action-row">
              <button id="user-image-template-save" type="button" class="secondary-button">テンプレートを保存</button>
              <button id="user-image-template-delete" type="button" class="text-button" disabled>削除</button>
              <button id="user-image-template-reload" type="button" class="text-button" hidden>一覧を再読込</button>
            </div>
            <p id="user-image-template-status" class="conversation-extras-status" role="status"></p>
            <div class="desktop-action-row">
              <button id="user-image-prompt-generate" type="button" class="soft-button">✨ 文脈からプロンプト作成</button>
            </div>
          </div>
        </details>

        <label class="settings-field">画像生成プロンプト
          <textarea id="user-image-prompt" rows="3" maxlength="4000" placeholder="生成したい画像の説明（英語推奨）を入力してください"></textarea>
        </label>

        <div class="user-image-refs">
          <label class="user-image-scene-check">
            <input id="user-image-use-scene" type="checkbox"> 現在の情景画像を参照に含める
          </label>
          <input id="user-image-ref-file" type="file" accept="image/*" hidden>
          <div class="desktop-action-row">
            <button id="user-image-add-ref" type="button" class="secondary-button">参照画像を追加</button>
            <small id="user-image-ref-limit"></small>
          </div>
          <div id="user-image-ref-list" class="user-image-ref-list" hidden></div>
        </div>

        <div class="desktop-action-row">
          <button id="user-image-generate" type="button" class="primary-button">🎨 画像を生成する</button>
        </div>
        <p id="user-image-status" class="conversation-extras-status" role="status"></p>

        <div id="user-image-result" class="user-image-result" hidden>
          <img id="user-image-preview" alt="生成された画像のプレビュー">
          <div class="desktop-action-row">
            <button id="user-image-attach" type="button" class="soft-button">📎 チャットに添付する</button>
          </div>
        </div>
      </div>`,
    );
    this.find = id => this.dialog.querySelector(`#${id}`);
    this.dialog.querySelector('[data-close]').addEventListener('click', () => this.close());
    this.dialog.addEventListener('close', () => this.disposePreview());

    bindImageModel(this.find('user-image-model-preset'), this.find('user-image-model'));
    this.find('user-image-fetch').onclick = () => this.fetchModels();
    for (const id of ['user-image-provider', 'user-image-profile']) {
      this.find(id).onchange = () => {
        this.find('user-image-fetch-status').textContent = '';
        this.syncModels();
      };
    }
    this.find('user-image-template').addEventListener('change', () => this.selectTemplate());
    for (const action of ['save', 'delete', 'reload']) {
      this.find('user-image-template-' + action).addEventListener('click', () => void this.updateTemplate(action));
    }
    this.find('user-image-prompt-generate').addEventListener('click', () => void this.generatePrompt());
    this.find('user-image-add-ref').addEventListener('click', () => this.find('user-image-ref-file').click());
    this.find('user-image-ref-file').addEventListener('change', event => {
      const file = event.target.files?.[0];
      event.target.value = '';
      if (file) void this.uploadReference(file);
    });
    this.find('user-image-generate').addEventListener('click', () => void this.generateImage());
    this.find('user-image-attach').addEventListener('click', () => void this.attachGenerated());
  }

  disposePreview() {
    if (this.previewUrl) {
      URL.revokeObjectURL(this.previewUrl);
      this.previewUrl = '';
    }
    this.find('user-image-preview').removeAttribute('src');
  }

  close() {
    this.openSerial += 1;
    this.disposePreview();
    if (this.dialog.open) this.dialog.close();
  }

  async open() {
    const room = this.room(), epoch = this.epoch();
    if (!room) return;
    const serial = ++this.openSerial;
    this.lastResult = null;
    this.references = [];
    this.disposePreview();
    this.find('user-image-fetch').disabled = true;
    this.find('user-image-fetch-status').textContent = '';
    this.find('user-image-result').hidden = true;
    this.find('user-image-status').textContent = '画像生成の設定を読み込み中…';
    this.setTemplateBusy(true);
    this.find('user-image-template-status').textContent = '';
    this.find('user-image-template-reload').hidden = true;
    this.renderReferences();
    if (!this.dialog.open) this.dialog.showModal();

    try {
      const opts = await this.api.userImageGenOptions(room);
      if (serial !== this.openSerial || room !== this.room() || epoch !== this.epoch()) return;
      this.options = opts;
      const providerSelect = this.find('user-image-provider');
      providerSelect.replaceChildren(...Object.entries(PROVIDER_LABELS).map(([k, label]) => new Option(label, k)));
      providerSelect.value = opts.default_provider || 'gemini';

      const profiles = Array.isArray(opts.openai_profiles) ? opts.openai_profiles : [];
      this.find('user-image-profile').replaceChildren(
        new Option('（標準設定）', ''),
        ...profiles.map(name => new Option(name, name)),
      );

      this.renderTemplates(opts, Boolean(this.find('user-image-instruction').value));
      this.setTemplateBusy(false);
      if (!this.find('user-image-instruction').value) {
        this.find('user-image-instruction').value = '今の会話の雰囲気や情景を表す1枚の画像を生成して';
      }

      const sceneCheck = this.find('user-image-use-scene');
      sceneCheck.checked = false;
      sceneCheck.disabled = !opts.has_scenery_image;
      this.find('user-image-ref-limit').textContent = `最大${opts.reference_image_limit || 5}枚まで`;

      this.syncModels(opts.default_model || '');
      this.find('user-image-fetch').disabled = false;
      this.find('user-image-status').textContent = opts.generation_disabled
        ? '共通設定では画像生成が無効ですが、選択したプロバイダーで試せます。'
        : '';
    } catch (error) {
      if (serial === this.openSerial) {
        this.find('user-image-status').textContent = error?.apiMessage || '設定を読み込めませんでした。';
      }
    }
  }

  setTemplateBusy(busy) {
    for (const id of ['template', 'template-name', 'instruction', 'template-save', 'template-reload']) {
      this.find('user-image-' + id).disabled = busy;
    }
    const writable = Boolean(this.options?.template_revision);
    this.find('user-image-template-save').disabled = busy || !writable;
    this.find('user-image-template-delete').disabled = busy || !writable || this.find('user-image-template').value === '';
    if (!busy && !writable) this.find('user-image-template-status').textContent = 'テンプレートの編集は本体の次回起動後に利用できます。';
  }

  selectTemplate() {
    const key = this.find('user-image-template').value;
    const row = this.options.instruction_templates[key];
    this.find('user-image-template-name').value = row?.name || '';
    if (row) this.find('user-image-instruction').value = row.instruction;
    this.find('user-image-template-status').textContent = '';
    this.setTemplateBusy(false);
  }

  renderTemplates(result, keepDraft = false) {
    const {instruction_templates: rows, selected_template_index: selected} = result;
    Object.assign(this.options, result);
    const select = this.find('user-image-template');
    select.replaceChildren(new Option('（新規・名前を入力）', ''),
      ...rows.map((row, idx) => new Option(row.name, String(idx))));
    if (keepDraft) {
      const current = rows.findIndex(row => row.name === this.find('user-image-template-name').value
        && row.instruction === this.find('user-image-instruction').value);
      if (current >= 0) select.value = String(current);
      return;
    }
    if (rows[selected]) select.value = String(selected);
    else this.find('user-image-instruction').value = '';
    this.selectTemplate();
  }

  async updateTemplate(action) {
    const room = this.room(), epoch = this.epoch(), serial = this.openSerial;
    const current = () => this.openSerial === serial && room === this.room() && epoch === this.epoch();
    const notice = this.find('user-image-template-status');
    const rows = this.options.instruction_templates;
    const payload = {action, revision:this.options.template_revision};
    if (action === 'save') {
      payload.name = this.find('user-image-template-name').value.trim();
      payload.instruction = this.find('user-image-instruction').value.trim();
      if (!payload.name || !payload.instruction) {
        notice.textContent = 'テンプレート名と指示を入力してください。';
        return;
      }
      if (rows.some(row => row.name === payload.name)
          && !confirm(`全ルーム共通の「${payload.name}」を上書きしますか？`)) return;
    } else if (action === 'delete') {
      payload.name = rows[this.find('user-image-template').value]?.name;
      if (!payload.name || !confirm(`全ルーム共通の「${payload.name}」を削除しますか？`)) return;
    }
    this.setTemplateBusy(true);
    notice.textContent = '一覧を更新中…';
    try {
      const result = action === 'reload' ? await this.api.userImageGenOptions(room)
        : await this.api.get(this.api.roomPath(room, 'user-image-gen/templates'),
          {method:'POST', body:JSON.stringify(payload)});
      if (!current()) return;
      this.renderTemplates(result, action === 'reload');
      this.find('user-image-template-reload').hidden = true;
      notice.textContent = {save:'保存しました。', delete:'削除しました。', reload:'一覧を再読込しました。入力内容は保持しています。'}[action];
    } catch (error) {
      if (!current()) return;
      this.find('user-image-template-reload').hidden = false;
      notice.textContent = error?.apiMessage || '結果を確認できません。入力内容を保持しています。一覧を再読込してください。';
    } finally {
      if (current()) this.setTemplateBusy(false);
    }
  }

  async fetchModels() {
    const serial = this.openSerial, room = this.room(), epoch = this.epoch();
    const current = () => this.dialog.open && serial === this.openSerial && room === this.room() && epoch === this.epoch();
    const button = this.find('user-image-fetch'), status = this.find('user-image-fetch-status');
    const provider = this.find('user-image-provider').value;
    const profile = provider === 'openai' ? this.find('user-image-profile').value : '';
    const selected = () => current() && provider === this.find('user-image-provider').value
      && (provider !== 'openai' || profile === this.find('user-image-profile').value);
    button.disabled = true;
    status.textContent = '画像モデル一覧を取得中…';
    try {
      const {fetched_models: models} = await this.api.fetchImageModels({provider, openai_profile_name:profile});
      if (!current()) return;
      if (profile) this.options.openai_models_by_profile[profile] = models;
      else this.options.models_by_provider[provider] = models;
      if (!selected()) return;
      renderImageModels(this.find('user-image-model-preset'), this.find('user-image-model'), models);
      status.textContent = `画像モデル一覧を取得しました（${models.length}件）。`;
    } catch (error) {
      if (selected()) status.textContent = error.apiMessage || '画像モデル一覧を取得できませんでした。';
    } finally {
      if (current()) button.disabled = false;
    }
  }

  syncModels(preferredModel = '') {
    const provider = this.find('user-image-provider').value || 'gemini';
    const isOpenAi = provider === 'openai';
    const profileRow = this.find('user-image-profile-row');
    profileRow.hidden = !isOpenAi;
    const profile = isOpenAi ? this.find('user-image-profile').value : '';
    const models = (isOpenAi && profile && this.options?.openai_models_by_profile?.[profile])
      || this.options?.models_by_provider?.[provider]
      || [];
    const preset = this.find('user-image-model-preset');
    const input = this.find('user-image-model');
    const chosen = preferredModel || (models.includes(input.value) ? input.value : (models[0] || ''));
    input.value = chosen;
    renderImageModels(preset, input, models);
  }

  renderReferences() {
    const list = this.find('user-image-ref-list');
    list.replaceChildren();
    list.hidden = !this.references.length;
    this.references.forEach((ref, idx) => {
      const chip = document.createElement('span');
      chip.className = 'user-image-ref-chip';
      const label = document.createElement('span');
      label.textContent = ref.name;
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'text-button';
      remove.textContent = '×';
      remove.setAttribute('aria-label', `${ref.name} を参照から外す`);
      remove.addEventListener('click', () => {
        this.references.splice(idx, 1);
        this.renderReferences();
      });
      chip.append(label, remove);
      list.append(chip);
    });
  }

  async uploadReference(file) {
    const room = this.room(), epoch = this.epoch();
    const limit = this.options?.reference_image_limit || 5;
    if (this.references.length >= limit) {
      this.find('user-image-status').textContent = `参照画像は最大${limit}枚までです。`;
      return;
    }
    this.find('user-image-add-ref').disabled = true;
    this.find('user-image-status').textContent = '参照画像をアップロード中…';
    try {
      const res = await this.api.uploadChatImage(room, file);
      if (room !== this.room() || epoch !== this.epoch()) return;
      this.references.push({path: res.attachment_id, name: res.filename || file.name});
      this.renderReferences();
      this.find('user-image-status').textContent = '';
    } catch (error) {
      this.find('user-image-status').textContent = error?.apiMessage || '参照画像をアップロードできませんでした。';
    } finally {
      this.find('user-image-add-ref').disabled = false;
    }
  }

  async generatePrompt() {
    const room = this.room(), epoch = this.epoch();
    const instruction = this.find('user-image-instruction').value.trim();
    if (!instruction) {
      this.find('user-image-status').textContent = 'プロンプト作成の指示を入力してください。';
      return;
    }
    const btn = this.find('user-image-prompt-generate');
    btn.disabled = true;
    this.find('user-image-status').textContent = '会話の文脈からプロンプトを作成中…';
    try {
      const res = await this.api.generateUserImagePrompt(room, instruction);
      if (room !== this.room() || epoch !== this.epoch()) return;
      this.find('user-image-prompt').value = res.prompt || '';
      this.find('user-image-status').textContent = 'プロンプトを作成しました。必要に応じて編集して生成してください。';
    } catch (error) {
      if (room === this.room() && epoch === this.epoch()) {
        this.find('user-image-status').textContent = error?.apiMessage || 'プロンプトを作成できませんでした。';
      }
    } finally {
      btn.disabled = false;
    }
  }

  async generateImage() {
    const room = this.room(), epoch = this.epoch();
    const prompt = this.find('user-image-prompt').value.trim();
    if (!prompt) {
      this.find('user-image-status').textContent = '画像生成プロンプトを入力してください。';
      return;
    }
    const genBtn = this.find('user-image-generate');
    genBtn.disabled = true;
    this.find('user-image-attach').disabled = true;
    this.find('user-image-status').textContent = '画像を生成中…';
    try {
      const res = await this.api.generateUserImage(room, {
        prompt,
        provider: this.find('user-image-provider').value || null,
        model: this.find('user-image-model').value.trim() || null,
        profile_name: this.find('user-image-profile').value || null,
        reference_paths: this.references.map(ref => ref.path),
        use_scene_reference: this.find('user-image-use-scene').checked,
      });
      if (room !== this.room() || epoch !== this.epoch() || !this.dialog.open) return;
      this.lastResult = res;
      this.disposePreview();
      const blob = await this.api.chatImage(room, res.path);
      if (room !== this.room() || epoch !== this.epoch() || !this.dialog.open) return;
      this.previewUrl = URL.createObjectURL(blob);
      this.find('user-image-preview').src = this.previewUrl;
      this.find('user-image-result').hidden = false;
      this.find('user-image-attach').disabled = false;
      this.find('user-image-status').textContent = '画像を生成しました。そのままチャットへ添付できます。';
    } catch (error) {
      if (room === this.room() && epoch === this.epoch()) {
        this.find('user-image-status').textContent = error?.apiMessage || '画像を生成できませんでした。';
      }
    } finally {
      genBtn.disabled = false;
    }
  }

  async attachGenerated() {
    if (!this.lastResult?.path) return;
    const btn = this.find('user-image-attach');
    btn.disabled = true;
    try {
      const attached = await this.onAttach(this.lastResult.path, this.lastResult.name);
      if (attached !== false) this.close();
    } catch (error) {
      this.find('user-image-status').textContent = error?.apiMessage || error?.message || '添付できませんでした。';
    } finally {
      btn.disabled = false;
    }
  }
}
