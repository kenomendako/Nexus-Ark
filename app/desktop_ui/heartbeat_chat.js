import {randomUUID, sha256Hex} from './crypto_compat.js';
import {HeartbeatGame, TopicDeck, readDeck, sample} from './heartbeat_game.js';
import {HeartbeatSerial} from './heartbeat_serial.js';

function node(tag, label, className='') {
  const item=document.createElement(tag);
  item.className=className;
  item.textContent=label;
  return item;
}

const graphemes=new Intl.Segmenter('ja',{granularity:'grapheme'});
const VOICE_MS=30;

function voiceText(body,interval) {
  const text=node('div','','message-text heartbeat-voice');
  text.style.setProperty('--char-time',interval+'ms');
  let index=0;
  for (const {segment} of graphemes.segment(body)) {
    if (segment==='\n') {
      text.append(segment);
      continue;
    }
    const letter=node('span',segment);
    letter.style.setProperty('--char-index',index++);
    text.append(letter);
  }
  return text;
}

function button(label, action) {
  const b=node('button',label,'secondary-button');
  b.type='button';
  b.onclick=action;
  return b;
}

function titleBlock() {
  const header=node('header','','heartbeat-cover');
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 300 32');
  svg.setAttribute('aria-hidden','true');
  const path=document.createElementNS(svg.namespaceURI,'path');
  path.setAttribute('d','M1 17H112Q118 17 122 13T132 17H140L145 23L151 2L157 30L163 17H172Q179 6 188 17H299');
  svg.append(path);
  header.append(node('div','HEAR MY LIES.','heartbeat-title'),svg,
    node('p','二つの話と、ひとつの嘘。手の中の鼓動から見破ってください。'));
  return header;
}

// ルーム名・会話・認証情報は送らず、保存済みの絵だけを同じ構図に変換する。
async function watchFace(api, room, custom) {
  if (!custom) return {custom,frames:{idle:await compose()}};
  const saved=await api.avatarAnimation(room);
  if (saved.room_id!==room || saved.idle_source!=='custom' || !saved.idle) {
    throw new Error('専用の待機画像を保存するか、画像のチェックを外してください。');
  }
  const frames={};
  for (const slot of ['idle','grip']) {
    if (slot==='grip' && !saved.grip) continue;
    const blob=await api.avatarAnimationImage(room,slot,saved.revision);
    const hash=await sha256Hex(await blob.arrayBuffer());
    if (hash!==saved[slot]) {
      throw new Error('画像が更新されました。もう一度接続してください。');
    }
    frames[slot]=await compose(blob,saved.framing);
  }
  const blink=await api.avatarBlink(room,'stopwatch','idle');
  if (blink.saved && blink.room_id===room && blink.assignment_revision===saved.revision &&
      blink.source?.kind==='custom' && blink.source.slot==='idle' &&
      blink.source.version===saved.idle && blink.source.sha256===saved.idle) {
    for (const frame of blink.half_saved ? ['half','closed'] : ['closed']) {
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

export function mountHeartbeat({api, selected, available, speakerName, present}) {
  const launch=document.getElementById('heartbeat-open');
  const panel=document.getElementById('heartbeat-chat');
  const conversation=panel.closest('.conversation-panel');
  const visual=document.getElementById('visual-panel');
  const list=node('div','','messages heartbeat-lines');
  list.setAttribute('aria-live','polite');
  const bar=node('div','','heartbeat-bar');
  const actions=node('div','','heartbeat-actions');
  const label=node('span','');
  const reset=button('リセット',()=>resetRound());
  const exit=button('終了',()=>{
    if (game && !game.simulated && !window.confirm('鼓動ゲームを終了しますか？選択したお題と設定を破棄し、通常会話に戻ります。')) return;
    close();
  });
  exit.className='text-button heartbeat-exit';
  const notice=node('p','','heartbeat-notice');
  notice.setAttribute('role','status');
  const controls=node('div','','heartbeat-setup');
  const file=node('input','');
  file.type='file';
  file.accept='.json,application/json';
  const fileLabel=node('label','お題ファイル（任意）');
  fileLabel.append(file);
  const sampleStatus='現在：仮のお題（本番用JSONを選んでください）';
  const fileStatus=node('p',sampleStatus,'heartbeat-file-status');
  fileStatus.setAttribute('role','status');
  const idle=node('input','');
  idle.type='checkbox';
  const imageLabel=node('label','');
  imageLabel.append(idle,' StopWatch専用の待機画像を端末に送る');
  const hand=node('input','');
  hand.type='checkbox';
  const handLabel=node('label','');
  handLabel.append(hand,' 待機中の通常握手を有効にする');
  const live=node('input','');
  live.type='checkbox';
  const liveLabel=node('label','');
  liveLabel.append(live,' 結果のひと言と握手のお誘いを本人に任せる');
  const simulate=button('PCで練習',()=>begin(true));
  const connect=button('StopWatchを接続',()=>begin(false));
  const back=button('設定へ',()=>setup());
  bar.append(label,reset,back,exit);
  connect.className='primary-button';
  const presetStatus=node('span','','heartbeat-preset-status');
  presetStatus.setAttribute('role','status');
  const preset=button('本番設定を適用',()=>{
    idle.checked=live.checked=true;
    hand.checked=false;
    presetStatus.textContent='本番設定を適用済み';
  });
  for (const option of [idle,live,hand]) {
    option.onchange=()=>{ presetStatus.textContent=''; };
  }
  const details=node('details','');
  details.append(node('summary','詳細・注意事項'),
    node('p','1問または最大30問のJSONを選べます。複数問は一巡するまで重複しません。選ばない場合は、架空の練習問題を使います。台詞と選択は会話に保存されません。'),
    node('p','待機画像：保存済みの瞬き・握手時の絵も使用。'),
    node('p','結果のひと言と握手のお誘い：PC練習も含め、ルームのシステムプロンプト・表情候補・今回のお題・その背景の思い出（あれば）・正解・回答・聴き直し回数を応答モデルに送信。コアメモリの送信設定がオンなら、その全文も送ります。外部送信・料金が発生する場合があります。'),
    node('p','通常のUSBブリッジを閉じ、C152のポートを選んでください。'),
    handLabel,node('p','通常握手：操作はルームに記録され、共通設定によりGoogleに判断を依頼します。'));
  controls.append(node('h2','HEAR MY LIES.'),fileLabel,fileStatus,preset,presetStatus,
    imageLabel,liveLabel,details,connect,simulate);
  const context=node('header','','heartbeat-context');
  const intro=node('div','','heartbeat-intro');
  const steps=node('ol','','heartbeat-steps');
  for (const text of ['Aを聴く','Bを聴く','嘘を選ぶ']) steps.append(node('li',text));
  context.append(intro,steps);
  panel.append(bar,controls,notice,context,list,actions);

  let room=null, link=null, game=null, ticket=0;
  let deck=new TopicDeck();
  let loading=false;
  const current=id=>room!==null && room===selected() && id===ticket;
  function stop() {
    ++ticket;
    game?.close();
    present(null);
    game=null;
    const old=link;
    link=null;
    void old?.close();
    context.hidden=true;
    intro.textContent='';
    list.replaceChildren();
    actions.replaceChildren();
  }

  function close() {
    if (room===null) return;
    stop();
    room=null;
    panel.hidden=true;
    delete document.body.dataset.heartbeat;
    visual.inert=false;
    file.value='';
    fileStatus.textContent=sampleStatus;
    presetStatus.textContent='';
    details.open=false;
    deck=new TopicDeck();
    idle.checked=hand.checked=live.checked=false;
    notice.textContent='';
    label.textContent='';
    loading=false;
    launch.hidden=!available();
    if (!launch.hidden) launch.focus();
  }

  function setup(message='') {
    stop();
    controls.hidden=false;
    list.hidden=actions.hidden=reset.hidden=back.hidden=true;
    label.textContent=document.getElementById('conversation-name').textContent;
    notice.textContent=message;
    simulate.disabled=connect.disabled=loading;
  }

  file.onchange=async()=>{
    const input=file.files[0];
    const id=++ticket;
    deck=new TopicDeck();
    loading=true;
    notice.textContent='';
    fileStatus.textContent='読み込み中…';
    simulate.disabled=connect.disabled=true;
    try {
      if (input && input.size>128*1024) throw new Error();
      const loaded=input ? readDeck(await input.text(),input.size) : new TopicDeck();
      if (!current(id)) return;
      deck=loaded;
      const extra=deck.goodbyes ? '・別れの挨拶あり' : '';
      fileStatus.textContent=input ? '読み込み済み：全'+deck.topics.length+'問'+extra+'（'+input.name+'）' : sampleStatus;
    } catch {
      if (!current(id)) return;
      file.value='';
      fileStatus.textContent=sampleStatus;
      notice.textContent='お題を読み込めません。形式を確認してください。現在は練習問題です。';
    } finally {
      if (current(id)) loading=simulate.disabled=connect.disabled=false;
    }
  };

  function row(who,body,style='system',interval=0) {
    const article=node('article','','message '+style);
    const content=node('div','','message-content');
    const bubble=node('div','','message-bubble');
    bubble.append(interval ? voiceText(body,interval) : node('div',body,'message-text'));
    content.append(node('div',who,'message-meta'),bubble);
    article.append(content);
    list.append(article);
    return article;
  }

  function answerGuide(g) {
    const guide=node('section','','heartbeat-guide');
    guide.append(node('h3','嘘はどちら？'));
    if (g.canReplay) {
      const hint=node('div','','heartbeat-replay');
      hint.append(node('strong','↻ もう一度聴く'),
        node('span',g.simulated ? '「聴き直す」で A から再生' : '手のひらの印を長押し'));
      guide.append(hint);
    }
    const answer=node('div','','heartbeat-choices');
    answer.append(node('strong','嘘を選ぶ'));
    for (const [side,color] of [['A','黄色'],['B','青']]) {
      const option=node('span',color+'ボタンで '+side);
      option.dataset.side=side;
      answer.append(option);
    }
    guide.append(answer);
    list.append(guide);
  }

  function render(g) {
    const phase=g.stage;
    const step={armed:0,play_A:0,next:1,play_B:1,answer:2}[phase];
    context.hidden=step===undefined;
    if (!context.hidden) {
      // 聴き直し非対応機の開始案内では、話者付きの導入をそのまま使う。
      intro.hidden=phase==='armed' && !g.canReplay;
      intro.textContent=intro.hidden ? '' : g.topic.intro;
      Array.from(steps.children).forEach((item,i)=>item.setAttribute('aria-current',i===step ? 'step' : 'false'));
    }
    const invitation='……もし迷ったら、何度でも私の鼓動に指を当てて聴いてみるといい。';
    list.dataset.phase=phase;
    actions.hidden=!g.simulated && phase!=='goodbye' && !(phase==='invited' && g.linger);
    const reacting=['reaction','revealed','invited','accepted','farewell'].includes(phase);
    present(phase==='goodbye' ? 'joy' : phase==='thinking' ? 'thinking' : reacting ? g.reaction?.expression || 'idle' : null,
      phase==='invited' ? 'pending' : phase==='accepted' ? 'returned' : null);
    list.replaceChildren();
    actions.replaceChildren();
    const act=(title,stage,choice)=>actions.append(button(title,()=>g.event({
      round:stage==='start' ? randomUUID() : g.round,stage,choice,
      cycle:stage==='replay' ? g.cycle+1 : g.cycle
    })));
    const system=body=>row('システム',body);
    const speaker=speakerName?.(room) || document.getElementById('conversation-name').textContent;
    if (g.stage==='idle') {
      list.append(titleBlock());
      row(speaker,g.topic.intro,'assistant',VOICE_MS);
      if (g.expo) {
        system('🟡 黄色のボタンでゲーム開始'+
          (g.hand ? '\n手のひらの印を長押しすると握手を申し込めます。' : ''));
      } else system(g.simulated ? 'AとBの話を聞いて、嘘を選んでください。' : '手の印を長押しして、二つの鼓動から嘘を見破ってください。');
      if (g.simulated) act('長押しで開始を再現','start');
    } else if (phase==='goodbye') {
      const line=deck.nextGoodbye(g.shookHands);
      const goodbye=row(speaker,line,'assistant',VOICE_MS);
      const duration=goodbye.querySelector('.heartbeat-voice').childElementCount*VOICE_MS;
      system('体験はこれで終了です。ありがとうございました。')
        .style.setProperty('--closing-delay',(duration+400)+'ms');
      const round=g.round;
      actions.append(button('次の方へ',()=>g.dismiss(round)));
    } else if (g.stage==='armed') {
      row(speaker,g.canReplay ? invitation : g.topic.intro,'assistant',g.canReplay ? VOICE_MS : 0);
      system('手のひらの印を長押しして、A の鼓動を感じてください。');
    } else if (g.stage==='hand') {
      system('手を差し出しました。返事を待っています。');
    } else if (g.stage==='hand_result') {
      system({returned:'手を握り返してくれました。',declined:'今回は握り返しませんでした。',
        off:'握り返しの判断がオフです。',undetermined:'握手の結果を確認できませんでした。'}[g.handResult]);
    } else if (g.stage==='result' || phase==='thinking' || reacting) {
      if (phase==='thinking') {
        row('あなたが選んだ '+g.choice,g.lines[g.choice],'user');
        system(speaker+'が考えています…').classList.add('heartbeat-thinking');
      } else {
        // 遅い応答や旧端末でも、発表の少なくとも300ms前に全文を見せる。
        const pace=phase==='reaction' ? Math.min(VOICE_MS,(g.reactionMs-300)/g.comment.length) : 0;
        row(speaker,g.comment,'assistant',pace);
        if (phase!=='reaction') {
          const verdict=system((g.choice===g.lie ? '正解！' : '残念！')+'　嘘は '+g.lie+' でした。');
          const summary=node('div','','heartbeat-summary');
          for (const side of ['A','B']) {
            const lie=side===g.lie;
            summary.append(node('strong',side+'　'+(lie ? '嘘' : '本当'),lie ? 'heartbeat-lie' : ''));
          }
          verdict.querySelector('.message-bubble').append(summary);
        }
        if (phase==='invited' || phase==='accepted') {
          const line=g.reaction?.invitation?.trim() || (g.linger ? deck.invitation : '');
          if (line) {
            const invite=row(speaker,line,'assistant',phase==='invited' ? VOICE_MS : 0);
            invite.querySelector('.message-text').style.whiteSpace='pre-line';
          }
        }
        if (phase==='invited') {
          system(speaker+'が手を差し出しています。よければ手の印を長押ししてください。');
          if (g.simulated) act('握手に応じる','accepted');
          if (g.linger) {
            const round=g.round;
            actions.append(button('握手せずに終える',()=>g.skipInvitation(round)));
          }
        } else if (phase==='accepted') system('握手を交わしました。');
      }
    } else {
      const beforeB=['play_A','next'].includes(g.stage);
      if (g.simulated && !g.cycle && phase==='play_A') row(speaker,invitation,'assistant heartbeat-invite',VOICE_MS);
      if (g.cycle===1 && beforeB) {
        row(speaker,'……おや、迷っているのかい？　いいよ。もう一度、私の鼓動を聴いてごらん。','assistant heartbeat-invite',
          phase==='play_A' ? VOICE_MS : 0);
      }
      for (const side of ['A','B']) {
        if (side==='B' && beforeB && !g.cycle) continue;
        const firstPlay=!g.cycle && phase==='play_'+side;
        const item=row((side==='A' ? '🟡 A　' : '🔵 B　')+speaker,g.lines[side],'assistant',firstPlay ? 15 : 0);
        item.dataset.side=side;
        if (phase==='play_'+side) {
          item.setAttribute('aria-current','true');
          const progress=node('div','','heartbeat-progress');
          progress.style.setProperty('--play-time',g.playMs+'ms');
          item.querySelector('.message-bubble').append(progress);
        }
      }
      if (g.stage==='next') {
        system(g.simulated ? '次に、Bの話を聞いてください。' : '指を離して、もう一度手の印に触れてください。');
        if (g.simulated) act('Bへ','next');
      } else if (g.stage==='answer') {
        answerGuide(g);
        if (g.simulated) {
          act('黄色 A','answer','A');
          act('青 B','answer','B');
          act('聴き直す','replay');
        }
      } else {
        system(g.stage==='play_A' ? 'A の鼓動' : 'B の鼓動');
      }
    }
    list.scrollTop=list.scrollHeight;
    const active=list.querySelector('[aria-current="true"]');
    if (active) {
      const top=active.getBoundingClientRect().top-list.getBoundingClientRect().top;
      if (top<0) list.scrollTop+=top-12;
    }
  }

  function resetRound() {
    if (game?.simulated) game.idle();
    else setup('実機も待機に戻すため、再度接続してください。');
  }

  async function begin(simulated) {
    if (!room || loading || room!==selected()) return;
    const id=++ticket;
    const failed=error=>{
      if (!current(id)) return;
      setup(error.name==='NotFoundError' ? '端末選択をキャンセルしました。' :
        error.name==='Error' ? error.message : '接続できません。USB、画像設定、他の接続を確認してください。');
    };
    controls.hidden=true;
    back.hidden=false;
    try {
      if (!simulated) {
        if (!navigator.serial) throw new Error('USB接続にはPC版ChromeまたはEdgeでlocalhostを開いてください。');
        notice.textContent='C152を選択してください。';
        const port=await navigator.serial.requestPort();
        if (!current(id)) return;
        notice.textContent='待機画像を準備しています…';
        const images=await watchFace(api,room,idle.checked);
        if (!current(id)) return;
        link=new HeartbeatSerial(port,m=>{ if (current(id)) game?.event(m); },failed,
          message=>{ if (current(id)) notice.textContent=message; });
        notice.textContent='StopWatchに転送しています…';
        await link.connect(images,hand.checked,live.checked);
        if (!current(id)) return;
      }
      notice.textContent=link && !link.expo ? '従来版の操作です。待機中の握手と呼吸・瞬きは使えません。' : '';
      if (link && !link.playMs) notice.textContent+=' この端末の鼓動は従来の2.4秒です。';
      if (link && !link.reveal) notice.textContent+=' この端末は回答直後に正誤が表示されます。';
      if (live.checked && link && !link.finale) notice.textContent+=' この端末では結果は固定の台詞です。';
      const size=deck.topics.length;
      const mode=deck.topics[0]===sample ? '仮のお題' : size===1 ? '固定1問' : '全'+size+'問・シャッフル';
      label.textContent=(simulated ? 'PC練習・振動なし' : 'StopWatch')+' ／ '+mode;
      list.hidden=reset.hidden=false;
      game=new HeartbeatGame({deck,render,simulated,onFailure:failed,expo:!!link?.expo,replay:!!link?.replay,reveal:!!link?.reveal,linger:!!link?.linger,goodbye:!!link?.goodbye,playMs:link?.playMs,
        finale:live.checked && (simulated || link?.finale) ? {api,room,current:()=>current(id)} : null,
        hand:link?.handshake ? {api,room,current:()=>current(id)} : null,
        send:frame=>{if (!simulated && current(id)) link.send(frame,frame.type==='game_state').catch(failed);}});
    } catch (error) { failed(error); }
  }

  launch.onclick=()=>{
    if (!available() || !selected() || room!==null) return;
    room=selected();
    launch.hidden=true;
    document.body.dataset.heartbeat='on';
    visual.inert=true;
    panel.hidden=false;
    setup();
    file.focus();
  };
  for (const event of ['dragenter','dragover','drop']) {
    conversation.addEventListener(event,e=>{
      if (room!==null) { e.stopPropagation(); e.preventDefault(); }
    },true);
  }
  window.addEventListener('pagehide',close);
  return {
    close,
    sync() {
      if (room!==null && selected()!==room) close();
      launch.hidden=!available() || room!==null;
    },
    get active() { return room!==null; },
  };
}
