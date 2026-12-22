import {randomUUID, canGenerateUUID, sha256Hex} from './crypto_compat.js';
import './user_guide.js';
import {LiteUpdateSettings} from './lite_update_settings.js';
import {ChatBackupSettings} from './chat_backup_settings.js';
import {SystemSettings, projectLinks} from './system_settings.js';
import {SystemExtrasView} from './system_extras.js';
import {IntegrationsSettingsView} from './integrations_settings.js';
import {MemoryContextView} from './memory_context.js';
import {ConversationVoiceView} from './conversation_voice.js';
import {PastAttachmentsDialog,UserImageGenDialog} from './conversation_extras.js';
import {VoiceIOController} from './voice_io.js';
import {ProviderConnectionsView} from './provider_connections.js';
import {ProviderExtrasView} from './provider_extras.js';
import {GeminiKeysView} from './gemini_keys.js';
import {BlinkMotion,BlinkView} from './avatar_blink.js';
import {AvatarExpressions} from './avatar_expressions.js';
import {AvatarAnimationView} from './avatar_animation.js';
import {splitChatImageDetails} from '/lite/static/chat-image-details.js';
import {ApiError,DesktopApi} from './adapter.js';
import {MessageMutations} from './message_mutations.js';
import {MessageRegeneration} from './message_regeneration.js';
import {RecordsView} from './records.js';
import {AppearanceView} from './appearance.js';
import {ModelSettingsView} from './model_settings.js';
import {ModelExtrasView} from './model_extras.js';
import {RoomControls} from './room_controls.js';
import {RoomManagementView} from './room_management.js';
import {ItemsView} from './items.js';
import {ItemCreation} from './item_creation.js';
import {ClosetView} from './closet.js';
import {ChatMask} from './chat_mask.js';
import {renderChatMarkdown} from './chat_markdown.js';
import {ManagementView} from './management.js';
import {WorldBuilderView} from './world_builder.js';
import {AvatarMotion} from './avatar_motion.js';
import {AvatarTouchJournal,avatarRegionId,avatarRegionName,isCheekStroke,sameAvatarTouch} from './avatar_touch_journal.js';

if (window.isSecureContext && 'serviceWorker' in navigator) {
  navigator.serviceWorker.register('/desktop/service-worker.js', {scope: '/desktop/'})
    .catch(() => {}); // 登録が制限された環境でも通常の画面を使えるようにする。
}
const $ = id => document.getElementById(id);
let bootstrap = null;
const TOKEN_KEY = 'nexusArk.desktop.ownerToken.v1';
function savedToken(storage) {try {return window[storage].getItem(TOKEN_KEY) || '';} catch {return '';}}
let launchCode = null;
if (location.hash.startsWith('#launch=')) {
  launchCode = location.hash.slice(8);
  history.replaceState(history.state, '', location.pathname + location.search);
  try { sessionStorage.removeItem(TOKEN_KEY); } catch {}
}
const auth = new DesktopApi(launchCode === null
  ? savedToken('sessionStorage') || savedToken('localStorage') : '');
async function storagePrefix(token, context = bootstrap.context) {
  const digest = await sha256Hex(new TextEncoder().encode(token));
  return `nexusArk.desktop.v1:${location.origin}:${context}:${digest}:`;
}
let prefix = null;
let storageOK = true;
function read(key, fallback) { if (!prefix) return fallback; try { return JSON.parse(localStorage.getItem(prefix + key)) ?? fallback; } catch { return fallback; } }
function write(key, value) {
  if (!prefix) return false;
  try { localStorage.setItem(prefix + key, JSON.stringify(value)); return true; }
  catch { storageOK = false; return false; }
}
let selected = read('selection', '');
let rooms = [];
const states = new Map();
let composing = false;
let connectionEpoch = 0;
let bootstrapFlight = null;
let refreshFlight = null;
let reconcileAfter = 0;
const historySlow = '履歴の取得に時間がかかっています。自動で再確認します。';
const sendBlockMessages = {lite_travel:'このルームは独立お出かけ中です。帰宅後に送信できます。'};
const touchComposer = matchMedia('(max-width: 820px), (pointer: coarse)');
const messageInput = $('message-input');
const CHAT_FONT_SIZES = ['13','15','17','19','22','25'];
const SEND_KEYS = ['shift-enter','ctrl-enter'];
function preference(key, choices, fallback) {
  try {
    const saved=localStorage.getItem('nexusArk.desktop.ui.'+key);
    if(choices.includes(saved))return saved;
  } catch {}
  return fallback;
}
let sendKey=preference('sendKey',SEND_KEYS,'shift-enter');
let chatFontSize=preference('chatFontSize',CHAT_FONT_SIZES,'15');
function agentDisplayName(room) {
  return room?.agent_display_name?.trim() || room?.display_name || '';
}
function updateSendHint(room = rooms.find(room => room.room_id === selected)) {
  const touch = touchComposer.matches;
  const keys = touch ? 'Enterで改行 · 送信ボタンで送信' :
    `Enterで改行 · ${sendKey==='ctrl-enter'?'Ctrl':'Shift'}＋Enterで送信`;
  const hint = $('send-hint');
  if (hint.textContent !== keys) hint.textContent = keys;
  const name = agentDisplayName(room);
  const placeholder = touch ? (name ? `${name}に話しかける…` : '話しかける…') : keys;
  if (messageInput.placeholder !== placeholder) messageInput.placeholder = placeholder;
}
touchComposer.addEventListener('change',()=>updateSendHint());
updateSendHint();
let drawnRoom = null;
let currentPage='conversation';
let heartbeat=null;
let restoringView=false;
let drawnEpoch = -1;
const scrolls = new Map();
const historyControls=document.createElement('div'); historyControls.id='history-controls';
const olderButton=document.createElement('button'); olderButton.id='load-older'; olderButton.type='button'; olderButton.textContent='過去の会話を読み込む';
const updateHistory=$('update-history');
const historyNotice=document.createElement('span'); historyNotice.id='history-notice'; historyNotice.setAttribute('role','status');
const reloadHistory=document.createElement('button'); reloadHistory.id='reload-history'; reloadHistory.type='button'; reloadHistory.textContent='履歴を再取得'; reloadHistory.hidden=true;
const latestButton=$('jump-latest');
const newReplyButton=text('button','新しい返答','text-button');
newReplyButton.type='button';newReplyButton.hidden=true;
historyControls.append(historyNotice,newReplyButton,reloadHistory); $('chat-viewport').before(historyControls);
$('messages').prepend(olderButton);
const actionToast=document.createElement('div');
actionToast.id='chat-action-toast';
actionToast.setAttribute('role','status');
const actionRecovery=document.createElement('div');
actionRecovery.id='chat-action-recovery';
$('chat-viewport').append(actionRecovery,actionToast);
let actionToastTimer;
function clearActionToast() {
  clearTimeout(actionToastTimer);
  actionToast.textContent='';
}
function notifyMessageAction(room,message) {
  if(room!==selected || drawnEpoch!==connectionEpoch) return;
  clearActionToast();
  actionToast.textContent=message;
  actionToastTimer=setTimeout(clearActionToast,4000);
}
function mountMessageAction(panel,entryId) {
  if(!entryId) {panel.remove();return;}
  const inline=$('messages').querySelector(`article[data-entry-id="${CSS.escape(entryId)}"] .message-content`);
  const parent=inline || actionRecovery;
  if(panel.parentNode!==parent) parent.append(panel);
}
const messageMenu=document.createElement('div'); messageMenu.id='message-menu'; messageMenu.setAttribute('role','menu'); messageMenu.hidden=true;
const copyButton=document.createElement('button'); copyButton.type='button'; copyButton.setAttribute('role','menuitem'); copyButton.textContent='コピー';
const speakButton=document.createElement('button'); speakButton.type='button'; speakButton.setAttribute('role','menuitem'); speakButton.textContent='🔊 読み上げる';
const editButton=document.createElement('button');editButton.type='button';editButton.setAttribute('role','menuitem');editButton.textContent='編集';
const deleteButton=document.createElement('button');deleteButton.type='button';deleteButton.setAttribute('role','menuitem');deleteButton.textContent='削除';
const regenerateButton=document.createElement('button');regenerateButton.type='button';regenerateButton.setAttribute('role','menuitem');regenerateButton.textContent='再生成';
const messageActionHint=document.createElement('small');messageActionHint.className='message-action-hint';
messageMenu.append(copyButton,speakButton,editButton,deleteButton,regenerateButton,messageActionHint); document.body.append(messageMenu);
let menuTarget=null;
const messageActionEnabled=kind=>bootstrap?.message_actions?.[kind]===true;
function closeMessageMenu(returnFocus=false) {
  const target=menuTarget; messageMenu.hidden=true; menuTarget=null;
  target?.button.setAttribute('aria-expanded','false');
  if(returnFocus && target?.button.isConnected) target.button.focus({preventScroll:true});
}
function syncMessageMenu() {
  if(!menuTarget) return;
  const {button,message}=menuTarget;
  const current=button.closest('article')?._message;
  if(!button.isConnected || !current || current.edit_token!==message.edit_token || current.delete_token!==message.delete_token || current.content!==message.content) {
    closeMessageMenu();return;
  }
  copyButton.disabled=!splitChatImageDetails(message.content).body;
  speakButton.disabled=!splitChatImageDetails(message.content).body || !prefix || !selected;
  const blocked=Boolean(state().regenPending);
  editButton.hidden=!messageActionEnabled('edit');
  deleteButton.hidden=!messageActionEnabled('delete');
  regenerateButton.hidden=!messageActionEnabled('regenerate');
  editButton.disabled=blocked || !mutations.canChange(message,'edit');
  deleteButton.disabled=blocked || !mutations.canChange(message,'delete');
  regenerateButton.textContent='再生成';
  regenerateButton.hidden ||= !['user','agent'].includes(message.role);
  regenerateButton.disabled=blocked || !regeneration.canOpenMenu(message);
  const s=state();
  const busy=s.pending || s.busy || s.regenPending || s.mutationPending;
  messageActionHint.textContent=(regenerateButton.hidden || !regenerateButton.disabled) ?
    (!deleteButton.hidden && deleteButton.disabled ? (busy ? '処理結果を確認してから削除できます。' : 'この発言の削除は利用できません。') : '')
    : busy ? '処理結果を確認してから再生成できます。'
    : '表示した発言の再生成を確認できません。履歴を更新してください。';
  messageActionHint.hidden=!messageActionHint.textContent;
}
function positionMessageMenu() {
  if(!menuTarget) return;
  const rect=menuTarget.button.getBoundingClientRect();
  const viewport=$('messages').getBoundingClientRect();
  if(rect.bottom<=viewport.top || rect.top>=viewport.bottom) {
    closeMessageMenu();return;
  }
  messageMenu.style.left=`${Math.max(8,Math.min(innerWidth-messageMenu.offsetWidth-8,rect.left))}px`;
  messageMenu.style.top=`${Math.max(8,Math.min(innerHeight-messageMenu.offsetHeight-8,rect.bottom))}px`;
}
function openMessageMenu(button,message) {
  if(menuTarget?.button===button) {closeMessageMenu(true);return;}
  closeMessageMenu(); menuTarget={button,message,room:selected,epoch:connectionEpoch};
  syncMessageMenu();
  button.setAttribute('aria-expanded','true');messageMenu.hidden=false;
  positionMessageMenu();
  if(menuTarget) (copyButton.disabled ? (speakButton.disabled ? deleteButton : speakButton) : copyButton).focus({preventScroll:true});
}
speakButton.addEventListener('click',()=> {
  const target=menuTarget; if(!target || speakButton.disabled) return;
  closeMessageMenu(true);
  const body=chatMask.plain(splitChatImageDetails(target.message.content).body);
  void voiceIO.speak({text:body, label:'選択した発言'});
});
copyButton.addEventListener('click',async()=> {
  const target=menuTarget; if(!target) return;
  closeMessageMenu(true);
  try {
    if(!navigator.clipboard?.writeText) throw new Error('clipboard unavailable');
    await navigator.clipboard.writeText(chatMask.plain(splitChatImageDetails(target.message.content).body));
    if(target.epoch===connectionEpoch && target.room===selected) notifyMessageAction(target.room,'発言をコピーしました。');
  } catch {
    if(target.epoch===connectionEpoch && target.room===selected) notifyMessageAction(target.room,'コピーできませんでした。本文を選択してコピーしてください。');
  }
});
for(const [button,kind] of [[editButton,'edit'],[deleteButton,'delete']]) button.addEventListener('click',()=> {
  const target=menuTarget;if(!target || button.disabled || !messageActionEnabled(kind)) return;closeMessageMenu();mutations.open(kind,target.message);
});
regenerateButton.addEventListener('click',()=> {
  const target=menuTarget;if(!target || regenerateButton.disabled || !messageActionEnabled('regenerate')) return;closeMessageMenu();void regeneration.openFromMenu(target.message);
});
document.addEventListener('click',event=> {if(!messageMenu.contains(event.target) && !event.target.closest('[aria-label="発言メニュー"]')) closeMessageMenu();});
document.addEventListener('keydown',event=> {if(event.key==='Escape') closeMessageMenu(true);});
$('messages').addEventListener('scroll',()=> {
  positionMessageMenu();
  if(currentPage==='conversation' && !restoringView && drawnRoom===selected) scrolls.set(selected,captureScroll());
}, {passive:true});
window.addEventListener('resize',()=>closeMessageMenu());
function captureScroll() {
  const box=$('messages'), bounds=box.getBoundingClientRect();
  const rows=[...box.querySelectorAll('article[data-entry-id]')];
  const index=rows.findIndex(node=>node.getBoundingClientRect().bottom>bounds.top+1),anchor=rows[index];
  const tail=box.lastElementChild;
  const tailUserId=tail?.matches('article.user') && (tail.dataset.pendingId || tail._message?.client_message_id);
  const sentId=tailUserId && Math.abs(tail.getBoundingClientRect().bottom-bounds.bottom)<32 ? tailUserId : null;
  return {top:box.scrollTop,bottom:Boolean(sentId) || box.scrollHeight-box.scrollTop-box.clientHeight<32,sentId,
    id:anchor?.dataset.entryId,nextId:rows[index+1]?.dataset.entryId,offset:anchor ? anchor.getBoundingClientRect().top-bounds.top : 0};
}
function showJumpLatest() {
  const box=$('messages');
  latestButton.hidden=currentPage!=='conversation' || box.scrollHeight-box.scrollTop-box.clientHeight<48;
}
function scrollToEntry(id) {
  const box=$('messages');
  const row=[...box.querySelectorAll('article[data-entry-id]')].find(node=>node.dataset.entryId===id);
  if(!row) return false;
  box.scrollTop+=row.getBoundingClientRect().top-box.getBoundingClientRect().top;
  return true;
}
function scrollToSentMessage(id) {
  const box=$('messages');
  const row=[...box.querySelectorAll('article')].find(node=>
    node.dataset.pendingId===id || (node._message?.role==='user' && node._message.client_message_id===id));
  if(!row) return false;
  box.scrollTop+=row.getBoundingClientRect().bottom-box.getBoundingClientRect().bottom;
  return true;
}
function restoreScroll(saved) {
  const box=$('messages');
  if(saved?.sentId && scrollToSentMessage(saved.sentId)) return;
  if(!saved || saved.bottom) {box.scrollTop=box.scrollHeight;return;}
  const anchor=[...box.querySelectorAll('article[data-entry-id]')].find(node=>node.dataset.entryId===saved.id);
  if(anchor) box.scrollTop += anchor.getBoundingClientRect().top-box.getBoundingClientRect().top-saved.offset;
  else {
    const following=[...box.querySelectorAll('article[data-entry-id]')].find(node=>node.dataset.entryId===saved.nextId);
    if(following) box.scrollTop+=following.getBoundingClientRect().top-box.getBoundingClientRect().top;
    else box.scrollTop=saved.top;
  }
}
function historyState() {return {needsRebase:false,loaded:false,olderCursor:null,tailCursor:null,hasOlder:false,hasNewer:false,loadingOlder:false,error:'',stale:false,serial:Promise.resolve(),generation:0,newCount:0,newReplyId:null,responseLeadId:null};}
function serializeHistory(s,operation) {
  const task=s.history.serial.catch(()=>{}).then(operation); s.history.serial=task; return task;
}
function mergeMessages(s,messages,prepend=false) {
  const existing=new Set(s.messages.map(message=>message.entry_id));
  const added=messages.filter(message=>!existing.has(message.entry_id));
  s.messages=prepend ? [...added,...s.messages] : [...s.messages,...added];
  return added;
}
function incomingReply(room,s,added) {
  if(room!==selected || !added.length) return;
  const h=s.history;
  const visible=currentPage==='conversation' && drawnRoom===room && drawnEpoch===connectionEpoch;
  const position=visible ? captureScroll() : scrolls.get(room);
  // System cards and the reply can arrive in separate history pages.
  // Keep the first row after the user's input until the reply arrives.
  let lead=h.responseLeadId, firstResponse=null;
  for(const message of added) {
    if(message.role==='user') {
      lead=null;
    } else {
      lead ??= message.entry_id;
      if(message.role==='agent') {
        firstResponse ??= lead;
        lead=null;
      }
    }
  }
  h.responseLeadId=lead;
  if(firstResponse) avatarMotion.respond();
  const firstNew=firstResponse || lead;
  if(visible && position.bottom && firstNew && !h.newReplyId) return firstNew;
  if(!visible || position?.bottom===false || h.newReplyId) {
    h.newCount+=added.length;
    h.newReplyId ??= firstNew;
  }
}
function groupHistory(room,s,options={}) {
  return auth.history(room,{...options,...(s.group?.hide_thoughts ? {} : {include_thoughts:'true'})});
}

async function rebaseHistory(room,s,epoch,generation) {
  const h=s.history, desired=Math.max(50,s.messages.length);
  let page=await groupHistory(room,s), messages=[...page.messages];
  const tail=page.tail_cursor;
  while(page.has_older && messages.length<desired) {
    page=await groupHistory(room,s,{before_cursor:page.older_cursor});messages=[...page.messages,...messages];
    if(epoch!==connectionEpoch || generation!==h.generation) return;
  }
  if(epoch!==connectionEpoch || generation!==h.generation) return;
  if(page.room_id!==room || messages.some(message=>!message.entry_id)) throw new Error('Invalid history page');
  const oldTail=s.messages.at(-1)?.entry_id;
  const previousIndex=oldTail ? messages.findIndex(message=>message.entry_id===oldTail) : -1;
  if(h.responseLeadId && !messages.some(message=>message.entry_id===h.responseLeadId)) h.responseLeadId=null;
  if(h.newReplyId && !messages.some(message=>message.entry_id===h.newReplyId)) {
    h.newReplyId=null;h.newCount=0;
  }
  const entryToShow=previousIndex<0 ? null : incomingReply(room,s,messages.slice(previousIndex+1));
  s.messages=messages;h.tailCursor=tail;h.olderCursor=page.older_cursor;h.hasOlder=page.has_older;
  h.hasNewer=false;h.needsRebase=false;h.stale=false;h.error='';h.loaded=true;s.recovered=null;
  if(room===selected) draw(entryToShow);
}
async function refreshHistory(room,s,epoch) {
  const generation=s.history.generation;
  return serializeHistory(s,async()=> {
    if(epoch!==connectionEpoch || generation!==s.history.generation) return {messages:s.messages};
    const h=s.history;
    if(h.needsRebase) {await rebaseHistory(room,s,epoch,generation);return {messages:s.messages};}
    if(h.stale) throw Object.assign(new Error('stale'),{status:409,code:'history_cursor_stale'});
    let pages=0;
    do {
      let page;
      try {page=await groupHistory(room,s,h.loaded ? {after_cursor:h.tailCursor} : {});}
      catch(error) {
        if(error.code!=='history_cursor_stale') throw error;
        h.needsRebase=true;await rebaseHistory(room,s,epoch,generation);return {messages:s.messages};
      }
      if(epoch!==connectionEpoch || generation!==h.generation) return {messages:s.messages};
      if(page.room_id!==room || page.messages.some(message=>!message.entry_id)) throw new Error('Invalid history page');
      let entryToShow;
      const initial=!h.loaded;
      if(initial) {s.messages=page.messages;h.olderCursor=page.older_cursor;h.hasOlder=page.has_older;h.loaded=true;}
      else entryToShow=incomingReply(room,s,mergeMessages(s,page.messages));
      h.tailCursor=page.tail_cursor;h.hasNewer=page.has_newer;h.error='';
      if(room===selected) draw(entryToShow);
      // 大量の新着は最大10pageずつ取り込み、続きは明示確認で取得する。
      pages++;
    } while(h.hasNewer && pages<10);
    return {messages:s.messages};
  });
}
function historyError(error,room) {
  const s=state(room); s.history.error=error.code==='history_cursor_stale' ? '履歴が変更されています。履歴を再取得してください。' : error.code==='history_timeout' ? '会話履歴の取得に時間がかかっています。履歴を更新してもう一度お試しください。' : '履歴を読み込めませんでした。もう一度お試しください。';
  if(error.code==='history_cursor_stale') {s.history.stale=true;s.checked=false;s.phase='history_changed';}
  else if(error.status===401 || error.status===403) failure(error,room);
  if(room===selected) draw();
}
olderButton.addEventListener('click',async()=> {
  const room=selected,s=state(room),h=s.history,epoch=connectionEpoch,generation=h.generation;
  if(!h.loaded || !h.hasOlder || h.loadingOlder || h.stale) return;
  if(Date.now() < reconcileAfter) return;
  h.loadingOlder=true;h.error='';draw();
  try {
    await serializeHistory(s,async()=> {
      if(epoch!==connectionEpoch || generation!==h.generation) return;
      const page=await groupHistory(room,s,{before_cursor:h.olderCursor});
      if(epoch!==connectionEpoch || generation!==h.generation) return;
      if(page.room_id!==room || page.messages.some(message=>!message.entry_id)) throw new Error('Invalid history page');
      mergeMessages(s,page.messages,true);h.olderCursor=page.older_cursor;h.hasOlder=page.has_older;
    });
  } catch(error) {
    if(epoch===connectionEpoch && generation===h.generation) {
      if (error.status === 429) {
        reconciliationFailure(error, room);
        schedulePoll(room, s);
      } else historyError(error, room);
    }
  }
  finally {h.loadingOlder=false;if(epoch===connectionEpoch && room===selected) draw();}
});
updateHistory.addEventListener('click', async () => {
  const room=selected, s=state(), epoch=connectionEpoch;
  if (!prefix || !room || s.manualHistory==='checking') return;
  clearTimeout(s.manualHistoryTimer);
  s.manualHistory='checking';
  void records.refreshUnread();
  if (s.history.stale) s.history.needsRebase=true;
  draw();
  // 開始済みの自動照合があれば、同じ結果を待つ。
  const result=await reconcile(room);
  if (epoch!==connectionEpoch) return;
  s.manualHistory=result===true?'updated':Date.now()<reconcileAfter?'deferred':'failed';
  if (room===selected) draw();
  s.manualHistoryTimer=setTimeout(()=>{
    s.manualHistory=null;
    if (epoch===connectionEpoch && room===selected) draw();
  },4500);
});
reloadHistory.addEventListener('click',()=> {
  const s=state();s.history.generation++;s.history.loaded=false;s.history.stale=false;s.history.error='';s.history.newCount=0;s.history.newReplyId=null;s.history.responseLeadId=null;
  s.messages=[];s.checked=false;scrolls.delete(selected);drawnRoom=null;draw();reconcile(selected,{fresh:true});
});
latestButton.addEventListener('click',()=> {
  const box=$('messages'),s=state();s.history.newCount=0;s.history.newReplyId=null;
  box.scrollTop=box.scrollHeight;scrolls.set(selected,captureScroll());draw();box.focus({preventScroll:true});
  if(s.history.hasNewer)reconcile(selected,{fresh:true});
});
newReplyButton.addEventListener('click',()=> {
  const h=state().history,id=h.newReplyId;
  h.newReplyId=null;h.newCount=0;
  draw(id);
  $('messages').focus({preventScroll:true});
});
const connection=document.createElement('details');
connection.id='connection';connection.className='g2-connection';connection.open=!auth.token && launchCode === null;
connection.innerHTML=`<summary><small id="connection-short" aria-hidden="true" hidden>接続中</small><span id="connection-status" role="status">接続確認中</span></summary>
  <div class="connection-fields"><span id="connection-detail"></span><label>所有者Token <input id="owner-token" type="password" autocomplete="off" aria-label="所有者Token"></label>
  <label><input id="remember-token" type="checkbox">このタブで接続を保持</label>
  <label><input id="remember-token-device" type="checkbox">この端末で接続を保持（信頼できる端末のみ）</label>
  <button id="authenticate" type="button" class="primary-button">接続</button><button id="disconnect" type="button" class="danger-button">接続を解除</button>
  <button id="refresh" type="button" class="secondary-button">履歴・接続を確認</button>
  <button id="manage-owner-token" type="button" class="secondary-button">API・所有者Token管理</button></div>`;
document.querySelector('.header-actions').append(connection);
$('owner-token').value = auth.token;
const rememberTab = $('remember-token');
const rememberDevice = $('remember-token-device');
rememberTab.checked = !!auth.token && savedToken('sessionStorage') === auth.token;
rememberDevice.checked = !!auth.token && savedToken('localStorage') === auth.token;
// 復元時は読み取りだけにし、認証中に別タブで解除された端末保存を復活させない。
let pendingDeviceSave = false;
$('sidebar').insertAdjacentHTML('beforeend', projectLinks);

const ownerDialog = document.createElement('dialog');
ownerDialog.id = 'owner-management';
ownerDialog.setAttribute('aria-labelledby','owner-heading');
ownerDialog.innerHTML = `<h2 id="owner-heading">API・所有者Token管理</h2>
  <p id="owner-help">本体PCの config.json で api_gateway_settings 内の auth_token を確認し、「接続」に入力してください。未設定の場合は旧Gradioの「Token生成」で作成して保存します。設定ファイル全体を共有しないでください。</p>
  <section id="owner-actions">
    <p>接続中の所有者Tokenです。本体を操作できるため、信頼できる端末だけで使ってください。</p>
    <input id="owner-display" aria-label="接続中の所有者Token" type="password" autocomplete="off" readonly>
    <button id="owner-reveal" type="button">一時表示</button>
    <button id="owner-copy" type="button">コピー</button>
    <details id="mobile-connection">
      <summary>スマホから開く（URL・QRコード）</summary>
      <p id="mobile-status" role="status"></p>
      <div id="mobile-candidates"></div>
    </details>
    <p>再発行すると他のタブやLiteは再接続が必要です。下書きは引き継がれません。</p>
    <button id="owner-rotate" class="danger-button" type="button">再発行</button>
  </section>
  <p id="owner-feedback" role="status"></p>
  <button id="owner-close" type="button" autofocus>閉じる</button>`;
document.body.append(ownerDialog);
let concealTimer;
function concealOwner() {
  clearTimeout(concealTimer);
  $('owner-display').type = 'password';
  $('owner-reveal').textContent = '一時表示';
}
function openOwnerManagement() {
  concealOwner();
  $('owner-feedback').textContent = '';
  $('owner-help').hidden = !!prefix;
  $('owner-actions').hidden = !prefix;
  $('owner-display').value = prefix ? auth.token : '';
  ownerDialog.showModal();
}
const mobileConnection = $('mobile-connection');
let mobileRequest;
function clearMobileConnection() {
  mobileRequest?.abort();
  $('mobile-status').textContent = '';
  $('mobile-candidates').replaceChildren();
}
mobileConnection.ontoggle = async () => {
  clearMobileConnection();
  if (!mobileConnection.open || !ownerDialog.open || !prefix) return;
  const epoch = connectionEpoch;
  mobileRequest = new AbortController();
  const {signal} = mobileRequest;
  const status = $('mobile-status');
  status.textContent = '接続先を確認中…';
  try {
    const info = await auth.get('/api/v1/desktop/mobile-connection', {signal});
    if (signal.aborted || epoch !== connectionEpoch || !ownerDialog.open) return;
    if (info.mode === 'local') {
      status.textContent = `現在は本体PCのみ（ポート ${info.port}）。スマホから開くには、旧画面の「外部接続 → Lite・お出かけ → 初回設定・接続管理 → 本体接続の設定」で「本体接続を有効にする（API Gateway）」をオンにし、Token認証をオンのまま保存して再起動してください。Host が 127.0.0.1 の場合は接続に使うアドレスに変更してください。`;
      return;
    }
    if (!info.candidates.length) {
      status.textContent = `ポート ${info.port} で利用できる接続先が見つかりません。Wi-Fi または Tailscale と API Gateway の Host 設定を確認し、開き直してください。`;
      return;
    }
    status.textContent = 'スマホでQRコードを読み取ります。初回は上の「コピー」で所有者Tokenをコピーし、スマホの接続画面に入力してください。URLとQRコードにTokenは含まれません。';
    for (const {kind, url, qr} of info.candidates) {
      const card = document.createElement('section');
      const label = document.createElement('strong');
      label.textContent = kind === 'tailscale' ? 'Tailscale（両方の端末で接続）' : '同じWi-Fi（信頼できるLANのみ）';
      const address = document.createElement('code');
      address.textContent = url;
      const image = document.createElement('img');
      image.alt = label.textContent + ' 接続用QRコード';
      image.src = qr;
      card.append(label, address, image);
      $('mobile-candidates').append(card);
    }
  } catch {
    if (!signal.aborted && epoch === connectionEpoch) status.textContent = '接続先を取得できません。再接続後に開き直してください。';
  }
};
$('manage-owner-token').onclick = openOwnerManagement;
$('owner-close').onclick = () => ownerDialog.close();
ownerDialog.onclose = () => {
  mobileConnection.open = false;
  clearMobileConnection();
  concealOwner();
  $('owner-display').value = '';
};
window.addEventListener('blur', concealOwner);
$('owner-reveal').onclick = () => {
  if ($('owner-display').type === 'text') return concealOwner();
  $('owner-display').type = 'text';
  $('owner-reveal').textContent = '隠す';
  concealTimer = setTimeout(concealOwner, 15000);
};
$('owner-copy').onclick = async () => {
  try {
    await navigator.clipboard.writeText($('owner-display').value);
    $('owner-feedback').textContent = 'コピーしました。使用後はクリップボードを消去してください。';
  } catch {
    $('owner-feedback').textContent = '一時表示して手動でコピーしてください。';
  }
};
$('owner-rotate').onclick = async () => {
  if (!prefix || !confirm('現在のTokenが失効します。下書きを控え、他の端末も再接続できる状態で再発行しますか？')) return;
  const epoch = connectionEpoch;
  $('owner-rotate').disabled = true;
  try {
    const result = await auth.get('/api/v1/desktop/owner-token/rotate',{method:'POST'});
    if (epoch !== connectionEpoch || !result?.token) return;
    $('owner-token').value = result.token;
    $('authenticate').click();
    notice('再発行しました。再接続後に「API・所有者Token管理」からコピーできます。');
  } catch {
    $('owner-feedback').textContent = '再発行を確認できません。本体PCの config.json で api_gateway_settings の auth_token を確認してください。';
  } finally {
    $('owner-rotate').disabled = false;
  }
};
function storeToken(storage, token) {
  try {
    if (token) window[storage].setItem(TOKEN_KEY, token);
    else window[storage].removeItem(TOKEN_KEY);
  } catch {
    notice(token ? '接続を保存できません。' : '保存したTokenを削除できません。サイトデータを確認してください。');
  }
}
rememberTab.addEventListener('change', () => {
  storeToken('sessionStorage', rememberTab.checked && prefix ? auth.token : '');
});
rememberDevice.addEventListener('change', () => {
  pendingDeviceSave = rememberDevice.checked && !prefix;
  if (!rememberDevice.checked) storeToken('localStorage', '');
  else if (prefix) storeToken('localStorage', auth.token);
});
const retry = document.createElement('button');
retry.id = 'retry'; retry.type = 'button'; retry.className = 'text-button'; retry.textContent = '同じ送信IDで再試行'; retry.hidden = true;
$('composer').after(retry);
const projection = document.createElement('button');
projection.id='resume-projection'; projection.type='button'; projection.className='text-button';
projection.textContent='返答を復元'; projection.hidden=true; retry.after(projection);
const restart = document.createElement('button'); restart.id='restart-generation'; restart.type='button';
restart.className='text-button'; restart.textContent='未開始の処理を再開'; restart.hidden=true; projection.after(restart);
const continueButton = document.createElement('button'); continueButton.id='continue-conversation'; continueButton.type='button';
continueButton.className='text-button'; continueButton.textContent='会話を続ける'; continueButton.hidden=true; restart.after(continueButton);
const recoveryHelp=document.createElement('p'); recoveryHelp.id='recovery-help'; recoveryHelp.setAttribute('role','status');
const actionConfirmation=document.createElement('div'); actionConfirmation.id='recovery-confirmation'; actionConfirmation.hidden=true;
const actionDescription=document.createElement('p'); actionDescription.id='recovery-action-description';
const actionConfirm=document.createElement('button'); actionConfirm.id='confirm-recovery-action'; actionConfirm.type='button'; actionConfirm.className='primary-button';
const actionCancel=document.createElement('button'); actionCancel.type='button'; actionCancel.className='secondary-button'; actionCancel.textContent='保留する';
actionConfirmation.append(actionDescription,actionConfirm,actionCancel);
$('composer').after(recoveryHelp,actionConfirmation);
let confirmingAction=null;
const recovered = document.createElement('div'); recovered.id='recovered-response'; recovered.hidden=true;
$('composer').before(recovered);
const note = document.createElement('p'); note.id = 'g2-status'; note.setAttribute('role','status');
$('composer').before(note);
const avatarTouchLimit=8;
const avatarTouchWindow=30*60*1000;
const avatarTouchJoinGap=3000;
function recentAvatarTouches(entries, now=Date.now()) {
  if(!Array.isArray(entries))return [];
  return entries.filter(entry=>entry&&(['cheek','hand'].includes(entry.part)
    ||entry.part==='custom'&&avatarRegionId(entry.region_id)&&avatarRegionName(entry.region_name))
    &&['poke','hold','stroke'].includes(entry.gesture)
    &&Number.isInteger(entry.count)&&entry.count>=1&&entry.count<=99
    &&Number.isInteger(entry.duration_ms)&&entry.duration_ms>=0&&entry.duration_ms<=120000
    &&Number.isFinite(entry.at)&&entry.at<=now&&now-entry.at<=avatarTouchWindow).slice(-avatarTouchLimit);
}
function rememberAvatarTouch(touch) {
  if(!prefix||!selected)return;
  const s=state(), now=Date.now(), previous=s.avatarTouches;
  const entries=recentAvatarTouches(previous,now);
  const duration=Math.min(120000,Math.max(0,Math.round(touch.duration_ms)));
  avatarTouchJournal.record(selected,touch,duration,now,avatarMotion.key);
  if(isCheekStroke(touch))return; // 会話へは受領済みの出来事として一度だけ渡す。
  const last=entries.at(-1);
  if(last&&sameAvatarTouch(last,touch)&&now-last.at<=avatarTouchJoinGap&&last.count<99) {
    entries[entries.length-1]={...touch,at:now,count:last.count+1,
      duration_ms:Math.min(120000,last.duration_ms+duration)};
  } else entries.push({...touch,at:now,count:1,duration_ms:duration});
  s.avatarTouches=entries.slice(-avatarTouchLimit);
  if(!persist(selected))s.avatarTouches=previous;
}
const CHAT_ATTACHMENT_LIMIT=10;
const CHAT_FILE_BYTES=20*1024*1024;
const CHAT_TURN_BYTES=50*1024*1024;
const chatTotalError='添付は1回の送信につき合計50 MiBまでです。';
function exceedsChatTotal(s, addedSize) {
  // 旧下書きで容量が不明なファイルも、送信前のAPI照合で検査する。
  return s.draftAttachments.reduce((sum, item) => sum + (item.size ?? 0), addedSize) > CHAT_TURN_BYTES;
}
function state(room = selected) {
  if (!states.has(room)) {
    const saved=read(`room:${room}`, {draft:'', pending:null, mutationPending:null, regenPending:null});
    states.set(room, {...saved, draftAttachments:saved.draftAttachments ?? (saved.attachment ? [saved.attachment] : []), avatarTouches:recentAvatarTouches(saved.avatarTouches), messages:[], checked:false, busy:false, phase:'loading', recoveryContext:null, receipt:null, recovered:null, summary:null, history:historyState(), flight:null, followup:null, timer:null, readinessFailures:0, readinessIssue:'', sendBlock:null, manualHistory:null, regenCheckFlight:null, regenNotice:''});
  }
  return states.get(room);
}
function persist(room) { const s = state(room); return write(`room:${room}`, {draft:s.draft, draftAttachments:s.draftAttachments, itemPending:s.itemPending || null, group:s.group || null, avatarTouches:s.avatarTouches, pending:s.pending, mutationPending:s.mutationPending || null, regenPending:s.regenPending || null}); }
function text(tag, value, className='') { const node=document.createElement(tag); node.textContent=value; node.className=className; return node; }
function drawChatImage(s) {
  const blocked=!canAddChatFiles(s);
  const attachments=s.draftAttachments;
  $('choose-chat-image').disabled=$('chat-image-file').disabled=blocked || attachments.length>=CHAT_ATTACHMENT_LIMIT;
  $('chat-image-status').textContent=s.uploading?'添付をアップロード中…':s.checkingAttachments?'モデルの添付対応を確認中…':
    s.uploadError || (attachments.length ? `添付 ${attachments.length} / ${CHAT_ATTACHMENT_LIMIT}件` : '');
  $('chat-image-controls').hidden=!(s.uploading || s.checkingAttachments || s.uploadError || attachments.length);
  const room=selected, preview=$('chat-image-preview'), key=JSON.stringify([prefix,room,attachments]);
  preview.hidden=!attachments.length;
  if(preview.dataset.key!==key){
    disposeAttachments(preview);preview.replaceChildren();preview.dataset.key=key;
    attachments.forEach((attachment,index)=>{
      const card=text('div','','composer-image-tile');
      preview.append(card);
      addAttachment(card,attachment.path,index,room,connectionEpoch,attachment.name).loadImage();
      const remove=text('button','外す','text-button');
      remove.type='button';
      remove.title=attachment.name;
      remove.setAttribute('aria-label',`添付${chatFileKind(attachment.path)==='画像'?'画像':'ファイル'} ${index+1} を外す`);
      remove.addEventListener('click',()=>{
        if(remove.disabled || room!==selected || state()!==s)return;
        s.draftAttachments=s.draftAttachments.filter(item=>item.path!==attachment.path);
        s.uploadError='';
        persist(room);draw();
      });
      card.append(remove);
    });
  }
  for(const button of preview.querySelectorAll('.composer-image-tile > button'))button.disabled=blocked;
}
const composerTools=$('composer-tools');
const composerToolsToggle=$('composer-tools-toggle'), composerToolList=$('composer-tool-list');
function setComposerToolsOpen(open) {
  composerToolsToggle.setAttribute('aria-expanded',String(open));
  composerToolList.hidden=!open;
  if (open) {
    fitComposerTools();
    composerToolList.scrollTop = 0;
  }
}
function fitComposerTools() {
  if (composerToolList.hidden) return;
  const anchor = composerTools.getBoundingClientRect();
  const panel = composerTools.closest('.conversation-panel').getBoundingClientRect();
  const viewport = window.visualViewport;
  const top = Math.max(panel.top, viewport?.offsetTop || 0);
  const right = Math.min(panel.right, viewport ? viewport.offsetLeft + viewport.width : innerWidth);
  // ボタンとの間隔とパネル端の余白をそれぞれ8px残す。
  composerToolList.style.setProperty('--tools-height', Math.max(0, anchor.top - top - 16) + 'px');
  composerToolList.style.setProperty('--tools-width', Math.max(0, right - anchor.left - 8) + 'px');
}
const closeComposerTools=()=>setComposerToolsOpen(false);
const composerLayout = new ResizeObserver(fitComposerTools);
composerLayout.observe(composerTools.closest('.composer-area'));
composerLayout.observe(composerTools.closest('.conversation-panel'));
window.visualViewport?.addEventListener('resize', fitComposerTools);
$('sidebar').addEventListener('click',event=>{
  if(event.target.closest('.drawer-together button, .drawer-actions button')) closeDrawer();
},true);
$('drawer-group-chat-open').onclick=()=>{
  setPage('conversation');
  $('group-chat-open').click();
};
$('composer-open-chess').addEventListener('click', () => management.selectCategory('chess'));
$('composer-open-atelier').addEventListener('click', () => management.selectCategory('atelier'));
$('drawer-open-items').onclick=()=>{closeDrawer();showItemManagement('inventory');};
$('drawer-open-world').onclick=()=>{closeDrawer();setPage('world-builder');};
$('visual-location-tools').onclick=()=>setPage('world-builder');
$('composer-open-letters').addEventListener('click', () => management.onRecord('letters'));
$('composer-open-closet').addEventListener('click', () => showItemManagement('closet'));
composerToolsToggle.addEventListener('click',()=>setComposerToolsOpen(composerToolList.hidden));
const chatMask=new ChatMask({
  root:$('conversation-view'),toggle:composerToolsToggle,
  onChange:()=>{
    const saved=currentPage==='conversation' ? captureScroll() : null;
    syncUnmaskButton();
    chatMask.refresh();
    if(saved) {
      restoreScroll(saved);
      positionMessageMenu();
      showJumpLatest();
    }
  },
});
function syncUnmaskButton() {
  const button=$('unmask-chat');
  if(!button) return;
  button.hidden=!chatMask.settings?.enabled;
  if(typeof state==='function') {
    const s=state();
    $('conversation-mode-status').hidden=!s.group && button.hidden;
  }
}
$('unmask-chat')?.addEventListener('click',()=>{
  chatMask.save({...chatMask.settings,enabled:false});
});
syncUnmaskButton();
$('open-chat-mask-settings').addEventListener('click',()=>{
  closeComposerTools();
  setPage('settings');
  appearance.selectCategory('appearance');
  const section=$('chat-mask-settings');
  section.open=true;
  section.scrollIntoView({block:'start'});
  $('chat-mask-find').focus({preventScroll:true});
});
let tokenUsageSerial=0;
async function refreshTokenUsage(room=selected) {
  const el=$('chat-token-usage');
  if(!el) return;
  if(!prefix || !room) { el.textContent=''; el.hidden=true; return; }
  const epoch=connectionEpoch, serial=++tokenUsageSerial;
  try {
    const data=await auth.tokenUsage(room);
    if(serial!==tokenUsageSerial || epoch!==connectionEpoch || room!==selected) return;
    const summary=typeof data?.summary_text==='string' ? data.summary_text.trim() : '';
    el.textContent=summary;
    el.hidden=!summary;
  } catch {
    // トークン表示取得の失敗で会話操作を止めない。
  }
}
async function attachExistingRoomFile(path,fallbackName='') {
  const room=selected, s=state(room), epoch=connectionEpoch;
  if(!canAddChatFiles(s) || s.group) {
    notifyMessageAction(room,'現在は添付を追加できません。');
    return false;
  }
  if(s.draftAttachments.length>=CHAT_ATTACHMENT_LIMIT) {
    notifyMessageAction(room,`添付は最大${CHAT_ATTACHMENT_LIMIT}件までです。`);
    return false;
  }
  const activated=await auth.activatePastAttachment(room,path);
  if(epoch!==connectionEpoch || room!==selected || state()!==s) return false;
  const attachmentId=activated?.attachment_id;
  if(!attachmentId) return false;
  if(s.draftAttachments.some(item=>item.path===attachmentId)) {
    notifyMessageAction(room,'このファイルは既に添付されています。');
    return true;
  }
  const previous=s.draftAttachments;
  if (!canAddChatFiles(s) || s.group || previous.length>=CHAT_ATTACHMENT_LIMIT) return false;
  if (exceedsChatTotal(s, activated.size)) {
    notifyMessageAction(room,chatTotalError);
    return false;
  }
  const nextName=activated.name || fallbackName || attachmentId.split(/[\\/]/).at(-1);
  s.draftAttachments=[...previous,{path:attachmentId,name:nextName,size:activated.size}];
  s.uploadError='';
  if(!persist(room)) {
    s.draftAttachments=previous;
    notifyMessageAction(room,'この端末に添付の情報を保存できませんでした。');
    return false;
  }
  draw();
  notifyMessageAction(room,'次の送信に添付しました。');
  return true;
}
const pastAttachmentsDialog=new PastAttachmentsDialog({
  api:auth, room:()=>prefix?selected:'', epoch:()=>connectionEpoch,
  onAttach:(path,name)=>attachExistingRoomFile(path,name),
});
const userImageGenDialog=new UserImageGenDialog({
  api:auth, room:()=>prefix?selected:'', epoch:()=>connectionEpoch,
  onAttach:(path,name)=>attachExistingRoomFile(path,name),
});
$('open-past-attachments').addEventListener('click',()=>{
  closeComposerTools();
  void pastAttachmentsDialog.open();
});
$('open-user-image-gen').addEventListener('click',()=>{
  closeComposerTools();
  void userImageGenDialog.open();
});
$('choose-chat-image').addEventListener('click',()=> {
  closeComposerTools();
  $('chat-image-file').click();
});
$('conversation-tools-button').addEventListener('click',closeComposerTools);
document.addEventListener('pointerdown',event=>{
  if(!composerTools.contains(event.target))closeComposerTools();
});
composerTools.addEventListener('keydown',event=>{
  if(event.key==='Escape' && !composerToolList.hidden) {
    event.preventDefault();closeComposerTools();composerToolsToggle.focus();
  }
});
function chatFileKind(path) {
  const extension=path.split('.').at(-1)?.toLowerCase();
  if(['png','jpg','jpeg','webp','gif','apng','bmp','avif','tiff','tif','heic','heif'].includes(extension))return '画像';
  if(['mp3','wav','ogg','oga','m4a','aac','flac','opus'].includes(extension))return '音声';
  if(extension==='webm')return '音声・動画';
  if(['mp4','mov','mkv','mpeg','mpg','avi','3gp'].includes(extension))return '動画';
  if(extension==='pdf')return 'PDF';
  if(['md','markdown'].includes(extension))return 'Markdown';
  if(['py','js','ts','json','html','htm','css','c','cpp','h','java','rs'].includes(extension))return 'コード';
  return 'テキスト';
}
function canAddChatFiles(s) {
  return prefix && selected && storageOK && !s.busy && !(s.pending && !canAutoReleasePending(s)) && !s.regenPending && !s.uploading && !s.checkingAttachments;
}
async function addChatFiles(files) {
  const room=selected,s=state(room),epoch=connectionEpoch;
  if(!files.length)return;
  if(!canAddChatFiles(s)){
    if(room){s.uploadError='現在は添付を追加できません。送信状態を確認してください。';draw();}
    return;
  }
  if(files.length+s.draftAttachments.length>CHAT_ATTACHMENT_LIMIT){
    s.uploadError=`添付は最大${CHAT_ATTACHMENT_LIMIT}件です。今回選んだ ${files.map(file=>file.name).join('、')} から減らしてください。`;draw();return;
  }
  s.uploading=true;s.uploadError='';draw();
  const errors=[];
  try {
    for (const file of files) {
      if(epoch!==connectionEpoch)return;
      try {
        if(!file.size)throw new Error('空のファイルです。');
        if(file.size>CHAT_FILE_BYTES)throw new Error('20 MiBを超えています。');
        if(exceedsChatTotal(s,file.size))throw new Error(chatTotalError);
        const result=await auth.uploadChatAttachment(room,file);
        if(epoch!==connectionEpoch)return;
        if(!result.attachment_id)throw new Error('添付を確認できませんでした。');
        if(!s.draftAttachments.some(attachment=>attachment.path===result.attachment_id)){
          const previous=s.draftAttachments;
          s.draftAttachments=[...previous,{path:result.attachment_id,name:file.name,size:file.size}];
          if(!persist(room)){s.draftAttachments=previous;throw new Error('この端末に添付の情報を保存できませんでした。');}
        }
      } catch(error) {
        errors.push(`${file.name}：${error.apiMessage || (error instanceof ApiError ? 'アップロードできませんでした。' : error.name==='Error' ? error.message : 'アップロードを確認できませんでした。')}`);
      }
    }
    if(epoch===connectionEpoch)s.uploadError=errors.join(' ');
  } finally {
    s.uploading=false;
    if(epoch===connectionEpoch && room===selected)draw();
  }
}
$('chat-image-file').addEventListener('change',event=>{
  const files=Array.from(event.target.files);event.target.value='';
  addChatFiles(files);
});
$('message-input').addEventListener('paste',event=>{
  const files=Array.from(event.clipboardData?.files || []);
  if(!files.length)files.push(...Array.from(event.clipboardData?.items || [])
    .filter(item=>item.kind==='file').map(item=>item.getAsFile()).filter(Boolean));
  if(!files.length)return;
  if(!event.clipboardData.types.includes('text/plain'))event.preventDefault();
  addChatFiles(files);
});
const dropPanel=$('conversation-view');
const dropHint=$('chat-drop-hint');
const fileDrag=event=>Array.from(event.dataTransfer?.types || []).includes('Files');
let fileDragDepth=0;
function clearFileDrag(){fileDragDepth=0;dropHint.hidden=true;}
dropPanel.addEventListener('dragenter',event=>{
  if(!fileDrag(event))return;
  event.preventDefault();
  fileDragDepth++;
  dropHint.hidden=false;
});
dropPanel.addEventListener('dragover',event=>{
  if(!fileDrag(event))return;
  event.preventDefault();
  event.dataTransfer.dropEffect=canAddChatFiles(state()) ? 'copy' : 'none';
});
dropPanel.addEventListener('dragleave',()=>{
  if(--fileDragDepth<=0)clearFileDrag();
});
dropPanel.addEventListener('drop',event=>{
  if(!fileDrag(event))return;
  event.preventDefault();clearFileDrag();
  addChatFiles(Array.from(event.dataTransfer.files));
});
window.addEventListener('blur',clearFileDrag);
const attachmentObserver=new IntersectionObserver(entries=>{
  for(const entry of entries) {
    if(entry.isIntersecting){
      attachmentObserver.unobserve(entry.target);
      entry.target.loadImage();
    }
  }
},{root:$('messages'),rootMargin:'180px'});
function disposeAttachments(row) {
  for(const tile of row.querySelectorAll('.chat-attachment')) {
    attachmentObserver.unobserve(tile);
    tile.disposeImage();
  }
}
const chatImageDialog=$('chat-image-dialog'), enlargedChatImage=$('chat-image-enlarged');
let enlargedChatUrl;
function clearEnlargedChatImage() {
  if(enlargedChatUrl) URL.revokeObjectURL(enlargedChatUrl);
  enlargedChatUrl=null;
  enlargedChatImage.removeAttribute('src');
}
function closeChatImage() {
  if(chatImageDialog.open) chatImageDialog.close();
  clearEnlargedChatImage();
}
chatImageDialog.addEventListener('close',()=>{
  if(!chatImageDialog.open) clearEnlargedChatImage();
});
chatImageDialog.addEventListener('click',event=>{
  if(event.target===chatImageDialog) closeChatImage();
});
function addAttachment(container,path,index,room,epoch,name,{allowReattach=false}={}) {
  const appendReattach=(targetTile)=>{
    if(!allowReattach) return;
    const btn=text('button','再添付','text-button attachment-reattach-button');
    btn.type='button';
    btn.title='このファイルを次の送信に添付する';
    btn.addEventListener('click',()=>void attachExistingRoomFile(path,name || path.split(/[\\/]/).at(-1)));
    targetTile.append(btn);
  };
  if(chatFileKind(path)!=='画像') {
    const tile=text('div','','chat-attachment chat-file-attachment');
    const filename=name || path.split(/[\\/]/).at(-1);
    const download=text('button','','text-button');
    download.type='button';
    chatMask.render(download,filename);
    const kind=text('span',chatFileKind(path));
    const status=text('span','','chat-attachment-status');
    status.setAttribute('role','status');
    tile.append(kind,download);appendReattach(tile);tile.append(status);container.append(tile);
    let controller;
    tile.disposeImage=()=>controller?.abort();
    tile.loadImage=()=>{};
    download.addEventListener('click',async()=>{
      if(controller || selected!==room || epoch!==connectionEpoch)return;
      controller=new AbortController();
      download.disabled=true;status.textContent='取得中…';
      try {
        const blob=await auth.chatAttachment(room,path,controller.signal);
        if(!tile.isConnected || selected!==room || epoch!==connectionEpoch)return;
        const url=URL.createObjectURL(blob);
        const link=document.createElement('a');
        link.href=url;link.download=filename;link.click();
        setTimeout(()=>URL.revokeObjectURL(url),60000);
        status.textContent='';
      } catch {
        if(!controller.signal.aborted)status.textContent='添付を取得できませんでした。';
      } finally {
        controller=null;download.disabled=false;
      }
    });
    return tile;
  }
  const tile=text('div','','chat-attachment');
  const status=text('span','添付画像','chat-attachment-status');
  const retry=text('button','再取得','text-button');retry.type='button';retry.hidden=true;
  const image=document.createElement('img');image.alt=`添付画像 ${index+1}`;
  const enlarge=text('button','','chat-attachment-enlarge');
  enlarge.type='button';enlarge.hidden=true;
  enlarge.setAttribute('aria-haspopup','dialog');
  enlarge.setAttribute('aria-label',`添付画像 ${index+1} を拡大`);
  enlarge.append(image);
  tile.append(status,retry,enlarge);appendReattach(tile);container.append(tile);
  let controller,objectUrl,imageBlob;
  const valid=()=>tile.isConnected && selected===room && connectionEpoch===epoch;
  enlarge.addEventListener('click',()=>{
    if(!valid() || !imageBlob || chatImageDialog.open) return;
    clearEnlargedChatImage();
    enlargedChatUrl=URL.createObjectURL(imageBlob);
    enlargedChatImage.src=enlargedChatUrl;
    chatImageDialog.showModal();
  });
  tile.disposeImage=()=>{
    controller?.abort();
    if(objectUrl)URL.revokeObjectURL(objectUrl);
    imageBlob=null;
  };
  tile.loadImage=async()=>{
    if(!valid()||controller||objectUrl)return;
    const flight=new AbortController();controller=flight;
    status.textContent='添付画像を読み込み中…';retry.hidden=true;
    let url;
    try {
      const blob=await auth.chatImage(room,path,flight.signal);
      if(!valid()||flight.signal.aborted)return;
      url=URL.createObjectURL(blob);image.src=url;await image.decode();
      if(!valid()||flight.signal.aborted)return;
      const position=currentPage==='conversation' && drawnRoom===room && drawnEpoch===epoch ? captureScroll() : null;
      objectUrl=url;imageBlob=blob;enlarge.hidden=false;status.hidden=true;
      if(position) {
        const row=tile.closest('article');
        // A decoded image changes the height of the user's pending or saved row.
        // Follow its bottom only while that row is still the conversation tail.
        const followSentTail=position.bottom && row?.matches('.message.user') && !row.nextElementSibling;
        restoreScroll({...position,bottom:followSentTail,sentId:followSentTail?position.sentId:null});
        showJumpLatest();
      }
    } catch(error) {
      if(valid()&&!flight.signal.aborted){
        status.textContent=error.status===404?'添付画像が見つかりません。':'添付画像を表示できません。';
        retry.hidden=false;
      }
    } finally {
      if(url && url!==objectUrl)URL.revokeObjectURL(url);
      controller=null;
    }
  };
  retry.addEventListener('click',tile.loadImage);
  attachmentObserver.observe(tile);
  return tile;
}
function updateMessage(row,message) {
  const key=JSON.stringify([message.content,message.attachments,Boolean(message.delete_token)]);
  if(row._displayKey===key)return;
  row._displayKey=key;
  const {body,details}=splitChatImageDetails(message.content);
  const paragraph=row.querySelector('.message-text');
  chatMask.render(paragraph,body,renderChatMarkdown);paragraph.hidden=!body;
  const attachments=row.querySelector('.message-attachments');
  disposeAttachments(attachments);attachments.replaceChildren();
  const paths=[...new Set((message.attachments||[]).filter(path=>typeof path==='string'&&path))];
  paths.forEach((path,index)=>addAttachment(attachments,path,index,selected,connectionEpoch,'',{allowReattach:true}));
  for(const {label,description} of details) {
    const detail=text('details','','chat-image-caption');
    const summary=text('summary',''), caption=text('p','');
    chatMask.render(summary,label);chatMask.render(caption,description);
    detail.append(summary,caption);
    attachments.append(detail);
  }
  row.querySelector('.message-action').disabled=!body&&!message.delete_token;
  row.querySelector('.message-action').hidden=!body&&!message.delete_token;
}
const mutations=new MessageMutations({api:auth,state,selected:()=>selected,epoch:()=>connectionEpoch,persist,enabled:messageActionEnabled,
  canRelease:canReleaseReply,prepare:prepareReplyAction,notify:notifyMessageAction,mount:mountMessageAction,
  changed:(room)=> {const s=state(room);s.history.needsRebase=true;s.recovered=null;},
  refresh:room=>reconcile(room,{fresh:true}),
});
const regeneration=new MessageRegeneration({api:auth,state,selected:()=>selected,epoch:()=>connectionEpoch,persist,enabled:()=>messageActionEnabled('regenerate'),redraw:draw,
  canRelease:canReleaseReply,prepare:prepareReplyAction,notify:notifyMessageAction,mount:mountMessageAction,
  openModelSettings:()=>{setPage('settings');appearance.selectCategory('models');},
  changed:(room)=> {const s=state(room);s.history.needsRebase=true;s.recovered=null;},
  refresh:()=>reconcile(selected,{fresh:true}),
  schedulePoll:(room)=>schedulePoll(room,state(room)),
});
function canAutoReleasePending(s=state()) {
  // 復元不能な応答の保留解除には、所有者の明示確認が必要。
  if (s.receipt?.state === 'response_unavailable') return false;
  return Boolean(s.pending && s.receipt?.can_continue && !s.receipt?.response_saved
    && !['sending','waiting'].includes(s.phase));
}
function isInlineReplyTarget(message, s=state()) {
  if (s.receipt?.state === 'response_unavailable') return false;
  const id=message?.client_message_id;
  return Boolean(id && message.role==='user' && (message.edit_token || message.delete_token) && s.pending?.id===id
    && s.summary?.reply_card?.client_message_id===id && s.receipt?.can_continue && !s.receipt?.response_saved);
}
function canReleaseReply(message) {
  return Boolean(message && (message.edit_token || message.delete_token) && canAutoReleasePending());
}
async function releasePendingForAction(room=selected) {
  const s=state(room), epoch=connectionEpoch;
  for(let step=0; step<10 && s.pending; step++) {
    if(s.busy || !canAutoReleasePending(s)) return false;
    const pending=s.pending, revision=s.receipt.revision;
    pending.actions ??= {};
    if(pending.actions.continue?.revision!==revision)pending.actions.continue={id:`recovery-${randomUUID()}`,revision};
    if(!persist(room)) return false;
    s.busy=true; draw();
    try {
      await auth.recoveryAction(room,pending,'continue');
    } catch {
      // リクエストの成否は既存の受領台帳から確認する。
    } finally {
      if(epoch===connectionEpoch) await reconcile(room,{fresh:true});
      s.busy=false;
      if(epoch===connectionEpoch) { schedulePoll(room,s); draw(); }
    }
    if(epoch!==connectionEpoch || room!==selected || !s.checked) return false;
    if(s.pending?.id===pending.id) return false;
  }
  return epoch===connectionEpoch && room===selected && !s.pending && s.checked;
}
async function prepareReplyAction(message) {
  const room=selected, s=state(room);
  if(!s.pending) return true;
  if(!canReleaseReply(message)) return false;
  return releasePendingForAction(room);
}
function drawReplyCard(row,message,s,canContinue) {
  const id=message.client_message_id;
  const card=s.summary?.reply_card;
  const isLatest=s.messages.at(-1)===message;
  const isFailure=message.role==='user' && Boolean(id) && card?.client_message_id===id && isLatest;
  const isChecking=message.role==='user' && id && s.pending?.id===id && ['sending','waiting','unknown'].includes(s.phase);
  const existing=row.querySelector('.reply-recovery-card');
  if(!isFailure && !isChecking){existing?.remove();return;}
  const canRegenerate=isFailure && regeneration.canOpenMenu(message);
  const canEdit=isFailure && messageActionEnabled('edit') && mutations.canChange(message,'edit');
  const canDelete=isFailure && messageActionEnabled('delete') && mutations.canChange(message,'delete');
  const key=JSON.stringify([isFailure,card,canRegenerate,canEdit,canDelete,canContinue]);
  if(existing?.dataset.key===key)return;
  existing?.remove();
  const panel=text('section','','reply-recovery-card');panel.dataset.key=key;
  panel.append(text('strong',isFailure?'返答が届きませんでした':'応答を確認中'));
  if(isFailure) {
    const foodUses=Array.isArray(card.food_uses)?card.food_uses:[];
    if(foodUses.length) {
      const format=items=>items.map(item=>`「${item.name}」${item.count>1?`（${item.count}個）`:''}`).join('、');
      const reserved=foodUses.filter(item=>item?.state==='reserved');
      const confirmed=foodUses.filter(item=>item?.state==='confirmed'||!item?.state);
      const unknown=foodUses.filter(item=>item?.state && !['reserved','confirmed'].includes(item.state));
      const lines=[];
      if(confirmed.length) lines.push(`アイテム${format(confirmed)}は使用済みです。`);
      if(reserved.length) lines.push(`アイテム${format(reserved)}は取り置き中です。`);
      if(unknown.length) lines.push(`アイテム${format(unknown)}の使用結果は確認できません。`);
      if(canRegenerate) lines.push(reserved.length || confirmed.length
        ? '味や食感の記録を引き継いで、もう一度応答をリクエストしますか？'
        : 'もう一度応答をリクエストしますか？');
      panel.append(text('p',lines.join('')));
    } else panel.append(text('p',card.food_unavailable?'アイテムの使用結果を確認できませんでした。':'メッセージは保存されています。'));
    const actions=text('div','','reply-recovery-actions');
    if(canRegenerate) {
      const button=text('button','再生成','secondary-button');button.type='button';
      button.addEventListener('click',()=>void regeneration.openFromMenu(row._message));actions.append(button);
    }
    if(canEdit) {
      const button=text('button','発言を編集','text-button');button.type='button';
      button.addEventListener('click',()=>mutations.open('edit',row._message));actions.append(button);
    }
    if(canContinue) {
      const button=text('button','会話を続ける','text-button');button.type='button';
      button.addEventListener('click',()=>proposeRecoveryAction('continue'));actions.append(button);
    }
    if(canDelete) {
      const button=text('button','発言を削除','text-button');button.type='button';
      button.addEventListener('click',()=>mutations.open('delete',row._message,null,{recoveryCard:true}));actions.append(button);
    }
    if(actions.childElementCount)panel.append(actions);
  }
  row.querySelector('.message-content').append(panel);
}
function pendingStatus(s) {
  switch (s.phase) {
    case 'loading': return '状態を確認中';
    case 'sending': return '送信中';
    case 'waiting': return '応答を待っています';
    case 'not_found': return 'サーバー未受領';
    case 'failed': return '保存失敗';
    case 'interrupted': return '処理中断';
    case 'projection_required': return '応答の復旧待ち';
    case 'postprocessing': return s.receipt?.next_poll_after_ms ? '応答保存済み・状態確認中' : '応答保存済み・後続処理は未確認';
    case 'response_unavailable': return '応答を復元できません';
    default: return '結果不明';
  }
}
function updateMessageInfo(row,message,{provisional=false}={}) {
  const info=row.querySelector('.message-info');
  const key=JSON.stringify([message.timestamp,message.model,message.role,provisional]);
  if(info.dataset.key===key)return;
  info.dataset.key=key;info.replaceChildren();
  const date=typeof message.timestamp==='string'?new Date(message.timestamp):null;
  if(date && !Number.isNaN(date.getTime())) {
    const hasOffset=/(?:Z|[+-]\d\d:\d\d)$/i.test(message.timestamp);
    // 時差なしの旧ログは端末側DSTなどで時計時刻を補正せず、そのまま表示する。
    const wallClock=!hasOffset && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?$/.test(message.timestamp);
    const label=wallClock?message.timestamp.slice(0,19).replaceAll('-','/').replace('T',' '):
      date.toLocaleString('ja-JP',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
    const time=text('time',label);
    time.dateTime=message.timestamp;
    time.title=provisional?'端末で送信を開始した時刻（正式な保存時刻ではありません）':
      hasOffset?`表示時刻: ${Intl.DateTimeFormat().resolvedOptions().timeZone}`:'保存ログの時刻（タイムゾーン記録なし）';
    info.append(time);
    if(provisional)info.append(text('span','端末の仮時刻'));
  } else info.append(text('span','時刻未記録'));
  if(message.role==='agent')info.append(text('span',`使用モデル: ${message.model || '未記録'}`,'message-model'));
}
function draw(entryToShow, sentMessageId) {
  heartbeat?.sync();
  const messages = $('messages');
  const sameRoom=drawnRoom===selected && drawnEpoch===connectionEpoch;
  if (currentPage==='conversation' && !restoringView && drawnRoom && drawnEpoch===connectionEpoch) scrolls.set(drawnRoom,captureScroll());
  if(!sameRoom) {closeMessageMenu();closeComposerTools();closeChatImage();clearActionToast();}
  const s = state();
  renderAvatarExpressions(s);
  roomControls.sync();
  itemsView.sync();
  closetView.sync?.();
  composerToolsToggle.disabled=!prefix || !selected;
  const voiceAllowed=Boolean(prefix && selected);
  $('voice-record-button').disabled=!voiceAllowed;
  $('voice-file-button').disabled=!voiceAllowed;
  $('open-chat-search').disabled=$('chat-search-toggle').disabled=!voiceAllowed || !$('show-chat-history').hidden;
  const attachAllowed=canAddChatFiles(s) && !s.group;
  $('open-past-attachments').disabled=!attachAllowed;
  $('open-user-image-gen').disabled=!attachAllowed;
  if(s.recovered?.client_message_id && s.messages.some(message=>message.role==='agent' && message.client_message_id===s.recovered.client_message_id)) s.recovered=null;
  const roomProfile = rooms.find(room => room.room_id === selected);
  const name = roomProfile?.display_name || '';
  const userName = roomProfile?.user_display_name?.trim() || 'あなた';
  $('conversation-name').textContent = name || 'ルーム';
  const agentName = agentDisplayName(roomProfile);
  updateSendHint(roomProfile);
  $('room-management-open').disabled = !prefix || s.phase === 'auth';
  if(messageInput.value!==s.draft) {
    messageInput.value=s.draft;
    resizeComposer();
  }
  messageInput.disabled = !prefix || !selected;
  drawChatImage(s);
  $('disconnect').disabled = !auth.token;
  const pending=s.pending;
  const pendingEntry=pending && s.messages.find(message=>message.role==='user' && message.client_message_id===pending.id);
  const inlineRecovery=Boolean(pendingEntry && isInlineReplyTarget(pendingEntry,s) && s.messages.at(-1)===pendingEntry);
  const showPending=pending?.message && !pending.serverOnly && !pendingEntry && storageOK;
  const pendingLabel=pending ? pendingStatus(s) : '';
  let pendingRow=sameRoom && showPending ? messages.querySelector('.pending-user-message') : null;
  if (pendingRow && pendingRow.dataset.pendingId!==pending.id) pendingRow=null;
  const oldRows=new Map([...messages.querySelectorAll('article[data-entry-id]')].map(row=>[row.dataset.entryId,row]));
  const wanted=new Set(s.messages.map(message=>message.entry_id));
  for(const node of [...messages.children]) if(node!==olderButton && node!==pendingRow && (!sameRoom || !wanted.has(node.dataset.entryId))) {
    disposeAttachments(node);node.remove();
  }
  let before=olderButton.nextSibling;
  for (const message of s.messages) {
    let row=sameRoom ? oldRows.get(message.entry_id) : null;
    if(!row) {
      const role=message.role==='user' ? 'user' : message.role==='agent' ? 'assistant' : 'system';
      row=text('article','',`message ${role}`);row.dataset.entryId=message.entry_id;
      const content=text('div','','message-content');
      const bubble=text('div','','message-bubble');
      bubble.append(text('div','','message-text'),text('div','','message-attachments'));
      const meta=text('div','','message-meta');
      meta.append(text('span','','message-speaker'));
      content.append(meta,bubble,text('div','','message-info'));
      const actions=text('div','','message-actions');
      const button=text('button','⋯','message-action');button.type='button';button.setAttribute('aria-label','発言メニュー');button.setAttribute('aria-haspopup','menu');button.setAttribute('aria-expanded','false');
      button.disabled=!message.content;button.addEventListener('click',()=>openMessageMenu(button,row._message));actions.append(button);content.append(actions);row.append(content);
    }
    row._message=message;
    const speaker=row.querySelector('.message-speaker');
    const guest=message.speaker && message.speaker!==selected
      ? rooms.find(room=>room.room_id===message.speaker) : null;
    const speakerName=message.role==='user' ? userName : message.role==='agent'
      ? guest?.agent_display_name || guest?.display_name || (message.speaker && message.speaker!==selected ? message.speaker : agentName)
      : 'システム';
    chatMask.renderLabel(speaker,speakerName);
    updateMessageInfo(row,message);
    const status=row.querySelector('.pending-user-status');
    if (message===pendingEntry && !inlineRecovery) {
      if (status) status.textContent=pendingLabel;
      else row.querySelector('.message-meta').append(text('span',pendingLabel,'pending-user-status'));
    } else status?.remove();
    if(row!==before) messages.insertBefore(row,before);
    updateMessage(row,message);
    let thoughts=row.querySelector('.group-chat-thoughts');
    if(!(s.group && s.group.hide_thoughts) && message.thoughts) {
      const thoughtKey=`${selected}:${message.entry_id || message.message_id || ''}`;
      if(!thoughts) {
        thoughts=text('details','','group-chat-thoughts chat-thoughts');
        const summary=text('summary','思考ログ');
        const body=text('div','','chat-thoughts-body');
        const actions=text('div','','chat-thoughts-actions');
        const translateBtn=text('button','🌐 日本語に翻訳','soft-button');
        translateBtn.type='button';
        const copyThoughtBtn=text('button','コピー','text-button');
        copyThoughtBtn.type='button';
        const status=text('p','','chat-thoughts-status');
        status.setAttribute('role','status');
        const translation=text('div','','chat-thoughts-translation');
        translation.hidden=true;
        actions.append(translateBtn,copyThoughtBtn);
        thoughts.append(summary,body,actions,status,translation);
        translateBtn.addEventListener('click',()=>void translateMessageThought(thoughtKey,row,thoughts));
        copyThoughtBtn.addEventListener('click',async()=>{
          const currentThought=row._message?.thoughts || '';
          try {
            if(!navigator.clipboard?.writeText) throw new Error('clipboard unavailable');
            await navigator.clipboard.writeText(chatMask.plain(currentThought));
            status.textContent='思考ログをコピーしました。';
          } catch {
            status.textContent='コピーできませんでした。選択してコピーしてください。';
          }
        });
        row.querySelector('.message-meta').after(thoughts);
      }
      const bodyNode=thoughts.querySelector('.chat-thoughts-body');
      chatMask.renderLabel(bodyNode,message.thoughts);
      const translationNode=thoughts.querySelector('.chat-thoughts-translation');
      const cachedTranslation=thoughtTranslations.get(thoughtKey);
      if(cachedTranslation) {
        chatMask.renderLabel(translationNode,cachedTranslation);
        translationNode.hidden=false;
      } else {
        translationNode.hidden=true;
      }
    } else thoughts?.remove();
    drawReplyCard(row,message,s,inlineRecovery && message===pendingEntry && !s.busy);
    before=row.nextSibling;
  }
  syncMessageMenu();
  if (showPending) {
    if (!pendingRow) {
      pendingRow=text('article','','message user pending-user-message');
      pendingRow.dataset.pendingId=pending.id;
      const content=text('div','','message-content'), meta=text('div','','message-meta');
      meta.append(text('span','','message-speaker'),text('span','','pending-user-status'));
      const bubble=text('div','','message-bubble');
      const paragraph=text('div','','message-text');
      chatMask.render(paragraph,pending.message,renderChatMarkdown);paragraph.hidden=!pending.message.trim();
      bubble.append(paragraph);
      const images=text('div','','message-attachments');
      (pending.attachments||[]).forEach((path,index)=>addAttachment(images,path,index,selected,connectionEpoch));
      bubble.append(images);
      content.append(meta,bubble,text('div','','message-info'));
      pendingRow.append(content); messages.append(pendingRow);
    }
    updateMessageInfo(pendingRow,{role:'user',timestamp:pending.created_at},{provisional:true});
    const speaker=pendingRow.querySelector('.message-speaker');
    chatMask.renderLabel(speaker,userName);
    pendingRow.querySelector('.pending-user-status').textContent=pendingLabel;
  }
  if (!s.messages.length && !pendingRow) messages.append(text('p',s.history.error || (s.history.loaded ? 'このルームにはまだ会話がありません。' : 'サーバー履歴を確認中…'),'sample-caption'));
  olderButton.hidden=!s.history.hasOlder;
  olderButton.disabled=!s.history.loaded || !s.history.hasOlder || s.history.loadingOlder || s.history.stale || Date.now() < reconcileAfter;
  olderButton.textContent=s.history.loadingOlder ? '読込中…' : '過去の会話を読み込む';
  updateHistory.disabled=!prefix || !selected || s.manualHistory==='checking';
  updateHistory.setAttribute('aria-busy', String(s.manualHistory==='checking'));
  const historyUpdates={checking:'確認中…',updated:'履歴を更新しました。',failed:'履歴と送信状態を確認できませんでした。',deferred:'確認の間隔を空けて再確認します。'};
  historyNotice.textContent=historyUpdates[s.manualHistory] || s.history.error || (s.history.hasNewer ? '新着の続きがあります。↻ で読み込めます。' : s.history.newCount ? `新しい発言${s.history.newCount}件` : '');
  reloadHistory.hidden=!s.history.stale;
  newReplyButton.hidden=!s.history.newReplyId;
  historyControls.hidden=!historyNotice.textContent && reloadHistory.hidden && newReplyButton.hidden;
  const labels = {history_changed:'履歴が変更されています。表示を再取得するまで送信を止めています。', bootstrap:'接続情報を取得できません。履歴・接続を確認から再接続できます。', loading:'履歴を確認中', ready:'', sending:'送信中・応答待ち', waiting:'サーバーで応答を処理中です', unknown:'通信結果が不明です。履歴・実行状態を確認してください。', not_found:'保存台帳に送信IDがありません。同じIDで再試行できます。', incomplete:'送信だけが保存されています。応答は未完了です。再送せず確認してください。', confirmed:'応答の保存をサーバー履歴で確認しました', auth:'認証エラーです。所有者Tokenを確認してください。', legacy_unknown:'旧送信の応答は未完了または不明です。再実行せず確認してください。', outcome_unknown:'処理の結果を確認できません。再実行せず状態を確認してください。', interrupted:'処理が中断しています。生成を再実行せず保持しています。', projection_required:'応答は準備済みです。保存済み応答を復旧できます。', postprocessing:'応答本文は保存済みです。状態更新は未確認のため再実行しません。', response_unavailable:'保存された応答を確認できません。', context_mismatch:'保存先の世代が変わっています。前の送信IDを保持して再実行を止めています。', failed:'送信の保存に失敗しました。本文とIDを保持しています。'};
  const autoReleasable = canAutoReleasePending(s);
  const hideComposerRecovery = inlineRecovery || autoReleasable;
  const stopId=stoppableRequest(s);
  const stop=stopId && s.stop?.id===stopId ? s.stop : null;
  const sendStatus=stop?.message || (s.phase==='auth' ? labels.auth : s.readinessIssue || sendBlockMessages[s.sendBlock] ||
    (s.uploading?'添付をアップロード中です。':s.regenPending?'再生成の結果を確認してから送信できます。':''));
  $('g2-status').textContent = storageOK ? (sendStatus || (hideComposerRecovery ? '' :
    s.phase === 'postprocessing' && s.receipt?.next_poll_after_ms ? '応答本文は保存済みです。状態更新を確認中です。' : (labels[s.phase] ?? s.phase))) :
    '下書きを端末へ保存できません。送信を止めています。';
  renderGroupMode(s);
  const sendButton=$('send-button');
  sendButton.classList.toggle('stop-response', Boolean(stopId));
  sendButton.type=stopId ? 'button' : 'submit';
  sendButton.setAttribute('aria-label', stopId ? '応答を停止' : 'メッセージを送信');
  sendButton.setAttribute('aria-busy', String(Boolean(stop?.busy)));
  sendButton.disabled = stopId ? Boolean(stop?.busy) : Boolean(s.group && s.draftAttachments.length) || !s.checked || s.busy || s.uploading || s.checkingAttachments || Boolean(s.pending && !autoReleasable) || Boolean(s.regenPending) || Boolean(s.sendBlock) || s.history.stale || !storageOK;
  retry.hidden = s.phase !== 'not_found' || s.busy || s.sendBlock || s.pending?.serverOnly;
  projection.hidden = s.receipt?.resume_kind !== 'project_response' || s.busy;
  restart.hidden = s.receipt?.resume_kind !== 'restart_generation' || s.busy;
  continueButton.hidden = !s.receipt?.can_continue || s.busy || hideComposerRecovery;
  actionConfirmation.hidden = !confirmingAction || confirmingAction.room !== selected || s.busy || confirmingAction.id !== s.pending?.id;
  recoveryHelp.textContent = hideComposerRecovery ? '' : (s.receipt?.resume_kind === 'project_response' ? '保存済みの返答を履歴へ復元できます。' : s.receipt?.recovery_message || '');
  recoveryHelp.hidden = !recoveryHelp.textContent;
  recovered.hidden=!s.recovered;
  const recoveredKey=s.recovered ? JSON.stringify([selected,connectionEpoch,s.recovered]) : '';
  if(recovered.dataset.key!==recoveredKey) {
    disposeAttachments(recovered);
    recovered.replaceChildren();
    recovered.dataset.key=recoveredKey;
    if(s.recovered) {
      const reply=text('div','','message-text');
      chatMask.render(reply,s.recovered.reply,renderChatMarkdown);
      recovered.append(text('p','前回送信の保存済み応答','sample-caption'),reply);
      if(s.recovered.attachments?.length) {
        const images=text('div','','message-attachments');
        recovered.append(images);
        s.recovered.attachments.forEach((path,index)=>addAttachment(images,path,index,selected,connectionEpoch));
      }
    }
  }
  $('pending-label').textContent = '';
  mutations.draw();
  regeneration.draw();
  if(currentPage==='conversation') {
    const showedReply=typeof entryToShow==='string' && scrollToEntry(entryToShow);
    const showedSent=!showedReply && sentMessageId && scrollToSentMessage(sentMessageId);
    if(!showedReply && !showedSent) restoreScroll(scrolls.get(selected));
    if(showedSent || showedReply) scrolls.set(selected,captureScroll());
  }
  positionMessageMenu();
  showJumpLatest();
  drawnRoom=selected;drawnEpoch=connectionEpoch;
}
function renderGroupMode(s) {
  const mode=$('group-mode-status'), end=$('group-chat-end');
  $('group-chat-open').hidden=currentPage!=='conversation' || !prefix || !selected;
  $('drawer-group-chat-open').hidden=!prefix || !selected || rooms.length<2;
  $('group-chat-open').disabled=rooms.length<2 && !s.group;
  end.hidden=!s.group;end.disabled=Boolean((s.pending && !canAutoReleasePending(s)) || s.busy);
  const label=id=>rooms.find(room=>room.room_id===id)?.display_name || id;
  mode.textContent=s.group ? [selected,...s.group.participants].map(label).join('、') : '';
  mode.hidden=!s.group;
  $('group-chat-status').textContent=s.group && s.draftAttachments.length
    ? 'グループ会話はテキストのみです。添付を外すと送信できます。' : s.groupError || '';
  $('conversation-mode-status').hidden=!s.group && $('unmask-chat').hidden;
}

function setGroupMode(group) {
  const room=selected,s=state(room);
  if(!room || !prefix || (s.pending && !canAutoReleasePending(s)) || s.busy)return false;
  const previous=s.group;
  s.group=group;
  s.groupError='';
  if(!persist(room)) {s.group=previous;return false;}
  s.history.needsRebase=true;
  s.history.generation++;
  draw();
  void reconcile(room,{fresh:true});
  return true;
}

const groupDialog=$('group-chat-dialog'), groupParticipants=$('group-chat-participants');
let groupDialogRoom='';
$('group-chat-open').onclick=()=>{
  const s=state();
  groupDialogRoom=selected;
  const order=[...new Set([...(s.group?.participants || []),...rooms.map(room=>room.room_id)])];
  const choices=order.filter(id=>id!==selected && rooms.some(room=>room.room_id===id));
  groupParticipants.replaceChildren(text('legend','会話に招待するルーム'),...choices.map(id=>{
    const label=document.createElement('label');
    const input=document.createElement('input');
    input.type='checkbox';input.value=id;
    input.checked=s.group?.participants.includes(id) || false;
    label.append(input,document.createTextNode(' '+rooms.find(room=>room.room_id===id).display_name));
    return label;
  }));
  $('group-chat-director').checked=s.group?.director || false;
  $('group-chat-rounds').value=String(s.group?.rounds || 1);
  $('group-chat-rounds-row').hidden=!$('group-chat-director').checked;
  $('group-chat-hide-thoughts').checked=s.group?.hide_thoughts || false;
  $('group-chat-start').textContent=s.group?'参加者と設定を更新':'このメンバーで開始';
  $('group-chat-dialog-status').textContent='';
  groupDialog.showModal();
};
$('group-chat-director').onchange=event=>{$('group-chat-rounds-row').hidden=!event.target.checked;};
$('group-chat-form').onsubmit=event=>{
  event.preventDefault();
  const participants=[...groupParticipants.querySelectorAll('input:checked')].map(input=>input.value);
  if(!participants.length || participants.length>8) {
    $('group-chat-dialog-status').textContent='招待するルームを1〜8件選んでください。';
    return;
  }
  const group={participants,director:$('group-chat-director').checked,rounds:Number($('group-chat-rounds').value),
    hide_thoughts:$('group-chat-hide-thoughts').checked};
  if(groupDialogRoom===selected && setGroupMode(group))groupDialog.close();
  else $('group-chat-dialog-status').textContent='送信の状態を確認してから変更してください。';
};
$('group-chat-end').onclick=()=>setGroupMode(null);

function notice(value) {
  const connected = Boolean(prefix) && value === '認証済み・APIに接続';
  connection.dataset.state = connected ? 'connected' : (prefix ? 'notice' : 'disconnected');
  connection.querySelector('summary').title = value;
  $('connection-status').textContent = value;
  $('connection-status').classList.toggle('sr-only', connected);
  $('connection-short').hidden = !connected;
  $('connection-detail').textContent = value;
}
function failure(error, room) {
  const isAuth = error.status === 401 || error.status === 403;
  if (isAuth) {
    if (rememberTab.checked) storeToken('sessionStorage', '');
    // 別タブで再発行・保存された新しいTokenは消さない。
    if (rememberDevice.checked && savedToken('localStorage') === auth.token) storeToken('localStorage', '');
    rememberTab.checked = rememberDevice.checked = false;
  }
  const s = state(room); s.checked=false; s.phase = isAuth ? 'auth' : ['recovery_context_mismatch','context_mismatch','store_missing','chat_execution_store_missing'].includes(error.code) ? 'context_mismatch' : 'unknown';
  if (room === selected) {
    if (error.code === 'desktop_owner_auth_required') notice('独自UIを使うにはAPIの所有者認証を有効にしてください。');
    else if (isAuth) notice('認証エラー・所有者Tokenを確認してください');
    else if (error.name === 'TimeoutError') notice('接続がタイムアウトしました。本体PCの状態を確認してください。');
    else if (error.status) notice(`接続エラー（HTTP ${error.status}）。本体PCのAPIの状態を確認してください。`);
    else notice('接続できません。本体PCの起動状態、接続先URL、ネットワークを確認してください。');
    if (isAuth || !prefix || !rooms.length) connection.open=true;
    draw();
  }
}
function reconciliationFailure(error, room) {
  const s=state(room);
  s.readinessFailures++;
  s.readinessIssue='';
  if (error.status === 429) {
    reconcileAfter = Math.max(reconcileAfter, Date.now() + error.retryAfterMs);
    s.checked = false;
    s.readinessIssue='確認の上限に達しました。時間をおいて再確認します。';
    if (room === selected) {
      notice(s.readinessIssue);
      draw();
    }
  } else if (error.code === 'history_timeout') {
    s.checked = false;
    s.phase = s.pending ? 'unknown' : 'history_read_failed';
    s.readinessIssue=historySlow;
    if (room === selected) { notice(historySlow); draw(); }
  } else if (error.code === 'history_cursor_stale') {
    historyError(error, room);
    if (room === selected) notice(s.history.error);
  } else {
    if (!error.status || error.status>=500 || error.status===408)
      s.readinessIssue='履歴と送信状態を確認できませんでした。自動で再確認します。';
    failure(error, room);
  }
}
async function ensureBootstrap() {
  if (prefix) return true;
  if (!canGenerateUUID()) {
    state().phase='auth';
    notice('安全な送信IDを作成できません。ブラウザを更新して再接続してください。');
    connection.open=true;
    return false;
  }
  if (!auth.token) {state().phase='auth';notice('未認証・所有者Tokenを入力して接続してください');draw();return false;}
  if (bootstrapFlight) return bootstrapFlight;
  notice('接続確認中');
  const token=auth.token, epoch=connectionEpoch;
  const operation=(async()=> {
    try {
      const config=await auth.get('/api/v1/desktop/session');
      if(epoch!==connectionEpoch || token!==auth.token)return false;
      if(typeof config?.context!=='string' || !config.context)throw Error('Invalid session metadata');
      const nextPrefix=await storagePrefix(token,config.context);
      if(epoch!==connectionEpoch || token!==auth.token)return false;
      bootstrap=config;prefix=nextPrefix;
      avatarTouchJournal.schedule(0);
      states.clear();records.reset();appearance.reset();selected=read('selection','');
      if (rememberTab.checked) storeToken('sessionStorage', token);
      if (pendingDeviceSave && rememberDevice.checked) storeToken('localStorage', token);
      pendingDeviceSave = false;
      void geminiKeys.load();
      if(systemSettings.receipt) {setPage('settings');appearance.selectCategory('system');}
      else if(currentPage==='settings' && !$('system-settings-detail').hidden) systemSettings.open();
      notice('認証済み・ルームを確認中');
      connection.open=false;
      return true;
    } catch(error) {if(epoch===connectionEpoch)failure(error,selected);return false;}
  })();
  bootstrapFlight=operation;
  try {return await operation;} finally {if(bootstrapFlight===operation)bootstrapFlight=null;}
}

function schedulePoll(room, s) {
  clearTimeout(s.timer); s.timer = null;
  const regenState=s.regenPending?.state;
  const regenPoll=!!s.regenPending && (Boolean(s.regenSubmitting) || ['running','checking'].includes(regenState) || (regenState === 'prepared' && !s.regenPending.can_apply));
  const delay = reconcileAfter - Date.now();
  if (room !== selected || s.busy || s.flight || document.visibilityState !== 'visible' || s.phase==='auth') return;
  const waiting = s.pending &&
    !['auth','legacy_unknown','outcome_unknown','response_unavailable','context_mismatch','interrupted','failed','projection_required'].includes(s.phase) &&
    (s.phase !== 'postprocessing' || s.receipt?.next_poll_after_ms);
  const readinessDelay=s.readinessIssue ? Math.min(30000,2000*2**Math.min(4,s.readinessFailures-1))
    : s.sendBlock ? 5000 : 0;
  if (delay <= 0 && !waiting && !regenPoll && !readinessDelay) return;
  s.timer = setTimeout(() => {
    s.timer = null;
    if (room===selected && document.visibilityState==='visible') reconcile(room);
  }, Math.max(regenPoll && !waiting ? 5000 : 1500, delay, readinessDelay));
}
function reconcile(room = selected, {fresh = false} = {}) {
  if (!prefix || !room) return Promise.resolve();
  const s=state(room), epoch=connectionEpoch;
  if (Date.now() < reconcileAfter) {
    schedulePoll(room, s);
    return Promise.resolve();
  }
  if (s.flight) {
    if (!fresh) return s.flight;
    // POST完了前に始まった照合は、完了後に1回だけ取り直す。
    if (!s.followup) s.followup = s.flight.then(() => {
      s.followup = null;
      if (epoch === connectionEpoch) return reconcile(room);
    });
    return s.followup;
  }
  clearTimeout(s.timer); s.timer = null;
  const operation = (async () => {
    try {
      if(s.mutationPending) await mutations.check(room);
      if(s.regenPending) await regeneration.check(room);
      if(epoch!==connectionEpoch) return;
      // 片方が失敗した時も、残ったGETの終了まで次の照合を重ねない。
      const pending=s.pending, historyGeneration=s.history.generation;
      const results = await Promise.allSettled([refreshHistory(room,s,epoch), auth.context(room),
        pending?.recovery_context ? auth.requestState(room,pending) : Promise.resolve(null)]);
      if (epoch!==connectionEpoch || historyGeneration!==s.history.generation) return;
      const failures=results.filter(result=>result.status==='rejected');
      if (failures.length) throw (failures.find(result=>[401,403].includes(result.reason?.status))
        || failures.find(result=>result.reason?.status===429) || failures[0]).reason;
      let history=results[0].value;
      const context=results[1].value;
      let receipt=results[2].value;
      const summary=await auth.recovery(room,context.recovery_context);
      if (epoch!==connectionEpoch || historyGeneration!==s.history.generation) return;
      // この照合の途中で始まった送信には、以前の受領結果を適用しない。
      if (s.pending?.id !== pending?.id) return;
      // 並行取得した履歴より先に受領が確定した場合だけ、履歴を取り直す。
      if (receipt?.state==='completed' && !history.messages.some(message=>
        (receipt.response_message_id && message.message_id===receipt.response_message_id) ||
        (!pending.group && message.role==='agent' && message.client_message_id===pending.id))) {
        history=await refreshHistory(room,s,epoch);
        if (epoch!==connectionEpoch || historyGeneration!==s.history.generation || s.pending?.id!==pending.id) return;
      }
      if (summary.room_id!==room || summary.recovery_context!==context.recovery_context) throw new Error('Invalid recovery state');
      s.summary=summary;
      s.readinessFailures=0;
      s.readinessIssue='';
      s.sendBlock=Object.hasOwn(sendBlockMessages,summary.send_block_reason) ? summary.send_block_reason : null;
      // 別画面で開始された再生成はblocking_requestsから分離し、通常送信のpendingへ混ぜない。
      const normalBlocking=[]; let recoveredRegeneration=null;
      for (const item of (Array.isArray(summary.blocking_requests) ? summary.blocking_requests : [])) {
        const regeneration=item?.regeneration, stateInfo=item?.regeneration_state;
        if (regeneration?.entry_id && regeneration?.action_id && regeneration?.edit_token) {
          recoveredRegeneration={...regeneration, ...(stateInfo || {})};
        } else normalBlocking.push(item);
      }
      if (!s.regenPending && recoveredRegeneration) {
        s.regenPending = {id:recoveredRegeneration.entry_id, entry_id:recoveredRegeneration.entry_id,
          edit_token:recoveredRegeneration.edit_token, action_id:recoveredRegeneration.action_id,
          state:recoveredRegeneration.state || 'unknown', can_apply:recoveredRegeneration.can_apply === true,
          can_discard:recoveredRegeneration.can_discard === true};
        persist(room);
      }
      // 別画面で受理した要求も、localStorageの有無に依存せず保留を表示する。
      if (!s.pending && normalBlocking.length) {
        receipt=normalBlocking[0];
        s.pending={id:receipt.client_message_id,recovery_context:receipt.recovery_context,message:'',serverOnly:true};
        persist(room);
      }
      s.recoveryContext=context.recovery_context; s.receipt=receipt;
      if(receipt?.state==='response_unavailable') s.recovered=null;
      if(receipt?.state==='completed'&&typeof receipt.response?.expression==='string') {
        s.avatarExpression=receipt.response.expression;
        s.avatarReply={id:receipt.client_message_id,expression:s.avatarExpression};
      }
      s.checked = true;
      if (s.pending) {
        const phases={not_received:'not_found', completed:'confirmed', accepted:'waiting', user_saved:'waiting', running:'waiting',
          response_ready:receipt?.resume_kind === 'project_response' ? 'projection_required' : 'waiting',
          postprocessing:'postprocessing', legacy_unknown:'legacy_unknown', outcome_unknown:receipt?.response_saved ? 'postprocessing' : 'outcome_unknown',
          interrupted:'interrupted', failed:'failed', response_unavailable:'response_unavailable'};
        if (!(s.busy && s.phase==='sending' && (!receipt || receipt.state==='not_received'))) {
          s.phase=s.pending.recovery_context ? (phases[receipt?.state] || 'unknown') : 'legacy_unknown';
        }
        if (receipt?.response_saved && receipt.response && !history.messages.some(message=>message.message_id === receipt.response_message_id || (message.role==='agent' && message.client_message_id===s.pending.id))) s.recovered=receipt.response;
        if (s.phase === 'confirmed' || receipt?.continuation_acknowledged) {
          if(room===selected) refreshLocation();
          // 旧pendingだけ従来の下書き整理を行う。新送信後の次の下書きは同文でも消さない。
          if (!s.pending.composer_cleared && !s.pending.serverOnly && s.draft === s.pending.message) s.draft='';
          if (!s.pending.composer_cleared) s.draftAttachments=s.draftAttachments.filter(item=>!s.pending.attachments?.includes(item.path));
          // 明示的に前の要求を閉じ、未開始を確認できた場合だけ出来事を次の送信へ戻す。
          // 開始済み／不明の要求では同じ出来事を繰り返し送らない。
          if(receipt?.avatar_touches_retryable && Array.isArray(s.pending.avatar_touches)) {
            const now=Date.now(), sentAt=Date.parse(s.pending.created_at);
            const restored=s.pending.avatar_touches.map(entry=>{
              const known=Number.isFinite(sentAt)&&Number.isInteger(entry.seconds_ago);
              return {...entry,at:known?sentAt-entry.seconds_ago*1000:(Number.isFinite(sentAt)?sentAt:now),timingUnknown:!known};
            });
            s.avatarTouches=recentAvatarTouches([...restored,...s.avatarTouches],now);
          }
          s.pending=null; s.receipt=null; s.phase=receipt?.continuation_acknowledged ? 'ready' : 'confirmed'; confirmingAction=null; persist(room);
        }
      } else s.phase = s.busy ? 'sending' : 'ready';
      if (!s.pending && normalBlocking.length) {
        const block=normalBlocking[0];
        s.pending={id:block.client_message_id,recovery_context:block.recovery_context,message:'',serverOnly:true};
        s.receipt=block; s.phase=block.response_saved && block.postprocessing ? 'postprocessing' : block.resume_kind==='restart_generation' ? 'interrupted' : block.resume_kind==='project_response' ? 'projection_required' : ['running','accepted','user_saved'].includes(block.state) ? 'waiting' : block.state;
        persist(room);
      }
      if (room === selected) { notice('認証済み・APIに接続'); draw(); void refreshTokenUsage(room); }
      return true;
    } catch(error) { if (epoch === connectionEpoch) reconciliationFailure(error, room); }
  })();
  const completion = operation.finally(() => {
    if (s.flight === completion) s.flight = null;
    if (epoch === connectionEpoch) schedulePoll(room, s);
  });
  s.flight = completion;
  return completion;
}
function refresh({automatic = false, reconcileChat = true} = {}) {
  // Liteの再接続と同様、認証エラーは自動確認を止め、明示操作を待つ。
  if (automatic && (document.hidden || state().phase === 'auth')) return Promise.resolve();
  if (refreshFlight?.epoch === connectionEpoch) return refreshFlight.promise;
  const operation = {epoch:connectionEpoch, promise:null};
  refreshFlight = operation;
  operation.promise = (async () => {
    if (!await ensureBootstrap() || operation.epoch !== connectionEpoch) return;
    try {
      await auth.get('/health');
      const result = await auth.rooms();
      if (operation.epoch !== connectionEpoch) return;
      const previousRoom=selected;
      rooms=result;
      if (!rooms.length) notice('認証済み・利用できるルームがありません。');
      if (!rooms.some(room=>room.room_id === selected)) selected=rooms[0]?.room_id || '';
      if(previousRoom!==selected)avatarMotion.clearTouch();
      const select=$('room-select'); select.replaceChildren();
      for (const room of rooms) { const option=text('option',room.display_name); option.value=room.room_id; select.append(option); }
      select.value=selected; $('room-count').textContent=`${rooms.length}件のルーム`;
      write('selection',selected);draw();
      roomManagement.updateRooms();
      if(previousRoom!==selected || appearance.activeRoom!==selected) {
        records.roomChanged();appearance.roomChanged();if(currentPage==='settings' && !$('system-settings-detail').hidden) chatBackups.open();management.roomChanged();worldBuilder.roomChanged();if(currentPage==='item-management') selectItemDetail(itemDetail);if(currentPage==='animation')animation.open();else if(currentPage==='avatar-settings')avatarExpressions.open();else if(currentPage==='blink')blinkView.open();
      } else {
        if(currentPage==='records')records.load();
        appearance.refresh();
      }
      if(reconcileChat || (automatic && previousRoom!==selected)) await reconcile();
      return true;
    } catch(error) { if (operation.epoch === connectionEpoch) failure(error,selected); }
  })().finally(() => { if (refreshFlight === operation) refreshFlight = null; });
  return operation.promise;
}
function stoppableRequest(s) {
  if (!s.pending?.id || !s.pending.recovery_context || s.regenPending) return null;
  if (s.phase==='sending' && s.busy) return s.pending.id;
  if (s.phase==='waiting' && s.receipt?.client_message_id===s.pending.id &&
      ['accepted','user_saved','running'].includes(s.receipt.state)) return s.pending.id;
  return null;
}

async function stopResponse() {
  const room=selected, s=state(room), epoch=connectionEpoch;
  const id=stoppableRequest(s);
  if (!id || (s.stop?.id===id && s.stop.busy)) return;
  const operation={id,busy:true,message:'応答の停止を依頼中…'};
  s.stop=operation;
  draw();
  const current=()=>epoch===connectionEpoch && s.pending?.id===id && s.stop===operation;
  try {
    const result=await auth.stopActive(room,id);
    if (!current()) return;
    if (result?.room_id!==room || result.request_id!==id) throw Error('stop target mismatch');
    if (result.status==='not_found') {
      operation.busy=false;
      operation.message='停止対象が見つかりません。送信状態を確認しています。';
    } else if (result.accepted && ['requested','already_requested'].includes(result.status)) {
      operation.message='応答を停止中です。開始済みの外部処理が終わるまでお待ちください。';
    } else throw Error('unexpected stop response');
  } catch {
    if (!current()) return;
    operation.busy=false;
    operation.message='停止を確認できません。もう一度停止を試せます。';
  }
  // 停止の受理だけでは送信を確定しない。元のPOSTと台帳照合に完了判定を任せる。
  if (room===selected) draw();
  if (!s.busy) await reconcile(room,{fresh:true});
}

async function send(retrying=false) {
  if (heartbeat?.active) return;
  const room=selected, s=state(room), startEpoch=connectionEpoch;
  if (!s.checked || s.busy || s.uploading || s.checkingAttachments || s.regenPending || s.sendBlock || s.history.stale || !storageOK) return;
  if (retrying) {
    await reconcile(room);
    if (startEpoch !== connectionEpoch || room !== selected || s.busy || !s.checked || s.sendBlock || s.phase !== 'not_found' || !s.pending || s.pending.serverOnly) return;
  } else {
    if ((!s.draft.trim() && !s.draftAttachments.length) || (s.group && s.draftAttachments.length)) return;
    if (s.pending) {
      if (!canAutoReleasePending(s)) return;
      const released = await releasePendingForAction(room);
      if (!released || startEpoch !== connectionEpoch || room !== selected || !s.checked || s.busy || s.uploading || s.checkingAttachments || s.pending || s.regenPending || s.sendBlock || s.history.stale || !storageOK) return;
    }
    if(s.draftAttachments.length) {
      s.checkingAttachments=true;s.uploadError='';draw();
      try {
        await auth.checkChatAttachments(room,s.draftAttachments.map(item=>item.path));
      } catch(error) {
        s.uploadError=error.apiMessage || 'モデルの添付対応を確認できませんでした。';
        return;
      } finally {
        s.checkingAttachments=false;
        if(startEpoch===connectionEpoch && room===selected)draw();
      }
      if(startEpoch!==connectionEpoch || room!==selected || !s.checked || s.busy ||
          s.pending || s.regenPending || s.sendBlock || s.history.stale || !storageOK)return;
    }
    const originalDraft=s.draft, originalAttachments=s.draftAttachments, originalTouches=s.avatarTouches;
    const sentAt=Date.now();
    s.pending={id:`g2-${randomUUID()}`,message:s.draft,recovery_context:s.recoveryContext,
      attachments:s.draftAttachments.map(item=>item.path),attachmentDraft:originalAttachments,composer_cleared:true,created_at:new Date(sentAt).toISOString()};
    const avatarTouches=recentAvatarTouches(originalTouches,sentAt).map(({part,gesture,contact,contact_name,speed,region_id,region_name,wording,particle,count,duration_ms,at,timingUnknown})=>({
      part,gesture,contact,contact_name,speed,region_id,region_name,wording,particle,count,duration_ms,seconds_ago:timingUnknown?undefined:Math.floor((sentAt-at)/1000),
    }));
    if(s.group) {s.pending.group=structuredClone(s.group);s.groupError='';}
    else if(avatarTouches.length)s.pending.avatar_touches=avatarTouches;
    s.draft='';s.draftAttachments=[];
    if(!s.group)s.avatarTouches=[];
    // 本文・添付・出来事を同じ送信IDへ移し、1回のstorage更新で確定してから通信する。
    if(!persist(room)) {
      s.draft=originalDraft;s.draftAttachments=originalAttachments;s.avatarTouches=originalTouches;s.pending=null;draw();return;
    }
    s.recovered=null;
  }
  if (retrying && !persist(room)) { draw(); return; }
  const pending = {...s.pending}, epoch=startEpoch;
  s.stop=null; s.busy=true; s.phase='sending';
  if(!retrying) {
    s.history.newCount=0;s.history.newReplyId=null;s.history.responseLeadId=null;
  }
  draw(undefined,retrying?undefined:pending.id);
  try {
    const touchesReady=pending.group || await avatarTouchJournal.flushBeforeConversation(room);
    if(epoch!==connectionEpoch)return;
    if(!touchesReady) {
      s.phase='unknown';
      await reconcile(room,{fresh:true});
      if(epoch===connectionEpoch && room===selected)notice('頬のタッチ記録を確認できませんでした。会話の送信は保留しています。');
      return;
    }
    await auth.send(room,pending);
    // POSTの表示結果だけを保存成功扱いにしない。
    if (epoch === connectionEpoch) await reconcile(room, {fresh:true});
  } catch(error) {
    if(epoch===connectionEpoch && s.pending?.id===pending.id) {
      if(error.code==='response_stopped' || s.stop?.id===pending.id) {
        s.phase='unknown';
        await reconcile(room,{fresh:true});
      } else if(error.code==='attachment_model_unsupported' || ['group_participant_away','group_participants_invalid'].includes(error.code)){
        if(pending.group)s.groupError=error.apiMessage || '招待するルームを確認してください。';
        else s.uploadError=error.apiMessage || '現在のモデルで使えない添付があります。';
        // 受領前の明示的な拒否だけ入力欄へ戻す。通信結果が不明なら送信IDを残す。
        if(!s.draft && !s.draftAttachments.length && pending.attachmentDraft){
          s.pending=null;
          s.draft=pending.message;
          s.draftAttachments=pending.attachmentDraft;
          const laterTouches=s.avatarTouches;
          s.avatarTouches=recentAvatarTouches([...(pending.avatar_touches || []).map(entry=>({
            ...entry,at:Date.parse(pending.created_at)-(entry.seconds_ago || 0)*1000,
            timingUnknown:entry.seconds_ago===undefined,
          })),...laterTouches]);
          if(!persist(room)){
            s.pending=pending;s.draft='';s.draftAttachments=[];s.avatarTouches=laterTouches;
          }
        }
        await reconcile(room,{fresh:true});
      } else failure(error,room);
    }
  }
  finally { s.busy=false; if (epoch === connectionEpoch) { schedulePoll(room, s); if (room === selected) draw(); } }
}
function resizeComposer() {
  if(currentPage!=='conversation')return;
  const innerScroll=messageInput.scrollTop;
  messageInput.style.height='auto';
  messageInput.style.height=messageInput.scrollHeight+'px';
  messageInput.scrollTop=innerScroll;
}
function resizeComposerKeepingPosition() {
  if(currentPage!=='conversation')return;
  const saved=captureScroll();
  resizeComposer();
  restoreScroll(saved);
  showJumpLatest();
}
messageInput.addEventListener('input', () => {
  state().draft=messageInput.value;
  persist(selected);
  resizeComposerKeepingPosition();
});
messageInput.addEventListener('compositionstart', () => composing=true);
messageInput.addEventListener('compositionend', () => composing=false);
messageInput.addEventListener('keydown', event => {
  if (touchComposer.matches || event.key!=='Enter' || event.isComposing || composing || event.keyCode===229 || event.metaKey || event.altKey) return;
  const submit=sendKey==='ctrl-enter' ? event.ctrlKey && !event.shiftKey : event.shiftKey && !event.ctrlKey;
  if(submit){event.preventDefault();if(!event.repeat)send();}
});
$('send-button').addEventListener('click',event=>{
  if (event.currentTarget.type!=='button') return;
  event.preventDefault();
  void stopResponse();
});
$('composer').addEventListener('submit',event=> { event.preventDefault(); if (!stoppableRequest(state())) send(); });
retry.addEventListener('click',()=>send(true));
projection.addEventListener('click',async()=> {
  const room=selected, s=state(room), epoch=connectionEpoch;
  if (s.busy || !s.pending || s.receipt?.resume_kind !== 'project_response') return;
  s.pending.projection ??= {id:`projection-${randomUUID()}`,revision:s.receipt.revision};
  if (!persist(room)) { draw(); return; }
  s.busy=true; draw();
  try { await auth.project(room,s.pending); if(epoch===connectionEpoch) await reconcile(room,{fresh:true}); }
  catch(error) { if(epoch===connectionEpoch) failure(error,room); }
  finally { s.busy=false; if(epoch===connectionEpoch) { schedulePoll(room,s); if(room===selected) draw(); } }
});
function proposeRecoveryAction(kind) {
  const s=state();
  if (s.busy || !s.pending) return;
  confirmingAction={kind,room:selected,id:s.pending.id};
  const description=kind==='restart' ? '元入力と生成の未開始を確認した要求だけを再開します。この操作で生成が始まり、通常の接続では費用や外部処理が発生します。保存済み返答の復元とは異なります。' : '前の送信を保留し、新しい発言から会話を続けます。';
  const preview=s.receipt?.request_preview;
  chatMask.render(actionDescription,preview ? `${description} 対象の入力：${preview}` : description);
  actionConfirm.textContent=kind==='restart' ? '生成を開始する' : '会話を続ける';
  draw();
  actionConfirm.focus();
}
restart.addEventListener('click',()=>proposeRecoveryAction('restart'));
continueButton.addEventListener('click',()=>proposeRecoveryAction('continue'));
actionCancel.addEventListener('click',()=>{confirmingAction=null;draw();});
actionConfirm.addEventListener('click',async()=> {
  const proposed=confirmingAction, room=selected, s=state(room), epoch=connectionEpoch;
  if (!proposed || proposed.room!==room || proposed.id!==s.pending?.id || s.busy) return;
  const allowed=proposed.kind==='restart' ? s.receipt?.resume_kind==='restart_generation' : s.receipt?.can_continue;
  if (!allowed) return;
  s.pending.actions ??= {};
  if (s.pending.actions[proposed.kind]?.revision !== s.receipt.revision) s.pending.actions[proposed.kind] = {id:`recovery-${randomUUID()}`,revision:s.receipt.revision};
  if (!persist(room)) {draw();return;}
  s.busy=true; confirmingAction=null; draw();
  try { await auth.recoveryAction(room,s.pending,proposed.kind); if(epoch===connectionEpoch) await reconcile(room,{fresh:true}); }
  catch(error) { if(epoch===connectionEpoch) failure(error,room); }
  finally { s.busy=false; if(epoch===connectionEpoch) {schedulePoll(room,s);if(room===selected)draw();} }
});
$('refresh').addEventListener('click',refresh);
function resetConnection(token) {
  heartbeat?.close();
  reconcileAfter = 0;
  ++connectionEpoch;
  for(const s of states.values()) {clearTimeout(s.timer);clearTimeout(s.manualHistoryTimer);s.regenAbort?.abort();}
  avatarTouchJournal.leave();avatarTouchJournal.reset();
  auth.token=token;prefix=null;bootstrap=null;bootstrapFlight=null;
  states.clear();scrolls.clear();drawnRoom=null;selected='';rooms=[];
  records.reset();appearance.reset();worldBuilder.reset();roomManagement.reset();$('room-select').replaceChildren();$('room-count').textContent='未接続';
  $('avatar-name').textContent='未接続';
  geminiKeys.reset();
  systemSettings.reset();
  providerConnections.reset();
  providerExtras.reset();
  voiceIO?.reset();
  thoughtTranslations.clear();
  thoughtTranslationFlights.clear();
  resetChatSearch();
  tokenUsageSerial+=1;
  $('chat-token-usage').textContent='';
  $('chat-token-usage').hidden=true;
  pastAttachmentsDialog?.close();
  userImageGenDialog?.close();
  for(const dialog of document.querySelectorAll('dialog[open]'))dialog.close();
  setPage('conversation');management.roomChanged();draw();
}
$('authenticate').addEventListener('click',()=> {
  const token=$('owner-token').value.trim();
  storeToken('sessionStorage', '');
  pendingDeviceSave = rememberDevice.checked;
  if (!pendingDeviceSave || savedToken('localStorage') !== token) storeToken('localStorage', '');
  resetConnection(token);refresh();
});
$('owner-token').addEventListener('keydown',event=> {if(event.key==='Enter' && !event.isComposing){event.preventDefault();$('authenticate').click();}});
$('disconnect').addEventListener('click',()=> {
  storeToken('sessionStorage', '');
  storeToken('localStorage', '');
  rememberTab.checked = rememberDevice.checked = false;
  $('owner-token').value='';resetConnection('');
  connection.open=true;
  notice('接続を解除しました。端末の下書きは保持しています。');
});
function selectRoom(room) {
  if (room===selected) return;
  if(currentPage==='conversation')scrolls.set(selected,captureScroll());
  records.capture();clearTimeout(state().timer);avatarTouchJournal.leaveRoom(selected);
  avatarMotion.clearTouch();
  selected=room;$('room-select').value=room;write('selection',selected);voiceIO?.roomChanged();resetChatSearch();
  $('chat-token-usage').textContent='';$('chat-token-usage').hidden=true;
  draw();
  void refreshTokenUsage(room);
  records.roomChanged();appearance.roomChanged();if(currentPage==='settings' && !$('system-settings-detail').hidden) chatBackups.open();management.roomChanged();worldBuilder.roomChanged();if(currentPage==='item-management') selectItemDetail(itemDetail);
  if(currentPage==='animation')animation.open();
  else if(currentPage==='avatar-settings')avatarExpressions.open();
  else if(currentPage==='blink')blinkView.open();
}
$('room-select').addEventListener('change',()=> {
  selectRoom($('room-select').value);
  reconcile();
  closeDrawer({restoreFocus:true});
});
function drawer(open, {restoreFocus=false}={}) {
  const button=$('menu-button'), panel=$('sidebar');
  const wasOpen=!panel.hidden;
  panel.hidden=!open;
  $('drawer-scrim').hidden=!open;
  $('main-content').inert=open;
  document.querySelector('.navigation').inert=open;
  button.setAttribute('aria-expanded',String(open));
  if(open) {$('room-select').focus();roomControls.loadModelSummary();}
  else if(wasOpen && restoreFocus) button.focus();
}
function closeDrawer(options) { drawer(false, options); }
$('menu-button').addEventListener('click',()=>drawer($('sidebar').hidden));
$('drawer-scrim').addEventListener('click',()=>closeDrawer({restoreFocus:true}));
$('close-room-drawer').addEventListener('click',()=>closeDrawer({restoreFocus:true}));
document.addEventListener('keydown',event=> {
  if(event.key==='Escape' && !$('sidebar').hidden && !document.querySelector('dialog[open]')) closeDrawer({restoreFocus:true});
});
connection.addEventListener('keydown',event=>{
  if(event.key==='Escape' && connection.open){
    event.preventDefault();connection.open=false;connection.querySelector('summary').focus();
  }
});
document.addEventListener('pointerdown',event=>{
  if(prefix && connection.open && !connection.contains(event.target))connection.open=false;
});
const workspace = $('conversation-view');
const visualPanel = $('visual-panel');
const paneDivider = $('avatar-pane-divider');
const stackedAvatar = matchMedia('(max-width: 820px)');
const panePreferenceKeys = {width:'avatarPaneWidth', height:'avatarPaneHeight'};
const previousAvatarLayout = preference('conversationLayout',['conversation','avatar'],'conversation') === 'avatar';

function readPaneFraction(key, fallback) {
  try {
    const value = Number(localStorage.getItem('nexusArk.desktop.ui.' + key));
    if (value > 0 && value < 1) return value;
  } catch {}
  return fallback;
}
const avatarPane = {
  width:readPaneFraction(panePreferenceKeys.width, previousAvatarLayout ? .46 : .32),
  height:readPaneFraction(panePreferenceKeys.height, previousAvatarLayout ? .46 : .34),
};
let paneDrag = null;

function changeConversationLayout(change) {
  const saved = currentPage === 'conversation' && drawnRoom === selected ? captureScroll() : null;
  change();
  if (currentPage !== 'conversation') return;
  resizeComposer();
  if (saved) {
    restoreScroll(saved);
    scrolls.set(selected,captureScroll());
  }
  showJumpLatest();
}
function paneLimits() {
  const stacked = stackedAvatar.matches;
  const length = stacked ? workspace.clientHeight : workspace.clientWidth;
  // 初期設定の案内が表示されていても、添付・入力欄の上に会話を残す。
  const keep = stacked ? Math.max(132,workspace.querySelector('.composer-area').offsetHeight +
    $('conversation-mode-status').offsetHeight + 76 + ($('onboarding-banner').offsetHeight ? 48 : 0)) : 336;
  const max = Math.max(0,length - keep - (stacked ? 20 : 16));
  return {key:stacked?'height':'width',length,min:Math.min(max,stacked?120:176),max};
}
function applyAvatarPane() {
  const {key,length,min,max} = paneLimits();
  paneDivider.setAttribute('aria-orientation', key === 'height' ? 'horizontal' : 'vertical');
  if (!length || visualPanel.hidden) return;
  const size = Math.round(Math.min(max,Math.max(min,length*avatarPane[key])));
  const percentage = value => Math.round(100*value/length);
  paneDivider.setAttribute('aria-valuemin',percentage(min));
  paneDivider.setAttribute('aria-valuemax',percentage(max));
  paneDivider.setAttribute('aria-valuenow',percentage(size));
  paneDivider.setAttribute('aria-valuetext',percentage(size)+'%');
  if (workspace.style.getPropertyValue('--avatar-pane-size') !== size+'px') {
    changeConversationLayout(()=>workspace.style.setProperty('--avatar-pane-size',size+'px'));
  }
}
function setPanePixels(pixels) {
  const {key,length,min,max} = paneLimits();
  if (!length || max <= min) return;
  avatarPane[key] = Math.min(max,Math.max(min,pixels))/length;
  applyAvatarPane();
}
function paneSize() { return stackedAvatar.matches ? visualPanel.offsetHeight : visualPanel.offsetWidth; }
function setAvatarPanelVisible(visible) {
  document.body.classList.toggle('visual-hidden',!visible);
  visualPanel.hidden=!visible;
  paneDivider.hidden=!visible;
  $('avatar-toggle').setAttribute('aria-expanded',String(visible));
}

paneDivider.addEventListener('pointerdown',event=>{
  if (paneDrag || !event.isPrimary || event.button !== 0) return;
  const stacked = stackedAvatar.matches;
  paneDrag = {id:event.pointerId,stacked,at:stacked ? event.clientY : event.clientX,size:paneSize(),
    key:stacked?'height':'width',moved:false};
  paneDivider.setPointerCapture(event.pointerId);
  paneDivider.dataset.dragging='';
  event.preventDefault();
  paneDivider.focus({preventScroll:true});
});
paneDivider.addEventListener('pointermove',event=>{
  if (!paneDrag || paneDrag.id !== event.pointerId || paneDrag.stacked !== stackedAvatar.matches) return;
  const difference = paneDrag.stacked ? event.clientY-paneDrag.at : paneDrag.at-event.clientX;
  if (!paneDrag.moved && Math.abs(difference) < 2) return;
  paneDrag.moved = true;
  setPanePixels(paneDrag.size + difference);
});
function finishPaneDrag(event) {
  if (paneDrag?.id !== event.pointerId) return;
  const {moved,key} = paneDrag;
  paneDrag = null;
  delete paneDivider.dataset.dragging;
  if (moved) savePreference(panePreferenceKeys[key],avatarPane[key]);
}
for (const event of ['pointerup','pointercancel','lostpointercapture']) {
  paneDivider.addEventListener(event,finishPaneDrag);
}
paneDivider.addEventListener('keydown',event=>{
  const {key,min,max} = paneLimits();
  const increase = key === 'height' ? 'ArrowDown' : 'ArrowLeft';
  const decrease = key === 'height' ? 'ArrowUp' : 'ArrowRight';
  const step = event.shiftKey ? 72 : 24;
  if (event.key === 'Home') setPanePixels(min);
  else if (event.key === 'End') setPanePixels(max);
  else if (event.key === increase) setPanePixels(paneSize()+step);
  else if (event.key === decrease) setPanePixels(paneSize()-step);
  else return;
  event.preventDefault();
  savePreference(panePreferenceKeys[key],avatarPane[key]);
});

function fitVisibleAvatarWorkspace() {
  const viewport = window.visualViewport;
  const obscured = stackedAvatar.matches && currentPage === 'conversation' &&
    document.activeElement === messageInput && viewport?.scale === 1 &&
    viewport.height < window.innerHeight-1;
  const height = obscured ? Math.floor(viewport.height)+'px' : '';
  if (document.body.style.getPropertyValue('--avatar-visible-height') !== height) {
    changeConversationLayout(()=>{
      if (height) document.body.style.setProperty('--avatar-visible-height',height);
      else document.body.style.removeProperty('--avatar-visible-height');
    });
  }
  applyAvatarPane();
}

const avatarActionToggle = $('avatar-action-toggle');
const avatarActionList = $('avatar-action-list');
function showAvatarActions(open) {
  avatarActionList.hidden=!open;
  avatarActionToggle.setAttribute('aria-expanded',String(open));
}
avatarActionToggle.addEventListener('click',()=>showAvatarActions(avatarActionList.hidden));
avatarActionList.addEventListener('click',event=>{
  if (!event.target.closest('button')) return;
  showAvatarActions(false);
  avatarActionToggle.focus({preventScroll:true});
});
document.addEventListener('pointerdown',event=>{
  if (!avatarActionList.hidden && !$('avatar-actions').contains(event.target)) showAvatarActions(false);
});
$('avatar-actions').addEventListener('keydown',event=>{
  if (event.key !== 'Escape' || avatarActionList.hidden) return;
  event.stopPropagation();
  showAvatarActions(false);
  avatarActionToggle.focus({preventScroll:true});
});

setAvatarPanelVisible(preference('avatarPanel',['shown','hidden'],'hidden')==='shown');
applyAvatarPane();
const observePane = new ResizeObserver(fitVisibleAvatarWorkspace);
observePane.observe(workspace);
observePane.observe($('onboarding-banner'));
observePane.observe(workspace.querySelector('.composer-area'));
stackedAvatar.addEventListener('change',fitVisibleAvatarWorkspace);
window.visualViewport?.addEventListener('resize',fitVisibleAvatarWorkspace);
messageInput.addEventListener('focus',fitVisibleAvatarWorkspace);
messageInput.addEventListener('blur',fitVisibleAvatarWorkspace);
$('avatar-toggle').addEventListener('click',()=>{
  const visible=visualPanel.hidden;
  changeConversationLayout(()=>setAvatarPanelVisible(visible));
  applyAvatarPane();
  savePreference('avatarPanel',visible?'shown':'hidden');
  if(visible) avatarMotion.loadShared();
  else {
    showAvatarActions(false);
    avatarMotion.clearTouch();
    avatarMotion.stopReaction();
  }
});
$('theme-button').addEventListener('click',()=>appearance.toggleTheme());
const records=new RecordsView({api:auth,room:()=>selected,epoch:()=>connectionEpoch,read,write});
const avatarTouchJournal=new AvatarTouchJournal({api:auth,prefix:()=>prefix,notice,
  cheekResult:(result,scope,regionId)=>avatarMotion.receiveCheekStroke(result,scope,regionId),
});
const avatarMotion=new AvatarMotion({
  room:()=>prefix ? selected : '',epoch:()=>connectionEpoch,read,touched:rememberAvatarTouch,
  prepareImage:slot=>avatarExpressions.prepareTouchImage(slot),
  pinImage:slot=>avatarExpressions.pinTouch(slot),
  emotion:()=>state().avatarExpression,
  heartbeatStatus:room=>auth.status(room),
  getSettings:(room,image)=>auth.avatarTouchSettings(room,image),
  contactOptions:(room,body)=>auth.avatarContactOptions(room,body),
  putSettings:(room,image,body)=>auth.saveAvatarTouchSettings(room,image,body),
  cheekActivity:scope=>avatarTouchJournal.continueCheek(selected,scope),
  handOffer:(room,payload)=>auth.handOffer(room,payload),
  handOfferResult:(room,operationId)=>auth.handOfferResult(room,operationId),
  write:(key,value)=>{
    if(!prefix)return false;
    try {localStorage.setItem(prefix+key,JSON.stringify(value));return true;}
    catch {return false;}
  },
});
let appearance;
const blinkMotion=new BlinkMotion(auth,()=>avatarExpressions.renderRuntime(),()=>
  currentPage==='conversation'&&!document.hidden&&!$('visual-panel').hidden&&!$('avatar-panel').hidden&&!avatarMotion.draft);
const blinkView=new BlinkView({
  api:auth,room:()=>prefix ? selected : '',epoch:()=>connectionEpoch,
  name:()=>rooms.find(room=>room.room_id===selected)?.display_name||selected,
  back:()=>setPage(blinkView.target==='stopwatch'?'animation':'conversation'),changed:()=>blinkMotion.reload(),
});
$('blink-stopwatch-open').onclick=()=>setPage('animation');
$('blink-avatar-settings').onclick=()=>setPage('avatar-settings');
$('animation-blink-open').addEventListener('click',()=>{blinkView.target='desktop';setPage('blink');});
document.addEventListener('visibilitychange',()=>{
  avatarExpressions.renderRuntime();
  if(avatarExpressions.active)avatarExpressions.renderEditor();
  if(currentPage==='animation')animation.render();
});
matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change',()=>{
  avatarExpressions.renderRuntime();
  if(currentPage==='animation')animation.render();
});
$('avatar-toggle').addEventListener('click',()=>queueMicrotask(()=>avatarExpressions.renderRuntime()));
const avatarExpressions=new AvatarExpressions({
  refreshAppearance:()=>appearance.refresh(),
  rooms:()=>rooms,
  api:auth,room:()=>prefix ? selected : '',epoch:()=>connectionEpoch,
  name:()=>rooms.find(room=>room.room_id===selected)?.display_name||selected,
  blink:blinkMotion,
  canPlay:()=>currentPage==='conversation'&&!document.hidden&&!$('visual-panel').hidden&&!$('avatar-panel').hidden&&!avatarMotion.draft,
  base:()=>appearance?.activeRoom===selected ? appearance.images.avatar : null,
  syncTouch:(key,view)=>avatarMotion.sync(key,view),
  back:()=>setPage('conversation'),
  animation:()=>{blinkView.target='desktop';setPage('blink');},
});
function renderAvatarExpressions(s) {
  avatarExpressions.renderRuntime({
    thinking:Boolean(s.pending && ['sending','waiting'].includes(s.phase)),
    reply:s.avatarReply,
  });
}
appearance=new AppearanceView({api:auth,room:()=>selected,epoch:()=>connectionEpoch,read,write,avatarChanged:key=>{if(appearance)renderAvatarExpressions(state());else avatarMotion.sync(key);},storageKey:key=>prefix?prefix+key:null,open:()=>{setPage('settings');appearance.selectCategory('appearance');},openAvatarSettings:()=>setPage('avatar-settings'),name:()=>rooms.find(room=>room.room_id===selected)?.display_name||selected});
chatMask.bindSettings();
appearance.memoryContext=new MemoryContextView({
  api:auth,host:$('memory-context-detail'),room:()=>prefix?selected:'',epoch:()=>connectionEpoch,
  back:()=>appearance.closeDetail(),name:()=>appearance.name(),
  openKnowledge:()=>{setPage('management');management.showCategory('knowledge');},
});
const thoughtTranslations=new Map();
const thoughtTranslationFlights=new Set();
async function translateMessageThought(thoughtKey,row,thoughtsEl) {
  const source=row._message?.thoughts;
  const room=selected, epoch=connectionEpoch;
  if(!source || !room || !prefix || thoughtTranslationFlights.has(thoughtKey)) return;
  const btn=thoughtsEl.querySelector('.chat-thoughts-actions .soft-button');
  const status=thoughtsEl.querySelector('.chat-thoughts-status');
  const output=thoughtsEl.querySelector('.chat-thoughts-translation');
  thoughtTranslationFlights.add(thoughtKey);
  if(btn) btn.disabled=true;
  if(status) status.textContent='思考ログを翻訳中…';
  try {
    const result=await auth.translateThoughts(room,source);
    if(epoch!==connectionEpoch || room!==selected) return;
    const translated=typeof result?.text==='string' ? result.text.trim() : '';
    if(!translated) throw new Error('empty translation');
    thoughtTranslations.set(thoughtKey,translated);
    chatMask.renderLabel(output,translated);
    output.hidden=false;
    if(status) status.textContent='';
  } catch(error) {
    if(epoch===connectionEpoch && room===selected && status) {
      status.textContent=error?.apiMessage || '思考ログを翻訳できませんでした。';
    }
  } finally {
    thoughtTranslationFlights.delete(thoughtKey);
    if(btn) btn.disabled=false;
  }
}
const voiceIO=new VoiceIOController({
  api:auth,
  room:()=>prefix?selected:'',
  epoch:()=>connectionEpoch,
  onTranscript:transcript=>{
    if(!prefix || !selected) return;
    const s=state();
    const current=messageInput.value;
    const next=current && !/\s$/.test(current) ? `${current}\n${transcript}` : `${current}${transcript}`;
    s.draft=next.slice(0,12000);
    messageInput.value=s.draft;
    resizeComposer();
    persist(selected);
    messageInput.focus({preventScroll:true});
  },
  onStatus:(msg,isError)=>{
    if(selected) notifyMessageAction(selected,msg);
    if(isError && $('conversation-voice-detail') && !$('conversation-voice-detail').hidden) {
      const sampleStatus=$('tts-sample-status');
      if(sampleStatus) sampleStatus.textContent=msg;
    }
  },
});
$('voice-record-button').addEventListener('click',()=>{
  closeComposerTools();
  void voiceIO.toggleRecording();
});
$('voice-file-button').addEventListener('click',()=>{
  closeComposerTools();
  $('voice-audio-file').click();
});
$('voice-audio-file').addEventListener('change',event=>{
  const file=event.target.files?.[0];
  event.target.value='';
  if(file) void voiceIO.transcribeFile(file);
});
// 履歴のDOMとスクロール位置を保ち、文字列マスクの保存設定とは独立して扱う。
function setHistoryConcealed(concealed) {
  closeComposerTools();
  closeMessageMenu();
  if (concealed) resetChatSearch();
  $('conversation-view').classList.toggle('history-concealed', concealed);
  $('messages').inert = concealed;
  $('show-chat-history').hidden = !concealed;
  $('hide-chat-history').hidden = concealed;
  $('open-chat-search').disabled = $('chat-search-toggle').disabled = concealed || !prefix || !selected;
  (concealed ? $('show-chat-history') : composerToolsToggle).focus({preventScroll:true});
}
$('hide-chat-history').addEventListener('click', () => setHistoryConcealed(true));
$('show-chat-history').addEventListener('click', () => setHistoryConcealed(false));
let chatSearchSerial=0;
function resetChatSearch() {
  chatSearchSerial+=1;
  $('chat-search-bar').hidden=true;
  $('chat-search-toggle').setAttribute('aria-expanded','false');
  $('chat-search-input').value='';
  $('chat-search-status').textContent='';
  const list=$('chat-search-results');
  list.replaceChildren();
  list.hidden=true;
}
function toggleChatSearch(open=null) {
  const bar=$('chat-search-bar');
  const nextOpen=open===null ? bar.hidden : Boolean(open);
  bar.hidden=!nextOpen;
  $('chat-search-toggle').setAttribute('aria-expanded',String(nextOpen));
  if(nextOpen) $('chat-search-input').focus({preventScroll:true});
}
$('chat-search-toggle').addEventListener('click',()=>toggleChatSearch());
$('open-chat-search').addEventListener('click',()=>{
  setPage('conversation');
  toggleChatSearch(true);
});
$('chat-search-close').addEventListener('click',()=>toggleChatSearch(false));
$('chat-search-form').addEventListener('submit',async event=>{
  event.preventDefault();
  const room=selected, epoch=connectionEpoch;
  const query=$('chat-search-input').value.trim();
  const status=$('chat-search-status'), list=$('chat-search-results');
  if(!room || !prefix) { status.textContent='ルームに接続してから検索してください。'; return; }
  if(!query) { status.textContent='検索キーワードを入力してください。'; list.replaceChildren(); list.hidden=true; return; }
  const serial=++chatSearchSerial;
  $('chat-search-submit').disabled=true;
  status.textContent='検索中…';
  try {
    const result=await auth.searchChatHistory(room,query,30);
    if(serial!==chatSearchSerial || room!==selected || epoch!==connectionEpoch) return;
    const matches=Array.isArray(result?.matches) ? result.matches : [];
    list.replaceChildren();
    if(!matches.length) {
      status.textContent=`「${result.query || query}」に一致する発言は見つかりませんでした。`;
      list.hidden=true;
      return;
    }
    status.textContent=result.truncated
      ? `${result.total_matches}件中 最新${matches.length}件を表示しています。`
      : `${matches.length}件見つかりました。`;
    for(const item of matches) {
      const li=document.createElement('li');
      const meta=text('div','','chat-search-meta');
      meta.append(
        text('span',item.speaker || item.role || ''),
        text('span',item.timestamp || item.month || ''),
      );
      const excerpt=text('p','','chat-search-excerpt');
      chatMask.renderLabel(excerpt,item.excerpt || '');
      li.append(meta,excerpt);
      list.append(li);
    }
    list.hidden=false;
  } catch(error) {
    if(serial===chatSearchSerial && room===selected && epoch===connectionEpoch) {
      status.textContent=error?.apiMessage || '会話履歴を検索できませんでした。';
    }
  } finally {
    if(serial===chatSearchSerial) $('chat-search-submit').disabled=false;
  }
});
appearance.conversationVoice=new ConversationVoiceView({
  api:auth,host:$('conversation-voice-detail'),room:()=>prefix?selected:'',epoch:()=>connectionEpoch,
  back:()=>appearance.closeDetail(),name:()=>appearance.name(),voiceIO,
  onChanged:()=>{
    if(!prefix || !selected) return;
    const s=state(selected);
    s.history.needsRebase=true;
    void reconcile(selected,{fresh:true});
  },
});
appearance.bindModels(new ModelSettingsView({
  api:auth,host:$('model-settings-detail'),room:()=>prefix?selected:'',epoch:()=>connectionEpoch,
  read,write,back:()=>appearance.closeDetail(),name:()=>appearance.name(),manageKeys:openGeminiKeys,
}), new ModelExtrasView({
  api:auth,host:$('model-extras-detail'),room:()=>prefix?selected:'',epoch:()=>connectionEpoch,
  back:()=>appearance.closeDetail(),
}));
function openGeminiKeys() {
  setPage('settings');
  appearance.selectCategory('keys');
}
const geminiKeys = new GeminiKeysView({
  api:auth, epoch:()=>connectionEpoch, connected:()=>Boolean(prefix),
  back:()=>appearance.closeDetail(),
  openModels:({scope, room_id})=>{
    if(room_id && rooms.some(room=>room.room_id===room_id))selectRoom(room_id);
    appearance.modelSettings.scope=scope;
    appearance.selectCategory('models');
  },
});
const providerConnections = new ProviderConnectionsView({
  api:auth, epoch:()=>connectionEpoch, connected:()=>Boolean(prefix),
  host:$('api-keys-detail'),
});
const providerExtras = new ProviderExtrasView({
  api:auth, epoch:()=>connectionEpoch, connected:()=>Boolean(prefix),
  host:$('api-keys-detail'),
});
const systemSettings = new SystemSettings({
  api:auth,root:$('system-settings-detail'),onBack:()=>appearance.closeDetail(),
  onReconnect:()=>refresh({automatic:true}),
});
const chatBackups = new ChatBackupSettings({
  api:auth,root:$('chat-backup-settings'),
  context:()=>prefix && selected ? {room:selected,epoch:connectionEpoch,
    name:rooms.find(room=>room.room_id===selected)?.display_name || selected} : null,
  restored:async (room,epoch)=>{
    if(epoch!==connectionEpoch) return false;
    const s=state(room);
    s.recovered=null;s.history.needsRebase=true;
    return await reconcile(room,{fresh:true})===true;
  },
});
systemSettings.liteUpdate=new LiteUpdateSettings({
  api:auth,root:$('lite-update-settings'),room:()=>selected,
});
systemSettings.backups=chatBackups;
systemSettings.systemExtras=new SystemExtrasView({
  api:auth,root:$('system-settings-detail'),room:()=>prefix?selected:'',epoch:()=>connectionEpoch,
});
appearance.integrations=new IntegrationsSettingsView({
  api:auth,host:$('integrations-settings-detail'),room:()=>prefix?selected:'',epoch:()=>connectionEpoch,
  back:()=>appearance.closeDetail(),
});
appearance.systemSettings=systemSettings;
appearance.openKeys=()=>{void geminiKeys.load(true);void providerConnections.load();void providerExtras.load();};
$('gemini-key-first-setup').addEventListener('click',openGeminiKeys);
$('onboarding-guide').addEventListener('click', () => $('guide-open').click());
function refreshLocation() {
  appearance.loadImages({fresh:true});
  if(!$('location-panel').hidden) roomControls.loadLocationPanel();
}
function selectVisualTab(name) {
  if(name!=='avatar')avatarMotion.clearTouch();
  for(const id of ['avatar','location']) {
    const tab=$('visual-tab-'+id), active=id===name;
    tab.setAttribute('aria-selected',String(active));
    tab.tabIndex=active ? 0 : -1;
    $(id+'-panel').hidden=!active;
    $('visual-'+id+'-tools').hidden=!active;
    if(active) tab.focus({preventScroll:true});
  }
  showAvatarActions(false);
  avatarExpressions.renderRuntime();
}
$('visual-tab-avatar').onclick=()=>selectVisualTab('avatar');
$('visual-tab-location').onclick=()=>roomControls.openLocationPanel();
visualPanel.querySelector('[role=tablist]').onkeydown=event=>{
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
  event.preventDefault();
  const avatar=event.key==='Home'||(event.key!=='End' && event.target.id==='visual-tab-location');
  $(avatar?'visual-tab-avatar':'visual-tab-location').click();
};
const roomControls = new RoomControls({
  api: auth,
  context: () => prefix && selected && rooms.some(room => room.room_id === selected)
    ? {room: selected, epoch: connectionEpoch} : null,
  showLocation:()=>{
    closeDrawer();
    if(currentPage!=='conversation') setPage('conversation');
    if(visualPanel.hidden) $('avatar-toggle').click();
    selectVisualTab('location');
  },
  locationChanged: location => appearance.locationChanged(location),
  sceneryImageChanged: () => appearance.loadImages({fresh:true}),
});
const itemsContext = () => prefix && selected && rooms.some(room => room.room_id === selected)
  ? {room: selected, epoch: connectionEpoch, state: state()} : null;
const closetView = new ClosetView({api:auth, context:itemsContext});
const itemManagementRoot = $('item-management-view');
let itemManagementView = null;
let itemDetail = null;
const currentItemView = view => Boolean(view && view === itemManagementView &&
  currentPage === 'item-management' && view.room === selected && view.epoch === connectionEpoch);
const itemCreation = new ItemCreation({
  api:auth, read, write, current:currentItemView, view:()=>itemManagementView,
  writable:()=>Boolean(itemsContext()), refresh:()=>{}, onControls:()=>{
    if(itemManagementView) itemCreation.controls(itemManagementView);
  },
});

function showItemManagement(detail = null, fromManagement = false) {
  if (!itemsContext()) return;
  if (currentPage !== 'item-management') setPage('item-management',{fromManagement});
  selectItemDetail(detail);
}

function selectItemDetail(detail) {
  if (currentItemView(itemManagementView) && (itemManagementView.saving || closetView.saving)) return;
  const context = itemsContext();
  if (!context) return;
  if (!currentItemView(itemManagementView)) {
    itemManagementView = {...context, target:'user', saving:false};
    itemCreation.open(context.room);
    $('item-management-room').textContent = rooms.find(room=>room.room_id === context.room)?.display_name || context.room;
  }
  itemDetail = detail || (matchMedia('(max-width:820px)').matches ? null : 'inventory');
  detail = itemDetail;
  itemManagementRoot.classList.toggle('settings-detail-open', Boolean(detail));
  for (const button of itemManagementRoot.querySelectorAll('[data-item-page]')) {
    button.toggleAttribute('aria-current', button.dataset.itemPage === detail);
  }
  $('item-inventory-panel').hidden = detail !== 'inventory';
  $('item-create-panel').hidden = detail !== 'create';
  $('item-closet-host').hidden = detail !== 'closet';
  if (detail === 'inventory') loadManagedInventory();
  if (detail === 'create') itemCreation.controls(itemManagementView);
  if (detail === 'closet') closetView.open();
  else closetView.close(false);
}

async function loadManagedInventory() {
  const view = itemManagementView;
  if (!currentItemView(view)) return;
  const owner = $('item-inventory-owner').value;
  const list = $('item-inventory-list');
  const status = $('item-inventory-status');
  const flight = {};
  view.inventoryFlight = flight;
  const current = () => currentItemView(view) && itemDetail === 'inventory' && view.inventoryFlight === flight;
  list.replaceChildren();
  status.textContent = '所持品を読み込み中…';
  try {
    const snapshot = await auth.managedInventory(view.room);
    if (!current()) return;
    status.textContent = snapshot.items[owner].length ? '' : '所持品がありません。';
    for (const item of snapshot.items[owner]) {
      const card = document.createElement('article');
      card.className = 'management-card';
      const title = document.createElement('h3');
      title.textContent = `${item.name} ×${item.amount}`;
      const description = document.createElement('p');
      description.textContent = item.description || '';
      const actions = document.createElement('div');
      actions.className = 'management-actions';
      for (const [operation, label] of [['edit','編集'],['duplicate','複製'],['delete','削除'],
        ['transfer','受け渡し'],['closet','クローゼットに登録']]) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'text-button';
        button.textContent = label;
        button.onclick = async () => {
          if (!current() || view.saving) return;
          if (operation === 'edit') {
            selectItemDetail('create');
            itemCreation.edit(item, owner, snapshot.revision);
            return;
          }
          if (!window.confirm(`「${item.name}」を${label}しますか？`)) return;
          view.saving = true;
          $('item-inventory-owner').disabled = true;
          try {
            await auth.manageItem(view.room, {owner, revision:snapshot.revision, operation, item_id:item.id});
            if (current()) await loadManagedInventory();
          } catch (error) {
            if (current()) status.textContent = error.apiMessage || '操作を完了できませんでした。';
          } finally {
            view.saving = false;
            if (currentItemView(view)) $('item-inventory-owner').disabled = false;
          }
        };
        actions.append(button);
      }
      card.append(title, description, actions);
      list.append(card);
    }
  } catch {
    if (current()) status.textContent = '所持品を取得できませんでした。';
  }
}
$('item-inventory-owner').addEventListener('change',loadManagedInventory);
for (const button of itemManagementRoot.querySelectorAll('[data-item-page]')) {
  button.onclick = () => selectItemDetail(button.dataset.itemPage);
}
$('item-management-categories').onclick = () => selectItemDetail(null);
$('item-management-back').onclick = () => setPage('management');
$('item-create-new').onclick = () => {
  if (!itemManagementView?.saving) {
    itemCreation.open(itemManagementView.room);
    itemCreation.controls(itemManagementView);
  }
};

const itemsView = new ItemsView({
  api: auth,
  context: itemsContext,
  openCreate: () => showItemManagement('create'),
  openCloset: () => showItemManagement('closet'),
  writable: s => storageOK && s.checked && !s.busy && !s.pending && !s.regenPending && !s.uploading,
  persist, read, write,
  onComplete: (room, added) => {
    if (room !== selected) return;
    draw();
    notice(added ? '使用したアイテムを下書きへ追加しました。' : 'アイテム操作を完了しました。');
    reconcile(room,{fresh:true});
  },
});
const stopwatchMotion=()=>new BlinkMotion(auth,()=>animation.render(),()=>currentPage==='animation'&&!document.hidden,'stopwatch');
const animation=new AvatarAnimationView({
  blink:stopwatchMotion(),gripBlink:stopwatchMotion(),
  editBlink:slot=>{blinkView.target='stopwatch';blinkView.stopwatchSlot=slot;setPage('blink');},
  root:$('animation-view'),api:auth,room:()=>prefix ? selected : '',epoch:()=>connectionEpoch,
  name:()=>rooms.find(room=>room.room_id===selected)?.display_name||selected,
  back:()=>setPage('conversation'),
});
$('avatar-expression-open').addEventListener('click',()=>setPage('avatar-settings'));
$('animation-avatar-settings').addEventListener('click',()=>setPage('avatar-settings'));
const management=new ManagementView({
  onOwnerToken:openOwnerManagement,
  api:auth,root:$('management-view'),rooms:()=>rooms,room:()=>prefix ? selected : '',epoch:()=>connectionEpoch,
  onItemManagement:()=>showItemManagement(null,true),
  onCategory:()=>setPage('management'),
  onAvatarSettings:()=>setPage('avatar-settings'),
  onPersonaSettings:()=>{setPage('room-management');roomManagement.show('persona');},
  onWorldBuilder:()=>setPage('world-builder',{fromManagement:true}),
  onRecord:kind=>{
    if(kind) {records.kind=kind;records.select.value=kind;}
    setPage('records');
  },
  onLocation:()=>roomControls.openLocationPanel({openTemporary:true}),
});
$('lite-settings-shortcut').addEventListener('click', () => management.selectCategory('lite-setup'));
$('open-autonomy-memo').addEventListener('click',()=>{
  closeComposerTools();
  management.extras.openMemo();
});
const worldBuilder=new WorldBuilderView({
  api:auth,root:$('world-builder-view'),room:()=>prefix ? selected : '',epoch:()=>connectionEpoch,
  onBack:()=>setPage('conversation'),
});
const roomManagement=new RoomManagementView({
  api:auth,rooms:()=>rooms,selected:()=>selected,epoch:()=>connectionEpoch,
  onBack:()=>{
    setPage('conversation');
    $('menu-button').focus({preventScroll:true});
  },
  onChanged:async (room, canOpen) => {
    const epoch=connectionEpoch;
    // 作成前に始まったリクエストの一覧で、保存後の一覧を上書きしない。
    if(refreshFlight?.epoch===epoch) await refreshFlight.promise;
    if(epoch!==connectionEpoch || !await refresh({reconcileChat:false}) || epoch!==connectionEpoch) return false;
    if(room===null) return true;
    if(!rooms.some(item=>item.room_id===room)) return false;
    if(canOpen) {
      if(currentPage!=='room-management' || !canOpen()) return false;
      selectRoom(room);
      setPage('conversation');
      $('menu-button').focus({preventScroll:true});
    }
    return true;
  },
});
$('room-management-open').addEventListener('click',()=>{
  closeDrawer();
  setPage('room-management');
});
function applyChatFontSize() {
  const saved=currentPage==='conversation'?captureScroll():scrolls.get(selected);
  document.body.style.setProperty('--chat-font-size',chatFontSize+'px');
  if(currentPage==='conversation'){restoreScroll(saved);showJumpLatest();}
}
function savePreference(key,value) {
  try {
    localStorage.setItem('nexusArk.desktop.ui.'+key,value);
    $('conversation-preferences-status').textContent='このブラウザに保存しました。';
  } catch {
    $('conversation-preferences-status').textContent='このブラウザに保存できませんでした。現在の画面には反映しました。';
  }
}
$('chat-font-size').value=chatFontSize;
$('chat-font-size').addEventListener('change',event=>{
  chatFontSize=event.target.value;applyChatFontSize();savePreference('chatFontSize',chatFontSize);
});
$('send-key').value=sendKey;
$('send-key').addEventListener('change',event=>{
  sendKey=event.target.value;updateSendHint();savePreference('sendKey',sendKey);
});
applyChatFontSize();
$('messages').addEventListener('scroll',showJumpLatest,{passive:true});
new ResizeObserver(showJumpLatest).observe($('messages'));
let composerWidth;
new ResizeObserver(([entry])=>{
  const width=entry.contentRect.width;
  if(composerWidth===width)return;
  composerWidth=width;
  resizeComposerKeepingPosition();
}).observe($('composer'));
matchMedia('(max-width: 820px)').addEventListener('change',()=>appearance.placeImages());
function setPage(page,{fromManagement=false}={}) {
  if(currentPage===page) return;
  heartbeat?.close();
  if(currentPage==='conversation' && drawnRoom===selected) scrolls.set(selected,captureScroll());
  clearFileDrag();
  management.restoreDestination();
  if(currentPage==='world-builder' && page==='conversation') refreshLocation();
  records.close();management.close();closetView.close(false);worldBuilder.close();roomManagement.close();animation.close();blinkView.close();avatarExpressions.close();appearance.closePage();avatarMotion.clearTouch();avatarMotion.stopReaction();showAvatarActions(false);closeMessageMenu();closeComposerTools();closeChatImage();currentPage=page;
  for(const name of ['conversation','records','settings','management','animation','avatar-settings','blink','world-builder','room-management','item-management']) $(name+'-view').hidden=name!==page;
  if(fromManagement) management.mountDestination($(page+'-view'),page==='world-builder'?'world':'items');
  heartbeat?.sync();
  document.body.dataset.view=page;$('page-title').textContent={conversation:'会話',records:'記録',management:'管理',settings:'設定',animation:'アニメーション作成','avatar-settings':'アバター・表情管理',blink:'瞬き','world-builder':'ワールド・ビルダー','room-management':'ルーム','item-management':'管理'}[page];
  $('page-title').classList.toggle('sr-only',page==='conversation'||page==='animation'||page==='avatar-settings'||page==='blink'||page==='room-management');
  $('conversation-name').hidden=page!=='conversation';
  $('avatar-toggle').hidden=updateHistory.hidden=$('chat-search-toggle').hidden=page!=='conversation';
  const navPage = fromManagement || page === 'item-management' ? 'management' : page;
  for(const button of document.querySelectorAll('.navigation [data-page]')) {button.classList.toggle('active',button.dataset.page===navPage);if(button.dataset.page===navPage)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');}
  closeDrawer();
  if(page==='records')records.open();
  else if(page==='management')management.open();
  else if(page==='item-management')selectItemDetail(null);
  else if(page==='world-builder')worldBuilder.open();
  else if(page==='room-management')roomManagement.open();
  else if(page==='settings')appearance.openPage();
  else if(page==='animation')animation.open();
  else if(page==='avatar-settings')avatarExpressions.open();
  else if(page==='blink')blinkView.open();
  else if(page==='conversation') {
    restoringView=true;resizeComposer();draw();restoringView=false;
    reconcile(selected,{fresh:true});
  }
}
for(const button of document.querySelectorAll('.navigation [data-page]')) {
  button.addEventListener('click',()=>setPage(button.dataset.page));
}
$('avatar-location')?.replaceChildren();
let lastReturnReconcile = -Infinity;
function refreshOnReturn() {
  if (prefix && selected && currentPage==='conversation' && !document.hidden && state().phase!=='auth') {
    const now = performance.now();
    if (now - lastReturnReconcile < 400) return;
    lastReturnReconcile = now;
    void reconcile(selected, {fresh:true});
    void refresh({automatic:true, reconcileChat:false});
  } else {
    void refresh({automatic:true});
  }
  if(!$('visual-panel').hidden && currentPage==='conversation')avatarMotion.loadShared();
}
window.addEventListener('online',refreshOnReturn);
window.addEventListener('focus',refreshOnReturn);
window.addEventListener('pageshow',refreshOnReturn);
document.addEventListener('visibilitychange',()=> {
  if(document.visibilityState==='visible')refreshOnReturn();
  else clearTimeout(state().timer);
});
// 展示用URLでだけ読み込む。アプリ本体の認証とルーム選択を使い、USBの自動接続はしない。
if (new URLSearchParams(location.search).get('heartbeat')==='1') {
  const style=document.createElement('link');
  style.rel='stylesheet';
  style.href='./heartbeat_chat.css';
  const stylesReady = new Promise((resolve,reject)=>{
    style.onload=resolve;
    style.onerror=reject;
    document.head.append(style);
  });
  Promise.all([import('./heartbeat_chat.js'),stylesReady]).then(([{mountHeartbeat}])=>{
    heartbeat=mountHeartbeat({
      api:auth, selected:()=>selected,
      speakerName:id=>agentDisplayName(rooms.find(room=>room.room_id===id)),
      present:(slot,hand)=>{
        avatarExpressions.exhibition=slot ? {room:selected,slot} : null;
        avatarExpressions.renderRuntime();
        avatarMotion.exhibitionHand(hand);
      },
      available:()=>{
        if (currentPage!=='conversation' || !selected || !prefix) return false;
        const s=state();
        return s.checked && !s.group && !s.pending && !s.busy && !s.sendBlock && !s.uploading
          && !s.regenPending && !s.mutationPending && $('voice-recording-bar').hidden;
      },
    });
    heartbeat.sync();
  }).catch(()=>notice('鼓動ゲームを読み込めません。配信ファイルを確認してください。'));
}
async function connectOnLaunch() {
  if (launchCode === null) return refresh();
  const epoch = connectionEpoch;
  try {
    const body = JSON.stringify({code:launchCode});
    launchCode = null;
    const result = await fetch('/api/v1/desktop/launch-exchange', {
      method:'POST', headers:{'Content-Type':'application/json'}, body,
      cache:'no-store', redirect:'error', signal:AbortSignal.timeout(10000),
    });
    if (!result.ok) throw new Error();
    const {token} = await result.json();
    if (!token) throw new Error();
    if (epoch !== connectionEpoch) return;
    $('owner-token').value = token;
    rememberTab.checked = true;
    pendingDeviceSave = rememberDevice.checked = false;
    resetConnection(token);
    refresh();
  } catch {
    if (epoch !== connectionEpoch) return;
    notice('自動接続できませんでした。所有者Tokenを入力して接続してください。');
    connection.open = true;
  }
}
draw();
void connectOnLaunch();
