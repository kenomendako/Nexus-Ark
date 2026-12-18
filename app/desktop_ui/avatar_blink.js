import {encodeImage, frameAnimationImage, INITIAL_FRAMING} from './avatar_animation.js';
import {labels} from './avatar_expressions.js';
import {AvatarWebGLRenderer, defaultGazeSettings} from './avatar_webgl.js';

const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const CLOSE_MS = 85;
const HOLD_MS = 60;
const OPEN_MS = 120;
const TOTAL_BLINK_MS = CLOSE_MS + HOLD_MS + OPEN_MS;

function blinkProgressAt(elapsed) {
  if (elapsed <= 0) return 0;
  if (elapsed < CLOSE_MS) {
    const t = elapsed / CLOSE_MS;
    return 0.5 - 0.5 * Math.cos(Math.PI * t);
  }
  if (elapsed < CLOSE_MS + HOLD_MS) return 1;
  const t = (elapsed - CLOSE_MS - HOLD_MS) / OPEN_MS;
  if (t >= 1) return 0;
  return (1 - t) * (1 - t);
}

function playBlink(closed, half, show, done, slow = false) {
  const frames = half
    ? [['half', half, 42], ['closed', closed, 72], ['half', half, 78]]
    : [['closed', closed, 150]];
  let timer;
  function step(index) {
    if (index === frames.length) {
      done();
      return;
    }
    const [frame, url, duration] = frames[index];
    show(frame, url);
    timer = setTimeout(() => step(index+1), slow ? duration * 2 : duration);
  }
  step(0);
  return () => clearTimeout(timer);
}

function playSmoothBlink(half, onStep, done, speed, depth) {
  let raf = 0;
  const start = performance.now();
  function step(now) {
    const elapsed = Math.max(0, now - start) * speed;
    if (elapsed >= TOTAL_BLINK_MS) {
      onStep(0, null);
      done();
      return;
    }
    const progress = blinkProgressAt(elapsed) * depth;
    let frame = null;
    if (half) {
      if (progress >= 0.85) frame = 'closed';
      else if (progress >= 0.2) frame = 'half';
    } else if (progress >= 0.5) {
      frame = 'closed';
    }
    onStep(progress, frame);
    raf = requestAnimationFrame(step);
  }
  raf = requestAnimationFrame(step);
  return () => cancelAnimationFrame(raf);
}

async function decodedUrl(blob) {
  const url = URL.createObjectURL(blob);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    return url;
  } catch (error) {
    URL.revokeObjectURL(url);
    throw error;
  }
}

export class BlinkMotion {
  constructor(api, changed, canAnimate, target="desktop") {
    Object.assign(this, {api, changed, canAnimate, target, progress: 0, progressListener: null, isDoubleBlink: false});
  }

  setProgressListener(listener) {
    this.progressListener = listener;
  }

  textures() {
    return {halfUrl: this.halfUrl || null, closedUrl: this.url || null,
      gazeEyes:this.gazeEyes, gaze:this.gaze, gazeSettings:this.gazeSettings, halfAt:this.halfAt};
  }

  setProgress(progress) {
    this.progress = progress;
    this.progressListener?.(progress);
  }

  reset() {
    this.token = null;
    this.gazeEyes = null;
    this.gazeSettings = null;
    this.gaze = 0;
    this.blinks = 0;
    clearTimeout(this.lookTimer);
    this.activeFrame = null;
    this.isDoubleBlink = false;
    clearTimeout(this.timer);
    this.timer = null;
    this.stopFrames?.();
    this.stopFrames = null;
    this.setProgress(0);
    for (const url of [this.url,this.halfUrl]) if (url) URL.revokeObjectURL(url);
    this.url = this.halfUrl = null;
  }

  bind(room, epoch, slot, version) {
    const binding = room && version ? JSON.stringify([room,epoch,slot,version]) : null;
    if (binding === this.binding) return;
    this.binding = binding;
    this.reset();
    this.loading = Boolean(binding);
    if (binding) this.read(room,slot,version);
  }

  motionAllowed() {
    return this.canAnimate() && !reducedMotion.matches;
  }

  sync(room, epoch, slot, version, enabled) {
    this.bind(room,epoch,slot,version);
    if (!enabled || !this.motionAllowed()) {
      clearTimeout(this.lookTimer);
      this.gaze = 0;
      this.activeFrame = null;
      this.isDoubleBlink = false;
      this.stopFrames?.();
      this.stopFrames = null;
      clearTimeout(this.timer);
      this.timer = null;
      this.setProgress(0);
      return null;
    }
    if (this.url && !this.timer && !this.stopFrames) this.schedule();
    return this.activeFrame?.url || null;
  }

  // 握り返しは待機中に読み込んでおき、合図のたびに一度だけ再生する。
  syncGrip(room, epoch, version, active) {
    this.bind(room,epoch,'grip',version);
    if (!active || !this.motionAllowed()) {
      this.stopFrames?.();
      this.stopFrames = null;
      this.activeFrame = null;
    }
    return this.activeFrame?.url || null;
  }

  blinkOnce() {
    if (!this.url || this.stopFrames || !this.motionAllowed()) return;
    this.stopFrames = playBlink(this.url,this.halfUrl,(frame,url) => {
      this.activeFrame = {frame,url};
      this.changed();
    },() => {
      this.stopFrames = null;
      this.activeFrame = null;
      this.changed();
    },true);
  }

  async read(room, slot, version) {
    const token = this.token = {};
    try {
      const value = await this.api.avatarBlink(room,this.target,slot);
      if (this.token !== token || value.room_id !== room || !value.saved ||
          value.source?.slot !== slot || value.source.version !== version) return;
      const url = await decodedUrl(await this.api.avatarBlinkImage(room,value.revision,"closed",this.target,slot));
      const half = value.half_saved
        ? await this.api.avatarBlinkImage(room,value.revision,'half',this.target,slot).then(decodedUrl).catch(() => null)
        : null;
      if (this.token !== token) {
        URL.revokeObjectURL(url);
        if (half) URL.revokeObjectURL(half);
        return;
      }
      this.url = url;
      this.halfUrl = half;
      this.halfAt = value.aperture === 'more_closed' ? .65 : value.aperture === 'more_open' ? .35 : .5;
      this.gazeEyes = value.gaze && value.eyes?.length === 2 ? value.eyes : null;
      this.gazeSettings = value.gaze_settings || defaultGazeSettings();
      this.expression = this.target === 'desktop' && !['idle','profile'].includes(slot);
    } catch { /* 元画像のまま表示を続ける。 */ }
    finally {
      if (this.token === token) {
        this.loading = false;
        this.changed();
      }
    }
  }

  schedule(delay = null) {
    const wait = delay ?? (this.expression && !this.blinks ? 1500 + Math.random() * 1100 : 3200 + Math.random() * 3300);
    // 横をちらっと見て、目を閉じた間に正面へ戻す。
    if (this.gazeEyes && !this.isDoubleBlink && Math.random() < this.gazeSettings.frequency/100) {
      this.lookTimer = setTimeout(() => {
        if (!this.canAnimate() || reducedMotion.matches) return;
        this.gaze = Math.random() < .5 ? -1 : 1;
        this.changed();
      }, wait - (380 + Math.random() * 440));
    }
    this.timer = setTimeout(() => {
      this.timer = null;
      if (!this.canAnimate() || reducedMotion.matches) {
        this.isDoubleBlink = false;
        this.changed();
        return;
      }
      const shallow = this.blinks > 0 && this.halfUrl && !this.gaze && !this.isDoubleBlink && Math.random() < .16;
      this.blinks++;
      this.stopFrames = playSmoothBlink(this.halfUrl,(progress,frame) => {
        this.setProgress(progress);
        if (frame === 'closed') this.gaze = 0;
        const prev = this.activeFrame?.frame || null;
        let next = frame;
        if (this.halfUrl) {
          if (prev === null && next === 'closed') next = 'half';
          else if (prev === 'closed' && next === null) next = 'half';
        }
        if (next !== prev) {
          this.activeFrame = next ? {frame: next, url: next === 'closed' ? this.url : this.halfUrl} : null;
          this.changed();
        }
      },() => {
        this.stopFrames = null;
        this.gaze = 0;
        this.activeFrame = null;
        this.setProgress(0);
        if (!this.isDoubleBlink && Math.random() < 0.18 && this.canAnimate() && !reducedMotion.matches) {
          this.isDoubleBlink = true;
          this.schedule(160);
        } else {
          this.isDoubleBlink = false;
          this.changed();
        }
      }, .84 + Math.random() * .35, shallow ? this.halfAt : 1);
    }, wait);
  }

  reload() {
    this.binding = null;
    this.reset();
    this.changed();
  }
}

const gazeSliders = ['iris-width','iris-height','amount','softness','frequency'];

function limitCenter(iris) {
  // 目尻との間に、移動を吸収する余白を残す。
  const x = Math.ceil(iris.width / 2) + 4;
  const y = Math.ceil(iris.height / 2);
  iris.x = Math.max(x,Math.min(100-x,Math.round(iris.x)));
  iris.y = Math.max(y,Math.min(100-y,Math.round(iris.y)));
}

class GazeTuner {
  constructor(find, image, center, changed) {
    Object.assign(this,{find,image,center,changed});
    this.panel = find('tuning');
    this.controls = find('tune-controls');
    this.panel.ontoggle = () => changed();
    image.addEventListener('load', () => this.draw());
    find('tune-reset').onclick = () => this.replace(defaultGazeSettings());
    find('tune-undo').onclick = () => this.replace(this.saved);
    for (const key of gazeSliders) {
      const input = find(key);
      input.oninput = () => {
        if (key.startsWith('iris-')) {
          this.iris[key.slice(5)] = input.valueAsNumber;
          limitCenter(this.iris);
        } else this.value[key] = input.valueAsNumber;
        changed();
      };
    }
    this.canvases = [0,1].map(side => {
      const button = find('iris-'+side);
      const canvas = button.querySelector('canvas');
      button.onclick = () => {
        this.side = side;
        this.refresh();
      };
      button.onkeydown = event => {
        const delta = {ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[event.key];
        if (!delta || this.controls.disabled) return;
        event.preventDefault();
        this.side = side;
        center();
        this.move(this.iris.x + delta[0],this.iris.y + delta[1]);
      };
      canvas.onpointerdown = event => {
        if (this.controls.disabled || event.button !== 0 || !event.isPrimary) return;
        event.preventDefault();
        this.side = side;
        center();
        button.focus({preventScroll:true});
        this.drag = {id:event.pointerId,x:event.clientX,y:event.clientY,cx:this.iris.x,cy:this.iris.y};
        canvas.setPointerCapture(event.pointerId);
        this.refresh();
      };
      canvas.onpointermove = event => {
        const drag = this.drag;
        if (!drag || drag.id !== event.pointerId || this.controls.disabled) return;
        const rect = canvas.getBoundingClientRect();
        this.move(drag.cx + 100*(event.clientX-drag.x)/rect.width,
          drag.cy + 100*(event.clientY-drag.y)/rect.height);
      };
      canvas.onlostpointercapture = () => { this.drag = null; };
      return canvas;
    });
  }

  load(settings) {
    this.drag = null;
    this.side = 0;
    this.saved = settings || defaultGazeSettings();
    this.value = structuredClone(this.saved);
  }

  replace(settings) {
    this.value = structuredClone(settings);
    this.changed();
  }

  get dirty() {
    return JSON.stringify(this.saved) !== JSON.stringify(this.value);
  }

  get iris() {
    return this.value.irises[this.order[this.side]];
  }

  move(x,y) {
    Object.assign(this.iris,{x,y});
    limitCenter(this.iris);
    this.changed();
  }

  render(eyes,busy) {
    this.eyes = eyes;
    this.controls.hidden = !eyes;
    this.find('tune-hint').hidden = Boolean(eyes);
    this.controls.disabled = busy;
    if (!eyes) return;
    // 手動で右側を先に囲った場合も、保存済みの矩形の順序を変えない。
    this.order = eyes[0].x < eyes[1].x ? [0,1] : [1,0];
    this.refresh();
  }

  refresh() {
    for (const side of [0,1]) this.find('iris-'+side).setAttribute('aria-pressed',String(this.side===side));
    for (const key of gazeSliders) {
      const input = this.find(key);
      input.value = key.startsWith('iris-') ? this.iris[key.slice(5)] : this.value[key];
      input.parentElement.querySelector('output').value = input.value + '%';
    }
    this.find('tune-undo').disabled = !this.dirty;
    if (!this.previewing) this.draw();
  }

  draw(source = this.image) {
    if (!this.panel.open || !this.eyes || (source === this.image && !this.image.naturalWidth)) return;
    const width = source.naturalWidth || source.width, height = source.naturalHeight || source.height;
    this.canvases.forEach((canvas,side) => {
      const index = this.order[side], eye = this.eyes[index];
      const w = eye.width*width, h = eye.height*height;
      const zoom = Math.min(480/w,320/h);
      const cw = Math.max(1,Math.round(w*zoom)), ch = Math.max(1,Math.round(h*zoom));
      if (canvas.width !== cw || canvas.height !== ch) {
        canvas.width = cw;
        canvas.height = ch;
      }
      const ctx = canvas.getContext('2d');
      ctx.clearRect(0,0,cw,ch);
      ctx.drawImage(source,eye.x*width,eye.y*height,w,h,0,0,cw,ch);
      if (source !== this.image) return;
      const iris = this.value.irises[index];
      ctx.beginPath();
      ctx.ellipse(iris.x*cw/100,iris.y*ch/100,iris.width*cw/200,iris.height*ch/200,0,0,Math.PI*2);
      ctx.lineWidth = 6;
      ctx.strokeStyle = '#191526aa';
      ctx.stroke();
      ctx.lineWidth = 3;
      ctx.strokeStyle = this.side === side ? '#ffdf89' : '#fff';
      ctx.stroke();
    });
  }
}

export class BlinkView {
  constructor({api,room,epoch,name,back,changed}) {
    Object.assign(this,{api,room,epoch,name,changed});
    this.target = 'desktop';
    this.find = id => document.getElementById(`blink-${id}`);
    this.stage = this.find('preview');
    this.openImage = this.find('open-image');
    this.closedImage = this.find('closed-image');
    this.find('back').onclick = back;
    this.find('slot').onchange = () => this.open(this.find('slot').value);
    this.find('auto').onclick = () => this.generate(true);
    this.find('detect').onclick = () => this.detect();
    this.find('left').onclick = () => this.previewGaze('left');
    this.find('center').onclick = () => this.stopPreview();
    this.find('right').onclick = () => this.previewGaze('right');
    this.find('cycle').onclick = () => this.previewGaze('cycle');
    this.tuner = new GazeTuner(this.find,this.openImage,() => this.stopPreview(),() => {
      this.render();
      if (this.tuner.previewing) this.showGaze();
    });
    document.addEventListener('visibilitychange', () => {
      if (document.hidden && this.tuner.previewing) this.stopPreview();
    });
    this.find('gaze').onchange = () => this.render();
    for (const frame of ['closed','half']) {
      this.find(`target-${frame}`).onclick = () => {
        if (this.frame === frame) return;
        this.stopPreview();
        this.frame = frame;
        this.eyes = this.data?.eyes?.slice() || this.eyes;
        this.find('status').textContent = '';
        this.render();
      };
    }
    for (const index of [0,1]) {
      this.find(`select-${index}`).onclick = () => { this.eye = index; this.render(); };
    }
    this.stage.onpointerdown = event => this.start(event);
    this.stage.onpointermove = event => this.move(event);
    this.stage.onpointerup = event => this.finish(event);
    this.stage.onlostpointercapture = () => { this.drag = null; this.render(); };
    this.find('generate').onclick = () => this.generate();
    this.find('play').onclick = () => this.play();
    for (const id of ['compare','compare-half']) {
      this.find(id).onclick = () => {
        const show = this.find(id).getAttribute('aria-pressed') !== 'true';
        this.stopPreview();
        if (!show) return;
        this.closedImage.src = id === 'compare' ? this.currentFrameUrl() : this.pairUrl;
        this.stage.setAttribute('data-playing','');
        this.closedImage.hidden = false;
        this.circleFrame(this.closedImage.src);
        this.find(id).setAttribute('aria-pressed','true');
        this.revealEyes();
      };
    }
    this.find('cancel').onclick = () => {
      this.clearCandidate();
      this.find('status').textContent = '生成結果を取り消しました。';
      this.render();
    };
    this.find('save').onclick = () => this.save();
    this.close();
  }

  current(context) {
    return this.context === context && this.room() === context.room && this.epoch() === context.epoch;
  }

  clearCandidate() {
    if (this.resultUrl) URL.revokeObjectURL(this.resultUrl);
    if (this.pairUrl) URL.revokeObjectURL(this.pairUrl);
    this.pairUrl = this.pairImage = null;
    this.retryHalf = false;
    this.resultUrl = null;
    this.generated = null;
    this.stopPreview();
  }

  close() {
    this.context = null;
    this.clearCandidate();
    this.tuner.load(null);
    this.tuner.panel.open = false;
    for (const url of [this.sourceUrl,this.savedUrl,this.savedHalfUrl]) if (url) URL.revokeObjectURL(url);
    this.sourceUrl = this.savedUrl = this.savedHalfUrl = null;
    this.frame = 'closed';
    this.data = null;
    this.find('aperture').value = 'more_closed';
    this.find('gaze').checked = false;
    this.eyes = [];
    this.eye = 0;
    this.drag = null;
    this.busy = false;
    this.render();
  }

  async open(slot = null) {
    this.close();
    const target=this.target;
    const select = this.find('slot');
    if (target === 'stopwatch') slot = this.stopwatchSlot || 'idle';
    const grip = target === 'stopwatch' && slot === 'grip';
    this.find('slot-row').hidden = target !== 'desktop';
    this.find('gaze-row').hidden = grip;
    if (!slot) select.replaceChildren();
    this.find('navigation').hidden=this.find('avatar-settings').hidden=target==='stopwatch';
    this.find('back').textContent=target==='stopwatch'?'StopWatchに戻る':'会話に戻る';
    this.find('title').textContent=target==='stopwatch'
      ? (grip ? '瞬き（StopWatch・握り返し）' : '瞬き（StopWatch・待機）') : '瞬き（本体）';
    this.find('circle').hidden=target!=='stopwatch';
    const context = this.context = {room:this.room(),epoch:this.epoch(),target,slot};
    this.find('room').textContent = this.name();
    this.find('route').textContent = '';
    this.find('status').textContent = context.room ? '画像を読み込み中…' : 'ルームを選んでください。';
    if (!context.room) return;
    this.busy = true;
    this.render();
    try {
      if (target === 'desktop' && !slot) {
        const config = await this.api.avatarExpressions(context.room);
        if (!this.current(context) || config.room_id !== context.room) return;
        const options = Object.keys(config.images).filter(key => config.images[key].version &&
          (key !== 'profile' || !config.images.idle?.version));
        select.replaceChildren(...options.map(key => new Option(labels[key] || key,key)));
        context.slot = options.includes('idle') ? 'idle' : options.includes('profile') ? 'profile' : options[0];
        if (context.slot) select.value = context.slot;
      }
      const data = await this.api.avatarBlink(context.room,target,context.slot);
      if (!this.current(context) || data.room_id !== context.room) return;
      this.data = data;
      // 起動中の旧APIでは新しい調整値を保存できない。
      this.tuner.panel.hidden = !('gaze_settings' in data);
      this.tuner.load(data.gaze_settings);
      this.find('gaze').checked = !grip && (!data.saved || Boolean(data.gaze));
      this.find('aperture').value = data.aperture || 'more_closed';
      const route = data.route;
      this.find('route').textContent = route.available
        ? `送信先 ${route.destination} · ${route.model}。目元周辺を送信します。自動作成は閉じ目・半目の2回、手動は1回ずつ、料金が発生する場合があります。`
        : '共通設定で参照画像対応のGemini画像モデルとAPIキーを選んでください。';
      if (!data.source) {
        this.find('status').textContent = '先にアバター画像を保存してください。';
        return;
      }
      const source = await decodedUrl(await (data.source.kind==='custom'
        ? this.api.avatarAnimationImage(context.room,data.source.slot,data.assignment_revision)
        : this.api.avatarExpressionImage(context.room,data.source.slot,data.source.version)));
      if (!this.current(context)) {
        URL.revokeObjectURL(source);
        return;
      }
      this.sourceUrl = source;
      this.eyes = data.eyes?.slice() || [];
      this.find('status').textContent = data.saved ? '保存済みの閉じ目を読み込み中…' : '';
      this.render();
      if (data.saved) {
        const saved = await decodedUrl(await this.api.avatarBlinkImage(context.room,data.revision,"closed",target,context.slot));
        if (!this.current(context)) {
          URL.revokeObjectURL(saved);
          return;
        }
        this.savedUrl = saved;
        this.find('status').textContent = '閉じ目を保存済みです。';
        if (data.half_saved) {
          const half = await decodedUrl(await this.api.avatarBlinkImage(context.room,data.revision,'half',target,context.slot));
          if (!this.current(context)) { URL.revokeObjectURL(half); return; }
          this.savedHalfUrl = half;
          this.find('status').textContent = '閉じ目と半目を保存済みです。';
        }
      }
      this.render();
    } catch (error) {
      if (this.current(context)) this.find('status').textContent = error.apiMessage || '画像や設定を取得できませんでした。';
    } finally {
      if (this.current(context)) { this.busy = false; this.render(); }
    }
  }

  point(event) {
    const rect = this.openImage.getBoundingClientRect();
    const limit = number => Math.max(0,Math.min(1,number));
    return {x:limit((event.clientX-rect.left)/rect.width),y:limit((event.clientY-rect.top)/rect.height)};
  }

  start(event) {
    if (!this.sourceUrl || this.busy || this.generated || this.frame === 'half' || !event.isPrimary || event.button !== 0) return;
    this.stopPreview();
    this.drag = {id:event.pointerId,start:this.point(event),eye:this.eye,box:null};
    this.stage.setPointerCapture(event.pointerId);
  }

  move(event) {
    if (this.drag?.id !== event.pointerId) return;
    const start = this.drag.start, end = this.point(event);
    this.drag.box = {x:Math.min(start.x,end.x),y:Math.min(start.y,end.y),
      width:Math.abs(end.x-start.x),height:Math.abs(end.y-start.y)};
    this.render();
  }

  finish(event) {
    if (this.drag?.id !== event.pointerId) return;
    this.move(event);
    const {box,eye} = this.drag;
    this.drag = null;
    if (box.width >= .01 && box.height >= .01 && box.width <= .30 && box.height <= .24) {
      this.clearCandidate();
      this.eyes[eye] = box;
      if (!this.eyes[1-eye]) this.eye = 1-eye;
      this.find('status').textContent = '';
    } else {
      this.find('status').textContent = '片目ずつ、目元の近くを囲んでください。';
    }
    this.render();
  }

  stopPreview() {
    clearTimeout(this.cycleTimer);
    this.tuner.previewing = false;
    if (this.gazePreview) this.gazePreview.onDraw = null;
    this.gazePreview?.deactivate();
    this.circleGaze?.deactivate();
    clearTimeout(this.previewStart);
    this.previewFrames?.();
    this.previewFrames = null;
    delete this.stage.dataset.frame;
    this.stage.removeAttribute('data-playing');
    this.closedImage.hidden = true;
    for (const id of ['compare','compare-half','left','right','cycle']) this.find(id).setAttribute('aria-pressed','false');
    this.find('center').setAttribute('aria-pressed','true');
    this.circleFrame(this.sourceUrl);
    this.tuner.draw();
  }

  revealEyes() {
    const bounds = this.openImage.getBoundingClientRect();
    const y = bounds.top + bounds.height * (this.eyes[0].y + this.eyes[0].height / 2);
    if (y < 70 || y > innerHeight - 70) this.stage.scrollIntoView({block:'start'});
  }

  previewGaze(direction) {
    const pressed = this.find(direction).getAttribute('aria-pressed') === 'true';
    this.stopPreview();
    if (pressed) return;
    this.gazePreview ??= new AvatarWebGLRenderer(this.openImage);
    if (!this.gazePreview.available) {
      this.find('status').textContent = '左右の視線にはWebGLが必要です。この端末では瞬きだけ再生します。';
      return;
    }
    this.stage.setAttribute('data-playing','');
    this.find(direction).setAttribute('aria-pressed','true');
    this.find('center').setAttribute('aria-pressed','false');
    if (!this.tuner.panel.open) this.revealEyes();
    this.tuner.previewing = true;
    this.look = direction === 'right' ? 1 : -1;
    this.showGaze();
    if (direction === 'cycle') {
      let next = 1;
      const step = () => {
        if (this.look) this.look = 0;
        else { this.look = next; next *= -1; }
        this.showGaze();
        this.cycleTimer = setTimeout(step,this.look ? 750 : 1400 - 10*this.tuner.value.frequency);
      };
      this.cycleTimer = setTimeout(step,750);
    }
  }

  showGaze() {
    const look = {baseUrl:this.sourceUrl, gazeEyes:this.eyes, gaze:this.look, gazeSettings:this.tuner.value};
    this.gazePreview.onDraw = this.tuner.panel.open ? canvas => this.tuner.draw(canvas) : null;
    this.gazePreview.sync({mode:'off'},true,look);
    if (this.target === 'stopwatch') {
      this.circleGaze ??= new AvatarWebGLRenderer(this.find('circle-image'));
      this.circleFrame(this.sourceUrl);
      this.circleGaze.sync({mode:'off'},true,look);
    }
  }

  circleFrame(url) {
    const image=this.find('circle-image');
    if (this.target!=='stopwatch' || !url) {
      image.removeAttribute('src');
      image.hidden=true;
      return;
    }
    if (image.getAttribute('src')!==url) image.src=url;
    image.hidden=false;
    const apply=()=>frameAnimationImage(image,this.data?.framing || INITIAL_FRAMING,this.circleGaze?.canvas);
    image.onload=apply;
    apply();
  }

  currentFrameUrl() {
    return this.resultUrl || (this.frame === 'half' ? this.savedHalfUrl : this.savedUrl);
  }

  previewUrls() {
    return {
      closed:this.frame === 'closed' && this.resultUrl ? this.resultUrl : this.savedUrl,
      half:this.frame === 'half' ? this.resultUrl || this.savedHalfUrl : this.resultUrl ? this.pairUrl : this.savedHalfUrl,
    };
  }

  play() {
    const {closed,half} = this.previewUrls();
    if (!closed) return;
    this.stopPreview();
    this.revealEyes();
    this.stage.setAttribute('data-playing','');
    this.previewStart = setTimeout(() => {
      this.previewFrames = playBlink(closed,half,(frame,url) => {
        this.stage.dataset.frame = frame;
        this.closedImage.src = url;
        this.circleFrame(url);
        this.closedImage.hidden = false;
      },() => this.stopPreview(), this.target === 'stopwatch' && this.context.slot === 'grip');
    },220);
  }

  render() {
    const half = this.frame === 'half';
    const name = half ? '半目' : '閉じ目';
    for (const frame of ['closed','half']) {
      this.find(`target-${frame}`).setAttribute('aria-pressed',String(this.frame === frame));
      this.find(`target-${frame}`).disabled = this.busy || Boolean(this.generated) || !this.sourceUrl ||
        (frame === 'half' && !this.savedUrl);
    }
    this.find('slot').disabled = this.busy || Boolean(this.generated) || this.find('slot').options.length < 2;
    this.find('gaze').disabled = this.busy || !this.sourceUrl;
    this.find('aperture').disabled = this.busy || Boolean(this.generated);
    this.find('compare').textContent = `${name}を表示`;
    for (const index of [0,1]) {
      this.find(`select-${index}`).setAttribute('aria-pressed', String(this.eye === index));
      this.find(`select-${index}`).disabled = this.busy || !this.sourceUrl || half || Boolean(this.generated);
      const box = this.drag?.eye === index ? this.drag.box : this.eyes[index];
      const marker = this.find(`eye-${index}`);
      marker.hidden = !box;
      if (box) Object.assign(marker.style,{left:`${box.x*100}%`,top:`${box.y*100}%`,
        width:`${box.width*100}%`,height:`${box.height*100}%`});
    }
    if (this.sourceUrl && this.openImage.getAttribute('src') !== this.sourceUrl) this.openImage.src = this.sourceUrl;
    if (!this.sourceUrl) this.openImage.removeAttribute('src');
    this.openImage.hidden = !this.sourceUrl;
    if (!this.stage.hasAttribute("data-playing")) this.circleFrame(this.closedImage.hidden ? this.sourceUrl : this.closedImage.src);
    const [a,b] = this.eyes;
    const separated = a && b && (a.x+a.width <= b.x || b.x+b.width <= a.x);
    const unavailable = this.busy || !this.sourceUrl || Boolean(this.generated);
    this.find('detect').disabled = unavailable || half;
    for (const id of ['left','center','right','cycle']) this.find(id).disabled = this.busy || !this.sourceUrl || !separated;
    this.tuner.render(separated && !this.find('gaze-row').hidden ? this.eyes : null,this.busy);
    this.find('compare-half').hidden = !this.pairUrl;
    this.find('compare-half').disabled = this.busy;
    this.find('auto').disabled = this.retryHalf ? this.busy : unavailable || !this.data?.route.available || Boolean((a || b) && !separated);
    this.find('auto').textContent = this.retryHalf ? '半目だけ再試行' : separated ? 'この範囲で瞬きを一括作成' : '瞬きを自動作成';
    this.find('generate').disabled = this.busy || !this.sourceUrl || !this.data?.route.available || !separated || Boolean(this.pairUrl);
    this.find('generate').textContent = this.currentFrameUrl() ? `${name}を再生成` : `${name}を作る`;
    this.find('play').disabled = this.busy || !this.previewUrls().closed;
    this.find('compare').disabled = this.busy || !this.currentFrameUrl();
    this.find('cancel').disabled = this.busy || !this.generated;
    const gazeChanged = this.savedUrl && (this.tuner.dirty || this.find('gaze').checked !== Boolean(this.data?.gaze)) &&
      JSON.stringify(this.eyes) === JSON.stringify(this.data.eyes);
    this.find('save').disabled = this.busy || !(this.generated || gazeChanged);
  }

  async detect(andGenerate = false) {
    if (this.find('detect').disabled) return;
    const context = this.context;
    this.busy = true;
    this.stopPreview();
    this.find('status').textContent = 'PCで左右の目元を検出中…';
    this.render();
    try {
      const {eyes} = await this.api.detectBlinkEyes(context.room,this.data.source.sha256,context.target,context.slot);
      if (!this.current(context)) return;
      if (eyes?.length !== 2) {
        this.find('status').textContent = '両目を特定できず、画像は送信していません。左右の目をドラッグで囲んでください。';
        return;
      }
      this.eyes = eyes;
      this.find('status').textContent = '目元の位置を確認してください。ドラッグで修正できます。';
    } catch (error) {
      if (this.current(context)) this.find('status').textContent = error.apiMessage || '目元を検出できませんでした。';
      return;
    } finally {
      if (this.current(context)) { this.busy = false; this.render(); }
    }
    if (andGenerate) return this.generate(true);
  }

  async generate(pair = false) {
    if (this.find(pair ? 'auto' : 'generate').disabled) return;
    if (pair && !this.eyes.length) return this.detect(true);
    if (pair) this.frame = 'closed';
    this.stopPreview();
    const context = this.context;
    const body = {source_sha256:this.data.source.sha256,eyes:this.eyes,model:this.data.route.model,
      frame:this.frame, revision:this.data.revision, aperture:this.find('aperture').value};
    this.busy = true;
    this.find('status').textContent = pair ? '1/2 閉じ目を作成中…' : this.frame === 'half' ? '半目を作成中…' : '閉じ目を作成中…';
    this.render();
    try {
      const generate = request => this.api.generateAvatarBlink(context.room,request,context.target,context.slot);
      if (!(pair && this.retryHalf)) {
        const blob = await generate(body);
        const url = await decodedUrl(blob);
        if (!this.current(context)) {
          URL.revokeObjectURL(url);
          return;
        }
        this.clearCandidate();
        this.generated = blob;
        this.resultUrl = url;
      }
      if (pair) {
        this.find('status').textContent = '2/2 開き目と閉じ目から半目を作成中…';
        const closed_image = await encodeImage(this.generated);
        if (!this.current(context)) return;
        const half = await generate({...body,frame:'half',closed_image});
        const halfUrl = await decodedUrl(half);
        if (!this.current(context)) { URL.revokeObjectURL(halfUrl); return; }
        this.pairUrl = halfUrl;
        this.pairImage = half;
        this.retryHalf = false;
      }
      this.find('status').textContent = '瞬きを再生して仕上がりを確認できます。';
      this.play();
    } catch (error) {
      if (!this.current(context)) return;
      if (pair && this.generated) {
        this.retryHalf = true;
        this.find('status').textContent = '半目を作成できませんでした。半目だけ再試行するか、閉じ目だけ保存できます。保存すると以前の半目は外れます。';
      } else this.find('status').textContent = error.apiMessage || '生成に失敗しました。目元の範囲は保持しています。';
    } finally {
      if (this.current(context)) { this.busy = false; this.render(); }
    }
  }

  async save() {
    if (this.find('save').disabled) return;
    const context = this.context;
    this.busy = true;
    this.find('status').textContent = '保存中…';
    this.render();
    try {
      const image = this.generated ? await encodeImage(this.generated) : undefined;
      const half_image = this.pairImage ? await encodeImage(this.pairImage) : undefined;
      const gaze = this.find('gaze').checked;
      const gaze_settings = this.find('gaze-row').hidden ? undefined : structuredClone(this.tuner.value);
      if (!this.current(context)) return;
      const value = await this.api.saveAvatarBlink(context.room, {
        source_sha256:this.data.source.sha256, revision:this.data.revision, eyes:this.eyes,
        frame:image ? this.frame : 'closed', image, half_image, gaze, gaze_settings, aperture:this.find('aperture').value,
      },context.target,context.slot);
      if (!this.current(context) || value.room_id !== context.room) return;
      this.data.revision = value.revision;
      this.data.gaze = gaze;
      if (gaze_settings) this.tuner.saved = gaze_settings;
      this.retryHalf = false;
      if (!image) {
        this.find('status').textContent = '視線の設定を保存しました。';
      } else if (this.frame === 'half') {
        if (this.savedHalfUrl) URL.revokeObjectURL(this.savedHalfUrl);
        this.savedHalfUrl = this.resultUrl;
        this.find('status').textContent = '半目を保存しました。';
      } else {
        for (const url of [this.savedUrl,this.savedHalfUrl]) if (url) URL.revokeObjectURL(url);
        this.savedUrl = this.resultUrl;
        this.savedHalfUrl = this.pairUrl;
        this.pairUrl = this.pairImage = null;
        this.data.eyes = this.eyes.slice();
        this.find('status').textContent = this.savedHalfUrl ? '閉じ目と半目を保存しました。' : '閉じ目を保存しました。';
      }
      this.resultUrl = null;
      this.generated = null;
      this.changed();
    } catch (error) {
      if (this.current(context)) this.find('status').textContent = error.apiMessage || '閉じ目を保存できませんでした。';
    } finally {
      if (this.current(context)) { this.busy = false; this.render(); }
    }
  }
}
