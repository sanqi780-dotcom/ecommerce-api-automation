from dataclasses import dataclass, field

import allure
import requests


@dataclass
class Buyer:
    base: str
    token: str = field(default="", repr=False)

    def call(self, method, path, expected, *, body=None, **kwargs):
        # 每次请求独立传递凭据，避免并发测试共享可变 Session 或串号。
        headers = kwargs.pop("headers", {}).copy()
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        with allure.step(f"{method} {path}"):
            with requests.Session() as session:
                session.trust_env = False
                reply = session.request(
                    method,
                    self.base + path,
                    json=body,
                    headers=headers,
                    timeout=12,
                    allow_redirects=False,
                    **kwargs,
                )
            assert reply.status_code in (
                expected if isinstance(expected, tuple) else (expected,)
            ), (
                method,
                path,
                reply.status_code,
                reply.text[:300] if path != "/login" else "login error",
            )
            return reply.status_code, reply.json()

    def login(self, username, password):
        _, data = self.call(
            "POST", "/login", 200, body={"username": username, "password": password}
        )
        self.token = data["token"]
        return self

    def put(self, sku, qty=1, expected=200):
        return self.call("PUT", "/cart", expected, body={"sku": sku, "quantity": qty})[1]

    def cart(self):
        return self.call("GET", "/cart", 200)[1]["items"]

    def available(self, sku):
        return self.call("GET", f"/products/{sku}", 200)[1]["available"]

    def buy(self, key, expected=201):
        return self.call("POST", "/orders", expected, headers={"Idempotency-Key": key})

    def cancel(self, number, expected=200):
        return self.call("POST", "/orders/" + number, expected, body={"action": "cancel"})[1]
