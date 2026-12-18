const options = {
  manual:'手動のみ', daily:'毎日指定時刻', hourly_1:'1時間ごと',
  hourly_3:'3時間ごと', hourly_6:'6時間ごと', hourly_12:'12時間ごと',
};

const intervalLabel = interval => {
  const value = interval || 'manual';
  return value.startsWith('daily_') ? '毎日 ' + value.slice(6) : options[value] || value;
};

export class AutonomyExtras {
  constructor({api, room, epoch, guidelines, projectRead, watchlist, memo}) {
    Object.assign(this,{api,room,epoch,watchlist,memo});
    for (const panel of [guidelines, projectRead, watchlist, memo]) panel.classList.add("autonomy-extra");
    this.textEditor(guidelines,'自律行動の指針','desktop-autonomy/guidelines');
    this.textEditor(memo,'書き置き','user-memo',true);
    this.buildWatchlist();
    this.buildProjectRead(projectRead);
  }

  context() {
    return {room:this.room(),epoch:this.epoch()};
  }

  current(context) {
    return context.room === this.room() && context.epoch === this.epoch();
  }

  call(context, path, method='GET', payload, timeoutMs=15000) {
    return this.api.get(this.api.roomPath(context.room,path),{
      method, body:payload === undefined ? undefined : JSON.stringify(payload),timeoutMs,
    });
  }

  textEditor(root, title, path, isMemo=false) {
    root.innerHTML = `
      <h3></h3><p data-room></p>
      ${isMemo ? '<p>次回の自律行動に一度だけ渡します。</p>' : ''}
      <form><fieldset disabled>
        <label>本文<textarea rows="6" maxlength="20000"></textarea></label>
        <div class="management-actions desktop-action-row"><button type="submit" class="primary-button">保存</button>
        ${isMemo ? '<button type="button" class="danger-button" data-clear>クリア</button>' : ''}</div>
      </fieldset></form>
      <div class="desktop-action-row">
        <button type="button" class="text-button" data-load>読み直す</button>
        ${isMemo ? '<button type="button" class="text-button" data-close>閉じる</button>' : ''}
      </div>
      <p role="status"></p>`;
    const find = selector => root.querySelector(selector);
    find('h3').textContent = title;
    const form = find('form'), fieldset = find('fieldset'), input = find('textarea');
    const status = find('[role=status]');
    let generation = 0, snapshot, busy = false, displayed;
    const load = async () => {
      const context = this.context(), request = ++generation;
      displayed = context;
      snapshot = null;
      busy = false;
      fieldset.disabled = true;
      input.value = '';
      find('[data-room]').textContent = context.room;
      status.textContent = context.room ? '読み込み中…' : 'ルームを選択してください。';
      if (!context.room) return;
      try {
        const data = await this.call(context,path);
        if (!this.current(context) || request !== generation) return;
        snapshot = data;
        input.value = data.body;
        status.textContent = data.body ? '' : '未登録です。';
        fieldset.disabled = false;
      } catch {
        if (this.current(context) && request === generation) status.textContent = '取得できませんでした。';
      }
    };
    const save = async clear => {
      const context = this.context(), request = generation;
      if (!snapshot || busy || !displayed || !this.current(displayed)) return;
      if (clear && !confirm(`${context.room}の書き置きをクリアしますか？`)) return;
      busy = true;
      fieldset.disabled = true;
      status.textContent = '保存中…';
      const body = clear ? '' : input.value;
      try {
        const data = await this.call(context,path,'PUT',isMemo ? {body,base_hash:snapshot.content_hash} : {body});
        if (!this.current(context) || request !== generation) return;
        snapshot = data;
        input.value = data.body;
        status.textContent = clear ? 'クリアしました。' : '保存しました。';
      } catch (error) {
        if (this.current(context) && request === generation) {
          status.textContent = error.status === 409 ? '保存状態が変わりました。入力を保持しています。' : '保存できませんでした。入力を保持しています。';
        }
      } finally {
        if (request === generation) {
          busy = false;
          if (this.current(context)) fieldset.disabled = false;
        }
      }
    };
    form.onsubmit = event => {event.preventDefault(); void save(false);};
    find('[data-load]').onclick = () => {
      if (!busy && (!snapshot || input.value === snapshot.body || confirm('入力中の内容を取り消して読み直しますか？'))) void load();
    };
    if (isMemo) {
      find('[data-clear]').onclick = () => void save(true);
      find('[data-close]').onclick = () => root.close();
      this.loadMemo = load;
    } else {
      this.loadGuidelines = () => {
        if (!displayed || !this.current(displayed)) return load();
      };
    }
  }

  buildProjectRead(root) {
    root.innerHTML = `
      <h3>プロジェクトの読み取り</h3><p data-room></p><p data-root></p><p data-effective></p>
      <p>ペルソナ本人による読み取りの設定です。委任エージェントの作業範囲やアトリエアプリの権限は、それぞれの設定で管理します。</p>
      <form data-read-form><fieldset disabled>
        <p>探索先を設定すると、通常会話中にペルソナが必要に応じて読み取れます。</p>
        <label><input type="checkbox" name="autonomous">自律行動中も読み取りを許可</label>
        <div class="desktop-action-row"><button type="submit" class="primary-button">読み取り許可を保存</button></div>
      </fieldset></form>
      <details data-project-explorer>
        <summary>探索先フォルダーと除外設定を編集</summary>
        <form data-explorer-form><fieldset disabled>
          <label>探索先フォルダー（絶対パス）<input name="root_path" maxlength="2000" placeholder="/path/to/project"></label>
          <label>除外ディレクトリ（改行またはカンマ区切り）<textarea name="exclude_dirs" rows="2"></textarea></label>
          <label>除外ファイル（改行またはカンマ区切り）<textarea name="exclude_files" rows="2"></textarea></label>
          <div class="desktop-action-row"><button type="submit" class="secondary-button">探索先設定を保存</button></div>
        </fieldset></form>
      </details>
      <div class="desktop-action-row"><button type="button" class="secondary-button" data-refresh>設定を読み直す</button></div><p role="status"></p>`;
    const find = selector => root.querySelector(selector);
    const form = find('[data-read-form]'), fieldset = form.querySelector('fieldset'), status = find('[role=status]');
    const explorerForm = find('[data-explorer-form]'), explorerFieldset = explorerForm.querySelector('fieldset');
    const refresh = find('[data-refresh]');
    const path = 'desktop-autonomy/project-read';
    let displayed, snapshot, busy = false;
    const show = data => {
      snapshot = data;
      find('[data-root]').textContent = '探索先 ' + (data.root || '未設定');
      find('[data-effective]').textContent = '保存済み · 会話 ' + (data.conversation && data.root ? '許可' : '未許可')
        + ' / 自律行動 ' + (data.autonomous && data.root ? '許可' : '未許可');
      form.elements.autonomous.checked = data.autonomous;
      explorerForm.elements.root_path.value = data.root || '';
      explorerForm.elements.exclude_dirs.value = (data.exclude_dirs || []).join('\n');
      explorerForm.elements.exclude_files.value = (data.exclude_files || []).join('\n');
    };
    this.loadProjectRead = async () => {
      const context = displayed = this.context();
      snapshot = null;
      busy = false;
      fieldset.disabled = true;
      explorerFieldset.disabled = true;
      refresh.disabled = !context.room;
      form.reset();
      explorerForm.reset();
      find('[data-room]').textContent = '対象ルーム ' + context.room;
      find('[data-root]').textContent = '';
      find('[data-effective]').textContent = '';
      status.textContent = context.room ? '読み込み中…' : 'ルームを選択してください。';
      if (!context.room) return;
      try {
        const data = await this.call(context,path);
        if (displayed !== context || !this.current(context)) return;
        show(data);
        status.textContent = '';
        fieldset.disabled = false;
        explorerFieldset.disabled = false;
      } catch (error) {
        if (displayed === context && this.current(context)) status.textContent = error.apiMessage || '取得できませんでした。';
      }
    };
    refresh.onclick = () => { if (!busy) void this.loadProjectRead(); };
    form.onsubmit = async event => {
      event.preventDefault();
      const context = displayed;
      if (busy || !snapshot || !this.current(context)) return;
      busy = true;
      fieldset.disabled = explorerFieldset.disabled = true;
      const body = {revision:snapshot.revision,autonomous:form.elements.autonomous.checked};
      status.textContent = '保存中…';
      try {
        const data = await this.call(context,path,'PUT',body);
        if (displayed !== context || !this.current(context)) return;
        show(data);
        status.textContent = '保存しました。';
      } catch (error) {
        if (displayed === context && this.current(context)) status.textContent = error.apiMessage || '保存できませんでした。';
      } finally {
        if (displayed === context && this.current(context)) {busy = false; fieldset.disabled = explorerFieldset.disabled = false;}
      }
    };
    explorerForm.onsubmit = async event => {
      event.preventDefault();
      const context = displayed;
      if (busy || !snapshot || !this.current(context)) return;
      busy = true;
      fieldset.disabled = explorerFieldset.disabled = true;
      const splitList = val => String(val || '').split(/[\n,]/).map(v => v.trim()).filter(Boolean);
      const body = {
        revision: snapshot.explorer_revision,
        root_path: explorerForm.elements.root_path.value.trim(),
        exclude_dirs: splitList(explorerForm.elements.exclude_dirs.value),
        exclude_files: splitList(explorerForm.elements.exclude_files.value),
      };
      status.textContent = '探索先設定を保存中…';
      try {
        const data = await this.call(context, 'desktop-autonomy/project-explorer', 'PUT', body);
        if (displayed !== context || !this.current(context)) return;
        show(data);
        status.textContent = '探索先設定を保存しました。';
      } catch (error) {
        if (displayed === context && this.current(context)) status.textContent = error.apiMessage || '探索先設定を保存できませんでした。';
      } finally {
        if (displayed === context && this.current(context)) {busy = false; fieldset.disabled = explorerFieldset.disabled = false;}
      }
    };
  }

  buildWatchlist() {
    const root = this.watchlist;
    root.innerHTML = `
      <h3>ウォッチリスト</h3><p data-room></p>
      <div class="watchlist-tabs" role="group" aria-label="ウォッチリストの表示">
        <button type="button" data-tab="urls">URL一覧</button>
        <button type="button" data-tab="groups">グループ管理</button>
        <button type="button" data-tab="ai">AIで候補を探す</button>
      </div>
      <div class="management-actions desktop-action-row">
        <button type="button" class="secondary-button" data-load>一覧を更新</button>
        <button type="button" class="soft-button" data-check>手動チェック</button>
        <label class="watchlist-notify-toggle"><input type="checkbox" data-notify-toggle> 変更検知時に通知する</label>
      </div>
      <p role="status"></p><section data-pane="urls"><ul data-list></ul>
      <form><fieldset disabled>
        <legend>URLを追加</legend>
        <label>URL<input type="url" name="url" required maxlength="4096"></label>
        <label>名前<input name="name" maxlength="250"></label>
        <label>巡回頻度<select name="interval"></select></label>
        <label data-time hidden>毎日の時刻<input type="time" name="daily_time" value="09:00" required></label>
        <div class="management-actions desktop-action-row"><button type="submit" class="primary-button">登録</button>
        <button type="button" class="text-button" data-cancel hidden>編集を取り消す</button></div>
      </fieldset></form></section>
      <section data-pane="groups" hidden>
        <ul data-groups></ul>
        <form data-group-create><fieldset disabled>
          <legend>グループを作成</legend>
          <label>グループ名<input name="name" required maxlength="250"></label>
          <label>説明<textarea name="description" maxlength="4000"></textarea></label>
          <div data-group-schedule></div>
          <div class="desktop-action-row"><button type="submit" class="primary-button">グループを作成</button></div>
        </fieldset></form>
      </section>
      <section data-pane="ai" hidden>
        <form data-ai-search><fieldset>
          <legend>ジャンルからWeb検索で候補を探す</legend>
          <label>検索ジャンル<input name="genre" maxlength="120" placeholder="例：AI技術ブログ、天文学ニュース" required></label>
          <div class="desktop-action-row"><button type="submit" class="primary-button">候補を検索</button></div>
        </fieldset></form>
        <form data-ai-bulk hidden><fieldset>
          <legend>見つかった候補を選択して追加</legend>
          <ul data-ai-candidates class="watchlist-ai-candidates"></ul>
          <div data-ai-schedule></div>
          <label>追加先グループ<select name="group_id"><option value="">グループなし</option></select></label>
          <div class="desktop-action-row"><button type="submit" class="primary-button">選択したURLを追加</button></div>
        </fieldset></form>
      </section>`;
    const find = selector => root.querySelector(selector);
    const form = find('[data-pane="urls"] form'), fields = form.elements, fieldset = form.querySelector('fieldset');
    const list = find('[data-list]'), status = find('[role=status]'), check = find('[data-check]');
    const notifyToggle = find('[data-notify-toggle]');
    const path = 'desktop-autonomy/watchlist';
    let context, entries, groups, editing, busy = false, notifyRevision = '', aiCandidates = [];
    const groupForm = find('[data-group-create]');
    const aiSearchForm = find('[data-ai-search]');
    const aiBulkForm = find('[data-ai-bulk]');
    const aiCandidatesList = find('[data-ai-candidates]');
    const scheduleFields = container => {
      container.innerHTML = '<label>巡回頻度<select name="interval"></select></label>' +
        '<label>毎日の巡回時刻<input type="time" name="daily_time" value="09:00" required></label>';
      const interval = container.querySelector('select');
      const time = container.querySelector('input');
      for (const [value,label] of Object.entries(options)) interval.add(new Option(label,value));
      interval.onchange = () => { time.closest('label').hidden = time.disabled = interval.value !== 'daily'; };
      return {interval,time};
    };
    const setSchedule = ({interval,time}, value) => {
      interval.value = value.startsWith('daily') ? 'daily' : value;
      time.value = value.startsWith('daily_') ? value.slice(6) : '09:00';
      interval.onchange();
    };
    const schedule = ({interval,time}) => ({interval:interval.value, daily_time:time.disabled?'09:00':time.value});
    const createSchedule = scheduleFields(find('[data-group-schedule]'));
    setSchedule(createSchedule,'manual');
    const aiSchedule = scheduleFields(find('[data-ai-schedule]'));
    setSchedule(aiSchedule,'manual');
    const switchPane = name => {
      for (const button of root.querySelectorAll('[data-tab]')) {
        button.setAttribute('aria-pressed',String(button.dataset.tab === name));
      }
      for (const pane of root.querySelectorAll('[data-pane]')) pane.hidden = pane.dataset.pane !== name;
      check.hidden = name !== 'urls';
    };
    for (const button of root.querySelectorAll('[data-tab]')) button.onclick = () => switchPane(button.dataset.tab);
    switchPane('urls');
    const groupList = find('[data-groups]');
    const renderGroups = () => {
      groupForm.querySelector('fieldset').disabled = busy || !groups;
      groupList.replaceChildren();
      if (!groups) return;
      if (!groups.length) groupList.textContent = '登録済みのグループはありません。';
      for (const group of groups) {
        const row = document.createElement('li');
        const members = entries.filter(entry => entry.group_id === group.id);
        row.className = 'watchlist-group';
        row.innerHTML = '<h4></h4><p data-description></p><p data-details></p><ul></ul>' +
          '<form><fieldset><legend>巡回設定を一括変更</legend><div></div>' +
          '<div class="management-actions desktop-action-row"><button type="submit" class="secondary-button">一括変更</button>' +
          '<button type="button" class="danger-button">グループを削除</button></div></fieldset></form>';
        row.querySelector('h4').textContent = group.name;
        row.querySelector('[data-description]').textContent = group.description;
        row.querySelector('[data-description]').hidden = !group.description;
        row.querySelector('[data-details]').textContent =
          intervalLabel(group.check_interval) + ' · 所属URL ' + members.length + '件';
        for (const entry of members) {
          const item = document.createElement('li');
          item.textContent = entry.name + ' · ' + entry.url;
          row.querySelector('ul').append(item);
        }
        const groupSchedule = scheduleFields(row.querySelector('fieldset > div'));
        setSchedule(groupSchedule,group.check_interval || 'manual');
        row.querySelector('fieldset').disabled = busy;
        const endpoint = '-groups/' + encodeURIComponent(group.id);
        row.querySelector('form').onsubmit = event => {
          event.preventDefault();
          void request(endpoint+'/schedule','PUT',schedule(groupSchedule));
        };
        row.querySelector('[type=button]').onclick = () => {
          if (confirm(context.room + 'の「' + group.name + '」を削除しますか？ 所属URL ' +
              members.length + '件は巡回設定を保ったままグループなしに戻ります。')) {
            void request(endpoint+'?expected_count='+members.length,'DELETE');
          }
        };
        groupList.append(row);
      }
    };
    for (const [value,label] of Object.entries(options)) fields.interval.add(new Option(label,value));
    const time = () => {find('[data-time]').hidden = fields.interval.value !== 'daily';};
    fields.interval.onchange = time;

    const edit = entry => {
      editing = entry?.id;
      fields.url.value = entry?.url || '';
      fields.name.value = entry?.name || '';
      const interval = entry?.check_interval || 'manual';
      fields.interval.value = interval.startsWith('daily') ? 'daily' : interval;
      fields.daily_time.value = interval.startsWith('daily_') ? interval.slice(6) : '09:00';
      fieldset.querySelector('legend').textContent = editing ? '登録を編集' : 'URLを追加';
      fieldset.querySelector('[type=submit]').textContent = editing ? '変更を保存' : '登録';
      find('[data-cancel]').hidden = !editing;
      time();
    };
    const render = () => {
      fieldset.disabled = check.disabled = busy || !entries;
      notifyToggle.disabled = busy || !entries || !notifyRevision;
      aiSearchForm.querySelector('fieldset').disabled = busy || !context?.room;
      aiBulkForm.querySelector('fieldset').disabled = busy || !aiCandidates.length;
      find('[data-load]').disabled = busy || !context?.room;
      const aiGroupSelect = aiBulkForm.elements.group_id;
      const prevGroup = aiGroupSelect.value;
      aiGroupSelect.replaceChildren(new Option('グループなし',''), ...(groups || []).map(g => new Option(g.name, g.id)));
      if (prevGroup && (groups || []).some(g => g.id === prevGroup)) aiGroupSelect.value = prevGroup;
      list.replaceChildren();
      renderGroups();
      if (!entries) return;
      if (!entries.length) {
        const item = document.createElement('li');
        item.textContent = '登録済みのURLはありません。';
        list.append(item);
      }
      for (const entry of entries) {
        const item = document.createElement('li'), text = document.createElement('p');
        const groupName = groups.find(group => group.id === entry.group_id)?.name || 'グループなし';
        text.textContent = [entry.name, groupName, intervalLabel(entry.check_interval),
          entry.enabled === false ? '停止中' : '',
          entry.last_checked ? '最終確認 ' + entry.last_checked.replace('T',' ').slice(0,16) : ''].filter(Boolean).join(' · ');
        const url = document.createElement('p');
        url.textContent = entry.url;
        item.append(text,url);
        const membership = document.createElement('label');
        membership.textContent = '所属グループ';
        const select = document.createElement('select');
        select.add(new Option('グループなし',''));
        for (const group of groups) select.add(new Option(group.name,group.id));
        select.value = groups.some(group => group.id === entry.group_id) ? entry.group_id : '';
        select.disabled = busy;
        select.onchange = () => void request('/'+encodeURIComponent(entry.id)+'/group','PUT',
          {group_id:select.value || null});
        membership.append(select);
        item.append(membership);
        const actions = document.createElement('div');
        actions.className = 'desktop-action-row';
        for (const [label, buttonClass, action] of [
          [entry.enabled === false ? '再開' : '一時停止', 'soft-button', () => void request('/'+encodeURIComponent(entry.id)+'/enabled','PUT',{enabled:entry.enabled === false})],
          ['編集', 'secondary-button', () => {edit(entry);fields.url.focus();}],
          ['削除', 'danger-button', () => {
            if (confirm(`${context.room}の「${entry.name}」を削除しますか？`)) void request('/'+encodeURIComponent(entry.id),'DELETE');
          }],
        ]) {
          const button = document.createElement('button');
          button.type = 'button';
          button.className = buttonClass;
          button.textContent = label;
          button.disabled = busy;
          button.onclick = action;
          actions.append(button);
        }
        item.append(actions);
        list.append(item);
      }
    };
    const request = async (suffix='',method='GET',payload) => {
      const target = context;
      if (!target?.room || busy || !this.current(target)) return;
      const checking = suffix === '-check';
      busy = true;
      status.textContent = checking ? '巡回を実行中…' : method === 'GET' ? '読み込み中…' : '保存中…';
      render();
      try {
        const data = await this.call(target,path+suffix,method,payload,checking ? 300000 : 15000);
        if (target !== context || !this.current(target)) return;
        entries = data.entries;
        groups = data.groups;
        if (typeof data.notify_on_change === 'boolean') notifyToggle.checked = data.notify_on_change;
        if (typeof data.notify_revision === 'string') notifyRevision = data.notify_revision;
        if (suffix === '-groups' && method === 'POST') {
          groupForm.reset();
          setSchedule(createSchedule,'manual');
        }
        if (suffix === '-ai-bulk') {
          aiCandidates = [];
          aiCandidatesList.replaceChildren();
          aiBulkForm.hidden = true;
          status.textContent = `${data.added_count ?? 0}件を追加しました` + (data.skipped_count ? `（重複・対象外 ${data.skipped_count}件スキップ）` : '。');
          return;
        }
        if (!checking && method !== 'GET' && !suffix.startsWith('-groups') && !suffix.endsWith('/group') && !suffix.endsWith('/enabled') && suffix !== '-settings') edit();
        status.textContent = checking ? (data.failed ? '取得失敗あり。' : 'チェック完了。') + data.message
          : method === 'GET' ? '' : Number.isInteger(data.updated_count)
            ? data.updated_count + '件のURLの巡回設定を更新しました。' : '保存しました。';
      } catch (error) {
        if (target === context && this.current(target)) status.textContent = error.apiMessage ||
          (checking ? 'チェック結果を確認できませんでした。' : '操作に失敗しました。');
      } finally {
        if (target === context) {busy = false;render();}
      }
    };
    this.loadWatchlist = () => {
      if (!context || !this.current(context)) {
        context = this.context();
        entries = groups = null;
        groupForm.reset();
        setSchedule(createSchedule,'manual');
        busy = false;
        edit();
        find('[data-room]').textContent = context.room;
        status.textContent = '';
        render();
        return request();
      }
    };
    find('[data-load]').onclick = () => void request();
    check.onclick = () => {
      if (confirm(`${context.room}の有効なURLを巡回します。更新がある場合はペルソナに分析を依頼しますか？`)) void request('-check','POST');
    };
    groupForm.onsubmit = event => {
      event.preventDefault();
      void request('-groups','POST',{...schedule(createSchedule),name:groupForm.elements.name.value,
        description:groupForm.elements.description.value});
    };
    notifyToggle.onchange = () => {
      if (!notifyRevision) return;
      void request('-settings', 'PUT', {notify_on_change: notifyToggle.checked, revision: notifyRevision});
    };
    aiSearchForm.onsubmit = async event => {
      event.preventDefault();
      const target = context;
      const genre = aiSearchForm.elements.genre.value.trim();
      if (!target?.room || busy || !genre || !this.current(target)) return;
      busy = true;
      status.textContent = `「${genre}」の候補を検索中…`;
      render();
      try {
        const data = await this.call(target, 'desktop-autonomy/watchlist-ai-candidates', 'POST', {genre}, 45000);
        if (target !== context || !this.current(target)) return;
        aiCandidates = data.candidates || [];
        aiCandidatesList.replaceChildren();
        for (const item of aiCandidates) {
          const li = document.createElement('li');
          const label = document.createElement('label');
          const cb = document.createElement('input');
          cb.type = 'checkbox';
          cb.value = item.url;
          cb.checked = !item.already_registered;
          cb.disabled = Boolean(item.already_registered);
          const span = document.createElement('span');
          span.textContent = item.already_registered
            ? `${item.title} (${item.url}) [登録済み]`
            : `${item.title} (${item.url})`;
          label.append(cb, span);
          li.append(label);
          aiCandidatesList.append(li);
        }
        aiBulkForm.hidden = !aiCandidates.length;
        status.textContent = aiCandidates.length ? `${aiCandidates.length}件の候補が見つかりました。` : '候補が見つかりませんでした。';
      } catch (error) {
        if (target === context && this.current(target)) status.textContent = error.apiMessage || '候補検索に失敗しました。';
      } finally {
        if (target === context) { busy = false; render(); }
      }
    };
    aiBulkForm.onsubmit = event => {
      event.preventDefault();
      const selectedUrls = new Set([...aiCandidatesList.querySelectorAll('input:checked')].map(cb => cb.value));
      const items = aiCandidates.filter(item => selectedUrls.has(item.url)).map(({url, title}) => ({url, name: title}));
      if (!items.length) { status.textContent = '追加する候補を1件以上選択してください。'; return; }
      void request('-ai-bulk', 'POST', {
        items,
        group_id: aiBulkForm.elements.group_id.value || null,
        ...schedule(aiSchedule),
      });
    };
    find('[data-cancel]').onclick = () => edit();
    form.onsubmit = event => {
      event.preventDefault();
      const body = Object.fromEntries(['url','name','interval','daily_time'].map(key=>[key,fields[key].value]));
      if (body.interval !== 'daily') body.daily_time = '09:00';
      void request(editing ? '/'+encodeURIComponent(editing) : '',editing ? 'PUT' : 'POST',body);
    };
    render();
  }

  openMemo() {
    if (!this.room()) return;
    if (!this.memo.open) this.memo.showModal();
    void this.loadMemo();
  }

  closeMemo() {
    if (this.memo.open) this.memo.close();
  }
}
