"""Admin commands.  Usage from the backend folder:

    .venv\\Scripts\\python -m app.cli role +77010000001 moderator   (user | support | moderator | admin)
    .venv\\Scripts\\python -m app.cli reset-2fa +77010000001        (lost phone with the authenticator app)
"""
from __future__ import annotations

import sys

from .core import repo

ROLES = ("user", "support", "moderator", "admin")


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "reset-2fa":
        repo.migrate()
        account = repo.reset_totp(argv[1])
        if account is None:
            print("Аккаунт с таким телефоном не найден.")
            return 1
        repo.audit(None, "staff.2fa_reset", "account", account.id)
        print(f"{account.phone}: второй фактор сброшен, при следующем входе подключите приложение заново")
        return 0
    if len(argv) != 3 or argv[0] != "role" or argv[2] not in ROLES:
        print(__doc__)
        return 2
    repo.migrate()
    account = repo.set_role(argv[1], argv[2])
    if account is None:
        print("Аккаунт с таким телефоном не найден: пусть человек сначала войдёт по SMS.")
        return 1
    print(f"{account.phone}: роль {account.role}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
