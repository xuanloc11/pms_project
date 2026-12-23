"""Create a fresh M06 fixture or serve it on the managed loopback cluster."""

import argparse
import json
import os
import random
import re
import secrets
import subprocess
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from psycopg import sql
from sqlalchemy import URL, insert
from sqlalchemy import text as sqlalchemy_text
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def database_url(stored, database, role):
    if not re.fullmatch(r"pms_test_[a-z0-9_]{1,50}", database):
        raise ValueError("Requires pms_test_*")
    return URL.create(
        "postgresql+psycopg",
        username=role,
        password=stored[role],
        host="127.0.0.1",
        port=stored["port"],
        database=database,
    )


def provision(stored, database):
    from scripts.local_postgres import connect

    with connect(stored) as connection:
        connection.execute(
            sql.SQL("CREATE DATABASE {} OWNER pms_migrator").format(sql.Identifier(database))
        )

    with connect(stored, database) as connection:
        connection.execute(
            sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(database))
        )
        connection.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO pms_app").format(sql.Identifier(database))
        )
        connection.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        connection.execute("GRANT USAGE ON SCHEMA public TO pms_app")
        connection.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE pms_migrator IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO pms_app"
        )
        connection.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE pms_migrator IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO pms_app"
        )


def history(t, anchor, rng):
    from pms_api.bookings.models import (
        Guest,
        LedgerEntry,
        Payment,
        Reservation,
        ReservationGuest,
        ReservationNight,
        ReservationRoom,
    )
    from pms_api.extensions import db

    # Bulk insert in FK order. One paid stay per room per past night.
    for offset in range(0, 10000, 500):
        rows = {
            model: []
            for model in (
                Guest,
                Reservation,
                ReservationRoom,
                ReservationGuest,
                ReservationNight,
                Payment,
                LedgerEntry,
            )
        }
        for n in range(offset, offset + 500):
            key = f"{t}-{n}"
            day = anchor - timedelta(days=200 - n // 50)
            stamp = datetime.combine(day, time(7), UTC)
            number = str(101 + n % 50)
            name = f"Guest {rng.randrange(1000000)}"
            common = dict(id=key, tenant_id=t)
            link = dict(**common, reservation_id=key)
            stay = dict(check_in=day, check_out=day + timedelta(days=1))
            room = dict(room_id=t + number, room_number=number, room_type_id=t)
            money = dict(base_currency="VND", exchange_rate=1, base_amount=800000)
            paid = dict(
                **link,
                **money,
                user_id=t + "-0",
                fund_id=t + "fund",
                currency="VND",
                amount=800000,
                created_at=stamp,
            )
            rows[Guest].append(dict(**common, name=name, created_at=stamp))
            rows[Reservation].append(
                dict(
                    **common,
                    **stay,
                    **money,
                    guest_name=name,
                    status="CHECKED_OUT",
                    currency="VND",
                    source_id=t + "direct",
                    pricing_snapshot={},
                    created_at=stamp,
                    checked_in_at=stamp,
                    checked_out_at=stamp + timedelta(hours=20),
                )
            )
            rows[ReservationRoom].append(dict(**link, **room, **stay, active=False))
            rows[ReservationGuest].append(dict(**link, guest_id=key, is_primary=True))
            rows[ReservationNight].append(dict(**link, **room, **money, date=day, price=800000))
            rows[Payment].append(
                dict(**paid, method_id=t + "cash", method_name="Cash", fund_name="Till")
            )
            rows[LedgerEntry].append(
                dict(**paid, payment_id=key, kind="payment", booked_at=day, description="Room")
            )
        for model, batch in rows.items():
            db.session.execute(insert(model), batch)


def seed(path, anchor, seed_number):
    from pms_api.catalog.models import Master, PhysicalRoom, RoomType
    from pms_api.core_models import Tenant, TenantUser, User
    from pms_api.extensions import db
    from pms_api.security import set_context

    rng = random.Random(seed_number)
    set_context(is_system=True, is_service=True)
    accounts = []
    for t in ("M06A", "M06B"):
        db.session.add(Tenant(id=t, name=t))
        db.session.flush()
        for i, role in enumerate(["HOTEL_OWNER"] + ["FRONT_DESK"] * 8 + ["ACCOUNTANT"]):
            key = f"{t}-{i}"
            email = key.lower() + "@example.com"
            password = secrets.token_urlsafe(20)
            accounts.append(
                dict(email=email, password=password, tenant=t, role=role, room=str(101 + i))
            )
            db.session.add(
                User(
                    id=key,
                    email=email,
                    name=key,
                    global_role="USER",
                    password_hash=generate_password_hash(password),
                )
            )
            db.session.flush()
            db.session.add(TenantUser(user_id=key, tenant_id=t, role=role))
        db.session.add(RoomType(id=t, tenant_id=t, name="Standard", base_price=800000, capacity=2))
        db.session.flush()
        for n in range(101, 151):
            db.session.add(PhysicalRoom(id=t + str(n), tenant_id=t, room_type_id=t, number=str(n)))
        for key, catalog, name, data in [
            ("direct", "bookingSources", "Direct", {}),
            ("cash", "paymentMethods", "Cash", {}),
            ("fund", "funds", "Till", {"type": "cash"}),
        ]:
            db.session.add(Master(id=t + key, tenant_id=t, catalog=catalog, name=name, data=data))
        db.session.flush()
        history(t, anchor, rng)
    version = db.session.execute(sqlalchemy_text("SHOW server_version")).scalar_one()
    path.write_text(
        json.dumps(dict(accounts=accounts, postgres=version, anchor=str(anchor), seed=seed_number)),
        encoding="utf-8",
    )
    db.session.commit()


def main():
    from scripts.local_postgres import connect, credentials

    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["seed", "serve", "gunicorn", "worker"])
    parser.add_argument("--worker", type=int, choices=(1, 2), default=1)
    parser.add_argument("--database", default="pms_test_load")
    parser.add_argument("--seed", type=int, default=606)
    parser.add_argument(
        "--anchor",
        type=date.fromisoformat,
        default=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date(),
    )
    args = parser.parse_args()
    database = args.database
    stored = credentials(create=False)
    # Check the managed cluster identity even when only serving an existing fixture.
    database_url(stored, database, "pms_app")
    with connect(stored):
        pass
    path = ROOT / ".local-postgres" / (database + ".json")
    os.environ.update(APP_ENV="development", FLASK_SKIP_DOTENV="1")
    for variable, role in (("DATABASE_URL", "pms_app"), ("DATABASE_MIGRATION_URL", "pms_migrator")):
        os.environ[variable] = database_url(stored, database, role).render_as_string(
            hide_password=False
        )
    if args.action == "seed":
        provision(stored, database)
        subprocess.run([sys.executable, "manage.py", "db", "upgrade"], cwd=ROOT, check=True)
    if args.action == "gunicorn":
        os.chdir(ROOT)
        os.execv(
            sys.executable,
            [
                sys.executable,
                "-m",
                "gunicorn",
                "--config",
                "gunicorn_conf.py",
                "--bind",
                "127.0.0.1:18006",
                "app:create_app()",
            ],
        )
    from app import create_app

    app = create_app()
    if args.action == "worker":
        from scripts.load_worker import FourThreadServer, instrument

        FourThreadServer(18005 + args.worker, instrument(app)).serve_forever()
    elif args.action == "serve":
        app.run(host="127.0.0.1", port=18006, threaded=True, debug=False, use_reloader=False)
    else:
        with app.app_context():
            seed(path, args.anchor, args.seed)


if __name__ == "__main__":
    main()
