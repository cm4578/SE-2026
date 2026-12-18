from decimal import Decimal

from django import template

register = template.Library()

# 星形畫在 24×24 的 viewBox 裡，左右兩端的 x 是 2 和 22（orders/stars.html）。
STAR_LEFT = 2
STAR_WIDTH = 20


@register.filter
def star_widths(value) -> list:
    """把 1–5 的星等或平均，換成五顆星各自要填滿的寬度（SVG 座標）。

    0 是空心，24 是整顆填滿。平均的小數照星形的寬度比例填，例如 4.2 的第 5 顆
    填 2 成。
    """
    widths = []
    for index in range(5):
        part = min(max(Decimal(value) - index, 0), 1)
        if part == 1:
            widths.append(24)
        elif part == 0:
            widths.append(0)
        else:
            widths.append(STAR_LEFT + STAR_WIDTH * part)
    return widths
