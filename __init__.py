"""Hermes discovery entry point for Ask Mode."""


def register(ctx):
    from .ask_mode.plugin import AskMode

    AskMode(ctx).register()
