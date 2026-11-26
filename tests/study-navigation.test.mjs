import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import test from 'node:test';

const source = fs.readFileSync(new URL('../trainer/static/trainer/study.js', import.meta.url), 'utf8')
    .replace(/^import .*;\r?\n/gm, '');

function mount(nodes) {
    class Element {
        constructor() {
            this.children = []; this.dataset = {}; this.attrs = {};
            this.offsetTop = 0; this.offsetHeight = 24; this.scrollTop = 0; this.clientHeight = 340;
            this.classList = {toggle() {}};
        }
        append(...items) { this.children.push(...items); }
        setAttribute(key, value) { this.attrs[key] = value; }
        removeAttribute(key) { delete this.attrs[key]; }
        closest() { return this.editing ? this : null; }
        querySelectorAll() { return this.children; }
    }
    const elements = Object.fromEntries(['chapters-data', 'moves', 'prev', 'next', 'first', 'last', 'board', 'comment', 'move-label']
        .map(id => [id, new Element()]));
    elements['chapters-data'].textContent = JSON.stringify([{nodes}]);
    elements.board.dataset.color = 'white';
    const renderedButtons = nodes.filter(n => n.parent).map(node => {
        const button = new Element();
        button.dataset.nodeId = String(node.id);
        button.textContent = node.san;
        return button;
    });
    elements.moves.children = renderedButtons;
    let handler, position, renders = 0;
    vm.runInNewContext(source, {
        Element,
        document: {
            getElementById: id => elements[id],
            createElement: () => new Element(),
            createTextNode: textContent => ({textContent}),
            addEventListener: (_, fn) => { handler = fn; },
        },
        makeBoard: (_, fen) => { position = fen; return {setPosition: fen => { position = fen; renders++; }}; },
        bindFlip() {},
        attachBoardTools() {},
    });
    return {
        elements,
        position: () => position,
        renders: () => renders,
        key(key, options = {}) {
            const event = {key, target: new Element(), preventDefault() { this.prevented = true; }, ...options};
            handler(event);
            return event;
        },
        editing: () => Object.assign(new Element(), {editing: true}),
    };
}

const line = [
    {id: 1, parent: null, depth: 0, fen: 'root w - - 0 1', san: ''},
    {id: 2, parent: 1, depth: 1, fen: 'after-e4 b - - 0 1', san: 'e4'},
    {id: 3, parent: 2, depth: 2, fen: 'after-e5 w - - 0 2', san: 'e5'},
    {id: 4, parent: 3, depth: 3, fen: 'after-Nf3 b - - 1 2', san: 'Nf3'},
];

test('arrow keys, clickable notation, boundaries and first/last controls stay in sync', () => {
    const app = mount([line[3], line[0], line[2], line[1]]);
    assert.equal(app.position(), line[0].fen);
    assert.equal(app.elements.prev.disabled, true);
    assert.equal(app.key('ArrowRight').prevented, true);
    assert.equal(app.position(), line[1].fen);
    app.key('ArrowUp');
    assert.equal(app.position(), line[3].fen);
    assert.equal(app.elements.next.disabled, true);
    assert.equal(app.elements.last.disabled, true);
    const endRenders = app.renders();
    app.key('ArrowRight');
    app.elements.next.onclick();
    app.elements.last.onclick();
    assert.equal(app.position(), line[3].fen);
    assert.equal(app.renders(), endRenders);
    app.key('ArrowLeft');
    assert.equal(app.position(), line[2].fen);
    app.elements.first.onclick();
    assert.equal(app.position(), line[0].fen);
    app.elements.next.onclick();
    assert.equal(app.elements['move-label'].textContent, '1 / 3');
    const e5 = app.elements.moves.children.find(button => button.textContent === 'e5');
    e5.onclick();
    assert.equal(app.position(), line[2].fen);
    assert.equal(e5.attrs['aria-current'], 'step');
    app.key('ArrowDown');
    assert.equal(app.position(), line[0].fen);
    assert.equal(app.elements.last.disabled, false);
    app.elements.last.onclick();
    assert.equal(app.position(), line[3].fen);
    assert.equal(app.elements.last.disabled, true);
});

test('typing fields and modified arrows do not navigate', () => {
    const app = mount(line);
    assert.equal(app.key('ArrowRight', {target: app.editing()}).prevented, undefined);
    app.key('ArrowRight', {ctrlKey: true});
    assert.equal(app.position(), line[0].fen);
});

test('a lesson with only introduction text still shows its board', () => {
    const app = mount([
        {...line[0], fen: 'root b - - 0 24'},
    ]);
    assert.equal(app.elements.moves.children.length, 0);
    assert.equal(app.elements.next.disabled, true);
    assert.equal(app.elements.last.disabled, true);
    app.key('ArrowUp');
    assert.equal(app.position(), 'root b - - 0 24');
});
