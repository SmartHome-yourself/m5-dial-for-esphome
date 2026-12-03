# PlatformIO pre-script wrapper (ignored by native ESP-IDF toolchain).
Import("env")  # pylint: disable=undefined-variable

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_m5unified_isfinite import (  # noqa: E402
    patch_m5unified_isfinite,
    roots_from_pio_env,
)

_LOG = "[shys_m5_dial]"


def _run(*_args, **_kwargs):
    patch_m5unified_isfinite(roots_from_pio_env(env), log_prefix=_LOG)  # noqa: F821


_run()
env.AddPreAction("buildprog", _run)  # pylint: disable=undefined-variable
