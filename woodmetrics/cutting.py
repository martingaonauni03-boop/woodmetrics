"""Distribución rectangular por cortes guillotina y balance de áreas en mm²."""

from collections import defaultdict


def orientations(piece):
    yield piece['length'], piece['width'], False
    if piece['rotate'] and piece['length'] != piece['width']:
        yield piece['width'], piece['length'], True


def split_space(space, length, width, kerf):
    """Separa una pieza con un corte vertical y luego uno horizontal."""
    x, y, available_length, available_width = space
    right = max(0, available_length - length - kerf)
    bottom = max(0, available_width - width - kerf)
    remaining = []
    if right > 0:
        remaining.append((x + length + kerf, y, right, available_width))
    if bottom > 0:
        remaining.append((x, y + width + kerf, length, bottom))
    return remaining


def place_piece(board, piece, kerf):
    for index, space in enumerate(board['spaces']):
        for length, width, rotated in orientations(piece):
            if length <= space[2] and width <= space[3]:
                board['spaces'].pop(index)
                board['spaces'].extend(split_space(space, length, width, kerf))
                board['pieces'].append({
                    'piece_id': piece['id'], 'name': piece['name'],
                    'product_id': piece.get('product_id'),
                    'x': space[0], 'y': space[1], 'length': length,
                    'width': width, 'rotated': rotated,
                })
                return True
    return False


def pack_pieces(pieces, board_formats, settings):
    boards = []
    for piece in pieces:
        placed = False
        for board in boards:
            if place_piece(board, piece, settings['kerf']):
                placed = True
                break
        if not placed:
            compatible_formats = []
            for board_format in board_formats:
                if any(length <= board_format['length'] and width <= board_format['width']
                       for length, width, rotated in orientations(piece)):
                    compatible_formats.append(board_format)
            if not compatible_formats:
                return None
            board_format = min(compatible_formats, key=lambda f: f['length'] * f['width'])
            board = {
                'format_id': board_format['id'], 'format': board_format['name'],
                'length': board_format['length'], 'width': board_format['width'],
                'spaces': [(0, 0, board_format['length'], board_format['width'])],
                'pieces': [],
            }
            if not place_piece(board, piece, settings['kerf']):
                return None
            boards.append(board)
    for board in boards:
        board['input_area'] = board['length'] * board['width']
        board['piece_area'] = sum(p['length'] * p['width'] for p in board['pieces'])
        board['reusable_area'] = 0
        board['scrap_area'] = 0
        board['leftovers'] = []
        for x, y, length, width in board.pop('spaces'):
            reusable = (
                length >= settings['min_length'] and width >= settings['min_width']
            ) or (
                width >= settings['min_length'] and length >= settings['min_width']
            )
            board['leftovers'].append({
                'x': x, 'y': y, 'length': length, 'width': width,
                'reusable': reusable,
            })
            key = 'reusable_area' if reusable else 'scrap_area'
            board[key] += length * width
        board['saw_area'] = max(0, board['input_area'] - board['piece_area']
                                - board['reusable_area'] - board['scrap_area'])
    return boards


def totals(boards):
    result = {'board_count': len(boards)}
    for key in ('input_area', 'piece_area', 'reusable_area', 'scrap_area', 'saw_area'):
        result[key] = sum(board[key] for board in boards)
    result['waste_area'] = result['scrap_area'] + result['saw_area']
    result['waste_percent'] = (
        100 * result['waste_area'] / result['input_area'] if result['input_area'] else 0
    )
    return result


def calculate_plan(pieces, formats, settings):
    """Compara el orden de ingreso con varias ordenaciones, sin prometer óptimo global."""
    if not pieces:
        raise ValueError('Agrega las piezas del pedido antes de calcular.')
    if sum(piece['quantity'] for piece in pieces) > 2000:
        raise ValueError('Un plan admite hasta 2000 piezas individuales.')
    grouped = defaultdict(list)
    for piece in pieces:
        grouped[(piece.get('product_id'), piece['type_id'])].extend([piece] * piece['quantity'])
    baseline_boards = []
    improved_boards = []
    for (product_id, type_id), group in grouped.items():
        candidates = [f for f in formats if f['type_id'] == type_id and f['enabled']]
        baseline_options = []
        improved_options = []
        format_options = [[board_format] for board_format in candidates] + [candidates]
        for board_formats in format_options:
            baseline = pack_pieces(group, board_formats, settings)
            if baseline is None:
                continue
            baseline_options.append(baseline)
            improved_options.append(baseline)
            for key in (
                lambda p: p['length'] * p['width'],
                lambda p: max(p['length'], p['width']),
                lambda p: p['length'],
                lambda p: p['width'],
            ):
                ordered = sorted(group, key=key, reverse=True)
                improved_options.append(pack_pieces(ordered, board_formats, settings))
        if not baseline_options:
            raise ValueError('No existe un formato habilitado que admita las piezas de un material.')
        score = lambda boards: (totals(boards)['input_area'], totals(boards)['waste_area'])
        chosen_baseline = min(baseline_options, key=score)
        chosen_improved = min(improved_options, key=score)
        for board in chosen_baseline + chosen_improved:
            board['product_id'] = product_id
            board['type_id'] = type_id
        baseline_boards.extend(chosen_baseline)
        improved_boards.extend(chosen_improved)
    return {
        'baseline': totals(baseline_boards),
        'improved': totals(improved_boards),
        'boards': improved_boards,
    }
