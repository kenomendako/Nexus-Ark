import {actionRow, button, element, field, formSection, runAction, status} from './external_sns_controls.js';

const threadStatuses = [['active', '進行中'], ['paused', '一時停止'], ['archived', '保管済み']];
const questionSources = {motivation:'動機側', purpose:'Purpose Profile'};
const workingStatuses = {
  active:'アクティブ', blocked:'保留', completed:'完了', cancelled:'取消', superseded:'置換済み',
  archived:'保管済み', unregistered:'未登録', unknown:'不明',
};
const lines = value => value.split('\n').map(line => line.trim()).filter(Boolean);

class RecordEditor {
  constructor(api, root) {
    this.api = api;
    this.root = root;
  }

  close() {
    this.root.replaceChildren();
  }

  openPanel(room, endpoint, title, mount) {
    this.close();
    if (!room) return;
    const shell = element('div', '', 'sns-form');
    const notice = status();
    this.root.append(formSection(title, shell, notice));
    const path = this.api.roomPath(room, endpoint);
    const request = (method = 'GET', payload, query = '') =>
      this.api.get(path + query, {method, body:JSON.stringify(payload), timeoutMs:60000});
    const run = work => runAction(shell, notice, work);
    mount(shell, notice, request, run);
  }
}

export class ResearchThreads extends RecordEditor {
  open(room) {
    this.openPanel(room, 'desktop-research-threads', '研究スレッド', (shell, notice, request, run) => {
      const list = element('div', '', 'sns-form');
      const editor = element('div', '', 'sns-form');
      const render = data => {
        editor.replaceChildren();
        if (!data.threads.length) {
          list.replaceChildren(element('p', '研究スレッドはありません。'));
          return;
        }
        const selector = field('研究スレッドを選択', 'select', data.thread?.thread_id,
          [['', '選択してください'], ...data.threads.map(thread => [thread.thread_id, thread.title || thread.thread_id])]);
        const read = () => run(async () => {
          const query = selector.input.value ? '?' + new URLSearchParams({thread_id:selector.input.value}) : '';
          render(await request('GET', undefined, query));
          notice.textContent = '';
        });
        selector.input.addEventListener('change', read);
        list.replaceChildren(selector.wrapper, actionRow(button('研究スレッドを読み込み直す', read)));
        if (!data.thread) return;
        const thread = data.thread;
        const title = field('スレッド名', 'text', thread.title);
        const state = field('研究スレッドの状態', 'select', thread.status || 'active', threadStatuses);
        const priority = field('研究スレッドの優先度', 'number', thread.priority ?? 0.5);
        priority.input.min = 0;
        priority.input.max = 1;
        priority.input.step = '0.01';
        const slot = field('関連するWMスロット', 'text', thread.working_memory_slot);
        const entities = field('関連エンティティ（1行につき1件）', 'textarea', (thread.related_entities || []).join('\n'));
        const questions = field('スレッド内の問い（1行につき1件）', 'textarea', (thread.open_questions || []).join('\n'));
        const next = field('次の行動', 'textarea', thread.next_action);
        const content = field('研究スレッド本文', 'textarea', thread.content);
        content.input.rows = 12;
        const save = button('研究スレッドを保存', () => run(async () => {
          render(await request('PUT', {
            thread_id:thread.thread_id, revision:thread.revision, title:title.input.value,
            status:state.input.value, priority:priority.input.valueAsNumber, working_memory_slot:slot.input.value,
            related_entities:lines(entities.input.value), open_questions:lines(questions.input.value),
            next_action:next.input.value, content:content.input.value,
          }));
          notice.textContent = '研究スレッドを保存しました。';
        }), 'primary');
        editor.append(title.wrapper, state.wrapper, priority.wrapper, slot.wrapper, entities.wrapper,
          questions.wrapper, next.wrapper, content.wrapper, actionRow(save));
      };
      shell.append(list, editor);
      run(async () => {
        render(await request());
        notice.textContent = '';
      });
    });
  }
}

export class EditableQuestions extends RecordEditor {
  open(room) {
    this.openPanel(room, 'desktop-questions', '問い', (shell, notice, request, run) => {
      const render = data => {
        const reload = button('問いを読み込み直す', load);
        shell.replaceChildren(actionRow(reload));
        if (!data.questions.length) shell.append(element('p', '保存された問いはありません。'));
        for (const row of data.questions) {
          const details = element('details', '', 'sns-form');
          const label = [row.topic, questionSources[row.source], row.resolved ? '解決済み' : '未解決'].join(' · ');
          details.append(element('summary', label));
          const info = element('dl');
          for (const [name, value] of row.fields || []) {
            if (name !== '問い') info.append(element('dt', name), element('dd', value));
          }
          if (info.childElementCount) details.append(info);
          const reflection = field('解決時の学び', 'textarea');
          if (!row.resolved && row.source === 'motivation') details.append(reflection.wrapper);
          const act = action => {
            const resolve = action === 'resolve';
            if (!confirm(resolve ? 'この問いを解決済みにしますか？' : 'この問いを削除しますか？')) return;
            run(async () => {
              render(await request('POST', {source:row.source, revision:row.revision, action,
                confirmed:true, reflection:resolve ? reflection.input.value : ''}));
              notice.textContent = resolve ? '問いを解決しました。' : '問いを削除しました。';
            });
          };
          const controls = [];
          if (!row.resolved) controls.push(button('問いを解決', () => act('resolve'), 'primary'));
          controls.push(button('問いを削除', () => act('delete'), 'danger'));
          details.append(actionRow(...controls));
          shell.append(details);
        }
      };
      const load = () => run(async () => {
        render(await request());
        notice.textContent = '';
      });
      load();
    });
  }
}

export class EditableWorkingMemory extends RecordEditor {
  open(room) {
    this.openPanel(room, 'desktop-working-memory', 'ワーキングメモリ', (shell, notice, request, run) => {
      let selected = '';
      let data;
      const render = () => {
        const selector = field('WMスロットを選択', 'select', selected,
          [['', '選択してください'], ...data.slots.map(slot => [slot.name, slot.active ? slot.name + '（選択中）' : slot.name])]);
        selector.input.addEventListener('change', () => {
          selected = selector.input.value;
          render();
        });
        const load = button('ワーキングメモリを読み込み直す', () => run(async () => {
          data = await request();
          render();
          notice.textContent = '';
        }));
        shell.replaceChildren(selector.wrapper, actionRow(load));
        const slot = data.slots.find(item => item.name === selected);
        if (!data.slots.length) shell.append(element('p', '保存されたWMスロットはありません。'));
        const save = (payload, message) => run(async () => {
          data = await request('PUT', payload);
          render();
          notice.textContent = message;
        });
        if (slot) {
          const content = field('WMスロット本文', 'textarea', slot.content);
          content.input.rows = 12;
          const base = {name:slot.name, content_version:slot.content_version};
          shell.append(element('p', '状態 · ' + (workingStatuses[slot.status] || slot.status)), content.wrapper,
            actionRow(button('WMスロットを保存', () => save({action:'save', ...base, content:content.input.value},
              'WMスロットを保存しました。'), 'primary'),
            button('WMスロット本文をクリア', () => {
              if (confirm('選択したWMスロットの本文を空にしますか？')) {
                save({action:'clear', ...base, confirmed:true}, 'WMスロットの本文をクリアしました。');
              }
            }, 'danger')));
        }
        const metadata = field('WMメタデータ（JSON）', 'textarea', JSON.stringify(data.metadata, null, 2));
        metadata.input.rows = 10;
        const metaDetails = element('details', '', 'sns-form');
        metaDetails.append(element('summary', 'WMメタデータを編集'), metadata.wrapper,
          actionRow(button('WMメタデータを保存', () => {
            let parsed;
            try {
              parsed = JSON.parse(metadata.input.value);
            } catch {
              notice.textContent = 'メタデータのJSON形式を確認してください。';
              return;
            }
            save({action:'metadata', metadata:parsed}, 'WMメタデータを保存しました。');
          }, 'primary')));
        shell.append(metaDetails);
      };
      run(async () => {
        data = await request();
        selected = (data.slots.find(slot => slot.active) || data.slots[0])?.name || '';
        render();
        notice.textContent = '';
      });
    });
  }
}
