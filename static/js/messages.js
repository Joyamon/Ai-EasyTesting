// 统一消息横幅：出现 3 秒后自动关闭，仍可手动点 × 关闭
(function () {
    var DISMISS_MS = 3000;

    function schedule(alert) {
        if (!alert || alert.dataset.autoDismissScheduled) return;
        alert.dataset.autoDismissScheduled = '1';
        window.setTimeout(function () {
            if (!alert.isConnected) return;
            if (window.bootstrap && window.bootstrap.Alert) {
                window.bootstrap.Alert.getOrCreateInstance(alert).close();
            } else {
                alert.remove();
            }
        }, DISMISS_MS);
    }

    window.autoDismissMessage = schedule;

    function init() {
        document.querySelectorAll('.messages .alert').forEach(schedule);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
