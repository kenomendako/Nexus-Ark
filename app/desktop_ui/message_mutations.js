import {randomUUID} from './crypto_compat.js';
// 発言変更の確認と、通信結果不明時の読取照合。再接続では変更を送らない。
export class MessageMutations {
  constructor({api,state,selected,epoch,persist,changed,refresh,enabled,canRelease,prepare,notify,mount}) {
    Object.assign(this,{api,state,selected,epoch,persist,changed,refresh,enabled,canRelease,prepare,notify,mount});
    this.target=null;
    this.inFlight=new Set();
    this.dialog=document.createElement('dialog');this.dialog.id='message-mutation-dialog';
    this.dialog.setAttribute('aria-labelledby','mutation-title');
    this.dialog.innerHTML='<h2 id="mutation-title"></h2><p id="mutation-scope">対象の1発言だけを変更します。後続発言、作成済みの記憶・感情・行動は巻き戻しません。</p><pre id="mutation-preview"></pre><label id="mutation-input-label">本文<textarea id="mutation-content" rows="7"></textarea></label><p id="mutation-error" role="status"></p><div class="mutation-buttons"><button id="save-message-edit" type="button">保存する</button><button id="confirm-message-delete" type="button">この1発言だけを削除する</button><button id="cancel-message-mutation" type="button">キャンセル</button></div>';
    document.body.append(this.dialog);
    const find=id=>this.dialog.querySelector('#'+id);
    this.scope=find('mutation-scope');this.defaultScope=this.scope.textContent;
    this.title=find('mutation-title');this.preview=find('mutation-preview');this.input=find('mutation-content');
    this.inputLabel=find('mutation-input-label');this.error=find('mutation-error');
    this.input.maxLength=100000;
    this.save=find('save-message-edit');this.remove=find('confirm-message-delete');this.cancel=find('cancel-message-mutation');
    this.notice=document.createElement('p');this.notice.id='message-mutation-notice';this.notice.setAttribute('role','status');
    this.deleteProgress=document.createElement('p');
    this.deleteProgress.className='message-delete-progress';
    this.deleteProgress.setAttribute('role','status');
    this.deleteProgress.textContent='削除中…';
    this.deleteProgress.hidden=true;
    this.checkButton=document.createElement('button');this.checkButton.id='check-message-mutation';this.checkButton.type='button';this.checkButton.textContent='変更結果を確認';
    this.retryButton=document.createElement('button');this.retryButton.id='retry-message-mutation';this.retryButton.type='button';this.retryButton.textContent='同じ変更を確認して再試行';
    this.panel=document.createElement('aside');
    this.panel.className='chat-action-card';
    this.panel.append(this.deleteProgress,this.notice,this.checkButton,this.retryButton);
    this.input.addEventListener('input',()=> {if(this.target) this.target.draft=this.input.value;});
    this.cancel.addEventListener('click',()=>this.close());
    this.dialog.addEventListener('cancel',event=> {event.preventDefault();this.close();});
    this.save.addEventListener('click',()=>this.submit());this.remove.addEventListener('click',()=>this.submit());
    this.checkButton.addEventListener('click',async()=> {const room=this.selected(), epoch=this.epoch();await this.check(room);if(this.selected()===room && this.epoch()===epoch) await this.refresh(room);});
    this.retryButton.addEventListener('click',()=> {
      const pending=this.state().mutationPending;
      if(pending && !pending.busy) this.open(pending.kind,{...pending,id:pending.id,entry_id:pending.id,content:pending.preview,edit_token:pending.edit_token},pending);
    });
  }
  canChange(message,kind) {
    const s=this.state();
    const token=kind==='delete' ? message.delete_token || message.edit_token : message.edit_token;
    return !!token && s.checked && !s.busy && (!s.pending || this.canRelease(message))
      && !s.mutationPending && !s.regenPending;
  }
  recoveryScope(message,recoveryCard) {
    const summary=this.state().summary;
    const card=summary?.reply_card;
    const matches=card && card.client_message_id===message.client_message_id;
    if(!recoveryCard && !matches && !summary?.reply_recovery_candidates?.includes(message.client_message_id)) return this.defaultScope;
    const scope=recoveryCard?'未応答のやりとりとこのカードを削除します。':'この1発言を削除します。';
    if(!matches) return scope+'取り置きがあれば、元の所持品・配置先に戻ります。';
    const uses=Array.isArray(card.food_uses)?card.food_uses:[];
    const reserved=uses.some(item=>item?.state==='reserved');
    const confirmed=uses.some(item=>item?.state==='confirmed'||!item?.state);
    const unknown=uses.some(item=>item?.state && !['reserved','confirmed'].includes(item.state));
    if(unknown || (card?.food_unavailable && !uses.length)) return scope+'アイテムの使用結果は未確認です。';
    if(reserved) return scope+'取り置き中のアイテムは元の所持品・配置先へ戻ります。';
    return confirmed?scope+'使用済みの個数はそのままです。':scope;
  }

  open(kind,message,pending=null,{recoveryCard=false}={}) {
    if(!this.enabled(kind) || (!pending && !this.canChange(message,kind))) return;
    if(kind==='delete' && !pending && message.delete_token) {
      message={...message, edit_token:message.delete_token};
    }
    this.target={room:this.selected(),epoch:this.epoch(),message,kind,draft:pending?.content ?? message.content,pending,busy:false,conflict:false};
    this.title.textContent=kind==='edit'?'発言を編集':'発言を削除';
    this.scope.textContent=kind==='delete'?this.recoveryScope(message,recoveryCard):this.defaultScope;
    this.preview.textContent=message.content;this.input.value=this.target.draft;
    this.inputLabel.hidden=kind!=='edit';this.save.hidden=kind!=='edit';this.remove.hidden=kind!=='delete';
    this.error.textContent='';this.cancel.textContent='キャンセル';this.setBusy(false);
    if(!this.dialog.open) this.dialog.showModal();
    (kind==='edit'?this.input:this.cancel).focus();
  }
  close() {
    if(this.target?.busy) return;
    this.target=null;if(this.dialog.open) this.dialog.close();
  }
  setBusy(busy) {
    if(this.target) this.target.busy=busy;
    this.save.disabled=busy || !!this.target?.conflict;this.remove.disabled=busy || !!this.target?.conflict;
    this.input.disabled=busy;this.cancel.disabled=busy;
  }
  draw() {
    if(this.target && (this.target.room!==this.selected() || this.target.epoch!==this.epoch())) {this.target=null;if(this.dialog.open) this.dialog.close();}
    const s=this.state();
    this.notice.textContent=s.mutationPending ? (s.mutationNotice || '発言の変更結果が未確認です。再接続では再実行せず、結果を確認します。') : '';
    const deleting=Boolean(s.mutationPending?.kind==='delete' && this.inFlight.has(s.mutationPending.action_id));
    this.deleteProgress.hidden=!deleting;
    this.notice.hidden=deleting;
    if(deleting) this.notice.textContent='';
    this.checkButton.hidden=!s.mutationPending || deleting;this.checkButton.disabled=!!s.mutationChecking;
    this.retryButton.hidden=!s.mutationPending?.notApplied || !this.enabled(s.mutationPending.kind) || deleting;this.retryButton.disabled=!!s.mutationChecking;
    this.mount(this.panel,s.mutationPending?.id);
  }
  async applied(room,operation,result,{afterHistory=false}={}) {
    const s=this.state(room), epoch=this.epoch();
    if(s.mutationPending?.action_id!==operation.action_id) return;
    this.changed(room,operation,result);
    if(afterHistory) {
      await this.refresh(room);
      if(epoch!==this.epoch() || s.mutationPending?.action_id!==operation.action_id)return;
    }
    s.mutationPending=null;
    this.persist(room);
    const stillVisible=afterHistory && s.messages?.some(message=>message.entry_id===operation.id);
    this.notify(room,result.deleted
      ? stillVisible?'削除を保存しました。履歴を更新してください。':'この1発言を削除しました。'
      : '編集を保存しました。');
    if(this.target?.room===room) {this.target=null;if(this.dialog.open) this.dialog.close();}
    this.draw();
  }
  async check(room) {
    const s=this.state(room),operation=s.mutationPending,epoch=this.epoch();
    if(!operation || this.inFlight.has(operation.action_id) || s.mutationChecking) return;
    s.mutationChecking=true;this.draw();
    try {
      const result=await this.api.mutationResult(room,operation);
      if(epoch!==this.epoch() || this.inFlight.has(operation.action_id) || s.mutationPending?.action_id!==operation.action_id) return;
      if(result.state==='applied') await this.applied(room,operation,result);
      else if(result.state==='conflict') {
        s.mutationPending=null;this.persist(room);
        this.notify(room,'別の変更を確認しました。最新の発言を読み直してください。');
        this.changed(room,operation,result);
        if(this.target?.room===room) {this.target.conflict=true;this.error.textContent='表示後に発言が変更されています。編集内容は残しています。閉じて最新の発言を確認してください。';this.cancel.textContent='閉じる';this.setBusy(false);}
      } else {
        operation.notApplied=result.state==='not_applied';this.persist(room);
        s.mutationNotice=operation.notApplied ? '現時点で変更を確認できません。同じ変更を再試行する場合も、内容の明示確認が必要です。' : '変更結果を確認できません。記録を保持し、再実行は保留しています。';
      }
      return result;
    } catch {if(epoch===this.epoch()) s.mutationNotice='変更結果を確認できません。記録を保持し、再実行は保留しています。';}
    finally {s.mutationChecking=false;if(epoch===this.epoch()) this.draw();}
  }
  async submit() {
    const target=this.target;
    if(!target || !this.enabled(target.kind) || target.busy || target.conflict || target.room!==this.selected() || target.epoch!==this.epoch()) return;
    if(!target.pending && target.kind==='edit' && target.draft===target.message.content) {this.notify(target.room,'内容は変更されていません。');this.close();this.draw();return;}
    if(target.kind==='edit' && !target.draft.trim()) {this.error.textContent='本文を入力してください。削除は削除メニューで確認してください。';return;}
    if(target.kind==='edit' && target.draft.length>100000) {this.error.textContent='本文が長すぎます。100000文字以内で保存してください。';return;}
    const s=this.state(target.room);
    if(s.pending) {
      this.error.textContent=target.kind==='delete'?'削除できる状態か確認中…':'編集できる状態か確認中…';
      this.setBusy(true);
      const ready=await this.prepare(target.message);
      if(target!==this.target)return;
      this.setBusy(false);
      if(!ready || !this.canChange(target.message,target.kind)) {
        this.error.textContent='状態を確認できませんでした。履歴を更新して確認してください。';
        return;
      }
    }
    const operation=target.pending || {id:target.message.entry_id,edit_token:target.message.edit_token,action_id:`mutation-${randomUUID()}`,kind:target.kind,preview:target.message.content,content:target.kind==='edit'?target.draft:undefined};
    // 不明だった同じ操作の再試行では、保存済み本文を変更しない。
    if(target.pending && target.kind==='edit' && target.draft!==operation.content) {this.error.textContent='結果未確認の操作は同じ本文だけを再試行できます。変更結果を先に確認してください。';return;}
    const previous=s.mutationPending;
    s.mutationPending=operation;target.pending=operation;
    if(!this.persist(target.room)) {s.mutationPending=previous;target.pending=previous;this.error.textContent='変更内容を端末へ保存できないため、送信を止めています。';this.draw();return;}
    this.inFlight.add(operation.action_id);
    s.mutationNotice='変更の保存結果を確認中です。';
    this.error.textContent='保存結果を確認中…';this.setBusy(true);this.draw();
    if(target.kind==='delete' && this.dialog.open) this.dialog.close();
    try {
      const result=await this.api.mutateMessage(target.room,operation);
      if(target.epoch!==this.epoch()) return;
      await this.applied(target.room,operation,result,{afterHistory:target.kind==='delete'});
      if(target.kind!=='delete' && target.epoch===this.epoch()) await this.refresh(target.room);
    } catch(error) {
      this.inFlight.delete(operation.action_id);
      if(target.epoch!==this.epoch()) return;
      if(target===this.target) {
        this.error.textContent=error.status===409 ? '表示後の変更または対象外の発言を確認しました。編集内容は残しています。結果を確認してください。' : '変更結果が不明です。内容を保持し、再実行せず結果を確認します。';
        this.cancel.textContent='閉じる（結果は確認待ち）';
      }
      const observed=await this.check(target.room);
      if(error.status>=400 && error.status<500 && observed?.state==='not_applied' && s.mutationPending?.action_id===operation.action_id) {
        s.mutationPending=null;this.persist(target.room);target.pending=null;
        if(target.kind==='delete') this.notify(target.room,'削除できませんでした。履歴を更新してやり直してください。');
        else {
          s.mutationNotice='変更は保存されていません。内容を確認してやり直してください。';this.cancel.textContent='キャンセル';
        }
      }
    } finally {
      this.inFlight.delete(operation.action_id);
      if(target===this.target) this.setBusy(false);
      this.draw();
    }
  }
}
