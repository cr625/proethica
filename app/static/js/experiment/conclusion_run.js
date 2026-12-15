const runForm = document.getElementById('run-predictions');
if (runForm) {
    runForm.addEventListener('submit', () => {
        runForm.querySelector('button[type="submit"]').disabled = true;
        document.getElementById('run-status').textContent = 'Generating predictions…';
    });
}
