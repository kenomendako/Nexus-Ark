// 編集座標はプレビューの表示サイズや移動と独立した元画像の画素単位。
export class AvatarCutoutBrush {
  constructor(canvas, original, result, changed) {
    Object.assign(this, {canvas, original, result, changed});
    this.strokes = [];
    this.active = null;
    canvas.width = result.naturalWidth;
    canvas.height = result.naturalHeight;
    this.ctx = canvas.getContext('2d');
    this.scratch = document.createElement('canvas');
    this.reset();
  }

  reset() {
    this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    this.ctx.drawImage(this.result, 0, 0);
  }

  point(event) {
    const rect = this.canvas.getBoundingClientRect();
    return {
      x:(event.clientX - rect.left) * this.canvas.width / rect.width,
      y:(event.clientY - rect.top) * this.canvas.height / rect.height,
    };
  }

  start(event, mode, percent, strength) {
    if (!event.isPrimary || event.button !== 0 || this.active) return;
    const point = this.point(event);
    const width = Math.max(1, Math.min(this.canvas.width, this.canvas.height) * percent / 100);
    const stroke = {mode, width, strength:strength / 100, points:[point]};
    this.active = {id:event.pointerId, stroke};
    const baseline = document.createElement('canvas');
    baseline.width = this.canvas.width;
    baseline.height = this.canvas.height;
    baseline.getContext('2d').drawImage(this.canvas, 0, 0);
    this.active.baseline = baseline;
    this.active.path = new Path2D();
    this.active.path.moveTo(point.x, point.y);
    this.strokes.push(stroke);
    this.canvas.setPointerCapture(event.pointerId);
    this.paint(stroke, point, point);
    this.changed();
  }

  move(event) {
    if (this.active?.id !== event.pointerId) return;
    const {stroke} = this.active;
    const from = stroke.points.at(-1);
    const to = this.point(event);
    stroke.points.push(to);
    stroke.moved ||= from.x !== to.x || from.y !== to.y;
    this.active.path?.lineTo(to.x, to.y);
    this.paint(stroke, from, to);
  }

  finish(event) {
    if (this.active?.id !== event.pointerId) return;
    this.active = null;
    this.changed();
  }

  bounds(stroke, points) {
    const margin = stroke.width / 2 + 2;
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const point of points) {
      minX = Math.min(minX, point.x);
      minY = Math.min(minY, point.y);
      maxX = Math.max(maxX, point.x);
      maxY = Math.max(maxY, point.y);
    }
    const x = Math.max(0, Math.floor(minX - margin));
    const y = Math.max(0, Math.floor(minY - margin));
    return {
      x, y,
      width:Math.min(this.canvas.width, Math.ceil(maxX + margin)) - x,
      height:Math.min(this.canvas.height, Math.ceil(maxY + margin)) - y,
    };
  }

  paint(stroke, from, to) {
    const bounds = this.bounds(stroke, [from, to]);
    const {x, y, width, height} = bounds;
    if (width <= 0 || height <= 0) return;
    const ctx = this.ctx;
    ctx.save();
    ctx.beginPath();
    ctx.rect(x, y, width, height);
    ctx.clip();
    // ひと筆の開始時点から、累積した軌跡を一度だけ適用する。
    ctx.clearRect(x, y, width, height);
    ctx.drawImage(this.active.baseline, x, y, width, height, x, y, width, height);
    this.apply(stroke, this.active.path, bounds);
    ctx.restore();
  }

  drawPath(ctx, stroke, path) {
    ctx.lineWidth = stroke.width;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    if (stroke.moved) {
      ctx.stroke(path);
    } else {
      const [start] = stroke.points;
      ctx.beginPath();
      ctx.arc(start.x, start.y, stroke.width / 2, 0, 2 * Math.PI);
      ctx.fill();
    }
  }

  apply(stroke, path, {x, y, width, height}) {
    if (width <= 0 || height <= 0) return;
    const ctx = this.ctx;
    ctx.save();
    ctx.globalCompositeOperation = 'destination-out';
    ctx.globalAlpha = stroke.strength;
    this.drawPath(ctx, stroke, path);
    if (stroke.mode === 'restore') {
      this.scratch.width = width;
      this.scratch.height = height;
      const scratch = this.scratch.getContext('2d');
      scratch.translate(-x, -y);
      this.drawPath(scratch, stroke, path);
      scratch.globalCompositeOperation = 'source-in';
      scratch.drawImage(this.original, 0, 0);
      // 現在の画素と元画像の画素を、ブラシの強さで補間する。
      ctx.globalCompositeOperation = 'lighter';
      ctx.drawImage(this.scratch, x, y);
    }
    ctx.restore();
  }

  undo() {
    if (this.active || !this.strokes.length) return;
    this.strokes.pop();
    this.reset();
    for (const stroke of this.strokes) {
      const [start, ...rest] = stroke.points;
      const path = new Path2D();
      path.moveTo(start.x, start.y);
      for (const point of rest) path.lineTo(point.x, point.y);
      this.apply(stroke, path, this.bounds(stroke, stroke.points));
    }
    this.changed();
  }

  png() {
    return new Promise((resolve, reject) => this.canvas.toBlob(blob => {
      if (blob) resolve(blob);
      else reject(new Error('PNG export failed'));
    }, 'image/png'));
  }
}
