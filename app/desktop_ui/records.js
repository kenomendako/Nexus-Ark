import {ResearchThreads, EditableQuestions, EditableWorkingMemory} from './records_research_working.js';
import {RichEmotions} from './records_emotions.js';
import {MonthlyRawLog} from './records_monthly_log.js';
import {ReadingPanel} from './reading_panel.js';
import {DesktopDiary} from './desktop_diary.js';
import {DesktopIdentity} from './desktop_identity.js';
import {DesktopEntities} from './desktop_entities.js';
import {MemorySearch, MemoryMaintenance} from './desktop_memory_maintenance.js';

// 記録の閲覧と編集。取得失敗・保存競合で下書きの基準を変えない。
const names={diary:'日記',dream:'夢日記',episodic:'エピソード記憶',notepad:'共有メモ帳',creative:'創作ノート',research:'研究ノート',goals:'目標',questions:'問い',actions:'アクションメモリー',working:'ワーキングメモリ'};
const editableNotes=new Set(['notepad','creative','research']);
const isFull=reading=>!reading.latest&&!reading.heading&&!reading.headings_only;
const editId=(s,action)=>s.kind==='notepad'?`${action}-shared-notepad`:`${action}-record-note`;
const readingKinds=new Set(['letters','drafts']);
const indexedNotes=new Set(['diary','dream','episodic','creative','research']);
const modes={latest:{latest:true},headings:{headings_only:true},full:{}};
const filteredText=s=>s.search&&!s.note.content.toLocaleLowerCase().includes(s.search.toLocaleLowerCase())?'この本文に一致する言葉はありません。':s.note.content;
const el=(tag,value='',cls='')=>{const node=document.createElement(tag);node.textContent=value;node.className=cls;return node;};
export class RecordsView {
  constructor({api,room,epoch,read,write}) {
    Object.assign(this,{api,room,epoch,read,write});this.states=new Map();this.active=false;this.kind='';
    this.detail=document.getElementById('record-detail');
    this.nav=document.getElementById('records-nav');
    this.select=document.getElementById('record-kind-select');this.search=document.getElementById('record-search');
    this.reader=new ReadingPanel({api,room,epoch,onUnread:count=>{
      if(count===undefined) void this.refreshUnread();
      else this.showUnread(count);
    }});
    this.editViews=new Map([
      ['diary',DesktopDiary], ['identity',DesktopIdentity], ['entities',DesktopEntities], ['memory-search',MemorySearch], ['memory-maintenance',MemoryMaintenance],
      ['monthly-log',MonthlyRawLog], ['research-threads',ResearchThreads], ['questions',EditableQuestions],
      ['working',EditableWorkingMemory], ['emotions',RichEmotions],
    ].map(([kind, View])=>{
      const root=el('section','','external-sns');
      return [kind,{root,view:new View(api,root)}];
    }));
    this.diaryEditing=false;
    for(const option of this.select.options) {
      if(names[option.value]) option.textContent=names[option.value];
    }
    this.select.value=this.kind;
    this.buildNav();
    this.reload=document.getElementById('reload-record');
    this.modes=document.getElementById('record-navigation');
    this.searchToggle=document.getElementById('record-search-toggle');
    this.searchField=document.getElementById('record-search-field');
    this.headingField=document.getElementById('record-heading-field');
    this.heading=document.getElementById('record-heading');
    this.select.addEventListener('change',()=>{this.close();this.kind=this.select.value;this.open();});
    this.reload.addEventListener('click',()=>this.load({compare:Boolean(this.current().draft)}));
    for(const button of this.modes.querySelectorAll('button')) {
      button.addEventListener('click',()=>this.load({reading:modes[button.dataset.recordMode]}));
    }
    this.heading.addEventListener('change',()=>{if(this.heading.value)this.load({reading:{heading:this.heading.value}});});
    this.searchToggle.addEventListener('click',()=>{
      const s=this.current();
      s.searchOpen=!s.searchOpen;
      if(!s.searchOpen) s.search='';
      this.render();
      if(s.searchOpen) this.search.focus();
    });
    this.search.addEventListener('input',()=>{const s=this.current();s.search=this.search.value;const body=this.detail.querySelector('#record-body');if(body&&s.note){const value=filteredText(s);if(body.textContent!==value)body.textContent=value;}});
    this.detail.addEventListener('scroll',()=>{if(this.active && !this.rendering && this.shown) this.shown.scroll=this.detail.scrollTop;});
  }
  current(room=this.room(),kind=this.kind) {
    const key=`${this.epoch()}:${room}:${kind}`;
    if(!this.states.has(key)) this.states.set(key,{room,kind,status:'idle',note:null,draft:editableNotes.has(kind)?this.read(`record-draft:${room}:${kind}`,null):null,
      revision:0,flight:null,saving:false,error:'',notice:'',conflict:false,latest:null,search:'',scroll:0,reading:indexedNotes.has(kind)?modes.latest:modes.full,requested:null,headings:[],searchOpen:false});
    return this.states.get(key);
  }
  capture() {if(this.active && this.shown) this.shown.scroll=this.detail.scrollTop;}
  reset() {this.showUnread(0);this.reader.close();this.closeEditViews();this.diaryEditing=false;this.states.clear();this.shown=null;this.detail.replaceChildren();}
  closeEditViews() {for(const {view} of this.editViews.values()) view.close();}
  close() {this.capture();this.reader.close();this.closeEditViews();this.diaryEditing=false;this.active=false;}
  get editView() {return this.kind==='diary' && !this.diaryEditing ? null : this.editViews.get(this.kind);}
  openEditView() {
    const {root,view}=this.editView;
    this.shown=null;
    this.modes.hidden=this.reload.hidden=this.searchField.hidden=this.searchToggle.hidden=this.headingField.hidden=true;
    this.detail.replaceChildren();
    if(this.kind==='diary') this.detail.append(this.button('日記の閲覧に戻る',()=>{
      this.closeEditViews();this.diaryEditing=false;this.open();void this.load();
    },'','text-button'));
    this.detail.append(root);
    this.detail.scrollTop=0;
    view.open(this.room());
  }
  showUnread(count) {
    this.unreadRequest=null;
    const unread=Number.isInteger(count) && count>0;
    const label=unread ? '未読 '+count+'件' : '';
    const dot=document.getElementById('menu-unread');
    const badge=document.getElementById('letters-unread');
    const item=this.nav.querySelector('[data-record-kind="letters"]');
    dot.hidden=badge.hidden=!unread;
    badge.textContent=label;
    item.classList.toggle('has-unread',unread);
    for(const button of [dot.parentElement,item]) {
      if(unread) button.setAttribute('aria-description','手紙箱 '+label);
      else button.removeAttribute('aria-description');
    }
  }

  async refreshUnread() {
    const room=this.room(), epoch=this.epoch();
    if(!room) return this.showUnread(0);
    const request=this.unreadRequest={};
    let count=0;
    try {
      const result=await this.api.letters(room,{countOnly:true});
      if(result.room_id===room) count=result.unread_count;
    } catch { /* 未読表示の失敗で会話を止めない。 */ }
    if(this.unreadRequest===request && room===this.room() && epoch===this.epoch()) this.showUnread(count);
  }

  roomChanged() {
    this.showUnread(0);
    if(this.active) this.open();
    if(!this.active || this.kind!=='letters') void this.refreshUnread();
  }
  buildNav() {
    if(!this.nav) return;
    this.nav.replaceChildren();
    for(const group of this.select.querySelectorAll('optgroup')) {
      this.nav.append(el('div',group.label,'settings-nav-group'));
      for(const option of group.querySelectorAll('option')) {
        const button=el('button',option.textContent,'records-nav-item');
        button.type='button';
        button.dataset.recordKind=option.value;
        button.addEventListener('click',()=>{
          if(this.kind===option.value) return;
          this.select.value=option.value;
          this.close();
          this.kind=option.value;
          this.open();
        });
        this.nav.append(button);
      }
    }
  }
  syncNav() {
    if(!this.nav) return;
    for(const button of this.nav.querySelectorAll('[data-record-kind]')) {
      if(button.dataset.recordKind===this.kind) button.setAttribute('aria-current','page');
      else button.removeAttribute('aria-current');
    }
  }
  open() {
    this.active=true;
    this.syncNav();
    if(this.editView) {this.openEditView();return;}
    const reading=readingKinds.has(this.kind);
    const selected=this.kind && !reading;
    if(!selected) {
      this.modes.hidden=this.reload.hidden=this.searchField.hidden=this.searchToggle.hidden=this.headingField.hidden=true;
      this.shown=null;
    }
    if (reading) {
      this.shown=null;
      this.detail.replaceChildren(this.reader.root);
      this.detail.scrollTop=0;
      this.reader.load(this.kind);
    } else {
      this.reader.close();
      this.render();
      if(selected && this.current().status==='idle') this.load();
    }
  }
  persist(s) {return this.write(`record-draft:${s.room}:${s.kind}`,s.draft);}
  async load({compare=false,reading}={}) {
    if(!this.kind || readingKinds.has(this.kind) || this.editView) return;
    const s=this.current(),epoch=this.epoch();if(!s.room || s.flight) return s.flight;
    const request=s.draft ? modes.full : (reading ?? s.requested ?? s.reading);
    s.requested=request;
    s.status='loading';s.error='';this.render();
    const operation=(async()=>{
      try {
        const result=await this.api.note(s.room,s.kind,request);
        if(epoch!==this.epoch()) return;
        if(result.room_id!==s.room || result.note_type!==s.kind || typeof result.content!=='string' || !/^[a-f0-9]{64}$/.test(result.content_hash)) throw new Error('record mismatch');
        s.reading=request;
        if (request.headings_only || request.heading) s.headings=result.headings ?? [];
        if (reading) {s.scroll=0;s.search='';s.searchOpen=false;}
        s.note=result;
        s.status=(request.headings_only ? s.headings.length : result.content.trim()) ? 'ready' : 'empty';
        if(s.draft && s.draft.base_hash!==result.content_hash) {s.conflict=true;s.latest=result;s.notice='別の更新を確認しました。編集中の内容を保持しています。';}
        else if(compare) {s.latest=result;s.notice='最新の内容を確認しました。編集の基準は自動で変更しません。';}
      } catch {if(epoch===this.epoch()) {s.status='error';s.error='記録を取得できませんでした。'+(s.draft?'編集内容は保持しています。':'');}}
      finally {s.flight=null;if(epoch===this.epoch() && this.active && this.room()===s.room && this.kind===s.kind) this.render();}
    })();s.flight=operation;return operation;
  }
  button(label,fn,id='',cls='secondary-button') {const button=el('button',label,cls);button.type='button';if(id)button.id=id;button.addEventListener('click',fn);return button;}
  render() {
    if(!this.active || readingKinds.has(this.kind) || this.editView) return;
    if(!this.kind) {
      this.shown=null;
      this.detail.replaceChildren(el('p','表示する記録を選んでください。','record-status'));
      return;
    }
    const s=this.current();this.rendering=true;this.shown=s;this.detail.replaceChildren();this.search.value=s.search;
    this.toolbar(s);
    if(s.kind==='diary' && s.room) this.detail.append(this.button('日記を編集・整理',()=>{
      this.capture();this.diaryEditing=true;this.openEditView();
    }));
    const status=el('p',s.status==='loading'?'読み込み中…':s.status==='error'?s.error:s.status==='empty'?'この記録は空です。':!s.room?'ルームに接続してください。':'','record-status');
    status.id='record-status';status.setAttribute('role','status');this.detail.append(status);
    if(s.notice) {const notice=el('p',s.notice,'record-notice');notice.setAttribute('role','status');this.detail.append(notice);}
    if(s.note?.has_more) {
      this.detail.append(el('p',`${s.note.count}件を表示中。ほかにも記録があります。`,'record-detail-meta'));
    }
    if(s.note) {
      if(s.reading.latest || s.reading.heading) {
        const label=(s.reading.heading || s.note.headings?.[0] || '').match(/^\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?(?= - |$)/)?.[0];
        if(label) this.detail.append(el('p',label,'record-detail-meta'));
      }
      if(s.status==='error'||s.status==='loading') this.detail.append(el('p','以下は前回取得した内容です。','record-detail-meta'));
    }
    if(s.draft) this.editor(s);
    else if(s.note && !s.reading.headings_only) {
      const body=el('div',filteredText(s),'record-text');body.id='record-body';
      this.detail.append(body);
      if(editableNotes.has(s.kind) && isFull(s.reading)) {
        const edit=this.button('編集する',()=>{s.draft={text:s.note.content,base_hash:s.note.content_hash};s.conflict=false;s.latest=null;s.notice='';if(!this.persist(s))s.notice='下書きを端末へ保存できません。保存操作を保留します。';this.render();document.getElementById('record-note-editor')?.focus();},editId(s,'edit'));
        edit.disabled=!['ready','empty'].includes(s.status)||!s.note.editable;this.detail.append(edit);
        if(!s.note.editable)this.detail.append(el('p','この保存形式は閲覧のみです。','record-detail-meta'));
      }
    }
    this.detail.scrollTop=s.scroll;this.rendering=false;
  }
  toolbar(s) {
    const request=s.requested ?? s.reading;
    const disabled=s.status==='loading'||!s.room||Boolean(s.draft);
    const searchAvailable=Boolean(s.note?.content && !s.draft && !s.reading.headings_only);
    this.reload.hidden=false;
    this.reload.disabled=s.status==='loading'||s.saving||!s.room;
    this.reload.setAttribute('aria-label',s.draft?'保存済み本文と比較':'表示中の範囲を再取得');
    this.reload.title=this.reload.getAttribute('aria-label');
    this.modes.hidden=!indexedNotes.has(s.kind);
    for (const button of this.modes.querySelectorAll('button')) {
      const mode=button.dataset.recordMode;
      button.disabled=disabled;
      const active=mode==='latest'?request.latest:mode==='headings'?(request.headings_only || request.heading):isFull(request);
      button.setAttribute('aria-pressed',String(Boolean(active)));
    }
    this.searchToggle.hidden=!searchAvailable;
    this.searchToggle.setAttribute('aria-expanded',String(searchAvailable && s.searchOpen));
    this.searchField.hidden=!searchAvailable || !s.searchOpen;
    this.headingField.hidden=!(s.reading.headings_only || s.reading.heading) || Boolean(s.draft);
    this.heading.replaceChildren(new Option('見出しを選ぶ',''),...[...new Set(s.headings)].map(heading=>new Option(heading,heading)));
    this.heading.value=s.reading.heading || '';
    this.heading.disabled=disabled||!s.headings.length;
  }
  editor(s) {
    const label=el('label',`${names[s.kind]}の編集`);label.htmlFor='record-note-editor';
    const editor=el('textarea');editor.id='record-note-editor';editor.value=s.draft.text;editor.maxLength=150000;editor.rows=14;editor.disabled=s.saving;
    editor.addEventListener('input',()=>{s.draft.text=editor.value;this.persist(s);});this.detail.append(label,editor);
    const actions=el('div','','memo-actions');
    const save=this.button('保存する',()=>this.save(s),editId(s,'save'),'primary-button');save.disabled=s.saving||s.conflict||!['ready','empty'].includes(s.status)||!s.note?.editable;
    const cancel=this.button('キャンセル',()=>{if(s.saving)return;s.draft=null;s.conflict=false;s.latest=null;s.notice='編集をキャンセルしました。';this.persist(s);this.render();},editId(s,'cancel'),'text-button');cancel.disabled=s.saving;
    const copy=this.button('編集内容をコピー',async()=>{try{await navigator.clipboard.writeText(s.draft.text);s.notice='編集内容をコピーしました。';}catch{s.notice='コピーできませんでした。編集欄を選択してコピーしてください。';}this.render();},'copy-notepad-draft','secondary-button');
    actions.append(save,cancel,copy);this.detail.append(actions);
    if(s.latest) {
      this.detail.append(el('h3','サーバーの最新の内容'),el('div',s.latest.content,'record-text record-comparison'));
      const rebase=this.button('最新の内容で編集し直す',()=>{
        if(!confirm('今の編集内容を退避して、表示した最新の本文から編集し直します。続けますか？'))return;
        const previous=s.draft.text;s.draft={text:s.latest.content,base_hash:s.latest.content_hash,previous};s.conflict=false;s.notice='最新の本文を編集基準にしました。元の編集内容も下に保持しています。';s.latest=null;this.persist(s);this.render();
      },'restart-notepad-edit');rebase.disabled=s.saving;this.detail.append(rebase);
    }
    if(s.draft.previous!==undefined) {this.detail.append(el('h3','退避した編集内容'),el('pre',s.draft.previous,'record-text'));}
  }
  async save(s) {
    if(s!==this.current()||s.saving||s.conflict||!s.draft||!['ready','empty'].includes(s.status)||!s.note?.editable) return;
    if(!this.persist(s)) {s.notice='下書きを端末へ保存できないため、保存を止めています。';this.render();return;}
    const epoch=this.epoch(),draft={...s.draft};s.saving=true;s.notice='保存結果を確認中です。';this.render();
    try {
      const result=await this.api.saveNote(s.room,s.kind,{content:draft.text,base_hash:draft.base_hash});
      if(epoch!==this.epoch()) return;
      if(result.room_id!==s.room || result.note_type!==s.kind || result.content!==draft.text.replace(/\r\n?/g,'\n')) throw new Error('saved result mismatch');
      s.note=result;s.reading=s.requested=modes.full;s.status=result.content.trim()?'ready':'empty';s.draft=null;s.latest=null;s.conflict=false;s.notice=`${names[s.kind]}を保存しました。`;this.persist(s);
    } catch(error) {
      if(epoch!==this.epoch())return;
      s.conflict=error.status===409;s.notice=s.conflict?'別の更新と競合しました。編集内容を保持しています。最新の内容と比較してください。':'保存結果を確認できません。編集内容を保持し、自動で再送しません。最新の内容を確認してください。';
    } finally {s.saving=false;if(epoch===this.epoch()&&this.active&&this.room()===s.room&&this.kind===s.kind)this.render();}
  }
}
