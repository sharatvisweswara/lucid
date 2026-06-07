# SmolDocling MLX for macOS GPU acceleration

## Problem

Docling's default PDF pipeline uses PyTorch models (layout detection, table structure recognition) that require CUDA. On macOS with Apple Silicon, these models fall back to CPU — there's no MPS/Metal path.

## SmolDocling

SmolDocling is a 256M-parameter vision-language model that replaces the multi-model pipeline with a single model. It processes whole pages and outputs DocTags, which Docling converts to its standard `DoclingDocument`.

An MLX-optimized variant (`ds4sd/SmolDocling-256M-preview-mlx-bf16`) runs natively on Apple Silicon.

### Performance

| Backend | Hardware | Time per page |
|---|---|---|
| MLX | M3 Max | ~6s |
| Transformers | M3 Max | ~102s |
| Default pipeline | CPU (any) | varies, typically 5-15s for simple docs |

### Usage with Docling

```python
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import VlmPipelineOptions
from docling.datamodel import vlm_model_specs
from docling.pipeline.vlm_pipeline import VlmPipeline

pipeline_options = VlmPipelineOptions(
    vlm_options=vlm_model_specs.SMOLDOCLING_MLX,
)

converter = DocumentConverter(
    format_options={
        InputFormat.PDF: PdfFormatOption(
            pipeline_cls=VlmPipeline,
            pipeline_options=pipeline_options,
        ),
    }
)
```

### Additional dependencies

```
pip install mlx-vlm pillow
```

## Trade-offs

- SmolDocling is labeled "preview" and is less accurate than the full pipeline on complex layouts (dense tables, multi-column PDFs with figures).
- The 256M model size keeps memory footprint low (~513 MB quantized).
- The default CPU pipeline is adequate for single-user, one-at-a-time document processing. SmolDocling MLX becomes worth it if batch processing or faster turnaround matters.

## When to revisit

- When SmolDocling exits preview status.
- If PDF processing speed becomes a bottleneck in practice.
- If accuracy on complex documents improves in later releases.
