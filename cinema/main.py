import datetime

from flask import Blueprint, render_template, request, abort, redirect, url_for, flash
from flask_login import login_required, current_user
from sqlalchemy.exc import IntegrityError

from cinema import db, model

bp = Blueprint("main", __name__)


def screen_seat_grid(capacity: int):
    """Build row/column seat layout matching the screen's configured capacity."""
    capacity = max(1, int(capacity or 1))
    cols = 10
    for candidate in (12, 10, 8, 6):
        if capacity % candidate == 0 and capacity // candidate <= 16:
            cols = candidate
            break

    seat_rows = []
    valid_seats = set()
    remaining = capacity
    idx = 0
    while remaining > 0:
        row_label = chr(ord("A") + idx) if idx < 26 else f"R{idx + 1}"
        count = min(cols, remaining)
        seat_rows.append((row_label, count, cols // 2))
        for n in range(1, count + 1):
            valid_seats.add(f"{row_label}{n}")
        remaining -= count
        idx += 1
    return seat_rows, valid_seats


def format_day_label(d):
    today = datetime.date.today()
    if d == today:
        return "Today"
    if d == today + datetime.timedelta(days=1):
        return "Tomorrow"
    return d.strftime("%a %d %b")


def day_pricing_badge(d):
    if d.weekday() == 2:
        return "Spectator Day · -25%"
    return ""


def get_day_multiplier(d):
    tp = db.session.execute(
        db.select(model.TicketPrice).where(model.TicketPrice.day_of_week == d.weekday())
    ).scalar_one_or_none()
    if tp is not None:
        return tp.multiplier
    if d.weekday() == 2:
        return 0.75
    if d.weekday() in (5, 6):
        return 1.25
    return 1.0


def occupied_seats_for(showtime_id):
    query = db.select(model.BookingSeat.seat).where(
        model.BookingSeat.showtime_id == showtime_id
    )
    return db.session.execute(query).scalars().all()


def showtimes_for(movie_id):
    now = datetime.datetime.now()
    query = (
        db.select(model.Showtime)
        .where(
            model.Showtime.movie_id == movie_id,
            model.Showtime.show_time > now,
        )
        .order_by(model.Showtime.show_time)
    )
    return db.session.execute(query).scalars().all()


def get_active_menu_sections():
    packages = db.session.execute(
        db.select(model.Package)
        .where(model.Package.is_active.is_(True))
        .order_by(model.Package.id)
    ).scalars().all()
    items = db.session.execute(
        db.select(model.FoodItem)
        .where(model.FoodItem.is_active.is_(True))
        .order_by(model.FoodItem.id)
    ).scalars().all()
    foods = [i for i in items if i.category == "food"]
    drinks = [i for i in items if i.category == "drink"]
    return packages, foods, drinks


def booking_to_dict(b):
    showtime = b.showtime
    show_dt = showtime.show_time
    day = format_day_label(show_dt.date())

    seat_names = sorted(s.seat for s in b.seats)

    extras = []
    for bp_item in b.packages:
        ticket_note = (
            f" ({bp_item.tickets_per_unit * bp_item.quantity} ticket(s) incl.)"
            if bp_item.tickets_per_unit > 0
            else ""
        )
        extras.append(f"{bp_item.quantity}x {bp_item.package.name}{ticket_note}")

    for item in b.food_items:
        extras.append(f"{item.quantity}x {item.food_item.name}")

    return {
        "id": f"BK-{b.id}",
        "movie": showtime.movie.title,
        "showtime": f"{day}, {show_dt.strftime('%H:%M')} - {showtime.screen.name}",
        "seats": b.num_seats,
        "seat_list": ", ".join(seat_names) if seat_names else "—",
        "food": ", ".join(extras) if extras else "No food or packages",
        "total_price": b.total_price,
        "is_future": show_dt > datetime.datetime.now(),
    }


@bp.route("/")
def index():
    now = datetime.datetime.now()
    # Scalability: only unique movies with upcoming showtimes (> now)
    movies = db.session.execute(
        db.select(model.Movie)
        .join(model.Showtime)
        .where(model.Showtime.show_time > now)
        .distinct()
        .order_by(model.Movie.id)
    ).scalars().all()

    all_showtimes = db.session.execute(
        db.select(model.Showtime)
        .where(model.Showtime.show_time > now)
        .order_by(model.Showtime.show_time)
    ).scalars().all()

    available_dates = sorted({st.show_time.date() for st in all_showtimes})[:5]
    days = [
        {
            "iso": d.isoformat(),
            "label": format_day_label(d),
            "sub": d.strftime("%d %b"),
            "pricing": day_pricing_badge(d),
        }
        for d in available_dates
    ]

    day_param = request.args.get("day")
    selected_date = None
    if day_param:
        try:
            selected_date = datetime.date.fromisoformat(day_param)
        except ValueError:
            selected_date = None

    if selected_date not in available_dates:
        selected_date = available_dates[0] if available_dates else datetime.date.today()

    showtimes_by_movie = {}
    for st in all_showtimes:
        if st.show_time.date() == selected_date:
            showtimes_by_movie.setdefault(st.movie_id, []).append(st)

    return render_template(
        "main/index.html",
        movies=movies,
        days=days,
        selected_day=selected_date.isoformat(),
        selected_day_label=format_day_label(selected_date),
        selected_day_pricing=day_pricing_badge(selected_date),
        showtimes_by_movie=showtimes_by_movie,
    )


@bp.route("/movie/<int:movie_id>")
def movie_detail(movie_id):
    movie = db.get_or_404(model.Movie, movie_id)

    all_showtimes = showtimes_for(movie_id)
    grouped = {}
    for st in all_showtimes:
        d = st.show_time.date()
        if d not in grouped:
            grouped[d] = {
                "iso": d.isoformat(),
                "label": format_day_label(d),
                "sub": d.strftime("%d %b"),
                "pricing": day_pricing_badge(d),
                "showtimes": [],
            }
        grouped[d]["showtimes"].append(st)

    return render_template(
        "main/movie_detail.html",
        movie=movie,
        days_grouped=list(grouped.values()),
    )


@bp.route("/movie/<int:movie_id>/poster")
def movie_poster(movie_id):
    movie = db.get_or_404(model.Movie, movie_id)
    if not movie.poster_data:
        abort(404, f"Movie {movie_id} does not have a poster")
    return (
        movie.poster_data,
        200,
        {"Content-Type": movie.poster_mime_type or "image/jpeg"},
    )


@bp.route("/menu")
def menu():
    packages, foods, drinks = get_active_menu_sections()
    return render_template(
        "main/menu.html",
        packages=packages,
        foods=foods,
        drinks=drinks,
    )


@bp.route("/showtime/<int:showtime_id>/seats")
def seats(showtime_id):
    showtime = db.get_or_404(model.Showtime, showtime_id)
    movie = showtime.movie
    packages, foods, drinks = get_active_menu_sections()
    is_past = showtime.show_time <= datetime.datetime.now()
    is_manager = current_user.is_authenticated and current_user.is_manager
    seat_rows, _ = screen_seat_grid(showtime.screen.capacity)

    return render_template(
        "main/seats.html",
        movie=movie,
        showtime=showtime,
        day_label=format_day_label(showtime.show_time.date()),
        day_pricing=day_pricing_badge(showtime.show_time.date()),
        packages=packages,
        foods=foods,
        drinks=drinks,
        seat_rows=seat_rows,
        occupied=occupied_seats_for(showtime_id),
        is_past=is_past,
        is_manager=is_manager,
    )


@bp.route("/bookings", methods=["GET", "POST"])
@login_required
def bookings():
    if current_user.is_manager:
        abort(403)

    if request.method == "POST":
        chosen_seats = list(dict.fromkeys(request.form.getlist("seats")))
        showtime_id = request.form.get("showtime_id", type=int)
        showtime = db.session.get(model.Showtime, showtime_id) if showtime_id else None

        if not showtime or showtime.show_time <= datetime.datetime.now():
            flash("Invalid or past showtime selected.")
            return redirect(url_for("main.index"))

        if not chosen_seats:
            flash("Please choose at least one seat.")
            return redirect(url_for("main.seats", showtime_id=showtime.id))

        _, valid_seats = screen_seat_grid(showtime.screen.capacity)
        taken = set(occupied_seats_for(showtime.id))
        for seat in chosen_seats:
            if seat not in valid_seats or seat in taken:
                abort(400)

        active_packages = db.session.execute(
            db.select(model.Package).where(model.Package.is_active.is_(True))
        ).scalars().all()
        active_foods = db.session.execute(
            db.select(model.FoodItem).where(model.FoodItem.is_active.is_(True))
        ).scalars().all()

        package_lines = []
        package_tickets = 0
        total = 0.0

        for pkg in active_packages:
            qty = request.form.get(f"package_{pkg.id}", default=0, type=int)
            if qty and qty > 0:
                package_lines.append((pkg, qty))
                package_tickets += qty * pkg.num_tickets
                total += qty * pkg.price

        if len(chosen_seats) < package_tickets:
            flash(
                f"Your chosen package(s) include {package_tickets} ticket(s). "
                f"Please select at least {package_tickets} seat(s)."
            )
            return redirect(url_for("main.seats", showtime_id=showtime.id))

        # Bill only seats NOT already covered by package tickets
        extra_seats = len(chosen_seats) - package_tickets
        total += extra_seats * showtime.price

        food_lines = []
        for fi in active_foods:
            qty = request.form.get(f"food_{fi.id}", default=0, type=int)
            if qty and qty > 0:
                food_lines.append((fi, qty))
                total += qty * fi.price

        booking = model.Booking(
            user_id=current_user.id,
            showtime_id=showtime.id,
            num_seats=len(chosen_seats),
            total_price=round(total, 2),
            created_at=datetime.datetime.now(),
        )
        db.session.add(booking)

        for pkg, qty in package_lines:
            db.session.add(
                model.BookingPackage(
                    booking=booking,
                    package_id=pkg.id,
                    quantity=qty,
                    price_per_unit=pkg.price,
                    tickets_per_unit=pkg.num_tickets,
                )
            )

        for fi, qty in food_lines:
            db.session.add(
                model.BookingFoodItem(
                    booking=booking,
                    food_item_id=fi.id,
                    quantity=qty,
                    price_per_unit=fi.price,
                )
            )

        for seat in chosen_seats:
            db.session.add(model.BookingSeat(booking=booking, showtime_id=showtime.id, seat=seat))

        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("One or more selected seats were just booked by another customer. Please choose again.")
            return redirect(url_for("main.seats", showtime_id=showtime.id))
        return redirect(url_for("main.bookings"))

    query = (
        db.select(model.Booking)
        .where(model.Booking.user_id == current_user.id)
        .order_by(model.Booking.created_at.desc())
    )
    user_bookings = db.session.execute(query).scalars().all()
    my_bookings = [booking_to_dict(b) for b in user_bookings]

    return render_template("main/bookings.html", bookings=my_bookings)
