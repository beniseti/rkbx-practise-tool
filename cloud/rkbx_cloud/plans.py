"""Planes y comprobación de precios.

Decisión del usuario: pago mensual, y **ningún plan de pago puede costar menos de lo que cuesta
mantenerlo** (almacenamiento en el peor caso + comisión de cobro + parte de los costes fijos).
`check_pricing` lo calcula y el servidor no arranca si algún precio se queda corto.
"""

from __future__ import annotations

from dataclasses import dataclass

from .settings import Settings

FREE, NORMAL, PRO = "free", "normal", "pro"
ORDER = (FREE, NORMAL, PRO)
# Marca en `custom_data` de los productos y precios que crea `paddle setup` ({"app": …, "plan": …})
APP_TAG = "rkbx_cloud"

# Peor caso de lo que ocupa una sesión además del audio (registro del mezclador, forma de onda, JSON)
EXTRA_BYTES_PER_SESSION = 70_000_000


@dataclass(frozen=True)
class Plan:
    key: str
    label: str
    max_sessions: int
    price_eur: float          # al mes
    paddle_price_id: str | None
    max_session_s: int = 3 * 3600   # duración máxima de cada sesión en este plan
    can_share: bool = True          # enlaces privados (decisión del usuario: solo planes de pago)


def plans(s: Settings) -> dict[str, Plan]:
    return {
        # Decisión del usuario: el plan gratis admite sesiones de 1 h; los de pago, de 3 h.
        FREE: Plan(FREE, "Gratis", s.free_sessions, 0.0, None, min(s.free_max_session_s, s.max_session_s),
                   can_share=False),
        NORMAL: Plan(NORMAL, "Normal", s.normal_sessions, s.price_normal_eur, s.paddle_price_normal,
                     s.max_session_s),
        PRO: Plan(PRO, "Pro", s.pro_sessions, s.price_pro_eur, s.paddle_price_pro, s.max_session_s),
    }


def plan_for_price(s: Settings, price_ids: list[str], prices: list[dict] | None = None) -> str | None:
    """Plan de una suscripción por sus precios: los de `.env` y, si no, la marca `custom_data.plan`
    que pone `paddle setup` (así un precio antiguo, sustituido al cambiar el importe, sigue valiendo
    para quien ya estaba suscrito). La marca solo la pone el vendedor: el cliente no puede tocarla."""
    best = None
    for p in plans(s).values():
        if p.paddle_price_id and p.paddle_price_id in price_ids:
            if best is None or ORDER.index(p.key) > ORDER.index(best):
                best = p.key
    if best is None:
        for price in prices or []:
            cd = price.get("custom_data") or {}
            key = cd.get("plan")
            if cd.get("app") == APP_TAG and key in ORDER and key != FREE:
                if best is None or ORDER.index(key) > ORDER.index(best):
                    best = key
    return best


def max_session_gb(s: Settings) -> float:
    return (s.max_audio_bytes + EXTRA_BYTES_PER_SESSION) / 1e9


def monthly_cost_eur(s: Settings, plan: Plan) -> dict:
    """Coste mensual en el peor caso (todas las sesiones al máximo de tamaño).

    Los precios llevan el IVA incluido (en Paddle, `tax_mode: internal`): Paddle se queda el IVA del
    país del cliente, así que se cuenta el más alto de la UE (`vat_max_pct`) como coste."""
    storage = plan.max_sessions * max_session_gb(s) * s.storage_cost_eur_gb_month
    vat = plan.price_eur - plan.price_eur / (1 + s.vat_max_pct / 100)
    fee = plan.price_eur * s.payment_fee_pct / 100 + (s.payment_fee_fixed_eur if plan.price_eur else 0)
    fixed = s.fixed_cost_per_paid_user_eur if plan.price_eur else 0.0
    total = storage + vat + fee + fixed
    return {"storage": round(storage, 4), "vat": round(vat, 4), "fee": round(fee, 4),
            "fixed": round(fixed, 4), "total": round(total, 4)}


def check_pricing(s: Settings) -> list[str]:
    """Problemas de precios (lista vacía = todo bien)."""
    problems = []
    for p in plans(s).values():
        if p.key == FREE:
            continue
        c = monthly_cost_eur(s, p)
        if p.price_eur < c["total"]:
            problems.append(
                f"El plan {p.label} cuesta {p.price_eur:.2f} €/mes y mantenerlo puede costar "
                f"{c['total']:.2f} €/mes (almacenamiento {c['storage']:.2f} + IVA {c['vat']:.2f} "
                f"+ comisión {c['fee']:.2f} + fijos {c['fixed']:.2f})")
    order = [plans(s)[k].max_sessions for k in ORDER]
    if order != sorted(order):
        problems.append("Los límites de sesiones deben crecer de Gratis a Normal a Pro")
    return problems
