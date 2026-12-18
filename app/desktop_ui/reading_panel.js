function node(tag, value) {
  const element = document.createElement(tag);
  element.textContent = value;
  return element;
}

function dateLabel(value) {
  if (!value) return '';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('ja-JP');
}

const emotionLabels = {
  active:'申告中', unreported:'未申告', settled:'本人が終了', expired:'提示期間終了',
  below_threshold:'参考値が提示基準未満', disabled:'使用停止中', invalid:'記録・設定を確認してください',
  unsupported:'未対応の項目',
};

export function renderPersistentEmotions(result, status, entry) {
  if (result.persistent_emotions_available !== true || !Array.isArray(result.persistent_emotions)) {
    status.textContent = '持続感情を取得できませんでした。';
    return;
  }
  status.textContent = result.persistent_emotions.length ? '' : '表示できる感情項目がありません。';
  const items = [...result.persistent_emotions].sort((left, right) =>
    Number(String(right.category).startsWith('custom_')) - Number(String(left.category).startsWith('custom_')));
  for (const row of items) {
    const card = node('article', '');
    const values = node('dl', '');
    values.className = 'management-values';
    const number = value => Number.isFinite(value) ? value.toLocaleString('ja-JP', {maximumFractionDigits:2}) : '—';
    for (const [label, value] of [
      ['申告値', number(row.intensity)], ['取得時の参考値', number(row.current_intensity)],
      ['申告日時', dateLabel(row.started_at) || '—'],
    ]) values.append(node('dt',label),node('dd',value));
    card.append(node('h3', row.name || '名前不明の項目'),
      node('p', emotionLabels[row.presentation_status] || '状態を確認できません'), values);
    entry.append(card);
  }
}

export class ReadingPanel {
  constructor({api, room, epoch, onUnread}) {
    Object.assign(this, {api, room, epoch, onUnread});
    this.approvals = new Map();
    this.root = document.getElementById('reading-panel-template').content.firstElementChild.cloneNode(true);
    this.title = this.root.querySelector('#reading-title');
    this.choice = this.root.querySelector('#reading-choice');
    this.field = this.root.querySelector('#reading-choice-field');
    this.entry = this.root.querySelector('#reading-entry');
    this.status = this.root.querySelector('#reading-status');
    this.refresh = this.root.querySelector('#reading-refresh');
    this.choice.addEventListener('change', () => this.select());
    this.refresh.addEventListener('click', () => this.load(this.view.kind));
  }

  current(view) {
    return this.root.isConnected && this.view === view && view.room === this.room() && view.epoch === this.epoch();
  }

  close() {
    this.view = null;
    this.clearEntry();
    this.choice.replaceChildren();
    this.field.hidden = true;
  }

  async load(kind, notice = '') {
    this.close();
    const view = {room: this.room(), epoch: this.epoch(), kind, serial: 0, rows: []};
    this.view = view;
    const letters = kind === 'letters';
    this.title.textContent = letters ? '手紙箱' : kind === 'emotions' ? '持続感情' : 'Twitter草稿';
    this.status.textContent = view.room ? '読み込み中…' : 'ルームに接続してください。';
    this.refresh.setAttribute('aria-label', kind === 'emotions' ? '持続感情を再取得' : '一覧を再取得');
    this.refresh.disabled = true;
    if (!view.room) return;
    try {
      const result = await (kind === 'emotions' ? this.api.status(view.room)
        : letters ? this.api.letters(view.room) : this.api.twitterDrafts(view.room));
      if (!this.current(view)) return;
      if (result.room_id !== view.room) throw new Error('room mismatch');
      if (kind === 'emotions') {
        this.showEmotions(result);
        return;
      }
      if (letters) this.onUnread(result.unread_count);
      view.rows = letters ? result.letters : result.drafts;
      if (!letters && view.rows.some(row => row.room_name !== view.room)) throw new Error('draft room mismatch');
      this.field.hidden = !view.rows.length;
      this.choice.append(new Option('選択してください', ''));
      for (const row of view.rows) {
        const label = letters ? this.letterLabel(row) : [
          dateLabel(row.timestamp), row.content.replace(/\s+/g, ' ').slice(0, 40),
        ].filter(Boolean).join(' · ') || '本文なし';
        this.choice.append(new Option(label, row.id));
      }
      this.status.textContent = notice || (view.rows.length ? '' : letters ? '手紙はまだありません。' : '承認待ちの草稿はありません。');
    } catch {
      if (this.current(view)) this.status.textContent = notice ? notice + ' 一覧を更新できませんでした。'
        : kind === 'emotions' ? '持続感情を取得できませんでした。' : '一覧を取得できませんでした。';
    } finally {
      if (this.current(view)) this.refresh.disabled = false;
    }
  }

  showEmotions(result) {
    renderPersistentEmotions(result, this.status, this.entry);
  }

  letterLabel(letter) {
    return [letter.read ? letter.title : `未読 · ${letter.title}`, dateLabel(letter.created_at)].filter(Boolean).join(' · ');
  }

  clearEntry() {
    this.mediaRequest?.abort();
    for (const image of this.entry.querySelectorAll('img')) URL.revokeObjectURL(image.src);
    this.entry.replaceChildren();
  }

  async showDraft(view, row, current) {
    this.entry.append(node('h3','草稿の本文'), node('p',row.content || '本文なし'));
    this.entry.append(node('p', [dateLabel(row.timestamp), `文字数 ${row.twitter_length} / ${row.limit}`].filter(Boolean).join(' · ')));
    if (row.reply_to_url || row.reply_to_id) {
      this.entry.append(node('p', `返信先：${row.reply_to_url || row.reply_to_id}`));
    }
    for (const warning of row.warnings) this.entry.append(node('p', warning));
    this.mediaRequest = new AbortController();
    const media = [];
    for (const [index, path] of row.media_paths.entries()) {
      const holder = node('figure', '');
      const caption = node('figcaption', `添付画像 ${index + 1} を読み込み中…`);
      holder.append(caption);
      this.entry.append(holder);
      media.push(this.showDraftImage(view.room, path, this.mediaRequest.signal, holder, caption, current, index));
    }
    const key = JSON.stringify([view.epoch, view.room, row.id]);
    const approve = node('button', '承認して投稿');
    approve.type = 'button';
    approve.className = 'secondary-button';
    approve.disabled = true;
    if (this.approvals.has(key)) this.status.textContent = this.approvals.get(key);
    approve.addEventListener('click', () => this.approveDraft(view, row, current, approve, key));
    this.entry.append(approve);
    const verified = (await Promise.all(media)).every(Boolean);
    if (!current()) return;
    approve.disabled = !verified || this.approvals.has(key) || !row.content.trim() || row.twitter_length > row.limit;
    if (!verified) this.status.textContent = '添付画像を確認できないため、この草稿は投稿できません。';
  }

  async approveDraft(view, row, current, button, key) {
    if (!current() || this.approvals.has(key) || !window.confirm('この下書きを承認して投稿しますか？')) return;
    this.approvals.set(key, '投稿結果を確認中…');
    button.disabled = true;
    this.status.textContent = this.approvals.get(key);
    try {
      const result = await this.api.approveTwitterDraft(view.room, row);
      if (result.posted === true && result.status === 'posted') {
        this.approvals.set(key, '承認して投稿しました。');
        if (this.current(view)) await this.load('drafts', '承認して投稿しました。');
      } else if (result.status === 'failed') {
        this.approvals.delete(key);
        if (current()) this.status.textContent = result.detail || '投稿に失敗しました。';
      } else throw new Error('unknown result');
    } catch {
      const message = '投稿結果を確認できませんでした。投稿先と草稿一覧で結果を確認してください。';
      this.approvals.set(key, message);
      if (current()) this.status.textContent = message;
    } finally {
      if (current()) button.disabled = this.approvals.has(key);
    }
  }

  async showDraftImage(room, path, signal, holder, caption, current, index) {
    try {
      const image = await this.api.chatImage(room, path, signal);
      if (signal.aborted || !current()) return;
      const preview = document.createElement('img');
      preview.alt = `草稿の添付画像 ${index + 1}`;
      preview.src = URL.createObjectURL(image);
      holder.replaceChildren(preview);
      return true;
    } catch {
      if (!signal.aborted && current()) caption.textContent = `添付画像 ${index + 1} を取得できませんでした。`;
      return false;
    }
  }

  async select() {
    const view = this.view;
    if (!view || !this.current(view)) return;
    const serial = ++view.serial;
    const row = view.rows.find(item => item.id === this.choice.value);
    const current = () => this.current(view) && serial === view.serial;
    this.clearEntry();
    this.status.textContent = '';
    if (!row) return;
    if (view.kind === 'drafts') {
      this.showDraft(view, row, current);
      return;
    }
    this.status.textContent = '本文を読み込み中…';
    try {
      const letter = await this.api.letter(view.room, row.id);
      if (letter.room_id !== view.room || letter.id !== row.id) throw new Error('letter mismatch');
      if (letter.read_at && view.room === this.room() && view.epoch === this.epoch()) this.onUnread();
      if (!this.current(view)) return;
      row.read = Boolean(letter.read_at);
      const option = [...this.choice.options].find(option => option.value === row.id);
      if (option) option.textContent = this.letterLabel(row);
      if (!current()) return;
      this.status.textContent = '';
      this.entry.append(node('h3', letter.title), node('p', dateLabel(letter.created_at)), node('p', letter.body));
      const remove = node('button', '手紙を削除');
      remove.type = 'button';
      remove.className = 'danger-button';
      remove.addEventListener('click', async () => {
        if (!current() || !window.confirm('この手紙を削除しますか？')) return;
        remove.disabled = true;
        try {
          await this.api.deleteLetter(view.room, row.id);
          if (current()) await this.load('letters', '手紙を削除しました。');
        } catch (error) {
          if (current()) this.status.textContent = error.apiMessage || '手紙を削除できませんでした。';
          remove.disabled = false;
        }
      });
      this.entry.append(remove);
    } catch {
      if (current()) this.status.textContent = '手紙を取得できませんでした。一覧を再取得してください。';
    }
  }
}
