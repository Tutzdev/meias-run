import os
from getpass import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError, CommandParser

PASSWORD_VARIABLE = "OWNER_PASSWORD"


class Command(BaseCommand):
    help = f"Creates the shop owner's login. The password comes from {PASSWORD_VARIABLE} or from a prompt."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("username")

    def handle(self, *args: object, username: str, **options: object) -> None:
        users = get_user_model().objects

        if users.filter(username=username).exists():
            raise CommandError("This user already exists. Use changepassword to set a new password.")

        password = os.environ.get(PASSWORD_VARIABLE) or self._ask_password()
        try:
            validate_password(password, get_user_model()(username=username))
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error

        users.create_user(username=username, password=password, is_staff=True)
        self.stdout.write(self.style.SUCCESS(f"Owner {username} created."))

    def _ask_password(self) -> str:
        password = getpass("Password: ")

        if password != getpass("Password (again): "):
            raise CommandError("The passwords do not match.")

        return password
