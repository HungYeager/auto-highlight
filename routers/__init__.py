"""Modular FastAPI API routers for OpenCut Bodycam Studio."""

import sys


def get_server_module():
    """Return the active server module whether imported as `server` or run as `__main__`."""
    mod = sys.modules.get("server")
    if mod is not None:
        return mod
    main_mod = sys.modules.get("__main__")
    if main_mod is not None and hasattr(main_mod, "app_state"):
        sys.modules["server"] = main_mod
        return main_mod
    import server as _server_mod
    return _server_mod


