"""Model access. Outside this package, use only `ModelRouter` and the types below (R9).

`list_models` only lists the models of an endpoint (no prompt sent): it serves
`tancrede config init`, before any configuration or router exists.
"""

from tancrede.models.openai_compat import list_models
from tancrede.models.router import ModelRouter
from tancrede.models.types import ModelGateway, ModelRequest, ModelResponse

__all__ = ["ModelGateway", "ModelRequest", "ModelResponse", "ModelRouter", "list_models"]
