"""How a phone reaches this PC: an end-to-end encrypted channel, built into JARVIS.

The PC never opens a port to the internet. It connects out to a relay, which passes
sealed bytes between the phone and the PC and cannot read them. On the same Wi-Fi a
phone can also connect directly. See docs/SECURITY.md, "The connection".
"""
