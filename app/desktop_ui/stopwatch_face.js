import {sha256Hex} from './crypto_compat.js';

// ルーム名・会話・認証情報は送らず、保存済みの絵だけを同じ構図に変換する。
export async function watchFace(api, room, custom, {grip=true, blink:useBlink=true, current=()=>true}={}) {
  if (!custom) return {custom,frames:{idle:await compose()}};
  const saved=await api.avatarAnimation(room);
  if (saved.room_id!==room || saved.idle_source!=='custom' || !saved.idle) {
    throw new Error('専用の待機画像を保存するか、画像のチェックを外してください。');
  }
  const frames={};
  for (const slot of ['idle','grip']) {
    if (!current()) throw new Error('接続が変わりました。');
    if (slot==='grip' && (!grip || !saved.grip)) continue;
    const blob=await api.avatarAnimationImage(room,slot,saved.revision);
    const hash=await sha256Hex(await blob.arrayBuffer());
    if (hash!==saved[slot]) {
      throw new Error('画像が更新されました。もう一度接続してください。');
    }
    frames[slot]=await compose(blob,saved.framing);
  }
  if (!useBlink || !current()) return {custom,frames};
  const blink=await api.avatarBlink(room,'stopwatch','idle');
  if (blink.saved && blink.room_id===room && blink.assignment_revision===saved.revision &&
      blink.source?.kind==='custom' && blink.source.slot==='idle' &&
      blink.source.version===saved.idle && blink.source.sha256===saved.idle) {
    for (const frame of blink.half_saved ? ['half','closed'] : ['closed']) {
      if (!current()) throw new Error('接続が変わりました。');
      const blob=await api.avatarBlinkImage(room,blink.revision,frame,'stopwatch','idle');
      frames[frame]=await compose(blob,saved.framing);
    }
  }
  return {custom,frames};
}

async function compose(blob,framing) {
  const canvas=document.createElement('canvas');
  canvas.width=canvas.height=466;
  const ctx=canvas.getContext('2d');
  ctx.fillStyle='#110e19';
  ctx.fillRect(0,0,466,466);
  if (blob) {
    const image=await createImageBitmap(blob);
    const {fit,zoom=100,x=0,y=0}=framing || {};
    const scale=zoom/100*(fit==='cover' ? 466/Math.min(image.width,image.height) : 408/Math.max(image.width,image.height));
    const w=image.width*scale, h=image.height*scale;
    ctx.drawImage(image,233+x*4.66-w/2,233+y*4.66-h/2,w,h);
    image.close();
  } else {
    ctx.textAlign='center';
    ctx.fillStyle='#f0cc89';
    ctx.font='bold 32px Georgia, serif';
    ctx.fillText('NEXUS ARK',233,196);
    ctx.lineWidth=5;
    ctx.strokeStyle='#ff7468';
    ctx.beginPath();
    for (const [x,y] of [[76,241],[163,241],[184,222],[203,256],[224,193],[248,284],[265,241],[391,241]]) ctx.lineTo(x,y);
    ctx.stroke();
    ctx.font='22px Georgia, serif';
    ctx.fillText('HEAR MY LIES.',233,320);
  }
  const jpeg=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',0.86));
  return new Uint8Array(await jpeg.arrayBuffer());
}
