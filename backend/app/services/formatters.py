"""Formatting helpers for legal contract and matter summaries."""


def format_inr_lakh(amount_lakh: float) -> str:
    """Format an INR Lakh amount cleanly for display."""
    if amount_lakh < 0:
        raise ValueError("amount_lakh must be non-negative")
    if amount_lakh >= 100:
        return f"INR {amount_lakh / 100:.2f} Cr"
    return f"INR {amount_lakh:.2f} Lakh"
