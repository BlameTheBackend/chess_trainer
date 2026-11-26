import test from 'node:test';
import assert from 'node:assert/strict';
import {AnalysisEngine, MAX_ANALYSIS_DEPTH, parseEngineInfo} from '../trainer/static/trainer/analysis-engine.js';
import {Chess} from '../trainer/static/vendor/chess-js/chess.js';

test('UCI info parses MultiPV, centipawns, mate and bound scores', () => {
    const info = parseEngineInfo('info depth 18 seldepth 23 multipv 2 score cp -35 lowerbound nodes 123 pv e7e5 g1f3 b8c6');
    assert.equal(info.depth, 18);
    assert.equal(info.rank, 2);
    assert.equal(info.score, -35);
    assert.equal(info.bound, 'lower');
    assert.deepEqual(info.moves, ['e7e5', 'g1f3', 'b8c6']);
    assert.equal(parseEngineInfo('info depth 12 score mate -3 pv a7a8q').scoreType, 'mate');
    assert.equal(parseEngineInfo('info depth 4 nodes 1234'), null);
    assert.equal(parseEngineInfo('bestmove e2e4'), null);
});

class FakeWorker {
    constructor() { this.commands = []; }
    postMessage(command) { this.commands.push(command); }
    emit(text) { this.onmessage({data: text}); }
    terminate() { this.terminated = true; }
}

test('position changes wait for bestmove and discard stale analysis', () => {
    const worker = new FakeWorker();
    const output = [];
    const engine = new AnalysisEngine({url: 'test', onInfo: row => output.push(row), onStatus() {},
        workerFactory: () => worker, progress: false});
    try {
        engine.setPosition('first w - - 0 1', 3);
        assert.equal(worker.commands.length, 0);
        engine.enable();
        worker.emit('uciok'); worker.emit('readyok');
        assert.equal(MAX_ANALYSIS_DEPTH, 20);
        assert.ok(worker.commands.includes('go depth 20'));
        assert.ok(!worker.commands.includes('go infinite'));
        assert.ok(worker.commands.includes('setoption name MultiPV value 3'));
        worker.emit('info depth 1 multipv 1 score cp 12 pv e2e4');
        assert.equal(output.length, 1);
        engine.setPosition('second b - - 0 1', 2);
        engine.setPosition('latest w - - 1 2', 5);
        assert.equal(worker.commands.filter(command => command === 'stop').length, 1);
        worker.emit('info depth 2 multipv 1 score cp 20 pv e2e4');
        assert.equal(output.length, 1);
        assert.ok(!worker.commands.includes('position fen second b - - 0 1'));
        worker.emit('bestmove e2e4');
        assert.ok(worker.commands.includes('position fen latest w - - 1 2'));
        assert.ok(worker.commands.includes('setoption name MultiPV value 5'));
        worker.emit('info depth 1 multipv 5 score cp 1 pv g1f3');
        assert.equal(output.at(-1).fen, 'latest w - - 1 2');
        const count = output.length;
        worker.emit('info depth 21 multipv 1 score cp 3 pv g1f3');
        assert.equal(output.length, count);
    } finally { engine.disable(); }
    assert.equal(worker.terminated, true);
});

test('disabled or replaced workers cannot publish or shut down the new engine', () => {
    const workers = [], output = [];
    const engine = new AnalysisEngine({url: 'test', onInfo: row => output.push(row), onStatus() {},
        workerFactory: () => { const worker = new FakeWorker(); workers.push(worker); return worker; }, progress: false});
    try {
        engine.setPosition('first w - - 0 1', 1);
        engine.enable(); engine.disable(); engine.enable();
        workers[0].emit('readyok'); workers[0].onerror();
        assert.equal(engine.enabled, true);
        assert.equal(output.length, 0);
        workers[1].emit('uciok'); workers[1].emit('readyok');
        assert.equal(engine.ready, true);
    } finally { engine.disable(); }
});

test('legal chess moves support castling, en passant and underpromotion', () => {
    const castle = new Chess('r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1');
    assert.equal(castle.move({from: 'e1', to: 'g1'}).san, 'O-O');
    const ep = new Chess('7k/8/8/3pP3/8/8/8/7K w - d6 0 1');
    assert.equal(ep.move({from: 'e5', to: 'd6'}).captured, 'p');
    const promotion = new Chess('7k/P7/8/8/8/8/8/7K w - - 0 1');
    assert.equal(promotion.move({from: 'a7', to: 'a8', promotion: 'n'}).promotion, 'n');
});
