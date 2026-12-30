from django import forms

EMAIL_MAX_LENGTH = 128


class PayerEmailForm(forms.Form):
    email = forms.EmailField(
        label="Seu e-mail",
        max_length=EMAIL_MAX_LENGTH,
        widget=forms.EmailInput(attrs={"autocomplete": "email", "aria-describedby": "ajuda-email"}),
        error_messages={"required": "Escreva seu e-mail.", "invalid": "Confira o e-mail. Exemplo: nome@email.com"},
    )
