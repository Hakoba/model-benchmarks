# Local AI model benchmarks on an RTX 5070 Ti

Local measurements for image generation, image editing, text models, and Turbo LoRA. The December 2026 dataset contains 38 benchmark records, including 21 archived records and five Turbo LoRA A/B pairs.

**[English dashboard](index.en.html)** · [Russian dashboard](index.html)

Download either HTML file and open it in a browser. The tables, seven charts, filters, and source notes work offline. Select a chart label to open its benchmark record.

## Test setup

The runs used an NVIDIA GeForce RTX 5070 Ti with 16 GB of VRAM, an Intel Core i7-14700KF, and Windows 10. The machine had 32 GB of RAM in the earlier tests and 64 GB in the later ones. Each record gives its date and known settings.

- **Images.** First-render time includes model loading and inference. Warmed runs and repeated prompts are labeled in the tables.
- **Text.** The tables show input token count, time to first token, and decode throughput where recorded.
- **Memory and disk.** RAM and VRAM readings carry their measurement scope. Disk sizes distinguish the main weights from the full setup, including required encoders, VAEs, and adapters.
- **Turbo LoRA.** Each pair uses the same model and workload. Its details show any changes in step count, CFG, or sampler.

## Data and builds

[benchmarks.json](benchmarks.json) contains the benchmark records and source references. The page shows a dash for missing measurements. Some archived runs are documented by local logs or notes, and publisher links identify weight files where available.

Python 3.10 or later builds both standalone pages from the same data. The build uses the standard library.

    python build.py
    python build.py --check

To add a run, update [benchmarks.json](benchmarks.json), add its English text in [src/en.json](src/en.json), and rebuild.
