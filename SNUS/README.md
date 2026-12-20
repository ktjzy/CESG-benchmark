# SNUS dataset

SNUS stands for *Scene Negation Understanding under Safety Cognition*. Each of the 12,118 records pairs one image with an English caption describing missing safety-related objects, attributes or relationships.

## Annotations

- [`annotations/train_caption.json`](annotations/train_caption.json) contains the **combined training and validation pool** of 10,318 records. The paper reports 8,770 training and 1,548 validation examples. The source file does not identify the two subsets, so this release preserves the combined pool.
- [`annotations/test_caption.json`](annotations/test_caption.json) contains the **1,800 test records** used for evaluation.

Both files are UTF-8 JSON arrays. Each record contains the original string `image_id` and the English `caption`. IDs, order, whitespace and captions are preserved. The counts refer to image–caption pairs. Some IDs share identical image files, including eight pairs across the two pools. The release retains these IDs to reproduce the original evaluation set.

## Image downloads

For evaluation, download the test ZIP. For the full dataset, download all seven ZIP files. Extract each archive into the **same `SNUS/` directory** next to `annotations/`. Each ZIP is independent and creates its own image folders. The six training and validation archives share the folder `train/`.

| Pool | Pairs | Download |
| --- | ---: | --- |
| Test | 1,800 | [`SNUS_test.zip`](https://github.com/ktjzy/CESG-benchmark/releases/download/snus-dataset-v1.0/SNUS_test.zip) |
| Training + validation 1/6 | 1,719 | [`SNUS_trainval_01.zip`](https://github.com/ktjzy/CESG-benchmark/releases/download/snus-dataset-v1.0/SNUS_trainval_01.zip) |
| Training + validation 2/6 | 1,720 | [`SNUS_trainval_02.zip`](https://github.com/ktjzy/CESG-benchmark/releases/download/snus-dataset-v1.0/SNUS_trainval_02.zip) |
| Training + validation 3/6 | 1,720 | [`SNUS_trainval_03.zip`](https://github.com/ktjzy/CESG-benchmark/releases/download/snus-dataset-v1.0/SNUS_trainval_03.zip) |
| Training + validation 4/6 | 1,719 | [`SNUS_trainval_04.zip`](https://github.com/ktjzy/CESG-benchmark/releases/download/snus-dataset-v1.0/SNUS_trainval_04.zip) |
| Training + validation 5/6 | 1,720 | [`SNUS_trainval_05.zip`](https://github.com/ktjzy/CESG-benchmark/releases/download/snus-dataset-v1.0/SNUS_trainval_05.zip) |
| Training + validation 6/6 | 1,720 | [`SNUS_trainval_06.zip`](https://github.com/ktjzy/CESG-benchmark/releases/download/snus-dataset-v1.0/SNUS_trainval_06.zip) |

[Release page with SHA-256 checksums](https://github.com/ktjzy/CESG-benchmark/releases/tag/snus-dataset-v1.0)

## Loading an image and caption

Run this example from the repository root after extracting `SNUS_test.zip`. Set `split` to `"train"` to use the combined pool.

```python
import json
from pathlib import Path

root = Path("SNUS")
split = "test"
records = json.loads((root / "annotations" / f"{split}_caption.json").read_text(encoding="utf-8"))
for record in records:
    image = root / split / record["image_id"] / "raw_image.jpg"
    assert image.is_file(), image

print(len(records), records[0]["caption"])
```

For example, the first test record points to `SNUS/test/3715/raw_image.jpg`. The dataset includes web-sourced and generated images. Rights in third-party material remain with their respective holders.
