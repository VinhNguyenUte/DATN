from decimal import ROUND_HALF_UP, Decimal


def dinh_dang_tien(so_tien: Decimal, tien_te: str = "VND") -> str:
    """1250000 -> '1.250.000 ₫' (VND); các loại khác: '1,250.50 USD'."""
    if tien_te == "VND":
        v = int(Decimal(so_tien).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        return f"{v:,}".replace(",", ".") + " ₫"
    return f"{Decimal(so_tien).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,} {tien_te}"
