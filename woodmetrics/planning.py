"""Datos del plan y estadísticas; el cálculo geométrico está en cutting.py."""

from datetime import datetime, date, timezone, timedelta
from math import ceil
from .models import get_records
from .cutting import totals, calculate_plan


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


def live_plan(order, plan, source):
    """Recalcula un plan existente si cambiaron sus datos, sin escribir desde una consulta."""
    if not plan or order['status'] == 'Cancelado':
        return None
    if current_plan(order, plan, source):
        return plan['result']
    if any(not piece.get('product_id') for piece in source['pieces']):
        return None
    try:
        result = calculate_plan(source['pieces'], source['formats'], source['settings'])
    except ValueError:
        return None
    result['source'] = source
    return result


def period_statistics(start, end, orders, plans, catalog):
    """Porcentaje ponderado: suma de desperdicio / suma de material utilizado."""
    groups = {}
    all_boards = []
    baseline_area = 0
    pending = 0
    valid_orders = set()
    order_rows = []
    for order in orders:
        created = datetime.fromisoformat(order['created_at'])
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        local_date = created.astimezone(timezone(timedelta(hours=-5))).date()
        if not start <= local_date < end or order['status'] == 'Cancelado':
            continue
        plan = plans.get(order['id'])
        source = plan_source(order, catalog)
        result = live_plan(order, plan, source)
        if result is None:
            pending += 1
            continue
        valid_orders.add(order['id'])
        baseline_area += result['baseline']['input_area']
        products = {p['id']: p for p in source['products']}
        product_boards = {}
        for board in result['boards']:
            kind = products[board['product_id']]['kind']
            group = groups.setdefault(kind, {'boards': [], 'orders': set()})
            group['boards'].append(board)
            group['orders'].add(order['id'])
            all_boards.append(board)
            product_boards.setdefault(board['product_id'], []).append(board)
        for product_id, boards in product_boards.items():
            product = products[product_id]
            order_rows.append({
                'order_id': order['id'], 'order': order['name'],
                'product': product['name'], 'kind': product['kind'], **totals(boards),
            })
    rows = []
    for kind, group in sorted(groups.items()):
        rows.append({'kind': kind, 'orders': len(group['orders']), **totals(group['boards'])})
    return {
        'rows': sorted(rows, key=lambda row: row['waste_area'], reverse=True), 'totals': totals(all_boards), 'pending': pending,
        'orders': len(valid_orders), 'baseline_area': baseline_area,
        'order_rows': sorted(order_rows, key=lambda row: row['waste_area'], reverse=True),
    }


def planning_data():
    orders = get_records('orders')
    plans = {p['order_id']: p for p in get_records('cutting_plans')}
    catalog = {table: get_records(table) for table in (
        'pieces', 'formats', 'settings', 'products', 'board_types')}
    return orders, plans, catalog


def weekly_statistics(week):
    year, number = week.split('-W')
    start = date.fromisocalendar(int(year), int(number), 1)
    orders, plans, catalog = planning_data()
    current = period_statistics(start, start + timedelta(days=7), orders, plans, catalog)
    previous = period_statistics(start - timedelta(days=7), start, orders, plans, catalog)
    return {
        'current': current, 'previous': previous,
        'start': start.strftime('%d/%m/%Y'),
        'end': (start + timedelta(days=6)).strftime('%d/%m/%Y'),
        'previous_start': (start - timedelta(days=7)).strftime('%d/%m/%Y'),
        'previous_end': (start - timedelta(days=1)).strftime('%d/%m/%Y'),
        'previous_week': (start-timedelta(days=7)).strftime('%G-W%V'),
        'next_week': (start+timedelta(days=7)).strftime('%G-W%V'),
    }


def waste_trend(week):
    """Seis semanas; los periodos sin planes no se representan como desperdicio cero."""
    year, number = week.split('-W')
    latest = date.fromisocalendar(int(year), int(number), 1)
    orders, plans, catalog = planning_data()
    points = []
    segments = []
    segment = []
    for index in range(6):
        start = latest - timedelta(weeks=5-index)
        report = period_statistics(start, start + timedelta(days=7), orders, plans, catalog)
        percent = report['totals']['waste_percent'] if report['orders'] else None
        point = {'label': start.strftime('%d/%m'), 'percent': percent,
                 'x': 45 + index * 60}
        points.append(point)
    maximum = max(5, ceil(max((p['percent'] or 0 for p in points), default=0) / 5) * 5)
    for point in points:
        percent = point['percent']
        point['y'] = 190 - percent / maximum * 150 if percent is not None else None
        if percent is None:
            if segment: segments.append(chart_segment(segment))
            segment = []
        else:
            segment.append(point)
    if segment: segments.append(chart_segment(segment))
    ticks = [{'value': value, 'y': 190-value/maximum*150} for value in (0, maximum/2, maximum)]
    return {'points': points, 'segments': segments, 'ticks': ticks,
            'has_data': any(p['percent'] is not None for p in points)}


def chart_segment(points):
    return {
        'line': ' '.join(f"{p['x']},{p['y']}" for p in points),
        'start_x': points[0]['x'], 'end_x': points[-1]['x'],
    }
