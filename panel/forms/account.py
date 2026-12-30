from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import AbstractBaseUser


class StaffLoginForm(AuthenticationForm):
    def confirm_login_allowed(self, user: AbstractBaseUser) -> None:
        super().confirm_login_allowed(user)

        if not user.is_staff:
            raise self.get_invalid_login_error()
