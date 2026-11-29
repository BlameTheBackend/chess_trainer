import {makeBoard, bindFlip, COLOR, INPUT_EVENT_TYPE, withLegalMoveHints} from './board.js?v=7';
import {attachBoardTools} from './board-tools.js?v=9';
import {PendingVariants} from './pending-variants.js?v=4';

const $ = id => document.getElementById(id);
const root = $('session-root');
const pendingVariants = new PendingVariants($('variant-sidebar'));
const csrf = document.querySelector('[name=csrfmiddlewaretoken]').value;
let state, board, busy = false, promotionBase = '', pending = null;
let timerAnchor = performance.now(), timerRemaining = 30000, timeoutSent = false;
let retryTimeoutAt = 0;
let autoAdvance, networkFailed = false;
let displayedFen;
let flipping = false;
let autoNextVariant = false;
let pauseOnHide = document.hidden;
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

async function showPosition(position, animated = false) {
    displayedFen = typeof position === 'string' ? position : position.fen;
    await board.setPosition(displayedFen, animated);
    board.setLastMove(typeof position === 'string' ? null : position.uci);
}

function message(text, error = false) {
    $('feedback').textContent = text;
    $('feedback').classList.toggle('error', error);
}

function remaining() {
    if (!state) return 30000;
    const running = state.mode === 'review' && !state.done && !state.paused && !state.answered;
    return Math.max(0, timerRemaining - (running ? performance.now() - timerAnchor : 0));
}

function controls() {
    $('pause-timer').disabled = busy || !state || state.answered || state.done || state.paused;
    $('resume-timer').disabled = busy;
    $('hint').disabled = busy || !state || state.paused || state.answered;
    $('continue').hidden = !networkFailed && !(state?.answered && (state.revealed || (state.variant_complete && state.next_variant)));
    $('continue').disabled = busy || state?.paused;
    $('continue').textContent = networkFailed ? 'Повторить запрос' : state?.variant_complete ? 'Следующий вариант →' : 'Продолжить вариант →';
    document.querySelectorAll('[data-piece]').forEach(button => { button.disabled = busy || state?.paused; });
    $('flip').disabled = busy || !board || flipping;
}

function scheduleAdvance() {
    clearTimeout(autoAdvance);
    if (document.hidden || pauseOnHide) return;
    if (busy || networkFailed || !state?.answered || state.revealed || state.done) return;
    if (state.variant_complete && (!autoNextVariant || !state.next_variant)) return;
    const revision = state.revision;
    autoAdvance = setTimeout(() => {
        if (!busy && state.revision === revision) continueVariant();
    }, state.variant_complete ? 700 : 220);
}

function updateTimer() {
    if (!state || state.mode !== 'review' || state.done) return;
    const left = remaining();
    $('timer-fill').style.transform = `scaleX(${left / state.duration_ms})`;
    $('timer-track').setAttribute('aria-valuenow', Math.ceil(left / 1000));
    $('timer-track').setAttribute('aria-valuemax', state.duration_ms / 1000);
    $('timer-track').classList.toggle('urgent', left <= 5000 && !state.answered);
    $('timer-panel').classList.toggle('is-paused', state.paused);
    $('timer-value').textContent = `${state.paused ? 'Пауза · ' : ''}${Math.ceil(left / 1000)} с`;
    if (!left && !state.answered && !state.paused && !busy && !timeoutSent && performance.now() >= retryTimeoutAt) {
        timeoutSent = true;
        send('timeout');
    }
}

async function refresh() {
    const response = await fetch(root.dataset.url, {cache: 'no-store'});
    if (!response.ok) throw new Error('Не удалось загрузить сессию. Обновите страницу.');
    await render(await response.json());
    pauseIfHidden();
    scheduleAdvance();
}

function pauseIfHidden() {
    if (!pauseOnHide || busy || !state) return;
    pauseOnHide = false;
    if (state.mode === 'review' && !state.paused && !state.answered && !state.done) {
        send('pause');
    }
}

async function send(action, extra = {}) {
    if (busy || !state) return;
    busy = true;
    clearTimeout(autoAdvance);
    controls();
    const payload = pending || {action, ...extra, revision: state.revision, request_id: crypto.randomUUID()};
    pending = payload;
    try {
        const response = await fetch(root.dataset.action, {method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf}, body: JSON.stringify(payload)});
        const data = await response.json();
        pending = null;
        if (response.ok) { networkFailed = false; await render(data); }
        else {
            if (data.state) await render(data.state);
            message(data.error || 'Не удалось сохранить ответ.', true);
        }
    } catch {
        networkFailed = true;
        timeoutSent = false;
        retryTimeoutAt = performance.now() + 3000;
        if (board && state?.node && !state.paused) {
            const position = state.played || state.node;
            await showPosition(position);
        }
        message('Связь прервалась. Повторите действие — ответ будет сохранён безопасно.', true);
    } finally {
        busy = false;
        controls();
        if (action === 'pause' && state.paused) $('resume-timer').focus({preventScroll: true});
        if (action === 'resume' && !state.paused) $('pause-timer').focus({preventScroll: true});
        pauseIfHidden();
        scheduleAdvance();
    }
}

function input(event) {
    if (event.type === INPUT_EVENT_TYPE.moveInputStarted) {
        return !busy && !state.paused && !state.answered && !state.done &&
            (state.mode !== 'review' || remaining() > 0) && state.legal.some(move => move.startsWith(event.squareFrom));
    }
    if (event.type === INPUT_EVENT_TYPE.validateMoveInput) {
        if (state.paused || (state.mode === 'review' && remaining() <= 0)) return false;
        const move = event.squareFrom + event.squareTo;
        const options = state.legal.filter(candidate => candidate.startsWith(move));
        if (!options.length) return false;
        if (options.some(candidate => candidate.length === 5)) {
            promotionBase = move;
            $('promotion').hidden = false;
        } else {
            // Place a legal move immediately; the server checks the repertoire.
            setTimeout(() => send('move', {move}), 0);
            return true;
        }
        return false;
    }
    return true;
}

async function render(data) {
    if (state?.id === data.id && data.revision < state.revision) return;
    const wasPaused = state?.paused;
    const previousColor = state?.color;
    clearTimeout(autoAdvance);
    state = data;
    pendingVariants.render(data.pending_variants);
    timerRemaining = data.remaining_ms;
    timerAnchor = performance.now();
    timeoutSent = false;
    $('promotion').hidden = true;
    $('progress-fill').style.width = `${state.total ? (state.cursor + Number(state.variant_complete)) / state.total * 100 : 0}%`;
    $('timer-panel').hidden = state.done || state.variant_complete || state.mode !== 'review';
    // Show the actual opponent move before moving to a new line or summary.
    for (const reply of state.replies || []) {
        if (!board) break;
        await showPosition(reply, true);
        await wait(100);
    }
    if (state.done) {
        location.replace(state.return_url || root.dataset.back);
        return;
    }
    $('training-board').classList.toggle('is-paused', state.paused);
    $('pause-overlay').hidden = !state.paused;
    $('board').setAttribute('aria-hidden', String(state.paused));
    if (!board) {
        displayedFen = state.node.fen;
        board = makeBoard(state.color, state.node.fen);
        bindFlip(board);
        const flipBoard = $('flip').onclick;
        $('flip').onclick = async () => {
            flipping = true;
            controls();
            try { await flipBoard(); }
            finally { flipping = false; controls(); }
        };
        attachBoardTools(board, () => state.paused ? null : displayedFen, {
            onAutoAdvanceChange(enabled) {
                autoNextVariant = enabled;
                controls();
                scheduleAdvance();
            }
        });
        board.enableMoveInput(withLegalMoveHints(board, input, () => state.paused ? [] : state.legal),
            state.color === 'white' ? COLOR.white : COLOR.black);
    } else if (previousColor && previousColor !== state.color) {
        board.disableMoveInput();
        board.enableMoveInput(withLegalMoveHints(board, input, () => state.paused ? [] : state.legal),
            state.color === 'white' ? COLOR.white : COLOR.black);
        await board.setOrientation(state.color === 'white' ? COLOR.white : COLOR.black);
    }
    const position = state.played || state.node;
    if (state.incorrect_played && !state.paused) {
        message(state.feedback, true);
        $('attempts-left').textContent = `Осталось попыток: ${state.attempts_left} из 3`;
        board.context.dataset.wrongPreview = 'true';
        try {
            await showPosition(state.incorrect_played, true);
            await new Promise(resolve => setTimeout(resolve, 1000));
            await showPosition(state.node, true);
        } finally { delete board.context.dataset.wrongPreview; }
    }
    await showPosition(state.paused ? '8/8/8/8/8/8/8/8' : position);
    $('chapter-name').textContent = state.chapter;
    $('task-title').textContent = state.variant_complete ? 'Вариант изучен и повторён' : state.paused ? 'Пауза' : state.revealed ? 'Ход из курса' : state.answered ? 'Верно' : 'Ваш ход';
    const history = $('history');
    history.replaceChildren();
    for (const [index, node] of (state.notation || []).entries()) {
        if (node.san) {
            const move = document.createElement('span');
            const before = state.notation[index-1].fen.split(' ');
            move.className = 'training-move';
            move.classList.toggle('is-current', node.id === position.id);
            move.textContent = `${before[5]}${before[1] === 'w' ? '.' : '...'} ${node.san} `;
            history.append(move);
        }
        if (node.comment) {
            const comment = document.createElement('p');
            comment.className = 'training-comment';
            comment.textContent = node.comment;
            history.append(comment);
        }
    }
    history.scrollTop = history.scrollHeight;
    $('attempts-left').textContent = `Осталось попыток: ${state.attempts_left} из 3`;
    $('attempts-left').hidden = state.answered;
    $('hint').hidden = state.answered || state.paused;
    message(state.feedback, !state.paused && (state.revealed || (state.wrong_attempts > 0 && !state.answered)));
    controls();
    updateTimer();
    if (state.paused && !wasPaused) $('resume-timer').focus({preventScroll: true});
    else if (wasPaused && !state.paused) $('pause-timer').focus({preventScroll: true});
}

$('hint').onclick = () => send('hint');
$('pause-timer').onclick = () => send('pause');
$('resume-timer').onclick = () => send('resume');
function continueVariant() {
    if (!busy && !pending && state?.variant_complete && state.next_variant?.information) {
        location.assign(state.next_variant.url);
    } else send('continue');
}
$('continue').onclick = continueVariant;
document.querySelectorAll('[data-piece]').forEach(button => {
    button.onclick = () => { $('promotion').hidden = true; send('move', {move: promotionBase + button.dataset.piece}); };
});
document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
        clearTimeout(autoAdvance);
        pauseOnHide = true;
        pauseIfHidden();
    } else if (!busy) {
        refresh().catch(error => message(error.message, true));
    }
});
setInterval(updateTimer, 100);
refresh().catch(error => message(error.message, true));
