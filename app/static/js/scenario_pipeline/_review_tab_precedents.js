// Chevron rotation for precedent and similar case items
document.querySelectorAll('#precedents [data-bs-toggle="collapse"][data-bs-target]').forEach(function(toggle) {
    var target = document.querySelector(toggle.dataset.bsTarget);
    if (!target) return;
    var chevron = toggle.querySelector('.precedent-chevron, .similar-chevron');
    if (!chevron) return;
    target.addEventListener('show.bs.collapse', function() {
        chevron.classList.replace('bi-chevron-right', 'bi-chevron-down');
    });
    target.addEventListener('hide.bs.collapse', function() {
        chevron.classList.replace('bi-chevron-down', 'bi-chevron-right');
    });
});
