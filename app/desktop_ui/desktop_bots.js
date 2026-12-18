import {actionRow, button, credentials, element, field, formSection, runAction, status} from './external_sns_controls.js';

const modes = new Map([['always', '常に応答'], ['mention', 'メンション時のみ'], ['ignore', '応答しない']]);
const botStatus = {
  stopped: '停止中', starting: '起動中', running: '稼働中', unavailable: '利用不可', stopping: '停止処理中',
};

function parseIds(value) {
  return [...new Set(value.trim().split(/[\s,]+/).filter(Boolean))];
}

function channelModes(initial) {
  const panel = element('div', '', 'sns-form');
  const rows = element('div', '', 'sns-form');
  const entries = new Map();
  const addRow = (id = '', mode = 'mention') => {
    const row = element('div', '', 'sns-fields');
    const channel = field('チャンネル ID', 'text', id);
    const choice = field('応答モード', 'select', mode, modes);
    const remove = button('行を削除', () => {
      entries.delete(row);
      row.remove();
    }, 'soft');
    entries.set(row, [channel.input, choice.input]);
    row.append(channel.wrapper, choice.wrapper, actionRow(remove));
    rows.append(row);
  };
  for (const [id, mode] of Object.entries(initial || {})) addRow(id, mode);
  panel.append(element('h4', 'チャンネル別の応答モード'), rows, actionRow(button('応答モードの行を追加', () => addRow())));
  return {
    panel,
    value: () => {
      const result = [...entries.values()]
        .map(([channel, mode]) => [channel.value.trim(), mode.value])
        .filter(([id]) => id);
      if (result.length !== new Set(result.map(([id]) => id)).size) {
        return null;
      }
      return Object.fromEntries(result);
    },
  };
}

export class DesktopBots {
  constructor(api, root) {
    this.api = api;
    this.root = root;
  }

  close() {
    this.root.replaceChildren();
  }

  open(room) {
    this.close();
    this.root.append(element('h2', 'Discord / LINE Bot'));
    if (room) this.showBot('discord', room);
    else this.root.append(formSection('Discord Bot', element('p', 'ルームを選択してください。')));
    this.showBot('line', room);
  }

  showBot(service, room) {
    const discord = service === 'discord';
    const name = discord ? 'Discord Bot' : 'LINE Bot';
    const request = options => this.api.desktopBot(service, room, options);
    const notice = status();
    const settings = element('div', '', 'sns-form');
    const lifecycle = element('div', '', 'sns-form');
    const connection = status();
    const section = formSection(name, lifecycle, settings, notice);
    let snapshot;

    const displayStatus = data => {
      snapshot = data;
      connection.textContent = (botStatus[data.status] || '状態不明') + ' · ' + (data.enabled ? '連携有効' : '連携無効');
      if (lifecycle.querySelector('[data-bot-start]')) {
        lifecycle.querySelector('[data-bot-start]').hidden = ['starting', 'running'].includes(data.status);
        lifecycle.querySelector('[data-bot-stop]').hidden = ['stopped', 'unavailable', 'stopping'].includes(data.status);
      }
    };
    const resetStatusButtons = () => {
      const start = button('起動', () => lifecycleAction('start'), 'primary');
      const stop = button('停止', () => lifecycleAction('stop'), 'danger');
      start.dataset.botStart = '';
      stop.dataset.botStop = '';
      actions.replaceChildren(update, start, stop);
    };
    const lifecycleAction = action => runAction(section, notice, async () => {
      const data = await request({method:'POST', action});
      displayStatus(data);
      const enabled = settings.querySelector('[name="enabled"]');
      if (enabled) enabled.checked = data.enabled;
      notice.textContent = action === 'start' ? '起動操作を受け付けました。' : '停止操作を受け付けました。';
    });
    const update = button('状態を更新', () => runAction(section, notice, async () => {
      const data = await request();
      if (!snapshot) {
        renderSettings(data);
        resetStatusButtons();
      }
      displayStatus(data);
      notice.textContent = '';
    }));
    const actions = actionRow(update);
    lifecycle.append(connection, actions);

    const renderSettings = data => {
      const group = element('div', '', 'sns-fields');
      const fields = new Map();
      const add = (key, label, type, options, value = data[key]) => {
        const control = field(label, type, value, options);
        control.input.name = key;
        group.append(control.wrapper);
        fields.set(key, control.input);
        return control.input;
      };
      const idFields = ['authorized_user_ids'];
      add('enabled', '連携を有効にする', 'checkbox');
      add('authorized_user_ids', '許可するユーザー ID', 'textarea', [], data.authorized_user_ids.join('\n'));
      const labels = discord ? {token:'Bot トークン', persona_webhook_url:'ペルソナ Webhook URL'}
        : {token:'Channel Access Token', secret:'Channel Secret'};
      const secrets = credentials(labels, key => data[key + '_registered']);
      const help = element('p', 'ID を複数指定する場合は、改行またはカンマで区切ります。', 'management-note');
      const extra = element('div', '', 'sns-form');
      let responseModes;
      if (discord) {
        idFields.push('allowed_channel_ids', 'approval_command_allowlist');
        add('allowed_channel_ids', '許可するチャンネル ID', 'textarea', [], data.allowed_channel_ids.join('\n'));
        add('approval_command_allowlist', '承認コマンドを許可するユーザー ID', 'textarea', [], data.approval_command_allowlist.join('\n'));
        add('default_channel_id', '既定の送信先チャンネル ID', 'text');
        add('mention_only', 'メンション時のみ応答', 'checkbox');
        add('allow_autonomous_send', 'ペルソナの自律送信を許可', 'checkbox');
        responseModes = channelModes(data.channel_response_modes);
        const voice = element('details', '', 'sns-form');
        const voiceSettings = element('div', '', 'sns-fields');
        const voiceFields = [
          add('voice_input_enabled', '音声入力を有効にする', 'checkbox'),
          add('voice_input_confirm_transcript', '文字起こしを送信前に確認する', 'checkbox'),
          add('voice_input_timeout_minutes', '音声入力のタイムアウト（分）', 'number'),
          add('voice_input_stt_model', '文字起こしモデル', 'text'),
        ];
        voiceFields[2].min = 1;
        voiceFields[2].max = 180;
        voiceFields[3].placeholder = 'gemini-2.5-flash';
        for (const input of voiceFields) voiceSettings.append(input.closest('label'));
        voice.append(element('summary', '音声入力'), voiceSettings);
        extra.append(responseModes.panel, voice);
      } else {
        const linked = data.rooms.map(item => [item.id, item.label]);
        if (data.linked_room && !linked.some(([id]) => id === data.linked_room)) {
          linked.push([data.linked_room, data.linked_room + '（利用不可）']);
        }
        add('linked_room', '連携ルーム', 'select', [['', '自動選択'], ...linked]);
        const port = add('webhook_port', 'Webhook ポート', 'number');
        port.min = 1;
        port.max = 65535;
        extra.append(element('p', 'Webhook のパス　' + data.webhook_path, 'management-note'));
      }

      const initial = new Map([...fields].map(([key, input]) => [key, input.type === 'checkbox' ? input.checked : input.value]));
      const save = button('設定を保存', () => runAction(section, notice, async () => {
        const body = {};
        for (const [key, input] of fields) {
          const raw = input.type === 'checkbox' ? input.checked : input.value;
          if (raw === (key === 'enabled' ? snapshot.enabled : initial.get(key))) continue;
          if (input.type === 'number') {
            const number = input.valueAsNumber;
            if (!Number.isInteger(number) || number < Number(input.min) || number > Number(input.max)) {
              notice.textContent = input.closest('label').firstChild.textContent +
                'は ' + input.min + ' から ' + input.max + ' の整数で指定してください。';
              return;
            }
          }
          body[key] = idFields.includes(key) ? parseIds(raw)
            : input.type === 'number' ? input.valueAsNumber : raw;
        }
        if (responseModes) {
          const value = responseModes.value();
          if (!value) {
            notice.textContent = 'チャンネル別の応答モードに同じ ID が複数あります。';
            return;
          }
          if (JSON.stringify(value) !== JSON.stringify(data.channel_response_modes)) body.channel_response_modes = value;
        }
        for (const [key, password, clear] of secrets.fields) {
          if (clear.checked) body['clear_' + key] = true;
          else if (password.value.trim()) body[key] = password.value.trim();
        }
        renderSettings(await request({method:'PUT', body}));
        notice.textContent = '設定を保存しました。';
      }), 'primary');

      const migration = element('div', '', 'sns-form');
      if (discord && data.legacy_global?.configured) {
        const legacy = data.legacy_global;
        migration.append(element('h4', '旧共通 Discord 設定'));
        const legacyDetails = [
          legacy.enabled ? '有効' : '無効', legacy.token_registered ? 'トークン登録済み' : 'トークン未登録',
          legacy.linked_room, '許可ユーザー ' + legacy.authorized_user_count + ' 件',
          '許可チャンネル ' + legacy.allowed_channel_count + ' 件',
        ].filter(Boolean);
        migration.append(element('p', legacyDetails.join(' · '), 'management-note'));
        const migrate = (action, prompt) => {
          if (!confirm(prompt)) return;
          runAction(section, notice, async () => {
            renderSettings(await request({method:'POST', action}));
            notice.textContent = '旧共通設定を反映しました。';
          });
        };
        const buttons = [button('共通項目をコピー', () =>
          migrate('copy-global', '旧共通設定をこのルームにコピーしますか？'))];
        if (legacy.token_registered) buttons.push(button('ルーム Bot に移行', () =>
          migrate('migrate-global', '旧共通 Bot を停止し、このルームの Bot に移行しますか？')));
        migration.append(actionRow(...buttons));
      }
      settings.replaceChildren(
        element('p', discord ? '設定対象ルーム　' + room : 'アプリ共通設定', 'management-note'),
        group, help, secrets.grid, extra, actionRow(save), migration,
      );
      displayStatus(data);
    };

    this.root.append(section);
    update.click();
  }
}
