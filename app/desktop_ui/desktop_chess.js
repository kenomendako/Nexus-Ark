import {actionRow, button, element, field, formSection, runAction, status} from './external_sns_controls.js';

const PIECES = {
  K: ['♔', '白キング'], Q: ['♕', '白クイーン'], R: ['♖', '白ルーク'],
  B: ['♗', '白ビショップ'], N: ['♘', '白ナイト'], P: ['♙', '白ポーン'],
  k: ['♚', '黒キング'], q: ['♛', '黒クイーン'], r: ['♜', '黒ルーク'],
  b: ['♝', '黒ビショップ'], n: ['♞', '黒ナイト'], p: ['♟', '黒ポーン'],
};

function positions(fen) {
  return fen.split(' ')[0].split('/').flatMap(rank => [...rank].flatMap(piece =>
    PIECES[piece] ? [piece] : Array(Number(piece)).fill('')));
}

export class DesktopChess {
  constructor({api, root}) {
    this.api = api;
    this.root = root;
  }

  close() {
    this.root.replaceChildren();
  }

  open(room) {
    this.close();
    if (!room) {
      this.root.append(element('p', 'ルームを選択してください。'));
      return;
    }

    const path = this.api.roomPath(room, 'desktop-chess');
    const board = element('div', '', 'desktop-chess-board');
    board.setAttribute('role', 'group');
    board.setAttribute('aria-label', 'チェス盤');
    const notice = status();
    const turn = status();
    const move = field('指し手（例 e2e4 / Nf3）');
    move.input.maxLength = 16;
    move.input.autocomplete = 'off';
    const promotion = field('昇格する駒', 'select', 'q', [
      ['q', 'クイーン'], ['r', 'ルーク'], ['b', 'ビショップ'], ['n', 'ナイト'],
    ]);
    promotion.wrapper.hidden = true;
    const history = element('ol', '', 'desktop-chess-history');
    history.setAttribute('aria-label', '棋譜');
    let state;
    let selected = '';
    let choices = [];

    const refreshSelection = () => {
      for (const control of board.children) {
        control.setAttribute('aria-pressed', String(control.dataset.square === selected));
        control.toggleAttribute('data-chess-target', state.legal_moves.some(value =>
          value.startsWith(selected + control.dataset.square) && selected.length === 2));
      }
    };
    const choose = square => {
      choices = selected ? state.legal_moves.filter(value => value.startsWith(selected + square)) : [];
      if (choices.length) {
        promotion.wrapper.hidden = choices.length < 2;
        move.input.value = choices.find(value => value.endsWith(promotion.input.value)) || choices[0];
        selected = '';
      } else {
        selected = selected !== square && state.legal_moves.some(value => value.startsWith(square)) ? square : '';
      }
      refreshSelection();
    };

    const render = data => {
      state = data;
      selected = '';
      choices = [];
      promotion.wrapper.hidden = true;
      move.input.value = '';
      const canMove = !state.result && state.turn === 'white';
      move.input.disabled = submit.disabled = !canMove;
      reset.disabled = false;
      reply.disabled = Boolean(state.result) || state.turn !== 'black';
      turn.textContent = state.result ? '対局終了 · ' + state.result
        : canMove ? '白番 · あなたの手番' : '黒番 · ペルソナの手番';
      board.replaceChildren(...positions(state.fen).map((piece, index) => {
        const file = index % 8;
        const rank = Math.floor(index / 8);
        const square = 'abcdefgh'[file] + (8 - rank);
        const control = element('button', PIECES[piece]?.[0] || '', 'desktop-chess-square');
        control.type = 'button';
        control.dataset.square = square;
        control.dataset.tone = (file + rank) % 2 === 0 ? 'light' : 'dark';
        control.setAttribute('aria-label', square);
        control.setAttribute('aria-description', PIECES[piece]?.[1] || '空きマス');
        control.title = square + (piece ? ' · ' + PIECES[piece][1] : '');
        control.disabled = !canMove;
        control.addEventListener('click', () => choose(square));
        return control;
      }));
      refreshSelection();
      history.replaceChildren(...state.history.map(san => element('li', san)));
    };

    const request = (action, extra = {}) => {
      if (card.dataset.snsBusy) return;
      runAction(card, notice, async () => {
        let data;
        try {
          data = action ? await this.api.get(path, {
            method: 'POST',
            body: JSON.stringify({action, revision: state.revision, ...extra}),
            timeoutMs: 0,
          }) : await this.api.get(path);
        } catch (error) {
          // 最新盤面を再取得し、保存済みの着手を再入力せずに済むようにする。
          if (action) {
            try { state = await this.api.get(path); } catch {}
          }
          throw error;
        }
        state = data;
        notice.textContent = data.persona_error || (
          action === 'reset' ? '新規対局を開始しました。' : action ? '盤面を更新しました。' : '');
      }).finally(() => { if (state) render(state); });
    };

    const send = () => {
      const value = move.input.value.trim();
      if (value && state && !state.result && state.turn === 'white' && !card.dataset.snsBusy) {
        request('move', {move: value});
      }
    };
    promotion.input.addEventListener('change', () => {
      const candidate = choices.find(value => value.endsWith(promotion.input.value));
      if (candidate) move.input.value = candidate;
    });
    move.input.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.isComposing) send();
    });
    const submit = button('着手', send, 'primary');
    const reply = button('ペルソナの応手を再試行', () => request('reply'));
    const reset = button('新規対局・リセット', () => {
      if (state && confirm('盤面と棋譜を消去して新規対局を始めますか？')) request('reset', {confirmed: true});
    }, 'danger');
    submit.disabled = reply.disabled = reset.disabled = true;

    const card = formSection('チェス（ペルソナ対戦）', turn, board, move.wrapper, promotion.wrapper,
      actionRow(submit, reply, button('盤面を更新', () => request()), reset),
      notice, element('h4', '棋譜'), history);
    // 初回読取が失敗した場合でも盤面の再読込を使える。
    this.root.append(card);
    request();
  }
}
