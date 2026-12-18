import {randomUUID} from './crypto_compat.js';
// 対象と範囲を確認して、明示操作で一度だけ再生成する。
// 再接続・再読込はGET照合だけを行い、生成を自動で再実行しない。
export class MessageRegeneration {
  constructor({api, state, selected, epoch, persist, changed, refresh, enabled, canRelease, prepare, notify, mount, redraw, openModelSettings, schedulePoll}) {
    Object.assign(this, {api, state, selected, epoch, persist, changed, refresh, enabled, canRelease, prepare, notify, mount, redraw, openModelSettings, schedulePoll});
    this.target = null;
    this.dialog = document.createElement('dialog');
    this.dialog.id = 'message-regeneration-dialog';
    this.dialog.setAttribute('aria-labelledby', 'regeneration-title');
    this.dialog.innerHTML = '<h2 id="regeneration-title">返答を再生成</h2>'
      + '<p id="regeneration-scope">元の返答を保存し、ツールを使わずに今回の返答だけを生成します。保存済みの会話とシステム指示を使い、記憶の追加検索・感情更新・既実行ツールの再実行は行いません。通常のモデル利用料が発生する場合があります。</p>'
      + '<p class="regeneration-preview-progress" role="status" hidden>置き換える範囲を確認中…</p>'
      + '<pre id="regeneration-original"></pre><p id="regeneration-result" role="status"></p>'
      + '<div class="regeneration-buttons"><button id="start-message-regeneration" type="button">生成を開始する</button>'
      + '<button id="apply-message-regeneration" type="button">保存済みの再生成結果を反映</button>'
      + '<button id="discard-message-regeneration" type="button">元の返答を残して終了</button>'
      + '<button id="cancel-message-regeneration" type="button">保留する</button></div>';
    document.body.append(this.dialog);
    const find = id => this.dialog.querySelector(`#${id}`);
    this.title = find('regeneration-title');
    this.scope = find('regeneration-scope');
    this.defaultScope = this.scope.textContent;
    this.previewProgress = this.dialog.querySelector('.regeneration-preview-progress');
    this.original = find('regeneration-original');
    this.result = find('regeneration-result');
    this.start = find('start-message-regeneration');
    this.apply = find('apply-message-regeneration');
    this.discard = find('discard-message-regeneration');
    this.cancel = find('cancel-message-regeneration');
    this.notice = document.createElement('p');
    this.notice.id = 'message-regeneration-notice';
    this.notice.setAttribute('role', 'status');
    this.start.addEventListener('click', () => this.submit('generate'));
    this.apply.addEventListener('click', () => this.submit('apply'));
    this.discard.addEventListener('click', () => this.submit('discard'));
    this.cancel.addEventListener('click', () => this.close());
    this.dialog.addEventListener('cancel', event => { event.preventDefault(); this.close(); });
    this.reopen = document.createElement('button');
    this.reopen.id = 'open-message-regeneration';
    this.reopen.type = 'button';
    this.reopen.textContent = '再生成の状態を確認';
    this.reopen.addEventListener('click', async () => {
      const room=this.selected(), epoch=this.epoch();
      await this.check(room, {manual: true});
      if(room!==this.selected() || epoch!==this.epoch()) return;
      if(this._pending(room) && !this.state(room).regenSubmitting) this._showPending(room);
      this.draw();
      if(!this._pending(room)) await this.refresh();
    });
    this.dismissIssue = document.createElement('button');
    this.dismissIssue.type = 'button';
    this.dismissIssue.textContent = '閉じる';
    this.dismissIssue.addEventListener('click', () => {
      this.state().regenIssue = null;
      this.draw();
    });
    this.panel = document.createElement('aside');
    this.panel.className = 'chat-action-card';
    this.modelSettings = document.createElement('button');
    this.modelSettings.type = 'button';
    this.modelSettings.textContent = 'モデル・API接続を開く';
    this.modelSettings.addEventListener('click', () => this.openModelSettings());
    this.panel.append(this.notice, this.reopen, this.modelSettings, this.dismissIssue);
  }

  _messages(room = this.selected()) { return this.state(room).messages || []; }

  canStart(message) {
    const s = this.state();
    if (!this.enabled() || !message || !['user','agent'].includes(message.role) || !message.entry_id || !message.edit_token || !message.content) return false;
    if (!s.checked || s.history?.hasNewer || s.history?.stale || s.busy || (s.pending && !this.canRelease(message)) || s.mutationPending || s.regenPending) return false;
    const messages = this._messages();
    const index = messages.findIndex(item => item.entry_id === message.entry_id);
    if (index < 0 || index !== messages.length - 1) return false;
    if (message.role === 'user') return this.canRelease(message) || s.summary?.reply_recovery_candidates?.includes(message.client_message_id) === true;
    let previousIndex=index-1;
    while(previousIndex>=0 && messages[previousIndex].role==='system'
        && /^tool_result:(?:examine_item|list_my_items|list_location_items):/.test(messages[previousIndex].speaker)) {
      previousIndex--;
    }
    const previous=messages[previousIndex];
    if(previous?.role!=='user')return false;
    const sourceId=s.summary?.recovered_reply_sources?.[message.client_message_id] || message.client_message_id;
    if (!sourceId || sourceId !== previous.client_message_id) return false;
    // 履歴APIが明示した付加データを安全側で対象外にする。
    if ((message.attachments && message.attachments.length) || (message.thoughts && String(message.thoughts).trim())) return false;
    if ((previous.attachments && previous.attachments.length) || (previous.thoughts && String(previous.thoughts).trim())) return false;
    if (message.tool_calls?.length || message.invalid_tool_calls?.length) return false;
    return true;
  }

  canStartHistory(message) {
    const s=this.state();
    return Boolean(this.enabled() && message && ['user','agent'].includes(message.role) && message.entry_id
      && (message.edit_token||message.delete_token) && s.checked && !s.history?.stale
      && !s.busy && (!s.pending||this.canRelease(message)) && !s.mutationPending && !s.regenPending);
  }

  canOpenMenu(message) {
    return this.canStart(message)||this.canStartHistory(message);
  }

  async openFromMenu(message) {
    if(this.canStart(message)) {
      this.open(message);
      return;
    }
    if(!this.canStartHistory(message))return;
    const target={room:this.selected(),epoch:this.epoch(),message:{...message,edit_token:message.edit_token||message.delete_token},
      history:true,preview:null,busy:false};
    this.target=target;
    this.title.textContent='この発言から再生成';
    this.scope.textContent='';
    this.previewProgress.hidden=false;
    this.original.textContent='';
    this.result.textContent='';
    this.cancel.textContent='キャンセル';
    this.setBusy(false);
    this.start.textContent='再生成して置き換える';
    this.start.disabled=true;
    if(!this.dialog.open)this.dialog.showModal();
    this.cancel.focus();
    try {
      const preview=await this.api.regenerationPreview(target.room,target.message);
      if(this.target!==target||this.selected()!==target.room||this.epoch()!==target.epoch)return;
      target.preview=preview;
      this.original.textContent=preview.user_preview;
      const explanation=[];
      if(preview.attachment_count)explanation.push(`元の画像${preview.attachment_count}枚を使います。`);
      if(preview.replaced_count) {
        explanation.push(`${preview.replaced_count}件を置き換えます。`,
          `最初：${preview.first_replaced}`,`最後：${preview.last_replaced}`);
      } else explanation.push('元の発言のあとに新しい返答を追加します。');
      explanation.push('新しい返答を保存できるまで、元の会話を残します。すでに行ったアイテム操作はそのままです。');
      this.scope.textContent=explanation.join('\n');
      this.start.textContent=preview.replaced_count?'再生成して置き換える':'再生成する';
      this.start.disabled=false;
    } catch(error) {
      if(this.target!==target)return;
      this.scope.textContent='再生成の範囲を確認できませんでした。';
      this.result.textContent=error.apiMessage||'履歴を更新して、もう一度範囲を確認してください。';
    } finally {
      if(this.target===target)this.previewProgress.hidden=true;
    }
  }

  foodScope(message) {
    const card=this.state().summary?.reply_card;
    if(!card || card.client_message_id!==message?.client_message_id) return '';
    const uses=Array.isArray(card.food_uses)?card.food_uses:[];
    const reserved=uses.some(item=>item?.state==='reserved');
    const confirmed=uses.some(item=>item?.state==='confirmed'||!item?.state);
    const unknown=uses.some(item=>item?.state && !['reserved','confirmed'].includes(item.state));
    if(unknown || (card.food_unavailable && !uses.length)) return '使用結果が未確認のアイテムは状態を変えず、確認できた使用時データだけを引き継ぎます。';
    if(reserved && confirmed) return '取り置き中と使用確定済みのアイテム情報を引き継ぎます。取り置き中の消費は新しい返答が正式に保存されるまで確定しません。';
    if(reserved) return '取り置き中のアイテム情報を引き継ぎます。消費は新しい返答が正式に保存されるまで確定しません。';
    if(confirmed) return '保存済みのアイテム使用時データを引き継ぎます。';
    return '';
  }

  showScope(message) {
    const replyOnly=message.role==='user';
    this.title.textContent='返答を再生成';
    this.start.textContent='生成を開始する';
    const foodScope=this.foodScope(message);
    this.scope.textContent=replyOnly?`元の発言を残して、返答だけを再生成します。${foodScope||'前回の記憶検索やツールの結果が保存されていれば、その内容を引き継ぎます。'}`:this.defaultScope;
    this.discard.textContent=replyOnly?'元の発言を残して終了':'元の返答を残して終了';
  }

  open(message) {
    if (!this.canStart(message)) return;
    this.target = {room: this.selected(), epoch: this.epoch(), message, busy: false};
    this.showScope(message);
    this.original.textContent = message.content;
    this.result.textContent = '';
    this.cancel.textContent = '保留する';
    this.setBusy(false);
    if (!this.dialog.open) this.dialog.showModal();
    this.start.focus();
  }

  close(force = false) {
    if (this.target?.busy && !force) return;
    this.target = null;
    this.previewProgress.hidden=true;
    if (this.dialog.open) this.dialog.close();
  }

  _pending(room = this.selected()) { return this.state(room).regenPending; }

  _showPending(room) {
    const pending = this._pending(room);
    if (!pending || this.target) return;
    const message = this._messages(room).find(item => item.entry_id === (pending?.entry_id || pending?.id)) || {
      entry_id: pending?.entry_id || pending?.id,
      content: '対象発言を現在の履歴で確認できません。記録を保持し、サーバーで状態を照合します。',
    };
    this.target = {room, epoch: this.epoch(), message, busy: false};
    this.setBusy(false);
    this.showScope(message);
    this.original.textContent = message.content;
    this.result.textContent = '';
    this.cancel.textContent = '閉じる';
    if (!this.dialog.open) this.dialog.showModal();
  }

  setBusy(value) {
    if (this.target) this.target.busy = value;
    this.start.disabled = value || Boolean(this.target?.history&&!this.target.preview);
    this.apply.disabled = value;
    this.discard.disabled = value;
    this.cancel.disabled = value;
  }

  draw() {
    const room = this.selected();
    const s = this.state(room);
    if (this.target && (this.target.room !== room || this.target.epoch !== this.epoch())) this.close(true);
    const pending = s.regenPending;
    const submitting = Boolean(pending && s.regenSubmitting);
    const unresolved = pending && !submitting;
    const issue = pending ? null : s.regenIssue;
    this.notice.textContent = submitting ? '再生成の応答を待っています。' : unresolved ? s.regenNotice || '再生成の状態を確認できます。' : issue?.message || '';
    this.reopen.hidden = !pending;
    this.reopen.textContent = submitting ? '状態を確認' : '再生成の状態を確認';
    this.dismissIssue.hidden = !issue;
    this.modelSettings.hidden = !['regeneration_original_attachment', 'regeneration_image_unsupported',
      'regeneration_model_setup_failed', 'regeneration_provider_auth_failed'].includes(issue?.reason);
    this.mount(this.panel, pending ? pending.entry_id || pending.id : issue?.entryId);
    this.apply.hidden = !this.enabled() || !pending?.can_apply;
    this.discard.hidden = !this.enabled() || !pending?.can_discard;
    this.start.hidden = !this.enabled() || !!pending;
    if (this.target && pending) {
      this.result.textContent = pending.content || (pending.state === 'prepared' ? '保存済みの結果があります。反映は明示操作です。' : '');
    }
  }

  _savePending(room, operation) {
    const s = this.state(room);
    s.regenPending = operation;
    if (this.persist(room)) return true;
    s.regenPending = null;
    return false;
  }

  async submit(operation) {
    const target = this.target;
    const room = this.selected();
    const s = this.state(room);
    if (!this.enabled() || !target || target.room !== room || target.epoch !== this.epoch() || target.busy || s.busy || s.regenSubmitting) return;
    const pending = s.regenPending;
    if (operation === 'generate' && pending) return;
    if (operation !== 'generate' && (!pending || !pending.action_id)) return;
    if (operation === 'generate' && (target.history ? !target.preview || !this.canStartHistory(target.message)
      : !this.canStart(target.message))) {
      this.result.textContent = '現在の履歴や送信状態では再生成を開始できません。履歴を更新して開き直してください。';
      return;
    }
    if (operation === 'discard' && !pending.can_discard) return;
    if (operation === 'apply' && !pending.can_apply) return;
    if(operation==='generate' && s.pending) {
      this.setBusy(true);
      const ready=await this.prepare(target.message);
      if(target!==this.target)return;
      this.setBusy(false);
      if(!ready || !(target.history ? this.canStartHistory(target.message) : this.canStart(target.message))) {
        this.result.textContent='状態を確認できませんでした。履歴を更新して確認してください。';
        return;
      }
    }
    if (operation === 'discard' && !window.confirm('この再生成を終了しますか？')) return;
    const request = operation === 'generate' ? {
      id: target.message.entry_id, entry_id: target.message.entry_id, edit_token: target.message.edit_token,
      action_id: `regen-${randomUUID()}`, role: target.message.role, confirmed: true, operation,
      preview_revision:target.preview?.revision, state: 'running',
    } : {...pending, operation, confirmed: true};
    if (operation === 'generate' && !this._savePending(room, request)) {
      this.result.textContent = '再生成の記録を端末へ保存できないため、開始を止めています。';
      return;
    }
    const controller = new AbortController();
    s.regenIssue = null;
    s.regenNotice = '';
    s.regenAbort = controller;
    s.regenSubmitting = request.action_id;
    this.close(true);
    this.redraw();
    this.schedulePoll?.(room);
    if (operation === 'generate') this.notify(room, '再生成を開始しました。');
    try {
      const result = operation === 'discard' && pending.state === 'not_started'
        ? {state: 'cancelled', action_id: pending.action_id}
        : await this.api.regenerateMessage(room, request, {signal: controller.signal});
      if (target.epoch === this.epoch()) {
        if (s.regenSubmitting !== request.action_id || controller.signal.aborted) return;
        s.regenSubmitting = null;
        await this.accept(room, result);
        if (room === this.selected()) await this.refresh();
      }
    } catch (error) {
      // POSTの成否が通信断で不明な場合も、同じactionを再送せずGET照合だけを行う。
      if (target.epoch === this.epoch()) {
        if (controller.signal.aborted && s.regenSubmitting !== request.action_id) return;
        s.regenSubmitting = null;
        s.regenNotice = error.status >= 400 && error.status < 500 ? '再生成を開始できませんでした。状態を確認しています。' : '再生成の結果が不明です。記録を保持して保留します。';
        const startError = error.status >= 400 && error.status < 500 ? (error.apiMessage || null) : null;
        if (!error.status || error.status >= 500) request.state = 'checking';
        await this.check(room, {notStartedIsFinal: error.status >= 400 && error.status < 500, startError});
        if (room === this.selected()) await this.refresh();
      }
    } finally {
      if (s.regenAbort === controller) s.regenAbort = null;
      if (s.regenSubmitting === request.action_id) s.regenSubmitting = null;
      if (target.epoch === this.epoch() && room === this.selected()) this.redraw();
    }
  }

  async accept(room, result, startError=null) {
    const s = this.state(room);
    const pending = s.regenPending;
    if (!pending || (result.action_id && result.action_id !== pending.action_id)) return;
    Object.assign(pending, result);
    if (result.state === 'prepared') {
      pending.can_apply = result.can_apply === true;
      pending.can_discard = result.can_discard === true;
      s.regenNotice = '作り直した返答を保存しました。「保存済みの再生成結果を反映」で履歴に反映できます。';
      this.persist(room); this.draw(); return;
    }
    if (['running', 'unknown'].includes(result.state)) {
      pending.can_discard = result.can_discard === true;
      s.regenNotice = result.state === 'running' ? 'サーバーで再生成中です。結果を自動で確認します。' : '再生成の結果を確認できないため保留しています。再実行はしません。';
      this.persist(room); this.draw(); return;
    }
    if (result.state === 'not_started') {
      s.regenIssue = {entryId: pending.entry_id || pending.id, message: startError || '再生成は開始されていません。'};
    } else if (result.state === 'conflict' || result.state === 'failed') {
      const message = result.state === 'conflict' ? '別の画面で会話が更新されたため、再生成結果を反映できませんでした。' :
        `${startError || result.failure_message || '返答を再生成できませんでした。'}元の${pending.role==='user' ? '発言' : '返答'}を保持しています。`;
      s.regenIssue = {entryId: pending.entry_id || pending.id, message, reason:result.reason};
    } else if (result.state === 'applied' || result.state === 'cancelled') {
      this.notify(room,result.state === 'applied' ? '再生成結果を反映しました。' : '再生成を終了しました。');
    } else return;
    s.regenPending = null;
    s.regenNotice = '';
    this.persist(room);
    this.changed(room);
    if (this.target?.room === room) this.close(true);
    this.draw();
  }

  async check(room = this.selected(), {notStartedIsFinal = false, startError = null, manual = false} = {}) {
    const s = this.state(room), pending = s.regenPending;
    if (!pending || s.regenCheckFlight) return s.regenCheckFlight;
    const epoch = this.epoch();
    const abortSubmitting = () => {
      if (s.regenSubmitting === pending.action_id) {
        s.regenAbort?.abort();
        s.regenAbort = null;
        s.regenSubmitting = null;
      }
    };
    const task = (async () => {
      try {
        const result = await this.api.regenerationResult(room, pending);
        if (epoch !== this.epoch() || s.regenPending?.action_id !== pending.action_id) return null;
        if (['applied', 'failed', 'conflict', 'cancelled', 'prepared', 'unknown'].includes(result.state)) {
          abortSubmitting();
          await this.accept(room, result, startError);
        } else if (result.state === 'not_started') {
          if (notStartedIsFinal) {
            abortSubmitting();
            await this.accept(room, result, startError);
          } else if (manual || !s.regenSubmitting) {
            abortSubmitting();
            pending.state = 'not_started';
            pending.can_discard = true;
            this.persist(room);
            s.regenNotice = '開始前の状態を確認しました。保留を解除してやり直すことができます。';
            this.draw();
          }
        } else if (result.state === 'running') {
          if (!s.regenSubmitting) await this.accept(room, result, startError);
        }
        return result;
      } catch {
        if (epoch === this.epoch() && !s.regenSubmitting) { s.regenNotice = '再生成の結果を確認できません。記録を保持し、再実行せず保留しています。'; this.draw(); }
        return null;
      }
    })();
    s.regenCheckFlight = task;
    try { return await task; } finally { if (s.regenCheckFlight === task) s.regenCheckFlight = null; }
  }
}
