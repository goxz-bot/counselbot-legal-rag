"""Formatting helpers for legal contract and matter summaries."""

import math

__all__ = ["format_inr_lakh"]


def format_inr_lakh(amount_lakh: float) -> str:
    """Format an INR Lakh amount cleanly for display."""
    if not math.isfinite(amount_lakh):
        raise ValueError("amount_lakh must be a finite number")
    if amount_lakh < 0:
        raise ValueError("amount_lakh must be non-negative")
    if amount_lakh >= 100:
        return f"INR {amount_lakh / 100:.2f} Cr"
    return f"INR {amount_lakh:.2f} Lakh"
