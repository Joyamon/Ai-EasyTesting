// 统一消息提示：内容区顶部的可关闭横幅，与 Django messages 渲染一致
window.showPageMessage = function (message, type) {
    const levels = ['success', 'danger', 'warning', 'info'];
    const level = levels.includes(type) ? type : (type === 'error' ? 'danger' : 'info');
    const main = document.querySelector('.main-content');
    if (!main) return null;

    let host = main.querySelector('.messages.js-messages');
    if (!host) {
        host = document.createElement('div');
        host.className = 'messages js-messages mt-3';
        main.insertBefore(host, main.firstChild);
    }

    const alert = document.createElement('div');
    alert.className = `alert alert-${level} alert-dismissible fade show`;
    alert.setAttribute('role', 'alert');
    alert.appendChild(document.createTextNode(message));

    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'btn-close';
    close.setAttribute('data-bs-dismiss', 'alert');
    close.setAttribute('aria-label', 'Close');
    alert.appendChild(close);

    host.appendChild(alert);
    if (window.autoDismissMessage) { window.autoDismissMessage(alert); }
    return alert;
};

// 需要刷新页面才能看到结果时使用：提示在刷新后的页面顶部显示
window.showPageMessageAndReload = function (message, type) {
    const level = ['success', 'danger', 'warning', 'info'].includes(type) ? type : 'success';
    try {
        sessionStorage.setItem('easytesting.pendingMessage', JSON.stringify({
            message: message, type: level, ts: Date.now()
        }));
    } catch (e) {
        window.showPageMessage(message, level);
    }
    window.location.reload();
};

document.addEventListener('DOMContentLoaded', function () {
    let raw = null;
    try { raw = sessionStorage.getItem('easytesting.pendingMessage'); } catch (e) { return; }
    if (!raw) return;
    try { sessionStorage.removeItem('easytesting.pendingMessage'); } catch (e) {}
    try {
        const data = JSON.parse(raw);
        if (Date.now() - (data.ts || 0) < 30000) {
            window.showPageMessage(data.message, data.type);
        }
    } catch (e) {}
});
