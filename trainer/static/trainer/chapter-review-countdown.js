const panel = document.getElementById('chapter-review-wait');
if (panel) {
    const output = document.getElementById('review-countdown');
    const initial = Date.parse(panel.dataset.nextReview) - Date.parse(panel.dataset.serverNow);
    const started = performance.now();
    let interval;
    const update = () => {
        const left = Math.max(0, Math.ceil((initial - (performance.now() - started)) / 1000));
        if (!left) {
            document.getElementById('review-wait-title').textContent = 'Пришло время повторить';
            output.textContent = 'Варианты готовы к повторению';
            document.getElementById('review-ready-link').hidden = false;
            clearInterval(interval);
            return;
        }
        const days = Math.floor(left / 86400), hours = Math.floor(left % 86400 / 3600);
        const minutes = Math.floor(left % 3600 / 60), seconds = left % 60;
        output.textContent = `${days ? `${days} д ` : ''}${hours ? `${hours} ч ` : ''}${minutes} мин ${seconds} с`;
    };
    interval = setInterval(update, 1000);
    update();
}
