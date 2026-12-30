#!/usr/bin/env python3
"""
Dream Girls — Interlinked JSON-LD entity graph generator (spec v3.6).

Builds ONE @graph per page with stable @id cross-references and injects it into
each page's <head> (replacing any prior JSON-LD). One main entity per page: the
full business node is on the home page only, every other page carries short
reference nodes. Build-time checks fail hard on any violation:

  1. @id integrity   — every referenced @id is defined on that same page
  2. property lint   — Rule-11 traps (audience on business, about/inLanguage
                       on Service, extra keys on EntryPoint, *-input on actions)
  3. one main entity — full business node on home only, identical reference
                       nodes elsewhere, no areaServed on Service, no price-0
                       Offer, every entity has both machine IDs or none,
                       every mention is named in the visible copy

Run from the repo root:  python3 tools/schema.py
"""
import json, re, sys, html as htmlmod
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://dreamgirlsstripclub.com"   # <-- swap when the custom domain is attached
LANG = "en-US"

# ─────────────────────────────────────────────────────────────────────────────
# BUSINESS FACTS (single source of truth — every value below is visible on-site)
# ─────────────────────────────────────────────────────────────────────────────
BIZ = {
    "name": "Dream Girls",
    "types": ["NightClub", "AdultEntertainment"],          # v3.1 multi-type: one entity
    "telephone": "+1-612-333-7326",
    "street": "12 N 5th St", "city": "Minneapolis", "region": "MN", "zip": "55403",
    "lat": 44.9799246, "lng": -93.2727167,                 # from the club's Google Maps link (not estimated)
    "map": "https://maps.app.goo.gl/zmz4iUMTAG7ftsHu6",
    "gmp": "https://www.google.com/maps/place/Dream+Girls+Strip+Club/@44.9799246,-93.2727167,17z/data=!3m1!4b1!4m6!3m5!1s0x52b3329069e89623:0xc9499bbe37a1f31c!8m2!3d44.9799246!4d-93.2727167!16s%2Fg%2F1wl4q7hw",
    "sameAs": [
        "https://x.com/dreamgirlsmpls",
        "https://www.instagram.com/dreamgirlsofficial/",
        "https://www.facebook.com/dreamgirlsminneapolis",
    ],
    "hours": [  # mirrors the hours table on specials.html + contact.html
        {"days": ["Wednesday", "Thursday"], "opens": "20:00", "closes": "03:00"},
        {"days": ["Friday", "Saturday"],    "opens": "20:00", "closes": "04:00"},
    ],
    "radius_mi": 30,
    "anchor_city": "Minneapolis", "state": "Minnesota",
    "alternateName": ["Dream Girls Minneapolis", "Dream Girls Strip Club"],
    # visible amenities / policies (this is where the 18+ signal lives — NOT `audience`, Rule 11)
    "amenities": [
        "18+ admission with valid photo ID",
        "Juice bar — no alcohol served",
        "Full-nude stage entertainment",
        "Private dance rooms",
        "VIP room",
        "Free popcorn nightly",
        "Open till 4AM on weekends",
    ],
}

# ENTITY LEDGER — Wikipedia title + Wikidata ID, confirmed 2026-12-30 through Wikipedia's own
# API (pageprops.wikibase_item). Never add an ID from memory: look it up, or leave the entity out.
# No usable article (redirect to something else): juice bar, mocktail, VIP room.
ENTITIES = {   # key: (display name, Wikipedia title, Wikidata ID, text that must be visible on the page)
    "strip_club":   ("Strip club",         "Strip_club",         "Q6586445", r"strip club"),
    "lap_dance":    ("Lap dance",          "Lap_dance",          "Q59195",   r"lap dances?|private dances?"),
    "stripper":     ("Stripper",           "Stripper",           "Q1141526", r"exotic dancers?|nude dancers?|showgirls?|entertainers?"),
    "nightlife":    ("Nightlife",          "Nightlife",          "Q1594437", r"nightlife|late-night|all night|night out"),
    "cabaret":      ("Cabaret",            "Cabaret",            "Q131183",  r"cabaret"),
    "cover_charge": ("Cover charge",       "Cover_charge",       "Q5179193", r"cover"),
    "popcorn":      ("Popcorn",            "Popcorn",            "Q165112",  r"popcorn"),
    "bachelor":     ("Bachelor party",     "Bachelor_party",     "Q1057959", r"bachelor "),
    "bachelorette": ("Bachelorette party", "Bachelorette_party", "Q56707",   r"bachelorette"),
    "birthday":     ("Birthday",           "Birthday",           "Q47223",   r"birthdays?"),
    "minneapolis":  ("Minneapolis",        "Minneapolis",        "Q36091",   r"minneapolis"),
    "minnesota":    ("Minnesota",          "Minnesota",          "Q1527",    r"minnesota|, MN"),
}
def entity(key, type_="Thing"):
    name, title, qid, _ = ENTITIES[key]
    return {"@type": type_, "name": name,
            "sameAs": ["https://en.wikipedia.org/wiki/" + title, "https://www.wikidata.org/wiki/" + qid]}

# Every topic the business covers — full business node (home page) only
KNOWS = ["strip_club", "lap_dance", "stripper", "nightlife", "cabaret", "cover_charge", "bachelor", "bachelorette", "birthday"]

# Related entities of a service page's subject → WebPage.mentions (each must be in the visible copy)
MENTIONS = {
    "parties.html":  ["strip_club", "bachelorette", "birthday", "cover_charge", "minneapolis"],
    "specials.html": ["strip_club", "stripper", "cover_charge", "popcorn", "birthday", "minneapolis"],
}

# ─────────────────────────────────────────────────────────────────────────────
# SERVICES — full on its own page, catalog node on home, name + url anywhere else
# ─────────────────────────────────────────────────────────────────────────────
SERVICES = {
    "parties": {
        "name": "Bachelor, bachelorette & group parties",
        "serviceType": "Group event hosting",
        "id": "/parties#service", "url": "/parties", "own_page": "parties.html",
        "blurb": "Birthdays, bachelor and bachelorette nights, and big group blowouts. Groups of six or more get free cover.",
        "category": "bachelor",
        "output": "A group night with free cover for six or more",
        "related": ["private-dances"],
    },
    "private-dances": {
        "name": "Private dances",
        "serviceType": "Private dance entertainment",
        "id": "/specials#service", "url": "/specials", "own_page": "specials.html",
        "blurb": "Topless and nude lap dances start at $20 on the floor. Private dances and the VIP room are priced at the club.",
        "category": "lap_dance",
        "output": "A private dance with an entertainer",
        "min_price": 20,                               # printed on specials.html
        "related": ["parties"],
    },
    "vip-room": {                                      # no page of its own: catalog node only
        "name": "VIP room", "id": "/#vip-room", "url": "/parties", "own_page": None, "category": None,
    },
}

# ─────────────────────────────────────────────────────────────────────────────
# PAGES — (subtype, breadcrumb name, mainEntity service slug or None)
# ─────────────────────────────────────────────────────────────────────────────
PAGES = {
    "index.html":     ("WebPage",        "Home",      None),
    "about.html":     ("AboutPage",      "About",     None),
    "specials.html":  ("WebPage",        "Specials",  "private-dances"),
    "roll-call.html": ("CollectionPage", "Roll Call", None),
    "parties.html":   ("WebPage",        "Parties",   "parties"),
    "gallery.html":   ("CollectionPage", "Gallery",   None),
    "contact.html":   ("ContactPage",    "Contact",   None),
    "employment.html":("WebPage",        "Employment", None),
    "auditions.html": ("WebPage",        "Showgirl Auditions", None),
    "faq.html":       ("WebPage",        "FAQ",       None),
    "terms.html":     ("WebPage",        "Terms & Conditions", None),
    "privacy.html":   ("WebPage",        "Privacy Policy",     None),
}

ID = lambda frag: f"{BASE}/#{frag}"
def page_url(f): return BASE + ("/" if f == "index.html" else "/" + f[:-5])  # clean URLs (Cloudflare 308s .html → extensionless)

# PHOTOS — the Sept 2026 venue shoot (assets/photos/, all 850x550).
# Ordered exactly like the gallery tabs: outside / interior / booths.
PHOTOS = [
    ("outside-03.jpg", "Dreamgirls marquee at 12 N 5th St — Where your fantasy begins"),
    ("outside-02.jpg", "Dreamgirls and Sneaky Pete's neon rooftop signs at night in downtown Minneapolis"),
    ("outside-01.jpg", "Dreamgirls entrance on N 5th Street next to the light rail platform"),
    ("outside-04.jpg", "Dreamgirls canopy over the sidewalk on 5th Street at night"),
    ("stage-04.jpg", "Main stage under blue lights with stage-side seating at Dream Girls"),
    ("club-01.jpg", "Main showroom with stage, poles and table seating"),
    ("club-02.jpg", "Stage-side view across the main floor toward the bar"),
    ("stage-01.jpg", "Main stage with sparkling floor and overhead stage lights"),
    ("club-03.jpg", "Full club floor with tiered seating and the main stage"),
    ("stage-03.jpg", "Wide view of the main stage, spiral staircase and stage rail"),
    ("club-05.jpg", "Stage and cocktail seating under the show lights"),
    ("stage-02.jpg", "Stage rail seating wrapping the main stage"),
    ("dj-booth.jpg", "The DJ booth that runs the room all night"),
    ("club-04.jpg", "Lounge seating on the club floor"),
    ("booth-04.jpg", "Row of private dance booth seating with cocktail tables"),
    ("booth-01.jpg", "Private dance booth chair and ottoman"),
    ("booth-02.jpg", "Semi-private booth seating area"),
    ("booth-03.jpg", "Private dance booth with mirrored wall"),
]

def node_photo(fn, caption):
    u = BASE + "/assets/photos/" + fn
    return {"@type": "ImageObject", "url": u, "contentUrl": u,
            "width": 850, "height": 550, "caption": caption}

# ─────────────────────────────────────────────────────────────────────────────
# NODE BUILDERS
# ─────────────────────────────────────────────────────────────────────────────
def node_website(page):
    ref = {"@type": "WebSite", "@id": ID("website"), "name": BIZ["name"], "url": BASE + "/"}
    if page != "index.html": return ref                # reference node: identical on every inner page
    return {**ref, "alternateName": BIZ["alternateName"], "publisher": {"@id": ID("business")}, "inLanguage": LANG}

def node_logo():
    return {"@type": "ImageObject", "@id": ID("logo"), "url": BASE + "/assets/dream-girls-logo.png",
            "contentUrl": BASE + "/assets/dream-girls-logo.png", "width": 450, "height": 205, "caption": "Dream Girls logo"}

def node_primary_image():
    return {"@type": "ImageObject", "@id": ID("primaryimage"), "url": BASE + "/assets/og-image.png",
            "contentUrl": BASE + "/assets/og-image.png", "width": 1200, "height": 630,
            "caption": "Dream Girls — 18+ full-nude strip club in downtown Minneapolis"}

def node_service_area():
    return {"@type": "GeoCircle", "@id": ID("service-area"),
            "description": f"{BIZ['radius_mi']}-mile service radius anchored on {BIZ['anchor_city']}, {BIZ['state']}",
            "geoMidpoint": {"@type": "GeoCoordinates", "latitude": BIZ["lat"], "longitude": BIZ["lng"]},
            "geoRadius": str(round(BIZ["radius_mi"] * 1609.34))}   # meters

def entry(url):
    return {"@type": "EntryPoint", "urlTemplate": url,
            "actionPlatform": ["http://schema.org/DesktopWebPlatform", "http://schema.org/MobileWebPlatform"]}

def node_business(page):
    b = BIZ
    ref = {"@type": b["types"], "@id": ID("business"), "name": b["name"], "url": BASE + "/"}
    if page != "index.html": return ref                # reference node: identical on every inner page
    return {**ref,
        "alternateName": b["alternateName"],
        "logo": {"@id": ID("logo")}, "image": {"@id": ID("primaryimage")},
        "telephone": b["telephone"],
        "address": postal_address(),
        "geo": {"@type": "GeoCoordinates", "latitude": b["lat"], "longitude": b["lng"]},
        "hasMap": b["map"],
        "openingHoursSpecification": [
            {"@type": "OpeningHoursSpecification", "dayOfWeek": h["days"], "opens": h["opens"], "closes": h["closes"]}
            for h in b["hours"]],
        "sameAs": b["sameAs"] + [b["gmp"]],
        "areaServed": [{"@id": ID("service-area")}, entity("minnesota", "State"), entity("minneapolis", "City")],
        "knowsAbout": [entity(k) for k in KNOWS],
        "publicAccess": True,
        "isAccessibleForFree": False,                 # cover charge is published
        "tourBookingPage": BASE + "/parties",    # party/VIP booking entry (Place scope)
        "amenityFeature": [{"@type": "LocationFeatureSpecification", "name": a, "value": True} for a in b["amenities"]],
        # only the cover price printed on the home page
        "makesOffer": [{"@type": "Offer", "name": "Cover until midnight", "price": COVER_EARLY, "priceCurrency": "USD"}],
        "hasOfferCatalog": {"@type": "OfferCatalog", "name": "Dream Girls services",
            "itemListElement": [{"@type": "Offer", "itemOffered": {"@id": service_id(k)}} for k in SERVICES]},
        "potentialAction": [
            {"@type": "ReserveAction", "name": "Book a party", "target": entry(BASE + "/contact#party")},
            {"@type": "ApplyAction",   "name": "Apply for employment", "target": entry(BASE + "/employment")},
            {"@type": "ApplyAction",   "name": "Request a showgirl audition", "target": entry(BASE + "/auditions")},
            {"@type": "AskAction",     "name": "Contact Dream Girls", "target": entry(BASE + "/contact")},
            {"@type": "CommunicateAction", "name": "Call Dream Girls", "target": entry("tel:+16123337326")},
        ],
    }

COVER_EARLY = "10"      # cover until midnight: printed on the home page and specials.html

def postal_address():
    b = BIZ
    return {"@type": "PostalAddress", "streetAddress": b["street"], "addressLocality": b["city"],
            "addressRegion": b["region"], "postalCode": b["zip"], "addressCountry": "US"}

def service_id(key): return BASE + SERVICES[key]["id"]

def node_service_catalog(key):
    """Home page only: the business's catalog."""
    s = SERVICES[key]
    n = {"@type": "Service", "@id": service_id(key), "name": s["name"], "url": BASE + s["url"], "provider": {"@id": ID("business")}}
    if s["category"]: n["category"] = entity(s["category"])
    return n

def node_service(key, page):
    """The service's own page only: the full node."""
    s = SERVICES[key]
    n = {"@type": "Service", "@id": service_id(key), "name": s["name"], "url": BASE + s["url"],
         "serviceType": s["serviceType"], "description": s["blurb"], "provider": {"@id": ID("business")},
         "category": entity(s["category"]),
         "serviceOutput": {"@type": "Thing", "name": s["output"]},
         "isRelatedTo": [{"@type": "Service", "name": SERVICES[r]["name"], "url": BASE + SERVICES[r]["url"]} for r in s["related"]],
         "mainEntityOfPage": {"@id": page_url(page) + "#webpage"}}
    if "min_price" in s:                               # "from $20" — a floor, not a fixed price
        n["offers"] = {"@type": "Offer", "url": page_url(page), "availability": "https://schema.org/InStock",
                       "priceSpecification": {"@type": "PriceSpecification", "minPrice": s["min_price"], "priceCurrency": "USD"}}
    return n

def node_breadcrumb(page):
    _, name, _ = PAGES[page]
    items = [{"@type": "ListItem", "position": 1, "name": "Home", "item": BASE + "/"}]
    if page != "index.html":
        items.append({"@type": "ListItem", "position": 2, "name": name, "item": page_url(page)})
    return {"@type": "BreadcrumbList", "@id": page_url(page) + "#breadcrumb", "itemListElement": items}

def read_meta(src):
    t = re.search(r"<title>(.*?)</title>", src, re.S).group(1)
    d = re.search(r'<meta name="description" content="([^"]*)"', src).group(1)
    return htmlmod.unescape(t).strip(), htmlmod.unescape(d).strip()

def node_webpage(page, src):
    subtype, _, main_slug = PAGES[page]
    title, desc = read_meta(src)
    home = page == "index.html"
    main = ID("business") if home else service_id(main_slug) if main_slug else None
    n = {"@type": subtype, "@id": page_url(page) + "#webpage", "url": page_url(page), "name": title,
         "description": desc, "isPartOf": {"@id": ID("website")}, "about": {"@id": main or ID("business")},
         "breadcrumb": {"@id": page_url(page) + "#breadcrumb"}, "primaryImageOfPage": {"@id": ID("primaryimage")},
         "inLanguage": LANG}
    if main: n["mainEntity"] = {"@id": main}
    if page in MENTIONS: n["mentions"] = [entity(k) for k in MENTIONS[page]]
    if page == "gallery.html":           # ImageGallery: every photo in the tabbed grid
        n["@type"] = [subtype, "ImageGallery"]
        n["associatedMedia"] = [node_photo(fn, cap) for fn, cap in PHOTOS]
    if page == "faq.html":
        n["hasPart"] = {"@id": page_url(page) + "#faq"}
    return n

def node_faq(page, src):
    """FAQPage: mirrors the visible <details> Q&A, HTML stripped."""
    qa = re.findall(r"<summary>(.*?)</summary>\s*<p>(.*?)</p>", src, re.S)
    assert qa and len(qa) == src.count("<summary>"), "FAQ schema and visible FAQ differ"
    strip = lambda x: htmlmod.unescape(re.sub(r"<[^>]+>", "", x)).strip()
    return {"@type": "FAQPage", "@id": page_url(page) + "#faq", "url": page_url(page), "name": "Dream Girls FAQ",
            "mainEntity": [{"@type": "Question", "name": strip(q),
                            "acceptedAnswer": {"@type": "Answer", "text": strip(a)}} for q, a in qa]}

EVENT_TZ = ZoneInfo("America/Chicago")
EVENT_WEEKS = 4          # upcoming occurrences emitted per weekly night
EVENT_IMAGES = [BASE + "/assets/og-image.png", BASE + "/assets/photos/stage-04.jpg", BASE + "/assets/photos/outside-03.jpg"]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

def nodes_events(page, today=None):
    """Recurring weekly nights published on specials.html (v3.1).

    Google's Event rich result needs a concrete startDate per Event — eventSchedule
    alone is reported as 'Missing field startDate'. So each weekly night is emitted
    as its next EVENT_WEEKS dated occurrences (local time, real UTC offset, DST-safe),
    each keeping the Schedule. Dates are computed at build time: re-run this script
    at least monthly so the occurrences stay in the future.
    """
    if page != "specials.html": return []
    today = today or datetime.now(EVENT_TZ).date()
    def ev(frag, name, day, desc):
        ahead = (WEEKDAYS.index(day) - today.weekday()) % 7
        out = []
        for w in range(EVENT_WEEKS):
            d = today + timedelta(days=ahead + 7 * w)
            start = datetime.combine(d, time(20, 0), EVENT_TZ)                      # doors 8PM
            end   = datetime.combine(d + timedelta(days=1), time(3, 0), EVENT_TZ)   # close 3AM next morning
            out.append({"@type": "Event", "@id": f"{page_url(page)}#{frag}-{d.isoformat()}", "name": name, "description": desc,
                "startDate": start.isoformat(), "endDate": end.isoformat(),
                "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
                "eventStatus": "https://schema.org/EventScheduled",
                "eventSchedule": {"@type": "Schedule", "byDay": "https://schema.org/" + day,
                                  "repeatFrequency": "P1W", "startTime": "20:00", "endTime": "03:00",
                                  "scheduleTimezone": "America/Chicago"},
                "image": EVENT_IMAGES,
                # Google's Event result needs location.address on this page; the business node here is only a reference
                "location": {"@type": "Place", "name": BIZ["name"], "address": postal_address()},
                "organizer": {"@id": ID("business")},
                "performer": {"@type": "PerformingGroup", "name": "Dream Girls entertainers", "url": BASE + "/about"},
                # the published cover; free entry for ID holders is in the description (never a price-0 Offer)
                "offers": {"@type": "Offer", "name": "Cover until midnight", "price": COVER_EARLY, "priceCurrency": "USD",
                           "availability": "https://schema.org/InStock", "url": page_url(page),
                           "validFrom": start.isoformat()}})                        # door offer — valid from doors open
        return out
    return (ev("college-night", "College Night Thursdays", "Thursday", "Free cover with college ID. Beverage purchase required.")
          + ev("military-night", "Military Wednesdays", "Wednesday", "Free cover with military ID."))

def check_events(graph, page):
    """Google Event rich-result fields: fail the build if any required/recommended one is missing."""
    for o in walk(graph):
        if o.get("@type") == "Event":
            for k in ("name", "startDate", "endDate", "location", "image", "performer", "offers"):
                assert o.get(k), f"[{page}] Event {o.get('@id')} missing `{k}`"
            assert o["offers"].get("validFrom"), f"[{page}] Event {o.get('@id')} missing offers.validFrom"
            assert datetime.fromisoformat(o["startDate"]).utcoffset() is not None, f"[{page}] startDate needs a UTC offset"

def build_graph(page, src):
    g = [node_website(page), node_business(page), node_primary_image(), node_breadcrumb(page), node_webpage(page, src)]
    if page == "index.html":
        g += [node_logo(), node_service_area()] + [node_service_catalog(k) for k in SERVICES]
    if PAGES[page][2]: g.append(node_service(PAGES[page][2], page))
    if page == "faq.html": g.append(node_faq(page, src))
    g += nodes_events(page)
    return {"@context": "https://schema.org", "@graph": g}

# ─────────────────────────────────────────────────────────────────────────────
# CHECKS
# ─────────────────────────────────────────────────────────────────────────────
def walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values(): yield from walk(v)
    elif isinstance(o, list):
        for v in o: yield from walk(v)

def check_ids(graph, page):
    defined, referenced = set(), set()
    for o in walk(graph):
        if "@id" in o:
            (defined if len(o) > 1 else referenced).add(o["@id"])
    dangling = referenced - defined
    assert not dangling, f"[{page}] dangling @id: {sorted(dangling)}"

def check_props(graph, page):
    for o in walk(graph):
        t = o.get("@type"); types = t if isinstance(t, list) else [t]
        if o.get("@id") == ID("business"):
            for bad in ("audience", "inLanguage"):
                assert bad not in o, f"[{page}] `{bad}` on business node (Rule 11)"
        if "Service" in types:
            for bad in ("about", "inLanguage"):
                assert bad not in o, f"[{page}] `{bad}` on Service (Rule 11)"
        if "EntryPoint" in types:
            extra = set(o) - {"@type", "urlTemplate", "actionPlatform"}
            assert not extra, f"[{page}] extra keys on EntryPoint {extra}"
        if any(str(x).endswith("Action") for x in types):
            bad = [k for k in o if k.endswith("-input")]
            assert not bad, f"[{page}] `-input` on {types}: {bad}"

FULL_ONLY = {"address", "sameAs", "knowsAbout", "areaServed", "hasOfferCatalog", "potentialAction", "openingHoursSpecification"}
_refs, _mains = {}, {}

def visible_text(src):
    body = re.sub(r"<(script|style).*?</\1>", " ", src[src.index("<body"):], flags=re.S)
    return " ".join(htmlmod.unescape(re.sub(r"<[^>]+>", " ", body)).split())

def check_one_entity(graph, page, src):
    nodes = graph["@graph"]; ids = [n["@id"] for n in nodes]
    assert len(ids) == len(set(ids)), f"[{page}] an @id is defined twice"
    by = {n["@id"]: n for n in nodes}
    for frag in ("business", "website"):
        n = by[ID(frag)]
        if page != "index.html":
            assert set(n) == {"@type", "@id", "name", "url"}, f"[{page}] {frag} must be a reference node"
            assert _refs.setdefault(frag, n) == n, f"[{page}] {frag} reference node differs"
        elif frag == "business":
            assert FULL_ONLY <= set(n), f"[{page}] full business node is missing {FULL_ONLY - set(n)}"
    wp = by[page_url(page) + "#webpage"]
    main = wp.get("mainEntity", {}).get("@id")
    if main:
        assert main in by and wp["about"]["@id"] == main, f"[{page}] about and mainEntity differ"
        assert _mains.setdefault(main, page) == page, f"[{page}] {main} is already the main entity of {_mains[main]}"
    known = {n: [f"https://en.wikipedia.org/wiki/{t}", f"https://www.wikidata.org/wiki/{q}"] for n, t, q, _ in ENTITIES.values()}
    for o in walk(graph):
        t = o.get("@type")
        if t == "Service": assert "areaServed" not in o, f"[{page}] areaServed on a Service"
        if t == "Offer": assert str(o.get("price", "1")) != "0", f"[{page}] Offer with price 0"
        if t in ("Thing", "City", "State") and "sameAs" in o:
            assert o["sameAs"] == known.get(o["name"]), f"[{page}] unledgered IDs on {o['name']}"
        assert not {"aggregateRating", "review"} & set(o), f"[{page}] ratings are never marked up"
    text = visible_text(src)
    for k in MENTIONS.get(page, []) + (KNOWS if page == "index.html" else []):
        assert re.search(ENTITIES[k][3], text, re.I), f"[{page}] entity {k} is not named in the visible copy"
    if page == "index.html":
        assert BIZ["street"] in text and "(612) 333-7326" in text and f"${COVER_EARLY}" in text, "home NAP/price not visible"

# ─────────────────────────────────────────────────────────────────────────────
# INJECT
# ─────────────────────────────────────────────────────────────────────────────
def inject(page):
    p = ROOT / page
    src = p.read_text()
    src = re.sub(r'\s*<script type="application/ld\+json">.*?</script>', "", src, flags=re.S)   # remove old JSON-LD
    graph = build_graph(page, src)
    check_ids(graph, page); check_props(graph, page); check_events(graph, page); check_one_entity(graph, page, src)
    js = json.dumps(graph, ensure_ascii=False, separators=(",", ":"))
    json.loads(js)  # parses
    tag = f'<script type="application/ld+json">{js}</script>\n</head>'
    assert src.count("</head>") == 1
    src = src.replace("</head>", tag, 1)
    p.write_text(src)
    return len(graph["@graph"])

if __name__ == "__main__":
    for page in PAGES:
        n = inject(page)
        print(f"  {page:16} {n:2} nodes  ✓ ids  ✓ props  ✓ one entity")
    print("schema build OK — 0 dangling @ids, 0 Rule-11 violations")
