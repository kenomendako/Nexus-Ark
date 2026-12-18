import {actionRow, button, element, field, formSection, runAction, status} from './external_sns_controls.js';
import {bindImageModel, renderImageModels} from './model_extras.js';

export function liteRuntimeSetup(api) {
  const notice = status();
  const content = element('div', '', 'sns-form');
  const card = formSection('Liteの準備ツール（Node / Wrangler）',
    element('p', 'Windows x64配布版の初回導入と修復に使います。状態確認では外部接続しません。', 'management-note'),
    actionRow(button('準備ツールの状態を確認', () => request())), notice, content);

  function request(path = '', body = {}) {
    return runAction(card, notice, async () => {
      content.replaceChildren();
      const result = await api.get('/api/v1/desktop/lite-setup/runtime' + path, {
        ...(path ? {method:'POST', body:JSON.stringify(body)} : {}), timeoutMs:600000,
      });
      if (!card.isConnected) return;
      notice.textContent = [result.summary, result.detail].filter(Boolean).join(' ');
      if (!path && result.can_check_repair) {
        content.append(actionRow(button('導入・修復の手順を確認', () => request('/check'))));
      } else if (path === '/check' && result.ticket) {
        const check = field(result.agreement, 'checkbox');
        const submit = button(result.label, () => {
          if (check.input.checked) request('/apply', {ticket:result.ticket, confirmed:true});
        }, 'primary');
        submit.disabled = true;
        check.input.onchange = () => { submit.disabled = !check.input.checked; };
        content.append(check.wrapper, actionRow(submit));
      }
    });
  }
  return card;
}

export function liteCloudSetup(api) {
  const notice = status();
  const content = element('div', '', 'sns-form');
  const card = formSection('独立モードの初回準備',
    element('p', 'PCを止めて会話するための準備です。初回は本体PCのブラウザから進めてください。状態の確認だけでは外部に接続しません。', 'management-note'),
    actionRow(button('初回準備の状態を確認', () => request('open'))), notice, content);

  let ticket = '';
  function request(action, values = {}) {
    return runAction(card, notice, async () => {
      const body = {action, ticket, ...values};
      content.replaceChildren();
      ticket = '';
      notice.textContent = action === 'login' ? '本体PCのブラウザでCloudflareへのログインを完了してください。' : '確認中です。完了までこの画面を開いたままお待ちください。';
      const result = await api.get('/api/v1/desktop/lite-setup/cloud', {
        method: 'POST', body: JSON.stringify(body), timeoutMs: 600000,
      });
      if (!card.isConnected) return;
      ticket = result.ticket;
      notice.textContent = result.notice || result.summary;
      render(result);
    });
  }

  function confirmStep(action, label, agreement, fields = [], values = () => ({})) {
    const check = field(agreement, 'checkbox');
    const submit = button(label, () => {
      if (check.input.checked) request(action, {confirmed: true, ...values()});
    }, 'primary');
    submit.disabled = true;
    check.input.onchange = () => { submit.disabled = !check.input.checked; };
    for (const control of fields) {
      control.input.addEventListener('input', () => {
        check.input.checked = false;
        submit.disabled = true;
      });
      content.append(control.wrapper);
    }
    content.append(check.wrapper, actionRow(submit));
  }

  function render(data) {
    const can = action => data.actions.includes(action);
    const note = text => {
      const node = element('p', text, 'management-note');
      node.style.whiteSpace = 'pre-line';
      node.style.overflowWrap = 'anywhere';
      content.append(node);
    };
    const options = list => list.map((item, index) => [String(index), item]);
    if (!data.worker) note(data.release);
    if (data.details) note(data.details);
    if (can('check')) content.append(actionRow(button(data.check_label || 'Cloudflareの接続・アカウントを確認', () => request('check'))));
    if (can('account')) {
      const account = field('Cloudflareアカウント', 'select', '0', options(data.accounts));
      content.append(account.wrapper, actionRow(button('選んだアカウントの資源を確認',
        () => request('account', {selection: account.input.selectedIndex}))));
    }
    if (can('login')) {
      confirmStep('login', 'Cloudflareにログインする',
        '本体PCのブラウザで公式認証を開きます。既存のログイン先が切り替わる場合があります。');
    }
    if (can('plan')) content.append(actionRow(button('新しいLite用クラウドの作成内容を確認', () => request('plan'))));
    if (data.plan) note(data.plan);
    if (can('prepare')) {
      const domain = field('Cloudflareの公開名（Subdomain）', 'text', data.subdomain);
      domain.input.placeholder = 'my-subdomain.workers.dev';
      note('中断しても作成済みの保存領域などが残る場合があります。公開は次の画面で別に確認します。');
      confirmStep('prepare', data.button, data.consent, [domain], () => ({subdomain: domain.input.value.trim()}));
    }
    if (data.publication) note(data.publication);
    if (can('publish')) {
      confirmStep('publish', data.button, '公開URL、残る資源、料金の可能性を確認し、このLite用クラウドの公開・接続確認に同意します。');
    }
    if (!data.worker) return;
    content.append(element('h4', 'AIサービスとモデルを選ぶ'));
    note('接続先　' + data.worker);
    if (can('register')) {
      const key = field('本体の保存済みキー → クラウドの登録先', 'select', '0', options(data.keys));
      confirmStep('register', '選んだキーをLiteに登録',
        '選んだキー1件を自分のCloudflareに送信します。登録済みの枠を選ぶと上書きされ、AIの利用時には料金が発生する場合があります。',
        [key], () => ({selection: key.input.selectedIndex}));
    } else {
      note('登録候補がありません。本体の「設定」→「APIキー」とクラウド作成時の接続情報を確認してください。作成記録を照合できない接続先には送信できません。');
    }
    if (can('route')) {
      const profiles = data.profiles;
      const current = Math.max(0, profiles.findIndex(profile => profile.current));
      const profile = field('Liteで使う接続', 'select', String(current), options(profiles.map(item => item.label)));
      const choices = field('モデル候補', 'select');
      choices.input.id = 'lite-cloud-models';
      const model = field('モデルID（手入力可）', 'text');
      bindImageModel(choices.input, model.input);
      const refresh = () => {
        const selected = profiles[profile.input.selectedIndex];
        model.input.value = selected.current || selected.models[0] || '';
        renderImageModels(choices.input, model.input, selected.models);
      };
      profile.input.onchange = refresh;
      refresh();
      confirmStep('route', '接続とモデルを保存', 'この接続とモデルを独立モードで使います。', [profile, choices, model],
        () => ({selection: profile.input.selectedIndex, model: model.input.value.trim()}));
    }
  }
  return card;
}
