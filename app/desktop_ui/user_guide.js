const $ = id => document.getElementById(id);
const dialog = $('user-guide');
const article = $('guide-body');
const toc = $('guide-toc');
const query = $('guide-query');
const results = $('guide-results');
const toolsButton = $('guide-tools');
const narrow = matchMedia('(max-width: 820px)');
const normalize = text => text.normalize('NFKC').toLocaleLowerCase();
const slug = text => normalize(text).replace(/[^\p{L}\p{N}\p{M}_\s-]/gu, '').trim().replace(/\s+/g, '-');
let chapters = new Map();
let activeChapter;
let loading;

function indexChapter(source) {
  // HTMLはサーバー側で生HTMLと画像を無効にした公開ガイドのMarkdownから生成する。
  const template = document.createElement('template');
  template.innerHTML = source.html;
  const used = new Set();
  const sections = [];
  let section = {heading:'', anchor:'', lines:[]};
  const headers = [];
  for (const element of template.content.children) {
    if (/^H[1-6]$/.test(element.tagName)) {
      if (section.heading || section.lines.length) sections.push(section);
      const heading = element.textContent;
      const base = slug(heading) || 'section';
      let anchor = base;
      for (let suffix = 1; used.has(anchor); suffix++) anchor = `${base}-${suffix}`;
      used.add(anchor);
      element.id = `user-guide-heading-${anchor}`;
      element.tabIndex = -1;
      section = {heading, anchor, lines:[]};
      headers.push({...section, level:Number(element.tagName[1])});
    } else {
      const text = element.textContent.replace(/\s+/g,' ').trim();
      if (text) section.lines.push(text);
    }
  }
  if (section.heading || section.lines.length) sections.push(section);
  return {...source, template, headers, sections};
}

function showTools(open) {
  toolsButton.setAttribute('aria-expanded', String(open));
  dialog.classList.toggle('guide-tools-open',open);
}

function navigate(file, anchor='', {focus=true}={}) {
  const chapter = chapters.get(file);
  if (!chapter) return;
  if (chapter !== activeChapter) {
    $('guide-chapter').replaceChildren(chapter.template.content.cloneNode(true));
    activeChapter = chapter;
    for (const details of toc.querySelectorAll('details')) {
      details.open = details.dataset.file === file;
      details.querySelector('summary').toggleAttribute('aria-current', details.open);
    }
  }
  showTools(false);
  const destination = anchor && chapter.headers.find(header => header.anchor === normalize(anchor));
  const heading = destination && $(`user-guide-heading-${destination.anchor}`);
  article.scrollTop = heading ? article.scrollTop + heading.getBoundingClientRect().top - article.getBoundingClientRect().top - 16 : 0;
  if (focus) (heading || article).focus({preventScroll:true});
}

function buildToc() {
  const rows = [];
  for (const chapter of chapters.values()) {
    const details = document.createElement('details');
    details.dataset.file = chapter.file;
    const summary = document.createElement('summary');
    summary.textContent = chapter.title;
    const list = document.createElement('ul');
    for (const heading of [{heading:'章の先頭',anchor:'',level:1}, ...chapter.headers.filter(item=>item.level>1)]) {
      const li = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.className = heading.level > 2 ? 'guide-subheading' : '';
      button.textContent = heading.heading;
      button.onclick = () => navigate(chapter.file, heading.anchor);
      li.append(button);
      list.append(li);
    }
    details.append(summary,list);
    rows.push(details);
  }
  toc.replaceChildren(...rows);
}

function search() {
  const terms = normalize(query.value).trim().split(/\s+/).filter(Boolean);
  const displaySearch = terms.length > 0 && chapters.size > 0;
  results.replaceChildren();
  results.hidden = !displaySearch;
  toc.hidden = displaySearch;
  const status = $('guide-search-status');
  status.textContent = '';
  if (!displaySearch) return;
  const matches = [];
  for (const chapter of chapters.values()) {
    const title = normalize(chapter.title);
    for (const section of chapter.sections) {
      const heading = normalize(section.heading);
      const text = section.lines.join(' ');
      const body = normalize(text);
      if (!terms.every(term => title.includes(term) || heading.includes(term) || body.includes(term))) continue;
      const points = terms.reduce((total,term) => total + (heading.includes(term) ? 3 : 0) + (body.includes(term) ? 1 : 0),0);
      const indexes = terms.map(term=>body.indexOf(term)).filter(index=>index>=0);
      const start = Math.max(0,(indexes.length ? Math.min(...indexes) : 0)-28);
      const end = start+112;
      matches.push({chapter,section,points,excerpt:(start ? '…' : '')+text.slice(start,end)+(text.length>end ? '…' : '')});
    }
  }
  matches.sort((a,b)=>b.points-a.points);
  status.textContent = matches.length ? `${matches.length}件${matches.length>40?' · 上位40件を表示':''}` : '該当する箇所はありません。';
  for (const {chapter,section,excerpt} of matches.slice(0,40)) {
    const li = document.createElement('li'), button = document.createElement('button');
    button.type = 'button';
    const title = document.createElement('strong'), snippet = document.createElement('span');
    title.textContent = section.heading && section.heading !== chapter.title ? `${chapter.title} › ${section.heading}` : chapter.title;
    snippet.textContent = excerpt;
    button.append(title,snippet);
    button.onclick = () => navigate(chapter.file,section.anchor);
    li.append(button);
    results.append(li);
  }
}

async function load() {
  if (loading || chapters.size) return;
  loading = true;
  $('guide-load-status').textContent = 'ガイドを読み込み中…';
  $('guide-retry').hidden = true;
  try {
    const response = await fetch('guide-content', {signal:AbortSignal.timeout(15000)});
    if (!response.ok) throw new Error('Guide unavailable');
    const data = await response.json();
    chapters = new Map(data.chapters.map(source => [source.file,indexChapter(source)]));
    if (!chapters.size) throw new Error('Empty guide');
    buildToc();
    $('guide-load-status').textContent = '';
    navigate(chapters.keys().next().value,'',{focus:false});
    search();
  } catch {
    $('guide-load-status').textContent = 'ガイドを読み込めませんでした。';
    $('guide-retry').hidden = false;
  } finally {
    loading = false;
  }
}

$('guide-open').onclick = () => {
  dialog.showModal();
  $('guide-close').focus({preventScroll:true});
  void load();
};
$('guide-close').onclick = () => dialog.close();
dialog.addEventListener('close',()=>$('guide-open').focus({preventScroll:true}));
$('guide-retry').onclick = () => void load();
toolsButton.onclick = () => {
  const open = toolsButton.getAttribute('aria-expanded') !== 'true';
  showTools(open);
  if (open) query.focus();
};
narrow.addEventListener('change',()=>showTools(false));
query.addEventListener('input',search);
article.addEventListener('click',event => {
  const link = event.target.closest('a[data-guide-file]');
  if (!link) return;
  event.preventDefault();
  navigate(link.dataset.guideFile,link.dataset.guideHeading);
});
