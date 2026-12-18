// 保存本文をDOMに描画する。埋め込みHTML・画像はテキストのまま扱う。
const inlineTokens=/(`([^`\n]+)`|\*\*([^*\n]+)\*\*|__([^_\n]+)__|\*([^*\n]+)\*|(!?)\[([^\]\n]+)\]\((https?:\/\/[^)\s]+)\))/gi;
const listLine=/^\s*([-+*]|\d+[.)])\s+(.+)$/;
const blockType=/^\s*(?:```|#{1,6}\s|>|(?:[-+*]|\d+[.)])\s)/;
const tableRule=/^:?-{3,}:?$/;

function inline(node, text, mask) {
  let cursor=0;
  for(const match of text.matchAll(inlineTokens)) {
    node.append(mask.fragment(text.slice(cursor,match.index)));
    const end=match.index+match[0].length;
    const tag=match[2]?'code':match[3]||match[4]?'strong':match[5]?'em':'a';
    let value=match[2] ?? match[3] ?? match[4] ?? match[5] ?? match[7];
    if(match[6]) node.append(mask.fragment(match[0]));
    else if(tag==='a' && mask.settings.enabled) node.append(mask.fragment(value));
    else {
      const element=document.createElement(tag);
      if(tag==='a') {
        element.href=match[8];
        element.target='_blank';
        element.rel='noopener noreferrer';
      }
      element.append(mask.fragment(value));
      node.append(element);
    }
    cursor=end;
  }
  node.append(mask.fragment(text.slice(cursor)));
}

function cells(line) {
  return line.trim().replace(/^\||\|$/g,'').split('|').map(cell=>cell.trim());
}

function tableRow(section, values, tag, mask) {
  const row=section.insertRow();
  for(const value of values) {
    const cell=document.createElement(tag);
    if(tag==='th') cell.scope='col';
    inline(cell,value,mask);
    row.append(cell);
  }
}

function tableAt(lines, index, parent, mask) {
  if(!lines[index].includes('|') || !lines[index+1]?.includes('|')) return index;
  const header=cells(lines[index]), delimiter=cells(lines[index+1]);
  if(header.length<2 || delimiter.length!==header.length || !delimiter.every(cell=>tableRule.test(cell))) return index;
  const wrapper=document.createElement('div'), table=document.createElement('table');
  wrapper.className='chat-markdown-table';
  tableRow(table.createTHead(),header,'th',mask);
  const body=table.createTBody();
  index+=2;
  while(index<lines.length && lines[index].includes('|') && !blockType.test(lines[index])) {
    const values=cells(lines[index]);
    if(values.length!==header.length) break;
    tableRow(body,values,'td',mask);
    index++;
  }
  wrapper.append(table);
  parent.append(wrapper);
  return index;
}

export function renderChatMarkdown(source, mask) {
  const parent=document.createDocumentFragment();
  const lines=source.split(/\r?\n/);
  for(let index=0;index<lines.length;) {
    const line=lines[index];
    if(!line.trim()) {index++;continue;}
    if(/^\s*```/.test(line)) {
      const pre=document.createElement('pre'), code=document.createElement('code'), body=[];
      while(++index<lines.length && !/^\s*```\s*$/.test(lines[index])) body.push(lines[index]);
      code.append(mask.fragment(body.join('\n')));
      pre.append(code);
      parent.append(pre);
      index++;
      continue;
    }
    const tableEnd=tableAt(lines,index,parent,mask);
    if(tableEnd!==index) {index=tableEnd;continue;}
    const list=listLine.exec(line);
    if(list) {
      const ordered=/^\d/.test(list[1]);
      const listNode=document.createElement(ordered?'ol':'ul');
      if(ordered) listNode.start=Number.parseInt(list[1],10);
      for(let item=list;item && /^\d/.test(item[1])===ordered;item=listLine.exec(lines[++index] ?? '')) {
        const li=document.createElement('li');
        inline(li,item[2],mask);
        listNode.append(li);
      }
      parent.append(listNode);
      continue;
    }
    const heading=/^(#{1,6})\s+(.+)$/.exec(line), quote=/^>\s?(.*)$/.exec(line);
    const block=document.createElement(heading?'h'+heading[1].length:quote?'blockquote':'p');
    if(heading || quote) {
      inline(block,heading?.[2] ?? quote[1],mask);
      index++;
    } else {
      const body=[line];
      while(++index<lines.length && lines[index].trim() && !blockType.test(lines[index])) {
        if(lines[index].includes('|') && lines[index+1]?.includes('|') && cells(lines[index+1]).every(cell=>tableRule.test(cell))) break;
        body.push(lines[index]);
      }
      inline(block,body.join('\n'),mask);
    }
    parent.append(block);
  }
  return parent;
}
