from decimal import Decimal

MAX_JSON_DEPTH = 128


def validate_json_depth(value):
    """Bound container nesting independently of the Python decoder's stack limit."""
    stack = [iter((value,))]
    while stack:
        try:
            item = next(stack[-1])
        except StopIteration:
            stack.pop()
            continue
        if isinstance(item, (dict, list)):
            if len(stack) > MAX_JSON_DEPTH:
                raise ValueError("JSON nesting limit exceeded")
            stack.append(iter(item.values() if isinstance(item, dict) else item))


class ValueFormatter:
    @staticmethod
    def iso(value):
        return value.isoformat() if value else None

    @staticmethod
    def decimal_text(amount):
        return format(Decimal(amount), ".4f")
