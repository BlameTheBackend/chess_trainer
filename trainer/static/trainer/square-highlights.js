import {Extension, EXTENSION_POINT} from '../vendor/cm-chessboard/src/model/Extension.js';
import {INPUT_EVENT_TYPE} from '../vendor/cm-chessboard/src/Chessboard.js';
import {Chess} from '../vendor/chess-js/chess.js';

export class SquareHighlights extends Extension {
    constructor(board) {
        super(board);
        this.move = null;
        this.selected = null;
        this.checkedSquares = new Set();
        board.setLastMove = move => {
            this.move = /^[a-h][1-8][a-h][1-8][qrbn]?$/.test(move || '') ? move : null;
            this.selected = null;
            this.render();
        };
        this.registerExtensionPoint(EXTENSION_POINT.positionChanged, () => {
            this.move = this.selected = null;
            this.updateCheck();
            this.render();
        });
        this.registerExtensionPoint(EXTENSION_POINT.afterRedrawBoard, () => this.render());
        this.registerExtensionPoint(EXTENSION_POINT.boardChanged, () => this.render());
        this.registerExtensionPoint(EXTENSION_POINT.moveInput, event => {
            if (event.type === INPUT_EVENT_TYPE.moveInputStarted) {
                this.selected = event.moveInputCallbackResult ? event.squareFrom : null;
            } else if ([INPUT_EVENT_TYPE.validateMoveInput, INPUT_EVENT_TYPE.moveInputCanceled,
                INPUT_EVENT_TYPE.moveInputFinished].includes(event.type)) {
                this.selected = null;
                if (event.type === INPUT_EVENT_TYPE.moveInputFinished && event.legalMove) {
                    this.move = event.squareFrom + event.squareTo;
                }
            } else return;
            this.render();
        });
        this.registerExtensionPoint(EXTENSION_POINT.destroy, () => { delete board.setLastMove; });
        this.updateCheck();
        this.render();
    }

    updateCheck() {
        this.checkedSquares.clear();
        try {
            // The board stores piece placement only. Check both kings rather
            // than assuming a side to move, including on navigation/undo.
            const game = new Chess(`${this.chessboard.getPosition()} w - - 0 1`);
            for (const rank of game.board()) {
                for (const piece of rank) {
                    if (piece?.type === 'k' && game.isAttacked(piece.square, piece.color === 'w' ? 'b' : 'w')) {
                        this.checkedSquares.add(piece.square);
                    }
                }
            }
        } catch { /* Empty boards on pause and incomplete setups have no check. */ }
    }

    render() {
        const from = this.move?.slice(0, 2), to = this.move?.slice(2, 4);
        for (const element of this.chessboard.context.querySelectorAll('.board .square[data-square]')) {
            const square = element.getAttribute('data-square');
            element.classList.toggle('last-move-from', square === from);
            element.classList.toggle('last-move-to', square === to);
            element.classList.toggle('selected-square', square === this.selected);
            element.classList.toggle('king-in-check', this.checkedSquares.has(square));
        }
    }
}
