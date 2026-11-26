import {Chess, DEFAULT_POSITION} from '../vendor/chess-js/chess.js';
import {makeBoard, bindFlip, INPUT_EVENT_TYPE, withLegalMoveHints} from './board.js?v=7';
import {AnalysisEngine, MAX_ANALYSIS_DEPTH} from './analysis-engine.js?v=2';
import {EngineArrows} from './engine-arrows.js?v=1';
import {attachBoardTools} from './board-tools.js?v=9';

const $ = id => document.getElementById(id);
let nextId = 0;
let root, current, game, legal, pendingPromotion;
const rows = new Map();
const engineLineViews = new Map();
const engineEmpty = $('engine-results').querySelector('p');
engineEmpty.className = 'engine-empty muted small';
let frame = null;
const board = makeBoard('white', DEFAULT_POSITION);
board.addExtension(EngineArrows);
const engineArrows = board.getExtension(EngineArrows);
bindFlip(board);
attachBoardTools(board, () => current?.fen || DEFAULT_POSITION);

function message(text = '', error = false) {
    $('analysis-message').textContent = text;
    $('analysis-message').classList.toggle('error', error);
}

const engine = new AnalysisEngine({
    url: '/static/vendor/stockfish/stockfish-19-single.js',
    onInfo(info) {
        if (info.fen !== current.fen) return;
        if (!rows.has(info.rank) || rows.get(info.rank).depth <= info.depth) rows.set(info.rank, info);
        if (!frame) frame = requestAnimationFrame(() => { frame = null; renderEngine(); });
    },
    onStatus(status, text) {
        $('engine-status').textContent = text;
        $('engine-toggle').checked = engine.enabled;
        if (status === 'off' || status === 'error') { rows.clear(); renderEngine(); }
    },
});

function analyse() {
    rows.clear();
    engine.setPosition(current.fen, Number($('engine-lines').value));
    renderEngine();
}

function show(node) {
    if (node !== current) board.clearAnnotations();
    current = node;
    game = new Chess(current.fen);
    legal = game.moves({verbose: true});
    pendingPromotion = null;
    $('promotion').hidden = true;
    board.setPosition(current.fen);
    board.setLastMove(current.uci);
    $('fen').value = current.fen;
    $('turn-label').textContent = game.isCheckmate() ? 'Мат' : game.isStalemate() ? 'Пат' :
        `${game.turn() === 'w' ? 'Ход белых' : 'Ход чёрных'}${game.isCheck() ? ' · шах' : ''}`;
    renderNotation();
    analyse();
}

function reset(fen = DEFAULT_POSITION) {
    const position = new Chess(fen).fen();
    root = {id: ++nextId, fen: position, san: '', parent: null, children: []};
    show(root);
    message();
}

function appendMove(uci) {
    const position = new Chess(current.fen);
    const move = position.move({from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4]});
    let child = current.children.find(node => node.uci === uci);
    if (!child) {
        child = {id: ++nextId, fen: position.fen(), san: move.san, uci, parent: current, children: []};
        current.children.push(child);
    }
    current = child;
}

function play(uci) {
    try {
        appendMove(uci);
        board.clearAnnotations();
        show(current);
        message();
    } catch { board.setPosition(current.fen); }
}

function input(event) {
    if (event.type === INPUT_EVENT_TYPE.moveInputStarted) {
        return !pendingPromotion && legal.some(move => move.from === event.squareFrom);
    }
    if (event.type === INPUT_EVENT_TYPE.validateMoveInput) {
        const options = legal.filter(move => move.from === event.squareFrom && move.to === event.squareTo);
        if (!options.length) return false;
        const base = event.squareFrom + event.squareTo;
        if (options.some(move => move.promotion)) {
            pendingPromotion = {base, fen: current.fen};
            $('promotion').hidden = false;
        } else setTimeout(() => play(base), 0);
        return false;
    }
    return true;
}
board.enableMoveInput(withLegalMoveHints(board, input, () => legal.map(move => move.from + move.to + (move.promotion || ''))));

function renderNotation() {
    const container = $('moves');
    container.replaceChildren();
    if (!root.children.length) {
        const hint = document.createElement('p');
        hint.className = 'muted small';
        hint.textContent = 'Сделайте ход на доске, чтобы начать.';
        container.append(hint);
        return;
    }
    function line(start, target) {
        let first = true;
        for (let node = start; node; node = node.children[0]) {
            const before = node.parent.fen.split(' ');
            if (before[1] === 'w' || first) {
                const number = document.createElement('span');
                number.className = 'notation-number';
                number.textContent = `${before[5]}${before[1] === 'w' ? '.' : '...'} `;
                target.append(number);
            }
            const button = document.createElement('button');
            button.type = 'button';
            button.className = `move-button${node === current ? ' active' : ''}`;
            button.textContent = node.san;
            button.dataset.nodeId = node.id;
            if (node === current) button.setAttribute('aria-current', 'step');
            button.onclick = () => { if (node !== current) show(node); };
            target.append(button, document.createTextNode(' '));
            if (node === node.parent.children[0]) {
                for (const alternate of node.parent.children.slice(1)) {
                    const branch = document.createElement('span');
                    branch.className = 'notation-branch';
                    branch.append(document.createTextNode('( '));
                    line(alternate, branch);
                    branch.append(document.createTextNode(') '));
                    target.append(branch);
                }
            }
            first = false;
        }
    }
    line(root.children[0], container);
}

function scoreText(info) {
    const side = info.fen.split(' ')[1] === 'w' ? 1 : -1;
    const value = info.score * side;
    const sign = value < 0 ? '−' : '+';
    let bound = '';
    if (info.bound) bound = (info.bound === 'lower') === (side === 1) ? '≥' : '≤';
    return bound + (info.scoreType === 'mate' ? `${sign}M${Math.abs(value)}` : `${sign}${(Math.abs(value) / 100).toFixed(2)}`);
}

function renderEngine() {
    const container = $('engine-results');
    container.style.setProperty('--engine-lines', $('engine-lines').value);
    const available = [...rows.values()].filter(row => row.fen === current.fen).sort((a, b) => a.rank - b.rank);
    const visibleRanks = new Set(available.map(info => info.rank));
    for (const [rank, view] of engineLineViews) view.row.hidden = !visibleRanks.has(rank);
    engineArrows.setLines(available);
    $('engine-depth').textContent = `Глубина ${available.length ? Math.max(...available.map(row => row.depth)) : '—'} / ${MAX_ANALYSIS_DEPTH}`;
    engineEmpty.hidden = available.length > 0;
    if (!available.length) {
        engineEmpty.textContent = game.isCheckmate() ? 'Мат. В этой позиции нет допустимых ходов.' :
            game.isStalemate() ? 'Пат. Ничья.' : engine.enabled ? 'Ожидаем первые линии…' : 'Включите движок, чтобы увидеть оценку и лучшие продолжения.';
        return;
    }
    for (const info of available) {
        let view = engineLineViews.get(info.rank);
        if (!view) {
            const row = document.createElement('div');
            row.className = 'engine-line';
            row.dataset.rank = info.rank;
            row.style.gridRow = info.rank;
            const score = document.createElement('div');
            score.className = 'engine-score';
            const value = document.createElement('span');
            value.className = 'engine-score-value';
            const depth = document.createElement('small');
            score.append(value, depth);
            const variation = document.createElement('div');
            variation.className = 'engine-pv';
            variation.setAttribute('aria-label', `Линия ${info.rank}`);
            row.append(score, variation);
            const laterRow = [...engineLineViews].sort(([a], [b]) => a - b).find(([rank]) => rank > info.rank)?.[1].row;
            container.insertBefore(row, laterRow || null);
            view = {row, value, depth, variation, tokens: []};
            engineLineViews.set(info.rank, view);
        }
        view.row.hidden = false;
        view.row.dataset.depth = info.depth;
        const score = scoreText(info);
        if (view.value.textContent !== score) view.value.textContent = score;
        view.value.title = score;
        const depthText = `Глубина ${info.depth}`;
        if (view.depth.textContent !== depthText) view.depth.textContent = depthText;
        view.info = info;
        const signature = `${info.fen}|${info.moves.slice(0, 20).join(' ')}`;
        if (signature === view.signature) continue;
        view.signature = signature;
        const position = new Chess(info.fen);
        let moveCount = 0;
        for (let index = 0; index < Math.min(info.moves.length, 20); index++) {
            const uci = info.moves[index];
            const before = position.fen().split(' ');
            let move;
            try { move = position.move({from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4]}); }
            catch { break; }
            let token = view.tokens[index];
            if (!token) {
                const wrapper = document.createElement('span');
                wrapper.className = 'pv-token';
                const number = document.createElement('span');
                number.className = 'pv-number';
                const button = document.createElement('button');
                button.type = 'button';
                button.onclick = () => {
                    const latest = view.info;
                    if (current.fen !== latest.fen) return;
                    for (const selected of latest.moves.slice(0, index + 1)) appendMove(selected);
                    board.clearAnnotations();
                    show(current);
                };
                wrapper.append(number, button, document.createTextNode(' '));
                view.variation.append(wrapper);
                token = {wrapper, number, button};
                view.tokens.push(token);
            }
            const numberText = before[1] === 'w' || index === 0 ? `${before[5]}${before[1] === 'w' ? '.' : '...'} ` : '';
            if (token.number.textContent !== numberText) token.number.textContent = numberText;
            if (token.button.textContent !== move.san) token.button.textContent = move.san;
            token.wrapper.hidden = false;
            moveCount++;
        }
        for (const token of view.tokens.slice(moveCount)) token.wrapper.hidden = true;
    }
}

$('engine-toggle').onchange = () => { if ($('engine-toggle').checked) { analyse(); engine.enable(); } else engine.disable(); };
$('engine-lines').onchange = analyse;
$('engine-arrows').onchange = () => engineArrows.setVisible($('engine-arrows').checked);
const navigate = {
    first: () => { if (current !== root) show(root); },
    prev: () => { if (current.parent) show(current.parent); },
    next: () => { if (current.children.length) show(current.children[0]); },
    last: () => { let node = current; while (node.children.length) node = node.children[0]; if (node !== current) show(node); },
};
$('fen-form').onsubmit = event => {
    event.preventDefault();
    try { reset($('fen').value.trim()); }
    catch { message('Некорректная FEN. Проверьте позицию и попробуйте снова.', true); }
};
document.querySelectorAll('[data-piece]').forEach(button => {
    button.onclick = () => {
        if (!pendingPromotion || pendingPromotion.fen !== current.fen) return;
        play(pendingPromotion.base + button.dataset.piece);
    };
});
document.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey ||
        event.target.closest?.('input,textarea,select,[contenteditable]:not([contenteditable="false"])')) return;
    const controls = {ArrowLeft: 'prev', ArrowRight: 'next', ArrowUp: 'last', ArrowDown: 'first', Home: 'first', End: 'last'};
    if (!controls[event.key]) return;
    event.preventDefault();
    navigate[controls[event.key]]();
});
window.addEventListener('pagehide', () => engine.disable());
try { reset(new URL(location.href).searchParams.get('fen') || DEFAULT_POSITION); }
catch { reset(); message('Не удалось загрузить позицию из ссылки.', true); }
engine.enable();
