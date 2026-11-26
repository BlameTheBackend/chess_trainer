import {Extension, EXTENSION_POINT} from '../vendor/cm-chessboard/src/model/Extension.js';
import {INPUT_EVENT_TYPE} from '../vendor/cm-chessboard/src/Chessboard.js';

const DOT = {class: 'legal-move-dot', slice: 'markerDot', position: 'above'};

export class LegalMoveHints extends Extension {
    constructor(board) {
        super(board);
        this.registerExtensionPoint(EXTENSION_POINT.positionChanged, () => this.clear());
        this.registerExtensionPoint(EXTENSION_POINT.moveInputToggled, () => this.clear());
    }

    clear() {
        this.chessboard.removeMarkers(DOT);
    }

    wrap(handler, getMoves) {
        return event => {
            const accepted = handler(event);
            if (event.type === INPUT_EVENT_TYPE.moveInputStarted) {
                this.clear();
                if (accepted && this.chessboard.hintsEnabled !== false) {
                    const targets = new Set(getMoves().filter(move => move.slice(0, 2) === event.squareFrom)
                        .map(move => move.slice(2, 4)));
                    for (const square of targets) this.chessboard.addMarker(DOT, square);
                }
            } else if ([INPUT_EVENT_TYPE.validateMoveInput, INPUT_EVENT_TYPE.moveInputCanceled,
                INPUT_EVENT_TYPE.moveInputFinished].includes(event.type)) {
                this.clear();
            }
            return accepted;
        };
    }
}
