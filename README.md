# Local AI model benchmarks on an RTX 5070 Ti

Local measurements for image generation, image editing, text models, and Turbo LoRA. The December 10 snapshot contains 42 benchmark records, including 24 archived records, and five Turbo LoRA A/B pairs.

**[Live English dashboard](https://hakoba.github.io/model-benchmarks/index.en.html)** · [Russian dashboard](https://hakoba.github.io/model-benchmarks/)

For offline use, download the [English HTML](index.en.html) or [Russian HTML](index.html). The tables, eight charts, filters, and source notes work in a browser. Select a chart label to open its benchmark record.

[Qwen4-35B-A3B benchmark](qwen4.md) covers the Strata Q5 and Basalt NVFP4/Q8 runs, the 128K Godot task, and published Q4 measurements on an Apple M4 Pro with 48 GB.

## Test setup

The runs used an NVIDIA GeForce RTX 5070 Ti with 16 GB of VRAM, an Intel Core i7-14700KF, and Windows 10. The machine had 32 GB of RAM in the earlier tests and 64 GB in the later ones. Each record gives its date and known settings.

- **Images.** First-render time includes model loading and inference. Warmed runs and repeated prompts are labeled in the tables.
- **Text.** The tables show input token count, time to first token, and decode throughput where recorded.
- **Model loading.** The load column labels measurements that run until the model is ready and any timed steps from the logs. Strata expert load times come from the reported size and throughput. The FavBar mode switch appears in the Qwen4 details.
- **Memory and disk.** RAM and VRAM readings carry their measurement scope. Disk sizes distinguish the main weights from the full setup, including required encoders, VAEs, and adapters.
- **Turbo LoRA.** Each pair uses the same model and workload. Its details show any changes in step count, CFG, or sampler.

## Data and builds

[benchmarks.json](benchmarks.json) contains the benchmark records and source references. The page shows a dash for missing measurements. Some archived runs are documented by local logs or notes, and publisher links identify weight files where available.

Python 3.10 or later builds both standalone pages from the same data. The build uses the standard library.

    python build.py
    python build.py --check

To add a run, update [benchmarks.json](benchmarks.json), add its English text in [src/en.json](src/en.json), and rebuild.
