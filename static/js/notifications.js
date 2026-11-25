// static/js/notifications.js

/**
 * SseManager —— 管理 SSE 长连接，替代轮询。
 * 收到服务端推送后，通过回调通知 NotificationManager 刷新未读数。
 */
class SseManager {
    constructor(onUnreadCountChange) {
        this.sseUrl = '/api/notifications/stream/';
        this.onUnreadCountChange = onUnreadCountChange; // (count) => void
        this.evtSource = null;
        this.reconnectTimer = null;
        this.reconnectDelay = 1000;   // 初始重连等待 1s
        this.maxReconnectDelay = 30000; // 最大 30s
        this.destroyed = false;
    }

    connect() {
        if (this.destroyed) return;
        if (this.evtSource) {
            this.evtSource.close();
            this.evtSource = null;
        }

        this.evtSource = new EventSource(this.sseUrl);

        // 连接建立后服务端立即推送初始未读数
        this.evtSource.addEventListener('init', (e) => {
            try {
                const data = JSON.parse(e.data);
                this.reconnectDelay = 1000; // 连接成功，重置退避
                this.onUnreadCountChange(data.unread_count);
            } catch (_) {}
        });

        // 新通知推送
        this.evtSource.addEventListener('notification', (e) => {
            try {
                const data = JSON.parse(e.data);
                this.onUnreadCountChange(data.unread_count);
            } catch (_) {}
        });

        // 连接出错或断开：指数退避重连
        this.evtSource.addEventListener('error', () => {
            this.evtSource.close();
            this.evtSource = null;
            if (!this.destroyed) {
                this.reconnectTimer = setTimeout(() => this.connect(), this.reconnectDelay);
                this.reconnectDelay = Math.min(this.reconnectDelay * 2, this.maxReconnectDelay);
            }
        });
    }

    disconnect() {
        if (this.reconnectTimer) {
            clearTimeout(this.reconnectTimer);
            this.reconnectTimer = null;
        }
        if (this.evtSource) {
            this.evtSource.close();
            this.evtSource = null;
        }
    }

    destroy() {
        this.destroyed = true;
        this.disconnect();
    }
}

class NotificationManager {
    constructor() {
        this.baseUrl = '/api/notifications/';
        this.currentPage = 1;
        this.pageSize = 20;
        this.totalPages = 1;
        this.filter = '';
        this.selectedNotifications = new Set();
        this.sseManager = null;

        this.init();
    }

    init() {
        this.bindEvents();
        this.loadNotifications();
        this.startSse();

        // 如果是消息中心页面，加载统计数据
        if ($('#notificationTable').length) {
            this.loadStats();
        }
    }

    /**
     * 启动 SSE 连接。
     * 浏览器不支持 EventSource 时降级为 60s 轮询。
     */
    startSse() {
        if (typeof EventSource === 'undefined') {
            // 降级：每 60 秒轮询一次
            console.warn('[Notifications] SSE 不可用，降级为 60s 轮询');
            this.loadUnreadCount();
            setInterval(() => this.loadUnreadCount(), 60000);
            return;
        }

        this.sseManager = new SseManager((count) => {
            this._applyUnreadCount(count);
        });
        this.sseManager.connect();

        // 页面隐藏时断开连接，可见时重连（节省服务端连接资源）
        document.addEventListener('visibilitychange', () => {
            if (document.visibilityState === 'hidden') {
                this.sseManager.disconnect();
            } else {
                this.sseManager.connect();
            }
        });

        // 页面卸载时清理
        window.addEventListener('beforeunload', () => {
            if (this.sseManager) this.sseManager.destroy();
        });
    }

    /**
     * 更新页面上所有未读数显示（badge + 统计卡片）。
     */
    _applyUnreadCount(count) {
        $('#unread-count').text(count);
        if (count > 0) {
            $('#unread-count').show();
        } else {
            $('#unread-count').hide();
        }
        // 消息中心统计卡片同步
        $('#total-unread').text(count);
    }

    bindEvents() {
        // 标记全部为已读
        $('.mark-all-read-btn').on('click', () => this.markAllAsRead());

        // 删除已读消息
        $('#confirm-delete-read').on('click', () => this.deleteReadNotifications());

        // 筛选
        $('.filter-btn').on('click', (e) => {
            e.preventDefault();
            this.filter = $(e.currentTarget).data('filter');
            this.currentPage = 1;
            this.loadNotifications();
            $('.filter-btn').removeClass('active');
            $(e.currentTarget).addClass('active');
        });

        // 全选/取消全选
        $('#select-all').on('change', (e) => {
            const isChecked = $(e.target).prop('checked');
            $('.notification-checkbox').prop('checked', isChecked);

            if (isChecked) {
                $('.notification-checkbox').each((_, checkbox) => {
                    this.selectedNotifications.add($(checkbox).data('id'));
                });
            } else {
                this.selectedNotifications.clear();
            }
            this.updateBulkActions();
        });

        // 单个复选框选择
        $(document).on('change', '.notification-checkbox', (e) => {
            const id = $(e.target).data('id');
            if ($(e.target).prop('checked')) {
                this.selectedNotifications.add(id);
            } else {
                this.selectedNotifications.delete(id);
                $('#select-all').prop('checked', false);
            }
            this.updateBulkActions();
        });

        // 标记选中为已读
        $('#mark-selected-read').on('click', () => this.markSelectedAsRead());

        // 删除选中
        $('#delete-selected').on('click', () => {
            if (this.selectedNotifications.size === 0) return;
            if (confirm(`确定要删除选中的 ${this.selectedNotifications.size} 条消息吗？`)) {
                this.deleteSelectedNotifications();
            }
        });

        // 分页
        $(document).on('click', '.page-link', (e) => {
            e.preventDefault();
            const page = $(e.currentTarget).data('page');
            if (page && page !== this.currentPage) {
                this.currentPage = parseInt(page);
                this.loadNotifications();
            }
        });

        // 查看详情
        $(document).on('click', '.view-detail-btn', (e) => {
            const id = $(e.currentTarget).data('id');
            this.showNotificationDetail(id);
        });

        // 标记单个为已读
        $(document).on('click', '.mark-read-btn', (e) => {
            e.stopPropagation();
            const id = $(e.currentTarget).data('id');
            this.markAsRead(id);
        });

        // 删除单个
        $(document).on('click', '.delete-btn', (e) => {
            e.stopPropagation();
            const id = $(e.currentTarget).data('id');
            if (confirm('确定要删除这条消息吗？')) {
                this.deleteNotification(id);
            }
        });
    }

    /**
     * 主动拉取未读数（降级方案 / 手动同步兜底）。
     * SSE 正常工作时，未读数由服务端推送触发 _applyUnreadCount，无需主动调用本方法。
     */
    async loadUnreadCount() {
        try {
            const response = await fetch(`${this.baseUrl}unread_count/`);
            const data = await response.json();
            this._applyUnreadCount(data.unread_count);
            return data.unread_count;
        } catch (error) {
            console.error('获取未读消息数失败:', error);
        }
    }

    async loadRecentNotifications(limit = 5) {
        try {
            const response = await fetch(`${this.baseUrl}?limit=${limit}`);
            const data = await response.json();

            const container = $('#notification-list');
            if (!container.length) return;

            if (data.results && data.results.length > 0) {
                let html = '';
                data.results.forEach(notification => {
                    const time = this.formatTime(notification.created_at);
                    const badgeClass = this.getBadgeClass(notification.notification_type);
                    const badgeText = this.getBadgeText(notification.notification_type);

                    html += `
                        <a class="dropdown-item d-flex align-items-center notification-item ${!notification.is_read ? 'font-weight-bold' : ''}" 
                           href="javascript:void(0)" data-id="${notification.id}">
                            <div class="mr-3">
                                <div class="icon-circle ${badgeClass}">
                                    <i class="${this.getIconClass(notification.notification_type)}"></i>
                                </div>
                            </div>
                            <div>
                                <div class="small text-gray-500">${time}</div>
                                <span class="${!notification.is_read ? 'text-dark' : 'text-gray-600'}">
                                    ${notification.title}
                                </span>
                            </div>
                        </a>
                    `;
                });
                container.html(html);
            } else {
                container.html('<div class="text-center py-3 text-muted">暂无消息</div>');
            }
        } catch (error) {
            console.error('加载最近消息失败:', error);
        }
    }

    async loadNotifications() {
        try {
            let url = `${this.baseUrl}?page=${this.currentPage}&page_size=${this.pageSize}`;
            if (this.filter) {
                if (this.filter === 'unread') {
                    url += '&is_read=false';
                } else if (this.filter === 'read') {
                    url += '&is_read=true';
                } else if (['info', 'success', 'warning', 'error'].includes(this.filter)) {
                    url += `&notification_type=${this.filter}`;
                }
            }

            const response = await fetch(url);
            const data = await response.json();

            this.renderNotifications(data);
            this.renderPagination(data);

            // 更新空状态显示
            if (data.results && data.results.length === 0) {
                $('#empty-state').show();
                $('#notificationTable').hide();
            } else {
                $('#empty-state').hide();
                $('#notificationTable').show();
            }
        } catch (error) {
            console.error('加载消息列表失败:', error);
            this.showToast('加载消息失败，请刷新重试', 'error');
        }
    }

    renderNotifications(data) {
        const tbody = $('#notification-tbody');
        tbody.empty();
        this.selectedNotifications.clear();

        if (!data.results || data.results.length === 0) {
            return;
        }

        data.results.forEach(notification => {
            const time = this.formatTime(notification.created_at);
            const badgeClass = this.getBadgeClass(notification.notification_type);
            const badgeText = this.getBadgeText(notification.notification_type);
            const iconClass = this.getIconClass(notification.notification_type);

            const row = `
                <tr class="${!notification.is_read ? 'table-primary' : ''}" 
                    data-id="${notification.id}" style="cursor: pointer;">
                    <td>
                        <input type="checkbox" class="notification-checkbox" 
                               data-id="${notification.id}">
                    </td>
                    <td>
                        ${!notification.is_read ? 
                          '<span class="badge badge-warning">未读</span>' : 
                          '<span class="badge badge-secondary">已读</span>'}
                    </td>
                    <td onclick="notificationManager.showNotificationDetail(${notification.id})">
                        <div class="d-flex align-items-center">
                            <div class="mr-2">
                                <i class="${iconClass} ${badgeClass.replace('badge-', 'text-')}"></i>
                            </div>
                            <div>
                                <div class="font-weight-bold">${notification.title}</div>
                                <div class="text-muted small text-truncate" style="max-width: 400px;">
                                    ${notification.message}
                                </div>
                            </div>
                        </div>
                    </td>
                    <td>
                        <span class="badge ${badgeClass}">${badgeText}</span>
                    </td>
                    <td>${time}</td>
                    <td>
                        <div class="btn-group btn-group-sm">
                            <button class="btn btn-outline-info view-detail-btn" 
                                    data-id="${notification.id}" title="查看详情">
                                <i class="fas fa-eye"></i>
                            </button>
                            ${!notification.is_read ? `
                            <button class="btn btn-outline-success mark-read-btn" 
                                    data-id="${notification.id}" title="标记已读">
                                <i class="fas fa-check"></i>
                            </button>
                            ` : ''}
                            <button class="btn btn-outline-danger delete-btn" 
                                    data-id="${notification.id}" title="删除">
                                <i class="fas fa-trash"></i>
                            </button>
                        </div>
                    </td>
                </tr>
            `;
            tbody.append(row);
        });
    }

    renderPagination(data) {
        const pagination = $('#pagination');
        pagination.empty();

        if (!data.count || data.count <= this.pageSize) {
            return;
        }

        this.totalPages = Math.ceil(data.count / this.pageSize);

        // 上一页
        if (this.currentPage > 1) {
            pagination.append(`
                <li class="page-item">
                    <a class="page-link" href="#" data-page="${this.currentPage - 1}">
                        &laquo;
                    </a>
                </li>
            `);
        }

        // 页码
        const startPage = Math.max(1, this.currentPage - 2);
        const endPage = Math.min(this.totalPages, this.currentPage + 2);

        for (let i = startPage; i <= endPage; i++) {
            const active = i === this.currentPage ? 'active' : '';
            pagination.append(`
                <li class="page-item ${active}">
                    <a class="page-link" href="#" data-page="${i}">${i}</a>
                </li>
            `);
        }

        // 下一页
        if (this.currentPage < this.totalPages) {
            pagination.append(`
                <li class="page-item">
                    <a class="page-link" href="#" data-page="${this.currentPage + 1}">
                        &raquo;
                    </a>
                </li>
            `);
        }
    }

    async showNotificationDetail(id) {
        try {
            const response = await fetch(`${this.baseUrl}${id}/`);
            const notification = await response.json();

            // 填充模态框内容
            $('#detail-title').text(notification.title);
            $('#detail-message').text(notification.message);
            $('#detail-sender').text(notification.sender_name || '系统');
            $('#detail-time').text(this.formatTime(notification.created_at, true));

            const badgeClass = this.getBadgeClass(notification.notification_type);
            const badgeText = this.getBadgeText(notification.notification_type);
            $('#detail-type-badge')
                .removeClass()
                .addClass(`badge ${badgeClass}`)
                .text(badgeText);

            // 设置操作按钮
            $('#mark-read-detail').data('id', id);
            $('#go-related').data('id', id);

            // 如果有关联对象，显示查看按钮
            if (notification.related_object_url) {
                $('#go-related').show();
                $('#go-related').off('click').on('click', () => {
                    window.location.href = notification.related_object_url;
                });
            } else {
                $('#go-related').hide();
            }

            // 标记已读按钮事件
            $('#mark-read-detail').off('click').on('click', async () => {
                await this.markAsRead(id);
                $('#notificationDetailModal').modal('hide');
            });

            $('#notificationDetailModal').modal('show');

            // 如果是未读消息，自动标记为已读
            if (!notification.is_read) {
                await this.markAsRead(id);
            }
        } catch (error) {
            console.error('加载消息详情失败:', error);
            this.showToast('加载消息详情失败', 'error');
        }
    }

    async markAsRead(id) {
        try {
            const response = await fetch(`${this.baseUrl}${id}/mark_as_read/`, {
                method: 'POST',
                headers: {
                    'X-CSRFToken': this.getCsrfToken(),
                    'Content-Type': 'application/json'
                }
            });

            if (response.ok) {
                // 更新UI
                $(`tr[data-id="${id}"]`).removeClass('table-primary');
                $(`tr[data-id="${id}"] .badge-warning`).replaceWith(
                    '<span class="badge badge-secondary">已读</span>'
                );
                $(`tr[data-id="${id}"] .mark-read-btn`).remove();

                // SSE 会自动推送最新未读数，无需手动调 loadUnreadCount()
                this.showToast('消息已标记为已读', 'success');
                return true;
            }
        } catch (error) {
            console.error('标记已读失败:', error);
            this.showToast('标记已读失败', 'error');
        }
        return false;
    }

    async markAllAsRead() {
        try {
            const response = await fetch(`${this.baseUrl}mark_all_as_read/`, {
                method: 'POST',
                headers: {
                    'X-CSRFToken': this.getCsrfToken(),
                    'Content-Type': 'application/json'
                }
            });

            if (response.ok) {
                this.showToast('所有消息已标记为已读', 'success');
                // SSE 会自动推送最新未读数
                await this.loadNotifications();
                return true;
            }
        } catch (error) {
            console.error('标记全部已读失败:', error);
            this.showToast('标记全部已读失败', 'error');
        }
        return false;
    }

    async deleteNotification(id) {
        try {
            const response = await fetch(`${this.baseUrl}${id}/`, {
                method: 'DELETE',
                headers: {
                    'X-CSRFToken': this.getCsrfToken()
                }
            });

            if (response.ok) {
                $(`tr[data-id="${id}"]`).remove();
                this.selectedNotifications.delete(id);

                // SSE 会自动推送最新未读数
                this.showToast('消息已删除', 'success');

                // 检查是否还有消息
                if ($('#notification-tbody tr').length === 0) {
                    this.loadNotifications();
                }

                return true;
            }
        } catch (error) {
            console.error('删除消息失败:', error);
            this.showToast('删除消息失败', 'error');
        }
        return false;
    }

    async deleteReadNotifications() {
        try {
            const response = await fetch(`${this.baseUrl}delete_read/`, {
                method: 'DELETE',
                headers: {
                    'X-CSRFToken': this.getCsrfToken()
                }
            });

            if (response.ok) {
                this.showToast('已读消息已全部删除', 'success');
                // SSE 会自动推送最新未读数
                await this.loadNotifications();
                $('#deleteReadModal').modal('hide');
                return true;
            }
        } catch (error) {
            console.error('删除已读消息失败:', error);
            this.showToast('删除已读消息失败', 'error');
        }
        return false;
    }

    async loadStats() {
        try {
            const response = await fetch(`${this.baseUrl}stats/`);
            const data = await response.json();

            // total-unread 由 _applyUnreadCount 通过 SSE 更新，此处只更新其余统计项
            $('#today-count').text(data.today_count || 0);
            $('#week-count').text(data.week_count || 0);
            $('#total-count').text(data.total_count || 0);
        } catch (error) {
            console.error('加载统计数据失败:', error);
        }
    }



    // 辅助方法
    formatTime(timestamp, full = false) {
        const date = new Date(timestamp);
        const now = new Date();
        const diffMs = now - date;
        const diffMins = Math.floor(diffMs / 60000);
        const diffHours = Math.floor(diffMs / 3600000);
        const diffDays = Math.floor(diffMs / 86400000);

        if (full || diffDays > 7) {
            return date.toLocaleString();
        } else if (diffDays > 0) {
            return `${diffDays}天前`;
        } else if (diffHours > 0) {
            return `${diffHours}小时前`;
        } else if (diffMins > 0) {
            return `${diffMins}分钟前`;
        } else {
            return '刚刚';
        }
    }

    getBadgeClass(type) {
        const classes = {
            'info': 'badge-info',
            'success': 'badge-success',
            'warning': 'badge-warning',
            'error': 'badge-danger'
        };
        return classes[type] || 'badge-secondary';
    }

    getBadgeText(type) {
        const texts = {
            'info': '普通',
            'success': '成功',
            'warning': '警告',
            'error': '错误'
        };
        return texts[type] || '未知';
    }

    getIconClass(type) {
        const icons = {
            'info': 'fas fa-info-circle',
            'success': 'fas fa-check-circle',
            'warning': 'fas fa-exclamation-triangle',
            'error': 'fas fa-times-circle'
        };
        return icons[type] || 'fas fa-bell';
    }

    getCsrfToken() {
        return $('input[name="csrfmiddlewaretoken"]').val() ||
               document.cookie.match(/csrftoken=([^;]+)/)?.[1];
    }

    showToast(message, type = 'info') {
        // 使用Bootstrap的toast或alert
        const alertClass = {
            'success': 'alert-success',
            'error': 'alert-danger',
            'warning': 'alert-warning',
            'info': 'alert-info'
        }[type] || 'alert-info';

        const toast = $(`
            <div class="toast" role="alert" data-delay="3000">
                <div class="toast-header">
                    <strong class="mr-auto">消息通知</strong>
                    <button type="button" class="ml-2 mb-1 close" data-dismiss="toast">
                        &times;
                    </button>
                </div>
                <div class="toast-body alert ${alertClass}">
                    ${message}
                </div>
            </div>
        `);

        $('.toast-container').remove();
        $('body').append(`<div class="toast-container position-fixed top-0 end-0 p-3"></div>`);
        $('.toast-container').append(toast);
        toast.toast('show');

        setTimeout(() => {
            toast.toast('dispose');
        }, 3000);
    }

    showBrowserNotification(count) {
        // 请求浏览器通知权限
        if (!("Notification" in window)) return;

        if (Notification.permission === "granted") {
            new Notification(`${window.APP_NAME || 'EasyTesting'} 有 ${count} 条未读消息`, {
                body: '点击查看详情',
                icon: '/static/favicon.ico'
            });
        } else if (Notification.permission !== "denied") {
            Notification.requestPermission();
        }
    }

    updateBulkActions() {
        const count = this.selectedNotifications.size;
        if (count > 0) {
            $('#bulk-actions').show();
            $('#selected-count').text(count);
        } else {
            $('#bulk-actions').hide();
        }
    }

    async markSelectedAsRead() {
        if (this.selectedNotifications.size === 0) return;

        try {
            const response = await fetch(`${this.baseUrl}mark_selected_read/`, {
                method: 'POST',
                headers: {
                    'X-CSRFToken': this.getCsrfToken(),
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    ids: Array.from(this.selectedNotifications)
                })
            });

            if (response.ok) {
                this.showToast(`已标记 ${this.selectedNotifications.size} 条消息为已读`, 'success');
                this.selectedNotifications.clear();
                // SSE 会自动推送最新未读数
                await this.loadNotifications();
                return true;
            }
        } catch (error) {
            console.error('标记选中消息失败:', error);
            this.showToast('标记选中消息失败', 'error');
        }
        return false;
    }

    async deleteSelectedNotifications() {
        if (this.selectedNotifications.size === 0) return;

        try {
            const response = await fetch(`${this.baseUrl}delete_selected/`, {
                method: 'DELETE',
                headers: {
                    'X-CSRFToken': this.getCsrfToken(),
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    ids: Array.from(this.selectedNotifications)
                })
            });

            if (response.ok) {
                this.showToast(`已删除 ${this.selectedNotifications.size} 条消息`, 'success');
                this.selectedNotifications.clear();
                // SSE 会自动推送最新未读数
                await this.loadNotifications();
                return true;
            }
        } catch (error) {
            console.error('删除选中消息失败:', error);
            this.showToast('删除选中消息失败', 'error');
        }
        return false;
    }
}

// 初始化
$(document).ready(function() {
    window.notificationManager = new NotificationManager();
});