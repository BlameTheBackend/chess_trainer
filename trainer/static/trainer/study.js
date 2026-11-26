import {makeBoard, bindFlip} from './board.js?v=7';
import {attachBoardTools} from './board-tools.js?v=9';

const chapter = JSON.parse(document.getElementById('chapters-data').textContent)[0];
const nodesById = new Map(chapter.nodes.map(node => [node.id, node]));
const root = chapter.nodes.find(node => !node.parent);
// The selected variation contains one path. Walk parents rather than relying
// on database ordering, which sorts side branches before deeper mainline moves.
const leaf = chapter.nodes.reduce((deepest, node) => node.depth > deepest.depth ? node : deepest, root);
const line = [];
for (let node = leaf; node; node = nodesById.get(node.parent)) line.push(node);
line.reverse();

const tree = document.getElementById('moves');
const previous = document.getElementById('prev');
const next = document.getElementById('next');
const first = document.getElementById('first');
const last = document.getElementById('last');
const board = makeBoard(document.getElementById('board').dataset.color, root.fen);
const informationForm = document.getElementById('information-form');
let autoNext = false, informationJustCompleted = false, nextInformationTimer;
bindFlip(board);
const buttons = new Map();
let currentIndex = -1;

function show(index) {
    const nextIndex = Math.max(0, Math.min(index, line.length - 1));
    if (nextIndex === currentIndex) return;
    // Different moves can share a board position (transpositions/repetitions).
    // Clear on navigation as well as on the board's positionChanged event.
    if (nextIndex !== currentIndex) board.clearAnnotations?.();
    currentIndex = nextIndex;
    const node = line[currentIndex];
    board.setPosition(node.fen);
    board.setLastMove?.(node.uci);
    document.getElementById('move-label').textContent = `${currentIndex} / ${line.length - 1}`;
    for (const [id, button] of buttons) {
        const active = id === node.id;
        button.classList.toggle('active', active);
        if (active) button.setAttribute('aria-current', 'step');
        else button.removeAttribute('aria-current');
    }
    previous.disabled = first.disabled = currentIndex === 0;
    next.disabled = last.disabled = currentIndex === line.length - 1;
    const active = buttons.get(node.id);
    if (active) {
        const top = active.offsetTop;
        if (top < tree.scrollTop) tree.scrollTop = top;
        else if (top + active.offsetHeight > tree.scrollTop + tree.clientHeight) {
            tree.scrollTop = top + active.offsetHeight - tree.clientHeight;
        }
    }
}

for (const button of tree.querySelectorAll('button[data-node-id]')) {
    const id = Number(button.dataset.nodeId);
    const index = line.findIndex(node => node.id === id);
    if (index < 0) continue;
    buttons.set(id, button);
    button.onclick = () => show(index);
}

first.onclick = () => show(0);
previous.onclick = () => show(currentIndex - 1);
next.onclick = () => { if (!next.disabled) show(currentIndex + 1); };
last.onclick = () => { if (!last.disabled) show(line.length - 1); };
document.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const target = event.target;
    if (target instanceof Element && target.closest('input, textarea, select, [contenteditable]:not([contenteditable="false"])')) return;
    if (event.key === 'ArrowLeft') show(currentIndex - 1);
    else if (event.key === 'ArrowRight') show(currentIndex + 1);
    else if (event.key === 'ArrowDown' || event.key === 'Home') show(0);
    else if (event.key === 'ArrowUp' || event.key === 'End') show(line.length - 1);
    else return;
    event.preventDefault();
});
show(0);
function scheduleInformationNext() {
    clearTimeout(nextInformationTimer);
    if (autoNext && informationJustCompleted && informationForm?.dataset.nextUrl) {
        nextInformationTimer = setTimeout(() => location.assign(informationForm.dataset.nextUrl), 700);
    }
}
attachBoardTools(board, () => line[currentIndex].fen, {
    onAutoAdvanceChange(enabled) { autoNext = enabled; scheduleInformationNext(); }
});
if (informationForm) {
    const button = informationForm.querySelector('button');
    const feedback = document.getElementById('information-feedback');
    const completedControls = () => {
        button.hidden = !informationForm.dataset.nextUrl;
        button.textContent = 'Следующий вариант →';
    };
    if (informationForm.dataset.completed === 'true') completedControls();
    informationForm.onsubmit = async event => {
        event.preventDefault();
        if (informationForm.dataset.completed === 'true') {
            if (informationForm.dataset.nextUrl) location.assign(informationForm.dataset.nextUrl);
            return;
        }
        button.disabled = true;
        try {
            const response = await fetch(informationForm.action, {method:'POST',
                headers:{'Accept':'application/json','X-CSRFToken':informationForm.querySelector('[name=csrfmiddlewaretoken]').value},
                body:new FormData(informationForm)});
            if (!response.ok) throw new Error();
            const data = await response.json();
            informationForm.dataset.completed = 'true';
            informationForm.dataset.nextUrl = data.next_url || '';
            document.getElementById('variant-status').textContent = 'Информационный вариант изучен';
            feedback.textContent = 'Вариант изучен. Прогресс сохранён.';
            informationJustCompleted = true;
            completedControls();
            scheduleInformationNext();
        } catch {
            feedback.textContent = 'Не удалось сохранить прогресс. Попробуйте ещё раз.';
        } finally { button.disabled = false; }
    };
}
