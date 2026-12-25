    // 改进的侧边栏菜单控制
    document.addEventListener('DOMContentLoaded', function () {
        // 处理菜单折叠/展开
        const toggleButtons = document.querySelectorAll('.btn-toggle');

        toggleButtons.forEach(button => {
            button.addEventListener('click', function (e) {
                // 阻止事件冒泡
                e.stopPropagation();
                if (document.documentElement.classList.contains('sidebar-collapsed') ||
                    document.body.classList.contains('sidebar-collapsed')) {
                    e.preventDefault();
                    return;
                }

                // 获取目标collapse元素
                const target = this.getAttribute('data-bs-target');
                const collapseElement = document.querySelector(target);

                if (collapseElement) {
                    // 使用Bootstrap的Collapse API
                    const bsCollapse = bootstrap.Collapse.getOrCreateInstance(collapseElement, {
                        toggle: false
                    });

                    // 切换展开/折叠状态
                    const isShown = collapseElement.classList.contains('show');
                    if (isShown) {
                        bsCollapse.hide();
                    } else {
                        bsCollapse.show();
                    }
                    this.setAttribute('aria-expanded', isShown ? 'false' : 'true');
                }
            });
        });

        // 处理侧边栏在移动设备上的显示/隐藏
        const sidebarToggle = document.querySelector('.navbar-toggler');
        const sidebar = document.querySelector('.sidebar');

        if (sidebarToggle && sidebar) {
            sidebarToggle.addEventListener('click', function () {
                sidebar.classList.toggle('show');
            });
        }

        // 自动关闭警告消息
        const alerts = document.querySelectorAll('.alert');
        alerts.forEach(function (alert) {
            setTimeout(function () {
                const closeButton = alert.querySelector('.btn-close');
                if (closeButton) {
                    closeButton.click();
                }
            }, 5000);
        });
    });

    // 必须在DOM加载完毕后执行
    document.addEventListener('DOMContentLoaded', function () {
        var tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
        tooltipTriggerList.forEach(function (tooltipTriggerEl) {
            new bootstrap.Tooltip(tooltipTriggerEl);
        });
    });

    const ball = document.querySelector('.floating-ball');
    let isDragging = false, offsetX = 0, offsetY = 0, moved = false;

    ball.addEventListener('mousedown', function (e) {
        isDragging = true;
        moved = false;
        const rect = ball.getBoundingClientRect();
        offsetX = e.clientX - rect.left;
        offsetY = e.clientY - rect.top;
        ball.style.transition = 'none';
        document.body.style.userSelect = 'none';
    });

    document.addEventListener('mousemove', function (e) {
        if (!isDragging) return;
        moved = true;
        const left = e.clientX - offsetX;
        const top = e.clientY - offsetY;
        ball.style.left = left + 'px';
        ball.style.top = top + 'px';
    });

    document.addEventListener('mouseup', function (e) {
        if (isDragging) {
            isDragging = false;
            ball.style.transition = 'box-shadow 0.3s, transform 0.3s';
            document.body.style.userSelect = '';
        }
    });

    ball.addEventListener('click', function (e) {
        if (!moved) {
            const myModal = new bootstrap.Modal(document.getElementById('floatingBallModal'));
            myModal.show();
        }
    });

    fetch('https://gitee.com/api/v5/repos/Joyamon/easy-testing')
        .then(response => {
            if (!response.ok) throw new Error('HTTP ' + response.status);
            return response.json();
        })
        .then(data => {
            // 找到指定的HTML元素
            const starCountElement = document.getElementById('star-count');
            // 渲染star数量
            if (starCountElement && data.stargazers_count != null) {
                starCountElement.textContent = data.stargazers_count;
            }
        })
        .catch(error => {
            console.warn('Gitee API 请求失败:', error.message);
        });
