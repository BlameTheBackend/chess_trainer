import {Chessboard,COLOR,INPUT_EVENT_TYPE,BORDER_TYPE} from '../vendor/cm-chessboard/src/Chessboard.js';
import {BoardAnnotations} from './board-annotations.js?v=2';
import {LegalMoveHints} from './legal-move-hints.js?v=2';
import {SquareHighlights} from './square-highlights.js?v=2';
export {COLOR,INPUT_EVENT_TYPE};
export function makeBoard(color,position){return new Chessboard(document.getElementById('board'),{position,orientation:color==='black'?COLOR.black:COLOR.white,assetsUrl:'/static/vendor/cm-chessboard/assets/',style:{borderType:BORDER_TYPE.frame,pieces:{file:'pieces/standard.svg'},animationDuration:180},extensions:[{class:BoardAnnotations},{class:LegalMoveHints},{class:SquareHighlights}]});}
export function withLegalMoveHints(board,handler,getMoves){return board.getExtension(LegalMoveHints).wrap(handler,getMoves);}
export function bindFlip(board){document.getElementById('flip').onclick=()=>board.setOrientation(board.getOrientation()===COLOR.white?COLOR.black:COLOR.white);}
