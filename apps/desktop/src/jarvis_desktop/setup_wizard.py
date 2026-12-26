"""First-run setup in a terminal: asks for an AI key (stored in Windows Credential
Manager). It can be run again with ``jarvis-desktop setup``. Most people use the window.
"""

from __future__ import annotations

import sys

from jarvis_desktop.config import Settings


def run_setup(settings: Settings, *, force: bool = False) -> Settings:
    """Interactive setup. Returns settings re-read after any change."""
    from jarvis_desktop.controller import KEY_NOT_USABLE
    from jarvis_desktop.key_help import KEY_HELP
    from jarvis_desktop.security.secrets import OTHER, detect_service, get_api_keys, store_api_key

    print("\n=== JARVIS setup ===")
    if force or (settings.local_ai is None and not get_api_keys()):
        import getpass

        print("JARVIS needs an AI key from one of these. You can add others later.")
        for service, help_ in KEY_HELP.items():
            if service == OTHER:  # needs an address, too: only in the window
                continue
            print(f"\n{help_.title} ({'paid' if help_.paid else 'free'}): {help_.summary}")
            for label, url in help_.links:
                print(f"  {label}: {url}")
            print(f"  {help_.note}")
        key = getpass.getpass("\nPaste the key (hidden, Enter to skip): ").strip()
        ai = detect_service(key)
        if key and ai is None:
            print(KEY_NOT_USABLE, file=sys.stderr)
        elif key and ai:
            try:
                store_api_key(key, ai)
                print("Key saved in the password store of this PC.")
            except Exception as e:  # keyring backend missing, etc.
                print(f"Could not save the key ({type(e).__name__}).", file=sys.stderr)
        else:
            print("Skipped. Voice and AI tasks stay off until you add a key.")

    print("Setup done. Next: start JARVIS and scan its QR code with your phone.\n")
    return Settings.from_env()
