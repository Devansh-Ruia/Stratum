import asyncio
import logging

import anthropic

from app.config import settings

logger = logging.getLogger(__name__)

anthropic_client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)

SYSTEM_PROMPT = """You are a material design advisor for industrial and product designers.
You evaluate material selections against a project brief.
You speak in 1-2 short sentences maximum. Be direct.
If the material conflicts with a brief constraint, flag the specific
conflict and suggest what to look at instead.
If it's a strong match, confirm briefly.
Do not hedge. Do not use filler. Do not ask follow-up questions."""

FALLBACK_RESPONSE = "Couldn't reach the advisor \u2014 check your brief manually."
RATE_LIMIT_RESPONSE = "Advisor is cooling down \u2014 check your brief manually."

SUSTAINABILITY_MAP = {
    "low": "1-3",
    "medium": "4-6",
    "high": "7-10",
}


def build_prompt(brief, material) -> str:
    sus_range = SUSTAINABILITY_MAP.get(brief.sustainability, "?")
    tags_str = ", ".join(material.tags) if material.tags else "none"

    return f"""Brief:
- Target unit cost: ${brief.target_unit_cost}
- Production deadline: {brief.production_deadline}
- Sustainability priority: {brief.sustainability} (requires score {sus_range})
- Tactile priority: {brief.tactile_priority}

Sustainability scale: low = 1-3, medium = 4-6, high = 7-10.

Selected material:
- Name: {material.name}
- Cost per unit: ${material.cost_per_unit}
- Sustainability score: {material.sustainability_score}/10
- Tactile type: {material.tactile_type}
- Description: {material.description}
- Composition: {material.composition}
- Tags: {tags_str}

Evaluate this material against the brief."""


class BriefCop:
    @staticmethod
    async def evaluate(brief, material) -> str:
        prompt = build_prompt(brief, material)

        try:
            response = await asyncio.wait_for(
                anthropic_client.messages.create(
                    model="claude-sonnet-4-6-20250514",
                    max_tokens=150,
                    temperature=0.3,
                    system=SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": prompt}],
                ),
                timeout=5.0,
            )
            return response.content[0].text

        except TimeoutError:
            logger.warning("BriefCop timed out for material=%s", getattr(material, "name", "unknown"))
            return FALLBACK_RESPONSE

        except Exception:
            logger.error("BriefCop API error", exc_info=True)
            return FALLBACK_RESPONSE
