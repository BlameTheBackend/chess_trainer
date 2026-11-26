import {Extension, EXTENSION_POINT} from '../vendor/cm-chessboard/src/model/Extension.js';
import {LegalMoveHints} from './legal-move-hints.js?v=2';
import {Position} from '../vendor/cm-chessboard/src/model/Position.js';

const KEY = 'movemind.board.preferences';
let sounds;

function readPreferences() {
    try { return {...{coordinates:true, hints:true, sound:true, scale:100, autoAdvance:false}, ...JSON.parse(localStorage.getItem(KEY) || '{}')}; }
    catch { return {coordinates:true, hints:true, sound:true, scale:100, autoAdvance:false}; }
}

function prepareSounds() {
    if (!sounds) {
        sounds = Object.fromEntries(['Move', 'Capture'].map(name => {
            const audio = new Audio(new URL(`../vendor/lichess-sounds/standard/${name}.mp3`, import.meta.url));
            audio.preload = 'auto';
            audio.volume = 0.65;
            audio.load();
            return [name, audio];
        }));
    }
    return sounds;
}

function moveSound(kind = 'Move') {
    try {
        const audio = prepareSounds()[kind];
        audio.currentTime = 0;
        audio.play()?.catch(() => {});
    } catch { /* Sound must never interrupt a chess move. */ }
}

function positionSound(previous, current) {
    const before = new Position(previous).squares, after = new Position(current).squares;
    const changed = before.map((piece, index) => piece !== after[index] ? index : -1).filter(index => index >= 0);
    // Ignore a server correction that only removes an en-passant victim after
    // the interactive board has already moved (and sounded) the capturing pawn.
    if (!changed.some(index => before[index]) || !changed.some(index => after[index])) return null;
    if (Math.abs(before.filter(Boolean).length - after.filter(Boolean).length) === 1) return 'Capture';
    const from = changed.find(index => before[index]?.[1] === 'p' && !after[index]);
    const to = changed.find(index => !before[index] && after[index] === before[from]);
    if (from !== undefined && to !== undefined && Math.abs(from % 8 - to % 8) === 1 &&
        Math.floor(to / 8) - Math.floor(from / 8) === (before[from][0] === 'w' ? 1 : -1) &&
        before[Math.floor(from / 8) * 8 + to % 8] === (before[from][0] === 'w' ? 'bp' : 'wp')) return 'Capture';
    return 'Move';
}

class BoardTools extends Extension {
    constructor(board, {getPosition, onAutoAdvanceChange = () => {}}) {
        super(board);
        this.toolbar = document.querySelector('.board-tools');
        this.preferences = readPreferences();
        this.getPosition = getPosition;
        this.lastPosition = board.getPosition();
        if (!this.toolbar) return;
        const toolbar = this.toolbar;
        prepareSounds();
        const find = selector => toolbar.querySelector(selector);
        this.save = () => { try { localStorage.setItem(KEY, JSON.stringify(this.preferences)); } catch {} };
        this.close = () => {
            toolbar.querySelectorAll('[data-panel]').forEach(panel => {
                if (typeof panel.hidePopover === 'function' && panel.matches(':popover-open')) panel.hidePopover();
                panel.hidden = true;
            });
            toolbar.querySelectorAll('[aria-expanded]').forEach(button => button.setAttribute('aria-expanded', 'false'));
        };
        for (const name of ['settings', 'zoom']) {
            const button = find(`[data-tool="${name}"]`), panel = find(`[data-panel="${name}"]`);
            panel.id = `board-${board.id}-${name}`;
            button.setAttribute('aria-controls', panel.id);
            if (name === 'zoom' && typeof panel.showPopover === 'function') panel.setAttribute('popover', 'manual');
            button.onclick = () => {
                const opening = panel.hidden;
                const anchor = button.getBoundingClientRect();
                this.close();
                panel.hidden = !opening;
                button.setAttribute('aria-expanded', String(opening));
                if (name === 'zoom' && opening) {
                    // Use viewport coordinates captured once. Board resizing can
                    // move the notation panel, but must not move a dragged slider.
                    if (typeof panel.showPopover === 'function') panel.showPopover();
                    const bounds = panel.getBoundingClientRect();
                    const left = Math.max(12, Math.min(anchor.left, innerWidth - bounds.width - 12));
                    const preferredTop = anchor.top - bounds.height - 10;
                    const top = preferredTop >= 12 ? preferredTop : Math.max(12, Math.min(anchor.bottom + 10, innerHeight - bounds.height - 12));
                    panel.style.left = `${left}px`;
                    panel.style.top = `${top}px`;
                }
            };
        }
        const sound = find('[data-tool="sound"]');
        const updateSound = () => {
            sound.setAttribute('aria-pressed', String(this.preferences.sound));
            sound.setAttribute('aria-label', this.preferences.sound ? 'Выключить звук ходов' : 'Включить звук ходов');
        };
        sound.onclick = () => {
            this.preferences.sound = !this.preferences.sound;
            this.save(); updateSound();
            if (this.preferences.sound) moveSound();
            else Object.values(sounds).forEach(audio => audio.pause());
        };
        updateSound();
        const autoNext = find('[data-tool="auto-next"]');
        if (autoNext) {
            const updateAutoNext = () => {
                const enabled = !!this.preferences.autoAdvance;
                autoNext.setAttribute('aria-pressed', String(enabled));
                const label = enabled ? 'Автопереход к следующему варианту включён. Выключить' : 'Автопереход к следующему варианту выключен. Включить';
                autoNext.setAttribute('aria-label', label);
                autoNext.title = label;
                onAutoAdvanceChange(enabled);
            };
            autoNext.onclick = () => {
                this.preferences.autoAdvance = !this.preferences.autoAdvance;
                this.save();
                updateAutoNext();
            };
            updateAutoNext();
        }
        const coordinates = find('[data-option="coordinates"]');
        coordinates.checked = !!this.preferences.coordinates;
        const updateCoordinates = () => {
            board.props.style.showCoordinates = coordinates.checked;
            if (coordinates.checked) board.view.redrawBoard();
            else board.view.coordinatesGroup.replaceChildren();
        };
        coordinates.onchange = () => { this.preferences.coordinates = coordinates.checked; this.save(); updateCoordinates(); };
        if (!coordinates.checked) updateCoordinates();
        const hints = find('[data-option="hints"]');
        hints.checked = board.hintsEnabled = !!this.preferences.hints;
        hints.onchange = () => {
            board.hintsEnabled = this.preferences.hints = hints.checked;
            if (!hints.checked) board.getExtension(LegalMoveHints)?.clear();
            this.save();
        };
        const scale = find('[data-option="scale"]');
        scale.value = Math.min(120, Math.max(70, Number(this.preferences.scale) || 100));
        const updateScale = () => {
            const panel = board.context.closest('.board-panel');
            const percent = Number(scale.value);
            panel?.style.setProperty('--board-scale', `${Math.min(100, percent)}%`);
            const layout = panel?.closest('.study-layout');
            layout?.classList.toggle('is-board-expanded', percent > 100);
            const baseWidth = layout ? parseFloat(getComputedStyle(layout).getPropertyValue('--board-base-width')) || 549 : 549;
            layout?.style.setProperty('--board-column-width', `${baseWidth * Math.max(1, percent / 100)}px`);
            find('[data-scale-value]').textContent = `${scale.value}%`;
        };
        scale.oninput = () => { this.preferences.scale = Number(scale.value); this.save(); updateScale(); };
        updateScale();
        const link = find('[data-tool="analysis"]');
        const updateLink = () => {
            const fen = this.getPosition();
            link.href = fen ? `/analysis/?fen=${encodeURIComponent(fen)}` : '/analysis/';
            link.setAttribute('aria-disabled', String(!fen));
            return !!fen;
        };
        link.onclick = event => { if (!updateLink()) event.preventDefault(); };
        this.outside = event => { if (!toolbar.contains(event.target)) this.close(); };
        this.escape = event => { if (event.key === 'Escape') this.close(); };
        document.addEventListener('pointerdown', this.outside);
        document.addEventListener('keydown', this.escape);
        this.registerExtensionPoint(EXTENSION_POINT.positionChanged, () => {
            const position = board.getPosition();
            const empty = '8/8/8/8/8/8/8/8';
            if (position !== this.lastPosition && position !== empty && this.lastPosition !== empty && this.preferences.sound) {
                const kind = positionSound(this.lastPosition, position);
                if (kind) moveSound(kind);
            }
            this.lastPosition = position;
            updateLink();
        });
        this.registerExtensionPoint(EXTENSION_POINT.destroy, () => {
            document.removeEventListener('pointerdown', this.outside);
            document.removeEventListener('keydown', this.escape);
        });
        updateLink();
    }
}

export function attachBoardTools(board, getPosition, options = {}) {
    if (document.querySelector('.board-tools') && !board.getExtension(BoardTools)) board.addExtension(BoardTools, {getPosition, ...options});
}
