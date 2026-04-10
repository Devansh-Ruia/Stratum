from datetime import date
from unittest.mock import AsyncMock, patch, MagicMock

from app.advisor.brief_cop import BriefCop, build_prompt


class TestBuildPrompt:
    def test_builds_prompt_with_brief_and_material(self):
        brief = MagicMock(
            target_unit_cost=15.00,
            production_deadline=date(2026, 6, 1),
            sustainability="high",
            tactile_priority="textured",
        )
        material = MagicMock(
            name="Chrome Leather",
            cost_per_unit=12.50,
            sustainability_score=4,
            tactile_type="smooth",
            description="Traditional leather",
            composition="100% bovine",
            tags=["leather", "premium"],
        )

        prompt = build_prompt(brief, material)
        assert "$15.0" in prompt
        assert "2026-06-01" in prompt
        assert "high" in prompt
        assert "Chrome Leather" in prompt
        assert "4/10" in prompt
        assert "Sustainability scale:" in prompt

    def test_prompt_includes_sustainability_mapping(self):
        brief = MagicMock(
            target_unit_cost=10.00,
            production_deadline=date(2026, 6, 1),
            sustainability="medium",
            tactile_priority="smooth",
        )
        material = MagicMock(
            name="Test", cost_per_unit=5.0, sustainability_score=5,
            tactile_type="smooth", description="", composition="", tags=[],
        )
        prompt = build_prompt(brief, material)
        assert "low = 1-3" in prompt
        assert "medium = 4-6" in prompt
        assert "high = 7-10" in prompt


class TestBriefCopEvaluate:
    async def test_returns_claude_response_on_success(self):
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text="Good match — cost is under budget and tactile type aligns.")]

        with patch("app.advisor.brief_cop.anthropic_client") as mock_client:
            mock_client.messages.create = AsyncMock(return_value=mock_response)

            result = await BriefCop.evaluate(
                MagicMock(target_unit_cost=15.0, production_deadline=date(2026, 6, 1),
                          sustainability="high", tactile_priority="textured"),
                MagicMock(name="Test", cost_per_unit=10.0, sustainability_score=8,
                          tactile_type="textured", description="", composition="", tags=[]),
            )

        assert "Good match" in result

    async def test_returns_fallback_on_timeout(self):
        with patch("app.advisor.brief_cop.anthropic_client") as mock_client:
            mock_client.messages.create = AsyncMock(side_effect=TimeoutError)

            result = await BriefCop.evaluate(
                MagicMock(target_unit_cost=15.0, production_deadline=date(2026, 6, 1),
                          sustainability="high", tactile_priority="textured"),
                MagicMock(name="Test", cost_per_unit=10.0, sustainability_score=8,
                          tactile_type="textured", description="", composition="", tags=[]),
            )

        assert "Couldn't reach the advisor" in result

    async def test_returns_fallback_on_api_error(self):
        with patch("app.advisor.brief_cop.anthropic_client") as mock_client:
            mock_client.messages.create = AsyncMock(side_effect=Exception("API down"))

            result = await BriefCop.evaluate(
                MagicMock(target_unit_cost=15.0, production_deadline=date(2026, 6, 1),
                          sustainability="high", tactile_priority="textured"),
                MagicMock(name="Test", cost_per_unit=10.0, sustainability_score=8,
                          tactile_type="textured", description="", composition="", tags=[]),
            )

        assert "Couldn't reach the advisor" in result
