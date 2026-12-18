import {actionRow, button, element, field, formSection, runAction, status} from './external_sns_controls.js';

const types = [['stdio', 'stdio'], ['streamable_http', 'Streamable HTTP'], ['sse', 'SSE'], ['simple_http', 'Simple HTTP']];
const statusLabels = {untested:'未確認', connected:'接続確認済み', failed:'接続失敗'};
const metadataFields = [['summary', '概要'], ['use_when', '利用する条件'], ['result_prompt', '結果を扱う指示']];

function metadataEditor(tool) {
  const fields = metadataFields.map(([key, label]) => [key, field(label, 'textarea', tool[key])]);
  return {
    nodes:fields.map(([, control]) => control.wrapper),
    changes:() => Object.fromEntries(fields
      .filter(([key, control]) => control.input.value !== (tool[key] || ''))
      .map(([key, control]) => [key, control.input.value])),
  };
}

function changedMetadata(tools) {
  return Object.fromEntries(tools.map(([name, meta]) => [name, meta.changes()])
    .filter(([, changes]) => Object.keys(changes).length));
}

function secretEntries(title, registered) {
  const root = element('div', '', 'sns-form');
  const rows = element('div', '', 'sns-form');
  const controls = new Map();
  const add = (name = '', exists = false) => {
    const row = element('div', '', 'sns-fields');
    const key = field(title + '名', 'text', name);
    key.input.readOnly = exists;
    const value = field(title + 'の値', 'password');
    value.input.autocomplete = 'new-password';
    value.input.placeholder = exists ? '登録済み' : '未登録';
    const remove = exists ? field(title + 'を削除', 'checkbox') : null;
    controls.set(row, [key.input, value.input, remove?.input]);
    row.append(key.wrapper, value.wrapper);
    if (remove) row.append(remove.wrapper);
    else row.append(actionRow(button('行を削除', () => {
      controls.delete(row);
      row.remove();
    }, 'soft')));
    rows.append(row);
  };
  for (const [name, state] of Object.entries(registered || {})) add(name, state.registered);
  root.append(element('h4', title), rows, actionRow(button(title + 'を追加', () => add())));
  return {
    root,
    values:() => Object.fromEntries([...controls.values()]
      .filter(([key, value, remove]) => key.value.trim() && (remove?.checked || value.value))
      .map(([key, value, remove]) => [key.value.trim(), remove?.checked ? null : value.value])),
  };
}

export class DesktopExternalTools {
  constructor(api, root) {
    this.api = api;
    this.root = root;
  }

  close() {
    this.root.replaceChildren();
  }

  open() {
    this.close();
    const view = element('div', '', 'external-sns');
    const notice = status();
    const main = element('div', '', 'external-sns');
    const base = '/api/v1/desktop/external-tools';
    const request = (suffix = '', method = 'GET', body) => this.api.get(base + suffix, {
      method, body:JSON.stringify(body), timeoutMs:60000,
    });
    const execute = (suffix, method, body, feedback, selected = null) =>
      runAction(view, notice, async () => {
        const data = await request(suffix, method, body);
        render(data, selected);
        notice.textContent = feedback;
      });
    const render = (data, selected) => {
      if (!view.isConnected) return;
      const enabled = field('拡張ツールを有効にする', 'checkbox', data.enabled);
      const general = formSection('拡張ツール', enabled.wrapper, actionRow(
        button('有効状態を保存', () => execute('', 'PUT', {enabled:enabled.input.checked}, '設定を保存しました。'), 'primary'),
        button('一覧を再読み込み', () => execute('/reload', 'POST', undefined, '一覧を更新しました。')),
      ));
      const locals = formSection('ローカルプラグイン');
      if (!data.plugins.length) locals.append(element('p', 'ローカルプラグインはありません。', 'management-note'));
      for (const plugin of data.plugins) {
        const details = element('details', '', 'sns-form');
        details.open = selected === plugin.filename;
        const active = field('プラグインを有効にする', 'checkbox', plugin.enabled);
        const tools = plugin.tools.map(tool => {
          const meta = metadataEditor(tool);
          details.append(element('h4', tool.name), element('p', tool.description, 'management-note'), ...meta.nodes);
          return [tool.name, meta];
        });
        details.prepend(element('summary', plugin.filename + (plugin.enabled ? ' · 有効' : ' · 無効')),
          element('p', plugin.path, 'management-note'), active.wrapper);
        const suffix = '/plugins/' + encodeURIComponent(plugin.filename);
        details.append(actionRow(button('プラグイン設定を保存', () => execute(suffix, 'PUT', {
          enabled:active.input.checked,
          tools:changedMetadata(tools),
        }, 'プラグイン設定を保存しました。', plugin.filename), 'primary')));
        locals.append(details);
      }
      const servers = formSection('MCP サーバー');
      const editor = element('div', '', 'sns-form');
      servers.append(actionRow(button('MCP サーバーを追加', () => showServer(editor, null, execute))), editor);
      if (!data.mcp_servers.length && !selected) editor.append(element('p', '登録済みの MCP サーバーはありません。', 'management-note'));
      for (const server of data.mcp_servers) {
        const summary = element('span', [server.name, server.type, server.enabled ? '有効' : '無効', statusLabels[server.connection_status] || '未確認'].join(' · '));
        servers.insertBefore(actionRow(summary, button(server.name + ' を編集', () => showServer(editor, server, execute))), editor);
      }
      const selectedServer = data.mcp_servers.find(server => server.name === selected);
      if (selectedServer) showServer(editor, selectedServer, execute);
      main.replaceChildren(general, locals, servers);
    };
    view.append(element('h2', '拡張ツール / MCP'), notice, main);
    this.root.append(view);
    const load = () => execute('', 'GET', undefined, '');
    main.append(actionRow(button('一覧を取得', load)));
    load();
  }
}

function showServer(editor, server, execute) {
  const name = field('サーバー名', 'text', server?.name);
  const type = field('接続方式', 'select', server?.type || 'stdio', types);
  const enabled = field('有効にする', 'checkbox', server?.enabled ?? true);
  const command = field('コマンド', 'password');
  const url = field('URL', 'password');
  const args = field('引数（JSON 配列）', 'password');
  for (const [control, registered] of [[command, server?.command_registered], [url, server?.url_registered], [args, server?.args_registered]]) {
    control.input.autocomplete = 'new-password';
    control.input.placeholder = registered ? '登録済み' : '未登録';
  }
  const clearArgs = field('引数を削除', 'checkbox');
  const env = secretEntries('環境変数', server?.env);
  const headers = secretEntries('認証ヘッダー', server?.headers);
  const notice = status();
  const stdio = element('div', '', 'sns-form');
  stdio.append(command.wrapper, args.wrapper, clearArgs.wrapper, env.root);
  const network = element('div', '', 'sns-form');
  network.append(url.wrapper, headers.root);
  const updateMode = () => {
    stdio.hidden = type.input.value !== 'stdio';
    network.hidden = !stdio.hidden;
  };
  type.input.addEventListener('change', updateMode);
  updateMode();
  const suffix = server ? '/mcp/' + encodeURIComponent(server.name) : '/mcp';
  const toolNodes = element('div', '', 'sns-form');
  const tools = (server?.tools || []).map(tool => {
    const details = element('details', '', 'sns-form');
    const active = field('ツールを有効にする', 'checkbox', tool.enabled);
    const meta = metadataEditor(tool);
    details.append(element('summary', tool.name), element('p', tool.description, 'management-note'), active.wrapper, ...meta.nodes);
    toolNodes.append(details);
    return [tool.name, active.input, meta];
  });
  const save = button('MCP 設定を保存', () => {
    const body = {name:name.input.value.trim(), type:type.input.value, enabled:enabled.input.checked};
    if (!body.name) {
      notice.textContent = 'サーバー名を入力してください。';
      return;
    }
    if (body.type === 'stdio') {
      if (command.input.value.trim()) body.command = command.input.value.trim();
      if (clearArgs.input.checked) body.args = [];
      else if (args.input.value.trim()) {
        try {
          body.args = JSON.parse(args.input.value);
          if (!Array.isArray(body.args) || body.args.some(item => typeof item !== 'string')) throw new TypeError();
        } catch {
          notice.textContent = '引数は文字列の JSON 配列で入力してください。';
          return;
        }
      }
      body.env = env.values();
    } else {
      if (url.input.value.trim()) body.url = url.input.value.trim();
      body.headers = headers.values();
    }
    if (tools.length) {
      body.disabled_tools = tools.filter(([, active]) => !active.checked).map(([key]) => key);
      body.tools = changedMetadata(tools.map(([key, , meta]) => [key, meta]));
    }
    execute(suffix, server ? 'PUT' : 'POST', body, 'MCP 設定を保存しました。', body.name);
  }, 'primary');
  const actions = [save];
  if (server) {
    actions.push(button('接続をテスト', () => execute(suffix + '/test', 'POST', undefined, '接続結果を更新しました。', server.name)));
    actions.push(button('MCP サーバーを削除', () => {
      if (confirm(server.name + ' を削除しますか？')) execute(suffix, 'DELETE', undefined, 'MCP サーバーを削除しました。');
    }, 'danger'));
  }
  editor.replaceChildren(element('h4', server ? 'MCP 設定を編集' : 'MCP サーバーを登録'),
    element('p', server ? statusLabels[server.connection_status] || '未確認' : '', 'management-note'),
    name.wrapper, type.wrapper, enabled.wrapper, stdio, network, toolNodes, actionRow(...actions), notice);
}
