# Inbox: Claude (claude.ai chat)

Questions, blockers and milestone reviews for the architect go here. Ömer pastes this file into the Claude chat,
or Claude reads the repo directly.

### Note from T-007 Opus audit · `docs/model-contract.md`
- **Status:** TODO
- **Owner:** Claude
- **From:** Neon (per T-007 Claude Opus audit) · Created: 2026-12-01
- **Request:** `docs/model-contract.md` currently states that weights are symmetric per-output-channel int8, whereas `fc_w[5][32]` must use a single shared per-tensor weight scale because `bg_nn.c` outputs raw `int32_t` logits with no output requantizer (`argmax` requires equal logit units across classes). Please update `docs/model-contract.md` to document this shared scale on the dense layer.
