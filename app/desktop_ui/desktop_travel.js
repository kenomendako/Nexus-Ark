import {actionRow, button, element, field, formSection, runAction, status} from './external_sns_controls.js';

// 現在のルームの出発準備と署名付き帰宅を既存Liteの処理へつなぐ。
export class DesktopTravelView {
  constructor(api, root, current) {
    this.api = api;
    this.current = current || (operation => this.operation === operation);
    this.root = root;
    this.external = element('div', '', 'external-sns');
    root.append(this.external);
    this.panel = document.createElement('section');
    this.panel.className='management-card';
    this.panel.innerHTML='<h3>Liteのお出かけ</h3><p role="status"></p><div class="management-actions"></div>';
    root.append(this.panel);
    this.panel.hidden = true;
    this.message=this.panel.querySelector('p');
    this.actions=this.panel.querySelector('div');
  }
  open(room) {
    this.close();
    this.external.append(element('h2', '外部AI持ち出し・帰宅'));
    if (!room) {
      this.external.append(element('p', 'ルームを選択してください。'));
      return;
    }
    const operation = {context: {room}};
    this.operation = operation;
    const send = (path, body) => this.api.get(this.api.roomPath(room, 'desktop-travel/' + path), {
      method:'POST', body:JSON.stringify(body), timeoutMs:90000,
    });
    this.exportSection(send);
    this.returnSection(send);
    void this.load(operation);
  }
  close() {
    this.operation = null;
    this.external.replaceChildren();
    this.actions.replaceChildren();
    this.panel.hidden = true;
  }
  exportSection(send) {
    const prompt = field('システムプロンプト', 'checkbox', true);
    const memory = field('コアメモリを含める', 'checkbox', false);
    const episodic = field('エピソード記憶の日数', 'number', 0);
    episodic.input.min = 0;
    episodic.input.max = 30;
    const recent = field('直近の会話件数', 'number', 0);
    recent.input.min = 0;
    recent.input.max = 40;
    const notice = status();
    const preview = field('持ち出しプレビュー', 'textarea');
    preview.input.rows = 12;
    preview.wrapper.hidden = true;
    const printActions = actionRow(
      button('コピー', async () => {
        try {
          await navigator.clipboard.writeText(preview.input.value);
          notice.textContent = 'コピーしました。';
        } catch {
          preview.input.select();
          notice.textContent = 'プレビューを選択しました。ブラウザのコピー操作を使ってください。';
        }
      }),
      button('Markdown をダウンロード', () => {
        const url = URL.createObjectURL(new Blob([preview.input.value], {type:'text/markdown;charset=utf-8'}));
        const link = element('a');
        link.href = url;
        link.download = 'nexus-ark-outing.md';
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }),
    );
    printActions.hidden = true;
    const prepare = button('持ち出しプレビューを生成', () => {
      preview.wrapper.hidden = true;
      printActions.hidden = true;
      runAction(section, notice, async () => {
        const response = await send('external-export', {
          system_prompt:prompt.input.checked, core_memory:memory.input.checked,
          recent_messages:recent.input.valueAsNumber, episodic_days:episodic.input.valueAsNumber,
        });
        preview.input.value = response.markdown;
        preview.wrapper.hidden = false;
        printActions.hidden = false;
        notice.textContent = '外部AIへ渡す内容を確認してください。';
      });
    }, 'primary');
    const section = formSection('外部AIへ持ち出す', prompt.wrapper, memory.wrapper, episodic.wrapper, recent.wrapper,
      actionRow(prepare), preview.wrapper, printActions, notice);
    this.external.append(section);
  }
  returnSection(send) {
    const file = field('帰宅ログファイル', 'file');
    file.input.accept = '.md,.markdown,.txt';
    const log = field('帰宅ログ（Markdown / TXT）', 'textarea');
    log.input.rows = 6;
    const gemini = field('Gemini 共有URL', 'url');
    const user = field('ユーザーの見出し', 'text', '## USER');
    const agent = field('AIの見出し', 'text', '## AGENT');
    const preview = field('帰宅プレビュー', 'textarea');
    preview.input.readOnly = true;
    preview.input.rows = 8;
    preview.wrapper.hidden = true;
    const notice = status();
    let token;
    let readFile = 0;
    const reset = () => {
      token = null;
      preview.wrapper.hidden = true;
      commit.hidden = true;
    };
    const commit = button('帰宅ログを取り込む', () => runAction(section, notice, async () => {
      const result = await send('external-return/import', {preview_id:token});
      reset();
      notice.textContent = result.duplicate ? 'すでに取り込み済みです。' : `帰宅ログを取り込みました。${result.count} 件。`;
    }), 'primary');
    commit.hidden = true;
    for (const input of [log.input, gemini.input, user.input, agent.input]) input.addEventListener('input', reset);
    file.input.addEventListener('change', async () => {
      const sequence = ++readFile;
      reset();
      const selected = file.input.files[0];
      if (!selected) return;
      if (selected.size > 1200000 || !/\.(md|markdown|txt)$/i.test(selected.name)) {
        notice.textContent = '1.2 MB 以下の Markdown または TXT ファイルを選んでください。';
        return;
      }
      try {
        const data = await selected.arrayBuffer();
        let text;
        try {
          text = new TextDecoder('utf-8', {fatal:true}).decode(data);
        } catch {
          text = new TextDecoder('shift_jis', {fatal:true}).decode(data);
        }
        if (sequence !== readFile) return;
        log.input.value = text;
        gemini.input.value = '';
        notice.textContent = 'ファイルを読み込みました。帰宅ログの内容を確認してください。';
      } catch {
        if (sequence === readFile) notice.textContent = 'ファイルを読み込めませんでした。';
      }
    });
    const confirm = button('帰宅ログを確認', () => {
      reset();
      runAction(section, notice, async () => {
        const response = await send('external-return/preview', {
          text:log.input.value, gemini_url:gemini.input.value, user_header:user.input.value, agent_header:agent.input.value,
        });
        token = response.preview_id;
        preview.input.value = response.messages.map(message =>
          (message.role === 'user' ? 'ユーザー' : 'AI') + '\n' + message.content).join('\n\n');
        preview.wrapper.hidden = false;
        commit.hidden = false;
        notice.textContent = `${response.count} 件を確認できます。`;
      });
    });
    const headings = element('details', '', 'sns-form');
    headings.append(element('summary', 'テキストの見出し設定'), user.wrapper, agent.wrapper);
    const section = formSection('外部AIから帰宅する', file.wrapper, log.wrapper, headings, gemini.wrapper,
      actionRow(confirm), preview.wrapper, actionRow(commit), notice);
    this.external.append(section);
  }
  async load(operation) {
    this.panel.hidden=false;
    this.actions.replaceChildren();
    this.message.textContent='お出かけ状態を確認しています。';
    try {
      const state=await this.api.desktopTravel(operation.context.room);
      if(this.current(operation))this.render(operation,state);
    } catch(error) {
      if(this.current(operation))this.message.textContent=error.apiMessage||'お出かけ状態を確認できません。';
    }
  }
  render(operation,state) {
    if(state.room_id!==operation.context.room)return;
    this.actions.replaceChildren();
    this.message.textContent=state.imported_events!=null ? `帰宅完了。取り込み記録 ${state.imported_events}件。`
      : state.state==='home' ? 'Liteの端末登録を済ませた端末で利用できます。'
      : state.state==='active' ? 'お出かけ中です。会話は端末登録済みのLiteで続けられます。'
      : '出発または帰宅の結果を確認してください。';
    const add=(label,kind,question)=>{
      const button=document.createElement('button');
      button.type='button';button.textContent=label;button.className='secondary-button';
      this.actions.append(button);
      button.addEventListener('click',async()=>{
        if(!this.current(operation)||this.busy||(question&&!window.confirm(question)))return;
        this.busy=true;button.disabled=true;
        this.message.textContent='処理しています…';
        try {
          const value=await this.api.desktopTravel(state.room_id,kind,state.preview_id);
          if(this.current(operation))this.render(operation,value);
        } catch(error) {
          if(this.current(operation)) {
            await this.load(operation);
            if(this.current(operation))this.message.textContent=error.apiMessage||'処理結果を確認できません。「状態を更新」で照合してください。';
          }
        } finally {this.busy=false;}
      });
    };
    if(state.state==='home' && state.preview_id) {
      this.message.textContent='出発準備ができました。持ち出す会話用データはこのルームのペルソナ設定です。';
      add('出発する','depart','このルームをLite用クラウドに登録し、本体での会話を帰宅まで停止します。出発しますか？');
    } else if(state.state==='home') add('出発を準備','prepare');
    else if(state.can_return) add('帰宅して取り込む','return','Liteで送信を終え、未確定の送信がないことを確認してください。 署名を確認し、会話を本体に取り込みます。');
  }
}
