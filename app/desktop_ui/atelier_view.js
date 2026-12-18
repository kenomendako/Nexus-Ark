import {AtelierPermissions} from './atelier_permissions.js';

const pages = {active:'現行', archived:'屋根裏部屋', apps:'Webアプリ', files:'ファイル'};

export class AtelierView {
  constructor({api,root,room,name,epoch}) {
    Object.assign(this,{api,root,room,name,epoch});
    root.innerHTML = `
      <h3>アトリエ</h3><p data-room></p>
      <div class="management-actions desktop-tabs" data-tabs role="group" aria-label="アトリエの表示"></div>
      <p role="status"></p>
      <details data-workspace-policy hidden>
        <summary>アトリエ作業領域の権限設定</summary>
        <form data-workspace-form><fieldset>
          <label><input type="checkbox" name="enabled"> アトリエ作業領域を有効にする</label>
          <label>作業領域の権限ティア
            <select name="permission_tier">
              <option value="read">読み取り（Read/Glob/Grep）</option>
              <option value="write">読み書き（アトリエ内のみ）</option>
              <option value="full">フル（Bash許可）</option>
            </select>
          </label>
          <label>除外ディレクトリ（改行またはカンマ区切り）<textarea name="exclude_dirs" rows="2"></textarea></label>
          <label>除外ファイル（改行またはカンマ区切り）<textarea name="exclude_files" rows="2"></textarea></label>
          <div class="desktop-action-row"><button type="submit" class="primary-button">作業領域権限を保存</button></div>
        </fieldset></form>
      </details>
      <section data-serve hidden>
        <p data-runtime></p><p data-save-result role="status"></p>
        <div class="management-actions desktop-action-row"><button type="button" class="soft-button" data-toggle-serve></button>
        <button type="button" class="secondary-button" data-reload-serve>状態を更新</button></div>
        <details data-connections><summary>配信と接続情報</summary>
          <form><fieldset><legend>アプリ共通</legend>
            <label>配信ホスト<input name="host" maxlength="253" required></label>
            <label>配信ポート<input name="port" type="number" min="1" max="65535" required></label>
            <label>Tailscale HTTPSのポート<input name="tailscale_https_port" type="number" min="1" max="65535" required></label>
            <label><input type="checkbox" name="auto_start_tailscale_serve"> 起動時にTailscale HTTPSを自動設定</label>
            <label><input type="checkbox" name="api_integration_enabled"> アプリへのAPI連携を有効にする</label>
            <p data-scope></p><p data-tailscale></p><p data-common-flags></p>
            <div class="management-actions desktop-action-row"><button type="submit" class="primary-button">配信設定を保存</button>
            <button type="button" class="soft-button" data-https>このポートにTailscale HTTPSを設定</button></div>
          </fieldset></form>
          <div class="desktop-action-row">
            <label><input type="checkbox" data-https-only> このルームではHTTPS接続のみ許可</label>
            <button type="button" class="secondary-button" data-save-room-policy>ルーム方針を保存</button>
          </div>
          <p data-room-policy></p>
        </details>
      </section>
      <nav data-folders hidden aria-label="フォルダーの場所"></nav>
      <ul data-items></ul><details data-permissions hidden></details>
      <section data-file hidden><h4></h4><p></p><button type="button" class="secondary-button">ダウンロード</button></section>
      <section data-work hidden><h4></h4><pre></pre></section>`;
    this.find = selector => root.querySelector(selector);
    this.permissions = new AtelierPermissions(this.find('[data-permissions]'),api,
      (context,view) => this.current(context,view));
    for (const [key,label] of Object.entries(pages)) {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.page = key;
      button.textContent = label;
      button.onclick = () => void this.load(key);
      this.find('[data-tabs]').append(button);
    }
  }

  open() {
    this.context = {room:this.room(), epoch:this.epoch()};
    this.find('[data-room]').textContent = this.context.room ? '対象ルーム ' + this.name() : 'ルームを選択してください。';
    void this.loadWorkspacePolicy();
    void this.load('active');
  }

  async loadWorkspacePolicy() {
    const context = this.context;
    const details = this.find('[data-workspace-policy]');
    const form = this.find('[data-workspace-form]');
    details.hidden = !context?.room;
    if (!context?.room) return;
    const fill = data => {
      form.dataset.revision = data.revision;
      form.elements.enabled.checked = Boolean(data.enabled);
      form.elements.permission_tier.value = data.permission_tier || 'write';
      form.elements.exclude_dirs.value = (data.exclude_dirs || []).join('\n');
      form.elements.exclude_files.value = (data.exclude_files || []).join('\n');
    };
    try {
      const data = await this.get(context, 'workspace-policy');
      if (this.context !== context || data.room_id !== context.room) return;
      fill(data);
    } catch { /* ignore */ }
    form.onsubmit = async event => {
      event.preventDefault();
      if (!form.dataset.revision) return;
      const status = this.find(':scope > [role=status]');
      const splitList = val => String(val || '').split(/[\n,]/).map(v => v.trim()).filter(Boolean);
      const payload = {
        revision: form.dataset.revision,
        enabled: form.elements.enabled.checked,
        permission_tier: form.elements.permission_tier.value,
        exclude_dirs: splitList(form.elements.exclude_dirs.value),
        exclude_files: splitList(form.elements.exclude_files.value),
      };
      form.querySelector('fieldset').disabled = true;
      status.textContent = '作業領域権限を保存中…';
      try {
        const saved = await this.api.get(this.api.roomPath(context.room, 'desktop-atelier/workspace-policy'), {
          method: 'PUT', body: JSON.stringify(payload),
        });
        if (this.context !== context) return;
        fill(saved);
        status.textContent = '作業領域権限を保存しました。';
      } catch (error) {
        if (this.context === context) status.textContent = error.apiMessage || '作業領域権限を保存できませんでした。';
      } finally {
        if (this.context === context) form.querySelector('fieldset').disabled = false;
      }
    };
  }

  close() { this.context = null; this.permissions.close(); }

  current(context, view) {
    return this.context === context && this.view === view && this.room() === context.room && this.epoch() === context.epoch;
  }

  get(context, endpoint) {
    return this.api.get(this.api.roomPath(context.room,'desktop-atelier/'+endpoint));
  }

  async load(page, folder="", outcome=null) {
    const context = this.context;
    const view = this.view = {page, selected:null};
    this.permissions.close();
    for (const button of this.root.querySelectorAll('[data-page]')) {
      button.setAttribute('aria-pressed', String(button.dataset.page === page));
      button.disabled = !context?.room;
    }
    const list = this.find('[data-items]');
    const status = this.find(':scope > [role=status]');
    const workDetail = this.find('[data-work]');
    workDetail.hidden = true;
    workDetail.querySelector('h4').textContent = '';
    workDetail.querySelector('pre').textContent = '';
    const fileDetail = this.find('[data-file]');
    fileDetail.hidden = true;
    fileDetail.querySelector('h4').textContent = '';
    fileDetail.querySelector('p').textContent = '';
    fileDetail.querySelector('button').onclick = null;
    const serve = this.find('[data-serve]');
    serve.hidden = true;
    if (!outcome) this.find('[data-save-result]').textContent = '';
    this.find('[data-folders]').hidden = page !== 'files';
    if (page === 'files') this.renderFolders(folder);
    list.replaceChildren();
    status.textContent = '';
    if (!context?.room) return;
    if (page === 'apps') this.permissions.open(context,view,this.name());
    status.textContent = '読み込み中…';
    try {
      const endpoint = page === 'files' ? 'files?'+new URLSearchParams({folder})
        : page === 'apps' ? 'apps' : 'works?view='+page;
      const data = await this.get(context,endpoint);
      if (!this.current(context,view) || data.room_id !== context.room) return;
      if (page === 'files') {
        status.textContent = data.entries.length ? '' : 'このフォルダーに取り出せるファイルはありません。';
        list.replaceChildren(...data.entries.map(entry => this.fileRow(context,view,entry)));
      } else if (page === 'apps') {
        this.renderServe(context,view,data,outcome);
        status.textContent = data.apps.length ? '' : '登録済みのWebアプリはありません。';
        list.replaceChildren(...data.apps.map(app => this.appRow(context,view,app,data.runtime.host)));
      } else {
        status.textContent = data.works.length ? '' : 'この一覧に作品はありません。';
        list.replaceChildren(...data.works.map(work => this.workRow(context,view,work)));
      }
    } catch (error) {
      if (this.current(context,view)) status.textContent = error.apiMessage || 'アトリエを読み込めませんでした。';
    }
  }

  hostScope(host) {
    const value = host.trim();
    if (['127.0.0.1','localhost','::1'].includes(value)) return 'このPC内から接続できます。';
    if (['0.0.0.0','::'].includes(value)) return 'このPCのネットワーク上の全インターフェースで待ち受けます。';
    return value + ' に割り当てられたネットワークから接続できます。';
  }

  renderServe(context, view, state, outcome) {
    const section = this.find('[data-serve]');
    section.hidden = false;
    const form = section.querySelector('form');
    const running = state.runtime.state === 'running';
    const message = this.find('[data-save-result]');
    const toggle = this.find('[data-toggle-serve]');
    const runtimeLabels = {running:'稼働中', starting:'起動中', stopping:'停止処理中', stopped:'停止中', failed:'起動失敗'};
    this.find('[data-runtime]').textContent =
      '配信サーバー ' + runtimeLabels[state.runtime.state] + (running ? ' · '+state.runtime.host+':'+state.runtime.port : '') +
      ((outcome?.error || state.runtime.error) ? '。' + (outcome?.error || state.runtime.error) : '') +
      (!state.enabled ? ' · 保存済み設定は無効' : ' · 保存済み設定は有効');
    if (outcome?.message) message.textContent = outcome.message;
    const actual = state.tailscale;
    this.find('[data-tailscale]').textContent = 'Tailscale HTTPS · ' +
      (actual.configured ? '設定済み ' + actual.dns_name + ':' + state.tailscale_https_port + (actual.funnel ? '（Funnelで公開）' : '')
        : !actual.available ? '接続状態を確認できません' : actual.occupied ? 'ポートが別の配信で使用中' : '未設定');
    this.find('[data-common-flags]').textContent =
      '起動時のTailscale自動設定 ' + (state.auto_tailscale ? '有効' : '無効') +
      ' · アプリへのAPI連携 ' + (state.api_integration ? '有効' : '無効');
    this.find('[data-room-policy]').textContent =
      'このルーム · HTTPS限定 ' + (state.https_only ? '有効。旧本体と同様、ここから起動するとPC内待ち受けに設定します。' : '無効');
    for (const key of ['host','port','tailscale_https_port']) form.elements[key].value = state[key];
    form.elements.auto_start_tailscale_serve.checked = Boolean(state.auto_tailscale);
    form.elements.api_integration_enabled.checked = Boolean(state.api_integration);
    const httpsOnlyCheckbox = section.querySelector('[data-https-only]');
    httpsOnlyCheckbox.checked = Boolean(state.https_only);
    const savePolicyBtn = section.querySelector('[data-save-room-policy]');
    savePolicyBtn.disabled = !state.https_only_revision;
    savePolicyBtn.onclick = () => {
      if (!state.https_only_revision) return;
      void execute('room-policy', {revision: state.https_only_revision, https_only: httpsOnlyCheckbox.checked});
    };
    const host = form.elements.host;
    const updateScope = () => {
      this.find('[data-scope]').textContent = this.hostScope(state.https_only ? '127.0.0.1' : host.value)
        + ' 配信されたWebアプリは、この接続先に届く端末から認証なしで開けます。';
    };
    host.oninput = updateScope;
    updateScope();
    const execute = async (endpoint, payload) => {
      if (view.busy || !this.current(context,view)) return;
      view.busy = true;
      form.querySelector('fieldset').disabled = true;
      toggle.disabled = true;
      const reload = this.find('[data-reload-serve]');
      reload.disabled = true;
      message.textContent = '処理中…';
      try {
        const result = await this.api.get(this.api.roomPath(context.room,'desktop-atelier/'+endpoint), {
          method:payload ? 'PUT' : 'POST', body:payload ? JSON.stringify(payload) : undefined, timeoutMs:60000,
        });
        if (!this.current(context,view) || result.room_id !== context.room) return;
        await this.load('apps','',{message: result.saved ? '配信設定を保存しました。' : result.message, error:result.runtime?.error});
      } catch (error) {
        if (!this.current(context,view)) return;
        message.textContent = error.apiMessage || '処理結果を確認できませんでした。状態を更新してください。';
      } finally {
        if (this.current(context,view)) {
          view.busy = false;
          form.querySelector('fieldset').disabled = false;
          toggle.disabled = false;
          reload.disabled = false;
        }
      }
    };
    const payload = enabled => ({
      enabled, host:host.value, port:Number(form.elements.port.value),
      tailscale_https_port:Number(form.elements.tailscale_https_port.value),
      auto_start_tailscale_serve: form.elements.auto_start_tailscale_serve.checked,
      api_integration_enabled: form.elements.api_integration_enabled.checked,
      revision:state.revision,
    });
    form.querySelector('fieldset').disabled = false;
    this.find('[data-reload-serve]').disabled = false;
    this.find('[data-reload-serve]').onclick = () => void this.load('apps');
    toggle.disabled = false;
    toggle.textContent = running || state.runtime.state === 'stopping' ? 'アプリ配信を停止' : 'アプリ配信を有効にする';
    const existingHttps = actual.configured
      ? ' 現在のHTTPS転送先 ' + actual.dns_name + ':' + state.tailscale_https_port +
        (actual.funnel ? ' はFunnelでインターネットに公開されています。' : ' はTailscale内から接続できます。')
      : '';
    const enablePrompt = () => this.find('[data-scope]').textContent + existingHttps +
      ' 配信ポート ' + form.elements.port.value +
      (state.auto_tailscale ? '。起動後にTailscale HTTPSの自動設定も実行します。' : '') +
      ' アプリ共通の配信を開始しますか？';
    toggle.onclick = () => {
      if (running || state.runtime.state === 'stopping') {
        if (confirm('全ルームのアトリエ配信を停止しますか？')) {
          const {host,port,tailscale_https_port,revision} = state;
          void execute('serve',{enabled:false,host,port,tailscale_https_port,revision});
        }
      } else if (form.reportValidity() && confirm(enablePrompt())) void execute('serve',payload(true));
    };
    form.onsubmit = event => {
      event.preventDefault();
      if (!state.enabled || confirm(enablePrompt())) void execute('serve',payload(state.enabled));
    };
    const https = this.find('[data-https]');
    https.disabled = !running || !actual.available;
    https.onclick = () => {
      if (confirm('Tailscale HTTPS ポート ' + state.tailscale_https_port + ' に、このアトリエの配信を設定しますか？')) {
        void execute('serve/tailscale');
      }
    };
  }

  renderFolders(folder) {
    const navigation = this.find('[data-folders]');
    const parts = folder ? folder.split('/') : [];
    navigation.replaceChildren(...['workspace',...parts].map((name,index) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = name;
      if (index === parts.length) button.setAttribute('aria-current','location');
      else button.onclick = () => void this.load('files',parts.slice(0,index).join('/'));
      return button;
    }));
  }

  fileRow(context, view, entry) {
    const row = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = entry.name;
    if (entry.directory) {
      button.setAttribute('aria-label','フォルダー '+entry.name);
      button.onclick = () => void this.load('files',entry.path);
    } else {
      button.onclick = () => this.selectFile(context,view,entry);
    }
    row.append(button);
    return row;
  }

  selectFile(context,view,entry) {
    const selection = view.selected = {};
    const detail = this.find('[data-file]');
    const download = detail.querySelector('button');
    const status = this.find(':scope > [role=status]');
    detail.hidden = false;
    detail.querySelector('h4').textContent = entry.name;
    detail.querySelector('p').textContent = '保存場所 workspace/' + entry.path;
    download.disabled = false;
    status.textContent = '';
    download.onclick = async () => {
      if (!this.current(context,view) || view.selected !== selection) return;
      download.disabled = true;
      status.textContent = 'ファイルを取得中…';
      try {
        const response = await this.api.roomAssetResponse(context.room,'desktop-atelier/files/download',entry.path,null,300000);
        const blob = await response.blob();
        if (!this.current(context,view) || view.selected !== selection) return;
        const link = document.createElement('a');
        link.href = URL.createObjectURL(blob);
        link.download = entry.name;
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(link.href),10000);
        status.textContent = 'ダウンロードを開始しました。';
      } catch {
        if (this.current(context,view) && view.selected === selection) status.textContent = 'ファイルを取り出せませんでした。一覧を開き直してください。';
      } finally {
        if (this.current(context,view) && view.selected === selection) download.disabled = false;
      }
    };
  }

  workRow(context, view, work) {
    const row = document.createElement('li');
    const title = document.createElement(work.state === 'unlocked' ? 'button' : 'strong');
    title.textContent = work.title;
    if (work.state === 'unlocked') {
      title.type = 'button';
      title.onclick = async () => {
        const selection = view.selected = {};
        const detail = this.find('[data-work]');
        const status = this.find(':scope > [role=status]');
        detail.hidden = true;
        status.textContent = '作品を読み込み中…';
        try {
          const data = await this.get(context,'works/'+encodeURIComponent(work.work_id));
          if (!this.current(context,view) || view.selected !== selection ||
              data.room_id !== context.room || data.work_id !== work.work_id) return;
          detail.querySelector('h4').textContent = work.title;
          detail.querySelector('pre').textContent = data.body;
          detail.hidden = false;
          status.textContent = '';
        } catch (error) {
          if (this.current(context,view) && view.selected === selection) {
            status.textContent = error.apiMessage || '作品を読み込めませんでした。';
          }
        }
      };
    }
    const meta = document.createElement('p');
    meta.textContent = [work.kind,work.created_at].filter(Boolean).join(' · ');
    row.append(title,meta);
    if (view.page === 'archived') {
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'danger-button';
      del.textContent = '屋根裏から削除';
      del.onclick = async () => {
        if (!confirm(`屋根裏部屋の作品「${work.title}」を削除しますか？この操作は取り消せません。`)) return;
        const status = this.find(':scope > [role=status]');
        del.disabled = true;
        status.textContent = '削除中…';
        try {
          await this.api.get(this.api.roomPath(context.room, 'desktop-atelier/works/' + encodeURIComponent(work.work_id)), {method: 'DELETE'});
          if (!this.current(context, view)) return;
          await this.load('archived');
          status.textContent = `「${work.title}」を屋根裏部屋から削除しました。`;
        } catch (error) {
          if (this.current(context, view)) {
            del.disabled = false;
            status.textContent = error.apiMessage || '作品を削除できませんでした。';
          }
        }
      };
      row.append(del);
    }
    return row;
  }

  appRow(context, view, app, bind) {
    const row = document.createElement('li');
    const title = document.createElement('strong');
    title.textContent = app.name;
    row.append(title);
    const actions = document.createElement('div');
    actions.className = 'management-actions desktop-action-row';
    row.append(actions);
    const isLocal = ['localhost','127.0.0.1','[::1]'].includes(location.hostname);
    const direct = app.http_url ? new URL(app.http_url) : null;
    if (direct && !isLocal && ['0.0.0.0','::'].includes(bind)) direct.hostname = location.hostname;
    const reachable = isLocal || !['127.0.0.1','localhost','::1'].includes(bind);
    const target = isLocal ? direct?.href || app.https_url : app.https_url || (reachable ? direct?.href : null);
    if (target) {
      const link = document.createElement('a');
      link.textContent = '開く';
      link.href = target;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      actions.append(link);
    }
    if (app.https_url) {
      const qr = document.createElement('button');
      const result = document.createElement('div');
      const image = document.createElement('img');
      qr.type = 'button';
      qr.className = 'soft-button';
      qr.textContent = 'スマホ用QRコード';
      image.alt = 'スマホ用QRコード';
      result.hidden = true;
      result.append(image);
      qr.setAttribute('aria-expanded','false');
      qr.onclick = async () => {
        if (!result.hidden) {
          result.hidden = true;
          qr.setAttribute('aria-expanded','false');
          return;
        }
        qr.disabled = true;
        const status = this.find(':scope > [role=status]');
        try {
          if (!image.getAttribute('src')) {
            const data = await this.get(context,'apps/'+encodeURIComponent(app.name)+'/qr');
            if (!this.current(context,view) || data.room_id !== context.room || data.app !== app.name) return;
            image.src = data.source;
          }
          result.hidden = false;
          qr.setAttribute('aria-expanded','true');
        } catch (error) {
          if (this.current(context,view)) status.textContent = error.apiMessage || 'QRコードを取得できませんでした。';
        } finally {
          qr.disabled = false;
        }
      };
      actions.append(qr);
      row.append(result);
    } else if (target || direct) {
      const hint = document.createElement('p');
      hint.textContent = target ? 'スマホ用QRコードにはTailscaleの接続先が必要です。'
        : 'この端末から開くにはTailscale HTTPSを設定してください。';
      row.append(hint);
    }
    const iconDetails = document.createElement('details');
    iconDetails.className = 'atelier-icon-details';
    iconDetails.innerHTML = `
      <summary>アプリアイコンを設定</summary>
      <form class="atelier-icon-form">
        <label>通常アイコン（PNG/JPEG/WebP）<input type="file" name="normal_file" accept="image/png,image/jpeg,image/webp" required></label>
        <label>枠いっぱい用・任意（maskable）<input type="file" name="maskable_file" accept="image/png,image/jpeg,image/webp"></label>
        <button type="submit" class="secondary-button">アイコンを保存</button>
      </form>`;
    const iconForm = iconDetails.querySelector('form');
    iconForm.onsubmit = async event => {
      event.preventDefault();
      const normal = iconForm.elements.normal_file.files[0];
      if (!normal) return;
      const body = new FormData();
      body.set('normal_file', normal);
      const maskable = iconForm.elements.maskable_file.files[0];
      if (maskable) body.set('maskable_file', maskable);
      const status = this.find(':scope > [role=status]');
      const submit = iconForm.querySelector('button[type="submit"]');
      submit.disabled = true;
      status.textContent = 'アイコンを設定中…';
      try {
        const res = await fetch(this.api.roomPath(context.room, 'desktop-atelier/apps/' + encodeURIComponent(app.name) + '/icon'), {
          method: 'POST', headers: {Authorization: `Bearer ${this.api.token}`}, body, cache: 'no-store',
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.detail?.message || data.detail || '設定に失敗しました。');
        if (this.current(context, view)) {
          iconForm.reset();
          status.textContent = data.message || 'アイコンを設定しました。';
        }
      } catch (err) {
        if (this.current(context, view)) status.textContent = err.message || 'アイコンを設定できませんでした。';
      } finally {
        submit.disabled = false;
      }
    };
    row.append(iconDetails);
    return row;
  }
}
