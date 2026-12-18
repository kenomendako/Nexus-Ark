import {actionRow, button, element, field, formSection, runAction, status} from './external_sns_controls.js';

const statusText = {active:'アクティブ', dormant:'休眠', archived:'統合・保管済み'};

export class DesktopEntities {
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
    const path = this.api.roomPath(room, 'desktop-entities');
    const request = (part = '', method = 'GET', body) => this.api.get(path + part, {
      method, body:JSON.stringify(body), timeoutMs:60000,
    });
    const read = id => request('/' + encodeURIComponent(id));
    const shell = element('div', '', 'external-sns');
    const notice = status();
    const items = element('div', '', 'sns-form');
    const editor = element('div', '', 'sns-form');
    const candidates = element('div', '', 'sns-form');
    const search = field('エンティティを検索', 'search');
    const filter = field('状態で絞り込む', 'select', '', [
      ['', 'すべて'], ...Object.entries(statusText),
    ]);
    filter.input.setAttribute('aria-label', '状態で絞り込む');
    const run = work => runAction(shell, notice, work);
    let data;
    const refresh = async (selected = null) => {
      data = await request();
      renderList();
      renderCandidates();
      editor.replaceChildren();
      if (selected) renderDetail(await read(selected));
    };

    const renderList = () => {
      const query = search.input.value.trim().normalize('NFKC').toLocaleLowerCase();
      const rows = (data?.entities || []).filter(item =>
        (!filter.input.value || item.status === filter.input.value) &&
        [item.name, ...item.aliases].some(name => name.normalize('NFKC').toLocaleLowerCase().includes(query)),
      );
      items.replaceChildren(...rows.map(item => actionRow(
        button(item.name, () => run(async () => {
          renderDetail(await read(item.id));
          notice.textContent = '';
        })),
        element('span', statusText[item.status] || item.status, 'management-note'),
      )));
      if (!rows.length) items.append(element('p', '該当するエンティティがありません。'));
    };
    search.input.addEventListener('input', renderList);
    filter.input.addEventListener('change', renderList);

    const renderDetail = item => {
      const type = field('種別', 'text', item.entity_type);
      const aliases = field('別名', 'textarea', item.aliases.join('\n'));
      const confidence = field('確信度', 'number', item.confidence);
      const importance = field('重要度', 'number', item.importance);
      for (const item of [confidence, importance]) {
        item.input.min = 0;
        item.input.max = 1;
        item.input.step = '.01';
      }
      const content = field('本文', 'textarea', item.content);
      content.input.rows = 10;
      const save = updates => run(async () => {
        const updated = await request('/' + encodeURIComponent(item.id), 'PUT', {revision:item.revision, ...updates});
        await refresh(updated.id);
        notice.textContent = 'エンティティを更新しました。';
      });
      const controls = [
        button('変更を保存', () => save({
          content:content.input.value, entity_type:type.input.value, aliases:aliases.input.value.split('\n'),
          confidence:confidence.input.valueAsNumber, importance:importance.input.valueAsNumber,
        }), 'primary'),
        button(item.status === 'active' ? '休眠にする' : '復帰する',
          () => save({status:item.status === 'active' ? 'dormant' : 'active'})),
      ];
      editor.replaceChildren(element('h4', item.name), element('p', statusText[item.status] || item.status),
        type.wrapper, aliases.wrapper, confidence.wrapper, importance.wrapper, content.wrapper);
      if (item.status === 'archived') {
        for (const control of [type, aliases, confidence, importance, content]) control.input.readOnly = true;
        return;
      }
      editor.append(actionRow(...controls));
      const options = data.entities.filter(other => other.id !== item.id && other.status !== 'archived');
      if (!options.length) return;
      const target = field('統合先', 'select', '', [['', '選択してください'], ...options.map(other => [other.id, other.name])]);
      target.input.setAttribute('aria-label', '統合先');
      editor.append(target.wrapper, actionRow(button('選択したエンティティを統合', () => {
        if (!target.input.value) {
          notice.textContent = '統合先を選んでください。';
          return;
        }
        run(async () => {
          const other = await read(target.input.value);
          if (!confirm(item.name + ' の記憶を「' + other.name + '」に統合します。統合元は保管済みになります。実行しますか？')) {
            notice.textContent = '統合を取り消しました。';
            return;
          }
          await request('/merge', 'POST', {
            source_id:item.id, target_id:other.id, revision:item.revision, target_revision:other.revision, confirmed:true,
          });
          await refresh(other.id);
          notice.textContent = 'エンティティを統合しました。';
        });
      }, 'danger')));
    };

    const renderCandidates = () => {
      const rows = data.candidates?.rows || [];
      candidates.replaceChildren();
      if (!rows.length) candidates.append(element('p', 'レビュー待ちのマージ候補はありません。'));
      for (const row of rows) {
        const panel = element('div', '', 'sns-form');
        const label = row.merge_source_name + ' → ' + row.merge_target_name;
        const overview = element('p', [row.reason, ...row.warnings].filter(Boolean).join(' · '), 'management-note');
        const show = button('候補を確認', () => run(async () => {
          const [source, target] = await Promise.all([read(row.merge_source_id), read(row.merge_target_id)]);
          const sourceText = field('統合元の本文', 'textarea', source.content);
          const targetText = field('統合先の本文', 'textarea', target.content);
          sourceText.input.readOnly = targetText.input.readOnly = true;
          const decide = (action, explanation) => {
            if (!confirm(explanation)) return;
            run(async () => {
              await request('/candidates/' + encodeURIComponent(row.candidate_id), 'POST', {
                action, revision:source.revision, target_revision:target.revision, confirmed:true,
              });
              await refresh(action === 'approve' ? target.id : null);
              notice.textContent = action === 'approve' ? '候補を統合しました。' : '候補を却下しました。';
            });
          };
          panel.replaceChildren(element('h5', label), overview, sourceText.wrapper, targetText.wrapper, actionRow(
            button('候補の統合を承認', () => decide('approve', label + ' の統合を実行しますか？'), 'danger'),
            button('候補を却下', () => decide('dismiss', 'この候補を却下しますか？')),
          ));
          notice.textContent = '';
        }));
        panel.append(element('h5', label), overview, show);
        candidates.append(panel);
      }
      if (data.candidates?.overflow) candidates.append(element('p', '表示外の候補 ' + data.candidates.overflow + ' 件'));
    };
    shell.append(element('h2', 'エンティティ記憶'), notice,
      formSection('記憶の一覧', search.wrapper, filter.wrapper, actionRow(button('一覧を更新', () => run(async () => {
        await refresh();
        notice.textContent = '一覧を更新しました。';
      }))), items, editor),
      formSection('マージ候補', candidates));
    this.root.append(shell);
    run(async () => {
      await refresh();
      notice.textContent = '';
    });
  }
}
