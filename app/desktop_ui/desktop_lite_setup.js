import {actionRow, button, element, field, formSection, runAction, status} from './external_sns_controls.js';

const ROOT = '/api/v1/desktop/lite-setup';
const tailLabels = {ready:'接続可能', unavailable:'利用不可', not_served:'Serve 未設定', unchecked:'未確認'};

export class DesktopLiteSetup {
  constructor(api, root, openTravel, openOwner) {
    this.openOwner = openOwner;
    this.openTravel = openTravel;
    this.api = api;
    this.root = root;
  }

  close() {
    this.root.replaceChildren();
  }

  open() {
    this.close();
    const view = element('div', '', 'external-sns');
    const feedback = status();
    const cards = element('div', '', 'external-sns');
    const request = (suffix = '', method = 'GET', body) => this.api.get(ROOT + suffix, {
      method, body:JSON.stringify(body), timeoutMs:45000,
    });
    const perform = work => runAction(view, feedback, work);
    const diagnostic = element('div', '', 'sns-form');
    const renderDiagnostic = data => {
      const {gateway, tailscale, cloudflare} = data;
      const state = [
        'API Gateway　稼働中 · ポート ' + gateway.port + (gateway.require_auth ? ' · Token認証あり' : ' · Token認証なし'),
        'Tailscale　' + (tailLabels[tailscale.state] || '未確認'),
        'Cloudflare　' + (cloudflare.message || (cloudflare.worker_url_registered ? '接続先登録済み · 未診断' : '接続先未登録')),
      ];
      diagnostic.replaceChildren(...state.map(line => element('p', line, 'management-note')));
      if (tailscale.state === 'unchecked') {
        diagnostic.append(element('p', 'Tailscale を使う場合は「安全診断を実行」でスマホ用の URL を確認できます。', 'management-note'));
      }
      if (tailscale.lite_url) {
        const link = element('a', 'Tailscale 経由で Lite を開く');
        link.href = tailscale.lite_url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        const addresses = element('div', '', 'management-note');
        addresses.style.overflowWrap = 'anywhere';
        addresses.append(element('p', 'スマホで開く URL　' + link.href),
          element('p', '本体の API URL　' + link.origin));
        diagnostic.append(link, addresses);
      }
      if (gateway.lan_origin) {
        const lan = element('div', '', 'management-note');
        lan.style.overflowWrap = 'anywhere';
        lan.append(element('p', '同じWi-Fiで開く候補　' + gateway.lan_origin + '/lite/'),
          element('p', '同じWi-Fi用の API URL　' + gateway.lan_origin),
          element('p', 'HTTPは暗号化されません。信頼できる家庭内だけで使い、外出時やホーム画面への追加にはHTTPSを使ってください。'));
        diagnostic.append(lan);
      }
      if (data.warnings?.length) {
        const list = element('ul');
        for (const warning of data.warnings) list.append(element('li', warning));
        diagnostic.append(list);
      }
    };

    const render = data => {
      renderDiagnostic(data);
      const cloud = data.cloudflare;
      const fields = [
        ['worker_url', 'Worker URL', cloud.worker_url_registered],
        ['owner_token', '本体確認キー', cloud.owner_token_registered],
        ['bundle_signing_key', '帰宅データ確認キー', cloud.bundle_signing_key_registered],
      ].map(([key, label, registered]) => {
        const control = field(label, 'password');
        control.input.autocomplete = 'new-password';
        control.input.placeholder = registered ? '登録済み' : '未登録';
        return [key, control];
      });
      const form = element('div', '', 'sns-fields');
      form.append(...fields.map(([, control]) => control.wrapper));
      const connect = formSection('PCとつなぐ',
        element('p', '1. 下の「安全診断を実行」で接続先を確認し、スマホで Lite を開きます。'),
        element('p', '2. スマホの「設定」→「本体への接続」に API URL（末尾の /lite/ は不要）と所有者Tokenを入力し、「接続」を押します。'),
        actionRow(button('所有者Tokenを確認', this.openOwner)),
      );
      const reconnect = formSection('つなぎ直す',
        element('p', '本体PCが起動していることを確認し、スマホの会話画面で接続状態を開いて「再試行」を押します。'),
        element('p', '認証エラーなら「設定」→「本体への接続」で API URL と最新の所有者Tokenを確認します。独立モードの端末登録コードとは別です。'),
        element('p', '独立モード中なら、未送信の会話を確認してから帰宅してください。再接続のために端末登録を解除する必要はありません。'));
      const setup = formSection('PCを止めて使う',
        element('p', 'クラウドを準備し、AIの接続とモデルを設定してからスマホを登録します。すでに準備した方は「Lite 端末」に進めます。'));
      const cloudHost = element('div');
      setup.append(cloudHost);
      // 古い本体では追加ファイルの配信前でも、通常の会話や接続管理を使えるようにする。
      import('./lite_cloud_setup.js').then(({liteCloudSetup, liteRuntimeSetup}) => {
        if (cloudHost.isConnected) cloudHost.append(liteRuntimeSetup(this.api), liteCloudSetup(this.api));
      }).catch(() => {
        cloudHost.textContent = '初回準備を読み込めません。更新後は本体の次回起動後に画面を再読み込みしてください。';
      });
      const connection = element('details', '', 'management-card');
      connection.append(element('summary', '作成済みクラウドの接続情報を手動で設定'),
        element('p', '接続先を変更する場合は両方のキーを再入力します。現在の接続先を使う場合は空欄で保存済みのキーを保持できます。', 'management-note'),
        form,
        actionRow(button('接続設定を保存', () => perform(async () => {
          const updates = Object.fromEntries(fields.flatMap(([key, control]) =>
            control.input.value.trim() ? [[key, control.input.value.trim()]] : []));
          const saved = await request('', 'PUT', updates);
          render(saved);
          feedback.textContent = '接続設定を保存しました。';
        }), 'primary')),
      );
      const devices = element('div', '', 'sns-form');
      const pairing = element('p', '', 'management-note');
      const ttl = field('登録コードの有効期限', 'select', '15', [[5,'5分'],[15,'15分'],[30,'30分']]);
      ttl.input.setAttribute('aria-label', '登録コードの有効期限');
      const updateDevices = async () => {
        const response = await request('/devices', 'POST', {action:'list'});
        devices.replaceChildren();
        if (!response.devices.length) devices.append(element('p', '登録済みの Lite 端末はありません。'));
        for (const item of response.devices) {
          const row = actionRow(element('span', [item.display_name || item.device_id,
            item.revoked ? '失効済み' : '有効', item.last_used_at].filter(Boolean).join(' · ')));
          if (!item.revoked) row.append(button('接続を解除', () => {
            if (!confirm((item.display_name || item.device_id) + ' の接続を解除しますか？')) return;
            perform(async () => {
              const result = await request('/devices', 'POST', {action:'revoke', device_id:item.device_id});
              await updateDevices();
              feedback.textContent = result.revoked ? '端末の接続を解除しました。' : '解除対象の状態を確認してください。';
            });
          }, 'danger'));
          devices.append(row);
        }
      };
      const deviceCard = formSection('Lite 端末',
        element('p', 'スマホの Lite で「設定」→「独立モードの準備」を開き、インストール方法とクラウド URL を確認します。登録コードは承認する端末だけに渡してください。コードは一度だけ使えます。', 'management-note'),
        ttl.wrapper, actionRow(
          button('登録コードを発行', () => perform(async () => {
            pairing.textContent = '';
            const result = await request('/devices', 'POST', {action:'pairing_code', ttl_minutes:Number(ttl.input.value)});
            pairing.textContent = '登録コード　' + result.code + '（' + result.ttl_minutes + '分）';
            feedback.textContent = '登録コードを発行しました。';
          }), 'primary'),
          button('端末一覧を更新', () => perform(async () => {
            await updateDevices();
            feedback.textContent = '端末一覧を更新しました。';
          })),
        ), pairing, devices,
      );
      const jump = (label, target) => button(label, () => {
        const heading = target.querySelector('h3');
        heading.tabIndex = -1;
        heading.focus({preventScroll:true});
        heading.scrollIntoView({block:'start'});
      });
      const shortcuts = element('div', '', 'lite-shortcuts');
      shortcuts.append(jump('PCとつなぐ', connect), jump('PCを止めて使う', setup),
        jump('つなぎ直す', reconnect), jump('スマホを登録', deviceCard));
      cards.replaceChildren(
        shortcuts,
        connect,
        formSection('接続状態・安全診断', diagnostic, actionRow(button('安全診断を実行', () => perform(async () => {
          renderDiagnostic(await request('/diagnose', 'POST'));
          feedback.textContent = '安全診断を更新しました。';
        }))),
        element('p', 'この画面では API Gateway の停止・認証無効化・現在の所有者セッションの失効はできません。', 'management-note')),
        reconnect, setup, connection, deviceCard,
      );
    };
    const load = () => perform(async () => {
      render(await request());
      feedback.textContent = '';
    });
    view.append(element('h2', 'Lite 接続・初回設定'),
      actionRow(button('Liteのお出かけ・帰宅を開く', this.openTravel)), feedback, cards);
    this.root.append(view);
    cards.append(actionRow(button('接続状態を取得', load)));
    load();
  }
}
