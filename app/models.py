from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True,
                              allow_inf_nan=False, strict=True)


class Point(Input):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class Seed(Input):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "riders": 2, "restaurants": 1, "customers": 1,
        "near": {"lat": 23.2599, "lng": 77.4126}, "rider_capacity": 2
    }]})
    riders: int = Field(ge=0, le=1000)
    restaurants: int = Field(ge=0, le=1000)
    customers: int = Field(ge=0, le=1000)
    near: Point
    rider_capacity: int = Field(default=2, ge=1, le=20)


class Account(BaseModel):
    id: str
    token: str


class Rider(Account):
    capacity: int


class Actors(BaseModel):
    riders: list[Rider]
    restaurants: list[Account]
    customers: list[Account]


class Item(Input):
    sku: Literal["THALI","POHA","CHAI","BAATI","KACHORI","GATTE","MIRCHI","GHEWAR"]
    quantity: int = Field(ge=1, le=100)


class NewOrder(Input):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "restaurant_id": "replace-with-restaurant-id",
        "items": [{"sku": "THALI", "quantity": 2}],
        "dropoff": {"lat": 23.265, "lng": 77.42}
    }]})
    restaurant_id: str = Field(min_length=1, max_length=100)
    items: list[Item] | None = Field(default=None, min_length=1, max_length=50)
    dropoff: Point | None = None
    total: int | None = Field(default=None, ge=1, le=100_000_000, description="Paise, evaluation only")


class Status(Input):
    status: Literal["PLACED", "ACCEPTED", "READY", "PICKED_UP", "DELIVERED", "CANCELLED"]


class Order(BaseModel):
    id: str
    status: str
    total: int
    paid: bool
    customer_id: str
    restaurant_id: str
    rider_id: str | None
    dropoff: Point


class Offer(BaseModel):
    offer_id: str
    order_id: str


class Inbox(BaseModel):
    offers: list[Offer]


class Paid(Input):
    order_id: str = Field(min_length=1, max_length=100)
    amount: int = Field(gt=0, le=100_000_000)


class Webhook(Input):
    id: str = Field(min_length=1, max_length=128)
    type: Literal["payment.succeeded"]
    data: Paid


class Ask(Input):
    model_config = ConfigDict(json_schema_extra={"examples": [
        {"order_id": "replace-with-order-id", "question": "Where is my order?"},
        {"order_id": "replace-with-order-id", "question": "Why is it late?"}
    ]})
    order_id: str = Field(min_length=1, max_length=100)
    question: str = Field(min_length=1, max_length=500)
