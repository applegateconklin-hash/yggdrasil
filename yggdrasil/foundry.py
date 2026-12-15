"""Deliveries into the existing Foundry inventory and local discovery of new stock."""

from . import mail, making


MAX_DELIVERY = 250


class DeliveryRejected(ValueError):
    pass


def initialize(db):
    db.execute("""CREATE TABLE larger_inventory (
        actor TEXT NOT NULL, material TEXT NOT NULL, units INTEGER NOT NULL CHECK(units BETWEEN 0 AND 999),
        PRIMARY KEY(actor,material)
    )""")
    db.execute("INSERT INTO larger_inventory SELECT actor,material,units FROM inventory")
    db.execute("DROP TABLE inventory")
    db.execute("ALTER TABLE larger_inventory RENAME TO inventory")
    db.execute("""CREATE TABLE foundry_deliveries (
        event_id INTEGER PRIMARY KEY REFERENCES events(id), sender TEXT NOT NULL, recipient TEXT NOT NULL,
        material TEXT NOT NULL, units INTEGER NOT NULL CHECK(units BETWEEN 1 AND 250), stock_after INTEGER NOT NULL,
        request_key TEXT NOT NULL, note TEXT NOT NULL, request_mail INTEGER REFERENCES mail(id),
        note_mail INTEGER REFERENCES mail(id), witnessed_event INTEGER REFERENCES events(id),
        UNIQUE(sender,request_key)
    )""")
    db.execute("CREATE INDEX foundry_deliveries_discovery ON foundry_deliveries(recipient,witnessed_event)")


def visible_inventory(db, actor, place):
    current = making.supplies(db, actor)
    if place == "workshop":
        return current
    for material, unseen in db.execute("SELECT material,sum(units) FROM foundry_deliveries "
                                       "WHERE recipient=? AND witnessed_event IS NULL GROUP BY material", (actor,)):
        amount = current.get(material, 0) - unseen
        if amount > 0:
            current[material] = amount
        else:
            current.pop(material, None)
    return current


def discover_stock(db, store, state):
    if state["identity"] is None or state["place"] != "workshop" or state["activity"]["kind"] == "moving":
        return
    if db.execute("SELECT 1 FROM foundry_deliveries WHERE recipient=? AND witnessed_event IS NULL LIMIT 1",
                  (store.resident_id,)).fetchone():
        seen = store.event(db, state, "world", "foundry_stock_seen", "Noticed the delivery at the Foundry.",
                           witness=store.resident_id, object="foundry_storage")
        db.execute("UPDATE foundry_deliveries SET witnessed_event=? WHERE recipient=? AND witnessed_event IS NULL",
                   (seen, store.resident_id))


def report(db, state, store):
    owner, resident = state["visitor"]["id"], store.resident_id
    available = making.supplies(db, resident)
    stock = [{"material": key, "name": name, "unit": unit, "quantity": available.get(key, 0)}
             for key, (name, unit) in making.MATERIAL_CATALOG.items()]
    deliveries = [dict(row) for row in db.execute(
        "SELECT d.event_id,d.material,d.units,d.stock_after,d.note,d.request_mail,d.note_mail,e.utc "
        "FROM foundry_deliveries d JOIN events e ON e.id=d.event_id "
        "WHERE d.sender=? AND d.recipient=? ORDER BY d.event_id DESC LIMIT 32", (owner, resident))]
    requests = [dict(row) for row in db.execute(
        "SELECT m.id,m.body,m.sent,EXISTS(SELECT 1 FROM foundry_deliveries d WHERE d.request_mail=m.id) AS fulfilled "
        "FROM mail m WHERE m.sender=? AND m.recipient=? AND m.kind='request' ORDER BY m.id DESC LIMIT 12",
        (resident, owner))]
    return {"world": store.world_id, "maximum": MAX_DELIVERY, "stock": stock, "deliveries": deliveries,
            "requests": requests}


def deliver(db, state, store, data, now):
    if data.keys() - {"world", "material", "quantity", "request_id", "note", "request_mail"}:
        raise DeliveryRejected("The delivery includes an unknown field.")
    if data.get("world") != store.world_id:
        raise DeliveryRejected("The selected world changed. Refresh its Foundry before delivering.")
    material, amount, key = data.get("material"), data.get("quantity"), data.get("request_id")
    note, reply = data.get("note", ""), data.get("request_mail")
    if not isinstance(material, str) or material not in making.MATERIAL_CATALOG:
        raise DeliveryRejected("Choose a supported Foundry material.")
    if type(amount) is not int or not 1 <= amount <= MAX_DELIVERY:
        raise DeliveryRejected("Enter a whole quantity between 1 and 250.")
    if not isinstance(key, str) or not mail.KEY.fullmatch(key) or len(key) > 52:
        raise DeliveryRejected("The delivery has an invalid request identifier.")
    if (not isinstance(note, str) or len(note) > 240 or "\x00" in note
            or any(0xD800 <= ord(ch) <= 0xDFFF for ch in note)):
        raise DeliveryRejected("Use a delivery note of at most 240 characters.")
    if reply is not None and (type(reply) is not int or not 0 < reply < 2**63):
        raise DeliveryRejected("Choose an available material request.")
    note = note.strip()
    owner, resident = state["visitor"]["id"], store.resident_id
    prior = db.execute("SELECT * FROM foundry_deliveries WHERE sender=? AND request_key=?", (owner, key)).fetchone()
    if prior:
        if (prior["recipient"], prior["material"], prior["units"], prior["note"], prior["request_mail"]) != (
                resident, material, amount, note, reply):
            raise DeliveryRejected("This delivery identifier already belongs to a different receipt.")
        return {"id": prior["event_id"], "duplicate": True}
    if reply and not db.execute("SELECT 1 FROM mail WHERE id=? AND sender=? AND recipient=? AND kind='request'",
                                (reply, resident, owner)).fetchone():
        raise DeliveryRejected("This request is unavailable in the selected world.")
    making.increment(db, resident, material, amount)
    total = making.supplies(db, resident)[material]
    event = store.event(db, state, "owner", "foundry_delivery", "The owner delivered supplies to the Foundry.",
                        sender=owner, recipient=resident, object="foundry_storage", material=material,
                        quantity=amount, request_mail=reply)
    note_mail = None
    if note:
        mail_key = "foundry-" + key
        previous, body, thread = mail.prepared(db, sender=owner, recipient=resident, body=note,
                                               kind="note", key=mail_key, reply=reply)
        if previous:
            raise DeliveryRejected("This delivery's note identifier is already in use.")
        note_mail = mail.insert(db, event=event, sender=owner, recipient=resident, body=body,
                                kind="note", key=mail_key, sent=now, reply=reply, thread=thread)
    db.execute("INSERT INTO foundry_deliveries VALUES(?,?,?,?,?,?,?,?,?,?,NULL)",
               (event, owner, resident, material, amount, total, key, note, reply, note_mail))
    return {"id": event, "duplicate": False}
