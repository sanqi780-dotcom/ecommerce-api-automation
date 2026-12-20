import os
import secrets
from decimal import Decimal
from threading import Thread
from uuid import uuid4

import django
import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.servers.basehttp import ThreadedWSGIServer, WSGIRequestHandler
from django.core.wsgi import get_wsgi_application
from django.db import connections

from framework.client import Buyer


@pytest.fixture(scope="session")
def server():
    os.environ["DJANGO_SETTINGS_MODULE"] = "shop.settings"
    django.setup()
    from django.apps import apps
    from django.contrib.sites.models import Site

    # 只对一次性测试库按当前模型建表，避免在每次功能测试重放全部历史迁移。
    settings.MIGRATION_MODULES = {a.label: None for a in apps.get_app_configs()}
    call_command("migrate", run_syncdb=True, interactive=False, verbosity=0)
    Site.objects.get_or_create(pk=1, defaults={"name": "Local", "domain": "localhost"})
    srv = ThreadedWSGIServer(("127.0.0.1", 0), WSGIRequestHandler)
    srv.set_app(get_wsgi_application())
    t = Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{srv.server_port}"
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(3)
        connections.close_all()


@pytest.fixture(scope="session")
def accounts(server):
    from django.contrib.auth import get_user_model

    buyers = []
    for _ in range(2):
        username = "u" + uuid4().hex[:12]
        password = secrets.token_urlsafe(24)
        get_user_model().objects.create_user(username=username, password=password)
        buyers.append(Buyer(server).login(username, password))
    return buyers


@pytest.fixture
def pair(accounts):
    yield accounts
    for user in accounts:
        user.call("DELETE", "/cart", 200)


@pytest.fixture
def buyer(pair):
    return pair[0]


@pytest.fixture(scope="session")
def catalog(server):
    from oscar.apps.catalogue.models import ProductClass
    from oscar.apps.partner.models import Partner

    tag = uuid4().hex[:12]
    return (
        ProductClass.objects.create(name="P" + tag, track_stock=True, requires_shipping=False),
        Partner.objects.create(name="S" + tag),
    )


@pytest.fixture
def item(catalog):
    from oscar.apps.catalogue.models import Product
    from oscar.apps.partner.models import StockRecord

    kind, partner = catalog

    def make(stock=3, price="19.90"):
        sku = "sku-" + uuid4().hex[:12]
        prod = Product.objects.create(title=sku, product_class=kind)
        StockRecord.objects.create(
            product=prod,
            partner=partner,
            partner_sku=sku,
            price=Decimal(price),
            price_currency="CNY",
            num_in_stock=stock,
            num_allocated=0,
        )
        return sku

    return make
