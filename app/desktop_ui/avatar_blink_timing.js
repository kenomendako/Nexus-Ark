const CLOSE_MS = 85;
const HOLD_MS = 60;
const OPEN_MS = 120;
export const TOTAL_BLINK_MS = CLOSE_MS + HOLD_MS + OPEN_MS;

export function blinkProgressAt(elapsed) {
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

export function blinkFrames(closed, half) {
  return half
    ? [['half', half, 42], ['closed', closed, 72], ['half', half, 78]]
    : [['closed', closed, 150]];
}

export function blinkFrameAt(progress, half) {
  let frame = null;
  if (half) {
    if (progress >= 0.85) frame = 'closed';
    else if (progress >= 0.2) frame = 'half';
  } else if (progress >= 0.5) {
    frame = 'closed';
  }
  return frame;
}
