import datetime
import math

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from sqlalchemy import func, or_

from . import db, model
from .auth import manager_required
from .main import booking_to_dict, get_day_multiplier, day_pricing_badge

bp = Blueprint("manager", __name__, url_prefix="/manager")

TURNOVER_BUFFER_MINUTES = 20  # ads, trailers, and screen cleaning


def _find_overlapping_showtime(screen_id, show_dt, duration_minutes):
    new_start = show_dt.replace(tzinfo=None)
    new_end = new_start + datetime.timedelta(minutes=duration_minutes + TURNOVER_BUFFER_MINUTES)

    window_start = new_start - datetime.timedelta(hours=12)
    window_end = new_end + datetime.timedelta(hours=12)

    candidates = db.session.execute(
        db.select(model.Showtime).where(
            model.Showtime.screen_id == screen_id,
            model.Showtime.show_time >= window_start,
            model.Showtime.show_time <= window_end,
        )
    ).scalars().all()

    for ex in candidates:
        ex_start = ex.show_time.replace(tzinfo=None)
        ex_end = ex_start + datetime.timedelta(minutes=ex.movie.duration + TURNOVER_BUFFER_MINUTES)
        if new_start < ex_end and ex_start < new_end:
            return ex, ex_start, ex_end

    return None, None, None


@bp.route("/", strict_slashes=False)
@manager_required
def dashboard():
    now = datetime.datetime.now()
    stats = {
        "movies": db.session.execute(db.select(func.count(model.Movie.id))).scalar_one(),
        "upcoming_showtimes": db.session.execute(
            db.select(func.count(model.Showtime.id)).where(model.Showtime.show_time > now)
        ).scalar_one(),
        "active_food": db.session.execute(
            db.select(func.count(model.FoodItem.id)).where(model.FoodItem.is_active.is_(True))
        ).scalar_one(),
        "active_packages": db.session.execute(
            db.select(func.count(model.Package.id)).where(model.Package.is_active.is_(True))
        ).scalar_one(),
        "bookings": db.session.execute(db.select(func.count(model.Booking.id))).scalar_one(),
    }
    return render_template("manager/dashboard.html", stats=stats)


@bp.route("/api/movies")
@manager_required
def api_movies():
    q = request.args.get("q", "").strip()
    query = db.select(model.Movie)
    if q:
        query = query.where(model.Movie.title.ilike(f"%{q}%"))
    movies = db.session.execute(query.order_by(model.Movie.title).limit(10)).scalars().all()
    return jsonify([
        {
            "id": m.id,
            "title": m.title,
            "duration": m.duration,
            "genre": m.genre,
            "age_rating": m.age_rating,
        }
        for m in movies
    ])


@bp.route("/movies")
@manager_required
def movies():
    q = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)
    per_page = 6

    base_query = db.select(model.Movie)
    count_query = db.select(func.count(model.Movie.id))
    if q:
        pattern = f"%{q}%"
        base_query = base_query.where(model.Movie.title.ilike(pattern))
        count_query = count_query.where(model.Movie.title.ilike(pattern))

    total = db.session.execute(count_query).scalar_one()
    total_pages = max(1, math.ceil(total / per_page))
    page = max(1, min(page, total_pages))

    movie_list = db.session.execute(
        base_query.order_by(model.Movie.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).scalars().all()

    return render_template(
        "manager/movies.html",
        movies=movie_list,
        q=q,
        page=page,
        total_pages=total_pages,
        total=total,
    )


def _detect_image_mime(data: bytes):
    """Detect image MIME type from file magic bytes rather than untrusted headers."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _extract_poster(file_storage):
    if not file_storage or file_storage.filename == "":
        return None, None, None
    data = file_storage.read()
    if not data:
        return None, None, "Uploaded poster file is empty."
    if len(data) > model.Movie.MAX_POSTER_SIZE:
        return None, None, f"Poster exceeds max size ({model.Movie.MAX_POSTER_SIZE // (1024 * 1024)} MB)."
    mime = _detect_image_mime(data)
    if not mime:
        return None, None, "Uploaded poster must be a valid JPEG, PNG, GIF, or WebP image."
    return data, mime, None


@bp.route("/movies/new", methods=["GET", "POST"])
@manager_required
def new_movie():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        genre = request.form.get("genre", "").strip()
        age_rating = request.form.get("age_rating", "").strip()
        synopsis = request.form.get("synopsis", "").strip()
        duration = request.form.get("duration", type=int)

        if not title or not genre or not age_rating or not synopsis or not duration or duration <= 0:
            flash("Please fill in all movie fields with a valid duration.")
            return render_template("manager/movie_form.html", movie=None)

        poster_file = request.files.get("poster")
        data, mime, err = _extract_poster(poster_file)
        if err:
            flash(err)
            return render_template("manager/movie_form.html", movie=None)
        if data is None:
            flash("Please upload a movie poster image.")
            return render_template("manager/movie_form.html", movie=None)

        movie = model.Movie(
            title=title,
            genre=genre,
            age_rating=age_rating,
            duration=duration,
            synopsis=synopsis,
            poster_data=data,
            poster_mime_type=mime,
        )
        db.session.add(movie)
        db.session.commit()
        flash(f"Movie '{movie.title}' added with poster saved to database.")
        return redirect(url_for("manager.movies"))

    return render_template("manager/movie_form.html", movie=None)


@bp.route("/movies/<int:movie_id>/edit", methods=["GET", "POST"])
@manager_required
def edit_movie(movie_id):
    movie = db.get_or_404(model.Movie, movie_id)

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        genre = request.form.get("genre", "").strip()
        age_rating = request.form.get("age_rating", "").strip()
        synopsis = request.form.get("synopsis", "").strip()
        duration = request.form.get("duration", type=int)

        if not title or not genre or not age_rating or not synopsis or not duration or duration <= 0:
            flash("Please fill in all movie fields with a valid duration.")
            return render_template("manager/movie_form.html", movie=movie)

        poster_file = request.files.get("poster")
        if poster_file and poster_file.filename != "":
            data, mime, err = _extract_poster(poster_file)
            if err:
                flash(err)
                return render_template("manager/movie_form.html", movie=movie)
            movie.poster_data = data
            movie.poster_mime_type = mime

        movie.title = title
        movie.genre = genre
        movie.age_rating = age_rating
        movie.duration = duration
        movie.synopsis = synopsis
        db.session.commit()
        flash(f"Movie '{movie.title}' updated.")
        return redirect(url_for("manager.movies"))

    return render_template("manager/movie_form.html", movie=movie)


@bp.route("/showtimes")
@manager_required
def showtimes():
    now = datetime.datetime.now()
    filter_mode = request.args.get("filter", "upcoming")
    q = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)
    per_page = 12

    query = db.select(model.Showtime).join(model.Movie)
    count_query = db.select(func.count(model.Showtime.id)).join(model.Movie)

    if filter_mode == "upcoming":
        query = query.where(model.Showtime.show_time > now)
        count_query = count_query.where(model.Showtime.show_time > now)
    elif filter_mode == "past":
        query = query.where(model.Showtime.show_time <= now)
        count_query = count_query.where(model.Showtime.show_time <= now)

    if q:
        pattern = f"%{q}%"
        query = query.where(model.Movie.title.ilike(pattern))
        count_query = count_query.where(model.Movie.title.ilike(pattern))

    total = db.session.execute(count_query).scalar_one()
    total_pages = max(1, math.ceil(total / per_page))
    page = max(1, min(page, total_pages))

    order = model.Showtime.show_time.asc() if filter_mode == "upcoming" else model.Showtime.show_time.desc()
    rows = db.session.execute(
        query.order_by(order).offset((page - 1) * per_page).limit(per_page)
    ).scalars().all()

    booked_counts = {}
    if rows:
        st_ids = [st.id for st in rows]
        counts = db.session.execute(
            db.select(model.Booking.showtime_id, func.coalesce(func.sum(model.Booking.num_seats), 0))
            .where(model.Booking.showtime_id.in_(st_ids))
            .group_by(model.Booking.showtime_id)
        ).all()
        booked_counts = {sid: int(cnt) for sid, cnt in counts}

    return render_template(
        "manager/showtimes.html",
        showtimes=rows,
        booked_counts=booked_counts,
        filter_mode=filter_mode,
        q=q,
        page=page,
        total_pages=total_pages,
        total=total,
        now=now,
        buffer_minutes=TURNOVER_BUFFER_MINUTES,
    )


@bp.route("/showtimes/<int:showtime_id>/delete", methods=["POST"])
@manager_required
def delete_showtime(showtime_id):
    st = db.get_or_404(model.Showtime, showtime_id)
    has_bookings = db.session.execute(
        db.select(model.Booking.id).where(model.Booking.showtime_id == st.id)
    ).first()
    if has_bookings:
        flash("Cannot delete this showtime because it already has customer bookings.")
        return redirect(url_for("manager.showtimes"))

    title = st.movie.title
    when = st.show_time.strftime("%d/%m %H:%M")
    db.session.delete(st)
    db.session.commit()
    flash(f"Showtime for '{title}' on {when} deleted.")
    return redirect(url_for("manager.showtimes"))


@bp.route("/showtimes/new", methods=["GET", "POST"])
@manager_required
def new_showtime():
    screens = db.session.execute(db.select(model.Screen).order_by(model.Screen.id)).scalars().all()
    selected_movie_id = request.values.get("movie_id", type=int)
    selected_movie = db.session.get(model.Movie, selected_movie_id) if selected_movie_id else None

    movie_q = request.args.get("movie_q", "").strip()
    initial_movies_q = db.select(model.Movie)
    if movie_q:
        initial_movies_q = initial_movies_q.where(model.Movie.title.ilike(f"%{movie_q}%"))
    suggested_movies = db.session.execute(
        initial_movies_q.order_by(model.Movie.id.desc()).limit(8)
    ).scalars().all()

    if request.method == "POST":
        movie_id = request.form.get("movie_id", type=int)
        screen_id = request.form.get("screen_id", type=int)
        show_time_str = request.form.get("show_time", "").strip()
        price = request.form.get("price", type=float)

        movie = db.session.get(model.Movie, movie_id) if movie_id else None
        screen = db.session.get(model.Screen, screen_id) if screen_id else None

        if not movie or not screen or not show_time_str or price is None or price <= 0:
            flash("Please select a movie, screen, valid date/time, and positive price.")
            return render_template(
                "manager/showtime_form.html",
                screens=screens,
                selected_movie=movie,
                suggested_movies=suggested_movies,
                movie_q=movie_q,
                buffer_minutes=TURNOVER_BUFFER_MINUTES,
            )

        try:
            show_dt = datetime.datetime.fromisoformat(show_time_str)
        except ValueError:
            flash("Invalid date/time format.")
            return render_template(
                "manager/showtime_form.html",
                screens=screens,
                selected_movie=movie,
                suggested_movies=suggested_movies,
                movie_q=movie_q,
                buffer_minutes=TURNOVER_BUFFER_MINUTES,
            )

        overlap, ex_start, ex_end = _find_overlapping_showtime(screen.id, show_dt, movie.duration)
        if overlap:
            flash(
                f"Overlap on {screen.name}: '{overlap.movie.title}' runs "
                f"{ex_start.strftime('%d/%m %H:%M')}–{ex_end.strftime('%H:%M')} "
                f"(including {TURNOVER_BUFFER_MINUTES} min cleaning/ads buffer)."
            )
            return render_template(
                "manager/showtime_form.html",
                screens=screens,
                selected_movie=movie,
                suggested_movies=suggested_movies,
                movie_q=movie_q,
                buffer_minutes=TURNOVER_BUFFER_MINUTES,
            )

        mult = get_day_multiplier(show_dt.date())
        final_price = round(price * mult, 2)
        tag = day_pricing_badge(show_dt.date())

        st = model.Showtime(
            movie=movie,
            screen=screen,
            show_time=show_dt,
            price=final_price,
        )
        db.session.add(st)
        db.session.commit()
        note = f" ({tag})" if tag else ""
        flash(f"Showtime scheduled for '{movie.title}' on {show_dt.strftime('%d/%m %H:%M')} at {final_price:.2f} €{note}.")
        return redirect(url_for("manager.showtimes"))

    return render_template(
        "manager/showtime_form.html",
        screens=screens,
        selected_movie=selected_movie,
        suggested_movies=suggested_movies,
        movie_q=movie_q,
        buffer_minutes=TURNOVER_BUFFER_MINUTES,
    )


@bp.route("/food")
@manager_required
def food():
    items = db.session.execute(
        db.select(model.FoodItem).order_by(model.FoodItem.is_active.desc(), model.FoodItem.category, model.FoodItem.id)
    ).scalars().all()
    return render_template("manager/food.html", items=items)


def _parse_food_form():
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    category = request.form.get("category", "food").strip()
    price = request.form.get("price", type=float)
    if not name or category not in ("food", "drink") or price is None or price <= 0:
        return None
    return {
        "name": name,
        "description": description,
        "category": category,
        "price": round(price, 2),
    }


@bp.route("/food/new", methods=["GET", "POST"])
@manager_required
def new_food():
    if request.method == "POST":
        parsed = _parse_food_form()
        if not parsed:
            flash("Please provide a valid name, category (food or drink), and positive price.")
            return render_template("manager/food_form.html", item=None)

        item = model.FoodItem(**parsed, is_active=True)
        db.session.add(item)
        db.session.commit()
        flash(f"Added '{item.name}' to menu.")
        return redirect(url_for("manager.food"))

    return render_template("manager/food_form.html", item=None)


@bp.route("/food/<int:item_id>/edit", methods=["GET", "POST"])
@manager_required
def edit_food(item_id):
    item = db.get_or_404(model.FoodItem, item_id)
    if request.method == "POST":
        parsed = _parse_food_form()
        if not parsed:
            flash("Please provide a valid name, category (food or drink), and positive price.")
            return render_template("manager/food_form.html", item=item)

        item.name = parsed["name"]
        item.description = parsed["description"]
        item.category = parsed["category"]
        item.price = parsed["price"]
        db.session.commit()
        flash(f"Updated '{item.name}'.")
        return redirect(url_for("manager.food"))

    return render_template("manager/food_form.html", item=item)


@bp.route("/food/<int:item_id>/toggle", methods=["POST"])
@manager_required
def toggle_food(item_id):
    item = db.get_or_404(model.FoodItem, item_id)
    item.is_active = not item.is_active
    db.session.commit()
    state = "activated" if item.is_active else "retired"
    flash(f"'{item.name}' {state} (preserved in existing bookings & packages).")
    return redirect(url_for("manager.food"))


@bp.route("/packages")
@manager_required
def packages():
    pkgs = db.session.execute(
        db.select(model.Package).order_by(model.Package.is_active.desc(), model.Package.id)
    ).scalars().all()
    return render_template("manager/packages.html", packages=pkgs)


def _package_food_choices(pkg=None):
    existing_ids = {pi.food_item_id for pi in pkg.items} if pkg else set()
    clause = model.FoodItem.is_active.is_(True)
    if existing_ids:
        clause = or_(clause, model.FoodItem.id.in_(existing_ids))
    return db.session.execute(
        db.select(model.FoodItem)
        .where(clause)
        .order_by(model.FoodItem.is_active.desc(), model.FoodItem.category, model.FoodItem.name)
    ).scalars().all()


def _parse_package_form(food_choices):
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    num_tickets = request.form.get("num_tickets", default=0, type=int)
    price = request.form.get("price", type=float)

    if not name or num_tickets is None or num_tickets < 0 or price is None or price <= 0:
        return None, "Please enter a package name, non-negative number of tickets, and positive price."

    chosen_items = []
    for fi in food_choices:
        qty = request.form.get(f"qty_{fi.id}", default=0, type=int)
        if qty and qty > 0:
            chosen_items.append((fi, qty))

    if num_tickets == 0 and not chosen_items:
        return None, "A package must include at least 1 ticket or 1 food/drink item."

    return {
        "name": name,
        "description": description,
        "num_tickets": num_tickets,
        "price": round(price, 2),
        "chosen_items": chosen_items,
    }, None


@bp.route("/packages/new", methods=["GET", "POST"])
@manager_required
def new_package():
    food_choices = _package_food_choices()

    if request.method == "POST":
        parsed, err = _parse_package_form(food_choices)
        if err:
            flash(err)
            return render_template("manager/package_form.html", pkg=None, food_items=food_choices, qty_map={})

        pkg = model.Package(
            name=parsed["name"],
            description=parsed["description"],
            num_tickets=parsed["num_tickets"],
            price=parsed["price"],
            is_active=True,
        )
        db.session.add(pkg)

        for fi, qty in parsed["chosen_items"]:
            db.session.add(model.PackageFoodItem(package=pkg, food_item=fi, quantity=qty))

        db.session.commit()
        flash(
            f"Package '{pkg.name}' created ({pkg.num_tickets} ticket(s), "
            f"{len(parsed['chosen_items'])} food item(s))."
        )
        return redirect(url_for("manager.packages"))

    return render_template("manager/package_form.html", pkg=None, food_items=food_choices, qty_map={})


@bp.route("/packages/<int:pkg_id>/edit", methods=["GET", "POST"])
@manager_required
def edit_package(pkg_id):
    pkg = db.get_or_404(model.Package, pkg_id)
    food_choices = _package_food_choices(pkg)
    qty_map = {pi.food_item_id: pi.quantity for pi in pkg.items}

    if request.method == "POST":
        parsed, err = _parse_package_form(food_choices)
        if err:
            flash(err)
            return render_template("manager/package_form.html", pkg=pkg, food_items=food_choices, qty_map=qty_map)

        pkg.name = parsed["name"]
        pkg.description = parsed["description"]
        pkg.num_tickets = parsed["num_tickets"]
        pkg.price = parsed["price"]
        pkg.items.clear()
        db.session.flush()

        for fi, qty in parsed["chosen_items"]:
            db.session.add(model.PackageFoodItem(package=pkg, food_item=fi, quantity=qty))

        db.session.commit()
        flash(f"Package '{pkg.name}' updated.")
        return redirect(url_for("manager.packages"))

    return render_template("manager/package_form.html", pkg=pkg, food_items=food_choices, qty_map=qty_map)


@bp.route("/packages/<int:pkg_id>/toggle", methods=["POST"])
@manager_required
def toggle_package(pkg_id):
    pkg = db.get_or_404(model.Package, pkg_id)
    pkg.is_active = not pkg.is_active
    db.session.commit()
    state = "activated" if pkg.is_active else "retired"
    flash(f"Package '{pkg.name}' {state} (existing reservations remain intact).")
    return redirect(url_for("manager.packages"))


@bp.route("/prices", methods=["GET", "POST"])
@manager_required
def prices():
    price_rows = db.session.execute(
        db.select(model.TicketPrice).order_by(model.TicketPrice.day_of_week)
    ).scalars().all()

    if request.method == "POST":
        updated = 0
        for row in price_rows:
            new_mult = request.form.get(f"mult_{row.id}", type=float)
            new_price = request.form.get(f"price_{row.id}", type=float)
            if new_mult is not None and new_mult > 0 and new_price is not None and new_price > 0:
                row.multiplier = round(new_mult, 2)
                row.price = round(new_price, 2)
                updated += 1
        db.session.commit()
        flash(f"Updated pricing rules for {updated} day(s) of the week.")
        return redirect(url_for("manager.prices"))

    return render_template("manager/prices.html", prices=price_rows)


@bp.route("/bookings")
@manager_required
def all_bookings():
    q = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)
    per_page = 12

    base_query = (
        db.select(model.Booking)
        .join(model.User)
        .join(model.Showtime)
        .join(model.Movie)
    )
    count_query = (
        db.select(func.count(model.Booking.id))
        .join(model.User)
        .join(model.Showtime)
        .join(model.Movie)
    )

    if q:
        pattern = f"%{q}%"
        conditions = [
            model.User.name.ilike(pattern),
            model.User.email.ilike(pattern),
            model.Movie.title.ilike(pattern),
        ]
        cleaned = q.upper().replace("BK-", "").strip()
        if cleaned.isdigit():
            conditions.append(model.Booking.id == int(cleaned))
        filter_clause = or_(*conditions)
        base_query = base_query.where(filter_clause)
        count_query = count_query.where(filter_clause)

    total = db.session.execute(count_query).scalar_one()
    total_pages = max(1, math.ceil(total / per_page))
    page = max(1, min(page, total_pages))

    rows = db.session.execute(
        base_query.order_by(model.Booking.created_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).scalars().all()

    items = []
    for b in rows:
        info = booking_to_dict(b)
        info["customer"] = f"{b.user.name} ({b.user.email})"
        items.append(info)

    return render_template(
        "manager/bookings.html",
        bookings=items,
        q=q,
        page=page,
        total_pages=total_pages,
        total=total,
    )
