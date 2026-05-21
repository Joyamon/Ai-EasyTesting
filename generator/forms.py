import json

from django import forms

from .models import MCPServerConfig


class MCPServerConfigForm(forms.ModelForm):
    class Meta:
        model = MCPServerConfig
        fields = [
            'name',
            'description',
            'service_url',
            'token',
            'timeout_seconds',
            'is_active',
        ]
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
            'service_url': forms.URLInput(),
            'token': forms.PasswordInput(render_value=False),
            'timeout_seconds': forms.NumberInput(attrs={'min': 3, 'max': 300}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['service_url'].required = True
        if self.instance.pk:
            self.fields['token'].widget.attrs['placeholder'] = '已配置时留空不变'
            self.fields['token'].help_text = '留空则沿用当前 Token；填写新值会覆盖旧 Token。'
        else:
            self.fields['token'].help_text = '可选。需要鉴权的 MCP 服务会通过 Authorization: Bearer <token> 发送。'

        placeholders = {
            'name': '例如：研发知识库 MCP',
            'description': '补充该 MCP 服务的用途或使用范围',
            'service_url': '例如：https://example.com/mcp',
            'token': '请输入访问 Token',
        }
        help_texts = {
            'service_url': '必填。请填写 MCP Streamable HTTP 服务端点地址。',
            'timeout_seconds': '连接、工具列表和调用工具的单次等待时间。',
        }
        for field_name, field in self.fields.items():
            widget = field.widget
            current_class = widget.attrs.get('class', '')
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs['class'] = f'{current_class} form-check-input'.strip()
            elif isinstance(widget, forms.Select):
                widget.attrs['class'] = f'{current_class} form-select'.strip()
            else:
                widget.attrs['class'] = f'{current_class} form-control'.strip()
            if field_name in placeholders:
                widget.attrs.setdefault('placeholder', placeholders[field_name])
            if field_name in help_texts:
                field.help_text = help_texts[field_name]

    def clean_service_url(self):
        value = (self.cleaned_data.get('service_url') or '').strip()
        if not value:
            raise forms.ValidationError('服务 URL 不能为空')
        return value

    def clean_token(self):
        value = (self.cleaned_data.get('token') or '').strip()
        if self.instance.pk and not value:
            return self.instance.token
        return value

    def clean_timeout_seconds(self):
        value = self.cleaned_data.get('timeout_seconds') or 30
        if value < 3 or value > 300:
            raise forms.ValidationError('超时时间需要在 3 到 300 秒之间')
        return value

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.transport = MCPServerConfig.TRANSPORT_HTTP
        if commit:
            instance.save()
        return instance


class MCPToolCallForm(forms.Form):
    tool_name = forms.CharField(
        label='工具名称',
        max_length=255,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '从工具列表选择或手动输入工具名称'}),
    )
    arguments_json = forms.CharField(
        label='调用参数',
        required=False,
        initial='{}',
        widget=forms.Textarea(attrs={
            'class': 'form-control mcp-json-textarea',
            'rows': 8,
            'spellcheck': 'false',
            'placeholder': '{"key": "value"}',
        }),
    )

    def clean_arguments_json(self):
        value = (self.cleaned_data.get('arguments_json') or '').strip()
        if not value:
            return {}
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise forms.ValidationError(f'调用参数不是有效 JSON：{exc.msg}') from exc
        if not isinstance(parsed, dict):
            raise forms.ValidationError('调用参数必须是 JSON 对象')
        return parsed
