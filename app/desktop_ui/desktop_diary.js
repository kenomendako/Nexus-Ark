import {actionRow, button, element, field, runAction, status} from './external_sns_controls.js';

export class DesktopDiary {
  constructor(api, root) {
    this.api = api;
    this.root = root;
  }

  close() {
    this.root.replaceChildren();
  }

  open(room) {
    this.close();
    const panel = element('section', '', 'sns-form');
    const notice = status();
    const editor = element('div', '', 'sns-form');
    const route = this.api.roomPath(room, 'desktop-diary');
    const request = (suffix = '', body, method = 'GET') => this.api.get(route + suffix,
      {method, body:JSON.stringify(body), timeoutMs: method === 'POST' ? 120000 : 10000});
    let mode = 'entry';
    let activeId = null;
    let contentChanged = false;

    const render = data => {
      const toolbar = actionRow(
        button('通常編集', () => switchMode('entry')),
        button('RAW編集', () => switchMode('raw')),
        button('再読み込み', () => {
          if (contentChanged && !confirm('未保存の編集があります。読み直しますか？')) return;
          runAction(panel, notice, async () => {
            render(await request());
            notice.textContent = '日記を読み直しました。';
          });
        }),
      );
      function switchMode(next) {
        if (mode === next || (contentChanged && !confirm('未保存の編集があります。表示を切り替えますか？'))) return;
        mode = next;
        render(data);
      }
      toolbar.children[mode === 'raw' ? 1 : 0].setAttribute('aria-pressed', 'true');
      editor.replaceChildren(toolbar);
      contentChanged = false;
      if (!data.editable) editor.append(element('p', '旧保存先の日記を表示しています。'));
      if (mode === 'raw') {
        editor.append(createEditor('RAW本文', data.content, '', 'RAWを保存', {}));
      } else {
        const entries = [...data.entries].sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id);
        const chosen = entries.find(entry => entry.id === activeId) || entries[0];
        if (chosen) {
          activeId = chosen.id;
          const select = field('日付を選択', 'select', activeId, entries.map(entry => [
            entry.id, entry.date + (entries.filter(item => item.date === entry.date).length > 1 ? ' · ' + (entry.id + 1) : ''),
          ]));
          select.input.setAttribute('aria-label', '日付を選択');
          select.input.addEventListener('change', () => {
            if (contentChanged && !confirm('未保存の編集があります。日付を切り替えますか？')) {
              select.input.value = activeId;
              return;
            }
            activeId = Number(select.input.value);
            render(data);
          });
          editor.append(select.wrapper, createEditor('日記本文', chosen.content, '/entry', '日記を保存', {id:activeId}));
        } else {
          editor.append(element('p', '日付付きの日記がありません。RAW編集で本文を確認できます。'));
        }
      }
      if (data.editable && data.entries.length) editor.append(archiveControls());

      function createEditor(label, value, suffix, submitLabel, fields) {
        const group = element('div', '', 'sns-form');
        const body = field(label, 'textarea', value);
        body.input.rows = mode === 'raw' ? 16 : 10;
        body.input.readOnly = !data.editable;
        body.input.addEventListener('input', () => {
          contentChanged = body.input.value !== value;
        });
        group.append(body.wrapper);
        if (data.editable) group.append(actionRow(button(submitLabel, () =>
          runAction(panel, notice, async () => {
            render(await request(suffix, {...fields, content:body.input.value, base_hash:data.content_hash}, 'PUT'));
            notice.textContent = '日記を保存しました。';
          }), 'primary')));
        return group;
      }
      function archiveControls() {
        const group = element('details', '', 'sns-form');
        const dates = [...new Set(data.entries.map(entry => entry.date))].sort();
        const until = field('アーカイブする日付', 'select', dates[0], dates.map(day => [day, day]));
        until.input.setAttribute('aria-label', 'アーカイブする日付');
        const key = field('Gemini API キー', 'select', data.key_names[0], data.key_names.map(name => [name, name]));
        key.input.setAttribute('aria-label', 'Gemini API キー');
        const confirmation = element('div', '', 'sns-form');
        const resetConfirmation = () => confirmation.replaceChildren();
        until.input.addEventListener('change', resetConfirmation);
        key.input.addEventListener('change', resetConfirmation);
        const preview = button('アーカイブ対象を確認', () => {
          if (contentChanged) {
            notice.textContent = '日記を保存してからアーカイブしてください。';
            return;
          }
          const count = data.entries.filter(item => item.date <= until.input.value).length;
          confirmation.replaceChildren(element('p', until.input.value + ' 以前の日記 ' + count + ' 件を Gemini で要約し、原文を保管します。'),
            actionRow(button('日記をアーカイブ', () => {
              if (contentChanged) {
                notice.textContent = '日記を保存してからアーカイブしてください。';
                return;
              }
              runAction(panel, notice, async () => {
                const result = await request('/archive', {until:until.input.value, key_name:key.input.value,
                  base_hash:data.content_hash, confirmed:true}, 'POST');
                render(result);
                notice.textContent = result.archived_count + ' 件をアーカイブしました。';
              });
            }, 'danger')));
        });
        preview.disabled = !data.key_names.length;
        group.append(element('summary', '古い日記のアーカイブ'), until.wrapper, key.wrapper);
        if (!data.key_names.length) group.append(element('p', '要約に使う Gemini API キーを設定してください。'));
        group.append(actionRow(preview), confirmation);
        return group;
      }
    };
    const reload = () => runAction(panel, notice, async () => {
      render(await request());
      notice.textContent = '';
    });
    editor.append(button('日記を読み込む', reload));
    panel.append(element('h3', '日記の編集・整理'), notice, editor);
    this.root.append(panel);
    reload();
  }
}
