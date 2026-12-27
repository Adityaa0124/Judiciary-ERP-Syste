// Judiciary ERP — Lightweight UI Interactions

document.addEventListener('DOMContentLoaded', () => {
    // 1. Dark mode persistence
    const savedTheme = localStorage.getItem('erp_theme');
    if (savedTheme === 'dark') document.body.classList.add('dark-mode');

    // 2. Auto-dismiss toast notifications after 4.5s
    document.querySelectorAll('.toast').forEach((toast) => {
        setTimeout(() => {
            toast.style.opacity = '0';
            setTimeout(() => toast.remove(), 250);
        }, 4500);
    });

    // 3. Disable submit buttons on POST to prevent accidental double-clicks
    document.querySelectorAll('form[method="POST"], form[method="post"]').forEach((form) => {
        form.addEventListener('submit', () => {
            const btn = form.querySelector('button[type="submit"]');
            if (btn && !btn.dataset.noLock) {
                btn.disabled = true;
                btn.dataset.origText = btn.textContent;
                btn.textContent = 'Saving...';
            }
        });
    });

    // 4. Drag-and-drop highlight for file upload zones
    document.querySelectorAll('.dropzone').forEach((zone) => {
        const input = zone.querySelector('input[type="file"]');
        const label = zone.querySelector('.dropzone-label');
        if (!input) return;

        zone.addEventListener('click', (e) => {
            if (e.target !== input) input.click();
        });
        input.addEventListener('change', () => {
            if (label && input.files.length) label.textContent = input.files[0].name;
        });
        zone.addEventListener('dragover', (e) => { e.preventDefault(); zone.classList.add('dragover'); });
        zone.addEventListener('dragleave', () => zone.classList.remove('dragover'));
        zone.addEventListener('drop', (e) => {
            e.preventDefault();
            zone.classList.remove('dragover');
            if (e.dataTransfer.files.length) {
                input.files = e.dataTransfer.files;
                if (label) label.textContent = e.dataTransfer.files[0].name;
            }
        });
    });
});

function toggleTheme() {
    document.body.classList.toggle('dark-mode');
    localStorage.setItem('erp_theme', document.body.classList.contains('dark-mode') ? 'dark' : 'light');
}

function toggleSidebar() {
    const sb = document.getElementById('sidebar');
    if (sb) sb.classList.toggle('open');
}

function openModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.add('open');
}

function closeModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.remove('open');
}

function switchTab(group, tabName, btn) {
    document.querySelectorAll(`[data-tab-group="${group}"].tab-panel`).forEach((p) => {
        p.classList.toggle('active', p.dataset.tab === tabName);
    });
    if (btn && btn.parentElement) {
        btn.parentElement.querySelectorAll('.tab-btn').forEach((b) => b.classList.remove('active'));
        btn.classList.add('active');
    }
}

function togglePassword(inputId, btn) {
    const input = document.getElementById(inputId);
    if (!input) return;
    if (input.type === 'password') {
        input.type = 'text';
        btn.textContent = 'Hide';
    } else {
        input.type = 'password';
        btn.textContent = 'Show';
    }
}

function copyText(text, btn) {
    if (!navigator.clipboard) return;
    navigator.clipboard.writeText(text).then(() => {
        const orig = btn.textContent;
        btn.textContent = 'Copied';
        setTimeout(() => { btn.textContent = orig; }, 1200);
    });
}
