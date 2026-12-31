import re
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.urls import reverse

from apps.panel.urls import urlpatterns

pytestmark = pytest.mark.django_db

PUBLIC_NAMES = {"login", "logout"}
SAMPLE_VALUES = {"uuid": uuid4(), "int": 1}
PASSWORD = "meia listrada azul"


def protected_urls():
    for pattern in urlpatterns:
        if pattern.name in PUBLIC_NAMES:
            continue

        converters = re.findall(r"<(\w+):", str(pattern.pattern))
        yield reverse(f"panel:{pattern.name}", args=[SAMPLE_VALUES[converter] for converter in converters])


@pytest.fixture
def owner():
    return get_user_model().objects.create_user("dono", password=PASSWORD, is_staff=True)


@pytest.mark.parametrize("url", list(protected_urls()))
@pytest.mark.parametrize("method", ["get", "post"])
def test_anonymous_people_are_sent_to_the_login(client, url, method):
    response = getattr(client, method)(url)

    assert response.status_code == 302
    assert response.url.startswith(reverse("panel:login"))


@pytest.mark.parametrize("url", list(protected_urls()))
@pytest.mark.parametrize("method", ["get", "post"])
def test_a_user_that_is_not_staff_is_refused(client, url, method):
    client.force_login(get_user_model().objects.create_user("visitante"))

    assert getattr(client, method)(url).status_code == 403


@pytest.mark.parametrize("name", ["orders", "products", "product_create", "settings", "password"])
def test_panel_pages_are_never_cached_or_indexed(admin_client, name):
    response = admin_client.get(reverse(f"panel:{name}"))

    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
    assert response["X-Robots-Tag"] == "noindex"


@pytest.mark.parametrize(
    "name",
    [
        "order_confirm",
        "order_paid",
        "order_delivered",
        "order_cancel",
        "order_resolve",
        "order_anonymize",
        "product_visibility",
        "product_delete",
        "point_edit",
        "point_delete",
        "shop_opening",
        "point_create",
        "logout",
    ],
)
def test_changes_only_happen_by_post(admin_client, name):
    pattern = next(pattern for pattern in urlpatterns if pattern.name == name)
    converters = re.findall(r"<(\w+):", str(pattern.pattern))
    url = reverse(f"panel:{name}", args=[SAMPLE_VALUES[converter] for converter in converters])

    assert admin_client.get(url).status_code == 405


def test_an_expired_session_takes_the_whole_page_to_the_login(client):
    response = client.get(reverse("panel:products"), headers={"HX-Request": "true"})

    assert response["HX-Redirect"] == reverse("panel:login")


def test_the_owner_signs_in_and_lands_on_the_page_he_wanted(client, owner):
    wanted = reverse("panel:products")

    response = client.post(reverse("panel:login"), {"username": "dono", "password": PASSWORD, "next": wanted})

    assert response.status_code == 302
    assert response.url == wanted


def test_the_login_never_sends_the_owner_to_another_site(client, owner):
    credentials = {"username": "dono", "password": PASSWORD, "next": "https://example.com/"}

    assert client.post(reverse("panel:login"), credentials).url == reverse("panel:orders")


def test_a_user_that_is_not_staff_cannot_sign_in(client):
    get_user_model().objects.create_user("visitante", password=PASSWORD)

    response = client.post(reverse("panel:login"), {"username": "visitante", "password": PASSWORD})

    assert response.status_code == 200
    assert "Usuário ou senha não conferem" in response.content.decode()
    assert "_auth_user_id" not in client.session


def test_too_many_wrong_passwords_lock_the_login(client, owner, settings):
    settings.AXES_FAILURE_LIMIT = 3
    settings.AXES_LOCKOUT_TEMPLATE = "panel/locked_out.html"
    url = reverse("panel:login")

    for _ in range(3):
        response = client.post(url, {"username": "dono", "password": "errada"})

    assert response.status_code == 429
    assert "Espere um pouco" in response.content.decode()
    assert client.post(url, {"username": "dono", "password": PASSWORD}).status_code == 429


def test_the_owner_signs_out(admin_client):
    response = admin_client.post(reverse("panel:logout"))

    assert response.url == reverse("panel:login")
    assert "_auth_user_id" not in admin_client.session


def test_the_owner_changes_his_own_password(client, owner):
    client.force_login(owner)
    new_password = "outra meia bem comprida"

    response = client.post(
        reverse("panel:password"),
        {"old_password": PASSWORD, "new_password1": new_password, "new_password2": new_password},
    )

    owner.refresh_from_db()
    assert response.url == reverse("panel:settings")
    assert owner.check_password(new_password)


def test_create_owner_makes_a_staff_user_without_printing_the_password(monkeypatch, capsys):
    monkeypatch.setenv("OWNER_PASSWORD", PASSWORD)

    call_command("create_owner", "dono")

    owner = get_user_model().objects.get(username="dono")
    assert owner.is_staff and not owner.is_superuser
    assert owner.check_password(PASSWORD)
    assert PASSWORD not in capsys.readouterr().out


def test_create_owner_refuses_a_weak_password_and_an_existing_user(monkeypatch, owner):
    monkeypatch.setenv("OWNER_PASSWORD", "1234")

    with pytest.raises(CommandError):
        call_command("create_owner", "outro")

    with pytest.raises(CommandError):
        call_command("create_owner", "dono")
