const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value);

function sameContext(left, right) {
  return Boolean(left && right && left.room === right.room && left.epoch === right.epoch);
}

function text(value) {
  return typeof value === 'string' ? value : '';
}

function normalizeAreas(value) {
  if (!isObject(value)) return null;
  const areas = Object.create(null);
  for (const [area, places] of Object.entries(value)) {
    if (typeof area !== 'string' || !isObject(places)) return null;
    areas[area] = Object.create(null);
    for (const [place, content] of Object.entries(places)) {
      if (typeof place !== 'string' || typeof content !== 'string') return null;
      areas[area][place] = content;
    }
  }
  return areas;
}

function snapshotFrom(value, room) {
  const candidate = isObject(value?.snapshot) ? value.snapshot : value;
  if (!isObject(candidate) || candidate.room_id !== room ||
      typeof candidate.version !== 'string' || !/^[a-f0-9]{64}$/.test(candidate.version) ||
      typeof candidate.raw !== 'string') return null;
  const areas = normalizeAreas(candidate.areas);
  if (!areas) return null;
  return {
    room_id: room,
    version: String(candidate.version),
    raw: candidate.raw,
    areas,
  };
}

function option(label, value) {
  const item = document.createElement('option');
  item.value = value;
  item.textContent = label;
  return item;
}

function node(tag, value = '', className = '') {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (value !== null && value !== undefined) item.textContent = String(value);
  return item;
}

export class WorldBuilderView {
  constructor({api, root, room, epoch = () => 0, onBack = () => {}} = {}) {
    if (!api || !root) throw new TypeError('WorldBuilderView requires api and root');
    this.api = api;
    this.root = root;
    this.room = room;
    this.epoch = epoch;
    this.onBack = onBack;
    this.active = false;
    this.viewToken = 0;
    this.flight = null;
    this.states = new Map();
    this.renderShell();
  }

  context() {
    const room = typeof this.room === 'function' ? this.room() : this.room;
    return room ? {room: String(room), epoch: this.epoch()} : null;
  }

  current(operation) {
    return Boolean(this.active && operation && operation.token === this.viewToken &&
      sameContext(operation.context, this.context()));
  }

  state(room = this.context()?.room) {
    if (!room) return null;
    if (!this.states.has(room)) {
      this.states.set(room, {
        snapshot: null,
        area: '',
        place: '',
        placeDrafts: {},
        newArea: '',
        newPlace: '',
        raw: '',
        rawDirty: false,
        mode: 'structured',
        conflict: null,
        loading: false,
        saving: false,
        message: '',
        messageError: false,
      });
    }
    return this.states.get(room);
  }

  renderShell() {
    this.root.replaceChildren();
    this.root.classList.add('world-builder-view');

    const header = node('header', '', 'world-builder-header');
    this.backButton = node('button', '‹ 会話へ戻る', 'world-builder-back');
    this.backButton.type = 'button';
    this.backButton.dataset.worldBuilderAction = 'back';
    this.backButton.addEventListener('click', () => this.onBack());
    const heading = node('div', '', 'world-builder-heading');
    heading.append(node('p', '管理 / 世界・暮らし', 'world-builder-eyebrow'), node('h2', 'ワールド・ビルダー'));
    header.append(this.backButton, heading);
    this.root.append(header);

    this.statusLine = node('p', 'ルームを選択して接続してください。', 'world-builder-status');
    this.statusLine.setAttribute('role', 'status');
    this.root.append(this.statusLine);

    const toolbar = node('div', '', 'world-builder-toolbar');
    this.reloadButton = node('button', '最新の設定を読み直す', 'secondary-button');
    this.reloadButton.type = 'button';
    this.reloadButton.dataset.worldBuilderAction = 'reload';
    this.reloadButton.addEventListener('click', () => this.reload());
    this.modeButtons = {};
    for (const [mode, label] of [['structured', '構造化編集'], ['raw', 'RAWテキスト']]) {
      const button = node('button', label, 'world-builder-mode-button');
      button.type = 'button';
      button.dataset.worldBuilderAction = `mode-${mode}`;
      button.setAttribute('aria-pressed', mode === 'structured' ? 'true' : 'false');
      button.addEventListener('click', () => this.setMode(mode));
      this.modeButtons[mode] = button;
      toolbar.append(button);
    }
    toolbar.prepend(this.reloadButton);
    this.root.append(toolbar);

    this.structuredPanel = node('section', '', 'world-builder-panel world-builder-structured-panel');
    this.structuredPanel.dataset.worldBuilderPanel = 'structured';
    const pickerCard = node('section', '', 'world-builder-card');
    pickerCard.append(node('h3', 'エリアと場所'));
    const pickerGrid = node('div', '', 'world-builder-picker-grid');
    const areaLabel = node('label', '', 'world-builder-field');
    areaLabel.append(node('span', 'エリア'));
    this.areaSelect = document.createElement('select');
    this.areaSelect.id = 'world-builder-area';
    this.areaSelect.dataset.worldBuilderField = 'area';
    this.areaSelect.addEventListener('change', () => this.selectArea(this.areaSelect.value));
    areaLabel.append(this.areaSelect);
    const placeLabel = node('label', '', 'world-builder-field');
    placeLabel.append(node('span', '場所'));
    this.placeSelect = document.createElement('select');
    this.placeSelect.id = 'world-builder-place';
    this.placeSelect.dataset.worldBuilderField = 'place';
    this.placeSelect.addEventListener('change', () => this.selectPlace(this.placeSelect.value));
    placeLabel.append(this.placeSelect);
    pickerGrid.append(areaLabel, placeLabel);
    pickerCard.append(pickerGrid);

    const addArea = node('div', '', 'world-builder-add-row');
    this.newAreaInput = document.createElement('input');
    this.newAreaInput.type = 'text';
    this.newAreaInput.maxLength = 120;
    this.newAreaInput.placeholder = '新しいエリア名';
    this.newAreaInput.setAttribute('aria-label', '新しいエリア名');
    this.newAreaInput.dataset.worldBuilderField = 'new-area';
    this.newAreaInput.addEventListener('input', () => {
      const s = this.state();
      if (s) s.newArea = this.newAreaInput.value;
    });
    this.addAreaButton = node('button', 'エリアを追加', 'secondary-button');
    this.addAreaButton.type = 'button';
    this.addAreaButton.dataset.worldBuilderAction = 'add-area';
    this.addAreaButton.addEventListener('click', () => this.addArea());
    addArea.append(this.newAreaInput, this.addAreaButton);
    pickerCard.append(addArea);

    const addPlace = node('div', '', 'world-builder-add-row');
    this.newPlaceInput = document.createElement('input');
    this.newPlaceInput.type = 'text';
    this.newPlaceInput.maxLength = 120;
    this.newPlaceInput.placeholder = '選択中のエリアに場所を追加';
    this.newPlaceInput.setAttribute('aria-label', '新しい場所名');
    this.newPlaceInput.dataset.worldBuilderField = 'new-place';
    this.newPlaceInput.addEventListener('input', () => {
      const s = this.state();
      if (s) s.newPlace = this.newPlaceInput.value;
    });
    this.addPlaceButton = node('button', '場所を追加', 'secondary-button');
    this.addPlaceButton.type = 'button';
    this.addPlaceButton.dataset.worldBuilderAction = 'add-place';
    this.addPlaceButton.addEventListener('click', () => this.addPlace());
    addPlace.append(this.newPlaceInput, this.addPlaceButton);
    pickerCard.append(addPlace);
    this.structuredPanel.append(pickerCard);

    const editorCard = node('section', '', 'world-builder-card');
    editorCard.append(node('h3', '場所の内容'));
    this.contentHint = node('p', '場所を選ぶと内容を編集できます。', 'world-builder-hint');
    this.contentTextarea = document.createElement('textarea');
    this.contentTextarea.id = 'world-builder-content';
    this.contentTextarea.rows = 13;
    this.contentTextarea.placeholder = '場所の説明を入力';
    this.contentTextarea.setAttribute('aria-label', '選択した場所の内容');
    this.contentTextarea.dataset.worldBuilderField = 'content';
    this.contentTextarea.addEventListener('input', () => this.updateContent(this.contentTextarea.value));
    const editorActions = node('div', '', 'world-builder-actions');
    this.saveContentButton = node('button', '場所の内容を保存', 'primary-button');
    this.saveContentButton.type = 'button';
    this.saveContentButton.dataset.worldBuilderAction = 'save-structure';
    this.saveContentButton.addEventListener('click', () => this.saveContent());
    this.deletePlaceButton = node('button', '場所を削除', 'danger-button');
    this.deletePlaceButton.type = 'button';
    this.deletePlaceButton.dataset.worldBuilderAction = 'delete-place';
    this.deletePlaceButton.addEventListener('click', () => this.deletePlace());
    editorActions.append(this.saveContentButton, this.deletePlaceButton);
    this.contentFeedback = node('p', '', 'world-builder-action-status');
    this.contentFeedback.setAttribute('role', 'status');
    this.contentFeedback.dataset.worldBuilderFeedback = 'structured';
    editorCard.append(this.contentHint, this.contentTextarea, editorActions, this.contentFeedback);
    this.structuredPanel.append(editorCard);
    this.root.append(this.structuredPanel);

    this.rawPanel = node('section', '', 'world-builder-panel world-builder-raw-panel');
    this.rawPanel.dataset.worldBuilderPanel = 'raw';
    const rawCard = node('section', '', 'world-builder-card');
    rawCard.append(node('h3', 'world_settings.txt 全体'), node('p', '見出し以外の手書き内容も含めた全文です。RAW保存は全文を置き換えます。', 'world-builder-hint'));
    this.rawTextarea = document.createElement('textarea');
    this.rawTextarea.id = 'world-builder-raw';
    this.rawTextarea.rows = 26;
    this.rawTextarea.spellcheck = false;
    this.rawTextarea.setAttribute('aria-label', 'world_settings.txt RAW全文');
    this.rawTextarea.dataset.worldBuilderField = 'raw';
    this.rawTextarea.addEventListener('input', () => this.updateRaw(this.rawTextarea.value));
    const rawActions = node('div', '', 'world-builder-actions');
    this.saveRawButton = node('button', 'RAWテキストを保存', 'primary-button');
    this.saveRawButton.type = 'button';
    this.saveRawButton.dataset.worldBuilderAction = 'save-raw';
    this.saveRawButton.addEventListener('click', () => this.saveRaw());
    rawActions.append(this.saveRawButton);
    this.rawFeedback = node('p', '', 'world-builder-action-status');
    this.rawFeedback.setAttribute('role', 'status');
    this.rawFeedback.dataset.worldBuilderFeedback = 'raw';
    rawCard.append(this.rawTextarea, rawActions, this.rawFeedback);
    this.rawPanel.append(rawCard);
    this.root.append(this.rawPanel);

    this.conflictPanel = node('section', '', 'world-builder-conflict');
    this.conflictPanel.hidden = true;
    this.conflictPanel.append(node('h3', '別の画面で更新された最新内容'));
    this.conflictVersion = node('p', '', 'world-builder-conflict-version');
    this.conflictRaw = document.createElement('textarea');
    this.conflictRaw.rows = 10;
    this.conflictRaw.readOnly = true;
    this.conflictRaw.setAttribute('aria-label', '競合時に取得した最新の世界設定');
    this.conflictRaw.dataset.worldBuilderField = 'conflict-raw';
    this.conflictPanel.append(this.conflictVersion, this.conflictRaw,
      node('p', '編集中の内容は保持しています。確認後、「最新の設定を読み直す」で編集内容を破棄して再読込できます。', 'world-builder-hint'));
    this.root.append(this.conflictPanel);

    this.renderWaiting();
  }

  renderWaiting(s = null) {
    this.structuredPanel.hidden = false;
    this.rawPanel.hidden = true;
    this.conflictPanel.hidden = true;
    this.areaSelect.replaceChildren();
    this.placeSelect.replaceChildren();
    this.contentTextarea.value = '';
    this.rawTextarea.value = '';
    this.newAreaInput.value = s?.newArea || '';
    this.newPlaceInput.value = s?.newPlace || '';
    const context = this.context();
    const busy = Boolean(s?.loading || s?.saving || !s?.snapshot);
    this.setStatus(
      s?.message || (s?.loading
        ? 'world_settings.txt を読み込み中…'
        : context ? '世界設定をまだ読み込めていません。再試行してください。' : 'ルームを選択して接続してください。'),
      Boolean(s?.message ? s?.messageError : !context),
    );
    this.setActionFeedback(s?.mode || 'structured', '', false);
    this.updateModeButtons('structured');
    this.setBusy(busy);
    // A failed initial read must remain recoverable without enabling an editor.
    this.reloadButton.disabled = !context || Boolean(s?.loading || s?.saving);
  }

  setStatus(message, error = false) {
    this.statusLine.textContent = message;
    this.statusLine.dataset.state = error ? 'error' : 'ok';
  }

  setActionFeedback(mode, message = '', error = false) {
    const active = mode === 'raw' ? this.rawFeedback : this.contentFeedback;
    const inactive = mode === 'raw' ? this.contentFeedback : this.rawFeedback;
    if (inactive) {
      inactive.textContent = '';
      inactive.dataset.state = 'ok';
    }
    if (active) {
      active.textContent = message;
      active.dataset.state = error ? 'error' : 'ok';
    }
  }

  setBusy(value) {
    const disabled = Boolean(value) || !this.context();
    for (const control of [this.reloadButton, this.areaSelect, this.placeSelect, this.newAreaInput,
      this.addAreaButton, this.newPlaceInput, this.addPlaceButton, this.contentTextarea,
      this.saveContentButton, this.deletePlaceButton, this.rawTextarea, this.saveRawButton,
      ...Object.values(this.modeButtons)]) control.disabled = disabled;
    this.backButton.disabled = false;
  }

  updateModeButtons(mode) {
    for (const [name, button] of Object.entries(this.modeButtons)) {
      button.setAttribute('aria-pressed', name === mode ? 'true' : 'false');
    }
  }

  updateDirtyUi(s) {
    const key = s?.area && s?.place ? `${s.area}\u0000${s.place}` : '';
    const contentDirty = Boolean(key && Object.hasOwn(s?.placeDrafts || {}, key));
    this.saveContentButton.disabled = !this.context() || Boolean(s?.loading || s?.saving) || !s?.snapshot || !s?.area || !s?.place || !contentDirty;
    this.saveRawButton.disabled = !this.context() || Boolean(s?.loading || s?.saving) || !s?.snapshot || !s?.rawDirty;
    this.contentHint.textContent = contentDirty ? '未保存の変更があります。' : (s?.place ? '保存済みの内容です。' : '場所を選ぶと内容を編集できます。');
  }

  renderState(s) {
    if (!s) {
      this.renderWaiting();
      return;
    }
    const snapshot = s.snapshot;
    const areas = snapshot?.areas || {};
    const areaNames = Object.keys(areas).sort((a, b) => a.localeCompare(b, 'ja'));
    if (!areas[s.area]) s.area = areaNames[0] || '';
    const placeNames = s.area && areas[s.area] ? Object.keys(areas[s.area]).sort((a, b) => a.localeCompare(b, 'ja')) : [];
    if (!placeNames.includes(s.place)) s.place = placeNames[0] || '';
    this.areaSelect.replaceChildren(...areaNames.map(value => option(value, value)));
    this.areaSelect.value = s.area;
    this.placeSelect.replaceChildren(...placeNames.map(value => option(value, value)));
    this.placeSelect.value = s.place;
    const key = s.area && s.place ? `${s.area}\u0000${s.place}` : '';
    this.contentTextarea.value = key && Object.hasOwn(s.placeDrafts, key)
      ? s.placeDrafts[key] : (key ? text(areas[s.area]?.[s.place]) : '');
    this.rawTextarea.value = s.raw;
    this.newAreaInput.value = s.newArea;
    this.newPlaceInput.value = s.newPlace;
    this.structuredPanel.hidden = s.mode !== 'raw' ? false : true;
    this.rawPanel.hidden = s.mode !== 'raw';
    this.updateModeButtons(s.mode);
    this.conflictPanel.hidden = !s.conflict;
    if (s.conflict) {
      this.conflictVersion.textContent = `最新の版: ${s.conflict.version}`;
      this.conflictRaw.value = s.conflict.raw;
    }
    this.setBusy(Boolean(s.loading || s.saving));
    this.addPlaceButton.disabled = !s.area || Boolean(s.loading || s.saving);
    this.deletePlaceButton.disabled = !s.area || !s.place || Boolean(s.loading || s.saving);
    this.updateDirtyUi(s);
  }

  render() {
    const s = this.state();
    if (!s || !s.snapshot) {
      this.renderWaiting(s);
      return;
    }
    this.renderState(s);
    const dirty = this.hasDraft(s);
    if (s.message) {
      const isError = Boolean(s.messageError);
      this.setStatus(s.message, isError);
      this.setActionFeedback(s.mode, s.message, isError);
    } else {
      this.setActionFeedback(s.mode, '', false);
      if (dirty) this.setStatus('未保存の変更があります。');
      else this.setStatus(`読み込み済み（版 ${s.snapshot.version.slice(0, 12)}…）`);
    }
  }

  open() {
    this.active = true;
    const s = this.state();
    if (!s) { this.renderWaiting(); return Promise.resolve(); }
    if (!s.snapshot && !s.loading) return this.load();
    this.render();
    return Promise.resolve();
  }

  close() {
    this.active = false;
    this.viewToken += 1;
    if (this.flight?.state) {
      this.flight.state.loading = false;
      this.flight.state.saving = false;
    }
    this.flight = null;
  }

  reset() {
    this.close();
    this.states.clear();
    this.renderWaiting();
  }

  roomChanged() {
    this.viewToken += 1;
    if (this.flight?.state) {
      this.flight.state.loading = false;
      this.flight.state.saving = false;
    }
    this.flight = null;
    const s = this.state();
    if (!this.active) return Promise.resolve();
    if (!s) { this.renderWaiting(); return Promise.resolve(); }
    if (!s.snapshot && !s.loading) return this.load();
    this.render();
    return Promise.resolve();
  }

  async load({discard = false} = {}) {
    const context = this.context();
    if (!context || !this.active) { this.renderWaiting(); return; }
    const s = this.state(context.room);
    if (!s || s.loading || s.saving) return;
    if (!discard && s.snapshot && (Object.keys(s.placeDrafts).length || s.rawDirty)) {
      this.render();
      return;
    }
    const operation = {context, token: ++this.viewToken, promise: null, state: s};
    s.loading = true;
    s.message = 'world_settings.txt を読み込み中…';
    s.messageError = false;
    this.render();
    operation.promise = (async () => {
      const value = await this.api.worldSettings(context.room);
      const snapshot = snapshotFrom(value, context.room);
      if (!snapshot) throw new Error('invalid world settings response');
      if (!this.current(operation)) return;
      s.snapshot = snapshot;
      s.area = '';
      s.place = '';
      s.placeDrafts = {};
      s.newArea = '';
      s.newPlace = '';
      s.raw = snapshot.raw;
      s.rawDirty = false;
      s.conflict = null;
      s.message = '';
      s.messageError = false;
    })().catch(() => {
      if (this.current(operation)) {
        s.message = '世界設定を取得できませんでした。';
        s.messageError = true;
      }
    }).finally(() => {
      s.loading = false;
      if (this.current(operation)) {
        this.flight = null;
        this.render();
      }
    });
    this.flight = operation;
    return operation.promise;
  }

  hasDraft(s) {
    return Boolean(s && (this.hasStructuredDraft(s) || s.rawDirty));
  }

  hasStructuredDraft(s) {
    return Boolean(s && (Object.keys(s.placeDrafts).length || s.newArea || s.newPlace));
  }

  refuseMixedMode(s) {
    if (!s) return true;
    s.message = '未保存の編集を先に保存するか、最新の設定を読み直してください。';
    s.messageError = true;
    this.render();
    return false;
  }

  async reload() {
    const context = this.context();
    const s = this.state();
    if (!context || !s || s.loading || s.saving) return;
    if (this.hasDraft(s) && !window.confirm('未保存の編集を破棄して、最新の世界設定を読み直しますか？')) return;
    await this.load({discard: true});
  }

  setMode(mode) {
    const s = this.state();
    if (!s || !['structured', 'raw'].includes(mode)) return;
    if (mode !== s.mode && ((s.mode === 'structured' && this.hasStructuredDraft(s)) ||
        (s.mode === 'raw' && s.rawDirty))) {
      this.refuseMixedMode(s);
      return;
    }
    s.mode = mode;
    this.render();
  }

  selectArea(area) {
    const s = this.state();
    if (!s?.snapshot || !Object.hasOwn(s.snapshot.areas, area)) return;
    s.area = area;
    const places = Object.keys(s.snapshot.areas[area]).sort((a, b) => a.localeCompare(b, 'ja'));
    s.place = places[0] || '';
    this.render();
  }

  selectPlace(place) {
    const s = this.state();
    if (!s?.snapshot || !s.area || !Object.hasOwn(s.snapshot.areas[s.area] || {}, place)) return;
    s.place = place;
    this.render();
  }

  updateContent(value) {
    const s = this.state();
    if (!s?.snapshot || !s.area || !s.place) return;
    const key = `${s.area}\u0000${s.place}`;
    if (value === s.snapshot.areas[s.area]?.[s.place]) delete s.placeDrafts[key];
    else s.placeDrafts[key] = value;
    s.message = '';
    s.messageError = false;
    this.updateDirtyUi(s);
    this.setActionFeedback(s.mode, '', false);
    if (this.hasDraft(s)) this.setStatus('未保存の変更があります。');
    else this.setStatus(`読み込み済み（版 ${s.snapshot.version.slice(0, 12)}…）`);
  }

  updateRaw(value) {
    const s = this.state();
    if (!s?.snapshot) return;
    s.raw = value;
    s.rawDirty = value !== s.snapshot.raw;
    s.message = '';
    s.messageError = false;
    this.updateDirtyUi(s);
    this.setActionFeedback(s.mode, '', false);
    if (this.hasDraft(s)) this.setStatus('未保存の変更があります。');
    else this.setStatus(`読み込み済み（版 ${s.snapshot.version.slice(0, 12)}…）`);
  }

  validName(value) {
    const name = text(value).trim();
    return name && !/[\r\n]/.test(name) ? name : '';
  }

  async addArea() {
    const s = this.state();
    const area = this.validName(this.newAreaInput.value);
    if (s) s.newArea = this.newAreaInput.value;
    if (!s?.snapshot || !area || Object.hasOwn(s.snapshot.areas, area)) {
      this.setStatus(!area ? 'エリア名を入力してください。' : '同じ名前のエリアがあります。', true);
      return;
    }
    await this.saveOperation({operation: 'add_area', area, clearInput: 'area'});
  }

  async addPlace() {
    const s = this.state();
    const place = this.validName(this.newPlaceInput.value);
    if (s) s.newPlace = this.newPlaceInput.value;
    if (!s?.snapshot || !s.area || !place || Object.hasOwn(s.snapshot.areas[s.area] || {}, place)) {
      this.setStatus(!s?.area ? '場所を追加するエリアを選択してください。' : (!place ? '場所名を入力してください。' : '同じ名前の場所があります。'), true);
      return;
    }
    await this.saveOperation({operation: 'upsert_place', area: s.area, place, content: '', clearInput: 'place'});
  }

  async saveContent() {
    const s = this.state();
    if (!s?.snapshot || !s.area || !s.place) return;
    const key = `${s.area}\u0000${s.place}`;
    if (!Object.hasOwn(s.placeDrafts, key)) return;
    await this.saveOperation({operation: 'upsert_place', area: s.area, place: s.place, content: s.placeDrafts[key]});
  }

  async deletePlace() {
    const s = this.state();
    if (!s?.snapshot || !s.area || !s.place) return;
    const area = s.area;
    const place = s.place;
    if (!window.confirm(`「${place}」を削除しますか？`)) return;
    await this.saveOperation({operation: 'delete_place', area, place});
  }

  async saveRaw() {
    const s = this.state();
    if (!s?.snapshot || !s.rawDirty) return;
    await this.saveOperation({operation: 'raw', raw: s.raw});
  }

  async saveOperation(operation) {
    const context = this.context();
    const s = this.state();
    if (!context || !s?.snapshot || s.saving || s.loading) return;
    const targetMode = operation.operation === 'raw' ? 'raw' : 'structured';
    const otherModeDirty = targetMode === 'raw' ? this.hasStructuredDraft(s) : s.rawDirty;
    if (otherModeDirty) {
      this.refuseMixedMode(s);
      return;
    }
    const preserveRawDraft = s.rawDirty;
    const {clearInput, ...requestOperation} = operation;
    const request = {version: s.snapshot.version, ...requestOperation};
    const flight = {context, token: ++this.viewToken, promise: null, operation, state: s};
    s.saving = true;
    s.message = '保存中…';
    s.messageError = false;
    this.render();
    flight.promise = (async () => {
      try {
        const result = await this.api.worldSettings(context.room, request);
        if (!this.current(flight)) return;
        let snapshot = snapshotFrom(result, context.room);
        if (!snapshot) {
          const unconfirmed = new Error('invalid saved world settings response');
          unconfirmed.code = 'world_settings_save_unconfirmed';
          throw unconfirmed;
        }
        s.snapshot = snapshot;
        if (operation.operation === 'raw') {
          s.raw = snapshot.raw;
          s.rawDirty = false;
        } else if (!preserveRawDraft) {
          // A structured write may preserve hand-written lines while updating headings.
          // Keep the displayed RAW snapshot in sync unless the user has an unsaved RAW draft.
          s.raw = snapshot.raw;
          s.rawDirty = false;
        }
        if (operation.operation === 'upsert_place') {
          const key = `${operation.area}\u0000${operation.place}`;
          delete s.placeDrafts[key];
          s.area = operation.area;
          s.place = operation.place;
        }
        if (operation.operation === 'add_area') {
          s.area = operation.area;
          s.place = '';
          if (clearInput === 'area') s.newArea = '';
        }
        if (clearInput === 'place') {
          s.newPlace = '';
        }
        if (operation.operation === 'delete_place') {
          const places = Object.keys(snapshot.areas[operation.area] || {}).sort((a, b) => a.localeCompare(b, 'ja'));
          s.area = operation.area;
          s.place = places[0] || '';
          delete s.placeDrafts[`${operation.area}\u0000${operation.place}`];
        }
        s.conflict = null;
        s.message = '世界設定を保存しました。';
        s.messageError = false;
      } catch (error) {
        if (!this.current(flight)) return;
        s.messageError = true;
        if (error?.status === 409 && error?.code === 'world_settings_locked') {
          s.message = `${error.apiMessage || '外出状態を確認できないため保存を保留しました。'} 編集中の内容を保持しています。`;
        } else if (error?.status === 409) {
          try {
            const latest = snapshotFrom(await this.api.worldSettings(context.room), context.room);
            if (!this.current(flight)) return;
            if (latest) s.conflict = latest;
          } catch {
            // The original draft is still retained when the conflict snapshot cannot be read.
          }
          if (!this.current(flight)) return;
          s.message = '別の画面で世界設定が更新されました。編集中の内容を保持しています。';
        } else if (error?.status === 422) {
          s.message = `${error.apiMessage || '入力内容を確認してください。'} 編集中の内容を保持しています。`;
        } else if (error?.code === 'world_settings_save_unconfirmed') {
          s.message = '保存結果を確認できませんでした。編集中の内容を保持しています。';
        } else s.message = '世界設定を保存できませんでした。編集中の内容を保持しています。';
      }
    })().finally(() => {
      s.saving = false;
      if (this.current(flight)) {
        this.flight = null;
        this.render();
      }
    });
    this.flight = flight;
    return flight.promise;
  }
}
