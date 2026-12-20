"""本地 JSON 适配层。购物车、价格、订单行和库存分配沿用 Oscar 实现。"""

import json
import re
from functools import wraps

from django.contrib.auth import authenticate, get_user_model
from django.core import signing
from django.db import transaction
from django.http import JsonResponse
from django.urls import path
from oscar.apps.basket.models import Basket
from oscar.apps.checkout.calculators import OrderTotalCalculator
from oscar.apps.order.models import Order
from oscar.apps.order.utils import OrderCreator
from oscar.apps.partner.models import StockRecord
from oscar.apps.partner.strategy import Default
from oscar.apps.shipping.methods import Free

User = get_user_model()


class Problem(Exception):
    def __init__(self, status, code):
        self.status = status
        self.code = code


def endpoint(*methods, public=False):
    def decorate(fn):
        @wraps(fn)
        def handle(request, **kwargs):
            try:
                if request.method not in methods:
                    raise Problem(405, "method")
                payload = {}
                if request.body:
                    if request.content_type != "application/json":
                        raise Problem(415, "content_type")
                    payload = json.loads(request.body)
                    if not isinstance(payload, dict):
                        raise Problem(422, "object_required")
                if not public:
                    token = request.headers.get("Authorization", "")
                    if not token.startswith("Bearer "):
                        raise Problem(401, "login_required")
                    uid = signing.loads(token[7:], salt="shop", max_age=1800)
                    request.user = User.objects.get(pk=uid, is_active=True)
                return fn(request, payload, **kwargs)
            except (json.JSONDecodeError, UnicodeError):
                return JsonResponse({"error": "bad_json"}, status=400)
            except (signing.BadSignature, User.DoesNotExist):
                return JsonResponse({"error": "login_required"}, status=401)
            except Problem as exc:
                return JsonResponse({"error": exc.code}, status=exc.status)

        return handle

    return decorate


@endpoint("POST", public=True)
def login(request, data):
    if set(data) != {"username", "password"} or not all(
        isinstance(v, str) and v for v in data.values()
    ):
        raise Problem(422, "credentials")
    user = authenticate(**data)
    if user is None:
        raise Problem(401, "credentials")
    return JsonResponse({"token": signing.dumps(user.pk, salt="shop")})


def stock(sku):
    row = StockRecord.objects.select_related("product").filter(partner_sku=sku).first()
    if row is None:
        raise Problem(404, "unknown_sku")
    return row


@endpoint("GET")
def product(request, data, sku):
    row = stock(sku)
    return JsonResponse({"sku": sku, "price": str(row.price), "available": row.net_stock_level})


def open_basket(user):
    basket, _ = Basket.objects.get_or_create(owner=user, status=Basket.OPEN)
    basket.strategy = Default()
    return basket


def lock_customer(user):
    # 同一买家的加购、下单和取消串行化。不同买家仍可在 MySQL 上并发操作。
    User.objects.select_for_update().only("pk").get(pk=user.pk)


@endpoint("GET", "PUT", "DELETE")
@transaction.atomic
def cart(request, data):
    lock_customer(request.user)
    basket = open_basket(request.user)
    if request.method == "DELETE":
        basket.flush()
    elif request.method == "PUT":
        qty = data.get("quantity")
        sku = data.get("sku")
        if (
            set(data) != {"sku", "quantity"}
            or type(qty) is not int
            or not 1 <= qty <= 99
            or not isinstance(sku, str)
            or not re.fullmatch("[a-z0-9-]{1,48}", sku)
        ):
            raise Problem(422, "invalid_line")
        row = stock(sku)
        if qty > row.net_stock_level:
            raise Problem(409, "out_of_stock")
        line = basket.lines.filter(stockrecord=row).first()
        if line:
            line.quantity = qty
            line.save(update_fields=["quantity"])
        else:
            basket.add_product(row.product, quantity=qty)
    return JsonResponse(
        {
            "items": [
                {"sku": line.stockrecord.partner_sku, "quantity": line.quantity}
                for line in basket.all_lines()
            ]
        }
    )


def summary(order, status=200):
    return JsonResponse(
        {
            "number": order.number,
            "state": order.status,
            "total": str(order.total_incl_tax),
            "currency": order.currency,
        },
        status=status,
    )


@endpoint("POST")
@transaction.atomic
def checkout(request, data):
    key = request.headers.get("Idempotency-Key", "")
    if data or not re.fullmatch("[a-z0-9-]{1,48}", key):
        raise Problem(422, "checkout_key")
    lock_customer(request.user)
    # 同一用户和请求键只对应一次结算。重试必须先查原单，不能误结算新购物车。
    number = f"{request.user.pk}-{key}"
    previous = Order.objects.filter(user=request.user, number=number).first()
    if previous:
        return summary(previous)
    basket = open_basket(request.user)
    quantities = {line.stockrecord_id: line.quantity for line in basket.all_lines()}
    if not quantities:
        raise Problem(409, "empty_cart")
    # 加购不会预占。按统一顺序锁住所有 SKU，检查当前可用量后才调用 Oscar 分配库存。
    rows = StockRecord.objects.filter(pk__in=quantities).order_by("pk").select_for_update()
    for row in rows:
        if row.net_stock_level < quantities[row.pk]:
            raise Problem(409, "out_of_stock")
    method = Free()
    charge = method.calculate(basket)
    total = OrderTotalCalculator().calculate(basket, charge)
    order = OrderCreator().place_order(
        basket=basket,
        user=request.user,
        total=total,
        shipping_method=method,
        shipping_charge=charge,
        order_number=number,
    )
    basket.submit()
    return summary(order, 201)


@endpoint("GET", "POST")
@transaction.atomic
def order_detail(request, data, number):
    lock_customer(request.user)
    order = Order.objects.select_for_update().filter(user=request.user, number=number).first()
    if not order:
        raise Problem(404, "unknown_order")
    if request.method == "POST":
        if data != {"action": "cancel"}:
            raise Problem(422, "invalid_action")
        if order.status == "Placed":
            for line in order.lines.order_by("stockrecord_id"):
                line.cancel_allocation(line.quantity)
            order.set_status("Cancelled")
    return summary(order)


urlpatterns = [
    path("login", login),
    path("products/<slug:sku>", product),
    path("cart", cart),
    path("orders", checkout),
    path("orders/<slug:number>", order_detail),
]
