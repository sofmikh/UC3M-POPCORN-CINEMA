import datetime
from typing import List, Optional
import flask_login
from sqlalchemy import String, Integer, Float, DateTime, ForeignKey, LargeBinary, Boolean, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func
from . import db


class User(flask_login.UserMixin, db.Model):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(128), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    password: Mapped[str] = mapped_column(String(512))
    role: Mapped[str] = mapped_column(String(16), default="customer", server_default="customer")
    bookings: Mapped[List["Booking"]] = relationship(back_populates="user")

    @property
    def is_manager(self) -> bool:
        return self.role == "manager"


class Screen(db.Model):
    __tablename__ = "screens"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(32))
    capacity: Mapped[int] = mapped_column(Integer)
    showtimes: Mapped[List["Showtime"]] = relationship(back_populates="screen")


class Movie(db.Model):
    __tablename__ = "movies"

    MAX_POSTER_SIZE = 2 * 1024 * 1024  # 2 MiB

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(128))
    synopsis: Mapped[str] = mapped_column(String(2048))
    duration: Mapped[int] = mapped_column(Integer)  # duration in minutes
    age_rating: Mapped[str] = mapped_column(String(16))
    genre: Mapped[str] = mapped_column(String(64))
    poster_data: Mapped[Optional[bytes]] = mapped_column(LargeBinary(length=(2**32) - 1))
    poster_mime_type: Mapped[Optional[str]] = mapped_column(String(64))
    showtimes: Mapped[List["Showtime"]] = relationship(back_populates="movie")


class TicketPrice(db.Model):
    __tablename__ = "ticket_prices"

    id: Mapped[int] = mapped_column(primary_key=True)
    day_of_week: Mapped[int] = mapped_column(Integer)
    day_name: Mapped[str] = mapped_column(String(32))
    price: Mapped[float] = mapped_column(Float)
    multiplier: Mapped[float] = mapped_column(Float, default=1.0, server_default="1.0")


class Showtime(db.Model):
    __tablename__ = "showtimes"

    id: Mapped[int] = mapped_column(primary_key=True)
    movie_id: Mapped[int] = mapped_column(ForeignKey("movies.id"))
    screen_id: Mapped[int] = mapped_column(ForeignKey("screens.id"))
    show_time: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
    price: Mapped[float] = mapped_column(Float)

    movie: Mapped["Movie"] = relationship(back_populates="showtimes")
    screen: Mapped["Screen"] = relationship(back_populates="showtimes")
    bookings: Mapped[List["Booking"]] = relationship(back_populates="showtime")


class FoodItem(db.Model):
    __tablename__ = "food_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(String(256), server_default="")
    price: Mapped[float] = mapped_column(Float)
    category: Mapped[str] = mapped_column(String(32), default="food", server_default="food")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")


class Package(db.Model):
    __tablename__ = "packages"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(String(256), server_default="")
    num_tickets: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    price: Mapped[float] = mapped_column(Float)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")

    items: Mapped[List["PackageFoodItem"]] = relationship(
        back_populates="package", cascade="all, delete-orphan"
    )


class PackageFoodItem(db.Model):
    __tablename__ = "package_food_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    package_id: Mapped[int] = mapped_column(ForeignKey("packages.id"))
    food_item_id: Mapped[int] = mapped_column(ForeignKey("food_items.id"))
    quantity: Mapped[int] = mapped_column(Integer, default=1)

    package: Mapped["Package"] = relationship(back_populates="items")
    food_item: Mapped["FoodItem"] = relationship()


class Booking(db.Model):
    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    showtime_id: Mapped[int] = mapped_column(ForeignKey("showtimes.id"))
    num_seats: Mapped[int] = mapped_column(Integer, default=1)
    total_price: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="bookings")
    showtime: Mapped["Showtime"] = relationship(back_populates="bookings")
    food_items: Mapped[List["BookingFoodItem"]] = relationship(back_populates="booking")
    packages: Mapped[List["BookingPackage"]] = relationship(back_populates="booking")
    seats: Mapped[List["BookingSeat"]] = relationship(back_populates="booking")


class BookingFoodItem(db.Model):
    __tablename__ = "booking_food_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id"))
    food_item_id: Mapped[int] = mapped_column(ForeignKey("food_items.id"))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    price_per_unit: Mapped[float] = mapped_column(Float)

    booking: Mapped["Booking"] = relationship(back_populates="food_items")
    food_item: Mapped["FoodItem"] = relationship()


class BookingPackage(db.Model):
    __tablename__ = "booking_packages"

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id"))
    package_id: Mapped[int] = mapped_column(ForeignKey("packages.id"))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    price_per_unit: Mapped[float] = mapped_column(Float)
    tickets_per_unit: Mapped[int] = mapped_column(Integer, default=0)

    booking: Mapped["Booking"] = relationship(back_populates="packages")
    package: Mapped["Package"] = relationship()


class BookingSeat(db.Model):
    __tablename__ = "booking_seats"
    __table_args__ = (
        UniqueConstraint("showtime_id", "seat", name="uq_showtime_seat"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id"))
    showtime_id: Mapped[int] = mapped_column(ForeignKey("showtimes.id"))
    seat: Mapped[str] = mapped_column(String(8))

    booking: Mapped["Booking"] = relationship(back_populates="seats")
