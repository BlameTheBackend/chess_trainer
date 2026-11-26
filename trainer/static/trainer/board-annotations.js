import {Extension, EXTENSION_POINT} from '../vendor/cm-chessboard/src/model/Extension.js';
import {Arrows} from '../vendor/cm-chessboard/src/extensions/arrows/Arrows.js';
import {Markers} from '../vendor/cm-chessboard/src/extensions/markers/Markers.js';

const ARROW = {class: 'annotation-arrow'};
const CIRCLE = {class: 'annotation-circle', slice: 'markerCircle', position: 'above'};

export class BoardAnnotations extends Extension {
    constructor(board) {
        super(board);
        if (!board.getExtension(Arrows)) board.addExtension(Arrows);
        if (!board.getExtension(Markers)) board.addExtension(Markers, {autoMarkers: null});
        this.previewArrow = {...ARROW};
        this.previewCircle = {...CIRCLE};
        this.drag = null;

        this.down = event => {
            if (event.button === 0) {
                this.clear();
                return; // Allow the normal left-button chess move to proceed.
            }
            if (event.button !== 2) return;
            const square = this.squareAt(event);
            if (!square) return;
            event.preventDefault();
            event.stopPropagation();
            this.drag = {from: square, to: square};
            this.drawPreview();
        };
        this.move = event => {
            if (!this.drag) return;
            if (!(event.buttons & 2)) {
                this.finish();
                return;
            }
            const square = this.squareAt(event);
            if (!square || square === this.drag.to) return;
            this.drag.to = square;
            this.drawPreview();
        };
        this.up = event => {
            if (event.button !== 2 || !this.drag) return;
            this.drag.to = this.squareAt(event) || this.drag.to;
            this.finish();
        };
        this.menu = event => event.preventDefault();
        this.blur = () => this.finish();

        board.context.addEventListener('mousedown', this.down, true);
        board.context.addEventListener('contextmenu', this.menu);
        // Document listeners also handle dragging or releasing outside the board.
        document.addEventListener('mousemove', this.move);
        document.addEventListener('mouseup', this.up);
        window.addEventListener('blur', this.blur);
        board.clearAnnotations = () => this.clear();
        this.registerExtensionPoint(EXTENSION_POINT.positionChanged, () => this.clear());
        this.registerExtensionPoint(EXTENSION_POINT.destroy, () => {
            board.context.removeEventListener('mousedown', this.down, true);
            board.context.removeEventListener('contextmenu', this.menu);
            document.removeEventListener('mousemove', this.move);
            document.removeEventListener('mouseup', this.up);
            window.removeEventListener('blur', this.blur);
            delete board.clearAnnotations;
        });
    }

    squareAt(event) {
        const element = document.elementFromPoint(event.clientX, event.clientY);
        if (!element || !this.chessboard.context.contains(element)) return null;
        return element.closest('[data-square]')?.getAttribute('data-square') || null;
    }

    removePreview() {
        this.chessboard.removeArrows(this.previewArrow);
        this.chessboard.removeMarkers(this.previewCircle);
    }

    drawPreview() {
        this.removePreview();
        const {from, to} = this.drag;
        if (from === to) this.chessboard.addMarker(this.previewCircle, from);
        else this.chessboard.addArrow(this.previewArrow, from, to);
    }

    finish() {
        if (!this.drag) return;
        const {from, to} = this.drag;
        this.drag = null;
        this.removePreview();
        const board = this.chessboard;
        if (from === to) {
            if (!board.getMarkers(CIRCLE, from).length) board.addMarker(CIRCLE, from);
        } else if (!board.getArrows(ARROW, from, to).length) {
            board.addArrow(ARROW, from, to);
        }
    }

    clear() {
        this.drag = null;
        this.removePreview();
        this.chessboard.removeArrows(ARROW);
        this.chessboard.removeMarkers(CIRCLE);
    }
}
