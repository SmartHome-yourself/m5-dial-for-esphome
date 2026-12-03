# Patch M5Unified 0.3.1 Power_Class.inl for ESP-IDF 6.1 / libstdc++.
# <cmath> #undefs bare isfinite; the library must use std::isfinite.
#
# Native ESP-IDF ignores PlatformIO extra_scripts. Call sites:
# - pio_patch_m5unified_isfinite.py (PlatformIO pre-script)
# - install_native_hooks() -> esp32.copy_files wrap + add_src_cmake execute_process
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Iterable

_NEEDLE = "    if (isfinite(f))"
_REPL = "    if (std::isfinite(f))"
_LOGGER = logging.getLogger(__name__)


def roots_from_esphome() -> list[Path]:
    """Roots where ESPHome native toolchain caches converted PIO libraries."""
    roots: list[Path] = []
    try:
        from esphome.core import CORE

        roots.append(Path(CORE.relative_internal_path("pio_components")))
        if getattr(CORE, "config_dir", None):
            roots.append(Path(CORE.config_dir) / ".esphome" / "pio_components")
        if getattr(CORE, "build_path", None):
            roots.append(Path(CORE.build_path))
    except Exception:  # noqa: BLE001 - best-effort during codegen/write
        pass
    return _unique_existing(roots)


def roots_from_pio_env(env) -> list[Path]:
    """Roots for PlatformIO pre-scripts (libdeps / project / packages)."""
    roots: list[Path] = []
    for key in ("PROJECT_LIBDEPS_DIR", "PROJECT_DIR", "PROJECT_PACKAGES_DIR"):
        value = env.get(key)
        if value:
            roots.append(Path(value))
    project = Path(env["PROJECT_DIR"]).resolve()
    roots.extend([project, project.parent, project.parent.parent])
    for root in list(roots):
        roots.append(root / "pio_components")
        roots.append(root / ".esphome" / "pio_components")
    return _unique_existing(roots)


def _unique_existing(roots: Iterable[Path]) -> list[Path]:
    seen: set[Path] = set()
    out: list[Path] = []
    for root in roots:
        try:
            resolved = root.resolve()
        except OSError:
            continue
        if resolved in seen or not resolved.is_dir():
            continue
        seen.add(resolved)
        out.append(resolved)
    return out


def patch_m5unified_isfinite(
    roots: Iterable[Path],
    *,
    log_prefix: str = "[shys_m5_dial]",
) -> bool:
    """Rewrite bare isfinite to std::isfinite in M5Unified Power_Class.inl."""
    patched = False
    root_list = list(roots)
    for root in root_list:
        for path in root.rglob("Power_Class.inl"):
            if "M5Unified" not in path.as_posix():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if _NEEDLE not in text:
                if _REPL in text:
                    msg = f"{log_prefix} isfinite already patched: {path}"
                    print(msg, flush=True)
                    _LOGGER.warning(msg)
                    patched = True
                continue
            path.write_text(text.replace(_NEEDLE, _REPL, 1), encoding="utf-8")
            msg = f"{log_prefix} patched std::isfinite in {path}"
            print(msg, flush=True)
            _LOGGER.warning(msg)
            patched = True
    if not patched:
        msg = (
            f"{log_prefix} Power_Class.inl not found yet "
            f"(roots={root_list!r}; ok if lib install is still pending)"
        )
        print(msg, flush=True)
        _LOGGER.warning(msg)
    return patched


def install_native_hooks(*, log_prefix: str = "[shys_m5_dial]") -> None:
    """Native ESP-IDF path: patch after library convert and again from CMake."""
    _install_copy_files_hook(log_prefix=log_prefix)
    _install_src_cmake_hook(log_prefix=log_prefix)


def _install_copy_files_hook(*, log_prefix: str) -> None:
    try:
        from esphome.components import esp32 as esp32_component
    except ImportError:
        return

    attr = "_shys_m5unified_isfinite_hooks"
    hooks: list = getattr(esp32_component, attr, None)
    if hooks is None:
        hooks = []
        setattr(esp32_component, attr, hooks)
        original = esp32_component.copy_files

        def copy_files_with_isfinite_hooks() -> None:
            original()
            for hook in list(hooks):
                hook()

        esp32_component.copy_files = copy_files_with_isfinite_hooks

    def _hook() -> None:
        patch_m5unified_isfinite(roots_from_esphome(), log_prefix=log_prefix)

    marker = f"{attr}:{log_prefix}"
    if any(getattr(h, "_shys_marker", None) == marker for h in hooks):
        return
    _hook._shys_marker = marker  # type: ignore[attr-defined]
    hooks.append(_hook)


def _install_src_cmake_hook(*, log_prefix: str) -> None:
    """CMake execute_process safety net after pio_components exist."""
    try:
        from esphome.components.esp32 import add_src_cmake
        from esphome.core import CORE
    except ImportError:
        return

    marker_attr = "_shys_m5unified_isfinite_cmake"
    installed = getattr(CORE, marker_attr, set())
    if log_prefix in installed:
        return

    script = Path(__file__).resolve()
    roots: list[str] = []
    try:
        roots.append(str(Path(CORE.relative_internal_path("pio_components")).resolve()))
    except Exception:  # noqa: BLE001
        pass
    if getattr(CORE, "config_dir", None):
        roots.append(
            str((Path(CORE.config_dir) / ".esphome" / "pio_components").resolve())
        )
    # Dedup while preserving order
    seen: set[str] = set()
    root_args: list[str] = []
    for root in roots:
        if root in seen:
            continue
        seen.add(root)
        root_args.append(root)
    if not root_args:
        return

    root_flags = " ".join(f'--root "{r}"' for r in root_args)
    py = sys.executable.replace("\\", "/")
    script_s = str(script).replace("\\", "/")
    # add_src_cmake runs after idf_component_register (configure time).
    block = f"""
# SCH-326: M5Unified isfinite patch (native IDF ignores PlatformIO extra_scripts)
message(STATUS "{log_prefix} CMake isfinite patch starting")
execute_process(
  COMMAND "{py}" "{script_s}" --log-prefix "{log_prefix}" {root_flags}
  RESULT_VARIABLE _shys_isfinite_rv
  OUTPUT_VARIABLE _shys_isfinite_out
  ERROR_VARIABLE _shys_isfinite_err
  OUTPUT_STRIP_TRAILING_WHITESPACE
  ERROR_STRIP_TRAILING_WHITESPACE
)
if(NOT _shys_isfinite_rv EQUAL 0)
  message(WARNING "{log_prefix} isfinite patch exit=${{_shys_isfinite_rv}} err=${{_shys_isfinite_err}}")
else()
  if(_shys_isfinite_out)
    message(STATUS "${{_shys_isfinite_out}}")
  endif()
  if(_shys_isfinite_err)
    message(STATUS "${{_shys_isfinite_err}}")
  endif()
endif()
"""
    add_src_cmake(block)
    installed = set(installed)
    installed.add(log_prefix)
    setattr(CORE, marker_attr, installed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        action="append",
        default=[],
        help="Directory to search for M5Unified Power_Class.inl (repeatable)",
    )
    parser.add_argument(
        "--log-prefix",
        default="[shys_m5_dial]",
        help="Log line prefix",
    )
    parser.add_argument(
        "--esphome",
        action="store_true",
        help="Also include roots_from_esphome() (needs ESPHome CORE)",
    )
    args = parser.parse_args(argv)
    roots: list[Path] = [Path(r) for r in args.root]
    if args.esphome:
        roots.extend(roots_from_esphome())
    roots = _unique_existing(roots)
    ok = patch_m5unified_isfinite(roots, log_prefix=args.log_prefix)
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
