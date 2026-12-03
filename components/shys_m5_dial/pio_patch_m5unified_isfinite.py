# PlatformIO pre-script: M5Unified 0.3.1 + ESP-IDF 6.1 / libstdc++
# <cmath> #undefs bare isfinite; Power_Class.inl must use std::isfinite.
Import("env")  # pylint: disable=undefined-variable

from pathlib import Path

_NEEDLE = "    if (isfinite(f))"
_REPL = "    if (std::isfinite(f))"


def _candidate_roots():
    roots = []
    for key in ("PROJECT_LIBDEPS_DIR", "PROJECT_DIR", "PROJECT_PACKAGES_DIR"):
        value = env.get(key)  # pylint: disable=undefined-variable
        if value:
            roots.append(Path(value))
    project = Path(env["PROJECT_DIR"]).resolve()  # pylint: disable=undefined-variable
    roots.extend([project, project.parent, project.parent.parent])
    for root in list(roots):
        roots.append(root / "pio_components")
        roots.append(root / ".esphome" / "pio_components")
    # unique, existing only
    seen = set()
    out = []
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


def patch_m5unified_isfinite(*_args, **_kwargs):
    patched = False
    for root in _candidate_roots():
        for path in root.rglob("Power_Class.inl"):
            if "M5Unified" not in path.as_posix():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if _NEEDLE not in text:
                if _REPL in text:
                    print(f"[shys_m5_dial] isfinite already patched: {path}")
                    patched = True
                continue
            path.write_text(text.replace(_NEEDLE, _REPL, 1), encoding="utf-8")
            print(f"[shys_m5_dial] patched std::isfinite in {path}")
            patched = True
    if not patched:
        print(
            "[shys_m5_dial] Power_Class.inl not found yet "
            "(ok if lib install is still pending)"
        )


patch_m5unified_isfinite()
env.AddPreAction("buildprog", patch_m5unified_isfinite)  # pylint: disable=undefined-variable
