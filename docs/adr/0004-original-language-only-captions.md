# Original-language-only caption selection

Status: accepted — **still enforced in v1.1/v1.2** (2026-12-02). The v1.2 bridge must call the same caption-selection function; no wildcards or translations.

Caption selection uses creator manual captions in the video's original language first, then native auto-generated captions (`*-orig`, then plain language); it never passes `--all-subs`, language wildcards such as `en.*`, or translated tracks. We rejected the simpler "download every available language and translate" approach because the product promise is an original-language offline archive and because extra caption requests directly worsen 429 risk. The cost is that videos without a detectable original track are skipped rather than partially delivered.
