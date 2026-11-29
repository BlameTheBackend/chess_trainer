export class PendingVariants {
    constructor(container) {
        this.container = container;
        this.list = container.querySelector('#pending-list');
        this.empty = container.querySelector('#pending-empty');
        this.groups = new Map();
        this.entries = new Map();
        this.groupIds = new Set();
        this.count = 0;
        const toggle = document.getElementById('pending-toggle');
        const close = document.getElementById('pending-close');
        const backdrop = document.getElementById('pending-backdrop');
        const mobile = matchMedia('(max-width:1279px)');
        const setOpen = (open, restoreFocus = false) => {
            open = open && mobile.matches;
            document.body.classList.toggle('is-pending-open', open);
            toggle?.setAttribute('aria-expanded', String(open));
            if (backdrop) backdrop.hidden = !open;
            container.inert = mobile.matches && !open;
            container.setAttribute('aria-hidden', String(container.inert));
            if (open) close?.focus({preventScroll:true});
            else if (restoreFocus && mobile.matches) toggle?.focus({preventScroll:true});
        };
        if (toggle) toggle.onclick = () => setOpen(!document.body.classList.contains('is-pending-open'));
        if (close) close.onclick = () => setOpen(false, true);
        if (backdrop) backdrop.onclick = () => setOpen(false, true);
        document.addEventListener('keydown', event => {
            if (event.key === 'Escape' && document.body.classList.contains('is-pending-open')) setOpen(false, true);
        });
        mobile.addEventListener('change', () => setOpen(false));
        setOpen(false);
    }

    updateEmpty() {
        this.empty.hidden = this.count > 0 || this.entries.size > 0;
    }

    render(data) {
        if (!data) return;
        this.count = data.count;
        this.container.querySelector('#pending-scope').textContent = data.scope === 'all' ? 'ВАРИАНТЫ ВСЕХ КУРСОВ' : data.scope === 'chapter' ? 'ВАРИАНТЫ ГЛАВЫ' : 'ВАРИАНТЫ КУРСА';
        this.container.querySelector('#pending-title').textContent = data.title;
        this.container.querySelector('#pending-count').textContent = `Осталось: ${data.count}`;
        const wanted = new Set(data.chapters.flatMap(chapter => chapter.variants.map(variant => variant.id)));
        this.groupIds = new Set(data.chapters.map(chapter => chapter.id));
        for (const [id, entry] of this.entries) {
            if (wanted.has(id) || entry.removing) continue;
            entry.removing = true;
            entry.element.classList.add('is-leaving');
            const duration = matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 360;
            entry.timer = setTimeout(() => {
                entry.element.remove();
                this.entries.delete(id);
                const group = this.groups.get(entry.chapterId);
                if (group && !this.groupIds.has(entry.chapterId) && !group.items.childElementCount) {
                    group.element.remove();
                    this.groups.delete(entry.chapterId);
                }
                this.updateEmpty();
            }, duration);
        }
        for (const [index, chapter] of data.chapters.entries()) {
            let group = this.groups.get(chapter.id);
            if (!group) {
                const element = document.createElement('section');
                element.className = 'pending-chapter';
                element.dataset.chapterId = chapter.id;
                const heading = document.createElement('h3');
                const items = document.createElement('div');
                items.className = 'pending-items';
                element.append(heading, items);
                group = {element, heading, items};
                this.groups.set(chapter.id, group);
            }
            group.heading.textContent = data.scope === 'all' ? `${chapter.repertoire__title} · ${chapter.title}` : chapter.title;
            group.heading.hidden = data.scope === 'chapter';
            if (group.element.parentNode !== this.list) {
                const next = data.chapters.slice(index + 1).map(chapter => this.groups.get(chapter.id)?.element)
                    .find(element => element?.parentNode === this.list);
                this.list.insertBefore(group.element, next || null);
            }
            for (const [row, variant] of chapter.variants.entries()) {
                let entry = this.entries.get(variant.id);
                if (!entry) {
                    const element = document.createElement('div');
                    element.className = 'pending-variant';
                    element.dataset.variantId = variant.id;
                    const inner = document.createElement('div');
                    inner.className = 'pending-variant-inner';
                    const link = document.createElement('a');
                    link.className = 'pending-variant-link';
                    const number = document.createElement('span');
                    number.className = 'pending-number';
                    const text = document.createElement('span');
                    const title = document.createElement('strong'), status = document.createElement('small');
                    text.append(title, status);
                    link.append(number, text);
                    inner.append(link);
                    element.append(inner);
                    entry = {element, link, number, title, status, chapterId: chapter.id};
                    this.entries.set(variant.id, entry);
                }
                if (entry.removing) {
                    clearTimeout(entry.timer);
                    entry.removing = false;
                    entry.element.classList.remove('is-leaving');
                }
                entry.link.href = variant.url;
                entry.number.textContent = String(variant.number).padStart(2, '0');
                entry.title.textContent = variant.title;
                entry.status.textContent = variant.current ? 'Сейчас' : variant.status === 'information' ? 'Прочитать' : variant.status === 'new' ? 'Не изучен' : 'К повторению';
                if (variant.current) entry.link.setAttribute('aria-current', 'step');
                else entry.link.removeAttribute('aria-current');
                if (entry.element.parentNode !== group.items) {
                    const next = chapter.variants.slice(row + 1).map(variant => this.entries.get(variant.id)?.element)
                        .find(element => element?.parentNode === group.items);
                    group.items.insertBefore(entry.element, next || null);
                }
            }
        }
        this.updateEmpty();
    }
}
