import {actionRow, button, element, field, formSection, runAction, status} from './external_sns_controls.js';

class RoomMemoryView {
  constructor(api, root) {
    this.api = api;
    this.root = root;
  }

  close() {
    this.root.replaceChildren();
  }

  request(room, path, method = 'GET', body) {
    return this.api.get(this.api.roomPath(room, path), {
      method, body:JSON.stringify(body), timeoutMs:method === 'POST' ? 0 : 15000,
    });
  }
}

export class MemorySearch extends RoomMemoryView {
  open(room) {
    this.close();
    if (!room) return;
    const query = field('検索語');
    const filter = field('種別で絞り込む', 'select', '', [['', 'すべて']]);
    filter.input.setAttribute('aria-label', '種別で絞り込む');
    const notice = status();
    const list = element('div', '', 'sns-history-list');
    let results = [];
    const render = () => {
      const shown = results.filter(item => !filter.input.value || item.type === filter.input.value);
      list.replaceChildren(...shown.map(item => {
        const details = element('details');
        const score = Number.isFinite(item.score) ? ' · スコア ' + item.score.toFixed(3) : '';
        details.append(element('summary', item.type + score), element('p', item.content));
        details.open = true;
        return details;
      }));
      notice.textContent = shown.length ? shown.length + ' 件を表示' : '一致する記憶がありません。';
    };
    filter.input.addEventListener('change', render);
    const search = () => {
      if (!query.input.value.trim()) {
        notice.textContent = '検索語を入力してください。';
        return;
      }
      runAction(card, notice, async () => {
        const data = await this.request(room, 'desktop-memory-search', 'POST', {query:query.input.value.trim()});
        results = data.results;
        const types = [...new Set(results.map(item => item.type))];
        filter.input.replaceChildren(new Option('すべて', ''), ...types.map(type => new Option(type, type)));
        render();
      });
    };
    query.input.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.isComposing) search();
    });
    const card = formSection('記憶検索', query.wrapper, actionRow(button('記憶を検索', search, 'primary')),
      filter.wrapper, notice, list);
    this.root.append(card);
  }
}

const dreamFields = {
  update_episodic_memory:'エピソード記憶を更新',
  update_memory_index:'記憶索引を更新',
  update_current_log_index:'現在ログの索引を更新',
  update_entity_memory:'エンティティ記憶を更新',
  compress_old_episodes:'古いエピソードを圧縮',
};

export class MemoryMaintenance extends RoomMemoryView {
  open(room) {
    this.close();
    if (!room) return;
    this.root.append(this.dreamCard(room), this.operationsCard(room));
  }

  dreamCard(room) {
    const path = 'desktop-dreaming';
    const notice = status();
    const settings = element('div', '', 'sns-form');
    const jobState = element('p', '', 'management-note');
    let snapshot;
    const update = data => {
      snapshot = data;
      const fields = Object.entries(dreamFields).map(([key, label]) =>
        [key, field(label, 'checkbox', data.settings[key])]);
      const save = button('睡眠時記憶整理の設定を保存', () => runAction(card, notice, async () => {
        update(await this.request(room, path, 'PUT', {
          revision:snapshot.revision, settings:Object.fromEntries(fields.map(([key, control]) => [key, control.input.checked])),
        }));
        notice.textContent = '設定を保存しました。';
      }), 'primary');
      settings.replaceChildren(...fields.map(([, control]) => control.wrapper), actionRow(save));
      const jobs = Array.isArray(data.jobs) ? data.jobs : Object.values(data.jobs || {});
      const runState = data.running ? '睡眠時記憶整理を実行中です。'
        : data.status_unavailable ? '実行結果を読み込めませんでした。'
        : jobs.length ? '' : '実行履歴はありません。';
      jobState.textContent = [runState, ...jobs.map(job =>
        [job.label, job.last_status, job.last_message].filter(value => typeof value === 'string').join(' · '),
      )].filter(Boolean).join(' / ');
    };
    const refresh = () => runAction(card, notice, async () => {
      update(await this.request(room, path));
      notice.textContent = '';
    });
    const run = () => {
      if (!confirm('保存済み設定で睡眠時記憶整理を実行しますか？')) return;
      runAction(card, notice, async () => {
        const data = await this.request(room, path + '/run', 'POST', {confirmed:true});
        update(data);
        notice.textContent = data.accepted ? '実行を受け付けました。「整理状態を更新」で結果を確認できます。' : '実行状況を確認してください。';
      });
    };
    const card = formSection('睡眠時記憶整理', settings, jobState, actionRow(
      button('整理状態を更新', refresh), button('睡眠時記憶整理を実行', run),
    ), notice);
    refresh();
    return card;
  }

  operationsCard(room) {
    const notice = status();
    const details = element('div', '', 'sns-form');
    const path = 'desktop-memory-operations';
    const card = formSection('RAG・圧縮・内部状態', details, notice);
    const request = (action, extra = {}) => action
      ? this.request(room, path, 'POST', {action, ...extra})
      : this.request(room, path);
    const refresh = () => runAction(card, notice, async () => {
      show(await request());
      notice.textContent = '';
    });
    const show = data => {
      const keys = field('使用するAPIキー', 'select', data.key_names[0], data.key_names.map(key => [key, key]));
      keys.input.setAttribute('aria-label', '使用するAPIキー');
      const preview = status();
      const indexes = element('ul');
      const labels = {memory:'記憶', current_log:'現在ログ', dynamic:'動的記憶'};
      for (const [key, info] of Object.entries(data.indices)) indexes.append(element('li',
        (labels[key] || key) + ' · ' + (info.exists ? (info.updated_at || '構築済み') : '未構築')));
      const execute = (action, description, payload) => {
        if (!confirm(description)) return;
        runAction(card, notice, async () => {
          const result = await request(action, {confirmed:true, ...payload});
          try {
            show(await request());
            notice.textContent = result.message;
          } catch {
            notice.textContent = result.message + ' 状態の取得に失敗しました。';
          }
        });
      };
      let pending = 0;
      const compress = button('古い記憶を圧縮', () => execute('compress',
        pending + ' 件の古いエピソード記憶を圧縮しますか？',
        {key_name:keys.input.value,pending_count:pending}), 'danger');
      compress.disabled = true;
      const find = button('圧縮対象を確認', () => runAction(card, notice, async () => {
        const result = await request('compression_preview');
        pending = result.pending_count;
        preview.textContent = '圧縮対象 ' + pending + ' 件 / 全 ' + result.total_count + ' 件';
        if (pending > 0 && keys.input.value) compress.disabled = false;
        notice.textContent = '';
      }));
      const rebuild = button('RAG索引を再構築', () => execute('rebuild',
        'RAG索引を再構築しますか？', {key_name:keys.input.value}));
      rebuild.disabled = !data.key_names.length;
      details.replaceChildren(element('h4', 'RAG索引'), indexes, keys.wrapper,
        actionRow(rebuild, button('状態を更新', refresh)),
        element('h4', '古い記憶の圧縮'), element('p', '圧縮対象は ' + data.threshold_days + ' 日より古いエピソードです。', 'management-note'),
        actionRow(find, compress), preview,
        element('h4', '内部状態リセット'),
        element('p', '動機レベル、未解決の問い、発火時刻などを初期化します。', 'management-note'),
        actionRow(button('内部状態をリセット', () => execute('reset',
          '動機レベル、未解決の問い、発火時刻などの内部状態を初期化しますか？', {}), 'danger')));
    };
    details.append(actionRow(button('状態を取得', refresh)));
    refresh();
    return card;
  }
}
