    /**
 * 优化版通知中心管理器（SSE 实时推送版）
 * 特性：
 * - 使用 Server-Sent Events 替代 30 秒轮询，彻底消除无效请求
 * - 服务端有新通知时即时推送，无通知时零网络开销
 * - 页面隐藏时关闭 SSE 连接，可见时自动重连
 * - 自动重连指数退避（1s→2s→4s→…最大 30s）
 * - 断线后重连立即同步最新未读数
 * - 仍保留点击铃铛按需加载完整列表
 */
class NotificationManager {
    constructor() {
        this.apiBaseUrl    = '/api/notifications';
        this.sseUrl        = '/api/notifications/stream/';
        this.evtSource     = null;         // EventSource 实例
        this.reconnectDelay = 1000;        // 当前重连延迟（ms）
        this.maxReconnectDelay = 30000;    // 最大重连延迟（ms）
        this.reconnectTimer = null;
        this.pageVisible   = !document.hidden;
        this.listLoaded    = false;        // 下拉列表是否已加载过
        this.centerUrl     = window.NOTIFICATION_CENTER_URL || '/notifications/';
        this.init();
    }

    init() {
        this.setupEventListeners();

        // 页面可见性变化：隐藏时断开 SSE，可见时重连
        document.addEventListener('visibilitychange', () => {
            this.pageVisible = !document.hidden;
            if (this.pageVisible) {
                this.connect();
            } else {
                this.disconnect();
            }
        });

        // 首次建立 SSE 连接
        if (this.pageVisible) {
            this.connect();
        }
    }

    // ===== SSE 连接管理 =====

    connect() {
        if (this.evtSource && this.evtSource.readyState !== EventSource.CLOSED) return;
        if (this.reconnectTimer) { clearTimeout(this.reconnectTimer); this.reconnectTimer = null; }

        try {
            this.evtSource = new EventSource(this.sseUrl);

            // 连接成功时重置重连延迟
            this.evtSource.addEventListener('open', () => {
                this.reconnectDelay = 1000;
                console.debug('[通知 SSE] 连接已建立');
            });

            // 服务端推送初始未读数（连接建立后立即发送）
            this.evtSource.addEventListener('init', (e) => {
                const data = JSON.parse(e.data);
                this.updateUnreadCount(data.unread_count);
            });

            // 服务端有新通知时推送
            this.evtSource.addEventListener('notification', (e) => {
                const data = JSON.parse(e.data);
                this.updateUnreadCount(data.unread_count);
                // 如果通知列表已加载过（下拉展开过），刷新一次
                if (this.listLoaded) {
                    this.loadFullList();
                }
            });

            // 连接出错时自动重连（指数退避）
            this.evtSource.addEventListener('error', () => {
                console.warn(`[通知 SSE] 连接断开，${this.reconnectDelay / 1000}s 后重连`);
                this.disconnect();
                if (this.pageVisible) {
                    this.reconnectTimer = setTimeout(() => this.connect(), this.reconnectDelay);
                    // 指数退避
                    this.reconnectDelay = Math.min(this.reconnectDelay * 2, this.maxReconnectDelay);
                }
            });
        } catch (e) {
            console.error('[通知 SSE] 不支持 EventSource，降级为轮询', e);
            this._fallbackPolling();
        }
    }

    disconnect() {
        if (this.evtSource) {
            this.evtSource.close();
            this.evtSource = null;
        }
        if (this.reconnectTimer) {
            clearTimeout(this.reconnectTimer);
            this.reconnectTimer = null;
        }
    }

    /** 降级方案：浏览器不支持 SSE 时用 60s 轮询（保守频率） */
    _fallbackPolling() {
        this.loadUnreadCountOnly();
        setInterval(() => {
            if (this.pageVisible) this.loadUnreadCountOnly();
        }, 60000);
    }

    // ===== 数据加载 =====

    async loadUnreadCountOnly() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/unread_count/`);
            const data = await response.json();
            this.updateUnreadCount(data.unread_count);
        } catch (error) {
            console.error('[通知] 加载未读计数失败:', error);
        }
    }

    async loadFullList() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/unread_notifications/?page_size=10`);
            const data = await response.json();
            this.listLoaded = true;
            this.renderNotifications(data.results || data);
        } catch (error) {
            console.error('[通知] 加载通知列表失败:', error);
        }
    }

    // ===== UI 更新 =====

    updateUnreadCount(count) {
        const countElement = document.getElementById('notification-count');

        if (!countElement) return;

        if (count > 0) {
            countElement.textContent = count;
            countElement.style.display = 'block';
        } else {
            countElement.style.display = 'none';
        }
        this.syncDropdownEmptyState();
    }

    getDisplayedUnreadCount() {
        const countElement = document.getElementById('notification-count');
        if (!countElement || countElement.style.display === 'none') return 0;
        const count = Number.parseInt(countElement.textContent || '0', 10);
        return Number.isNaN(count) ? 0 : count;
    }

    syncDropdownEmptyState() {
        const emptyElement = document.getElementById('notification-empty');
        const markAllBtn = document.getElementById('mark-all-read');
        const itemsContainer = document.getElementById('notification-items');
        const items = itemsContainer ? itemsContainer.querySelectorAll('.notification-item') : [];
        const unreadItems = itemsContainer ? itemsContainer.querySelectorAll('.notification-item.unread') : [];
        const hasUnreadBadge = this.getDisplayedUnreadCount() > 0;

        if (emptyElement) {
            emptyElement.style.display = (items.length === 0 && !hasUnreadBadge) ? 'block' : 'none';
        }
        if (markAllBtn) markAllBtn.style.display = unreadItems.length > 0 ? 'block' : 'none';
    }

    clearRenderedNotifications() {
        const itemsContainer = document.getElementById('notification-items');
        if (itemsContainer) itemsContainer.innerHTML = '';
        this.syncDropdownEmptyState();
    }

    renderNotifications(notifications) {
        const itemsContainer = document.getElementById('notification-items');
        if (!itemsContainer) return;

        if (!Array.isArray(notifications) || notifications.length === 0) {
            this.clearRenderedNotifications();
            return;
        }

        itemsContainer.innerHTML = `
            <div class="notification-items">
                ${notifications.map(notification => `
                    <li class="notification-item ${notification.is_read ? 'read' : 'unread'}" data-id="${notification.id}">
                        <a class="dropdown-item" href="javascript:void(0);">
                            <div class="d-flex justify-content-between align-items-start">
                                <div class="flex-grow-1">
                                    <h6 class="mb-1">${this.escapeHtml(notification.title)}</h6>
                                    <p class="mb-1 small text-muted">${this.escapeHtml(notification.message.substring(0, 50))}${notification.message.length > 50 ? '...' : ''}</p>
                                    <small class="text-muted">${this.formatTime(notification.created_at)}</small>
                                </div>
                                <div class="ms-2">
                                    ${!notification.is_read ? '<span class="badge bg-primary">未读</span>' : ''}
                                    <button type="button" class="btn btn-sm btn-link text-danger delete-btn" data-id="${notification.id}" style="padding: 0; margin-top: 5px;">
                                        <i class="bi bi-trash"></i>
                                    </button>
                                </div>
                            </div>
                        </a>
                    </li>
                `).join('')}
            </div>
        `;

        document.querySelectorAll('.delete-btn').forEach(btn => {
            btn.addEventListener('click', (e) => {
                e.preventDefault();
                e.stopPropagation();
                this.deleteNotification(btn.getAttribute('data-id'));
            });
        });

        document.querySelectorAll('.notification-item').forEach(item => {
            item.addEventListener('click', (e) => {
                if (e.target.closest('.delete-btn')) return;
                if (item.classList.contains('read')) return;
                this.markAsRead(item.getAttribute('data-id'));
            });
        });

        this.syncDropdownEmptyState();
    }

    // ===== 事件绑定 =====

    setupEventListeners() {
        const markAllReadBtn     = document.getElementById('mark-all-read');
        const notificationDropdown = document.getElementById('notificationDropdown');
        const refreshBtn         = document.getElementById('refresh-notifications');

        if (markAllReadBtn)   markAllReadBtn.addEventListener('click', () => this.markAllAsRead());
        if (refreshBtn) {
            refreshBtn.addEventListener('click', (e) => {
                e.preventDefault();
                this.loadFullList();
            });
        }
        if (notificationDropdown) {
            notificationDropdown.addEventListener('click', (e) => {
                e.preventDefault();
                e.stopPropagation();
                this.loadFullList();
            });
        }
    }

    // ===== API 操作 =====

    async markAsRead(notificationId) {
        try {
            const response = await fetch(`${this.apiBaseUrl}/${notificationId}/mark_as_read/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': this.getCsrfToken(), 'Content-Type': 'application/json' }
            });
            if (response.ok) {
                window.location.href = this.centerUrl;
            }
        } catch (error) {
            console.error('[通知] 标记通知失败:', error);
        }
    }

    async markAllAsRead() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/mark_all_as_read/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': this.getCsrfToken(), 'Content-Type': 'application/json' }
            });
            if (response.ok) {
                this.clearRenderedNotifications();
                this.updateUnreadCount(0);
                this.loadUnreadCountOnly();
            }
        } catch (error) {
            console.error('[通知] 标记全部失败:', error);
        }
    }

    async deleteNotification(notificationId) {
        try {
            const response = await fetch(`${this.apiBaseUrl}/${notificationId}/`, {
                method: 'DELETE',
                headers: { 'X-CSRFToken': this.getCsrfToken(), 'Content-Type': 'application/json' }
            });
            if (response.ok) {
                this.loadUnreadCountOnly();
                const items = document.getElementById('notification-items');
                if (items && items.children.length > 0) this.loadFullList();
            }
        } catch (error) {
            console.error('[通知] 删除通知失败:', error);
        }
    }

    // ===== 工具方法 =====

    getCsrfToken() {
        const name = 'csrftoken';
        let cookieValue = null;
        if (document.cookie && document.cookie !== '') {
            for (const cookie of document.cookie.split(';')) {
                const c = cookie.trim();
                if (c.startsWith(name + '=')) {
                    cookieValue = decodeURIComponent(c.substring(name.length + 1));
                    break;
                }
            }
        }
        return cookieValue;
    }

    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    formatTime(dateString) {
        const date = new Date(dateString);
        const now  = new Date();
        const diffMs   = now - date;
        const diffMins = Math.floor(diffMs / 60000);
        const diffHours= Math.floor(diffMs / 3600000);
        const diffDays = Math.floor(diffMs / 86400000);

        if (diffMins < 1)  return '刚刚';
        if (diffMins < 60) return `${diffMins}分钟前`;
        if (diffHours < 24)return `${diffHours}小时前`;
        if (diffDays < 7)  return `${diffDays}天前`;
        return date.toLocaleDateString('zh-CN');
    }
}

// 页面加载完成后初始化（仅在存在通知下拉按钮时）
document.addEventListener('DOMContentLoaded', function () {
    if (document.getElementById('notificationDropdown')) {
        window.notificationManager = new NotificationManager();
    }
});
