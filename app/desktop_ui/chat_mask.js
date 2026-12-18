const STORAGE_KEY='nexusArk.desktop.ui.chatMask.v1';
const MAX_RULES=50;
const MAX_LENGTH=120;

function loadSettings() {
  try {
    const saved=JSON.parse(localStorage.getItem(STORAGE_KEY));
    if(saved && Array.isArray(saved.rules)) {
      const rules=saved.rules.filter(rule=>rule && typeof rule.find==='string' && rule.find.trim()
        && rule.find.length<=MAX_LENGTH && typeof rule.replace==='string' && rule.replace.length<=MAX_LENGTH
        && /^#[0-9a-f]{6}$/i.test(rule.color)).slice(0,MAX_RULES);
      return {enabled:saved.enabled===true,rules};
    }
  } catch {}
  return {enabled:false,rules:[]};
}

export class ChatMask {
  constructor({root, toggle, onChange}) {
    this.root=root;
    this.toggle=toggle;
    this.onChange=onChange;
    this.sources=new WeakMap();
    this.control=document.getElementById('toggle-chat-mask');
    this.control.onclick=()=>this.save({...this.settings,enabled:!this.settings.enabled});
    this.configure(loadSettings());
    window.addEventListener('storage',event=>{
      if(event.storageArea===localStorage && (event.key===STORAGE_KEY || event.key===null)) {
        this.configure(loadSettings());
        this.onChange();
      }
    });
  }

  bindSettings() {
    this.enabled=document.getElementById('chat-mask-enabled');
    this.form=document.getElementById('chat-mask-form');
    this.list=document.getElementById('chat-mask-rules');
    this.status=document.getElementById('chat-mask-status');
    this.find=document.getElementById('chat-mask-find');
    this.replace=document.getElementById('chat-mask-replace');
    this.color=document.getElementById('chat-mask-color');
    this.enabled.checked=this.settings.enabled;
    this.renderRules();
    this.enabled.addEventListener('change',()=>this.save({...this.settings,enabled:this.enabled.checked}));
    this.form.addEventListener('submit',event=>{
      event.preventDefault();
      const find=this.find.value.trim();
      if(!find) {this.status.textContent='元の文字列を入力してください。';return;}
      if(this.rules.has(find)) {this.status.textContent='同じ文字列のルールがあります。';return;}
      if(this.settings.rules.length>=MAX_RULES) {this.status.textContent='登録できるルールは50件までです。';return;}
      const rule={find,replace:this.replace.value,color:this.color.value};
      if(this.save({...this.settings,rules:[...this.settings.rules,rule]})) {
        this.form.reset();
        this.find.focus();
      }
    });
  }

  configure(settings) {
    this.settings=settings;
    this.rules=new Map(settings.rules.map(rule=>[rule.find,rule]));
    const words=[...this.rules.keys()].sort((a,b)=>b.length-a.length);
    // 置換後の文字列は照合し直さず、同じ位置では長いルールを優先する。
    const pattern=words.map(word=>word.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|');
    this.pattern=settings.enabled && pattern ? new RegExp(pattern,'g') : null;
    this.toggle.toggleAttribute('data-mask-active',settings.enabled);
    this.toggle.setAttribute('aria-label',settings.enabled?'入力欄の操作・文字列マスク有効':'入力欄の操作');
    this.control.setAttribute('aria-checked',String(settings.enabled));
    document.getElementById('composer-mask-summary').textContent=
      (settings.enabled?'オン':'オフ')+' · '+settings.rules.length+'件';
    if(this.enabled) {
      this.enabled.checked=settings.enabled;
      this.renderRules();
    }
  }

  save(settings) {
    try {localStorage.setItem(STORAGE_KEY,JSON.stringify(settings));}
    catch {
      this.enabled.checked=this.settings.enabled;
      this.status.textContent='このブラウザに設定を保存できませんでした。';
      return false;
    }
    this.status.textContent='';
    this.configure(settings);
    this.onChange();
    return true;
  }

  renderRules() {
    this.list.replaceChildren();
    for(const rule of this.settings.rules) {
      const item=document.createElement('li');
      const description=document.createElement('span');
      description.textContent=`${rule.find} → `;
      description.append(this.badge(rule,rule.replace || '（空欄）'));
      const remove=document.createElement('button');
      remove.type='button';
      remove.className='text-button';
      remove.textContent='削除';
      remove.setAttribute('aria-label',`${rule.find} のルールを削除`);
      remove.addEventListener('click',()=>{
        if(this.save({...this.settings,rules:this.settings.rules.filter(entry=>entry!==rule)})) this.find.focus();
      });
      item.append(description,remove);
      this.list.append(item);
    }
    this.list.hidden=!this.settings.rules.length;
  }

  badge(rule,label=rule.replace) {
    const span=document.createElement('span');
    span.className='chat-mask-badge';
    span.style.backgroundColor=rule.color;
    span.textContent=label;
    return span;
  }

  plain(value) {
    return this.pattern ? value.replace(this.pattern,match=>this.rules.get(match).replace) : value;
  }

  fragment(source) {
    if(!this.pattern) return document.createTextNode(source);
    const output=document.createDocumentFragment();
    let start=0;
    for(const match of source.matchAll(this.pattern)) {
      output.append(source.slice(start,match.index));
      const rule=this.rules.get(match[0]);
      if(rule.replace) output.append(this.badge(rule));
      start=match.index+match[0].length;
    }
    output.append(source.slice(start));
    return output;
  }

  render(node,value,formatter=null) {
    const source=String(value ?? '');
    this.sources.set(node,{source,formatter});
    node.setAttribute('data-chat-mask-text','');
    node.replaceChildren(formatter ? formatter(source,this) : this.fragment(source));
  }

  renderLabel(node,value) {
    if(this.sources.get(node)?.source!==value) this.render(node,value);
  }

  refresh() {
    for(const node of this.root.querySelectorAll('[data-chat-mask-text]')) {
      const saved=this.sources.get(node);
      if(saved) this.render(node,saved.source,saved.formatter);
    }
  }
}
