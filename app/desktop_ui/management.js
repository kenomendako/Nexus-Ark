import {DesktopChess} from './desktop_chess.js';
import {AtelierView} from './atelier_view.js';
import {DelegationCatalogView} from './delegation_catalog.js';
import {DelegationTasks} from './delegation_tasks.js';
import {ResearchTopics} from './research_topics.js';
import {SkillsView} from './skills.js';
import {KnowledgeFiles} from './knowledge_files.js';
import {AutonomyExtras} from './autonomy_extras.js';
import {DesktopTravelView} from './desktop_travel.js';
import {DesktopLiteSetup} from './desktop_lite_setup.js';
import {AlarmView} from './alarms.js';
import {DesktopTwitter} from './desktop_twitter.js';
import {DesktopBots} from './desktop_bots.js';
import {DesktopExternalTools} from './desktop_external_tools.js';
import {DesktopEventTester} from './desktop_event_tester.js';

const autonomyFields = {
  inactivity_minutes: '無操作時間（分）',
  schedule_cooldown_minutes: '自律行動のクールダウン（分）',
  quiet_hours_start: '休止時間帯の開始',
  quiet_hours_end: '休止時間帯の終了',
};

function element(tag, value = '', className = '') {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (value !== null && value !== undefined) item.textContent = String(value);
  return item;
}

function sameContext(left, right) {
  return Boolean(left && right && left.room === right.room && left.epoch === right.epoch);
}

function belongsToRoom(value, room) {
  return Boolean(value && typeof value === 'object' && value.room_id === room);
}

function activePayloadBelongsToRoom(value, room) {
  return belongsToRoom(value, room) && Array.isArray(value.requests) && value.requests.every(
    request => request && typeof request === 'object' && request.room_id === room,
  );
}

function displayTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat('ja-JP', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date);
}

function addPair(container, label, value) {
  const term = element('dt', label);
  const description = element('dd', value === null || value === undefined || value === '' ? '—' : value);
  container.append(term, description);
}

export class ManagementView {
  constructor({
    api,
    room,
    epoch = () => 0,
    root,
    onRecord = () => {},
    onLocation = () => {},
    onOwnerToken = () => {},
    onAvatarSettings = () => {},
    onPersonaSettings = () => {},
    onWorldBuilder = () => {},
    onItemManagement = () => {},
    onCategory = () => {},
    rooms = () => [],
  } = {}) {
    if (!api || !root) throw new TypeError('ManagementView requires api and root');
    this.onOwnerToken = onOwnerToken;
    this.api = api;
    this.room = room;
    this.epoch = epoch;
    this.root = root;
    this.onRecord = onRecord;
    this.onLocation = onLocation;
    this.onAvatarSettings = onAvatarSettings;
    this.onPersonaSettings = onPersonaSettings;
    this.onWorldBuilder = onWorldBuilder;
    this.onItemManagement = onItemManagement;
    this.onCategory = onCategory;
    this.rooms = rooms;
    this.active = false;
    this.flight = null;
    this.mutationFlight = null;
    this.viewToken = 0;
    this.renderShell();
  }

  context() {
    const room = typeof this.room === 'function' ? this.room() : this.room;
    return room ? {room: String(room), epoch: this.epoch()} : null;
  }

  current(operation) {
    return Boolean(
      this.active &&
      operation &&
      operation.token === this.viewToken &&
      sameContext(operation.context, this.context()),
    );
  }

  renderShell() {
    this.root.replaceChildren();
    this.root.classList.add('management-view');

    this.root.classList.add('settings-shell');
    this.categories = element('nav', '', 'settings-categories');
    this.categories.setAttribute('aria-label', '管理メニュー');
    this.detail = element('div', '', 'settings-detail management-detail');
    const back = element('button', '管理メニューへ戻る', 'text-button management-back');
    back.type = 'button';
    back.addEventListener('click', () => this.selectCategory(null));
    this.detail.append(back);
    this.root.append(this.categories, this.detail);
    this.roomPanel = element('div', '', 'management-category-content');
    this.autonomyPanel = element('div', '', 'management-category-content');
    this.relatedPanel = element('div', '', 'management-category-content');

    this.statusLine = element('p', '接続状態を確認します。', 'management-status');
    this.statusLine.setAttribute('role', 'status');
    this.roomPanel.append(this.statusLine);

    const toolbar = element('div', '', 'management-toolbar');
    this.refreshButton = element('button', '状態を更新', 'secondary-button');
    this.refreshButton.type = 'button';
    this.refreshButton.dataset.managementAction = 'refresh';
    this.refreshButton.addEventListener('click', () => this.load());
    toolbar.append(this.refreshButton);
    this.roomPanel.append(toolbar);

    const shortcuts = element('section', '', 'management-card management-shortcuts');
    shortcuts.append(element('h3', '関連画面'));
    const shortcutActions = element('div', '', 'management-actions');
    const locationButton = this.locationButton = element('button', '一時的な現在地', 'secondary-button');
    locationButton.type = 'button';
    locationButton.addEventListener('click', () => this.onLocation());
    const recordsButton = this.recordsButton = element('button', 'Twitter草稿', 'secondary-button');
    recordsButton.type = 'button';
    recordsButton.addEventListener('click', () => this.onRecord('drafts'));
    const avatarSettingsButton = element('button', 'アバター・表情管理', 'secondary-button');
    avatarSettingsButton.type = 'button';
    avatarSettingsButton.addEventListener('click', () => this.onAvatarSettings());
    shortcutActions.append(locationButton, recordsButton, avatarSettingsButton);
    shortcuts.append(shortcutActions);
    this.relatedPanel.append(shortcuts);

    const statusCard = element('section', '', 'management-card');
    statusCard.append(element('h3', 'ルーム状態'));
    this.statusValues = element('dl', '', 'management-values');
    statusCard.append(this.statusValues);
    this.roomPanel.append(statusCard);

    const autonomyCard = element('section', '', 'management-card');
    autonomyCard.append(element('h3', '自律行動'));
    this.autonomyValues = element('dl', '', 'management-values');
    const presetBar = element('div', '', 'management-actions desktop-action-row');
    this.autonomyPresetNormal = element('button', '通常モード（有効）', 'secondary-button');
    this.autonomyPresetNormal.type = 'button';
    this.autonomyPresetNormal.addEventListener('click', () => this.applyAutonomyPreset('normal'));
    this.autonomyPresetQuiet = element('button', '静かモード（停止）', 'soft-button');
    this.autonomyPresetQuiet.type = 'button';
    this.autonomyPresetQuiet.addEventListener('click', () => this.applyAutonomyPreset('quiet'));
    presetBar.append(this.autonomyPresetNormal, this.autonomyPresetQuiet);
    this.autonomyForm = element('form');
    this.autonomyEditor = element('fieldset');
    this.autonomyInputs = {};
    for (const [field, label] of Object.entries(autonomyFields)) {
      const row = element('label', '', 'settings-field');
      const input = element('input');
      input.required = true;
      if (field.startsWith('quiet_hours_')) input.type = 'time';
      else Object.assign(input, {type:'number', min:1, max:10080, step:1});
      input.name = field;
      row.append(element('span', label), input);
      this.autonomyInputs[field] = input;
      this.autonomyEditor.append(row);
    }
    const scheduleToolRow = element('label', '', 'settings-field');
    this.allowScheduleToolInput = element('input');
    this.allowScheduleToolInput.type = 'checkbox';
    this.allowScheduleToolInput.name = 'allow_schedule_tool';
    scheduleToolRow.append(this.allowScheduleToolInput, element('span', 'AIによる次回行動の自己予約（schedule_next_action）を許可'));
    this.autonomyEditor.append(scheduleToolRow);
    const save = element('button', '自律行動の時間を保存', 'primary-button');
    save.type = 'submit';
    this.autonomyNotice = element('p');
    this.autonomyNotice.setAttribute('role', 'status');
    this.autonomyEditor.append(element('p', '日付をまたぐときは、開始を終了より遅い時刻にします。', 'management-note'), save);
    this.autonomyForm.append(this.autonomyEditor, this.autonomyNotice);
    this.autonomyForm.addEventListener('submit', event => {
      event.preventDefault();
      this.saveAutonomy();
    });
    this.autonomyRefresh = element('button', '状態を更新', 'text-button');
    this.autonomyRefresh.type = 'button';
    this.autonomyRefresh.addEventListener('click', () => this.load());
    autonomyCard.append(this.autonomyValues, presetBar, this.autonomyRefresh, this.autonomyForm);
    const guidelines = element('section', '', 'management-card');
    const projectRead = element('section', '', 'management-card');
    this.autonomyPanel.append(autonomyCard, guidelines, projectRead);
    const watchlist = element('section', '', 'management-card');
    this.extras = new AutonomyExtras({
      api:this.api, room:this.room, epoch:this.epoch, guidelines, projectRead, watchlist,
      memo:document.getElementById('autonomy-memo'),
    });

    const activeCard = element('section', '', 'management-card');
    activeCard.append(element('h3', '進行中の応答'));
    this.activeList = element('div', '', 'management-active-list');
    this.activeList.setAttribute('role', 'status');
    activeCard.append(this.activeList);
    this.roomPanel.append(activeCard);

    this.alarmHost = element('section', '', 'management-card management-alarm-host');
    this.alarmHost.hidden = true;
    const knowledge = element('section', '', 'management-card desktop-knowledge');
    this.knowledge = new KnowledgeFiles({
      api:this.api, root:knowledge, room:this.room, epoch:this.epoch,
      name:()=>this.rooms().find(item=>item.room_id===this.room())?.display_name || this.room(),
    });
    const skills = element('section', '', 'management-card desktop-skills');
    this.skills = new SkillsView({
      api:this.api, root:skills, room:this.room, epoch:this.epoch,
      name:()=>this.rooms().find(item=>item.room_id===this.room())?.display_name || this.room(),
    });
    const openSkills = element('button', '手順記憶（Skills）を開く', 'text-button');
    openSkills.type = 'button';
    openSkills.onclick = () => this.showCategory('skills');
    knowledge.prepend(openSkills);
    const research = element('section', '', 'management-card desktop-research');
    this.research = new ResearchTopics({
      api:this.api, root:research, room:this.room, epoch:this.epoch,
      name:()=>this.rooms().find(item=>item.room_id===this.room())?.display_name || this.room(),
    });
    const delegation = element('section', '', 'management-card desktop-delegation');
    this.delegation = new DelegationTasks({
      api:this.api, root:delegation, room:this.room, epoch:this.epoch,
      name:()=>this.rooms().find(item=>item.room_id===this.room())?.display_name || this.room(),
      onOpenCatalog:()=>this.selectCategory('delegation-catalog'),
    });
    const delegationCatalog = element('section', '', 'management-card desktop-delegation-catalog');
    this.delegationCatalog = new DelegationCatalogView({
      api:this.api, root:delegationCatalog, epoch:this.epoch,
    });
    const atelier = element('section', '', 'management-card desktop-atelier');
    this.atelier = new AtelierView({
      api:this.api, root:atelier, room:this.room, epoch:this.epoch,
      name:()=>this.rooms().find(item=>item.room_id===this.room())?.display_name || this.room(),
    });
    const twitter = element('section', '', 'external-sns desktop-twitter');
    const externalBots = element('section', '', 'external-sns desktop-bots');
    this.twitter = new DesktopTwitter(this.api, twitter);
    this.externalBots = new DesktopBots(this.api, externalBots);
    const externalTools = element('section', '', 'external-sns');
    const externalEvents = element('section', '', 'external-sns');
    this.externalTools = new DesktopExternalTools(this.api, externalTools);
    this.externalEvents = new DesktopEventTester(this.api, externalEvents);
    const liteSetup = element('section', '', 'external-sns');
    const externalTravel = element('section', '', 'external-sns');
    this.liteSetup = new DesktopLiteSetup(this.api, liteSetup, () => {
      this.selectCategory('external-travel');
      const heading = this.travel.panel.querySelector('h3');
      heading.tabIndex = -1;
      heading.focus({preventScroll:true});
      heading.scrollIntoView({block:'start'});
    }, this.onOwnerToken);
    this.travel = new DesktopTravelView(this.api, externalTravel);
    const chess = element('section', '', 'external-sns');
    this.chess = new DesktopChess({api:this.api,root:chess});
    this.catalog = element('section', '', 'management-card');
    this.panels = {'api-list':this.catalog, chess, room:this.roomPanel, autonomy:this.autonomyPanel, related:this.relatedPanel, alarms:this.alarmHost, watchlist, knowledge, skills, research, delegation, 'delegation-catalog':delegationCatalog, atelier, twitter, 'external-bots':externalBots, 'external-tools':externalTools, 'external-events':externalEvents, 'lite-setup':liteSetup, 'external-travel':externalTravel};
    this.detail.append(...Object.values(this.panels));
    const groups = [
      ['ルーム・ペルソナ', [
        ['room', 'ルーム状態'],
        ['persona', 'ペルソナ設定', this.onPersonaSettings],
        ['avatar', 'アバター・表情管理', this.onAvatarSettings],
      ]],
      ['世界・暮らし', [
        ['items', 'アイテム・クローゼット', this.onItemManagement],
        ['world', 'ワールド・ビルダー', this.onWorldBuilder],
        ['alarms', 'アラーム'],
        ['timers', 'タイマー・ポモドーロ'],
        ['chess', 'チェス（ペルソナ対戦）'],
      ]],
      ['知識・自律・アトリエ', [
        ['knowledge', '知識ファイル'],
        ['skills', '手順記憶（Skills）'],
        ['autonomy', '自律行動'],
        ['watchlist', 'ウォッチリスト'],
        ['research', 'リサーチ・テーマ'],
        ['delegation', '委任タスク'],
        ['delegation-catalog', 'プレイブック・ロール'],
        ['atelier', 'アトリエ'],
      ]],
      ['外部連携', [
        ['owner-token', 'API・所有者Token管理', this.onOwnerToken],
        ['api-list', '利用可能なAPI一覧'],
        ['twitter', 'Twitter (X)'],
        ['external-bots', 'Discord / LINE Bot'],
        ['external-tools', '拡張ツール / MCP'],
        ['external-events', '外部イベントテスター'],
        ['lite-setup', 'Lite 接続・初回設定'],
        ['external-travel', '外部AI持ち出し・帰宅'],
      ]],
      ['その他', [
        ['related', '関連画面'],
      ]],
    ];
    for (const [heading, items] of groups) {
      this.categories.append(element('div', heading, 'settings-nav-group'));
      for (const [key, label, action] of items) {
        const button = element('button', label);
        button.type = 'button';
        button.dataset.managementCategory = key;
        button.addEventListener('click', action || (() => this.selectCategory(key)));
        this.categories.append(button);
      }
    }
    this.alarm = new AlarmView({
      api: this.api,
      root: this.alarmHost,
      rooms: () => {
        const values = typeof this.rooms === 'function' ? this.rooms() : this.rooms;
        if (Array.isArray(values) && values.length) return values;
        const room = typeof this.room === 'function' ? this.room() : this.room;
        return room ? [{room_id: room, display_name: room}] : [];
      },
      epoch: this.epoch,
      onBack: () => this.showCategory(null),
    });

    this.renderAwaiting();
  }

  selectCategory(key) {
    this.onCategory();
    if (key === 'alarms') this.openAlarms('alarms');
    else if (key === 'timers') this.openAlarms('timers');
    else this.showCategory(key);
  }

  mountDestination(node, category) {
    this.destination = {node, parent:node.parentNode, next:node.nextSibling};
    this.detail.append(node);
    this.root.hidden = false;
    this.showCategory(category);
  }

  restoreDestination() {
    if (!this.destination) return;
    const {node, parent, next} = this.destination;
    parent.insertBefore(node, next);
    this.destination = null;
  }

  showCategory(key) {
    if (key !== 'alarms') this.closeAlarms();
    const category = key || (matchMedia('(max-width:820px)').matches ? null : 'room');
    this.root.classList.toggle('settings-detail-open', Boolean(category));
    for (const [name, panel] of Object.entries(this.panels)) panel.hidden = name !== category;
    for (const button of this.categories.querySelectorAll('button')) {
      const activeKey = (category === 'alarms' && this.alarm?.tab === 'timers') ? 'timers' : category;
      button.toggleAttribute('aria-current', button.dataset.managementCategory === activeKey);
    }
    this.detail.scrollTop = 0;
    this.category = category;
    if (category === 'autonomy') { void this.extras.loadGuidelines(); void this.extras.loadProjectRead(); }
    if (category === 'watchlist') void this.extras.loadWatchlist();
    if (category === 'research') this.research.open();
    else this.research.close();
    if (category === 'delegation') this.delegation.open();
    else this.delegation.close();
    if (category === 'delegation-catalog') this.delegationCatalog.open();
    else this.delegationCatalog.close();
    if (category === "atelier") this.atelier.open();
    else this.atelier.close();
    if (category === 'skills') this.skills.open();
    if (category === 'knowledge') this.knowledge.open();
    else this.knowledge.close();
    this.loadExternalIntegrations(category);
  }

  async showCatalog(room) {
    const filter = element('input');
    filter.type = 'search';
    filter.placeholder = '機能名・パス・権限を検索';
    filter.setAttribute('aria-label', filter.placeholder);
    const status = element('p', '一覧を読み込んでいます…', 'management-note');
    status.setAttribute('role', 'status');
    const rows = element('dl');
    rows.className = 'api-catalog';
    this.catalog.append(element('h2', '利用可能なAPI一覧'),
      element('p', 'アトリエアプリの利用条件を表示します。追加承認が不要でも認証は必要です。'), filter, status, rows);
    if (!room) { status.textContent = 'ルームを選択してください。'; return; }
    try {
      const data = await this.api.get(this.api.roomPath(room, 'capabilities'));
      if (!rows.isConnected || data.room_id !== room) return;
      const access = {safe:'追加承認不要', approval:'承認が必要', owner_only:'所有者専用'};
      const entries = data.endpoints.map(item => {
        const label = element('dt', item.summary);
        const details = element('dd', [item.method, item.path, access[item.access], item.scope].filter(Boolean).join(' '));
        const row = element('div');
        row.append(label, details);
        return row;
      });
      rows.append(...entries);
      const update = () => {
        const words = filter.value.trim().toLowerCase().split(/\s+/);
        let count = 0;
        for (const row of entries) {
          row.hidden = !words.every(word => row.textContent.toLowerCase().includes(word));
          if (!row.hidden) count++;
        }
        status.textContent = count + '件 / 全' + entries.length + '件';
      };
      filter.oninput = update;
      update();
    } catch {
      status.textContent = '一覧を取得できません。接続を確認して開き直してください。';
    }
  }

  loadExternalIntegrations(category) {
    const room = this.context()?.room;
    this.catalog.replaceChildren();
    if (category === 'api-list') void this.showCatalog(room);
    if (category === 'twitter') this.twitter.open(room);
    else this.twitter.close();
    if (category === 'external-bots') this.externalBots.open(room);
    else this.externalBots.close();
    if (category === 'external-tools') this.externalTools.open();
    else this.externalTools.close();
    if (category === 'external-events') this.externalEvents.open(room);
    else this.externalEvents.close();
    if (category === 'lite-setup') this.liteSetup.open(room);
    else this.liteSetup.close();
    if (category === 'external-travel') this.travel.open(room);
    else this.travel.close();
    if (category === 'chess') this.chess.open(room);
    else this.chess.close();
  }

  openAlarms(tab = 'alarms') {
    if (!this.context()) return;
    this.alarm.tab = tab === 'timers' ? 'timers' : 'alarms';
    this.showCategory('alarms');
    return this.alarm.open(tab);
  }

  closeAlarms() {
    this.alarm.close();
    this.alarmHost.hidden = true;
  }

  renderAwaiting() {
    this.statusValues.replaceChildren();
    addPair(this.statusValues, '状態', '未取得');
    this.autonomyValues.replaceChildren();
    addPair(this.autonomyValues, '状態', '未取得');
    this.autonomySnapshot = null;
    this.autonomyEditor.disabled = true;
    this.autonomyNotice.textContent = '';
    this.activeList.replaceChildren(element('p', '進行中の応答を確認していません。', 'management-empty'));
  }

  setStatus(message, error = false) {
    this.statusLine.textContent = message;
    this.statusLine.dataset.state = error ? 'error' : 'ok';
  }

  setBusy(value) {
    this.refreshButton.disabled = this.autonomyRefresh.disabled = Boolean(value);
    const noSnapshot = !this.autonomySnapshot;
    this.autonomyEditor.disabled = Boolean(value || noSnapshot || this.autonomyFlight);
    this.autonomyPresetNormal.disabled = Boolean(value || noSnapshot || this.autonomyFlight || this.autonomySnapshot?.enabled);
    this.autonomyPresetQuiet.disabled = Boolean(value || noSnapshot || this.autonomyFlight || !this.autonomySnapshot?.enabled);
    for (const button of this.root.querySelectorAll('[data-management-stop]')) {
      button.disabled = Boolean(value);
    }
  }

  renderFailure(container, message) {
    container.replaceChildren(element('p', message, 'management-empty management-error'));
  }

  renderStatus(data) {
    this.statusValues.replaceChildren();
    addPair(this.statusValues, 'ルーム', data?.display_name || data?.room_id || '—');
    addPair(this.statusValues, '現在地', data?.current_location || '未設定');
    addPair(this.statusValues, '表情', data?.current_expression || '—');
    addPair(this.statusValues, '進行中の目標', Number.isFinite(data?.active_goals_count) ? data.active_goals_count : '—');
    addPair(this.statusValues, '更新時刻', displayTime(data?.updated_at));
  }

  renderAutonomy(data) {
    this.autonomyValues.replaceChildren();
    addPair(this.autonomyValues, '状態', data?.enabled ? '有効' : '停止中');
    addPair(this.autonomyValues, 'モード', (data.preset ?? (data.enabled ? 'normal' : 'quiet')) === 'quiet' ? '静か' : '通常');
    addPair(this.autonomyValues, 'AIの次回自己予約', data?.allow_schedule_tool === false ? '禁止' : '許可');
    addPair(this.autonomyValues, '休止時間帯', `${data.quiet_hours_start || '—'} – ${data.quiet_hours_end || '—'}`);
    this.autonomySnapshot = data;
    for (const [field, input] of Object.entries(this.autonomyInputs)) input.value = data[field] ?? '';
    this.allowScheduleToolInput.checked = data?.allow_schedule_tool !== false;
    this.autonomyPresetNormal.disabled = Boolean(data?.enabled);
    this.autonomyPresetQuiet.disabled = !data?.enabled;
  }

  renderActive(data) {
    const requests = Array.isArray(data?.requests) ? data.requests : [];
    this.activeList.replaceChildren();
    if (!requests.length) {
      this.activeList.append(element('p', '進行中の応答はありません。', 'management-empty'));
      return;
    }
    requests.forEach((request, index) => {
      const row = element('div', '', 'management-active-row');
      const state = request.stop_requested
        ? '停止を受け付けています'
        : request.external_request_in_flight
          ? '外部処理中'
          : '処理を確認中';
      const summary = element('span', `応答 ${index + 1}：${state}`, 'management-active-state');
      row.append(summary);
      const requestId = typeof request.request_id === 'string' ? request.request_id : '';
      if (requestId && !request.stop_requested) {
        const stop = element('button', 'この応答を停止', 'danger-button');
        stop.type = 'button';
        stop.dataset.managementStop = requestId;
        stop.addEventListener('click', () => this.stop(requestId));
        row.append(stop);
      }
      this.activeList.append(row);
    });
  }

  open() {
    this.active = true;
    this.showCategory(null);
    return this.load();
  }

  close() {
    this.active = false;
    this.knowledge.close();
    this.research.close();
    this.delegation.close();
    this.delegationCatalog.close();
    this.atelier.close();
    this.loadExternalIntegrations(null);
    this.closeAlarms();
    this.viewToken += 1;
    this.flight = null;
    this.mutationFlight = null;
  }

  roomChanged() {
    this.extras.closeMemo();
    if (this.active) this.loadExternalIntegrations(this.category);
    if (this.active && this.category === "atelier") this.atelier.open();
    if (this.active && this.category === "delegation") this.delegation.open();
    if (this.active && this.category === "research") this.research.open();
    if (this.active && this.category === "skills") this.skills.open();
    if (this.active && this.category === "knowledge") this.knowledge.open();
    if (this.active && this.category === 'autonomy') { void this.extras.loadGuidelines(); void this.extras.loadProjectRead(); }
    if (this.active && this.category === 'watchlist') void this.extras.loadWatchlist();
    if (!this.alarmHost.hidden) this.showCategory(null);
    this.viewToken += 1;
    this.flight = null;
    this.mutationFlight = null;
    this.renderAwaiting();
    if (this.active) return this.load();
    return Promise.resolve();
  }

  async load() {
    if (!this.active) return;
    const context = this.context();
    this.refreshButton.disabled = this.autonomyRefresh.disabled = this.locationButton.disabled = this.recordsButton.disabled = !context;
    if (!context) {
      this.renderAwaiting();
      this.setStatus('ルームを選択して接続してください。', true);
      return;
    }
    if (this.flight && sameContext(this.flight.context, context)) return this.flight.promise;
    const operation = {context, token: ++this.viewToken, promise: null};
    this.flight = operation;
    this.setBusy(true);
    this.setStatus('管理状態を読み込み中…');
    operation.promise = (async () => {
      const results = await Promise.allSettled([
        this.api.status(context.room),
        this.api.autonomy(context.room),
        this.api.active(context.room),
      ]);
      if (!this.current(operation)) return;
      const [status, autonomy, active] = results;
      let failures = 0;
      if (status.status === 'fulfilled' && belongsToRoom(status.value, context.room)) this.renderStatus(status.value);
      else { failures += 1; this.renderFailure(this.statusValues, 'ルーム状態を取得できませんでした。'); }
      if (autonomy.status === 'fulfilled' && belongsToRoom(autonomy.value, context.room)) this.renderAutonomy(autonomy.value);
      else { failures += 1; this.autonomySnapshot = null; this.renderFailure(this.autonomyValues, '自律行動の状態を取得できませんでした。'); }
      if (active.status === 'fulfilled' && activePayloadBelongsToRoom(active.value, context.room)) this.renderActive(active.value);
      else { failures += 1; this.renderFailure(this.activeList, '進行中の応答を取得できませんでした。'); }
      this.setStatus(failures ? '一部の管理状態を取得できませんでした。再度更新してください。' : '管理状態を更新しました。', failures > 0);
    })().catch(error => {
      if (!this.current(operation)) return;
      const authFailure = error?.status === 401 || error?.status === 403;
      this.setStatus(authFailure ? '認証が必要です。接続を確認してください。' : '管理状態を取得できませんでした。', true);
    }).finally(() => {
      if (this.flight === operation) this.flight = null;
      if (this.current(operation)) this.setBusy(false);
    });
    return operation.promise;
  }

  async applyAutonomyPreset(preset) {
    const operation = {context:this.context(), token:this.viewToken};
    if (!this.autonomySnapshot || !this.current(operation) || this.autonomyFlight || this.flight) return;
    this.autonomyFlight = operation;
    this.setBusy(true);
    this.autonomyNotice.textContent = 'モードを変更中…';
    try {
      const room = operation.context.room;
      const result = await this.api.setAutonomyPreset(room, preset);
      if (!this.current(operation)) return;
      if (!belongsToRoom(result, room)) throw new Error('room mismatch');
      this.renderAutonomy(result);
      this.autonomyNotice.textContent = result.status || '自律行動のモードを更新しました。';
    } catch (error) {
      if (this.current(operation)) this.autonomyNotice.textContent = error.apiMessage || 'モードを変更できませんでした。';
    } finally {
      if (this.autonomyFlight === operation) {
        this.autonomyFlight = null;
        if (this.current(operation)) this.setBusy(false);
        else if (this.active && !this.flight && !this.mutationFlight) this.setBusy(false);
      }
    }
  }

  async saveAutonomy() {
    const baseline = this.autonomySnapshot;
    const operation = {context:this.context(), token:this.viewToken};
    if (!baseline || !this.current(operation) || this.autonomyFlight || this.flight) return;
    const changes = {};
    for (const [field, input] of Object.entries(this.autonomyInputs)) {
      const value = input.type === 'time' ? input.value : input.valueAsNumber;
      if (input.type === 'time' ? !value : !Number.isInteger(value) || value < 1 || value > 10080) return;
      if (value !== baseline[field]) changes[field] = value;
    }
    const allowSelf = Boolean(this.allowScheduleToolInput.checked);
    const baseAllowSelf = baseline.allow_schedule_tool !== false;
    if (allowSelf !== baseAllowSelf) changes.allow_schedule_tool = allowSelf;
    if (!Object.keys(changes).length) return;
    if ('quiet_hours_start' in changes || 'quiet_hours_end' in changes) {
      changes.quiet_hours_start = this.autonomyInputs.quiet_hours_start.value;
      changes.quiet_hours_end = this.autonomyInputs.quiet_hours_end.value;
    }
    this.autonomyFlight = operation;
    this.setBusy(true);
    this.autonomyNotice.textContent = '保存中…';
    try {
      const room = operation.context.room;
      const latest = await this.api.autonomy(room);
      if (!this.current(operation)) return;
      if (!belongsToRoom(latest, room)) throw new Error('room mismatch');
      if (Object.keys(changes).some(field => latest[field] !== baseline[field])) {
        this.autonomyNotice.textContent = '別の画面で同じ項目が更新されました。変更を控えてから管理状態を更新してください。';
        return;
      }
      const result = await this.api.saveAutonomy(room, changes);
      if (!this.current(operation)) return;
      if (!belongsToRoom(result, room) || result.status !== 'saved') throw new Error('save unconfirmed');
      this.renderAutonomy(result);
      this.autonomyNotice.textContent = '自律行動の時間を保存しました。';
    } catch {
      if (this.current(operation)) this.autonomyNotice.textContent = '保存を確認できませんでした。入力を保持しています。';
    } finally {
      if (this.autonomyFlight === operation) {
        this.autonomyFlight = null;
        if (this.current(operation)) this.setBusy(false);
        else if (this.active && !this.flight && !this.mutationFlight) this.setBusy(false);
      }
    }
  }

  async stop(requestId) {
    const context = this.context();
    if (!this.active || !context || this.mutationFlight || !requestId) return;
    if (!window.confirm('この応答に停止を依頼します。開始済みの外部処理は結果が返るまで待機します。続けますか？')) return;
    const operation = {context, token: ++this.viewToken, promise: null};
    this.mutationFlight = operation;
    this.setBusy(true);
    this.setStatus('停止を確認中…');
    operation.promise = (async () => {
      const result = await this.api.stopActive(context.room, requestId);
      if (!this.current(operation)) return;
      const stopStatus = result?.status;
      const accepted = (stopStatus === 'requested' || stopStatus === 'already_requested') && result?.accepted === true;
      if (result?.room_id !== context.room || result.request_id !== requestId ||
          (!accepted && stopStatus !== 'not_found')) {
        throw new Error('unexpected stop response');
      }
      const active = await this.api.active(context.room);
      if (!this.current(operation)) return;
      if (!activePayloadBelongsToRoom(active, context.room)) throw new Error('unexpected active response');
      this.renderActive(active);
      const message = stopStatus === 'not_found'
        ? '対象の応答は見つかりません。状態を更新しました。'
        : stopStatus === 'already_requested'
          ? '停止はすでに依頼済みです。完了を確認中です。'
          : '停止を受け付けました。進行中の処理が終わるまでお待ちください。';
      this.setStatus(message, false);
    })().catch(error => {
      if (this.current(operation)) this.setStatus('停止結果を確認できません。状態を更新してください。', true);
    }).finally(() => {
      if (this.mutationFlight === operation) this.mutationFlight = null;
      if (this.current(operation)) this.setBusy(false);
    });
    return operation.promise;
  }
}
