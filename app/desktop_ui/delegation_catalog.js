const BASE = '/api/v1/desktop/delegation-catalog';
const splitLines = val => String(val || '').split(/[\n,]/).map(v => v.trim()).filter(Boolean);

export class DelegationCatalogView {
  constructor({api, root, epoch = () => 0}) {
    Object.assign(this, {api, root, epoch});
    this.tab = 'playbooks';
    this.playbooks = [];
    this.proposals = [];
    this.roles = [];
    this.activeLayer = 'user';
    this.busy = false;
    root.innerHTML = `
      <h3>プレイブック・ロール管理（全ルーム共通）</h3>
      <div class="desktop-tabs" data-catalog-tabs role="group" aria-label="委任カタログの種別">
        <button type="button" data-tab="playbooks" aria-pressed="true">プレイブック</button>
        <button type="button" data-tab="proposals" aria-pressed="false">改善提案レビュー</button>
        <button type="button" data-tab="roles" aria-pressed="false">ロール</button>
      </div>
      <div class="management-actions desktop-action-row">
        <button type="button" class="secondary-button" data-reload>一覧を更新</button>
      </div>
      <p role="status"></p>

      <section data-pane="playbooks">
        <div class="management-actions desktop-action-row">
          <button type="button" class="secondary-button" data-pb-new>新規プレイブック</button>
        </div>
        <ul data-pb-list class="catalog-list"></ul>
        <form data-pb-form><fieldset>
          <legend data-pb-legend>プレイブック編集</legend>
          <div class="management-actions desktop-action-row">
            <button type="button" class="soft-button" data-pb-copy hidden>ユーザー層に複製して編集</button>
          </div>
          <label>ID（半角英数字・ハイフン・アンダースコア）<input name="id" pattern="[A-Za-z0-9_-]+" maxlength="80" required></label>
          <label>タイトル<input name="title" maxlength="160" required></label>
          <label>概要<input name="summary" maxlength="500"></label>
          <label>適用条件
            <select name="apply_kind">
              <option value="general">全般</option>
              <option value="atelier">アトリエ制作</option>
              <option value="research">リサーチ・調査</option>
              <option value="keyword">キーワード一致</option>
            </select>
          </label>
          <label>キーワード（改行・カンマ区切り）<textarea name="keywords" rows="2"></textarea></label>
          <label>優先度（0〜999）<input name="priority" type="number" min="0" max="999" value="50" required></label>
          <label>本文（Markdown）<textarea name="body" rows="7" maxlength="20000" required></textarea></label>
          <div class="management-actions desktop-action-row">
            <button type="submit" class="primary-button" data-pb-save>ユーザー層に保存</button>
            <button type="button" class="danger-button" data-pb-delete hidden>ユーザー層から削除</button>
          </div>
        </fieldset></form>
      </section>

      <section data-pane="proposals" hidden>
        <ul data-prop-list class="catalog-list"></ul>
        <div data-prop-detail hidden>
          <h4 data-prop-title></h4>
          <pre data-prop-raw></pre>
          <div class="management-actions desktop-action-row">
            <button type="button" class="primary-button" data-prop-adopt>採用してプレイブックへ登録</button>
            <button type="button" class="danger-button" data-prop-discard>却下して削除</button>
          </div>
        </div>
      </section>

      <section data-pane="roles" hidden>
        <div class="management-actions desktop-action-row">
          <button type="button" class="secondary-button" data-role-new>新規ロール</button>
        </div>
        <ul data-role-list class="catalog-list"></ul>
        <form data-role-form><fieldset>
          <legend data-role-legend>ロール編集</legend>
          <div class="management-actions desktop-action-row">
            <button type="button" class="soft-button" data-role-copy hidden>ユーザー層に複製して編集</button>
          </div>
          <label>ID（半角英数字・ハイフン・アンダースコア）<input name="id" pattern="[A-Za-z0-9_-]+" maxlength="80" required></label>
          <label>タイトル<input name="title" maxlength="160" required></label>
          <label>概要<input name="summary" maxlength="500"></label>
          <label>作業領域
            <select name="workspace_kind">
              <option value="">指定なし</option>
              <option value="project">プロジェクト探索</option>
              <option value="persona">アトリエ作業領域</option>
              <option value="persona_project_read">アトリエ＋プロジェクト読取</option>
            </select>
          </label>
          <label>権限ティア
            <select name="permission_tier">
              <option value="">指定なし</option>
              <option value="read">読み取り</option>
              <option value="write">読み書き</option>
              <option value="full">フル</option>
            </select>
          </label>
          <label><input type="checkbox" name="allow_web_tools"> Web検索・取得ツールを許可</label>
          <label>タスク種別<input name="task_kind" maxlength="80" placeholder="例: deep_research, atelier"></label>
          <label>モデル層ヒント
            <select name="model_hint">
              <option value="">指定なし</option>
              <option value="fast">fast</option>
              <option value="balanced">balanced</option>
              <option value="deep">deep</option>
            </select>
          </label>
          <label>期待する成果物形式<textarea name="expected_output" rows="2" maxlength="4000"></textarea></label>
          <label>優先度（0〜999）<input name="priority" type="number" min="0" max="999" value="50" required></label>
          <label>本文（進め方ガイド）<textarea name="body" rows="7" maxlength="20000" required></textarea></label>
          <div class="management-actions desktop-action-row">
            <button type="submit" class="primary-button" data-role-save>ユーザー層に保存</button>
            <button type="button" class="danger-button" data-role-delete hidden>ユーザー層から削除</button>
          </div>
        </fieldset></form>
      </section>`;

    this.find = s => root.querySelector(s);
    for (const btn of root.querySelectorAll('[data-catalog-tabs] button')) {
      btn.onclick = () => this.switchTab(btn.dataset.tab);
    }
    this.find('[data-reload]').onclick = () => void this.load();
    this.find('[data-pb-new]').onclick = () => this.resetPlaybookForm();
    this.find('[data-pb-copy]').onclick = () => this.copyOperatorPlaybook();
    this.find('[data-pb-delete]').onclick = () => void this.deletePlaybook();
    this.find('[data-pb-form]').onsubmit = event => { event.preventDefault(); void this.savePlaybook(); };

    this.find('[data-prop-adopt]').onclick = () => void this.proposalAction('adopt');
    this.find('[data-prop-discard]').onclick = () => void this.proposalAction('discard');

    this.find('[data-role-new]').onclick = () => this.resetRoleForm();
    this.find('[data-role-copy]').onclick = () => this.copyOperatorRole();
    this.find('[data-role-delete]').onclick = () => void this.deleteRole();
    this.find('[data-role-form]').onsubmit = event => { event.preventDefault(); void this.saveRole(); };
  }

  open() {
    this.active = true;
    this.switchTab(this.tab);
    void this.load();
  }

  close() { this.active = false; }

  switchTab(tab) {
    this.tab = tab;
    for (const btn of this.root.querySelectorAll('[data-catalog-tabs] button')) {
      btn.setAttribute('aria-pressed', String(btn.dataset.tab === tab));
    }
    for (const pane of this.root.querySelectorAll('[data-pane]')) {
      pane.hidden = pane.dataset.pane !== tab;
    }
  }

  setStatus(text) {
    this.find('[role=status]').textContent = text;
  }

  async load() {
    if (!this.active || this.busy) return;
    this.busy = true;
    this.setStatus('一覧を読み込み中…');
    try {
      const [pbData, roleData] = await Promise.all([
        this.api.get(`${BASE}/playbooks`),
        this.api.get(`${BASE}/roles`),
      ]);
      if (!this.active) return;
      this.playbooks = pbData.playbooks || [];
      this.proposals = pbData.proposals || [];
      this.roles = roleData.roles || [];
      this.renderPlaybooks();
      this.renderProposals();
      this.renderRoles();
      this.setStatus('');
    } catch (error) {
      if (this.active) this.setStatus(error.apiMessage || '一覧を取得できませんでした。');
    } finally {
      this.busy = false;
    }
  }

  renderPlaybooks() {
    const list = this.find('[data-pb-list]');
    list.replaceChildren();
    if (!this.playbooks.length) { list.textContent = 'プレイブックはありません。'; return; }
    for (const item of this.playbooks) {
      const li = document.createElement('li');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'secondary-button';
      const badge = item.layer === 'user' ? '[ユーザー]' : '[運営]';
      btn.textContent = `${badge} ${item.title} (${item.id})`;
      btn.onclick = () => void this.selectPlaybook(item);
      li.append(btn);
      list.append(li);
    }
  }

  resetPlaybookForm() {
    const f = this.find('[data-pb-form]');
    f.reset();
    f.elements.priority.value = '50';
    f.elements.id.readOnly = false;
    this.pbState = {layer: 'user', id: ''};
    this.find('[data-pb-legend]').textContent = '新規プレイブック（ユーザー層）';
    this.find('[data-pb-copy]').hidden = true;
    this.find('[data-pb-delete]').hidden = true;
    this.find('[data-pb-save]').hidden = false;
  }

  async selectPlaybook(item) {
    this.setStatus('プレイブックを読み込み中…');
    try {
      const data = await this.api.get(`${BASE}/playbooks/${item.layer}/${encodeURIComponent(item.id)}`);
      if (!this.active) return;
      const f = this.find('[data-pb-form]');
      this.pbState = {layer: item.layer, id: data.id};
      f.elements.id.value = data.id || item.id;
      f.elements.id.readOnly = item.layer === 'user';
      f.elements.title.value = data.title || '';
      f.elements.summary.value = data.summary || '';
      f.elements.apply_kind.value = data.apply_kind || 'general';
      f.elements.keywords.value = (data.keywords || []).join('\n');
      f.elements.priority.value = String(data.priority ?? 50);
      f.elements.body.value = data.body || '';
      const isUser = item.layer === 'user';
      this.find('[data-pb-legend]').textContent = isUser ? `ユーザー層を編集: ${data.id}` : `運営層を閲覧（編集不可）: ${data.id}`;
      this.find('[data-pb-copy]').hidden = isUser;
      this.find('[data-pb-save]').hidden = !isUser;
      this.find('[data-pb-delete]').hidden = !isUser;
      this.setStatus('');
    } catch (error) {
      if (this.active) this.setStatus(error.apiMessage || 'プレイブックを読み込めませんでした。');
    }
  }

  copyOperatorPlaybook() {
    this.pbState = {layer: 'user', id: this.find('[data-pb-form]').elements.id.value};
    this.find('[data-pb-form]').elements.id.readOnly = false;
    this.find('[data-pb-legend]').textContent = `ユーザー層へ複製して編集: ${this.pbState.id}`;
    this.find('[data-pb-copy]').hidden = true;
    this.find('[data-pb-save]').hidden = false;
    this.setStatus('内容を編集して「ユーザー層に保存」を押すと上書き有効になります。');
  }

  async savePlaybook() {
    const f = this.find('[data-pb-form]'), el = f.elements;
    const id = el.id.value.trim();
    if (!id || this.busy) return;
    this.busy = true;
    this.setStatus('プレイブックを保存中…');
    try {
      const res = await this.api.get(`${BASE}/playbooks/${encodeURIComponent(id)}`, {
        method: 'PUT',
        body: JSON.stringify({
          title: el.title.value.trim(),
          summary: el.summary.value.trim(),
          apply_kind: el.apply_kind.value,
          keywords: splitLines(el.keywords.value),
          priority: Number(el.priority.value || 50),
          body: el.body.value,
        }),
      });
      if (!this.active) return;
      this.playbooks = res.playbooks || [];
      this.proposals = res.proposals || [];
      this.renderPlaybooks();
      this.pbState = {layer: 'user', id};
      el.id.readOnly = true;
      this.find('[data-pb-delete]').hidden = false;
      this.setStatus(`プレイブック「${id}」を保存しました。`);
    } catch (error) {
      if (this.active) this.setStatus(error.apiMessage || 'プレイブックを保存できませんでした。');
    } finally {
      this.busy = false;
    }
  }

  async deletePlaybook() {
    const id = this.pbState?.id;
    if (!id || this.busy || !confirm(`ユーザー層のプレイブック「${id}」を削除しますか？`)) return;
    this.busy = true;
    this.setStatus('削除中…');
    try {
      const res = await this.api.get(`${BASE}/playbooks/${encodeURIComponent(id)}`, {method: 'DELETE'});
      if (!this.active) return;
      this.playbooks = res.playbooks || [];
      this.renderPlaybooks();
      this.resetPlaybookForm();
      this.setStatus(`プレイブック「${id}」を削除しました。`);
    } catch (error) {
      if (this.active) this.setStatus(error.apiMessage || '削除できませんでした。');
    } finally {
      this.busy = false;
    }
  }

  renderProposals() {
    const list = this.find('[data-prop-list]');
    list.replaceChildren();
    this.find('[data-prop-detail]').hidden = true;
    if (!this.proposals.length) { list.textContent = '保留中の改善提案はありません。'; return; }
    for (const item of this.proposals) {
      const li = document.createElement('li');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'secondary-button';
      btn.textContent = `${item.title || item.id} (${item.id})`;
      btn.onclick = () => void this.selectProposal(item);
      li.append(btn);
      list.append(li);
    }
  }

  async selectProposal(item) {
    this.setStatus('改善提案を読み込み中…');
    try {
      const data = await this.api.get(`${BASE}/playbook-proposals/${encodeURIComponent(item.id)}`);
      if (!this.active) return;
      this.selectedProposalId = item.id;
      this.find('[data-prop-title]').textContent = item.title || item.id;
      this.find('[data-prop-raw]').textContent = data.raw || '';
      this.find('[data-prop-detail]').hidden = false;
      this.setStatus('');
    } catch (error) {
      if (this.active) this.setStatus(error.apiMessage || '改善提案を読み込めませんでした。');
    }
  }

  async proposalAction(kind) {
    const id = this.selectedProposalId;
    if (!id || this.busy) return;
    const msg = kind === 'adopt' ? `改善提案「${id}」を採用しますか？` : `改善提案「${id}」を却下して削除しますか？`;
    if (!confirm(msg)) return;
    this.busy = true;
    this.setStatus('処理中…');
    try {
      const res = await this.api.get(`${BASE}/playbook-proposals/${encodeURIComponent(id)}/${kind}`, {method: 'POST'});
      if (!this.active) return;
      this.playbooks = res.playbooks || [];
      this.proposals = res.proposals || [];
      this.selectedProposalId = null;
      this.renderPlaybooks();
      this.renderProposals();
      this.setStatus(kind === 'adopt' ? '改善提案を採用しました。' : '改善提案を却下しました。');
    } catch (error) {
      if (this.active) this.setStatus(error.apiMessage || '操作に失敗しました。');
    } finally {
      this.busy = false;
    }
  }

  renderRoles() {
    const list = this.find('[data-role-list]');
    list.replaceChildren();
    if (!this.roles.length) { list.textContent = 'ロールはありません。'; return; }
    for (const item of this.roles) {
      const li = document.createElement('li');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'secondary-button';
      const badge = item.layer === 'user' ? '[ユーザー]' : '[運営]';
      btn.textContent = `${badge} ${item.title} (${item.id})`;
      btn.onclick = () => void this.selectRole(item);
      li.append(btn);
      list.append(li);
    }
  }

  resetRoleForm() {
    const f = this.find('[data-role-form]');
    f.reset();
    f.elements.priority.value = '50';
    f.elements.id.readOnly = false;
    this.roleState = {layer: 'user', id: ''};
    this.find('[data-role-legend]').textContent = '新規ロール（ユーザー層）';
    this.find('[data-role-copy]').hidden = true;
    this.find('[data-role-delete]').hidden = true;
    this.find('[data-role-save]').hidden = false;
  }

  async selectRole(item) {
    this.setStatus('ロールを読み込み中…');
    try {
      const data = await this.api.get(`${BASE}/roles/${item.layer}/${encodeURIComponent(item.id)}`);
      if (!this.active) return;
      const f = this.find('[data-role-form]'), el = f.elements;
      this.roleState = {layer: item.layer, id: data.id};
      el.id.value = data.id || item.id;
      el.id.readOnly = item.layer === 'user';
      el.title.value = data.title || '';
      el.summary.value = data.summary || '';
      el.workspace_kind.value = data.workspace_kind || '';
      el.permission_tier.value = data.permission_tier || '';
      el.allow_web_tools.checked = Boolean(data.allow_web_tools);
      el.task_kind.value = data.task_kind || '';
      el.model_hint.value = data.model_hint || '';
      el.expected_output.value = data.expected_output || '';
      el.priority.value = String(data.priority ?? 50);
      el.body.value = data.body || '';
      const isUser = item.layer === 'user';
      this.find('[data-role-legend]').textContent = isUser ? `ユーザー層ロールを編集: ${data.id}` : `運営層ロールを閲覧（編集不可）: ${data.id}`;
      this.find('[data-role-copy]').hidden = isUser;
      this.find('[data-role-save]').hidden = !isUser;
      this.find('[data-role-delete]').hidden = !isUser;
      this.setStatus('');
    } catch (error) {
      if (this.active) this.setStatus(error.apiMessage || 'ロールを読み込めませんでした。');
    }
  }

  copyOperatorRole() {
    this.roleState = {layer: 'user', id: this.find('[data-role-form]').elements.id.value};
    this.find('[data-role-form]').elements.id.readOnly = false;
    this.find('[data-role-legend]').textContent = `ユーザー層へ複製して編集: ${this.roleState.id}`;
    this.find('[data-role-copy]').hidden = true;
    this.find('[data-role-save]').hidden = false;
    this.setStatus('内容を編集して「ユーザー層に保存」を押すと上書き有効になります。');
  }

  async saveRole() {
    const f = this.find('[data-role-form]'), el = f.elements;
    const id = el.id.value.trim();
    if (!id || this.busy) return;
    this.busy = true;
    this.setStatus('ロールを保存中…');
    try {
      const res = await this.api.get(`${BASE}/roles/${encodeURIComponent(id)}`, {
        method: 'PUT',
        body: JSON.stringify({
          title: el.title.value.trim(),
          summary: el.summary.value.trim(),
          workspace_kind: el.workspace_kind.value,
          permission_tier: el.permission_tier.value,
          allow_web_tools: el.allow_web_tools.checked,
          task_kind: el.task_kind.value.trim(),
          model_hint: el.model_hint.value,
          expected_output: el.expected_output.value,
          priority: Number(el.priority.value || 50),
          body: el.body.value,
        }),
      });
      if (!this.active) return;
      this.roles = res.roles || [];
      this.renderRoles();
      this.roleState = {layer: 'user', id};
      el.id.readOnly = true;
      this.find('[data-role-delete]').hidden = false;
      this.setStatus(`ロール「${id}」を保存しました。`);
    } catch (error) {
      if (this.active) this.setStatus(error.apiMessage || 'ロールを保存できませんでした。');
    } finally {
      this.busy = false;
    }
  }

  async deleteRole() {
    const id = this.roleState?.id;
    if (!id || this.busy || !confirm(`ユーザー層のロール「${id}」を削除しますか？`)) return;
    this.busy = true;
    this.setStatus('削除中…');
    try {
      const res = await this.api.get(`${BASE}/roles/${encodeURIComponent(id)}`, {method: 'DELETE'});
      if (!this.active) return;
      this.roles = res.roles || [];
      this.renderRoles();
      this.resetRoleForm();
      this.setStatus(`ロール「${id}」を削除しました。`);
    } catch (error) {
      if (this.active) this.setStatus(error.apiMessage || '削除できませんでした。');
    } finally {
      this.busy = false;
    }
  }
}
