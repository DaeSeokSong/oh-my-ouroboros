# decision-popup

A Claude Code mod that shows decision items as popups, one item at a time, with options, pros-and-cons rows that follow the cursor and the chosen answer sent back to the session.

## Install

```
/plugin marketplace add DaeSeokSong/oh-my-ouroboros
/plugin install decision-popup@oh-my-ouroboros
```

## What runs inside the mod

- The popup itself, including option selection and the answer message sent back to the session.
- A required `prior` field on every decision item and on plan-confirmation forms (optional on other forms). It must quote the user's own earlier words inside `« »` or start with `없음` ("none"), up to 500 characters. Otherwise the popup does not open and the rejection message says what to write. The text is shown on screen but never sent back in the answer message. The mod does not check that the quote is genuine.
- A highlighted terms tab. It stays highlighted until the user opens it once for that item.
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
