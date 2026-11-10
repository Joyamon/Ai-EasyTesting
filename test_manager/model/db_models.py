"""
数据库连接配置模型
支持多种主流数据库类型，参考 DBeaver/Navicat 的连接管理方式
"""
from django.db import models
from django.contrib.auth.models import User
from django.conf import settings
from cryptography.fernet import Fernet
import base64
import hashlib


class DatabaseConnection(models.Model):
    """
    数据库连接配置模型
    支持 MySQL、PostgreSQL、SQL Server、Oracle、SQLite 等主流数据库
    """

    # 数据库类型选项
    DB_TYPE_CHOICES = [
        ('mysql', 'MySQL'),
        ('postgresql', 'PostgreSQL'),
        ('sqlserver', 'SQL Server'),
        ('oracle', 'Oracle'),
        ('sqlite', 'SQLite'),
    ]

    # 数据库图标映射
    DB_TYPE_ICONS = {
        'mysql': 'bi-server',
        'postgresql': 'bi-hdd-network-fill',
        'sqlserver': 'bi-box-seam',
        'oracle': 'bi-box',
        'sqlite': 'bi-file-earmark-code',
    }

    # 连接名称
    name = models.CharField(max_length=100, verbose_name="连接名称", help_text="自定义连接名称，便于识别")

    # 基本连接信息
    db_type = models.CharField(max_length=20, choices=DB_TYPE_CHOICES, default='mysql', verbose_name="数据库类型")

    # 连接地址
    host = models.CharField(max_length=255, default='localhost', verbose_name="主机地址", help_text="数据库服务器地址")
    port = models.IntegerField(default=3306, verbose_name="端口", help_text="数据库服务端口")

    # 认证信息
    username = models.CharField(max_length=100, blank=True, verbose_name="用户名", help_text="数据库登录用户名")
    password = models.CharField(max_length=255, blank=True, verbose_name="密码", help_text="数据库登录密码（加密存储）")

    # 数据库名称
    database = models.CharField(max_length=100, blank=True, verbose_name="数据库名", help_text="数据库名称")

    # 字符集
    charset = models.CharField(max_length=20, default='utf8mb4', verbose_name="字符集")

    # SSL 配置
    ssl_enabled = models.BooleanField(default=False, verbose_name="启用SSL", help_text="是否使用 SSL 连接")
    ssl_ca = models.TextField(blank=True, verbose_name="SSL CA 证书", help_text="SSL CA 证书内容")
    ssl_cert = models.TextField(blank=True, verbose_name="SSL 客户端证书", help_text="SSL 客户端证书内容")
    ssl_key = models.TextField(blank=True, verbose_name="SSL 客户端私钥", help_text="SSL 客户端私钥内容")

    # 高级选项
    connection_timeout = models.IntegerField(default=30, verbose_name="连接超时(秒)", help_text="连接超时时间（秒）")
    query_timeout = models.IntegerField(default=60, verbose_name="查询超时(秒)", help_text="查询超时时间（秒）")

    # 其他配置
    description = models.TextField(blank=True, verbose_name="描述", help_text="连接描述或备注")
    is_default = models.BooleanField(default=False, verbose_name="默认连接", help_text="设为默认连接")

    # 状态
    is_active = models.BooleanField(default=True, verbose_name="启用状态")

    # 时间戳
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")
    last_tested_at = models.DateTimeField(null=True, blank=True, verbose_name="最后测试时间")
    last_connected_at = models.DateTimeField(null=True, blank=True, verbose_name="最后连接时间")

    # 关联
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='db_connections',
                                    verbose_name="创建人", null=True, blank=True)

    class Meta:
        ordering = ['-is_default', '-updated_at']
        verbose_name = "数据库连接"
        verbose_name_plural = "数据库连接"

    def __str__(self):
        return f"{self.name} ({self.get_db_type_display()})"

    def get_db_icon(self):
        """获取数据库类型图标"""
        return self.DB_TYPE_ICONS.get(self.db_type, 'bi-server')

    def get_display_name(self):
        """获取显示名称"""
        if self.host and self.database:
            return f"{self.name} - {self.host}/{self.database}"
        return self.name

    # 密码加密/解密
    def _get_cipher(self):
        """获取加密器"""
        # 使用项目 SECRET_KEY 生成加密密钥
        key = hashlib.sha256(settings.SECRET_KEY.encode()).digest()
        fernet_key = base64.urlsafe_b64encode(key)
        return Fernet(fernet_key)

    def set_password(self, raw_password):
        """设置加密密码"""
        if raw_password:
            cipher = self._get_cipher()
            self.password = cipher.encrypt(raw_password.encode()).decode()
        else:
            self.password = ''

    def get_password(self):
        """获取解密密码"""
        if not self.password:
            return ''
        try:
            cipher = self._get_cipher()
            return cipher.decrypt(self.password.encode()).decode()
        except Exception:
            return ''

    def get_connection_params(self):
        """获取连接参数字典"""
        params = {
            'host': self.host,
            'port': self.port,
            'user': self.username,
            'password': self.get_password(),
            'database': self.database,
            'charset': self.charset,
            'connect_timeout': self.connection_timeout,
        }

        if self.ssl_enabled and self.ssl_ca:
            params['ssl'] = {'ca': self.ssl_ca}
            if self.ssl_cert:
                params['ssl']['cert'] = self.ssl_cert
            if self.ssl_key:
                params['ssl']['key'] = self.ssl_key

        return params

    def get_port_for_type(self):
        """获取数据库类型的默认端口"""
        default_ports = {
            'mysql': 3306,
            'postgresql': 5432,
            'sqlserver': 1433,
            'oracle': 1521,
            'sqlite': 0,
        }
        return default_ports.get(self.db_type, 3306)

    def save(self, *args, **kwargs):
        # 如果设为默认，先取消其他默认
        if self.is_default:
            DatabaseConnection.objects.filter(is_default=True, created_by=self.created_by).exclude(pk=self.pk).update(is_default=False)
        super().save(*args, **kwargs)
