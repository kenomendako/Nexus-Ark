export function defaultGazeSettings() {
  return {amount:4, softness:45, frequency:32,
    irises:[0,1].map(() => ({x:50,y:52,width:46,height:56}))};
}

const VERTEX_SHADER = `
attribute vec2 a_uv;
varying vec2 v_uv;

uniform int u_breathMode;
uniform float u_breath;
uniform vec2 u_breathCenter;
uniform vec2 u_breathRadius;
uniform float u_breathStrength;
uniform vec2 u_look;
uniform float u_parallaxScale;

void main() {
  vec2 uv = a_uv;
  vec2 offset = vec2(0.0, 0.0);

  // 画像外縁で変位を0へ収束させ、フレーム端のクリップ崩れを防ぐ
  float edgeFade = smoothstep(0.0, 0.035, uv.x) * smoothstep(1.0, 0.965, uv.x)
                 * smoothstep(0.0, 0.035, uv.y) * smoothstep(1.0, 0.965, uv.y);

  if (u_breathMode == 1) {
    vec2 rel = (uv - u_breathCenter) / max(u_breathRadius, vec2(0.05));
    float d2 = dot(rel, rel);
    float falloff = pow(max(0.0, 1.0 - d2), 2.0);
    float amp = 0.035 * u_breathStrength * u_breath;
    offset.y -= amp * falloff;
    offset.x += (uv.x - u_breathCenter.x) * amp * 0.32 * falloff;
    // 胸の動きに連動して肩〜頭方向もごくわずかに上下させる
    float upper = smoothstep(u_breathCenter.y + 0.05, max(0.0, u_breathCenter.y - 0.35), uv.y);
    float centerBand = exp(-pow((uv.x - u_breathCenter.x) / max(u_breathRadius.x * 1.4, 0.15), 2.0));
    offset.y -= amp * 0.24 * upper * centerBand;
  } else if (u_breathMode == 2) {
    float up = 1.0 - uv.y;
    float amp = 0.018 * u_breathStrength * u_breath;
    offset.y -= amp * up;
    float chest = exp(-pow((uv.y - 0.55) / 0.22, 2.0));
    offset.x += (uv.x - 0.5) * amp * 0.45 * chest;
  }

  vec2 pos = uv + offset * edgeFade;
  vec2 clip = vec2(pos.x * 2.0 - 1.0, 1.0 - pos.y * 2.0) * u_parallaxScale
            + vec2(u_look.x * 0.014, -u_look.y * 0.008);
  v_uv = uv;
  // 視差の拡大・平行移動を外周で軸別に弱め、画像端とタッチ座標系を固定する。
  vec2 margin = min(uv, 1.0 - uv);
  vec2 weight = smoothstep(vec2(0.0), vec2(0.10), margin);
  vec2 original = vec2(uv.x * 2.0 - 1.0, 1.0 - uv.y * 2.0);
  gl_Position = vec4(mix(original, clip, weight), 0.0, 1.0);
}
`;

const FRAGMENT_SHADER = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec2 v_uv;

uniform sampler2D u_baseTex;
uniform sampler2D u_previousTex;
uniform float u_transition;
uniform sampler2D u_halfTex;
uniform sampler2D u_closedTex;
uniform sampler2D u_depthTex;
uniform float u_hasHalf;
uniform float u_hasClosed;
uniform float u_hasDepth;
uniform float u_blink;
uniform float u_halfAt;
uniform vec4 u_eyeA;
uniform vec4 u_eyeB;
uniform vec4 u_irisA;
uniform vec4 u_irisB;
uniform vec2 u_gazeTuning;
uniform float u_gaze;
uniform vec2 u_depthStrength;
uniform vec2 u_fragLook;

// 移動前から移動後まで楕円が通る範囲を等距離で平行移動する。
// 外側だけで変位を吸収し、白目の余白が少ないときは移動量を制限する。
float eyeShift(vec2 uv, vec4 eye, vec4 iris) {
  vec2 p = (uv - eye.xy) / max(eye.zw, vec2(0.00001));
  if (any(lessThanEqual(p, vec2(0.0))) || any(greaterThanEqual(p, vec2(1.0)))) return 0.0;
  vec2 r = iris.zw * 0.5;
  float space = min(iris.x, 1.0 - iris.x) - r.x;
  float dx = u_gaze * min(u_gazeTuning.x, max(space * 0.32, 0.0));
  vec2 d = p - iris.xy;
  d.x -= clamp(d.x, min(dx, 0.0), max(dx, 0.0));
  float inner = length(d / r);
  vec2 feather = vec2(2.0 * abs(dx) + 0.02, 0.02) + u_gazeTuning.y * vec2(0.14, 0.10);
  float outer = length(d / (r + feather));
  float fade = 1.0 - smoothstep(0.0, 1.0, (inner - 1.0) / max(inner - outer, 0.0001));
  vec2 edge = min(p, 1.0 - p);
  fade *= smoothstep(0.0, max(0.001, 2.0 * abs(dx)), edge.x) * smoothstep(0.0, 0.02, edge.y);
  return eye.z * dx * fade;
}

void main() {
  vec2 sampleUv = v_uv;
  if (u_hasDepth > 0.5 && (u_depthStrength.x > 0.0001 || u_depthStrength.y > 0.0001)) {
    float d1 = texture2D(u_depthTex, v_uv).r;
    vec2 shift1 = u_fragLook * (d1 - 0.5) * u_depthStrength;
    float d2 = texture2D(u_depthTex, clamp(v_uv - shift1, 0.0, 1.0)).r;
    float d = mix(d1, d2, 0.5);
    float edge = smoothstep(0.0, 0.04, v_uv.x) * smoothstep(1.0, 0.96, v_uv.x)
               * smoothstep(0.0, 0.04, v_uv.y) * smoothstep(1.0, 0.96, v_uv.y);
    sampleUv = clamp(v_uv - u_fragLook * (d - 0.5) * u_depthStrength * edge, 0.0, 1.0);
  }
  vec2 openUv = sampleUv;
  if (abs(u_gaze) > 0.001) {
    openUv.x -= eyeShift(sampleUv, u_eyeA, u_irisA) + eyeShift(sampleUv, u_eyeB, u_irisB);
  }
  vec4 base = texture2D(u_baseTex, openUv);
  if (u_transition < 1.0) {
    base = mix(texture2D(u_previousTex, openUv), base, u_transition);
  }
  if (u_blink <= 0.001 || u_hasClosed < 0.5) {
    gl_FragColor = base;
    return;
  }
  if (u_hasHalf > 0.5) {
    if (u_blink < u_halfAt) {
      vec4 halfTex = texture2D(u_halfTex, sampleUv);
      gl_FragColor = mix(base, halfTex, u_blink / u_halfAt);
    } else {
      vec4 halfTex = texture2D(u_halfTex, sampleUv);
      vec4 closedTex = texture2D(u_closedTex, sampleUv);
      gl_FragColor = mix(halfTex, closedTex, (u_blink - u_halfAt) / (1.0 - u_halfAt));
    }
  } else {
    vec4 closedTex = texture2D(u_closedTex, sampleUv);
    gl_FragColor = mix(base, closedTex, u_blink);
  }
}
`;

const GRID_X = 24;
const GRID_Y = 32;
const MAX_CANVAS_DIM = 2048;

function compileShader(gl, type, source) {
  const shader = gl.createShader(type);
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    gl.deleteShader(shader);
    return null;
  }
  return shader;
}

function buildGridBuffers(gl) {
  const cols = GRID_X + 1;
  const rows = GRID_Y + 1;
  const vertices = new Float32Array(cols * rows * 2);
  let vi = 0;
  for (let r = 0; r < rows; r++) {
    const v = r / GRID_Y;
    for (let c = 0; c < cols; c++) {
      const u = c / GRID_X;
      vertices[vi++] = u;
      vertices[vi++] = v;
    }
  }
  const indices = new Uint16Array(GRID_X * GRID_Y * 6);
  let ii = 0;
  for (let r = 0; r < GRID_Y; r++) {
    for (let c = 0; c < GRID_X; c++) {
      const tl = r * cols + c;
      const tr = tl + 1;
      const bl = tl + cols;
      const br = bl + 1;
      indices[ii++] = tl;
      indices[ii++] = bl;
      indices[ii++] = tr;
      indices[ii++] = tr;
      indices[ii++] = bl;
      indices[ii++] = br;
    }
  }
  const vbo = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
  gl.bufferData(gl.ARRAY_BUFFER, vertices, gl.STATIC_DRAW);
  const ibo = gl.createBuffer();
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ibo);
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
  return {vbo, ibo, count: indices.length};
}

function createTexture(gl) {
  const tex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  // 1x1 透明ピクセルで初期化
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([0, 0, 0, 0]));
  return tex;
}

function breathCurve(phase) {
  // 非対称呼吸カーブ（吸気やや速め・呼気ゆったり）
  const p = phase - Math.floor(phase);
  if (p < 0.42) {
    const t = p / 0.42;
    return 0.5 - 0.5 * Math.cos(Math.PI * t);
  }
  const t = (p - 0.42) / 0.58;
  return 0.5 + 0.5 * Math.cos(Math.PI * t);
}

export class AvatarWebGLRenderer {
  constructor(image, {canvasId = null, interactive = false} = {}) {
    this.image = image;
    this.interactive = interactive;
    this.scenery = interactive ? image.closest('.avatar-scene')?.querySelector('#avatar-scenery') : null;
    this.canvas = document.createElement('canvas');
    this.canvas.className = 'avatar-webgl-canvas';
    if (canvasId) this.canvas.id = canvasId;
    this.canvas.setAttribute('aria-hidden', 'true');
    this.canvas.hidden = true;
    image.after(this.canvas);

    this.available = false;
    this.active = false;
    this.enabled = false;
    this.settings = null;
    this.expression = 'idle';
    this.blink = 0;
    this.gaze = 0;
    this.look = {x: 0, y: 0};
    this.targetLook = {x: 0, y: 0};
    this.breathPhase = 0;
    this.lastDraw = 0;
    this.animation = 0;
    this.slots = {
      base: {url: null, ready: false, token: null, tex: null},
      half: {url: null, ready: false, token: null, tex: null},
      closed: {url: null, ready: false, token: null, tex: null},
      depth: {url: null, ready: false, token: null, tex: null},
    };

    this.initGL();
    if (!this.available) return;

    this.resizeObserver = new ResizeObserver(() => {
      // サイズ変更で描画バッファが消えるので、同じフレームで描き直す。
      if (this.active) this.draw(performance.now());
      else this.syncSize();
    });
    this.resizeObserver.observe(this.image);

    if (this.interactive) {
      this.onPointerMove = event => {
        if (event.pointerType !== 'mouse' && event.pointerType !== 'pen') return;
        if (!this.active || !this.enabled) return;
        const rect = this.image.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const cx = rect.left + rect.width * 0.5;
        const cy = rect.top + rect.height * 0.35;
        const span = Math.max(240, Math.max(rect.width, rect.height));
        const nx = Math.max(-1, Math.min(1, (event.clientX - cx) / span));
        const ny = Math.max(-1, Math.min(1, (event.clientY - cy) / span));
        this.targetLook.x = nx;
        this.targetLook.y = ny;
      };
      this.resetLook = () => {
        this.targetLook.x = 0;
        this.targetLook.y = 0;
      };
      window.addEventListener('pointermove', this.onPointerMove, {passive: true});
      window.addEventListener('pointerleave', this.resetLook);
      window.addEventListener('blur', this.resetLook);
    }
  }

  initGL() {
    const attrs = {alpha: true, premultipliedAlpha: true, antialias: true, preserveDrawingBuffer: true};
    const gl = this.canvas.getContext('webgl', attrs) || this.canvas.getContext('experimental-webgl', attrs);
    if (!gl) return;

    const vs = compileShader(gl, gl.VERTEX_SHADER, VERTEX_SHADER);
    const fs = compileShader(gl, gl.FRAGMENT_SHADER, FRAGMENT_SHADER);
    if (!vs || !fs) return;

    const program = gl.createProgram();
    gl.attachShader(program, vs);
    gl.attachShader(program, fs);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      gl.deleteProgram(program);
      return;
    }

    gl.useProgram(program);
    const buffers = buildGridBuffers(gl);
    const aUv = gl.getAttribLocation(program, 'a_uv');
    gl.enableVertexAttribArray(aUv);
    gl.vertexAttribPointer(aUv, 2, gl.FLOAT, false, 0, 0);

    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.clearColor(0, 0, 0, 0);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

    this.gl = gl;
    this.program = program;
    this.buffers = buffers;
    this.uniforms = {
      breathMode: gl.getUniformLocation(program, 'u_breathMode'),
      breath: gl.getUniformLocation(program, 'u_breath'),
      breathCenter: gl.getUniformLocation(program, 'u_breathCenter'),
      breathRadius: gl.getUniformLocation(program, 'u_breathRadius'),
      breathStrength: gl.getUniformLocation(program, 'u_breathStrength'),
      look: gl.getUniformLocation(program, 'u_look'),
      parallaxScale: gl.getUniformLocation(program, 'u_parallaxScale'),
      baseTex: gl.getUniformLocation(program, 'u_baseTex'),
      previousTex: gl.getUniformLocation(program, 'u_previousTex'),
      transition: gl.getUniformLocation(program, 'u_transition'),
      halfTex: gl.getUniformLocation(program, 'u_halfTex'),
      closedTex: gl.getUniformLocation(program, 'u_closedTex'),
      depthTex: gl.getUniformLocation(program, 'u_depthTex'),
      hasHalf: gl.getUniformLocation(program, 'u_hasHalf'),
      hasClosed: gl.getUniformLocation(program, 'u_hasClosed'),
      hasDepth: gl.getUniformLocation(program, 'u_hasDepth'),
      blink: gl.getUniformLocation(program, 'u_blink'),
      halfAt: gl.getUniformLocation(program, 'u_halfAt'),
      eyeA: gl.getUniformLocation(program, 'u_eyeA'),
      eyeB: gl.getUniformLocation(program, 'u_eyeB'),
      irisA: gl.getUniformLocation(program, 'u_irisA'),
      irisB: gl.getUniformLocation(program, 'u_irisB'),
      gazeTuning: gl.getUniformLocation(program, 'u_gazeTuning'),
      gaze: gl.getUniformLocation(program, 'u_gaze'),
      depthStrength: gl.getUniformLocation(program, 'u_depthStrength'),
      fragLook: gl.getUniformLocation(program, 'u_fragLook'),
    };
    for (const slot of ['base', 'half', 'closed', 'depth']) {
      this.slots[slot].tex = createTexture(gl);
    }

    this.previousTex = createTexture(gl);
    this.transitionStart = null;
    this.canvas.addEventListener('webglcontextlost', event => {
      event.preventDefault();
      this.available = false;
      this.deactivate();
    });

    this.available = true;
  }

  isActive() {
    return this.available && this.active;
  }

  syncSize() {
    if (!this.available) return false;
    const width = this.image.clientWidth || this.image.offsetWidth;
    const height = this.image.clientHeight || this.image.offsetHeight;
    if (!width || !height) return false;

    // プレビュー等、親要素ではなく img 自身に scale/translate が付くケースを同期
    if (this.image.id === 'avatar-settings-image') {
      this.canvas.style.width = `${width}px`;
      this.canvas.style.height = `${height}px`;
      this.canvas.style.scale = this.image.style.scale || '';
      this.canvas.style.translate = this.image.style.translate || '';
    }

    // 目元拡大中は縮小表示のスクリーンショットを引き伸ばさない。
    const dpr = this.onDraw ? Math.max(1, this.image.naturalWidth / width) : Math.min(window.devicePixelRatio || 1, 2);
    const scale = Math.min(1, MAX_CANVAS_DIM / Math.max(width * dpr, height * dpr));
    const targetW = Math.max(1, Math.round(width * dpr * scale));
    const targetH = Math.max(1, Math.round(height * dpr * scale));
    if (this.canvas.width !== targetW || this.canvas.height !== targetH) {
      this.canvas.width = targetW;
      this.canvas.height = targetH;
      this.gl.viewport(0, 0, targetW, targetH);
    }
    return true;
  }

  resetSource() {
    this.deactivate();
    for (const slot of Object.values(this.slots)) {
      slot.token = slot.url = null;
      slot.ready = false;
    }
  }

  loadTexture(slotName, url, decoded = null) {
    const slot = this.slots[slotName];
    if (slot.url === url) return;
    const keep = this.interactive && slotName === 'base' && this.active && slot.ready && Boolean(url);
    slot.url = url || null;
    if (!keep) slot.ready = false;
    const token = slot.token = {};
    if (!url || !this.available) {
      if (slotName === 'base') this.updateVisibility();
      return;
    }
    const upload = img => {
      if (slot.token !== token || !this.available) return;
      const gl = this.gl;
      if (slotName === 'base') {
        const aspect = img.naturalWidth / img.naturalHeight;
        // 同じ構図の静止画のみを同じ呼吸メッシュ上で短く重ねる。
        const blend = keep && this.active && Math.abs(slot.aspect - aspect) < 0.01;
        this.transitionStart = blend ? performance.now() : null;
        if (blend) [slot.tex, this.previousTex] = [this.previousTex, slot.tex];
        slot.aspect = aspect;
      }
      gl.bindTexture(gl.TEXTURE_2D, slot.tex);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
      slot.ready = true;
    };
    if (decoded?.complete && decoded.naturalWidth && decoded.src === url) {
      upload(decoded);
      return;
    }
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.src = url;
    img.decode().then(() => {
      if (slot.token !== token || !this.available) return;
      upload(img);
      this.updateVisibility();
      if (this.active) this.draw(performance.now());
    }).catch(() => {
      if (slot.token === token && slotName === 'base') {
        slot.ready = false;
        this.updateVisibility();
      }
    });
  }

  updateVisibility() {
    const show = this.available && this.enabled && this.slots.base.ready && this.syncSize();
    this.active = Boolean(show);
    this.canvas.hidden = !this.active;
    if (this.active) {
      this.image.setAttribute('data-webgl-active', '');
      if (!this.animation) this.startLoop();
    } else {
      this.image.removeAttribute('data-webgl-active');
      if (this.animation) {
        cancelAnimationFrame(this.animation);
        this.animation = 0;
      }
    }
  }

  clearSceneryParallax() {
    if (!this.scenery) return;
    this.scenery.style.removeProperty('--avatar-parallax-x');
    this.scenery.style.removeProperty('--avatar-parallax-y');
    this.scenery.style.removeProperty('--avatar-parallax-scale');
  }

  deactivate() {
    this.transitionStart = null;
    this.enabled = false;
    this.active = false;
    this.canvas.hidden = true;
    this.image.removeAttribute('data-webgl-active');
    this.clearSceneryParallax();
    this.lastDraw = 0;
    if (this.animation) {
      cancelAnimationFrame(this.animation);
      this.animation = 0;
    }
  }

  setBlinkProgress(progress) {
    this.blink = Math.max(0, Math.min(1, Number(progress) || 0));
    if (this.active) this.draw(performance.now());
  }

  sync(settings, enabled, extras = {}) {
    this.settings = settings;
    const hasInteractiveMotion = this.interactive && ((settings?.parallax ?? 45) > 0 || (settings?.parallax_y ?? 25) > 0 || (settings?.depth ?? 55) > 0 || (settings?.depth_y ?? 15) > 0);
    this.enabled = Boolean(enabled) && this.available && (settings?.mode !== 'off' || hasInteractiveMotion || extras.gazeEyes);
    this.gazeEyes = extras.gazeEyes;
    if (this.gazeEyes) this.gazeSettings = extras.gazeSettings || defaultGazeSettings();
    this.gazeTarget = extras.gaze || 0;
    this.halfAt = extras.halfAt || 0.5;
    if (!this.gazeEyes || this.slots.base.url !== extras.baseUrl || !this.enabled) this.gaze = 0;
    if (!this.enabled) {
      this.deactivate();
      return;
    }
    if ('expression' in extras) this.expression = extras.expression || 'idle';
    if ('blinkProgress' in extras) this.blink = Math.max(0, Math.min(1, Number(extras.blinkProgress) || 0));

    const baseUrl = 'baseUrl' in extras ? extras.baseUrl : (this.image.getAttribute('src') || null);
    this.loadTexture('base', baseUrl, extras.decodedBase);
    if ('halfUrl' in extras) this.loadTexture('half', extras.halfUrl);
    if ('closedUrl' in extras) this.loadTexture('closed', extras.closedUrl);
    if ('depthUrl' in extras) this.loadTexture('depth', extras.depthUrl, extras.decodedDepth);

    this.updateVisibility();
    if (this.active) this.draw(performance.now());
  }

  startLoop() {
    if (this.animation || !this.active) return;
    const tick = now => {
      if (!this.active) {
        this.animation = 0;
        return;
      }
      this.draw(now);
      // 拡大プレビューは静止したら描画とGPUからの読み戻しを休止。
      // 次の方向変更やスライダー操作で sync が再開する。
      if (this.onDraw && Math.abs(this.gazeTarget - this.gaze) < .0001) {
        this.animation = 0;
        return;
      }
      this.animation = requestAnimationFrame(tick);
    };
    this.animation = requestAnimationFrame(tick);
  }

  draw(now) {
    if (!this.available || !this.active || !this.slots.base.ready) return;
    if (!this.syncSize()) return;

    const gl = this.gl;
    const settings = this.settings || {};
    const mode = settings.mode === 'region' ? 1 : settings.mode === 'legacy' ? 2 : 0;
    const strength = Math.max(0, Math.min(1, (settings.strength ?? 20) / 100));

    const dt = this.lastDraw ? Math.min(100, Math.max(0, now - this.lastDraw)) : 0;
    this.lastDraw = now;
    const period = this.expression === 'thinking' ? 6400 : 5200;
    this.breathPhase = (this.breathPhase + dt / period) % 1;

    const parallaxX = Math.max(0, Math.min(1, (settings.parallax ?? 45) / 100));
    const parallaxY = Math.max(0, Math.min(1, (settings.parallax_y ?? 25) / 100));
    const parallaxMax = Math.max(parallaxX, parallaxY);
    const depthX = Math.max(0, Math.min(1, (settings.depth ?? 55) / 100));
    const depthY = Math.max(0, Math.min(1, (settings.depth_y ?? 15) / 100));

    // カーソル追従（レイヤー視差パララックス）の指数平滑
    this.look.x += (this.targetLook.x - this.look.x) * 0.07;
    this.look.y += (this.targetLook.y - this.look.y) * 0.07;
    if (this.scenery) {
      this.scenery.style.setProperty('--avatar-parallax-x', `${(-this.look.x * 16 * parallaxX).toFixed(2)}px`);
      this.scenery.style.setProperty('--avatar-parallax-y', `${(-this.look.y * 11 * parallaxY).toFixed(2)}px`);
      this.scenery.style.setProperty('--avatar-parallax-scale', (1 + 0.06 * parallaxMax).toFixed(4));
    }

    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.useProgram(this.program);

    gl.uniform1i(this.uniforms.breathMode, mode);
    gl.uniform1f(this.uniforms.breath, breathCurve(this.breathPhase));
    gl.uniform2f(this.uniforms.breathCenter, (settings.x ?? 50) / 100, (settings.y ?? 66) / 100);
    gl.uniform2f(this.uniforms.breathRadius, Math.max(0.05, (settings.width ?? 40) / 200), Math.max(0.05, (settings.height ?? 25) / 200));
    gl.uniform1f(this.uniforms.breathStrength, mode === 1 ? strength : Math.max(0.25, strength));
    gl.uniform2f(this.uniforms.look, this.interactive ? this.look.x * parallaxX * 1.6 : 0, this.interactive ? this.look.y * parallaxY * 1.6 : 0);
    gl.uniform1f(this.uniforms.parallaxScale, this.interactive && parallaxMax > 0 ? 1 + 0.022 * parallaxMax : 1.0);

    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.slots.base.tex);
    gl.uniform1i(this.uniforms.baseTex, 0);

    gl.activeTexture(gl.TEXTURE4);
    gl.bindTexture(gl.TEXTURE_2D, this.previousTex);
    gl.uniform1i(this.uniforms.previousTex, 4);
    const t = this.transitionStart === null ? 1 : Math.max(0, Math.min(1, (now - this.transitionStart) / 200));
    gl.uniform1f(this.uniforms.transition, t * t * (3 - 2 * t));
    if (t >= 1) this.transitionStart = null;

    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, this.slots.half.tex);
    gl.uniform1i(this.uniforms.halfTex, 1);

    gl.activeTexture(gl.TEXTURE2);
    gl.bindTexture(gl.TEXTURE_2D, this.slots.closed.tex);
    gl.uniform1i(this.uniforms.closedTex, 2);

    gl.activeTexture(gl.TEXTURE3);
    gl.bindTexture(gl.TEXTURE_2D, this.slots.depth.tex);
    gl.uniform1i(this.uniforms.depthTex, 3);

    gl.uniform1f(this.uniforms.hasHalf, this.slots.half.ready ? 1.0 : 0.0);
    gl.uniform1f(this.uniforms.hasClosed, this.slots.closed.ready ? 1.0 : 0.0);
    gl.uniform1f(this.uniforms.hasDepth, this.slots.depth.ready ? 1.0 : 0.0);
    gl.uniform1f(this.uniforms.blink, this.blink);
    gl.uniform1f(this.uniforms.halfAt, this.halfAt || 0.5);
    this.gaze += (this.gazeTarget - this.gaze) * (1 - Math.exp(-dt / 27));
    if (this.gazeEyes) {
      const [a,b] = this.gazeEyes;
      gl.uniform4f(this.uniforms.eyeA,a.x,a.y,a.width,a.height);
      gl.uniform4f(this.uniforms.eyeB,b.x,b.y,b.width,b.height);
      const {amount,softness,irises:[left,right]} = this.gazeSettings;
      gl.uniform4f(this.uniforms.irisA,left.x/100,left.y/100,left.width/100,left.height/100);
      gl.uniform4f(this.uniforms.irisB,right.x/100,right.y/100,right.width/100,right.height/100);
      gl.uniform2f(this.uniforms.gazeTuning,amount/100,softness/100);
    }
    gl.uniform1f(this.uniforms.gaze, this.gaze);
    gl.uniform2f(this.uniforms.depthStrength, this.interactive ? 0.075 * depthX : 0.0, this.interactive ? 0.075 * depthY : 0.0);
    gl.uniform2f(this.uniforms.fragLook, this.interactive ? this.look.x : 0, this.interactive ? this.look.y : 0);

    gl.drawElements(gl.TRIANGLES, this.buffers.count, gl.UNSIGNED_SHORT, 0);
    this.onDraw?.(this.canvas);
  }
}
