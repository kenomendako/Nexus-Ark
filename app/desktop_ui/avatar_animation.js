import {sha256Hex} from './crypto_compat.js';
import {AvatarWebGLRenderer} from './avatar_webgl.js';

export const INITIAL_FRAMING = {fit:'contain', zoom:100, x:0, y:0};
const POSITION_LIMIT = 50;
const MAX_IMAGE_BYTES = 4 * 1024 * 1024;

export function encodeImage(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

export function frameAnimationImage(image, {fit, zoom, x, y}, canvas) {
  const {naturalWidth:width,naturalHeight:height}=image;
  if (!width || !height) return;
  const base=fit==='cover' ? zoom/Math.min(width,height) : (408/466)*zoom/Math.max(width,height);
  const style = {width:`${width*base}%`,height:`${height*base}%`,left:`${50+x}%`,top:`${50+y}%`};
  Object.assign(image.style,style);
  if (canvas) Object.assign(canvas.style,style);
}

export class AvatarAnimationView {
  constructor({root, api, room, name, epoch, back, blink, gripBlink, editBlink}) {
    Object.assign(this, {root, api, room, name, epoch, blink, gripBlink});
    this.find = id => root.querySelector(`#animation-${id}`);
    this.source = this.find('idle-source');
    this.status = this.find('status');
    this.stage = this.find('stage');
    this.playButton = this.find('play');
    this.saveButton = this.find('save');
    this.draft = {};
    this.urls = {};
    this.framing = {...INITIAL_FRAMING};
    this.find('back').onclick = back;
    this.find('stopwatch-blink').onclick=()=>editBlink('idle');
    this.find('grip-blink').onclick=()=>editBlink('grip');
    blink.setProgressListener(progress => this.renderer?.setBlinkProgress(progress));
    for (const key of ['zoom', 'x', 'y']) {
      this.find(key).oninput = event => {
        this.framing[key] = event.target.valueAsNumber;
        this.applyFraming();
      };
    }
    this.find('cover').onclick = () => this.resetFraming('cover');
    this.find('reset').onclick = () => this.resetFraming('contain');
    for (const slot of ['idle', 'grip']) {
      this.find(`image-${slot}`).addEventListener('load', () => this.applyFraming());
    }
    this.stage.addEventListener('pointerdown', event => this.startDrag(event));
    this.stage.addEventListener('pointermove', event => this.moveDrag(event));
    this.stage.addEventListener('lostpointercapture', () => { this.drag = null; });
    this.find('reload').onclick = () => this.open();
    this.source.onchange = () => this.render();
    this.playButton.onclick = () => this.play();
    this.saveButton.onclick = () => this.save();
    for (const slot of ['idle', 'grip']) {
      this.find(`file-${slot}`).onchange = event => this.select(slot, event.target);
      this.find(`clear-${slot}`).onclick = () => {
        this.setUrl(`local-${slot}`, null);
        this.draft[slot] = null;
        this.render();
      };
    }
  }

  current(context) {
    return this.context === context && context.room === this.room() && context.epoch === this.epoch();
  }

  setUrl(key, blob) {
    if (this.urls[key]) URL.revokeObjectURL(this.urls[key]);
    this.urls[key] = blob ? URL.createObjectURL(blob) : '';
  }

  close() {
    this.context = null;
    this.blinkSource = null;
    this.avatarDigest = null;
    this.saved = null;
    this.draft = {};
    this.saving = false;
    this.drag = null;
    this.framing = {...INITIAL_FRAMING};
    this.stopGrip();
    for (const key of Object.keys(this.urls)) this.setUrl(key, null);
    this.render();
  }

  async currentAvatar(room) {
    try {
      const config = await this.api.avatarExpressions(room);
      const slot=['idle','profile'].find(slot=>config.images[slot]?.version);
      if (config.room_id===room && slot) return await this.api.avatarExpressionImage(room,slot,config.images[slot].version);
    } catch { /* 既存の静止画配信を試す。 */ }
    return this.api.appearanceImage(room, 'avatar').catch(() => null);
  }

  async open() {
    this.close();
    const room = this.room();
    this.find('room').textContent = this.name() || '';
    if (!room) {
      this.status.textContent = '接続してルームを選んでください。';
      return;
    }
    const context = {room, epoch:this.epoch()};
    this.context = context;
    this.status.textContent = '読み込み中…';
    try {
      const saved = await this.api.avatarAnimation(room);
      if (!this.current(context) || saved.room_id !== room) return;
      const blink=await this.api.avatarBlink(room,'stopwatch').catch(()=>null);
      const matched=blink?.assignment_revision===saved.revision;
      const [avatar, idle, grip] = await Promise.all([
        saved.idle_source==='avatar' && matched && blink.source
          ? this.api.avatarExpressionImage(room,blink.source.slot,blink.source.version)
          : this.currentAvatar(room),
        ...['idle', 'grip'].map(slot => saved[slot]
          ? this.api.avatarAnimationImage(room, slot, saved.revision) : null),
      ]);
      const digest=avatar && await sha256Hex(await avatar.arrayBuffer());
      if (!this.current(context)) return;
      this.avatarDigest=digest;
      for (const [key, blob] of Object.entries({avatar, idle, grip})) this.setUrl(key, blob);
      this.saved = saved;
      this.blinkSource = matched && blink.saved ? blink.source : null;
      this.framing = {...INITIAL_FRAMING, ...saved.framing};
      this.source.value = saved.idle_source;
      this.status.textContent = '';
      this.render();
    } catch (error) {
      if (this.current(context)) this.status.textContent = error.apiMessage || '画像設定を読み込めませんでした。';
    }
  }

  select(slot, input) {
    const file = input.files[0];
    input.value = '';
    if (!file || !this.saved || this.saving) return;
    if (file.size > MAX_IMAGE_BYTES || !['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
      this.status.textContent = '4 MiBまでの静止画（PNG・JPEG・WebP）を選んでください。';
      return;
    }
    this.draft[slot] = file;
    this.setUrl(`local-${slot}`, file);
    this.status.textContent = '';
    this.render();
  }

  imageUrl(slot) {
    if (slot in this.draft) return this.urls[`local-${slot}`];
    return this.urls[slot];
  }

  render() {
    const ready = Boolean(this.saved) && !this.saving;
    const custom = this.source.value === 'custom';
    const idle = this.saved && (custom ? this.imageUrl('idle') : this.urls.avatar);
    const matches=this.blinkSource && this.source.value===this.saved?.idle_source &&
      (custom ? !('idle' in this.draft) && this.blinkSource.version===this.saved.idle
        : this.blinkSource.sha256===this.avatarDigest);
    const source=matches ? this.blinkSource : null;
    const gripping=this.stage.classList.contains('gripping');
    const blinkFrame=this.blink.sync(source ? this.context?.room : null,this.epoch(),source?.slot,source?.version,
      Boolean(idle && !gripping && !this.centering));
    const grip = this.saved && this.imageUrl('grip');
    const gripVersion = grip && !('grip' in this.draft) ? this.saved.grip : null;
    const gripFrame = this.gripBlink.syncGrip(this.context?.room,this.epoch(),gripVersion,gripping);
    this.stage.dataset.blinkFrame=(gripping ? this.gripBlink : this.blink).activeFrame?.frame || 'open';
    const editable = ready && this.source.value === this.saved.idle_source && !Object.keys(this.draft).length;
    this.find('stopwatch-blink').disabled=!editable || !idle;
    this.find('grip-blink').disabled=!editable || !gripVersion;
    this.find('idle-controls').hidden = !custom;
    for (const [slot, url] of Object.entries({idle:blinkFrame || idle, grip:gripFrame || grip})) {
      const image = this.find(`image-${slot}`);
      if (url && image.getAttribute('src') !== url) image.src = url;
      if (!url) image.removeAttribute('src');
      image.hidden = !url;
      this.find(`file-${slot}`).disabled = !ready;
      this.find(`clear-${slot}`).disabled = !ready || !this.imageUrl(slot);
      this.find(`label-${slot}`).textContent = this.draft[slot]?.name
        || (this.imageUrl(slot) ? '保存済み画像' : '画像なし');
    }
    const textures = this.blink.textures();
    if (idle && textures.gazeEyes && !gripping && this.blink.motionAllowed()) {
      this.renderer ??= new AvatarWebGLRenderer(this.find('image-idle'));
      this.renderer.sync({mode:'off'},true,{...textures,baseUrl:idle,blinkProgress:this.blink.progress});
    } else {
      this.renderer?.deactivate();
    }
    this.stage.classList.toggle('has-grip', Boolean(grip));
    this.find('placeholder').hidden = Boolean(idle);
    this.source.disabled = !ready;
    this.find('reload').disabled = this.saving;
    this.saveButton.disabled = !ready || (custom && !idle);
    this.playButton.disabled = !ready || !idle || this.gripBlink.loading;
    this.find('framing').disabled = !ready || !idle;
    this.stage.classList.toggle('can-frame', ready && Boolean(idle));
    this.applyFraming();
  }

  resetFraming(fit) {
    this.framing = {...INITIAL_FRAMING, fit};
    this.applyFraming();
  }

  applyFraming() {
    const {zoom} = this.framing;
    for (const key of ['zoom', 'x', 'y']) this.find(key).value = this.framing[key];
    this.find('zoom-value').value = `${zoom}%`;
    frameAnimationImage(this.find('image-idle'),this.framing,this.renderer?.canvas);
    frameAnimationImage(this.find('image-grip'),this.framing);
  }

  startDrag(event) {
    if (this.find('framing').disabled || !event.isPrimary || event.button !== 0) return;
    const {width} = this.stage.getBoundingClientRect();
    if (!width) return;
    this.drag = {
      id:event.pointerId, startX:event.clientX, startY:event.clientY, width,
      x:this.framing.x, y:this.framing.y,
    };
    this.stage.setPointerCapture(event.pointerId);
  }

  moveDrag(event) {
    const drag = this.drag;
    if (!drag || event.pointerId !== drag.id || this.find('framing').disabled) return;
    const limit = value => Math.max(-POSITION_LIMIT, Math.min(POSITION_LIMIT, Math.round(value)));
    this.framing.x = limit(drag.x + 100 * (event.clientX - drag.startX) / drag.width);
    this.framing.y = limit(drag.y + 100 * (event.clientY - drag.startY) / drag.width);
    this.applyFraming();
  }

  stopGrip() {
    clearTimeout(this.centerTimer);
    clearTimeout(this.lightTimer);
    clearTimeout(this.blinkTimer);
    clearTimeout(this.returnTimer);
    this.centering = false;
    this.stage.classList.remove('gripping', 'lighting');
  }

  play() {
    this.stopGrip();
    // 横を見ていたら視線だけ先に戻してから、握り返し絵に切り替える。
    this.centering = Boolean(this.blink.gaze && this.renderer?.isActive());
    this.render();
    if (this.centering) this.centerTimer = setTimeout(() => this.showGrip(), 130);
    else this.showGrip();
  }

  showGrip() {
    this.centering = false;
    this.stage.classList.add('gripping');
    this.render();
    this.lightTimer = setTimeout(() => this.stage.classList.add('lighting'), 70);
    this.blinkTimer = setTimeout(() => this.gripBlink.blinkOnce(), 240);
    this.returnTimer = setTimeout(() => {this.stopGrip();this.render();}, 1250);
  }

  async save() {
    if (this.saveButton.disabled) return;
    const context = this.context;
    const idleSource = this.source.value;
    this.saving = true;
    this.render();
    this.status.textContent = '保存中…';
    try {
      const body = {revision:this.saved.revision, idle_source:idleSource, framing:this.framing};
      for (const [slot, file] of Object.entries(this.draft)) body[slot] = file ? await encodeImage(file) : '';
      if (!this.current(context)) return;
      const saved = await this.api.saveAvatarAnimation(context.room, body);
      if (!this.current(context) || saved.room_id !== context.room) return;
      for (const slot of Object.keys(this.draft)) {
        this.setUrl(slot, this.draft[slot]);
        this.setUrl(`local-${slot}`, null);
      }
      this.draft = {};
      this.saved = saved;
      this.blinkSource=null;
      this.status.textContent = '保存しました。';
      const blink=await this.api.avatarBlink(context.room,'stopwatch').catch(()=>null);
      if (this.current(context) && blink?.assignment_revision===saved.revision && blink.saved) this.blinkSource=blink.source;
    } catch (error) {
      if (this.current(context)) this.status.textContent = error.apiMessage || '保存できませんでした。選んだ画像を保持しています。';
    } finally {
      if (this.current(context)) {
        this.saving = false;
        this.render();
      }
    }
  }
}
