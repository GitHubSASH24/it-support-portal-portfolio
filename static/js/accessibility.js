(() => {
    const settings = document.querySelector('[data-display-settings]');
    if (!settings) return;
    const root = document.documentElement;
    const scale = document.querySelector('#portal-scale');
    const contrast = document.querySelector('#portal-contrast');
    const read = document.querySelector('#portal-read');
    const stop = document.querySelector('#portal-stop');
    const status = document.querySelector('#portal-speech-status');
    const sizes = ['100', '115', '130', '150'];
    const speech = window.speechSynthesis;
    let reading = false;

    function storage(key, value) {
        try {
            if (value === undefined) return localStorage.getItem(key);
            localStorage.setItem(key, value);
        } catch (_) { /* Controls still work without persistence. */ }
    }
    const saved = storage('portal.text-size');
    scale.value = sizes.includes(saved) ? saved : '100';
    contrast.checked = storage('portal.high-contrast') === 'true';
    function apply() {
        root.dataset.textSize = scale.value;
        root.dataset.highContrast = String(contrast.checked);
    }
    apply();
    scale.addEventListener('change', () => { apply(); storage('portal.text-size', scale.value); });
    contrast.addEventListener('change', () => { apply(); storage('portal.high-contrast', String(contrast.checked)); });
    settings.hidden = false;
    settings.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            settings.open = false;
            settings.querySelector('summary').focus();
        }
    });

    function finish(message) {
        reading = false;
        stop.disabled = true;
        read.disabled = false;
        status.textContent = message;
    }
    if (!speech || typeof SpeechSynthesisUtterance !== 'function') {
        read.disabled = true;
        status.textContent = 'Read aloud is unavailable in this browser.';
        return;
    }
    read.addEventListener('click', () => {
        const voices = speech.getVoices().filter(voice => voice.localService && /^en(?:-|$)/i.test(voice.lang));
        const voice = voices.find(item => item.default) || voices[0];
        if (!voice) {
            status.textContent = 'Read aloud requires an English speech voice installed on this device.';
            return;
        }
        const main = document.querySelector('main');
        const lines = Array.from(main.querySelectorAll('h1,h2,h3,h4,p,li,dt,dd,th,td'))
            .filter(node => !node.closest('form,[hidden]') && node.getClientRects().length &&
                !node.querySelector('h1,h2,h3,h4,p,li,dt,dd,th,td'))
            .map(node => node.innerText.trim()).filter(Boolean);
        const chunks = lines.flatMap(line => line.match(/.{1,220}(?:\s|$)|\S{1,220}/g) || []);
        if (!chunks.length) {
            status.textContent = 'There is no readable page content.';
            return;
        }
        reading = true;
        read.disabled = true;
        stop.disabled = false;
        status.textContent = 'Reading page.';
        let index = 0;
        function next() {
            if (!reading) return;
            if (index >= chunks.length) return finish('Finished reading.');
            const utterance = new SpeechSynthesisUtterance(chunks[index++]);
            utterance.voice = voice;
            utterance.lang = voice.lang;
            utterance.onend = next;
            utterance.onerror = () => { if (reading) finish('Unable to continue reading.'); };
            speech.speak(utterance);
        }
        next();
    });
    stop.addEventListener('click', () => { finish('Reading stopped.'); speech.cancel(); });
    window.addEventListener('pagehide', () => { reading = false; speech.cancel(); });
})();
