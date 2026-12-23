"""Path of Exile developer application settings (account sync via OAuth).

Registering the application with Grinding Gear Games and setting these values
is a prerequisite for the sync routes; until then they answer 501.
"""

from typing import Annotated

from env._base import BaseEnv
from env._mistral_secrets import WorkspaceSecret


class Env(BaseEnv):
    ggg_client_id: str | None = None
    ggg_client_secret: Annotated[str | None, WorkspaceSecret()] = None
    # Must be an HTTPS URI on a domain you control; GGG refuses localhost even in dev.
    ggg_redirect_uri: str | None = None


env = Env()
