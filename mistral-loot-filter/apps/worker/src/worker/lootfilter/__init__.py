"""Pure, deterministic domain logic for loot filter generation.

Everything in this package is free of network and I/O: the workflows call it
from entrypoint code (deterministic sandbox) and from activities. Network
fetching and LLM calls live in the workflow modules, never here.
"""
