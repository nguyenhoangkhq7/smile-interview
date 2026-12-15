"""Core module containing configurations, model loaders, and system constants."""
import sys
from types import ModuleType

from matching_cv.app.core.config import settings

__all__ = ["settings", "model_loader"]


class _CoreModule(ModuleType):
    def __getattribute__(self, name: str):
        if name == "model_loader":
            from matching_cv.app.core.model_loader import model_loader

            return model_loader
        return super().__getattribute__(name)


# Importing the submodule must not replace the existing singleton re-export.
sys.modules[__name__].__class__ = _CoreModule
