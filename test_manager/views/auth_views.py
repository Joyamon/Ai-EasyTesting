from django.shortcuts import render, redirect
from django.conf import settings
from django.contrib.auth import login, authenticate
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.contrib.auth.models import User
from django import forms


class LoginView(auth_views.LoginView):
    """登录页；已登录用户直接跳仪表盘，避免重复展示登录表单"""
    template_name = 'auth/login.html'

    def dispatch(self, request, *args, **kwargs):
        if request.method == 'GET' and request.user.is_authenticated:
            return redirect(settings.LOGIN_REDIRECT_URL)
        return super().dispatch(request, *args, **kwargs)


class CustomUserCreationForm(UserCreationForm):
    """扩展默认的用户创建表单，添加电子邮件字段"""
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
        return user


def register_view(request):
    """用户注册视图"""
    if request.method == 'POST':
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            # 激活账户；普通注册用户不授予后台管理权限（is_staff 默认为 False）
            user.is_active = True
            user.save()
            # 自动登录新注册的用户
            login(request, user)
            messages.success(request, f"账户创建成功！欢迎 {user.username}！")
            return redirect('dashboard')
    else:
        form = CustomUserCreationForm()
    return render(request, 'auth/register.html', {'form': form})


@login_required
def profile_view(request):
    """用户个人资料视图"""
    return render(request, 'auth/profile.html')


class UserProfileForm(forms.ModelForm):
    """用户个人资料表单"""
    first_name = forms.CharField(max_length=30, required=False, label='名字')
    last_name = forms.CharField(max_length=30, required=False, label='姓氏')
    email = forms.EmailField(required=True, label='电子邮件')

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email']


@login_required
def edit_profile_view(request):
    """编辑用户个人资料视图"""
    if request.method == 'POST':
        form = UserProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, '个人资料已更新！')
            return redirect('profile')
    else:
        form = UserProfileForm(instance=request.user)

    return render(request, 'auth/edit_profile.html', {'form': form})
