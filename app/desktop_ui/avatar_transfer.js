// 表情エディターの保存先は開いた時点のルームに固定する。
export class AvatarLibrary {
  constructor(editor, rooms) {
    this.editor = editor;
    this.rooms = rooms;
    const find = this.find = editor.find;
    this.dialog = find('library');
    this.status = find('library-status');
    this.review = find('review');
    this.submit = find('library-submit');
    this.parts = find('parts');
    this.from = find('from');
    this.name = find('name');
    find('add-name').onclick = () => this.open('add');
    find('remove-name').onclick = () => this.open('remove');
    find('olivie').onclick = () => this.open('olivie');
    find('import').onclick = () => this.open('copy');
    find('library-close').onclick = () => this.close();
    this.dialog.oncancel = event => {
      event.preventDefault();
      if (!this.busy) this.close();
    };
    this.name.onkeydown = event => {
      if (event.key === 'Enter' && !event.isComposing) this.submit.click();
    };
    this.parts.onchange = () => this.invalidate();
    this.submit.onclick = () => this.run();
  }

  sync(slot, ready) {
    this.find('add-name').disabled = !ready;
    this.find('remove-name').disabled = !ready || !slot || ['idle','thinking','profile'].includes(slot);
    this.find('olivie').disabled = !ready;
    this.find('import').disabled = !ready;
  }

  close() {
    this.operation = null;
    this.dialog.close();
    this.from.replaceChildren();
    this.name.value = '';
    this.review.replaceChildren();
    this.status.textContent = '';
    this.preview = null;
  }

  invalidate() {
    this.preview = null;
    this.review.hidden = true;
    this.review.replaceChildren();
    this.status.textContent = '';
    this.submit.textContent = 'コピー内容を確認';
    this.submit.disabled = !this.from.value || !this.parts.querySelector('input:checked');
    if (!this.from.options.length) this.status.textContent = 'ほかのルームがありません。';
  }

  open(action) {
    const editor = this.editor;
    const slot = this.find('slot').value;
    const config = editor.config;
    if (!config || !editor.active || config.room_id !== editor.room()) return;
    const dirty = ['x','y','zoom'].some(k => editor.framing[k] !== config.framing[k])
      || Object.keys(config.breathing || {}).some(k => editor.breathing[k] !== config.breathing[k])
      || this.find('mode').value !== config.mode;
    if (dirty) {
      this.find('status').textContent = '先に変更を保存するか、保存済み設定を読み直してください。';
      return;
    }
    this.close();
    const room = config.room_id;
    this.operation = {action, slot, room, context:editor.context, revision:config.names_revision};
    this.busy = false;
    this.find('library-close').disabled = this.submit.disabled = this.parts.disabled = this.name.disabled = false;
    this.find('library-title').textContent = {
      olivie:'配布版オリヴェの最新外見・設定を適用',
      add:'表情を追加', remove:'表情をリストから削除', copy:'別のルームから外見をコピー',
    }[action];
    this.find('library-target').textContent = (action === 'copy' ? 'コピー先　' : '対象　') + editor.name() +
      (editor.name() === room ? '' : '（' + room + '）');
    this.find('new-name').hidden = action !== 'add';
    this.parts.hidden = action !== 'copy';
    this.review.hidden = true;
    if (action === 'copy') {
      for (const item of this.rooms()) {
        if (item.room_id === room) continue;
        const label = item.display_name === item.room_id ? item.display_name :
          item.display_name + '（' + item.room_id + '）';
        this.from.add(new Option(label,item.room_id));
      }
      this.invalidate();
    } else if (action === 'olivie') {
      this.status.textContent = '会話や記憶はそのまま保持され、アバター画像とアニメーション設定だけが更新されます。対象ルームの同名の表情・瞬き・構図・深度・タッチ範囲と背景の透明度などを上書きし、静止画表示に切り替えます。';
      this.submit.textContent = '適用する';
    } else if (action === 'remove') {
      this.status.textContent = '「' + slot + '」をリストから外します。同じ名前を再登録すると画像や瞬きも再利用できます。';
      this.submit.textContent = 'リストから外す';
    } else {
      this.submit.textContent = '追加する';
    }
    this.dialog.showModal();
    if (action === 'add') this.name.focus();
    else if (action !== 'copy') this.find('library-close').focus();
    else this.from.focus();
  }

  showPreview(result, request) {
    this.preview = {...request, confirmation:result.confirmation};
    this.review.replaceChildren();
    const {add, overwrite, skip} = result.changes;
    for (const [title, items] of [['追加',add],['上書き',overwrite],['対象外',skip]]) {
      if (!items.length) continue;
      const heading = document.createElement('strong');
      heading.textContent = title + '（' + items.length + '件）';
      const list = document.createElement('ul');
      for (const text of items) {
        const li = document.createElement('li');
        li.textContent = text;
        list.append(li);
      }
      this.review.append(heading, list);
    }
    this.review.hidden = false;
    this.submit.disabled = !(add.length || overwrite.length);
    this.submit.textContent = overwrite.length ? '上書きしてコピー' : 'コピーを実行';
    this.status.textContent = this.submit.disabled ? 'コピーできる変更はありません。' : 'まだ保存していません。変更内容をご確認ください。';
    this.review.scrollIntoView({block:'nearest'});
  }

  async run() {
    const op = this.operation;
    const editor = this.editor;
    const current = () => this.operation === op && editor.context === op.context &&
      editor.active && editor.room() === op.room && editor.epoch() === op.context.epoch;
    if (!op || this.busy || !current()) return;
    const isSample = op.action === 'olivie';
    const isCopy = op.action === 'copy';
    const previewing = isCopy && !this.preview;
    const request = isCopy ? this.preview || {
      source_room:this.from.value,
      sections:Array.from(this.parts.querySelectorAll('input:checked'),el=>el.value),
    } : {action:op.action, name:op.action === 'add' ? this.name.value.trim() : op.slot, revision:op.revision};
    if (!isSample && !isCopy && !request.name) {
      this.status.textContent = '表情名を入力してください。';
      return;
    }
    this.busy = this.submit.disabled = this.find('library-close').disabled = this.parts.disabled = this.name.disabled = true;
    this.status.textContent = previewing ? 'コピーする内容を確認中…' : '保存中…';
    try {
      const result = isSample ? await editor.api.applyOlivieAvatar(op.room) :
        isCopy ? await editor.api.transferAvatar(op.room,request) :
        await editor.api.editExpressionName(op.room,request);
      if (!current() || result.room_id !== op.room) return;
      if (previewing) {
        this.showPreview(result, request);
        return;
      }
      this.close();
      if (isSample) editor.refreshAppearance();
      editor.blink?.bind(null);
      editor.config = null;
      editor.requested = false;
      const reload = editor.open();
      const token = editor.editorToken;
      await reload;
      if (editor.editorToken !== token || !editor.active || editor.context !== op.context || !editor.config) return;
      if (op.action === 'add') this.find('slot').value = result.name;
      else if (isSample || op.action === 'remove') this.find('slot').value = 'idle';
      editor.renderEditor();
      this.find('status').textContent = isSample ? '配布版オリヴェの外見を適用しました。' :
        isCopy ? '選択した外見をコピーしました。' :
        op.action === 'add' ? '表情を追加しました。画像を登録できます。' : '表情をリストから外しました。';
    } catch (error) {
      if (!current()) return;
      if (isCopy) this.invalidate();
      this.status.textContent = error.apiMessage || '処理を確認できません。保存済み設定を読み直してください。';
      this.submit.disabled = false;
    } finally {
      if (current()) {
        this.busy = this.find('library-close').disabled = this.parts.disabled = this.name.disabled = false;
      }
    }
  }
}
