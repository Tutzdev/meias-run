from django import forms
from django.db.models import BigIntegerField


class RemoveFromCartForm(forms.Form):
    variant = forms.IntegerField(min_value=1, max_value=BigIntegerField.MAX_BIGINT)


class AddToCartForm(RemoveFromCartForm):
    quantity = forms.IntegerField(min_value=1)


class UpdateCartForm(RemoveFromCartForm):
    quantity = forms.IntegerField(min_value=0)
