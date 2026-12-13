// Messages remain visible until dismissed, including when JavaScript is disabled.
document.querySelectorAll('.notice-dismiss').forEach((button) => {
    button.hidden = false;
    button.addEventListener('click', () => {
        const notice = button.closest('.notice');
        const next = document.querySelector('main h2, main a, main button');
        if (next) {
            if (!next.matches('a, button')) next.setAttribute('tabindex', '-1');
            next.focus();
        }
        notice.remove();
    });
});
