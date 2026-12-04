# Brain bench, pre28 night (Dec 3-4 2026, build box)

Question (Ava, Dec 3 8:49 PM ET): can Bun Bun's brain get bigger than the
current Qwen2.5-0.5B, and can any mixture-of-experts (MoE) model run on the
Deck's memory beside a game? Core stays fully local, voice stays Serena.

## What was measured (this build box)

| candidate | file | RAM the model needs | prompt t/s | generate t/s |
|---|---|---|---|---|
| Qwen2.5-0.5B-Instruct Q4_K_M (current brain) | 398 MB | ~0.6 GB | 41.3 | 11.4 |
| Llama 3.2 3B Q4_K_M | 2.0 GB | ~2.5 GB | could not run here | could not run here |
| Qwen3-4B Q4_K_M | 2.5 GB | ~3.1 GB | could not run here | could not run here |
| OLMoE-1B-7B Q4_K_M (MoE) | 4.2 GB | ~4.9 GB | could not run here | could not run here |

This build box has a 3 GiB RAM ceiling per run. The 3B, 4B and the MoE
copy were downloaded and ATTEMPTED twice each (tight context, 2 threads,
and default) and were killed by the memory ceiling both times, so their
speed is unmeasured here. Numbers above are CPU on the build box, not the
Deck; use them for order-of-magnitude and relative comparisons only.

## The verdict for the Deck (16 GB, brain must sit beside a game)

1. The current 0.5B brain costs under 0.5 GB and is the right everyday
   brain. Its speed on the Deck's Zen 2 cores is lower than the box above;
   the real Deck numbers will land when Ava runs it, but it has been
   answering in place since pre25.
2. Llama 3.2 3B and Qwen3-4B are ~2-2.5 GB files. On the Deck they fit in
   memory beside a light game (games reserve roughly 4-6 GB of the 16),
   but they are 5-6x the weights of the current brain, so expect
   proportionally slower answers on 4 Zen 2 cores: a chat line that takes
   about a second today could take several. Worth ONE live test on the
   Deck before shipping any of them as the default brain.
3. The MoE answer is NO for beside-a-game use. OLMoE-1B-7B is 4.2 GB even
   at Q4_K_M, too big to load in the build box at all; a heavier quant
   (Q2_K, ~2.7 GB) could theoretically squeeze onto the Deck, but then the
   model's quality advantage mostly evaporates and it would still be
   several times slower than the 0.5B. The MoE direction only makes sense
   once Bun Bun runs where memory is not shared with a game.

## Recommendation

Keep Qwen2.5-0.5B as the shipped brain in pre28. Leave a slot in the
config for a bigger model so a future patch (or a test command Ava runs
herself) can drop in Llama 3.2 3B or Qwen3-4B without a rebuild, and
revisit MoE when the OS runs on a box with more memory.
