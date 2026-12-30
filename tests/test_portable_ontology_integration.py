"""Live integration coverage is deliberately opt-in and never runs in normal tests."""

import pytest


@pytest.mark.skip(reason="Requires an explicitly supplied OpenAI client and gpt-6-luna access.")
def test_live_gpt6_luna_integration_placeholder():
    """Enable in a consuming project after supplying its own non-secret fixture."""
