import {Extension, EXTENSION_POINT} from '../vendor/cm-chessboard/src/model/Extension.js';

const SVG = 'http://www.w3.org/2000/svg';
const OPACITY = [0.9, 0.65, 0.45, 0.3, 0.2];

export class EngineArrows extends Extension {
    constructor(board) {
        super(board);
        this.lines = [];
        this.visible = true;
        this.layer = document.createElementNS(SVG, 'g');
        this.layer.setAttribute('class', 'engine-arrow-layer');
        // Keep engine suggestions underneath the user's right-button drawings.
        board.view.markersTopLayer.prepend(this.layer);
        this.registerExtensionPoint(EXTENSION_POINT.afterRedrawBoard, () => this.render());
        this.registerExtensionPoint(EXTENSION_POINT.boardChanged, () => this.render());
        this.registerExtensionPoint(EXTENSION_POINT.positionChanged, () => this.setLines([]));
        this.registerExtensionPoint(EXTENSION_POINT.destroy, () => this.layer.remove());
    }

    setVisible(visible) {
        this.visible = visible;
        this.render();
    }

    setLines(lines) {
        const next = lines.filter(line => /^[a-h][1-8][a-h][1-8][qrbn]?$/.test(line.moves[0] || ''))
            .map(line => ({rank: line.rank, move: line.moves[0]}));
        if (JSON.stringify(next) === JSON.stringify(this.lines)) return;
        this.lines = next;
        this.render();
    }

    render() {
        this.layer.replaceChildren();
        if (!this.visible) return;
        const view = this.chessboard.view;
        const size = Math.min(view.squareWidth, view.squareHeight);
        // Paint the best line last, so it stays visible where arrows overlap.
        for (const {rank, move} of [...this.lines].sort((a, b) => b.rank - a.rank)) {
            const from = view.squareToPoint(move.slice(0, 2));
            const to = view.squareToPoint(move.slice(2, 4));
            const x1 = from.x + view.squareWidth / 2, y1 = from.y + view.squareHeight / 2;
            const x2 = to.x + view.squareWidth / 2, y2 = to.y + view.squareHeight / 2;
            const length = Math.hypot(x2 - x1, y2 - y1);
            if (!length) continue;
            const ux = (x2 - x1) / length, uy = (y2 - y1) / length;
            const width = size * Math.max(0.085, 0.18 - (rank - 1) * 0.022);
            const headLength = size * 0.34;
            const bx = x2 - ux * headLength, by = y2 - uy * headLength;
            const halfHead = width * 1.1;
            const group = document.createElementNS(SVG, 'g');
            group.setAttribute('class', 'engine-arrow');
            group.setAttribute('data-rank', rank);
            group.setAttribute('data-arrow', move.slice(0, 4));
            group.setAttribute('opacity', OPACITY[rank - 1] ?? 0.15);
            const shaft = document.createElementNS(SVG, 'line');
            for (const [name, value] of Object.entries({x1, y1, x2: bx, y2: by, 'stroke-width': width})) {
                shaft.setAttribute(name, value);
            }
            shaft.setAttribute('stroke-linecap', 'round');
            const head = document.createElementNS(SVG, 'polygon');
            head.setAttribute('points', `${x2},${y2} ${bx - uy * halfHead},${by + ux * halfHead} ${bx + uy * halfHead},${by - ux * halfHead}`);
            group.append(shaft, head);
            this.layer.append(group);
        }
    }
}
