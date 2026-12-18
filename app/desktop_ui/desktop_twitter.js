import {actionRow, button, credentials, element, field, formSection, runAction, status} from './external_sns_controls.js';

const settingsFields = [
  ['enabled', '連携を有効にする', 'checkbox'],
  ['auth_mode', '接続方式', 'select', [['browser', 'Browser'], ['api', 'API 認証']]],
  ['posting_summary', '投稿方針の概要', 'textarea'],
  ['posting_guidelines', '投稿ガイドライン', 'textarea'],
  ['auto_post', '自動投稿を許可', 'checkbox'],
  ['notify_on_approval_request', '下書きの承認依頼を通知', 'checkbox'],
  ['is_premium', 'X Premium の文字数上限を使う', 'checkbox'],
  ['enable_privacy_filter', 'プライバシーフィルターを有効にする', 'checkbox'],
  ['fetch_thread_enabled', '返信スレッドを取得', 'checkbox'],
  ['thread_fetch_count', '取得するスレッドの件数', 'number'],
];

const credentialsLabels = {
  api_key: 'API Key',
  api_secret: 'API Secret',
  access_token: 'Access Token',
  access_token_secret: 'Access Token Secret',
};

const historyLabels = {
  posted: '投稿済み', rejected: '却下', approved: '承認済み', failed: '投稿失敗', pending: '承認待ち',
};

function postLink(url) {
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== 'https:' || !['x.com', 'www.x.com', 'twitter.com', 'www.twitter.com'].includes(parsed.hostname)) return null;
    const link = element('a', 'X で開く');
    link.href = parsed.href;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    return link;
  } catch {
    return null;
  }
}

function showPostRows(target, items, emptyText, renderDetails) {
  target.replaceChildren();
  if (!items.length) target.append(element('p', emptyText, 'management-note'));
  for (const item of items) {
    const details = element('details');
    const text = item.content || item.text || item.check_type || '';
    const label = [item.timestamp || item.created_at, item.author || historyLabels[item.status] || item.event_type,
      text.slice(0, 44)].filter(Boolean).join(' · ');
    details.append(element('summary', label || '詳細'), element('p', text));
    const link = postLink(item.post_url || item.url);
    if (link) details.append(link);
    renderDetails?.(details, item);
    target.append(details);
  }
}

export class DesktopTwitter {
  constructor(api, root) {
    this.api = api;
    this.root = root;
    this.media = new Set();
  }

  close() {
    this.root.replaceChildren();
    for (const url of this.media) URL.revokeObjectURL(url);
    this.media.clear();
  }

  open(room) {
    this.close();
    if (!room) {
      this.root.append(element('p', 'ルームを選択してください。'));
      return;
    }
    const request = (path, options) => this.api.desktopTwitter(room, path, options);
    const nav = element('nav', '', 'desktop-tabs');
    nav.setAttribute('aria-label', 'Twitter (X) の操作');
    const panel = element('div', '', 'external-sns');
    const pages = [
      ['下書き', (page, replyUrl) => this.showDrafts(page, request, replyUrl)],
      ['投稿履歴・アクティビティ', page => this.showHistory(page, request)],
      ['Twitter 設定', page => this.showSettings(page, request)],
      ['フィード', page => this.showFeed(page, request, url => selectTab(0, url))],
    ];
    const selectTab = (index, replyUrl) => {
      tabs.forEach((tab, position) => tab.setAttribute('aria-pressed', String(index === position)));
      const content = element('div', '', 'external-sns');
      panel.replaceChildren(content);
      for (const url of this.media) URL.revokeObjectURL(url);
      this.media.clear();
      pages[index][1](content, replyUrl);
    };
    const tabs = pages.map(([label], index) => button(label, () => selectTab(index)));
    nav.append(...tabs);
    this.root.append(element('h2', 'Twitter (X)'), nav, panel);
    selectTab(0);
  }

  showDrafts(panel, request, replyUrl) {
    const list = element('div', '', 'sns-draft-list');
    const editor = element('div', '', 'sns-form');
    const layout = element('div', '', 'sns-drafts');
    const notice = status();
    const section = formSection('承認待ちの下書き', notice, layout);
    let drafts = [];

    function renderList(activeId) {
      list.replaceChildren();
      if (!drafts.length) list.append(element('p', '承認待ちの下書きはありません。', 'management-note'));
      for (const draft of drafts) {
        const title = draft.content.trim().slice(0, 80) || '本文なし';
        const entry = button(title, () => edit(draft), 'soft');
        entry.setAttribute('aria-pressed', String(draft.id === activeId));
        list.append(entry);
      }
    }

    const refresh = async () => {
      drafts = (await request('drafts')).drafts;
      edit(null, false);
    };

    const edit = (draft, creating = !draft, unsaved = null) => {
      if (!editor.isConnected) return;
      for (const url of this.media) URL.revokeObjectURL(url);
      this.media.clear();
      renderList(draft?.id);
      editor.replaceChildren();
      if (!draft && !creating) {
        editor.append(element('p', '一覧から下書きを選ぶか、新しい下書きを作成します。', 'management-note'));
        return;
      }
      const base = draft ? 'drafts/' + encodeURIComponent(draft.id) : 'drafts';
      const body = field('本文', 'textarea', unsaved?.content ?? draft?.content);
      body.input.required = true;
      const reply = field('返信先 URL', 'url', unsaved?.reply_to_url ?? draft?.reply_to_url);
      const payload = () => ({
        content: body.input.value.trim(),
        reply_to_url: reply.input.value.trim() || null,
      });
      const save = button(draft ? '本文を保存' : '下書きを作成', () => {
        if (!payload().content) {
          notice.textContent = '本文を入力してください。';
          body.input.focus();
          return;
        }
        runAction(section, notice, async () => {
          const values = payload();
          if (draft) values.base_revision = draft.revision;
          const saved = await request(base, {method: draft ? 'PUT' : 'POST', body:values});
          update(saved);
          notice.textContent = draft ? '本文を保存しました。' : '下書きを作成しました。';
        });
      }, 'primary');
      const update = (saved, pending) => {
        const index = drafts.findIndex(item => item.id === saved.id);
        if (index === -1) drafts.unshift(saved);
        else drafts[index] = saved;
        edit(saved, false, pending);
      };

      editor.append(element('h4', draft ? '下書きの詳細' : '新しい下書き'), body.wrapper, reply.wrapper);
      if (draft) {
        editor.append(element('p', '保存済みの文字数 ' + draft.twitter_length + ' / ' + draft.limit, 'management-note'));
        for (const warning of draft.warnings || []) editor.append(element('p', warning, 'management-note'));
        const attachments = element('div', '', 'sns-attachments');
        for (const attachment of draft.attachments) {
          const path = base + '/attachments/' + encodeURIComponent(attachment.id);
          const image = element('img');
          image.alt = '下書きの添付画像';
          const preview = element('figure');
          const caption = element('figcaption', attachment.name);
          preview.append(image, caption, button('画像を削除', () => runAction(section, notice, async () => {
            const pending = payload();
            update(await request(path, {method:'DELETE'}), pending);
            notice.textContent = '添付画像を削除しました。';
          }), 'danger'));
          attachments.append(preview);
          request(path, {responseType:'blob'}).then(blob => {
            if (!image.isConnected) return;
            const url = URL.createObjectURL(blob);
            this.media.add(url);
            image.src = url;
          }).catch(() => {
            if (image.isConnected) {
              image.remove();
              caption.append(' · プレビューを取得できませんでした。');
            }
          });
        }
        editor.append(attachments);
        const upload = field('追加する画像', 'file');
        upload.input.accept = 'image/png,image/jpeg,image/webp,image/gif';
        const add = button('添付画像を追加', () => {
          const file = upload.input.files[0];
          if (!file) {
            notice.textContent = '追加する画像を選択してください。';
            upload.input.focus();
            return;
          }
          runAction(section, notice, async () => {
            const pending = payload();
            const form = new FormData();
            form.append('file', file);
            update(await request(base + '/attachments', {method:'POST', body:form, timeoutMs:30000}), pending);
            notice.textContent = '画像を追加しました。';
          });
        });
        const approve = button('承認して投稿', () => {
          if (!payload().content) {
            notice.textContent = '本文を入力してください。';
            return;
          }
          const values = payload();
          if (values.content !== draft.content || values.reply_to_url !== (draft.reply_to_url || null)) {
            notice.textContent = '編集した本文と返信先を保存し、保存後の下書きを確認してください。';
            return;
          }
          if (!confirm('この下書きを X に投稿しますか？')) return;
          runAction(section, notice, async () => {
            const result = await request(base + '/approve', {
              method:'POST', body:{base_revision:draft.revision}, timeoutMs:120000,
            });
            const message = result.posted ? '投稿しました。' : '投稿できませんでした。下書きと接続状態を確認してください。';
            try {
              await refresh();
              notice.textContent = message;
            } catch {
              notice.textContent = message + ' 一覧を取得できませんでした。「下書きを更新」を押してください。';
            }
          });
        }, 'primary');
        const reject = button('却下', () => {
          if (!confirm('この下書きを却下しますか？')) return;
          runAction(section, notice, async () => {
            await request(base + '/reject', {method:'POST'});
            await refresh();
            notice.textContent = '下書きを却下しました。';
          });
        }, 'danger');
        editor.append(upload.wrapper, actionRow(add), actionRow(save, approve, reject));
      } else {
        editor.append(actionRow(save));
      }
    };

    layout.append(list, editor);
    section.insertBefore(actionRow(
      button('新しい下書き', () => edit(null), 'soft'),
      button('下書きを更新', () => runAction(section, notice, async () => {
        await refresh();
        notice.textContent = '';
      })),
    ), notice);
    panel.append(section);
    runAction(section, notice, async () => {
      await refresh();
      if (replyUrl) edit(null, true, {reply_to_url:replyUrl});
      notice.textContent = '';
    });
  }

  showHistory(panel, request) {
    const history = element('div', '', 'sns-history-list');
    const activity = element('div', '', 'sns-history-list');
    const notice = status();
    const heading = formSection('投稿履歴', history);
    const section = element('div', '', 'sns-history');
    async function load() {
      const data = await request('history');
      showPostRows(history, data.history, '投稿履歴はありません。', (details, item) => {
        const retry = button('下書きに戻す', () => runAction(section, notice, async () => {
          await request('history/' + encodeURIComponent(item.id) + '/retry', {method:'POST'});
          await load();
          notice.textContent = '下書きに戻しました。';
        }));
        const remove = button('履歴から削除', () => {
          if (!confirm('この履歴を削除しますか？')) return;
          runAction(section, notice, async () => {
            await request('history/' + encodeURIComponent(item.id), {method:'DELETE'});
            await load();
            notice.textContent = '履歴を削除しました。';
          });
        }, 'danger');
        if (item.status === 'posted') details.append(actionRow(remove));
        else details.append(actionRow(retry, remove));
      });
      showPostRows(activity, data.activity, 'アクティビティはありません。', (details, item) => {
        const values = [item.event_type, item.status, item.items_found == null ? '' : '取得件数 ' + item.items_found];
        details.append(element('p', values.filter(Boolean).join(' · ')));
        if (item.notable_interactions?.length) {
          const list = element('ul');
          for (const interaction of item.notable_interactions) list.append(element('li', [interaction.author, interaction.type, interaction.text].filter(Boolean).join(' · ')));
          details.append(list);
        }
      });
    }
    const reload = () => runAction(section, notice, async () => {
      await load();
      notice.textContent = '';
    });
    heading.insertBefore(actionRow(button('履歴を更新', reload)), history);
    section.append(notice, heading, formSection('アクティビティ', activity));
    panel.append(section);
    reload();
  }

  showFeed(panel, request, replyTo) {
    const list = element('div', '', 'sns-history-list');
    const notice = status();
    const feed = field('取得するフィード', 'select', 'timeline', [
      ['timeline', 'タイムライン'], ['mentions', 'メンション'], ['notifications', '通知'],
    ]);
    const section = formSection('フィード', feed.wrapper, actionRow(button('フィードを取得', () => {
      runAction(section, notice, async () => {
        const {items} = await request('feed/' + feed.input.value, {method:'POST', timeoutMs:120000});
        showPostRows(list, items, '表示できる投稿はありません。', (details, item) => {
          if (postLink(item.url) && /\/status(?:es)?\/\d+/.test(item.url)) {
            details.append(actionRow(button('返信の下書きを作成', () => replyTo(item.url))));
          }
        });
        notice.textContent = '';
      });
    })), notice, list);
    panel.append(section);
  }

  showSettings(panel, request) {
    const notice = status();
    const content = element('div', '', 'sns-form');
    const section = formSection('Twitter 設定', notice, content);
    panel.append(section);
    const render = data => {
      const grid = element('div', '', 'sns-fields');
      const fields = settingsFields.map(([key, label, type, options]) => {
        const control = field(label, type, data[key], options);
        if (type === 'number') {
          control.input.min = 1;
          control.input.max = 100;
          control.input.required = true;
        }
        const where = type === 'textarea' ? content : grid;
        where.append(control.wrapper);
        return [key, control.input];
      });
      const secrets = credentials(credentialsLabels, key => data.credentials[key]?.registered);
      const mode = new Map(fields).get('auth_mode');
      const browserHint = element('p', 'ブラウザログインは Nexus Ark を実行している端末で開きます。', 'management-note');
      const session = status();
      const cookies = field('セッション Cookie（JSON）', 'password');
      cookies.input.autocomplete = 'new-password';
      const connection = (action, secret) => runAction(section, notice, async () => {
        if (action === 'login') notice.textContent = 'Nexus Ark の実行端末で開いたブラウザからログインしてください。';
        const result = await request('connection', {
          method:'POST', body:{action, cookies_json:secret}, timeoutMs:action === 'login' ? 370000 : 120000,
        });
        session.textContent = sessionLabel({...data, ...result});
        notice.textContent = '';
        cookies.input.value = '';
      });
      const check = button('接続状態を確認', () => connection('check'));
      const browserActions = actionRow(
        button('ブラウザでログイン', () => connection('login')),
        button('Cookie を登録', () => {
          if (cookies.input.value.trim()) connection('import_cookies', cookies.input.value);
          else notice.textContent = 'セッション Cookie を入力してください。';
        }),
        button('Cookie を削除', () => {
          if (confirm('保存済みのブラウザセッションを削除しますか？')) connection('clear_cookies');
        }, 'danger'),
      );
      const browser = element('div', '', 'sns-form');
      browser.append(browserHint, cookies.wrapper, browserActions);
      const updateMode = () => {
        browser.hidden = mode.value !== 'browser' || mode.value !== data.auth_mode;
        secrets.grid.hidden = mode.value !== 'api';
        check.disabled = mode.value !== data.auth_mode;
        session.textContent = check.disabled ? '接続方式を保存してから状態を確認してください。' : sessionLabel(data);
      };
      const save = button('Twitter 設定を保存', () => runAction(section, notice, async () => {
        const payload = Object.fromEntries(fields.map(([key, input]) => [
          key, input.type === 'checkbox' ? input.checked : input.type === 'number' ? input.valueAsNumber : input.value,
        ]).filter(([key, value]) => data[key] !== value));
        if ('thread_fetch_count' in payload &&
            (!Number.isInteger(payload.thread_fetch_count) || payload.thread_fetch_count < 1 || payload.thread_fetch_count > 100)) {
          notice.textContent = '取得件数は 1 から 100 の整数で指定してください。';
          return;
        }
        const values = secrets.fields.flatMap(([key, value, clear]) => clear.checked ? [[key, null]]
          : value.value.trim() ? [[key, value.value.trim()]] : []);
        if (values.length) payload.credentials = Object.fromEntries(values);
        const result = await request('settings', {method:'PUT', body:payload});
        content.replaceChildren();
        render(result);
        notice.textContent = 'Twitter 設定を保存しました。';
      }), 'primary');
      content.prepend(grid);
      content.append(secrets.grid, browser, actionRow(check, save), session);
      mode.addEventListener('change', updateMode);
      updateMode();
    };
    const load = () => runAction(section, notice, async () => {
      const data = await request('settings');
      content.replaceChildren();
      render(data);
      notice.textContent = '';
    });
    section.append(actionRow(button('Twitter 設定を再取得', load, 'soft')));
    load();
  }
}

function sessionLabel(data) {
  if (data.authenticated === true) return '接続を確認しました。';
  if (data.authenticated === false) return '認証を確認できませんでした。';
  if (data.auth_mode === 'api') {
    return Object.values(data.credentials).every(item => item.registered)
      ? 'API 認証情報は登録済みです。' : 'API 認証情報が揃っていません。';
  }
  return data.session_registered ? '保存済みのブラウザセッションがあります。' : 'ブラウザセッションは未登録です。';
}
