import {actionRow, button, element, field, formSection, runAction, status} from './external_sns_controls.js';

const identityLabels = {
  title: '永続記憶（Identity）',
  body: '永続記憶の本文',
  save: '永続記憶を保存',
  review: '永続記憶の編集提案',
  requests: 'requests',
};
const purposeLabels = {
  title: 'Purpose Profile',
  body: 'Purpose Profile の JSON',
  save: 'Purpose Profile を保存',
  review: 'Purpose Profile の変更提案',
  requests: 'proposals',
};

export class DesktopIdentity {
  constructor(api, root) {
    this.api = api;
    this.root = root;
  }

  close() {
    this.root.replaceChildren();
  }

  open(room) {
    this.close();
    if (!room) return;
    const base = this.api.roomPath(room, 'desktop-identity');
    this.root.append(this.editor(base, identityLabels), this.editor(base + '/purpose-profile', purposeLabels));
  }

  editor(path, labels) {
    const feedback = status();
    const body = field(labels.body, 'textarea');
    body.input.rows = 12;
    body.input.spellcheck = false;
    body.input.disabled = true;
    const reviews = element('div', '', 'sns-form');
    const request = (url, method = 'GET', values) => this.api.get(url, {
      method, body:JSON.stringify(values), timeoutMs:method === 'POST' ? 180000 : 15000,
    });
    let snapshot = null;
    function populate(data) {
      snapshot = data;
      body.input.value = data.content;
      body.input.disabled = false;
      save.disabled = false;
      reviews.replaceChildren(element('h4', labels.review));
      const pending = data[labels.requests].filter(item => !item.status || item.status === 'pending');
      if (!pending.length) reviews.append(element('p', '承認待ちの提案はありません。', 'management-note'));
      for (const item of pending) {
        const identity = Boolean(item.request_id);
        const details = element('details', '', 'sns-form');
        const id = encodeURIComponent(item.request_id || item.id);
        const endpoint = path + (identity ? '/requests/' : '/proposals/') + id + '/review';
        const reason = field('却下理由（任意）', 'text');
        details.append(
          element('summary', item.created_at || '提案の詳細'),
          element('p', item.modification_request || item.proposal),
        );
        if (item.field) details.append(element('p', '対象の項目　' + item.field, 'management-note'));
        if (item.reason || item.intent) details.append(element('p', item.reason || item.intent, 'management-note'));
        if (identity) details.append(element('p', '承認すると、登録中のモデルが提案をもとに永続記憶を編集します。', 'management-note'));
        const review = action => {
          if (body.input.value !== snapshot.content) {
            feedback.textContent = '未保存の編集を保存してから提案を処理してください。';
            return;
          }
          if (action === 'approve' && !confirm('この提案を承認しますか？')) return;
          runAction(section, feedback, async () => {
            populate(await request(endpoint, 'POST', {action, reason:reason.input.value}));
            feedback.textContent = action === 'approve' ? '提案を承認しました。' : '提案を却下しました。';
          });
        };
        details.append(reason.wrapper, actionRow(
          button('承認', () => review('approve'), 'primary'),
          button('却下', () => review('reject'), 'danger'),
        ));
        reviews.append(details);
      }
    }
    const save = button(labels.save, () => runAction(section, feedback, async () => {
      populate(await request(path, 'PUT', {content:body.input.value, base_hash:snapshot.base_hash}));
      feedback.textContent = '保存しました。';
    }), 'primary');
    save.disabled = true;
    const reload = () => runAction(section, feedback, async () => {
      populate(await request(path));
      feedback.textContent = '';
    });
    const refresh = button('再取得', () => {
      if (snapshot && body.input.value !== snapshot.content && !confirm('未保存の編集を破棄して再取得しますか？')) return;
      reload();
    });
    const section = formSection(labels.title, body.wrapper, actionRow(save, refresh), feedback, reviews);
    reload();
    return section;
  }
}
