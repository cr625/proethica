// Keep existing pane IDs so graph navigation and old bookmarks work.
document.addEventListener('DOMContentLoaded', function () {
    const tabs = document.getElementById('reviewTabs');
    const buttons = new Map();
    for (const button of tabs.querySelectorAll('[data-bs-target]')) {
        buttons.set(button.dataset.bsTarget.slice(1), button);
    }
    buttons.set('decision-points', buttons.get('decisionpoints'));
    buttons.set('reasoning', buttons.get('decisionpoints'));

    function followLink() {
        const [view, key] = location.hash.slice(1).split('/');
        const button = buttons.get(view || 'narrative');
        if (!button) return;
        const selected = view === 'reasoning' ? 'argument-' : view === 'narrative' ? 'moment-' : '';
        const section = key && selected && document.getElementById(selected + key);
        function reveal() {
            if (!section) return;
            const proof = section.querySelector('details');
            if (proof) proof.open = true;
            section.focus({preventScroll: true});

            // Keep the tabs visible when the expanded card fits below them.
            const top = tabs.getBoundingClientRect().top;
            const bottom = section.getBoundingClientRect().bottom;
            if (top >= 0 && bottom <= window.innerHeight) return;
            const margin = parseFloat(getComputedStyle(tabs).scrollMarginTop);
            const target = bottom - top + margin <= window.innerHeight ? tabs : section;
            target.scrollIntoView({block: 'start', behavior: 'instant'});
        }
        if (button.classList.contains('active')) {
            reveal();
        } else {
            button.addEventListener('shown.bs.tab', reveal, {once: true});
            bootstrap.Tab.getOrCreateInstance(button).show();
        }
    }

    tabs.addEventListener('shown.bs.tab', event => {
        const button = event.target;
        if (buttons.get(location.hash.slice(1).split('/')[0]) === button) return;
        const pane = button.dataset.bsTarget;
        history.replaceState(history.state, '', pane === '#decisionpoints' ? '#reasoning' : pane);
    });
    window.addEventListener('hashchange', followLink);
    // A repeated link to an already-open pane does not fire hashchange.
    document.getElementById('reviewTabContent').addEventListener('click', event => {
        const link = event.target.closest('a[href^="#"]');
        if (link && link.hash === location.hash && buttons.has(link.hash.slice(1).split('/')[0])) {
            event.preventDefault();
            followLink();
        }
    });
    followLink();
});
