// 旧本体のアラーム・タイマー設定を、PC幅・スマホ幅で同じ操作にまとめる。
// サーバーから返された revision を保持し、別画面の更新を上書きしない。
const DAYS = [['mon','月'],['tue','火'],['wed','水'],['thu','木'],['fri','金'],['sat','土'],['sun','日']];
const el = (tag, text = '', className = '') => {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
};

const formatRemaining = totalSeconds => {
  const sec = Math.max(0, Math.floor(Number(totalSeconds) || 0));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  const pad = n => String(n).padStart(2, '0');
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
};

export class AlarmView {
  constructor({api, root, rooms = () => [], epoch = () => 0, onBack = () => {}} = {}) {
    if (!api || !root) throw new TypeError('AlarmView requires api and root');
    Object.assign(this, {api, root, rooms, epoch, onBack});
    this.active = false;
    this.tab = 'alarms';
    this.view = null;
    this.flight = null;
    this.snapshot = {alarms: [], revision: ''};
    this.timersList = [];
    this.countdownHandle = null;
    this.editing = null;
    this.draft = null;
    this.renderShell();
  }

  request(path, options = {}) {
    if (typeof this.api.alarms === 'function') return this.api.alarms(path, options);
    return this.api.get(`/api/v1/desktop/alarms${path}`, options);
  }

  timerRequest(path = '', options = {}) {
    if (typeof this.api.timers === 'function') return this.api.timers(path, options);
    return this.api.get(`/api/v1/desktop/timers${path}`, options);
  }

  renderShell() {
    this.root.replaceChildren();
    this.root.classList.add('alarm-view');
    const title = el('h2', 'アラーム・タイマー');
    this.root.append(title);
    const toolbar = el('div', '', 'alarm-toolbar');
    this.back = el('button', '管理へ戻る', 'secondary-button');
    this.back.type = 'button';
    this.back.addEventListener('click', () => this.onBack());
    this.reload = el('button', '登録済みを更新', 'secondary-button');
    this.reload.type = 'button';
    this.reload.addEventListener('click', () => this.refreshCurrentTab());
    toolbar.append(this.back, this.reload);
    this.root.append(toolbar);

    const tabs = el('div', '', 'desktop-tabs alarm-tabs');
    tabs.setAttribute('role', 'group');
    tabs.setAttribute('aria-label', 'アラームとタイマーの切替');
    this.alarmTabBtn = el('button', '時刻アラーム');
    this.alarmTabBtn.type = 'button';
    this.alarmTabBtn.dataset.alarmTab = 'alarms';
    this.alarmTabBtn.addEventListener('click', () => this.switchTab('alarms'));
    this.timerTabBtn = el('button', 'タイマー・ポモドーロ');
    this.timerTabBtn.type = 'button';
    this.timerTabBtn.dataset.alarmTab = 'timers';
    this.timerTabBtn.addEventListener('click', () => this.switchTab('timers'));
    tabs.append(this.alarmTabBtn, this.timerTabBtn);
    this.root.append(tabs);

    this.status = el('p', '登録済みアラームを確認しています。', 'alarm-status');
    this.status.setAttribute('role', 'status');
    this.root.append(this.status);

    this.alarmPane = el('div', '', 'alarm-pane');
    this.list = el('div', '', 'alarm-list');
    this.alarmPane.append(this.list);
    this.form = document.createElement('form');
    this.form.className = 'alarm-editor';
    this.form.innerHTML = `
      <h3 class="alarm-form-title">新しいアラーム</h3>
      <label>時刻 <input name="time" type="time" required></label>
      <label>対象ルーム <select name="room_id" required></select></label>
      <fieldset><legend>曜日（未選択なら一回）</legend><div class="alarm-days"></div></fieldset>
      <label>一回の日付 <input name="date" type="date"></label>
      <label>内容 <textarea name="context_memo" rows="3" maxlength="4000" placeholder="時間になりました"></textarea></label>
      <label><input name="is_emergency" type="checkbox"> 緊急通知として送信</label>
      <div class="alarm-form-actions"><button type="submit" class="primary-button">アラームを保存</button><button type="button" class="secondary-button alarm-cancel">キャンセル</button></div>`;
    this.alarmPane.append(this.form);
    this.root.append(this.alarmPane);
    this.form.addEventListener('submit', event => {event.preventDefault();this.save();});
    this.form.querySelector('.alarm-cancel').addEventListener('click', () => this.resetDraft());

    this.timerPane = el('div', '', 'timer-pane');
    this.timerPane.hidden = true;
    this.timerList = el('div', '', 'timer-list');
    this.timerForm = document.createElement('form');
    this.timerForm.className = 'timer-editor';
    this.timerForm.innerHTML = `
      <h3 class="alarm-form-title">タイマー・ポモドーロを開始</h3>
      <label>種類
        <select name="kind">
          <option value="normal">通常タイマー</option>
          <option value="pomodoro">ポモドーロタイマー</option>
        </select>
      </label>
      <label>対象ルーム <select name="room_id" required></select></label>
      <div data-timer-normal>
        <label>時間（分） <input name="duration_minutes" type="number" min="1" max="1440" step="1" value="10" required></label>
        <label>通知テーマ <input name="theme" type="text" maxlength="500" value="時間になりました" placeholder="時間になりました"></label>
      </div>
      <div data-timer-pomodoro hidden>
        <label>作業時間（分） <input name="work_minutes" type="number" min="1" max="240" step="1" value="25"></label>
        <label>休憩時間（分） <input name="break_minutes" type="number" min="1" max="120" step="1" value="5"></label>
        <label>サイクル数 <input name="cycles" type="number" min="1" max="12" step="1" value="4"></label>
        <label>作業終了時の通知テーマ <input name="work_end_theme" type="text" maxlength="500" value="作業終了。休憩に入ってください。"></label>
        <label>休憩終了時の通知テーマ <input name="break_end_theme" type="text" maxlength="500" value="休憩終了。作業を再開しましょう。"></label>
      </div>
      <div class="alarm-form-actions"><button type="submit" class="primary-button">タイマーを開始</button></div>`;
    this.timerPane.append(this.timerList, this.timerForm);
    this.root.append(this.timerPane);
    this.timerForm.elements.kind.addEventListener('change', () => this.syncTimerKindFields());
    this.timerForm.addEventListener('submit', event => {event.preventDefault();this.startTimer();});

    this.drawRooms();
    this.resetDraft();
    this.syncTimerKindFields();
  }

  syncTimerKindFields() {
    const isPomodoro = this.timerForm.elements.kind.value === 'pomodoro';
    this.timerForm.querySelector('[data-timer-normal]').hidden = isPomodoro;
    this.timerForm.querySelector('[data-timer-pomodoro]').hidden = !isPomodoro;
    this.timerForm.elements.duration_minutes.required = !isPomodoro;
  }

  switchTab(tab) {
    this.tab = tab === 'timers' ? 'timers' : 'alarms';
    this.alarmPane.hidden = this.tab !== 'alarms';
    this.timerPane.hidden = this.tab !== 'timers';
    this.alarmTabBtn.setAttribute('aria-pressed', String(this.tab === 'alarms'));
    this.timerTabBtn.setAttribute('aria-pressed', String(this.tab === 'timers'));
    if (this.tab === 'timers') {
      this.startCountdownTicker();
      return this.loadTimers();
    }
    this.stopCountdownTicker();
    return this.load();
  }

  refreshCurrentTab() {
    return this.tab === 'timers' ? this.loadTimers() : this.load();
  }

  drawRooms() {
    const values = typeof this.rooms === 'function' ? this.rooms() : this.rooms;
    const list = Array.isArray(values) ? values : [];
    for (const select of [this.form.elements.room_id, this.timerForm.elements.room_id]) {
      const current = select.value;
      select.replaceChildren(...list.map(room => {
        const option = document.createElement('option');
        option.value = room.room_id || room.id || room;
        option.textContent = room.display_name || room.name || option.value;
        return option;
      }));
      if (current) select.value = current;
    }
  }

  resetDraft() {
    this.editing = null;
    this.draft = null;
    this.form.reset();
    this.form.querySelector('.alarm-form-title').textContent = '新しいアラーム';
    this.form.querySelector('.alarm-form-actions button[type="submit"]').textContent = 'アラームを保存';
    this.drawDays([]);
  }

  drawDays(selected) {
    const container = this.form.querySelector('.alarm-days');
    container.replaceChildren(...DAYS.map(([value, label]) => {
      const wrapper = el('label', '', 'alarm-day');
      const input = document.createElement('input');
      input.type = 'checkbox'; input.name = 'day'; input.value = value; input.checked = selected.includes(value);
      wrapper.append(input, label); return wrapper;
    }));
  }

  current(view) { return this.active && this.view === view && view?.epoch === this.epoch(); }

  open(tab = 'alarms') {
    this.active = true;
    [...this.form.elements, ...this.timerForm.elements, this.reload].forEach(control => { control.disabled = false; });
    this.flight = null;
    this.view = {epoch:this.epoch()};
    this.snapshot = {alarms: [], revision: ''};
    this.timersList = [];
    this.renderList();
    this.renderTimers();
    this.resetDraft();
    this.drawRooms();
    return this.switchTab(tab);
  }

  close() {
    this.active = false;
    this.view = null;
    this.flight = null;
    this.stopCountdownTicker();
  }

  startCountdownTicker() {
    this.stopCountdownTicker();
    this.countdownHandle = setInterval(() => {
      if (!this.active || this.tab !== 'timers') return;
      let changed = false;
      for (const timer of this.timersList) {
        if (timer.remaining_seconds > 0) {
          timer.remaining_seconds -= 1;
          changed = true;
        }
      }
      if (changed) {
        for (const node of this.timerList.querySelectorAll('[data-timer-remaining]')) {
          const item = this.timersList.find(t => t.id === node.dataset.timerRemaining);
          if (item) node.textContent = `残り ${formatRemaining(item.remaining_seconds)}`;
        }
      }
    }, 1000);
  }

  stopCountdownTicker() {
    if (this.countdownHandle !== null) {
      clearInterval(this.countdownHandle);
      this.countdownHandle = null;
    }
  }

  async run(message, task, fallback) {
    const view = this.view;
    if (!this.current(view) || this.flight) return;
    const operation = this.flight = {};
    this.status.textContent = message;
    const controls = [
      ...this.form.elements,
      ...this.timerForm.elements,
      this.reload,
      ...this.list.querySelectorAll('button'),
      ...this.timerList.querySelectorAll('button'),
    ];
    controls.forEach(control => { control.disabled = true; });
    const current = () => this.current(view) && this.flight === operation;
    try {
      await task(current);
    } catch (error) {
      if (current()) this.status.textContent = error.apiMessage || fallback;
    } finally {
      if (current()) {
        this.flight = null;
        controls.forEach(control => { control.disabled = false; });
      }
    }
  }

  load() {
    return this.run('アラームを読み込み中…', async current => {
      const result = await this.request('', {method:'GET'});
      if (!current()) return;
      if (!Array.isArray(result?.alarms) || typeof result.revision !== 'string') throw new Error('invalid alarm response');
      this.snapshot = result;
      this.status.textContent = result.alarms.length ? '登録済みアラームを取得しました。' : '登録済みアラームはありません。';
      this.renderList();
    }, 'アラームを取得できませんでした。');
  }

  loadTimers() {
    return this.run('タイマーを読み込み中…', async current => {
      const result = await this.timerRequest('', {method:'GET'});
      if (!current()) return;
      if (!Array.isArray(result?.timers)) throw new Error('invalid timer response');
      this.timersList = result.timers.map(item => ({...item}));
      this.status.textContent = this.timersList.length ? '稼働中のタイマーを取得しました。' : '稼働中のタイマーはありません。';
      this.renderTimers();
    }, 'タイマーを取得できませんでした。');
  }

  renderList() {
    this.list.replaceChildren();
    if (!this.snapshot.alarms.length) { this.list.append(el('p', '登録すると、ここにアラームが表示されます。', 'alarm-empty')); return; }
    for (const alarm of this.snapshot.alarms) {
      const card = el('article', '', 'alarm-card');
      const days = (alarm.days || []).map(day => DAYS.find(item => item[0] === day)?.[1] || day).join('・');
      const schedule = days || alarm.date || '一回';
      card.append(el('h3', `${alarm.time}　${schedule}`));
      card.append(el('p', `${alarm.room_id}　${alarm.context_memo || '時間になりました'}`));
      if (!alarm.enabled) card.append(el('p', '停止中', 'alarm-disabled-badge'));
      if (alarm.is_emergency) card.append(el('p', '緊急通知', 'alarm-emergency'));
      const actions = el('div', '', 'alarm-card-actions');
      const toggle = el('button', alarm.enabled ? '一時停止' : '有効にする', alarm.enabled ? 'soft-button' : 'secondary-button');
      toggle.type = 'button';
      toggle.addEventListener('click', () => this.toggleEnabled(alarm));
      const edit = el('button', '変更', 'secondary-button'); edit.type = 'button'; edit.addEventListener('click', () => this.startEdit(alarm));
      const remove = el('button', '削除', 'danger-button'); remove.type = 'button'; remove.addEventListener('click', () => this.remove(alarm));
      actions.append(toggle, edit, remove); card.append(actions); this.list.append(card);
    }
  }

  renderTimers() {
    this.timerList.replaceChildren();
    if (!this.timersList.length) {
      this.timerList.append(el('p', '稼働中のタイマーはありません。', 'alarm-empty'));
      return;
    }
    for (const timer of this.timersList) {
      const card = el('article', '', 'alarm-card timer-card');
      card.append(el('h3', `${timer.timer_type} · ${timer.room_id}`));
      card.append(el('p', timer.theme || ''));
      const rem = el('p', `残り ${formatRemaining(timer.remaining_seconds)}`, 'timer-remaining');
      rem.dataset.timerRemaining = timer.id;
      card.append(rem);
      const actions = el('div', '', 'alarm-card-actions');
      const cancel = el('button', 'キャンセル', 'danger-button');
      cancel.type = 'button';
      cancel.addEventListener('click', () => this.cancelTimer(timer));
      actions.append(cancel);
      card.append(actions);
      this.timerList.append(card);
    }
  }

  async toggleEnabled(alarm) {
    if (this.flight) return;
    const request = {
      time: alarm.time,
      room_id: alarm.room_id,
      days: alarm.days || [],
      date: alarm.days?.length ? null : (alarm.date || null),
      context_memo: alarm.context_memo || '',
      is_emergency: Boolean(alarm.is_emergency),
      enabled: !alarm.enabled,
      revision: this.snapshot.revision,
    };
    return this.run(alarm.enabled ? 'アラームを停止中…' : 'アラームを有効化中…', async current => {
      const result = await this.request(`/${encodeURIComponent(alarm.id)}`, {
        method:'PUT', body:JSON.stringify(request), timeoutMs:20000,
      });
      if (!current()) return;
      this.snapshot = result;
      this.status.textContent = alarm.enabled ? 'アラームを停止しました。' : 'アラームを有効にしました。';
      this.renderList();
    }, 'アラームの状態を変更できませんでした。');
  }

  async startTimer() {
    if (this.flight) return;
    const f = this.timerForm.elements;
    const kind = f.kind.value;
    const room_id = f.room_id.value;
    if (!room_id) { this.status.textContent = '対象ルームを選んでください。'; return; }
    const payload = kind === 'pomodoro'
      ? {
          kind: 'pomodoro',
          room_id,
          work_minutes: Number(f.work_minutes.value || 25),
          break_minutes: Number(f.break_minutes.value || 5),
          cycles: Number(f.cycles.value || 4),
          work_end_theme: f.work_end_theme.value,
          break_end_theme: f.break_end_theme.value,
        }
      : {
          kind: 'normal',
          room_id,
          duration_minutes: Number(f.duration_minutes.value || 10),
          theme: f.theme.value,
        };
    return this.run('タイマーを開始中…', async current => {
      const result = await this.timerRequest('', {method:'POST', body:JSON.stringify(payload), timeoutMs:20000});
      if (!current()) return;
      this.timersList = (result.timers || []).map(item => ({...item}));
      this.status.textContent = 'タイマーを開始しました。';
      this.renderTimers();
    }, 'タイマーを開始できませんでした。');
  }

  async cancelTimer(timer) {
    if (this.flight || !window.confirm(`${timer.room_id} の「${timer.theme}」をキャンセルしますか？`)) return;
    return this.run('タイマーをキャンセル中…', async current => {
      const result = await this.timerRequest(`/${encodeURIComponent(timer.id)}`, {method:'DELETE'});
      if (!current()) return;
      this.timersList = (result.timers || []).map(item => ({...item}));
      this.status.textContent = 'タイマーをキャンセルしました。';
      this.renderTimers();
    }, 'タイマーをキャンセルできませんでした。');
  }

  startEdit(alarm) {
    this.editing = alarm.id; this.draft = {...alarm, revision:this.snapshot.revision};
    this.form.querySelector('.alarm-form-title').textContent = 'アラームを変更';
    this.form.querySelector('.alarm-form-actions button[type="submit"]').textContent = '変更を保存';
    this.form.elements.time.value = alarm.time || '';
    this.form.elements.room_id.value = alarm.room_id || '';
    this.form.elements.date.value = alarm.date || '';
    this.form.elements.context_memo.value = alarm.context_memo || '';
    this.form.elements.is_emergency.checked = Boolean(alarm.is_emergency);
    this.drawDays(alarm.days || []);
    this.form.scrollIntoView({behavior:'smooth', block:'nearest'});
  }

  payload() {
    return {time:this.form.elements.time.value, room_id:this.form.elements.room_id.value,
      days:[...this.form.querySelectorAll('input[name="day"]:checked')].map(input => input.value),
      date:this.form.elements.date.value || null, context_memo:this.form.elements.context_memo.value,
      is_emergency:this.form.elements.is_emergency.checked};
  }

  async save() {
    if (this.flight) return;
    const body = this.payload();
    if (!body.room_id) {this.status.textContent = '対象ルームを選んでください。'; return;}
    const path = this.editing ? `/${encodeURIComponent(this.editing)}` : '';
    const method = this.editing ? 'PUT' : 'POST';
    const request = this.editing ? {...body, enabled:this.draft.enabled, revision:this.draft.revision} : body;
    return this.run('アラームを保存中…', async current => {
      const result = await this.request(path, {method, body:JSON.stringify(request), timeoutMs:20000});
      if (!current()) return;
      this.snapshot = result;
      this.resetDraft();
      this.status.textContent = '保存しました。';
      this.renderList();
    }, '保存できませんでした。');
  }

  async remove(alarm) {
    if (this.flight || !window.confirm(`${alarm.time} のアラームを削除しますか？`)) return;
    const path = `/${encodeURIComponent(alarm.id)}?revision=${encodeURIComponent(this.snapshot.revision)}`;
    return this.run('削除中…', async current => {
      const result = await this.request(path, {method:'DELETE'});
      if (!current()) return;
      this.snapshot = result;
      if (this.editing === alarm.id) this.resetDraft();
      this.status.textContent = '削除しました。';
      this.renderList();
    }, '削除できませんでした。');
  }
}
