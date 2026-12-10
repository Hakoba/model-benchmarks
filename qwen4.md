# Qwen4-35B-A3B benchmark

The local runs used Windows, an RTX 5070 Ti with 16 GB VRAM, a Core i7-14700KF, and 64 GB RAM. NVFP4 with DFlash 2 led the short TypeScript and JSON tests. Q5 finished the Godot coding task sooner and delivered more working changes than Q8.

## Short requests, December 7, 2026

Each cell is the median client decode rate in tokens/s from three runs of the same prompt. Tests used a single stream, greedy decoding, and thinking off. The 256K column uses the same short prompts with a larger configured window.

| Task | UD-Q5_K_M · Strata, 8K | NVFP4 · Basalt, 8K + DFlash 2 | NVFP4 · Basalt, 8K, no draft | NVFP4 · Basalt, 256K + DFlash 2 |
| --- | ---: | ---: | ---: | ---: |
| Explanation | 105 | 169 | 140 | 193 |
| Russian story | 120 | 140 | 155 | 155 |
| Arithmetic | 105 | 222 | 131 | 292 |
| TypeScript | 107 | 259 | 134 | 295 |
| JSON | 157 | 454 | 154 | 542 |

All three Basalt 0.7.0 configurations returned the requested JSON array on all three trials. Strata returned an array once and wrapped it in an object twice. For a separate retrieval test, Basalt found the near-tail target in all three long inputs. Engine prefill took **11.8 s at 67,661 tokens**, **15.8 s at 132,534 tokens**, and **20.1 s at 243,208 tokens**. The NVFP4 pack was later removed from the test machine. [TypeScript chart and run details](https://hakoba.github.io/model-benchmarks/index.en.html#text) · [Publisher's Basalt packs](https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt)

## Q5 versus Q8 at 32K, December 10, 2026

Strata `UD-Q5_K_M` and Basalt 0.7.2 `UD-Q8_K_XL` with DFlash 2 answered the same 11 tasks with an INT8 KV cache, temperature 0, thinking off, and the same control vector. Both passed **2 of 6** exact checks. The five manually reviewed tasks showed no consistent quality gain for Q8. Both made a plausible code change, and Q8 missed some constraints in the Russian writing tasks.

| Measurement | Q5 · Strata | Q8 · Basalt |
| --- | ---: | ---: |
| Request time, 29,613 input tokens | 9.08 s | 4.52 s |
| Decode, two short Russian tasks | 99 / 123 tok/s | 82 / 107 tok/s |

The Q8 weights used 11.8 GiB VRAM and 22.9 GiB system RAM. Total GPU usage during the test reached 14,897 MiB. Each task produced one response per configuration.

## Godot project task at 128K, December 10, 2026

Each agent started with the same copy of Woodland Farm, the same task and the same tools. Thinking and history compaction were off. Decode rates use engine logs, including tokens for tool arguments. Active time covers tool calls and the agent's own checks and excludes model loading.

| Setup | Decode, tok/s | Active time | Requests | Largest input, tokens | Outcome |
| --- | ---: | ---: | ---: | ---: | --- |
| Qwen4 UD-Q5_K_M · Strata | 181.37 | 102.32 s | 56 | 83,825 | Two working interactions, passing Godot checks, Web export |
| Qwen4 UD-Q8_K_XL · Basalt 0.7.2 + DFlash 2 | 141.44 | 137.28 s | 61 | 101,377 | The hearth worked. The garland's light was missing from the scene. Web export passed. |
| Qwen3.8 Flash-Next IQ3_S · Strata + MTP | 28.20 | 393.22 s | 30 | 130,400 | No edits. The next request exceeded the context window. |

The task asked for two new interactions in each of two areas. All three agents fell short of that target. This was one project run per setup.

## Published Apple M4 Pro results, 48 GB unified memory

| Qwen4 Q4 setup | Published result | Source |
| --- | --- | --- |
| Unsloth `UD-IQ4_XS` GGUF, Engram streamed from SSD | 50–60 tok/s on coding tasks with a configured 256K window. The post does not identify the engine or the actual input length. | [User report](https://www.reddit.com/r/Qwen_AI/comments/1ycoem3/qwen4_35ba3b_on_m4_pro_48gb_600_ts_prefill_5060/) |
| `oQ4e-mtp`, oMLX 0.8.5 with MTP, 20-core GPU | 54.5 tok/s and 35.2 GB peak MLX memory at 32K. | [Published benchmark](https://getrigbase.com/builds/omlx-m4-pro-20c-48gb-qwen4-35b-a3b-oq4e-mtp/) |

For comparison, Unsloth's Q5 GGUF has 27.0 GB of main weights and a 15.4 GB Engram shard that `llama.cpp` can read on demand. A published estimate puts `UD-Q8_K_XL` at 39.3 GiB at 16K even with Engram on SSD. The Basalt packs above require NVIDIA Blackwell and CUDA. [Q5 shards](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-Q5_K_M) · [Mac memory estimate](https://ai-on-mac.com/articles/qwen4-35b-a3b-mac-en/#which-mac-runs-it) · [Basalt requirements](https://github.com/jesdga95/basalt#requirements)

Suggested local trial on a 48 GB M4 Pro. Test one stream per run with Q4 weights. Compare current versions of Splash and mometal with DFlash 2, and oMLX with `oQ4e-mtp`. Use `llama.cpp` with Metal as a baseline when it can reuse a candidate's GGUF. Measure speculation both on and off where supported. Run the same coding task at about 4K and 32K actual input tokens with a fixed output cap and a fresh prompt cache. Report the median of three warmed runs for first-token latency, decode rate, total response time, peak memory, and swap. Choose the fastest full response at 32K among the setups that pass the task's checks, and record its launch command. [Splash](https://github.com/incoai/splash/issues/950) · [mometal](https://github.com/tinjakr/mometal)
