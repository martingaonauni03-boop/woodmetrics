"""Datos del plan y estadísticas; el cálculo geométrico está en cutting.py."""

from datetime import datetime, date, timezone, timedelta
from .models import get_records
from .cutting import totals


def plan_source(order, catalog=None):
    if catalog is None:
        catalog = {table: get_records(table) for table in (
            'pieces', 'formats', 'settings', 'products', 'board_types')}
    pieces = [p for p in catalog['pieces'] if p['order_id'] == order['id']]
    type_ids = {piece['type_id'] for piece in pieces}
    formats = [f for f in catalog['formats'] if f['type_id'] in type_ids]
    return {
        'pieces': pieces, 'formats': formats,
        'settings': next(s for s in catalog['settings'] if s['id'] == order['setting_id']),
        'products': [p for p in catalog['products'] if p['order_id'] == order['id']],
        'materials': [t for t in catalog['board_types'] if t['id'] in type_ids],
    }


def current_plan(order, plan, source):
    return bool(plan and order['status'] != 'Cancelado'
                and plan['order_version'] == order['version']
                and plan['result'].get('source') == source)


def period_statistics(start, end, orders, plans, catalog):
    """Porcentaje ponderado: suma de desperdicio / suma de material utilizado."""
    groups = {}
    all_boards = []
    baseline_area = 0
    pending = 0
    valid_orders = set()
    for order in orders:
        created = datetime.fromisoformat(order['created_at'])
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        local_date = created.astimezone(timezone(timedelta(hours=-5))).date()
        if not start <= local_date < end or order['status'] == 'Cancelado':
            continue
        plan = plans.get(order['id'])
        source = plan_source(order, catalog)
        if not current_plan(order, plan, source):
            pending += 1
            continue
        result = plan['result']
        valid_orders.add(order['id'])
        baseline_area += result['baseline']['input_area']
        products = {p['id']: p for p in source['products']}
        for board in result['boards']:
            kind = products[board['product_id']]['kind']
            group = groups.setdefault(kind, {'boards': [], 'orders': set()})
            group['boards'].append(board)
            group['orders'].add(order['id'])
            all_boards.append(board)
    rows = []
    for kind, group in sorted(groups.items()):
        rows.append({'kind': kind, 'orders': len(group['orders']), **totals(group['boards'])})
    return {
        'rows': rows, 'totals': totals(all_boards), 'pending': pending,
        'orders': len(valid_orders), 'baseline_area': baseline_area,
    }


def weekly_statistics(week):
    year, number = week.split('-W')
    start = date.fromisocalendar(int(year), int(number), 1)
    orders = get_records('orders')
    plans = {p['order_id']: p for p in get_records('cutting_plans')}
    catalog = {table: get_records(table) for table in (
        'pieces', 'formats', 'settings', 'products', 'board_types')}
    current = period_statistics(start, start + timedelta(days=7), orders, plans, catalog)
    previous = period_statistics(start - timedelta(days=7), start, orders, plans, catalog)
    return {
        'current': current, 'previous': previous,
        'start': start.strftime('%d/%m/%Y'),
        'end': (start + timedelta(days=6)).strftime('%d/%m/%Y'),
        'previous_start': (start - timedelta(days=7)).strftime('%d/%m/%Y'),
        'previous_end': (start - timedelta(days=1)).strftime('%d/%m/%Y'),
    }
