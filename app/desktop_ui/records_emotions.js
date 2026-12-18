import {renderPersistentEmotions} from './reading_panel.js';
import {actionRow, button, element, field, runAction, status} from './external_sns_controls.js';

const path = 'desktop-record-emotions';
const palette = ['var(--olive)', 'var(--status-ok)', 'var(--danger)', 'var(--status-warn)', '#7a83a2', '#956b88'];

function svgNode(tag, attributes, text) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, String(value));
  if (text) node.textContent = text;
  return node;
}

function emotionSection(title, ...contents) {
  const section = element('details', '', 'management-card emotion-section');
  const body = element('div', '', 'sns-form');
  body.append(...contents);
  section.append(element('summary', title), body);
  return section;
}

const historyActions = {declare:'申告', update:'更新', settle:'終了', initial:'初期点'};

function scatter(points, definitions, persistent) {
  const plot = svgNode('svg', {viewBox:'0 0 500 212', width:'100%', role:'img',
    'aria-label':persistent ? '持続感情の申告履歴の散布図' : '感情履歴の散布図'});
  const card = document.createDocumentFragment();
  card.append(element('p', persistent
    ? '申告時の強度を表示します（最新50件）。終了は0です。'
    : '各応答で記録された感情タグの履歴（最新50件）', 'management-note'));
  if (!points.length) {
    card.append(element('p', persistent ? '持続感情の申告履歴はまだありません。' : '感情履歴はまだありません。', 'management-note'));
    return card;
  }
  if (persistent && points.some(point => point.action === 'initial')) {
    card.append(element('p', '初期点は、履歴の記録開始前からある申告の日時と強度です。', 'management-note'));
  }
  const times = points.map(point => Date.parse(point.timestamp));
  const start = Math.min(...times);
  const end = Math.max(...times);
  const key = point => persistent ? point.category : point.emotion;
  const categories = [...new Set(points.map(key))];
  const date = new Intl.DateTimeFormat('ja-JP', {
    timeZone:'Asia/Tokyo', month:'short', day:'numeric', hour:'2-digit', minute:'2-digit',
  });
  const detailDate = new Intl.DateTimeFormat('ja-JP', {
    timeZone:'Asia/Tokyo', year:'numeric', month:'short', day:'numeric', hour:'2-digit', minute:'2-digit',
  });
  const category = id => definitions.find(item => item.id === id)?.name
    ?? points.find(point => key(point) === id)?.name ?? (id === 'neutral' ? '平常' : id);
  for (const strength of [0, .25, .5, .75, 1]) {
    const y = 174 - strength * 160;
    plot.append(svgNode('line', {x1:46, y1:y, x2:456, y2:y, stroke:'var(--line-strong)'}));
    plot.append(svgNode('text', {x:38, y:y + 4, 'text-anchor':'end', fill:'var(--ink)', 'font-size':14}, String(strength)));
  }
  plot.append(svgNode('text', {x:46, y:200, fill:'var(--ink)', 'font-size':14}, date.format(start)));
  if (start !== end) plot.append(svgNode('text', {
    x:456, y:200, fill:'var(--ink)', 'font-size':14, 'text-anchor':'end',
  }, date.format(end)));

  const details = element('details');
  const records = element('ul');
  details.append(element('summary', '記録の日時・感情・強度'), records);
  for (const [index, point] of points.entries()) {
    const x = start === end ? 251 : 46 + (times[index] - start) / (end - start) * 410;
    const y = 174 - point.intensity * 160;
    const fill = palette[categories.indexOf(key(point)) % palette.length];
    // 凡例は現在の名前、各記録は申告当時の名前で示す。
    const name = (persistent && point.name) || category(key(point));
    const label = [detailDate.format(times[index]), name, point.intensity.toFixed(2),
      persistent && historyActions[point.action]].filter(Boolean).join(' · ');
    const dot = svgNode('circle', {cx:x, cy:y, r:5.5, fill, stroke:'var(--panel)', 'stroke-width':1});
    dot.append(svgNode('title', {}, label));
    plot.append(dot);
    records.append(element('li', label));
  }
  const legend = element('ul');
  for (const [index, id] of categories.entries()) {
    const marker = svgNode('svg', {width:14, height:14, 'aria-hidden':'true'});
    marker.append(svgNode('circle', {cx:7, cy:8, r:4, fill:palette[index % palette.length]}));
    const item = element('li');
    item.append(marker, document.createTextNode(category(id)));
    legend.append(item);
  }
  card.append(plot, legend, details);
  return card;
}

const exclusions = {
  unreported:'未申告', settled:'本人が終了', disabled:'使用停止中', expired:'期限切れ',
  below_threshold:'参考値が提示の下限未満', invalid:'設定または申告値が不正', unsupported:'未対応の項目',
};

function bodyEditor(item, enabled, request, panel) {
  const defaults = item?.body_response_default ?? {version:1, excitation:24, calming:0};
  const original = item ? item.body_response : defaults;
  const excitation = field('興奮への影響', 'number', original?.excitation);
  const calming = field('鎮静への影響', 'number', original?.calming);
  const axes = element('div', '', 'sns-fields');
  for (const control of [excitation, calming]) {
    Object.assign(control.input, {min:'0', max:'100', step:'1'});
    axes.append(control.wrapper);
  }
  const intensity = field('仮の強度（0〜1）', 'number', 0.5);
  Object.assign(intensity.input, {min:'0', max:'1', step:'any'});
  const output = element('div', '', 'management-status sns-status');
  output.setAttribute('role', 'status');
  const settings = element('div', '', 'sns-form');
  const clear = () => output.replaceChildren();
  settings.addEventListener('input', clear);
  enabled.input.addEventListener('change', clear);
  const reset = button('影響を標準に戻す', () => {
    excitation.input.value = defaults.excitation;
    calming.input.value = defaults.calming;
    clear();
  });
  const values = () => {
    const e = excitation.input.valueAsNumber, c = calming.input.valueAsNumber;
    if (![e, c].every(n => Number.isInteger(n) && n >= 0 && n <= 100)) return null;
    return {version:1, excitation:e, calming:c};
  };
  const preview = hypothetical => runAction(panel, output, async () => {
    const body = values();
    if (!body) {
      output.textContent = '興奮と鎮静への影響をそれぞれ0〜100の整数で入力してください。';
      return;
    }
    const value = hypothetical ? intensity.input.valueAsNumber : null;
    if (hypothetical && !(value >= 0 && value <= 1)) {
      output.textContent = '仮の強度を0〜1で入力してください。';
      return;
    }
    const result = await request('POST', {
      category:item?.id ?? null, body_response:body, intensity:value, enabled:!item || enabled.input.checked,
    }, 'preview');
    const reason = exclusions[result.presentation_status];
    const fmt = n => n.toFixed(2);
    const delta = (result.bpm_delta > 0 ? '+' : '') + fmt(result.bpm_delta);
    const title = hypothetical ? '仮の強度 ' + value : '現在の参考値';
    output.replaceChildren(
      element('strong', title + 'での試算'),
      element('div', reason ? 'この項目は除外されました（' + reason + '）。' :
        'この項目の寄与　興奮 ' + fmt(result.contribution.excitation) + ' ／ 鎮静 ' + fmt(result.contribution.calming)),
      element('div', '全体　興奮 ' + fmt(result.excitation) + ' ／ 鎮静 ' + fmt(result.calming)
        + ' ／ 差 ' + fmt(result.difference) + ' ／ 共存 ' + fmt(result.mixed)),
      element('div', '想定心拍数 ' + fmt(result.bpm) + ' BPM（補正 ' + delta + ' BPM）・拍の強さ '
        + fmt(result.beat_multiplier) + ' 倍'),
      element('div', result.sentence ? '身体感覚の候補　' + result.sentence : '身体感覚の候補はありません。'),
    );
  });
  const current = button('現在の参考値で試す', () => preview(false));
  current.disabled = !item;
  settings.append(element('h4', 'この感情の身体への影響'),
    element('p', 'それぞれ0〜100の整数で指定します。両方を0にすると、この感情は身体反応に影響しません。', 'management-note'));
  if (!original) settings.append(element('p',
    '身体反応の設定が不正なため、この項目を計算から除外しています。修正するには両方の値を指定して保存してください。'));
  settings.append(axes, actionRow(reset), element('h4', '身体反応の試算'),
    element('p', '編集中の値と他の感情の参考値を合わせて試算します。試算では設定や本人の申告は変わりません。触れ合いによる一時的な変化は試算に含みません。', 'management-note'),
    actionRow(current), intensity.wrapper, actionRow(button('仮の強度で試す', () => preview(true))), output);
  return {
    settings,
    apply(payload) {
      if (!original && !excitation.input.value && !calming.input.value) return true;
      const body = values();
      if (!body) return false;
      if (!item || body.excitation !== original?.excitation || body.calming !== original?.calming) {
        payload.body_response = body;
      }
      return true;
    },
  };
}

export class RichEmotions {
  constructor(api, root) {
    Object.assign(this, {api, root});
  }

  close() {
    this.root.replaceChildren();
  }

  open(room) {
    this.close();
    if (!room) return;
    const request = (method = 'GET', data, category) => this.api.get(
      this.api.roomPath(room, category ? path + '/' + encodeURIComponent(category) : path),
      {method, body:JSON.stringify(data)},
    );

    const notice = status();
    const list = element('div');
    const history = field('表示する履歴', 'select', 'tags', [
      ['tags', '応答の感情タグ'], ['persistent', '持続感情の申告履歴'],
    ]);
    const chart = element('div');
    const currentStatus = status();
    // 開いた項目の入力と元の revision を保持し、他の項目の保存で下書きを上書きしない。
    const editors = new Map();
    const roomControls = element('div', '', 'sns-form');
    const panel = element('div', '', 'sns-form');
    const roomSection = emotionSection('このルームの身体反応', roomControls);
    roomSection.hidden = true;
    // 保存や再取得では中身だけを更新し、各セクションの開閉状態を保つ。
    panel.append(notice, roomSection,
      emotionSection('持続感情の状態と編集', currentStatus, list),
      emotionSection('ペルソナ感情の推移', history.wrapper, chart));
    let response;
    const renderRoomControls = (settings, touchNotice) => {
      response = settings;
      roomControls.replaceChildren();
      roomSection.hidden = !settings;
      if (!settings) return;
      const heartbeat = field('身体反応を鼓動に反映', 'checkbox', settings.heartbeat_enabled);
      const context = field('身体反応を会話に添える', 'checkbox', settings.context_enabled);
      const result = status();
      const touch = field('触れ合いによる一時的な変化を反映', 'checkbox', settings.touch_enabled);
      const explanation = element('p', touchNotice || '', 'management-note');
      const updateNotice = () => {
        const changed = heartbeat.input.checked !== response.heartbeat_enabled
          || context.input.checked !== response.context_enabled
          || touch.input.checked !== response.touch_enabled;
        explanation.textContent = touch.input.checked && !heartbeat.input.checked && !context.input.checked
          ? '鼓動と会話の反映先が両方オフです。' : '';
        result.textContent = changed ? '未保存の変更があります。' : '';
      };
      heartbeat.input.addEventListener('change', updateNotice);
      context.input.addEventListener('change', updateNotice);
      touch.input.addEventListener('change', updateNotice);
      const save = button('身体反応の設定を保存', () => runAction(panel, result, async () => {
        const {body_response, touch_notice} = await request('PATCH', {
          revision:response.revision, heartbeat_enabled:heartbeat.input.checked, context_enabled:context.input.checked, touch_enabled:touch.input.checked,
        });
        response = body_response;
        explanation.textContent = touch_notice || '';
        result.textContent = 'ルームの身体反応の設定を保存しました。';
      }));
      roomControls.append(heartbeat.wrapper,
        element('p', 'オフにすると従来の計算で鼓動を再生します。', 'management-note'),
        context.wrapper,
        element('p', 'オンにすると通常の応答生成時に、感情の余韻とともに身体感覚の参考を最大1文、モデルへ渡します。受け止め方は本人に委ねます。', 'management-note'),
        touch.wrapper,
        element('p', 'オンにすると握手・頬撫での判断時に、追加した感情の名前と強さの目安も設定中の判断モデル（Gemini API）へ渡します。API利用料が変わる場合があります。変化は最長15分で消え、本人の申告には残りません。', 'management-note'),
        explanation, actionRow(save), result);
    };
    let definitions = [];
    let points = [];
    let persistentHistory;
    const renderChart = () => {
      const persistent = history.input.value === 'persistent';
      if (persistent && !Array.isArray(persistentHistory)) {
        chart.replaceChildren(element('p', persistentHistory === undefined
          ? 'この接続先は持続感情の申告履歴に対応していません。'
          : '持続感情の申告履歴を取得できませんでした。', 'management-note'));
        return;
      }
      chart.replaceChildren(scatter(persistent ? persistentHistory : points, definitions, persistent));
    };
    history.input.addEventListener('change', renderChart);
    let reports = new Map();
    const createEditor = (item, message) => {
      const isNew = !item;
      const editor = element('div', '', 'sns-form');
      const feedback = status();
      feedback.textContent = message;
      const policy = item ? item.decay_policy : {half_life_hours:6, max_age_hours:24};
      const name = field('名前', 'text', item?.name);
      name.input.maxLength = 64;
      const description = field('説明', 'textarea', item?.description);
      description.input.maxLength = 200;
      const enabled = field('使用する', 'checkbox', item?.enabled);
      const body = response ? bodyEditor(item, enabled, request, panel) : null;
      const half = field('半減期（時間）', 'number', policy?.half_life_hours);
      const max = field('最長提示期間（時間）', 'number', policy?.max_age_hours);
      for (const control of [half.input, max.input]) Object.assign(control, {min:'0.25', max:'168', step:'any'});
      const save = button(isNew ? '感情項目を追加' : '感情項目を保存', () => runAction(panel, feedback, async () => {
        const payload = {name:name.input.value.trim(), description:description.input.value.trim()};
        if (!payload.name) {
          feedback.textContent = '感情項目の名前を入力してください。';
          return;
        }
        if (body && !body.apply(payload)) {
          feedback.textContent = '興奮と鎮静への影響をそれぞれ0〜100の整数で入力してください。';
          return;
        }
        const bothEmpty = !half.input.value && !max.input.value;
        const validHours = [half.input.valueAsNumber, max.input.valueAsNumber]
          .every(hours => hours >= 0.25 && hours <= 168);
        if (bothEmpty ? isNew || policy : !validHours) {
          feedback.textContent = '半減期と最長提示期間を0.25〜168時間で指定してください。';
          return;
        }
        if (!bothEmpty) payload.decay_policy = {
          version:1, half_life_hours:half.input.valueAsNumber, max_age_hours:max.input.valueAsNumber,
        };
        if (!isNew) {
          if (payload.name === item.name) delete payload.name;
          if (payload.description === item.description) delete payload.description;
          if (enabled.input.checked !== item.enabled) payload.enabled = enabled.input.checked;
          if (payload.decay_policy?.half_life_hours === policy?.half_life_hours &&
              payload.decay_policy?.max_age_hours === policy?.max_age_hours) delete payload.decay_policy;
          payload.revision = item.revision;
        }
        const {definition} = await request(isNew ? 'POST' : 'PUT', payload, item?.id);
        if (isNew) definitions.push({...definition, status:'unreported'});
        else definitions = definitions.map(entry => entry.id === definition.id ? {...entry, ...definition} : entry);
        let message = isNew ? '感情項目を追加しました。' : '感情項目を保存しました。';
        try {
          updateSummary(await request());
        } catch {
          message += '状態の取得に失敗しました。再取得してください。';
        }
        editors.delete(item?.id ?? '');
        renderItems(definition.id, message);
      }), 'primary');
      if (item && !item.valid) save.disabled = true;
      editor.append(name.wrapper, description.wrapper);
      if (!isNew) editor.append(enabled.wrapper);
      editor.append(half.wrapper, max.wrapper);
      if (body) editor.append(body.settings);
      editor.append(actionRow(save), feedback);
      return editor;
    };

    const renderItems = (selected, message = '') => {
      list.replaceChildren();
      const addRow = (item, report, editable) => {
        const id = item?.id ?? '';
        const row = element('details', '', 'emotion-item');
        row.name = 'record-emotions';
        row.dataset.emotionId = id;
        const heading = element('summary');
        const label = item?.name || '＋ 新しい感情項目';
        heading.append(element('strong', label));
        heading.title = label;
        if (item) {
          if (report?.presentation_status === 'active' && Number.isFinite(report.current_intensity)) {
            const badge = element('span', '申告中 ' + report.current_intensity.toFixed(2), 'emotion-active');
            badge.title = '取得時の参考値';
            heading.append(badge);
          }
          if (id.startsWith('custom_')) heading.append(element('span', '追加'));
          if (!editable || !item.valid) heading.append(element('span', '要確認'));
          else if (!item.enabled) heading.append(element('span', '無効'));
          const body = item.body_response;
          heading.append(element('span', '興奮 ' + (body?.excitation ?? '—') + ' ／ 鎮静 ' + (body?.calming ?? '—')));
        }
        row.append(heading);
        if (report) {
          const state = element('div');
          renderPersistentEmotions({persistent_emotions_available:true, persistent_emotions:[report]}, currentStatus, state);
          row.append(state);
        }
        if (editable) {
          const mount = () => {
            if (!row.open) return;
            row.removeEventListener('toggle', mount);
            if (!editors.has(id)) editors.set(id, createEditor(item, id === selected ? message : ''));
            row.append(editors.get(id));
          };
          row.addEventListener('toggle', mount);
          if (id === selected) {
            row.open = true;
            mount();
          }
        }
        list.append(row);
        if (row.open && list.isConnected) heading.scrollIntoView({block:'nearest'});
      };
      const remaining = new Map(reports);
      for (const item of definitions) {
        addRow(item, remaining.get(item.id), true);
        remaining.delete(item.id);
      }
      for (const report of remaining.values()) {
        addRow({id:report.category, name:report.name}, report, false);
      }
      addRow(null, null, true);
      renderChart();
    };
    const updateSummary = result => {
      definitions = result.definitions;
      points = result.points;
      persistentHistory = result.persistent_history;
      reports = new Map((result.persistent_emotions || []).map(row => [row.category, row]));
      currentStatus.textContent = result.persistent_emotions_available ? '' : '持続感情を取得できませんでした。';
    };
    const reload = () => runAction(panel, notice, async () => {
      const result = await request();
      renderRoomControls(result.body_response, result.touch_notice);
      editors.clear();
      updateSummary(result);
      renderItems();
      notice.textContent = '';
    });
    panel.append(actionRow(button('感情設定と履歴を更新', reload)));
    this.root.append(panel);
    reload();
  }
}
