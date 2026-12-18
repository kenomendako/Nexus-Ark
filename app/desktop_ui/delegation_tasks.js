import {DelegationSettings} from './delegation_settings.js';

const tierLabels = {read:'読み取り', write:'読み書き', full:'フル'};
const wsLabels = {project:'プロジェクト探索', persona:'アトリエ作業領域', persona_project_read:'アトリエ＋プロジェクト読取'};

export class DelegationTasks {
  constructor({api, root, room, name, epoch, onOpenCatalog = () => {}}) {
    Object.assign(this,{api,root,room,name,epoch,onOpenCatalog});
    root.innerHTML = `
      <h3>委任タスク</h3>
      <p data-room></p>
      <div class="management-actions desktop-action-row">
        <button type="button" class="secondary-button" data-settings-toggle>委任設定</button>
        <button type="button" class="soft-button" data-catalog-open>プレイブック・ロール管理</button>
      </div>
      <section data-settings hidden></section>
      <section data-task-view>
      <div class="management-actions desktop-action-row">
        <button type="button" class="secondary-button" data-refresh>一覧と詳細を更新</button>
        <button type="button" class="soft-button" data-clear-finished>終了済みを整理</button>
      </div>
      <p role="status"></p>
      <ul data-tasks></ul>
      <section data-detail hidden>
        <h4 data-title></h4>
        <p data-meta></p>
        <p data-progress></p>
        <p data-cost hidden></p>
        <div class="management-actions desktop-action-row" data-task-actions>
          <button type="button" class="danger-button" data-cancel hidden>タスクを中止</button>
          <button type="button" class="soft-button" data-resume hidden>最初から再実行</button>
          <button type="button" class="danger-button" data-delete-task hidden>履歴から削除</button>
        </div>
        <form data-steer-form hidden>
          <label>実行中タスクへの途中指示<input type="text" name="instruction" maxlength="2000" placeholder="方向転換や補足指示を送る…" required></label>
          <button type="submit" class="secondary-button">途中指示を送信</button>
        </form>
        <details open><summary>実行ログ</summary><pre data-log></pre></details>
        <section data-result-section hidden><h5>結果</h5><pre data-result></pre><pre data-report hidden></pre></section>
        <p data-destination hidden></p>
        <button type="button" class="soft-button" data-import hidden>研究ノートへ取り込む</button>
      </section></section>`;
    this.find = selector => root.querySelector(selector);
    this.settings = new DelegationSettings({api, root:this.find('[data-settings]'),room,name,epoch});
    this.find('[data-settings-toggle]').onclick = () => this.showSettings(this.find('[data-settings]').hidden);
    this.find('[data-catalog-open]').onclick = () => this.onOpenCatalog();
    this.find('[data-refresh]').onclick = () => void this.load();
    this.find('[data-clear-finished]').onclick = () => void this.clearFinished();
    this.find('[data-cancel]').onclick = () => void this.taskAction('cancel', 'この実行中タスクを中止しますか？');
    this.find('[data-resume]').onclick = () => void this.taskAction('resume', 'このタスクを最初から再実行しますか？');
    this.find('[data-delete-task]').onclick = () => void this.taskAction('delete', 'このタスクを履歴から削除しますか？');
    this.find('[data-steer-form]').onsubmit = event => {
      event.preventDefault();
      const input = event.target.elements.instruction;
      const instruction = input.value.trim();
      if (instruction) void this.sendSteer(instruction, input);
    };
    this.find('[data-import]').onclick = () => {
      if (confirm(this.find('[data-destination]').textContent + ' に調査結果を取り込みますか？')) {
        void this.load(this.selected, true);
      }
    };
  }

  open() {
    this.context = {room:this.room(), epoch:this.epoch()};
    this.busy = false;
    this.selected = null;
    this.find('[data-room]').textContent = this.context.room ? '対象ルーム ' + this.name() : 'ルームを選択してください。';
    this.find('[data-tasks]').replaceChildren();
    this.find('[data-task-view] [role=status]').textContent = '';
    this.find('[data-detail]').hidden = true;
    this.find('[data-refresh]').disabled = !this.context.room;
    this.find('[data-clear-finished]').disabled = !this.context.room;
    this.find('[data-settings-toggle]').disabled = !this.context.room;
    this.showSettings(false);
    void this.load();
  }

  showSettings(open) {
    this.find('[data-settings]').hidden = !open;
    this.find('[data-task-view]').hidden = open;
    this.find('[data-settings-toggle]').textContent = open ? '委任タスクへ戻る' : '委任設定';
    if (open) this.settings.open();
    else this.settings.close();
  }

  close() {
    this.context = null;
    this.settings.close();
  }

  current(context) {
    return context === this.context && this.room() === context.room && this.epoch() === context.epoch;
  }

  renderList(tasks) {
    const list = this.find('[data-tasks]');
    list.replaceChildren(...tasks.map(task => {
      const row = document.createElement('li');
      const button = document.createElement('button');
      const status = document.createElement('span');
      button.type = 'button';
      button.textContent = task.description || task.id;
      button.setAttribute('aria-pressed', String(this.selected === task.id));
      button.onclick = () => void this.load(task.id);
      const timestamp = task.created_at ? new Date(task.created_at) : null;
      const date = timestamp && !Number.isNaN(timestamp.getTime()) ? timestamp.toLocaleString('ja-JP') : task.created_at;
      status.textContent = [task.status_label,date].filter(Boolean).join(' · ');
      row.append(button,status);
      return row;
    }));
  }

  renderDetail(task) {
    this.find('[data-detail]').hidden = false;
    this.find('[data-title]').textContent = (task.description || task.id) + ' · ' + task.status_label;
    const metaParts = [
      task.role ? `ロール: ${task.role}` : '',
      task.workspace_kind ? `作業領域: ${wsLabels[task.workspace_kind] || task.workspace_kind}` : '',
      task.permission_tier ? `権限: ${tierLabels[task.permission_tier] || task.permission_tier}` : '',
    ].filter(Boolean);
    this.find('[data-meta]').textContent = metaParts.join(' · ');
    this.find('[data-meta]').hidden = !metaParts.length;
    this.find('[data-progress]').textContent = task.progress;
    this.find('[data-cancel]').hidden = !task.can_cancel;
    this.find('[data-resume]').hidden = !task.can_resume;
    this.find('[data-delete-task]').hidden = !task.can_delete;
    this.find('[data-steer-form]').hidden = !task.can_steer;
    const cost = this.find('[data-cost]');
    cost.hidden = task.approximate_cost_usd === null;
    cost.textContent = cost.hidden ? '' : '概算費用 $' + task.approximate_cost_usd.toFixed(4);
    this.find('[data-log]').textContent = task.log;
    this.find('[data-result-section]').hidden = !task.result && !task.report;
    this.find('[data-result]').textContent = task.result;
    this.find('[data-report]').textContent = task.report;
    this.find('[data-report]').hidden = !task.report;
    const destination = this.find('[data-destination]');
    destination.hidden = !task.can_import && !task.imported;
    destination.textContent = '取り込み先 ' + this.name() + 'の研究ノート · 対象 ' + task.id;
    const button = this.find('[data-import]');
    button.hidden = !task.can_import && !task.imported;
    button.textContent = task.imported ? '研究ノートへ取り込み済み' : '研究ノートへ取り込む';
    button.disabled = task.imported;
  }

  async sendSteer(instruction, input) {
    const context = this.context, id = this.selected;
    if (!context?.room || !id || this.busy) return;
    this.busy = true;
    const status = this.find('[data-task-view] [role=status]');
    status.textContent = '途中指示を送信中…';
    try {
      const res = await this.api.get(this.api.roomPath(context.room, `desktop-delegation/${encodeURIComponent(id)}/steer`), {
        method: 'POST', body: JSON.stringify({instruction}),
      });
      if (!this.current(context)) return;
      input.value = '';
      status.textContent = `途中指示を受け付けました（保留 ${res.pending ?? 1} 件）。`;
    } catch (error) {
      if (this.current(context)) status.textContent = error.apiMessage || '途中指示を送信できませんでした。';
    } finally {
      if (this.current(context)) this.busy = false;
    }
  }

  async taskAction(action, prompt) {
    const context = this.context, id = this.selected;
    if (!context?.room || !id || this.busy || !confirm(prompt)) return;
    this.busy = true;
    const status = this.find('[data-task-view] [role=status]');
    status.textContent = '処理中…';
    const base = this.api.roomPath(context.room, `desktop-delegation/${encodeURIComponent(id)}`);
    try {
      let nextId = id;
      if (action === 'delete') {
        await this.api.get(base, {method: 'DELETE'});
        nextId = null;
      } else {
        const res = await this.api.get(`${base}/${action}`, {method: 'POST'});
        if (action === 'resume' && res.new_task_id) nextId = res.new_task_id;
      }
      if (!this.current(context)) return;
      this.busy = false;
      await this.load(nextId);
      if (this.current(context)) {
        status.textContent = action === 'delete' ? 'タスクを削除しました。'
          : action === 'cancel' ? 'タスクを中止しました。'
          : 'タスクを再実行しました。';
      }
    } catch (error) {
      if (this.current(context)) status.textContent = error.apiMessage || '操作を実行できませんでした。';
    } finally {
      if (this.current(context)) this.busy = false;
    }
  }

  async clearFinished() {
    const context = this.context;
    if (!context?.room || this.busy || !confirm(`${this.name()}の終了済み委任タスクをすべて削除しますか？`)) return;
    this.busy = true;
    const status = this.find('[data-task-view] [role=status]');
    status.textContent = '終了済みタスクを整理中…';
    try {
      const res = await this.api.get(this.api.roomPath(context.room, 'desktop-delegation/finished'), {method: 'DELETE'});
      if (!this.current(context)) return;
      this.busy = false;
      await this.load(this.selected);
      if (this.current(context)) status.textContent = `${res.deleted_count ?? 0}件の終了済みタスクを削除しました。`;
    } catch (error) {
      if (this.current(context)) status.textContent = error.apiMessage || '終了済みタスクを整理できませんでした。';
    } finally {
      if (this.current(context)) this.busy = false;
    }
  }

  async load(id=this.selected, importing=false) {
    const context = this.context;
    if (!context?.room || !this.current(context) || this.busy) return;
    this.busy = true;
    const status = this.find('[data-task-view] [role=status]');
    const refresh = this.find('[data-refresh]');
    refresh.disabled = true;
    const importButton = this.find('[data-import]');
    importButton.disabled = true;
    status.textContent = importing ? '取り込み中…' : '読み込み中…';
    const path = this.api.roomPath(context.room,'desktop-delegation');
    const taskPath = id ? path + '/' + encodeURIComponent(id) : null;
    try {
      const result = importing ? await this.api.get(taskPath+'/research-notes',{method:'POST'}) : null;
      if (!this.current(context)) return;
      if (result) {
        importButton.textContent = '研究ノートへ取り込み済み';
        status.textContent = result.message;
        return;
      }
      const {tasks} = await this.api.get(path);
      if (!this.current(context)) return;
      this.selected = tasks.some(task => task.id === id) ? id : null;
      this.renderList(tasks);
      if (this.selected) {
        const detail = await this.api.get(taskPath);
        if (!this.current(context)) return;
        this.renderDetail(detail);
      } else {
        this.find('[data-detail]').hidden = true;
      }
      status.textContent = tasks.length ? '' : 'このルームに委任タスクはありません。';
    } catch (error) {
      if (!this.current(context)) return;
      status.textContent = error.apiMessage || (importing ? '取り込みを確認できませんでした。' : '委任タスクを読み込めませんでした。');
      if (importing) importButton.disabled = false;
      else this.find('[data-detail]').hidden = true;
    } finally {
      if (this.current(context)) {
        this.busy = false;
        refresh.disabled = false;
      }
    }
  }
}
