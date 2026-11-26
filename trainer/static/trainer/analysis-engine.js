export const MAX_ANALYSIS_DEPTH = 20;

export function parseEngineInfo(text) {
    const depth = text.match(/\bdepth (\d+)/);
    const score = text.match(/\bscore (cp|mate) (-?\d+)/);
    const pv = text.match(/\bpv ((?:[a-h][1-8][a-h][1-8][qrbn]?\s*)+)$/);
    if (!text.startsWith('info ') || !depth || !score || !pv) return null;
    return {depth: Number(depth[1]), rank: Number(text.match(/\bmultipv (\d+)/)?.[1] || 1),
        scoreType: score[1], score: Number(score[2]), moves: pv[1].trim().split(/\s+/),
        bound: text.includes('lowerbound') ? 'lower' : text.includes('upperbound') ? 'upper' : null};
}

export class AnalysisEngine {
    constructor({url, onInfo, onStatus, workerFactory = url => new Worker(url), progress = true}) {
        Object.assign(this, {url, onInfo, onStatus, workerFactory, progress});
        this.enabled = false;
        this.desired = null;
        this.serial = 0;
        this.worker = null;
        this.ready = this.running = this.stopping = false;
    }

    setPosition(fen, lines) {
        this.desired = {fen, lines, serial: ++this.serial};
        if (!this.enabled || !this.ready) return;
        if (this.running) {
            if (!this.stopping) { this.stopping = true; this.worker.postMessage('stop'); }
        } else this.search();
    }

    enable() {
        if (this.enabled) return;
        this.enabled = true;
        this.onStatus('loading', 'Загрузка Stockfish 19…');
        try {
            const worker = this.worker = this.workerFactory(this.url);
            worker.onmessage = event => {
                if (worker !== this.worker) return;
                for (const text of String(event.data).split('\n')) this.receive(text.trim());
            };
            worker.onerror = () => { if (worker === this.worker) this.fail(); };
            worker.onmessageerror = () => { if (worker === this.worker) this.fail(); };
            if (this.progress && typeof MessageChannel !== 'undefined') {
                this.channel = new MessageChannel();
                this.channel.port1.onmessage = event => {
                    if (!this.ready && this.enabled) this.onStatus('loading', `Загрузка Stockfish 19… ${Math.round(event.data.percent * 100)}%`);
                };
                worker.postMessage({progressPort: this.channel.port2}, [this.channel.port2]);
            }
            this.timeout = setTimeout(() => this.fail(), 120000);
            worker.postMessage('uci');
        } catch { this.fail(); }
    }

    receive(text) {
        if (text === 'uciok') {
            this.worker.postMessage('setoption name Hash value 64');
            this.worker.postMessage('isready');
        } else if (text === 'readyok') {
            clearTimeout(this.timeout);
            this.ready = true;
            this.search();
        } else if (text.startsWith('bestmove ')) {
            const changed = this.active?.serial !== this.desired?.serial;
            this.running = this.stopping = false;
            if (changed) this.search();
            else this.onStatus('ready', 'Расчёт завершён');
        } else if (this.running && !this.stopping && this.active?.serial === this.desired?.serial) {
            const info = parseEngineInfo(text);
            if (info && info.depth <= MAX_ANALYSIS_DEPTH && info.rank <= this.active.lines) this.onInfo({...info, fen: this.active.fen});
        }
    }

    search() {
        if (!this.enabled || !this.ready || !this.desired) return;
        this.active = this.desired;
        this.running = true;
        this.stopping = false;
        this.worker.postMessage(`setoption name MultiPV value ${this.active.lines}`);
        this.worker.postMessage(`position fen ${this.active.fen}`);
        this.worker.postMessage(`go depth ${MAX_ANALYSIS_DEPTH}`);
        this.onStatus('searching', 'Анализируем позицию');
    }

    disable() {
        this.enabled = false;
        clearTimeout(this.timeout);
        this.worker?.terminate();
        this.worker = null;
        this.channel?.port1.close();
        this.channel?.port2.close();
        this.channel = null;
        this.ready = this.running = this.stopping = false;
        this.onStatus('off', 'Движок выключен');
    }

    fail() {
        this.disable();
        this.onStatus('error', 'Не удалось загрузить движок. Попробуйте включить его снова.');
    }
}
