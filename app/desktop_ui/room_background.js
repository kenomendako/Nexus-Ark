import {drafts,tabIdentity} from './background_drafts.js';
const $=id=>document.getElementById(id);
const hash=value=>typeof value==='string' && /^[a-f0-9]{64}$/.test(value);
const sources=['location','upload'];
function snapshot(value,room) {return value?.room_id===room && hash(value.revision) && hash(value.appearance_revision) && sources.includes(value.source) && ['ready','missing','error'].includes(value.image?.status);}
function validDraft(value) {return value && hash(value.base_revision) && hash(value.appearance_revision) && sources.includes(value.source) && typeof value.show==='boolean' && (!value.file || value.file instanceof Blob && value.file.size<=20*1024*1024);}
async function preview(file) {
  if(!file.size || file.size>20*1024*1024)throw Error('静止画は20MiBまでです。');
  const bytes=new Uint8Array(await file.arrayBuffer());
  const ascii=(start,n)=>String.fromCharCode(...bytes.slice(start,start+n));
  const png=bytes[0]===137&&ascii(1,3)==='PNG',jpeg=bytes[0]===255&&bytes[1]===216&&bytes[2]===255,webp=ascii(0,4)==='RIFF'&&ascii(8,4)==='WEBP';
  if(!png&&!jpeg&&!webp)throw Error('PNG・JPEG・WebPの静止画を選んでください。');
  const view=new DataView(bytes.buffer);
  if(png)for(let offset=8;offset+12<=bytes.length;){const length=view.getUint32(offset);if(ascii(offset+4,4)==='acTL')throw Error('アニメーションは対象外です。');offset+=12+length;}
  if(webp)for(let offset=12;offset+8<=bytes.length;){const length=view.getUint32(offset+4,true),kind=ascii(offset,4);if(kind==='ANIM'||kind==='ANMF'||kind==='VP8X'&&(bytes[offset+8]&2))throw Error('アニメーションは対象外です。');offset+=8+length+(length%2);}
  const url=URL.createObjectURL(file);
  try {await new Promise((resolve,reject)=>{const image=new Image();image.onload=()=>image.naturalWidth*image.naturalHeight<=40_000_000?resolve():reject(Error('画像の画素数が表示上限を超えています。'));image.onerror=()=>reject(Error('画像をプレビューできません。'));image.src=url;});return url;}
  catch(error){URL.revokeObjectURL(url);throw error;}
}

export class RoomBackground {
  constructor({api,room,epoch,storageKey,host,changed,refreshAppearance,scope,getDisplay}) {
    Object.assign(this,{api,room,epoch,storageKey,changed,refreshAppearance,scope,getDisplay});this.states=new Map();this.tab=tabIdentity();
    this.image=document.createElement('img');this.image.id='page-uploaded-background';this.image.className='page-scenery';this.image.alt='';this.image.hidden=true;this.image.setAttribute('aria-hidden','true');document.body.prepend(this.image);
    this.root=document.createElement('details');this.root.id='room-background-settings';this.root.className='settings-card appearance-section appearance-background-section';this.root.open=false;
    this.root.innerHTML=`<summary><span class="appearance-section-title">アップロード背景</span></summary><div class="appearance-section-content"><p>このルームの全体背景画像を設定します。背景専用に保存し、チャット添付や現在地・アバターの元画像は変更しません。</p>
      <p id="background-status" role="status"></p><div class="background-previews"><figure><figcaption id="background-saved-label">保存済みのアップロード背景</figcaption><img id="background-saved-preview" alt="保存済み背景" hidden></figure><figure><figcaption id="background-selected-name">未保存の選択はありません</figcaption><img id="background-selected-preview" alt="選択した静止画のプレビュー" hidden></figure></div>
      <label class="settings-field">静止画を選択<input id="background-file" type="file" accept="image/png,image/jpeg,image/webp"></label>
      <label class="settings-field">背景に使う画像<select id="background-source"><option value="location">現在地画像</option><option value="upload">アップロードした画像</option></select></label>
      <label class="settings-inherit"><input id="background-show" type="checkbox">保存時に全体背景を表示する</label>
      <div class="background-actions"><button id="background-save" type="button">背景を保存する</button><button id="background-cancel" type="button">選択を取り消す</button><button id="background-reload" type="button">保存状態を確認</button><button id="background-clear" type="button">アップロード背景を解除</button></div>
      <p>未保存のプレビューはこの画面だけに反映します。解除は保存済み背景の参照だけを外し、元画像は削除しません。</p></div>`;
    host.append(this.root);
    $('background-file').addEventListener('change',()=>{const file=$('background-file').files?.[0];$('background-file').value='';if(file)this.choose(file);});
    $('background-source').addEventListener('change',()=>this.adjust('source',$('background-source').value));
    $('background-show').addEventListener('change',()=>this.adjust('show',$('background-show').checked));
    $('background-save').addEventListener('click',()=>this.save());$('background-cancel').addEventListener('click',()=>this.cancel());
    $('background-reload').addEventListener('click',()=>this.load());$('background-clear').addEventListener('click',()=>this.clear());this.render();
  }
  state() {
    const key=`${this.epoch()}:${this.room()}`;
    if(!this.states.has(key))this.states.set(key,{room:this.room(),epoch:this.epoch(),cacheKey:this.storageKey?.(`background:${this.tab}:${this.room()}`),snapshot:null,draft:null,restored:false,loading:false,saving:false,persisting:false,storageOK:true,conflict:false,serial:0,url:null,selectedUrl:null,message:'保存状態を確認してください。'});
    return this.states.get(key);
  }
  current(s) {return s.epoch===this.epoch() && s.room===this.room() && this.states.get(`${s.epoch}:${s.room}`)===s;}
  dispose(s) {if(s.url)URL.revokeObjectURL(s.url);if(s.selectedUrl)URL.revokeObjectURL(s.selectedUrl);}
  reset() {for(const s of this.states.values())this.dispose(s);this.states.clear();this.image.hidden=true;this.image.removeAttribute('src');this.render();}
  roomChanged() {this.image.hidden=true;this.image.removeAttribute('src');this.render();this.load();}
  async load({afterSave=false,fresh=false}={}) {
    const s=this.state();
    // 別のGET開始後に外観保存が完了した場合、その古いGETの後に一度だけ読み直す。
    if(s.flight)return fresh?s.flight.then(()=>this.current(s)?this.load({afterSave}):null):s.flight;
    if(!s.room||s.saving&&!afterSave||s.selecting||s.persisting)return;
    s.loading=true;this.render();
    s.flight=(async()=>{
      try {
        if(!s.restored){
          try {
            const value=await drafts.get(s.cacheKey);s.restored=true;s.cacheReadFailed=false;s.storageOK=true;
            if(value){if(!validDraft(value))s.invalid=true;
              else {s.draft=value;if(value.file){try{s.selectedUrl=await preview(value.file);}catch{s.invalid=true;}}}}
          } catch {s.cacheReadFailed=true;s.storageOK=false;}
        }
        const value=await this.api.background(s.room);if(s.epoch!==this.epoch())return;
        if(!snapshot(value,s.room))throw Error('background response invalid');
        s.snapshot=value;s.loaded=true;s.conflict=!!s.draft && (s.draft.base_revision!==value.revision || s.draft.appearance_revision!==value.appearance_revision);
        s.message=s.conflict?'別の更新を確認しました。現在の背景と選択内容を保持します。選択を取り消してから選び直してください。':s.draft?'未保存の選択を保持しています。':'保存済みの背景設定を確認しました。';
        if(value.image.status==='ready') {
          try {
            if(!s.url || !hash(value.image.sha256) || s.imageHash!==value.image.sha256) {
              const blob=await this.api.backgroundImage(s.room,value.revision);if(!this.current(s))return;
              const url=URL.createObjectURL(blob);
              try {
                const image=new Image();image.src=url;await image.decode();
                if(!this.current(s)){URL.revokeObjectURL(url);return;}
              } catch(error) {URL.revokeObjectURL(url);throw error;}
              if(s.url)URL.revokeObjectURL(s.url);
              s.url=url;s.imageHash=value.image.sha256;
            }
            s.imageError=false;
          } catch {s.imageError=true;s.message='保存済み背景の取得を確認できません。前回の背景と選択内容を保持します。';}
        } else if(value.image.status==='missing') {if(s.url)URL.revokeObjectURL(s.url);s.url=null;s.imageHash=null;s.imageError=false;}
        else {s.imageError=true;s.message='保存済み背景を取得できません。現在の設定を空として上書きしません。';}
      } catch {if(s.epoch===this.epoch()){s.loaded=false;s.message='背景を取得できません。現在の背景と選択内容を保持し、保存を保留します。';}}
      finally{s.loading=false;s.flight=null;if(this.current(s)){this.render();this.changed();}}
    })();return s.flight;
  }
  newDraft(s) {return {base_revision:s.snapshot.revision,appearance_revision:s.snapshot.appearance_revision,source:s.snapshot.source,show:this.getDisplay(),file:null};}
  async persist(s) {
    s.persisting=true;s.storageOK=false;if(this.current(s))this.render();
    try {if(s.draft)await drafts.put(s.cacheKey,s.draft);else await drafts.remove(s.cacheKey);s.storageOK=true;}
    catch {s.message='選択内容を端末に保持できません。選択ファイルを残して保存を保留します。';}
    finally{s.persisting=false;if(this.current(s))this.render();}
  }
  async choose(file) {
    const s=this.state();if(!s.loaded||s.loading||s.saving||s.selecting||s.persisting||s.invalid||s.cacheReadFailed||typeof this.getDisplay()!=='boolean')return;const serial=++s.serial;s.selecting=true;s.message='静止画のプレビューを確認中…';this.render();
    try {const url=await preview(file);if(serial!==s.serial||s.epoch!==this.epoch()){URL.revokeObjectURL(url);return;}
      if(s.selectedUrl)URL.revokeObjectURL(s.selectedUrl);s.selectedUrl=url;s.draft??=this.newDraft(s);s.draft={...s.draft,file,source:'upload'};
      s.message='静止画を選択しました。まだ保存していません。';await this.persist(s);if(this.current(s)){this.render();this.changed();}
    } catch(error) {if(serial===s.serial&&this.current(s)){s.message=error.message+' 前の背景と選択は保持しています。';this.render();}}
    finally{s.selecting=false;if(this.current(s))this.render();}
  }
  async adjust(key,value) {
    const s=this.state();if(!s.loaded||s.loading||s.saving||s.invalid||s.cacheReadFailed||typeof this.getDisplay()!=='boolean')return;s.draft??=this.newDraft(s);s.draft[key]=value;s.message='背景の未保存プレビューです。';await this.persist(s);if(this.current(s)){this.render();this.changed();}
  }
  async cancel() {
    const s=this.state();if(s.saving||s.persisting||s.selecting)return;s.serial++;s.persisting=true;this.render();
    try {
      await drafts.remove(s.cacheKey);
      s.draft=null;s.invalid=false;s.conflict=false;s.storageOK=true;
      if(s.selectedUrl)URL.revokeObjectURL(s.selectedUrl);s.selectedUrl=null;s.message='選択を取り消しました。';
    } catch {s.message='取消を端末に保存できません。選択内容を保持しています。';}
    finally{s.persisting=false;if(this.current(s)){this.render();this.changed();}}
  }
  async save() {
    const s=this.state();if($('background-save').disabled)return;const draft=s.draft;s.saving=true;this.render();
    try {
      const result=draft.file?await this.api.backgroundUpload(s.room,draft):await this.api.backgroundSelect(s.room,draft);
      if(s.epoch!==this.epoch())return;if(!snapshot(result,s.room))throw Error('background save response invalid');
      s.snapshot=result;s.draft=null;s.conflict=false;s.serial++;if(s.selectedUrl)URL.revokeObjectURL(s.selectedUrl);s.selectedUrl=null;
      await this.persist(s);s.message='背景を保存しました。';
      if(this.current(s)){await this.refreshAppearance();await this.load({afterSave:true});}
    } catch(error) {if(s.epoch===this.epoch()){s.conflict=error.status===409;s.message=s.conflict?'更新が競合しました。現在の背景と選択内容を保持しています。保存状態を確認し、選択を取り消してから選び直してください。':'保存結果を確認できません。現在の背景と選択ファイルを保持しています。';}}
    finally{s.saving=false;if(this.current(s)){this.render();this.changed();}}
  }
  async clear() {
    const s=this.state();if($('background-clear').disabled||!confirm('このルームの保存済みアップロード背景設定だけを解除します。元の画像や他ルームの素材は削除しません。続けますか？'))return;
    s.saving=true;this.render();
    try {const result=await this.api.backgroundClear(s.room,s.snapshot.revision);if(s.epoch!==this.epoch())return;if(!snapshot(result,s.room))throw Error('background clear response invalid');s.snapshot=result;s.conflict=false;s.message='アップロード背景の参照を解除しました。';if(this.current(s))await this.load({afterSave:true});}
    catch(error){if(s.epoch===this.epoch()){s.conflict=error.status===409;s.message='解除結果を確認できません。現在の背景を保持し、保存状態を確認してください。';}}
    finally{s.saving=false;if(this.current(s)){this.render();this.changed();}}
  }
  source() {const s=this.state();return (!s.invalid?s.draft?.source:null)??s.snapshot?.source??'location';}
  display(fallback) {const s=this.state();return s.draft&&!s.invalid?s.draft.show:fallback;}
  apply(show,strength) {
    const s=this.state(),url=s.draft?.file&&!s.invalid?s.selectedUrl:s.url;
    this.image.hidden=!show||this.source()!=='upload'||!url;
    if(url&&this.image.src!==url)this.image.src=url;
    if(!url)this.image.removeAttribute('src');this.image.style.opacity=String(strength/100);
  }
  render() {
    const s=this.state();this.root.hidden=this.scope()!=='room';
    const blocked=!s.loaded||s.loading||s.saving||s.selecting||s.persisting||s.invalid||s.cacheReadFailed||typeof this.getDisplay()!=='boolean';
    $('background-status').textContent=s.loading?'背景を読み込み中…':s.invalid?'端末の選択記録を確認できません。選択を保留し、保存済み背景だけを表示します。':s.cacheReadFailed?'端末の選択記録を取得できません。未保存操作を保留し、保存済み背景だけを表示します。':s.loaded&&typeof this.getDisplay()!=='boolean'?'外観設定を取得できていないため、背景の操作も保留しています。上の「最新の設定を確認」を押してください。':s.message;
    $('background-file').disabled=!!blocked;$('background-source').disabled=!!blocked;$('background-show').disabled=!!blocked;
    $('background-source').value=this.source();$('background-source').querySelector('[value="upload"]').disabled=!s.draft?.file&&s.snapshot?.image.status!=='ready';
    $('background-show').checked=s.draft?.show??this.getDisplay()??false;
    $('background-save').disabled=!!blocked||!s.draft||!s.storageOK||s.conflict||(s.draft.source==='upload'&&!s.draft.file&&s.snapshot?.image.status!=='ready');
    $('background-cancel').disabled=s.saving||s.selecting||s.persisting||(!s.draft&&!s.invalid);$('background-reload').disabled=s.loading||s.saving||s.selecting||s.persisting;
    $('background-clear').disabled=!!blocked||!!s.draft||!s.snapshot||(s.snapshot.image.status==='missing'&&s.snapshot.source==='location');
    for(const [id,url]of [['background-saved-preview',s.url],['background-selected-preview',s.selectedUrl]]) {
      const image=$(id);image.hidden=!url;
      if(url && image.src!==url)image.src=url;
      else if(!url)image.removeAttribute('src');
    }
    $('background-selected-name').textContent=s.draft?.file?`未保存：${s.draft.file.name||'選択した静止画'}`:s.draft?'未保存の背景ソース指定':'未保存の選択はありません';
    $('background-saved-label').textContent=s.imageError&&s.url?'前回取得した背景（最新の取得は未確認）':'保存済みのアップロード背景';
  }
}
