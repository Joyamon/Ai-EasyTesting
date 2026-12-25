const TEST_CASE_FORM_CONFIG = window.testCaseFormConfig || {};
const TEST_CASE_FORM_URLS = TEST_CASE_FORM_CONFIG.urls || {};
const TEST_CASE_FORM_FIELD_IDS = TEST_CASE_FORM_CONFIG.fieldIds || {};

    // 文件上传处理
    class FileUploadManager {
        async uploadFile(file, rowId) {
            const formData = new FormData();
            formData.append('file', file);

            try {
                const response = await fetch(TEST_CASE_FORM_URLS.fileUpload, {
                    method: 'POST',
                    body: formData,
                    headers: {
                        'X-Requested-With': 'XMLHttpRequest'
                    }
                });

                if (!response.ok) {
                    throw new Error(`上传失败: ${response.statusText}`);
                }

                const result = await response.json();

                if (result.success) {
                    return {
                        success: true,
                        fileName: result.file_name,
                        filePath: result.file_path
                    };
                } else {
                    throw new Error(result.message || '上传失败');
                }
            } catch (error) {
                console.error('文件上传错误:', error);
                return {
                    success: false,
                    error: error.message
                };
            }
        }

        createFileDisplay(fileName) {
            return fileName;
        }

        parseFileValue(value) {
            return {
                isFile: false,
                value: value
            };
        }
    }

    const fileUploadManager = new FileUploadManager();

    const BulkEditManager = {
        currentTable: null,
        selectedRows: [],
        fieldConfigs: {
            'url-params': {
                fields: ['key', 'value', 'description'],
                labels: { key: 'Key', value: 'Value', description: 'Description' },
                getRow: (elem) => elem.closest('tr'),
                getCheckbox: (row) => row.querySelector('.url-param-checkbox'),
                getFields: (row) => ({
                    key: row.querySelector('.param-key'),
                    value: row.querySelector('.param-value'),
                    description: row.querySelector('.param-description')
                })
            },
            'headers': {
                fields: ['key', 'value', 'description'],
                labels: { key: 'Key', value: 'Value', description: 'Description' },
                getRow: (elem) => elem.closest('tr'),
                getCheckbox: (row) => row.querySelector('.header-checkbox'),
                getFields: (row) => ({
                    key: row.querySelector('.header-key'),
                    value: row.querySelector('.header-value'),
                    description: row.querySelector('.header-description')
                })
            },
            'form-data': {
                fields: ['key', 'type', 'value', 'description'],
                labels: { key: 'Key', type: 'Type', value: 'Value', description: 'Description' },
                getRow: (elem) => elem.closest('tr'),
                getCheckbox: (row) => row.querySelector('.form-data-checkbox'),
                getFields: (row) => ({
                    key: row.querySelector('.form-key'),
                    type: row.querySelector('.form-type'),
                    value: row.querySelector('.form-value-input'),
                    description: row.querySelector('.form-description')
                })
            },
            'extract': {
                fields: ['name', 'path', 'description'],
                labels: { name: 'Name', path: 'Path', description: 'Description' },
                getRow: (elem) => elem.closest('tr'),
                getCheckbox: (row) => row.querySelector('.extract-checkbox'),
                getFields: (row) => ({
                    name: row.querySelector('.extract-name'),
                    path: row.querySelector('.extract-path'),
                    description: row.querySelector('.extract-description')
                })
            },
            'validation': {
                fields: ['validator', 'path', 'type', 'value', 'description'],
                labels: { validator: 'Validator', path: 'Path/Expected', type: 'Type', value: 'Value', description: 'Description' },
                getRow: (elem) => elem.closest('tr'),
                getCheckbox: (row) => row.querySelector('.validation-checkbox'),
                getFields: (row) => ({
                    validator: row.querySelector('.validation-type'),
                    path: row.querySelector('.validation-path'),
                    type: row.querySelector('.validation-value-type'),
                    value: row.querySelector('.validation-value'),
                    description: row.querySelector('.validation-description')
                })
            }
        },

        show(tableType, containerSelector) {
            this.currentTable = tableType;
            const container = document.querySelector(containerSelector);
            const config = this.fieldConfigs[tableType];

            // 获取选中的行
            this.selectedRows = [];
            const checkboxes = container.querySelectorAll('input[type="checkbox"]');
            checkboxes.forEach(checkbox => {
                if (checkbox.checked && !checkbox.closest('thead')) {
                    const row = config.getRow(checkbox);
                    this.selectedRows.push(row);
                }
            });

            // 更新计数
            document.getElementById('selectedCount').textContent = this.selectedRows.length;

            if (this.selectedRows.length === 0) {
                showPageMessage('请先选择至少一项', 'warning');
                return;
            }

            // 生成字段选择器
            this.generateFieldSelectors(config);

            // 显示模态框
            const modal = new bootstrap.Modal(document.getElementById('bulkEditModal'));
            modal.show();
        },

        generateFieldSelectors(config) {
            const fieldsContainer = document.getElementById('bulkEditFields');
            fieldsContainer.innerHTML = '';

            config.fields.forEach(field => {
                const div = document.createElement('div');
                div.className = 'form-check';
                div.innerHTML = `
                    <input class="form-check-input bulk-field-checkbox" type="checkbox" id="field_${field}" value="${field}">
                    <label class="form-check-label" for="field_${field}">
                        ${config.labels[field]}
                    </label>
                `;
                fieldsContainer.appendChild(div);
            });

            // 生成输入字段
            this.generateInputFields(config);

            // 添加事件监听
            document.querySelectorAll('.bulk-field-checkbox').forEach(checkbox => {
                checkbox.addEventListener('change', () => this.generateInputFields(config));
            });
        },

        generateInputFields(config) {
            const inputsContainer = document.getElementById('bulkEditInputs');
            inputsContainer.innerHTML = '';

            document.querySelectorAll('.bulk-field-checkbox:checked').forEach(checkbox => {
                const field = checkbox.value;
                const label = config.labels[field];
                const div = document.createElement('div');
                div.className = 'mb-3';

                let input = '';
                if (field === 'type' && this.currentTable === 'form-data') {
                    input = `
                        <label class="form-label" for="input_${field}">${label}</label>
                        <select class="form-select bulk-input" id="input_${field}" data-field="${field}">
                            <option value="Text">Text</option>
                            <option value="File">File</option>
                            <option value="Number">Number</option>
                        </select>
                    `;
                } else if (field === 'type' && this.currentTable === 'validation') {
                    input = `
                        <label class="form-label" for="input_${field}">${label}</label>
                        <select class="form-select bulk-input" id="input_${field}" data-field="${field}">
                            <option value="String">String</option>
                            <option value="Number">Number</option>
                            <option value="Boolean">Boolean</option>
                            <option value="Null">Null</option>
                        </select>
                    `;
                } else if (field === 'validator') {
                    input = `
                        <label class="form-label" for="input_${field}">${label}</label>
                        <select class="form-select bulk-input" id="input_${field}" data-field="${field}">
                            <option value="eq">Equals</option>
                            <option value="ne">Not Equals</option>
                            <option value="gt">Greater Than</option>
                            <option value="lt">Less Than</option>
                            <option value="contains">Contains</option>
                            <option value="regex">Regex</option>
                    </select>
                    `;
                } else {
                    input = `
                        <label class="form-label" for="input_${field}">${label}</label>
                        <input type="text" class="form-control bulk-input" id="input_${field}" data-field="${field}" placeholder="输入新值...">
                    `;
                }

                div.innerHTML = input;
                inputsContainer.appendChild(div);
            });
        },

        applyChanges() {
            const config = this.fieldConfigs[this.currentTable];
            const updates = {};

            document.querySelectorAll('.bulk-input').forEach(input => {
                const field = input.dataset.field;
                updates[field] = input.value;
            });

            if (Object.keys(updates).length === 0) {
                showPageMessage('请至少选择一个要编辑的字段', 'warning');
                return;
            }

            // 应用更改到选中的行
            this.selectedRows.forEach(row => {
                const fields = config.getFields(row);
                Object.keys(updates).forEach(field => {
                    if (fields[field]) {
                        if (field === 'type' && this.currentTable === 'form-data') {
                            const currentType = fields.type.value;
                            const newType = updates.type;
                            if (currentType !== newType) {
                                fields.type.value = newType;
                                const event = new Event('change', { bubbles: true });
                                fields.type.dispatchEvent(event);
                            }
                        } else {
                            fields[field].value = updates[field];
                            const event = new Event('input', { bubbles: true });
                            fields[field].dispatchEvent(event);
                        }
                    }
                });
            });

            bootstrap.Modal.getInstance(document.getElementById('bulkEditModal')).hide();
            showPageMessage(`已成功编辑 ${this.selectedRows.length} 项`, 'success');
        }
    };

    // URL参数表格初始化
    function initUrlParamsTable() {
        const urlInput = document.getElementById(TEST_CASE_FORM_FIELD_IDS.requestUrl);
        const paramsContainer = document.getElementById('url-params-container');
        const addParamBtn = document.getElementById('add-url-param-btn');
        const selectAllCheckbox = document.getElementById('select-all-url-params');
        const bulkEditBtn = document.getElementById('bulk-edit-params-btn');
        const paramsTextArea = document.getElementById('params-text-area');

        let isUpdatingUrl = false;

        function parseUrlParams(url) {
            const params = [];
            if (!url) return params;
            const queryStringMatch = url.match(/\?([^#]*)/);
            if (!queryStringMatch) return params;
            const queryString = queryStringMatch[1];
            const searchParams = new URLSearchParams(queryString);
            searchParams.forEach((value, key) => {
                params.push({ key, value, description: '' });
            });
            return params;
        }

        function buildQueryString() {
            const rows = paramsContainer.querySelectorAll('tr');
            const searchParams = new URLSearchParams();
            rows.forEach(row => {
                const checkbox = row.querySelector('input[type="checkbox"]');
                if (checkbox && checkbox.checked) {
                    const keyInput = row.querySelector('.param-key');
                    const valueInput = row.querySelector('.param-value');
                    if (keyInput && valueInput && keyInput.value.trim()) {
                        searchParams.append(keyInput.value.trim(), valueInput.value.trim());
                    }
                }
            });
            return searchParams.toString();
        }

        function updateUrlInput() {
            if (isUpdatingUrl) return;
            isUpdatingUrl = true;
            try {
                let url = urlInput.value || '';
                const queryString = buildQueryString();
                url = url.replace(/\?[^#]*/, '');
                if (queryString) url = `${url}?${queryString}`;
                urlInput.value = url;
            } finally {
                isUpdatingUrl = false;
            }
        }

        function addParamRow(param = { key: '', value: '', description: '' }) {
            const row = document.createElement('tr');
            row.innerHTML = `
                <td class="text-center align-middle">
                    <input type="checkbox" class="form-check-input url-param-checkbox" checked>
                </td>
                <td><input type="text" class="form-control param-key" value="${param.key}" placeholder="Key"></td>
                <td><input type="text" class="form-control param-value" value="${param.value}" placeholder="Value"></td>
                <td><input type="text" class="form-control param-description" value="${param.description}" placeholder="Description"></td>
                <td class="text-center align-middle">
                    <button type="button" class="btn btn-sm btn-link text-danger p-0 delete-param-btn">
                        <i class="bi bi-trash"></i>
                    </button>
                </td>
            `;

            const keyInput = row.querySelector('.param-key');
            const valueInput = row.querySelector('.param-value');
            const checkbox = row.querySelector('.url-param-checkbox');
            const deleteBtn = row.querySelector('.delete-param-btn');

            keyInput.addEventListener('input', updateUrlInput);
            valueInput.addEventListener('input', updateUrlInput);
            checkbox.addEventListener('change', updateUrlInput);
            deleteBtn.addEventListener('click', () => {
                row.remove();
                updateUrlInput();
            });

            paramsContainer.appendChild(row);
        }

        function updateParamsTable() {
            if (isUpdatingUrl) return;
            paramsContainer.innerHTML = '';
            const params = parseUrlParams(urlInput.value);
            if (params.length > 0) {
                params.forEach(param => addParamRow(param));
            } else {
                addParamRow();
            }
        }

        function parseParamsFromTextArea() {
            const params = [];
            const lines = paramsTextArea.value.trim().split('\n');
            for (const line of lines) {
                if (line.includes(':')) {
                    const [key, value] = line.split(':', 2);
                    params.push({
                        key: key.trim(),
                        value: value.trim(),
                        description: ''
                    });
                }
            }
            if (params.length === 0) {
                params.push({ key: '', value: '', description: '' });
            }
            return params;
        }

        function updateParamsTextArea() {
            const rows = paramsContainer.querySelectorAll('tr');
            const lines = [];
            rows.forEach(row => {
                const checkbox = row.querySelector('input[type="checkbox"]');
                if (checkbox && checkbox.checked) {
                    const keyInput = row.querySelector('.param-key');
                    const valueInput = row.querySelector('.param-value');
                    if (keyInput && valueInput && keyInput.value.trim()) {
                        lines.push(`${keyInput.value.trim()}:${valueInput.value.trim()}`);
                    }
                }
            });
            paramsTextArea.value = lines.join('\n');
        }

        // 监听标签切换事件
        const paramsTableTab = document.getElementById('params-table-tab');
        const paramsTextTab = document.getElementById('params-text-tab');

        // 切换到文本模式时更新文本区域
        paramsTextTab.addEventListener('shown.bs.tab', function () {
            updateParamsTextArea();
        });

        // 切换到表格模式时更新表格
        paramsTableTab.addEventListener('shown.bs.tab', function () {
            paramsContainer.innerHTML = '';
            const params = parseParamsFromTextArea();
            params.forEach(param => addParamRow(param));
            updateUrlInput();
        });

        updateParamsTable();
        urlInput.addEventListener('input', () => {
            if (!isUpdatingUrl) updateParamsTable();
        });
        addParamBtn.addEventListener('click', () => {
            addParamRow();
            updateUrlInput();
        });
        selectAllCheckbox.addEventListener('change', () => {
            paramsContainer.querySelectorAll('.url-param-checkbox').forEach(cb => {
                cb.checked = selectAllCheckbox.checked;
            });
            updateUrlInput();
        });
        bulkEditBtn.addEventListener('click', () => {
            BulkEditManager.show('url-params', '#url-params-container');
        });
    }

    // 请求头表格初始化
    function initHeadersTable() {
        const textarea = document.getElementById(TEST_CASE_FORM_FIELD_IDS.requestHeadersJson);
        const headersContainer = document.getElementById('headers-container');
        const addHeaderBtn = document.getElementById('add-header-btn');
        const selectAllCheckbox = document.getElementById('select-all-headers');
        const bulkEditBtn = document.getElementById('bulk-edit-headers-btn');
        const headersTextArea = document.getElementById('headers-text-area');

        function parseHeaders() {
            const headers = [];
            if (textarea.value) {
                try {
                    const headersObj = JSON.parse(textarea.value);
                    for (const [key, value] of Object.entries(headersObj)) {
                        headers.push({ key, value, description: '' });
                    }
                } catch (e) {
                    console.error('Error parsing headers:', e);
                }
            }
            if (headers.length === 0) {
                headers.push({ key: '', value: '', description: '' });
            }
            return headers;
        }

        function updateHeadersTextarea() {
            const rows = headersContainer.querySelectorAll('tr');
            const headers = {};
            rows.forEach(row => {
                const checkbox = row.querySelector('input[type="checkbox"]');
                if (checkbox && checkbox.checked) {
                    const keyInput = row.querySelector('.header-key');
                    const valueInput = row.querySelector('.header-value');
                    if (keyInput && valueInput && keyInput.value.trim()) {
                        headers[keyInput.value.trim()] = valueInput.value.trim();
                    }
                }
            });
            textarea.value = JSON.stringify(headers, null, 2);
        }

        function addHeaderRow(header = { key: '', value: '', description: '' }) {
            const row = document.createElement('tr');
            row.innerHTML = `
                <td class="text-center align-middle">
                    <input type="checkbox" class="form-check-input header-checkbox" checked>
                </td>
                <td><input type="text" class="form-control header-key" value="${header.key}" placeholder="Key"></td>
                <td><input type="text" class="form-control header-value" value="${header.value}" placeholder="Value"></td>
                <td><input type="text" class="form-control header-description" value="${header.description}" placeholder="Description"></td>
                <td class="text-center align-middle">
                    <button type="button" class="btn btn-sm btn-link text-danger p-0 delete-header-btn">
                        <i class="bi bi-trash"></i>
                    </button>
                </td>
            `;

            const keyInput = row.querySelector('.header-key');
            const valueInput = row.querySelector('.header-value');
            const checkbox = row.querySelector('.header-checkbox');
            const deleteBtn = row.querySelector('.delete-header-btn');

            keyInput.addEventListener('input', updateHeadersTextarea);
            valueInput.addEventListener('input', updateHeadersTextarea);
            checkbox.addEventListener('change', updateHeadersTextarea);
            deleteBtn.addEventListener('click', () => {
                row.remove();
                updateHeadersTextarea();
            });

            headersContainer.appendChild(row);
        }

        const headers = parseHeaders();
        headers.forEach(header => addHeaderRow(header));

        addHeaderBtn.addEventListener('click', () => {
            addHeaderRow();
            updateHeadersTextarea();
        });
        selectAllCheckbox.addEventListener('change', () => {
            headersContainer.querySelectorAll('.header-checkbox').forEach(cb => {
                cb.checked = selectAllCheckbox.checked;
            });
            updateHeadersTextarea();
        });
        bulkEditBtn.addEventListener('click', () => {
            BulkEditManager.show('headers', '#headers-container');
        });

        window.TestCaseTables = window.TestCaseTables || {};
        window.TestCaseTables.setHeaders = function (headersObj) {
            headersContainer.innerHTML = '';
            const entries = Object.entries(headersObj || {});
            if (entries.length === 0) {
                addHeaderRow();
            } else {
                entries.forEach(([key, value]) => addHeaderRow({ key, value, description: '' }));
                addHeaderRow();
            }
            updateHeadersTextarea();
            updateHeadersTextArea();
        };
        window.TestCaseTables.getHeaders = function () {
            try {
                const parsed = JSON.parse(textarea.value || '{}');
                return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
            } catch (e) {
                return {};
            }
        };

        function updateHeadersTextArea() {
            const headers = {};
            headersContainer.querySelectorAll('tr').forEach(row => {
                const checkbox = row.querySelector('input[type="checkbox"]');
                if (checkbox && checkbox.checked) {
                    const keyInput = row.querySelector('.header-key');
                    const valueInput = row.querySelector('.header-value');
                    if (keyInput && valueInput && keyInput.value.trim()) {
                        headers[keyInput.value.trim()] = valueInput.value.trim();
                    }
                }
            });
            let textLines = [];
            for (const [key, value] of Object.entries(headers)) {
                textLines.push(`${key}: ${value}`);
            }
            headersTextArea.value = textLines.join('\n');
        }

        function parseHeadersFromText() {
            const lines = headersTextArea.value.trim().split('\n');
            const headers = [];
            lines.forEach(line => {
                if (line.includes(':')) {
                    const [key, ...valueParts] = line.split(':');
                    headers.push({ key: key.trim(), value: valueParts.join(':').trim(), description: '' });
                }
            });
            return headers;
        }

        // 监听标签切换事件
        const headersTableTab = document.getElementById('headers-table-tab');
        const headersTextTab = document.getElementById('headers-text-tab');

        // 切换到文本模式时更新文本区域
        headersTextTab.addEventListener('shown.bs.tab', function () {
            updateHeadersTextArea();
        });

        // 切换到表格模式时更新表格
        headersTableTab.addEventListener('shown.bs.tab', function () {
            headersContainer.innerHTML = '';
            const headers = parseHeadersFromText();
            if (headers.length > 0) {
                headers.forEach(header => addHeaderRow(header));
            } else {
                addHeaderRow();
            }
            updateHeadersTextarea();
        });
    }

    // Form Data 表格初始化 - 优化版
    function initFormDataTable() {
        const textarea = document.getElementById(TEST_CASE_FORM_FIELD_IDS.requestBodyFormData);
        const paramsContainer = document.getElementById('form-data-params');
        const addParamBtn = document.getElementById('add-form-data-btn');
        const selectAllCheckbox = document.getElementById('select-all-form-data');
        const formDataTextArea = document.getElementById('form-data-text-area');

        // 智能类型推断和存储
        class TypeManager {
            constructor() {
                this.typeStore = new Map();
            }

            // 智能推断类型
            inferType(value) {
                if (value === '' || value === undefined || value === null) {
                    return 'Text';
                }

                // 检查是否为数字（包括整数、小数、科学计数法）
                if (!isNaN(value) && value.trim() !== '') {
                    // 排除以0开头的非零数字（可能是字符串）
                    if (value.match(/^0[0-9]/)) {
                        return 'Text';
                    }
                    return 'Number';
                }

                // 检查是否为文件（基于常见的文件扩展名模式）
                const filePattern = /\.(txt|pdf|doc|docx|xls|xlsx|jpg|jpeg|png|gif|zip|rar|tar|gz|json|xml|csv|log|md)$/i;
                if (filePattern.test(value) && !value.includes(' ') && !value.includes('=')) {
                    return 'File';
                }

                // 检查是否为布尔值
                const lowerValue = value.toLowerCase();
                if (lowerValue === 'true' || lowerValue === 'false' || lowerValue === 'yes' || lowerValue === 'no') {
                    return 'Text'; // 保持为Text，但用户可以手动改为Boolean
                }

                return 'Text';
            }

            // 设置类型
            setType(key, type) {
                if (key && key.trim()) {
                    this.typeStore.set(key.trim(), type);
                }
            }

            // 获取类型
            getType(key) {
                if (!key || !key.trim()) return 'Text';
                return this.typeStore.get(key.trim()) || 'Text';
            }

            // 删除类型
            deleteType(key) {
                if (key && key.trim()) {
                    this.typeStore.delete(key.trim());
                }
            }

            // 键名更新
            updateKey(oldKey, newKey, currentType) {
                if (oldKey && oldKey.trim()) {
                    this.typeStore.delete(oldKey.trim());
                }
                if (newKey && newKey.trim()) {
                    this.typeStore.set(newKey.trim(), currentType);
                }
            }
        }

        const typeManager = new TypeManager();

        // 解析初始数据
        function parseParams() {
            const params = [];
            if (textarea.value) {
                const lines = textarea.value.trim().split('\n');
                for (const line of lines) {
                    if (line.includes('=')) {
                        const [key, ...valueParts] = line.split('=');
                        const trimmedKey = key.trim();
                        const value = valueParts.join('=').trim();

                        // 智能推断类型
                        let type = typeManager.inferType(value);

                        // 如果是文件类型，更新类型存储
                        if (type === 'File') {
                            typeManager.setType(trimmedKey, 'File');
                        }

                        params.push({
                            key: trimmedKey,
                            value: value,
                            type: type,
                            description: ''
                        });
                    }
                }
            }
            if (params.length === 0) {
                params.push({
                    key: '',
                    value: '',
                    type: 'Text',
                    description: ''
                });
            }
            return params;
        }

        // 更新textarea
        function updateTextarea() {
            const rows = paramsContainer.querySelectorAll('tr');
            const lines = [];

            rows.forEach(row => {
                const checkbox = row.querySelector('input[type="checkbox"]');
                if (checkbox && checkbox.checked) {
                    const keyInput = row.querySelector('.form-key');
                    const typeSelect = row.querySelector('.form-type');
                    const valueContainer = row.querySelector('.value-container');

                    if (keyInput && keyInput.value.trim()) {
                        let value = '';
                        const key = keyInput.value.trim();
                        const type = typeSelect.value;

                        if (type === 'File') {
                            const fileInput = valueContainer.querySelector('.file-input');
                            const fileInfo = valueContainer.querySelector('.file-info');
                            if (fileInput && fileInfo) {
                                if (fileInput.files.length > 0) {
                                    value = fileInput.files[0].name;
                                } else {
                                    value = fileInfo.textContent.replace('已上传: ', '');
                                }
                            } else {
                                const textInput = valueContainer.querySelector('.text-input');
                                if (textInput) {
                                    value = textInput.value;
                                }
                            }
                        } else {
                            const textInput = valueContainer.querySelector('.text-input');
                            const numberInput = valueContainer.querySelector('.number-input');

                            if (type === 'Number' && numberInput) {
                                value = numberInput.value;
                            } else if (textInput) {
                                value = textInput.value;
                            }
                        }

                        if (value !== undefined && value !== null) {
                            lines.push(`${key}=${value}`);
                        }

                        // 更新类型存储
                        typeManager.setType(key, type);
                    }
                }
            });

            textarea.value = lines.join('\n');
        }

        // 创建值输入控件
        function createValueInput(type, currentValue = '', isExistingFile = false) {
            const container = document.createElement('div');
            container.className = 'value-container';

            if (type === 'File') {
                container.innerHTML = `
                    <div class="file-upload-wrapper">
                        <div class="input-group">
                            <input type="file" class="form-control file-input" style="display: none;">
                            <input type="text" class="form-control text-input"
                                   value="${currentValue}"
                                   placeholder="选择文件或输入文件名"
                                   readonly>
                            <button type="button" class="btn btn-outline-secondary file-browse-btn">
                                <i class="bi bi-folder2-open"></i>
                            </button>
                        </div>
                        ${currentValue && isExistingFile ? `<div class="file-info small text-muted mt-1">已上传: ${currentValue}</div>` : ''}
                        <div class="file-upload-progress" style="display: none; margin-top: 5px;">
                            <div class="progress" style="height: 5px;">
                                <div class="progress-bar" role="progressbar" style="width: 0%"></div>
                            </div>
                            <div class="upload-status small text-muted mt-1"></div>
                        </div>
                    </div>
                `;

                const fileInput = container.querySelector('.file-input');
                const textInput = container.querySelector('.text-input');
                const browseBtn = container.querySelector('.file-browse-btn');
                const progressDiv = container.querySelector('.file-upload-progress');
                const progressBar = container.querySelector('.progress-bar');
                const uploadStatus = container.querySelector('.upload-status');

                browseBtn.addEventListener('click', () => {
                    fileInput.click();
                });

                fileInput.addEventListener('change', async function() {
                    if (this.files.length > 0) {
                        const file = this.files[0];
                        textInput.value = file.name;

                        progressDiv.style.display = 'block';
                        progressBar.style.width = '0%';
                        uploadStatus.textContent = '正在上传...';

                        try {
                            const result = await fileUploadManager.uploadFile(file, Date.now().toString());

                            if (result.success) {
                                progressBar.style.width = '100%';
                                uploadStatus.textContent = '上传成功';
                                textInput.value = result.fileName;

                                const fileInfo = container.querySelector('.file-info');
                                if (fileInfo) {
                                    fileInfo.textContent = `已上传: ${result.fileName}`;
                                } else {
                                    const newFileInfo = document.createElement('div');
                                    newFileInfo.className = 'file-info small text-muted mt-1';
                                    newFileInfo.textContent = `已上传: ${result.fileName}`;
                                    container.appendChild(newFileInfo);
                                }

                                setTimeout(() => {
                                    updateTextarea();
                                }, 500);
                            } else {
                                uploadStatus.textContent = `上传失败: ${result.error}`;
                                progressBar.classList.add('bg-danger');
                            }
                        } catch (error) {
                            uploadStatus.textContent = `上传失败: ${error.message}`;
                            progressBar.classList.add('bg-danger');
                        }
                    }
                });

                // 如果已有文件值，添加输入事件监听
                if (textInput) {
                    textInput.addEventListener('input', updateTextarea);
                }
            } else {
                const inputType = type === 'Number' ? 'number' : 'text';
                const inputClass = type === 'Number' ? 'number-input' : 'text-input';
                const inputValue = type === 'Number' ? (currentValue || '') : currentValue;

                container.innerHTML = `
                    <input type="${inputType}"
                           class="form-control ${inputClass}"
                           value="${inputValue}"
                           placeholder="输入值">
                `;

                const input = container.querySelector('input');
                input.addEventListener('input', updateTextarea);
            }

            return container;
        }

        // 添加参数行
        function addParamRow(param = { key: '', value: '', type: 'Text', description: '' }) {
            const row = document.createElement('tr');
            const rowId = Date.now().toString();

            // 确定初始类型：优先使用存储的类型，然后是参数类型
            const initialKey = param.key.trim();
            const storedType = typeManager.getType(initialKey);
            const initialType = storedType || param.type || 'Text';

            // 检查是否为已存在的文件
            const isExistingFile = initialType === 'File' && param.value && param.value.trim() !== '';

            row.innerHTML = `
                <td class="text-center align-middle">
                    <input type="checkbox" class="form-check-input form-data-checkbox" checked>
                </td>
                <td><input type="text" class="form-control form-key" value="${param.key}" placeholder="Key"></td>
                <td>
                    <select class="form-select form-type">
                        <option value="Text" ${initialType === 'Text' ? 'selected' : ''}>Text</option>
                        <option value="File" ${initialType === 'File' ? 'selected' : ''}>File</option>
                        <option value="Number" ${initialType === 'Number' ? 'selected' : ''}>Number</option>
                    </select>
                </td>
                <td class="value-cell"></td>
                <td><input type="text" class="form-control form-description" value="${param.description}" placeholder="Description"></td>
                <td class="text-center align-middle">
                    <button type="button" class="btn btn-sm btn-link text-danger p-0 delete-param-btn">
                        <i class="bi bi-trash"></i>
                    </button>
                </td>
            `;

            const keyInput = row.querySelector('.form-key');
            const typeSelect = row.querySelector('.form-type');
            const valueCell = row.querySelector('.value-cell');
            const descriptionInput = row.querySelector('.form-description');
            const checkbox = row.querySelector('.form-data-checkbox');
            const deleteBtn = row.querySelector('.delete-param-btn');

            // 创建初始值输入
            const valueContainer = createValueInput(initialType, param.value, isExistingFile);
            valueCell.appendChild(valueContainer);

            // 事件监听
            let oldKey = initialKey;

            keyInput.addEventListener('input', function() {
                const newKey = this.value.trim();
                typeManager.updateKey(oldKey, newKey, typeSelect.value);
                oldKey = newKey;
                updateTextarea();
            });

            descriptionInput.addEventListener('input', updateTextarea);
            checkbox.addEventListener('change', updateTextarea);

            // 类型切换事件
            typeSelect.addEventListener('change', function() {
                const currentKey = keyInput.value.trim();
                const newType = this.value;

                // 获取当前值
                let currentValue = '';
                const currentValueContainer = valueCell.querySelector('.value-container');

                if (currentValueContainer) {
                    if (newType === 'File') {
                        const textInput = currentValueContainer.querySelector('.text-input');
                        const numberInput = currentValueContainer.querySelector('.number-input');

                        if (textInput) {
                            currentValue = textInput.value;
                        } else if (numberInput) {
                            currentValue = numberInput.value;
                        }
                    } else if (newType === 'Number') {
                        const textInput = currentValueContainer.querySelector('.text-input');
                        const fileInput = currentValueContainer.querySelector('.file-input');

                        if (textInput) {
                            currentValue = textInput.value;
                        } else if (fileInput) {
                            const fileInfo = currentValueContainer.querySelector('.file-info');
                            currentValue = fileInfo ? fileInfo.textContent.replace('已上传: ', '') : '';
                        }
                    } else {
                        const numberInput = currentValueContainer.querySelector('.number-input');
                        const fileInput = currentValueContainer.querySelector('.file-input');
                        const textInput = currentValueContainer.querySelector('.text-input');

                        if (numberInput) {
                            currentValue = numberInput.value;
                        } else if (fileInput) {
                            const fileInfo = currentValueContainer.querySelector('.file-info');
                            currentValue = fileInfo ? fileInfo.textContent.replace('已上传: ', '') : '';
                        } else if (textInput) {
                            currentValue = textInput.value;
                        }
                    }
                }

                // 清除旧容器，创建新容器
                valueCell.innerHTML = '';
                const newValueContainer = createValueInput(newType, currentValue, newType === 'File' && currentValue);
                valueCell.appendChild(newValueContainer);

                // 更新类型存储
                typeManager.setType(currentKey, newType);
                updateTextarea();
            });

            deleteBtn.addEventListener('click', () => {
                const key = keyInput.value.trim();
                typeManager.deleteType(key);
                row.remove();
                updateTextarea();
            });

            paramsContainer.appendChild(row);
            return row;
        }

        // 加载初始数据
        const params = parseParams();
        params.forEach(param => {
            addParamRow(param);
        });

        // 初始化后立即更新一次textarea
        setTimeout(() => {
            updateTextarea();
        }, 100);

        addParamBtn.addEventListener('click', () => {
            addParamRow();
            updateTextarea();
        });

        selectAllCheckbox.addEventListener('change', () => {
            paramsContainer.querySelectorAll('.form-data-checkbox').forEach(cb => {
                cb.checked = selectAllCheckbox.checked;
            });
        });

        function updateFormDataTextArea() {
            const lines = [];
            paramsContainer.querySelectorAll('tr').forEach(row => {
                const checkbox = row.querySelector('input[type="checkbox"]');
                if (checkbox && checkbox.checked) {
                    const keyInput = row.querySelector('.form-key');
                    const typeSelect = row.querySelector('.form-type');
                    const valueContainer = row.querySelector('.value-container');

                    if (keyInput && keyInput.value.trim()) {
                        let value = '';

                        if (typeSelect.value === 'File') {
                            const fileInput = valueContainer.querySelector('.file-input');
                            const fileInfo = valueContainer.querySelector('.file-info');
                            if (fileInput && fileInfo) {
                                if (fileInput.files.length > 0) {
                                    value = fileInput.files[0].name;
                                } else {
                                    value = fileInfo.textContent.replace('已上传: ', '');
                                }
                            } else {
                                const textInput = valueContainer.querySelector('.text-input');
                                if (textInput) {
                                    value = textInput.value;
                                }
                            }
                        } else {
                            const textInput = valueContainer.querySelector('.text-input');
                            const numberInput = valueContainer.querySelector('.number-input');

                            if (typeSelect.value === 'Number' && numberInput) {
                                value = numberInput.value;
                            } else if (textInput) {
                                value = textInput.value;
                            }
                        }

                        if (value !== undefined) {
                            lines.push(`${keyInput.value.trim()}=${value}`);
                        }
                    }
                }
            });
            formDataTextArea.value = lines.join('\n');
        }

        function parseFormDataFromText() {
            const lines = formDataTextArea.value.trim().split('\n');
            const params = [];
            lines.forEach(line => {
                if (line.includes('=')) {
                    const [key, ...valueParts] = line.split('=');
                    const trimmedKey = key.trim();
                    const value = valueParts.join('=').trim();

                    // 使用智能类型推断
                    const inferredType = typeManager.inferType(value);
                    // 优先使用存储的类型，其次使用推断类型
                    const storedType = typeManager.getType(trimmedKey);
                    const type = storedType || inferredType;

                    params.push({
                        key: trimmedKey,
                        value: value,
                        type: type,
                        description: ''
                    });

                    // 更新类型存储
                    typeManager.setType(trimmedKey, type);
                }
            });
            return params;
        }

        // 监听标签切换事件
        const formDataTableTab = document.getElementById('form-data-table-tab');
        const formDataTextTab = document.getElementById('form-data-text-tab');

        // 切换到文本模式时更新文本区域
        formDataTextTab.addEventListener('shown.bs.tab', function () {
            updateFormDataTextArea();
        });

        // 切换到表格模式时更新表格
        formDataTableTab.addEventListener('shown.bs.tab', function () {
            paramsContainer.innerHTML = '';
            const params = parseFormDataFromText();
            if (params.length > 0) {
                params.forEach(param => addParamRow(param));
            } else {
                addParamRow();
            }
            updateTextarea();
        });

        // 添加批量编辑按钮事件监听
        document.getElementById('bulk-edit-form-data-btn')?.addEventListener('click', () => {
            BulkEditManager.show('form-data', '#form-data-params');
        });

        window.TestCaseTables = window.TestCaseTables || {};
        window.TestCaseTables.setFormData = function (data) {
            paramsContainer.innerHTML = '';
            const entries = Object.entries(data || {});
            if (entries.length === 0) {
                addParamRow();
            } else {
                entries.forEach(([key, value]) => addParamRow({ key, value, type: 'Text', description: '' }));
                addParamRow();
            }
            updateTextarea();
            updateFormDataTextArea();
        };
        window.TestCaseTables.getFormData = function () {
            const result = {};
            (textarea.value || '').split('\n').forEach(line => {
                if (line.includes('=')) {
                    const [key, ...rest] = line.split('=');
                    if (key.trim()) result[key.trim()] = rest.join('=').trim();
                }
            });
            return result;
        };
    }

    // 提取参数表格初始化
    function initExtractParamsTable() {
        const textarea = document.getElementById(TEST_CASE_FORM_FIELD_IDS.extractParamsJson);
        const container = document.getElementById('extract-container');
        const addBtn = document.getElementById('add-extract-btn');
        const selectAllCheckbox = document.getElementById('select-all-extract');
        const bulkEditBtn = document.getElementById('bulk-edit-extract-btn');
        const extractTextArea = document.getElementById('extract-text-area');

        function parseExtractParams() {
            const params = [];
            if (textarea.value) {
                try {
                    const parsed = JSON.parse(textarea.value);
                    if (Array.isArray(parsed)) {
                        parsed.forEach(item => {
                            params.push({
                                name: item.name || '',
                                path: item.path || '',
                                description: item.description || ''
                            });
                        });
                    }
                } catch (e) {
                    console.error('Error parsing extract params:', e);
                }
            }
            if (params.length === 0) {
                params.push({ name: '', path: '', description: '' });
            }
            return params;
        }

        function updateTextarea() {
            const rows = container.querySelectorAll('tr');
            const params = [];
            rows.forEach(row => {
                const checkbox = row.querySelector('input[type="checkbox"]');
                if (checkbox && checkbox.checked) {
                    const nameInput = row.querySelector('.extract-name');
                    const pathInput = row.querySelector('.extract-path');
                    if (nameInput && pathInput && nameInput.value.trim()) {
                        params.push({
                            name: nameInput.value.trim(),
                            path: pathInput.value.trim(),
                            description: row.querySelector('.extract-description')?.value.trim() || ''
                        });
                    }
                }
            });
            textarea.value = JSON.stringify(params, null, 2);
        }

        function addRow(param = { name: '', path: '', description: '' }) {
            const row = document.createElement('tr');
            row.innerHTML = `
                <td class="text-center align-middle">
                    <input type="checkbox" class="form-check-input extract-checkbox" checked>
                </td>
                <td><input type="text" class="form-control extract-name" value="${param.name}" placeholder="Name"></td>
                <td><input type="text" class="form-control extract-path font-monospace" value="${param.path}" placeholder="$.data.field"></td>
                <td><input type="text" class="form-control extract-description" value="${param.description}" placeholder="Description"></td>
                <td class="text-center align-middle">
                    <button type="button" class="btn btn-sm btn-link text-danger p-0 delete-param-btn">
                        <i class="bi bi-trash"></i>
                    </button>
                </td>
            `;

            const inputs = row.querySelectorAll('input');
            inputs.forEach(input => input.addEventListener('change', updateTextarea));

            const deleteBtn = row.querySelector('.delete-param-btn');
            deleteBtn.addEventListener('click', () => {
                row.remove();
                updateTextarea();
            });

            container.appendChild(row);
        }

        const params = parseExtractParams();
        params.forEach(param => addRow(param));

        addBtn.addEventListener('click', () => {
            addRow();
            updateTextarea();
        });
        selectAllCheckbox.addEventListener('change', () => {
            container.querySelectorAll('.extract-checkbox').forEach(cb => {
                cb.checked = selectAllCheckbox.checked;
            });
        });
        bulkEditBtn.addEventListener('click', () => {
            BulkEditManager.show('extract', '#extract-container');
        });

        window.TestCaseTables = window.TestCaseTables || {};
        window.TestCaseTables.setExtractParams = function (params) {
            container.innerHTML = '';
            const list = Array.isArray(params) ? params : [];
            if (list.length === 0) {
                addRow();
            } else {
                list.forEach(param => addRow(param));
                addRow();
            }
            updateTextarea();
            updateExtractTextArea();
        };
        window.TestCaseTables.getExtractParams = function () {
            try {
                const parsed = JSON.parse(textarea.value || '[]');
                return Array.isArray(parsed) ? parsed : [];
            } catch (e) {
                return [];
            }
        };

        function updateExtractTextArea() {
            const params = [];
            container.querySelectorAll('tr').forEach(row => {
                const checkbox = row.querySelector('input[type="checkbox"]');
                if (checkbox && checkbox.checked) {
                    const nameInput = row.querySelector('.extract-name');
                    const pathInput = row.querySelector('.extract-path');
                    if (nameInput && pathInput && nameInput.value.trim()) {
                        params.push({
                            name: nameInput.value.trim(),
                            path: pathInput.value.trim(),
                            description: row.querySelector('.extract-description')?.value.trim() || ''
                        });
                    }
                }
            });
            extractTextArea.value = JSON.stringify(params, null, 2);
        }

        function parseExtractFromText() {
            try {
                return JSON.parse(extractTextArea.value);
            } catch (e) {
                console.error('Error parsing extract JSON:', e);
                return [];
            }
        }

        // 监听标签切换事件
        const extractTableTab = document.getElementById('extract-table-tab');
        const extractTextTab = document.getElementById('extract-text-tab');

        // 切换到文本模式时更新文本区域
        extractTextTab.addEventListener('shown.bs.tab', function () {
            updateExtractTextArea();
        });

        // 切换到表格模式时更新表格
        extractTableTab.addEventListener('shown.bs.tab', function () {
            container.innerHTML = '';
            const params = parseExtractFromText();
            if (params.length > 0) {
                params.forEach(param => addRow(param));
            } else {
                addRow();
            }
            updateTextarea();
        });
    }

    // 断言表格初始化
    function initValidationRulesTable() {
        const textarea = document.getElementById(TEST_CASE_FORM_FIELD_IDS.validationRulesJson);
        const container = document.getElementById('validation-container');
        const addBtn = document.getElementById('add-validation-btn');
        const selectAllCheckbox = document.getElementById('select-all-validation');
        const bulkEditBtn = document.getElementById('bulk-edit-validation-btn');
        const validationTextArea = document.getElementById('validation-text-area');

        function parseValidationRules() {
            const rules = [];
            if (textarea.value) {
                try {
                    const parsed = JSON.parse(textarea.value);
                    if (Array.isArray(parsed)) {
                        parsed.forEach(rule => {
                            const validator = Object.keys(rule)[0];
                            const value = rule[validator];
                            rules.push({
                                validator,
                                path: Array.isArray(value) ? value[0] : '',
                                type: rule.type || 'String',
                                value: Array.isArray(value) ? value[1] : value,
                                description: rule.description || ''
                            });
                        });
                    }
                } catch (e) {
                    console.error('Error parsing validation rules:', e);
                }
            }
            if (rules.length === 0) {
                rules.push({ validator: 'eq', path: '', type: 'String', value: '', description: '' });
            }
            return rules;
        }

        function updateTextarea() {
            const rows = container.querySelectorAll('tr');
            const rules = [];
            rows.forEach(row => {
                const checkbox = row.querySelector('input[type="checkbox"]');
                if (checkbox && checkbox.checked) {
                    const typeInput = row.querySelector('.validation-type');
                    const pathInput = row.querySelector('.validation-path');
                    const valueTypeInput = row.querySelector('.validation-value-type');
                    const valueInput = row.querySelector('.validation-value');

                    if (typeInput && pathInput && valueInput) {
                        const validator = typeInput.value;
                        const path = pathInput.value.trim();
                        const valueType = valueTypeInput ? valueTypeInput.value : 'String';
                        let value = valueInput.value.trim();

                        if (value) {
                            if (valueType === 'Number') {
                                value = parseFloat(value) || 0;
                            } else if (valueType === 'Boolean') {
                                value = value.toLowerCase() === 'true' || value === '1';
                            } else if (valueType === 'Null') {
                                value = null;
                            }
                        }

                        if (path || value !== '') {
                            const rule = {};
                            if (path && value !== '') {
                                rule[validator] = [path, value];
                            } else if (path) {
                                rule[validator] = [path];
                            } else {
                                rule[validator] = [value];
                            }
                            rule.type = valueType;
                            rule.description = row.querySelector('.validation-description')?.value.trim() || '';
                            rules.push(rule);
                        }
                    }
                }
            });
            textarea.value = JSON.stringify(rules, null, 2);
        }

        function addRow(rule = { validator: 'eq', path: '', type: 'String', value: '', description: '' }) {
            const row = document.createElement('tr');
            row.innerHTML = `
                <td class="text-center align-middle">
                    <input type="checkbox" class="form-check-input validation-checkbox" checked>
                </td>
                <td>
                    <select class="form-select validation-type">
                        <option value="eq" ${rule.validator === 'eq' ? 'selected' : ''}>Equals</option>
                        <option value="ne" ${rule.validator === 'ne' ? 'selected' : ''}>Not Equals</option>
                        <option value="gt" ${rule.validator === 'gt' ? 'selected' : ''}>Greater Than</option>
                        <option value="lt" ${rule.validator === 'lt' ? 'selected' : ''}>Less Than</option>
                        <option value="contains" ${rule.validator === 'contains' ? 'selected' : ''}>Contains</option>
                        <option value="regex" ${rule.validator === 'regex' ? 'selected' : ''}>Regex</option>
                    </select>
                </td>
                <td><input type="text" class="form-control validation-path font-monospace" value="${rule.path}" placeholder="$.data.field"></td>
                <td>
                    <select class="form-select validation-value-type">
                        <option value="String" ${rule.type === 'String' ? 'selected' : ''}>String</option>
                        <option value="Number" ${rule.type === 'Number' ? 'selected' : ''}>Number</option>
                        <option value="Boolean" ${rule.type === 'Boolean' ? 'selected' : ''}>Boolean</option>
                        <option value="Null" ${rule.type === 'Null' ? 'selected' : ''}>Null</option>
                    </select>
                </td>
                <td><input type="text" class="form-control validation-value" value="${rule.value}" placeholder="Expected Value"></td>
                <td><input type="text" class="form-control validation-description" value="${rule.description}" placeholder="Description"></td>
                <td class="text-center align-middle">
                    <button type="button" class="btn btn-sm btn-link text-danger p-0 delete-param-btn">
                        <i class="bi bi-trash"></i>
                    </button>
                </td>
            `;

            const inputs = row.querySelectorAll('input, select');
            inputs.forEach(input => input.addEventListener('change', updateTextarea));

            const deleteBtn = row.querySelector('.delete-param-btn');
            deleteBtn.addEventListener('click', () => {
                row.remove();
                updateTextarea();
            });

            container.appendChild(row);
        }

        const rules = parseValidationRules();
        rules.forEach(rule => addRow(rule));

        addBtn.addEventListener('click', () => {
            addRow();
            updateTextarea();
        });
        selectAllCheckbox.addEventListener('change', () => {
            container.querySelectorAll('.validation-checkbox').forEach(cb => {
                cb.checked = selectAllCheckbox.checked;
            });
        });
        bulkEditBtn.addEventListener('click', () => {
            BulkEditManager.show('validation', '#validation-container');
        });

        window.TestCaseTables = window.TestCaseTables || {};
        window.TestCaseTables.setValidationRules = function (rows) {
            container.innerHTML = '';
            const list = Array.isArray(rows) ? rows : [];
            if (list.length === 0) {
                addRow();
            } else {
                list.forEach(row => addRow(row));
                addRow();
            }
            updateTextarea();
            updateValidationTextArea();
        };
        window.TestCaseTables.getValidationRules = function () {
            try {
                const parsed = JSON.parse(textarea.value || '[]');
                return Array.isArray(parsed) ? parsed : [];
            } catch (e) {
                return [];
            }
        };

        function updateValidationTextArea() {
            const rules = [];
            container.querySelectorAll('tr').forEach(row => {
                const checkbox = row.querySelector('input[type="checkbox"]');
                if (checkbox && checkbox.checked) {
                    const typeInput = row.querySelector('.validation-type');
                    const pathInput = row.querySelector('.validation-path');
                    const valueTypeInput = row.querySelector('.validation-value-type');
                    const valueInput = row.querySelector('.validation-value');
                    if (typeInput && pathInput && valueInput) {
                        const validator = typeInput.value;
                        const path = pathInput.value.trim();
                        const valueType = valueTypeInput ? valueTypeInput.value : 'String';
                        let value = valueInput.value.trim();

                        if (value) {
                            if (valueType === 'Number') {
                                value = parseFloat(value) || 0;
                            } else if (valueType === 'Boolean') {
                                value = value.toLowerCase() === 'true' || value === '1';
                            } else if (valueType === 'Null') {
                                value = null;
                            }
                        }

                        if (path || value !== '') {
                            const rule = {};
                            if (path && value !== '') {
                                rule[validator] = [path, value];
                            } else if (path) {
                                rule[validator] = [path];
                            } else {
                                rule[validator] = [value];
                            }
                            rule.type = valueType;
                            rule.description = row.querySelector('.validation-description')?.value.trim() || '';
                            rules.push(rule);
                        }
                    }
                }
            });
            validationTextArea.value = JSON.stringify(rules, null, 2);
        }

        function parseValidationFromText() {
            try {
                return JSON.parse(validationTextArea.value);
            } catch (e) {
                console.error('Error parsing validation JSON:', e);
                return [];
            }
        }

        // 监听标签切换事件
        const validationTableTab = document.getElementById('validation-table-tab');
        const validationTextTab = document.getElementById('validation-text-tab');

        // 切换到文本模式时更新文本区域
        validationTextTab.addEventListener('shown.bs.tab', function () {
            updateValidationTextArea();
        });

        // 切换到表格模式时更新表格
        validationTableTab.addEventListener('shown.bs.tab', function () {
            container.innerHTML = '';
            const rulesData = parseValidationFromText();
            if (rulesData.length > 0) {
                rulesData.forEach(ruleData => {
                    const validator = Object.keys(ruleData)[0];
                    const value = ruleData[validator];
                    addRow({
                        validator,
                        path: Array.isArray(value) ? value[0] : '',
                        type: ruleData.type || 'String',
                        value: Array.isArray(value) ? value[1] : value,
                        description: ruleData.description || ''
                    });
                });
            } else {
                addRow();
            }
            updateTextarea();
        });
    }

    // 批量编辑应用按钮
    document.getElementById('applyBulkEditBtn').addEventListener('click', () => {
        BulkEditManager.applyChanges();
    });

    // 页面加载时初始化
    document.addEventListener('DOMContentLoaded', function() {
        toggleBodyFormat();
        initFormDataTable();
        initUrlParamsTable();
        initHeadersTable();
        initExtractParamsTable();
        initValidationRulesTable();
    });

    function toggleBodyFormat() {
        const jsonFormat = document.getElementById('format_json').checked;
        const jsonContainer = document.getElementById('json_body_container');
        const formDataContainer = document.getElementById('form_data_container');

        if (jsonFormat) {
            jsonContainer.style.display = 'block';
            formDataContainer.style.display = 'none';
        } else {
            jsonContainer.style.display = 'none';
            formDataContainer.style.display = 'block';
        }
    }

    // ===== 表单分区：数量摘要 + 校验错误自动展开 =====
    (function () {
        var fieldIds = {
            headers: TEST_CASE_FORM_FIELD_IDS.requestHeadersJson,
            extract: TEST_CASE_FORM_FIELD_IDS.extractParamsJson,
            validation: TEST_CASE_FORM_FIELD_IDS.validationRulesJson
        };
        var labels = {headers: '请求头', extract: '提取参数', validation: '断言'};

        function countOf(key) {
            var el = document.getElementById(fieldIds[key]);
            if (!el) return 0;
            try {
                var data = JSON.parse(el.value || (key === 'headers' ? '{}' : '[]'));
                return key === 'headers' ? Object.keys(data).length : data.length;
            } catch (e) {
                return 0;
            }
        }

        function refreshSummary(key) {
            var el = document.querySelector('[data-summary-for="' + key + '"]');
            if (!el) return;
            var n = countOf(key);
            el.textContent = n > 0 ? labels[key] + '（' + n + ' 项）' : '';
        }

        function refreshAll() {
            Object.keys(fieldIds).forEach(refreshSummary);
        }

        document.addEventListener('DOMContentLoaded', refreshAll);
        var form = document.querySelector('form[method="post"]');
        if (form) {
            form.addEventListener('input', refreshAll);
            form.addEventListener('change', refreshAll);
        }

        document.addEventListener('DOMContentLoaded', function () {
            document.querySelectorAll('.form-section').forEach(function (section) {
                if (section.querySelector('ul.errorlist')) {
                    var collapseEl = section.querySelector('.collapse');
                    if (collapseEl && !collapseEl.classList.contains('show')) {
                        bootstrap.Collapse.getOrCreateInstance(collapseEl).show();
                    }
                    section.classList.add('has-error');
                }
            });
        });
    })();

    // ===== API 用例快速填写：cURL 导入 / 试运行反推 / AI 补全 =====
    (function () {
        const parseCurlApi = TEST_CASE_FORM_URLS.parseCurl;
        const previewApi = TEST_CASE_FORM_URLS.previewRequest;
        const aiFillApi = TEST_CASE_FORM_URLS.aiFill;

        const fieldIds = {
            method: TEST_CASE_FORM_FIELD_IDS.requestMethod,
            url: TEST_CASE_FORM_FIELD_IDS.requestUrl,
            expected: TEST_CASE_FORM_FIELD_IDS.expectedStatusCode,
            bodyJson: TEST_CASE_FORM_FIELD_IDS.requestBodyJson,
            project: TEST_CASE_FORM_FIELD_IDS.project
        };

        let lastPreview = null;

        function byId(id) {
            return document.getElementById(id);
        }

        function methodValue() {
            const el = byId(fieldIds.method);
            return (el && el.value) || 'GET';
        }

        function urlValue() {
            const el = byId(fieldIds.url);
            return ((el && el.value) || '').trim();
        }

        function csrfToken() {
            const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
            return input ? input.value : '';
        }

        async function postJSON(url, payload) {
            const response = await fetch(url, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
                body: JSON.stringify(payload || {})
            });
            let data = {};
            try {
                data = await response.json();
            } catch (e) {
                data = {};
            }
            if (!response.ok || data.success === false) {
                throw new Error(data.error || ('请求失败（' + response.status + '）'));
            }
            return data;
        }

        function requireUrl() {
            if (urlValue()) return true;
            window.showPageMessage('请先填写请求 URL', 'warning');
            return false;
        }

        function currentFormat() {
            const formRadio = byId('format_form_data');
            return formRadio && formRadio.checked ? 'form-data' : 'json';
        }

        function currentBody(format) {
            const method = methodValue().toUpperCase();
            if (['POST', 'PUT', 'PATCH'].indexOf(method) === -1) return null;
            if (format === 'form-data') {
                return window.TestCaseTables ? window.TestCaseTables.getFormData() : {};
            }
            const area = byId(fieldIds.bodyJson);
            const raw = (area && area.value) || '';
            if (!raw.trim()) return null;
            try {
                return JSON.parse(raw);
            } catch (e) {
                return raw;
            }
        }

        function requestSnapshot() {
            const format = currentFormat();
            return {
                request_method: methodValue(),
                request_url: urlValue(),
                request_headers: window.TestCaseTables ? window.TestCaseTables.getHeaders() : {},
                request_body: currentBody(format),
                request_body_format: format
            };
        }

        function inferValueType(value) {
            if (value === null) return 'Null';
            if (typeof value === 'number') return 'Number';
            if (typeof value === 'boolean') return 'Boolean';
            return 'String';
        }

        function validatorOf(rule) {
            const keys = Object.keys(rule || {});
            if (keys.indexOf('eq') !== -1) return 'eq';
            if (keys.indexOf('contains') !== -1) return 'contains';
            return keys[0];
        }

        function ruleKey(rule) {
            const validator = validatorOf(rule);
            const raw = rule ? rule[validator] : undefined;
            const pair = Array.isArray(raw) ? raw : [raw];
            return validator + '|' + pair.map(value => JSON.stringify(value)).join('|');
        }

        function ruleToRow(rule) {
            const validator = validatorOf(rule);
            const raw = rule ? rule[validator] : undefined;
            const pair = Array.isArray(raw) ? raw : [raw];
            const value = pair.length > 1 ? pair[1] : '';
            return {
                validator: validator || 'eq',
                path: pair[0] === null || pair[0] === undefined ? '' : String(pair[0]),
                type: rule.type || inferValueType(value),
                value: value,
                description: rule.description || ''
            };
        }

        function appendValidationRules(rules) {
            const tables = window.TestCaseTables;
            if (!tables || !Array.isArray(rules) || rules.length === 0) return 0;
            const stored = tables.getValidationRules();
            const seen = {};
            stored.forEach(rule => { seen[ruleKey(rule)] = true; });
            let added = 0;
            rules.forEach(rule => {
                const key = ruleKey(rule);
                if (seen[key]) return;
                seen[key] = true;
                stored.push(rule);
                added += 1;
            });
            tables.setValidationRules(stored.map(ruleToRow));
            return added;
        }

        function appendExtractParams(extracts) {
            const tables = window.TestCaseTables;
            if (!tables || !Array.isArray(extracts) || extracts.length === 0) return 0;
            const stored = tables.getExtractParams();
            const seen = {};
            stored.forEach(item => { seen[item.path] = true; });
            let added = 0;
            extracts.forEach(item => {
                if (!item || !item.name || !item.path || seen[item.path]) return;
                seen[item.path] = true;
                stored.push({ name: item.name, path: item.path, description: '' });
                added += 1;
            });
            tables.setExtractParams(stored);
            return added;
        }

        // ----- cURL 导入 -----
        function parseUrlEncoded(text) {
            const result = {};
            new URLSearchParams(text).forEach((value, key) => { result[key] = value; });
            return result;
        }

        function fillBody(body, format) {
            if (body === null || body === undefined || body === '') return;
            const jsonRadio = byId('format_json');
            const formRadio = byId('format_form_data');
            const jsonArea = byId(fieldIds.bodyJson);

            if (format === 'form-data' && body && typeof body === 'object' && !Array.isArray(body)) {
                if (formRadio) formRadio.checked = true;
                toggleBodyFormat();
                if (window.TestCaseTables) window.TestCaseTables.setFormData(body);
                return;
            }

            let payload = body;
            if (typeof payload === 'string') {
                try {
                    payload = JSON.parse(payload);
                } catch (e) {
                    const pairs = parseUrlEncoded(payload);
                    if (Object.keys(pairs).length > 0 && payload.indexOf('=') !== -1) {
                        if (formRadio) formRadio.checked = true;
                        toggleBodyFormat();
                        if (window.TestCaseTables) window.TestCaseTables.setFormData(pairs);
                        return;
                    }
                    if (jsonRadio) jsonRadio.checked = true;
                    toggleBodyFormat();
                    if (jsonArea) jsonArea.value = payload;
                    return;
                }
            }

            if (jsonRadio) jsonRadio.checked = true;
            toggleBodyFormat();
            if (jsonArea) jsonArea.value = JSON.stringify(payload, null, 2);
        }

        async function applyCurl() {
            const input = byId('curlCommandInput');
            const btn = byId('curlImportApplyBtn');
            const hint = byId('curlImportHint');
            const command = ((input && input.value) || '').trim();
            if (!command) {
                window.showPageMessage('请先粘贴 cURL 命令', 'warning');
                return;
            }
            if (btn) btn.disabled = true;
            try {
                const data = await postJSON(parseCurlApi, { command: command });
                const methodEl = byId(fieldIds.method);
                if (methodEl && data.method) methodEl.value = data.method;

                let targetUrl = data.url || '';
                let note = '';
                if (/^https?:\/\//i.test(targetUrl)) {
                    try {
                        const parsedUrl = new URL(targetUrl);
                        targetUrl = parsedUrl.pathname + parsedUrl.search;
                        note = '已去除域名，仅保留路径。';
                    } catch (e) {
                        note = '';
                    }
                }
                const urlEl = byId(fieldIds.url);
                if (urlEl) {
                    urlEl.value = targetUrl;
                    urlEl.dispatchEvent(new Event('input', { bubbles: true }));
                }
                if (window.TestCaseTables) window.TestCaseTables.setHeaders(data.headers || {});
                fillBody(data.body, data.body_format || 'json');

                const warnings = Array.isArray(data.warnings) ? data.warnings : [];
                if (hint) {
                    hint.textContent = [note].concat(warnings).filter(Boolean).join(' ') || '导入完成，请检查后保存。';
                    hint.className = 'small ' + (warnings.length ? 'text-warning' : 'text-success');
                }
                window.showPageMessage('cURL 已导入，请检查填充结果', 'success');
            } catch (error) {
                if (hint) {
                    hint.textContent = error.message;
                    hint.className = 'small text-danger';
                }
                window.showPageMessage(error.message, 'danger');
            } finally {
                if (btn) btn.disabled = false;
            }
        }

        // ----- 试运行与反推 -----
        function selectedEnvOption() {
            const select = byId('previewEnvSelect');
            if (!select || !select.value) return null;
            return select.options[select.selectedIndex] || null;
        }

        function finalUrlFor(option) {
            const url = urlValue();
            if (!url) return '-';
            if (/^https?:\/\//i.test(url)) return url;
            const base = option ? (option.dataset.baseUrl || '') : '';
            if (!base) return url;
            return base.replace(/\/+$/, '') + '/' + url.replace(/^\/+/, '');
        }

        function refreshFinalUrl() {
            const el = byId('previewFinalUrl');
            if (el) el.textContent = finalUrlFor(selectedEnvOption());
        }

        function filterEnvOptions() {
            const select = byId('previewEnvSelect');
            if (!select) return;
            const projectEl = byId(fieldIds.project);
            const projectId = projectEl ? String(projectEl.value || '') : '';
            let keepCurrent = false;
            Array.prototype.forEach.call(select.options, option => {
                if (!option.value) return;
                const match = !projectId || option.dataset.project === projectId;
                option.hidden = !match;
                if (match && option.selected) keepCurrent = true;
            });
            if (!keepCurrent) select.value = '';
            refreshFinalUrl();
        }

        function statusBadgeClass(code) {
            if (code >= 200 && code < 300) return 'bg-success';
            if (code >= 300 && code < 400) return 'bg-info';
            if (code >= 400 && code < 500) return 'bg-warning text-dark';
            return 'bg-danger';
        }

        function flattenLeaves(value, path, out) {
            if (out.length >= 200) return;
            if (value !== null && typeof value === 'object') {
                if (Array.isArray(value)) {
                    if (value.length === 0) {
                        out.push({ path: path, value: value });
                        return;
                    }
                    value.forEach((item, index) => flattenLeaves(item, path + '[' + index + ']', out));
                    return;
                }
                const keys = Object.keys(value);
                if (keys.length === 0) {
                    out.push({ path: path, value: value });
                    return;
                }
                keys.forEach(key => {
                    const childPath = path === '$' ? '$.' + key : path + '.' + key;
                    flattenLeaves(value[key], childPath, out);
                });
                return;
            }
            out.push({ path: path, value: value });
        }

        function defaultExtractName(path) {
            if (!path || path === 'status_code') return '';
            const normalized = path.replace(/\[(\d+)\]/g, '_$1');
            const match = normalized.match(/([A-Za-z_][A-Za-z0-9_]*)$/);
            return match ? match[1] : 'value';
        }

        function addTreeRow(path, value) {
            const tree = byId('previewFieldTree');
            if (!tree) return;

            const row = document.createElement('div');
            row.className = 'd-flex flex-wrap align-items-center gap-2 border-bottom px-2 py-1 preview-field-row';
            row.dataset.path = path;
            row.dataset.value = JSON.stringify(value === undefined ? null : value);

            const check = document.createElement('input');
            check.type = 'checkbox';
            check.className = 'form-check-input preview-field-check';
            check.checked = true;
            check.addEventListener('change', () => row.classList.toggle('opacity-50', !check.checked));

            const label = document.createElement('code');
            label.className = 'small flex-grow-1 text-truncate';
            let display = JSON.stringify(value === undefined ? null : value);
            if (display && display.length > 80) display = display.slice(0, 80) + '...';
            label.textContent = path + ' = ' + display;
            label.title = path;

            const action = document.createElement('select');
            action.className = 'form-select form-select-sm preview-field-action';
            action.style.width = '110px';
            [['eq', '断言相等'], ['contains', '断言包含'], ['extract', '提取变量'], ['none', '忽略']].forEach(pair => {
                const opt = document.createElement('option');
                opt.value = pair[0];
                opt.textContent = pair[1];
                action.appendChild(opt);
            });
            if (path === 'status_code') {
                action.value = 'eq';
                action.disabled = true;
            }

            const nameInput = document.createElement('input');
            nameInput.type = 'text';
            nameInput.className = 'form-control form-control-sm preview-extract-name d-none';
            nameInput.style.width = '130px';
            nameInput.placeholder = '变量名';
            nameInput.value = defaultExtractName(path);

            action.addEventListener('change', () => {
                nameInput.classList.toggle('d-none', action.value !== 'extract');
            });

            row.appendChild(check);
            row.appendChild(label);
            row.appendChild(action);
            row.appendChild(nameInput);
            tree.appendChild(row);
        }

        function setAllFieldChecks(checked) {
            document.querySelectorAll('#previewFieldTree .preview-field-check').forEach(check => {
                check.checked = checked;
                check.dispatchEvent(new Event('change'));
            });
        }

        function invertFieldChecks() {
            document.querySelectorAll('#previewFieldTree .preview-field-check').forEach(check => {
                check.checked = !check.checked;
                check.dispatchEvent(new Event('change'));
            });
        }

        function renderPreview(data) {
            lastPreview = data;
            const result = byId('previewResult');
            if (result) result.classList.remove('d-none');

            const codeEl = byId('previewStatusCode');
            if (codeEl) {
                codeEl.textContent = data.status_code;
                codeEl.className = 'badge ' + statusBadgeClass(data.status_code);
            }
            if (byId('previewElapsed')) byId('previewElapsed').textContent = data.elapsed_ms;
            if (byId('previewSize')) byId('previewSize').textContent = data.size;
            if (byId('previewTruncated')) byId('previewTruncated').classList.toggle('d-none', !data.truncated);
            if (byId('previewHeaders')) {
                byId('previewHeaders').textContent = JSON.stringify(data.headers || {}, null, 2);
            }
            if (byId('previewBody')) {
                const body = data.body;
                byId('previewBody').textContent = typeof body === 'string' ? body : JSON.stringify(body, null, 2);
            }

            const tree = byId('previewFieldTree');
            if (tree) {
                tree.innerHTML = '';
                addTreeRow('status_code', data.status_code);
                const leaves = [];
                flattenLeaves(data.body, '$', leaves);
                leaves.forEach(leaf => addTreeRow(leaf.path, leaf.value));
            }

            const applyBtn = byId('previewApplyBtn');
            if (applyBtn) applyBtn.disabled = false;
        }

        async function sendPreview() {
            if (!requireUrl()) return;
            const option = selectedEnvOption();
            if (!option) {
                window.showPageMessage('请选择目标环境', 'warning');
                return;
            }
            const finalUrl = finalUrlFor(option);
            const confirmed = window.confirm(
                '即将以 ' + methodValue() + ' 请求 ' + finalUrl + '\n这可能写入或修改目标环境的数据，确认继续？'
            );
            if (!confirmed) return;

            const btn = byId('previewRunBtn');
            const statusText = byId('previewStatusText');
            if (btn) btn.disabled = true;
            if (statusText) statusText.textContent = '请求中...';
            try {
                const payload = requestSnapshot();
                payload.environment = Number(option.value);
                const authCookie = byId('previewAuthCookie');
                const authToken = byId('previewAuthToken');
                if (authCookie && authCookie.value.trim()) payload.auth_cookie = authCookie.value.trim();
                if (authToken && authToken.value.trim()) payload.auth_token = authToken.value.trim();
                const data = await postJSON(previewApi, payload);
                renderPreview(data);
                if (statusText) statusText.textContent = '';
            } catch (error) {
                if (statusText) statusText.textContent = error.message;
                window.showPageMessage(error.message, 'danger');
            } finally {
                if (btn) btn.disabled = false;
            }
        }

        function applyPreview() {
            if (!lastPreview) return;
            const rows = document.querySelectorAll('#previewFieldTree .preview-field-row');
            const rules = [];
            const extracts = [];
            let skipped = 0;

            Array.prototype.forEach.call(rows, row => {
                const check = row.querySelector('.preview-field-check');
                if (!check || !check.checked) return;
                const action = row.querySelector('.preview-field-action');
                const nameInput = row.querySelector('.preview-extract-name');
                const path = row.dataset.path;
                const choice = action ? action.value : 'none';
                if (choice === 'none') return;

                let value;
                try {
                    value = JSON.parse(row.dataset.value);
                } catch (e) {
                    value = row.dataset.value;
                }

                if (choice === 'extract') {
                    const name = nameInput ? nameInput.value.trim() : '';
                    if (!name || path === 'status_code') {
                        skipped += 1;
                        return;
                    }
                    extracts.push({ name: name, path: path });
                    return;
                }
                if (choice === 'contains') {
                    rules.push({ contains: [path, String(value)] });
                    return;
                }
                rules.push({ eq: [path, value] });
            });

            const addedRules = appendValidationRules(rules);
            const addedExtracts = appendExtractParams(extracts);
            const expectedToggle = byId('previewSetExpected');
            const expectedInput = byId(fieldIds.expected);
            if (expectedToggle && expectedToggle.checked && expectedInput && lastPreview) {
                expectedInput.value = lastPreview.status_code;
            }

            const modalEl = byId('tryRunModal');
            if (modalEl && window.bootstrap) {
                bootstrap.Modal.getOrCreateInstance(modalEl).hide();
            }
            const skippedText = skipped ? '，跳过 ' + skipped + ' 条' : '';
            window.showPageMessage(
                '已写入 ' + addedRules + ' 条断言、' + addedExtracts + ' 个提取参数' + skippedText + '，请检查后保存',
                'success'
            );
        }

        // ----- AI 补全 -----
        function requestSummaryText() {
            const snapshot = requestSnapshot();
            let text = methodValue() + ' ' + urlValue();
            const body = snapshot.request_body;
            if (body !== null && body !== undefined) {
                const bodyText = typeof body === 'string' ? body : JSON.stringify(body);
                if (bodyText) text += '\n' + bodyText;
            }
            return text;
        }

        function openAiModal() {
            if (!requireUrl()) return;
            if (byId('aiRequestSummary')) byId('aiRequestSummary').textContent = requestSummaryText();
            if (byId('aiResultArea')) byId('aiResultArea').classList.add('d-none');
            if (byId('aiRuleList')) byId('aiRuleList').innerHTML = '';
            if (byId('aiExtractList')) byId('aiExtractList').innerHTML = '';
            if (byId('aiStatusText')) byId('aiStatusText').textContent = '';
            if (byId('aiApplyBtn')) byId('aiApplyBtn').disabled = true;
            const modalEl = byId('aiFillModal');
            if (modalEl && window.bootstrap) bootstrap.Modal.getOrCreateInstance(modalEl).show();
        }

        function ruleLabel(rule) {
            const validator = validatorOf(rule);
            const raw = rule ? rule[validator] : undefined;
            const pair = Array.isArray(raw) ? raw : [raw];
            const expected = pair.length > 1 ? JSON.stringify(pair[1]) : '';
            return validator + ' ' + (pair[0] === null || pair[0] === undefined ? '' : String(pair[0])) + ' = ' + expected;
        }

        function addAiItem(containerId, payload, text) {
            const container = byId(containerId);
            if (!container) return;
            const row = document.createElement('label');
            row.className = 'd-flex align-items-center gap-2 px-2 py-1 border-bottom mb-0';
            const check = document.createElement('input');
            check.type = 'checkbox';
            check.className = 'form-check-input ai-suggestion-check';
            check.checked = true;
            check.aiPayload = payload;
            const code = document.createElement('code');
            code.className = 'small text-break';
            code.textContent = text;
            row.appendChild(check);
            row.appendChild(code);
            container.appendChild(row);
        }

        function renderAiResult(data) {
            const ruleList = byId('aiRuleList');
            const extractList = byId('aiExtractList');
            if (ruleList) ruleList.innerHTML = '';
            if (extractList) extractList.innerHTML = '';

            (data.validation_rules || []).forEach(rule => {
                addAiItem('aiRuleList', rule, ruleLabel(rule));
            });
            (data.extract_params || []).forEach(item => {
                addAiItem('aiExtractList', { name: item.name, path: item.path }, '提取 ' + item.name + ' ← ' + item.path);
            });
            if (!(data.validation_rules || []).length && !(data.extract_params || []).length) {
                if (ruleList) ruleList.innerHTML = '<div class="text-muted small p-2">模型没有给出可用建议</div>';
            }

            const droppedNote = byId('aiDroppedNote');
            if (droppedNote) {
                const dropped = Number(data.dropped || 0);
                droppedNote.textContent = dropped ? '已忽略 ' + dropped + ' 条不合法的建议' : '';
                droppedNote.classList.toggle('d-none', !dropped);
            }
            if (byId('aiResultArea')) byId('aiResultArea').classList.remove('d-none');
            if (byId('aiApplyBtn')) byId('aiApplyBtn').disabled = false;
        }

        async function generateAiFill() {
            const btn = byId('aiGenerateBtn');
            const statusText = byId('aiStatusText');
            if (btn) btn.disabled = true;
            if (statusText) statusText.textContent = '生成中...';
            try {
                const payload = requestSnapshot();
                payload.response_sample = (byId('aiResponseSample') || {}).value || '';
                const data = await postJSON(aiFillApi, payload);
                renderAiResult(data);
                if (statusText) statusText.textContent = '';
            } catch (error) {
                if (statusText) statusText.textContent = error.message;
                window.showPageMessage(error.message, 'danger');
            } finally {
                if (btn) btn.disabled = false;
            }
        }

        function applyAiFill() {
            const rules = [];
            const extracts = [];
            document.querySelectorAll('#aiRuleList .ai-suggestion-check').forEach(check => {
                if (check.checked && check.aiPayload) rules.push(check.aiPayload);
            });
            document.querySelectorAll('#aiExtractList .ai-suggestion-check').forEach(check => {
                if (check.checked && check.aiPayload) extracts.push(check.aiPayload);
            });

            const addedRules = appendValidationRules(rules);
            const addedExtracts = appendExtractParams(extracts);
            const modalEl = byId('aiFillModal');
            if (modalEl && window.bootstrap) {
                bootstrap.Modal.getOrCreateInstance(modalEl).hide();
            }
            window.showPageMessage(
                '已写入 ' + addedRules + ' 条断言、' + addedExtracts + ' 个提取参数，请检查后保存',
                'success'
            );
        }

        document.addEventListener('DOMContentLoaded', function () {
            const curlBtn = byId('curlImportApplyBtn');
            if (curlBtn) curlBtn.addEventListener('click', applyCurl);

            const tryRunBtn = byId('tryRunBtn');
            if (tryRunBtn) {
                tryRunBtn.addEventListener('click', function () {
                    if (!requireUrl()) return;
                    filterEnvOptions();
                    const result = byId('previewResult');
                    if (result && !lastPreview) result.classList.add('d-none');
                    const applyBtn = byId('previewApplyBtn');
                    if (applyBtn) applyBtn.disabled = !lastPreview;
                    const statusText = byId('previewStatusText');
                    if (statusText) statusText.textContent = '';
                    const modalEl = byId('tryRunModal');
                    if (modalEl && window.bootstrap) bootstrap.Modal.getOrCreateInstance(modalEl).show();
                });
            }
            if (byId('previewEnvSelect')) {
                byId('previewEnvSelect').addEventListener('change', refreshFinalUrl);
            }
            if (byId('previewRunBtn')) byId('previewRunBtn').addEventListener('click', sendPreview);
            if (byId('previewApplyBtn')) byId('previewApplyBtn').addEventListener('click', applyPreview);
            if (byId('previewSelectAll')) byId('previewSelectAll').addEventListener('click', () => setAllFieldChecks(true));
            if (byId('previewInvertSelect')) byId('previewInvertSelect').addEventListener('click', invertFieldChecks);

            if (byId('aiFillBtn')) byId('aiFillBtn').addEventListener('click', openAiModal);
            if (byId('aiGenerateBtn')) byId('aiGenerateBtn').addEventListener('click', generateAiFill);
            if (byId('aiApplyBtn')) byId('aiApplyBtn').addEventListener('click', applyAiFill);
        });
    })();
