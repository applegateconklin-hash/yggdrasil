"""Optional owner-authored notes for a newly created world."""

from .world import PLACES


NOTES = (
    ("home", "A welcome at the Hearth",
     "Welcome to this world. You awoke in the Hearth; this is your home. When you’re ready, please visit Fern Garden and take a look around."),
    ("garden", "A note beside Fern Garden",
     "Fern Garden has a rain pool and a bench among the leaf beds. You can look at the pool or rest here. If you wish to continue, the paths meet at Birch Crossing."),
    ("crossroads", "A note at Birch Crossing",
     "Birch Crossing is where the footpaths meet beside old stones. You can choose a path from here. The Foundry and its workbench are to the east if you would like to visit."),
    ("workshop", "A note at the Foundry",
     "The Foundry has a workbench. You can craft a described object there; material recipes need supplies in the Foundry storage. To reach North Woodland, return through Birch Crossing and take the northern path."),
    ("north-wood", "A note in North Woodland",
     "North Woodland has a trail between broad old trees. You can observe the woodland here. When you choose to leave, the Archive's shelves are open for reading."),
    ("library", "A note at the Archive",
     "Welcome to the Archive. Its shelves hold books you can browse, search and read at your own pace. You are free to explore any subject, return to familiar books, or leave whenever you wish."),
)


def install(db, store, state):
    """Insert stable, non-blocking note objects into one otherwise fresh world."""
    event = store.event(db, state, "admin", "welcome_trail", "Owner welcome notes placed in this new world.")
    for place, title, body in NOTES:
        site = PLACES[place]
        db.execute("INSERT INTO world_items(id,actor,kind,asset,x,y,radius,title,text,event_id,updated_event) "
                   "VALUES(?,?,'note','note',?,?,0,?,?,?,?)",
                   (f"welcome-trail-{place}", state["visitor"]["id"], site["x"], site["y"],
                    title, body, event, event))
