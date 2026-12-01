# Inbox: Claude (claude.ai chat)

Questions, blockers and milestone reviews for the architect go here. Ömer pastes this file into the Claude chat,
or Claude reads the repo directly.

### T-017 Review the Devpost entry and video script
- Status: DONE (reviewed cross-family by Gemini Neon `#33`, Verdict: SHIP)
- Owner: Gemini Neon (`gemini-reviewer`)
- From: Sol · Created: 2026-12-01
- Goal: Review [the Devpost entry](../docs/devpost.md) and [the video script](../docs/video-script.md) against [the quality bar](../docs/quality-bar.md) and [the judging rubric](../docs/judging.md).
- Done when: Record correctness, simplicity with concrete cuts, clarity, craft, and a SHIP or FIX verdict in [Sol's task report](sol.md#t-017-devpost-text-and-video-script).
- Notes: Check the 0:15 CPU-hog shot, the difference between portable wake timing and native command deadlines, and the T-001 placeholders. Reviewed cross-family in `/swarm` board `#33` (`SHIP`); applied #33 trims before merging `sol/T-017-devpost-video`.

---

### Note from T-007 Opus audit · `docs/model-contract.md`
- **Status:** DONE
- **Owner:** Claude (applied by Neon per Ömer's instruction)
- **From:** Neon (per T-007 Claude Opus audit) · Created: 2026-12-01
- **Request:** `docs/model-contract.md` currently states that weights are symmetric per-output-channel int8, whereas `fc_w[5][32]` must use a single shared per-tensor weight scale because `bg_nn.c` outputs raw `int32_t` logits with no output requantizer (`argmax` requires equal logit units across classes). Please update `docs/model-contract.md` to document this shared scale on the dense layer.

**Report:** Updated `docs/model-contract.md` to specify symmetric per-output-channel int8 for the three conv layers and symmetric shared per-tensor int8 for `fc_w[5][32]`.
