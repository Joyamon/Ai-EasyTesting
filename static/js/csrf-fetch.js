        (function () {
            function getCookieValue(name) {
                const match = document.cookie.match(new RegExp('(^|;\\s*)' + name + '=([^;]*)'));
                return match ? decodeURIComponent(match[2]) : '';
            }
            const originalFetch = window.fetch ? window.fetch.bind(window) : null;
            if (originalFetch) {
                window.fetch = function (input, init) {
                    init = init || {};
                    const method = (init.method || (input && input.method) || 'GET').toUpperCase();
                    if (!['GET', 'HEAD', 'OPTIONS', 'TRACE'].includes(method)) {
                        const headers = new Headers(init.headers || (input && input.headers) || {});
                        if (!headers.has('X-CSRFToken')) {
                            headers.set('X-CSRFToken', getCookieValue('csrftoken'));
                        }
                        init.headers = headers;
                        init.credentials = init.credentials || 'same-origin';
                    }
                    return originalFetch(input, init);
                };
            }
            if (window.jQuery) {
                window.jQuery.ajaxSetup({
                    beforeSend: function (xhr) {
                        xhr.setRequestHeader('X-CSRFToken', getCookieValue('csrftoken'));
                    }
                });
            }
            window.getCsrfToken = function () { return getCookieValue('csrftoken'); };
        })();
