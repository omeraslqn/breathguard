# Quality bar: simple, calm, excellent

Every agent reads this before building or reviewing anything. Our reference for quality and simplicity is Apple:
fewer things, done perfectly. We take inspiration from the *principles*. We never copy Apple's logos, product
names, icons or the SF fonts (they are licensed for Apple platforms only), and never imitate Apple's branding.

## Principles

1. **One idea per screen, one point per paragraph, one job per function.** If something needs explaining, simplify it first.
2. **Remove before you add.** Every review asks "what can we delete?" before "what should we add?".
3. **Content first, chrome last.** Data and waveforms are the hero. Borders, boxes, labels and decorations stay quiet.
4. **Calm by default, loud only when it matters.** The UI is neutral until something is wrong. Only then does color
   appear, for example the deadline-miss counter turning red.
5. **Details are the product.** Alignment, spacing, units, rounding, wording, error messages and the README all matter.
6. **Honest.** No fake numbers, no inflated claims. Every claim links to its measurement.

## Visual system (dashboard, diagrams, video, Devpost images)

- **Theme:** dark (`#0B0B0F` background, `#16161C` surfaces). One accent color (`#0A84FF`-like blue) for
  normal state, and one alert color (`#FF453A`-like red) used *only* for failures.
- **Type:** Inter (open source) or the OS system font. Use three sizes only: large numerals, body, caption.
  Use tabular numbers for anything that changes.
- **Layout:** 8 px spacing grid, generous whitespace, no more than 2 columns, nothing smaller than 12 px in a
  1080p recording.
- **Motion:** 150–250 ms ease-out, and only to explain a change. No decorative animation.
- **Charts:** thin 1.5 px lines, no chart junk (no gridline clutter, no 3D, no legends where a label will do),
  and units always shown.
- **Icons:** a minimal outline set (for example Lucide), used sparingly.

## Code

- Small, readable, boring. Name things for what they do. No dead code, no speculative abstractions.
- Comments explain *why*, not *what*.
- Every public function has one clear contract.
- A file a reviewer can't understand in 5 minutes is too big.

## Writing (README, Devpost text, video script)

- Lead with the outcome, then the proof. Short sentences, plain words, no buzzwords.
- One headline claim, repeated consistently everywhere: **"Every breath on time, even when the AI fails."**

## Mutual review (every deliverable, no exceptions)

A deliverable is not done until a **different model family** has reviewed it against this file *and* against
`docs/judging.md`. Every review must answer, in this order:

1. **Correctness:** does it work, and is it tested or measured?
2. **Simplicity:** what can be removed or merged? List concrete deletions.
3. **Clarity:** would a judge understand it in 5 seconds (UI) or 5 minutes (code, README)?
4. **Craft:** spacing, alignment, naming, units, wording. List specific fixes.
5. **Verdict:** SHIP, or FIX with at most 5 items ranked by impact.

| Deliverable | Built by | Reviewed by |
| --- | --- | --- |
| C core / QNX code | Astra (Codex) | Claude Opus, plus Neon running the build, tests and timing |
| Python sim / training | Sol (Codex) | Claude Opus (critical parts) or Neon |
| Dashboard UI | Neon skeleton + Claude Sonnet polish | Sol (code) + Claude (chat) for visual taste |
| Docs / README / Devpost text / video script | Claude (chat) | Sol or Neon (clarity), Ömer (final) |
| Whole package before submission | everyone | an independent judge pass using `docs/judging.md` by a family that wrote the least of it |
