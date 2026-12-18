import {actionRow, button, element, field, formSection, runAction, status} from './external_sns_controls.js';

export class MonthlyRawLog {
  constructor(api, root) {
    Object.assign(this, {api, root});
  }

  close() { this.root.replaceChildren(); }

  open(room) {
    this.close();
    if (!room) return;
    const path = this.api.roomPath(room, 'desktop-monthly-log');
    const month = field('対象月', 'select');
    const raw = field('月次ログのRAWテキスト', 'textarea');
    raw.input.rows = 18;
    raw.input.readOnly = true;
    const report = element('p', '', 'management-note');
    const notice = status();
    let current;
    const render = data => {
      current = data;
      raw.input.value = data.content;
      raw.input.readOnly = !data.editable;
      save.disabled = !data.editable;
      report.textContent = data.entry_count + ' 件の発言' + (data.editable ? '' : ' · 正式な送信受領・変更記録を含むため閲覧専用');
    };
    const load = async () => {
      current = null;
      raw.input.value = '';
      raw.input.readOnly = true;
      save.disabled = true;
      report.textContent = '';
      if (!month.input.value) {
        notice.textContent = '月次ログはありません。';
        return;
      }
      render(await this.api.get(path + '/' + month.input.value));
      notice.textContent = '';
    };
    const save = button('月次RAWログを保存', () => {
      if (!current?.editable || !confirm(current.month + ' の会話ログを書き換えますか？')) return;
      runAction(card, notice, async () => {
        render(await this.api.get(path + '/' + current.month, {
          method:'PUT', body:JSON.stringify({content:raw.input.value, revision:current.revision, confirmed:true}),
        }));
        notice.textContent = '月次ログを保存しました。';
      });
    }, 'primary');
    save.disabled = true;
    const card = formSection('月次RAWログ', month.wrapper, report, raw.wrapper, actionRow(save), notice);
    month.input.addEventListener('change', () => {
      if (current && current.content.replace(/\r\n?/g, '\n') !== raw.input.value && !confirm('保存していない編集を破棄しますか？')) {
        month.input.value = current.month;
        return;
      }
      runAction(card, notice, load)?.finally(() => { save.disabled = !current?.editable; });
    });
    this.root.append(card);
    runAction(card, notice, async () => {
      const data = await this.api.get(path);
      month.input.replaceChildren(...data.months.map(value => new Option(value, value)));
      await load();
    });
  }
}
