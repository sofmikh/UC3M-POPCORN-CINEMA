import datetime
import os
from werkzeug.security import generate_password_hash

from . import db, model


def _read_poster(filename):
    posters_dir = os.path.join(os.path.dirname(__file__), "static", "posters")
    path = os.path.join(posters_dir, filename)
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read(), "image/jpeg"
    return None, None


def seed_users():
    if db.session.execute(db.select(model.User)).scalars().first():
        return None, None

    manager = model.User(
        email="manager@popcorncinema.com",
        name="Cinema Manager",
        password=generate_password_hash("manager123"),
        role="manager",
    )
    customer = model.User(
        email="sofia@uc3m.es",
        name="Sofia",
        password=generate_password_hash("cliente123"),
        role="customer",
    )
    db.session.add(manager)
    db.session.add(customer)
    db.session.commit()
    return manager, customer


def seed_ticket_prices():
    if db.session.execute(db.select(model.TicketPrice)).scalars().first():
        return {}

    rules = [
        (0, "Monday", 8.00, 1.00),
        (1, "Tuesday", 8.00, 1.00),
        (2, "Wednesday (Spectator Day)", 6.00, 0.75),
        (3, "Thursday", 8.00, 1.00),
        (4, "Friday", 8.00, 1.00),
        (5, "Saturday (Weekend)", 10.00, 1.25),
        (6, "Sunday (Weekend)", 10.00, 1.25),
    ]
    by_day = {}
    for dow, name, price, mult in rules:
        tp = model.TicketPrice(day_of_week=dow, day_name=name, price=price, multiplier=mult)
        db.session.add(tp)
        by_day[dow] = tp
    db.session.commit()
    return by_day


def seed_movies():
    if db.session.execute(db.select(model.Movie)).scalars().first():
        return None

    screen1 = model.Screen(name="Screen 1", capacity=96)
    screen2 = model.Screen(name="Screen 2 (VIP)", capacity=60)
    screen3 = model.Screen(name="Screen 3", capacity=80)
    db.session.add_all([screen1, screen2, screen3])

    love_data, love_mime = _read_poster("love_hypothesis.jpg")
    bola_data, bola_mime = _read_poster("la_bola_negra.jpg")
    barbie_data, barbie_mime = _read_poster("barbie.jpg")

    love = model.Movie(
        title="The Love Hypothesis",
        genre="Romance / Comedy",
        duration=118,
        age_rating="+12",
        synopsis="When a fake-dating experiment between two scientists turns into unexpected real feelings, chaos and romance collide in the academia lab.",
        poster_data=love_data,
        poster_mime_type=love_mime,
    )
    bola = model.Movie(
        title="La Bola Negra",
        genre="Mystery / Psychological Thriller",
        duration=105,
        age_rating="+16",
        synopsis="An enigmatic black sphere appears unexpectedly, unraveling secrets, hidden desires, and paranoia within an isolated community.",
        poster_data=bola_data,
        poster_mime_type=bola_mime,
    )
    barbie = model.Movie(
        title="Barbie in A Mermaid Tale",
        genre="Animation / Family / Adventure",
        duration=75,
        age_rating="All",
        synopsis="Merliah, a surfing champion from Malibu, discovers an astonishing family secret: she is actually a mermaid destined to save Oceana.",
        poster_data=barbie_data,
        poster_mime_type=barbie_mime,
    )
    # Past movie with only historical showtimes (hidden from main page)
    classic = model.Movie(
        title="Cinema Paradiso (Classic Archive)",
        genre="Drama / Classic",
        duration=124,
        age_rating="All",
        synopsis="A filmmaker recalls his childhood falling in love with the movies at his village theater in Sicily.",
        poster_data=None,
        poster_mime_type=None,
    )
    db.session.add_all([love, bola, barbie, classic])

    def day_at(days_offset, hour, minute):
        base = datetime.datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0)
        return base + datetime.timedelta(days=days_offset)

    # Upcoming 5 days for active movies (base prices: 8.00 standard, 10.00 VIP)
    schedule = {
        love: [
            [(screen1, 16, 30, 8.00), (screen2, 19, 15, 10.00), (screen1, 21, 45, 8.00)],
            [(screen1, 15, 45, 8.00), (screen2, 18, 30, 10.00), (screen1, 21, 15, 8.00), (screen2, 23, 10, 10.00)],
            [(screen1, 16, 0, 8.00), (screen2, 19, 0, 10.00), (screen1, 22, 0, 8.00)],
            [(screen1, 17, 15, 8.00), (screen2, 20, 0, 10.00), (screen1, 22, 30, 8.00)],
            [(screen1, 16, 30, 8.00), (screen2, 19, 30, 10.00), (screen1, 21, 45, 8.00)],
        ],
        bola: [
            [(screen1, 19, 0, 8.00), (screen2, 21, 45, 10.00), (screen3, 22, 50, 8.00)],
            [(screen3, 17, 30, 8.00), (screen2, 20, 45, 10.00), (screen3, 22, 45, 8.00)],
            [(screen2, 16, 30, 10.00), (screen1, 19, 15, 8.00), (screen2, 21, 30, 10.00)],
            [(screen3, 16, 45, 8.00), (screen1, 19, 45, 8.00), (screen2, 22, 30, 10.00)],
            [(screen3, 19, 0, 8.00), (screen1, 21, 45, 8.00), (screen2, 22, 15, 10.00)],
        ],
        barbie: [
            [(screen3, 16, 0, 8.00), (screen3, 17, 45, 8.00), (screen3, 19, 30, 8.00)],
            [(screen3, 12, 0, 8.00), (screen3, 15, 30, 8.00), (screen2, 16, 30, 10.00)],
            [(screen3, 12, 15, 8.00), (screen3, 16, 0, 8.00), (screen3, 18, 15, 8.00)],
            [(screen3, 14, 30, 8.00), (screen2, 17, 30, 10.00), (screen3, 19, 45, 8.00)],
            [(screen3, 12, 0, 8.00), (screen3, 16, 15, 8.00), (screen2, 17, 0, 10.00)],
        ],
    }

    ticket_prices = {
        tp.day_of_week: tp.multiplier
        for tp in db.session.execute(db.select(model.TicketPrice)).scalars().all()
    }

    created_showtimes = []
    for movie, days_list in schedule.items():
        for day_offset, slots in enumerate(days_list):
            for screen, hour, minute, base_price in slots:
                dt = day_at(day_offset, hour, minute)
                mult = ticket_prices.get(dt.weekday(), 1.0)
                st = model.Showtime(
                    movie=movie,
                    screen=screen,
                    show_time=dt,
                    price=round(base_price * mult, 2),
                )
                db.session.add(st)
                created_showtimes.append(st)

    # Past showtime (to verify historical bookings and future-only filtering)
    past_st = model.Showtime(
        movie=classic,
        screen=screen1,
        show_time=day_at(-7, 19, 0),
        price=7.50,
    )
    db.session.add(past_st)
    db.session.commit()
    return created_showtimes, past_st


def seed_food_and_packages():
    if db.session.execute(db.select(model.FoodItem)).scalars().first():
        return None

    # Food items
    butter_popcorn = model.FoodItem(
        name="Classic Butter Popcorn (L)",
        description="Freshly popped kernels with warm salted butter",
        price=4.50,
        category="food",
        is_active=True,
    )
    caramel_popcorn = model.FoodItem(
        name="Caramel & Sea Salt Popcorn",
        description="Crunchy glazed caramel popcorn with flaky sea salt",
        price=5.20,
        category="food",
        is_active=True,
    )
    nachos = model.FoodItem(
        name="Loaded Cheddar Nachos",
        description="Crispy tortilla chips, warm cheddar sauce & jalapeños",
        price=6.00,
        category="food",
        is_active=True,
    )
    hot_dog = model.FoodItem(
        name="Popcorn Cinema Hot Dog",
        description="Brioche bun, grilled sausage, crispy onions & mustard",
        price=5.50,
        category="food",
        is_active=True,
    )
    churros = model.FoodItem(
        name="Warm Churros & Chocolate",
        description="5 cinnamon sugar churros with rich dark chocolate dip",
        price=4.80,
        category="food",
        is_active=True,
    )
    retired_snack = model.FoodItem(
        name="Pumpkin Spice Popcorn (Seasonal)",
        description="Limited autumn edition — currently retired",
        price=5.00,
        category="food",
        is_active=False,
    )

    # Drinks
    cola = model.FoodItem(
        name="Classic Cola / Zero (500ml)",
        description="Ice-cold fountain cola with fresh lemon slice",
        price=3.20,
        category="drink",
        is_active=True,
    )
    slushie = model.FoodItem(
        name="Blue Raspberry Slushie",
        description="Frozen crushed ice with tangy blue raspberry syrup",
        price=4.00,
        category="drink",
        is_active=True,
    )
    iced_tea = model.FoodItem(
        name="Sparkling Peach Iced Tea",
        description="Brewed black tea infused with white peach & mint",
        price=3.50,
        category="drink",
        is_active=True,
    )
    lemonade = model.FoodItem(
        name="Homemade Pink Lemonade",
        description="Freshly squeezed lemon, raspberry & sparkling water",
        price=3.80,
        category="drink",
        is_active=True,
    )
    water = model.FoodItem(
        name="Mineral Water (500ml)",
        description="Still or sparkling chilled spring water",
        price=2.20,
        category="drink",
        is_active=True,
    )

    food_list = [
        butter_popcorn,
        caramel_popcorn,
        nachos,
        hot_dog,
        churros,
        retired_snack,
        cola,
        slushie,
        iced_tea,
        lemonade,
        water,
    ]
    db.session.add_all(food_list)
    db.session.flush()

    # Normalized packages (tickets + food items with quantities)
    solo_pack = model.Package(
        name="Solo Movie Pack",
        description="1 cinema ticket + large butter popcorn + 500ml cola",
        num_tickets=1,
        price=12.50,
        is_active=True,
    )
    date_pack = model.Package(
        name="Date Night Pack",
        description="2 cinema tickets + large popcorn + 2 colas + warm churros",
        num_tickets=2,
        price=24.00,
        is_active=True,
    )
    snack_combo = model.Package(
        name="Nachos & Slushies Combo",
        description="Snack-only deal (no tickets included): loaded nachos + 2 slushies",
        num_tickets=0,
        price=11.50,
        is_active=True,
    )
    retired_pack = model.Package(
        name="Summer Opening Pack",
        description="Retired promotional package kept for booking history",
        num_tickets=2,
        price=19.00,
        is_active=False,
    )
    db.session.add_all([solo_pack, date_pack, snack_combo, retired_pack])
    db.session.flush()

    pkg_items = [
        model.PackageFoodItem(package=solo_pack, food_item=butter_popcorn, quantity=1),
        model.PackageFoodItem(package=solo_pack, food_item=cola, quantity=1),
        model.PackageFoodItem(package=date_pack, food_item=butter_popcorn, quantity=1),
        model.PackageFoodItem(package=date_pack, food_item=cola, quantity=2),
        model.PackageFoodItem(package=date_pack, food_item=churros, quantity=1),
        model.PackageFoodItem(package=snack_combo, food_item=nachos, quantity=1),
        model.PackageFoodItem(package=snack_combo, food_item=slushie, quantity=2),
        model.PackageFoodItem(package=retired_pack, food_item=retired_snack, quantity=1),
    ]
    db.session.add_all(pkg_items)
    db.session.commit()
    return {
        "butter_popcorn": butter_popcorn,
        "slushie": slushie,
        "date_pack": date_pack,
        "retired_pack": retired_pack,
        "retired_snack": retired_snack,
    }


def seed_sample_bookings(customer, showtime_info, food_info):
    if db.session.execute(db.select(model.Booking)).scalars().first():
        return
    if not customer or not showtime_info or not food_info:
        return

    upcoming_showtimes, past_st = showtime_info
    # Pick a guaranteed future showtime (e.g. tomorrow)
    future_st = next(
        (st for st in upcoming_showtimes if st.show_time > datetime.datetime.now() + datetime.timedelta(hours=12)),
        upcoming_showtimes[-1],
    )

    # Upcoming booking using Date Night Pack (2 tickets) + 1 slushie
    upcoming_booking = model.Booking(
        user=customer,
        showtime=future_st,
        num_seats=2,
        total_price=food_info["date_pack"].price + food_info["slushie"].price,
        created_at=datetime.datetime.now() - datetime.timedelta(hours=2),
    )
    db.session.add(upcoming_booking)
    db.session.add(
        model.BookingPackage(
            booking=upcoming_booking,
            package=food_info["date_pack"],
            quantity=1,
            price_per_unit=food_info["date_pack"].price,
            tickets_per_unit=food_info["date_pack"].num_tickets,
        )
    )
    db.session.add(
        model.BookingFoodItem(
            booking=upcoming_booking,
            food_item=food_info["slushie"],
            quantity=1,
            price_per_unit=food_info["slushie"].price,
        )
    )
    db.session.add(model.BookingSeat(booking=upcoming_booking, showtime_id=future_st.id, seat="D5"))
    db.session.add(model.BookingSeat(booking=upcoming_booking, showtime_id=future_st.id, seat="D6"))

    # Past booking using retired package & retired snack (demonstrating why rows must not be deleted)
    past_booking = model.Booking(
        user=customer,
        showtime=past_st,
        num_seats=2,
        total_price=food_info["retired_pack"].price + food_info["retired_snack"].price,
        created_at=past_st.show_time - datetime.timedelta(days=1),
    )
    db.session.add(past_booking)
    db.session.add(
        model.BookingPackage(
            booking=past_booking,
            package=food_info["retired_pack"],
            quantity=1,
            price_per_unit=food_info["retired_pack"].price,
            tickets_per_unit=food_info["retired_pack"].num_tickets,
        )
    )
    db.session.add(
        model.BookingFoodItem(
            booking=past_booking,
            food_item=food_info["retired_snack"],
            quantity=1,
            price_per_unit=food_info["retired_snack"].price,
        )
    )
    db.session.add(model.BookingSeat(booking=past_booking, showtime_id=past_st.id, seat="E4"))
    db.session.add(model.BookingSeat(booking=past_booking, showtime_id=past_st.id, seat="E5"))
    db.session.commit()


def seed_db():
    _, customer = seed_users()
    seed_ticket_prices()
    showtime_info = seed_movies()
    food_info = seed_food_and_packages()
    seed_sample_bookings(customer, showtime_info, food_info)
