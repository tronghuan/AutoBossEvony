"""Pure rule evaluation logic (no I/O)."""
import logging
from dataclasses import dataclass
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class Decision:
    """Buy/skip decision with reason."""

    buy: bool
    reason: str


def normalize_currency(currency: str) -> str:
    """Normalize currency type for matching. E.g., 'resource:ore' -> 'resource'."""
    if currency.startswith("resource:"):
        return "resource"
    return currency


def evaluate_slot(
    matched_icon_id: Optional[str],
    matched_icon_name: Optional[str],
    currency: str,
    price: float,
    purchasable: bool,
    config: Dict,
    session_gems_spent: float,
    icon_rules: Optional[Dict[str, List[str]]] = None,
) -> Decision:
    """
    Evaluate whether to buy a slot.

    Args:
        matched_icon_id: Icon library ID if matched, else None.
        matched_icon_name: Icon display name if matched, else None.
        currency: 'gold', 'gem', 'resource:wood', etc.
        price: Numeric price in that currency.
        purchasable: Whether the slot is purchasable (not sold out).
        config: Runtime config dict with keys: general_rule_enabled, general_allowed_currencies,
                max_gems_per_purchase, max_gems_per_session, dry_run.
        session_gems_spent: Total gems spent so far in this session.
        icon_rules: Dict[icon_id -> List[allowed_currencies]]. Empty list or None = buy regardless.

    Returns:
        Decision(buy=bool, reason=str)
    """
    if not purchasable:
        return Decision(buy=False, reason="slot_not_purchasable")

    # Normalize currency for matching (e.g., 'resource:ore' -> 'resource')
    normalized_currency = normalize_currency(currency)

    # Hard cap: never exceed session gem limit
    if normalized_currency == "gem":
        if session_gems_spent + price > config["max_gems_per_session"]:
            return Decision(
                buy=False,
                reason=f"would_exceed_gem_cap({session_gems_spent}+{price} > {config['max_gems_per_session']})",
            )
        if price > config["max_gems_per_purchase"] and config["max_gems_per_purchase"] > 0:
            return Decision(
                buy=False,
                reason=f"gem_price_exceeds_per_purchase_limit({price} > {config['max_gems_per_purchase']})",
            )

    # Icon-specific rule (if matched)
    if matched_icon_id and icon_rules and matched_icon_id in icon_rules:
        allowed = icon_rules[matched_icon_id]
        if allowed:  # Non-empty rule: enforce currency match
            if normalized_currency not in allowed:
                return Decision(
                    buy=False,
                    reason=f"icon_rule_currency_mismatch(icon={matched_icon_name}, currency={currency} not in {allowed})",
                )
        # Empty rule or currency matches: proceed to purchase
        return Decision(buy=True, reason=f"icon_rule_match({matched_icon_name})")

    # No matched icon: apply general rule
    if not config["general_rule_enabled"]:
        return Decision(buy=False, reason="general_rule_disabled")

    if normalized_currency not in config["general_allowed_currencies"]:
        return Decision(
            buy=False,
            reason=f"general_rule_currency_not_allowed(currency={currency} not in {config['general_allowed_currencies']})",
        )

    return Decision(buy=True, reason="general_rule_match")
