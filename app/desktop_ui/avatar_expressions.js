import {sha256Hex} from './crypto_compat.js';
import {bindImageModel} from './model_extras.js';
import {AvatarLibrary} from './avatar_transfer.js';
import {AvatarBreathing, DEFAULT_BREATHING} from './avatar_breathing.js';
import {AvatarCutoutBrush} from './avatar_cutout_brush.js';
import {INITIAL_FRAMING, encodeImage} from './avatar_animation.js';

export const labels = {idle:'基本（待機）', thinking:'応答待ち（思考中）', profile:'プロフィール画像'};
const recommendedModel = 'gemini-nano-banana-3';
const modelKinds = ['depth', 'cutout'];
const $ = id => document.getElementById(id);
const touchGeometry = ['x', 'y', 'width', 'height'];
const touchLabels = {cheek:'頬', hand:'手'};
const clamp = value => Math.max(-50, Math.min(50, Math.round(value)));

async function imageHash(blob) {
  return sha256Hex(await blob.arrayBuffer());
}

function frame(element, {zoom, x, y}) {
  element.style.scale = String(zoom / 100);
  element.style.translate = `${x}% ${y}%`;
}

const videoFormats = {mp4:'video/mp4',webm:'video/webm',gif:'image/gif'};
const isVideo = asset => asset?.mediaType?.startsWith('video/');

async function checkPlayback(asset) {
  if (!isVideo(asset)) {
    const image = new Image();
    image.src = asset.url;
    await image.decode();
    return;
  }
  const probe = document.createElement('video');
  probe.muted = true;
  probe.preload = 'auto';
  try {
    await new Promise((resolve,reject) => {
      probe.onloadeddata = resolve;
      probe.onerror = reject;
      AbortSignal.timeout(10000).addEventListener('abort', reject, {once:true});
      probe.src = asset.url;
    });
  } finally {
    probe.removeAttribute('src');
    probe.load();
  }
}

function displayMedia(image, video, asset, playing) {
  const movie = isVideo(asset);
  const imageUrl = movie ? null : asset?.url;
  if (imageUrl && image.getAttribute('src')!==imageUrl) image.src=imageUrl;
  if (!imageUrl) image.removeAttribute('src');
  image.hidden=!imageUrl;
  video.hidden=!movie;
  if (movie) {
    if (video.getAttribute('src')!==asset.url) video.src=asset.url;
    if (playing && video.paused) video.play().catch(()=>{});
    if (!playing && !video.paused) video.pause();
  } else if (video.hasAttribute('src')) {
    video.removeAttribute('src');
    video.load();
  }
}

export class AvatarExpressions {
  constructor({api, room, epoch, name, base, syncTouch, back, animation, blink, canPlay, rooms, refreshAppearance}) {
    Object.assign(this, {api, room, epoch, name, base, syncTouch, blink, canPlay, refreshAppearance});
    this.find = id => $(`avatar-settings-${id}`);
    this.library = new AvatarLibrary(this, rooms);
    this.stage = this.find('preview');
    this.image = this.find('image');
    this.video = this.find('video');
    this.runtimeVideo = $('avatar-video-card');
    this.find('media').onchange = () => this.renderEditor();
    this.find('mode').onchange = () => this.renderEditor();
    this.find('mode-save').onclick = () => this.saveMode();
    this.find('video-file').onchange = event => this.chooseVideo(event.target);
    this.find('video-save').onclick = () => this.saveVideo();
    this.find('video-cancel').onclick = () => {
      this.clearVideoDraft();
      this.find('status').textContent = '';
      this.renderEditor();
    };
    this.mask = this.find('mask');
    this.brushMode = 'move';
    for (const mode of ['move', 'restore', 'erase']) {
      this.find(`brush-${mode}`).onclick = () => this.setBrushMode(mode);
    }
    this.find('brush-undo').onclick = () => this.cutout?.brush?.undo();
    this.find('brush-size').oninput = event => {
      this.find('brush-size-value').value = `${event.target.value}%`;
    };
    for (const tool of ['eraser', 'restore']) {
      this.find(`${tool}-strength`).oninput = event => {
        this.find(`${tool}-strength-value`).value = `${event.target.value}%`;
      };
    }
    this.mask.onpointerdown = event => {
      if (this.brushMode === 'move' || this.saving) return;
      event.stopPropagation();
      this.cutout?.brush?.start(event, this.brushMode, this.find('brush-size').valueAsNumber,
        this.find(this.brushMode === 'erase' ? 'eraser-strength' : 'restore-strength').valueAsNumber);
    };
    this.mask.onpointermove = event => this.cutout?.brush?.move(event);
    this.mask.onpointerup = this.mask.onpointercancel = this.mask.onlostpointercapture =
      event => this.cutout?.brush?.finish(event);
    this.art = $('avatar-card');
    this.runtimeBreath = new AvatarBreathing(this.art, {canvasId:'avatar-webgl-card', interactive:true});
    this.previewBreath = new AvatarBreathing(this.image, {canvasId:'avatar-settings-webgl-canvas', interactive:true});
    this.blink?.setProgressListener?.(progress => this.runtimeBreath.setBlinkProgress(progress));
    this.breathRegion = this.find('breath-region');
    for (const mode of ['framing', 'breathing', 'motion']) {
      this.find(`edit-${mode}`).onclick = () => {
        this.previewMode = mode;
        this.renderEditor();
      };
      this.find(`${mode}-undo`).onclick = () => {
        if (!this.undo[mode]) return;
        if (mode === 'motion') {
          this.breathing = {
            ...this.breathing,
            parallax: this.undo.motion.parallax,
            parallax_y: this.undo.motion.parallax_y,
            depth: this.undo.motion.depth,
            depth_y: this.undo.motion.depth_y,
            depth_blur: this.undo.motion.depth_blur,
            depth_edge_extend: this.undo.motion.depth_edge_extend,
          };
        } else if (mode === 'breathing') {
          // 呼吸の取り消しで別タブの視差設定を巻き戻さない。
          for (const key of ['mode', 'x', 'y', 'width', 'height', 'strength'])
            this.breathing[key] = this.undo.breathing[key];
        } else {
          this[mode] = this.undo[mode];
        }
        delete this.undo[mode];
        this.renderFraming();
      };
    }
    this.find('breath-mode').onchange = event => {
      this.undo.breathing = {...this.breathing};
      this.breathing.mode = event.target.value;
      this.renderEditor();
    };
    for (const key of ['x', 'y', 'width', 'height', 'strength']) {
      this.bindPreviewSlider('breath-'+key, 'breathing', key);
    }
    for (const key of ['parallax', 'parallax_y', 'depth', 'depth_y']) {
      this.bindPreviewSlider('breath-'+key, 'breathing', key, 'motion');
    }
    this.bindPreviewSlider('depth-blur', 'breathing', 'depth_blur', 'motion');
    this.find('depth-edge-extend').onchange = event => {
      this.undo.motion = {...this.breathing};
      this.breathing.depth_edge_extend = event.target.checked;
      this.renderBreathingEditor();
    };
    this.breathRegion.onpointerdown = event => {
      if (!event.isPrimary || event.button !== 0 || this.find('breathing').disabled) return;
      const bounds = this.image.getBoundingClientRect();
      if (!bounds.width || !bounds.height) return;
      this.breathDrag = {id:event.pointerId, x:event.clientX, y:event.clientY,
        width:bounds.width, height:bounds.height, initial:{...this.breathing}, edge:event.target.dataset.edge};
      this.breathRegion.setPointerCapture(event.pointerId);
    };
    this.breathRegion.onpointermove = event => {
      const drag = this.breathDrag;
      if (drag?.id !== event.pointerId) return;
      const {initial, edge} = drag;
      const dx = 100 * (event.clientX - drag.x) / drag.width;
      const dy = 100 * (event.clientY - drag.y) / drag.height;
      const percent = (value, min=0) => Math.max(min, Math.min(100, Math.round(value)));
      const next = {...initial};
      if (edge === 'left' || edge === 'right') {
        next.width = percent(initial.width + 2 * (edge === 'right' ? dx : -dx), 10);
      } else if (edge === 'top' || edge === 'bottom') {
        next.height = percent(initial.height + 2 * (edge === 'bottom' ? dy : -dy), 10);
      } else {
        next.x = percent(initial.x + dx);
        next.y = percent(initial.y + dy);
      }
      if (['x', 'y', 'width', 'height'].every(key => next[key] === this.breathing[key])) return;
      this.undo.breathing = initial;
      this.breathing = next;
      this.renderBreathingEditor();
    };
    this.breathRegion.onlostpointercapture = () => { this.breathDrag = null; };
    const layout=new ResizeObserver(()=>this.renderBreathingEditor());
    layout.observe(this.image);layout.observe(this.stage);
    this.figure = this.art.closest('.avatar-figure');
    this.find('back').onclick = back;
    this.find('animation').onclick = animation;
    this.find('reload').onclick = () => this.open();
    this.find('slot').onchange = () => {
      this.clearCutout();
      this.find('status').textContent = '';
      this.renderEditor();
    };
    this.find('file').onchange = event => this.choose(event.target);
    this.find('touch-use').onchange = () => {
      if (this.find('touch-use').checked && !this.transfer?.regions) {
        void this.loadTouchTransfer();
      } else {
        this.renderEditor();
      }
    };
    this.find('touch-part').onchange = () => this.renderTouchTransfer();
    for (const key of touchGeometry) {
      this.find(`touch-${key}`).oninput = event => {
        const part = this.find('touch-part').value;
        const region = this.transfer?.regions?.[part];
        if (region) region[key] = event.target.valueAsNumber;
        this.renderTouchOverlay();
      };
    }
    this.image.addEventListener('load', () => this.renderTouchOverlay());
    this.touchPreviewObserver = new ResizeObserver(() => this.renderTouchOverlay());
    this.touchPreviewObserver.observe(this.stage);
    this.touchPreviewObserver.observe(this.image);
    for (const kind of ['cutout', 'depth'])
      this.find(kind+'-download').onclick = () => this.downloadModel(kind);
    for (const kind of modelKinds)
      bindImageModel(this.find(kind+'-model-preset'), this.find(kind+'-model'));
    this.find('depth-ai-generate').onclick = () => this.changeDepth(false);
    this.find('depth-ai-delete').onclick = () => this.changeDepth(true);
    this.find('cutout-engine').onchange = () => this.renderModelStatus();
    this.find('cutout').onclick = () => this.previewCutout();
    this.find('original').onclick = () => this.compareCutout(true);
    this.find('result').onclick = () => this.compareCutout(false);
    this.find('show-scenery').onchange = () => this.renderEditor();
    this.find('discard-cutout').onclick = () => {
      this.clearCutout();
      this.find('status').textContent = '透過結果を取り消しました。';
      this.renderEditor();
    };
    this.find('save').onclick = () => this.save();
    this.find('reset').onclick = () => {
      this.undo.framing = {...this.framing};
      this.framing = {...INITIAL_FRAMING};
      this.renderFraming();
    };
    for (const key of ['zoom', 'x', 'y']) this.bindPreviewSlider(key, 'framing', key);
    this.stage.onpointerdown = event => {
      const media = this.video.hidden ? this.image : this.video;
      if (this.stage.dataset.editing !== 'framing' || this.find('framing').disabled || media.hidden || !event.isPrimary || event.button !== 0) return;
      const rect = media.getBoundingClientRect();
      const scale = this.framing.zoom / 100;
      this.drag = {id:event.pointerId, x:event.clientX, y:event.clientY, dx:this.framing.x,
        dy:this.framing.y, initial:{...this.framing}, width:rect.width / scale, height:rect.height / scale};
      this.stage.setPointerCapture(event.pointerId);
    };
    this.stage.onpointermove = event => {
      const drag = this.drag;
      if (!drag || event.pointerId !== drag.id || !drag.width || !drag.height) return;
      const x = clamp(drag.dx + 100 * (event.clientX - drag.x) / drag.width);
      const y = clamp(drag.dy + 100 * (event.clientY - drag.y) / drag.height);
      if (x === this.framing.x && y === this.framing.y) return;
      this.undo.framing = drag.initial;
      Object.assign(this.framing, {x, y});
      this.renderFraming();
    };
    this.stage.onlostpointercapture = () => { this.drag = null; };
    this.resetEditor();
  }

  bindPreviewSlider(id, mode, key, undoMode = mode) {
    const input = this.find(id);
    input.oninput = () => {
      if (this[mode][key] === input.valueAsNumber) return;
      this.sliderStart[undoMode] ??= {...this[mode]};
      this.undo[undoMode] = this.sliderStart[undoMode];
      this[mode][key] = input.valueAsNumber;
      this.renderFraming();
    };
    input.onchange = () => { delete this.sliderStart[undoMode]; };
  }

  clearCutout() {
    if (this.cutout) {
      URL.revokeObjectURL(this.cutout.url);
      if (this.cutout.scenery) URL.revokeObjectURL(this.cutout.scenery);
    }
    this.cutout = null;
    this.brushMode = 'move';
    this.mask.hidden = true;
    this.mask.width = 1;
    this.mask.height = 1;
    this.image.classList.remove('avatar-brush-underlay');
    this.processingCutout = false;
    this.find('scenery').removeAttribute('src');
    this.find('scenery').hidden = true;
  }

  resetEditor({keepVideo=false, keepPreviewMode=false}={}) {
    this.clearDepthPreview();
    this.library.close();
    this.find('depth-message').textContent = '';
    this.clearCutout();
    if (this.draft?.url) URL.revokeObjectURL(this.draft.url);
    this.draft = null;
    this.resetTouchTransfer();
    if (!keepVideo) {
      this.clearVideoDraft();
      this.find('mode').value = this.config?.mode || 'static';
    }
    this.framing = {...INITIAL_FRAMING, ...this.config?.framing, fit:'contain'};
    this.breathing = {...DEFAULT_BREATHING, ...this.config?.breathing};
    if (!keepPreviewMode) this.previewMode = 'framing';
    this.undo = {};
    this.sliderStart = {};
    this.find('status').textContent = '';
    this.saving = false;
  }

  ensureRoom() {
    const room = this.room(), epoch = this.epoch();
    if (this.context?.room === room && this.context?.epoch === epoch) return;
    for (const image of this.cache?.values() || []) if (image.url) URL.revokeObjectURL(image.url);
    for (const depth of this.depthCache?.values() || []) if (depth.url) URL.revokeObjectURL(depth.url);
    this.lastStill = null;
    this.runtimeBreath.webgl?.resetSource();
    this.context = {room, epoch};
    this.cache = new Map();
    this.depthCache = new Map();
    this.depthOperation = null;
    for (const kind of modelKinds) this.find(kind+'-model').value = recommendedModel;
    this.renderModelChoices();
    for (const entry of this.videoCache?.values() || []) this.releaseVideo(entry);
    this.videoCache = new Map();
    this.config = null;
    this.flight = null;
    this.requested = false;
    clearTimeout(this.replyTimer);
    this.replyTimer = null;
    this.finishedReply = null;
    this.replyTimerKey = null;
    this.touchPin = null;
    this.editorToken = {};
    this.resetEditor();
  }

  refresh() {
    this.ensureRoom();
    if (!this.context.room) return Promise.resolve();
    if (this.flight) return this.flight;
    const context = this.context;
    this.requested = true;
    const flight = this.api.avatarExpressions(context.room).then(config => {
      if (this.context !== context || config.room_id !== context.room) return;
      this.config = config;
    }).catch(() => {
      if (this.context === context && !this.config) this.find('status').textContent = '画像設定を取得できませんでした。';
    }).finally(() => {
      if (this.flight === flight) this.flight = null;
      if (this.context === context) this.renderRuntime();
    });
    this.flight = flight;
    return flight;
  }

  async open() {
    this.active = true;
    this.ensureRoom();
    this.opening = true;
    this.resetEditor();
    this.find('room').textContent = this.name();
    this.find('status').textContent = this.context.room ? '読み込み中…' : '接続してルームを選んでください。';
    const token = this.editorToken = {};
    this.find('cutout-engine').value = 'local';
    this.loadModelStatus(token);
    this.api.mediaSearchSettings().then(settings => {
      if (this.editorToken === token) this.renderModelChoices(settings);
    }).catch(() => {});
    this.renderEditor();
    await this.refresh();
    if (!this.active || this.editorToken !== token) return;
    this.opening = false;
    if (this.config) {
      this.framing = {...this.config.framing, fit:'contain'};
      this.breathing = {...DEFAULT_BREATHING, ...this.config.breathing};
      this.find('mode').value = this.config.mode || 'static';
      this.find('media').value = this.config.mode || 'static';
      this.find('status').textContent = '';
    }
    this.renderEditor();
  }

  close() {
    this.active = false;
    this.opening = false;
    this.editorToken = {};
    this.resetEditor();
    displayMedia(this.image, this.video, null, false);
    this.renderBreathingEditor();
    this.runtimeVideo.pause();
  }

  asset(slot) {
    const info = this.config?.images[slot];
    if (!info?.version) return;
    const prior = this.cache.get(slot);
    if (prior?.version === info.version) return prior;
    if (prior?.url) URL.revokeObjectURL(prior.url);
    const context = this.context;
    const entry = {version:info.version};
    this.cache.set(slot, entry);
    entry.promise = this.api.avatarExpressionImage(context.room, slot, info.version).then(async blob => {
      entry.hash = await imageHash(blob);
      if (this.context !== context || this.cache.get(slot) !== entry) return;
      const url = URL.createObjectURL(blob);
      try {
        const image = new Image();
        image.src = url;
        await image.decode();
        if (this.context !== context || this.cache.get(slot) !== entry) {
          URL.revokeObjectURL(url);
          return;
        }
        entry.url = url;
        entry.decoded = image; // WebGLへの転送も準備済み画像から行う。
      } catch (error) {
        URL.revokeObjectURL(url);
        throw error;
      }
    }).catch(() => { entry.failed = true; });
    return entry;
  }

  renderModelChoices(settings = {}) {
    const candidates = new Set([recommendedModel, ...(settings.available_image_models?.gemini || []),
      settings.image_generation_model].filter(Boolean));
    for (const kind of modelKinds) {
      const select = this.find(kind+'-model-preset'), input = this.find(kind+'-model');
      input.placeholder = settings.image_generation_model || '画像生成設定のモデルを使用';
      select.replaceChildren(...Array.from(candidates, id => new Option(
        id === recommendedModel ? id + '（Nano Banana 3・推奨）' : id, id)));
      // 非同期で候補が届いても、編集中のモデルIDはそのまま残す。
      select.value = input.value;
    }
  }

  async loadModelStatus(token) {
    this.modelStatus = null;
    this.renderModelStatus();
    try {
      const status = await this.api.avatarModels();
      if (token !== this.editorToken) return;
      this.modelStatus = status;
      this.renderModelStatus();
    } catch {
      // ローカルモデルの状態が取れなくても画像編集とAI生成は利用できる。
    }
  }

  renderModelStatus() {
    const ai = this.find('cutout-engine').value === 'ai';
    this.find('cutout-ai').hidden = !ai;
    for (const kind of ['depth', 'cutout']) {
      const info = this.modelStatus?.models[kind];
      const runtime = this.modelStatus?.onnxruntime;
      const panel = this.find(kind+'-install');
      panel.hidden = (kind === 'cutout' && ai) || !info || (info.installed && runtime);
      if (panel.hidden) continue;
      const button = this.find(kind+'-download');
      button.hidden = info.installed || info.override || !runtime;
      button.disabled = Boolean(this.downloading);
      const label = kind === 'depth' ? '深度推定' : '背景透過';
      button.textContent = label + 'のローカルモデルを取得（無料・約' + Math.round(info.size / 1000000) + ' MB）';
      this.find(kind+'-notice').textContent = !runtime ? '本体PCにONNX Runtimeが必要です。'
        : info.override ? 'モデルの環境変数の指定先を確認してください。'
        : this.downloading === kind ? 'ダウンロード・SHA-256検証中…' : info.license + ' · 提供元 Hugging Face';
    }
  }

  async downloadModel(kind) {
    const info = this.modelStatus?.models[kind];
    if (!info || info.installed || this.downloading) return;
    if (!confirm(this.find(kind+'-download').textContent + '。Hugging Faceから取得し、SHA-256検証後に本体PCの ' +
        info.path + ' に保存します。よろしいですか？')) return;
    const token = this.editorToken;
    this.downloading = kind;
    this.renderModelStatus();
    let failure;
    try {
      const installed = await this.api.downloadAvatarModel(kind);
      if (token !== this.editorToken) return;
      this.modelStatus.models[kind] = installed;
      if (kind === 'depth') {
        this.clearDepthCache();
        this.renderRuntime();
        this.renderBreathingEditor();
      }
      this.find(kind === 'depth' ? 'depth-message' : 'status').textContent = 'ローカルモデルを取得しました。';
    } catch (error) {
      failure = error.apiMessage || '取得できませんでした。接続を確認してください。';
    } finally {
      this.downloading = null;
      if (token === this.editorToken) {
        this.renderModelStatus();
        if (failure) this.find(kind+'-notice').textContent = failure;
      } else if (this.active) this.loadModelStatus(this.editorToken);
    }
  }

  clearDepthPreview() {
    clearTimeout(this.depthTimer);
    const preview = this.depthCache?.get(null);
    if (preview?.url) URL.revokeObjectURL(preview.url);
    this.depthCache?.delete(null);
  }

  clearDepthCache() {
    clearTimeout(this.depthTimer);
    for (const entry of this.depthCache.values()) if (entry.url) URL.revokeObjectURL(entry.url);
    this.depthCache.clear();
  }

  async changeDepth(remove) {
    const slot = this.find('slot').value;
    const version = this.config?.images?.[slot]?.version;
    const context = this.context, token = this.editorToken;
    const model = this.find('depth-model').value.trim() || undefined;
    if (!version || this.draft || this.depthOperation) return;
    if (!confirm(remove ? 'この画像のAI深度マップを削除しますか？'
      : '保存済みの静止画全体をGoogleに送信し、' + (model || this.find('depth-model').placeholder) +
        ' で1回生成します。料金が発生し、以前のAI深度は上書きされます。続けますか？')) return;
    const message = this.find('depth-message');
    this.depthOperation = {slot, remove};
    message.textContent = '';
    this.renderBreathingEditor();
    try {
      const result = await this.api.changeAvatarDepth(context.room, slot, version, remove, model);
      if (this.context !== context) return;
      this.clearDepthCache();
      this.renderRuntime();
      if (this.editorToken === token && this.find('slot').value === slot)
        message.textContent = remove ? 'AI深度を削除しました。' : result.model + ' で生成しました。';
    } catch (error) {
      if (this.editorToken === token && this.find('slot').value === slot)
        message.textContent = error.apiMessage || '処理結果を確認できません。再実行前に画面を再読み込みしてください。';
    } finally {
      if (this.context === context) {
        this.depthOperation = null;
        if (this.active) this.renderBreathingEditor();
      }
    }
  }

  depthAsset(slot, version, settings, preview = false) {
    if (!slot || !version) return null;
    const blur = settings.depth_blur ?? -1, edge_extend = settings.depth_edge_extend ?? true;
    const saved = this.config?.breathing || DEFAULT_BREATHING;
    // 未保存の調整は会話用とは別の1枠に保ち、再描画で相互に無効化しない。
    const custom = preview && (blur !== saved.depth_blur || edge_extend !== saved.depth_edge_extend);
    if (preview && !custom) this.clearDepthPreview();
    const key = custom ? null : slot;
    const prior = this.depthCache.get(key);
    if (prior?.slot === slot && prior.version === version && prior.blur === blur && prior.edge_extend === edge_extend)
      return prior;
    if (prior?.url) URL.revokeObjectURL(prior.url);
    const context = this.context;
    const entry = {slot, version, blur, edge_extend, url:null, status:'loading'};
    this.depthCache.set(key, entry);
    const load = () => this.api.avatarExpressionDepth(context.room, slot, version, {blur, edge_extend}).then(async result => {
      if (this.context !== context || this.depthCache.get(key) !== entry) return;
      if (result) {
        const url = URL.createObjectURL(result.blob);
        const decoded = new Image();
        decoded.src = url;
        try {
          await decoded.decode();
        } catch (error) {
          URL.revokeObjectURL(url);
          throw error;
        }
        if (this.context !== context || this.depthCache.get(key) !== entry) {
          URL.revokeObjectURL(url);
          return;
        }
        Object.assign(entry, {source:result.source, url, decoded, status:'ready'});
      } else {
        entry.status = 'unavailable';
      }
      this.renderRuntime();
      if (this.active) this.renderBreathingEditor();
    }).catch(() => {
      if (this.context === context && this.depthCache.get(key) === entry) {
        entry.status = 'unavailable';
        this.renderRuntime();
        if (this.active) this.renderBreathingEditor();
      }
    });
    if (custom) {
      clearTimeout(this.depthTimer);
      this.depthTimer = setTimeout(load, 120);
    } else load();
    return entry;
  }

  releaseVideo(entry) {
    entry.controller?.abort();
    if (entry.url) URL.revokeObjectURL(entry.url);
  }

  videoAsset(slot) {
    const info = this.config?.videos?.[slot];
    if (!info?.version) return;
    const prior = this.videoCache.get(slot);
    if (prior?.version===info.version) return prior;
    if (prior) this.releaseVideo(prior);
    const context = this.context;
    const entry = {version:info.version, mediaType:info.media_type, controller:new AbortController()};
    this.videoCache.set(slot,entry);
    const obsolete = [...this.videoCache.keys()].find(key=>key!=='idle' && key!==slot);
    if (this.videoCache.size>4) {
      this.releaseVideo(this.videoCache.get(obsolete));
      this.videoCache.delete(obsolete);
    }
    const current = () => this.context===context && this.videoCache.get(slot)===entry;
    entry.promise = this.api.avatarVideo(context.room,slot,info.version,entry.controller.signal).then(async blob=>{
      if (!current()) return;
      const asset = {mediaType:entry.mediaType,url:URL.createObjectURL(blob)};
      try {
        await checkPlayback(asset);
        if (current()) {entry.url=asset.url;return;}
      } finally {
        if (!entry.url) URL.revokeObjectURL(asset.url);
      }
    }).catch(()=>{entry.failed=true;});
    return entry;
  }

  clearVideoDraft() {
    if (this.videoDraft) URL.revokeObjectURL(this.videoDraft.url);
    this.videoDraft = null;
  }

  async chooseVideo(input) {
    const file=input.files[0];
    input.value='';
    if (!file) return;
    const format=file.name.split('.').at(-1).toLowerCase();
    if (!Object.hasOwn(videoFormats,format) || !file.size || file.size>32*1024*1024) {
      this.find('status').textContent='32 MiBまでのMP4・WebM・アニメーションGIFを選んでください。';
      return;
    }
    this.clearVideoDraft();
    const slot=this.find('slot').value;
    const draft=this.videoDraft={file,slot,format,version:this.config.videos[slot]?.version,
      mediaType:videoFormats[format],url:URL.createObjectURL(file)};
    this.find('status').textContent='動画を確認中…';
    this.renderEditor();
    try {
      await checkPlayback(draft);
      if (this.videoDraft!==draft) return;
      draft.ready=true;
      this.find('status').textContent='プレビューを確認して動画を保存できます。';
    } catch {
      if (this.videoDraft!==draft) return;
      draft.failed=true;
      this.find('status').textContent='このブラウザで動画を再生できません。形式やコーデックを確認してください。';
    }
    this.renderEditor();
  }

  async saveVideo() {
    if (this.find('video-save').disabled) return;
    await this.saveMedia(() => this.api.saveAvatarVideo(this.context.room,this.videoDraft),
      this.config.mode==='video' ? '動画を保存しました。' : '動画を保存しました。会話で再生するには表示モードを「動画を優先」にしてください。',
      () => this.clearVideoDraft());
  }

  async saveMode() {
    if (this.find('mode-save').disabled) return;
    const mode=this.find('mode').value, revision=this.config.mode_revision;
    await this.saveMedia(() => this.api.saveAvatarMode(this.context.room,{mode,revision}), '表示モードを保存しました。');
  }

  async saveMedia(request, message, done) {
    const context=this.context, token=this.editorToken;
    this.saving=true;
    this.find('status').textContent='保存中…';
    this.renderEditor();
    try {
      const config=await request();
      if (this.context!==context || config.room_id!==context.room) return;
      this.config=config;
      this.renderRuntime();
      if (this.editorToken!==token) return;
      done?.();
      this.find('status').textContent=message;
    } catch (error) {
      if (this.editorToken===token) this.find('status').textContent=error.apiMessage || '保存できませんでした。選択内容は残っています。';
    } finally {
      if (this.editorToken===token) {
        this.saving=false;
        this.renderEditor();
      }
    }
  }

  touchImageKey(slot, asset) {
    const info = this.config?.images[slot];
    return info?.original_sha256 || asset?.hash || (info?.source === 'registered' ? info.version : null);
  }

  async prepareTouchImage(slot) {
    const entry = this.asset(slot);
    if (!entry) return null;
    await entry.promise;
    if (!entry.url || this.cache.get(slot) !== entry) return null;
    return this.touchImageKey(slot, entry);
  }

  pinTouch(slot) {
    this.touchPin = slot ? {slot, version:this.config.images[slot].version} : null;
    this.renderRuntime();
  }

  renderRuntime(state = this.state) {
    if (state) this.state = state;
    this.ensureRoom();
    if (!this.context.room) {
      this.figure.closest('.avatar-art').removeAttribute('data-framed');
      this.blink?.sync(null, this.epoch(), null, null, false);
      frame(this.figure, INITIAL_FRAMING);
      displayMedia(this.art,this.runtimeVideo,null,false);
      this.runtimeBreath.sync(null,false,{baseUrl:null,halfUrl:null,closedUrl:null,depthUrl:null,blinkProgress:0});
      this.figure.closest('.avatar-art').removeAttribute('data-webgl-active');
      this.figure.closest('.avatar-art').removeAttribute('data-video');
      this.syncTouch(null);
      return;
    }
    if (!this.requested && state) this.refresh();
    const reply = this.config && !state?.thinking && state?.reply?.id !== this.finishedReply ? state?.reply : null;
    if (this.touchPin && (this.config?.mode === 'video' ||
        this.config?.images[this.touchPin.slot]?.version !== this.touchPin.version)) this.touchPin = null;
    // 展示の一時表情は、応答履歴・タッチの固定・保存設定に書き込まない。
    const exhibition = this.exhibition?.room === this.context.room ? this.exhibition.slot : null;
    const slot = exhibition || this.touchPin?.slot || (state?.thinking ? 'thinking' : reply?.expression || 'idle');
    const videoMode = this.config?.mode==='video';
    const movie = videoMode ? this.videoAsset(slot) : null;
    const idleMovie = videoMode ? this.videoAsset('idle') : null;
    const show = this.asset(slot);
    const idle = this.asset('idle');
    const profile = this.asset('profile');
    const base = this.base();
    const activeVideo = [movie,idleMovie].find(item=>item?.url);
    // 思考中は先読みする。他の表情は必要になってから読み、待つ間は同じルームの直前の絵を保つ。
    if (!videoMode && this.canPlay() && idle?.url && slot==='idle') this.asset('thinking');
    for (const entry of new Set([movie, idleMovie, show, idle, profile])) {
      if (entry && !entry.watched) {
        entry.watched = true;
        entry.promise.then(() => this.renderRuntime());
      }
    }
    const breathing=this.config?.breathing || DEFAULT_BREATHING;
    // 準備中は直前の同一ルームの描画・瞬き・タッチ対象を一緒に保つ。
    // 完了時には最新の state から再選択し、古い要求で表情を巻き戻さない。
    const keepStill = !videoMode && !this.touchPin && this.lastStill;
    const playing = this.canPlay();
    if (keepStill && show && !show.url && !show.failed) {
      if (!playing) this.runtimeBreath.sync(breathing, false);
      return;
    }
    const selected = activeVideo ||
      (videoMode ? [profile,idle,show] : [show,idle,profile]).find(item=>item?.url);
    const selectedSlot = !selected ? null :
      selected === show ? slot : selected === idle ? 'idle' : selected === profile ? 'profile' : null;
    const depthEntry = (!videoMode && selectedSlot && selected?.version) ? this.depthAsset(selectedSlot, selected.version, breathing) : null;
    if (playing && keepStill && selected !== this.lastStill && depthEntry?.status === 'loading' &&
        this.runtimeBreath.webgl?.available && !matchMedia('(prefers-reduced-motion: reduce)').matches &&
        ((breathing.depth ?? 55) > 0 || (breathing.depth_y ?? 15) > 0)) return;
    const requested = movie || (idleMovie?.failed ? show : idleMovie) || show;
    if (reply && (!requested || requested.url || requested.failed) && this.replyTimerKey !== reply.id) {
      clearTimeout(this.replyTimer);
      this.replyTimerKey = reply.id;
      this.replyTimer = setTimeout(() => {
        this.finishedReply = reply.id;
        this.renderRuntime();
      }, !videoMode && show && slot !== 'idle' ? 4200 : 900);
    }
    this.lastStill = videoMode ? null : selected || base;
    const blinkEnabled = !videoMode && !this.touchPin && Boolean(selected?.url && selectedSlot);
    const blinkUrl = this.blink?.sync(this.context.room,this.epoch(),selectedSlot,
      blinkEnabled ? selected.version : null, blinkEnabled);
    const blinkTextures = blinkEnabled ? this.blink?.textures() : null;
    this.art.toggleAttribute('data-blinking',Boolean(blinkUrl));
    if (blinkUrl) this.art.dataset.blinkFrame = this.blink.activeFrame.frame;
    else delete this.art.dataset.blinkFrame;
    const baseMedia = selected || base;
    const useWebGL = Boolean(this.runtimeBreath.webgl?.available) && !videoMode && Boolean(baseMedia?.url)
      && (blinkTextures?.gazeEyes || breathing.mode !== 'off' || (breathing.parallax ?? 45) > 0 || (breathing.parallax_y ?? 25) > 0 || (breathing.depth ?? 55) > 0 || (breathing.depth_y ?? 15) > 0);
    displayMedia(this.art,this.runtimeVideo,(!useWebGL && blinkUrl) ? {url:blinkUrl} : baseMedia,playing);
    const expression = (activeVideo ? activeVideo===movie : selected===show && show?.url) ? slot : 'idle';
    this.art.dataset.expression = this.runtimeVideo.dataset.expression = expression;
    const art=this.figure.closest('.avatar-art');
    art.toggleAttribute('data-video',Boolean(activeVideo));
    art.dataset.breathing=breathing.mode;
    this.runtimeBreath.sync(breathing,playing && !videoMode && !this.art.hidden,{
      baseUrl: !videoMode ? (baseMedia?.url || null) : null,
      decodedBase: !videoMode ? baseMedia?.decoded : null,
      halfUrl: blinkTextures?.halfUrl || null,
      closedUrl: blinkTextures?.closedUrl || null,
      gazeEyes: blinkTextures?.gazeEyes,
      gazeSettings: blinkTextures?.gazeSettings,
      gaze: blinkTextures?.gaze,
      halfAt: blinkTextures?.halfAt,
      depthUrl: depthEntry?.url || null,
      decodedDepth: depthEntry?.decoded,
      blinkProgress: blinkEnabled ? (this.blink?.progress || 0) : 0,
      expression,
    });
    art.toggleAttribute('data-webgl-active', this.runtimeBreath.isWebGLActive());
    const legacyStatus = $('appearance-image-status');
    if (legacyStatus) legacyStatus.hidden = Boolean(baseMedia?.url);
    const defaultKey = this.touchImageKey('idle',idle) || base?.sha256 || profile?.hash ||
      (activeVideo && (idleMovie?.version || activeVideo.version)) || null;
    const touchSlot = videoMode ? null : selectedSlot;
    const imageKey = touchSlot ? this.touchImageKey(touchSlot, selected) : defaultKey;
    this.syncTouch(imageKey, {
      slot:touchSlot, fallback:defaultKey,
      images:touchSlot ? this.config.images : null,
      pinned:Boolean(this.touchPin),
    });
    const framing = this.config?.framing || INITIAL_FRAMING;
    this.figure.closest('.avatar-art').toggleAttribute('data-framed', Boolean(framing.x || framing.y || framing.zoom !== 100));
    frame(this.figure, framing);
  }

  resetTouchTransfer() {
    this.transfer = null;
    this.touchTransferLoading = false;
    this.destinationTouch = null;
    this.find('touch-use').checked = false;
    this.find('touch-status').textContent = '';
  }

  async loadTouchTransfer() {
    const context = this.context;
    const draft = this.draft;
    if (draft?.slot !== 'idle') return;
    const transfer = this.transfer = {};
    const use = this.find('touch-use');
    const status = this.find('touch-status');
    const current = () => this.transfer === transfer && this.context === context && this.draft === draft;
    this.touchTransferLoading = true;
    status.textContent = '保存済みのタッチ範囲を確認中…';
    this.renderEditor();
    try {
      const target = await imageHash(draft.file);
      if (!current()) return;
      if (target) {
        const existing = await this.api.avatarTouchSettings(context.room, target);
        if (!current()) return;
        if (existing.room_id !== context.room || existing.image_sha256 !== target) throw new Error('touch context mismatch');
        if (existing.settings) {
          this.destinationTouch = existing.settings;
          use.checked = false;
          status.textContent = '選んだ画像に保存済みの範囲を使います。';
          return;
        }
      }
      const idle = this.config?.images.idle;
      const slot = idle?.version ? 'idle' : 'profile';
      const asset = this.asset(slot);
      let key = idle?.original_sha256 || (idle?.source === 'registered' ? idle.version : null);
      if (!key) {
        await asset?.promise;
        key = asset?.hash || this.base()?.sha256;
      }
      if (!current()) return;
      if (!key) {
        use.checked = false;
        status.textContent = '引き継げる前回の範囲がありません。';
        return;
      }
      const snapshot = await this.api.avatarTouchSettings(context.room, key);
      if (!current()) return;
      if (snapshot.room_id !== context.room || snapshot.image_sha256 !== key) throw new Error('touch context mismatch');
      if (!Object.keys(snapshot.settings?.regions || {}).length) {
        status.textContent = '前の画像に保存済みの範囲がありません。';
        this.find('touch-use').checked = false;
        return;
      }
      transfer.source_image = key;
      transfer.source_revision = snapshot.revision;
      transfer.regions = structuredClone(snapshot.settings.regions);
      status.textContent = 'プレビューで確認し、必要に応じて位置と大きさを調整してください。';
    } catch (error) {
      if (!current()) return;
      this.find('touch-use').checked = false;
      status.textContent = error.apiMessage || '前の画像のタッチ範囲を取得できませんでした。';
    } finally {
      if (current()) {
        this.touchTransferLoading = false;
        this.renderEditor();
      }
    }
  }

  renderTouchTransfer() {
    const active = this.draft?.slot === 'idle' && this.find('touch-use').checked;
    const regions = active ? this.transfer?.regions : null;
    const fields = this.find('touch-fields');
    fields.hidden = !regions;
    if (regions) {
      const select = this.find('touch-part');
      const selected = select.value;
      const entries = Object.entries(regions);
      if (select.options.length !== entries.length || entries.some(([key], index) => select.options[index]?.value !== key)) {
        select.replaceChildren(...entries.map(([key, region]) => new Option(region.name || touchLabels[key], key)));
        if (regions[selected]) select.value = selected;
      }
      const region = regions[select.value];
      for (const key of touchGeometry) this.find(`touch-${key}`).value = region[key];
    }
    this.renderTouchOverlay();
  }

  renderBreathingEditor() {
    if(!this.breathing) return;
    const settings=this.breathing;
    const staticEditor = this.active && this.find('media').value === 'static';
    const canEditBreathing = staticEditor && !this.cutout;
    const mode = canEditBreathing ? this.previewMode : 'framing';
    this.stage.dataset.editing = mode;
    this.find('edit-breathing').disabled = !canEditBreathing || this.find('framing').disabled;
    this.find('edit-motion').disabled = !canEditBreathing || this.find('framing').disabled;
    for (const name of ['framing', 'breathing', 'motion']) {
      this.find(`edit-${name}`).setAttribute('aria-pressed', String(mode === name));
      this.find(`${name}-undo`).disabled = !this.undo[name];
      this.find(name).hidden = mode !== name;
    }
    this.find('breathing').disabled = this.find('framing').disabled;
    this.find('motion').disabled = this.find('framing').disabled;
    this.find('breath-mode').value = settings.mode;
    this.find('breath-values').hidden = settings.mode !== 'region';
    for (const key of ['x', 'y', 'width', 'height', 'strength', 'parallax', 'parallax_y', 'depth', 'depth_y']) {
      const value = settings[key] ?? DEFAULT_BREATHING[key];
      this.find('breath-'+key).value = value;
      if (key === 'parallax' || key === 'parallax_y' || key === 'depth' || key === 'depth_y') {
        this.find(`breath-${key}-value`).value = `${value}%`;
      }
    }
    const slot = this.find('slot').value;
    const version = this.config?.images?.[slot]?.version;
    const blur = settings.depth_blur;
    this.find('depth-edge-extend').checked = settings.depth_edge_extend;
    this.find('depth-blur').value = blur;
    this.find('depth-blur-value').value = blur === -1 ? '自動' : blur === 0 ? '0 px（なし）' : blur + ' px';
    const depthEntry = (mode === 'motion' && !this.draft && slot && version)
      ? this.depthAsset(slot, version, settings, true) : null;
    const depthStatus = this.find('depth-status');
    const ai = depthEntry?.source === 'ai';
    this.find('depth-ai-generate').disabled = !depthEntry || Boolean(this.depthOperation) || depthEntry.status === 'loading';
    this.find('depth-ai-delete').hidden = !ai;
    this.find('depth-ai-delete').disabled = Boolean(this.depthOperation);
    depthStatus.textContent = this.depthOperation
      ? (this.depthOperation.remove ? 'AI深度を削除中…' : 'AIで深度マップを生成中…')
      : !depthEntry ? '静止画を登録・保存すると2.5D深度マップを利用できます。'
      : depthEntry.status === 'ready' ? '2.5D深度マップ：適用中（' + (ai ? 'AI生成' : 'ローカルONNX') + '）'
      : depthEntry.status === 'loading' ? '深度マップを読み込み中…' : '2.5D深度マップ：未生成（通常の2D視差）';
    const enabled = canEditBreathing && !this.image.hidden;
    const show = enabled && mode === 'breathing' && settings.mode === 'region' && !this.find('breathing').disabled;
    this.breathRegion.hidden=!show;
    if(show) {
      const stage=this.stage.getBoundingClientRect(), image=this.image.getBoundingClientRect();
      Object.assign(this.breathRegion.style,{
        left:image.left-stage.left+image.width*settings.x/100+'px',
        top:image.top-stage.top+image.height*settings.y/100+'px',
        width:image.width*settings.width/100+'px',
        height:image.height*settings.height/100+'px',
      });
    }
    this.previewBreath.webgl.interactive = mode === 'motion';
    const baseUrl = enabled ? this.image.getAttribute('src') : null;
    // 同じ絵の再計算中は直前のテクスチャを維持し、2Dへの瞬間的な切替を防ぐ。
    const keepDepth = depthEntry?.status === 'loading' && this.previewBreath.extras.baseUrl === baseUrl;
    this.previewBreath.sync(settings, enabled, keepDepth ? {baseUrl} : {baseUrl, depthUrl:depthEntry?.url || null});
  }

  renderTouchOverlay() {
    const overlay = this.find('touch-overlay');
    const active = this.draft?.slot === 'idle' && this.find('touch-use').checked;
    const regions = active ? this.transfer?.regions : this.destinationTouch?.regions;
    const rect = this.image.getBoundingClientRect();
    const hidden = !regions || this.image.hidden || !rect.width || !rect.height;
    overlay.toggleAttribute('hidden', hidden);
    if (hidden) return;
    const stage = this.stage.getBoundingClientRect();
    Object.assign(overlay.style, {left:`${rect.left-stage.left}px`, top:`${rect.top-stage.top}px`,
      width:`${rect.width}px`, height:`${rect.height}px`});
    const selected = this.find('touch-part').value;
    overlay.replaceChildren(...Object.entries(regions).map(([key, region]) => {
      const ellipse = document.createElementNS('http://www.w3.org/2000/svg', 'ellipse');
      for (const [field, value] of Object.entries({cx:region.x, cy:region.y,
        rx:region.width/2, ry:region.height/2})) ellipse.setAttribute(field, value);
      ellipse.toggleAttribute('data-selected', key === selected);
      return ellipse;
    }));
  }

  renderFraming() {
    for (const key of ['zoom', 'x', 'y']) this.find(key).value = this.framing[key];
    this.find('zoom-value').value = `${this.framing.zoom}%`;
    frame(this.image, this.framing);
    frame(this.video, this.framing);
    frame(this.mask, this.framing);
    this.previewBreath.webgl?.syncSize();
    this.renderTouchOverlay();
    this.renderBreathingEditor();
  }

  renderEditor() {
    const select = this.find('slot');
    const selected = select.value;
    const entries = Object.entries(this.config?.images || {});
    if (select.options.length !== entries.length || entries.some(([name], index) => select.options[index]?.value !== name)) {
      select.replaceChildren(...entries.map(([name]) => new Option(labels[name] || name, name)));
      select.value = this.config?.images[selected] ? selected : 'idle';
    }
    const slot = select.value;
    const ready = Boolean(this.config) && !this.opening && !this.saving && !this.processingCutout;
    const videoEditor=this.find('media').value==='video';
    const videoDraft=this.videoDraft;
    select.disabled = !ready || Boolean(this.draft || videoDraft);
    this.library.sync(slot, ready && !this.draft && !videoDraft && !this.cutout);
    this.find('media').disabled = !ready || Boolean(this.draft || this.cutout || videoDraft);
    this.find('mode').disabled=!ready;
    this.find('mode-save').disabled=!ready || this.find('mode').value===this.config?.mode;
    this.find('still-controls').hidden=videoEditor;
    this.find('video-controls').hidden=!videoEditor;
    this.find('video-file').disabled=!ready || !slot || slot==='profile';
    this.find('video-save').disabled=!ready || !videoDraft?.ready;
    this.find('video-cancel').hidden=!videoDraft;
    this.find('video-cancel').disabled=!ready;
    this.find('file').disabled = !ready || !slot || slot === 'profile';
    this.find('framing').disabled = !ready;
    const transfer = this.find('touch-transfer');
    transfer.hidden = videoEditor || this.draft?.slot !== 'idle';
    transfer.disabled = !ready;
    this.find('touch-use').disabled = this.touchTransferLoading || Boolean(this.destinationTouch);
    this.find('save').disabled = !ready || Boolean(this.cutout?.brush?.active) || this.touchTransferLoading ||
      (!transfer.hidden && this.find('touch-use').checked && !this.transfer?.regions);
    this.find('reload').disabled = this.opening || this.saving || this.processingCutout;
    for (const id of ['cutout-engine', 'cutout-model-preset', 'cutout-model'])
      this.find(id).disabled = !ready;
    this.find('cutout').disabled = videoEditor || !ready || !slot || slot === 'profile' ||
      !(this.draft || this.config?.images[slot]?.version);
    this.find('compare').hidden = !this.cutout;
    this.find('brush-tools').hidden = !this.cutout || Boolean(this.cutout.showOriginal);
    this.find('eraser-strength-row').hidden = this.brushMode !== 'erase';
    this.find('restore-strength-row').hidden = this.brushMode !== 'restore';
    for (const tool of ['eraser', 'restore']) {
      this.find(`${tool}-strength`).disabled = !ready || Boolean(this.cutout?.brush?.active);
    }
    const editing = Boolean(this.cutout?.brush && !this.cutout?.showOriginal);
    this.mask.hidden = !editing;
    this.mask.classList.toggle('painting', editing && this.brushMode !== 'move');
    this.image.classList.toggle('avatar-brush-underlay', editing);
    for (const mode of ['move', 'restore', 'erase']) {
      const button = this.find(`brush-${mode}`);
      button.disabled = !ready || Boolean(this.cutout?.brush?.active);
      button.setAttribute('aria-pressed', String(this.brushMode === mode));
    }
    this.find('brush-undo').disabled = !ready || Boolean(this.cutout?.brush?.active) ||
      !this.cutout?.brush?.strokes.length;
    this.find('discard-cutout').hidden = !this.cutout;
    this.find('discard-cutout').disabled = !ready || Boolean(this.cutout?.brush?.active);
    this.find('save').textContent = this.cutout ? '透過結果を保存する' : videoEditor ? '構図を保存' : '保存する';
    this.find('original').setAttribute('aria-pressed', String(Boolean(this.cutout?.showOriginal)));
    this.find('result').setAttribute('aria-pressed', String(Boolean(this.cutout && !this.cutout.showOriginal)));
    const scenery = this.find('scenery');
    scenery.hidden = !this.cutout?.scenery || !this.find('show-scenery').checked;
    if (!scenery.hidden && scenery.getAttribute('src') !== this.cutout.scenery) scenery.src = this.cutout.scenery;
    const requested = this.asset(slot);
    const fallback = this.asset('idle');
    const profile = this.asset('profile');
    const movie = videoEditor ? this.videoAsset(slot) : null;
    const idleMovie = videoEditor && slot!=='profile' ? this.videoAsset('idle') : null;
    const original = (this.draft && {url:this.draft.url}) || [requested,fallback,profile].find(entry=>entry?.url);
    const preview = videoEditor
      ? (videoDraft?.ready ? videoDraft : null) || [movie,idleMovie].find(entry=>entry?.url) || original
      : this.cutout && !this.cutout.showOriginal ? {url:this.cutout.url} : original;
    displayMedia(this.image,this.video,preview,this.active&&!document.hidden);
    this.renderBreathingEditor();
    this.find('placeholder').hidden = Boolean(preview?.url);
    const source = this.config?.images[slot]?.source;
    this.find('source').textContent = videoEditor
      ? videoDraft?.file.name || (movie?.failed ? '登録動画を再生できません。' : this.config?.videos?.[slot]?.version ?
        '登録済みの動画' : idleMovie?.url ? '未登録 · 待機動画を表示中' : '動画は未登録')
      : this.draft?.file.name || (requested?.failed ? '画像を取得できませんでした。' :
        source==='registered' ? '登録済み' : source==='legacy' ? '旧本体の登録画像' : '未登録');
    for (const entry of new Set([movie, idleMovie, requested, fallback, profile])) {
      if (entry && !entry.editorWatch) {
        entry.editorWatch = true;
        entry.promise.then(() => { if (this.active) this.renderEditor(); });
      }
    }
    this.renderFraming();
    this.renderTouchTransfer();
  }

  choose(input) {
    const file = input.files[0];
    input.value = '';
    if (!file) return;
    if (file.size > 4 * 1024 * 1024 || !['image/png','image/jpeg','image/webp'].includes(file.type)) {
      this.find('status').textContent = '4 MiBまでの静止画（PNG・JPEG・WebP）を選んでください。';
      return;
    }
    this.clearCutout();
    if (this.draft) URL.revokeObjectURL(this.draft.url);
    this.draft = {file, url:URL.createObjectURL(file), slot:this.find('slot').value};
    this.resetTouchTransfer();
    if (this.draft.slot === 'idle') {
      this.find('touch-use').checked = true;
      void this.loadTouchTransfer();
    } else {
      this.renderEditor();
    }
  }

  async setBrushMode(mode) {
    const cutout = this.cutout;
    if (!cutout || cutout.showOriginal) return;
    if (mode !== 'move' && !cutout.brush) {
      const asset = this.asset(cutout.slot);
      try {
        if (!this.draft && asset) await asset.promise;
        if (this.cutout !== cutout) return;
        if (!cutout.brush) {
          const original = new Image(), result = new Image();
          original.src = this.draft?.url || asset?.url || '';
          result.src = cutout.url;
          await Promise.all([original.decode(), result.decode()]);
          if (this.cutout !== cutout) return;
          if (!cutout.brush) cutout.brush = new AvatarCutoutBrush(this.mask, original, result, () => {
            this.find('status').textContent = '修正した透過結果を保存できます。';
            this.renderEditor();
          });
        }
      } catch {
        if (this.cutout === cutout) this.find('status').textContent = '元画像を開けないためブラシを使えません。';
        return;
      }
    }
    if (this.cutout !== cutout) return;
    this.brushMode = mode;
    this.renderEditor();
  }

  compareCutout(showOriginal) {
    if (!this.cutout) return;
    this.cutout.showOriginal = showOriginal;
    this.renderEditor();
  }

  async previewCutout() {
    if (this.find('cutout').disabled) return;
    const context = this.context, token = this.editorToken;
    const slot = this.find('slot').value;
    const file = this.draft?.file;
    const version = file ? null : this.config.images[slot]?.version;
    const engine = this.find('cutout-engine').value;
    const field = this.find('cutout-model');
    const model = field.value.trim() || undefined;
    if (engine === 'ai' && !confirm('選択した静止画全体をGoogleに送信し、' + (model || field.placeholder) +
        ' で透過マスクを1回生成します。料金が発生します。続けますか？')) return;
    this.processingCutout = true;
    this.find('status').textContent = engine === 'ai' ? 'AIで透過マスクを生成しています…' : 'このPCで背景を透過しています…';
    this.renderEditor();
    try {
      const blob = await this.api.previewAvatarCutout(context.room, slot, version, file, engine, model);
      if (this.editorToken !== token || this.context !== context) return;
      this.clearCutout();
      const cutout = this.cutout = {blob, url:URL.createObjectURL(blob), slot, version};
      this.find('status').textContent = '元画像と透過結果を比較できます。';
      this.api.appearanceImage(context.room, 'scenery').then(scenery => {
        if (this.cutout !== cutout || this.editorToken !== token) return;
        cutout.scenery = URL.createObjectURL(scenery);
        this.renderEditor();
      }).catch(() => {});
    } catch (error) {
      if (this.editorToken === token) this.find('status').textContent = error.apiMessage || '背景を透過できませんでした。';
    } finally {
      if (this.editorToken === token) {
        this.processingCutout = false;
        this.renderEditor();
      }
    }
  }

  async save() {
    if (this.find('save').disabled) return;
    const context = this.context, token = this.editorToken;
    const body = {revision:this.config.revision, framing:this.framing, breathing:this.breathing};
    if (this.draft?.slot === 'idle' && this.find('touch-use').checked && this.transfer?.regions) {
      body.touch_transfer = this.transfer;
    }
    this.saving = true;
    this.find('status').textContent = '保存中…';
    this.renderEditor();
    try {
      if (this.cutout) {
        body.slot = this.cutout.slot;
        const brush = this.cutout.brush;
        const png = brush?.strokes.length ? await brush.png() : this.cutout.blob;
        if (png.size > 4 * 1024 * 1024) {
          this.find('status').textContent = '修正したPNGが4 MiBを超えています。小さい画像で試してください。';
          return;
        }
        body.image = await encodeImage(png);
        if (this.cutout.version) body.original_version = this.cutout.version;
        else body.original_image = await encodeImage(this.draft.file);
      } else if (this.draft) {
        body.slot = this.draft.slot;
        body.image = await encodeImage(this.draft.file);
      }
      if (this.context !== context || this.editorToken !== token) return;
      const config = await this.api.saveAvatarExpressions(context.room, body);
      if (this.context !== context || config.room_id !== context.room) return;
      this.config = config;
      this.renderRuntime();
      if (this.editorToken !== token) return;
      this.resetEditor({keepVideo:true, keepPreviewMode:true});
      this.find('status').textContent = '保存しました。';
    } catch (error) {
      if (this.editorToken === token) this.find('status').textContent = error.apiMessage || '保存できませんでした。';
    } finally {
      if (this.editorToken === token) {
        this.saving = false;
        this.renderEditor();
      }
    }
  }
}
