import {randomUUID} from './crypto_compat.js';
export function bindDialogBackdrop(dialog, canClose) {
  const outside = event => {
    if (event.target !== dialog) return false;
    const rect = dialog.getBoundingClientRect();
    return event.clientX < rect.left || event.clientX > rect.right
      || event.clientY < rect.top || event.clientY > rect.bottom;
  };
  let down = false;
  dialog.addEventListener('pointerdown', event => { down = outside(event); });
  dialog.addEventListener('click', event => {
    if (down && outside(event) && canClose()) dialog.close();
    down = false;
  });
}

const $ = id => document.getElementById('items-' + id);
const actionsByTarget = {
  user: [['gift', 'ペルソナに贈る'], ['consume', '自分で使う'], ['place', '現在地に置く']],
  location: [['pickup', '拾う'], ['consume_location', 'その場で使う']],
  persona: [],
};

function addsContext(action, item) {
  return action === 'consume' || (action === 'consume_location' && item?.item_type === 'food');
}

export class ItemsView {
  constructor({api, context, writable, persist, read, write, onComplete, openCreate = () => {}, openCloset = () => {}}) {
    Object.assign(this, {api, context, writable, persist, onComplete, openCloset});
    this.dialog = $('dialog');
    this.close = this.dialog.querySelector('button[type=submit]');
    for (const [id, action] of [['open-create', openCreate], ['open-closet', openCloset]]) {
      $(id).addEventListener('click', () => {
        if (!this.context() || !this.canClose()) return;
        this.dialog.close();
        action();
      });
    }
    bindDialogBackdrop(this.dialog, () => this.canClose());
    this.dialog.querySelector('form').addEventListener('submit', event => {
      if (!this.canClose()) event.preventDefault();
    });
    this.entry = document.getElementById('conversation-tools-button');
    this.entry.addEventListener('click', () => this.open());
    $('target').addEventListener('change', () => this.load());
    $('refresh').addEventListener('click', () => this.load());
    $('choice').addEventListener('change', () => this.detail());
    $('action').addEventListener('change', () => this.controls());
    $('amount').addEventListener('input', () => this.controls());
    $('execute').addEventListener('click', () => this.execute());
    $('forget').addEventListener('click', () => this.forget());
    this.dialog.addEventListener('cancel', event => {
      if (!this.canClose()) event.preventDefault();
    });
    this.dialog.addEventListener('close', () => {
      if (!this.dialog.open) this.clearImage();
    });
  }

  canClose() {
    if (this.view?.saving) return false;
    const edited = (!$('furniture-field').hidden && $('furniture').value.trim())
      || (!$('operation').hidden && Number($('amount').value) > 1);
    return !edited || window.confirm('入力した操作内容を破棄して閉じますか？');
  }

  current(view) {
    const context = this.context();
    return this.dialog.open && this.view === view && context?.state === view.state && context.epoch === view.epoch;
  }

  sync() {
    this.entry.disabled = !this.context();
    if (this.dialog.open && !this.current(this.view)) this.dialog.close();
    else if (this.dialog.open) this.controls();
  }

  open() {
    if (!this.context() || this.dialog.open) return;
    $('target').value = 'user';
    $('furniture').value = '';
    this.dialog.showModal();
    this.load();
  }

  async load() {
    const context = this.context();
    if (!context || !this.dialog.open || this.view?.saving) return;
    const view = {...context, target: $('target').value, items: [], loading: true};
    this.view = view;
    $('location').textContent = '';
    $('choice').replaceChildren();
    $('action').replaceChildren(...actionsByTarget[view.target].map(([value, label]) => new Option(label, value)));
    $('status').textContent = '読み込み中…';
    this.detail();
    try {
      const [list, places] = await Promise.all([
        this.api.items(view.room, view.target),
        view.target === 'user' ? this.api.locations(view.room).catch(() => null) : null,
      ]);
      if (!this.current(view)) return;
      if (list.room_id !== view.room || list.target !== view.target) throw new Error('room mismatch');
      view.location = view.target === 'location' ? list.location : places?.room_id === view.room ? places.current_location : '';
      view.items = list.items;
      $('location').textContent = view.target === 'persona' ? '' : `現在地：${view.location || '未取得・未設定'}`;
      $('choice').replaceChildren(...view.items.map((item, index) => new Option(
        `${item.name || item.id} ×${item.amount}${item.furniture ? ' / ' + item.furniture : ''}`, String(index),
      )));
      $('status').textContent = view.items.length ? '' : 'アイテムがありません。';
      this.detail();
    } catch {
      if (this.current(view)) $('status').textContent = '一覧を取得できませんでした。再取得してください。';
    } finally {
      view.loading = false;
      if (this.current(view)) this.controls();
    }
  }

  selected() {
    return this.view.items[$('choice').selectedIndex];
  }

  detail() {
    const view = this.view;
    const item = this.selected();
    $('detail').textContent = item ? [
      item.category, item.description, item.furniture && `配置場所：${item.furniture}`,
    ].filter(Boolean).join('\n') || '詳細なし' : '';
    $('amount').value = '1';
    $('amount').max = String(Math.min(item?.amount || 1, 99));
    $('text-only').checked = false;
    this.clearImage();
    if (item?.image_path) this.loadImage(view, item);
    this.controls();
  }

  clearImage() {
    this.imageRequest?.abort();
    this.imageRequest = null;
    const image = $('image');
    if (image.src.startsWith('blob:')) URL.revokeObjectURL(image.src);
    image.removeAttribute('src');
    image.hidden = true;
  }

  async loadImage(view, item) {
    const request = new AbortController();
    this.imageRequest = request;
    try {
      const blob = await this.api.chatImage(view.room, item.image_path, request.signal);
      if (!this.current(view) || request.signal.aborted) return;
      const image = $('image');
      image.src = URL.createObjectURL(blob);
      image.hidden = false;
    } catch {
      if (this.current(view) && !request.signal.aborted) $('detail').textContent += '\n画像を表示できません。';
    }
  }

  controls() {
    const view = this.view;
    const pending = view.state.itemPending;
    const action = $('action').value;
    const item = this.selected();
    const append = addsContext(action, item);
    const blocked = view.loading || view.saving;
    $('target').disabled = $('refresh').disabled = blocked;
    $('choice').disabled = blocked || !item;
    $('operation').hidden = view.target === 'persona' || Boolean(pending);
    $('operation').disabled = blocked;
    $('furniture-field').hidden = action !== 'place';
    $('text-only-field').hidden = !append || !item?.image_path || Boolean(view.state.draftAttachments.length);
    const amount = Number($('amount').value);
    const valid = item && action && Number.isInteger(amount) && amount >= 1 && amount <= Math.min(item.amount, 99)
      && (action !== 'place' && view.target !== 'location' || Boolean(view.location));
    $('execute').disabled = blocked || !this.writable(view.state) || (!pending && !valid);
    $('execute').textContent = pending ? '同じ操作IDで再確認' : append ? '使用して入力欄に追加' : '実行';
    $('forget').hidden = !pending;
    $('forget').disabled = blocked;
    this.close.disabled = Boolean(view.saving);
    if (pending && !view.saving) $('status').textContent = `「${pending.label}」の結果を確認できていません。在庫を確認し、必要なら同じ操作IDで再確認してください。`;
  }

  forget() {
    const view = this.view;
    if (!this.current(view) || view.saving || !view.state.itemPending) return;
    if (!window.confirm('元の操作結果は未確認です。一覧で数量・配置を確認しましたか？')) return;
    const previous = view.state.itemPending;
    view.state.itemPending = null;
    if (!this.persist(view.room)) view.state.itemPending = previous;
    this.load();
  }

  async execute() {
    const view = this.view;
    if (!this.current(view) || $('execute').disabled) return;
    const {room, state} = view;
    const existing = state.itemPending;
    const item = this.selected();
    const action = $('action').value;
    const amount = Number($('amount').value);
    const label = existing?.label || `${item.name || item.id} ×${amount} / ${$('action').selectedOptions[0].textContent}`;
    const preserve = !existing && addsContext(action, item) && item.image_path && state.draftAttachments.length;
    const place = action === 'place' ? $('furniture').value.trim() : item?.furniture || '';
    const destination = ['place', 'pickup', 'consume_location'].includes(action)
      ? `\n場所：${view.location}${place ? ' / ' + place : ''}` : '';
    const prompt = existing ? `「${label}」を同じ操作IDで再確認しますか？`
      : `「${label}」を実行しますか？${destination}${preserve ? '\n現在の添付を保持し、アイテムの情報は本文だけ追加します。' : ''}`;
    if (!window.confirm(prompt)) return;
    view.saving = true;
    $('status').textContent = '処理中…';
    this.controls();
    let complete = false;
    try {
      let pending = existing;
      if (!pending) {
        let attachment = null;
        if (addsContext(action, item) && item.image_path && !state.draftAttachments.length && !$('text-only').checked) {
          const blob = await this.api.chatImage(room, item.image_path, new AbortController().signal);
          if (!this.current(view)) return;
          const extension = {'image/png':'png', 'image/jpeg':'jpg', 'image/webp':'webp'}[blob.type];
          if (!extension) throw new Error('unsupported image');
          const saved = await this.api.uploadChatImage(room, new File([blob], `item.${extension}`, {type:blob.type}));
          if (!this.current(view)) return;
          attachment = {path:saved.attachment_id, name:item.name || 'アイテム画像'};
        }
        if (destination) {
          const location = await this.api.locations(room);
          if (!this.current(view)) return;
          if (location.room_id !== room || location.current_location !== view.location) {
            view.items = [];
            $('choice').replaceChildren();
            $('status').textContent = '現在地が変わりました。再取得してから選び直してください。';
            return;
          }
        }
        pending = {label, attachment, payload: {
          action, amount, item_id: item.id, location: view.location || '',
          furniture: place,
          client_action_id: `desktop-item-${randomUUID()}`,
        }};
        state.itemPending = pending;
        if (!this.persist(room)) {
          state.itemPending = null;
          throw new Error('storage');
        }
      }
      const result = await this.api.itemAction(room, pending.payload);
      if (!this.current(view)) return;
      if (result.room_id !== room || result.client_action_id !== pending.payload.client_action_id || result.action !== pending.payload.action) throw new Error('action mismatch');
      const {draft, draftAttachments} = state;
      if (result.chat_context) {
        state.draft = [draft, result.chat_context].filter(Boolean).join('\n\n');
        if (!draftAttachments.length && pending.attachment) state.draftAttachments = [pending.attachment];
      }
      state.itemPending = null;
      if (!this.persist(room)) {
        Object.assign(state, {draft, draftAttachments, itemPending: pending});
        throw new Error('storage');
      }
      complete = true;
      this.dialog.close();
      this.onComplete(room, Boolean(result.chat_context));
    } catch {
      if (this.current(view) && !state.itemPending) {
        $('status').textContent = '実行前の準備に失敗しました。画像が原因の場合は「本文だけ下書きに追加」を選べます。';
      }
    } finally {
      view.saving = false;
      if (!complete && this.current(view)) this.controls();
    }
  }
}
