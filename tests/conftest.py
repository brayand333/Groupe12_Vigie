import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # importer `vigie` sans installation
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def page():
    """page("fiche_simple_a0001.html") -> texte HTML d'une page enregistrée."""
    return lambda nom: (FIXTURES / nom).read_text(encoding="utf-8")
