"""Explicitly projected workspace records for local, read-only chat search.

These records never enter the provider payload or the AI conversation history.
Guest identities, credentials, free-form booking notes and bank accounts are not
copied. Permission checks also apply when a catalog happens to be in the snapshot.
"""


def workspace_records(snapshot, allowed):
    sections = {}
    masters = snapshot.get("masters", {})
    settings = snapshot.get("settings", {})
    currency = settings.get("currency", "VND")

    def project(rows, fields):
        return [
            {key: row[key] for key in fields if row.get(key) is not None and row[key] != ""}
            for row in rows
            if isinstance(row, dict)
        ]

    def catalog(key, fields):
        return project(
            [row for row in masters.get(key, []) if row.get("active") is not False], fields
        )

    if allowed("settings.view"):
        sections["hotel"] = project(
            [settings],
            (
                "name",
                "address",
                "phone",
                "contactEmail",
                "website",
                "checkInTime",
                "checkOutTime",
                "timezone",
                "currency",
            ),
        )
    types = {row["id"]: row.get("name", "") for row in masters.get("roomTypes", []) if "id" in row}
    type_prices = {
        row["id"]: row.get("price") for row in masters.get("roomTypes", []) if "id" in row
    }
    if allowed("rooms.view", "ROOM_DIAGRAM"):
        sections["rooms"] = [
            {**row, "roomType": types.get(original.get("typeId"), "")}
            for original in snapshot.get("rooms", [])
            if original.get("active") is not False
            for row in project([original], ("id", "floor", "area", "condition"))
        ]
        # Room numbers are display data; the physical room UUID is never copied.
        for row in sections["rooms"]:
            row["room"] = str(row.pop("id", ""))
        if allowed("rates.view", "ARI_MANAGEMENT"):
            active_rooms = [r for r in snapshot.get("rooms", []) if r.get("active") is not False]
            for row, original in zip(sections["rooms"], active_rooms):
                price = type_prices.get(original.get("typeId"))
                if price is not None:
                    row.update(basePrice=price, currency=currency)
        fields = ("name", "capacity", "floor")
        if allowed("rates.view", "ARI_MANAGEMENT"):
            fields += ("price",)
        sections["roomTypes"] = catalog("roomTypes", fields)
        for row in sections["roomTypes"]:
            if "price" in row:
                row["basePrice"] = row.pop("price")
                row["currency"] = currency
        sections["roomBlocks"] = project(snapshot.get("roomBlocks", []), ("room", "start", "end"))
    if allowed("reservations.view", "RESERVATION_VIEW"):
        fields = ("status", "checkIn", "checkOut", "source")
        if allowed("cashbook.view", "CASHBOOK"):
            fields += ("total", "paid", "balance", "currency")
        sections["reservations"] = []
        for row in snapshot.get("bookings", []):
            value = project([row], fields)[0]
            value["rooms"] = ", ".join(
                str(room) for room in (row.get("rooms") or [row.get("room")]) if room is not None
            )
            sections["reservations"].append(value)
        sections["services"] = catalog("services", ("name", "price", "unit", "category"))
        for row in sections["services"]:
            if "price" in row:
                row["currency"] = currency
        sections["bookingSources"] = catalog("bookingSources", ("name", "type"))
    if allowed("cashbook.view", "CASHBOOK"):
        sections["paymentMethods"] = catalog("paymentMethods", ("name", "type"))
        sections["funds"] = catalog("funds", ("name", "type", "currency"))
        sections["cashDocuments"] = project(
            snapshot.get("cashDocuments", []),
            ("type", "date", "amount", "currency", "fund", "toFund"),
        )
        sections["ledger"] = project(
            snapshot.get("ledger", []), ("type", "date", "amount", "currency")
        )
    if allowed("pos.view", "POS_SALES"):
        sections["invoices"] = project(
            snapshot.get("posInvoices", []),
            ("status", "createdAt", "total", "paid", "balance", "currency"),
        )
    if allowed("housekeeping.view", "HOUSEKEEPING"):
        sections["housekeeping"] = project(
            snapshot.get("housekeepingTasks", []), ("room", "date", "kind", "status")
        )
        sections["shifts"] = project(
            snapshot.get("housekeepingShifts", []), ("date", "startTime", "endTime", "active")
        )
        sections["staff"] = project(snapshot.get("housekeepingStaff", []), ("name", "active"))
    if allowed("inventory.view", "INVENTORY_WAREHOUSE"):
        sections["stock"] = project(
            snapshot.get("stockBalances", []),
            ("item", "sku", "warehouse", "quantity", "unit", "minStock", "lowStock"),
        )
        sections["warehouses"] = catalog("warehouses", ("name",))
        sections["items"] = catalog("items", ("name", "sku", "unit", "minStock"))
    if allowed("rates.view", "ARI_MANAGEMENT"):
        sections["rates"] = [
            {**row, "roomType": types.get(original.get("roomTypeId"), ""), "currency": currency}
            for original in snapshot.get("rates", [])
            for row in project([original], ("date", "price", "stopSell"))
        ]
    if allowed("billing.view"):
        sections["subscription"] = project(
            [snapshot.get("subscription") or {}],
            ("planName", "status", "roomCount", "startDate", "endDate", "effectiveActive"),
        )
        sections["quota"] = [
            {"resource": key, **row}
            for key, values in snapshot.get("quota", {}).items()
            if key in {"rooms", "users"}
            for row in project([values], ("used", "limit"))
        ]
    if allowed("users.view"):
        sections["users"] = project(snapshot.get("users", []), ("name", "role", "active"))
    return {key: [row for row in rows if row] for key, rows in sections.items()}
