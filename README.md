# 电商订单与库存接口自动化测试

两位顾客同时购买最后一件商品，如何验证只成交一次，失败者购物车仍在，取消订单后库存也正确恢复？本项目从 HTTP 响应、订单明细和库存表三个角度验证结果。

[![Shop regression](https://github.com/sanqi780-dotcom/ecommerce-api-automation/actions/workflows/regression.yml/badge.svg)](https://github.com/sanqi780-dotcom/ecommerce-api-automation/actions/workflows/regression.yml)

**[本机实测报告](reports/测试报告.md) · [逐轮结果](reports/mysql-rounds.json) · [学习路线](docs/学习路线.md)**

## 运行

使用 Python 3.12。下面从空目录开始，Windows Git Bash 下执行。已有仓库时从创建虚拟环境开始。

```bash
git clone https://github.com/sanqi780-dotcom/ecommerce-api-automation.git
cd ecommerce-api-automation
python -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt
python -m pytest -q
```

Linux 和 macOS 使用 source .venv/bin/activate。Windows 也可在环境就绪后双击 run-tests.cmd。本机学习环境支持仓库上级的 .shop-venv。脚本默认使用 SQLite，在 out 生成 JUnit 与 Allure 数据，若上级已安装专用 Allure CLI 则同时生成独立 HTML。

默认无需常驻后端。pytest 按当前模型创建临时 SQLite 数据库，在 127.0.0.1 随机端口运行 Django 线程服务器。买家通过 requests 访问实际 HTTP 端口。测试后关闭服务器，释放临时库。预期 68 项通过，包含 31 组 YAML 数据和 3 个并发场景。

## 系统边界

使用 [Django Oscar](https://github.com/django-oscar/django-oscar) 4.2.1 的商品、购物车、库存分配、订单创建与取消分配逻辑。在此基础上编写本项目专用的本地 JSON 接口、登录认证、加锁和请求幂等规则。没有接入实际商家、支付或外部站点。本仓库的接口契约不代表 Oscar 上游提供相同的 REST API。

| 文件 | 职责 |
|---|---|
| shop/views.py | Django 适配层，购物车、订单、行锁、冲突与取消 |
| framework/client.py | 统一请求、身份、超时、响应断言、Allure 步骤 |
| framework/audit.py | 从独立连接执行参数化 SQL，核对库存、有效订单和分配合计 |
| tests/conftest.py | 临时 HTTP 服务、随机买家、商品、测试后清空购物车 |
| data/cases.yaml | 商品编号、数量边界和金额精度 |
| tests/test_orders.py | 幂等重试、订单归属、多商品异常回滚 |
| tests/test_race.py | 线程屏障、末件竞争、并发下单和取消 |

| 请求 | 行为 |
|---|---|
| POST /login | 测试账号登录，获取 30 分钟有效的签名令牌 |
| GET /products/{sku} | 查询单价及可售量 |
| GET、PUT、DELETE /cart | 查看、按 SKU 设置绝对数量、清空 |
| POST /orders | 请求头 Idempotency-Key 指定结算键。首次成功 201，重放 200，库存不足 409 |
| GET、POST /orders/{number} | 读取订单或提交 {"action":"cancel"}；重复取消不重复释放 |

服务仅用于回环地址上的自动测试。每次运行建立两个随机买家，每项测试使用新 SKU。测试按顺序运行，只有场景内部并发。不要用 pytest-xdist 共享同一个测试库。默认不启用历史迁移，不适合作为商城生产服务。

## MySQL 和并发回归

GitHub Actions 自动创建 MySQL 8.0 服务容器。本地复现请使用专门的临时实例，在 127.0.0.1 预建空库 shop_test 和仅对该库有建表、索引、外键及读写权限的 shop_runner 账号。以下为 Git Bash 示例，端口按实际调整。不要把测试指向已有业务库。MySQL 模式保留数据，重复运行请使用新空库。

```bash
export SHOP_MYSQL_PORT=3306
read -rsp 'Temporary MySQL password: ' SHOP_MYSQL_PASSWORD; echo
export SHOP_MYSQL_PASSWORD
export SHOP_ROUNDS=30
python -m pytest -q --junitxml=out/mysql.xml --alluredir=out/allure-results --clean-alluredir
unset SHOP_MYSQL_PORT SHOP_MYSQL_PASSWORD SHOP_ROUNDS
```

单独执行并发场景使用 python -m pytest -v -m race。SHOP_ROUNDS 控制末件竞争的重复次数，范围 1 到 100，默认 5。SQLite 用 IMMEDIATE 写事务，MySQL 用 READ COMMITTED 和行锁；两者不能视为相同的并发模型。

## 查看结果

装有 Java 和 Node.js 时，可在生成结果后执行以下命令。只会刷新指定报告目录。双击 out/html/index.html 查看。

```bash
npx --yes allure-commandline@2.34.1 generate out/allure-results --single-file --clean -o out/html
```

每次 push 和 pull_request 触发 [Shop regression](.github/workflows/regression.yml)。SQLite 任务执行 Ruff 和回归，MySQL 任务另跑 30 轮末件竞争，归档 JUnit、Allure 原始结果和单文件 HTML。从 Actions 的运行摘要下载 mysql-allure，解压并打开 html/index.html。CI 中的临时口令仅用于一次性服务容器。
