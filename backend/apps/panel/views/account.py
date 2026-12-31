from django.contrib import messages
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import LoginView, LogoutView, PasswordChangeView
from django.http import HttpResponse
from django.urls import reverse_lazy

from apps.panel.access import private_page, staff_required
from apps.panel.forms.account import StaffLoginForm


class StaffLoginView(LoginView):
    template_name = "panel/login.html"
    authentication_form = StaffLoginForm
    redirect_authenticated_user = True


class OwnerPasswordView(PasswordChangeView):
    template_name = "panel/password.html"
    success_url = reverse_lazy("panel:settings")

    def form_valid(self, form: PasswordChangeForm) -> HttpResponse:
        messages.success(self.request, "Senha trocada. Use a nova na próxima vez que entrar.")
        return super().form_valid(form)


login = private_page(StaffLoginView.as_view())
logout = private_page(LogoutView.as_view())
password = staff_required(OwnerPasswordView.as_view())
