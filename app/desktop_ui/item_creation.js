import {randomUUID, canGenerateUUID} from './crypto_compat.js';
const $ = id => document.getElementById('item-create-' + id);

export class ItemCreation {
  constructor({api, read, write, current, view, writable, refresh, onControls}) {
    Object.assign(this, {api, read, write, current, view, writable, refresh, onControls});
    this.form = $('form');
    for (const operation of ['profile','image']) {
      $(operation).addEventListener('click', () => this.generate(operation));
    }
    $('kind').addEventListener('change', () => this.controls(this.view()));
    $('photo').addEventListener('change', () => {
      const file = $('photo').files[0];
      if (!file) return;
      this.setImage(URL.createObjectURL(file), null, file);
      this.removeImage = false;
      this.onControls();
    });
    this.form.addEventListener('submit', event => {
      event.preventDefault();
      this.submit();
    });
  }

  key(room) {
    return `item-create:${room}`;
  }

  open(room) {
    this.editing = null;
    this.removeImage = false;
    this.fillTaste({});
    this.form.reset();
    this.clearGeneration();
    this.generationPending = this.read(this.key(room) + ':generation', null);
    this.pending = this.read(this.key(room), null);
    this.message(this.pending ? '前回の作成結果を同じ受付IDで確認できます。' : '');
    if (this.pending || this.generationPending) {
      this.fill(this.pending || this.generationPending.input);
      if (this.pending?.profile?.taste_profile) this.fillTaste(this.pending.profile.taste_profile);
      if (this.generationPending) this.message('前回の生成結果を同じ受付IDで確認できます。');
    }
  }

  fill(payload) {
    $('name').value = payload.name;
    $('category').value = payload.category;
    $('amount').value = String(payload.amount);
    $('description').value = payload.base_description;
    $('kind').value = payload.kind;
  }

  message(value) {
    $('status').textContent = value;
  }

  controls(view) {
    $('taste-row').hidden = $('kind').value !== 'food';
    const blocked = view.loading || view.saving;
    $('fields').disabled = blocked || Boolean(this.pending || this.generationPending) || !this.writable(view.state);
    for (const operation of ['profile','image']) {
      $(operation).disabled = blocked || Boolean(this.pending) || !this.writable(view.state)
        || Boolean(this.generationPending && this.generationPending.operation !== operation);
      $(operation).textContent = this.generationPending?.operation === operation
        ? '生成結果を確認' : operation === 'profile' ? 'AIで内容を生成' : '画像を生成';
    }
    $('submit').disabled = blocked || Boolean(this.generationPending) || !this.writable(view.state);
    for (const button of $('preview').querySelectorAll('button')) {
      button.disabled = blocked || Boolean(this.pending || this.generationPending) || !this.writable(view.state);
    }
    $('kind').disabled = Boolean(this.editing);
    $('amount').disabled = Boolean(this.editing);
    $('reference').disabled = $('image').disabled || Boolean(this.editing);
    if (this.editing) {
      $('image').disabled = true;
      $('profile').disabled = true;
    }
    $('submit').textContent = this.editing ? '変更を保存' : this.pending ? '作成結果を確認' : '所持品に作成';
  }

  setImage(url, path, file = null) {
    if (this.imageUrl) URL.revokeObjectURL(this.imageUrl);
    this.imageUrl = url;
    this.imagePath = path;
    this.photoFile = file;
    this.renderPreview();
  }

  clearGeneration() {
    this.profile = null;
    this.setImage(null, null);
  }

  async edit(item, owner, revision) {
    const view = this.view();
    this.open(view.room);
    this.editing = {owner, revision, item_id:item.id};
    this.fill({name:item.name,category:item.category,amount:item.amount,
      kind:item.item_type === 'food' || item.taste_profile ? 'food' : 'standard',
      base_description:item.description || ''});
    this.fillTaste(item.taste_profile || {});
    this.onControls();
    if (!item.image_path) return;
    const edit = this.editing;
    try {
      const blob = await this.api.chatImage(view.room, item.image_path);
      if (this.current(view) && this.editing === edit && !this.photoFile && !this.removeImage) {
        this.setImage(URL.createObjectURL(blob), null);
        this.onControls();
      }
    } catch {
      if (this.current(view) && this.editing === edit) this.message('保存済みの写真を表示できませんでした。');
    }
  }

  async uploadPhoto(room, file) {
    return (await this.api.uploadChatImage(room, file)).attachment_id;
  }

  fillTaste(profile) {
    this.taste = {...profile};
    for (const input of this.form.querySelectorAll('[data-item-taste]')) {
      input.value = this.taste[input.dataset.itemTaste] ?? '';
    }
  }

  tasteProfile() {
    const profile = {...this.taste};
    for (const input of this.form.querySelectorAll('[data-item-taste]')) {
      const key = input.dataset.itemTaste;
      if (Number.isFinite(input.valueAsNumber)) profile[key] = input.valueAsNumber;
      else if (typeof this.taste[key] === 'number') delete profile[key];
    }
    return profile;
  }

  async saveEdit(view) {
    const input = this.input();
    const taste = this.tasteProfile();
    view.saving = true;
    this.onControls();
    try {
      const file = this.photoFile;
      const image_path = file ? await this.uploadPhoto(view.room, file) : null;
      if (!this.current(view)) return;
      const snapshot = await this.api.manageItem(view.room, {...this.editing, operation:'edit',
        name:input.name, category:input.category, description:input.base_description,
        taste_profile:taste, image_path, remove_image:this.removeImage});
      if (!this.current(view)) return;
      this.editing.revision = snapshot.revision;
      if (file) {
        this.photoFile = null;
        $('photo').value = '';
      }
      this.removeImage = false;
      this.message('変更を保存しました。');
    } catch (error) {
      if (this.current(view)) this.message(error.status === 409
        ? '別の画面で所持品が更新されました。編集内容を保持しています。'
        : '変更を保存できませんでした。編集内容と写真を保持しています。');
    } finally {
      view.saving = false;
      if (this.current(view)) this.onControls();
    }
  }

  renderPreview() {
    const preview = $('preview');
    preview.replaceChildren();
    preview.hidden = !this.profile && !this.imageUrl;
    if (this.profile) {
      const labels = {description:'説明', flavor_text:'紹介文', appearance:'外観', taste_profile:'味覚',
        time_profile:'味の変化', physical_sensation:'身体感覚', emotion:'感情', texture:'質感',
        sweetness:'甘味', saltiness:'塩味', sourness:'酸味', bitterness:'苦味', umami:'旨味'};
      const list = document.createElement('dl');
      list.className = 'management-values';
      const add = (value, prefix = '') => {
        for (const [key, detail] of Object.entries(value)) {
          if (detail == null || ['name','category','kind','id','creator','image_path','amount'].includes(key)) continue;
          const label = prefix + (labels[key] || key);
          if (typeof detail === 'object' && !Array.isArray(detail)) add(detail, label + ' · ');
          else {
            const term = document.createElement('dt'), text = document.createElement('dd');
            term.textContent = label;
            text.textContent = Array.isArray(detail) ? detail.join('、') : String(detail);
            list.append(term,text);
          }
        }
      };
      add(this.profile);
      preview.append(list, this.previewRemoval('生成内容を取り消す', () => {this.profile = null;}));
    }
    if (this.imageUrl) {
      const image = document.createElement('img');
      image.src = this.imageUrl;
      image.alt = 'アイテム写真のプレビュー';
      preview.append(image, this.previewRemoval('写真を取り外す', () => {
        $('photo').value = '';
        this.removeImage = true;
        this.setImage(null, null);
      }));
    }
  }

  previewRemoval(label, remove) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'text-button';
    button.textContent = label;
    button.addEventListener('click', () => {
      remove();
      this.renderPreview();
      this.onControls();
    });
    return button;
  }

  input() {
    return {kind:$('kind').value, name:$('name').value.trim(), category:$('category').value.trim(),
      amount:$('amount').valueAsNumber, base_description:$('description').value.trim()};
  }

  async generate(operation) {
    const view = this.view();
    if (!this.current(view) || view.target !== 'user' || $(operation).disabled) return;
    if (!navigator.locks || !canGenerateUUID()) {
      this.message('生成するにはHTTPSかこの端末のlocalhostから接続してください。');
      return;
    }
    const key = this.key(view.room) + ':generation';
    view.saving = true;
    this.onControls(view);
    try {
      await navigator.locks.request(key, {ifAvailable:true}, async lock => {
        if (!this.current(view)) return;
        if (!lock) {this.message('別のタブで生成を確認しています。');return;}
        const saved = this.read(key, null);
        if (saved && saved.payload.client_request_id !== this.generationPending?.payload.client_request_id) {
          this.generationPending = saved;
          this.fill(saved.input);
          this.message('前回の生成結果を確認してください。');
          return;
        }
        if (!saved) {
          const input = this.input();
          if (!input.name) {this.message('名前を入力してください。');return;}
          if (!window.confirm('入力を本体で設定したAIへ送信します。利用料がかかる場合があります。生成しますか？')) return;
          const {kind,name,category,base_description} = input;
          const payload = operation === 'profile' ? {kind,name,category,base_description}
            : {prompt:[name,base_description].filter(Boolean).join('\n').slice(0,4000)};
          const photo = operation === 'profile' ? this.photoFile : $('reference').files[0];
          if (photo) {
            const path = await this.uploadPhoto(view.room, photo);
            if (!this.current(view)) return;
            if (operation === 'profile') payload.image_path = path;
            else payload.reference_image_paths = [path];
          } else if (operation === 'profile' && this.imagePath) payload.image_path = this.imagePath;
          payload.client_request_id = 'desktop-item-' + operation + '-' + randomUUID();
          this.generationPending = {input,operation,payload};
          if (!this.write(key,this.generationPending)) {
            this.generationPending = null;
            this.message('受付IDを保存できませんでした。');
            return;
          }
        }
        const {payload} = this.generationPending;
        this.message('生成結果を確認中…');
        let result;
        try {result = await this.api.itemGeneration(view.room,operation,payload);}
        catch (error) {
          if (error.status >= 400 && error.status < 500 && error.status !== 429 && this.write(key,null)) {
            if (this.current(view)) {
              this.generationPending = null;
              this.message('生成できませんでした。入力と本体のAI設定を確認してください。');
            }
            return;
          }
          throw error;
        }
        if (!this.current(view)) return;
        if (result.room_id !== view.room || result.client_request_id !== payload.client_request_id) throw new Error('generation mismatch');
        if (result.status === 'in_progress') {this.message('本体で生成中です。「生成結果を確認」で照合できます。');return;}
        if (result.status === 'failed') {
          if (!this.write(key,null)) throw new Error('storage');
          this.generationPending = null;
          this.message('生成に失敗しました。入力を保持しています。');
          return;
        }
        if (!['succeeded','replayed'].includes(result.status)) throw new Error('unconfirmed generation');
        if (operation === 'profile') {
          if (!result.profile || !Object.keys(result.profile).length) throw new Error('empty profile');
          this.profile = result.profile;
          this.fillTaste(result.profile.taste_profile || {});
        } else {
          if (!result.image_path) throw new Error('missing image');
          const image = await this.api.chatImage(view.room,result.image_path);
          if (!this.current(view)) return;
          this.setImage(URL.createObjectURL(image), result.image_path);
        }
        if (!this.write(key,null)) throw new Error('storage');
        this.generationPending = null;
        this.renderPreview();
        this.message('生成しました。内容を確認して保存できます。');
      });
    } catch {
      if (this.current(view)) this.message('生成結果は未確認です。「生成結果を確認」で照合してください。');
    } finally {
      view.saving = false;
      if (this.current(view)) this.onControls(view);
    }
  }

  async submit() {
    const view = this.view();
    if (!this.current(view) || view.target !== 'user' || $('submit').disabled) return;
    if (this.editing) return this.saveEdit(view);
    if (!navigator.locks || !canGenerateUUID()) {
      this.message('作成の二重実行を防ぐため、HTTPSかこの端末のlocalhostから接続してください。');
      return;
    }

    const key = this.key(view.room);
    view.saving = true;
    this.onControls(view);
    let refresh = false;
    try {
      await navigator.locks.request(key, {ifAvailable:true}, async lock => {
        if (!this.current(view)) return;
        if (!lock) {
          this.message('別のタブで作成結果を確認中です。所持品を再取得してください。');
          return;
        }
        const stored = this.read(key, null);
        if (stored && stored.client_request_id !== this.pending?.client_request_id) {
          this.pending = stored;
          this.fill(stored);
          this.message('別のタブに未確認の作成があります。作成結果を確認してください。');
          return;
        }
        let payload = this.pending;
        if (!payload) {
          const {value: kind} = $('kind');
          const name = $('name').value.trim();
          const category = $('category').value.trim();
          const amount = Number($('amount').value);
          if (!name || !category || !Number.isInteger(amount) || amount < 1 || amount > 99) {
            this.message('名前と分類、1〜99の数量を入力してください。');
            return;
          }
          payload = {
            kind, name, category, amount, base_description:$('description').value.trim(),
            profile:kind === 'food' ? {taste_profile:{}} : {},
            client_request_id:`desktop-item-create-${randomUUID()}`,
          };
          payload.profile = {...(this.profile || payload.profile)};
          if (kind === 'food') payload.profile.taste_profile = this.tasteProfile();
          if (payload.base_description) delete payload.profile.description;
          if (this.photoFile || this.imagePath) {
            payload.image_path = this.photoFile ? await this.uploadPhoto(view.room, this.photoFile) : this.imagePath;
            if (!this.current(view)) return;
          }
          if (!this.write(key, payload)) {
            this.message('受付IDを端末に保存できません。作成を保留しました。');
            return;
          }
          this.pending = payload;
        }
        this.message('作成結果を確認中…');
        const result = await this.api.createItem(view.room,payload);
        if (!this.current(view)) return;
        if (result.room_id !== view.room || result.client_request_id !== payload.client_request_id
            || result.kind !== payload.kind) throw new Error('item receipt mismatch');
        if (result.status === 'failed') {
          if (!this.write(key, null)) throw new Error('storage');
          this.pending = null;
          this.message('保存に失敗しました。入力を保持しています。');
          return;
        }
        if (!['saved', 'replayed'].includes(result.status) || !result.item?.id) throw new Error('unconfirmed item');
        if (!this.write(key, null)) throw new Error('storage');
        this.pending = null;
        this.form.reset();
        this.fillTaste({});
        this.clearGeneration();
        this.message(`「${result.item.name}」を所持品に保存しました。`);
        refresh = true;
      });
    } catch {
      if (this.current(view)) this.message(this.pending
        ? '作成結果は未確認です。同じ受付IDで確認してください。'
        : '写真を確認できませんでした。入力と写真を保持しています。');
    } finally {
      view.saving = false;
      if (this.current(view)) {
        this.onControls(view);
        if (refresh) this.refresh();
      }
    }
  }
}
