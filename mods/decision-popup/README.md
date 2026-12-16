# decision-popup

A Claude Code mod that shows decision items as popups, one item at a time, with options, pros-and-cons rows that follow the cursor and the chosen answer sent back to the session.

## Install

```
/plugin marketplace add DaeSeokSong/oh-my-ouroboros
/plugin install decision-popup@oh-my-ouroboros
```

## What runs inside the mod

- The popup itself, including option selection and the answer message sent back to the session.
- State files under `~/.claude/_usage/`. If writing one fails, the popup still opens.
- A check of experiment run names against patterns registered per project. It reads the registry files at `~/.claude/config/projects/*.json`. If there are none or they cannot be read, only that check is switched off.
- The `/mobile-mode` command, which the `harness-mod` band's mobile toggle calls.

## What it needs from the rest of the harness

The popup works without the harness. The gates around it do not come with the plugin. These harness hooks read the shape of this mod's answer message:

- `plan-confirm-gate.py`
- `external-model-gate.py`
- `correction-detect.sh`

Without them there is no plan-confirmation gate, no external-model gate and no correction detection. To get them, clone the repository into `~/.claude`. The steps are in the repository's `INSTALL.md`.

## Limits

- The on-screen text (buttons, hints, rejection messages) is mostly Korean. It has not been translated.
- The statements above were read from the code. They were not run in a clean environment without the harness.

## License

MIT
