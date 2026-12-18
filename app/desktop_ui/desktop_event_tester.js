import {actionRow, button, element, field, formSection, runAction, status} from './external_sns_controls.js';

const examples = {
  switchbot_triggered: {summary:'書斎の照明が消えました', device:'study_light', state:'off'},
  stackchan_observed: {summary:'スタックチャンが呼びかけを検知しました', device:'stackchan', signal:'voice_detected'},
  stable_diffusion_result: {summary:'背景画像の候補を生成しました', prompt:'cozy study room at night', image_path:'generated.png'},
  sns_post_received: {summary:'疑似SNSに投稿が届きました', author:'friend_ai', text:'今日は星がきれい。'},
  custom: {summary:'外部ツールからの任意イベントです', details:{}},
};

export class DesktopEventTester {
  constructor(api, root) {
    this.api = api;
    this.root = root;
  }

  close() {
    this.root.replaceChildren();
  }

  open(room) {
    this.close();
    this.root.append(element('h2', '外部イベントテスター'));
    if (!room) {
      this.root.append(element('p', '送信先のルームを選択してください。'));
      return;
    }
    const type = field('イベント種別', 'select', 'switchbot_triggered', Object.keys(examples)
      .map(value => [value, value]));
    type.input.setAttribute('aria-label', 'イベント種別');
    const customType = field('任意のイベント種別', 'text');
    customType.wrapper.hidden = true;
    customType.input.placeholder = 'custom';
    type.input.addEventListener('change', () => {
      customType.wrapper.hidden = type.input.value !== 'custom';
    });
    const source = field('送信元', 'text', 'external_ui');
    const importance = field('重要度', 'select', 'normal', [
      ['low', '低'], ['normal', '通常'], ['high', '高'], ['critical', '緊急'],
    ]);
    const notify = field('通知トリガー', 'checkbox');
    const payload = field('イベント内容（JSON）', 'textarea', JSON.stringify(examples.switchbot_triggered, null, 2));
    payload.input.rows = 7;
    payload.input.spellcheck = false;
    const result = element('pre', '', 'management-note');
    result.hidden = true;
    result.style.whiteSpace = 'pre-wrap';
    result.style.overflowWrap = 'anywhere';
    const notice = status();
    const controls = element('div', '', 'sns-fields');
    controls.append(type.wrapper, customType.wrapper, source.wrapper, importance.wrapper);
    const form = formSection('テスト送信',
      element('p', '送信先ルーム　' + room, 'management-note'),
      element('p', '送信したイベントはルームの履歴に記録されます。', 'management-note'),
      controls, notify.wrapper, payload.wrapper);
    const example = button('入力例を使う', () => {
      payload.input.value = JSON.stringify(examples[type.input.value], null, 2);
    });
    const submit = button('イベントを送信', () => {
      result.hidden = true;
      result.textContent = '';
      if (!source.input.value.trim()) {
        notice.textContent = '送信元を入力してください。';
        source.input.focus();
        return;
      }
      let data;
      try {
        data = JSON.parse(payload.input.value);
      } catch {
        notice.textContent = 'イベント内容の JSON の形式を確認してください。';
        payload.input.focus();
        return;
      }
      if (data === null || Array.isArray(data) || typeof data !== 'object') {
        notice.textContent = 'イベント内容は JSON オブジェクトで入力してください。';
        payload.input.focus();
        return;
      }
      runAction(form, notice, async () => {
        const event = {
          event_type: type.input.value === 'custom' ? customType.input.value.trim() || 'custom' : type.input.value,
          source: source.input.value.trim(),
          event_data: data,
          trigger_notification: notify.input.checked,
          importance: importance.input.value,
        };
        const response = await this.api.get(this.api.roomPath(room, 'events'), {
          method:'POST', body:JSON.stringify(event), responseType:'response',
        });
        notice.textContent = 'HTTP ' + response.status + (response.ok ? ' · 送信結果' : ' · 送信エラー');
        const responseText = await response.text();
        try {
          result.textContent = JSON.stringify(JSON.parse(responseText), null, 2);
        } catch {
          result.textContent = responseText;
        }
        result.hidden = !result.textContent;
      });
    }, 'primary');
    form.append(actionRow(submit, example), notice, result);
    this.root.append(form);
  }
}
