"""从测试进程的独立数据库连接读原始表，不复用服务端库存计算。"""

from django.db import connection


def snapshot(sku):
    # 一次查询取得库存、订单数、未取消的数量和订单行分配数，避免 N+1 查询。
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT s.num_in_stock, s.num_allocated, COUNT(l.id),
                   COALESCE(SUM(CASE WHEN o.status='Placed' THEN l.quantity ELSE 0 END),0),
                   COALESCE(SUM(l.num_allocated),0)
            FROM partner_stockrecord s
            LEFT JOIN order_line l ON l.stockrecord_id=s.id
            LEFT JOIN order_order o ON o.id=l.order_id
            WHERE s.partner_sku=%s
            GROUP BY s.id,s.num_in_stock,s.num_allocated
        """,
            [sku],
        )
        physical, allocated, lines, active, line_allocated = map(int, cursor.fetchone())
    assert 0 <= allocated <= physical, (sku, physical, allocated)
    assert allocated == active == line_allocated, (sku, allocated, active, line_allocated)
    return physical - allocated, lines


def assert_inventory(user, sku, available, lines):
    assert snapshot(sku) == (available, lines)
    assert user.available(sku) == available
